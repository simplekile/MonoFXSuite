"""
Crowd USD publish, the part without Blender (pxr only, no bpy): paths, names, axis change, stage.

A crowd is Geometry Nodes schools (Instance on Points) whose instances swap prototype (pose
``p###``) per frame. File > Export > USD cannot publish that: it writes a new prim per frame, each
with one time sample and no visibility, so every frame's fish show at once (sh011: 34,022 prims,
22,305 meshes). The publish is a PointInstancer instead (``docs/architecture/crowd_usd_publish.md``):

    /_protos            class prim, every pose exported once (mesh, material, UV)
    /_materials         the materials those poses use
    /Geo/<School>       PointInstancer: ids / positions / orientations / scales / protoIndices per frame

``crowd_usd_ops.py`` reads the scene and runs Blender's exporter; this module composes the stage, so
its tests run with pxr alone (hython). ``pxr`` is imported inside the functions that need it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

HIERARCHY_ROOT = "Geo"
PROTOS_ROOT = "/_protos"
MATERIALS_ROOT = "/_materials"
PUBLISH_SUFFIX = "_publish.usd"

_WORK_FILE_RE = re.compile(r"^(?P<base>.+)_v(?P<ver>\d+)\.blend$", re.IGNORECASE)

# One instance of one frame: (persistent id, prototype object name, 4x4 world matrix as rows)
Instance = Tuple[int, str, Sequence[Sequence[float]]]
# school object name -> frame -> instances
CrowdData = Dict[str, Dict[int, List[Instance]]]


class CrowdPublishError(RuntimeError):
    """A reason the crowd cannot be published, worded for the artist."""


def usd_name(name: str) -> str:
    """A Blender name as a USD prim name (anything but letters, digits, ``_`` becomes ``_``)."""
    out = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not out or out[0].isdigit():
        out = "_" + out
    return out


def check_unique_names(names: Iterable[str]) -> None:
    """Two objects whose USD names collide would overwrite each other's prim."""
    seen: Dict[str, str] = {}
    for n in names:
        key = usd_name(n)
        if key in seen and seen[key] != n:
            raise CrowdPublishError(
                f"'{seen[key]}' and '{n}' both become the USD name '{key}'. Rename one of them."
            )
        seen[key] = n


@dataclass(frozen=True)
class PublishTarget:
    out_path: Path
    version: str  # "v003"
    base: str  # "sh011_crowd"


def resolve_publish_target(blend_path: str) -> PublishTarget:
    """``<dept>/blender/work/<name>_vNNN.blend`` -> ``<dept>/publish/vNNN/<name>_publish.usd``."""
    if not str(blend_path or "").strip():
        raise CrowdPublishError("Save the crowd work file first.")
    p = Path(blend_path)
    m = _WORK_FILE_RE.match(p.name)
    if not m:
        raise CrowdPublishError(
            f"'{p.name}' has no version. Save the work file as <name>_vNNN.blend (e.g. sh011_crowd_v003.blend)."
        )
    work = p.parent
    dcc = work.parent
    if work.name.casefold() != "work" or dcc.name.casefold() != "blender":
        raise CrowdPublishError(
            "The work file must be in <department>/blender/work/ "
            "(e.g. 02_shots/sh011/02_fx/crowd/blender/work/sh011_crowd_v003.blend)."
        )
    dept = dcc.parent
    version = "v" + m.group("ver").zfill(3)
    base = m.group("base")
    return PublishTarget(dept / "publish" / version / f"{base}{PUBLISH_SUFFIX}", version, base)


def instance_transform(rows: Sequence[Sequence[float]]):
    """Blender world matrix (rows, Z-up) -> ``(position, orientation, scale, flipped)`` in USD Y-up.

    Blender's (x, y, z) becomes USD's (x, z, -y) (row-vector convention, forward -Z). ``flipped``
    is True for a mirrored matrix (determinant < 0), whose orientation cannot be exact.
    """
    from pxr import Gf

    m = Gf.Matrix4d(*[rows[c][r] for r in range(4) for c in range(4)]) * _axis_matrix()
    scale = Gf.Vec3f(
        Gf.Vec3d(*m[0][:3]).GetLength(),
        Gf.Vec3d(*m[1][:3]).GetLength(),
        Gf.Vec3d(*m[2][:3]).GetLength(),
    )
    q = m.RemoveScaleShear().ExtractRotationQuat()
    orient = Gf.Quath(float(q.GetReal()), *[float(x) for x in q.GetImaginary()])
    return Gf.Vec3f(m.ExtractTranslation()), orient, scale, m.GetDeterminant3() < 0


def _axis_matrix():
    from pxr import Gf

    return Gf.Matrix4d(1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1)


def compose(
    data: CrowdData,
    protos: Sequence[str],
    src_path: str,
    out_path: str,
    f0: int,
    f1: int,
    fps: float,
) -> List[str]:
    """Write the crowd stage to ``out_path``; ``src_path`` is the prototypes' own export.

    ``src_path`` holds each prototype at ``/<usd name>`` and the materials at ``/_materials``
    (Blender's ``wm.usd_export`` of the posed meshes). Returns warnings (mirrored matrices).
    """
    from pxr import Gf, Sdf, Usd, UsdGeom, Vt

    check_unique_names(protos)
    check_unique_names(list(data))
    src = Sdf.Layer.FindOrOpen(src_path)
    if src is None:
        raise CrowdPublishError(f"The prototype export is missing: {src_path}")
    stage = Usd.Stage.CreateNew(out_path)
    dst = stage.GetRootLayer()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    stage.SetTimeCodesPerSecond(fps)
    stage.SetFramesPerSecond(fps)
    stage.SetStartTimeCode(f0)
    stage.SetEndTimeCode(f1)
    Sdf.CreatePrimInLayer(dst, PROTOS_ROOT).specifier = Sdf.SpecifierClass
    if src.GetPrimAtPath(MATERIALS_ROOT):
        Sdf.CopySpec(src, MATERIALS_ROOT, dst, MATERIALS_ROOT)
    for name in map(usd_name, protos):
        if not src.GetPrimAtPath("/" + name):
            raise CrowdPublishError(f"Prototype '{name}' is not in the prototype export.")
        Sdf.CopySpec(src, "/" + name, dst, f"{PROTOS_ROOT}/{name}")
        spec = dst.GetPrimAtPath(f"{PROTOS_ROOT}/{name}")
        # the transform lives in the instance, not in the prototype
        for attr in [a for a in spec.properties.keys() if a.startswith("xformOp")]:
            spec.RemoveProperty(spec.properties[attr])
    geo = UsdGeom.Xform.Define(stage, "/" + HIERARCHY_ROOT)
    stage.SetDefaultPrim(geo.GetPrim())

    warnings: List[str] = []
    for school, frames in data.items():
        name = usd_name(school)
        base = f"/{HIERARCHY_ROOT}/{name}"
        pi = UsdGeom.PointInstancer.Define(stage, base)
        used = sorted({usd_name(pn) for lst in frames.values() for _, pn, _ in lst})
        index = {p: i for i, p in enumerate(used)}
        for p in used:
            stage.DefinePrim(f"{base}/Prototypes/{p}").GetReferences().AddInternalReference(f"{PROTOS_ROOT}/{p}")
        pi.CreatePrototypesRel().SetTargets([Sdf.Path(f"{base}/Prototypes/{p}") for p in used])
        flipped = 0
        for frame, lst in frames.items():
            ids, pos, ori, scl, pid = [], [], [], [], []
            for inst_id, proto, rows in sorted(lst, key=lambda t: t[0]):
                t, q, s, flip = instance_transform(rows)
                flipped += flip
                ids.append(inst_id)
                pos.append(t)
                ori.append(q)
                scl.append(s)
                pid.append(index[usd_name(proto)])
            tc = float(frame)
            pi.CreateIdsAttr().Set(Vt.Int64Array(ids), tc)
            pi.CreatePositionsAttr().Set(Vt.Vec3fArray(pos), tc)
            pi.CreateOrientationsAttr().Set(Vt.QuathArray(ori), tc)
            pi.CreateScalesAttr().Set(Vt.Vec3fArray(scl), tc)
            pi.CreateProtoIndicesAttr().Set(Vt.IntArray(pid), tc)
        if flipped:
            warnings.append(f"{school}: {flipped} mirrored instance matrices (orientation may be off)")
    dst.Save()
    return warnings
