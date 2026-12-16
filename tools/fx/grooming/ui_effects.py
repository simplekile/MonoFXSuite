"""
MONO Grooming panel: the effects stack (v0.3), the view's part. The controller's part is `effects_panel.py`.

Mockup A of t107 (the user's pick, 2026-12-03, with C's selection across tabs): the left column has two tabs,
**Locks** (today's tree) and **Effects** (the stack); Properties show what is selected in either, the same layout at
every width. Painter's layer stack with filters:
  - one row per effect, top acts last: eye (Alt+click solos), S (solo, view only), the kind's icon, name, scope chip,
    a warning (dense curl), opacity (drag sideways, double-click types), grip (drag to reorder);
  - base effects at the bottom: Section shape pinned (padlock, no grip), Clump, the Lock tilt divider, Length, Frizz;
  - mask rows under their effect: eye, black / white swatch (paint) or grey (fill), name, blend, opacity;
  - the head's tools: Add (menu), Add mask (menu), Duplicate, Up, Down, Delete; Del deletes, F2 renames;
  - with a lock row selected on the Locks tab, the effects that do not reach it are dimmed ("not here").
Properties of an effect: its own parameters, Strength and spread (Opacity / Amount / Variation / Seed), Influence
(Scope, Masks, the ramp along the strand); Curl adds its cost bar (Q16 B); Section shape adds the keys along the lock,
the presets, the star-shaped outline editor, Aspect and Override mesh. A mask row shows the density layers' own mask
properties (`ui_layers.layer_props`) under its Blend / Opacity. A lock's properties gain the Section row and "Effects
on this lock".

Rows are widgets in a scroll area (a stack is a few rows, not a tree of hundreds); their look comes from the window's
sheet (`sheet`), prefixed with its objectName as every rule of this panel is.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QBoxLayout, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QSizePolicy, QToolButton,
                               QVBoxLayout, QWidget)

from tools.fx.auto_material.ui import (ACCENT, BG_APP, BG_RAISED, LINE, LUCIDE, STATUS_COLORS, TEXT_LABEL, TEXT_META,
                                       TEXT_PRIMARY, _lucide_pixmap)
from tools.fx.grooming import config
from tools.fx.grooming import limits
from tools.fx.grooming import numfield
from tools.fx.grooming import ui_look as K
from tools.fx.grooming.effects_panel import SEL_EFFECT, SEL_EFFECT_MASK, SHAPE_LABELS, SHAPE_TIPS

# Kind icons (Lucide's 24-unit box; drawn here for the effect kinds, as t107's mockups did)
ICONS = {
    "fx-curl": '<path d="M12 12a1 1 0 1 1 1-1 3 3 0 0 1-3 3 5 5 0 0 1-5-5 7 7 0 0 1 7-7 9 9 0 0 1 9 9"/>',
    "fx-kink": '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    "fx-frizz": '<path d="M9.94 14.06 4 20M14 4l-1 4 4 1-4 1 1 4-1-4-4 1 4-1z"/><path d="M19 13v4M17 15h4"/>',
    "fx-length": '<circle cx="6" cy="6" r="3"/><path d="M8.12 8.12 12 12"/><path d="M20 4 8.12 15.88"/>'
                 '<circle cx="6" cy="18" r="3"/><path d="M14.8 14.8 20 20"/>',
    "fx-bend": '<path d="M5 3v5a11 11 0 0 0 11 11h4"/><path d="m17 15 4 4-4 4"/>',
    "fx-clump": '<path d="M5 21c0-6 7-6 7-12"/><path d="M19 21c0-6-7-6-7-12"/><path d="M12 21V3"/>',
    "fx-section": '<path d="M12 2l3.1 6.3 6.9 1-5 4.9 1.2 6.8L12 17.8 5.8 21l1.2-6.8-5-4.9 6.9-1z"/>',
    "fx-tilt": '<ellipse cx="12" cy="12" rx="9" ry="4"/><path d="M12 3v18"/>',
    "fx-grip": '<circle cx="9" cy="6" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="9" cy="18" r="1"/>'
               '<circle cx="15" cy="6" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="15" cy="18" r="1"/>',
    "fx-mask": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="12" cy="12" r="5"/>',
    "fx-copy": '<rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10'
               'c1.1 0 2 .9 2 2"/>',
    "fx-up": '<path d="m18 15-6-6-6 6"/>',
    "fx-down": '<path d="m6 9 6 6 6-6"/>',
    "fx-mirror": '<path d="M8 3H5a2 2 0 0 0-2 2v14c0 1.1.9 2 2 2h3"/><path d="M16 3h3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-3"/>'
                 '<path d="M12 20v2M12 14v2M12 8v2M12 2v2"/>',
    "fx-smooth": '<path d="M3 17c3-8 6-10 9-10s6 2 9 10"/>',
    "fx-auto": '<rect x="4" y="7" width="16" height="10" rx="1"/><path d="M8 7v10M16 7v10" stroke-dasharray="2 2"/>',
    "fx-ellipse": '<ellipse cx="12" cy="12" rx="9" ry="7"/>',
    "fx-box": '<rect x="3" y="5" width="18" height="14" rx="3"/>',
    "fx-diamond": '<path d="M12 3 21 12 12 21 3 12z"/>',
    "fx-star": '<path d="M12 2l3.1 6.3 6.9 1-5 4.9 1.2 6.8L12 17.8 5.8 21l1.2-6.8-5-4.9 6.9-1z"/>',
    "fx-drawn": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "fx-influence": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    "fx-tab-effects": '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0'
                      ' 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1'
                      ' 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>',
    "fx-tab-locks": '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58'
                    '-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22'
                    ' 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
    "fx-trash": '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/>'
                '<path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "fx-plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    "fx-minus": '<path d="M5 12h14"/>',
    "fx-check": '<path d="M20 6 9 17l-5-5"/>',
    "fx-alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/>'
                '<path d="M12 17h.01"/>',
    "fx-lock": '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "fx-brush": '<path d="m9.06 11.9 8.07-8.06a2.85 2.85 0 1 1 4.03 4.03l-8.06 8.08"/><path d="M7.07 14.94c-1.66 0-3'
                ' 1.35-3 3.02 0 1.33-2.5 1.52-2 2.02 1.08 1.1 2.49 2.02 4 2.02 2.2 0 4-1.8 4-4.04a3.01 3.01 0 0'
                ' 0-3-3.02z"/>',
    "fx-fill": '<path d="m19 11-8-8-8.6 8.6a2 2 0 0 0 0 2.8l5.2 5.2c.8.8 2 .8 2.8 0L19 11Z"/><path d="m5 2 5 5"/>',
    # solo (W1, defect 9: the "S" text drew an empty square in Houdini): Lucide's headphones, the usual solo glyph
    "fx-solo": '<path d="M3 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a9 9 0 0 1 18 0v7a2 2 0 0 1-2 2h-1'
               'a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3"/>',
    "fx-reset": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
}
for _k, _v in ICONS.items():
    LUCIDE.setdefault(_k, _v)

KIND_ICON = {k: f"fx-{k}" for k in ("curl", "kink", "frizz", "length", "bend", "clump", "section", "tilt")}
PRESET_ICON = {"auto": "fx-auto", "ellipse": "fx-ellipse", "box": "fx-box", "diamond": "fx-diamond", "star": "fx-star",
               "drawn": "fx-drawn"}
WARN = STATUS_COLORS["pinned"]
OK = STATUS_COLORS["ok"]
ROW_H = 34                  # px at 1: an effect / mask row (24 px targets inside it)
DIVIDER_H = 28
CHIP_BORDER = "rgba(163, 163, 174, 0.7)"   # TEXT_LABEL at 70 % (t107: 45 % was 2.46:1, 70 % is 4.15:1)


def _ui():
    from tools.fx.grooming import ui
    return ui


def _pix(name: str, size: int, color: str) -> QLabel:
    lab = QLabel()
    lab.setPixmap(_lucide_pixmap(name, size, color, 2.0))
    lab.setFixedSize(size, size)
    return lab


def sheet(z) -> str:
    """The stack's rules, appended to the window's sheet (`GroomingUI._apply_size`)."""
    U = _ui()
    p = z.px
    b = K._border_px(z.scale)
    return f"""
    {U.ROOT} QWidget#FxTabs {{ background-color: {U.PANE}; }}
    {U.ROOT} QFrame#FxRow {{ background-color: {U.PANE}; border: none; border-bottom: 1px solid {U.ROW_LINE}; }}
    {U.ROOT} QFrame#FxRow:hover {{ background-color: {K.FLAT_HOVER}; }}
    {U.ROOT} QFrame#FxRow[selected="true"] {{ background-color: {U.SELECTED}; }}
    {U.ROOT} QFrame#FxRow[selected="true"]:hover {{ background-color: {K.SELECTED_HOVER}; }}
    {U.ROOT} QFrame#FxDivider {{ background-color: {U.PANE}; border: none; border-bottom: 1px solid {U.ROW_LINE}; }}
    {U.ROOT} QFrame#FxDivider[selected="true"] {{ background-color: {U.SELECTED}; }}
    {U.ROOT} QFrame#FxDividerLine {{ background: {U.SEPARATOR}; border: none; }}
    {U.ROOT} QWidget#FxList {{ background-color: {U.PANE}; }}
    {U.ROOT} QScrollArea#FxScroll {{ background-color: {U.PANE}; border: none; }}
    {U.ROOT} QWidget#FxViewport {{ background-color: {U.PANE}; }}
    {U.ROOT} QWidget#FxStatus {{ background: transparent; }}
    {U.ROOT} QLabel#FxChip {{ color: {TEXT_LABEL}; border: {b}px solid {CHIP_BORDER};
        border-radius: {p(5)}px; padding: 0px {p(6)}px; font-size: {p(13)}px; font-weight: 600; }}
    {U.ROOT} QToolButton#FxSolo {{ background: transparent; border: none; padding: 0px;
        border-radius: {p(5)}px; }}
    {U.ROOT} QToolButton#FxSolo:hover {{ background: {K.FLAT_PRESSED}; }}
    {U.ROOT} QToolButton#FxSolo:checked {{ background: {K.CHECKED}; color: {ACCENT}; }}
    {U.ROOT} QLabel#FxScrub {{ color: {TEXT_PRIMARY}; font-size: {p(14)}px; }}
    {U.ROOT} QLabel#FxScrub[off="true"] {{ color: {U.DIM}; }}
    {U.ROOT} QLabel#FxScrub:hover {{ background: {K.FLAT_PRESSED}; border-radius: {p(4)}px; }}
    {U.ROOT} QFrame#FxDrop {{ background: {ACCENT}; border: none; }}
    {U.ROOT} QToolButton#FxTab {{ background: transparent; border: none; border-bottom: {b}px solid transparent;
        border-radius: 0px; padding: {p(5)}px {p(10)}px; color: {TEXT_LABEL}; font-size: {p(15)}px; }}
    {U.ROOT} QToolButton#FxTab:hover {{ color: {TEXT_PRIMARY}; background: {K.FLAT_HOVER}; }}
    {U.ROOT} QToolButton#FxTab:checked {{ color: {TEXT_PRIMARY}; border-bottom: {b}px solid {ACCENT};
        font-weight: 600; }}
"""


# ---------------------------------------------------------------------------
# A5 (note 63): no Effects tab. The stack shows as each lock row's Guide stack in the tree (`ui_stack.py`); its tools
# are the Layers toolbar's while a Guide cell is picked
# ---------------------------------------------------------------------------
def build_left(ui, tree_pane: QWidget) -> QWidget:
    """The left column is the tree pane alone (the Locks / Effects tabs went with A5)."""
    ui._fx_counts = {"locks": "", "effects": ""}
    ui._fx_rows = {}
    ui._fx_order = []
    ui._fx_data = ([], {})
    return tree_pane


def ui_line() -> QFrame:
    return _ui()._line()


def set_counts(ui, locks: int | None = None, effects: int | None = None) -> None:
    counts = getattr(ui, "_fx_counts", None)
    if counts is None:
        return
    if locks is not None:
        counts["locks"] = f"{locks}"
    if effects is not None:
        counts["effects"] = f"{effects}"


def show_effects_tab(ui) -> None:
    """The Effects menu: the picked row's Guide cell opens."""
    ui._fire("open_effect")


def show_effects(ui, rows: list[dict], head: dict) -> None:
    """The stack as the controller gives it (top first): kept for the drag's order and the tools; the rows themselves
    are the tree's (`ui_stack.show_guides`)."""
    ui._fx_data = (rows, head)
    ui._fx_order = [r["id"] for r in rows]
    _head_state(ui, head)


def _head_state(ui, head: dict) -> None:
    """The shelf's target and Solo off: what changes with the selection."""
    solo_bar = getattr(ui, "_fx_solo_bar", None)
    if solo_bar is not None:
        solo_bar.setVisible(bool(head.get("solo")))
        solo_bar.setToolTip(head.get("solo_note") or "Every effect that is on runs again")
        ui._tree_head.fit()        # with the shelf hidden the line holds Solo off alone
    set_counts(ui, effects=head.get("count", len(getattr(ui, "_fx_order", []))))
    from tools.fx.grooming import ui_shelf
    ui_shelf.set_target(ui)


def set_selection(ui, selection: tuple[str, tuple]) -> None:
    kind, ids = selection
    ui._fx_selected = (kind, ids[0]) if kind in (SEL_EFFECT, SEL_EFFECT_MASK) and ids else (None, None)


# ---------------------------------------------------------------------------
# Painted editors: the ramp along the strand, the keys along the lock, the outline, the curl's cost
# ---------------------------------------------------------------------------
def _font(z, px: int = 13):
    f = _ui().Sz(z.scale).font("small")
    f.setPixelSize(z.px(px))
    return f


class _Ramp(QWidget):
    """The ramp along the strand (Houdini's Curve Mask): root left, tip right. Click adds a key, drag moves one,
    double-click or Del removes it (two keys at least); one write on release. None = 1 all along."""

    def __init__(self, ui, ramp: dict | None, span_cm: float, commit, height: int = 68, max_keys: int | None = None,
                 keys: list | None = None, tip: str = "", name: str = "Ramp along the strand") -> None:
        super().__init__()
        self._ui, self.z, self._commit = ui, ui.z, commit
        self._max = max_keys or config.EFFECT_RAMP_KEYS[1]
        self.unit = (ramp or {}).get("unit", "share")
        self.keys = [list(k) for k in (ramp or {}).get("keys", keys or [[0.0, 1.0], [1.0, 1.0]])]
        self.span = span_cm if self.unit == "cm" else 1.0
        self.picked: int | None = None
        self._moving = False
        self.setMinimumHeight(self.z.px(height))
        self.setMinimumWidth(self.z.px(140))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setToolTip(tip or "Weight along the strand: click adds a key, drag moves it, double-click or Del removes"
                        " it")
        self.setAccessibleName(name)

    def show_keys(self, keys) -> None:
        """Other keys on the same widget (a refresh in place); a key being dragged stays in hand."""
        new = [list(k) for k in keys]
        if not self._moving and new != self.keys:
            self.keys = new
            if self.picked is not None and self.picked >= len(new):
                self.picked = None
            self.update()

    def _inner(self) -> QRectF:
        z = self.z
        return QRectF(self.rect()).adjusted(z.px(10), z.px(8), -z.px(10), -z.px(18))

    def _to_px(self, k) -> QPointF:
        r = self._inner()
        return QPointF(r.left() + min(1.0, k[0] / self.span) * r.width(), r.bottom() - k[1] * r.height())

    def _from_px(self, p: QPointF) -> list[float]:
        r = self._inner()
        u = min(1.0, max(0.0, (p.x() - r.left()) / max(r.width(), 1))) * self.span
        v = min(1.0, max(0.0, (r.bottom() - p.y()) / max(r.height(), 1)))
        return [round(u, 4), round(v, 4)]

    def _hit(self, p: QPointF) -> int | None:
        best, at = self.z.px(9), None
        for i, k in enumerate(self.keys):
            d = (self._to_px(k) - p).manhattanLength()
            if d < best:
                best, at = d, i
        return at

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton:
            return
        i = self._hit(e.position())
        if i is None:
            if len(self.keys) >= self._max:     # a ramp the HDA drives holds so many keys at most
                return
            new = self._from_px(e.position())
            self.keys.append(new)
            self.keys.sort(key=lambda k: k[0])
            i = self.keys.index(new)
        self.picked, self._moving = i, True
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self._moving or self.picked is None:
            return
        k = self._from_px(e.position())
        i = self.picked
        lo = self.keys[i - 1][0] if i > 0 else 0.0
        hi = self.keys[i + 1][0] if i + 1 < len(self.keys) else self.span
        k[0] = min(max(k[0], lo), hi)
        self.keys[i] = k
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._moving:
            self._moving = False
            self._send()

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        i = self._hit(e.position())
        if i is not None and len(self.keys) > 2:
            self.keys.pop(i)
            self.picked = None
            self._send()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.picked is not None and len(self.keys) > 2:
            self.keys.pop(self.picked)
            self.picked = None
            self._send()
            return
        super().keyPressEvent(e)

    def _send(self) -> None:
        keys = sorted(([round(u, 4), round(v, 4)] for u, v in self.keys), key=lambda k: k[0])
        ramp = {"unit": self.unit, "keys": keys}
        QTimer.singleShot(0, lambda: self._commit(ramp))

    def paintEvent(self, _e) -> None:  # noqa: N802
        U = _ui()
        z, p = self.z, QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor(BG_RAISED))
        p.drawRoundedRect(r, z.px(6), z.px(6))
        inner = self._inner()
        p.setPen(QPen(QColor(U.ROW_LINE), 1))
        for f in (0.25, 0.5, 0.75):
            x = inner.left() + f * inner.width()
            p.drawLine(QPointF(x, inner.top()), QPointF(x, inner.bottom()))
        pts = [self._to_px(k) for k in self.keys]
        path = QPainterPath(QPointF(inner.left(), inner.bottom()))
        path.lineTo(QPointF(inner.left(), pts[0].y()))
        for q in pts:
            path.lineTo(q)
        path.lineTo(QPointF(inner.right(), pts[-1].y()))
        path.lineTo(QPointF(inner.right(), inner.bottom()))
        path.closeSubpath()
        p.fillPath(path, QColor(91, 140, 255, 40))
        p.setPen(QPen(QColor(ACCENT), z.px(2)))
        p.drawPolyline(QPolygonF([QPointF(inner.left(), pts[0].y())] + pts + [QPointF(inner.right(), pts[-1].y())]))
        p.setPen(Qt.PenStyle.NoPen)
        for i, q in enumerate(pts):
            p.setBrush(QColor(ACCENT if i == self.picked else TEXT_PRIMARY))
            p.drawEllipse(q, z.px(4.5), z.px(4.5))
        p.setFont(_font(z))
        p.setPen(QColor(TEXT_LABEL))
        tip = f"tip, {self.span:g} cm" if self.unit == "cm" else "tip"
        p.drawText(QRectF(inner.left(), inner.bottom() + z.px(2), z.px(80), z.px(16)), Qt.AlignmentFlag.AlignLeft,
                   "root")
        p.drawText(QRectF(inner.right() - z.px(120), inner.bottom() + z.px(2), z.px(120), z.px(16)),
                   Qt.AlignmentFlag.AlignRight, tip)
        p.end()


def _glyph(points, cx: float, cy: float, size: float) -> QPolygonF:
    return QPolygonF([QPointF(cx + x * size, cy - y * size) for x, y in points])


class _KeyStrip(QWidget):
    """Shape keys along the lock: root to tip, each key's shape at its u, the picked one ringed. Click picks a key,
    drag moves it along (one write on release), Del removes the picked key."""

    def __init__(self, ui, keys: list[dict], picked: int) -> None:
        super().__init__()
        self._ui, self.z, self.keys, self.picked = ui, ui.z, [dict(k) for k in keys], picked
        self._drag: int | None = None
        self._moved = False
        self.setMinimumHeight(self.z.px(62))
        self.setMinimumWidth(self.z.px(160))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setToolTip("Keys along the lock: click a key to edit its shape, drag it along, Del removes it;"
                        " + adds one in the widest gap")
        self.setAccessibleName("Shape keys along the lock")

    def _x(self, u: float) -> float:
        z = self.z
        return z.px(20) + (self.width() - 2 * z.px(20)) * u

    def _hit(self, x: float) -> int | None:
        best, at = self.z.px(18), None
        for i, k in enumerate(self.keys):
            d = abs(self._x(k["u"]) - x)
            if d < best:
                best, at = d, i
        return at

    def mousePressEvent(self, e) -> None:  # noqa: N802
        i = self._hit(e.position().x())
        if i is None:
            return
        self._drag, self._moved = i, False
        if i != self.picked:
            self.picked = i
            self.update()
            QTimer.singleShot(0, lambda: self._ui._fire("section_pick", i))

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._drag is None:
            return
        w = max(self.width() - 2 * self.z.px(20), 1)
        u = min(1.0, max(0.0, (e.position().x() - self.z.px(20)) / w))
        self.keys[self._drag]["u"] = round(u, 3)
        self._moved = True
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._drag is not None and self._moved:
            i, u = self._drag, self.keys[self._drag]["u"]
            QTimer.singleShot(0, lambda: self._ui._fire("section_set_key", i, u=u))
        self._drag = None

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        if self._hit(e.position().x()) is None:
            QTimer.singleShot(0, lambda: self._ui._fire("section_add_key"))

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            QTimer.singleShot(0, lambda: self._ui._fire("section_remove_key", self.picked))
            return
        super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        U = _ui()
        z, p = self.z, QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        y = r.top() + z.px(24)
        p.setPen(QPen(QColor(U.SEPARATOR), z.px(2)))
        p.drawLine(QPointF(self._x(0), y), QPointF(self._x(1), y))
        for i in range(11):
            x = self._x(i / 10)
            p.setPen(QPen(QColor(LINE), 1))
            p.drawLine(QPointF(x, y + z.px(4)), QPointF(x, y + z.px(8)))
        box = z.px(13)
        for i, k in enumerate(self.keys):
            x = self._x(k["u"])
            if i == self.picked:
                p.setPen(QPen(QColor(ACCENT), z.px(2)))
                p.setBrush(QColor(U.PANE))
                p.drawEllipse(QPointF(x, y), box + z.px(4), box + z.px(4))
            pts = k.get("glyph") or []
            p.setPen(QPen(QColor(TEXT_PRIMARY if i == self.picked else TEXT_LABEL), z.px(1.5)))
            p.setBrush(QColor(BG_RAISED))
            if pts:
                p.drawPolygon(_glyph(pts, x, y, box * 0.9))
            else:
                p.drawEllipse(QPointF(x, y), box * 0.8, box * 0.8)
        p.setFont(_font(z))
        p.setPen(QColor(TEXT_LABEL))
        p.drawText(QRectF(r.left(), r.bottom() - z.px(17), z.px(80), z.px(16)), Qt.AlignmentFlag.AlignLeft, "root")
        p.drawText(QRectF(r.right() - z.px(80), r.bottom() - z.px(17), z.px(80), z.px(16)),
                   Qt.AlignmentFlag.AlignRight, "tip")
        p.end()


class _Outline(QWidget):
    """The 2D outline editor: the lock's section box (dashed), the outline with its points. A drawn outline is edited:
    drag a point (Mirror moves its mirror image too), double-click on the outline adds a point, Del removes the
    picked one; one write on release. The editor refuses an outline that is not star-shaped from the centre (Q11):
    drawn red with the reason, nothing written."""

    def __init__(self, ui, points: list, editable: bool, picked: int | None, side: int) -> None:
        super().__init__()
        self._ui, self.z = ui, ui.z
        self.points = [list(p) for p in points]
        self.editable = editable
        self.picked = picked
        self.mirror = getattr(ui, "_fx_mirror", True)
        self._drag: int | None = None
        self._mirror_of: int | None = None
        self.problem = ""
        self.setFixedSize(ui.z.px(side), ui.z.px(side))
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAccessibleName("Section outline")
        self.setToolTip("Drag a point; double-click the outline adds one, Del removes the picked one" if editable else
                        "This key's shape: pick Drawn to edit an outline of your own, started from it")

    def _half(self) -> float:
        return self.width() * 0.42

    def _to_px(self, q) -> QPointF:
        c = QRectF(self.rect()).center()
        return QPointF(c.x() + q[0] * self._half(), c.y() - q[1] * self._half())

    def _from_px(self, p: QPointF) -> list[float]:
        c = QRectF(self.rect()).center()
        h = self._half()
        return [round(max(-1.0, min(1.0, (p.x() - c.x()) / h)), 4), round(max(-1.0, min(1.0, (c.y() - p.y()) / h)), 4)]

    def _hit(self, p: QPointF) -> int | None:
        best, at = self.z.px(10), None
        for i, q in enumerate(self.points):
            d = (self._to_px(q) - p).manhattanLength()
            if d < best:
                best, at = d, i
        return at

    def _mirror_index(self, i: int) -> int | None:
        x, y = self.points[i]
        best, at = 0.08, None
        for j, (a, b) in enumerate(self.points):
            if j == i:
                continue
            d = abs(a + x) + abs(b - y)
            if d < best:
                best, at = d, j
        return at

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if not self.editable or e.button() != Qt.MouseButton.LeftButton:
            return
        i = self._hit(e.position())
        self.picked = i
        self._drag = i
        self._mirror_of = self._mirror_index(i) if (i is not None and self.mirror) else None
        self.update()
        QTimer.singleShot(0, lambda: self._ui._fire("section_pick_point", i))

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._drag is None:
            return
        q = self._from_px(e.position())
        self.points[self._drag] = q
        if self._mirror_of is not None:
            self.points[self._mirror_of] = [-q[0], q[1]]
        from tools.fx.grooming import effects as fx
        self.problem = fx.outline_problem(self.points)
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._drag is not None:
            self._drag = None
            self._send()

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        if not self.editable:
            return
        p = e.position()
        n = len(self.points)
        best, at = None, None
        for i in range(n):
            a, b = self._to_px(self.points[i]), self._to_px(self.points[(i + 1) % n])
            ab = b - a
            t = max(0.0, min(1.0, QPointF.dotProduct(p - a, ab) / max(QPointF.dotProduct(ab, ab), 1e-9)))
            d = (a + ab * t - p).manhattanLength()
            if best is None or d < best:
                best, at = d, i
        if at is None:
            return
        self.points.insert(at + 1, self._from_px(p))
        self.picked = at + 1
        self._send()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if self.editable and e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.picked is not None:
            self.points.pop(self.picked)
            self.picked = None
            self._send()
            return
        super().keyPressEvent(e)

    def _send(self) -> None:
        pts = [list(q) for q in self.points]
        picked = self.picked
        QTimer.singleShot(0, lambda: self._ui._fire("section_set_points", pts, picked))

    def paintEvent(self, _e) -> None:  # noqa: N802
        U = _ui()
        z, p = self.z, QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor(BG_RAISED))
        p.drawRoundedRect(r, z.px(6), z.px(6))
        c = r.center()
        half = self._half()
        p.setPen(QPen(QColor(U.ROW_LINE), 1))
        for f in (-0.5, 0.0, 0.5):
            p.drawLine(QPointF(c.x() + f * half, r.top() + z.px(6)), QPointF(c.x() + f * half, r.bottom() - z.px(6)))
            p.drawLine(QPointF(r.left() + z.px(6), c.y() + f * half), QPointF(r.right() - z.px(6), c.y() + f * half))
        p.setPen(QPen(QColor(TEXT_META), 1, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(c.x() - half, c.y() - half, 2 * half, 2 * half))      # the lock's section box (today's)
        if self.points:
            poly = QPolygonF([self._to_px(q) for q in self.points])
            bad = bool(self.problem)
            col = QColor(_ui().TEXT_ERROR if bad else ACCENT)
            fill = QColor(col)
            fill.setAlpha(36)
            p.setBrush(fill)
            p.setPen(QPen(col, z.px(2)))
            p.drawPolygon(poly)
            if self.editable:
                p.setPen(QPen(QColor(BG_APP), 1))
                for i, q in enumerate(poly):
                    s = z.px(5 if i == self.picked else 3.5)
                    p.setBrush(QColor(ACCENT if i == self.picked else TEXT_PRIMARY))
                    p.drawRect(QRectF(q.x() - s, q.y() - s, 2 * s, 2 * s))
        p.setPen(QPen(QColor(TEXT_LABEL), 1))
        p.drawLine(QPointF(c.x() - z.px(5), c.y()), QPointF(c.x() + z.px(5), c.y()))
        p.drawLine(QPointF(c.x(), c.y() - z.px(5)), QPointF(c.x(), c.y() + z.px(5)))
        p.setFont(_font(z))
        p.setPen(QColor(TEXT_LABEL))
        p.drawText(QRectF(r.left() + z.px(8), r.bottom() - z.px(20), r.width(), z.px(16)), Qt.AlignmentFlag.AlignLeft,
                   "width")
        p.save()
        p.translate(r.left() + z.px(18), r.top() + z.px(8))
        p.rotate(90)
        p.drawText(QRectF(0, 0, z.px(90), z.px(16)), Qt.AlignmentFlag.AlignLeft, "depth")
        p.restore()
        if self.problem:
            p.setPen(QColor(_ui().TEXT_ERROR))
            p.drawText(QRectF(r.left() + z.px(6), r.top() + z.px(4), r.width() - z.px(12), z.px(32)),
                       int(Qt.AlignmentFlag.AlignRight) | int(Qt.TextFlag.TextWordWrap), self.problem)
        p.end()


class _CostBar(QWidget):
    """Points of this groom with the curl against without it: a bar to `top`x, a tick at the target (Q16 B)."""

    def __init__(self, ui, ratio: float, target: float, top: float) -> None:
        super().__init__()
        self.z, self.ratio, self.target, self.top = ui.z, ratio, target, top
        self.setFixedHeight(self.z.px(28))
        self.setMinimumWidth(self.z.px(120))
        self.setToolTip(f"Points of this groom with the curl: {ratio:.1f}x the groom without it (16 points a turn)")
        self.setAccessibleName("Curl cost")

    def paintEvent(self, _e) -> None:  # noqa: N802
        z, p = self.z, QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        bar = QRectF(r.left(), r.top() + z.px(4), r.width(), z.px(8))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2c2c34"))
        p.drawRoundedRect(bar, z.px(3), z.px(3))
        tx = bar.left() + bar.width() * min(self.target, self.top) / self.top
        vx = bar.left() + bar.width() * min(max(self.ratio, 1.0), self.top) / self.top
        p.setBrush(QColor("#6e6e7a"))
        p.drawRoundedRect(QRectF(bar.left(), bar.top(), min(vx, tx) - bar.left(), bar.height()), z.px(3), z.px(3))
        if vx > tx:
            p.setBrush(QColor(WARN))
            p.drawRect(QRectF(tx, bar.top(), vx - tx, bar.height()))
        p.setPen(QPen(QColor(TEXT_PRIMARY), z.px(2)))
        p.drawLine(QPointF(tx, bar.top() - z.px(3)), QPointF(tx, bar.bottom() + z.px(3)))
        p.setFont(_font(z))
        p.setPen(QColor(TEXT_LABEL))
        p.drawText(QRectF(tx - z.px(30), bar.bottom() + z.px(1), z.px(60), z.px(14)), Qt.AlignmentFlag.AlignHCenter,
                   f"{self.target:g}x")
        p.drawText(QRectF(bar.right() - z.px(40), bar.bottom() + z.px(1), z.px(40), z.px(14)),
                   Qt.AlignmentFlag.AlignRight, f"{self.top:g}x")
        p.end()


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------
class _ParamRow(QWidget):
    """A parameter as a setting row: name, slider, value field. A drag writes once on release (one undo step), a
    typed value on Enter. `scale`: shown = stored x scale (a percentage, cm from scene units)."""

    def __init__(self, ui, s: dict, commit) -> None:
        super().__init__()
        U = _ui()
        z = ui.z
        compact = ui._compact()
        self.setProperty("setting", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._scale = float(s.get("scale", 1.0)) or 1.0
        self._int = bool(s.get("integer"))
        self._lo, self._hi = (v * self._scale for v in s["range"])
        self._value = float(s["value"]) * self._scale
        self._commit_cb = commit
        self._ui, self._label = ui, s["label"]
        self._limit, self._note = s.get("limit"), ""
        self._units = numfield.units_of(s.get("unit")) + ("%", "°")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(z.px(4), z.px(4), z.px(2), z.px(4))
        lay.setSpacing(z.px(6 if compact else 10))
        unit = f'&nbsp;<span style="color:{TEXT_META}; font-size:{z.px(13)}px;">{s["unit"]}</span>' \
            if s.get("unit") else ""
        name = U._label(f'{s["label"]}{unit}', "body")
        name.setTextFormat(Qt.TextFormat.RichText)
        name.setFixedWidth(z.px(108 if compact else 150))
        if s.get("tip"):
            name.setToolTip(s["tip"])
        lay.addWidget(name)
        self.slider = U._Slider()
        self.slider.setRange(0, U.SLIDER_STEPS)
        self.slider.setValue(self._steps(self._value))
        self.slider.setMinimumWidth(z.px(40))
        self.slider.valueChanged.connect(self._moved)
        self.slider.sliderReleased.connect(lambda: self._commit(self._from(self.slider.value())))
        self.slider.setAccessibleName(s["label"])
        lay.addWidget(self.slider, stretch=1)
        self.field = QLineEdit(self._text(self._value))
        self.field.setFixedWidth(z.px(58 if compact else 70))
        self.field.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.field.setProperty("inherited", False)
        self.field.setAccessibleName(s["label"])
        self.field.editingFinished.connect(self._typed)
        lay.addWidget(self.field)
        if not s.get("enabled", True):     # greyed while what it depends on is off (Stray amount at Stray share 0)
            self.slider.setEnabled(False)
            self.field.setEnabled(False)
            name.setEnabled(False)

    def _text(self, v: float) -> str:
        return str(numfield.whole(v)) if self._int else numfield.text(v)

    def _steps(self, v: float) -> int:
        U = _ui()
        t = (v - self._lo) / (self._hi - self._lo) if self._hi > self._lo else 0.0
        return int(round(min(max(t, 0.0), 1.0) * U.SLIDER_STEPS))

    def _from(self, steps: int) -> float:
        v = self._lo + (self._hi - self._lo) * steps / _ui().SLIDER_STEPS
        return float(numfield.whole(v)) if self._int else numfield.dragged(v)

    def _moved(self, steps: int) -> None:
        self.field.setText(self._text(self._from(steps)))
        if not self.slider.isSliderDown():
            self._commit(self._from(steps))

    def _typed(self) -> None:
        typed, shown = self.field.text().strip(), self._text(self._value)
        if typed == shown:
            return
        v = numfield.parse(typed, self._units)
        if v is None:
            self.field.setText(shown)
            self._ui.set_message(numfield.refusal(typed, self._label, shown), error=True)
            return
        v, self._note = limits.clamped(self._limit, self._label, v)
        if self._int:
            v = float(numfield.whole(v))
        self.field.setText(self._text(v))
        self._commit(v)

    def _commit(self, v: float) -> None:
        v = round(float(v), 4)
        note, self._note = self._note, ""
        if abs(v - self._value) < 1e-9:
            if note:
                self._ui.set_message(note, warn=True)
            return
        self._value = v
        stored = v / self._scale
        ui, commit = self._ui, self._commit_cb
        QTimer.singleShot(0, lambda: _ui().commit_noted(ui, note, lambda: commit(round(stored, 6))))


def _row(ui, label: str, widget: QWidget, tip: str = "") -> QWidget:
    U = _ui()
    z = ui.z
    holder = QWidget()
    holder.setProperty("setting", True)
    holder.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    tight = bool(getattr(ui, "_tight", False))   # A5 look B, tight: the name above (Masks, Along strand need ~200 px)
    h = QVBoxLayout(holder) if tight else QHBoxLayout(holder)
    h.setContentsMargins(z.px(4), z.px(4), z.px(2), z.px(4))
    h.setSpacing(z.px(2 if tight else 10))
    name = U._label(label, "body")
    if not tight:
        name.setFixedWidth(U.label_width(z, ui._compact()))
        name.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)   # A5 look B: Houdini's parm row
    name.setProperty("parmlabel", True)
    if tip:
        name.setToolTip(tip)
    h.addWidget(name)
    h.addWidget(widget, stretch=1)
    return holder


def _caps(ui, text: str, right: QWidget | None = None) -> QWidget:
    U = _ui()
    z = ui.z
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(z.px(2), z.px(14), 0, z.px(4))
    h.addWidget(U._label(text.upper(), "caps"))
    h.addStretch(1)
    if right is not None:
        h.addWidget(right)
    return w


def _line_note(ui, text: str, warn: bool = False, icon: str = "fx-alert") -> QWidget:
    U = _ui()
    z = ui.z
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(z.px(4), z.px(4), z.px(4), z.px(4))
    h.setSpacing(z.px(8))
    if warn:
        ic = _pix(icon, z.px(16), WARN)
        h.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
    t = U._label(text, "small", TEXT_PRIMARY if warn else None)
    t.setWordWrap(True)
    h.addWidget(t, 1)
    return w


def _toggle(ui, text: str, on: bool, tip: str, act, icon: str | None = None) -> QToolButton:
    z = ui.z
    b = QToolButton()
    b.setText(("  " if icon else "") + text)
    b.setCheckable(True)
    b.setChecked(on)
    b.setProperty("toggle", True)
    b.setToolTip(tip)
    b.setMinimumHeight(max(24, z.px(28)))
    if icon:
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setIcon(K._crisp_icon(icon, z.px(15), ACCENT if on else TEXT_LABEL))
        b.setIconSize(QSize(z.px(15), z.px(15)))
    b.clicked.connect(act)
    return b


def _combo(ui, choices: list[tuple[Any, str]], value, act, tip: str = "") -> QWidget:
    U = _ui()
    c = U._Combo()
    for v, text in choices:
        c.addItem(text, v)
    idx = next((i for i, (v, _t) in enumerate(choices) if v == value), 0)
    c.setCurrentIndex(idx)
    c.setToolTip(tip)
    c.setSizeAdjustPolicy(c.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(6)
    c.currentIndexChanged.connect(lambda i: act(c.itemData(i)))
    return c


def _segmented(ui, items: list[tuple[Any, str, str, str | None]], value, act, words: bool = True) -> QWidget:
    """Joined toggles, the one that is `value` checked: (value, text, tip, icon)."""
    z = ui.z
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    n = len(items)
    for i, (v, text, tip, icon) in enumerate(items):
        b = QToolButton()
        b.setProperty("toggle", True)
        b.setCheckable(True)
        b.setChecked(v == value)
        b.setToolTip(tip)
        b.setAccessibleName(text)
        b.setProperty("seg", "left" if i == 0 else "right" if i == n - 1 else "mid")
        if icon:
            b.setIcon(K._crisp_icon(icon, z.px(15), ACCENT if v == value else TEXT_LABEL))
            b.setIconSize(QSize(z.px(15), z.px(15)))
        if words or not icon:
            b.setText(text if not icon else f" {text}")
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if icon else
                                 Qt.ToolButtonStyle.ToolButtonTextOnly)
        else:
            b.setFixedSize(max(24, z.px(36)), max(24, z.px(30)))
        b.setMinimumHeight(max(24, z.px(28)))
        b.clicked.connect(lambda _c=False, val=v: act(val))
        h.addWidget(b)
    h.addStretch(1)
    return w


def _params(ui, eid: int, params: list[dict], lay: QVBoxLayout) -> None:
    U = _ui()
    z = ui.z
    for s in params:
        t = s["type"]
        if t == "slider":
            lay.addWidget(_ParamRow(ui, s, lambda v, k=s["key"]: ui._fire("effects_set_param", eid, k, v)))
        elif t == "choice":
            lay.addWidget(_row(ui, s["label"], _combo(ui, s["choices"], s["value"],
                                                      lambda v, k=s["key"]: ui._fire("effects_set_param", eid, k, v),
                                                      s.get("tip", "")), s.get("tip", "")))
        elif t == "profile":
            lay.addWidget(_profile_row(ui, eid, s))
        elif t == "toggle":
            b = _toggle(ui, "On" if s["value"] else "Off", bool(s["value"]), s.get("tip", ""),
                        lambda on, k=s["key"]: ui._fire("effects_set_param", eid, k, bool(on)))
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(b)
            hl.addStretch(1)
            lay.addWidget(_row(ui, s["label"], holder, s.get("tip", "")))
        elif t == "levels":
            lo, hi = s["range"]
            seg = _segmented(ui, [(n, f"{n}", f"{n} clump level{'s' if n != 1 else ''}", None)
                                  for n in range(lo, hi + 1)], s["value"],
                             lambda n: ui._fire("effects_set_param", eid, "levels", n))
            lay.addWidget(_row(ui, s["label"], seg, "Clump levels: each inside the one above (Clump Within Clumps)"))
        elif t == "head":
            lab = U._label(s["text"], "name")
            lab.setContentsMargins(z.px(4), z.px(8), 0, z.px(2))
            lay.addWidget(lab)
        elif t in ("note", "warn"):
            lay.addWidget(_line_note(ui, s["text"], warn=(t == "warn")))
        elif t == "cost":
            box = QWidget()
            bv = QVBoxLayout(box)
            bv.setContentsMargins(0, 0, 0, 0)
            bv.setSpacing(z.px(2))
            bar = _CostBar(ui, s["ratio"], s["target"], s["top"])
            bv.addWidget(bar)
            tip = (f"About {s['ratio']:.1f}x the points of this groom" + (" (points a strand estimated: the groom has"
                   " not cooked)" if s.get("estimated") else "") + f"; target {s['target']:g}x at"
                   f" {s.get('turns', 0):g} turns/cm or less")
            bar.setToolTip(tip)
            lay.addWidget(_row(ui, "Cost", box, tip))
            if s.get("text"):
                lay.addWidget(_line_note(ui, s["text"], warn=bool(s.get("over"))))


def _profile_row(ui, eid: int, s: dict) -> QWidget:
    """A clump level's Profile: the ramp (shares of the strand, at most `max_keys` keys) under a row with Default,
    which puts Hair Clump's own ramp back. One write on release, as the ramp along the strand."""
    z = ui.z
    box = QWidget()
    bv = QVBoxLayout(box)
    bv.setContentsMargins(0, 0, 0, 0)
    bv.setSpacing(z.px(2))
    top = QWidget()
    th = QHBoxLayout(top)
    th.setContentsMargins(0, 0, 0, 0)
    th.setSpacing(z.px(6))
    words = _ui()._label("Hair Clump's default" if s["value"] is None else f"{len(s['value']['keys'])} keys", "small")
    th.addWidget(words, 1)
    reset = QToolButton()
    reset.setText("Default")
    reset.setProperty("toggle", True)
    reset.setEnabled(s["value"] is not None)
    reset.setToolTip("Hair Clump's own Clump Profile (smooth, 1 at the root to 0 at the tip)")
    reset.setAccessibleName("Default profile")
    reset.setMinimumHeight(max(24, z.px(28)))
    reset.clicked.connect(lambda: ui._fire("effects_set_param", eid, s["key"], None))
    th.addWidget(reset)
    bv.addWidget(_row(ui, s["label"], top, s.get("tip", "")))
    holder = QWidget()
    hv = QVBoxLayout(holder)
    hv.setContentsMargins(z.px(4), z.px(2), z.px(4), z.px(4))
    hv.addWidget(_Ramp(ui, s["value"], 1.0, lambda r: ui._fire("effects_set_param", eid, s["key"], r), height=56,
                       max_keys=s.get("max_keys"), keys=s.get("default"),
                       tip=f"{s.get('tip', '')}. Click adds a key (at most {s.get('max_keys')}), drag moves it,"
                           " double-click or Del removes it", name=f"{s['label']} ramp"))
    bv.addWidget(holder)
    return box


def _head(ui, props: dict) -> None:
    U = _ui()
    z, lay = ui.z, ui._props_lay
    t = QHBoxLayout()
    t.setSpacing(z.px(8))
    t.addWidget(_pix(KIND_ICON.get(props.get("effect", ""), "fx-mask"), z.px(20), TEXT_PRIMARY))
    title = U._label(props["title"], "title")
    title.setWordWrap(True)
    t.addWidget(title, 1)
    holder = QWidget()
    holder.setLayout(t)
    t.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(holder)
    sub = U._label(props.get("subtitle", ""), "meta")
    sub.setWordWrap(True)
    sub.setToolTip(props.get("subtitle_tip", ""))
    lay.addWidget(sub)


def effect_props(ui, props: dict) -> None:
    """Properties of an effect: what it is, where it lies and what it changes, its own numbers, then where it acts. The
    Section shape editor (a lock's own shape, not an effect) uses the same page with a way back to the lock."""
    U = _ui()
    z, lay = ui.z, ui._props_lay
    eid = props["id"]
    section = props.get("effect") == "section"
    if section:
        back = QToolButton()
        back.setProperty("flat", True)
        back.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        back.setIcon(K._crisp_icon("arrow-left", z.px(15), TEXT_LABEL))
        back.setText(f"  {props.get('back', 'Back')}")
        back.setToolTip("Back to the Properties of what this edits")
        back.setAccessibleName("Back")
        back.setMinimumHeight(max(24, z.px(28)))
        back.clicked.connect(lambda: ui._fire("section_back"))
        lay.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
    _head(ui, props)
    if props.get("where"):
        where = U._label(props["where"], "meta", TEXT_PRIMARY)
        where.setWordWrap(True)
        where.setContentsMargins(0, z.px(6), 0, 0)
        lay.addWidget(where)
    for n in props.get("notes", []):
        lay.addWidget(_line_note(ui, n, warn=n.startswith(("Off", "Not soloed"))))
    if not section:
        on = bool(props.get("on"))   # W1 (notes 3, 21): the word follows the eye ("On" beside a crossed eye read wrong)
        acts = [_toggle(ui, "On" if on else "Off", on, props.get("on_tip") or "The effect on / off (its eye in the"
                        " stack)", lambda _on: ui._fire("effects_toggle", eid), icon="eye" if on else "eye-off"),
                _to_button(ui, eid)]
        if config.SHOW_INFLUENCE:          # hidden until v0.3.1 (the user, 2026-12-04)
            acts.append(_toggle(ui, "Color by influence", bool(props.get("influence_on")),
                                "The viewport's strands coloured by this effect's weight (white 1, dark 0). View only",
                                lambda on: ui._fire("set_influence", eid if on else None), icon="fx-influence"))
        lay.addSpacing(z.px(8))
        lay.addWidget(U._WrapRow(acts, z.px(6)))
    if section:
        section_props(ui, eid, props["section"])
    elif props.get("params"):
        lay.addWidget(_caps(ui, config.EFFECT_LABELS.get(props["effect"], props["effect"])))
        lay.addWidget(ui_line())
        _params(ui, eid, props["params"], lay)
    lay.addWidget(_caps(ui, "Strength and spread"))
    lay.addWidget(ui_line())
    _params(ui, eid, props.get("spread", []), lay)
    inf = props.get("influence")
    if inf:
        _influence(ui, eid, inf, section)
    lay.addStretch(1)


def _to_button(ui, eid: int) -> QToolButton:
    """"Move or copy to...": the effect's two menus, as its right click has them."""
    from tools.fx.grooming import ui_shelf
    z = ui.z
    b = QToolButton()
    b.setText("  Move or copy to...")
    b.setProperty("toggle", True)
    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    b.setIcon(K._crisp_icon("folder-input", z.px(15), TEXT_LABEL))
    b.setMinimumHeight(max(24, z.px(28)))
    b.setToolTip("Put this effect on another row: All locks, a group or a lock. A drag onto the row does the same"
                 " (Ctrl: a copy)")
    b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    menu = QMenu(b)

    def fill() -> None:
        menu.clear()
        st = ui._ask("effect_menu", eid) or {}
        ui_shelf.to_menu(ui, menu, "Move to...", "folder-input", "effects_move_to", eid, st.get("owner"))
        ui_shelf.to_menu(ui, menu, "Copy to...", "fx-copy", "effects_copy_to", eid, None)
    menu.aboutToShow.connect(fill)
    b.setMenu(menu)
    return b


def _influence(ui, eid: int, inf: dict, section: bool = False) -> None:
    U = _ui()
    z, lay = ui.z, ui._props_lay
    lay.addWidget(_caps(ui, "Where it acts"))
    lay.addWidget(ui_line())
    mw = QWidget()
    mh = QHBoxLayout(mw)
    mh.setContentsMargins(0, 0, 0, 0)
    mh.setSpacing(z.px(8))
    words = U._label(inf["masks"], "small", TEXT_PRIMARY if inf.get("has_masks") else None)
    words.setWordWrap(True)
    words.setToolTip(inf.get("masks_tip", ""))
    mh.addWidget(words, 1)
    add = QToolButton()
    add.setText("  Add mask")
    add.setProperty("toggle", True)
    add.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    add.setIcon(K._crisp_icon("fx-mask", z.px(14), TEXT_LABEL))
    add.setMinimumHeight(max(24, z.px(28)))
    add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    menu = QMenu(add)
    menu.addAction("Paint mask").triggered.connect(lambda: ui._fire("effects_mask_add", "paint", eid))
    menu.addAction("Fill mask").triggered.connect(lambda: ui._fire("effects_mask_add", "fill", eid))
    add.setMenu(menu)
    add.setToolTip("A paint or fill mask under this effect: white = it acts, black = it does not")
    mh.addWidget(add, 0, Qt.AlignmentFlag.AlignTop)
    if not section:
        lay.addWidget(_row(ui, "Masks", mw))
    elif inf.get("mask_ids"):      # an older scene's masks on Section shape: they act; they can only be taken off here
        add.setMenu(None)
        add.setText("Remove")
        add.setIcon(QIcon())
        add.setPopupMode(QToolButton.ToolButtonPopupMode.DelayedPopup)
        add.setToolTip("Section shape takes no new mask. Removes the last one; Ctrl+Z brings it back")
        add.clicked.connect(lambda: ui._fire("effects_mask_remove", inf["mask_ids"][-1]))
        lay.addWidget(_row(ui, "Masks", mw))
    ramp = inf.get("ramp")
    unit = (ramp or {}).get("unit", "share")
    top = QWidget()
    th = QHBoxLayout(top)
    th.setContentsMargins(0, 0, 0, 0)
    th.setSpacing(z.px(6))
    th.addWidget(_combo(ui, [("share", "of length"), ("cm", "in cm")], unit,
                        lambda u: _ramp_unit(ui, eid, ramp, u, inf), "The ramp's position: share of the strand's"
                        " length, or cm from the root"), 1)
    off = QToolButton()
    off.setText("Off")
    off.setProperty("toggle", True)
    off.setEnabled(ramp is not None)
    off.setToolTip("No ramp: 1 all along the strand")
    off.setMinimumHeight(max(24, z.px(28)))
    off.clicked.connect(lambda: ui._fire("effects_set_ramp", eid, None))
    th.addWidget(off)
    lay.addWidget(_row(ui, "Along strand", top, "Along the strand: Houdini's Curve Mask, the weight from root to"
                       " tip"))
    holder = QWidget()
    hv = QVBoxLayout(holder)
    hv.setContentsMargins(z.px(4), z.px(2), z.px(4), z.px(4))
    hv.addWidget(_Ramp(ui, ramp, inf.get("span_cm", 40.0), lambda r: ui._fire("effects_set_ramp", eid, r)))
    lay.addWidget(holder)


def _ramp_unit(ui, eid: int, ramp: dict | None, unit: str, inf: dict) -> None:
    if (ramp or {}).get("unit", "share") == unit:
        return
    keys = (ramp or {"keys": [[0.0, 1.0], [1.0, 1.0]]})["keys"]
    span = max(inf.get("span_cm", 40.0), 1e-6)
    if unit == "cm":
        keys = [[round(u * span, 3), v] for u, v in keys]
    else:
        keys = [[round(min(1.0, u / span), 4), v] for u, v in keys]
    ui._fire("effects_set_ramp", eid, {"unit": unit, "keys": keys})


def section_props(ui, eid: int, s: dict) -> None:
    """Section shape: which lock rows it edits, the keys along the lock, the picked key's preset and outline, Aspect,
    Override mesh, and what sizes it."""
    U = _ui()
    z, lay = ui.z, ui._props_lay
    compact = ui._compact()
    # W1 (note 21): one row, the value's weight is not needed here; where it comes from is the tooltip
    rows = [("Editing", s["target_name"] + (", mixed" if s.get("mixed") else ""))]
    lay.addSpacing(z.px(8))
    box = _props_rows(ui, rows)
    box.setToolTip(("Every lock without its own. " if s["target"] == "defaults" else "")
                   + ("Set here" if s["own"] else f"Comes from {s['source']}")
                   + (". The locks differ: an edit sets them all" if s.get("mixed") else ""))
    lay.addWidget(box)
    reset = None
    if s["own"]:
        reset = QToolButton()
        reset.setText("  Reset")
        reset.setProperty("toggle", True)
        reset.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        reset.setIcon(K._crisp_icon("fx-reset", z.px(14), TEXT_LABEL))
        reset.setToolTip("Take the section from the level below again (Ctrl+Z brings it back)")
        reset.setMinimumHeight(max(24, z.px(28)))
        reset.clicked.connect(lambda: ui._fire("section_reset"))
    lay.addWidget(_caps(ui, "Shape along the lock", reset))
    lay.addWidget(ui_line())
    ks = QWidget()
    kh = QHBoxLayout(ks)
    kh.setContentsMargins(z.px(4), z.px(4), z.px(4), 0)
    kh.setSpacing(z.px(4))
    kh.addWidget(_KeyStrip(ui, s["keys"], s["picked"]), 1)
    col = QVBoxLayout()
    col.setSpacing(z.px(2))
    plus = ui._icon_button("fx-plus", "Add a key in the widest gap (double-click the strip does too)")
    plus.clicked.connect(lambda: ui._fire("section_add_key"))
    plus.setEnabled(len(s["keys"]) < s["keys_max"])
    minus = ui._icon_button("fx-minus", "Remove the picked key (Del)")
    minus.clicked.connect(lambda: ui._fire("section_remove_key", s["picked"]))
    minus.setEnabled(len(s["keys"]) > 1)
    col.addWidget(plus)
    col.addWidget(minus)
    col.addStretch(1)
    kh.addLayout(col)
    lay.addWidget(ks)
    key = s["key"]
    lay.addWidget(_caps(ui, f"Key at {key['u']:.2f}"))
    presets = [(p, SHAPE_LABELS[p], SHAPE_TIPS[p], PRESET_ICON[p])
               for p in ("auto", "ellipse", "box", "diamond", "star", "drawn")]
    seg = _segmented(ui, presets, s["preset"], lambda p: ui._fire("section_preset", p), words=not compact)
    holder = QWidget()
    hh = QHBoxLayout(holder)
    hh.setContentsMargins(z.px(4), 0, z.px(4), z.px(4))
    hh.addWidget(seg)
    lay.addWidget(holder)
    k = s["picked"]
    if s["preset"] == "box":
        lay.addWidget(_ParamRow(ui, {"label": "Roundness", "value": key.get("roundness", 0.2), "range": (0.0, 1.0),
                                 "limit": limits.SECTION_KEY["roundness"]},
                                lambda v: ui._fire("section_set_key", k, roundness=v)))
    elif s["preset"] == "star":
        lay.addWidget(_ParamRow(ui, {"label": "Points", "value": key.get("points", 5), "range": (3, 12),
                                     "integer": True, "limit": limits.SECTION_KEY["points"]}, lambda v: ui._fire("section_set_key", k, points=int(v))))
        lay.addWidget(_ParamRow(ui, {"label": "Inner", "value": key.get("inner", 0.45), "range": (0.05, 0.95),
                                     "limit": limits.SECTION_KEY["inner"],
                                     "tip": "Depth between the points: the inner radius over the outer"},
                                lambda v: ui._fire("section_set_key", k, inner=v)))
    # the outline editor and its side column (stacked under it when narrow)
    ed = QWidget()
    eh = QBoxLayout(QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight, ed)
    eh.setContentsMargins(z.px(4), z.px(6), z.px(4), z.px(2))
    eh.setSpacing(z.px(10))
    editable = s["drawn_id"] is not None
    eh.addWidget(_Outline(ui, s["outline"], editable, s.get("point"), 200 if compact else 220), 0,
                 Qt.AlignmentFlag.AlignLeft)
    side = QWidget()
    sv = QVBoxLayout(side)
    sv.setContentsMargins(0, 0, 0, 0)
    sv.setSpacing(z.px(6))
    if editable:
        tb = QHBoxLayout()
        tb.setSpacing(z.px(4))
        mirror = _toggle(ui, "Mirror", getattr(ui, "_fx_mirror", True), "Mirror left / right while dragging a point"
                         " (view setting)", lambda on: setattr(ui, "_fx_mirror", bool(on)), icon="fx-mirror")
        tb.addWidget(mirror)
        smooth = QToolButton()
        smooth.setText("  Smooth")
        smooth.setProperty("toggle", True)
        smooth.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        smooth.setIcon(K._crisp_icon("fx-smooth", z.px(14), TEXT_LABEL))
        smooth.setToolTip("Round the picked corner: the point moves toward the middle of its neighbours")
        smooth.setMinimumHeight(max(24, z.px(28)))
        smooth.setEnabled(s.get("point") is not None)
        smooth.clicked.connect(lambda: _smooth(ui, s))
        tb.addWidget(smooth)
        tb.addStretch(1)
        sv.addLayout(tb)
        lo, hi = s["points_range"]
        sv.addWidget(U._label(f"{len(s['outline'])} points ({lo} to {hi})", "small"))
        st = QHBoxLayout()
        good = not s.get("problem")
        st.addWidget(_pix("fx-check" if good else "fx-alert", z.px(14), OK if good else WARN))
        st.addWidget(U._label("Star-shaped from the centre" if good else s["problem"], "small", TEXT_PRIMARY), 1)
        sv.addLayout(st)
        users = s.get("drawn_users") or []
        sv.addWidget(_wrap(U._label(f"Saved as {s['drawn_name']}" + (f", used by {', '.join(users)}" if users else ""),
                                    "small")))
    else:
        sv.addWidget(_wrap(U._label(SHAPE_TIPS.get(s["preset"], ""), "small")))
        sv.addWidget(_wrap(U._label("Pick Drawn to edit an outline of your own, started from this shape.", "small")))
    sv.addStretch(1)
    eh.addWidget(side, 1)
    lay.addWidget(ed)
    aspect = key.get("aspect")
    lay.addWidget(_ParamRow(ui, {"label": "Aspect", "value": 1.0 if aspect is None else aspect, "range": (0.05, 3.0),
                                     "limit": limits.SECTION_KEY["aspect"],
                                 "tip": "Depth over width at this key; unset: the lock's own"},
                            lambda v: ui._fire("section_set_key", k, aspect=v)))
    if aspect is not None:
        own = QToolButton()
        own.setText("Use the lock's own")
        own.setProperty("flat", True)
        own.setMinimumHeight(max(24, z.px(26)))
        own.setToolTip("No aspect at this key: the lock's measured depth over width")
        own.clicked.connect(lambda: ui._fire("section_set_key", k, aspect=None))
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(own)
        w = QWidget()
        w.setLayout(h)
        h.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(w)
    locks_caps = _caps(ui, "Locks")
    locks_caps.setToolTip("\n".join((s["size_text"], s["levels_text"], s["mesh_text"])))   # W1 (note 21)
    lay.addWidget(locks_caps)
    lay.addWidget(ui_line())
    tg = QWidget()
    th = QHBoxLayout(tg)
    th.setContentsMargins(z.px(4), z.px(4), z.px(4), 0)
    th.addWidget(_toggle(ui, "Override mesh", bool(s["override_mesh"]),
                         "Mesh locks: the shape replaces the card's own section; its width and depth stay the"
                         " card's (Q14). Drawn locks always take the shape",
                         lambda on: ui._fire("section_override", bool(on))))
    th.addStretch(1)
    lay.addWidget(tg)


def _wrap(label: QLabel) -> QLabel:
    label.setWordWrap(True)
    return label


def _props_rows(ui, rows: list[tuple[str, str]]) -> QWidget:
    w = K._Props(ui.z)
    w.set_rows(rows)
    return w


def _smooth(ui, s: dict) -> None:
    i = s.get("point")
    pts = [list(p) for p in s["outline"]]
    if i is None or not pts:
        return
    n = len(pts)
    a, b = pts[(i - 1) % n], pts[(i + 1) % n]
    mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]
    pts[i] = [round(pts[i][0] * 0.5 + mid[0] * 0.5, 4), round(pts[i][1] * 0.5 + mid[1] * 0.5, 4)]
    ui._fire("section_set_points", pts, i)


def mask_props(ui, props: dict) -> None:
    """An effect's mask row: the density layers' mask properties (`ui_layers.layer_props`: Paint is the Tool bar's,
    the brush, Fill white / Invert / Clear, or a fill's Value), with this row's Blend and Opacity under its head."""
    from tools.fx.grooming import ui_layers as L
    z, lay = ui.z, ui._props_lay
    L.layer_props(ui, props)
    if props.get("painting") and getattr(ui, "_props_folded", False):
        return
    mid = props["id"]
    box = QWidget()
    bv = QVBoxLayout(box)
    bv.setContentsMargins(0, 0, 0, z.px(6))
    bv.setSpacing(0)
    bv.addWidget(_row(ui, "Blend", _combo(ui, props["modes"], props["layer"]["mode"],
                                          lambda m: ui._fire("effects_mask_set", mid, mode=m),
                                          "How this row blends with the mask rows under it")))
    bv.addWidget(_ParamRow(ui, {"label": "Opacity", "unit": "%", "value": props["opacity"], "range": (0.0, 1.0),
                                "scale": 100.0, "limit": limits.LAYER_OPACITY},
                       lambda v: ui._fire("effects_mask_set", mid, opacity=v)))
    note = _ui()._label(props.get("note", ""), "small")
    note.setWordWrap(True)
    bv.addWidget(note)
    # under the head (title + spacing): the head is the first two items layer_props adds
    lay.insertWidget(2, box)


def dropdown(ui, items: list, current, on_pick) -> QComboBox:
    """v14: a setting picked from a list (Cross-section, Viewport color) is a combo box like the Display one, not a
    button. `items`: (text, value, tip) or (text, value, tip, icon); a None value is a label (the current state the
    list has no entry for: "mixed", "Star to flat box"); `on_pick(value)` runs on the artist's pick only."""
    z = ui.z
    c = QComboBox()
    c.setMinimumHeight(max(24, z.px(28)))
    c.setIconSize(QSize(z.px(14), z.px(14)))
    pick = 0
    for i, it in enumerate(items):
        text, value, tip = it[:3]
        if text == "-":
            c.insertSeparator(c.count())
            continue
        if len(it) > 3 and it[3] is not None:
            c.addItem(it[3], text, value)
        else:
            c.addItem(text, value)
        if tip:
            c.setItemData(c.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        if value == current or (value is None and current is None):
            pick = c.count() - 1
    c.setCurrentIndex(pick)
    want = c.sizeHint().width()          # the list opens as wide as its longest entry; the field is one width
    c.setFixedWidth(z.px(200))
    c.view().setMinimumWidth(max(want, z.px(200)))

    def picked(i: int) -> None:
        v = c.itemData(i)
        if v is None or v == current:
            return
        on_pick(v)
    c.activated.connect(picked)
    return c


def effects_shape(props: dict) -> list:
    """What must stay the same of the Effects tab for a refresh to set its rows in place (P1, t200): the rows, whose they
    are and what they offer; never their numbers or why one does not act."""
    empty = bool(props.get("effects_empty"))
    return [empty, empty and props.get("effects_words"), empty and props.get("effects_none_at_all")] + [
        (r["id"], r["effect"], r["name"], r["own"], r["source"], r["can_own"]) for r in props.get("effects_here") or []]


def effect_flags(ui, row: QToolButton, why: QLabel, value: QLabel, r: dict) -> None:
    """An Effects tab row's flags (P1, t200: its build and an in-place refresh set them alike): icon and name in the
    primary colour where the effect runs on the selection, dimmed where not, its number and why."""
    color = TEXT_PRIMARY if r["runs"] else _ui().DIM
    sheet = f"color: {color}; text-align: left;"
    if row.styleSheet() != sheet:
        row.setIcon(K._crisp_icon(KIND_ICON.get(r["effect"], "fx-section"), ui.z.px(15), color))
        row.setStyleSheet(sheet)
    text = r["why"] if r["own"] else ", ".join(t for t in (f"from {r['source']}", r["why"]) if t)
    if why.text() != text:
        why.setText(text)
    if value.text() != r["value"]:
        value.setText(r["value"])


def _add_list(ui, props: dict, lay) -> None:
    """All locks with no effect: what an effect can do, one line each with its +."""
    from tools.fx.grooming.effects_panel import ADD_LABELS, KIND_LINES, KIND_TIPS
    U = _ui()
    z = ui.z
    text = ("No effect yet. The strands follow the hair mesh as it was measured." if props.get("effects_none_at_all")
            else "No effect on All locks. Some groups or locks have their own.")
    lay.addWidget(_line_note(ui, text, icon="info"))
    lay.addWidget(_caps(ui, "Add an effect", U._label(f"to {props.get('effects_words', '')}", "small")))
    lay.addWidget(ui_line())
    for kind, word in ADD_LABELS.items():
        line = QWidget()
        h = QHBoxLayout(line)
        h.setContentsMargins(z.px(4), z.px(3), 0, z.px(3))
        h.setSpacing(z.px(8))
        h.addWidget(_pix(KIND_ICON[kind], z.px(16), TEXT_LABEL), 0, Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(0)
        texts.addWidget(U._label(word, "name"))
        about = U._label(KIND_LINES[kind], "small")
        about.setWordWrap(True)
        texts.addWidget(about)
        h.addLayout(texts, 1)
        b = ui._icon_button("fx-plus", f"Add {word}. {KIND_TIPS[kind]}")
        b.setAccessibleName(f"Add {word} to {props.get('effects_name', '')}")
        b.clicked.connect(lambda _c=False, k=kind: ui._fire("effects_add", k))
        h.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(line)


def effect_rows(ui, props: dict, lay) -> list:
    """The Effects tab of a lock row: the effects lying on it, then the ones that reach it from the rows above, each with
    Make own (a copy on this row, in place of the one above). Returns (button, why, value) a row."""
    U = _ui()
    z = ui.z
    here = props.get("effects_here") or []
    if props.get("effects_empty"):
        _add_list(ui, props, lay)
        return []
    name = props.get("effects_name", "")
    own = [r for r in here if r["own"]]
    above = [r for r in here if not r["own"]]
    made: list = []
    named: list = []        # what says the row's name, set again by `name_effects` when another row is picked

    def part(title: str, rows: list, none: str) -> None:
        head = _caps(ui, title, U._label("top acts last", "small") if len(rows) > 1 else None)
        if rows is own:
            named.append((head.layout().itemAt(0).widget().setText, lambda n: own_caption(n).upper()))
        lay.addWidget(head)
        lay.addWidget(ui_line())
        if not rows:
            lab = U._label(none, "small")
            lab.setWordWrap(True)
            lab.setContentsMargins(z.px(4), z.px(6), 0, z.px(2))
            lay.addWidget(lab)
        for r in rows:
            line = QWidget()
            lh = QHBoxLayout(line)
            lh.setContentsMargins(0, 0, 0, 0)
            lh.setSpacing(z.px(8))
            row = QToolButton()
            row.setProperty("flat", True)
            row.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            row.setText(f"  {r['name']}")
            row.setToolTip("Open it in the tree" if r["own"] else f"Open it on {r['source']}")
            row.setMinimumHeight(max(24, z.px(28)))
            row.clicked.connect(lambda _c=False, i=r["id"]: ui._fire("open_effect", i))
            lh.addWidget(row)
            why = U._label("", "small")
            why.setWordWrap(True)
            lh.addWidget(why, 1)
            value = U._label("", "small", TEXT_PRIMARY)
            lh.addWidget(value)
            effect_flags(ui, row, why, value, r)
            if r["can_own"]:
                b = QToolButton()
                b.setText("Make own")
                b.setProperty("toggle", True)
                b.setMinimumHeight(max(24, z.px(26)))
                tip = f"A copy on {{}}, in place of the one on {r['source']}. The other locks keep theirs"
                b.setToolTip(tip.format(name))
                named.append((b.setToolTip, tip.format))
                b.setAccessibleName(f"Make own {r['name']}")
                b.clicked.connect(lambda _c=False, i=r["id"]: ui._fire("effects_make_own", i))
                lh.addWidget(b)
            lay.addWidget(line)
            made.append((row, why, value))

    part(own_caption(name), own, "None of its own. Add one with the + of its row, or a right click on its Guide cell.")
    if above:
        part("From the rows above", above, "")
    ui._fx_named = named
    return made


def own_caption(name: str) -> str:
    return f"Effects on {name}"


def name_effects(ui, name: str) -> None:
    """The Effects tab says another row's name (P1, t200: a pick of another lock with the same effects sets its Properties
    in place)."""
    for put, words in ui._fx_named:
        put(words(name))


def lock_extras(ui, props: dict, lay=None, parts: tuple = ("section", "effects")) -> list:
    """A lock's (group's, All locks') properties: its own shape (Section shape, Tilt) on the Settings tab's page, and
    the effects on the Effects tab's (`lay`). Returns the effect rows made, (button, why, value) each (P1, t200: a refresh
    sets them in place)."""
    z = ui.z
    lay = lay if lay is not None else ui._props_lay
    sec = props.get("section_row") if "section" in parts else None
    if sec:
        # v14: a dropdown. One key: the shapes for the whole strand; several (the shape changes along the strand) or
        # a drawn outline: its words, and Edit opens the Section shape editor, as the row did before
        from tools.fx.grooming.effects_panel import SHAPE_LABELS, SHAPE_TIPS
        whole = sec.get("keys", 1) == 1 and not sec.get("mixed")
        shown = sec.get("shape") if whole and sec.get("shape") in config.SECTION_PRESETS + (config.SECTION_AUTO,) \
            else None
        items = [(SHAPE_LABELS[k], ("whole", k), SHAPE_TIPS.get(k, "")) for k in (config.SECTION_AUTO,)
                 + config.SECTION_PRESETS] if whole else []
        current = ("whole", shown) if shown else None
        if current is None:
            items = [(sec["text"], None, "")] + items
        items.append(("Edit in Section shape…", ("edit", ""), "Keys along the strand, roundness, a drawn outline"))
        b = dropdown(ui, items, current, lambda v: ui._fire("section_whole", v[1]) if v[0] == "whole"
                     else ui._fire("section_open"))
        # W1 (note 23): no source column; where the shape comes from is the tooltip, bold says "set here"
        b.setToolTip(sec["tip"].replace("click to edit it", "pick a shape, or Edit for keys along the strand")
                     + (f". From {sec['source']}" if sec.get("source") else ". Set here"))
        b.setAccessibleName("Section shape")
        if sec.get("own"):
            f = b.font()
            f.setWeight(f.Weight.DemiBold)
            b.setFont(f)
        holder = QWidget()
        hh = QHBoxLayout(holder)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(z.px(10))
        hh.addWidget(b)
        hh.addStretch(1)
        lay.addWidget(_row(ui, "Section shape", holder, "The shape of the lock's cross-section"))
    tilt = props.get("tilt_row") if "section" in parts else None
    if tilt:
        edit = QToolButton()
        edit.setText("Edit points")
        edit.setProperty("toggle", True)
        edit.setMinimumHeight(max(24, z.px(28)))
        edit.setToolTip("Each handle's tilt is set in Edit points (Enter), in the viewport")
        edit.clicked.connect(lambda: ui._fire("set_tool", "points"))
        holder = QWidget()
        hh = QHBoxLayout(holder)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(z.px(10))
        words = _ui()._label(tilt["text"], "small", TEXT_PRIMARY)
        ui._props_parts["tilt"] = words   # t157: another lock's, set in place
        hh.addWidget(words)
        hh.addWidget(edit)
        hh.addStretch(1)
        lay.addWidget(_row(ui, "Tilt", holder, "How far the lock's section is turned about its own line, per handle"))
    if "effects" in parts and "effects_here" in props:
        return effect_rows(ui, props, lay)
    return []


# ---------------------------------------------------------------------------
# Color by "Influence: <effect>" (view state) in the view bar's Color by
# ---------------------------------------------------------------------------
def set_influence_choice(ui, name: str, on: bool) -> None:
    """Color by offers "Influence: <name>" while an effect is selected or its influence is shown; on = chosen.
    Hidden until v0.3.1 (config.SHOW_INFLUENCE): never offered."""
    if not config.SHOW_INFLUENCE:
        name, on = "", False
    combo = ui._color_combo
    was = ui._filling
    ui._filling = True
    at = combo.findData("influence")
    if name:
        text = f"Influence: {name}"
        if at < 0:
            combo.addItem(text, "influence")
            at = combo.count() - 1
        else:
            combo.setItemText(at, text)
        combo.setItemData(at, "Color the strands by this effect's weight (view only, not saved)",
                          Qt.ItemDataRole.ToolTipRole)
    elif at >= 0 and not on:
        combo.removeItem(at)
        at = -1
    if on and at >= 0:
        combo.setCurrentIndex(at)
    elif not on and combo.currentData() == "influence":
        combo.setCurrentIndex(max(0, combo.findData(getattr(ui, "_color_by", "lock"))))
    ui._influence_on = bool(on and at >= 0)
    ui._filling = was
    # the combo's own font (the sheet's px size), as Qt draws it: Qt clips a combo's text, it never elides it
    fm = QFontMetrics(combo.font())
    words = max(fm.horizontalAdvance(combo.itemText(i)) for i in range(combo.count()))
    combo.setMinimumWidth(min(words + ui.z.px(84), ui.z.px(260)))   # padding, arrow and frame: measured in a grab


__all__ = ["build_left", "show_effects_tab", "show_effects", "set_selection", "effect_props", "mask_props",
           "lock_extras", "effects_shape", "name_effects", "effect_flags", "set_influence_choice", "sheet", "set_counts"]
