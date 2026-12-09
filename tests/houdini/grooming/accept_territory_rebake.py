"""A bake asked for again on a split that is baked already (t168, 107's find on helen_density_shade), one scene in its
own process (accept_v03.py step `territory`):

    hython accept_territory_rebake.py <suite> <scene.hiplc> <out.json>

The scene must hold an older split (its data asks for a bake). Steps:
1. an edit bakes it (the first write);
2. the data from before the bake is put back with no undo step (what a copy read before the bake and written after it
   does: the pending flag on again, no Territory layers), then another edit: before t168 `bake()` raised "An attribute
   with this name already exists" on every write after that;
3. the flag is set on the baked data itself (its layers kept) and one more edit runs.
After 2 and 3: no error, the flag cleared, one Territory layer per baked lock (none twice), and the per-prim owners the
bake keeps (`territory_baked`) the same as the first bake's.
"""
from __future__ import annotations

import json
import sys
import traceback

SUITE, SCENE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import accept_lib as alib  # noqa: E402

R: dict = {"suite": SUITE, "scene": SCENE, "steps": []}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


def main():
    ga, node = alib.open_scene(SUITE, SCENE)
    from tools.fx.grooming import config, model

    def raw():
        return json.loads(node.parm(config.DATA_PARM).unexpandedString())

    def baked():
        fz = node.parm(ga.PARM_REGIONS).evalAsGeometry()
        a = fz.findPointAttrib("territory_baked")
        return [list(x) for x in fz.pointIntListAttribValues("territory_baked")] if a is not None else None

    def state(tag, err=""):
        d = raw()
        terr = [m for m in d.get("masks", []) if m.get("kind") == "territory"]
        owners = [tuple(m.get("locks", [])) for m in terr]
        row = {"step": tag, "error": err, "flag": bool(d.get("territory_bake")), "territory_layers": len(terr),
               "layers_twice": len(owners) - len(set(owners)),
               "baked_paint": sum(1 for m in d.get("masks", []) if m.get("name") == "Baked split")}
        R["steps"].append(row)
        return row

    def edit(i, value, tag, flag=None):
        d = ga.read_data(node)
        if flag is not None:
            d.territory_bake = flag
        lk = d.locks[i]
        lk.overrides = {**lk.overrides, "width_mult": value}
        d.mark_stale("t168 rebake", [lk.id])
        try:
            ga.write_data(node, d, "t168 rebake")
            return state(tag)
        except Exception:
            return state(tag, traceback.format_exc()[-1200:])

    R["pending_on_load"] = bool(raw().get("territory_bake"))
    before = node.parm(config.DATA_PARM).unexpandedString()
    edit(0, 1.05, "first edit bakes")
    first = baked()
    R["first_baked_prims"] = None if first is None else sum(1 for o in first if o)
    # the data from before the bake, put back as a stale copy would (no undo step, no split)
    ga.write_data_live(node, model.GroomData.from_json(before))
    state("stale data back")
    edit(1, 1.05, "edit after the stale data")
    R["same_after_stale"] = baked() == first
    edit(2, 1.05, "flag on the baked data", flag=True)
    R["same_after_flag"] = baked() == first
    R["done"] = True


try:
    main()
except Exception:
    R["error"] = traceback.format_exc()
save()
print(json.dumps({k: v for k, v in R.items() if k != "steps"}))
