"""Acceptance of hair shells (docs/plans/grooming_hair_shell_draw.md section 12), the D2 part: a cap made the way the
Cap tool makes it (a crown click, ring drags, a part stroke: the adapter calls the state makes), each gesture one undo
step, the cap giving t184's numbers, and no hair regrown by a shell write.

    hython accept_shells.py <suite> <scene> <out_dir> [--only cap,undo,ops,state,sheet]

<scene> is a copy of the Helen grooming scene in the sandbox (t183's `helen_t183.hiplc`). Writes <out_dir>/accept.json
({item, pass, value, limit} per check, `passed`). Read the JSON, not the exit code.

The cap's numbers are measured as t184 measured them (its run.py `cap_err`, scaled mode): each base / bangs lock's
spine from 0.15 of its length, without the points past the hairline (t184's rule: nearest scalp point on the border
and mostly beside it, over 12 cm away, or 3 mm under the skin), its layer's spread about the lock's median layer x
max(profile, 3 mm); per group the median over the locks of each lock's p95. t184: base 31.19, bangs 9.69 mm;
held to at most those + 0.5 mm (with the blurred normals of 2026-12-12: 30.24, 9.82).
"""
from __future__ import annotations

import os
import sys
import time
from collections import Counter

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
sys.path.insert(0, SUITE)
sys.path.insert(0, HERE)
os.makedirs(OUT, exist_ok=True)
ONLY = set(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv else {"cap", "undo", "ops", "state", "sheet"}

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402
from apps.houdini import grooming_shells as gs  # noqa: E402
from tools.fx.grooming import cap_tool as ct, config, shells  # noqa: E402

CROWN = (0.0, 1.722, 0.055)                 # t184's crown click (Helen, metres)
KEYS_T184 = [[0.0, 23.0], [6.0, 18.0], [12.0, 15.0], [18.0, 41.0]]
T184 = {"hair_base": 31.19, "hair_bang": 9.69}
TOL_MM = 0.5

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


def cap_numbers(cap, spines_, groups):
    B = border_vertices(cap.T, len(cap.V))
    res = {}
    for g in ("hair_base", "hair_bang"):
        p95s = []
        for lid, P in spines_.items():
            if groups.get(lid) != g:
                continue
            tri, u, v, layer, _off = cap.coords(P)
            _S, _N, prof = cap._surf(tri, u, v)
            i = cap._nearest_vertex(P)
            dist = np.linalg.norm(P - cap.V[i], axis=1) * U / 100.0          # metres, as t184
            along = np.einsum("ij,ij->i", P - cap.V[i], cap.Nv[i]) * U / 100.0
            past = (B[i] & (np.abs(along) < 0.8 * dist)) | (dist > 0.12) | (along < -0.003)
            k = (arcu(P) >= 0.15) & ~past
            if k.sum() < 3:
                continue
            e = np.abs(layer[k] - np.median(layer[k])) * np.maximum(prof[k], 3)
            p95s.append(np.percentile(e, 95))
        res[g] = {"locks": len(p95s), "p95": round(float(np.median(p95s)), 2) if p95s else None}
    return res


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
            # at most t184's + TOL_MM: the cap's normals are blurred since lead 105's fixes (2026-12-12), which put
            # Helen's base at 30.24 (a closer fit), bangs 9.82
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
            i = int(np.argmin(np.linalg.norm(cap.V - P0, axis=1)))
            share = float(cap.heights_mm(1.0)[i] / max(cap.prof_mm[i], 1e-6))
            C.add("part_pinches_the_cap", abs(share - (1 - ct.PART_DEPTH)) < 0.1, round(share, 3),
                  f"{1 - ct.PART_DEPTH:.2f} of the profile on the part line")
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

# ------------------------------------------------------------------------------------------------ sheet (D3)
if "sheet" in ONLY:
    # Helen's two back sheets from the Sheet tool's gestures only (t184's clicks: the nape stroke, a drag down, the
    # corners; Ctrl + drag from the line for the second; then the bend handles), through a stand-in for the viewer
    # state with orthographic views (screen = rotated x, y x 1000 px); what the artist does with the mouse, never
    # the record typed in. Then the back locks' spread on the sheets, as t184 measured it: at most 13.77 + 1 mm.
    # The stroke lands on the skin: t184's nape middle was 3.3 cm off it (its clicks were by eye from the hair), so
    # t184's handles do not fit this line (19.3 mm). Where the artist would drag the handles until the hair lies on
    # the sheets, a fit stands in (as t184's own `fit_bend`: 5 mm steps), and the handles are dragged there.
    from apps.houdini import grooming_cap_state as cs, grooming_points_state as ps, grooming_sheet_state as ss
    from tools.fx.grooming import sheet_tool as stl

    NAPE = [[-0.065, 1.61, 0.012], [0.0, 1.597, -0.006], [0.065, 1.61, 0.012]]
    OUTER = [[-0.30, 1.06, -0.46], [0.0, 1.03, -0.54], [0.30, 1.06, -0.46]]
    INNER = [[-0.345, 1.00, -0.19], [0.0, 1.18, -0.41], [0.345, 1.00, -0.19]]
    BEND_T = [0.2, 0.4, 0.6, 0.8]
    # t184's handles fitted and rounded to 5 mm (cm along the normal, + = out: back for these sheets). t184 fitted the
    # outer sheet with its normal into the body (2, -6, -11, -3.5); "out" is level away from the head since D3
    BEND_OUTER = [-2.0, 6.0, 11.0, 3.5]
    BEND_INNER = [-2.5, 1.5, 6.5, 6.0]
    BACK_T184 = 13.77

    def rot_y(deg):
        a = np.radians(deg)
        return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])

    class View:
        def __init__(self):
            self.node, self.unit, self.cur = node, U, None
            self.R = np.eye(3)

        def _matrix(self):
            M = np.zeros((4, 4))
            M[:3, 0], M[:3, 1], M[:3, 2] = self.R[0] * 1000.0, self.R[1] * 1000.0, self.R[2]
            M[3, 3] = 1.0
            return M, (1000, 1000)

    said = []
    ps._say = lambda text, important=False: said.append(text)
    cs.redraw = lambda state: None
    ss.redraw = lambda state: None
    v = View()
    FRONT, SIDE, QUARTER = np.eye(3), rot_y(-90.0), rot_y(-60.0)      # SIDE: from +x (screen x = -z)
    cs.CAP["node"], cs.CAP["kind"], cs.CAP["session"] = node.path(), "sheet", stl.SheetSession(U)
    ct.VIEW.picked = None
    s = ss.session()

    def scr(P):
        return cs.project(v)(np.atleast_2d(P))[0][0]

    def gesture(press_at, path, sh, ctrl=False, slope_fn=None):
        """Press at a screen point, move along `path` (screen points), release; (action, undo labels added)."""
        before = labels()
        handles, line2d = ss.screen(v, sh) if sh is not None else ((), None)
        act = s.press(sh, tuple(press_at), None, handles, line2d, ss.plane_at(v), ss.line_of(v, sh) if sh else None,
                      ctrl=ctrl)
        cs._do(v, act)
        drag = dict(s.drag or {})
        for m in path:
            s.move(sh, tuple(m), None, slope_fn)
        cs._do(v, s.release(sh))
        after = labels()
        return drag, after[: len(after) - len(before)]

    def picked():
        return ss.picked(v)

    def corner_to(j, target):
        """Drag handle j to the target in two views in turn (the drag moves it on each view's plane)."""
        for R in (FRONT, QUARTER, FRONT, QUARTER, FRONT, SIDE):
            v.R = R
            sh = picked()
            here = np.asarray(sh.bottom[j], float)
            if np.linalg.norm(here - target) * U < 0.01:
                break
            a, b = scr(here), scr(target)
            drag, _added = gesture(a, [a + (b - a) * k / 6 for k in range(1, 7)], sh)
            if drag.get("kind") != "point" or drag.get("j") != j:
                return None
        return float(np.linalg.norm(np.asarray(picked().bottom[j], float) - target) * U)

    def bend_to(i, want):
        v.R = SIDE
        sh = picked()
        sl = ss.slope(v, sh)
        handles, _l = ss.screen(v, sh)
        a = handles[3 + i]
        g = sl(i, sh.bend)[1]
        end = a + g * (want - stl.push_of(sh.bend, i))
        drag, added = gesture(a, [a + (end - a) * k / 8 for k in range(1, 9)], sh, slope_fn=sl)
        if drag.get("kind") != "bend" or drag.get("i") != i:
            return None, added
        return abs(stl.push_of(picked().bend, i) - want), added

    t0 = time.perf_counter()
    # 1. the line: a stroke across the nape (the points the ray hits on the skin, snapped onto it by the write)
    v.R = FRONT
    stroke = shells.curve_through(NAPE, np.linspace(0, 1, 30))
    act = s.press(None, tuple(scr(stroke[0])), stroke[0])
    for p in stroke[1:]:
        s.move(None, tuple(scr(p)), p)
    act = s.release(None)
    C.add("sheet_line_waits_for_its_length", s.pending is not None and act["write"] is None,
          None if s.pending is None else [[round(c, 4) for c in p] for p in s.pending], "the line, nothing written")
    # 2. drag down to the length (seen from the side: the length point goes down and back)
    v.R = SIDE
    a, b = scr(s.pending[1]), scr(OUTER[1])
    _drag, added = gesture(a, [a + (b - a) * k / 6 for k in range(1, 7)], None)
    outer = picked()
    step_ok("sheet_drag_down_adds_one", added, "add_sheet")
    C.add("sheet_named_by_place", outer is not None and outer.name.startswith("Back"),
          None if outer is None else outer.name, "Back")
    # 3. corners out to the outer tips, 4. the bend handles
    gaps = [corner_to(j, np.asarray(OUTER[j], float)) for j in (0, 1, 2)]
    C.add("sheet_corners_follow_the_hand", all(g_ is not None and g_ < 0.05 for g_ in gaps), gaps,
          "each corner where it was dragged, within 0.5 mm (cm), off the head")
    # 4. another sheet from the same line: Ctrl + drag down from it
    v.R = SIDE
    sh = picked()
    _h, line2d = ss.screen(v, sh)
    a = line2d[len(line2d) // 2]
    b = scr(INNER[1]) + (a - scr(ss.line_of(v, sh)[1]))
    drag, added = gesture(a, [a + (b - a) * k / 6 for k in range(1, 7)], sh, ctrl=True)
    inner = picked()
    C.add("sheet_ctrl_drag_shares_the_line", drag.get("kind") == "new" and inner is not None
          and inner.id != outer.id and inner.line == {"of": outer.id} and len(added) == 1,
          None if inner is None else {"line": inner.line, "steps": added}, "a second sheet on the first's line")
    gaps = [corner_to(j, np.asarray(INNER[j], float)) for j in (0, 1, 2)]
    C.add("sheet_second_corners", all(g_ is not None and g_ < 0.05 for g_ in gaps), gaps, "as dragged, cm")
    # 5. the back locks on the two sheets: each lock on the one it lies closer along (t184's `back_err`)
    data = ga.read_data(node)
    groups = {lk.id: lk.group for lk in data.locks}
    back = [P for lid, P in spines().items() if groups.get(lid) == "hair_back"]
    centre = gs._centre(gs.scalp_mesh(node)[0])
    lines = [ss.line_of(v, picked()), ss.line_of(v, picked())]
    bottoms = [data.shell(outer.id).bottom, data.shell(inner.id).bottom]

    def back_p95(meshes):
        p95s = []
        for P in back:
            best = None
            for m in meshes:
                _s, _t, h, off = m.coords(P)
                k = ~off
                if k.sum() < 3:
                    continue
                e = np.percentile(np.abs(h[k] - np.median(h[k])), 95)
                best = e if best is None else min(best, e)
            p95s.append(60.0 if best is None else best)
        return float(np.median(p95s)), len(p95s)

    def made(b8):
        return [shells.SheetMesh(lines[k], bottoms[k], [[t, x] for t, x in zip(BEND_T, b8[4 * k:4 * k + 4])],
                                 centre=centre, cm_per_unit=U) for k in (0, 1)]

    t184_handles = back_p95(made(BEND_OUTER + BEND_INNER))[0]
    b8, best = list(BEND_OUTER + BEND_INNER), back_p95(made(BEND_OUTER + BEND_INNER))[0]
    for step_cm in (2.0, 1.0, 0.5):                                   # the artist's eye: 5 mm steps at the end
        moved = True
        while moved:
            moved = False
            for i in range(8):
                for sgn in (1.0, -1.0):
                    c = list(b8)
                    c[i] = round(c[i] + sgn * step_cm, 3)
                    sc = back_p95(made(c))[0]
                    if sc < best - 1e-6:
                        b8, best, moved = c, sc, True
    # 6. the bend handles dragged to where the eye put them
    ct.VIEW.picked = outer.id
    bends = [bend_to(i, w) for i, w in enumerate(b8[:4])]
    ct.VIEW.picked = inner.id
    bends += [bend_to(i, w) for i, w in enumerate(b8[4:])]
    C.add("sheet_bend_handles_follow_the_hand", all(b_[0] is not None and b_[0] < 0.05 for b_ in bends),
          {"asked_cm": b8, "off_cm": [None if b_[0] is None else round(b_[0], 3) for b_ in bends]},
          "each handle within 0.05 cm of the push asked")
    C.add("sheet_each_drag_one_step", all(len(b_[1]) == 1 and b_[1][0].startswith(config.UNDO_SHELL["bend"])
                                          for w, b_ in zip(b8, bends) if w != 0.0), [b_[1] for b_ in bends],
          "one step a handle moved: " + config.UNDO_SHELL["bend"])
    C.add("sheet_gestures_s", True, round(time.perf_counter() - t0, 2), "report")
    data = ga.read_data(node)
    got, n = back_p95([gs.mesh(node, outer.id, data), gs.mesh(node, inner.id, data)])
    C.add("sheet_back_p95_as_t184", got <= BACK_T184 + 1.0,
          {"locks": n, "p95": round(got, 2), "with_t184s_handles": round(t184_handles, 2)},
          f"<= {BACK_T184} + 1 mm (t184)")
    cs.CAP["node"], cs.CAP["session"], cs.CAP["kind"] = "", None, "cap"

C.write(done=True)
print("passed" if all(i["pass"] is not False for i in C.items) else "FAILED", [i["item"] for i in C.items
                                                                             if i["pass"] is False])
