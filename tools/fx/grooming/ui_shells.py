"""
MONO Grooming panel, hair shells (D2, docs/plans/grooming_hair_shell_draw.md; mockup A of t185, the user's pick
2026-12-12): the view's part. `ui.GroomingUI` builds the section above LOCKS and calls `show_shells`; events go back
through `ui._fire` (the controller's `shells_panel.ShellsMixin` answers). No data is kept here.

  - SHELLS head: the caps label, "+ Cap" and "+ Sheet" (each enters the Shell tool, L2, for a quick start);
  - one row a shell, painted (as the lock tree, one background, a hairline under each row): the eye at the left edge
    (drawn in the viewport or not: view state), the kind's icon, the name (a twin arrow after it while Mirror X is
    on), the lock count and the layer readout in
    one right-hand column; a sheet made from another's line sits indented under it. A click picks the shell (again:
    unpicks), the eye toggles it, a double click or F2 renames it in place, Del deletes (the controller asks a second
    click), + / - step the picked shell's layer;
  - the right-click menu: Edit in the Shell tool, Rename, Duplicate, Mirror in X, Select its locks, Delete;
  - under the rows, the picked shell's strip (L2, section 6): the Mirror X chip, Make symmetric (a menu: left to
    right, right to left), Part (P), the grid ("4 rings, 10 points") and a hint line; then its Properties (label /
    value rows: grid, Mirror X, the picked point, off the scalp, its twin, part, locks).
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QHBoxLayout, QLineEdit, QMenu, QPushButton, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

from tools.fx.auto_material.ui import ACCENT, LINE, LUCIDE, TEXT_LABEL, TEXT_META, TEXT_PRIMARY
from tools.fx.grooming import ui_look as K

LUCIDE.update({
    "shell-cap": '<path d="M3 17a9 9 0 0 1 18 0"/><path d="M6 17a6 6 0 0 1 12 0"/>',
    "shell-sheet": '<path d="M4 4c4 2 12 2 16 0"/><path d="M4 4v14c4 2 12 2 16 0V4"/>',
    "copy": '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10'
            'c1.1 0 2 .9 2 2"/>',
    "flip-horizontal": '<path d="M8 3H5a2 2 0 0 0-2 2v14c0 1.1.9 2 2 2h3"/><path d="M16 3h3a2 2 0 0 1 2 2v14a2 2 0 0'
                       ' 1-2 2h-3"/><path d="M12 20v2"/><path d="M12 14v2"/><path d="M12 8v2"/><path d="M12 2v2"/>',
    "text-cursor-input": '<path d="M5 4h1a3 3 0 0 1 3 3 3 3 0 0 1 3-3h1"/><path d="M13 20h-1a3 3 0 0 1-3-3 3 3 0 0'
                         ' 1-3 3H5"/><path d="M5 16H4a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2h1"/><path d="M13 8h7a2 2 0 0 1 2'
                         ' 2v4a2 2 0 0 1-2 2h-7"/><path d="M9 7v10"/>',
})

KIND_ICON = {"cap": "shell-cap", "sheet": "shell-sheet"}
KIND_TIP = {"cap": "Cap: a dome over the scalp from its crown", "sheet": "Sheet: a surface hanging from a line"}
ADD_CAP_TIP = "Add a cap: click its crown on the scalp, then drag its points and rings where they go (the Shell tool)"
ADD_SHEET_TIP = "Add a sheet: drag across the scalp for its line, then down to where it ends (the Shell tool)"
TWIN = "\u21cb"          # the Mirror X mark on a row and the chip
MIRROR_TIP = "Mirror X: a point's twin across x = 0 moves the mirrored way (relative: an uneven shell stays uneven)"
SYMMETRIC_TIP = "Make symmetric: one side wins and the other becomes its mirror (one undo step)"
PART_TIP = "Part (P): the next drag along the scalp is this shell's part"
ROW_PX = 28
INDENT_PX = 16


def _ui():
    from tools.fx.grooming import ui   # ui imports this module at its top: import it late
    return ui


class _ShellList(QWidget):
    """The shell rows, painted: eye, kind icon, name, then "N locks" and the layer readout on the right."""

    def __init__(self, ui) -> None:
        super().__init__()
        self.ui = ui
        self.rows: list[dict] = []
        self._hover = -1
        self._edit: QLineEdit | None = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Shells")

    # ------------------------------------------------------------------ data
    def set_rows(self, rows: list[dict]) -> None:
        if rows == self.rows:
            return
        self.rows = [dict(r) for r in rows]
        self._hover = -1
        self.updateGeometry()
        self.setFixedHeight(self._row_h() * len(self.rows))
        self.update()

    def _row_h(self) -> int:
        return self.ui.z.px(ROW_PX)

    def sizeHint(self) -> QSize:
        return QSize(self.ui.z.px(200), self._row_h() * len(self.rows))

    def _at(self, y: int) -> int:
        i = int(y // max(1, self._row_h()))
        return i if 0 <= i < len(self.rows) else -1

    def _eye_rect(self, i: int) -> QRect:
        h = self._row_h()
        return QRect(0, i * h, self.ui.z.px(26), h)

    def picked(self) -> dict | None:
        return next((r for r in self.rows if r.get("picked")), None)

    # ------------------------------------------------------------------ paint
    def paintEvent(self, _event) -> None:   # pragma: no cover - drawn; tested through grabs
        U = _ui()
        z = self.ui.z
        p = QPainter(self)
        h = self._row_h()
        w = self.width()
        for i, r in enumerate(self.rows):
            top = i * h
            bg = U.PANE
            if r.get("picked"):
                bg = K.SELECTED_HOVER if i == self._hover else U.SELECTED
            elif i == self._hover:
                bg = "#1f1f25"
            p.fillRect(0, top, w, h, QColor(bg))
            p.fillRect(0, top + h - 1, w, 1, QColor(LINE))
            eye = K.eye_pixmap(r.get("shown", True), z.px(14), TEXT_LABEL if r.get("shown", True) else U.FAINT)
            er = self._eye_rect(i)
            p.drawPixmap(er.x() + (er.width() - z.px(14)) // 2, top + (h - z.px(14)) // 2, eye)
            x = er.right() + z.px(4) + r.get("indent", 0) * z.px(INDENT_PX)
            icon = K._crisp_icon(KIND_ICON.get(r.get("kind"), "shell-cap"), z.px(16),
                                 ACCENT if r.get("picked") else TEXT_LABEL)
            icon.paint(p, QRect(x, top + (h - z.px(16)) // 2, z.px(16), z.px(16)))
            x += z.px(22)
            right = f"{r.get('locks_text', '')}    {r.get('layer_text', '')}".strip()
            p.setFont(z.font("small"))
            fm = p.fontMetrics()
            rw = fm.horizontalAdvance(right) + z.px(8)
            p.setPen(QColor(TEXT_LABEL))
            p.drawText(QRect(w - rw, top, rw - z.px(8), h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       right)
            p.setFont(z.font("name" if r.get("picked") else "body"))
            fm = p.fontMetrics()
            twin = fm.horizontalAdvance(" " + TWIN) if r.get("mirror") else 0
            room = max(0, w - rw - x - z.px(8) - twin)
            p.setPen(QColor(TEXT_PRIMARY if r.get("shown", True) else TEXT_META))
            name = fm.elidedText(r.get("name", ""), Qt.TextElideMode.ElideRight, room)
            p.drawText(QRect(x, top, room, h), Qt.AlignmentFlag.AlignVCenter, name)
            if twin:
                p.setPen(QColor(TEXT_LABEL))
                p.drawText(QRect(x + fm.horizontalAdvance(name), top, twin, h), Qt.AlignmentFlag.AlignVCenter,
                           " " + TWIN)
        p.end()

    # ------------------------------------------------------------------ input
    def mouseMoveEvent(self, e) -> None:
        i = self._at(int(e.position().y()))
        if i != self._hover:
            self._hover = i
            r = self.rows[i] if i >= 0 else None
            tip = "" if r is None else f"{KIND_TIP.get(r['kind'], '')}\n{r['name']}: {r['locks_text']}"
            if r is not None and r.get("mirror"):
                tip += f"\nMirror X on ({TWIN})"
            if r is not None and r.get("picked") and getattr(self, "props_tip", ""):
                tip += "\n" + self.props_tip
            self.setToolTip(tip)
            self.update()

    def leaveEvent(self, _e) -> None:
        self._hover = -1
        self.update()

    def mousePressEvent(self, e) -> None:
        i = self._at(int(e.position().y()))
        if i < 0 or e.button() != Qt.MouseButton.LeftButton:
            return
        sid = self.rows[i]["id"]
        if self._eye_rect(i).contains(e.position().toPoint()):
            self.ui._fire("shell_eye", sid)
        else:
            self.ui._fire("shell_pick", sid)

    def mouseDoubleClickEvent(self, e) -> None:
        i = self._at(int(e.position().y()))
        if i >= 0 and not self._eye_rect(i).contains(e.position().toPoint()):
            self.rename(i)

    def keyPressEvent(self, e) -> None:
        r = self.picked()
        if r is None:
            return super().keyPressEvent(e)
        key = e.key()
        if key == Qt.Key.Key_F2:
            self.rename(self.rows.index(r))
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.ui._fire("shell_delete", r["id"])
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.ui._fire("shell_layer_step", r["id"], 1)
        elif key in (Qt.Key.Key_Minus, Qt.Key.Key_Underscore):
            self.ui._fire("shell_layer_step", r["id"], -1)
        else:
            return super().keyPressEvent(e)
        e.accept()

    def contextMenuEvent(self, e) -> None:
        i = self._at(e.pos().y())
        if i < 0:
            return
        r = self.rows[i]
        if not r.get("picked"):
            self.ui._fire("shell_pick", r["id"])
        z = self.ui.z
        m = QMenu(self)
        m.setObjectName("ShellMenu")
        sid = r["id"]

        def add(icon, text, event, *args, shortcut=""):
            a = m.addAction(K._crisp_icon(icon, z.px(16), TEXT_LABEL), text + (f"\t{shortcut}" if shortcut else ""))
            a.triggered.connect(lambda: self.ui._fire(event, *args) if event else self.rename(i))
            return a

        add("pencil", "Edit in the Shell tool", "shell_edit", sid)
        add("text-cursor-input", "Rename", None, shortcut="F2")
        add("copy", "Duplicate", "shell_duplicate", sid)
        add("flip-horizontal", "Mirror in X", "shell_mirror", sid)
        m.addSeparator()
        sel = add("pointer", f"Select its locks ({r.get('locks', 0)})", "shell_select_locks", sid)
        sel.setEnabled(bool(r.get("locks")))
        m.addSeparator()
        add("trash", "Delete", "shell_delete", sid, shortcut="Del")
        m.exec(e.globalPos())

    def rename(self, i: int) -> None:
        """Rename in place: a field over the row's name; Enter or clicking away keeps it, Esc puts the name back."""
        if not (0 <= i < len(self.rows)):
            return
        z = self.ui.z
        r = self.rows[i]
        h = self._row_h()
        x = self._eye_rect(i).right() + z.px(26) + r.get("indent", 0) * z.px(INDENT_PX)
        edit = _RenameEdit(r["name"], self)
        edit.setObjectName("ShellRename")
        edit.setGeometry(x, i * h + 2, max(z.px(80), self.width() // 2), h - 4)
        sid = r["id"]
        done = {"v": False}

        def finish(keep: bool) -> None:
            if done["v"]:
                return
            done["v"] = True
            text = edit.text().strip()
            edit.deleteLater()
            self._edit = None
            if keep and text and text != r["name"]:
                self.ui._fire("shell_rename", sid, text)

        edit.editingFinished.connect(lambda: finish(True))   # Enter, or clicking away (as Houdini's own rename)
        edit.cancel = lambda: finish(False)                   # Esc
        self._edit = edit
        edit.show()
        edit.selectAll()
        edit.setFocus()


class _RenameEdit(QLineEdit):
    cancel = None

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape and self.cancel is not None:
            self.cancel()
            e.accept()
            return
        super().keyPressEvent(e)


class _Strip(QWidget):
    """The picked shell's strip (section 6): Mirror X chip, Make symmetric, Part (P) on one row (they wrap to two
    under the width they need), the grid text and a hint line under them. Hidden while no shell is picked."""

    def __init__(self, ui) -> None:
        super().__init__()
        U = _ui()
        z = ui.z
        self.ui = ui
        self.sid: int | None = None
        self.setObjectName("ShellStrip")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, z.px(2), 0, z.px(2))
        lay.setSpacing(z.px(3))
        self.row = QHBoxLayout()
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(z.px(6))
        self.mirror = self._button(f"{TWIN} Mirror X", MIRROR_TIP, "Mirror X")
        self.mirror.setCheckable(True)
        self.mirror.clicked.connect(lambda on: self.sid is not None and ui._fire("shell_mirror_x", self.sid, bool(on)))
        self.symmetric = self._button("Make symmetric", SYMMETRIC_TIP, "Make symmetric", "flip-horizontal")
        menu = QMenu(self.symmetric)
        menu.setObjectName("ShellMenu")
        for side in ("left to right", "right to left"):
            act = menu.addAction(side[0].upper() + side[1:])
            act.triggered.connect(lambda _c=False, sd=side: self.sid is not None and
                                  ui._fire("shell_symmetric", self.sid, sd))
        self.symmetric.setMenu(menu)
        self.part = self._button("Part (P)", PART_TIP, "Part", "pencil")
        self.part.clicked.connect(lambda: self.sid is not None and ui._fire("shell_part", self.sid))
        for b in (self.mirror, self.symmetric, self.part):
            self.row.addWidget(b)
        self.row.addStretch(1)
        lay.addLayout(self.row)
        self.grid = U._label("", "small", TEXT_LABEL)
        self.grid.setWordWrap(True)
        lay.addWidget(self.grid)
        self.hint = U._label("", "small", TEXT_LABEL)
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        self.setVisible(False)

    def _button(self, text: str, tip: str, name: str, icon: str = "") -> QPushButton:
        z = self.ui.z
        b = QPushButton(text)
        b.setObjectName("ShellStripButton")
        if icon:
            b.setIcon(K._crisp_icon(icon, z.px(14), TEXT_LABEL))
        b.setToolTip(tip)
        b.setAccessibleName(name)
        b.setMinimumHeight(max(24, z.px(28)))   # the host's 28 px buttons (24 px the WCAG 2.5.8 floor)
        b.setStyleSheet(f"QPushButton#ShellStripButton {{ background: {K.BUTTON}; color: {TEXT_PRIMARY};"
                        f" border: {max(2, z.px(2))}px solid {LINE}; border-radius: {z.px(4)}px;"
                        f" padding: 0 {z.px(8)}px; }}"
                        f" QPushButton#ShellStripButton:hover {{ background: {K.BUTTON_HOVER}; }}"
                        f" QPushButton#ShellStripButton:pressed {{ background: {K.BUTTON_PRESSED}; }}"
                        f" QPushButton#ShellStripButton:checked {{ border-color: {ACCENT}; }}")
        return b

    def show_strip(self, strip: dict | None) -> None:
        self.setVisible(strip is not None)
        if strip is None:
            self.sid = None
            return
        self.sid = strip["id"]
        self.mirror.setChecked(bool(strip.get("mirror")))
        uneven = int(strip.get("uneven") or 0)
        self.mirror.setText(f"{TWIN} Mirror X" + (f", {uneven} uneven" if uneven else ""))
        self.symmetric.setEnabled(True)
        grid = strip.get("grid") or ""
        self.grid.setText(grid)
        self.grid.setVisible(bool(grid))
        self.hint.setText(strip.get("hint") or "")


def build_shells(ui) -> QWidget:
    """The SHELLS section (above LOCKS): head, rows, the picked cap's properties; with no shell a one-line hint stands in
    the rows. Off by default (Display > Shells, the user 2026-12-16), yet there while the node has a shell
    (`ui._fit_tree_top`); Tools > Add cap / Add sheet make the first one."""
    U = _ui()
    z = ui.z
    box = QWidget()
    box.setObjectName("ShellsSection")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, z.px(8), 0)
    lay.setSpacing(z.px(4))
    head = QHBoxLayout()
    head.setContentsMargins(0, 0, 0, 0)
    head.setSpacing(z.px(4))
    head.addWidget(U._label("SHELLS", "caps"))
    head.addStretch(1)
    cap = QToolButton()
    cap.setText("Cap")
    cap.setObjectName("ShellAddCap")
    cap.setIcon(K._crisp_icon("plus", z.px(14), ACCENT))
    cap.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    cap.setAutoRaise(True)
    cap.setToolTip(ADD_CAP_TIP)
    cap.setAccessibleName("Add a cap")
    cap.clicked.connect(lambda: ui._fire("shell_add_cap"))
    sheet = QToolButton()
    sheet.setText("Sheet")
    sheet.setObjectName("ShellAddSheet")
    sheet.setIcon(K._crisp_icon("plus", z.px(14), ACCENT))
    sheet.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    sheet.setAutoRaise(True)
    sheet.setToolTip(ADD_SHEET_TIP)
    sheet.clicked.connect(lambda: ui._fire("shell_add_sheet"))
    sheet.setAccessibleName("Add a sheet")
    for b in (cap, sheet):   # TEXT_PRIMARY, the "+" in the accent: ACCENT text on the hover fill is under 4.5:1
        b.setStyleSheet(f"QToolButton {{ color: {TEXT_PRIMARY}; border: none; padding: 0 {z.px(2)}px; }}"
                        f" QToolButton:disabled {{ color: {TEXT_META}; }}"
                        f" QToolButton:hover {{ background: {K.FLAT_HOVER}; }}")
        b.setMinimumHeight(max(24, z.px(28)))   # a 24 px target at least (WCAG 2.5.8)
        head.addWidget(b)
    lay.addLayout(head)
    rows = _ShellList(ui)
    lay.addWidget(rows)
    hint = U._label("No shell yet: + Cap, then click the crown on the scalp; + Sheet, then drag its line", "small",
                    TEXT_LABEL)
    hint.setWordWrap(True)
    lay.addWidget(hint)
    strip = _Strip(ui)
    lay.addWidget(strip)
    props = K._Props(z)
    lay.addWidget(props)
    lay.addSpacing(z.px(6))
    lay.addWidget(U._line())   # the shells end here; LOCKS starts under the line
    ui._shell_rows, ui._shell_hint, ui._shell_props, ui._shell_add = rows, hint, props, (cap, sheet)
    ui._shell_strip, ui._shells_box = strip, box
    return box


def show_shells(ui, rows: list[dict], props: list[tuple[str, str]] | None = None, strip: dict | None = None) -> None:
    """Rows from `cap_tool.shell_rows`, the picked shell's properties (`loft_tool.loft_properties`, a seeded cap's
    `cap_tool.cap_properties`) and its strip (`shells_panel.shell_strip`, None: nothing picked)."""
    if not hasattr(ui, "_shell_rows"):
        return
    ui._shell_rows.set_rows(rows)
    ui._shell_last_strip = strip
    ui._shell_strip.show_strip(strip)
    ui._shell_rows.setVisible(bool(rows))
    ui._shell_hint.setVisible(not rows)
    # narrow, the tree keeps the room: the picked cap's keys are in its row's tooltip and the Cap tool's HUD
    narrow = bool(getattr(ui, "_narrow", False))
    ui._shell_last_props = props
    ui._shell_props.set_rows([] if narrow else [list(r) for r in (props or [])])
    ui._shell_rows.props_tip = "\n".join(f"{k}: {v}" for k, v in (props or []))
    if ui._shells_box.isHidden() != (not (ui._shells_on or rows)):     # the first shell came, the last one went
        ui._fit_tree_top()


def relayout(ui) -> None:
    """The window crossed NARROW_PX: show the rows again with what they last had."""
    if hasattr(ui, "_shell_rows"):
        show_shells(ui, ui._shell_rows.rows, getattr(ui, "_shell_last_props", None),
                    getattr(ui, "_shell_last_strip", None))


def set_cap_on(ui, on: bool) -> None:
    """The Shell tool in hand making a cap: "+ Cap" draws as pressed."""
    if hasattr(ui, "_shell_add"):
        cap = ui._shell_add[0]
        cap.setCheckable(True)
        cap.setChecked(bool(on))
