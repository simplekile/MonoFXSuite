"""Acceptance of MONO Grooming v0.4, the anim mesh and hair rig (docs/plans/grooming_v0_4.md, section 7). In v0.3's
shape (accept_v03.py). Items 1, 4, 5, 6 and 15 run (15: the publish part), W5's shot items 8-11 and 14's control,
W6's item 12 (accept_v04_sim.py, --sim-base), item 16. What no step measures is a BY_HAND row (the verdict rule below).

    hython accept_v04.py <suite> <out_dir> --work <scenes dir> --eq-base <v0.3 suite> [--only i1,i8] [--jobs N]
                         [--blender <blender.exe>] [--sides <hand-made sides .json>] [--anims <dir>]
                         [--shot-work <dir>] [--sim-base <main suite>]

<scenes dir> holds v0.3's sandbox scene copies (accept_v03.py's list). <v0.3 suite> is the v0.3 build the bytes are
held to: sandbox `tests/t119_w2b/det_base_fe09afe3`.
<out_dir> is a new folder: a publish never overwrites; a re-run into it resumes (runs whose JSON says done are kept).
--only takes item names i1..i16 ("eq" = i1). <dir> (--anims) holds W2's clean rig mesh anims, `<shot>/rig_mesh.$F4.bgeo.sc`
(sandbox `tests/t136_clean_anim/out`): items 8-11 and 14's control run each shot of SHOT_RUNS once (accept_v04_shot.py)
on its scene in --shot-work (default --work): copies of t134_s_anim's `<shot>_s_anim.hiplc`, the anims' own grooms.
Item 12 (W6) runs SIM_RUN's shot eight times (accept_v04_sim.py): --sim-base (a build without W6, main's) three times,
this build with the sim locks marked (no sim wired, the hook passed through, a bent guide, a tiny Vellum sim), then
the bent guide again alone, every third frame, for the frame cook.
Item 16 (Motion "Modelled mesh" per lock, 2026-12-14) runs accept_v04_modelled.py on each SHOT_RUNS shot: --sim-base
(main's build) twice on the rig mesh + cards input and twice on the cards alone, this build three ways (all rig mesh,
cards with the back locks on Modelled mesh, the back locks on Modelled mesh on the mixed input), at most two at a time;
then, alone, the frame cook of the last on frames MM_TIME_FRAMES against item 11's limit.

Item 4 runs accept_v04_topology.py twice (edits, save and reopen, add / delete; then the saved scene in a new process).

Verdict (the user, 2026-12-14). A row is one of: PASS, FAIL, KNOWN, or BY_HAND: a line of plan section 7 that this
script does not measure (it needs the GUI, the user's look, or a test made outside it). Items 2 and 3 moved to v0.3.x
and are not v0.4's gate (MOVED). `v04_accepted` is true for a whole run (no --only) in which no script check fails; it
says nothing about the BY_HAND rows, which `verdict` and `by_hand` in accept.json list beside it: "script items all
pass; N rows graded by hand, ...". A BY_HAND row is never logged as PASS. A wave that scripts one adds its step to
`Run` and takes the row out of BY_HAND.

Every scene runs in a process of its own (accept_v04_eq.py), single-threaded, its JSON beside accept.json. Hython's
exit code is not reliable: read accept.json ({item, pass, value, limit, evidence}; pass null = a KNOWN miss the user
accepted, counted neither way; "by_hand" as above).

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
import statistics
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
BASE_RUNS, NEW_RUNS = 10, 2                                  # definition 3
VARY_LOCKS = (13, 15, 17, 20, 44, 47, 51, 52, 53, 59)        # locks v0.3's accept found varying run to run
ULP_CM = 2 * float(np.spacing(np.float32(2.0))) * 100        # 2 float32 steps at 2 m

# items 8-11 and 14's control (W5): the clean anims of W2's rig mesh (sandbox t136_clean_anim/out/<shot>) on the scenes
# they were made from (t134_s_anim/out/<shot>/<shot>_s_anim.hiplc, copies in --shot-work): the anim's rest frame is
# that groom's output 3 within 0.002 cm. Item 1's t79 copies hold another groom (95,467 strands, not 99,927): its
# output 3 is up to 11.6 cm off the anim's rest shape, which every frame then carries. accept_v04_shot.py, a process each
SHOT_RUNS = (("sh025", "sh025_s_anim.hiplc"), ("sh020", "sh020_s_anim.hiplc"))
# qc_metrics.judge_shot's checks -> plan section 7's items (a shot each; the joint line is graded on sh025 only)
SHOT_ITEMS = {"shot_roots_lock_frames_over": "i8_roots_lock_frames_over_0p1cm",
              "shot_roots_worst_cm": "i8_roots_worst_single_root", "shot_stretch_first_worst": "i9_stretch_first_35",
              "shot_joint_turn_worst_deg": "i9_joint_turn_root_half", "shot_frame_step_worst": "i9_frame_step_every_frame",
              "shot_folds": "i9_folds", "shot_unpaired_strands": "i9_unpaired_strands"}
FRAME_MAX_S, MATCH_MAX_S, CONTROL_CM = 1.1, 0.5, 0.001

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
# What plan section 7 asks and no step measures: {row: (limit, what, how it is graded)}. Never loosened; a step that
# measures a row takes it out. "how" says what to do by hand, not a result: nothing here is graded.
# ---------------------------------------------------------------------------------------------------------------------
BY_HAND = {
    "i7_points_matched": ({"share": 1.0}, "S-ORDER's cases that keep groom_id (rename, join, separate, re-sort)",
                          "outside the script: the S-ORDER cases in Houdini (unit cases: test_grooming_shot.py)"),
    "i7_breaks_reported": ("that lock only, at rest", "point count, re-unwrap, copied cell",
                           "outside the script: as i7_points_matched"),
    "i7_other_locks": ("byte-equal to the clean run", "the locks a breaking case does not touch",
                       "outside the script: as i7_points_matched"),
    "i7_silent_wrong": ({"matches": 0}, "no silent wrong match", "outside the script: as i7_points_matched"),
    "i8_transfer_and_blender_anims": ({"p95_cm": 0.1, "lock_frames": 0},
                                      "items 8-10 on the transfer anim and the Blender anim (W4's round trip); the "
                                      "shot step runs the clean anims of W2's rig mesh only",
                                      "outside the script: needs a Blender anim of the published rig"),
    "i10_sh025_curl": ({"diff_cm": 0.1}, "item 10 on the sh025 Curl case (t113 blocker 2)",
                       "outside the script: needs the Curl shot's anim; the user's look"),
    "i11_cache_flow": ({"within_share": 0.10}, "disk and time as S-SHOT measured them",
                       "outside the script: a cache run on a shot"),
    "i13_undo_steps": ({"edit": 1, "view": 0},
                       "Bones toggle, hover names, pre-publish strip, Measured, Measure again, Rename bones, Motion",
                       "GUI"),
    "i13_real_input": ({"ui_scales": [1.0, 1.5]}, "real input on the secondary monitor", "GUI (needs the user's yes)"),
    "i13_grabs_and_contrast": ({"widths_px": [400, 760, 1100]}, "grabs and the contrast pairs",
                               "GUI and the user's look (contrast pairs: test_dcc_panel_design_scripts.py)"),
    "i14_faults_fail": ({"cases": ["tube moved 1 cm", "root zone off", "wrong match"]},
                        "each fault run fails grooming-check",
                        "outside the script: fault runs in Houdini (synthetic cases: test_grooming_check_shot.py)"),
    "i15_scene_without_mesh": ("as plan item 15",
                               "a new node without a hair mesh: no error, Detect's line, outputs, save / reopen / second "
                               "process, then wiring a mesh in (the script grades the publish part only)",
                               "outside the script: hython or GUI on a new node"),
}
MOVED = {"i2": "v0.3.x (Measured conversion, the user's split 2026-12-08: plan section 1)",
         "i3": "v0.3.x (the converted groom keeps the look: with item 2)"}

# item 4's steps (accept_v04_topology.py) that must leave the rig mesh's topology as the opened scene's
TOPOLOGY_EDITS = ("handle_move", "handle_insert", "handle_delete", "width_depth_twist", "section_edit",
                  *(f"effect_{what}_{kind}" for kind in ("clump", "curl", "kink", "frizz", "length", "bend")
                    for what in ("add", "edit", "remove")),
                  "influence", "density_layer", "rename", "regroup", "update_regions", "save_reopen")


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


def judge_topology(first, second):
    """Item 4 from accept_v04_topology.py's two JSONs: [(item, ok, value)] (no Houdini)."""
    steps = first.get("steps") or {}
    ran = bool(first.get("done")) and not first.get("errors")

    def good(name):
        s = steps.get(name) or {}
        return bool(s.get("topo")) and not s.get("errors") and not s.get("raised")
    ref = (steps.get("open") or {}).get("topo")
    moved = [n for n in TOPOLOGY_EDITS if not good(n) or steps[n]["topo"] != ref]
    idle = [n for n in TOPOLOGY_EDITS if n != "save_reopen" and good(n) and not steps[n].get("changed")]
    rows = [("i4_topology_after_edits", ran and good("open") and not moved and not idle,
             {"steps": len(TOPOLOGY_EDITS), "topology_differs_or_failed": moved, "changed_nothing": idle,
              "points": (steps.get("open") or {}).get("points")})]
    other = (second.get("steps") or {}).get("open") or {}
    rows.append(("i4_second_process", bool(second.get("done") and ref and other.get("topo") == ref
                                           and not other.get("errors")),
                 {"first": ref, "second": other.get("topo")}))

    order = ("save_reopen", "draw_a", "draw_b", "freeze_record", "drawn_ramps", "delete_a", "draw_c")
    if not (ran and all(good(n) for n in order)):
        return rows + [("i4_new_and_deleted_lock", False, {"missing": [n for n in order if not good(n)]})]
    cells = {n: {k: v[1] * 8 + v[0] for k, v in steps[n]["cells"].items()} for n in order}      # {lock: UV slot}
    bad, used = [], set(cells["save_reopen"].values())
    for before, after in (("save_reopen", "draw_a"), ("draw_a", "draw_b"), ("delete_a", "draw_c")):
        new = set(cells[after]) - set(cells[before])
        if len(new) != 1 or set(cells[before]) - set(cells[after]):
            bad.append(f"{after}: not one new lock")
            continue
        slot = cells[after][new.pop()]
        if slot <= max(used):
            bad.append(f"{after}: slot {slot} is not after {max(used)}")
        used.add(slot)
        if any(cells[after][k] != v for k, v in cells[before].items()):
            bad.append(f"{after}: another lock changed slot")
    gone = set(cells["drawn_ramps"]) - set(cells["delete_a"])
    if len(gone) != 1 or any(cells["drawn_ramps"].get(k) != v for k, v in cells["delete_a"].items()):
        bad.append("delete_a: not that lock only")
    if steps["drawn_ramps"]["topo"] != steps["freeze_record"]["topo"] or not steps["drawn_ramps"].get("changed"):
        bad.append("drawn_ramps: a drawn lock's Width / Depth ramp changed the topology, or nothing")
    rows.append(("i4_new_and_deleted_lock", not bad, {"misses": bad,
                                                      "last_slots": sorted(cells["draw_c"].values())[-4:]}))
    return rows


# items 5 and 6 (W4): the checks steps i5 / i6 make, with their limits (plan section 7, never loosened)
STEP_ROWS = {
    "i4_topology_after_edits": "point count, order hash of (lock_id, ring, side) and groom_id UVs identical after every "
                               "edit, save and reopen",
    "i4_second_process": "identical in a second process",
    "i4_new_and_deleted_lock": "a new lock appends a tube and a slot; a deleted one leaves its slot empty",
    "i5_names_and_counts_frozen": "equal to the first publish's (three publishes: rename, lengthen 50 %, add, delete)",
    "i5_joints_on_the_guide": {"within_cm": 0.01},
    "i5_end_and_group_bones": {"end_joints_in_blender": 0, "group_bones_a_group": 1},
    "i5_sides_of_helen": {"locks": 61, "differ": 0},
    "i5_rename_bones": "only through its command, listed in the record",
    "i6_names": {"share": 1.0},
    "i6_weights": {"max_diff": 1e-4},
    "i6_rest_points": {"within_cm": 0.001},
    "i6_posed": {"within_cm": 0.01, "deg": 30},
    "i6_usdchecker": "clean",
    "i6_failed_publish_leaves_no_file": {"files_left": 0},
    "i6_point_table": "every mesh's count and topology hash as the shot reads the anim publish; every lock matched",
    "i15_publish_groom_and_rig": "a new node, input 1 never wired, drawn locks only: Publish writes the groom and "
                                 "the rig's three files, a chain and a mesh a drawn lock, the scene's copy = the record",
}
BLENDER = "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe"


def judge_rig(pub, fail, blender, tables, usdchecker):
    """Items 5 and 6 from the W4 runs' JSONs: [(item, ok, value)] (no Houdini: tests/test_grooming_accept_v04.py)."""
    vs = [pub.get(v) or {} for v in ("v001", "v002", "v003")]
    ran = all(v.get("ok") for v in vs)
    rows = []
    f2, f3 = pub.get("frozen_v002") or [0, 1], pub.get("frozen_v003_except_A") or [0, 1]
    a, b = pub.get("A") or {}, pub.get("B_joints") or []
    rows.append(("i5_names_and_counts_frozen",
                 ran and f2[0] == f2[1] > 0 and f3[0] == f3[1] > 0 and len(set(b)) == 1 and a.get("v001") == a.get("v002")
                 and len(set(a.get("joints") or [0, 1])) == 1 and (pub.get("C_gone") or [False]) == [True, True],
                 {"v002": f2, "v003_except_renamed": f3, "lengthened_joints": b, "guide_cm": (pub.get("edited") or {})
                  .get("B_guide_cm"), "renamed_lock": a, "excluded_gone": pub.get("C_gone")}))
    off = max((v.get("joints_off_guide_cm") or [1.0])[0] for v in vs) if ran else None
    rows.append(("i5_joints_on_the_guide", ran and off <= 0.01, off))
    ends = [(v.get("usd", {}).get("end_joints"), v.get("fbx", {}).get("end_joints"),
             sum(1 for _ in (v.get("groups") or {}).get("bones", []))) for v in vs]
    chains = [v.get("usd", {}).get("end_joints") for v in vs]
    groups_ok = all(sorted("c_%s_grp.x" % g for g in (v.get("groups") or {}).get("lock_groups", []))
                    == (v.get("groups") or {}).get("bones") for v in vs)
    no_end_in_blender = bool(blender) and all(x.get("bones") for x in blender.values()) and \
        all(x.get("no_end_bones") for x in blender.values())
    rows.append(("i5_end_and_group_bones", ran and all(u and u == f for u, f, _g in ends) and groups_ok
                 and no_end_in_blender, {"usd_fbx_end_joints": [(u, f) for u, f, _g in ends], "chains": chains,
                                         "group_bones": [g for _u, _f, g in ends], "blender_end_bones": not no_end_in_blender}))
    sides = pub.get("sides") or {}
    rows.append(("i5_sides_of_helen", sides.get("locks") == 61 and "hand" in sides and not sides.get("differ"),
                 {"rule": sides.get("rule"), "hand": sides.get("hand"), "differ": len(sides.get("differ") or []),
                  "locks_differing": (sides.get("differ") or [])[:40]}))
    renames = a.get("renames") or []
    rows.append(("i5_rename_bones", ran and a.get("v002") == a.get("v001") and a.get("v003") != a.get("v001")
                 and len(renames) == 1 and renames[0][2] == "v003", {"first_bone": a, "line": pub.get("rename_line")}))
    numbers = list(blender.values())
    rows.append(("i6_names", bool(numbers) and all(x.get("names_ok") for x in numbers),
                 {k: x.get("bones") for k, x in blender.items()}))
    for item, key, limit in (("i6_weights", "weights", 1e-4), ("i6_rest_points", "rest_cm", 0.001),
                             ("i6_posed", "posed_cm", 0.01)):
        worst = max((x.get(key, float("inf")) for x in numbers), default=None)
        rows.append((item, worst is not None and worst <= limit, {k: x.get(key) for k, x in blender.items()}))
    rows.append(("i6_usdchecker", bool(usdchecker) and all(code == 0 for code in usdchecker.values()), usdchecker))
    cases = (fail.get("cases") or {})
    left = {k: c.get("files_left", len(c.get("left") or [])) for k, c in cases.items() if k != "rig_fbx_in_the_way"}
    fail_ok = len(cases) == 6 and all(not c.get("ok") and c.get("v001_same") and c.get("copy_same") for c in cases.values()) \
        and not any(left.values()) and cases["rig_fbx_in_the_way"].get("left") == ["char_Helen_grooming_rig.fbx"] \
        and (fail.get("v002_after") or {}).get("ok")
    rows.append(("i6_failed_publish_leaves_no_file", bool(fail_ok), {"files_left": left, "after": (
        fail.get("v002_after") or {}).get("ok"), "p2_refusal": (pub.get("p2_refusal") or {}).get("message")}))
    t_ok = bool(tables) and all(t.get("meshes") and t["meshes"] == t["table_meshes"] == t["count_same"] == t["topo_same"]
                                and set(t["match_by_groom_id"]) == {"matched"} and set(t["match_by_table"]) == {"matched"}
                                for t in tables.values())
    rows.append(("i6_point_table", t_ok, {k: {x: t.get(x) for x in ("meshes", "topo_same", "match_by_groom_id",
                                                                     "match_by_table")} for k, t in tables.items()}))
    return rows


DRAWN_FILES = ["_grooming/grooming_data.json", "_grooming/publish.json", "_grooming/rig_map.json",
               "char_Helen_grooming_mesh.usd", "char_Helen_grooming_publish.usd", "char_Helen_grooming_rig.fbx",
               "char_Helen_grooming_rig.usd"]


def drawn_publish_ok(run):
    """Item 15's publish part on one run of accept_v04_drawn_publish.py."""
    rig_ = run.get("rig") or {}
    n = len(run.get("drawn") or [])
    return bool(n and (run.get("publish") or {}).get("ok") and run.get("files") == DRAWN_FILES
                and rig_.get("chains_of_drawn") and rig_.get("usd_joint_names_equal") and rig_.get("end_joints") == n
                and len(rig_.get("usd_meshes") or []) == n and rig_.get("usd_meshes") == rig_.get("table_meshes")
                and rig_.get("scene_copy_equals") and run.get("rig_mesh_tubes") == n and not run.get("errors"))


def drawn_trip_ok(trip):
    """Blender's round trip and the point-order table of one drawn-locks publish (W4's item 6 limits)."""
    numbers, tables = trip.get("blender") or {}, trip.get("tables") or {}
    return bool(len(numbers) == 2 and trip.get("usdchecker") == 0 and trip.get("blender_pass")
                and all(x.get("weights", 1) <= 1e-4 and x.get("rest_cm", 1) <= 0.001 and x.get("posed_cm", 1) <= 0.01
                        for x in numbers.values())
                and len(tables) == 2 and all(t.get("meshes") and t.get("topo_same") == t.get("meshes") == t.get(
                    "table_meshes") for t in tables.values()))


def judge_drawn(unwired, wired, trips=None):
    """[(item, ok, value)]: the item is the unwired run (plan 7 item 15) and its round trip; the wired one (the mesh
    wired, no mesh lock) is shown beside it, never instead of it."""
    trips = trips or {}

    def brief(r, t):
        return {"publish": (r.get("publish") or {}).get("message"), "files": len(r.get("files") or []),
                "chains": (r.get("rig") or {}).get("chains"), "failed_steps": [x for x in r.get("steps", [])
                                                                                if not x.get("ok")],
                "errors": (r.get("errors") or [])[:3], "publish_ok": drawn_publish_ok(r),
                "round_trip_ok": drawn_trip_ok(t), "round_trip": {k: t.get(k) for k in ("blender", "usdchecker")},
                "tables": {k: {x: v.get(x) for x in ("meshes", "topo_same", "match_by_groom_id", "match_by_table")}
                           for k, v in (t.get("tables") or {}).items()}}
    un, wi = trips.get("unwired") or {}, trips.get("wired") or {}
    return [("i15_publish_groom_and_rig", drawn_publish_ok(unwired) and drawn_trip_ok(un),
             {"unwired": brief(unwired, un), "mesh_wired_no_mesh_lock": brief(wired, wi)})]


def shot_rows(tag, run):
    """Items 8-11 and 14's control from one accept_v04_shot.py JSON: [(item, ok, value, limit, note)]."""
    if not run.get("done"):
        return [(f"i8_shot_ran_{tag}", False, run.get("errors") or run.get("error") or "no JSON", "done", "")]
    out = []
    for row in run["judged"]:
        item = SHOT_ITEMS.get(row["check"])
        if item is None or (row["check"] == "shot_joint_turn_worst_deg" and not row.get("judged")):
            continue
        out.append((f"{item}_{tag}", row["pass"], {"value": row["value"], "where": row.get("where")}, row["limit"],
                    row.get("why", "")))
    tube = run.get("tube") or []
    bad = [t for t in tube if not t.get("pass")]
    out.append((f"i10_follows_its_tube_{tag}", bool(tube) and not bad,
                {"frames": [t.get("frame") for t in tube], "failing": [[t.get("frame"), t.get("locks_over")] for t in bad]},
                {"diff_cm": 0.1, "every": 20}, "qc_metrics.judge_tube, frame minus rest, every 20th point"))
    cook = run.get("frame_cook_s") or {}
    out.append((f"i11_shot_frame_{tag}", cook.get("median") is not None and cook["median"] <= FRAME_MAX_S,
                {k: round(v, 3) for k, v in cook.items()}, {"max_s": FRAME_MAX_S, "target_s": 1.0},
                "output 1 cooked per frame, the median frame; the first frame (with the match) and the worst beside"))
    m = run.get("match_s")
    out.append((f"i11_match_{tag}", m is not None and m <= MATCH_MAX_S, m, {"max_s": MATCH_MAX_S},
                "RIG_SHOT's match, once per input change"))
    ctl = run.get("control") or []
    worst = max((c["max_cm"] for c in ctl), default=None)
    out.append((f"i14_control_still_head_{tag}", bool(ctl) and worst is not None and worst <= CONTROL_CM,
                {"max_cm": worst, "frames": [c["frame"] for c in ctl]}, {"within_cm": CONTROL_CM},
                "input 2 = the groom's own rig mesh at rest, input 4 = the rest scalp: output 1 against the rest groom"))
    return out


# item 12 (W6, plan 5.6): accept_v04_sim.py's modes on one shot; the base is a build without W6 (main's)
SIM_RUN = ("sh025", "sh025_s_anim.hiplc")
SIM_MODES = ("base", "base2", "base3", "nosim", "pass", "moved", "vellum")
# a base build is not byte-stable from run to run (t198: main's sh025 lock 40 came out one of two ways in 1 of 4 cold
# runs; this build gave each), so nosim is graded lock by lock against any of SIM_BASES' runs, never one
SIM_BASES = ("base", "base2", "base3")
# a lock whose SHA-1 is none of the base runs' is measured against the nearest base run (every 200th point): within
# the run-to-run spread a cold sh025 cook of a build before W6 shows (0.084 cm at worst, t79 r1 / s5)
SIM_NOISE_CM = 0.1
SIM_TIME_MODE, SIM_TIME_EVERY = "moved", 3   # the frame cook, timed alone after the others (5 at once: 2.3x slower)
# item 16's frame cook (W8 F3): the back locks on Modelled mesh on the mixed input, consecutive frames, no v0.2b
# reference between them, timed alone after the others; graded by item 11's limit (main f3e5e646: 1.66 s on sh025)
MM_TIME_FRAMES = "11,12,13,14,15,16,17,18,19,20"


def mm_time_row(tag: str, run: dict):
    """(item, ok, value, limit, note) of item 16's frame cook from accept_v04_modelled.py's run.json: the median of the
    frames after the first (which matches and captures), the first and the worst beside, as item 11 gives them."""
    cooks = [r["cook_s"] for _f, r in sorted((run.get("frames") or {}).items(), key=lambda kv: int(kv[0]))
             if r.get("cook_s") is not None]
    rest = cooks[1:]
    med = statistics.median(rest) if rest else None
    value = {"median": round(med, 3) if med is not None else None, "first": round(cooks[0], 3) if cooks else None,
             "worst": round(max(rest), 3) if rest else None, "frames": len(cooks), "error": run.get("error")}
    ok = bool(run.get("done")) and med is not None and med <= FRAME_MAX_S
    return (f"i16_{tag}_frame_cook_modelled", ok, value, {"max_s": FRAME_MAX_S, "target_s": 1.0},
            "output 1 per frame with the back locks on Modelled mesh (rig mesh + cards in input 2), the median of "
            "frames after the first; timed alone")
SIM_FOLLOW_CM, SIM_PASS_CM, SIM_MOVED_MIN_CM, SIM_GUIDE_CM = 0.1, 0.01, 1.0, 0.001
ROOTS_WORST_CM = 0.02                     # item 8's worst root
SIM_ITEMS = ("i12_no_sim_wired_equals_main", "i12_other_locks", "i12_hook_wired_nothing_simmed",
             "i12_sim_lock_follows_guide", "i12_vellum_smoke", "i12_roots_on_scalp", "i12_frame_cook")


def _sim_local_diff(a, b):
    """{lock: (p95, max)} cm between two runs' per-point frame offsets (accept_v04_sim's npz), frames in common."""
    out = {}
    if not a or not b:
        return out
    fa, fb = list(a["frames"]), list(b["frames"])
    common = [f for f in fa if f in fb]
    for k in a:
        if not k.startswith("L") or k not in b:
            continue
        xa = np.asarray(a[k])[[fa.index(f) for f in common]]
        xb = np.asarray(b[k])[[fb.index(f) for f in common]]
        d = np.linalg.norm(xa - xb, axis=2)
        out[k[1:]] = (float(np.nanpercentile(d, 95)), float(np.nanmax(d))) if np.isfinite(d).any() else (np.inf, np.inf)
    return out


def _nearest_base_cm(npz, bases, frame, lock, mode="nosim"):
    """cm: lock `lock`'s sampled points at `frame` in run `mode` against the nearest of runs `bases` (inf: not
    sampled)."""
    def pts(m):
        z = npz.get(m) or {}
        if f"O{lock}" not in z or "frames" not in z or frame not in list(z["frames"]):
            return None
        return np.asarray(z[f"O{lock}"][list(z["frames"]).index(frame)], float)
    new = pts(mode)
    got = [np.linalg.norm(new - b, axis=1).max() for b in map(pts, bases) if new is not None and b is not None and b.shape == new.shape]
    return float(min(got)) if got else float("inf")


def judge_sim(runs, npz=None):
    """Item 12 from accept_v04_sim.py's runs {mode: JSON}, `npz` {mode: arrays}: [(item, ok, value, limit, note)]
    (no Houdini: tests/test_grooming_accept_v04.py)."""
    npz = npz or {}
    rows = []
    ran = {m: bool((runs.get(m) or {}).get("done")) and not (runs.get(m) or {}).get("errors") for m in SIM_MODES}
    by = {m: {r["frame"]: r for r in (runs.get(m) or {}).get("rows", [])} for m in SIM_MODES}
    sim = [str(i) for i in (runs.get("nosim") or {}).get("sim_ids", [])]

    def same_as_main():
        bases = [m for m in SIM_BASES if ran[m]]
        frames = sorted(set(by["nosim"]).intersection(*(set(by[m]) for m in bases))) if bases else []
        off, spread, noisy = [], set(), {}
        for f in frames:
            new = by["nosim"][f]
            if any(new.get(o) is None or all(new.get(o) != by[m][f].get(o) for m in bases)
                   for o in ("output2", "output3")):
                off.append([f, "output2/3"])
            if all(new.get("output1") != by[m][f].get("output1") for m in bases):
                locks = new.get("per_lock") or {}
                miss = sorted(k for k, h in locks.items() if all(by[m][f]["per_lock"].get(k) != h for m in bases))
                for k in miss:
                    d = _nearest_base_cm(npz, bases, f, k)
                    noisy[k] = max(noisy.get(k, 0.0), d)
                    if not d <= SIM_NOISE_CM:
                        off.append([f, k])
                if not locks:
                    off.append([f, "output1"])
            spread |= {k for m in bases for k, h in by[m][f]["per_lock"].items()
                       if h != by[bases[0]][f]["per_lock"].get(k)}
        ok = len(bases) == len(SIM_BASES) and ran["nosim"] and bool(frames) and not off
        return ok, {"frames": len(frames), "base_runs": len(bases), "differing": off[:12],
                    "base_runs_disagree_on_locks": sorted(spread),
                    "not_byte_equal_max_cm": {k: round(v, 5) for k, v in sorted(noisy.items())}}
    ok, v = same_as_main()
    rows.append(("i12_no_sim_wired_equals_main", ok, v,
                 {"outputs_2_3": "the same SHA-1 every frame", "output_1_lock": "the SHA-1 of one of the base runs, "
                  "else within noise_cm of the nearest", "noise_cm": SIM_NOISE_CM},
                 "the sim locks marked, input 4 not wired, against a build without W6 (nothing marked), run 3 times"))

    def others_equal(m):
        """same_as_main's nearest-run rule, the runs without a sim being the base runs and nosim: a lock's SHA-1 is
        one of theirs, else its sampled points lie within SIM_NOISE_CM of the nearest (a cold cook is not byte-stable,
        so one run is not the reference)."""
        bases = [b for b in SIM_BASES if ran[b]]
        refs = [*bases, "nosim"]
        frames = sorted(set(by[m]).intersection(*(set(by[r]) for r in refs)))
        off, noisy = set(), {}
        for f in frames:
            for k in by["nosim"][f]["per_lock"]:
                h = by[m][f]["per_lock"].get(k)
                if k in sim or (h is not None and any(by[r][f]["per_lock"].get(k) == h for r in refs)):
                    continue
                d = _nearest_base_cm(npz, refs, f, k, mode=m) if h is not None else float("inf")
                noisy[k] = max(noisy.get(k, 0.0), d)
                if not d <= SIM_NOISE_CM:
                    off.add(k)
        return (len(bases) == len(SIM_BASES) and bool(frames) and bool(sim) and not off,
                {"frames": len(frames), "locks_differing": sorted(off)[:12],
                 "not_byte_equal_max_cm": {k: round(v, 5) for k, v in sorted(noisy.items())}})
    other = {m: others_equal(m) for m in ("pass", "moved", "vellum") if ran[m] and ran["nosim"]}
    rows.append(("i12_other_locks", len(other) == 3 and all(o for o, _v in other.values()),
                 {m: v for m, (_o, v) in other.items()} or {"ran": ran},
                 {"lock": "the SHA-1 of one of the runs without a sim (base runs, nosim), else within noise_cm of the "
                  "nearest", "noise_cm": SIM_NOISE_CM}, "locks not marked Houdini sim, in every sim run"))

    passd = _sim_local_diff(npz.get("nosim"), npz.get("pass"))
    worst = max((x[1] for x in passd.values()), default=None)
    rows.append(("i12_hook_wired_nothing_simmed", ran["pass"] and bool(passd) and worst <= SIM_PASS_CM,
                 {"by_lock_p95_max_cm": passd}, {"max_cm": SIM_PASS_CM},
                 "input 4 = output 4 as it is: each sim-lock strand point past its root zone in its frame, against the "
                 "rig's (the section is rest's, not the tube's this frame)"))

    def moved_cm(m):
        frames = sorted(set(by["pass"]) & set(by[m]))
        return max((float(np.linalg.norm(np.subtract(by[m][f]["tips"][k], by["pass"][f]["tips"][k])))
                    for f in frames for k in by[m][f].get("tips", {})), default=0.0)

    def follows(m):
        d = _sim_local_diff(npz.get("pass"), npz.get(m))
        cen = [r.get("centres_off_guide_cm") for r in by[m].values()]
        cen_ok = bool(cen) and all(c is not None and c <= SIM_GUIDE_CM for c in cen)
        fol = [r.get("sim_following") for r in by[m].values()]
        p95 = max((x[0] for x in d.values()), default=None)
        mv = moved_cm(m)
        return (ran[m] and ran["pass"] and bool(d) and p95 <= SIM_FOLLOW_CM and cen_ok and mv >= SIM_MOVED_MIN_CM
                and all(x == len(sim) for x in fol),
                {"by_lock_p95_max_cm": d, "hair_moved_max_cm": round(mv, 3), "centres_off_guide_max_cm":
                 max((c for c in cen if c is not None), default=None), "following": sorted(set(map(str, fol)))})
    ok, v = follows("moved")
    rows.append(("i12_sim_lock_follows_guide", ok, v,
                 {"p95_cm": SIM_FOLLOW_CM, "hair_moved_min_cm": SIM_MOVED_MIN_CM, "centres_cm": SIM_GUIDE_CM},
                 "a guide bent by a known swing: each sim-lock strand point past its root zone keeps its place in its "
                 "guide's frame (against the hook passed through), the frames' centres are the guide's"))
    ok, v = follows("vellum")
    rows.append(("i12_vellum_smoke", ok, v, {"p95_cm": SIM_FOLLOW_CM},
                 "a tiny Vellum hair sim of output 4 (root pinned to the animation), every frame"))

    def roots(m):
        r = list(by[m].values())
        hair = max((x["max_cm"] for row in r for x in (row.get("roots") or {}).values()), default=None)
        guide = max(((row.get("guides") or {}).get("root_max_cm", np.inf) for row in r), default=None)
        return hair, guide
    got = {m: roots(m) for m in ("moved", "vellum") if ran[m]}
    rows.append(("i12_roots_on_scalp", len(got) == 2 and all(h is not None and h <= ROOTS_WORST_CM and g <= SIM_GUIDE_CM
                                                           for h, g in got.values()),
                 {m: {"hair_roots_worst_cm": h, "guide_roots_worst_cm": g} for m, (h, g) in got.items()},
                 {"hair_worst_cm": ROOTS_WORST_CM, "guide_worst_cm": SIM_GUIDE_CM},
                 "sim locks' roots against their bound scalp face (item 8's measure); output 4's root points"))
    timed = runs.get("time") or {}
    cook = timed.get("frame_cook_s") or {}
    rows.append(("i12_frame_cook", bool(timed.get("done")) and cook.get("median") is not None
                 and cook["median"] <= FRAME_MAX_S, cook, {"max_s": FRAME_MAX_S},
                 f"output 1 per frame with the bent guide wired (the median frame), a run alone, every "
                 f"{SIM_TIME_EVERY}rd frame"))
    return rows


def by_hand_rows(steps):
    return [{"item": name, "pass": "by_hand", "value": "by_hand", "limit": limit, "evidence": "plan section 7",
             "note": f"{how}. {what}"}
            for name, (limit, what, how) in BY_HAND.items() if name.split("_")[0] in steps]


def verdict(failed, passed, known, by_hand, only=()):
    """The run's verdict in words (the docstring's rule): the script's checks, then what is left to grade by hand."""
    if only:
        head = (f"partial run (--only {','.join(only)}), not an acceptance: {passed} script checks pass, "
                f"{len(failed)} FAIL" + (f": {', '.join(failed)}" if failed else ""))
    elif failed:
        head = f"not accepted: {len(failed)} script checks FAIL: {', '.join(failed)}"
    elif passed:
        head = "script items all pass"
    else:
        head = "not accepted: no script check ran"
    if known:
        head += f"; {len(known)} KNOWN misses: {', '.join(known)}"
    if by_hand:
        head += f"; {len(by_hand)} rows graded by hand, not checked by this script: {', '.join(by_hand)}"
    if not only:
        head += "; items " + ", ".join(k[1:] for k in MOVED) + " moved to v0.3.x"
    return head


def summary(items, only=()):
    failed = [i["item"] for i in items if i["pass"] is False]
    known = [i["item"] for i in items if i["pass"] is None]
    by_hand = [i["item"] for i in items if i["pass"] == "by_hand"]
    passed = sum(1 for i in items if i["pass"] is True)
    return {"checks": len(items) - len(by_hand), "passed_checks": passed, "failed": failed, "known": known,
            "by_hand": by_hand, "moved": MOVED, "v04_accepted": bool(passed) and not failed and not only,
            "verdict": verdict(failed, passed, known, by_hand, only)}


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
        self.blender = _arg(argv, "--blender", BLENDER)
        self.sides = _arg(argv, "--sides", f"{HERE}/helen_v01_sides_hand.json")
        self._rig = None
        self.anims = _arg(argv, "--anims")                   # holds <shot>/rig_mesh.$F4.bgeo.sc (t136_clean_anim/out)
        self.shot_work = _arg(argv, "--shot-work", self.work)  # holds SHOT_RUNS' scenes
        self.sim_base = _arg(argv, "--sim-base")              # item 12: a suite without W6 (main's)
        self._shot_runs = None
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

    def _rig_runs(self):
        """W4's runs, once for steps i5 and i6 (rig/ under the out folder): the three publishes, the failed ones, the
        truth of v001 and v003, Blender's round trip of both files of each, the point-order table on the anim caches."""
        if self._rig is not None:
            return self._rig
        import hou
        out, scene = f"{self.out}/rig", f"{self.work}/helen_v01.hiplc"
        os.makedirs(out, exist_ok=True)
        env = dict(os.environ, HOUDINI_USER_PREF_DIR=self.prefs, PYTHONDONTWRITEBYTECODE="1", SUITE=self.suite,
                   PYTHONPATH=os.pathsep.join([self.suite, self.suite + "/packages/monofx_pipeline_common/src"]))

        def run(tag, argv, exe=None):
            if not os.path.isfile(f"{out}/{tag}.json"):
                with open(f"{out}/{tag}.out", "w", encoding="utf-8") as fh:
                    code = subprocess.run([exe or self.hython, *argv], env=env, stdout=fh, stderr=subprocess.STDOUT,
                                          timeout=7200).returncode
                self.checks.log("ran", tag, "exit", code)
            try:
                return json.load(open(f"{out}/{tag}.json", encoding="utf-8"))
            except (OSError, ValueError):
                return {}
        pub_root, fail_root = f"{out}/project_publish", f"{out}/project_fail"
        jobs = [("publish", [f"{HERE}/accept_v04_rig_publish.py", scene, pub_root, f"{out}/publish.json", self.sides]),
                ("fail", [f"{HERE}/accept_v04_rig_fail.py", scene, fail_root, f"{out}/fail.json"])]
        with cf.ThreadPoolExecutor(2) as ex:
            pub, fail = ex.map(lambda j: run(*j), jobs)
        dept = "01_assets/_characters/char_Helen/04_grooming"
        files = {"v01": (scene, f"{fail_root}/{dept}/publish/v002"),
                 "v003": (f"{pub_root}/{dept}/work/char_Helen_grooming_v003.hiplc", f"{pub_root}/{dept}/publish/v003")}
        blender, tables, usdchecker = {}, {}, {}
        checker = os.path.join(hou.expandString("$HFS"), "bin", "usdchecker.exe" if os.name == "nt" else "usdchecker")
        for v in ("v001", "v002", "v003"):
            usd = f"{pub_root}/{dept}/publish/{v}/char_Helen_grooming_rig.usd"
            if os.path.isfile(usd):
                with open(f"{out}/usdchecker_{v}.out", "w", encoding="utf-8") as fh:
                    usdchecker[v] = subprocess.run([checker, usd], stdout=fh, stderr=subprocess.STDOUT).returncode
        for tag, (src, folder) in files.items():
            run(f"truth_{tag}", [f"{HERE}/accept_w4_truth.py", src, f"{out}/truth_{tag}.json"])
            rig_files = [f"{folder}/char_Helen_grooming_rig.fbx", f"{folder}/char_Helen_grooming_rig.usd"]
            if not os.path.isfile(f"{out}/blender_{tag}/numbers.json"):
                with open(f"{out}/blender_{tag}.out", "w", encoding="utf-8") as fh:
                    subprocess.run([self.blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                                    f"{self.suite}/tests/blender/accept_hair_rig_export.py", "--",
                                    f"{out}/truth_{tag}.json", f"{out}/blender_{tag}", *rig_files],
                                   env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=7200)
            try:
                numbers = json.load(open(f"{out}/blender_{tag}/numbers.json", encoding="utf-8"))
            except (OSError, ValueError):
                numbers = {}
            text = open(f"{out}/blender_{tag}.out", encoding="utf-8", errors="replace").read() \
                if os.path.isfile(f"{out}/blender_{tag}.out") else ""
            for name, x in numbers.items():
                x["names_ok"] = f"PASS {name}: names 100 %" in text
                x["no_end_bones"] = f"PASS {name}: no end bones in Blender" in text
                blender[f"{tag} {name}"] = x
                stem = "fbx" if name.endswith(".fbx") else "usd"
                tables[f"{tag} {stem}"] = run(f"table_{tag}_{stem}", [
                    f"{HERE}/accept_w4_table.py", x["anim_usd"], f"{folder}/_grooming/rig_map.json",
                    f"{out}/table_{tag}_{stem}.json"])
        self._rig = (pub, fail, blender, tables, usdchecker)
        return self._rig

    def _rig_rows(self, prefix):
        if not self.work or not os.path.isfile(f"{self.work}/helen_v01.hiplc"):
            self.add(f"{prefix}_inputs", False, "no helen_v01.hiplc in --work", "there")
            return
        for item, ok, value in judge_rig(*self._rig_runs()):
            if item.startswith(prefix + "_"):
                self.add(item, ok, value, STEP_ROWS[item], evidence="rig/*.json")

    def step_i5(self):
        """Item 5: bones frozen over three publishes (W4 publishes them; W3 made the record)."""
        self._rig_rows("i5")

    def step_i4(self):
        """Item 4: the rig mesh's topology through every edit, a second process, add and delete
        (accept_v04_topology.py on the Helen copy)."""
        scene = f"{self.work}/helen_v01.hiplc"
        if not self.work or not os.path.isfile(scene):
            self.add("i4_inputs", False, "no helen_v01.hiplc in --work", "there")
            return
        out = f"{self.out}/topo"
        os.makedirs(out, exist_ok=True)
        env = dict(os.environ, HOUDINI_USER_PREF_DIR=self.prefs, PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH=os.pathsep.join([self.suite, self.suite + "/packages/monofx_pipeline_common/src"]))

        def job(name, src, *extra):
            path = f"{out}/{name}.json"
            argv = [self.hython, f"{HERE}/accept_v04_topology.py", self.suite, src, path, *extra]
            return f"topo_{name}", argv, env, path
        first = self._one(job("first", scene))[1]
        saved = first.get("saved")
        second = self._one(job("second", saved, "--second"))[1] if saved else {}
        for item, ok, value in judge_topology(first, second):
            self.add(item, ok, value, STEP_ROWS[item], evidence="topo/*.json")

    def step_i15(self):
        """Item 15, the publish part (W4): drawn locks only, from a new node; the scene part is W1's."""
        scene = f"{self.work}/helen_v01.hiplc"
        if not os.path.isfile(scene):
            self.add("i15_inputs", False, "no helen_v01.hiplc in --work", "there")
            return
        out = f"{self.out}/drawn"
        os.makedirs(out, exist_ok=True)
        env = dict(os.environ, HOUDINI_USER_PREF_DIR=self.prefs, PYTHONDONTWRITEBYTECODE="1", SUITE=self.suite,
                   PYTHONPATH=os.pathsep.join([self.suite, self.suite + "/packages/monofx_pipeline_common/src"]))
        import hou
        checker = os.path.join(hou.expandString("$HFS"), "bin", "usdchecker.exe" if os.name == "nt" else "usdchecker")
        dept = "01_assets/_characters/char_Helen/04_grooming"

        def run(tag, argv, exe=None):
            if not os.path.isfile(f"{out}/{tag}.json"):
                with open(f"{out}/{tag}.out", "w", encoding="utf-8") as fh:
                    code = subprocess.run([exe or self.hython, *argv], env=env, stdout=fh, stderr=subprocess.STDOUT,
                                          timeout=7200).returncode
                self.checks.log("ran", tag, "exit", code)
            try:
                return json.load(open(f"{out}/{tag}.json", encoding="utf-8"))
            except (OSError, ValueError):
                return {}
        runs, trips = {}, {}
        for tag, extra in (("unwired", ["--unwired"]), ("wired", [])):
            proj = f"{out}/project_{tag}"
            runs[tag] = run(tag, [f"{HERE}/accept_v04_drawn_publish.py", scene, proj, f"{out}/{tag}.json", *extra])
            if not (runs[tag].get("publish") or {}).get("ok"):
                continue
            folder = f"{proj}/{dept}/publish/v001"
            rig_files = [f"{folder}/char_Helen_grooming_rig.fbx", f"{folder}/char_Helen_grooming_rig.usd"]
            trip = {}
            with open(f"{out}/usdchecker_{tag}.out", "w", encoding="utf-8") as fh:
                trip["usdchecker"] = subprocess.run([checker, rig_files[1]], stdout=fh,
                                                    stderr=subprocess.STDOUT).returncode
            run(f"truth_{tag}", [f"{HERE}/accept_w4_truth.py", f"{proj}/{dept}/work/char_Helen_grooming_v001.hiplc",
                                 f"{out}/truth_{tag}.json"])
            log = f"{out}/blender_{tag}.out"
            if not os.path.isfile(f"{out}/blender_{tag}/numbers.json"):
                with open(log, "w", encoding="utf-8") as fh:
                    subprocess.run([self.blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                                    f"{self.suite}/tests/blender/accept_hair_rig_export.py", "--",
                                    f"{out}/truth_{tag}.json", f"{out}/blender_{tag}", *rig_files],
                                   env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=7200)
            try:
                trip["blender"] = json.load(open(f"{out}/blender_{tag}/numbers.json", encoding="utf-8"))
            except (OSError, ValueError):
                trip["blender"] = {}
            trip["blender_pass"] = os.path.isfile(log) and "ALL PASS" in open(log, encoding="utf-8",
                                                                               errors="replace").read()
            trip["tables"] = {}
            for name, x in trip["blender"].items():
                stem = "fbx" if name.endswith(".fbx") else "usd"
                trip["tables"][stem] = run(f"table_{tag}_{stem}", [f"{HERE}/accept_w4_table.py", x["anim_usd"],
                                                                   f"{folder}/_grooming/rig_map.json",
                                                                   f"{out}/table_{tag}_{stem}.json"])
            trips[tag] = trip
        for item, ok, value in judge_drawn(runs["unwired"], runs["wired"], trips):
            self.add(item, ok, value, STEP_ROWS[item], evidence="drawn/*.json")

    def step_i6(self):
        """Item 6: the export round trip, usdchecker, failed publishes, and the point-order table (W4)."""
        self._rig_rows("i6")

    def shots(self):
        """accept_v04_shot.py on each SHOT_RUNS shot (a process each, run once for items 8-11 and 14)."""
        if self._shot_runs is None:
            jobs = []
            for tag, scene in SHOT_RUNS:
                out = f"{self.out}/shot_{tag}.json"
                argv = [self.hython, f"{HERE}/accept_v04_shot.py", self.suite, f"{self.shot_work}/{scene}",
                        f"{self.anims}/{tag}", out, "--shot", tag]
                env = dict(os.environ, HOUDINI_USER_PREF_DIR=self.prefs, PYTHONDONTWRITEBYTECODE="1",
                           PYTHONPATH=os.pathsep.join([self.suite, self.suite + "/packages/monofx_pipeline_common/src"]))
                jobs.append((f"shot_{tag}", argv, env, out))
            with cf.ThreadPoolExecutor(min(self.jobs, len(jobs))) as ex:
                self._shot_runs = dict(ex.map(self._one, jobs))
        return self._shot_runs

    def step_shot(self, prefix):
        missing = [p for p in (self.shot_work, self.anims) if not p or not os.path.isdir(p)]
        if missing or not self.anims:
            self.add(f"{prefix}_shot_inputs", False, missing or "--shot-work / --anims not given", "both there")
            return
        for tag, _scene in SHOT_RUNS:
            for item, ok, value, limit, note in shot_rows(tag, self.shots()[f"shot_{tag}"]):
                if item.split("_")[0] == prefix:
                    self.add(item, ok, value, limit, note, "clean anim of W2's rig mesh", f"shot_{tag}.json")

    def step_i12(self):
        """Item 12 (W6): accept_v04_sim.py's five modes on SIM_RUN's shot, a process each."""
        tag, scene = SIM_RUN
        missing = [p for p in (self.shot_work, self.anims, self.sim_base) if not p or not os.path.isdir(p)]
        if missing:
            self.add("i12_inputs", False, missing or "--shot-work / --anims / --sim-base not given", "all there")
            return
        def job(name, mode, *extra):
            out = f"{self.out}/sim_{name}.json"
            suite = self.sim_base if name in SIM_BASES else self.suite
            argv = [self.hython, f"{HERE}/accept_v04_sim.py", suite, f"{self.shot_work}/{scene}", f"{self.anims}/{tag}",
                    out, "--mode", mode, "--shot", tag, *extra]
            env = dict(os.environ, HOUDINI_USER_PREF_DIR=self.prefs, PYTHONDONTWRITEBYTECODE="1",
                       PYTHONPATH=os.pathsep.join([suite, suite + "/packages/monofx_pipeline_common/src"]))
            return f"sim_{name}", argv, env, out
        jobs = [job(m, "base" if m in SIM_BASES else m) for m in SIM_MODES]
        with cf.ThreadPoolExecutor(min(self.jobs, len(jobs))) as ex:
            got = dict(ex.map(self._one, jobs))
        got.update([self._one(job("time", SIM_TIME_MODE, "--every", str(SIM_TIME_EVERY)))])   # alone: a quiet timing
        runs = {m: got[f"sim_{m}"] for m in SIM_MODES}
        runs["time"] = got["sim_time"]
        npz = {}
        for m in SIM_MODES:
            f = f"{self.out}/sim_{m}.npz"
            if os.path.isfile(f):
                z = np.load(f)
                npz[m] = {k: z[k] for k in z.files}
        for item, ok, value, limit, note in judge_sim(runs, npz):
            self.add(item, ok, value, limit, note, f"{tag}: clean anim of W2's rig mesh", "sim_*.json")

    def step_i16(self):
        """Item 16 (Motion "Modelled mesh" per lock, 2026-12-14): accept_v04_modelled.py on each SHOT_RUNS shot, a
        process a run: --sim-base (main's build) twice on the mixed input (rig mesh + cards) and twice on the cards
        alone; this build all-rig on the mixed input, on the cards with the back locks on Modelled mesh, and the back
        locks on Modelled mesh on the mixed input. Graded by its `compare` (roots, modelled locks against v0.2b beyond
        the zone, every other run equal to main's within main's own run-to-run move)."""
        missing = [p for p in (self.shot_work, self.anims, self.sim_base) if not p or not os.path.isdir(p)]
        if missing:
            self.add("i16_inputs", False, missing or "--shot-work / --anims / --sim-base not given", "all there")
            return
        sys.path.insert(0, HERE)
        import accept_v04_modelled as mm
        for tag, scene in SHOT_RUNS:
            runs_dir = f"{self.out}/mm_{tag}"

            def job(name, suite, *extra):
                out = f"{runs_dir}/{name}"
                argv = [self.hython, f"{HERE}/accept_v04_modelled.py", "run", suite, f"{self.shot_work}/{scene}",
                        f"{self.anims}/{tag}", out, *extra]
                env = dict(os.environ, HOUDINI_USER_PREF_DIR=self.prefs, PYTHONDONTWRITEBYTECODE="1",
                           PYTHONPATH=os.pathsep.join([suite, suite + "/packages/monofx_pipeline_common/src"]))
                return f"mm_{tag}_{name}", argv, env, out + "/run.json"
            jobs = [job("main_rig_1", self.sim_base, "--mode", "mixed"), job("main_rig_2", self.sim_base, "--mode", "mixed"),
                    job("main_cards_1", self.sim_base, "--mode", "cards"),
                    job("main_cards_2", self.sim_base, "--mode", "cards"),
                    job("new_rig", self.suite, "--mode", "mixed"),
                    job("new_cards", self.suite, "--mode", "cards", "--back"),
                    job("new_back", self.suite, "--mode", "mixed", "--back")]
            with cf.ThreadPoolExecutor(min(self.jobs, 2)) as ex:       # sh020 peaks ~40 GB a hython
                list(ex.map(self._one, jobs))
            rep = mm.compare(runs_dir, f"{self.out}/mm_{tag}.json")
            for c in rep["checks"]:
                self.add(f"i16_{tag}_{c['check']}", c["pass"], c["value"], c["limit"], c["note"],
                         "accept_v04_modelled.py", f"mm_{tag}.json")
            # the frame cook, alone (W8 F3: 20 Modelled-mesh locks took 1.66 s a frame on sh025 and nothing graded it)
            _t, timed = self._one(job("new_back_time", self.suite, "--mode", "mixed", "--back", "--no-ref",
                                      "--frames", MM_TIME_FRAMES))
            item, ok, value, limit, note = mm_time_row(tag, timed)
            self.add(item, ok, value, limit, note, "accept_v04_modelled.py", f"mm_{tag}/new_back_time/run.json")

    def run(self):
        steps = {"i1": self.step_i1, "i4": self.step_i4, "i5": self.step_i5, "i6": self.step_i6, "i15": self.step_i15,
                 "i12": self.step_i12, "i16": self.step_i16,
                 **{k: (lambda k=k: self.step_shot(k)) for k in ("i8", "i9", "i10", "i11", "i14")}}
        wanted = self.only or ["i%d" % k for k in range(1, 17)]
        try:
            for name in wanted:
                if name in steps:
                    self.checks.log("step", name)
                    self.checks.run(f"{name}_ran", steps[name])
            for row in by_hand_rows(wanted):
                self.checks.add(row["item"], row["pass"], row["value"], row["limit"], evidence=row["evidence"],
                                note=row["note"])
            unknown = [x for x in wanted if x not in steps and x not in MOVED and not by_hand_rows([x])]
            if unknown:
                self.add("only_names", False, unknown, "i1..i16")
        finally:
            self.checks.meta.update(summary(self.checks.items, self.only))
            self.checks.log("VERDICT", self.checks.meta["verdict"])
            self.checks.write(done=True)
        print(json.dumps(summary(self.checks.items, self.only), indent=1))


if __name__ == "__main__":
    Run(sys.argv).run()
