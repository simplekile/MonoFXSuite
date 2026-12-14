"""B7' of MONO Grooming v0.2b (the user's second look, t99, 2026-12-03): pure parts.

- picking where a lock is drawn, front only or through (`points_view.ScreenMesh`), the ribbon of a drawn lock, the
  triangulation of the carried mesh;
- the handle orientations (`points_view.orient_axes`);
- width and thickness per handle (`logic.section_*`, the model's `widths` / `thicks`, `edit_section_values`);
- the minimum thickness rule (`logic.thick_floor`) and its setting.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from tools.fx.grooming import config, logic, model
from tools.fx.grooming import points_view as pv


# ---------------------------------------------------------------------------
# picking where drawn
# ---------------------------------------------------------------------------

def _quad(x0, y0, x1, y1, z):
    """Two triangles of a screen-aligned square at depth z (the identity matrix maps x, y to px, z to depth)."""
    P = np.array([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]], dtype=float)
    return P, np.array([[0, 1, 2], [0, 2, 3]])


def _mesh(*quads):
    pts, tris, locks = [], [], []
    base = 0
    for lock, (x0, y0, x1, y1, z) in quads:
        P, T = _quad(x0, y0, x1, y1, z)
        pts.append(P)
        tris.append(T + base)
        locks += [lock, lock]
        base += 4
    return pv.ScreenMesh(np.concatenate(pts), np.concatenate(tris), locks)


M = np.eye(4)


def _build_src() -> str:
    """build_hda.py's text (importing it needs hou)."""
    import os
    return open(os.path.join(os.path.dirname(config.__file__), "build_hda.py"), encoding="utf-8").read()


def test_a_lock_is_hit_where_it_is_drawn_not_by_its_guide():
    m = _mesh((7, (100, 100, 200, 140, 0.5)))
    assert m.pick(M, (150, 120)) == 7               # on the shape
    assert m.pick(M, (202, 120), tol=4) == 7        # just past its edge (strands stand past the mesh)
    assert m.pick(M, (150, 160), tol=4) is None     # 20 px off: not hit, however near its guide would be


def test_front_only_takes_the_lock_in_front_and_through_the_nearest_on_screen():
    # lock 1 in front (depth 0.2) covers lock 2 (depth 0.8) where they overlap
    m = _mesh((1, (100, 100, 200, 200, 0.2)), (2, (150, 150, 300, 300, 0.8)))
    assert m.pick(M, (170, 170)) == 1               # both drawn there: the front one
    assert m.pick(M, (250, 250)) == 2               # only lock 2 there
    # through: the one whose shape is nearest the mouse, whatever is in front; both contain it -> the nearer to the eye
    assert m.pick(M, (170, 170), through=True) == 1
    # a lock hidden behind but nearer on screen than the edge of the front one: through takes it
    m2 = _mesh((1, (100, 100, 200, 200, 0.2)), (2, (195, 150, 196, 151, 0.9)))
    assert m2.pick(M, (195.5, 150.5), through=True) in (1, 2)


def test_box_front_only_leaves_hidden_locks_and_through_takes_them():
    # lock 2 lies wholly behind lock 1 inside the box
    m = _mesh((1, (100, 100, 300, 300, 0.2)), (2, (150, 150, 200, 200, 0.7)), (3, (400, 400, 450, 450, 0.5)))
    assert m.box(M, (90, 90, 310, 310)) == [1]
    assert m.box(M, (90, 90, 310, 310), through=True) == [1, 2]
    assert m.box(M, (390, 390, 460, 460)) == [3]
    assert m.box(M, (500, 500, 600, 600)) == []


def test_points_behind_the_eye_are_never_hit():
    m = _mesh((4, (100, 100, 200, 200, 0.5)))
    flip = np.diag([1.0, 1.0, 1.0, -1.0])           # w < 0: behind the camera
    assert m.pick(flip, (-150, -150)) is None and m.pick(flip, (150, 150)) is None


def test_the_projection_is_kept_until_the_view_changes():
    m = _mesh((1, (0, 0, 10, 10, 0.5)))
    m.pick(M, (5, 5))
    key = m._key
    m.pick(M, (6, 6))
    assert m._key is key
    m.pick(M * 2.0, (6, 6))
    assert m._key is not key


def test_lock_triangles_reindex_one_lock():
    m = _mesh((1, (0, 0, 10, 10, 0.5)), (2, (20, 0, 30, 10, 0.5)))
    P, T = m.lock_triangles(2)
    assert len(P) == 4 and T.max() == 3 and P[:, 0].min() == 20
    P, T = m.lock_triangles(9)
    assert len(P) == 0 and len(T) == 0


def test_ribbon_has_the_width_and_a_thickness_sheet():
    P = np.array([[0, 0, 0], [0, 1, 0], [0, 2, 0]], dtype=float)
    A = np.array([[1, 0, 0]] * 3, dtype=float)
    pts, tris = pv.ribbon(P, A, [2.0, 2.0, 1.0], [0.5, 0.5, 0.5])
    assert len(tris) == 2 * 2 * 2                    # two sheets of 2 quads
    xs = pts[: 6, 0]
    assert sorted(np.round(np.abs(xs), 6)) == [0.5, 0.5, 1.0, 1.0, 1.0, 1.0]
    assert np.allclose(np.abs(pts[6:, 2]), 0.25)     # the thickness sheet, along t x a


def test_triangulate_fans_polygons():
    T, poly = pv.triangulate([4, 3], [0, 1, 2, 3, 4, 5, 6])
    assert T.tolist() == [[0, 1, 2], [0, 2, 3], [4, 5, 6]] and poly.tolist() == [0, 0, 1]


def test_picking_400k_triangles_stays_under_2_ms_a_mouse_move():
    import time
    nx, ny = 500, 400
    X, Y = np.meshgrid(np.linspace(0, 1000, nx), np.linspace(0, 800, ny))
    P = np.stack([X.ravel(), Y.ravel(), np.zeros(nx * ny)], 1)
    I, J = np.meshgrid(np.arange(nx - 1), np.arange(ny - 1))
    a = (J * nx + I).ravel()
    T = np.concatenate([np.stack([a, a + 1, a + nx], 1), np.stack([a + 1, a + nx + 1, a + nx], 1)])
    m = pv.ScreenMesh(P, T, (P[T[:, 0], 0] // 17).astype(int))
    m.pick(M, (1, 1))
    t = time.perf_counter()
    for k in range(40):
        m.pick(M, (50 + k, 50))
    assert (time.perf_counter() - t) / 40 < 0.002


# ---------------------------------------------------------------------------
# handle orientations
# ---------------------------------------------------------------------------

def _orthonormal(R):
    return np.allclose(R @ R.T, np.eye(3), atol=1e-9) and np.isclose(np.linalg.det(R), 1.0)


def test_world_is_the_identity():
    assert np.allclose(pv.orient_axes("world"), np.eye(3))


def test_local_is_along_across_and_through_the_lock_turned_by_its_tilt():
    R = pv.orient_axes("local", tangent=[0, 1, 0], axis=[1, 0, 0])
    assert _orthonormal(R) and np.allclose(R[0], [0, 1, 0]) and np.allclose(R[1], [1, 0, 0])
    R = pv.orient_axes("local", tangent=[0, 1, 0], axis=[1, 0, 0], tilt=math.radians(90))
    assert _orthonormal(R) and np.allclose(R[1], np.cross([0, 1, 0], [1, 0, 0]))


def test_scalp_normal_is_y_with_z_towards_the_tip():
    R = pv.orient_axes("normal", skin_normal=[0, 0, 2], to_tip=[1, 0, 1])
    assert _orthonormal(R) and np.allclose(R[1], [0, 0, 1]) and np.allclose(R[2], [1, 0, 0])
    R = pv.orient_axes("normal", skin_normal=[0, 1, 0], to_tip=[0, 5, 0])    # tip along the normal: any z
    assert _orthonormal(R) and np.allclose(R[1], [0, 1, 0])


def test_view_faces_the_camera_and_bad_input_falls_back_to_world():
    R = pv.orient_axes("view", view_right=[0, 0, -1], view_up=[0, 1, 0])
    assert _orthonormal(R) and np.allclose(R[0], [0, 0, -1])
    assert np.allclose(pv.orient_axes("local"), np.eye(3))
    assert np.allclose(pv.orient_axes("view", view_right=[1, 0, 0], view_up=[1, 0, 0]), np.eye(3))
    assert set(pv.ORIENTS) == {"world", "local", "normal", "view"}


# ---------------------------------------------------------------------------
# width / thickness per handle
# ---------------------------------------------------------------------------

def test_no_section_is_one_everywhere_and_stored_as_none():
    assert logic.flat_sections([1.0, 1.0, 1.00001]) == []
    assert np.allclose(logic.section_at([], [0, 0.5, 1]), 1.0)
    assert logic.clean_sections([1, 1]) == []


def test_sections_are_monotone_between_handles_like_the_tilt():
    v = [1.0, 2.0, 1.0, 1.0]
    u = np.linspace(0, 1, 301)
    got = logic.section_at(v, u)
    assert got.max() <= 2.0 + 1e-12 and got.min() >= 1.0 - 1e-12        # no overshoot, no dip under 1
    assert np.isclose(logic.section_at(v, 1 / 3), 2.0)
    assert np.allclose(got, logic.tilt_at(v, u))                          # the VEX's rule (tilt_at on the values)


def test_set_sections_sets_multiplies_and_refuses():
    assert logic.set_sections([], 4, {1: 1.5}) == [1.0, 1.5, 1.0, 1.0]
    assert logic.set_sections([1.0, 1.5, 1.0, 1.0], 4, {1: 2.0}, mul=True) == [1.0, 3.0, 1.0, 1.0]
    assert logic.set_sections([1.0, 1.5, 1.0, 1.0], 4, {1: 1.0}) == []
    lo, hi = config.SECTION_RANGE
    assert logic.set_sections([], 4, {0: 100.0}, mul=True)[0] == hi            # a drag stops at the range
    for bad in ({7: 1.2}, {1: 0.0}, {1: float("nan")}, {1: hi * 2}, {True: 1.2}):
        with pytest.raises(ValueError):
            logic.set_sections([], 4, bad)
    with pytest.raises(ValueError):
        logic.set_sections([], 4, {1: -2.0}, mul=True)


def test_sections_resample_by_share_on_another_count():
    v = [1.0, 2.0, 1.0]
    got = logic.resample_sections(v, 5)
    assert len(got) == 5 and np.isclose(got[2], 2.0) and np.isclose(got[0], 1.0)
    assert logic.resample_sections([], 5) == [] and logic.resample_sections(v, 3) == v
    assert np.allclose(logic.lock_sections([], 3), 1.0)


def test_the_model_keeps_widths_and_thicks_and_they_count_as_an_edit():
    lk = model.Lock(id=1, name="a", group="g")
    assert not lk.edited and not lk.sectioned
    lk.widths = [1.0, 1.4, 1.0]
    assert lk.edited and lk.sectioned
    data = model.GroomData(locks=[lk])
    back = model.GroomData.from_json(data.to_json())
    assert back.lock(1).widths == [1.0, 1.4, 1.0] and back.lock(1).depths == []
    assert back.lock(1).reset_spine() and back.lock(1).widths == [] and not back.lock(1).edited
    raw = json.loads(data.to_json())
    raw["locks"][0]["widths"] = [1.0, "x"]                    # garbage drops the list
    raw["locks"][0]["depths"] = [1.0, 99.0]                   # outside the range drops it too
    got = model.GroomData.from_json(json.dumps(raw)).lock(1)
    assert got.widths == [] and got.depths == []
    raw["locks"][0].pop("widths")
    raw["locks"][0].pop("depths")                             # data saved before B7': none
    assert model.GroomData.from_json(json.dumps(raw)).lock(1).widths == []


def test_an_orphan_carries_widths_and_hands_them_on():
    lk = model.Lock(id=1, name="a", group="g", depths=[1.0, 2.0])
    o = model.Orphan.from_lock(lk)
    assert o.depths == [1.0, 2.0] and o.sectioned
    other = model.Lock(id=2, name="b", group="g")
    data = model.GroomData(locks=[other], orphans=[o])
    data.reassign_orphan(1, 2)
    assert data.lock(2).depths == [1.0, 2.0]


def test_edit_section_values_are_empty_without_one():
    from apps.houdini import grooming_adapter as ga
    data = model.GroomData(locks=[model.Lock(id=1, name="a", group="g"),
                                 model.Lock(id=2, name="b", group="g", widths=[1.0, 1.5], depths=[0.8, 1.0])])
    w, t = ga.edit_section_values(data, [1, 2, -1])
    assert w == [[], [1.0, 1.5], []] and t == [[], [0.8, 1.0], []]


# ---------------------------------------------------------------------------
# the minimum thickness (B7', the user: a share of the lock's width, after Lock thickness x)
# ---------------------------------------------------------------------------

def test_thick_floor_is_an_oval_across_and_never_thinner():
    w = 2.0
    assert np.isclose(logic.thick_floor(w, 0.1, 0.3, 0.0), 0.6)            # middle: 0.3 x the width
    assert np.isclose(logic.thick_floor(w, 0.1, 0.3, 1.0), 0.1)            # edge: what it has
    assert np.isclose(logic.thick_floor(w, 0.9, 0.3, 0.0), 0.9)            # already thicker: kept
    assert np.isclose(logic.thick_floor(w, 0.1, 0.0, 0.0), 0.1)            # 0: off
    s = np.linspace(-1, 1, 41)
    got = logic.thick_floor(w, 0.0, 0.4, s)
    assert np.allclose(got, 0.8 * np.sqrt(1 - s * s))


def test_the_minimum_thickness_is_a_setting_0_3_by_default():
    assert model.BUILTIN_DEFAULTS["depth_min"] == 0.3 and "depth_min" in model.SETTING_KEYS   # the user's pick
    data = model.GroomData(locks=[model.Lock(id=1, name="a", group="g", overrides={"depth_min": 0.3})])
    assert data.resolve(1)["depth_min"] == 0.3


# ---------------------------------------------------------------------------
# the panel's controller side (the strip's fields; the widgets follow the user's mockup pick)
# ---------------------------------------------------------------------------

def test_the_strip_reads_and_writes_multipliers():
    from tools.fx.grooming import spine
    assert spine.x_text(1.3) == "×1.3" and spine.x_text(1) == "×1"
    assert spine.parse_x("1.3") == 1.3 and spine.parse_x("x1.5") == 1.5 and spine.parse_x("×2") == 2.0
    assert spine.parse_x("abc") is None and spine.parse_x("x1,5") is None and spine.parse_x(0) is None and spine.parse_x(True) is None
    assert spine.parse_x(config.SECTION_RANGE[1] + 1) is None


def test_picked_section_says_mixed_or_the_value():
    from tools.fx.grooming import spine
    data = model.GroomData(locks=[model.Lock(id=1, name="a", group="g", widths=[1.0, 1.5, 1.0]),
                                 model.Lock(id=2, name="b", group="g")])
    got = spine.picked_section(data, [(1, 1)], {1: 3, 2: 3}, "width")
    assert got == {"n": 1, "text": "×1.5", "mixed": False, "x": 1.5}
    got = spine.picked_section(data, [(1, 1), (2, 1)], {1: 3, 2: 3}, "width")
    assert got["mixed"] and got["text"] == "" and got["n"] == 2
    assert spine.picked_section(data, [], {}, "thick")["n"] == 0
    assert spine.picked_section(data, [(2, 0)], {2: 3}, "thick")["text"] == "×1"


def test_grips_sit_on_the_tilted_ring_and_a_drag_reads_as_a_factor():
    g = pv.grip_points([0, 0, 0], [0, 1, 0], [1, 0, 0], 2.0)
    assert np.allclose(g[("width", 1)], [2, 0, 0]) and np.allclose(g[("width", -1)], [-2, 0, 0])
    assert np.allclose(np.abs(g[("thick", 1)]), [0, 0, 2])
    g = pv.grip_points([0, 0, 0], [0, 1, 0], [1, 0, 0], 2.0, tilt=math.radians(90), width_x=1.5)
    assert np.allclose(np.linalg.norm(g[("width", 1)]), 3.0) and np.allclose(g[("width", 1)][0], 0.0, atol=1e-9)
    assert math.isclose(pv.section_factor((0, 0), (10, 0), (15, 0)), 1.5)
    assert math.isclose(pv.section_factor((0, 0), (10, 0), (12.4, 0), ctrl=True), 1.2)
    assert pv.section_factor((0, 0), (10, 0), (0, 0)) == 0.05                 # never 0


def test_drawn_locks_get_a_proxy_card_on_output_2_that_nothing_of_the_hair_reads():
    """B7' item 11 (the user, 2026-12-03): output 2 "Mesh" = the hair mesh as groomed + drawn locks' cards."""
    assert config.OUTPUT_LABELS == ("Display", "Groom", "Mesh", "Rig mesh", "Sim guides")   # v0.4 W2 / W6: outputs 3, 4
    src = _build_src()
    # t169 round 4: made_mesh (Python) runs made_mesh_vex's VEX per lock as a verb
    assert '"made_mesh_vex", VEX_DRAWN_CARDS' in src and '"python", "made_mesh"' in src
    assert '"output2", [mesh_null]' in src
    # item 14: the made mesh reaches only the mesh display, output 2 and the state's picking, never the fit
    assert src.count("[no_cards, spines]") == 2 and '"mesh_view", [made_view, modelled]' in src
    assert 'hasprimattrib(0, "card_lock")' in src


def test_the_mesh_is_published_beside_the_groom():
    """B7' item 11 (the user, 2026-12-03): Publish writes output 2 "Mesh" in the same version folder."""
    usd, _tool = logic.publish_paths("D:/p/char_Helen/04_grooming/work", "char_Helen", "v3")
    assert logic.publish_mesh_path(usd, "char_Helen") == \
        "D:/p/char_Helen/04_grooming/publish/v003/char_Helen_grooming_mesh.usd"
    assert logic.publish_mesh_path(r"D:\a\v001\x.usd", "a") == "D:/a/v001/a_grooming_mesh.usd"
    src = _build_src()
    assert '"PUBLISH_MESH_USD", [mesh_null]' in src and 'chs("../publish_mesh_path")' in src


def test_pick_through_walks_behind_on_a_click_again():
    m = _mesh((1, (100, 100, 200, 200, 0.2)), (2, (150, 150, 300, 300, 0.5)), (3, (160, 160, 180, 180, 0.9)))
    assert m.pick(M, (170, 170)) == 1
    assert m.pick(M, (170, 170), after=1) == 1                       # front only: always the front one
    assert m.pick(M, (170, 170), through=True, after=1) == 2         # through: the next behind
    assert m.pick(M, (170, 170), through=True, after=2) == 3
    assert m.pick(M, (170, 170), through=True, after=3) == 1         # round to the front again


def test_a_double_click_in_edit_edits_one_of_several_locks():
    """B7' item 12 (the user): with several locks in Edit, a double-click on one edits it alone (its handles kept)."""
    from tools.fx.grooming import points_keys as pk
    p = pk.Picks([3, 5, 8], {5: [1, 2], 3: [0]})
    assert pk.solo(p, 5) == pk.Picks([5], {5: [1, 2]})
    assert pk.solo(p, 9) is None and pk.solo(p, None) is None
    assert pk.solo(pk.Picks([5]), 5) is None                       # one lock: nothing to do


def test_the_lock_operations_have_keys_and_menu_items():
    from tools.fx.grooming import points_keys as pk
    for key, op in (("Ctrl+D", "duplicate"), ("ctrl+c", "copy"), ("Ctrl+V", "paste_lock"),
                    ("ctrl+shift+v", "paste_shape"), ("Del", "remove"), ("delete", "remove")):
        assert pk.key_action(key, pk.STEP_SELECT) == op and pk.key_action(key, pk.STEP_EDIT) == op
    for step in (pk.STEP_SELECT, pk.STEP_EDIT):
        items = {i for i, _l, _k in pk.menu_items(step)}
        assert {"op_" + op for op in pk.LOCK_OPS} <= items
    assert pk.menu_fields("op_duplicate") == {"op": "duplicate"} and pk.menu_fields("op_nope") == {}
    for name in ("duplicate", "paste_shape", "paste_lock", "remove"):
        assert config.UNDO_SPINE[name].startswith("MONO Grooming: ")


def test_a_copys_message_names_three_locks_then_counts():
    """t106 nit 2: a copy of a copy listed the 28 locks it took skin from."""
    assert logic.names_text(["a", "b"]) == "a, b"
    assert logic.names_text(["a", "b", "c"]) == "a, b, c"
    assert logic.names_text([f"l{i}" for i in range(28)]) == "l0, l1, l2 and 25 more"
    import os
    src = open(os.path.join(os.path.dirname(config.__file__), "..", "..", "..", "apps", "houdini", "grooming_adapter.py"),
               encoding="utf-8").read()
    assert "skin from {logic.names_text(gave)}" in src


def test_the_mesh_display_merges_one_set_of_attributes():
    """t106 should fix 1: a drawn lock in the mesh display warned "mis-match of attributes" (card_drawn, card_lock,
    uv, piece, name) on mesh_with_cards and display / display_fast; measured clean in hython (t107 probe_warn)."""
    src = _build_src()
    assert '"mesh_card_attrs", "i@card_lock = -1; i@card_drawn = 0;"' in src
    assert '"mesh_no_uv", [pieces_cards], vtxdel="uv"' in src and '"mesh_with_cards", [pieces_nouv, drawn_cards]' in src
    assert '"mesh_display_attribs", [col_pick], ptdel="piece"' in src   # t169f: after the per-lock colour or the wrangle
    assert '"display", [mesh_noname, guide_col, hair_col]' in src


def test_the_mesh_output_carries_normals_and_uv():
    """t106 nit 6: output 2 and the mesh publish have vertex N (a Normal SOP) and uv (made in the VEX); the display
    draws the made mesh without uv."""
    src = _build_src()
    assert 'addvertexattrib(0, "uv", {0, 0, 0});' in src and 'setvertexattrib(0, "uv", f, 3, set(u0, v1, 0));' in src
    assert '"normal", "mesh_out_normals", [mesh_clean]' in src and '"MESH_OUT", [mesh_normals]' in src
    assert '"made_mesh_view", [made], vtxdel="uv"' in src and '"mesh_view", [made_view, modelled]' in src
    assert 'ptdel="pu ps ds dt dist carried"' not in src
