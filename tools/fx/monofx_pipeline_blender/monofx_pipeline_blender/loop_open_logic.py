"""Loop Open geometry, no bpy (docs/plans/loop_open_v0_1.md).

Positions are numpy (N, 3) arrays in the mesh's local space. ``t`` runs around a loop:
0 = corner A, 0.5 = corner B (closed loop), side 1 (upper) first; a half loop on a Mirror
plane runs 0 at its upper end, 0.5 at its corner, 1 at its lower end.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


class LoopError(ValueError):
    """The selection is not a loop the tool can rig."""


@dataclass(frozen=True)
class Mirror:
    axis: int
    origin: float
    tol: float


@dataclass(frozen=True)
class LoopFrame:
    order: list[int]
    closed: bool
    t: np.ndarray
    corner_a: int
    corner_b: int | None
    width: float


def order_loop(sel_verts: list[int], sel_edges: list[tuple[int, int]]) -> tuple[list[int], bool]:
    if not sel_verts or not sel_edges:
        raise LoopError("Select an edge loop (eye or mouth opening)")
    verts = set(sel_verts)
    nbrs: dict[int, list[int]] = {v: [] for v in verts}
    for a, b in sel_edges:
        if a in nbrs and b in nbrs:
            nbrs[a].append(b)
            nbrs[b].append(a)
    if any(len(n) > 2 for n in nbrs.values()):
        raise LoopError("Select one loop: a vertex has more than two selected edges")
    if any(len(n) == 0 for n in nbrs.values()):
        raise LoopError("Select one loop: a selected vertex has no selected edge")
    ends = [v for v, n in nbrs.items() if len(n) == 1]
    closed = not ends
    start = min(ends) if ends else min(verts)
    order = [start]
    prev = None
    cur = start
    while True:
        nxt = [n for n in nbrs[cur] if n != prev]
        if not nxt:
            break
        prev, cur = cur, nxt[0]
        if cur == start:
            break
        order.append(cur)
    if len(order) != len(verts):
        raise LoopError("Select one loop: the selection has several pieces")
    if closed and len(order) < 4:
        raise LoopError("The loop is too small (fewer than 4 vertices)")
    return order, closed


def band_loop(
    sel_verts: list[int], edges: list[tuple[int, int]], faces: list[tuple[int, ...]], pos: np.ndarray,
    mirror: Mirror | None,
) -> tuple[list[int], list[tuple[int, int]]]:
    """The loop the curve goes on when several loops are selected (a band, to hold the lip's volume).

    ``edges`` / ``faces``: the mesh's edges and faces whose vertices are all selected. The band's
    boundary is its edges with at most one selected face beside them, leaving out edges on the Mirror
    plane (a half band's seam): one piece for one loop, two for a band, the smaller (bounding box)
    being the opening's edge. One piece with selected faces inside is a patch; loops with a gap
    between them are refused.
    """
    count: dict[tuple[int, int], int] = {}
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            key = (min(a, b), max(a, b))
            count[key] = count.get(key, 0) + 1

    def on_plane(v: int) -> bool:
        return mirror is not None and abs(float(pos[v][mirror.axis]) - mirror.origin) <= mirror.tol

    boundary = [
        (a, b) for a, b in edges
        if count.get((min(a, b), max(a, b)), 0) <= 1 and not (on_plane(a) and on_plane(b))
    ]
    nbrs: dict[int, set[int]] = {}
    for a, b in boundary:
        nbrs.setdefault(a, set()).add(b)
        nbrs.setdefault(b, set()).add(a)
    pieces: list[set[int]] = []
    seen: set[int] = set()
    for v in nbrs:
        if v in seen:
            continue
        piece, stack = set(), [v]
        while stack:
            x = stack.pop()
            if x in piece:
                continue
            piece.add(x)
            stack.extend(nbrs[x] - piece)
        seen |= piece
        pieces.append(piece)
    if not pieces:
        raise LoopError("Select an edge loop (eye or mouth opening)")
    if len(pieces) == 1 and faces:
        raise LoopError("Select loops, not a patch: the selection has no hole")
    if len(pieces) > 2 or (len(pieces) == 2 and not faces):
        raise LoopError("Select one loop, or loops next to each other (no gap between them)")

    def size(piece: set[int]) -> float:
        p = pos[sorted(piece)]
        return float(np.linalg.norm(p.max(axis=0) - p.min(axis=0)))

    best = min(pieces, key=size)
    return sorted(best), [e for e in boundary if e[0] in best and e[1] in best]


def check_open_ends(pos: np.ndarray, closed: bool, mirror: Mirror | None) -> None:
    if closed:
        return
    msg = "Select one closed loop, or a half loop ending on the Mirror plane"
    if mirror is None:
        raise LoopError(msg)
    for p in (pos[0], pos[-1]):
        if abs(float(p[mirror.axis]) - mirror.origin) > mirror.tol:
            raise LoopError(msg)


def _pca(pts: np.ndarray) -> np.ndarray:
    return _pca_sv(pts)[1]


def _pca_sv(pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    c = pts - pts.mean(axis=0)
    _, sv, vt = np.linalg.svd(c, full_matrices=False)
    return sv, vt


ROUND_RATIO = 1.15  # a loop whose long axis is under 15 % longer than its short one is round


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else v


def _up_dir(normal: np.ndarray, main: np.ndarray) -> np.ndarray:
    up = _unit(np.cross(normal, main))
    ref = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(_unit(main), ref))) > 0.9:
        ref = np.array([0.0, 1.0, 0.0])
    return up if float(np.dot(up, ref)) >= 0 else -up


def _arc_t(pts: np.ndarray, t0: float, t1: float) -> np.ndarray:
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1] if cum[-1] > 1e-12 else 1.0
    return t0 + (t1 - t0) * cum / total


def loop_frame(order: list[int], pos: np.ndarray, closed: bool, mirror: Mirror | None) -> LoopFrame:
    pts = pos[order]
    if closed:
        sv, vt = _pca_sv(pts)
        main = vt[0]
        if sv[1] > 1e-12 and sv[0] < ROUND_RATIO * sv[1]:
            # round: no long axis, so the corners go along x (projected into the loop's plane)
            x = np.array([1.0, 0.0, 0.0]) - vt[2] * float(vt[2][0])
            if float(np.linalg.norm(x)) > 0.3:
                main = _unit(x)
        main = main if main[0] >= 0 else -main
        up = _up_dir(vt[2], main)
        proj = pts @ main
        ia, ib = int(np.argmin(proj)), int(np.argmax(proj))
        n = len(order)
        fwd = [(ia + k) % n for k in range((ib - ia) % n + 1)]
        back = [(ia - k) % n for k in range((ia - ib) % n + 1)]
        if float((pts[fwd] @ up).mean()) < float((pts[back] @ up).mean()):
            fwd, back = back, fwd
        t1 = _arc_t(pts[fwd], 0.0, 0.5)
        lower = back[::-1]  # B ... A
        t2 = _arc_t(pts[lower], 0.5, 1.0)
        new_order = [order[i] for i in fwd] + [order[i] for i in lower[1:-1]]
        t = np.concatenate([t1, t2[1:-1]])
        width = float(proj[ib] - proj[ia])
        return LoopFrame(new_order, True, t, order[ia], order[ib], width)

    assert mirror is not None
    main = np.zeros(3)
    main[mirror.axis] = 1.0
    vt = _pca(pts)
    normal = vt[2] - main * float(np.dot(vt[2], main))
    up = _up_dir(_unit(normal), main)
    if float(pts[0] @ up) < float(pts[-1] @ up):
        order = order[::-1]
        pts = pts[::-1]
    dist = np.abs(pts[:, mirror.axis] - mirror.origin)
    ia = int(np.argmax(dist))
    if ia in (0, len(order) - 1):
        raise LoopError("The half loop has no corner away from the Mirror plane")
    t = np.concatenate([_arc_t(pts[: ia + 1], 0.0, 0.5), _arc_t(pts[ia:], 0.5, 1.0)[1:]])
    return LoopFrame(list(order), False, t, order[ia], None, float(2.0 * dist[ia]))


def control_ts(closed: bool, k: int) -> np.ndarray:
    if closed:
        return np.arange(2 * k + 2, dtype=float) / (2 * k + 2)
    return np.linspace(0.0, 1.0, 2 * k + 3)


def controls_per_side(n_controls: int, closed: bool) -> int:
    """``k`` back from a rig's control count (the inverse of ``control_ts``)."""
    return max(1, (n_controls - 2) // 2 if closed else (n_controls - 3) // 2)


def control_pairs(closed: bool, k: int) -> list[tuple[int, int]]:
    last = 2 * k + 2
    pairs = [(i, last - i) for i in range(1, k + 1)]
    if not closed:
        pairs.insert(0, (0, last))
    return pairs


def fit_sphere(points: np.ndarray) -> tuple[np.ndarray, float]:
    p = np.asarray(points, dtype=float)
    a = np.hstack([2.0 * p, np.ones((len(p), 1))])
    b = (p * p).sum(axis=1)
    sol, *_ = np.linalg.lstsq(a, b, rcond=None)
    c = sol[:3]
    r = float(np.sqrt(max(sol[3] + float(c @ c), 0.0)))
    return c, r


def _slerp(u: np.ndarray, v: np.ndarray, f: float) -> np.ndarray:
    d = float(np.clip(np.dot(u, v), -1.0, 1.0))
    ang = np.arccos(d)
    if ang < 1e-6:
        return _unit(u + (v - u) * f)
    return (np.sin((1 - f) * ang) * u + np.sin(f * ang) * v) / np.sin(ang)


def close_positions(
    ctrl: np.ndarray, pairs, meet: float, pivot: np.ndarray | None
) -> np.ndarray:
    out = np.array(ctrl, dtype=float, copy=True)
    for i, j in pairs:
        up, lo = out[i].copy(), out[j].copy()
        if pivot is None:
            p = lo + (up - lo) * meet
        else:
            du, dl = up - pivot, lo - pivot
            ru, rl = float(np.linalg.norm(du)), float(np.linalg.norm(dl))
            p = pivot + _slerp(_unit(dl), _unit(du), meet) * (rl + (ru - rl) * meet)
        out[i] = p
        out[j] = p
    return out


def open_direction(
    ctrl: np.ndarray, closed: bool, k: int, pivot: np.ndarray | None, mirror_axis: int
) -> np.ndarray:
    """The way a loop opens: across the corner axis and the loop's outward normal, toward +z
    (toward +y for a loop facing straight up).

    The normal is from Pivot to the controls' centre (a closed mouth's controls lie almost on one
    line, so their own plane says nothing); without a pivot, the controls' plane.
    """
    p = np.asarray(ctrl, dtype=float)
    if closed:
        axis = _unit(p[k + 1] - p[0])
    else:
        axis = np.zeros(3)
        axis[mirror_axis] = 1.0
    centre = p.mean(axis=0)
    normal = None
    if pivot is not None and float(np.linalg.norm(centre - pivot)) > 1e-9:
        normal = _unit(centre - np.asarray(pivot, dtype=float))
    if normal is None or abs(float(normal @ axis)) > 0.99:
        normal = _pca(p)[2]
    d = _unit(np.cross(normal, axis))
    for ref in (2, 1, 0):  # toward +z; a loop facing straight up opens toward +y
        if abs(float(d[ref])) > 1e-3:
            return d if float(d[ref]) > 0 else -d
    return d


def side_a_up(
    ctrl_a: np.ndarray, ctrl_b: np.ndarray, near_a: np.ndarray | None, near_b: np.ndarray | None,
    d: np.ndarray, width: float,
) -> bool:
    """Whether the first half of the loop (controls 1..k) is the one that opens along ``d``.

    The controls' means decide when the loop is open; closed lips tie, and the rings of mesh just
    beside each half (``near_a`` / ``near_b``, their means) decide.
    """
    gap = float((np.asarray(ctrl_a) - np.asarray(ctrl_b)) @ d)
    if abs(gap) > 0.05 * width or near_a is None or near_b is None:
        return gap >= 0
    return float((np.asarray(near_a) - np.asarray(near_b)) @ d) >= 0


def wide_positions(
    rest: np.ndarray, closed: bool, k: int, height: float, upper_share: float, d: np.ndarray,
    a_is_up: bool, pivot: np.ndarray | None,
) -> np.ndarray:
    """Controls opened ``height`` apart in the middle (a parabola, 0 at the corners) along ``d``.

    ``upper_share`` of it goes to the half that opens along ``d``, the rest to the other. With a
    pivot each control keeps its rest distance to it (it slides on the eyeball).
    """
    p = np.array(rest, dtype=float, copy=True)
    out = p.copy()
    d = _unit(np.asarray(d, dtype=float))
    for i, t in enumerate(control_ts(closed, k)):
        side_a = t < 0.5
        if closed:
            u = 2 * t if side_a else 2 * (1 - t)
        else:
            u = 0.5 * ((1 - 2 * t) if side_a else (2 * t - 1))
        s = max(0.0, 4 * u * (1 - u))
        if s <= 0:
            continue
        up = side_a == a_is_up
        move = height * s * (upper_share if up else -(1 - upper_share))
        q = p[i] + d * move
        if pivot is not None:
            c = np.asarray(pivot, dtype=float)
            q = c + _unit(q - c) * float(np.linalg.norm(p[i] - c))
        out[i] = q
    return out


def polyline_params(points: np.ndarray, line: np.ndarray, closed: bool) -> np.ndarray:
    """For each point, the nearest place on the polyline as a fractional point index.

    ``k + u`` lies on the segment from point k to point k + 1 (point 0 after the last for a
    closed line), ``u`` in [0, 1).
    """
    pts = np.asarray(points, dtype=float)
    a = np.asarray(line, dtype=float)
    b = np.roll(a, -1, axis=0) if closed else a[1:]
    a = a if closed else a[:-1]
    ab = b - a
    ll = np.maximum((ab * ab).sum(axis=1), 1e-30)
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        u = np.clip(((p - a) * ab).sum(axis=1) / ll, 0.0, 1.0)
        d = np.linalg.norm(a + ab * u[:, None] - p, axis=1)
        k = int(np.argmin(d))
        out[i] = k + float(u[k])
    return out


def unique_name(base: str, existing: set[str]) -> str:
    if base not in existing:
        return base
    n = 1
    while f"{base}.{n:03d}" in existing:
        n += 1
    return f"{base}.{n:03d}"


def default_rig_name(center_x: float, existing: set[str]) -> str:
    side = "L" if center_x > 1e-4 else "R" if center_x < -1e-4 else "C"
    return unique_name(f"Loop_{side}", existing)


def shape_key_name(rig: str, state: str, existing: set[str]) -> str:
    suffix = state if state in ("close", "open", "wide") else "shape"
    return unique_name(f"{rig}_{suffix}", existing)
