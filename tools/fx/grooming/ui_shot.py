"""
MONO Grooming panel, the Shot page (v0.4 F5 / F6): the view's part. `ui.GroomingUI` calls these; `shot_page.py`
(no Qt) answers the events and says what to show.

Design gate (the user's pick "B", 2026-12-16; three mockups, the other two: a Shot menu on the Groom page, a window of
its own):
  - Two pages, Groom | Shot, on a bar of their own over everything, so the switch never moves. Groom is the panel as
    it was. On Shot the bar's right side holds the shot (a menu of the project's) and Read again.
  - The shot's characters with a groom, a row each (a clone has its own): groom, anim and cache version, the state in a
    word and a colour. Several rows at once. Colour only for what needs work.
  - Beside it what the clicked row is: versions, the locks that stay at rest, the scalp, what the cache writes, with
    "Show them in Groom". Narrow: under the list, and a row's versions go on a second line.
  - Under it one line of what the selection needs and how long, Frames, and the one accent: "Build and cache 2".
    While it runs the same place shows the character, the frame, the time left and Cancel (Esc too); nothing else in
    Houdini takes a click then (`_RunGuard`): a run changes the frame and cooks.
  - What the check finds goes to the row and the result line, never a box to close: a second click goes on.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QBoxLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
                               QSplitter, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from tools.fx.auto_material.logic import STATUS_NEW, STATUS_OK
from tools.fx.auto_material.ui import LUCIDE, STATUS_COLORS, _lucide_pixmap
from tools.fx.grooming import theme_tokens as TT, ui_look as K

LUCIDE.setdefault("scan-eye", '<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/>'
                              '<path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/>'
                              '<circle cx="12" cy="12" r="1"/><path d="M18.944 12.33a1 1 0 0 0 0-.66 7.5 7.5 0 0 0'
                              '-13.888 0 1 1 0 0 0 0 .66 7.5 7.5 0 0 0 13.888 0"/>')
LUCIDE.setdefault("hammer", '<path d="m15 12-8.373 8.373a1 1 0 1 1-3-3L12 9"/><path d="m18 15 4-4"/><path d="m21.5 '
                            '11.5-1.914-1.914A2 2 0 0 1 19 8.172V7l-2.26-2.26a6 6 0 0 0-4.202-1.756L9 2.96l.92.82A6.18 '
                            '6.18 0 0 1 12 8.4V10l2 2h1.172a2 2 0 0 1 1.414.586L18.5 14.5"/>')
LUCIDE.setdefault("arrow-right", '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>')
LUCIDE.setdefault("film", '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M7 3v18"/><path d="M3 7.5h4"/>'
                          '<path d="M3 12h18"/><path d="M3 16.5h4"/><path d="M17 3v18"/><path d="M17 7.5h4"/>'
                          '<path d="M17 16.5h4"/>')

PAGES = (("groom", "Groom", "The groom of one node: its locks, skin, effects and Publish"),
         ("shot", "Shot", "The grooms of a shot: bring each character's published groom onto its anim and cache it"))
VERSIONS = (("groom", "Groom"), ("anim", "Anim"), ("cache", "Cache"))
READ_POLL_MS = 30
RESULT_LINES = 3            # characters a run's result names one by one; the list marks them all
FOCUS_READ_S = 3.0          # coming back to the window reads the project again, at most this often
# The Groom page's events the Shot page lets through: its keys (L, B, X, Del ...) must not work on a groom not shown
PASS_EVENTS = {"poll", "refresh", "shown", "hidden", "undo", "redo", "help", "dock", "set_follow"}
ROLE = Qt.ItemDataRole.UserRole + 1
_READER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="monofx_groom_shot")


def _ui():
    from tools.fx.grooming import ui as U   # ui imports this module at its top: import it late
    return U


def tone(key: str) -> str:
    """A state's text colour (the word beside it says the same)."""
    U = _ui()
    return {"ok": STATUS_COLORS[STATUS_OK], "new": STATUS_COLORS[STATUS_NEW], "warn": U.WARN,
            "error": U.TEXT_ERROR}.get(key, U.TEXT_LABEL)


def _light(color: str) -> float:
    def part(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    c = QColor(color)
    return 0.2126 * part(c.redF()) + 0.7152 * part(c.greenF()) + 0.0722 * part(c.blueF())


BLUE, BLUE_HOVER = "#222c47", "#273352"     # a selected row on a dark theme (the user's pick A, 2026-12-16)


def selected_back(hover: bool) -> str:
    """A selected row's colour: the tool's blue, not Houdini's highlight, which is amber as "have a look" is and hid
    every state's colour. On a light theme the same blue over its pane."""
    pane = _ui().PANE
    if _light(pane) < 0.18:
        return BLUE_HOVER if hover else BLUE
    return TT.mix(pane, "#5b8cff", 0.32 if hover else 0.24)


def readable(color: str, back: str) -> str:
    """`color`, or the plain text colour where it does not stand out on `back` (a light theme). The word itself says
    the state."""
    a, b = sorted((_light(color), _light(back)))
    return color if (b + 0.05) / (a + 0.05) >= 4.5 else _ui().TEXT_PRIMARY


def sheet(z) -> str:
    U = _ui()
    p = z.px
    return f"""
    QWidget#PageBar, QWidget#ShotBar, QWidget#ShotHead {{ background: {U.PANE}; }}
    QWidget#ShotPage, QWidget#ShotInfo {{ background: {U.BG_APP}; }}
    {U.ROOT} QListWidget#ShotList {{ background: {U.PANE}; border: none; outline: none; }}
    QProgressBar#ShotProgress {{ background: {U.BG_RAISED}; border: none; border-radius: {p(2)}px; }}
    QProgressBar#ShotProgress::chunk {{ background: {U.ACCENT}; border-radius: {p(2)}px; }}
    QWidget#ShotPage QPushButton#Publish:disabled {{ background: {K.BUTTON_DISABLED}; color: {U.TEXT_META}; }}
    QToolButton#ShotAct {{ padding: {p(3)}px {p(10)}px; }}
"""


# ---------------------------------------------------------------------------
# The list

def columns(z, width: int, rows: list) -> dict[str, tuple[int, int]]:
    """{column: (left, width)} of a wide row: the state takes its widest word, the name what the rest leaves."""
    fm = QFontMetrics(z.font("small"))
    pad = z.px(12)
    words = [r["state"][0] for r in rows] + ["State"]
    state = max(fm.horizontalAdvance(w) for w in words) + z.px(22) + pad
    each = max(fm.horizontalAdvance(w) for w in ("v0000", "Groom", "Cache")) + pad
    name = max(width - state - each * len(VERSIONS), z.px(60))
    out, x = {"name": (0, name)}, name
    for key, _label in VERSIONS:
        out[key] = (x, each)
        x += each
    out["state"] = (x, state)
    return out


class _Head(QWidget):
    """The column names, painted with the rows' own columns."""

    def __init__(self, ui, page: "ShotPage") -> None:
        super().__init__()
        self.ui, self.page = ui, page
        self.setObjectName("ShotHead")

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, self.ui.z.px(26))

    def paintEvent(self, _event) -> None:  # noqa: N802
        U, z = _ui(), self.ui.z
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(U.PANE))
        p.setFont(z.font("small"))
        p.setPen(QColor(U.TEXT_LABEL))
        cols = columns(z, self.page.list.viewport().width(), self.page.rows)
        for key, label in (("name", "Character"), *VERSIONS, ("state", "State")):
            x, w = cols[key]
            p.drawText(QRect(x + z.px(12 if key == "name" else 0), 0, w, self.height()),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), label)
        p.fillRect(QRect(0, self.height() - 1, self.width(), 1), QColor(U.SEPARATOR))
        p.end()


class _RowPainter(QStyledItemDelegate):
    """A row: opaque colours (Houdini's style paints item views grey), its text elided to its cell, a line under it."""

    def __init__(self, page: "ShotPage") -> None:
        super().__init__(page.list)
        self.page = page

    def sizeHint(self, _option, _index) -> QSize:  # noqa: N802
        return QSize(0, self.page.ui.z.px(52 if self.page.narrow else 34))

    def back(self, selected: bool, hover: bool) -> str:
        U = _ui()
        return selected_back(hover) if selected else (U.BG_HOVER if hover else U.PANE)

    def paint(self, p, option, index) -> None:
        U, page, z = _ui(), self.page, self.page.ui.z
        row = index.data(ROLE) or {}
        r = option.rect
        selected = page.list.selectionModel().isSelected(index)
        hover = page.list.hovered == index.row()
        back = self.back(selected, hover)
        p.fillRect(r, QColor(back))
        p.fillRect(QRect(r.left(), r.bottom(), r.width(), 1), QColor(U.ROW_LINE))
        if page.list.hasFocus() and page.list.currentRow() == index.row() and len(page.rows) > 1:
            p.fillRect(QRect(r.left(), r.top(), z.px(3), r.height() - 1), QColor(U.ACCENT))     # the keyboard's row
        left = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        def text(box: QRect, words: str, role: str, color: str) -> None:
            font = z.font(role)
            p.setFont(font)
            p.setPen(QColor(readable(color, back)))
            p.drawText(box, left, QFontMetrics(font).elidedText(words, Qt.TextElideMode.ElideMiddle, box.width()))

        pad, word, color = z.px(12), row["state"][0], tone(row["state"][1])
        mark = z.px(14) + z.px(5) if row["mark"] else 0

        def state(box: QRect) -> None:
            if mark:
                pix = _lucide_pixmap("triangle-alert", z.px(14),
                                     readable(tone("error" if row["state"][1] == "error" else "warn"), back))
                p.drawPixmap(QRect(box.left(), box.center().y() - z.px(7) + 1, z.px(14), z.px(14)), pix)
            text(box.adjusted(mark, 0, 0, 0), word, "small", color)

        if page.narrow:
            need = QFontMetrics(z.font("small")).horizontalAdvance(word) + z.px(4) + mark
            top = QRect(r.left() + pad, r.top() + z.px(5), r.width() - 2 * pad, z.px(22))
            text(top.adjusted(0, 0, -need - pad, 0), row["name"], "body", U.TEXT_PRIMARY)
            state(QRect(top.right() - need + 1, top.top(), need, top.height()))
            under = QRect(top.left(), top.bottom(), top.width(), z.px(18))
            text(under, ", ".join(f"{key} {row[key]}" for key, _l in VERSIONS), "small", U.TEXT_LABEL)
            return
        cols = columns(z, r.width(), page.rows)
        x, w = cols["name"]
        text(QRect(r.left() + x + pad, r.top(), w - pad - z.px(8), r.height()), row["name"], "body", U.TEXT_PRIMARY)
        for key, _label in VERSIONS:
            x, w = cols[key]
            shade = U.WARN if key in row["late"] else U.TEXT_LABEL if row[key] == "none" else U.TEXT_PRIMARY
            text(QRect(r.left() + x, r.top(), w - z.px(4), r.height()), row[key], "small", shade)
        x, w = cols["state"]
        state(QRect(r.left() + x, r.top(), w - z.px(4), r.height()))


class _List(QListWidget):
    """The characters; several at once (Ctrl, Shift), the keyboard's arrows, Ctrl+A."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("ShotList")
        self.setAccessibleName("Characters of the shot")
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.hovered = -1

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._hover(self.indexAt(event.position().toPoint()).row())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover(-1)
        super().leaveEvent(event)

    def _hover(self, row: int) -> None:
        if row != self.hovered:
            self.hovered = row
            self.viewport().update()


# ---------------------------------------------------------------------------
# The page

class ShotPage(QWidget):
    def __init__(self, ui) -> None:
        super().__init__()
        U, z = _ui(), ui.z
        self.ui, self.rows, self.narrow, self._filling = ui, [], False, False
        self._info: dict | None = None
        self._said = ("", "")
        self._stopped, self._guard, self._read_at = False, None, 0.0
        QApplication.instance().applicationStateChanged.connect(self._came_back)
        self._ready = False             # something was read: an empty list says why, not "Reading"
        self.setObjectName("ShotPage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # the list, or why it is empty
        left = QWidget()
        left.setObjectName("ShotHead")
        left.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        self.list = _List()
        self.list.setItemDelegate(_RowPainter(self))
        self.list.itemSelectionChanged.connect(self._picked)
        self.list.currentRowChanged.connect(lambda _r: self._picked())
        self.head = _Head(ui, self)
        self.head.setFixedHeight(z.px(26))
        ll.addWidget(self.head)
        ll.addWidget(self.list, 1)
        self.empty = U._label("", "meta")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.empty.setMargin(z.px(16))
        ll.addWidget(self.empty, 1)
        self.without = U._label("", "small")
        self.without.setWordWrap(True)
        self.without.setMargin(z.px(12))
        ll.addWidget(self.without)

        # the clicked row
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        info = QWidget()
        info.setObjectName("ShotInfo")
        info.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        il = QVBoxLayout(info)
        il.setContentsMargins(z.px(16), z.px(12), z.px(14), z.px(12))
        il.setSpacing(z.px(8))
        self.title = U._label("", "title")
        self.title.setWordWrap(True)
        self.told = U._label("", "small")
        self.told.setWordWrap(True)
        self.props = K._Props(z)
        il.addWidget(self.title)
        il.addWidget(self.told)
        il.addWidget(self.props)
        self.notes = QWidget()
        self.notes_lay = QVBoxLayout(self.notes)
        self.notes_lay.setContentsMargins(0, z.px(4), 0, 0)
        self.notes_lay.setSpacing(z.px(6))
        il.addWidget(self.notes)
        self.open_btn = self._act("Open in Groom", "arrow-right", "This character's node on the Groom page; its locks "
                                  "at rest selected", "shot_open")
        self.check_btn = self._act("Check every frame", "scan-eye", "Cook every frame's follow (no hair): which locks "
                                   "stay at rest, where the scalp is lost", "shot_check")
        self.acts = U._WrapRow([self.open_btn, self.check_btn], z.px(8))
        il.addWidget(self.acts)
        il.addStretch(1)
        self.info = info
        self.scroll.setWidget(info)

        self.body = QSplitter(Qt.Orientation.Horizontal)
        self.body.setHandleWidth(1)
        self.body.setChildrenCollapsible(False)
        self.body.addWidget(left)
        self.body.addWidget(self.scroll)
        self.body.setStretchFactor(0, 3)
        self.body.setStretchFactor(1, 2)
        outer.addWidget(self.body, 1)
        outer.addWidget(U._line())
        outer.addWidget(self._build_bar())
        self.show_selection({"inspector": None, "count": 0, "summary": "", "primary": "Cache", "can_run": False,
                             "armed": False, "only": "", "frames": None})

    def _act(self, text: str, icon: str, tip: str, event: str) -> QToolButton:
        U = _ui()
        b = QToolButton()
        b.setObjectName("ShotAct")
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setText(f" {text}")
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setMinimumHeight(max(24, self.ui.z.px(28)))
        self.ui._icon(b, icon, U.TEXT_LABEL, 15)
        b.clicked.connect(lambda: self.ui._fire(event))
        return b

    def _build_bar(self) -> QWidget:
        U, z = _ui(), self.ui.z
        bar = QWidget()
        bar.setObjectName("ShotBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(14, 8, 14, 10)
        outer.setSpacing(8)
        # a run: who and which frame, how much is left, the bar
        self.run = QWidget()
        rl = QVBoxLayout(self.run)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(z.px(6))
        line = QHBoxLayout()
        line.setSpacing(z.px(10))
        self.run_text = U._label("", "meta", U.TEXT_PRIMARY)
        self.run_text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        line.addWidget(self.run_text, 1)
        rl.addLayout(line)
        self.run_bar = QProgressBar()
        self.run_bar.setObjectName("ShotProgress")
        self.run_bar.setRange(0, 1000)
        self.run_bar.setTextVisible(False)
        self.run_bar.setFixedHeight(z.px(6))
        self.run_bar.setAccessibleName("Progress")
        rl.addWidget(self.run_bar)
        self.run.setVisible(False)
        outer.addWidget(self.run)
        self.message = U._ResultLabel()
        self.message.setProperty("role", "meta")
        self.message.setWordWrap(True)
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.message.on_width = self._fit_message
        self.message.setVisible(False)
        outer.addWidget(self.message)
        self.results = QWidget()        # a run's result: a line a character that needs something, one for the rest
        self.results_lay = QVBoxLayout(self.results)
        self.results_lay.setContentsMargins(0, 0, 0, 0)
        self.results_lay.setSpacing(z.px(6))
        self.results.setVisible(False)
        outer.addWidget(self.results)

        self.bar_lay = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.bar_lay.setSpacing(8)
        self.summary = U._label("", "meta")
        self.summary.setWordWrap(True)
        self.summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.bar_lay.addWidget(self.summary, 1)
        right = QHBoxLayout()
        right.setSpacing(8)
        self.frames = QWidget()
        fl = QHBoxLayout(self.frames)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(6)
        tip = "The frames to cache: the anim's own unless you type others. Empty both for the anim's"
        label = U._label("Frames", "small")
        label.setToolTip(tip)
        fl.addWidget(label)
        self.first, self.last = QLineEdit(), QLineEdit()
        for field, spoken in ((self.first, "First frame"), (self.last, "Last frame")):
            field.setAccessibleName(spoken)
            field.setPlaceholderText(spoken.split()[0])
            field.setToolTip(tip)
            field.setAlignment(Qt.AlignmentFlag.AlignRight)
            field.editingFinished.connect(self._frames_typed)
        fl.addWidget(self.first)
        fl.addWidget(U._label("to", "small"))
        fl.addWidget(self.last)
        fl.addStretch(1)
        self.bar_lay.addWidget(self.frames)     # narrow: a line of its own, over the buttons
        right.addStretch(1)
        self.only = self._act("Build only", "hammer", "Bring the published grooms onto the anim and stop there, to look "
                              "at them before the cache", "shot_build")
        right.addWidget(self.only)
        self.primary = QPushButton("  Cache")
        self.primary.setObjectName("Publish")
        self.ui._icon(self.primary, "film", "#ffffff")
        self.primary.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary.clicked.connect(lambda: self.ui._fire("shot_run"))
        right.addWidget(self.primary)
        self.cancel = QPushButton("  Cancel")
        self.ui._icon(self.cancel, "x", U.TEXT_LABEL)
        self.cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel.setToolTip("Stop (Esc): the character it is at leaves nothing, the caches finished before it stay")
        self.cancel.clicked.connect(self.stop)
        self.cancel.setVisible(False)
        right.addWidget(self.cancel)
        self.bar_lay.addLayout(right)
        outer.addLayout(self.bar_lay)
        return bar

    # -- what the controller shows ------------------------------------------
    def show_rows(self, data: dict) -> None:
        self._ready = True
        self.rows = data["rows"]
        self._filling = True
        try:
            at = self.list.verticalScrollBar().value()
            self.list.clear()
            for row in self.rows:
                item = QListWidgetItem(f"{row['name']}, {row['state'][0]}")     # read by a screen reader, not drawn
                item.setData(ROLE, row)
                item.setToolTip(f"{row['name']}: {row['help']}")
                self.list.addItem(item)
                if row["name"] == data["current"]:
                    self.list.setCurrentItem(item)
            for i, row in enumerate(self.rows):
                self.list.item(i).setSelected(row["name"] in data["selected"])
            self.list.verticalScrollBar().setValue(at)
        finally:
            self._filling = False
        self.empty.setText(data["problem"])
        self.without.setText("No published groom: " + ", ".join(data["without"]) if data["without"] else "")
        self._show_state()

    def _show_state(self) -> None:
        there = bool(self.rows)
        if not self._ready:
            self.empty.setText("Reading the shot…")
        self.list.setVisible(there)
        self.head.setVisible(there and not self.narrow)
        self.empty.setVisible(not there)
        self.without.setVisible(bool(self.without.text()) and there)
        self.scroll.setVisible(there)
        self.head.update()

    def show_selection(self, data: dict) -> None:
        U, z = _ui(), self.ui.z
        info = self._info = data["inspector"]
        n = data["count"]
        self.title.setText(info["title"] if info else "No character selected")
        told = info["help"] if info else "Select one or more in the list"
        self.told.setText(U._breakable(("" if n < 2 else f"{n} selected, this one: ") + told))
        bad = bool(info and info["error"])
        self.told.setStyleSheet(f"color: {U.TEXT_ERROR};" if bad else "")
        self.props.set_rows([(a, b, "" if c == "plain" else tone(c)) for a, b, c in info["rows"]] if info else [])
        while self.notes_lay.count():
            w = self.notes_lay.takeAt(0).widget()
            w.hide()
            w.setParent(None)
            w.deleteLater()
        lines = info["notes"] if info else []
        for text in lines:
            line = QWidget(self.notes)
            lay = QHBoxLayout(line)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(z.px(8))
            icon = QLabel()
            icon.setPixmap(_lucide_pixmap("triangle-alert", z.px(15), U.WARN))
            lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
            words = U._label(U._breakable(text), "small", U.WARN)
            words.setWordWrap(True)
            lay.addWidget(words, 1)
            self.notes_lay.addWidget(line)
        self.notes.setVisible(bool(lines))
        self.open_btn.setVisible(bool(info and info["node"]))
        self.open_btn.setText(" Show them in Groom" if info and info["at_rest"] else " Open in Groom")
        self.check_btn.setVisible(bool(info and info["can_check"]))

        self.summary.setText(data["summary"])
        self.primary.setText(f"  {data['primary']}")
        self.primary.setEnabled(data["can_run"])
        if bool(self.primary.property("armed")) != data["armed"]:
            self.primary.setProperty("armed", data["armed"])
            self.primary.style().unpolish(self.primary)
            self.primary.style().polish(self.primary)
        self.primary.setToolTip("Writes 02_fx/groom/publish/vNNN/<character>, what the MonoFX Loader reads: a new "
                                "version each, never over another" if data["can_run"] else data["summary"])
        self.only.setText(f" {data['only'] or 'Build only'}")
        self.only.setVisible(bool(data["only"]) and not self.cancel.isVisibleTo(self))
        a, b = data["frames"] or ("", "")
        for field, value in ((self.first, a), (self.last, b)):
            if not field.hasFocus() or not field.isModified():
                field.setText(str(value))
                field.setModified(False)
        self.frames.setEnabled(bool(data["frames"]))

    def say(self, text: str, kind: str = "") -> None:
        """The result line: it stays until the next action (a run may end while nobody looks)."""
        self._said = (text, kind)
        self.message.setStyleSheet(f"color: {tone(kind) if kind else _ui().TEXT_LABEL};")
        self.message.setVisible(bool(text))
        self.results.setVisible(False)
        self._fit_message()

    def show_results(self, lines: list[dict]) -> None:
        """What a run did, each outcome in its own colour with what to do about it: red only for what failed."""
        U, z = _ui(), self.ui.z
        self.say("")
        while self.results_lay.count():
            w = self.results_lay.takeAt(0).widget()
            w.hide()
            w.setParent(None)
            w.deleteLater()
        rest = [line for line in lines if line["tone"] == "plain"]
        asks = [line for line in lines if line["tone"] != "plain"]
        for line in asks[:RESULT_LINES] + rest:
            row = QWidget(self.results)
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(z.px(8))
            shade = tone(line["tone"])
            icon = QLabel()
            icon.setPixmap(_lucide_pixmap(line["icon"], z.px(15), shade))
            lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
            words = QVBoxLayout()
            words.setSpacing(0)
            for text, color in ((line["text"], shade), (line["next"], U.TEXT_PRIMARY)):
                if text:
                    label = U._label(U._breakable(text), "small", color)
                    label.setWordWrap(True)
                    words.addWidget(label)
            lay.addLayout(words, 1)
            self.results_lay.addWidget(row)
        if len(asks) > RESULT_LINES:
            more = U._label(f"{len(asks) - RESULT_LINES} more need a look: see the list", "small", U.TEXT_LABEL)
            self.results_lay.addWidget(more)
        self.results.setVisible(bool(lines))

    def _fit_message(self) -> None:
        """Three lines at most (a run names every character), the whole of it in the tooltip."""
        text, width, fm = self._said[0], self.message.width(), self.message.fontMetrics()
        shown, room = text, width * 3

        def fits(t: str) -> bool:
            box = fm.boundingRect(QRect(0, 0, width, 10000), int(Qt.TextFlag.TextWordWrap), t)
            return box.height() <= fm.lineSpacing() * 3
        while width > 20 and not fits(shown) and room > 20:
            room = int(room * 0.92)
            shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, room)
        self.message.setText(shown)
        self.message.setToolTip(text if shown != text else "")

    # -- a run ----------------------------------------------------------------
    def running(self, on: bool) -> None:
        if on:
            self._stopped = False
            self.run_text.setText("Starting")
            self.run_bar.setValue(0)
            self.cancel.setText("  Cancel")
            self.cancel.setEnabled(True)
            self._guard = _RunGuard(self)
            QApplication.instance().installEventFilter(self._guard)
        elif self._guard is not None:
            QApplication.instance().removeEventFilter(self._guard)
            self._guard = None
        for w in (self.frames, self.primary, self.only):
            w.setVisible(not on)
        self.run.setVisible(on)
        self.acts.setEnabled(not on)
        self.cancel.setVisible(on)
        if on:
            self.summary.setText("")
            self._pump()

    def progress(self, share: float, text: str, side: str) -> bool:
        """False once the artist cancelled."""
        fm = self.run_text.fontMetrics()
        self.run_text.setText(fm.elidedText(text, Qt.TextElideMode.ElideMiddle, max(self.run_text.width(), 40)))
        self.run_text.setToolTip(text)
        self.run_bar.setValue(int(1000 * share))
        self.summary.setText(side)
        self._pump()
        return not self._stopped

    def stop(self) -> None:
        self._stopped = True
        self.cancel.setText("  Stopping")
        self.cancel.setEnabled(False)

    def _pump(self) -> None:
        QApplication.processEvents()

    # -- the artist -------------------------------------------------------------
    def _picked(self) -> None:
        if self._filling:
            return
        names = [self.rows[i.row()]["name"] for i in sorted(self.list.selectedIndexes(), key=lambda i: i.row())]
        row = self.list.currentRow()
        self.ui._fire("shot_select", names, self.rows[row]["name"] if 0 <= row < len(self.rows) else "")

    def _came_back(self, state) -> None:
        """Back from another program: an anim or a groom may have been published meanwhile."""
        if state == Qt.ApplicationState.ApplicationActive and self.isVisible() and self.ui.is_alive() \
                and time.monotonic() - self._read_at > FOCUS_READ_S:
            self._read_at = time.monotonic()
            self.ui._fire("shot_refresh")

    def _frames_typed(self) -> None:
        if self.first.isModified() or self.last.isModified():
            for field in (self.first, self.last):
                field.setModified(False)
            self.ui._fire("shot_frames", self.first.text(), self.last.text())

    # -- sizes --------------------------------------------------------------------
    def relayout(self) -> None:
        z, width = self.ui.z, self.ui.width()
        self.narrow = width < z.px(_ui().NARROW_PX)
        self.body.setOrientation(Qt.Orientation.Vertical if self.narrow else Qt.Orientation.Horizontal)
        self.bar_lay.setDirection(QBoxLayout.Direction.TopToBottom if self.narrow else
                                  QBoxLayout.Direction.LeftToRight)
        self.scroll.setMinimumWidth(0 if self.narrow else z.px(300))
        key = (self.narrow, width if not self.narrow else 0, z.px(100))
        if key != getattr(self, "_laid", None):
            self._laid = key
            if self.narrow:
                self.body.setSizes([450, 550])
            else:
                self.body.setSizes([int(width * 0.6), int(width * 0.4)])
        digits = QFontMetrics(z.font("body")).horizontalAdvance("00000") + z.px(20)
        for field in (self.first, self.last):
            field.setFixedWidth(digits)
        self.head.setFixedHeight(z.px(26))
        self.list.doItemsLayout()
        self._show_state()


class _RunGuard(QObject):
    """While a run cooks, the only thing in Houdini that takes a click or a key is Cancel (Esc does it too). Qt's
    events are handled between two frames so the panel draws and Cancel works; a click on Houdini's own windows would
    change the scene under the cache."""

    BLOCKED = {QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick,
               QEvent.Type.Wheel, QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.ShortcutOverride,
               QEvent.Type.Shortcut, QEvent.Type.ContextMenu, QEvent.Type.Drop, QEvent.Type.DragEnter,
               QEvent.Type.TabletPress, QEvent.Type.TabletRelease, QEvent.Type.Close}

    def __init__(self, page: ShotPage) -> None:
        super().__init__()
        self.page = page

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind not in self.BLOCKED or not isinstance(obj, QWidget):
            return False                    # a native window hands its event to the widget under it: judged there
        if kind in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride) and event.key() == Qt.Key.Key_Escape:
            self.page.stop()
        elif obj is self.page.cancel and kind != QEvent.Type.Close:
            return False
        if kind == QEvent.Type.Close:
            event.ignore()
        else:
            event.accept()
        return True


# ---------------------------------------------------------------------------
# The page bar

def build_page_bar(ui) -> QWidget:
    z = ui.z
    bar = QWidget()
    bar.setObjectName("PageBar")
    bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    lay = QHBoxLayout(bar)
    lay.setContentsMargins(z.px(10), z.px(6), z.px(10), z.px(6))
    lay.setSpacing(0)
    ui._page_cells = {}
    for k, (key, text, tip) in enumerate(PAGES):
        b = QToolButton()
        b.setText(text)
        b.setCheckable(True)
        b.setProperty("toggle", True)
        b.setProperty("seg", "left" if k == 0 else "right")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(tip)
        b.setAccessibleName(f"{text} page")
        b.clicked.connect(lambda _c=False, key=key: set_page(ui, key))
        lay.addWidget(b)
        ui._page_cells[key] = b
    lay.addStretch(1)
    chip = QToolButton()
    chip.setObjectName("NodeChip")
    chip.setText("No shot")
    chip.setAccessibleName("Shot")
    chip.setToolTip("The shot the list is read from: the scene's own, or another of the project")
    chip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    chip.setCursor(Qt.CursorShape.PointingHandCursor)
    menu = ui._menu(chip)
    menu.aboutToShow.connect(lambda m=menu: _fill_shots(ui, m))
    chip.setMenu(menu)
    lay.addWidget(chip)
    again = ui._icon_button("refresh", "Read again: the shot's files and the scene (F5). Coming back to the window "
                                       "does it too")
    again.clicked.connect(lambda: ui._fire("shot_reread"))
    lay.addWidget(again)
    ui._shot_chip, ui._shot_again, ui._shot_list = chip, again, ([], "")
    ui._page_cells["groom"].setChecked(True)
    chip.setVisible(False)
    again.setVisible(False)
    return bar


def _fill_shots(ui, menu) -> None:
    menu.clear()
    shots, now = ui._shot_list
    if not shots:
        menu.addAction("No shot with an anim publish").setEnabled(False)
        return
    group = QActionGroup(menu)
    for shot in shots:
        act = QAction(shot, menu, checkable=True)
        act.setChecked(shot == now)
        act.triggered.connect(lambda _c=False, s=shot: ui._fire("shot_pick", s))
        group.addAction(act)
        menu.addAction(act)


def set_page(ui, key: str) -> None:
    """Show a page; the other's controls go with it."""
    for name, b in ui._page_cells.items():
        b.setChecked(name == key)
    if key == page(ui):
        return
    ui._page = key
    ui._groom_page.setVisible(key == "groom")
    ui._shot_page.setVisible(key == "shot")
    ui._shot_chip.setVisible(key == "shot")
    ui._shot_again.setVisible(key == "shot")
    if key == "shot":
        ui._shot_page.relayout()
        ui._shot_page.list.setFocus()
    ui._fire("shot_page", key == "shot")


def page(ui) -> str:
    return getattr(ui, "_page", "groom")


def lets_through(ui, event: str) -> bool:
    """False for a Groom page's event while the Shot page is shown (its shortcuts still reach the panel)."""
    return page(ui) == "groom" or event in PASS_EVENTS or event.startswith("shot_")


def show_shot(ui, data: dict) -> None:
    ui._shot_list = (data["shots"], data["shot"])
    ui._shot_chip.setText(data["shot"] or "Pick a shot")
    ui._shot_chip.setToolTip((f"{data['root']}, anim {data['anim']}: " if data["anim"] else "")
                             + "click for another shot of the project")
    ui._shot_page.show_rows(data)


def background(ui, work, done) -> None:
    """`work()` (files only, no hou) off the main thread, then `done(result, error)` on it."""
    future = _READER.submit(work)
    timer = QTimer(ui)
    timer.setInterval(READ_POLL_MS)

    def check() -> None:
        if not future.done():
            return
        timer.stop()
        timer.deleteLater()
        if ui.is_alive():
            error = future.exception()
            done(None if error else future.result(), error)
    timer.timeout.connect(check)
    timer.start()


__all__ = ["PAGES", "ShotPage", "background", "build_page_bar", "columns", "lets_through", "page", "set_page", "sheet",
           "show_shot", "tone"]
