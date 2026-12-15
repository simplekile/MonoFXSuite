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
    prep, deform = _const("VEX_SHOT_DEFORM_PREP"), _const("VEX_SHOT_DEFORM")
    assert 'primuv(3, "P"' in prep and "f@rs_w" in deform        # the root's place on the animated scalp, blended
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


# W8 F3 (t220): the faces RIG_SHOT leaves out (`_build_mesh`) go before RIG_TOPO, so a mixed input (rig mesh + cards)
# no longer lists the cards' 780,000 corners every frame

def test_rig_topo_reads_input_2_without_the_faces_rig_shot_leaves_out():
    net = _net()
    assert '"rig_tubes_only", VEX_RIG_TUBES, PRIM, [r_pick]' in net
    assert '"rig_tubes_cut", [tubes], group="@rig_card==1", grouptype=4' in net
    assert '"rig_tubes_clean", [tubes], primdel="rig_card"' in net
    assert '"rig_tubes_points", VEX_RIG_TUBES_POINTS, POINT, [tubes]' in net
    assert '"RIG_TOPO", VEX_RIG_TOPO, DETAIL, [tubes]' in net
    tubes = _const("VEX_RIG_TUBES")
    # the point attribute first, as _anim_mesh reads it; a face goes only when every corner is (0, 0)
    assert 'hp ? vector(point(0, "groom_id", vertexpoint(0, v))) : vector(vertex(0, "groom_id", v))' in tubes
    assert "if (g.x != 0 || g.y != 0) return;" in tubes and "i@rig_card = 1;" in tubes
    assert 'detail(0, "rig_cut", 0) && len(pointprims(0, @ptnum)) == 0' in _const("VEX_RIG_TUBES_POINTS")


def _drop_zero_faces(counts, faces, n, raw, vuv):
    """What rig_tubes_only + rig_tubes_points leave of input 2, in numpy."""
    import numpy as np
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    if raw is not None:
        zero = np.array([(raw[faces[a:a + c]] == 0.0).all() for a, c in zip(starts, counts)], bool)
    else:
        zero = np.array([(vuv[a:a + c] == 0.0).all() for a, c in zip(starts, counts)], bool)
    if not zero.any():
        return (counts, faces, n, raw, vuv), np.arange(n)
    keep_v = np.repeat(~zero, counts)
    used = np.zeros(n, bool)
    used[faces[keep_v]] = True
    new = np.full(n, -1)
    new[used] = np.arange(used.sum())
    return (counts[~zero], new[faces[keep_v]], int(used.sum()), raw[used] if raw is not None else None,
            vuv[keep_v] if vuv is not None else None), np.flatnonzero(used)


def test_dropping_the_left_out_faces_first_builds_the_same_mesh():
    import numpy as np
    from apps.houdini import grooming_shot as gs
    # three tubes (groom_id off (0, 0)), a card face, a body face sharing point 4 with a tube (its own corners (0, 0)
    # when groom_id is per vertex), a stray point 16
    counts = np.array([4, 3, 4, 4, 3])
    faces = np.array([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 2, 11, 12, 13, 14, 15, 4])
    gid = np.zeros((17, 2))
    gid[[0, 1, 2, 3, 4, 5, 6, 11, 12, 13]] = [[1.5, 2.0]] * 10
    vuv = gid[faces]
    vuv[-3:] = 0.0
    for raw, v in ((gid, None), (None, vuv)):
        a, keep_a = gs._build_mesh(counts, faces, 17, raw, v)
        dropped, left = _drop_zero_faces(counts, faces, 17, raw, v)
        b, keep_b = gs._build_mesh(*dropped)
        assert a.count == b.count and a.count < 17
        assert np.array_equal(a.face_counts, b.face_counts) and np.array_equal(a.face_indices, b.face_indices)
        assert np.array_equal(a.groom_id, b.groom_id, equal_nan=True)
        assert np.array_equal(keep_a, left[keep_b])            # RIG_SHOT reads P[keep]: the same points


# t224: the shot deform's points are written by a point wrangle (setpointattrib from a prim wrangle was applied point
# by point: 0.40 s a frame on sh025), and the strands the mm branch puts back are left out of it

def test_the_shot_deform_writes_points_from_a_point_wrangle():
    net = _net()
    assert '"_prep", VEX_SHOT_DEFORM_PREP, PRIM, [bind, rig_shot, scalp, sub.node("ANIM_SCALP")]' in net
    assert "_spare_input(prep, 0, prep.relativePathTo(anim_cards))" in net
    assert "_wrangle(sub, prefix, VEX_SHOT_DEFORM, POINT, [prep, rig_shot])" in net
    assert 'primdel=SHOT_PRIM_ATTRIBS + " " + SHOT_FRAME_PRIM_ATTRIBS' in net
    prep, deform = _const("VEX_SHOT_DEFORM_PREP"), _const("VEX_SHOT_DEFORM")
    assert "setpointattrib(" not in prep + deform
    assert 'detail(-1, "mm_ok")' in prep and "mok[i@lock_id]) return;" in prep
    for name in re.search(r'SHOT_FRAME_PRIM_ATTRIBS = "([^"]+)"', _build()).group(1).split():
        assert "@" + name + " = " in prep, name
    src = _build()
    for who in ("groom_rig", "disp_rig"):
        assert '_shot_rig_deform(sub, "%s", ' % who in src
        at = src.index('_shot_rig_deform(sub, "%s", ' % who)
        assert src[at:src.index("\n", at)].endswith(", rig_shot, anim_cards)")
