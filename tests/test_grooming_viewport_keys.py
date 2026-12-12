"""t164: T / R / E / Y / Q and I over the viewer while Edit points or Draw lock is on never start Houdini's own tool
(the user's reports via 077, 2026-12-09: T right after drawing a lock started Houdini's Move and ended the tool; I left
it too). `points_keys.viewport_key` decides, the state's application key filter applies it."""
from __future__ import annotations

import os
import re

from tools.fx.grooming import points_keys as pk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_no_handle_shown_takes_houdinis_tool_keys():
    for tool, step in ((pk.TOOL_POINTS, pk.STEP_SELECT), (pk.TOOL_DRAW, pk.STEP_SELECT),
                       (pk.TOOL_POINTS, pk.STEP_EDIT)):
        for k in pk.HOUDINI_TOOL_KEYS:
            assert pk.viewport_key(k, tool, step, handle_shown=False) == pk.VIEWPORT_TAKE, (tool, step, k)
            assert pk.viewport_key(k.upper(), tool, step, handle_shown=False) == pk.VIEWPORT_TAKE


def test_a_shown_handle_keeps_houdinis_t_r_e_y():
    for k in "trey":
        assert pk.viewport_key(k, pk.TOOL_POINTS, pk.STEP_EDIT, handle_shown=True) is None
    assert pk.viewport_key("q", pk.TOOL_POINTS, pk.STEP_EDIT, handle_shown=True) == pk.VIEWPORT_TAKE
    for k in "trey":                       # Select and Draw never show the handle, whatever was asked
        assert pk.viewport_key(k, pk.TOOL_POINTS, pk.STEP_SELECT, handle_shown=True) == pk.VIEWPORT_TAKE
        assert pk.viewport_key(k, pk.TOOL_DRAW, pk.STEP_SELECT, handle_shown=True) == pk.VIEWPORT_TAKE


def test_i_isolates_in_edit_points_and_is_taken_in_draw():
    for step in pk.STEPS:
        for shown in (False, True):
            assert pk.viewport_key("i", pk.TOOL_POINTS, step, shown) == pk.VIEWPORT_ISOLATE
    assert pk.viewport_key("i", pk.TOOL_DRAW, pk.STEP_SELECT, False) == pk.VIEWPORT_TAKE


def test_other_tools_and_other_keys_are_left_alone():
    for tool in (pk.TOOL_SELECT, pk.TOOL_PAINT):
        for k in pk.HOUDINI_TOOL_KEYS + (pk.ISOLATE_KEY,):
            assert pk.viewport_key(k, tool, pk.STEP_SELECT, False) is None
    for k in ("a", "w", "x", "d", "f", "u", ""):
        assert pk.viewport_key(k, pk.TOOL_POINTS, pk.STEP_SELECT, False) is None


def test_messages_say_what_to_do():
    assert "Enter" in pk.viewport_key_message("t", pk.TOOL_POINTS, pk.STEP_SELECT)
    assert "pick a handle" in pk.viewport_key_message("r", pk.TOOL_POINTS, pk.STEP_EDIT)
    assert "drawing" in pk.viewport_key_message("e", pk.TOOL_DRAW, pk.STEP_SELECT)
    assert "Q" in pk.viewport_key_message("q", pk.TOOL_POINTS, pk.STEP_EDIT)


def test_the_state_filter_maps_every_key_it_must_take():
    with open(os.path.join(ROOT, "apps", "houdini", "grooming_points_state.py"), encoding="utf-8") as fh:
        text = fh.read()
    table = re.search(r"VIEWPORT_QT_KEYS = \{([^}]*)\}", text).group(1)
    letters = dict((int(a, 16), b) for a, b in re.findall(r'(0x[0-9A-Fa-f]+): "([a-z])"', table))
    assert sorted(letters.values()) == sorted(pk.HOUDINI_TOOL_KEYS + (pk.ISOLATE_KEY, pk.PEN_KEY.lower(), "p"))
    # Enter (Return, keypad Enter), Backspace (the Pen and the Shell tool), Del (the Shell tool): Qt's Key_Return /
    # Key_Enter / Key_Backspace / Key_Delete
    named = dict((int(a, 16), b) for a, b in re.findall(r'(0x[0-9A-Fa-f]+): "([a-z]{2,})"', table))
    assert named == {0x01000004: "enter", 0x01000005: "enter", 0x01000003: "backspace", 0x01000007: "delete"}
    assert all(pk.pen_key(v) or pk.shell_viewport_key(v, True) for v in named.values())
    for code, letter in letters.items():
        assert code == ord(letter.upper())             # Qt's Key_A..Key_Z are the upper-case ASCII codes


def test_the_view_menu_names_i():
    # t164 (menu A): I shows in the hotkey column, not in the label
    assert dict(pk.VIEW_ITEMS)["view_isolate"] == "Isolate the picked locks"
    assert pk.menu_hotkey_text("view_isolate") == "I"


def test_a_taken_mode_key_sets_the_record_and_houdinis_handle():
    """t164 real keys: with the handle parked (Section, or before a placement enables it again) the filter takes T / R
    / E and the state sets the mode on its record AND on Houdini's handle (R after Section left the HUD on Rotate and
    the handle on Scale); the "pick a handle" line only when no handle is picked."""
    with open(os.path.join(ROOT, "apps", "houdini", "grooming_points_state.py"), encoding="utf-8") as fh:
        text = fh.read()
    body = text[text.index("def _viewport_key("):text.index("def _key_filter(")]
    assert "state.set_handle_mode(pk.MODE_KEYS[letter])" in body
    assert "picked = bool(state.picks.handle_list())" in body and "if not picked:" in body


def test_set_handle_mode_leaves_section_and_sets_the_handle(monkeypatch):
    import sys
    import types
    from unittest import mock
    monkeypatch.setitem(sys.modules, "hou", sys.modules.get("hou") or mock.MagicMock())
    from apps.houdini import grooming_points_state as S
    rec = pk.ToolRecord()
    monkeypatch.setattr(pk, "STATE", rec)
    pk.update(rec, mode=pk.SECTION_MODE)
    calls = []
    handle = types.SimpleNamespace(applySettings=lambda text: calls.append(text))
    me = types.SimpleNamespace(handle=handle, _mode_changed=lambda: calls.append("changed"))
    S.PointsTool.set_handle_mode(me, "rotate")
    assert rec.mode == "rotate" and calls == ["translate(0) rotate(1) scale(0)", "changed"]
    S.PointsTool.set_handle_mode(me, "move")
    assert rec.mode == "move" and calls[-2:] == ["translate(1) rotate(0) scale(0)", "changed"]
    calls.clear()
    S.PointsTool.set_handle_mode(me, "move")             # the same mode: the handle again, nothing else
    assert calls == ["translate(1) rotate(0) scale(0)"]


def test_the_filter_takes_the_shell_tools_keys_only_while_it_is_on():
    """Lead 105 (2026-12-12): the Shell tool's P (part) is Houdini's floating parameter pane in the Scene Viewer, its
    Enter / Backspace / Del are Houdini's accept / operator menu / delete: the filter takes them while it is on."""
    for k in ("p", "enter", "backspace", "delete"):
        assert pk.shell_viewport_key(k, True) == k
        assert pk.shell_viewport_key(k, False) is None
    for k in ("o", "t", "esc", "x", ""):
        assert pk.shell_viewport_key(k, True) is None


def test_the_shell_tools_keys_are_houdinis_in_the_scene_viewer():
    """Why the filter takes them: Houdini 22 binds P, Enter, Backspace and Del in the Scene Viewer."""
    import glob
    import json
    import pytest
    files = glob.glob("C:/Program Files/Side Effects Software/Houdini 22*/houdini/config/Hotkeys/"
                      "HotkeyDefaultBindings.json")
    if not files:
        pytest.skip("Houdini 22 not installed")
    ctx = json.load(open(files[-1], encoding="utf-8"))["contexts"]
    gview = {k for c in ctx if c["symbol"] == "h.pane.gview" for b in c["bindings"] for k in b["keys"]}
    assert {"P", "Enter", "Backspace", "Del"} <= gview
