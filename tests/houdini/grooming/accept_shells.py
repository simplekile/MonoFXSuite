"""Acceptance of hair shells (docs/plans/grooming_hair_shell_draw.md section 12): L1 (`loft`: a schema 16 scene with
D2's cap and t184's two back sheets opens as schema 17 lofts, measured against section 12), D2 (a cap made the way the
Cap tool makes it: a crown click, ring drags, a part stroke; each gesture one undo step; now built as a loft) and D4
(`draw`: Draw on the migrated cap, hair_bang_11 traced on screen).

    hython accept_shells.py <suite> <scene> <out_dir> [--only loft,cap,undo,ops,state,draw]

<scene> is a copy of the Helen grooming scene in the sandbox (t183's `helen_t183.hiplc`). Writes <out_dir>/accept.json
({item, pass, value, limit} per check, `passed`). Read the JSON, not the exit code.

The cap's numbers are measured as t184 / t188 measured them: each base / bangs lock's spine from 0.15 of its length,
without the points past the hairline (t184's rule: nearest scalp point on the border and mostly beside it, over 12 cm
away, or 3 mm under the skin), its height over the loft (mm along its normal, `LoftMesh.coords`) about the lock's
median; per group the median over the locks of each lock's p95. t184: base 31.19, bangs 9.69 mm, held to at most
those + 0.5 mm (section 12's quick cap 4 x 10: 29.6, 9.7). The back: each back lock's whole spine on the better of the
two back lofts, without the points past a side or the tip (`off`); section 12's 6 x 5 sample: p95 15.1, held to + 0.5.
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
sys.path.insert(0, SUITE)
sys.path.insert(0, HERE)
os.makedirs(OUT, exist_ok=True)
ONLY = (set(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv
        else {"loft", "cap", "undo", "ops", "state", "draw"})

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402
from apps.houdini import grooming_shells as gs  # noqa: E402
from tools.fx.grooming import cap_tool as ct, config, shells  # noqa: E402

CROWN = (0.0, 1.722, 0.055)                 # t184's crown click (Helen, metres)
KEYS_T184 = [[0.0, 23.0], [6.0, 18.0], [12.0, 15.0], [18.0, 41.0]]
T184 = {"hair_base": 31.19, "hair_bang": 9.69}
TOL_MM = 0.5
# t184's back (its run.py CTRL and fitted bend handles, cm): one nape line, two sheets. A bend pushes along the flat
# sheet's normal turned away from the head's centre: t184 fitted its handles about its own centre (0, 1.62, 0), the
# adapter's for Helen is (0, 1.546, 0.024), under which the outer sheet's "out" is the other way (D3's find, PR #126),
# so a D1 record of t184's outer sheet carries its bend negated (the same surface; 14.3 mm p95 against 18.6 as fitted)
NAPE = [[-0.065, 1.61, 0.012], [0.0, 1.597, -0.006], [0.065, 1.61, 0.012]]
OUTER = [[-0.30, 1.06, -0.46], [0.0, 1.03, -0.54], [0.30, 1.06, -0.46]]
INNER = [[-0.345, 1.00, -0.19], [0.0, 1.18, -0.41], [0.345, 1.00, -0.19]]
OUTER_BEND = [[0.2, -2.0], [0.4, 6.0], [0.6, 11.0], [0.8, 3.5]]
INNER_BEND = [[0.2, -2.5], [0.4, 1.5], [0.6, 6.5], [0.8, 6.0]]
BACK_6X5_P95 = 15.1             # section 12: t184's back sampled as 6 x 5 lofts

ga, node = lib.open_scene(SUITE, SCENE)
C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE, "library": node.type().definition().libraryFilePath()})
U = ga._unit(node)
data0 = ga.read_data(node)
if not data0.locks:
    ga.detect(node)                 # as t183's export: Detect, then the measured shapes the numbers were taken on
    ga.measure_locks(node)
    data0 = ga.read_data(node)


def labels():
    return list(hou.undos.undoLabels())


def one_step(fn, want: str):
    """Run fn; (its result, the undo labels it added)."""
    before = labels()
    out = fn()
    after = labels()
    added = after[: len(after) - len(before)] if after[len(after) - len(before):] == before else after
    return out, added


def step_ok(item: str, added, want: str) -> None:
    C.add(item, len(added) == 1 and added[0] == config.UNDO_SHELL[want].replace("MONO Grooming: ", "MONO Grooming: ")
          or (len(added) == 1 and added[0].startswith(config.UNDO_SHELL[want])), value=added, limit=f"one step: "
          f"{config.UNDO_SHELL[want]}")


def spines():
    sp = ga.lock_spines(node)
    out = {}
    for lid, s in sp.items():
        rec = s.get("measured") or s.get("spine")
        out[lid] = np.asarray(rec["P"], float)
    return out


def arcu(P):
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    return s / max(s[-1], 1e-12)


def border_vertices(T, n):
    E = Counter()
    for t in T:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            E[(min(a, b), max(a, b))] += 1
    out = np.zeros(n, bool)
    out[[x for e, c in E.items() if c == 1 for x in e]] = True
    return out


def _past(mesh, P):
    """t184's past-the-hairline rule on the loft's scalp: the nearest scalp point on the border and the point mostly
    beside it, over 12 cm away, or 3 mm under the skin."""
    sc = mesh.scalp
    i = sc.nearest(P)
    dist = np.linalg.norm(P - sc.V[i], axis=1) * U / 100.0          # metres, as t184
    along = np.einsum("ij,ij->i", P - sc.V[i], sc.Nv[i]) * U / 100.0
    return (sc.border[i] & (np.abs(along) < 0.8 * dist)) | (dist > 0.12) | (along < -0.003)


def _spread(h, k):
    return np.abs(h[k] - np.median(h[k]))


def cap_numbers(cap, spines_, groups):
    """Per group: median over the locks of each lock's p50 / p95 / max spread (mm) about its own best height."""
    res = {}
    for g in ("hair_base", "hair_bang"):
        rows = []
        for lid, P in spines_.items():
            if groups.get(lid) != g:
                continue
            _s, _t, h, _off = cap.coords(P)
            k = (arcu(P) >= 0.15) & ~_past(cap, P)
            if k.sum() < 3:
                continue
            e = _spread(h, k)
            rows.append([np.percentile(e, 50), np.percentile(e, 95), e.max()])
        med = np.median(rows, axis=0) if rows else [None] * 3
        res[g] = {"locks": len(rows), "p50": None if not rows else round(float(med[0]), 2),
                  "p95": None if not rows else round(float(med[1]), 2), "max": None if not rows else round(float(med[2]), 2)}
    return res


def back_numbers(meshes, spines_, groups):
    """t184's back measure: each back lock on the better of the back lofts (by its p95), the points past a side or the
    tip left out; the median over locks of p50 / p95 / max."""
    rows = []
    for lid, P in spines_.items():
        if groups.get(lid) != "hair_back":
            continue
        best = None
        for m in meshes:
            _s, _t, h, off = m.coords(P)
            k = ~off
            if k.sum() < 3:
                continue
            e = _spread(h, k)
            row = [np.percentile(e, 50), np.percentile(e, 95), e.max()]
            if best is None or row[1] < best[1]:
                best = row
        if best is not None:
            rows.append(best)
    med = np.median(rows, axis=0)
    return {"locks": len(rows), "p50": round(float(med[0]), 2), "p95": round(float(med[1]), 2),
            "max": round(float(med[2]), 2)}


# ------------------------------------------------------------------------------------------------ loft (L1)
if "loft" in ONLY:
    # a schema 16 scene: D2's cap (t184's crown and keys) and t184's two back sheets (one nape line, the second sheet
    # made from the first's line), written into groom_data as D1 / D2 wrote them, then read back by this build
    parm = node.parm(config.DATA_PARM)
    raw = json.loads(parm.unexpandedString())
    raw.update(schema=16, shell_id_high=3, shells=[
        {"id": 1, "name": "Cap 1", "kind": "cap", "crown": list(CROWN), "keys": KEYS_T184, "part": None,
         "mirror_of": None},
        {"id": 2, "name": "Back outer", "kind": "sheet", "line": NAPE, "bottom": OUTER, "bend": OUTER_BEND},
        {"id": 3, "name": "Back inner", "kind": "sheet", "line": {"of": 2}, "bottom": INNER, "bend": INNER_BEND}])
    with hou.undos.group("accept: a schema 16 scene"):
        parm.set(json.dumps(raw))
    data = ga.read_data(node)
    got = [(s.id, s.kind, s.start, s.closed, s.seeded) for s in data.shells]
    C.add("loft_migrate_16_to_17", data.schema == 17 and got == [(1, "loft", "cap", True, True),
                                                                 (2, "loft", "sheet", False, True),
                                                                 (3, "loft", "sheet", False, True)]
          and data.shell(3).seed["line"] == NAPE, got, "a cap and two sheets as seeded lofts, the shared line copied")
    t0 = time.perf_counter()
    meshes = {s.id: gs.mesh(node, s.id, data) for s in data.shells}
    C.add("loft_build_s", True, round(time.perf_counter() - t0, 3), "report: the three lofts from their seeds")
    cap, outer, inner = meshes[1], meshes[2], meshes[3]
    C.add("loft_cap_shape", cap.closed and cap.apex is not None and cap.sections.shape == (4, 10, 3)
          and outer.sections.shape == (6, 5, 3), {"cap": list(cap.sections.shape), "sheet": list(outer.sections.shape)},
          "quick cap 4 x 10 + apex, sheets 6 x 5")
    groups = {lk.id: lk.group for lk in data.locks}
    sp = spines()
    nums = cap_numbers(cap, sp, groups)
    for g, want in T184.items():
        C.add(f"loft_cap_{g}_p95", nums[g]["p95"] is not None and nums[g]["p95"] <= want + TOL_MM, nums[g],
              f"<= {want} + {TOL_MM} mm (t184; section 12's quick cap 4 x 10: base 29.6, bangs 9.7)")
    back = back_numbers([outer, inner], sp, groups)
    C.add("loft_back_p95", back["p95"] <= BACK_6X5_P95 + TOL_MM, back,
          f"<= {BACK_6X5_P95} + {TOL_MM} mm (section 12: 6 x 5 sampled 5.7 / 15.1 / 19.2; t184 sheets 5.3 / 13.8 / 18.0)")
    P0, _T0 = gs.scalp_mesh(node)
    for name, bottom, bend, m in (("outer", OUTER, OUTER_BEND, outer), ("inner", INNER, INNER_BEND, inner)):
        old = shells.SheetMesh(NAPE, bottom, bend, gs._centre(P0), 96, U)
        _s, _t, h, _off = m.coords(old.G.reshape(-1, 3)[::4])
        C.add(f"loft_back_{name}_on_t184s_sheet", float(np.percentile(np.abs(h), 95)) <= 2.0,
              {"p50_mm": round(float(np.percentile(np.abs(h), 50)), 2), "p95_mm": round(float(np.percentile(np.abs(h), 95)), 2)},
              "the 6 x 5 loft within 2 mm (p95) of t184's sheet (section 7)")
    over = np.array([cap.scalp.height_mm(cap.layer_points(L))[cap.guarded].min() for L in (0.0, -40.0)])
    C.add("loft_cap_guard", bool(np.all(over >= shells.GUARD_MM - 0.3)), [round(float(x), 2) for x in over],
          "over the scalp, every grid point at least the guard (2 mm) over it, at the loft and at its lowest layer")


# ------------------------------------------------------------------------------------------------ cap
if ONLY & {"cap", "undo", "ops"}:
    t0 = time.perf_counter()
    res, added = one_step(lambda: ga.add_cap(node, CROWN), "add_cap")
    C.add("cap_add_one_step", len(added) == 1 and added[0].startswith(config.UNDO_SHELL["add_cap"]), added,
          config.UNDO_SHELL["add_cap"])
    sid = res["id"]
    sh = ga.read_data(node).shell(sid)
    C.add("cap_crown_on_skin", sh is not None and np.linalg.norm(np.subtract(sh.crown, CROWN)) * U < 0.5,
          round(float(np.linalg.norm(np.subtract(sh.crown, CROWN)) * U), 3), "< 0.5 cm from the click")
    hl = gs.hairline_cm(node, sh.crown)
    C.add("cap_default_keys", sh.keys == ct.new_cap_keys(hl), {"keys": sh.keys, "hairline_cm": round(hl, 2)},
          "0, 1/4, 1/2, 3/4 of the crown-to-hairline distance")
    # the ring drags and Shift-drags the artist makes to reach t184's keys, one gesture each
    gestures = []
    keys = sh.keys
    for i in reversed(range(len(KEYS_T184))):           # Shift + drags, the outer ring first (keys keep their order)
        r = KEYS_T184[i][0]
        if keys[i][0] != r:
            keys = ct.move_key(keys, i, r)
            gestures.append(("keys", [list(k) for k in keys], f"key {i + 1} at {r:g} cm"))
    for i, (r, h) in enumerate(KEYS_T184):              # then the height drags
        if keys[i][1] != h:
            keys = ct.set_height(keys, i, h)
            gestures.append(("keys", [list(k) for k in keys], f"key {i + 1} {h:g} mm"))
    steps_ok = True
    for step, ks, what in gestures:
        out, added = one_step(lambda ks=ks, what=what: ga.set_cap(node, sid, keys=ks, step=step, what=what), step)
        steps_ok &= len(added) == 1 and added[0].startswith(config.UNDO_SHELL["keys"])
    C.add("cap_key_drags_one_step_each", steps_ok, len(gestures), "one undo step a gesture")
    sh = ga.read_data(node).shell(sid)
    C.add("cap_keys_as_t184", sh.keys == KEYS_T184, sh.keys, KEYS_T184)
    _out, added = one_step(lambda: ga.set_cap(node, sid, keys=sh.keys), "keys")
    C.add("cap_same_keys_no_step", not added, added, "no step")
    C.add("cap_gestures_s", True, round(time.perf_counter() - t0, 2), "report")

    if "cap" in ONLY:
        data = ga.read_data(node)
        groups = {lk.id: lk.group for lk in data.locks}
        cap = gs.mesh(node, sid, data)
        t1 = time.perf_counter()
        nums = cap_numbers(cap, spines(), groups)
        for g, want in T184.items():
            got = nums[g]["p95"]
            # at most t184's + TOL_MM, the cap now a loft (L1: the quick cap from the crown and keys)
            C.add(f"cap_{g}_p95_as_t184", got is not None and got <= want + TOL_MM, nums[g],
                  f"<= {want} + {TOL_MM} mm (t184)")
        C.add("cap_measure_s", True, round(time.perf_counter() - t1, 2), "report")
        # a shell write regrows no hair: the groom's keys see no change
        rest = node.node("GROOM_REST")
        rest.cook()
        before = rest.cookCount()
        ga.set_cap(node, sid, keys=ct.set_height(sh.keys, 1, 19.0), what="probe")
        t2 = time.perf_counter()
        rest.cook()
        C.add("cap_write_regrows_no_hair", time.perf_counter() - t2 < 1.0,
              {"groom_cook_s": round(time.perf_counter() - t2, 3), "cooked": rest.cookCount() - before}, "< 1 s")
        hou.undos.performUndo()

    if "ops" in ONLY:
        stroke = [(0.0, 1.73, 0.02 + 0.01 * k) for k in range(9)]        # along the top of the head, front to back
        out, added = one_step(lambda: ga.set_part_stroke(node, sid, stroke), "part")
        sh = ga.read_data(node).shell(sid)
        C.add("part_one_step", len(added) == 1 and added[0].startswith(config.UNDO_SHELL["part"]), added,
              config.UNDO_SHELL["part"])
        C.add("part_stored", bool(sh.part) and len(sh.part["points"]) >= 2,
              None if not sh.part else round(ct.part_length_cm(sh.part, U), 2), "a part along the stroke")
        if sh.part:
            cap = gs.mesh(node, sid)
            P0 = np.asarray(sh.part["points"][len(sh.part["points"]) // 2])
            i = int(np.argmin(np.linalg.norm(cap.scalp.V[cap.foot] - P0, axis=1)))       # the loft point over it
            share = float(cap.scalp.height_mm(cap.layer_points(0.0)[i:i + 1], cap.foot[i:i + 1])[0]
                          / max(cap.height_mm[i], 1e-6))
            C.add("part_pinches_the_cap", abs(share - (1 - ct.PART_DEPTH)) < 0.1, round(share, 3),
                  f"{1 - ct.PART_DEPTH:.2f} of the loft's height on the part line")
        for name, fn, step in (("rename", lambda: ga.rename_shell(node, sid, "Helen cap"), "rename"),
                               ("duplicate", lambda: ga.duplicate_shell(node, sid), "duplicate"),
                               ("mirror", lambda: ga.mirror_shell(node, sid), "mirror")):
            out, added = one_step(fn, step)
            C.add(f"{name}_one_step", len(added) == 1 and added[0].startswith(config.UNDO_SHELL[step]), added,
                  config.UNDO_SHELL[step])
        n = len(ga.read_data(node).shells)
        twin = max(s.id for s in ga.read_data(node).shells)
        out, added = one_step(lambda: ga.delete_shell(node, twin), "delete")
        C.add("delete_one_step", len(added) == 1 and len(ga.read_data(node).shells) == n - 1, added,
              config.UNDO_SHELL["delete"])
        for bad, args in (("nan crown", dict(crown=(float("nan"), 0, 0))), ("two keys", dict(keys=[[0, 1], [5, 1]])),
                          ("crown off the skin", dict(crown=(0.0, 5.0, 0.0)))):
            try:
                ga.set_cap(node, sid, **args)
                ok = False
            except ValueError:
                ok = True
            C.add(f"refuses_{bad.replace(' ', '_')}", ok, bad, "ValueError, nothing written")

    if "undo" in ONLY:
        n = 0
        while ga.read_data(node).shells and n < 40:
            hou.undos.performUndo()
            n += 1
        C.add("undo_takes_every_shell_away", not ga.read_data(node).shells, n, "the scene as loaded")
        for _ in range(n):
            hou.undos.performRedo()
        sh = ga.read_data(node).shell(sid)
        C.add("redo_puts_them_back", sh is not None, None if sh is None else sh.keys, "the cap again")

# ------------------------------------------------------------------------------------------------ state
if "state" in ONLY:
    # the Cap tool's viewport side without a GUI: its rings and its gestures' writes, through a stand-in for the
    # viewer state (no drawables: `redraw` is left out); screen = x, y of node space x 1000 (a front view)
    from apps.houdini import grooming_cap_state as cs

    class Stub:
        def __init__(self):
            self.node, self.unit, self.cur = node, U, None
            self.cap_rings = []

        def _matrix(self):
            M = np.zeros((4, 4))
            M[0, 0] = M[1, 1] = 1000.0
            M[3, 3] = 1.0
            return M, (1000, 1000)

    from apps.houdini import grooming_points_state as ps
    said = []
    ps._say = lambda text, important=False: said.append(text)      # hython has no status line
    cs.redraw = lambda state: setattr(state, "cap_rings", cs.rings_3d(state, cs._picked(state)) if cs._picked(state)
                                      else [])
    st = Stub()
    cs.CAP["node"], cs.CAP["session"] = node.path(), ct.CapSession(U)
    cap_tool_view = ct.VIEW
    cap_tool_view.picked = None
    before = labels()
    s = cs.session()
    cs._do(st, s.press(None, (0, 0), np.array(CROWN), []))
    sid = cap_tool_view.picked
    C.add("state_click_makes_a_cap", sid is not None and len(labels()) == len(before) + 1, sid, "one step, picked")
    sh = ga.read_data(node).shell(sid)
    rings = cs.rings_3d(st, sh)
    worst = 0.0
    for (r, h), lines in zip(sorted(sh.keys), rings):
        if r <= 0.05 or not lines:
            continue
        cap = cs._cap_mesh(st, sh)
        P = np.concatenate(lines)
        tri, u, v, layer, _off = cap.coords(P)                     # where each ring point stands on the cap
        w = np.stack([1 - u - v, u, v], 1)
        r_here = np.einsum("ik,ik->i", w, cap.r_cm[cap.T[tri]])
        worst = max(worst, float(np.abs(r_here - r).max()), float(np.abs(layer - 1.0).max()))
    C.add("state_rings_at_their_keys", all(len(l) for l in rings) and worst < 0.05, round(worst, 4),
          "every key a ring, at the key's distance (cm) and on layer 1, within 0.05")
    r2 = cs.rings_2d(st, rings)
    target = r2[2][0][len(r2[2][0]) // 2]
    k0 = [list(k) for k in sorted(sh.keys)]
    s.hover = None
    cs._do(st, s.press(sh, tuple(target), None, r2))
    C.add("state_press_on_a_ring_takes_it", s.drag is not None and s.drag.get("i") == 2, s.drag, "ring 3")
    s.move(sh, (target[0], target[1] + 10), None)
    n = len(labels())
    cs._do(st, s.release(sh))
    sh = ga.read_data(node).shell(sid)
    C.add("state_ring_drag_one_step", len(labels()) == n + 1 and sorted(sh.keys)[2][1] == k0[2][1] + 5,
          sorted(sh.keys)[2], f"{k0[2][1] + 5} mm, one step")
    # lead 105's four (2026-12-12): Shift + drag follows the hand, off the scalp too; the cap stays a dome; the part
    # shows over the cap; the hint box is the Cap tool's
    def drag_out(i, px, more=0.0):
        """Shift + drag ring i from its right end (seen from the front) px along the way it grows, then `more` px on;
        (from cm, cm after px, the gap ring-mouse after px in px, cm after more, the last mouse over the cap)."""
        cap = cs._cap_mesh(st, sh)
        r0 = sorted(sh.keys)[i][0]
        ring = np.concatenate(cs.ring_2d_at(st, cap)(r0))
        grab = ring[int(np.argmax(ring[:, 0]))]
        way = cs.slope(st, cap)(r0, grab)[1]
        way = way / max(np.linalg.norm(way), 1e-9)
        s.press(sh, tuple(grab), None, cs.rings_2d(st, cs.rings_3d(st, sh, cap)), shift=True)
        end = grab + way * px
        for k in range(1, 11):
            s.move(sh, tuple(grab + (end - grab) * k / 10), None, cs.slope(st, cs._cap_mesh(st, sh)))
        r1 = s.drag["r"]
        gap = min(np.linalg.norm(q - end) for line in cs.ring_2d_at(st, cs._cap_mesh(st, sh))(r1) for q in line)
        last = end
        for k in range(1, 11):
            last = end + way * more * k / 10
            s.move(sh, tuple(last), None, cs.slope(st, cs._cap_mesh(st, sh)))
        r2 = s.drag["r"]
        over = cs._cap_mesh(st, sh).hit((last[0] / 1000.0, last[1] / 1000.0, 1.0), (0.0, 0.0, -1.0), 1.0)
        s.key(sh, "esc")
        return r0, r1, float(gap), r2, over is not None

    # screen: 10 px a cm (the stub's front view)
    r0, r1, gap, _r2, _over = drag_out(2, 15.0)
    C.add("state_shift_drag_out_goes_out", r1 > r0 + 1.0, {"from_cm": r0, "to_cm": round(r1, 2)},
          "dragged 15 px out: the distance grows (it went 12 -> 11.4 cm)")
    C.add("state_shift_drag_under_the_hand", gap < 4.0, round(gap, 2), "the ring within 4 px of the mouse")
    r0, r1, gap, r2, over = drag_out(3, 15.0, 40.0)
    C.add("state_shift_drag_off_the_scalp_moves", r2 > r1 + 0.5 and not over,
          {"cm": [r0, round(r1, 2), round(r2, 2)], "gap_px": round(gap, 2), "mouse_over_the_cap": over},
          "the outer ring, then 40 px on with the mouse off the head: it still moves out")
    s.key(sh, "esc")
    cap = cs._cap_mesh(st, sh)
    Q, TT = cap.draw_mesh(1.0)
    k1 = [list(k) for k in sorted(sh.keys)]
    k1[1][1] = 42.0
    high = shells.CapMesh(sh.crown, k1, cap.V, cap.T, centre=gs._centre(cap.V), cm_per_unit=U)
    n0 = np.cross(cap.V[cap.T[:, 1]] - cap.V[cap.T[:, 0]], cap.V[cap.T[:, 2]] - cap.V[cap.T[:, 0]])
    Hp = high.points(1.0)
    n1 = np.cross(Hp[cap.T[:, 1]] - Hp[cap.T[:, 0]], Hp[cap.T[:, 2]] - Hp[cap.T[:, 0]])
    real = np.linalg.norm(n0, axis=1) / 2 * U * U > 0.001
    C.add("state_cap_at_42mm_no_face_inside_out", int(((n0 * n1).sum(1)[real] < 0).sum()) == 0,
          int(((n0 * n1).sum(1)[real] < 0).sum()), "0 faces over 0.001 cm2 turned (was 72)")
    C.add("state_cap_drawn_finer", len(TT) > 3 * len(cap.T), {"scalp": len(cap.T), "drawn": len(TT)},
          "cut finer than the scalp")
    L = ct.part_line(cap, [(0.0, 1.73, 0.02 + 0.01 * k) for k in range(9)])
    tri, u, v, layer, _off = cap.coords(L)
    _S, _N, prof = cap._surf(tri, u, v)
    over = (layer - 1.0) * prof
    C.add("state_part_drawn_over_the_cap", bool(np.all(over > 1.0)), round(float(over.min()), 2),
          "every point over 1 mm above the cap at layer 1")
    t, v, prompt = cs.hud(st)
    C.add("state_hint_box_is_the_caps", t["desc"] == "Cap" and v.get("cap") == sh.name and "Cap" in prompt
          and "pick locks" not in str(t).lower(), {"desc": t["desc"], "values": v}, "the Cap tool's rows")
    cs.CAP["node"], cs.CAP["session"] = "", None

# ------------------------------------------------------------------------------------------------ draw (D4)
if "draw" in ONLY:
    # D4: Draw lock on a shell through the points state's own Draw mouse (`grooming_shell_draw_state.mouse`), with a
    # stand-in for the viewer state (orthographic views, no drawables). Strokes on Helen's cap at three layers (one
    # undo step each, root on the scalp, the ramp rising, no point under the scalp), then lead 105's hair_bang_11
    # target (lock 31) drawn on the cap and past its edge, reported against the lock as modelled.
    from apps.houdini import grooming_points_state as ps, grooming_shell_draw_state as sds
    from tools.fx.grooming import points_keys as pk, shell_draw as sd

    said = []
    ps._say = lambda text, important=False: said.append(text)
    ps._keep_selected = lambda n: ""
    sds.redraw = lambda state: None
    drawn_strokes = []
    real_draw = ga.draw_lock

    def spy_draw(*a, **k):
        drawn_strokes.append(np.asarray(a[1], float))
        return real_draw(*a, **k)
    ga.draw_lock = spy_draw

    class DrawStub:
        def __init__(self):
            self.node, self.unit, self.cur, self.shell_live = node, U, None, {}

        def _write(self, step, fn, c=None):
            return fn()

        def redraw(self, stroke=None):
            pass

    data = ga.read_data(node)
    caps = [s for s in data.shells if s.is_seeded_cap]       # the migrated cap when `loft` ran
    if caps:
        sid = caps[0].id
    else:
        sid = ga.add_cap(node, CROWN)["id"]
    ga.set_cap(node, sid, keys=KEYS_T184, what="t184")
    ct.VIEW.picked, ct.VIEW.show, ct.VIEW.hidden = sid, True, set()
    pk.update(tool=pk.TOOL_DRAW, smooth=0.3, draw_handles=0)
    st = DrawStub()
    scalp = sds.scalp_surface(node)

    def heights_mm(P):
        foot, n, inside = scalp.closest(np.asarray(P, float))
        return np.einsum("ij,ij->i", np.asarray(P) - foot, n) * U * 10.0, inside

    def gesture(path, view):
        """A drag along node-space points `path`, seen along `view` (orthographic: each ray parallel to it)."""
        view = np.asarray(view, float) / np.linalg.norm(view)
        before = labels()
        n_ids = {lk.id for lk in ga.read_data(node).locks}
        for k, p in enumerate(path):
            o = np.asarray(p, float) - view * 2.0
            sds.mouse(st, k < len(path) - 1, k * 4.0, 0.0, o, view)
        after = labels()
        new = [lk for lk in ga.read_data(node).locks if lk.id not in n_ids]
        return (new[0] if new else None), after[: len(after) - len(before)]

    def guide_on_cap(layer, a0, a1, n=40, lift_mm=0.0):
        """Points on the cap at a layer: from the crown towards the back, ending at a share a1 of the way down."""
        cap = gs.mesh(node, sid)
        surf = sd.layer_surface(cap, layer)
        top = np.asarray(CROWN, float)
        out = []
        for t in np.linspace(a0, a1, n):
            target = top + np.array([0.0, -0.20 * t, -0.17 * t])
            o = target + np.array([0.0, 0.5, -0.3])
            got = surf.hit(o, target - o)
            if got is not None:
                out.append(got[0] + got[1] * lift_mm / 1000.0 * 100.0 / U)
        return np.array(out)

    results = {}
    LAYERS = (-5.0, 0.0, 10.0)                              # mm along the loft's normal (L1)
    for layer in LAYERS:
        ct.VIEW.layers[sid] = layer
        path = guide_on_cap(layer, 0.05, 0.9)
        lk, added = gesture(path, np.array([0.0, -0.5, 0.3]))
        stroke = drawn_strokes[-1] if drawn_strokes else np.zeros((0, 3))
        h, inside = heights_mm(stroke)
        Psp = np.asarray(ga.lock_spines(node, [lk.id])[lk.id]["spine"]["P"], float) if lk else np.zeros((0, 3))
        hs, ins_s = heights_mm(Psp)
        u = np.r_[0, np.cumsum(np.linalg.norm(np.diff(stroke, axis=0), axis=1))] * U if len(stroke) else []
        cap = gs.mesh(node, sid)
        rise = shells.rise_cm(float(h[np.searchsorted(u, 4.0)]) if len(u) else 0)
        ramp = h[u < 2.0]
        results[layer] = {"lock": lk.name if lk else None, "steps": added, "points": len(stroke),
                          "root_mm": round(float(abs(h[0])), 4) if len(h) else None,
                          "under_scalp": int(((h < -1e-6) & inside).sum()),
                          "spine_under_scalp": int(((hs < -0.05) & ins_s).sum()),
                          "height_mm_mid": round(float(np.median(h[(u > 4) & (u < 12)])), 2) if len(u) else None,
                          "ramp_rises": bool(np.all(np.diff(ramp) > -0.05)) if len(ramp) > 1 else False}
    for layer, r in results.items():
        C.add(f"draw_cap_layer_{layer}", r["lock"] is not None and len(r["steps"]) == 1
              and r["steps"][0].startswith(config.UNDO_SPINE["draw"]) and r["root_mm"] is not None
              and r["root_mm"] < 0.05 and r["under_scalp"] == 0 and r["spine_under_scalp"] == 0 and r["ramp_rises"], r,
              "one step Draw lock, root on the scalp, no stroke or spine point under it, the ramp rising")
    hm = [results[k]["height_mm_mid"] for k in LAYERS]
    C.add("draw_cap_layers_stack", hm[0] < hm[1] < hm[2], hm, "higher layer, higher lock (mm over the scalp)")
    # - / + with the readout
    said.clear()
    ct.VIEW.layers[sid] = 0.0
    sds.step(st, 1)
    C.add("draw_plus_steps_the_layer", ct.VIEW.layers[sid] == 5.0 and said and "\u00b7" not in said[-1]
          and "+1, 5 mm" in said[-1], said[-1:], "5 mm, read \"+1, 5 mm\" without dot joins")
    # lead 105's target: hair_bang_11 (lock 31), drawn on the cap at the layer that suits it and past its edge
    data = ga.read_data(node)
    tgt = data.lock(31) if hasattr(data, "lock") else next((x for x in data.locks if x.id == 31), None)
    sp = spines()
    T = sp.get(31)
    if T is not None:
        Tlen = float(np.linalg.norm(np.diff(T, axis=0), axis=1).sum() * U)
        Th, _ = heights_mm(T)
        best = None
        for layer in (-10.0, -5.0, 0.0, 5.0, 10.0, 15.0):
            ct.VIEW.layers[sid] = layer
            view = np.array([0.0, 0.0, -1.0])                    # the front view
            undo_mark = len(labels())
            lk, added = gesture(T, view)
            if lk is None:
                continue
            S = np.asarray(ga.lock_spines(node, [lk.id])[lk.id]["spine"]["P"], float)
            hS, insS = heights_mm(S)
            gap = float(np.max(np.linalg.norm(S[:, None] - T[None], axis=2).min(1)) * U)
            mean = float(np.mean(np.linalg.norm(S[:, None] - T[None], axis=2).min(1)) * U)
            m = {"layer": layer, "lock": lk.name, "length_cm": round(float(np.linalg.norm(np.diff(S, axis=0), axis=1)
                                                                            .sum() * U), 2),
                 "drop_cm": round(float((S[0, 1] - S[-1, 1]) * U), 2),
                 "forward_cm": round(float((S[-1, 2] - S[0, 2]) * U), 2),
                 "tip_off_cm": round(float(np.linalg.norm(S[-1] - T[-1]) * U), 2),
                 "gap_max_cm": round(gap, 2), "gap_mean_cm": round(mean, 2),
                 "off_scalp_mm_at": [round(float(np.interp(f, np.linspace(0, 1, len(hS)), hS)), 1)
                                     for f in (0.25, 0.5, 0.75, 1.0)],
                 "under_scalp": int(((hS < -0.05) & insS).sum()),
                 "past_points": (ps.STATS["draws"][-1].get("finish") or {}).get("past"),
                 "handles": len(ga.lock_handles(node, [lk.id])[lk.id]["points"])}
            if best is None or mean < best["gap_mean_cm"]:
                best = m
            hou.undos.performUndo()
        target = {"length_cm": round(Tlen, 2), "drop_cm": round(float((T[0, 1] - T[-1, 1]) * U), 2),
                  "forward_cm": round(float((T[-1, 2] - T[0, 2]) * U), 2),
                  "off_scalp_mm_at": [round(float(np.interp(f, np.linspace(0, 1, len(Th)), Th)), 1)
                                      for f in (0.25, 0.5, 0.75, 1.0)]}
        C.add("draw_bang_11_no_point_under_the_scalp", best is not None and best["under_scalp"] == 0, best, "0")
        C.add("draw_bang_11_how_close", None, {"drawn": best, "target": target},
              "report: lead 105's target on the cap and past its edge (no sheet yet)")
    else:
        C.add("draw_bang_11_how_close", False, None, "lock 31 not found")
    # lead 105's GUI find (2026-12-12): hair_bang_11's spine traced on screen in a 3/4 view gave a 62 cm lock (past
    # the cap's edge its tangent plane grazed the rays), the root 5 cm off, named hair_back_21. The same trace here:
    # a perspective camera, each mouse ray from the eye through the spine's point (= through its pixel), the press on
    # the skin under the lock's root. Length within 30 % of the spine's, at most 3 cm from it, nothing under the scalp.
    if T is not None:
        ct.VIEW.layers[sid] = 0.0
        P0s, _T0s = gs.scalp_mesh(node)
        mid = (P0s.min(0) + P0s.max(0)) / 2
        seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(T, axis=0), axis=1))]
        ts = np.linspace(0, seg[-1], 60)
        trace = np.stack([np.interp(ts, seg, T[:, k]) for k in range(3)], 1)
        trace[0] = scalp.closest(trace[:1])[0][0]                    # the press: the skin under the root
        tlen = float(seg[-1] * U)
        for view, rot in (("three_quarter", (-10, 55, 0)), ("front", (0, 0, 0))):
            R3 = np.array(hou.hmath.buildRotate(hou.Vector3(*rot)).asTupleOfTuples())[:3, :3]
            eye = mid + np.array([0.0, 0.0, 1.0]) @ R3 * 0.55
            fwd, right, up = -(np.array([0, 0, 1.0]) @ R3), np.array([1.0, 0, 0]) @ R3, np.array([0, 1.0, 0]) @ R3
            n_ids = {lk.id for lk in ga.read_data(node).locks}
            before = labels()
            for k, p in enumerate(trace):
                v = p - eye
                mx, my = 1500 * (v @ right) / (v @ fwd), 1500 * (v @ up) / (v @ fwd)
                sds.mouse(st, k < len(trace) - 1, float(mx), float(my), eye, v)
            added = labels()[: len(labels()) - len(before)]
            new = [lk for lk in ga.read_data(node).locks if lk.id not in n_ids]
            if not new:
                C.add(f"draw_traced_{view}", False, said[-1:], "a lock drawn")
                continue
            lk = new[0]
            S = np.asarray(ga.lock_spines(node, [lk.id])[lk.id]["spine"]["P"], float)
            hS, insS = heights_mm(S)
            dmax = float(np.linalg.norm(S[:, None] - trace[None], axis=2).min(1).max() * U)
            slen = float(np.linalg.norm(np.diff(S, axis=0), axis=1).sum() * U)
            v = {"lock": lk.name, "group": lk.group, "steps": added, "length_cm": round(slen, 2),
                 "traced_cm": round(tlen, 2), "max_off_cm": round(dmax, 2),
                 "root_off_cm": round(float(np.linalg.norm(S[0] - trace[0]) * U), 2),
                 "under_scalp": int(((hS < -0.05) & insS).sum()),
                 "past_points": (ps.STATS["draws"][-1].get("finish") or {}).get("past")}
            C.add(f"draw_traced_{view}", abs(slen / tlen - 1) <= 0.3 and dmax < 3.0 and v["under_scalp"] == 0
                  and len(added) == 1, v, "length within 30 % of the traced spine, at most 3 cm from it, 0 under the "
                  "scalp, one undo step")
            hou.undos.performUndo()
    ga.draw_lock = real_draw
    pk.update(tool=pk.TOOL_SELECT)

C.write(done=True)
print("passed" if all(i["pass"] is not False for i in C.items) else "FAILED", [i["item"] for i in C.items
                                                                             if i["pass"] is False])
