"""t168 (Helen's hair_bang_07, the user: "bật measure thì nhiều lỗi chân tóc, reset setting thì hết"): a strand of a
lock on its card's rails starts where fit_root put it, never at hairgen's scatter. fit_to_lock skips rail strands and
strand_smooth_apply never writes point 0, so a root that root_pick / root_place moved (a start or far root of a lock
whose Root spread is "no limit") stayed at its scattered place and the strand fanned in from there. Checked on Helen in
hython by the t168 sandbox scripts (fan.py, whole.py); these hold the VEX lines."""

from __future__ import annotations

import importlib
import re
import sys
import types


def _build_hda():
    if "hou" in sys.modules:
        return importlib.import_module("tools.fx.grooming.build_hda")
    sys.modules["hou"] = types.ModuleType("hou")       # build_hda imports hou at the top; nothing is built here
    try:
        return importlib.import_module("tools.fx.grooming.build_hda")
    finally:
        del sys.modules["hou"]


def test_fit_to_lock_puts_a_rail_strands_root_where_fit_root_put_it():
    vex = _build_hda().VEX_FIT
    rail = vex[vex.index('if (prim(1, "rail_n", 0) > 0'):]
    rail = rail[:rail.index("}") + 1]
    assert re.search(r'if \(iv == 0\) @P = prim\(0, "fit_root", pr\);', rail)
    assert "return;" in rail


def test_strand_smooth_lays_a_rail_strand_out_from_fit_root():
    vex = _build_hda().VEX_STRAND_SMOOTH
    rail = vex[vex.index('if (prim(1, "rail_n", 0) > 0'):]
    rail = rail[:rail.index("v[]@smooth_p = R;")]
    assert "R[0] = root;" in rail
    assert 'R[0] = point(0, "P", pts[0]);' not in rail


def test_strand_smooth_apply_still_leaves_point_0():
    """The root is fit_to_lock's for every strand; strand_smooth_apply moves only the points after it."""
    assert "if (iv < 1) return;" in _build_hda().VEX_STRAND_SMOOTH_APPLY
