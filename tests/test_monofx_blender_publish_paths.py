"""Publish path resolution for MonoFX Pipeline Blender."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_PUBLISH_PATHS = (
    Path(__file__).resolve().parents[1]
    / "tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/publish_paths.py"
)
_spec = importlib.util.spec_from_file_location("monofx_publish_paths", _PUBLISH_PATHS)
assert _spec and _spec.loader
_pp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_pp)


def test_retopo_blend_resolves_to_retopo_publish():
    blend = Path(
        r"D:\Dropbox\Job\260425_grn_vp94\01_assets\_characters\char_Kahlii"
        r"\01_modelling\02_retopo\blender\work\char_Kahlii_retopo_v001.blend"
    )
    assert _pp.modelling_task_folder_from_scene(blend) == "02_retopo"
    root = _pp.resolve_publish_root_from_scene(blend)
    assert root is not None
    assert root.parts[-2:] == ("02_retopo", "publish")
    assert "char_Kahlii_retopo_publish" in _pp.default_usd_basename_from_scene(blend)
    usd = root / "v001" / f"{_pp.default_usd_basename_from_scene(blend)}.usd"
    rel = _pp.relative_publish_display(blend, usd)
    assert "02_retopo/publish/v001" in rel
    assert rel.endswith("char_Kahlii_retopo_publish.usd")


def test_uv_blend_resolves_to_uv_publish():
    blend = Path(
        r"D:\proj\01_assets\_characters\char_A"
        r"\01_modelling\03_uv\blender\work\scene.blend"
    )
    assert _pp.modelling_task_folder_from_scene(blend) == "03_uv"
    root = _pp.resolve_publish_root_from_scene(blend)
    assert root is not None
    assert root.parts[-2:] == ("03_uv", "publish")


def test_collection_publish_usd_basename_appends_collection_slug_after_publish():
    blend = Path(
        r"D:\proj\01_assets\_environments\env_House"
        r"\01_modelling\03_uv\blender\work\env_House_uv_v001.blend"
    )
    assert _pp.default_usd_basename_from_scene(blend) == "env_House_uv_publish"
    assert _pp.collection_publish_usd_basename(blend, "house1") == "env_House_uv_publish_House1"
    assert _pp.collection_publish_usd_basename(blend, "house _2") == "env_House_uv_publish_House2"
    assert _pp.collection_publish_usd_basename(blend, "Geo_Helen") == "env_House_uv_publish_GeoHelen"


def test_collection_slug_joins_words_with_capitals():
    assert _pp.sanitize_collection_slug("  House _2  ") == "House2"
    assert _pp.sanitize_collection_slug("Geo_Helen") == "GeoHelen"
    assert _pp.sanitize_collection_slug("geo helen") == "GeoHelen"
    assert _pp.sanitize_collection_slug("HelenWhale") == "HelenWhale"
    assert _pp.sanitize_collection_slug("___") == "Collection"


def test_collection_publish_usd_basename_single_collection_has_no_slug():
    blend = Path(
        r"D:\proj\01_assets\_characters\char_Helen"
        r"\01_modelling\03_uv\blender\work\char_Helen_uv_v019_clean.blend"
    )
    assert (
        _pp.collection_publish_usd_basename(blend, "Geo_Helen", only_collection=True)
        == "char_Helen_uv_publish"
    )


def test_asset_name_from_retopo_blend_filename():
    blend = Path(
        r"D:\Dropbox\Job\260425_grn_vp94\01_assets\_characters\char_Kahlii"
        r"\01_modelling\02_retopo\blender\work\char_Kahlii_retopo_v005.blend"
    )
    assert _pp.asset_name_from_scene(blend) == "char_Kahlii"
    assert _pp.asset_name_from_blend_stem("char_Kahlii_retopo_v005", "retopo") == "char_Kahlii"
    assert _pp.asset_name_from_blend_stem("char_Kahlii_retopo_v005") == "char_Kahlii"


def test_asset_name_from_stem_without_pipeline_path():
    assert _pp.asset_name_from_blend_stem("prop_Table_uv_v002", "uv") == "prop_Table"
    assert _pp.asset_name_from_scene(Path(r"C:\temp\prop_Table_uv_v002.blend")) == "prop_Table"


def test_version_folder_and_auto_next():
    root = Path(r"D:\proj\01_assets\_characters\char_A\01_modelling\02_retopo\publish")
    assert _pp.version_folder_from_number(3) == "v003"
    assert _pp.auto_next_version_number(root) == 1


def test_blend_base_stem_strips_version_suffix():
    assert _pp.blend_base_stem("char_Kahlii_retopo_v005") == "char_Kahlii_retopo"
    assert _pp.blend_base_stem("char_Kahlii_retopo_v005_layout") == "char_Kahlii_retopo"
    assert _pp.blend_base_stem("char_Kahlii_retopo") == "char_Kahlii_retopo"
    assert _pp.version_number_from_blend_stem("char_Kahlii_retopo_v005") == 5
    assert _pp.version_number_from_blend_stem("char_Kahlii_retopo_v005_layout") == 5
    assert _pp.description_from_blend_stem("char_Kahlii_retopo_v005_layout") == "layout"
    assert _pp.version_number_from_blend_stem("char_Kahlii_retopo") is None


def test_build_blend_save_filename_with_description():
    assert _pp.build_blend_save_filename("char_Anim", 4, "layout pass") == "char_Anim_v004_layout_pass.blend"
    assert _pp.build_blend_save_filename("char_Anim", 4, "") == "char_Anim_v004.blend"


def test_preview_next_blend_version_uses_latest_in_folder(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    current = work / "char_Zephys_anim_v002.blend"
    current.write_text("blend", encoding="utf-8")
    (work / "char_Zephys_anim_v001.blend").write_text("old", encoding="utf-8")
    (work / "char_Zephys_anim_v004_layout.blend").write_text("other", encoding="utf-8")

    ok, num, err = _pp.preview_next_blend_version(current)
    assert ok, err
    assert num == 5


def test_version_number_taken_ignores_description(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "char_Zephys_anim_v004_noteA.blend").write_text("a", encoding="utf-8")
    current = work / "char_Zephys_anim_v003.blend"
    current.write_text("blend", encoding="utf-8")
    assert _pp.version_number_taken(work, "char_Zephys_anim", 4)
    assert not _pp.version_number_taken(work, "char_Zephys_anim", 5)


def test_next_blend_save_path_with_description(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    current = work / "char_Zephys_anim.blend"
    current.write_text("blend", encoding="utf-8")

    ok, path, err = _pp.next_blend_save_path(current, "blockedCam")
    assert ok, err
    assert path.endswith("char_Zephys_anim_v001_blockedCam.blend")


def test_next_blend_save_path_increments_in_work_folder(tmp_path):
    work = tmp_path / "blender" / "work"
    work.mkdir(parents=True)
    current = work / "char_Zephys_anim_v002.blend"
    current.write_text("blend", encoding="utf-8")
    (work / "char_Zephys_anim_v001.blend").write_text("old", encoding="utf-8")

    ok, path, err = _pp.next_blend_save_path(current)
    assert ok, err
    assert path.endswith("char_Zephys_anim_v003.blend")


def test_next_blend_save_path_first_version(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    current = work / "char_Zephys_anim.blend"
    current.write_text("blend", encoding="utf-8")

    ok, path, err = _pp.next_blend_save_path(current)
    assert ok, err
    assert path.endswith("char_Zephys_anim_v001.blend")


def test_blend_path_with_version_description(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    current = work / "char_Zephys_anim_v002_layout.blend"
    current.write_text("blend", encoding="utf-8")

    ok, path, err = _pp.blend_path_with_version_description(current, "blockedCam")
    assert ok, err
    assert path.endswith("char_Zephys_anim_v002_blockedCam.blend")

    ok, path, err = _pp.blend_path_with_version_description(current, "")
    assert ok, err
    assert path.endswith("char_Zephys_anim_v002.blend")


def test_blend_path_with_version_description_requires_version_suffix(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    current = work / "char_Zephys_anim.blend"
    current.write_text("blend", encoding="utf-8")

    ok, path, err = _pp.blend_path_with_version_description(current, "note")
    assert not ok
    assert not path
    assert "version suffix" in err.lower()


def test_next_blend_save_path_requires_saved_file():
    ok, path, err = _pp.next_blend_save_path(Path(""))
    assert not ok
    assert not path
    assert err


def test_publish_version_from_scene_file_follows_work_version():
    anim = Path(r"D:\p\02_shots\sh002\01_anim\blender\work\sh002_anim_v003.blend")
    assert _pp.publish_version_from_scene_file(anim) == 3
    note = Path(r"D:\p\01_assets\_characters\char_Helen\01_modelling\03_uv\blender\work\char_Helen_uv_v005_note.blend")
    assert _pp.publish_version_from_scene_file(note) == 5


def test_publish_version_from_scene_file_none_without_valid_suffix():
    assert _pp.publish_version_from_scene_file(Path("sh002_anim.blend")) is None
    assert _pp.publish_version_from_scene_file(Path("sh002_anim_v000.blend")) is None
    assert _pp.publish_version_from_scene_file(None) is None


_PROJECT = r"D:\Dropbox\Job\260826_grn_vp97"


def _p(rel: str) -> Path:
    return Path(_PROJECT + "\\" + rel)


def test_department_from_scene_path():
    assert _pp.department_from_scene(
        _p(r"01_assets\_characters\char_Ata\01_modelling\03_uv\blender\work\char_Ata_uv_v001.blend")
    ) == "MODEL"
    assert _pp.department_from_scene(
        _p(r"01_assets\_characters\char_Ata\02_rigging\02_build_rig\blender\work\char_Ata_rig_v009.blend")
    ) == "RIG"
    assert _pp.department_from_scene(
        _p(r"02_shots\sh025\01_anim\blender\work\sh025_anim_v003.blend")
    ) == "ANIM"
    assert _pp.department_from_scene(
        _p(r"01_assets\_characters\char_Ata\06_anim\blender\work\char_Ata_anim_v001.blend")
    ) == "ANIM"
    assert _pp.department_from_scene(
        _p(r"02_shots\sh011\02_fx\crowd\blender\work\sh011_crowd_v003.blend")
    ) == "FX"
    assert _pp.department_from_scene(Path(r"C:\temp\untitled.blend")) is None
    assert _pp.department_from_scene(None) is None


def test_rig_publish_target_from_work_file():
    blend = _p(r"01_assets\_characters\char_Ata\02_rigging\02_build_rig\blender\work\char_Ata_rig_v009.blend")
    root = _pp.resolve_rig_publish_root_from_scene(blend)
    assert root is not None
    assert root.parts[-3:] == ("02_rigging", "02_build_rig", "publish")
    assert _pp.rig_publish_basename(blend) == "char_Ata_rig_publish"


def test_rig_publish_target_needs_a_rigging_task_folder():
    assert _pp.resolve_rig_publish_root_from_scene(
        _p(r"01_assets\_characters\char_Ata\02_rigging\char_Ata_rig_v001.blend")
    ) is None
    assert _pp.resolve_rig_publish_root_from_scene(
        _p(r"01_assets\_characters\char_Ata\01_modelling\03_uv\blender\work\a.blend")
    ) is None


def test_rig_publish_file_is_found_by_the_rig_library():
    """The name the rig publish writes is the one Anim > Link scans for."""
    name = _pp.rig_publish_basename(
        _p(r"01_assets\_characters\char_Ata\02_rigging\02_build_rig\blender\work\char_Ata_rig_v009.blend")
    )
    s = name.lower()
    assert "_rig_" in s and "_publish" in s


def test_publish_collection_names():
    assert _pp.is_publish_collection_name("CHAR_ATA_RIG_PUBLISH")
    assert _pp.is_publish_collection_name("CHAR_HELEN_RIG-PUBLISH")
    assert _pp.is_publish_collection_name("Rig_char_Ata_publish")
    assert not _pp.is_publish_collection_name("character1_rig")
    assert not _pp.is_publish_collection_name("publisher_notes")
    assert not _pp.is_publish_collection_name("")
