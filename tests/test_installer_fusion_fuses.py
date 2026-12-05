"""The Setup installs the MonoFX Fuses into Fusion Studio's user Fuses folder."""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ISS = os.path.join(ROOT, "build", "installer", "MonoFXSuite.iss")
FUSES = os.path.join(ROOT, "apps", "fusion", "Fuses")


def _iss() -> str:
    with open(ISS, encoding="utf-8-sig") as fh:
        return fh.read()


def test_fusion_task_only_where_fusion_is():
    iss = _iss()
    task = re.search(r'^Name: "fusionfuses";[^\n]*$', iss, re.M)
    assert task, "no fusionfuses task"
    assert "Check: IsFusionPresent" in task.group(0)
    assert "function IsFusionPresent: Boolean;" in iss


def test_every_fuse_goes_to_fusion_user_fuses():
    iss = _iss()
    line = ('Source: "..\\..\\apps\\fusion\\Fuses\\*.fuse"; '
            'DestDir: "{userappdata}\\Blackmagic Design\\Fusion\\Fuses"; '
            'Flags: ignoreversion; Tasks: fusionfuses')
    assert line in iss
    assert sorted(f for f in os.listdir(FUSES) if f.endswith(".fuse")) == [
        "MonoFX_DOF.fuse", "MonoFX_MotionBlur.fuse"]
