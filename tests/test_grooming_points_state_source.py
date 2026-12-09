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
    for gone in ("HELD_KEYS", "KEY_ROTATE", "KEY_SCALE", "pk.PICK_PX", "click_selection", "HANDLE_CM"):
        assert not re.search(r"\b" + re.escape(gone) + r"\b", SRC), gone


def test_the_two_hotkeys_are_plus_and_ctrl_a():
    """Shift + = is Houdini's own viewport subdivision, which ran before the state saw "+" (t96, real keys): it is the
    hotkey of the state's "handles_more" item. B7' adds Ctrl + A (pick all, the user) the same way. Never a letter
    alone (T / R / E / Y are Houdini's), except v0.3's Section mode: U, and [ / ] for its falloff (the user's pick A,
    2026-12-04; checked free in Houdini's default keymap where the state runs, t110 section_mode/hotkeys.txt)."""
    from tools.fx.grooming import points_keys as pk
    # B7' item 13: and one in the loop over the lock operations (Ctrl + D / C / V, Ctrl + Shift + V, Del); v0.3: one in
    # the loop over Section's keys
    # W1 (P5): one more loop, L = Draw lock and B = Paint
    assert pk.TOOL_KEYS == {"draw": "L", "paint": "B"}
    # t147: one more, F = Frame the picked locks (the hotkey of view_frame, as Paint binds F)
    # t164 (menu A): one loop binds every own key of `pk.MENU_HOTKEYS` (I and "-" join them)
    assert SRC.count("addDefaultBinding(") == 1 and "addDefaultBinding(HOTKEY_CONTEXT, cmd, [value])" in SRC
    assert pk.FRAME_HOTKEY == "F" and (pk.SECTION_HOTKEY, pk.FALLOFF_LESS_HOTKEY, pk.FALLOFF_MORE_HOTKEY) == (
        "U", "[", "]")
    assert set(pk.LOCK_OPS) == {"duplicate", "copy", "paste_lock", "paste_shape", "remove"}
    own = {i: k for i, (kind, k) in pk.MENU_HOTKEYS.items() if kind == "own"}
    assert own["handles_more"] == pk.MORE_HOTKEY == "Shift+=" and pk.handle_step(pk.MORE_HOTKEY) == 1
    assert own["pick_all"] == pk.ALL_HOTKEY == "Ctrl+A" and pk.key_action(pk.ALL_HOTKEY, pk.STEP_SELECT) == "all"
    assert own["mode_section"] == "U" and own["view_frame"] == "F" and own["tool_draw"] == "L"
    assert own["op_remove"] == "Del" and own["handles_less"] == "-" and own["view_isolate"] == "I"
    # never a letter Houdini or the filter handles: T / R / E / Y / Q show Houdini's own symbol, never a binding
    assert not {k.lower() for k in own.values()} & set(pk.HOUDINI_TOOL_KEYS)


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


def test_a_deleted_node_ends_the_tool():
    """t96 k1e: Houdini exits the node's state after the node is gone, so `_on()` was False in onExit, `_came_back` was
    never asked and the record stayed on Edit points. onExit asks it whenever the record has the tool on; `_came_back`
    ends a tool whose node is gone."""
    on_exit = _method("PointsTool", "onExit")
    assert "_came_back" in on_exit and "_on()" not in on_exit and "pk.STATE.tool" in on_exit
    assert "the node is gone" in _function("_came_back")


def test_b6_the_state_uses_the_t97_fixes():
    """B6' (t97): the pure rules are tested in test_grooming_points_keys / _view; here, that the state calls them."""
    esc = _function("escape")
    assert "pk.escape_action(" in esc and "pk.GESTURE_CANCELLED" in esc and "'cancelled'" in esc
    mouse = _method("PointsTool", "_mouse")
    assert "pk.GESTURE_CANCELLED" in mouse and "pk.gesture_over(" in mouse
    to_state = _method("PointsTool", "onHandleToState")
    assert "pv.snap_roots(worlds, h['pairs'], self.on_skin, h['base']" in to_state and "mode == 'move'" not in to_state and "h.get('cancelled')" in to_state
    assert "h.get('cancelled')" in _method("PointsTool", "_handle_commit")
    assert "pv.near_centre(" in _method("PointsTool", "_edit_hit")
    pre = _method("PointsTool", "onMenuPreOpen")
    assert "pk.menu_labels(" in pre and "LIVE['menu_open'] = True" in pre
    assert "_menu_takes_esc()" in _function("_key_filter")
    assert "_sync_handle_mode" in _method("PointsTool", "onKeyTransitEvent")
    assert "settingValue(" in _method("PointsTool", "_sync_handle_mode")
    start = _method("PointsTool", "_drag_start")
    assert "_write_picks" not in start and "new_picks" in start          # one undo step: written at release
    release = _method("PointsTool", "_release")
    assert "hou.undos.group(config.UNDO_SPINE['move'])" in release and "_write_picks(new" in release


def test_the_filter_reads_t_r_e_without_taking_them():
    """t98 GUI b6d: Houdini's handle takes T / R / E before onKeyTransitEvent, so the application filter reads them
    (KeyPress, no modifier, never returning True for them) and the HUD's mode follows over the viewer only."""
    f = _function("_key_filter")
    assert "MODE_QT_KEYS.get(" in f and "_mode_key_seen(" in f
    seen = _function("_mode_key_seen")
    assert "qtScreenGeometry().contains(" in seen and "_sync_handle_mode(key)" in seen


def test_step_change_sets_the_hud_rows_before_their_values():
    """B7' GUI pass 2: Esc from a lock edited alone wrote the picks (and showed Select's HUD values) while Edit's
    template was up; Houdini raised KeyError 'through' and the double-click and hotkeys after it did nothing. Where
    `_step_event` changes the step and writes picks, the HUD template comes first."""
    src = _method("PointsTool", "_step_event")
    for call in re.finditer(r"self\._write_picks\(", src):
        assert src.rfind("self._hud_template()", 0, call.start()) > src.rfind("pk.update(step=", 0, call.start())


def test_the_toolbar_is_bound_from_points_keys_and_calls_the_panel():
    """W1 (P3 T): every toolbar parm comes from `points_keys.TOOLBAR`; changes go to the panel's controller through
    `grooming_workspace.toolbar` (the radial menu's way); the values are written with `_setCurrentStateParm`."""
    tpl = _function("template")
    assert "bind_toolbar(t)" in tpl and "bindParameter" not in tpl
    bind = _function("bind_toolbar")
    assert "pk.TOOLBAR" in bind and "menu_as_button_strip=True" in bind
    changed = _method("PointsTool", "onParmChangeEvent")
    assert "pk.toolbar_change(" in changed and "gw.toolbar(*call)" in changed
    shown = _method("PointsTool", "_show_toolbar")
    assert "_setCurrentStateParm" in shown and "pk.toolbar_visible(" in shown and "pk.toolbar_enabled(" in shown


def test_the_tools_line_is_the_states_prompt_sent_when_it_changes():
    """t172 (the user: Houdini's status line flickers while Edit points is on): the tool's line is the viewer state's
    prompt (`setPromptMessage`, which Houdini keeps while the state runs), sent only when its text changes and cleared
    when the state closes; `show()` never writes the status message, which Houdini's own prompt took turns with."""
    show = _method("PointsTool", "show")
    assert "setStatusMessage" not in show and "self._prompt(pk.status_text(" in show
    prompt = _method("PointsTool", "_prompt")
    assert "if text == self.prompt:" in prompt and "setPromptMessage(text, hou.promptMessageType.Prompt)" in prompt
    assert prompt.index("if text == self.prompt:") < prompt.index("setPromptMessage")
    assert "clearPromptMessage()" in _method("PointsTool", "_close")
    assert "self.prompt = None" in _method("PointsTool", "__init__")


def test_an_idle_draw_does_not_empty_the_rings_again_every_time():
    """t172c (CPU high with Edit points idle): outside Section the rings and grips were set to a new empty geometry on
    every draw. They are emptied once (`ring_key` "empty") and drawn again when Section's key changes."""
    draw = _method("PointsTool", "onDraw")
    assert "elif self.ring_key != 'empty':" in draw
    assert draw.index("elif self.ring_key != 'empty':") < draw.index("self.d_rings.setGeometry(hou.Geometry())")
    assert "self.ring_key = 'empty'" in draw


def test_an_echo_of_the_toolbars_own_write_shows_nothing_again():
    """t172c (measured in GUI Houdini, Edit points idle): `show()` wrote the hidden Tip taper field, Houdini sent it
    back as `onParmChangeEvent`, and the state showed again for it: ~225 events and 19 shows a second. An echo
    (`points_keys.field_echo`) queues no show, and `_show_toolbar` writes a parm only when its text changed."""
    ev = _method("PointsTool", "onParmChangeEvent")
    assert "echo = pk.field_echo(name, value, pk.STATE)" in ev
    assert "elif not echo:" in ev and ev.count("self.queue_show()") == 3
    bar = _method("PointsTool", "_show_toolbar")
    assert "if self.bar_put.get(name) == text:" in bar and "self.bar_put[name] = text" in bar
    assert bar.index("if self.bar_put.get(name) == text:") < bar.index("put(name, text)")
    assert "self.bar_put: dict = {}" in _method("PointsTool", "__init__")
