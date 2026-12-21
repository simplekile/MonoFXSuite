"""MONO Grooming t227: the made mesh opens to the root oval (the hair's root width and depth).

usage: hython accept_mesh_root.py <suite> <scene> <out_dir>
Helen with measured locks. Per root handle state (as it is, x 5, x 2, x 0.5, width alone x 5, a 0.6 rad tilt) on two
fringe locks: the mesh's root ring against the spine's root oval (fp_w x fp_d on fp_axis), no waist that the lock's own
sections do not have. A drawn copy of a lock too. Fails before t227 (the ring was the spine's first station: 0.6 of the oval, median).
"""
from __future__ import annotations

import sys

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402

LOCKS = ("hair_bang_01", "hair_bang_05")
# a ring is the lock's own outline inside its Width x Depth box: on some cards it stays up to 12 % short of the box
MEDIAN, WORST, WAIST = 0.03, 0.15, 0.03

ga, node = lib.open_scene(SUITE, SCENE)
C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE, "library": node.type().definition().libraryFilePath()})
IDS = {lk.name: lk.id for lk in ga.read_data(node).locks}


def spines() -> dict:
    g = node.node("SPINES").geometry()
    out = {}
    for pr in g.prims():
        pts = [v.point() for v in pr.vertices()]

        def at(name):
            return np.array([p.attribValue(name) for p in pts], dtype=float)
        wf = at("edit_wf") if g.findPointAttrib("edit_wf") else np.ones(len(pts))
        out[pr.attribValue("lock_id")] = {
            "P": np.array([tuple(p.position()) for p in pts]), "t": at("tangentu"), "own": at("lock_width") * wf,
            "w": pr.attribValue("fp_w"), "d": pr.attribValue("fp_d"), "axis": np.array(pr.attribValue("fp_axis")),
            "drawn": pr.attribValue("drawn"), "name": pr.attribValue("name")}
    return out


def rings(lid: int, n: int):
    P, T, _ = ga.lock_shapes(node, [lid])
    return P[np.unique(T)].reshape(n, -1, 3)


def size(R, s, i, axis):
    t = s["t"][i] / np.linalg.norm(s["t"][i])
    a = axis - t * (axis @ t)
    a /= np.linalg.norm(a)
    d = R[i] - s["P"][i]
    return float(np.ptp(d @ a)), float(np.ptp(d @ np.cross(t, a)))


def longest(R, i) -> float:
    return float(np.linalg.norm(R[i][:, None] - R[i][None], axis=2).max())


def waist(v, end) -> float:
    return max(1 - v[i] / min(max(v[:i + 1]), max(v[i:end + 1])) for i in range(1, end))


def check(key: str, what: str, only=None) -> None:
    w, d, pinch = [], [], []
    for lid, s in spines().items():
        if lid < 0 or (only and lid not in only):
            continue
        n = len(s["P"])
        R = rings(lid, n)
        a, b = size(R, s, 0, s["axis"])
        w.append(a / s["w"])
        d.append(b / s["d"])
        end = min(3 * max(1, n // 10), n - 2)
        pinch.append(waist([longest(R, i) for i in range(end + 1)], end) - waist(list(s["own"]), end))
    w, d = np.array(w), np.array(d)
    off = [max(float(np.abs(v - 1).max()), 0.0) for v in (w, d)]
    C.add(key, bool(len(w) and max(abs(np.median(w) - 1), abs(np.median(d) - 1)) <= MEDIAN and max(off) <= WORST
                    and max(pinch) <= WAIST),
          {"locks": len(w), "width_of_oval": [round(float(x), 3) for x in (np.median(w), w.min(), w.max())],
           "depth_of_oval": [round(float(x), 3) for x in (np.median(d), d.min(), d.max())],
           "worst_waist_added": round(max(pinch), 3)}, {"median": MEDIAN, "worst": WORST, "waist": WAIST}, note=what)


def root(width=None, depth=None) -> None:
    for which, f in (("width", width), ("thick", depth)):
        if f is not None:
            ga.set_section(node, {IDS[nm]: {0: f} for nm in LOCKS}, which)


TWO = {IDS[nm] for nm in LOCKS}
check("as_it_is", "every lock's mesh root against its root oval")
for f in (5.0, 2.0, 0.5):
    root(f, f)
    check("root_x%g" % f, "the root handle's width and depth x %g" % f, TWO)
root(5.0, 1.0)
check("root_width_x5", "the root handle's width alone x 5 (no Minimum depth at the root itself)", TWO)
root(1.0, 1.0)
ga.set_tilt(node, {i: {0: 0.6} for i in TWO}, add=True)
check("root_tilt", "the root handle tilted 0.6 rad", TWO)
ga.set_tilt(node, {i: {0: -0.6} for i in TWO}, add=True)
ga.duplicate_lock(node, IDS[LOCKS[1]])
check("drawn", "a drawn copy", {lk.id for lk in ga.read_data(node).locks if lk.drawn})

C.write(done=True)
print("passed", all(i["pass"] is not False for i in C.items))
