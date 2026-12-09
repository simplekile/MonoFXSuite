"""Acceptance of MONO Grooming v0.3, the effects stack (docs/plans/grooming_v0_3.md, section 10 "v0.3 done when").

    hython accept_v03.py <suite> <out_dir> --work <scenes dir> --base <v0.2b suite> --b2 <fe9cc04 suite>
                         --ref <approved groom.usd> [--eq-base <reference suite>] [--only step,step] [--jobs N]

<scenes dir> holds sandbox copies (never the project): helen_v01.hiplc (Helen as v0.1 saved it, schema 1),
helen_edited.hiplc (B2's: tilted, edited and drawn locks), sh020_t79.hiplc / sh025_t79.hiplc (shots, t79),
t13_sh020.hiplc (the grooming-check scene's source, t17_make), t97_p1_edited.hiplc, t98_p1_edited.hiplc,
t98_q1_edited.hiplc, t98_h1_counts.hiplc (v0.2b's test hips). (No Helen v004-v007 grooming scene exists in the
sandbox: the project's v007_ref holds no MONO Grooming node.) <v0.2b suite> is pure v0.2b, `git archive d3cd8e3` (SCHEMA 7, on main as 0a7e08f), kept as a fixture (t113 should fix 4: an earlier fixture mixed v0.3 B1's model with v0.2b's HDA); <fe9cc04 suite> B2's first build
(the 4 option cases recorded as differing from it).

Every check runs in a process of its own (accept_v03_eq / _fx / _opts / _persist / _check.py), its JSON beside
accept.json. Byte compares run single-threaded (HOUDINI_MAXTHREADS=1: hairclump::2.0 is not deterministic
multithreaded, S1); the timed steps run one at a time with nothing else of this script cooking. Hython's exit code is
not reliable: read accept.json ({item, pass, value, limit, evidence}; pass null = a KNOWN miss recorded in the plan,
counted neither way; "not_here" = a line another task owns).

Definitions this script makes (for the checker to judge):
  1. "Byte-equal" on Helen: the v0.2b build (pure: d3cd8e3, SCHEMA 7) is not run-stable single-threaded on Helen
     (hairclump::2.0's spread, in locks 13 15 17 20 44 47 51 52 53 and rarely 59), so this build's output 1 is held to it
     lock by lock. Each lock of each of 2 runs of this build passes when its bytes equal that lock in one of 10 v0.2b runs
     of the scene, or, for a lock v0.2b is known to vary on (VARY_LOCKS), when its topology is the same and its largest
     point move from the nearest v0.2b state is within v0.2b's own largest run-to-run move of that lock, measured over the
     10 runs of every Helen scene (60 runs). So a green run does not depend on which old runs were drawn. Any other lock
     must equal an old state. On the shots, the whole hash equal.
  2. An option case "does what it asks" (accept_v03_opts.py, B2's cases): it changes only the locks it reaches (the
     lock, the group, none for a mask of 0) and its own number lies within the effect's grooming-check tolerance
     (Kink amplitude 10 %, Length 2 % of the lock's median length, amount within 3 binomial standard deviations).
  3. "Hair outside the made mesh near 0": per lock, at most 1 % of the points past 0.2 of a strand outside (3-ray vote,
     0.2 cm margin, B2's measure), and never more than today's made box with today's hair on that lock.
  4. A known miss "still as recorded": it misses again, by the recorded amount within the stated band.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import subprocess
import sys
import time

SUITE, OUT = (a.replace("\\", "/") for a in sys.argv[1:3])


def _arg(name, default=""):
    return sys.argv[sys.argv.index(name) + 1].replace("\\", "/") if name in sys.argv else default


WORK, BASE, B2, REF = _arg("--work"), _arg("--base"), _arg("--b2"), _arg("--ref")
# item 1's reference build (lead, 2026-12-06): note 49 changes the split and root area on purpose, so byte-equal is
# held to the note 49 merge-ready head's own output (a snapshot of it, `--eq-base`), not v0.2b's; every other check
# that reads `--base` (v0.2b's cook times) keeps it. Re-taken on 6975190 (072, 2026-12-06): the v0.3 twist fix
# (spine_smooth weighted by band flatness) moves twisting locks' frames, so the bytes moved, counts did not
EQ_BASE = _arg("--eq-base", BASE)
# the option cases' lock bytes: against --eq-base when given (note 49 changed every lock's territory), else fe9cc04
OPTS_REF = EQ_BASE if _arg("--eq-base") else B2
OPTS_REF_TAG = "opts_eq_base" if _arg("--eq-base") else "opts_fe9cc04"
ONLY = [x for x in _arg("--only").split(",") if x]
JOBS = int(_arg("--jobs", "3"))
HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
sys.path.insert(0, SUITE)
sys.path.insert(0, HERE)
os.makedirs(OUT, exist_ok=True)

import hou  # noqa: E402

import accept_lib as lib  # noqa: E402

HYTHON = os.path.join(hou.expandString("$HFS"), "bin", "hython.exe" if os.name == "nt" else "hython").replace("\\", "/")
try:
    COMMIT = subprocess.run(["git", "-C", SUITE, "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                            timeout=30).stdout.strip() or "?"
except Exception:
    COMMIT = "?"
PREFS = f"{OUT}/houdini22.0"
os.makedirs(PREFS, exist_ok=True)

# limits: the plan's lines (section 6, 7, 10; B4's EFFECT_LIMITS through qc_metrics), never tuned to a result
LOCK_S, PLUS_S = 0.2, 0.1            # an effect edit: 0.2 s a lock it recooks + 0.1 s
FULLCOOK_X = 1.03                     # a migrated scene with no new effect: within +3 % of v0.2b's full cook
CURL_COOK_X, CURL_POINTS_X = 2.0, 3.0  # Q16 B at 0.16 turns/cm, x v0.2b's cold cook and points (fx_fullcook_base*)
SHOT_CM = 0.1                         # t56: p95 within 0.1 cm of the rest groom's own distance
OUTSIDE_MADE = 0.01                   # definition 3
LEAK_CM = 0.01
BASE_RUNS, NEW_RUNS = 10, 2           # definition 1: v0.2b runs a Helen scene (its spread pooled over every Helen scene)
VARY_LOCKS = (13, 15, 17, 20, 44, 47, 51, 52, 53, 59)   # locks v0.2b itself varies on (B2, B5, t113); points saved
# known misses, as recorded in the plan (B2 round 2): their bands
# sh025 f30, Curl + Kink: +0.132 cm recorded (Curl +0.134), +-0.02. Re-recorded on note 49 (t119, 82c1b58): +0.102
# (Curl +0.104), the same cause and locks (hair_back_13 / 14 move off their mesh in the base groom; a curl makes them
# the farthest points); the band follows the value, so its top drops from 0.152 to 0.122
KNOWN_SH025 = (0.082, 0.122)
# lock_outside: no longer KNOWN (v0.3 twist fix, 6975190: spine_smooth weighted by band flatness; the stack scene's
# 0.319, KNOWN up to 0.331 since 8b03f03, now passes the 0.30 limit itself)
KNOWN_CURLED_EDIT = ("kink_add_1lock", "length_set_1lock")   # a committed edit on a lock carrying a Curl (0.29-0.55 s)
# a committed change LOWER in a curled lock's stack regrows the lock (plan, "Lead's call after B2 round 8", d9cdb34: a
# known limit of v0.3, 0.46-0.55 s; the prefix cache serves top-effect edits only). Still measured against the limit, so
# a regression past the recorded band shows as a fail
KNOWN_CURLED_LOWER = {"kink_move_below_tilt": 0.55}
# the option cases that may take another state run to run: none since ffeb23c (072's trace, 2026-12-07: Curl / Bend
# went through VEX sin / cos, 1 ulp off in some processes; now det_cossin, 8 of 8 processes one hash a case). A case
# goes back here only with its traced cause
KNOWN_OPTS: set = set()
# the cases whose effect is a Kink: B2 round 3 (fc7c1ee, the gain by cycles, the lead's call) changed their bytes on purpose
KINK_CASES = {"ramp_share_0_until_half", "ramp_cm_0_first_5cm", "amount_half", "kink_full", "opacity_half", "variation_1",
              "scope_group", "fill_mask_half"}
# changed references: an added Length's points are placed by its strand factor and primuvconvert since B2 round 7 (t113
# nit 4: the v0.2b cut-or-extend loop was 0.21-0.30 s on a curled lock), so these cases' bytes differ from fe9cc04 while
# their own numbers pass (i3_option_*). Every other Length case must still match fe9cc04's bytes
LENGTH_CASES = {"length_add_2cm", "length_random_0.5_1", "length_set_10cm_cut", "length_subtract_2cm"}

C = lib.Checks(OUT, meta={"suite": SUITE, "commit": COMMIT, "work": WORK, "base": BASE, "eq_base": EQ_BASE, "b2": B2, "ref": REF,
                          "started": time.strftime("%Y-%m-%d %H:%M:%S"), "argv": sys.argv[1:], "frame": 0})


def add(item, passed, value=None, limit=None, what="", evidence=""):
    return C.add(item, passed, value, limit, evidence=evidence or "accept.json", note=what)


def job(tag, script, suite, scene, args=(), threads=1):
    """(tag, argv, env, out json) of one sub-step in its own process."""
    out = f"{OUT}/{tag}.json"
    argv = [HYTHON, f"{HERE}/{script}", suite, scene, out, *args]
    env = dict(os.environ, HOUDINI_USER_PREF_DIR=PREFS, PYTHONDONTWRITEBYTECODE="1",
               PYTHONPATH=os.pathsep.join([suite, suite + "/packages/monofx_pipeline_common/src"]))
    env.pop("HOUDINI_MAXTHREADS", None)
    if threads:
        env["HOUDINI_MAXTHREADS"] = str(threads)
    return tag, argv, env, out


def run(jobs, parallel=1):
    """Run jobs (skipping those whose JSON already says done, so a run can resume); returns {tag: result}."""
    res = {}

    def one(j):
        tag, argv, env, out = j
        if os.path.isfile(out):
            try:
                r = json.load(open(out, encoding="utf-8"))
                if r.get("done"):
                    return tag, r
            except ValueError:
                pass
        t = time.perf_counter()
        with open(f"{OUT}/{tag}.out", "w", encoding="utf-8") as fh:
            subprocess.run(argv, env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=7200)
        C.log("ran", tag, round(time.perf_counter() - t, 1), "s")
        try:
            return tag, json.load(open(out, encoding="utf-8"))
        except (OSError, ValueError):
            return tag, {"error": f"no JSON from {tag}: see {tag}.out"}
    if parallel > 1:
        with cf.ThreadPoolExecutor(parallel) as ex:
            for tag, r in ex.map(one, jobs):
                res[tag] = r
    else:
        for j in jobs:
            tag, r = one(j)
            res[tag] = r
    return res


def want(step):
    return not ONLY or step in ONLY


def sc(name):
    return f"{WORK}/{name}"


# ---------------------------------------------------------------------------------------------------------------------
# item 1: migrated scenes, byte-equal (single-threaded), opened clean; the publish USD byte-equal
# ---------------------------------------------------------------------------------------------------------------------
SHOTS = [("sh020_rest", "sh020_t79.hiplc", ()), ("sh025_rest", "sh025_t79.hiplc", ()),
         ("sh020_f30", "sh020_t79.hiplc", ("--frame", "30")), ("sh025_f30", "sh025_t79.hiplc", ("--frame", "30"))]
HELENS = [("helen_fresh", "helen_v01.hiplc", ("--fresh",)), ("helen_edited", "helen_edited.hiplc", ()),
          ("helen_v01_as_saved", "helen_v01.hiplc", ()),
          ("t97_p1_edited", "t97_p1_edited.hiplc", ()), ("t98_p1_edited", "t98_p1_edited.hiplc", ()),
          ("t98_q1_edited", "t98_q1_edited.hiplc", ()), ("t98_h1_counts", "t98_h1_counts.hiplc", ())]


def step_eq():
    jobs = []
    for tag, scene, args in SHOTS:
        jobs += [job(f"eq_{tag}_base", "accept_v03_eq.py", EQ_BASE, sc(scene), args),
                 job(f"eq_{tag}_new", "accept_v03_eq.py", SUITE, sc(scene), args)]
    for tag, scene, args in HELENS:
        save = ("--save-locks", ",".join(str(k) for k in VARY_LOCKS))
        jobs += [job(f"eq_{tag}_base{i}", "accept_v03_eq.py", EQ_BASE, sc(scene), args + save)
                 for i in range(1, BASE_RUNS + 1)]
        jobs += [job(f"eq_{tag}_new" + ("" if i == 1 else str(i)), "accept_v03_eq.py", SUITE, sc(scene), args + save)
                 for i in range(1, NEW_RUNS + 1)]
    for which, suite in (("base", EQ_BASE), ("new", SUITE)):
        jobs.append(job(f"eq_publish_sh020_{which}", "accept_v03_eq.py", suite, sc("sh020_t79.hiplc"),
                        ("--publish", f"{OUT}/pub_{which}")))
    r = run(jobs, JOBS)
    for tag, _scene, _a in SHOTS:
        b, n = r[f"eq_{tag}_base"], r[f"eq_{tag}_new"]
        ok = bool(b.get("done") and n.get("done") and b.get("sha1") == n.get("sha1"))
        add(f"i1_byte_equal_{tag}", ok, {"base": b.get("sha1"), "new": n.get("sha1"), "strands": n.get("strands"),
                                         "errors": n.get("errors") or n.get("error")}, "same SHA-1",
            "output 1 (P + GROOM_ATTRIBS + topology), single-threaded, the reference build (--eq-base) against this one",
            f"eq_{tag}_*.json")
    import numpy as np

    def pts(tag_run):
        f = f"{OUT}/{tag_run}.npz"
        return dict(np.load(f)) if os.path.isfile(f) else {}

    # v0.2b's own run-to-run move per varying lock (cm), pooled over the runs of every Helen scene
    spread, runs_used = {}, 0
    for tag, _scene, _a in HELENS:
        states = [pts(f"eq_{tag}_base{i}") for i in range(1, BASE_RUNS + 1)]
        runs_used += sum(1 for s_ in states if s_)
        for k in VARY_LOCKS:
            arr = [s_[f"P{k}"] for s_ in states if f"P{k}" in s_]
            for a_i in range(len(arr)):
                for b_i in range(a_i + 1, len(arr)):
                    if arr[a_i].shape == arr[b_i].shape:
                        d = float(np.abs(arr[a_i].astype(np.float64) - arr[b_i]).max()) * 100
                        spread[k] = max(spread.get(k, 0.0), d)
    C.meta["definition_1"] = {"v02b_runs_a_scene": BASE_RUNS, "v02b_runs_pooled": runs_used,
                              "v02b_spread_cm_by_lock": {str(k): round(v, 6) for k, v in sorted(spread.items())}}
    ULP_CM = 2 * float(np.spacing(np.float32(2.0))) * 100       # 2 float32 steps at 2 m
    for tag, _scene, _a in HELENS:
        bases = [r[f"eq_{tag}_base{i}"] for i in range(1, BASE_RUNS + 1)]
        news = [(("" if i == 1 else str(i)), r[f"eq_{tag}_new" + ("" if i == 1 else str(i))]) for i in range(1, NEW_RUNS + 1)]
        if not all(x.get("done") for x in bases + [n for _s, n in news]):
            add(f"i1_byte_equal_{tag}", False, [(x.get("error") or "")[-300:] for x in bases + [n for _s, n in news]
                                               if not x.get("done")], "every run ran", evidence=f"eq_{tag}_*.json")
            continue
        seen = {}
        for b in bases:
            for k, v in b["per_lock"].items():
                seen.setdefault(k, set()).add(v)
        base_states = [pts(f"eq_{tag}_base{i}") for i in range(1, BASE_RUNS + 1)]
        within, off = {}, []
        for suffix, n in news:
            mine = pts(f"eq_{tag}_new{suffix}")
            for k, v in n["per_lock"].items():
                if v in seen.get(k, ()):
                    continue
                ki = int(k)
                arr = [s_[f"P{ki}"] for s_ in base_states if f"P{ki}" in s_]
                if ki in VARY_LOCKS and f"P{ki}" in mine and arr and any(a.shape == mine[f"P{ki}"].shape for a in arr):
                    move = min(float(np.abs(a.astype(np.float64) - mine[f"P{ki}"]).max()) * 100 for a in arr
                               if a.shape == mine[f"P{ki}"].shape)
                    limit = spread.get(ki, 0.0) + ULP_CM
                    within[f"{k}{'/' + suffix if suffix else ''}"] = {"move_cm": round(move, 6), "limit_cm": round(limit, 6)}
                    if move <= limit:
                        continue
                off.append(f"{k}{'/' + suffix if suffix else ''}")
        ok = not off and all(n["strands"] == bases[0]["strands"] and set(n["per_lock"]) == set(seen) for _s, n in news)
        add(f"i1_byte_equal_{tag}", ok,
            {"locks_failing": off, "new_states_not_seen_but_within_v02b_spread": within,
             "v02b_runs_differ_in": sorted((k for k, v in seen.items() if len(v) > 1), key=int),
             "v02b_hashes": len({b["sha1"] for b in bases}), "new_hashes": len({n["sha1"] for _s, n in news}),
             "new_equals_a_base_run_whole": any(n["sha1"] == b["sha1"] for _s, n in news for b in bases),
             "strands": [bases[0]["strands"], news[0][1]["strands"]]},
            "every lock an old state, or a known-varying lock within v0.2b's measured spread (definition 1)",
            f"single-threaded, per lock, {BASE_RUNS} v0.2b runs", f"eq_{tag}_*.json")
        add(f"i1_opens_clean_{tag}", not any(n.get("errors") for _s, n in news), [n.get("errors") for _s, n in news],
            "no node error", "the scene opened and cooked by this build", f"eq_{tag}_new*.json")
    pb, pn = r["eq_publish_sh020_base"].get("publish", {}), r["eq_publish_sh020_new"].get("publish", {})
    ok = bool(pb.get("ok") and pn.get("ok") and pb.get("groom", {}).get("sha1") == pn.get("groom", {}).get("sha1"))
    add("i1_publish_usd_byte_equal_sh020", ok,
        {"base": pb.get("groom"), "new": pn.get("groom"), "messages": [pb.get("message"), pn.get("message")]},
        "same SHA-1 of every curve's points, widths and counts",
        "sh020 as saved, published by the reference build (--eq-base) and by this one (single-threaded)", "eq_publish_sh020_*.json")
    okm = bool(pb.get("mesh") and pn.get("mesh") and pb["mesh"]["sha1"] == pn["mesh"]["sha1"])
    add("i1_publish_mesh_usd_byte_equal_sh020", okm, {"base": pb.get("mesh"), "new": pn.get("mesh")},
        "same SHA-1", "output 2's mesh USD beside it", "eq_publish_sh020_*.json")


# ---------------------------------------------------------------------------------------------------------------------
# item 2 and 7: undo, save / reopen, solo, Detect, Update regions, publish (accept_v03_persist.py)
# ---------------------------------------------------------------------------------------------------------------------
def step_persist():
    r = run([job("persist", "accept_v03_persist.py", SUITE, sc("helen_v01.hiplc"), (f"{OUT}/persist_work",))])["persist"]
    if r.get("error"):
        add("i2_persist_ran", False, r["error"][-1500:], evidence="persist.json")
    for name, row in (r.get("steps") or {}).items():
        ok = row["undo_steps"] == row["want"] and (row["want"] == 0 or (
            row.get("undo_data_back") and row.get("undo_groom_back") and row.get("redo_data_again")
            and row.get("redo_groom_again")))
        if name.startswith("solo"):
            ok = ok and not row["data_changed"] and not row["groom_changed"]
        add(f"i2_undo_{name}", ok, row, f"{row['want']} undo step; undo / redo back to the same data and output 1",
            "through the adapter's effects_* calls (the panel's)", "persist.json")
    re = r.get("reopen") or {}
    add("i2_save_reopen", bool(re.get("data_equal") and re.get("groom_equal") and not re.get("errors")), re,
        "same groom_data and output 1", "saved soloed, reopened", "persist.json")
    add("i2_solo_not_saved", re.get("solo_after_reopen") == [] and bool(r.get("saved_solo")),
        {"saved_with": r.get("saved_solo"), "after_reopen": re.get("solo_after_reopen")}, "solo cleared on reopen",
        evidence="persist.json")
    for key in ("detect", "update_regions"):
        d = r.get(key) or {}
        add(f"i2_{key}_keeps_effects", bool(d.get("effects_kept") and d.get("kink_acts") and d.get("curl_acts")
                                            and not d.get("errors")), d,
            "effects kept and still acting", "Detect / Update regions on a groom with a stack", "persist.json")
    ps, pu = r.get("publish_soloed") or {}, r.get("publish_unsoloed") or {}
    add("i7_publish_bakes_the_stack", bool(ps.get("ok") and ps.get("usd_equals_groom")),
        {k: ps.get(k) for k in ("ok", "usd_points", "groom_points", "usd_equals_groom", "message")},
        "the USD's curves = output 1's points", "published while an effect was soloed", "persist.json")
    add("i7_solo_never_published", bool(r.get("publish_same_points")),
        {"soloed": ps.get("usd_points"), "unsoloed": pu.get("usd_points")}, "the same groom soloed or not",
        evidence="persist.json")
    add("i7_stack_recorded", bool(ps.get("grooming_data_equals_scene") and ps.get("publish_json_effects")),
        {"grooming_data_effects": ps.get("grooming_data_effects"), "publish_json_effects": ps.get("publish_json_effects")},
        "grooming_data.json = the scene's data; publish.json lists the effects", "plan section 8", "persist.json")
    add("i7_output2_on_disk", bool(ps.get("mesh_on_disk") and ps.get("publish_json_mesh_usd")),
        {k: ps.get(k) for k in ("mesh_on_disk", "mesh_prims", "mesh_points", "output2_points", "files")},
        "the mesh USD beside the groom", "output 2 \"Mesh\" written by Publish", "persist.json")


# ---------------------------------------------------------------------------------------------------------------------
# items 3, 5, 9 through grooming-check (accept_v03_check.py)
# ---------------------------------------------------------------------------------------------------------------------
def step_check():
    r = run([job("check_stack", "accept_v03_check.py", SUITE, sc("t13_sh020.hiplc"),
                 ("stack", f"{OUT}/check_work", REF), threads=0),
             job("check_section", "accept_v03_check.py", SUITE, sc("helen_edited.hiplc"), ("section",), threads=0),
             job("check_curl_all", "accept_v03_check.py", SUITE, sc("helen_v01.hiplc"), ("curl_all",), threads=0)])
    s = r["check_stack"]
    q = s.get("qc_clean") or {}
    fv = q.get("v02b_failed_values") or {}
    add("i5_base_groom_v02b_checks",
        bool(q) and not q.get("v02b_failed") and q.get("v02b_count", 0) >= 28,
        {"failed": q.get("v02b_failed"), "values": fv, "count": q.get("v02b_count"), "stack": q.get("stack")},
        {"limits": "unchanged"},
        "every v0.2b check passes, limits unchanged (lock_outside's KNOWN gone with the v0.3 twist fix, 6975190)",
        "check_stack.json, check_work/qc_clean/qc_report.json")
    for c in q.get("effect_checks") or []:
        if c.get("judged") is False:
            continue
        add(f"i5_clean_{c['check'].replace(' ', '_').replace('#', '')}", bool(c["pass"]), c["value"], c["limit"],
            "the effect against its own parameters (B4)", "check_stack.json")
    for row in s.get("faults") or []:
        if row["case"] == "control_all":
            add("i5_fault_probe_control_passes", row["as_expected"], [c for c in row["checks"] if not c["pass"]],
                "every effect check passes", "effect_report on the unchanged stack", "check_stack.json")
            continue
        add(f"i5_fault_{row['case']}_fails", row["as_expected"],
            [(c["check"], c["value"], c["limit"]) for c in row["checks"] if c.get("judged", True)],
            "fails its effect's check", "planted: the network does other than the data", "check_stack.json")
    if s.get("error"):
        add("i5_check_stack_ran", False, s["error"][-1500:], evidence="check_stack.json")
    ca = r["check_curl_all"]
    if ca.get("error"):
        add("i3_curl_all_ran", False, ca["error"][-1500:], evidence="check_curl_all.json")
    for turns, row in (ca.get("curl_all") or {}).items():
        judged = [c for c in row["checks"] if c.get("judged", True) and c["value"] is not None]
        ok = (bool(judged) and all(c["pass"] for c in judged) and row["root_move_max_cm"] <= LEAK_CM
              and row["locks_over_4x_radius"] == 0)
        add(f"i3_curl_all_locks_{turns}", ok,
            {"checks": [(c["check"], c["value"], c["limit"]) for c in row["checks"]],
             "root_move_max_cm": row["root_move_max_cm"], "locks_over_4x_radius": row["locks_over_4x_radius"],
             "worst_locks": row["worst_locks"]},
            {"curl": "B4 limits", "roots_cm": LEAK_CM, "locks_over_4x_radius": 0},
            "Curl r 0.5 cm on every lock of Helen fresh (t113 blocker 1; expected to fail until B2 fixes it)",
            "check_curl_all.json")
    sec = r["check_section"]
    if sec.get("error"):
        add("i9_section_ran", False, sec["error"][-1500:], evidence="check_section.json")
    for label, per in (sec.get("section") or {}).items():
        for lock, checks in per.items():
            judged = [c for c in checks if c.get("judged", True) and c["value"] is not None]
            add(f"i9_section_{label}_{lock}", bool(judged) and all(c["pass"] for c in judged),
                [(c["check"].split()[-1], c["value"], c["limit"]) for c in checks],
                "outside, bare cells, ring (B4 limits)", "Section measured at each point's own u", "check_section.json")


# ---------------------------------------------------------------------------------------------------------------------
# items 3, 4, 6, 9 and the cost targets (accept_v03_fx.py, B2's measures), one at a time
# ---------------------------------------------------------------------------------------------------------------------
def step_fx():
    r = run([job("fx_recook", "accept_v03_fx.py", SUITE, sc("helen_v01.hiplc"), ("recook", "--fresh"), threads=0),
             job("fx_mask", "accept_v03_fx.py", SUITE, sc("helen_v01.hiplc"), ("mask", "--fresh"), threads=0),
             job("fx_section", "accept_v03_fx.py", SUITE, sc("helen_edited.hiplc"), ("section",), threads=0),
             job("fx_cost", "accept_v03_fx.py", SUITE, sc("helen_v01.hiplc"), ("cost", "--fresh", "--rounds", "5"),
                 threads=0),
             job("fx_fullcook_base1", "accept_v03_fx.py", BASE, sc("helen_v01.hiplc"), ("fullcook", "--fresh"), threads=0),
             job("fx_fullcook_new1", "accept_v03_fx.py", SUITE, sc("helen_v01.hiplc"), ("fullcook", "--fresh"), threads=0),
             job("fx_fullcook_base2", "accept_v03_fx.py", BASE, sc("helen_v01.hiplc"), ("fullcook", "--fresh"), threads=0),
             job("fx_fullcook_new2", "accept_v03_fx.py", SUITE, sc("helen_v01.hiplc"), ("fullcook", "--fresh"), threads=0),
             job("fx_shot_sh020", "accept_v03_fx.py", SUITE, sc("sh020_t79.hiplc"), ("shot", "--frame", "30"), threads=0),
             job("fx_shot_sh025", "accept_v03_fx.py", SUITE, sc("sh025_t79.hiplc"), ("shot", "--frame", "30"), threads=0)],
            parallel=1)
    rc = r["fx_recook"]
    for name, row in (rc.get("steps") or {}).items():
        grown, changed = set(row["display_grown"]), set(row["changed"])
        back = set(row.get("changed_to_seen", []))
        # every grown lock changed; a lock that changed without growing went back to bytes it had before (the cache)
        exact = grown <= changed and (changed - grown) <= back if not name.startswith("solo") else not changed
        if name in KNOWN_CURLED_LOWER and not row["within"]:
            known = row["display_s"] <= KNOWN_CURLED_LOWER[name]
            add(f"i4_recook_{name}", None if known else False, row,
                {"limit_s": row["limit_s"], "known_up_to_s": KNOWN_CURLED_LOWER[name]},
                "KNOWN (plan, Lead's call after B2 round 8, d9cdb34): a change lower in a curled lock's stack regrows "
                "the lock; over the recorded band it fails", "fx_recook.json")
            add(f"i4_recook_{name}_locks", exact, {"grown": sorted(grown), "changed": sorted(changed)},
                "grown = changed (or back to a cached state)", evidence="fx_recook.json")
            continue
        if name in KNOWN_CURLED_EDIT and not row["within"]:
            add(f"i4_recook_{name}", None, row, row["limit_s"],
                "KNOWN (B2 round 2): a committed edit on a lock carrying a Curl, 0.29-0.55 s; the slider drag is under "
                "0.3 s", "fx_recook.json")
            add(f"i4_recook_{name}_locks", exact, {"grown": sorted(grown), "changed": sorted(changed)},
                "grown = changed (or back to a cached state)", evidence="fx_recook.json")
            continue
        add(f"i4_recook_{name}", bool(exact and row["within"]), row,
            f"grown = changed (or back to a cached state); display <= {row['limit_s']} s",
            "Helen fresh, display at full hair", "fx_recook.json")
    for key in ("back_to_base", "back_to_base_2"):
        v = (rc.get(key) or {}).get("changed_vs_base")
        add(f"i4_{key}_bytes", v == [], v, "every lock's bytes as before", evidence="fx_recook.json")
    if rc.get("error"):
        add("i4_recook_ran", False, rc["error"][-1500:], evidence="fx_recook.json")
    m = rc_m = r["fx_mask"]
    mk, lr = m.get("mask") or {}, m.get("mask_loop_read") or {}
    add("i3_mask_leak", lr.get("moved_with_loop_layer_0 (leak)") == 0 and lr.get("strands_judged", 0) > 0, lr, 0,
        "a Curl under a painted disc: no strand whose root reads layer 0 moved over 0.01 cm", "fx_mask.json")
    add("i3_mask_recook", bool(mk) and mk.get("display_s", 99) <= mk.get("display_limit_s", 0)
        and sorted(mk.get("display_grown", [])) == sorted(mk.get("changed", [])), mk, mk.get("display_limit_s"),
        "the locks under the stroke grow, within 0.2 s a lock + 0.1 s", "fx_mask.json")
    _ = rc_m
    se = r["fx_section"]
    today = se.get("today_outside") or {}
    for label, row in (se.get("section") or {}).items():
        worst = {k: v for k, v in row["outside"].items()}
        ok = all(v >= 0 and v <= max(OUTSIDE_MADE, 0) and v <= max(today.get(k, today.get(str(k), 1.0)), OUTSIDE_MADE)
                 for k, v in worst.items())
        add(f"i9_made_mesh_{label}", ok, {"outside": worst, "today": today}, OUTSIDE_MADE,
            "hair outside the made mesh (definition 3)", "fx_section.json")
    add("i9_mesh_lock_without_override_unchanged", se.get("section_back") == [], se.get("section_back"),
        "back to today's section: every lock's bytes as before", evidence="fx_section.json")
    import statistics
    co = (r["fx_cost"].get("cost") or {})
    fb = [r[f"fx_fullcook_base{i}"].get("fullcook") or {} for i in (1, 2)]
    fn = [r[f"fx_fullcook_new{i}"].get("fullcook") or {} for i in (1, 2)]
    # Q16 B's cost is against v0.2b's cook (config.CURL_TARGET_COOK_X: "x v0.2b's cook"), the user's call 2026-12-06:
    # v0.2b's cold cook of output 1 on the same scene is fx_fullcook_base*'s. The ratio to this build's own base cook
    # stays in the evidence: since W3 compiled the lock loop that base is ~4 x faster, while the cache merges are not.
    if all(fb) and co.get("median"):
        v02b_s = statistics.median([t for x in fb for t in x["times"]])
        v02b_pts = fb[0]["points"]
        ck = {"v0.2b_median_s": v02b_s, "curl_kink_median_s": co["median"]["curl_kink"],
              "cook_x": round(co["median"]["curl_kink"] / v02b_s, 3), "this_build": co}
        add("i4_cost_curl_kink_cook", ck["cook_x"] <= CURL_COOK_X, ck, CURL_COOK_X,
            "Q16 B: Curl 0.16 turns/cm + Kink on every lock, cold cook of output 1, median of 5, x v0.2b's cold cook",
            "fx_cost.json, fx_fullcook_base*.json")
        add("i4_cost_curl_kink_points", co["points"]["curl_kink"] / v02b_pts <= CURL_POINTS_X,
            {"v0.2b": v02b_pts, "curl_kink": co["points"]["curl_kink"],
             "points_x": round(co["points"]["curl_kink"] / v02b_pts, 3)}, CURL_POINTS_X,
            evidence="fx_cost.json, fx_fullcook_base*.json")
    else:
        add("i4_cost_curl_kink_cook", False, [r["fx_cost"].get("error") or co] + [x.get("error") for x in fb], CURL_COOK_X,
            evidence="fx_cost.json, fx_fullcook_base*.json")
        add("i4_cost_curl_kink_points", False, co.get("points"), CURL_POINTS_X, evidence="fx_cost.json")
    if all(fb) and all(fn):
        mb = statistics.median([t for x in fb for t in x["times"]])
        mn = statistics.median([t for x in fn for t in x["times"]])
        # note 49 grows another groom than v0.2b on purpose (Helen fresh 4,184,699 -> 3,485,692 points): the same groom
        # is item 1's (byte-equal to --eq-base); here only the time, the points beside it
        add("i4_migrated_full_cook", mn <= mb * FULLCOOK_X,
            {"base_median_s": mb, "new_median_s": mn, "x": round(mn / mb, 3), "points": [fb[0]["points"], fn[0]["points"]],
             "strands": [fb[0]["strands"], fn[0]["strands"]]},
            FULLCOOK_X, "Helen fresh, cold output 1, 5 cooks a run, the builds alternated twice", "fx_fullcook_*.json")
    else:
        add("i4_migrated_full_cook", False, [x.get("error") for x in (r["fx_fullcook_base1"], r["fx_fullcook_new1"])],
            evidence="fx_fullcook_*.json")
    s20 = (r["fx_shot_sh020"].get("shot") or {})
    add("i6_shot_sh020_curl_kink", abs(s20.get("curl_kink", {}).get("diff_cm", 99)) <= SHOT_CM, s20.get("curl_kink"),
        SHOT_CM, "t56 measure at frame 30, Curl 0.16 + Kink on every lock", "fx_shot_sh020.json")
    add("i6_shot_sh020_base", abs(s20.get("base", {}).get("diff_cm", 99)) <= SHOT_CM, s20.get("base"), SHOT_CM,
        evidence="fx_shot_sh020.json")
    s25 = (r["fx_shot_sh025"].get("shot") or {})
    d = s25.get("curl_kink", {}).get("diff_cm", None)
    add("i6_shot_sh025_base", abs(s25.get("base", {}).get("diff_cm", 99)) <= SHOT_CM, s25.get("base"), SHOT_CM,
        evidence="fx_shot_sh025.json")
    known = d is not None and d > SHOT_CM and KNOWN_SH025[0] <= d <= KNOWN_SH025[1]
    add("i6_shot_sh025_curl_kink", None if known else (d is not None and abs(d) <= SHOT_CM),
        {"curl_kink": s25.get("curl_kink"), "curl": s25.get("curl"), "worst_locks": s25.get(
            "locks_by_curl_kink_diff (diff, lock, rest, frame, base diff)", [])[:6]},
        {"limit": SHOT_CM, "known_band": KNOWN_SH025},
        "KNOWN (B2 round 2): sh025's back locks already move off their mesh in the base groom; a curl makes them the "
        "farthest points", "fx_shot_sh025.json")


# ---------------------------------------------------------------------------------------------------------------------
# item 3 (influence options) and the 4 option cases recorded as differing from fe9cc04 (accept_v03_opts.py)
# ---------------------------------------------------------------------------------------------------------------------
def step_opts():
    r = run([job("opts_new1", "accept_v03_opts.py", SUITE, sc("helen_v01.hiplc")),
             job("opts_new2", "accept_v03_opts.py", SUITE, sc("helen_v01.hiplc")),
             job(OPTS_REF_TAG, "accept_v03_opts.py", OPTS_REF, sc("helen_v01.hiplc"))], JOBS)
    c = (r["opts_new1"].get("cases") or {})
    c2 = (r["opts_new2"].get("cases") or {})
    cb = (r[OPTS_REF_TAG].get("cases") or {})
    one = [5]

    def ok_locks(v, want_locks):
        return not v.get("errors") and v.get("locks_changed") == want_locks
    med_len = (c.get("length_cull_below_median") or {}).get("asked_cm", 80.0)
    rules = {
        "ramp_cm_0_first_5cm": lambda v: ok_locks(v, one) and v["move_first_5cm"] <= LEAK_CM,
        "amount_half": lambda v: ok_locks(v, one) and abs(v["moved_share"] - 0.5) <= 3 * (0.25 / 3040) ** 0.5,
        "kink_full": lambda v: ok_locks(v, one) and abs(v["p95_move_median_cm"] / 0.25 - 1) <= 0.10,
        "opacity_half": lambda v: ok_locks(v, one) and abs(v["p95_move_median_cm"] / 0.125 - 1) <= 0.10,
        "variation_1": lambda v: ok_locks(v, one) and abs(v["p95_move_median_cm"] / 0.25 - 1) <= 0.10,
        "scope_group": lambda v: not v.get("errors") and v["locks_changed"] == v["group_locks"],
        "fill_mask_0": lambda v: ok_locks(v, []),
        "fill_mask_half": lambda v: ok_locks(v, one) and abs(v["p95_move_median_cm"] / 0.125 - 1) <= 0.10,
        "fill_mask_multiply_0": lambda v: ok_locks(v, []),
        "length_set_10cm_cut": lambda v: ok_locks(v, one) and all(abs(x / 10 - 1) <= 0.02 for x in v["len_cm_min_med_max"]),
        "length_add_2cm": lambda v: ok_locks(v, one) and abs(v["added_cm_median"] - 2) <= 0.02 * med_len,
        "length_subtract_2cm": lambda v: ok_locks(v, one) and abs(v["added_cm_median"] + 2) <= 0.02 * med_len,
        "length_scale_half": lambda v: ok_locks(v, one) and all(abs(x / 0.5 - 1) <= 0.02 for x in v["ratio_min_max"]),
        "length_random_0.5_1": lambda v: ok_locks(v, one) and v["ratio_min_med_max"][0] >= 0.49
        and v["ratio_min_med_max"][2] <= 1.01,
        "length_cull_below_median": lambda v: not v.get("errors") and v["shortest_kept_cm"] >= v["asked_cm"] * 0.98
        and v["kept"] < v["before"],
        "frizz_random_freq_tip_bias": lambda v: ok_locks(v, one) and v["move_before_0.3_cm"] <= 0.1 * v["move_after_0.4_cm"],
        "bend_start_half_stiffness": lambda v: ok_locks(v, one) and v["move_before_0.45_cm"] <= LEAK_CM,
    }
    for name, v in c.items():
        rule = rules.get(name, lambda v: ok_locks(v, one))
        try:
            ok = bool(rule(v))
        except Exception as exc:
            ok, v = False, dict(v, rule_error=repr(exc))
        add(f"i3_option_{name}", ok, {k: x for k, x in v.items() if k not in ("sha1", "sha1_lock")},
            "only the locks it reaches; its number (definition 2)", "B2's case, this build", "opts_new1.json")
    if "ramp_share_0_until_half" in c:
        v = c["ramp_share_0_until_half"]
        add("i3_option_ramp_share_0_until_half", None if not v.get("errors") and v.get("locks_changed") == one else False,
            {k: x for k, x in v.items() if k not in ("sha1", "sha1_lock")}, "moves past 0.6, not before 0.5",
            "REPORTED, not graded: B2's measure reads points by index and the ramp acts by arc share (0.03 cm before "
            "0.5); the leak with a ramp is graded on i5_clean_curl*_effect_leak_share (exact arc share)", "opts_new1.json")
    repeat = sorted(k for k in c if c[k].get("sha1_lock") != c2.get(k, {}).get("sha1_lock"))
    vs_b2 = sorted(k for k in c if c[k].get("sha1_lock") != cb.get(k, {}).get("sha1_lock"))
    # strict since ffeb23c: every case repeats its bytes (KNOWN_OPTS lists a case only with its traced cause)
    add("i3_options_repeat_their_bytes", None if repeat and set(repeat) <= KNOWN_OPTS else not repeat, repeat,
        "every case equal in two runs of this build",
        "Curl / Bend run-to-run states traced to VEX sin / cos and fixed in ffeb23c (det_cossin)",
        "opts_new1.json, opts_new2.json")
    if OPTS_REF_TAG == "opts_eq_base":
        # note 49 re-reference: every case's lock differs from fe9cc04 (99,928 strands against 118,705: note 49's split),
        # so the cases are held to the --eq-base build's bytes; only a case in KNOWN_OPTS may differ
        unexpected = sorted(set(vs_b2) - KNOWN_OPTS)
        add("option_cases_vs_eq_base", False if unexpected else (None if vs_b2 else True),
            {"differ_from_eq_base": vs_b2, "known_opts": sorted(set(vs_b2) & KNOWN_OPTS), "unexpected": unexpected},
            "every case's lock byte-equal to the --eq-base build",
            "note 49 re-reference (fe9cc04 is before note 49's split)", f"opts_new1.json, {OPTS_REF_TAG}.json")
        return
    unexpected = sorted(set(vs_b2) - KNOWN_OPTS - KINK_CASES - LENGTH_CASES)
    add("known_option_cases_vs_fe9cc04", None if not unexpected else False,
        {"differ_from_fe9cc04": vs_b2, "kink_cases_by_intent": sorted(set(vs_b2) & KINK_CASES),
         "length_cases_by_intent": sorted(set(vs_b2) & LENGTH_CASES),
         "recorded_4": sorted(set(vs_b2) & KNOWN_OPTS), "unexpected": unexpected},
        "only the Kink cases (round 3's gain), the 4 Length cases (round 7's placement) and the 4 recorded",
        "KNOWN: B2's first build against this one; changed references with their causes", "opts_new1.json, opts_fe9cc04.json")


# ---------------------------------------------------------------------------------------------------------------------
# t139: a crumb in the hair mesh is not a lock
# ---------------------------------------------------------------------------------------------------------------------
def step_crumb():
    out = f"{OUT}/crumb.json"
    env = dict(os.environ, HOUDINI_USER_PREF_DIR=PREFS, PYTHONDONTWRITEBYTECODE="1", HOUDINI_MAXTHREADS="1",
               PYTHONPATH=os.pathsep.join([SUITE, SUITE + "/packages/monofx_pipeline_common/src"]))
    r = run([("crumb", [HYTHON, f"{HERE}/accept_v03_crumb.py", SUITE, sc("helen_v01.hiplc"), out], env, out)])["crumb"]
    if not r.get("done"):
        add("crumb_ran", False, r.get("error"), "a result", "accept_v03_crumb.py", "crumb.out")
        return
    plain, new, off, old, again = (r[k] for k in ("plain", "crumb_detect", "rule_off", "old_scene_opened",
                                                  "old_scene_detected"))
    extra = sorted(set(off["locks"]) - set(plain["locks"]))
    grown = sum(off["by_lock"].get(str(i), 0) for i in extra)
    add("crumb_control_rule_off_grows_hair", len(extra) == 1 and grown > 0, {"locks": extra, "strands": grown},
        "without the rule the crumb is one lock with strands", "the bug this check guards", "crumb.json")
    add("crumb_helen_has_none", not plain["warnings"] and plain["shortest_cm"] > 10 * 0.5,
        {"pieces": plain["pieces"], "shortest_cm": plain["shortest_cm"], "warnings": plain["warnings"]},
        "no crumb on Helen; its shortest lock over 10 x the limit", "threshold floor", "crumb.json")
    add("crumb_helen_no_winding_spine", not any("winds" in w for w in plain["all_warnings"]), plain["all_warnings"],
        "no Helen spine flagged as winding over its mesh", "t139: the warning's false positives", "crumb.json")
    add("crumb_detect_makes_no_lock",
        new["locks"] == plain["locks"] and new["by_lock"] == plain["by_lock"] and not new["orphans"],
        {"locks": len(new["locks"]), "plain": len(plain["locks"]), "strands": sum(new["by_lock"].values()),
         "plain_strands": sum(plain["by_lock"].values())},
        "the same locks and strands a lock as without the crumb", "", "crumb.json")
    add("crumb_is_warned_not_undetected", len(new["warnings"]) == 1 and new["undetected"] == 0 and not new["errors"],
        {"warnings": new["warnings"], "undetected": new["undetected"], "errors": new["errors"]},
        "one preflight warning, nothing blocks Publish", "", "crumb.json")
    add("crumb_old_scene_grows_nothing_on_it",
        all(str(i) not in old["by_lock"] for i in extra) and any("Detect locks" in w for w in old["warnings"]),
        {"crumb_strands": {i: old["by_lock"].get(str(i), 0) for i in extra}, "warnings": old["warnings"]},
        "a stored crumb lock grows no hair before any Detect, and the warning says Detect", "", "crumb.json")
    add("crumb_old_scene_detect_drops_it",
        again["locks"] == plain["locks"] and again["by_lock"] == plain["by_lock"] and not again["orphans"]
        and not again["counts"].get("orphaned"),
        {"locks": len(again["locks"]), "orphans": again["orphans"], "counts": again["counts"]},
        "Detect removes it (not missing); strands a lock as without the crumb", "", "crumb.json")


# ---------------------------------------------------------------------------------------------------------------------
# t151: the hair mesh input is optional (a groom of drawn locks on the scalp alone)
# ---------------------------------------------------------------------------------------------------------------------
def step_scalp_only():
    out = f"{OUT}/scalp_only.json"
    env = dict(os.environ, HOUDINI_USER_PREF_DIR=PREFS, PYTHONDONTWRITEBYTECODE="1", HOUDINI_MAXTHREADS="1",
               PYTHONPATH=os.pathsep.join([SUITE, SUITE + "/packages/monofx_pipeline_common/src"]))
    r = run([("scalp_only", [HYTHON, f"{HERE}/accept_v03_scalp_only.py", SUITE, sc("helen_v01.hiplc"), out], env,
              out)])["scalp_only"]
    if not r.get("done"):
        add("scalp_only_ran", False, r.get("error") or r.get("steps"), "a result", "accept_v03_scalp_only.py",
            "scalp_only.out")
        return
    st = r["steps"]
    clean = {k: v.get("errors") or v.get("cook_error") for k, v in st.items() if v.get("errors") or v.get("cook_error")}
    add("scalp_only_cooks_clean", not r["hair_wired"] and not clean, clean or "none",
        "a node wired to the scalp alone: no error at any step", "", "scalp_only.json")
    add("scalp_only_detect_refused", "No hair mesh wired" in st["detect"].get("raised", "")
        and r["detect_wrote_nothing"], st["detect"].get("raised"),
        "Detect locks refused, nothing written", "", "scalp_only.json")
    first = r["first_draw"]
    add("scalp_only_first_draw_splits", first["regions_points"] > 0 and not first["stale"]
        and "no regions yet" not in (first["message"] or ""), first,
        "the first drawn lock makes the first split (no Detect to make it)", "", "scalp_only.json")
    counts = st["draw_2"].get("by_lock", {})
    add("scalp_only_drawn_locks_grow", len(counts) == 2 and all(n > 0 for n in counts.values()), counts,
        "two drawn locks, each with strands", "", "scalp_only.json")
    add("scalp_only_width_regrows", r["width_changed_hair"] and not st["width"].get("raised"),
        r["width_changed_hair"], "a Width edit changes the lock's hair", "", "scalp_only.json")
    add("scalp_only_regions_and_publish", not st["update_regions"].get("raised") and r["publish"]["ok"]
        and r["publish"]["exists"] and r["publish"]["mesh_exists"], r["publish"],
        "Update regions runs; Publish writes the groom USD and its mesh", "", "scalp_only.json")
    add("scalp_only_own_groom_unwired", not st["own_unwired"].get("errors") and not st["own_unwired"].get("cook_error")
        and "No hair mesh wired" in st["own_detect"].get("raised", "") and r["own_data_unchanged"],
        {"errors": st["own_unwired"].get("errors"), "detect": st["own_detect"].get("raised"),
         "data_unchanged": r["own_data_unchanged"]},
        "the scene's groom with its mesh unwired: no error, Detect refused, data as it was", "", "scalp_only.json")
    add("scalp_only_own_groom_back", r["own_groom_back"], r["own_groom_back"],
        "wired again, output 1 as before", "", "scalp_only.json")


# ---------------------------------------------------------------------------------------------------------------------
# Root areas W2 (docs/plans/grooming_territory.md, "territory" in the code): an older scene's split baked, outputs
# byte-equal; local == full rule
# ---------------------------------------------------------------------------------------------------------------------
TERRITORY_SCENES = (("helen_edited", "helen_edited.hiplc"), ("helen_v01", "helen_v01.hiplc"))


def step_territory():
    r = run([job(f"territory_{tag}", "accept_territory.py", SUITE, sc(scene)) for tag, scene in TERRITORY_SCENES]
            + [job("territory_first_draw", "accept_territory_first_draw.py", SUITE, sc("helen_edited.hiplc")),
               job("territory_handles", "accept_territory_handles.py", SUITE, sc("helen_edited.hiplc")),
               job("territory_share", "accept_territory_share.py", SUITE, sc("helen_edited.hiplc")),
               job("territory_rebake", "accept_territory_rebake.py", SUITE, sc("helen_v01.hiplc"))], JOBS)
    rb = r["territory_rebake"]
    if rb.get("error") or not rb.get("done"):
        add("terr_rebake_ran", False, (rb.get("error") or "not done")[-1500:], evidence="territory_rebake.json")
    else:
        st = {s["step"]: s for s in rb["steps"]}
        n = st["first edit bakes"]["territory_layers"]
        after = [st["edit after the stale data"], st["flag on the baked data"]]
        add("terr_rebake_safe",
            bool(rb["pending_on_load"] and n > 0 and rb["same_after_stale"] and rb["same_after_flag"]
                 and all(not x["error"] and not x["flag"] and x["territory_layers"] == n and x["layers_twice"] == 0
                         for x in after)),
            {"steps": rb["steps"], "same_after_stale": rb["same_after_stale"], "same_after_flag": rb["same_after_flag"]},
            "a bake asked again on a baked split (stale data written back, or the flag set on baked data): no error, "
            "flag cleared, one Territory layer a baked lock, the kept owners the first bake's",
            "t168, 107's find: every write raised 'An attribute with this name already exists'", "territory_rebake.json")
    ts = r["territory_share"]
    if ts.get("error") or not ts.get("done"):
        add("terr_share_ran", False, (ts.get("error") or "not done")[-1500:], evidence="territory_share.json")
    else:
        mv = ts["moves"]
        add("terr_share_root_cooks_one",
            len(mv) == 4 and all(not m["extra"] for m in mv) and ts["shared_prims"] > 0,
            {"shared_prims": ts["shared_prims"],
             "moves": [{k: m[k] for k in ("lock", "cooked", "whorl_changed", "extra", "edit_s", "regions")} for m in mv]},
            "overlap on (every lock Share, Spread 0): a root handle moved 0.3 cm and back, on two locks, cooks the moved "
            "lock again and a lock whose whorl changed, no other",
            "t160, 077's addition: a Share lock crossing another lock's oval recooked it (oval_ctx read every owner)",
            "territory_share.json")
        add("terr_share_cached_is_fresh",
            not ts["differ_from_fresh"] and ts["locks"] > 0,
            {k: ts[k] for k in ("differ_from_fresh", "differ_from_start", "locks")},
            "after the moves every lock's strands (points, counts) are byte for byte a fresh cook of the whole groom",
            "the locks left cached must be what the rule makes now", "territory_share.json")
    th = r["territory_handles"]
    if th.get("error") or not th.get("done"):
        add("terr_handles_ran", False, (th.get("error") or "not done")[-1500:], evidence="territory_handles.json")
    else:
        cs = th["cases"]
        # a shape edit moves the lock's carried mesh, so its own distance to the skin (owner_dist, the panel's "thin
        # under floating mesh") is measured again; owners, reach, weights and divisors stay
        add("terr_handles_nonroot_keep_split",
            all(cs[n]["key_same"] and cs[n]["regions"]["points"] == 0
                and set(cs[n]["arrays_differ"]) <= {"owner_dist"} for n in ("mid", "tip")),
            {n: cs[n] for n in ("mid", "tip")},
            "a middle / tip handle moved 0.3 cm: the lock's Root area key the same, 0 prims decided again, the split's "
            "arrays as before (owner_dist aside)",
            "t160 item 2: the root frame came from the whole spine and re-split Goat's lock 63", "territory_handles.json")
        add("terr_handles_local_is_full",
            all(cs[n]["local_vs_full"] == {} and cs[n]["regions"]["mode"] == "local"
                and cs[n]["regions"]["points"] < th["prims"] for n in ("root", "exclusive", "spread_1cm")),
            {n: cs[n] for n in ("root", "exclusive", "spread_1cm")},
            "root handle, Exclusive, Root spread 1 cm on a baked lock: the local split equals a full split of the same "
            "edit in every point array, deciding fewer prims than the scalp's",
            "t160 item 4: a baked lock's edit decided the whole scalp", "territory_handles.json")
    fd = r["territory_first_draw"]
    if fd.get("error") or not fd.get("done"):
        add("terr_first_draw_ran", False, (fd.get("error") or "not done")[-1500:], evidence="territory_first_draw.json")
    else:
        add("terr_first_draw_keeps_the_rule",
            bool(fd["bake_before"] and not fd["bake_after"] and fd["baked_are_the_held_locks"]
                 and not fd["unheld_not_excluded"] and fd["old_spread_unlimited"] == fd["old_held"]
                 and "spread_cm" not in fd["new_overrides"]
                 and fd["new_owned_prims"] > 0 and fd["new_strands"] > 0),
            {k: v for k, v in fd.items() if k not in ("baked_locks", "suite")},
            "the bake keeps every old lock's split and leaves the new lock to the rule: it owns skin and grows hair",
            "first edit after opening an older scene is a drawn lock (083's GUI check, Goat: 0 strands)",
            "territory_first_draw.json")
    for tag, _scene in TERRITORY_SCENES:
        v = r[f"territory_{tag}"]
        ev = f"territory_{tag}.json"
        if v.get("error") or not v.get("done"):
            add(f"terr_{tag}_ran", False, (v.get("error") or "not done")[-1500:], evidence=ev)
            continue
        bv, ab = v["baked_vs_saved"], v["after_bake"]
        add(f"terr_{tag}_bake_byte_equal", bool(bv["out0_same"] and bv["out1_same"] and bv["owner_sets_differ"] == 0),
            {"baked_vs_saved": bv, "bake": v.get("bake")}, "outputs 0 / 1 byte-equal, 0 prims with other owners",
            "the bake keeps an older scene's split (the user's pick, 2026-12-08)", ev)
        n_baked = ab.get("baked_locks", ab["locks"])
        add(f"terr_{tag}_bake_layers", bool(not ab["flag"] and ab["territory_layers"] == n_baked
                                            and ab["spread_unlimited"] == n_baked), ab,
            "a hidden frozen skin and Root spread no limit per lock the old split holds (excluded ones own nothing),"
            " flag cleared", "", ev)
        differ = (v.get("bake") or {}).get("differ", 0)
        edits = [s for s in v["steps"] if "off_rule" in s and s["step"] not in ("width c", "root spread c 0")]
        add(f"terr_{tag}_local_is_the_rule", all(s["off_rule"] <= differ for s in edits) and len(edits) == 4,
            {s["step"]: {"off_rule": s["off_rule"], "order_off_rule": s.get("order_off_rule"), **s["regions"]}
             for s in edits},
            f"prims off the full rule <= the bake's differ ({differ})", "local split after each edit", ev)
        fz = v.get("frozen_skin") or {}
        add(f"terr_{tag}_frozen_skin_refused", bool(fz.get("layers") and fz.get("refused")
                                                    and fz["unchanged"]["out0_same"] and fz["unchanged"]["out1_same"]
                                                    and fz["unchanged"]["owner_sets_differ"] == 0),
            fz, "a brush on lock c's frozen skin is refused, nothing changes",
            "no Territory layers (the user, 2026-12-08)", ev)
        se, sz = v.get("shape_edit") or {}, v.get("spread_zero") or {}
        older = se.get("regions", {}).get("mode") == "none"      # an older split (helen_v01) stays as it is
        if older:
            ok = se.get("c_lost") == 0 and se.get("c_gained") == 0
        else:
            ok = bool(se and se["c_lost"] == 0 and se["off_rule"] <= differ)
        add(f"terr_{tag}_edit_keeps_skin", ok,
            {k: se.get(k) for k in ("c_prims", "c_lost", "c_gained", "off_rule", "regions", "s")},
            f"a Width edit of baked lock c: it loses no prim, off rule <= {differ} (an older split: nothing changes)",
            "a baked lock keeps its old skin through an edit", ev)
        if older:
            ok = sz.get("c_lost") == 0 and sz.get("c_gained") == 0
        else:
            ok = bool(sz and sz["c_outside_root_area"] == 0 and sz["c_prims"][1] < sz["c_prims"][0]
                      and sz["off_rule"] <= differ)
        add(f"terr_{tag}_spread_zero_trims", ok,
            {k: sz.get(k) for k in ("c_prims", "c_lost", "c_gained", "c_outside_root_area", "off_rule", "regions",
                                    "s")},
            f"Root spread 0 on c: every prim it holds is in its root area, fewer prims, off rule <= {differ}"
            " (an older split: nothing changes)", "Root spread trims a baked lock's old skin", ev)
        add(f"terr_{tag}_undo_back", bool(v["undo_vs_baked"]["out0_same"] and v["undo_vs_baked"]["out1_same"]
                                          and v["undo_vs_baked"]["owner_sets_differ"] == 0 and not v.get("errors")),
            v["undo_vs_baked"], "6 undos: outputs and owners as baked", "", ev)
        # roots laid on the oval (t154 fx1, lead 077 2026-12-08): whorl roots stayed on a disc round the whorl pushed
        # onto the lock's region (Helen hair_bang_08 un-baked: 27 roots outside its oval, 15 pairs at one place)
        ov = v.get("oval_roots") or {}
        add(f"terr_{tag}_oval_roots_even", bool(ov.get("oval_locks") and ov.get("close_pairs") == 0
                                                and ov.get("outside") == 0
                                                and not v.get("errors_after_oval")),
            ov, "on the rule, every lock Spread 0, at the scene's Root pull: 0 root pairs closer than 0.02 cm, 0 roots "
                "outside their oval", "whorl roots too; helen_v01 Root pull 0.85", ev)
        el = v.get("edge_lock") or {}
        add(f"terr_{tag}_edge_lock", bool(el and el["close_pairs"] == 0 and el["outside"] == 0
                                          and el["skin_in_oval_cm2"] < 0.9 * el["oval_cm2"]
                                          and abs(el["strands"] - el["expected"]) <= max(3.0, 0.1 * el["expected"])),
            el, "a lock drawn at the scalp's front edge: 0 pairs < 0.02 cm, 0 outside, strands = density x the scalp "
                "inside its oval (+-10 %, at least 3)", "its oval hangs past the edge", ev)
        ex = v.get("exclusive") or {}
        add(f"terr_{tag}_exclusive_no_leak", bool(ex and ex["A_in_B_share"] > 0 and ex["A_in_B_exclusive"] == 0
                                                  and ex["close_pairs"] == 0),
            ex, "B Exclusive: 0 roots of A inside B's oval (some while both Share), 0 close pairs",
            "t154 W4: 9 of A's roots stayed in B's area", ev)
        if ex:
            n_a, want = ex["A_strands"][1], ex["A_expected"]
            ok = ex["A_outside"] == 0 and (want < 3 and n_a <= 3 or (n_a >= 0.9 * want and (ex["A_whorl"]
                                                                                           or n_a <= 1.1 * want)))
        else:
            ok = False
        add(f"terr_{tag}_exclusive_keeps_free", ok,
            {k: ex.get(k) for k in ("A", "B", "A_strands", "A_free_cm2", "A_density", "A_expected", "A_whorl",
                                    "A_outside")},
            "A keeps density x its oval's skin outside B's oval (+-10 %; a whorl lock at least that), 0 outside",
            "t154 fx2: A had 0 strands when B took every prim of it", ev)


# t163 (the user's test, 2026-12-09: "with Mesh display on, it still cooks something"): every lock drawn as its mesh, an
# edit cooks no node of the hair branch (display_fast read the packed hair whatever the display)
def step_mesh_display():
    r = run([job(f"mesh_display_{tag}", "accept_mesh_display.py", SUITE, sc(scene))
             for tag, scene in (("helen", "helen_edited.hiplc"), ("goat", "goat_try.hiplc"))], JOBS)
    for tag in ("helen", "goat"):
        v, ev = r[f"mesh_display_{tag}"], f"mesh_display_{tag}.json"
        if v.get("error") or not v.get("done"):
            add(f"mesh_display_{tag}_ran", False, (v.get("error") or "not done")[-1500:], evidence=ev)
            continue
        e = v["edits"]
        add(f"mesh_display_{tag}_no_strand_cook",
            bool(v["strand_nodes"]) and all(not x["strand_cooked"] for x in e.values())
            and all(x["made_mesh_cooked"] > 0 for x in e.values() if x["shape"]) and v["hair_back"]["prims"] > 0,
            {"edits": e, "strand_nodes": v["strand_nodes"], "hair_back": v["hair_back"]},
            "Mesh display: a handle, Width, density, Exclusive and a lock picked cook no node of the hair branch "
            "(packed hair, lock_keys, PREVIEW, the per-lock loop); the made mesh follows the shape edits; Hair display "
            "draws the hair again",
            "the user: Mesh display still cooked the hair branch on every edit (lock_keys, PREVIEW, hair_packed)", ev)


NOT_HERE = {
    "i8_gui_real_input": ("B3", "the panel's GUI steps with real input at UI 1.0 and 1.5 on the secondary monitor: "
                                "B3's GUI pass, 32 of 32 (plan block 'B3 panel: real-input GUI pass'); a GUI run needs "
                                "the lead's yes"),
}

try:
    for step, fn in (("eq", step_eq), ("persist", step_persist), ("check", step_check), ("opts", step_opts),
                     ("fx", step_fx), ("crumb", step_crumb),
                     ("scalp_only", step_scalp_only), ("territory", step_territory),
                     ("mesh_display", step_mesh_display)):
        if want(step):
            C.log("step", step)
            C.run(f"step_{step}", fn)
    for item, (owner, what) in NOT_HERE.items():
        C.add(item, True, "not_here", None, note=f"{owner}: {what}")
        C.items[-1]["pass"] = "not_here"
finally:
    C.write(done=True)
print(json.dumps({"passed": all(i["pass"] is not False for i in C.items), "failed": [i["item"] for i in C.items
                                                                                     if i["pass"] is False],
                  "known": [i["item"] for i in C.items if i["pass"] is None], "checks": len(C.items)}, indent=1))
