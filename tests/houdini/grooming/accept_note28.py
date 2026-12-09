"""Acceptance of MONO Grooming v0.3 W2B note 28: handles inserted / deleted in place (docs/plans/grooming_v0_3.md
"B2, note 28", Checks).

    hython accept_note28.py <suite> <scene> <out_dir> [--base-hair <hair.npz of another build> [more runs .npz]]
    hython accept_note28.py <suite> <scene> <out_dir> --dump-only        (writes <out_dir>/hair.npz and stops)

<scene> is a copy of the Helen grooming scene in the sandbox, cooked as saved (its regions are kept). Writes
<out_dir>/accept.json ({item, pass, value, limit} per check, `passed`) and accept_log.txt. Read the JSON, not the
exit code. --base-hair: output 1 at rest of a build before note 28 (--dump-only run with that suite): the groom with
no insert is compared with it; builds are not byte-stable from run to run (accept_v02b's note 6), so the difference is
reported with the base's own spread when given, graded only against 0 when no spread is known.
"""
from __future__ import annotations

import os
import sys
import time

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
sys.path.insert(0, SUITE)
sys.path.insert(0, HERE)
os.makedirs(OUT, exist_ok=True)


def _arg(name, default=""):
    return sys.argv[sys.argv.index(name) + 1].replace("\\", "/") if name in sys.argv else default


import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402
import accept_v02b_lib as alib  # noqa: E402
from tools.fx.grooming import config, logic  # noqa: E402

NETWORK_CM = 0.001          # the network's spine against logic (accept_v02b e0)
VEX_EPS = 1e-5              # the network's tilt / width rule against logic, float32 (accept_v02b t2)
BENT_LOCK, TILT_LOCK = "hair_bang_11", "hair_back_01"

ga, node = lib.open_scene(SUITE, SCENE)
G = lib.Groom(ga, node)
U = G.unit
node.cook()
G.rest.cook()


def hair():
    G.rest.cook()
    return alib.strands(G.rest.geometry(), U)


def flat(h):
    return {f"{lid}_{sid}": P.astype(np.float32) for lid, rows in h.items() for sid, P in rows}


if "--dump-only" in sys.argv:
    np.savez_compressed(OUT + "/hair.npz", **flat(hair()))
    print("dumped", OUT + "/hair.npz")
    sys.exit(0)

C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE, "library": node.type().definition().libraryFilePath()})
NAMES = G.lock_names()
ID = {v: k for k, v in NAMES.items()}
HAIR0 = hair()
D0 = node.evalParm(config.DATA_PARM)


def same_strands(a, b):
    worst = 0.0
    for lid, rows_a in a.items():
        rb = {sid: P for sid, P in b.get(lid, [])}
        if len(rb) != len(rows_a):
            return float("inf")
        for sid, P in rows_a:
            Q = rb.get(sid)
            if Q is None or Q.shape != P.shape:
                return float("inf")
            worst = max(worst, float(np.abs(Q - P).max()) if len(P) else 0.0)
    return worst


def snap_fn():
    scalp = node.node("IN_SCALP").geometry()

    def snap(p):
        pr, u, v, _ = scalp.nearestPrim(hou.Vector3(*[float(c) for c in p]))
        return np.array(pr.positionAtInterior(u, v))
    return snap


def steps(fn):
    n0 = len(hou.undos.undoLabels())
    out = fn()
    labels = hou.undos.undoLabels()
    return out, len(labels) - n0, (labels[0] if labels else "")


def restore():
    with hou.undos.disabler():
        node.parm(config.DATA_PARM).set(D0)
    node.cook()
    G.rest.cook()


def spine_check(lid):
    """The network's edited spine of a lock against logic.edited_spine with its stored handles and shares, cm."""
    data = ga.read_data(node)
    lk = data.lock(lid)
    row = alib.rows(node, ga.NODE_SPINES_MEASURED)[lid]
    got = alib.rows(node, ga.NODE_SPINES)[lid]
    H, _o, _R = ga._handles_now(lk, row, U)
    want = logic.edited_spine(row["P"], row["tangent"], row["axis"], H, snap_fn(), knots=lk.shares or None)
    return float(np.linalg.norm(got["P"] - want.P, axis=1).max() * U), got


def base_compare():
    path = _arg("--base-hair")
    if not path:
        C.add("n0_no_insert_same_groom_as_before", "not_here", None, None,
              note="run with --base-hair <hair.npz of the build before note 28>")
        return
    def diff(a, b):
        if set(a) != set(b):
            return float("inf")
        worst = 0.0
        for k in a:
            if a[k].shape != b[k].shape:
                return float("inf")
            worst = max(worst, float(np.abs(a[k] - b[k]).max()) if a[k].size else 0.0)
        return worst
    base = dict(np.load(path))
    now = flat(HAIR0)
    worst = diff(base, now)
    spread = None
    for other in [a for a in sys.argv if a.endswith(".npz") and a.replace("\\", "/") != path]:
        b2 = dict(np.load(other))
        d = diff(base, b2)
        spread = d if spread is None else max(spread, d)
        worst = max(worst, diff(b2, now))
    limit = 0.0 if spread is None else spread + 3e-5      # the base's own spread + 2 float32 steps at ~200 cm
    C.add("n0_no_insert_same_groom_as_before", worst <= limit,
          {"strands": len(now), "max_point_diff_cm": worst, "base_own_spread_cm": spread}, limit,
          note="output 1 at rest, this build against the build before note 28 (each run of it given), the same "
               "scene, no insert; builds are not byte-stable from run to run (accept_v02b note 6)")


def c1_insert_on_a_bent_lock():
    lid = ID[BENT_LOCK]
    row = alib.rows(node, ga.NODE_SPINES_MEASURED)[lid]
    K = ga.lock_handles(node, [lid])[lid]["count"]
    ga.set_points(node, {lid: [list(map(float, h)) for h in alib.bend(row, K, 2.0, U)]}, space="frame")
    node.cook()
    h_before = hair()
    spine_before = alib.rows(node, ga.NODE_SPINES)[lid]["P"].copy()
    sh = ga.lock_handles(node, [lid])[lid]["shares"]
    share = 0.5 * (sh[1] + sh[2])
    res, n, label = steps(lambda: ga.insert_handle(node, lid, share=share))
    node.cook()
    dp, got = spine_check(lid)
    moved = float(np.linalg.norm(got["P"] - spine_before, axis=1).max() * U)
    h_after = hair()
    others = same_strands({k: v for k, v in h_before.items() if k != lid}, h_after)
    lk = ga.read_data(node).lock(lid)
    ok = (n == 1 and label == config.UNDO_SPINE["insert"] and dp <= NETWORK_CM and others == 0.0
          and len(lk.shares) == K + 1 and lk.handles == K + 1 and moved <= res["gap_cm"] + NETWORK_CM)
    C.add("c1_insert_bent_lock", ok, {"lock": BENT_LOCK, "handles": [K, K + 1], "share": share, "index": res["index"],
                                      "undo_steps": n, "label": label, "spine_vs_logic_cm": float("%.3g" % dp),
                                      "gap_cm": round(res["gap_cm"], 4), "spine_moved_cm": round(moved, 4),
                                      "other_locks_max_move_cm": others, "message": res["message"]},
          {"spine_vs_logic_cm": NETWORK_CM, "other_locks_max_move_cm": 0.0},
          note="a bent lock (tip 2 cm) gets a handle halfway between handles 1 and 2: one undo step, the network's "
               "spine = logic.edited_spine with the shares, the other locks' hair byte-equal, the spine moved no more "
               "than the reported gap")
    # undo puts the data back
    hou.undos.performUndo()
    back = ga.read_data(node).lock(lid)
    C.add("c1b_undo_insert", back.shares == [] and back.handles != K + 1,
          {"shares": back.shares, "handles": back.handles}, None, note="Ctrl + Z after the insert")
    hou.undos.performRedo()
    # delete it again: the lock as before the insert, the hair byte-equal to before
    k_new = res["index"]
    res2, n2, label2 = steps(lambda: ga.remove_handles(node, {lid: [k_new]}))
    node.cook()
    h_del = hair()
    back = ga.read_data(node).lock(lid)
    same = same_strands(h_before, h_del)
    C.add("c2_delete_the_inserted_handle", n2 == 1 and label2 == config.UNDO_SPINE["remove_handles"]
          and back.shares == [] and same == 0.0,
          {"undo_steps": n2, "label": label2, "shares": back.shares, "handles": back.handles,
           "hair_vs_before_insert_cm": same, "message": res2["message"]}, 0.0,
          note="removing the inserted handle gives the lock as it was (even shares, the same handles): the hair "
               "byte-equal to before the insert")
    # refused: root, tip, too close, below the minimum; nothing written
    refused = {}
    for tag, fn in (("root", lambda: ga.remove_handles(node, {lid: [0]})),
                    ("tip", lambda: ga.remove_handles(node, {lid: [K - 1]})),
                    ("near_a_handle", lambda: ga.insert_handle(node, lid, share=sh[1] + 0.001)),
                    ("below_min", lambda: ga.remove_handles(node, {lid: list(range(1, K - 1))}))):
        n0 = len(hou.undos.undoLabels())
        try:
            fn()
            refused[tag] = "written"
        except ValueError as e:
            refused[tag] = str(e) if len(hou.undos.undoLabels()) == n0 else "raised after writing"
    C.add("c3_refusals_write_nothing", all(v not in ("written", "raised after writing") for v in refused.values()),
          refused, None)
    restore()


def c4_uneven_tilt_width_and_count():
    lid = ID[TILT_LOCK]
    K = ga.lock_handles(node, [lid])[lid]["count"]
    ga.set_tilt(node, {lid: {2: 0.6, 3: 0.2}})
    ga.set_section(node, {lid: {3: 1.4}}, "width")
    sh = ga.lock_handles(node, [lid])[lid]["shares"]
    share = sh[2] + 0.3 * (sh[3] - sh[2])
    res = ga.insert_handle(node, lid, share=share)
    node.cook()
    lk = ga.read_data(node).lock(lid)
    dp, got = spine_check(lid)
    # the network's per-point width factor (edit_section) against logic.section_at with the shares
    sp = node.node(ga.NODE_SPINES).geometry()
    pr = next(p for p in sp.prims() if p.intAttribValue("lock_id") == lid)
    wf = np.array([v.point().floatAttribValue("edit_wf") for v in pr.vertices()])
    P = np.array([v.point().position() for v in pr.vertices()])
    S = logic.arc_lengths(P)
    S = S / S[-1]
    dw = float(np.abs(wf - logic.section_at(lk.widths, S, lk.shares)).max())
    C.add("c4_uneven_width_network_equals_logic", dw <= VEX_EPS and dp <= NETWORK_CM,
          {"lock": TILT_LOCK, "handles": [K, K + 1], "shares": [round(s, 4) for s in lk.shares],
           "edit_wf_vs_logic": float("%.3g" % dw), "spine_vs_logic_cm": float("%.3g" % dp),
           "tilt_at_new_handle": lk.tilt[res["index"]], "width_at_new_handle": lk.widths[res["index"]],
           "gap_cm": round(res["gap_cm"], 4)},
          {"edit_wf_vs_logic": VEX_EPS, "spine_vs_logic_cm": NETWORK_CM},
          note="a tilted lock with a handle width gets a handle between handles 2 and 3: the network's width factor "
               "per spine point = logic.section_at(widths, share, shares)")
    # "auto": even again, the tilts by share, the shape held within the reported gap
    res2 = ga.set_handle_count(node, [lid], None)
    lk2 = ga.read_data(node).lock(lid)
    C.add("c5_auto_spaces_evenly_again", lk2.shares == [] and len(lk2.tilt) in (0, len(ga.lock_handles(node, [lid])[lid]["shares"])),
          {"shares": lk2.shares, "handles": lk2.handles, "gap_cm": res2.get("gap_cm"), "message": res2["message"]}, None)
    restore()


def c6_vex_tilt_rule():
    """The network's tilt_at_s against logic.tilt_at with knots, through a scratch wrangle (accept_v02b t2's way)."""
    from tools.fx.grooming import build_hda
    geo_node = hou.node("/obj").createNode("geo", "n28_vex_probe")
    w = geo_node.createNode("attribwrangle")
    w.parm("class").set(0)      # detail
    rng = np.random.default_rng(28)
    cases = []
    worst = 0.0
    for K in (4, 6, 9, 12):
        t = rng.normal(size=K) * 0.5
        s = np.sort(rng.random(K - 2)) * 0.9 + 0.05
        knots = np.concatenate([[0.0], s, [1.0]])
        u = np.linspace(0, 1, 101)
        code = build_hda.VEX_TILT_FN + "float tl[] = array(%s); float sh[] = array(%s); float out[];\n" % (
            ", ".join("%.17g" % x for x in t), ", ".join("%.17g" % x for x in knots)) + \
            "for (int i = 0; i <= 100; i++) append(out, tilt_at_s(tl, sh, i / 100.0));\nf[]@out = out;\n" \
            "float e[]; for (int i = 0; i <= 100; i++) append(e, tilt_at_s(tl, array(), i / 100.0)); f[]@even = e;\n"
        w.parm("snippet").set(code)
        w.cook(force=True)
        g = w.geometry()
        got = np.array(g.floatListAttribValue("out"))
        even = np.array(g.floatListAttribValue("even"))
        d1 = float(np.abs(got - logic.tilt_at(t, u, knots)).max())
        d2 = float(np.abs(even - logic.tilt_at(t, u)).max())
        worst = max(worst, d1, d2)
        cases.append({"K": K, "uneven": float("%.3g" % d1), "even": float("%.3g" % d2)})
    geo_node.destroy()
    C.add("c6_vex_tilt_at_s_equals_logic", worst <= VEX_EPS, cases, VEX_EPS)


C.run("n0_no_insert_same_groom_as_before", base_compare)
C.run("c1_insert_bent_lock", c1_insert_on_a_bent_lock)
C.run("c4_uneven_width_network_equals_logic", c4_uneven_tilt_width_and_count)
C.run("c6_vex_tilt_at_s_equals_logic", c6_vex_tilt_rule)
C.add("g1_ctrl_click_and_del_in_the_viewport", "not_here", None, None,
      note="GUI only with the lead's OK (viewer state: Ctrl + click on a picked lock's guide, Del with handles picked)")
C.write(done=True)
print("passed", all(i["pass"] is not False for i in C.items))
