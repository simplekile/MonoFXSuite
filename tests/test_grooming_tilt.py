"""MONO Grooming v0.2b, the Edit points redesign, B1': a handle's tilt in the model and along the lock. No `hou`.

Decisions (docs/plans/grooming_v0_2.md, "Edit points redesign" and "Spikes S1-S4 run ... and the user's answers"):
one tilt a handle in radians, monotone between handles (45 stays 45, no reversed lobe), resampled with a handle
count change, kept by share on a redraw, 0 after Reset, no tilt = the groom as before.
"""

import json
import math

import numpy as np
import pytest

from tools.fx.grooming import config, logic
from tools.fx.grooming.model import GroomData, Group, Lock, Orphan

D45 = math.radians(45.0)


def _dense(K, per=200):
    return np.linspace(0.0, 1.0, (K - 1) * per + 1)


# ---- config ----

def test_config_names():
    assert 0 < config.TILT_STILL < math.radians(0.1)
    assert config.UNDO_SPINE["tilt"] == "MONO Grooming: Tilt handle"


# ---- the model ----

def test_old_data_without_a_tilt_reads_as_no_tilt():
    """A schema 6 file and a schema 7 file written before the redesign: no `tilt` key -> [] on every lock and
    orphan, nothing edited (the groom as before)."""
    for schema in (6, 7):
        raw = {"schema": schema, "groups": [{"id": "g", "name": "G"}],
               "locks": [{"id": 1, "name": "a", "group": "g"},
                         {"id": 2, "name": "b", "group": "g", "spine": [[0, 0, 0], [1, 0, 0], [2, 0, 0], [3, 0, 0]]}],
               "orphans": [{"id": 3, "name": "c", "group": "g"}]}
        d = GroomData.from_json(json.dumps(raw))
        assert d.lock(1).tilt == [] and d.lock(2).tilt == [] and d.orphans[0].tilt == []
        assert not d.lock(1).edited and not d.lock(1).tilted and d.edited_locks() == [2]


def test_a_tilt_round_trips_through_json_on_locks_and_orphans():
    lk = Lock(1, "a", "g", tilt=[0.0, 0.3, -0.2, 0.0])
    d = GroomData(groups=[Group("g", "G")], locks=[lk], orphans=[Orphan(2, "b", "g", tilt=[0.1, 0.0, 0.0, 0.0])])
    again = GroomData.from_json(d.to_json())
    assert again.lock(1).tilt == [0.0, 0.3, -0.2, 0.0] and again.orphans[0].tilt == [0.1, 0.0, 0.0, 0.0]
    numpy_tilts = GroomData(locks=[Lock(1, "a", "g", tilt=logic.lock_tilts([0.0, 0.4], 4))])
    assert GroomData.from_json(numpy_tilts.to_json()).lock(1).tilted     # numpy straight from logic


@pytest.mark.parametrize("value", ["x", [0.1, "y"], [0.1, float("nan")], [float("inf")], [True, 0.2], {"a": 1}, 3.0,
                                   [[0.1]], [1e-9, -1e-9, 0.0]])
def test_tilts_that_cannot_be_read_or_are_still_read_as_no_tilt(value):
    raw = json.loads(GroomData(locks=[Lock(1, "a", "g")]).to_json())
    raw["locks"][0]["tilt"] = value
    text = json.dumps(raw, allow_nan=True)
    assert GroomData.from_json(text).lock(1).tilt == []


def test_edited_counts_a_tilt_over_tilt_still():
    lk = Lock(1, "a", "g", tilt=[0.0, config.TILT_STILL * 0.5, 0.0, 0.0])
    assert not lk.tilted and not lk.edited
    lk.tilt = [0.0, config.TILT_STILL * 2, 0.0, 0.0]
    assert lk.tilted and lk.edited
    drawn = Lock(2, "d", "g", source=config.SOURCE_DRAWN, curve=[(0, 0, 0), (0, 1, 0)], drawn_curve=[(0, 0, 0), (0, 1, 0)])
    assert not drawn.edited
    drawn.tilt = [0.0, 0.2]
    assert drawn.edited


def test_reset_sets_the_tilt_to_zero():
    spine = [(0.0, 0.0, 0.0), (1.0, 0.1, 0.0), (2.0, 0.0, 0.0), (3.0, 0.0, 0.0)]
    both = Lock(1, "a", "g", spine=list(spine), handles=6, tilt=[0.0, 0.5, 0.0, 0.0])
    assert both.reset_spine() and both.tilt == [] and both.spine == [] and both.handles == 6 and not both.edited
    only = Lock(2, "b", "g", tilt=[0.0, 0.5, 0.0, 0.0])                # tilted, spine not moved
    assert only.reset_spine() and only.tilt == [] and not only.edited
    assert not only.reset_spine()                                       # nothing left to reset
    curve = [(0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 2.0, 0.0), (0.0, 3.0, 0.0)]
    drawn = Lock(3, "d", "g", source=config.SOURCE_DRAWN, curve=list(curve), drawn_curve=list(curve),
                 tilt=[0.3, 0.0, 0.0, 0.0])
    assert drawn.reset_spine() and drawn.tilt == [] and drawn.curve == curve and not drawn.edited
    d = GroomData(locks=[Lock(4, "e", "g", tilt=[0.0, 0.2]), Lock(5, "f", "g")])
    assert logic.reset_locks(d.locks, [4, 5]) == [4] and d.lock(4).tilt == []


def test_a_missing_lock_keeps_its_tilt_and_reassign_hands_it_on():
    lk = Lock(5, "bang_05", "bang", spine=[(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 1, 0)], handles=4,
              tilt=[0.0, 0.4, 0.4, 0.0])
    orphan = Orphan.from_lock(lk)
    assert orphan.tilt == lk.tilt
    orphan.tilt.append(9.0)
    assert lk.tilt == [0.0, 0.4, 0.4, 0.0]                              # a copy
    orphan.tilt.pop()
    d = GroomData(groups=[Group("bang", "Bang")], orphans=[orphan], locks=[Lock(9, "bang_09", "bang", match="new")])
    again = GroomData.from_json(d.to_json())
    assert again.orphans[0].tilt == [0.0, 0.4, 0.4, 0.0]
    again.reassign_orphan(5, 9)
    assert again.lock(9).tilt == [0.0, 0.4, 0.4, 0.0] and again.lock(9).spine == lk.spine


def test_a_tilt_only_orphan_hands_its_tilt_on():
    d = GroomData(orphans=[Orphan(1, "a", "g", tilt=[0.0, 0.3, 0.0, 0.0])],
                  locks=[Lock(2, "b", "g", spine=[(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)], tilt=[0.1, 0.0])])
    d.reassign_orphan(1, 2)
    assert d.lock(2).tilt == [0.0, 0.3, 0.0, 0.0] and d.lock(2).spine == []      # the edit goes over whole


def test_an_orphan_without_an_edit_keeps_the_targets_tilt_and_a_drawn_lock_keeps_its_own():
    d = GroomData(orphans=[Orphan(1, "a", "g", tilt=[1e-9, 0.0])], locks=[Lock(2, "b", "g", tilt=[0.0, 0.3])])
    d.reassign_orphan(1, 2)
    assert d.lock(2).tilt == [0.0, 0.3]
    d = GroomData(groups=[Group("g", "G")], orphans=[Orphan(1, "a", "g", tilt=[0.0, 0.3])])
    dr = d.add_drawn_lock("g", [(0, 0, 0), (0, 1, 0)], 1.0, 0.5)
    d.reassign_orphan(1, dr.id)
    assert d.lock(dr.id).tilt == []


# ---- along the lock: monotone ----

def test_no_tilt_is_zero_and_one_value_is_everywhere():
    u = np.linspace(0, 1, 11)
    assert np.all(logic.tilt_at([], u) == 0.0) and np.all(logic.tilt_at(None, u) == 0.0)
    assert np.allclose(logic.tilt_at([0.7], u), 0.7)
    assert np.allclose(logic.tilt_at([D45] * 5, _dense(5)), D45, atol=1e-15)       # 45 stays 45


def test_handles_are_hit_exactly():
    t = [0.0, 0.5, -0.3, 0.2, 1.0]
    assert np.allclose(logic.tilt_at(t, logic.handle_shares(5)), t, atol=1e-15)


@pytest.mark.parametrize("seed", range(40))
def test_no_value_lies_outside_its_two_neighbours(seed):
    rng = np.random.default_rng(seed)
    K = int(rng.integers(2, config.HANDLES_MAX + 1))
    t = rng.normal(0.0, 1.0, K)
    if seed % 4 == 0:
        t[rng.integers(0, K)] = 0.0                       # flat steps and zero deltas too
    if seed % 4 == 1:
        t = np.round(t)
    u = _dense(K)
    v = logic.tilt_at(t, u)
    k = np.minimum(np.floor(u * (K - 1)).astype(int), K - 2)
    lo, hi = np.minimum(t[k], t[k + 1]), np.maximum(t[k], t[k + 1])
    assert np.all(v >= lo - 1e-12) and np.all(v <= hi + 1e-12)


def test_monotone_data_gives_a_monotone_tilt():
    t = [0.0, 0.1, 0.1, 0.8, 0.9, 1.6]
    v = logic.tilt_at(t, _dense(len(t)))
    assert np.all(np.diff(v) >= -1e-15)


def test_45_at_one_handle_never_overshoots_where_catmull_rom_does():
    """t91 S4: Catmull-Rom overshot 12 % with reversed lobes; the moves keep it, the tilt does not."""
    t = [0.0, D45, D45, 0.0, 0.0]
    u = _dense(5)
    mono = logic.tilt_at(t, u)
    cr = logic.catmull_rom(np.asarray(t), u * 4)
    assert cr.max() > D45 * 1.05 and cr.min() < -1e-3                  # the old rule: over 45 and turned back
    assert mono.max() <= D45 + 1e-15 and mono.min() >= -1e-15
    spike = logic.tilt_at([0.0, 0.0, D45, 0.0, 0.0], u)
    assert spike.max() == pytest.approx(D45, abs=1e-15) and spike.min() >= -1e-15


def test_tilt_slopes_follow_the_written_rule():
    m = logic.tilt_slopes([0.0, 1.0, 3.0, 2.0, 2.0])
    assert m[0] == pytest.approx(0.5) and m[-1] == pytest.approx(0.0)
    assert m[1] == pytest.approx(2 * 1 * 2 / 3)          # harmonic mean of 1 and 2
    assert m[2] == 0.0 and m[3] == 0.0                   # a turn back, a flat step
    assert list(logic.tilt_slopes([0.4])) == [0.0] and len(logic.tilt_slopes([])) == 0


# ---- handle count change and redraw ----

def test_resample_on_another_count():
    t = [0.0, 0.6, 0.2, 0.0]
    assert logic.resample_tilts(t, 4) == t
    new = logic.resample_tilts(t, 7)
    assert len(new) == 7
    assert np.allclose(new, logic.tilt_at(t, logic.handle_shares(7)), atol=1e-15)
    assert new[0] == t[0] and new[-1] == t[-1]
    assert new[2] == pytest.approx(0.6) and new[4] == pytest.approx(0.2)    # shares 1/3 and 2/3 are kept
    back = logic.resample_tilts(new, 4)
    assert np.allclose(back, t, atol=1e-12)                                  # 4 -> 7 -> 4 exact at shared shares
    assert min(new) >= 0.0 and max(new) <= 0.6 + 1e-15                       # no overshoot after resampling
    assert logic.resample_tilts([], 7) == [] and logic.resample_tilts([0.0, 1e-9], 7) == []
    with pytest.raises(ValueError):
        logic.resample_tilts(t, 0)


def test_a_redraw_keeps_the_tilts_by_share_along_the_new_curve():
    """A redrawn lock gets K' handles at k / (K' - 1) of the NEW curve: the tilt at each share is the old one at
    that share (root and tip exactly, every share the two counts share exactly, the rest by the monotone curve)."""
    old = [0.0, 0.2, 0.9, 0.4, 0.0, 0.1]          # 6 handles, shares 0, .2, .4, .6, .8, 1
    for K in (4, 11, 12):
        new = logic.resample_tilts(old, K)
        shares = logic.handle_shares(K)
        assert np.allclose(new, logic.tilt_at(old, shares), atol=1e-15)
        assert new[0] == old[0] and new[-1] == old[-1]
    new11 = logic.resample_tilts(old, 11)          # shares every 0.1: the old 0.2 / 0.4 / 0.6 / 0.8 are among them
    assert np.allclose([new11[2], new11[4], new11[6], new11[8]], old[1:5], atol=1e-15)


def test_lock_tilts_and_set_tilts():
    assert list(logic.lock_tilts([], 5)) == [0.0] * 5
    assert np.allclose(logic.lock_tilts([0.0, 0.3, 0.0, 0.0], 4), [0.0, 0.3, 0.0, 0.0])
    got = logic.set_tilts([], 5, {2: D45})
    assert got == [0.0, 0.0, D45, 0.0, 0.0]
    got = logic.set_tilts(got, 5, {2: 0.1, 4: -0.2}, add=True)
    assert got == pytest.approx([0.0, 0.0, D45 + 0.1, 0.0, -0.2])
    assert logic.set_tilts([0.0, 0.3, 0.0, 0.0], 7, {0: 0.1})[0] == 0.1     # resampled first
    assert logic.set_tilts([0.0, 0.3, 0.0, 0.0], 4, {1: 0.0}) == []          # all back to 0: no tilt
    for bad in ({5: 0.1}, {-1: 0.1}, {1.5: 0.1}, {True: 0.1}, {1: float("nan")}, {1: float("inf")}, {1: "x"}):
        with pytest.raises(ValueError):
            logic.set_tilts([], 5, bad)
    with pytest.raises(ValueError):
        logic.set_tilts([], 1, {0: 0.1})


def test_flat_tilts_for_the_network():
    t = [0.0, 0.25, -0.5, 0.0]
    assert logic.flat_tilts(t) == t and logic.unflat_tilts(logic.flat_tilts(t)) == t
    assert logic.flat_tilts([]) == [] and logic.flat_tilts([0.0, 1e-9]) == []        # no tilt: the network skips
    assert logic.flat_tilts(np.asarray(t)) == t and all(isinstance(v, float) for v in logic.flat_tilts(np.asarray(t)))


def test_clean_tilts():
    assert logic.clean_tilts([0.0, 0.2]) == [0.0, 0.2] and logic.clean_tilts([0.0, 1e-9]) == []
    assert logic.clean_tilts(None) == []
    for bad in ([float("nan")], ["0.1"], [True]):
        with pytest.raises(ValueError):
            logic.clean_tilts(bad)
