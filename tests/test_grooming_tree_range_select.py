"""MONO Grooming panel, the locks tree (t178, the user's reports in session 120): a drag that starts in the right-hand
(Strands) column selects the rows it passes over, and Shift+click from one group to another selects both groups."""

from __future__ import annotations

from tools.fx.grooming import controller as ctl

from test_grooming_controller import app, prefs  # noqa: F401
from test_grooming_layers import _qt_panel


def _point(app, ui, item, col):
    tree = ui._tree
    tree.scrollToItem(item)
    app.processEvents()
    rect = tree.visualItemRect(item)
    x = tree.header().sectionViewportPosition(col) + tree.header().sectionSize(col) // 2
    from PySide6.QtCore import QPoint
    return QPoint(x, rect.center().y())


def _click(app, ui, item, col=None, mods=None) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from tools.fx.grooming.ui import COL_NAME

    pos = _point(app, ui, item, COL_NAME if col is None else col)
    QTest.mouseClick(ui._tree.viewport(), Qt.MouseButton.LeftButton, mods or Qt.KeyboardModifier.NoModifier, pos)
    app.processEvents()


def _mouse(app, ui, kind, pos, buttons) -> None:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    vp = ui._tree.viewport()
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    ev = QMouseEvent(kind, QPointF(pos), QPointF(vp.mapToGlobal(pos)), button, buttons,
                     Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(vp, ev)
    app.processEvents()


def _drag(app, ui, first, last, col) -> list:
    """A left-button drag from `first` to `last` in column `col`; returns the row drags Qt started."""
    from PySide6.QtCore import QEvent, QPoint, Qt

    started = []
    ui._tree.startDrag = lambda actions: started.append(actions)   # Qt's drag.exec would hold the test
    a, b = _point(app, ui, first, col), _point(app, ui, last, col)
    held = Qt.MouseButton.LeftButton
    _mouse(app, ui, QEvent.Type.MouseButtonPress, a, held)
    for k in range(1, 9):   # past the start-drag distance, in steps
        _mouse(app, ui, QEvent.Type.MouseMove, a + QPoint(0, (b.y() - a.y()) * k // 8), held)
    _mouse(app, ui, QEvent.Type.MouseButtonRelease, b, Qt.MouseButton.NoButton)
    return started


def test_a_drag_in_the_strands_column_selects_the_rows_it_passes(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming.ui import COL_STATUS

    adapter, ui, c, ids = _qt_panel(app)
    _click(app, ui, ui._rows[(ctl.SEL_LOCKS, 1)])   # the user's case: the drag starts on a picked row too
    started = _drag(app, ui, ui._rows[(ctl.SEL_LOCKS, 1)], ui._rows[(ctl.SEL_LOCKS, 3)], COL_STATUS)
    assert not started, "a drag in the Strands column started a row drag"
    assert c.selection == (ctl.SEL_LOCKS, (1, 2, 3)), c.selection
    assert ui._tree.dragEnabled()
    ui.close()


def test_a_drag_in_the_name_column_still_moves_rows(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming.ui import COL_NAME

    adapter, ui, c, ids = _qt_panel(app)
    started = _drag(app, ui, ui._rows[(ctl.SEL_LOCKS, 1)], ui._rows[(ctl.SEL_LOCKS, 3)], COL_NAME)
    assert started
    ui.close()


def test_shift_click_from_a_lower_group_up_selects_both_groups(app, prefs) -> None:  # noqa: F811
    from PySide6.QtCore import Qt

    adapter, ui, c, ids = _qt_panel(app)
    for gid in ("fringe", "back"):
        ui._rows[(ctl.SEL_GROUP, gid)].setExpanded(False)
    _click(app, ui, ui._rows[(ctl.SEL_GROUP, "back")])
    assert c.selection == (ctl.SEL_GROUP, ("back",))
    _click(app, ui, ui._rows[(ctl.SEL_GROUP, "fringe")], mods=Qt.KeyboardModifier.ShiftModifier)
    kind, picked = c.selection
    assert kind == ctl.SEL_LOCKS and set(picked) == {1, 2, 3, 4}, c.selection
    selected = {ui._tree.indexFromItem(it).data() for it in ui._tree.selectedItems()}
    assert ui._rows[(ctl.SEL_GROUP, "fringe")].isSelected() and ui._rows[(ctl.SEL_GROUP, "back")].isSelected(), \
        selected
    ui.close()


def test_shift_click_over_open_groups_selects_both_groups_locks(app, prefs) -> None:  # noqa: F811
    from PySide6.QtCore import Qt

    adapter, ui, c, ids = _qt_panel(app)
    for gid in ("fringe", "back"):
        ui._rows[(ctl.SEL_GROUP, gid)].setExpanded(True)
    _click(app, ui, ui._rows[(ctl.SEL_GROUP, "back")])
    _click(app, ui, ui._rows[(ctl.SEL_GROUP, "fringe")], mods=Qt.KeyboardModifier.ShiftModifier)
    kind, picked = c.selection
    assert kind == ctl.SEL_LOCKS and set(picked) == {1, 2, 3, 4}, c.selection
    ui.close()


def test_one_group_alone_is_still_the_group(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, ids = _qt_panel(app)
    _click(app, ui, ui._rows[(ctl.SEL_GROUP, "fringe")])
    assert c.selection == (ctl.SEL_GROUP, ("fringe",))
    ui.close()
