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
                 HAIR        Hair color, Root darkness / length, Tip lightness, Random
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

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QCheckBox, QColorDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from tools.fx.auto_material.ui import ACCENT, LUCIDE, TEXT_LABEL
from tools.fx.grooming import config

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
LOOK_GROUPS = (("Hair", ("shade_color", "shade_root_dark", "shade_root_len", "shade_tip_light", "shade_random")),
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
        self.rows: dict = {}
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
                "tip": OVERLAY_TIP}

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
