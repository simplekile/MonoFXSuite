"""
Read the subtools of a ZBrush ``.ztl`` without ZBrush: names, meshes, polypaint, UVs, polygroups.

Two users, one file:

- the add-on imports it for ``scan`` (chunk headers only, no numpy, milliseconds on a 1.4 GB file);
- ``ztl_import`` runs it as a script with Blender's own Python (``python -I ztl_reader.py ...``) to
  decode into flat ``.bin`` files. Decoding stays out of Blender's process: it takes seconds to
  minutes, and Blender 5.2.2 crashes at random when ``foreach_set`` reads numpy arrays.

The format is not documented; what is known, and how it was found: ``docs/architecture/ztl_import.md``.
No bpy here.
"""

from __future__ import annotations

import argparse
import json
import math
import mmap
import os
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Collection, Dict, Iterator, List, NamedTuple, Optional, Tuple

MAGIC = b"ZBrush File"
TAG = b"\x03\x80\x01\x00"  # opens every chunk: TAG, u16 type, u32 size (counted from TAG)
HEADER = 10

# Only these chunk types are the same in every version seen (2021.7 to 2023). The mesh block is 11 or
# 13, its vertex part 84, 85 or 91, so those are found by what they hold, never by their number.
T_ARRAY = 4
T_PACKED = 6
T_PARAMS = 10
T_NAME = 12
T_TOOL = 1004

FULL = 0  # ``cap`` value: the highest level
MAX_LEVELS = 12
REDUCE_OVER = 1.5  # a mesh is reduced only when it has this many times the faces asked for
UNPAINTED = 200  # grey (0-255) for vertices whose polypaint is exactly black: ZBrush's "not painted"

Chunk = Tuple[int, int, int]  # offset, type, size


class ZtlError(ValueError):
    pass


@dataclass
class ArrayRef:
    offset: int
    stride: int
    count: int


class Size(NamedTuple):
    """Faces of a subtool's highest (estimated) and lowest level: enough to tell what a Detail gives."""

    top: int
    lowest: int

    def faces_at(self, cap: int) -> int:
        """Estimated faces of the highest level with at most ``cap`` faces."""
        n = self.top
        while cap and n > cap and n / 4 >= 0.7 * self.lowest:
            n //= 4
        return n

    def too_heavy(self, cap: int, target: int) -> bool:
        """Even its lowest level is well over ``target`` faces: ``reduced`` is all that makes it light."""
        return self.faces_at(cap) > REDUCE_OVER * target


@dataclass
class Subtool:
    name: str
    verts: Optional[ArrayRef] = None  # float32 x, y, z of the highest level
    paint: Optional[ArrayRef] = None  # 8 bytes a vertex: flags, level, mask, B, G, R
    faces: Optional[ArrayRef] = None  # int32 x 4 of the lowest level, a triangle's 4th is -1
    uvs: Optional[ArrayRef] = None  # float32 u, v x 4 corners, lowest level
    groups: Optional[ArrayRef] = None  # u16 polygroup, u16 edge flags, lowest level

    @property
    def has_mesh(self) -> bool:
        return self.verts is not None and self.faces is not None

    @property
    def top_faces(self) -> int:
        """Faces of the highest level, estimated: a subdivided mesh has about a face a vertex."""
        if not self.has_mesh:
            return 0
        if self.verts.count < 2 * self.faces.count:
            return self.faces.count
        return self.verts.count

    @property
    def size(self) -> Size:
        return Size(self.top_faces, self.faces.count if self.has_mesh else 0)

    def faces_at(self, cap: int) -> int:
        return self.size.faces_at(cap)


# ---------------------------------------------------------------------------
# Structure (no numpy)


def open_ztl(path) -> mmap.mmap:
    if os.path.getsize(path) < 64:
        raise ZtlError("Not a ZBrush file")
    with open(path, "rb") as f:
        m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    if m[: len(MAGIC)] != MAGIC:
        m.close()
        raise ZtlError("Not a ZBrush file")
    return m


def zbrush_version(m) -> str:
    found = re.search(rb"20\d\d\.\d+(?:\.\d+)*", m[:200])
    return found.group().decode("ascii") if found else ""


def children(m, start: int, end: int) -> Iterator[Chunk]:
    """The chunks directly inside ``[start, end)``."""
    o = start
    while True:
        o = m.find(TAG, o, end)
        if o < 0 or o + HEADER > end:
            return
        kind, size = struct.unpack_from("<HI", m, o + 4)
        if size < HEADER or o + size > end:
            o += len(TAG)
            continue
        yield o, kind, size
        o += size


def _inside(m, chunk: Chunk) -> Iterator[Chunk]:
    return children(m, chunk[0] + HEADER, chunk[0] + chunk[2])


def _chunk_name(m, chunk: Chunk) -> str:
    """The last part of the path ZBrush keeps as the subtool's name."""
    raw = bytes(m[chunk[0] + HEADER + 2 : chunk[0] + chunk[2]]).split(b"\0")[0]
    return re.split(r"[\\/]", raw.decode("utf-8", "replace"))[-1].strip()


def _array(m, chunk: Chunk) -> ArrayRef:
    stride = struct.unpack_from("<I", m, chunk[0] + 14)[0]
    count = struct.unpack_from("<I", m, chunk[0] + 19)[0]
    return ArrayRef(chunk[0], stride, count)


def _with(arrays: List[ArrayRef], stride: int, count: Optional[int] = None) -> Optional[ArrayRef]:
    for a in arrays:
        if a.stride == stride and a.count and (count is None or a.count == count):
            return a
    return None


def _read_mesh_block(m, block: Chunk, name: str, out: List[Subtool]) -> None:
    """One subtool; the first one's block also holds every other subtool (name, params, block)."""
    sub = Subtool(name)
    out.append(sub)
    pending: Optional[str] = None
    for chunk in _inside(m, block):
        kind = chunk[1]
        if kind == T_NAME:
            pending = _chunk_name(m, chunk)
        elif kind == T_PARAMS:
            continue
        elif pending is not None:
            _read_mesh_block(m, chunk, pending, out)
            pending = None
        else:
            arrays = [_array(m, c) for c in _inside(m, chunk) if c[1] == T_ARRAY]
            if sub.verts is None and sub.faces is None and _with(arrays, 12):
                sub.verts = _with(arrays, 12)  # the first: positions of the highest level
                sub.paint = _with(arrays, 8, sub.verts.count)
            elif sub.faces is None and _with(arrays, 16):
                # A second mesh can be stored before the subtool's own faces: the last one is its own.
                own = arrays[max(i for i, a in enumerate(arrays) if a.stride == 16) :]
                sub.faces = own[0]
                sub.uvs = _with(own, 32, sub.faces.count)
                sub.groups = _with(own, 4, sub.faces.count)


def subtools(m) -> List[Subtool]:
    out: List[Subtool] = []
    for tool in children(m, len(MAGIC), len(m)):
        if tool[1] != T_TOOL:
            continue
        name = ""
        for chunk in _inside(m, tool):
            if chunk[1] == T_NAME:
                name = _chunk_name(m, chunk)
            elif chunk[1] != T_PARAMS:
                _read_mesh_block(m, chunk, name, out)
    if not any(s.has_mesh for s in out):
        version = zbrush_version(m)
        raise ZtlError("No mesh found in this file" + (f" (ZBrush {version})" if version else ""))
    for i, s in enumerate(out):
        s.name = s.name or f"subtool_{i + 1:03d}"
    return out


def scan(path) -> List[Subtool]:
    m = open_ztl(path)
    try:
        return subtools(m)
    finally:
        m.close()


# ---------------------------------------------------------------------------
# Arrays (numpy from here on, imported where it is used)


def unrle(data: bytes) -> bytes:
    """n < 128: the next byte n times. n >= 128: the next 256 - n bytes as they are."""
    out = bytearray()
    i, end = 0, len(data)
    while i < end:
        n = data[i]
        i += 1
        if n < 128:
            if i >= end:
                break
            out += data[i : i + 1] * n
            i += 1
        else:
            n = 256 - n
            out += data[i : i + n]
            i += n
    return bytes(out)


def read_array(m, ref: ArrayRef, first: Optional[int] = None):
    """``ref`` as uint8 (n, stride): all of it, or only the first ``first`` elements."""
    import numpy as np

    want = ref.count if first is None else min(first, ref.count)
    o = m.find(TAG + struct.pack("<H", T_PACKED), ref.offset + 6, ref.offset + 60)
    if o < 0:
        raise ZtlError("an array is stored in a way this reader does not know")
    raw, stride, _, _, _, blocks = struct.unpack_from("<IHHIII", m, o + 10)
    if stride != ref.stride or raw != ref.count * ref.stride:
        raise ZtlError("an array's size does not match its header")
    table = struct.unpack_from(f"<{blocks}I", m, o + 30)
    at = o + 30 + 4 * blocks
    parts, have = [], 0
    for size in table:
        if not size or have >= want:
            break
        mode = struct.unpack_from("<I", m, at)[0]
        data = m[at + 4 : at + size]
        if mode == 1:
            data = unrle(data)
        if len(data) % stride:
            raise ZtlError("an array could not be unpacked")
        # byte planes: byte 0 of every element, then byte 1 of every element...
        parts.append(np.frombuffer(data, np.uint8).reshape(stride, -1).T)
        have += len(data) // stride
        at += size
    if have < want or (first is None and have != want):
        raise ZtlError("an array could not be unpacked")
    return np.ascontiguousarray(np.concatenate(parts)[:want])


# ---------------------------------------------------------------------------
# Subdivision: the file has the faces of the lowest level only


def _corner_children(corner, edge, centre, tri, last):
    """The 4 children (3 of a triangle) of each face, in ZBrush's order, from per-corner values.

    The last corner comes fourth in its child, a triangle's too. Any other turn of that child numbers the
    next level right all the same, and tears the surface there from the one after it.
    """
    import numpy as np

    a, b, c, d = (corner[:, k] for k in range(4))
    e0, e1, e2 = (edge[:, k] for k in range(3))
    kids = np.stack(
        [
            np.stack((a, e0, centre, last), 1),
            np.stack((e0, b, e1, centre), 1),
            np.stack((centre, e1, c, e2), 1),
            np.stack((last, centre, e2, d), 1),
        ],
        1,
    )
    kids[tri, 2] = np.stack((last, centre, e1, c), 1)[tri]
    keep = np.ones((len(corner), 4), bool)
    keep[tri, 3] = False
    return kids[keep]


def subdivide(q, n_verts: int):
    """One level up, vertices numbered as ZBrush does: (faces, vertex count).

    Old vertices keep their index; then face by face, each edge not met yet, then the centre.
    """
    import numpy as np

    n = len(q)
    tri = q[:, 3] < 0
    nxt = np.roll(q, -1, 1)
    nxt[tri, 2] = q[tri, 0]
    valid = np.ones((n, 4), bool)
    valid[tri, 3] = False
    keys = (np.minimum(q, nxt).astype(np.int64) << 32) + np.maximum(q, nxt)
    slot = (np.arange(n)[:, None] * 5 + np.arange(4))[valid]  # of 5 new vertices a face: 4 edges, centre
    _, first, inverse = np.unique(keys[valid], return_index=True, return_inverse=True)
    is_new = np.zeros(n * 5, bool)
    is_new[4::5] = True
    is_new[slot[first]] = True
    number = n_verts - 1 + np.cumsum(is_new)
    edge = np.full(n * 5, -1, np.int64)
    edge[slot] = number[slot[first]][inverse]
    edge = edge.reshape(n, 5)[:, :4]
    last = np.where(tri, edge[:, 2], edge[:, 3])
    return _corner_children(q, edge, number[4::5], tri, last), n_verts + int(is_new.sum())


def subdivide_uvs(uv, tri):
    """UVs (n, 4 corners, 2) one level up, straight between the corners (ZBrush's Suv off)."""
    import numpy as np

    nxt = np.roll(uv, -1, 1)
    nxt[tri, 2] = uv[tri, 0]
    edge = (uv + nxt) / 2
    centre = np.where(tri[:, None], uv[:, :3].mean(1), uv.mean(1))
    last = np.where(tri[:, None], edge[:, 2], edge[:, 3])
    return _corner_children(uv, edge, centre, tri, last)


def level_sizes(q, n_verts: int, top_verts: int) -> List[Tuple[int, int]]:
    """(vertices, faces) of every level up to the one with ``top_verts``; [] when none has that many."""
    import numpy as np

    tri = q[:, 3] < 0
    nxt = np.roll(q, -1, 1)
    nxt[tri, 2] = q[tri, 0]
    keys = (np.minimum(q, nxt).astype(np.int64) << 32) + np.maximum(q, nxt)
    keys[tri, 3] = keys[tri, 0]
    v, e, f = n_verts, len(np.unique(keys)), len(q)
    corners = 4 * f - int(tri.sum())
    out = [(v, f)]
    while v < top_verts and len(out) < MAX_LEVELS:
        v, e, f, corners = v + e + f, 2 * e + corners, corners, 4 * corners
        out.append((v, f))
    return out if v == top_verts else []


def _edge_length(points, q) -> float:
    import numpy as np

    s = q[:: max(1, len(q) // 20000)]
    return float(np.median(np.linalg.norm(points[s[:, 0]] - points[s[:, 1]], axis=1)))


@dataclass
class Mesh:
    points: object  # float32 (n, 3), ZBrush's axes
    faces: object  # int32 (n, 4), -1 for a triangle's 4th
    rgb: object = None  # uint8 (n, 3)
    uvs: object = None  # float32 (faces, 4, 2)
    groups: object = None  # int32 (faces,)
    level: int = 1
    levels: int = 1
    note: str = ""
    edges: List[float] = field(default_factory=list)
    reduced: bool = False


def decode(m, sub: Subtool, cap: int) -> Mesh:
    """``sub`` at its highest level with at most ``cap`` faces (``FULL``: the highest)."""
    import numpy as np

    if not sub.has_mesh:
        raise ZtlError("no mesh (ZSpheres or a folder)")
    q = read_array(m, sub.faces).view("<i4").astype(np.int64)
    if q[:, :3].min() < 0 or q.max() >= sub.verts.count:
        raise ZtlError("faces point at vertices the file does not have")
    n_verts = int(q.max()) + 1
    sizes = level_sizes(q, n_verts, sub.verts.count)
    note = ""
    if sizes:
        pick = max([i for i, (_, f) in enumerate(sizes) if not cap or f <= cap] or [0])
    else:
        pick, note = 0, "its levels do not add up, lowest level taken"

    uv = None
    if sub.uvs is not None:
        uv = read_array(m, sub.uvs).view("<f4").reshape(-1, 4, 2)
        if not np.isfinite(uv).all() or not uv.any():
            uv = None
    groups = None
    if sub.groups is not None:
        groups = read_array(m, sub.groups).view("<u2")[:, 0].astype(np.int32)

    built = [(q, n_verts)]
    for _ in range(pick):
        tri = q[:, 3] < 0
        if uv is not None:
            uv = subdivide_uvs(uv, tri).astype(np.float32)
        if groups is not None:
            groups = np.repeat(groups, np.where(tri, 3, 4))
        q, n_verts = subdivide(q, n_verts)
        built.append((q, n_verts))
    points = read_array(m, sub.verts, n_verts).view("<f4")
    if not np.isfinite(points).all():
        raise ZtlError("some positions are not numbers")
    # With the right numbering every level halves the edges; a wrong one gives edges across the mesh.
    edges = [_edge_length(points, faces) for faces, _ in built]
    if any(not 0.2 < b / max(a, 1e-12) < 0.85 for a, b in zip(edges, edges[1:])):
        note = "look at its surface, the subdivision may be wrong"
    rgb = None
    if sub.paint is not None:
        rgb = read_array(m, sub.paint, n_verts)[:, 6:3:-1].copy()
        rgb[~rgb.any(1)] = UNPAINTED
    return Mesh(points, q, rgb, uv, groups, pick + 1, len(sizes) or 1, note, edges)


def reduced(mesh: Mesh, target: int) -> Mesh:
    """``mesh`` in about ``target`` triangles: the vertices in one cell of a grid become one.

    Quick, and good enough to know a part by, or for a sculpt that has no lower level. Detail smaller
    than a cell, UVs and polygroups are gone.
    """
    import numpy as np

    p, q = mesh.points, mesh.faces
    tri = np.concatenate([q[:, :3], q[q[:, 3] >= 0][:, [0, 2, 3]]])
    a, b, c = (p[tri[:, i]].astype(np.float64) for i in range(3))
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()
    if not area > 0:
        return mesh
    cell = math.sqrt(2.6 * area / target)  # 14 sculpts came out at 0.8 to 1.1 times the target
    grid = np.floor((p - p.min(0)) / cell).astype(np.int64)
    size = grid.max(0) + 1
    _, to, count = np.unique((grid[:, 0] * size[1] + grid[:, 1]) * size[2] + grid[:, 2],
                             return_inverse=True, return_counts=True)
    to = to.reshape(-1)

    def middle(values):
        return np.stack([np.bincount(to, values[:, i]) / count for i in range(3)], 1)

    tri = to[tri]
    tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
    if not len(tri):
        return mesh
    _, first = np.unique(np.sort(tri, 1), axis=0, return_index=True)
    tri = tri[np.sort(first)]
    used, corners = np.unique(tri, return_inverse=True)
    faces = np.full((len(tri), 4), -1, np.int64)
    faces[:, :3] = corners.reshape(-1, 3)
    rgb = None if mesh.rgb is None else np.round(middle(mesh.rgb)[used]).astype(np.uint8)
    return Mesh(middle(p)[used].astype(np.float32), faces, rgb, level=mesh.level, levels=mesh.levels,
                note=mesh.note, reduced=True)


# ---------------------------------------------------------------------------
# Worker: one .bin per array, read by ztl_import with the standard library


def blender_arrays(mesh: Mesh, scale: float, flip_v: bool = False) -> dict:
    """Flat arrays as ``foreach_set`` takes them. ZBrush has Y down, Blender Z up."""
    import numpy as np

    p = mesh.points
    corner = mesh.faces >= 0
    count = corner.sum(1)
    out = {
        "co": (np.stack((p[:, 0], p[:, 2], -p[:, 1]), 1) * scale).astype(np.float32),
        "loops": mesh.faces[corner].astype(np.int32),
        "starts": (np.cumsum(count) - count).astype(np.int32),
    }
    if mesh.rgb is not None:
        rgba = np.ones((len(p), 4), np.float32)
        rgba[:, :3] = mesh.rgb / np.float32(255)
        out["rgba"] = rgba
    if mesh.uvs is not None:
        uv = mesh.uvs[corner].astype(np.float32)
        if flip_v:
            uv[:, 1] = 1 - uv[:, 1]
        out["uv"] = uv
    if mesh.groups is not None and mesh.groups.min() != mesh.groups.max():
        out["groups"] = mesh.groups
    return out


def _say(**event) -> None:
    print(json.dumps(event, ensure_ascii=False), flush=True)


def share(found: List[Subtool], cap: int, part: int, parts: int,
          only: Optional[Collection[int]] = None) -> List[int]:
    """The subtools worker ``part`` of ``parts`` decodes: the heaviest first, each to the least loaded."""
    cost = [s.verts.count + s.faces_at(cap) if s.has_mesh else 0 for s in found]
    load, mine = [0] * parts, []
    wanted = range(len(found)) if only is None else sorted(i for i in set(only) if i < len(found))
    for i in sorted(wanted, key=lambda i: -cost[i]):
        w = load.index(min(load))
        load[w] += cost[i]
        if w == part:
            mine.append(i)
    return mine


def convert(path: str, out_dir: Path, cap: int, scale: float, file_index: int = 0,
            part: int = 0, parts: int = 1, flip_v: bool = False, reduce: int = 0,
            only: Optional[Collection[int]] = None) -> None:
    m = open_ztl(path)
    found = subtools(m)
    _say(event="file", file=file_index, subtools=len(share(found, cap, 0, 1, only)), version=zbrush_version(m))
    for i in share(found, cap, part, parts, only):
        sub = found[i]
        event = {"event": "subtool", "file": file_index, "index": i, "name": sub.name}
        try:
            mesh = decode(m, sub, cap)
            if reduce and len(mesh.faces) > REDUCE_OVER * reduce:
                mesh = reduced(mesh, reduce)
        except (ZtlError, struct.error) as exc:
            _say(**event, error=str(exc))
            continue
        stem = f"{file_index:02d}_{i:04d}"
        arrays = blender_arrays(mesh, scale, flip_v)
        for key, a in arrays.items():
            a.tofile(out_dir / f"{stem}_{key}.bin")
        _say(**event, stem=stem, arrays=sorted(arrays), faces=len(mesh.faces), level=mesh.level,
             levels=mesh.levels, note=mesh.note, reduced=mesh.reduced, size=sub.size)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Decode .ztl files into flat arrays for ztl_import.")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--cap", type=int, default=1_000_000, help="faces per subtool, 0: highest level")
    ap.add_argument("--scale", type=float, default=0.1)
    ap.add_argument("--flip-v", action="store_true")
    ap.add_argument("--part", default="0/1", help="k/n: this worker's share of the subtools")
    ap.add_argument("--reduce", type=int, default=0, metavar="FACES",
                    help="a mesh still well over this many faces is reduced to about as many")
    ap.add_argument("--only", action="append", default=[], metavar="FILE:SUBTOOL,...",
                    help="only these subtools of that file, by their numbers; the other files are left out")
    args = ap.parse_args(argv)
    only: Dict[int, List[int]] = {}
    for text in args.only:
        file_index, _, numbers = text.partition(":")
        only[int(file_index)] = [int(n) for n in numbers.split(",")]
    part, parts = (int(x) for x in args.part.split("/"))
    if not (args.scale > 0 and math.isfinite(args.scale)):
        ap.error("--scale must be above 0")
    sys.stdout.reconfigure(encoding="utf-8")  # -I ignores PYTHONIOENCODING; names are often Chinese
    for i, path in enumerate(args.files):
        if only and i not in only:
            continue
        try:
            convert(path, args.out, args.cap, args.scale, i, part, parts, args.flip_v, args.reduce, only.get(i))
        except (ZtlError, OSError, struct.error) as exc:
            _say(event="file_error", file=i, error=str(exc))
    _say(event="done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
