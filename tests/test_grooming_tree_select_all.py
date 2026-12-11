"""MONO Grooming panel: Ctrl+A in the tree, and no window flashing up on a lock pick (t176)."""

from __future__ import annotations

from tools.fx.grooming import controller as ctl
from tools.fx.grooming.layers import SEL_LAYER

from test_grooming_controller import app, prefs  # noqa: F401
from test_grooming_layers import _qt_panel


def _lock_ids(adapter) -> tuple:
    return tuple(lk.id for lk in adapter.read_data(None).locks if lk.group != ctl.config.DELETED_GROUP)


def _click(app, ui, item) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from tools.fx.grooming.ui import COL_NAME

    tree = ui._tree
    tree.scrollToItem(item)
    app.processEvents()
    rect = tree.visualItemRect(item)
    x = tree.header().sectionViewportPosition(COL_NAME) + tree.header().sectionSize(COL_NAME) // 2
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(x, rect.center().y()))
    app.processEvents()


def test_ctrl_a_selects_every_lock_not_a_layer(app, prefs) -> None:  # noqa: F811
    """The user (t175): one lock clicked, then Ctrl+A, ended on the Automatic layer alone."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    adapter, ui, c, ids = _qt_panel(app)
    _click(app, ui, ui._rows[(ctl.SEL_LOCKS, 3)])
    assert c.selection == (ctl.SEL_LOCKS, (3,))
    ui._tree.setFocus()
    QTest.keyClick(ui._tree, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    app.processEvents()
    kind, picked = c.selection
    assert kind == ctl.SEL_LOCKS, c.selection
    assert set(picked) == set(_lock_ids(adapter))
    ui.close()


def test_a_layer_alone_still_selects_the_layer(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, ids = _qt_panel(app)
    _click(app, ui, ui._rows[(SEL_LAYER, ids["upper"])])
    assert c.selection == (SEL_LAYER, (ids["upper"],))
    ui.close()


def test_picking_a_lock_shows_no_other_window(app, prefs) -> None:  # noqa: F811
    """The user (t175): a small window flashed up on every lock pick. A spy in their Houdini caught it: the
    settings' More rows (Root to skin, Latest join ...) were shown before they had a parent, while the More
    fold was open."""
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QWidget

    adapter, ui, c, ids = _qt_panel(app)
    ui._more_open = True   # the user's case: the More fold open
    shown = []

    class Spy(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow() and obj is not ui:
                shown.append(f"{type(obj).__name__} {obj.width()}x{obj.height()}")
            return False

    spy = Spy()
    app.installEventFilter(spy)
    try:
        for lid in (3, 1, 2):
            if (ctl.SEL_LOCKS, lid) in ui._rows:
                _click(app, ui, ui._rows[(ctl.SEL_LOCKS, lid)])
    finally:
        app.removeEventFilter(spy)
    assert ui._more_rows, "the lock's settings have no More rows: the test does not cover the fold"
    assert not shown, shown
    ui.close()
