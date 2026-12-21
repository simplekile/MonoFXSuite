"""v0.4 W4, acceptance item 6's last part: StagedFiles' t54 cases repeated for the three new files (rig USD, rig FBX,
rig_map.json); accept_v04.py step i6 runs it.

    hython accept_v04_rig_fail.py <scene> <project folder (new)> <out.json>

v001 published clean; then each case fails a v002 publish and is checked: no file of this publish left, the version
folder gone (or holding only what someone else put there), v001 byte-equal, the scene's rig copy unchanged."""
import errno, hashlib, json, os, sys
SUITE = os.environ.get("SUITE") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path[:0] = [SUITE, SUITE + "/tests/houdini/grooming"]
import hou, accept_lib as alib
from apps.houdini import grooming_rig as gr
from tools.fx.grooming import rig, rig_usd, logic

SCENE, PROJ, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
R = {"scene": SCENE, "cases": {}}
ga, node = alib.open_scene(SUITE, SCENE)
work = f"{PROJ}/01_assets/_characters/char_Helen/04_grooming/work"
os.makedirs(work, exist_ok=True)
hou.hipFile.save(f"{work}/char_Helen_grooming_v001.hiplc")
PUB = f"{PROJ}/01_assets/_characters/char_Helen/04_grooming/publish"


def tree(v):
    d = f"{PUB}/{v}"
    out = {}
    for root, _dirs, files in os.walk(d):
        for f in files:
            p = os.path.join(root, f)
            out[os.path.relpath(p, d).replace("\\", "/")] = hashlib.sha1(open(p, "rb").read()).hexdigest()
    return out


res = ga.publish(node, "v001")
R["v001"] = res.message
v001 = tree("v001")
copy0 = ga.read_data(node).rig
pending0 = ga.read_data(node).rig_pending
RIG_USD = f"{PUB}/v002/char_Helen_grooming_rig.usd"


def case(name, patch, unpatch, planted=None):
    patch()
    try:
        r = ga.publish(node, "v002")
    finally:
        unpatch()
    left = tree("v002")
    if planted:
        left.pop(planted, None)
    d = ga.read_data(node)
    R["cases"][name] = {"ok": r.ok, "message": r.message, "files_left": len(left), "left": sorted(left),
                        "v002_folder": os.path.isdir(f"{PUB}/v002"), "v001_same": tree("v001") == v001,
                        "copy_same": d.rig == copy0, "pending_same": d.rig_pending == pending0}
    if planted:
        os.remove(f"{PUB}/v002/{planted}")
        for sub in ("_grooming", ""):
            p = f"{PUB}/v002/{sub}".rstrip("/")
            if os.path.isdir(p) and not os.listdir(p):
                os.rmdir(p)


# 1. the rig USD write fails half way (disk full): a partial temp file, then ENOSPC
real_write = rig_usd.write
def bad_write(path, *a, **k):
    with open(path, "wb") as fh:
        fh.write(b"#usda 1.0\n(partial")
    raise OSError(errno.ENOSPC, "No space left on device", path)
case("rig_usd_disk_full", lambda: setattr(rig_usd, "write", bad_write), lambda: setattr(rig_usd, "write", real_write))

# 2. the FBX ROP fails after writing part of its file
rop = node.node(gr.NODE_PUBLISH_RIG_FBX)
cls = type(rop)
real_render = cls.render
def bad_render(self, *a, **k):
    if self.name() == gr.NODE_PUBLISH_RIG_FBX:
        with open(self.evalParm("outputfilepath"), "wb") as fh:
            fh.write(b"Kaydara FBX Binary  \x00partial")
        raise hou.OperationFailed("t143: FBX export failed")
    return real_render(self, *a, **k)
case("rig_fbx_fails", lambda: setattr(cls, "render", bad_render), lambda: setattr(cls, "render", real_render))

# 3. rig_map.json cannot be made (a record that does not add up)
real_text = rig.rig_map_text
def bad_text(*a, **k):
    raise ValueError("t143: rig_map cannot be written")
case("rig_map_fails", lambda: setattr(rig, "rig_map_text", bad_text), lambda: setattr(rig, "rig_map_text", real_text))

# 4. disk full on the rename of the rig FBX (after the JSONs and the rig USD were renamed)
real_replace = os.replace
def bad_replace(src, dst):
    if str(dst).endswith("_grooming_rig.fbx"):
        raise OSError(errno.ENOSPC, "No space left on device", dst)
    return real_replace(src, dst)
case("rig_fbx_rename_disk_full", lambda: setattr(logic.os, "replace", bad_replace),
     lambda: setattr(logic.os, "replace", real_replace))

# 5. someone else writes the rig USD's final name while the publish runs: refused, theirs left alone
real_commit = logic.StagedFiles.commit
def racing_commit(self):
    with open(RIG_USD, "w") as fh:
        fh.write("someone else's")
    return real_commit(self)
case("rig_usd_appears", lambda: setattr(logic.StagedFiles, "commit", racing_commit),
     lambda: setattr(logic.StagedFiles, "commit", real_commit), planted="char_Helen_grooming_rig.usd")

# 6. a rig file of v002 already there before Publish: refused before anything is written
os.makedirs(f"{PUB}/v002", exist_ok=True)
open(f"{PUB}/v002/char_Helen_grooming_rig.fbx", "w").write("in the way")
r = ga.publish(node, "v002")
R["cases"]["rig_fbx_in_the_way"] = {"ok": r.ok, "message": r.message, "left": sorted(tree("v002")),
                                    "v001_same": tree("v001") == v001, "copy_same": ga.read_data(node).rig == copy0}
os.remove(f"{PUB}/v002/char_Helen_grooming_rig.fbx"); os.rmdir(f"{PUB}/v002")

# 7. after all that, v002 publishes clean
r = ga.publish(node, "v002")
R["v002_after"] = {"ok": r.ok, "message": r.message, "files": sorted(tree("v002"))}
R["errors"] = alib.node_errors(node)
json.dump(R, open(OUT, "w", encoding="utf-8", newline="\n"), indent=1, default=str)
print(json.dumps(R, indent=1, default=str))
