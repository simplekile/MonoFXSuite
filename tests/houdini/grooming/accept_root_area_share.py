"""Root areas with overlap on: a Spread 0 Share lock's root handle (t160, 077's addition), one scene in its own process
(accept_v03.py step `root area`):

    hython accept_root_area_share.py <suite> <scene.hiplc> <out.json>

Every lock is put on the rule's defaults (Share, Spread 0) and split by the rule, so locks overlap and add.
Then one lock's root handle moves 0.3 cm, twice (out and back), and per move:
1. the locks the loop cooks again: the moved lock, plus a lock whose whorl changed. A Share lock moving over another
   lock's oval changes nothing of that lock's hair (Share adds), so its cache key must stay: the key's `oval_ctx` read
   every owner round the oval and recooked each lock the moved one crossed;
2. after the moves every lock's strands (points and counts) are byte for byte what a fresh cook of the whole groom gives
   (the per-lock cache dropped): what stayed cached is what the rule makes now.
Two locks: Helen's hair_back_08 (in a whorl: the whorl's locks cook with it) and the first lock in no whorl that
shares skin (it cooks alone).
Run single-threaded (accept_v03's jobs are): the per-lock loop is chaotic in the last bit across threads.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import traceback

SUITE, SCENE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402

import accept_lib as alib  # noqa: E402

R: dict = {"suite": SUITE, "scene": SCENE, "moves": []}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


try:
    import numpy as np
    ga, node = alib.open_scene(SUITE, SCENE)
    from apps.houdini import grooming_masks
    from tools.fx.grooming import model
    U = float(node.evalParm("unit_cm"))
    out1 = node.parent().createNode("null", "share_out1")
    out1.setInput(0, node, 1)

    def per_lock() -> dict:
        out1.cook(force=True)
        g = out1.geometry()
        P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
        lid = np.frombuffer(g.primIntAttribValuesAsString("lock_id"), np.int32)
        vprim, vpoint = grooming_masks._vertex_tables(g)
        order = np.argsort(vprim, kind="stable")
        counts = np.bincount(vprim, minlength=len(lid))
        starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
        vp = vpoint[order]
        out = {}
        for k in np.unique(lid):
            prims = np.nonzero(lid == k)[0]
            idx = np.concatenate([vp[starts[i]:starts[i] + counts[i]] for i in prims])
            h = hashlib.sha1(P[idx].tobytes())
            h.update(counts[prims].astype(np.int32).tobytes())
            out[int(k)] = h.hexdigest()[:16]
        return out

    def cooked() -> list[int]:
        g = ga._inner(node, "lock_keys").geometry()
        ids = g.primIntAttribValues("lock_id")
        grows = g.primIntAttribValues("grows") if g.findPrimAttrib("grows") else [1] * len(ids)
        held = g.primIntAttribValues("cached")
        return sorted(int(i) for i, w, c in zip(ids, grows, held) if w and not c)

    def whorls() -> dict:
        """{lock: its whorl centre} of the split (a lock joining, leaving or whose centre moves recooks: real)."""
        f = node.parm(ga.PARM_REGIONS).evalAsGeometry()
        if f.findGlobalAttrib(ga.ATTR_WHORL_LOCKS) is None:
            return {}
        ids, cs = f.attribValue(ga.ATTR_WHORL_LOCKS), f.attribValue(ga.ATTR_WHORL_CENTRES)
        return {int(i): tuple(cs[3 * k:3 * k + 3]) for k, i in enumerate(ids)}

    d = ga.read_data(node)
    for lk in d.locks:
        lk.overrides = {k: v for k, v in lk.overrides.items() if k not in ("root_spread_cm", "overlap_strength", "overlap_edge",
                                                                       "overlap_stack")}
    ga.write_data(node, d, "accept overlap on")
    with hou.undos.group("accept split"):
        ga.update_regions(node, ga.read_data(node), model.ALL_LOCKS, full=True)
    d = ga.read_data(node)
    f = node.parm(ga.PARM_REGIONS).evalAsGeometry()
    own = f.pointIntListAttribValues(ga.ATTR_LOCK_OWNERS)
    R["shared_prims"] = sum(1 for o in own if len(o) > 1)
    names = {lk.name: lk.id for lk in d.locks if not lk.excluded}
    by_id = {v: k for k, v in names.items()}
    first = next((n for n in ("hair_back_08", "hair_top_35") if n in names), sorted(names)[len(names) // 2])
    # and a lock in no whorl that shares skin: its move must cook it alone
    w = whorls()
    shared = {o for ol in own if len(ol) > 1 for o in ol}
    other = next((by_id[i] for i in sorted(shared) if i not in w and by_id.get(i) and by_id[i] != first), None)
    R["locks_moved"] = [n for n in (first, other) if n]
    d0 = per_lock()
    save()

    for name in R["locks_moved"]:
        lid = names[name]
        for sign in (1.0, -1.0):         # out and back: the second move lands on the lock's own saved cache
            w0 = whorls()
            h = ga.lock_handles(node, [lid])[lid]
            pts = [list(map(float, p)) for p in h["points"]]
            ax = h["axes"][1]
            pts[0] = [pts[0][i] + sign * ax[i] * 0.3 / U for i in range(3)]
            ga.update_regions.last = {}
            t = time.perf_counter()
            ga.set_points(node, {lid: pts})
            node.cook()
            s = time.perf_counter() - t
            again = cooked()
            w1 = whorls()
            wch = sorted(k for k in set(w0) | set(w1) if w0.get(k) != w1.get(k))
            R["moves"].append({
                "lock": name, "id": lid, "sign": sign, "edit_s": round(s, 3), "cooked": again, "whorl_changed": wch,
                "regions": {k: (ga.update_regions.last or {}).get(k) for k in ("mode", "points", "locks", "s")},
                "extra": [i for i in again if i != lid and i not in wch]})
            save()
    inc = per_lock()
    ga.hair_cache().drop_node(node.sessionId())
    node.cook(force=True)
    fresh = per_lock()
    R["differ_from_fresh"] = sorted(k for k in set(inc) | set(fresh) if inc.get(k) != fresh.get(k))
    R["differ_from_start"] = sorted(k for k in set(inc) | set(d0) if inc.get(k) != d0.get(k))
    R["locks"] = len(fresh)
    R["final"] = fresh
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
save()
print(json.dumps({k: v for k, v in R.items() if k != "suite"}, indent=1, default=str))
