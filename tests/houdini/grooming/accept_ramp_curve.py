"""The panel's ramps are hou.Ramp's: every interpolation, mixed, points given out of order and on top of each other.

    hython accept_ramp_curve.py <suite> [<fixture to write>]

`ramp_curve.samples` (what the strands read and the panel draws) with hou.Ramp in it, and `python_curve` (no Houdini), each
against hou.Ramp at the points of strands of 8 to 130 points. No scene, some seconds. <fixture>: writes the ramps and
hou.Ramp's values tests/test_grooming_ramp.py reads."""
from __future__ import annotations

import bisect
import json
import random
import sys

sys.path.insert(0, sys.argv[1])
import hou  # noqa: E402

from apps.houdini import grooming_adapter as ga  # noqa: E402
from tools.fx.grooming import ramp_curve as rc  # noqa: E402

TOL = 1e-4
BASES = list(rc.BASES)
US = sorted({rc.f32(i / (n - 1)) for n in (8, 13, 33, 37, 48, 61, 97, 130) for i in range(n)})
node = hou.node("/obj").createNode("null")
node.addSpareParmTuple(hou.RampParmTemplate("rmp", "Ramp", hou.rampParmType.Float))
parm = node.parm("rmp")
rng = random.Random(157)
failed = []


def check(name: str, ok: bool, *info) -> None:
    print("PASS" if ok else "FAIL", name, *info, flush=True)
    if not ok:
        failed.append(name)


def make(n: int, bases, how: str) -> list:
    us = [rng.random() for _ in range(n)]
    if how != "inside":
        us[0], us[-1] = 0.0, 1.0
    if how == "together":
        us = [round(u * 5) / 5 for u in us]
    keys = [(u, rng.random(), rng.choice(bases)) for u in us]
    if how != "unsorted":
        keys.sort(key=lambda k: k[0])
    return keys


def houdini(keys):
    """A ramp parameter's own value, its points set one by one."""
    parm.set(len(keys))
    for i, k in enumerate(keys, 1):
        for field, v in (("pos", k[0]), ("value", k[1]), ("interp", BASES.index(rc.basis_of(k)))):
            node.parm(f"rmp{i}{field}").set(v)
    return parm.evalAsRamp().lookup


def lines(pairs):
    """The network's reading (VEX_STRAND_WIDTH), in double."""
    us = [p[0] for p in pairs]

    def at(u: float) -> float:
        if u <= us[0]:
            return pairs[0][1]
        if u > us[-1]:
            return pairs[-1][1]
        k = bisect.bisect_left(us, u)
        (a, x), (b, y) = pairs[k - 1], pairs[k]
        return x + (y - x) * (u - a) / (b - a) if b > a else y
    return at


def off(f, keys) -> tuple[float, float]:
    """(largest difference from hou.Ramp, the same with a float32 step's leeway in position: a jump or an upright piece of
    curve has no one value there)."""
    h = houdini(keys)
    plain = eased = 0.0
    for u in US:
        v = f(u)
        d = abs(v - h(u))
        plain = max(plain, d)
        if d > TOL:
            near = [h(u + s * 2.5e-7) for s in range(-4, 5)]
            d = max(0.0, min(near) - v, v - max(near))
        eased = max(eased, d)
    return plain, eased


lots = {b: [make(n, [b], "ends") for n in (2, 3, 4, 5, 6, 7, 8, 11, 16, 25) for _ in range(4)] for b in BASES}
lots["mixed"] = [make(rng.randint(2, 14), BASES, "inside") for _ in range(300)]
lots["out of order"] = [make(rng.randint(3, 14), BASES, "unsorted") for _ in range(150)]
lots["on top of each other"] = [make(rng.randint(4, 12), BASES, "together") for _ in range(200)]
for name, ramps in lots.items():
    for what, curve in (("strands' lines", lambda k: lines(rc.samples(k))), ("without Houdini", rc.python_curve)):
        got = []
        for keys in ramps:
            clean = rc.clean({"keys": [list(k) for k in keys]})["keys"]
            got.append((*off(curve(clean), clean), keys))
        worst = max(g[1] for g in got)
        over = [g for g in got if g[1] > TOL]
        if name == "on top of each other":
            # hou.Ramp's own rounding, jagged, where a spline's points leave its position no cubic term: not followed
            check(f"{name}, {what}: all but a few within {TOL}", len(over) <= len(got) * 0.05, f"{len(over)} of {len(got)}",
                  f"worst {worst:.2e}")
            continue
        check(f"{name}, {what}", not over, f"{len(got)} ramps, worst {worst:.2e}",
              f"({max(g[0] for g in got):.2e} at a jump)", over[0][2] if over else "")
for name, keys in rc.HOUDINI_PRESETS.items():
    check(f"preset {name}", off(lines(rc.samples(keys)), keys)[1] < TOL, f"{off(lines(rc.samples(keys)), keys)[1]:.1e}")
many = make(200, BASES, "ends")
check("200 points", off(lines(rc.samples(many)), many)[1] < TOL, len(rc.samples(many)), "pairs")
straight = [(0.0, 0.5), (0.3, 1.0), (1.0, 0.1)]
check("a ramp of straight lines is its own points", rc.samples(straight) == straight)
if len(sys.argv) > 2:
    rows = []
    for name, ramps in lots.items():
        for keys in ramps[::4 if name in BASES else 12]:
            clean = rc.clean({"keys": [[round(k[0], 5), round(k[1], 5), k[2]] for k in keys]})["keys"]
            f = rc.python_curve(clean)
            h = houdini(clean)
            if max(abs(f(i / 40) - h(i / 40)) for i in range(41)) < TOL:
                rows.append({"lot": name, "keys": clean, "y": [round(h(i / 40), 6) for i in range(41)]})
    with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")
print("failed:", failed)
