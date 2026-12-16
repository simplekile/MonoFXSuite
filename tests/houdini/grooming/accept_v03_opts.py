"""v0.3 acceptance (accept_v03.py), from B2's sandbox t109_opts.py: every effect option and influence the earlier runs did not cook, on Helen fresh (output 1, rest), each
checked against what it should do. One lock (hair_back_05) unless the case says otherwise; each case starts from the
base stack.

usage: hython accept_v03_opts.py <suite> <scene> <out.json> [--cases a,b] [--save <dir>]
"""
import json
import sys
import traceback

SUITE, SCENE, OUT = sys.argv[1:4]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")
import hou  # noqa: E402,F401
import numpy as np  # noqa: E402

import accept_lib as alib  # noqa: E402

R = {"cases": {}}
ga, node = alib.open_scene(SUITE, SCENE)
alib.fresh(ga, node)
UNIT = float(node.evalParm("unit_cm"))
NET = node.parent()
rd = NET.createNode("object_merge", "t_rest")
rd.parm("objpath1").set(node.node("GROOM_REST").path())
D0 = ga.read_data(node)
NAMES = {lk.name: lk.id for lk in D0.locks}
GROUPS = {lk.id: lk.group for lk in D0.locks}
LOCK = NAMES["hair_back_05"]


def strands():
    rd.cook(force=True)
    g = rd.geometry()
    P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(np.float64)
    nv = np.array([p.numVertices() for p in g.prims()])
    p0 = np.concatenate([[0], np.cumsum(nv)[:-1]])
    lid = np.array(g.primIntAttribValues("lock_id"))
    return P, p0, nv, lid


def length(P, a, n):
    s = P[a:a + n]
    return float(np.linalg.norm(np.diff(s, axis=0), axis=1).sum()) * UNIT


BASE = strands()


SAVE = sys.argv[sys.argv.index("--save") + 1] if "--save" in sys.argv else ""     # npz of LOCK's points per case
CASES = sys.argv[sys.argv.index("--cases") + 1].split(",") if "--cases" in sys.argv else None


def run(name, *effects, lock_sel=None, check=None):
    if CASES and name not in CASES:
        return
    d = ga.read_data(node)
    for kind, kw in effects:
        if kind == "mask":
            e = d.effects[-1]
            d.add_effect_mask(e.id, **kw)
        else:
            d.add_effect(kind, **kw)
    ga.write_data(node, d, "t109 " + name)
    row = {}
    try:
        P, p0, nv, lid = strands()
        errs = alib.node_errors(node)
        Pb, p0b, nvb, lidb = BASE
        changed = sorted({int(lid[i]) for i in range(len(p0)) if i >= len(p0b) or nv[i] != nvb[i] or lid[i] != lidb[i]
                          or not np.array_equal(P[p0[i]:p0[i] + nv[i]], Pb[p0b[i]:p0b[i] + nvb[i]])}) \
            if len(p0) == len(p0b) else "strand count changed"
        import hashlib
        row = {"errors": errs[:3], "strands": int(len(p0)), "base_strands": int(len(p0b)), "locks_changed": changed,
               "sha1": hashlib.sha1(P.astype(np.float32).tobytes()).hexdigest()[:12],
               "sha1_lock": hashlib.sha1(b"".join(P[p0[i]:p0[i] + nv[i]].astype(np.float32).tobytes()
                                                  for i in np.flatnonzero(lid == LOCK))).hexdigest()[:12]}
        if check:
            row.update(check(P, p0, nv, lid))
        if SAVE:
            sel = np.flatnonzero(lid == LOCK)
            np.savez_compressed(f"{SAVE}/{name}.npz", P=np.concatenate([P[p0[i]:p0[i] + nv[i]] for i in sel]),
                                nv=nv[sel])
    except Exception:
        row["exception"] = traceback.format_exc()[-800:]
    R["cases"][name] = row
    print(name, json.dumps(row)[:600], flush=True)
    ga.write_data(node, D0, "t109 back")
    json.dump(R, open(OUT, "w"), indent=1)


def one(lid_):
    return {"scope": "locks", "locks": [lid_]}


def moves_by_share(P, p0, nv, lid, cut):
    """Per strand of LOCK with the same points as before: the largest move (cm) of points before / after share `cut`
    of the strand (by point index)."""
    Pb, p0b, nvb, _ = BASE
    before, after = 0.0, 0.0
    for i in np.flatnonzero(lid == LOCK):
        if nv[i] != nvb[i]:
            continue
        d = np.linalg.norm(P[p0[i]:p0[i] + nv[i]] - Pb[p0b[i]:p0b[i] + nvb[i]], axis=1) * UNIT
        u = np.arange(nv[i]) / max(nv[i] - 1, 1)
        before = max(before, float(d[u < cut].max()) if (u < cut).any() else 0.0)
        after = max(after, float(d[u > cut + 0.1].max()) if (u > cut + 0.1).any() else 0.0)
    return before, after


def arc_moves(P, p0, nv, lid, cm):
    """Largest move (cm) of LOCK's points within `cm` of arc length from the root, and past cm + 1."""
    Pb, p0b, nvb, _ = BASE
    near, far = 0.0, 0.0
    for i in np.flatnonzero(lid == LOCK):
        if nv[i] != nvb[i]:
            continue
        b = Pb[p0b[i]:p0b[i] + nvb[i]]
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(b, axis=0), axis=1))]) * UNIT
        d = np.linalg.norm(P[p0[i]:p0[i] + nv[i]] - b, axis=1) * UNIT
        near = max(near, float(d[s <= cm].max()))
        if (s > cm + 1).any():
            far = max(far, float(d[s > cm + 1].max()))
    return near, far


def lock_lengths(P, p0, nv, lid, k=LOCK):
    return np.array([length(P, p0[i], nv[i]) for i in np.flatnonzero(lid == k)])


BL = lock_lengths(*BASE)


def moved_share(P, p0, nv, lid):
    Pb, p0b, nvb, _ = BASE
    idx = np.flatnonzero(lid == LOCK)
    m = [not (nv[i] == nvb[i] and np.array_equal(P[p0[i]:p0[i] + nv[i]], Pb[p0b[i]:p0b[i] + nvb[i]])) for i in idx]
    return float(np.mean(m))


def kink_amp(P, p0, nv, lid):
    """Median over LOCK's strands of the strand's p95 move (cm)."""
    Pb, p0b, nvb, _ = BASE
    v = []
    for i in np.flatnonzero(lid == LOCK):
        if nv[i] == nvb[i]:
            v.append(np.percentile(np.linalg.norm(P[p0[i]:p0[i] + nv[i]] - Pb[p0b[i]:p0b[i] + nvb[i]], axis=1), 95))
    return float(np.median(v)) * UNIT if v else -1.0


try:
    # ---- influence: ramps (share and cm), amount, variation, group scope, fill masks ----
    run("ramp_share_0_until_half", ("kink", dict(one(LOCK), ramp={"unit": "share", "keys": [[0, 0], [0.5, 0], [0.6, 1],
                                                                                              [1, 1]]})),
        check=lambda *a: dict(zip(("move_before_0.5_cm", "move_after_0.6_cm"), moves_by_share(*a, 0.5))))
    run("ramp_cm_0_first_5cm", ("kink", dict(one(LOCK), ramp={"unit": "cm", "keys": [[0, 0], [5, 0], [6, 1]]})),
        check=lambda *a: dict(zip(("move_first_5cm", "move_past_6cm"), arc_moves(*a, 5.0))))
    # lock_strands: the lock's own count, the band's n (accept_v03 rules): a fixed 3040 was hair_back_05 before Root area
    run("amount_half", ("kink", dict(one(LOCK), amount=0.5)),
        check=lambda *a: {"moved_share": moved_share(*a), "lock_strands": int(np.count_nonzero(a[3] == LOCK))})
    amp_full = {}
    run("kink_full", ("kink", one(LOCK)), check=lambda *a: amp_full.setdefault("v", {"p95_move_median_cm": kink_amp(*a)}))
    run("opacity_half", ("kink", dict(one(LOCK), opacity=0.5)),
        check=lambda *a: {"p95_move_median_cm": kink_amp(*a)})
    run("variation_1", ("kink", dict(one(LOCK), variation=1.0)),
        check=lambda *a: {"p95_move_median_cm": kink_amp(*a)})
    grp = GROUPS[LOCK]
    run("scope_group", ("kink", {"scope": "group", "group": grp}),
        check=lambda P, p0, nv, lid: {"group": grp, "group_locks": sorted(k for k, g in GROUPS.items() if g == grp)})
    run("fill_mask_0", ("kink", one(LOCK)), ("mask", {"kind": "fill", "value": 0.0}))
    run("fill_mask_half", ("kink", one(LOCK)), ("mask", {"kind": "fill", "value": 0.5}),
        check=lambda *a: {"p95_move_median_cm": kink_amp(*a)})
    run("fill_mask_multiply_0", ("kink", one(LOCK)), ("mask", {"kind": "fill", "value": 1.0}),
        ("mask", {"kind": "fill", "value": 0.0, "mode": "multiply"}))
    # ---- Length ----
    run("length_set_10cm_cut", ("length", dict(one(LOCK), params={"mode": "set", "value": 10.0})),
        check=lambda *a: {"len_cm_min_med_max": [float(x) for x in np.percentile(lock_lengths(*a), [0, 50, 100])]})
    run("length_add_2cm", ("length", dict(one(LOCK), params={"mode": "add", "value": 2.0})),
        check=lambda *a: {"added_cm_median": float(np.median(lock_lengths(*a) - BL))})
    run("length_subtract_2cm", ("length", dict(one(LOCK), params={"mode": "subtract", "value": 2.0})),
        check=lambda *a: {"added_cm_median": float(np.median(lock_lengths(*a) - BL))})
    run("length_scale_half", ("length", dict(one(LOCK), params={"mode": "multiply", "value": 0.5, "method": "scale"})),
        check=lambda *a: {"ratio_min_max": [float((lock_lengths(*a) / BL).min()), float((lock_lengths(*a) / BL).max())]})
    run("length_random_0.5_1", ("length", dict(one(LOCK), params={"random_min": 0.5, "random_max": 1.0})),
        check=lambda *a: {"ratio_min_med_max": [float(x) for x in np.percentile(lock_lengths(*a) / BL, [0, 50, 100])]})
    run("length_cull_below_median", ("length", dict(one(LOCK), params={"cull_below_cm": float(np.median(BL))})),
        check=lambda P, p0, nv, lid: {"kept": int((lid == LOCK).sum()), "before": int(len(BL)),
                                       "shortest_kept_cm": float(lock_lengths(P, p0, nv, lid).min()),
                                       "asked_cm": float(np.median(BL))})
    # ---- Frizz options ----
    run("frizz_random_freq_tip_bias", ("frizz", dict(one(LOCK), params={"random_frequency": 0.5, "tip_bias": 2.0,
                                                                          "amplitude": 0.004, "value": 1.0})),
        check=lambda *a: dict(zip(("move_before_0.3_cm", "move_after_0.4_cm"), moves_by_share(*a, 0.3))))
    # ---- Curl options ----
    run("curl_axis", ("curl", dict(one(LOCK), params={"direction": "axis", "axis": [1, 0, 0]})))
    run("curl_phase_random_1", ("curl", dict(one(LOCK), params={"phase_random": 1.0})))
    run("curl_radius_ramp_turns_ramp", ("curl", dict(one(LOCK), params={
        "radius_ramp": {"unit": "share", "keys": [[0, 0.2], [1, 1]]},
        "turns_ramp": {"unit": "cm", "keys": [[0, 1], [20, 0.5]]}})))
    # ---- Bend options ----
    for ax in ("lock_width", "lock_thick", "random"):
        run("bend_" + ax, ("bend", dict(one(LOCK), params={"axis": ax, "angle_deg": 40.0})),
            check=lambda *a: dict(zip(("move_before_0.1_cm", "move_after_0.2_cm"), moves_by_share(*a, 0.1))))
    run("bend_start_half_stiffness", ("bend", dict(one(LOCK), params={"angle_deg": 40.0, "start": 0.5,
                                                                      "stiffness": {"unit": "share", "keys": [[0, 1], [1, 0.3]]}})),
        check=lambda *a: dict(zip(("move_before_0.45_cm", "move_after_0.55_cm"), moves_by_share(*a, 0.45))))
    run("bend_negative", ("bend", dict(one(LOCK), params={"angle_deg": -30.0})))
    # ---- Clump options ----
    run("clump_stray_crossover", ("clump", dict(one(LOCK), params={"stray_amount": 0.5, "stray_rate": 0.3,
                                                                    "crossover": 0.4, "preserve_length": False,
                                                                    "blend": 1.0})))
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
json.dump(R, open(OUT, "w"), indent=1)
