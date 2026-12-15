"""MONO Grooming F2 / F3: Publish writes each lock at <root>/<group>/<lock>.

usage: hython accept_publish_paths.py <suite> <scene> <out_dir>
Publishes a copy of the scene in a project of its own under <out_dir>: the layout, the default prim, every lock's
points and widths against the Groom output's rest; then a group with a name USD does not take, one renamed, a lock in
no group and one left out, published again with the note of what changed. Fails before F2 (no group level).
"""
from __future__ import annotations

import os
import shutil
import sys

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path[:0] = [SUITE, SUITE + "/tests/houdini/grooming"]

import hou  # noqa: E402
import numpy as np  # noqa: E402
from pxr import Usd, UsdGeom  # noqa: E402

import accept_lib as lib  # noqa: E402
from tools.fx.grooming import config  # noqa: E402

ROOT = getattr(config, "GROOM_USD_ROOT", "/groom")

PROJ = OUT + "/project"
WORK = PROJ + "/01_assets/_characters/char_Helen/04_grooming/work"
if os.path.isdir(PROJ):
    shutil.rmtree(PROJ)
os.makedirs(WORK)
ga, node = lib.open_scene(SUITE, SCENE)
C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE, "library": node.type().definition().libraryFilePath()})
hou.hipFile.save(WORK + "/char_Helen_grooming_v001.hiplc")


def hair() -> dict:
    """{lock id: (points, widths)} of the Groom output at rest, strands in order."""
    g = ga._cooked(node, ga.NODE_GROOM_REST)
    P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
    w = np.frombuffer(g.pointFloatAttribValuesAsString("width"), np.float32)
    ids = np.frombuffer(g.primIntAttribValuesAsString("lock_id"), np.int32)
    n = np.array([p.numVertices() for p in g.prims()])
    of = np.repeat(ids, n)
    return {int(i): (P[of == i], w[of == i]) for i in np.unique(ids)}


def read(path: str) -> tuple[str, dict, dict]:
    stage = Usd.Stage.Open(path)
    curves, types = {}, {}
    for p in stage.Traverse():
        types[str(p.GetPath())] = str(p.GetTypeName())
        if p.IsA(UsdGeom.BasisCurves):
            c = UsdGeom.BasisCurves(p)
            curves[str(p.GetPath())] = (np.array(c.GetPointsAttr().Get()), np.array(c.GetWidthsAttr().Get()),
                                        {a.GetName() for a in p.GetAuthoredAttributes()})
    return str(stage.GetRootLayer().defaultPrim), curves, types


def same(curves: dict, want: dict) -> bool:
    rest = hair()
    return set(curves) == set(want.values()) and all(
        np.array_equal(curves[want[i]][0], rest[i][0]) and np.array_equal(curves[want[i]][1], rest[i][1])
        for i in want)


def where(data) -> dict:
    """{lock id: path} from the groom itself, not by the code under test (Helen's names are all valid)."""
    names = {g.id: g.name for g in data.groups}
    return {lk.id: f"{ROOT}/{names[lk.group]}/{lk.name}" for lk in data.locks if not lk.excluded}


data = ga.read_data(node)
res = ga.publish(node, "v001")
dflt, curves, types = read(res.path) if res.ok else ("", {}, {})
want = where(data)
C.add("layout", res.ok and set(curves) == set(want.values()) and dflt == ROOT[1:],
      {"message": res.message, "default_prim": dflt, "curves": len(curves), "first": sorted(curves)[:3]},
      note="<root>/<group>/<lock>, the root the default prim")
C.add("groups_are_xforms", types.get(ROOT) == "Xform" and all(
    types.get(p.rsplit("/", 1)[0]) == "Xform" for p in curves), sorted({p.rsplit("/", 1)[0] for p in curves}))
C.add("hair_equals_the_groom", bool(curves) and same(curves, want), len(curves), note="points and widths, every lock")
extra = set().union(*(c[2] for c in curves.values())) if curves else set()
C.add("no_path_primvar", not {"primvars:usd_path", "primvars:name"} & extra, sorted(extra))

changes = getattr(ga, "publish_changes", lambda n: "no publish_changes")
C.add("nothing_changed_no_note", changes(node) == "", changes(node))
groups = [g for g in data.groups if any(lk.group == g.id and not lk.excluded for lk in data.locks)]
first, second = groups[0], groups[1]
was = first.name
mine = [lk for lk in data.locks if lk.group == second.id and not lk.excluded]
left_out, no_group = mine[0].id, mine[1].id
data.rename_group(first.id, "Tóc mái 1")
data.lock(left_out).excluded = True
data.lock(no_group).group = ""
ga.write_data(node, data, "accept: rename a group")
note = changes(node)
C.add("the_note_names_them", all(x in note for x in (f"{was} -> Toc_mai_1", mine[0].name, f"{mine[1].name} -> "
                                                     f"no_group/{mine[1].name}", "since v001")), note)
res = ga.publish(node, "v002")
dflt, curves, _ = read(res.path) if res.ok else ("", {}, {})
want2 = {i: p.replace(f"{ROOT}/{was}/", f"{ROOT}/Toc_mai_1/") for i, p in want.items() if i != left_out}
want2[no_group] = f"{ROOT}/no_group/{mine[1].name}"
C.add("renamed_and_moved", res.ok and same(curves, want2), {"message": res.message, "off": sorted(
    set(curves) ^ set(want2.values()))[:6]})
C.add("then_no_note", changes(node) == "", changes(node))
C.write(done=True)
print("passed", all(i["pass"] is not False for i in C.items))
