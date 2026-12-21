"""t201 P4 (the panel's lag, batch 2): the lock tree is no longer built again when its rows keep their places. An eye, a
setting's counts or a picked cell fill the rows that changed on their own items (a picked lock gets its stack again), so
Qt's pressed row, Shift anchor and hover stay; the tree ends exactly as a rebuild leaves it (every row's text, tooltips,
row data, eye roles, flags, folds, hidden state and selection, the current row, the scroll and the column widths)."""

from __future__ import annotations

import json

from PySide6.QtGui import QColor

from tools.fx.grooming import controller as ctl

from test_grooming_look import _panel, app, prefs  # noqa: F401  (pytest fixtures)


def _settle(qapp) -> None:
    for _ in range(3):
        qapp.processEvents()


def _brush(b):
    return None if b is None else (b.color().name(QColor.NameFormat.HexArgb), int(b.style().value))


def _state(ui) -> dict:
    from PySide6.QtCore import Qt
    from tools.fx.grooming import ui as U
    tree = ui._tree
    rows = []
    for key, it in sorted(ui._rows.items(), key=lambda kv: repr(kv[0])):
        rows.append([repr(key), it.text(U.COL_NAME), [it.toolTip(k) for k in range(3)],
                     json.dumps(it.data(U.COL_NAME, U.ROLE_ROW), default=repr, sort_keys=True),
                     repr(it.data(U.COL_EYE, U.ROLE_EYE)), repr(it.data(U.COL_EYE, U.ROLE_QUIET)),
                     it.data(U.COL_EYE, U.ROLE_ICON) is None,
                     [_brush(it.data(k, Qt.ItemDataRole.ForegroundRole)) for k in range(3)],
                     it.icon(U.COL_NAME).isNull(), it.font(U.COL_NAME).key(),
                     int(it.flags().value) if hasattr(it.flags(), "value") else int(it.flags()),
                     it.isExpanded(), it.isHidden(), it.isSelected(), it.childCount()])
    cur = tree.currentItem()
    head = tree.header()
    return {"rows": rows, "current": next((repr(k) for k, v in ui._rows.items() if v is cur), None),
            "scroll": tree.verticalScrollBar().value(), "widths": [head.sectionSize(i) for i in range(head.count())]}


def _rebuilt(app, ui, c) -> dict:
    """The same tree built again from its rows, as main did on every change."""
    ui._tree_dirty = True
    ui.show_tree(ui._tree_rows)
    ui.set_selection(c.selection)
    _settle(app)
    return _state(ui)


def _locks(ui) -> list:
    return [k for k in ui._rows if k[0] == ctl.SEL_LOCKS]


def test_an_eye_fills_its_row_in_place_and_the_tree_ends_as_a_rebuild(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, ids = _panel(app)
    try:
        k1, k2 = _locks(ui)[:2]
        ui._tree.setCurrentItem(ui._rows[k1])
        _settle(app)
        items = dict(ui._rows)
        calls = []
        orig = ui._update_in_place
        ui._update_in_place = lambda rows: calls.append(orig(rows)) or calls[-1]
        ui._fire("set_visible", ctl.SEL_LOCKS, [k2[1]], False)
        _settle(app)
        assert calls and calls[-1] is True, "the eye did not take the in-place path"
        assert all(ui._rows[k] is it for k, it in items.items() if k in ui._rows), "an item was made again"
        after = _state(ui)
        assert after == _rebuilt(app, ui, c)
        ui._fire("set_visible", ctl.SEL_LOCKS, [k2[1]], True)
        _settle(app)
        assert _state(ui) == _rebuilt(app, ui, c)
    finally:
        ui.close()


def test_a_picked_cell_gets_its_stack_again_and_keeps_every_other_row(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, ids = _panel(app)
    try:
        locks = _locks(ui)
        for key, cell in ((locks[0], "guide"), (locks[0], "skin"), (locks[1], "guide"), (locks[1], "skin")):
            others = {k: it for k, it in ui._rows.items() if k[0] == ctl.SEL_LOCKS and k != key}
            c.pick_cell(key[0], key[1], cell)
            _settle(app)
            kept = sum(ui._rows.get(k) is it for k, it in others.items())
            assert kept == len(others), (key, cell)
            assert _state(ui) == _rebuilt(app, ui, c), (key, cell)
    finally:
        ui.close()


def test_rows_that_move_build_the_tree_again(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, ids = _panel(app)
    try:
        rows = [dict(r) for r in ui._tree_rows]
        moved = list(reversed(rows[1:]))
        assert ui._update_in_place([rows[0]] + moved) is False or len(rows) < 3
    finally:
        ui.close()
