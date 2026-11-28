"""Crowd USD publish (``crowd_usd_cache.py``): paths, names, Blender -> USD axes, the composed stage.

The stage tests need pxr: run them with hython (pytest skips them without it).
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_path = _ROOT / "tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/crowd_usd_cache.py"
_spec = importlib.util.spec_from_file_location("crowd_usd_cache", _path)
assert _spec and _spec.loader
cc = importlib.util.module_from_spec(_spec)
sys.modules["crowd_usd_cache"] = cc  # dataclasses look the module up
_spec.loader.exec_module(cc)

try:
    import pxr  # noqa: F401

    HAS_PXR = True
except ImportError:  # pragma: no cover
    HAS_PXR = False
needs_pxr = pytest.mark.skipif(not HAS_PXR, reason="pxr not available (run with hython)")

_WORK = r"D:\proj\02_shots\sh011\02_fx\crowd\blender\work"


def test_usd_name_replaces_bad_characters():
    assert cc.usd_name("p001") == "p001"
    assert cc.usd_name("School.Tuna 01") == "School_Tuna_01"
    assert cc.usd_name("001") == "_001"


def test_duplicate_usd_names_are_refused():
    cc.check_unique_names(["p001", "p002", "p001"])
    with pytest.raises(cc.CrowdPublishError, match="p_1"):
        cc.check_unique_names(["p.1", "p 1", "p_1"])


def test_publish_target_from_work_file():
    t = cc.resolve_publish_target(_WORK + r"\sh011_crowd_v003.blend")
    assert t.version == "v003"
    assert t.base == "sh011_crowd"
    assert t.out_path == Path(r"D:\proj\02_shots\sh011\02_fx\crowd\publish\v003\sh011_crowd_publish.usd")


def test_publish_target_pads_the_version():
    assert cc.resolve_publish_target(_WORK + r"\a_v7.blend").version == "v007"


@pytest.mark.parametrize(
    "blend, word",
    [
        ("", "Save"),
        (_WORK + r"\sh011_crowd.blend", "version"),
        (r"D:\proj\sh011_crowd_v003.blend", "blender/work"),
        (r"D:\proj\crowd\blender\scenes\sh011_crowd_v003.blend", "blender/work"),
    ],
)
def test_publish_target_errors_say_why(blend, word):
    with pytest.raises(cc.CrowdPublishError, match=word):
        cc.resolve_publish_target(blend)


@needs_pxr
def test_translation_goes_from_z_up_to_y_up():
    pos, _, scale, flipped = cc.instance_transform(
        [[1, 0, 0, 1], [0, 1, 0, 2], [0, 0, 1, 3], [0, 0, 0, 1]]
    )
    assert tuple(round(x, 6) for x in pos) == (1.0, 3.0, -2.0)
    assert tuple(round(x, 6) for x in scale) == (1.0, 1.0, 1.0)
    assert not flipped


@needs_pxr
def test_rotation_about_blender_z_is_rotation_about_usd_y():
    from pxr import Gf

    c, s = math.cos(math.radians(90)), math.sin(math.radians(90))
    _, q, _, _ = cc.instance_transform([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
    quat = Gf.Quatd(float(q.GetReal()), Gf.Vec3d(*[float(x) for x in q.GetImaginary()]))
    # Blender +X turned 90 degrees about Z lands on Blender +Y = USD -Z
    out = Gf.Rotation(quat).TransformDir(Gf.Vec3d(1, 0, 0))
    assert tuple(round(x, 3) for x in out) == (0.0, 0.0, -1.0)


@needs_pxr
def test_scale_and_mirror_are_read():
    _, _, scale, flipped = cc.instance_transform([[2, 0, 0, 0], [0, 3, 0, 0], [0, 0, 4, 0], [0, 0, 0, 1]])
    assert sorted(round(x, 6) for x in scale) == [2.0, 3.0, 4.0]
    assert not flipped
    *_, flipped = cc.instance_transform([[-1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
    assert flipped


def _fake_proto_export(path: Path, names: list[str]) -> None:
    from pxr import Gf, Usd, UsdGeom

    stage = Usd.Stage.CreateNew(str(path))
    for n in names:
        mesh = UsdGeom.Mesh.Define(stage, "/" + n)
        mesh.AddTranslateOp().Set(Gf.Vec3d(5, 5, 5))
        mesh.CreatePointsAttr([(0, 0, 0), (1, 0, 0), (0, 1, 0)])
        mesh.CreateFaceVertexCountsAttr([3])
        mesh.CreateFaceVertexIndicesAttr([0, 1, 2])
    stage.DefinePrim("/_materials/M_fish", "Scope")
    stage.GetRootLayer().Save()


def _at(x, y, z):
    return [[1, 0, 0, x], [0, 1, 0, y], [0, 0, 1, z], [0, 0, 0, 1]]


@needs_pxr
def test_compose_writes_a_point_instancer_per_school(tmp_path):
    from pxr import Usd, UsdGeom

    src, out = tmp_path / "src.usd", tmp_path / "out.usd"
    _fake_proto_export(src, ["p001", "p002"])
    data = {
        "School.A": {
            0: [(7, "p002", _at(0, 0, 1)), (3, "p001", _at(1, 2, 3))],
            1: [(3, "p002", _at(1, 2, 4))],
        },
        "School_B": {0: [(1, "p001", _at(0, 0, 0))], 1: [(1, "p001", _at(0, 1, 0))]},
    }
    warnings = cc.compose(data, ["p001", "p002"], str(src), str(out), 0, 1, 30.0)
    assert warnings == []

    stage = Usd.Stage.Open(str(out))
    assert stage.GetDefaultPrim().GetName() == "Geo"
    assert UsdGeom.GetStageUpAxis(stage) == "Y"
    assert stage.GetTimeCodesPerSecond() == 30.0
    assert (stage.GetStartTimeCode(), stage.GetEndTimeCode()) == (0.0, 1.0)

    # prototypes: class prim, no transform left on the mesh, material kept
    from pxr import Sdf

    assert stage.GetPrimAtPath("/_protos").GetSpecifier() == Sdf.SpecifierClass
    mesh = UsdGeom.Mesh(stage.GetPrimAtPath("/_protos/p001"))
    assert mesh.GetOrderedXformOps() == []
    assert stage.GetPrimAtPath("/_materials/M_fish")

    # one PointInstancer per school, names made valid
    pi = UsdGeom.PointInstancer(stage.GetPrimAtPath("/Geo/School_A"))
    assert pi
    assert UsdGeom.PointInstancer(stage.GetPrimAtPath("/Geo/School_B"))
    assert [p.name for p in pi.GetPrototypesRel().GetTargets()] == ["p001", "p002"]

    # frame 0: instances sorted by id (3, 7), proto indices follow the used list, Y-up positions
    assert list(pi.GetIdsAttr().Get(0.0)) == [3, 7]
    assert list(pi.GetProtoIndicesAttr().Get(0.0)) == [0, 1]
    pos = [tuple(round(c, 5) for c in v) for v in pi.GetPositionsAttr().Get(0.0)]
    assert pos == [(1.0, 3.0, -2.0), (0.0, 1.0, 0.0)]
    # frame 1: another pose for id 3, one instance
    assert list(pi.GetIdsAttr().Get(1.0)) == [3]
    assert list(pi.GetProtoIndicesAttr().Get(1.0)) == [1]
    assert pi.GetPositionsAttr().GetTimeSamples() == [0.0, 1.0]


@needs_pxr
def test_compose_prototype_prims_reference_the_class_prims(tmp_path):
    from pxr import Usd, UsdGeom

    src, out = tmp_path / "src.usd", tmp_path / "out.usd"
    _fake_proto_export(src, ["p001"])
    cc.compose({"S": {0: [(0, "p001", _at(0, 0, 0))]}}, ["p001"], str(src), str(out), 0, 0, 24.0)
    stage = Usd.Stage.Open(str(out))
    proto = stage.GetPrimAtPath("/Geo/S/Prototypes/p001")
    assert proto.HasAuthoredReferences()
    assert proto.GetTypeName() == "Mesh" and UsdGeom.Mesh(proto)


@needs_pxr
def test_compose_reports_mirrored_matrices(tmp_path):
    src, out = tmp_path / "src.usd", tmp_path / "out.usd"
    _fake_proto_export(src, ["p001"])
    mirrored = [[-1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    warnings = cc.compose({"S": {0: [(0, "p001", mirrored)]}}, ["p001"], str(src), str(out), 0, 0, 24.0)
    assert len(warnings) == 1 and "mirrored" in warnings[0]


@needs_pxr
def test_compose_refuses_a_prototype_missing_from_the_export(tmp_path):
    src, out = tmp_path / "src.usd", tmp_path / "out.usd"
    _fake_proto_export(src, ["p001"])
    with pytest.raises(cc.CrowdPublishError, match="p009"):
        cc.compose({"S": {0: [(0, "p009", _at(0, 0, 0))]}}, ["p009"], str(src), str(out), 0, 0, 24.0)
