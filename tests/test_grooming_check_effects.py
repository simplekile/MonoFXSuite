"""grooming-check's v0.3 effect metrics (qc_metrics.py, B4), on synthetic strands: each metric reads its own effect
right (control within its limit), a planted fault fails it, and the v0.2b checks are left as they were. The probes on
Houdini output (S2 / S4 prototypes, today's Length and Frizz on Helen) are in the plan's B4 block."""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / ".claude" / "skills" / "grooming-check" / "scripts" / "qc_metrics.py"
UNIT = 100.0          # scene units are metres: 100 cm a unit


@pytest.fixture(scope="module")
def qc():
    spec = importlib.util.spec_from_file_location("qc_metrics_fx_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _straight(length_cm=30.0, seg_cm=0.74, direction=(1.0, 0.0, 0.0)):
    n = int(round(length_cm / seg_cm)) + 1
    d = np.asarray(direction, float) / np.linalg.norm(direction)
    return np.linspace(0, length_cm / UNIT, n)[:, None] * d[None, :]


def _helix(qc, B, radius_cm, turns_per_cm, fade_cm=1.5, phase=0.3):
    """B (straight) with a helix of `radius_cm` x the root fade, `turns_per_cm` along its arc length."""
    s = qc.arc(B) * UNIT
    T = qc.point_tangents(B)
    N = qc.transport_frame(T)
    Bn = np.cross(T, N)
    w = qc.smooth01(s, fade_cm)
    th = 2 * math.pi * turns_per_cm * s + phase
    return B + (radius_cm / UNIT) * w[:, None] * (np.cos(th)[:, None] * N + np.sin(th)[:, None] * Bn), w


# ---- the v0.2b checks are untouched --------------------------------------------------------------------------------

def test_v02b_limits_are_untouched(qc):
    w2b = ("lock_inside_worst", "lock_fill_w_low", "lock_fill_w_high", "lock_fill_d_low", "lock_fill_d_high")   # W2B: hair inside / filling its mesh
    edge = ("lock_edge_reach_low",)     # t202: the hair's edge against its mesh's
    assert len(qc.LIMITS) == 28 + len(w2b) + len(edge) and set(w2b + edge) <= set(qc.LIMITS)
    assert qc.LIMITS["kink_p95_deg"]["abs"] == 35.0 and qc.LIMITS["maxseg_p95_cm"]["abs"] == 2.0
    assert not set(qc.EFFECT_LIMITS) & set(qc.LIMITS)


def test_effect_limits_are_the_spikes_numbers(qc):
    L = qc.EFFECT_LIMITS
    assert L["curl_radius_relerr_p95"]["max"] == 0.15 and L["curl_turns_relerr_p95"]["max"] == 0.15
    assert L["kink_amp_off"]["max"] == 0.10 and L["kink_cross_off"]["max"] == 0.20 and qc.KINK_CROSS_PER_F == 0.72
    assert L["frizz_amp_off"]["max"] == 0.10 and L["frizz_cross_off"]["max"] == 0.20
    assert L["length_relerr_p95"]["max"] == 0.02
    assert L["clump_radius_off"]["max"] == 0.25 and qc.CLUMP_RMS_OVER_SIZE == 0.27 and L["clump_nested"]["min"] == 0.99
    assert L["clump_cross_lock"]["max"] == 0.0 and L["effect_leak_share"]["max"] == 0.0
    assert L["bend_err_p95_deg"]["max"] == 5.0
    assert L["section_outside_p95"]["max"] == 0.05 and L["section_bare_over_even"]["max"] == 0.05


def test_the_script_runs_the_v02b_checks_on_the_base_groom(qc):
    text = SCRIPT.read_text(encoding="utf-8")
    assert '"qc base groom"' in text and "--no-effects" in text
    # the base groom is written into the node first: the effects are measured from the WHOLE stack read before it
    assert 'effect_report(node, ga, hair, made, sg, unit_cm, report.get("ref"), data=data_full)' in text
    assert b"\r\n" in SCRIPT.read_bytes() and b"\n" not in SCRIPT.read_bytes().replace(b"\r\n", b"")   # CRLF kept


# ---- Curl ---------------------------------------------------------------------------------------------------------

def test_curl_reads_its_radius_and_turns(qc):
    B0 = _straight()
    rows = []
    for k in range(20):
        Bq = qc.resample_polyline(B0, int(30 * 0.25 * 16) + 1)          # Curl's own resample (16 points a turn)
        Q, w = _helix(qc, Bq, 0.5, 0.25, phase=0.37 * k)
        rows.append(qc.curl_strand(B0, Q, UNIT, 0.5, 0.25, w))
    checks = qc.judge_curl(rows)
    assert all(c["pass"] and c["judged"] for c in checks)
    assert max(abs(r[0]) for r in rows) < 0.03 and max(abs(r[1]) for r in rows) < 0.03


@pytest.mark.parametrize("radius,turns,failing", [(1.0, 0.25, "curl_radius_relerr_p95"),
                                                  (0.5, 0.30, "curl_turns_relerr_p95")])
def test_curl_faults_fail(qc, radius, turns, failing):
    B0 = _straight()
    rows = []
    for k in range(20):
        Bq = qc.resample_polyline(B0, int(30 * 0.3 * 16) + 1)
        Q, w = _helix(qc, Bq, radius, turns, phase=0.37 * k)
        rows.append(qc.curl_strand(B0, Q, UNIT, 0.5, 0.25, w))       # asked 0.5 cm, 0.25 turns / cm
    bad = {c["check"] for c in qc.judge_curl(rows) if not c["pass"]}
    assert failing in bad


def test_curl_with_too_few_strands_is_not_judged_and_says_so(qc):
    checks = qc.judge_curl([None, (0.0, 0.0)])
    assert all(c["pass"] and not c["judged"] and "not judged" in c["why"] for c in checks)


# ---- Kink / Frizz ---------------------------------------------------------------------------------------------------

def _wiggle(qc, B, amp_cm, freq_cm, w, phase=0.0):
    """B offset along its transport frame's N by a sine scaled so its per-strand p95 is amp x w past the fade."""
    s = qc.arc(B) * UNIT
    N = qc.transport_frame(qc.point_tangents(B))
    x = np.sin(2 * math.pi * freq_cm * s + phase)
    x = x / np.percentile(np.abs(x[s > 3.0]), 95)
    return B + (amp_cm / UNIT) * (w * x)[:, None] * N


def test_kink_amplitude_and_crossings(qc):
    B = qc.resample_polyline(_straight(), 361)                     # 0.083 cm segments: 20 points a period at 0.6 / cm
    w = qc.smooth01(qc.arc(B) * UNIT, 1.5)
    rows = [qc.kink_strand(B, _wiggle(qc, B, 0.25, 0.6, w, 0.3 * k), UNIT, 0.25, 0.6, w) for k in range(20)]
    # a sine crosses zero 2 x f a cm: the mechanics, with the sine's own gain in place of noise's 0.72
    checks = qc.judge_kink(rows, True, cross_gain=2.0)
    assert all(c["pass"] and c["judged"] for c in checks), checks
    fault = [qc.kink_strand(B, _wiggle(qc, B, 0.3125, 1.2, w, 0.3 * k), UNIT, 0.25, 0.6, w) for k in range(20)]
    bad = {c["check"] for c in qc.judge_kink(fault, True, cross_gain=2.0) if not c["pass"]}
    assert bad == {"kink_amp_off", "kink_cross_off"}


def test_kink_frequency_not_judged_under_4_points_a_period(qc):
    B = _straight()
    w = np.ones(len(B))
    rows = [qc.kink_strand(B, _wiggle(qc, B, 0.25, 0.3, w, k), UNIT, 0.25, 0.3, w) for k in range(12)]
    checks = {c["check"]: c for c in qc.judge_kink(rows, False)}
    assert checks["kink_amp_off"]["judged"] and not checks["kink_cross_off"]["judged"]
    assert "under 4 points" in checks["kink_cross_off"]["why"]


def test_frizz_reads_todays_scale(qc):
    """length_frizz: point i moves by noise x 2 x amplitude x value x u; the gain of the noise is FRIZZ_GAIN."""
    rng = np.random.default_rng(2)
    rows = []
    for _ in range(30):
        B = _straight(24.0)
        n = len(B)
        u = np.arange(n) / (n - 1)
        N = qc.transport_frame(qc.point_tangents(B))
        x = rng.uniform(-1, 1, n)
        x /= np.percentile(np.abs(x[u >= qc.FRIZZ_JUDGED_U]), 95)
        Q = B + (0.3 * 2 * 0.004 * 0.5 * u * x)[:, None] * N     # gain 0.3, amplitude 0.004 units, value 0.5
        rows.append(qc.frizz_strand(B, Q, 0.004, 0.5))
    assert all(c["pass"] for c in qc.judge_kink(rows, False, key_amp="frizz_amp_off", gain=0.3,
                                                key_cross="frizz_cross_off") if c["judged"])
    bad = qc.judge_kink(rows, False, key_amp="frizz_amp_off", gain=0.3 / 1.25, key_cross="frizz_cross_off")
    assert not bad[0]["pass"]


# ---- Length, Bend ---------------------------------------------------------------------------------------------------

def test_length_expected_per_mode(qc):
    assert qc.length_expected(20.0, "multiply", 0.8) == pytest.approx(16.0)
    assert qc.length_expected(20.0, "multiply", 0.8, w=0.5) == pytest.approx(18.0)
    assert qc.length_expected(20.0, "set", 12.0) == pytest.approx(12.0)
    assert qc.length_expected(20.0, "add", 3.0) == pytest.approx(23.0)
    assert qc.length_expected(20.0, "subtract", 3.0) == pytest.approx(17.0)
    with pytest.raises(ValueError):
        qc.length_expected(20.0, "grow", 1.0)


def _bent(qc, B, angle_deg, start=0.3):
    """Each segment past `start` turned about z by angle x its share past the start (S2's one axis), lengths kept."""
    s = qc.arc(B)
    Q = B.copy()
    for i in range(len(B) - 1):
        f = np.clip((s[i + 1] - start * s[-1]) / ((1 - start) * s[-1]), 0, 1)
        a = -math.radians(angle_deg) * f
        d = B[i + 1] - B[i]
        Q[i + 1] = Q[i] + np.array([d[0] * math.cos(a) - d[1] * math.sin(a), d[0] * math.sin(a) + d[1] * math.cos(a), 0])
    return Q


def test_bend_down_and_axis(qc):
    B = _straight(20.0)                            # horizontal: 90 deg from down
    Q = _bent(qc, B, 60)
    assert abs(qc.bend_strand(B, Q, 60, "down", 0.3, approach="hard")) < 1e-6     # S2's prototype: min(angle, a)
    # the network's soft approach (B2): the tip turns by a (1 - exp(-angle / a)), a its angle to down before
    soft = math.degrees(math.radians(90) * (1 - math.exp(-60 / 90)))
    assert abs(qc.bend_strand(B, _bent(qc, B, soft), 60, "down", 0.3)) < 1e-6
    assert qc.bend_strand(B, Q, 60, "down", 0.3) > 5          # a hard 60 read as the soft approach: 60 - 43.0
    assert abs(qc.bend_strand(B, Q, 60, "axis", 0.3, axis_vec=np.array([0.0, 0.0, 1.0]))) < 1e-6
    assert abs(qc.bend_strand(B, _bent(qc, B, 70), 60, "axis", axis_vec=np.array([0.0, 0.0, 1.0])) - 10) < 1e-6
    assert qc.bend_strand(B, Q, 60, "axis") is None            # no axis given: cannot be read


# ---- Clump levels ---------------------------------------------------------------------------------------------------

def test_clump_levels_radius_nesting_and_locks(qc):
    rng = np.random.default_rng(4)
    roots = np.c_[rng.uniform(0, 8, (4000, 2)), np.zeros(4000)]
    lock = (roots[:, 0] >= 4).astype(int)
    l1 = (roots[:, 0] // 2).astype(int) * 10 + (roots[:, 1] // 2).astype(int)        # 2 cm cells, inside one lock
    l2 = (roots[:, 0] // 1).astype(int) * 10 + (roots[:, 1] // 1).astype(int)        # 1 cm cells, inside l1
    rows = qc.clump_levels(roots, lock, [l1, l2], [2.0, 1.0])
    # a square cell of side a: rms radius a / sqrt(6) = 0.408 a
    assert rows[0]["rms_over_size_p50"] == pytest.approx(1 / math.sqrt(6), rel=0.03)
    assert rows[1]["nested"] == 1.0 and rows[0]["cross_lock"] == 0.0
    shuffled = rng.permutation(l2)
    assert qc.clump_levels(roots, lock, [l1, shuffled], [2.0, 1.0])[1]["nested"] < 0.5
    across = l1.copy()
    across[lock == 1] = l1[lock == 0][0]
    assert qc.clump_levels(roots, lock, [across], [2.0])[0]["cross_lock"] > 0


# ---- leak -----------------------------------------------------------------------------------------------------------

def test_leak_counts_moved_points_with_no_weight(qc):
    B = _straight(10.0)
    w = np.r_[np.zeros(5), np.ones(len(B) - 5)]
    Q = B.copy()
    Q[5:, 1] += 0.01
    assert qc.leak_share([(B, Q, w)], UNIT)[0] == 0.0
    Q2 = Q.copy()
    Q2[2, 1] += 0.001                              # 0.1 cm at a point with w = 0
    share, n0 = qc.leak_share([(B, Q2, w)], UNIT)
    assert n0 == 5 and share == pytest.approx(0.2)
    assert qc.effect_check("effect_leak_share", share)["pass"] is False


# ---- Section shape --------------------------------------------------------------------------------------------------

def _laid_out(fx, R, n, seed=0):
    rng = np.random.default_rng(seed)
    rho, th = fx.polar_rank(rng.uniform(-1, 1, n), rng.uniform(-1, 1, n))
    return fx.area_map(rho, th, R)


def test_section_spread_of_the_area_map_and_a_fault(qc):
    from tools.fx.grooming import effects as fx
    R = fx.key_table({"u": 0.0, "shape": "star", "points": 5, "inner": 0.45})
    x, y = _laid_out(fx, R, 1500)
    st = qc.section_station(x, y, R)
    assert st["outside_p95"] < 0.01 and st["bare_over_even"] < 0.05
    checks = qc.judge_section([st])
    assert all(c["pass"] for c in checks)
    big = qc.section_station(1.15 * x, 1.15 * y, R)
    assert big["outside_p95"] > 0.10 and not qc.judge_section([big])[0]["pass"]
    E = fx.key_table({"u": 0.0, "shape": "ellipse"})
    xe, ye = _laid_out(fx, E, 1500)
    wrong = qc.section_station(xe, ye, R)          # an ellipse laid out where a star was asked
    assert not all(c["pass"] for c in qc.judge_section([wrong]))


def test_section_map_reads_any_ring_layout_and_refuses_another_shape(qc):
    from tools.fx.grooming import effects as fx
    R = fx.key_table({"u": 0.0, "shape": "star", "points": 5, "inner": 0.45})
    K = 128
    q = 2 * math.pi * np.arange(K) / K
    r = fx.r_at(R, q)
    c0, a0, m0 = np.array([1.0, 2.0, 3.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])
    hx, hy = 0.02, 0.006
    ring = c0 + (hx * r * np.cos(q))[:, None] * a0 + (hy * r * np.sin(q))[:, None] * m0
    ring = np.roll(ring[::-1], 37, axis=0)        # another start, the other way round (B2's ring starts elsewhere)
    to_unit, off = qc.section_map(*qc.to_section(ring, c0, a0, m0), R)
    assert off < 0.01
    ux, uy = to_unit(*qc.to_section(c0 + 0.5 * hx * a0 - 0.25 * hy * m0, c0, a0, m0))
    assert ux == pytest.approx(0.5, abs=1e-3) and uy == pytest.approx(-0.25, abs=1e-3)
    _f, off_e = qc.section_map(*qc.to_section(ring, c0, a0, m0), fx.key_table({"u": 0.0, "shape": "ellipse"}))
    assert off_e > qc.SECTION_RING_FIT_MAX
    c, a, m = qc.ring_frame(c0 + (hx * r * np.cos(q))[:, None] * a0 + (hy * r * np.sin(q))[:, None] * m0, R)
    assert np.allclose(c, c0) and np.allclose(a, a0) and np.allclose(m, m0)


def test_station_points_take_one_point_a_strand(qc):
    u = np.array([0.29, 0.31, 0.5, 0.28, 0.33, 0.9])
    strand = np.array([0, 0, 0, 1, 1, 2])
    assert sorted(qc.station_points(u, strand, 0.3).tolist()) == [0, 3]


# ---- segments on the stack, checks, the stack's reasons --------------------------------------------------------------

def test_segment_numbers(qc):
    B = np.array([[0, 0, 0], [0.01, 0, 0], [0.02, 0.01, 0], [0.03, 0.01, 0]], float)
    seg = qc.segment_numbers([B] * 5, UNIT)
    assert seg["kink_p95_deg"] == pytest.approx(45.0) and seg["maxseg_p95_cm"] == pytest.approx(math.sqrt(2))


def test_effect_check_rows(qc):
    c = qc.effect_check("clump_nested", 0.98)
    assert c["pass"] is False and c["limit"] == 0.99 and c["judged"]
    n = qc.effect_check("length_relerr_p95", None, "a random range per strand")
    assert n["pass"] is True and n["judged"] is False and "a random range" in n["why"]


def test_stack_reasons_and_base_groom(qc):
    from tools.fx.grooming.model import GroomData, Group, Lock
    data = GroomData(groups=[Group(id="b", name="B")], locks=[Lock(id=1, name="a", group="b"),
                                                                Lock(id=2, name="c", group="b")])
    assert qc.stack_reasons(data) == []            # the migrated stack doing today's work: the v0.2b check only
    e = data.add_effect("curl")
    assert qc.stack_reasons(data) == [f"curl#{e.id} added"]
    base = qc._with_effects_on(data, {x.id for x in data.effects if x.base})
    assert [x.on for x in base.effects if not x.base] == [False]
    assert all(x.on for x in base.effects if x.base) and [x.on for x in data.effects if not x.base] == [True]
    base = qc.base_groom(data)                     # v0.2b's chain: added off, Section off, Clump level 1
    assert [x.on for x in base.effects if x.kind in ("curl", "section")] == [False, False]
    data.set_effect(e.id, on=False)
    assert qc.stack_reasons(data) == []            # off: does nothing
    z = data.add_effect("frizz", scope="locks", locks=[1])
    z.params["value"] = 0.5
    assert qc.stack_reasons(data) == [f"frizz#{z.id} set on some lock"]
    # a Frizz on lock 1 in place of All locks': measured without it, the one above must not come back there
    top = data.add_effect("frizz", scope="all")
    top.params["value"] = 0.2
    before = qc._with_effects_on(data, {top.id})
    assert [le.id for le in before.lock_stack(1)] == [] and [le.id for le in before.lock_stack(2)] == [top.id]
    base = qc.base_groom(data)                     # Clump, Length and Frizz stay on, as their settings did
    assert base.effect(z.id).on and base.effect(top.id).on


def test_one_lock_done_wrong_is_not_hidden_by_the_others(qc):
    """A base Length reaches every lock: 150 strands made 0.88 where 0.8 was asked, among 118,000 right ones, read 0.0
    as a p95 over the groom (B2 run); judged lock by lock, the worst lock fails."""
    def judge(rows):
        err = [abs(r[1] / 0.8 - 1) for r in rows]
        return [qc.effect_check("length_relerr_p95", float(np.percentile(err, 95)) if len(err) >= 10 else None)]
    rows = [(1, 0.8)] * 5000 + [(2, 0.88)] * 150 + [(3, 0.9)] * 3
    pooled = judge(rows)[0]
    assert pooled["pass"]                                  # the dilution
    worst = qc.worst_by_lock(rows, judge, {1: "a", 2: "b", 3: "c"})[0]
    assert not worst["pass"] and worst["lock"] == "b" and worst["value"] == pytest.approx(0.1)   # lock c: too few
    none = qc.worst_by_lock([(3, 0.9)], judge)[0]
    assert none["judged"] is False and "no lock" in none["why"]


def test_a_ring_made_as_the_network_makes_it_fits_exactly(qc):
    """B2's made mesh puts a ring's points at equal angles across the lock's real width and thickness (radius
    r_at(R, angle in the unit frame) / |(cos / hx, sin / hy)|), so on a flat lock they fall between the table's rays and
    miss a star's tips: the box read from them was short (B4 trace: 65 of 147 star rings over 0.02, worst 0.052), the
    fitted map reads them exact. A ring of another shape stays far off."""
    from tools.fx.grooming import effects as fx
    R = fx.key_table({"u": 0.0, "shape": "star", "points": 5, "inner": 0.45})
    hx, hy, cx, cy = 1.712, 0.707, 0.13, -0.05          # hair_base_07's ring 21 (cm)
    qa = 2 * math.pi * np.arange(128) / 128
    ca, sa = np.cos(qa), np.sin(qa)
    rr = fx.r_at(R, np.arctan2(sa / hy, ca / hx)) / np.hypot(ca / hx, sa / hy)
    x, y = cx + rr * ca, cy + rr * sa
    _f, box = qc.section_map(x, y, R, fit=False)
    to_unit, fit = qc.section_map(x, y, R)
    # fitted as the polygon it is (sides sampled), against the shape's model between rays: 0.006, well under the limit
    assert box > qc.SECTION_RING_FIT_MAX and fit < 0.5 * qc.SECTION_RING_FIT_MAX
    ux, uy = to_unit(np.array([cx + hx, cx]), np.array([cy, cy + hy]))
    # the size read within 0.5 % (the sides against the model between rays: 0.17 %); the box map was ~3 % short
    assert np.allclose([ux[0], uy[1]], [1.0, 1.0], atol=5e-3) and np.allclose([uy[0], ux[1]], [0.0, 0.0], atol=5e-3)
    E = fx.key_table({"u": 0.0, "shape": "ellipse"})
    assert qc.section_map(x, y, E)[1] > 0.1                  # a star ring asked as an ellipse


def test_clump_level_without_a_clump_is_not_judged_never_a_crash(qc):
    """t113 should fix 5: a Clump level larger than its lock (90 cm on Helen) left no clump of 2+ strands and the report
    crashed on formatting its None. It is said and not judged; the other levels are still judged."""
    rows = [{"level": 1, "size_cm": 0.6, "clumps": 10, "rms_over_size_p50": 0.28, "cross_lock": 0.0},
            {"level": 2, "size_cm": 90.0, "clumps": 61, "rms_over_size_p50": None, "nested": 1.0}]
    checks = {c["check"]: c for c in qc.judge_clump(rows)}
    assert checks["clump_radius_off"]["judged"] and checks["clump_radius_off"]["pass"]
    assert "L2 (90 cm) has no clump of 2+ strands: not judged" in checks["clump_radius_off"]["why"]
    only_gone = {c["check"]: c for c in qc.judge_clump([dict(rows[1], level=1, cross_lock=0.0)])}
    assert only_gone["clump_radius_off"]["judged"] is False and only_gone["clump_radius_off"]["pass"] is True
    assert "not judged" in only_gone["clump_radius_off"]["why"]
    assert qc.judge_clump([])[2]["judged"] is False


def test_curl_turns_on_a_bent_strand_count_only_the_curl(qc):
    """B2's finding (2026-12-04): the sum of unsigned angles between consecutive offset directions also counted the frame
    turning where the base strand bends in 3D, and read high on a short curl (+0.31 on this strand, limit 0.15). The
    signed angle in the transported frame counts the curl alone: a base winding 1.5 times round a 2 cm helix (24 cm)
    with 1.2 turns of curl reads 1.2 turns."""
    t = np.linspace(0, 1, 300)
    a = t * 2 * math.pi * 1.5
    B = np.stack([0.02 * np.cos(a) - 0.02, 0.02 * np.sin(a), 0.15 * t], 1)
    rows = []
    for k in range(10):
        Q, w = _helix(qc, B, 0.5, 0.05, phase=0.4 * k)
        rows.append(qc.curl_strand(B, Q, UNIT, 0.5, 0.05, w))
    assert max(abs(r[1]) for r in rows) < 0.05 and max(abs(r[0]) for r in rows) < 0.05
    faults = [qc.curl_strand(B, _helix(qc, B, 0.5, 0.0625, phase=0.4 * k)[0], UNIT, 0.5, 0.05, w) for k in range(10)]
    assert min(abs(r[1]) for r in faults) > 0.15                     # 1.25x turns still fails


def _vertex_ring(fx, R, rays, hx=1.7, hy=0.7):
    """A ring as B2's 1b1f1d2 makes it: one point on each of the shape's own rays (outline vertices), in the box."""
    q = 2 * math.pi * np.asarray(rays) / len(R)
    r = fx.r_at(R, q)
    return hx * r * np.cos(q), hy * r * np.sin(q)


def test_a_ring_of_outline_vertices_reads_its_shape_and_not_another(qc):
    """Since B2's 1b1f1d2 a reshaped lock's ring holds only the shape's outline vertices (a diamond 4, a star 17). Four
    vertices can be fitted by any shape (4 unknowns): the ring is judged as the polygon it is, sampled along its sides."""
    from tools.fx.grooming import effects as fx
    D = fx.key_table({"u": 0.0, "shape": "diamond"})
    S = fx.key_table({"u": 0.0, "shape": "star", "points": 5, "inner": 0.45})
    E = fx.key_table({"u": 0.0, "shape": "ellipse"})
    n = len(D)
    diamond = _vertex_ring(fx, D, [0, n // 4, n // 2, 3 * n // 4])
    star_rays = sorted({int(round((0.25 + k / 10) % 1 * n)) for k in range(10)} | {0, n // 4, n // 2, 3 * n // 4})
    star = _vertex_ring(fx, S, star_rays)
    ellipse = _vertex_ring(fx, E, range(0, n, 4))           # 32 rays
    assert qc.section_map(*diamond, D)[1] < qc.SECTION_RING_FIT_MAX
    assert qc.section_map(*star, S)[1] < qc.SECTION_RING_FIT_MAX
    assert qc.section_map(*ellipse, E)[1] < qc.SECTION_RING_FIT_MAX
    assert qc.section_map(*diamond, E)[1] > qc.SECTION_RING_FIT_MAX      # a diamond made where an ellipse was asked
    assert qc.section_map(*ellipse, D)[1] > qc.SECTION_RING_FIT_MAX      # and the other way
    assert qc.section_map(*star, E)[1] > qc.SECTION_RING_FIT_MAX
