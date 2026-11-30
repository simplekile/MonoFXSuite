"""The Edit points viewer state (B3', `apps/houdini/grooming_points_state.py`) needs hou, so these read its source:
the rules of the redesign that a refactor could quietly undo (the node's own state, Houdini's handle, Esc only in
the filter, keys from onKeyTransitEvent, one writer of the view, picks through the undoable parm, no first-state
leftovers)."""

import ast
import pathlib
import re

from tools.fx.grooming import config

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = (ROOT / "apps/houdini/grooming_points_state.py").read_text("utf-8")
TREE = ast.parse(RAW)


def _code(node) -> str:
    """The code of a node without its docstrings and comments (the prose may name what the code must not do)."""
    for n in ast.walk(node):
        body = getattr(n, "body", None)
        first = body[0] if isinstance(body, list) and body else None
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            n.body = body[1:] or [ast.Pass()]
    return ast.unparse(node)


SRC = _code(ast.parse(RAW))


def _method(cls: str, name: str) -> str:
    for node in ast.walk(TREE):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == name:
                    return _code(item)
    raise AssertionError(f"{cls}.{name} missing")


def _function(name: str) -> str:
    for node in TREE.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return _code(node)
    raise AssertionError(f"{name} missing")


def test_the_state_is_the_node_types_own():
    assert config.POINTS_STATE == config.HDA_TYPE == "mono::grooming::0.1"
    assert "STATE = config.POINTS_STATE" in SRC
    assert "enterCurrentNodeState()" in _function("_enter")
    assert "request_new_on_generate" not in SRC            # never entered by name as a nodeless state


def test_houdinis_xform_handle_is_bound():
    t = _function("template")
    assert "bindHandle('xform', HANDLE, cache_previous_parms=True)" in t
    for cb in ("onStateToHandle", "onBeginHandleToState", "onHandleToState", "onEndHandleToState"):
        _method("PointsTool", cb)


def test_the_handle_writes_once_at_changed_and_never_for_an_empty_drag():
    h2s = _method("PointsTool", "onHandleToState")
    assert "hou.uiEventReason.Changed" in h2s and "_handle_commit" in h2s
    commit = _method("PointsTool", "_handle_commit")
    assert "if not h['worlds']:" in commit                  # the empty begin / end of an M press writes nothing
    assert "beginStateUndo" not in SRC                      # the handle's own drag is the undo step


def test_the_filter_takes_esc_only_and_letters_come_from_transit():
    f = _function("_key_filter")
    assert "Key_Escape" in f and not re.search(r"Key_(R|E|D|T|Y|N)\b", f)
    _method("PointsTool", "onKeyTransitEvent")
    assert "isAutoRepeat" in _method("PointsTool", "onKeyTransitEvent")
    for gone in ("HELD_KEYS", "KEY_ROTATE", "KEY_SCALE", "pk.PICK_PX", "click_selection", "HANDLE_CM",
                 "PluginHotkeyDefinitions", "addDefaultBinding"):
        assert not re.search(r"\b" + re.escape(gone) + r"\b", SRC), gone


def test_one_writer_of_the_view_and_no_geometry_selection():
    assert "setCurrentGeometrySelection" not in SRC
    assert "set_focus(" not in SRC                          # its selection clearing is what the state must not do
    view = _method("PointsTool", "_apply_view")
    assert "PARM_FOCUS" in view and "set_strands" in view and "set_xray_opacity" in view
    picks = _method("PointsTool", "_write_picks")
    assert "set_picks" in picks and "_apply_view" in picks   # the view in the same call as the pick


def test_picks_follow_undo_through_the_parm():
    changed = _method("PointsTool", "_parm_changed")
    assert "config.PICKS_PARM" in changed
    assert "picks(self.node)" in _method("PointsTool", "refresh")


def test_tilt_ring_adds_to_every_picked_handle():
    t = _method("PointsTool", "_tilt_release")
    assert "set_tilt(self.node, tilts, add=True)" in t


def test_the_hda_registers_the_state_on_load_and_create():
    import inspect
    from apps.houdini import grooming_adapter as ga
    assert "register_points_state()" in inspect.getsource(ga.on_loaded)
    assert "register_points_state()" in inspect.getsource(ga.on_created)
    ga.register_points_state()          # no hou here: does nothing, raises nothing
