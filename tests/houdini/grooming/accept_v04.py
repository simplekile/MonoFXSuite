"""Acceptance of MONO Grooming v0.4, the anim mesh and hair rig (docs/plans/grooming_v0_4.md, section 7). In v0.3's
shape (accept_v03.py). W7's scaffold: items 1 and 15 run (15 without its publish, W4's); items 2-14 are named and
report "not_here" until their wave lands.

    hython accept_v04.py <suite> <out_dir> --work <scenes dir> --eq-base <v0.3 suite> [--only i1,i8] [--jobs N]

<scenes dir> holds v0.3's sandbox scene copies (accept_v03.py's list). <v0.3 suite> is the v0.3 build the bytes are
held to: sandbox `tests/t119_w2b/det_base_ffeb23c` (it differs from v0.3's merge 630486b by the node icon only).
<out_dir> is a new folder: a publish never overwrites; a re-run into it resumes (runs whose JSON says done are kept).
--only takes item names i1..i15 ("eq" = i1).

Every scene runs in a process of its own (accept_v04_eq.py), single-threaded, its JSON beside accept.json. Hython's
exit code is not reliable: read accept.json ({item, pass, value, limit, evidence}; pass null = a KNOWN miss the user
accepted, counted neither way; "not_here" = a line whose wave has not landed). `v04_accepted` in accept.json is true
only for a whole run with no fail and no "not_here".

Definitions this script makes for item 1 (for the checker to judge):
  1. Output 1: v0.3's digest (P, GROOM_ATTRIBS, topology). Output 2: P, every attribute of every class, topology.
  2. The publish "byte for byte" is the content of both USDs: every prim's path and type, every authored attribute's
     name, type, interpolation and value, relationship targets, and the stage's up axis, unit and default prim. The
     publish's JSON records are left out (dates, paths, the schema number).
  3. Shot scenes: equal SHA-1s. Helen: v0.3's definition 1 against the base build (hairclump::2.0 is not run-stable
     single-threaded): each lock of each of 2 runs of this build equals that lock in one of 10 base runs, or, for a
     lock the base is known to vary on (VARY_LOCKS), differs in its points only, by no more than the base's own
     largest run-to-run move. Output 2 and the mesh USD: equal to a base run's, for every lock.
  4. "Nothing measures, freezes or writes a rig on open": the stored groom_data right after opening holds no measured
     lock and no rig record (W1a's contract: `locks[].measured` and `rig`, null until something sets them).
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
BASE_RUNS, NEW_RUNS = 10, 2                                  # definition 3
VARY_LOCKS = (13, 15, 17, 20, 44, 47, 51, 52, 53, 59)        # locks v0.3's accept found varying run to run
ULP_CM = 2 * float(np.spacing(np.float32(2.0))) * 100        # 2 float32 steps at 2 m

# item 1's scenes: v0.3's --eq-base list (accept_v03.py SHOTS / HELENS); the shots' frame 30 publishes nothing new
SHOTS = [("sh020_rest", "sh020_t79.hiplc", (), True), ("sh025_rest", "sh025_t79.hiplc", (), True),
         ("sh020_f30", "sh020_t79.hiplc", ("--frame", "30"), False),
         ("sh025_f30", "sh025_t79.hiplc", ("--frame", "30"), False)]
HELENS = [("helen_fresh", "helen_v01.hiplc", ("--fresh",)), ("helen_edited", "helen_edited.hiplc", ()),
          ("helen_v01_as_saved", "helen_v01.hiplc", ()), ("t97_p1_edited", "t97_p1_edited.hiplc", ()),
          ("t98_p1_edited", "t98_p1_edited.hiplc", ()), ("t98_q1_edited", "t98_q1_edited.hiplc", ()),
          ("t98_h1_counts", "t98_h1_counts.hiplc", ())]

# A miss becomes KNOWN only when the user accepts it, written in the plan with the date and the reason (section 9).
# {item: {"band": (low, high), "why": "..."}}; outside its band a KNOWN item fails again. None in v0.4 yet.
KNOWN: dict = {}

# ---------------------------------------------------------------------------------------------------------------------
# items 2-15: {check: (wave, its number from plan section 7, what)}. Never loosened; a wave replaces its rows with
# steps that measure them (add to STEPS, remove from here).
# ---------------------------------------------------------------------------------------------------------------------
NOT_HERE = {
    "i2_measured_width_depth": ("W1", {"off_share": 0.02},
                                "after Measure on Helen: stored width / depth at each station within 2 % of the card's"),
    "i2_input1_unwired": ("W1", "byte-equal", "output 1 with input 1 unwired as wired"),
    "i2_outside_made_mesh": ("W1", {"over_mm": 2, "median": 0.0018, "worst": 0.033, "locks_over_1pct": 11},
                             "hair outside its made mesh past the root fan, no worse than today's oval"),
    "i2_grooming_check": ("W1", "today's limits unchanged", "grooming-check on the converted groom"),
    "i3_centreline_p95": ("W1", {"under_cm": 0.2},
                          "converted against unconverted, per lock root-to-tip centreline p95 (proposed: W1 measures "
                          "it before the limit is written; the lead brings a miss to the user)"),
    "i4_topology_after_edits": ("W2", "point count, order hash of (lock_id, ring, side) and groom_id UVs identical",
                                "after handle move, insert / delete, ramps, Section edit, every effect add / edit / "
                                "remove, Influence, density layer, rename, regroup, Update regions, save and reopen"),
    "i4_second_process": ("W2", "identical", "the rig mesh built in a second process"),
    "i4_new_and_deleted_lock": ("W2", "appends a tube and a slot; leaves its slot empty", "slots are never reused"),
    "i5_names_and_counts_frozen": ("W3", "equal to the first publish's",
                                   "three publishes with a rename, a lock lengthened 50 %, one added, one deleted"),
    "i5_joints_on_the_guide": ("W3", {"within_cm": 0.01}, "joints on the edited guide at equal arc length"),
    "i5_end_and_group_bones": ("W3", {"end_joints_in_blender": 0, "group_bones_a_group": 1},
                               "end joints in USD and FBX, none in Blender after import; one group bone a group"),
    "i5_sides_of_helen": ("W3", {"locks": 61}, "left / right / centre equal to a hand-made list"),
    "i5_rename_bones": ("W3", "only through its command, listed in the record", "Rename bones"),
    "i6_names": ("W4", {"share": 1.0}, "bone names after the round trip"),
    "i6_weights": ("W4", {"max_diff": 1e-4}, "skin weights"),
    "i6_rest_points": ("W4", {"within_cm": 0.001}, "rest points"),
    "i6_posed": ("W4", {"within_cm": 0.01, "deg": 30},
                 "c_hair_root.x and one control at 30 deg, Houdini against Blender"),
    "i6_usdchecker": ("W4", "clean", "usdchecker on the rig USD"),
    "i6_failed_publish_leaves_no_file": ("W4", {"files_left": 0}, "StagedFiles' t54 cases for the three new files"),
    "i7_points_matched": ("W5", {"share": 1.0}, "S-ORDER's cases that keep groom_id (rename, join, separate, re-sort)"),
    "i7_breaks_reported": ("W5", "that lock only, at rest", "point count, re-unwrap, copied cell"),
    "i7_other_locks": ("W5", "byte-equal to the clean run", "the locks a breaking case does not touch"),
    "i7_silent_wrong": ("W5", {"matches": 0}, "no silent wrong match"),
    "i8_roots_lock_frames_over_0p1cm": ("W5", {"p95_cm": 0.1, "lock_frames": 0},
                                        "sh020 and sh025, transfer and Blender anim, every frame input 4 is good "
                                        "(today 74 / 69)"),
    "i8_roots_worst_single_root": ("W5", {"under_cm": 0.02},
                                   "the single worst root, any lock, any frame (lead's reading, today 1.40)"),
    "i9_stretch_first_35": ("W5", {"x_rest": 1.45, "share": 0.35},
                            "every strand's max, the lock p95 beside it (lead's reading)"),
    "i9_joint_turn_root_half_sh025": ("W5", {"deg": 30.0}, "s6's joint turn over rest, sh025"),
    "i9_frame_step_every_frame": ("W5", {"x_tube": 1.4}, "s6's rule on every consecutive pair, not windows"),
    "i9_folds": ("W5", 0, "s6's fold rule"),
    "i10_follows_its_tube": ("W5", {"diff_cm": 0.1, "every": 20},
                             "t56 against the animated rig mesh, p95, frame minus rest, sh020 / sh025"),
    "i10_sh025_curl": ("W5", {"diff_cm": 0.1}, "the same on the sh025 Curl case (t113 blocker 2)"),
    "i11_shot_frame": ("W5", {"max_s": 1.1, "target_s": 1.0}, "a shot frame of output 1 on Helen"),
    "i11_match": ("W5", {"max_s": 0.5}, "once per input change"),
    "i11_cache_flow": ("W5", {"within_share": 0.10}, "disk and time as S-SHOT measured them"),
    "i12_sim_lock_follows_guide": ("W6", {"p95_cm": 0.1}, "centreline against the simmed guide"),
    "i12_other_locks": ("W6", "byte-equal to the run without the mark", "locks not marked Houdini sim"),
    "i13_undo_steps": ("W3", {"edit": 1, "view": 0},
                       "Bones toggle, hover names, pre-publish strip, Measured, Measure again, Rename bones, Motion "
                       "(also W1 / W6; on 076's A5)"),
    "i13_real_input": ("W8", {"ui_scales": [1.0, 1.5]}, "real input on the secondary monitor (needs the user's yes)"),
    "i13_grabs_and_contrast": ("W3", {"widths_px": [400, 760, 1100]}, "grabs and the contrast pairs"),
    "i14_control_still_head": ("W5", {"within_cm": 0.001},
                               "the transfer anim of a still head gives the rest groom"),
    "i14_faults_fail": ("W5", {"cases": ["tube moved 1 cm", "root zone off", "wrong match"]},
                        "each fault run fails grooming-check (metrics' synthetic cases: test_grooming_check_shot.py)"),
    "i15_publish": ("W4", "the groom and the rig's three files", "Publish of a groom with no hair mesh"),
}
I15_SCENE = "helen_edited.hiplc"         # item 15 reads its scalp and, later, its hair mesh (never changed)


# ---------------------------------------------------------------------------------------------------------------------
# judging (no Houdini: tests/test_grooming_accept_v04.py)
# ---------------------------------------------------------------------------------------------------------------------
def grade(item, ok, value, known=None):
    """True / False, or None when the miss is a KNOWN one whose value still lies in its band."""
    k = (KNOWN if known is None else known).get(item)
    if not ok and k and value is not None and k["band"][0] <= value <= k["band"][1]:
        return None
    return bool(ok)


def opened_actions(data_text):
    """What a v0.4 action left in the stored groom_data; [] on a scene that was only opened."""
    if not data_text.strip():
        return []
    try:
        data = json.loads(data_text)
    except ValueError:
        return ["groom_data is not JSON"]
    out = [f"lock {lk.get('id')} measured" for lk in data.get("locks", []) if lk.get("measured")]
    return out + (["rig record `rig`"] if data.get("rig") is not None else [])


def _published(run):
    return bool(run.get("publish", {}).get("ok"))


def compare_exact(base, new):
    """Definition 3's shot rule: {what: equal}; anything that did not run is not equal."""
    ran = bool(base.get("done") and new.get("done"))
    pub = ran and _published(base) and _published(new)

    def same(get):
        return ran and get(base) is not None and get(base) == get(new)
    return {"output1": same(lambda r: r.get("sha1")),
            "output2": same(lambda r: (r.get("out2") or {}).get("sha1")),
            "publish_groom": bool(pub and base["publish"]["groom"] == new["publish"]["groom"]),
            "publish_mesh": bool(pub and (base["publish"].get("mesh") or {}).get("sha1")
                                 and base["publish"]["mesh"] == new["publish"].get("mesh"))}


def pooled_spread(groups):
    """{lock id: cm} the base build's own largest run-to-run point move of each varying lock, pooled over the runs of
    every Helen scene (`groups`: one list of runs a scene; points in metres)."""
    spread = {}
    for runs in groups:
        for k in VARY_LOCKS:
            arr = [r["points"][str(k)] for r in runs if str(k) in r.get("points", {})]
            for i, a in enumerate(arr):
                for b in arr[i + 1:]:
                    if a.shape == b.shape:
                        spread[k] = max(spread.get(k, 0.0), float(np.abs(a.astype(np.float64) - b).max()) * 100)
    return spread


def compare_states(bases, news, spread):
    """Definition 3's Helen rule over the runs of one scene."""
    ran = bool(bases) and bool(news) and all(r.get("done") and _published(r) for r in bases + news)
    if not ran:
        return {"ran": False, "same_locks": False, "off": [], "within": {}, "output2": False, "publish_mesh": False}
    prims = lambda r: r["publish"]["groom"]["prims"]                                       # noqa: E731
    # output 1 and the groom publish: (name, {lock: sha}, {lock: the rest of it}, the points' key)
    parts = (("output1", lambda r: r["per_lock"], None, "points"),
             ("publish", lambda r: {k: p["sha"] for k, p in prims(r).items()},
              lambda r: {k: p["rest"] for k, p in prims(r).items()}, "pub_points"))
    off, within, same_locks = [], {}, True
    for name, shas, rests, pkey in parts:
        seen = {}
        for b in bases:
            for k, v in shas(b).items():
                seen.setdefault(k, set()).add(v)
        for n in news:
            same_locks = same_locks and set(shas(n)) == set(seen)
            for k, v in shas(n).items():
                if v in seen.get(k, ()):
                    continue
                label = f"{name} {k}"
                mine = n.get(pkey, {}).get(k)
                rest_ok = rests is None or rests(n)[k] in {rests(b).get(k) for b in bases}
                if int(k) in VARY_LOCKS and mine is not None and rest_ok:
                    moves = [float(np.abs(b[pkey][k].astype(np.float64) - mine).max()) * 100 for b in bases
                             if k in b.get(pkey, {}) and b[pkey][k].shape == mine.shape]
                    limit = spread.get(int(k), 0.0) + ULP_CM
                    if moves:
                        within[label] = {"move_cm": round(min(moves), 6), "limit_cm": round(limit, 6)}
                        if min(moves) <= limit:
                            continue
                off.append(label)
    stage = lambda r: r["publish"]["groom"].get("stage")                                   # noqa: E731
    return {"ran": True, "same_locks": same_locks and all(stage(n) == stage(bases[0]) for n in news),
            "off": sorted(set(off)), "within": within,
            "output2": all(n["out2"]["sha1"] in {b["out2"]["sha1"] for b in bases} for n in news),
            "publish_mesh": all(n["publish"]["mesh"] in [b["publish"]["mesh"] for b in bases] for n in news)}


def judge_i15(build: dict, opened: list[dict], wire: dict, no_mesh_text: str, tube_points: int) -> list[tuple]:
    """Item 15's rows from accept_v04_i15.py's runs: (item, ok, value, limit). `opened`: the saved scene opened again
    in two processes; `wire`: opened, hair mesh wired, Detect."""
    rows = []
    runs = [("build " + k, build.get(k) or {}) for k in ("empty", "drawn")] + \
        [(f"open {i + 1}", o.get("opened") or {}) for i, o in enumerate(opened)] + [("wired", wire.get("wired") or {})]
    bad = {name: {"errors": r.get("errors"), "warnings": r.get("warnings")} for name, r in runs
           if r.get("errors") or r.get("warnings") or not r}
    raised = [x.get("raised") for x in [build, wire, *opened] if x.get("raised")]
    rows.append(("i15_cooks_clean", not bad and not raised, {"runs": bad, "raised": raised},
                 "no node error, no warning (new node, drawn locks, reopened, mesh wired)"))
    de, dd = build.get("detect_empty") or {}, build.get("detect_drawn") or {}
    drawn = (build.get("drawn") or {}).get("locks") or []
    ok = (de.get("no_mesh") is True and de.get("locks") == [] and dd.get("no_mesh") is True
          and dd.get("locks") == drawn and dd.get("outputs_same") is True
          and de.get("status") == [no_mesh_text] and dd.get("status") == [no_mesh_text])
    rows.append(("i15_detect_without_mesh", ok, {"empty": de, "drawn": dd},
                 "makes nothing, changes nothing, says so; never raises"))
    d = build.get("drawn") or {}
    outs = d.get("outputs") or {}
    n = len(drawn)
    ok = (n > 0 and all((outs.get(str(i)) or {}).get("points", 0) > 0 for i in range(4))
          and (outs.get("3") or {}).get("points") == n * tube_points and len(d.get("rig") or {}) == n
          and (d.get("skeleton") or {}).get("points", 0) > 0)
    rows.append(("i15_outputs_hold_drawn", ok, {"locks": n, "outputs": outs, "rig": len(d.get("rig") or {}),
                                                "skeleton_points": (d.get("skeleton") or {}).get("points")},
                 "outputs 0-3 hold the drawn locks, one tube a lock, a skeleton"))
    want = {k: (outs.get(k) or {}).get("sha1") for k in ("1", "2", "3")}
    got = [{k: ((o.get("opened") or {}).get("outputs") or {}).get(k, {}).get("sha1") for k in want} for o in opened]
    ok = len(got) >= 2 and all(g == want for g in got) and all(
        (o.get("opened") or {}).get("rig") == d.get("rig") and (o.get("opened") or {}).get("skeleton") == d.get("skeleton")
        for o in opened)
    rows.append(("i15_same_after_reopen", ok, {"saved": want, "reopened": got},
                 "outputs 1-3 SHA-1, rig and skeleton equal after save / reopen, in a second process"))
    w = wire.get("wired") or {}
    ok = (w.get("no_mesh") is False and w.get("mesh_locks", 0) > 0 and w.get("drawn_kept") is True
          and bool(w.get("drawn_rig_kept")) and all(w["drawn_rig_kept"].values())
          and w.get("skeleton_names_kept") == [])
    rows.append(("i15_mesh_later_keeps_drawn", ok, {k: w.get(k) for k in ("counts", "mesh_locks", "drawn_kept",
                                                                          "drawn_rig_kept", "skeleton_names_kept",
                                                                          "new_slots")},
                 "Detect adds the mesh's locks; drawn ids, slots and bone names unchanged"))
    return rows


def not_here_rows(steps):
    return [{"item": name, "pass": "not_here", "value": "not_here", "limit": limit, "evidence": "plan section 7",
             "note": f"{wave}: {what}"}
            for name, (wave, limit, what) in NOT_HERE.items() if name.split("_")[0] in steps]


def summary(items, only=()):
    failed = [i["item"] for i in items if i["pass"] is False]
    not_here = [i["item"] for i in items if i["pass"] == "not_here"]
    return {"checks": len(items), "passed_checks": sum(1 for i in items if i["pass"] is True), "failed": failed,
            "known": [i["item"] for i in items if i["pass"] is None], "not_here": not_here,
            "v04_accepted": bool(items) and not failed and not not_here and not only}


# ---------------------------------------------------------------------------------------------------------------------
# the run (hython)
# ---------------------------------------------------------------------------------------------------------------------
def _arg(argv, name, default=""):
    return argv[argv.index(name) + 1].replace("\\", "/") if name in argv else default


class Run:
    def __init__(self, argv):
        self.suite, self.out = (a.replace("\\", "/") for a in argv[1:3])
        self.work, self.eq_base = _arg(argv, "--work"), _arg(argv, "--eq-base")
        self.only = ["i1" if x == "eq" else x for x in _arg(argv, "--only").split(",") if x]
        self.jobs = int(_arg(argv, "--jobs", "3"))
        os.makedirs(self.out, exist_ok=True)
        sys.path.insert(0, self.suite)
        sys.path.insert(0, HERE)
        import hou
        import accept_lib as lib
        self.hython = os.path.join(hou.expandString("$HFS"), "bin",
                                   "hython.exe" if os.name == "nt" else "hython").replace("\\", "/")
        self.prefs = f"{self.out}/houdini22.0"
        os.makedirs(self.prefs, exist_ok=True)
        try:
            commit = subprocess.run(["git", "-C", self.suite, "rev-parse", "--short", "HEAD"], capture_output=True,
                                    text=True, timeout=30).stdout.strip() or "?"
        except Exception:
            commit = "?"
        self.checks = lib.Checks(self.out, meta={"suite": self.suite, "commit": commit, "work": self.work,
                                                 "eq_base": self.eq_base, "argv": argv[1:],
                                                 "started": time.strftime("%Y-%m-%d %H:%M:%S")})

    def add(self, item, ok, value=None, limit=None, note="", evidence="", number=None):
        self.checks.add(item, grade(item, ok, number), value, limit, evidence=evidence or "accept.json", note=note)

    def job(self, tag, suite, scene, args):
        out = f"{self.out}/{tag}.json"
        argv = [self.hython, f"{HERE}/accept_v04_eq.py", suite, f"{self.work}/{scene}", out, *args]
        env = dict(os.environ, HOUDINI_USER_PREF_DIR=self.prefs, PYTHONDONTWRITEBYTECODE="1", HOUDINI_MAXTHREADS="1",
                   PYTHONPATH=os.pathsep.join([suite, suite + "/packages/monofx_pipeline_common/src"]))
        return tag, argv, env, out

    def _one(self, job):
        tag, argv, env, out = job

        def read():
            r = json.load(open(out, encoding="utf-8"))
            if os.path.isfile(out[:-5] + ".npz"):
                z = np.load(out[:-5] + ".npz")
                r["points"] = {k[1:]: z[k] for k in z.files if k.startswith("P")}
                r["pub_points"] = {k[1:]: z[k] for k in z.files if k.startswith("Q")}
            return r
        if os.path.isfile(out):
            try:
                r = read()
                if r.get("done"):
                    return tag, r
            except (OSError, ValueError):
                pass
        t = time.perf_counter()
        with open(f"{self.out}/{tag}.out", "w", encoding="utf-8") as fh:
            subprocess.run(argv, env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=7200)
        self.checks.log("ran", tag, round(time.perf_counter() - t, 1), "s")
        try:
            return tag, read()
        except (OSError, ValueError):
            return tag, {"error": f"no JSON from {tag}: see {tag}.out"}

    def step_i1(self):
        """Item 1: v0.3 scenes open the same: output 1, output 2 and the publish, before any v0.4 action."""
        missing = [p for p in (self.work, f"{self.eq_base}/otls/mono_grooming.hdalc") if not os.path.exists(p)]
        if not self.work or not self.eq_base or missing:
            self.add("i1_inputs", False, missing or "--work / --eq-base not given", "both there")
            return
        locks = ("--save-locks", ",".join(str(k) for k in VARY_LOCKS))

        def job(tag, which, suite, scene, args, publish):
            extra = ("--publish", f"{self.out}/pub/{tag}_{which}") if publish else ()
            return self.job(f"eq_{tag}_{which}", suite, scene, (*args, *extra))
        jobs = []
        for tag, scene, args, publish in SHOTS:
            jobs += [job(tag, "base", self.eq_base, scene, args, publish),
                     job(tag, "new", self.suite, scene, args, publish)]
        for tag, scene, args in HELENS:
            jobs += [job(tag, f"base{i}", self.eq_base, scene, (*args, *locks), True)
                     for i in range(1, BASE_RUNS + 1)]
            jobs += [job(tag, f"new{i}", self.suite, scene, (*args, *locks), True) for i in range(1, NEW_RUNS + 1)]
        with cf.ThreadPoolExecutor(self.jobs) as ex:
            r = dict(ex.map(self._one, jobs))

        def opens(tag, news):
            bad = [{"errors": n.get("errors") or n.get("error"), "on_open": n.get("on_open")} for n in news
                   if not n.get("done") or n.get("errors") or n.get("on_open")]
            self.add(f"i1_opens_clean_{tag}", not bad, bad, "no node error; nothing measured or rigged on open",
                     "this build", f"eq_{tag}_new*.json")

        def sha(run, *path):
            for key in path:
                run = (run or {}).get(key)
            return run
        for tag, _scene, _args, publish in SHOTS:
            b, n = r[f"eq_{tag}_base"], r[f"eq_{tag}_new"]
            same = compare_exact(b, n)
            for what in ("output1", "output2"):
                path = ("sha1",) if what == "output1" else ("out2", "sha1")
                self.add(f"i1_{what}_{tag}", same[what], {"base": sha(b, *path), "new": sha(n, *path)}, "same SHA-1",
                         "single-threaded, --eq-base against this build", f"eq_{tag}_*.json")
            if publish:
                self.add(f"i1_publish_{tag}", same["publish_groom"] and same["publish_mesh"],
                         {"groom": same["publish_groom"], "mesh": same["publish_mesh"],
                          "messages": [sha(b, "publish", "message"), sha(n, "publish", "message")]},
                         "both USDs' content equal (definition 2)", evidence=f"eq_{tag}_*.json, pub/")
            opens(tag, [n])
        groups = {tag: ([r[f"eq_{tag}_base{i}"] for i in range(1, BASE_RUNS + 1)],
                        [r[f"eq_{tag}_new{i}"] for i in range(1, NEW_RUNS + 1)]) for tag, _s, _a in HELENS}
        spread = pooled_spread([bases for bases, _n in groups.values()])
        self.checks.meta["base_spread_cm_by_lock"] = {str(k): round(v, 6) for k, v in sorted(spread.items())}
        for tag, (bases, news) in groups.items():
            got = compare_states(bases, news, spread)
            errors = [str(x.get("error"))[-300:] for x in bases + news if not x.get("done")]
            for what, part in (("output1", "output1 "), ("publish", "publish ")):
                off = [x for x in got["off"] if x.startswith(part)]
                ok = got["ran"] and got["same_locks"] and not off and (what != "publish" or got["publish_mesh"])
                self.add(f"i1_{what}_{tag}", ok,
                         {"locks_failing": off, "within_base_spread": {k: v for k, v in got["within"].items()
                                                                      if k.startswith(part)},
                          "same_locks": got["same_locks"], "mesh_usd": got["publish_mesh"], "errors": errors},
                         "every lock a base state, or a known-varying lock within the base's spread (definition 3)",
                         f"{BASE_RUNS} base runs, {NEW_RUNS} runs of this build", f"eq_{tag}_*.json")
            self.add(f"i1_output2_{tag}", got["output2"],
                     {"base": sorted({sha(b, "out2", "sha1") or "?" for b in bases}),
                      "new": sorted({sha(n, "out2", "sha1") or "?" for n in news})}, "a base run's SHA-1",
                     evidence=f"eq_{tag}_*.json")
            opens(tag, news)

    def step_i15(self):
        """Item 15: a groom with no hair mesh (accept_v04_i15.py: build, then two reopenings and the wiring)."""
        scene = f"{self.work}/{I15_SCENE}"
        if not os.path.isfile(scene):
            self.add("i15_inputs", False, scene, "--work holds " + I15_SCENE)
            return
        from tools.fx.grooming import config
        saved = f"{self.out}/i15_saved.hiplc"

        def job(tag, src, *args):
            out = f"{self.out}/{tag}.json"
            argv = [self.hython, f"{HERE}/accept_v04_i15.py", self.suite, src, out, *args]
            env = dict(os.environ, HOUDINI_USER_PREF_DIR=self.prefs, PYTHONDONTWRITEBYTECODE="1",
                       HOUDINI_MAXTHREADS="1", PYTHONPATH=os.pathsep.join(
                           [self.suite, self.suite + "/packages/monofx_pipeline_common/src"]))
            return tag, argv, env, out

        def run_one(j):
            tag, argv, env, out = j
            with open(f"{self.out}/{tag}.out", "w", encoding="utf-8") as fh:
                subprocess.run(argv, env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=7200)
            try:
                return json.load(open(out, encoding="utf-8"))
            except (OSError, ValueError):
                return {"raised": f"no JSON from {tag}: see {tag}.out"}
        build = run_one(job("i15_build", scene, "build", saved))
        with cf.ThreadPoolExecutor(3) as ex:
            opened = list(ex.map(run_one, [job(f"i15_open{i}", saved, "sha") for i in (1, 2)]
                                 + [job("i15_wire", saved, "wire")]))
        tube = config.RIG_RINGS * config.RIG_SIDES + 2
        for item, ok, value, limit in judge_i15(build, opened[:2], opened[2], config.DETECT_NO_MESH, tube):
            self.add(item, ok, value, limit, evidence="i15_*.json")

    def run(self):
        steps = {"i1": self.step_i1, "i15": self.step_i15}
        wanted = self.only or ["i%d" % k for k in range(1, 16)]
        try:
            for name in wanted:
                if name in steps:
                    self.checks.log("step", name)
                    self.checks.run(f"{name}_ran", steps[name])
            for row in not_here_rows(wanted):
                self.checks.add(row["item"], True, row["value"], row["limit"], evidence=row["evidence"],
                                note=row["note"])
                self.checks.items[-1]["pass"] = "not_here"
            unknown = [x for x in wanted if x not in steps and not not_here_rows([x])]
            if unknown:
                self.add("only_names", False, unknown, "i1..i15")
        finally:
            self.checks.meta.update(summary(self.checks.items, self.only))
            self.checks.write(done=True)
        print(json.dumps(summary(self.checks.items, self.only), indent=1))


if __name__ == "__main__":
    Run(sys.argv).run()
