"""Acceptance of Quick shade's colour ramp (t191, the user's pick B, 2026-12-12; `tools/fx/grooming/shade_ramp.py`).

    hython accept_shade_ramp.py <suite> <scene> <out_dir> --dump-only        (writes <out_dir>/cd.npz and stops)
    hython accept_shade_ramp.py <suite> <scene> <out_dir> [--base <cd.npz of a build before the ramp>] [--display 3]

<scene> is a copy of a Helen grooming scene in the sandbox. The display (output 0) is drawn with Shade on, Hair
preview, no lock in focus. Each point's colour is keyed by (lock id, strand id, place on the strand): colours depend on
no position, so unlike the hair they are byte-stable from run to run. Writes <out_dir>/accept.json ({item, pass, value,
limit} per check, `passed`). Checks:
  r1  untouched: every point's Cd equal to the bit to --base (the build before the ramp)
  r2  a node ramp (two own colours, Linear) gives every strand the ramp's colour at its place (random 0, overlay 0)
  r3  a group's Smooth ramp: its locks' root / middle / tip and every point as shade_ramp.evaluate
  r4  lock > group > node: a lock's own ramp wins in the group, the group's other locks keep the group's, a lock
      outside the group keeps the node's
  r5  follow keys take the lock's Viewport color (Hair color x mul)
  r6  one undo step puts the data and the colours back
  r7  no lock regrown by a ramp edit (output 0's P byte-equal before / after)
  t1  cook time of the shade branch: no ramp vs ramps on every strand (reported, medians of 3)
"""
from __future__ import annotations

import json
import os
import sys
import time

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path.insert(0, SUITE)
os.makedirs(OUT, exist_ok=True)


def _arg(name, default=""):
    return sys.argv[sys.argv.index(name) + 1].replace("\\", "/") if name in sys.argv else default


import hou  # noqa: E402
import numpy as np  # noqa: E402

EPS = 2e-6       # float32 colours against the Python ramp (values up to ~1.5)

hou.hipFile.load(SCENE, suppress_save_prompt=True, ignore_load_warnings=True)
LIB = SUITE + "/otls/mono_grooming.hdalc"
hou.hda.installFile(LIB, force_use_assets=True)
for d in hou.hda.definitionsInFile(LIB):
    d.setIsPreferred(True)
from apps.houdini import grooming_adapter as ga  # noqa: E402
from tools.fx.grooming import config, model  # noqa: E402

node = [n for n in hou.node("/obj").allSubChildren() if n.type().name().startswith("mono::grooming")][0]
checks: list[dict] = []


def check(item, ok, value, limit=""):
    checks.append({"item": item, "pass": None if ok is None else bool(ok), "value": value, "limit": limit})
    print(("PASS " if ok else "INFO " if ok is None else "FAIL ") + item, value, limit, flush=True)


def _set(name, value):
    p = node.parm(name)
    if p is not None:
        with hou.undos.disabler():
            p.set(value)


_set("display_mode", int(_arg("--display", "2")))   # 2 Hair preview, 3 Hair
for name in ("focus_ids", "isolate_ids", "preview_ids"):
    _set(name, "")
_set(config.SHADE_PARM, 1)
_set(config.SHADE_OVERLAY_PARM, 0.0)

KEYS = """int vtx = pointvertex(0, @ptnum);
int pr = vertexprim(0, vtx);
int nv = primvertexcount(0, pr);
f@acc_u = nv > 1 ? float(vertexprimindex(0, vtx)) / float(nv - 1) : -1.0;
i@acc_k = vertexprimindex(0, vtx);
i@acc_lid = hasprimattrib(0, "lock_id") ? prim(0, "lock_id", pr) : -1;
i@acc_sid = hasprimattrib(0, "id") ? prim(0, "id", pr) : -1;
"""


def read():
    """Output 0 as arrays sorted by (lock id, strand id, place): Cd, P, u, lock id, and the cook time."""
    t = time.perf_counter()
    g = node.geometry()
    cook = time.perf_counter() - t
    verb = hou.sopNodeTypeCategory().nodeVerb("attribvop")
    verb.setParms({"bindclass": 2, "vexsrc": 3, "vexsnippet": KEYS})
    out = hou.Geometry()
    verb.execute(out, [g])
    a = {k: np.array(out.pointFloatAttribValues(k) if k in ("acc_u",) else out.pointIntAttribValues(k))
         for k in ("acc_u", "acc_k", "acc_lid", "acc_sid")}
    cd = np.array(out.pointFloatAttribValues("Cd"), np.float32).reshape(-1, 3) if out.findPointAttrib("Cd") else None
    p = np.array(out.pointFloatAttribValues("P"), np.float32).reshape(-1, 3)
    order = np.lexsort((a["acc_k"], a["acc_sid"], a["acc_lid"]))
    keys = np.stack([a["acc_lid"], a["acc_sid"], a["acc_k"]], 1)[order]
    return {"keys": keys, "cd": cd[order] if cd is not None else None, "p": p[order], "u": a["acc_u"][order],
            "lid": a["acc_lid"][order], "cook": cook}


base = read()
strands = base["u"] >= 0
print("points", len(base["u"]), "on strands", int(strands.sum()), flush=True)
if "--dump-only" in sys.argv:
    np.savez_compressed(OUT + "/cd.npz", keys=base["keys"], cd=base["cd"])
    print("dumped", OUT + "/cd.npz")
    sys.exit(0)

from tools.fx.grooming import shade_ramp as R  # noqa: E402

# r1: untouched = the build before the ramp, to the bit
ref = _arg("--base")
if ref:
    z = np.load(ref)
    same_keys = z["keys"].shape == base["keys"].shape and np.array_equal(z["keys"], base["keys"])
    equal = same_keys and np.array_equal(z["cd"], base["cd"])
    diff = float(np.abs(z["cd"] - base["cd"]).max()) if same_keys else None
    check("r1_untouched_byte_equal", equal, {"points": int(len(base["keys"])), "same_keys": bool(same_keys),
                                             "max_diff": diff}, "every Cd bit-equal")
else:
    check("r1_untouched_byte_equal", None, "no --base given", "")

hair = tuple(node.parmTuple("shade_color").eval())
_set("shade_random", 0.0)   # the ramp's own colours (random and overlay off)
data = ga.read_data(node)
for lv in [g.overrides for g in data.groups] + [lk.overrides for lk in data.locks]:   # a clean start
    lv.pop(model.SHADE_LOOK_SETTING, None)
    lv.pop(model.VIEWPORT_COLOR_SETTING, None)
with hou.undos.disabler():
    ga.write_data(node, data, "accept: clean look")
plain = read()


def expect(ramp, rows, hair_of=None):
    """shade_ramp.evaluate for each point in rows (hair_of: lock id -> hair colour)."""
    out = np.empty((int(rows.sum()), 3))
    us, lids = plain["u"][rows], plain["lid"][rows]
    for i, (u, lid) in enumerate(zip(us, lids)):
        out[i] = R.evaluate(ramp, hair_of(lid) if hair_of else hair, float(u))
    return out


NODE_RAMP = {"blend": "linear", "keys": [{"pos": 0.0, "rgb": [1.0, 0.0, 0.0]}, {"pos": 1.0, "rgb": [0.0, 0.0, 1.0]}]}
GROUP_RAMP = {"blend": "smooth", "keys": [{"pos": 0.0, "rgb": [0.0, 1.0, 0.0]}, {"pos": 0.5, "mul": 1.0},
                                          {"pos": 1.0, "rgb": [1.0, 1.0, 1.0]}]}
LOCK_RAMP = {"blend": "hard", "keys": [{"pos": 0.0, "rgb": [0.2, 0.2, 0.2]}, {"pos": 0.5, "rgb": [0.9, 0.8, 0.1]}]}
FOLLOW = {"blend": "linear", "keys": [{"pos": 0.0, "mul": 0.5}, {"pos": 1.0, "mul": 2.0}]}

# r2: the node's ramp on every strand
ga.set_shade_look(node, shade_ramp=NODE_RAMP)
got = read()
rows = strands & (got["u"] >= 0)
err = float(np.abs(got["cd"][rows] - expect(NODE_RAMP, rows)).max())
check("r2_node_ramp_every_point", err <= EPS, round(err, 9), f"<= {EPS}")
p_same = np.array_equal(got["p"], plain["p"])
check("r7_no_lock_regrown_node_ramp", p_same, "P byte-equal" if p_same else "P moved", "")
t_node = []

# r3 / r4 / r5: a group's ramp, a lock's own, a Viewport color under follow keys
data = ga.read_data(node)
lock_group = {lk.id: lk.group for lk in data.locks}
groups = [g for g in data.groups if sum(1 for lk in data.locks if lk.group == g.id) >= 3]
g0 = groups[0]
members = sorted(lk.id for lk in data.locks if lk.group == g0.id)
own_lock, follow_lock = members[0], members[1]
outside = next(lid for lid, gid in sorted(lock_group.items()) if gid != g0.id)
g0.overrides[model.SHADE_LOOK_SETTING] = {config.SHADE_RAMP_KEY: GROUP_RAMP}
data.lock(own_lock).overrides[model.SHADE_LOOK_SETTING] = {config.SHADE_RAMP_KEY: LOCK_RAMP}
vc = (0.6, 0.3, 0.1)
data.lock(follow_lock).overrides[model.SHADE_LOOK_SETTING] = {config.SHADE_RAMP_KEY: FOLLOW}
data.lock(follow_lock).overrides[model.VIEWPORT_COLOR_SETTING] = list(vc)
before_cd = got["cd"].copy()
ga.write_data(node, data, "accept: ramps by level")
lev = read()
check("r7_no_lock_regrown_level_ramps", np.array_equal(lev["p"], plain["p"]), "P byte-equal", "")


def err_of(lids, ramp, hair_of=None):
    rows = strands & np.isin(lev["lid"], list(lids))
    return float(np.abs(lev["cd"][rows] - expect(ramp, rows, hair_of)).max()), int(rows.sum())


rest = [lid for lid in members if lid not in (own_lock, follow_lock)]
e_group, n_group = err_of(rest, GROUP_RAMP)
check("r3_group_ramp_every_point", e_group <= EPS, {"err": round(e_group, 9), "points": n_group}, f"<= {EPS}")
# root, middle and tip of one strand of the group, against the keys themselves
rows = np.where(strands & np.isin(lev["lid"], rest))[0]
sid = tuple(lev["keys"][rows[0]][:2])
strand = rows[(lev["keys"][rows][:, 0] == sid[0]) & (lev["keys"][rows][:, 1] == sid[1])]
us = lev["u"][strand]
mid = strand[np.argmin(np.abs(us - 0.5))]
picks = {"root": (lev["cd"][strand[0]], (0.0, 1.0, 0.0)), "tip": (lev["cd"][strand[-1]], (1.0, 1.0, 1.0)),
         "middle": (lev["cd"][mid], R.evaluate(GROUP_RAMP, hair, float(lev["u"][mid])))}
worst = max(float(np.abs(np.array(a) - np.array(b)).max()) for a, b in picks.values())
check("r3_group_root_middle_tip", worst <= EPS,
      {k: [round(float(x), 5) for x in a] for k, (a, _b) in picks.items()} | {"middle_u": round(float(lev["u"][mid]), 4)},
      "green, its hair colour near the middle, white")
e_lock, n_lock = err_of([own_lock], LOCK_RAMP)
check("r4_lock_ramp_wins_in_its_group", e_lock <= EPS, {"err": round(e_lock, 9), "points": n_lock}, f"<= {EPS}")
e_out, n_out = err_of([outside], NODE_RAMP)
check("r4_lock_outside_keeps_the_nodes", e_out <= EPS, {"err": round(e_out, 9), "points": n_out}, f"<= {EPS}")
e_vc, n_vc = err_of([follow_lock], FOLLOW, lambda _lid: vc)
check("r5_follow_keys_take_the_viewport_color", e_vc <= EPS, {"err": round(e_vc, 9), "points": n_vc}, f"<= {EPS}")

# r6: one undo puts the group / lock ramps back off
hou.undos.performUndo()
undone = read()
data_back = ga.read_data(node)
no_ramp = all(config.SHADE_RAMP_KEY not in (lv.get(model.SHADE_LOOK_SETTING) or {})
              for lv in [g.overrides for g in data_back.groups] + [lk.overrides for lk in data_back.locks])
check("r6_one_undo_step", no_ramp and np.array_equal(undone["cd"], before_cd),
      {"data_clean": no_ramp, "cd_back": bool(np.array_equal(undone["cd"], before_cd))}, "")


# t1: the shade branch's cook, no ramp against ramps on every strand
def timed(set_value, n=3):
    out = []
    for i in range(n):
        set_value(i)
        t = time.perf_counter()
        node.geometry()
        out.append(time.perf_counter() - t)
    return round(float(np.median(out)), 3)


ga.set_shade_look(node, shade_ramp=None)
t_plain = timed(lambda i: _set("shade_tip_light", 1.3 + i * 0.01))
t_ramp = timed(lambda i: ga.set_shade_look(node, shade_ramp=dict(NODE_RAMP, keys=[
    {"pos": 0.0, "rgb": [1.0, 0.0, i / 10]}, {"pos": 1.0, "rgb": [0.0, 0.0, 1.0]}])))
check("t1_shade_cook_s", None, {"no_ramp": t_plain, "node_ramp": t_ramp, "points": int(len(plain["u"]))}, "")

passed = all(c["pass"] is not False for c in checks)
json.dump({"passed": passed, "checks": checks}, open(OUT + "/accept.json", "w"), indent=1)
print("PASSED" if passed else "FAILED")
