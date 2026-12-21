"""Houdini's float ramp in the panel (2026-12-16, the user on the Thickness ramp: "làm giống hệt"): the same parts in the same
places, the same mouse and keys, the curve `hou.Ramp` itself gives (`ramp_curve`).

  <title ......................> [Interpolation v][Reverse][Complement][Presets v][Grayscale]
  [x][+]   | curve, points on it ................................ |
  [v][max] |   handles under it                                   |
            Point No.      [ 2 ] ----o----
            Position       [ .. ] ---o----
            Value          [ .. ] -------o
            Interpolation  [ Catmull-Rom v ]

Read from Houdini 22: help network/ramps, `hutil/qt/pluto/ramps.py` (how it draws), `config/Hotkeys/ramp`, its tooltips. Ours
apart:
  - one write (one undo step) on release; while a point is dragged only the curve moves;
  - positions and values stay inside the ramp; the panel's own presets come first in the menu; no Save Parameter Preset, no
    Open Gallery, no keyframes.

A point is [u, v, basis] here, whatever is stored."""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QMenu, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from tools.fx.auto_material.ui import ACCENT, BG_APP, BG_RAISED, LINE, LUCIDE, TEXT_LABEL, TEXT_PRIMARY
from tools.fx.grooming import numfield
from tools.fx.grooming import ramp_curve as R

SELECTED = "#ffab19"        # Houdini's highlight: the points in hand
TANGENT = "#a78bfa"         # its Bezier handles
TINTS = {"constant": "#94a3b8", "linear": "#a3e635", "catmull-rom": "#38bdf8", "monotonecubic": "#60a5fa", "bezier": "#c084fc",
         "bspline": "#2dd4bf", "hermite": "#fb7185"}     # a point's fill leans to its interpolation's
BASIS_ICONS = {"constant": "constant", "linear": "linear", "catmull-rom": "ease", "monotonecubic": "cubic",
               "bezier": "bezier", "bspline": "b_spline", "hermite": "hermite"}
STEPS = 1000
HEIGHT, TALL = 84, 190
MOUSE_TIP = ("Click an empty place: a new point there (Ctrl: on the curve); drag moves it. A point: click selects,"
             " Shift+click a range, Ctrl+click adds or takes away; drag moves, Alt+drag along one axis, Ctrl+drag a Bezier"
             " handle without its pair. Alt+drag an empty place: select in a box. Del removes, Page Up / Page Down pick the"
             " point before / after, right-click for more")
# drawn like Houdini's, for where its own icons are not (tests, a panel outside Houdini)
for _name, _path in {
    "ramp-constant": '<path d="M3 18h9V6h9"/>',
    "ramp-linear": '<path d="M3 19 21 5"/>',
    "ramp-catmull-rom": '<path d="M3 19c7 0 11-14 18-14"/>',
    "ramp-monotonecubic": '<path d="M3 19h3c6 0 6-14 12-14h3"/>',
    "ramp-bezier": '<path d="M5 19C5 9 19 15 19 5"/><path d="M5 19V9M19 5v10"/>',
    "ramp-bspline": '<path d="M4 17c5 0 6-9 16-9"/><path d="M4 20 9 5l6 14 5-14" stroke-opacity=".5"/>',
    "ramp-hermite": '<path d="M5 18C9 8 15 16 19 6"/><path d="m2 21 6-6M16 9l6-6"/>',
    "ramp-flip-x": '<path d="M12 3v18M9 8l-5 4 5 4M15 8l5 4-5 4"/>',
    "ramp-flip-y": '<path d="M3 12h18M8 9l4-5 4 5M8 15l4 5 4-5"/>',
    "ramp-gray": '<rect x="3" y="6" width="18" height="12"/><path d="M15 6v12M18 6v12M12 6v12"/>',
    "ramp-remove": '<path d="m6 6 12 12M18 6 6 18"/>',
    "ramp-add": '<path d="M12 5v14M5 12h14"/>',
    "ramp-open": '<path d="M5 9h14l-7 7z"/>',
    "ramp-shut": '<path d="M9 5v14l7-7z"/>',
    "ramp-tall": '<path d="M4 4h16v16H4zM12 7v10M9 10l3-3 3 3M9 14l3 3 3-3"/>',
    "ramp-gear": '<circle cx="12" cy="12" r="5"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5M5 5l3.500 3.500M15.500 15.500 19 19'
                 'M19 5l-3.500 3.500M8.500 15.500 5 19"/>',
}.items():
    LUCIDE.setdefault(_name, _path)


def _ui():
    from tools.fx.grooming import ui
    return ui


_icons: dict[tuple, QIcon] = {}


def icon(houdini: str, fallback: str, size: int) -> QIcon:
    """Houdini's own icon, the drawn one elsewhere."""
    key = (houdini, size)
    if key not in _icons:
        got = None
        try:
            import hou
            got = hou.qt.Icon(houdini, size, size)
            got = None if got.isNull() else got
        except Exception:
            got = None
        _icons[key] = got or _ui()._lucide_icon(fallback, size)
    return _icons[key]


def basis_icon(basis: str, size: int) -> QIcon:
    return icon(f"CHANNELS_{BASIS_ICONS[basis]}", f"ramp-{basis}", size)


def points(keys) -> list[list]:
    return [[float(k[0]), float(k[1]), R.basis_of(k)] for k in keys]


def tangents(pts: list[list]) -> dict[int, int]:
    """{a Bezier handle: the point it belongs to} by index: the 2nd of each four is the 1st's, the 3rd the 4th's."""
    out, i, n = {}, 0, len(pts)
    while i < n - 1:
        if pts[i][2] != "bezier":
            i += 1
            continue
        last = i
        while last < n - 1 and pts[last][2] == "bezier":
            last += 1
        for c in range(i, last - 2, 3):
            out[c + 1], out[c + 2] = c, c + 3
        i = last
    return out


def _blend(a: str, b: str, share: float) -> QColor:
    x, y = QColor(a).getRgbF(), QColor(b).getRgbF()
    return QColor.fromRgbF(*(p * (1 - share) + q * share for p, q in zip(x[:3], y[:3])))


class RampField(QWidget):
    """The curve, its points and their handles. `on_pick()` when the selection or a point in hand changes, `on_change()`
    once when the mouse lets go of a changed ramp (or a key changed it)."""

    def __init__(self, z, keys, span: float, on_pick, on_change, name: str, ends=("root", "tip"),
                 max_keys: int = R.KEYS_MAX) -> None:
        super().__init__()
        self.max_keys = max_keys
        self.z, self.span, self.on_pick, self.on_change, self.ends = z, span, on_pick, on_change, ends
        self.pts = points(keys)
        self.sel: list[int] = [0]           # the last one is the point the fields show
        self.keep_order = self.gray = False
        self._drag: dict | None = None
        self._hover: int | None = None
        self._curve: tuple = (None, [])
        self.setMinimumWidth(z.px(120))
        self.set_height(HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(True)
        self.setAccessibleName(name)

    def set_height(self, height: int) -> None:
        self.setFixedHeight(self.z.px(height))

    @property
    def keys(self) -> list[list]:
        """As stored (`ramp_curve.key`)."""
        return [R.key(*p) for p in self.pts]

    @property
    def full(self) -> bool:
        return len(self.pts) >= self.max_keys

    @property
    def current(self) -> int:
        return self.sel[-1] if self.sel else 0

    def show_keys(self, keys) -> None:
        """Other points on the same widget; points in hand stay in hand."""
        new = points(keys)
        if self._drag is not None or new == self.pts:
            return
        self.pts = new
        self.span = max(self.span, new[-1][0])
        self.sel = [i for i in self.sel if i < len(new)] or [len(new) - 1]
        self.update()
        self.on_pick()

    # ---- places ----
    def area(self) -> QRectF:
        z = self.z
        return QRectF(self.rect()).adjusted(z.px(9), z.px(7), -z.px(9), -z.px(17))

    def to_px(self, p) -> QPointF:
        r = self.area()
        return QPointF(r.left() + min(1.0, p[0] / self.span) * r.width(), r.bottom() - p[1] * r.height())

    def from_px(self, q: QPointF) -> list[float]:
        r = self.area()
        u = min(1.0, max(0.0, (q.x() - r.left()) / max(r.width(), 1))) * self.span
        v = min(1.0, max(0.0, (r.bottom() - q.y()) / max(r.height(), 1)))
        return [round(u, 4), round(v, 4)]

    def handle_rect(self, p) -> QRectF:
        z, x = self.z, self.to_px(p).x()
        return QRectF(x - z.px(6), self.area().bottom() + z.px(2), z.px(12), z.px(13))

    def hit(self, q: QPointF) -> tuple[int | None, bool]:
        """(a point or its handle under the mouse, whether it is the handle); of points together, the one in hand first."""
        z = self.z
        order = sorted(range(len(self.pts)), key=lambda i: (i not in self.sel, -i))
        near = [(math.hypot(*(self.to_px(self.pts[i]) - q).toTuple()), n, i) for n, i in enumerate(order)]
        d, _n, i = min(near)
        if d <= z.px(7):
            return i, False
        if q.y() > self.area().bottom() + z.px(1):
            for i in order:
                if self.handle_rect(self.pts[i]).adjusted(-z.px(3), -z.px(2), z.px(3), z.px(4)).contains(q):
                    return i, True
            return None, True
        return None, False

    def curve(self) -> list[tuple[float, float]]:
        keys = self.keys
        if self._curve[0] != keys:
            self._curve = (keys, R.samples(keys, 2e-3))
        return self._curve[1]

    # ---- the selection ----
    def pick(self, sel: list[int]) -> None:
        self.sel = [i for i in sel if 0 <= i < len(self.pts)] or [min(self.current, len(self.pts) - 1)]
        self.update()
        self.on_pick()

    def _resort(self) -> None:
        """Points in order of position, the ones in hand still in hand."""
        held = [self.pts[i] for i in self.sel]
        self.pts.sort(key=lambda p: p[0])
        self.sel = [next(i for i, p in enumerate(self.pts) if p is h) for h in held]

    # ---- changes: each ends in one on_change ----
    def _changed(self) -> None:
        self._resort()
        self.update()
        self.on_pick()
        self.on_change()

    def _insert(self, u: float, v: float | None = None) -> None:
        """A point with the interpolation of the segment it falls in; no value: the curve's there. Not written yet."""
        at = sum(p[0] <= u for p in self.pts)
        if v is None:
            v = round(min(1.0, max(0.0, R.curve(self.keys)(u))), 4)
        self.pts.insert(at, [u, v, self.pts[max(at - 1, 0)][2]])
        self.sel = [at]

    def add_after(self) -> None:
        """Add Point: between the point in hand and the next (the last one: the one before), on the curve."""
        n = len(self.pts)
        if self.full:
            return
        if n == 1:
            u = self.span if self.pts[0][0] < self.span / 2 else 0.0
        else:
            i = min(self.current, n - 2)
            u = round((self.pts[i][0] + self.pts[i + 1][0]) / 2, 4)
        self._insert(u)
        self._changed()

    def remove(self) -> None:
        """Remove Point: the points in hand; a ramp keeps one."""
        gone = set(self.sel)
        if len(gone) >= len(self.pts):
            gone.discard(min(gone))
        if not gone:
            return
        self.pts = [p for i, p in enumerate(self.pts) if i not in gone]
        self.sel = [min(min(gone), len(self.pts) - 1)]
        self._changed()

    def set_basis(self, basis: str, which=None) -> None:
        """`which` points (None: all) to an interpolation."""
        hit = [p for i, p in enumerate(self.pts) if (which is None or i in which) and p[2] != basis]
        for p in hit:
            p[2] = basis
        if hit:
            self._changed()

    def edit(self, i: int, place: int, value: float) -> None:
        """A point's position (0) or value (1)."""
        if abs(self.pts[i][place] - value) > 1e-9:
            self.pts[i][place] = value
            self._changed()

    def reverse(self) -> None:
        """Reverse Domain: the curve mirrored, so a point's interpolation goes with its segment."""
        n = len(self.pts)
        bases = [self.pts[n - 2 - j][2] if j < n - 1 else self.pts[-1][2] for j in range(n)]
        self.sel = [n - 1 - i for i in self.sel]
        self.pts = [[round(self.span - p[0], 6), p[1], b] for p, b in zip(reversed(self.pts), bases)]
        self._changed()

    def complement(self) -> None:
        for p in self.pts:
            p[1] = round(1.0 - p[1], 6)
        self._changed()

    def load(self, keys) -> None:
        self.pts, self.sel = points(keys), [0]
        self._changed()

    # ---- the mouse ----
    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton:
            return
        q, mods = e.position(), e.modifiers()
        alt, ctrl, shift = (bool(mods & m) for m in (Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.ControlModifier,
                                                     Qt.KeyboardModifier.ShiftModifier))
        i, on_handle = self.hit(q)
        new = False
        if i is None and alt:
            self._drag = {"box": QRectF(q, q), "from": q}
            return
        if i is None and self.full:
            return
        if i is None:
            u, v = self.from_px(q)
            self._insert(u, None if ctrl or on_handle else v)
            i, new, ctrl = self.current, True, False
        elif shift:
            a = self.current
            self.sel = [k for k in range(min(a, i), max(a, i) + 1) if k != i] + [i]
        elif not ctrl:
            self.sel = [k for k in self.sel if k != i] + [i] if i in self.sel else [i]
        self._drag = {"from": q, "handle": on_handle and not new, "at": i, "ctrl": ctrl, "alt": alt, "moved": False,
                      "new": new, "pts": [list(p) for p in self.pts], "sel": list(self.sel), "was": i in self.sel}
        self.update()
        self.on_pick()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        d, q = self._drag, e.position()
        if d is None:
            i = self.hit(q)[0]
            if i != self._hover:
                self._hover = i
                self.update()
            return
        if "box" in d:
            d["box"] = QRectF(d["from"], q).normalized()
            self.update()
            return
        step = q - d["from"]
        if not d["moved"]:
            if math.hypot(step.x(), step.y()) < 3:
                return
            d["moved"] = True
            if d["at"] not in d["sel"]:
                d["sel"] = [d["at"]]
        self._move(step)
        self.update()
        self.on_pick()

    def _move(self, step: QPointF) -> None:
        """The points in hand `step` px from where the drag began, as one: the first at an edge stops them all."""
        d, r = self._drag, self.area()
        was = d["pts"]
        pts = [list(p) for p in was]
        hand = set(d["sel"])
        roles = tangents(was)
        if not d["ctrl"]:       # a Bezier point takes its handles along
            hand |= {t for t, a in roles.items() if a in hand}
        dx, dy = step.x(), step.y()
        if d["alt"]:
            dx, dy = (dx, 0.0) if abs(dx) >= abs(dy) else (0.0, dy)
        du, dv = dx / max(r.width(), 1) * self.span, 0.0 if d["handle"] else -dy / max(r.height(), 1)
        ends = [i for i in hand if i not in roles or i in d["sel"]]     # a handle carried along stops nothing
        lo_u, hi_u = -min(was[i][0] for i in ends), self.span - max(was[i][0] for i in ends)
        if self.keep_order:
            rest = [k for k in range(len(was)) if k not in hand]
            for i in ends:
                lo_u = max([lo_u] + [was[k][0] - was[i][0] for k in rest if k < i])
                hi_u = min([hi_u] + [was[k][0] - was[i][0] for k in rest if k > i])
        lo_v, hi_v = -min(was[i][1] for i in ends), 1.0 - max(was[i][1] for i in ends)
        du, dv = min(max(du, lo_u), hi_u), min(max(dv, lo_v), hi_v)
        for i in hand:
            if du:
                pts[i][0] = round(min(max(was[i][0] + du, 0.0), self.span), 4)
            if dv:
                pts[i][1] = round(min(max(was[i][1] + dv, 0.0), 1.0), 4)
        for t, a in roles.items():      # a handle stays between its segment's two points
            c = a if a < t else a - 3
            if pts[c][0] <= pts[c + 3][0]:
                pts[t][0] = min(max(pts[t][0], pts[c][0]), pts[c + 3][0])
        at = d["at"]
        if at in roles and len(d["sel"]) == 1 and not d["ctrl"]:
            self._swing(pts, roles, at)
        self.pts, self.sel = pts, list(d["sel"])
        self._resort()

    def _swing(self, pts, roles, t: int) -> None:
        """The other handle of a Bezier point turns with the one in hand, its length kept."""
        a = roles[t]
        pair = next((k for k, b in roles.items() if b == a and k != t), None)
        if pair is None:
            return
        r = self.area()
        sx, sy = max(r.width(), 1) / self.span, max(r.height(), 1)
        x, y = (pts[a][0] - pts[t][0]) * sx, (pts[a][1] - pts[t][1]) * sy
        size = math.hypot(x, y)
        if size < 1e-6:
            return
        arm = math.hypot((pts[pair][0] - pts[a][0]) * sx, (pts[pair][1] - pts[a][1]) * sy)
        c = a if a < pair else a - 3
        pts[pair][0] = round(min(max(pts[a][0] + x / size * arm / sx, pts[c][0]), pts[c + 3][0]), 4)
        pts[pair][1] = round(min(max(pts[a][1] + y / size * arm / sy, 0.0), 1.0), 4)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        d = self._drag
        if d is None or e.button() != Qt.MouseButton.LeftButton:
            return
        self._drag = None
        if "box" in d:
            self.pick([i for i, p in enumerate(self.pts) if d["box"].contains(self.to_px(p))] or self.sel)
            return
        if d["ctrl"] and not d["moved"]:
            i = d["at"]
            self.pick([k for k in self.sel if k != i] if d["was"] else self.sel + [i])
            return
        self.update()
        if d["new"] or self.pts != d["pts"]:
            self.on_change()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = None
        self.update()
        super().leaveEvent(e)

    def contextMenuEvent(self, e) -> None:  # noqa: N802
        i = self.hit(QPointF(e.pos()))[0]
        if i is not None and i not in self.sel:
            self.pick([i])
        self.menu().exec(e.globalPos())

    def menu(self) -> QMenu:
        z, m = self.z, QMenu(self)
        sub = QMenu("Set interpolation on selected points", m)
        for b, label in R.BASES.items():
            sub.addAction(basis_icon(b, z.px(16)), label).triggered.connect(
                lambda _c=False, b=b: self.set_basis(b, set(self.sel)))
        m.addMenu(sub)
        gone = m.addAction("Delete selected points")
        gone.triggered.connect(lambda _c=False: self.remove())
        gone.setEnabled(len(self.pts) > 1)
        m.addSeparator()
        for text, on, act in (("Grayscale view", self.gray, self.set_gray),
                              ("Prevent points from reordering", self.keep_order, self._set_order)):
            a = m.addAction(text)
            a.setCheckable(True)
            a.setChecked(on)
            a.triggered.connect(act)
        return m

    def _set_order(self, on: bool) -> None:
        self.keep_order = bool(on)
        self.on_pick()

    def set_gray(self, on: bool) -> None:
        self.gray = bool(on)
        self.update()
        self.on_pick()

    # ---- the keys ----
    KEYS = (Qt.Key.Key_Delete, Qt.Key.Key_Backspace, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)
    TANGENT_KEYS = (Qt.Key.Key_0, Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down)

    def event(self, e) -> bool:
        # before the panel's own shortcuts
        if e.type() == QEvent.Type.ShortcutOverride and e.key() in self.KEYS + self.TANGENT_KEYS:
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        k = e.key()
        if k in self.KEYS[:2]:
            self.remove()
        elif k in self.KEYS[2:]:
            at = self.current + (1 if k == Qt.Key.Key_PageDown else -1)
            self.pick([min(max(at, 0), len(self.pts) - 1)])
        elif k in self.TANGENT_KEYS:
            self._tangent_key(k)
        else:
            super().keyPressEvent(e)

    def _arm(self, t: int, a: int) -> tuple[float, float]:
        return self.pts[t][0] - self.pts[a][0], self.pts[t][1] - self.pts[a][1]

    def _tangent_key(self, k) -> None:
        """Houdini's Bezier keys: 0 makes the handles in hand flat; left / right take the length, down / up the angle, of
        the handle before / after."""
        roles = tangents(self.pts)
        order, before = sorted(roles), [list(p) for p in self.pts]
        for t in order:
            a = roles[t]
            if t not in self.sel and a not in self.sel:
                continue
            if k == Qt.Key.Key_0:
                self.pts[t][1] = self.pts[a][1]
                continue
            j = order.index(t) + (-1 if k in (Qt.Key.Key_Left, Qt.Key.Key_Down) else 1)
            if not 0 <= j < len(order):
                continue
            (u, v), (ou, ov) = self._arm(t, a), self._arm(order[j], roles[order[j]])
            size, other = math.hypot(u, v), math.hypot(ou, ov)
            if size < 1e-9 or other < 1e-9:
                continue
            if k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                u, v = u / size * other, v / size * other
            else:
                side = 1.0 if (order[j] > roles[order[j]]) == (t > a) else -1.0
                u, v = ou / other * size * side, ov / other * size * side
            c = a if a < t else a - 3
            self.pts[t][0] = round(min(max(self.pts[a][0] + u, self.pts[c][0]), self.pts[c + 3][0]), 4)
            self.pts[t][1] = round(min(max(self.pts[a][1] + v, 0.0), 1.0), 4)
        if self.pts != before:
            self._changed()

    # ---- drawing ----
    def paintEvent(self, _e) -> None:  # noqa: N802
        z, p, r = self.z, QPainter(self), self.area()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        curve = [(min(1.0, u / self.span), min(1.0, max(0.0, v))) for u, v in self.curve() if u <= self.span * 1.000001]
        curve = curve or [(0.0, self.pts[0][1])]
        p.setPen(Qt.PenStyle.NoPen)
        if self.gray:
            g = QLinearGradient(r.topLeft(), r.topRight())
            for u, v in curve[::max(1, len(curve) // 200)] + curve[-1:]:
                g.setColorAt(max(0.0, u), QColor.fromRgbF(v, v, v))
            p.setBrush(g)
            p.drawRect(r)
        else:
            p.setBrush(QColor(BG_RAISED))
            p.drawRect(r)
            for f in (0.25, 0.5, 0.75):
                p.fillRect(QRectF(round(r.left() + f * r.width()), r.top(), 1, r.height()), QColor(_ui().ROW_LINE))
            line = [QPointF(r.left() + u * r.width(), r.bottom() - v * r.height()) for u, v in curve]
            line = [QPointF(r.left(), line[0].y()), *line, QPointF(r.right(), line[-1].y())]
            path = QPainterPath()
            path.addPolygon(QPolygonF([QPointF(r.left(), r.bottom()), *line, QPointF(r.right(), r.bottom())]))
            fill = QColor(ACCENT)
            fill.setAlphaF(0.33)
            p.fillPath(path, fill)
            p.setPen(QPen(QColor(ACCENT), max(1.5, z.px(1.5))))
            p.drawPolyline(QPolygonF(line))
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r)
        self._words(p, r)
        roles = {} if self.gray else tangents(self.pts)
        p.setPen(QPen(QColor(TANGENT), max(1, z.px(1))))
        for t, a in roles.items():
            p.drawLine(self.to_px(self.pts[t]), self.to_px(self.pts[a]))
        order = sorted(range(len(self.pts)), key=lambda i: (i in self.sel, i))
        for i in order:
            self._handle(p, i)
        for i in order if not self.gray else ():
            self._point(p, i, i in roles)
        if self._drag and "box" in self._drag:
            p.setPen(QPen(QColor(SELECTED), 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self._drag["box"])
        p.end()

    def _words(self, p, r) -> None:
        """root and tip in the curve's lower corners: the handles stand where the words would go under it."""
        if self.gray or not self.ends:
            return
        z = self.z
        f = z.font("body")
        f.setPixelSize(z.px(13))
        p.setFont(f)
        box = r.adjusted(z.px(9), 0, -z.px(9), -z.px(2))
        p.setPen(QColor(TEXT_LABEL))
        for side, word in ((Qt.AlignmentFlag.AlignLeft, self.ends[0]), (Qt.AlignmentFlag.AlignRight, self.ends[1])):
            p.drawText(box, side | Qt.AlignmentFlag.AlignBottom, word)

    def _point(self, p, i: int, tangent: bool) -> None:
        z, q = self.z, self.to_px(self.pts[i])
        size = z.px(7) / 2
        if i in self.sel or i == self._hover:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(SELECTED if i in self.sel else TEXT_LABEL))
            p.drawEllipse(q, size + z.px(2), size + z.px(2))
        p.setPen(QPen(QColor(TANGENT if tangent else BG_APP), max(1, z.px(1))))
        p.setBrush(QColor(BG_APP) if tangent else _blend(TEXT_PRIMARY, TINTS[self.pts[i][2]], 0.4))
        p.drawEllipse(q, size, size)

    def _handle(self, p, i: int) -> None:
        z, h = self.z, self.handle_rect(self.pts[i])
        mid = h.center()
        outer = QColor(SELECTED if i in self.sel else TEXT_LABEL)
        v = self.pts[i][1]
        fill = QColor.fromRgbF(v, v, v) if self.gray else QColor(TEXT_PRIMARY)
        p.setPen(Qt.PenStyle.NoPen)
        for c, w in ((outer.lighter(120) if i == self._hover else outer, 0), (QColor("#000000"), z.px(2)), (fill, z.px(3))):
            b = h.adjusted(w, w, -w, -w)
            p.setBrush(c)
            p.drawPolygon(QPolygonF([QPointF(mid.x(), b.top()), QPointF(b.right(), mid.y()), b.bottomRight(), b.bottomLeft(),
                                     QPointF(b.left(), mid.y())]))


class RampEditor(QWidget):
    """The whole ramp parameter. `title`: the widget in its upper left corner; `commit(ramp)`: one write a change;
    `presets`: the panel's own, {name: (ramp, tooltip)}, first in the gear's menu, which marks the one the ramp is (none while
    `unset`: what is shown is nobody's value, or not everybody's); `label_px`, `gap_px`: the panel's label column and what lies
    between it and the fields, to line up with them; `keep`: a name under which the panel
    holds the points in hand and the view, for a page that is made again after every write."""

    WORDS = {"point": "Point No.", "position": "Position", "value": "Value", "basis": "Interpolation"}
    TIPS = {"point": "The point the fields below show", "position": "The point's place along the ramp",
            "value": "The point's height", "basis": "How the curve goes from this point to the next"}

    def __init__(self, ui, ramp: dict, span_cm: float, commit, title: QWidget | None = None, name: str = "Ramp",
                 presets: dict | None = None, tip: str = "", label_px: int = 0, gap_px: int = 0, ends=("root", "tip"),
                 max_keys: int = R.KEYS_MAX, keep: str = "") -> None:
        super().__init__()
        U = _ui()
        self.ui, self.z, self.unit, self.name = ui, ui.z, ramp.get("unit", "share"), name
        self._commit, self._presets, self._filling, self.unset = commit, presets or {}, False, False
        z = self.z
        prefs = U.load_prefs()
        self._open, self._tall = bool(prefs.get("ramp_controls", True)), bool(prefs.get("ramp_tall", False))
        span = max(float(span_cm), float(ramp["keys"][-1][0])) if self.unit == "cm" else 1.0
        self.field = RampField(z, ramp["keys"], span, self._fill, self._send, name, ends, max_keys)
        self._kept = ui.__dict__.setdefault("_ramp_views", {}).setdefault(keep, {}) if keep else {}
        self.field.sel = [i for i in self._kept.get("sel", ()) if i < len(self.field.pts)] or [0]
        self.field.gray, self.field.keep_order = self._kept.get("gray", False), self._kept.get("order", False)
        self.field.setToolTip((tip + "\n\n" if tip else "") + MOUSE_TIP)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(z.px(2))
        lay.addLayout(self._head(title))
        body = QHBoxLayout()
        body.setSpacing(z.px(4))
        body.addLayout(self._side())
        body.addWidget(self.field, 1)
        lay.addLayout(body)
        self.controls = self._controls(label_px, gap_px or z.px(8))
        lay.addWidget(self.controls)
        self._show_parts()
        self._fill()

    # ---- parts ----
    def _head(self, title: QWidget | None) -> QHBoxLayout:
        z, head = self.z, QHBoxLayout()
        head.setSpacing(z.px(2))
        if title is not None:
            head.addWidget(title, 1)
        else:
            head.addStretch(1)
        self.all_btn = self._tool("CHANNELS_linear", "ramp-linear", "Interpolation for all points", None)
        menu = QMenu(self.all_btn)
        for b, label in R.BASES.items():
            menu.addAction(basis_icon(b, z.px(16)), label).triggered.connect(lambda _c=False, b=b: self.field.set_basis(b))
        self._menu_button(self.all_btn, menu)
        self.reverse_btn = self._tool("BUTTONS_ramp_flip_x", "ramp-flip-x", "Reverse domain: the curve mirrored, end to end",
                                      self.field.reverse)
        self.complement_btn = self._tool("BUTTONS_ramp_flip_y", "ramp-flip-y",
                                         "Complement ramp: every value becomes 1 minus it", self.field.complement)
        self.preset_btn = self._tool("BUTTONS_gear", "ramp-gear", "Presets", None)
        self._menu_button(self.preset_btn, self._preset_menu())
        self.gray_btn = self._tool("COP2_ramp", "ramp-gray", "Grayscale view: the values as a gradient", None)
        self.gray_btn.setCheckable(True)
        self.gray_btn.clicked.connect(self.field.set_gray)
        for b in (self.all_btn, self.reverse_btn, self.complement_btn, self.preset_btn, self.gray_btn):
            head.addWidget(b)
        return head

    def _side(self) -> QVBoxLayout:
        side = QVBoxLayout()
        side.setSpacing(0)
        self.remove_btn = self._tool("BUTTONS_delete", "ramp-remove", "Remove point (Del)", self.field.remove)
        self.add_btn = self._tool("BUTTONS_plus", "ramp-add", "Add point: after the selected one", self.field.add_after)
        self.open_btn = self._tool("BUTTONS_show_controls", "ramp-shut", "Show controls", self._toggle_open)
        self.tall_btn = self._tool("BUTTONS_restore_mini", "ramp-tall", "Maximize ramp", self._toggle_tall)
        for pair in ((self.remove_btn, self.add_btn), (self.open_btn, self.tall_btn)):
            row = QHBoxLayout()
            row.setSpacing(0)
            for b in pair:
                row.addWidget(b)
            side.addLayout(row)
        side.addStretch(1)
        return side

    def _controls(self, label_px: int, gap: int) -> QWidget:
        U, z = _ui(), self.z
        box = QWidget()
        cl = QVBoxLayout(box)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(z.px(2))
        metrics = QFontMetrics(z.font("body"))
        width = max([metrics.horizontalAdvance(w) + z.px(6) for w in self.WORDS.values()] + [label_px])
        self._rows: dict[str, tuple] = {}
        for key, label in self.WORDS.items():
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(z.px(8))
            lab = U._label(label, "body")
            lab.setProperty("parmlabel", True)
            lab.setFixedWidth(width)
            lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            hl.addWidget(lab)
            hl.addSpacing(gap - hl.spacing())
            cl.addWidget(row)
            if key == "basis":
                self.basis = U._Combo()
                for b, text in R.BASES.items():
                    self.basis.addItem(basis_icon(b, z.px(16)), text, b)
                self.basis.setAccessibleName(f"{self.name}: {label}")
                self.basis.setToolTip(self.TIPS[key])
                self.basis.setMinimumWidth(z.px(100))
                self.basis.setMaximumWidth(z.px(210))
                self.basis.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                self.basis.currentIndexChanged.connect(self._basis_picked)
                hl.addWidget(self.basis, 1000)
                hl.addStretch(1)
                continue
            f = QLineEdit()
            f.setFixedSize(z.px(72), max(24, z.px(27)))
            f.setProperty("value", True)
            f.setToolTip(self.TIPS[key])
            f.setAccessibleName(f"{self.name}: {label}")
            f.editingFinished.connect(lambda k=key: self._typed(k))
            s = U._Slider()
            s.setMinimumWidth(z.px(40))
            s.setAccessibleName(f"{self.name}: {label} slider")
            s.valueChanged.connect(lambda v, k=key: self._slid(k, v))
            s.sliderReleased.connect(self._let_go)
            hl.addWidget(f)
            hl.addWidget(s, 1)
            self._rows[key] = (f, s)
        return box

    def _tool(self, houdini: str, fallback: str, tip: str, act) -> QToolButton:
        z, b = self.z, QToolButton()
        b.setProperty("flat", True)
        b.setIcon(icon(houdini, fallback, z.px(16)))
        b.setIconSize(QSize(z.px(16), z.px(16)))
        side = max(24, z.px(26))
        b.setFixedSize(side, side)
        b.setToolTip(tip)
        b.setAccessibleName(f"{self.name}: {tip.split(':')[0]}")
        if act is not None:
            b.clicked.connect(lambda _c=False: act())
        return b

    @staticmethod
    def _menu_button(b: QToolButton, menu: QMenu) -> None:
        b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        b.setMenu(menu)
        b.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0; }")

    def _preset_menu(self) -> QMenu:
        m = QMenu(self.preset_btn)
        m.setToolTipsVisible(True)
        self._preset_acts = {}
        for n, (ramp, tip) in self._presets.items():
            a = self._preset_acts[n] = m.addAction(n)
            a.setToolTip(tip)
            a.triggered.connect(lambda _c=False, n=n: self._take_preset(n))
        if self._presets:
            m.addSeparator()
        for n in R.HOUDINI_PRESETS:
            a = self._preset_acts[n] = m.addAction(n)
            a.setToolTip("Houdini's own preset")
            a.triggered.connect(lambda _c=False, n=n: self._take_preset(n))
        m.aboutToShow.connect(self.mark_preset)
        return m

    def _preset_keys(self, name: str) -> list[list]:
        if name in self._presets:
            return self._presets[name][0]["keys"]
        return [R.key(k[0] * self.field.span, k[1], R.basis_of(k)) for k in R.HOUDINI_PRESETS[name]]

    def _take_preset(self, name: str) -> None:
        keys = self._preset_keys(name)
        if self.preset_name(keys) == self.preset_name(self.keys):
            self._send()            # shown already, but maybe from the level above, or not on every lock picked
        else:
            self.field.load(keys)

    def preset_name(self, keys=None) -> str | None:
        """The preset the ramp (or `keys`) is."""
        now = {"unit": self.unit, "keys": self.keys if keys is None else keys}
        return next((n for n in self._preset_acts
                     if R.same(now, {"unit": self.unit, "keys": self._preset_keys(n)}, 1e-4)), None)

    def mark_preset(self) -> None:
        on = self.marked = None if self.unset else self.preset_name()
        z = self.z
        blank = QPixmap(z.px(16), z.px(16))
        blank.fill(Qt.GlobalColor.transparent)
        for n, a in self._preset_acts.items():
            a.setIcon(_ui()._lucide_icon("check", z.px(16)) if n == on else QIcon(blank))

    def _toggle_open(self) -> None:
        self._open = not self._open
        self._keep("ramp_controls", self._open)

    def _toggle_tall(self) -> None:
        self._tall = not self._tall
        self._keep("ramp_tall", self._tall)

    def _keep(self, pref: str, on: bool) -> None:
        """A way of looking, kept for this user; never in the groom."""
        U = _ui()
        U.save_prefs({**U.load_prefs(), pref: on})
        self._show_parts()

    def _show_parts(self) -> None:
        self.controls.setVisible(self._open)
        self.field.set_height(TALL if self._tall else HEIGHT)
        for b, tip, pic in (
                (self.open_btn, "Hide controls", ("BUTTONS_hide_controls", "ramp-open")) if self._open else
                (self.open_btn, "Show controls", ("BUTTONS_show_controls", "ramp-shut")),
                (self.tall_btn, "Minimize ramp", ("BUTTONS_minimize_mini", "ramp-tall")) if self._tall else
                (self.tall_btn, "Maximize ramp", ("BUTTONS_restore_mini", "ramp-tall"))):
            b.setToolTip(tip)
            b.setAccessibleName(f"{self.name}: {tip}")
            b.setIcon(icon(*pic, self.z.px(16)))

    # ---- values ----
    @property
    def keys(self) -> list[list]:
        return self.field.keys

    def show_keys(self, keys) -> None:
        self.field.show_keys(keys)

    def _number(self, key: str) -> float:
        i = self.field.current
        return i + 1 if key == "point" else self.field.pts[i][0 if key == "position" else 1]

    def _text(self, key: str) -> str:
        v = self._number(key)
        return str(v) if key == "point" else numfield.text(v, 4)

    def _limits(self, key: str) -> tuple[float, float]:
        return (1, len(self.field.pts)) if key == "point" else (0.0, self.field.span if key == "position" else 1.0)

    def _fill(self) -> None:
        """The fields on the point in hand."""
        self._filling = True
        n = len(self.field.pts)
        self._kept.update(sel=list(self.field.sel), gray=self.field.gray, order=self.field.keep_order)
        for key, (f, s) in self._rows.items():
            if not (f.hasFocus() and f.isModified()):
                f.setText(self._text(key))
            if s.isSliderDown():
                continue
            if key == "point":
                s.setRange(1, max(n, 2))
                s.setValue(self._number(key))
                s.setEnabled(n > 1)
            else:
                s.setRange(0, STEPS)
                s.setValue(round(self._number(key) / self._limits(key)[1] * STEPS))
        b = self.field.pts[self.field.current][2]
        self.basis.setCurrentIndex(list(R.BASES).index(b))
        self.all_btn.setIcon(basis_icon(b, self.z.px(16)))
        self.remove_btn.setEnabled(n > 1)
        self.add_btn.setEnabled(not self.field.full)
        self.gray_btn.setChecked(self.field.gray)
        self._filling = False

    def _set(self, key: str, v: float) -> None:
        if key == "point":
            self.field.pick([int(v) - 1])
        else:
            self.field.edit(self.field.current, 0 if key == "position" else 1, float(v))

    def _typed(self, key: str) -> None:
        f, shown, label = self._rows[key][0], self._text(key), self.WORDS[key]
        said = f.text().strip()
        f.setModified(False)
        if said == shown:
            return
        v = numfield.parse(said, numfield.units_of("cm") if key == "position" and self.unit == "cm" else ())
        if v is None:
            f.setText(shown)
            self.ui.set_message(numfield.refusal(said, label, shown), error=True)
            return
        v = numfield.whole(v) if key == "point" else v
        lo, hi = self._limits(key)
        kept = min(max(v, lo), hi)
        self._set(key, kept)
        f.setText(self._text(key))
        if kept != v:
            self.ui.set_message(f"{label} goes from {numfield.text(lo)} to {numfield.text(hi)}", warn=True)

    def _slid(self, key: str, at: int) -> None:
        if self._filling:
            return
        if key == "point":
            self.field.pick([at - 1])
            return
        v, f = round(at / STEPS * self._limits(key)[1], 4), self.field
        if not self._rows[key][1].isSliderDown():       # a keyboard step
            self._set(key, v)
            return
        if f._drag is None:
            f._drag = {"pts": [list(p) for p in f.pts]}
        f.pts[f.current][0 if key == "position" else 1] = v
        f._resort()
        f.update()
        self._fill()

    def _let_go(self) -> None:
        d, self.field._drag = self.field._drag, None
        if d is not None and d["pts"] != self.field.pts:
            self._send()
        self._fill()

    def _basis_picked(self, i: int) -> None:
        if not self._filling:
            self.field.set_basis(self.basis.itemData(i), {self.field.current})

    def _send(self) -> None:
        ramp = {"unit": self.unit, "keys": self.keys}
        QTimer.singleShot(0, lambda: self._commit(ramp))


__all__ = ["RampEditor", "RampField", "points", "tangents", "basis_icon"]
