"""MONO Grooming F5 / F6, the Shot page's run over the real node: the panel's controller on the adapter, no view of Qt.

usage: hython accept_shot_page.py <suite> <groom scene> <project> <out_dir>
Same inputs as accept_shot_work.py (a shot sh025 with char_Helen and char_Helen_inst02). One asset published before a
shot could use it (char_Old) and its anim file are added to the copy. Nothing in <project> is written. No GUI.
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

import accept_lib as lib  # noqa: E402

PROJ = OUT + "/project"
if os.path.isdir(PROJ):
    shutil.rmtree(PROJ)
shutil.copytree(SOURCE, PROJ)
ASSET = PROJ + "/01_assets/_characters/char_Helen"
os.makedirs(ASSET + "/04_grooming/work")
ga, node = lib.open_scene(SUITE, SCENE)
from apps.houdini import grooming_shot_work as work  # noqa: E402
from tools.fx.grooming import shot_page  # noqa: E402

C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE, "library": node.type().definition().libraryFilePath()})


def publish(version: str) -> None:
    ga_node = hou.node(NODE)
    data = ga.read_data(ga_node)
    data.asset = "char_Helen"
    ga.write_data(ga_node, data, "accept: the asset's name")
    res = ga.publish(ga_node, version)
    assert res.ok, res.message


NODE = node.path()
hou.hipFile.save(ASSET + "/04_grooming/work/char_Helen_grooming_v001.hiplc")
publish("v001")
old = Path(PROJ + "/01_assets/_characters/char_Old/04_grooming/publish/v001/_grooming")
old.mkdir(parents=True)
(old / "publish.json").write_text("{}")
anims = Path(PROJ + "/02_shots/sh025/01_anim/publish/v002")
shutil.copy(anims / "geo_char_Helen.usd", anims / "geo_char_Old.usd")
meta = anims / "publish_meta.json"
if meta.is_file():
    said = json.loads(meta.read_text(encoding="utf-8"))
    said.setdefault("outputs", []).append({"file": "geo_char_Old.usd", "type": "geo"})
    meta.write_text(json.dumps(said), encoding="utf-8")


class View:
    stop, last = "", None

    def __init__(self) -> None:
        self.lines: list = []

    def background(self, do, done) -> None:
        done(do(), None)

    def show_shot(self, data) -> None:
        self.shown = data

    def show_shot_selection(self, data) -> None:
        self.sel = data

    def shot_message(self, text, kind="") -> None:
        self.said = (text, kind)

    def shot_results(self, lines) -> None:
        self.said = (". ".join(x["text"] for x in lines), " ".join(x["tone"] for x in lines),
                     " / ".join(x["next"] for x in lines if x["next"]))

    def shot_running(self, on) -> None:
        pass

    def shot_progress(self, share, text, side="") -> bool:
        self.lines.append((round(share, 3), text, side))
        return not (self.stop and text.startswith(self.stop))

    def states(self) -> dict:
        return {r["name"]: r["state"][0] for r in self.shown["rows"]}


class Page(shot_page.ShotPageMixin):
    def __init__(self) -> None:
        self.view, self.adapter = View(), ga

    def paint_off(self) -> None:
        pass

    tool_reset = paint_off

    def _node_at(self, path):
        return hou.node(path)


def listing(folder: str) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*") if p.is_file()) \
        if os.path.isdir(folder) else []


FX = PROJ + "/02_shots/sh025/02_fx/groom/publish"
# ---- a scene of no shot ----
page = Page()
page.shot_page(True)
C.add("an asset's scene belongs to no shot and says so", page.view.shown["rows"] == [] and
      "no shot" in page.view.shown["problem"] and page.view.shown["shots"] == ["sh025"], page.view.shown["problem"])

# ---- the shot's scene ----
hou.hipFile.clear(suppress_save_prompt=True)
hou.hipFile.save(PROJ + "/02_shots/sh025/sh025_groom_v001.hiplc")
page = Page()
page.shot_page(True)
v = page.view
C.add("the list: two to build, the old publish refused", v.states() == {
    "char_Helen": "not built", "char_Helen_inst02": "not built", "char_Old": "publish again"}, v.states())

page.shot_select(["char_Helen"], "char_Helen")
t = time.perf_counter()
page.shot_run(only_build=True)
C.add("Build only builds one and writes no cache", v.states()["char_Helen"] == "1 at rest" and not listing(FX),
      v.said, round(time.perf_counter() - t, 1))
C.add("the lock at rest is already named", len(v.sel["inspector"]["at_rest"]) == 1, v.sel["inspector"]["rows"])

page.shot_select(["char_Helen", "char_Helen_inst02", "char_Old"], "char_Helen")
C.add("built and not built in one selection", v.sel["primary"] == "Build 1, cache 2", v.sel["primary"], v.sel["summary"])
page.shot_run()
files = listing(FX)
C.add("the lock at rest of the new one waits for a second click, the one seen at Build does not", len(files) == 8 and
      all(f.startswith("v001/char_Helen/") for f in files) and "char_Helen_inst02 waits: " in v.said[0], v.said, files)
doomed = Path(FX + "/v001/char_Helen/publish_meta.json")
kept = doomed.read_bytes()
doomed.write_text(json.dumps({**json.loads(kept), "anim_version": "v001"}), encoding="utf-8")
page.shot_refresh(fresh=True)
C.add("a cache of an older anim says so", v.states()["char_Helen"] == "cache is older" and v.sel["primary"] == "Cache 2",
      v.states(), v.sel["primary"])
v.stop = "Caching char_Helen_inst02, frame 3"
page.shot_run()
C.add("Cancel in the second: the first's cache is whole, nothing of the second",
      v.said[:2] == ("Cached char_Helen v002. Cancelled, not done: char_Helen_inst02", "plain plain") and
      sorted(os.listdir(FX)) == ["v001", "v002"] and os.listdir(FX + "/v002") == ["char_Helen"] and
      len(listing(FX + "/v002")) == 8 and v.lines[-1][1] == "Caching char_Helen_inst02, frame 3 of 7",
      v.said, sorted(os.listdir(FX)))
C.add("the first is cached, its lock at rest named, its hair not called changed", v.states()["char_Helen"] == "1 at rest", v.states())
C.add("the time left was told", any("left" in side for _s, _t, side in v.lines), v.lines[-1])

# one of several fails
v.stop, real = "", work._check_hair


def fail(n, frame, strands):
    if "inst02" not in n.path() and frame == 5:
        raise RuntimeError("frame 5: made to fail")
    real(n, frame, strands)


work._check_hair = fail
page.shot_select(["char_Helen"], "char_Helen")
C.add("a row that needs nothing can be cached again", v.sel["primary"] == "Cache again", v.sel["summary"])
doomed = Path(FX + "/v002/char_Helen/publish_meta.json")
kept = doomed.read_bytes()
doomed.write_text(json.dumps({**json.loads(kept), "anim_version": "v001"}), encoding="utf-8")
page.shot_refresh(fresh=True)
page.shot_run()
work._check_hair = real
names = sorted({f.rsplit("/", 1)[0] for f in listing(FX)})
C.add("one fails: the other finishes, the failed one is named", names == ["v001/char_Helen", "v002/char_Helen",
                                                                          "v003/char_Helen_inst02"]
      and "char_Helen failed: " in v.said[0] and "Cached char_Helen_inst02 v003" in v.said[0], v.said, v.states())
doomed.write_bytes(kept)
page.shot_reread()
C.add("read again forgets the failure", v.states()["char_Helen"] == "1 at rest" and
      v.states()["char_Helen_inst02"] == "1 at rest", v.states())

# saved, opened again: the same state (the digest of the hair does not move by a load)
hip = hou.hipFile.path()
hou.hipFile.save()
hou.hipFile.load(hip, suppress_save_prompt=True, ignore_load_warnings=True)
ga.find_nodes()[0].type().definition()
page = Page()
page.shot_page(True)
v = page.view
C.add("opened again nothing reads as changed, the lock at rest is still named", v.states()["char_Helen"] == "1 at rest" and
      v.states()["char_Helen_inst02"] == "1 at rest", v.states())

# hair changed in the shot
mine = hou.node("/obj/char_Helen_groom/mono_grooming")
data = ga.read_data(mine)
data.locks[0].overrides["density"] = 40.0
ga.write_data(mine, data, "accept: changed in the shot")
page.shot_refresh(fresh=True)
C.add("hair changed in the shot is seen", v.states()["char_Helen"] == "hair changed", v.states())
hou.setFrame(6)
C.add("a frame change is not a hair change", work.node_state(mine)["hair"] == work.hair_digest(mine), hou.frame())
C.write(done=True)
