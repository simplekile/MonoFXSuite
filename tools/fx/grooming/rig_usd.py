"""MONO Grooming v0.4 W4: the hair rig written as UsdSkel at Publish (docs/plans/grooming_v0_4.md 5.4, block "W4 export").

No `hou`: the adapter reads the HDA's RIG_SKEL / RIG_SKIN into plain arrays and calls `write`. `pxr` is imported only by
`write` (Houdini and Blender carry it), so the array preparation is tested without it.

What spike S-SKEL found in Houdini's own UsdSkel (SOP Import UsdSkel Character) and why this module authors the file
itself instead: Houdini writes the Skeleton with purpose "guide" and visibility "invisible" (Blender's import then makes
no armature) and identity bind / rest transforms for every joint without skin weight (root, groups, controls, end
joints: Blender's rest 172 cm off). Here the Skeleton has neither, `bindTransforms` is every joint's world rest and
`restTransforms` its local rest, and `jointNames` holds the real names (joint paths cannot hold a dot).

Layout: `/hair_rig` (SkelRoot, the default prim) with `/hair_rig/skeleton` (Skeleton) and one Mesh a lock,
`/hair_rig/<bone base>` (the name the FBX gives the same mesh), bound to the skeleton (`primvars:skel:jointIndices /
jointWeights`, vertex, two influences at most), `primvars:st` (the texturing `uv`) and `primvars:groom_id` (both
texCoord2f, faceVarying), `primvars:lock_id` (int, vertex). Faces are written as Houdini's own USD export writes them
(each face reversed, right-handed: the loops the FBX gives Blender, so either file makes the same anim publish).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

SKEL_ROOT = "/hair_rig"
SKELETON = SKEL_ROOT + "/skeleton"
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def joint_token(name: str) -> str:
    """A bone name as a USD path element: its side's dot becomes "_" (`c_hair_root.x` -> `c_hair_root_x`). Reversible
    (every name ends `.l` / `.r` / `.x` and holds no other dot, S-SKEL); ValueError for a name that is not."""
    base, dot, side = name.rpartition(".")
    token = f"{base}_{side}" if dot else name
    if not dot or "." in base or side not in ("l", "r", "x") or not _IDENT.match(token):
        raise ValueError(f"bone name {name!r} cannot be a UsdSkel joint")
    return token


def joint_paths(bones) -> list[str]:
    """UsdSkel joint paths of `bones` (`rig.hierarchy`: parents first): "c_hair_root_x/c_hair_bang_grp_x/..."."""
    paths: dict[str, str] = {}
    out = []
    for b in bones:
        if b.parent is not None and b.parent not in paths:
            raise ValueError(f"{b.name}: its parent {b.parent} comes after it")
        tok = joint_token(b.name)
        path = f"{paths[b.parent]}/{tok}" if b.parent is not None else tok
        paths[b.name] = path
        out.append(path)
    if len(set(out)) != len(out):
        raise ValueError("two bones give one joint path")
    return out


def world_rest(bones) -> np.ndarray:
    """(n, 4, 4) row-vector matrices (USD's): rows X, Y (along the bone), Z, then the joint's place."""
    M = np.zeros((len(bones), 4, 4))
    for i, b in enumerate(bones):
        M[i, :3, :3] = np.asarray(b.axes, dtype=float)
        M[i, 3, :3] = np.asarray(b.position, dtype=float)
        M[i, 3, 3] = 1.0
    return M


def local_rest(bones, world: np.ndarray) -> np.ndarray:
    """Each joint's rest against its parent's: world @ inverse(parent's world) (row vectors)."""
    at = {b.name: i for i, b in enumerate(bones)}
    out = world.copy()
    for i, b in enumerate(bones):
        if b.parent is not None:
            out[i] = world[i] @ np.linalg.inv(world[at[b.parent]])
    return out


def _faces(face_counts, face_indices):
    counts = np.asarray(face_counts, dtype=np.int64)
    idx = np.asarray(face_indices, dtype=np.int64)
    if int(counts.sum()) != len(idx) or (counts < 1).any():
        raise ValueError("face counts do not add up to the face indices")
    return counts, idx


def usd_faces(face_counts, face_indices):
    """Houdini's polygons as USD faces, right-handed: each face reversed ([a, b, c, d] -> [d, c, b, a]). Houdini's own
    USD export writes [a, d, c, b], the same face from another corner; the full reversal is what the FBX gives Blender,
    so a rigger importing either file makes the same Blender loops and the anim publish the same faces (the point-order
    table's topology hash then holds for both; t143). Returns (counts, indices, order): `order[k]` is the Houdini vertex
    (position in `face_indices`) that USD vertex k came from, for faceVarying primvars."""
    counts, idx = _faces(face_counts, face_indices)
    order = np.empty(len(idx), dtype=np.int64)
    k = 0
    for n in counts:
        n = int(n)
        order[k:k + n] = np.arange(k + n - 1, k - 1, -1)
        k += n
    return counts, idx[order], order


def faces_after_anim(face_counts, face_indices):
    """The faces a Houdini SOP holds when it reads the anim publish of a mesh this tool exported, from the faces the
    rig mesh has in Houdini: each face from its last vertex ([a, b, c, d] -> [d, a, b, c]; same winding, another first
    corner). Measured on the chain ROP FBX Character Output -> Blender 5.2 FBX import (each face reversed) -> the
    add-on's anim USD cache (Blender's loops as they are) -> Houdini 22's USD Import (each face reversed from its first
    vertex): t143, Helen's 61 tubes, 12,200 faces of 12,200. The point-order table's topology hash is taken on these."""
    counts, idx = _faces(face_counts, face_indices)
    out = np.empty_like(idx)
    k = 0
    for n in counts:
        n = int(n)
        out[k] = idx[k + n - 1]
        out[k + 1:k + n] = idx[k:k + n - 1]
        k += n
    return counts, out


def skin_arrays(index_lists, weight_lists, capture_paths, joint_names, influences: int = 2):
    """Per point `influences` (joint index into `joint_names`, weight), as UsdSkel's vertex primvars want them: the
    weights of a point sorted heaviest first, padded with (0, 0). A capture path not among the joints, a point with no
    weight, a weight sum off 1 by more than 1e-5 or more influences than asked: ValueError (a publish says so)."""
    at = {n: i for i, n in enumerate(joint_names)}
    n = len(index_lists)
    J = np.zeros((n, influences), dtype=np.int32)
    W = np.zeros((n, influences), dtype=np.float32)
    for p, (ii, ww) in enumerate(zip(index_lists, weight_lists)):
        pairs = sorted(((float(w), capture_paths[int(i)]) for i, w in zip(ii, ww) if float(w) > 0.0), reverse=True)
        if not pairs:
            raise ValueError(f"rig mesh point {p} has no skin weight")
        if len(pairs) > influences:
            raise ValueError(f"rig mesh point {p} has {len(pairs)} influences, at most {influences}")
        if abs(sum(w for w, _ in pairs) - 1.0) > 1e-5:
            raise ValueError(f"rig mesh point {p}: its weights add up to {sum(w for w, _ in pairs):.6f}")
        for k, (w, name) in enumerate(pairs):
            if name not in at:
                raise ValueError(f"capture path {name!r} is not a joint of the skeleton")
            J[p, k], W[p, k] = at[name], w
    return J, W


@dataclass
class RigMesh:
    """One lock's tube as the adapter reads it from RIG_SKIN, Houdini's order and winding."""
    name: str
    points: np.ndarray            # (n, 3) scene units
    face_counts: np.ndarray
    face_indices: np.ndarray      # into this mesh's points
    uv: np.ndarray | None         # (vertices, 2) the texturing map, Houdini's vertex order
    groom_id: np.ndarray          # (vertices, 2)
    lock_id: np.ndarray           # (n,)
    joint_indices: np.ndarray     # (n, k)
    joint_weights: np.ndarray     # (n, k)


def write(path: str, bones, meshes, unit_cm: float, up_axis: str = "Y") -> None:
    """Write the rig USD to `path` (a new file; StagedFiles gives the temp name). `bones`: `rig.hierarchy(record)`."""
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdSkel, Vt

    names = [b.name for b in bones]
    paths = joint_paths(bones)
    world = world_rest(bones)
    local = local_rest(bones, world)
    stage = Usd.Stage.CreateNew(path)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y if up_axis == "Y" else UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, float(unit_cm) / 100.0)
    root = UsdSkel.Root.Define(stage, SKEL_ROOT)
    stage.SetDefaultPrim(root.GetPrim())
    skel = UsdSkel.Skeleton.Define(stage, SKELETON)
    mats = lambda A: Vt.Matrix4dArray([Gf.Matrix4d(*m.flatten().tolist()) for m in A])  # noqa: E731
    skel.CreateJointsAttr(Vt.TokenArray(paths))
    skel.CreateJointNamesAttr(Vt.TokenArray(names))
    skel.CreateBindTransformsAttr(mats(world))
    skel.CreateRestTransformsAttr(mats(local))
    for m in meshes:
        tok = m.name
        if not _IDENT.match(tok):
            raise ValueError(f"mesh name {tok!r} cannot be a USD prim name")
        counts, idx, order = usd_faces(m.face_counts, m.face_indices)
        mesh = UsdGeom.Mesh.Define(stage, f"{SKEL_ROOT}/{tok}")
        mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(np.asarray(m.points, dtype=np.float32)))
        mesh.CreateFaceVertexCountsAttr(Vt.IntArray.FromNumpy(counts.astype(np.int32)))
        mesh.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(idx.astype(np.int32)))
        mesh.CreateOrientationAttr(UsdGeom.Tokens.rightHanded)
        mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        lo, hi = np.asarray(m.points).min(axis=0), np.asarray(m.points).max(axis=0)
        mesh.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, lo)), Gf.Vec3f(*map(float, hi))]))
        pv = UsdGeom.PrimvarsAPI(mesh)
        for pname, values in (("st", m.uv), ("groom_id", m.groom_id)):
            if values is None:
                continue
            var = pv.CreatePrimvar(pname, Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.faceVarying)
            var.Set(Vt.Vec2fArray.FromNumpy(np.asarray(values, dtype=np.float32)[order]))
        pv.CreatePrimvar("lock_id", Sdf.ValueTypeNames.IntArray, UsdGeom.Tokens.vertex).Set(
            Vt.IntArray.FromNumpy(np.asarray(m.lock_id, dtype=np.int32)))
        bind = UsdSkel.BindingAPI.Apply(mesh.GetPrim())
        bind.CreateSkeletonRel().SetTargets([skel.GetPath()])
        k = int(np.asarray(m.joint_indices).shape[1])
        bind.CreateJointIndicesPrimvar(False, k).Set(Vt.IntArray.FromNumpy(
            np.asarray(m.joint_indices, dtype=np.int32).reshape(-1)))
        bind.CreateJointWeightsPrimvar(False, k).Set(Vt.FloatArray.FromNumpy(
            np.asarray(m.joint_weights, dtype=np.float32).reshape(-1)))
        bind.CreateGeomBindTransformAttr(Gf.Matrix4d(1.0))
    stage.GetRootLayer().Save()
