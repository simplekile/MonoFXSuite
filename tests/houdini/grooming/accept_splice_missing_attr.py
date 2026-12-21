"""merge_parts' splice with an attribute some parts lack (user's Mesh display, 2026-12-11): the whole merge holds the
union of every part's attributes, a changed part (new and old with the same signature, so the same attributes) can lack
one of them; reading it from that part raised "Invalid attribute name".

    hython accept_splice_missing_attr.py <suite>

Eight tiny parts (a point, a prim float and a prim string attribute; part 0 and 3 also hold `extra` float and `tag`
string, the others do not). Merge, then change b (lacks them) and e (holds them):
the second merge splices, and equals a plain merge of the new parts."""
from __future__ import annotations

import sys

SUITE = sys.argv[1]
sys.path.insert(0, SUITE)
import hou  # noqa: E402

from apps.houdini import grooming_adapter as ga  # noqa: E402


def part(w: float, extra: bool, tag: str = "a", npts: int = 3) -> "hou.Geometry":
    g = hou.Geometry()
    g.addAttrib(hou.attribType.Point, "wp", 0.0)
    g.addAttrib(hou.attribType.Prim, "w", 0.0)
    g.addAttrib(hou.attribType.Prim, "name", "")
    if extra:
        g.addAttrib(hou.attribType.Prim, "extra", 0.0)
        g.addAttrib(hou.attribType.Prim, "tag", "")
    pts = [g.createPoint() for _ in range(npts)]
    for i, p in enumerate(pts):
        p.setPosition((i, float(w), 0))
        p.setAttribValue("wp", float(w) + i)
    pr = g.createPolygon()
    for p in pts:
        pr.addVertex(p)
    pr.setAttribValue("w", float(w))
    pr.setAttribValue("name", tag)
    if extra:
        pr.setAttribValue("extra", float(w) * 10)
        pr.setAttribValue("tag", tag)
    return g.freeze(read_only=True)


def dump(g):
    out = {"P": [tuple(round(x, 4) for x in p.position()) for p in g.points()],
           "wp": [p.attribValue("wp") for p in g.points()]}
    for n in ("w", "name", "extra", "tag"):
        if g.findPrimAttrib(n) is not None:
            out[n] = [p.attribValue(n) for p in g.prims()]
    return out


old = {"a": part(1, True), "b": part(2, False), "c": part(3, False), "d": part(4, False), "e": part(5, True, "e"),
       "f": part(6, False), "g": part(7, False), "h": part(8, False)}
seq = list(old)
slot = ("accept_splice_missing_attr", 1)

g1 = hou.Geometry()
m1 = ga.merge_parts(g1, slot, seq, old.__getitem__)
assert m1 == "merge", m1
seq2 = ["a", "b2", "c", "d", "e2", "f", "g", "h"]
parts2 = dict(old, b2=part(20, False, "b2"), e2=part(50, True, "e2"))
g2 = hou.Geometry()
m2 = ga.merge_parts(g2, slot, seq2, parts2.__getitem__)
want = hou.Geometry()
for k in seq2:
    want.merge(parts2[k])
assert m2 == "splice", f"mode {m2}"
assert dump(g2) == dump(want), (dump(g2), dump(want))
print("ok: splice with an attribute some parts lack")
