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

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QFontMetrics, QIcon, QKeySequence, QPainter, QPainterPath, QPalette, QPen, QPolygonF,
                           QShortcut)
from PySide6.QtWidgets import (QApplication, QBoxLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QScrollArea,
                               QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from tools.fx import look
from tools.fx.auto_material.ui import (ACCENT, BG_APP, BG_RAISED, LINE, LUCIDE, STATUS_COLORS, TEXT_LABEL, TEXT_META,
                                       TEXT_PRIMARY, _lucide_pixmap)
from tools.fx.grooming import config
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
HINT = "Drag the grip to reorder; Alt+click an eye solos; Section shape stays at the bottom"


def _ui():
    from tools.fx.grooming import ui
    return ui


def _pix(name: str, size: int, color: str) -> QLabel:
    lab = QLabel()
    lab.setPixmap(_lucide_pixmap(name, size, color, 2.0))
    lab.setFixedSize(size, size)
    return lab


class _Name(QLabel):
    """A row's name: one line, cut at the end with "…" when the row is narrow (the whole name in its tooltip)."""

    def __init__(self, text: str, role: str = "body", color: str | None = None) -> None:
        super().__init__(text)
        self._full = text
        self.setProperty("role", role)
        if color:
            self.setStyleSheet(f"color: {color};")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        fm = self.fontMetrics()
        text = fm.elidedText(self._full, Qt.TextElideMode.ElideRight, self.width())
        p.setPen(self.palette().color(self.foregroundRole()))
        p.setFont(self.font())
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        p.end()
        if text != self._full and not self.toolTip():
            self.setToolTip(self._full)


class _Pane(QWidget):
    """The Effects page: shows its rows again when its width crosses COMPACT_PX (chips and blends come and go)."""

    def __init__(self, ui) -> None:
        super().__init__()
        self._ui = ui

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        ui = self._ui
        if getattr(ui, "_fx_data", None) and ui._fx_data[1] and _compact(ui) != getattr(ui, "_fx_compact", None):
            QTimer.singleShot(0, lambda: show_effects(ui, *ui._fx_data) if ui.is_alive() else None)


COMPACT_PX = 380     # the Effects page narrower than this (x scale): rows drop the scope chip and the mask's blend


def _compact(ui) -> bool:
    pane = getattr(ui, "_fx_pane", None)
    width = pane.width() if pane is not None and pane.width() > 1 else ui.width()
    return width < ui.z.px(COMPACT_PX)


def sheet(z) -> str:
    """The stack's rules, appended to the window's sheet (`GroomingUI._apply_size`)."""
    U = _ui()
    p = z.px
    b = K._border_px(z.scale)
    return f"""
    QWidget#GroomingWindow QWidget#FxTabs {{ background-color: {U.PANE}; }}
    QWidget#GroomingWindow QFrame#FxRow {{ background-color: {U.PANE}; border: none; border-bottom: 1px solid {U.ROW_LINE}; }}
    QWidget#GroomingWindow QFrame#FxRow:hover {{ background-color: {K.FLAT_HOVER}; }}
    QWidget#GroomingWindow QFrame#FxRow[selected="true"] {{ background-color: {U.SELECTED}; }}
    QWidget#GroomingWindow QFrame#FxRow[selected="true"]:hover {{ background-color: {K.SELECTED_HOVER}; }}
    QWidget#GroomingWindow QFrame#FxDivider {{ background-color: {U.PANE}; border: none; border-bottom: 1px solid {U.ROW_LINE}; }}
    QWidget#GroomingWindow QFrame#FxDivider[selected="true"] {{ background-color: {U.SELECTED}; }}
    QWidget#GroomingWindow QFrame#FxDividerLine {{ background: {U.SEPARATOR}; border: none; }}
    QWidget#GroomingWindow QWidget#FxList {{ background-color: {U.PANE}; }}
    QWidget#GroomingWindow QScrollArea#FxScroll {{ background-color: {U.PANE}; border: none; }}
    QWidget#GroomingWindow QWidget#FxViewport {{ background-color: {U.PANE}; }}
    QWidget#GroomingWindow QWidget#FxStatus {{ background: transparent; }}
    QWidget#GroomingWindow QLabel#FxChip {{ color: {TEXT_LABEL}; border: {b}px solid {CHIP_BORDER};
        border-radius: {p(5)}px; padding: 0px {p(6)}px; font-size: {p(13)}px; font-weight: 600; }}
    QWidget#GroomingWindow QToolButton#FxSolo {{ background: transparent; border: none; padding: 0px;
        border-radius: {p(5)}px; }}
    QWidget#GroomingWindow QToolButton#FxSolo:hover {{ background: {K.FLAT_PRESSED}; }}
    QWidget#GroomingWindow QToolButton#FxSolo:checked {{ background: {K.CHECKED}; color: {ACCENT}; }}
    QWidget#GroomingWindow QLabel#FxScrub {{ color: {TEXT_PRIMARY}; font-size: {p(14)}px; }}
    QWidget#GroomingWindow QLabel#FxScrub[off="true"] {{ color: {U.DIM}; }}
    QWidget#GroomingWindow QLabel#FxScrub:hover {{ background: {K.FLAT_PRESSED}; border-radius: {p(4)}px; }}
    QWidget#GroomingWindow QFrame#FxDrop {{ background: {ACCENT}; border: none; }}
    QWidget#GroomingWindow QToolButton#FxTab {{ background: transparent; border: none; border-bottom: {b}px solid transparent;
        border-radius: 0px; padding: {p(5)}px {p(10)}px; color: {TEXT_LABEL}; font-size: {p(15)}px; }}
    QWidget#GroomingWindow QToolButton#FxTab:hover {{ color: {TEXT_PRIMARY}; background: {K.FLAT_HOVER}; }}
    QWidget#GroomingWindow QToolButton#FxTab:checked {{ color: {TEXT_PRIMARY}; border-bottom: {b}px solid {ACCENT};
        font-weight: 600; }}
"""


# ---------------------------------------------------------------------------
# Tabs: Locks | Effects over the left column
# ---------------------------------------------------------------------------
def build_left(ui, tree_pane: QWidget) -> QWidget:
    """The left column: the Locks / Effects tabs and their pages (view state: which tab is shown)."""
    z = ui.z
    holder = QWidget()
    lay = QVBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    tabs = QWidget()
    tabs.setObjectName("FxTabs")
    tabs.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    # W4 item 1 (075's recheck): the band behind the tab buttons kept Houdini's grey at its edges, as the list did
    # before it got a sheet of its own
    tabs.setStyleSheet(f"QWidget#FxTabs {{ background-color: {_ui().PANE}; }}")
    th = QHBoxLayout(tabs)
    th.setContentsMargins(z.px(8), z.px(6), z.px(8), 0)
    th.setSpacing(z.px(2))
    ui._fx_tab_buttons = []
    for i, (icon, tip) in enumerate((("fx-tab-locks", "Locks: the lock tree, density layers (L)"),
                                     ("fx-tab-effects", "Effects: the stack of hair effects (the top acts last)"))):
        b = QToolButton()
        b.setObjectName("FxTab")
        b.setCheckable(True)
        b.setChecked(i == 0)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setToolTip(tip)
        b.setAccessibleName(tip.split(":")[0])
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setMinimumHeight(max(24, z.px(30)))
        ui._icon(b, icon, TEXT_LABEL, 15)
        b.clicked.connect(lambda _c=False, n=i: set_tab(ui, n))
        th.addWidget(b)
        ui._fx_tab_buttons.append(b)
    th.addStretch(1)
    lay.addWidget(tabs)
    lay.addWidget(ui_line())
    stack = QStackedWidget()
    stack.addWidget(tree_pane)
    stack.addWidget(_build_pane(ui))
    lay.addWidget(stack, stretch=1)
    ui._fx_stack = stack
    ui._fx_counts = {"locks": "", "effects": ""}
    set_counts(ui)
    return holder


def ui_line() -> QFrame:
    return _ui()._line()


def set_counts(ui, locks: int | None = None, effects: int | None = None) -> None:
    if locks is not None:
        ui._fx_counts["locks"] = f"{locks}"
    if effects is not None:
        ui._fx_counts["effects"] = f"{effects}"
    for b, word, key in zip(ui._fx_tab_buttons, ("Locks", "Effects"), ("locks", "effects")):
        n = ui._fx_counts.get(key, "")
        b.setText(f" {word}  {n}" if n else f" {word}")


def tab(ui) -> int:
    return ui._fx_stack.currentIndex() if hasattr(ui, "_fx_stack") else 0


def set_tab(ui, index: int) -> None:
    """Show the Locks (0) or Effects (1) page. Going back to Locks while an effect is selected shows the lock rows
    selected there again (the selection carried across the tabs)."""
    index = 1 if index else 0
    for i, b in enumerate(ui._fx_tab_buttons):
        b.setChecked(i == index)
    if ui._fx_stack.currentIndex() == index:
        return
    ui._fx_stack.setCurrentIndex(index)
    sel = (ui._props or {}).get("kind")
    if index == 0 and sel in (SEL_EFFECT, SEL_EFFECT_MASK):
        ui._on_tree_selection()
    if index == 1:
        QTimer.singleShot(0, lambda: ui._fx_pane.setFocus() if ui.is_alive() else None)


def show_effects_tab(ui) -> None:
    set_tab(ui, 1)


# ---------------------------------------------------------------------------
# The Effects page: head (tools), the rows, a hint
# ---------------------------------------------------------------------------
def _tool(ui, icon: str, tip: str, event: str | None = None, *args) -> QToolButton:
    b = ui._icon_button(icon, tip)
    if event:
        b.clicked.connect(lambda: ui._fire(event, *args))
    return b


def _build_pane(ui) -> QWidget:
    U = _ui()
    z = ui.z
    pane = _Pane(ui)
    pane.setObjectName("TreePane")
    pane.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    pane.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
    outer = QVBoxLayout(pane)
    outer.setContentsMargins(8, 10, 0, 0)   # W1 (defect 4): the Locks pane's margins (ui.py TreePane)
    outer.setSpacing(4)
    head = QWidget()
    hl = QHBoxLayout(head)
    hl.setContentsMargins(0, 0, 8, 0)
    hl.setSpacing(2)
    hl.addWidget(U._label("EFFECTS", "caps"))
    hl.addSpacing(6)
    sub = U._FitLabel("small")
    sub.set_forms("top acts last", "")
    sub.setToolTip("Painter's order: the row on top acts last; a new effect goes on top")
    hl.addWidget(sub, stretch=1)
    add = _tool(ui, "fx-plus", "Add effect: Clump levels, Curl, Kink, Frizz, Length, Bend (goes on top)")
    add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    add.setMenu(_add_menu(ui, add))
    mask = _tool(ui, "fx-mask", "Add mask to the selected effect: paint (painted on the scalp) or fill")
    mask.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    mm = QMenu(mask)
    mm.addAction(K._crisp_icon("fx-brush", z.px(15), TEXT_LABEL), "Paint mask").triggered.connect(
        lambda: ui._fire("effects_mask_add", "paint"))
    mm.addAction(K._crisp_icon("fx-fill", z.px(15), TEXT_LABEL), "Fill mask").triggered.connect(
        lambda: ui._fire("effects_mask_add", "fill"))
    mask.setMenu(mm)
    dup = _tool(ui, "fx-copy", "Duplicate the selected effect (its masks are not copied)", "effects_duplicate")
    up = _tool(ui, "fx-up", "Move up: acts later", "effects_step", True)
    down = _tool(ui, "fx-down", "Move down: acts earlier", "effects_step", False)
    delete = _tool(ui, "fx-trash", "Delete the selected effect or mask (Del)", "effects_remove")
    for b in (add, mask, dup, up, down, delete):
        hl.addWidget(b)
    ui._fx_tools = {"add": add, "mask": mask, "copy": dup, "up": up, "down": down, "delete": delete}
    outer.addWidget(head)
    # what the dimming is about, and solo (view state): ONE line of fixed height, there all the time (W1, note 3:
    # the reach line and the solo bar came and went and moved the list under the mouse); empty when nothing applies
    status = QWidget()
    status.setObjectName("FxStatus")
    status.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    status.setFixedHeight(max(24, z.px(30)))   # Solo off's 24 px target at every scale
    sl = QHBoxLayout(status)
    sl.setContentsMargins(z.px(2), 0, z.px(8), 0)
    sl.setSpacing(z.px(6))
    ui._fx_reach = U._FitLabel("small")
    ui._fx_reach.set_forms("", "")
    sl.addWidget(ui._fx_reach, stretch=1)
    off = QToolButton()
    off.setProperty("flat", True)
    off.setText("Solo off")
    off.setToolTip("Every effect that is on runs again")
    off.setFixedHeight(max(24, z.px(28)))
    off.clicked.connect(lambda: ui._fire("effects_solo_off"))
    policy = off.sizePolicy()
    policy.setRetainSizeWhenHidden(True)
    off.setSizePolicy(policy)
    sl.addWidget(off)
    ui._fx_solo_bar = off
    outer.addWidget(status)
    scroll = QScrollArea()
    scroll.setObjectName("FxScroll")
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    # W1, defect 5: Houdini's grey showed behind and under the rows. The scroll area's viewport is a widget of its own
    # that no rule named: it gets an objectName, a styled background and the palette's colour too
    vp = scroll.viewport()
    vp.setObjectName("FxViewport")
    vp.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    vp.setAutoFillBackground(True)
    pal = vp.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor(U.PANE))
    pal.setColor(QPalette.ColorRole.Base, QColor(U.PANE))
    vp.setPalette(pal)
    # W4 item 1 (075): in Houdini the list was still its grey (#2d2d2d) under the window's rules: as the Locks tree
    # (ui.py `_apply_size`), the scroll area carries its surface in its own sheet, as background-color
    scroll.setStyleSheet(f"QScrollArea#FxScroll, QWidget#FxViewport, QWidget#FxList {{ background-color: {U.PANE};"
                         " border: none; }")
    scroll.setToolTip(HINT)   # W1 (note 21): the hint under the list is this tooltip now
    lst = QWidget()
    lst.setObjectName("FxList")
    lst.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    ll = QVBoxLayout(lst)
    ll.setContentsMargins(0, 0, 0, 0)
    ll.setSpacing(0)
    ll.addStretch(1)
    scroll.setWidget(lst)
    outer.addWidget(scroll, stretch=1)
    drop = QFrame(lst)
    drop.setObjectName("FxDrop")
    drop.setFixedHeight(2)
    drop.hide()
    ui._fx_scroll, ui._fx_list, ui._fx_list_lay, ui._fx_drop_line = scroll, lst, ll, drop
    outer.addSpacing(z.px(8))
    ui._fx_rows: dict[tuple, QFrame] = {}
    ui._fx_order: list[int] = []
    ui._fx_data: tuple[list, dict] = ([], {})
    for seq, act in ((QKeySequence(Qt.Key.Key_Delete), lambda: ui._fire("effects_remove")),
                     (QKeySequence(Qt.Key.Key_F2), lambda: _rename_selected(ui))):
        sc = QShortcut(seq, pane)
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(act)
    ui._fx_pane = pane
    return pane


def _add_menu(ui, parent) -> QMenu:
    z = ui.z
    m = QMenu(parent)
    from tools.fx.grooming.effects_panel import ADD_LABELS, KIND_TIPS
    for k, word in ADD_LABELS.items():
        a = m.addAction(K._crisp_icon(KIND_ICON[k], z.px(16), TEXT_LABEL), word)
        a.setToolTip(KIND_TIPS[k])
        a.triggered.connect(lambda _c=False, kind=k: ui._fire("effects_add", kind))
    m.addSeparator()
    a = m.addAction(K._crisp_icon("fx-section", z.px(16), TEXT_LABEL), "Section shape: always at the bottom")
    a.setEnabled(False)
    m.addSeparator()
    m.addAction(K._crisp_icon("fx-brush", z.px(16), TEXT_LABEL), "Paint mask on the selected effect").triggered.connect(
        lambda: ui._fire("effects_mask_add", "paint"))
    m.addAction(K._crisp_icon("fx-fill", z.px(16), TEXT_LABEL), "Fill mask on the selected effect").triggered.connect(
        lambda: ui._fire("effects_mask_add", "fill"))
    m.setToolTipsVisible(True)
    return m


class _Scrub(QLabel):
    """An opacity in a row: drag sideways to change it (one write on release), double-click to type."""

    def __init__(self, ui, value: int, commit, off: bool = False) -> None:
        super().__init__(f"{value}")
        self._ui, self._value, self._commit = ui, int(value), commit
        self.setObjectName("FxScrub")
        self.setProperty("off", off)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.setFixedSize(max(24, ui.z.px(38)), max(24, ui.z.px(26)))
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setToolTip("Opacity, %: drag sideways to change it, double-click to type")
        self.setAccessibleName("Opacity")
        self._press: float | None = None
        self._start = self._value

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._press, self._start = e.position().x(), self._value
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._press is not None:
            v = int(round(self._start + (e.position().x() - self._press) / 2.0))
            self._value = max(0, min(100, v))
            self.setText(f"{self._value}")
            e.accept()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._press is not None:
            self._press = None
            if self._value != self._start:
                value = self._value
                QTimer.singleShot(0, lambda: self._commit(value))
            e.accept()

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        field = QLineEdit(f"{self._value}", self.parentWidget())
        field.setAlignment(Qt.AlignmentFlag.AlignRight)
        field.setGeometry(self.geometry().adjusted(-self._ui.z.px(14), 0, 0, 0))
        field.selectAll()
        field.show()
        field.setFocus()

        def done() -> None:
            text = field.text().strip().rstrip("%")
            field.deleteLater()
            try:
                v = max(0, min(100, int(round(float(text.replace(",", "."))))))
            except ValueError:
                return
            if v != self._value:
                self._value = v
                self.setText(f"{v}")
                QTimer.singleShot(0, lambda: self._commit(v))
        field.editingFinished.connect(done)


class _Row(QFrame):
    """One row of the stack (an effect, a mask, the Lock tilt divider): a click selects it, the grip drags it."""

    def __init__(self, ui, row: dict, kind: str) -> None:
        super().__init__()
        self._ui, self.row, self.kind = ui, row, kind
        self.setObjectName("FxDivider" if kind == "divider" else "FxRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(ui.z.px(DIVIDER_H if kind == "divider" else ROW_H))
        self.setProperty("selected", False)
        self.grip: QWidget | None = None
        self._drag_from: QPointF | None = None
        self._dragging = False

    def set_selected(self, on: bool) -> None:
        if bool(self.property("selected")) != on:
            self.setProperty("selected", on)
            self.style().unpolish(self)
            self.style().polish(self)

    def _select(self) -> None:
        ui = self._ui
        if self.kind == "divider":
            ui._fire("select", SEL_EFFECT, (self.row["id"],))
        else:
            ui._fire("select", self.kind, (self.row["id"],))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        # the stack's keys (F2, Del) are the pane's shortcuts: a row does not take focus itself, so a click on it left
        # the focus where it was and F2 / Del went there (t110 GUI p12)
        pane = getattr(self._ui, "_fx_pane", None)
        if pane is not None and not pane.isAncestorOf(QApplication.focusWidget() or pane):
            pane.setFocus(Qt.FocusReason.MouseFocusReason)
        if e.button() == Qt.MouseButton.LeftButton:
            on_grip = self.grip is not None and self.grip.geometry().contains(e.position().toPoint())
            self._drag_from = e.position() if (on_grip and self.kind == SEL_EFFECT) else None
            self._select()
            e.accept()
            return
        if e.button() == Qt.MouseButton.RightButton:
            self._select()
            QTimer.singleShot(0, lambda g=e.globalPosition().toPoint(): _row_menu(self._ui, self.row, self.kind, g))
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._drag_from is None:
            return
        if not self._dragging and (e.position() - self._drag_from).manhattanLength() < QApplication.startDragDistance():
            return
        self._dragging = True
        _drag_to(self._ui, self, self.mapTo(self._ui._fx_list, e.position().toPoint()).y())

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._dragging:
            y = self.mapTo(self._ui._fx_list, e.position().toPoint()).y()
            _drop(self._ui, self, y)
        self._drag_from, self._dragging = None, False
        self._ui._fx_drop_line.hide()

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        if self.kind in (SEL_EFFECT, SEL_EFFECT_MASK) and not self.row.get("base"):
            _rename(self._ui, self)


def _eye(ui, on: bool, selected: bool, decided_elsewhere: bool, tip: str) -> QToolButton:
    U = _ui()
    color = (U.FAINT_ON_SELECTED if selected else U.FAINT) if decided_elsewhere else TEXT_LABEL
    b = QToolButton()
    b.setProperty("flat", True)
    b.setProperty("iconflat", True)
    b.setFixedSize(max(24, ui.z.px(28)), max(24, ui.z.px(28)))
    b.setIcon(QIcon(look.eye_pixmap(on, ui.z.px(16), color)))
    b.setIconSize(QSize(ui.z.px(16), ui.z.px(16)))
    b.setToolTip(tip)
    b.setAccessibleName("On")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def _effect_row(ui, r: dict, selected: bool, compact: bool) -> _Row:
    U = _ui()
    z = ui.z
    row = _Row(ui, r, SEL_EFFECT)
    h = QHBoxLayout(row)
    h.setContentsMargins(z.px(4), 0, z.px(6), 0)
    h.setSpacing(z.px(4))
    on = r["on"]
    eye = _eye(ui, on, selected, r.get("soloed_out", False),
               ("On: click to turn it off" if on else "Off: click to turn it on")
               + ". Alt+click: solo it alone (again: solo off)")
    eye.clicked.connect(lambda _c=False, i=r["id"]: _eye_clicked(ui, i))
    h.addWidget(eye)
    s = QToolButton()
    s.setObjectName("FxSolo")
    s.setCheckable(True)
    s.setChecked(bool(r.get("solo")))
    s.setIcon(K._crisp_icon("fx-solo", z.px(15), ACCENT if r.get("solo") else TEXT_LABEL))
    s.setIconSize(QSize(z.px(15), z.px(15)))
    s.setFixedSize(max(24, z.px(28)), max(24, z.px(28)))
    s.setToolTip("Solo: while any effect is soloed the other added effects stop; the base effects (Clump, Length,"
                 " Frizz, Section shape, Lock tilt) always run. View only: not saved, never published")
    s.setAccessibleName("Solo")
    s.setCursor(Qt.CursorShape.PointingHandCursor)
    s.clicked.connect(lambda _c=False, i=r["id"]: ui._fire("effects_solo", i))
    h.addWidget(s)
    h.addSpacing(z.px(2))
    dim = (not on) or r.get("reach") is False or r.get("soloed_out")
    h.addWidget(_pix(KIND_ICON.get(r["effect"], "fx-section"), z.px(16), U.DIM if dim else TEXT_PRIMARY))
    name = _Name(r["name"], "body", U.DIM if dim else None)
    name.setMinimumWidth(z.px(30))
    name.setToolTip(f"{r['name']}: {r['tip']}" if r.get("tip") else "")
    h.addWidget(name, stretch=1)
    row.name_label = name
    if r.get("warn"):
        w = _pix("fx-alert", z.px(15), WARN)
        w.setToolTip(r["warn"])
        h.addWidget(w)
    if r.get("reach") is False:
        nh = U._label("not here", "small")
        nh.setToolTip("Does not reach the lock rows selected on the Locks tab (its scope, or it is off)")
        h.addWidget(nh)
    if r.get("chip") and not compact:
        chip = QLabel(r["chip"])
        chip.setObjectName("FxChip")
        chip.setFixedHeight(z.px(22))
        chip.setToolTip(r.get("chip_tip", ""))
        h.addWidget(chip)
    if r.get("pinned"):
        lock = _pix("fx-lock", z.px(14), TEXT_LABEL)
        lock.setToolTip("Pinned at the bottom: the strands lie in their section before anything shapes them")
        h.addWidget(lock)
    scrub = _Scrub(ui, r["opacity"], lambda v, i=r["id"]: ui._fire("effects_set", i, opacity=v / 100.0), off=dim)
    h.addWidget(scrub)
    if not r.get("pinned"):
        g = _pix("fx-grip", z.px(14), TEXT_META)
        g.setFixedSize(max(24, z.px(24)), max(24, z.px(24)))
        g.setAlignment(Qt.AlignmentFlag.AlignCenter)
        g.setPixmap(_lucide_pixmap("fx-grip", z.px(14), TEXT_META, 2.0))
        g.setToolTip("Drag to reorder")
        g.setCursor(Qt.CursorShape.SizeVerCursor)
        h.addWidget(g)
        row.grip = g
    else:
        h.addSpacing(max(24, z.px(24)))
    return row


def _mask_row(ui, m: dict, selected: bool, compact: bool) -> _Row:
    U = _ui()
    z = ui.z
    row = _Row(ui, m, SEL_EFFECT_MASK)
    h = QHBoxLayout(row)
    h.setContentsMargins(z.px(4) + z.px(30), 0, z.px(6), 0)
    h.setSpacing(z.px(4))
    eye = _eye(ui, m["on"], selected, not m.get("effect_on", True),
               "On: click to turn this mask row off" if m["on"] else "Off: click to turn it on")
    eye.clicked.connect(lambda _c=False, i=m["id"], on=m["on"]: ui._fire("effects_mask_set", i, on=not on))
    h.addWidget(eye)
    sw = QLabel()
    sw.setFixedSize(z.px(16), z.px(16))
    if m["layer"] == "paint":
        grad = ("qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #000000, stop:0.45 #000000, stop:0.55 #ffffff,"
                " stop:1 #ffffff)")
    else:
        g = int(max(0.0, min(1.0, float(m.get("value", 1.0)))) * 255)
        grad = f"#{g:02x}{g:02x}{g:02x}"
    sw.setStyleSheet(f"background: {grad}; border: 1px solid {U.SEPARATOR}; border-radius: {z.px(3)}px;")
    sw.setToolTip("Mask: white = the effect acts, black = it does not")
    h.addWidget(sw)
    h.addWidget(_pix("fx-brush" if m["layer"] == "paint" else "fx-fill", z.px(14),
                     ACCENT if m.get("painting") else TEXT_LABEL))
    name = _Name(m["name"], "body", None if m["on"] else U.DIM)
    name.setMinimumWidth(z.px(30))
    h.addWidget(name, stretch=1)
    row.name_label = name
    if m.get("painting"):
        h.addWidget(U._label("painting", "small", TEXT_PRIMARY))
    elif not compact:
        h.addWidget(U._label(m["mode_text"], "small"))
    h.addWidget(_Scrub(ui, m["opacity"], lambda v, i=m["id"]: ui._fire("effects_mask_set", i, opacity=v / 100.0),
                       off=not m["on"]))
    h.addSpacing(max(24, z.px(24)))
    return row


def _divider_row(ui, r: dict) -> _Row:
    U = _ui()
    z = ui.z
    row = _Row(ui, r, "divider")
    row.setToolTip("Lock tilt is fixed: effects can be dragged above or below it; it cannot be removed or turned off")
    h = QHBoxLayout(row)
    h.setContentsMargins(z.px(10), 0, z.px(10), 0)
    h.setSpacing(z.px(8))
    for side in (0, 1):
        ln = QFrame()
        ln.setObjectName("FxDividerLine")
        ln.setFixedHeight(1)
        h.addWidget(ln, stretch=1)
        if side == 0:
            h.addWidget(_pix("fx-lock", z.px(13), TEXT_LABEL))
            h.addWidget(U._label("LOCK TILT", "caps"))
    return row


def _eye_clicked(ui, effect_id: int) -> None:
    if QApplication.keyboardModifiers() & Qt.KeyboardModifier.AltModifier:
        ui._fire("effects_solo", effect_id, True)
    else:
        ui._fire("effects_toggle", effect_id)


def show_effects(ui, rows: list[dict], head: dict) -> None:
    """The stack as the controller gives it (top first), the head's tools enabled for the selection."""
    U = _ui()
    z = ui.z
    ui._fx_data = (rows, head)
    sel = ui._fx_selected if hasattr(ui, "_fx_selected") else (None, None)
    compact = _compact(ui)
    shown = (repr(rows), compact, z.scale)
    if shown == getattr(ui, "_fx_shown", None):
        # the same rows: no rebuild. The poll refreshes on every data change (rebuilt each time, they left thousands of
        # widgets to delete, t110), and a press on a row selects it, which changes only the head (Up / Down / Delete):
        # rebuilt then, the pressed row was deleted under the mouse and a grip drag never landed (t110 GUI p05)
        for key, w in ui._fx_rows.items():
            w.set_selected(key == sel)
        _head_state(ui, head)
        return
    ui._fx_shown = shown
    scroll = ui._fx_scroll.verticalScrollBar().value()
    lay = ui._fx_list_lay
    while lay.count() > 1:          # the stretch stays last
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.deleteLater()
    ui._fx_rows = {}
    ui._fx_order = []
    ui._fx_compact = compact
    at = 0
    for r in rows:
        if r["kind"] == "divider":
            w = _divider_row(ui, r)
            ui._fx_rows[(SEL_EFFECT, r["id"])] = w
        else:
            w = _effect_row(ui, r, sel == (SEL_EFFECT, r["id"]), compact)
            ui._fx_rows[(SEL_EFFECT, r["id"])] = w
        ui._fx_order.append(r["id"])
        lay.insertWidget(at, w)
        at += 1
        for m in r.get("masks", []):
            mw = _mask_row(ui, m, sel == (SEL_EFFECT_MASK, m["id"]), compact)
            mw.parent_effect = r["id"]
            ui._fx_rows[(SEL_EFFECT_MASK, m["id"])] = mw
            lay.insertWidget(at, mw)
            at += 1
    for key, w in ui._fx_rows.items():
        w.set_selected(key == sel)
    _head_state(ui, head)
    QTimer.singleShot(0, lambda: ui._fx_scroll.verticalScrollBar().setValue(scroll) if ui.is_alive() else None)
    _ = U


def _head_state(ui, head: dict) -> None:
    """The head's tools, the reach line, solo and the tab count: what changes with the selection, without a rebuild."""
    t = ui._fx_tools
    t["mask"].setEnabled(bool(head.get("can_mask")))
    t["copy"].setEnabled(bool(head.get("can_copy")))
    t["up"].setEnabled(bool(head.get("can_up")))
    t["down"].setEnabled(bool(head.get("can_down")))
    t["delete"].setEnabled(bool(head.get("can_delete")))
    reach = head.get("reach_name", "")
    rows = (getattr(ui, "_fx_data", None) or ([], {}))[0]
    dimmed = sum(1 for r in rows if r.get("reach") is False)
    solo = bool(head.get("solo"))
    # W1 (notes 3, 11): the line says something only when it applies: the dimming only when a row is dimmed
    if solo:
        text, short = "Solo: view only", "Solo"
        tip = "Solo: other added effects stop, base effects run. View only, not saved"
    elif reach and dimmed:
        text, short = f"Dimmed: not on {reach}", "Dimmed"
        tip = f"The dimmed effects do not reach {reach} (the lock rows picked on the Locks tab)"
    else:
        text = short = tip = ""
    ui._fx_reach.set_forms(text, short)
    ui._fx_reach.parentWidget().setToolTip(tip)   # the label's own tooltip is _FitLabel's (the full form)
    ui._fx_solo_bar.setVisible(solo)
    set_counts(ui, effects=head.get("count", len(ui._fx_order)))


def set_selection(ui, selection: tuple[str, tuple]) -> None:
    kind, ids = selection
    key = (kind, ids[0]) if kind in (SEL_EFFECT, SEL_EFFECT_MASK) and ids else (None, None)
    ui._fx_selected = key
    for k, w in getattr(ui, "_fx_rows", {}).items():
        w.set_selected(k == key)
    w = ui._fx_rows.get(key) if hasattr(ui, "_fx_rows") else None
    if w is not None:
        QTimer.singleShot(0, lambda: ui._fx_scroll.ensureWidgetVisible(w, 0, ui.z.px(8))
                          if ui.is_alive() and w.isVisible() else None)


# ---- drag to reorder ----
def _blocks(ui, dragged: _Row) -> list[tuple[int, float]]:
    """(effect id, mid y) of each effect block (its row and its mask rows) in the list, top first, the dragged one
    left out."""
    out = []
    for eid in ui._fx_order:
        if eid == dragged.row["id"]:
            continue
        w = ui._fx_rows.get((SEL_EFFECT, eid))
        if w is None:
            continue
        top = w.geometry().top()
        bottom = w.geometry().bottom()
        for (k, _i), mw in ui._fx_rows.items():
            if k == SEL_EFFECT_MASK and getattr(mw, "parent_effect", None) == eid:
                bottom = max(bottom, mw.geometry().bottom())
        out.append((eid, (top + bottom) / 2.0, top))
    return out


def _slot(ui, dragged: _Row, y: int) -> tuple[int, int]:
    """(slot in the list without the dragged row (0 = top), y of the line)."""
    blocks = _blocks(ui, dragged)
    slot = sum(1 for _e, mid, _t in blocks if mid < y)
    slot = min(slot, len(blocks) - 1)          # never under Section shape, the last row
    if slot < len(blocks):
        line_y = blocks[slot][2]
    else:
        line_y = blocks[-1][2] if blocks else 0
    return slot, line_y


def _drag_to(ui, row: _Row, y: int) -> None:
    _slot_i, line_y = _slot(ui, row, y)
    line = ui._fx_drop_line
    line.setGeometry(0, max(0, line_y - 1), ui._fx_list.width(), 2)
    line.raise_()
    line.show()


def _drop(ui, row: _Row, y: int) -> None:
    slot, _line = _slot(ui, row, y)
    rest = [e for e in ui._fx_order if e != row.row["id"]]     # top first
    index = len(rest) - slot          # its place bottom first (0 = bottom)
    if rest[:slot] + [row.row["id"]] + rest[slot:] == ui._fx_order:
        return
    QTimer.singleShot(0, lambda: ui._fire("effects_move", row.row["id"], index))


# ---- rename, menu ----
def _rename_selected(ui) -> None:
    w = ui._fx_rows.get(getattr(ui, "_fx_selected", (None, None)))
    if w is not None and not w.row.get("base"):
        _rename(ui, w)


def _rename(ui, w: _Row) -> None:
    label = getattr(w, "name_label", None)
    if label is None:
        return
    field = QLineEdit(w.row["name"], w)
    field.setGeometry(label.geometry().adjusted(-2, 3, 2, -3))
    field.selectAll()
    field.show()
    field.setFocus()
    done = {"x": False}

    def finish() -> None:
        if done["x"]:
            return
        done["x"] = True
        text = field.text().strip()
        field.deleteLater()
        if text and text != w.row["name"]:
            event = "rename_effect" if w.kind == SEL_EFFECT else "effects_mask_set"
            if w.kind == SEL_EFFECT:
                QTimer.singleShot(0, lambda: ui._fire(event, w.row["id"], text))
            else:
                QTimer.singleShot(0, lambda: ui._fire(event, w.row["id"], name=text))
    field.editingFinished.connect(finish)


def _row_menu(ui, row: dict, kind: str, pos) -> None:
    if not ui.is_alive():
        return
    z = ui.z
    m = ui._menu()
    icon = lambda n: K._crisp_icon(n, z.px(15), TEXT_LABEL)   # noqa: E731
    if kind == SEL_EFFECT:
        eid = row["id"]
        m.addAction(icon("eye"), "Turn off" if row["on"] else "Turn on").triggered.connect(
            lambda: ui._fire("effects_toggle", eid))
        if config.SHOW_INFLUENCE:      # hidden until v0.3.1 (the user, 2026-12-04)
            m.addAction(icon("fx-influence"), "Color by its influence").triggered.connect(
                lambda: ui._fire("set_influence", eid))
        m.addAction("Solo it alone    Alt+click eye").triggered.connect(lambda: ui._fire("effects_solo", eid, True))
        m.addSeparator()
        m.addAction(icon("fx-brush"), "Add paint mask").triggered.connect(
            lambda: ui._fire("effects_mask_add", "paint", eid))
        m.addAction(icon("fx-fill"), "Add fill mask").triggered.connect(lambda: ui._fire("effects_mask_add", "fill", eid))
        if not row.get("base"):
            m.addSeparator()
            m.addAction("Rename    F2").triggered.connect(lambda: _rename_selected(ui))
            m.addAction(icon("fx-copy"), "Duplicate").triggered.connect(lambda: ui._fire("effects_duplicate", eid))
            m.addAction(icon("fx-trash"), "Delete    Del").triggered.connect(lambda: ui._fire("effects_remove", eid))
    elif kind == SEL_EFFECT_MASK:
        mid = row["id"]
        m.addAction(icon("eye"), "Turn off" if row["on"] else "Turn on").triggered.connect(
            lambda: ui._fire("effects_mask_set", mid, on=not row["on"]))
        if row["layer"] == "paint":
            m.addAction(icon("fx-brush"), "Paint    (Tool bar)").triggered.connect(lambda: ui._fire("toggle_paint"))
            m.addAction("Fill white").triggered.connect(lambda: ui._fire("paint_layer_action", "fill", mid))
            m.addAction("Invert").triggered.connect(lambda: ui._fire("paint_layer_action", "invert", mid))
        m.addSeparator()
        m.addAction("Rename    F2").triggered.connect(lambda: _rename_selected(ui))
        m.addAction(icon("fx-trash"), "Delete    Del").triggered.connect(lambda: ui._fire("effects_mask_remove", mid))
    if not m.isEmpty():
        m.exec(pos)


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

    def __init__(self, ui, ramp: dict | None, span_cm: float, commit, height: int = 68) -> None:
        super().__init__()
        self._ui, self.z, self._commit = ui, ui.z, commit
        self.unit = (ramp or {}).get("unit", "share")
        self.keys = [list(k) for k in (ramp or {}).get("keys", [[0.0, 1.0], [1.0, 1.0]])]
        self.span = span_cm if self.unit == "cm" else 1.0
        self.picked: int | None = None
        self._moving = False
        self.setMinimumHeight(self.z.px(height))
        self.setMinimumWidth(self.z.px(140))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setToolTip("Weight along the strand: click adds a key, drag moves it, double-click or Del removes it")
        self.setAccessibleName("Ramp along the strand")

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

    def _text(self, v: float) -> str:
        return f"{int(round(v))}" if self._int else (f"{v:.3g}" if abs(v) < 1000 else f"{v:,.0f}")

    def _steps(self, v: float) -> int:
        U = _ui()
        t = (v - self._lo) / (self._hi - self._lo) if self._hi > self._lo else 0.0
        return int(round(min(max(t, 0.0), 1.0) * U.SLIDER_STEPS))

    def _from(self, steps: int) -> float:
        v = self._lo + (self._hi - self._lo) * steps / _ui().SLIDER_STEPS
        return float(round(v)) if self._int else v

    def _moved(self, steps: int) -> None:
        self.field.setText(self._text(self._from(steps)))
        if not self.slider.isSliderDown():
            self._commit(self._from(steps))

    def _typed(self) -> None:
        try:
            v = float(self.field.text().strip().replace(",", ".").rstrip("%°"))
        except ValueError:
            self.field.setText(self._text(self._value))
            return
        self._commit(v)

    def _commit(self, v: float) -> None:
        v = round(float(v), 4)
        if abs(v - self._value) < 1e-9:
            return
        self._value = v
        stored = v / self._scale
        QTimer.singleShot(0, lambda: self._commit_cb(round(stored, 6)))


def _row(ui, label: str, widget: QWidget, tip: str = "") -> QWidget:
    U = _ui()
    z = ui.z
    holder = QWidget()
    holder.setProperty("setting", True)
    holder.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    h = QHBoxLayout(holder)
    h.setContentsMargins(z.px(4), z.px(4), z.px(2), z.px(4))
    h.setSpacing(z.px(10))
    name = U._label(label, "body")
    name.setFixedWidth(z.px(108 if ui._compact() else 150))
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
    """Properties of the selected effect: head, its actions, its own parameters, Section shape's editors, Strength
    and spread, Influence."""
    z, lay = ui.z, ui._props_lay
    eid = props["id"]
    _head(ui, props)
    for n in props.get("notes", []):
        lay.addWidget(_line_note(ui, n, warn=n.startswith(("Off", "Not soloed"))))
    if props.get("effect") == "tilt":
        lay.addStretch(1)
        return
    acts = QWidget()
    ah = QHBoxLayout(acts)
    ah.setContentsMargins(0, z.px(8), 0, 0)
    ah.setSpacing(z.px(6))
    on = bool(props.get("on"))   # W1 (notes 3, 21): the word follows the eye ("On" beside a crossed eye read wrong)
    ah.addWidget(_toggle(ui, "On" if on else "Off", on, props.get("on_tip") or "The effect on / off (its eye in the"
                         " stack)", lambda _on: ui._fire("effects_toggle", eid), icon="eye" if on else "eye-off"))
    if config.SHOW_INFLUENCE:          # hidden until v0.3.1 (the user, 2026-12-04)
        ah.addWidget(_toggle(ui, "Color by influence", bool(props.get("influence_on")),
                             "The viewport's strands coloured by this effect's weight (white 1, dark 0). View only",
                             lambda on: ui._fire("set_influence", eid if on else None), icon="fx-influence"))
    ah.addStretch(1)
    lay.addWidget(acts)
    if props.get("effect") == "section":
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
        _influence(ui, eid, inf)
    lay.addStretch(1)


def _influence(ui, eid: int, inf: dict) -> None:
    U = _ui()
    z, lay = ui.z, ui._props_lay
    lay.addWidget(_caps(ui, "Influence"))
    lay.addWidget(ui_line())
    scope = _combo(ui, list(enumerate(inf["owners"])), inf["owner_index"],
                   lambda i: ui._fire("effects_set_scope", eid, int(i)),
                   "Which locks it acts on: All locks, a group, the selected locks or one lock")
    scope_tip = ("Which locks it acts on: All locks, a group, the selected locks or one lock"
                 + (". Its value is set per lock (Locks › Settings); Scope, Masks and the ramp still narrow where it"
                    " acts" if inf.get("base_linked") else ""))
    lay.addWidget(_row(ui, "Scope", scope, scope_tip))   # W1 (note 21): the sentence is the tooltip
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
        lay.addWidget(_ParamRow(ui, {"label": "Roundness", "value": key.get("roundness", 0.2), "range": (0.0, 1.0)},
                                lambda v: ui._fire("section_set_key", k, roundness=v)))
    elif s["preset"] == "star":
        lay.addWidget(_ParamRow(ui, {"label": "Points", "value": key.get("points", 5), "range": (3, 12),
                                     "integer": True}, lambda v: ui._fire("section_set_key", k, points=int(v))))
        lay.addWidget(_ParamRow(ui, {"label": "Inner", "value": key.get("inner", 0.45), "range": (0.05, 0.95),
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
                                "scale": 100.0}, lambda v: ui._fire("effects_mask_set", mid, opacity=v)))
    note = _ui()._label(props.get("note", ""), "small")
    note.setWordWrap(True)
    bv.addWidget(note)
    # under the head (title + spacing): the head is the first two items layer_props adds
    lay.insertWidget(2, box)


def lock_extras(ui, props: dict) -> None:
    """A lock's (group's, All locks') properties: the Section row under the settings, then "Effects on this lock"."""
    U = _ui()
    z, lay = ui.z, ui._props_lay
    sec = props.get("section_row")
    if sec:
        b = QToolButton()
        b.setIcon(K._crisp_icon("fx-section", z.px(14), TEXT_LABEL))
        b.setText(f"  {sec['text']}")
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setProperty("toggle", True)
        b.setMinimumHeight(max(24, z.px(28)))
        # W1 (note 23): no source column; where the shape comes from is the tooltip, bold says "set here"
        b.setToolTip(sec["tip"] + (f". From {sec['source']}" if sec.get("source") else ". Set here"))
        b.setAccessibleName("Section shape")
        if sec.get("own"):
            f = b.font()
            f.setWeight(f.Weight.DemiBold)
            b.setFont(f)
        b.clicked.connect(lambda: ui._fire("section_open"))
        holder = QWidget()
        hh = QHBoxLayout(holder)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(z.px(10))
        hh.addWidget(b)
        hh.addStretch(1)
        lay.addWidget(_row(ui, "Section", holder, "The cross-section shape of the strands (Section shape effect)"))
    here = props.get("effects_here")
    if here:
        lay.addWidget(_caps(ui, "Effects on this lock" if len(props.get("state", {}).get("lock_ids", [1])) <= 1
                            else "Effects on these locks", U._label("top acts last", "small")))
        lay.addWidget(ui_line())
        for r in here:
            row = QToolButton()
            row.setProperty("flat", True)
            row.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            row.setIcon(K._crisp_icon(KIND_ICON.get(r["effect"], "fx-section"), z.px(15),
                                      TEXT_PRIMARY if r["runs"] else U.DIM))
            row.setText(f"  {r['name']}")
            row.setStyleSheet(f"color: {TEXT_PRIMARY if r['runs'] else U.DIM}; text-align: left;")
            row.setToolTip("Open it in the Effects tab")
            row.setMinimumHeight(max(24, z.px(28)))
            row.clicked.connect(lambda _c=False, i=r["id"]: (show_effects_tab(ui), ui._fire("select", SEL_EFFECT,
                                                                                            (i,))))
            line = QWidget()
            lh = QHBoxLayout(line)
            lh.setContentsMargins(0, 0, 0, 0)
            lh.addWidget(row, 1)
            lh.addWidget(U._label(r["why"], "small"))
            lay.addWidget(line)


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


__all__ = ["build_left", "set_tab", "show_effects_tab", "show_effects", "set_selection", "effect_props", "mask_props",
           "lock_extras", "set_influence_choice", "sheet", "set_counts", "tab"]
