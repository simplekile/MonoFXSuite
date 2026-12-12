"""v0.4 W5's network half (docs/plans/grooming_v0_4.md 5.5, block "W5 network"): the shot net's text, the switches that
keep a v0.3 shot on v0.2b's piece deform, and the adapter module's surface. The net itself is checked in hython
(tests/houdini/grooming/accept_v04_shot.py on the clean anims of sh025 / sh020)."""
from __future__ import annotations

import ast
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src(*parts) -> str:
    return open(os.path.join(ROOT, *parts), encoding="utf-8").read()


def _build() -> str:
    return _src("tools", "fx", "grooming", "build_hda.py")


def _net() -> str:
    src = _build()
    return src[src.index("def _shot_rig_deform"):src.index("def _copy_loop")]


def _const(name: str) -> str:
    src = _build()
    at = src.index(f"{name} = ")
    m = re.compile("\"\"\"|'''").search(src, at)   # the value's first string (VEX_SHOT_DEFORM = _VEX_RIG_FRAME + ...)
    return src[m.end():src.index(m.group(0), m.end())]


def test_the_shot_net_is_built_after_the_hair_rig():
    src = _build()
    assert src.index("    _rig_bones_net(sub)\n") < src.index("    _shot_net(sub)\n") < src.index("    _layout_sections(sub")


def test_the_rig_path_sits_only_where_the_piece_deform_refuses_the_input():
    net = _net()
    # output 1 and the display: the old "rest" input of each refusal switch becomes the rig switch, whose input 0 is
    # still that rest geometry, so a shot of the v0.2b kind (no groom_id) cooks what it cooked
    assert 'sub.node("groom_deform_ok").setInput(0, g_ok)' in net
    assert 'sub.node("deform_ok").setInput(0, d_ok)' in net
    assert '"groom_rig_ok", [sub.node("GROOM_REST"), groom]' in net
    assert '"disp_rig_ok", [sub.node("display_fast"), both]' in net
    assert net.count("setExpression(is_rig)") == 2
    assert 'detail("../RIG_TOPO", "rig_input", 0)' in net


def test_the_shot_reads_the_rig_mesh_at_rest_and_the_scalp():
    net = _net()
    assert '"rig_rest_frames", [sub.node("RIG_MESH")]' in net
    assert '"RIG_SHOT", [topo, rest, sub.node("ANIM_SCALP")]' in net
    assert 'importprimvars="groom_id"' in net


def test_the_python_sops_only_call_the_shot_module():
    assert "grooming_shot.cook_rest_frames(hou.pwd())" in _const("PY_REST_FRAMES")
    assert "grooming_shot.cook_shot(hou.pwd())" in _const("PY_RIG_SHOT")


def test_the_binding_attributes_are_taken_off():
    src = _build()
    pts = re.search(r'SHOT_POINT_ATTRIBS = "([^"]+)"', src).group(1).split()
    prims = re.search(r'SHOT_PRIM_ATTRIBS = "([^"]+)"', src).group(1).split()
    bind = _const("VEX_SHOT_BIND")
    for name in pts + prims:
        assert name in bind, name


def test_roots_are_put_on_the_scalp_never_left_on_the_tube():
    deform = _const("VEX_SHOT_DEFORM")
    assert 'primuv(3, "P"' in deform and '"rs_w"' in deform      # the root's place on the animated scalp, blended
    assert "smoothstep" in _const("VEX_SHOT_BIND")                # the root zone's weight, set once at rest


def test_the_adapter_exports_shot_status():
    tree = ast.parse(_src("apps", "houdini", "grooming_adapter.py"))
    names = next(n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "__all__")
    assert "shot_status" in {e.value for e in names.elts}


def test_the_shot_module_imports_without_hou():
    from apps.houdini import grooming_shot as gs
    assert set(gs.__all__) == {"cook_rest_frames", "cook_shot", "shot_status", "is_rig_input",
                               "cook_sim_rest", "cook_sim", "sim_lock_ids", "sim_wired"}     # W6


class _View:
    def __init__(self):
        self.messages = []

    def set_message(self, text, error=False):
        self.messages.append((text, error))

    def set_deform_state(self, *a):
        pass


def test_the_panel_says_the_shot_line_not_as_an_error():
    from tools.fx.grooming import controller as ctl

    class _Adapter:
        def set_shot_deform(self, node, on):
            return True

        def deform_problem(self, node):
            return ""

        def shot_status(self, node):
            return {"rig": True, "line": "2 of 61 locks stay at rest", "moving": 59}

    c = ctl.GroomController.__new__(ctl.GroomController)
    c.adapter, c.node, c.view = _Adapter(), object(), _View()
    c._run = lambda label, fn: fn()
    c.deform_state = lambda: (True, True)
    c.anim_words = lambda: "Anim"
    c._say_in_viewport = lambda part, text: None
    assert c.set_shot_deform(True)
    text, error = c.view.messages[-1]
    assert "Rig mesh: 2 of 61 locks stay at rest" in text and not error
