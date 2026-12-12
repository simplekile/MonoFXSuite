"""Hair shells (docs/plans/grooming_hair_shell_draw.md): `model.Shell` (schema 17: every shell a loft) and `shells.py`'s
D1 / D2 geometry (`SheetMesh` samples a migrated sheet, `CapMesh` draws the Cap tool's rings). The loft itself:
`test_grooming_loft.py`."""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from tools.fx.grooming import model, shells

LINE = [[-0.065, 1.61, 0.012], [0.0, 1.597, -0.006], [0.065, 1.61, 0.012]]
BOTTOM = [[-0.30, 1.06, -0.46], [0.0, 1.03, -0.54], [0.30, 1.06, -0.46]]
BEND = [[0.2, 2.0], [0.4, -6.0], [0.6, -11.0], [0.8, -3.5]]     # t184's outer sheet, cm
HEAD = (0.0, 1.62, 0.0)


def sheet(bend=BEND, bottom=BOTTOM, n=64):
    return shells.SheetMesh(LINE, bottom, bend, HEAD, n)


def dome(n=24, r=0.09, c=(0.0, 1.62, 0.0)):
    """A scalp stand-in: the top of a sphere, an open grid of triangles."""
    th = np.linspace(0, 1.1, n)
    ph = np.linspace(0, 2 * math.pi, 2 * n, endpoint=False)
    P = [np.array(c) + r * np.array([0.0, 1.0, 0.0])]
    for t in th[1:]:
        for p in ph:
            P.append(np.array(c) + r * np.array([math.sin(t) * math.cos(p), math.cos(t), math.sin(t) * math.sin(p)]))
    P = np.array(P)
    T, m = [], 2 * n
    for j in range(m):
        T.append([0, 1 + j, 1 + (j + 1) % m])
    for i in range(n - 2):
        a, b = 1 + i * m, 1 + (i + 1) * m
        for j in range(m):
            k = (j + 1) % m
            T += [[a + j, b + j, b + k], [a + j, b + k, a + k]]
    return P, np.array(T)


# ------------------------------------------------------------------------------------------------ curves
def test_natural_spline_goes_through_its_points_and_is_natural():
    xs, ys = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0], [0.0, 2.0, -6.0, -11.0, -3.5, 0.0]
    assert np.allclose(shells.natural_spline(xs, ys, xs), ys)
    scipy = pytest.importorskip("scipy.interpolate")
    t = np.linspace(0, 1, 101)
    assert np.allclose(shells.natural_spline(xs, ys, t), scipy.CubicSpline(xs, ys, bc_type="natural")(t), atol=1e-12)


def test_curve_goes_through_the_points_clicked():
    pts = shells.curve_through(LINE, np.array([0.0, 0.5, 1.0]))
    assert np.allclose(pts, LINE)


# ------------------------------------------------------------------------------------------------ sheet
def test_bend_is_zero_at_the_line_and_at_the_tip():
    sh = sheet()
    assert np.allclose(sh.G[:, 0], sh.flat[:, 0]) and np.allclose(sh.G[:, -1], sh.flat[:, -1])
    mid = sh.n // 2
    i = int(round(0.6 * (sh.n - 1)))
    push = np.dot(sh.G[mid, i] - sh.flat[mid, i], sh.flat_normal[mid, i]) * 100
    assert push == pytest.approx(-11.0, abs=0.3)          # the handle's value, cm, at its place


def test_normal_points_away_from_the_head():
    sh = sheet(bend=())
    assert np.einsum("ijk,ijk->", sh.N, sh.G - np.array(HEAD)) > 0


def test_a_3d_handle_moves_the_sheet_across():
    flat, side = sheet(bend=()), sheet(bend=[[0.5, [0.0, 5.0, 0.0]]])
    mid, i = flat.n // 2, (flat.n - 1) // 2
    d = side.G[mid, i] - flat.G[mid, i]
    across = flat.G[mid + 1, i] - flat.G[mid - 1, i]
    across /= np.linalg.norm(across)
    assert np.dot(d, across) * 100 == pytest.approx(5.0, abs=0.3)
    assert abs(np.dot(d, flat.flat_normal[mid, i])) * 100 < 0.3


def test_sheet_coordinates_round_trip_within_a_tenth_of_a_mm():
    sh = sheet()
    rng = np.random.default_rng(3)
    s, t, h = rng.uniform(0.05, 0.95, 200), rng.uniform(0.02, 0.95, 200), rng.uniform(-30, 50, 200)
    X = sh.point(s, t, h)
    s2, t2, h2, off = sh.coords(X)
    assert not off.any()
    assert np.linalg.norm(sh.point(s2, t2, h2) - X, axis=1).max() * 1000 < 0.1
    assert np.abs(h2 - h).max() < 0.1


def test_a_point_past_the_tip_is_off():
    sh = sheet(bend=())
    tip = sh.point([0.5], [1.0], [0.0])[0]
    down = sh.flat[sh.n // 2, -1] - sh.flat[sh.n // 2, -2]
    _, _, _, off = sh.coords([tip + down / np.linalg.norm(down) * 0.05])
    assert off[0]


def test_sheet_hit_then_coordinates():
    sh = sheet()
    for s, t, h in ((0.5, 0.5, 0.0), (0.3, 0.7, 20.0), (0.8, 0.25, -10.0)):
        p = sh.point([s], [t], [h])[0]
        n = sh.N[int(round(s * (sh.n - 1))), int(round(t * (sh.n - 1)))]
        got = sh.hit(p + n * 0.3, -n, h)
        assert got is not None
        s2, t2, h2, _ = sh.coords([got[0]])
        assert abs(h2[0] - h) < 0.1
        assert np.linalg.norm(got[0] - p) * 100 < 0.5        # the loft is triangulated: within 5 mm of the exact point


def test_sheet_is_fast_enough_to_drag():
    import time
    t0 = time.perf_counter()
    for _ in range(5):
        sheet()
    assert (time.perf_counter() - t0) / 5 < 0.05


# ------------------------------------------------------------------------------------------------ cap
def test_cap_heights_follow_the_profile():
    P, T = dome()
    crown = P[0]
    cap = shells.CapMesh(crown, [[0, 23], [6, 18], [12, 15]], P, T)
    r = np.linalg.norm(P - crown, axis=1) * 100
    assert np.allclose(cap.heights_mm(1.0), shells.profile_mm([[0, 23], [6, 18], [12, 15]], r))
    assert np.allclose(np.linalg.norm(cap.points(1.0) - P, axis=1) * 1000, cap.heights_mm(1.0))
    assert np.allclose(cap.heights_mm(0.5), cap.heights_mm(1.0) / 2)


def test_the_profile_is_smooth_through_its_keys_and_never_overshoots():
    keys = [[0, 23], [6, 42], [12, 15], [18, 41]]
    r = np.linspace(-1, 25, 2601)
    h = shells.profile_mm(keys, r)
    for k in keys:
        assert shells.profile_mm(keys, k[0]) == pytest.approx(k[1])
    assert h.min() >= 15 - 1e-9 and h.max() <= 42 + 1e-9              # no overshoot past the keys
    assert np.all(h[r <= 0] == 23) and np.all(h[r >= 18] == 41)          # flat before the crown key and past the last
    slope = np.diff(h) / np.diff(r)
    assert np.abs(np.diff(slope)).max() < 0.5                           # no kink at a key (linear: a jump of 8 mm/cm)


HELEN_SCALP = Path(__file__).parent / "fixtures" / "grooming" / "helen_scalp_t183.npz"   # IN_SCALP of t183's scene


def test_a_high_cap_on_helens_scalp_keeps_every_face_facing_out():
    """The user's angular cap (lead 105, 2026-12-12, key 2 at 42 mm): Helen's scalp has ~1,100 sliver triangles, and
    the cap pushed along its own vertex normals turned 72 faces over 0.001 cm2 inside out (644 of all)."""
    f = np.load(HELEN_SCALP)
    P, T = f["P"].astype(float), f["T"]
    cap = shells.CapMesh((0.0, 1.722, 0.055), [[0, 23], [6, 42], [12, 15], [18, 41]], P, T, centre=f["centre"])
    Q, TT = cap.points(1.0), cap.T
    n0 = np.cross(P[TT[:, 1]] - P[TT[:, 0]], P[TT[:, 2]] - P[TT[:, 0]])
    n1 = np.cross(Q[TT[:, 1]] - Q[TT[:, 0]], Q[TT[:, 2]] - Q[TT[:, 0]])
    real = np.linalg.norm(n0, axis=1) / 2 * 1e4 > 0.001
    assert ((n0 * n1).sum(1)[real] < 0).sum() == 0


def test_the_drawn_cap_is_cut_finer_than_the_scalp_and_lies_on_it():
    P, T = dome(n=8)
    cap = shells.CapMesh(P[0], [[0, 23], [3, 42], [6, 15]], P, T, centre=(0.0, 1.62, 0.0))
    Q, TT = cap.draw_mesh(1.0)
    assert len(TT) > 4 * len(T)
    e = np.linalg.norm(Q[TT[:, 1]] - Q[TT[:, 0]], axis=1) * 100
    assert e.max() < 2 * shells.CAP_DRAW_EDGE_CM
    tri, u, v, layer, off = cap.coords(Q[::7])
    assert np.allclose(layer, 1.0, atol=1e-3) and not off.any()


def test_cap_coordinates_round_trip_within_a_tenth_of_a_mm():
    P, T = dome()
    cap = shells.CapMesh(P[0], [[0, 23], [6, 18], [12, 15]], P, T)
    rng = np.random.default_rng(5)
    tri = rng.integers(0, len(T) - 200, 60)
    u, v = rng.uniform(0.05, 0.45, 60), rng.uniform(0.05, 0.45, 60)
    layer = rng.uniform(0.2, 1.5, 60)
    X = cap.point(tri, u, v, layer)
    t2, u2, v2, l2, off = cap.coords(X)
    assert not off.any()
    assert np.linalg.norm(cap.point(t2, u2, v2, l2) - X, axis=1).max() * 1000 < 0.1
    assert np.abs(l2 - layer).max() < 0.01


def test_cap_hit_lands_at_the_layer():
    P, T = dome()
    cap = shells.CapMesh(P[0], [[0, 20], [10, 20]], P, T)
    got = cap.hit((0.0, 2.0, 0.0), (0.0, -1.0, 0.0), 1.0)
    assert got is not None
    assert (got[0][1] - (1.62 + 0.09)) * 1000 == pytest.approx(20.0, abs=0.2)


def test_a_part_pinches_the_cap_and_fades_by_height():
    P, T = dome()
    part = {"points": [[-0.05, 1.71, 0.0], [0.05, 1.71, 0.0]], "width_cm": 2.0, "depth": 0.7, "fade_mm": 40.0}
    cap = shells.CapMesh(P[0], [[0, 20], [10, 20]], P, T, part)
    top = int(np.argmax(P[:, 1]))
    assert cap.heights_mm(1.0)[top] == pytest.approx(20 * (1 - 0.7 * 0.5), abs=0.5)     # half gone at 20 of 40 mm
    assert cap.heights_mm(2.0)[top] == pytest.approx(40.0, abs=0.5)                     # gone at 40 mm
    far = int(np.argmin(P[:, 1]))
    assert cap.heights_mm(1.0)[far] == pytest.approx(20.0)


def test_default_key_distances_are_shares_to_the_hairline():
    P, T = dome()
    cap = shells.CapMesh(P[0], [[0, 20]], P, T)
    d = cap.default_key_distances()
    assert d[0] == 0 and d[1] < d[2] < d[3]


# ------------------------------------------------------------------------------------------------ layers, ramp
def test_layer_steps():
    assert shells.step_layer("cap", 1.0, 1) == 1.25
    assert shells.step_layer("cap", 1.5, 3) == 1.5 and shells.step_layer("cap", 0.0, -1) == 0.0
    assert shells.step_layer("sheet", 0.0, 2) == 10.0 and shells.step_layer("sheet", 45.0, 3) == 50.0
    assert shells.step_layer("sheet", -25.0, -3) == -30.0


def test_root_ramp():
    assert shells.rise_cm(10.0) == 2.0 and shells.rise_cm(20.0) == 3.0
    r = shells.root_ramp(np.linspace(0, 4, 50), 2.0)
    assert r[0] == 0 and r[-1] == 1 and np.all(np.diff(r) >= 0)


# ------------------------------------------------------------------------------------------------ bindings
def test_a_binding_rebuilds_the_same_handles_when_nothing_changed():
    sh = sheet()
    handles = sh.point([0.4, 0.42, 0.45, 0.5], [0.05, 0.3, 0.6, 0.9], [5.0, 8.0, 10.0, 3.0])
    coords = shells.bind(sh, handles)
    assert np.linalg.norm(shells.rebuild(sheet(), coords) - handles, axis=1).max() * 1000 < 0.1
    P, T = dome()
    cap = shells.CapMesh(P[0], [[0, 23], [12, 15]], P, T)
    ch = cap.point([10, 40, 90], [0.2, 0.3, 0.1], [0.2, 0.1, 0.5], [0.5, 1.0, 1.2])
    cc = shells.bind(cap, ch)
    assert np.linalg.norm(shells.rebuild(cap, cc) - ch, axis=1).max() * 1000 < 0.1
    json.dumps(cc)                                            # stored in groom_data


def test_a_bound_lock_follows_a_corner_move():
    before = sheet(bend=())
    bottom = [list(p) for p in BOTTOM]
    bottom[2] = [bottom[2][0] + 0.03, bottom[2][1], bottom[2][2]]
    after = sheet(bend=(), bottom=bottom)
    handles = before.point([1.0, 1.0], [0.0, 1.0], [0.0, 0.0])
    moved = shells.rebuild(after, shells.bind(before, handles))
    assert np.linalg.norm(moved[0] - handles[0]) < 1e-9                 # the line stays
    assert np.linalg.norm(moved[1] - handles[1]) * 100 == pytest.approx(3.0, abs=0.05)


# ------------------------------------------------------------------------------------------------ the model
CAP_KEYS = [[0, 23], [6, 18], [12, 15], [18, 41]]
SIDES = [[-0.345, 1.0, -0.19], [0.0, 1.18, -0.41], [0.345, 1.0, -0.19]]
RING = [[0.05 * math.cos(a), 1.7, 0.05 * math.sin(a)] for a in np.linspace(0, 2 * math.pi, 8, endpoint=False)]


def _data_with_shells():
    d = model.GroomData()
    d.add_cap([0, 1.722, 0.055], CAP_KEYS, "Cap")
    back = d.add_sheet(LINE, BOTTOM, BEND, "Back centre")
    d.add_sheet(back.id, SIDES, name="Back sides")
    d.add_loft([RING, [[x, y - 0.05, z] for x, y, z in RING]], True, [0.0, 1.72, 0.0], name="Bun")
    return d


def test_schema_17_round_trips_the_shells():
    d = _data_with_shells()
    e = model.GroomData.from_json(d.to_json())
    assert e.schema == model.SCHEMA == 18
    assert [(s.id, s.name, s.kind, s.start, s.closed, s.seeded) for s in e.shells] == [
        (1, "Cap", "loft", "cap", True, True), (2, "Back centre", "loft", "sheet", False, True),
        (3, "Back sides", "loft", "sheet", False, True), (4, "Bun", "loft", "cap", True, False)]
    assert e.shell(1).crown == [0, 1.722, 0.055] and e.shell(1).keys == CAP_KEYS
    assert e.shell(3).seed["line"] == LINE                    # a sheet made from another's line copies its points
    assert e.shell(2).seed["bend"] == [[t, float(v)] for t, v in BEND]
    assert e.shell(4).apex == [0.0, 1.72, 0.0] and len(e.shell(4).sections) == 2
    assert e.shell_id_high == 4
    stored = json.loads(d.to_json())["shells"]
    assert "seed" not in stored[3] and "apex" not in stored[1]       # only when there is one


def test_schema_16_caps_and_sheets_become_seeded_lofts_and_bindings_go():
    raw = json.loads(model.GroomData().to_json())
    raw["schema"] = 16
    part = {"points": [[0, 1.73, 0.02], [0, 1.73, 0.1]], "width_cm": 1.5, "depth": 0.6, "fade_layer": 1.25}
    raw["shells"] = [{"id": 1, "name": "Cap 1", "kind": "cap", "crown": [0, 1.722, 0.055], "keys": CAP_KEYS,
                      "part": part, "mirror_of": None},
                     {"id": 2, "name": "Back", "kind": "sheet", "line": LINE, "bottom": BOTTOM, "bend": BEND},
                     {"id": 3, "name": "Sides", "kind": "sheet", "line": {"of": 2}, "bottom": SIDES, "bend": []},
                     {"id": 4, "name": "Odd", "kind": "blob"}]
    raw["shell_id_high"] = 4
    lk = json.loads(model.GroomData().to_json())
    raw["locks"] = [{"id": 1, "name": "a", "group": "g", "shell": {"id": 2, "coords": [[0.5, 0.2, 5.0]]}}]
    del lk
    e = model.GroomData.from_json(json.dumps(raw))
    assert e.schema == 18
    assert [(s.id, s.start, s.closed, s.seeded) for s in e.shells] == [(1, "cap", True, True),
                                                                       (2, "sheet", False, True),
                                                                       (3, "sheet", False, True)]
    cap = e.shell(1)
    assert cap.crown == [0, 1.722, 0.055] and cap.keys == CAP_KEYS and cap.is_seeded_cap
    assert cap.part == {"points": part["points"], "width_cm": 1.5, "depth": 0.6, "fade_mm": 0.0}
    assert e.shell(3).seed["line"] == LINE and e.shell(3).seed["bottom"] == SIDES
    assert e.lock(1).shell is None                            # a 16 binding is dropped, never guessed
    again = model.GroomData.from_json(e.to_json())
    assert [s.seed for s in again.shells] == [s.seed for s in e.shells]


def test_schema_15_opens_with_no_shells():
    raw = json.loads(model.GroomData().to_json())
    raw["schema"] = 15
    raw.pop("shells")
    raw.pop("shell_id_high")
    e = model.GroomData.from_json(json.dumps(raw))
    assert e.shells == [] and e.schema == 18 and json.loads(e.to_json())["schema"] == 18


def test_a_newer_schema_is_refused():
    raw = json.loads(model.GroomData().to_json())
    raw["schema"] = model.SCHEMA + 1
    with pytest.raises(ValueError):
        model.GroomData.from_json(json.dumps(raw))


def test_bad_shell_records_are_dropped():
    raw = json.loads(_data_with_shells().to_json())
    ring = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]
    raw["shells"] += [{"id": 9, "kind": "cap", "crown": [0, 1, 0], "keys": [[0, 1]]},            # a schema 16 record
                      {"id": 10, "kind": "loft", "closed": False, "sections": [ring[:3]]},        # one section
                      {"id": 11, "kind": "loft", "closed": True, "sections": [ring, ring[:3]]},   # M differs
                      {"id": 12, "kind": "loft", "closed": True, "sections": [ring, ring[:3] + [[0, float("nan"), 0]]]},
                      {"id": 13, "kind": "loft", "seed": {"crown": [0, 1, 0], "keys": []}},
                      {"id": 14, "kind": "loft", "closed": True, "sections": [[[0, 0, 0]] * 3, [[1, 1, 1]] * 3]},
                      {"id": 2, "kind": "loft", "closed": False, "sections": [ring[:3], ring[1:]]}]
    e = model.GroomData.from_json(json.dumps(raw))
    assert [s.id for s in e.shells] == [1, 2, 3, 4] and e.shell(2).seeded
    assert e.shell_id_high == 14                              # ids seen are never given again
    ok = {"id": 15, "kind": "loft", "closed": True, "apex": [0, 2, 0], "sections": [ring]}   # the apex counts
    raw["shells"].append(ok)
    assert model.GroomData.from_json(json.dumps(raw)).shell(15) is not None


def test_ids_are_never_reused():
    d = _data_with_shells()
    d.delete_shell(1)
    assert d.add_cap([0, 1.7, 0], [[0, 20]]).id == 5


def test_lock_binding_is_stored_only_when_set_and_deleting_a_shell_unbinds():
    d = _data_with_shells()
    d.locks.append(model.Lock(id=1, name="a", group="g"))
    d.locks.append(model.Lock(id=2, name="b", group="g"))
    d.bind_lock(1, 2, [[0.5, 0.2, 5.0]])
    out = json.loads(d.to_json())
    assert out["locks"][0]["shell"] == {"id": 2, "coords": [[0.5, 0.2, 5.0]]} and "shell" not in out["locks"][1]
    e = model.GroomData.from_json(d.to_json())
    assert e.shell_locks(2) == [1]
    assert e.delete_shell(2) == [1]
    assert e.lock(1).shell is None and e.shell(3).seed["line"] == LINE      # the other sheet keeps its points
    with pytest.raises(KeyError):
        e.bind_lock(2, 2, [])


def test_mirror_x():
    d = _data_with_shells()
    twin = d.mirror_shell(2)
    assert twin.mirror_of == 2 and twin.name == "Back centre mirror" and twin.start == "sheet"
    a = shells.build(d.shell(2), centre=HEAD)
    b = shells.build(twin, centre=HEAD)
    flipped = a.sections[:, ::-1] * np.array([-1.0, 1.0, 1.0])
    assert np.abs(b.sections - flipped).max() < 1e-9
    side = d.add_sheet(LINE, BOTTOM, [[0.5, [0.0, 4.0, 0.0]]])
    assert d.mirror_shell(side.id).seed["bend"] == [[0.5, [0.0, -4.0, 0.0]]]
    cap = d.mirror_shell(1)
    assert cap.crown == [-0.0, 1.722, 0.055] and cap.keys == d.shell(1).keys and cap.is_seeded_cap
    bun = d.mirror_shell(4)                                   # points: mirrored, column 0 stays at the back
    m = len(RING)
    for j in range(m):
        assert bun.sections[0][j] == [-RING[(m - j) % m][0], RING[(m - j) % m][1], RING[(m - j) % m][2]]
    assert bun.apex == [-0.0, 1.72, 0.0]
    row = d.add_loft([[[0.01, 0, 0], [0.02, 0, 0], [0.04, 0, 0]], [[0.01, -1, 0], [0.02, -1, 0], [0.04, -1, 0]]], False)
    assert d.mirror_shell(row.id).sections[0] == [[-0.04, 0, 0], [-0.02, 0, 0], [-0.01, 0, 0]]   # left to right


def test_duplicate_copies_points_and_seed():
    d = _data_with_shells()
    c = d.duplicate_shell(4)
    assert c.id == 5 and c.name == "Bun copy" and c.sections == d.shell(4).sections and c.mirror_of is None
    c.sections[0][0][0] = 9.0
    assert d.shell(4).sections[0][0][0] != 9.0                # a deep copy
    assert d.duplicate_shell(1).seed == d.shell(1).seed
