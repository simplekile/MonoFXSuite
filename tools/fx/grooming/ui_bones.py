"""
MONO Grooming panel, the hair rig's bones (v0.4 W3): the view's part. `ui.GroomingUI` calls these; they build Qt
widgets and fire events back through `ui._fire` (the controller's `bones.BonesMixin` answers). No data is kept here.

Design gate (t141, the user's pick "A", 2026-12-07; `sandbox/.../tests/t141_w3/mockups/index.html`):
  - Bones is a 28 px icon toggle beside Isolate and X-ray (accent when on), also Display > Bones. View only.
  - Publish while the chains change swaps the action bar's row for a strip on the tinted strip colour: "Bones in
    v004", the counts in words (new, renamed, gone, frozen), warn lines (amber icon + text), Show (filters the tree
    to those locks, a word on each row), Back, Publish v004 (the one accent while the strip shows). Esc or Back gives
    the bar back. Narrow, the buttons go under the counts.
  - Rename bones (a lock row's menu): its warning sits on the action bar with its own Rename bones button (the
    second click); Esc takes it away.
  - Properties: "Bones 6, frozen at v003" in Details (the controller's).
  - W8 F1: when the scene must take the last publish's bone names first, the strip's accent button is "Use v001's
    bone names" in Publish's place, and the line above says which chains have no lock here.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from tools.fx.auto_material.ui import LUCIDE, TEXT_LABEL, TEXT_PRIMARY, _lucide_icon, _lucide_pixmap
from tools.fx.grooming import bones as B

LUCIDE.setdefault("bone", '<path d="M17 10c.7-.7 1.69 0 2.5 0a2.5 2.5 0 1 0 0-5 .5.5 0 0 1-.5-.5 2.5 2.5 0 1 0-5 0'
                          'c0 .81.7 1.8 0 2.5l-7 7c-.7.7-1.69 0-2.5 0a2.5 2.5 0 0 0 0 5c.28 0 .5.22.5.5a2.5 2.5 0 1 0 5 0'
                          'c0-.81-.7-1.8 0-2.5Z"/>')
LUCIDE.setdefault("list-filter", '<path d="M3 6h18"/><path d="M7 12h10"/><path d="M10 18h4"/>')
LUCIDE.setdefault("arrow-left", '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>')
LUCIDE.setdefault("pencil", '<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 '
                            '4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/>')

TOGGLE_TIP = ("Bones: draw the chains the next publish would export (joints as small spheres, bones in the lock's "
              "colour, gone chains grey). View only; Display › Bones too")
FILTER_WORD = "bones"   # the tree filter's word while Show is on


def _ui():
    from tools.fx.grooming import ui as U   # ui imports this module at its top: import it late
    return U


def sheet(z) -> str:
    from tools.fx.grooming import ui_spine as SP
    return f"QWidget#BonesStrip {{ background: {SP.STRIP_BG}; }}\n"


def count_color(state: str) -> str:
    """A count's word colour: new as the panel's other "new", gone amber, the rest plain (the word says it)."""
    U = _ui()
    return {"new": U.STATUS_TEXT["new"], "gone": U.WARN, "renamed": TEXT_PRIMARY}.get(state, TEXT_LABEL)


def status_parts(row: dict) -> list[tuple[str, str]]:
    """The status column's word on a lock row while Show is on."""
    state = row.get("bones")
    return [(B.ROW_WORDS[state], count_color(state))] if state in B.ROW_WORDS else []


# ---------------------------------------------------------------------------
# The toggle

def build_toggle(ui, toggles) -> None:
    btn = ui._icon_button("bone", TOGGLE_TIP, checkable=True)
    btn.clicked.connect(lambda on: ui._fire("toggle_bones", bool(on)))
    toggles.addWidget(btn)
    ui._bones_toggle = btn


def set_bones_on(ui, on: bool) -> None:
    btn = getattr(ui, "_bones_toggle", None)
    if btn is None:
        return
    btn.setChecked(bool(on))
    U = _ui()
    ui._recolor_icon(btn, U.ACCENT if on else TEXT_LABEL)


def menu_action(ui, m, act) -> None:
    """Display › Bones (ui_menubar's `_act`)."""
    btn = getattr(ui, "_bones_toggle", None)
    act(m, "Bones", fn=lambda on: ui._fire("toggle_bones", bool(on)), checkable=True,
        checked=bool(btn is not None and btn.isChecked()), tip=TOGGLE_TIP.split(": ", 1)[1])


# ---------------------------------------------------------------------------
# The review strip and Rename bones' warning (in the action bar)

def build_strip(ui, outer) -> None:
    U = _ui()
    z = ui.z
    # Rename bones' warning: a line of its own with its second click
    warn = QWidget()
    wl = QHBoxLayout(warn)
    wl.setContentsMargins(0, 0, 0, 0)
    wl.setSpacing(8)
    icon = QLabel()
    wl.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
    label = U._label("", "meta", U.WARN)
    label.setWordWrap(True)
    wl.addWidget(label, stretch=1)
    again = QToolButton()
    again.setText("  Rename bones")
    again.setProperty("flat", True)
    again.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    ui._icon(again, "pencil", U.WARN, 15)
    again.setToolTip("Rename the bones of these locks now (one undo step); Esc leaves them as they are")
    again.clicked.connect(lambda: ui._fire("rename_bones_again"))
    wl.addWidget(again, alignment=Qt.AlignmentFlag.AlignTop)
    warn.setVisible(False)
    outer.addWidget(warn)
    ui._bones_warn, ui._bones_warn_icon, ui._bones_warn_label = warn, icon, label

    strip = QWidget()
    strip.setObjectName("BonesStrip")
    strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    sl = QVBoxLayout(strip)
    sl.setContentsMargins(z.px(10), z.px(8), z.px(10), z.px(8))
    sl.setSpacing(z.px(6))
    head = QBoxLayout(QBoxLayout.Direction.LeftToRight)
    head.setSpacing(z.px(10))
    words = QHBoxLayout()
    words.setSpacing(z.px(10))
    title = U._label("Bones", "name", TEXT_PRIMARY)
    words.addWidget(title)
    counts = QHBoxLayout()
    counts.setSpacing(z.px(10))
    words.addLayout(counts)
    words.addStretch(1)
    head.addLayout(words, 1)
    buttons = QHBoxLayout()
    buttons.setSpacing(z.px(8))
    show = QToolButton()
    show.setText("  Show")
    show.setProperty("flat", True)
    show.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    ui._icon(show, "list-filter", TEXT_LABEL, 15)
    show.setToolTip("Show these locks alone in the tree, each with what happens to its chain")
    show.clicked.connect(lambda: ui._fire("bones_show"))
    back = QToolButton()
    back.setText("  Back")
    back.setProperty("flat", True)
    back.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    ui._icon(back, "arrow-left", TEXT_LABEL, 15)
    back.setToolTip("Back to the groom without publishing (Esc)")
    back.clicked.connect(lambda: ui._fire("bones_back"))
    publish = QPushButton("  Publish")
    publish.setObjectName("Publish")
    ui._icon(publish, "upload", "#ffffff")
    publish.setCursor(Qt.CursorShape.PointingHandCursor)
    publish.setToolTip("Publish with these chains: new ones get their names now, frozen ones keep theirs")
    publish.clicked.connect(lambda: ui._fire("publish", ui._version_edit.text()))
    # W8 F1: the scene has no copy of the published bone names and Publish cannot take them by itself
    adopt = QPushButton("  Use bone names")
    adopt.setObjectName("Publish")
    ui._icon(adopt, "bone", "#ffffff")
    adopt.setCursor(Qt.CursorShape.PointingHandCursor)
    adopt.setToolTip("Take the last publish's bone names into this scene (one undo step): the chains it finds keep "
                     "their names, the others go at the next publish")
    adopt.clicked.connect(lambda: ui._fire("bones_adopt", ui._version_edit.text()))
    adopt.setVisible(False)
    buttons.addStretch(1)
    for b in (show, back, publish, adopt):
        buttons.addWidget(b)
    head.addLayout(buttons)
    sl.addLayout(head)
    lines = QVBoxLayout()
    lines.setSpacing(z.px(4))
    sl.addLayout(lines)
    strip.setVisible(False)
    outer.addWidget(strip)
    ui._bones_strip = strip
    ui._bones_parts = {"title": title, "counts": counts, "lines": lines, "head": head, "show": show,
                       "back": back, "publish": publish, "adopt": adopt}
    ui._bones_hid = []


def _clear(lay) -> None:
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


def relayout(ui) -> None:
    """Narrow: the strip's buttons under the counts."""
    parts = getattr(ui, "_bones_parts", None)
    if parts is None:
        return
    parts["head"].setDirection(QBoxLayout.Direction.TopToBottom if ui._narrow else QBoxLayout.Direction.LeftToRight)


def show_review(ui, view: dict | None) -> None:
    """The strip in the action bar's place, or (None) the bar again."""
    U = _ui()
    z = ui.z
    parts = ui._bones_parts
    bar_widgets = [ui._detect_btn, ui._split_btn, ui._stale, ui._version_edit, ui._publish_btn, ui._warning]
    if view is None:
        for w in ui._bones_hid:
            w.setVisible(True)
        ui._bones_hid = []
        ui._bones_strip.setVisible(False)
        return
    if not ui._bones_hid:
        ui._bones_hid = [w for w in bar_widgets if w.isVisibleTo(ui)]
        for w in ui._bones_hid:
            w.setVisible(False)
    parts["title"].setText(view.get("title") or "Bones")
    _clear(parts["counts"])
    for text, state in view.get("counts") or ():
        label = U._label(text, "meta", count_color(state))
        parts["counts"].addWidget(label)
    _clear(parts["lines"])
    for line in view.get("warnings") or ():
        row = QHBoxLayout()
        row.setSpacing(z.px(8))
        icon = QLabel()
        icon.setPixmap(_lucide_pixmap("triangle-alert", z.px(15), U.WARN))
        row.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
        label = U._label(line, "meta", U.WARN)
        label.setWordWrap(True)
        row.addWidget(label, 1)
        parts["lines"].addLayout(row)
    version = ui._version_edit.text().strip()
    parts["publish"].setText(f"  Publish {version}" if version else "  Publish")
    adopt = view.get("adopt") or ""
    parts["adopt"].setText(f"  {B.adopt_label(adopt)}" if adopt else "  Use bone names")
    parts["adopt"].setVisible(bool(adopt))
    parts["publish"].setVisible(not adopt)      # one accent: the step that comes first
    parts["show"].setVisible(bool(view.get("states")))
    relayout(ui)
    ui._bones_strip.setVisible(True)


def review_shown(ui) -> bool:
    strip = getattr(ui, "_bones_strip", None)
    return bool(strip is not None and strip.isVisibleTo(ui))


def set_bones_warning(ui, text: str) -> None:
    U = _ui()
    ui._bones_warn_label.setText(text)
    if text:
        ui._bones_warn_icon.setPixmap(_lucide_pixmap("triangle-alert", ui.z.px(16), U.WARN))
    ui._bones_warn.setVisible(bool(text))


def bones_warning(ui) -> str:
    return ui._bones_warn_label.text() if ui._bones_warn.isVisibleTo(ui) else ""


def filter_bones(ui, on: bool) -> None:
    """Show: the tree's filter takes the word `bones` (the rows whose chain changes); Back clears it."""
    f = ui._filter
    if on:
        f.setText(FILTER_WORD)
    elif f.text().strip().lower() == FILTER_WORD:
        f.clear()


# ---------------------------------------------------------------------------
# The lock row's menu

def row_menu(ui, row: dict, menu, ids) -> None:
    act = menu.addAction(_lucide_icon("pencil", ui.z.px(15)), "Rename bones")
    act.setToolTip("Bone names from the lock's name and side now, at the next publish. Breaks anim keyed on the old "
                   "names: the first click warns, the second renames")
    act.triggered.connect(lambda: ui._fire("rename_bones", list(ids)))


__all__ = ["FILTER_WORD", "TOGGLE_TIP", "bones_warning", "build_strip", "build_toggle", "count_color",
           "filter_bones", "menu_action", "relayout", "review_shown", "row_menu", "set_bones_on",
           "set_bones_warning", "sheet", "show_review", "status_parts"]
