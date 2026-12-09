"""v0.4 W1: measured locks (docs/plans/grooming_v0_4.md, block "W1"): Section default "Measured" (the stored card's
outline as section keys), the lock's stack and key, Detect keeping a measured lock whose piece is gone, the adapter's
pure helpers. The network half (injection, VEX) is checked by hython in the sandbox (t136_w1)."""
from __future__ import annotations

import math

import numpy as np
import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config, effects as fx, effects_net, logic, model
from tools.fx.grooming.logic import DetectReport, Match, MeshPiece


def _record(k: int = 5, seed: int = 0) -> model.Measured:
    rng = np.random.default_rng(seed)
    u = np.linspace(0, 1, k)
    return model.Measured.make(
        date="2026-12-07", piece="Geo_HairBang01", samples=4000, unit_cm=1.0, u=u.astype(np.float32),
        points=np.stack([u * 3, u * 10, u * 0.5], 1).astype(np.float32), tangent=np.tile([0, 1, 0], (k, 1)),
        axis=np.tile([1, 0, 0], (k, 1)), width=np.full(k, 1.5, np.float32), depth=np.full(k, 0.2, np.float32),
        twist=np.zeros(k), outline=rng.uniform(0.5, 1.4, (k, config.MEASURED_ANGLES)))


def _data(measured: bool = True) -> model.GroomData:
    d = model.GroomData(groups=[model.Group(id="g", name="g")],
                        locks=[model.Lock(id=1, name="g_01", group="g", root=(0, 0, 0), length=10.0),
                               model.Lock(id=2, name="g_02", group="g", root=(5, 0, 0), length=10.0)])
    if measured:
        d.lock(1).measured = _record()
    return d


def _section(stack):
    return next((e for e in stack if e.kind == "section"), None)


# ---- the stack: Section runs on a measured lock, its default reads "measured" ----

def test_measured_lock_runs_section_by_default():
    d = _data()
    sec = _section(d.lock_stack(1))
    assert sec is not None
    keys = sec.params["value"]["keys"]
    assert [k["shape"] for k in keys] == [config.SECTION_MEASURED]
    assert keys[0]["measured"] == model.measured_digest(d.lock(1).measured)
    assert _section(d.lock_stack(2)) is None            # an unmeasured mesh lock: today's card, no Section


def test_measured_key_changes_with_the_record_and_flip():
    d = _data()
    k1 = effects_net.stack_key(d.lock_stack(1))
    d.lock(1).measured = _record(seed=3)
    k2 = effects_net.stack_key(d.lock_stack(1))
    d.lock(1).root_flip = True
    k3 = effects_net.stack_key(d.lock_stack(1))
    assert len({k1, k2, k3}) == 3


def test_a_shape_the_artist_set_stays():
    d = _data()
    d.lock(1).overrides[model.SECTION_SETTING] = {"keys": [{"u": 0.0, "shape": "ellipse"}], "override_mesh": False}
    keys = _section(d.lock_stack(1)).params["value"]["keys"]
    assert [k["shape"] for k in keys] == ["ellipse"]


def test_unmeasured_lock_reads_measured_shape_as_box():
    assert fx.clean_key({"u": 0.0, "shape": config.SECTION_MEASURED}) == {"u": 0.0, "shape": "measured"}
    R = fx.key_table({"u": 0.0, "shape": config.SECTION_MEASURED})
    assert np.allclose(R, fx.box_table())


def test_unmeasured_lock_stack_unchanged():
    """An old (unmeasured) lock's stack and key are what they were: nothing measures on open."""
    d = _data(measured=False)
    assert d.lock_stack(1) == d.lock_stack(2) and _section(d.lock_stack(1)) is None


# ---- packing the measured section ----

def test_pack_measured_keys_are_the_stations():
    rec = _record()
    spec = {"keys": [{"u": 0.0, "shape": config.SECTION_MEASURED}], "override_mesh": False}
    keys = effects_net.section_keys(spec, None, rec)
    assert [k[0] for k in keys] == pytest.approx(list(rec.values("u")))
    for (u, R, a), row in zip(keys, rec.rows("outline")):
        assert a == -1.0
        assert np.allclose(R, logic.outline_rays(row))
    # without a record a measured key is the box, one key
    (u0, R0, a0), = effects_net.section_keys(spec, None)
    assert u0 == 0.0 and a0 == -1.0 and np.allclose(R0, fx.box_table(), atol=1e-6)


def test_pack_measured_flipped_reverses_and_mirrors():
    rec = _record(k=4)
    spec = {"keys": [{"u": 0.0, "shape": config.SECTION_MEASURED}], "override_mesh": False}
    a = effects_net.section_keys(spec, None, rec)
    b = effects_net.section_keys(spec, None, rec, flip=True)
    n = config.SECTION_RAYS
    assert [k[0] for k in b] == pytest.approx([1 - k[0] for k in reversed(a)])
    Ra, Rb = np.asarray(a[0][1]), np.asarray(b[-1][1])
    assert np.allclose(Rb, Ra[(-np.arange(n)) % n])      # (a, b) -> (a, -b): theta -> -theta


def test_pack_mixed_keys_blend_at_the_stations():
    rec = _record(k=3)
    spec = {"keys": [{"u": 0.0, "shape": config.SECTION_MEASURED}, {"u": 1.0, "shape": "ellipse", "aspect": 0.5}],
            "override_mesh": False}
    keys = effects_net.section_keys(spec, None, rec)
    assert [k[0] for k in keys] == pytest.approx([0.0, 0.5, 1.0])
    ell = np.asarray(fx.key_table({"u": 1.0, "shape": "ellipse"}))
    mid = np.asarray(logic.outline_rays(rec.rows("outline")[1]))
    assert np.allclose(keys[1][1], 0.5 * mid + 0.5 * ell)
    # keys_at's aspect rule: at a key its own (-1 at the measured key), between them the one that has one
    assert keys[0][2] == -1.0 and keys[1][2] == 0.5 and keys[2][2] == 0.5
    assert np.allclose(keys[2][1], ell)


def test_pack_lock_carries_the_measured_keys():
    d = _data()
    row = effects_net.pack_lock(d.lock_stack(1), 1.0, None, d.lock(1).measured)
    assert len(row["fx_sec_u"]) == d.lock(1).measured.k
    assert len(row["fx_sec_R"]) == d.lock(1).measured.k * config.SECTION_RAYS
    assert row["fx_sec"][0] == 1.0


# ---- Detect and the adapter's pure helpers ----

def _piece(i, root=(0.0, 0.0, 0.0)):
    return MeshPiece(index=i, name="", root=root, length=10.0, direction=(0.0, -1.0, 0.0))


def test_detect_keeps_a_measured_lock_whose_piece_is_gone():
    d = _data()
    rep = DetectReport(matches=[Match(0, 2, "ok")], orphaned=[1])
    out = ga.apply_detect(d, [_piece(0, root=(5, 0, 0))], ["g"], rep)
    assert [lk.id for lk in out.locks] == [1, 2] and out.lock(1).is_measured and not out.orphans
    d2 = _data(measured=False)
    out2 = ga.apply_detect(d2, [_piece(0, root=(5, 0, 0))], ["g"], rep)
    assert [lk.id for lk in out2.locks] == [2] and [o.id for o in out2.orphans] == [1]


def test_unmeasured_ids_and_section_edits():
    d = _data()
    d.locks.append(model.Lock(id=3, name="drawn_01", group="g", source="drawn", curve=[(0, 0, 0), (0, 1, 0)],
                              width_cm=1.0, depth_cm=0.3))
    assert ga.unmeasured_ids(d) == [2]
    lk = d.lock(1)
    assert not ga.section_edits(lk)
    lk.widths = [1.0, 1.2]
    assert ga.section_edits(lk)
    lk.widths = []
    lk.overrides[model.SECTION_SETTING] = {"keys": [{"u": 0.0, "shape": "box"}], "override_mesh": False}
    assert ga.section_edits(lk)
    assert ga.MEASURE_OFFER.format(n=2).startswith("2 locks")
    assert config.UNDO_MEASURE.startswith(config.HDA_LABEL) and config.UNDO_MEASURE_AGAIN.startswith(config.HDA_LABEL)
    assert not math.isnan(model.measured_section(fx.section_auto(), d.lock(1).measured)["keys"][0]["u"])


def test_near_equal_stations_merge():
    """Round 2: a station whose outline lies on the blend of the kept stations either side is no key of its own."""
    n = config.SECTION_RAYS
    u = np.linspace(0, 1, 9)
    R = np.ones((9, n)) + u[:, None] * 0.2                  # a straight blend: the ends alone
    assert effects_net.merged_stations(u, R) == [0, 8]
    R2 = np.ones((9, n)) + np.minimum(u, 0.5)[:, None] * 0.2     # a knee at the middle station: kept
    assert effects_net.merged_stations(u, R2) == [0, 4, 8]
    R3 = R.copy()
    R3[4] += 0.5 * config.MEASURED_KEY_TOL                  # within the tolerance: merged
    assert effects_net.merged_stations(u, R3) == [0, 8]
    assert effects_net.merged_stations(u[:2], R[:2]) == [0, 1]


def test_measured_smooth_keeps_a_steady_card_and_calms_noise():
    """Round 3: the outline (as an area) and centre smoothed along the stations; a constant card stays itself."""
    n = config.MEASURED_ANGLES
    R = np.full((12, n), 0.8)
    C = np.tile([0.1, -0.2], (12, 1))
    R1, C1 = logic.measured_smooth(R, C)
    assert np.allclose(R1, R) and np.allclose(C1, C)
    rng = np.random.default_rng(1)
    Rn = R * rng.uniform(0.8, 1.2, R.shape)
    R2, _ = logic.measured_smooth(Rn, C)
    assert np.abs(np.diff(R2, axis=0)).mean() < 0.3 * np.abs(np.diff(Rn, axis=0)).mean()
    R3, C3 = logic.measured_smooth(Rn[:1], C[:1])
    assert np.allclose(R3, Rn[:1]) and np.allclose(logic.measured_smooth(Rn, C, 0)[0], Rn)


def _tapered_card(n=6000, tip=12.0, seed=0):
    """Samples of a flat card along +y from 0 to `tip`, width 2 at the root narrowing to 0 at the tip (x across,
    z through, thickness 0.4 x its width)."""
    rng = np.random.default_rng(seed)
    y = rng.uniform(0, tip, n)
    w = 2.0 * (1 - y / tip)
    return np.stack([rng.uniform(-0.5, 0.5, n) * w, y, rng.uniform(-0.5, 0.5, n) * 0.4 * w], 1)


def _spine(k=11, end=10.0):
    y = np.linspace(0, end, k)
    P = np.stack([np.zeros(k), y, np.zeros(k)], 1)
    w = 2.0 * (1 - y / 12.0)
    return P, np.tile([0.0, 1, 0], (k, 1)), np.tile([1.0, 0, 0], (k, 1)), w, 0.4 * w, np.zeros(k)


def test_measured_tip_runs_on_to_the_cards_point():
    """2026-12-08 (pointed tips): a spine that stops 2 short of the card's point is run on to it, narrowing to it."""
    P, T, A, W, D, Tw = _spine()
    S = _tapered_card()
    Pn, Tn, An, Wn, Dn, Twn, u, added = logic.measured_tip(P, T, A, W, D, Tw, S)
    assert added >= 2 and len(Pn) == 11 + added
    assert np.allclose(Pn[:11], P) and np.allclose(Tn[:11], T) and np.allclose(Wn[:11], W)
    assert 11.7 < Pn[-1, 1] <= 12.0 and abs(Pn[-1, 0]) < 0.1
    assert Wn[-1] == pytest.approx(config.MEASURED_TIP_WIDTH_MIN * W[-1]) and np.all(np.diff(Wn[10:]) <= 1e-12)
    assert Wn[11] < W[-1] and np.all(np.diff(Dn[10:]) <= 1e-12)
    assert u[0] == 0 and u[-1] == pytest.approx(1.0) and np.all(np.diff(u) > 0)
    assert np.allclose(np.linalg.norm(Tn, axis=1), 1) and np.allclose(np.einsum("ij,ij->i", Tn, An), 0, atol=1e-9)


def test_measured_tip_leaves_a_spine_that_reaches_the_point():
    P, T, A, W, D, Tw = _spine(end=12.0 - 0.01)
    out = logic.measured_tip(P, T, A, W, D, Tw, _tapered_card())
    assert out[-1] == 0 and np.allclose(out[0], P)


def test_measured_tip_at_the_start_for_a_flipped_lock():
    P, T, A, W, D, Tw = _spine()
    S = _tapered_card()
    rev = logic.measured_tip(P[::-1], -T[::-1], A[::-1], W[::-1], D[::-1], Tw[::-1], S, at_start=True)
    fwd = logic.measured_tip(P, T, A, W, D, Tw, S)
    assert rev[-1] == fwd[-1]
    assert np.allclose(rev[0][::-1], fwd[0]) and np.allclose(rev[3][::-1], fwd[3])
    assert np.allclose(-rev[1][::-1], fwd[1])       # the tangents keep the record's direction (tip to root)


def test_measured_tip_ignores_a_curled_caps_far_side():
    """A card curled back over itself (Helen's base caps): its far side lies past the spine's end along the last
    tangent but is nearest other stations; only the end's own samples set the point, within the share cap."""
    P, T, A, W, D, Tw = _spine()
    S = _tapered_card()
    far = S[S[:, 1] < 6] + np.array([0.0, 0.0, 0.0])
    far[:, 1] = 30.0 - far[:, 1]          # a strip at y 24..30, nearest the end station only through y
    far[:, 0] += 5.0                      # beside the spine: its nearest station is the last
    far2 = S[S[:, 1] < 6].copy()
    far2[:, 2] += 3.0                     # behind the root half, past nothing: never counted
    out = logic.measured_tip(P, T, A, W, D, Tw, np.vstack([S, far2]))
    assert 11.7 < out[0][-1, 1] <= 12.0
    capped = logic.measured_tip(P, T, A, W, D, Tw, np.vstack([S, far]))
    assert capped[0][-1, 1] <= 10.0 + config.MEASURED_TIP_MAX_SHARE * 10.0 + 1e-9


def test_measured_tip_ends_on_the_point_it_is_given():
    """2026-12-08 (the user: "the mesh's tip gathers into a single point"): given the card's own point (the mesh's
    vertex farthest along it), the run-on ends exactly there, also off the spine's line, for a flipped lock too."""
    P, T, A, W, D, Tw = _spine()
    S = _tapered_card()
    pt = np.array([0.3, 12.0, 0.1])
    out = logic.measured_tip(P, T, A, W, D, Tw, S, point=pt)
    assert out[-1] >= 3 and np.allclose(out[0][-1], pt)
    rev = logic.measured_tip(P[::-1], -T[::-1], A[::-1], W[::-1], D[::-1], Tw[::-1], S, at_start=True, point=pt)
    assert np.allclose(rev[0][0], pt) and rev[-1] == out[-1]
    behind = logic.measured_tip(P, T, A, W, D, Tw, S, point=np.array([0.0, 9.0, 0.0]))   # behind the end: samples
    assert np.allclose(behind[0][-1], logic.measured_tip(P, T, A, W, D, Tw, S)[0][-1])


def test_measured_tip_takes_the_cards_point_from_its_vertices():
    """The card's point is its vertex nearest the last station farthest past it, not a sample's percentile."""
    P, T, A, W, D, Tw = _spine()
    S = _tapered_card()
    V = np.array([[0.2, 11.9, 0.0], [0.0, 11.0, 0.1], [-0.5, 10.4, 0.0], [0.0, 0.0, 0.0]])
    out = logic.measured_tip(P, T, A, W, D, Tw, S, vertices=V)
    assert np.allclose(out[0][-1], V[0])
