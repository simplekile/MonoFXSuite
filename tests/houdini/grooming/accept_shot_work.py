"""MONO Grooming F5 / F6, the whole path: publish -> into the shot -> Cache shot -> MonoFX Loader.

usage: hython accept_shot_work.py <suite> <groom scene> <project> <out_dir>
<groom scene>: Helen with her modelled scalp and hair mesh wired. <project>: a project whose shot sh025 has an anim
publish v002, frames 3-9, with the hair rig's tubes in geo_char_Helen.usd (one lock's tube missing, one renamed) and a clone
geo_char_Helen_inst02.usd, at 24 fps. It is copied; nothing in it is written. No GUI, no render.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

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
WORK = ASSET + "/04_grooming/work"
os.makedirs(WORK)
ga, node = lib.open_scene(SUITE, SCENE)
from apps.houdini import grooming_shot_work as work  # noqa: E402
from tools.fx.grooming import shot_files  # noqa: E402

C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE, "library": node.type().definition().libraryFilePath()})
hou.hipFile.save(WORK + "/char_Helen_grooming_v001.hiplc")
U = float(node.evalParm("unit_cm"))


def curves(path: str, frame=None) -> dict:
    """{prim path: points (cm)} of a groom file."""
    stage = Usd.Stage.Open(path)
    when = Usd.TimeCode.Default() if frame is None else Usd.TimeCode(frame)
    return {str(p.GetPath()): np.array(UsdGeom.BasisCurves(p).GetPointsAttr().Get(when), float) * U
            for p in stage.Traverse() if p.IsA(UsdGeom.BasisCurves)}


def hair(n, name: str) -> dict:
    """{lock id: points (cm)} of the node's GROOM / GROOM_REST."""
    g = ga._cooked(n, name)
    P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(float) * U
    ids = np.frombuffer(g.primIntAttribValuesAsString("lock_id"), np.int32)
    of = np.repeat(ids, [p.numVertices() for p in g.prims()])
    return {int(i): P[of == i] for i in np.unique(ids)}


def apart(a: dict, b: dict) -> float:
    """The largest distance between two grooms; infinite when they are not the same strands."""
    if set(a) != set(b) or any(a[k].shape != b[k].shape for k in a):
        return float("inf")
    return max(float(np.linalg.norm(a[k] - b[k], axis=1).max()) for k in a)


def listing(folder: str) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*")) if os.path.isdir(folder) else []


# ---- 1. publish ----
data = ga.read_data(node)
data.asset = "char_Helen"
ga.write_data(node, data, "accept: the asset's name")
res = ga.publish(node, "v001")
version_dir = ASSET + "/04_grooming/publish/v001"
kept = listing(version_dir + "/_grooming")
C.add("publish keeps the rest scalp, hair mesh and split", res.ok and {"rest_scalp.bgeo", "rest_hair.bgeo",
                                                                      "regions.bgeo"} <= set(kept), res.message, kept)
data = ga.read_data(node)
names = {lk.id: lk.name for lk in data.locks if not lk.excluded}
published = curves(version_dir + "/char_Helen_grooming_publish.usd")

# ---- 2. into the shot ----
hou.hipFile.clear(suppress_save_prompt=True)
hou.setFps(30)
hou.setFrame(1)             # outside the anim (3-9)
who = shot_files.shot_instances(PROJ, "sh025")
C.add("the shot's characters are found, the clone apart", [a.instance for a in who] == ["char_Helen",
                                                                                     "char_Helen_inst02"], who)
t = time.perf_counter()
got = work.bring_in(who[0])
C.add("the groom comes into the shot in one action", got.ok, got.message, round(time.perf_counter() - t, 1))
if not got.ok:
    C.write(done=True)
    sys.exit(1)
shot = got.node
C.add("every input is wired", all(i is not None for i in shot.inputs()[:4]), [i and i.name() for i in shot.inputs()])
C.add("the timeline is the anim's", hou.fps() == 24 and tuple(hou.playbar.frameRange()) == (3, 9), hou.fps(),
      tuple(hou.playbar.frameRange()))
C.add("the playhead is inside the anim", hou.frame() == 3, hou.frame())
paths = {i: p for i, p in ga.usd_paths.prims_of(ga.read_data(shot)).locks.items()}
rest = {ga.usd_paths.ROOT + "/" + paths[i]: P for i, P in hair(shot, "GROOM_REST").items()}
worst = {k: float(np.linalg.norm(rest[k] - published[k], axis=1).max()) if k in published and rest[k].shape ==
         published[k].shape else None for k in rest}
C.add("the hair at rest is the published hair", apart(rest, published) < 1e-3, f"{apart(rest, published):.6f} cm",
      {k: v for k, v in worst.items() if v is None or v > 1e-3})
C.add("no node error", not lib.node_errors(shot), lib.node_errors(shot)[:3])

# the animated scalp is the head's own points
hou.setFrame(6)
head = Usd.Stage.Open(who[0].path)
prim = head.GetPrimAtPath(shot.parent().node("anim_head").evalParm("primpattern"))
M = np.array(UsdGeom.XformCache(6).GetLocalToWorldTransform(prim))
H = np.array(UsdGeom.Mesh(prim).GetPointsAttr().Get(6), float) @ M[:3, :3] + M[3, :3]
S = np.frombuffer(shot.inputs()[3].geometry().pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
at = np.array(shot.inputs()[3].geometry().pointIntAttribValues("src_pt"))
C.add("the animated scalp is the head's own points", np.abs(H[at] - S).max() < 1e-4, prim.GetPath(), len(S))

# F frames the hair where the shot puts it, and the hair is on its head
g = ga._cooked(shot, "GROOM")
P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(float)
box = ga.locks_box(shot, None)
centre = (P.min(0) + P.max(0)) / 2
C.add("the locks' box is where the shot's hair is", np.linalg.norm(np.array(box.center()) - centre) * U < 5,
      f"{np.linalg.norm(np.array(box.center()) - centre) * U:.2f} cm between the centres", 5)
starts = np.r_[0, np.cumsum([p.numVertices() for p in g.prims()])[:-1]][::40]
away = max(float(np.linalg.norm(S - P[i], axis=1).min()) for i in starts) * U
C.add("the shot's roots are on the animated head", away < 3, f"{away:.2f} cm to the nearest scalp point", 3)

# the clone
two = work.bring_in(who[1])
C.add("a clone gets its own node", two.ok and two.node != shot and two.node.parent().name() == "char_Helen_inst02_groom",
      two.message)
again = work.bring_in(who[0])
C.add("the same character again updates its node", again.node == shot and len(ga.find_nodes()) == 2, again.message)

if hou.undos.areEnabled():
    hou.undos.performUndo()
    C.add("it is one undo step", len(ga.find_nodes()) == 2 and shot.parent() is not None, hou.undos.undoLabels()[:2])

# ---- 3. the checks before a cache ----
fx = PROJ + "/02_shots/sh025/02_fx"
t = time.perf_counter()
check = work.check_shot(shot)
rig = Usd.Stage.Open(who[0].path)
tubes = {p.GetName() for p in rig.Traverse() if UsdGeom.PrimvarsAPI(p).HasPrimvar("groom_id")}
C.add("the lock without a tube is named, nothing else", not check.blocked and len(check.at_rest) == 1 and
      check.at_rest[0] in set(names.values()) - tubes and len(check.lines()) == 1, check.lines(),
      f"{(time.perf_counter() - t) / 7:.2f} s a frame")
wide = work.check_shot(shot, 8, 11)
C.add("frames past the anim are named", any("10-11" in x for x in wide.lines()), wide.lines())
scalp = shot.inputs()[3]
shot.setInput(3, None)
bare = work.check_shot(shot, 3, 4)
C.add("a missing animated scalp is named", "animated scalp" in bare.scalp, bare.lines())
shot.setInput(3, scalp)
tube_in = shot.inputs()[2]
shot.setInput(2, None)
still = work.check_shot(shot, 3, 4)
C.add("a groom that follows nothing is refused", bool(still.blocked) and not work.cache_shot(shot, 3, 4).ok,
      still.blocked)
shot.setInput(2, tube_in)
# the hair rig under another transform than the head: named, whichever way the anim's hair comes in
moved = shot.parent().createNode("attribwrangle", "elsewhere")
moved.setInput(0, tube_in)
shot.setInput(2, moved)
told = {}
for what, code in (("mirrored", "v@P *= {1, -1, -1};"), ("10 cm up", f"v@P.y += {10 / U};"),
                   ("off on frame 4", "if (@Frame == 4) v@P.x += 1;")):
    moved.parm("snippet").set(code)
    told[what] = work.check_shot(shot, 3, 5).off
C.add("hair away from its head is named", "658 m" in told["mirrored"] and "10 cm" in told["10 cm up"] and
      "on frame 4" in told["off on frame 4"], told)
C.add("the clone's hair is on its own head", not work.check_shot(two.node, 3, 4).off)
anim_hair = shot.parent().node("anim_hair")
tubes_only = anim_hair.evalParm("primpattern")
names_of = set(hou.Geometry(shot.inputs()[1].geometry()).primStringAttribValues("name"))
cards = [str(p.GetPath()) for p in rig.Traverse() if p.IsA(UsdGeom.Mesh) and
         p.GetName() in names_of and not UsdGeom.PrimvarsAPI(p).HasPrimvar("groom_id")]
anim_hair.parm("primpattern").set(" ".join(cards))
by_mesh = {}
for what, code in (("as published", ""), ("a metre away", "v@P.x += 1;")):
    moved.parm("snippet").set(code)
    got = work.check_shot(shot, 3, 4)
    by_mesh[what] = (got.off, got.blocked, len(got.at_rest))
C.add("the modelled hair mesh is measured too", not by_mesh["as published"][0] and "m from" in by_mesh["a metre away"][0],
      by_mesh, f"{len(cards)} card meshes")
anim_hair.parm("primpattern").set(tubes_only)
shot.setInput(2, tube_in)
moved.destroy()
nan = shot.parent().createNode("attribwrangle", "broken")
nan.setInput(0, scalp)
nan.parm("snippet").set("if (@Frame == 4 && @ptnum == 7) @P.x = 1e30 * 1e30;")
shot.setInput(3, nan)
broken = work.check_shot(shot, 3, 5)
C.add("a frame with a broken scalp is named", any(x.startswith("Frame 4:") for x in broken.lines()), broken.lines())
shot.setInput(3, scalp)
nan.destroy()
C.add("the checks write nothing", not os.path.exists(fx), listing(fx))

# a shot's node never publishes, not even from the asset's own folder
here = hou.hipFile.path()
hou.hipFile.setName(WORK + "/char_Helen_grooming_v002.hiplc")
before = listing(ASSET + "/04_grooming/publish")
no = ga.publish(shot)
C.add("a shot's node does not publish the asset", not no.ok and "sh025" in no.message and
      before == listing(ASSET + "/04_grooming/publish"), no.message)
hou.hipFile.setName(here)

# ---- 4. cache ----
hou.setFrame(5)
hou.setUpdateMode(hou.updateMode.Manual)        # an artist may work so: the cache must not stand still


def stop_at(n: int):
    return lambda done, total, text: not (text.startswith("Caching") and done >= n)


gone = work.cache_shot(shot, 3, 6, stop_at(2), check)
C.add("a cancel leaves nothing", gone.cancelled and not os.path.exists(fx), gone.message, listing(fx))
real = work._check_hair


def fail(n, frame, strands):
    if frame == 5:
        raise RuntimeError("frame 5: made to fail")
    real(n, frame, strands)


work._check_hair = fail
bad = work.cache_shot(shot, 3, 6, None, check)
work._check_hair = real
C.add("an error leaves nothing and says why", not bad.ok and "frame 5" in bad.message and not os.path.exists(fx),
      bad.message, listing(fx))
steps = []
t = time.perf_counter()
done = work.cache_shot(shot, None, None, lambda *a: steps.append(a) or True, check)
C.add("the shot is cached", done.ok and done.version == "v001", done.message,
      f"{(time.perf_counter() - t) / 7:.2f} s a frame")
C.add("the frame and the update mode are back", hou.frame() == 5 and
      hou.updateModeSetting() == hou.updateMode.Manual, hou.frame())
hou.setUpdateMode(hou.updateMode.AutoUpdate)
files = listing(done.folder)
C.add("one file a frame of the anim's range, in the character's folder", files == sorted(
    [f"sh025_groom.{f:04d}.usd" for f in range(3, 10)] + ["publish_meta.json"]) and
    listing(fx + "/groom/publish")[0] == "v001", files)
meta = json.load(open(done.folder + "/publish_meta.json", encoding="utf-8"))
C.add("publish_meta.json says the range, the groom and the anim", (meta["fps"], meta["playback_range"],
      meta["groom_version"], meta["anim_version"], meta["instance"]) == (24.0, [3, 9], "v001", "v002", "char_Helen"),
      meta)
first = Usd.Stage.Open(done.folder + "/sh025_groom.0006.usd")
pts = UsdGeom.BasisCurves(first.GetPrimAtPath(sorted(published)[0])).GetPointsAttr()
C.add("a file holds one sample at its frame, at the anim's fps", pts.GetTimeSamples() == [6.0] and
      first.GetTimeCodesPerSecond() == 24, pts.GetTimeSamples(), first.GetTimeCodesPerSecond())
hou.setFrame(6)
live6 = {ga.usd_paths.ROOT + "/" + paths[i]: P for i, P in hair(shot, "GROOM").items()}
C.add("the files are output 1", apart(live6, curves(done.folder + "/sh025_groom.0006.usd", 6)) < 1e-3,
      f"{apart(live6, curves(done.folder + '/sh025_groom.0006.usd', 6)):.6f} cm")
hou.setFrame(7)
live7 = {ga.usd_paths.ROOT + "/" + paths[i]: P for i, P in hair(shot, "GROOM").items()}
C.add("the hair moves in the shot", apart(live6, live7) > 0.01, f"{apart(live6, live7):.3f} cm, frame 6 to 7")
before = {f: os.path.getmtime(done.folder + "/" + f) for f in files}
clone = work.cache_shot(two.node, 3, 4)
C.add("the clone has its own folder, the version before untouched", clone.ok and
      clone.folder.endswith("/v002/char_Helen_inst02") and
      before == {f: os.path.getmtime(done.folder + "/" + f) for f in files}, clone.message)

# ---- 5. the loader ----
hou.hda.installFile(SUITE + "/otls/monofx_loader.hdalc", force_use_assets=True)
stage_net = hou.node("/obj").createNode("lopnet", "check")
from apps.houdini import anim_loader_adapter as al  # noqa: E402

hou.hipFile.save(PROJ + "/02_shots/sh025/sh025_check_v001.hiplc")
made = al.load_shot(stage_net, PROJ, "sh025", "v002")
loaders = {al.read_state(n).instance_name: n for n in al.find_loaders()}
one = loaders["char_Helen"]
state = al.read_state(one)
C.add("the loader takes each character's own cache", state.versions["groom"] == "v001" and
      al.read_state(loaders["char_Helen_inst02"]).versions["groom"] == "v002", state.versions)


def drawn(frame: float) -> dict:
    hou.setFrame(int(frame))
    st = one.stage()
    head_path = "/" + state.instance_name
    return {str(p.GetPath())[len(head_path):]: np.array(UsdGeom.BasisCurves(p).GetPointsAttr().Get(frame), float) * U
            for p in st.Traverse() if p.IsA(UsdGeom.BasisCurves) and str(p.GetPath()).startswith(head_path + "/")}


d6, d7, d65 = drawn(6), drawn(7), drawn(6.5)
C.add("the loaded hair is output 1 at a whole frame", max(apart(d6, live6), apart(d7, live7)) < 1e-3,
      f"{apart(d6, live6):.6f} / {apart(d7, live7):.6f} cm", sorted(d6)[:2])
half = {k: (live6[k] + live7[k]) / 2 for k in live6}
C.add("between two frames it is between them (motion blur)", apart(d65, half) < 1e-2 and apart(d65, live6) > 0.005,
      f"{apart(d65, half):.6f} cm from the middle")
told = {"bound on /Groom": one.evalParm("mx_status")}     # the fixture's lookdev is of the old layout
look = Path(al.read_state(one).project_root) / "01_assets/_characters/char_Helen/05_lookdev/publish"
new_look = look / "v002"
new_look.mkdir()
(new_look / "char_Helen_lookdev_publish.usda").write_text(next(look.glob("v001/*.usda")).read_text().replace(
    'over "Groom"', 'over "groom"'))
one.parm(al.config.P_VERSION["lookdev"]).set("v002")
al.refresh(one)
told["bound on /groom"] = one.evalParm("mx_status")
C.add("a lookdev that binds no hair is said on the node", "no hair a material" not in told["bound on /groom"] and
      "no hair a material" in told["bound on /Groom"], told)
asset_side = set(published)
C.add("lookdev's prims are the shot's", set(d6) == asset_side, len(asset_side))
C.write(done=True)
