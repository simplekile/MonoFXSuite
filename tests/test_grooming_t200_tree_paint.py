"""t200 P4 (the panel's lag): the lock tree paints only what changed. A hover move repaints the row it leaves and the
row it enters (it repainted every row), show_guides with the stacks the tree already shows repaints nothing, and a
row being painted reads its state once (ROLE_ROW, selected, hovered, colour) for its fill, branch area and cells.
What the window shows stays what a full repaint shows (the backing store is compared with one)."""

from __future__ import annotations

import pytest

from tools.fx.grooming import controller as ctl

from test_grooming_look import _panel, app, prefs  # noqa: F401  (pytest fixtures)


class _Paints:
    """The tree viewport's paint events: their regions."""

    def __init__(self, widget) -> None:
        from PySide6.QtCore import QEvent, QObject

        outer = self

        class _Filter(QObject):
            def eventFilter(self, obj, event):  # noqa: N802
                if event.type() == QEvent.Type.Paint:
                    outer.regions.append(event.region())
                return False

        self.regions: list = []
        self._filter = _Filter()
        widget.installEventFilter(self._filter)

    def union(self):
        from PySide6.QtGui import QRegion
        out = QRegion()
        for r in self.regions:
            out = out.united(r)
        return out


def _settle(qapp) -> None:
    for _ in range(3):
        qapp.processEvents()


def _window(qapp, ui):
    """What the window shows now (the offscreen backing store, not a fresh paint)."""
    _settle(qapp)
    return qapp.primaryScreen().grabWindow(ui.winId()).toImage()


def _full(qapp, ui):
    ui._tree.viewport().update()
    return _window(qapp, ui)


def _move(ui, item) -> None:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    tree = ui._tree
    vp = tree.viewport()
    r = tree.visualItemRect(item)
    p = QPointF(r.center().x(), r.center().y())
    QApplication.sendEvent(vp, QMouseEvent(QEvent.Type.MouseMove, p, vp.mapToGlobal(p), Qt.MouseButton.NoButton,
                                           Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))


def _center(ui, item):
    return ui._tree.visualItemRect(item).center()


def test_hover_repaints_the_row_it_leaves_and_the_row_it_enters(app, prefs) -> None:  # noqa: F811
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    from tools.fx.grooming import ui as U

    adapter, ui, c, ids = _panel(app)
    try:
        tree = ui._tree
        one, two, far = (ui._rows[(ctl.SEL_LOCKS, i)] for i in (1, 2, 4))
        c.select_locks([2])
        ui.set_selection(c.selection)
        _settle(app)
        paints = _Paints(tree.viewport())
        steps = (("enter 1", lambda: _move(ui, one), [one], [two, far]),
                 ("1 to the selected 2", lambda: _move(ui, two), [one, two], [far]),
                 ("2 to 4", lambda: _move(ui, far), [two, far], [one]),
                 ("leave", lambda: QApplication.sendEvent(tree, QEvent(QEvent.Type.Leave)), [far], [one, two]))
        for name, act, painted, kept in steps:
            paints.regions.clear()
            act()
            shown = _window(app, ui)
            region = paints.union()
            for item in painted:
                assert region.contains(_center(ui, item)), (name, item.text(U.COL_NAME))
            for item in kept:   # every row was repainted before t200
                assert not region.contains(_center(ui, item)), (name, item.text(U.COL_NAME))
            assert shown == _full(app, ui), name   # what a repaint of every row shows
        assert tree._hover is None
    finally:
        ui.close()


def test_show_guides_with_the_stacks_the_tree_shows_paints_nothing(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, ids = _panel(app)
    try:
        ui._tree_dirty = True
        ui.show_tree(ui._tree_rows)    # built again: the next show_guides compares with nothing
        ui.set_selection(c.selection)
        _settle(app)
        assert ui._guides_shown is None
        paints = _Paints(ui._tree.viewport())
        before = _window(app, ui)
        ui.show_guides(c.guide_stacks(c.data()))
        after = _window(app, ui)
        assert ui._guides_shown is not None and not ui._tree_dirty
        assert paints.regions == []    # it repainted every row
        assert after == before == _full(app, ui)
    finally:
        ui.close()


def test_a_painted_row_reads_its_state_once(app, prefs, monkeypatch) -> None:  # noqa: F811
    from tools.fx.grooming import ui as U
    from tools.fx.grooming import ui_stack as ST

    reads = {"on": False, "rows": 0, "plain": 0, "colours": 0}
    draw_row, base_color = U._LayerTree.drawRow, ST.base_color

    def counted_row(self, painter, option, index):
        if reads["on"]:
            reads["rows"] += 1
            name = index.siblingAtColumn(U.COL_NAME)
            reads["plain"] += not (self.selectionModel().isSelected(name) or self.itemFromIndex(name) is self._hover)
        return draw_row(self, painter, option, index)

    def counted_colour(tree_, index, row):
        reads["colours"] += reads["on"]
        return base_color(tree_, index, row)

    monkeypatch.setattr(U._LayerTree, "drawRow", counted_row)   # before the tree is made: PySide keeps its override
    monkeypatch.setattr(ST, "base_color", counted_colour)
    adapter, ui, c, ids = _panel(app)
    try:
        tree = ui._tree
        c.select_locks([2])
        ui.set_selection(c.selection)
        tree._hover = ui._rows[(ctl.SEL_LOCKS, 1)]
        _settle(app)
        reads["on"] = True
        tree.viewport().repaint()
        reads["on"] = False
        # one colour a plain row (the selected and the hovered rows need none); before t200 the fill, the branch area
        # and each of the three cells asked for it again
        assert reads["rows"] > 5 and reads["rows"] - reads["plain"] == 2
        assert reads["colours"] == reads["plain"]
        assert tree._painting is None
        monkeypatch.undo()
        sel, hov = ui._rows[(ctl.SEL_LOCKS, 2)], ui._rows[(ctl.SEL_LOCKS, 1)]
        assert tree.row_color(tree.indexFromItem(sel)) == U.SELECTED
        assert tree.row_color(tree.indexFromItem(hov)) == U.BG_HOVER
        tree._hover = None   # outside a paint every read is fresh
        assert tree.row_color(tree.indexFromItem(hov)) == ST.base_color(tree, tree.indexFromItem(hov),
                                                                          hov.data(U.COL_NAME, U.ROLE_ROW))
        assert not tree.is_hovered(tree.indexFromItem(hov)) and tree.is_selected(tree.indexFromItem(sel))
    finally:
        ui.close()


if __name__ == "__main__":   # pragma: no cover
    pytest.main([__file__, "-q"])
