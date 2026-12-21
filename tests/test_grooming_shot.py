"""v0.4 W5, the pure part (docs/plans/grooming_v0_4.md 5.5, block "W5 logic"): the animated rig mesh matched back to
the locks, each ring's frame, the per-lock fallback and its lines. Synthetic tubes laid out as W2's rig mesh writes
them (point order, `groom_id`, face winding)."""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from tools.fx.grooming import config, logic, model, shot

R, S = config.RIG_RINGS, config.RIG_SIDES
N = logic.rig_points(R, S)                  # 194 at 24 x 8


# ---- synthetic rig meshes --------------------------------------------------------------------------------------------

def spine_of(slot: int, rings: int):
    """A bent spine with a twisting elliptic section: centres, width axes, depth axes, full widths, full depths."""
    t = np.linspace(0.0, 1.0, rings)
    c = np.stack([3.0 * slot + 2.0 * t * t, 10.0 - 8.0 * t, 0.5 * np.sin(2.0 * t)], 1)
    tan = np.gradient(c, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True)
    a = np.cross(np.tile([0.0, 0.0, 1.0], (rings, 1)), tan)
    a /= np.linalg.norm(a, axis=1, keepdims=True)
    b = np.cross(tan, a)
    tw = 1.2 * t
    a2 = np.cos(tw)[:, None] * a + np.sin(tw)[:, None] * b
    b2 = np.cross(tan, a2)
    return c, a2, b2, 1.6 - 0.8 * t, 0.6 - 0.3 * t


def tube(slot: int, rings: int = R, sides: int = S):
    """(points, per-point groom_id, faces) of one lock's tube, in W2's order and winding."""
    c, a, b, w, d = spine_of(slot, rings)
    th = 2 * math.pi * np.arange(sides) / sides
    P, G = [], []
    for r in range(rings):
        for s in range(sides):
            P.append(c[r] + a[r] * 0.5 * w[r] * math.cos(th[s]) + b[r] * 0.5 * d[r] * math.sin(th[s]))
            G.append(logic.groom_id_uv(slot, s / sides, logic.rig_ring_v(r, rings)))
    P += [c[0], c[-1]]
    G += [logic.groom_id_uv(slot, 0.5, 0.0), logic.groom_id_uv(slot, 0.5, 1.0)]
    F = []
    for r in range(rings - 1):
        for s in range(sides):
            s1 = (s + 1) % sides
            F.append([r * sides + s, (r + 1) * sides + s, (r + 1) * sides + s1, r * sides + s1])
    cp0, cp1, top = rings * sides, rings * sides + 1, (rings - 1) * sides
    for s in range(sides):
        F.append([cp0, s, (s + 1) % sides])
    for s in range(sides):
        F.append([cp1, top + (s + 1) % sides, top + s])
    return np.array(P), np.array(G, dtype=np.float32).astype(float), F


class Geo:
    """A mesh being edited by a test, as an anim department would."""

    def __init__(self, name, P, G, F):
        self.name, self.P, self.G, self.F = name, P.copy(), None if G is None else G.copy(), [list(f) for f in F]

    def mesh(self):
        return shot.AnimMesh(self.name, len(self.P), [len(f) for f in self.F], [i for f in self.F for i in f], self.G)

    def resort(self, seed=1):
        order = np.random.default_rng(seed).permutation(len(self.P))      # new -> old
        new_of = np.argsort(order)
        self.P = self.P[order]
        self.G = None if self.G is None else self.G[order]
        self.F = [[int(new_of[i]) for i in f] for f in self.F]
        return self

    def drop_points(self, drop):
        keep = [i for i in range(len(self.P)) if i not in set(drop)]
        new_of = {old: new for new, old in enumerate(keep)}
        self.P = self.P[keep]
        self.G = None if self.G is None else self.G[keep]
        self.F = [[new_of[i] for i in f if i in new_of] for f in self.F]
        self.F = [f for f in self.F if len(f) >= 3]
        return self


def lock_geo(slot, name=None, **kw):
    return Geo(name or f"hair_{slot:02d}", *tube(slot, **kw))


def join(name, geos):
    P = np.concatenate([g.P for g in geos])
    G = np.concatenate([g.G for g in geos])
    F, at = [], 0
    for g in geos:
        F += [[i + at for i in f] for f in g.F]
        at += len(g.P)
    return Geo(name, P, G, F)


def record(n=3, **gone):
    """Locks with ids 10, 11, ... on slots 0, 1, ..."""
    return model.RigRecord(version="v002", slot_high=n - 1, locks=[
        model.RigLock(lock_id=10 + i, slot=i, side="x", name=f"hair_{i:02d}", group="hair", joints=4)
        for i in range(n)])


def layout(n=3):
    return shot.shot_layout([10 + i for i in range(n)], record(n))


NAMES = {10: "hair_00", 11: "hair_01", 12: "hair_02"}


def points_of(geos):
    return np.concatenate([g.P for g in geos])


def run(geos, lay=None, table=None):
    return shot.match([g.mesh() for g in geos], lay if lay is not None else layout(), names=NAMES, table=table)


def assert_tube(m, geos, lock_id, expect):
    got = points_of(geos)[m.locks[lock_id].index]
    assert got == pytest.approx(expect, abs=1e-12)


def statuses(m):
    return {i: x.status for i, x in m.locks.items()}


ALL = {10: shot.MATCHED, 11: shot.MATCHED, 12: shot.MATCHED}


def clean():
    return [lock_geo(0), lock_geo(1), lock_geo(2)]


# ---- matching by groom_id ---------------------------------------------------------------------------------------------

def test_a_clean_mesh_matches_every_lock_in_the_rig_order():
    geos = clean()
    m = run(geos)
    assert statuses(m) == ALL and not m.extra and not m.refused and m.stray == 0
    for i, lid in enumerate((10, 11, 12)):
        assert len(m.locks[lid].index) == N
        assert_tube(m, geos, lid, tube(i)[0])


def test_resorted_points_still_match_point_for_point():
    geos = [lock_geo(i).resort(i + 3) for i in range(3)]
    m = run(geos)
    assert statuses(m) == ALL
    for i, lid in enumerate((10, 11, 12)):
        assert_tube(m, geos, lid, tube(i)[0])


def test_renamed_joined_and_reordered_meshes_still_match():
    geos = [join("body_hair", [lock_geo(2), lock_geo(0)]).resort(), lock_geo(1, name="Cube.001")]
    m = run(geos)
    assert statuses(m) == ALL
    for i, lid in enumerate((10, 11, 12)):
        assert_tube(m, geos, lid, tube(i)[0])


def test_a_triangulated_mesh_still_matches():
    geos = clean()
    geos[0].F = [t for f in geos[0].F for t in ([[f[0], f[1], f[2]], [f[0], f[2], f[3]]] if len(f) == 4 else [f])]
    assert statuses(run(geos)) == ALL


def test_a_missing_lock_is_reported_and_the_others_are_untouched():
    geos = [lock_geo(0), lock_geo(2)]
    m = run(geos)
    assert statuses(m) == {10: shot.MATCHED, 11: shot.MISSING, 12: shot.MATCHED}
    assert m.locks[11].index is None
    assert "no tube" in m.locks[11].why
    assert_tube(m, geos, 12, tube(2)[0])


def test_an_extra_tube_is_reported_and_matches_nobody():
    geos = clean() + [lock_geo(7)]
    m = run(geos)
    assert statuses(m) == ALL
    assert [(e.slot, e.points) for e in m.extra] == [(7, N)]
    assert m.counts() == {"matched": 3, "missing": 0, "extra": 1, "wrong_grid": 0, "other": 0}


def test_a_tube_with_another_ring_count_is_wrong_r_x_s():
    geos = [lock_geo(0), lock_geo(1, rings=16), lock_geo(2)]
    m = run(geos)
    assert statuses(m) == {10: shot.MATCHED, 11: shot.WRONG_GRID, 12: shot.MATCHED}
    assert "16 x 8" in m.locks[11].why and "24 x 8" in m.locks[11].why
    assert m.locks[11].index is None


def test_fewer_sides_on_the_same_grid_are_wrong_r_x_s_too():
    m = run([lock_geo(0), lock_geo(1, sides=4), lock_geo(2)])
    assert m.locks[11].status == shot.WRONG_GRID and "24 x 4" in m.locks[11].why


def test_two_points_removed_is_a_changed_point_count():
    geos = clean()
    geos[1].drop_points([33, 77])
    m = run(geos)
    assert m.locks[11].status == shot.WRONG_GRID
    assert f"point count {N} -> {N - 2}" in m.locks[11].why
    assert m.locks[10].status == m.locks[12].status == shot.MATCHED


def test_a_lock_copied_with_its_uvs_is_two_tubes_on_one_cell():
    geos = clean() + [lock_geo(1, name="hair_01.001")]
    m = run(geos)
    assert statuses(m) == {10: shot.MATCHED, 11: shot.DUPLICATE, 12: shot.MATCHED}
    assert "two tubes on one cell" in m.locks[11].why and m.locks[11].index is None


def test_uvs_moved_off_the_grid_are_refused():
    geos = clean()
    geos[1].G = geos[1].G + np.array([0.004, 0.0])      # inside the cell, between two sides
    m = run(geos)
    assert m.locks[11].status == shot.WRONG_GRID and m.locks[11].index is None


def test_mirrored_uvs_are_refused_by_the_faces():
    geos = clean()
    G = []
    for u, v in geos[1].G:
        _slot, cu, cv = logic.groom_id_cell(u, v)
        G.append(logic.groom_id_uv(1, (1.0 - cu) % 1.0 if 0.01 < cv < 0.99 else cu, cv))
    geos[1].G = np.array(G)
    m = run(geos)
    assert statuses(m) == {10: shot.MATCHED, 11: shot.BAD_TOPOLOGY, 12: shot.MATCHED}


def test_a_side_face_wound_the_other_way_is_refused():
    geos = clean()
    geos[1].F[10] = geos[1].F[10][::-1]
    m = run(geos)
    assert statuses(m) == {10: shot.MATCHED, 11: shot.BAD_TOPOLOGY, 12: shot.MATCHED}


def test_two_points_with_swapped_uvs_are_refused_by_the_faces():
    geos = clean()
    geos[1].G[[40, 90]] = geos[1].G[[90, 40]]
    m = run(geos)
    assert m.locks[11].status == shot.BAD_TOPOLOGY and "faces" in m.locks[11].why


def test_a_face_joining_two_locks_refuses_both():
    g = join("both", [lock_geo(0), lock_geo(1)])
    g.F.append([0, 1, N])
    m = run([g, lock_geo(2)])
    assert statuses(m) == {10: shot.BAD_TOPOLOGY, 11: shot.BAD_TOPOLOGY, 12: shot.MATCHED}


def test_a_mesh_without_faces_cannot_be_checked_and_is_refused():
    geos = clean()
    geos[1].F = []
    assert run(geos).locks[11].status == shot.BAD_TOPOLOGY


def test_a_body_joined_in_is_counted_as_points_outside_every_cell():
    body = Geo("body", np.zeros((5, 3)), np.array([[0.0, 0.0]] * 3 + [[np.nan, np.nan]] * 2), [[0, 1, 2], [2, 3, 4]])
    geos = [join("a", [lock_geo(0), body]), lock_geo(1), lock_geo(2)]
    m = run(geos)
    assert statuses(m) == ALL and m.stray == 5
    assert_tube(m, geos, 10, tube(0)[0])


def test_the_shot_never_matches_on_a_provisional_slot():
    """A lock made after the rig publish has no frozen cell: a tube on the next slot is not its tube."""
    lay = shot.shot_layout([10, 11, 12, 99], record(3))
    assert 99 not in lay.slots and lay.unpublished == (99,)
    m = shot.match([g.mesh() for g in clean() + [lock_geo(3)]], lay, names={**NAMES, 99: "new_lock"})
    assert m.locks[99].status == shot.NOT_PUBLISHED and m.locks[99].index is None
    assert [e.slot for e in m.extra] == [3]


def test_without_a_rig_record_nothing_is_matched():
    lay = shot.shot_layout([10, 11], None)
    m = shot.match([g.mesh() for g in clean()], lay, names=NAMES)
    assert set(statuses(m).values()) == {shot.NOT_PUBLISHED}


def test_a_gone_lock_still_in_the_anim_is_an_extra_tube_with_its_name():
    lay = shot.shot_layout([10, 12], record(3))
    m = shot.match([g.mesh() for g in clean()], lay, names=NAMES)
    assert [(e.slot, e.name) for e in m.extra] == [(1, "hair_01")]


# ---- per-point groom_id from the vertex map ---------------------------------------------------------------------------

def vertex_gid(slot, rings=R, sides=S):
    """The vertex `groom_id` as W2 writes it: the corners of the last side's faces hold u 1 on side 0."""
    _P, _G, F = tube(slot, rings, sides)
    out = []
    for f in F:
        for i in f:
            if i >= rings * sides:
                out.append(logic.groom_id_uv(slot, 0.5, float(i - rings * sides)))
                continue
            r, s = divmod(i, sides)
            seam = s == 0 and any(j % sides == sides - 1 for j in f if j < rings * sides)
            out.append(logic.groom_id_uv(slot, 1.0 if seam else s / sides, logic.rig_ring_v(r, rings)))
    return np.array(out), [i for f in F for i in f]


def test_per_point_gid_folds_the_seam():
    uv, idx = vertex_gid(5)
    got = shot.per_point_gid(uv, idx, N)
    assert got == pytest.approx(tube(5)[1], abs=1e-7)


def test_per_point_gid_leaves_a_point_whose_corners_disagree_without_one():
    uv, idx = vertex_gid(0)
    uv[idx.index(20)] = logic.groom_id_uv(0, 0.5, 0.5)
    got = shot.per_point_gid(uv, idx, N + 1)
    assert np.isnan(got[20]).all() and np.isnan(got[N]).all()       # and a point on no face has none
    assert np.isfinite(got[21]).all()


# ---- the point-order table (P5's fallback, S-ORDER (b')) --------------------------------------------------------------

def points_only(geos):
    return [Geo(g.name, g.P, None, g.F) for g in geos]


def table():
    """Made on the rig publish, through JSON as rig_map.json keeps it."""
    return json.loads(json.dumps(shot.point_table([g.mesh() for g in clean()], layout())))


def test_a_points_only_cache_matches_through_the_table():
    geos = points_only(clean())
    m = run(geos, table=table())
    assert statuses(m) == ALL and {x.by for x in m.locks.values()} == {"table"}
    for i, lid in enumerate((10, 11, 12)):
        assert_tube(m, geos, lid, tube(i)[0])


def test_a_resorted_points_only_mesh_is_refused_never_matched():
    geos = points_only(clean())
    geos[1].resort()
    m = run(geos, table=table())
    assert statuses(m) == {10: shot.MATCHED, 11: shot.REFUSED, 12: shot.MATCHED}
    assert "topology differs" in m.locks[11].why and m.locks[11].index is None
    assert m.refused and m.refused[0][0] == "hair_01"


def test_a_points_only_mesh_with_another_count_is_refused():
    geos = points_only(clean())
    geos[1].drop_points([33, 77])
    m = run(geos, table=table())
    assert m.locks[11].status == shot.REFUSED and f"point count {N} -> {N - 2}" in m.locks[11].why


def test_a_renamed_points_only_mesh_is_not_in_the_table():
    geos = points_only(clean())
    geos[1].name = "Hair.001"
    m = run(geos, table=table())
    assert m.locks[11].status == shot.MISSING
    assert m.refused == [("Hair.001", "not in the point-order table")]


def test_a_broken_table_entry_refuses_its_mesh():
    t = table()
    t["hair_01"]["local"] = t["hair_01"]["local"][:-1]
    m = run(points_only(clean()), table=t)
    assert "hair_01" in [name for name, _why in m.refused]
    assert m.locks[11].status != shot.MATCHED


def test_groom_id_wins_over_the_table():
    geos = clean()
    geos[1].resort()
    m = run(geos, table=table())
    assert statuses(m) == ALL and m.locks[11].by == "groom_id"


# ---- ring frames ------------------------------------------------------------------------------------------------------

def test_ring_frames_give_the_spine_and_the_section_of_each_ring():
    geos = clean()
    m = run(geos)
    f = shot.ring_frames(points_of(geos), m.locks[11])
    c, a, b, w, d = spine_of(1, R)
    assert f.ok.all()
    assert f.centre == pytest.approx(c, abs=1e-9)
    assert f.width_axis == pytest.approx(a, abs=1e-9)
    assert f.depth_axis == pytest.approx(b, abs=1e-9)
    assert f.normal == pytest.approx(np.cross(a, b), abs=1e-9)
    assert f.width == pytest.approx(w, abs=1e-9)
    assert f.depth == pytest.approx(d, abs=1e-9)


def rigid(P):
    a = 0.7
    Rm = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.0]])
    return P @ Rm.T + np.array([5.0, -2.0, 9.0]), Rm


def test_a_moved_tube_gives_the_moved_frames():
    P = tube(0)[0]
    f0 = shot.frames_of(P[:R * S].reshape(R, S, 3))
    Q, Rm = rigid(P)
    f1 = shot.frames_of(Q[:R * S].reshape(R, S, 3))
    assert f1.width_axis == pytest.approx(f0.width_axis @ Rm.T, abs=1e-9)
    assert f1.width == pytest.approx(f0.width, abs=1e-9) and f1.depth == pytest.approx(f0.depth, abs=1e-9)


def test_side_0_and_side_s_over_4_give_the_axes_of_an_off_centre_reshaped_ring():
    """A section shape reaches differently on its four sides; sides 0, S/2 and S/4, 3S/4 still lie on the axes."""
    th = 2 * math.pi * np.arange(S) / S
    rad = np.array([2.0, 1.4, 0.9, 0.5, 1.0, 0.7, 0.3, 1.3])
    ring = np.stack([0.4 + rad * np.cos(th), -0.2 + rad * np.sin(th), np.zeros(S)], 1)
    f = shot.frames_of(ring[None])
    assert f.width_axis[0] == pytest.approx([1, 0, 0], abs=1e-9)
    assert f.depth_axis[0] == pytest.approx([0, 1, 0], abs=1e-9)
    assert f.width[0] == pytest.approx(np.ptp(ring[:, 0])) and f.depth[0] == pytest.approx(np.ptp(ring[:, 1]))


def test_the_normal_is_the_centre_lines_tangent_not_a_tilted_rings_own_plane():
    """t197: a ring's own plane wobbles where its points deform near the scalp; the root zone turns with the root
    ring's frame, so the frame's normal comes from the centre line (S-ROOT's frame), the width axis made square to it."""
    th = 2 * math.pi * np.arange(S) / S
    rings = []
    for r in range(4):
        tilt = 0.3 if r == 0 else 0.0                    # the root ring tilted about the width axis
        ring = np.stack([np.cos(th), 0.5 * np.sin(th) * math.cos(tilt), 0.5 * np.sin(th) * math.sin(tilt) + r], 1)
        rings.append(ring)
    f = shot.frames_of(np.array(rings))
    assert f.normal[0] == pytest.approx([0, 0, 1], abs=1e-9)
    assert f.width_axis[0] == pytest.approx([1, 0, 0], abs=1e-9)
    assert f.depth_axis[0] == pytest.approx([0, 1, 0], abs=1e-9)
    assert f.ok.all()


def test_six_sides_still_give_the_axes():
    th = 2 * math.pi * np.arange(6) / 6
    ring = np.stack([np.cos(th), 0.25 * np.sin(th), np.zeros(6)], 1)
    f = shot.frames_of(ring[None])
    assert f.width_axis[0] == pytest.approx([1, 0, 0], abs=1e-9)
    assert f.depth_axis[0] == pytest.approx([0, 1, 0], abs=1e-9)


def test_a_collapsed_ring_takes_its_neighbours_axes_and_is_marked():
    rings = tube(0)[0][:R * S].reshape(R, S, 3).copy()
    rings[5] = rings[5].mean(0)
    f = shot.frames_of(rings)
    assert not f.ok[5] and f.ok.sum() == R - 1
    assert np.isfinite(f.width_axis).all() and f.width[5] == pytest.approx(0)
    assert f.width_axis[5] == pytest.approx(f.width_axis[4])


# ---- a frame of the shot: fallback per lock ---------------------------------------------------------------------------

def rest_frames(m, geos):
    return {i: shot.ring_frames(points_of(geos), x) for i, x in m.locks.items() if x.status == shot.MATCHED}


def test_a_frame_gives_frames_for_matched_locks_and_rest_for_the_others():
    geos = [lock_geo(0), lock_geo(2)]
    m = run(geos)
    f = shot.solve_frame(m, points_of(geos))
    assert f.paths == {10: shot.PATH_RIG, 11: shot.PATH_REST, 12: shot.PATH_RIG}
    assert sorted(f.frames) == [10, 12] and not f.lines


def test_a_non_finite_point_sends_only_that_lock_to_rest_for_that_frame():
    geos = clean()
    m = run(geos)
    P = points_of(geos)
    P[N + 3] = np.nan
    f = shot.solve_frame(m, P)
    assert f.paths == {10: shot.PATH_RIG, 11: shot.PATH_REST, 12: shot.PATH_RIG}
    assert f.lines == ["hair_01: a point of its tube is not a number at this frame"]
    assert np.isfinite(f.frames[10].centre).all() and 11 not in f.frames


def test_a_tube_scaled_to_nothing_stays_at_rest():
    geos = clean()
    geos[1].P = np.tile(geos[1].P.mean(0), (N, 1))
    m = run(geos)
    f = shot.solve_frame(m, points_of(geos))
    assert f.paths[11] == shot.PATH_REST and "no size" in f.lines[0]


def test_a_mesh_at_scale_0_01_matches_by_uv_but_is_refused_for_its_size():
    geos = clean()
    rest = rest_frames(run(geos), geos)
    small = clean()
    for g in small:
        g.P = g.P * 0.01
    m = run(small)
    assert statuses(m) == ALL                                       # the UVs do not know the units
    f = shot.solve_frame(m, points_of(small), rest=rest)
    assert f.scale == pytest.approx(0.01, rel=1e-6)
    assert set(f.paths.values()) == {shot.PATH_REST} and not f.frames
    assert len(f.lines) == 1 and "0.01" in f.lines[0] and "units" in f.lines[0]


def test_a_character_scaled_in_the_shot_is_not_a_units_mistake():
    geos = clean()
    rest = rest_frames(run(geos), geos)
    big = clean()
    for g in big:
        g.P = g.P * 3.0
    f = shot.solve_frame(run(big), points_of(big), rest=rest)
    assert f.scale == pytest.approx(3.0) and set(f.paths.values()) == {shot.PATH_RIG} and not f.lines


def test_points_of_another_count_than_the_match_are_refused():
    geos = clean()
    m = run(geos)
    f = shot.solve_frame(m, points_of(geos)[:-1])
    assert set(f.paths.values()) == {shot.PATH_REST} and "match again" in f.lines[0]


# ---- which path input 2 takes -----------------------------------------------------------------------------------------

def test_input_2_is_read_as_a_rig_mesh_or_as_the_modelled_pieces():
    assert shot.is_rig_input([g.mesh() for g in clean()])
    assert shot.is_rig_input([g.mesh() for g in points_only(clean())], table())
    modelled = Geo("pieces", np.zeros((4, 3)), None, [[0, 1, 2, 3]])
    assert not shot.is_rig_input([modelled.mesh()], table())
    stray = Geo("pieces", np.zeros((4, 3)), np.zeros((4, 2)), [[0, 1, 2, 3]])
    assert not shot.is_rig_input([stray.mesh()])


# ---- report lines -----------------------------------------------------------------------------------------------------

def test_a_clean_match_says_nothing():
    assert shot.report(run(clean())) == ("", [])


def test_report_lines_name_each_lock_at_rest_and_why():
    geos = [lock_geo(0), lock_geo(1).drop_points([33, 77]), lock_geo(7)]
    headline, lines = shot.report(run(geos))
    assert headline.startswith("2 of 3 locks at rest: hair_01 point count 194 -> 192, and 1 more")
    assert "1 tube with no lock" in headline
    assert lines[0] == "hair_01: point count 194 -> 192"
    assert lines[1] == "hair_02: no tube in the animated mesh"
    assert lines[2] == "slot 7: 194 points in a cell no lock holds"
    assert "·" not in headline + " ".join(lines)


def test_report_counts_refused_meshes_and_points_outside_the_cells():
    geos = points_only(clean())
    geos[1].name = "Hair.001"
    headline, lines = shot.report(run(geos, table=table()))
    assert "1 mesh not read" in headline
    assert "Hair.001: not in the point-order table" in lines


# ---- the root on the scalp (plan 5.5; zones by lock kind, P7) ------------------------------------------------------------

def test_the_root_ring_is_where_the_scalp_blend_starts():
    geos = clean()
    f = shot.ring_frames(points_of(geos), run(geos).locks[10])
    c, a, b = shot.root_ring(f)
    assert c == pytest.approx(f.centre[0]) and a == pytest.approx(f.width_axis[0]) and b == pytest.approx(f.depth_axis[0])


def test_root_zone_is_the_scalp_then_blends_into_the_tube():
    s = np.array([0.0, 1.5, 2.25, 3.0, 10.0])
    tube_p, scalp_p = np.ones((5, 3)), np.zeros((5, 3))
    got = shot.root_on_scalp(tube_p, scalp_p, s, 1.5, 1.5)
    assert got[:, 0] == pytest.approx([0.0, 0.0, 0.5, 1.0, 1.0])


def test_a_bad_scalp_frame_leaves_the_root_on_the_tube_and_says_so():
    tube_p = np.ones((2, 3))
    assert shot.root_on_scalp(tube_p, None, np.array([0.0, 5.0]), 3.0, 9.0) == pytest.approx(tube_p)
    good = np.zeros((100, 3))
    assert shot.scalp_line(good, 100) == ""
    assert "100 -> 99" in shot.scalp_line(good[:-1], 100)
    bad = good.copy()
    bad[4, 1] = np.inf
    assert "1 point" in shot.scalp_line(bad, 100)
    assert "not wired" in shot.scalp_line(None, 100)


def test_lock_kind_reads_the_group_first_then_the_name():
    assert shot.lock_kind("hair_bang_20") == shot.KIND_BANG
    assert shot.lock_kind("hair_back_03") == shot.KIND_BACK
    assert shot.lock_kind("hair_base_03") == shot.KIND_BASE
    assert shot.lock_kind("lock_7", "Fringe left") == shot.KIND_BANG
    assert shot.lock_kind("hair_bang_02", "Back") == shot.KIND_BACK      # the group decides
    assert shot.lock_kind("lock_7", "Crown") == shot.KIND_BASE
    assert shot.lock_kind("feedback_1") == shot.KIND_BASE                # a word starting with it, not inside it


def test_root_zone_by_kind_is_the_users_p7_pick():
    assert shot.root_zone(shot.KIND_BACK, 20.0) == pytest.approx((2.0, 2.0))
    assert shot.root_zone(shot.KIND_BASE, 8.0) == pytest.approx((0.8, 0.8))
    assert shot.root_zone(shot.KIND_BANG, 20.0) == pytest.approx((3.0, 9.0))
    assert shot.zone_text(shot.KIND_BACK) == "10 % of the strand blended over 10 %"
    assert shot.zone_text(shot.KIND_BANG) == "3 / 9 cm"


def test_the_bangs_zone_is_said_provisional_per_lock():
    kinds = {21: ("hair_bang_01", shot.KIND_BANG), 1: ("hair_back_01", shot.KIND_BACK),
             22: ("hair_bang_02", shot.KIND_BANG)}
    lines = shot.zone_lines(kinds)
    assert lines == ["hair_bang_01: bang, root zone 3 / 9 cm (provisional until a real bang anim)",
                     "hair_bang_02: bang, root zone 3 / 9 cm (provisional until a real bang anim)"]


def test_shot_lines_keep_the_panel_quiet_when_every_lock_follows():
    geos = clean()
    m = run(geos)
    f = shot.solve_frame(m, points_of(geos))
    kinds = {i: (x.name, shot.KIND_BANG) for i, x in m.locks.items()}
    line, info = shot.shot_lines(m, kinds, f)
    assert line == "" and len(info) == len(m.locks) and all("provisional" in x for x in info)
    line, info = shot.shot_lines(m, {}, f, scalp="animated scalp point count 10 -> 9: roots follow the tube at this "
                                                    "frame")
    assert line.startswith("animated scalp point count") and info == [line]
