"""MONO Grooming v0.3 W2B note 28: handles inserted / deleted in place (design docs/plans/grooming_v0_3.md
"B2, note 28"). The VEX side and Helen are checked by tests/houdini/grooming/accept_note28.py in hython."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config, logic, model
from tools.fx.grooming.model import GroomData, Group, Lock


def _build_hda():
    import importlib
    import sys
    import types
    if "hou" in sys.modules:
        return importlib.import_module("tools.fx.grooming.build_hda")
    sys.modules["hou"] = types.ModuleType("hou")       # build_hda imports hou at the top; nothing is built here
    try:
        return importlib.import_module("tools.fx.grooming.build_hda")
    finally:
        del sys.modules["hou"]

ROOT = Path(__file__).resolve().parents[1]


def _spine(n=80):
    s = np.linspace(0.0, 1.0, n)
    P = np.stack([np.sin(s * 2.0) * 3.0, -s * 20.0, np.cos(s * 3.0)], axis=1)
    T = np.gradient(P, axis=0)
    A = np.tile([1.0, 0.0, 0.0], (n, 1))
    return P, T, A


def _edited(K=5):
    P, T, A = _spine()
    H = logic.measured_handles(P, T, A, K)
    H[2] += [1.0, 0.0, 0.5]
    H[3] += [0.0, 0.0, -1.0]
    return P, T, A, H


# ---- the rule on uneven shares --------------------------------------------------------------------------------

@pytest.mark.parametrize("K", [4, 5, 9, 12])
def test_no_shares_is_todays_code_path_bit_for_bit(K):
    rng = np.random.default_rng(K)
    D, u = rng.normal(size=(K, 3)), rng.random(300)
    assert np.array_equal(logic.catmull_rom_at(D, u), logic.catmull_rom(D, u * (K - 1)))
    assert np.array_equal(logic.catmull_rom_at(D, u, []), logic.catmull_rom(D, u * (K - 1)))
    t = rng.normal(size=K)
    assert np.array_equal(logic.tilt_at(t, u, []), logic.tilt_at(t, u))


@pytest.mark.parametrize("K", [4, 5, 9, 12])
def test_even_shares_through_the_general_rule_meet_the_old_one(K):
    rng = np.random.default_rng(10 + K)
    D, u, t = rng.normal(size=(K, 3)), rng.random(300), rng.normal(size=K)
    even = np.linspace(0, 1, K)
    assert np.abs(logic.catmull_rom_at(D, u, even) - logic.catmull_rom(D, u * (K - 1))).max() < 1e-12
    assert np.abs(logic.tilt_at(t, u, even) - logic.tilt_at(t, u)).max() < 1e-12


def test_uneven_curves_pass_through_their_handles():
    knots = [0.0, 0.1, 0.45, 0.5, 1.0]
    D = np.random.default_rng(3).normal(size=(5, 3))
    assert np.allclose(logic.catmull_rom_at(D, knots, knots), D, atol=1e-12)
    t = [0.0, 0.4, -0.2, 0.3, 0.1]
    assert np.allclose(logic.tilt_at(t, knots, knots), t, atol=1e-12)


def test_monotone_on_uneven_knots():
    t, knots = [0.0, 1.0, 1.5, 0.2], [0.0, 0.1, 0.8, 1.0]
    u = np.linspace(0, 1, 4001)
    v = logic.tilt_at(t, u, knots)
    for k in range(3):
        seg = v[(u >= knots[k]) & (u <= knots[k + 1])]
        lo, hi = sorted((t[k], t[k + 1]))
        assert seg.min() >= lo - 1e-12 and seg.max() <= hi + 1e-12


def test_clean_shares():
    assert logic.clean_shares([]) == [] and logic.clean_shares(None) == []
    assert logic.clean_shares(np.linspace(0, 1, 5).tolist()) == []          # even -> []
    assert logic.clean_shares([0, 0.3, 0.5, 1]) == [0.0, 0.3, 0.5, 1.0]
    for bad in ([0, 0.5, 0.4, 1], [0.1, 0.5, 1], [0, 0.5, 0.9], [0, float("nan"), 1], [0, True, 1]):
        with pytest.raises(ValueError):
            logic.clean_shares(bad)
    with pytest.raises(ValueError):
        logic.clean_shares([0, 0.3, 1], 4)


# ---- insert / delete on a lock of the mesh ---------------------------------------------------------------------

def test_insert_keeps_the_guide_and_the_values_at_the_new_handle():
    P, T, A, H = _edited()
    tilt, widths = [0.0, 0.3, 0.6, 0.1, 0.0], [1.0, 1.4, 1.0, 0.8, 1.0]
    ch = logic.insert_handle(P, T, A, H, [], 0.62, 1.0, True, tilt, widths)
    assert ch.index == 3 and ch.shares == [0.0, 0.25, 0.5, 0.62, 0.75, 1.0]
    assert np.allclose(np.asarray(ch.spine)[[0, 1, 2, 4, 5]], H)            # the others keep their places
    before = logic.edited_spine(P, T, A, H).P
    after = logic.edited_spine(P, T, A, ch.spine, knots=ch.shares).P
    S = logic.arc_lengths(P) / logic.arc_lengths(P)[-1]
    at = np.interp(0.62, S, np.arange(len(P)))
    i = int(round(at))
    assert np.linalg.norm(after[i] - before[i]) < 0.02                      # the guide passes the same point there
    assert ch.gap_cm < config.RESAMPLE_TOL_CM
    assert ch.tilt[3] == pytest.approx(float(logic.tilt_at(tilt, [0.62])[0]))
    assert ch.widths[3] == pytest.approx(float(logic.section_at(widths, [0.62])[0]))
    # tilt along the lock unchanged at the new handle and still between its neighbours
    assert np.allclose(logic.tilt_at(ch.tilt, [0.62], ch.shares), logic.tilt_at(tilt, [0.62]))


def test_insert_on_an_unedited_lock_keeps_the_measured_spine():
    P, T, A = _spine()
    H = logic.measured_handles(P, T, A, 5)
    ch = logic.insert_handle(P, T, A, H, [], 0.4, 1.0, stored=False)
    assert ch.spine == [] and ch.shares == [0.0, 0.25, 0.4, 0.5, 0.75, 1.0] and ch.gap_cm == 0.0
    M = logic.measured_handles(P, T, A, 6, ch.shares)
    assert np.allclose(logic.edited_spine(P, T, A, M, knots=ch.shares).P, P, atol=1e-9)


@pytest.mark.parametrize("share", [0.0, 1.0, 0.51, 0.24, -0.1, float("nan")])
def test_insert_refused_at_the_ends_and_near_a_handle(share):
    P, T, A, H = _edited()
    with pytest.raises(ValueError):
        logic.insert_handle(P, T, A, H, [], share, 1.0)


def test_insert_refused_past_the_most_handles():
    P, T, A = _spine()
    H = logic.measured_handles(P, T, A, config.HANDLES_MAX)
    with pytest.raises(ValueError, match="at most"):
        logic.insert_handle(P, T, A, H, [], 0.5 + 0.5 / (config.HANDLES_MAX - 1), 1.0)


def test_share_gap_is_the_larger_of_the_share_and_the_cm():
    assert logic.share_gap(100.0) == config.SHARE_GAP
    assert logic.share_gap(5.0) == pytest.approx(config.SHARE_GAP_CM / 5.0)


def test_delete_drops_the_handle_and_keeps_the_neighbours():
    P, T, A, H = _edited(6)
    tilt = [0.0, 0.2, 0.5, 0.2, 0.1, 0.0]
    ch = logic.delete_handles(H, [], [2], True, tilt)
    assert ch.index == -1 and np.allclose(ch.spine, H[[0, 1, 3, 4, 5]])
    assert ch.shares == pytest.approx([0.0, 0.2, 0.6, 0.8, 1.0]) and ch.tilt == [0.0, 0.2, 0.2, 0.1, 0.0]
    # an insert then a delete of it is the lock as it was
    ins = logic.insert_handle(P, T, A, H, [], 0.5, 1.0, True, tilt)
    back = logic.delete_handles(ins.spine, ins.shares, [ins.index], True, ins.tilt)
    assert back.shares == [] and np.allclose(back.spine, H) and back.tilt == tilt


@pytest.mark.parametrize("ks,why", [([0], "root"), ([4], "root"), ([1, 2], "at least"), ([], "pick"), ([7], "outside")])
def test_delete_refused(ks, why):
    P, T, A, H = _edited(5)
    with pytest.raises(ValueError, match=why):
        logic.delete_handles(H, [], ks)


def test_count_change_spaces_evenly_again_and_keeps_the_shape():
    P, T, A, H = _edited(5)
    ins = logic.insert_handle(P, T, A, H, [], 0.62, 1.0)
    old = logic.edited_spine(P, T, A, ins.spine, knots=ins.shares).P
    for K in (6, 9):
        new, gap = logic.resample_spine(P, T, A, ins.spine, K, 1.0, ins.shares)
        assert np.linalg.norm(logic.edited_spine(P, T, A, new).P - old, axis=1).max() == pytest.approx(gap)
    assert gap < config.RESAMPLE_TOL_CM             # more even handles hold the uneven edit
    t = logic.resample_tilts([0, 0.3, 0.6, 0.4, 0.1, 0], 6, ins.shares)
    assert t[0] == 0.0 and len(t) == 6


# ---- a drawn lock ---------------------------------------------------------------------------------------------

def test_drawn_insert_and_delete():
    curve = [(0, 0, 0), (0, -1, 0.1), (0.2, -2, 0.1), (0.3, -3, 0.0)]
    ch = logic.insert_drawn_handle(curve, [], 0.5, 1.0, tilt=[0, 0.2, 0.4, 0])
    assert len(ch.spine) == 5 and ch.index == 2 and len(ch.shares) == 5 and len(ch.tilt) == 5
    sig = logic.drawn_handle_places(curve)
    assert sig[1] < 0.5 < sig[2]
    assert ch.gap_cm < 0.2                                                   # the curve moves a little
    back = logic.delete_drawn_handles(ch.spine, ch.shares, [ch.index], ch.tilt)
    assert np.allclose(back.spine, curve) and back.shares == [] and np.allclose(back.tilt, [0, 0.2, 0.4, 0])


# ---- the model, the adapter's pure parts, the network ----------------------------------------------------------

def test_lock_shares_round_trip_and_old_data_reads_even():
    data = GroomData(groups=[Group(id="g", name="G")],
                     locks=[Lock(id=1, name="g_01", group="g", shares=[0.0, 0.3, 0.5, 1.0], handles=4),
                            Lock(id=2, name="g_02", group="g")])
    back = GroomData.from_json(data.to_json())
    assert back.lock(1).shares == [0.0, 0.3, 0.5, 1.0] and back.lock(2).shares == []
    raw = data.to_json().replace('"shares": [\n    0.0,\n    0.3,\n    0.5,\n    1.0\n   ]', '"shares": "bad"')
    assert GroomData.from_json(raw).lock(1).shares == []
    assert back.lock(1).reset_spine() is True and back.lock(1).shares == []


def test_orphan_keeps_the_shares():
    lk = Lock(id=1, name="a", group="g", spine=[(0, 0, 0)] * 4, shares=[0.0, 0.3, 0.5, 1.0])
    assert model.Orphan.from_lock(lk).shares == [0.0, 0.3, 0.5, 1.0]


def test_edit_share_values():
    data = GroomData(locks=[Lock(id=1, name="a", group="", shares=[0.0, 0.3, 0.5, 1.0]), Lock(id=2, name="b", group="")])
    assert ga.edit_share_values(data, [1, 2, -1, 9]) == [[0.0, 0.3, 0.5, 1.0], [], [], []]


def test_recount_drops_the_shares_and_reads_the_tilt_by_them():
    lk = Lock(id=1, name="a", group="", shares=[0.0, 0.1, 0.5, 1.0], tilt=[0.0, 0.5, 0.5, 0.0])
    ga._recount(lk, 4, force=True)
    assert lk.shares == [] and lk.tilt == pytest.approx(logic.tilt_at([0, 0.5, 0.5, 0], [0, 1 / 3, 2 / 3, 1],
                                                                      [0.0, 0.1, 0.5, 1.0]).tolist())
    keep = Lock(id=2, name="b", group="", shares=[0.0, 0.1, 0.5, 1.0], tilt=[0.0, 0.5, 0.5, 0.0])
    ga._recount(keep, 4)                    # the same count, not forced: kept
    assert keep.shares == [0.0, 0.1, 0.5, 1.0]


def test_spines_from_publish_carries_the_shares():
    here = GroomData(groups=[Group(id="g", name="G")], locks=[Lock(id=1, name="a", group="g")])
    pub = GroomData(groups=[Group(id="g", name="G")],
                    locks=[Lock(id=1, name="a", group="g", spine=[(0, 0, 0), (0, -1, 0), (0, -2, 0), (0, -3, 0)],
                                handles=4, shares=[0.0, 0.2, 0.6, 1.0])])
    out, got = ga.spines_from_publish(here, pub)
    assert out.lock(1).shares == [0.0, 0.2, 0.6, 1.0] and got["edited"] == ["a"]


def test_note28_functions_exported_and_named_in_config():
    for name in ("insert_handle", "remove_handles", "handle_share_at"):
        assert name in ga.__all__ and callable(getattr(ga, name)), name
    assert config.UNDO_SPINE["insert"].endswith("Insert handle")
    assert config.UNDO_SPINE["remove_handles"].endswith("Remove handle")


def test_the_network_reads_the_shares_without_making_the_attribute():
    build_hda = _build_hda()
    for text in (build_hda.VEX_SPINE_EDIT, build_hda.VEX_MESH_CARRY, build_hda.VEX_EDIT_SECTION,
                 build_hda.VEX_DRAWN_CARDS, build_hda.VEX_STRAND_TILT_APPLY):
        assert 'prim(' in text and '"%s"' % config.ATTR_EDIT_SHARE in text, text[:60]
        assert "f[]@%s" % config.ATTR_EDIT_SHARE not in text            # a binding would add it to every spine
    # every tilt read by share goes through tilt_at_s (shares or even)
    for text in (build_hda.VEX_MESH_CARRY, build_hda.VEX_EDIT_SECTION, build_hda.VEX_DRAWN_CARDS,
                 build_hda.VEX_STRAND_TILT_APPLY):
        body = text.split("float tilt_at_s(")[1]
        assert not re.search(r"[^_]tilt_at\(\s*(tl|ew|et)\b", body.split("\n}\n", 1)[1]), text[:60]


def test_nearest_spine_point_is_on_the_guide_under_the_mouse():
    from tools.fx.grooming import points_view as pv
    M = np.eye(4)                      # model = screen (w = 1)
    lines = {7: np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]]), 8: np.array([[0.0, 50.0, 0.0], [10.0, 50.0, 0.0]])}
    lid, p, d = pv.nearest_spine_point(lines, M, (4.0, 2.0), 5.0)
    assert lid == 7 and np.allclose(p, [4.0, 0.0, 0.0]) and d == pytest.approx(2.0)
    assert pv.nearest_spine_point(lines, M, (4.0, 20.0), 5.0)[0] is None


def test_the_viewer_state_inserts_on_ctrl_click_and_removes_picked_handles_on_del():
    text = (ROOT / "apps/houdini/grooming_points_state.py").read_text(encoding="utf-8")
    assert "ga.insert_handle(node, lid, point=" in text and "ga.remove_handles(node, picked)" in text
    assert "catmull_rom_at(world - at, S / S[-1], knots)" in text          # the preview follows the shares
