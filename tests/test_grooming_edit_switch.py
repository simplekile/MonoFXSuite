"""The user, 2026-12-09: "while editing one lock, double-clicking another lock should edit that lock straight away".
The pick rule is `points_keys.edit_switch` (tests in test_grooming_points_keys.py); this checks the state uses it."""
from __future__ import annotations

import ast
from pathlib import Path

STATE_SRC = (Path(__file__).resolve().parents[1] / "apps" / "houdini" / "grooming_points_state.py").read_text(
    encoding="utf-8")


def _source(cls: str, name: str) -> str:
    for node in ast.walk(ast.parse(STATE_SRC)):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for f in node.body:
                if isinstance(f, ast.FunctionDef) and f.name == name:
                    return ast.get_source_segment(STATE_SRC, f)
    raise KeyError(name)



def test_the_states_double_click_in_edit_switches_lock() -> None:
    """The user, 2026-12-09: a double-click in Edit on a lock not edited edits it (`pk.edit_switch`, Shift adds), the
    earlier solo is forgotten (Esc then goes to Select with the new lock); on an edited lock the solo stays."""
    dbl = _source("PointsTool", "onMouseDoubleClickEvent")
    assert "pk.edit_switch(self.picks, lid, add=shift)" in dbl and "shift = bool(dev.isShiftKey())" in dbl
    assert dbl.index('LIVE.pop("solo_from", None)') < dbl.index("pk.solo(")
    assert "self._write_picks(new, why)" in dbl


def _function(name: str) -> str:
    for node in ast.parse(STATE_SRC).body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(STATE_SRC, node)
    raise KeyError(name)


def test_a_double_click_is_always_consumed_and_its_press_never_reaches_houdini() -> None:
    """t172 (the user: "a double-click on a lock exits Edit points"): the double-click is consumed whatever it changes
    (Houdini's own double-click picks in the viewport), and a press right after it near it is the double-click's own,
    taken as nothing rather than left to Houdini (in Edit a press on no handle is)."""
    dbl = _source("PointsTool", "onMouseDoubleClickEvent")
    body = dbl.split("pk.STATE.tool != pk.TOOL_POINTS:", 1)[1].split("return False", 1)[1]   # past the tool-off guard
    assert "return False" not in body.split("except Exception", 1)[0]
    assert body.rstrip().endswith("return True")
    assert 'LIVE["double_at"]' in dbl
    mouse = _source("PointsTool", "_mouse")
    assert mouse.index("_keep_selected(self.node)") < mouse.index("self._double_press(mx, my)") < mouse.index(
        "self._press(")
    press = _source("PointsTool", "_double_press")
    assert "pk.GESTURE_CANCELLED" in press and "DOUBLE_PRESS_S" in press and "self._edit_hit(" in press


def test_nothing_selected_reselects_the_node_and_another_node_ends_the_tool() -> None:
    """t172: the tool ends when ANOTHER node is selected; with nothing selected the viewer is still in this node's
    state, so the node is selected again (undo off) at a press, a draw and when Houdini took the state away."""
    keep = _function("_keep_selected")
    assert "ps._others_selected(node)" in keep and "another node is selected" in keep
    assert "hou.undos.disabler()" in keep and "node.setSelected(True, clear_all_selected=True)" in keep
    assert "_not_ours(self.node)" not in STATE_SRC
    assert "_keep_selected(node)" in _function("_came_back")
    assert "_keep_selected(self.node)" in _source("PointsTool", "_mouse_draw")


def test_a_double_click_on_empty_space_in_edit_leaves_the_lock_as_esc_does() -> None:
    """t172d (the user, 2026-12-10: "a double-click outside should also leave the lock"): in Edit, a double-click on
    no lock and no handle, ring or grip is Esc (Select with the lock still picked; from a lock edited alone, the
    earlier picks), still consumed. A double-click on a lock keeps its rules (another lock, one lock alone)."""
    dbl = _source("PointsTool", "onMouseDoubleClickEvent")
    leave = "pk.STATE.step == pk.STEP_EDIT and lid is None and self._edit_hit(M, (mx, my)) is None"
    assert leave in dbl
    branch = dbl.split(leave, 1)[1].split("if pk.STATE.step == pk.STEP_EDIT:", 1)[0]
    assert 'self._step_event("esc")' in branch and "return True" in branch
    assert dbl.index(leave) < dbl.index("pk.edit_switch(")
