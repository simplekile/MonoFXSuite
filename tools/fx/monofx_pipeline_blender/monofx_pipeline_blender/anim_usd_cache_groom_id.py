"""
``groom_id`` of a MONO rig mesh in the anim USD cache (grooming v0.4, plan P5 after spike S-ORDER). No bpy.

A MONO rig mesh is one with a UV map named ``groom_id``. The cache writes it as ONE value per point
(``primvars:groom_id``, vertex), never as a face-varying UV map and never as ``st``, whatever map is
render-active: +1.4 % disk on 48 frames against +5.7 % for the UV maps, and the shot matches on it.

The grid (columns, gutter) is the grooming tool's frozen layout (``tools/fx/grooming/config.py``,
``logic.groom_id_uv``); a test keeps the two equal.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

GROOM_ID = "groom_id"
GRID_COLUMNS = 8
GUTTER = 0.01
_TEXTURE_NAMES = ("uv", "st")
_TOLERANCE = 1e-5
# Outside every cell: the shot reports such a point instead of matching it to a wrong place.
_OUTSIDE = -1.0


def texture_maps(names: Sequence[str], active_render: int) -> tuple[list[int], int]:
    """Which UV maps the cache may write as UV maps, and the render-active one among them.

    Returns ``(indices into names, position of the st map in that list)``. Without ``groom_id``
    nothing changes. With it, ``groom_id`` is left out; if it was the render-active map the
    texturing map (``uv`` / ``st``, else the first left) takes ``st``.
    """
    if GROOM_ID not in names:
        return list(range(len(names))), active_render
    keep = [i for i, name in enumerate(names) if name != GROOM_ID]
    if not keep:
        return [], -1
    if active_render in keep:
        return keep, keep.index(active_render)
    for wanted in _TEXTURE_NAMES:
        for pos, i in enumerate(keep):
            if names[i] == wanted:
                return keep, pos
    return keep, 0


def per_point_groom_id(corner_vertices, corner_uvs, point_count: int) -> tuple[np.ndarray, int]:
    """One ``groom_id`` per point from its face corners, and how many points had no single value.

    The corners of a point agree, except on a tube's seam where side 0 has u 0 and u 1: u 0 is
    taken. Corners that disagree any other way (re-unwrapped, points merged across locks) and
    points without a corner get a value outside every cell.
    """
    out = np.full((point_count, 2), _OUTSIDE, dtype=np.float32)
    verts = np.asarray(corner_vertices, dtype=np.int64).reshape(-1)
    uvs = np.asarray(corner_uvs, dtype=np.float64).reshape(-1, 2)
    if not len(verts):
        return out, 0
    low = np.full((point_count, 2), np.inf)
    high = np.full((point_count, 2), -np.inf)
    np.minimum.at(low, verts, uvs)
    np.maximum.at(high, verts, uvs)
    used = np.isfinite(low[:, 0])

    spread = np.where(used[:, None], high - low, 0.0)
    same_v = spread[:, 1] <= _TOLERANCE
    same_u = spread[:, 0] <= _TOLERANCE
    seam_width = (1.0 - 2.0 * GUTTER) / GRID_COLUMNS
    seam = np.abs(spread[:, 0] - seam_width) <= _TOLERANCE
    # on a seam point every corner is at one of the two ends, never between them
    between = (np.abs(uvs[:, 0] - low[verts, 0]) > _TOLERANCE) & (np.abs(uvs[:, 0] - high[verts, 0]) > _TOLERANCE)
    seam[verts[between]] = False

    good = used & same_v & (same_u | seam)
    out[good] = low[good]
    return out, int(np.count_nonzero(used & ~good))
