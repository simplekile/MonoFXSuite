"""Root areas ("Territory" in the code) W2 acceptance (docs/plans/grooming_territory.md), one older scene in its own
process (accept_v03.py step `territory`, single-threaded for the byte compares):

    hython accept_territory.py <suite> <scene.hiplc> <out.json>

1. The bake (`grooming_territory.bake`, what the first region edit after opening an older scene runs first): outputs 0
   and 1 byte-equal (P, every attribute, topology) to the scene as saved, owner sets 0 prims different, each lock its
   hidden frozen skin, Root spread no limit; `differ` = prims whose owners the full rule would give otherwise (an
   older split's).
2. Edits after the bake (Width, a handle, Root spread 1 cm, Exclusive): each local split equals the full rule (owner
   lists) on every prim the full rule agrees with the baked split, so prims whose owner SET is off the rule after an edit <= the
   bake's `differ` (the owners' order may stay the saved split's where nothing was decided again: `order_off_rule`).
3. Lock c's frozen skin (no edit before touched c: Root spread no limit, Exclusive off): a brush on it is refused and
   changes nothing (the user dropped Territory layers, 2026-12-08); a Width edit of c keeps every prim c held (its
   old skin stays, its new root area is added).
4. Root spread 0 on c trims its old skin to its root area: every prim c holds is in its reach (`territory_reach`), it
   holds fewer prims, and prims off the full rule stay at most the bake's `differ`.
5. Undo of the six edits: outputs and owners back to the baked scene's.
6. Roots laid on the oval (t154 fx1): the scene on the rule (not baked, every lock Spread 0): no two roots of a lock
   closer than 0.02 cm and none outside its oval (whorl roots included); a lock drawn at the scalp's front edge (its
   oval hangs past it): the same, and its count = density x the scalp inside its oval; two overlapping locks, B
   Exclusive: no root of A inside B's oval.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import traceback

import numpy as np

SUITE, SCENE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402

import accept_lib as alib  # noqa: E402

R: dict = {"suite": SUITE, "scene": SCENE, "steps": []}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


def content_hash(g) -> str:
    """P, every attribute's values and the topology, in bulk (t152's geohash)."""
    h = hashlib.sha1()
    h.update(g.pointFloatAttribValuesAsString("P"))
    for cls, attrs in (("pt", g.pointAttribs()), ("pr", g.primAttribs()), ("vx", g.vertexAttribs()),
                       ("d", g.globalAttribs())):
        for a in sorted(attrs, key=lambda a: a.name()):
            n = a.name()
            h.update(f"{cls}:{n}".encode())
            if cls == "d":
                h.update(repr(g.attribValue(n)).encode())
                continue
            f = {"pt": "point", "pr": "prim", "vx": "vertex"}[cls]
            kind = {hou.attribData.Int: "Int", hou.attribData.Float: "Float", hou.attribData.String: "String"}[a.dataType()]
            if a.isArrayType():
                h.update(repr(getattr(g, f"{f}{kind}ListAttribValues")(n)).encode())
            elif kind == "String":
                h.update(repr(getattr(g, f"{f}StringAttribValues")(n)).encode())
            else:
                h.update(getattr(g, f"{f}{kind}AttribValuesAsString")(n))
    h.update(str(g.intrinsicValue("vertexcount")).encode())
    return h.hexdigest()[:16]


try:
    ga, node = alib.open_scene(SUITE, SCENE)
    from apps.houdini import grooming_territory as gt
    from tools.fx.grooming import logic
    nul = node.parent().createNode("null", "accept_territory_out1")
    nul.setInput(0, node, 1)
    U = float(node.evalParm("unit_cm"))

    def owner_lists():
        f = node.parm(ga.PARM_REGIONS).evalAsGeometry()
        return [list(o) for o in f.pointIntListAttribValues(ga.ATTR_LOCK_OWNERS)] if f is not None else []

    def full_rule():
        p = gt.parts(node, ga.read_data(node), node.parm(ga.PARM_REGIONS).evalAsGeometry())
        reach = logic.territory_reach(p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"],
                                      p["spread"], p["adjacency"])
        return logic.territory_owners(p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"],
                                      reach, p["take"], p["strength"], p["mask"])[0]

    def snap(label):
        node.cook(force=True)
        nul.cook(force=True)
        f = node.parm(ga.PARM_REGIONS).evalAsGeometry()
        return {"step": label, "out0": content_hash(node.geometry(0)), "out1": content_hash(nul.geometry()),
                "rule": ga.region_rule(f) if f is not None else None, "owners": owner_lists()}

    def short(s):
        return {k: v for k, v in s.items() if k != "owners"}

    def compare(a, b):
        oa, ob = a["owners"], b["owners"]
        return {"out0_same": a["out0"] == b["out0"], "out1_same": a["out1"] == b["out1"],
                "owner_sets_differ": sum(1 for x, y in zip(oa, ob) if set(x) != set(y)) + abs(len(oa) - len(ob))}

    def setting(lid, key, val):
        d = ga.read_data(node)
        d.lock(lid).overrides[key] = val
        ga.write_data(node, d, "accept " + key)

    def handle(lid, dy):
        pts = [list(map(float, p)) for p in ga.lock_handles(node, [lid])[lid]["points"]]
        pts[len(pts) // 2][1] += dy / U
        ga.set_points(node, {lid: pts})

    data = ga.read_data(node)
    R["schema_bake_flag"] = data.territory_bake
    saved = snap("saved")
    R["steps"].append(short(saved))
    t = time.perf_counter()
    with hou.undos.group("accept bake"):
        ga.update_regions(node, data, set())
    R["bake_call_s"] = round(time.perf_counter() - t, 3)
    R["bake"] = dict(gt.bake.last)
    baked = snap("baked")
    R["steps"].append(short(baked))
    R["baked_vs_saved"] = compare(saved, baked)
    d2 = ga.read_data(node)
    R["after_bake"] = {"flag": d2.territory_bake, "territory_layers": len(d2.territory_layers()),
                       "spread_unlimited": sum(1 for lk in d2.locks if lk.overrides.get("spread_cm") == -1),
                       "locks": len(d2.locks),
                       # an excluded lock owns nothing in the old split, so nothing is baked for it (t158)
                       "baked_locks": sum(1 for lk in d2.locks if not lk.excluded)}
    R["baked_vs_full_rule"] = sum(1 for a, b in zip(baked["owners"], full_rule()) if set(a) != set(b))
    save()
    locks = [lk for lk in d2.locks if not lk.excluded]
    a, b = locks[len(locks) // 3], locks[2 * len(locks) // 3]
    c = next(lk for lk in (locks[len(locks) // 2], *locks) if lk.id not in (a.id, b.id))
    R["lock_a"], R["lock_b"], R["lock_c"] = a.name, b.name, c.name
    for label, fn in (("width a", lambda: setting(a.id, "width_mult", 1.1)),
                      ("handle b", lambda: handle(b.id, 0.4)),
                      ("spread a 1cm", lambda: setting(a.id, "spread_cm", 1.0)),
                      ("take b", lambda: setting(b.id, "territory_take", 1.0))):
        t = time.perf_counter()
        fn()
        s = snap(label)
        s["s"] = round(time.perf_counter() - t, 3)
        s["regions"] = {k: v for k, v in dict(ga.update_regions.last).items() if k in ("mode", "points", "locks", "s")}
        full = full_rule()
        s["off_rule"] = sum(1 for x, y in zip(s["owners"], full) if set(x) != set(y))
        s["order_off_rule"] = sum(1 for x, y in zip(s["owners"], full) if list(x) != list(y))
        R["steps"].append(short(s))
        save()
    from apps.houdini import grooming_masks as gm
    d3 = ga.read_data(node)
    frozen = [m for m in d3.masks if m.parent is not None and (d3.mask(m.parent) or m).kind == "territory"
              and c.id in (d3.mask(m.parent).locks or ())]
    s0 = snap("before c")
    P = np.frombuffer(node.parm(ga.PARM_REGIONS).evalAsGeometry().pointFloatAttribValuesAsString("P"),
                      np.float32).reshape(-1, 3)
    root = np.asarray(gt.parts(node, d3)["roots"][c.id], np.float32)
    refused = None
    if frozen:
        try:
            gm.mask_stroke(node, frozen[0].id, [list(map(float, root))], radius_cm=1.0, value=0.0)
            refused = False
        except ValueError as exc:
            refused = str(exc)
    s = snap("brush on c's frozen skin")
    R["frozen_skin"] = {"layers": len(frozen), "refused": refused, "unchanged": compare(s0, s)}
    save()

    def held(own):
        return {i for i, o in enumerate(own) if c.id in o}

    for label, key, val in (("width c", "width_mult", 1.15), ("root spread c 0", "spread_cm", 0.0)):
        before = snap("before " + label)
        t = time.perf_counter()
        setting(c.id, key, val)
        s = snap(label)
        s["s"] = round(time.perf_counter() - t, 3)
        s["regions"] = {k: v for k, v in dict(ga.update_regions.last).items() if k in ("mode", "points", "locks", "s")}
        hb, ha = held(before["owners"]), held(s["owners"])
        s["c_prims"] = [len(hb), len(ha)]
        s["c_lost"] = len(hb - ha)
        s["c_gained"] = len(ha - hb)
        s["off_rule"] = sum(1 for x, y in zip(s["owners"], full_rule()) if set(x) != set(y))
        if key == "spread_cm":
            p = gt.parts(node, ga.read_data(node), node.parm(ga.PARM_REGIONS).evalAsGeometry())
            reach = logic.territory_reach(p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"],
                                          p["spread"], p["adjacency"], only=[c.id])[c.id]
            s["c_outside_root_area"] = len(ha - set(int(i) for i in reach))
            R["spread_zero"] = short(s)
        else:
            R["shape_edit"] = short(s)
        R["steps"].append(short(s))
        save()
    for _ in range(6):
        hou.undos.performUndo()
    back = snap("undo x6")
    R["steps"].append(short(back))
    R["undo_vs_baked"] = compare(baked, back)
    R["errors"] = alib.node_errors(node)[:6]
    save()

    # 6. Roots laid on the oval (t154 fx1, lead 077 2026-12-08): the scene on the rule (not baked, every lock Spread 0)
    def roots_by_lock():
        """{lock id: roots (N, 3)} from output 0 (rest), its packed prims unpacked, nothing selected."""
        g = node.geometry(0)
        ids = g.primIntAttribValues("lock_id")
        out: dict = {}
        for k, pr in enumerate(g.prims()):
            prims = [pr]
            xf = None
            if isinstance(pr, hou.PackedPrim):
                prims, xf = pr.getEmbeddedGeometry().prims(), pr.fullTransform()
            for c in prims:
                if isinstance(c, hou.Face) and c.numVertices() > 0:
                    p0 = c.vertex(0).point().position()
                    out.setdefault(int(ids[k]), []).append(tuple(p0 * xf if xf is not None else p0))
        return {k: np.asarray(v, dtype=float) for k, v in out.items()}

    def close_pairs(r, lim_cm=0.02):
        if len(r) < 2:
            return 0
        d = np.sqrt(((r[:, None, :] - r[None, :, :]) ** 2).sum(-1)) * U
        return int(((d < lim_cm).sum() - len(r)) // 2)

    def outside(r, lid, p):
        return int(sum(logic.oval_distance(tuple(x), tuple(p["roots"][lid]), p["radii"][lid]) > 1 + 1e-6 for x in r))

    def skin_in_oval_cm2(lid, p, k=6, minus=None):
        """The fine scalp's area inside the lock's oval (each prim's share by k x k points over it), less what lies in
        lock `minus`'s oval."""
        root, fp = tuple(p["roots"][lid]), p["radii"][lid]
        scalp = p["scalp"]
        reach = 1.2 * max(fp.sa, fp.sb)
        cs = np.asarray(p["centroids"], dtype=float)
        near = np.nonzero(np.sqrt(((cs - np.asarray(root)) ** 2).sum(1)) < reach + 0.02)[0]
        prims = scalp.prims()
        total = 0.0
        for i in near:
            pr = prims[int(i)]
            vs = [np.asarray(v.point().position()) for v in pr.vertices()]
            tris = [(vs[0], vs[j], vs[j + 1]) for j in range(1, len(vs) - 1)]
            for a0, a1, a2 in tris:
                area = 0.5 * np.linalg.norm(np.cross(a1 - a0, a2 - a0))
                inside = n = 0
                for ii in range(k):
                    for jj in range(k - ii):
                        u_, v_ = (ii + 1 / 3) / k, (jj + 1 / 3) / k
                        q = a0 + (a1 - a0) * u_ + (a2 - a0) * v_
                        inside += (logic.oval_distance(tuple(q), root, fp) <= 1
                                   and (minus is None
                                        or logic.oval_distance(tuple(q), tuple(p["roots"][minus]), p["radii"][minus]) > 1))
                        n += 1
                total += area * inside / max(n, 1)
        return total * U * U

    ov: dict = {}
    d6 = ga.read_data(node)
    d6.territory_bake = False
    ga.write_data(node, d6, "accept un-bake")
    for lk in d6.locks:
        lk.overrides.pop("spread_cm", None)
    ga.write_data(node, d6, "accept spread 0")
    ga.split_regions(node)
    ga.select_locks(node, [])
    if node.parm("shot_deform") is not None:      # roots at rest (helen_v01 is saved with Shot deform on)
        ov["shot_deform_was"] = int(node.evalParm("shot_deform"))
        node.parm("shot_deform").set(0)
    # at the scene's own Root pull (helen_v01 0.85: before t154 fx2 fit_root pulled the roots off the layout, 1,008
    # outside their oval and 11,205 pairs < 0.02 cm; now root_pick lays the pull out on the oval)
    ov["root_pull"] = float(node.evalParm("root_pull"))
    node.cook(force=True)
    f6 = node.parm(ga.PARM_REGIONS).evalAsGeometry()
    ov["split_rule"] = ga.region_rule(f6) if f6 is not None else None
    ov["split_ovals"] = len(f6.attribValue(gt.ATTR_OVAL)) if f6 is not None and f6.findGlobalAttrib(gt.ATTR_OVAL) else 0
    p6 = gt.parts(node, ga.read_data(node))
    rb = roots_by_lock()
    ovals = [lid for lid in rb if p6["spread"].get(lid, 0.0) == 0.0 and lid in p6["radii"]]
    ov["locks"] = len(rb)
    ov["oval_locks"] = len(ovals)
    ov["strands"] = int(sum(len(v) for v in rb.values()))
    pairs = {lid: close_pairs(rb[lid]) for lid in ovals}
    outs = {lid: outside(rb[lid], lid, p6) for lid in ovals}
    ov["close_pairs"] = sum(pairs.values())
    ov["close_pairs_worst"] = sorted(((v, k) for k, v in pairs.items() if v), reverse=True)[:5]
    ov["outside"] = sum(outs.values())
    ov["outside_worst"] = sorted(((v, k) for k, v in outs.items() if v), reverse=True)[:5]
    R["oval_roots"] = ov
    save()
    # a drawn lock whose oval hangs past the scalp's edge: the front-most border point of the fine scalp
    scalp = p6["scalp"]
    P6 = np.asarray(scalp.pointFloatAttribValues("P")).reshape(-1, 3)
    cnt: dict = {}
    for pr in scalp.prims():
        vs = [v.point().number() for v in pr.vertices()]
        for i in range(len(vs)):
            e = tuple(sorted((vs[i], vs[(i + 1) % len(vs)])))
            cnt[e] = cnt.get(e, 0) + 1
    border = sorted({a for e, c_ in cnt.items() if c_ == 1 for a in e})
    edge = P6[border[int(np.argmax(P6[border, 2]))]] if border else None
    if edge is not None:
        out_dir = (edge - P6.mean(0)) / np.linalg.norm(edge - P6.mean(0))
        stroke = [(edge + out_dir * (s_ * 0.4 / U) + np.array([0.0, -1.0 / U, 0.0]) * s_).tolist()
                  for s_ in np.arange(8) / 7.0 * 6.0]
        made = ga.draw_lock(node, stroke)
        e_id = made["id"]
        ga.select_locks(node, [])
        node.cook(force=True)
        pe = gt.parts(node, ga.read_data(node))
        re_ = roots_by_lock().get(e_id, np.zeros((0, 3)))
        fp = pe["radii"][e_id]
        dens = float(ga.read_data(node).resolve(e_id).get("density", 0.0))
        on_skin = skin_in_oval_cm2(e_id, pe)
        R["edge_lock"] = {"name": ga.read_data(node).lock(e_id).name, "strands": int(len(re_)),
                          "close_pairs": close_pairs(re_), "outside": outside(re_, e_id, pe),
                          "oval_cm2": round(float(np.pi * fp.sa * fp.sb * U * U), 4), "skin_in_oval_cm2": round(on_skin, 4),
                          "density": dens, "expected": round(dens * on_skin, 1),
                          "root_to_edge_cm": round(float(np.linalg.norm(np.asarray(pe["roots"][e_id]) - edge) * U), 4)}
        save()
    # Exclusive: two overlapping Share locks of one group; B Exclusive -> no root of A inside B's oval
    rng = np.random.default_rng(1)
    g2 = rng.uniform(-1, 1, (300, 2))
    g2 = g2[(g2 ** 2).sum(1) <= 1]
    best = None
    names6 = {lk.id: lk for lk in ga.read_data(node).locks}
    for i, A in enumerate(ovals):
        for B in ovals[i + 1:]:
            if names6[A].group != names6[B].group:
                continue
            ra, rb_ = np.asarray(p6["roots"][A]), np.asarray(p6["roots"][B])
            fa = p6["radii"][A]
            if np.linalg.norm(ra - rb_) > 2 * (fa.sa + p6["radii"][B].sa):
                continue
            pts = ra + np.outer(g2[:, 0] * fa.sa, fa.a) + np.outer(g2[:, 1] * fa.sb, fa.b)
            share = float(np.mean([logic.oval_distance(tuple(x), tuple(rb_), p6["radii"][B]) <= 1 for x in pts]))
            if 0.1 < share < 0.8 and (best is None or share > best[0]):
                best = (share, A, B)
    if best is not None:
        _sh, A, B = best
        before_a = sum(logic.oval_distance(tuple(x), tuple(p6["roots"][B]), p6["radii"][B]) <= 1 for x in rb[A])
        setting(B, "territory_take", 1.0)
        ga.select_locks(node, [])
        node.cook(force=True)
        px = gt.parts(node, ga.read_data(node))
        rx = roots_by_lock()
        R["exclusive"] = {"A": names6[A].name, "B": names6[B].name, "share_of_A": round(_sh, 3),
                          "A_in_B_share": int(before_a),
                          "A_in_B_exclusive": int(sum(logic.oval_distance(tuple(x), tuple(px["roots"][B]),
                                                                          px["radii"][B]) <= 1 for x in rx.get(A, ()))),
                          "A_strands": [int(len(rb[A])), int(len(rx.get(A, ())))],
                          "B_strands": [int(len(rb[B])), int(len(rx.get(B, ())))],
                          "close_pairs": close_pairs(rx.get(A, np.zeros((0, 3)))) + close_pairs(rx.get(B, np.zeros((0, 3))))}
        # A keeps roots on the part of its oval no Exclusive oval covers: density x that area (t154 fx2: a lock whose
        # every prim B took had no hair, Helen hair_base_07 under hair_base_10)
        free = skin_in_oval_cm2(A, px, minus=B)
        wt = node.node("whorl_tag").geometry()
        wh = {int(i): int(w) for i, w in zip(wt.primIntAttribValues("lock_id"), wt.primIntAttribValues("whorl"))}             if wt.findPrimAttrib("whorl") is not None else {}
        dens_a = float(ga.read_data(node).resolve(A).get("density", 0.0))
        R["exclusive"].update(A_free_cm2=round(free, 4), A_density=dens_a, A_expected=round(dens_a * free, 1),
                              A_whorl=bool(wh.get(A)), A_outside=outside(rx.get(A, np.zeros((0, 3))), A, px))
    R["errors_after_oval"] = alib.node_errors(node)[:6]
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
save()
print(json.dumps({k: v for k, v in R.items() if k != "steps"}, indent=1, default=str))
