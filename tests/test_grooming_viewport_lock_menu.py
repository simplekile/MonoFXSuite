"""The viewport right-click menu of Edit points gets the panel tree's lock actions (the user's pick, relayed by lead
105, 2026-12-12: lock actions only; group Rename / Color / Delete / Include stay in the tree). Each item calls the
controller's own action, the one the tree's `ui_menus.lock_menu` fires, so undo and the result line are the tree's.
Houdini's `ViewerStateMenu` is fixed when the state is bound: Move to group › and Whorl › Add to › are fixed slots that
`onMenuPreOpen` labels with the groom's groups / whorls and hides past their count (`pk.lock_menu_states`)."""
from __future__ import annotations

import importlib
import sys
import types

import pytest

from tools.fx.grooming import config
from tools.fx.grooming import points_keys as pk
from tools.fx.grooming.model import Lock, Measured

DRAWN = dict(source=config.SOURCE_DRAWN)


def _sub(nodes, ident):
    for n in nodes:
        if n != pk.MENU_SEP and n[0] == "menu":
            if n[1] == ident:
                return n
            got = _sub(n[3], ident)
            if got is not None:
                return got
    return None


def _ids(nodes):
    return [n[1] for n in nodes if n != pk.MENU_SEP]


GROUPS = [("main", "main"), ("back", "Back hair"), ("fringe", "Fringe")]
WHORLS = [{"id": 1, "name": "crown", "locks": [1, 2]}, {"id": 2, "name": "nape", "locks": [7]}]


def _lock(i, group="main", **kw):
    return Lock(id=i, name=f"hair_{i:02d}", group=group, **kw)


def _measured():
    return Measured.__new__(Measured)       # only "is there a record" matters to the menu


# ---------------------------------------------------------------------------
# the template
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("step", [pk.STEP_SELECT, pk.STEP_EDIT])
def test_the_lock_actions_are_in_lock_settings_and_hair_in_both_steps(step) -> None:
    """Lead 105 / the user ("de y sap xep", 2026-12-12): grouped by what the artist does. Lock > the lock as a thing
    and its shape; Settings > its settings; Hair > whether and how it grows hair."""
    layout = pk.menu_layout(step)
    lock = _sub(layout, pk.LOCK_MENU)
    assert _ids(lock[3]) == ["op_duplicate", "op_copy", "op_paste_lock", "op_paste_shape", "hair_reset_shape"]
    settings = _sub(layout, pk.SETTINGS_MENU)
    assert _ids(settings[3]) == ["lock_copy_settings", "lock_paste_settings", "lock_reset_settings", pk.MOVE_MENU,
                                 pk.WHORL_MENU, "hair_confirm"]
    assert settings[3].count(pk.MENU_SEP) == 2
    hair = _sub(layout, pk.HAIR_MENU)
    assert _ids(hair[3]) == ["hair_exclude", "hair_flip", "hair_measure", "hair_measure_again", "hair_card_draw",
                             "hair_card_measure"]      # t250: a lock drawn from its card, Measure from its card
    move = _sub(layout, pk.MOVE_MENU)
    assert _ids(move[3]) == [f"move_{k}" for k in range(pk.MOVE_SLOTS)] + ["move_new"]
    whorl = _sub(layout, pk.WHORL_MENU)
    assert _ids(whorl[3]) == ["whorl_make", pk.WHORL_ADD_MENU, "whorl_remove", "whorl_delete"]
    assert _ids(_sub(layout, pk.WHORL_ADD_MENU)[3]) == [f"whorl_add_{k}" for k in range(pk.WHORL_SLOTS)]
    display = _sub(layout, pk.DISPLAY_MENU)
    assert _ids(display[3]) == ["display_auto", "display_mesh", "display_guide", "display_hair_preview",
                                "display_hair"]
    labels = pk.menu_labels(step)
    assert labels["lock_copy_settings"] == "Copy settings" and labels["lock_reset_settings"] == "Reset settings"
    assert labels["hair_measure"] == "Measure from the mesh" and labels[pk.SETTINGS_MENU] == "Settings"
    assert labels["hair_measure_again"] == "Measure again from the mesh"
    assert labels["hair_confirm"] == "Confirm match" and labels[pk.MOVE_MENU] == "Move to group"
    assert labels[pk.WHORL_MENU] == "Whorl" and labels["move_new"] == "New group"
    assert labels["display_auto"] == "Node display" and labels["display_hair_preview"] == "Hair preview"
    assert labels["pick_group"] == "Pick its group"
    assert {"hair_measure", "move_3", "whorl_add_0", "display_hair", "pick_group"} <= pk.step_item_ids(step)


def test_the_top_level_is_grouped_by_what_the_artist_does() -> None:
    """Edit: shaping the handles, picking, view, the lock's submenus, Remove, tools. Select: the same blocks, with
    Edit the picked locks where Edit's shape items are (no block empty in a step: no two separators together)."""
    edit = [_ids(b) for b in pk.menu_blocks(pk.STEP_EDIT)]
    sel = [_ids(b) for b in pk.menu_blocks(pk.STEP_SELECT)]
    assert edit == [
        ["handle_mode", "redraw_next", "menu_handles", "menu_orient", "reset_tilt", "reset_section"],
        ["pick_all", "pick_group", "pick_no_handle", "pick_through"],
        ["view_isolate", "view_hide", "view_frame", pk.DISPLAY_MENU],
        [pk.LOCK_MENU, pk.SETTINGS_MENU, pk.HAIR_MENU],
        ["op_remove"],
        ["menu_tools", "select"]]
    assert sel == [
        ["edit"],
        ["pick_all", "pick_group", "pick_none", "pick_through"],
        ["view_isolate", "view_hide", "view_frame", pk.DISPLAY_MENU],
        [pk.LOCK_MENU, pk.SETTINGS_MENU, pk.HAIR_MENU],
        ["op_remove"],
        ["menu_tools"]]


def test_no_hotkey_for_pick_its_group() -> None:
    """G is Houdini's in the viewer (next group, home selection), Shift+G grows the selection: no free key."""
    keys = {i: k for i, _t, k in pk.menu_items(pk.STEP_SELECT) + pk.menu_items(pk.STEP_EDIT)}
    assert keys["pick_group"] == ""


def test_each_new_item_asks_for_the_panels_lock_action() -> None:
    for item in ("pick_group", "lock_copy_settings", "lock_paste_settings", "lock_reset_settings", "move_0", "move_new",
                 "hair_confirm", "hair_measure", "hair_measure_again", "whorl_make", "whorl_add_2", "whorl_remove",
                 "whorl_delete", "display_auto", "display_hair"):
        assert pk.menu_fields(item) == {"lock_menu": item}, item
    assert pk.menu_fields("hair_exclude") == {"hair": "exclude"}           # the state's own, as before
    assert pk.menu_fields("op_copy") == {"op": "copy"}
    assert pk.menu_fields(f"move_{pk.MOVE_SLOTS}") == {}                   # no such slot


# ---------------------------------------------------------------------------
# what the menu shows for the picked locks (`onMenuPreOpen`)
# ---------------------------------------------------------------------------
def test_measure_shows_as_the_tree_decides() -> None:
    fresh, again, drawn = _lock(1), _lock(2, measured=_measured()), _lock(3, **DRAWN)
    st = pk.lock_menu_states([fresh, drawn], GROUPS, WHORLS, "")
    assert st["hair_measure"]["visible"] and st["hair_measure"]["enable"]
    assert not st["hair_measure_again"]["visible"]
    st = pk.lock_menu_states([again], GROUPS, WHORLS, "")
    assert not st["hair_measure"]["visible"] and st["hair_measure_again"]["visible"]
    st = pk.lock_menu_states([fresh, again], GROUPS, WHORLS, "")
    assert st["hair_measure"]["visible"] and st["hair_measure_again"]["visible"]
    st = pk.lock_menu_states([drawn], GROUPS, WHORLS, "")                 # a drawn lock is never measured
    assert not st["hair_measure"]["visible"] and not st["hair_measure_again"]["visible"]


def test_confirm_match_only_for_unsure_or_new_locks() -> None:
    assert not pk.lock_menu_states([_lock(1)], GROUPS, WHORLS, "")["hair_confirm"]["enable"]
    assert pk.lock_menu_states([_lock(1), _lock(2, match="unsure")], GROUPS, WHORLS, "")["hair_confirm"]["enable"]
    assert pk.lock_menu_states([_lock(2, match="new")], GROUPS, WHORLS, "")["hair_confirm"]["enable"]


def test_include_in_hair_when_every_picked_lock_is_excluded() -> None:
    out = pk.lock_menu_states([_lock(1, excluded=True), _lock(2, excluded=True)], GROUPS, WHORLS, "")
    assert out["hair_exclude"]["label"] == "Include in hair"
    some = pk.lock_menu_states([_lock(1, excluded=True), _lock(2)], GROUPS, WHORLS, "")
    assert some["hair_exclude"]["label"] == "Exclude from hair"


def test_paste_settings_names_the_copied_lock_and_is_off_before_a_copy() -> None:
    st = pk.lock_menu_states([_lock(1)], GROUPS, WHORLS, "")
    assert st["lock_paste_settings"] == {"enable": False, "label": "Paste settings", "visible": True}
    st = pk.lock_menu_states([_lock(1)], GROUPS, WHORLS, "hair_09")
    assert st["lock_paste_settings"]["enable"] and st["lock_paste_settings"]["label"] == "Paste settings of hair_09"
    assert st["lock_copy_settings"]["enable"] and st["lock_reset_settings"]["enable"]


def test_move_to_group_slots_carry_the_groups_and_the_current_one_is_off() -> None:
    st = pk.lock_menu_states([_lock(1, "back"), _lock(2, "back")], GROUPS, WHORLS, "")
    assert [st[f"move_{k}"]["label"] for k in range(3)] == ["main", "Back hair", "Fringe"]
    assert [st[f"move_{k}"]["enable"] for k in range(3)] == [True, False, True]       # already in Back hair
    assert all(not st[f"move_{k}"]["visible"] for k in range(3, pk.MOVE_SLOTS))
    mixed = pk.lock_menu_states([_lock(1, "back"), _lock(2, "main")], GROUPS, WHORLS, "")
    assert all(mixed[f"move_{k}"]["enable"] for k in range(3))
    assert st["move_new"]["enable"]


def test_more_groups_than_slots_say_where_the_rest_are() -> None:
    many = [(f"g{i}", f"group {i}") for i in range(pk.MOVE_SLOTS + 5)]
    st = pk.lock_menu_states([_lock(1, "g0")], many, [], "")
    last = st[f"move_{pk.MOVE_SLOTS - 1}"]
    assert last["visible"] and not last["enable"] and "6 more" in last["label"] and "panel" in last["label"]
    assert st[f"move_{pk.MOVE_SLOTS - 2}"]["label"] == f"group {pk.MOVE_SLOTS - 2}"


def test_whorl_slots_follow_the_whorls() -> None:
    st = pk.lock_menu_states([_lock(1), _lock(3)], GROUPS, WHORLS, "")
    assert st["whorl_make"]["label"] == "Make whorl of 2 locks"
    assert st[pk.WHORL_ADD_MENU]["visible"]
    assert [st[f"whorl_add_{k}"]["label"] for k in range(2)] == ["crown", "nape"]
    assert all(not st[f"whorl_add_{k}"]["visible"] for k in range(2, pk.WHORL_SLOTS))
    assert st["whorl_remove"]["enable"]                    # lock 1 is in crown
    assert st["whorl_delete"]["visible"] and st["whorl_delete"]["label"] == "Delete crown"
    inside = pk.lock_menu_states([_lock(1), _lock(2)], GROUPS, WHORLS, "")
    assert not inside["whorl_add_0"]["enable"] and inside["whorl_add_1"]["enable"]   # already in crown
    none = pk.lock_menu_states([_lock(3)], GROUPS, [], "")
    assert not none[pk.WHORL_ADD_MENU]["visible"] and not none["whorl_remove"]["enable"]
    assert not none["whorl_delete"]["visible"]


def test_display_ticks_the_locks_own_look() -> None:
    st = pk.lock_menu_states([_lock(1, display="guide")], GROUPS, WHORLS, "")
    assert st["display_guide"]["value"] is True and st["display_auto"]["value"] is False
    st = pk.lock_menu_states([_lock(1)], GROUPS, WHORLS, "")
    assert st["display_auto"]["value"] is True
    mixed = pk.lock_menu_states([_lock(1, display="hair"), _lock(2)], GROUPS, WHORLS, "")
    assert not any(mixed[f"display_{m}"]["value"] for m in ("auto", "mesh", "guide", "hair_preview", "hair"))


def test_no_lock_turns_every_panel_action_off() -> None:
    st = pk.lock_menu_states([], GROUPS, WHORLS, "hair_09")
    for item in ("lock_copy_settings", "lock_paste_settings", "lock_reset_settings", "hair_confirm", "whorl_make",
                 "move_new", "display_hair", pk.MOVE_MENU, pk.WHORL_MENU, pk.DISPLAY_MENU):
        assert st[item]["enable"] is False, item


# ---------------------------------------------------------------------------
# which controller action an item calls (the tree's `ui_menus.lock_menu` fires the same)
# ---------------------------------------------------------------------------
def _calls(item, locks, primary=None):
    return pk.lock_menu_calls(item, locks, GROUPS, WHORLS, primary)


def test_items_call_the_trees_controller_actions() -> None:
    a, b = _lock(1, "back"), _lock(3, "main", match="unsure")
    assert _calls("lock_copy_settings", [a, b], primary=3) == [("copy_settings", (3,))]
    assert _calls("lock_copy_settings", [a, b]) == [("copy_settings", (1,))]
    assert _calls("lock_paste_settings", [a, b]) == [("paste_settings", ("locks", [1, 3]))]
    assert _calls("lock_reset_settings", [a, b]) == [("select", ("locks", (1, 3))), ("reset_settings", ())]
    assert _calls("move_2", [a, b]) == [("move_to_group", ([1, 3], "fringe"))]
    assert _calls("move_new", [a, b]) == [("new_group_for", ([1, 3],))]
    assert _calls("hair_confirm", [a, b]) == [("confirm_matches", ([3],))]
    assert _calls("whorl_make", [a, b]) == [("edit_whorls", ("make", [1, 3]))]
    assert _calls("whorl_add_1", [a, b]) == [("edit_whorls", ("add", [1, 3], 2))]
    assert _calls("whorl_remove", [a, b]) == [("edit_whorls", ("remove", [1]))]
    assert _calls("whorl_delete", [a, b]) == [("edit_whorls", ("delete", [], 1))]
    assert _calls("display_auto", [a, b]) == [("set_row_display", ("locks", [1, 3], None))]
    assert _calls("display_hair_preview", [a]) == [("set_row_display", ("locks", [1], "hair_preview"))]


def test_measure_calls_split_fresh_and_measured_locks() -> None:
    fresh, again, drawn = _lock(1), _lock(2, measured=_measured()), _lock(3, **DRAWN)
    assert _calls("hair_measure", [fresh, again, drawn]) == [("measure_locks", ([1],))]
    assert _calls("hair_measure_again", [fresh, again, drawn]) == [("measure_again", ([2],))]


def test_nothing_to_act_on_calls_nothing() -> None:
    assert _calls("hair_confirm", [_lock(1)]) == []
    assert _calls("lock_copy_settings", []) == []
    assert _calls("move_9", [_lock(1)]) == []          # an empty slot
    assert _calls("whorl_remove", [_lock(5)]) == []
    assert _calls("nope", [_lock(1)]) == []


# ---------------------------------------------------------------------------
# the workspace runs them on the panel's controller
# ---------------------------------------------------------------------------
@pytest.fixture
def gw(monkeypatch):
    said = []
    fake = types.ModuleType("hou")
    fake.session = types.SimpleNamespace()
    fake.ui = types.SimpleNamespace(setStatusMessage=lambda text, *a, **k: said.append(text))
    fake.severityType = types.SimpleNamespace(Warning=1, Message=0)
    monkeypatch.setitem(sys.modules, "hou", fake)
    monkeypatch.delitem(sys.modules, "apps.houdini.grooming_workspace", raising=False)
    mod = importlib.import_module("apps.houdini.grooming_workspace")
    yield mod, said
    sys.modules.pop("apps.houdini.grooming_workspace", None)


def test_menu_calls_run_the_controllers_own_actions(gw, monkeypatch) -> None:
    mod, said = gw
    ran = []

    class C:
        node = object()
        view = mod.StatusView()

        def select(self, kind, ids=()):
            ran.append(("select", kind, ids))

        def reset_settings(self):
            ran.append(("reset_settings",))
            self.view.set_message("Settings reset on hair_01")
            return True

    monkeypatch.setattr(mod, "controller", lambda: C())
    monkeypatch.setattr(mod, "_panels", lambda: [])
    assert mod.menu_calls([("select", ("locks", (1,))), ("reset_settings", ())]) is True
    assert ran == [("select", "locks", (1,)), ("reset_settings",)]
    assert said == ["MONO Grooming: Settings reset on hair_01"]
    with pytest.raises(KeyError):
        mod.menu_calls([("delete_group", ("main",))])       # group actions stay in the tree


def test_menu_calls_without_a_node_say_so(gw, monkeypatch) -> None:
    mod, said = gw
    monkeypatch.setattr(mod, "controller", lambda: None)
    assert mod.menu_calls([("measure_locks", ([1],))]) is False and said


# ---------------------------------------------------------------------------
# the state: preopen states and the action's routing
# ---------------------------------------------------------------------------
@pytest.fixture()
def S(monkeypatch):
    from unittest import mock
    monkeypatch.setitem(sys.modules, "hou", sys.modules.get("hou") or mock.MagicMock())
    from apps.houdini import grooming_points_state as S
    return S


class _Data:
    def __init__(self, locks, groups=GROUPS, whorls=()):
        self.locks = locks
        self.groups = [types.SimpleNamespace(id=g, name=n) for g, n in groups]
        self.whorls = [types.SimpleNamespace(id=w["id"], name=w["name"], locks=w["locks"]) for w in whorls]

    def lock(self, i):
        return next((lk for lk in self.locks if lk.id == i), None)

    def group(self, gid):
        return next((g for g in self.groups if g.id == gid), None)


def _state(S, data, picks=(), hover=None):
    st = S.PointsTool.__new__(S.PointsTool)
    st.node = object()
    st.picks = pk.Picks(list(picks))
    st.hover = hover
    return st


def test_the_state_defers_the_controller_call(S, monkeypatch) -> None:
    data = _Data([_lock(1), _lock(2, measured=_measured())], whorls=WHORLS)
    monkeypatch.setattr(S, "_ga", lambda: types.SimpleNamespace(read_data=lambda node: data))
    later, sent = [], []
    monkeypatch.setattr(S, "_defer", later.append)
    import apps.houdini.grooming_workspace as gw_mod
    monkeypatch.setattr(gw_mod, "menu_calls", lambda calls: sent.append(calls) or True)
    st = _state(S, data, picks=[1, 2])
    st.menu_panel_action("hair_measure")
    assert sent == [] and len(later) == 1                 # never inside the state's own callback
    later[0]()
    assert sent == [[("measure_locks", ([1],))]]
    st = _state(S, data, hover=("lock", 2))               # none picked: the lock under the mouse
    st.menu_panel_action("lock_copy_settings")
    later[-1]()
    assert sent[-1] == [("copy_settings", (2,))]


def test_the_state_routes_the_new_items_and_fills_their_states(S, monkeypatch) -> None:
    data = _Data([_lock(1, "back", match="new")], whorls=WHORLS)
    monkeypatch.setattr(S, "_ga", lambda: types.SimpleNamespace(read_data=lambda node: data))
    monkeypatch.setattr(S, "_settings_source", lambda: "hair_07")
    st = _state(S, data, picks=[1])
    states = {i: {} for i in pk.menu_node_ids()}
    st._menu_lock_states(states)
    assert states["lock_paste_settings"]["label"] == "Paste settings of hair_07"
    assert states["move_1"]["label"] == "Back hair" and states["move_1"]["enable"] is False
    assert states["hair_confirm"]["enable"] is True and states["hair_measure"]["visible"] is True
    acted = []
    monkeypatch.setattr(S.PointsTool, "menu_panel_action", lambda self, item: acted.append(item))
    monkeypatch.setattr(S.pk, "STATE", pk.ToolRecord())
    pk.update(S.pk.STATE, tool=pk.TOOL_POINTS, step=pk.STEP_SELECT)
    st.cur = st.hdrag = None
    st.onMenuAction({"menu_item": "move_2"})
    assert acted == ["move_2"]


def test_move_to_group_lists_the_trees_groups(S) -> None:
    """The tree's order: the data's groups, then groups only the locks name; Deleted locks never."""
    data = _Data([_lock(1, "zz_loose"), _lock(2, config.DELETED_GROUP)],
                 groups=GROUPS + [(config.DELETED_GROUP, "Deleted locks")])
    assert S._menu_groups(data) == GROUPS + [("zz_loose", "zz_loose")]


# ---------------------------------------------------------------------------
# Pick its group (lead 105, the user's yes 2026-12-12)
# ---------------------------------------------------------------------------
EVERY = [_lock(1, "back"), _lock(2, "back"), _lock(3, "main"), _lock(4, "fringe"), _lock(5, "back")]


def test_pick_its_group_is_the_trees_group_click() -> None:
    """One group: the tree's own group selection, so its row lights and the state picks its locks (Edit keeps
    editing them, as Pick all). Several: their locks, as the tree's Shift+click over group rows."""
    assert pk.lock_menu_calls("pick_group", [EVERY[0]], GROUPS, WHORLS, every=EVERY) == [
        ("select", ("group", ("back",)))]
    assert pk.lock_menu_calls("pick_group", [EVERY[0], EVERY[4]], GROUPS, WHORLS, every=EVERY) == [
        ("select", ("group", ("back",)))]
    assert pk.lock_menu_calls("pick_group", [EVERY[0], EVERY[3]], GROUPS, WHORLS, every=EVERY) == [
        ("select", ("locks", (1, 2, 4, 5)))]
    assert pk.lock_menu_calls("pick_group", [], GROUPS, WHORLS, every=EVERY) == []


def test_pick_its_group_names_the_group() -> None:
    st = pk.lock_menu_states([EVERY[0]], GROUPS, WHORLS, "")
    assert st["pick_group"] == {"enable": True, "visible": True, "label": "Pick group Back hair"}
    st = pk.lock_menu_states([EVERY[0], EVERY[2]], GROUPS, WHORLS, "")
    assert st["pick_group"]["label"] == "Pick their 2 groups"
    assert pk.lock_menu_states([], GROUPS, WHORLS, "")["pick_group"]["enable"] is False


def test_the_state_passes_every_lock_for_pick_its_group(S, monkeypatch) -> None:
    data = _Data(list(EVERY))
    monkeypatch.setattr(S, "_ga", lambda: types.SimpleNamespace(read_data=lambda node: data))
    later, sent = [], []
    monkeypatch.setattr(S, "_defer", later.append)
    import apps.houdini.grooming_workspace as gw_mod
    monkeypatch.setattr(gw_mod, "menu_calls", lambda calls: sent.append(calls) or True)
    _state(S, data, hover=("lock", 4)).menu_panel_action("pick_group")
    later[0]()
    assert sent == [[("select", ("group", ("fringe",)))]]


# ---------------------------------------------------------------------------
# t186: the right-click segfault (main 9a48e8a, Houdini 22.0.466)
# ---------------------------------------------------------------------------
TOP_MENU = "mono__grooming__0.1_menu"


def test_each_menu_owns_its_direct_children() -> None:
    """`pk.menu_own_items(menu)`: what Houdini lists in that menu's own `onMenuPreOpen` call (measured in GUI Houdini,
    t186): the top level holds its items, strips and submenus, not their children; a submenu its own; a strip its
    radio items."""
    top = pk.menu_own_items(TOP_MENU)
    assert {"pick_all", "pick_through", pk.HANDLE_STRIP, pk.DISPLAY_MENU, pk.SETTINGS_MENU} <= top
    assert not top & {"display_hair", "move_0", "whorl_add_0", "mode_move", "live_hair"}
    assert pk.menu_own_items(pk.DISPLAY_MENU) == {i for i, _t in pk.DISPLAY_ITEMS}
    assert pk.menu_own_items(pk.WHORL_MENU) == {"whorl_make", pk.WHORL_ADD_MENU, "whorl_remove", "whorl_delete"}
    assert pk.menu_own_items(pk.HANDLE_STRIP) == {f"mode_{m}" for m in pk.HANDLE_STRIP_MODES}
    assert pk.menu_own_items(None) == top
    every = set().union(*(pk.menu_own_items(m) for m in [TOP_MENU] + pk.menu_ids()))
    assert every == pk.menu_node_ids()


@pytest.mark.parametrize("step", [pk.STEP_SELECT, pk.STEP_EDIT])
def test_a_menus_callback_writes_only_its_own_items(S, monkeypatch, step) -> None:
    """The segfault: Houdini 22.0.466 hands the TOP-LEVEL `onMenuPreOpen` a stray entry for `display_hair` (the
    Display submenu's last toggle). Writing "value" to it there stopped the submenus' calls and the next right-click
    died (Segmentation fault). Each call now writes only the items its own menu holds."""
    data = _Data([_lock(1), _lock(2)], whorls=WHORLS)
    monkeypatch.setattr(S, "_ga", lambda: types.SimpleNamespace(read_data=lambda node: data))
    monkeypatch.setattr(S, "_settings_source", lambda: "")
    monkeypatch.setattr(S.pk, "STATE", pk.ToolRecord())
    pk.update(S.pk.STATE, tool=pk.TOOL_POINTS, step=step)
    st = _state(S, data, picks=[1, 2])
    st.last_mouse = None
    for menu in [TOP_MENU] + pk.menu_ids():
        own = pk.menu_own_items(menu)
        stray = {"display_hair"} - own if menu == TOP_MENU else set()
        states = {i: {"enable": -1} for i in own | stray}
        st.onMenuPreOpen({"menu": menu, "menu_states": {"enable": 1}, "menu_item_states": states})
        for item in stray:
            assert states[item] == {"enable": -1}, f"{menu} wrote {item}: {states[item]}"
        assert all("visible" in states[i] for i in own), menu
    disp = {i: {} for i in pk.menu_own_items(pk.DISPLAY_MENU)}
    st.onMenuPreOpen({"menu": pk.DISPLAY_MENU, "menu_states": {}, "menu_item_states": disp})
    assert disp["display_auto"]["value"] is True        # the tick still comes, in its own menu's call
