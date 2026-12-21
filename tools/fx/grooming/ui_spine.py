"""
MONO Grooming panel, lock shapes (v0.2b, task B4): the view's part. `ui.GroomingUI` calls these; they build Qt widgets
and fire events back through `ui._fire` (the controller's `spine.SpineMixin` answers). No data is kept here.

Design gate (t78, the user's pick 2026-11-20): mockup B, `sandbox/.../tests/t78_redraw_mockups/b_toolbar.html`, with
the fixes of its review (`review_b.md` there; where the two differ the review wins):
  - a Tool bar at the panel's head (under the top bar; narrow, under the view bar): Select / Edit points / Draw
    lock / Paint, one on at a time. Narrow (< NARROW_PX) the cells say Select / Points / Draw / Paint (tooltips keep
    the full names). The Select cell shows its key, Esc, while another tool is on ("Done" went: review 6). The
    Paint cell REPLACES the Paint button of a paint layer's Properties (the user, 2026-11-20: one way in); without
    one paint layer selected it is dimmed, its tooltip and a click say why (review 7);
  - under it a tinted strip with the tool in hand: Edit points = who (wide only), the drag mode Move / Rotate /
    Scale / Redraw (sticky; a held R / E / Shift lights its cell for one drag; Redraw has its own icon `route`,
    review 3; wide, each cell shows its key), Handles `auto (N)` / `auto (4 to 6)` / own number bold / `mixed` with
    minus / plus on each selected lock and "auto" back (review 5), Reset shape (an icon when narrow; one name,
    review 2). No lock to edit: "Select a lock" (the tool is never refused, the user 2026-11-20). Draw lock = Next
    lock: Width, Thickness (cm), Tip taper. Paint's strip is v0.2a's Scalp strip. The strip lays itself on one
    line, and on two when its groups do not fit (a larger font size), never clipped;
  - rows: `edited` (shape) and `drawn` as neutral words in the status column (review 13), an amber warning icon
    before `drawn` while the lock stays at rest in a shot (review 10); the rows whose handles show have the
    control-points icon in the accent instead of their swatch;
  - Properties: Shape, Skin from, In shots in Details; Reset shape beside Hidden / Flip root / Exclude while no
    tool is on; a drawn lock's Drawn shape section (Width, Thickness, Tip taper) ending in Delete lock (review 12);
    the tree's trash, Del and the right-click menu delete a drawn lock too.
Departures from the mockup are listed in the t82 report (sandbox `tests/t82_spine_panel/report.md`).

B4' (2026-12-01), Edit points redesign, mockup A of t90 (the user's pick 2026-11-30, `sandbox/.../tests/
t90_edit_points_design/index.html`); it replaces the points above where they differ:
  - the Tool bar is icons: no "Tool" label, no key chips (the user found the tool buttons too wordy); the cell that is
    on names itself from NARROW_PX, every key is in the tooltips (and the viewport's HUD);
  - Edit points' strip: who (wide, or no lock), the Redraw toggle (the next drag redraws; named while on and wide),
    Handles (an icon, the number, minus / plus, "auto"), Tilt (an icon and a field in degrees for the picked handles,
    "mixed" when they differ, disabled until a handle is picked), Reset shape. No Move / Rotate / Scale switch:
    Houdini's handle owns T / R / E;
  - Properties: a Tilt detail under Shape ("handle 3 12°").
Checked in `sandbox/.../tests/t95_b4_panel/` (grabs 400 / 760 / 1100 x 1 / 1.5, contrast).

B7' (mockup C of t100, the user's pick 2026-12-03, `sandbox/.../tests/t100_b7/mockups/`): the strip adds Reset tilt (an
icon beside the Tilt field) and Width x / Thickness x fields for the picked handles; the handle's orientation and Pick
through live in the viewport's right-click menu and HUD only (as Houdini's own), not on the strip. Settings gets Lock
thickness min (a setting like the others, `controller.SETTING_LABELS`).
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from tools.fx.auto_material.ui import ACCENT, LINE, LUCIDE, TEXT_ERROR, TEXT_LABEL, TEXT_META, TEXT_PRIMARY, \
    _lucide_icon, _lucide_pixmap
from tools.fx.grooming import spine as S
from tools.fx.grooming import limits
from tools.fx.grooming import numfield
from tools.fx.grooming import ui_look as K

LUCIDE.update({
    "pointer": '<path d="M12.586 12.586 19 19"/><path d="M3.688 3.037a.497.497 0 0 0-.651.651l6.5 15.999a.501.501 0 0 0'
               ' .947-.062l1.569-6.083a2 2 0 0 1 1.448-1.479l6.124-1.579a.5.5 0 0 0 .063-.947z"/>',
    "spline": '<circle cx="19" cy="5" r="2"/><circle cx="5" cy="19" r="2"/><path d="M5 17A12 12 0 0 1 17 5"/>',
    "pencil": '<path d="M13 21h8"/><path d="m15 5 4 4"/><path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0'
              ' 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/>',
    "move": '<path d="M12 2v20"/><path d="m15 19-3 3-3-3"/><path d="m19 9 3 3-3 3"/><path d="M2 12h20"/>'
            '<path d="m5 9-3 3 3 3"/><path d="m9 5 3-3 3 3"/>',
    "rotate-cw": '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>',
    "scale": '<path d="M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M14 15H9v-5"/>'
             '<path d="M16 3h5v5"/><path d="M21 3 9 15"/>',
    "route": '<circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/>'
             '<circle cx="18" cy="5" r="3"/>',
    "minus": '<path d="M5 12h14"/>',
    "handles": '<circle cx="5" cy="19" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="5" r="2"/>'
               '<path d="M6.5 17.5l4-4"/><path d="M13.5 10.5l4-4"/>',
    "tilt": '<ellipse cx="12" cy="12" rx="10" ry="4"/><path d="M12 2v20"/><path d="m16 6-4-4-4 4"/>',
    "plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    # B7': Reset tilt (the tilt icon struck through), Width x, Thickness x
    "untilt": '<ellipse cx="12" cy="12" rx="9" ry="4"/><path d="M12 3v18"/><path d="M5 5 19 19"/>',
    "width": '<path d="M3 12h18"/><path d="m6 9-3 3 3 3"/><path d="m18 9 3 3-3 3"/><path d="M3 5v14"/>'
             '<path d="M21 5v14"/>',
    "thick": '<path d="M12 3v18"/><path d="m9 6 3-3 3 3"/><path d="m9 18 3 3 3-3"/><path d="M6 3h12"/>'
             '<path d="M6 21h12"/>',
})

STRIP_BG = "#151a28"      # the tinted strip (Paint's Scalp strip has the same)
OFF_TEXT = TEXT_META      # the dimmed Paint cell (on BUTTON_DISABLED: 5.23:1, pairs_t78)


def _ui():
    from tools.fx.grooming import ui as U   # ui imports this module at its top: import it late
    return U


def sheet(z) -> str:
    """The Tool bar's and the strip's rules, appended to the window's sheet (`ui._sheet`)."""
    p = z.px
    b = K._border_px(z.scale)
    return f"""
    QWidget#ToolBar {{ background: {_ui().PANE}; }}
    QWidget#ToolStrip {{ background: {STRIP_BG}; }}
    QToolButton[cell="true"] {{ padding: {p(4)}px {p(9)}px; font-size: {p(15)}px; border-radius: {p(6)}px; }}
    QToolButton[cell="true"]:checked {{ background: {K.CHECKED}; border-color: {_ui().ACCENT_LINE}; color: {TEXT_PRIMARY}; }}
    QToolButton[cell="true"]:checked:hover {{ background: {K.CHECKED_HOVER}; border-color: {ACCENT}; }}
    QToolButton[cell="true"][dim="true"] {{ background: {K.BUTTON_DISABLED}; color: {OFF_TEXT}; border-color: {LINE}; }}
    QToolButton[cell="true"][iconcell="true"] {{ padding: {p(4)}px {p(6)}px; }}
    QToolButton#HandlesAuto {{ padding: {p(3)}px {p(7)}px; font-size: {p(14)}px; }}
    QLabel#HandlesValue {{ background: {_ui().BG_RAISED}; border: {b}px solid #2e2e36; border-radius: {p(6)}px;
                           padding: 0px {p(7)}px; color: {TEXT_LABEL}; font-size: {p(15)}px; }}
    QLabel#HandlesValue[own="true"] {{ color: {TEXT_PRIMARY}; font-weight: 600; }}
    QToolButton#DeleteLock {{ color: {TEXT_ERROR}; }}
    QLineEdit[strip="true"] {{ padding: {p(2)}px {p(5)}px; font-size: {p(15)}px; }}
    QLineEdit#TiltField:disabled {{ background: {K.BUTTON_DISABLED}; color: {TEXT_META}; }}
    """


class _Cell(QToolButton):
    """A segment of the Tool bar, or the strip's Redraw toggle: an icon, and its words only while it is on and the
    panel is wide (keys are in the tooltip, never in a chip: the user found the bar too wordy)."""

    def __init__(self, ui) -> None:
        super().__init__()
        self._ui = ui
        self.setProperty("toggle", True)
        self.setProperty("cell", True)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

    def show_as(self, icon: str, label: str, on: bool, named: bool, color: str) -> None:
        """Icon only, or icon and words (`named`); the icon cell's narrower padding."""
        z = self._ui.z
        self.setChecked(bool(on))
        self.setText(f" {label}" if named else "")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if named else
                                Qt.ToolButtonStyle.ToolButtonIconOnly)
        if bool(self.property("iconcell")) != (not named):
            self.setProperty("iconcell", not named)
            self.style().unpolish(self)
            self.style().polish(self)
        self.setIcon(K._crisp_icon(icon, z.px(14), color))
        self.setIconSize(QSize(z.px(14), z.px(14)))
        self.setAccessibleName(label)
        self.setMinimumWidth(max(24, z.px(28)))


def _seg(cells: list[QToolButton]) -> QWidget:
    holder = QWidget()
    lay = QHBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    for k, c in enumerate(cells):
        c.setProperty("seg", "left" if k == 0 else ("right" if k == len(cells) - 1 else "mid"))
        lay.addWidget(c)
    return holder


class _Flow(QWidget):
    """Groups of widgets on one line, or on as many as the width needs (a larger font size): never clipped. A group
    marked `right` sits at the right end of its line (Reset shape), the others from the left."""

    def __init__(self, groups: list[tuple[QWidget, bool]], spacing: int) -> None:
        super().__init__()
        self._groups = groups
        self._spacing = spacing
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self._outer.setSpacing(spacing)
        self._rows: list[list[int]] = []
        for w, _s in groups:
            w.setParent(self)
        self._place(self._plan(10 ** 6))

    def _shown(self) -> list[int]:
        return [k for k, (w, _s) in enumerate(self._groups) if not w.isHidden()]

    def _plan(self, width: int) -> list[list[int]]:
        rows, row, used = [], [], 0
        for k in self._shown():
            need = self._groups[k][0].sizeHint().width()
            if row and used + self._spacing + need > width:
                rows.append(row)
                row, used = [], 0
            used += (self._spacing if row else 0) + need
            row.append(k)
        if row:
            rows.append(row)
        return rows

    def _place(self, rows: list[list[int]]) -> None:
        self._rows = rows
        while self._outer.count():
            item = self._outer.takeAt(0)
            lay = item.layout()
            if lay is not None:
                while lay.count():
                    lay.takeAt(0)
                lay.setParent(None)
        for row in rows:
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(self._spacing)
            pushed = False
            for k in row:
                w, right = self._groups[k]
                if right and not pushed:
                    line.addStretch(1)
                    pushed = True
                line.addWidget(w)
            if not pushed:
                line.addStretch(1)
            self._outer.addLayout(line)

    def set_spacing(self, spacing: int) -> None:
        if spacing != self._spacing:
            self._spacing = spacing
            self._outer.setSpacing(spacing)
            self._place(self._rows)

    def refit(self) -> None:
        rows = self._plan(max(self.width(), 1))
        if rows != self._rows:
            self._place(rows)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.refit()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        widest = max((self._groups[k][0].minimumSizeHint().width() for k in self._shown()), default=0)
        return QSize(widest, super().minimumSizeHint().height())


# ---------------------------------------------------------------------------
# The Tool bar
# ---------------------------------------------------------------------------
def build_tool_bar(ui) -> QWidget:
    bar = QWidget()
    bar.setObjectName("ToolBar")
    bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    lay = QHBoxLayout(bar)
    lay.setContentsMargins(14, 5, 10, 5)
    lay.setSpacing(8)
    ui._tool_cells = {}
    cells = []
    for t in S.TOOLS:
        c = _Cell(ui)
        c.clicked.connect(lambda _on=False, t=t: _tool_clicked(ui, t))
        ui._tool_cells[t] = c
        cells.append(c)
    seg = _seg(cells)
    seg.setToolTip("One tool at a time has the viewport")
    lay.addWidget(seg)
    lay.addStretch(1)
    ui._tool_seg, ui._tool_bar_lay = seg, lay
    ui._tool_bar = bar
    ui._tool_state = (None, None)
    return bar


def _tool_clicked(ui, tool: str) -> None:
    cells, strip = ui._tool_state
    # the exclusive look: a click on the cell that is on keeps it on; the controller then shows the truth
    if cells:
        for c in cells:
            ui._tool_cells[c["id"]].setChecked(c["on"])
    ui._fire("set_tool", tool)


# ---------------------------------------------------------------------------
# The strip of the tool in hand
# ---------------------------------------------------------------------------
def _small(text: str, color: str = TEXT_LABEL) -> QLabel:
    return _ui()._label(text, "small", color)


def _row(*widgets, spacing: int = 5) -> QWidget:
    holder = QWidget()
    lay = QHBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for w in widgets:
        lay.addWidget(w)
    return holder


def _step_button(ui, icon: str, tip: str, event: str, *args) -> QToolButton:
    b = QToolButton()
    b.setProperty("flat", True)
    b.setProperty("iconflat", True)
    b.setToolTip(tip)
    b.setAccessibleName(tip.split(":")[0])
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    ui._icon(b, icon, TEXT_LABEL, 14)
    b.setFixedSize(*step_size(ui.z))
    ui._icon_buttons_small = getattr(ui, "_icon_buttons_small", []) + [b]
    b.clicked.connect(lambda: ui._fire(event, *args))
    return b


def step_size(z) -> tuple[int, int]:
    """Minus / plus: 24 px wide at least at every UI size (the WCAG floor; Medium is 0.9 of the type sizes)."""
    return max(24, z.px(28)), max(24, z.px(28))


def build_tool_strip(ui) -> QWidget:
    z = ui.z
    strip = QWidget()
    strip.setObjectName("ToolStrip")
    strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    outer = QVBoxLayout(strip)
    outer.setContentsMargins(14, 5, 10, 5)
    outer.setSpacing(0)

    # Edit points (mockup A of t90): who, Redraw, Handles, Tilt, Reset shape
    ui._strip_who = _small("", TEXT_PRIMARY)
    ui._strip_who.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
    redraw = _Cell(ui)
    redraw.setToolTip(S.REDRAW_TIP)
    redraw.clicked.connect(lambda _on=False: ui._fire("toggle_redraw"))
    ui._redraw_cell = redraw
    # v0.3 B3 (the user's pick A, 2026-12-04): Section, Edit points' fourth handle mode (U in the viewport)
    section = _Cell(ui)
    section.setToolTip(S.SECTION_TIP)
    section.clicked.connect(lambda _on=False: ui._fire("toggle_section"))
    ui._section_cell = section
    ui._handles_icon = _icon_label(ui, "handles", S.HANDLES_TIP)
    ui._handles_value = QLabel("")
    ui._handles_value.setObjectName("HandlesValue")
    ui._handles_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
    ui._handles_value.setToolTip(S.HANDLES_TIP)
    ui._handles_minus = _step_button(ui, "minus", "Fewer handles: one fewer on each selected lock (−)",
                                     "step_handles", -1)
    ui._handles_plus = _step_button(ui, "plus", "More handles: one more on each selected lock (+)", "step_handles", 1)
    auto = QToolButton()
    auto.setText("auto")
    auto.setObjectName("HandlesAuto")
    auto.setCursor(Qt.CursorShape.PointingHandCursor)
    auto.clicked.connect(lambda: ui._fire("handles_auto"))
    ui._handles_auto = auto
    ui._handles_box = _row(ui._handles_icon, ui._handles_value, ui._handles_minus, ui._handles_plus, auto)
    ui._handles_box.setToolTip(S.HANDLES_TIP)
    ui._tilt_icon = _icon_label(ui, "tilt", S.TILT_TIP)
    tilt = QLineEdit()
    tilt.setProperty("strip", True)
    tilt.setObjectName("TiltField")
    tilt.setAlignment(Qt.AlignmentFlag.AlignRight)
    tilt.setAccessibleName("Tilt, degrees")
    tilt.editingFinished.connect(lambda f=tilt: _tilt_typed(ui, f))
    _gives_focus_back(tilt)
    pal = tilt.palette()
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_META))   # "mixed" / "-": TEXT_META, 5.45:1
    tilt.setPalette(pal)
    ui._tilt_field = tilt
    # B7' (mockup C of t100, the user's pick 2026-12-03): Reset tilt beside the field, one click, one undo step
    untilt = QToolButton()
    untilt.setObjectName("ResetTilt")
    untilt.setCursor(Qt.CursorShape.PointingHandCursor)
    untilt.setProperty("iconflat", True)
    untilt.setAccessibleName("Reset tilt")
    untilt.clicked.connect(lambda: ui._fire("reset_tilt"))
    ui._icon(untilt, "untilt", TEXT_LABEL, 14)
    ui._reset_tilt = untilt
    ui._tilt_box = _row(ui._tilt_icon, tilt, untilt, spacing=4)
    # B7': Width x / Thickness x of the picked handles (fields like Tilt; the ring's grips do the same in the viewport)
    ui._section_fields = {}
    section_boxes = []
    for which, icon in (("width", "width"), ("thick", "thick")):
        lab = _icon_label(ui, icon, S.WIDTH_TIP if which == "width" else S.THICK_TIP)
        f = QLineEdit()
        f.setProperty("strip", True)
        f.setObjectName("WidthField" if which == "width" else "ThickField")
        f.setAlignment(Qt.AlignmentFlag.AlignRight)
        f.setAccessibleName("Width, times" if which == "width" else "Depth, times")
        f.editingFinished.connect(lambda w=which, fld=f: _section_typed(ui, w, fld))
        _gives_focus_back(f)
        pal = f.palette()
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_META))
        f.setPalette(pal)
        box = _row(lab, f, spacing=4)
        ui._section_fields[which] = (f, box)
        section_boxes.append((box, False))
    reset = QToolButton()
    reset.setCursor(Qt.CursorShape.PointingHandCursor)
    reset.clicked.connect(lambda: ui._fire("reset_shape"))
    ui._icon(reset, "rotate-ccw", TEXT_LABEL, 14)
    ui._strip_reset = reset
    # v0.3 B3, the 400 px case (t107): narrow, the Tool bar's cells sit in the strip's first line instead of a row of
    # their own (`_fold_tool_bar`), so Edit points takes two lines above the tree, not three
    ui._tool_slots = {}
    for key in ("points", "draw"):
        slot = QWidget()
        sl = QHBoxLayout(slot)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        slot.setVisible(False)
        ui._tool_slots[key] = slot
    ui._points_flow = _Flow([(ui._tool_slots["points"], False), (ui._strip_who, False), (redraw, False), (section, False),
                             (ui._handles_box, False), (ui._tilt_box, False)] + section_boxes + [(reset, True)],
                            z.px(10))

    # Draw lock: what the next lock gets
    ui._next_label = _small("Next lock", TEXT_PRIMARY)
    ui._next_label.setToolTip("What the next lock drawn gets; it follows what you set on the lock just drawn")
    ui._next_fields = {}
    groups = [(ui._tool_slots["draw"], False), (ui._next_label, False)]
    for key in ("width_cm", "thick_cm", "taper"):
        field = QLineEdit()
        field.setProperty("strip", True)
        field.setAlignment(Qt.AlignmentFlag.AlignRight)
        field.setFixedWidth(z.px(52))
        field.editingFinished.connect(lambda k=key, f=field: _new_lock_typed(ui, k, f))
        _gives_focus_back(field)
        name = _small(S.DRAWN_LABELS[key])
        parts = [name, field] + ([_small("cm")] if S.DRAWN_UNITS[key] else [])
        box = _row(*parts, spacing=4)
        if key == "taper":
            box.setToolTip(S.TAPER_TIP)
            field.setToolTip(S.TAPER_TIP)
        ui._next_fields[key] = (field, name)
        groups.append((box, False))
    ui._draw_flow = _Flow(groups, z.px(10))
    outer.addWidget(ui._points_flow)
    outer.addWidget(ui._draw_flow)
    strip.setVisible(False)
    ui._tool_strip = strip
    return strip


def _icon_label(ui, icon: str, tip: str) -> QLabel:
    """A small icon in the strip that names a group (Handles, Tilt) without words; its tooltip says what it is."""
    label = QLabel()
    label.setPixmap(_lucide_pixmap(icon, ui.z.px(14), TEXT_LABEL))
    label.setToolTip(tip)
    label.setAccessibleName(tip.split(":")[0].split(" of ")[0])
    return label


def _gives_focus_back(field: QLineEdit) -> None:
    """Enter sets the value AND lets go of the keyboard (t97 should-fix 1): a field that kept focus took the viewport's
    keys (= - N Esc typed into it: "25°=n"). After the whole key event, so editingFinished has run."""
    field.returnPressed.connect(lambda f=field: QTimer.singleShot(0, f.clearFocus))


def _tilt_typed(ui, field: QLineEdit) -> None:
    cells, strip = ui._tool_state
    tilt = (strip or {}).get("tilt") or {}
    text = field.text().strip()
    if not text or text == tilt.get("text", ""):
        return
    ui._fire("set_tilt_deg", text)
    _cells, strip = ui._tool_state          # what is stored now ("20°"; the old value when refused)
    field.setText(((strip or {}).get("tilt") or {}).get("text", ""))


def _section_typed(ui, which: str, field: QLineEdit) -> None:
    cells, strip = ui._tool_state
    now = (strip or {}).get(which) or {}
    text = field.text().strip()
    if not text or text == now.get("text", ""):
        return
    ui._fire("set_section_x", which, text)
    _cells, strip = ui._tool_state
    field.setText(((strip or {}).get(which) or {}).get("text", ""))


def _new_lock_typed(ui, key: str, field: QLineEdit) -> None:
    cells, strip = ui._tool_state
    if strip and strip.get(key) is not None and field.text().strip() == numfield.text(strip[key]):
        return
    ui._fire("set_new_lock", **{key: field.text()})
    _cells, strip = ui._tool_state          # what is stored now, the old value when refused
    if strip and strip.get(key) is not None:
        field.setText(numfield.text(strip[key]))


def show_tools(ui, cells: list[dict], strip: dict) -> None:
    """What the controller says: the cells (one on, Paint dimmed with its reason) and the strip of the tool in hand."""
    ui._tool_state = (cells, strip)
    if getattr(ui, "_menu_bar", None) is not None:   # W1: the viewport's toolbar runs the tools, the panel's Tools menu
        return                                       # reads `_tool_state`; the bar and the strip stay hidden
    narrow = bool(ui._narrow)
    z = ui.z
    for c in cells:
        b = ui._tool_cells[c["id"]]
        color = ACCENT if c["on"] else (OFF_TEXT if c["dim"] else TEXT_LABEL)
        b.show_as(c["icon"], c["label"], c["on"], bool(c["on"]) and not narrow, color)
        b.setToolTip(c["tip"])
        if bool(b.property("dim")) != bool(c["dim"]):
            b.setProperty("dim", bool(c["dim"]))
            b.style().unpolish(b)
            b.style().polish(b)
    tool = strip.get("tool")
    ui._tool_strip.setVisible(tool in (S.TOOL_POINTS, S.TOOL_DRAW))
    _fold_tool_bar(ui, {S.TOOL_POINTS: "points", S.TOOL_DRAW: "draw"}.get(tool) if narrow else None)
    ui._points_flow.setVisible(tool == S.TOOL_POINTS)
    ui._draw_flow.setVisible(tool == S.TOOL_DRAW)
    if tool == S.TOOL_POINTS:
        _show_points(ui, strip, narrow)
        ui._points_flow.set_spacing(z.px(6 if narrow else 10))
        ui._points_flow.refit()
    elif tool == S.TOOL_DRAW:
        ui._next_label.setText("Next" if narrow else "Next lock")
        short = {"width_cm": "W", "thick_cm": "T", "taper": "Taper"}
        for key, (field, name) in ui._next_fields.items():
            if not field.hasFocus():
                field.setText(numfield.text(strip.get(key, 0.0)))
            name.setText(short[key] if narrow else S.DRAWN_LABELS[key])
        ui._draw_flow.refit()


def _fold_tool_bar(ui, into: str | None) -> None:
    """Narrow with a strip shown: the Tool bar's cells go to the strip's first line and the Tool bar row (and its line)
    hides; else they go back. The 400 px case of t107: the bar, then the strip on two lines, left the tree ~40 % of a
    docked panel's height above Properties."""
    seg = getattr(ui, "_tool_seg", None)
    if seg is None:
        return
    slot = ui._tool_slots.get(into) if into else None
    if slot is not None:
        if seg.parent() is not slot:
            slot.layout().addWidget(seg)
        for key, other in ui._tool_slots.items():
            other.setVisible(other is slot)
    else:
        if seg.parent() is not ui._tool_bar:
            ui._tool_bar_lay.insertWidget(0, seg)
        for other in ui._tool_slots.values():
            other.setVisible(False)
    seg.setVisible(True)
    ui._tool_bar.setVisible(slot is None)
    line = getattr(ui, "_tool_line", None)
    if line is not None:
        line.setVisible(slot is None)


def _show_points(ui, strip: dict, narrow: bool) -> None:
    z = ui.z
    ids = strip.get("lock_ids") or []
    who = strip.get("who", S.SELECT_A_LOCK)
    ui._strip_who.setText(who)
    ui._strip_who.setToolTip(who)
    # narrow: who is said by the rows and Properties, unless there is no lock (review 1)
    ui._strip_who.setVisible(not narrow or not ids)
    on = strip.get("held", "") == "redraw"
    ui._redraw_cell.show_as("route", "Redraw", on, on and not narrow, ACCENT if on else TEXT_LABEL)
    ui._redraw_cell.setToolTip(strip.get("redraw_tip", S.REDRAW_TIP))
    ui._redraw_cell.setVisible(bool(ids))
    sec = bool(strip.get("section_mode"))
    ui._section_cell.show_as("fx-section", "Section", sec, sec and not narrow, ACCENT if sec else TEXT_LABEL)
    ui._section_cell.setToolTip(strip.get("section_tip", S.SECTION_TIP))
    ui._section_cell.setAccessibleName("Section (U)")
    ui._section_cell.setVisible(bool(ids))
    tilt = strip.get("tilt") or {}
    field = ui._tilt_field
    ui._tilt_box.setVisible(bool(ids))
    field.setEnabled(bool(tilt.get("n")))
    field.setFixedWidth(z.px(60))
    if not field.hasFocus():
        field.setText(tilt.get("text", ""))
    field.setPlaceholderText("mixed" if tilt.get("mixed") else "–")
    field.setToolTip(tilt.get("tip", S.TILT_TIP))
    ui._tilt_box.setToolTip(tilt.get("tip", S.TILT_TIP))
    rt = strip.get("reset_tilt") or {}
    ui._reset_tilt.setEnabled(bool(rt.get("n")))
    ui._reset_tilt.setToolTip(rt.get("tip", S.RESET_TILT_TIP))
    ui._reset_tilt.setFixedSize(*step_size(z))      # the minus / plus buttons' size: 24 px at least at every scale
    for which, (f, box) in ui._section_fields.items():
        sec = strip.get(which) or {}
        box.setVisible(bool(ids))
        f.setEnabled(bool(sec.get("n")))
        f.setFixedWidth(z.px(72 if sec.get("tip_handle") else 60))      # "tip 0.25"
        if not f.hasFocus():
            f.setText(sec.get("text", ""))
        f.setPlaceholderText("mixed" if sec.get("mixed") else "–")
        tip = sec.get("tip", S.WIDTH_TIP if which == "width" else S.THICK_TIP)
        f.setToolTip(tip)
        box.setToolTip(tip)
    h = strip.get("handles") or {}
    ui._handles_box.setVisible(bool(ids))
    ui._handles_value.setText(h.get("text", ""))
    if bool(ui._handles_value.property("own")) != bool(h.get("own")):
        ui._handles_value.setProperty("own", bool(h.get("own")))
        ui._handles_value.style().unpolish(ui._handles_value)
        ui._handles_value.style().polish(ui._handles_value)
    ui._handles_value.setMinimumWidth(z.px(44 if narrow else 56))
    ui._handles_value.setFixedHeight(z.px(28))
    ui._handles_minus.setEnabled(not h.get("min"))
    ui._handles_plus.setEnabled(not h.get("max"))
    ui._handles_auto.setVisible(bool(h.get("own")))
    ui._handles_auto.setToolTip(strip.get("auto_tip", ""))
    reset = strip.get("reset") or {}
    ui._strip_reset.setVisible(bool(ids))
    ui._strip_reset.setEnabled(bool(reset.get("n")))
    ui._strip_reset.setToolTip(reset.get("tip", ""))
    ui._strip_reset.setAccessibleName("Reset shape")
    n = reset.get("n", 0)
    ui._handles_box.layout().setSpacing(z.px(3 if narrow else 5))
    flat = narrow   # narrow: a 28 px flat icon (review 1), wide: a button with its words
    if bool(ui._strip_reset.property("flat")) != flat:
        ui._strip_reset.setProperty("flat", flat)
        ui._strip_reset.setProperty("iconflat", flat)
        ui._strip_reset.style().unpolish(ui._strip_reset)
        ui._strip_reset.style().polish(ui._strip_reset)
    if narrow:
        ui._strip_reset.setText("")
        ui._strip_reset.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        ui._strip_reset.setFixedSize(max(24, z.px(28)), max(24, z.px(28)))
    else:
        ui._strip_reset.setMinimumSize(0, 0)
        ui._strip_reset.setMaximumSize(16777215, 16777215)
        ui._strip_reset.setText(" Reset shape" + (f" ({n})" if n > 1 else ""))
        ui._strip_reset.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)


def relayout(ui) -> None:
    """Narrow / wide changed: the cells' words and the strip again."""
    cells, strip = getattr(ui, "_tool_state", (None, None))
    if cells is not None:
        show_tools(ui, cells, strip)


# ---------------------------------------------------------------------------
# Keys: Enter (Edit points on, then edit the picks), minus / plus (a text field keeps its own)
# ---------------------------------------------------------------------------
def install_keys(ui) -> None:
    def typing() -> bool:
        from PySide6.QtWidgets import QApplication
        return isinstance(QApplication.focusWidget(), QLineEdit)

    def done_typing() -> None:
        # the panel's Enter shortcut takes Return before the field's returnPressed: the field lets go of the
        # keyboard here (its editingFinished sets the value on the way out; t97 should-fix 1)
        from PySide6.QtWidgets import QApplication
        field = QApplication.focusWidget()
        if isinstance(field, QLineEdit):
            QTimer.singleShot(0, field.clearFocus)

    def points_on() -> bool:
        cells, _strip = ui._tool_state
        return bool(cells) and any(c["id"] == S.TOOL_POINTS and c["on"] for c in cells)

    for seq in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
        sc = QShortcut(QKeySequence(seq), ui)
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(lambda: done_typing() if typing() else ui._fire("enter_key"))
    for seq, step in (("-", -1), ("+", 1), ("=", 1)):
        sc = QShortcut(QKeySequence(seq), ui)
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(lambda s=step: None if typing() or not points_on() else ui._fire("step_handles", s))


# ---------------------------------------------------------------------------
# Rows, Properties, the tree's trash and the right-click menu
# ---------------------------------------------------------------------------
def row_icon(ui, row: dict):
    """None: a row keeps its colour swatch while Edit points is on it (W1, note 24: the swatch is the lock's colour in
    the viewport, needed exactly then; the row's highlight and the HUD's Editing row already say which lock)."""
    return None


def U_fixed_icon(name: str, size: int, color: str):
    return _ui()._fixed_icon(name, size, color)


def status_parts(row: dict) -> list[tuple[str, str]]:
    """The row's shape words, after the others: a warning icon (WARN_ICON) then `drawn`, then `edited`."""
    parts: list[tuple[str, str]] = []
    if row.get("editing"):   # states v02 (7): the locks whose handles Edit points shows
        parts.append(("editing", TEXT_PRIMARY))
    if row.get("shape_edited"):
        parts.append(("edited", TEXT_LABEL))
    if row.get("drawn"):
        parts.append(("drawn", TEXT_LABEL))
        if row.get("at_rest"):
            parts.append((WARN_ICON, _ui().WARN))
    return parts


WARN_ICON = "\x00warn"   # a part that the delegate draws as the triangle icon


def status_help(row: dict) -> list[str]:
    out = []
    if row.get("editing"):
        out.append("editing: Edit points shows its handles in the viewport")
    if row.get("shape_edited"):
        out.append("edited: its shape was edited (Reset shape puts the measured spine back)")
    if row.get("drawn"):
        out.append("drawn: a lock drawn on bare skin, with no hair mesh")
    if row.get("at_rest"):
        out.append(S.AT_REST_TIP)
    if row.get("no_lock"):
        out.append("no lock: its lock was a drawn lock, deleted; the layer stays (Ctrl+Z brings the lock back)")
    return out


def action_buttons(ui, state: dict) -> list[QToolButton]:
    """Reset shape beside Hidden / Flip root / Exclude while no tool is on (in the strip while Edit points is,
    review 2)."""
    ids = state.get("reset_ids") or []
    if not ids or state.get("tool") == S.TOOL_POINTS:
        return []
    z = ui.z
    b = QToolButton()
    b.setText("  Reset shape" + (f" ({len(ids)})" if len(ids) > 1 else ""))
    b.setProperty("toggle", True)
    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    b.setIcon(_lucide_icon("rotate-ccw", z.px(15), TEXT_LABEL))
    b.setIconSize(QSize(z.px(15), z.px(15)))
    b.setToolTip("Reset shape: back to the measured spine (a drawn lock: the curve as drawn); one undo step")
    b.clicked.connect(lambda: ui._fire("reset_shape", list(ids)))
    return [b]


def drawn_section(ui, props: dict) -> None:
    """A drawn lock's Drawn shape: Width, Thickness, Tip taper (one undo step each), then Delete lock at its end."""
    shape = props.get("drawn_shape")
    if not shape:
        return
    U = _ui()
    L = U.L
    z = ui.z
    lay = ui._props_lay
    head = QHBoxLayout()
    head.addWidget(U._label("DRAWN SHAPE", "caps"))
    head.addStretch(1)
    if shape.get("note") and not ui._compact():
        head.addWidget(U._label(shape["note"], "small"))
    holder = QWidget()
    holder.setLayout(head)
    head.setContentsMargins(z.px(4), 0, 0, z.px(4))
    lay.addWidget(holder)
    lay.addWidget(U._line())
    for key, v in shape["values"].items():
        lo, hi = v["range"]
        label = v["label"] + (" (mixed)" if v["mixed"] else "") + (" (ramp)" if v.get("ramp") else "")
        row = L._ValueRow(ui, label, v["value"], lo, hi, lambda value, k=key: ui._fire("set_drawn_value", k, value),
                          unit=v["unit"], tip=(S.TAPER_RAMP_TIP.format(which=v["ramp"]) if v.get("ramp") else
                                               S.TAPER_TIP) if key == "taper" else
                          f"{v['label']} at the root, cm (the footprint follows the width: Update regions)",
                          limit=limits.DRAWN[key])
        if not v["unit"]:   # the field lines up with the ones followed by "cm"
            row.layout().addSpacing(QFontMetrics(z.font("small")).horizontalAdvance("cm") + row.layout().spacing())
        lay.addWidget(row)
    _curve_row(ui, shape)
    delete = QToolButton()
    delete.setObjectName("DeleteLock")
    delete.setText("  Delete lock")
    delete.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    delete.setIcon(_lucide_icon("trash", z.px(15), TEXT_ERROR))
    delete.setIconSize(QSize(z.px(15), z.px(15)))
    delete.setToolTip("Delete lock (Del): its skin goes back to its neighbours; one undo step")
    delete.setCursor(Qt.CursorShape.PointingHandCursor)
    ids = list(shape["ids"])
    delete.clicked.connect(lambda: ui._fire("delete_drawn", ids))
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(delete)
    holder = QWidget()
    holder.setLayout(row)
    row.setContentsMargins(0, z.px(8), 0, 0)
    lay.addWidget(holder)
    lay.addSpacing(z.px(14))


def _curve_row(ui, shape: dict) -> None:
    """t250: Curve (Through points / Smooth / Bezier) for the whole lock, and Measure from its card."""
    from tools.fx.grooming import lock_curve
    U = _ui()
    z = ui.z
    combo = U._Combo()
    for kind in lock_curve.KINDS:
        combo.addItem(lock_curve.LABELS[kind], kind)
    # _Combo asks for 8 characters; with the sheet's padding Houdini cut "Through points" to "Through poir" (t250 GUI)
    combo.setMinimumContentsLength(max(len(lock_curve.LABELS[k]) for k in lock_curve.KINDS) + 1)
    now = shape.get("curve")
    combo.setCurrentIndex(lock_curve.KINDS.index(now) if now in lock_curve.KINDS else -1)
    if now is None:
        combo.setPlaceholderText("mixed")
    combo.setToolTip("; ".join(f"{lock_curve.LABELS[k]}: {lock_curve.HELP[k][0].lower()}{lock_curve.HELP[k][1:]}"
                               for k in lock_curve.KINDS) +
                     ". A change keeps the shape as closely as the new curve can; one undo step")
    combo.activated.connect(lambda i: ui._fire("set_curve_kind", combo.itemData(i)))
    label = U._label("Curve", "body")
    row = QHBoxLayout()
    row.addWidget(label)
    row.addStretch(1)
    row.addWidget(combo)
    holder = QWidget()
    holder.setLayout(row)
    row.setContentsMargins(z.px(4), z.px(2), 0, z.px(2))
    ui._props_lay.addWidget(holder)
    measure = QToolButton()
    measure.setText("  Measure from its card")
    measure.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    measure.setIcon(_lucide_icon("ruler", z.px(15)))
    measure.setIconSize(QSize(z.px(15), z.px(15)))
    measure.setToolTip("The card's width, depth and twist onto each handle (the lock's own card, else the nearest card "
                       "no lock holds); one undo step")
    ids = list(shape["ids"])
    measure.clicked.connect(lambda: ui._fire("card_measure", ids))
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(measure)
    holder = QWidget()
    holder.setLayout(row)
    row.setContentsMargins(0, z.px(4), 0, 0)
    ui._props_lay.addWidget(holder)


def delete_selected(ui) -> None:
    props = ui._props or {}
    if props.get("kind") == "orphan" and props.get("orphan_ids"):   # t145: every selected missing lock
        ui._fire("delete_orphans", list(props["orphan_ids"]))
    elif props.get("kind") == "layer":
        ui._fire("delete_layer")
    elif props.get("drawn_ids"):
        ui._fire("delete_drawn", list(props["drawn_ids"]))


def row_menu(ui, row: dict, menu: QMenu, ids: list[int]) -> None:
    """A lock row's right-click: Edit points, Reset shape, Delete drawn lock."""
    z = ui.z
    menu.addSeparator()
    menu.addAction(_lucide_icon("spline", z.px(15)), "Edit points    Enter").triggered.connect(
        lambda: (ui._fire("select", "locks", tuple(ids)), ui._fire("set_tool", S.TOOL_POINTS)))
    edited = [r["id"] for r in ui._selected_rows() if r.get("kind") == "locks" and r.get("shape_edited")
              and r["id"] in ids] or ([row["id"]] if row.get("shape_edited") else [])
    act = menu.addAction(_lucide_icon("rotate-ccw", z.px(15)), "Reset shape")
    act.setEnabled(bool(edited))
    act.triggered.connect(lambda: ui._fire("reset_shape", edited))
    drawn = [r["id"] for r in ui._selected_rows() if r.get("kind") == "locks" and r.get("drawn") and r["id"] in ids] \
        or ([row["id"]] if row.get("drawn") else [])
    if drawn:
        menu.addAction(_lucide_icon("trash", z.px(15), TEXT_ERROR), "Delete drawn lock    Del").triggered.connect(
            lambda: ui._fire("delete_drawn", drawn))


def warn_pixmap(size: int):
    return _lucide_pixmap("triangle-alert", size, _ui().WARN)


__all__ = ["build_tool_bar", "build_tool_strip", "show_tools", "relayout", "install_keys", "row_icon",
           "status_parts", "status_help", "action_buttons", "drawn_section", "delete_selected",
           "row_menu", "sheet", "WARN_ICON"]
_ = (QFont, TEXT_META)
