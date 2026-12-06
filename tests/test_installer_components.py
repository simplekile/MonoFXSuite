"""The Setup lets the artist pick Houdini, Blender and Fusion (build/installer/MonoFXSuite.iss)."""
from __future__ import annotations

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ISS = os.path.join(ROOT, "build", "installer", "MonoFXSuite.iss")


def _iss() -> str:
    with open(ISS, encoding="utf-8-sig") as fh:
        return fh.read()


def _section(iss: str, name: str) -> list[str]:
    m = re.search(r"^\[" + name + r"\]\s*$(.*?)(?=^\[|\Z)", iss, re.M | re.S)
    assert m, name
    return [ln for ln in m.group(1).splitlines() if ln.strip() and not ln.lstrip().startswith(";")]


def test_three_components_all_in_full() -> None:
    comps = _section(_iss(), "Components")
    names = [re.search(r'Name: "(\w+)"', ln).group(1) for ln in comps]
    assert names == ["houdini", "blender", "fusion"]
    for ln in comps:
        assert "Types: full custom" in ln
    assert comps[2].endswith("Check: IsFusionPresent")     # Fusion only listed where Fusion is


def test_no_blender_task_left() -> None:
    iss = _iss()
    assert "[Tasks]" not in iss
    assert "blenderaddon" not in iss
    assert "WizardIsComponentSelected('blender')" in iss


def test_every_file_belongs_to_its_component() -> None:
    files = _section(_iss(), "Files")
    for ln in files:
        src = re.search(r'Source: "([^"]+)"', ln).group(1)
        if "monofx_pipeline_blender\\monofx_pipeline_blender" in src:
            assert ln.endswith("Components: blender")
            assert 'DestDir: "{tmp}' in ln          # not staged in the Houdini folder
        elif src.startswith("..\\..\\apps\\fusion"):
            assert ln.endswith("Components: fusion")
            assert 'DestDir: "{userappdata}\\Blackmagic Design\\Fusion\\Fuses"' in ln
        elif src == "..\\..\\VERSION":
            assert "Components:" not in ln             # version stamps go with any pick
        else:
            assert ln.endswith("Components: houdini"), ln


def test_fusion_stays_out_of_the_houdini_folder() -> None:
    apps = next(ln for ln in _section(_iss(), "Files") if ln.startswith('Source: "..\\..\\apps\\*"'))
    assert "fusion,fusion\\*" in apps and "blender,blender\\*" in apps
    assert os.path.isfile(os.path.join(ROOT, "apps", "fusion", "Fuses", "MonoFX_DOF.fuse"))


def test_houdini_page_only_when_houdini_is_picked() -> None:
    iss = _iss()
    assert "CreateCustomPage(wpSelectComponents, 'Houdini version'" in iss
    assert "(PageID = HoudiniVersionPageID) and not WizardIsComponentSelected('houdini')" in iss
