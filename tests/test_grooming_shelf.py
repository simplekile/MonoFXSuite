"""The shelf, the + of a row, the cells' menus and dragging effects (t231, mockup D, the user's pick 2026-12-16):
`ui_shelf.py` and the drag half of `ui_stack.py`, in the Qt panel offscreen. No Houdini."""

from __future__ import annotations

import pytest

from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl
from tools.fx.grooming.effects_panel import SEL_EFFECT

from test_grooming_controller import app, prefs  # noqa: F401  (pytest fixtures)
from test_grooming_effects_panel import _guide_item, _panel

ALL, FRINGE, BACK = ("defaults", ""), ("group", "fringe"), ("group", "back")


@pytest.fixture
def panel(app, prefs):  # noqa: F811
    adapter, ui, c = _panel(app)
    ui.set_shelf_shown(True)          # off by default (test_grooming_hide_shelf.py)
    app.processEvents()
    yield adapter, ui, c
    ui.close()


def _menu(ui):
    from PySide6.QtWidgets import QMenu
    return QMenu(ui)


def _row(ui, key) -> dict:
    from tools.fx.grooming import ui as U
    return ui._rows[key].data(U.COL_NAME, U.ROLE_ROW)


def _texts(menu) -> list[str]:
    return [a.text().split("\t")[0] for a in menu.actions() if a.text() and a.isVisible()]


def _center(ui, item):
    r = ui._tree.visualItemRect(item)
    return r.center()


def test_the_shelf_shows_the_picked_cells_buttons_and_adds_to_the_picked_row(panel) -> None:
    adapter, ui, c = panel
    c.pick_cell(*FRINGE, "skin")
    assert ui._shelf.isVisibleTo(ui) and ui._layer_tools["density"].isVisibleTo(ui)
    assert set(ui._fx_tools) == set(config.EFFECT_ADDABLE)
    c.pick_cell(*FRINGE, "guide")
    assert not ui._layer_tools["density"].isVisibleTo(ui) and ui._fx_tools["curl"].isVisibleTo(ui)
    n = len(adapter.writes)
    ui._fx_tools["curl"].click()
    assert adapter.writes[n:] == ["MONO Grooming: Add effect: Curl"]
    e = c.data().added_effects()[0]
    assert (e.kind, e.owner()) == ("curl", ("group", "fringe"))


def test_the_add_menu_searches_names_and_what_an_effect_does(panel) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from tools.fx.grooming import ui_shelf as SF
    adapter, ui, c = panel
    menu = SF.cell_menu(ui, _row(ui, BACK), "guide", _menu(ui))
    assert _texts(menu)[0] == "Add an effect to Back, 3 locks"
    assert set(menu.kinds) == set(config.EFFECT_ADDABLE)
    menu.search.setText("wav")
    assert menu.kinds["frizz"].isVisible()
    assert not menu.kinds["clump"].isVisible()
    menu.search.setText("zzz")
    assert not any(a.isVisible() for a in menu.kinds.values()) and "No effect has that name" in _texts(menu)
    menu.search.setText("cur")
    QTest.keyClick(menu.search, Qt.Key.Key_Return)             # Enter adds the lit one, on the row of the menu
    assert [(e.kind, e.owner()) for e in c.data().added_effects()] == [("curl", ("group", "back"))]


def test_each_cell_has_its_own_menu_and_several_picked_locks_stay_picked(panel) -> None:
    from tools.fx.grooming import ui_shelf as SF
    adapter, ui, c = panel
    skin = SF.cell_menu(ui, _row(ui, FRINGE), "skin", _menu(ui))
    assert _texts(skin) == ["Skin of Fringe, 2 locks", "Add density", "Add paint mask", "Add fill mask"]
    c.select_locks([3, 4])
    c.pick_cell("locks", 3, "guide", keep=True)
    assert c.selection == ("locks", (3, 4))
    menu = SF.cell_menu(ui, _row(ui, ("locks", 3)), "guide", _menu(ui))
    assert _texts(menu)[0] == "Add an effect to 2 locks"
    menu.kinds["bend"].trigger()
    assert [e.locks for e in c.data().added_effects()] == [[3, 4]]


def test_the_plus_shows_on_the_picked_row_only_on_rows_that_take_effects(panel) -> None:
    from tools.fx.grooming import ui as U
    from tools.fx.grooming import ui_stack as ST
    adapter, ui, c = panel
    c.pick_cell(*FRINGE, "guide")
    tree, item = ui._tree, ui._rows[FRINGE]
    name = tree.visualRect(tree.indexFromItem(item, U.COL_NAME))
    full = tree.visualItemRect(item)
    at = ST.plus_rect(ui.z, U.QRect(name.left(), full.top(), name.width(), full.height()))
    assert at.width() >= 24 and at.height() >= 24
    assert ST.plus_at(tree, item, at.center())
    assert not ST.plus_at(tree, item, name.topLeft())
    note = _guide_item(ui, "note", "none", FRINGE)
    assert not ST.plus_at(tree, note, _center(ui, note))


def test_a_drag_onto_a_row_moves_ctrl_copies_and_the_tag_says_it_first(panel, app) -> None:  # noqa: F811
    from tools.fx.grooming import ui_stack as ST
    adapter, ui, c = panel
    c.pick_cell(*FRINGE, "guide")
    eid = c.effects_add("curl")
    app.processEvents()
    pos = _center(ui, ui._rows[BACK])
    plan = ST.plan_effect_drop(ui._tree, pos)
    assert plan["ok"] and not plan["line"] and plan["fire"] == ("effects_move_to", eid, BACK)
    assert plan["text"] == "Move Curl to Back, 3 locks; Fringe's 2 locks lose it"
    copy = ST.plan_effect_drop(ui._tree, pos, copy=True)
    assert copy["fire"] == ("effects_copy_to", eid, BACK) and copy["text"] == "Copy Curl to Back, 3 locks"
    own = ST.plan_effect_drop(ui._tree, _center(ui, ui._rows[FRINGE]))
    assert not own["ok"] and own["text"] == "Curl already lies on Fringe"
    n = len(adapter.writes)
    ui._fire(*plan["fire"])
    assert len(adapter.writes) == n + 1 and c.data().effect(eid).owner() == ("group", "back")


def test_a_shelf_button_dropped_on_a_row_says_what_it_replaces(panel, app) -> None:  # noqa: F811
    from tools.fx.grooming import ui_stack as ST
    adapter, ui, c = panel
    c.pick_cell(*ALL, "guide")
    top = c.effects_add("frizz")
    app.processEvents()
    plan = ST.plan_effect_drop(ui._tree, _center(ui, ui._rows[FRINGE]), kind="frizz")
    assert plan["text"] == "Add Frizz to Fringe, 2 locks, in place of the one on All locks"
    ui._fire(*plan["fire"])
    d = c.data()
    low = next(e for e in d.added_effects() if e.id != top)
    assert d.replaced_on(1) == {top: low.id} and d.replaced_on(3) == {}


def test_the_effect_menu_adds_on_top_and_moves_without_dragging(panel, app) -> None:  # noqa: F811
    from tools.fx.grooming import ui_stack as ST
    adapter, ui, c = panel
    c.pick_cell(*ALL, "guide")
    top = c.effects_add("frizz")
    c.pick_cell(*FRINGE, "guide")
    low = c.effects_add("frizz")
    app.processEvents()

    def menu():
        m = _menu(ui)
        item = _guide_item(ui, SEL_EFFECT, low, c.cell_row)
        from tools.fx.grooming import ui as U
        assert ST.menu(ui, item.data(U.COL_NAME, U.ROLE_ROW), m)
        return m
    m = menu()
    act = next(a for a in m.actions() if a.text() == "Add on top instead")
    act.trigger()
    assert c.data().replaced_on(1) == {} and [e.id for e in fx_running(c, 1)] == [top, low]
    m = menu()
    assert "Replace instead" in _texts(m)
    sub = next(a.menu() for a in m.actions() if a.text() == "Move to...")
    group = next(a.menu() for a in sub.actions() if a.text() == "Back")
    next(a for a in group.actions() if a.text() == "back_01").trigger()
    assert c.data().effect(low).owner() == ("locks", (3,))
    c.effects_remove(low)
    assert [e.id for e in fx_running(c, 3)] == [top]           # the one above acts there again


def fx_running(c, lock_id: int) -> list:
    from tools.fx.grooming import effects as fx
    d = c.data()
    return [e for e in fx.running(d.effects, lock_id, d.lock(lock_id).group) if not e.base]


def test_a_cell_opens_its_tab_in_properties(panel, app) -> None:  # noqa: F811
    adapter, ui, c = panel
    c.pick_cell("locks", 1, "guide")
    app.processEvents()
    assert ui._props_tab == "effects"
    c.pick_cell("locks", 1, "skin")
    app.processEvents()
    assert ui._props_tab == "settings"


def _nests(c, eid) -> bool:
    return any("runs before it" in t for t in c.clump_size_warnings(c.data(), c.data().effect(eid)))


def test_only_a_clump_that_runs_before_it_on_a_shared_lock_is_warned_about(panel) -> None:
    """The lead's GUI check: hair_back's own Clump warned about All locks' Clump, the one it replaces."""
    _adapter, _ui, c = panel
    c.effects_add("clump", row=ALL)
    own = c.effects_add("clump", row=FRINGE)
    assert c.data().replaced_on(1) and not _nests(c, own)               # replaced there: it does not run
    other = c.effects_add("clump", row=BACK)
    assert not _nests(c, other)                                         # Fringe's is on other locks
    c.effects_on_top(own, True)
    assert _nests(c, own) and not _nests(c, other)                      # on top: both run, the sizes are the same


def test_a_move_names_the_locks_that_lose_it(panel) -> None:
    _adapter, ui, c = panel
    c.effects_add("clump", row=ALL)
    eid = c.effects_add("clump", row=FRINGE)
    said = []
    ui.set_message = lambda text, error=False: said.append(text)
    want = " to Back, 3 locks, in place of the one on All locks; Fringe's 2 locks lose it"
    assert c.effect_drop(eid, BACK)["text"] == "Move Clump" + want
    assert c.effects_move_to(eid, BACK) and said[-1] == "Moved Clump" + want + " (Ctrl+Z takes it back)"
    first = next(lk for lk in c.data().locks if lk.group == "back")
    assert c.effect_drop(eid, ("locks", first.id))["text"].endswith("; Back's other 2 locks lose it")
    assert c.effects_move_to(eid, ("locks", first.id))
    assert c.effect_drop(eid, FRINGE)["text"].endswith(f"; {first.name} loses it")


def test_the_note_of_a_lock_says_what_runs_and_its_tooltip_the_rest(panel) -> None:
    """Cut at 1150 px: "Clump from All locks replaced; + 1 from h..."."""
    _adapter, _ui, c = panel
    c.effects_add("clump", row=ALL)
    c.effects_add("clump", row=FRINGE)
    note, = c.guide_rows(c.data(), "locks", 1)
    assert note["name"] == "+ 1 from Fringe"
    assert note["tip"].startswith("+ 1 from Fringe; Clump from All locks replaced. ")
    own = next(r for r in c.guide_rows(c.data(), "group", "fringe") if r["kind"] == "note")
    assert own["name"] == "Clump replaced" and own["tip"].startswith("Clump from All locks replaced. ")
