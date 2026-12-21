"""t165: Measure by the card's own edge loops (`logic.card_rings`, `logic.loop_record`), the record's `method` / `note`,
and the method passed from the panel. Samples stays as it was; an old record keeps its bytes and digest."""
from __future__ import annotations

import json
import types

import numpy as np
import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config, logic, model


def _box_card(n: int = 8, width: float = 2.0, depth: float = 0.5, step: float = 1.0, tip: float | None = None):
    """A box strip along z: `n` rectangular loops of 4 points, closed by a quad at the root and at the tip; with
    `tip` the last loop is followed by a single point that far past it (a pointed tip, four quads... as triangles,
    so the card is no longer clean) unless None."""
    P = []
    for i in range(n):
        z = i * step
        hw, hd = width / 2, depth / 2
        P += [(-hw, -hd, z), (hw, -hd, z), (hw, hd, z), (-hw, hd, z)]
    F = []
    for i in range(n - 1):
        a, b = 4 * i, 4 * (i + 1)
        for j in range(4):
            F.append([a + j, a + (j + 1) % 4, b + (j + 1) % 4, b + j])
    F.append([3, 2, 1, 0])
    last = 4 * (n - 1)
    if tip is None:
        F.append([last, last + 1, last + 2, last + 3])
    else:
        P.append((0.0, 0.0, (n - 1) * step + tip))
        t = len(P) - 1
        for j in range(4):
            F.append([last + j, last + (j + 1) % 4, t])
    return F, np.asarray(P, float)


def test_a_clean_box_strip_is_read_by_its_loops():
    F, P = _box_card(8)
    cr = logic.card_rings(F, P, first=P[:4].mean(0))
    assert cr.why == ""
    assert len(cr.rings) == 6                         # the end quads close the card: their points are the caps
    assert sorted(cr.cap0) == [0, 1, 2, 3] and sorted(cr.cap1) == [28, 29, 30, 31]
    centres = np.array([P[r].mean(0) for r in cr.rings])
    assert np.all(np.diff(centres[:, 2]) > 0)        # starts at the end nearest `first`


def test_the_chain_starts_at_the_end_nearest_first():
    F, P = _box_card(8)
    cr = logic.card_rings(F, P, first=P[-4:].mean(0))
    centres = np.array([P[r].mean(0) for r in cr.rings])
    assert np.all(np.diff(centres[:, 2]) < 0)


def test_triangles_fall_back_with_a_reason():
    F, P = _box_card(8, tip=1.0)
    assert logic.card_rings(F, P).why == "it has triangles"


def test_too_few_loops_fall_back():
    F, P = _box_card(4)
    why = logic.card_rings(F, P).why
    assert why and "loops" in why


def test_no_faces():
    assert logic.card_rings([], np.zeros((0, 3))).why == "no faces"


def test_loop_record_spaces_stations_evenly_and_reads_the_section():
    F, P = _box_card(10, width=2.0, depth=0.5)
    cr = logic.card_rings(F, P, first=P[:4].mean(0))
    SP, T, SA, SW, SD, Tw, u, SR, SC = logic.loop_record(P, cr, 24)
    assert len(SP) == 24
    seg = np.linalg.norm(np.diff(SP, axis=0), axis=1)
    assert seg.max() - seg.min() < 1e-6 * seg.mean() + 1e-9      # even along the arc
    mid = slice(4, 20)
    assert np.allclose(SW[mid], 2.0, atol=1e-6)
    assert np.allclose(SD[mid], 0.5, atol=1e-6)
    assert np.allclose(np.abs(T[mid, 2]), 1.0, atol=1e-6)
    assert np.allclose(Tw, Tw[0], atol=1e-6)                     # a straight box does not twist
    assert u[0] == pytest.approx(0.0) and u[-1] == pytest.approx(1.0)


def _turning_card(angles, widths, depths, step=0.25, points=24, zs=None):
    """A tube of elliptic loops along z, each with its own width axis angle (deg) and size, as a quad strip."""
    P, F = [], []
    zs = [i * step for i in range(len(angles))] if zs is None else zs
    a = np.linspace(0, 2 * np.pi, points, endpoint=False)
    for th, w, d, z in zip(np.radians(angles), widths, depths, zs):
        x, y = 0.5 * w * np.cos(a), 0.5 * d * np.sin(a)
        P += list(np.column_stack([x * np.cos(th) - y * np.sin(th), x * np.sin(th) + y * np.cos(th), np.full(points, z)]))
    for i in range(len(angles) - 1):
        for j in range(points):
            F.append([points * i + j, points * i + (j + 1) % points, points * (i + 1) + (j + 1) % points, points * (i + 1) + j])
    return F, np.asarray(P, float)


def _turns(T, A):
    """The width axis's turn at each station against the one before's carried along (deg)."""
    out = []
    for t0, t1, a0, a1 in zip(T, T[1:], A, A[1:]):
        a = a0 - t1 * (a0 @ t1)
        out.append(abs(np.degrees(np.arctan2(np.cross(a, a1) @ t1, a @ a1))))
    return np.array(out)


def _ellipse_gap(rec, angle_at, w_at, d_at):
    """The largest distance between a record's outline points and the tube's ellipse there (along the ray)."""
    SP, T, SA, SW, SD, Tw, u, SR, SC = rec
    a = 2 * np.pi * np.arange(SR.shape[1]) / SR.shape[1]
    worst = 0.0
    for k in range(3, len(SP) - 3):
        B = np.cross(T[k], SA[k])
        X = (SC[k, 0] + SR[k] * np.cos(a))[:, None] * SA[k] * SW[k] / 2 + (SC[k, 1] + SR[k] * np.sin(a))[:, None] * B * SD[k] / 2
        th, z = np.radians(angle_at(SP[k, 2])), SP[k, 2]
        x, y = X[:, 0] * np.cos(th) + X[:, 1] * np.sin(th), -X[:, 0] * np.sin(th) + X[:, 1] * np.cos(th)
        r = np.hypot(x, y)
        worst = max(worst, float(np.abs(r - r / np.hypot(x / (w_at(z) / 2), y / (d_at(z) / 2))).max()))
    return worst


def test_the_width_axis_turns_without_a_step_where_a_lock_is_near_round():
    """hair_base_06: flat, near round two thirds down, flat again 40 deg round. The near round loops kept the angle
    before them and the next one took its own at once: 35 deg in one 0.7 cm station, a step across mesh and hair."""
    n = 60
    flat = np.abs(np.linspace(-1, 1, n)) ** 0.7
    w, d = 3.2 + 0.8 * flat, np.full(n, 3.0)
    ang = np.where(np.arange(n) < n // 2, 0.0, 40.0)
    F, P = _turning_card(ang, w, d)
    rec = logic.loop_record(P, logic.card_rings(F, P, first=P[:24].mean(0)), 49)
    assert _turns(rec[1], rec[2])[1:-1].max() < 12.0
    z = np.arange(n) * 0.25
    gap = _ellipse_gap(rec, lambda s: np.interp(s, z, ang), lambda s: np.interp(s, z, w), lambda s: np.interp(s, z, d))
    assert gap < 0.06                                            # 3 - 4 cm wide: the outline still is the card


def test_a_turn_of_a_flat_lock_is_kept():
    """A flat card that really twists (90 deg over its length) keeps its own axes: only steps are spread."""
    n = 60
    ang = np.linspace(0, 90, n)
    F, P = _turning_card(ang, np.full(n, 3.0), np.full(n, 1.0))
    SP, T, SA, *_ = logic.loop_record(P, logic.card_rings(F, P, first=P[:24].mean(0)), 49)
    want = np.radians(np.interp(SP[:, 2], np.arange(n) * 0.25, ang))
    off = np.abs(SA[:, 0] * np.sin(want) - SA[:, 1] * np.cos(want))
    assert np.degrees(np.arcsin(off[2:-2].max())) < 1.5


def test_loops_on_top_of_each_other_at_the_root_do_not_turn_the_section():
    """hair_back_17: the first loops lie 0.01-0.04 cm apart, so the steps between their centres point anywhere; the
    root section was read across that direction (0.26 cm wide for a 2.1 cm loop, its axis 77 deg off)."""
    n = 40
    zs = np.r_[0.0, 0.002, 0.004, 0.006, 0.3 * np.arange(1, n - 3)]
    F, P = _turning_card(np.zeros(n), np.full(n, 3.0), np.full(n, 1.2), zs=zs)
    for i, dx in enumerate((0.0, 0.012, -0.004, 0.006)):         # centres a hair's breadth aside
        P[24 * i:24 * (i + 1), 0] += dx
    cr = logic.card_rings(F, P, first=P[:24].mean(0))
    cr = logic.CardRings([list(range(24 * i, 24 * (i + 1))) for i in range(n)], cr.cap0[:0], cr.cap1[:0], "")
    SP, T, SA, SW, SD, *_ = logic.loop_record(P, cr, 49)
    assert SW[0] == pytest.approx(3.0, abs=0.05) and SD[0] == pytest.approx(1.2, abs=0.05)
    assert _turns(T, SA)[:3].max() < 3.0


def test_carried_angle_spreads_only_what_is_too_fast():
    s = np.linspace(0, 10, 101)
    slow = 0.2 * s
    size = np.ones(101)
    assert np.allclose(logic.carried_angle(slow, np.ones(101, bool), s, size, 0.5), slow)
    step = np.where(s < 5, 0.0, 1.0)
    got = logic.carried_angle(step, np.ones(101, bool), s, size, 0.5)
    assert np.abs(np.diff(got)).max() <= 0.5 * 0.1 + 1e-9
    assert got[0] == pytest.approx(0.0) and got[-1] == pytest.approx(1.0)
    none = np.zeros(101, bool)                                   # round all along: its own angles are all there is
    assert np.allclose(logic.carried_angle(slow, none, s, size, 0.5), slow)


def test_a_blunt_tip_keeps_its_width_and_middle():
    """A blunt end (1 cm past the last loop of a 4 cm card): the tip narrows only as `tip_keep` lets it and ends on
    the cap's middle, not on a corner (hair_back_11 narrowed to a point in the first build: 1,295 strands over 60 deg
    against Sample's 426)."""
    F, P = _box_card(10, width=4.0, depth=0.5)
    cr = logic.card_rings(F, P, first=P[:4].mean(0))
    SP, T, SA, SW, SD, *_ = logic.loop_record(P, cr, 24)
    assert SW[-1] == pytest.approx(4.0 * logic.tip_keep(4.0, 1.0), rel=1e-6)
    assert np.allclose(SP[:, :2], 0.0, atol=1e-9)


def test_tip_keep_limits_the_taper():
    lo = config.MEASURED_TIP_WIDTH_MIN
    assert logic.tip_keep(5.0, 0.0) == 1.0
    assert logic.tip_keep(5.0, 0.9) == pytest.approx(1 - 2 * config.MEASURED_LOOP_TIP_SLOPE * 0.9 / 5.0)
    assert logic.tip_keep(0.3, 2.0) == lo                        # pointed: down to the vertex
    assert logic.tip_keep(0.0, 1.0) == lo


# ---- the record: method / note, old records unchanged ----

def _record(**kw) -> model.Measured:
    k = 5
    u = np.linspace(0, 1, k)
    return model.Measured.make(
        date="2026-12-09", piece="Geo_X", samples=0, unit_cm=1.0, u=u, points=np.stack([u, u * 0, u * 0], 1),
        tangent=np.tile([1, 0, 0], (k, 1)), axis=np.tile([0, 1, 0], (k, 1)), width=np.ones(k), depth=np.ones(k) * 0.2,
        twist=np.zeros(k), outline=np.ones((k, config.MEASURED_ANGLES)), **kw)


def test_an_old_record_keeps_its_digest_and_bytes():
    old = _record()
    assert old.method == "" and old.note == ""
    d = model.GroomData(asset="a")
    d.locks.append(model.Lock(id=1, name="x", group="g", measured=old))
    text = d.to_json()
    rec = json.loads(text)["locks"][0]["measured"]
    assert "method" not in rec and "note" not in rec
    again = model.GroomData.from_json(text)
    assert again.to_json() == text
    assert model.measured_digest(again.lock(1).measured) == model.measured_digest(old)


def test_method_and_note_round_trip_and_change_the_digest():
    rec = _record(method="sample", note="it has triangles")
    d = model.GroomData(asset="a")
    d.locks.append(model.Lock(id=1, name="x", group="g", measured=rec))
    back = model.GroomData.from_json(d.to_json()).lock(1).measured
    assert (back.method, back.note) == ("sample", "it has triangles")
    assert model.measured_digest(back) != model.measured_digest(_record())


def test_an_unknown_method_is_a_newer_record():
    rec = _record(method="loop")
    d = model.GroomData(asset="a")
    d.locks.append(model.Lock(id=1, name="x", group="g", measured=rec))
    raw = json.loads(d.to_json())
    raw["locks"][0]["measured"]["method"] = "voxels"
    with pytest.raises(model.NewerRecord):
        model.clean_measured(raw["locks"][0]["measured"])


def test_measured_by_words():
    assert model.measured_by(None) == ""
    assert model.measured_by(_record(method="loop")) == "Edge loops"
    assert model.measured_by(_record(method="sample")) == "Samples"
    assert model.measured_by(_record()) == "Samples"
    assert model.measured_by(_record(method="sample", note="it has triangles")) == "Samples (it has triangles)"


def test_measure_summary():
    d = model.GroomData(asset="a")
    d.locks += [model.Lock(id=1, name="a1", group="g", measured=_record(method="loop")),
                model.Lock(id=2, name="a2", group="g", measured=_record(method="loop")),
                model.Lock(id=3, name="a3", group="g", measured=_record(method="sample", note="it has triangles")),
                model.Lock(id=4, name="a4", group="g")]
    assert ga.measure_summary(d, [1, 2, 3, 4]) == "2 by edge loops, 1 by samples (a3: it has triangles)"
    assert ga.measure_summary(d, [4]) == ""


def test_measure_records_refuses_an_unknown_method():
    with pytest.raises(ValueError):
        ga.measure_records(None, None, "voxels")


# ---- the panel passes the method ----

def test_controller_passes_the_method_and_falls_back_for_old_adapters():
    from tools.fx.grooming import controller as cmod
    c = cmod.GroomController.__new__(cmod.GroomController)
    c.view = types.SimpleNamespace(measure_method=lambda: "sample")
    seen = {}

    def new(*a, method=None):
        seen["m"] = method
        return "ok"

    assert c._measure_call(new, 1) == "ok" and seen["m"] == "sample"

    def old(*a):
        return "old"

    assert c._measure_call(old, 1) == "old"
    c.view = types.SimpleNamespace()
    assert c.measure_method() == config.MEASURE_DEFAULT == "loop"


# ---- round 2: sections from the card's cuts near the tip (the user's drawing of hair_back_08) ----

def _slanted_card(n: int = 16, width: float = 2.0, depth: float = 0.4, lean: int = 8, slant: float = 1.6):
    """A box strip along z whose last `lean` loops lean: their points on the -x side stop short, so the card's end runs
    from the -x side, `slant` before the end, down to the +x side (a fanned / slanted end)."""
    F, P = _box_card(n, width=width, depth=depth)
    P = P.copy()
    z_end = (n - 1) * 1.0
    for i in range(n - lean, n):
        for j in range(4):
            p = 4 * i + j
            x = P[p, 0]
            share = (i - (n - lean)) / (lean - 1)
            short = slant * share * (width / 2 - x) / width          # the -x side short by up to `slant`
            P[p, 2] = P[p, 2] - short
    return F, P, z_end


def test_the_cutter_reads_a_box_section():
    F, P = _box_card(8, width=2.0, depth=0.5)
    c = logic.CardCutter(P, F)
    Q = c.cut((0.0, 0.0, 3.5), (0.0, 0.0, 1.0))
    assert len(Q) == 4
    assert np.ptp(Q[:, 0]) == pytest.approx(2.0) and np.ptp(Q[:, 1]) == pytest.approx(0.5)
    assert c.cut((0.0, 0.0, 99.0), (0.0, 0.0, 1.0)) is None


def test_a_slanted_end_narrows_along_its_end_with_faces():
    """The card's -x side ends `slant` before its +x side: at a station there the card is only as wide as the rails
    still running (2 x (z_end - z) / slant). The loops lean along that end and read the full width."""
    F, P, z_end = _slanted_card()
    cr = logic.card_rings(F, P, first=P[:4].mean(0))
    assert cr.why == ""
    ring = logic.loop_record(P, cr, 32)
    cut = logic.loop_record(P, cr, 32, faces=F)
    SP = cut[0]
    for k in range(26, 31):
        true = min(2.0, 2.0 * (z_end - SP[k, 2]) / 1.6)
        assert abs(cut[3][k] - true) < 0.2, k
    assert np.all(np.diff(cut[3][20:]) <= 1e-3)                 # narrowing down the end, no step up
    assert cut[3][5] == pytest.approx(ring[3][5])               # before the tip share: the loops' section


def test_with_faces_the_tip_runs_down_the_rails_to_the_cards_vertex():
    """Past the last loop the path runs through the middle of what is left of the card (the rails not yet ended) to
    the last rail's end, the card's vertex, narrowing as it goes: no step sideways at the last station."""
    F, P, _ = _slanted_card()
    cr = logic.card_rings(F, P, first=P[:4].mean(0))
    SP, T, SA, SW = logic.loop_record(P, cr, 32, faces=F)[:4]
    far = P[cr.cap1][np.argmax(P[cr.cap1][:, 2])]
    assert np.allclose(SP[-1], far)
    turn = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", T[1:], T[:-1]), -1, 1)))
    assert turn.max() < 30.0
    assert np.all(np.diff(SW[-6:]) <= 1e-3)


# ---- t165 round 3: the card's rails in the record ----

def _rails_of_box(n: int = 10):
    F, P = _box_card(n, width=2.0, depth=0.5)
    cr = logic.card_rings(F, P, first=P[:4].mean(0))
    rails, nr = logic.card_rails(P, F, cr, P[:, 2])
    return F, P, cr, rails, nr


def test_card_rails_follow_the_loops_one_edge_at_a_time():
    F, P, cr, rails, nr = _rails_of_box()
    assert nr == len(cr.rings) and len(rails) == 4
    for r in rails:
        assert len(r) == nr + 1 and r[-1] in set(cr.cap1)   # on past the last loop to the end edge, then stops
        assert np.all(np.diff(P[r, 2]) > 0)
        xy = P[r][:, :2]
        assert np.allclose(xy, xy[0])                    # one lengthwise edge, not across


def test_card_rails_refuse_a_card_not_read_by_its_loops():
    F, P = _box_card(8, tip=1.0)
    got, why = logic.card_rails(P, F, logic.card_rings(F, P), P[:, 2])
    assert got is None and why


def _decode_rails(v):
    nt, nb, ns = int(v[0]), int(v[1]), int(v[2])
    return nt, nb, ns, v[3], np.asarray(v[4 + nt + nb:]).reshape(nt + nb, ns, 3)


def test_rail_record_offsets_put_the_rails_back_in_the_spines_frame():
    F, P, cr, rails, nr = _rails_of_box()
    SP, T, SA = logic.loop_record(P, cr, 24)[:3]
    v = logic.rail_record(P, rails, nr, SP, SA, samples=12, cap=3)
    nt, nb, ns, cap, D = _decode_rails(v)
    assert ns == 12 and cap == pytest.approx(8 / 11)
    assert nt + nb == len(rails) + 2                     # the two chains share the width axis's end rails
    assert model.rails_ok(v)
    K = len(SP)
    for j in range(nt + nb):
        for u, a, b in D[j]:
            x = u * (K - 1)
            i = min(int(np.floor(x)), K - 2)
            f = x - i
            c = SP[i] * (1 - f) + SP[i + 1] * f
            ax = SA[i] * (1 - f) + SA[i + 1] * f
            ax /= np.linalg.norm(ax)
            mn = np.cross(T[i] * (1 - f) + T[i + 1] * f, ax)
            mn /= np.linalg.norm(mn)
            q = c + ax * a + mn * b
            assert np.min(np.linalg.norm(P[:, :2] - q[:2], axis=1)) < 1e-6   # on a lengthwise edge of the box
            assert abs(abs(a) - 1.0) < 1e-6 and abs(abs(b) - 0.25) < 1e-6   # the box's corners, width 2, depth 0.5
    top, bot = D[:nt], D[nt:]
    assert top[:, :, 2].mean() > bot[:, :, 2].mean()     # the top chain lies on the depth axis's + side
    assert top[0, 0, 1] < 0 < top[-1, 0, 1] and bot[0, 0, 1] < 0 < bot[-1, 0, 1]   # each from -width to +width
    sh = np.asarray(v[4:4 + nt + nb])
    assert sh[0] == 0 and sh[nt - 1] == 1 and sh[nt] == 0 and sh[-1] == 1      # shares across the width, each chain
    assert np.all(np.diff(sh[:nt]) >= 0) and np.all(np.diff(sh[nt:]) >= 0)


def test_rails_round_trip_and_change_the_digest_while_a_record_without_keeps_its_bytes():
    F, P, cr, rails, nr = _rails_of_box()
    SP, T, SA = logic.loop_record(P, cr, 5)[:3]
    v = logic.rail_record(P, rails, nr, SP, SA, samples=6, cap=2)
    plain, with_rails = _record(method="loop"), _record(method="loop", rails=v)
    assert plain.rails == "" and with_rails.rails
    d = model.GroomData(asset="a")
    d.locks.append(model.Lock(id=1, name="x", group="g", measured=plain))
    assert "rails" not in json.loads(d.to_json())["locks"][0]["measured"]
    d.locks[0].measured = with_rails
    back = model.GroomData.from_json(d.to_json()).lock(1).measured
    assert back.values("rails") == pytest.approx(v)
    assert model.measured_digest(back) != model.measured_digest(plain)


def test_broken_rails_drop_the_record():
    raw = dict(_record(method="loop").__dict__)
    raw["rails"] = "2 2 3 0.5 0 1 0 1 1 2 3"
    assert model.clean_measured(raw) is None


def test_rail_turn_is_small_on_straight_rails_and_large_where_they_cross():
    np = pytest.importorskip("numpy")
    S = 8
    x = np.linspace(0.0, 1.0, S)
    straight = np.array([[[w, 0.1, z] for z in x] for w in (-1.0, 0.0, 1.0)])
    low = np.array([[[w, -0.1, z] for z in x] for w in (-1.0, 0.0, 1.0)])
    sh = [0.0, 0.5, 1.0]
    assert logic.rail_turn(straight, low, sh, sh, 0.75) < 15.0       # the cap takes inner strands out to the shell
    crossed = straight.copy()
    crossed[0, S // 2:, 0] = 1.0                      # the low rail jumps across the card halfway
    crossed[2, S // 2:, 0] = -1.0
    assert logic.rail_turn(crossed, low, sh, sh, 0.75) > config.MEASURED_RAIL_STRAND_TURN
