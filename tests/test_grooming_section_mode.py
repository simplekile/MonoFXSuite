"""MONO Grooming v0.3 B3: Edit points' fourth handle mode, Section (U), the user's pick A of t110 (2026-12-04): a drag
anywhere turns the picked handles, Shift width, Ctrl + Shift thickness, [ / ] falloff. The pure rules, the viewer state's
source (no Houdini here) and the panel's Section cell."""

from __future__ import annotations

import ast
import math
from pathlib import Path

import pytest

from tools.fx.grooming import config
from tools.fx.grooming import points_keys as pk
from tools.fx.grooming import spine as S

SRC = (Path(__file__).resolve().parents[1] / "apps" / "houdini" / "grooming_points_state.py").read_text(encoding="utf-8")


def _method(cls: str, name: str) -> str:
    tree = ast.parse(SRC)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for f in node.body:
                if isinstance(f, ast.FunctionDef) and f.name == name:
                    return ast.get_source_segment(SRC, f)
    raise KeyError(name)


@pytest.fixture(autouse=True)
def _record():
    saved = pk.STATE.as_dict()
    yield
    for k, v in saved.items():
        setattr(pk.STATE, k, v)


# ---- the drag ----
def test_a_sideways_drag_is_degrees_two_px_each_and_ctrl_snaps() -> None:
    assert pk.section_drag(70.0) == ("tilt", 35.0)
    assert pk.section_drag(-20.0) == ("tilt", -10.0)
    assert pk.section_drag(70.0, ctrl=True) == ("tilt", 30.0)                 # 15 deg steps
    assert pk.section_drag(105.0, ui_scale=1.5) == ("tilt", 35.0)              # px follow the UI scale


def test_shift_is_width_ctrl_shift_thickness_doubling_every_200_px_within_the_range() -> None:
    which, f = pk.section_drag(200.0, shift=True)
    assert which == "width" and abs(f - 2.0) < 1e-9
    which, f = pk.section_drag(-200.0, shift=True, ctrl=True)
    assert which == "thick" and abs(f - 0.5) < 1e-9
    lo, hi = config.SECTION_RANGE
    assert pk.section_drag(1e6, shift=True)[1] == hi and pk.section_drag(-1e6, shift=True)[1] == lo
    assert pk.section_drag(float("nan"))[1] == 0.0


def test_falloff_reaches_neighbours_on_the_same_lock_with_falling_weights() -> None:
    w = pk.falloff_weights([(7, 2)], {7: 5}, 0)
    assert w == {(7, 2): 1.0}
    w = pk.falloff_weights([(7, 2)], {7: 5}, 2)
    assert w[(7, 2)] == 1.0 and math.isclose(w[(7, 1)], 2 / 3) and math.isclose(w[(7, 0)], 1 / 3)
    assert math.isclose(w[(7, 4)], 1 / 3) and (7, 5) not in w
    both = pk.falloff_weights([(7, 0), (7, 4)], {7: 5}, 2)             # the larger weight where two picks reach
    assert math.isclose(both[(7, 2)], 1 / 3) and both[(7, 0)] == 1.0
    assert pk.falloff_weights([(7, 1)], {7: 3}, 99) == pk.falloff_weights([(7, 1)], {7: 3}, pk.FALLOFF_MAX)


def test_the_value_at_the_cursor() -> None:
    assert pk.section_tag("tilt", 35.0) == "Tilt +35 deg"
    assert pk.section_tag("tilt", -12.5, 3, 2) == "Tilt -12.5 deg  (3 handles, falloff 2)"
    assert pk.section_tag("width", 1.3) == "Width x1.30"
    assert pk.section_tag("thick", 0.5) == "Depth x0.50"


# ---- the record, the HUD, the menu ----
def test_section_is_a_mode_of_the_record_with_its_falloff() -> None:
    assert "section" in pk.MODES and pk.MODE_LABELS["section"] == "Section"
    pk.update(mode="section", falloff=9)
    assert pk.STATE.mode == "section" and pk.STATE.falloff == pk.FALLOFF_MAX
    pk.update(falloff=-3)
    assert pk.STATE.falloff == 0
    assert pk.drag_mode("section") == "section"


def test_the_hud_names_the_mode_and_has_section_rows() -> None:
    edit = pk.hud_template(pk.TOOL_POINTS, pk.STEP_EDIT, "move")
    sec = pk.hud_template(pk.TOOL_POINTS, pk.STEP_EDIT, "section")
    ids = [r.get("id") for r in sec["rows"]]
    assert sec["desc"] == "Edit points: Section"
    assert {"mode", "mode_g", "tilt", "tilt_snap", "width", "thick", "falloff"} <= set(ids)
    assert "typed" not in ids      # note 15: the panel's Tilt field is not a viewport key (it is in the toolbar now)
    mode = next(r for r in edit["rows"] if r.get("id") == "mode")
    assert mode["label"] == pk.MODE_ROW and mode["key"] == "T / R / E / U"
    # the T / R / E rows no longer list ring and grip drags (hidden there): one row says U
    assert not any("ring" in r.get("key", "") for r in edit["rows"])
    rec = pk.ToolRecord()
    rec.tool, rec.step, rec.mode, rec.falloff = pk.TOOL_POINTS, pk.STEP_EDIT, "section", 2
    assert pk.hud_values(rec)["mode"] == "Section" and pk.hud_values(rec)["falloff"] == "2 handles each side"
    assert "Section" in pk.status_text(rec, 1) and "Drag anywhere" in pk.status_text(rec, 1)


def test_menu_has_section_and_falloff_items() -> None:
    items = {i: t for i, t, _k in pk.menu_items(pk.STEP_EDIT)}
    assert items["mode_section"] == "Section (width, depth, tilt)"      # t164 (menu A): U in the hotkey column
    assert pk.menu_fields("mode_section") == {"mode": "section"}
    assert pk.menu_fields("falloff_less") == {"falloff": -1} and pk.menu_fields("falloff_more") == {"falloff": 1}


# ---- the viewer state (source checks: no Houdini here) ----
def test_the_state_hides_houdinis_handle_in_section_and_the_rings_elsewhere() -> None:
    place = _method("PointsTool", "_place_handle")
    # shown but disabled in Section: hidden, Houdini's T / R / E started its transform tool (t110 GUI s14)
    assert "self._park_handle(" in place                   # Section: shown, disabled, behind the camera (t110 GUI)
    park = _method("PointsTool", "_park_handle")
    assert "self.handle.show(True)" in park and "self.handle.disable()" in park and "self.pivot_world = None" in park
    # Edit with no pick (or during our drag) parks it too: T with nothing picked ended Edit points (t110 GUI)
    assert "editing and (self._section_mode() or not show or on_ring)" in place
    en = _method("PointsTool", "_handle_enabled")
    assert "self.handle.disable()" in en and "self.handle.enable()" in en
    assert place.index("self.handle.show(True)") < place.index("self._handle_enabled()")   # after show (t110 GUI)
    assert "self._section_mode()" in _method("PointsTool", "_gizmo_centre")
    draw = _method("PointsTool", "onDraw")
    assert "self._section_mode()" in draw                       # rings and grips drawn only in Section
    hit = _method("PointsTool", "_edit_hit")
    assert hit.index("if not self._section_mode():") < hit.index("_grip_hit")   # T / R / E: no ring or grip hit


def test_section_drag_is_one_undo_step_with_the_falloff_and_the_pick() -> None:
    rel = _method("PointsTool", "_section_release")
    by = _method("PointsTool", "_section_by")
    assert "hou.undos.group(" in rel and "falloff_weights" in by and "self._section_by(c, value)" in rel
    assert "_write_picks" in rel
    # v0.3 note 7: the drag is live (made mesh in a mesh view, hair with Live hair); the release first puts the data
    # from before the drag back, so its write is the one undo step and the live ticks leave nothing behind
    assert rel.index("self._live_back(c)") < rel.index("hou.undos.group(")
    assert "set_tilt(self.node, by, add=True)" in rel and "set_section(self.node, by, which, mul=True)" in rel
    press = _method("PointsTool", "_press")
    assert "return self._section_mode()" in press              # Section: empty space is ours (no handle there)
    sync = _method("PointsTool", "_sync_handle_mode")
    assert "pk.mode_key(key)" in sync and sync.index("_section_mode()") < sync.index("settingValue")


# ---- the panel ----
def test_toggle_section_asks_the_state(app, prefs) -> None:   # noqa: F811
    """W1: Section is the operation toolbar's toggle now (points_keys.TOOLBAR); the panel's event still asks the state."""
    from test_grooming_effects_panel import _panel
    from tools.fx.grooming import points_keys as pk
    assert "section" in pk.TOOLBAR_PARMS
    adapter, ui, c = _panel(app, width=1100)
    try:
        c.select_locks([1])
        ui.set_selection(c.selection)
        c.set_tool(S.TOOL_POINTS)
        for _ in range(3):
            app.processEvents()
        calls = adapter.points_state.calls
        n = len(calls)
        ui._fire("toggle_section")
        assert ("set_mode", ("section",)) in calls[n:]
    finally:
        ui.close()



def test_a_section_drag_is_live_like_the_handle_note_7() -> None:
    """v0.3 note 7: a Section drag (tilt, width, thickness) writes each tick with undo off and cooks, as T / R / E do,
    in a view of meshes only or anywhere with Live hair on; each tick starts from the data before the drag (the tilt
    is added, the width multiplied: ticks must not pile up)."""
    drag = _method("PointsTool", "_drag")
    assert "self._live_section(c)" in drag[drag.index('kind == "sdrag"'):drag.index('kind == "section"')]
    live = _method("PointsTool", "_live_section")
    assert "set_tilt(self.node, by, add=True), relative=True" in live
    assert "set_section(self.node, by, which, mul=True), relative=True" in live
    w = _method("PointsTool", "_live_write")
    assert "hou.undos.disabler()" in w and w.index('parm.set(rec["data0"])') < w.index("                write()")
    assert "pk.STATE.live_hair or" in w and "LIVE_MESH_S" in w
    assert "self._live_write(" in _method("PointsTool", "_live_mesh")


def test_live_hair_is_a_menu_toggle_of_the_tool_record() -> None:
    rec = pk.ToolRecord()
    assert rec.live_hair is False and "live_hair" in rec.as_dict()
    pk.update(rec, live_hair=1)
    assert rec.live_hair is True
    assert "live_hair" in {i for i, _t, _k in pk.menu_items(pk.STEP_EDIT)}
    assert pk.menu_fields("live_hair") == {"live_hair": "toggle"}
    act = _method("PointsTool", "onMenuAction")
    assert "else not pk.STATE.live_hair)" in act and 'states[item]["value"] = bool(pk.STATE.live_hair)' in         _method("PointsTool", "onMenuPreOpen")


from test_grooming_controller import app, prefs  # noqa: E402,F401  (pytest fixtures)


def test_a_tilt_drag_turns_every_handle_of_a_lock_one_way() -> None:
    """083's rerun s17: the falloff's neighbours took their own view sign, so handle 0 turned +10 deg while handles 1-3
    went -20 / -30 / -20. One sign a lock: the handle dragged from, else the lock's first picked handle."""
    signs = {(32, 2): -1.0, (32, 0): 1.0, (7, 1): 1.0, (7, 3): -1.0}
    assert pk.lock_tilt_signs([(32, 2), (7, 1), (7, 3)], signs) == {32: -1.0, 7: 1.0}
    assert pk.lock_tilt_signs([(32, 2), (7, 1), (7, 3)], signs, lead=(7, 3)) == {32: -1.0, 7: -1.0}
    assert pk.lock_tilt_signs([], {}) == {}
    weights = pk.falloff_weights([(32, 2)], {32: 5}, 2)
    one = pk.lock_tilt_signs([(32, 2)], signs, lead=(32, 2))
    assert {k: one[i] * w for (i, k), w in weights.items()} == {k: -w for (_i, k), w in weights.items()}
