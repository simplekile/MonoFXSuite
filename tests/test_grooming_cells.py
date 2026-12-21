"""A5 (note 63, the user's pick "A5", 2026-12-07): each lock row's Skin and Guide cells (`cells.CellsMixin`) and the
tree that shows them (`ui_stack.py`)."""

from __future__ import annotations

from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl
from tools.fx.grooming.effects_panel import SEL_EFFECT, SEL_EFFECT_MASK

from test_grooming_controller import app, prefs  # noqa: F401  (pytest fixtures)
from test_grooming_effects_panel import _guide_item, _panel, env  # noqa: F401


def _row(view, kind, rid) -> dict:
    rows = view.tree_rows if hasattr(view, "tree_rows") else view.trees[-1]
    for r in rows:
        for x in [r] + list(r.get("children", [])):
            if x["kind"] == kind and x["id"] == rid:
                return x
    raise KeyError((kind, rid))


def _rows(c) -> dict:
    out = {}
    for r in c.tree_rows(c.data()):
        for x in [r] + list(r.get("children", [])):
            out[(x["kind"], x["id"])] = x
    return out


def test_every_lock_row_has_two_cells_skin_by_default(env) -> None:
    adapter, view, c = env
    rows = _rows(c)
    for key in ((ctl.SEL_DEFAULTS, ""), (ctl.SEL_GROUP, "fringe"), (ctl.SEL_LOCKS, 1)):
        assert rows[key]["cell"] == "skin" and not rows[key]["cell_cur"] and "guide" not in rows[key]
    assert rows[(ctl.SEL_DEFAULTS, "")]["strand"] == "many" and rows[(ctl.SEL_LOCKS, 1)]["strand"] == "plain"
    assert c.stack_target()["cell"] == ""


def test_pick_cell_selects_the_row_and_opens_its_guide_stack(env) -> None:
    adapter, view, c = env
    n = len(adapter.writes)
    c.pick_cell(ctl.SEL_LOCKS, 1, "guide")
    assert c.selection == (ctl.SEL_LOCKS, (1,))
    rows = _rows(c)
    lock = rows[(ctl.SEL_LOCKS, 1)]
    assert lock["cell"] == "guide" and lock["cell_cur"]
    assert [r["id"] for r in lock["guide"]] == ["none"]                  # a new groom: no effect, one quiet line
    assert all(r["owner"] == (ctl.SEL_LOCKS, 1) for r in lock["guide"])
    assert rows[(ctl.SEL_LOCKS, 2)]["cell"] == "skin"                    # each row keeps its own cell
    assert c.stack_target() == {"kind": ctl.SEL_LOCKS, "id": 1, "cell": "guide", "name": "fringe_01"}
    assert len(adapter.writes) == n                                      # view state: nothing written, no undo step


def test_a_rows_guide_stack_holds_its_own_effects_and_says_what_reaches_it(env) -> None:
    adapter, view, c = env
    c.pick_cell(ctl.SEL_GROUP, "fringe", "guide")
    curl = c.effects_add("curl")                       # added on the fringe group: its scope is the group
    assert c.data().effect(curl).scope == "group"
    c.pick_cell(ctl.SEL_LOCKS, 3, "guide")             # back_01 is not in the fringe
    ids = [r["id"] for r in _rows(c)[(ctl.SEL_LOCKS, 3)]["guide"]]
    assert curl not in ids
    c.pick_cell(ctl.SEL_LOCKS, 1, "guide")
    note, = _rows(c)[(ctl.SEL_LOCKS, 1)]["guide"]
    assert note["kind"] == "note" and note["name"] == "+ 1 from Fringe" and note["go"] == (ctl.SEL_GROUP, "fringe")
    c.pick_cell(ctl.SEL_GROUP, "fringe", "guide")
    assert [r["id"] for r in _rows(c)[(ctl.SEL_GROUP, "fringe")]["guide"]] == [curl]
    assert _rows(c)[(ctl.SEL_LOCKS, 1)]["strand"] == "curl"   # the Guide cell says what the effects do
    all_ids = [r["id"] for r in _rows(c)[(ctl.SEL_DEFAULTS, "")]["guide"]] if c.cell_of("defaults", "") == "guide" \
        else None
    assert all_ids is None                              # All locks is still on Skin


def test_an_effect_added_on_a_lock_row_takes_that_lock(env) -> None:
    adapter, view, c = env
    c.pick_cell(ctl.SEL_LOCKS, 4, "guide")
    eid = c.effects_add("kink")
    e = c.data().effect(eid)
    assert e.scope == "locks" and list(e.locks) == [4]


def test_selecting_a_stack_row_makes_its_owner_the_target(env) -> None:
    adapter, view, c = env
    c.pick_cell(ctl.SEL_LOCKS, 2, "guide")
    frizz = c.effects_add("frizz")
    c.pick_cell(ctl.SEL_GROUP, "back", "skin")
    c.select_in_stack(ctl.SEL_LOCKS, 2, SEL_EFFECT, (frizz,))
    assert c.selection == (SEL_EFFECT, (frizz,))
    assert c.stack_target()["kind"] == ctl.SEL_LOCKS and c.stack_target()["cell"] == "guide"
    assert c.reach_from == (ctl.SEL_LOCKS, (2,))
    assert c.cell_of(ctl.SEL_GROUP, "back") == "skin"   # the group keeps its own cell


def test_section_opens_for_the_selected_row_and_goes_back_to_it(env) -> None:
    adapter, view, c = env
    c.select(ctl.SEL_LOCKS, (3,))
    c.section_open()
    assert c.selection == (SEL_EFFECT, (config.EFFECT_BASE_IDS["section"],))
    assert c.reach_from == (ctl.SEL_LOCKS, (3,)) and c.cell_of(ctl.SEL_LOCKS, 3) == "skin"   # no stack row: Shape's page
    c.section_back()
    assert c.selection == (ctl.SEL_LOCKS, (3,))


def test_masks_under_an_effect_carry_the_owner(env) -> None:
    adapter, view, c = env
    c.pick_cell(ctl.SEL_DEFAULTS, "", "guide")
    eid = c.effects_add("curl")
    c.effects_mask_add("fill", eid)
    guide = _rows(c)[(ctl.SEL_DEFAULTS, "")]["guide"]
    row = next(r for r in guide if r["id"] == eid)
    assert row["masks"] and row["masks"][0]["kind"] == SEL_EFFECT_MASK and row["masks"][0]["owner"] == ("defaults", "")


# ---------------------------------------------------------------------------
# The tree, offscreen
# ---------------------------------------------------------------------------
def test_tree_cells_switch_the_stack_and_the_toolbar(app, prefs) -> None:  # noqa: F811
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from tools.fx.grooming import ui as U
    from tools.fx.grooming import ui_stack as ST
    adapter, ui, c = _panel(app)
    ui.set_shelf_shown(True)
    app.processEvents()
    try:
        tree = ui._tree
        lock = ui._rows[(ctl.SEL_LOCKS, 1)]
        name = tree.visualRect(tree.indexFromItem(lock, U.COL_NAME))
        rect = tree.visualItemRect(lock)
        cells = ST.cell_rects(ui.z, U.QRect(name.left(), rect.top(), name.width(), rect.height()))
        assert ST.cell_at(tree, lock, cells["guide"].center()) == "guide"
        assert ST.cell_at(tree, lock, cells["skin"].center()) == "skin"
        grp = ui._rows[(ctl.SEL_GROUP, lock.data(U.COL_NAME, U.ROLE_ROW).get("group") or next(k[1] for k in ui._rows if k[0] == ctl.SEL_GROUP))]
        gname = tree.visualRect(tree.indexFromItem(grp, U.COL_NAME))
        grect = U.QRect(gname.left(), tree.visualItemRect(grp).top(), gname.width(), tree.visualItemRect(grp).height())
        gcells = ST.cell_rects(ui.z, grect, grp.data(U.COL_NAME, U.ROLE_ROW))   # a group: its folder first
        assert gcells["skin"].left() == ST.cell_rects(ui.z, grect)["skin"].left() + ST.lead_px(ui.z, {"kind": ctl.SEL_GROUP})
        assert ST.cell_at(tree, grp, gcells["skin"].center()) == "skin" and ST.cell_at(tree, grp, gcells["guide"].center()) == "guide"
        p = QPointF(cells["guide"].center())
        ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, p, p, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier)
        assert ST.press(tree, ev)
        for _ in range(3):
            app.processEvents()
        lock = ui._rows[(ctl.SEL_LOCKS, 1)]
        assert lock.isExpanded() and ui._stack_cell == "guide" and ui._stack_owner == (ctl.SEL_LOCKS, 1)
        assert _guide_item(ui, "note", "none", (ctl.SEL_LOCKS, 1)) is not None
        assert ui._fx_tools["frizz"].isVisibleTo(ui) and not ui._layer_tools["density"].isVisibleTo(ui)
        assert ui._stack_on.text().endswith("to fringe_01") or "Guide" in ui._stack_on.text()
        assert ui._fx_data[1]["target"] == "fringe_01"
        c.pick_cell(ctl.SEL_LOCKS, 1, "skin")
        app.processEvents()
        assert ui._layer_tools["density"].isVisibleTo(ui) and not ui._fx_tools["frizz"].isVisibleTo(ui)
        assert _guide_item(ui, "note", "none", (ctl.SEL_LOCKS, 1)) is None
        # rows: a lock 36 px, a stack row 30, a mask 24 (at scale 1)
        assert ST.row_px({"kind": ctl.SEL_LOCKS}) == 36 and ST.row_px({"kind": SEL_EFFECT}) == 30
        assert ST.row_px({"kind": SEL_EFFECT_MASK}) == 24 and ST.row_px({"kind": "layer", "layer": "paint"}) == 24
        ST.collapse_all(ui)
        assert not ui._rows[(ctl.SEL_GROUP, "fringe")].isExpanded()
    finally:
        ui.close()


def test_a_group_cell_click_keeps_the_fold_a_lock_cell_opens_its_stack(env) -> None:
    """t147 (the user's report): a click on a group's Skin or Guide cell opened the group (its locks showed); a group's
    fold is the artist's. A lock row still opens its stack on a pick."""
    adapter, view, c = env
    opened = []
    view.open_row = lambda key: opened.append(tuple(key))
    c.pick_cell(ctl.SEL_GROUP, "fringe", "skin")
    c.pick_cell(ctl.SEL_GROUP, "fringe", "guide")
    c.pick_cell(ctl.SEL_DEFAULTS, "", "guide")
    assert opened == []
    c.pick_cell(ctl.SEL_LOCKS, 1, "guide")
    assert opened == [(ctl.SEL_LOCKS, 1)]
