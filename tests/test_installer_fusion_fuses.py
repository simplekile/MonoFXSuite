"""The Setup installs the MonoFX Fuses into Fusion Studio's user Fuses folder."""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ISS = os.path.join(ROOT, "build", "installer", "MonoFXSuite.iss")
FUSES = os.path.join(ROOT, "apps", "fusion", "Fuses")


def _iss() -> str:
    with open(ISS, encoding="utf-8-sig") as fh:
        return fh.read()


def test_fusion_component_only_where_fusion_is():
    iss = _iss()
    comp = re.search(r'^Name: "fusion";[^\n]*$', iss, re.M)
    assert comp, "no fusion component"
    assert "Check: IsFusionPresent" in comp.group(0)
    assert "function IsFusionPresent: Boolean;" in iss


def test_every_fuse_goes_to_fusion_user_fuses():
    iss = _iss()
    line = ('Source: "..\\..\\apps\\fusion\\Fuses\\*.fuse"; '
            'DestDir: "{userappdata}\\Blackmagic Design\\Fusion\\Fuses"; '
            'Flags: ignoreversion; Components: fusion')
    assert line in iss
    assert sorted(f for f in os.listdir(FUSES) if f.endswith(".fuse")) == [
        "MonoFX_DOF.fuse", "MonoFX_MotionBlur.fuse"]
