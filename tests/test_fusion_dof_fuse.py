"""Static checks of the MonoFX DOF Fuse (apps/fusion/Fuses/MonoFX_DOF.fuse).

Fusion compiles the Lua and the DCTL only when the tool runs, so a missing parameter or a
kernel name typo shows up as a black image in a comp. These tests catch that without Fusion.
Rendering checks: docs/architecture/fusion_dof.md.
"""
import re
from pathlib import Path

FUSE = Path(__file__).resolve().parents[1] / "apps" / "fusion" / "Fuses" / "MonoFX_DOF.fuse"


def _text():
    return FUSE.read_text(encoding="utf-8")


def _block(name):
    m = re.search(name + r"\s*=\s*\[\[(.*?)\]\]", _text(), re.S)
    assert m, name
    return m.group(1)


def _struct_fields():
    return re.findall(r"^\s*(?:int|float)\s+(\w+)\s*;", _block("DofParams"), re.M)


def test_every_kernel_param_is_set_in_process():
    lua_params = re.search(r"local params = \{(.*?)\n\t\}", _text(), re.S).group(1)
    set_keys = set(re.findall(r"^\s*(\w+)\s*=", lua_params, re.M))
    fields = set(_struct_fields())
    assert fields == set_keys, (fields - set_keys, set_keys - fields)


def test_kernels_run_by_process_exist():
    kernels = set(re.findall(r"__KERNEL__ void (\w+)\(", _block("DofKernels")))
    used = set(re.findall(r'run\(req, "(\w+)"', _text()))
    assert used and used <= kernels, used - kernels


def test_kernel_texture_names_match_inputs():
    src = _block("DofKernels")
    for kernel, inputs in re.findall(r'run\(req, "(\w+)", \{(.*?)\}, \w+, params\)', _text()):
        names = re.findall(r'\{ "(\w+)"', inputs)
        sig = re.search(r"__KERNEL__ void " + kernel + r"\((.*?)\)", src, re.S).group(1)
        textures = re.findall(r"__TEXTURE2D__ (\w+)", sig)
        assert names == textures, (kernel, names, textures)


def test_only_documented_dctl_math():
    # Fusion's DCTL names (Fuse manual, "DCTL Processing"): _floorf, not _floor.
    src = _block("DofKernels")
    assert not re.search(r"\b_floor\(", src)
    assert not re.search(r"\b_ceil\(", src)


def test_no_input_shares_a_control_nest_id():
    # An input whose ID is a control nest's ID is never connected: the Iris image input read nil.
    text = _text()
    nests = set(re.findall(r'BeginControlNest\("[^"]*", "(\w+)"', text))
    inputs = re.findall(r'AddInput\("[^"]*", "(\w+)"', text)
    assert nests and not nests & set(inputs), nests & set(inputs)
    assert len(inputs) == len(set(inputs))


def test_controls_name_no_other_plugin():
    # The user's call (2026-12-03): controls say what they do (Physical Lens / Manual Range), not
    # which plugin they imitate.
    text = _text()
    labels = re.findall(r'AddInput\("([^"]*)"', text) + re.findall(r'CCS_AddString = "([^"]*)"', text)
    labels += re.findall(r'BeginControlNest\("([^"]*)"', text)
    bad = [s for s in labels if "Frischluft" in s or s.startswith("FL ")]
    assert labels and not bad, bad


def test_swirl_widens_the_search():
    # A swirled bokeh is up to 1 + Swirl longer along its circle: the gather's reach and the CoC search
    # radius must grow with it, or the corners' bokeh are cut off.
    text = _text()
    assert re.search(r"reach = \(.*\) \* \(1 \+ InSwirl:GetValue\(req\)\.Value\)", text)
    assert re.search(r"searchR = math\.ceil\([^\n]*\n\s*\* \(1 \+ InSwirl:GetValue\(req\)\.Value\)\)", text)


def test_bokeh_map_view():
    # View 4 / 5 run BokehMapKernel, which has the gather's lens effects (a copy of its geometry).
    text = _text()
    assert '"Bokeh Map (behind focus)"' in text and '"Bokeh Map (in front)"' in text
    assert re.search(r'if view == 4 or view == 5 then\s+[^\n]*\n\s+if not run\(req, "BokehMapKernel"', text)
    kern = _block("DofKernels")
    body = kern[kern.index("void BokehMapKernel"):kern.index("void GatherKernel")]
    for name in ("params->swirl", "params->catEye", "params->flipFront", "params->ca", "mfx_kw("):
        assert name in body, name


def test_installer_ships_the_fuses():
    # The Setup copies every Fuse of the suite into Fusion Studio's UserData:Fuses, behind the Fusion
    # component, listed only when Fusion is on the PC.
    iss = (FUSE.parents[3] / "build" / "installer" / "MonoFXSuite.iss").read_text(encoding="utf-8-sig")
    assert (r'Source: "..\..\apps\fusion\Fuses\*.fuse"; '
            r'DestDir: "{userappdata}\Blackmagic Design\Fusion\Fuses"') in iss
    assert re.search(r'Name: "fusion";[^\n]*Check: IsFusionPresent', iss)
    assert "function IsFusionPresent: Boolean;" in iss
    assert re.search(r'Fusion\\Fuses"; Flags: ignoreversion; Components: fusion\s*$', iss, re.M)
