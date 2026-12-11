"""Quick shade in the view bar (t166, layout C, the user's pick 2026-12-09).

XGen / Ornatrix style viewport hair, not Karma's look: every lock drawn as strands at its real width, one hair colour
with darker roots and lighter tips, a random per strand, a classic Principled hair material (a live highlight that
follows the camera), and the lock (or group) colour mixed over it by the overlay.

  view bar   ... Isolate  X-ray  [Shade | v]  [Lock color 35%]
               Shade        the toggle (view state: not saved, no undo step, off when the scene opens)
               v            the look popover: Hair color, Root darkness / length, Tip lightness, Random, then the
                            material (Roughness, its random and min, Metallic, Reflect) and Reset look. The look is
                            the groom's: saved with the node, one undo step a change (a slider writes on release)
               chip         shown while Shade is on: how much of the lock colour shows (0-100 %), saved for this
                            user like the X-ray strength, no undo step

Publish stays the only accent button; Shade on is a checked toggle (tinted fill, accent icon) like Isolate.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QColorDialog, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QSlider,
                               QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from tools.fx.auto_material.ui import ACCENT, BG_RAISED, LINE, LUCIDE, TEXT_LABEL
from tools.fx.grooming import config

LUCIDE.setdefault("blend", '<circle cx="9" cy="9" r="7"/><circle cx="15" cy="15" r="7"/>')

SHADE_TIP = ("Shade: every lock drawn as strands at its real width, in one hair color with darker roots and lighter"
             " tips, under a hair material with a live highlight (view only, not saved). The arrow sets the look")
LOOK_TIP = "Hair look: color, roots and tips, the material (saved with the node, one undo step a change)"
OVERLAY_TIP = "How much of each lock's color (or its group's: Color by) shows over the hair color (view only)"
OVERLAY_STEPS = (0.0, 0.2, 0.35, 0.5, 0.75, 1.0)
# Hair colours to start from (sRGB-ish display values), the last one custom
HAIR_PRESETS = (("Black", (0.03, 0.025, 0.02)), ("Dark brown", (0.12, 0.07, 0.04)),
                ("Brown", (0.42, 0.28, 0.16)), ("Auburn", (0.45, 0.16, 0.07)), ("Blonde", (0.78, 0.6, 0.36)),
                ("Grey", (0.55, 0.55, 0.53)), ("White", (0.9, 0.9, 0.88)))
LOOK_GROUPS = (("Hair", ("shade_color", "shade_root_dark", "shade_root_len", "shade_tip_light", "shade_random")),
               ("Material", ("shade_rough", "shade_rough_rand", "shade_rough_min", "shade_metallic", "shade_reflect")))
STEPS = 1000


def _ui():
    from tools.fx.grooming import ui as U
    return U


def overlay_text(amount: float) -> str:
    return f"Lock color {int(round(amount * 100))}%"


def value_text(name: str, value: float) -> str:
    return f"{value:.2f}"


def build_shade(ui) -> QWidget:
    """The Shade toggle, its look popover and the overlay chip, in one row of the view bar's toggles."""
    holder = QWidget()
    lay = QHBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    btn = ui._icon_button("blend", SHADE_TIP, checkable=True)
    btn.clicked.connect(lambda on: ui._fire("set_shade", bool(on)))
    lay.addWidget(btn)
    arrow = ui._icon_button("chevron-down", LOOK_TIP)
    arrow.setFixedWidth(ui.z.px(18))
    ui._icon(arrow, "chevron-down", TEXT_LABEL, 12)
    menu = ui._menu()
    pane = LookPane(ui)
    act = QWidgetAction(menu)
    act.setDefaultWidget(pane)
    menu.addAction(act)
    menu.aboutToShow.connect(pane.fill)
    arrow.clicked.connect(lambda: menu.popup(arrow.mapToGlobal(arrow.rect().bottomLeft())))
    lay.addWidget(arrow)
    lay.addSpacing(ui.z.px(4))
    chip = QToolButton()
    chip.setProperty("toggle", True)
    chip.setProperty("cell", True)
    chip.setCursor(Qt.CursorShape.PointingHandCursor)
    chip.setToolTip(OVERLAY_TIP)
    chip.setAccessibleName("Lock color overlay")
    chip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    omenu = ui._menu()
    omenu.aboutToShow.connect(lambda: _fill_overlay(ui, omenu))
    chip.setMenu(omenu)
    lay.addWidget(chip)
    if not hasattr(ui, "_shade_overlay"):
        try:
            ui._shade_overlay = float(_ui().load_prefs().get("shade_overlay", config.SHADE_OVERLAY_DEFAULT))
        except (TypeError, ValueError):
            ui._shade_overlay = config.SHADE_OVERLAY_DEFAULT
    ui._shade = {"button": btn, "arrow": arrow, "chip": chip, "menu": menu, "pane": pane, "overlay_menu": omenu}
    set_shade_state(ui, False, ui._shade_overlay)
    return holder


def _fill_overlay(ui, m: QMenu) -> None:
    m.clear()
    now = ui._shade_overlay
    for v in OVERLAY_STEPS:
        act = m.addAction("Hair color only" if v == 0 else ("Lock color only" if v == 1 else f"{int(v * 100)}%"))
        act.setCheckable(True)
        act.setChecked(abs(v - now) < 1e-3)
        act.triggered.connect(lambda _c=False, a=v: ui.set_shade_overlay(a))


def set_shade_state(ui, on: bool, overlay: float) -> None:
    """The toggle as the node has it, the chip shown only while Shade is on."""
    s = ui._shade
    s["button"].setChecked(bool(on))
    ui._recolor_icon(s["button"], ACCENT if on else TEXT_LABEL)
    s["chip"].setText(overlay_text(overlay))
    s["chip"].setVisible(bool(on))


def _swatch(color, size: int) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(QColor.fromRgbF(*[min(max(c, 0.0), 1.0) for c in color]))
    return QIcon(pm)


class LookPane(QWidget):
    """The popover's rows: label left, control right (a parm row), a value at the end. A slider writes on release
    or on a keyboard step (one undo step each); the colour from a preset or Qt's colour dialog, shown modeless."""

    def __init__(self, ui) -> None:
        super().__init__()
        self.ui = ui
        self.setObjectName("ShadeLook")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#ShadeLook {{ background: {BG_RAISED}; }}")   # the menu's own surface
        z = ui.z
        outer = QVBoxLayout(self)
        outer.setContentsMargins(z.px(12), z.px(10), z.px(12), z.px(10))
        outer.setSpacing(z.px(6))
        self.rows: dict[str, tuple[QSlider, QLabel]] = {}
        self.color_btn = None
        self._dialog = None
        self._filling = False
        grid = QGridLayout()      # one grid: the two groups' sliders line up
        grid.setHorizontalSpacing(z.px(8))
        grid.setVerticalSpacing(z.px(4))
        r = 0
        for title, names in LOOK_GROUPS:
            head = QLabel(title.upper())
            head.setStyleSheet(z.text("caps"))
            if r:
                grid.setRowMinimumHeight(r, z.px(6))
                r += 1
            grid.addWidget(head, r, 0, 1, 3)
            r += 1
            for name in names:
                label, default, lo, hi = config.SHADE_LOOK[name]
                lab = QLabel(label)
                lab.setStyleSheet(z.text("meta"))
                grid.addWidget(lab, r, 0)
                if isinstance(default, tuple):
                    self.color_btn = self._color_button()
                    grid.addWidget(self.color_btn, r, 1, 1, 2, Qt.AlignmentFlag.AlignLeft)
                    r += 1
                    continue
                sl = QSlider(Qt.Orientation.Horizontal)
                sl.setRange(0, STEPS)
                sl.setMinimumWidth(z.px(140))
                sl.setAccessibleName(label)
                val = QLabel("")
                val.setStyleSheet(z.text("small", TEXT_LABEL))
                val.setMinimumWidth(z.px(34))
                val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                sl.valueChanged.connect(lambda _v, n=name: self._moved(n))
                sl.sliderReleased.connect(lambda n=name: self._write(n))
                grid.addWidget(sl, r, 1)
                grid.addWidget(val, r, 2)
                self.rows[name] = (sl, val)
                r += 1
        outer.addLayout(grid)
        line = QWidget()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {LINE};")
        outer.addWidget(line)
        reset = QPushButton("Reset look")
        reset.setToolTip("Every look setting back to the tool's default (one undo step)")
        reset.clicked.connect(lambda: ui._fire("reset_shade_look"))
        outer.addWidget(reset, 0, Qt.AlignmentFlag.AlignLeft)

    def _color_button(self) -> QToolButton:
        b = QToolButton()
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        b.setAccessibleName("Hair color")
        b.setToolTip("Hair color: a preset, or Custom… for any color")
        m = self.ui._menu()
        for name, rgb in HAIR_PRESETS:
            a = m.addAction(_swatch(rgb, self.ui.z.px(14)), name)
            a.triggered.connect(lambda _c=False, c=rgb: self.ui._fire("set_shade_look", shade_color=c))
        m.addSeparator()
        m.addAction("Custom…").triggered.connect(self._custom)
        b.setMenu(m)
        return b

    def _custom(self) -> None:
        """Qt's colour dialog, modeless (a modal one would block Houdini); its pick is one undo step."""
        if self._dialog is None:
            self._dialog = QColorDialog(self.window())
            self._dialog.setOption(QColorDialog.ColorDialogOption.NoButtons, False)
            self._dialog.colorSelected.connect(
                lambda c: self.ui._fire("set_shade_look", shade_color=(c.redF(), c.greenF(), c.blueF())))
        look = self.ui._ask("shade_look") or {}
        c = look.get("shade_color", config.SHADE_LOOK["shade_color"][1])
        self._dialog.setCurrentColor(QColor.fromRgbF(*c))
        self._dialog.show()
        self._dialog.raise_()

    def _value(self, name: str) -> float:
        _label, _d, lo, hi = config.SHADE_LOOK[name]
        return lo + (hi - lo) * self.rows[name][0].value() / STEPS

    def _moved(self, name: str) -> None:
        sl, val = self.rows[name]
        val.setText(value_text(name, self._value(name)))
        if not self._filling and not sl.isSliderDown():   # a keyboard step or a click on the groove
            self._write(name)

    def _write(self, name: str) -> None:
        if not self._filling:
            self.ui._fire("set_shade_look", **{name: self._value(name)})

    def fill(self) -> None:
        """The look as the node has it (on every opening: an undo may have changed it)."""
        look = self.ui._ask("shade_look") or {}
        self._filling = True
        try:
            for name, (sl, val) in self.rows.items():
                _label, default, lo, hi = config.SHADE_LOOK[name]
                v = float(look.get(name, default))
                sl.setValue(int(round((v - lo) / (hi - lo) * STEPS)) if hi > lo else 0)
                val.setText(value_text(name, v))
            if self.color_btn is not None:
                c = look.get("shade_color", config.SHADE_LOOK["shade_color"][1])
                self.color_btn.setIcon(_swatch(c, self.ui.z.px(14)))
                named = [n for n, rgb in HAIR_PRESETS if all(abs(a - b) < 2e-3 for a, b in zip(rgb, c))]
                self.color_btn.setText(named[0] if named else "Custom")
        finally:
            self._filling = False


def viewport_color_row(ui, props: dict, lay) -> None:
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
    items = [("Hair color", ("none", None), "No colour of its own: the groom's hair colour", None)]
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
    b.setAccessibleName("Viewport color")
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
    lay.addWidget(E._row(ui, "Viewport color", holder, row["tip"]))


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
