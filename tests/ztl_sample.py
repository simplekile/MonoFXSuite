"""Writes small .ztl files for the ZTL reader's tests, laid out as ZBrush does (docs/architecture/ztl_import.md).

Standard library only, and its subdivision is written apart from the reader's (plain loops over the
documented order), so a mistake in one does not hide in the other.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

TAG = b"\x03\x80\x01\x00"
END = b"\x03\x88\x00\x00"


def chunk(kind: int, body: bytes) -> bytes:
    return TAG + struct.pack("<HI", kind, 10 + len(body)) + body


def rle(data: bytes) -> bytes:
    out, i = bytearray(), 0
    while i < len(data):
        run = 1
        while run < 127 and i + run < len(data) and data[i + run] == data[i]:
            run += 1
        if run > 2:
            out += bytes((run, data[i]))
            i += run
            continue
        start = i
        while i < len(data) and i - start < 128 and data[i : i + 1] * 3 != data[i : i + 3]:
            i += 1
        out += bytes((256 - (i - start),)) + data[start:i]
    return bytes(out)


def array_chunk(raw: bytes, stride: int, per_block: int = 100) -> bytes:
    count = len(raw) // stride
    blocks = []
    for at in range(0, len(raw), per_block * stride):
        part = raw[at : at + per_block * stride]
        planes = b"".join(part[k::stride] for k in range(stride))
        blocks.append(struct.pack("<I", 1) + rle(planes))
    table = struct.pack(f"<{len(blocks) + 1}I", *(len(b) for b in blocks), 0)
    head = struct.pack("<IHHIII", len(raw), stride, stride, 0, per_block * stride, len(blocks) + 1)
    packed = chunk(6, head + table + b"".join(blocks))
    return chunk(13, b"\0" * 6) + chunk(4, b"\0\4\0\0" + struct.pack("<IBII", stride, 1, count, count) + packed)


@dataclass
class Sample:
    """A subtool: its lowest level, subdivided ``levels - 1`` times when written."""

    path: str
    points: list = field(default_factory=list)
    faces: list = field(default_factory=list)  # 3 or 4 indices each
    levels: int = 1
    uvs: list | None = None  # per face, per corner (u, v)
    groups: list | None = None
    paint: tuple | None = None  # r, g, b of every vertex
    stray_mesh: bool = False  # another mesh stored before the subtool's own faces


def subdivide(points: list, faces: list) -> tuple[list, list]:
    """ZBrush's numbering: old vertices, then face by face each new edge and the centre."""
    points, new_faces, edges = list(points), [], {}
    for face in faces:
        n = len(face)
        mids = []
        for k in range(n):
            a, b = face[k], face[(k + 1) % n]
            key = (min(a, b), max(a, b))
            if key not in edges:
                edges[key] = len(points)
                points.append(tuple((p + q) / 2 for p, q in zip(points[a], points[b])))
            mids.append(edges[key])
        centre = len(points)
        points.append(tuple(sum(points[i][c] for i in face) / n for c in range(3)))
        # corner k keeps place k in its child, but the last corner always comes fourth: a triangle's too
        for k in range(n):
            before = mids[k - 1]
            new_faces.append(
                [
                    (face[k], mids[k], centre, before),
                    (before, face[k], mids[k], centre),
                    (centre, before, face[k], mids[k]),
                    (mids[k], centre, before, face[k]),
                ][k if k < n - 1 else 3]
            )
    return points, new_faces


def at_level(sample: Sample, level: int) -> tuple[list, list]:
    points, faces = sample.points, sample.faces
    for _ in range(level - 1):
        points, faces = subdivide(points, faces)
    return points, faces


def _face_rows(faces: list) -> bytes:
    return b"".join(struct.pack("<4i", *f, *([-1] if len(f) == 3 else [])) for f in faces)


def mesh_block(sample: Sample, kinds: tuple[int, int, int], inner: bytes = b"") -> bytes:
    block, vert, face = kinds
    body = b"\0" * 25 + chunk(13, b"\0" * 6) + chunk(1, b"\0" * 38)
    if sample.faces:
        points, _ = at_level(sample, sample.levels)
        verts = array_chunk(b"".join(struct.pack("<3f", *p) for p in points), 12)
        if sample.paint is not None:
            r, g, b = sample.paint
            verts += array_chunk(bytes((9, 0, 255, 255, b, g, r, 0)) * len(points), 8)
        body += chunk(vert, b"\0" * 400 + verts)
        topo = b""
        if sample.stray_mesh:
            topo += array_chunk(struct.pack("<3f", 0, 0, 0) * 900, 12)
            topo += array_chunk(struct.pack("<4i", 1, 2, 3, 899) * 800, 16)
            topo += array_chunk(struct.pack("<HH", 77, 0) * 800, 4)
        topo += array_chunk(_face_rows(sample.faces), 16)
        if sample.uvs is not None:
            rows = b""
            for corners in sample.uvs:
                flat = [x for uv in corners for x in uv]
                rows += struct.pack("<8f", *flat, *([0.0, 0.0] if len(corners) == 3 else []))
            topo += array_chunk(rows, 32)
        if sample.groups is not None:
            topo += array_chunk(b"".join(struct.pack("<HH", g, 5) for g in sample.groups), 4)
        body += chunk(face, b"\0" * 18 + topo)
    return chunk(block, body + inner + END)


def _name(path: str) -> bytes:
    return chunk(12, b"\0\0" + path.encode("utf-8") + b"\0" + END)


def write_ztl(path: Path, samples: list[Sample], kinds: tuple[int, int, int] = (13, 91, 19),
              version: str = "2022.0.6") -> Path:
    """``kinds``: chunk types of the mesh block, its vertices, its faces; they change with the version."""
    params = chunk(10, b"\0" * 300)
    others = b"".join(_name(s.path) + params + mesh_block(s, kinds) for s in samples[1:])
    first = samples[0]
    tool = chunk(1004, b"\0" * 54 + _name(first.path) + params + mesh_block(first, kinds, others))
    head = b"ZBrush File\0Copyright 1977-2022\0" + version.encode() + b"\0" * 20
    Path(path).write_bytes(head + _name("Image") + chunk(10, b"\0" * 500) + tool)
    return Path(path)


CUBE_POINTS = [(x, y, z) for z in (-1.0, 1.0) for y in (-1.0, 1.0) for x in (-1.0, 1.0)]
CUBE_FACES = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]


def cube(path: str, **kw) -> Sample:
    return Sample(path, CUBE_POINTS, CUBE_FACES, **kw)


def pyramid(path: str, **kw) -> Sample:
    """One quad and four triangles."""
    points = [(-1.0, 0.0, -1.0), (1.0, 0.0, -1.0), (1.0, 0.0, 1.0), (-1.0, 0.0, 1.0), (0.0, -2.0, 0.0)]
    return Sample(path, points, [(0, 1, 2, 3), (1, 0, 4), (2, 1, 4), (3, 2, 4), (0, 3, 4)], **kw)
