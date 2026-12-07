"""hython acceptance of MONO Lash (otls/mono_lash.hdalc) on a synthetic face: two almond eye openings in a domed
skin of quad rings (the opening is the skin's inner edge loop, as on a real head mesh).

    hython tests/houdini/lash/accept_lash.py [hda]

Checks: it cooks from lid curves and from Lid Edges alike (the same lashes); counts per lid and side; roots on the
skin; upper lashes rise and lower ones drop; nothing behind the skin; smooth strands; the groom's hair attributes; clumps of uneven sizes holding Clumped of the lashes;
a metre scene gives the same lashes; the animated skin input carries them; a preset sets both lids.
Prints one line per check and exits 1 on a failure.
"""
import os
import sys

SUITE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, SUITE)
import hou  # noqa: E402
import numpy as np  # noqa: E402

HDA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(SUITE, "otls", "mono_lash.hdalc")
hou.hda.installFile(HDA)
FAIL = []
NL = 48           # points on each eye's opening loop
RINGS = 7

SKIN_CODE = '''
import math
import numpy as np
geo = hou.pwd().geometry()
NL, RINGS, S = %d, %d, %r
def loop(sx):
    out = []
    for i in range(NL):
        th = 2 * math.pi * i / NL                    # 0 inner corner, pi outer corner; upper lid first
        u = th / math.pi if th <= math.pi else 2 - th / math.pi
        x = sx * (1.5 + 3.0 * u)
        s = math.sin(math.pi * u)
        y = .55 * s ** .8 if th <= math.pi else -.4 * s ** 1.2
        z = (.3 if th <= math.pi else .25) * s
        out.append((x, y, z))
    return np.array(out)
for sx in (1, -1):
    L = loop(sx)
    c = np.array([sx * 3.0, 0.0, 0.0])
    base = len(geo.points())
    for k in range(RINGS):
        g = 1 + .22 * k
        for p in L:
            q = c + (p - c) * np.array([g, g * 1.15, 1.0])
            q[2] = p[2] * max(1 - .35 * k, 0) - .05 * k * k + .25 * min(k, 1)
            geo.createPoint().setPosition(hou.Vector3(q * S))
    for k in range(RINGS - 1):
        for i in range(NL):
            a, b = base + k * NL + i, base + k * NL + (i + 1) %% NL
            pr = geo.createPolygon()
            for v in ((a, b, b + NL, a + NL) if sx > 0 else (a, a + NL, b + NL, b)):
                pr.addVertex(geo.point(v))
'''

CURVE_CODE = '''
geo = hou.pwd().geometry()
skin = hou.pwd().inputs()[0].geometry()
geo.clear()                                          # a Python SOP starts with its input's geometry
NL = %d
for e in range(2):
    pts = [skin.point(e * NL * %d + i).position() for i in range(NL)]
    for idx in (list(range(0, NL // 2 + 1)), [0] + list(range(NL - 1, NL // 2 - 1, -1))):
        pr = geo.createPolygon(is_closed=False)
        for i in (idx[::-1] if e else idx):          # the right eye's curves drawn outer -> inner
            pr.addVertex(geo.createPoint())
            pr.vertices()[-1].point().setPosition(pts[i])
'''


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what, flush=True)
    if not ok:
        FAIL.append(what)


def build(scale=1.0, unit_cm=1.0, curves=True, animate=None):
    g = hou.node("/obj").createNode("geo")
    sk = g.createNode("python", "skin")
    sk.parm("python").set(SKIN_CODE % (NL, RINGS, scale))
    lash = g.createNode("mono::lash::0.1")
    lash.setInput(0, sk)
    lash.parm("unit_cm").set(unit_cm)
    if curves:
        cv = g.createNode("python", "lid_curves")
        cv.setInput(0, sk)
        cv.parm("python").set(CURVE_CODE % (NL, RINGS))
        lash.setInput(1, cv)
    else:
        pat = " ".join(f"p{e * NL * RINGS + i}-{e * NL * RINGS + (i + 1) % NL}" for e in range(2) for i in range(NL))
        lash.parm("lid_edges").set(pat)
    if animate is not None:
        an = g.createNode("xform")
        an.setInput(0, sk)
        an.parmTuple("t").set(animate)
        lash.setInput(2, an)
    return lash, sk


lash, sk = build()
geo = lash.geometry()
check(not lash.errors(), f"cooks from lid curves {lash.errors()}")
check(lash.evalParm("status") == "" and not geo.findGlobalAttrib("lash_warnings"), f"empty Status, no warning attribute left {lash.evalParm('status')!r}")
prims = geo.prims()
cnt = {}
for p in prims:
    k = (p.attribValue("side"), p.attribValue("lash_lid"))
    cnt[k] = cnt.get(k, 0) + 1
up, dn = lash.evalParm("up_count"), lash.evalParm("dn_count")
check(cnt == {("L", 0): up, ("L", 1): dn, ("R", 0): up, ("R", 1): dn}, f"counts per side and lid {cnt} (preset {up} / {dn})")
skin = sk.geometry()
roots = [hou.Vector3(p.vertices()[0].point().position()) for p in prims]
dist = max(skin.nearestPrim(r)[3] for r in roots)
check(dist < 1e-4, f"roots on the skin (max {dist:.2e})")
rise = [p.vertices()[-1].point().position()[1] - p.vertices()[0].point().position()[1] for p in prims]
lid = [p.attribValue("lash_lid") for p in prims]
r_up = np.mean([r > 0 for r, l in zip(rise, lid) if l == 0])
r_dn = np.mean([r < 0 for r, l in zip(rise, lid) if l == 1])
check(r_up > .95 and r_dn > .95, f"upper lashes rise ({r_up:.2f}), lower ones drop ({r_dn:.2f})")
# through the skin: a strand gets behind the skin only by crossing it; a segment that hits the skin (past the first
# hundredth of the strand, which starts on it) counts
cross = 0
jumps = []
hp, hn, huvw = hou.Vector3(), hou.Vector3(), hou.Vector3()
for p in prims:
    q = np.array([v.point().position() for v in p.vertices()])
    L = np.linalg.norm(np.diff(q, axis=0), axis=1).sum()
    for a, b in zip(q[:-1], q[1:]):
        seg = b - a
        sl = np.linalg.norm(seg)
        o = a + seg / sl * (L * .01 if (a == q[0]).all() else 0)
        hit = skin.intersect(hou.Vector3(o), hou.Vector3(seg / sl), hp, hn, huvw, min_hit=0.0, max_hit=float(sl))
        cross += hit >= 0
    d = np.diff(q, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    a = np.degrees(np.arccos(np.clip((d[:-1] * d[1:]).sum(1), -1, 1)))
    jumps.append(np.abs(np.diff(a)).max())
check(cross == 0, f"no strand crosses the skin ({cross} segments)")
check(np.percentile(jumps, 90) < 6.0, f"smooth strands: corner-to-corner change, 90th pct {np.percentile(jumps, 90):.2f} deg")
need = {"name": hou.attribType.Prim, "group": hou.attribType.Prim, "side": hou.attribType.Prim, "id": hou.attribType.Prim,
        "clumpid": hou.attribType.Prim, "clump_id": hou.attribType.Prim, "skinprim": hou.attribType.Prim,
        "skinprimuv": hou.attribType.Prim, "restroot": hou.attribType.Prim, "Cd": hou.attribType.Prim,
        "lash_lid": hou.attribType.Prim, "lash_u": hou.attribType.Prim, "width": hou.attribType.Point,
        "rest": hou.attribType.Point, "tightness": hou.attribType.Point, "curveu": hou.attribType.Point}
missing = [k for k in need if geo.findPrimAttrib(k) is None and geo.findPointAttrib(k) is None]
check(not missing and geo.attribValue("gl_shadeopencurves") == 1, f"hair attributes present (missing {missing})")
check(set(p.attribValue("name") for p in prims) == {"Eyelash"}, "name Eyelash on every strand")
ids = [p.attribValue("id") for p in prims]
check(len(set(ids)) == len(ids), "ids unique")
# clumps: per lid and eye, about Clumped of the lashes share a clumpid with others, clumps of uneven sizes
for li, pre in ((0, "up"), (1, "dn")):
    mine = [p for p in prims if p.attribValue("lash_lid") == li and p.attribValue("side") == "L"]
    sizes = {}
    for p in mine:
        sizes[p.attribValue("clumpid")] = sizes.get(p.attribValue("clumpid"), 0) + 1
    share = sum(k for k in sizes.values() if k > 1) / max(len(mine), 1)
    big = [k for k in sizes.values() if k > 1]
    check(abs(share - lash.evalParm(f"{pre}_clumped")) < .05 and len(set(big)) > 1,
          f"{pre} clumps: {share:.2f} of lashes in {len(big)} clumps of {min(big)}-{max(big)} "
          f"(Clumped {lash.evalParm(pre + '_clumped'):.2f})")
w = [pt.attribValue("width") for pt in geo.points()]
check(0 < max(w) <= .02 * 1.0001, f"width in cm scene: max {max(w):.4f}")
# the inner end of each lid sits toward the nose: lash_u small near |x| 1.5
lu = np.array([(abs(p.vertices()[0].point().position()[0]), p.attribValue("lash_u")) for p in prims])
check(np.corrcoef(lu[:, 0], lu[:, 1])[0, 1] > .9, "lash_u runs from the inner corner to the outer")

le, _ = build(curves=False)
ge = le.geometry()
check(not le.errors(), f"cooks from Lid Edges {le.errors()}")
pe = np.array([pt.position() for pt in ge.points()])
pc = np.array([pt.position() for pt in geo.points()])
check(pe.shape == pc.shape and np.abs(pe - pc).max() < 1e-4, "Lid Edges give the same lashes as the curves")

bm, _ = build(scale=.01, unit_cm=100.0)
gm = bm.geometry()
pm = np.array([pt.position() for pt in gm.points()]) * 100
check(not bm.errors() and pm.shape == pc.shape and np.abs(pm - pc).max() < 1e-3,
      f"metre scene gives the same lashes (max {np.abs(pm - pc).max() if pm.shape == pc.shape else -1:.2e} cm)")
wm = max(pt.attribValue("width") for pt in gm.points())
check(abs(wm * 100 - max(w)) < 1e-6, "width follows the unit")

ba, _ = build(animate=(1.0, 2.0, 3.0))
ga = ba.geometry()
moved = np.array([pt.position() for pt in ga.points()]) - pc
check(not ba.errors() and np.abs(moved - np.array([1, 2, 3])).max() < 1e-3, f"animated skin input moves the lashes ({np.abs(moved - np.array([1, 2, 3])).max():.2e})")

lash.parm("preset").set("Su")
lash.hdaModule().cb_apply_preset({"node": lash})
check(lash.evalParm("up_count") == 254 and lash.evalParm("dn_count") == 90, "preset Su sets both lids")

# the skin blasted down to one eye, both eyes' lid curves still in: the other eye gets no lashes and a warning,
# never a tuft of every root on the one skin point left near it
bl = build()[0]
half = bl.parent().createNode("attribwrangle")
half.setInput(0, bl.input(0))
half.parm("class").set(1)              # primitives: @P is the prim's centre
half.parm("snippet").set("if (@P.x < 0) removeprim(0, @primnum, 1);")
bl.setInput(0, half)
bg = bl.geometry()
sides = {p.attribValue("side") for p in bg.prims()}
check(not bl.errors() and sides == {"L"} and "No lashes on eye R" in bl.evalParm("status"),
      f"skin of one eye: lashes on that eye only, Status says why the other has none ({sides}, {bl.evalParm('status')!r})")

print("ALL OK" if not FAIL else f"{len(FAIL)} FAILED")
sys.exit(1 if FAIL else 0)
