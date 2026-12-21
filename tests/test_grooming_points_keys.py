"""The pure part of the Edit points / Draw lock viewer state (v0.2b B3): `tools/fx/grooming/points_keys.py`."""

import math

import pytest

from tools.fx.grooming import config
from tools.fx.grooming import points_keys as pk


@pytest.fixture
def rec():
    return pk.ToolRecord()


@pytest.fixture
def heard():
    """The shared record back to its first values, a hook recording what it was called with."""
    got = []
    keep = pk.HOOKS["tool"]
    pk.STATE.__init__()
    pk.HOOKS["tool"] = [lambda r: got.append(r.as_dict())]
    yield got
    pk.HOOKS["tool"] = keep
    pk.STATE.__init__()


def test_interface_names():
    assert (pk.TOOL_SELECT, pk.TOOL_POINTS, pk.TOOL_DRAW, pk.TOOL_PAINT) == ("select", "points", "draw", "paint")
    assert pk.MODES == ("move", "rotate", "scale", "redraw", "section")   # v0.3 B3: Section (U)
    for field in ("tool", "mode", "lock_ids", "width_cm", "thick_cm", "taper"):
        assert hasattr(pk.STATE, field)
    assert "tool" in pk.HOOKS
    assert pk.STATE.width_cm == config.DRAWN_WIDTH_CM and pk.STATE.taper == config.DRAWN_TAPER_NEW


def test_update_calls_hooks_once_per_change(heard):
    assert pk.update(tool="points", lock_ids=[3, 3, 5])
    assert heard[-1]["tool"] == "points" and heard[-1]["lock_ids"] == [3, 5]
    assert len(heard) == 1
    assert not pk.update(tool="points")          # nothing changed: no call
    assert len(heard) == 1
    pk.update(mode="rotate")
    assert len(heard) == 2 and heard[-1]["mode"] == "rotate"


def test_update_with_one_callable_and_a_hook_that_raises(heard):
    got = []
    pk.HOOKS["tool"] = lambda r: got.append(r.tool)
    pk.update(tool="draw")
    assert got == ["draw"]

    def bad(_r):
        raise RuntimeError("panel bug")
    pk.HOOKS["tool"] = [bad, lambda r: got.append(r.tool)]
    pk.update(tool="points")                     # the bad hook does not stop the tool nor the next hook
    assert got == ["draw", "points"]


def test_update_refuses_unknown(rec):
    with pytest.raises(ValueError):
        pk.update(rec, tool="brush")
    with pytest.raises(ValueError):
        pk.update(rec, mode="twist")
    with pytest.raises(KeyError):
        pk.update(rec, colour="red")


def test_new_lock_values_clamped(rec):
    pk.update(rec, width_cm=0.0, thick_cm=1e9, taper=-3)
    assert rec.width_cm == pk.WIDTH_MIN_CM and rec.thick_cm == pk.THICK_MAX_CM and rec.taper == 0.0
    pk.update(rec, width_cm=float("nan"))        # not finite: kept
    assert rec.width_cm == pk.WIDTH_MIN_CM


def test_reset_keeps_new_lock_values(rec):
    pk.update(rec, tool="draw", width_cm=3.0, lock_ids=[4], mode="scale", held="rotate")
    pk.reset(rec)
    assert rec.tool == "select" and rec.lock_ids == [] and rec.held == ""
    assert rec.width_cm == 3.0 and rec.mode == "scale"


def test_handle_keys_and_counts():
    assert pk.handle_step("-") == -1 and pk.handle_step("Minus") == -1
    assert pk.handle_step("+") == 1 and pk.handle_step("Shift+=") == 1 and pk.handle_step("=") == 1
    assert pk.handle_step("r") == 0
    assert pk.handle_step("PadMinus") == -1 and pk.handle_step("PadPlus") == 1        # Houdini 22's keypad (t96)
    assert pk.next_count(4, -1) == config.HANDLES_MIN
    assert pk.next_count(12, 1) == config.HANDLES_MAX
    assert pk.next_count(6, 1) == 7


def test_bar_handles():
    assert pk.bar_handles(0) is None and pk.bar_handles(-2) is None
    assert pk.bar_handles(2) == config.HANDLES_MIN
    assert pk.bar_handles(99) == config.HANDLES_MAX
    assert pk.bar_handles("7") == 7


def test_scale_and_wheel():
    assert pk.scale_factor(0) == 1.0
    assert math.isclose(pk.scale_factor(pk.SCALE_DOUBLE_PX), 2.0)
    assert math.isclose(pk.scale_factor(-pk.SCALE_DOUBLE_PX), 0.5)
    assert pk.scale_factor(1e9) == pk.SCALE_MAX and pk.scale_factor(-1e9) == pk.SCALE_MIN
    assert pk.scale_factor(float("nan")) == 1.0
    assert math.isclose(pk.wheel_width(2.0, 1), 2.2)
    assert pk.wheel_width(2.0, -1e6) == pk.WIDTH_MIN_CM


def test_signed_angle_right_handed():
    z = (0.0, 0.0, 1.0)
    assert math.isclose(pk.signed_angle((1, 0, 0), (0, 1, 0), z), 90.0)
    assert math.isclose(pk.signed_angle((1, 0, 0), (0, -1, 0), z), -90.0)
    # the parts along the axis are dropped
    assert math.isclose(pk.signed_angle((1, 0, 5), (0, 1, -3), z), 90.0)
    assert pk.signed_angle((0, 0, 1), (1, 0, 0), z) == 0.0
    assert pk.signed_angle((1, 0, 0), (0, 1, 0), (0, 0, 0)) == 0.0


def test_map_handle():
    assert pk.map_handle(0, 5, 8) == 0
    assert pk.map_handle(4, 5, 8) == 7          # tip to tip
    assert pk.map_handle(2, 5, 9) == 4          # middle to middle
    assert pk.map_handle(1, 5, 4) == 1
    assert 1 <= pk.map_handle(3, 12, 4) <= 2    # never the root or the tip for an inner handle


def test_is_drag_and_nearest():
    assert not pk.is_drag((10, 10), (12, 11))
    assert pk.is_drag((10, 10), (10, 10 + pk.DRAG_PX))
    assert pk.nearest({3: 9.0, 1: 5.0, 2: 5.0}, 14.0) == 1
    assert pk.nearest({3: 20.0}, 14.0) is None


def test_handles_text():
    assert pk.handles_text([5, 5], [None, None]) == "auto (5)"
    assert pk.handles_text([8, 8], [8, 8]) == "8"
    assert pk.handles_text([8, 5], [8, None]) == "mixed"
    assert pk.handles_text([], []) == ""


def test_bar_values_and_visibility(rec):
    locks = {1: {"count": 8, "count_set": 8}, 2: {"count": 8, "count_set": 8}, 3: {"count": 5, "count_set": None}}
    pk.update(rec, lock_ids=[1, 2], mode="scale")
    b = pk.bar_values(rec, locks)
    assert b["drag_mode"] == pk.MODES.index("scale") and b["handles"] == 8
    pk.update(rec, lock_ids=[1, 3])
    assert pk.bar_values(rec, locks)["handles"] == pk.HANDLES_AUTO
    vis = pk.bar_visible("points")
    assert vis["drag_mode"] and vis["handles"] and not vis["width"]
    vis = pk.bar_visible("draw")
    assert vis["width"] and vis["thickness"] and vis["taper"] and not vis["drag_mode"]


def test_field_change(rec):
    assert pk.field_change("drag_mode", 1, rec) == {"mode": "rotate"}
    assert pk.field_change("drag_mode", 0, rec) == {}              # already move
    assert pk.field_change("drag_mode", 9, rec) == {}
    assert pk.field_change("handles", 0, rec) == {"handles": None}
    assert pk.field_change("handles", 7, rec) == {"handles": 7}
    assert pk.field_change("width", rec.width_cm, rec) == {}
    assert pk.field_change("width", 3.0, rec) == {"width_cm": 3.0}
    assert pk.field_change("taper", 5, rec) == {"taper": 1.0}
    assert pk.field_change("nothing", 1, rec) == {}


def test_field_echo_tells_houdinis_echo_from_a_refused_value(rec):
    """t172c: the toolbar's own write of the record's value comes back as a parm change; it must show nothing again
    (showing again for it looped: CPU high, the status line flickering, Edit points idle)."""
    assert pk.field_echo("taper", rec.taper, rec) and pk.field_echo("taper", str(rec.taper), rec)
    assert pk.field_echo("width", rec.width_cm, rec) and pk.field_echo("thickness", rec.thick_cm, rec)
    assert pk.field_echo("drag_mode", 0, rec)                     # move, as the record has
    rec.taper = 1.0
    assert pk.field_change("taper", 5, rec) == {} and not pk.field_echo("taper", 5, rec)   # refused: shown again
    assert not pk.field_echo("taper", "abc", rec) and not pk.field_echo("taper", float("nan"), rec)
    assert not pk.field_echo("width", 3.0, rec) and not pk.field_echo("nothing", 1, rec)
    assert not pk.field_echo("drag_mode", 1, rec)


def test_no_hou_no_qt():
    import sys
    assert "hou" not in pk.__dict__
    src = open(pk.__file__, encoding="utf-8").read()
    assert "import hou" not in src and "PySide" not in src
    assert "\r\n" not in open(pk.__file__, "rb").read().decode("utf-8")
    assert sys.modules.get("tools.fx.grooming.points_keys") is pk


# ---- the Edit points redesign (mockup A, 2026-11-30): T / R / E are Houdini's, the pick model ----

def test_drag_mode_has_no_held_rotate_scale_key():
    """R / E are Houdini's sticky handle modes now: the mode is the handle's; only the strip's Redraw is armed for
    one drag; Shift adds to the picks and no longer redraws."""
    assert pk.drag_mode("move") == "move" and pk.drag_mode("scale") == "scale"
    assert pk.drag_mode("move", held="redraw") == "redraw"
    assert pk.drag_mode("rotate", held="", shift=True) == "rotate"
    assert pk.drag_mode("bogus") == "move"
    assert not hasattr(pk, "KEY_HOLD") and "hold_rotate" not in [i for i, _l, _k in pk.menu_items()]
    # t164 (menu A): keys only in the hotkey column, never in a label
    assert not any("(" in t for _i, t, _k in pk.menu_items(pk.STEP_EDIT) + pk.menu_items(pk.STEP_SELECT)
                   if not t.startswith("Section"))


def test_the_key_filter_keeps_only_esc():
    for key in ("Esc", "escape"):
        assert pk.filter_takes(key)
    for key in ("r", "e", "t", "y", "d", "n", "Shift+N", "Enter", "-", "+"):
        assert not pk.filter_takes(key)


def test_key_actions_per_step():
    S, E = pk.STEP_SELECT, pk.STEP_EDIT
    assert pk.key_action("Esc", S) == "esc" and pk.key_action("Esc", E) == "esc"
    assert pk.key_action("Enter", S) == "enter" and pk.key_action("Return", S) == "enter"
    assert pk.key_action("Ctrl+A", S) == "all" and pk.key_action("ctrl+a", E) == "all"     # B7': Ctrl + A
    assert pk.key_action("n", S) is None and pk.key_action("Shift+N", E) is None           # N is Houdini's again
    assert pk.key_action("-", E) == "less" and pk.key_action("+", E) == "more"
    assert pk.key_action("-", S) is None                     # handles only while editing
    for key in ("r", "e", "t", "y", "d"):                    # Houdini's own: handle modes, Display Options
        assert pk.key_action(key, E) is None and pk.key_action(key, S) is None
    assert pk.key_action("ctrl+a", S, auto_repeat=True) is None


def test_steps_enter_double_click_and_esc():
    S, E, OFF = pk.STEP_SELECT, pk.STEP_EDIT, pk.STEP_OFF
    none, two = pk.Picks(), pk.Picks([3, 5])
    assert pk.step_event(S, two, "enter") == (E, two)          # Enter edits the picks
    assert pk.step_event(S, none, "enter") == (S, none)        # nothing picked: stays in Select
    assert pk.step_event(E, two, "esc") == (S, two)            # Esc: Edit -> Select, picks kept
    assert pk.step_event(S, two, "esc") == (S, none)           # B7': Esc in Select with picks: none picked
    assert pk.step_event(S, none, "esc") == (OFF, none)        # Esc in Select with none: the tool ends
    step, picks = pk.step_event(S, two, "double", hit=8)       # a double-click edits that lock alone
    assert step == E and picks.locks == [8]
    assert pk.step_event(E, two, "double", hit=8) == (E, two)  # Edit never picks another lock
    with pytest.raises(ValueError):
        pk.step_event(S, two, "jump")
    pk.update(pk.ToolRecord(), step=E)
    with pytest.raises(ValueError):
        pk.update(pk.ToolRecord(), step=OFF)                   # off is the tool's end, never a stored step


def test_pick_modifiers_as_houdinis_viewport():
    assert pk.pick_mode() == pk.PICK_REPLACE
    assert pk.pick_mode(shift=True) == pk.PICK_ADD
    assert pk.pick_mode(ctrl=True) == pk.PICK_REMOVE
    assert pk.pick_mode(shift=True, ctrl=True) == pk.PICK_TOGGLE
    cur = [1, 2, 3]
    assert pk.apply_pick(cur, [4, 2], pk.PICK_REPLACE) == [4, 2]
    assert pk.apply_pick(cur, [4, 2], pk.PICK_ADD) == [1, 2, 3, 4]
    assert pk.apply_pick(cur, [4, 2], pk.PICK_REMOVE) == [1, 3]
    assert pk.apply_pick(cur, [4, 2], pk.PICK_TOGGLE) == [1, 3, 4]
    assert pk.apply_pick(cur, [], pk.PICK_ADD) == cur and pk.apply_pick(cur, [], pk.PICK_REPLACE) == []
    with pytest.raises(ValueError):
        pk.apply_pick(cur, [1], "xor")


def test_click_lock_select_step():
    S = pk.STEP_SELECT
    p = pk.Picks([1, 2])
    assert pk.click_lock(S, p, 7)[0].locks == [7]
    assert pk.click_lock(S, p, 7, shift=True)[0].locks == [1, 2, 7]
    assert pk.click_lock(S, p, 2, ctrl=True)[0].locks == [1]
    assert pk.click_lock(S, p, 2, shift=True, ctrl=True)[0].locks == [1]
    assert pk.click_lock(S, p, 7, shift=True, ctrl=True)[0].locks == [1, 2, 7]
    assert pk.click_lock(S, p, None)[0].locks == []                       # Houdini: a plain click on nothing
    assert pk.click_lock(S, p, None, shift=True)[0].locks == [1, 2]       # Shift / Ctrl on nothing: unchanged
    assert pk.click_lock(S, p, None, ctrl=True)[0].locks == [1, 2]


def test_click_in_edit_never_picks_another_lock():
    E = pk.STEP_EDIT
    p = pk.Picks([1, 2], {1: [0, 2]})
    for shift, ctrl in ((False, False), (True, False), (False, True), (True, True)):
        got, msg = pk.click_lock(E, p, 9, shift, ctrl)
        assert got == p and msg == pk.OTHER_LOCK_HINT       # a click never switches: a double-click does
    got, msg = pk.click_lock(E, p, None)                  # empty space: the handles go, the locks stay
    assert got == pk.Picks([1, 2]) and msg == ""
    assert pk.click_lock(E, p, None, shift=True)[0] == p


def test_click_and_box_handles():
    E = pk.STEP_EDIT
    p = pk.Picks([1, 2], {1: [1]})
    assert pk.click_handle(p, 2, 3).handles == {2: [3]}
    assert pk.click_handle(p, 2, 3, shift=True).handles == {1: [1], 2: [3]}
    assert pk.click_handle(p, 1, 1, ctrl=True).handles == {}
    assert pk.click_handle(p, 1, 1, shift=True, ctrl=True).handles == {}
    assert pk.click_handle(p, 9, 0) == p                  # not an edited lock
    got = pk.box_pick(E, p, [(1, 0), (2, 2), (9, 1)], shift=True)
    assert got.handles == {1: [0, 1], 2: [2]} and got.locks == [1, 2]
    assert pk.box_pick(E, p, [(1, 1)], ctrl=True).handles == {}
    assert pk.box_pick(pk.STEP_SELECT, p, [4, 5]).locks == [4, 5]
    assert pk.box_pick(pk.STEP_SELECT, p, [4], shift=True, ctrl=True).locks == [1, 2, 4]


def test_ctrl_a_picks_all_and_the_menus_none():
    """B7' (the user, 2026-12-03): Ctrl + A all; none from the menu's Pick none (Esc and a click on empty space too)."""
    p = pk.Picks([1, 2], {1: [1]})
    assert pk.key_pick(pk.STEP_SELECT, p, "Ctrl+A", shown=[1, 2, 3]).locks == [1, 2, 3]
    assert pk.key_pick(pk.STEP_SELECT, p, "none") == pk.Picks()
    got = pk.key_pick(pk.STEP_EDIT, p, "ctrl+a", counts={1: 4, 2: 5})
    assert got.locks == [1, 2] and got.handles == {1: [0, 1, 2, 3], 2: [0, 1, 2, 3, 4]}
    assert pk.key_pick(pk.STEP_EDIT, p, "none") == pk.Picks([1, 2])
    assert pk.key_pick(pk.STEP_EDIT, p, "n") is None and pk.key_pick(pk.STEP_SELECT, p, "shift+n") is None
    assert pk.key_pick(pk.STEP_EDIT, p, "r") is None
    # a plain click on empty space: Select picks none, Edit drops the picked handles
    assert pk.click_lock(pk.STEP_SELECT, p, None)[0] == pk.Picks()
    assert pk.click_lock(pk.STEP_EDIT, p, None)[0] == pk.Picks([1, 2])


def test_drag_targets():
    counts = {1: 5, 2: 9}
    p = pk.Picks([1, 2], {1: [1, 3], 2: [4]})
    after, moved = pk.drag_targets(p, 1, 3, counts)           # a picked handle: every picked one moves
    assert after == p and moved == {1: [1, 3], 2: [4]}
    after, moved = pk.drag_targets(p, 2, 2, counts)           # an unpicked one: picked alone and moved
    assert after.handles == {2: [2]} and moved == {2: [2]}
    after, moved = pk.drag_targets(pk.Picks([1, 2]), 1, 4, counts)   # nothing picked: the same handle of each
    assert after == pk.Picks([1, 2]) and moved == {1: [4], 2: [8]}


def test_box_holds_a_lock_whose_spine_crosses_it():
    box = (10, 10, 20, 20)
    assert pk.spine_in_box([(0, 0), (15, 15), (30, 30)], box)        # a point inside
    assert pk.spine_in_box([(0, 15), (30, 15)], box)                 # crosses it, no point inside
    assert pk.spine_in_box([(5, 25), (25, 5)], box)                  # diagonal across a corner area
    assert not pk.spine_in_box([(0, 0), (30, 5)], box)               # passes under it
    assert not pk.spine_in_box([(0, 25), (25, 30)], box)
    assert not pk.spine_in_box([(0, 15), None, (30, 15)], box)       # a point behind the camera breaks the line
    assert pk.spine_in_box([(15, 15)], (20, 20, 10, 10))             # a box dragged up and left
    assert pk.spine_in_box([(10, 0), (10, 30)], box)                 # along its edge counts
    assert pk.box_locks({3: [(0, 15), (30, 15)], 1: [(0, 0), (1, 1)], 2: [(12, 12)]}, box) == [2, 3]
    assert pk.box_handles({(1, 0): (12, 12), (1, 1): (40, 40), (2, 0): None, (0, 4): (20, 20)}, box) == [(0, 4), (1, 0)]


def test_pick_record_json():
    p = pk.Picks([5, 2, 5, True, 1.5, "3"], {2: [3, 1, 1, -1], 5: [], 9: [0]})
    assert p.locks == [5, 2, 3] and p.handles == {2: [1, 3]}          # ids once, handles only of picked locks
    text = p.to_json()
    assert pk.Picks.from_json(text) == p
    assert pk.Picks([5, 2, 3], {2: [3, 1]}).to_json() == text           # canonical: same picks, same text
    for bad in ("", None, "not json", "[1, 2]", '{"locks": "x"}', '{"handles": [1]}', "nan"):
        assert pk.Picks.from_json(bad) == pk.Picks()
    assert pk.Picks.from_json('{"locks": [4], "handles": {"4": [0, 2], "x": [1]}}') == pk.Picks([4], {4: [0, 2]})
    assert pk.Picks([1], {1: [0, 7]}).fit({1: 5}) == pk.Picks([1], {1: [0]})
    assert config.PICKS_PARM and set(config.UNDO_PICK) == {"locks", "handles"}
    assert all(v.startswith("MONO Grooming: ") for v in config.UNDO_PICK.values())


def test_handles_are_screen_discs_whose_picture_is_the_hit_area():
    assert config.HANDLE_PX == 24
    assert pk.handle_pick_px(1.0) == 12.0 and pk.handle_pick_px(1.5) == 18.0
    assert pk.handle_pick_px(0) == 12.0 and pk.handle_pick_px(float("nan")) == 12.0
    # Houdini scales a drawable's radius by its UI scale itself: one radius for every scale (t96: 15.5 at UI 1.25
    # drew 24 px in t91 S3, 19.4 drew 30 at 1.25 in t94, 23.25 drew 43 at 1.5, i.e. ~1.24 x radius x scale)
    assert pk.handle_draw_radius() == pytest.approx(19.375)
    assert pk.handle_draw_radius() * 1.2387 * 1.5 == pytest.approx(36.0, abs=0.1)
    with pytest.raises(TypeError):
        pk.handle_draw_radius(1.5)                    # t97 nit 7: no UI scale argument it would ignore
    assert pk.snap_tilt_deg(22.0, ctrl=True) == 15.0 and pk.snap_tilt_deg(23.0, ctrl=True) == 30.0
    assert pk.snap_tilt_deg(22.0) == 22.0


def test_hover_tooltips():
    info = {"id": 4, "name": "hair_base_15", "edited": True, "count": 5, "length_cm": 24.33}
    tip = pk.lock_tooltip(info)
    assert tip.splitlines()[0] == "hair_base_15" and "edited, 5 handles, 24.3 cm" in tip and "double-click" in tip
    assert pk.lock_tooltip(info, pk.STEP_EDIT, editing=[1]) == ("hair_base_15\nDouble-click edits it; Shift + "
                                                             "double-click edits it as well")
    assert "Click" not in pk.lock_tooltip(info, pk.STEP_EDIT, editing=[4])
    assert "not edited" in pk.lock_tooltip({"name": "a", "edited": False})
    assert pk.handle_tooltip("hair_base_15", 2, 5) == "hair_base_15, handle 3 of 5"
    assert pk.handle_tooltip("hair_base_15", 0, 5) == "hair_base_15, root"
    assert pk.handle_tooltip("a", 1, 4, tilt_rad=math.radians(30), moved_cm=1.234) == "a, handle 2 of 4\ntilt 30 deg, moved 1.23 cm"
    for t in (tip, pk.handle_tooltip("a", 1, 4, 0.5, 2.0)):
        assert "·" not in t


def test_hud_rows_per_step():
    sel, edit = pk.hud_template("points", pk.STEP_SELECT), pk.hud_template("points", pk.STEP_EDIT)
    keys = {r.get("id"): r.get("key") for r in sel["rows"]}
    assert keys["enter"] == "enter" and keys["double"] == "double-click" and keys["esc"] == "esc"
    assert keys["all"] == "Ctrl+A" and keys["none"] == "LMB"   # note 15: one action a row
    # t106 nit 4: a key column holds Houdini's key names only (words it does not know were spread over lines);
    # every template of the state, W1's grouped rows included
    known = {"LMB", "LMB drag", "Ctrl+A", "esc", "enter", "double-click", "right-click", "- / +", "mousewheel",
             "Ctrl+Shift+V", "Ctrl+D", "Ctrl+C / Ctrl+V", "Del", "[ / ]", "T / R / E / U",
             "U",  # v0.3: Section mode's key
             "L", "B"}  # P5: Draw lock, Paint
    templates = [sel, edit, pk.hud_template("points", pk.STEP_EDIT, pk.SECTION_MODE), pk.hud_template("draw")]
    for t in templates:
        for r in t["rows"]:
            assert "key" not in r or r["key"] in known, r
    old = pk.HANDLES_IN_PLACE
    try:
        pk.HANDLES_IN_PLACE = True
        for r in pk.hud_template("points", pk.STEP_EDIT)["rows"]:
            assert "key" not in r or r["key"] in known, r
    finally:
        pk.HANDLES_IN_PLACE = old
    assert {r.get("id"): r.get("key") for r in edit["rows"]}["section"] == "U"
    ekeys = {r.get("id"): r.get("key") for r in edit["rows"]}
    assert ekeys["mode"] == "T / R / E / U" and ekeys["handles"] == "- / +" and ekeys["esc"] == "esc"
    assert pk.hud_template("points") == sel
    draw = pk.hud_template("draw")
    labels = [r.get("label") for r in draw["rows"] if "label" in r]
    for want in ("Draw a lock from the skin", "Width", "Depth", "Tip taper", "Done"):
        assert want in labels
    for t in (sel, edit, draw):
        own = [r["id"] for r in t["rows"] if "id" in r]
        assert len(own) == len(set(own))
        assert not any(r.get("key") in ("R, LMB", "E, LMB", "Shift + LMB") for r in t["rows"])


def test_hud_values_per_step(rec):
    locks = {1: {"name": "hair_bang_11", "edited": True, "count": 4, "count_set": None, "tilt": [0, 0.5, 0.5, 0]},
             2: {"name": "hair_bang_12", "edited": False, "count": 6, "count_set": None}}
    pk.update(rec, tool="points", lock_ids=[1, 2])
    assert pk.hud_values(rec, locks) == {"locks": "2, 1 edited", "shown": pk.SHOWN_ALL, "through": "off (front only)"}
    assert pk.hud_values(rec, locks, narrowed=True)["shown"] == pk.SHOWN_NARROWED          # pick 4
    pk.update(rec, step=pk.STEP_EDIT)
    v = pk.hud_values(rec, locks, pk.Picks([1, 2], {1: [1, 2]}))
    assert v["picked"] == "2" and v["tilt"] == "28.6 deg" and v["mode"] == "Move" and v["handles"] == "auto (4 to 6)"
    v = pk.hud_values(rec, locks, pk.Picks([1, 2], {1: [1], 2: [0]}))
    assert v["tilt"] == "mixed"
    pk.update(rec, held="redraw", mode="rotate")
    v = pk.hud_values(rec, locks, pk.Picks([1, 2]))
    assert v["picked"] == "none" and v["tilt"] == "" and v["mode"] == "Redraw (next drag)"
    pk.update(rec, lock_ids=[])
    assert pk.hud_values(rec, locks)["locks"] == "Select a lock"
    pk.update(rec, tool="draw", width_cm=2.5)
    v = pk.hud_values(rec)
    assert v["width"] == "2.5 cm" and v["taper"] == f"{config.DRAWN_TAPER_NEW:g}"


def test_status_text_per_step(rec):
    pk.update(rec, tool="points")
    assert "Pick locks" in pk.status_text(rec, 0)
    assert "Enter" in pk.status_text(rec, 2) and "Esc picks none" in pk.status_text(rec, 2)
    pk.update(rec, step=pk.STEP_EDIT)
    assert "double-click another lock edits it" in pk.status_text(rec, 2) and "T / R / E" in pk.status_text(rec, 2)
    pk.update(rec, tool="draw")
    assert "Draw lock" in pk.status_text(rec, 0)
    pk.update(rec, tool="select")
    assert pk.status_text(rec, 0) == ""


def test_menu_items_and_fields():
    for step in (pk.STEP_SELECT, pk.STEP_EDIT):
        ids = [i for i, _l, _k in pk.menu_items(step)]
        assert len(ids) == len(set(ids))
        for i in ids:
            assert pk.menu_fields(i), i
    for m in ("move", "rotate", "scale"):
        assert pk.menu_fields(f"mode_{m}") == {"mode": m}
    assert pk.menu_fields("redraw_next") == {"held": "redraw"}
    assert pk.menu_fields("pick_all") == {"pick": "all"} and pk.menu_fields("pick_none") == {"pick": "none"}
    assert pk.menu_fields("edit") == {"step": "enter"} and pk.menu_fields("select") == {"step": "esc"}
    assert pk.menu_fields("handles_more") == {"handles": 1} and pk.menu_fields("handles_less") == {"handles": -1}
    for gone in ("hold_rotate", "hold_scale", "mode_redraw", "nope", "mode_twist"):
        assert pk.menu_fields(gone) == {}


def test_reset_goes_back_to_select_step(rec):
    pk.update(rec, tool="points", step=pk.STEP_EDIT, lock_ids=[2])
    pk.reset(rec)
    assert rec.step == pk.STEP_SELECT and rec.tool == "select"




def test_edits_menu_labels_say_handles():
    """t97 nit 1: the template holds pick_all / pick_none once (Select's label); onMenuPreOpen relabels them by step."""
    edit = pk.menu_labels(pk.STEP_EDIT)
    select = pk.menu_labels(pk.STEP_SELECT)
    assert edit["pick_all"] == "Pick all handles" and edit["pick_no_handle"] == "Pick no handle"
    assert select["pick_all"] == "Pick all locks" and select["pick_none"] == "Pick no lock"
    assert "pick_none" not in edit and "pick_no_handle" not in select     # t164: Esc shows on Select's only
    assert all("handle" not in t.lower() or "handle" in i for i, t in select.items() if i.startswith("pick"))


def test_escape_cancels_a_drag_and_nothing_else():
    """t97 should-fix 5 and nit 2: Esc during our drag drops it and the held button does nothing more; during
    Houdini's handle drag it cancels that; only with no drag does it step the tool back."""
    for kind in ("disc", "tilt", "box", "move", "redraw", "space"):
        assert pk.escape_action(kind) == "cancel_gesture"
        assert pk.escape_action(kind, handle_drag=True) == "cancel_gesture"
    assert pk.escape_action(pk.GESTURE_CANCELLED) == "none"
    assert pk.escape_action(None, handle_drag=True) == "cancel_handle"
    assert pk.escape_action(None, handle_drag=True, handle_cancelled=True) == "none"
    assert pk.escape_action(None) == "step"
    assert pk.gesture_over(False) and pk.gesture_over(True, picked=True) and pk.gesture_over(True, changed=True)
    assert not pk.gesture_over(True)


def test_mode_keys_are_houdinis_t_r_e():
    assert pk.mode_key("t") == "move" and pk.mode_key("R") == "rotate" and pk.mode_key("e") == "scale"
    for other in ("y", "m", "n", "shift+t", "", None):
        assert pk.mode_key(other) is None


# ---- W1 (note 15, P4): the grouped HUD ----

def _groups(rows):
    out, cur = [], []
    for r in rows:
        if r.get("type") == "divider":
            out.append(cur)
            cur = []
        else:
            cur.append(r)
    return out + [cur]


def test_hud_is_grouped_state_gestures_picking_esc():
    for args in (("points", pk.STEP_SELECT), ("points", pk.STEP_EDIT, "move"), ("points", pk.STEP_EDIT, "section"),
                 ("draw",)):
        t = pk.hud_template(*args)
        groups = _groups(t["rows"])
        assert all(groups), f"no empty group, no two dividers in a row: {args}"
        assert groups[-1][-1]["id"] == "esc", "Esc is the last row"
        for r in t["rows"]:
            # one action a row: no "a / b" of two actions in one label, no panel-only row
            assert "panel" not in r.get("key", ""), r
            assert ", Esc" not in r.get("key", ""), r
        ids = [r["id"] for r in t["rows"] if "id" in r]
        assert len(ids) == len(set(ids))
    edit = pk.hud_template("points", pk.STEP_EDIT, "section")
    first = _groups(edit["rows"])[0]
    assert [r["id"] for r in first][:2] == ["locks", "picked"], "what you edit comes first"
    assert any(r.get("type") == "choicegraph" and r["id"] == "mode_g" for r in first)
    sel = pk.hud_template("points", pk.STEP_SELECT)
    keys = {r.get("id"): r.get("key") for r in sel["rows"]}
    assert keys["to_draw"] == "L" and keys["to_paint"] == "B"      # P5


def test_hud_rows_of_note_28_only_once_the_state_does_them(monkeypatch):
    ids = lambda: {r.get("id") for r in pk.hud_template("points", pk.STEP_EDIT, "section")["rows"]}   # noqa: E731
    monkeypatch.setattr(pk, "HANDLES_IN_PLACE", False)
    assert not {"insert", "delete"} & ids()
    monkeypatch.setattr(pk, "HANDLES_IN_PLACE", True)
    assert {"insert", "delete"} <= ids()
    move = {r.get("id"): r.get("key") for r in pk.hud_template("points", pk.STEP_EDIT, "move")["rows"]}
    assert move["insert"] == "LMB" and move["delete"] == "Del"   # B8': Houdini key names only


def test_hud_says_rest_while_a_tool_put_the_node_in_rest(rec):
    pk.update(rec, tool="points", step=pk.STEP_EDIT, lock_ids=[1])
    assert "rest" not in pk.hud_ids(pk.hud_template(rec.tool, rec.step, rec.mode, rec.rest_note))
    pk.update(rec, rest_note="switched from Anim")
    t = pk.hud_template(rec.tool, rec.step, rec.mode, rec.rest_note)
    assert t["rows"][0]["id"] == "rest"
    send, kept = pk.hud_send(None, rec, pk.hud_values(rec, {1: {"name": "a", "count": 4, "count_set": None}}))
    assert send == t and kept["rest"] == "switched from Anim" and kept["mode_g"] == 0
    pk.reset(rec)
    assert rec.rest_note == ""


def test_narrowed_text_says_what_is_drawn_and_how_to_see_all():
    """Pick 4 (the user, 2026-12-06): the prompt line while the strands are narrowed to the picked locks."""
    assert pk.narrowed_text([], 61) == "" and pk.narrowed_text(["a", "b"], 2) == ""      # every lock drawn
    one = pk.narrowed_text(["hair_bang_03"], 61)
    assert one == ("Strands of hair_bang_03 only, the other 60 locks as outlines. Show all: Esc or X in the panel")
    assert pk.narrowed_text(["a", "b"], 3).startswith("Strands of a and b only, the other 1 lock as")
    assert pk.narrowed_text(["a", "b", "c"], 9).startswith("Strands of 3 picked locks only, the other 6 locks")
    rows = {r.get("id"): r for r in pk.hud_template(pk.TOOL_POINTS)["rows"]}
    assert rows["shown"]["label"] == pk.SHOWN_ROW


def test_double_click_in_edit_switches_to_another_lock_the_user_2026_12_09():
    """"While editing one lock, double-clicking another lock should edit that lock straight away": no Esc, no handle
    picked; Shift adds it to the edited locks with their picked handles kept; on one of several edited locks it edits
    that one alone (B7' item 12); nothing under the mouse, or Shift on an edited lock, changes nothing."""
    p = pk.Picks([1, 2], {1: [0, 2]})
    assert pk.edit_switch(p, 9) == pk.Picks([9], {})
    assert pk.edit_switch(p, 9, add=True) == pk.Picks([1, 2, 9], {1: [0, 2]})
    assert pk.edit_switch(p, 1) == pk.Picks([1], {1: [0, 2]})          # solo, as before
    assert pk.edit_switch(p, 1, add=True) is None
    assert pk.edit_switch(p, None) is None and pk.edit_switch(pk.Picks([1]), 1) is None
    one = pk.Picks([4], {4: [3]})
    assert pk.edit_switch(one, 7) == pk.Picks([7], {})                 # the one edited lock gives way
    assert p == pk.Picks([1, 2], {1: [0, 2]})                          # never changed in place


def test_the_hud_names_the_double_click_switch():
    rows = {r.get("id"): r for r in pk.hud_template("points", pk.STEP_EDIT)["rows"]}
    assert rows["solo"]["label"] == "Edit another lock" and rows["solo"]["key"] == "double-click"


# t173 f1: Pick through walks only on a click again with nothing changed since, so one gesture writes focus once.
def _clicked(lock, step=pk.STEP_SELECT, at=(100.0, 50.0)):
    rec = pk.click_record(at, lock, step)
    rec["picks"], rec["step"] = pk.Picks([lock] if lock is not None else []), step
    return rec


def test_click_walk_again_at_the_spot_walks_behind():
    rec = _clicked(32)
    assert pk.click_walk(rec, (101.0, 52.0), pk.STEP_SELECT, pk.Picks([32])) == 32


def test_click_walk_needs_the_spot():
    rec = _clicked(32)
    assert pk.click_walk(rec, (104.0, 50.0), pk.STEP_SELECT, pk.Picks([32])) is None


def test_click_walk_not_after_the_picks_changed():
    # b7h: a double-click on B minutes after a click at the same spot; Edit, Esc, undo in between
    rec = _clicked(32)
    assert pk.click_walk(rec, (100.0, 50.0), pk.STEP_SELECT, pk.Picks([31])) is None
    assert pk.click_walk(rec, (100.0, 50.0), pk.STEP_SELECT, pk.Picks([])) is None


def test_click_walk_not_in_another_step():
    rec = _clicked(32)
    assert pk.click_walk(rec, (100.0, 50.0), pk.STEP_EDIT, pk.Picks([32])) is None


def test_click_walk_not_before_the_click_was_written():
    rec = pk.click_record((100.0, 50.0), 32, pk.STEP_SELECT)      # no picks yet: the click never finished
    assert pk.click_walk(rec, (100.0, 50.0), pk.STEP_SELECT, pk.Picks([32])) is None
    assert pk.click_walk(None, (100.0, 50.0), pk.STEP_SELECT, pk.Picks([32])) is None


def test_click_record_keeps_its_own_picks():
    picks = pk.Picks([32])
    rec = pk.click_record((1, 2), 32, pk.STEP_SELECT, picks)
    picks.locks.append(5)
    assert rec["picks"] == pk.Picks([32]) and rec["at"] == (1.0, 2.0)


def test_double_click_forgets_the_last_click():
    """The state drops `last_click` on a double-click (its two clicks are one gesture)."""
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1] / "apps" / "houdini" / "grooming_points_state.py"
    text = src.read_text(encoding="utf-8")
    body = text[text.index("def onMouseDoubleClickEvent"):text.index("def _ray")]
    assert 'LIVE.pop("last_click", None)' in body
    assert "pk.click_walk(" in text and 'last["picks"], last["step"] = self.picks.copy()' in text



def test_a_press_refreshes_without_writing_the_view():
    """t173 f1: after an undo the deferred refresh may not have run by the next press; that press refreshed and wrote
    focus to the undone picks, and its click wrote focus again 6 ms later. The press now refreshes without the view
    (`view_due`); the click's pick or the end of the gesture writes it once."""
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1] / "apps" / "houdini" / "grooming_points_state.py"
    text = src.read_text(encoding="utf-8")
    assert text.count("self.refresh(view=False)") == 2      # the press, and a step event (b7h, below)
    refresh = text[text.index("    def refresh(self, view"):text.index("    def pickable")]
    assert "if view:" in refresh and "self.view_due = True" in refresh
    write = text[text.index("    def _write_picks"):text.index("    def _write_picks") + 1600]
    assert write.index("self.view_due = False") < write.index("self._apply_view()")
    release = text[text.index("    def _release"):text.index("    def _view_if_due")]
    assert "self._view_if_due()" in release.split("finally:")[-1]


def test_a_step_event_reads_a_pending_undo_before_it_writes_the_view():
    """t173 f1 (b7h, main after #95): an undo's refresh waits for the next input (hdefereval). An Esc acting before it
    stepped on the old picks, the refresh wrote focus again and the double-click after it a third time (focus 31 then
    32 0.14 s apart). A step event reads what is pending without the view, and writes the view once."""
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1] / "apps" / "houdini" / "grooming_points_state.py"
    text = src.read_text(encoding="utf-8")
    body = text[text.index("    def _step_event(self"):text.index("    def _step_event_now(self")]
    assert body.index("self.refresh(view=False)") < body.index("self._step_event_now(")
    assert "self._view_if_due()" in body.split("finally:")[-1]
    view = text[text.index("    def _apply_view(self"):text.index("    def _key_pick(self")]
    assert view.index("self.view_due = False") < view.index("pv.view_rule(")
