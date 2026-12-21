"""t147 (the user's "the panel flickers on every edit", relayed by 077): an edit that changes only a setting's value
refreshes the panel in place. The tree keeps its items, the Properties keep their widgets (the slider under the
mouse, the field with the focus); anything else still rebuilds."""

from __future__ import annotations

from test_grooming_controller import app, prefs  # noqa: F401  (pytest fixtures)
from test_grooming_effects_panel import _panel


def _setting(ui, key):
    return ui._setting_rows[key]


def test_a_setting_edit_keeps_the_tree_items_and_the_setting_widgets(app, prefs) -> None:
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        c.set_value("width_mult", 0.33)    # the first edit marks the lock edited (its row's badge): the tree builds again
        app.processEvents()
        items = dict(ui._rows)
        row = _setting(ui, "width_mult")
        others = {k: id(w) for k, w in ui._setting_rows.items()}
        c.set_value("width_mult", 0.37)
        app.processEvents()
        assert ui._setting_rows["width_mult"] is row                       # the same widget, its value set
        assert {k: id(w) for k, w in ui._setting_rows.items()} == others
        assert abs(row._value - 0.37) < 1e-6 and row.field.text() == "0.37"
        assert row.own and row.field.property("inherited") is False    # now set on the lock: bold
        assert all(ui._rows.get(k) is it for k, it in items.items())    # no tree item made again
        c.reset_value("width_mult")
        app.processEvents()
        assert ui._setting_rows["width_mult"] is row and not row.own and row.field.property("inherited") is True
    finally:
        ui.close()


def test_another_selection_or_a_resize_still_rebuilds(app, prefs) -> None:
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        app.processEvents()
        row = _setting(ui, "width_mult")
        c.select("group", ("fringe",))     # a group: other facts, rebuilt (P1, t200: a lock of the same parts is not)
        app.processEvents()
        assert ui._setting_rows["width_mult"] is not row
        row = _setting(ui, "width_mult")
        ui.show_properties(ui._props)                                 # the panel's own rebuild (a resize, Back)
        app.processEvents()
        assert ui._setting_rows["width_mult"] is not row
    finally:
        ui.close()


def test_a_tree_item_changed_in_place_is_built_again(app, prefs) -> None:
    """Text changed on an item (a rename the controller refuses leaves the rows the same) must not leave the typed text."""
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        app.processEvents()
        rows = c.tree_rows(c.data())
        ui.show_tree(rows)
        item = ui._rows[("locks", 1)]
        item.setText(0, "fringe_02")                                   # itemChanged: a name another lock holds
        app.processEvents()
        ui.show_tree(c.tree_rows(c.data()))
        assert ui._rows[("locks", 1)] is not item
        assert ui._rows[("locks", 1)].text(0) == "fringe_01"
    finally:
        ui.close()
