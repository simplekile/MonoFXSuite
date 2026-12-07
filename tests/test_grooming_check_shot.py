"""grooming-check's v0.4 shot metrics (qc_metrics.py; plan grooming_v0_4.md section 7, items 8, 9, 10, 14), on a
synthetic shot: a flat scalp, two tubes rising from it, strands inside them. All lengths in cm. A control (the whole
head moved rigidly) passes every check; each planted fault fails the check that is about it."""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / ".claude" / "skills" / "grooming-check" / "scripts" / "qc_metrics.py"
RINGS, SIDES = 12, 8


@pytest.fixture(scope="module")
def qc():
    spec = importlib.util.spec_from_file_location("qc_metrics_shot_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- the synthetic shot ----------------------------------------------------------------------------------------------
def _scalp():
    """A flat 20 x 20 cm scalp at y = 0, as polygons (counts, vertex points)."""
    xs = np.linspace(-10, 10, 11)
    P = np.array([(x, 0.0, z) for z in xs for x in xs])
    quads = [(j * 11 + i, j * 11 + i + 1, (j + 1) * 11 + i + 1, (j + 1) * 11 + i) for j in range(10) for i in range(10)]
    return P, np.full(len(quads), 4), np.array(quads).ravel()


def _line(x0, n):
    """A lock's centre line: up 8 cm from (x0, 0, 0), leaning in z."""
    t = np.linspace(0, 1, n)
    return np.stack([np.full(n, x0), 8 * t, 2 * t ** 2], 1)


def _tube(x0):
    """Rig-mesh points of one lock, ring by ring (RINGS x SIDES), radius 0.5."""
    c = _line(x0, RINGS)
    a = np.linspace(0, 2 * math.pi, SIDES, endpoint=False)
    ring = np.stack([0.5 * np.cos(a), np.zeros(SIDES), 0.5 * np.sin(a)], 1)
    return (c[:, None, :] + ring[None]).reshape(-1, 3)


def _tube_faces(first):
    quads = []
    for r in range(RINGS - 1):
        for s in range(SIDES):
            a, b = first + r * SIDES + s, first + r * SIDES + (s + 1) % SIDES
            quads.append((a, b, b + SIDES, a + SIDES))
    return quads


def _hair(x0):
    """{strand id: points} of one lock: 6 strands of 21 points inside its tube, roots on the scalp."""
    out = {}
    for k in range(6):
        a = 2 * math.pi * k / 6
        out[k] = _line(x0, 21) + np.array([0.3 * math.cos(a), 0.0, 0.3 * math.sin(a)])
    return out


class Shot:
    """Rest groom plus frames; `move` = what a frame does to every point of the head, hair and tubes alike."""

    def __init__(self, frames=(0, 1, 2, 3), step=(0.2, 0.0, 0.0)):
        self.locks = {1: -3.0, 2: 3.0}
        self.rest_hair = {lid: _hair(x) for lid, x in self.locks.items()}
        self.rest_tube = {lid: _tube(x) for lid, x in self.locks.items()}
        self.scalp, self.counts, self.verts = _scalp()
        self.frames = list(frames)
        move = {f: np.asarray(step, float) * f for f in self.frames}
        self.hair = {f: {lid: {s: P + move[f] for s, P in d.items()} for lid, d in self.rest_hair.items()}
                     for f in self.frames}
        self.tube = {f: {lid: P + move[f] for lid, P in self.rest_tube.items()} for f in self.frames}
        self.scalp_at = {f: self.scalp + move[f] for f in self.frames}

    def mesh(self, qc, tubes):
        P = np.concatenate([tubes[lid] for lid in self.locks])
        quads = []
        for k in range(len(self.locks)):
            quads += _tube_faces(k * RINGS * SIDES)
        tris = qc.triangulate(np.full(len(quads), 4), np.array(quads).ravel())
        return P, tris, np.repeat(list(self.locks), 2 * (RINGS - 1) * SIDES)

    def measure(self, qc):
        """(lock-frame rows, frame-to-frame rows) as the acceptance builds them."""
        rows, steps = [], []
        for f in self.frames:
            tris = qc.triangulate(self.counts, self.verts)
            for lid in self.locks:
                roots = np.array([P[0] for _s, P in sorted(self.hair[f][lid].items())])
                rows.append(qc.shot_lock_frame(
                    lid, f, self.rest_hair[lid], self.hair[f][lid],
                    qc.ring_centres(self.rest_tube[lid], RINGS, SIDES), qc.ring_centres(self.tube[f][lid], RINGS, SIDES),
                    qc.mesh_distance(roots, self.scalp_at[f], tris)))
        for a, b in qc.consecutive_pairs(self.frames):
            for lid in self.locks:
                steps.append(qc.shot_step(lid, b, self.hair[a][lid], self.hair[b][lid], self.tube[a][lid],
                                          self.tube[b][lid]))
        return rows, steps

    def judged(self, qc, **kw):
        rows, steps = self.measure(qc)
        return {c["check"]: c for c in qc.judge_shot(rows, steps, **kw)}

    def tube_check(self, qc, f=3):
        def pts(hair):
            P, lid_of = [], []
            for lid in self.locks:
                for _s, S in sorted(hair[lid].items()):
                    P.append(S)
                    lid_of += [lid] * len(S)
            return np.concatenate(P), np.array(lid_of)
        P0, lk = pts(self.rest_hair)
        P1, _ = pts(self.hair[f])
        M0, tris, tri_lock = self.mesh(qc, self.rest_tube)
        M1, _, _ = self.mesh(qc, self.tube[f])
        return qc.judge_tube(P0, M0, P1, M1, tris, lk, tri_lock)


# ---- the surface distance --------------------------------------------------------------------------------------------
def test_mesh_distance_is_to_the_surface_not_to_the_points(qc):
    P = np.array([(0, 0, 0), (10, 0, 0), (0, 0, 10)], float)
    d = qc.mesh_distance(np.array([(2, 3, 2), (-4, 0, 0), (5, 0, -2), (20, 0, 0)], float), P, np.array([(0, 1, 2)]))
    assert d == pytest.approx([3.0, 4.0, 2.0, 10.0])


def test_mesh_distance_pruning_matches_brute_force(qc):
    rng = np.random.default_rng(5)
    P = rng.uniform(-5, 5, (200, 3))
    tris = rng.integers(0, 200, (300, 3))
    X = rng.uniform(-8, 8, (700, 3))
    brute = np.min([qc.mesh_distance(X, P, t[None]) for t in tris], axis=0)
    assert qc.mesh_distance(X, P, tris) == pytest.approx(brute)


def test_mesh_distance_of_a_non_finite_point_is_infinite(qc):
    P = np.array([(0, 0, 0), (1, 0, 0), (0, 0, 1)], float)
    d = qc.mesh_distance(np.array([(0, 1, 0), (np.nan, 0, 0)]), P, np.array([(0, 1, 2)]))
    assert d[0] == pytest.approx(1.0) and np.isinf(d[1])


def test_triangulate_fans_every_polygon(qc):
    assert qc.triangulate(np.array([4, 3]), np.array([0, 1, 2, 3, 4, 5, 6])).tolist() == \
        [[0, 1, 2], [0, 2, 3], [4, 5, 6]]


# ---- the numbers -----------------------------------------------------------------------------------------------------
def test_root_gap_per_lock(qc):
    g = qc.root_gap(np.array([0.0] * 19 + [0.5] + [0.01, 0.01]), np.array([1] * 20 + [2, 2]))
    assert g[1]["max_cm"] == 0.5 and g[1]["p95_cm"] == pytest.approx(0.025) and g[1]["roots"] == 20
    assert g[2] == {"p95_cm": pytest.approx(0.01), "max_cm": pytest.approx(0.01), "roots": 2}


def test_stretch_is_of_the_first_35_percent_only(qc):
    rest = np.stack([np.arange(11.0), np.zeros(11), np.zeros(11)], 1)       # 10 cm, 1 cm segments
    root = rest.copy()
    root[1:] += (1.0, 0, 0)                                                 # the first segment twice as long
    assert qc.stretch_first(rest, root) == pytest.approx(4 / 3)             # 3 segments end within 3.5 cm
    tip = rest.copy()
    tip[8:] += (5.0, 0, 0)
    assert qc.stretch_first(rest, tip) == pytest.approx(1.0)


def test_stretch_of_a_short_strand_reads_at_least_its_first_segment(qc):
    rest = np.array([(0, 0, 0), (1, 0, 0), (2, 0, 0)], float)
    now = np.array([(0, 0, 0), (2, 0, 0), (3, 0, 0)], float)
    assert qc.stretch_first(rest, now) == pytest.approx(2.0)


def test_joint_turn_is_over_rest_and_in_the_root_half(qc):
    rest = np.stack([np.arange(10.0), np.zeros(10), np.zeros(10)], 1)
    a = math.radians(40)

    def bent(at):
        P = rest.copy()
        for i in range(at + 1, 10):
            P[i] = P[at] + (i - at) * np.array([math.cos(a), math.sin(a), 0])
        return P
    assert qc.joint_turn(rest, bent(2)) == pytest.approx(40.0)
    assert qc.joint_turn(rest, bent(7)) == pytest.approx(0.0, abs=1e-6)
    assert qc.joint_turn(bent(2), bent(2)) == pytest.approx(0.0, abs=1e-6)


def test_frame_step_is_hair_over_tube(qc):
    hair = {0: np.zeros((3, 3))}
    tube = np.zeros((4, 3))
    row = qc.shot_step(1, 5, hair, {0: np.full((3, 3), 0.0) + (0.3, 0, 0)}, tube, tube + (0.2, 0, 0))
    assert row["ratio"] == pytest.approx(1.5) and row["hair_max_cm"] == pytest.approx(0.3)


def test_a_playbar_with_a_gap_is_refused(qc):
    assert qc.consecutive_pairs([3, 4, 5]) == [(3, 4), (4, 5)]
    with pytest.raises(ValueError, match="every frame"):
        qc.consecutive_pairs([10, 11, 12, 20, 21])


def test_the_limits_are_the_plans(qc):
    L = qc.SHOT_LIMITS
    assert (L["roots_p95_cm"], L["roots_worst_cm"], L["stretch_first"], L["stretch_share"]) == (0.1, 0.02, 1.45, 0.35)
    assert (L["joint_turn_deg"], L["joint_share"], L["frame_step"], L["folds"]) == (30.0, 0.5, 1.4, 0)
    assert (L["tube_diff_cm"], L["tube_every"], L["fold_deg"]) == (0.1, 20, 90.0)


# ---- control and faults ----------------------------------------------------------------------------------------------
def test_control_a_rigid_move_of_the_whole_head_passes_every_check(qc):
    shot = Shot()
    c = shot.judged(qc)
    assert {k for k, v in c.items() if v["pass"] is not True} == set()
    assert set(c) == {"shot_roots_lock_frames_over", "shot_roots_worst_cm", "shot_stretch_first_worst",
                      "shot_joint_turn_worst_deg", "shot_frame_step_worst", "shot_folds", "shot_unpaired_strands"}
    t = shot.tube_check(qc)
    assert t["pass"] and t["diff_cm"] == pytest.approx(0.0, abs=1e-9)


def test_fault_root_zone_off_fails_the_roots_only(qc):
    shot = Shot()
    for f in shot.frames:
        for P in shot.hair[f][1].values():
            P += np.array([0.0, 0.3, 0.0]) * np.clip(1 - np.linspace(0, 1, len(P)) * 4, 0, 1)[:, None]
    c = shot.judged(qc)
    assert not c["shot_roots_lock_frames_over"]["pass"] and c["shot_roots_lock_frames_over"]["value"] == 4
    assert not c["shot_roots_worst_cm"]["pass"] and c["shot_roots_worst_cm"]["value"] == pytest.approx(0.3)


def test_one_root_over_the_worst_limit_fails_though_the_lock_p95_passes(qc):
    shot = Shot()
    shot.hair[2][1][0][0] += (0.0, 0.05, 0.0)
    rows, steps = shot.measure(qc)
    c = {x["check"]: x for x in qc.judge_shot(rows, steps)}
    assert c["shot_roots_lock_frames_over"]["pass"]
    assert not c["shot_roots_worst_cm"]["pass"]


def test_fault_a_stretched_root_part_fails_the_stretch(qc):
    shot = Shot()
    S = shot.hair[2][2][3]
    S[1:] += (S[1] - S[0]) * 4                                 # one strand's first segment 5 x as long
    c = shot.judged(qc)
    assert not c["shot_stretch_first_worst"]["pass"]
    assert c["shot_stretch_first_worst"]["where"] == [2, 2]    # [lock, frame]


def _kink(strands, at, deg):
    a = math.radians(deg)
    R = np.array([(1, 0, 0), (0, math.cos(a), -math.sin(a)), (0, math.sin(a), math.cos(a))])
    for P in strands.values():
        P[at:] = P[at] + (P[at:] - P[at]) @ R.T


def test_fault_a_kink_in_the_root_half_fails_joint_turn_where_it_is_graded(qc):
    shot = Shot()
    _kink(shot.hair[1][1], 5, 45)
    c = shot.judged(qc)
    assert not c["shot_joint_turn_worst_deg"]["pass"] and c["shot_joint_turn_worst_deg"]["value"] > 30
    reported = shot.judged(qc, grade_joint=False)["shot_joint_turn_worst_deg"]
    assert reported["pass"] and reported["judged"] is False


def test_fault_a_fold_the_tube_does_not_have_is_counted(qc):
    shot = Shot()
    _kink(shot.hair[3][2], 10, 130)
    c = shot.judged(qc)
    assert not c["shot_folds"]["pass"] and c["shot_folds"]["value"] == 1


def test_a_fold_the_tube_also_makes_is_not_the_hairs(qc):
    shot = Shot()
    _kink(shot.hair[3][2], 10, 130)
    T = shot.tube[3][2].reshape(RINGS, SIDES, 3)
    a = math.radians(130)
    R = np.array([(1, 0, 0), (0, math.cos(a), -math.sin(a)), (0, math.sin(a), math.cos(a))])
    c = T[6].mean(0)
    T[6:] = c + (T[6:] - c) @ R.T
    assert shot.judged(qc)["shot_folds"]["value"] == 0


def test_fault_a_jump_fails_the_frame_step(qc):
    shot = Shot()
    for P in shot.hair[2][1].values():
        P += (0.0, 0.0, 0.5)                                   # the hair jumps for one frame, its tube does not
    c = shot.judged(qc)
    assert not c["shot_frame_step_worst"]["pass"] and c["shot_frame_step_worst"]["value"] > 1.4


def test_fault_a_tube_moved_1cm_fails_the_tube_check(qc):
    shot = Shot()
    shot.tube[3][1] = shot.tube[3][1] + (1.0, 0.0, 0.0)
    t = shot.tube_check(qc)
    assert not t["pass"] and t["diff_cm"] > 0.1
    assert t["by_lock"][1]["own_diff_cm"] > 0.1 and abs(t["by_lock"][2]["own_diff_cm"]) < 1e-6


def test_fault_a_wrong_match_fails(qc):
    shot = Shot()
    for f in shot.frames[1:]:                                  # the two locks' hair swapped: each follows the other's tube
        shot.hair[f] = {1: shot.hair[f][2], 2: shot.hair[f][1]}
    c = shot.judged(qc)
    assert not c["shot_roots_lock_frames_over"]["pass"] or not c["shot_frame_step_worst"]["pass"]
    assert not c["shot_frame_step_worst"]["pass"]
    assert not shot.tube_check(qc)["by_lock"][1]["pass"]


def test_a_missing_or_reshaped_strand_fails(qc):
    shot = Shot()
    del shot.hair[2][1][4]
    shot.hair[3][2][1] = shot.hair[3][2][1][:-1]
    c = shot.judged(qc)
    assert not c["shot_unpaired_strands"]["pass"] and c["shot_unpaired_strands"]["value"] == 2


def test_a_non_finite_point_fails_every_number_it_touches(qc):
    shot = Shot()
    shot.hair[2][1][0][1] = np.nan
    c = shot.judged(qc)
    assert not c["shot_stretch_first_worst"]["pass"]
    assert not c["shot_joint_turn_worst_deg"]["pass"]
    assert not c["shot_frame_step_worst"]["pass"]


def test_nothing_measured_never_passes(qc):
    c = qc.judge_shot([], [])
    assert c and not any(x["pass"] for x in c)
    with pytest.raises(ValueError):
        qc.judge_tube(np.zeros((0, 3)), np.zeros((3, 3)), np.zeros((0, 3)), np.zeros((3, 3)), np.array([(0, 1, 2)]),
                      [], [1])
