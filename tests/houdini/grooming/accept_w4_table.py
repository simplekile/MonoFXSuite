"""v0.4 W4: the point-order table of `rig_map.json` against the anim publish a shot will read.

hython accept_w4_table.py <anim cache .usd> <rig_map.json> <out.json>

The anim cache is the one `tests/blender/accept_hair_rig_export.py` writes from the rig W4 published (FBX -> Blender ->
the add-on's anim USD cache). It is read as a shot's SOP reads it (USD Import, unpacked to polygons) and every mesh is
held against the table: same point count, the same topology hash (`shot.topology_hash` of the faces the SOP holds),
and `shot.match` gives every lock MATCHED twice, once by `groom_id` and once by the table alone (groom_id dropped).
"""

from __future__ import annotations

import json
import os
import sys

SUITE = os.environ.get("SUITE") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path[:0] = [SUITE]

import hou  # noqa: E402
import numpy as np  # noqa: E402

from tools.fx.grooming import rig, shot  # noqa: E402

ANIM, MAP, OUT = sys.argv[1], sys.argv[2], sys.argv[3]


def main():
    text = open(MAP, encoding="utf-8").read()
    record, table = rig.from_json(text), rig.point_table_of(text)
    geo_obj = hou.node("/obj").createNode("geo", "w4_table")
    imp = geo_obj.createNode("usdimport")
    imp.parm("filepath1").set(ANIM)
    unpack = geo_obj.createNode("unpackusd::2.0")
    unpack.setInput(0, imp)
    unpack.parm("output").set("polygons")
    g = unpack.geometry()
    path_attr = "path" if g.findPrimAttrib("path") else "name"
    by = {}
    for prim, path in zip(g.prims(), g.primStringAttribValues(path_attr)):
        by.setdefault(path.rsplit("/", 1)[-1], []).append(prim)
    gid_all = (np.asarray(g.pointFloatAttribValues("groom_id"), dtype=float).reshape(-1, 2)
               if g.findPointAttrib("groom_id") else None)
    meshes, plain = [], []
    rows = {}
    for name, prims in by.items():
        glob = [v.point().number() for prim in prims for v in prim.vertices()]
        order = np.unique(glob)
        local = np.searchsorted(order, glob)
        counts = [prim.numVertices() for prim in prims]
        gid = gid_all[order] if gid_all is not None else None
        meshes.append(shot.AnimMesh(name, len(order), counts, local, gid))
        plain.append(shot.AnimMesh(name, len(order), counts, local, None))
        e = table.get(name)
        rows[name] = {"count": len(order), "in_table": e is not None,
                      "count_same": e is not None and e["count"] == len(order),
                      "topo_same": e is not None and e["topo"] == shot.topology_hash(counts, local)}
    layout = shot.shot_layout([x.lock_id for x in record.locks if not x.gone], record)
    by_gid = shot.match(meshes, layout)
    by_table = shot.match(plain, layout, table=table)
    status = lambda m: {k: sum(1 for x in m.locks.values() if x.status == k) for k in {x.status for x in m.locks.values()}}  # noqa: E731
    R = {"anim": ANIM, "rig_map": MAP, "meshes": len(rows), "table_meshes": len(table),
         "in_table": sum(r["in_table"] for r in rows.values()),
         "count_same": sum(r["count_same"] for r in rows.values()),
         "topo_same": sum(r["topo_same"] for r in rows.values()),
         "faces": sum(len(p) for p in by.values()), "groom_id_read": gid_all is not None,
         "match_by_groom_id": status(by_gid), "match_by_table": status(by_table),
         "refused_by_table": by_table.refused[:5], "differ": [n for n, r in rows.items() if not r["topo_same"]][:5]}
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(R, fh, indent=1)
    print(json.dumps(R, indent=1))


main()
