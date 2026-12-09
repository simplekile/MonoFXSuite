"""
Pure logic of MONO Grooming (no `hou`): re-import matching, region split, publish paths, naming.

The dataclasses below are the shared contract between the adapter and the panel (spec:
docs/plans/grooming_v0_1.md, "Adapter API"). The function signatures are fixed so the other parts
can be written against them.
"""

from __future__ import annotations

import errno
import math
import os
import re
import uuid
from dataclasses import dataclass, field
from typing import NamedTuple, Sequence

from tools.fx.grooming import config


@dataclass
class LockInfo:
    """What the cooked geometry says about one lock (measured, not stored in the JSON)."""
    id: int
    name: str
    group: str
    root: tuple[float, float, float]
    length: float
    width: float          # mean measured lock width
    thick: float          # mean measured lock thickness
    twist: float          # total measured twist, radians
    strands: int          # strands generated at full count
    region_area_cm2: float
    floating_cm2: float = 0.0   # skin under floating mesh, its roots moved to the lock's start (falloff-weighted)
    # v0.2a density layers. `strands` is what the lock is expected to grow under them (whorl roots apart):
    # auto_strands x keep_share + layer_strands
    auto_strands: int = 0       # its count without layers (density x its skin; note 49: no section floor)
    layer_strands: int = 0      # roots the layers scatter on its skin (the network's exact count)
    keep_share: float = 1.0     # expected share of its automatic roots that stay
    mask_share: float = 1.0     # strands / auto_strands
    layered: bool = False       # a layer covers some of its skin
    root_cm2: float = 0.0       # note 49: its root oval, Width x Depth at the root handle (cm2)
    few_strands: bool = False   # note 49 / P8: its skin is small for its root area (`few_strands`): the panel warns


@dataclass
class MeshPiece:
    """One hair-mesh piece as detection sees it, before it has an id."""
    index: int                         # piece number in the input geometry
    name: str                          # prim `name`, "" when the mesh has none
    root: tuple[float, float, float]   # spine root (closest to the scalp)
    length: float
    direction: tuple[float, float, float]  # unit root -> tip


@dataclass
class Match:
    piece: int            # MeshPiece.index
    lock_id: int          # existing id, or a new one
    status: str           # "ok" | "unsure" | "new"


@dataclass
class DetectReport:
    matches: list[Match] = field(default_factory=list)
    orphaned: list[int] = field(default_factory=list)   # lock ids with no piece any more
    # (lock name, cm) of the locks whose mesh root edge floats over config.ROOT_GAP_CM off the skin
    floating: list[tuple[str, float]] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        out = {"ok": 0, "unsure": 0, "new": 0, "orphaned": len(self.orphaned)}
        for m in self.matches:
            out[m.status] += 1
        return out


@dataclass
class PublishResult:
    ok: bool
    path: str
    version: str
    message: str


# ---------------------------------------------------------------------------
# Re-import matching
# ---------------------------------------------------------------------------

def _dist(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _length_ratio(a: float, b: float) -> float:
    lo, hi = sorted((abs(a), abs(b)))
    if hi == 0.0:
        return 1.0
    return math.inf if lo == 0.0 else hi / lo


def _dot(a: Sequence[float], b: Sequence[float]) -> float | None:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return None
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def falloff(height_cm: float, far_cm: float, soft: float) -> float:
    """How much of the skin's roots start the lock where its mesh lies `height_cm` over it: smoothstep from
    far_cm x (1 - soft) to far_cm x (1 + soft), as build_hda region_join (VEX smooth)."""
    lo, hi = far_cm * (1 - soft), far_cm * (1 + soft)
    if hi <= lo:
        return 1.0 if height_cm > far_cm else 0.0
    t = min(max((height_cm - lo) / (hi - lo), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def floating_text(floating: Sequence[tuple[str, float]], shown: int = 5) -> str:
    """The Detect line's warning about locks whose root floats off the skin, or "" when none does."""
    if not floating:
        return ""
    worst = sorted(floating, key=lambda f: -f[1])
    names = ", ".join(f"{n} {g:.1f} cm" for n, g in worst[:shown])
    more = f" and {len(worst) - shown} more" if len(worst) > shown else ""
    return (f"{len(worst)} lock root{'s' if len(worst) > 1 else ''} off the skin ({names}{more}): "
            f"their meshes start in the air; Root to skin bends them down")


def crumb_flags(lengths: Sequence[float], unit_cm: float) -> list[bool]:
    """Per hair-mesh piece (spine length in scene units): a crumb, far below a lock's size. A crumb is never a lock:
    a 0.02 cm one on the Goat's neck held 180 cm2 of skin (no other hair mesh lay nearer it) and grew 53,988 strands."""
    if not lengths:
        return []
    limit = min(config.CRUMB_CM, config.CRUMB_SHARE * max(lengths) * unit_cm)
    return [length * unit_cm < limit for length in lengths]


def crumb_text(crumbs: Sequence[tuple[str, float, Sequence[float]]], stored: int, shown: int = 3) -> str:
    """The warning about the hair mesh's crumbs, (mesh name, spine cm, root) each; "" without one. `stored`: how
    many of them the groom still holds as locks (a scene detected before the rule)."""
    if not crumbs:
        return ""
    names = ", ".join(f"{mesh or 'unnamed mesh'} {cm:.2f} cm at ({', '.join(f'{c:.3g}' for c in at)})"
                      for mesh, cm, at in crumbs[:shown])
    more = f" and {len(crumbs) - shown} more" if len(crumbs) > shown else ""
    n = len(crumbs)
    text = (f"{n} piece{'s' if n > 1 else ''} of the hair mesh too small to be a lock ({names}{more}): "
            f"no hair; clean the model")
    if stored:
        text += f". Press Detect locks to drop {stored} lock{'s' if stored > 1 else ''} made from them"
    return text


def spine_turn(points: Sequence[Sequence[float]]) -> float:
    """Degrees a spine turns, summed over its corners (segments of no length skipped)."""
    segs = [[b - a for a, b in zip(p, q)] for p, q in zip(points, points[1:])]
    segs = [s for s in segs if any(s)]
    total = 0.0
    for s, t in zip(segs, segs[1:]):
        dot = _dot(s, t)
        total += math.degrees(math.acos(max(-1.0, min(1.0, dot))))
    return total


def winds(turn_deg: float, length_over_size: float) -> bool:
    """A spine that turns a lot and is much longer than its mesh is wide: it zigzags over the piece."""
    return turn_deg > config.WINDING_TURN_DEG and length_over_size > config.WINDING_LEN_OVER_SIZE


def winding_text(found: Sequence[tuple[str, float, float]], shown: int = 3) -> str:
    """The warning about pieces whose spine winds, (lock name, spine cm, length / mesh size) each, or ""."""
    if not found:
        return ""
    names = ", ".join(f"{name}: spine {cm:.0f} cm, {ratio:.1f} x its mesh's size" for name, cm, ratio in found[:shown])
    more = f" and {len(found) - shown} more" if len(found) > shown else ""
    return (f"spine winds over its mesh ({names}{more}): it may not be one lock; look at its hair, split the piece "
            f"in the model or leave the lock out")


def match_locks(pieces: Sequence[MeshPiece], locks: Sequence["object"], next_id: int) -> DetectReport:
    """Match hair-mesh pieces to existing locks (model.Lock): by name, then root distance, then shape.

    A match by name with the root still close is "ok"; a match by position or shape only is "unsure";
    a piece matching nothing gets a new id from `next_id` upward. Each lock matches at most one piece.

    Distances are relative to the lock's size, `scale = max(lock.length, piece.length)`, so the rule
    does not depend on scene units (thresholds in `config.MATCH_*`):

    1. same name, root moved <= 0.5 x scale  -> "ok"
    1b. piece without a name, root and length unchanged (<= 1e-5 x scale) -> "ok"
    2. same name, root farther               -> "unsure" (the lock moved a lot)
    3. root moved <= 0.25 x scale and length within x1.5  -> "unsure" (renamed, or the mesh has no names)
    4. root moved <= 1 x scale, length within x1.1 and, when the lock stores a `direction`, direction
       within ~25 degrees (dot >= 0.9)  -> "unsure" (shape)

    Rules run in that order over all pieces; inside a rule the closest pair wins, so with two pieces
    near one lock the closer one takes it and the other goes on to the later rules (often "new").
    `model.Lock` stores no direction today, so rule 4 checks it only when the lock has the attribute.
    Matches come back in piece order, new ids are given in piece order, `orphaned` is sorted.
    """
    pieces = sorted(pieces, key=lambda p: p.index)
    free_pieces = {p.index: p for p in pieces}
    free_locks = {lk.id: lk for lk in locks}
    found: dict[int, Match] = {}

    def scale(p: MeshPiece, lk) -> float:
        return max(float(lk.length), float(p.length), 0.0)

    def by_name(close: bool):
        def score(p, lk):
            if not p.name or p.name != (getattr(lk, "mesh_name", "") or lk.name):   # t147: a renamed lock
                return None
            d = _dist(p.root, lk.root)
            if (d <= config.MATCH_NAME_ROOT_TOL * scale(p, lk)) != close:
                return None
            return d, "ok" if close else "unsure"
        return score

    def by_root(p, lk):
        d = _dist(p.root, lk.root)
        if d > config.MATCH_ROOT_TOL * scale(p, lk):
            return None
        if _length_ratio(p.length, lk.length) > config.MATCH_ROOT_LENGTH_RATIO:
            return None
        return d, "unsure"

    def by_shape(p, lk):
        d = _dist(p.root, lk.root)
        if d > config.MATCH_SHAPE_ROOT_TOL * scale(p, lk):
            return None
        if _length_ratio(p.length, lk.length) > config.MATCH_SHAPE_LENGTH_RATIO:
            return None
        direction = getattr(lk, "direction", None)
        if direction is not None:
            dot = _dot(p.direction, direction)
            if dot is not None and dot < config.MATCH_SHAPE_MIN_DOT:
                return None
        return d, "unsure"

    def unchanged(p, lk):
        # A piece without a name, at the same root and length as stored at the last Detect: the mesh
        # did not change there, so the match is sure (a hair mesh without per-lock names). A named
        # piece whose name changed stays "unsure" below, so a rename is shown to the user.
        if p.name:
            return None
        if _dist(p.root, lk.root) > config.MATCH_UNCHANGED_TOL * scale(p, lk):
            return None
        if abs(float(p.length) - float(lk.length)) > config.MATCH_UNCHANGED_TOL * scale(p, lk):
            return None
        return 0.0, "ok"

    for score in (by_name(True), unchanged, by_name(False), by_root, by_shape):
        cands = []
        for p in free_pieces.values():
            for lk in free_locks.values():
                hit = score(p, lk)
                if hit is not None:
                    cands.append((hit[0], p.index, lk.id, hit[1]))
        for _, pi, lid, status in sorted(cands):
            if pi in free_pieces and lid in free_locks:
                found[pi] = Match(piece=pi, lock_id=lid, status=status)
                del free_pieces[pi], free_locks[lid]

    for p in pieces:
        if p.index in free_pieces:
            found[p.index] = Match(piece=p.index, lock_id=next_id, status="new")
            next_id += 1
    return DetectReport(matches=[found[p.index] for p in pieces], orphaned=sorted(free_locks))


# ---------------------------------------------------------------------------
# Region split
# ---------------------------------------------------------------------------

def _locks_by_group(roots, groups_of) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for lid in sorted(roots):
        out.setdefault(groups_of.get(lid, ""), []).append(lid)
    return out


def _split_python(scalp_points, roots, groups_of, point_groups) -> list[int]:
    by_group = {g: [(lid, *roots[lid]) for lid in ids] for g, ids in _locks_by_group(roots, groups_of).items()}
    out = []
    for (px, py, pz), g in zip(scalp_points, point_groups):
        best, best_d = config.NO_OWNER, math.inf
        for lid, x, y, z in by_group.get(g, ()):
            d = (px - x) ** 2 + (py - y) ** 2 + (pz - z) ** 2
            if d < best_d:
                best, best_d = lid, d
        out.append(best)
    return out


class ScalpList(list):
    """A scalp's points (tuples) or groups (strings) that keep their numpy array (`arr`, read-only): the regions code
    turns the same 95 k points into an array in a dozen places per update (Goat: ~0.15 s). A plain list works too."""
    __slots__ = ("arr", "memo")

    def __init__(self, items, arr):
        super().__init__(items)
        arr.flags.writeable = False
        self.arr = arr
        self.memo: dict = {}     # callers' answers kept for this scalp


def _as_points(np, scalp_points):
    """`scalp_points` as an (n, 3) float64 array: its kept array (`ScalpList`), else made."""
    a = getattr(scalp_points, "arr", None)
    if a is not None and len(a) == len(scalp_points):
        return a
    return np.asarray(scalp_points, dtype=np.float64).reshape(-1, 3)


def _as_groups(np, point_groups, as_str=False):
    """`point_groups` as an object array: its kept array (`ScalpList`, made of strings), else made (`as_str`: each
    turned into a string)."""
    a = getattr(point_groups, "arr", None)
    if a is not None and len(a) == len(point_groups):
        return a
    if as_str:
        return np.asarray([str(g) for g in point_groups], dtype=object)
    return np.asarray(list(point_groups), dtype=object)


def _split_numpy(scalp_points, roots, groups_of, point_groups) -> list[int]:
    import numpy as np

    pts = _as_points(np, scalp_points)
    grp = np.asarray(point_groups, dtype=object)
    out = np.full(len(pts), config.NO_OWNER, dtype=np.int64)
    for g, ids in _locks_by_group(roots, groups_of).items():
        rows = np.nonzero(grp == g)[0]
        if not len(rows):
            continue
        r = np.asarray([roots[i] for i in ids], dtype=np.float64)
        ids_arr = np.asarray(ids, dtype=np.int64)
        for start in range(0, len(rows), 8192):     # chunks keep the distance matrix small
            chunk = rows[start:start + 8192]
            d = ((pts[chunk, None, :] - r[None, :, :]) ** 2).sum(axis=2)
            out[chunk] = ids_arr[d.argmin(axis=1)]  # argmin keeps the first (lowest id) on a tie
    return out.tolist()


def split_regions(scalp_points: Sequence[tuple[float, float, float]],
                  roots: dict[int, tuple[float, float, float]],
                  groups_of: dict[int, str],
                  point_groups: Sequence[str]) -> list[int]:
    """`lock_owner` per scalp point: the nearest lock root among locks of the point's group (region),
    `config.NO_OWNER` where the group has no lock.

    Straight-line distance to the root; on a tie the lowest lock id wins. A lock missing from
    `groups_of` counts as group "". Uses numpy when present (Houdini ships it). Measured, 50k points x
    100 locks: numpy 0.04 s in 4 groups, 0.2 s all in one group; the pure-Python fallback 0.2 s / 0.75 s.
    """
    if len(scalp_points) != len(point_groups):
        raise ValueError(f"{len(scalp_points)} scalp points but {len(point_groups)} point groups")
    if not len(scalp_points):
        return []
    try:
        import numpy  # noqa: F401
    except ImportError:
        return _split_python(scalp_points, roots, groups_of, point_groups)
    return _split_numpy(scalp_points, roots, groups_of, point_groups)


class Oval(NamedTuple):
    """A lock's root area on the skin (note 49, the user 2026-12-04): the oval of its Width x Depth at the root handle,
    turned by its tilt. `a` the width axis and `b` the depth axis (unit vectors in the skin's plane), `sa` / `sb` the
    half Width / half Depth, scene units."""
    a: tuple[float, float, float]
    b: tuple[float, float, float]
    sa: float
    sb: float


class _OvalRows:
    """The ovals among `fps` (one per root of `r`, (k, 3)) with both halves > 0, for many points at once: `q(P)` is,
    per point of P (m, 3) and oval, x^2 + y^2 + z^2 in the oval's frame, the same float64 steps as `_oval_distance_rows`
    / `footprint_covers` per oval (each product and sum in the same order, only broadcast)."""

    def __init__(self, np, r, fps):
        self.np = np
        self.cols = np.asarray([j for j, f in enumerate(fps) if isinstance(f, Oval) and f.sa > 0 and f.sb > 0],
                               dtype=np.int64)
        if not len(self.cols):
            return
        ovs = [fps[j] for j in self.cols.tolist()]
        self.R = r[self.cols]
        self.A = np.asarray([f.a for f in ovs], dtype=np.float64)
        self.B = np.asarray([f.b for f in ovs], dtype=np.float64)
        self.N = np.asarray([(f.a[1] * f.b[2] - f.a[2] * f.b[1], f.a[2] * f.b[0] - f.a[0] * f.b[2],
                              f.a[0] * f.b[1] - f.a[1] * f.b[0]) for f in ovs], dtype=np.float64)
        self.SA = np.asarray([f.sa for f in ovs], dtype=np.float64)
        self.SB = np.asarray([f.sb for f in ovs], dtype=np.float64)
        self.S = np.asarray([max(f.sa, f.sb) for f in ovs], dtype=np.float64)

    def q(self, P):
        dd = P[:, None, :] - self.R[None, :, :]
        d0, d1, d2 = dd[:, :, 0], dd[:, :, 1], dd[:, :, 2]
        x = (d0 * self.A[:, 0] + d1 * self.A[:, 1] + d2 * self.A[:, 2]) / self.SA
        y = (d0 * self.B[:, 0] + d1 * self.B[:, 1] + d2 * self.B[:, 2]) / self.SB
        z = (d0 * self.N[:, 0] + d1 * self.N[:, 1] + d2 * self.N[:, 2]) / self.S
        return x * x + y * y + z * z


def _oval_z(d, fp: Oval):
    """The part of d = p - root along the oval's normal (a x b), over its larger half: an oval is the middle of an
    ellipsoid with that third half, not a cylinder through the head (t119: a drawn lock's oval on the forehead covered
    skin at the back of the head, 14 cm behind it along its normal). `d` one vector or (n, 3) rows."""
    a, b = fp.a, fp.b
    n = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    s = max(fp.sa, fp.sb)
    if hasattr(d, "ndim") and d.ndim == 2:
        return (d[:, 0] * n[0] + d[:, 1] * n[1] + d[:, 2] * n[2]) / s
    return (d[0] * n[0] + d[1] * n[1] + d[2] * n[2]) / s


def root_oval(axis, tangent, normal, tilt: float, width: float, depth: float) -> Oval:
    """The root area of a lock (note 49): its section at the root, Width x Depth, laid on the skin. `axis` is the
    spine's lock_axis at the root (across the width), `tangent` the spine's direction there, `normal` the skin's; the
    width axis turns by `tilt` (radians, right-handed about the tangent: lock_axis -> lock_minor, as the HDA turns it),
    then is laid in the skin's plane. An axis standing along the normal gives a circle of the larger half."""
    def unit(v):
        n = math.sqrt(sum(x * x for x in v))
        return tuple(x / n for x in v) if n > 1e-12 else (0.0, 0.0, 0.0)

    def cross(u, v):
        return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])

    t, n = unit(tangent), unit(normal)
    minor = cross(t, axis)
    c, s_ = math.cos(tilt), math.sin(tilt)
    a = tuple(c * x + s_ * y for x, y in zip(axis, minor))
    a = unit(tuple(x - n[k] * sum(a[j] * n[j] for j in range(3)) for k, x in enumerate(a)))
    sa, sb = 0.5 * max(float(width), 0.0), 0.5 * max(float(depth), 0.0)
    if a == (0.0, 0.0, 0.0) or n == (0.0, 0.0, 0.0):
        r = max(sa, sb)
        e1 = unit(cross(n if n != (0.0, 0.0, 0.0) else (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)))
        if e1 == (0.0, 0.0, 0.0):
            e1 = (0.0, 0.0, 1.0)
        return Oval(e1, unit(cross(n, e1)) if n != (0.0, 0.0, 0.0) else (1.0, 0.0, 0.0), r, r)
    return Oval(a, cross(n, a), sa, sb)


def oval_distance(p, root, fp) -> float:
    """A point's distance from a lock's root in its footprint's own frame (note 49, weighted): an `Oval`'s
    sqrt((d.a / sa)² + (d.b / sb)²), d = p - root, so <= 1 is inside the oval (`footprint_covers`); a radius: distance
    over it. inf for a footprint of no size."""
    if isinstance(fp, Oval):
        if fp.sa <= 0 or fp.sb <= 0:
            return math.inf
        d = (p[0] - root[0], p[1] - root[1], p[2] - root[2])
        x = (d[0] * fp.a[0] + d[1] * fp.a[1] + d[2] * fp.a[2]) / fp.sa
        y = (d[0] * fp.b[0] + d[1] * fp.b[1] + d[2] * fp.b[2]) / fp.sb
        z = _oval_z(d, fp)
        return math.sqrt(x * x + y * y + z * z)
    r = float(fp)
    return _dist(p, root) / r if r > 0 else math.inf


def oval_cm2(width: float, depth: float, unit_cm: float) -> float:
    """Area of a root oval Width x Depth (scene units) in cm²."""
    return math.pi / 4.0 * max(width, 0.0) * max(depth, 0.0) * unit_cm * unit_cm


def reach_floor(reach: dict, radii: dict) -> dict:
    """Max reach never cuts a lock's own root oval (the user's pick 3 after the L1-L5 repro, 2026-12-06: dragged
    towards 1 cm, hair_base_20's reach emptied skin inside its oval and its neighbours took it). Per lock its reach
    (scene units, None: no limit), raised to the farthest its footprint reaches from the root: an `Oval`'s larger half
    (a point inside it is at most that far: x² sa² + y² sb² + z² max² <= max²), a radius itself, with a hair of margin
    for rounding. A reach already that far is returned as it was (Helen's 25 cm: the split as before)."""
    out = {}
    for lid, r in reach.items():
        fp = radii.get(lid, 0.0)
        far = max(fp.sa, fp.sb) if isinstance(fp, Oval) else max(float(fp), 0.0)
        out[lid] = r if r is None or far <= 0 or float(r) >= far * (1 + 1e-9) else far * (1 + 1e-9)
    return out


def footprint_covers(p, root, fp) -> bool:
    """Whether a lock's footprint covers point `p`: `fp` a radius (the rule before note 49: within it of the root) or
    an `Oval` ((d.a / sa)² + (d.b / sb)² <= 1, d = p - root; an oval with a zero half covers nothing)."""
    if isinstance(fp, Oval):
        if fp.sa <= 0 or fp.sb <= 0:
            return False
        d = (p[0] - root[0], p[1] - root[1], p[2] - root[2])
        x = (d[0] * fp.a[0] + d[1] * fp.a[1] + d[2] * fp.a[2]) / fp.sa
        y = (d[0] * fp.b[0] + d[1] * fp.b[1] + d[2] * fp.b[2]) / fp.sb
        z = _oval_z(d, fp)
        return x * x + y * y + z * z <= 1.0
    return _dist(p, root) <= max(float(fp), 0.0)


def region_owners(scalp_points: Sequence[tuple[float, float, float]],
                  roots: dict[int, tuple[float, float, float]],
                  radii: dict[int, float | Oval],
                  groups_of: dict[int, str],
                  point_groups: Sequence[str],
                  mesh_near: Sequence[Sequence[tuple[float, int]]] | None = None,
                  mesh_share: float = 0.0, every_lock: bool = True,
                  influence: dict[int, float] | None = None,
                  reach: dict[int, float] | None = None,
                  influence_mask: dict[int, Sequence[float]] | None = None,
                  mesh_over: float = 0.0, mesh_over_max: float = math.inf,
                  stats: dict | None = None, oval_max: float = math.inf,
                  past_band: float | None = None, territory: dict | None = None,
                  shrink: bool = False, adjacency: Adjacency | None = None) -> list[list[int]]:
    """Locks growing hair at each scalp point: every lock of the point's group whose footprint covers
    it (`footprint_covers`: distance to its root <= its radius, or inside its root `Oval`, note 49), else the lock of the group
    whose MESH lies nearest over it (`mesh_near`: per point, (distance, lock) to each lock's hair mesh;
    locks within `mesh_share` of the nearest share), else the nearest lock root of the group, else none.

    Stacked locks (Helen's fringe layers: roots 1-4 mm apart, under one scalp polygon) share the
    patch they stand on instead of the nearest one taking it all; the HDA divides a shared patch's
    density between its owners, so the strand count of the scalp does not change. The footprint comes
    first so a cap lying on another one's root keeps its own root area. Past the footprints the scalp
    goes to the lock lying over it: by nearest root, Helen's 0.8 cm wide fringe locks owned 8 x 8 cm of
    scalp, and 59 % of roots spread at the set density sat over 1 cm from their own lock's mesh (under a
    neighbour's). Every lock of a group that has points gets at least its nearest point (`every_lock`;
    False for a few points of the scalp only, a deleted drawn lock's skin given back: there it would hand every
    lock one of them). Lists are sorted by distance (nearest first), a tie by lock id.

    Note 49 (lead, 2026-12-06): Update regions passes no `mesh_near` with root ovals: skin no oval covers goes to the
    nearest root, never to a mesh lying over it from far away (Helen's crown went to a fringe lock whose root was 21 cm
    away). `mesh_near` stays for the rule before note 49.

    Note 49, weighted (the user, 2026-12-06): with `influence` (per lock) the skin no footprint covers goes to the lock
    with the least score = d / influence, d the point's distance in the lock's root oval's own frame (`oval_distance`:
    each axis over that oval's half-axis, so d <= 1 is the oval; a circle footprint: distance over its radius); a tie to
    the lowest id. A lock of influence 0 takes only its footprint; a point no lock claims stays bare ([]).
    `reach` (the user, 2026-12-06: Max reach, in cm on the panel; here in scene units, per lock, None: no limit): with
    `influence`, a point farther from a lock's root (straight line) than its reach is never that lock's, by its oval,
    the weighted rule, the mesh limit's nearest mesh, the fallback or `every_lock`: past its reach the lock is not
    there. Influence does not scale it. `oval_max`: the weighted pick takes a lock only within that oval distance d
    (`config.REGION_WEIGHT_OVALS`, kept from the Influence limit of 10 oval sizes so Helen's split stays as it was);
    a point past it for every passing lock goes to the fallback. A bigger root claims more skin, its shape carries
    over, and the inner locks of a cluster keep theirs.
    `influence_mask` (the user, 2026-12-06: Influence works like density, parm x mask): per lock, a factor per scalp
    point (0..1; a lock not in it: 1), multiplied into its influence there. It never acts inside a footprint; where a
    lock's product is 0 the next-best lock takes the point, bare only when every lock is 0 there. 1 everywhere is the
    plain geometric split; 0.5 / 2 move the boundary toward / away from the lock (equal ovals 6 radii apart: 3 / 3,
    2 from A at A = 0.5, 4 at A = 2).
    With `influence` AND `mesh_near` (the user, 2026-12-06: the mesh limit) a lock claims open skin only where its own
    mesh lies over it: its mesh distance there within `mesh_over` of the nearest mesh's and at most `mesh_over_max`
    (the layers stacked over that skin); among those the least score wins. Where none of them can (no mesh lies over,
    or their influence is 0 / past the limit) the rule before note 49 decides: the nearest mesh of a lock of influence
    > 0 (layers within `mesh_share` share), else its nearest root, else bare. `stats["mesh_fallback"]` counts those
    points. Above Influence 1 (the user's pick 1 after the L1-L5 repro, 2026-12-06: Influence did nothing around a
    fringe lock, where its own mesh is the only one passing) a lock is a candidate past the mesh limit too, on skin
    under a neighbour's mesh, by the same least d / Influence and within its reach and `oval_max`: where its effective
    influence (x its mask) is over 1. At 1 and below the mesh limit is as before, so a scene whose every Influence is
    <= 1 splits the same to the bit. `past_band` (scene units per unit of Influence over 1; the user's pick "grow by
    distance", 2026-12-06: past the mesh limit at once, bang_03 went 2,033 -> 10,628 strands at 1.05): past its mesh
    a lock is a candidate only within (effective influence - 1) x `past_band` (straight line) of its territory, the
    points where it passes the mesh limit or its root oval covers (`config.INFLUENCE_BAND_CM`: 1.1 -> 1 cm, 2 -> 10 cm).
    None: no band (any distance). `territory`: `band_territory` of the whole scalp, when these points are only part of
    it (`region_owners_local`); else it is measured on these points.
    `shrink` (the user's pick (a), 2026-12-06: from 0.15 to 1 nothing moved around a fringe lock, and a band in cm
    emptied Helen's fringe locks, ~1 cm deep, by 0.88): the split is made as if every effective influence under 1 were
    1 (its Compete territory), then a lock gives up, from its edge inwards, the skin of it whose depth (distance to the
    nearest point of its group it does not own) is at most (1 - effective influence) x its deepest point's depth,
    never inside its own root oval; that skin is split again by the same rules without it (`_shrink_split`). False:
    the rule before (d / Influence below 1 too, 0 only the oval). With `stats`, `stats["first"]`: the owners before
    any lock gives skin up and before `every_lock` (what `region_owners_local` starts from next time).
    `adjacency` (`Adjacency`, with `past_band` and `shrink`; the user's pick "Influence growth stays connected,
    measured along the skin", 2026-12-06: bang_03 took a forehead patch 10-15 cm from its root strip): the band above 1
    is a walk over the prims that touch (`band_geodesic`), not a straight line, and a lock keeps only the prims a chain
    of its own links to its territory; the others are split again without it (`_settle`).

    W3 (v0.3 speed round): in numpy when present, the same owners as `_region_owners_python` (the rule as first
    written, kept as the reference and the fallback): the same float64 distances (dx² + dy², + dz², then the square
    root), the same tie order. Helen's fine scalp: 3.2 s -> well under 0.1 s. `mesh_near` may also be a `MeshNear`
    (flat arrays, what the adapter reads from `region_mesh` in bulk).
    """
    if mesh_near is not None and len(mesh_near) != len(scalp_points):
        raise ValueError(f"{len(scalp_points)} scalp points but {len(mesh_near)} mesh distance lists")
    if len(scalp_points) != len(point_groups):
        raise ValueError(f"{len(scalp_points)} scalp points but {len(point_groups)} point groups")
    if shrink and stats is not None:
        stats["keep_first"] = True
    if (adjacency is not None and territory is None and past_band is not None and influence is not None
            and mesh_near is not None):
        territory = band_geodesic(scalp_points, point_groups, roots, radii, groups_of, mesh_near, influence, adjacency,
                                  past_band, reach, mesh_over, mesh_over_max, influence_mask)
    try:
        import numpy  # noqa: F401
    except ImportError:
        return _region_owners_python(scalp_points, roots, radii, groups_of, point_groups,
                                     None if mesh_near is None else list(mesh_near), mesh_share, every_lock,
                                     influence, reach, influence_mask, mesh_over, mesh_over_max, stats, oval_max,
                                     past_band, territory, shrink)
    return _region_owners_numpy(scalp_points, roots, radii, groups_of, point_groups, mesh_near, mesh_share, every_lock,
                                influence, reach, influence_mask, mesh_over, mesh_over_max, stats, oval_max, past_band,
                                territory, shrink)


class MeshNear:
    """Per scalp point, (distance, lock) to each lock's hair mesh, as flat arrays: `start[i]:start[i + 1]` of `dist` /
    `lock` are point i's entries, in the order `region_mesh` wrote them. Reads like the list of lists it replaces
    (`len`, `[i]` -> [(d, lock), ...]) for callers that walk it point by point."""

    def __init__(self, dist, lock, counts):
        import numpy as np
        self.dist = np.asarray(dist, dtype=np.float64).reshape(-1)
        self.lock = np.asarray(lock, dtype=np.int64).reshape(-1)
        counts = np.asarray(counts, dtype=np.int64).reshape(-1)
        self.start = np.concatenate([[0], np.cumsum(counts)]).astype(np.int64)
        if int(self.start[-1]) != len(self.dist) or len(self.dist) != len(self.lock):
            raise ValueError("MeshNear: counts do not add up to the entries")
        self.uniform = None     # every point lists the same locks in the same order (`_mesh_matrix`), once known
        self.matrix = None      # the last `_mesh_matrix` of it: (n, columns, the array, read-only)

    @classmethod
    def from_lists(cls, mesh_near):
        import numpy as np
        counts = [len(x) for x in mesh_near]
        dist = np.fromiter((d for row in mesh_near for d, _l in row), np.float64, sum(counts))
        lock = np.fromiter((lid for row in mesh_near for _d, lid in row), np.int64, sum(counts))
        return cls(dist, lock, counts)

    def __len__(self):
        return len(self.start) - 1

    def __getitem__(self, i):
        a, b = int(self.start[i]), int(self.start[i + 1])
        return [(float(d), int(lid)) for d, lid in zip(self.dist[a:b], self.lock[a:b])]

    def take(self, idx):
        """The entries of points `idx`, in that order (a MeshNear of len(idx))."""
        import numpy as np
        idx = np.asarray(idx, dtype=np.int64).reshape(-1)
        counts = self.start[idx + 1] - self.start[idx]
        # each point's entries in turn: its start, then +1 per entry (the ranges of the points, at once)
        offs = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int64)
        sel = np.repeat(self.start[idx] - offs, counts) + np.arange(int(counts.sum()), dtype=np.int64)
        out = MeshNear(self.dist[sel], self.lock[sel], counts)
        if self.uniform and len(idx):
            out.uniform = True      # the same locks per point, in the same order
        return out


def _dist_rows(np, p, r):
    """`_dist` of every point of `p` (n, 3) to every root of `r` (k, 3), (n, k), bit for bit Python's floats:
    `(x - y) ** 2` is the C library's pow (MSVC's is not always x * x: ~1 in 2,000 differ by an ulp; numpy's power
    with an ARRAY exponent calls it too, a scalar 2 takes numpy's square), and `sum` adds floats with Neumaier's
    compensation since Python 3.12 (a plain sum differed by an ulp, which flips a footprint test or a tie)."""
    import sys
    sq = []
    for a in range(3):
        diff = p[:, None, a] - r[None, :, a]
        sq.append(np.power(diff, np.full(diff.shape, 2.0)))
    if sys.version_info < (3, 12):
        return np.sqrt((sq[0] + sq[1]) + sq[2])
    # CPython's float sum from 0: t = f + x; c += (f - t) + x if |f| >= |x| else (x - t) + f; result f + c
    f = sq[0].copy()            # 0 + x0 is exact, c stays 0
    c = np.zeros_like(f)
    for x in sq[1:]:
        t = f + x
        c += np.where(np.abs(f) >= np.abs(x), (f - t) + x, (x - t) + f)
        f = t
    f = np.where((c != 0) & np.isfinite(c), f + c, f)
    return np.sqrt(f)


def _shrinks(roots, influence, influence_mask, shrink, territory=None) -> bool:
    """`shrink` is on (`region_owners`) and some lock's effective influence is under 1 somewhere, or some lock grows
    along the skin (a `GeoBand` territory: its prims must stay linked)."""
    if not shrink or influence is None:
        return False
    if any(isinstance(T, GeoBand) for T in (territory or {}).values()):
        return True
    for lid in roots:
        v = max(float(influence.get(lid, 0.0)), 0.0)
        if v < 1.0:
            return True
        m = None if influence_mask is None else influence_mask.get(lid)
        if m is not None and any(v * float(x) < 1.0 for x in m):
            return True
    return False


def _effs(lid, influence, influence_mask, n):
    """The lock's effective influence per point (parm x mask), as the splits compute it."""
    v = max(float(influence.get(lid, 0.0)), 0.0)
    m = None if influence_mask is None else influence_mask.get(lid)
    return [v] * n if m is None else [v * float(x) for x in m]


def _raised(influence, influence_mask):
    """(influence, mask) of the first split of `_shrink_split`: every effective influence under 1 raised to 1. A lock
    with a mask and a parm of 1 or more: influence 1.0 x the product raised to 1 (the product once, times 1.0 in the
    split: the same float)."""
    infl1, mask1 = {}, {}
    for lid, v in influence.items():
        v = max(float(v), 0.0)
        m = None if influence_mask is None else influence_mask.get(lid)
        if v < 1.0:
            infl1[lid] = 1.0
        elif m is not None:
            infl1[lid] = 1.0
            mask1[lid] = [max(v * float(x), 1.0) for x in m]
        else:
            infl1[lid] = v
    return infl1, mask1


def _given_key(lid, roots, radii, groups_of, influence):
    """What of a lock besides its mask and its territory `_shrink_given` reads (`reuse`)."""
    return (roots.get(lid), radii.get(lid, 0.0), groups_of.get(lid, ""), influence.get(lid, 0.0))


def _same_mask(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    import numpy as np
    return len(a) == len(b) and bool(np.array_equal(np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)))


def _shrink_given(use_np, scalp_points, roots, radii, groups_of, point_groups, first, influence, influence_mask,
                  reuse=None, record=None):
    """{point: locks giving it up} (`_shrink_split` 2): per lock with an effective influence under 1, the points of its
    territory in `first` (the owners at 1) where it is under 1, outside its root oval, whose depth (distance to the
    nearest point of its group it does not own) is at most (1 - effective influence) x its deepest point's depth.
    numpy's matrix distances away from a limit, the exact `_dist_rows` near it: the same answer as the reference.
    A lock's points depend only on its root, oval, group, Influence, mask and its territory in `first` (the rest of its
    group is the group's points it does not own): `reuse` ({lock: (key, mask, points)} of an earlier call on the same
    scalp, given only for locks whose territory in `first` is the same) keeps a lock's points while its key and mask
    are the same (Goat, 76 locks: 13 depth searches, 2.6 s of every local update, for one lock edited). `record`: filled
    with {lock: (key, mask, points)} for the next call."""
    n = len(scalp_points)
    given: dict[int, set] = {}
    grp = list(point_groups)
    P = None
    ctx: dict = {}       # numpy's tables of `first`, made once for the locks searched
    for lid in sorted(roots):
        m = None if influence_mask is None else influence_mask.get(lid)
        key = _given_key(lid, roots, radii, groups_of, influence)
        old = None if reuse is None else reuse.get(lid)
        if old is not None and old[0] == key and _same_mask(old[1], m):
            for i in old[2]:
                given.setdefault(i, set()).add(lid)
            if record is not None:
                record[lid] = old
            continue
        got = _shrink_given_lock(use_np, scalp_points, roots, radii, groups_of, grp, first, influence,
                                 influence_mask, lid, n, P, ctx)
        if got is None:
            continue
        pts_, P = got
        if record is not None:
            record[lid] = (key, m, tuple(pts_))
        for i in pts_:
            given.setdefault(i, set()).add(lid)
    return given


def _shrink_given_lock(use_np, scalp_points, roots, radii, groups_of, grp, first, influence, influence_mask, lid, n, P,
                       ctx=None):
    """One lock's points of `_shrink_given` (sorted), and the points array; None for a lock not under 1. `ctx`: a dict
    for numpy's tables of `first` and the groups, shared by the locks of one call."""
    eff = _effs(lid, influence, influence_mask, n)
    if min(eff, default=1.0) >= 1.0:
        return None
    g = groups_of.get(lid, "")
    if use_np and ctx is not None:
        import numpy as np
        if "pt" not in ctx:      # every (point, owner) of `first`, and the points of each group
            lens = np.fromiter((len(o) for o in first), np.int64, n)
            ctx["pt"] = np.repeat(np.arange(n, dtype=np.int64), lens)
            ctx["lock"] = np.fromiter((l for o in first for l in o), np.int64, int(lens.sum()))
            ctx["grp"] = np.asarray(grp, dtype=object)
        if ("g", g) not in ctx:
            ctx[("g", g)] = ctx["grp"] == g
        in_g = ctx[("g", g)]
        own = np.zeros(n, dtype=bool)
        own[ctx["pt"][ctx["lock"] == lid]] = True
        mine = np.nonzero(in_g & own)[0].tolist()
        rest = np.nonzero(in_g & ~own)[0].tolist()
    else:
        rows = [i for i in range(n) if grp[i] == g]
        mine = [i for i in rows if lid in first[i]]
        rest = [i for i in rows if lid not in first[i]]
    fp = radii.get(lid, 0.0)
    cand = [i for i in mine if eff[i] < 1.0 and not footprint_covers(scalp_points[i], roots[lid], fp)]
    if not cand or not rest:
        return [], P
    if use_np:
        import numpy as np
        if P is None:
            P = _as_points(np, scalp_points)
        M, R = P[mine], P[rest]
        approx, near = _nearest_cells(np, M, R)
        mg = _fast_margin(np, M, R)

        def exact(k):
            return float(_dist_rows(np, M[k:k + 1], R[near[k]]).min())
        top = float(approx.max())
        deep = max(exact(k) for k in np.nonzero(approx >= top - 2 * mg)[0].tolist())
        pos = {i: k for k, i in enumerate(mine)}
        hit = []
        for i in cand:
            k, lim = pos[i], (1.0 - eff[i]) * deep
            hit.append(bool(exact(k) <= lim) if abs(approx[k] - lim) <= mg else bool(approx[k] <= lim))
    else:
        depth = {i: min(_dist(scalp_points[i], scalp_points[j]) for j in rest) for i in mine}
        deep = max(depth.values())
        hit = [depth[i] <= (1.0 - eff[i]) * deep for i in cand]
    return [i for i, h in zip(cand, hit) if h], P


def _cells_of(np, c):
    """{cell (x, y, z): the rows of `c` (n, 3 int64 cells) in it, ascending}, cells in the order they first show (the
    dict a row-by-row loop built, without the loop: 95 k rows a lock under Influence 1 took ~0.07 s)."""
    if not len(c):
        return {}
    c0 = c - c.min(axis=0)
    span = c0.max(axis=0) + 1
    key = (c0[:, 0] * span[1] + c0[:, 1]) * span[2] + c0[:, 2]
    order = np.argsort(key, kind="stable")
    ks = key[order]
    cut = np.concatenate([[0], np.nonzero(np.diff(ks))[0] + 1, [len(ks)]])
    first = order[cut[:-1]]          # each cell's first row: the cells in the order they first show
    out = {}
    for j in np.argsort(first, kind="stable").tolist():
        rows = order[cut[j]:cut[j + 1]]
        out[tuple(int(v) for v in c[rows[0]])] = rows.astype(np.int64)
    return out


def _nearest_cells(np, M, R):
    """Per point of `M` (n, 3): (its distance to the nearest point of `R` (m, 3) by `_min_dist_fast`, the indices of
    `R` that hold that nearest point). `R` is binned in cells of h (a 16th of `M`'s extent); the points of one cell of
    `M` take the cells within k of it, which hold every point nearer than k x h, k doubled until the nearest is
    within it (a margin short), else all of `R`."""
    n = len(M)
    approx = np.full(n, np.inf)
    cand = [np.zeros(0, dtype=np.int64)] * n
    if not n or not len(R):
        return approx, cand
    lo = np.minimum(M.min(axis=0), R.min(axis=0))
    h = max(float((M.max(axis=0) - M.min(axis=0)).max()) / 16.0, 1e-9)
    mg = _fast_margin(np, M, R)
    cr = np.floor((R - lo) / h).astype(np.int64)
    cm = np.floor((M - lo) / h).astype(np.int64)
    # R's points by cell (a cell as one number, x major, z minor; each cell's points ascending): the cells of a cube are
    # a run of numbers per (x, y), so a cube's points are slices, in the order a loop over x, y, z gathered them
    span = np.maximum(cr.max(axis=0), cm.max(axis=0)) + 1
    key = (cr[:, 0] * span[1] + cr[:, 1]) * span[2] + cr[:, 2]
    order = np.argsort(key, kind="stable")
    ks = key[order]
    n_cells = int(np.count_nonzero(np.diff(ks))) + 1
    every = np.arange(len(R), dtype=np.int64)
    groups = _cells_of(np, cm)
    none = np.zeros(0, dtype=np.int64)
    for (cx, cy, cz), todo in groups.items():
        k = 1
        while len(todo):
            if (2 * k + 1) ** 3 >= n_cells:
                got = every
            else:
                z0, z1 = max(cz - k, 0), min(cz + k, int(span[2]) - 1)
                xs = np.arange(max(cx - k, 0), min(cx + k, int(span[0]) - 1) + 1, dtype=np.int64)
                ys = np.arange(max(cy - k, 0), min(cy + k, int(span[1]) - 1) + 1, dtype=np.int64)
                got = none
                if z0 <= z1 and len(xs) and len(ys):
                    base = ((xs[:, None] * span[1] + ys[None, :]) * span[2]).reshape(-1)
                    a = np.searchsorted(ks, base + z0, side="left")
                    b = np.searchsorted(ks, base + z1, side="right")
                    parts = [order[i:j] for i, j in zip(a.tolist(), b.tolist()) if j > i]
                    if parts:
                        got = np.concatenate(parts).astype(np.int64)
            if len(got):
                d = _min_dist_fast(np, M[todo], R[got])
                done = d <= k * h - 2 * mg if got is not every else np.ones(len(todo), dtype=bool)
                for t, dd in zip(todo[done].tolist(), d[done].tolist()):
                    approx[t] = dd
                    cand[t] = got
                todo = todo[~done]
            k *= 2
    return approx, cand


def _shrink_again(split, scalp_points, roots, radii, groups_of, point_groups, mesh_near, mesh_share, infl1, mask1,
                  reach, mesh_over, mesh_over_max, oval_max, past_band, territory, given, stats=None):
    """The points given up split again (`_shrink_split` 3) by `split` (a core, or `region_owners`), every lock that
    gave a point up at influence 0 there (its root oval is not there, so it is no candidate, nor in the fallback):
    {point: owners}."""
    if not given:
        return {}
    idx = sorted(given)
    sub_mesh = None
    if mesh_near is not None:
        sub_mesh = mesh_near.take(idx) if isinstance(mesh_near, MeshNear) else [mesh_near[i] for i in idx]
    if _has_numpy():
        # the same values as the lists below, as arrays (every lock that gave a point up: ~80 x 16 k on Goat)
        import numpy as np
        ia = np.asarray(idx, dtype=np.int64)
        mask2 = {lid: np.asarray(m, dtype=np.float64)[ia] for lid, m in mask1.items()}
        lens = np.fromiter((len(given[i]) for i in idx), np.int64, len(idx))
        gpos = np.repeat(np.arange(len(idx), dtype=np.int64), lens)
        glid = np.fromiter((l for i in idx for l in given[i]), np.int64, int(lens.sum()))
        order = np.argsort(glid, kind="stable")
        gpos, glid = gpos[order], glid[order]
        cuts = np.nonzero(np.diff(glid))[0] + 1
        for pos, lids in zip(np.split(gpos, cuts), np.split(glid, cuts)):
            if not len(lids):
                continue
            lid = int(lids[0])
            arr = mask2[lid].copy() if lid in mask2 else np.ones(len(idx))
            arr[pos] = 0.0
            mask2[lid] = arr
    else:
        mask2 = {lid: [m[i] for i in idx] for lid, m in mask1.items()}
        for lid in {l for ls in given.values() for l in ls}:
            base = mask2.get(lid, [1.0] * len(idx))
            mask2[lid] = [0.0 if lid in given[i] else base[k] for k, i in enumerate(idx)]
    again = split([scalp_points[i] for i in idx], roots, radii, groups_of, [point_groups[i] for i in idx], sub_mesh,
                  mesh_share, False, infl1, reach, mask2, mesh_over, mesh_over_max, stats, oval_max, past_band,
                  territory)
    return dict(zip(idx, again))


def _shrink_split(core, use_np, scalp_points, roots, radii, groups_of, point_groups, mesh_near, mesh_share, every_lock,
                  influence, reach, influence_mask, mesh_over, mesh_over_max, stats, oval_max, past_band, territory,
                  shrink):
    """`region_owners` with `shrink` while some effective influence is under 1 (the user's pick (a), 2026-12-06),
    through `core` (the numpy or the reference split, without it):
    1. the split with every effective influence under 1 raised to 1 (a lock at 0.5 competes as at 1): its Compete
       territory. An effective influence over 1 stays (x its mask, raised to 1 where under);
    2. a lock gives up the points of it `_shrink_given` names: from its edge inwards, a share 1 - influence of its
       depth;
    3. those points are split again by the same rules without the locks that gave each up (`_shrink_again`).
    `stats["mesh_fallback"]`: the points the fallback decided in 1 and in 3 (a point given up counts in both);
    `stats["first"]`: the owners of 1."""
    infl1, mask1 = _raised(influence, influence_mask)
    if territory is None and past_band is not None and mesh_near is not None:   # above 1: from the influence set
        territory = band_territory(scalp_points, point_groups, roots, radii, groups_of, mesh_near, influence, reach,
                                   mesh_over, mesh_over_max)
    st1: dict = {}
    first = core(scalp_points, roots, radii, groups_of, point_groups, mesh_near, mesh_share, False, infl1, reach,
                 mask1 or None, mesh_over, mesh_over_max, st1, oval_max, past_band, territory)
    rec: dict = {}
    given = _shrink_given(use_np, scalp_points, roots, radii, groups_of, point_groups, first, influence,
                          influence_mask, record=rec)
    st2: dict = {}
    out = _settle(core, scalp_points, roots, radii, groups_of, point_groups, mesh_near, mesh_share, infl1, mask1, reach,
                  mesh_over, mesh_over_max, oval_max, past_band, territory, first, given, st2)
    if every_lock:
        covered = {lid for own in out for lid in own}
        for lid, i in _nearest_points(scalp_points, point_groups, roots, groups_of, None, reach).items():
            if lid not in covered:
                out[i].append(lid)
    if stats is not None:
        stats["mesh_fallback"] = st1.get("mesh_fallback", 0) + st2.get("mesh_fallback", 0)
        stats["first"] = first
        stats["given"] = rec
    return out


def band_territory(scalp_points, point_groups, roots, radii, groups_of, mesh_near, influence, reach=None,
                   mesh_over=0.0, mesh_over_max=math.inf, as_index=False) -> dict:
    """Pick 1's band (the user's "grow by distance", 2026-12-06): per lock above Influence 1 (the parm, not its mask),
    its territory over the whole scalp, an (m, 3) float64 array: the points of its group within its reach where it
    passes the mesh limit (its mesh within `mesh_over` of the nearest mesh of the locks there, and within
    `mesh_over_max`) or its root oval covers. Past its mesh the lock grows from these points only."""
    import numpy as np
    pts = _as_points(np, scalp_points)
    n = len(pts)
    grp = _as_groups(np, point_groups)
    out: dict[int, object] = {}
    big = {lid for lid in roots if max(float(influence.get(lid, 0.0)), 0.0) > 1.0}
    if not big:
        return out
    col = {lid: k for k, lid in enumerate(sorted(roots))}
    MD = _mesh_matrix(mesh_near, n, col)
    for g, ids in _locks_by_group(roots, groups_of).items():
        js = [j for j, i in enumerate(ids) if i in big]
        rows = np.nonzero(grp == g)[0]
        if not js or not len(rows):
            continue
        r = np.asarray([roots[i] for i in ids], dtype=np.float64)
        rch = np.asarray([np.inf if reach is None or reach.get(i) is None else float(reach[i]) for i in ids],
                         dtype=np.float64)
        cols_g = [col[i] for i in ids]
        tm = {j: np.zeros(len(rows), dtype=bool) for j in js}
        for start in range(0, len(rows), 4096):
            chunk = rows[start:start + 4096]
            d = _dist_rows(np, pts[chunk], r)
            inr = d <= rch[None, :]
            mc = np.where(inr, MD[chunk][:, cols_g], np.inf)
            dmin = mc.min(axis=1)
            for j in js:
                t = np.isfinite(mc[:, j]) & (mc[:, j] <= dmin + mesh_over) & (mc[:, j] <= mesh_over_max)
                t |= _inside_rows(np, pts[chunk], r[j], radii.get(ids[j], 0.0), d[:, j]) & inr[:, j]
                tm[j][start:start + len(chunk)] = t
        for j in js:
            out[ids[j]] = rows[tm[j]] if as_index else pts[rows[tm[j]]]
    return out


class Adjacency:
    """The scalp's prims that touch (share a point), as CSR arrays over the prims in order, and each link's length
    (the straight distance between the two prims' centres): the skin a lock's extra growth walks over (the user's pick
    "Influence growth stays connected, measured along the skin", 2026-12-06)."""

    def __init__(self, n, pairs, points):
        import numpy as np
        pr = np.asarray(pairs, dtype=np.int64).reshape(-1, 2)
        pr = np.unique(np.concatenate([pr, pr[:, ::-1]]), axis=0) if len(pr) else pr
        pr = pr[pr[:, 0] != pr[:, 1]]
        P = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        self.n = int(n)
        self.indptr = np.concatenate([[0], np.cumsum(np.bincount(pr[:, 0], minlength=self.n))]).astype(np.int64)
        self.indices = pr[:, 1].copy()
        w = np.sqrt(((P[pr[:, 0]] - P[pr[:, 1]]) ** 2).sum(axis=1)) if len(pr) else np.zeros(0)
        self._nb = [None] * self.n
        ip, ix, wl = self.indptr.tolist(), self.indices.tolist(), w.tolist()
        for i in range(self.n):
            self._nb[i] = list(zip(ix[ip[i]:ip[i + 1]], wl[ip[i]:ip[i + 1]]))

    def neighbours(self, i):
        """[(prim, length), ...] of prim `i`."""
        return self._nb[i]


class GeoBand(NamedTuple):
    """A lock's territory (`band_territory`) for its growth above Influence 1, measured along the skin: `coords` its
    points (an (m, 3) array: `region_candidates` takes a straight-line band from it, never wider than this one),
    `seeds` their prim numbers on the whole scalp, `dist` the walk from them over `adj` per point (a coordinate tuple),
    only where it is within the lock's largest band. `seeds` is the piece of the territory (prims linked over `adj`)
    that holds the root oval (the lead's (a), 2026-12-06: bang_03's mesh lies over a forehead patch 5-13 cm from its
    root, its own at 1; it keeps it but grows only from its root's piece); `held` the whole territory, never given up."""
    coords: object
    seeds: frozenset
    dist: dict
    adj: Adjacency
    held: frozenset = frozenset()

    def at(self, p) -> float:
        return self.dist.get(tuple(float(x) for x in p), math.inf)

    def within(self, P, lims):
        import numpy as np
        return np.asarray([self.at(q) <= float(l) for q, l in zip(P.tolist(), np.asarray(lims).tolist())], dtype=bool)


def band_geodesic(scalp_points, point_groups, roots, radii, groups_of, mesh_near, influence, adjacency, past_band,
                  reach=None, mesh_over=0.0, mesh_over_max=math.inf, influence_mask=None) -> dict:
    """`band_territory` as `GeoBand`s: per lock above Influence 1, the walk over `adjacency` (prims of its group only)
    from its territory, up to (its largest effective influence - 1) x `past_band`."""
    import heapq
    import numpy as np
    idx = band_territory(scalp_points, point_groups, roots, radii, groups_of, mesh_near, influence, reach, mesh_over,
                         mesh_over_max, as_index=True)
    pts = _as_points(np, scalp_points)
    keys = [tuple(p) for p in pts.tolist()]
    grp = list(point_groups)
    out = {}
    for lid, terr in idx.items():
        terr_l = [int(i) for i in np.asarray(terr).tolist()]
        tset = set(terr_l)
        fp = radii.get(lid, 0.0)
        start = [i for i in terr_l if footprint_covers(scalp_points[i], roots[lid], fp)]
        if not start and terr_l:      # an oval on no prim: the territory prim nearest the root
            dd = [_dist(scalp_points[i], roots[lid]) for i in terr_l]
            start = [terr_l[dd.index(min(dd))]]
        piece = set(start)
        stack = list(start)
        while stack:
            i = stack.pop()
            for j, _w in adjacency.neighbours(i):
                if j in tset and j not in piece:
                    piece.add(j)
                    stack.append(j)
        seeds = sorted(piece)
        v = max(float(influence.get(lid, 0.0)), 0.0)
        m = None if influence_mask is None else influence_mask.get(lid)
        top = v * max((float(x) for x in m), default=1.0) if m is not None else v
        cut = (top - 1.0) * past_band
        g = groups_of.get(lid, "")
        seeds_l = [int(i) for i in np.asarray(seeds).tolist()]
        dist = {i: 0.0 for i in seeds_l}
        heap = [(0.0, i) for i in sorted(seeds_l)]
        while heap:
            d, i = heapq.heappop(heap)
            if d > dist.get(i, math.inf):
                continue
            for j, w in adjacency.neighbours(i):
                nd = d + w
                if nd <= cut and grp[j] == g and nd < dist.get(j, math.inf):
                    dist[j] = nd
                    heapq.heappush(heap, (nd, j))
        byc: dict = {}
        for i, d in dist.items():
            k = keys[i]
            byc[k] = min(d, byc.get(k, math.inf))
        out[lid] = GeoBand(pts[terr_l], frozenset(seeds_l), byc, adjacency, frozenset(terr_l))
    return out


def _detached(out, territory) -> dict:
    """{prim: locks}: per lock with a `GeoBand`, the prims it holds in `out` outside its territory that no chain of its
    prims (over the adjacency) links to its root's piece of the territory (the user's pick, 2026-12-06: bang_03 took a forehead patch 10-15 cm away)."""
    res: dict[int, set] = {}
    for lid, T in sorted((territory or {}).items()):
        if not isinstance(T, GeoBand):
            continue
        owned = {i for i, o in enumerate(out) if lid in o}
        if not owned:
            continue
        reached = set(T.seeds & owned)
        stack = sorted(reached)
        while stack:
            i = stack.pop()
            for j, _w in T.adj.neighbours(i):
                if j in owned and j not in reached:
                    reached.add(j)
                    stack.append(j)
        for i in owned - reached - T.held:
            res.setdefault(i, set()).add(lid)
    return res


def _settle(split, scalp_points, roots, radii, groups_of, point_groups, mesh_near, mesh_share, infl1, mask1, reach,
            mesh_over, mesh_over_max, oval_max, past_band, territory, first, given, stats=None):
    """From the first split (`first`): the points given up (`given`, {point: locks}) split again without those locks;
    then, while some lock above 1 holds prims not linked to its territory (`_detached`), those are given up too and
    split again, the locks that gave each up left out for good. Returns the owners (before `every_lock`)."""
    out = [list(o) for o in first]
    excl = {i: set(v) for i, v in given.items()}
    todo = dict(excl)
    nfb = 0
    for _round in range(256):
        st: dict = {}
        for i, own in _shrink_again(split, scalp_points, roots, radii, groups_of, point_groups, mesh_near, mesh_share,
                                    infl1, mask1, reach, mesh_over, mesh_over_max, oval_max, past_band, territory, todo,
                                    st).items():
            out[i] = list(own)
        nfb += st.get("mesh_fallback", 0)
        rel = _detached(out, territory)
        if not rel:
            break
        for i, ls in rel.items():
            excl.setdefault(i, set()).update(ls)
        todo = {i: excl[i] for i in rel}
    if stats is not None:
        stats["mesh_fallback"] = stats.get("mesh_fallback", 0) + nfb
    return out


def _inside_rows(np, P, root, fp, d):
    """Per point of `P` (n, 3): inside the footprint `fp` (a radius or an `Oval`) of the root `root`, `d` the points'
    distances to it (`_dist_rows`): the same float64 steps as `footprint_covers`."""
    if isinstance(fp, Oval):
        if not (fp.sa > 0 and fp.sb > 0):
            return np.zeros(len(P), dtype=bool)
        dd = P - np.asarray(root, dtype=np.float64)
        x = (dd[:, 0] * fp.a[0] + dd[:, 1] * fp.a[1] + dd[:, 2] * fp.a[2]) / fp.sa
        y = (dd[:, 0] * fp.b[0] + dd[:, 1] * fp.b[1] + dd[:, 2] * fp.b[2]) / fp.sb
        z = _oval_z(dd, fp)
        return x * x + y * y + z * z <= 1.0
    return d <= max(float(fp), 0.0)


def _min_dist_fast(np, P, T):
    """Per point of `P` (n, 3), its distance to the nearest point of `T` (m, 3), from |p|^2 + |t|^2 - 2 p.t (one
    matrix product a block): off by up to ~1e-7 of the scene's size, so callers test within a margin."""
    out = np.empty(len(P))
    if not len(T):
        out.fill(np.inf)
        return out
    c = T.mean(axis=0)              # centred: the squares stay small
    Tc = T - c
    t2 = (Tc * Tc).sum(axis=1)
    for a in range(0, len(P), 2048):
        Pc = P[a:a + 2048] - c
        d2 = (Pc * Pc).sum(axis=1)[:, None] + t2[None, :] - 2.0 * (Pc @ Tc.T)
        out[a:a + 2048] = np.sqrt(np.maximum(d2.min(axis=1), 0.0))
    return out


def _fast_margin(np, P, T) -> float:
    """How far `_min_dist_fast` may be off for these points: 1e-6 of their extent (a thousand times its error)."""
    if not len(P) or not len(T):
        return 0.0
    ext = float(max(np.abs(P).max(), np.abs(T).max()))
    return 1e-6 * max(ext, 1e-9)


def _within_of_set(np, P, T, lims):
    """Per point of `P` (n, 3): its distance to the nearest point of `T` (m, 3) is at most `lims` (n,), bit for bit
    `min(_dist(p, t)) <= lim`: numpy's plain distance first (in blocks), the exact `_dist_rows` only for points within
    a hair of their limit."""
    out = np.zeros(len(P), dtype=bool)
    if not len(P) or not len(T):
        return out
    fast = _min_dist_fast(np, P, T)
    out = fast <= lims
    near = np.nonzero(np.abs(fast - lims) <= _fast_margin(np, P, T))[0]
    for k in near.tolist():
        out[k] = bool(_dist_rows(np, P[k:k + 1], T).min() <= lims[k])
    return out


def _region_owners_numpy(scalp_points, roots, radii, groups_of, point_groups, mesh_near, mesh_share, every_lock,
                         influence=None, reach=None, influence_mask=None, mesh_over=0.0,
                         mesh_over_max=math.inf, stats=None, oval_max=math.inf, past_band=None, territory=None,
                         shrink=False):
    if _shrinks(roots, influence, influence_mask, shrink, territory):
        return _shrink_split(_region_owners_numpy, True, scalp_points, roots, radii, groups_of, point_groups, mesh_near,
                             mesh_share, every_lock, influence, reach, influence_mask, mesh_over, mesh_over_max, stats,
                             oval_max, past_band, territory, shrink)
    import numpy as np

    n = len(scalp_points)
    pts = _as_points(np, scalp_points)
    grp = _as_groups(np, point_groups)
    by_group = _locks_by_group(roots, groups_of)
    out: list[list[int]] = [[] for _ in range(n)]
    decided = np.zeros(n, dtype=bool)
    nearest_of: dict[int, int] = {}            # lock -> its nearest point (the first on a tie)
    near_root = np.full(n, -1, dtype=np.int64)  # per point the nearest root of its group (lowest id on a tie)
    fallback: dict[int, list[int]] = {}         # note 49 mesh limit: points no mesh-passing lock can claim
    use_mesh = influence is not None and mesh_near is not None
    if use_mesh:     # per point, each lock's mesh distance (inf where not listed; a lock listed twice: its least)
        col = {lid: k for k, lid in enumerate(sorted(roots))}
        MD = _mesh_matrix(mesh_near, n, col)
    band_terr = None
    if use_mesh and past_band is not None:
        band_terr = territory if territory is not None else band_territory(
            pts, point_groups, roots, radii, groups_of, mesh_near, influence, reach, mesh_over, mesh_over_max)
    for g, ids in by_group.items():
        rows = np.nonzero(grp == g)[0]
        if not len(rows):
            continue
        ids_arr = np.asarray(ids, dtype=np.int64)            # sorted ascending (_locks_by_group)
        r = np.asarray([roots[i] for i in ids], dtype=np.float64)
        fps = [radii.get(i, 0.0) for i in ids]
        rad = np.asarray([-1.0 if isinstance(f, Oval) else max(float(f), 0.0) for f in fps], dtype=np.float64)
        ovals = [(j, f) for j, f in enumerate(fps) if isinstance(f, Oval)]
        oq = _OvalRows(np, r, fps)       # every oval of the group at once
        rad_j = np.nonzero(rad > 0)[0]
        best_d = np.full(len(ids), np.inf)
        best_i = np.zeros(len(ids), dtype=np.int64)
        if influence is not None:   # note 49 weighted: each lock's influence and its reach (straight-line distance)
            infl = np.asarray([max(float(influence.get(i, 0.0)), 0.0) for i in ids], dtype=np.float64)
            rch = np.asarray([np.inf if reach is None or reach.get(i) is None
                              else float(reach[i]) for i in ids], dtype=np.float64)
            any_reach = bool((infl > 0).any())
            masked = [(j, np.asarray(influence_mask[i], dtype=np.float64)) for j, i in enumerate(ids)
                      if influence_mask is not None and i in influence_mask]
        # pick 1 band: each lock above Influence 1, its territory (`band_territory`, by column)
        terr = {} if band_terr is None else {j: band_terr[i] for j, i in enumerate(ids) if i in band_terr}
        for start in range(0, len(rows), 4096):
            chunk = rows[start:start + 4096]
            d = _dist_rows(np, pts[chunk], r)
            inr = d <= rch[None, :] if influence is not None else None    # within each lock's reach
            dn = d if inr is None else np.where(inr, d, np.inf)
            # nearest point per lock: strictly smaller wins, so the first point on a tie (chunks in point order); with
            # a reach, only a point within it (its nearest point past it: no point is)
            cmin = dn.argmin(axis=0)
            cd = dn[cmin, np.arange(len(ids))]
            better = cd < best_d
            best_d[better] = cd[better]
            best_i[better] = chunk[cmin[better]]
            # nearest root per point: argmin keeps the first column, the lowest lock id (min((d, lid)))
            if influence is None:
                near_root[chunk] = ids_arr[d.argmin(axis=1)]
            q = oq.q(pts[chunk]) if len(oq.cols) else None
            if influence is None:
                pass
            elif any_reach:
                dov = np.full(d.shape, np.inf)      # oval_distance per lock, the same float64 steps
                if q is not None:
                    dov[:, oq.cols] = np.sqrt(q)
                if len(rad_j):
                    dov[:, rad_j] = d[:, rad_j] / rad[rad_j]
                eff = np.repeat(infl[None, :], len(chunk), axis=0)
                for j, m in masked:     # the lock's Influence mask at these points (parm x mask)
                    eff[:, j] = infl[j] * m[chunk]
                ok = (eff > 0) & np.isfinite(dov) & inr & (dov <= oval_max)
                if use_mesh:    # a lock past its reach is no mesh there either
                    mc = np.where(inr, MD[chunk][:, [col[i] for i in ids]], np.inf)
                    dmin = mc.min(axis=1)
                    gate = np.isfinite(mc) & (mc <= dmin[:, None] + mesh_over) & (mc <= mesh_over_max)
                    past = eff > 1.0             # past the mesh limit above Influence 1 (pick 1, 2026-12-06)
                    if past_band is not None:    # ... within (Influence - 1) x past_band of its territory
                        band = np.zeros_like(past)
                        for j, T in terr.items():
                            need = np.nonzero(past[:, j] & ~gate[:, j] & ok[:, j])[0]
                            if len(need) and isinstance(T, GeoBand):     # along the skin
                                band[need, j] = T.within(pts[chunk[need]], (eff[need, j] - 1.0) * past_band)
                            elif len(need):
                                band[need, j] = _within_of_set(np, pts[chunk[need]], T,
                                                               (eff[need, j] - 1.0) * past_band)
                        past = band
                    ok &= gate | past
                w = np.where(ok, dov / np.where(eff > 0, eff, 1.0), np.inf)
                best = w.argmin(axis=1)
                win = np.isfinite(w[np.arange(len(chunk)), best])
                near_root[chunk] = np.where(win, ids_arr[best], -1)
                if use_mesh:     # the rule before note 49 among the locks of influence > 0
                    mf = np.where(eff > 0, mc, np.inf)
                    dm2 = mf.min(axis=1)
                    dr = np.where((eff > 0) & inr, d, np.inf)
                    for k in np.nonzero(~win)[0].tolist():
                        if np.isfinite(dm2[k]):
                            js = np.nonzero(mf[k] <= dm2[k] + max(mesh_share, 0.0))[0]
                            js = js[np.lexsort((ids_arr[js], mf[k, js]))]
                            fallback[int(chunk[k])] = ids_arr[js].tolist()
                        elif np.isfinite(dr[k]).any():
                            fallback[int(chunk[k])] = [int(ids_arr[int(dr[k].argmin())])]
            inside = d <= rad[None, :]
            if q is not None:           # note 49: inside the root oval (footprint_covers, the same float64 sums)
                inside[:, oq.cols] = q <= 1.0
            if inr is not None:
                inside &= inr
            rr, cc = np.nonzero(inside)
            if len(rr):
                # per point sorted by (distance, lock id): lexsort's last key is the primary one
                order = np.lexsort((ids_arr[cc], d[rr, cc], rr))
                rr, ll = rr[order], ids_arr[cc][order].tolist()
                bounds = np.nonzero(np.r_[True, rr[1:] != rr[:-1], True])[0].tolist()
                at = chunk[rr].tolist()
                for a, b in zip(bounds[:-1], bounds[1:]):
                    out[at[a]] = ll[a:b]
                decided[chunk[rr]] = True
        for j, lid in enumerate(ids):
            if np.isfinite(best_d[j]):
                nearest_of[lid] = int(best_i[j])
    # the lock whose mesh lies nearest over the point (layers within mesh_share share), for points no footprint covers
    if mesh_near is not None and influence is None:
        mn = mesh_near if isinstance(mesh_near, MeshNear) else MeshNear.from_lists(mesh_near)
        if len(mn.dist):
            pt_of = np.repeat(np.arange(n, dtype=np.int64), np.diff(mn.start))
            # an entry counts when its lock has a root and lies in the point's group: groups as numbers, locks looked
            # up among the sorted root ids
            names = sorted({str(x) for x in grp.tolist()} | {groups_of.get(lid, "") for lid in roots})
            code = {g: i for i, g in enumerate(names)}
            pt_code = np.fromiter((code[str(x)] for x in grp.tolist()), np.int64, n)
            rid = np.asarray(sorted(roots), dtype=np.int64)
            rcode = np.asarray([code[groups_of.get(lid, "")] for lid in rid.tolist()], dtype=np.int64)
            open_ = np.nonzero(~decided[pt_of])[0]          # entries of points no footprint covers
            e_pt, e_d, e_l = pt_of[open_], mn.dist[open_], mn.lock[open_]
            if len(rid):
                at = np.minimum(np.searchsorted(rid, e_l), len(rid) - 1)
                keep = (rid[at] == e_l) & (rcode[at] == pt_code[e_pt])
            else:
                keep = np.zeros(len(e_l), dtype=bool)
            e_pt, e_d, e_l = e_pt[keep], e_d[keep], e_l[keep]
            if len(e_pt):
                # entries are grouped by point (pt_of ascending): each point's nearest mesh, then only the entries
                # within mesh_share of it are sorted by (distance, lock id) (sorting all ~800 k took 0.2 s)
                starts = np.nonzero(np.r_[True, e_pt[1:] != e_pt[:-1]])[0]
                dmin = np.minimum.reduceat(e_d, starts)
                sel = e_d <= np.repeat(dmin, np.diff(np.r_[starts, len(e_pt)])) + max(mesh_share, 0.0)
                e_pt, e_d, e_l = e_pt[sel], e_d[sel], e_l[sel]
                order = np.lexsort((e_l, e_d, e_pt))           # by point, then (distance, lock id)
                e_pt, e_l = e_pt[order], e_l[order]
                bounds = np.nonzero(np.r_[True, e_pt[1:] != e_pt[:-1], True])[0].tolist()
                at, ll = e_pt.tolist(), e_l.tolist()
                for a, b in zip(bounds[:-1], bounds[1:]):
                    out[at[a]] = ll[a:b]
                decided[e_pt] = True
    rest = np.nonzero(~decided & (near_root >= 0))[0]
    for i in rest.tolist():
        out[i] = [int(near_root[i])]
    n_fb = 0
    for i, owners in fallback.items():
        if not decided[i]:
            out[i] = owners
            n_fb += 1
    if stats is not None:
        stats["mesh_fallback"] = n_fb
        if stats.get("keep_first"):
            stats["first"] = [list(o) for o in out]
    covered = {lid for owners in out for lid in owners}
    for lid, i in (nearest_of.items() if every_lock else ()):
        if lid not in covered:
            out[i].append(lid)
    return out


def _mesh_matrix(mesh_near, n: int, col: dict[int, int]):
    """Per point, each lock's least mesh distance as an (n, len(col)) array, inf where a lock is not listed."""
    import numpy as np
    mn = mesh_near if isinstance(mesh_near, MeshNear) else MeshNear.from_lists(mesh_near)
    key = (n, tuple(col.items()))
    if mn.matrix is not None and mn.matrix[:2] == key:
        return mn.matrix[2]         # every caller only reads it
    MD = _mesh_matrix_new(np, mn, n, col)
    MD.flags.writeable = False
    mn.matrix = key + (MD,)
    return MD


def _mesh_matrix_new(np, mn, n, col):
    L = (len(mn.start) - 1) and int(mn.start[1] - mn.start[0])
    if mn.uniform is None:
        mn.uniform = bool(len(mn.dist) and len(mn.start) == n + 1 and L and len(mn.dist) == n * L
                          and len(set(mn.lock[:L].tolist())) == L
                          and np.array_equal(np.diff(mn.start), np.full(n, L))
                          and bool((mn.lock.reshape(n, L) == mn.lock[:L]).all()))
    if col and mn.uniform and len(mn.start) == n + 1 and len(mn.dist) == n * L:
        # every point lists the same locks in the same order, each once (region_mesh with one group): columns
        D = mn.dist.reshape(n, L)
        locks = mn.lock[:L].tolist()
        if len(col) == L and [col.get(lid) for lid in locks] == list(range(L)):
            return D.copy()         # the columns in the locks' order already
        MD = np.full((n, len(col)), np.inf)
        for j, lid in enumerate(locks):
            if lid in col:
                MD[:, col[lid]] = D[:, j]
        return MD
    MD = np.full((n, len(col)), np.inf)
    if len(mn.dist) and col:
        pt_of = np.repeat(np.arange(n, dtype=np.int64), np.diff(mn.start))
        lo, hi = int(mn.lock.min()), int(mn.lock.max())
        lut = np.full(hi - lo + 1, -1, dtype=np.int64)       # lock id -> column, -1 for a lock not in `col`
        for lid, k in col.items():
            if lo <= lid <= hi:
                lut[lid - lo] = k
        cols = lut[mn.lock - lo]
        known = cols >= 0
        pk, ck, dk = pt_of[known], cols[known], mn.dist[known]
        flat = pk * len(col) + ck
        if len(flat) < 2 or bool(np.all(flat[1:] > flat[:-1])):
            MD.reshape(-1)[flat] = dk           # each (point, lock) once (region_mesh lists each lock once)
        else:
            np.minimum.at(MD, (pk, ck), dk)
    return MD


def _past_reach(np, p, r, lims):
    """(n, k) bool: `_dist_rows(np, p, r) > lims` bit for bit, the exact (slow) distance only near each limit: a plain
    numpy distance is within a few ulps of it, so away from the limit the answer is the same (t119: region_candidates
    spent ~0.08 s a call on exact distances to most roots of the head)."""
    diff = p[:, None, :] - r[None, :, :]
    fast = np.sqrt((diff * diff).sum(axis=2))
    lim = np.asarray(lims, dtype=np.float64)[None, :]
    out = fast > lim
    near = np.abs(fast - lim) <= 1e-9 * np.maximum(np.abs(lim), 1.0)
    if near.any():
        ii, jj = np.nonzero(near)
        for j in np.unique(jj).tolist():
            at = ii[jj == j]
            out[at, j] = _dist_rows(np, p[at], r[j:j + 1])[:, 0] > lim[0, j]
    return out


def _same_split_inputs(mesh_a, mesh_b, *pairs) -> bool:
    """Whether two MeshNear (or their lists) hold the same entries and each pair of dicts is equal (region_candidates:
    the mesh before is the mesh now, so its pass marks nothing new)."""
    import numpy as np
    try:
        a = mesh_a if isinstance(mesh_a, MeshNear) else MeshNear.from_lists(mesh_a)
        b = mesh_b if isinstance(mesh_b, MeshNear) else MeshNear.from_lists(mesh_b)
        if not (np.array_equal(a.start, b.start) and np.array_equal(a.lock, b.lock) and np.array_equal(a.dist, b.dist)):
            return False
        for x, y in pairs:
            if x is y:
                continue
            if set(x) != set(y) or any(tuple(np.ravel(x[k])) != tuple(np.ravel(y[k])) if x[k] is not None
                                       and y[k] is not None else x[k] != y[k] for k in x):
                return False
        return True
    except Exception:
        return False


def region_candidates(scalp_points, point_groups, roots, radii, groups_of, changed, old_owners, reach=None,
                      mesh_near=None, mesh_old=None, groups_old=None, mesh_tol: float = 0.0, influence=None,
                      influence_mask=None, nearest=None, roots_old=None, reach_old=None, past_band=None,
                      territory=None, cache=None):
    """Note 30: the points whose owners may differ from `old_owners` after the locks in `changed` were added, deleted,
    or had their root, root oval, group or mesh changed (every other lock as when `old_owners` was split). A point
    outside this set keeps its owners exactly (`region_owners` there gives the same answer), so only these need
    the split again:
    - the points a changed lock owned;
    - with `influence` and a reach for a changed lock now and before (`reach`, `reach_old`, roots `roots_old`; a lock
      new or deleted: the side it has), every point the rules below take for it is kept to within that reach of its
      root, now or before: past it the lock takes no part in the split (`region_owners`' reach);
    - the points a changed lock (as it is now) can claim: inside its root oval, and with the mesh limit where its
      mesh passes it (below); without the mesh limit, or at an Influence over 1 (past the mesh limit), its whole group;
    - where a changed lock's mesh lies, now or before (`mesh_old`, groups `groups_old`), within `mesh_tol` of the
      nearest mesh of the point's group: it moves the nearest mesh, so which locks pass the mesh limit, and the
      fallback;
    - where a changed lock of influence > 0 now lies within `mesh_tol` of the nearest mesh among the locks of
      influence > 0, or no other such lock has a mesh there (the fallback picks among those locks only);
    - with `past_band` (pick 1's band) and `territory` (`band_territory` now; without it the whole group), for every lock
      above Influence 1 that changed or shares a changed lock's group (now or before; its territory moves with any
      mesh or oval there): the points it owned, and those within (Influence - 1) x `past_band` of its territory now,
      or inside its root oval. Past its mesh it is a candidate nowhere else now; where it was one before and is not
      now, it did not own the point, and a candidate that lost leaves the winner as it was.
      Without `past_band`, a changed lock above 1: its whole group;
    - points of a changed lock's group without any mesh listed (the nearest-root fallback);
    - every lock's nearest point (where `every_lock` adds a lock that owns nothing).
    `cache`: a dict kept for these `scalp_points` only (`overlap_owners`'): which points lie past a root's reach, per
    root and reach (Goat: every lock's, 95 k points each, twice an update).
    Returns sorted point indices."""
    import numpy as np
    n = len(scalp_points)
    if not n:
        return []
    pts = _as_points(np, scalp_points)
    cache = {} if cache is None else cache

    def past_reach(rows, rts, lims):
        """`_past_reach(np, pts[rows], rts, lims)`, each column from one over every point, kept per root and reach"""
        out = np.empty((len(rows), len(lims)), dtype=bool)
        for j, (r, lim) in enumerate(zip(rts, lims)):
            key = ("past", tuple(float(x) for x in r), float(lim))
            col = cache.get(key)
            if col is None or len(col) != n:
                if sum(1 for k in cache if k[0] == "past") > 512:
                    for k in [k for k in cache if k[0] == "past"]:
                        del cache[k]
                col = _past_reach(np, pts, np.asarray([r], dtype=np.float64), [float(lim)])[:, 0]
                cache[key] = col
            out[:, j] = col[rows]
        return out
    grp = _as_groups(np, point_groups)
    all_rows = np.arange(n, dtype=np.int64)
    one_group: dict = {}

    def _one_group(g):
        """every point is in group g"""
        if g not in one_group:
            one_group[g] = bool((grp == g).all())
        return one_group[g]
    changed = set(int(i) for i in changed)
    take = np.zeros(n, dtype=bool)
    # every (point, owner) of `old_owners` as two flat arrays
    lens = np.fromiter((len(o) for o in old_owners), np.int64, len(old_owners))
    own_pt = np.repeat(np.arange(len(old_owners), dtype=np.int64), lens)
    own_lk = np.fromiter((l for o in old_owners for l in o), np.int64, int(lens.sum()))
    if changed:
        take[own_pt[np.isin(own_lk, np.fromiter(changed, np.int64, len(changed)))]] = True
    # Max reach (lead, 2026-12-06): a changed lock with a reach before and now touches only the points within it
    reach_now = reach or {}
    reach0 = reach_old if reach_old is not None else reach_now
    roots0 = roots_old if roots_old is not None else roots
    gmap0 = groups_old if groups_old is not None else groups_of

    def _fin(x):
        return x is not None and math.isfinite(float(x))

    # each changed lock's points (the rules below) are kept to within its reach, now or before: both bound what it
    # can change, so their intersection does too (Helen's 25 cm reach alone covers the head)
    disc: dict[int, object] = {}
    if influence is not None:
        for lid in sorted(changed):
            sides = [(R, RT, G) for R, RT, G in ((roots, reach_now, groups_of), (roots0, reach0, gmap0)) if lid in R]
            if not sides or not all(_fin(RT.get(lid)) for _R, RT, _G in sides):
                continue
            m = np.zeros(n, dtype=bool)
            for R, RT, G in sides:
                rows = np.nonzero(grp == G.get(lid, ""))[0]
                if len(rows):
                    past = past_reach(rows, [R[lid]], [float(RT[lid])])[:, 0]
                    m[rows[~past]] = True
            disc[lid] = m

    def mark(lid, sel):
        """take the points `sel` (a bool mask or indices over all points) for lock `lid`, within its reach"""
        if lid in disc:
            if not (isinstance(sel, np.ndarray) and sel.dtype == bool):
                b = np.zeros(n, dtype=bool); b[np.asarray(sel, dtype=np.int64)] = True; sel = b
            sel = sel & disc[lid]
        take[sel] = True

    mesh_limited = influence is not None and mesh_near is not None
    banded = mesh_limited and past_band is not None and territory is not None   # else the whole group, as before
    def band_rows(lid, rows):
        """pick 1's band: the points of `rows` within (Influence - 1) x past_band of the lock's territory (a hair
        wider: a superset is safe) or inside its root oval"""
        lim = (max(float(influence.get(lid, 0.0)), 0.0) - 1.0) * past_band
        T = territory.get(lid)
        if isinstance(T, GeoBand):         # along the skin: never past the straight-line band
            T = T.coords
        sel = np.zeros(len(rows), dtype=bool)
        if T is not None and len(T):
            P = pts[rows]
            sel = _min_dist_fast(np, P, T) <= lim * (1 + 1e-6) + 2 * _fast_margin(np, P, T)
        d = _oval_distance_rows(pts[rows], roots[lid], radii.get(lid, 0.0))
        return rows[sel | (np.isfinite(d) & (d <= 1.0 + 1e-9))]

    for lid in sorted(changed & set(roots)):
        rows = np.nonzero(grp == groups_of.get(lid, ""))[0]
        if not len(rows):
            continue
        if not mesh_limited or max(float(influence.get(lid, 0.0)), 0.0) > 1.0:   # above 1: past the mesh limit
            mark(lid, band_rows(lid, rows) if banded else rows)
            continue
        d = _oval_distance_rows(pts[rows], roots[lid], radii.get(lid, 0.0))
        mark(lid, rows[np.isfinite(d) & (d <= 1.0 + 1e-9)])
    if mesh_limited and past_band is not None:
        # pick 1 band: a lock above Influence 1 grows from its territory, which any change in its group may move (the
        # nearest mesh, an oval): every such lock of a changed lock's group, now or before, takes its band and the points
        # it owned again (without `territory`: its reach)
        touched = {groups_of[l] for l in changed if l in groups_of} | {gmap0[l] for l in changed if l in gmap0}
        for lid in sorted(roots):
            if groups_of.get(lid, "") not in touched or max(float(influence.get(lid, 0.0)), 0.0) <= 1.0:
                continue
            rows = np.nonzero(grp == groups_of.get(lid, ""))[0]
            if len(rows) and banded:
                rows = band_rows(lid, rows)
            if len(rows) and _fin(reach_now.get(lid)):
                rows = rows[~past_reach(rows, [roots[lid]], [float(reach_now[lid])])[:, 0]]
            take[rows] = True
            take[own_pt[own_lk == lid]] = True     # the points it owned (by its band before, too)
    # the mesh before is the mesh now (an Influence or reach edit of other locks): its pass marks nothing new
    old_same = mesh_old is not None and mesh_near is not None and _same_split_inputs(
        mesh_near, mesh_old, (groups_of, gmap0), (roots, roots0), (reach_now, reach0))
    # by position, not identity: the mesh now may be the very object of before (nothing moved)
    for which, (mesh, gmap, R, RT) in enumerate(((mesh_near, groups_of, roots, reach_now),
                                                 (mesh_old, gmap0, roots0, reach0))):
        if mesh is None or (old_same and which == 1):
            continue
        ids = sorted(gmap)
        col = {lid: k for k, lid in enumerate(ids)}
        MD = _mesh_matrix(mesh, n, col)
        lock_grp = np.asarray([gmap[i] for i in ids], dtype=object)
        for g in set(lock_grp.tolist()):     # a group with no lock has nothing to mark
            cols = np.nonzero(lock_grp == g)[0]
            rows = all_rows if len(cols) == len(ids) and _one_group(g) else np.nonzero(grp == g)[0]
            if not len(rows) or not len(cols):
                continue
            # the group's block of MD (MD itself when it is all of it: read only, copied below before a change)
            whole_r, whole_c = len(rows) == n, len(cols) == MD.shape[1]
            sub = (MD if whole_r and whole_c else MD[:, cols] if whole_r else MD[rows][:, cols] if whole_c
                   else MD[np.ix_(rows, cols)])
            if influence is not None:    # a lock past its reach is no mesh there (region_owners' reach)
                # only locks whose reach ends inside the group's box need the distances (Helen at 25 cm: none)
                lo, hi = pts[rows].min(axis=0), pts[rows].max(axis=0)
                ks = []
                for k, c in enumerate(cols):
                    lid = ids[c]
                    if lid in R and _fin(RT.get(lid)):
                        far = np.maximum(np.abs(lo - np.asarray(R[lid])), np.abs(hi - np.asarray(R[lid])))
                        if float(np.sqrt((far * far).sum())) > float(RT[lid]) * (1 - 1e-9):   # margin: rounding
                            ks.append(k)
                if ks:
                    sub = sub.copy()
                    past = past_reach(rows, [R[ids[cols[k]]] for k in ks], [float(RT[ids[cols[k]]]) for k in ks])
                    for j, k in enumerate(ks):
                        sub[past[:, j], k] = np.inf
            dmin = sub.min(axis=1)
            for k, lid in enumerate(ids[c] for c in cols):
                if lid in changed:
                    mark(lid, rows[np.isfinite(sub[:, k]) & (sub[:, k] <= dmin + max(mesh_tol, 0.0))])
            if which == 0 and influence is not None:
                eff = np.empty((len(rows), len(cols)))
                for k, c in enumerate(cols):
                    lid = ids[c]
                    e = max(float(influence.get(lid, 0.0)), 0.0)
                    if influence_mask is not None and lid in influence_mask:
                        eff[:, k] = e * np.asarray(influence_mask[lid], dtype=np.float64)[rows]
                    else:
                        eff[:, k] = e
                pos = eff > 0
                live = sub if pos.all() else np.where(pos, sub, np.inf)
                is_ch = np.asarray([ids[c] in changed for c in cols], dtype=bool)
                dm_eff = live.min(axis=1)
                # the least over the locks not changed: dm_eff, but where a changed lock holds it, measured again
                # without them (a min of the same values, so exact)
                dm_oth = dm_eff.copy()
                if is_ch.any():
                    redo = np.nonzero(is_ch[live.argmin(axis=1)])[0]
                    keep = np.nonzero(~is_ch)[0]
                    if len(redo):
                        dm_oth[redo] = (live[redo][:, keep].min(axis=1) if len(keep)
                                        else np.full(len(redo), np.inf))
                for k in np.nonzero(is_ch)[0].tolist():
                    on = eff[:, k] > 0
                    near_ok = np.isfinite(live[:, k]) & (live[:, k] <= dm_eff + max(mesh_tol, 0.0))
                    mark(ids[cols[k]], rows[on & (near_ok | ~np.isfinite(dm_oth))])
            none = ~np.isfinite(dmin)
            if none.any():
                for c in cols:
                    if ids[c] in changed:
                        mark(ids[c], rows[none])
    if mesh_near is None:     # no mesh: the nearest root decides everywhere in a changed lock's group
        for lid in changed & set(roots):
            mark(lid, grp == groups_of.get(lid, ""))
    near = nearest if nearest is not None else _nearest_points(scalp_points, point_groups, roots, groups_of)
    for i in near.values():
        take[i] = True
    return np.nonzero(take)[0].tolist()


def _oval_distance_rows(P, root, fp):
    """`oval_distance` for many points at once (the same float steps)."""
    import numpy as np
    out = np.full(len(P), np.inf)
    r = np.asarray(root, dtype=np.float64)
    if isinstance(fp, Oval):
        if fp.sa > 0 and fp.sb > 0:
            dd = P - r
            x = (dd[:, 0] * fp.a[0] + dd[:, 1] * fp.a[1] + dd[:, 2] * fp.a[2]) / fp.sa
            y = (dd[:, 0] * fp.b[0] + dd[:, 1] * fp.b[1] + dd[:, 2] * fp.b[2]) / fp.sb
            z = _oval_z(dd, fp)
            out = np.sqrt(x * x + y * y + z * z)
    elif float(fp) > 0:
        out = _dist_rows(np, P, r[None, :])[:, 0] / float(fp)
    return out


def overlap_owners(owners, scalp_points, roots, radii, groups_of, point_groups, mesh_near, overlap,
                   influence=None, reach=None, influence_mask=None, stats=None, mesh_over: float = 0.0,
                   mesh_over_max: float = math.inf, cache=None):
    """Note 49, Influence Mode Overlap (the user, 2026-12-06): `owners` (the Compete split, made without the
    `overlap` locks) with every Overlap lock added where it grows too: inside its own root oval / footprint, and
    wherever its hair mesh lies over the skin (the mesh limit's test: its mesh distance at the point within `mesh_over`
    of the nearest mesh listed there, and at most `mesh_over_max`; `region_mesh` lists every lock of the group at
    every point, so being listed says nothing), the point in its group, within its
    `reach` (scene units, None: no limit) and of effective influence > 0 (Influence x its mask there). It never takes
    a point from another lock: it shares it. An Overlap lock that gets no point takes its nearest point within reach
    (as `every_lock`). Compete owners keep their order; Overlap locks follow by id. `stats["overlap"]`: per Overlap lock
    the points it got and how many of them another lock owns too. Returns new lists.
    `cache`: a dict the caller keeps for these `scalp_points` and `point_groups` only (empties it for another scalp):
    each lock's distance to its root at every point and which points its root oval covers, kept while its root and
    oval are the same (a local update after one lock's edit measured all 79, 62 ovals on Goat, again)."""
    import numpy as np
    ov = sorted(int(i) for i in overlap if i in roots)
    out = [list(o) for o in owners]
    if not ov:
        return out
    n = len(scalp_points)
    pts = _as_points(np, scalp_points)
    grp = _as_groups(np, point_groups, as_str=True)
    col = {lid: k for k, lid in enumerate(ov)}
    cache = {} if cache is None else cache

    def root_dist(lid):
        """np.sqrt(((pts - r) ** 2).sum(1)) for the lock's root r, kept per root"""
        r = tuple(float(x) for x in roots[lid])
        got = cache.get(("d", lid))
        if got is None or got[0] != r or len(got[1]) != n:
            got = (r, np.sqrt(((pts - np.asarray(roots[lid], dtype=np.float64)) ** 2).sum(1)))
            cache[("d", lid)] = got
        return got[1]
    # the nearest mesh at each point as the mesh limit reads it (region_owners): among the locks with a root, of the
    # point's group, each only within its own reach
    near_min = np.full(n, np.inf)
    in_group: dict = {}       # a group's points, once a group (79 locks of one group compared 95 k names each)

    def group_rows(g):
        g = str(g)
        if g not in in_group:
            in_group[g] = grp == g
        return in_group[g]
    MD = np.full((n, len(ov)), np.inf)
    if mesh_near is not None:
        every = sorted(roots)
        acol = {lid: k for k, lid in enumerate(every)}
        MA = _mesh_matrix(mesh_near, n, acol)
        MD = MA[:, [acol[lid] for lid in ov]]     # the same entries as their own matrix
        if acol:
            OK = np.empty((n, len(acol)), dtype=bool)    # per point, the locks it may take a mesh from
            for lid, k in acol.items():
                ok = group_rows(groups_of.get(lid, ""))
                rch = None if reach is None or reach.get(lid) is None else float(reach[lid])
                OK[:, k] = ok if rch is None else ok & (root_dist(lid) <= rch)
            near_min = np.where(OK, MA, np.inf).min(axis=1)     # a min of the same values: exact in any order
    over = (MD <= near_min[:, None] + mesh_over) & (MD <= mesh_over_max) & np.isfinite(MD)
    took: dict[int, np.ndarray] = {}
    for lid in ov:
        k = col[lid]
        r = np.asarray(roots[lid], dtype=np.float64)
        d = root_dist(lid)
        here = group_rows(groups_of.get(lid, "")).copy()
        rch = None if reach is None or reach.get(lid) is None else float(reach[lid])
        if rch is not None:
            here &= d <= rch
        infl = 1.0 if influence is None else max(float(influence.get(lid, 0.0)), 0.0)
        eff = np.full(n, infl)
        if influence_mask is not None and lid in influence_mask:
            eff = infl * np.asarray(influence_mask[lid], dtype=np.float64)
        fp = radii.get(lid, 0.0)
        ikey = (tuple(float(x) for x in roots[lid]), fp)
        got = cache.get(("inside", lid))
        if got is not None and got[0] == ikey and len(got[1]) == n:
            inside = got[1]
        elif isinstance(fp, Oval):
            if fp.sa > 0 and fp.sb > 0:
                dd = pts - r
                x = (dd @ np.asarray(fp.a, dtype=np.float64)) / fp.sa
                y = (dd @ np.asarray(fp.b, dtype=np.float64)) / fp.sb
                z = _oval_z(dd, fp)
                inside = x * x + y * y + z * z <= 1.0
            else:
                inside = np.zeros(n, dtype=bool)
        else:
            inside = d <= max(float(fp), 0.0)
        cache[("inside", lid)] = (ikey, inside)
        take = here & (inside | (over[:, k] & (eff > 0)))
        if not take.any():
            cand = np.nonzero(here)[0]
            if len(cand):
                take[cand[int(np.argmin(d[cand]))]] = True
        took[lid] = np.nonzero(take)[0]
    shared = {}
    for lid in ov:
        idx = took[lid]
        shared[lid] = int(sum(1 for i in idx.tolist() if out[i]))
        for i in idx.tolist():
            if lid not in out[i]:
                out[i].append(lid)
    if stats is not None:
        stats["overlap"] = {lid: {"points": int(len(took[lid])), "shared": shared[lid]} for lid in ov}
    return out


def owner_weights(owners, overlap, influence=None, influence_mask=None, compete=None):
    """Note 49 Overlap: how a point's density is divided among its owners where an Overlap lock is one of them, by
    effective influence (Influence x mask there; 1 + 1: half each, 1 + 0.5: 2/3 and 1/3; all 0: evenly). Per point
    the weights in the order of its owners, [] where no Overlap lock owns it (the network divides evenly there, as
    before). None when no point has an Overlap owner (nothing to store: the groom as before).
    `compete` (the user's pick 2 after the L1-L5 repro, 2026-12-06): the Compete owners per point, made with the
    Overlap locks taking their own skin like any lock. A point whose owners are its Compete owners weighs as Compete
    ([]: an Overlap lock alone on its own skin grows there at full density); only where an Overlap lock was added over
    other owners is the density split by influence. None if every point is so."""
    ov = set(int(i) for i in overlap)
    if not ov or all(ov.isdisjoint(own) for own in owners):
        return None
    out = []
    added = False
    for i, own in enumerate(owners):
        if ov.isdisjoint(own) or (compete is not None and sorted(own) == sorted(compete[i])):
            out.append([])
            continue
        added = True
        w = []
        for o in own:
            f = 1.0 if influence is None else max(float(influence.get(o, 1.0)), 0.0)
            if influence_mask is not None and o in influence_mask:
                f *= float(influence_mask[o][i])
            w.append(f)
        if sum(w) <= 0:
            w = [1.0] * len(own)
        out.append(w)
    return out if added else None


def region_owners_local(scalp_points, roots, radii, groups_of, point_groups, old_owners, changed, mesh_near=None,
                        mesh_share=0.0, influence=None, reach=None, influence_mask=None, mesh_over=0.0,
                        mesh_over_max=math.inf, mesh_old=None, groups_old=None, stats=None, nearest_old=None,
                        roots_old=None, reach_old=None, oval_max=math.inf, past_band=None, shrink=False,
                        first_old=None, adjacency=None, given_old=None, cache=None):
    """Note 30: `region_owners(..., every_lock=True)` on the whole scalp, computed only at `region_candidates`'
    points; every other point keeps `old_owners` (the split before the change). Same answer as the full split.
    `stats["points"]`: how many points were split again; `stats["idx"]`: the points whose owners may have changed.
    `nearest_old`: each lock's nearest point from before (`stats["nearest"]` of the last call, on the same scalp):
    only the changed locks' are measured again. `roots_old` / `reach_old`: the roots and reaches of that split (Max
    reach bounds the points split again).
    `shrink` (`region_owners`, the user's pick (a), 2026-12-06): the first split (every influence under 1 raised to 1)
    is updated locally from `first_old` (`stats["first"]` of the last call); then each lock under 1 gives its skin up
    again from it (its depth needs its whole territory) and only the points given up are split again: a point given up
    had that lock as an owner, so the others' owners elsewhere do not change. Without `first_old`: the full split.
    `adjacency` (`region_owners`): the band along the skin, and prims not linked to their lock's territory split again
    (`_settle`, from the whole first split, as the full split does).
    `given_old`: `stats["given"]` of the last call (or of the full split), per lock under 1 the points it gave up: a lock
    whose territory in the first split, root, oval, group, Influence and mask are the same gives up the same points
    (`_shrink_given`'s `reuse`), so only the others search their depth again. `stats["given"]`: the same for this one."""
    nearest = _nearest_points(scalp_points, point_groups, roots, groups_of,
                              None if nearest_old is None else {k: v for k, v in nearest_old.items()
                                                                if k not in set(changed)},
                              reach if influence is not None else None)
    terr = None
    if past_band is not None and influence is not None and mesh_near is not None:   # pick 1's band, whole scalp
        if adjacency is not None:
            terr = band_geodesic(scalp_points, point_groups, roots, radii, groups_of, mesh_near, influence, adjacency,
                                 past_band, reach, mesh_over, mesh_over_max, influence_mask)
        else:
            terr = band_territory(scalp_points, point_groups, roots, radii, groups_of, mesh_near, influence, reach,
                                  mesh_over, mesh_over_max)
    shrinking = shrink and influence is not None
    if shrinking and first_old is None:
        st: dict = {}
        out = region_owners(scalp_points, roots, radii, groups_of, point_groups, mesh_near, mesh_share,
                            influence=influence, reach=reach, influence_mask=influence_mask, mesh_over=mesh_over,
                            mesh_over_max=mesh_over_max, stats=st, oval_max=oval_max, past_band=past_band,
                            territory=terr, shrink=True)
        if stats is not None:
            stats.update(st)
            stats["points"] = len(scalp_points)
            stats["idx"] = list(range(len(scalp_points)))
            stats["nearest"] = nearest
        return out
    infl, mask = (_raised(influence, influence_mask) if shrinking else (influence, influence_mask))
    mask = mask or None if shrinking else mask
    start = first_old if shrinking else old_owners
    idx = region_candidates(scalp_points, point_groups, roots, radii, groups_of, changed, start, reach,
                            mesh_near, mesh_old, groups_old, max(mesh_share, mesh_over), infl, mask,
                            nearest, roots_old, reach_old, past_band, terr, cache=cache)
    sub_mesh = None
    mn = None
    if mesh_near is not None:
        mn = mesh_near if isinstance(mesh_near, MeshNear) else MeshNear.from_lists(mesh_near)
        sub_mesh = mn.take(idx)
    st1: dict = {}
    part = region_owners([scalp_points[i] for i in idx], roots, radii, groups_of, [point_groups[i] for i in idx],
                         sub_mesh, mesh_share, every_lock=False, influence=infl, reach=reach,
                         influence_mask=None if mask is None else {k: [v[i] for i in idx] for k, v in mask.items()},
                         mesh_over=mesh_over, mesh_over_max=mesh_over_max, stats=st1, oval_max=oval_max,
                         past_band=past_band, territory=terr)
    out = [list(o) for o in start]
    for i, own in zip(idx, part):
        out[i] = list(own)
    first = None
    split_again = len(idx)
    if shrinking:
        first = out     # `_settle` copies it; `out` is replaced below
        reuse = None
        if given_old:
            # a lock whose territory in the first split moved searches its depth again
            moved = set()
            for i in idx:
                a, b = start[i], first[i]
                if a != b:
                    moved.update(set(a) ^ set(b))
            reuse = {lid: v for lid, v in given_old.items() if lid not in moved}
        rec: dict = {}
        given = _shrink_given(_has_numpy(), scalp_points, roots, radii, groups_of, point_groups, first, influence,
                              influence_mask, reuse=reuse, record=rec)
        infl1, mask1 = infl, mask or {}

        def split(pts, r, rad, gof, pg, mesh, share, every, inf, rch, msk, over, over_max, st_, omax, band, ter):
            return region_owners(pts, r, rad, gof, pg, mesh, share, every_lock=every, influence=inf, reach=rch,
                                 influence_mask=msk, mesh_over=over, mesh_over_max=over_max, stats=st_,
                                 oval_max=omax, past_band=band, territory=ter)
        out = _settle(split, scalp_points, roots, radii, groups_of, point_groups, mn, mesh_share, infl1, mask1, reach,
                      mesh_over, mesh_over_max, oval_max, past_band, terr, first, given)
        split_again += sum(1 for a, b in zip(out, first) if a != b)
    covered = {lid for own in out for lid in own}
    for lid, i in nearest.items():
        if lid not in covered:
            out[i].append(lid)
    if stats is not None:
        stats["points"] = split_again
        stats["idx"] = idx if not shrinking else [i for i, (a, b) in enumerate(zip(out, old_owners)) if a != b]
        stats["nearest"] = nearest
        if shrinking:
            stats["first"] = first
            stats["given"] = rec
    return out


# ---- Territory (v0.4, docs/plans/grooming_territory.md; the user's picks, 2026-12-08) ----
# A lock's territory is its root oval plus its Spread (cm on the panel, scene units here) walked along the skin; a mesh
# lying over the skin gives no territory ("thường đó là do artist kéo mesh nhanh ko căn hết đc"). Where territories
# overlap the locks Share by default (each grows there at its full density); a Take lock (the panel's Exclusive) has the
# overlap alone. Skin no lock reaches is bare. Old scenes are baked (`territory_bake`): a baked lock's frozen skin is its
# `mask` here (Strength stays 1: the panel has no Territory layers since 2026-12-08). Panel names: Root spread for
# Spread, Exclusive for Take, Color by Root area for the view.


def territory_spread_cm(value: float) -> float | None:
    """A lock's `spread_cm` setting as `territory_reach` reads it (in cm): a negative value = no limit (None)."""
    return None if value < 0 else float(value)


def territory_takes(value: float) -> bool:
    """A lock's `territory_take` setting: Take (has an overlap alone, inside root ovals too; between Take locks by
    distance / strength) from config.TERRITORY_TAKE_FROM, else Share (the default: adds its density in an overlap)."""
    return value >= config.TERRITORY_TAKE_FROM


def territory_reach(scalp_points, point_groups, roots, radii, groups_of, spread, adjacency=None, only=None) -> dict:
    """Per lock (of `only`, else every lock of `roots`), the prims it reaches, a sorted int array: the prims of its
    group inside its root oval (`oval_distance` <= 1; an oval on no prim: the group's prim nearest its root), and those
    within `spread[lock]` of them walked over `adjacency` through prims of its group. Spread 0 (or no adjacency): the
    oval only; None or negative: every prim of its group linked to the oval (no limit, what a baked lock gets)."""
    import heapq
    import numpy as np
    P = _as_points(np, scalp_points)
    grp = _as_groups(np, point_groups)
    out: dict[int, object] = {}
    rows_of: dict = {}
    comp_of: dict = {}
    ids = sorted(roots) if only is None else sorted(int(i) for i in only if i in roots)
    for lid in ids:
        g = groups_of.get(lid, "")
        if g not in rows_of:
            rows_of[g] = np.nonzero(grp == g)[0]
        rows = rows_of[g]
        if not len(rows):
            out[lid] = np.zeros(0, dtype=np.int64)
            continue
        d = _oval_distance_rows(P[rows], roots[lid], radii.get(lid, 0.0))
        seeds = rows[d <= 1.0]
        if not len(seeds):
            dd = ((P[rows] - np.asarray(roots[lid], dtype=np.float64)) ** 2).sum(axis=1)
            seeds = rows[[int(np.argmin(dd))]]
        cut = spread.get(lid, 0.0)
        if adjacency is None or (cut is not None and 0.0 <= float(cut) <= 0.0):
            out[lid] = np.sort(seeds).astype(np.int64)
            continue
        if cut is None or float(cut) < 0.0:          # no limit: the pieces of the group holding the oval
            if g not in comp_of:
                comp_of[g] = _components_cached(np, adjacency, grp == g, g)
            lab = comp_of[g]
            out[lid] = rows[np.isin(lab[rows], np.unique(lab[seeds]))].astype(np.int64)
            continue
        cut = float(cut)
        ok = grp == g
        dist = {int(i): 0.0 for i in seeds.tolist()}
        heap = [(0.0, i) for i in sorted(dist)]
        while heap:
            dv, i = heapq.heappop(heap)
            if dv > dist.get(i, math.inf):
                continue
            for j, w in adjacency.neighbours(i):
                nd = dv + w
                if nd <= cut and ok[j] and nd < dist.get(j, math.inf):
                    dist[j] = nd
                    heapq.heappush(heap, (nd, j))
        out[lid] = np.asarray(sorted(dist), dtype=np.int64)
    return out


def _components_cached(np, adjacency, allowed, key):
    """`_components`, kept on the adjacency (the adapter keeps one per scalp) while `allowed` is the same: a baked lock
    reaches its whole group, and the walk over Goat's 95,456 prims cost 0.13 s on every edit."""
    cache = getattr(adjacency, "_components", None)
    if cache is None:
        cache = {}
        try:
            adjacency._components = cache
        except AttributeError:
            return _components(np, adjacency, allowed)
    got = cache.get(key)
    if got is not None and np.array_equal(got[0], allowed):
        return got[1]
    lab = _components(np, adjacency, allowed)
    cache[key] = (allowed.copy(), lab)
    return lab


def _components(np, adjacency, allowed):
    """A label per prim (-1 where not `allowed`): the prims linked over `adjacency` through allowed prims."""
    n = len(allowed)
    lab = np.full(n, -1, dtype=np.int64)
    c = 0
    for s0 in np.nonzero(allowed)[0].tolist():
        if lab[s0] >= 0:
            continue
        lab[s0] = c
        stack = [s0]
        while stack:
            i = stack.pop()
            for j, _w in adjacency.neighbours(i):
                if allowed[j] and lab[j] < 0:
                    lab[j] = c
                    stack.append(j)
        c += 1
    return lab


def territory_reach_lists(reach: dict, n: int) -> list[list[int]]:
    """Per prim, the locks reaching it (sorted ids): what the split stores so the next edit re-decides only the skin of
    the locks that changed (`territory_update`), without any earlier split kept in memory."""
    import numpy as np
    lids = sorted(reach)
    if not lids:
        return [[] for _ in range(n)]
    prim = np.concatenate([np.asarray(reach[lid], np.int64).ravel() for lid in lids])
    lock = np.repeat(np.asarray(lids, np.int64), [np.asarray(reach[lid]).size for lid in lids])
    order = np.argsort(prim, kind="stable")          # lids go in sorted, so each prim's list stays sorted
    counts = np.bincount(prim, minlength=n)
    ends = np.cumsum(counts).tolist()
    flat = lock[order].tolist()
    out, a = [], 0
    for e in ends:
        out.append(flat[a:e])
        a = e
    return out


def territory_owners(scalp_points, point_groups, roots, radii, groups_of, reach, take=(), strength=None, mask=None,
                     rows=None, divide=None, with_divs=False):
    """(owners, weights) per prim (of `rows`, else every prim) by the Territory rule over `reach` (`territory_reach`,
    or {lock: prims} for at least those rows):
      1. a lock grows where it reaches and either the prim is inside its root oval (whatever its mask) or its effective
         strength e = Strength x mask there is above 0 (`strength` per lock, default 1; `mask` per lock, a factor per
         prim of the whole scalp, default 1; inside its own oval e is its Strength);
      2. where a Take lock (`take`) grows, the Take lock with the least d / e has the prim alone (d in its oval's frame,
         `oval_distance`, <= 1 inside its oval; a tie to the lowest id), inside root ovals too: a Share lock does not
         grow there (the user's call, 2026-12-08: Take beats Share where the shapes overlap); with
         `config.TERRITORY_STACKED` a Take lock STACKED with that winner (either root inside the other's root oval,
         `_stacked_takes`) also grows there when the prim lies in its own oval, so a lock keeps the middle of its root
         oval under fringe locks rooted on it (t168, Helen's hair_bang_07: 8 of its 17 oval prims, in 2 pieces); on such
         a prim each owner's density is divided by their count (`TERRITORY_STACKED_DIVIDE`, divs), else each adds;
      3. elsewhere every Share lock that grows there owns the prim, and each keeps its own full density: an overlap of
         two Share locks is as dense as both added together (the user's call, 2026-12-08: Share adds, it does not split).
    Owners are sorted by distance to their root (straight), a tie by id. `weights`: per prim each owner's e, [] where
    they are all equal. `divide` ({lock: bool per prim of the whole scalp}): where a lock's skin is an older scene's
    baked split, whose owners still divide the density among themselves as that scene did (by their e, evenly where
    equal). With `with_divs` a third list, per prim what each owner's density is divided by there (1 for an owner that
    adds, sum of the baked owners' e over its own for a baked one), [] where there is one owner or every owner is baked
    (the split's weights / owner count say it, as before), so an old scene's split reads as it did.
    Per lock at once (`_oval_distance_rows`, `_dist_rows`: Python's float steps), then per prim only the pairs that
    grow: a baked scene reaches every prim of a group with every lock (t155: 3.5 s per prim and lock on Helen)."""
    import numpy as np
    P = _as_points(np, scalp_points)
    n = len(P)
    rows = np.arange(n, dtype=np.int64) if rows is None else np.asarray(rows, dtype=np.int64).reshape(-1)
    m = len(rows)
    pos = np.full(n, -1, dtype=np.int64)
    pos[rows] = np.arange(m)
    take = {int(i) for i in take}
    strength = strength or {}
    mask = mask or {}
    grp = _as_groups(np, point_groups)
    divide = divide or {}
    ks, ls, ds, es, rds, bks = [], [], [], [], [], []
    for lid in sorted(reach):
        if lid not in roots:
            continue
        at = np.asarray(reach[lid], dtype=np.int64).reshape(-1)
        k = pos[at]
        keep = k >= 0
        at, k = at[keep], k[keep]
        if not len(at):
            continue
        same = grp[at] == groups_of.get(lid, "")
        at, k = at[same], k[same]
        if not len(at):
            continue
        d = _oval_distance_rows(P[at], roots[lid], radii.get(lid, 0.0))
        s = float(strength.get(lid, 1.0))
        inside = d <= 1.0
        mk = mask.get(lid)
        e = np.full(len(at), s) if mk is None else s * np.asarray(mk, dtype=np.float64)[at]
        e = np.where(inside, s, e)
        grow = inside | (e > 0.0)
        if not grow.any():
            continue
        at, k, d, e, inside = at[grow], k[grow], d[grow], e[grow], inside[grow]
        ks.append(k)
        ls.append(np.full(len(k), lid, dtype=np.int64))
        ds.append(d)
        es.append(e)
        rds.append(_dist_rows(np, P[at], np.asarray(roots[lid], dtype=np.float64)[None, :])[:, 0])
        dv = divide.get(lid)
        bks.append(np.zeros(len(at), dtype=bool) if dv is None else np.asarray(dv, dtype=bool)[at])
    if not ks:
        empty = [[] for _ in range(m)], [[] for _ in range(m)]
        return (*empty, [[] for _ in range(m)]) if with_divs else empty
    k = np.concatenate(ks)
    lk = np.concatenate(ls)
    d = np.concatenate(ds)
    e = np.concatenate(es)
    rd = np.concatenate(rds)
    bk = np.concatenate(bks)
    is_take = np.isin(lk, np.asarray(sorted(take), dtype=np.int64)) if take else np.zeros(len(k), dtype=bool)
    keep = ~is_take
    tk = np.nonzero(is_take)[0]
    stacked = np.zeros(m, dtype=bool)
    if len(tk):
        with np.errstate(divide="ignore", invalid="ignore"):
            score = np.where(e[tk] > 0.0, d[tk] / np.where(e[tk] > 0.0, e[tk], 1.0), np.inf)
        o = np.lexsort((lk[tk], score, k[tk]))
        first = np.ones(len(o), dtype=bool)
        first[1:] = k[tk][o][1:] != k[tk][o][:-1]
        keep[tk[o[first]]] = True
        if config.TERRITORY_STACKED:
            stk = _stacked_takes(np, roots, radii, groups_of, sorted(set(lk[tk].tolist())))
            if stk:
                win = np.full(m, -1, dtype=np.int64)
                win[k[tk][o[first]]] = lk[tk][o[first]]
                for j in tk[~keep[tk]].tolist():
                    w = int(win[k[j]])
                    if d[j] <= 1.0 and (min(int(lk[j]), w), max(int(lk[j]), w)) in stk:
                        keep[j] = True
                        stacked[k[j]] = True
        has_take = np.zeros(m, dtype=bool)
        has_take[k[tk]] = True
        keep &= is_take | ~has_take[k]
    sel = np.nonzero(keep)[0]
    o = sel[np.lexsort((lk[sel], rd[sel], k[sel]))]
    kk, ll, ee, bb = k[o], lk[o].tolist(), e[o].tolist(), bk[o].tolist()
    cuts = np.searchsorted(kk, np.arange(m + 1)).tolist()
    owners: list[list[int]] = []
    weights: list[list[float]] = []
    divs: list[list[float]] = []
    for j in range(m):
        a, b = cuts[j], cuts[j + 1]
        owners.append(ll[a:b])
        ws = ee[a:b]
        weights.append(ws if len(ws) > 1 and any(w != ws[0] for w in ws) else [])
        if with_divs:
            bs = bb[a:b]
            if stacked[j] and len(ws) > 1:
                divs.append([float(len(ws)) if config.TERRITORY_STACKED_DIVIDE else 1.0] * len(ws))
            elif len(ws) < 2 or all(bs):
                divs.append([])
            else:
                sb = sum(w for w, x in zip(ws, bs) if x)
                divs.append([sb / max(w, 1e-12) if x else 1.0 for w, x in zip(ws, bs)])
    return (owners, weights, divs) if with_divs else (owners, weights)


def _stacked_takes(np, roots, radii, groups_of, lids) -> set:
    """Pairs (a, b), a < b, of the Take locks `lids` of one group whose roots are stacked: either root inside the
    other's root oval."""
    out = set()
    for i, a in enumerate(lids):
        ra = np.asarray(roots[a], dtype=np.float64)[None, :]
        for b in lids[i + 1:]:
            if groups_of.get(a, "") != groups_of.get(b, ""):
                continue
            rb = np.asarray(roots[b], dtype=np.float64)[None, :]
            if (_oval_distance_rows(rb, roots[a], radii.get(a, 0.0))[0] <= 1.0
                    or _oval_distance_rows(ra, roots[b], radii.get(b, 0.0))[0] <= 1.0):
                out.add((a, b))
    return out


def territory_update(scalp_points, point_groups, roots, radii, groups_of, spread, adjacency, old_lists, changed,
                     take=(), strength=None, mask=None, with_weights=False, oval_only=None,
                     divide=None, with_divs=False, before=None):
    """A local split after `changed` locks moved (root, oval, group, Spread, Take / Strength, mask) or came or went:
    their reach is walked again, every other lock's is read from `old_lists` (`territory_reach_lists` of the last split,
    stored with it), and only the prims a changed lock reached before or reaches now are decided again. Returns (prims,
    their owners, their reach lists), and their weights after them with `with_weights`; the rest of the split stays as
    it is, which is what a full split gives (a lock's reach depends only on its own root, oval, group and Spread).
    `oval_only`: {lock: its oval before} for changed Share locks whose root, group, Spread, Strength and mask are as
    they were (Width, Depth, tilt, a handle that leaves the root): where the lock reaches before and after and lies
    outside both ovals nothing about it changed, so only the prims where its reach or its oval's inside changed are
    decided again (a baked lock reaches its whole group: Width on Helen 24,320 prims -> its two ovals).
    `before`: {lock: (root, oval, take, strength) before} for changed locks whose group and mask are as they were (any
    other input may have changed: a root moved, Take / Share, Strength, Spread). A prim's owners depend on the locks that
    GROW there (`territory_owners` rule 1) and nothing else, so only the prims where such a lock grew before or grows
    now, or where its reach changed, are decided again; the rest is what a full split gives, bit for bit. A baked lock
    (Spread no limit) reaches its whole group but grows only on its baked skin and its oval: a root handle or Exclusive
    on it decided 24,320 prims on Helen, now its skin and its two ovals (t160).
    `divide` / `with_divs`: as `territory_owners`; with both flags the divisors come last."""
    import numpy as np
    ch = {int(i) for i in changed}
    take_s = {int(i) for i in take}
    oval_only = {int(k): v for k, v in (oval_only or {}).items()
                 if int(k) in ch and int(k) in roots and int(k) not in take_s}
    new = territory_reach(scalp_points, point_groups, roots, radii, groups_of, spread, adjacency,
                          only=[i for i in ch if i in roots])
    before = {int(k): v for k, v in (before or {}).items()
              if int(k) in ch and int(k) in roots and int(k) not in oval_only}
    full_ch = ch - set(oval_only) - set(before)
    cand = set()
    old_of: dict[int, set] = {lid: set() for lid in (*oval_only, *before)}
    for i, ls in enumerate(old_lists):      # a baked scene lists every lock of a group at each prim: C-level tests
        if not ls:
            continue
        if full_ch and not full_ch.isdisjoint(ls):
            cand.add(i)
        for lid, at in old_of.items():
            if lid in ls:
                at.add(i)
    for lid, a in new.items():
        if lid not in oval_only and lid not in before:
            cand.update(a.tolist())
    if oval_only:
        P = _as_points(np, scalp_points)
        grp = _as_groups(np, point_groups)
        for lid, fp_was in oval_only.items():
            cand |= old_of[lid] ^ set(new[lid].tolist())
            rows = np.nonzero(grp == groups_of.get(lid, ""))[0]
            if len(rows):
                for fp in (fp_was, radii.get(lid, 0.0)):
                    cand.update(rows[_oval_distance_rows(P[rows], roots[lid], fp) <= 1.0].tolist())
    if before:
        P = _as_points(np, scalp_points)
        grp = _as_groups(np, point_groups)
        st = strength or {}
        for lid, (root0, fp0, _take0, s0) in before.items():
            now = np.asarray(new[lid], dtype=np.int64).reshape(-1)
            cand |= old_of[lid] ^ set(now.tolist())
            mk = (mask or {}).get(lid)
            g = groups_of.get(lid, "")
            was = np.fromiter(sorted(old_of[lid]), dtype=np.int64, count=len(old_of[lid]))
            for at, r, fp, sv in ((was, root0, fp0, float(s0)),
                                  (now, roots[lid], radii.get(lid, 0.0), float(st.get(lid, 1.0)))):
                at = at[grp[at] == g] if len(at) else at
                if not len(at):
                    continue
                # where it grows, as territory_owners rule 1 reads it (inside its oval, or Strength x mask above 0)
                inside = _oval_distance_rows(P[at], r, fp) <= 1.0
                e = np.full(len(at), sv) if mk is None else sv * np.asarray(mk, dtype=np.float64)[at]
                cand.update(at[inside | (e > 0.0)].tolist())
    import itertools
    idx = sorted(cand)
    n = len(old_lists)
    idx_a = np.asarray(idx, dtype=np.int64)
    pos = np.full(n, -1, dtype=np.int64)
    pos[idx_a] = np.arange(len(idx_a))
    # (prim, lock) pairs of the re-decided prims: the old lists without the changed locks, then the changed locks' reach
    olds = [old_lists[i] for i in idx]
    lens = np.fromiter(map(len, olds), dtype=np.int64, count=len(olds))
    o_l = np.fromiter(itertools.chain.from_iterable(olds), dtype=np.int64, count=int(lens.sum()))
    o_p = np.repeat(idx_a, lens)
    gone = np.asarray(sorted(ch | {int(x) for x in np.unique(o_l).tolist() if int(x) not in roots}), dtype=np.int64)
    keep = ~np.isin(o_l, gone) if len(gone) else np.ones(len(o_l), dtype=bool)
    ps, ls_ = [o_p[keep]], [o_l[keep]]
    for lid, a in new.items():
        a = np.asarray(a, dtype=np.int64)
        a = a[pos[a] >= 0]
        ps.append(a)
        ls_.append(np.full(len(a), lid, dtype=np.int64))
    pp, ll = np.concatenate(ps), np.concatenate(ls_)
    o = np.lexsort((ll, pp))
    pp, ll = pp[o], ll[o]
    cuts = np.searchsorted(pp, idx_a).tolist() + [len(pp)]
    flat = ll.tolist()
    lists = [flat[cuts[k]:cuts[k + 1]] for k in range(len(idx))]
    o = np.argsort(ll, kind="stable")
    fl, at = ll[o], pp[o]
    cut = np.nonzero(np.diff(fl))[0] + 1
    reach_a = {int(f[0]): a for f, a in zip(np.split(fl, cut), np.split(at, cut)) if len(f)}
    got = territory_owners(scalp_points, point_groups, roots, radii, groups_of, reach_a, take, strength, mask,
                           rows=idx, divide=divide, with_divs=with_divs)
    owners, w = got[0], got[1]
    out = (idx, owners, lists) + ((w,) if with_weights else ()) + ((got[2],) if with_divs else ())
    return out


def territory_bake(owners, lock_ids) -> dict:
    """Old scenes (the user's pick, 2026-12-08: keep their look): per lock a mask over the prims, 1 where the stored split
    gives it the prim, 0 elsewhere. With unlimited Spread and Share for every baked lock, `territory_owners` gives the
    same owners (t153 W0: Goat 0 / 95,456 prims differ, 399,302 strands as before; Spread = Max reach lost 1,942)."""
    import numpy as np
    n = len(owners)
    out = {int(lid): np.zeros(n, dtype=np.float64) for lid in lock_ids}
    for i, own in enumerate(owners):
        for lid in own:
            if lid in out:
                out[lid][i] = 1.0
    return out


def _has_numpy() -> bool:
    try:
        import numpy  # noqa: F401
    except ImportError:
        return False
    return True


def _nearest_points(scalp_points, point_groups, roots, groups_of, known=None, reach=None) -> dict[int, int]:
    """Each lock's nearest point of its group (the first on a tie), in the order `region_owners` adds them.
    `known`: locks whose nearest point is already known (their root and group unchanged on the same scalp). `reach`:
    a lock whose nearest point lies past its reach has none (`region_owners`' every_lock with a reach)."""
    import numpy as np
    pts = _as_points(np, scalp_points)
    grp = _as_groups(np, point_groups)
    known = known or {}
    out: dict[int, int] = {}
    for g, ids in _locks_by_group(roots, groups_of).items():
        todo = [i for i in ids if i not in known]
        found: dict[int, int] = {}
        if todo:
            rows = np.nonzero(grp == g)[0]
            if len(rows):
                d = _dist_rows(np, pts[rows], np.asarray([roots[i] for i in todo], dtype=np.float64))
                for j, lid in enumerate(todo):
                    k = int(d[:, j].argmin())
                    lim = None if reach is None else reach.get(lid)
                    if lim is None or d[k, j] <= float(lim):
                        found[lid] = int(rows[k])
        for lid in ids:
            if lid in known:
                out[lid] = known[lid]
            elif lid in found:
                out[lid] = found[lid]
    return out


def _region_owners_python(scalp_points, roots, radii, groups_of, point_groups, mesh_near=None, mesh_share=0.0,
                          every_lock=True, influence=None, reach=None,
                          influence_mask=None, mesh_over=0.0, mesh_over_max=math.inf,
                          stats=None, oval_max=math.inf, past_band=None, territory=None,
                          shrink=False) -> list[list[int]]:
    """`region_owners` as first written, point by point (the reference the numpy version is held to, and the
    fallback without numpy)."""
    if _shrinks(roots, influence, influence_mask, shrink, territory):
        return _shrink_split(_region_owners_python, False, scalp_points, roots, radii, groups_of, point_groups,
                             mesh_near, mesh_share, every_lock, influence, reach, influence_mask, mesh_over,
                             mesh_over_max, stats, oval_max, past_band, territory, shrink)
    by_group = _locks_by_group(roots, groups_of)
    # pick 1 band: each lock above Influence 1, the points of its territory (it passes the mesh limit there, or its root
    # oval covers it; within its reach)
    terr: dict[int, list] = {}
    big = set() if influence is None or mesh_near is None or past_band is None else \
        {lid for lid in roots if max(float(influence.get(lid, 0.0)), 0.0) > 1.0}
    if territory is not None:        # every lock it holds (a split made at Influence 1 below 1 too: _shrink_split)
        terr = {lid: (pts_ if isinstance(pts_, GeoBand) else [tuple(q) for q in pts_])
                for lid, pts_ in territory.items()}
    elif big:
        for i, (p, g) in enumerate(zip(scalp_points, point_groups)):
            here = set()
            for lid in by_group.get(g, ()):
                lim = None if reach is None else reach.get(lid)
                if lim is None or _dist(p, roots[lid]) <= float(lim):
                    here.add(lid)
            ents: dict[int, float] = {}
            for dd, lid in mesh_near[i]:
                if lid in here:
                    ents[lid] = min(ents.get(lid, math.inf), dd)
            dmin = min(ents.values()) if ents else math.inf
            for lid in big & here:
                if (lid in ents and ents[lid] <= dmin + mesh_over and ents[lid] <= mesh_over_max) or \
                        footprint_covers(p, roots[lid], radii.get(lid, 0.0)):
                    terr.setdefault(lid, []).append(p)
    out: list[list[int]] = []
    n_fb = 0
    nearest_of: dict[int, tuple[float, int]] = {}   # lock -> (distance, point) of its nearest point
    for i, (p, g) in enumerate(zip(scalp_points, point_groups)):
        cands = []
        for lid in by_group.get(g, ()):
            d = _dist(p, roots[lid])
            lim = None if influence is None or reach is None else reach.get(lid)
            if lim is not None and d > float(lim):
                continue    # past its reach the lock is not there
            cands.append((d, lid))
            if lid not in nearest_of or d < nearest_of[lid][0]:
                nearest_of[lid] = (d, i)
        here = {lid for _d, lid in cands}
        inside = sorted((d, lid) for d, lid in cands if footprint_covers(p, roots[lid], radii.get(lid, 0.0)))
        over = sorted((d, lid) for d, lid in (mesh_near[i] if mesh_near is not None else ())
                      if lid in here)
        if inside:
            out.append([lid for _, lid in inside])
        elif over and influence is None:
            out.append([lid for d, lid in over if d <= over[0][0] + max(mesh_share, 0.0)])
        elif cands and influence is None:
            out.append([min(cands)[1]])
        else:
            far, effs = [], {}
            ents: dict[int, float] = {}
            for dd, lid in over:
                ents[lid] = min(ents.get(lid, math.inf), dd)
            dmin = min(ents.values()) if ents else math.inf
            for _d, lid in (cands if influence is not None else ()):
                inf_ = max(float(influence.get(lid, 0.0)), 0.0)
                if influence_mask is not None and lid in influence_mask:
                    inf_ = inf_ * float(influence_mask[lid][i])
                effs[lid] = inf_
                dov = oval_distance(p, roots[lid], radii.get(lid, 0.0))
                mesh_ok = mesh_near is None or (lid in ents and ents[lid] <= dmin + mesh_over
                                                 and ents[lid] <= mesh_over_max)
                if not mesh_ok and inf_ > 1.0:      # pick 1: past the mesh limit, within its band
                    T = terr.get(lid, ())
                    mesh_ok = past_band is None or (T.at(p) if isinstance(T, GeoBand) else min(
                        (_dist(p, q) for q in T), default=math.inf)) <= (inf_ - 1.0) * past_band
                if inf_ > 0 and math.isfinite(dov) and dov <= oval_max and mesh_ok:
                    far.append((dov / inf_, lid))
            if far:
                out.append([min(far)[1]])
            elif influence is not None and mesh_near is not None:
                e2 = sorted((dd, lid) for lid, dd in ents.items() if effs.get(lid, 0.0) > 0)
                live = [(dd, lid) for dd, lid in cands if effs.get(lid, 0.0) > 0]
                if e2:
                    out.append([lid for dd, lid in e2 if dd <= e2[0][0] + max(mesh_share, 0.0)])
                elif live:
                    out.append([min(live)[1]])
                else:
                    out.append([])
                if e2 or live:
                    n_fb += 1
            else:
                out.append([])
    if stats is not None:
        stats["mesh_fallback"] = n_fb
        if stats.get("keep_first"):
            stats["first"] = [list(o) for o in out]
    covered = {lid for owners in out for lid in owners}
    # in lock id order per group (as the numpy version): with a reach a lock may first be met at a later point
    for lid in ([x for ids in by_group.values() for x in ids if x in nearest_of] if every_lock else ()):
        if lid not in covered:
            out[nearest_of[lid][1]].append(lid)
    return out


def whorls(roots: dict[int, tuple[float, float, float]], radius: float,
           min_locks: int = 3) -> dict[int, tuple[float, float, float]]:
    """Locks that start at a whorl, each with its whorl's centre: a lock with at least `min_locks` - 1
    other roots within `radius` of its own (roots on the skin). The centre is the mean of those roots.

    Helen: ~12 crown caps start at one spot, whose skin cannot hold enough roots at the set density for
    all their starts (the approved v006 put 17.5 % of its roots within 1 cm of it), so those locks get
    extra roots packed there; the rest of the scalp stays at the set density."""
    out: dict[int, tuple[float, float, float]] = {}
    ids = sorted(roots)
    for lid in ids:
        near = [roots[o] for o in ids if _dist(roots[lid], roots[o]) <= radius]
        if len(near) >= max(min_locks, 1):
            n = len(near)
            out[lid] = (sum(p[0] for p in near) / n, sum(p[1] for p in near) / n, sum(p[2] for p in near) / n)
    return out


def section_cm2(width: float, thick: float, unit_cm: float) -> float:
    """Cross-section of a lock in cm² from its widest band (scene units): an ellipse whose
    thickness is at least 30 % of its width, so a flat ribbon still counts as a lock of hair."""
    w = max(width, 0.0) * unit_cm
    t = max(thick, config.SECTION_MIN_THICK_RATIO * max(width, 0.0)) * unit_cm
    return math.pi / 4.0 * w * t


def drag_factor(expected_strands: float, budget: int | None = None) -> float:
    """Strand fraction a slider drag grows the dragged locks at: 1 (their real count) up to `budget`
    strands, else budget / expected snapped down to a step of PREVIEW_FACTOR_STEP (0.8^k): the factor is
    in each lock's cache key, so ticks of a drag reuse the strands of a value already seen."""
    budget = config.DRAG_STRAND_BUDGET if budget is None else budget
    if expected_strands <= budget or expected_strands <= 0:
        return 1.0
    f = budget / float(expected_strands)
    step = config.PREVIEW_FACTOR_STEP
    return step ** math.ceil(math.log(f) / math.log(step) - 1e-6)


def lock_strands(density: float, region_cm2: float, section: float = 0.0) -> int:
    """Strands of a lock at full count: density x its share of the scalp. Note 49 (the user, 2026-12-04): no section
    floor any more (`section` is ignored, kept for old callers); a lock whose skin is small for its root area gets a
    warning instead (`few_strands`). Same rule as the HDA's region_frame."""
    if region_cm2 <= 0.0:
        return 0
    return int(round(density * region_cm2))


def few_strands(region_cm2: float, root_cm2: float) -> bool:
    """Note 49's warning (P8): the lock's skin is under config.FEW_ROOT_SHARE of its root oval's area, so it grows
    few strands for its size (the section floor used to lift such a lock; nothing does now)."""
    return root_cm2 > 0.0 and region_cm2 < config.FEW_ROOT_SHARE * root_cm2


# ---------------------------------------------------------------------------
# Publish
# ---------------------------------------------------------------------------

_SCENE_VERSION_RE = re.compile(r"[._]v(\d+)(?=$|[._])", re.IGNORECASE)
_VERSION_RE = re.compile(r"^v(\d+)$", re.IGNORECASE)


def _fmt_version(n: int) -> str:
    return f"v{n:03d}"


def publish_version(scene_name: str, existing: Sequence[str]) -> tuple[str, str]:
    """Default publish version and a note for the panel.

    `scene_name` like "char_Helen_grooming_v007"; `existing` like ["v001", ..., "v006"].
    Uses the scene's vNNN unless that already exists or is not newer than the newest publish, then the
    next free one, and says why in the note.

    The note is "" when the scene's version is used. "Next free" is one above the newest publish, never
    a gap below it. Names in `existing` that are not vNNN (e.g. "_grooming") are ignored; the scene's
    version is its last `_vNNN`, an extension may follow.
    """
    taken = sorted({int(m.group(1)) for v in existing if (m := _VERSION_RE.match(v.strip()))})
    newest = taken[-1] if taken else 0
    nxt = _fmt_version(newest + 1)
    found = _SCENE_VERSION_RE.findall(scene_name or "")
    if not found:
        return nxt, f"The scene name has no _vNNN: the next free version, {nxt}."
    n = int(found[-1])
    scene_v = _fmt_version(n)
    if n in taken:
        return nxt, f"{scene_v} is already published: {nxt}, so nothing is overwritten."
    if n < newest:
        return nxt, f"{scene_v} is older than the newest publish {_fmt_version(newest)}: {nxt}."
    return scene_v, ""


def publish_paths(hip_dir: str, asset: str, version: str) -> tuple[str, str]:
    """(usd_path, tool_data_dir) for the asset groom publish, found by walking up from the scene's
    folder to the asset folder that holds `04_grooming`.

    Pure path logic (nothing is read from disk): the innermost `04_grooming` in `hip_dir` is the
    department folder. Paths come back with forward slashes (Houdini and USD take them on Windows),
    spaces kept. Raises ValueError when `hip_dir` is not inside a `04_grooming` folder or `version`
    is not vNNN.
    """
    m = _VERSION_RE.match(version or "")
    if not m:
        raise ValueError(f"publish version must look like v007, got {version!r}")
    # one spelling per version, so "v7" or "V007" cannot slip past the overwrite check into a 2nd folder
    version = _fmt_version(int(m.group(1)))
    raw = (hip_dir or "").replace("\\", "/")
    lead = "//" if raw.startswith("//") else ("/" if raw.startswith("/") else "")
    parts = [p for p in raw.split("/") if p]
    dept = config.DEPARTMENT_DIR.lower()
    idx = max((i for i, p in enumerate(parts) if p.lower() == dept), default=-1)
    if idx < 0:
        raise ValueError(f"{hip_dir!r} is not inside a {config.DEPARTMENT_DIR} folder")
    version_dir = lead + "/".join(parts[:idx + 1] + ["publish", version])
    usd = f"{version_dir}/{config.PUBLISH_FILE_TEMPLATE.format(asset=asset)}"
    return usd, f"{version_dir}/{config.TOOL_DATA_DIR}"


def names_text(names, shown: int = 3) -> str:
    """Names for a message line, at most `shown` of them then "and N more" (t106 nit 2: a copy of a copy listed the
    28 locks it took skin from)."""
    names = [str(x) for x in names]
    more = f" and {len(names) - shown} more" if len(names) > shown else ""
    return ", ".join(names[:shown]) + more


def publish_mesh_path(usd: str, asset: str) -> str:
    """B7': where Publish writes output 2 "Mesh": beside the groom USD `usd`, `config.PUBLISH_MESH_TEMPLATE`."""
    folder = usd.replace("\\", "/").rsplit("/", 1)[0]
    return f"{folder}/{config.PUBLISH_MESH_TEMPLATE.format(asset=asset)}"


class StagedFiles:
    """Files of one publish written under temp names next to their final names, renamed at the end.

    `stage(final)` gives the temp path to write (same folder, so the rename never crosses a disk, and
    the extension kept, so USD still knows the format); `commit()` renames them all (`os.replace`), the
    ones staged `last` after the others (the USD, so a USD on disk always has its records). It refuses
    a final name that exists by then. `abort()` removes exactly what this publish made: its own temp
    files by name (never a glob, another publish may be writing next to it), the final files it had
    renamed, and the folders it created while they are empty. Nothing written before is touched.
    """

    def __init__(self, token: str | None = None):
        self.token = token or uuid.uuid4().hex[:8]
        self._files: list[tuple[str, str, bool]] = []   # (temp, final, last)
        self._dirs: list[str] = []                      # created by make_dirs, outermost first
        self._placed: list[str] = []                    # final names renamed by commit

    def make_dirs(self, path: str) -> None:
        """os.makedirs that remembers which folders it created, for abort."""
        missing = []
        d = os.path.normpath(path)
        while d and not os.path.isdir(d):
            if os.path.exists(d):
                raise NotADirectoryError(errno.ENOTDIR, "a file is in the way, not a folder", d)
            missing.append(d)
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent
        for d in reversed(missing):
            os.mkdir(d)
            self._dirs.append(d)

    def stage(self, final: str, last: bool = False) -> str:
        folder, name = os.path.split(final)
        stem, ext = os.path.splitext(name)
        temp = os.path.join(folder, f"{stem}.{self.token}.tmp{ext}").replace("\\", "/")
        self._files.append((temp, final, last))
        return temp

    def write_text(self, final: str, text: str) -> str:
        """Write `text` to the temp name of `final` (flushed to disk, so a full disk fails here)."""
        temp = self.stage(final)
        with open(temp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        return temp

    def commit(self) -> None:
        order = [f for f in self._files if not f[2]] + [f for f in self._files if f[2]]
        for temp, final, _last in order:
            if not os.path.isfile(temp):
                raise FileNotFoundError(errno.ENOENT, "nothing was written", temp)
            if os.path.exists(final):
                raise FileExistsError(errno.EEXIST, "already exists, not overwritten", final)
            os.replace(temp, final)
            self._placed.append(final)

    def abort(self) -> list[str]:
        """Remove what this publish made; returns what could not be removed (for the message)."""
        left = []
        for path in [t for t, _f, _l in self._files] + self._placed:
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                left.append(path)
        for d in reversed(self._dirs):
            try:
                if os.path.isdir(d) and not os.listdir(d):
                    os.rmdir(d)
            except OSError:
                pass
        self._placed = []
        return left


_NOT_WRITABLE = {errno.EACCES, errno.EPERM, errno.EROFS}


def publish_error(exc: BaseException) -> str:
    """What the panel says when a publish write fails: the cases an artist can act on by name."""
    path = str(getattr(exc, "filename", None) or "").replace("\\", "/")
    where = f": {path}" if path else ""
    if isinstance(exc, FileExistsError):
        return f"already published, not overwritten{where}"
    if isinstance(exc, OSError):
        if exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in (39, 112):
            return f"the disk is full{where}"
        if exc.errno in _NOT_WRITABLE or getattr(exc, "winerror", None) == 5:
            return f"the folder is not writable{where}"
        if exc.strerror:
            return f"{exc.strerror}{where}"
    text = str(exc)
    low = text.lower()
    if "no space" in low or "disk full" in low or "not enough space" in low:
        return f"the disk is full ({text})"
    if "permission denied" in low or "access is denied" in low or "read-only" in low:
        return f"the folder is not writable ({text})"
    return text or type(exc).__name__


# ---------------------------------------------------------------------------
# Naming and colour
# ---------------------------------------------------------------------------

def lock_color(lock_id: int) -> tuple[float, float, float]:
    """Colour of a lock when colouring by lock, the same in the panel and the viewport: hues spread by
    the golden ratio, so neighbouring ids differ."""
    import colorsys

    hue = (lock_id * 0.618033988749895) % 1.0
    return tuple(round(c, 4) for c in colorsys.hsv_to_rgb(hue, 0.55, 0.92))  # type: ignore[return-value]



def lock_name(group_prefix: str, taken: Sequence[str]) -> str:
    """Next free name like "fringe_03" for a group prefix.

    One above the highest `prefix_NN` in `taken`: a gap is not reused, so a deleted (orphaned) lock's
    name never comes back on another lock. Empty prefix -> "lock".
    """
    prefix = group_prefix or "lock"
    pattern = re.compile(rf"^{re.escape(prefix)}_(\d+)$")
    n = max((int(m.group(1)) for t in taken if (m := pattern.match(t))), default=0) + 1
    while f"{prefix}_{n:0{config.LOCK_NAME_DIGITS}d}" in taken:
        n += 1
    return f"{prefix}_{n:0{config.LOCK_NAME_DIGITS}d}"


def drawn_lock_prefix(group_id: str | None, group_name: str | None, fallback: str = "drawn") -> str:
    """t147 (the user's ask): a lock drawn into a group is named after that group, as the artist sees it
    ("hair_top" -> hair_top_NN); spaces become "_". The Deleted locks group, or no group, keeps `fallback`."""
    if not group_id or group_id == config.DELETED_GROUP:
        return fallback
    words = (group_name or group_id).split()
    return "_".join(words) or fallback


# t152 (the user's pick C, 2026-12-08; review docs/plans/grooming_influence_review.md): a new drawn lock grows as the
# lock beside it does: its Influence Mode, Influence and Max reach, whatever All locks says. On Goat All locks said
# Overlap, Influence 0, Max reach 6 while the forehead's drawn locks had Compete, 0, 2.5: a lock drawn there took skin
# up to 6.2 cm from its 2 x 0.6 cm oval (98 % of its roots outside it) and covered the forehead. Forcing Compete and
# Influence 1 instead (the first build) fixed the forehead but on the crown, among locks at 0, the skin they give up
# went to the new lock: 8,999 strands, 99 % outside its oval (the lead's call, 2026-12-08: the neighbour's values).
# t168 (the lead, 2026-12-09): Influence, its mode and Max reach decide nothing under Territory; what decides a root
# area today is Exclusive (`territory_take`) and Root spread (`spread_cm`). A neighbour's Root spread below 0 (no limit)
# is a bake's mark of an older split, not a choice: never copied (the new lock keeps the rule).
NEIGHBOUR_SETTINGS: tuple[str, ...] = ("territory_take", "spread_cm")


def drawn_neighbour(root, group: str, locks) -> int | None:
    """The lock a new drawn lock takes its Exclusive and Root spread from: the nearest root of its own group, else the nearest root
    of any lock. `locks`: (id, group, root) with root None for a lock without one. None when no lock has a root."""
    best: dict[bool, tuple[float, int]] = {}
    for lid, g, r in locks:
        if r is None:
            continue
        d = sum((float(a) - float(b)) ** 2 for a, b in zip(root, r))
        key = g == group
        if key not in best or (d, lid) < best[key]:
            best[key] = (d, lid)
    pick = best.get(True) or best.get(False)
    return None if pick is None else pick[1]


def new_drawn_overrides(own: dict[str, float], neighbour: dict[str, float] | None) -> dict[str, float]:
    """The overrides a new drawn lock gets (t152): its neighbour's resolved `NEIGHBOUR_SETTINGS`, only those its own
    resolved settings `own` (All locks, its group) do not already give. No neighbour: none (All locks' values)."""
    if neighbour is None:
        return {}
    out = {k: float(neighbour[k]) for k in NEIGHBOUR_SETTINGS if k in neighbour and own.get(k) != neighbour[k]}
    if out.get("spread_cm", 0.0) < 0:
        del out["spread_cm"]
    return out


def share_outside_oval(P, owners, lock_id: int, root, fp, weights=None) -> float | None:
    """t152: the share of a lock's skin outside its root oval (`oval_distance` > 1), skin = the frozen split's points
    it owns, a shared point counted by its weight there (`weights`, per point one per owner, else 1 / owners). Roots
    are spread by skin, so this is about the share of its roots outside. None when it owns no skin."""
    import numpy as np
    idx, w = [], []
    for i, own in enumerate(owners):
        if lock_id in own:
            k = list(own).index(lock_id)
            ws = weights[i] if weights is not None and i < len(weights) and len(weights[i]) == len(own) else None
            idx.append(i)
            w.append(float(ws[k]) if ws is not None else 1.0 / len(own))
    if not idx:
        return None
    W = np.asarray(w, dtype=np.float64)
    if W.sum() <= 0:
        return None
    d = _oval_distance_rows(np.asarray(P, dtype=np.float64)[np.asarray(idx)], root, fp)
    return float(W[d > 1.0].sum() / W.sum())


# ---------------------------------------------------------------------------
# v0.2a density layers (docs/plans/grooming_v0_2.md; the model: config.MASK_MODES). Every function takes plain
# floats or numpy arrays (one number per scalp point), so the HDA's mask_read, the brush and the tests share
# one rule.
#
# A density layer over what lies below:   density = below + (D - below) x e,   e = its mask x its opacity.
# The bottom is the automatic groom, which is not a number but the automatic ROOTS (gathered at lock starts
# and whorls, thin under floating mesh), so the stack is carried as two numbers per skin point:
#     keep  the share of the automatic roots still there: the product of (1 - e) over the layers
#     add   the density the layers themselves ask, strands / cm2: add x (1 - e) + D x e, layer by layer
# and the density is   automatic x keep + add   (`layer_density`): the same rule, written apart.
# ---------------------------------------------------------------------------

def _np():
    import numpy as np
    return np


def mask_blend(below, value, mode: str):
    """What a layer of `value` makes of the mask value `below` at full coverage and opacity (config.MASK_MODES):
    Normal value, Multiply below x value, Add, Subtract, Min, Max."""
    np = _np()
    if mode == "normal":
        return value + below * 0
    if mode == "multiply":
        return below * value
    if mode == "add":
        return below + value
    if mode == "subtract":
        return below - value
    if mode == "min":
        return np.minimum(below, value)
    if mode == "max":
        return np.maximum(below, value)
    raise ValueError(f"mask blend mode {mode!r}")


def mask_stack(rows, start=0.0):
    """The mask of one density layer, 0..1: its paint and fill layers blended bottom to top, starting from black
    (a density layer with nothing painted applies nowhere). `rows`, bottom first: (layer, value, coverage);
    `layer` has on, mode, opacity; `value` and `coverage` are numbers or arrays per scalp point. One layer:
        m = below + (blend(below, value) - below) x coverage x opacity, clamped to 0..1
    Layers that are off are skipped. `start`: 0.0, or an array of zeros (the shape of the result)."""
    np = _np()
    m = np.asarray(start, dtype=np.float64) * 1.0
    for layer, value, coverage in rows:
        if not layer.on:
            continue
        m = np.clip(m + (mask_blend(m, value, layer.mode) - m) * (coverage * layer.opacity), 0.0, 1.0)
    return m


def legacy_mask(rows, start=1.0):
    """(keep, add) of a 0..1 mask as the test build before density layers read it (`groom_data` schema 5, and
    the 0..1 layers of schemas 2 / 3): the stack's value t = keep + add starts at 1, the automatic groom (keep 1,
    add 0), and a layer changes it to t + (blend(t, value) - t) x coverage x opacity, moving the two parts as
    its mode means:
      Normal    overrides what is below, automatic groom included: both x (1 - e), add + value x e
      Multiply  scales what is below: both x (1 - e + e x value)
      Add       add + value x e          Subtract  add - value x e (under 0 it eats into keep)
      Min       where t is over value both are scaled down to it
      Max       where t is under value the difference goes to add
    The density was automatic x keep + the lock's Density x add: white = the lock's Density, black = no hair,
    Multiply and Min thin the automatic groom. `rows`, bottom first: (layer, value, coverage) as `mask_stack`.
    A density layer marked `legacy` carries such a stack: over (keep, add) below it gives keep x keep',
    add x keep' + D x add' (`MaskData.weights`), D the owner's Density when the file was read."""
    np = _np()
    keep = np.asarray(start, dtype=np.float64) * 1.0
    add = keep * 0.0
    for layer, value, coverage in rows:
        if not layer.on:
            continue
        e = coverage * layer.opacity
        t = keep + add
        mode = layer.mode
        if mode == "normal":
            keep, add = keep * (1.0 - e), add * (1.0 - e) + value * e
        elif mode == "multiply":
            f = 1.0 - e + e * value
            keep, add = keep * f, add * f
        elif mode == "add":
            add = add + value * e
        elif mode == "subtract":
            add = add - value * e
        elif mode == "min":
            f = np.where(t > value, 1.0 + (value / np.maximum(t, 1e-12) - 1.0) * e, 1.0)
            keep, add = keep * f, add * f
        elif mode == "max":
            add = add + np.maximum(value - t, 0.0) * e
        else:
            raise ValueError(f"mask blend mode {mode!r}")
        add = np.clip(add, -keep, 1.0 - keep)
    keep = np.clip(keep + np.minimum(add, 0.0), 0.0, 1.0)
    return keep, np.clip(add, 0.0, 1.0)


def density_over(keep, add, density, effect):
    """One density layer of `density` (strands / cm2) over (keep, add) with effect = its mask x its opacity:
    below + (D - below) x effect, on both parts. Returns (keep, add)."""
    return keep * (1.0 - effect), add * (1.0 - effect) + density * effect


def density_compose(rows, start=1.0):
    """(keep, add) through density layers, bottom first: `rows` of (density, effect), numbers or arrays per
    scalp point. Over the automatic groom (keep 1, add 0). `start`: 1.0, or an array of ones."""
    np = _np()
    keep = np.asarray(start, dtype=np.float64) * 1.0
    add = keep * 0.0
    for density, effect in rows:
        keep, add = density_over(keep, add, density, effect)
    return keep, add


def layer_density(automatic, keep, add):
    """The density where layers cover the skin: automatic x keep + the layers' own density."""
    return automatic * keep + add


_OWNER_RANK = {"all": 0, "group": 1, "locks": 2}


def density_order(masks: Sequence["object"], lock_id: int, group_id: str) -> list:
    """The density layers that are on and owned by a row the lock is under, in the order they apply, bottom
    first: the layers of all locks, then of the lock's group, then of the lock (the more specific wins); inside
    one owner in the list's order (the upper layer wins)."""
    reach = [m for m in masks if getattr(m, "kind", "") == "density" and m.on and m.applies(lock_id, group_id)]
    return sorted(reach, key=lambda m: _OWNER_RANK.get(m.scope, 0))      # stable: the list's order inside a rank


def mask_scope_sets(masks: Sequence["object"], locks: Sequence[tuple]
                    ) -> tuple[list[tuple[int, ...]], dict[int, int]]:
    """Which density layers reach which lock. `masks`: the layer list, bottom first; `locks`: (lock id, group
    id). Returns the distinct sets, each the ids of the density layers that are on and reach the lock in the
    order they apply (`density_order`), and per lock id the index of its set, -1 when no layer reaches it (its
    density is the automatic one). Locks with the same set share one (keep, add) on the scalp."""
    sets: list[tuple[int, ...]] = []
    of: dict[int, int] = {}
    for lock in locks:
        lock_id, group_id = lock[0], lock[1]
        ids = tuple(m.id for m in density_order(masks, lock_id, group_id))
        if not ids:
            of[lock_id] = -1
            continue
        if ids not in sets:
            sets.append(ids)
        of[lock_id] = sets.index(ids)
    return sets, of


def owners_sharing(layer, prim_owners: Sequence[int], group_of: dict) -> int:
    """How many of a skin prim's owners (lock ids) a density layer's D is shared by: the owners the layer is
    owned for. "= D" owned by all locks means all the locks on that skin give D together; owned by a group,
    the group's locks there together; owned by a lock, that lock alone. At least 1."""
    return max(1, sum(1 for lock_id in prim_owners if layer.applies(lock_id, group_of.get(lock_id, ""))))


def brush_weights(dist, radius: float, soft: float = config.BRUSH_SOFT):
    """Weight of a dab at distance `dist` from its centre: 1 inside (1 - soft) x radius, easing to 0 at the
    radius (smoothstep). `soft` 0 is a hard edge."""
    inner = radius * (1.0 - min(1.0, max(0.0, soft)))
    span = max(radius - inner, 1e-9)
    try:
        w = min(1.0, max(0.0, (radius - dist) / span))
    except (TypeError, ValueError):
        import numpy as np
        w = np.clip((radius - dist) / span, 0.0, 1.0)
    return w * w * (3.0 - 2.0 * w)


COVER_GONE = 1e-6      # an erased coverage under this is no coverage


def mask_dab(value, coverage, weight, paint: float, erase: bool = False):
    """One dab on a paint layer's (value, coverage) with the brush `weight` there (numbers or arrays); returns
    the new (value, coverage). Paint: skin not painted before takes the brush value outright (its coverage,
    the weight, is what fades the edge), painted skin moves towards it by the weight against the coverage it
    has (weight / coverage, at most 1); coverage only grows. So black and white both override what is below in
    the mask, and a stroke painted again in another value with the same brush replaces it to its very edge:
    moving by the weight alone, soft black over soft white left (1 - w) x w of the white along the rim (up
    to a quarter of the layer's density, a ring). Erase removes the layer's own paint: coverage
    x (1 - weight), the value stays (it means nothing where the layer has no coverage); it never paints black.
    What is left under COVER_GONE is none: a brush weight of 0.99999994 left 1e-21 after three dabs, and the
    skin still counted as painted."""
    np = _np()
    value, coverage = np.asarray(value, dtype=np.float64), np.asarray(coverage, dtype=np.float64)
    weight = np.asarray(weight, dtype=np.float64)
    if erase:
        left = coverage * (1.0 - weight)
        return value, np.where(left < COVER_GONE, 0.0, left)
    v = np.where(coverage <= 0, paint,
                 value + (paint - value) * np.minimum(1.0, weight / np.maximum(coverage, 1e-12)))
    return np.where(weight > 0, v, value), np.maximum(coverage, weight)


# density (strands / cm2) -> colour. Stops are shares of a reference density (the groom's default): the
# ramp is fine round the set density and still tells 30 x from 50 x (Helen's crown: 5,100 against 7,000 / cm2)
DENSITY_STOPS = (0.0, 0.5, 1.0, 2.0, 8.0, 48.0)
DENSITY_RAMP = ((0.02, 0.02, 0.10), (0.10, 0.25, 0.75), (0.15, 0.70, 0.45), (0.85, 0.75, 0.15),
                (1.00, 0.55, 0.35), (1.00, 1.00, 1.00))      # each stop brighter than the one before
LAYER_UNPAINTED = (0.12, 0.12, 0.13)   # "layer" view: skin the layer does not cover


def density_color(density: float, reference: float) -> tuple[float, float, float]:
    """Colour of the scalp in the "density" view: `density` over `reference` (the groom's default density)
    along DENSITY_STOPS / DENSITY_RAMP: near black at 0, green at the reference, yellow at twice it, white
    from 48 times it."""
    t = min(max(density / max(reference, 1e-9), 0.0), DENSITY_STOPS[-1])
    i = max(k for k in range(len(DENSITY_STOPS) - 1) if DENSITY_STOPS[k] <= t)
    f = (t - DENSITY_STOPS[i]) / (DENSITY_STOPS[i + 1] - DENSITY_STOPS[i])
    return tuple(x + (y - x) * f for x, y in zip(DENSITY_RAMP[i], DENSITY_RAMP[i + 1]))   # type: ignore[return-value]


def layer_color(value: float, coverage: float = 1.0) -> tuple[float, float, float]:
    """Colour of the scalp in the "layer" view (one layer alone): its value as a grey (white 1, black 0) where
    it has coverage, fading into LAYER_UNPAINTED where it has none."""
    k = min(max(coverage, 0.0), 1.0)
    v = min(max(value, 0.0), 1.0)
    return tuple(u + (v - u) * k for u in LAYER_UNPAINTED)   # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Control points and drawn locks (v0.2b; docs/plans/grooming_v0_2.md "v0.2b Lock redraw and control points",
# the spike's rule: VEX_SPINE_EDIT in sandbox tests/t76_redraw_spike/build_proto.py).
#
# A spine is a polyline P (n, 3) with, per point, its tangent T and its width axis A (`tangentu`, `lock_axis`),
# scene units. Its ROOT FRAME: origin P[0], rows tangent t0, width axis a0 (A[0] made square to t0), thickness
# axis m0 = t0 x a0. A lock's control points (`Lock.spine`) are K places in that frame. The edit:
#     m_k = the measured spine at k / (K - 1) of its length;  c_k = the stored place in world;
#     D_k = c_k - m_k  (the move of handle k; a moved root c_0 goes onto the skin first, `snap_root`)
#     each spine point i, at x = s_i / L x (K - 1), moves by the Catmull-Rom (uniform, ends clamped) of the D_k
# and the frame turns with the new tangent (the shortest turn from the old one), so the offsets `fit_to_lock`
# reads carry the mesh along. Handles equal to the measured ones (`measured_handles`) move nothing.
# Every function takes and returns plain sequences or numpy arrays; nothing here knows of `hou`.
# ---------------------------------------------------------------------------

def _arr(points, n_cols: int = 3):
    np = _np()
    out = np.asarray(points, dtype=float)
    return out.reshape(-1, n_cols) if out.size else np.zeros((0, n_cols))


def _unit(v, eps: float = 1e-12):
    np = _np()
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, eps)


def arc_lengths(P):
    """Cumulative length along polyline P (n, 3): s_0 = 0 ... s_(n-1) = its length."""
    np = _np()
    P = _arr(P)
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])


def at_lengths(P, s):
    """The points of polyline P at lengths s along it (clamped to its ends)."""
    np = _np()
    P = _arr(P)
    S = arc_lengths(P)
    s = np.clip(np.asarray(s, dtype=float), 0.0, S[-1])
    j = np.clip(np.searchsorted(S, s, side="right") - 1, 0, len(P) - 2)
    f = ((s - S[j]) / np.maximum(S[j + 1] - S[j], 1e-12))[:, None]
    return P[j] * (1 - f) + P[j + 1] * f


def root_frame(P, T, A):
    """(origin, R) of a spine: R's rows are the tangent, the width axis and the thickness axis at its root, so a
    place p in the frame is origin + p @ R in world."""
    np = _np()
    P, T, A = _arr(P), _arr(T), _arr(A)
    t0 = _unit(T[0])
    a0 = _unit(A[0] - t0 * np.dot(A[0], t0))
    return P[0].copy(), np.stack([t0, a0, np.cross(t0, a0)])


def frame_to_world(points, origin, R):
    """Places in a root frame -> world (scene units)."""
    return _np().asarray(origin, dtype=float) + _arr(points) @ _np().asarray(R, dtype=float)


def world_to_frame(points, origin, R):
    """World places -> the root frame (the inverse of `frame_to_world`, R being a rotation)."""
    np = _np()
    return (_arr(points) - np.asarray(origin, dtype=float)) @ np.asarray(R, dtype=float).T


def direction_to_frame(vector, R):
    """A direction (a rotation axis, a drag on the view plane) from world into the root frame."""
    np = _np()
    return np.asarray(R, dtype=float) @ np.asarray(vector, dtype=float)


def direction_to_world(vector, R):
    np = _np()
    return np.asarray(vector, dtype=float) @ np.asarray(R, dtype=float)


def catmull_rom(D, x):
    """Uniform Catmull-Rom through the rows of D (K, ...), ends clamped, at parameters x in [0, K - 1]: the
    spike's VEX rule."""
    np = _np()
    D = np.asarray(D, dtype=float)
    K = len(D)
    x = np.clip(np.asarray(x, dtype=float), 0.0, K - 1)
    k = np.minimum(np.floor(x).astype(int), K - 2)
    f = (x - k).reshape((-1,) + (1,) * (D.ndim - 1))
    p0, p1, p2, p3 = D[np.maximum(k - 1, 0)], D[k], D[k + 1], D[np.minimum(k + 2, K - 1)]
    return 0.5 * ((2 * p1) + (-p0 + p2) * f + (2 * p0 - 5 * p1 + 4 * p2 - p3) * f * f
                  + (-p0 + 3 * p1 - 3 * p2 + p3) * f ** 3)


def uneven(knots, K: int) -> bool:
    """Note 28: `knots` are a lock's own stored shares for its K handles (not [], not another count)."""
    return knots is not None and K >= 2 and len(knots) == K


def catmull_rom_at(D, u, knots=None):
    """The moves' curve through the rows of D (K, ...) at shares `u` (0 root .. 1 tip, clamped) of the lock. Handles
    at even shares ([] / None `knots`) take today's `catmull_rom` unchanged (bit for bit: the hair loop moves on a
    1e-6 change). Uneven `knots` (note 28): per segment the cubic Hermite with h_k = s_(k+1) - s_k and slopes
    m_k = (D_(k+1) - D_(k-1)) / (s_(k+1) - s_(k-1)), ends clamped (m_0 = (D_1 - D_0) / (2 h_0), the same at the tip),
    which is the uniform Catmull-Rom when the knots are even."""
    np = _np()
    D = np.asarray(D, dtype=float)
    K = len(D)
    if not uneven(knots, K):
        return catmull_rom(D, np.asarray(u, dtype=float) * (K - 1))
    s = np.asarray(knots, dtype=float)
    u = np.clip(np.asarray(u, dtype=float), 0.0, 1.0)
    h = np.diff(s)
    m = np.empty_like(D)
    m[0] = (D[1] - D[0]) / (2.0 * h[0])
    m[-1] = (D[-1] - D[-2]) / (2.0 * h[-1])
    if K > 2:
        m[1:-1] = (D[2:] - D[:-2]) / (s[2:] - s[:-2]).reshape((-1,) + (1,) * (D.ndim - 1))
    k = np.clip(np.searchsorted(s, u, side="right") - 1, 0, K - 2)
    hk = h[k]
    f = ((u - s[k]) / hk)
    shape = (-1,) + (1,) * (D.ndim - 1)
    f, hk = f.reshape(shape), hk.reshape(shape)
    f2, f3 = f * f, f * f * f
    return ((2 * f3 - 3 * f2 + 1) * D[k] + (f3 - 2 * f2 + f) * hk * m[k] + (-2 * f3 + 3 * f2) * D[k + 1]
            + (f3 - f2) * hk * m[k + 1])


def handle_weights(shares, K: int, knots=None):
    """(len(shares), K): row i holds how much each handle's move adds at share `shares[i]` of the length (the
    Catmull-Rom of `catmull_rom_at` written as a matrix: moves at the points = weights @ D)."""
    np = _np()
    return catmull_rom_at(np.eye(K), np.asarray(shares, dtype=float), knots)


def handle_shares(K: int):
    """Where the K handles sit along the lock: k / (K - 1) of its length."""
    return _np().linspace(0.0, 1.0, K)


def lock_shares(knots, K: int):
    """The shares of a lock's K handles: its stored ones (note 28), else even, k / (K - 1)."""
    np = _np()
    return np.asarray(knots, dtype=float) if uneven(knots, K) else handle_shares(K)


def clean_shares(values, K: int | None = None) -> list[float]:
    """Shares as stored (note 28): floats from 0 (root) to 1 (tip), strictly increasing; [] when they are within
    config.SHARES_EVEN_EPS of even (the lock as before, byte-equal). ValueError for anything else (fewer than 2, not
    finite, not increasing, not 0 .. 1, another count than K)."""
    out = []
    for v in (values if values is not None else ()):
        if isinstance(v, (bool, str, bytes)):
            raise ValueError(f"a handle share that is not a number: {v!r}")
        f = float(v)
        if not math.isfinite(f):
            raise ValueError(f"a handle share that is not a finite number: {v!r}")
        out.append(f)
    if not out:
        return []
    if K is not None and len(out) != int(K):
        raise ValueError(f"{len(out)} handle shares for {K} handles")
    if len(out) < 2 or abs(out[0]) > 1e-9 or abs(out[-1] - 1.0) > 1e-9:
        raise ValueError("handle shares run from 0 (root) to 1 (tip)")
    if any(b <= a for a, b in zip(out, out[1:])):
        raise ValueError("handle shares must increase")
    out[0], out[-1] = 0.0, 1.0
    even = handle_shares(len(out))
    if max(abs(a - b) for a, b in zip(out, even)) <= config.SHARES_EVEN_EPS:
        return []
    return out


def flat_shares(values) -> list[float]:
    """Shares as the prim float array the network stores beside `edit_cp` ([] = even)."""
    return [float(v) for v in values] if values else []


def share_gap(length_cm: float) -> float:
    """How close (a share of the lock) to a handle an insert is refused: config.SHARE_GAP, or SHARE_GAP_CM on a
    short lock, the larger."""
    L = float(length_cm)
    return max(config.SHARE_GAP, config.SHARE_GAP_CM / L if L > 0 else 1.0)


def measured_handles(P, T, A, K: int, knots=None):
    """The measured spine's K handles in its root frame: what "no edit" stores (moves nothing), at `knots` when the
    lock has its own (note 28)."""
    S = arc_lengths(P)
    origin, R = root_frame(P, T, A)
    out = world_to_frame(at_lengths(P, S[-1] * lock_shares(knots, K)), origin, R)
    out[0] = 0.0
    return out


def handle_count(length_cm: float, override: int | None = None) -> int:
    """How many handles a lock shows (U1): the artist's number when set, else one every HANDLE_SPACING_CM of its
    length; both kept in HANDLES_MIN..HANDLES_MAX (Helen: fringe 4-5, the 89.6 cm back locks 12)."""
    if override is not None and not isinstance(override, bool):
        n = int(override)
    else:
        n = int(math.ceil(max(float(length_cm), 0.0) / config.HANDLE_SPACING_CM - 1e-9)) + 1
    return min(config.HANDLES_MAX, max(config.HANDLES_MIN, n))


def lock_handle_count(lock, length_cm: float) -> int:
    """The handles a lock has now: an edit's own count, a drawn lock's curve, else `handle_count`."""
    if getattr(lock, "source", config.SOURCE_MESH) == config.SOURCE_DRAWN and getattr(lock, "curve", None) is not None and len(lock.curve):
        return len(lock.curve)
    if getattr(lock, "spine", None) is not None and len(lock.spine):
        return len(lock.spine)
    return handle_count(length_cm, getattr(lock, "handles", None))


def root_moved(handles) -> bool:
    """The root handle is off the root frame's origin: the artist moved it (it then goes onto the skin, U5)."""
    h = _arr(handles)
    return len(h) > 0 and float(_np().linalg.norm(h[0])) > config.ROOT_MOVED_EPS


@dataclass
class EditedSpine:
    """A spine after the edit, per point what the network writes back (`P`, `tangentu`, `lock_axis`,
    `lock_minor`, `curveu`) and per prim `root`, `direction`; `edited` False = the measured spine as given."""
    P: "object"
    tangent: "object"
    axis: "object"
    minor: "object"
    curveu: "object"
    root: "object"
    direction: "object"
    edited: bool


def _turn(v, old, new):
    """v turned by the shortest rotation taking unit `old` to unit `new` (VEX `dihedral` + `qrotate`), per row."""
    np = _np()
    axis = np.cross(old, new)
    s = np.linalg.norm(axis, axis=-1, keepdims=True)
    c = np.sum(old * new, axis=-1, keepdims=True)
    k = axis / np.maximum(s, 1e-12)
    out = v * c + np.cross(k, v) * s + k * np.sum(k * v, axis=-1, keepdims=True) * (1 - c)
    return np.where(s > 1e-12, out, v)


def edited_spine(P, T, A, handles, snap_root=None, knots=None) -> EditedSpine:
    """The spike's rule (module notes above): the measured spine P with tangents T and width axes A (scene
    units), bent by `handles` (K places in its root frame; fewer than 2 = no edit). `snap_root(world_point) ->
    world_point` puts a moved root on the skin (the network's scalp lookup); without it the root stays where it
    was stored. A root stored at the frame's origin is the measured root, never snapped. `knots`: the handles' own
    shares (note 28), [] / None = even."""
    np = _np()
    P, T, A = _arr(P), _arr(T), _arr(A)
    H = _arr(handles)
    n, K = len(P), len(H)
    if K < 2 or n < 2:
        t = _unit(T)
        a = _unit(A - t * np.sum(A * t, axis=1, keepdims=True))
        S = arc_lengths(P) if n else np.zeros(0)
        L = S[-1] if n else 0.0
        return EditedSpine(P.copy(), t, a, np.cross(t, a), S / L if L > 0 else np.zeros(n),
                           P[0].copy() if n else None, _unit(P[-1] - P[0]) if n else None, False)
    S = arc_lengths(P)
    L = max(S[-1], 1e-9)
    origin, R = root_frame(P, T, A)
    marks = at_lengths(P, L * lock_shares(knots, K))
    places = frame_to_world(H, origin, R)
    if snap_root is not None and root_moved(H):
        places[0] = np.asarray(snap_root(places[0]), dtype=float)
    D = places - marks
    N = P + catmull_rom_at(D, S / L, knots)
    tn = _unit(N[np.minimum(np.arange(n) + 1, n - 1)] - N[np.maximum(np.arange(n) - 1, 0)])
    told = _unit(T)
    a = _turn(_unit(A - told * np.sum(A * told, axis=1, keepdims=True)), told, tn)
    a = _unit(a - tn * np.sum(a * tn, axis=1, keepdims=True))
    S2 = arc_lengths(N)
    return EditedSpine(N, tn, a, np.cross(tn, a), S2 / S2[-1] if S2[-1] > 0 else np.zeros(n), N[0].copy(),
                       _unit(N[-1] - N[0]), True)


def _poly_dist(X, C):
    """The distance of each point of X to the polyline C."""
    np = _np()
    a, b = C[:-1], C[1:]
    ab = b - a
    l2 = np.maximum((ab ** 2).sum(1), 1e-18)
    t = np.clip(((X[:, None, :] - a[None]) * ab[None]).sum(-1) / l2[None], 0, 1)
    return np.linalg.norm(X[:, None, :] - (a[None] + t[..., None] * ab[None]), axis=-1).min(1)


def curve_gap(X, C) -> float:
    """How far apart two polylines lie at most, each against the other (scene units)."""
    X, C = _arr(X), _arr(C)
    return float(max(_poly_dist(X, C).max(), _poly_dist(C, X).max()))


def resample_spine(P, T, A, handles, K: int, unit_cm: float, knots=None):
    """An edit given another handle count (U1: changing the number on an edited lock keeps its shape): the K new
    handles' moves are fitted (least squares over the spine's points, root and tip moves kept exactly) to the
    moves the old handles give, so the edited spine stays where it was. Returns (new handles in the root frame,
    how far the new edited spine lies from the old one at most, cm). No edit -> ([], 0). The root handle is kept
    as stored (a root not moved stays at the origin). Going down in count may not hold a local bend (expect
    more than config.RESAMPLE_TOL_CM then; the caller says so). `knots`: the old handles' own shares (note 28); the
    new handles are always even."""
    np = _np()
    H = _arr(handles)
    if len(H) < 2:
        return np.zeros((0, 3)), 0.0
    K = int(K)
    if K < 2:
        raise ValueError("a lock needs at least 2 handles")
    P, T, A = _arr(P), _arr(T), _arr(A)
    S = arc_lengths(P)
    L = max(S[-1], 1e-9)
    shares = S / L
    origin, R = root_frame(P, T, A)
    D_old = frame_to_world(H, origin, R) - at_lengths(P, L * lock_shares(knots, len(H)))
    moves = handle_weights(shares, len(H), knots) @ D_old
    W = handle_weights(shares, K)
    D = np.zeros((K, 3))
    D[0], D[-1] = D_old[0], D_old[-1]
    rhs = moves - W[:, :1] @ D[:1] - W[:, -1:] @ D[-1:]
    if K > 2:
        D[1:-1] = np.linalg.lstsq(W[:, 1:-1], rhs, rcond=None)[0]
    new = world_to_frame(at_lengths(P, L * handle_shares(K)) + D, origin, R)
    new[0] = H[0]
    gap = float(np.linalg.norm(edited_spine(P, T, A, new).P - edited_spine(P, T, A, H, knots=knots).P, axis=1).max())
    return new, gap * float(unit_cm)


# ---------------------------------------------------------------------------
# Note 28 (the user, t114; design docs/plans/grooming_v0_3.md "B2, note 28"): a handle inserted where the artist
# Ctrl + clicks the guide, picked handles removed with Del; every other handle keeps its place. Uneven handles keep
# their shares (`Lock.shares`); "auto" and + / - space them evenly again (`resample_spine` with the old shares).
# ---------------------------------------------------------------------------

@dataclass
class HandleChange:
    """What an insert or delete stores on a lock: `spine` (root frame; [] = still the measured spine), `shares`
    ([] = even), `tilt` / `widths` / `depths` (one a handle, [] = none), `index` (the inserted handle; -1 for a
    delete), `gap_cm` (how far the lock's spine moved away from the new handle: an insert keeps it in place)."""
    spine: list
    shares: list
    tilt: list
    widths: list
    depths: list
    index: int
    gap_cm: float = 0.0


def _per_handle(values, K: int, knots, still) -> list[float]:
    """A lock's tilts / multipliers as K values at its handles ([] stays []): stored for another count, resampled."""
    if not still(values):
        return []
    if len(values) == K:
        return [float(v) for v in values]
    return [float(v) for v in tilt_at([float(v) for v in values], lock_shares(knots, K), None)]


def _insert_refused(knots, K: int, share: float, length_cm: float) -> int:
    """The index the new handle takes at `share`, or ValueError saying why none is inserted."""
    np = _np()
    s = float(share)
    if not math.isfinite(s) or not 0.0 < s < 1.0:
        raise ValueError("insert a handle between the root and the tip")
    if K >= config.HANDLES_MAX:
        raise ValueError(f"a lock has at most {config.HANDLES_MAX} handles")
    sh = lock_shares(knots, K)
    if float(np.abs(sh - s).min()) < share_gap(length_cm):
        raise ValueError("too close to a handle")
    return int(np.searchsorted(sh, s))


def insert_handle(P, T, A, handles, knots, share: float, unit_cm: float, stored: bool = True, tilt=(), widths=(),
                  depths=()) -> HandleChange:
    """A handle inserted at `share` of a lock of the mesh (its measured spine P, T, A; `handles` its K handles now in
    the root frame, `knots` their own shares or []; `stored` False = the lock has no spine edit, its handles are the
    measured ones). The new handle takes the move the lock's curve has there now, so the guide passes through the same
    point; tilt / width / thickness take the lock's value there. Refused (ValueError) at the root or tip, within
    `share_gap` of a handle, past config.HANDLES_MAX."""
    np = _np()
    P, T, A = _arr(P), _arr(T), _arr(A)
    H = _arr(handles)
    K = len(H)
    S = arc_lengths(P)
    L = max(S[-1], 1e-9)
    j = _insert_refused(knots, K, share, L * float(unit_cm))
    old = lock_shares(knots, K)
    s = float(share)
    shares = np.insert(old, j, s)
    origin, R = root_frame(P, T, A)
    if stored:
        D = frame_to_world(H, origin, R) - at_lengths(P, L * old)
        d = catmull_rom_at(D, [s], knots)[0]
        place = world_to_frame((at_lengths(P, [L * s])[0] + d)[None], origin, R)[0]
        newH = np.insert(H, j, place, axis=0)
        gap = float(np.linalg.norm(edited_spine(P, T, A, newH, knots=shares).P
                                   - edited_spine(P, T, A, H, knots=knots).P, axis=1).max()) * float(unit_cm)
        spine = [tuple(map(float, p)) for p in newH]
    else:
        spine, gap = [], 0.0

    def ins(values, still):
        got = _per_handle(values, K, knots, still)
        if not got:
            return []
        at = float(tilt_at(got, [s], knots)[0])
        return got[:j] + [at] + got[j:]
    return HandleChange(spine, clean_shares(shares.tolist()), clean_tilts(ins(tilt, tilted)),
                        clean_sections(ins(widths, sectioned)), clean_sections(ins(depths, sectioned)), j, gap)


def _delete_refused(K: int, ks) -> list[int]:
    out = sorted({int(k) for k in ks})
    if not out:
        raise ValueError("pick the handles to remove")
    if any(k < 0 or k >= K for k in out):
        raise ValueError(f"a handle outside the lock's {K}")
    if out[0] == 0 or out[-1] == K - 1:
        raise ValueError("the root and the tip handles stay")
    if K - len(out) < config.HANDLES_MIN:
        raise ValueError(f"a lock keeps at least {config.HANDLES_MIN} handles")
    return out


def delete_handles(handles, knots, ks, stored: bool = True, tilt=(), widths=(), depths=()) -> HandleChange:
    """Handles `ks` removed from a lock of the mesh with K handles (`handles` in the root frame, `knots` their own
    shares or []), with their moves, tilts, widths and thicknesses: the curve then runs through the neighbours, which
    keep their places. Refused (ValueError) for the root or tip, or below config.HANDLES_MIN."""
    np = _np()
    H = _arr(handles)
    K = len(H)
    out = _delete_refused(K, ks)
    keep = [k for k in range(K) if k not in set(out)]
    shares = lock_shares(knots, K)[keep]

    def cut(values, still):
        got = _per_handle(values, K, knots, still)
        return [got[k] for k in keep] if got else []
    spine = [tuple(map(float, H[k])) for k in keep] if stored else []
    return HandleChange(spine, clean_shares(shares.tolist()), clean_tilts(cut(tilt, tilted)),
                        clean_sections(cut(widths, sectioned)), clean_sections(cut(depths, sectioned)), -1, 0.0)


def drawn_handle_places(curve):
    """The share along a drawn lock's curve (`curve_points`) at which each of its handles lies."""
    np = _np()
    C = curve_points(curve)
    S = arc_lengths(C)
    idx = np.arange(len(_arr(curve))) * config.CURVE_SAMPLES
    return S[idx] / max(S[-1], 1e-12)


def insert_drawn_handle(curve, knots, share: float, unit_cm: float, tilt=(), widths=(), depths=()) -> HandleChange:
    """A handle inserted at `share` of a drawn lock's curve (its arc length): a point on the curve there, between
    the handles it lies between. The curve stays a uniform Catmull-Rom through its handles, so it moves a little
    (`gap_cm`). The tilt / width / thickness shares (`knots`, even = k / (K - 1)) take the new handle at the same
    place between its two neighbours' shares; its values are the lock's there."""
    np = _np()
    Cv = _arr(curve)
    K = len(Cv)
    C = curve_points(Cv)
    Lc = arc_lengths(C)[-1]
    sig = drawn_handle_places(Cv)
    s = float(share)
    if not math.isfinite(s) or not 0.0 < s < 1.0:
        raise ValueError("insert a handle between the root and the tip")
    if K >= config.HANDLES_MAX:
        raise ValueError(f"a lock has at most {config.HANDLES_MAX} handles")
    if float(np.abs(sig - s).min()) < share_gap(Lc * float(unit_cm)):
        raise ValueError("too close to a handle")
    j = int(np.searchsorted(sig, s))
    old = lock_shares(knots, K)
    st = old[j - 1] + (s - sig[j - 1]) / (sig[j] - sig[j - 1]) * (old[j] - old[j - 1])
    point = at_lengths(C, [Lc * s])[0]
    new = np.insert(Cv, j, point, axis=0)
    gap = curve_gap(curve_points(new), C) * float(unit_cm)

    def ins(values, still):
        got = _per_handle(values, K, knots, still)
        if not got:
            return []
        return got[:j] + [float(tilt_at(got, [st], knots)[0])] + got[j:]
    return HandleChange([tuple(map(float, p)) for p in new], clean_shares(np.insert(old, j, st).tolist()),
                        clean_tilts(ins(tilt, tilted)), clean_sections(ins(widths, sectioned)),
                        clean_sections(ins(depths, sectioned)), j, gap)


def delete_drawn_handles(curve, knots, ks, tilt=(), widths=(), depths=()) -> HandleChange:
    """Handles `ks` removed from a drawn lock's curve (the root and tip stay, at least config.HANDLES_MIN)."""
    Cv = _arr(curve)
    ch = delete_handles(Cv, knots, ks, True, tilt, widths, depths)
    return ch


def rotate_about_root(points, axis, degrees: float):
    """`points` (handles in a root frame, or a drawn lock's curve in world) turned about their first point (the
    root) round `axis` (in the same space), right-handed: the root stays."""
    np = _np()
    X = _arr(points)
    if len(X) == 0:
        return X
    ax = np.asarray(axis, dtype=float).reshape(-1)
    # a zero or non-finite axis, or a non-finite angle, turns nothing (t80 D3: a zero axis collapsed the lock)
    if ax.size != 3 or not np.all(np.isfinite(ax)) or float(np.linalg.norm(ax)) < 1e-12             or not math.isfinite(float(degrees)):
        return X.copy()
    k = _unit(ax)
    a = math.radians(float(degrees))
    v = X - X[0]
    out = v * math.cos(a) + np.cross(k, v) * math.sin(a) + k * (v @ k)[:, None] * (1 - math.cos(a))
    return X[0] + out


def scale_about_root(points, factor: float):
    """`points` scaled about their first point (the root), which stays: a longer or shorter lock."""
    X = _arr(points)
    if len(X) == 0:
        return X
    f = float(factor)
    if not math.isfinite(f) or f <= 0:          # t80 D3: a zero or non-finite factor leaves the lock as it is
        return X.copy()
    return X[0] + (X - X[0]) * f


def _fit_stroke(Q, K: int):
    """K places at equal lengths along polyline Q (the handles a curve through them keeps)."""
    S = arc_lengths(Q)
    return at_lengths(Q, S[-1] * handle_shares(K))


def curve_points(handles, per_segment: int = config.CURVE_SAMPLES):
    """The Catmull-Rom curve through a drawn lock's handles (uniform, ends clamped), sampled densely."""
    np = _np()
    H = _arr(handles)
    if len(H) < 2:
        return H.copy()
    return catmull_rom(H, np.linspace(0, len(H) - 1, per_segment * (len(H) - 1) + 1))


def drawn_spine(handles, n_points: int):
    """A drawn lock's spine: its handles' curve (`curve_points`) at n_points equal lengths, root first."""
    np = _np()
    C = curve_points(handles)
    if len(C) < 2:
        return C
    return at_lengths(C, np.linspace(0.0, arc_lengths(C)[-1], int(n_points)))


def _stroke(stroke):
    """A stroke as points; refused (ValueError) with a non-finite point (t80 D4) or no length."""
    np = _np()
    Q = _arr(stroke)
    if not np.all(np.isfinite(Q)):
        raise ValueError("a stroke with a point that is not a number")
    if len(Q) < 2 or arc_lengths(Q)[-1] <= 0:
        raise ValueError("a stroke needs two points apart")
    return Q


def drawn_handle_count(curve, K: int, unit_cm: float):
    """A drawn lock's curve given K handles (t80 N6; U1): its curve through the old handles (`curve_points`)
    sampled again at K equal lengths. Returns (new handles, how far the new curve lies from the old one at most,
    cm), the same message rule as a lock of the mesh (`resample_spine`)."""
    np = _np()
    K = min(config.HANDLES_MAX, max(config.HANDLES_MIN, int(K)))
    old = curve_points(curve)
    if len(old) < 2:
        raise ValueError("a drawn lock needs a curve of at least 2 points")
    new = at_lengths(old, np.linspace(0.0, arc_lengths(old)[-1], K))
    new[0] = _arr(curve)[0]
    return new, curve_gap(curve_points(new), old) * float(unit_cm)


def stroke_handles(stroke, unit_cm: float, tol_cm: float = config.STROKE_TOL_CM):
    """A drawn stroke (world, root first) as the fewest handles, config.HANDLES_MIN up, at equal lengths along it,
    whose curve (`curve_points`) lies within tol_cm of the stroke. Returns (handles, gap cm); a stroke
    config.HANDLES_MAX handles cannot hold gets that many and the gap they leave (the caller says it)."""
    Q = _stroke(stroke)
    for K in range(config.HANDLES_MIN, config.HANDLES_MAX + 1):
        H = _fit_stroke(Q, K)
        gap = curve_gap(Q, curve_points(H)) * float(unit_cm)
        if gap <= tol_cm:
            break
    return H, gap


def redraw_handles(P, T, A, stroke, unit_cm: float, tol_cm: float = config.STROKE_TOL_CM, snap_root=None):
    """A lock redrawn along `stroke` (world, root first): the fewest handles (config.HANDLES_MIN up) placed on the
    stroke at k / (K - 1) of its length whose edit (`edited_spine`) lies within tol_cm of it. Returns (handles in
    the root frame, gap cm); past config.HANDLES_MAX, that many and the gap. A stroke starting off the
    measured root moves the root (onto the skin with `snap_root`, as the network does)."""
    Q = _stroke(stroke)
    origin, R = root_frame(P, T, A)
    for K in range(config.HANDLES_MIN, config.HANDLES_MAX + 1):
        H = world_to_frame(_fit_stroke(Q, K), origin, R)
        if not root_moved(H):
            H[0] = 0.0
        gap = curve_gap(Q, edited_spine(P, T, A, H, snap_root).P) * float(unit_cm)
        if gap <= tol_cm:
            break
    return H, gap


def drawn_footprint_cm(width_cm: float) -> float:
    """The radius round its root of the skin a drawn lock owns (U3; the same rule as a measured lock's
    footprint): config.REGION_FOOTPRINT x its width."""
    return config.REGION_FOOTPRINT * max(float(width_cm), 0.0)


def drawn_profile(curveu, width_cm: float, depth_cm: float, taper: float = config.DRAWN_TAPER_DEFAULT,
                  width_ramp=None, depth_ramp=None):
    """A drawn lock's width and depth (cm) along it: the set values at the root times its Width / Depth ramp
    (`ramp_at`, W2B note 51); without a ramp `taper` of them at the tip, falling as 1 - (1 - taper) u^2 (the
    spike's drawn lock, today's Tip taper: byte-equal to before the ramps)."""
    np = _np()
    u = np.clip(np.asarray(curveu, dtype=float), 0.0, 1.0)
    prof = 1 - (1 - min(1.0, max(0.0, float(taper)))) * u ** 2
    pw = ramp_at(width_ramp, u) if width_ramp else prof
    pd = ramp_at(depth_ramp, u) if depth_ramp else prof
    return width_cm * pw, depth_cm * pd


def clean_ramp(keys) -> list[list[float]]:
    """A Width / Depth ramp as stored: [[u, value], ...] sorted by u, u in 0..1, value in config.RAMP_VALUE_RANGE,
    2 to config.RAMP_KEYS_MAX keys. Raises ValueError for anything else (a NaN, a bool, a u outside 0..1); an empty
    list or None is no ramp ([])."""
    if keys is None:
        return []
    if isinstance(keys, (str, bytes, dict)):
        raise ValueError(f"a ramp is a list of [u, value] keys, not {keys!r}")
    rows = list(keys)
    if not rows:
        return []
    if not 2 <= len(rows) <= config.RAMP_KEYS_MAX:
        raise ValueError(f"a ramp needs 2 to {config.RAMP_KEYS_MAX} keys, not {len(rows)}")
    lo, hi = config.RAMP_VALUE_RANGE
    out = []
    for row in rows:
        if isinstance(row, (str, bytes, dict)) or len(row) != 2:
            raise ValueError(f"a ramp key is [u, value], not {row!r}")
        pair = []
        for v in row:
            if isinstance(v, (bool, str, bytes)):
                raise ValueError(f"a ramp key that is not a number: {row!r}")
            f = float(v)
            if not math.isfinite(f):
                raise ValueError(f"a ramp key that is not finite: {row!r}")
            pair.append(f)
        if not 0.0 <= pair[0] <= 1.0:
            raise ValueError(f"a ramp key's u {pair[0]:g} outside 0 .. 1")
        if not lo <= pair[1] <= hi:
            raise ValueError(f"a ramp value {pair[1]:g} outside {lo:g} .. {hi:g}")
        out.append(pair)
    return sorted(out, key=lambda r: r[0])


def ramp_at(keys, u):
    """A ramp's value at `u` (array): linear between keys, the end values held past the first and last key."""
    np = _np()
    k = np.asarray(keys, dtype=float).reshape(-1, 2)
    return np.interp(np.asarray(u, dtype=float), k[:, 0], k[:, 1])


def taper_keys(taper: float, n: int = config.RAMP_TAPER_KEYS) -> list[list[float]]:
    """Today's Tip taper curve 1 - (1 - taper) u^2 as `n` ramp keys (what a ramp editor starts from)."""
    t = min(1.0, max(0.0, float(taper)))
    return [[i / (n - 1), 1 - (1 - t) * (i / (n - 1)) ** 2] for i in range(n)]


def flat_handles(handles) -> list[float]:
    """Handles as the flat float array the network stores on a spine prim (config.ATTR_EDIT_CP)."""
    return [float(c) for row in _arr(handles) for c in row]


def unflat_handles(values) -> list[tuple[float, float, float]]:
    """The inverse of `flat_handles`; a length that is not a multiple of 3 drops the tail."""
    v = [float(c) for c in values]
    return [tuple(v[i:i + 3]) for i in range(0, len(v) - len(v) % 3, 3)]   # type: ignore[misc]


def reset_locks(locks, ids) -> list[int]:
    """Reset the locks with ids `ids` to their measured spines, tilts 0 (`Lock.reset_spine`): the ids that had an
    edit."""
    wanted = set(ids)
    return [lk.id for lk in locks if lk.id in wanted and lk.reset_spine()]


# ---------------------------------------------------------------------------
# Tilt (the Edit points redesign; the user 2026-11-30, t90 section 6, t91 S4). `Lock.tilt`: K values in radians,
# handle k at share k / (K - 1) of the lock's length (as the control points). Along the lock the tilt is a
# MONOTONE cubic Hermite through the handles' values (uniform knots x = u (K - 1)):
#     delta_k = t_(k+1) - t_k;
#     slope m_k = 0 where delta_(k-1) and delta_k differ in sign or one is 0, else their harmonic mean
#                 2 delta_(k-1) delta_k / (delta_(k-1) + delta_k);  ends m_0 = delta_0 / 2, m_(K-1) = delta_(K-2) / 2
#                 (Catmull-Rom's clamped ends);
#     on [k, k + 1] with f = x - k:  t = h00 t_k + h10 m_k + h01 t_(k+1) + h11 m_(k+1)
#     (h00 = 2f^3 - 3f^2 + 1, h10 = f^3 - 2f^2 + f, h01 = -2f^3 + 3f^2, h11 = f^3 - f^2).
# Every value between two handles lies between theirs (Fritsch-Carlson: m / delta stays in [0, 2]), so 45 stays 45
# and nothing turns the other way; Catmull-Rom overshot 12 % with reversed lobes (t91). The moves keep Catmull-Rom.
# The network (B2') reads `flat_tilts` (prim array beside `edit_cp`) and may read `tilt_slopes` as a second array
# rather than computing the slopes in VEX; `tilt_at` is the rule its VEX must match.
# ---------------------------------------------------------------------------

def tilted(tilts) -> bool:
    """Some tilt is over config.TILT_STILL."""
    return any(abs(float(t)) > config.TILT_STILL for t in (tilts if tilts is not None else ()))


def tilt_slopes(tilts, knots=None):
    """The monotone Hermite's slope at each handle (radians per handle step), see the notes above. Uneven `knots`
    (note 28): the same rule on the deltas per share, d_k = (t_(k+1) - t_k) / h_k, slopes per share."""
    np = _np()
    t = np.asarray(tilts, dtype=float).reshape(-1)
    K = len(t)
    m = np.zeros(K)
    if K < 2:
        return m
    d = np.diff(t)
    if uneven(knots, K):
        d = d / np.diff(np.asarray(knots, dtype=float))
    m[0], m[-1] = d[0] / 2.0, d[-1] / 2.0
    if K > 2:
        a, b = d[:-1], d[1:]
        same = (a * b) > 0
        m[1:-1] = np.where(same, 2.0 * a * b / np.where(same, a + b, 1.0), 0.0)
    return m


def tilt_at(tilts, u, knots=None):
    """The tilt (radians) at shares `u` (0 root .. 1 tip, clamped) of the lock: the monotone interpolation of the
    handles' tilts (notes above). No tilt ([]) is 0 everywhere; one value is that value everywhere. Uneven `knots`
    (note 28): the handles at those shares, the Hermite on each segment's own length; even ones take the code below
    unchanged."""
    np = _np()
    u = np.clip(np.asarray(u, dtype=float), 0.0, 1.0)
    t = np.asarray(tilts if tilts is not None else (), dtype=float).reshape(-1)
    K = len(t)
    if K == 0:
        return np.zeros_like(u)
    if K == 1:
        return np.full_like(u, t[0])
    if uneven(knots, K):
        s = np.asarray(knots, dtype=float)
        m = tilt_slopes(t, s)
        k = np.clip(np.searchsorted(s, u, side="right") - 1, 0, K - 2)
        h = s[k + 1] - s[k]
        f = (u - s[k]) / h
        f2, f3 = f * f, f * f * f
        return ((2 * f3 - 3 * f2 + 1) * t[k] + (f3 - 2 * f2 + f) * h * m[k] + (-2 * f3 + 3 * f2) * t[k + 1]
                + (f3 - f2) * h * m[k + 1])
    m = tilt_slopes(t)
    x = u * (K - 1)
    k = np.minimum(np.floor(x).astype(int), K - 2)
    f = x - k
    f2, f3 = f * f, f * f * f
    return ((2 * f3 - 3 * f2 + 1) * t[k] + (f3 - 2 * f2 + f) * m[k] + (-2 * f3 + 3 * f2) * t[k + 1]
            + (f3 - f2) * m[k + 1])


def clean_tilts(tilts) -> list[float]:
    """Tilts as stored: floats, [] when none is over config.TILT_STILL (no tilt = the groom as before). A value
    that is not a finite number raises ValueError (the adapter writes nothing then)."""
    out = [_tilt_number(v) for v in (tilts if tilts is not None else ())]
    return out if tilted(out) else []


def _tilt_number(v) -> float:
    if isinstance(v, (bool, str, bytes)):
        raise ValueError(f"a tilt that is not a number: {v!r}")
    f = float(v)
    if not math.isfinite(f):
        raise ValueError(f"a tilt that is not a finite number: {v!r}")
    return f


def resample_tilts(tilts, K: int, knots=None) -> list[float]:
    """A lock's tilts on K handles: the monotone curve through the old ones (`tilt_at`) read at the new handles'
    shares k / (K - 1). For a handle count change (U1) and for a redraw, which keeps the tilts by share along the
    new curve (the user). No tilt stays []; K handles at the same shares give the same values. `knots`: the old
    handles' own shares (note 28); the new ones are even."""
    K = int(K)
    if K < 1:
        raise ValueError("a lock needs at least 1 handle for a tilt")
    if not tilted(tilts):
        return []
    if len(tilts) == K and not uneven(knots, len(tilts)):
        return [float(t) for t in tilts]
    return clean_tilts(tilt_at(tilts, handle_shares(K) if K > 1 else [0.0], knots).tolist())


def lock_tilts(tilts, K: int):
    """The tilts of K handles as an array (zeros for none; resampled when stored for another count): what the
    viewer state shows on each handle and the strip's field reads."""
    np = _np()
    got = resample_tilts(tilts, K)
    return np.asarray(got, dtype=float) if got else np.zeros(int(K))


def set_tilts(tilts, K: int, changes: dict, add: bool = False) -> list[float]:
    """The tilts after the artist set handle k to `changes[k]` radians (or turned it by that much with `add`, a ring
    drag over several picked handles), on a lock of K handles; tilts stored for another count are resampled first.
    A handle outside 0..K-1 or a value that is not a finite number raises ValueError. Returns what to store ([] when
    every tilt is within config.TILT_STILL)."""
    K = int(K)
    if K < 2:
        raise ValueError("a lock needs at least 2 handles")
    out = [float(v) for v in lock_tilts(tilts, K)]
    for k, v in dict(changes).items():
        if isinstance(k, bool) or int(k) != k or not 0 <= int(k) < K:
            raise ValueError(f"handle {k!r} is not one of the lock's {K}")
        f = _tilt_number(v)
        out[int(k)] = out[int(k)] + f if add else f
    return clean_tilts(out)


def flat_tilts(tilts) -> list[float]:
    """Tilts as the flat float array the network stores on a spine prim beside `edit_cp` ([] = no tilt: the network
    skips the turn, the groom byte-equal)."""
    return [float(t) for t in tilts] if tilted(tilts) else []


def unflat_tilts(values) -> list[float]:
    """The inverse of `flat_tilts`."""
    return [float(v) for v in values] if tilted(values) else []


# ---------------------------------------------------------------------------
# Width and thickness per handle (B7', the user 2026-12-03: "like tilt"). A lock's `widths` / `thicks` hold one
# multiplier a handle (1 = the lock as measured, after Lock width x / Lock thickness x); between handles the same
# monotone rule as the tilt, on the multiplier: a value between two handles lies between theirs, so a thin handle
# between two wide ones never goes thinner than it. [] = none (every value within config.SECTION_STILL of 1): the
# network leaves the lock as it was, byte-equal. The network reads `flat_sections` (prim arrays edit_width /
# edit_thick); `section_at` is the rule its VEX (tilt_at on the multiplier) matches.
# ---------------------------------------------------------------------------

def sectioned(values) -> bool:
    """Some multiplier is off 1 by more than config.SECTION_STILL."""
    return any(abs(float(v) - 1.0) > config.SECTION_STILL for v in (values if values is not None else ()))


def _section_number(v) -> float:
    if isinstance(v, (bool, str, bytes)):
        raise ValueError(f"a width / thickness that is not a number: {v!r}")
    f = float(v)
    if not math.isfinite(f):
        raise ValueError(f"a width / thickness that is not a finite number: {v!r}")
    lo, hi = config.SECTION_RANGE
    if not lo <= f <= hi:
        raise ValueError(f"a width / thickness x {f:g} outside {lo:g} .. {hi:g}")
    return f


def clean_sections(values) -> list[float]:
    """Multipliers as stored: floats, [] when none is off 1 (the groom as before). A value that is not a finite number
    within config.SECTION_RANGE raises ValueError (the adapter writes nothing then)."""
    out = [_section_number(v) for v in (values if values is not None else ())]
    return out if sectioned(out) else []


def section_at(values, u, knots=None):
    """The multiplier at shares `u` (0 root .. 1 tip, clamped) of the lock: the monotone interpolation of the
    handles' multipliers (`tilt_at` on them, with the handles' own `knots` when uneven). None ([]) is 1 everywhere."""
    np = _np()
    u = np.asarray(u, dtype=float)
    if not sectioned(values):
        return np.ones_like(np.clip(u, 0.0, 1.0))
    return tilt_at([float(v) for v in values], u, knots)


def resample_sections(values, K: int, knots=None) -> list[float]:
    """A lock's multipliers on K handles (a handle count change, a redraw by share), as `resample_tilts`."""
    K = int(K)
    if K < 1:
        raise ValueError("a lock needs at least 1 handle for a width / thickness")
    if not sectioned(values):
        return []
    if len(values) == K and not uneven(knots, len(values)):
        return [float(v) for v in values]
    got = section_at(values, handle_shares(K) if K > 1 else [0.0], knots).tolist()
    lo, hi = config.SECTION_RANGE
    return clean_sections([min(max(v, lo), hi) for v in got])


def lock_sections(values, K: int):
    """The multipliers of K handles as an array (ones for none; resampled when stored for another count)."""
    np = _np()
    got = resample_sections(values, K)
    return np.asarray(got, dtype=float) if got else np.ones(int(K))


def set_sections(values, K: int, changes: dict, mul: bool = False) -> list[float]:
    """The multipliers after the artist set handle k to `changes[k]` (or multiplied it by that with `mul`, a viewport
    drag over several picked handles), on a lock of K handles. A handle outside 0..K-1, or a value (or result) outside
    config.SECTION_RANGE, raises ValueError. Returns what to store ([] when every value is 1)."""
    K = int(K)
    if K < 2:
        raise ValueError("a lock needs at least 2 handles")
    out = [float(v) for v in lock_sections(values, K)]
    for k, v in dict(changes).items():
        if isinstance(k, bool) or int(k) != k or not 0 <= int(k) < K:
            raise ValueError(f"handle {k!r} is not one of the lock's {K}")
        f = _section_number(v) if not mul else float(v)
        if mul:
            if isinstance(v, (bool, str, bytes)) or not math.isfinite(f) or f <= 0:
                raise ValueError(f"a width / thickness factor that is not a positive number: {v!r}")
            lo, hi = config.SECTION_RANGE
            f = min(max(out[int(k)] * f, lo), hi)
        out[int(k)] = f
    return clean_sections(out)


def flat_sections(values) -> list[float]:
    """Multipliers as the flat float array the network stores on a spine prim ([] = none, the groom byte-equal)."""
    return [float(v) for v in values] if sectioned(values) else []


def thick_floor(width, thick, share: float, s=0.0):
    """B7' minimum lock thickness (the user 2026-12-03): the thickness a lock's cross-section is brought up to at
    across place `s` (-1 .. 1): `share` x its width, on an ellipse across (full at the middle, 0 at the edges), never
    less than it already has. 0 = off. The rule fit_to_lock's VEX applies to each strand's spread across the
    thickness (`thick` is that spread there)."""
    np = _np()
    s = np.clip(np.asarray(s, dtype=float), -1.0, 1.0)
    want = max(float(share), 0.0) * np.asarray(width, dtype=float) * np.sqrt(np.maximum(1.0 - s * s, 0.0))
    return np.maximum(np.asarray(thick, dtype=float), want)


# ---------------------------------------------------------------------------------------------------------------------
# v0.4 W1a / W1: the measured conversion (docs/plans/grooming_v0_4.md 5.1, block "W1a model contract")
# ---------------------------------------------------------------------------------------------------------------------

def _half_box(widths, depths):
    np = _np()
    W = np.asarray(widths, dtype=float)
    D = np.asarray(depths, dtype=float)
    return np.maximum(0.5 * W, 1e-12), np.maximum(0.5 * np.maximum(D, 1e-3 * W), 1e-12)


def measured_centre(a, b, station, widths, depths):
    """Pure (numpy, v0.4 W1 round 2): each station's section centre, the mean of its samples' place in the station's
    half box ((a / (w / 2), b / (d / 2)), as `measured_outline` reads them): the card's centroid in the spine frame,
    1 = the half width / depth. A station with no sample takes the nearest station's that has one; with none at all
    the spine (0, 0). Kept within -1..1. Returns a (K, 2) array."""
    np = _np()
    hw, hd = _half_box(widths, depths)
    K = len(hw)
    C = np.zeros((K, 2))
    st = np.asarray(station, dtype=int)
    A = np.asarray(a, dtype=float)
    B = np.asarray(b, dtype=float)
    n = np.zeros(K)
    if len(st):
        ok = (st >= 0) & (st < K) & np.isfinite(A) & np.isfinite(B)
        st, A, B = st[ok], A[ok], B[ok]
        np.add.at(C[:, 0], st, A / hw[st])
        np.add.at(C[:, 1], st, B / hd[st])
        np.add.at(n, st, 1.0)
    have = n > 0
    C[have] /= n[have, None]
    if have.any() and not have.all():
        idx = np.flatnonzero(have)
        for k in np.flatnonzero(~have):
            C[k] = C[idx[np.argmin(np.abs(idx - k))]]
    return np.clip(C, -1.0, 1.0)


def measured_smooth(outline, centre, sigma: float = config.MEASURED_SMOOTH_STATIONS):
    """(outline, centre) smoothed along the stations (rows): a Gaussian of `sigma` stations, normalised at the ends;
    the outline is smoothed as R^2 (an area) and taken back to radii. sigma <= 0 or one station: returned as given."""
    import numpy as np
    R = np.asarray(outline, dtype=np.float64)
    C = np.asarray(centre, dtype=np.float64)
    n = len(R)
    if sigma <= 0 or n < 2:
        return R, C
    i = np.arange(n, dtype=np.float64)
    W = np.exp(-0.5 * ((i[:, None] - i[None, :]) / float(sigma)) ** 2)
    W /= W.sum(1, keepdims=True)
    return np.sqrt(W @ (R * R)), (W @ C if len(C) == n else C)


def measured_outline(a, b, station, widths, depths, angles: int = config.MEASURED_ANGLES, centre=None):
    """Pure (numpy): each station's outline as `angles` polar radii (plan 5.1) from samples of the card. `a`, `b`: each
    sample's offset from its station's spine point along the width axis and along tangent x axis (scene units);
    `station`: its station index; `widths` / `depths`: each station's full width / depth. A sample at (a, b) lies at
    (a / (w / 2), b / (d / 2)) in the station's half box; each ray (angle 2 pi j / angles, 0 along the width axis)
    takes the largest radius of the samples nearest it. A ray no sample is nearest is filled from its neighbours (R^2
    linear in the angle, the section tables' model), a station with no sample from the nearest station that has one,
    and with none at all the box. Radii are kept within config.MEASURED_R_MIN..MAX. `centre` (K, 2), in the half box
    (`measured_centre`): the rays start there instead of at the spine point. Returns a (K, angles) array."""
    np = _np()
    hw, hd = _half_box(widths, depths)
    K = len(hw)
    st = np.asarray(station, dtype=int)
    A = np.asarray(a, dtype=float)
    B = np.asarray(b, dtype=float)
    C = np.zeros((K, 2)) if centre is None else np.asarray(centre, dtype=float).reshape(K, 2)
    R = np.full((K, angles), -1.0)
    if len(st):
        ok = (st >= 0) & (st < K) & np.isfinite(A) & np.isfinite(B)
        st, A, B = st[ok], A[ok], B[ok]
        x, y = A / hw[st] - C[st, 0], B / hd[st] - C[st, 1]
        r = np.hypot(x, y)
        j = np.rint(np.mod(np.arctan2(y, x), 2 * math.pi) / (2 * math.pi) * angles).astype(int) % angles
        np.maximum.at(R, (st, j), r)
    th = 2 * math.pi * np.arange(angles) / angles
    box = 1.0 / np.maximum(np.abs(np.cos(th)), np.abs(np.sin(th)))
    have = (R >= 0).any(axis=1)
    for k in range(K):
        row = R[k]
        got = np.flatnonzero(row >= 0)
        if len(got) == 0 or len(got) == angles:
            continue
        r2 = row[got] ** 2
        xs = np.concatenate([got - angles, got, got + angles]).astype(float)
        R[k] = np.sqrt(np.interp(np.arange(angles, dtype=float), xs, np.concatenate([r2, r2, r2])))
    if have.any():
        idx = np.flatnonzero(have)
        for k in np.flatnonzero(~have):
            R[k] = R[idx[np.argmin(np.abs(idx - k))]]
    else:
        R[:] = box
    return np.clip(R, config.MEASURED_R_MIN, config.MEASURED_R_MAX)


def outline_rays(radii, rays: int = config.SECTION_RAYS):
    """Pure (numpy): a measured outline (radii at len(radii) equal angles) at `rays` equal angles, R^2 linear in the
    angle between its rays (effects.r_at's model), so a section key reads the same shape."""
    np = _np()
    R = np.asarray(radii, dtype=float)
    k = len(R)
    x = np.arange(rays) / rays * k
    j = np.floor(x).astype(int) % k
    f = x - np.floor(x)
    return np.sqrt(R[j] ** 2 * (1 - f) + R[(j + 1) % k] ** 2 * f)


def measured_tip(points, tangents, axes, widths, depths, twists, samples, at_start: bool = False, point=None,
                 vertices=None):
    """Pure (numpy, v0.4 W1, pointed tips): the spine run on past its tip end to the card's own point. The mesh's
    spine stops short of the point (Helen: 0.4-1.6 cm, where the card is still wide), and `spine_offsets` folds the
    samples past the end onto the last station, so the hair stopped on a flat line as wide as the card. The point is
    `config.MEASURED_TIP_PCT` of the samples' reach past the end along its tangent; new stations follow a quadratic
    curve from the end, along its tangent, to the samples' centroid at the point, each with the width / depth of the samples near it (their extent
    across the width axis / through it, as lock_width is measured, scaled to agree with the last spine station),
    down to `MEASURED_TIP_WIDTH_MIN` of the last station's at the point; the new stations are half the spine's
    spacing apart, at least `MEASURED_TIP_STATIONS_MIN`. `at_start`: the tip is the first point (a
    flipped lock). `vertices`: the card's own points (the user, 2026-12-08, "the mesh's tip gathers into a single
    point"): its point is the vertex nearest the last station that lies farthest past it along its tangent, and the
    run-on ends exactly there; the samples set only the widths (a percentile of 4000 samples stopped 0.34 cm short of
    hair_back_08's point; the vertex farthest along the mesh from the root is a side corner on a hooked or slanted
    card, 2.4 cm behind hair_bang_04's). `point` gives the point itself. Returns (points, tangents, axes, widths, depths, twists, u, added); u is the arc
    length share."""
    np = _np()
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    T = np.asarray(tangents, dtype=float).reshape(-1, 3)
    X = np.asarray(axes, dtype=float).reshape(-1, 3)
    W = np.asarray(widths, dtype=float).reshape(-1)
    D = np.asarray(depths, dtype=float).reshape(-1)
    Tw = np.asarray(twists, dtype=float).reshape(-1)
    S = np.asarray(samples, dtype=float).reshape(-1, 3)

    def arc_u(Q):
        s_ = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
        return s_ / s_[-1] if s_[-1] > 0 else np.linspace(0.0, 1.0, len(Q))

    if at_start:
        out = measured_tip(P[::-1], -T[::-1], X[::-1], W[::-1], D[::-1], Tw[::-1], S, point=point, vertices=vertices)
        Pn, Tn, Xn, Wn, Dn, Twn, _u, added = out
        Pn, Tn = Pn[::-1], -Tn[::-1]
        return Pn, Tn, Xn[::-1], Wn[::-1], Dn[::-1], Twn[::-1], arc_u(Pn), added
    K = len(P)
    none = (P, T, X, W, D, Tw, arc_u(P) if K > 1 else np.zeros(K), 0)
    if K < 3 or len(S) == 0:
        return none
    step = float(np.linalg.norm(np.diff(P, axis=0), axis=1).mean())
    t = T[-1] / max(float(np.linalg.norm(T[-1])), 1e-12)
    e = (S - P[-1]) @ t
    # only the card's own end: samples nearest the last station (a curled cap's far side lies past the end as well)
    past = (e > 0) & (spine_offsets(P, T, X, S)[0] == K - 1)
    if int(past.sum()) < config.MEASURED_TIP_MIN_SAMPLES:
        return none
    pt = None if point is None else np.asarray(point, dtype=float).reshape(3)
    if pt is None and vertices is not None and len(vertices):
        V = np.asarray(vertices, dtype=float).reshape(-1, 3)
        Vk = V[spine_offsets(P, T, X, V)[0] == K - 1]
        if len(Vk):
            pt = Vk[int(np.argmax((Vk - P[-1]) @ t))]
    if pt is not None and float((pt - P[-1]) @ t) <= 0:
        pt = None                               # the spine already reaches past it: the samples decide
    reach = float(np.percentile(e[past], config.MEASURED_TIP_PCT)) if pt is None else float((pt - P[-1]) @ t)
    L = min(reach, config.MEASURED_TIP_MAX_SHARE * step * (K - 1))
    if step <= 0 or L < config.MEASURED_TIP_MIN_SHARE * step:
        return none
    n = max(config.MEASURED_TIP_STATIONS_MIN, int(math.ceil(2.0 * L / step)))   # half the spacing: a smooth narrowing
    at = np.linspace(0.0, L, n + 1)[1:]
    h = 0.5 * L / n
    x0 = X[-1] - t * float(X[-1] @ t)
    x0 /= max(float(np.linalg.norm(x0)), 1e-12)
    m0 = np.cross(t, x0)
    lat = S - P[-1] - e[:, None] * t           # each sample's place across the end's tangent
    # the path: a quadratic curve leaving the end along its tangent and reaching the samples' centroid at the point
    # (slab centroids alone zigzag on a wide card end: hair_base_03 turned 40-80 deg from one station to the next)
    end_sel = past & (e >= L - 2 * h)
    c_tip = lat[end_sel].mean(axis=0) if end_sel.any() else np.zeros(3)
    if pt is not None and L >= reach:
        c_tip = (pt - P[-1]) - reach * t         # the card's own point, across the end's tangent
    q0, q1, q2 = P[-1], P[-1] + 0.5 * L * t, P[-1] + L * t + c_tip
    newP, ext_a, ext_b = [], [], []
    for j, ej in enumerate(at):
        f = ej / L
        q = (1 - f) ** 2 * q0 + 2 * (1 - f) * f * q1 + f * f * q2
        c = q - P[-1] - ((q - P[-1]) @ t) * t      # the path's place across the end's tangent
        newP.append(q)
        sel = past & (np.abs(e - ej) <= h) if j < n - 1 else past & (e >= ej - h)
        a_, b_ = (lat[sel] - c) @ x0, (lat[sel] - c) @ m0
        ext_a.append(float(a_.max() - a_.min()) if sel.sum() > 1 else 0.0)
        ext_b.append(float(b_.max() - b_.min()) if sel.sum() > 1 else 0.0)
    # the scale between the samples' extent and the spine's width / depth, read on the last spine station: the new
    # stations take its outline, so the hair keeps the width it has there (hair_base_03's last stations record 2.3-2.8
    # cm where its card narrows from 2.1 to 1.3: a scale of three stations pinched the hair by a third at once)
    st, a, b = spine_offsets(P, T, X, S)
    s_ = st == K - 1
    kw = kd = 1.0
    if s_.sum() > 1:
        if np.ptp(a[s_]) > 0:
            kw = float(np.clip(W[-1] / np.ptp(a[s_]), *config.MEASURED_TIP_SCALE))
        if np.ptp(b[s_]) > 0:
            kd = float(np.clip(D[-1] / np.ptp(b[s_]), *config.MEASURED_TIP_SCALE))
    wmin, dmin = config.MEASURED_TIP_WIDTH_MIN * W[-1], config.MEASURED_TIP_WIDTH_MIN * D[-1]
    Wx = np.minimum(np.maximum(np.asarray(ext_a) * kw, wmin), W[-1])
    Dx = np.minimum(np.maximum(np.asarray(ext_b) * kd, dmin), D[-1])
    Wx[-1], Dx[-1] = wmin, dmin                 # the point
    Wx = np.minimum.accumulate(Wx)              # never wider towards the point
    Dx = np.minimum.accumulate(Dx)
    Pn = np.vstack([P, np.asarray(newP)])
    Tn = np.vstack([T, np.zeros((n, 3))])
    for k in range(K, K + n):           # the spine's own stations keep theirs
        d = Pn[min(k + 1, K + n - 1)] - Pn[max(k - 1, 0)]
        ln = float(np.linalg.norm(d))
        Tn[k] = d / ln if ln > 0 else Tn[k - 1]
    Xn = np.vstack([X, np.zeros((n, 3))])
    for k in range(K, K + n):
        x = X[-1] - Tn[k] * float(X[-1] @ Tn[k])
        ln = float(np.linalg.norm(x))
        Xn[k] = x / ln if ln > 0 else Xn[k - 1]
    return (Pn, Tn, Xn, np.concatenate([W, Wx]), np.concatenate([D, Dx]), np.concatenate([Tw, np.full(n, Tw[-1])]),
            arc_u(Pn), n)


def spine_offsets(points, tangents, axes, samples):
    """Pure (numpy): each sample's place against a spine (K points with their tangent and width axis): its nearest
    station (the nearest point on the polyline, rounded to the station there) and its offset there along the width
    axis (a) and along tangent x axis (b), the frame interpolated along the segment. Returns (station, a, b)."""
    np = _np()
    P = np.asarray(points, dtype=float)
    T = np.asarray(tangents, dtype=float)
    X = np.asarray(axes, dtype=float)
    S = np.asarray(samples, dtype=float).reshape(-1, 3)
    if len(S) == 0 or len(P) < 2:
        return np.zeros(0, int), np.zeros(0), np.zeros(0)
    seg0, seg1 = P[:-1], P[1:]
    d = seg1 - seg0
    L2 = np.maximum(np.einsum("ij,ij->i", d, d), 1e-30)
    best = np.full(len(S), np.inf)
    bi = np.zeros(len(S), int)
    bf = np.zeros(len(S))
    for i in range(len(seg0)):         # K segments, every sample: a lock has ~4000 samples, 48 segments
        f = np.clip(((S - seg0[i]) @ d[i]) / L2[i], 0.0, 1.0)
        q = seg0[i] + f[:, None] * d[i]
        dist = np.einsum("ij,ij->i", S - q, S - q)
        m = dist < best
        best[m], bi[m], bf[m] = dist[m], i, f[m]
    c = P[bi] + bf[:, None] * d[bi]
    t = T[bi] * (1 - bf)[:, None] + T[bi + 1] * bf[:, None]
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)
    x = X[bi] * (1 - bf)[:, None] + X[bi + 1] * bf[:, None]
    x = x - t * np.einsum("ij,ij->i", x, t)[:, None]
    x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
    m = np.cross(t, x)
    off = S - c
    station = np.where(bf < 0.5, bi, bi + 1)
    return station, np.einsum("ij,ij->i", off, x), np.einsum("ij,ij->i", off, m)


def card_slices(points, tangents, axes, e0, e1, stations=None):
    """Pure (numpy, t164): the card's own cross-section at stations of a spine: its polygon edges (`e0` -> `e1`, (n, 3)
    each) cut by each station's plane (through its point, normal to its tangent). A cut is kept only where the spine's
    nearest station is that one (a curled card's other turn crosses the plane too). `stations`: the indices to cut
    (None: all). Returns (station, a, b) of every cut kept, as `spine_offsets` gives samples."""
    np = _np()
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    T = np.asarray(tangents, dtype=float).reshape(-1, 3)
    X = np.asarray(axes, dtype=float).reshape(-1, 3)
    E0 = np.asarray(e0, dtype=float).reshape(-1, 3)
    E1 = np.asarray(e1, dtype=float).reshape(-1, 3)
    none = (np.zeros(0, int), np.zeros(0), np.zeros(0))
    if len(P) < 2 or len(E0) == 0:
        return none
    want = range(len(P)) if stations is None else [int(k) for k in stations]
    cuts, at = [], []
    for k in want:
        t = T[k] / max(float(np.linalg.norm(T[k])), 1e-12)
        s0, s1 = (E0 - P[k]) @ t, (E1 - P[k]) @ t
        m = (s0 * s1 < 0) | ((s0 == 0) & (s1 != 0))
        if not m.any():
            continue
        f = s0[m] / (s0[m] - s1[m])
        cuts.append(E0[m] + f[:, None] * (E1[m] - E0[m]))
        at.append(np.full(int(m.sum()), k))
    if not cuts:
        return none
    Q, at = np.vstack(cuts), np.concatenate(at)
    st, a, b = spine_offsets(P, T, X, Q)
    ok = st == at
    return st[ok], a[ok], b[ok]


def _hull(xy):
    """Pure: the convex hull of 2D points, counter-clockwise (Andrew's monotone chain)."""
    np = _np()
    pts = sorted(set(map(tuple, np.round(np.asarray(xy, dtype=float), 12))))
    if len(pts) < 3:
        return np.asarray(pts, dtype=float).reshape(-1, 2)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return np.asarray(lo[:-1] + hi[:-1], dtype=float)


def cut_outline(a, b, station, widths, depths, centre, angles: int = config.MEASURED_ANGLES):
    """Pure (numpy, t164): each station's outline from the card's cut there (`card_slices`): the polar radius, from the
    centre, of the cut's convex hull along each ray, in the half box (as `measured_outline`). The largest radius of the
    points nearest a ray (`measured_outline`) reads the hypotenuse of a point beside the ray: on a cut, which has few
    points, that widened the outline 3 % (Helen) to 20 % (the Goat's thick cards). A station without a cut, or a ray
    that leaves the hull nowhere (the centre outside it), is filled as `measured_outline` fills them. Returns (K, angles)."""
    np = _np()
    hw, hd = _half_box(widths, depths)
    K = len(hw)
    C = np.asarray(centre, dtype=float).reshape(K, 2)
    st = np.asarray(station, dtype=int)
    A = np.asarray(a, dtype=float)
    B = np.asarray(b, dtype=float)
    th = 2 * math.pi * np.arange(angles) / angles
    dx, dy = np.cos(th), np.sin(th)
    R = np.full((K, angles), -1.0)
    for k in set(int(i) for i in st):
        s_ = st == k
        H = _hull(np.column_stack([A[s_] / hw[k] - C[k, 0], B[s_] / hd[k] - C[k, 1]]))
        if len(H) < 3:
            continue
        p, q = H, np.roll(H, -1, axis=0)
        e = q - p                                            # ray t d = p + s e: t, s by Cramer's rule
        den = dx[:, None] * e[None, :, 1] - dy[:, None] * e[None, :, 0]
        ok = np.abs(den) > 1e-12
        den = np.where(ok, den, 1.0)
        t = (p[None, :, 0] * e[None, :, 1] - p[None, :, 1] * e[None, :, 0]) / den
        sp = (p[None, :, 0] * dy[:, None] - p[None, :, 1] * dx[:, None]) / den
        hit = ok & (t > 0) & (sp >= -1e-9) & (sp <= 1 + 1e-9)
        r = np.where(hit, t, -1.0).max(axis=1)
        R[k] = r
    have = (R >= 0).any(axis=1)
    box = 1.0 / np.maximum(np.abs(np.cos(th)), np.abs(np.sin(th)))
    for k in range(K):
        got = np.flatnonzero(R[k] >= 0)
        if 0 < len(got) < angles:
            r2 = R[k, got] ** 2
            xs = np.concatenate([got - angles, got, got + angles]).astype(float)
            R[k] = np.sqrt(np.interp(np.arange(angles, dtype=float), xs, np.concatenate([r2, r2, r2])))
    if have.any():
        idx = np.flatnonzero(have)
        for k in np.flatnonzero(~have):
            R[k] = R[idx[np.argmin(np.abs(idx - k))]]
    else:
        R[:] = box
    return np.clip(R, config.MEASURED_R_MIN, config.MEASURED_R_MAX)


def _slice_widths(P, T, X, E0, E1, stations):
    np = _np()
    st, a, b = card_slices(P, T, X, E0, E1, stations)
    w = np.full(len(P), np.nan)
    d = np.full(len(P), np.nan)
    for k in set(int(i) for i in stations):
        s_ = st == k
        if s_.sum() > 1:
            w[k], d[k] = float(np.ptp(a[s_])), float(np.ptp(b[s_]))
    return w, d


def measured_sliced(points, tangents, axes, widths, depths, twists, samples, e0, e1, run_on: int = 0,
                    at_start: bool = False, share: float = config.MEASURED_SLICE_SHARE,
                    blend: float = config.MEASURED_SLICE_BLEND):
    """Pure (numpy, t164; the user via 077, 2026-12-09: "the original mesh is already pointed, but Measure does not see
    it"): a measured record's stations followed down to the card's point. Over the last `share` of the record (by arc,
    from the tip end) each station's section is the card's own cut by its plane (`card_slices`): width / depth the
    cut's extent across the width axis / through it, outline and centre from the cut's points. The samples nearest a
    station spread half a spacing either side, so where the card narrows fast the station read its wide part (Helen's
    last spine stations 1.5-2.2 x the card). The first `blend` of that span goes from the samples' section to the cut's
    (widths linearly, outlines as R^2). Only the samples' outline is smoothed along the stations (`measured_smooth`):
    smoothed, the cuts' outlines widened the last stations up to 2.25 x (hair_back_16); the cut's own shape and centre
    are smoothed in the cut's box, which does not widen it. No stations are added and none moved onto the cut's
    middle (tried: tail corners p95 39 -> 62-125 deg on Helen): the HDA reads a spine by point index
    (`primuv(.., set(u, 0, 0))`) while the outline keys are by arc, so uneven stations put sections in the wrong place,
    and Helen's strands have ~1.9 cm segments, coarser than any denser station. The `run_on` last
    stations (`measured_tip`'s, past the spine's end) never widen towards the point, and the last of them is the point
    (`MEASURED_TIP_WIDTH_MIN` of the last spine station, the outline of the station before). `at_start`: the tip is the
    first station (a flipped lock). Returns (points, tangents, axes, widths, depths, twists, u, outline, centre, added),
    u the arc share, `added` always 0 (kept for the callers). Without edges: the samples' section, as before t164."""
    np = _np()
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    T = np.asarray(tangents, dtype=float).reshape(-1, 3)
    X = np.asarray(axes, dtype=float).reshape(-1, 3)
    W = np.asarray(widths, dtype=float).reshape(-1)
    D = np.asarray(depths, dtype=float).reshape(-1)
    Tw = np.asarray(twists, dtype=float).reshape(-1)
    S = np.asarray(samples, dtype=float).reshape(-1, 3)
    E0 = np.asarray(e0, dtype=float).reshape(-1, 3)
    E1 = np.asarray(e1, dtype=float).reshape(-1, 3)

    def arc(Q):
        s_ = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
        return s_ / s_[-1] if s_[-1] > 0 else np.linspace(0.0, 1.0, len(Q))

    if at_start:
        out = measured_sliced(P[::-1], -T[::-1], X[::-1], W[::-1], D[::-1], Tw[::-1], S, E0, E1, run_on=run_on,
                              share=share, blend=blend)
        Pn, Tn, Xn, Wn, Dn, Twn, _u, R, C, added = out
        Pn = Pn[::-1]
        return (Pn, -Tn[::-1], Xn[::-1], Wn[::-1], Dn[::-1], Twn[::-1], arc(Pn), R[::-1], C[::-1], added)
    K = len(P)
    past = np.zeros(K, bool)
    if run_on:
        past[K - int(run_on):] = True
    if K < 3 or len(E0) == 0:
        st, a, b = spine_offsets(P, T, X, S)
        C = measured_centre(a, b, st, W, D)
        return P, T, X, W, D, Tw, arc(P), measured_outline(a, b, st, W, D, centre=C), C, 0
    u = arc(P)
    f = np.clip((u - (1.0 - share)) / max(blend, 1e-12), 0.0, 1.0)
    region = np.flatnonzero(f > 0)
    ws, ds = _slice_widths(P, T, X, E0, E1, region)
    have = np.isfinite(ws) & (ws > 0)
    Wn, Dn = W.copy(), D.copy()
    Wn[have] = (1 - f[have]) * W[have] + f[have] * ws[have]
    hd = have & np.isfinite(ds) & (ds > 0)
    Dn[hd] = (1 - f[hd]) * D[hd] + f[hd] * ds[hd]
    last_spine = K - 1 - int(past.sum())
    if past.any():
        r = np.flatnonzero(past)
        Wn[r] = np.minimum.accumulate(np.minimum(Wn[r], Wn[last_spine]))
        Dn[r] = np.minimum.accumulate(np.minimum(Dn[r], Dn[last_spine]))
        Wn[-1] = config.MEASURED_TIP_WIDTH_MIN * Wn[last_spine]
        Dn[-1] = config.MEASURED_TIP_WIDTH_MIN * Dn[last_spine]
    st, a, b = spine_offsets(P, T, X, S)
    C = measured_centre(a, b, st, Wn, Dn)
    R, C = measured_smooth(measured_outline(a, b, st, Wn, Dn, centre=C), C)   # the samples' noise (round 3)
    sl_st, sl_a, sl_b = card_slices(P, T, X, E0, E1, region[have[region]])
    if len(sl_st):
        # the cut's own middle (its box), not its points' mean clipped to the half box: where the spine runs off the
        # card near its end (hair_base_07) the clipped centre left the cut outside the box and the outline bulged to
        # 2.4 x the card
        hw, hd = _half_box(Wn, Dn)
        Cl = np.zeros((K, 2))
        got = np.zeros(K, bool)
        for k in set(int(i) for i in sl_st):
            s_ = sl_st == k
            Cl[k] = (0.5 * (sl_a[s_].max() + sl_a[s_].min()) / hw[k], 0.5 * (sl_b[s_].max() + sl_b[s_].min()) / hd[k])
            got[k] = True
        if not got.all():
            idx = np.flatnonzero(got)
            for k in np.flatnonzero(~got):
                Cl[k] = Cl[idx[np.argmin(np.abs(idx - k))]]
        Cl = np.clip(Cl, -config.MEASURED_R_MAX, config.MEASURED_R_MAX)
        # the cut's shape and centre smoothed along the stations as the samples' are (round 3: unsmoothed, the area
        # map zigzagged the strands, tail corners p95 39 -> 54 deg on Helen); its size is W / D, not smoothed, and
        # the shape is in the cut's own box (1 on its axes), so smoothing it does not widen the tip
        Rl, Cl = measured_smooth(cut_outline(sl_a, sl_b, sl_st, Wn, Dn, Cl), Cl)
        g = np.where(have, f, 0.0)[:, None]
        R = np.sqrt((1 - g) * R * R + g * Rl * Rl)
        C = (1 - g) * C + g * Cl
    if past.any():
        R[-1], C[-1] = R[-2], C[-2]      # the point: no section of its own
    return P, T, X, Wn, Dn, Tw, u, R, C, 0


# ---------------------------------------------------------------------------------------------------------------------
# t165: Measure by the card's own edge loops (the user, 2026-12-09: "để 2 cách, mặc định đọc theo loop")
# ---------------------------------------------------------------------------------------------------------------------

class CardRings(NamedTuple):
    """A card read as a strip of edge loops (`card_rings`): `rings` the loops across it (point index arrays, each in
    its own order round the loop), first to last from the end nearest the spine's first point; `cap0` / `cap1` the
    card's points past the first / last loop (empty arrays for an open end); `why` "" or why it is not a loop strip
    (then `rings` is empty)."""
    rings: list
    cap0: object
    cap1: object
    why: str


def _edge_loops(faces, n_points: int):
    """Pure: the edge loops of a quad mesh: from each edge on through every point that has 4 quads round it, onto the
    edge opposite (sharing no face with the one it came by); a loop stops at any other point. Returns ([(points,
    closed)], neighbours per point)."""
    adj = [set() for _ in range(n_points)]
    pairs = [set() for _ in range(n_points)]      # per point, its neighbours that share a face corner with it
    quads_at = [0] * n_points
    for f in faces:
        n = len(f)
        for i in range(n):
            a, v, b = f[i - 1], f[i], f[(i + 1) % n]
            adj[v].add(a)
            adj[v].add(b)
            pairs[v].add((min(a, b), max(a, b)))
            quads_at[v] += 1

    def opposite(v: int, a: int):
        if len(adj[v]) != 4 or quads_at[v] != 4:
            return None
        side = {u for p in pairs[v] if a in p for u in p}
        c = [u for u in adj[v] if u not in side and u != a]
        return c[0] if len(c) == 1 else None

    seen: set = set()
    loops = []
    for a in range(n_points):
        for b in sorted(adj[a]):
            if (min(a, b), max(a, b)) in seen:
                continue
            seq = [a, b]
            seen.add((min(a, b), max(a, b)))
            closed = False
            while True:
                n = opposite(seq[-1], seq[-2])
                if n is None:
                    break
                e = (min(seq[-1], n), max(seq[-1], n))
                if n == seq[0]:
                    seen.add(e)
                    closed = True
                    break
                if e in seen:
                    break
                seen.add(e)
                seq.append(n)
            if not closed:
                back = [b, a]
                while True:
                    n = opposite(back[-1], back[-2])
                    if n is None:
                        break
                    e = (min(back[-1], n), max(back[-1], n))
                    if e in seen:
                        break
                    seen.add(e)
                    back.append(n)
                seq = back[::-1][:-2] + seq
            loops.append((seq, closed))
    return loops, adj


def _ring_centre(Q):
    """A closed loop's centre: its edges' midpoints weighted by their length (its vertices' mean leans to where the
    loop has more of them)."""
    np = _np()
    R = np.roll(Q, -1, axis=0)
    ln = np.linalg.norm(R - Q, axis=1)
    return ((Q + R) * 0.5 * ln[:, None]).sum(0) / ln.sum() if ln.sum() > 0 else Q.mean(0)


def _newell(Q):
    np = _np()
    R = np.roll(Q, -1, axis=0)
    n = np.cross(Q, R).sum(0)
    ln = float(np.linalg.norm(n))
    return n / ln if ln > 0 else n


def card_rings(faces, points, first=None, min_loops: int = config.MEASURED_LOOP_MIN) -> CardRings:
    """Pure (numpy, t165): a card (`faces`, point index lists into `points`) read by its own edge loops. Clean when
    every face is a quad, no edge has more than two faces, and one family of closed loops runs along the card as a
    chain (each loop next to the one before by a row of quads): at least `min_loops`, across the lock (each loop's
    plane square to the chain within 60 deg, `MEASURED_LOOP_ACROSS_*`), never turning back (two steps of the chain
    more than 90 deg apart) and holding `MEASURED_LOOP_COVER` of the faces. The family is the one whose chain travels
    farthest for its loops' size (the loops round the card's length stay in its middle). `first`: the chain starts at
    the end nearest it (the spine's first point). Caps: the points past the end loops, reached without crossing the
    next loop."""
    np = _np()
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    faces = [list(map(int, f)) for f in faces]
    none = np.zeros(0, int)

    def no(why):
        return CardRings([], none, none, why)

    if not faces:
        return no("no faces")
    sizes = {len(f) for f in faces}
    if sizes != {4}:
        return no("it has triangles" if 3 in sizes else "it has faces that are not quads")
    count: dict = {}
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            e = (min(a, b), max(a, b))
            count[e] = count.get(e, 0) + 1
    if max(count.values()) > 2:
        return no("edges shared by more than two faces")
    loops, adj = _edge_loops(faces, len(P))
    eid = {}
    for i, (seq, closed) in enumerate(loops):
        for a, b in zip(seq, seq[1:] + (seq[:1] if closed else [])):
            eid[(min(a, b), max(a, b))] = i
    parent = list(range(len(loops)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    nb = [set() for _ in loops]
    for f in faces:
        e = [eid[(min(a, b), max(a, b))] for a, b in zip(f, f[1:] + f[:1])]
        for i, j in ((e[0], e[2]), (e[1], e[3])):
            parent[find(i)] = find(j)
            if i != j:
                nb[i].add(j)
                nb[j].add(i)
    fams: dict = {}
    for i, (seq, closed) in enumerate(loops):
        if closed:
            fams.setdefault(find(i), []).append(i)
    best = None
    for mem in fams.values():
        sz = {}
        for i in mem:
            sz[len(loops[i][0])] = sz.get(len(loops[i][0]), 0) + 1
        size = max(sz, key=lambda s: (sz[s], s))
        keep = {i for i in mem if len(loops[i][0]) == size}
        if len(keep) < 2:
            continue

        def far(s, keep=keep):
            par = {s: None}
            q = [s]
            for x in q:
                for j in sorted(nb[x]):
                    if j in keep and j not in par:
                        par[j] = x
                        q.append(j)
            return q[-1], par
        a, _ = far(min(keep))
        b, par = far(a)
        chain = [b]
        while par[chain[-1]] is not None:
            chain.append(par[chain[-1]])
        cen = np.asarray([_ring_centre(P[loops[i][0]]) for i in chain])
        travel = float(np.linalg.norm(np.diff(cen, axis=0), axis=1).sum())
        perim = float(np.mean([np.linalg.norm(np.roll(P[loops[i][0]], -1, 0) - P[loops[i][0]], axis=1).sum()
                               for i in chain]))
        score = travel / max(perim, 1e-12)
        if best is None or score > best[0]:
            best = (score, chain, cen, size)
    if best is None:
        return no("no closed loops across it")
    _score, chain, cen, size = best
    if len(chain) < min_loops:
        return no(f"only {len(chain)} loops across it")
    if (len(chain) - 1) * size < config.MEASURED_LOOP_COVER * len(faces):
        return no("its loops cover too little of it")
    if first is not None:
        f0 = np.asarray(first, dtype=float).reshape(3)
        if np.linalg.norm(cen[-1] - f0) < np.linalg.norm(cen[0] - f0):
            chain, cen = chain[::-1], cen[::-1]
    step = np.diff(cen, axis=0)
    ln = np.linalg.norm(step, axis=1)
    if (ln <= 0).any():
        return no("two loops share a centre")
    d = step / ln[:, None]
    if (np.einsum("ij,ij->i", d[:-1], d[1:]) < 0).any():
        return no("its loops turn back")
    tan = np.vstack([d[:1], d[:-1] + d[1:], d[-1:]])
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)
    across = np.asarray([abs(float(_newell(P[loops[i][0]]) @ t)) for i, t in zip(chain, tan)])
    if (across >= config.MEASURED_LOOP_ACROSS_COS).mean() < config.MEASURED_LOOP_ACROSS_SHARE:
        return no("its loops are not across the lock")
    rings = [np.asarray(loops[i][0], dtype=int) for i in chain]
    used = set(int(v) for r in rings for v in r)

    def cap(end, nxt):
        block = used
        start = [u for v in end for u in adj[int(v)] if u not in block]
        out, seen_ = [], set(start)
        q = list(start)
        for x in q:
            out.append(x)
            for u in adj[x]:
                if u not in block and u not in seen_:
                    seen_.add(u)
                    q.append(u)
        return np.asarray(sorted(out), dtype=int)
    c0 = cap(rings[0], rings[1])
    c1 = cap(rings[-1], rings[-2])
    if len(set(c0.tolist()) & set(c1.tolist())):
        return no("its ends are joined")
    return CardRings(rings, c0, c1, "")


class CardCutter:
    """Pure (numpy, t165 round 2): a card cut by planes. `cut(c, t)` gives the cross-section of the card (`faces` of
    `points`) by the plane through `c` normal to `t`: the crossing points of its edges, the piece of the cut nearest
    `c` only (a curled card's other turn crosses the plane too), in order round the section; None when the plane
    misses it. The card's lengthwise edges ("rails") are what the plane meets: a rail that has ended on the card's
    end before the plane drops out, so a slanted or fanned end narrows section by section down to the vertex."""

    def __init__(self, points, faces):
        np = _np()
        self.P = np.asarray(points, dtype=float).reshape(-1, 3)
        index, rows = {}, []
        fe = []
        for f in faces:
            ids = []
            n = len(f)
            for i in range(n):
                a, b = int(f[i]), int(f[(i + 1) % n])
                key = (a, b) if a < b else (b, a)
                j = index.get(key)
                if j is None:
                    j = index[key] = len(rows)
                    rows.append(key)
                ids.append(j)
            fe.append(ids)
        self.E = np.asarray(rows, dtype=int).reshape(-1, 2)
        self.faces_edges = fe
        width = max(len(x) for x in fe) if fe else 0
        self.FE = np.full((len(fe), width), -1, dtype=int)
        for i, ids in enumerate(fe):
            self.FE[i, :len(ids)] = ids
        span = float(np.ptp(self.P, axis=0).max()) if len(self.P) else 1.0
        self.eps = max(span, 1e-9) * 1e-9

    def cut(self, c, t):
        np = _np()
        t = np.asarray(t, dtype=float)
        t = t / max(float(np.linalg.norm(t)), 1e-12)
        s = (self.P - np.asarray(c, dtype=float)) @ t
        s = np.where(np.abs(s) < self.eps, self.eps, s)           # a point on the plane counts above it
        s0, s1 = s[self.E[:, 0]], s[self.E[:, 1]]
        hit = s0 * s1 < 0
        if not hit.any():
            return None
        FE = self.FE
        crossed = np.where(FE >= 0, hit[np.clip(FE, 0, None)], False)
        rows = np.flatnonzero(crossed.sum(axis=1) >= 2)
        nb = {}
        for r in rows:
            ids = [int(e) for e, h in zip(FE[r], crossed[r]) if h]
            for i in range(0, len(ids) - 1, 2):
                a, b = ids[i], ids[i + 1]
                nb.setdefault(a, []).append(b)
                nb.setdefault(b, []).append(a)
        if not nb:
            return None
        e = np.asarray(sorted(nb), dtype=int)
        f = s0[e] / (s0[e] - s1[e])
        X = self.P[self.E[e, 0]] + f[:, None] * (self.P[self.E[e, 1]] - self.P[self.E[e, 0]])
        at = {int(k): i for i, k in enumerate(e)}
        seen, best, best_d = set(), None, None
        for k in nb:
            if k in seen:
                continue
            comp = []
            stack = [k]
            seen.add(k)
            while stack:
                v = stack.pop()
                comp.append(v)
                for w in nb[v]:
                    if w not in seen:
                        seen.add(w)
                        stack.append(w)
            dist = float(np.linalg.norm(X[[at[v] for v in comp]] - c, axis=1).min())
            if best_d is None or dist < best_d:
                best, best_d = comp, dist
        ends = [v for v in best if len(nb[v]) == 1]
        start = ends[0] if ends else best[0]
        order, prev, v = [start], None, start
        while True:
            nxt = [w for w in nb[v] if w != prev and w not in order[-2:]]
            nxt = [w for w in nxt if w != start or len(order) < 3]
            if not nxt or nxt[0] == start:
                break
            prev, v = v, nxt[0]
            if v in order:
                break
            order.append(v)
        if len(order) < 3:
            return None
        return X[[at[v] for v in order]]


def _cut_sections(cuts, cen, tan, axes):
    """Pure (t165 round 2): sections from cross-sections `cuts` (their station points `cen`, tangents `tan`) read along
    the given width `axes` (the loops' own, so the twist stays the loops'): width / depth the cut's extent along the
    axis / through it, its box middle, its outline (`cut_outline`). A cut choosing its own axis turned hair_base_08's
    sections up to 90 deg where the cuts began (2,213 strands over 60 deg). Returns (widths, depths, centres in the
    half box, outlines)."""
    np = _np()
    n = len(cuts)
    tan = np.asarray(tan, dtype=float)
    A = np.asarray(axes, dtype=float)
    A = A - tan * np.einsum("ij,ij->i", A, tan)[:, None]
    A /= np.maximum(np.linalg.norm(A, axis=1, keepdims=True), 1e-12)
    B = np.cross(tan, A)
    W, D, C = np.zeros(n), np.zeros(n), np.zeros((n, 2))
    sa, sb, ss = [], [], []
    cen = np.asarray(cen, dtype=float)
    for k, Q in enumerate(cuts):
        a, b = (Q - cen[k]) @ A[k], (Q - cen[k]) @ B[k]
        W[k], D[k] = float(np.ptp(a)), float(np.ptp(b))
        sa.append(a)
        sb.append(b)
        ss.append(np.full(len(a), k))
    hw, hd = _half_box(W, D)
    for k in range(n):
        C[k] = (0.5 * (sa[k].max() + sa[k].min()) / hw[k], 0.5 * (sb[k].max() + sb[k].min()) / hd[k])
    R = cut_outline(np.concatenate(sa), np.concatenate(sb), np.concatenate(ss), W, D, C)
    return W, D, C, R


def tip_keep(size, past):
    """The share of a card's last section its tip keeps: `size` the section's width (or depth), `past` how far the
    card runs on past it. The half-width falls at most `config.MEASURED_LOOP_TIP_SLOPE` per unit of length, never
    under `config.MEASURED_TIP_WIDTH_MIN` of the section (a pointed tip: the card's vertex)."""
    lo = config.MEASURED_TIP_WIDTH_MIN
    if size <= 1e-12:
        return lo
    return float(_np().clip(1.0 - 2.0 * config.MEASURED_LOOP_TIP_SLOPE * max(float(past), 0.0) / float(size), lo, 1.0))


def loop_record(points, rings: CardRings, stations: int, tip_at_start: bool = False,
                round_section: float = 0.15, smooth: float = config.MEASURED_LOOP_SMOOTH, faces=None):
    """Pure (numpy, t165): a measured record from a card's loops (`card_rings`). Each loop gives a section: its
    centre (`_ring_centre`), the width axis from its points' spread in a frame carried along the loops (as
    spine_build's bands: a loop rounder than `round_section` keeps the one before's), width / depth its points'
    extent along that axis / through it, the outline the polar radius of its hull about its box's middle
    (`cut_outline`, half box), that middle as the centre. The spine runs through the loops' centres and on to the
    card's points past the end loops: at the tip end (the last loop, or the first with `tip_at_start`) as far as its
    farthest point past the loop, width and depth what `tip_keep` leaves of the loop's, off the loop's axis toward the
    middle of the cap's far half (a pointed tip: the card's vertex) as much as the width narrows; at the root end
    to its cap's middle, with the first loop's section. `stations` stations then lie evenly along that path's arc (the
    HDA reads a spine by point index, the outline by arc: uneven stations put sections elsewhere), each section the two
    loops' either side interpolated (outline as R^2), the outline and centre smoothed over `smooth` stations.
    With the card's `faces` (round 2, the user's drawing of hair_back_08, 2026-12-09: "dựa theo các edge dọc lọn, thì
    đây mới là hình dáng của lọn"): the spine runs on to the card's vertex, and over the last `MEASURED_LOOP_CUT_SHARE` a
    section is the card's own cut by the station's plane (`CardCutter`: where its lengthwise edges are; one that has
    ended on the card's end drops out) when that cut lies near the station and is no wider than the loops there.
    Loops leaning along a slanted or fanned end read the slant as width; the cut reads the lock. Returns (points, tangents, axes, widths, depths,
    twists, u, outline, centre)."""
    np = _np()
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    if not isinstance(rings, CardRings):
        rings = CardRings(list(rings), np.zeros(0, int), np.zeros(0, int), "")
    loops = [P[np.asarray(r, dtype=int)] for r in rings.rings]
    n = len(loops)
    if n < 2:
        raise ValueError("a loop record needs two loops at least")
    cen = np.asarray([_ring_centre(Q) for Q in loops])
    d = np.diff(cen, axis=0)
    d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12)
    tan = np.vstack([d[:1], d[:-1] + d[1:], d[-1:]])
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)

    def transport(T):
        t0 = T[0]
        f = np.cross(t0, [0.0, 1.0, 0.0] if abs(t0[1]) < 0.9 else [1.0, 0.0, 0.0])
        f /= max(float(np.linalg.norm(f)), 1e-12)
        F1 = np.zeros_like(T)
        for j, t in enumerate(T):
            f = f - t * float(f @ t)
            ln = float(np.linalg.norm(f))
            f = f / ln if ln > 1e-12 else np.cross(t, [1.0, 0.0, 0.0]) / max(
                float(np.linalg.norm(np.cross(t, [1.0, 0.0, 0.0]))), 1e-12)
            F1[j] = f
        return F1, np.cross(T, F1)

    # per loop: the width axis (principal axis of its edges, length weighted) in the carried frame
    F1, F2 = transport(tan)
    TH = np.zeros(n)
    for k, Q in enumerate(loops):
        R_ = np.roll(Q, -1, axis=0)
        mid, w = 0.5 * (Q + R_) - cen[k], np.linalg.norm(R_ - Q, axis=1)
        x, y = mid @ F1[k], mid @ F2[k]
        sxx, syy, sxy = float((w * x * x).sum()), float((w * y * y).sum()), float((w * x * y).sum())
        th = 0.5 * math.atan2(2 * sxy, sxx - syy)
        aniso = math.sqrt((sxx - syy) ** 2 + 4 * sxy * sxy) / max(sxx + syy, 1e-20)
        if k > 0:
            if aniso < round_section:
                th = TH[k - 1]
            while th - TH[k - 1] > math.pi / 2:
                th -= math.pi
            while th - TH[k - 1] < -math.pi / 2:
                th += math.pi
        TH[k] = th
    A = np.cos(TH)[:, None] * F1 + np.sin(TH)[:, None] * F2
    B = np.cross(tan, A)
    W, D, Cb = np.zeros(n), np.zeros(n), np.zeros((n, 2))
    sa, sb, ss = [], [], []
    for k, Q in enumerate(loops):
        a, b = (Q - cen[k]) @ A[k], (Q - cen[k]) @ B[k]
        W[k], D[k] = float(np.ptp(a)), float(np.ptp(b))
        sa.append(a)
        sb.append(b)
        ss.append(np.full(len(a), k))
    hw, hd = _half_box(W, D)
    for k in range(n):
        Cb[k] = (0.5 * (sa[k].max() + sa[k].min()) / hw[k], 0.5 * (sb[k].max() + sb[k].min()) / hd[k])
    R = cut_outline(np.concatenate(sa), np.concatenate(sb), np.concatenate(ss), W, D, Cb)

    # the path's nodes: the root end's cap middle, the loops, the tip end's farthest point (the card's vertex)
    nodes_P, nodes_i, nodes_tip = list(cen), list(range(n)), [False] * n
    cutter = CardCutter(P, faces) if faces is not None else None
    step = float(np.linalg.norm(np.diff(cen, axis=0), axis=1).sum()) / max(int(stations) - 1, 1) if n > 1 else 0.0
    # how far each loop leans from square to the chain (deg); a cap node counts as 90 (no loop there)
    nodes_lean = [math.degrees(math.acos(min(1.0, abs(float(_newell(Q) @ tan[k]))))) for k, Q in enumerate(loops)]

    def end_point(cap, k, out):
        if cap is None or len(cap) == 0:
            return None
        V = P[np.asarray(cap, dtype=int)]
        e = (V - cen[k]) @ out
        return V, e

    for at_start in (True, False):
        k = 0 if at_start else n - 1
        out = -tan[0] if at_start else tan[-1]
        got = end_point(rings.cap0 if at_start else rings.cap1, k, out)
        if got is None:
            continue
        V, e = got
        if float(e.max()) <= 1e-9:
            continue
        tip = at_start == bool(tip_at_start)
        if tip and cutter is not None:
            # past the last loop the card's rails (its lengthwise edges) end one by one on its end edge: the path
            # runs through the middle of what is left of the card at planes every half station, its section the
            # rails still there, down to the last rail's end, the card's vertex (the user's drawing of hair_back_08,
            # 2026-12-09). On hair_back_08 / 11 every rail runs root to tip and they end over 9.5 / 4.8 cm
            em = float(e.max())
            m = max(2, int(math.ceil(em / max(0.5 * step, 1e-12))))
            cap_P, cap_tip = [], []
            prev = cen[k]
            for i in range(1, m):
                Q = cutter.cut(cen[k] + out * (em * i / m), out)
                if Q is None:
                    continue
                c = _ring_centre(Q)
                if float(np.linalg.norm(c - prev)) > max(float(W[k]), float(D[k])):
                    continue                                 # a piece of another turn of the card
                a = Q - c
                ax = A[k] - out * float(A[k] @ out)
                ax /= max(float(np.linalg.norm(ax)), 1e-12)
                bx = np.cross(out, ax)
                cw, cd = float(np.ptp(a @ ax)), float(np.ptp(a @ bx))
                cap_P.append(c)
                cap_tip.append((min(1.0, max(cw / max(float(W[k]), 1e-12), config.MEASURED_TIP_WIDTH_MIN)),
                                min(1.0, max(cd / max(float(D[k]), 1e-12), config.MEASURED_TIP_WIDTH_MIN))))
                prev = c
            cap_P.append(V[int(np.argmax(e))])
            cap_tip.append((config.MEASURED_TIP_WIDTH_MIN, config.MEASURED_TIP_WIDTH_MIN))
            if at_start:
                cap_P, cap_tip = cap_P[::-1], cap_tip[::-1]
                nodes_P[:0], nodes_i[:0], nodes_tip[:0] = cap_P, [0] * len(cap_P), cap_tip
                nodes_lean[:0] = [90.0] * len(cap_P)
            else:
                nodes_P += cap_P
                nodes_i += [n - 1] * len(cap_P)
                nodes_tip += cap_tip
                nodes_lean += [90.0] * len(cap_P)
            continue
        elif tip:
            # the tip lies as far as the cap reaches; its width tapers no steeper than MEASURED_LOOP_TIP_SLOPE; it
            # leaves the loop's axis for the middle of the cap's far half (a pointed cap: its vertex) by as much as
            # the width narrows: a blunt, lopsided cap pulled toward its far side bent hair_back_11 (822 strands
            # over 60 deg against 0 on the axis)
            em = float(e.max())
            keep_w = tip_keep(W[k], em)
            keep_d = tip_keep(D[k], em)
            far = V[e >= 0.5 * em]                      # the cap's far half: one vertex on a pointed tip
            off = far.mean(axis=0) - cen[k]
            side = (1.0 - keep_w) / (1.0 - config.MEASURED_TIP_WIDTH_MIN)
            q = cen[k] + out * em + (off - out * float(off @ out)) * side
            tip = (keep_w, keep_d)
        else:
            q = cen[k] + out * float(np.clip(e, 0.0, None).mean())
            tip = None
        if at_start:
            nodes_P.insert(0, q)
            nodes_i.insert(0, 0)
            nodes_tip.insert(0, tip)
            nodes_lean.insert(0, 90.0)
        else:
            nodes_P.append(q)
            nodes_i.append(n - 1)
            nodes_tip.append(tip)
            nodes_lean.append(90.0)
    NP = np.asarray(nodes_P)
    NW, ND = W[nodes_i].copy(), D[nodes_i].copy()
    for i, t in enumerate(nodes_tip):
        if t:
            NW[i] *= t[0]
            ND[i] *= t[1]
    NR, NC, NA = R[nodes_i], Cb[nodes_i], A[nodes_i]
    seg = np.linalg.norm(np.diff(NP, axis=0), axis=1)
    keep = np.r_[True, seg > 1e-12]
    NP, NW, ND, NR, NC, NA = NP[keep], NW[keep], ND[keep], NR[keep], NC[keep], NA[keep]
    NL = np.asarray(nodes_lean)[keep]
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(NP, axis=0), axis=1))])
    K = max(int(stations), 2)
    at = np.linspace(0.0, s[-1], K)
    j = np.clip(np.searchsorted(s, at, side="right") - 1, 0, len(s) - 2)
    f = np.clip((at - s[j]) / np.maximum(s[j + 1] - s[j], 1e-30), 0.0, 1.0)
    fc = f[:, None]
    SP = NP[j] * (1 - fc) + NP[j + 1] * fc
    SW = NW[j] * (1 - f) + NW[j + 1] * f
    SD = ND[j] * (1 - f) + ND[j + 1] * f
    SR = np.sqrt(NR[j] ** 2 * (1 - fc) + NR[j + 1] ** 2 * fc)
    SC = NC[j] * (1 - fc) + NC[j + 1] * fc
    a1 = NA[j + 1] * np.sign(np.einsum("ij,ij->i", NA[j], NA[j + 1]) + 1e-30)[:, None]
    SA = NA[j] * (1 - fc) + a1 * fc

    def tangents(SP):
        T = np.zeros_like(SP)
        for k in range(K):
            v = SP[min(k + 1, K - 1)] - SP[max(k - 1, 0)]
            ln = float(np.linalg.norm(v))
            T[k] = v / ln if ln > 0 else (T[k - 1] if k else tan[0])
        return T

    T = tangents(SP)
    if faces is not None and K > 2:
        # near the tip end each section is the card's cut by the station's plane where that cut is sane: near the
        # station and no wider than the loops there (a cut square to the spine is never wider than a loop leaning
        # along a slanted end). The spine stays the loops' (moving it to the cuts' centres folded hooked locks:
        # the Goat's hair_neck_17-21, 160+ deg)
        arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(SP, axis=0), axis=1))])
        uu = arc / max(float(arc[-1]), 1e-12)
        share = config.MEASURED_LOOP_CUT_SHARE
        zone = (uu <= share) if tip_at_start else (uu >= 1.0 - share)
        last = 0 if tip_at_start else K - 1
        lean = np.maximum(NL[j], NL[j + 1])                   # the loops either side of each station
        got, cuts = [], []
        for k in range(K):
            if not zone[k] or k == last or k in (0, K - 1) or lean[k] < config.MEASURED_LOOP_CUT_LEAN:
                continue
            Q = cutter.cut(SP[k], T[k])
            if Q is None:
                continue
            size = max(float(SW[k]), float(SD[k]))
            if float(np.linalg.norm(_ring_centre(Q) - SP[k])) > 0.75 * size:
                continue
            got.append(k)
            cuts.append(Q)
        if got:
            CW, CD, CC, CR = _cut_sections(cuts, SP[got], T[got], SA[got])
            for i, k in enumerate(got):
                if CW[i] > config.MEASURED_LOOP_CUT_WIDER * SW[k] or CD[i] > config.MEASURED_LOOP_CUT_WIDER * max(
                        float(SD[k]), 0.5 * float(SW[k])):
                    continue
                SW[k], SD[k], SC[k], SR[k] = CW[i], CD[i], CC[i], CR[i]
    SA = SA - T * np.einsum("ij,ij->i", SA, T)[:, None]
    SA /= np.maximum(np.linalg.norm(SA, axis=1, keepdims=True), 1e-12)
    G1, G2 = transport(T)
    ang = np.unwrap(np.arctan2(np.einsum("ij,ij->i", SA, G2), np.einsum("ij,ij->i", SA, G1)) * 2.0) / 2.0
    Tw = ang - ang[0]
    SR, SC = measured_smooth(SR, SC, smooth)
    SR = np.clip(SR, config.MEASURED_R_MIN, config.MEASURED_R_MAX)
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(SP, axis=0), axis=1))])
    u = arc / arc[-1] if arc[-1] > 0 else np.linspace(0.0, 1.0, K)
    return SP, T, SA, SW, SD, Tw, u, SR, SC


def card_rails(points, faces, rings: CardRings, grow):
    """Pure (numpy, t165 round 3): a clean card's RAILS, its lengthwise edges: one a point of the first loop, on
    through each next loop by the one edge joining it there, then past the last loop through the tip cap straight on
    (the neighbour sharing no face with the point it came from) while `grow` (a value per point growing from the root
    end to the tip, the HDA's `dist` along the mesh) grows and the run turns less than `MEASURED_RAIL_TURN` (a turn
    runs along the end edge). Each rail ends on the card's end edge. Returns
    (rails as point index lists, rings) or (None, why). The tip must be at the last loop's end."""
    np = _np()
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    g = np.asarray(grow, dtype=float).reshape(-1)
    turn = math.cos(math.radians(config.MEASURED_RAIL_TURN))
    if not isinstance(rings, CardRings) or rings.why or len(rings.rings) < 2:
        return None, "not a loop strip"
    adj = [set() for _ in range(len(P))]
    face_of = [set() for _ in range(len(P))]
    for fi, f in enumerate(faces):
        f = [int(v) for v in f]
        for i, v in enumerate(f):
            adj[v].add(f[i - 1])
            adj[v].add(f[(i + 1) % len(f)])
            face_of[v].add(fi)
    rl = [[int(p) for p in r] for r in rings.rings]
    rails = [[p] for p in rl[0]]
    for k in range(1, len(rl)):
        nxt = set(rl[k])
        for r in rails:
            c = adj[r[-1]] & nxt
            if len(c) != 1:
                return None, f"loop {k}: a rail meets it {len(c)} times"
            r.append(c.pop())
    for r in rails:
        q, p = r[-2], r[-1]
        for _ in range(len(P)):
            opts = [x for x in adj[p] if x != q and not (face_of[x] & face_of[q])]
            if len(opts) != 1 or g[opts[0]] <= g[p] + 1e-12:
                break
            a, b = P[p] - P[q], P[opts[0]] - P[p]
            if float(a @ b) < turn * float(np.linalg.norm(a) * np.linalg.norm(b)):
                break                                   # it turns along the end edge: the rail has ended
            q, p = p, opts[0]
            r.append(p)
    return rails, len(rl)


def rail_record(points, rails, n_rings: int, spine, axes, samples: int = config.MEASURED_RAIL_SAMPLES,
                cap: int = config.MEASURED_RAIL_CAP, most: int = config.MEASURED_RAILS_MAX, tangents=None):
    """Pure (numpy, t165 round 3): the rails (`card_rails`) as a record's `rails`: each rail at `samples` places (the
    loops evenly by loop index, then `cap` places along its own run past the last loop, by arc), each place as (u, a,
    b): u its nearest place on the spine (`spine` the K stations, u = station index / (K - 1), as the HDA reads a spine
    by point index), a / b its offset there along the width axis (`axes`, the stations' axes) and the depth axis
    (tangent x axis, `tangents` the record's own when given: the HDA's `lock_minor` is cross(tangentu, axis), and
    near a tube's pole the spine's steps can run the other way, which mirrored the depth there), scene units. The rails are cut into two chains at the width axis's two ends at 0.55 of the
    loops: the top chain (deeper side first by mean b) then the bottom one, each from the width axis's low end to its
    high end, sharing those two rails. Flat: [NT, NB, S, cap share] + (NT + NB) shares + (NT + NB) x S x 3 numbers; the
    cap share is the share of the places where the last loop sits; a rail's share is where it lies across the width
    there (0 the low end, 1 the high end, growing along its chain): a strand at s takes the rails at that share in each
    chain (by index the two chains' middles lay 2.5 cm apart on hair_back_08)."""
    np = _np()
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    SP = np.asarray(spine, dtype=float).reshape(-1, 3)
    SA = np.asarray(axes, dtype=float).reshape(-1, 3)
    K = len(SP)
    m = len(rails)
    if m > most:
        rails = [rails[i] for i in np.unique(np.linspace(0, m, most, endpoint=False).astype(int))]
        m = len(rails)
    S = max(int(samples), cap + 2)
    body = S - cap
    rows = np.zeros((m, S, 3))
    xk = np.linspace(0.0, n_rings - 1, body)
    for j, r in enumerate(rails):
        R = P[np.asarray(r, dtype=int)]
        for c in range(3):
            rows[j, :body, c] = np.interp(xk, np.arange(n_rings), R[:n_rings, c])
        tail = R[n_rings - 1:]
        arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(tail, axis=0), axis=1))])
        at = np.linspace(0.0, 1.0, cap + 1)[1:] * arc[-1]
        for c in range(3):
            rows[j, body:, c] = np.interp(at, arc, tail[:, c]) if arc[-1] > 0 else tail[-1, c]
    X = rows.reshape(-1, 3)
    A0, B0 = SP[:-1], SP[1:]
    E = B0 - A0
    ee = np.maximum(np.einsum("ij,ij->i", E, E), 1e-30)
    t = np.clip(np.einsum("nij,ij->ni", X[:, None, :] - A0[None], E) / ee[None], 0.0, 1.0)
    near = A0[None] + t[..., None] * E[None]
    dd = np.linalg.norm(near - X[:, None, :], axis=2)
    # each rail follows the spine: a place looks for its nearest segment only from a little behind the last one on
    # (`MEASURED_RAIL_TRACK` segments): the nearest of all jumped to another bend of a hooked lock (Goat hair_top_12:
    # u 0.71 -> 0.89 between two places), and strands between those places cut across
    dd = dd.reshape(m, S, -1)
    seg = np.zeros((m, S), dtype=int)
    back_n = config.MEASURED_RAIL_TRACK
    for j in range(m):
        prev = int(np.argmin(dd[j, 0]))
        seg[j, 0] = prev
        for k in range(1, S):
            lo = max(prev - back_n, 0)
            prev = lo + int(np.argmin(dd[j, k, lo:]))
            seg[j, k] = prev
    seg = seg.reshape(-1)
    tt = t[np.arange(len(X)), seg]
    c = near[np.arange(len(X)), seg]
    u = (seg + tt) / max(K - 1, 1)
    D = np.diff(SP, axis=0)
    D /= np.maximum(np.linalg.norm(D, axis=1, keepdims=True), 1e-12)
    T = np.vstack([D[:1], D[:-1] + D[1:], D[-1:]])
    if tangents is not None and len(tangents) == K:
        T = np.asarray(tangents, dtype=float).reshape(-1, 3)
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    a1 = SA[seg + 1] * np.sign(np.einsum("ij,ij->i", SA[seg], SA[seg + 1]) + 1e-30)[:, None]
    ax = SA[seg] * (1 - tt)[:, None] + a1 * tt[:, None]
    tg = T[seg] * (1 - tt)[:, None] + T[seg + 1] * tt[:, None]
    tg /= np.maximum(np.linalg.norm(tg, axis=1, keepdims=True), 1e-12)
    ax = ax - tg * np.einsum("ij,ij->i", ax, tg)[:, None]
    ax /= np.maximum(np.linalg.norm(ax, axis=1, keepdims=True), 1e-12)
    mn = np.cross(tg, ax)
    a = np.einsum("ij,ij->i", X - c, ax).reshape(m, S)
    b = np.einsum("ij,ij->i", X - c, mn).reshape(m, S)
    u = u.reshape(m, S)
    kb = int(round(0.55 * (body - 1)))
    ja, jb = int(np.argmin(a[:, kb])), int(np.argmax(a[:, kb]))
    one = [(ja + i) % m for i in range((jb - ja) % m + 1)]
    two = [(ja - i) % m for i in range((ja - jb) % m + 1)]
    if float(b[one].mean()) < float(b[two].mean()):
        one, two = two, one
    out = [float(len(one)), float(len(two)), float(S), (body - 1) / (S - 1)]
    lo, hi = float(a[ja, kb]), float(a[jb, kb])
    for ch in (one, two):
        sh = np.maximum.accumulate(np.clip((a[ch, kb] - lo) / max(hi - lo, 1e-12), 0.0, 1.0))
        sh[0], sh[-1] = 0.0, 1.0
        out.extend(sh.tolist())
    for j in one + two:
        out.extend(np.stack([u[j], a[j], b[j]], axis=1).reshape(-1).tolist())
    # the rails as the HDA puts them back (a place's spine point and frame by vertex-uniform u, `rail_at`): a nearest
    # place that jumps between two bends of the spine comes back elsewhere, and the strands bend there
    x = np.clip(u.reshape(-1), 0.0, 1.0) * (K - 1)
    i0 = np.minimum(np.floor(x).astype(int), K - 2)
    w = (x - i0)[:, None]
    cb = SP[i0] * (1 - w) + SP[i0 + 1] * w
    ab = SA[i0] * (1 - w) + SA[i0 + 1] * w
    ab /= np.maximum(np.linalg.norm(ab, axis=1, keepdims=True), 1e-12)
    tb = T[i0] * (1 - w) + T[i0 + 1] * w
    tb /= np.maximum(np.linalg.norm(tb, axis=1, keepdims=True), 1e-12)
    mb = np.cross(tb, ab)
    mb /= np.maximum(np.linalg.norm(mb, axis=1, keepdims=True), 1e-12)
    back = (cb + ab * a.reshape(-1, 1) + mb * b.reshape(-1, 1)).reshape(m, S, 3)
    if rail_turn(back[one], back[two], out[4:4 + len(one)], out[4 + len(one):4 + len(one) + len(two)],
                 out[3]) > config.MEASURED_RAIL_STRAND_TURN:
        return None                                     # strands on these rails would bend: the spine's path instead
    return out


def rail_turn(top, bot, top_share, bot_share, cap_share, across: int = 9, deep: int = 5, n: int = 41,
              top_u=None, joins=(0.0, 0.25, 0.5)) -> float:
    """Pure (numpy, t165 round 3): the largest turn, in degrees, of a strand laid on the rails as the HDA's
    `rail_place` lays it (`top` / `bot` the chains' rails at rest, (rails, S, 3); their shares across the width; the
    cap share), over `across` x `deep` strands each re-spaced to `n` points by its own length as `strand_smooth` does;
    with `top_u` (the top chain's u per place) also strands joining the lock at each u of `joins`, from where their
    top rail reaches it (`rail_x0`): a strand joining halfway starts mid-rail, where a hooked lock's rails turn.
    A card whose rails cross or stop at different places past the last loop (the Goat's tubes with a flat end face)
    gives strands with corners: such a card keeps the spine's path."""
    np = _np()
    top, bot = np.asarray(top, float), np.asarray(bot, float)
    S = top.shape[1]
    xs = np.linspace(0.0, S - 1, (S - 1) * 4 + 1)

    def chain(R, sh, f):
        sh = np.asarray(sh, float)
        i = int(np.clip(np.searchsorted(sh, f, side="right") - 1, 0, len(sh) - 2))
        w = float(np.clip((f - sh[i]) / max(sh[i + 1] - sh[i], 1e-9), 0.0, 1.0))
        return R[i] * (1 - w) + R[i + 1] * w

    def at(line, x):
        return np.stack([np.interp(x, np.arange(S), line[:, c]) for c in range(3)], axis=1)

    e0 = cap_share * (S - 1)
    g = np.clip((xs - e0) / max(S - 1 - e0, 1e-9), 0.0, 1.0)
    g = g * g * (3 - 2 * g)
    worst = 0.0
    tsh = np.asarray(top_share, float)
    for f in np.linspace(0.0, 1.0, across):
        T, B = at(chain(top, top_share, f), xs), at(chain(bot, bot_share, f), xs)
        starts = [0.0]
        if top_u is not None:
            jr = int(round(float(np.interp(f, tsh, np.arange(len(tsh))))))
            ur = np.maximum.accumulate(np.asarray(top_u, float)[jr])
            starts = sorted({float(np.interp(u0, ur, np.arange(S))) if u0 > ur[0] else 0.0 for u0 in joins})
        for k0, x0 in [(k0, x0) for k0 in np.linspace(0.0, 1.0, deep) for x0 in starts]:
            keep = xs >= x0 - 1e-9
            if keep.sum() < 2:
                continue
            k = k0 + ((1.0 if k0 >= 0.5 else 0.0) - k0) * g
            F = (B * (1 - k)[:, None] + T * k[:, None])[keep]
            arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(F, axis=0), axis=1))])
            if arc[-1] <= 0:
                continue
            want = np.linspace(0.0, arc[-1], n)
            Q = np.stack([np.interp(want, arc, F[:, c]) for c in range(3)], axis=1)
            v = np.diff(Q, axis=0)
            L = np.linalg.norm(v, axis=1)
            v = v[L > 1e-12] / L[L > 1e-12, None]
            if len(v) > 1:
                cos = np.clip(np.einsum("ij,ij->i", v[1:], v[:-1]), -1.0, 1.0)
                worst = max(worst, float(np.degrees(np.arccos(cos.min()))))
    return worst
