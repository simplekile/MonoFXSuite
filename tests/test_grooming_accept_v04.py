"""accept_v04.py's own judging (tests/houdini/grooming/), the parts that need no Houdini: item 1's compare rules,
the rows left to grade by hand with the numbers of docs/plans/grooming_v0_4.md section 7, and the run's summary."""
from __future__ import annotations

import importlib.util
import json
import sys
import types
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


def test_every_item_of_the_plan_is_measured_named_by_hand_or_moved(av):
    measured = {v.split("_")[0] for v in av.SHOT_ITEMS.values()}     # W5's shot step (items 8, 9; 10, 11, 14 too)
    measured |= {v.split("_")[0] for v in av.SIM_ITEMS}             # W6's sim step (item 12)
    named = {k.split("_")[0] for k in list(av.BY_HAND) + list(av.STEP_ROWS)} | measured | set(av.MOVED)
    assert {int(k[1:]) for k in named} == set(range(2, 16))
    assert set(av.MOVED) == {"i2", "i3"} and not any(n.split("_")[0] in av.MOVED for n in av.BY_HAND)
    assert not set(av.BY_HAND) & set(av.STEP_ROWS)                  # a scripted row leaves BY_HAND
    for name, (limit, what, how) in av.BY_HAND.items():
        assert limit is not None and what and ("GUI" in how or "outside the script" in how), name
    rows = av.by_hand_rows(["i8"])
    assert rows and all(r["item"].startswith("i8_") and r["pass"] == "by_hand" for r in rows)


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


def _sim_runs(av, moved_off=0.0, other_changed=False, base_sha="x", vellum_errors=(), noise=False, apart_cm=None):
    """accept_v04_sim.py's JSONs and npz for judge_sim: two frames, sim lock 4, other lock 7. noise: the first base run
    has lock 7 another way (a base build is not byte-stable from run to run)."""
    frames = [0, 1]

    def row(f, mode):
        r = {"frame": f, "output1": base_sha if mode in av.SIM_BASES else "x", "output2": "y", "output3": "z",
             "per_lock": {"4": f"s{mode}{f}" if mode in ("moved", "vellum") else "s", "7": "o"}}
        if noise and mode == "base":
            r["output1"], r["per_lock"]["7"] = "noisy", "o2"
        if base_sha != "x" and mode in av.SIM_BASES:
            r["per_lock"]["7"] = "o-old"
        if mode in ("moved", "vellum") and other_changed:
            r["per_lock"]["7"] = "changed"
        if mode != "base":
            r.update(roots={"4": {"max_cm": 0.0, "p95_cm": 0.0}}, guides={"root_max_cm": 0.0, "prims": 1},
                     tips={"4": [0.0, 0.0, 5.0 if mode in ("moved", "vellum") else 0.0]})
            if mode in ("pass", "moved", "vellum"):
                r.update(sim_following=1, centres_off_guide_cm=0.0)
        return r
    runs = {m: {"done": True, "errors": list(vellum_errors) if m == "vellum" else [], "sim_ids": [4],
                "rows": [row(f, m) for f in frames], "frame_cook_s": {"median": 0.7, "max": 2.0}}
            for m in av.SIM_MODES + ("time",)}
    L = np.zeros((2, 5, 3))
    npz = {m: {"frames": np.array(frames), "L4": L + (moved_off if m == "moved" else 0.0)}
           for m in ("nosim", "pass", "moved", "vellum")}
    if apart_cm is not None:                 # lock 7 sampled: nosim apart_cm off every base run
        for m in av.SIM_BASES:
            npz[m] = {"frames": np.array(frames), "O7": np.zeros((2, 4, 3))}
        npz["nosim"]["O7"] = np.zeros((2, 4, 3)) + [apart_cm, 0.0, 0.0]
    return runs, npz


def test_item_12_other_locks_is_held_to_the_nearest_run_without_a_sim(av):
    runs, npz = _sim_runs(av, noise=True)                   # one base run has lock 7 another way, nosim the usual one
    for m in ("pass", "moved", "vellum"):
        for r in runs[m]["rows"]:
            r["per_lock"]["7"] = "o2"                       # as that base run, not as nosim
    assert {r[0]: r[1] for r in av.judge_sim(runs, npz)}["i12_other_locks"]
    for cm, ok in ((0.05, True), (0.3, False)):             # no run's bytes: the nearest within the noise or not
        runs, npz = _sim_runs(av, apart_cm=0.0)
        npz["pass"]["O7"] = np.zeros((2, 4, 3)) + [cm, 0.0, 0.0]
        for r in runs["pass"]["rows"]:
            r["per_lock"]["7"] = "new"
        row = {r[0]: r for r in av.judge_sim(runs, npz)}["i12_other_locks"]
        assert row[1] is ok and row[2]["pass"]["not_byte_equal_max_cm"] == {"7": cm}
    runs, npz = _sim_runs(av)
    del runs["base2"]
    assert not {r[0]: r[1] for r in av.judge_sim(runs, npz)}["i12_other_locks"]


def test_the_sim_step_grades_item_12(av):
    rows = {r[0]: r for r in av.judge_sim(*_sim_runs(av))}
    assert set(rows) == set(av.SIM_ITEMS) and all(r[1] for r in rows.values()), [r for r in rows.values() if not r[1]]
    assert rows["i12_sim_lock_follows_guide"][3]["p95_cm"] == 0.1          # plan section 7 item 12
    bad = {r[0]: r[1] for r in av.judge_sim(*_sim_runs(av, moved_off=0.2, other_changed=True, base_sha="other",
                                                         vellum_errors=["boom"]))}
    assert not bad["i12_sim_lock_follows_guide"] and not bad["i12_other_locks"]
    assert not bad["i12_no_sim_wired_equals_main"] and not bad["i12_vellum_smoke"]
    assert not {r[0]: r[1] for r in av.judge_sim({}, {})}["i12_no_sim_wired_equals_main"]
    noisy = {r[0]: r for r in av.judge_sim(*_sim_runs(av, noise=True))}
    assert noisy["i12_no_sim_wired_equals_main"][1]                         # lock 7 as one of the base runs
    assert noisy["i12_no_sim_wired_equals_main"][2]["base_runs_disagree_on_locks"] == ["7"]
    near = {r[0]: r for r in av.judge_sim(*_sim_runs(av, base_sha="other", apart_cm=0.05))}
    assert near["i12_no_sim_wired_equals_main"][1]                          # not byte-equal, within the noise
    assert near["i12_no_sim_wired_equals_main"][2]["not_byte_equal_max_cm"] == {"7": 0.05}
    far = {r[0]: r[1] for r in av.judge_sim(*_sim_runs(av, base_sha="other", apart_cm=0.3))}
    assert not far["i12_no_sim_wired_equals_main"]
    runs, npz = _sim_runs(av)
    del runs["time"]
    assert not {r[0]: r[1] for r in av.judge_sim(runs, npz)}["i12_frame_cook"]   # timed only by the run alone
    assert not any(n.startswith("i12") for n in av.BY_HAND)


def test_what_the_shot_step_cannot_measure_stays_by_hand(av):
    for name in ("i7_points_matched", "i8_transfer_and_blender_anims", "i10_sh025_curl", "i11_cache_flow",
                 "i14_faults_fail"):
        assert name in av.BY_HAND
    for name in ("i8_roots_worst_single_root", "i11_match", "i14_control_still_head"):
        assert name not in av.BY_HAND


def test_known_needs_the_users_acceptance(av):
    assert av.KNOWN == {}
    assert av.grade("i2_x", False, 1.0) is False and av.grade("i2_x", True, 1.0) is True
    known = {"i2_x": {"band": (0.9, 1.1), "why": "the user, 2026-01-01"}}
    assert av.grade("i2_x", False, 1.0, known) is None
    assert av.grade("i2_x", False, 1.2, known) is False


def test_the_verdict_keeps_by_hand_rows_apart_from_the_scripts(av):
    ok = {"item": "i1_a", "pass": True}
    hand = {"item": "i7_a", "pass": "by_hand"}
    s = av.summary([ok, hand])
    assert s["failed"] == [] and s["by_hand"] == ["i7_a"] and s["checks"] == 1 and s["v04_accepted"] is True
    assert s["verdict"].startswith("script items all pass; 1 rows graded by hand, not checked by this script: i7_a")
    assert "items 2, 3 moved to v0.3.x" in s["verdict"]
    bad = av.summary([ok, hand, {"item": "i1_b", "pass": False}])
    assert bad["v04_accepted"] is False and bad["verdict"].startswith("not accepted: 1 script checks FAIL: i1_b")
    assert av.summary([])["v04_accepted"] is False
    assert av.summary([hand])["v04_accepted"] is False          # nothing scripted ran
    # a run of some steps only is never the version's acceptance
    part = av.summary([ok], only=["i1"])
    assert part["v04_accepted"] is False and part["verdict"].startswith("partial run (--only i1), not an acceptance")


def test_a_row_the_script_does_not_check_is_never_logged_as_a_pass(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "hou", types.ModuleType("hou"))
    lib = _load(HERE / "houdini" / "grooming" / "accept_lib.py", "accept_lib_under_test")
    checks = lib.Checks(str(tmp_path))
    checks.add("i13_x", "by_hand", "by_hand")
    checks.add("i2_y", "not_here", "not_here")
    checks.add("i1_z", True)
    words = [line.split()[0] for line in (tmp_path / "accept_log.txt").read_text(encoding="utf-8").splitlines()]
    assert words == ["BY_HAND", "NOT_HERE", "PASS"]
    assert [i["pass"] for i in checks.items] == ["by_hand", "not_here", True]


def _topology(av):
    def row(topo="t", cells=None, changed=True):
        return {"topo": topo, "cells": cells or {"1": [0, 0]}, "changed": changed, "errors": [], "points": 10}
    steps = {n: row() for n in ("open", *av.TOPOLOGY_EDITS)}
    steps["save_reopen"]["changed"] = False
    one = {"1": [0, 0]}
    a, ab, b = dict(one, a=[1, 0]), dict(one, a=[1, 0], b=[2, 0]), dict(one, b=[2, 0])
    steps.update(draw_a=row("u", a), draw_b=row("v", ab), freeze_record=row("v", ab), drawn_ramps=row("v", ab),
                 delete_a=row("w", b), draw_c=row("x", dict(b, c=[3, 0])))
    return {"done": True, "errors": [], "steps": steps}, {"done": True, "steps": {"open": row()}}


def test_item_4_topology_through_edits_processes_and_add_delete(av):
    first, second = _topology(av)
    rows = av.judge_topology(first, second)
    assert [r[0] for r in rows] == ["i4_topology_after_edits", "i4_second_process", "i4_new_and_deleted_lock"]
    assert all(r[1] for r in rows), rows
    assert not any(r[1] for r in av.judge_topology({}, {}))


@pytest.mark.parametrize("item, breaker", [
    ("i4_topology_after_edits", lambda f, s: f["steps"]["influence"].update(topo="other")),
    ("i4_topology_after_edits", lambda f, s: f["steps"]["rename"].update(changed=False)),
    ("i4_topology_after_edits", lambda f, s: f["steps"].update(effect_add_curl={"raised": "boom"})),
    ("i4_second_process", lambda f, s: s["steps"]["open"].update(topo="other")),
    ("i4_new_and_deleted_lock", lambda f, s: f["steps"]["draw_c"]["cells"].update(c=[1, 0])),   # the empty slot reused
    ("i4_new_and_deleted_lock", lambda f, s: f["steps"]["draw_b"]["cells"].update(a=[5, 0])),
])
def test_item_4_fails_on_its_own_miss_only(av, item, breaker):
    first, second = _topology(av)
    breaker(first, second)
    rows = {i: ok for i, ok, _v in av.judge_topology(first, second)}
    assert rows.pop(item) is False
    assert all(rows.values()), rows


# ---- items 5 and 6 (W4): judged from the runs' JSONs ----------------------------------------------------------------

def _rig_runs(hand_differs=()):
    v = {"ok": True, "joints_off_guide_cm": [2e-14, "hair_back_01"],
         "usd": {"end_joints": 61}, "fbx": {"end_joints": 61},
         "groups": {"bones": ["c_hair_back_grp.x", "c_hair_bang_grp.x"], "lock_groups": ["hair_back", "hair_bang"]}}
    pub = {"v001": dict(v), "v002": dict(v), "v003": dict(v), "frozen_v002": [60, 60], "frozen_v003_except_A": [59, 59],
           "A": {"v001": "hair_bang_01_01.l", "v002": "hair_bang_01_01.l", "v003": "hair_x_01.l", "joints": [4, 4],
                 "renames": [["hair_bang_01.l", "hair_x.l", "v003"]]},
           "B_joints": [10, 10, 10], "C_gone": [True, True], "edited": {"B_guide_cm": [65.4, 98.0]},
           "sides": {"locks": 61, "rule": {}, "hand": {}, "differ": list(hand_differs)},
           "p2_refusal": {"message": "Publish refused: ..."}}
    case = {"ok": False, "files_left": 0, "v001_same": True, "copy_same": True}
    fail = {"cases": {k: dict(case) for k in ("a", "b", "c", "d", "e")}, "v002_after": {"ok": True}}
    fail["cases"]["rig_fbx_in_the_way"] = {"ok": False, "left": ["char_Helen_grooming_rig.fbx"], "v001_same": True,
                                           "copy_same": True}
    x = {"bones": 796, "weights": 0.0, "rest_cm": 6e-5, "posed_cm": 1e-4, "names_ok": True, "no_end_bones": True}
    blender = {"v01 a.fbx": dict(x), "v01 a.usd": dict(x)}
    t = {"meshes": 61, "table_meshes": 61, "count_same": 61, "topo_same": 61, "match_by_groom_id": {"matched": 61},
         "match_by_table": {"matched": 61}}
    return pub, fail, blender, {"v01 fbx": dict(t)}, {"v001": 0}


def test_items_5_and_6_pass_on_good_runs_and_name_every_row(av):
    rows = av.judge_rig(*_rig_runs())
    assert {r[0] for r in rows} == {n for n in av.STEP_ROWS if n.split("_")[0] in ("i5", "i6")}
    assert all(ok for _i, ok, _v in rows)


@pytest.mark.parametrize("item, breaker", [
    ("i5_sides_of_helen", lambda r: r[0]["sides"].update(differ=["hair_bang_02"])),
    ("i5_joints_on_the_guide", lambda r: r[0]["v002"].update(joints_off_guide_cm=[0.02, "x"])),
    ("i5_names_and_counts_frozen", lambda r: r[0].update(frozen_v002=[59, 60])),
    ("i5_end_and_group_bones", lambda r: r[2]["v01 a.fbx"].update(no_end_bones=False)),
    ("i5_rename_bones", lambda r: r[0]["A"].update(renames=[])),
    ("i6_posed", lambda r: r[2]["v01 a.usd"].update(posed_cm=0.011)),
    ("i6_weights", lambda r: r[2]["v01 a.usd"].update(weights=2e-4)),
    ("i6_usdchecker", lambda r: r[4].update(v002=1)),
    ("i6_failed_publish_leaves_no_file", lambda r: r[1]["cases"]["a"].update(files_left=1)),
    ("i6_point_table", lambda r: r[3]["v01 fbx"].update(topo_same=60)),
])
def test_items_5_and_6_fail_on_their_own_miss_only(av, item, breaker):
    runs = _rig_runs()
    breaker(runs)
    rows = {i: ok for i, ok, _v in av.judge_rig(*runs)}
    assert rows.pop(item) is False
    assert all(rows.values())


def test_items_5_and_6_fail_when_nothing_ran(av):
    rows = av.judge_rig({}, {}, {}, {}, {})
    assert not any(ok for _i, ok, _v in rows)


def _drawn_run(ok=True):
    n = 4
    names = [f"hair_drawn_{i}" for i in range(n)]
    return {"drawn": [{"id": i + 1} for i in range(n)], "publish": {"ok": ok, "message": "m"}, "files": list(av_files()),
            "rig": {"chains_of_drawn": True, "usd_joint_names_equal": True, "end_joints": n, "usd_meshes": names,
                    "table_meshes": names, "scene_copy_equals": True, "chains": []},
            "rig_mesh_tubes": n, "errors": [], "steps": []}


def av_files():
    return _load(RUNNER, "accept_v04_files").DRAWN_FILES  # noqa


def _trip():
    num = {"weights": 0.0, "rest_cm": 3e-5, "posed_cm": 2e-4}
    tab = {"meshes": 4, "topo_same": 4, "table_meshes": 4}
    return {"usdchecker": 0, "blender_pass": True, "blender": {"r.fbx": dict(num), "r.usd": dict(num)},
            "tables": {"fbx": dict(tab), "usd": dict(tab)}}


def test_item_15_is_judged_on_the_unwired_run_only(av):
    good, bad = _drawn_run(), _drawn_run(ok=False)
    both = {"unwired": _trip(), "wired": _trip()}
    assert [ok for _i, ok, _v in av.judge_drawn(good, bad, both)] == [True]
    rows = av.judge_drawn(bad, good, both)
    assert rows[0][1] is False and rows[0][2]["mesh_wired_no_mesh_lock"]["publish_ok"] is True   # beside, not instead
    assert av.judge_drawn(good, good)[0][1] is False                          # no round trip, no pass
    missing = _drawn_run()
    missing["files"] = missing["files"][:-1]
    assert av.judge_drawn(missing, good, both)[0][1] is False
    assert av.judge_drawn({}, {})[0][1] is False


@pytest.mark.parametrize("break_it", [
    lambda t: t.update(usdchecker=1),
    lambda t: t.update(blender_pass=False),
    lambda t: t["blender"]["r.usd"].update(posed_cm=0.02),
    lambda t: t["blender"]["r.fbx"].update(weights=2e-4),
    lambda t: t["tables"]["usd"].update(topo_same=3),
    lambda t: t["tables"].pop("fbx"),
])
def test_item_15_round_trip_holds_item_6s_limits(av, break_it):
    t = _trip()
    assert av.drawn_trip_ok(t)
    break_it(t)
    assert not av.drawn_trip_ok(t)


def _timed(*cooks, done=True):
    return {"done": done, "frames": {str(11 + k): {"cook_s": c} for k, c in enumerate(cooks)}}


def test_item_16_times_the_modelled_mesh_frame_after_the_first(av):
    # W8 F3: main's 20 Modelled-mesh locks on sh025, 7.66 s then ~1.66 s a frame: a fail; the first frame is beside
    item, ok, value, limit, _note = av.mm_time_row("sh025", _timed(7.66, 1.66, 1.68, 1.57, 1.61))
    assert item == "i16_sh025_frame_cook_modelled" and ok is False and limit["max_s"] == av.FRAME_MAX_S == 1.1
    assert value["median"] == 1.635 and value["first"] == 7.66 and value["worst"] == 1.68 and value["frames"] == 5
    assert av.mm_time_row("sh020", _timed(15.0, 0.8, 0.9, 1.2))[1] is True       # the first frame is not graded
    assert av.mm_time_row("sh025", _timed(1.0, 0.8, done=False))[1] is False      # a run that did not finish
    assert av.mm_time_row("sh025", _timed(0.8))[1] is False                        # one frame: nothing after the first
    assert av.mm_time_row("sh025", {"error": "no JSON"})[1] is False
