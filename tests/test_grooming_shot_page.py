"""The Shot page (tools/fx/grooming/shot_page.py, ui_shot.py): what each character needs, and a run over several."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from tools.fx.grooming import shot_files as sf
from tools.fx.grooming import shot_page as sp
from test_grooming_controller import app, prefs  # noqa: F401
from test_grooming_effects_panel import _panel as _any_panel


# ---- a project on disk, and a scene that is only a dictionary ----
def _groom(root, asset, version, usable=True):
    folder = root / f"01_assets/_characters/{asset}/04_grooming/publish/{version}/_grooming"
    folder.mkdir(parents=True)
    (folder / "publish.json").write_text(json.dumps({"shot": {}} if usable else {"locks": 3}))


def _anim(root, version, names, shot="sh010"):
    folder = root / f"02_shots/{shot}/01_anim/publish/{version}"
    folder.mkdir(parents=True)
    outputs = []
    for name in names:
        out = {"file": f"geo_{name}.usd", "type": "geo"}
        if "_inst" in name:
            out.update(asset=name.split("_inst")[0], instance=int(name[-2:]))
        (folder / out["file"]).write_text("")
        outputs.append(out)
    (folder / "publish_meta.json").write_text(json.dumps({"fps": 24, "playback_range": [1, 4], "outputs": outputs}))


NAMES = ("char_A", "char_A_inst02", "char_B", "char_C", "char_D")


@pytest.fixture
def project(tmp_path):
    """char_A (two of it) and char_D can be used, char_B was published before shots, char_C has no groom."""
    for asset in ("char_A", "char_B", "char_C", "char_D"):
        (tmp_path / "01_assets/_characters" / asset).mkdir(parents=True)
    _groom(tmp_path, "char_A", "v001")
    _groom(tmp_path, "char_A", "v002")
    _groom(tmp_path, "char_B", "v001", usable=False)
    _groom(tmp_path, "char_D", "v001")
    _anim(tmp_path, "v001", NAMES)
    _anim(tmp_path, "v003", NAMES)
    return tmp_path


class Node:
    def __init__(self, path):
        self._path = path

    def path(self):
        return self._path


class Work:
    """`grooming_shot_work` without Houdini: nodes are entries, a cache writes real files through StagedCache."""

    class Cancelled(Exception):
        pass

    STOPPED = (Cancelled,)

    def __init__(self, root, shot="sh010"):
        self.root, self.file = root, f"{root.as_posix()}/02_shots/{shot}/02_fx/groom/work/x_v001.hip"
        self.nodes, self.calls, self.fail, self.rest = {}, [], {}, {}

    def scene_mark(self):
        return self.file, tuple(sorted(self.nodes))

    def scene_file(self):
        return self.file

    def scene_nodes(self):
        return {(a.root.lower(), a.shot.lower(), a.instance): self.node_state(s["node"]) for a, s in
                ((s["anim_file"], s) for s in self.nodes.values())}

    def node_state(self, node):
        s = self.nodes[node.path()]
        return {"path": node.path(), "root": s["anim_file"].root, "groom": s["groom"], "anim": s["anim"],
                "hair": s["hair"], "edited": s["hair"] != s["groom"], "locks": 5}

    off: dict = {}

    def bring_in(self, anim, groom="", set_timeline=True):
        self.calls.append(("bring_in", anim.instance, groom, set_timeline))
        if self.fail.get(anim.instance) == "build":
            return NS(ok=False, message="its scalp has another topology", node=None, notes=[])
        path = f"/obj/{anim.instance}_groom/mono_grooming"
        old = self.nodes.get(path)
        node = old["node"] if old else Node(path)
        hair = old["hair"] if old and old["groom"] == groom else groom
        self.nodes[path] = {"node": node, "anim_file": anim, "groom": groom, "anim": anim.version, "hair": hair}
        return NS(ok=True, message="", node=node, notes=[])

    def check_shot(self, node, first=None, last=None, progress=None):
        s = self.nodes[node.path()]
        frames = range(first, last + 1)
        for i, f in enumerate(frames):
            if progress and not progress(i, len(frames), f"Checking frame {f}"):
                raise self.Cancelled
        name = s["anim_file"].instance
        return sf.ShotCheck(at_rest=list(self.rest.get(name, [])), off=self.off.get(name, ""),
                            off_by="655 m" if name in self.off else "")

    def cache_shot(self, node, first=None, last=None, progress=None, check=None):
        s = self.nodes[node.path()]
        anim = s["anim_file"]
        self.calls.append(("cache", anim.instance, first, last))
        frames = list(range(first, last + 1))
        cache = sf.StagedCache(anim.root, anim.shot, anim.instance)
        try:
            cache.open()
            for i, f in enumerate(frames):
                if not progress(i, len(frames), f"Caching frame {f}"):
                    raise self.Cancelled
                if self.fail.get(anim.instance) == "cache" and i == 1:
                    raise RuntimeError("disk full")
                Path(cache.frame_path(f)).write_text("x")
            version, folder = cache.commit(frames, lambda v: sf.cache_meta(
                anim, v, 24, first, last, s["groom"], "", [], hair=s["hair"], seconds_per_frame=2.0))
        except self.Cancelled:
            cache.abort()
            return NS(ok=False, message="Cancelled", version="", folder="", cancelled=True)
        except RuntimeError as e:
            cache.abort()
            return NS(ok=False, message=str(e), version="", folder="", cancelled=False)
        return NS(ok=True, message="", version=version, folder=folder, cancelled=False)


class View:
    """What the page was told, and a Cancel at the line `stop` names."""

    def __init__(self):
        self.shown, self.sel, self.said, self.lines, self.stop, self.running, self.page = {}, {}, ("", ""), [], "", [], ""

    def background(self, work, done):
        done(work(), None)

    def show_shot(self, data):
        self.shown = data

    def show_shot_selection(self, data):
        self.sel = data

    def shot_message(self, text, kind=""):
        self.said = (text, kind)

    def shot_results(self, lines):
        self.results = lines
        self.said = (" | ".join(x["text"] for x in lines), " ".join(x["tone"] for x in lines))

    def next(self, name):
        return next(x["next"] for x in self.results if x["name"] == name)

    def shot_running(self, on):
        self.running.append(on)

    def shot_progress(self, share, text, side=""):
        assert 0 <= share <= 1
        self.lines.append((share, text, side))
        return not (self.stop and text.startswith(self.stop))

    def states(self):
        return {r["name"]: r["state"][0] for r in self.shown["rows"]}


class Controller(sp.ShotPageMixin):
    def __init__(self, work):
        self.view, self.adapter = View(), NS(shot_work=work)
        self.work = work

    def paint_off(self):
        pass

    tool_reset = paint_off

    def _node_at(self, path):
        return self.work.nodes[path]["node"] if path in self.work.nodes else None


@pytest.fixture
def page(project):
    c = Controller(Work(project))
    c.shot_page(True)
    return c


def caches(root):
    folder = root / "02_shots/sh010/02_fx/groom/publish"
    return sorted(p.parent.relative_to(folder).as_posix() for p in folder.rglob("publish_meta.json")) \
        if folder.is_dir() else []


# ---- the list ----
def test_every_character_with_a_groom_has_a_row_the_clone_its_own(page):
    assert page.view.states() == {"char_A": "not built", "char_A_inst02": "not built", "char_B": "publish again",
                                  "char_D": "not built"}
    assert page.view.shown["without"] == ["char_C"] and page.view.shown["anim"] == "v003"
    assert page.view.shown["selected"] == ["char_A", "char_A_inst02", "char_D"]      # what needs work
    assert page.view.sel["primary"] == "Build and cache 3" and page.view.sel["frames"] == (1, 4)
    assert page.view.sel["only"] == "Build only"


def test_hair_away_from_its_head_holds_the_row_even_when_it_was_seen_at_build(page, project):
    line = "the anim's hair is 655 m from the animated scalp: check the anim publish"
    page.work.off = {"char_A": line}
    page.shot_select(["char_A"])
    page.shot_run(only_build=True)
    assert page.view.states()["char_A"] == "hair off head"
    page.shot_run()
    assert caches(project) == [] and page.view.states()["char_A"] == "have a look"
    info = page.view.sel["inspector"]
    assert ("Scalp", "655 m from the hair", "warn") in info["rows"] and line in info["notes"]
    page.shot_run()         # the artist's own second click
    assert caches(project) == ["v001/char_A"]


def test_a_run_builds_and_caches_then_everything_is_up_to_date(page, project):
    page.shot_run()
    assert caches(project) == ["v001/char_A", "v002/char_A_inst02", "v003/char_D"]
    assert page.view.states() == {"char_A": "up to date", "char_A_inst02": "up to date", "char_B": "publish again",
                                  "char_D": "up to date"}
    assert page.view.said == ("Cached char_A v001, char_A_inst02 v002, char_D v003", "plain")
    assert page.view.running == [True, False] and not page.shot_busy
    shares = [s for s, _t, _side in page.view.lines]
    assert shares == sorted(shares)
    assert any(t == "Caching char_A_inst02, frame 3 of 4" for _s, t, _side in page.view.lines)
    assert any(side.startswith("2 of 3, ") and side.endswith(" left") for _s, _t, side in page.view.lines)
    assert [c[3] for c in page.work.calls if c[0] == "bring_in"] == [True, False, False]     # the timeline is set once
    assert page.view.sel["primary"] == "Cache again"


def test_not_built_and_not_cached_in_one_selection(page, project):
    page.shot_select(["char_A"], "char_A")
    page.shot_run(only_build=True)
    assert page.view.states()["char_A"] == "not cached" and caches(project) == []
    page.shot_select(["char_A", "char_D"], "char_D")
    assert page.view.sel["primary"] == "Build 1, cache 2" and page.view.sel["summary"].startswith("1 to build, 2 to cache")
    page.work.calls.clear()
    page.shot_run()
    assert [c[:2] for c in page.work.calls] == [("cache", "char_A"), ("bring_in", "char_D"), ("cache", "char_D")]
    assert caches(project) == ["v001/char_A", "v002/char_D"]


def test_a_groom_published_before_shots_is_refused(page):
    page.shot_select(["char_B"], "char_B")
    assert not page.view.sel["can_run"]
    assert "publish the groom again" in page.view.sel["summary"]
    page.shot_run()
    assert page.work.calls == []
    page.shot_select(["char_B", "char_D"], "char_B")        # beside one that can: the other is done
    assert page.view.sel["primary"] == "Build and cache 1"


@pytest.mark.parametrize("where, why", [("build", "another topology"), ("cache", "disk full")])
def test_one_fails_the_others_finish_and_it_is_named(page, project, where, why):
    page.work.fail["char_A_inst02"] = where
    page.shot_run()
    assert caches(project) == ["v001/char_A", "v002/char_D"]
    text, tone = page.view.said
    failed, done = text.split(" | ")        # two lines: only the failure is in the failure's colour
    assert failed.startswith("char_A_inst02 failed: ") and why in failed and tone == "error plain"
    assert done == "Cached char_A v001, char_D v002"
    button = page.view.sel["primary"]
    assert page.view.next("char_A_inst02") == f'"{button}" tries char_A_inst02 again'
    page.shot_select(["char_D"], "char_D")          # the button no longer holds it
    assert page.view.next("char_A_inst02") == "Select char_A_inst02 to try it again"
    page.shot_select(["char_A_inst02", "char_D"], "char_D")
    assert page.view.states()["char_A_inst02"] == "failed" and page.view.states()["char_D"] == "up to date"
    page.work.fail.clear()
    page.shot_run()                                         # only that one is left, and it can be done again
    assert page.view.states()["char_A_inst02"] == "up to date" and len(caches(project)) == 3


def test_an_error_nobody_expected_stops_only_its_own_row(page, project):
    real = page.work.cache_shot

    def broken(node, *a):
        if "inst02" in node.path():
            raise ValueError("bad attribute")
        return real(node, *a)

    page.work.cache_shot = broken
    page.shot_run()
    assert caches(project) == ["v001/char_A", "v002/char_D"]
    assert "char_A_inst02 failed: bad attribute" in page.view.said[0] and not page.shot_busy


@pytest.mark.parametrize("stop", ["Caching char_A_inst02, frame 3", "Checking char_A_inst02", "Building char_A_inst02"])
def test_cancel_in_the_second_keeps_the_first_and_leaves_nothing_of_the_second(page, project, stop):
    page.view.stop = stop
    page.shot_run()
    assert caches(project) == ["v001/char_A"]
    left = project / "02_shots/sh010/02_fx/groom/publish"
    assert sorted(p.name for p in left.iterdir()) == ["v001"]
    assert page.view.said == ("Cached char_A v001 | Cancelled, not done: char_A_inst02, char_D", "plain plain")
    assert page.view.states()["char_A"] == "up to date" and not page.shot_busy


def test_locks_at_rest_wait_for_a_second_click(page, project):
    page.work.rest["char_A"] = ["hair_01"]
    page.shot_run()
    assert caches(project) == ["v001/char_A_inst02", "v002/char_D"]
    assert "char_A waits: " in page.view.said[0] and "hair_01" in page.view.said[0]
    assert page.view.states()["char_A"] == "have a look"
    page.shot_select(["char_A"], "char_A")
    assert page.view.sel["primary"] == "Cache anyway" and page.view.sel["armed"]
    assert page.view.sel["inspector"]["at_rest"] == ["hair_01"]
    assert page.view.next("char_A") == '"Cache anyway" caches char_A as it is'
    page.shot_run()
    assert "v003/char_A" in caches(project) and page.view.states()["char_A"] == "1 at rest"
    assert [r["mark"] for r in page.view.shown["rows"]] == [True, False, False, False]


def test_one_failed_one_waits_one_done_each_on_its_own_line(page, project):
    page.work.fail["char_A"], page.work.rest["char_D"] = "cache", ["hair_01", "hair_02"]
    page.shot_run()
    assert [x["tone"] for x in page.view.results] == ["error", "warn", "plain"]
    assert page.view.sel["primary"] == "Cache 2"        # it holds both, and each line says so
    assert page.view.next("char_A") == '"Cache 2" tries char_A again, along with char_D'
    assert page.view.next("char_D") == '"Cache 2" caches char_D as it is, along with char_A'
    page.shot_select(["char_D"], "char_D")
    assert page.view.next("char_D") == '"Cache anyway" caches char_D as it is'
    assert page.view.next("char_A") == "Select char_A to try it again"
    page.shot_reread()
    assert page.view.said == ("", "")


def test_up_to_date_is_said_only_with_nothing_to_look_at(page, project):
    page.work.rest["char_A"] = ["hair_01", "hair_02"]
    page.shot_select(["char_A"], "char_A")
    page.shot_run(only_build=True)
    row = page.view.shown["rows"][0]
    info = page.view.sel["inspector"]
    assert info["notes"] == ["2 locks at rest: hair_01, hair_02"] and "at rest" not in info["help"]     # said once
    assert row["state"] == ("2 at rest", "warn") and row["mark"] and "nothing is cached" in row["help"]
    page.shot_run()
    page.shot_run()
    for row in page.view.shown["rows"]:
        assert not (row["mark"] and row["state"][0] == "up to date")


def test_what_a_cache_was_made_with_is_still_said_in_another_session(page, project):
    real = page.work.cache_shot

    def noted(node, *a):
        out = real(node, *a)
        meta = Path(out.folder) / sf.META_NAME
        meta.write_text(json.dumps({**json.loads(meta.read_text()), "notes": ["2 locks at rest: a, b"]}))
        return out
    page.work.cache_shot = noted
    page.shot_select(["char_A"], "char_A")
    page.shot_run()
    page._shot_mem["check"].clear()
    page.shot_refresh()
    assert page.view.states()["char_A"] == "2 at rest"


def test_locks_at_rest_seen_at_build_are_not_asked_again(page, project):
    page.work.rest["char_A"] = ["hair_01"]
    page.shot_select(["char_A"], "char_A")
    page.shot_run(only_build=True)
    rows = dict((a, b) for a, b, _c in page.view.sel["inspector"]["rows"])
    assert rows["Locks"] == "4 of 5 follow the anim"
    page.shot_run()
    assert caches(project) == ["v001/char_A"]


def test_fixing_the_hair_takes_the_question_away(page):
    page.work.rest["char_A"] = ["hair_01"]
    page.shot_run()
    page.work.nodes["/obj/char_A_groom/mono_grooming"]["hair"] = "fixed"
    page.shot_refresh()
    assert page.view.states()["char_A"] == "not cached"


# ---- newer publishes ----
def test_a_newer_groom_and_anim_are_named_and_updated(page, project):
    page.shot_run()
    _groom(project, "char_D", "v002")
    page.shot_refresh(fresh=True)
    assert page.view.states()["char_D"] == "groom is newer" and page.view.shown["selected"] == ["char_D"]
    assert page.view.sel["primary"] == "Update and cache 1"
    _anim(project, "v004", NAMES)
    page.shot_refresh(fresh=True)
    assert page.view.states() == {"char_A": "anim is newer", "char_A_inst02": "anim is newer",
                                  "char_B": "publish again", "char_D": "both are newer"}
    page.shot_run()
    assert set(page.view.states().values()) == {"up to date", "publish again"}


def test_hair_changed_in_the_shot_is_not_replaced_without_asking(page, project):
    page.shot_run()
    d = page.work.nodes["/obj/char_D_groom/mono_grooming"]
    d["hair"] = "mine"
    page.shot_refresh(fresh=True)
    assert page.view.states()["char_D"] == "hair changed"           # since its cache
    _groom(project, "char_D", "v002")
    page.shot_refresh(fresh=True)
    page.work.calls.clear()
    page.shot_run()
    assert page.work.calls == [] and "groom v002 replaces it" in page.view.said[0]
    assert page.view.sel["primary"] == "Go on anyway"
    page.shot_run()
    assert d is not None and page.work.nodes["/obj/char_D_groom/mono_grooming"]["hair"] == "v002"


def test_a_cache_without_a_node_here_is_still_up_to_date(page, project):
    page.shot_run()
    page.work.nodes.clear()                                 # another scene of the same shot
    page.shot_refresh(fresh=True)
    assert page.view.states()["char_A"] == "up to date"
    _groom(project, "char_A", "v003")
    page.shot_refresh(fresh=True)
    assert page.view.states()["char_A"] == "not built"


# ---- frames, shots, scenes ----
def test_own_frames(page, project):
    assert not page.shot_set_frames("4", "2") and page.view.said[1] == "error"
    assert not page.shot_set_frames("a", "2")
    assert page.shot_set_frames("2", "3") and page.view.sel["frames"] == (2, 3)
    page.shot_select(["char_A"], "char_A")
    page.shot_run()
    assert ("cache", "char_A", 2, 3) in page.work.calls
    assert page.view.states()["char_A"] == "some frames"
    assert page.shot_set_frames("", "") and page.view.sel["frames"] == (1, 4)


def test_a_scene_of_no_shot(project):
    work = Work(project)
    work.file = f"{project.as_posix()}/01_assets/_characters/char_A/04_grooming/work/char_A_grooming_v001.hip"
    c = Controller(work)
    c.shot_page(True)
    assert c.view.shown["shot"] == "" and c.view.shown["shots"] == ["sh010"] and "no shot" in c.view.shown["problem"]
    assert not c.view.sel["can_run"]
    c.shot_run()
    c.shot_pick("sh010")
    assert len(c.view.shown["rows"]) == 4
    work.file = ""                                          # never saved, outside every project
    other = Controller(work)
    other.shot_page(True)
    assert "not in a project" in other.view.shown["problem"] and other.view.shown["rows"] == []


def test_a_shot_without_anim(project):
    (project / "02_shots/sh020").mkdir()
    c = Controller(Work(project, "sh020"))
    c.shot_page(True)
    assert c.view.shown["problem"] == "sh020 has no anim publish yet"


def test_an_older_read_never_shows_over_a_newer_one(page):
    late = []
    page.view.background = lambda work, done: late.append((work, done))
    page.shot_refresh()
    page.shot_refresh()
    page.view.shown = "untouched"
    work, done = late[0]
    done(work(), None)
    assert page.view.shown == "untouched"


def test_time_words():
    assert [sp.time_words(s) for s in (10, 70, 240, 4000, 7200)] == [
        "under a minute", "about 1 min", "about 4 min", "about 1 h 5 min", "about 2 h"]


# ---- the panel ----
@pytest.fixture
def panel(app, prefs, project):     # noqa: F811
    def make(width=1100):
        adapter, ui, c = _any_panel(app, width)
        adapter.shot_work = Work(project)
        ui.background = lambda work, done: done(work(), None)
        ui._page_cells["shot"].click()
        app.processEvents()
        return adapter, ui, c
    return make


def _told(page):
    """The result's lines as the artist reads them."""
    from PySide6.QtWidgets import QLabel
    return [w.text().replace("\u200b", "") for w in page.results.findChildren(QLabel) if w.text()]


def test_many_failures_do_not_push_the_page_away(panel, app):     # noqa: F811
    _a, ui, _c = panel(400)
    lines = [{"tone": "error", "icon": "triangle-alert", "name": f"c{i}", "text": f"c{i} failed: x", "next": ""}
             for i in range(9)]
    ui.shot_results(lines)
    assert _told(ui._shot_page) == ["c0 failed: x", "c1 failed: x", "c2 failed: x", "6 more need a look: see the list"]
    ui.shot_message("Frames are whole numbers", "error")
    assert not ui._shot_page.results.isVisible()


def test_the_pages_switch_and_the_groom_is_as_it_was(panel, app):      # noqa: F811
    _a, ui, c = panel()
    assert ui._shot_page.isVisible() and not ui._groom_page.isVisible() and c.shot_on
    assert ui._shot_chip.text() == "sh010" and ui._shot_page.list.count() == 4
    before = c.selection
    ui._fire("isolate")                                     # a Groom shortcut does nothing to a groom not shown
    assert c.selection == before
    ui._page_cells["groom"].click()
    assert ui._groom_page.isVisible() and not c.shot_on and not ui._shot_chip.isVisible()


@pytest.mark.parametrize("width", [360, 400, 760, 1100])
def test_nothing_is_wider_than_the_panel(panel, app, width):   # noqa: F811
    from PySide6.QtGui import QFontDatabase
    _a, ui, _c = panel(width)
    real_fonts = bool(QFontDatabase.families())     # without any, Qt's stand-in is twice as wide
    for w in (ui._shot_page.primary, ui._shot_page.last, ui._shot_page.only, ui._shot_chip):
        right = w.mapTo(ui, w.rect().bottomRight()).x()
        assert w.isVisible() and right <= ui.width(), w.objectName()
        assert not real_fonts or w.width() >= w.minimumSizeHint().width(), f"{w.objectName()} is cut"
    for w in (ui._shot_page.primary, ui._shot_page.frames):
        assert not real_fonts or w.width() >= w.sizeHint().width()


def test_cancel_works_while_it_runs_and_nothing_else_does(panel, app):     # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    adapter, ui, c = panel()
    page, tried = ui._shot_page, []
    real = page._pump

    def pump():
        if page.run_text.text().startswith("Caching char_A_inst02, frame 2") and not tried:
            assert page.cancel.isVisible() and not page.primary.isVisible()
            QTest.mouseClick(ui._page_cells["groom"], Qt.MouseButton.LeftButton)
            tried.append(ui._page if hasattr(ui, "_page") else "")
            QTest.mouseClick(page.cancel, Qt.MouseButton.LeftButton)
        real()

    page._pump = pump
    page.primary.click()
    assert tried == ["shot"]
    assert _told(page) == ["Cached char_A v001", "Cancelled, not done: char_A_inst02, char_D"]
    assert page.primary.isVisible() and not page.cancel.isVisible() and page._guard is None
    QTest.mouseClick(ui._page_cells["groom"], Qt.MouseButton.LeftButton)     # the guard is gone
    assert ui._page == "groom"


def test_esc_cancels(panel, app):      # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    _a, ui, _c = panel()
    page, real = ui._shot_page, ui._shot_page._pump

    def pump():
        if page.run_text.text().startswith("Caching char_A,"):
            QTest.keyClick(ui, Qt.Key.Key_Escape)
        real()

    page._pump = pump
    page.primary.click()
    assert _told(page)[0].startswith("Cancelled, not done: char_A")


def test_show_them_in_groom_selects_the_locks_at_rest(panel, app):     # noqa: F811
    adapter, ui, c = panel()
    locks = c.data().locks
    work = adapter.shot_work
    adapter.find_nodes = lambda: [adapter.node] + [s["node"] for s in work.nodes.values()]
    work.rest["char_A"] = [locks[1].name, locks[2].name]
    ui._shot_page.primary.click()
    c.shot_select(["char_A"], "char_A")
    button = ui._shot_page.open_btn
    assert button.text().strip() == "Show them in Groom" and button.isVisible()
    button.click()
    assert ui._groom_page.isVisible() and c.node.path() == "/obj/char_A_groom/mono_grooming"
    assert c.selection == ("locks", (locks[1].id, locks[2].id))


def test_a_state_reads_on_every_row_colour():
    from tools.fx.grooming import ui_shot
    for back in ("#17171b", "#273352", "#755300", "#8a6200"):
        for key in ("ok", "new", "warn", "error", "plain"):
            a, b = sorted((ui_shot._light(ui_shot.readable(ui_shot.tone(key), back)), ui_shot._light(back)))
            assert (b + 0.05) / (a + 0.05) >= 4.5, (key, back)


def test_every_control_has_words(panel):
    from PySide6.QtWidgets import QAbstractButton
    _a, ui, _c = panel()
    for b in ui._shot_page.findChildren(QAbstractButton) + [ui._shot_chip, ui._shot_again]:
        assert b.text().strip() or b.accessibleName(), b.objectName()
        assert b.toolTip(), b.text()


@pytest.mark.skipif(not os.path.isdir(r"C:\Windows\Fonts") or "QT_QPA_FONTDIR" in os.environ, reason="no fonts to add")
def test_nothing_is_cut_with_real_fonts():
    """In a process of its own: the fonts are read once, for every test of a run (others are written without)."""
    ran = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", __file__, "-k",
                          "test_nothing_is_wider_than_the_panel"], capture_output=True, text=True,
                         env={**os.environ, "QT_QPA_FONTDIR": r"C:\Windows\Fonts"}, timeout=120)
    assert ran.returncode == 0 and "4 passed" in ran.stdout, ran.stdout[-2000:]


def test_show_them_in_groom_selects_the_locks_at_rest_and_frames_them(page):
    page.work.rest = {"char_A": ["hair_02"]}
    page.shot_select(["char_A"])
    page.shot_run(only_build=True)
    told = []
    page.adapter.frame_locks = lambda node, ids: told.append(("frame", node, ids))
    page._run = lambda what, fn: fn()
    page._current_path = lambda: ""
    page._switch_to = lambda node, why="": setattr(page, "node", node)
    page._select = lambda node: None
    page.select_locks = lambda ids: told.append(("select", ids))
    page.selection = ("locks", [2])
    page.view.set_page = page.view.set_selection = page.view.set_message = lambda *a, **k: None
    page.data = lambda: NS(locks=[NS(id=1, name="hair_01"), NS(id=2, name="hair_02")])
    assert page.shot_open()
    assert told == [("select", [2]), ("frame", page.node, [2])]
    page.work.rest = {}
    page.shot_run()
    told.clear()
    assert page.shot_open() and told == [("frame", page.node, None)]      # nothing to show: the whole groom


def test_rest_anim_says_what_a_run_or_an_undo_left_on_the_node(panel, app):      # noqa: F811
    adapter, ui, c = panel()
    c.set_node(adapter.node)
    wired = [True, False]                                   # the saved shot opened again: wired, at rest
    adapter.deform_state = lambda node: tuple(wired)
    ui._page_cells["groom"].click()
    assert ui._rest_anim["rest"].isChecked() and ui._rest_anim["anim"].isEnabled()
    ui._page_cells["shot"].click()
    wired[1] = True                                         # Build and cache turned Shot deform on
    ui._page_cells["groom"].click()
    assert ui._rest_anim["anim"].isChecked() and ui._deform == (True, True)
    wired[1] = False                                        # undone while the page is shown
    c.poll()
    assert ui._rest_anim["rest"].isChecked() and ui._deform == (True, False)


def test_on_a_shots_node_the_primary_goes_to_the_shot_page(panel, app, project):      # noqa: F811
    adapter, ui, c = panel()
    asset, other = adapter.node, Node("/obj/char_D_groom/mono_grooming")
    holds = {id(other): {"root": project.as_posix(), "shot": "sh010", "instance": "char_D"}}
    adapter.shot_of = lambda node: holds.get(id(node), {})
    ui._page_cells["groom"].click()

    def shown():
        return [b.text().strip().split()[0] for b in (ui._publish_btn, ui._in_shot_btn) if b.isVisible()]
    c.set_node(asset)
    assert shown() == ["Publish"] and ui._version_edit.isVisible()
    c.set_node(other)
    assert shown() == ["Open"] and not ui._version_edit.isVisible() and not ui._last_pub.isVisible()
    ui.resize(760, 700)
    app.processEvents()
    ui.set_last_published("v003")
    assert shown() == ["Open"] and not ui._last_pub.isVisible()
    c.set_node(asset)                                       # at once, both ways
    assert shown() == ["Publish"] and ui._version_edit.isVisible()
    c.set_node(other)
    ui._in_shot_btn.click()
    assert ui._shot_page.isVisible() and c._shot_names == ("char_D",) and c._shot_current == "char_D"
    assert [i.row() for i in ui._shot_page.list.selectedIndexes()] == [
        next(k for k, r in enumerate(ui._shot_page.rows) if r["name"] == "char_D")]
    # its anim is gone from the newest publish: said, the list as usual
    ui._page_cells["groom"].click()
    holds[id(other)]["instance"] = "char_Z"
    ui._in_shot_btn.click()
    assert "char_Z is not in sh010" in ui._shot_page.message.toolTip() + ui._shot_page.message.text()
    # the node became a shot's while it was open
    ui._page_cells["groom"].click()
    c.set_node(asset)
    holds[id(asset)] = {"root": project.as_posix(), "shot": "sh010", "instance": "char_A"}
    c.poll()
    assert shown() == ["Open"]


def test_the_bones_question_of_the_node_before_goes_with_it(panel, app):      # noqa: F811
    _a, ui, _c = panel()
    ui._page_cells["groom"].click()
    ui.show_bones_review({"title": "Bones"})
    ui.set_shot_node("char_A", "sh010")
    ui.show_bones_review(None)
    assert not ui._publish_btn.isVisible() and not ui._version_edit.isVisible() and ui._in_shot_btn.isVisible()


def test_a_selected_row_is_the_tools_blue_on_dark_and_light_panes(panel, app, monkeypatch):      # noqa: F811
    from tools.fx.grooming import ui as U, ui_shot
    panel()
    for pane, text in (("#2f2f2f", "#dddddd"), ("#17171b", "#ededf0"), ("#e6e8ee", "#131a31")):
        monkeypatch.setattr(U, "PANE", pane)
        monkeypatch.setattr(U, "TEXT_PRIMARY", text)
        for hover in (False, True):
            back = ui_shot.selected_back(hover)
            r, g, b = (int(back[i:i + 2], 16) for i in (1, 3, 5))
            assert b > r and back != pane
            for key in ("ok", "new", "warn", "error"):
                a, z = sorted((ui_shot._light(ui_shot.readable(ui_shot.tone(key), back)), ui_shot._light(back)))
                assert (z + 0.05) / (a + 0.05) >= 4.5, (pane, key)
                if pane == "#2f2f2f":       # each state keeps its colour
                    assert ui_shot.readable(ui_shot.tone(key), back) == ui_shot.tone(key)
