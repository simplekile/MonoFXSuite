"""t145: the Goat's GUI findings 6-20 (v0.3 patch): missing locks in batch, Give settings, isolate guard, menus."""
from __future__ import annotations

import pytest

from tools.fx.grooming import controller as ctl
from tools.fx.grooming import points_keys as pk
from tools.fx.grooming.model import GroomData, Lock, Orphan

from test_grooming_controller import FakeAdapter, RecordingView


@pytest.fixture
def env():
    adapter = FakeAdapter()
    data = adapter.read_data(None)
    data.orphans += [Orphan(id=10, name="back_older", group="back"), Orphan(id=11, name="fringe_old", group="fringe")]
    data.id_high = max(data.id_high, 11)
    adapter.write_data(None, data, "setup")
    adapter.writes.clear()
    view = RecordingView()
    c = ctl.GroomController(adapter, view, adapter.node)
    return adapter, view, c


def test_delete_orphans_is_one_undo_step_with_a_result_line(env) -> None:
    adapter, view, c = env
    assert c.delete_orphans([9, 10])
    assert [o.id for o in adapter.read_data(None).orphans] == [11]
    assert len(adapter.writes) == 1
    text = view.messages[-1][0]
    assert "2 missing locks" in text and "Ctrl+Z" in text


def test_delete_one_orphan_still_names_it(env) -> None:
    adapter, view, c = env
    assert c.delete_orphan(9)
    assert "back_old" in view.messages[-1][0]
    assert [o.id for o in adapter.read_data(None).orphans] == [10, 11]


def test_delete_all_missing(env) -> None:
    adapter, view, c = env
    assert c.delete_all_orphans()
    assert adapter.read_data(None).orphans == [] and len(adapter.writes) == 1
    assert not c.delete_all_orphans()


def test_several_missing_selected_show_one_properties_for_all(env) -> None:
    _adapter, view, c = env
    c.select(ctl.SEL_ORPHAN, (9, 10))
    assert view.props["orphan_ids"] == [9, 10] and "2 missing locks" in view.props["title"]
    assert view.props["targets"] == []


def test_give_targets_offer_new_or_unsure_same_group_nearest_first() -> None:
    data = GroomData(asset="a", locks=[
        Lock(id=1, name="far_new", group="back", match="new", root=(10.0, 0.0, 0.0)),
        Lock(id=2, name="near_new", group="back", match="new", root=(1.0, 0.0, 0.0)),
        Lock(id=3, name="other_group_new", group="fringe", match="new", root=(0.5, 0.0, 0.0)),
        Lock(id=4, name="ok_lock", group="back", root=(0.1, 0.0, 0.0)),
        Lock(id=5, name="unsure", group="back", match="unsure", root=(20.0, 0.0, 0.0)),
    ])
    o = Orphan(id=9, name="gone", group="back", root=(0.0, 0.0, 0.0))
    got = ctl.GroomController.give_targets(data, o)
    offer = [t[1] for t in got if t[3] == "offer"]
    other = [t[1] for t in got if t[3] == "other"]
    assert offer == ["near_new", "far_new", "unsure", "other_group_new"]
    assert other == ["ok_lock"]


def test_give_settings_merges_and_says_what_it_replaced() -> None:
    adapter = FakeAdapter()
    data = adapter.read_data(None)
    data.lock(4).overrides = {"depth_mult": 0.1, "width_mult": 0.5}
    adapter.write_data(None, data, "setup")
    view = RecordingView()
    c = ctl.GroomController(adapter, view, adapter.node)
    assert c.reassign_orphan(9, 4)
    assert adapter.read_data(None).lock(4).overrides == {"depth_mult": 0.3, "width_mult": 0.5}
    text = view.messages[-1][0]
    assert "replaced" in text


def test_isolate_of_locks_that_are_gone_ends(env) -> None:
    adapter, view, c = env
    calls = []
    adapter.isolate_ids = lambda node: [99]
    adapter.set_isolate = lambda node, ids: calls.append(ids)
    c.refresh()
    assert c.isolated is None and calls[-1] is None


def test_orphan_root_round_trips_and_old_json_is_unchanged() -> None:
    old = GroomData(asset="a", orphans=[Orphan(id=1, name="x", group="g")])
    assert '"root"' not in old.to_json()
    new = GroomData(asset="a", orphans=[Orphan(id=1, name="x", group="g", root=(1.0, 2.0, 3.0))])
    back = GroomData.from_json(new.to_json())
    assert tuple(back.orphans[0].root) == (1.0, 2.0, 3.0)
    lk = Lock(id=3, name="l", group="g", root=(0.5, 0.5, 0.5))
    assert tuple(Orphan.from_lock(lk).root) == (0.5, 0.5, 0.5)


def test_menu_items_per_step() -> None:
    sel, edit = pk.step_item_ids(pk.STEP_SELECT), pk.step_item_ids(pk.STEP_EDIT)
    assert "tool_draw" in sel and "tool_draw" in edit
    assert sel != edit
    # t164 (menu A): the ids are the items and the submenus / strips holding them
    assert {i for i, _t, _k in pk.menu_items(pk.STEP_SELECT)} <= sel and "menu_tools" in sel
    assert "handle_mode" in edit and "handle_mode" not in sel


def test_keys_list_says_where_i_isolates() -> None:
    """t145 said I is panel only; since t164 I over the viewport isolates too while Edit points is on."""
    text = " ".join(str(x) for x in ctl.SHORTCUTS) if hasattr(ctl, "SHORTCUTS") else ""
    assert "in the panel and over the viewport while edit points is on" in text.lower()
