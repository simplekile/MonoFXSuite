"""MONO hair rig import: the bpy-free decisions (grooming v0.4 W4b)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_path = _ROOT / "tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/hair_rig_import_logic.py"
_spec = importlib.util.spec_from_file_location("hair_rig_import_logic", _path)
assert _spec and _spec.loader
L = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = L
_spec.loader.exec_module(L)


def test_parse_chain_reads_control_and_deform_names():
    assert L.parse_chain("c_hair_bang_05_01.l") == (True, "hair_bang_05", 1, "l")
    assert L.parse_chain("hair_bang_05_12.r") == (False, "hair_bang_05", 12, "r")


@pytest.mark.parametrize("name", ["c_hair_root.x", "c_hair_bang_grp.x", "hair_bang_05_end.l", "head.x"])
def test_parse_chain_is_none_for_other_bones(name):
    assert L.parse_chain(name) is None


def test_end_bones():
    assert L.is_end_bone("hair_bang_05_end.l")
    assert not L.is_end_bone("hair_bang_05_01.l")
    assert not L.is_end_bone("c_hair_root.x")


def test_usd_renames_come_from_joint_names_by_path_leaf():
    joints = ["c_hair_root_x", "c_hair_root_x/c_hair_bang_05_01_l"]
    real = ["c_hair_root.x", "c_hair_bang_05_01.l"]
    assert L.usd_renames(joints, real) == {
        "c_hair_root_x": "c_hair_root.x",
        "c_hair_bang_05_01_l": "c_hair_bang_05_01.l",
    }


def test_usd_renames_without_joint_names_restore_the_side_dot():
    assert L.usd_renames(["a/hair_bang_05_01_l"], []) == {"hair_bang_05_01_l": "hair_bang_05_01.l"}


def _chain_heads():
    names = ["c_hair_a_01.l", "c_hair_a_02.l", "hair_a_01.l", "hair_a_02.l", "hair_a_end.l"]
    heads = {n: (0.0, 0.0, z) for n, z in zip(names, (1.0, 2.0, 1.0, 2.0, 3.5))}
    tails = {n: (9.0, 9.0, 9.0) for n in names}
    return heads, tails


def test_tails_go_to_the_next_joint_and_the_last_to_the_end_joint():
    heads, tails = _chain_heads()
    plan = L.plan_tails(heads, tails)
    assert plan["c_hair_a_01.l"] == heads["c_hair_a_02.l"]
    assert plan["hair_a_01.l"] == heads["hair_a_02.l"]
    assert plan["c_hair_a_02.l"] == heads["hair_a_end.l"]
    assert plan["hair_a_02.l"] == heads["hair_a_end.l"]


def test_last_control_takes_its_deform_twins_tail_when_the_end_joint_was_dropped():
    heads, tails = _chain_heads()
    del heads["hair_a_end.l"], tails["hair_a_end.l"]
    tails["hair_a_02.l"] = (0.0, 0.0, 3.5)
    plan = L.plan_tails(heads, tails)
    assert plan["c_hair_a_02.l"] == (0.0, 0.0, 3.5)
    assert "hair_a_02.l" not in plan  # already where the importer put it


def test_the_texturing_map_is_made_render_active_instead_of_groom_id():
    assert L.render_uv_name(["groom_id", "uv"], "groom_id") == "uv"
    assert L.render_uv_name(["groom_id", "st"], "groom_id") == "st"
    assert L.render_uv_name(["map1", "groom_id"], "groom_id") == "map1"


def test_a_good_render_map_is_left_alone_and_a_lone_groom_id_has_no_choice():
    assert L.render_uv_name(["groom_id", "uv"], "uv") is None
    assert L.render_uv_name(["groom_id"], "groom_id") is None
    assert L.render_uv_name(["uv"], "uv") is None


def test_a_hair_under_three_centimetres_was_written_without_convert_units():
    assert L.unit_factor(0.0039) == 100.0
    assert L.unit_factor(0.39) == 1.0


def test_bones_collapsed_inside_the_mesh_mean_remove_scaling_was_off():
    assert L.joint_scale_fault(bone_diagonal=0.004, mesh_diagonal=0.39)
    assert not L.joint_scale_fault(bone_diagonal=0.35, mesh_diagonal=0.39)


def test_identity_bind_transforms_are_counted():
    ident = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    moved = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 1.6, 0, 1]]
    assert L.identity_bind_count([ident, moved, ident]) == 2


def test_update_plan_splits_bones_by_name():
    kept, added, gone = L.update_plan(old=["a", "b", "c"], new=["b", "c", "d"])
    assert (kept, added, gone) == (["b", "c"], ["d"], ["a"])


def test_gone_chains_are_read_from_rig_map():
    text = json.dumps({"schema": 1, "chains": [
        {"gone": True, "names": {"controls": ["c_x_01.l"], "deform": ["x_01.l"], "end": "x_end.l"}},
        {"gone": False, "names": {"controls": ["c_y_01.l"], "deform": ["y_01.l"], "end": "y_end.l"}},
    ]})
    assert L.gone_bones(text) == {"c_x_01.l", "x_01.l"}


def test_a_rig_map_from_a_newer_monofx_or_broken_is_refused():
    with pytest.raises(ValueError, match="newer"):
        L.gone_bones(json.dumps({"schema": 99, "chains": []}))
    with pytest.raises(ValueError):
        L.gone_bones("{")


def _publish(tmp_path, *versions):
    asset = tmp_path / "proj/01_assets/_characters/char_A"
    for name, files in versions:
        folder = asset / "04_grooming/publish" / name
        folder.mkdir(parents=True)
        for f in files:
            (folder / f).write_text("x")
    return asset


def test_the_newest_publish_holding_a_rig_fbx_is_offered(tmp_path):
    asset = _publish(
        tmp_path,
        ("v001", ["char_A_grooming_rig.fbx"]),
        ("v002", ["char_A_grooming_rig.fbx", "char_A_grooming_rig.usd"]),
        ("v003", ["char_A_grooming.usd"]),
    )
    scene = asset / "02_rigging/02_build_rig/blender/work/char_A_rig_v001.blend"
    assert L.latest_rig_file(scene) == asset / "04_grooming/publish/v002/char_A_grooming_rig.fbx"


def test_no_rig_file_outside_an_asset_or_before_a_publish(tmp_path):
    assert L.latest_rig_file(tmp_path / "x.blend") is None
    assert L.latest_rig_file(None) is None


def test_rig_map_sits_in_the_publish_versions_tool_folder():
    rig = Path("p/04_grooming/publish/v002/char_A_grooming_rig.fbx")
    assert L.rig_map_path(rig) == Path("p/04_grooming/publish/v002/_grooming/rig_map.json")


def test_renamed_bones_map_every_old_name_to_the_one_now():
    text = json.dumps({"schema": 1, "locks": [
        {"renames": [["hair_a.l", "hair_tail.l", "v002"], ["hair_tail.l", "hair_tail.r", "v003"]],
         "names": {"controls": ["c_hair_tail_01.r"], "deform": ["hair_tail_01.r"], "end": "hair_tail_end.r"}},
        {"renames": [], "names": {"controls": ["c_hair_b_01.l"], "deform": ["hair_b_01.l"]}}]})
    assert L.renamed_bones(text) == {
        "hair_a_01.l": "hair_tail_01.r", "c_hair_a_01.l": "c_hair_tail_01.r",
        "hair_tail_01.l": "hair_tail_01.r", "c_hair_tail_01.l": "c_hair_tail_01.r"}
    assert L.renamed_bones(json.dumps({"schema": 1, "chains": []})) == {}
    with pytest.raises(ValueError):
        L.renamed_bones("not json")


def test_renamed_back_is_not_renamed():
    text = json.dumps({"locks": [{"renames": [["hair_a.l", "hair_a.r", "v002"], ["hair_a.r", "hair_a.l", "v003"]],
                                  "names": {"controls": [], "deform": ["hair_a_01.l"]}}]})
    assert L.renamed_bones(text) == {"hair_a_01.r": "hair_a_01.l"}


def test_weights_digest_sees_painting_and_not_the_riggers_own_groups():
    bones = {"hair_a_01.l", "hair_a_02.l"}
    base = [{"hair_a_01.l": 1.0}, {"hair_a_01.l": 0.5, "hair_a_02.l": 0.5}]
    digest = L.weights_digest(base, bones)
    assert L.weights_digest([dict(reversed(list(w.items()))) for w in base], bones) == digest
    assert L.weights_digest([dict(base[0], mask=0.3), base[1]], bones) == digest   # an own group
    assert L.weights_digest([base[0], {"hair_a_01.l": 0.6, "hair_a_02.l": 0.4}], bones) != digest
