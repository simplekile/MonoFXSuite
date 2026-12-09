"""MONO Grooming v0.3 W4 item 1: made_outline_keep's key reads what the made mesh reads, and nothing of the hair only.
The Houdini side (a frizz edit cooks no MADE_MESH, a width edit does, undo) is hython
tests/houdini/grooming/accept_outline_keep.py."""
from __future__ import annotations

import importlib
import sys
import types


def _build_hda():
    """build_hda without Houdini (it imports hou at the top); as test_grooming_adapter_spines does."""
    if "hou" in sys.modules or "tools.fx.grooming.build_hda" in sys.modules:
        return importlib.import_module("tools.fx.grooming.build_hda")
    sys.modules["hou"] = types.ModuleType("hou")
    try:
        return importlib.import_module("tools.fx.grooming.build_hda")
    finally:
        del sys.modules["hou"]


def test_the_outline_key_holds_what_the_made_mesh_reads():
    names, parms = _build_hda().outline_reads()
    for n in ("P", "tangentu", "lock_axis", "lock_width", "lock_thick", "edit_wf", "edit_tf", "edit_tilt",
              "edit_share", "width_mult", "depth_mult", "depth_min", "mesh_alo", "mesh_ahi", "mesh_mlo", "mesh_mhi",
              "drawn", "piece", "lock_id", "name", "fx_sec_u", "fx_sec_a", "fx_sec_R", "gfx_sec_u", "gfx_n",
              "lock_cd", "group_cd"):
        assert n in names, n
    assert set(parms) == {"mesh_sides", "color_by", "xray_opacity"}


def test_the_outline_key_leaves_out_what_only_the_hair_reads():
    names, _ = _build_hda().outline_reads()
    for n in ("frizz", "clump", "density", "length", "fx_key", "fx_p", "fx_kind", "fx_pkey", "focus_ids"):
        assert n not in names, n


def test_the_keep_reads_the_pack_and_is_what_the_display_switch_takes():
    src = open(_build_hda().__file__, encoding="utf-8").read()
    assert '"made_outline_keep", [spines, fx_stack]' in src            # the pack is not an input (cooked first)
    assert '"outline_in_use", [no_outline, keep, g_keep]' in src       # Ghost (the default) is the third
    assert '"made_ghost_keep", [spines, fx_stack]' in src
