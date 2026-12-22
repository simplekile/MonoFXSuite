"""Auto Material: fill empty mtlximage colorspace from the texture filename (no Houdini runtime)."""

from __future__ import annotations

import pytest

from apps.houdini import solaris_adapter as sa
from tools.fx.auto_material.logic import auto_parse, colorspace_from_filename, scan_and_group


@pytest.mark.parametrize(
    "path, expected",
    [
        ("tex/char_Helen_texturing_v010_textures/M_char_Head_Color_ACEScg.<UDIM>.exr", "ACEScg"),
        ("M_char_Head_Roughness_Raw.<UDIM>.exr", "Raw"),
        ("M_char_Head_Color_ACEScg.1001.exr", "ACEScg"),
        ("M_char_Head_Color_ACEScg.%(UDIM)d.exr", "ACEScg"),
        ("D:\\tex\\M_char_Head_Normal_Raw.<UDIM>.exr", "Raw"),
        ("M_char_Head_Color_ACEScg.exr", "ACEScg"),
        ("single.exr", None),
        ("", None),
    ],
)
def test_colorspace_from_filename(path, expected):
    assert colorspace_from_filename(path) == expected


# Monos Painter calls base colour "Color", which only the generic naming knows: the colour space
# in the name still has to win over the slot's default (sRGB).
@pytest.mark.parametrize(
    "filename, slot, colorspace, token",
    [
        ("M_char_Body_Color_ACEScg.1001.exr", "base_color", "ACEScg", "ACEScg"),
        ("M_char_Body_Color_sRGB.1001.png", "base_color", "sRGB", "srgb_texture"),
        ("M_char_Body_Color_Linear.1001.exr", "base_color", "Linear", "lin_rec709"),
        ("M_char_Body_Color.1001.png", "base_color", None, "srgb_texture"),
        ("M_char_Body_BaseColor_ACEScg.1001.exr", "base_color", "ACEScg", "ACEScg"),
        ("M_char_Body_CoatColor_ACEScg.1001.exr", "coat_color", "ACEScg", "ACEScg"),
        # A last word that is not a colour space is not one (publish.json may still give it)
        ("body_color_4k.png", "base_color", None, "srgb_texture"),
        ("body_sss.png", "subsurface", None, "Raw"),
    ],
)
def test_colour_space_of_the_name_wins(filename, slot, colorspace, token):
    r = auto_parse(filename)
    assert (r.slot, r.colorspace) == (slot, colorspace)
    assert sa.colorspace_token_for_slot(r.slot, r.colorspace) == token


def test_painter_color_map_groups_with_its_set_and_keeps_its_space(tmp_path):
    for name in ("Color_ACEScg.1001.exr", "Roughness_Raw.1001.exr"):
        (tmp_path / f"M_char_Body_{name}").write_bytes(b"")
    groups, unmatched = scan_and_group(str(tmp_path))
    assert unmatched == [] and list(groups) == ["M_char_Body"]
    assert groups["M_char_Body"].slots["base_color"].colorspace == "ACEScg"


class _Parm:
    def __init__(self, value):
        self.value = value

    def eval(self):
        return self.value

    def set(self, value):
        self.value = value


class _Type:
    def __init__(self, name):
        self._name = name

    def name(self):
        return self._name


class _Node:
    def __init__(self, name, type_name="mtlximage", file="", colorspace=""):
        self._name = name
        self._type = _Type(type_name)
        self._parms = {"file": _Parm(file), "filecolorspace": _Parm(colorspace)}
        self._children = []

    def name(self):
        return self._name

    def type(self):
        return self._type

    def parm(self, name):
        return self._parms.get(name)

    def setParms(self, mapping):
        for k, v in mapping.items():
            self._parms[k].set(v)

    def allSubChildren(self):
        return list(self._children)

    @property
    def colorspace(self):
        return self._parms["filecolorspace"].value


def _lib(*nodes):
    root = _Node("lib", type_name="materiallibrary")
    root._children = list(nodes)
    return root


def test_fix_sets_empty_from_suffix():
    color = _Node("baseColor_image", file="x/M_Head_Color_ACEScg.<UDIM>.exr")
    rough = _Node("specularRoughness_image", file="x/M_Head_Roughness_Raw.<UDIM>.exr")
    result = sa.fix_empty_texture_colorspaces(_lib(color, rough))
    assert color.colorspace == "ACEScg"
    assert rough.colorspace == "Raw"
    assert result["fixed"] == 2
    assert result["unresolved"] == []


def test_fix_never_overwrites_existing_value():
    keep = _Node("tex_coat_color", file="x/M_Head_CoatColor_ACEScg.<UDIM>.exr", colorspace="srgb_texture")
    result = sa.fix_empty_texture_colorspaces(_lib(keep))
    assert keep.colorspace == "srgb_texture"
    assert result["fixed"] == 0
    assert result["already_set"] == 1


def test_fix_reports_unresolvable_and_leaves_them_empty():
    odd = _Node("mystery_image", file="x/mystery.exr")
    result = sa.fix_empty_texture_colorspaces(_lib(odd))
    assert odd.colorspace == ""
    assert result["fixed"] == 0
    assert result["unresolved"] == ["mystery_image"]


def test_fix_ignores_non_image_nodes():
    other = _Node("standard_surface", type_name="mtlxstandard_surface")
    result = sa.fix_empty_texture_colorspaces(_lib(other))
    assert result == {"fixed": 0, "already_set": 0, "unresolved": []}
