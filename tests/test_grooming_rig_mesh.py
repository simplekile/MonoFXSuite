"""v0.4 W2, the rig mesh (docs/plans/grooming_v0_4.md 5.2): frozen slots, `groom_id` cells, the network's text.

The network itself is checked in hython (sandbox t137_w2: check4.py, the edits of plan 7 item 4, two processes).
"""
from __future__ import annotations

import os
import re

import pytest

from tools.fx.grooming import config, logic


def _build_src() -> str:
    """build_hda.py's text (importing it needs hou)."""
    return open(os.path.join(os.path.dirname(config.__file__), "build_hda.py"), encoding="utf-8").read()


def _vex(name: str) -> str:
    src = _build_src()
    at = src.index(f"{name} = ")
    return src[at:src.index('\n"""', at)]


def test_output_3_is_the_rig_mesh():
    assert config.OUTPUT_LABELS == ("Display", "Groom", "Mesh", "Rig mesh")
    assert (config.RIG_RINGS, config.RIG_SIDES) == (24, 8)          # pick P9 (a)
    src = _build_src()
    assert 'out3.parm("outputidx").set(3)' in src
    assert '"rig_mesh", VEX_RIG_MESH, DETAIL, [sub.node("no_cards"), slots, sub.node("fx_stack")]' in src


def test_stand_in_layout_slot_is_the_lock_id_and_frozen():
    lay = logic.rig_layout([3, 0, 1, -1, 2])
    assert sorted(lay) == [0, 1, 2, 3]
    assert all(r.slot == i and (r.rings, r.sides) == (24, 8) for i, r in lay.items())
    # a deleted lock leaves its slot empty, a new one (next id, never reused) appends
    later = logic.rig_layout([0, 2, 3, 4])
    assert {i: r.slot for i, r in later.items()} == {0: 0, 2: 2, 3: 3, 4: 4}
    with pytest.raises(NotImplementedError):
        logic.rig_layout([0], record=object())


def test_groom_id_cells_never_overlap_and_decode():
    cols, g = config.RIG_GRID_COLUMNS, config.RIG_GUTTER
    cell = 1.0 / cols
    boxes = []
    for slot in range(130):                               # past one row-block of 64: rows continue above v = 1
        lo = logic.groom_id_uv(slot, 0.0, 0.0)
        hi = logic.groom_id_uv(slot, 1.0, 1.0)
        assert hi[0] - lo[0] == pytest.approx(cell * (1 - 2 * g)) and hi[1] - lo[1] == pytest.approx(cell * (1 - 2 * g))
        assert lo[0] >= 0 and hi[0] <= 1
        boxes.append((lo, hi))
        for u, v in ((0.0, 0.0), (1.0, 1.0), (0.25, 0.5), (0.5, 0.0), (0.875, 1.0)):
            s, uu, vv = logic.groom_id_cell(*logic.groom_id_uv(slot, u, v))
            assert s == slot and uu == pytest.approx(u, abs=1e-9) and vv == pytest.approx(v, abs=1e-9)
    for i, (alo, ahi) in enumerate(boxes):
        for blo, bhi in boxes[i + 1:]:
            assert ahi[0] <= blo[0] or bhi[0] <= alo[0] or ahi[1] <= blo[1] or bhi[1] <= alo[1]
    # the gutter belongs to no lock
    assert logic.groom_id_cell(cell * g * 0.5, 0.3 * cell) is None
    assert logic.groom_id_cell(-0.01, 0.1) is None


def test_slot_64_starts_the_row_above_and_the_first_cells_never_move():
    assert logic.groom_id_uv(0, 0, 0) == pytest.approx((0.125 * 0.01, 0.125 * 0.01))
    assert logic.groom_id_uv(63, 1, 1) == pytest.approx((1 - 0.125 * 0.01, 1 - 0.125 * 0.01))
    u, v = logic.groom_id_uv(64, 0, 0)
    assert u == pytest.approx(0.125 * 0.01) and v == pytest.approx(1 + 0.125 * 0.01)


def test_ring_v_and_points():
    assert logic.rig_ring_v(0, 24) == pytest.approx(config.RIG_RING_V0)
    assert logic.rig_ring_v(23, 24) == pytest.approx(1 - config.RIG_RING_V0)
    assert logic.rig_points(24, 8) == 194


def test_vex_constants_follow_config():
    vex = _vex("VEX_RIG_MESH")
    assert "#define COLS @COLS@" in vex and "#define GUT @GUT@" in vex and "#define RV0 @RV0@" in vex
    src = _build_src()
    tail = src[src.index("VEX_RIG_MESH = "):]
    tail = tail[:tail.index("PY_RIG_SLOTS")]
    assert '.replace("@COLS@", str(config.RIG_GRID_COLUMNS))' in tail
    assert 'repr(float(config.RIG_GUTTER))' in tail and 'repr(float(config.RIG_RING_V0))' in tail


def test_rig_mesh_is_deterministic_vex():
    """v0.3's lesson (VEX_DET_COSSIN): no cos() / sin() in the rig mesh's own code, only det_cossin."""
    vex = _vex("VEX_RIG_MESH")
    body = vex[vex.index("// v0.4 W2"):]
    code = re.sub(r"//[^\n]*", "", body)
    assert not re.search(r"(?<![_a-z])(cos|sin)\(", code), "use det_cossin"
    assert "det_cossin(ang)" in body and "det_cossin(tha[s])" in body
    # the lock order is by lock_id, never by prim number
    assert "argsort(ids)" in body


def test_rig_mesh_reads_nothing_of_the_hair_and_nothing_reads_it():
    src = _build_src()
    net = src[src.index("def _rig_mesh_net"):src.index("def _layout_sections")]
    assert 'sub.node("SPINES")' in net and "made_mesh" not in net.replace("made_mesh does", "")
    # only the output reads RIG_MESH
    assert src.count('"RIG_MESH"') == 1 and src.count("[rig_null]") == 1


def test_rig_slots_reads_the_stand_in():
    src = _build_src()
    py = src[src.index("PY_RIG_SLOTS = "):src.index("def _rig_mesh_net")]
    assert "logic.rig_layout(" in py and "STAND-IN until W1a" in py
