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
    assert sorted(letters.values()) == sorted(pk.HOUDINI_TOOL_KEYS + (pk.ISOLATE_KEY,))
    for code, letter in letters.items():
        assert code == ord(letter.upper())             # Qt's Key_A..Key_Z are the upper-case ASCII codes


def test_the_view_menu_names_i():
    # t164 (menu A): I shows in the hotkey column, not in the label
    assert dict(pk.VIEW_ITEMS)["view_isolate"] == "Isolate the picked locks"
    assert pk.menu_hotkey_text("view_isolate") == "I"
