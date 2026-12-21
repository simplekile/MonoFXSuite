"""A drag carries the lock's own hair (t232, the user 2026-12-16), everything but the viewport's draw:

    hython accept_drag_hair.py <suite> <groom scene> <out_dir> [<lock> <lock> ...]

The scene is read, never saved over. Per lock: the carried hair is the strands on screen (places, colours, materials);
the node leaves them out and draws them again byte for byte, no strand grown, the Groom output untouched; what it costs;
how far the carried hair lies from the hair after the release, per gesture. No GUI, no render."""
from __future__ import annotations

import os
import statistics
import sys
import time

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path[:0] = [SUITE, SUITE + "/tests/houdini/grooming"]

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402

ga, node = lib.open_scene(SUITE, SCENE)
from apps.houdini import grooming_carry as gc, grooming_masks as gm  # noqa: E402

os.makedirs(OUT, exist_ok=True)
C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE})
U, clock = float(node.evalParm("unit_cm")), time.perf_counter
data = ga.read_data(node)
NAMES = {lk.name: lk.id for lk in data.locks}
node.parm("shot_deform").set(0)
node.parm("shade").set(0)
ga.set_display(node, "hair", "lock")
picked = sys.argv[4:] or ["hair_back_01", "hair_bang_02"]
rest = [lk.id for lk in data.locks if lk.name not in picked and lk.shown and not lk.excluded and not lk.drawn]
ids = [NAMES[n] for n in picked]


def view(locks):
    ga.set_focus(node, locks)
    ga.set_strands(node, locks)
    node.cook()


def drawn():
    """The display as bytes: every point's place, every prim's lock."""
    g = node.geometry(0)
    inside = sum(p.getEmbeddedGeometry().intrinsicValue("pointcount") for p in g.iterPrims()
                 if p.type() == hou.primType.PackedGeometry)
    return g.pointFloatAttribValuesAsString("P"), g.primIntAttribValuesAsString("lock_id"), inside


def ms(s):
    return round(1000.0 * s, 1)


def strands(g):
    """(points, points a strand) of curves."""
    P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
    vprim, _ = gm._vertex_tables(g)
    return P, np.bincount(vprim, minlength=g.intrinsicValue("primitivecount"))


for shade in (0, 1):
    node.parm("shade").set(shade)
    for label, locks in [(n, [NAMES[n]]) for n in picked] + [(f"{k} locks", (ids + rest)[:k]) for k in (5, 20)]:
        view(locks)
        tag = f"{label}, Shade {'on' if shade else 'off'}"
        before, grown = drawn(), ga.hair_cache()
        rest_hair = ga._cooked(node, "GROOM_REST").pointFloatAttribValuesAsString("P")
        puts, put0 = [], type(grown).put
        type(grown).put = lambda self, *a, **k: puts.append(a[1]) or put0(self, *a, **k)
        t = clock()
        dp = gc.DragPreview(node, locks)
        bind = clock() - t
        h = dp.hair
        ticks, makes = [], []
        for k in range(15):
            moved = {i: b["S"] + np.linspace(0, 1, len(b["S"]))[:, None] ** 2 * [0, 0, 0.1 * (k + 1) / U]
                     for i, b in dp.locks.items()}
            t = clock()
            g = h.geometry(moved, hold=set(locks))
            ticks.append(clock() - t)
        same = h.geometry()
        off = float(np.abs(np.frombuffer(same.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3) - h.P).max()) * U
        t = clock()
        ga.set_carried(node, locks)
        node.cook()
        hide = clock() - t
        left = node.node("hair_in_use").geometry()
        lid = np.frombuffer(left.primIntAttribValuesAsString("lock_id"), np.int32)
        gone = sum(p.getEmbeddedGeometry().intrinsicValue("pointcount") for p in left.iterPrims()
                   if p.type() == hou.primType.PackedGeometry and lid[p.number()] in locks)
        loose = int(np.isin(lid, locks).sum()) - len(locks)
        # one strand a lock stays, all on its root (`_stand_in`): the viewport keeps its way of drawing the others
        long = max((p.intrinsicValue("measuredperimeter") for p in left.iterPrims()
                    if p.type() != hou.primType.PackedGeometry and lid[p.number()] in locks), default=0.0)
        groom_same = ga._cooked(node, "GROOM_REST").pointFloatAttribValuesAsString("P") == rest_hair
        t = clock()
        gc.show_again(node)
        node.cook()
        back = clock() - t
        type(grown).put = put0
        C.add(f"{tag}: starts where it lies", off < 1e-3, f"{off:.1e} cm", "< 0.001")
        C.add(f"{tag}: the node leaves it out, the Groom output keeps it", gone == 0 and loose == len(locks) and
              long == 0 and groom_same, [gone, loose, long, groom_same], [0, len(locks), 0, True])
        C.add(f"{tag}: drawn again as before, nothing grown", drawn() == before and not puts, len(puts), 0)
        names = {a.name() for a in h.geo.pointAttribs()} | {a.name() for a in h.geo.primAttribs()}
        C.add(f"{tag}: the look comes along", {"Cd", "width"} <= names and (not shade or "shop_materialpath" in names),
              sorted(names), "Cd, width, the material with Shade")
        tick = statistics.median(ticks)
        C.add(f"{tag}: a tick without the draw", tick < 0.033,
              {"ms": ms(tick), "max": ms(max(ticks)), "one_in": h.one_in, "strands": h.strands, "points": len(h.P),
               "bind_ms": ms(bind), "hide_ms": ms(hide), "show_ms": ms(back)}, "33 ms")
        if h.one_in > 1:
            # 1 in N, evenly: each root left out has a kept one near, against N roots' worth of skin
            full = gc.shown_hair(node, locks[:1], 10 ** 9)[0]
            P, n = strands(full)
            R = P[np.concatenate([[0], np.cumsum(n)[:-1]])]
            K = R[::h.one_in]
            near = np.sqrt(((R[:, None] - K[None]) ** 2).sum(2)).min(1)
            rng = np.random.default_rng(1)
            chance = np.sqrt(((R[:, None] - R[rng.choice(len(R), len(K), False)][None]) ** 2).sum(2)).min(1)
            C.add(f"{tag}: 1 in {h.one_in} no less even than by chance", near.mean() <= chance.mean() * 1.1,
                  round(float(near.mean()) * U, 3), round(float(chance.mean()) * U, 3))

ga.set_display(node, "mesh", "lock")
view(ids)
dp = gc.DragPreview(node, ids)
C.add("Mesh display: the outline as before, no hair", dp.hair is None and all(len(b["outline"]) for b in dp.locks.values()),
      dp.hair is None, True)
ga.set_display(node, "hair", "lock")
node.parm("shade").set(0)

# ---- the viewer state's own drag functions, its drawables faked (hython has no viewport) ----
from apps.houdini import grooming_points_state as gps  # noqa: E402

LOG = []


class Draws:
    def __init__(self, *a):
        self.log("new")

    def log(self, what):
        LOG.append((what, ga.carried_ids(node)))

    def setGeometry(self, g):
        self.log("geometry")

    def show(self, on):
        self.log("show" if on else "gone")

    def setDisplayMode(self, *a):
        pass

    setTransform = enable = setDisplayMode


class Tool:
    """The state's fields its drag functions read, and those functions."""
    def __init__(self, ids):
        self.node, self.scene_viewer, self.xf = node, None, hou.Matrix4(1)
        self.unit, self.preview, self.carry_hides, self.d_carry_hair = U, {}, set(), None
        self.d_carry_lines, self.d_carry_faces, self.drawables = Draws(), Draws(), []
        self.locks = ga.lock_handles(node, ids)
        for lk in self.locks.values():
            lk.update(world=np.asarray(lk["points"], float), measured=np.asarray(lk["measured"], float),
                      shares=lk["shares"] if lk["uneven"] else [])

    def _tips_only(self, pairs):
        return False

    def _preview_spine(self, lk, w):
        return dp_spines[lk_ids[id(lk)]] + 0.02


for name in ("_carry_start", "_carry_tick", "_carry_hair", "_carry_section_start", "_carry_section", "_carry_clear"):
    setattr(Tool, name, getattr(gps.PointsTool, name))
had = getattr(hou, "SimpleDrawable", None), getattr(hou, "drawableDisplayMode", None)
hou.SimpleDrawable = Draws
hou.drawableDisplayMode = type("M", (), {"CurrentViewportMode": 0})
view(ids)
before, n_err = drawn(), len(gps.STATS["errors"])
tool = Tool(ids)
lk_ids = {id(lk): i for i, lk in tool.locks.items()}
dp_spines = {i: r["spine"]["P"] for i, r in ga.lock_spines(node, ids).items()}
for gesture in ("move", "tilt", "width", "thick"):
    LOG.clear()
    cur = {}
    for k in (1, 2):
        if gesture == "move":
            if k == 1:
                tool._carry_start(cur, ids)
            tool.preview = {i: lk["world"] + 0.01 * k for i, lk in tool.locks.items()}
            tool._carry_tick(cur)
        else:
            if k == 1:
                tool._carry_section_start(cur, ids)
            tool._carry_section(cur, gesture, {i: {1: 0.3 * k + 1.0} for i in ids})
        if k == 1:
            shown = [w for w, hid in LOG if not hid and w == "show"]
    during = ga.carried_ids(node)
    node.cook()
    tool._carry_clear(cur)
    tool.preview = {}
    node.cook()
    C.add(f"state, {gesture}: ours drawn before the node's goes, the node's back before ours goes",
          bool(shown) and during == sorted(ids) and LOG[-1 if LOG[-1][0] == "gone" else 0][0] == "gone" and
          not next(h for w, h in LOG[::-1] if w == "gone"), LOG[:4] + LOG[-2:], "show, [] ... gone, []")
    C.add(f"state, {gesture}: as it was after, no error", drawn() == before and len(gps.STATS["errors"]) == n_err,
          gps.STATS["errors"][n_err:], [])
# X on, Shade off: the same; the other locks' strands stay merged (`_whole_strands`), its own fold on one point (and its packed prim's)
ga.set_strands(node, ga.STRANDS_ALL)
node.cook()


def by_lock():
    """{lock: its strands' points}, whatever the order of the locks."""
    g = node.geometry()
    out = {}
    for p in g.iterPrims():
        if p.type() != hou.primType.PackedGeometry:
            break
    lid = np.frombuffer(g.primIntAttribValuesAsString("lock_id"), np.int32)
    vp, pt = gm._vertex_tables(g)
    P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
    for i in np.unique(lid):
        own = pt[lid[vp] == i]
        out[int(i)] = P[own].tobytes()
    return out


before, cur = by_lock(), {}
tool._carry_section_start(cur, ids)
tool._carry_section(cur, "width", {i: {1: 1.5} for i in ids})
t = time.perf_counter()
node.cook()
ms = 1000 * (time.perf_counter() - t)
gone = by_lock()
C.add("X on, Shade off: the dragged locks are left out, the others as they were", ga.carried_ids(node) == sorted(ids) and
      all(len(set(np.frombuffer(gone[i], "V12").tolist())) <= 2 < len(before[i]) // 12 for i in ids) and all(gone[i] == before[i] for i in before if i not in ids),
      {"hide_ms": round(ms, 1)})
tool._carry_clear(cur)
node.cook()
C.add("X on, Shade off: as it was after", by_lock() == before and tool.d_carry_hair is None)
ga.set_focus(node, [])
node.cook()
C.add("X on, Shade off: the same strands as merged in one go", by_lock() == before)


def kinds():
    """What the viewport picks its drawing by: the attributes of output 0, the prim types and the detail values."""
    g = node.geometry()
    out = {(w, a.name()): (str(a.dataType()), a.size()) for w, of in (("point", g.pointAttribs), ("prim", g.primAttribs),
                                                                     ("vertex", g.vertexAttribs)) for a in of()}
    out.update({("detail", a.name()): g.attribValue(a) for a in g.globalAttribs()})
    out["types"] = sorted({str(p.type()) for p in g.iterPrims()})
    return out


def inside(box, small):
    """`small` lies in `box`: the strand that stays adds nothing outside the groom (F frames by the box)."""
    return all(a <= b + 1e-5 for a, b in zip(box.minvec(), small.minvec())) and \
        all(b <= a + 1e-5 for a, b in zip(box.maxvec(), small.maxvec()))


for shade in (0, 1):
    node.parm("shade").set(shade)
    for x in (0, 1):
        for few in (ids[:1], ids):
            view(few)
            ga.set_strands(node, ga.STRANDS_ALL if x else few)
            node.cook()
            rest, box = kinds(), node.geometry().boundingBox()
            ga.set_carried(node, few)
            node.cook()
            hidden, tiny = kinds(), node.geometry().boundingBox()
            ga.set_carried(node, None)
            node.cook()
            C.add(f"Shade {shade}, X {x}, {len(few)} dragged: output 0 keeps its attributes and prim types", hidden == rest and
                  inside(box, tiny), {str(k): (rest.get(k), hidden.get(k)) for k in set(rest) | set(hidden)
                                       if rest.get(k) != hidden.get(k)}, {})
node.parm("shade").set(0)
hou.SimpleDrawable, hou.drawableDisplayMode = had

# ---- the carried hair against the hair after the release ----
SHARES = (0.0, 0.5, 1.0)


def at(P, n):
    s = np.concatenate([[0], np.cumsum(n)[:-1]])
    return np.stack([P[s + np.minimum((u * (n - 1)).round().astype(int), n - 1)] for u in SHARES], 1)


def size(Q, axis):
    """Centre, and the spread along the lock's width axis and across it, per share."""
    out = []
    for k in range(len(SHARES)):
        c = Q[:, k].mean(0)
        a = (Q[:, k] - c) @ axis[k]
        out.append((c, float(a.std()) * U, float(np.sqrt(max(((Q[:, k] - c) ** 2).sum(1).mean() - (a ** 2).mean(), 0))) * U))
    return out


for name, i in zip(picked, ids):
    view([i])
    lk = ga.lock_handles(node, [i])[i]
    lk["world"] = np.asarray(lk["points"], float)
    lk["measured"] = np.asarray(lk["measured"], float)
    lk["shares"] = lk["shares"] if lk["uneven"] else []
    K, keep = lk["count"], node.parm("groom_data").unexpandedString()
    split = node.parm("regions").eval().freeze()
    dp = gc.DragPreview(node, [i])
    side = dp.locks[i]["A"][24]
    body = list(range(1, K - 1))
    moves = [("tip 3 cm", "move", [K - 1], 3.0), ("middle 2 cm", "move", [K // 2], 2.0),
             ("all but the root 3 cm", "move", list(range(1, K)), 3.0), ("root 1 cm", "move", [0], 1.0),
             ("tilt 40 deg", "tilt", body, np.radians(40)), ("width x1.6", "width", body, 1.6),
             ("depth x1.6", "thick", body, 1.6)] + ([("tip width x2", "width", [K - 1], 2.0)] if lk["tip"] else [])
    for label, what, ks, v in moves:
        if what == "move":
            W = lk["world"].copy()
            W[ks] += side * v / U
            ga.set_points(node, {i: W.tolist()})
            move = {"spines": {i: None}, "hold": set() if 0 in ks else {i}}
        else:
            by, tips = {i: {k: float(v) for k in ks}}, bool(lk["tip"]) and ks == [K - 1]
            move = gc.section_move(dp, {i: lk}, what, by, tips)
            if what == "tilt":
                ga.set_tilt(node, by, add=True)
            elif tips:
                from tools.fx.grooming import points_keys as pk
                ga.set_tip(node, {i: pk.tip_after(lk["tip"][what], v)}, what)
            else:
                ga.set_section(node, by, what, mul=True)
        node.cook()
        after = ga.lock_spines(node, [i])[i]["spine"]
        if what == "move":
            move["spines"] = {i: after["P"]}
        axis = [after["axis"][int(round(u * (len(after["P"]) - 1)))] for u in SHARES]
        drag, real = at(*strands(dp.hair.geometry(**move))), at(*strands(gc.shown_hair(node, [i], 10 ** 9)[0]))
        was = at(*strands(dp.hair.geo))
        a, b, z = size(drag, axis), size(real, axis), size(was, axis)
        off = [round(float(np.linalg.norm(p[0] - q[0])) * U, 2) for p, q in zip(a, b)]
        wide = [[round(x, 2) for x in (z[k][1], a[k][1], b[k][1])] for k in range(3)]
        deep = [[round(x, 2) for x in (z[k][2], a[k][2], b[k][2])] for k in range(3)]
        # a move re-deals a lock's strands at the release (its roots and joins are laid out again), so it is reported;
        # what is held is that a section drag shows the size the release gives. An opened tip is reported too: Clump's
        # gathers let go there at the release, which no carry of the strands shows
        size_off = max(abs(a[k][1 + (what == "thick")] - b[k][1 + (what == "thick")]) for k in (1, 2))
        C.add(f"{name}, {label}: the carried hair against the release", None if what in ("move", "tilt") or label.startswith("tip") else size_off < 0.5,
              {"centre off root / middle / tip": off, "width before / carried / real": wide, "depth": deep}, "size within 0.5 cm")
        node.parm("groom_data").set(keep)
        node.parm("regions").set(split)
        node.cook()
C.write(done=True)
print("failed:", [i["item"] for i in C.items if i["pass"] is False])
