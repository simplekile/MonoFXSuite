"""Cache shot's files and checks (tools/fx/grooming/shot_files.py), no Houdini."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from tools.fx.anim_loader import logic as loader
from tools.fx.grooming import config, shot_files as sf


@pytest.fixture
def project(tmp_path):
    (tmp_path / "01_assets/_characters/char_A").mkdir(parents=True)
    anim = tmp_path / "02_shots/sh010/01_anim/publish/v002"
    anim.mkdir(parents=True)
    outputs = [{"file": "geo_char_A.usd", "type": "geo"}, {"file": "cam_sh010.usd", "type": "cam"},
               {"file": "geo_char_A_inst02.usd", "type": "geo", "asset": "char_A", "instance": 2}]
    for o in outputs:
        (anim / o["file"]).write_text("")
    (anim / "publish_meta.json").write_text(json.dumps({"fps": 24, "playback_range": [1, 3], "outputs": outputs}))
    return tmp_path


def _write(cache, frames):
    cache.open()
    for f in frames:
        Path(cache.frame_path(f)).write_text(str(f))


def _cache(project, instance="char_A", frames=(1, 2, 3)):
    cache = sf.StagedCache(str(project), "sh010", instance)
    _write(cache, frames)
    return cache.commit(frames, lambda v: {"version": v})


def test_instances_of_a_shot_without_the_camera(project):
    found = sf.shot_instances(str(project), "sh010")
    assert [(a.instance, a.asset, a.version) for a in found] == [("char_A", "char_A", "v002"),
                                                                 ("char_A_inst02", "char_A", "v002")]
    assert sf.timeline(found[0]) == (24.0, 1, 3)
    assert sf.anim_of_path(found[1].path) == found[1]
    assert sf.anim_of_path(str(project / "02_shots/sh010/01_anim/publish/v002/cam_sh010.usd")) is None
    assert sf.anim_of_path("D:/x/geo_char_A.usd") is None
    assert sf.shot_instances(str(project), "sh999") == []


def test_the_loader_reads_the_cache_of_its_own_instance(project):
    assert _cache(project)[0] == "v001"
    version, folder = _cache(project, "char_A_inst02")
    assert version == "v002" and folder.endswith("/02_fx/groom/publish/v002/char_A_inst02")
    inst = loader.Instance("char_A", "geo_char_A.usd", "geo", "char_A", 1, False)
    hit = loader.fx_match(project, "sh010", "groom", "v001", inst, 2)
    assert (hit.first, hit.last, hit.missing) == (1, 3, ()) and hit.pattern.endswith("sh010_groom.$F4.usd")
    assert loader.fx_match(project, "sh010", "groom", "v002", inst, 2).folder is None


def test_nothing_looks_finished_before_commit(project):
    cache = sf.StagedCache(str(project), "sh010", "char_A")
    _write(cache, [1, 2])
    publish = sf.publish_dir(str(project), "sh010")
    assert loader.list_versions(publish) == []
    with pytest.raises(RuntimeError, match="frame 3"):
        cache.commit([1, 2, 3], lambda v: {})
    assert loader.list_versions(publish) == []
    assert cache.abort() == ""
    assert not (project / "02_shots/sh010/02_fx").exists()


def test_abort_keeps_what_was_there(project):
    _version, folder = _cache(project)
    before = sorted(os.listdir(folder))
    cache = sf.StagedCache(str(project), "sh010", "char_A")
    _write(cache, [1])
    cache.abort()
    assert sorted(os.listdir(folder)) == before
    assert os.listdir(sf.publish_dir(str(project), "sh010")) == ["v001"]


def test_a_version_taken_meanwhile_is_not_written_into(project):
    mine = sf.StagedCache(str(project), "sh010", "char_A")
    _write(mine, [1])
    _cache(project, "char_A_inst02")
    version, folder = mine.commit([1], lambda v: {"version": v})
    assert version == "v002"
    assert json.loads((Path(folder) / "publish_meta.json").read_text())["version"] == "v002"


def test_the_rename_waits_for_a_sync_client(project, monkeypatch):
    real, calls = os.rename, []

    def busy(src, dst):
        calls.append(dst)
        if len(calls) < 3:
            raise PermissionError(13, "in use", str(src))
        real(src, dst)

    monkeypatch.setattr(sf.os, "rename", busy)
    monkeypatch.setattr(sf, "RENAME_WAIT_S", 0)
    assert _cache(project)[0] == "v001" and len(calls) == 3


def test_a_folder_that_stays_busy_leaves_no_version(project, monkeypatch):
    def busy(src, dst):
        raise PermissionError(13, "in use", str(src))

    monkeypatch.setattr(sf.os, "rename", busy)
    monkeypatch.setattr(sf, "RENAME_WAIT_S", 0)
    with pytest.raises(PermissionError):
        _cache(project)
    assert loader.list_versions(sf.publish_dir(str(project), "sh010")) == []


def _states(*rows):
    return [sf.FrameState(f, frozenset(m), s) for f, m, s in rows]


LOCKS = {1: "back_01", 2: "bang_01", 3: "bang_02"}


def test_judge_names_what_is_wrong():
    ok = sf.judge(_states((1, {1, 2, 3}, ""), (2, {1, 2, 3}, "")), LOCKS, (1, 2))
    assert ok.clean
    got = sf.judge(_states((1, {1, 2}, ""), (2, {1}, ""), (3, {1, 2}, "scalp broken")), LOCKS, (1, 2))
    assert got.at_rest == ["bang_02"] and not got.scalp and not got.blocked
    assert got.lines() == ["1 lock at rest: bang_02", "Frame 2: bang_01 back at rest",
                           "Frame 3: outside the anim (1-2)", "Frame 3: scalp broken"]


def test_judge_says_a_missing_scalp_once():
    got = sf.judge(_states((1, {1, 2, 3}, "no scalp"), (2, {1, 2, 3}, "no scalp")), LOCKS, None)
    assert got.lines() == ["no scalp"]


def test_judge_refuses_a_groom_that_stands_still():
    assert sf.judge(_states((1, (), "")), LOCKS, None).blocked
    assert sf.judge([], LOCKS, None).blocked and sf.judge(_states((1, {1}, "")), {}, None).blocked


def test_judge_names_hair_away_from_its_head():
    def at(frame, off):
        return sf.FrameState(frame, frozenset({1, 2, 3}), "", off)
    got = sf.judge([at(1, {1: 65430.0, 2: 65500.0, 3: 65410.0}), at(2, {1: 65430.0, 2: 1.0e3, 3: 900.0})], LOCKS, None)
    assert got.off == "the anim's hair is 655 m from the animated scalp: check the anim publish"
    assert got.off_by == "655 m" and not got.clean and got.lines()[0] == got.off and not got.blocked
    one = sf.judge([at(1, {}), at(2, {2: 12.3}), at(3, {})], LOCKS, None)
    assert one.off == f"{LOCKS[2]} is 12 cm from the animated scalp on frame 2: check the anim publish"
    assert sf.judge([at(1, {}), at(2, {})], LOCKS, None).clean
    past = sf.judge([at(1, {}), at(2, {1: 80.0})], LOCKS, (1, 1))       # the rig and the head may hold differently there
    assert not past.off and "outside the anim" in past.lines()[0]
    assert [sf.far_text(x) for x in (12.3, 250, 65432)] == ["12 cm", "2.5 m", "654 m"]


def test_frames_text():
    assert sf.frames_text([7, 5, 6, 12, 12]) == "5-7, 12" and sf.frames_text([]) == ""


def test_groom_versions_say_why_one_cannot_be_used(tmp_path):
    for version, record in (("v001", {}), ("v002", {sf.KIT_KEY: {}}), ("v003", None)):
        folder = tmp_path / "04_grooming/publish" / version / config.TOOL_DATA_DIR
        folder.mkdir(parents=True)
        if record is not None:
            (folder / "publish.json").write_text(json.dumps(record))
    (v1, why1), (v2, why2) = sf.groom_versions(tmp_path)
    assert (v1, v2, why2) == ("v001", "v002", "") and "publish the groom again" in why1


def test_match_mesh_by_topology_then_name():
    want = (8, "cube")
    assert sf.match_mesh(want, "Head", {"/Geo/Head_LOCDUP": want, "/Geo/Eye": want, "/Geo/Head": (9, "x")}) == \
        "/Geo/Head_LOCDUP"
    assert sf.match_mesh(want, "Head", {"/a/Skull": want, "/a/Eye": (3, "y")}) == "/a/Skull"
    assert sf.match_mesh(want, "Head", {"/a/L": want, "/a/R": want}) is None
    assert sf.match_mesh(want, "Head", {"/a/Head": (9, "x")}) is None
