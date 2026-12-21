"""MONO Grooming panel, lock shapes (v0.2b B4): the Tool bar, its strip, Reset shape, handles, drawn locks, with a
fake adapter (B2's functions) and a fake viewer state (B3's interface); no Houdini."""

from __future__ import annotations

import contextlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl
from tools.fx.grooming import spine as S
from tools.fx.grooming.layers import SEL_LAYER, owner_name
from tools.fx.grooming.logic import LockInfo
from tools.fx.grooming.model import GroomData, Group, Lock

from test_grooming_controller import RecordingView, app, prefs  # noqa: F401  (pytest fixtures)
from test_grooming_layers import LayerAdapter

CURVE = [(0.0, 0.0, 0.0), (0.0, 0.05, 0.0), (0.0, 0.1, 0.02), (0.0, 0.14, 0.05)]


def _data() -> GroomData:
    data = GroomData(asset="char_Helen", groups=[Group(id="fringe", name="Fringe"), Group(id="back", name="Back")],
                     locks=[Lock(id=1, name="fringe_01", group="fringe", spine=[(0.0, 0.0, 0.0)] * 5),
                            Lock(id=2, name="fringe_02", group="fringe", overrides={"width_mult": 0.8}),
                            Lock(id=3, name="back_01", group="back"),
                            Lock(id=4, name="back_02", group="back")])
    data.locks.append(Lock(id=5, name="drawn_01", group="back", source=config.SOURCE_DRAWN, curve=list(CURVE),
                           drawn_curve=list(CURVE), width_cm=2.0, depth_cm=0.6, taper=0.3))
    data.id_high = 5
    return data


class SpineAdapter(LayerAdapter):
    """LayerAdapter + B2's lock-shape functions (each one undo step) and `animated_scalp`."""

    LENGTHS = {1: 20.0, 2: 35.0, 3: 10.0, 4: 50.0, 5: 14.0}   # cm: 4, 6, 4, 8 handles by length

    def __init__(self) -> None:
        super().__init__()
        self.text = _data().to_json()
        self.scalp = {"wired": False, "ok": False, "drawn": 1,
                      "message": "No animated scalp wired into input 4: the drawn lock stays at rest in a shot (the"
                                 " mesh locks deform as before)"}
        self.groups: list[str] = []

    def unit_cm(self, node) -> float:
        return 1.0

    def lock_infos(self, node):
        return [LockInfo(lk.id, lk.name, lk.group, (0, 0, 0), self.LENGTHS.get(lk.id, 10.0), 1.5, 0.4, 0.2, 1000, 3.0)
                for lk in self.read_data(node).locks]

    @contextlib.contextmanager
    def undo_group(self, label):
        self.groups.append(label)
        yield

    def reset_points(self, node, ids):
        data = self.read_data(node)
        done = [i for i in ids if data.lock(i).reset_spine()]
        self._step(("reset", tuple(done)), data)
        return {"locks": done, "roots_moved": [], "message": "Reset: " + ", ".join(data.lock(i).name for i in done)}

    def set_handle_count(self, node, ids, count):
        data = self.read_data(node)
        for i in ids:
            data.lock(i).handles = count
        self._step(("handles", tuple(ids), count), data)
        return {"locks": list(ids), "gap_cm": {}, "message": f"Handles: {len(ids)} locks"}

    def set_drawn(self, node, ids, width_cm=None, thick_cm=None, taper=None):
        data = self.read_data(node)
        for i in ids:
            lk = data.lock(i)
            lk.width_cm = width_cm if width_cm is not None else lk.width_cm
            lk.depth_cm = thick_cm if thick_cm is not None else lk.depth_cm
            lk.taper = taper if taper is not None else lk.taper
        self._step(("drawn", tuple(ids)), data)
        return {"locks": list(ids), "roots_moved": [], "message": "Drawn lock: " + ", ".join(
            data.lock(i).name for i in ids)}

    def delete_drawn_locks(self, node, ids):
        data = self.read_data(node)
        names = [data.lock(i).name for i in ids if data.lock(i) is not None and data.lock(i).drawn]
        done = [i for i in ids if data.remove_drawn_lock(i)]
        data.regions_stale = False
        self._step(("delete", tuple(done)), data)
        return {"locks": done, "took": ["back_01"], "took_ids": [3],
                "message": f"Deleted {', '.join(names)}; its skin to back_01"}

    def animated_scalp(self, node):
        return dict(self.scalp)


def _state_module(steps: bool = False):
    """B3''s interface as calls. `steps`: also its Select / Edit steps (escape, set_step, current_step), as the
    state module of B3' has them."""
    calls = []
    now = {"tool": "select", "step": "select"}

    def rec(name):
        def fn(*args):
            calls.append((name, args))
            if name == "enter_points":
                now["tool"] = "points"
                now["step"] = "edit" if args[1] else "select"
            elif name == "enter_draw":
                now["tool"] = "draw"
            elif name == "exit_tool":
                now["tool"] = "select"
            elif name == "set_step":
                now["step"] = args[0]
            elif name == "escape":
                if now["tool"] == "points" and now["step"] == "edit":
                    now["step"] = "select"
                else:
                    now["tool"] = "select"
        return fn

    names = ["enter_points", "enter_draw", "exit_tool", "set_mode", "set_locks", "set_new_lock", "set_xray_on",
             "set_rest_note"]
    if steps:
        names += ["escape", "set_step"]
    mod = SimpleNamespace(**{n: rec(n) for n in names})
    mod.current_tool = lambda: now["tool"]
    mod.current_step = lambda: now["step"]
    mod.calls, mod.now = calls, now
    return mod


@pytest.fixture(autouse=True)
def _keys_hooks():
    """The panel registers on B3's real `points_keys.HOOKS` (a module global): each test starts and ends clean."""
    keys = S.points_keys()
    if keys is None:
        yield
        return
    saved = (list(keys.HOOKS["tool"]) if isinstance(keys.HOOKS["tool"], list) else keys.HOOKS["tool"],
             keys.HOOKS["write"])
    keys.HOOKS["tool"], keys.HOOKS["write"] = [], None
    yield
    keys.HOOKS["tool"], keys.HOOKS["write"] = saved


@pytest.fixture
def env():
    adapter = SpineAdapter()
    adapter.points_state = _state_module()
    view = RecordingView()
    view.show_tools = lambda cells, strip: setattr(view, "tools", (cells, strip))
    c = ctl.GroomController(adapter, view, adapter.node)
    return adapter, view, c


def _on(view) -> str:
    return next(c["id"] for c in view.tools[0] if c["on"])


def _child(rows, lid):
    return next(ch for r in rows for ch in r.get("children", []) if ch["kind"] == "locks" and ch["id"] == lid)


# ---------------------------------------------------------------------------
# Pure
# ---------------------------------------------------------------------------
def test_handles_summary_auto_range_own_and_mixed() -> None:
    assert S.handles_summary([5], [None])["text"] == "auto (5)"
    assert S.handles_summary([4, 6, 5], [None, None, None])["text"] == "auto (4 to 6)"
    own = S.handles_summary([7, 7], [7, 7])
    assert own["text"] == "7" and own["own"] and not own["mixed"]
    mixed = S.handles_summary([4, 7], [None, 7])
    assert mixed["text"] == "mixed" and mixed["mixed"] and mixed["set"] == 1
    assert S.handles_summary([12], [None])["max"] and S.handles_summary([4], [None])["min"]
    assert S.handles_summary([], [])["text"] == ""


def test_stepped_counts_clamp_and_group_by_target() -> None:
    assert S.stepped_counts({1: 4, 2: 6, 3: 6}, 1) == {5: [1], 7: [2, 3]}
    assert S.stepped_counts({1: 4, 2: 12}, 1) == {5: [1]}          # 12 is the most
    assert S.stepped_counts({1: 4}, -1) == {}                        # 4 is the fewest


def test_shape_who_and_typed_values() -> None:
    data = _data()
    assert S.shape_text(data.lock(2), 6) == "measured spine"
    assert S.shape_text(data.lock(1), 5) == "edited, 5 handles"
    assert S.shape_text(data.lock(5), 4) == "as drawn, 4 handles"
    data.lock(3).handles = 7
    assert S.shape_text(data.lock(3), 7) == "measured spine, 7 handles (set here)"
    assert S.shapes_text([data.lock(1), data.lock(2), data.lock(5)]) == "1 edited: fringe_01; 1 drawn"
    assert S.shapes_text([data.lock(2)]) == "measured spines"
    assert S.who_text([]) == S.SELECT_A_LOCK
    assert S.who_text([data.lock(1)]) == "fringe_01, edited"
    assert S.who_text([data.lock(1), data.lock(2)]) == "2 locks, 1 edited"
    assert S.clean_value("width_cm", "2.5 cm") == 2.5 and S.clean_value("width_cm", "2,5") is None and S.clean_value("width_cm", "0") is None
    assert S.clean_value("taper", 3) == 1.0 and S.clean_value("thick_cm", "nan") is None
    assert S.clean_value("taper", "x") is None


def test_the_warning_colour_is_the_panels() -> None:
    from tools.fx.auto_material.logic import STATUS_PINNED
    from tools.fx.auto_material.ui import STATUS_COLORS
    assert S.WARN_COLOR == STATUS_COLORS[STATUS_PINNED]


def test_tools_and_modes_are_points_keys_names() -> None:
    keys = S.points_keys()
    if keys is None:
        pytest.skip("points_keys (B3) not on this branch")
    assert (keys.TOOL_SELECT, keys.TOOL_POINTS, keys.TOOL_DRAW, keys.TOOL_PAINT) == S.TOOLS
    assert tuple(keys.MODES) == S.MODES


# ---------------------------------------------------------------------------
# The Tool bar: one tool at a time
# ---------------------------------------------------------------------------
def test_select_is_on_and_paint_is_dim_with_the_reason(env) -> None:
    adapter, view, c = env
    assert _on(view) == S.TOOL_SELECT
    paint = next(x for x in view.tools[0] if x["id"] == S.TOOL_PAINT)
    assert paint["dim"] and "paint layer" in paint["tip"]
    assert view.tools[1] == {"tool": S.TOOL_SELECT}


def test_a_click_on_dim_paint_says_why_and_changes_nothing(env) -> None:
    adapter, view, c = env
    c.select_locks([2])
    before = list(adapter.writes)
    assert c.set_tool(S.TOOL_PAINT) is False
    assert view.messages[-1][1] and "paint layer" in view.messages[-1][0]
    assert adapter.painting is None and adapter.writes == before and _on(view) == S.TOOL_SELECT


def test_paint_cell_paints_the_selected_paint_layer_and_ends_edit_points(env) -> None:
    adapter, view, c = env
    data = adapter.read_data(None)
    dens = data.add_mask("Crown thin", kind="density", density=75.0).id
    crown = data.add_mask("Crown", kind="paint", parent=dens).id
    adapter.text = data.to_json()
    c.select_locks([2])
    c.set_tool(S.TOOL_POINTS)
    assert _on(view) == S.TOOL_POINTS
    c.select(SEL_LAYER, (crown,))
    assert c.set_tool(S.TOOL_PAINT)
    assert adapter.painting == crown and _on(view) == S.TOOL_PAINT
    assert ("exit_tool", ()) in adapter.points_state.calls and c.tool == S.TOOL_SELECT
    assert c.set_tool(S.TOOL_POINTS)           # Edit points ends Paint first
    assert adapter.painting is None and _on(view) == S.TOOL_POINTS


def test_a_lock_row_picked_while_painting_ends_paint_and_keeps_the_lock(env) -> None:
    """select() inside the tree's selection signal: Paint ends without a tree rebuild there (it re-selected the
    paint layer over the clicked lock, t82 gui4); the next poll rebuilds it with the lock selected."""
    adapter, view, c = env
    data = adapter.read_data(None)
    dens = data.add_mask("Crown thin", kind="density", density=75.0).id
    crown = data.add_mask("Crown", kind="paint", parent=dens).id
    adapter.text = data.to_json()
    c.select(SEL_LAYER, (crown,))
    assert c.set_tool(S.TOOL_PAINT) and adapter.painting == crown
    built = []
    shown = view.show_tree
    view.show_tree = lambda rows: (built.append(rows), shown(rows))
    c.select("locks", (2,))
    assert adapter.painting is None and c.selection == ("locks", (2,)) and built == []
    c.poll()
    assert built and view.selection == ("locks", (2,))   # on the poll, outside the signal


def test_edit_points_with_nothing_selected_is_on_and_asks_for_a_lock(env) -> None:
    adapter, view, c = env
    assert c.set_tool(S.TOOL_POINTS)
    assert ("enter_points", (adapter.node, [])) in adapter.points_state.calls
    assert view.tools[1]["who"] == S.SELECT_A_LOCK and view.tools[1]["lock_ids"] == []
    assert "pick locks in the viewport" in view.messages[-1][0]


def test_a_group_counts_as_its_locks_and_hidden_ones_get_no_handles(env) -> None:
    adapter, view, c = env
    data = adapter.read_data(None)
    data.lock(4).visible = False
    adapter.text = data.to_json()
    c.select_group("back")
    c.set_tool(S.TOOL_POINTS)
    assert ("enter_points", (adapter.node, [3, 5])) in adapter.points_state.calls
    assert "back_02 is hidden" in view.messages[-1][0]
    rows = view.tree
    assert _child(rows, 3)["editing"] and not _child(rows, 4)["editing"]


def test_a_lock_picked_in_select_reads_editing_only_once_edit_starts(env) -> None:
    """t179 (the user, 2026-12-12): Edit points on, a lock picked in its Select step is only selected; "editing"
    comes with the Edit step (Enter, a double-click, a handle dragged) and goes with Esc back to Select."""
    adapter, view, c = env
    adapter.points_state = _state_module(steps=True)
    c.set_tool(S.TOOL_POINTS)
    assert adapter.points_state.now["step"] == "select"
    c.select_locks([1])
    c.poll()
    rows = c.tree_rows(c.data())
    assert not _child(rows, 1)["editing"]
    assert c.enter_key() and adapter.points_state.now["step"] == "edit"
    c.poll()
    assert _child(view.tree, 1)["editing"] and not _child(view.tree, 2)["editing"]
    adapter.points_state.now["step"] = "select"            # Esc in the viewport: back to Select
    c._on_tool_record(None)
    c.poll()
    assert not _child(view.tree, 1)["editing"]


def test_handles_follow_the_selection_while_edit_points_is_on(env) -> None:
    adapter, view, c = env
    c.select_locks([1])
    c.set_tool(S.TOOL_POINTS)
    c.select_locks([2, 3])
    assert adapter.points_state.calls[-1] == ("set_locks", ([2, 3],))
    assert view.tools[1]["who"] == "2 locks" and view.tools[1]["handles"]["text"] == "auto (4 to 6)"


def test_esc_ends_the_tool_first_then_deselects(env) -> None:
    adapter, view, c = env
    c.select_locks([1])
    c.set_tool(S.TOOL_DRAW)
    assert c.escape() and c.tool == S.TOOL_SELECT and c.selection[1] == (1,)
    assert ("exit_tool", ()) in adapter.points_state.calls
    assert c.escape() and c.selection[0] == "none"


def test_enter_toggles_edit_points(env) -> None:
    adapter, view, c = env
    c.select_locks([1])
    assert c.toggle_tool(S.TOOL_POINTS) and c.tool == S.TOOL_POINTS
    assert c.toggle_tool(S.TOOL_POINTS) and c.tool == S.TOOL_SELECT


def test_enter_turns_edit_points_on_then_edits_the_picks(env) -> None:
    """The panel's Enter does what Enter over the viewport does (B3'): on, then Select -> Edit; never off."""
    adapter, view, c = env
    adapter.points_state = _state_module(steps=True)
    assert c.enter_key() and c.tool == S.TOOL_POINTS
    assert adapter.points_state.now["step"] == "select"
    assert c.enter_key() and adapter.points_state.calls[-1] == ("set_step", ("edit",))
    assert c.enter_key() is False and c.tool == S.TOOL_POINTS


def test_edit_points_entered_in_the_viewport_is_followed_by_the_panel(env) -> None:
    """t96: Enter over the viewport (Houdini enters the node's state by itself) left the panel on Select for the whole
    session: no strip, no Tilt field, no Redraw. The poll now takes the state's tool, hooks on its record and shows it;
    the state's Esc then ends it in the panel too."""
    adapter, view, c = env
    adapter.points_state = _state_module(steps=True)
    c.poll()
    assert c.tool == S.TOOL_SELECT
    adapter.points_state.now.update(tool="points", step="select")      # not through the panel
    c.poll()
    assert c.tool == S.TOOL_POINTS and _on(view) == S.TOOL_POINTS
    keys = S.points_keys()
    if keys is not None:
        hooks = keys.HOOKS["tool"]
        assert c._on_tool_record in (hooks if isinstance(hooks, list) else [hooks])
    assert c.state_owns_view()
    adapter.points_state.now.update(tool="select")                     # Esc twice in the viewport
    c.poll()
    assert c.tool == S.TOOL_SELECT and _on(view) == S.TOOL_SELECT


def test_the_panel_does_not_take_another_nodes_edit_points(env) -> None:
    adapter, view, c = env
    adapter.points_state = _state_module(steps=True)
    keys = S.points_keys()
    if keys is None:
        pytest.skip("no points_keys")
    before = keys.STATE.node
    keys.STATE.node = "/obj/other/mono_grooming2"
    try:
        adapter.points_state.now.update(tool="points")
        c.poll()
        assert c.tool == S.TOOL_SELECT
    finally:
        keys.STATE.node = before


def test_esc_steps_back_through_the_state_then_the_panel_writes_the_view(env, monkeypatch) -> None:
    adapter, view, c = env
    adapter.points_state = _state_module(steps=True)
    focus = []
    monkeypatch.setattr(adapter, "set_focus", lambda node, ids: focus.append(ids), raising=False)
    c.select_locks([1])
    c.set_tool(S.TOOL_POINTS)
    assert adapter.points_state.now["step"] == "edit"
    focus.clear()
    assert c.escape() and c.tool == S.TOOL_POINTS and adapter.points_state.now["step"] == "select"
    assert focus == []
    assert c.escape() and c.tool == S.TOOL_SELECT and adapter.points_state.now["tool"] == "select"
    assert focus == [[1]]                    # the view given back: the panel writes it once
    assert c.escape() and c.selection[0] == "none"


def test_without_the_viewer_state_the_tool_is_the_panels_and_says_so(env) -> None:
    adapter, view, c = env
    del adapter.points_state
    c.select_locks([1])
    assert c.set_tool(S.TOOL_POINTS) and c.tool == S.TOOL_POINTS
    assert S.NOT_INSTALLED in view.messages[-1][0]
    assert c.reset_shape() and adapter.read_data(None).lock(1).spine == []


def test_the_state_ending_in_the_viewport_reaches_the_panel(env) -> None:
    adapter, view, c = env
    c.select_locks([1])
    c.set_tool(S.TOOL_POINTS)
    keys = S.points_keys()
    if keys is None:
        pytest.skip("points_keys (B3) not on this branch")
    hooks = keys.HOOKS
    assert c._on_tool_record in hooks["tool"] and hooks["write"] == c._on_state_write
    adapter.points_state.now["tool"] = "select"        # Esc in the viewport
    c.poll()
    assert c.tool == S.TOOL_SELECT and _on(view) == S.TOOL_SELECT
    c.set_tool(S.TOOL_POINTS)
    rec = SimpleNamespace(tool="points", mode="rotate", held="redraw", width_cm=3.0, thick_cm=0.6, taper=0.5,
                          message="Turned: fringe_01")
    hooks["tool"][-1](rec)
    c.poll()
    assert c.redraw and view.tools[1]["held"] == "redraw" and c.new_lock["width_cm"] == 3.0
    assert "mode" not in view.tools[1]        # Houdini's handle owns move / rotate / scale: no switch here
    assert view.messages[-1][0] == "Turned: fringe_01"
    c.set_node(adapter.node)                         # another node: the hook goes
    assert c._on_tool_record not in hooks["tool"]


def test_the_real_record_reaches_the_panel_and_paint_ends_the_shape_tool(env) -> None:
    """B3's own `points_keys.update` (what the state calls on R / E, a drag's message, Paint's `yield_to_paint`)."""
    keys = S.points_keys()
    if keys is None:
        pytest.skip("points_keys (B3) not on this branch")
    adapter, view, c = env
    keys.reset()
    c.select_locks([1])
    c.set_tool(S.TOOL_POINTS)
    keys.update(tool="points", mode="scale", held="redraw", message="Moved 2 handles of fringe_01")
    c.poll()
    assert c.redraw and view.tools[1]["held"] == "redraw"
    assert view.messages[-1][0] == "Moved 2 handles of fringe_01"
    keys.update(held="")
    c.poll()
    assert view.tools[1]["held"] == ""
    keys.update(lock_ids=[2])                           # a click on another lock's hair in the viewport
    c.poll()
    assert c.selection == ("locks", (2,))
    keys.update(lock_ids=[])                            # a click on empty space keeps the selection
    c.poll()
    assert c.selection == ("locks", (2,))
    keys.update(tool="paint", held="")                  # yield_to_paint: Paint took the viewport
    adapter.points_state.now["tool"] = "paint"
    c.poll()
    assert c.tool == S.TOOL_SELECT
    keys.reset()


def test_a_row_picked_in_edit_points_never_rebuilds_the_tree(env) -> None:
    """select() runs inside Qt's selection signal of the tree: a rebuild there deleted the item Qt was selecting
    and Houdini crashed (t82 gui3). W1 (defect 10, note 24): no rebuild on the next poll either: the rows no longer
    draw an "editing" icon, and the rebuilds made the panel flicker on every pick."""
    adapter, view, c = env
    c.select_locks([1])
    c.set_tool(S.TOOL_POINTS)
    built = []
    shown = view.show_tree
    view.show_tree = lambda rows: (built.append(rows), shown(rows))
    c.select("locks", (2,))
    assert built == [] and adapter.points_state.calls[-1] == ("set_locks", ([2],))
    c.poll()
    c.poll()
    assert built == []


def _flat(rows):
    for r in rows:
        yield r
        yield from _flat(r.get("children", []))


def test_next_lock_goes_to_the_state(env) -> None:
    adapter, view, c = env
    c.set_tool(S.TOOL_DRAW)
    assert ("set_new_lock", (2.0, 0.6, config.DRAWN_TAPER_NEW)) in adapter.points_state.calls
    c.set_new_lock(width_cm="2.5", taper="0.8")
    assert adapter.points_state.calls[-1] == ("set_new_lock", (2.5, 0.6, 0.8))
    assert view.tools[1]["width_cm"] == 2.5
    c.set_new_lock(thick_cm="-1")                        # past the hard range: clamped to its end, and said
    assert "set to" in view.messages[-1][0] and c.new_lock["thick_cm"] == config.DRAWN_THICK_RANGE_CM[0]


def test_redraw_is_the_only_held_mode_and_toggles(env) -> None:
    """Mockup A: no drag-mode switch (Houdini's handle owns T / R / E); the strip's Redraw arms the next drag."""
    adapter, view, c = env
    assert not hasattr(c, "set_drag_mode")
    c.select_locks([1])
    c.set_tool(S.TOOL_POINTS)
    assert view.tools[1]["held"] == ""
    assert c.toggle_redraw() is True
    assert adapter.points_state.calls[-1] == ("set_mode", ("redraw",)) and view.tools[1]["held"] == "redraw"
    assert c.toggle_redraw() is False
    assert adapter.points_state.calls[-1] == ("set_mode", ("move",)) and view.tools[1]["held"] == ""
    c.toggle_redraw()
    c.set_tool(S.TOOL_SELECT)
    assert c.redraw is False                  # the tool ended: nothing stays armed


def test_the_handle_count_is_the_adapters_when_it_has_one(env) -> None:
    """t82 GUI: lock_infos' length gave hair_bang_03 5 handles, the measured spine (lock_handles, the viewer state's
    source) 4: the panel shows the adapter's number."""
    adapter, view, c = env
    adapter.lock_handles = lambda node, ids: {i: {"count": 9} for i in ids}
    c.refresh()
    c.select_locks([2])
    c.set_tool(S.TOOL_POINTS)
    assert view.tools[1]["handles"]["text"] == "auto (9)"
    adapter.calls.clear()
    assert c.step_handles(1) and adapter.calls == [("handles", (2,), 10)]


# ---------------------------------------------------------------------------
# Strip: handles and reset
# ---------------------------------------------------------------------------
def test_minus_plus_act_on_each_lock_in_one_undo_step(env) -> None:
    adapter, view, c = env
    c.select_locks([2, 3])            # 6 and 4 handles by length
    c.set_tool(S.TOOL_POINTS)
    adapter.calls.clear()
    assert c.step_handles(1)
    assert adapter.calls == [("handles", (3,), 5), ("handles", (2,), 7)]
    assert adapter.groups == [config.UNDO_SPINE["handles"]]
    assert view.tools[1]["handles"]["text"] == "mixed" or view.tools[1]["handles"]["own"]
    assert c.handles_auto()
    assert view.tools[1]["handles"]["text"] == "auto (4 to 6)"
    assert all(adapter.read_data(None).lock(i).handles is None for i in (2, 3))
    assert c.handles_auto() is False


def test_reset_shape_resets_only_the_edited_locks(env) -> None:
    adapter, view, c = env
    c.select_locks([1, 2])
    assert c.properties()["state"]["reset_ids"] == [1]
    assert c.reset_shape()
    assert adapter.calls[-1] == ("reset", (1,)) and "Ctrl+Z" in view.messages[-1][0]
    assert c.reset_shape() is False and "no edited lock" in view.messages[-1][0]


def test_reset_shape_sits_in_the_strip_while_edit_points_is_on(env) -> None:
    adapter, view, c = env
    c.select_locks([1])
    c.set_tool(S.TOOL_POINTS)
    assert view.tools[1]["reset"]["n"] == 1
    assert view.props["state"]["tool"] == S.TOOL_POINTS


# ---------------------------------------------------------------------------
# Rows and Properties
# ---------------------------------------------------------------------------
def test_rows_say_edited_drawn_and_at_rest(env) -> None:
    adapter, view, c = env
    rows = view.tree
    assert _child(rows, 1)["shape_edited"] and not _child(rows, 1)["drawn"]
    assert _child(rows, 2)["badges"] == ["edited"]          # own settings: the dot, as before
    d = _child(rows, 5)
    assert d["drawn"] and d["at_rest"] and not d["shape_edited"]
    adapter.scalp = {"wired": True, "ok": True, "drawn": 1, "message": ""}
    c._scalp_cache = None
    c.refresh()
    assert not _child(view.tree, 5)["at_rest"]


def test_the_scalp_line_is_read_again_on_another_frame(env) -> None:
    """A scalp that is not finite at one frame (6f3f176) is a message of that frame: kept per data only, the panel went on
    saying it on a good frame, or never said it on the bad one, until the data changed."""
    adapter, view, c = env
    now = {"frame": 74}
    adapter.current_frame = lambda: now["frame"]
    adapter.scalp = {"wired": True, "ok": True, "drawn": 1, "message": ""}
    c._scalp_cache = None
    c.refresh()
    assert not _child(view.tree, 5)["at_rest"]
    reads = []
    real = adapter.animated_scalp
    adapter.animated_scalp = lambda node: (reads.append(now["frame"]), real(node))[1]
    c.refresh()
    assert reads == []                                   # the same frame and data: not read again
    adapter.scalp = {"wired": True, "ok": False, "drawn": 1, "message": "Animated scalp: 1 points not finite"}
    now["frame"] = 75
    c.refresh()
    assert reads == [75] and _child(view.tree, 5)["at_rest"]
    adapter.scalp = {"wired": True, "ok": True, "drawn": 1, "message": ""}
    now["frame"] = 76
    c.refresh()
    assert reads == [75, 76] and not _child(view.tree, 5)["at_rest"]


def test_a_drawn_lock_shows_its_shape_and_the_shot_warning(env) -> None:
    adapter, view, c = env
    c.select_locks([5])
    props = view.props
    d = {row[0]: row for row in props["details"]}
    assert d["Kind"][1] == "Drawn lock" and d["Shape"][1] == "as drawn, 4 handles"
    assert d["In shots"][1].startswith("at rest") and d["In shots"][2] == S.WARN_COLOR
    shape = props["drawn_shape"]
    assert shape["ids"] == [5] and shape["values"]["width_cm"]["value"] == 2.0 and props["drawn_ids"] == [5]
    assert "ramp" not in shape["values"]["taper"]


def test_tip_taper_reads_0_pointed_and_says_when_a_ramp_overrides_it(env) -> None:
    """t149: the tooltip had 0 and 1 the wrong way round (taper = the share LEFT at the tip), and a Width / Depth ramp
    replaces Tip taper with no word in the panel (every Goat drawn lock had one)."""
    from tools.fx.grooming import logic, points_keys as pk
    assert "0 = pointed" in S.TAPER_TIP and "blunt" not in S.TAPER_TIP
    w, _d = logic.drawn_profile([1.0], 2.0, 0.6, 0.0)
    assert w[0] == 0.0                                   # 0 really is a point
    assert "0 pointed" in next(e[3] for e in pk.TOOLBAR if e[0] == "taper")
    adapter, view, c = env
    data = adapter.read_data(None)
    data.lock(5).width_ramp = [[0.0, 1.0], [1.0, 0.2]]
    adapter.text = data.to_json()
    c.refresh()
    c.select_locks([5])
    taper = view.props["drawn_shape"]["values"]["taper"]
    assert taper["ramp"] == "Width" and "Width ramp" in S.TAPER_RAMP_TIP.format(which=taper["ramp"])


def test_a_new_drawn_lock_ends_in_a_point_and_old_ones_keep_their_taper() -> None:
    """t149, the user's pick: new drawn locks get taper 0; a stored lock keeps its own (byte-equal scenes), and a
    lock stored without one still reads 0.3."""
    from tools.fx.grooming import points_keys as pk
    assert config.DRAWN_TAPER_NEW == 0.0 and config.DRAWN_TAPER_DEFAULT == 0.3
    assert pk.ToolRecord().taper == 0.0
    data = _data()
    lk = data.add_drawn_lock("back", list(CURVE), 2.0, 0.6)
    assert lk.taper == 0.0
    back = GroomData.from_json(data.to_json())
    assert back.lock(5).taper == 0.3 and back.lock(lk.id).taper == 0.0
    assert back.to_json() == data.to_json()


def test_drawn_values_write_one_step_and_become_the_next_locks(env) -> None:
    adapter, view, c = env
    c.select_locks([5])
    assert c.set_drawn_value("width_cm", 3.0)
    assert adapter.calls[-1] == ("drawn", (5,)) and adapter.read_data(None).lock(5).width_cm == 3.0
    assert c.new_lock["width_cm"] == 3.0 and "Update regions" in view.messages[-1][0]
    assert c.set_drawn_value("taper", "abc") is False and view.messages[-1][1]


def test_delete_drawn_gives_skin_back_and_refuses_a_mesh_lock(env) -> None:
    adapter, view, c = env
    c.select_locks([2])
    assert c.delete_drawn() is False and view.messages[-1][1]
    c.select_locks([5])
    assert c.delete_drawn()
    assert adapter.calls[-1] == ("delete", (5,)) and "back_01" in view.messages[-1][0]
    assert c.selection == ("none", ()) and adapter.read_data(None).lock(5) is None


def test_a_layer_of_a_deleted_drawn_lock_stays_with_no_lock(env) -> None:
    adapter, view, c = env
    data = adapter.read_data(None)
    lid = data.add_mask("Drawn thin", kind="density", scope="locks", locks=[5], density=40.0).id
    adapter.text = data.to_json()
    c.select_locks([5])
    c.delete_drawn()
    data = adapter.read_data(None)
    assert data.mask(lid) is not None and S.no_lock_layers(data)[0].id == lid
    top = view.tree[0]
    row = next(r for r in top["layers"] if r["id"] == lid)
    assert row["no_lock"] and top["layers"][-1]["layer"] == "base"
    assert owner_name(data, data.mask(lid)).startswith("no lock")


def test_a_lock_drawn_while_draw_lock_is_on_becomes_the_selection(env) -> None:
    adapter, view, c = env
    c.set_tool(S.TOOL_DRAW)
    c._on_state_write(adapter.node, {"id": 6, "gave": ["back_01", "back_02"]})
    data = adapter.read_data(None)
    data.locks.append(Lock(id=6, name="drawn_02", group="back", source=config.SOURCE_DRAWN, curve=list(CURVE),
                           drawn_curve=list(CURVE), width_cm=2.0, depth_cm=0.6))
    adapter.text = data.to_json()
    c.poll()
    assert c.selection == ("locks", (6,)) and c.tool == S.TOOL_DRAW
    d = {row[0]: row[1] for row in view.props["details"]}
    assert d["Skin from"] == "back_01, back_02"
    assert view.props["drawn_shape"]["note"] == "the next lock takes these"
    assert "stays at rest" in view.messages[-1][0]


def test_opening_a_node_with_a_drawn_lock_warns_once_unwired(env) -> None:
    adapter, view, c = env
    assert any("stays at rest" in m for m, _e in view.messages)
    view.messages.clear()
    adapter.scalp["message"] = ""
    c.set_node(adapter.node)
    assert not any("stays at rest" in m for m, _e in view.messages)


def test_overview_counts_drawn_and_edited(env) -> None:
    adapter, view, c = env
    rows = dict(view.props["overview"])
    assert rows["Locks"] == "5, 1 drawn" and rows["Edited"] == "1 lock"
    keys = dict(view.props["shortcuts"])
    assert "Enter" in keys and "Del" in keys


def test_node_gone_while_a_tool_is_on_raises_nothing(env) -> None:
    adapter, view, c = env
    c.set_tool(S.TOOL_POINTS)
    c.node_gone()
    assert c.tool == S.TOOL_SELECT and c.set_tool(S.TOOL_POINTS) is False


def test_an_adapter_without_v02b_keeps_the_panel_working() -> None:
    adapter = LayerAdapter()
    view = RecordingView()
    c = ctl.GroomController(adapter, view, adapter.node)
    c.select_locks([1])
    assert c.set_tool(S.TOOL_POINTS)
    c.set_tool(S.TOOL_SELECT)
    assert c.reset_shape() is False
    c.select_locks([1])
    assert c.step_handles(-1) is False and "newer" in view.messages[-1][0]


# ---------------------------------------------------------------------------
# The Qt panel, offscreen
# ---------------------------------------------------------------------------
def _qt(app, width=1100):
    from tools.fx.grooming.ui import GroomingUI

    adapter = SpineAdapter()
    adapter.points_state = _state_module()
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(width, 800)
    ui.show()
    app.processEvents()
    return adapter, ui, c


def test_panel_tools_menu_runs_the_tools_and_says_their_keys(app, prefs) -> None:
    """W1: the Tools menu (the panel's Tool bar went to the viewport's operation toolbar): one tool checked, Paint
    greyed with its reason while no paint layer is selected, Draw lock L and Paint B."""
    from tools.fx.grooming import ui_menubar as MB
    adapter, ui, c = _qt(app)
    acts = {a.text().split("\t")[0]: a for a in MB.fill(ui, "Tools").actions()}
    assert acts["Select"].isChecked() and not acts["Paint"].isEnabled() and acts["Paint"].toolTip()
    assert acts["Draw lock"].text().endswith("\tL") and acts["Paint"].text().endswith("\tB")
    c.select_locks([1, 2])
    ui.set_selection(c.selection)
    acts["Edit points"].trigger()
    app.processEvents()
    assert c.tool == S.TOOL_POINTS and ui._tool_strip.isHidden()
    acts = {a.text().split("\t")[0]: a for a in MB.fill(ui, "Tools").actions()}
    assert acts["Edit points"].isChecked() and not acts["Select"].isChecked()
    ui.close()


def test_enter_in_a_strip_field_gives_the_keyboard_back(app, prefs) -> None:
    """t97 should-fix 1: after Enter the Tilt field (and Draw lock's fields) let go of the keyboard, so the viewport's
    = - N Esc are not typed into it ("25°=n")."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    adapter, ui, c = _qt(app)
    c.select_locks([1])
    ui.set_selection(c.selection)
    ui._tool_cells["points"].click()
    app.processEvents()
    fields = [ui._tilt_field] + [f for f, _n in ui._next_fields.values()]
    for field in fields:
        field.setEnabled(True)
        field.setVisible(True)
    ui.activateWindow()
    done = []
    for field in fields:
        field.editingFinished.connect(lambda f=field: done.append(f))
        field.setFocus()
        app.processEvents()
        assert field.hasFocus() or not ui.isActiveWindow()
        QTest.keyClicks(field, "2")
        QTest.keyClick(field, Qt.Key.Key_Return)
        for _ in range(3):
            app.processEvents()
        assert not field.hasFocus(), field.objectName() or field.accessibleName()
        assert done and done[-1] is field                 # the value was taken on the way out
    ui.close()


def test_panel_rows_words_icon_and_filter(app, prefs) -> None:
    from tools.fx.grooming import ui as U
    from tools.fx.grooming import ui_spine as SP

    adapter, ui, c = _qt(app)
    row1 = ui._rows[("locks", 1)].data(U.COL_NAME, U.ROLE_ROW)
    row5 = ui._rows[("locks", 5)].data(U.COL_NAME, U.ROLE_ROW)
    assert ("edited", U.TEXT_LABEL) in U._RowDelegate.parts(row1)
    words = [t for t, _c in U._RowDelegate.parts(row5)]
    assert words[-2:] == ["drawn", SP.WARN_ICON]
    groups = [it.data(U.COL_NAME, U.ROLE_ROW) for k, it in ui._rows.items() if k[0] == "group"]
    # A5 look B: a group's first word is its strands when known, else its lock count (then in the tooltip)
    assert groups and all(U._RowDelegate.parts(g)[0][0] == (f"{g['strands']:,}" if g.get("strands") is not None
                                                            else f"{g['count']} lock{'s' if g['count'] != 1 else ''}")
                          for g in groups)
    assert S.AT_REST_TIP in ui._rows[("locks", 5)].toolTip(U.COL_STATUS)
    assert U.FILTER_WORDS["edited"](row1) and not U.FILTER_WORDS["own"](row1)
    row2 = ui._rows[("locks", 2)].data(U.COL_NAME, U.ROLE_ROW)
    assert U.FILTER_WORDS["own"](row2) and not U.FILTER_WORDS["edited"](row2)
    assert U.FILTER_WORDS["drawn"](row5)
    ui._filter.setText("drawn")
    assert not ui._rows[("locks", 5)].isHidden() and ui._rows[("locks", 1)].isHidden()
    ui._filter.setText("")
    c.select_locks([1])
    ui.set_selection(c.selection)
    c.set_tool(S.TOOL_POINTS)
    app.processEvents()
    assert ui._rows[("locks", 1)].data(U.COL_NAME, U.ROLE_ROW)["editing"]
    ui.close()


def test_panel_reset_in_properties_drawn_section_and_delete_key(app, prefs) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QToolButton

    adapter, ui, c = _qt(app)
    c.select_locks([1])
    ui.set_selection(c.selection)
    app.processEvents()
    reset = next(b for b in ui._props_widget.findChildren(QToolButton) if b.text().strip() == "Reset shape")
    reset.click()
    assert adapter.calls[-1] == ("reset", (1,))
    c.select_locks([5])
    ui.set_selection(c.selection)
    app.processEvents()
    assert any(b.objectName() == "DeleteLock" for b in ui._props_widget.findChildren(QToolButton))
    ui._tree.setFocus()
    QTest.keyClick(ui._tree, Qt.Key.Key_Delete)
    app.processEvents()
    assert adapter.calls[-1] == ("delete", (5,))
    ui.close()


def test_panel_tip_taper_row_says_ramp_and_its_tooltip(app, prefs) -> None:
    """t149: Drawn shape's Tip taper row reads "(ramp)" when a ramp sets the profile, and its tooltip says 0 = pointed."""
    from PySide6.QtWidgets import QLabel

    adapter, ui, c = _qt(app)
    c.select_locks([5])
    ui.set_selection(c.selection)
    app.processEvents()
    texts = [w.text() for w in ui._props_widget.findChildren(QLabel)]
    assert "Tip taper" in texts and "Tip taper (ramp)" not in texts
    data = adapter.read_data(None)
    data.lock(5).depth_ramp = [[0.0, 1.0], [1.0, 0.0]]
    adapter.text = data.to_json()
    c.refresh()
    c.select_locks([5])
    ui.set_selection(c.selection)
    app.processEvents()
    row = [w for w in ui._props_widget.findChildren(QLabel) if w.text() == "Tip taper (ramp)"]
    assert row
    tips = [w.toolTip() for w in row[0].parentWidget().findChildren(QLabel)] + [row[0].parentWidget().toolTip()]
    assert any("Depth ramp" in t for t in tips), tips
    ui.close()


def test_panel_paint_layer_properties_have_no_paint_button(app, prefs) -> None:
    from PySide6.QtWidgets import QToolButton

    adapter, ui, c = _qt(app)
    data = adapter.read_data(None)
    dens = data.add_mask("Crown thin", kind="density", density=75.0).id
    crown = data.add_mask("Crown", kind="paint", parent=dens).id
    adapter.text = data.to_json()
    c.refresh()
    c.select(SEL_LAYER, (crown,))
    ui.set_selection(c.selection)
    app.processEvents()
    texts = [b.text().strip() for b in ui._props_widget.findChildren(QToolButton)]
    assert "Paint" not in texts and "Painting" not in texts and "Eraser" in texts
    assert ui._tool_cells["paint"].property("dim") in (False, None)
    ui._fire("set_tool", S.TOOL_PAINT)
    app.processEvents()
    assert adapter.painting == crown
    ui._fire("set_tool", S.TOOL_SELECT)
    app.processEvents()
    assert adapter.painting is None
    ui.close()


# ---------------------------------------------------------------------------
# Properties fit their column (t86 (f) 1: a group's pane was 437 px wide in a 419 px column at 760 px)
# ---------------------------------------------------------------------------

def _helen(adapter) -> None:
    """61 locks in 3 groups, two edited, a drawn lock edited and at rest: the widest words a row's status holds."""
    locks, i = [], 1
    for gid, n in (("bang", 20), ("back", 20), ("base", 21)):
        for k in range(1, n + 1):
            locks.append(Lock(id=i, name=f"hair_{gid}_{k:02d}", group=gid))
            i += 1
    data = GroomData(asset="char_Helen", groups=[Group(id=g, name=f"hair_{g}") for g in ("bang", "back", "base")],
                     locks=locks)
    for lid in (2, 4):
        data.lock(lid).spine = [(0.0, 0.0, 0.0)] * 5
    data.lock(8).overrides = {"width_mult": 0.6}
    moved = [(0.0, 0.0, 0.0), (0.0, 0.07, 0.0), (0.0, 0.1, 0.02), (0.0, 0.14, 0.09)]
    data.locks.append(Lock(id=901, name="drawn_02", group="back", source=config.SOURCE_DRAWN, curve=moved,
                           drawn_curve=list(CURVE), width_cm=2.0, depth_cm=0.8, taper=0.5))
    data.id_high = 901
    adapter.text = data.to_json()


@pytest.fixture
def real_font(app):  # noqa: F811
    """The face the grabs use: offscreen Qt without a font directory falls back to one about twice as wide (t75)."""
    from PySide6.QtGui import QFont, QFontDatabase

    path = Path(r"C:\Windows\Fonts\segoeui.ttf")
    number = QFontDatabase.addApplicationFont(str(path)) if path.is_file() else -1
    if number < 0:
        pytest.skip("no Segoe UI on this machine")
    substituted = "Inter" not in QFontDatabase.families()
    if substituted:
        QFont.insertSubstitution("Inter", "Segoe UI")
    yield
    if substituted:
        QFont.removeSubstitutions("Inter")
    QFontDatabase.removeApplicationFont(number)


SELECTIONS = {"All locks": (ctl.SEL_DEFAULTS, ()), "group": (ctl.SEL_GROUP, ("base",)),
              "lock": (ctl.SEL_LOCKS, (3,)), "drawn lock": (ctl.SEL_LOCKS, (901,))}


@pytest.mark.parametrize("what", list(SELECTIONS))
@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_properties_never_ask_for_more_than_their_column(app, prefs, real_font, monkeypatch, scale, what) -> None:
    """At every window width the pane's minimum fits the column the tree leaves it: no sideways scroll, nothing cut."""
    from tools.fx.grooming import ui as U

    monkeypatch.setattr(U, "houdini_scale", lambda: scale)
    adapter = SpineAdapter()
    _helen(adapter)
    ui = U.GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    kind, ids = SELECTIONS[what]
    c.select(kind, ids)
    ui.set_selection(c.selection)
    ui.show()
    cut = []
    for width in [*range(400, 1241, 20), *range(1240, 399, -20)]:
        ui.resize(int(width * scale), int(820 * scale))
        for _ in range(4):
            app.processEvents()
        need, room = ui._props_widget.minimumSizeHint().width(), ui._scroll.viewport().width()
        if need > room:
            cut.append((width, need, room))
    ui.close()
    assert not cut, cut


def test_compact_rows_follow_the_selection_shown(app, prefs) -> None:
    """Whole rows with the levels-below column (All locks, a group) need more than a lock's: in a column between the
    two a lock has whole rows and a group compact ones, and the next resize still rebuilds them (it compared with the
    state of the selection before)."""
    adapter, ui, c = _qt(app)
    z = ui.z
    between = z.px((ui.COMPACT_PX + ui.COMPACT_BELOW_PX) // 2)
    ui.resize(1100, 820)
    app.processEvents()
    ui._tree_user = True     # the divider where the test puts it
    ui._body.setSizes([ui._body.width() - between - ui._body.handleWidth(), between])
    app.processEvents()

    def slider() -> int:
        from tools.fx.grooming.ui import _SettingRow
        rows = [r for r in ui._props_widget.findChildren(_SettingRow) if not r.isHidden() and r.slider is not None]
        return rows[-1].slider.minimumWidth()       # Influence mode, last, is a menu

    c.select(ctl.SEL_LOCKS, (3,))
    app.processEvents()
    assert not ui._compact() and slider() == z.px(80)
    c.select(ctl.SEL_GROUP, ("back",))
    app.processEvents()
    assert ui._compact() and slider() == z.px(40)
    assert ui._was_compact is True
    ui.close()


def test_settings_hint_shows_every_word_on_a_narrow_column(app, prefs) -> None:
    """v13 / v14: the marks' legend above the rows wraps (a hint on one line asked for 401 px and pushed the pane
    wider)."""
    from PySide6.QtWidgets import QLabel

    adapter, ui, c = _qt(app)
    c.select(ctl.SEL_GROUP, ("back",))
    app.processEvents()
    hint = next(lab for lab in ui._props_widget.findChildren(QLabel) if lab.text().startswith("set on this group"))
    assert hint.text().startswith("set on this group; the rest come from")
    assert not any(lab.text().startswith("bold: set here") for lab in ui._props_widget.findChildren(QLabel))
    assert hint.wordWrap() and hint.minimumSizeHint().width() < ui.z.px(150)
    ui.close()


# ---------------------------------------------------------------------------
# B4' (Edit points redesign, mockup A of t90): one writer, the picks, the tilt
# ---------------------------------------------------------------------------
class PicksAdapter(SpineAdapter):
    """SpineAdapter + B2''s picks parm (`picks` / `set_picks`) and `set_tilt`, and recorders for every write of the
    view: focus, strands, X-ray, Houdini's geometry selection."""

    def __init__(self) -> None:
        super().__init__()
        from tools.fx.grooming import points_keys
        self.pk = points_keys
        self.picks_text = ""
        self.view_writes: list[tuple] = []
        self.tilts: list[tuple] = []

    def picks(self, node):
        return self.pk.Picks.from_json(self.picks_text)

    def set_picks(self, node, new) -> bool:
        text = new if isinstance(new, str) else new.to_json()
        changed = text != self.picks_text
        self.picks_text = text
        return changed

    def set_focus(self, node, ids):
        self.view_writes.append(("focus", None if ids is None else sorted(ids)))
        self.viewport = []                        # the real one clears Houdini's highlight

    def set_strands(self, node, ids):
        self.view_writes.append(("strands", ids if ids == "all" else sorted(ids or [])))

    def set_xray_opacity(self, node, alpha):
        self.view_writes.append(("xray", alpha))

    def select_locks(self, node, ids):
        self.view_writes.append(("select", list(ids)))

    def set_tilt(self, node, tilts, add=False):
        from tools.fx.grooming import logic
        data = self.read_data(node)
        for lid, ks in tilts.items():
            lk = data.lock(lid)
            count = logic.lock_handle_count(lk, self.LENGTHS.get(lid, 10.0))
            lk.tilt = logic.set_tilts(lk.tilt, count, ks, add=add)
        self.tilts.append((dict(tilts), add))
        self._step(("tilt", tuple(sorted(tilts))), data)
        return {"locks": sorted(tilts), "message": "Tilt: " + ", ".join(data.lock(i).name for i in sorted(tilts))}

    def set_section(self, node, values, which, mul=False):
        """B7': width / thickness x per handle, as the adapter's (one step)."""
        from tools.fx.grooming import logic
        data = self.read_data(node)
        for lid, ks in values.items():
            lk = data.lock(lid)
            count = logic.lock_handle_count(lk, self.LENGTHS.get(lid, 10.0))
            name = "widths" if which == "width" else "depths"
            setattr(lk, name, logic.set_sections(getattr(lk, name), count, ks, mul=mul))
        self.sections = getattr(self, "sections", []) + [(dict(values), which, mul)]
        self._step(("section", which, tuple(sorted(values))), data)
        return {"locks": sorted(values), "message": which}


class _PicksState:
    """The state as far as the picks go: it writes them on the node, as B3''s `set_locks` / `enter_points` do."""

    def __init__(self, adapter) -> None:
        self.adapter = adapter
        self.mod = _state_module(steps=True)

    def install(self):
        mod = self.mod
        adapter = self.adapter
        enter, set_locks = mod.enter_points, mod.set_locks

        def enter_points(node, ids=None, step=None):
            enter(node, ids)
            if ids:
                adapter.set_picks(node, adapter.pk.Picks(ids))

        def set_locks_(ids):
            set_locks(ids)
            adapter.set_picks(None, adapter.pk.Picks(ids))

        mod.enter_points, mod.set_locks = enter_points, set_locks_
        adapter.points_state = mod
        return mod


@pytest.fixture
def penv():
    adapter = PicksAdapter()
    _PicksState(adapter).install()
    view = RecordingView()
    view.show_tools = lambda cells, strip: setattr(view, "tools", (cells, strip))
    view.xray_level = lambda: "Medium"
    c = ctl.GroomController(adapter, view, adapter.node)
    return adapter, view, c


def test_the_panel_writes_no_focus_strands_or_xray_while_edit_points_is_on(penv) -> None:
    """ONE writer (t90 F1-F3, the user's flicker between the highlight and the whole groom): while Edit points is on
    nothing the panel does writes focus, strands, X-ray or Houdini's selection; the state does. Off again, the panel
    writes the view once."""
    adapter, view, c = penv
    c.select_locks([1])
    assert ("focus", [1]) in adapter.view_writes          # no tool: the panel writes the view
    c.set_tool(S.TOOL_POINTS)
    adapter.view_writes.clear()
    c.select_locks([2, 3])                                # a row clicked: picks, never focus
    assert adapter.picks(None).locks == [2, 3]
    c.refresh()
    c.poll()
    adapter.picks_text = adapter.pk.Picks([4]).to_json()  # a click on hair in the viewport
    c.poll()
    adapter.viewport = [1]                                # Houdini's geometry selection: not read, not written
    c.poll()
    c.toggle_xray()
    c.set_xray("Strong")
    c.panel_shown()
    data = adapter.read_data(None)                       # an edit made by the state: groom_data changes
    data.lock(4).spine = [(0.0, 0.0, 0.0)] * 4
    adapter.text = data.to_json()
    c.poll()
    c.select_group("back")
    c.poll()
    assert adapter.view_writes == []
    assert adapter.points_state.calls.count(("set_xray_on", (False,))) == 1   # X went to the state
    adapter.points_state.now["tool"] = "select"           # Esc in the viewport ended it
    c.poll()
    assert c.tool == S.TOOL_SELECT
    kinds = [w[0] for w in adapter.view_writes]
    assert kinds.count("focus") == 1 and "xray" in kinds


def test_the_selection_follows_the_picks_parm_only(penv) -> None:
    """The 400 ms poll only follows the picks the state holds on the node: a pick, a box, N, an undo of a pick."""
    adapter, view, c = penv
    c.select_locks([1])
    c.set_tool(S.TOOL_POINTS)
    calls = len(adapter.points_state.calls)
    adapter.picks_text = adapter.pk.Picks([2, 3]).to_json()
    c.poll()
    assert c.selection == ("locks", (2, 3)) and view.selection == ("locks", (2, 3))
    assert view.tools[1]["who"] == "2 locks"
    assert len(adapter.points_state.calls) == calls        # following writes nothing back
    adapter.picks_text = adapter.pk.Picks([1], {1: [2]}).to_json()     # Enter, then handle 3 picked
    c.poll()
    assert c.selection == ("locks", (1,)) and view.tools[1]["who"] == "fringe_01, edited, handle 3"
    assert view.tools[1]["tilt"]["n"] == 1 and view.tools[1]["tilt"]["text"] == "0°"
    adapter.picks_text = ""                                # Shift + N, or an undo back to no pick
    c.poll()
    assert c.selection == ("none", ())
    assert view.tools[1]["who"] == S.SELECT_A_LOCK


def test_a_click_on_hair_fills_properties_once(penv) -> None:
    """The click changes the picks and the state's record: the rows and Properties came twice in one poll (two reads of
    the node, 2 x ~100 ms on Helen)."""
    adapter, view, c = penv
    c.select_locks([1])
    c.set_tool(S.TOOL_POINTS)
    c.poll()
    shown: list = []
    show = view.show_properties
    view.show_properties = lambda props: (shown.append(props["title"]), show(props))
    adapter.picks_text = adapter.pk.Picks([2]).to_json()
    c._tool_dirty = True                                    # `_on_tool_record`: the state's message, its tool
    c.poll()
    assert c.selection == ("locks", (2,)) and view.selection == ("locks", (2,)) and len(shown) == 1
    adapter.picks_text = adapter.pk.Picks([3]).to_json()    # the picks alone (N, an undo)
    c.poll()
    assert c.selection == ("locks", (3,)) and len(shown) == 2


def test_the_tilt_field_sets_the_picked_handles_in_one_step(penv) -> None:
    import math

    adapter, view, c = penv
    c.select_locks([1, 2])
    c.set_tool(S.TOOL_POINTS)
    assert c.set_tilt_deg("12") is False and view.messages[-1][1]          # no handle picked yet
    adapter.picks_text = adapter.pk.Picks([1, 2], {1: [2], 2: [1]}).to_json()
    c.poll()
    assert view.tools[1]["who"] == "2 locks, 1 edited, 2 handles"
    assert c.set_tilt_deg("12°")
    (changes, add), = adapter.tilts
    assert not add and changes == {1: {2: math.radians(12)}, 2: {1: math.radians(12)}}
    assert view.messages[-1][0] == "Tilt 12° on 2 handles (Ctrl+Z takes it back)"
    assert view.tools[1]["tilt"]["text"] == "12°"
    assert c.set_tilt_deg("12") is False and len(adapter.tilts) == 1     # the value it has: no step
    assert c.set_tilt_deg("abc") is False and view.messages[-1][1] and len(adapter.tilts) == 1
    adapter.picks_text = adapter.pk.Picks([1, 2], {1: [2, 3], 2: [1]}).to_json()
    c.poll()
    assert view.tools[1]["tilt"]["mixed"] and view.tools[1]["tilt"]["text"] == ""


def test_b7_width_thickness_fields_and_reset_tilt(penv) -> None:
    """B7' (mockup C, the user's pick): Width x / Thickness x set the picked handles in one step each, Reset tilt puts
    their tilt back to 0 in one click; orientation and pick through are not on the strip (the viewport's menu)."""
    adapter, view, c = penv
    c.select_locks([1, 2])
    c.set_tool(S.TOOL_POINTS)
    assert c.set_section_x("width", "1.5") is False and view.messages[-1][1]      # no handle picked yet
    adapter.picks_text = adapter.pk.Picks([1, 2], {1: [2], 2: [1]}).to_json()
    c.poll()
    strip = view.tools[1]
    assert strip["width"]["text"] == "×1" and strip["thick"]["text"] == "×1" and strip["reset_tilt"]["n"] == 2
    assert "orient" in strip and strip["through"] is False
    assert c.set_section_x("width", "x1.5")
    assert adapter.sections[-1] == ({1: {2: 1.5}, 2: {1: 1.5}}, "width", False)
    assert view.tools[1]["width"]["text"] == "×1.5"
    assert c.set_section_x("width", "1.5") is False and len(adapter.sections) == 1   # the value it has: no step
    assert c.set_section_x("thick", "abc") is False and view.messages[-1][1]
    assert c.set_section_x("thick", "0.8") and adapter.sections[-1][1] == "thick"
    assert c.set_tilt_deg("20")
    assert c.reset_tilt()
    (changes, add) = adapter.tilts[-1]
    assert changes == {1: {2: 0.0}, 2: {1: 0.0}} and not add
    assert view.tools[1]["tilt"]["text"] == "0°"


def test_properties_show_the_tilt_of_the_handles(penv) -> None:
    import math

    adapter, view, c = penv
    data = adapter.read_data(None)
    data.lock(1).tilt = [0.0, 0.0, math.radians(12), math.radians(30), 0.0]
    adapter.text = data.to_json()
    c.refresh()
    c.select_locks([1])
    details = dict(d[:2] for d in view.props["details"])
    assert details["Tilt"] == "handle 3 12°, handle 4 30°"
    c.select_locks([1, 2])
    details = dict(d[:2] for d in view.props["details"])
    assert details["Tilt"] == "1 tilted: fringe_01"
    c.select_locks([2])
    assert "Tilt" not in dict(d[:2] for d in view.props["details"])


def test_the_next_lock_refuses_a_comma_and_keeps_its_width(penv) -> None:
    adapter, view, c = penv
    before = dict(c.new_lock)
    c.set_new_lock(width_cm="2,5")
    assert c.new_lock == before
    assert view.messages[-1][0].startswith('"2,5" is not a number: ') and view.messages[-1][1]
    c.set_new_lock(width_cm="5/2")
    assert c.new_lock["width_cm"] == 2.5


def test_tilt_texts_and_degrees() -> None:
    import math

    assert S.parse_degrees("12") == 12.0 and S.parse_degrees(" -7.5 deg ") == -7.5 and S.parse_degrees("30°") == 30
    assert S.parse_degrees("-7,5") is None and S.parse_degrees("nan") is None and S.parse_degrees("inf") is None and S.parse_degrees("") is None
    assert S.deg_text(12.04) == "12°" and S.deg_text(-0.01) == "0°" and S.deg_text(-7.5) == "-7.5°"
    assert S.handle_name(0) == "root" and S.handle_name(2) == "handle 3"
    lk = Lock(id=9, name="x", group="g", tilt=[0.0, math.radians(45)])
    assert S.lock_tilt_degrees(lk, 2) == pytest.approx([0.0, 45.0])
    assert S.tilt_detail(lk, 2) == "handle 2 45°" and S.tilt_detail(Lock(id=8, name="y", group="g"), 4) == ""
    locks = [Lock(id=1, name="a", group="g"), Lock(id=2, name="b", group="g")]
    assert S.who_text(locks, [(2, 0)]) == "2 locks, root of b"
    assert S.who_text(locks[:1], [(1, 3)]) == "a, handle 4"


def test_the_view_bar_never_lays_a_toggle_over_a_combo(app, prefs, monkeypatch) -> None:
    """t97 nit 8: at UI 1.5 and 540 px (under the one-line minimum of 566) the Deform toggle lay over Color by;
    the toggles now go under the combos when one line does not fit. Narrow widths only: pytest's offscreen Qt has no
    font folder here (glyphs are boxes, wider than text), so where one line fits is not measured here
    (tests/houdini/grooming/t98/panel_fit.py measures it with the Windows fonts: one line at UI 1 / 540 px)."""
    from tools.fx.grooming import ui as U

    def rect(ui, w):
        p = w.mapTo(ui, w.rect().topLeft())
        return p.x(), p.y(), w.width(), w.height()

    def overlap(a, b):
        return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]

    for scale, width, wrapped in ((1.5, 540, True), (1.5, 1000, None), (1.0, 400, None)):
        monkeypatch.setattr(U, "houdini_scale", lambda s=scale: s)
        adapter, ui, c = _qt(app, width)
        from tools.fx.grooming import ui_menubar as MB
        MB.set_rest_anim(ui, True, False)
        for w in (width + 40, width):                 # a real resize to the width (laid out again)
            ui.resize(w, 800)
            for _ in range(3):
                app.processEvents()
        combos = [rect(ui, w) for w in (ui._display_combo,)]   # W1: Color by is in the Display menu
        toggles = [rect(ui, w) for w in (ui._deform_btn, ui._isolate_btn, ui._xray_toggle)]
        assert not any(overlap(a, b) for a in combos for b in toggles), (scale, width, combos, toggles, ui.width())
        if wrapped is not None:
            assert (toggles[0][1] > combos[0][1] + combos[0][3] - 1) == wrapped, (scale, width, toggles, combos)
        ui.close()


LONG_NAME = "hair_back_left_side_behind_the_ear_long_lock_04"
STALE = ["hair_back_04: measured from the mesh", "Regions were split by an older rule: Update regions"]


@pytest.mark.parametrize("what", ["overview", "lock", "group", "drawn lock"])
@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_long_texts_never_widen_properties(app, prefs, real_font, monkeypatch, scale, what) -> None:
    """The reasons regions are out of date (W8 F4: one line, a sideways scroll bar) and a lock or group renamed without
    spaces wrap inside the pane."""
    from PySide6.QtWidgets import QLabel

    from tools.fx.grooming import ui as U

    monkeypatch.setattr(U, "houdini_scale", lambda: scale)
    adapter = SpineAdapter()
    _helen(adapter)
    data = adapter.read_data(adapter.node)
    data.regions_stale, data.stale_why = True, list(STALE)
    data.lock(3).name = data.lock(901).name = LONG_NAME
    data.groups[0].name = LONG_NAME + "_group"   # "bang": the group row selected below
    adapter.text = data.to_json()
    ui = U.GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    if what != "overview":
        kind, ids = {"group": (ctl.SEL_GROUP, ("bang",))}.get(what) or SELECTIONS[what]
        c.select(kind, ids)
        ui.set_selection(c.selection)
    ui.show()
    cut = []
    for width in (400, 760, 1100):
        ui.resize(int(width * scale), int(820 * scale))
        for _ in range(4):
            app.processEvents()
        need, room = ui._props_widget.minimumSizeHint().width(), ui._scroll.viewport().width()
        if need > room or ui._scroll.horizontalScrollBar().maximum():
            cut.append((width, need, room))
    shown = [w.text().replace("\u200b", "") for w in ui._props_widget.findChildren(QLabel)]
    ui.close()
    assert not cut, cut
    if what == "overview":
        assert "out of date: " + "; ".join(STALE) in shown   # every reason still in words
    else:
        assert any(LONG_NAME in s for s in shown)


def test_t250_curve_and_card_actions_from_the_panel(env) -> None:
    """t250 (the user, 2026-12-21): a drawn lock's Properties show its curve kind; Curve, Draw from its card and Measure
    from its card each call the adapter once (one undo step) on the right locks, and refuse the wrong kind of lock."""
    adapter, view, c = env
    calls = []

    def rec(name, locks_out):
        def fn(node, ids, *args, **kw):
            calls.append((name, list(ids), args, kw))
            return {"locks": list(ids) if locks_out else [], "message": name}
        return fn
    adapter.set_curve_kind = rec("set_curve_kind", True)
    adapter.convert_cards = rec("convert_cards", True)
    adapter.measure_from_card = rec("measure_from_card", True)
    c.select_locks([5])
    shape = c.properties(c.data())["drawn_shape"]
    assert shape["curve"] == "through" and shape["carded"] is False
    assert c.set_curve_kind("bezier") and calls[-1][:3] == ("set_curve_kind", [5], ("bezier",))
    assert c.card_measure() and calls[-1][:2] == ("measure_from_card", [5])
    assert c.card_draw() is False and view.messages[-1][1]          # a drawn lock is no lock of the mesh
    c.select_locks([2, 3])
    assert c.card_draw() and calls[-1][0] == "convert_cards" and calls[-1][1] == [2, 3]
    assert calls[-1][3].get("kind") in ("through", "smooth", "bezier")
    assert c.card_measure() is False and view.messages[-1][1]
