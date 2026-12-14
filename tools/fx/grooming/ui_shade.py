"""Quick shade (t166, layout C, the user's pick 2026-12-09), its look in a tab of its own (t177, layout A, the user's
pick 2026-12-11: "phần shading nên có mục riêng").

XGen / Ornatrix style viewport hair, not Karma's look: every lock drawn as strands at its real width, one hair colour
with darker roots and lighter tips, a random per strand, a classic Principled hair material (a live highlight that
follows the camera), and the lock (or group) colour mixed over it by the overlay.

  view bar   ... Isolate  X-ray  [Shade]
               Shade        the toggle (view state: not saved, no undo step, off when the scene opens); Display › Shade
                            is the same toggle
  Properties  Settings | Measured | Effects | Shading
               Shading      on a lock, a group or All locks:
                 Shade       the same toggle as a checkbox (view state)
                 Lock color  how much of the lock colour shows (0-100 %), saved for this user like the X-ray strength,
                             no undo step; the viewport follows the slider while it moves
                 HAIR        Hair color, Color ramp, Random
                 Color ramp  root (left) to tip (right), t191 (the user's pick B, 2026-12-12), in place of Root
                             darkness / length and Tip lightness (a level without a ramp draws them, as before):
                               [Natural] [Ombre] [Two-tone] [Tips] [Roots]      preset chips
                               |o====o==========o|                              the bar: click adds, drag moves
                               [sw] 0    Hair color x 0.35   x                  one line a key
                               [Smooth|Linear|Hard]          set here  (reset)
                             The whole ramp is inherited lock > group > All locks, never key by key.
                 MATERIAL    Roughness, its random and min, Metallic, Reflect; then Reset look
               HAIR and MATERIAL are the selection's level, by Settings' rule (the user's pick, 2026-12-11): All locks
               is the node's look; a group or locks set their own in groom_data (lock > group > All locks, the
               Settings marks and Reset). Hair color below All locks is the Viewport color (schema 13). A group /
               lock with its own material takes one of config.SHADE_SETS - 1 material sets (the viewport reads no
               per-strand roughness). One undo step a change (a slider writes on release, a keyboard step at once).

The popover of t166 closed as soon as the artist orbited the viewport; a tab stays open while they look. Publish stays
the only accent button; Shade on is a checked toggle (tinted fill, accent icon) like Isolate.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)

from tools.fx.auto_material.ui import ACCENT, BG_APP, LINE, LUCIDE, TEXT_LABEL, TEXT_META, TEXT_PRIMARY
from tools.fx.grooming import config, limits, shade_ramp
from tools.fx.grooming import numfield

LUCIDE.setdefault("blend", '<circle cx="9" cy="9" r="7"/><circle cx="15" cy="15" r="7"/>')

SHADE_TIP = ("Shade: every lock drawn as strands at its real width, in one hair color with darker roots and lighter"
             " tips, under a hair material with a live highlight (view only, not saved). Properties › Shading sets"
             " the look")
TAB_TIP = "Shading: the hair look of the whole groom and how much lock color shows (whatever is selected)"
OVERLAY_TIP = "How much of each lock's color (or its group's: Color by) shows over the hair color (view only)"
LOOK_CAPTION = "the whole groom, saved with the node"
# Hair colours to start from (sRGB-ish display values), the last one custom
HAIR_PRESETS = (("Black", (0.03, 0.025, 0.02)), ("Dark brown", (0.12, 0.07, 0.04)),
                ("Brown", (0.42, 0.28, 0.16)), ("Auburn", (0.45, 0.16, 0.07)), ("Blonde", (0.78, 0.6, 0.36)),
                ("Grey", (0.55, 0.55, 0.53)), ("White", (0.9, 0.9, 0.88)))
# t191: the Color ramp takes the place of Root darkness / length and Tip lightness (they stay the classic profile's,
# what a level without a ramp draws and what Natural starts from)
LOOK_GROUPS = (("Hair", ("shade_color", "shade_ramp", "shade_random")),
               ("Material", ("shade_rough", "shade_rough_rand", "shade_rough_min", "shade_metallic", "shade_reflect")))


def _ui():
    from tools.fx.grooming import ui as U
    return U


def overlay_text(amount: float) -> str:
    return f"Lock color {int(round(amount * 100))}%"


def _same(a, b) -> bool:
    return all(abs(x - y) < 2e-3 for x, y in zip(a, b))


def preset_name(rgb) -> str:
    """The preset a colour is, else "Custom"."""
    named = [n for n, c in HAIR_PRESETS if rgb is not None and _same(c, rgb)]
    return named[0] if named else "Custom"


def build_shade(ui) -> QWidget:
    """The Shade toggle in the view bar's toggles (t177: the look is the Shading tab's, the overlay too)."""
    btn = ui._icon_button("blend", SHADE_TIP, checkable=True)
    btn.setAccessibleName("Shade")
    btn.clicked.connect(lambda on: ui._fire("set_shade", bool(on)))
    if not hasattr(ui, "_shade_overlay"):
        try:
            ui._shade_overlay = float(_ui().load_prefs().get("shade_overlay", config.SHADE_OVERLAY_DEFAULT))
        except (TypeError, ValueError):
            ui._shade_overlay = config.SHADE_OVERLAY_DEFAULT
    ui._shade = {"button": btn}
    set_shade_state(ui, False, ui._shade_overlay)
    return btn


def set_shade_state(ui, on: bool, overlay: float) -> None:
    """The toggle as the node has it; the Shading tab's checkbox, overlay row and tab word follow."""
    s = ui._shade
    s["button"].setChecked(bool(on))
    ui._recolor_icon(s["button"], ACCENT if on else TEXT_LABEL)
    page = _live_page(ui)
    if page is not None:
        page.show_state(bool(on), overlay)
    tabs = getattr(ui, "_props_tabs", None)
    try:
        b = tabs.buttons.get("shading") if tabs is not None else None
        if b is not None:
            b.setText(tab_title(bool(on)))
    except RuntimeError:   # tabs Qt deleted with the last rebuild
        pass


def tab_title(on: bool) -> str:
    return "Shading  on" if on else "Shading"


def _swatch(color, size: int) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(QColor.fromRgbF(*[min(max(c, 0.0), 1.0) for c in color]))
    return QIcon(pm)


def _live_page(ui):
    page = getattr(ui, "_shading_page", None)
    if page is None:
        return None
    try:
        page.objectName()
    except RuntimeError:   # deleted with the last rebuild
        ui._shading_page = None
        return None
    return page


def refresh_page(ui, shade: dict | None = None) -> None:
    """The Shading tab's values (`shade`: props["shade"] as the controller made it; None: as shown)."""
    page = _live_page(ui)
    if page is not None:
        page.fill(shade)


def shading_page(ui, props: dict, compact: bool) -> QWidget:
    """Properties › Shading (t177 A): built with every rebuild of Properties, from props["shade"]."""
    page = ShadingPage(ui, props, compact)
    ui._shading_page = page
    return page


def _look_row_class():
    U = _ui()

    class _LookRow(U._SettingRow):
        """All locks' look row: the node's value, no levels above but the tool's default."""

        def _show_source(self, s: dict) -> None:
            super()._show_source(s)
            own = bool(s["resettable"])
            self.source_name = "the tool's default"
            where = "Changed for this groom." if own else "The tool's default."
            (self.combo or self.field).setToolTip(where)
            self._name.setToolTip((s["tip"] + "\n\n" if s.get("tip") else "") + where)
            self._reset.setToolTip("Reset: back to the tool's default")

        def reset_actions(self):
            return [("Reset to the tool's default", lambda: self._on_reset(self.key))] if self.own else []

    return _LookRow


LEVEL_CAPTIONS = {"defaults": "All locks: the whole groom, saved with the node"}


class ShadingPage(QWidget):
    """The tab's rows, as the Settings tab's (label left, mark, value field, slider, Reset). Shade and Lock color are
    the groom's view state; HAIR and MATERIAL are the selection's level (t177): All locks the node's look, a group or
    locks their own in groom_data (lock > group > All locks), one undo step a change."""

    def __init__(self, ui, props: dict, compact: bool) -> None:
        super().__init__()
        U = _ui()
        self.ui = ui
        self.setObjectName("ShadingPage")
        z = ui.z
        lw = U.label_width(z, compact)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, z.px(4), 0, 0)
        lay.setSpacing(0)
        self._dialog = None
        self._color_combo = None
        self.ramp_row = None
        self.rows: dict = {}
        self.setStyleSheet(f"QWidget#RampKey[picked=\"true\"] {{ background: {_ui().SELECTED}; }}")
        shade = props.get("shade") or {}
        self.level = shade.get("level", "defaults")
        Row = _look_row_class() if self.level == "defaults" else U._SettingRow
        tight = bool(getattr(ui, "_tight", False))

        from tools.fx.grooming import ui_effects as E
        holder = QWidget()
        hh = QHBoxLayout(holder)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(z.px(10))
        self.check = QCheckBox("On")
        self.check.setAccessibleName("Shade")
        self.check.setToolTip(SHADE_TIP)
        self.check.clicked.connect(lambda on: ui._fire("set_shade", bool(on)))
        hh.addWidget(self.check)
        note = U._label("view only: not saved, off when the scene opens", "small")
        note.setWordWrap(True)
        hh.addWidget(note, 1)
        lay.addWidget(E._row(ui, "Shade", holder, SHADE_TIP))

        def row(cls, spec: dict, on_set, on_reset, on_preview=None):
            r = cls(spec, z, on_set, on_reset, on_preview, compact=compact, tight=tight)
            self.rows[spec["key"]] = r
            lay.addWidget(r)

        default = config.SHADE_OVERLAY_DEFAULT
        row(_look_row_class(), self._overlay_spec(ui._shade_overlay), lambda _k, v: ui.set_shade_overlay(v),
            lambda _k: ui.set_shade_overlay(default), lambda _k, v: ui._fire("set_shade_overlay", v))
        if shade.get("legend") and not getattr(ui, "_narrow", False):
            lay.addSpacing(z.px(10))
            lay.addWidget(ui._marks_legend(shade["legend"], lw))   # the marks in words, as on Settings
        specs = {sp["key"]: sp for sp in shade.get("rows") or []}
        for title, names in LOOK_GROUPS:
            caption = LEVEL_CAPTIONS.get(self.level, "") if title == "Hair" else self._sets_caption(shade)
            head = ui._section_head(title, caption, lw)
            if title == "Material" and shade.get("over"):
                head.setToolTip(f"Every material set is taken ({config.SHADE_SETS - 1}): {len(shade['over'])} locks"
                                " draw with All locks' material")
            lay.addWidget(head)
            for name in names:
                if name == "shade_color":
                    self._color_row(ui, props, lay, shade)
                    continue
                if name == "shade_ramp":
                    if shade.get("ramp"):
                        self.ramp_row = RampRow(ui, dict(shade["ramp"], level=self.level), compact, tight)
                        lay.addWidget(self.ramp_row)
                    continue
                if name not in specs:
                    continue
                row(Row, specs[name], lambda k, v: ui._fire("set_shade_value", k, v),
                    lambda k: ui._fire("reset_shade_value", k))
        here = self.level != "defaults"
        reset = QPushButton("Reset look here" if here else "Reset look")
        reset.setIcon(U._lucide_icon("rotate-ccw", z.px(14)))
        reset.setToolTip("This level's own look and Hair color off: it follows its group / All locks again (one undo"
                         " step)" if here else "Every hair and material setting of All locks back to the tool's"
                         " default (one undo step)")
        reset.clicked.connect(lambda: ui._fire("reset_selection_look"))
        rr = QWidget()
        rl = QHBoxLayout(rr)
        rl.setContentsMargins(0 if tight else lw + z.px(14), z.px(8), 0, z.px(4))
        rl.addWidget(reset)
        rl.addStretch(1)
        lay.addWidget(rr)
        self.fill(shade)

    @staticmethod
    def _sets_caption(shade: dict) -> str:
        used = shade.get("sets_used", 0)
        if not used:
            return ""
        return f"{used} of {config.SHADE_SETS - 1} extra material sets in use" + (
            f"; {len(shade['over'])} locks left on All locks'" if shade.get("over") else "")

    def _color_row(self, ui, props: dict, lay, shade: dict) -> None:
        """Hair color: All locks' is the node's colour; a group's / the locks' is their Viewport color (schema 13)."""
        from tools.fx.grooming import ui_effects as E
        if self.level != "defaults":
            viewport_color_row(ui, props, lay, label="Hair color")
            return
        self._color_slot = QWidget()
        self._color_lay = QHBoxLayout(self._color_slot)
        self._color_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(E._row(ui, "Hair color", self._color_slot,
                             "The groom's hair color: a preset, or Custom… for any color"))

    @staticmethod
    def _overlay_spec(amount: float) -> dict:
        d = config.SHADE_OVERLAY_DEFAULT
        return {"key": "shade_overlay", "label": "Lock color", "unit": "%", "scale": 100.0, "range": (0.0, 1.0),
                "value": amount, "resettable": abs(amount - d) > 1e-6, "source": "default", "mark": "",
                "tip": OVERLAY_TIP,
                "limit": limits.Limit(0.0, 100.0, "%")}

    def show_state(self, on: bool, overlay: float) -> None:
        self.check.setChecked(on)
        r = self.rows.get("shade_overlay")
        if r is not None:
            r.update_from(self._overlay_spec(overlay))

    def fill(self, shade: dict | None = None) -> None:
        """The values set in place (the slider under the mouse stays)."""
        ui = self.ui
        if shade:
            for spec in shade.get("rows") or []:
                r = self.rows.get(spec["key"])
                if r is not None:
                    r.update_from(spec)
            if self.level == "defaults":
                self._fill_color(shade.get("color", config.SHADE_LOOK["shade_color"][1]))
            if self.ramp_row is not None and shade.get("ramp"):
                self.ramp_row.update_from(dict(shade["ramp"], level=self.level))
        self.show_state(bool(ui._shade["button"].isChecked()), ui._shade_overlay)

    def _fill_color(self, rgb) -> None:
        """All locks' Hair color dropdown made again for the colour the node has (the old one goes later: it may be
        the one whose pick got us here)."""
        from tools.fx.grooming import ui_effects as E
        z = self.ui.z
        rgb = tuple(float(c) for c in rgb)
        if self._color_combo is not None and getattr(self, "_color_shown", None) == rgb:
            return
        name = preset_name(rgb)
        items = [(n, ("preset", n), "", _swatch(c, z.px(14))) for n, c in HAIR_PRESETS]
        if name == "Custom":
            items = [("Custom", None, "", _swatch(rgb, z.px(14)))] + items
            current = None
        else:
            current = ("preset", name)
        items += [("-", None, ""), ("Custom…", ("custom", None), "Pick any color")]
        presets = dict(HAIR_PRESETS)

        def pick(val) -> None:
            if val[0] == "preset":
                self.ui._fire("set_shade_look", shade_color=presets[val[1]])
            else:
                self._custom(rgb)
        c = E.dropdown(self.ui, items, current, pick)
        c.setAccessibleName("Hair color")
        if self._color_combo is not None:
            self._color_combo.hide()
            self._color_combo.deleteLater()
        self._color_lay.insertWidget(0, c)
        if self._color_lay.count() == 1:
            self._color_lay.addStretch(1)
        self._color_combo, self._color_shown = c, rgb

    def _custom(self, now) -> None:
        """Qt's colour dialog, modeless (a modal one would block Houdini); its pick is one undo step."""
        if self._dialog is None:
            self._dialog = QColorDialog(self.window())
            self._dialog.colorSelected.connect(
                lambda c: self.ui._fire("set_shade_look", shade_color=(c.redF(), c.greenF(), c.blueF())))
        self._dialog.setCurrentColor(QColor.fromRgbF(*now))
        self._dialog.show()
        self._dialog.raise_()


def viewport_color_row(ui, props: dict, lay, label: str = "Viewport color") -> None:
    """Settings › Viewport color (schema 13), a group's or the selected locks': a swatch button with the hair presets,
    Custom… and None (Reset: the value comes from the group again, or the groom's hair colour). Bold = set here."""
    row = props.get("viewport_color_row")
    if not row:
        return
    from tools.fx.grooming import ui_effects as E
    z = ui.z
    v = row.get("value")
    named = [n for n, rgb in HAIR_PRESETS if v is not None and all(abs(a - c) < 2e-3 for a, c in zip(rgb, v))]
    # v14: a dropdown with swatches. The current entry: Hair color (none set), a preset, or Custom / mixed as a label
    items = [("Inherited", ("none", None), "No colour of its own: its group's, else All locks' hair colour", None)]
    items += [(n, ("preset", n), "", _swatch(rgb, z.px(14))) for n, rgb in HAIR_PRESETS]
    if row.get("mixed"):
        current, items = None, [("mixed", None, "")] + items
    elif v is None:
        current = ("none", None)
    elif named:
        current = ("preset", named[0])
    else:
        current, items = None, [("Custom", None, "", _swatch(v, z.px(14)))] + items
    items += [("-", None, ""), ("Custom…", ("custom", None), "Pick any colour")]
    presets = dict(HAIR_PRESETS)

    def pick(val) -> None:
        if val[0] == "preset":
            ui._fire("set_viewport_color", presets[val[1]])
        elif val[0] == "custom":
            _custom_viewport_color(ui, v)
        elif row.get("own"):
            ui._fire("reset_viewport_color")
    b = E.dropdown(ui, items, current, pick)
    b.setAccessibleName(label)
    source = row.get("source")
    b.setToolTip(row["tip"] + (f". From {source}" if source else (". Set here" if row.get("own") else "")))
    if row.get("own"):
        f = b.font()
        f.setWeight(f.Weight.DemiBold)
        b.setFont(f)
    holder = QWidget()
    hh = QHBoxLayout(holder)
    hh.setContentsMargins(0, 0, 0, 0)
    hh.addWidget(b)
    hh.addStretch(1)
    lay.addWidget(E._row(ui, label, holder, row["tip"]))


def _custom_viewport_color(ui, now) -> None:
    """Qt's colour dialog, modeless (a modal one would block Houdini); its pick is one undo step."""
    dlg = getattr(ui, "_viewport_color_dialog", None)
    if dlg is None:
        dlg = QColorDialog(ui.window())
        dlg.colorSelected.connect(lambda c: ui._fire("set_viewport_color", (c.redF(), c.greenF(), c.blueF())))
        ui._viewport_color_dialog = dlg
    dlg.setCurrentColor(QColor.fromRgbF(*(now or config.SHADE_LOOK["shade_color"][1])))
    dlg.show()
    dlg.raise_()


# ---------------------------------------------------------------------------
# t191: the Color ramp row (mockup B, the user's pick 2026-12-12): preset chips, a painted bar whose handles drag,
# every key on a line of its own, the blend. The ramp is one setting of the level (lock > group > All locks, whole)
# ---------------------------------------------------------------------------
RAMP_TIP = ("Color ramp: the hair color from root (left) to tip (right). A key follows Hair color (Hair color x a"
            " brightness) or has its own color (dyed tips, a two-tone band). Click the bar to add a key, drag a handle"
            " to move it, Del removes the picked one. View only: never in the hair or the publish")
CLASSIC_WORDS = "darker roots, lighter tips"


def _clip(c) -> QColor:
    return QColor.fromRgbF(*[min(max(float(x), 0.0), 1.0) for x in c])


def ramp_color(ramp, classic, hair, u: float):
    """What the bar paints at u: the ramp, else the classic profile (t166's formula: the viewport's colours)."""
    if ramp is not None:
        return shade_ramp.evaluate(ramp, hair, u)
    return shade_ramp.classic(*classic, hair, u)


def ramp_gradient(ramp, classic, hair, x0: float, x1: float, steps: int = 48) -> QLinearGradient:
    g = QLinearGradient(x0, 0, x1, 0)
    for i in range(steps + 1):
        u = i / steps
        g.setColorAt(u, _clip(ramp_color(ramp, classic, hair, u)))
    return g


def _ramp_icon(ramp, classic, hair, w: int, h: int) -> QIcon:
    pm = QPixmap(w, h)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.fillRect(QRectF(0, 0, w, h), ramp_gradient(ramp, classic, hair, 0, w, 16))
    p.end()
    return QIcon(pm)


class _RampBar(QWidget):
    """The painted ramp and a handle a key. A press on a handle picks it and drags it (the bar repaints, one write on
    release), a press elsewhere adds a key there; Left / Right move the picked key 0.01 (a write a step), Del removes
    it. Hollow handles: the level has no ramp of its own (the first edit makes one)."""

    def __init__(self, row: "RampRow") -> None:
        super().__init__()
        self.row = row
        z = row.z
        self.setObjectName("RampBar")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(z.px(34))
        self.setMinimumWidth(z.px(120))
        self.setAccessibleName("Color ramp")
        self.setToolTip(RAMP_TIP)
        self._drag: int | None = None
        self._drag_pos: float | None = None

    def _inset(self) -> tuple[float, float]:
        half = self.row.z.px(6)
        return half, max(self.width() - half, half + 1)

    def u_at(self, x: float) -> float:
        a, b = self._inset()
        return min(max((x - a) / (b - a), 0.0), 1.0)

    def x_of(self, u: float) -> float:
        a, b = self._inset()
        return a + (b - a) * u

    def shown_ramp(self):
        r = self.row.ramp
        if r is not None and self._drag is not None and self._drag_pos is not None:
            r = shade_ramp.with_key(r, self._drag, pos=self._drag_pos) or r
        return r

    def paintEvent(self, _e) -> None:  # noqa: N802
        z = self.row.z
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        a, b = self._inset()
        top, h = z.px(4), self.height() - z.px(8)
        ramp = self.shown_ramp()
        rect = QRectF(a, top, b - a, h)
        p.fillRect(rect, ramp_gradient(ramp, self.row.classic, self.row.hair, a, b))
        p.setPen(QPen(QColor(LINE), 1))
        p.drawRect(rect)
        if ramp is None:
            p.end()
            return
        own = self.row.own
        hw = z.px(5)
        for i, k in enumerate(ramp["keys"]):
            x = self.x_of(k["pos"])
            r = QRectF(x - hw, 1, 2 * hw, self.height() - 2)
            picked = i == self.row.picked
            if own:
                p.setBrush(_clip(shade_ramp.key_color(k, self.row.hair)))
            else:
                p.setBrush(Qt.BrushStyle.NoBrush)
            w = max(2, z.px(2))
            # a dark ring under the coloured one: a handle reads on a pale tip and a black root alike; its ends
            # above and below the bar sit on the window (contrast pairs "t191 ramp handle")
            p.setPen(QPen(QColor(BG_APP), w + 2))
            p.drawRoundedRect(r, z.px(2), z.px(2))
            p.setPen(QPen(QColor(ACCENT if picked else TEXT_PRIMARY if own else TEXT_META), w))
            p.drawRoundedRect(r, z.px(2), z.px(2))
        p.end()

    def _handle_at(self, x: float) -> int | None:
        ramp = self.row.ramp
        if ramp is None:
            return None
        best, dist = None, self.row.z.px(7)
        for i, k in enumerate(ramp["keys"]):
            d = abs(self.x_of(k["pos"]) - x)
            if d <= dist:
                best, dist = i, d
        return best

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(e)
        x = e.position().x()
        i = self._handle_at(x)
        if i is None:
            self.row.add_key(self.u_at(x))
            return
        self.row.pick(i)
        self._drag, self._drag_pos = i, None

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._drag is None:
            return
        self._drag_pos = self.u_at(e.position().x())
        self.row.show_pos(self._drag_pos)
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        i, pos = self._drag, self._drag_pos
        self._drag, self._drag_pos = None, None
        if i is not None and pos is not None:
            self.row.move_key(i, pos)
        self.update()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        k = e.key()
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.row.remove_key(self.row.picked)
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right) and self.row.ramp is not None:
            step = 0.01 if k == Qt.Key.Key_Right else -0.01
            cur = self.row.ramp["keys"][self.row.picked]["pos"]
            self.row.move_key(self.row.picked, min(max(cur + step, 0.0), 1.0))
        else:
            super().keyPressEvent(e)


class RampRow(QWidget):
    """Properties › Shading › Color ramp (t191 B). `spec` is props["shade"]["ramp"] (`ShadeMixin._ramp_spec`):
    value (None: the classic profile), own, mark, hair, classic. Every edit is one write of the whole ramp
    (`set_shade_ramp`, one undo step); the first edit on a level without its own starts from what it shows."""

    def __init__(self, ui, spec: dict, compact: bool, tight: bool) -> None:
        super().__init__()
        U = _ui()
        self.ui, self.z = ui, ui.z
        z = self.z
        self.setObjectName("RampRow")
        self.setProperty("setting", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._dialog = None
        self._dialog_key = 0
        tight = tight or compact   # narrow: the name above, so bar and keys get the row's whole width
        outer = QVBoxLayout(self) if tight else QHBoxLayout(self)
        outer.setContentsMargins(z.px(4), z.px(4), z.px(2), z.px(6))
        outer.setSpacing(z.px(2) if tight else z.px(10))
        head = QWidget()
        hh = QHBoxLayout(head)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(z.px(4))
        self._name = U._label("Color ramp", "body")
        self._name.setProperty("parmlabel", True)
        self._name.setToolTip(RAMP_TIP)
        self._name.setAlignment((Qt.AlignmentFlag.AlignLeft if tight else Qt.AlignmentFlag.AlignRight)
                                | Qt.AlignmentFlag.AlignTop)
        self._mark = QLabel()
        self._mark.setObjectName("SetMark")
        self._mark.setFixedSize(max(3, z.px(4)), max(16, z.px(18)))
        if tight:
            hh.addWidget(self._name)
            hh.addWidget(self._mark, 0, Qt.AlignmentFlag.AlignVCenter)
            hh.addStretch(1)
        else:
            lw = U.label_width(z, compact)
            self._name.setFixedWidth(lw)
            col = QVBoxLayout()
            col.setContentsMargins(0, z.px(4), 0, 0)
            col.addWidget(self._name)
            col.addStretch(1)
            hh.addLayout(col)
            mark_col = QVBoxLayout()
            mark_col.setContentsMargins(0, z.px(4), 0, 0)
            mark_col.addWidget(self._mark)
            mark_col.addStretch(1)
            hh.addLayout(mark_col)
        outer.addWidget(head, 0)
        body = QWidget()
        self._body = QVBoxLayout(body)
        self._body.setContentsMargins(0, 0, 0, 0)
        self._body.setSpacing(z.px(6))
        outer.addWidget(body, 1)
        # preset chips
        self.chips: dict[str, QToolButton] = {}
        chips = []
        for name in shade_ramp.PRESETS:
            b = QToolButton()
            b.setProperty("toggle", True)
            b.setCheckable(True)
            b.setText(name)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            b.setToolTip(shade_ramp.PRESET_TIPS[name] + " (one undo step)")
            b.setIconSize(QSize(z.px(22), z.px(8)))
            b.clicked.connect(lambda _c=False, n=name: self.pick_preset(n))
            self.chips[name] = b
            chips.append((b, False))
        from tools.fx.grooming import ui_spine as SP
        self._chips = SP._Flow(chips, z.px(4))
        self._body.addWidget(self._chips)
        self.bar = _RampBar(self)
        self._body.addWidget(self.bar)
        self._keys_box = QWidget()
        self._keys = QVBoxLayout(self._keys_box)
        self._keys.setContentsMargins(0, 0, 0, 0)
        self._keys.setSpacing(0)
        self._body.addWidget(self._keys_box)
        # blend, where it comes from, reset
        foot = QWidget()
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(z.px(4))
        self.blends: dict[str, QToolButton] = {}
        for b_name in shade_ramp.BLENDS:
            b = QToolButton()
            b.setProperty("toggle", True)
            b.setCheckable(True)
            b.setText(shade_ramp.BLEND_LABELS[b_name])
            b.setToolTip({"smooth": "Keys blend softly into each other", "linear": "Keys blend in straight lines",
                          "hard": "No blend: each key's color holds until the next key (bands)"}[b_name])
            b.clicked.connect(lambda _c=False, n=b_name: self.set_blend(n))
            self.blends[b_name] = b
            fl.addWidget(b)
        self.source = U._label("", "small")
        self.source.setWordWrap(True)          # "darker roots, lighter tips" must not widen a docked column
        self.source.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.source.setMinimumWidth(z.px(40))
        fl.addWidget(self.source, 1)
        self._reset = QToolButton()
        self._reset.setObjectName("SetReset")
        self._reset.setIcon(U._lucide_icon("rotate-ccw", z.px(14)))
        self._reset.setProperty("flat", True)
        self._reset.setAccessibleName("Reset color ramp")
        self._reset.setFixedSize(max(24, z.px(28)), max(24, z.px(28)))
        self._reset.clicked.connect(lambda: self.ui._fire("reset_shade_ramp"))
        fl.addWidget(self._reset)
        self._body.addWidget(foot)
        self.ramp = None
        self.picked = int(getattr(ui, "_ramp_picked", 0))
        self.update_from(spec)

    # ---- state ----
    def update_from(self, spec: dict) -> None:
        self.spec = spec
        self.hair = tuple(spec.get("hair") or config.SHADE_LOOK["shade_color"][1])
        self.classic = tuple(spec.get("classic") or (0.35, 1.0, 1.35))
        self.own = bool(spec.get("own"))
        self.ramp = shade_ramp.clean(spec.get("value"))
        if self.ramp is not None:
            self.picked = min(max(self.picked, 0), len(self.ramp["keys"]) - 1)
        mark = spec.get("mark") or ""
        for w, prop, val in ((self._mark, "mark", mark), (self._name, "own", self.own)):
            if w.property(prop) != val:
                w.setProperty(prop, val)
                w.style().unpolish(w)
                w.style().polish(w)
        z = self.z
        name = shade_ramp.preset_of(self.ramp)
        if self.ramp is not None and name is None and shade_ramp.same(self.ramp, shade_ramp.natural(*self.classic)):
            name = "Natural"
        for n, b in self.chips.items():
            b.setChecked(n == name)
            b.setIcon(_ramp_icon(shade_ramp.preset(n, *self.classic), self.classic, self.hair, z.px(22), z.px(8)))
        blend = self.ramp["blend"] if self.ramp is not None else None
        for n, b in self.blends.items():
            b.setChecked(n == blend)
        self.source.setText(self._source_text())
        self.source.setToolTip(self._where())
        self._reset.setVisible(self.own and mark != "some")
        self._reset.setToolTip("Reset: no ramp of its own; " + ("the classic darker roots and lighter tips again"
                                                               if spec.get("level") == "defaults" else
                                                               "it follows its group / All locks again"))
        self._fill_keys()
        self.bar.update()

    def _source_text(self) -> str:
        s = self.spec
        if s.get("mixed"):
            return "mixed"
        if s.get("mark") == "some":
            n, m = s.get("set_on") or (0, 0)
            return f"set on {n} of {m}"
        if self.own:
            return "set here"
        if self.ramp is None:
            return CLASSIC_WORDS
        return f"from {s.get('source_name') or 'All locks'}"

    def _where(self) -> str:
        if self.own:
            return "Set here. Lock > group > All locks: the whole ramp, never key by key"
        if self.ramp is None:
            return ("No ramp at this level or above: Root darkness / length and Tip lightness draw the hair (the"
                    " first edit starts a ramp from it)")
        return f"Inherited from {self.spec.get('source_name') or 'All locks'}; an edit makes it this level's own"

    def base(self) -> dict:
        """What an edit starts from: the ramp shown, else the classic profile as keys (Natural)."""
        return self.ramp if self.ramp is not None else shade_ramp.natural(*self.classic)

    # ---- the key lines ----
    def _fill_keys(self) -> None:
        while self._keys.count():
            w = self._keys.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        if self.ramp is None:
            return
        for i, k in enumerate(self.ramp["keys"]):
            self._keys.addWidget(self._key_line(i, k))

    def _key_line(self, i: int, k: dict) -> QWidget:
        U = _ui()
        z = self.z
        line = QWidget(self._keys_box)
        line.setObjectName("RampKey")
        line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        line.setProperty("picked", i == self.picked)
        h = QHBoxLayout(line)
        h.setContentsMargins(z.px(2), z.px(1), z.px(2), z.px(1))
        h.setSpacing(z.px(6))
        sw = QToolButton(line)
        sw.setIcon(_swatch(shade_ramp.key_color(k, self.hair), z.px(14)))
        sw.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        sw.setAccessibleName(f"Key {i + 1} color")
        sw.setToolTip("This key's color: follow Hair color, a hair color, or any color")
        sw.setMenu(self._key_menu(i, k, sw))
        h.addWidget(sw)
        pos = QLineEdit(line)
        pos.setProperty("value", True)
        pos.setFixedWidth(z.px(60))
        pos.setText(_num_text(k["pos"]))
        pos.setAccessibleName(f"Key {i + 1} place")
        pos.setToolTip("Where along the strand: 0 root, 1 tip")
        pos.editingFinished.connect(lambda e=pos, n=i: self._typed(n, "pos", e.text()))
        h.addWidget(pos)
        if "mul" in k:
            word = U._label("Hair color ×", "body")
            h.addWidget(word)
            mul = QLineEdit(line)
            mul.setProperty("value", True)
            mul.setFixedWidth(z.px(60))
            mul.setText(_num_text(k["mul"]))
            mul.setAccessibleName(f"Key {i + 1} brightness")
            mul.setToolTip("Hair color times this (1: the Hair color itself)")
            mul.editingFinished.connect(lambda e=mul, n=i: self._typed(n, "mul", e.text()))
            h.addWidget(mul)
        else:
            named = preset_name(k["rgb"])
            h.addWidget(U._label("Own color" if named == "Custom" else named, "body"))
        h.addStretch(1)
        rm = QToolButton(line)
        rm.setProperty("flat", True)
        rm.setIcon(U._lucide_icon("x", z.px(14)))
        rm.setFixedSize(max(24, z.px(28)), max(24, z.px(28)))
        rm.setAccessibleName(f"Remove key {i + 1}")
        rm.setToolTip("Remove this key (Del on the bar)" if len(self.ramp["keys"]) > shade_ramp.KEYS_MIN
                      else f"A ramp keeps {shade_ramp.KEYS_MIN} keys at least")
        rm.setEnabled(len(self.ramp["keys"]) > shade_ramp.KEYS_MIN)
        rm.clicked.connect(lambda _c=False, n=i: self.remove_key(n))
        h.addWidget(rm)
        line.mousePressEvent = lambda _e, n=i: self.pick(n)
        return line

    def _key_menu(self, i: int, k: dict, parent) -> QMenu:
        m = QMenu(parent)
        z = self.z
        follow = m.addAction("Follow Hair color")
        follow.setToolTip("Hair color times a brightness: a new Hair color recolours this key")
        follow.triggered.connect(lambda _c=False: self.edit_key(i, mul=k.get("mul", shade_ramp.brightness(
            k.get("rgb", self.hair), self.hair))))
        m.addSeparator()
        for name, rgb in HAIR_PRESETS:
            a = m.addAction(_swatch(rgb, z.px(14)), name)
            a.triggered.connect(lambda _c=False, c=rgb: self.edit_key(i, rgb=list(c)))
        m.addSeparator()
        custom = m.addAction("Custom…")
        custom.triggered.connect(lambda _c=False: self._custom(i, shade_ramp.key_color(k, self.hair)))
        return m

    def _custom(self, i: int, now) -> None:
        """Qt's colour dialog, modeless (a modal one would block Houdini); its pick is one undo step."""
        self._dialog_key = i
        if self._dialog is None:
            self._dialog = QColorDialog(self.window())
            self._dialog.colorSelected.connect(
                lambda c: self.edit_key(self._dialog_key, rgb=[c.redF(), c.greenF(), c.blueF()]))
        self._dialog.setCurrentColor(_clip(now))
        self._dialog.show()
        self._dialog.raise_()

    # ---- edits (each one write) ----
    def _send(self, ramp, picked: int | None = None) -> None:
        if ramp is None:
            return
        if picked is not None:
            self.picked = self.ui._ramp_picked = picked
        self.ui._fire("set_shade_ramp", ramp)

    def pick(self, i: int) -> None:
        self.picked = self.ui._ramp_picked = i
        for n in range(self._keys.count()):
            w = self._keys.itemAt(n).widget()
            if w is not None and w.property("picked") != (n == i):
                w.setProperty("picked", n == i)
                w.style().unpolish(w)
                w.style().polish(w)
        self.bar.update()

    def show_pos(self, pos: float) -> None:
        w = self._keys.itemAt(self.picked).widget() if 0 <= self.picked < self._keys.count() else None
        field = w.findChild(QLineEdit) if w is not None else None
        if field is not None:
            field.setText(_num_text(pos))

    def _moved_index(self, ramp: dict, pos: float, key: dict) -> int:
        for n, k in enumerate(ramp["keys"]):
            if abs(k["pos"] - pos) < 1e-9 and ("rgb" in k) == ("rgb" in key):
                return n
        return self.picked

    def move_key(self, i: int, pos: float) -> None:
        base = self.base()
        key = base["keys"][i]
        new = shade_ramp.with_key(base, i, pos=pos)
        if new is not None:
            self._send(new, self._moved_index(new, min(max(pos, 0.0), 1.0), key))

    def edit_key(self, i: int, **change) -> None:
        base = self.base()
        if 0 <= i < len(base["keys"]):
            self._send(shade_ramp.with_key(base, i, **change), i)

    def add_key(self, pos: float) -> None:
        got = shade_ramp.add_key(self.base(), pos, self.hair)
        if got is None:
            self.ui.set_message(f"A ramp holds {shade_ramp.KEYS_MAX} keys at most", warn=True)
            return
        self._send(*got)

    def remove_key(self, i: int) -> None:
        base = self.base()
        new = shade_ramp.remove_key(base, i)
        if new is None:
            self.ui.set_message(f"A ramp keeps {shade_ramp.KEYS_MIN} keys at least", warn=True)
            return
        self._send(new, max(i - 1, 0))

    def set_blend(self, blend: str) -> None:
        base = dict(self.base(), blend=blend)
        self._send(shade_ramp.clean(base))

    def pick_preset(self, name: str) -> None:
        self._send(shade_ramp.preset(name, *self.classic), 0)

    def _typed(self, i: int, field: str, text: str) -> None:
        base = self.base()
        if not 0 <= i < len(base["keys"]):
            self.update_from(self.spec)
            return
        shown = _num_text(base["keys"][i].get(field, 0.0))
        if text.strip() == shown:
            return
        label = f"Key {i + 1} {'place' if field == 'pos' else 'brightness'}"
        v = numfield.parse(text)
        if v is None:
            self.update_from(self.spec)
            self.ui.set_message(numfield.refusal(text, label, shown), error=True)
            return
        v, note = limits.clamped(limits.RAMP_KEY[field], label, v)
        if abs(base["keys"][i].get(field, -1e9) - v) < 1e-9:
            if note:
                self.update_from(self.spec)
                self.ui.set_message(note, warn=True)
            return

        def commit() -> None:
            if field == "pos":
                self.move_key(i, v)
            else:
                self.edit_key(i, mul=v)
        _ui().commit_noted(self.ui, note, commit)


def _num_text(v: float) -> str:
    return numfield.text(v, 3)
