"""The Edit points state's screen maths (B3', `tools/fx/grooming/points_view.py`): projection from the viewport's
matrices, hit tests, pixel sizes, the tilt ring and dial, the xform handle's pivot and move, the view rule."""

import math

import numpy as np
import pytest

from tools.fx.grooming import points_keys as pk
from tools.fx.grooming import points_view as pv

F, CX, CY = 500.0, 400.0, 300.0


def camera():
    """A pinhole camera at the origin looking down -z, 500 px focal, centre (400, 300), y up: row vectors."""
    return np.array([[F, 0, 0, 0], [0, F, 0, 0], [-CX, -CY, -1.1, -1.0], [0, 0, -0.2, 0]], dtype=float)


def test_view_matrix_composes_the_viewport_transforms():
    C = np.diag([1.0, 2.0, 3.0, 1.0])
    N = np.diag([0.5, 0.5, 1.0, 1.0])      # ndc -> camera
    V = np.diag([0.25, 0.25, 1.0, 1.0])    # viewport -> ndc
    M = pv.view_matrix(C.tolist(), N.tolist(), V.tolist())
    assert np.allclose(M, C @ np.linalg.inv(N) @ np.linalg.inv(V))


def test_project_and_unproject_round_trip():
    M = camera()
    P = np.array([[0.0, 0.0, -10.0], [1.0, -2.0, -5.0], [0.3, 0.4, -2.0]])
    s, w, z = pv.project(P, M)
    assert np.allclose(s[0], [CX, CY])
    assert np.allclose(s[1], [CX + F * 1 / 5, CY - F * 2 / 5])
    assert (w > 0).all()
    assert np.allclose(pv.unproject(s, z, M), P)


def test_a_point_behind_the_eye_has_w_below_zero():
    _s, w, _z = pv.project([[0.0, 0.0, 3.0]], camera())
    assert w[0] < 0
    assert not pv.in_front(w)[0]


def test_in_front_and_inside_the_viewport():
    s = np.array([[10.0, 10.0], [900.0, 10.0]])
    assert pv.in_front(np.array([1.0, 1.0]), s, (800, 600)).tolist() == [True, False]


def test_pixel_size_is_depth_over_focal():
    P = np.array([[0.0, 0.0, -10.0], [2.0, 1.0, -40.0]])
    assert np.allclose(pv.pixel_size(P, camera()), [10.0 / F, 40.0 / F])


def test_nearest_disc_picture_is_the_hit_area():
    s = np.array([[100.0, 100.0], [110.0, 100.0], [300.0, 300.0]])
    ok = np.array([True, True, True])
    assert pv.nearest_disc(s, ok, (104.0, 100.0), 12.0) == 0        # nearest centre wins where they overlap
    assert pv.nearest_disc(s, ok, (107.0, 100.0), 12.0) == 1
    assert pv.nearest_disc(s, ok, (300.0, 311.9), 12.0) == 2        # the disc's edge
    assert pv.nearest_disc(s, ok, (300.0, 312.5), 12.0) is None
    assert pv.nearest_disc(s, np.array([False, True, True]), (100.0, 100.0), 12.0) == 1
    assert pv.nearest_disc(np.zeros((0, 2)), [], (0, 0), 12.0) is None


def test_hit_radius_follows_the_ui_scale():
    assert pk.handle_pick_px(1.0) == 12.0 and pk.handle_pick_px(1.5) == 18.0


def test_nearest_spine_by_segment_and_limit():
    spines = {3: np.array([[-1.0, 0.0, -10.0], [1.0, 0.0, -10.0]]),       # a horizontal line through the centre
              7: np.array([[-1.0, 0.5, -10.0], [1.0, 0.5, -10.0]])}       # 25 px above it
    M = camera()
    assert pv.nearest_spine(spines, M, (CX + 30, CY + 5), 30.0)[0] == 3
    lid, d = pv.nearest_spine(spines, M, (CX, CY + 20), 30.0)
    assert lid == 7 and d == pytest.approx(5.0)
    assert pv.nearest_spine(spines, M, (CX, CY - 40), 30.0) == (None, math.inf)


def test_nearest_spine_leaves_out_points_behind_the_eye():
    spines = {1: np.array([[0.0, 0.0, 5.0], [0.0, 0.0, 6.0]])}         # behind the camera: mirrors onto the centre
    assert pv.nearest_spine(spines, camera(), (CX, CY), 30.0)[0] is None
    assert pv.nearest_spine({}, camera(), (CX, CY), 30.0)[0] is None


def test_screen_spines_and_handles_feed_the_box():
    M = camera()
    spines = {1: np.array([[0.0, 0.0, -10.0], [0.2, 0.0, -10.0]]), 2: np.array([[0.0, 0.0, 4.0], [0.0, 1.0, 4.0]])}
    s = pv.screen_spines(spines, M)
    assert s[2] == [None, None]
    assert pk.box_locks(s, (CX - 5, CY - 5, CX + 5, CY + 5)) == [1]
    h = pv.screen_handles({1: spines[1]}, M)
    assert set(h) == {(1, 0), (1, 1)}
    assert pk.box_handles(h, (CX - 5, CY - 5, CX + 5, CY + 5)) == [(1, 0)]


def test_ring_lies_normal_to_the_spine_and_starts_on_the_width_axis():
    c = np.array([1.0, 2.0, 3.0])
    R = pv.ring_points(c, [0, 0, 2.0], [1.0, 0, 0.3], 0.5, n=12)
    assert np.allclose(np.linalg.norm(R - c, axis=1), 0.5)
    assert np.allclose((R - c)[:, 2], 0.0)                       # in the plane normal to the tangent
    assert np.allclose(R[0], c + [0.5, 0, 0])                     # first point on the width axis
    tilted = pv.ring_points(c, [0, 0, 1.0], [1.0, 0, 0], 0.5, tilt=math.pi / 2, n=12)
    assert np.allclose(tilted[0], c + [0, 0.5, 0])                # +90 deg: width axis towards t x a (y)
    tick = pv.tick_points(c, [0, 0, 1.0], [1.0, 0, 0], 1.0, tilt=math.pi / 2)
    assert np.allclose(tick, [c + [0, 0.55, 0], c + [0, 1.0, 0]])


def test_frame_at_survives_an_axis_along_the_tangent():
    t, a, b = pv.frame_at([0, 0, 1.0], [0, 0, 5.0])
    assert abs(np.dot(t, a)) < 1e-9 and np.isclose(np.linalg.norm(a), 1.0) and np.allclose(np.cross(t, a), b)


def test_ring_distance():
    ring = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]])
    ok = np.ones(4, bool)
    assert pv.ring_distance(ring, ok, (5.0, -2.0)) == pytest.approx(2.0)
    assert pv.ring_distance(ring, ok, (5.0, 5.0)) == pytest.approx(5.0)
    assert pv.ring_distance(ring, np.array([True, False, True, True]), (5.0, -2.0)) == math.inf


def test_dial_and_tilt_sign():
    assert pv.dial_degrees((0, 0), (1, 0), (0, 1)) == pytest.approx(90.0)      # counter-clockwise, y up
    assert pv.dial_degrees((0, 0), (1, 0), (0, -1)) == pytest.approx(-90.0)
    assert pv.dial_degrees((0, 0), (0, 0), (0, 1)) == 0.0
    assert pv.tilt_sign([0, 0, 1.0], [0, 0, -1.0]) == 1.0     # the tangent points at the eye
    assert pv.tilt_sign([0, 0, -1.0], [0, 0, -1.0]) == -1.0


def test_tilt_sign_matches_the_ring_on_screen():
    """A positive tilt moves the ring's tick counter-clockwise on screen when the tangent points at the eye."""
    M = camera()
    c = np.array([0.0, 0.0, -10.0])
    t = np.array([0.0, 0.0, 1.0])
    a = np.array([1.0, 0.0, 0.0])
    s0 = pv.project(pv.tick_points(c, t, a, 1.0, 0.0)[1:], M)[0][0]
    s1 = pv.project(pv.tick_points(c, t, a, 1.0, 0.3)[1:], M)[0][0]
    cs = pv.project([c], M)[0][0]
    turned = pv.dial_degrees(cs, s0, s1) * pv.tilt_sign(t, [0, 0, -1.0])
    assert turned == pytest.approx(math.degrees(0.3), abs=1e-6)


def _rot(v, axis, ang):
    k = np.asarray(axis, float) / np.linalg.norm(axis)
    v = np.asarray(v, float)
    return v * math.cos(ang) + np.cross(k, v) * math.sin(ang) + k * np.dot(k, v) * (1 - math.cos(ang))


def _drag_right_turn(t, a, c=(0.0, 0.0, -10.0), deg=10.0):
    """What a Section drag to the right does on screen (camera(): looking down -z, x right, y up): the section's points
    c + R a and c + R (t x a) turned about t by +deg x the sign. Returns (the dial angle of the turn on screen, the
    screen x moves of the section's points)."""
    M = camera()
    c = np.asarray(c, float)
    t = np.asarray(t, float) / np.linalg.norm(t)
    a = np.asarray(a, float) - t * np.dot(a, t)
    a /= np.linalg.norm(a)
    b = np.cross(t, a)
    sign = pv.section_tilt_sign(t, [0, 0, -1.0], [0, 1.0, 0], [1.0, 0, 0])
    ang = math.radians(deg) * sign
    ring = [a * math.cos(q) + b * math.sin(q) for q in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
    before = pv.project([c + o for o in ring], M)[0]
    after = pv.project([c + _rot(o, t, ang) for o in ring], M)[0]
    cs = pv.project([c], M)[0][0]
    return pv.dial_degrees(cs, before[0], after[0]), [(after[i][0] - before[i][0], o) for i, o in enumerate(ring)]


def test_a_section_drag_to_the_right_turns_the_section_right_from_every_side():
    """v0.3 user look, note 8: a Section drag right turned the section LEFT on screen when the camera looked at the lock
    from its tip. Now the part of the section the viewer watches follows the mouse."""
    # end-on, from the root (the tangent points away from the eye) and from the tip (it points at the eye): a drag
    # right turns the section clockwise on screen, the ring dial's own sense for the same gesture
    for t in ([0, 0, -1.0], [0, 0, 1.0]):
        dial, _ = _drag_right_turn(t, [1.0, 0, 0])
        assert dial == pytest.approx(-10.0, abs=0.5), t
    # side-on, the lock hanging down (the tangent points down the screen) or pointing up: the section's side
    # facing the eye (+z, the camera at the origin) moves right
    for t in ([0, -1.0, 0], [0, 1.0, 0]):
        _, moves = _drag_right_turn(t, [1.0, 0, 0])
        near = max(moves, key=lambda m: m[1][2])
        assert near[0] > 0, t
    # three-quarter views: the watched part (toward the eye, then up) still goes right
    for t in ([0, -1.0, -1.0], [0, -1.0, 1.0], [0.3, -1.0, 0.5], [-0.3, 0.6, -0.8]):
        t = np.asarray(t) / np.linalg.norm(t)
        o = np.array([0, 0, 1.0]) + pv.SECTION_SIGN_UP * np.array([0, 1.0, 0])
        o = o - t * np.dot(o, t)
        o /= np.linalg.norm(o)
        _, moves = _drag_right_turn(t, o)
        assert moves[0][0] > 0, t
    # every view of a lock hanging down (the common case), from 0 to 180 deg about it: the near side follows the mouse
    for q in np.linspace(0, math.pi, 13):
        t = np.array([0.3 * math.sin(q), -1.0, -0.3 * math.cos(q)])
        _, moves = _drag_right_turn(t, [1.0, 0, 0])
        assert max(moves, key=lambda m: m[1][2])[0] > -1e-6, q
    # a lock lying across the screen: no right or left, the sign stays +
    assert pv.section_tilt_sign([1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0], [1.0, 0, 0]) == 1.0


def test_unwrap_carries_past_half_a_turn():
    assert pv.unwrap_degrees(170.0, -170.0) == pytest.approx(190.0)
    assert pv.unwrap_degrees(-170.0, 170.0) == pytest.approx(-190.0)
    assert pv.unwrap_degrees(10.0, 20.0) == pytest.approx(20.0)


def test_pivot_is_the_centre_or_the_root():
    pts = {1: np.array([[0.0, 0, 0], [0, 1.0, 0], [0, 2.0, 0]]), 2: np.array([[5.0, 0, 0], [5.0, 4.0, 0]])}
    assert np.allclose(pv.handle_pivot(pts, [(1, 1), (1, 2)]), [0, 1.5, 0])
    assert np.allclose(pv.handle_pivot(pts, [(1, 0), (1, 1), (1, 2)]), [0, 0, 0])     # root picked: the root
    assert np.allclose(pv.handle_pivot(pts, [(1, 0), (2, 0), (2, 1)]), [2.5, 0, 0])   # two roots: their middle
    assert pv.handle_pivot(pts, []) is None
    assert pv.handle_pivot(pts, [(9, 0), (1, 7)]) is None


def test_moved_handles_moves_only_the_picks():
    base = {1: np.zeros((3, 3)), 2: np.ones((2, 3))}
    T = np.eye(4)
    T[3, :3] = [1.0, 2.0, 3.0]
    out = pv.moved_handles(base, [(1, 2), (2, 0), (5, 0)], T)
    assert set(out) == {1, 2}
    assert np.allclose(out[1], [[0, 0, 0], [0, 0, 0], [1, 2, 3]])
    assert np.allclose(out[2], [[2, 3, 4], [1, 1, 1]])
    assert np.allclose(base[1], 0.0)                         # the base is not changed
    assert pv.is_identity(np.eye(4)) and not pv.is_identity(T)


def test_handle_mode_from_the_parms_a_drag_changed():
    assert pv.handle_mode(["tx"]) == "move"
    assert pv.handle_mode(["rx", "ry"]) == "rotate"
    assert pv.handle_mode(["uniform_scale"]) == "scale"
    assert pv.handle_mode([]) is None and pv.handle_mode(None) is None


def test_a_move_or_scale_in_a_rotated_frame_is_not_a_rotate():
    """t106 should fix 2: Local / Scalp normal / View drags list rx / ry / rz beside t* or s*."""
    assert pv.handle_mode(["ry", "rz", "tx", "ty", "tz"]) == "move"
    assert pv.handle_mode(["rx", "ry", "rz", "sx", "sy", "sz"]) == "scale"
    assert pv.handle_mode(["rx", "ry", "rz"]) == "rotate"
    # the handle's own setting wins; the parms only when it says nothing (a View T drag gave no parms)
    assert pv.drag_mode("move", ["rx", "ry", "rz"]) == "move"
    assert pv.drag_mode("scale", None) == "scale"
    assert pv.drag_mode(None, ["ry", "tx"]) == "move"
    assert pv.drag_mode(None, None) is None


def test_view_rule_edit_strong_on_the_others_when_xray_is_on():
    assert pv.view_rule("edit", [3, 9], [1, 2, 3]) == ([3], [3], True)
    assert pv.view_rule("edit", [3], [1, 2, 3], xray_on=False) == (None, "all", False)  # the artist's off wins (t176)
    assert pv.view_rule("edit", [9], [1, 2, 3]) == (None, "all", False)


def test_view_rule_edit_xray_off_is_the_whole_groom_as_strands_and_on_is_strong_again():
    """t176: the panel's X off while Edit points is on must reach the viewport (it was forced to Strong)."""
    off = pv.view_rule("edit", [3], [1, 2, 3], xray_on=False)
    assert off[0] is None and off[1] == "all" and off[2] is False
    assert pv.view_rule("edit", [3], [1, 2, 3], xray_on=True) == ([3], [3], True)


def test_view_rule_select_is_the_panels_rule():
    assert pv.view_rule("select", [2], [1, 2, 3]) == ([2], [2], False)
    assert pv.view_rule("select", [], [1, 2, 3]) == (None, "all", False)
    assert pv.view_rule("select", [1, 2, 3], [1, 2, 3]) == (None, "all", False)
    assert pv.view_rule("select", [2], [1, 2, 3], xray_on=False) == (None, "all", False)


def test_key_text_reads_houdinis_key_strings():
    assert pv.key_text("Shift N") == "shift+n"
    assert pv.key_text("shift+n") == "shift+n"
    assert pv.key_text("Enter") == "enter"
    assert pv.key_text("+") == "+"
    assert pv.key_text("-") == "-"
    assert pv.key_text("Shift+=") == "shift+="
    assert pv.key_text("") == "" and pv.key_text(None) == ""
    assert pk.key_action(pv.key_text("Ctrl A"), pk.STEP_SELECT) == "all"
    assert pk.key_action(pv.key_text("+"), pk.STEP_EDIT) == "more"
    assert pk.key_action(pv.key_text("Esc"), pk.STEP_EDIT) == "esc"
    for houdinis in ("t", "r", "e", "y", "d", "m"):
        assert pk.key_action(pv.key_text(houdinis), pk.STEP_EDIT) is None


def test_mode_from_the_handles_settings():
    """t97 should-fix 7: the HUD's mode is read from Houdini's handle settings (one on), else unknown."""
    assert pv.mode_from_settings({"translate": 1, "rotate": 0, "scale": 0}) == "move"
    assert pv.mode_from_settings({"translate": 0, "rotate": 1, "scale": 0}) == "rotate"
    assert pv.mode_from_settings({"translate": 0, "rotate": 0, "scale": 1}) == "scale"
    for bad in ({}, {"translate": 1, "rotate": 1, "scale": 0}, {"translate": 0, "rotate": 0, "scale": 0},
                {"translate": None, "rotate": 1, "scale": 0}, {"translate": True, "rotate": 0, "scale": 0}, None):
        assert pv.mode_from_settings(bad) is None


def test_snap_roots_puts_every_picked_root_on_the_skin_in_any_mode():
    """t97 should-fix 3: a rotate / scale preview of picked roots is snapped as the commit is; other handles and
    locks whose root is not picked stay as the handle put them."""
    skin_y = 0.0

    def on_skin(p):
        return np.array([p[0], skin_y, p[2]])

    worlds = {1: np.array([[0.0, 0.3, 0.0], [0.0, 1.0, 0.0]]), 2: np.array([[1.0, 0.4, 0.0], [1.0, 1.2, 0.0]]),
              3: np.array([[2.0, 0.5, 0.0], [2.0, 1.5, 0.0]])}
    out = pv.snap_roots(worlds, [(1, 0), (2, 0), (2, 1), (3, 1)], on_skin)
    assert out is worlds
    assert out[1][0][1] == 0.0 and out[2][0][1] == 0.0 and out[3][0][1] == 0.5     # 3's root not picked
    assert out[1][1][1] == 1.0 and out[2][1][1] == 1.2


def test_houdinis_handle_wins_at_its_centre():
    """t97 should-fix 4: within the centre radius no ring is hit (the pivot of several roots lies among their rings)."""
    assert pv.near_centre((100.0, 100.0), (105.0, 104.0), 16.0)
    assert not pv.near_centre((100.0, 100.0), (120.0, 100.0), 16.0)
    assert not pv.near_centre((100.0, 100.0), None, 16.0)


def test_snap_roots_keeps_a_root_the_drag_did_not_move():
    """t98 GUI h1: a rotate about the root leaves it where it is, off the skin or not: it is not snapped (snapping
    moved it 0.40 cm and the commit read it as moved)."""
    base = {1: np.array([[0.0, 0.3, 0.0], [0.0, 1.0, 0.0]]), 2: np.array([[1.0, 0.3, 0.0], [1.0, 1.0, 0.0]])}
    worlds = {1: np.array([[0.0, 0.3, 0.0], [0.5, 0.9, 0.0]]), 2: np.array([[1.2, 0.4, 0.0], [1.5, 0.9, 0.0]])}
    pv.snap_roots(worlds, [(1, 0), (1, 1), (2, 0), (2, 1)], lambda p: np.array([p[0], 0.0, p[2]]), base)
    assert worlds[1][0].tolist() == [0.0, 0.3, 0.0]          # not moved: kept exactly
    assert worlds[2][0].tolist() == [1.2, 0.0, 0.0]          # moved: on the skin
