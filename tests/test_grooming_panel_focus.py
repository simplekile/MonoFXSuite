"""t128 A5 GUI p12: docked in Houdini, a press in the panel ends with Houdini's own setFocus on the panel's root widget
a few ms after Qt gave the clicked widget the focus, so F2 / typed names / Del went on to Houdini's pane and its
hotkeys. The root hands its keys to the widget that had the focus last (`GroomingUI.event`), and never moves the focus
itself (moved on the press, a real drag of a stack row hung, p05)."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from test_grooming_effects_panel import _guide_item, _panel, app, prefs  # noqa: E402,F401
from tools.fx.grooming.effects_panel import SEL_EFFECT  # noqa: E402


def _settle(app, n=6):  # noqa: F811
    for _ in range(n):
        app.processEvents()


def _root_focused_after_a_tree_press(app, ui):  # noqa: F811
    """Qt gives the tree the focus on the press, then Houdini's pane gives it to the panel's root."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    ui.activateWindow()
    ui._tree.setFocus(Qt.FocusReason.MouseFocusReason)
    _settle(app)
    ui.setFocus(Qt.FocusReason.MouseFocusReason)
    _settle(app)
    if QApplication.focusWidget() is not ui:
        pytest.skip("this platform gives no widget focus offscreen")


def test_f2_on_the_root_renames_the_effect_in_the_tree(app, prefs) -> None:  # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractItemView, QApplication, QLineEdit
    _adapter, ui, c = _panel(app)
    try:
        c.pick_cell("defaults", "", "guide")
        a = c.effects_add("kink")
        _settle(app)
        ui._tree.setCurrentItem(_guide_item(ui, SEL_EFFECT, a))
        _settle(app)
        _root_focused_after_a_tree_press(app, ui)
        QTest.keyClick(ui, Qt.Key.Key_F2)
        _settle(app)
        assert ui._tree.state() == QAbstractItemView.State.EditingState
        editor = QApplication.focusWidget()
        assert isinstance(editor, QLineEdit)
        editor.selectAll()
        QTest.keyClicks(editor, "kinkb2")
        QTest.keyClick(editor, Qt.Key.Key_Return)
        _settle(app)
        assert c.data().effect(a).name == "kinkb2"
    finally:
        ui.close()


def test_keys_on_the_root_never_go_on_to_its_parent(app, prefs) -> None:  # noqa: F811
    """Houdini's viewer pane is the docked root's parent: a key the root passed on ran Houdini's hotkeys."""
    from PySide6.QtCore import QEvent, QObject, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget
    _adapter, ui, _c = _panel(app)
    pane = QWidget()
    seen = []

    class Spy(QObject):
        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Type.KeyPress:
                seen.append(ev.key())
            return False
    spy = Spy()
    try:
        ui.setParent(pane)
        pane.show()
        ui.show()
        pane.installEventFilter(spy)
        _root_focused_after_a_tree_press(app, ui)
        QTest.keyClicks(ui, "kin")
        _settle(app)
        assert seen == []
    finally:
        pane.removeEventFilter(spy)
        ui.close()
        pane.close()


def test_the_root_moves_no_focus_itself(app, prefs) -> None:  # noqa: F811
    from PySide6.QtWidgets import QApplication
    _adapter, ui, _c = _panel(app)
    try:
        _root_focused_after_a_tree_press(app, ui)
        _settle(app, 12)
        assert QApplication.focusWidget() is ui
    finally:
        ui.close()


def test_a_key_the_tree_ignores_reaches_it_once(app, prefs) -> None:  # noqa: F811
    """083's rerun: Qt passed a key the tree did not take (Alt) back up to the root, which forwarded it again, ~4,000
    times in a millisecond; the Esc of a Section drag then never reached the tool."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtTest import QTest
    _adapter, ui, _c = _panel(app)
    tree = ui._tree
    seen = []
    own = tree.event

    def counted(ev):
        if ev.type() in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            seen.append(int(ev.type()))
        return own(ev)
    try:
        _root_focused_after_a_tree_press(app, ui)
        tree.event = counted
        for key in (Qt.Key.Key_Alt, Qt.Key.Key_Escape):
            seen.clear()
            QTest.keyPress(ui, key)
            QTest.keyRelease(ui, key)
            _settle(app)
            if key == Qt.Key.Key_Alt:          # Esc is a panel shortcut: its press never reaches the tree
                assert seen.count(int(QEvent.Type.KeyPress)) == 1, (key, seen)
            assert len(seen) <= 2, (key, seen)
    finally:
        del tree.event
        ui.close()
