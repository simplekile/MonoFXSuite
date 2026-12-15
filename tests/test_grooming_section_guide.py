"""t164: the true-size section guide at a picked handle (`points_view.section_rings`, `section_shape`, `section_guide`):
the made mesh's ring at the handle gives the ellipse's size and angle. t226: the two ends too (a plane cut there met the
mesh's cap), and the width / depth grips on the ellipse's own axes (`grip_places`)."""
from __future__ import annotations

import ast
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from tools.fx.grooming import config, points_keys as pk, points_view as pv

ROOT = Path(__file__).resolve().parents[1]
STATE_SRC = (ROOT / "apps/houdini/grooming_points_state.py").read_text(encoding="utf-8")


def _card(width=2.0, depth=0.2, turn_deg=0.0, n=41, length=10.0, z=0.0, back=False):
    """A flattened tube along x (or back along -x), width on y, depth on z, turned about x: (points, triangles)."""
    a = math.radians(turn_deg)
    ring = np.array([[0, -width / 2, -depth / 2], [0, width / 2, -depth / 2], [0, width / 2, depth / 2],
                     [0, -width / 2, depth / 2]], float)
    R = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    xs = np.linspace(0.0, length, n)
    P = np.concatenate([(ring @ R.T) + [x, 0.0, z] for x in xs])
    T = []
    for i in range(n - 1):
        for j in range(4):
            q = (i * 4 + j, i * 4 + (j + 1) % 4, (i + 1) * 4 + (j + 1) % 4, (i + 1) * 4 + j)
            T += [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]
    T += [[3, 2, 1], [3, 1, 0]] + [[4 * n - 4, 4 * n - 4 + j, 4 * n - 3 + j] for j in (1, 2)]       # the two caps
    return P, np.array(T)


def _shape(P, T, n, j, c, tilt=0.0):
    return pv.section_shape(pv.section_rings(P, T, n)[j], c, [1, 0, 0], [0, 1, 0], tilt)


def test_a_turned_flat_card_reads_its_size_and_angle():
    P, T = _card(turn_deg=30.0)
    c = [5.1, 0.0, 0.0]
    sh = _shape(P, T, 41, 20, c)
    assert abs(sh["width"] - 2.0) < 1e-9 and abs(sh["depth"] - 0.2) < 1e-9
    assert abs(math.degrees(sh["angle"]) - 30.0) < 1e-6
    # the handle's own tilt is already 30 deg: the cut lies along it
    sh2 = _shape(P, T, 41, 20, c, tilt=math.radians(30))
    assert abs(sh2["angle"]) < 1e-6 and abs(sh2["width"] - 2.0) < 1e-9


@pytest.mark.parametrize("j", [0, 20, 40])
def test_the_ends_read_as_the_middle_does_flat_and_leaning(j):
    """t226: the handle at either end lies on the mesh's cap. An open tip's ring leans (its axes are blurred along the
    lock): Helen hair_bang_05's read 1.46 cm for 2.81."""
    P, T = _card()
    sh = _shape(P, T, 41, j, [0.25 * j, 0, 0])
    assert abs(sh["width"] - 2.0) < 1e-9 and abs(sh["depth"] - 0.2) < 1e-9 and np.allclose(sh["offset"], 0.0)
    P[4 * j:4 * j + 4, 0] += 0.4 * P[4 * j:4 * j + 4, 1]
    sh = _shape(P, T, 41, j, [0.25 * j, 0, 0])
    assert abs(sh["width"] - 2.0) < 1e-9 and np.allclose(sh["offset"], 0.0)


def test_a_closed_tip_is_tiny_never_the_lock_before_it():
    P, T = _card()
    P[-4:, 1:] *= 0.002
    sh = _shape(P, T, 41, 40, [10.0, 0, 0])
    assert abs(sh["width"] - 0.004) < 1e-9
    P[-4:, 1:] = 0.0
    sh = _shape(P, T, 41, 40, [10.0, 0, 0])
    assert sh["width"] == sh["depth"] == sh["angle"] == 0.0


def test_a_round_section_takes_the_tilted_axis_and_no_rings_is_none():
    P, T = _card(width=1.0, depth=1.0)
    sh = _shape(P, T, 41, 20, [5.0, 0, 0])
    assert sh["angle"] == 0.0 and abs(sh["width"] - 1.0) < 1e-9
    assert pv.section_rings(P, T, 40) is None and pv.section_rings(P, T[:0], 41) is None
    assert pv.section_shape(np.zeros((0, 3)), [0, 0, 0], [1, 0, 0], [0, 1, 0]) is None


def test_the_rings_are_the_locks_own_points():
    P1, T1 = _card(n=11)
    P2, T2 = _card(width=5.0, z=3.0, n=11)
    R = pv.section_rings(np.concatenate([P1, P2]), T2 + len(P1), 11)
    assert R.shape == (11, 4, 3) and np.array_equal(R[3], P2[12:16])
    build = (ROOT / "tools/fx/grooming/build_hda.py").read_text(encoding="utf-8")
    assert "ring[i * N + j] = np;" in build and "ring[i * NL + j] = np;" in build       # added ring by ring


def test_a_tip_deeper_than_wide_keeps_its_width_on_the_width_axis():
    P, T = _card(width=0.2, depth=2.0, turn_deg=-5.0)
    sh = _shape(P, T, 41, 40, [10.0, 0, 0])
    assert abs(sh["width"] - 0.2) < 1e-9 and abs(sh["depth"] - 2.0) < 1e-9
    assert abs(math.degrees(sh["angle"]) + 5.0) < 1e-6


def test_an_off_centre_cut_keeps_its_place():
    P, T = _card()
    P = P + [0.0, 0.7, 0.0]                          # the card lies 0.7 to the side of the handle
    c = [5.0, 0, 0]
    sh = _shape(P, T, 41, 20, c)
    assert np.allclose(sh["offset"], (0.7, 0.0))


def test_the_guide_is_the_ellipse_the_axes_and_follows_a_drag():
    sh = {"angle": math.radians(30), "width": 2.0, "depth": 0.4, "offset": (0.0, 0.0)}
    g = pv.section_guide([0, 0, 0], [1, 0, 0], [0, 1, 0], sh)
    assert g["ellipse"].shape == (48, 3) and np.allclose(g["ellipse"][:, 0], 0.0)
    assert abs(np.linalg.norm(g["width"][1] - g["width"][0]) - 2.0) < 1e-9
    w = g["width"][1] - g["width"][0]
    assert abs(math.degrees(math.atan2(w[2], w[1])) - 30.0) < 1e-6
    span = np.concatenate(g["depth"])
    assert abs(np.ptp(span @ np.array([0, -math.sin(math.radians(30)), math.cos(math.radians(30))])) - 0.4) < 1e-9
    turned = pv.section_guide([0, 0, 0], [1, 0, 0], [0, 1, 0], sh, tilt=math.radians(10))
    w = turned["width"][1] - turned["width"][0]
    assert abs(math.degrees(math.atan2(w[2], w[1])) - 40.0) < 1e-6   # the tilt drag turns it live


# ---------------------------------------------------------------------------------------------------- t226: the grips
def _camera(scale=10.0, size=(400.0, 300.0), eye=100.0):
    """A pinhole looking down -x at the origin, `scale` px a unit there: y to the right, z up."""
    M = np.zeros((4, 4))
    M[1, 0] = M[2, 1] = scale * eye
    M[0] += np.array([-size[0] / 2, -size[1] / 2, 0, -1.0])
    M[3] += np.array([size[0] / 2 * eye, size[1] / 2 * eye, 1.0, eye])
    return M, size


def _guide(width, depth, angle=0.0, offset=(0.0, 0.0), tilt=0.0):
    return pv.section_guide([0, 0, 0], [1, 0, 0], [0, 1, 0],
                            {"angle": angle, "width": width, "depth": depth, "offset": offset}, tilt)


def test_grips_sit_at_the_ends_of_the_ellipses_own_axes():
    g = _guide(8.0, 4.0, angle=math.radians(20), offset=(0.3, -0.2), tilt=math.radians(10))
    got = pv.grip_places([0, 0, 0], g["centre"], g["axes"], g["half"], 1.0)
    assert np.allclose(got[("width", 1)], g["width"][1]) and np.allclose(got[("width", -1)], g["width"][0])
    ends = sorted(np.concatenate(g["depth"]).tolist(), key=lambda p: np.dot(p, g["axes"][1]))
    assert np.allclose(got[("thick", -1)], ends[0]) and np.allclose(got[("thick", 1)], ends[-1])


@pytest.mark.parametrize("offset", [(0.0, 0.0), (0.9, 0.0), (0.4, -0.5), (3.0, 0.1)])
def test_a_small_sections_grips_keep_their_distance_from_the_disc(offset):
    g = _guide(0.01, 0.002, offset=offset)
    got = pv.grip_places([0, 0, 0], g["centre"], g["axes"], g["half"], 1.0)
    for p in got.values():
        assert np.linalg.norm(p) >= 1.0 - 1e-9 and np.linalg.norm(p - g["centre"]) >= 1.0 - 1e-9
    assert np.dot(got[("width", 1)] - got[("width", -1)], g["axes"][0]) >= 2.0 - 1e-9


def test_a_grip_past_the_viewports_edge_stands_inside_it_on_its_axis():
    M, size = _camera()
    g = _guide(100.0, 4.0)                                    # 1000 px across a 400 px viewport
    got = pv.grip_places([0, 0, 0], g["centre"], g["axes"], g["half"], 1.0, M, size, 14.0)
    s, w, _z = pv.project([got[("width", 1)], got[("width", -1)]], M)
    assert np.all(w > 0) and np.allclose(sorted(s[:, 0]), [14.0, 386.0]) and np.allclose(s[:, 1], 150.0)
    assert np.allclose(np.abs(got[("thick", 1)]), [0, 0, 2.0])            # in view: at its end
    far = pv.grip_places([0, 50, 0], g["centre"] + [0, 50, 0], g["axes"], g["half"], 1.0, M, size, 14.0)
    assert np.allclose(np.abs(far[("width", 1)]), [0, 100, 0])            # the centre out of view: left alone


def test_a_tips_size_at_a_new_share():
    """Helen hair_bang_05 (cm): never set 0.006 wide, 0.5 1.290, 1 2.580, 2 5.161; the lock before it 2.63."""
    assert pv.tip_size(1.290, 0.5, 1.0, 9.9) == pytest.approx(2.580)
    assert pv.tip_size(2.580, 1.0, 2.0, 9.9) == pytest.approx(5.161, rel=1e-3)
    assert pv.tip_size(0.006, 0.0025, 0.5, 2.63) == pytest.approx(1.290, rel=0.03)
    assert pv.tip_size(0.6, 0.25, 0.0, 2.4) == 0.0


def _state(picked, preview=None):
    """The state's own methods over plain data: lock 1 measured (its handle 2 a tip), lock 2 drawn; a straight spine along
    x, the made mesh a card 8 x 2, the tip 4 x 1 (share 0.5)."""
    names = ("_tips_only", "_tip_now", "_live_shape", "_grips", "_section_centre", "_visible_grips", "_frame_at", "_station",
             "_tilt", "_guide_shapes", "_section_guides", "_guides_key")
    cls = next(n for n in ast.walk(ast.parse(STATE_SRC)) if isinstance(n, ast.ClassDef) and n.name == "PointsTool")
    body = [f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name in names]
    assert len(body) == len(names)
    P, T = _card(width=8.0, depth=2.0, n=11)
    P[-4:, 1:] *= 0.5
    ga = SimpleNamespace(_SHAPES_CACHE={"all": (1,)},
                         lock_shapes=lambda node, ids: (np.concatenate([P, P]), np.concatenate([T, T + len(P)]),
                                                        np.repeat([1, 2], len(T))))
    ns = {"_np": lambda: np, "pv": pv, "pk": pk, "config": config, "_ga": lambda: ga, "_ui_scale": lambda: 1.0,
          "_note": lambda text: pytest.fail(text), "GRIP_OUT": 1.4, "RING_PX": 2.0, "GRIP_EDGE_PX": 14.0}
    exec(compile(ast.Module(body=body, type_ignores=[]), "state", "exec"), ns)
    world = np.array([[0.0, 0, 0], [5, 0, 0], [10, 0, 0]])
    sp = {"P": np.linspace(world[0], world[2], 11), "tangent": np.tile([1.0, 0, 0], (11, 1)),
          "axis": np.tile([0.0, 1, 0], (11, 1))}
    lock = {"world": world, "count": 3, "tilt": []}
    st = type("S", (), {n: ns[n] for n in names})()
    st.locks = {1: dict(lock, tip={"width": 0.5, "thick": 0.5, "set": True}), 2: dict(lock, tip=None)}
    st.spines, st.node, st.vp_size = {1: sp, 2: sp}, None, None
    st.worlds = lambda: {i: lk["world"] for i, lk in st.locks.items()}
    st.picks = SimpleNamespace(handle_list=lambda: picked)
    st.hdrag = st.cur = st.section_preview = None
    st.tilt_preview, st.tilt_signs, st.guide_shapes, st.guides_kept = 0.0, {}, {}, (None, {})
    st._section_guides(picked)                                   # read before the drag, as the first draw does
    st.section_preview = preview
    return st


def _half(st, pair):
    return st._section_guides([pair])[pair]["half"]


def test_a_drag_sizes_each_picked_handle_as_the_release_will_write_it():
    body, tip, drawn_tip = (1, 1), (1, 2), (2, 2)
    assert np.allclose(_half(_state([tip]), tip), (2.0, 0.5))
    f = 2.0                                                      # a tip: 0.5 + TIP_PER_X2 0.5 = 1, as wide as before it
    assert np.allclose(_half(_state([tip], ("width", f)), tip), (4.0, 0.5))
    assert np.allclose(_half(_state([tip], ("thick", f)), tip), (2.0, 1.0))
    st = _state([body, tip], ("width", f))                       # a tip picked with others is left out of the write
    assert np.allclose(_half(st, body), (8.0, 1.0)) and np.allclose(_half(st, tip), (2.0, 0.5))
    assert np.allclose(_half(_state([drawn_tip], ("width", f)), drawn_tip), (4.0, 0.5))      # a drawn lock's: x 2
    st = _state([tip], ("width", f))
    st.locks[1]["depth_min"] = 0.3                               # Minimum depth holds on the wider section
    assert np.allclose(_half(st, tip), (4.0, 1.2))
    root = (1, 0)                                                # but not on the root's own section, the root oval (t227)
    st = _state([root], ("width", f))
    st.locks[1]["depth_min"] = 0.3
    assert np.allclose(_half(st, root), (8.0, 1.0))


def test_the_grips_follow_the_drag_on_the_guide_and_a_press_does_not_jump():
    M, size = _camera(scale=20.0, size=(800.0, 600.0))
    for preview in (None, ("width", 1.5), ("thick", 1.5)):
        st = _state([(1, 1)], preview)
        st.vp_size = size
        g, grips = st._section_guides([(1, 1)])[(1, 1)], st._visible_grips(M)
        assert set(grips) == {(1, 1, w, s) for w in ("width", "thick") for s in (1, -1)}
        assert np.allclose(grips[(1, 1, "width", 1)], g["width"][1])
    st = _state([(1, 1)])
    st.vp_size = size
    s, _w, _z = pv.project([st._section_centre(1, 1), st._grips(M)[(1, 1, "width", 1)]], M)
    assert pv.section_factor(s[0], s[1], s[1]) == pytest.approx(1.0)
    assert pv.section_factor(s[0], s[1], s[0] + 1.5 * (s[1] - s[0])) == pytest.approx(1.5)
    st.tilt_preview, before = 0.5, st._grips(M)
    assert not np.allclose(st._grips(M)[(1, 1, "width", 1)], before[(1, 1, "width", 1)])     # a tilt drag turns them


def test_an_axis_seen_end_on_hides_its_grips():
    M, size = _camera(scale=20.0, size=(800.0, 600.0))
    side = np.zeros((4, 4))                                      # the same camera, looking along the width axis
    side[:, :] = M[[1, 0, 2, 3]]
    st = _state([(1, 1)])
    st.vp_size = None
    assert {g[2] for g in st._visible_grips(side)} == {"thick"}
