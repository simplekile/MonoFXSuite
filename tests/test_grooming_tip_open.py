"""t225 (the user, 2026-12-15): a measured lock's last handle sets how open its tip is, a share of the lock's width / depth
before the tip (0 a point, 1 as wide as the lock there), not a multiplier of the card's own ~0 wide point. The network's
side is checked on Helen in hython (docs: tools/fx/grooming/CLAUDE.md, "Open tip")."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest

from test_grooming_measured_model import _record
from tools.fx.grooming import config, limits, logic, model, numfield, spine
from tools.fx.grooming import points_keys as pk

ROOT = Path(__file__).resolve().parents[1]
BUILD = (ROOT / "tools/fx/grooming/build_hda.py").read_text(encoding="utf-8")
# Helen hair_base_08's measured widths (cm), its point included
W = np.array([1.04, 1.38, 1.61, 1.84, 2.07, 2.28, 2.49, 2.67, 2.87, 3.08, 3.27, 3.46, 3.66, 3.83, 3.96, 4.05, 4.12, 4.19,
              4.24, 4.28, 4.3, 4.29, 4.27, 4.22, 4.15, 4.07, 3.97, 3.88, 3.78, 3.67, 3.56, 3.45, 3.35, 3.24, 3.14, 3.01,
              2.88, 2.76, 2.67, 2.64, 2.75, 2.87, 2.87, 2.54, 1.9, 1.24, 0.81, 0.46, 0.07])


def _data(**fields) -> model.GroomData:
    d = model.GroomData(asset="a", id_high=2)
    d.groups.append(model.Group(id="g", name="g"))
    d.locks += [model.Lock(id=1, name="m", group="g", measured=_record(9), **fields), model.Lock(id=2, name="n", group="g")]
    return d


def _opened(widths, share):
    q, ip = logic.tip_gain(widths, share)
    return widths + q * widths[ip], ip


# ---- the rule ----

def test_a_point_or_no_share_changes_nothing():
    for share in (None, -1.0, 0.0, 0.015):
        assert not logic.tip_gain(W, share)[0].any()


@pytest.mark.parametrize("share", [0.25, 0.5, 1.0, 1.5])
def test_the_tip_is_the_share_of_the_lock_before_it_with_no_pinch_or_bulge(share):
    got, ip = _opened(W, share)
    assert ip == logic.tip_station(W) == 29
    assert got[-1] == pytest.approx(share * W[ip], rel=1e-9)
    assert np.array_equal(got[:ip + 1], W[:ip + 1])             # the body is not touched
    lo, hi = sorted((W[ip], got[-1]))
    own_lo = min(lo, W[ip:-6].min())
    assert got[ip:].max() <= hi + 1e-9 and got[ip:].min() >= own_lo - 1e-9
    if share <= 1:                                              # past the card's last bump it only narrows
        assert np.all(np.diff(got[42:]) <= 1e-9)


def test_share_one_keeps_the_width_to_the_end():
    got, ip = _opened(W, 1.0)
    assert np.allclose(got[ip:], W[ip])


def test_a_card_that_does_not_narrow_eases_to_its_share_both_ways():
    flat = np.full(21, 2.0)
    for share in (0.0, 0.5, 2.0):
        got, _ip = _opened(flat, share)
        d = np.diff(got)
        assert got[-1] == pytest.approx(2.0 * share) and (np.all(d <= 1e-9) or np.all(d >= -1e-9))
    assert logic.tip_own(flat) == 1.0 and logic.tip_own(W) == pytest.approx(0.07 / 3.67)


def test_the_network_uses_the_same_rule():
    vex = BUILD[BUILD.index('VEX_TIP_PROFILE = r"""'):BUILD.index("VEX_STRAND_TIP = ")]
    for part in ("if (own <= @POINT@ && v <= own) return q;", "int flat = own > @FLAT@;", "q[i] = (v - own) * ease;",
                 "int i0 = int(floor(@FROM@ * (n - 1) + 0.5));"):
        assert part in vex
    assert 'if (hold > 0) f@fx_preserve = 0;' in BUILD and "if (hold > 0) w *= 1 - hold;" in BUILD
    assert re.search(r'_wrangle\(sub, "strand_tip", VEX_STRAND_TIP, PRIM, \[sm_apply, begin\]\)', BUILD)


# ---- the data ----

def test_unset_writes_no_key_and_set_survives_the_json():
    assert '"tip_width"' not in _data().to_json()
    d = _data(tip_width=0.5, tip_depth=0.0)
    again = model.GroomData.from_json(d.to_json())
    assert (again.lock(1).tip_width, again.lock(1).tip_depth) == (0.5, 0.0) and again.lock(1).tipped and again.lock(1).edited
    assert again.lock(2).tip_width is None
    assert again.lock(1).reset_spine() and again.lock(1).tip_width is None and not again.lock(1).edited


def test_a_stored_tip_is_kept_in_range_and_junk_is_no_tip():
    raw = json.loads(_data(tip_width=0.5).to_json())
    for stored, want in ((9.0, config.TIP_RANGE[1]), (-1, 0.0), ("x", None), (True, None), (None, None)):
        raw["locks"][0]["tip_width"] = stored
        assert model.GroomData.from_json(json.dumps(raw)).lock(1).tip_width == want


def test_the_old_multiplier_of_a_measured_last_handle_goes():
    d = _data(widths=[1.0, 1.0, 1.0, 1.9], depths=[1.0, 1.0, 1.4, 1.0])
    d.lock(2).widths = [1.0, 1.0, 1.0, 1.9]
    back = model.GroomData.from_json(d.to_json())
    assert back.lock(1).widths == [] and back.lock(1).depths == [1.0, 1.0, 1.4, 1.4]
    assert back.lock(2).widths == [1.0, 1.0, 1.0, 1.9]          # not measured: its handles as before
    d.clamp_numbers()                                           # what every write runs (Measure on a lock with one)
    assert d.lock(1).widths == []


def test_an_orphan_hands_its_tip_on():
    d = _data(tip_width=0.4)
    o = model.Orphan.from_lock(d.lock(1))
    d.orphans.append(o)
    back = model.GroomData.from_json(d.to_json())
    assert back.orphans[0].tip_width == 0.4 and back.orphans[0].tip_depth is None


# ---- the panel ----

def test_the_field_shows_a_tip_as_a_share_and_leaves_it_out_of_a_mix():
    d = _data(tip_width=0.5)
    n = {1: 4, 2: 4}
    tip = spine.picked_section(d, [(1, 3)], n, "width")
    assert tip["tip_handle"] and tip["text"] == "tip 0.5" and tip["x"] == 0.5
    mix = spine.picked_section(d, [(1, 2), (1, 3)], n, "width")
    assert "tip_handle" not in mix and mix["n"] == 1 and mix["tips"] == 1 and mix["text"] == "×1"
    assert spine.picked_section(d, [(2, 3)], n, "width")["text"] == "×1"      # not measured: a multiplier
    own = spine.picked_section(d, [(1, 3)], n, "thick")
    assert own["x"] == round(d.lock(1).tip_own("depth"), 2)                   # never set: the card's own tip


def test_typed_tip_values():
    for text in ("0.5", "tip 0.5", "Tip 0.5"):
        assert numfield.parse(text, (numfield.TIP,)) == 0.5
    assert limits.clamped(limits.TIP_SHARE, "Tip width", 5.0)[0] == config.TIP_RANGE[1]


def test_a_drag_adds_to_a_tip():
    assert pk.tip_after(0.0, 2.0) == config.TIP_PER_X2 and pk.tip_after(0.5, 0.5) == 0.0
    assert pk.tip_after(0.3, 1.0) == 0.3 and pk.tip_after(0.0, 0.5) == 0.0 and pk.tip_after(0.0, 1e9) == config.TIP_RANGE[1]
    assert pk.section_tag("width", 2.0, 1, 2, tip=0.5) == "Tip width 0.50"


# ---- the adapter ----

@pytest.fixture
def adapter(monkeypatch):
    from test_grooming_adapter_spines import ga as mod
    return mod


def _store(adapter, monkeypatch, d):
    steps = []
    monkeypatch.setattr(adapter, "read_data", lambda node: d)
    monkeypatch.setattr(adapter, "write_data", lambda node, data, label: steps.append(label))
    return steps


def test_set_tip_is_one_step_and_only_for_measured_locks(adapter, monkeypatch):
    d = _data()
    steps = _store(adapter, monkeypatch, d)
    assert adapter.set_tip(None, {1: 0.5}, "width")["locks"] == [1]
    assert steps == [config.UNDO_SPINE["width"]] and d.lock(1).tip_width == 0.5 and d.lock(1).tip_depth is None
    assert adapter.set_tip(None, {1: 0.5}, "width")["locks"] == [] and len(steps) == 1        # the value it has
    adapter.set_tip(None, {1: 0.25}, "width", add=True)
    assert d.lock(1).tip_width == 0.75
    adapter.set_tip(None, {1: None}, "width")
    assert d.lock(1).tip_width is None
    for bad in ({2: 0.5}, {1: float("nan")}, {1: True}):
        with pytest.raises(ValueError):
            adapter.set_tip(None, bad, "thick")
    assert adapter.edit_tip_values(_data(tip_depth=0.2), [1, 2, -1]) == [[-1.0, 0.2], [], []]
    assert not adapter.section_edits(_data(tip_width=0.2).lock(1))          # Measure again keeps it, no warning
