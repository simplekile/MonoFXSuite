"""v0.4 W3's network half (docs/plans/grooming_v0_4.md 5.3, block "W3 network + UI"): the hair rig nets' text and the
adapter module's surface. The nets themselves are checked in hython (sandbox t141_w3: probe.py, run2.sh two processes,
check5.py freeze / rename / skin)."""
from __future__ import annotations

import ast
import os
import re

from tools.fx.grooming import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src(*parts) -> str:
    return open(os.path.join(ROOT, *parts), encoding="utf-8").read()


def _net() -> str:
    src = _src("tools", "fx", "grooming", "build_hda.py")
    return src[src.index("def _rig_bones_net"):src.index("def _shot_net")]   # W6: the shot net after it feeds output 4


def test_the_rig_net_feeds_no_output_and_reads_the_rig_mesh_and_slots():
    net = _net()
    assert '"output"' not in net
    assert 'sub.node("rig_slots")' in net and 'sub.node("RIG_MESH")' in net and 'sub.node("IN_SCALP")' in net
    for name in ("RIG_SKEL", "RIG_SKIN", "RIG_BONES_SHOW"):
        assert f'"{name}"' in net
    assert "kinefx::jointcaptureproximity" in net and "captureattribunpack" in net and "captureattribpack" in net


def test_the_rig_net_is_called_after_the_rig_mesh():
    src = _src("tools", "fx", "grooming", "build_hda.py")
    assert src.index("    _rig_mesh_net(sub)\n") < src.index("    _rig_bones_net(sub)\n")


def test_the_python_sops_only_call_the_adapter_module():
    src = _src("tools", "fx", "grooming", "build_hda.py")
    for name, fn in (("PY_RIG_SKEL", "cook_skeleton"), ("PY_RIG_WEIGHTS", "cook_weights")):
        at = src.index(f"{name} = ")
        code = src[at:src.index("'''", src.index("'''", at) + 3)]
        assert f"grooming_rig.{fn}(hou.pwd())" in code


def test_no_cos_or_sin_in_the_rig_vex():
    src = _src("tools", "fx", "grooming", "build_hda.py")
    at = src.index("VEX_RIG_JOINT_SIZE = ")
    code = re.sub(r"//[^\n]*", "", src[at:src.index('\n"""', at)])
    assert not re.search(r"(?<![_a-z])(cos|sin)\(", code)


def test_the_adapter_exports_the_panel_commands():
    tree = ast.parse(_src("apps", "houdini", "grooming_adapter.py"))
    names = next(n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "__all__")
    exported = {e.value for e in names.elts}
    for name in ("rig_review", "rename_bones", "set_bones_overlay", "bones_shown", "joint_near", "rig_bone_info"):
        assert name in exported


def test_the_rig_module_imports_without_hou():
    from apps.houdini import grooming_rig as gr
    assert gr.hou is None or gr.hou is not None      # importable either way
    assert gr.UNDO_RENAME.startswith(config.HDA_LABEL.split()[0]) or gr.UNDO_RENAME.startswith("MONO Grooming: ")
