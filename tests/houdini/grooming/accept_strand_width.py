"""Thickness (a lock's own strand width, mm) and its ramp along the strand, wherever the strands go:

    hython accept_strand_width.py <suite> <groom scene> <project> <out_dir> [<old suite>]

<project>: as accept_shot_work.py's (shot sh025, anim publish v002, frames 3-9); it is copied. The scene is read, never
saved over. Checked at every point of every strand: the Groom output, the viewport's strands (Quick shade off and on), the
hair a drag carries, the published USD, the shot's cache; Thick middle against the hand groom's measured widths; only the locks asked for regrow
and the strands stay where they are. <old suite> (schema 20, Strand root / Strand tip): a groom that sets nothing has its
widths to the byte, its stored roots and tips open with their shape, an edit costs no more. No GUI, no render."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time

SUITE, SCENE, SOURCE, OUT = (a.replace("\\", "/") for a in sys.argv[1:5])
sys.path[:0] = [SUITE, SUITE + "/tests/houdini/grooming"]

import hou  # noqa: E402
import numpy as np  # noqa: E402
from pxr import Usd, UsdGeom  # noqa: E402

import accept_lib as lib  # noqa: E402

PROJ = OUT + "/project"
if os.path.isdir(PROJ):
    shutil.rmtree(PROJ)
shutil.copytree(SOURCE, PROJ)
ASSET = PROJ + "/01_assets/_characters/char_Helen"
os.makedirs(ASSET + "/04_grooming/work")
ga, node = lib.open_scene(SUITE, SCENE)
from apps.houdini import grooming_shot_work as work  # noqa: E402
from tools.fx.grooming import ramp_curve, shot_files, strand_width  # noqa: E402

C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE, "library": node.type().definition().libraryFilePath()})
hou.hipFile.save(ASSET + "/04_grooming/work/char_Helen_grooming_v001.hiplc")
MM = float(node.evalParm("unit_cm")) * 10.0
NODE_MM = float(node.evalParm("strand_width")) * MM


def strands(geo) -> dict:
    """{lock id: [(points n x 3, widths n) a strand]} of curves with lock_id, widths in mm."""
    P = np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
    W = np.frombuffer(geo.pointFloatAttribValuesAsString("width"), np.float32) * MM
    out, at = {}, 0
    for lid, n in zip(geo.primIntAttribValues("lock_id"), geo.primIntrinsicValues("vertexcount")
                      if hasattr(geo, "primIntrinsicValues") else [p.numVertices() for p in geo.prims()]):
        out.setdefault(int(lid), []).append((P[at:at + n], W[at:at + n]))
        at += n
    return out


def off(got, want) -> float:
    """The largest width difference in mm between two lots of points of one lock, whatever their order."""
    got, want = np.sort(np.asarray(got, float).ravel()), np.sort(np.asarray(want, float).ravel())
    return float(np.abs(got - want).max()) if len(got) == len(want) else float("inf")


def widths(rows):
    return np.concatenate([w for _p, w in rows])


def wanted(rows, number, ramp):
    """Every point's width in mm of a lock whose strands the node alone made `rows`."""
    full = NODE_MM if number < 0 else number
    if ramp is None:
        return np.concatenate([full * w / NODE_MM for _p, w in rows])
    at = houdini_ramp(ramp["keys"])
    return np.concatenate([full * np.array([at(u) for u in np.linspace(0, 1, len(w))]) for _p, w in rows])


def houdini_ramp(keys):
    """A real ramp parameter holding these points, read at a place."""
    n = hou.node("/obj/accept_ramp") or hou.node("/obj").createNode("null", "accept_ramp")
    if n.parm("rmp") is None:
        n.addSpareParmTuple(hou.RampParmTemplate("rmp", "Ramp", hou.rampParmType.Float))
    n.parm("rmp").set(len(keys))
    for i, k in enumerate(keys, 1):
        for field, v in (("pos", k[0]), ("value", k[1]), ("interp", list(ramp_curve.BASES).index(ramp_curve.basis_of(k)))):
            n.parm(f"rmp{i}{field}").set(v)
    return n.parm("rmp").evalAsRamp().lookup


def view_strands(n) -> dict:
    """The strands the viewport draws (output 0, curves only)."""
    g = n.geometry(0)
    keep = hou.Geometry()
    keep.merge(g)
    keep.deletePrims([p for p in keep.prims() if p.type() != hou.primType.Polygon or p.isClosed()])
    return strands(keep)


data = ga.read_data(node)
data.asset = "char_Helen"
ga.write_data(node, data, "accept: the asset's name")
ga.set_display(node, "hair", "lock")
base = strands(ga._cooked(node, "GROOM_REST"))
C.add("nothing set: the node's Strand width at the root, 0 at the tip",
      all(abs(w[0] - NODE_MM) < 1e-4 and w[-1] < 1e-6 for v in base.values() for _p, w in v), NODE_MM, len(base))
if len(sys.argv) > 5:
    OLD = sys.argv[5].replace("\\", "/")
    code = """
import hashlib, json, sys, time
sys.path[:0] = [sys.argv[1], sys.argv[1] + '/tests/houdini/grooming']
import hou, accept_lib as lib, numpy as np
ga, n = lib.open_scene(sys.argv[1], sys.argv[2])
ga.set_display(n, 'hair', 'lock')
read = lambda: ga._cooked(n, 'GROOM_REST')
g = read()
out = {'bytes': [g.intrinsicValue('primitivecount'),
                 hashlib.sha1(g.pointFloatAttribValuesAsString('width')).hexdigest()]}
key = sys.argv[4]
data = ga.read_data(n)
lk = next(lk for lk in data.locks if lk.name == sys.argv[5])
out['edit'] = []
for k in range(25):
    data = ga.read_data(n)
    data.lock(lk.id).overrides[key] = 0.2 + 0.005 * k
    t = time.perf_counter()
    ga.write_data(n, data, 'edit')
    n.geometry(0)
    out['edit'].append(time.perf_counter() - t)
if key == 'strand_root':
    data = ga.read_data(n)
    data.lock(lk.id).overrides.clear()
    grown = [x for x in data.locks if not x.excluded]
    group = grown[0].group
    a = [x for x in grown if x.group == group]
    b = [x for x in grown if x.group != group]
    data.defaults['strand_root'] = 0.05
    data.group(group).overrides['strand_tip'] = 0.02
    a[0].overrides.update(strand_root=0.03, strand_tip=0.12)
    a[1].overrides['strand_tip'] = 0.0
    b[0].overrides.update(strand_root=0.0, strand_tip=0.08)
    ga.write_data(n, data, 'old settings')
    g = read()
    ids = np.array(g.primIntAttribValues('lock_id'))
    w = np.frombuffer(g.pointFloatAttribValuesAsString('width'), np.float32)
    at = np.repeat(ids, [p.numVertices() for p in g.prims()])
    np.savez(sys.argv[3] + '.npz', w=w, at=at)
    hou.hipFile.save(sys.argv[3] + '.hiplc')
json.dump(out, open(sys.argv[3], 'w'))
"""
    script = OUT + "/one_build.py"
    open(script, "w", encoding="utf-8", newline="\n").write(code)
    runs, pick, edits = {}, data.locks[5].name, {"old": [], "new": []}
    # in turn, three processes each: one process's edits swing by a third with what else the machine does
    for name, suite, key in (("old", OLD, "strand_root"), ("new", SUITE, "strand_thickness")) * 3:
        env = {k: v.replace(SUITE, suite) if k in ("PYTHONPATH", "HOUDINI_PATH") else v for k, v in os.environ.items()}
        subprocess.run([sys.executable, script, suite, SCENE, f"{OUT}/{name}.json", key, pick], env=env, timeout=900,
                       check=True)
        runs[name] = json.load(open(f"{OUT}/{name}.json"))
        edits[name] += runs[name]["edit"][1:]
    C.add("nothing set: the old build's widths, to the byte", runs["old"]["bytes"] == runs["new"]["bytes"], runs["new"]["bytes"])
    cost = {k: round(float(np.median(v)), 3) for k, v in edits.items()}
    C.add("an edit of Thickness costs no more than Strand root's did (10 % for the clock)",
          cost["new"] <= cost["old"] * 1.1 + 0.01, cost)

# ---- a group, one of its locks, one lock alone ----
data = ga.read_data(node)
grown = [lk for lk in data.locks if lk.id in base]
group = grown[0].group
members = [lk for lk in grown if lk.group == group]
own, alone, free = members[0], *[lk for lk in grown if lk.group != group][:2]
MIDDLE = strand_width.preset("Thick middle")
data.group(group).overrides["strand_thickness"] = 0.2
own.overrides["strand_ramp"] = strand_width.preset("Even")
alone.overrides.update(strand_thickness=0.1, strand_ramp=MIDDLE)
free.overrides["strand_ramp"] = MIDDLE
# a lock each with every interpolation, one with all of them, one with 60 points
SHAPE = [(0.0, 0.3), (0.12, 0.9), (0.37, 0.55), (0.6, 1.0), (0.83, 0.4), (0.93, 0.7), (1.0, 0.1)]
KINDS = list(ramp_curve.BASES)
shapes = [[(u, v, b) for u, v in SHAPE] for b in KINDS] + [[(u, v, b) for (u, v), b in zip(SHAPE, KINDS)]]
shapes.append([(i / 59, 0.5 + 0.4 * (i % 2), "bspline") for i in range(60)])
based = [lk for lk in grown if lk.group != group and lk not in (alone, free)][:len(shapes)]
for lk, keys in zip(based, shapes):
    lk.overrides.update(strand_thickness=0.1, strand_ramp=ramp_curve.clean({"unit": "share", "keys": keys}))
asked = {lk.id: (data.resolve(lk.id)["strand_thickness"], data.resolve_strand_ramp(lk.id)) for lk in grown}
want = {i: wanted(base[i], *asked[i]) for i in asked}
GROWN: list = []
_put = ga.LockCache.put


def put(self, node_id, lock_id, mode, key, value, size=None):
    if lock_id > 0 and str(mode) in ("full", "hair", "preview"):
        GROWN.append(lock_id)
    return _put(self, node_id, lock_id, mode, key, value, size)


ga.LockCache.put = put
t = time.perf_counter()
ga.write_data(node, data, "accept: thickness")
now = strands(ga._cooked(node, "GROOM_REST"))
took = round(time.perf_counter() - t, 2)
ga.LockCache.put = _put
errs = {i: off(widths(now[i]), want[i]) for i in asked}
C.add("Groom output: every point of every lock at Thickness x its ramp", max(errs.values()) < 1e-4, max(errs.values()), took)
C.add("every interpolation, mixed, 60 points: the strands are Houdini's ramp (1e-4 of the thickness)",
      len(based) == 9 and max(errs[lk.id] for lk in based) < 1e-5, {k: f"{errs[lk.id] / 0.1:.1e}" for k, lk in
                                                                  zip([*KINDS, "mixed", "60 points"], based)})
HAND = np.array("0.05 .0854 .0942 .0975 .0989 .0995 .0998 .0999 .1 .1 .1 .1 .0999 .0999 .0997 .0995 .0992 .0989 .0984 .0978"
                " .0971 .0963 .0953 .0941 .0927 .091 .089 .0865 .0835 .0797 .075 .0694 .0623 .0533 .0422 .0271 .01".split(), float)
miss = max(float(np.abs(np.interp(np.linspace(0, 1, 37), np.linspace(0, 1, len(w)), w) - HAND).max()) for _p, w in now[alone.id])
C.add("Thickness 0.1 + Thick middle: the hand groom's widths within 0.003 mm", miss < 0.003, f"{miss:.5f} mm")
changed = {i for i in asked if asked[i] != (-1.0, None)}
C.add("only the locks asked for regrow", bool(GROWN) and set(GROWN) == changed, len(set(GROWN)), len(changed), len(asked))
same = all([len(p) for p, _w in base[i]] == [len(p) for p, _w in now[i]] for i in asked)
moved = {i: max(float(np.linalg.norm(a[0] - b[0], axis=1).max()) for a, b in zip(base[i], now[i])) * MM / 10
         for i in asked} if same else {0: float("inf")}
C.add("no strand moves", max(moved.values()) == 0, f"{max(moved.values()):.6f} cm")
hou.undos.performUndo()
back = strands(ga._cooked(node, "GROOM_REST"))
C.add("one undo puts every width back", max(off(widths(back[i]), widths(base[i])) for i in base) == 0)
hou.undos.performRedo()

for shade in (False, True):
    ga.set_shade(node, shade)
    ga.set_strands(node, ga.STRANDS_ALL)
    seen = view_strands(node)
    C.add(f"viewport strands, Quick shade {'on' if shade else 'off'}",
          set(seen) == set(asked) and all(off(widths(seen[i]), want[i]) < 1e-4 for i in asked),
          {i: off(widths(seen[i]), want[i]) for i in (own.id, alone.id) if i in seen}, f"{len(seen)} of {len(asked)} locks")
ga.set_shade(node, False)
from apps.houdini import grooming_carry as gc  # noqa: E402
hair, one_in = gc.shown_hair(node, [own.id, alone.id, free.id], budget=10 ** 9)
drag = strands(hair)
C.add("the hair a drag carries", one_in == 1 and all(off(widths(drag[i]), want[i]) < 1e-4 for i in (own.id, alone.id, free.id)),
      one_in)
C.add("no node error", not lib.node_errors(node), lib.node_errors(node)[:3])


def in_usd(path: str, n, frame=None) -> dict:
    """{lock id: the points' widths in mm} of a groom file."""
    stage = Usd.Stage.Open(path)
    when = Usd.TimeCode.Default() if frame is None else Usd.TimeCode(frame)
    out = {}
    for i, p in ga.usd_paths.prims_of(ga.read_data(n)).locks.items():
        c = UsdGeom.BasisCurves(stage.GetPrimAtPath(ga.usd_paths.ROOT + "/" + p))
        if not c:
            continue
        out[i] = np.array(c.GetWidthsAttr().Get(when), float) * MM
    return out


def right(got: dict) -> bool:
    return set(got) == set(asked) and all(off(got[i], want[i]) < 1e-4 for i in asked)


res = ga.publish(node, "v001")
got = in_usd(ASSET + "/04_grooming/publish/v001/char_Helen_grooming_publish.usd", node) if res.ok else {}
C.add("published widths", res.ok and right(got), res.message)

hou.hipFile.clear(suppress_save_prompt=True)
shot = work.bring_in(shot_files.shot_instances(PROJ, "sh025")[0])
C.add("the groom comes into the shot", shot.ok, shot.message)
if shot.ok:
    done = work.cache_shot(shot.node, 3, 4)
    C.add("the shot is cached", done.ok, done.message)
    files = sorted(os.path.join(r, f).replace("\\", "/") for r, _d, fs in os.walk(PROJ + "/02_shots") for f in fs
                   if "/groom/publish/" in (r + "/").replace("\\", "/") and f.endswith((".usd", ".usdc")))
    each = [right(in_usd(f, shot.node, 3 + k)) for k, f in enumerate(files)]
    C.add("the shot cache's widths, every frame", len(files) == 2 and all(each), files, each)
if len(sys.argv) > 5:      # the old build's own scene, its roots and tips stored
    ga, node = lib.open_scene(SUITE, OUT + "/old.json.hiplc")
    was = np.load(OUT + "/old.json.npz")
    data = ga.read_data(node)
    C.add("stored Strand root / Strand tip are Thickness and a ramp",
          data.schema == ga.model.SCHEMA and not any(k in lk.overrides for lk in data.locks for k in ("strand_root", "strand_tip"))
          and data.defaults.get("strand_thickness") == 0.05 and "strand_ramp" not in data.defaults, dict(data.defaults))
    now = strands(ga._cooked(node, "GROOM_REST"))
    errs = {i: off(widths(now[i]), was["w"][was["at"] == i] * MM) for i in now}
    C.add("and every lock keeps its shape (0.003 mm)", max(errs.values()) < 0.003, f"{max(errs.values()):.5f} mm")
C.write(done=True)
print("failed:", [i["item"] for i in C.items if i["pass"] is False])
