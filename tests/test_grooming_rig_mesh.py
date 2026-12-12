"""v0.4 W2, the rig mesh (docs/plans/grooming_v0_4.md 5.2): frozen slots, `groom_id` cells, the network's text.

The network itself is checked in hython (sandbox t137_w2: check4.py, the edits of plan 7 item 4, two processes).
"""
from __future__ import annotations

import os
import re

import pytest

from tools.fx.grooming import config, logic, model


def _build_src() -> str:
    """build_hda.py's text (importing it needs hou)."""
    return open(os.path.join(os.path.dirname(config.__file__), "build_hda.py"), encoding="utf-8").read()


def _vex(name: str) -> str:
    src = _build_src()
    at = src.index(f"{name} = ")
    return src[at:src.index('\n"""', at)]


def test_output_3_is_the_rig_mesh():
    assert config.OUTPUT_LABELS[:4] == ("Display", "Groom", "Mesh", "Rig mesh")
    assert (config.RIG_RINGS, config.RIG_SIDES) == (24, 8)          # pick P9 (a)
    src = _build_src()
    assert 'out3.parm("outputidx").set(3)' in src
    assert '"rig_mesh", VEX_RIG_MESH, DETAIL, [sub.node("no_cards"), slots, sub.node("fx_stack")]' in src


def _record(slots: dict, high: int = -1, gone=()):
    return model.RigRecord(version="v003", slot_high=high, locks=[
        model.RigLock(lock_id=i, slot=s, side="x", name=f"hair_l{i}", group="hair", joints=4, gone=i in gone,
                      rings=24 if i != 7 else 30, sides=8)
        for i, s in slots.items()])


def test_layout_before_the_first_rig_publish_is_by_lock_id():
    lay = logic.rig_layout([3, 0, 1, -1, 5])
    assert {i: r.slot for i, r in lay.items()} == {0: 0, 1: 1, 3: 2, 5: 3}
    assert all((r.rings, r.sides) == (config.RIG_RINGS, config.RIG_SIDES) == (24, 8) for r in lay.values())


def test_layout_keeps_frozen_slots_appends_new_locks_and_leaves_deleted_slots_empty():
    rec = _record({0: 0, 1: 1, 2: 2, 7: 3})
    # lock 1 deleted since: its slot 1 is never given again; new locks 8, 9 take the slots after the record's
    lay = logic.rig_layout([0, 2, 7, 9, 8], rec)
    assert {i: r.slot for i, r in lay.items()} == {0: 0, 2: 2, 7: 3, 8: 4, 9: 5}
    assert (lay[7].rings, lay[7].sides) == (30, 8)               # the record's own R x S, frozen
    # slot_high past every entry (a slot taken and its lock deleted before the publish) is never reused either
    assert logic.rig_layout([0, 9], _record({0: 0}, high=6))[9].slot == 7
    # a gone entry whose lock is back keeps its slot
    assert logic.rig_layout([1], _record({0: 0, 1: 1}, gone=(1,)))[1].slot == 1
    # a lock renamed, regrouped or edited is the same id: the same slot
    assert logic.rig_layout([0, 1, 2], rec) == {i: logic.RigSlot(i, i, 24, 8) for i in (0, 1, 2)}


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
    assert "tha[s] = 2 * M_PI * s / SS;" in body                   # side S/4 on the depth axis (W1a's turn)
    # the lock order is by lock_id, never by prim number
    assert "argsort(ids)" in body


def test_rig_mesh_reads_nothing_of_the_hair_and_nothing_reads_it():
    src = _build_src()
    net = src[src.index("def _rig_mesh_net"):src.index("def _layout_sections")]
    assert 'sub.node("SPINES")' in net and "made_mesh" not in net.replace("made_mesh does", "")
    # only output 3, W3's hair rig net (which feeds no output) and W5's shot net read RIG_MESH; the shot net reads it at
    # rest for the strands' binding, and reaches output 1 only where the piece deform refuses a rig mesh input
    assert src.count('"RIG_MESH"') == 3 and src.count("[rig_null]") == 1
    bones = src[src.index("def _rig_bones_net"):src.index("def _shot_rig_deform")]
    assert 'sub.node("RIG_MESH")' in bones and '"output"' not in bones
    shot = src[src.index("def _shot_net"):src.index("def _copy_loop")]
    # W6: the shot net's one output is output 4, the sim guides (never output 1's rig mesh)
    assert '"rig_rest_frames", [sub.node("RIG_MESH")]' in shot and shot.count('"output"') == 1 and '"output4"' in shot


def test_rig_slots_reads_the_record():
    src = _build_src()
    py = src[src.index("PY_RIG_SLOTS = "):src.index("def _rig_mesh_net")]
    assert "logic.rig_layout(" in py and "read_data(hou.pwd().parent()).rig" in py
