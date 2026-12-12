"""The anim USD cache's per-point ``groom_id`` for a MONO rig mesh (grooming v0.4 W4b, P5)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np

from tools.fx.grooming import config as grooming_config
from tools.fx.grooming import logic as grooming_logic

_ROOT = Path(__file__).resolve().parents[1]
_path = _ROOT / "tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/anim_usd_cache_groom_id.py"
_spec = importlib.util.spec_from_file_location("anim_usd_cache_groom_id", _path)
assert _spec and _spec.loader
G = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = G
_spec.loader.exec_module(G)


def uv(slot, u, v):
    return grooming_logic.groom_id_uv(slot, u, v)


def test_grid_constants_equal_the_grooming_tools():
    assert G.GRID_COLUMNS == grooming_config.RIG_GRID_COLUMNS
    assert G.GUTTER == grooming_config.RIG_GUTTER


def test_one_value_per_point():
    values, broken = G.per_point_groom_id(
        [0, 1, 0, 1], [uv(3, 0.25, 0.1), uv(3, 0.5, 0.1), uv(3, 0.25, 0.1), uv(3, 0.5, 0.1)], 2)
    assert broken == 0
    np.testing.assert_allclose(values, [uv(3, 0.25, 0.1), uv(3, 0.5, 0.1)], atol=1e-6)


def test_the_seam_takes_side_zero_u_zero_not_one():
    for slot in (0, 9, 70):
        values, broken = G.per_point_groom_id([0, 0], [uv(slot, 1.0, 0.5), uv(slot, 0.0, 0.5)], 1)
        assert broken == 0
        np.testing.assert_allclose(values[0], uv(slot, 0.0, 0.5), atol=1e-6)
        cell, u, _v = grooming_logic.groom_id_cell(*values[0])
        assert cell == slot and u < 1e-5  # float32 keeps u 0 to ~2e-7


def test_corners_that_disagree_otherwise_leave_the_point_outside_every_cell():
    values, broken = G.per_point_groom_id(
        [0, 0, 1, 1], [uv(0, 0.25, 0.5), uv(1, 0.25, 0.5), uv(0, 0.5, 0.2), uv(0, 0.5, 0.6)], 2)
    assert broken == 2
    for point in values:
        assert grooming_logic.groom_id_cell(*point) is None


def test_a_point_with_no_corner_is_outside_every_cell():
    values, broken = G.per_point_groom_id([1], [uv(2, 0.5, 0.5)], 2)
    assert broken == 0
    assert grooming_logic.groom_id_cell(*values[0]) is None


def test_a_mesh_with_groom_id_keeps_it_out_of_the_uv_maps_and_gives_st_to_the_texturing_map():
    # groom_id render-active (an FBX import left alone): the texturing map still becomes st
    assert G.texture_maps(["groom_id", "uv"], 0) == ([1], 0)
    assert G.texture_maps(["uv", "groom_id"], 0) == ([0], 0)
    assert G.texture_maps(["map_a", "groom_id", "uv"], 1) == ([0, 2], 1)
    assert G.texture_maps(["map_a", "groom_id", "map_b"], 2) == ([0, 2], 1)
    assert G.texture_maps(["groom_id"], 0) == ([], -1)


def test_a_mesh_without_groom_id_is_unchanged():
    assert G.texture_maps(["uv", "map2"], 1) == ([0, 1], 1)
    assert G.texture_maps([], 0) == ([], 0)
