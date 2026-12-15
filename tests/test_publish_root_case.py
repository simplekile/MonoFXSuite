"""One asset keeps one spelling of its geometry root: /geo for new ones, /Geo for those published before."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from tools.fx.anim_loader import config, logic

_MOD = Path(__file__).resolve().parents[1] / "tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/publish_root_case.py"
_spec = importlib.util.spec_from_file_location("publish_root_case", _MOD)
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)


@pytest.fixture
def published(tmp_path, monkeypatch):
    """Writes versions as text files whose words are the root prims (no pxr needed)."""
    monkeypatch.setattr(rc, "top_prims", lambda f: f.read_text().split())

    def write(task: str, version: str, tops: str, name: str = "a.usd") -> Path:
        root = tmp_path / task / "publish"
        (root / version).mkdir(parents=True, exist_ok=True)
        (root / version / name).write_text(tops)
        return root

    return write


def test_asset_dir():
    p = Path("D:/p/01_assets/_characters/char_A/02_rigging/02_build_rig/publish/v001/r.blend")
    assert rc.asset_dir(p) == Path("D:/p/01_assets/_characters/char_A")
    assert rc.asset_dir("D:/p/02_shots/sh010/a.blend") is None
    assert rc.asset_dir("D:/p/01_assets/_characters/char_A") is None


def test_case_must_follow_the_newest_publish(published):
    root = published("03_uv", "v001", "Geo _materials")
    assert "'Geo'" in rc.conflict(["geo"], [root])
    assert rc.conflict(["Geo"], [root]) == ""
    published("03_uv", "v010", "geo _materials")  # v010 after v009, not before v2
    assert rc.conflict(["geo"], [root]) == ""


def test_another_name_or_no_publish_is_no_conflict(published, tmp_path):
    root = published("03_uv", "v001", "Geo_Whale")
    assert rc.conflict(["geo"], [root, tmp_path / "none"]) == ""


def test_the_version_written_again_is_not_compared(published):
    root = published("03_uv", "v001", "Geo")
    assert rc.conflict(["geo"], [root], skip="v001", skip_root=root) == ""
    assert rc.conflict(["geo"], [root], skip="v001", skip_root=Path("other"))


def test_the_uv_publish_decides_before_the_own_task(published):
    uv, own = published("03_uv", "v001", "Geo"), published("02_retopo", "v001", "geo")
    assert rc.conflict(["Geo"], [uv, own]) == ""


@pytest.mark.parametrize("driver", ["Geo/Groom_grp/HairDriver_grp", "geo/groom_grp/HairDriver_grp"])
def test_the_loader_hides_the_hair_driver_in_both_spellings(driver):
    prims = [driver, driver + "/Geo_Hair", driver.split("/")[0], driver.rsplit("/", 1)[0] + "/HairProxy_grp"]
    assert logic.hide_targets(config.HIDE_DRIVER, prims) == [driver]
