"""Strand root / Strand tip (a lock's own strand width, mm), wherever the strands go:

    hython accept_strand_width.py <suite> <groom scene> <project> <out_dir> [<old suite>]

<project>: as accept_shot_work.py's (shot sh025, anim publish v002, frames 3-9); it is copied. The scene is read, never
saved over. Checked per lock, at the root, along the strand and at the tip: the Groom output, the viewport's strands (with
Quick shade off and on), the published USD, the shot's cache; the strands' places do not move; a groom that sets neither
has Strand width thinned to 0 as before (with <old suite>: the same widths as that build). No GUI, no render."""
from __future__ import annotations

import os
import shutil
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
from tools.fx.grooming import shot_files  # noqa: E402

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


def ends(rows) -> tuple[float, float, float, float]:
    """Smallest and largest width at the root, then at the tip."""
    root, tip = [w[0] for _p, w in rows], [w[-1] for _p, w in rows]
    return min(root), max(root), min(tip), max(tip)


def near(rows, root: float, tip: float, tol=1e-4) -> bool:
    a, b, c, d = ends(rows)
    return abs(a - root) < tol and abs(b - root) < tol and abs(c - tip) < tol and abs(d - tip) < tol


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
      all(near(v, NODE_MM, 0.0) for v in base.values()), NODE_MM, len(base))
if len(sys.argv) > 5:
    import json
    import subprocess
    old_json = OUT + "/old_widths.json"
    code = ("import sys, json; sys.path[:0] = [sys.argv[1], sys.argv[1] + '/tests/houdini/grooming']\n"
            "import hou, accept_lib as lib, numpy as np\n"
            "ga, n = lib.open_scene(sys.argv[1], sys.argv[2])\n"
            "g = ga._cooked(n, 'GROOM_REST')\n"
            "import hashlib\n"
            "json.dump([g.intrinsicValue('primitivecount'), hashlib.sha1(g.pointFloatAttribValuesAsString('width'))"
            ".hexdigest()], open(sys.argv[3], 'w'))\n")
    script = OUT + "/old_widths.py"
    open(script, "w", encoding="utf-8").write(code)
    env = dict(os.environ)
    for k in ("PYTHONPATH", "HOUDINI_PATH"):
        if k in env:
            env[k] = env[k].replace(SUITE, sys.argv[5].replace("\\", "/"))
    subprocess.run([sys.executable, script, sys.argv[5], SCENE, old_json], env=env, timeout=900)
    import hashlib
    g = ga._cooked(node, "GROOM_REST")
    mine = [g.intrinsicValue("primitivecount"),
            hashlib.sha1(g.pointFloatAttribValuesAsString("width")).hexdigest()]
    C.add("nothing set: the old build's widths, to the byte", json.load(open(old_json)) == mine, mine)

# ---- a group, one of its locks, one lock alone ----
data = ga.read_data(node)
grown = [lk for lk in data.locks if lk.id in base]
group = grown[0].group
members = [lk for lk in grown if lk.group == group]
own, alone = members[0], next(lk for lk in grown if lk.group != group)
data.group(group).overrides["strand_root"] = 0.2
own.overrides["strand_tip"] = 0.06
alone.overrides.update(strand_root=0.03, strand_tip=0.12)
asked = {lk.id: (data.resolve(lk.id)["strand_root"], data.resolve(lk.id)["strand_tip"]) for lk in grown}
asked = {i: (NODE_MM if r < 0 else r, t) for i, (r, t) in asked.items()}
t = time.perf_counter()
ga.write_data(node, data, "accept: widths")
now = strands(ga._cooked(node, "GROOM_REST"))
C.add("Groom output: each lock at its own width, root and tip", all(near(now[i], *asked[i]) for i in asked),
      {i: ends(now[i]) for i in (own.id, alone.id, members[-1].id)}, round(time.perf_counter() - t, 2))
shape = []
for i, (r, tip) in asked.items():
    for (_p, w0), (_q, w1) in zip(base[i], now[i]):
        if len(w0) == len(w1):
            shape.append(float(np.abs(w1 - (tip + (r - tip) * w0 / NODE_MM)).max()))
C.add("between them Hair Generate's taper", bool(shape) and max(shape) < 1e-4, max(shape))
same = {i: [len(p) for p, _w in base[i]] == [len(p) for p, _w in now[i]] for i in asked}
moved = {i: max(float(np.linalg.norm(a[0] - b[0], axis=1).max()) for a, b in zip(base[i], now[i])) * MM / 10
         for i in asked if same[i]}
C.add("the same strands, where they were (0.15 cm: a regrown lock's own spread)",
      all(same.values()) and max(moved.values()) < 0.15, f"{max(moved.values()):.4f} cm")
C.add("locks that set nothing did not change", all(moved[i] == 0 for i in asked if asked[i] == (NODE_MM, 0.0)))

for shade in (False, True):
    ga.set_shade(node, shade)
    ga.set_strands(node, ga.STRANDS_ALL)
    seen = view_strands(node)
    C.add(f"viewport strands, Quick shade {'on' if shade else 'off'}",
          set(seen) == set(asked) and all(near(seen[i], *asked[i]) for i in asked),
          {i: ends(seen[i]) for i in (own.id, alone.id) if i in seen}, f"{len(seen)} of {len(asked)} locks")
ga.set_shade(node, False)
C.add("no node error", not lib.node_errors(node), lib.node_errors(node)[:3])


def in_usd(path: str, n, frame=None) -> dict:
    """{lock id: (smallest root, largest root, smallest tip, largest tip)} in mm of a groom file."""
    stage = Usd.Stage.Open(path)
    when = Usd.TimeCode.Default() if frame is None else Usd.TimeCode(frame)
    out = {}
    for i, p in ga.usd_paths.prims_of(ga.read_data(n)).locks.items():
        c = UsdGeom.BasisCurves(stage.GetPrimAtPath(ga.usd_paths.ROOT + "/" + p))
        if not c:
            continue
        w, n_of = np.array(c.GetWidthsAttr().Get(when), float) * MM, np.array(c.GetCurveVertexCountsAttr().Get(when))
        if len(w) != n_of.sum():
            out[i] = (float("nan"),) * 4
            continue
        last = np.cumsum(n_of) - 1
        root, tip = w[last - n_of + 1], w[last]
        out[i] = (root.min(), root.max(), tip.min(), tip.max())
    return out


def right(got: dict) -> bool:
    return set(got) == set(asked) and all(max(abs(a - b) for a, b in zip(
        got[i], (asked[i][0], asked[i][0], asked[i][1], asked[i][1]))) < 1e-4 for i in asked)


res = ga.publish(node, "v001")
got = in_usd(ASSET + "/04_grooming/publish/v001/char_Helen_grooming_publish.usd", node) if res.ok else {}
C.add("published widths", res.ok and right(got), res.message, {i: got.get(i) for i in (own.id, alone.id)})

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
C.write(done=True)
print("failed:", [i["item"] for i in C.items if i["pass"] is False])
