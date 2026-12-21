"""Hair shells L1, the loft (docs/plans/grooming_hair_shell_draw.md sections 2, 3, 7, 15): `shells.LoftMesh`, the quick
cap, a migrated sheet sampled as a loft, the guard, the part, layers, coordinates and `shells.build`."""
import math

import numpy as np
import pytest

from tools.fx.grooming import model, shells

U = 100.0
R = 0.09
C = np.array([0.0, 1.62, 0.0])
LINE = [[-0.065, 1.61, 0.012], [0.0, 1.597, -0.006], [0.065, 1.61, 0.012]]
BOTTOM = [[-0.30, 1.06, -0.46], [0.0, 1.03, -0.54], [0.30, 1.06, -0.46]]
BEND = [[0.2, 2.0], [0.4, -6.0], [0.6, -11.0], [0.8, -3.5]]     # t184's outer sheet, cm


def dome(n=28, top=1.15):
    """A scalp stand-in: a sphere of radius R round C from its top down to `top` rad (past the equator a little)."""
    th = np.linspace(0, top, n)
    ph = np.linspace(0, 2 * math.pi, 2 * n, endpoint=False)
    P = [C + R * np.array([0.0, 1.0, 0.0])]
    for t in th[1:]:
        for p in ph:
            P.append(C + R * np.array([math.sin(t) * math.cos(p), math.cos(t), math.sin(t) * math.sin(p)]))
    P, m = np.array(P), 2 * n
    T = [[0, 1 + (j + 1) % m, 1 + j] for j in range(m)]
    for i in range(n - 2):
        a, b = 1 + i * m, 1 + (i + 1) * m
        for j in range(m):
            k = (j + 1) % m
            T += [[a + j, a + k, b + k], [a + j, b + k, b + j]]
    return P, np.array(T)


def ring_loft(lift=0.02, rings=10, pts=12, apex=True, **kw):
    rr = R + lift
    secs = [[C + rr * np.array([math.sin(t) * math.cos(p), math.cos(t), math.sin(t) * math.sin(p)])
             for p in np.linspace(0, 2 * math.pi, pts, endpoint=False)] for t in np.linspace(0.15, 1.1, rings)]
    return shells.LoftMesh(secs, True, C + [0, rr, 0] if apex else None, centre=C, cm_per_unit=U, **kw)


# ------------------------------------------------------------------------------------------------ the surface
def test_the_surface_passes_through_every_point():
    m = ring_loft()
    _s, _t, h, off = m.coords(np.concatenate([m.apex[None], m.sections.reshape(-1, 3)]))
    assert np.abs(h).max() < 0.1 and not off.any()
    s, t, h, _off = m.coords(m.sections[3])                  # section 3 of 10, after the apex: t = 4 / 10
    assert np.allclose(t, 4 / 10, atol=1e-6) and np.allclose(s, np.arange(12) / 12, atol=1e-6)


def test_a_row_of_points_on_a_parabola_stays_on_it():
    x = np.linspace(-1.0, 1.0, 5)
    W = shells.catmull_weights(np.linspace(0, 1, 201), 5, False)
    Q = W @ np.stack([x, x ** 2], 1)
    assert np.abs(Q[:, 1] - Q[:, 0] ** 2).max() < 1e-12
    assert np.allclose(shells.catmull_weights([0.0, 0.25, 1.0], 5, False), np.eye(5)[[0, 1, 4]])


def test_a_closed_loft_has_no_seam_and_its_normals_point_out():
    m = ring_loft()
    ring = m.point(np.linspace(0, 1, 401), np.full(401, 0.5))
    assert np.linalg.norm(ring[0] - ring[-1]) < 1e-9                       # s = 0 and s = 1 are one point
    step = np.linalg.norm(np.diff(ring, axis=0), axis=1)
    assert step.max() < 1.5 * np.median(step)                              # no kink at the seam
    assert (np.einsum("ij,ij->i", m.N, m.P0 - C) > 0).all()
    r = np.linalg.norm(m.P0 - C, axis=1)
    assert np.abs(r - (R + 0.02)).max() * 1000 < 0.3                       # a sphere stays one
    e = np.sort(np.concatenate([m.T[:, [0, 1]], m.T[:, [1, 2]], m.T[:, [2, 0]]]), 1)
    u, c = np.unique(e, axis=0, return_counts=True)
    rim = np.unique(u[c == 1])
    assert set(rim) == set(range(len(m.P0) - m.nu, len(m.P0)))             # only the last ring is open (apex welded)


def test_an_open_loft_points_level_away_from_the_head():
    secs = shells.sheet_sections(LINE, BOTTOM, (), C, U)
    m = shells.LoftMesh(secs, False, centre=C, cm_per_unit=U)
    n = m.N.copy()
    d = m.P0 - C
    n[:, 1] = d[:, 1] = 0.0
    assert np.einsum("ij,ij->", n, d) > 0


def test_coordinates_round_trip_within_a_tenth_of_a_mm():
    m = ring_loft()
    X = m.point([0.02, 0.3, 0.77, 0.98], [0.1, 0.45, 0.8, 0.99], [3.0, -6.0, 12.0, 0.0])
    s, t, h, off = m.coords(X)
    assert np.linalg.norm(m.point(s, t, h) - X, axis=1).max() * 1000 < 0.1
    assert np.allclose(h, [3.0, -6.0, 12.0, 0.0], atol=0.1) and not off.any()
    past = m.point([0.25], [1.0], [0.0]) + np.array([[0.0, -0.05, 0.0]])  # 5 cm under the last ring, beside it
    assert m.coords(past)[3][0]


def test_hit_from_outside_then_coordinates():
    m = ring_loft()
    got = m.hit(C + [0, 0.5, 0], [0, -1.0, 0], 10.0)
    assert got is not None
    assert (np.linalg.norm(got[0] - C) - R - 0.03) * 1000 == pytest.approx(0.0, abs=0.1)
    assert got[2] == pytest.approx(0.0, abs=0.05)                         # at the apex
    assert m.hit(C, [0, 1.0, 0], 0.0) is None                             # from inside: nothing


def test_a_binding_rebuilds_the_same_handles():
    m = ring_loft()
    H = m.point([0.1, 0.12, 0.15], [0.3, 0.6, 0.9], [5.0, 8.0, 2.0])
    coords = shells.bind(m, H)
    assert np.linalg.norm(shells.rebuild(ring_loft(), coords) - H, axis=1).max() * 1000 < 0.1


def test_a_loft_draws_fast_enough_to_drag():
    import time
    m = ring_loft()
    t0 = time.perf_counter()
    for _ in range(5):
        shells.LoftMesh(m.sections, True, m.apex, centre=C, cm_per_unit=U)
    assert (time.perf_counter() - t0) / 5 < 0.05


def test_a_loft_needs_two_sections_and_enough_points():
    with pytest.raises(ValueError):
        shells.LoftMesh([[[0, 0, 0], [1, 0, 0], [2, 0, 0]]], False)
    with pytest.raises(ValueError):
        shells.LoftMesh([[[0, 0, 0], [1, 0, 0], [1, 1, 0]], [[0, 0, 1], [1, 0, 1], [1, 1, 1]]], True)
    shells.LoftMesh([[[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]], True, [0.5, 0.5, 1.0])   # the apex counts


# ------------------------------------------------------------------------------------------------ the scalp guard
def test_the_guard_holds_every_point_over_the_scalp_at_the_scalp_plus_2_mm():
    P, T = dome()
    m = ring_loft(lift=0.006, scalp_P=P, scalp_T=T)                      # 6 mm over the head
    scalp = shells.Scalp.of(P, T, C, U)
    for layer in (0.0, -5.0, -30.0):
        h = np.linalg.norm(m.layer_points(layer) - C, axis=1) * 1000 - R * 1000
        # measured on the true sphere: the guard holds along each nearest scalp vertex's blurred normal, which
        # tilts a little near the scalp's edge (0.24 mm here)
        assert h[m.guarded].min() > shells.GUARD_MM - 0.3
    assert m.layer_floor_mm() == -5.0 and m.step_layer(0.0, -9) == -5.0 and m.step_layer(45.0, 2) == 50.0
    assert scalp.border.sum() == 56 and m.guarded.all()


def test_the_guard_leaves_what_hangs_past_the_hairline():
    P, T = dome(top=0.9)
    rr = R + 0.01
    secs = [[C + rr * np.array([math.sin(t) * math.cos(p), math.cos(t), math.sin(t) * math.sin(p)])
             for p in np.linspace(0, 2 * math.pi, 12, endpoint=False)] for t in (0.3, 0.6, 0.9)]
    secs.append([C + [rr * math.sin(0.9) * math.cos(p), -0.05, rr * math.sin(0.9) * math.sin(p)]
                 for p in np.linspace(0, 2 * math.pi, 12, endpoint=False)])   # a skirt straight down past the edge
    m = shells.LoftMesh(secs, True, C + [0, rr, 0], P, T, C, None, U)
    low = m.st[:, 1] > 0.95
    assert not m.guarded[low].any() and m.guarded[m.st[:, 1] < 0.6].all()
    X = m.layer_points(-30.0)
    assert np.allclose(X[low], (m.P0 + m.N * 0.03 * -1)[low])            # pushed in freely there


def test_a_part_pinches_the_loft_and_fades_at_its_mm():
    P, T = dome()
    part = {"points": [C + [-0.05, R, 0.0], C + [0.05, R, 0.0]], "width_cm": 2.0, "depth": 0.7, "fade_mm": 40.0}
    m = ring_loft(scalp_P=P, scalp_T=T, part=part)
    top = 0                                                               # the apex, on the part line
    h = lambda L: (np.linalg.norm(m.layer_points(L)[top] - C) - R) * 1000   # noqa: E731
    assert h(0.0) == pytest.approx(20 * (1 - 0.7), abs=0.6)
    assert h(20.0) == pytest.approx(40 * (1 - 0.7 * 0.5), abs=0.8)       # half gone at 20 of 40 mm
    assert h(40.0) == pytest.approx(60.0, abs=0.5)                        # gone
    far = int(np.argmin(m.P0[:, 1]))
    assert (np.linalg.norm(m.layer_points(0.0)[far] - C) - R) * 1000 == pytest.approx(20.0, abs=0.3)


# ------------------------------------------------------------------------------------------------ quick starts
def test_the_quick_cap_rings_lie_over_the_scalp_by_the_profile_and_pair_across_x():
    P, T = dome()
    scalp = shells.Scalp.of(P, T, C, U)
    crown = C + [0, R, 0]
    keys = [[0, 23.0], [6, 18.0], [12, 15.0], [18, 41.0]]
    apex, secs = shells.quick_cap_sections(crown, keys, scalp)
    assert secs.shape == (shells.QUICK_CAP_RINGS, shells.QUICK_CAP_POINTS, 3)
    assert (np.linalg.norm(apex - C) - R) * 1000 == pytest.approx(23.0, abs=0.1)
    over = (np.linalg.norm(secs - C, axis=2) - R) * 1000
    foot = C + (secs - C) / np.linalg.norm(secs - C, axis=2, keepdims=True) * R
    want = shells.profile_mm(keys, np.linalg.norm(foot - crown, axis=2) * U)
    assert np.abs(over - want).max() < 1.0
    assert np.abs(np.arctan2(secs[:, 0, 0] - C[0], secs[:, 0, 2] - C[2])).min() > math.pi * 0.95   # column 0 at the back
    M = secs.shape[1]
    twin = secs[:, [(M - j) % M for j in range(M)]] * [-1, 1, 1]
    assert np.abs(twin - secs).max() * 1000 < 6.0                         # the test scalp's own grid, not the rule
    last = np.linalg.norm(foot[-1] - crown, axis=1)                       # the last ring is the hairline
    edge = np.linalg.norm(P[scalp.border] - crown, axis=1)
    assert np.abs(last - np.median(edge)).max() * U < 0.6


def test_the_dome_fit_of_a_sphere_is_that_sphere():
    P, T = dome()
    c, r = shells.dome_fit(shells.Scalp.of(P, T, C, U))
    assert np.abs(c - C).max() * U < 0.2 and np.abs(r - R).max() * U < 0.2


def test_the_crown_click_makes_a_smooth_dome_over_the_scalp_not_the_scalp_lifted():
    """The user, 2026-12-12: the quick cap starts as a dome. On a lumpy scalp its points lie on one ellipsoid (no lump
    shows through), most of the scalp is the default height or more under it, and the grid pairs across x."""
    P, T = dome()
    lump = np.exp(-np.linalg.norm(P - (C + R * np.array([0.0, 0.7, 0.71])), axis=1) ** 2 / 0.02 ** 2)
    P = P + (P - C) / np.linalg.norm(P - C, axis=1, keepdims=True) * (0.006 * lump)[:, None]    # a 6 mm lump in front
    scalp = shells.Scalp.of(P, T, C, U)
    crown = C + [0, R, 0]
    apex, secs = shells.dome_cap_sections(crown, scalp)
    assert secs.shape == (shells.QUICK_CAP_RINGS, shells.QUICK_CAP_POINTS, 3)
    c, r = shells.dome_fit(scalp)
    X = np.vstack([apex[None], secs.reshape(-1, 3)]) - c
    lo, hi = 0.0, 0.1                                        # the growth g that puts the apex on radii r + g
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if np.sqrt(((X[0] / (r + mid)) ** 2).sum()) > 1 else (lo, mid)
    grown = hi
    q = np.sqrt(((X / (r + grown)) ** 2).sum(1))
    assert np.abs(q - 1).max() < 1e-6                         # every point on that one ellipsoid: the lump not shown
    h = scalp.height_mm(secs.reshape(-1, 3))
    assert h.min() > shells.GUARD_MM
    dist = np.linalg.norm(P - c, axis=1)
    clear = (dist / np.sqrt((((P - c) / (r + grown)) ** 2).sum(1)) - dist) * 1000
    assert np.quantile(clear, 1 - shells.DOME_COVER) >= shells.DOME_HEIGHT_MM - 0.05
    M = secs.shape[1]
    twin = secs[:, [(M - j) % M for j in range(M)]] * [-1, 1, 1]
    assert np.abs(twin - secs).max() * 1000 < 6.0                         # the test scalp's own grid, not the rule


def _ring_numbers(ring):
    """(out of plane as a share of the ring's size, spread of the gaps between neighbours as a share of their mean)."""
    o = ring.mean(0)
    _u, sv, _vt = np.linalg.svd(ring - o)
    gaps = np.linalg.norm(np.roll(ring, -1, 0) - ring, axis=1)
    return sv[2] / sv[0], (gaps.max() - gaps.min()) / gaps.mean()


def _tilted_scalp(lump=True):
    """The test dome cut by a tilted hairline (low at the back, high in front) and a lump: a wobbly hairline."""
    P, T = dome(top=1.5)
    if lump:
        bump = np.exp(-np.linalg.norm(P - (C + R * np.array([0.0, 0.7, 0.71])), axis=1) ** 2 / 0.02 ** 2)
        P = P + (P - C) / np.linalg.norm(P - C, axis=1, keepdims=True) * (0.006 * bump)[:, None]
    d = P - C
    keep = d[:, 1] > 0.35 * d[:, 2] - 0.03 + 0.006 * np.sin(5 * np.arctan2(d[:, 0], d[:, 2]))
    tri = [t for t in T if keep[t].all()]
    used = np.unique(np.array(tri))
    remap = -np.ones(len(P), int)
    remap[used] = np.arange(len(used))
    return P[used], remap[np.array(tri)]


def test_the_dome_cap_rings_are_round_plane_cuts_evenly_spaced_and_exact_twins():
    """The user, 2026-12-12 (wavy, not round loft lines): each ring is the dome cut by one tilted plane, its points even
    round it, column 0 at the back, twins exact across x = 0, and the rings still low at the nape and high in front."""
    P, T = _tilted_scalp()
    scalp = shells.Scalp.of(P, T, C, U)
    crown = C + [0, R, 0]
    _apex, secs = shells.dome_cap_sections(crown, scalp)
    M = secs.shape[1]
    for ring in secs:
        planar, spread = _ring_numbers(ring)
        assert planar < 1e-9 and spread < 0.01
        assert ring[0, 2] < C[2] and abs(ring[0, 0]) == 0.0                  # column 0 at the back, on x = 0
        assert ring[1, 0] < 0.0                                              # then towards -x, as the feet
        assert ring[M // 2, 2] > C[2] and ring[M // 2, 1] > ring[0, 1]       # front higher than the nape
    twin = secs[:, [(M - j) % M for j in range(M)]] * [-1, 1, 1]
    assert np.array_equal(twin, secs)
    assert scalp.height_mm(secs.reshape(-1, 3)).min() > shells.GUARD_MM


def test_the_dome_cap_rings_are_plane_cuts_off_centre_too():
    P, T = _tilted_scalp()
    P = P + [0.03, 0.0, 0.0]
    scalp = shells.Scalp.of(P, T, C + [0.03, 0, 0], U)
    _apex, secs = shells.dome_cap_sections(C + [0.03, R, 0], scalp)
    for ring in secs:
        planar, spread = _ring_numbers(ring)
        assert planar < 1e-9 and spread < 0.01


def test_mirror_x_starts_on_for_a_crown_near_x_0():
    assert shells.mirror_on([[0.005, 1.7, 0.0]], U) and not shells.mirror_on([[0.02, 1.7, 0.0]], U)


def test_a_migrated_sheet_is_6_by_5_points_within_2_mm_of_its_surface():
    secs = shells.sheet_sections(LINE, BOTTOM, BEND, C, U)
    assert secs.shape == (6, 5, 3)
    old = shells.SheetMesh(LINE, BOTTOM, BEND, C, 96, U)
    loft = shells.LoftMesh(secs, False, centre=C, cm_per_unit=U)
    _s, _t, h, _off = loft.coords(old.G.reshape(-1, 3)[::3])
    assert np.percentile(np.abs(h), 95) < 2.0
    assert np.allclose(secs[0], [shells.curve_through(LINE, [x])[0] for x in np.linspace(0, 1, 5)], atol=1e-3)


# ------------------------------------------------------------------------------------------------ build
def test_build_makes_a_loft_from_a_seed_or_from_points():
    P, T = dome()
    d = model.GroomData()
    cap = d.add_cap(list(C + [0, R, 0]), [[0, 20.0], [10, 20.0]], "Cap")
    sheet = d.add_sheet(LINE, BOTTOM, BEND, "Back")
    a = shells.build(cap, P, T, C, U)
    assert a.closed and a.apex is not None and a.sections.shape == (4, 10, 3)
    b = shells.build(sheet, P, T, C, U)
    assert not b.closed and b.sections.shape == (6, 5, 3)
    loft = d.add_loft(a.sections.tolist(), True, a.apex.tolist(), name="Free")
    c = shells.build(loft, P, T, C, U)
    assert np.allclose(c.P0, a.P0)
    with pytest.raises(ValueError):
        shells.build(cap)                                                 # a seeded cap needs the scalp


# ------------------------------------------------------------------------------------------------ scene scale
K = 100.0          # the same head in a scene of 1 cm a unit: positions x 100, cm_per_unit 1


def test_mm_and_scene_units_go_through_one_rule():
    assert shells.mm_per_unit(100.0) == 1000.0 and shells.mm_per_unit(1.0) == 10.0
    assert shells.unit_per_mm(1.0) == pytest.approx(0.1) and shells.unit_per_mm(2.54) * shells.mm_per_unit(2.54) == pytest.approx(1.0)


def test_a_loft_at_1_cm_a_unit_is_the_same_loft_in_mm():
    P, T = dome()
    m = ring_loft(scalp_P=P, scalp_T=T, part={"points": [C + [-0.05, R, 0.0], C + [0.05, R, 0.0]], "width_cm": 2.0,
                                             "depth": 0.5, "fade_mm": 30.0})
    big = shells.LoftMesh(m.sections * K, True, m.apex * K, P * K, T, C * K,
                          {"points": [(C + [-0.05, R, 0.0]) * K, (C + [0.05, R, 0.0]) * K], "width_cm": 2.0,
                           "depth": 0.5, "fade_mm": 30.0}, 1.0)
    for layer in (-20.0, 0.0, 15.0):
        assert np.abs(big.layer_points(layer) - m.layer_points(layer) * K).max() < 1e-6 * K
    assert np.allclose(big.height_mm, m.height_mm, atol=1e-6) and (big.guarded == m.guarded).all()
    X = m.point([0.3, 0.6], [0.4, 0.7], [7.0, -3.0])
    assert np.allclose(big.coords(X * K)[2], [7.0, -3.0], atol=0.05)
    assert big.layer_floor_mm() == m.layer_floor_mm() and big.layer_text(10.0) == m.layer_text(10.0)
    assert big.length_cm() == pytest.approx(m.length_cm() * 1.0, rel=1e-9) and m.length_cm() > 10


def test_the_older_shells_at_1_cm_a_unit_give_the_same_mm():
    P, T = dome()
    keys = [[0, 20.0], [8, 15.0], [14, 30.0]]
    cap = shells.CapMesh(C + [0, R, 0], keys, P, T, centre=C, cm_per_unit=U)
    big = shells.CapMesh((C + [0, R, 0]) * K, keys, P * K, T, centre=C * K, cm_per_unit=1.0)
    assert np.abs(big.points(1.0) - cap.points(1.0) * K).max() < 1e-6 * K
    X = cap.points(0.6)[::40]
    assert np.allclose(big.coords(X * K)[3], cap.coords(X)[3], atol=1e-6)
    sh = shells.SheetMesh(LINE, BOTTOM, BEND, C, 32, U)
    sb = shells.SheetMesh(np.array(LINE) * K, np.array(BOTTOM) * K, BEND, C * K, 32, 1.0)
    assert np.abs(sb.point(0.3, 0.5, 12.0) - sh.point(0.3, 0.5, 12.0) * K).max() < 1e-6 * K
    assert sb.coords(sh.point(0.3, 0.5, 12.0) * K)[2] == pytest.approx(12.0, abs=0.05)
    sc, sk = shells.Scalp.of(P, T, C, U), shells.Scalp.of(P * K, T, C * K, 1.0)
    assert np.allclose(sk.height_mm((C + [0, R + 0.004, 0])[None] * K), 4.0, atol=0.05)
    assert np.allclose(sc.height_mm((C + [0, R + 0.004, 0])[None]), 4.0, atol=0.05)


def test_draw_guard_and_part_line_at_1_cm_a_unit():
    from tools.fx.grooming import cap_tool, shell_draw as sd
    P, T = dome()
    s = sd.Surface(P * K, T, None, "scalp")
    assert sd.ShellStroke(s, s, cm_per_unit=1.0).guard == pytest.approx(shells.GUARD_MM / 10.0)
    assert sd.ShellStroke(s, s, cm_per_unit=U).guard == pytest.approx(shells.GUARD_MM / 1000.0)
    keys = [[0, 20.0], [8, 15.0], [14, 30.0]]
    cap = shells.CapMesh(C + [0, R, 0], keys, P, T, centre=C, cm_per_unit=U)
    big = shells.CapMesh((C + [0, R, 0]) * K, keys, P * K, T, centre=C * K, cm_per_unit=1.0)
    line = [C + [x, R, 0.01] for x in (-0.02, 0.0, 0.02)]
    a = cap_tool.part_line(cap, line)
    b = cap_tool.part_line(big, np.array(line) * K)
    assert np.abs(b - a * K).max() < 1e-6 * K
