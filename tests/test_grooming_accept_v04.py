"""accept_v04.py's own judging (tests/houdini/grooming/), the parts that need no Houdini: item 1's compare rules,
the items still "not_here" with the numbers of docs/plans/grooming_v0_4.md section 7, and the run's summary."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
RUNNER = HERE / "houdini" / "grooming" / "accept_v04.py"
QC = HERE.parents[0] / ".claude" / "skills" / "grooming-check" / "scripts" / "qc_metrics.py"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def av():
    return _load(RUNNER, "accept_v04_under_test")


def _run(locks=None, out2="m", mesh="mm", points=None, rest="r", pub=None, done=True):
    locks = locks or {"1": "a", "13": "b"}
    pub = pub if pub is not None else {k: {"sha": "p" + v, "rest": rest} for k, v in locks.items()}
    return {"done": done, "sha1": "-".join(sorted(locks.values())) + "o", "per_lock": dict(locks), "strands": 10,
            "out2": {"sha1": out2}, "errors": [], "on_open": [],
            "publish": {"ok": True, "groom": {"prims": pub, "stage": "s"}, "mesh": {"sha1": mesh}},
            "points": points or {}, "pub_points": points or {}}


def test_a_shot_scene_is_held_byte_for_byte(av):
    assert all(av.compare_exact(_run(), _run()).values())
    r = av.compare_exact(_run(), _run(locks={"1": "a", "13": "c"}))
    assert not r["output1"] and not r["publish_groom"] and r["output2"] and r["publish_mesh"]
    assert not av.compare_exact(_run(), _run(out2="other"))["output2"]
    assert not av.compare_exact(_run(), _run(mesh="other"))["publish_mesh"]
    assert not any(av.compare_exact(_run(), _run(done=False)).values())
    assert not any(av.compare_exact({"error": "no file"}, _run()).values())


def test_a_publish_that_did_not_happen_never_passes(av):
    bad = _run()
    bad["publish"] = {"ok": False, "message": "refused"}
    r = av.compare_exact(bad, bad)
    assert r["output1"] and not r["publish_groom"] and not r["publish_mesh"]


def _pts(x):
    return np.full((4, 3), x, np.float32)


def test_helen_a_lock_must_be_a_base_state(av):
    bases = [_run(), _run()]
    assert av.compare_states(bases, [_run()], spread={})["off"] == []
    got = av.compare_states(bases, [_run(locks={"1": "x", "13": "b"})], spread={})
    assert got["off"] == ["output1 1", "publish 1"]


def test_helen_a_known_varying_lock_passes_only_within_the_bases_own_spread(av):
    a = _run(locks={"13": "b"}, points={"13": _pts(1.0)})
    b = _run(locks={"13": "c"}, points={"13": _pts(1.0 + 4e-7)})
    spread = av.pooled_spread([[a, b]])
    assert 3e-5 < spread[13] < 5e-5                                   # cm, from metres
    inside = _run(locks={"13": "d"}, points={"13": _pts(1.0 + 2e-7)})
    got = av.compare_states([a, b], [inside], spread)
    assert got["off"] == [] and set(got["within"]) == {"output1 13", "publish 13"}
    outside = _run(locks={"13": "d"}, points={"13": _pts(1.01)})
    assert av.compare_states([a, b], [outside], spread)["off"] == ["output1 13", "publish 13"]
    # the same move on a lock the base is not known to vary on is a fail
    other = _run(locks={"1": "d"}, points={"1": _pts(1.0)})
    base1 = _run(locks={"1": "a"}, points={"1": _pts(1.0)})
    assert av.compare_states([base1], [other], spread)["off"] == ["output1 1", "publish 1"]


def test_helen_anything_but_the_points_must_not_move(av):
    a = _run(locks={"13": "b"}, points={"13": _pts(1.0)})
    widths = _run(locks={"13": "d"}, points={"13": _pts(1.0)}, rest="other widths")
    assert av.compare_states([a], [widths], {13: 1.0})["off"] == ["publish 13"]


def test_helen_output2_mesh_publish_and_lock_set_are_exact(av):
    a = _run()
    assert not av.compare_states([a], [_run(out2="z")], {})["output2"]
    assert not av.compare_states([a], [_run(mesh="z")], {})["publish_mesh"]
    got = av.compare_states([a], [_run(locks={"1": "a"})], {})
    assert not got["same_locks"]
    assert not av.compare_states([a], [_run(done=False)], {})["ran"]
    assert not av.compare_states([], [_run()], {})["ran"]


def test_nothing_may_be_measured_or_rigged_on_open(av):
    # W1a's contract (956bad0): groom_data is asdict(), so a lock without a measure holds null, as the rig does
    clean = json.dumps({"schema": 10, "locks": [{"id": 1, "measured": None, "motion": "rig_mesh"}], "rig": None})
    assert av.opened_actions(clean) == []
    assert av.opened_actions("") == []
    dirty = json.dumps({"locks": [{"id": 1, "measured": {"width": [1]}}, {"id": 2}], "rig": {"locks": {"1": {}}}})
    assert av.opened_actions(dirty) == ["lock 1 measured", "rig record `rig`"]
    # an empty record is still a record somebody made
    empty = json.dumps({"rig": {"version": "", "slot_high": -1, "locks": []}})
    assert av.opened_actions(empty) == ["rig record `rig`"]
    assert av.opened_actions("{not json") == ["groom_data is not JSON"]


def test_every_item_of_the_plan_is_named_measured_or_not_here_until_its_wave(av):
    items = av.NOT_HERE
    measured = {v.split("_")[0] for v in av.SHOT_ITEMS.values()}     # W5's shot step (items 8, 9; 10, 11, 14 too)
    assert {int(k.split("_")[0][1:]) for k in items} | {int(k[1:]) for k in measured} == set(range(2, 15))
    for name, (wave, limit, what) in items.items():
        assert wave.startswith("W") and limit is not None and what, name
    rows = av.not_here_rows(["i8"])
    assert rows and all(r["item"].startswith("i8_") and r["pass"] == "not_here" for r in rows)


def test_the_shot_items_are_measured_by_the_metrics(av):
    """W5's shot step grades items 8-9 by qc_metrics.judge_shot (its limits are SHOT_LIMITS) and names them by item."""
    qc = _load(QC, "qc_for_accept_v04")
    L = qc.SHOT_LIMITS
    row = {"lock": 1, "frame": 2, "roots_p95_cm": 0.01, "roots_max_cm": 0.015, "stretch_max": 1.1, "stretch_p95": 1.0,
           "joint_p95_deg": 40.0, "fold": False, "unpaired": 0}
    judged = qc.judge_shot([row], [{"lock": 1, "frame": 3, "ratio": 1.2}], grade_joint=False)
    assert {r["check"] for r in judged} >= set(av.SHOT_ITEMS)
    good = {"done": True, "judged": judged, "tube": [{"frame": 15, "pass": True}], "match_s": 0.3,
            "frame_cook_s": {"median": 0.9, "max": 1.4, "first": 2.0},
            "control": [{"frame": 1, "max_cm": 0.0}, {"frame": 8, "max_cm": 0.0005}]}
    rows = {r[0]: r for r in av.shot_rows("sh020", good)}
    assert all(r[1] for r in rows.values()), [r for r in rows.values() if not r[1]]
    assert "i9_joint_turn_root_half_sh020" not in rows          # graded on sh025 only
    assert rows["i8_roots_worst_single_root_sh020"][3] == L["roots_worst_cm"]
    assert rows["i9_stretch_first_35_sh020"][3] == L["stretch_first"]
    assert rows["i9_frame_step_every_frame_sh020"][3] == L["frame_step"]
    assert av.FRAME_MAX_S == 1.1 and av.MATCH_MAX_S == 0.5 and av.CONTROL_CM == 0.001
    judged25 = qc.judge_shot([row], [], grade_joint=True)
    rows25 = {r[0]: r for r in av.shot_rows("sh025", dict(good, judged=judged25))}
    assert rows25["i9_joint_turn_root_half_sh025"][1] is False and rows25["i9_joint_turn_root_half_sh025"][3] == L[
        "joint_turn_deg"]
    bad = dict(good, tube=[{"frame": 15, "pass": False}], match_s=0.6, frame_cook_s={"median": 1.2, "max": 2.0},
               control=[{"frame": 1, "max_cm": 0.01}])
    rows = {r[0]: r[1] for r in av.shot_rows("sh020", bad)}
    assert not rows["i10_follows_its_tube_sh020"] and not rows["i11_match_sh020"]
    assert not rows["i11_shot_frame_sh020"] and not rows["i14_control_still_head_sh020"]
    assert av.shot_rows("sh020", {"errors": ["boom"]})[0][1] is False


def test_what_the_shot_step_cannot_measure_stays_not_here(av):
    for name in ("i7_points_matched", "i8_transfer_and_blender_anims", "i10_sh025_curl", "i11_cache_flow",
                 "i14_faults_fail"):
        assert name in av.NOT_HERE
    for name in ("i8_roots_worst_single_root", "i11_match", "i14_control_still_head"):
        assert name not in av.NOT_HERE


def test_known_needs_the_users_acceptance(av):
    assert av.KNOWN == {}
    assert av.grade("i2_x", False, 1.0) is False and av.grade("i2_x", True, 1.0) is True
    known = {"i2_x": {"band": (0.9, 1.1), "why": "the user, 2026-01-01"}}
    assert av.grade("i2_x", False, 1.0, known) is None
    assert av.grade("i2_x", False, 1.2, known) is False


def test_the_summary_never_reads_not_here_as_done(av):
    ok = {"item": "i1_a", "pass": True}
    nh = {"item": "i2_a", "pass": "not_here"}
    s = av.summary([ok, nh])
    assert s["failed"] == [] and s["not_here"] == ["i2_a"] and s["v04_accepted"] is False
    assert av.summary([ok])["v04_accepted"] is True
    assert av.summary([])["v04_accepted"] is False
    assert av.summary([ok, {"item": "i1_b", "pass": False}])["v04_accepted"] is False
    # a run of some steps only is never the version's acceptance
    assert av.summary([ok], only=["i1"])["v04_accepted"] is False
