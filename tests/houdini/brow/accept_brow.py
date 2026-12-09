"""hython acceptance of MONO Brow (otls/mono_brow.hdalc) on a synthetic head: a sphere with two brows drawn on it.

    hython tests/houdini/brow/accept_brow.py [hda]

Checks: it cooks; strands per brow; roots on the skin; nothing under it; smooth strands (no kink at mesh edges);
the groom's hair attributes; sides L / R; outlines hold the roots; a metre scene gives the same brow; the
animated skin input carries the brow. Prints one line per check and exits 1 on a failure.
"""
import math
import os
import sys

SUITE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, SUITE)
import hou  # noqa: E402
import numpy as np  # noqa: E402

HDA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(SUITE, "otls", "mono_brow.hdalc")
hou.hda.installFile(HDA)
R = 9.0
FAIL = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what, flush=True)
    if not ok:
        FAIL.append(what)


def on_sphere(x, y):
    return (x, y, math.sqrt(max(R * R - x * x - y * y, 0)))


def add_curves(g, name, curves):
    a = g.createNode("add", name)
    pts = [p for c in curves for p in c]
    a.parm("points").set(len(pts))
    for i, p in enumerate(pts):
        a.parm(f"usept{i}").set(1)
        a.parmTuple(f"pt{i}").set(p)
    a.parm("prims").set(len(curves))
    k = 0
    for j, c in enumerate(curves):
        a.parm(f"prim{j}").set(f"{k}-{k + len(c) - 1}")
        a.parm(f"closed{j}").set(0)
        k += len(c)
    return a


def brow_line(sx, dy=0.0, n=14):
    """A brow on the sphere, head near the nose (x = 1.2) to tail (x = 5.2), arched, drooping at the tail."""
    out = []
    for u in np.linspace(0, 1, n):
        y = 2.0 + .35 * math.sin(min(u / .6, 1) * math.pi / 2) - (max(u - .6, 0) / .4) ** 2 * .7 + dy
        out.append(on_sphere(sx * (1.2 + 4.0 * u), y))
    return out


def build(scale=1.0, unit_cm=1.0, outlines=False, animate=None):
    g = hou.node("/obj").createNode("geo")
    sph = g.createNode("sphere")
    sph.parm("type").set(1)           # polygon: a coarse faceted skin, like Helen's head mesh
    sph.parmTuple("rad").set((R, R, R))
    sph.parm("freq").set(10)
    xf = g.createNode("xform")
    xf.setInput(0, sph)
    xf.parm("scale").set(scale)
    c = add_curves(g, "centre", [brow_line(1), brow_line(-1)])
    cx = g.createNode("xform")
    cx.setInput(0, c)
    cx.parm("scale").set(scale)
    b = g.createNode("mono::brow::0.1")
    b.setInput(0, xf)
    b.setInput(1, cx)
    b.parm("unit_cm").set(unit_cm)
    b.parm("count").set(150)
    if outlines:
        o = add_curves(g, "outlines", [brow_line(1, .3), brow_line(1, -.25), brow_line(-1, .3), brow_line(-1, -.25)])
        ox = g.createNode("xform")
        ox.setInput(0, o)
        ox.parm("scale").set(scale)
        b.setInput(2, ox)
    if animate is not None:
        an = g.createNode("xform")
        an.setInput(0, xf)
        an.parmTuple("t").set(animate)
        b.setInput(3, an)
    return b, xf


b, skin_node = build()
geo = b.geometry()
check(not b.errors(), f"cooks without errors {b.errors()}")
prims = geo.prims()
sides = [p.attribValue("side") for p in prims]
check(abs(sides.count("L") - 150) <= 10 and abs(sides.count("R") - 150) <= 10, f"strands per brow L {sides.count('L')} R {sides.count('R')}")
skin = skin_node.geometry()
roots = [hou.Vector3(p.vertices()[0].point().position()) for p in prims]
dist = max(skin.nearestPrim(r)[3] for r in roots)
check(dist < 1e-3, f"roots on the skin (max {dist:.2e})")
under = 0
jumps = []
for p in prims:
    q = np.array([v.point().position() for v in p.vertices()])
    under += int(sum(np.linalg.norm(x) < R * math.cos(math.pi / 10 / 2) * .999 for x in q[1:]))  # inside the faceted sphere's inner radius
    d = np.diff(q, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    a = np.degrees(np.arccos(np.clip((d[:-1] * d[1:]).sum(1), -1, 1)))
    jumps.append(np.abs(np.diff(a)).max())
check(under == 0, f"no point under the skin ({under})")
check(np.percentile(jumps, 90) < 2.0, f"smooth strands: corner-to-corner change, 90th pct {np.percentile(jumps, 90):.2f} deg")
need = {"name": hou.attribType.Prim, "group": hou.attribType.Prim, "side": hou.attribType.Prim, "id": hou.attribType.Prim,
        "clumpid": hou.attribType.Prim, "clump_id": hou.attribType.Prim, "skinprim": hou.attribType.Prim,
        "skinprimuv": hou.attribType.Prim, "restroot": hou.attribType.Prim, "Cd": hou.attribType.Prim,
        "width": hou.attribType.Point, "rest": hou.attribType.Point, "tightness": hou.attribType.Point,
        "curveu": hou.attribType.Point}
missing = [k for k, t in need.items() if geo.findPrimAttrib(k) is None and geo.findPointAttrib(k) is None]
check(not missing and geo.attribValue("gl_shadeopencurves") == 1, f"hair attributes present (missing {missing})")
check(set(p.attribValue("name") for p in prims) == {"Eyebrow"}, "name Eyebrow on every strand")
ids = [p.attribValue("id") for p in prims]
check(len(set(ids)) == len(ids), "ids unique")
w = [pt.attribValue("width") for pt in geo.points()]
check(0 < max(w) <= .012 * 1.0001, f"width in cm scene: max {max(w):.4f}")

bo, _ = build(outlines=True)
go = bo.geometry()
check(not bo.errors(), f"with outlines cooks {bo.errors()}")
# roots lie between the outlines, seen from the front (x, y)
ok = 0
tot = 0
for p in go.prims():
    r = p.vertices()[0].point().position()
    sx = 1 if r[0] > 0 else -1
    top = np.array(brow_line(sx, .3, 60))
    bot = np.array(brow_line(sx, -.25, 60))
    xs = top[:, 0] * sx
    yt = np.interp(r[0] * sx, xs, top[:, 1])
    yb = np.interp(r[0] * sx, xs, bot[:, 1])
    if r[0] * sx <= 5.2:
        tot += 1
        ok += yb - .05 <= r[1] <= yt + .05
check(tot > 0 and ok / tot > .97, f"outlines hold the roots: {ok}/{tot}")

bm, _ = build(scale=.01, unit_cm=100.0)
gm = bm.geometry()
check(not bm.errors() and abs(len(gm.prims()) - len(prims)) <= 3, f"metre scene: {len(gm.prims())} strands vs {len(prims)}")
pm = np.array([gm.prims()[i].vertices()[-1].point().position() for i in range(min(20, len(gm.prims())))]) * 100
pc = np.array([prims[i].vertices()[-1].point().position() for i in range(min(20, len(prims)))])
check(np.abs(pm - pc).max() < 1e-3, f"metre scene gives the same brow (max tip difference {np.abs(pm - pc).max():.2e} cm)")
wm = max(pt.attribValue("width") for pt in gm.points())
check(abs(wm * 100 - max(w)) < 1e-6, "width follows the unit")

ba, _ = build(animate=(1.0, 2.0, 3.0))
ga = ba.geometry()
moved = np.array([pt.position() for pt in ga.points()]) - np.array([pt.position() for pt in geo.points()])
check(not ba.errors() and np.abs(moved - np.array([1, 2, 3])).max() < 1e-3, f"animated skin input moves the brow ({np.abs(moved - np.array([1, 2, 3])).max():.2e})")

print("ALL OK" if not FAIL else f"{len(FAIL)} FAILED")
sys.exit(1 if FAIL else 0)
