"""Static checks of the MonoFX Motion Blur Fuse (apps/fusion/Fuses/MonoFX_MotionBlur.fuse).

Fusion compiles the Lua and the DCTL only when the tool runs, so a missing parameter or a kernel name
typo shows up as a black image in a comp. These catch that without Fusion (same checks as MonoFX DOF's).
Rendering checks: tests/fusion/accept_motion_blur.py.
"""
import re
from pathlib import Path

FUSE = Path(__file__).resolve().parents[1] / "apps" / "fusion" / "Fuses" / "MonoFX_MotionBlur.fuse"


def _text():
    return FUSE.read_text(encoding="utf-8")


def _block(name):
    m = re.search(name + r"\s*=\s*\[\[(.*?)\]\]", _text(), re.S)
    assert m, name
    return m.group(1)


def _struct_fields():
    return re.findall(r"^\s*(?:int|float)\s+(\w+)\s*;", _block("MbParams"), re.M)


def test_every_kernel_param_is_set_in_process():
    lua_params = re.search(r"local params = \{(.*?)\n\t\}", _text(), re.S).group(1)
    set_keys = set(re.findall(r"^\s*(\w+)\s*=", lua_params, re.M))
    fields = set(_struct_fields())
    assert fields == set_keys, (fields - set_keys, set_keys - fields)


def test_kernels_run_by_process_exist():
    kernels = set(re.findall(r"__KERNEL__ void (\w+)\(", _block("MbKernels")))
    used = set(re.findall(r'run\(req, "(\w+)"', _text()))
    assert used and used <= kernels, used - kernels


def test_kernel_texture_names_match_inputs():
    src = _block("MbKernels")
    calls = re.findall(r'run\(req, "(\w+)", \{(.*?)\}, \w+, params\)', _text())
    assert calls
    for kernel, inputs in calls:
        names = re.findall(r'\{ "(\w+)"', inputs)
        sig = re.search(r"__KERNEL__ void " + kernel + r"\((.*?)\)", src, re.S).group(1)
        textures = re.findall(r"__TEXTURE2D__ (\w+)", sig)
        assert names == textures, (kernel, names, textures)


def test_only_documented_dctl_math():
    # Fusion's DCTL names (Fuse manual, "DCTL Processing"): _floorf, not _floor.
    src = _block("MbKernels")
    assert not re.search(r"\b_floor\(", src)
    assert not re.search(r"\b_ceil\(", src)


def test_no_input_shares_a_control_nest_id():
    text = _text()
    nests = set(re.findall(r'BeginControlNest\("[^"]*", "(\w+)"', text))
    inputs = re.findall(r'AddInput\("[^"]*", "(\w+)"', text)
    assert inputs and not nests & set(inputs), nests & set(inputs)
    assert len(inputs) == len(set(inputs))


def test_image_inputs_in_order():
    ids = re.findall(r'AddInput\("[^"]*", "(\w+)", \{\s*LINKID_DataType = "Image",\s*LINK_Main = (\d)', _text())
    assert ids == [("Image", "1"), ("Vectors", "2"), ("Depth", "3")], ids


def test_watched_inputs_ask_for_notify_changed():
    # Fusion calls NotifyChanged only for inputs created with INP_DoNotifyChanged = true: without it,
    # switching "Shutter as in" in the Inspector changed nothing (Fusion 21.2, 2026-12-03).
    text = _text()
    for var, inp_id in (("InShutterForm", "ShutterForm"), ("InVectorType", "VectorType")):
        m = re.search(var + r' = combo_input\([^\n]*"' + inp_id + r'".*?\n\t*(?:\{[^\n]*\}\)|\}, \{[^\n]*\}\))', text, re.S)
        assert m and "INP_DoNotifyChanged = true" in m.group(0), inp_id


def test_kernel_names_unique_across_fuses():
    # Fusion keeps compiled DCTL kernels by name across tools: with MonoFX DOF upstream (its own
    # GatherKernel compiled first) the Motion Blur's gather ran DOF's kernel and Fusion aborted (2026-12-04).
    mine = set(re.findall(r"__KERNEL__ void (\w+)\(", _block("MbKernels")))
    assert all(n.startswith("MonoFXMB_") for n in mine), mine
    for other in FUSE.parent.glob("*.fuse"):
        if other != FUSE:
            theirs = set(re.findall(r"__KERNEL__ void (\w+)\(", other.read_text(encoding="utf-8")))
            assert not mine & theirs, (other.name, mine & theirs)
