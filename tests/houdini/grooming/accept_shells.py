"""Acceptance of hair shells (docs/plans/grooming_hair_shell_draw.md section 12): L1 (`loft`: a schema 16 scene with
D2's cap and t184's two back sheets opens as schema 17 lofts, measured against section 12), D2 (`cap`: a seeded cap,
its keys set as the D2 Cap tool did, each one undo step; built as a loft), L2 (`tool`: the Shell tool's every gesture
through the viewer state's own handlers, one undo step each) and D4 (`draw`: Draw on the cap after the Shell tool
stored its points, hair_bang_11 traced on screen; on the crown click's dome since 2026-12-12) and P3's Pen (`pen`:
every gesture through `grooming_shell_draw_state`'s own handlers, one undo step a lock with its Mirror X twin, and
hair_bang_11 traced by 7 clicks).

    hython accept_shells.py <suite> <scene> <out_dir> [--only loft,cap,undo,ops,tool,draw,pen,l3]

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
        else {"loft", "cap", "undo", "ops", "tool", "draw", "pen", "l3"})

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
# L3: the drags an artist makes on each quick back sheet (sheet, "row" = the row's line picked and its middle dragged,
# "pt" = one point and its Mirror X twin, "scale" = Ctrl + drag a row's line; row i, column j), each onto where t184
# put its sheet. t196's numpy probe: rows' middles, sizes or corners alone leave p95 at 25-42 mm, every point 14.3.
# The quick sheets' root line stays on the skin, 1-3 cm from t184's (inside the guard), so every point on t184's leaves
# p95 at 17.6 mm; t196's greedy over Shift + drags (a row or a point pair along the normals, 5-40 mm) found these four:
# 13.8 mm. (sheet, "row" i or "pt" (i, j), mm)
L3_BACK_PUSHES = [("outer", "row", 3, -10), ("outer", "pt", (2, 0), -20), ("outer", "row", 4, 5), ("inner", "row", 4, 10)]
L3_BACK_DRAGS = [(n, "pt", i, j) for n in ("outer", "inner") for i in range(6) for j in (0, 1, 2)]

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
    C.add("loft_migrate_16_to_17", data.schema == ga.model.SCHEMA and got == [(1, "loft", "cap", True, True),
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
    res, added = one_step(lambda: ga.add_cap(node, CROWN, seeded=True), "add_cap")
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
        # the crown click's cap is a smooth dome (the user, 2026-12-12), a starting shape: its numbers against the quick
        # cap it replaced (the scalp lifted by the default keys), both from t184's crown; reported, not held
        Ps, Ts = gs.scalp_mesh(node)
        sc = shells.Scalp.of(Ps, Ts, gs._centre(Ps), U)
        crown_ = gs._on_skin(node, CROWN)
        d_ = ga.read_data(node)
        apex_, secs_ = shells.quick_cap_sections(crown_, ct.new_cap_keys(gs.hairline_cm(node, crown_)), sc)
        old = d_.add_loft(np.asarray(secs_).tolist(), True, np.asarray(apex_).tolist(), "cap", "old", mirror=True)
        dome_id, _added = one_step(lambda: ga.add_cap(node, CROWN)["id"], "add_cap")
        dome_nums = cap_numbers(gs.mesh(node, dome_id), spines(), groups)
        old_nums = cap_numbers(shells.build(old, Ps, Ts, centre=gs._centre(Ps), cm_per_unit=U), spines(), groups)
        C.add("cap_dome_fit_report", True, {"dome": dome_nums, "scalp_plus_default_keys": old_nums,
                                            "t184": T184}, "report: base / bangs p95 (mm), the dome against today's")
        hou.undos.performUndo()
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

# ------------------------------------------------------------------------------------------------ tool (L2)
if ONLY & {"tool", "l3"}:
    # L2's Shell tool without a GUI: every gesture through the state's own mouse and key handlers
    # (`grooming_loft_state.mouse` / `key`) with a stand-in for the viewer state: a front view (orthographic, 1000 px a
    # scene unit, y up), each ray straight into the screen, the skin under the mouse from the rest scalp. Each gesture
    # is ONE undo step of its own name; a plain drag puts the pressed point under the cursor, Shift + drag pushes along
    # the normals relative to the press (the user, 2026-12-12); Mirror X moves the twin.
    from apps.houdini import grooming_loft_state as ls, grooming_points_state as ps
    from tools.fx.grooming import loft_tool as lt

    said = []
    ps._say = lambda text, important=False: said.append(text)
    ps._keep_selected = lambda n: ""
    ls.redraw = lambda state: None
    M = np.array([[1000.0, 0, 0, 0], [0, 1000.0, 0, 0], [0, 0, -1.0, 0], [500.0, -1000.0, 0, 1.0]])
    P0s, T0s = gs.scalp_mesh(node)
    scalp_hit = shells.Scalp.of(P0s, T0s, gs._centre(P0s), U)

    def skin_under(mouse):
        o, d = lt.ray(M, mouse)
        A, B, Cc = P0s[T0s[:, 0]], P0s[T0s[:, 1]], P0s[T0s[:, 2]]
        r = shells._ray_tris(o, d, A, B, Cc)
        return None if r is None else o + d * r[0]

    class Dev:
        def __init__(self, mx, my, left, shift=False, ctrl=False):
            self.v = (mx, my, left, shift, ctrl)

        def mouseX(self): return self.v[0]
        def mouseY(self): return self.v[1]
        def isLeftButton(self): return self.v[2]
        def isShiftKey(self): return self.v[3]
        def isCtrlKey(self): return self.v[4]

    class Ev:
        def __init__(self, *a, **k):
            self.d = Dev(*a, **k)

        def device(self): return self.d
        def reason(self): return hou.uiEventReason.Active

    class Stub:
        def __init__(self):
            self.node, self.unit, self.cur = node, U, None
            self.prompts = []

        def _matrix(self): return M, (1000, 1000)
        def _ray(self, ev): return lt.ray(M, (ev.device().mouseX(), ev.device().mouseY()))
        def _skin_hit(self, o, d):
            got = skin_under(self.mouse)
            return got, None
        def _prompt(self, text): self.prompts.append(text)

    st = Stub()

    def ev(state, mxy, left, **k):
        state.mouse = mxy
        return ls.mouse(state, Ev(float(mxy[0]), float(mxy[1]), left, **k))

    def drag(a, b, n=8, **k):
        """Press at a, move to b in n steps, release; the undo labels added."""
        before = labels()
        a, b = np.asarray(a, float), np.asarray(b, float)
        ev(st, a, False)                      # hover
        ev(st, a, True, **k)                  # press
        for i in range(1, n + 1):
            ev(st, a + (b - a) * i / n, True, **k)
        ev(st, b, False, **k)                 # release
        after = labels()
        return after[: len(after) - len(before)]

    def click(at, **k):
        return drag(at, at, n=0, **k)

    def px(X):
        return lt.project(M, X)[0][0]

    def mesh_now():
        return gs.mesh(node, ct.VIEW.picked)

    def front_col(m, i):
        """The column whose point of section i faces the camera most."""
        return int(np.argmax(m.sections[i, :, 2]))

    def one(item, added, step, value=None, ok=True):
        C.add(item, ok and len(added) == 1 and added[0].startswith(config.UNDO_SHELL[step]),
              {"steps": added, **(value or {})}, f"one step: {config.UNDO_SHELL[step]}")


if "tool" in ONLY:
    ls.LOFT["node"], ls.LOFT["session"] = node.path(), lt.LoftSession(U, 1.0, "cap")
    ct.VIEW.picked = None
    S = ls.session()
    t0 = time.perf_counter()
    added = click(px(CROWN) + [0, 0])
    sid = ct.VIEW.picked
    sh = ga.read_data(node).shell(sid) if sid is not None else None
    one("tool_crown_click_makes_a_cap", added, "add_cap",
        {"grid": None if sh is None else [len(sh.sections), len(sh.sections[0]) if sh.sections else 0],
         "mirror": None if sh is None else sh.mirror},
        ok=sh is not None and not sh.seed and len(sh.sections) == 4 and len(sh.sections[0]) == 10 and sh.mirror)
    # the crown click's cap is a smooth dome (the user, 2026-12-12): every point on one ellipsoid, none under the guard
    if sh is not None:
        m = mesh_now()
        c_, r_ = shells.dome_fit(m.scalp)
        X = np.vstack([m.apex[None], m.sections.reshape(-1, 3)]) - c_
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if np.sqrt(((X[0] / (r_ + mid)) ** 2).sum()) > 1 else (lo, mid)
        q = np.sqrt(((X / (r_ + hi)) ** 2).sum(1))
        hh = m.scalp.height_mm(X + c_)
        from tools.fx.grooming import loft_tool as lt
        _g, held = lt.guard(m.scalp, X + c_)                 # the guard's own rule: over the scalp, not past the hairline
        rings = []
        for ring in m.sections:                              # each ring a round plane cut (the user, 2026-12-12)
            o_ = ring.mean(0)
            _u, sv, vt = np.linalg.svd(ring - o_)
            gaps = np.linalg.norm(np.roll(ring, -1, 0) - ring, axis=1)
            rings.append({"out_of_plane": float(sv[2] / sv[0]), "gap_spread": float((gaps.max() - gaps.min()) / gaps.mean())})
        M_ = m.sections.shape[1]
        twin_ = m.sections[:, [(M_ - j) % M_ for j in range(M_)]] * [-1, 1, 1]
        flat = max(r["out_of_plane"] for r in rings) < 1e-6 and max(r["gap_spread"] for r in rings) < 0.05
        C.add("tool_crown_click_cap_is_a_dome",
              float(np.abs(q - 1).max()) < 1e-6 and not held.any() and flat and float(np.abs(twin_ - m.sections).max()) < 1e-9,
              {"off_one_ellipsoid": float(np.abs(q - 1).max()), "radii_cm": np.round((r_ + hi) * U, 2).tolist(),
               "held_by_the_guard": int(held.sum()), "rings": rings,
               "twin_off_cm": float(np.abs(twin_ - m.sections).max() * U),
               "height_mm_min_med_max": [round(float(x), 1) for x in (hh.min(), np.median(hh), hh.max())]},
              "every point on one ellipsoid, none the guard holds, each ring a plane cut evenly spaced, twins exact")

    # Shift + drag on a point: out along its normal, the twin mirrored, relative to the press
    m = mesh_now()
    i = 2
    j = front_col(m, i)
    j = j if j != 0 and j != m.M // 2 else j + 1           # not a centre point
    X0 = m.sections.copy()
    n = lt.normals_at(m, [(i, j)])[0]
    p0 = px(X0[i, j])
    added = drag(p0 + [0, 2.0], p0 + [0, 22.0], shift=True)
    m = mesh_now()
    moved = (m.sections[i, j] - X0[i, j]) * 10.0 * U
    tw = lt.twin((i, j), m.M, True)
    tmove = (m.sections[tw] - X0[tw]) * 10.0 * U
    read = said[-1] if said else ""
    one("tool_shift_drag_out_along_the_normal", added, "move",
        {"mm_along_normal": round(float(moved @ n), 2), "off_normal_mm": round(float(np.linalg.norm(moved - n * (moved @ n))), 3),
         "twin_mirrored": bool(np.allclose(tmove, moved * [-1, 1, 1], atol=1e-6)), "readout": read},
        ok=float(moved @ n) > 3.0 and np.linalg.norm(moved - n * (moved @ n)) < 0.5
        and np.allclose(tmove, moved * [-1, 1, 1], atol=1e-6) and "\u00b7" not in read)
    others = np.delete(np.arange(m.M), [j, tw[1]])
    C.add("tool_drag_moves_only_its_points", np.allclose(m.sections[:, others], X0[:, others]),
          None, "the rest of the shell where it was")

    # a plain drag: the pressed point under the cursor on the view plane (pressed 3.6 px off it, up and right)
    X0 = m.sections.copy()
    i, j = 1, front_col(m, 1)
    j = j if j != 0 and j != m.M // 2 else j + 1
    p0 = px(X0[i, j])
    end = p0 + [6.0, 15.0]
    added = drag(p0 + [3.0, 2.0], end)
    m = mesh_now()
    d = (m.sections[i, j] - X0[i, j]) * U
    read = [x for x in said[-4:] + st.prompts[-4:] if "off the scalp" in x][-1:]
    one("tool_drag_follows_the_cursor", added, "move",
        {"moved_cm": np.round(d, 3).tolist(), "px_off_cursor": round(float(np.linalg.norm(px(m.sections[i, j]) - end)), 4),
         "depth_cm": round(float(d[2]), 6), "readout": read},
        ok=np.linalg.norm(px(m.sections[i, j]) - end) < 0.01 and abs(d[2]) < 1e-6
        and bool(read) and "mm off the scalp" in read[0] and "\u00b7" not in read[0])

    # a plain drag into the head, seen from above: the guard holds it at the scalp + 2 mm, the readout says so
    M_FRONT = M
    M = np.array([[1000.0, 0, 0, 0], [0, 0, -1.0, 0], [0, -1000.0, 0, 0], [500.0, 500.0, 0, 1.0]])
    X0 = m.sections.copy()
    i, j = 2, front_col(m, 2)
    p0 = px(X0[i, j])
    added = drag(p0, px(np.asarray(CROWN, float)))
    m = mesh_now()
    h = float(m.scalp.height_mm(m.sections[i, j][None])[0])
    read = [x for x in said[-3:] + st.prompts[-3:] if "at the scalp" in x]
    one("tool_drag_held_by_the_guard", added, "move", {"height_mm": round(h, 2), "readout": read[-1:]},
        ok=h >= shells.GUARD_MM - 0.3 and bool(read))
    M = M_FRONT

    # the guard: a point dragged into the head stays at the scalp + 2 mm. A point well over the scalp: ring 3's on the
    # +x side. Since 2026-12-12 the dome's last ring is a plane cut and its front point lies just over the forehead's
    # hairline with its normal nearly up: pushed 8 cm along it, it leaves the scalp sideways and hangs in front of the
    # forehead, past the hairline, where the guard by its rule holds nothing (bangs hang there). Reported below.
    X0 = m.sections.copy()

    def over(X):
        f = m.scalp.nearest(X)
        hh_ = m.scalp.height_mm(X, f)
        dd = np.linalg.norm(X - m.scalp.V[f], axis=1) * shells.mm_per_unit(m.scalp.cm)
        return ~(m.scalp.border[f] & (np.abs(hh_) < 0.8 * dd))

    i = 2
    j = int(np.argmax(X0[i, :, 0]))
    p0 = px(X0[i, j])
    n = lt.normals_at(m, [(i, j)])[0]
    g = px(X0[i, j] + n * 0.01) - p0
    way = g if np.linalg.norm(g) > 1 else np.array([0, 20.0])
    added = drag(p0, p0 - way * 8, shift=True)
    m = mesh_now()
    h = float(m.scalp.height_mm(m.sections[i, j][None])[0])
    read = [x for x in said[-3:] + st.prompts[-3:] if "at the scalp" in x]
    one("tool_shift_drag_held_by_the_guard", added, "move", {"point": [i, j], "height_mm": round(h, 2),
                                                             "readout": read[-1:]},
        ok=h >= shells.GUARD_MM - 0.3 and bool(over(m.sections[i, j][None])[0]) and bool(read))
    hou.undos.performUndo()                              # the next checks start from the cap as it was
    m = mesh_now()
    X0 = m.sections.copy()
    i, j = 3, front_col(m, 3)
    p0 = px(X0[i, j])
    n = lt.normals_at(m, [(i, j)])[0]
    g = px(X0[i, j] + n * 0.01) - p0
    way = g if np.linalg.norm(g) > 1 else np.array([0, 20.0])
    added = drag(p0, p0 - way * 8, shift=True)
    m = mesh_now()
    C.add("tool_shift_drag_past_the_hairline", None,
          {"point": [i, j], "starts_over_the_scalp": bool(over(X0[i, j][None])[0]),
           "ends_over_the_scalp": bool(over(m.sections[i, j][None])[0]),
           "from_cm": np.round(X0[i, j] * U, 2).tolist(), "to_cm": np.round(m.sections[i, j] * U, 2).tolist(),
           "steps": added},
          "report: ring 4's front point pushed 8 cm in leaves the scalp past the forehead's hairline (no guard there)")
    hou.undos.performUndo()
    m = mesh_now()

    # Ctrl + drag a ring: scale about its centre
    X0 = m.sections.copy()
    ring = 2
    ts = lt.section_ts(m)
    jf = front_col(m, ring)
    s_mid = (jf + 0.5) / m.M
    on_ring = m._eval([s_mid], [ts[ring]])[0]
    c2 = px(X0[ring].mean(0))
    p0 = px(on_ring)
    added = drag(p0, c2 + (p0 - c2) * 1.15, ctrl=True)
    m = mesh_now()
    r0 = np.linalg.norm(X0[ring] - X0[ring].mean(0), axis=1)
    r1 = np.linalg.norm(m.sections[ring] - m.sections[ring].mean(0), axis=1)
    one("tool_ctrl_drag_scales_a_ring", added, "scale", {"ratio": round(float(np.median(r1 / r0)), 3)},
        ok=1.05 < float(np.median(r1 / r0)) < 1.3)

    # Ctrl + click between rings: a ring; on a ring: a point (and its twin). Where: the first place between two rings
    # that is no point and no ring line on screen (seen from the front the top rings lie close together)
    def place(m, want, cands):
        for s_, t_ in cands:
            q = px(m._eval([s_], [t_])[0])
            got = S.target(m, M, q)
            if got == want or (want == "between" and (got is None or got[1][0] == "column")):
                return q
        return None

    K0 = m.sections.shape[0]
    jf = front_col(m, 2)
    cands = [((jf + f) / m.M, ts[k] + (ts[k + 1] - ts[k]) * g) for k in range(len(ts) - 1) for g in (0.5, 0.35, 0.65)
             for f in (0.5, 0.3, 0.7)]
    q = place(m, "between", cands)
    added = click(q, ctrl=True) if q is not None else []
    m = mesh_now()
    one("tool_ctrl_click_adds_a_ring", added, "add_ring", {"sections": m.sections.shape[0]},
        ok=m.sections.shape[0] == K0 + 1)
    M0 = m.M
    ts = lt.section_ts(m)
    jf = front_col(m, 2)
    added = click(px(m._eval([(jf + 0.4) / m.M], [ts[2]])[0]), ctrl=True)
    m = mesh_now()
    one("tool_ctrl_click_on_a_ring_adds_a_point_and_its_twin", added, "add_point",
        {"points": m.M, "uneven_mm1": lt.uneven(m.apex, m.sections, True, cm_per_unit=U)}, ok=m.M == M0 + 2)

    # Del: the hovered point's column (with its twin), the hovered ring
    jf = front_col(m, 1)
    jf = jf if jf not in (0,) else jf + 1
    st.mouse = px(m.sections[1, jf])
    ev(st, st.mouse, False)
    before = labels()
    ls.key(st, "delete")
    added = labels()[: len(labels()) - len(before)]
    m2 = mesh_now()
    one("tool_del_removes_a_point_and_its_twin", added, "remove_point", {"points": m2.M},
        ok=m2.M == m.M - (1 if lt.twin_col(jf, m.M, True) == jf else 2))
    m = m2
    ts = lt.section_ts(m)
    q = None
    for k in range(len(ts) - 1, 0, -1):
        jf = front_col(m, k)
        q = place(m, ("line", ("section", k)), [((jf + f) / m.M, ts[k]) for f in (0.5, 0.3, 0.7)])
        if q is not None:
            break
    st.mouse = q if q is not None else px(m.sections[1].mean(0))
    ev(st, st.mouse, False)
    before = labels()
    ls.key(st, "delete")
    added = labels()[: len(labels()) - len(before)]
    m2 = mesh_now()
    one("tool_del_removes_a_ring", added, "remove_ring", {"sections": m2.sections.shape[0], "hover": str(S.hover)},
        ok=m2.sections.shape[0] == m.sections.shape[0] - 1)
    m = m2

    # P, then a drag along the scalp: the part
    ls.key(st, "p")
    before = labels()
    pts = [px((x, 1.70, 0.0)) for x in np.linspace(-0.04, 0.04, 12)]     # across the top, seen from the front
    ev(st, pts[0], True)
    for q in pts[1:]:
        ev(st, q, True)
    ev(st, pts[-1], False)
    added = labels()[: len(labels()) - len(before)]
    sh = ga.read_data(node).shell(sid)
    one("tool_part_stroke", added, "part", {"part_cm": None if not sh.part else round(ct.part_length_cm(sh.part, U), 2)},
        ok=bool(sh.part))

    # Mirror X off and on, Make symmetric
    _o, added = one_step(lambda: ga.set_mirror(node, sid, False), "mirror_x")
    one("tool_mirror_x_off", added, "mirror_x", ok=not ga.read_data(node).shell(sid).mirror)
    X0 = mesh_now().sections.copy()
    jj = 2
    p0 = px(X0[1, jj])
    drag(p0, p0 + [0, 8.0])                                # one side only
    m = mesh_now()
    un = lt.uneven(m.apex, m.sections, True, cm_per_unit=U)
    _o, added = one_step(lambda: ga.make_symmetric(node, sid, "left to right"), "symmetric")
    m = mesh_now()
    one("tool_make_symmetric", added, "symmetric", {"uneven_before": un,
                                                    "uneven_after": lt.uneven(m.apex, m.sections, True, cm_per_unit=U)},
        ok=un > 0 and lt.uneven(m.apex, m.sections, True, cm_per_unit=U) == 0)
    _o, added = one_step(lambda: ga.set_mirror(node, sid, True), "mirror_x")
    one("tool_mirror_x_on", added, "mirror_x", ok=ga.read_data(node).shell(sid).mirror)

    # the hint box and Properties are the Shell tool's, no dot joins
    tpl, vals, prompt = ls.hud(st)
    rows = lt.loft_properties(ga.read_data(node).shell(sid), mesh_now(), [(1, 2)], U, ga.read_data(node))
    C.add("tool_texts", tpl["desc"] == "Shell" and vals.get("shell") and "\u00b7" not in
          (str(tpl) + str(vals) + prompt + str(rows) + " ".join(said)),
          {"values": vals, "rows": rows[:6]}, "the Shell tool's rows, no dot joins")

    # nothing that is not points is stored
    for bad, sec in (("nan", [[[float("nan"), 0, 0]] * 4] * 2), ("three points a ring", [[[0, 1.7, 0], [0.01, 1.7, 0],
                                                                                         [0, 1.7, 0.01]]] * 2),
                     ("one place", [[[0, 1.7, 0]] * 4] * 2),
                     ("far", (np.asarray(mesh_now().sections) + [0, 10.0, 0]).tolist())):
        n0 = len(labels())
        try:
            ga.set_loft(node, sid, sec)
            ok = False
        except ValueError:
            ok = len(labels()) == n0
        C.add(f"tool_refuses_{bad.replace(' ', '_')}", ok, bad, "ValueError, nothing written")

    # the quick sheet: a line across the scalp, then drag down
    ls.LOFT["session"] = lt.LoftSession(U, 1.0, "sheet")
    S = ls.session()
    ct.VIEW.picked = None
    line = [np.array([x, 1.66, -0.075]) for x in np.linspace(-0.05, 0.05, 20)]
    line = [skin_under(px(q)) for q in line]                 # from the front: the line's points on the skin
    added = drag(px(line[0]), px(line[-1]), n=20)
    sid2 = ct.VIEW.picked
    sh2 = ga.read_data(node).shell(sid2) if sid2 not in (None, sid) else None
    one("tool_sheet_line", added, "add_sheet",
        {"grid": None if sh2 is None else [len(sh2.sections), len(sh2.sections[0])], "length_for": S.length_for},
        ok=sh2 is not None and not sh2.closed and len(sh2.sections[0]) == 5 and S.length_for == sid2)
    if sh2 is not None:
        mid = px(np.asarray(sh2.sections[0][2]))
        added = drag(mid, mid + [0, -220.0])
        m = mesh_now()
        drop = float((m.sections[0].mean(0) - m.sections[-1].mean(0))[1] * U)
        one("tool_sheet_drag_down", added, "length", {"rows": m.sections.shape[0], "drop_cm": round(drop, 2)},
            ok=m.sections.shape[0] == 6 and abs(drop - 22.0) < 0.5)

    # undo: each gesture one step back
    n = len(labels())
    hou.undos.performUndo()
    hou.undos.performUndo()
    data_u = ga.read_data(node)
    C.add("tool_undo_two_steps", data_u.shell(sid2) is None, len(labels()) - n, "the sheet's length, then the sheet")
    C.add("tool_gestures_s", True, round(time.perf_counter() - t0, 2), "report")
    ls.LOFT["node"], ls.LOFT["session"] = "", None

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

    # the crown click's cap, a smooth dome (the user, 2026-12-12), as the Shell tool makes it: Draw lands on that loft
    sid = ga.add_cap(node, CROWN)["id"]
    C.add("draw_on_a_point_loft", not ga.read_data(node).shell(sid).seed, None, "the dome cap is points, no seed")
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

# ------------------------------------------------------------------------------------------------ L3 (Helen from clicks)
L3_CAP = None
if "l3" in ONLY:
    # L3 (section 12, lead 105 2026-12-12): Helen's cap and two back sheets made with the Shell tool's own handlers only
    # (clicks and drags through `grooming_loft_state.mouse`, orthographic views as an artist turns the camera to front,
    # side or back), then measured as t184 / t188 measured them. Every gesture is listed with its undo step (a click
    # that picks has none). The cap: a crown click, two rings pushed out (Shift + drag on the ring's line), ring 4's
    # front three points picked (click, Shift + click; Mirror X brings the third) and dragged down to the bangs. The
    # back: per sheet a line across the nape and a drag down, then each point dragged onto where t184 put its sheet
    # (in a view orbited so the move lies on the screen and the point is seen) and four Shift + drags along the
    # normals. Targets: base / bangs p95 within t184 + 0.5 mm, back p95 <= 14.5 mm, hair_bang_11 0 % of its length
    # past the shell.
    st = Stub()                                        # the draw step's stand-in has the same name
    upm = shells.unit_per_mm(U)
    F_ = 1000.0
    # orthographic views, 1000 px a scene unit, depth a quarter a unit so the rays start well outside the head
    VIEW_M = {
        "front": np.array([[F_, 0, 0, 0], [0, F_, 0, 0], [0, 0, -0.25, 0], [500.0, -F_, 0, 1.0]]),
        # from the character's left (+x), its front to the right of the screen
        "side": np.array([[0, 0, -0.25, 0], [0, F_, 0, 0], [F_, 0, 0, 0], [500.0, -F_, 0, 1.0]]),
        # from behind (-z), the character's left on the left of the screen
        "back": np.array([[-F_, 0, 0, 0], [0, F_, 0, 0], [0, 0, 0.25, 0], [500.0, -F_, 0, 1.0]]),
        # from above (+y), the face down the screen: the crown click lands on the crown, not on the forehead
        "top": np.array([[F_, 0, 0, 0], [0, 0, -0.25, 0], [0, -F_, 0, 0], [500.0, 500.0, 0.375, 1.0]]),
    }
    GEST = []                                       # (shell, what, view, undo labels added)

    def look(view):
        global M
        M = VIEW_M[view]
        return view

    def gest(shell, what, view, added):
        GEST.append({"shell": shell, "what": what, "view": view, "steps": list(added)})
        return added

    def line_px(m, line, tries=(0.5, 0.3, 0.7, 0.15, 0.85)):
        """A pixel on a section / column line where the tool takes that line (not a point, not another line)."""
        S_ = ls.session()
        ts = lt.section_ts(m)
        M_ = m.sections.shape[1]
        if line[0] == "section":
            span = range(M_ if m.closed else M_ - 1)
            cands = [((j + f) / (M_ if m.closed else M_ - 1), ts[line[1]]) for j in span for f in tries]
        else:
            s_ = line[1] / (M_ if m.closed else M_ - 1)
            cands = [(s_, ts[k] + (ts[k + 1] - ts[k]) * f) for k in range(len(ts) - 1) for f in tries]
        for s_, t_ in cands:
            q = px(m._eval([s_], [t_])[0])
            if S_.target(m, M, q) == ("line", line):
                return q
        return None

    def push_line(shell, line, mm, view):
        """Shift + drag on a line: its points out along their normals by `mm` (the tool's own px-per-mm reading)."""
        look(view)
        m = mesh_now()
        q = line_px(m, line)
        if q is None:
            return gest(shell, f"push {line} {mm:+g} mm: line not found on screen", view, [])
        apex, Sg = lt.grid_of(m)
        keys = lt.line_keys(apex, Sg, line)
        a = lt.get(apex, Sg, keys[len(keys) // 2])
        n = lt.normals_at(m, [keys[len(keys) // 2]])[0]
        s2, ok = lt.project(M, np.stack([a, a + n * upm]))
        g = s2[1] - s2[0]
        dm = g * mm if ok.all() and float(g @ g) >= lt.NORMAL_MIN_PX_MM ** 2 else np.array([0.0, lt.PX_PER_MM * mm])
        return gest(shell, f"Shift + drag {line[0]} {line[1] + 1} {mm:+g} mm", view, drag(q, q + dm, shift=True))

    def push_point(shell, key, mm, view):
        """Shift + drag on a point: it (and its Mirror X twin) out along its normal by `mm`."""
        look(view)
        m = mesh_now()
        a = m.sections[key]
        q = px(a)
        n = lt.normals_at(m, [key])[0]
        s2, ok = lt.project(M, np.stack([a, a + n * upm]))
        g = s2[1] - s2[0]
        dm = g * mm if ok.all() and float(g @ g) >= lt.NORMAL_MIN_PX_MM ** 2 else np.array([0.0, lt.PX_PER_MM * mm])
        return gest(shell, f"Shift + drag point {key} {mm:+g} mm", view, drag(q, q + dm, shift=True))

    def pick(shell, keys, view):
        """Click the first point, Shift + click the rest (no undo step)."""
        look(view)
        m = mesh_now()
        apex, Sg = lt.grid_of(m)
        for n_, k in enumerate(keys):
            gest(shell, f"{'Shift + ' if n_ else ''}click point {k}", view, click(px(lt.get(apex, Sg, k)), shift=n_ > 0))
        return list(ls.session().picks)

    def pick_line(shell, line, view):
        look(view)
        q = line_px(mesh_now(), line)
        if q is None:
            gest(shell, f"click {line}: line not found on screen", view, [])
            return []
        gest(shell, f"click {line[0]} {line[1] + 1}", view, click(q))
        return list(ls.session().picks)

    def drag_point(shell, key, to, view, what=""):
        """Press on `key` (one of the picks, or alone) and drag it to the point `to` seen in `view` (on the view plane
        through it: the move a plain drag makes)."""
        look(view)
        m = mesh_now()
        apex, Sg = lt.grid_of(m)
        a = px(lt.get(apex, Sg, key))
        return gest(shell, what or f"drag point {key}", view, drag(a, px(np.asarray(to, float)), n=10))

    def bang_numbers(m):
        """hair_bang_11 (lock 31) against a shell: the share of its length past the shell's edge (`off`) and how far
        it lies off the shell at 20 / 40 / 60 % of its length (mm)."""
        Q = spines().get(31)
        if Q is None:
            return None
        _s, _t, h, off = m.coords(Q)
        u = arcu(Q)
        w = np.r_[np.diff(u), 0.0]
        return {"past_share": round(float(w[off].sum()), 3),
                "off_mm_at_20_40_60": [round(float(np.interp(f, u, np.abs(h))), 1) for f in (0.2, 0.4, 0.6)],
                "p50_p95_mm": [round(float(np.percentile(np.abs(h[~off]), q_)), 1) for q_ in (50, 95)] if (~off).any()
                else None}

    # ---- the cap
    t0 = time.perf_counter()
    ls.LOFT["node"], ls.LOFT["session"] = node.path(), lt.LoftSession(U, 1.0, "cap")
    ct.VIEW.picked = None
    look("top")
    gest("cap", "click the crown", "top", click(px(CROWN)))
    L3_CAP = cid = ct.VIEW.picked
    crown_off = float(np.linalg.norm(np.subtract(ga.read_data(node).shell(cid).apex, CROWN)) * U) if cid else None
    groups = {lk.id: lk.group for lk in ga.read_data(node).locks}
    sp = spines()
    dome = cap_numbers(mesh_now(), sp, groups)
    push_line("cap", ("section", 3), 10.0, "front")       # ring 4 out 10 mm
    push_line("cap", ("section", 2), 10.0, "front")       # ring 3 out 10 mm
    rings = cap_numbers(mesh_now(), sp, groups)
    m = mesh_now()
    jf = front_col(m, 3)
    picks = pick("cap", [(3, jf), (3, (jf - 1) % m.M)], "front")
    drag_point("cap", (3, jf), m.sections[3, jf] + np.array([0.0, -8.0 / U, 0.0]), "front",
               "drag ring 4's front points down 8 cm")
    m = mesh_now()
    cap_final = cap_numbers(m, sp, groups)
    bang = bang_numbers(m)
    cap_g = [g_ for g_ in GEST if g_["shell"] == "cap"]
    C.add("l3_cap_gestures", all(len(g_["steps"]) <= 1 for g_ in cap_g) and
          sum(len(g_["steps"]) for g_ in cap_g) == 4,
          {"gestures": len(cap_g), "crown_click_apex_off_t184s_crown_cm": crown_off, "undo_steps": sum(len(g_["steps"]) for g_ in cap_g), "list": cap_g,
           "picks_before_the_bang_drag": [list(k) for k in picks]},
          "a crown click, 2 ring pushes, 2 picks and 1 drag: 4 undo steps (clicks that pick have none)")
    for g, want in T184.items():
        C.add(f"l3_cap_{g}_p95", cap_final[g]["p95"] is not None and cap_final[g]["p95"] <= want + TOL_MM,
              {"dome": dome[g], "rings_pushed": rings[g], "bang_pulled": cap_final[g]},
              f"<= {want} + {TOL_MM} mm (t184), on the finished cap (bang pulled)")
    C.add("l3_bang_11_on_the_shell", bang is not None and bang["past_share"] == 0.0, bang,
          "0 % of hair_bang_11's length past the shell (section 12: off 1 / 1 / 1 mm at 20 / 40 / 60 % there, reported)")
    C.add("l3_cap_s", None, round(time.perf_counter() - t0, 2), "report")

    # ---- the back: two sheets from the nape, each a line drag and a drag down, then the drags of L3_BACK_DRAGS
    t0 = time.perf_counter()
    P0b, _T0b = gs.scalp_mesh(node)
    REF = {"outer": shells.sheet_sections(NAPE, OUTER, OUTER_BEND, gs._centre(P0b), U),
           "inner": shells.sheet_sections(NAPE, INNER, INNER_BEND, gs._centre(P0b), U)}
    orbits = 0

    def turned(v, key=None, m=None):
        """An orthographic view turned so the move v lies on the screen (as an artist orbits before a drag): looking
        as near the back view as v allows, else from the front, above or below, the first from which a press on the
        point takes the point (from behind the sheet's own surface it takes a line)."""
        global M
        vv = np.asarray(v, float) / max(np.linalg.norm(v), 1e-12)
        for look_ in ([0.0, 0.0, 1.0], [0.0, 0.0, -1.0], [0.0, -1.0, 0.0], [0.0, 1.0, 0.0]):
            d = np.array(look_) - vv * (vv @ np.array(look_))
            if np.linalg.norm(d) < 0.2:                # never from the side: a point and its Mirror X twin would be
                continue                               # one pixel there
            d /= np.linalg.norm(d)
            up = np.array([0.0, 1.0, 0.0]) - d * d[1]
            up = up / np.linalg.norm(up) if np.linalg.norm(up) > 0.2 else np.array([0.0, 0.0, 1.0])
            right = np.cross(d, up)
            Mt = np.zeros((4, 4))
            Mt[:3, 0], Mt[:3, 1], Mt[:3, 2] = right * F_, up * F_, d * 0.25
            Mt[3] = [500.0, -F_, 0.0, 1.0]
            M = Mt
            if key is None or ls.session().target(m, M, px(m.sections[key])) == ("point", tuple(key)):
                return "turned"
        return "turned (the point not seen)"

    def empty_click(shell):
        """Drop the picks with a click on empty space (the back view, far beside the head)."""
        if ls.session().picks:
            look("back")
            gest(shell, "click empty space", "back", click(np.array([-2500.0, 2500.0])))

    def point_drag(name, m, key, v, what=None, why=""):
        """One drag of a point (or a picked row from its middle) by v, in a view turned so v lies on the screen."""
        how = turned(v, None if what else key, m)
        a = px(m.sections[key])
        gest(name, f"drag {what or 'point ' + str(key)} onto t184's sheet" + (f" ({why})" if why else ""), how,
             drag(a, px(m.sections[key] + v), n=10))
        GEST[-1]["off_cm"] = round(float(np.linalg.norm(mesh_now().sections[key] - (m.sections[key] + v)) * U), 2)
        return 1

    sheets = {}
    for name in ("outer", "inner"):
        ref = REF[name]
        ls.LOFT["session"] = lt.LoftSession(U, 1.0, "sheet")            # "+ Sheet"
        ct.VIEW.picked = None
        look("back")
        added = drag(px(np.array(NAPE[0])), px(np.array(NAPE[2])), n=24)
        gest(name, "drag across the nape", "back", added)
        sheets[name] = ct.VIEW.picked
        look("side")                                   # the drag down: the bottom row's middle where t184 put it
        q0 = px(mesh_now().sections[0, 2])
        gest(name, "drag down to the length", "side", drag(q0, px(ref[-1, 2]), n=12))
    for name, kind, i, j in L3_BACK_DRAGS:
        ct.VIEW.picked = sheets[name]
        m = mesh_now()
        ref = REF[name]
        if kind == "scale":                            # Ctrl + drag the row's line: as wide as t184's row
            empty_click(name)
            look("back")
            c_ = m.sections[i].mean(0)
            f_ = float(np.abs(ref[i] - ref[i].mean(0)).sum() / max(np.abs(m.sections[i] - c_).sum(), 1e-12))
            f_ = min(lt.SCALE_RANGE[1], max(lt.SCALE_RANGE[0], f_))
            q = line_px(m, ("section", i))
            c2 = px(c_)
            gest(name, f"Ctrl + drag row {i + 1} x {f_:.2f}", "back",
                 [] if q is None else drag(q, c2 + (q - c2) * f_, n=10, ctrl=True))
            continue
        if kind == "row":                              # click the row's line, then drag its middle onto t184's
            empty_click(name)
            pick_line(name, ("section", i), "back")
            v = ref[i, 2] - m.sections[i, 2]
        else:                                          # a point (Mirror X moves its twin) onto t184's
            v = ref[i, j] - m.sections[i, j]
            if np.linalg.norm(v) * U < 0.3:                # there already (the drag down placed the bottom middle)
                continue
            empty_click(name)
        orbits += point_drag(name, m, (i, j), v, "row " + str(i + 1) if kind == "row" else None)
        tw = (i, 4 - j)
        if kind == "pt" and i > 0 and tw != (i, j):    # the twin did not follow (it starts under the skin guard, which
            if np.linalg.norm(ref[tw] - mesh_now().sections[tw]) * U > 0.3:   # holds it): Ctrl + Z, drag the twin
                hou.undos.performUndo()                # instead (Mirror X moves the first point from outside)
                gest(name, "Ctrl + Z", "-", [])
                m = mesh_now()
                orbits += point_drag(name, m, tw, ref[tw] - m.sections[tw], None, "its twin did not follow")
    for name, kind, key, mm in L3_BACK_PUSHES:        # then a few Shift + drags along the normals, from the back
        ct.VIEW.picked = sheets[name]
        empty_click(name)
        k_ = (key, 2) if kind == "row" else key
        view_ = "back"                                 # the normal faces this view: a short push is under the tool's
        for view_ in ("back", "side"):                 # drag start there, so from the side
            look(view_)
            m_ = mesh_now()
            a_ = m_.sections[k_]
            s2_, ok_ = lt.project(M, np.stack([a_, a_ + lt.normals_at(m_, [k_])[0] * upm]))
            if ok_.all() and np.linalg.norm(s2_[1] - s2_[0]) * abs(mm) >= 8.0:
                break
        if kind == "row":
            push_line(name, ("section", key), mm, view_)
        else:
            push_point(name, key, mm, view_)
    meshes = [gs.mesh(node, sheets[n]) for n in ("outer", "inner")]
    for n_, m_ in zip(("outer", "inner"), meshes):
        np.save(os.path.join(OUT, f"l3_back_{n_}.npy"), m_.sections)
    groups = {lk.id: lk.group for lk in ga.read_data(node).locks}
    back = back_numbers(meshes, spines(), groups)
    back_g = [g_ for g_ in GEST if g_["shell"] in ("outer", "inner")]
    off_ref = {n: round(float(np.percentile(np.linalg.norm(gs.mesh(node, sheets[n]).sections - REF[n], axis=2), 95) * U),
                        2) for n in REF}
    C.add("l3_back_gestures", all(len(g_["steps"]) <= 1 for g_ in back_g),
          {"gestures": len(back_g), "undo_steps": sum(len(g_["steps"]) for g_ in back_g), "views_turned": orbits,
           "points_off_t184s_sheet_p95_cm": off_ref,
           "list": back_g},
          "each drag one undo step; clicks that pick none")
    C.add("l3_back_p95", back["p95"] <= 14.5, back, "<= 14.5 mm (section 12; t184 sheets 5.3 / 13.8 / 18.0)")
    C.add("l3_back_s", None, round(time.perf_counter() - t0, 2), "report")
    ls.LOFT["node"], ls.LOFT["session"] = "", None
    ct.VIEW.picked = None
    for n_ in sheets:                                  # the Pen steps after this trace on caps alone
        gs.delete_shell(node, sheets[n_])


# ------------------------------------------------------------------------------------------------ pen (P3)
if "pen" in ONLY:
    # P3 Pen (the user's pick A, 2026-12-12): a lock clicked handle by handle on the crown click's dome, through the
    # Draw tool's own handlers (`grooming_shell_draw_state.mouse` / `pen_key` / `pen_finish` / `pen_cancel` / `step`)
    # with a stand-in for the viewer state: a perspective camera, each mouse ray from the eye through its pixel.
    from apps.houdini import grooming_points_state as ps, grooming_shell_draw_state as sds
    from tools.fx.grooming import points_keys as pk, shell_draw as sd

    said = []
    ps._say = lambda text, important=False: said.append(text)
    ps._keep_selected = lambda n: ""
    sds.redraw = lambda state: None
    P0s, _T0s = gs.scalp_mesh(node)
    MID = (P0s.min(0) + P0s.max(0)) / 2
    F = 1500.0

    def camera(rot=(0, 0, 0), dist=0.55, eye=None):
        R3 = np.array(hou.hmath.buildRotate(hou.Vector3(*rot)).asTupleOfTuples())[:3, :3]
        if eye is None:
            eye = MID + np.array([0.0, 0.0, 1.0]) @ R3 * dist
            fwd, right, up = -(np.array([0, 0, 1.0]) @ R3), np.array([1.0, 0, 0]) @ R3, np.array([0, 1.0, 0]) @ R3
        else:                                   # from `eye` towards the crown (a view from above)
            fwd = np.asarray(CROWN, float) - eye
            fwd /= np.linalg.norm(fwd)
            right = np.cross(fwd, [0.0, 0.0, -1.0])
            right /= np.linalg.norm(right)
            up = np.cross(right, fwd)
        # node space -> px as `pv.project` reads it (row vectors, x' = (v.right) F, w = v.fwd)
        M = np.zeros((4, 4))
        M[:3, 0], M[:3, 1], M[:3, 3] = right * F, up * F, fwd
        M[3, 0], M[3, 1], M[3, 3] = -(eye @ right) * F, -(eye @ up) * F, -(eye @ fwd)
        return eye, M

    class PenStub:
        def __init__(self, rot=(0, 0, 0), eye=None):
            self.node, self.unit, self.cur, self.shell_live = node, U, None, {}
            self.eye, self.M = camera(rot, eye=eye)
            self.pen_lock = None

        def _matrix(self):
            return self.M, (2000, 2000)

        def _write(self, step, fn, c=None):
            return fn()

        def redraw(self, stroke=None):
            pass

        def px(self, X):
            v = np.asarray(X, float) - self.eye
            f = self.M[:3, 3]
            return float((v @ self.M[:3, 0]) / (v @ f)), float((v @ self.M[:3, 1]) / (v @ f))

        def ray(self, xy):
            right, up, fwd = self.M[:3, 0] / F, self.M[:3, 1] / F, self.M[:3, 3]
            d = fwd + right * xy[0] / F + up * xy[1] / F
            return self.eye, d / np.linalg.norm(d)

    def press(st, X, ctrl=False):
        xy = st.px(X)
        return sds.mouse(st, True, xy[0], xy[1], *st.ray(xy), ctrl=ctrl)

    def release(st, X):
        xy = st.px(X)
        sds.mouse(st, False, xy[0], xy[1], *st.ray(xy))

    def click(st, X, ctrl=False):
        press(st, X, ctrl)
        release(st, X)
        st.pen_press = None                  # the script's clicks come fast: never a double-click unless asked

    def drag(st, A, B, n=6):
        press(st, A)
        for t in np.linspace(0, 1, n)[1:]:
            xy = st.px(A + (B - A) * t)
            sds.mouse(st, True, xy[0], xy[1], *st.ray(xy))
        release(st, B)
        st.pen_press = None

    def heights_mm(P):
        foot, n, inside = scalp.closest(np.asarray(P, float))
        return np.einsum("ij,ij->i", np.asarray(P) - foot, n) * U * 10.0, inside

    def new_locks(fn):
        ids0 = {lk.id for lk in ga.read_data(node).locks}
        before = labels()
        out = fn()
        after = labels()
        added = after[: len(after) - len(before)]
        return out, [lk for lk in ga.read_data(node).locks if lk.id not in ids0], added

    sid = ga.add_cap(node, CROWN)["id"]
    sh = ga.read_data(node).shell(sid)
    ct.VIEW.picked, ct.VIEW.show, ct.VIEW.hidden, ct.VIEW.layers = sid, True, set(), {sid: 0.0}
    pk.update(tool=pk.TOOL_DRAW, pen=False)
    scalp = sds.scalp_surface(node)
    st = PenStub(eye=np.asarray(CROWN, float) + np.array([0.0, 0.6, 0.05]))     # from above
    cap0 = sd.layer_surface(gs.mesh(node, sid), 0.0)

    def on_cap(x, z, layer=0.0):
        """The cap's point straight above (x, z) at a layer (node space, metres)."""
        surf = sd.layer_surface(gs.mesh(node, sid), layer)
        got = surf.hit(np.array([x, 3.0, z]), np.array([0.0, -1.0, 0.0]))
        return got[0]

    # O on (P until 2026-12-12), the HUD
    sds.pen_key(st, "toggle")
    C.add("pen_o_turns_it_on", pk.STATE.pen and pk.hud_template(pk.TOOL_DRAW, shell=sh.name, pen=True)["desc"]
          == f"Draw lock: Pen on {sh.name}", {"pen": pk.STATE.pen, "mirror": sh.mirror}, "pen on, the HUD's Pen rows")
    # a lock on the left side: 5 clicks (root + 4), Ctrl + click removes the third, Backspace the last, a drag moves
    # the second, + steps the layer before the last two clicks; Enter draws it and its twin in one undo step
    xs = [(0.035, 0.07), (0.045, 0.05), (0.055, 0.03), (0.062, 0.01), (0.068, -0.01)]
    root_x = np.array([xs[0][0], 0.0, xs[0][1]])
    root_skin = scalp.hit(np.array([root_x[0], 3.0, root_x[2]]), np.array([0.0, -1.0, 0.0]))[0]
    pts = [root_skin] + [on_cap(x, z) for x, z in xs[1:]]
    for X in pts:
        click(st, X)
    n5 = len(st.pen_lock or ())
    click(st, pts[2], ctrl=True)                                    # Ctrl + click: the third handle goes
    n4 = len(st.pen_lock)
    sds.pen_key(st, "back")                                         # Backspace: the last goes
    n3 = len(st.pen_lock)
    moved_to = on_cap(0.05, 0.045)
    drag(st, pts[1], moved_to)                                      # drag the second handle
    moved = float(np.linalg.norm(np.asarray(st.pen_lock.P[1]) - moved_to) * U)
    sds.step(st, 1)                                                 # + : the next handles 5 mm up
    for x, z in ((0.066, -0.004), (0.07, -0.02)):           # away from the handles placed (a press there grabs one)
        X = on_cap(x, z, 5.0)
        click(st, X)
    r_last = [float(np.linalg.norm(np.asarray(p) - cap0.closest(np.asarray(p))[0][0]) * U * 10) for p in st.pen_lock.P]
    clicked = np.asarray(st.pen_lock.handles(), float)
    C.add("pen_gestures", (n5, n4, n3, len(st.pen_lock)) == (5, 4, 3, 5) and moved < 0.2 and r_last[-1] > 4.0
          and r_last[-2] > 4.0 and r_last[1] < 1.0,
          {"after_clicks": n5, "after_ctrl_click": n4, "after_backspace": n3, "after_two_more": len(st.pen_lock),
           "moved_off_cm": round(moved, 3),
           "mm_over_layer_0": [round(r, 2) for r in r_last]},
          "5 clicks, Ctrl + click 4, Backspace 3, the drag lands on the cap, + puts the last ones 5 mm up")
    _res, new, added = new_locks(lambda: sds.pen_key(st, "finish"))
    ok = len(new) == (2 if sh.mirror else 1) and len(added) == 1 and added[0].startswith(config.UNDO_SPINE["pen"])
    info = {"locks": [lk.name for lk in new], "steps": added, "mirror": sh.mirror}
    if new:
        mine = next(lk for lk in new if lk.curve and abs(lk.curve[0][0] - clicked[0][0]) < 0.01)
        H = np.asarray(ga.lock_handles(node, [mine.id])[mine.id]["points"], float)
        info["handles"] = len(H)
        info["handles_off_mm"] = round(float(np.linalg.norm(H[1:] - clicked[1:], axis=1).max() * U * 10), 4)
        info["root_on_skin_mm"] = round(float(abs(heights_mm(H[:1])[0][0])), 4)
        ok = ok and len(H) == len(clicked) and info["handles_off_mm"] < 0.01 and info["root_on_skin_mm"] < 0.05
        if len(new) == 2:
            tw = next(lk for lk in new if lk.id != mine.id)
            HT = np.asarray(ga.lock_handles(node, [tw.id])[tw.id]["points"], float)
            off = np.linalg.norm(HT - H * [-1.0, 1.0, 1.0], axis=1) * U * 10
            info["twin_off_mirror_mm"] = [round(float(x), 2) for x in off]
            hT, _i = heights_mm(HT)
            info["twin_root_on_skin_mm"] = round(float(abs(hT[0])), 4)
            # the twin's handles are the mirrored ones (each at its own layer); its root is snapped onto the skin,
            # which is not an exact mirror
            ok = ok and float(off[1:].max()) < 0.01 and float(off[0]) < 5.0 and info["twin_root_on_skin_mm"] < 0.05
        allP = [np.asarray(ga.lock_spines(node, [lk.id])[lk.id]["spine"]["P"], float) for lk in new]
        h, ins = heights_mm(np.concatenate(allP))
        info["spine_under_scalp"] = int(((h < -0.05) & ins).sum())
        ok = ok and info["spine_under_scalp"] == 0
    C.add("pen_enter_draws_the_lock_and_its_twin_in_one_step", ok, info,
          "the clicked handles kept (root on the skin), the Mirror X twin's handles mirrored (its root on the skin), ONE "
          "undo step \"Pen lock\", 0 under the scalp")
    hou.undos.performUndo()
    C.add("pen_one_undo_takes_both", not [lk for lk in ga.read_data(node).locks if lk.id in {x.id for x in new}],
          [lk.name for lk in new], "both locks gone after one undo")
    # a double-click finishes (the second press where the first was), the last click kept as the last handle
    for x, z in ((0.0, 0.06), (0.0, 0.04), (0.0, 0.02)):
        X = on_cap(x, z) if z < 0.06 else scalp.hit(np.array([x, 3.0, z]), np.array([0.0, -1.0, 0.0]))[0]
        click(st, X)
    last = on_cap(0.0, 0.0)
    press(st, last)
    release(st, last)
    _r, new, added = new_locks(lambda: (press(st, last), release(st, last)))
    C.add("pen_double_click_finishes", len(new) == 1 and len(added) == 1 and st.pen_lock is None
          and len(ga.lock_handles(node, [new[0].id])[new[0].id]["points"]) == 4, {"locks": [lk.name for lk in new],
          "steps": added}, "one lock of the 4 clicked handles (on the middle: no twin), one undo step")
    if new:
        hou.undos.performUndo()
    st.pen_press = None
    # Esc cancels: nothing written
    for X in (scalp.hit(np.array([0.03, 3.0, 0.06]), np.array([0.0, -1.0, 0.0]))[0], on_cap(0.04, 0.04)):
        click(st, X)
    _r, new, added = new_locks(lambda: sds.pen_cancel(st))
    C.add("pen_esc_cancels", not new and not added and st.pen_lock is None, added, "no lock, no undo step")
    # the Pen without a shell (the user, 2026-12-12, "Co, khong can khung"; Cap 1 hidden as in the user's scene, then
    # none picked): through the points state's own Draw mouse. The root on the scalp, handles on the view plane through
    # the one before, Ctrl + click / Backspace / a drag, - / + say layers need a shell, Enter: one undo step (with the
    # Mirror X twin when the scalp lies about x = 0, the dome's rule)
    class _Dev:
        def __init__(self, ctrl=False):
            self.ctrl = ctrl

        def isCtrlKey(self):
            return self.ctrl

    class _Ring:
        def show(self, on):
            pass
    st.draw_ring = _Ring()
    hud = []
    st._hud_template = lambda: hud.append(pk.hud_template(pk.TOOL_DRAW, shell=sds.hud_shell(st), pen=pk.STATE.pen,
                                                          pen_need=sds.pen_blocker(node)))

    def fpress(stv, X, ctrl=False, left=True):
        xy = stv.px(X)
        return ps.PointsTool._mouse_draw(stv, _Dev(ctrl), left, xy[0], xy[1], *stv.ray(xy))

    def fclick(stv, X, ctrl=False):
        fpress(stv, X, ctrl)
        fpress(stv, X, ctrl, left=False)
        stv.pen_press = None

    def fdrag(stv, A, B, n=6):
        fpress(stv, A)
        for t in np.linspace(0, 1, n)[1:]:
            fpress(stv, A + (B - A) * t)
        fpress(stv, B, left=False)
        stv.pen_press = None

    symmetric = shells.scalp_symmetric(P0s, U)
    free = {}
    for case, picked, hidden in (("cap_hidden", sid, {sid}), ("none_picked", None, set())):
        ct.VIEW.picked, ct.VIEW.hidden = picked, hidden
        stf = PenStub()                                         # front view
        stf.draw_ring, stf._hud_template = st.draw_ring, st._hud_template
        root = scalp.hit(np.array([0.04, 3.0, 0.06]), np.array([0.0, -1.0, 0.0]))[0]
        ups = [root + np.array([0.004 * k, 0.012 * k, 0.0]) for k in range(1, 5)]
        said.clear()
        for X in [root] + ups:
            fclick(stf, X)
        placed = len(stf.pen_lock or ())
        where = list(stf.pen_lock.where) if stf.pen_lock else []
        # each handle on the view plane through the one before: as far along its own ray as that handle (perspective)
        Pp = np.asarray(stf.pen_lock.P, float) if stf.pen_lock else np.zeros((0, 3))
        depth_same = len(Pp) == 5 and all(abs(float((Pp[k] - Pp[k - 1]) @ ((Pp[k] - stf.eye)
                                                                          / np.linalg.norm(Pp[k] - stf.eye)))) * U
                                          < 0.01 for k in range(2, 5))
        fclick(stf, ups[1], ctrl=True)                          # Ctrl + click: the second handle goes
        n_ctrl = len(stf.pen_lock)
        sds.pen_key(stf, "back")
        n_back = len(stf.pen_lock)
        said.clear()
        sds.step(stf, 1)                                        # + without a shell: says layers need one
        layer_said = said[-1:]
        stf.eye, stf.M = camera((0, 70, 0))                     # a side view: drag handle 1 forward 3 cm
        A = np.asarray(stf.pen_lock.P[1], float)
        fdrag(stf, A, A + np.array([0.0, 0.0, 0.03]))
        moved = np.asarray(stf.pen_lock.P[1], float) - A
        hud_desc = pk.hud_template(pk.TOOL_DRAW, shell=sds.hud_shell(stf), pen=True,
                                   pen_need=sds.pen_blocker(node))["desc"]          # what the state's HUD shows
        _r, new, added = new_locks(lambda: sds.pen_key(stf, "finish"))
        HH = [np.asarray(ga.lock_handles(node, [lk.id])[lk.id]["points"], float) for lk in new]
        allS = np.concatenate([np.asarray(ga.lock_spines(node, [lk.id])[lk.id]["spine"]["P"], float) for lk in new]) \
            if new else np.zeros((0, 3))
        hS, insS = heights_mm(allS)
        hH = [heights_mm(H)[0] for H in HH]
        free[case] = {"placed": placed, "where": where, "plane_at_root_depth": depth_same, "after_ctrl": n_ctrl,
                      "after_back": n_back, "layer_said": layer_said,
                      "moved_cm": [round(float(x * U), 3) for x in moved], "hud": hud_desc,
                      "locks": [lk.name for lk in new], "steps": added, "symmetric_scalp": symmetric,
                      "handles": [len(H) for H in HH],
                      "root_on_skin_mm": [round(float(abs(h[0])), 4) for h in hH],
                      "handles_over_guard": bool(all((h[1:] >= sd.GUARD_MM - 1e-3).all() for h in hH)),
                      "spine_under_scalp": int(((hS < -0.05) & insS).sum())}
        if new:
            hou.undos.performUndo()
            free[case]["one_undo_takes_all"] = not [lk for lk in ga.read_data(node).locks
                                                    if lk.id in {x.id for x in new}]
    ct.VIEW.picked, ct.VIEW.hidden = sid, set()
    C.add("pen_without_a_shell", all(
        v["placed"] == 5 and v["where"] == ["root"] + ["plane"] * 4 and v["plane_at_root_depth"]
        and v["after_ctrl"] == 4 and v["after_back"] == 3 and v["layer_said"]
        and "Layers need a shell" in v["layer_said"][0] and abs(v["moved_cm"][2] - 3.0) < 0.5
        and float(np.linalg.norm(np.asarray(v["moved_cm"]) - [0.0, 0.0, 3.0])) < 1.0 and v["hud"] == "Draw lock: Pen on the view plane"
        and len(v["locks"]) == (2 if symmetric else 1) and len(v["steps"]) == 1
        and v["steps"][0].startswith(config.UNDO_SPINE["pen"]) and v["handles"][0] == config.HANDLES_MIN
        and max(v["root_on_skin_mm"]) < 0.2 and v["handles_over_guard"] and v["spine_under_scalp"] == 0
        and v.get("one_undo_takes_all") for v in free.values()), free,
        "root on the skin (0.2 mm), handles on the view plane, Ctrl + click / Backspace / drag in another view, - / + say a "
        "shell is needed, Enter: ONE undo step (twin when the scalp is symmetric), the guard, one undo takes it all (3 handles: the same curve at HANDLES_MIN)")
    del st._hud_template
    # O off
    sds.pen_key(st, "toggle")
    C.add("pen_o_turns_it_off", not pk.STATE.pen, pk.STATE.pen, "pen off")

    # lead 105's target: hair_bang_11 (lock 31) by 7 clicks on the cap, in the front and a 3/4 view; the layer that
    # suits it best is reported (the clicks follow the spine's pixels; the handles land on the cap at that layer)
    sp = spines()
    T = sp.get(31)
    if T is not None:
        pk.update(pen=True)
        seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(T, axis=0), axis=1))]
        tlen = float(seg[-1] * U)
        def pen_trace(sid_, tag=""):
            """hair_bang_11 by 6-8 clicks on the shell sid_ in the front and a 3/4 view (best of the layers)."""
            out = {}
            for view, rot in (("front", (0, 0, 0)), ("three_quarter", (-10, 55, 0))):
                stv = PenStub(rot)
                best, tried = None, []
                for layer in (0.0, 5.0, 10.0, 15.0):
                    for n in (6, 7, 8):
                        ct.VIEW.picked = sid_
                        ct.VIEW.layers[sid_] = layer
                        ts = np.linspace(0, seg[-1], n)
                        picks = np.stack([np.interp(ts, seg, T[:, k]) for k in range(3)], 1)
                        picks[0] = scalp.closest(picks[:1])[0][0]
                        for X in picks:
                            click(stv, X)
                        _r, new, added = new_locks(lambda: sds.pen_key(stv, "finish"))
                        mine = [lk for lk in new if lk.curve and np.linalg.norm(np.asarray(lk.curve[0]) - picks[0]) * U < 2]
                        if not mine:
                            stv.pen_lock = None
                            if new or added:
                                hou.undos.performUndo()
                            continue
                        S = np.asarray(ga.lock_spines(node, [mine[0].id])[mine[0].id]["spine"]["P"], float)
                        d = np.linalg.norm(S[:, None] - T[None], axis=2).min(1) * U
                        hS, insS = heights_mm(np.concatenate([np.asarray(ga.lock_spines(node, [lk.id])[lk.id]["spine"]["P"],
                                                                         float) for lk in new]))
                        m = {"layer": layer, "clicks": n, "lock": mine[0].name, "twin": len(new) == 2,
                             "steps": added, "max_off_cm": round(float(d.max()), 2), "mean_off_cm": round(float(d.mean()), 2),
                             "length_cm": round(float(np.linalg.norm(np.diff(S, axis=0), axis=1).sum() * U), 2),
                             "target_cm": round(tlen, 2), "under_scalp": int(((hS < -0.05) & insS).sum()),
                             "past": int(ps.STATS["draws"][-1].get("past", 0)) if ps.STATS["draws"] else None}
                        tried.append([layer, n, m["max_off_cm"], m["mean_off_cm"], m["under_scalp"]])
                        if best is None or m["mean_off_cm"] < best["mean_off_cm"]:
                            best = m
                        hou.undos.performUndo()
                if best is not None:
                    best["tried_layer_clicks_max_mean_under"] = tried
                out[view] = best
                if tag:
                    continue
                C.add(f"pen_bang_11_{view}", best is not None and best["max_off_cm"] < 3.0 and best["under_scalp"] == 0
                      and len(best["steps"]) == 1, best, "max off the target under 3 cm (D4's limit), 0 under the scalp, one "
                      "undo step (best of layers 0 / 5 / 10 / 15 mm and 6 / 7 / 8 clicks)")
            return out

        l3_cap = L3_CAP if L3_CAP is not None and ga.read_data(node).shell(L3_CAP) is not None else None
        ct.VIEW.hidden = {l3_cap} - {None}             # one cap at a time: the other lies over the same crown
        pen_trace(sid)
        if l3_cap is not None:
            # L3: the same trace on the finished L3 cap (rings out, ring 4's front pulled down to the bangs)
            ct.VIEW.hidden = {sid}
            got = pen_trace(L3_CAP, "_l3_cap")
            ct.VIEW.picked, ct.VIEW.hidden = sid, {l3_cap}
            C.add("pen_bang_11_on_the_l3_cap", None,
                  {v: (None if b is None else {"ok": b["max_off_cm"] < 3.0 and b["under_scalp"] == 0,
                                                **{k: b[k] for k in ("layer", "clicks", "max_off_cm", "mean_off_cm",
                                                                     "under_scalp", "steps")}})
                   for v, b in got.items()},
                  "report: hair_bang_11 by 6-8 clicks on the finished L3 cap; under 3 cm and 0 under the scalp is the aim")
        # no shell (the user, 2026-12-12): 6-8 clicks on the spine's pixels in the front view (each handle at the
        # depth of the one before), then in the 3/4 view each handle dragged onto the spine's pixel there (on the view
        # plane through itself: depth), as an artist fixes depth by orbiting
        ct.VIEW.picked = None
        stf = PenStub()
        stf.draw_ring = _Ring()
        VIEWS = {"front": (0, 0, 0), "three_quarter": (-10, 55, 0), "side": (0, 90, 0)}
        FLOWS = {"front_then_three_quarter": ["three_quarter"],
                 "front_three_quarter_front_three_quarter": ["three_quarter", "front", "three_quarter"],
                 "front_then_side": ["side"]}
        results = {}
        for flow, fixes in FLOWS.items():
            best, tried = None, []
            for n in (6, 7, 8):
                stf.eye, stf.M = camera(VIEWS["front"])
                stf.pen_lock = None
                ts = np.linspace(0, seg[-1], n)
                picks = np.stack([np.interp(ts, seg, T[:, k]) for k in range(3)], 1)
                picks[0] = scalp.closest(picks[:1])[0][0]
                for X in picks:
                    fclick(stf, X)
                front_H = stf.pen_lock.handles() if stf.pen_lock else None
                front_off = float(np.linalg.norm(front_H - picks, axis=1).max() * U) if front_H is not None and \
                    len(front_H) == n else None
                for view in fixes:                 # each handle dragged onto the spine's pixel in that view
                    stf.eye, stf.M = camera(VIEWS[view])
                    for k in range(1, n):
                        fdrag(stf, np.asarray(stf.pen_lock.P[k], float), picks[k])
                _r, new, added = new_locks(lambda: sds.pen_key(stf, "finish"))
                mine = [lk for lk in new if lk.curve and np.linalg.norm(np.asarray(lk.curve[0]) - picks[0]) * U < 2]
                if not mine:
                    if new or added:
                        hou.undos.performUndo()
                    continue
                S = np.asarray(ga.lock_spines(node, [mine[0].id])[mine[0].id]["spine"]["P"], float)
                dd = np.linalg.norm(S[:, None] - T[None], axis=2).min(1) * U
                allS = np.concatenate([np.asarray(ga.lock_spines(node, [lk.id])[lk.id]["spine"]["P"], float)
                                       for lk in new])
                hS, insS = heights_mm(allS)
                m = {"clicks": n, "lock": mine[0].name, "twin": len(new) == 2, "steps": added,
                     "front_only_handles_off_cm": round(front_off, 2) if front_off is not None else None,
                     "max_off_cm": round(float(dd.max()), 2), "mean_off_cm": round(float(dd.mean()), 2),
                     "length_cm": round(float(np.linalg.norm(np.diff(S, axis=0), axis=1).sum() * U), 2),
                     "target_cm": round(tlen, 2), "under_scalp": int(((hS < -0.05) & insS).sum())}
                tried.append([n, m["max_off_cm"], m["mean_off_cm"], m["under_scalp"]])
                if best is None or m["mean_off_cm"] < best["mean_off_cm"]:
                    best = m
                hou.undos.performUndo()
            if best is not None:
                best["tried_clicks_max_mean_under"] = tried
            results[flow] = best
        ok = {f: b is not None and b["max_off_cm"] < 3.0 and all(t[3] == 0 for t in b["tried_clicks_max_mean_under"])
              and len(b["steps"]) == 1 for f, b in results.items()}
        C.add("pen_bang_11_no_shell_front_then_three_quarter", None, {"ok": ok, **results},
              "report: 6-8 clicks in the front view, then each handle dragged onto its pixel in the views named; "
              "under 3 cm and 0 under the scalp is the aim")
        C.add("pen_bang_11_no_shell", any(ok.values()) and all(all(t[3] == 0 for t in b["tried_clicks_max_mean_under"])
                                                              for b in results.values() if b),
              {f: (b["max_off_cm"], b["mean_off_cm"]) if b else None for f, b in results.items()},
              "under 3 cm by one of the view orders, 0 under the scalp in every try")
        ct.VIEW.picked = sid
        pk.update(pen=False)
    else:
        C.add("pen_bang_11_front", False, None, "lock 31 not found")
    ct.VIEW.layers[sid] = 0.0
    pk.update(tool=pk.TOOL_SELECT)

C.write(done=True)
print("passed" if all(i["pass"] is not False for i in C.items) else "FAILED", [i["item"] for i in C.items
                                                                             if i["pass"] is False])
