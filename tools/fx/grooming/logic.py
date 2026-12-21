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
    grow_cm2: float = 0.0       # the skin `auto_strands` is counted on: its root oval's when held to it, else region_area_cm2
    held: bool = False          # it asks more strands than the cook grows (limits.held_factors); `strands` is the held count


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
    note: str = ""      # a word the panel adds to its line (W8 F1: "took v001's bone names from its publish")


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


class Adjacency:
    """The scalp's prims that touch (share a point), as CSR arrays over the prims in order, and each link's length
    (the straight distance between the two prims' centres): the skin a lock's extra growth walks over (the user's pick
    root area's growth stays connected, measured along the skin, 2026-12-06)."""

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


# ---- Root area (v0.4, docs/plans/grooming_territory.md; the user's picks, 2026-12-08) ----
# A lock's root area is its root oval plus its Spread (cm on the panel, scene units here) walked along the skin; a mesh
# lying over the skin gives no root area ("thường đó là do artist kéo mesh nhanh ko căn hết đc"). Where root areas
# overlap the locks Share by default (each grows there at its full density); an Exclusive lock has the
# overlap alone. Skin no lock reaches is bare. No older split is kept (the old-scene bake went, 2026-12-10): a scene
# opened with an older rule is split again by this one. Panel names: Root spread, Exclusive, Color by Root area.


def root_area_spread_cm(value: float) -> float:
    """A lock's `root_spread_cm` setting as `root_area_reach` reads it (in cm), never below 0."""
    return max(0.0, float(value))


def overlap_values(settings: dict) -> tuple[float, float, float]:
    """(Strength, Edge, Stack) of a lock's resolved settings, clamped to their ranges (the overlap sliders, the user's
    pick of mockup B, 2026-12-09)."""
    st = float(settings.get("overlap_strength", 1.0))
    ed = float(settings.get("overlap_edge", 0.0))
    sk = float(settings.get("overlap_stack", 1.0))
    return (min(config.OVERLAP_STRENGTH_MAX, max(0.0, st)), min(1.0, max(0.0, ed)), min(1.0, max(0.0, sk)))


def keeps_roots_out(strength: float, edge: float, stack: float) -> bool:
    """The root leak guard (`take_keep`, `oval_take`: the other locks of its group root outside its oval) is on for the
    Split and Win presets (the user, via lead 105, 2026-12-11): Stack 0 with Edge 1 (Split) or Strength over 1 (Win,
    whose Edge stays 0)."""
    return stack <= 0.0 and (edge >= 1.0 or strength > 1.0)


def overlap_preset(strength: float, edge: float, stack: float) -> str:
    """The preset these values are (`config.OVERLAP_PRESETS`), "custom" when none. Add is any Stack 1."""
    if stack >= 1.0:
        return "add"
    for name, vals in config.OVERLAP_PRESETS.items():
        if name != "add" and all(abs(v - x) <= 1e-6 for v, x in zip(vals, (strength, edge, stack))):
            return name
    return "custom"


def overlap_shares(claims, edges, stacks) -> list[float]:
    """Each owner's share of its density on one prim (1 = full density), the overlap rule (the user's OK via lead 105,
    2026-12-11): claim c = Strength x mask / d (d the prim's distance in the owner's root oval, `oval_distance`);
    sharpness p = the largest 1 / (1 - Edge) of the owners (Edge 1: the strongest claim takes it all); q = c^p;
    f_k = q_k / (q_k + sum over j != k of (1 - Stack_k x Stack_j) q_j). Two Stack 1 locks add (each its full
    density); Stack 0 locks share the overlap by claim."""
    n = len(claims)
    pmax = 1.0
    for e in edges:
        pmax = max(pmax, 1.0 / max(1.0 - float(e), 1e-6))
    logs = [math.log(c) if c > 0.0 else -math.inf for c in claims]
    top = max(logs)
    if top == -math.inf:
        q = [1.0] * n
    else:
        q = [math.exp(pmax * (lg - top)) if lg > -math.inf else 0.0 for lg in logs]
    out = []
    for k in range(n):
        den = q[k] + sum((1.0 - stacks[k] * stacks[j]) * q[j] for j in range(n) if j != k)
        out.append(q[k] / den if den > 0.0 else 1.0)
    return out


def root_area_reach(scalp_points, point_groups, roots, radii, groups_of, spread, adjacency=None, only=None) -> dict:
    """Per lock (of `only`, else every lock of `roots`), the prims it reaches, a sorted int array: the prims of its
    group inside its root oval (`oval_distance` <= 1; an oval on no prim: the group's prim nearest its root), and those
    within `spread[lock]` of them walked over `adjacency` through prims of its group. Spread 0 (or no adjacency): the
    oval only."""
    import heapq
    import numpy as np
    P = _as_points(np, scalp_points)
    grp = _as_groups(np, point_groups)
    out: dict[int, object] = {}
    rows_of: dict = {}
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
        cut = max(0.0, float(spread.get(lid, 0.0) or 0.0))
        if adjacency is None or cut <= 0.0:
            out[lid] = np.sort(seeds).astype(np.int64)
            continue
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


def root_area_reach_lists(reach: dict, n: int) -> list[list[int]]:
    """Per prim, the locks reaching it (sorted ids): what the split stores so the next edit re-decides only the skin of
    the locks that changed (`root_area_update`), without any earlier split kept in memory."""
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


def root_area_owners(scalp_points, point_groups, roots, radii, groups_of, reach, overlap=None, strength=None, mask=None,
                     rows=None, with_divs=False):
    """(owners, weights) per prim (of `rows`, else every prim) by the Root area rule over `reach` (`root_area_reach`,
    or {lock: prims} for at least those rows):
      1. a lock grows where it reaches and either the prim is inside its root oval (whatever its mask) or its effective
         strength e = Strength x mask there is above 0 (`strength` per lock, default 1; `mask` per lock, a factor per
         prim of the whole scalp, default 1; inside its own oval e is its Strength);
      2. the owners share it by the overlap rule (`overlap_shares`; `overlap` per lock (Edge, Stack), default (0, 1)
         = Add): Stack 1 locks add, each keeping its full density (the default, as Share did); Stack 0 locks share
         by claim e / d, sharpened by Edge. An owner whose share is under `config.OVERLAP_MIN_SHARE` is dropped.
    Owners are sorted by distance to their root (straight), a tie by id. `weights`: per prim each owner's e, [] where
    they are all equal. With `with_divs` a third list, per prim what each owner's density is divided by there (1 / its
    share; 1 for an owner that adds), [] where there is one owner.
    Per lock at once (`_oval_distance_rows`, `_dist_rows`: Python's float steps), then per prim only the pairs that
    grow."""
    import numpy as np
    P = _as_points(np, scalp_points)
    n = len(P)
    rows = np.arange(n, dtype=np.int64) if rows is None else np.asarray(rows, dtype=np.int64).reshape(-1)
    m = len(rows)
    pos = np.full(n, -1, dtype=np.int64)
    pos[rows] = np.arange(m)
    ov = {int(i): (min(1.0, max(0.0, float(v[0]))), min(1.0, max(0.0, float(v[1]))))
          for i, v in (overlap or {}).items()}
    strength = strength or {}
    mask = mask or {}
    grp = _as_groups(np, point_groups)
    ks, ls, ds, es, rds = [], [], [], [], []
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
    if not ks:
        empty = [[] for _ in range(m)], [[] for _ in range(m)]
        return (*empty, [[] for _ in range(m)]) if with_divs else empty
    k = np.concatenate(ks)
    lk = np.concatenate(ls)
    d = np.concatenate(ds)
    e = np.concatenate(es)
    rd = np.concatenate(rds)
    keep = np.ones(len(k), dtype=bool)
    sel = np.nonzero(keep)[0]
    o = sel[np.lexsort((lk[sel], rd[sel], k[sel]))]
    kk, ll, ee, dd = k[o], lk[o].tolist(), e[o].tolist(), d[o].tolist()
    cuts = np.searchsorted(kk, np.arange(m + 1)).tolist()
    owners: list[list[int]] = []
    weights: list[list[float]] = []
    divs: list[list[float]] = []
    for j in range(m):
        a, b = cuts[j], cuts[j + 1]
        own, ws = ll[a:b], ee[a:b]
        dv = [1.0] * len(own)                      # Add (Stack 1): each owner keeps its full density
        if len(own) > 1 and any(ov.get(x, (0.0, 1.0))[1] < 1.0 for x in own):
            eds = [ov.get(x, (0.0, 1.0))[0] for x in own]
            sks = [ov.get(x, (0.0, 1.0))[1] for x in own]
            f = overlap_shares([w / max(dd[a + i], 1e-6) for i, w in enumerate(ws)], eds, sks)
            kept = [i for i in range(len(own)) if f[i] >= config.OVERLAP_MIN_SHARE]
            own, ws = [own[i] for i in kept], [ws[i] for i in kept]
            dv = [1.0 / f[i] for i in kept]
        owners.append(own)
        weights.append(ws if len(ws) > 1 and any(w != ws[0] for w in ws) else [])
        if with_divs:
            divs.append(dv if len(own) > 1 else [])
    return (owners, weights, divs) if with_divs else (owners, weights)


def root_area_update(scalp_points, point_groups, roots, radii, groups_of, spread, adjacency, old_lists, changed,
                     overlap=None, strength=None, mask=None, with_weights=False, oval_only=None,
                     with_divs=False, before=None):
    """A local split after `changed` locks moved (root, oval, group, Spread, Take / Strength, mask) or came or went:
    their reach is walked again, every other lock's is read from `old_lists` (`root_area_reach_lists` of the last split,
    stored with it), and only the prims a changed lock reached before or reaches now are decided again. Returns (prims,
    their owners, their reach lists), and their weights after them with `with_weights`; the rest of the split stays as
    it is, which is what a full split gives (a lock's reach depends only on its own root, oval, group and Spread).
    `oval_only`: {lock: its oval before} for changed Share locks whose root, group, Spread, Strength and mask are as
    they were (Width, Depth, tilt, a handle that leaves the root): where the lock reaches before and after and lies
    outside both ovals nothing about it changed, so only the prims where its reach or its oval's inside changed are
    decided again.
    `before`: {lock: (root, oval, take, strength) before} for changed locks whose group and mask are as they were (any
    other input may have changed: a root moved, Take / Share, Strength, Spread). A prim's owners depend on the locks that
    GROW there (`root_area_owners` rule 1) and nothing else, so only the prims where such a lock grew before or grows
    now, or where its reach changed, are decided again; the rest is what a full split gives, bit for bit.
    `with_divs`: as `root_area_owners`; with both flags the divisors come last."""
    import numpy as np
    ch = {int(i) for i in changed}
    # a lock's oval moves its claim (e / d) wherever it grows: with any Stack 0 lock about, shares outside the ovals
    # change too, so the oval-only shortcut holds only while every lock adds
    compete = any(float(v[1]) < 1.0 for v in (overlap or {}).values())
    oval_only = {int(k): v for k, v in (oval_only or {}).items()
                 if int(k) in ch and int(k) in roots and not compete}
    new = root_area_reach(scalp_points, point_groups, roots, radii, groups_of, spread, adjacency,
                          only=[i for i in ch if i in roots])
    before = {int(k): v for k, v in (before or {}).items()
              if int(k) in ch and int(k) in roots and int(k) not in oval_only}
    full_ch = ch - set(oval_only) - set(before)
    cand = set()
    old_of: dict[int, set] = {lid: set() for lid in (*oval_only, *before)}
    for i, ls in enumerate(old_lists):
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
                # where it grows, as root_area_owners rule 1 reads it (inside its oval, or Strength x mask above 0)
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
    got = root_area_owners(scalp_points, point_groups, roots, radii, groups_of, reach_a, overlap, strength, mask,
                           rows=idx, with_divs=with_divs)
    owners, w = got[0], got[1]
    out = (idx, owners, lists) + ((w,) if with_weights else ()) + ((got[2],) if with_divs else ())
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


def newest_version(existing: Sequence[str]) -> str:
    """The newest vNNN among `existing` ("" when none): the panel's "Last published v003"."""
    taken = [int(m.group(1)) for v in existing if (m := _VERSION_RE.match(v.strip()))]
    return _fmt_version(max(taken)) if taken else ""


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


def publish_rig_paths(usd: str, asset: str) -> tuple[str, str]:
    """v0.4 W4: (rig USD, rig FBX) Publish writes beside the groom USD `usd`."""
    folder = usd.replace("\\", "/").rsplit("/", 1)[0]
    return (f"{folder}/{config.PUBLISH_RIG_USD_TEMPLATE.format(asset=asset)}",
            f"{folder}/{config.PUBLISH_RIG_FBX_TEMPLATE.format(asset=asset)}")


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


def whorl_color(whorl_id: int | None) -> tuple[float, float, float]:
    """Color by Whorl: a whorl's colour (saturated, hues spread like the locks'), grey for an untagged lock."""
    import colorsys

    if whorl_id is None:
        return config.NO_WHORL_COLOR
    hue = (0.11 + whorl_id * 0.618033988749895) % 1.0
    return tuple(round(c, 4) for c in colorsys.hsv_to_rgb(hue, 0.75, 0.95))  # type: ignore[return-value]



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


# t152 (the user's pick C, 2026-12-08): a new drawn lock grows as the lock beside it does, whatever All locks says.
# What decides a root area is Exclusive (`exclusive`) and Root spread (`root_spread_cm`).
NEIGHBOUR_SETTINGS: tuple[str, ...] = ("overlap_strength", "overlap_edge", "overlap_stack", "root_spread_cm")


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
    return {k: float(neighbour[k]) for k in NEIGHBOUR_SETTINGS if k in neighbour and own.get(k) != neighbour[k]}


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


def follow_tip(values) -> list[float]:
    """A measured lock's multipliers: the last handle has none of its own (it sets the tip, t225), it follows the
    handle before it."""
    out = [float(v) for v in (values if values is not None else ())]
    if len(out) > 1:
        out[-1] = out[-2]
    return clean_sections(out)


def clean_tip(value) -> float | None:
    """A stored tip share: None (the card's own tip) or a finite number within config.TIP_RANGE (clamped). Anything else
    is None."""
    if value is None or isinstance(value, (bool, str, bytes)):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    lo, hi = config.TIP_RANGE
    return min(max(v, lo), hi) if math.isfinite(v) else None


def tip_station(widths) -> int:
    """The station the tip's share is measured against: the widest past config.TIP_BODY_FROM of the spine."""
    W = _np().asarray(widths, dtype=float).reshape(-1)
    n = len(W)
    i0 = int(math.floor(config.TIP_BODY_FROM * (n - 1) + 0.5))
    return i0 + int(W[i0:].argmax()) if n else 0


def tip_own(widths) -> float:
    """The card's own tip as a share of the lock's width (or depth) before it: what the last handle shows while the
    artist never set it."""
    W = _np().asarray(widths, dtype=float).reshape(-1)
    if len(W) < 3:
        return 1.0
    ref = float(W[tip_station(W)])
    return float(W[-1]) / ref if ref > 1e-9 else 0.0


def tip_gain(widths, share):
    """(q, station): what the tip's `share` adds at each station, as a share of the section at `station` (an offset there
    x q is added to the offset here). The card's own taper is mapped, not bent: with r its width between the tip's (0)
    and the station's (1), the new width is share x ref at the tip and eases to the card's own by the same r, so it can
    neither pinch nor bulge. All 0: None, or a point asked of a card that is one. The rule of VEX tip_profile."""
    np = _np()
    W = np.asarray(widths, dtype=float).reshape(-1)
    n = len(W)
    q = np.zeros(n)
    ip = tip_station(W)
    if share is None or share < 0 or n < 3 or W[ip] <= 1e-9:
        return q, ip
    own = float(W[-1] / W[ip])
    if own <= config.TIP_POINT and share <= own:
        return q, ip
    flat = own > config.TIP_FLAT
    if flat:
        ip = int(math.floor(config.TIP_BODY_FROM * (n - 1) + 0.5))
        own = float(W[-1] / W[ip]) if W[ip] > 1e-9 else 1.0
    for i in range(ip + 1, n):
        if flat:
            x = (i - ip) / (n - 1 - ip)
            ease = x * x * (3 - 2 * x)
        else:
            ease = 1.0 - min(max((W[i] - W[-1]) / (W[ip] - W[-1]), 0.0), 1.0)
        q[i] = (float(share) - own) * ease
    return q, ip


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


def carried_angle(angle, tells, arc, size, shear: float = config.MEASURED_AXIS_SHEAR):
    """Pure (numpy): the width axis's angle (radians, no sign: mod pi) along a lock without steps. `tells`: the sections
    whose own angle says something; the others (near round) take the angle between their neighbours' by `arc`, past
    the ends the nearest one's. Then the turn is spread where it is faster than the section can take: `shear` is the most the edge
    of a section (`size`, its spread about the centre) may run sideways per unit of length. The mean of the two envelopes of that slope: no faster anywhere, and an angle that never was
    faster stays as it is. The axis is only the frame the width, depth, outline and rails are read in, so a turned
    frame still holds the card's shape."""
    np = _np()
    th = np.asarray(angle, dtype=float).copy()
    s = np.asarray(arc, dtype=float)
    ok = np.asarray(tells, dtype=bool)
    if len(th) < 2:
        return th
    if not ok.any():
        ok = np.ones(len(th), dtype=bool)
    i = np.flatnonzero(ok)
    th = np.interp(s, s[i], np.unwrap(2.0 * th[i]) / 2.0)
    rate = shear / np.maximum(np.asarray(size, dtype=float), 1e-12)
    far = np.r_[0.0, np.cumsum(0.5 * (rate[1:] + rate[:-1]) * np.diff(s))]
    reach = np.abs(far[:, None] - far[None, :])
    return 0.5 * ((th[None, :] - reach).max(axis=1) + (th[None, :] + reach).min(axis=1))


def chain_tangents(centres, reach: float):
    """Pure (numpy): the direction of a chain of loop centres at each one: the mean of the directions to a neighbour
    on either side, the nearest one `reach` or more away (else the end one, which counts by its share of `reach`).
    Evenly spaced loops use the next one either side. Loops modelled on top of each other at a card's root cap (Helen's
    hair_back, 0.01-0.04 cm apart) have centres whose steps point anywhere, 118 deg off the lock at worst: read across
    that direction the 2.1 cm wide root loop of hair_back_17 came out 0.26 cm wide with its axis 77 deg off."""
    np = _np()
    C = np.asarray(centres, dtype=float)
    n = len(C)
    T = np.zeros_like(C)
    for k in range(n):
        for way in (-1, 1):
            j, end = k + way, 0 if way < 0 else n - 1
            if not 0 <= j < n:
                continue
            while j != end and float(np.linalg.norm(C[j] - C[k])) < reach:
                j += way
            v = (C[j] - C[k]) * way
            T[k] += v / max(float(np.linalg.norm(v)), reach, 1e-12)
        T[k] /= max(float(np.linalg.norm(T[k])), 1e-12)
    return T


def loop_record(points, rings: CardRings, stations: int, tip_at_start: bool = False,
                round_section: float = 0.15, smooth: float = config.MEASURED_LOOP_SMOOTH, faces=None,
                cut_tip: bool = True, slant_from: int | None = None):
    """Pure (numpy, t165): a measured record from a card's loops (`card_rings`). Each loop gives a section: its
    centre (`_ring_centre`), the width axis from its points' spread in a frame carried along the loops (a loop
    rounder than `round_section` turns evenly between its neighbours, no turn is a step: `carried_angle`), width / depth its
    points' extent along that axis / through it, the outline the polar radius of its hull about its box's middle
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
    Loops leaning along a slanted or fanned end read the slant as width; the cut reads the lock. `cut_tip` False (t218,
    a card without rails): the cut sections only, the tip as without `faces` (round 1's path: round 2's cut tip bent
    the Goat's tubes); without them Helen's hair_back_20 / back_04 read 11.4 cm wide at 0.86 where the card is ~5.
    `slant_from` (t248, `slant_rings`): the rings from that one on lean into the card's slanted end edge on purpose and
    the last one is it: their sections stay the rings' own across the spine, where a station's plane meets only the
    side of the card that has not ended yet.
    Returns (points, tangents, axes, widths, depths, twists, u, outline, centre)."""
    np = _np()
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    if not isinstance(rings, CardRings):
        rings = CardRings(list(rings), np.zeros(0, int), np.zeros(0, int), "")
    loops = [P[np.asarray(r, dtype=int)] for r in rings.rings]
    n = len(loops)
    if n < 2:
        raise ValueError("a loop record needs two loops at least")
    cen = np.asarray([_ring_centre(Q) for Q in loops])
    gone = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(cen, axis=0), axis=1))]
    tan = chain_tangents(cen, config.MEASURED_CHAIN_REACH * float(gone[-1]) / max(int(stations) - 1, 1))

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
    TH, size, tells = np.zeros(n), np.zeros(n), np.ones(n, dtype=bool)
    for k, Q in enumerate(loops):
        R_ = np.roll(Q, -1, axis=0)
        mid, w = 0.5 * (Q + R_) - cen[k], np.linalg.norm(R_ - Q, axis=1)
        x, y = mid @ F1[k], mid @ F2[k]
        sxx, syy, sxy = float((w * x * x).sum()), float((w * y * y).sum()), float((w * x * y).sum())
        TH[k] = 0.5 * math.atan2(2 * sxy, sxx - syy)
        size[k] = math.sqrt((sxx + syy) / max(float(w.sum()), 1e-20))
        aniso = math.sqrt((sxx - syy) ** 2 + 4 * sxy * sxy) / max(sxx + syy, 1e-20)
        tells[k] = aniso >= round_section
    TH = carried_angle(TH, tells, gone, size)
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
    if slant_from is not None:
        nodes_lean[slant_from:] = [0.0] * (n - slant_from)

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
        if tip and cutter is not None and cut_tip:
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
            if not cut_tip:
                # round 1's tip keeps `tip_keep` of the LOOP's width, which the cuts before it may have narrowed far
                # below: the section widened again at the tip and every strand bent there (t218: hair_back_04 cut
                # to 2.8 cm at 0.98, tip 5.9; 162 strands over 60 deg). The tip goes on from the nearest cut
                n = got[0] if tip_at_start else got[-1]
                if SW[n] < SW[last]:
                    SW[last], SD[last] = SW[n], min(float(SD[last]), float(SD[n]))
                    SC[last], SR[last] = SC[n], SR[n]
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
                cap: int = config.MEASURED_RAIL_CAP, most: int = config.MEASURED_RAILS_MAX, tangents=None,
                run_on: bool = False):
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
    chain (by index the two chains' middles lay 2.5 cm apart on hair_back_08). `run_on` (t248, a card that ends on a
    slant: its spine ends in the middle of the end edge): a place past the spine's end has u over 1, on the last
    segment run on straight, as the HDA reads it, and the cap share is 1 (no cap: the rails turn into the end edge evenly)."""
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
    top = np.ones(K - 1)
    if run_on:
        top[-1] = np.inf
    t = np.clip(np.einsum("nij,ij->ni", X[:, None, :] - A0[None], E) / ee[None], 0.0, top[None])
    near = A0[None] + t[..., None] * E[None]
    tf = np.minimum(t, 1.0)                                      # the frame past the end is the end's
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
    c = near[np.arange(len(X)), seg]
    u = (seg + t[np.arange(len(X)), seg]) / max(K - 1, 1)
    tt = tf[np.arange(len(X)), seg]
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
    # run_on: no cap. Past the cap share the HDA draws the strands inside onto the two sides and smooths their path: here
    # both start at the card's bend, left the lock hollow (Goat hair_neck_19) and cut the bend's corner off
    out = [float(len(one)), float(len(two)), float(S), 1.0 if run_on else (body - 1) / (S - 1)]
    lo, hi = float(a[ja, kb]), float(a[jb, kb])
    for ch in (one, two):
        sh = np.maximum.accumulate(np.clip((a[ch, kb] - lo) / max(hi - lo, 1e-12), 0.0, 1.0))
        sh[0], sh[-1] = 0.0, 1.0
        out.extend(sh.tolist())
    for j in one + two:
        out.extend(np.stack([u[j], a[j], b[j]], axis=1).reshape(-1).tolist())
    # the rails as the HDA puts them back (a place's spine point and frame by vertex-uniform u, `rail_at`): a nearest
    # place that jumps between two bends of the spine comes back elsewhere, and the strands bend there
    x = np.clip(u.reshape(-1), 0.0, np.inf if run_on else 1.0) * (K - 1)
    i0 = np.minimum(np.floor(x).astype(int), K - 2)
    w = (x - i0)[:, None]
    cb = SP[i0] * (1 - w) + SP[i0 + 1] * w
    w = np.minimum(w, 1.0)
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
    if run_on and _rail_turn_between(out, SP, SA, T) > config.MEASURED_RAIL_STRAND_TURN:
        return None                                     # ... between the places (a tube curled tighter than it is thick)
    return out


def _rail_turn_between(rails, spine, axes, tangents, sub: int = 4, across: int = 25) -> float:
    """Pure (numpy, t248): `rail_turn` of a rails record read as the HDA reads it: each strand between the rails at its
    offset across the width in the middle (`rail_choose`), and `sub` steps between two places, where u and the offsets run
    evenly while the frame turns (`rail_at`). On a tube curled tighter than it is thick a rail's u runs back there and
    the strands swing over: 150 deg on the Goat's hair_neck_19, where its places alone read 41."""
    np = _np()
    nt, nb, S = (int(v) for v in rails[:3])
    Q = np.asarray(rails[4 + nt + nb:], dtype=float).reshape(nt + nb, S, 3)
    xs, at = np.linspace(0, S - 1, (S - 1) * sub + 1), np.arange(S)
    f = np.asarray([[np.interp(xs, at, q[:, c]) for c in range(3)] for q in Q]).transpose(0, 2, 1).reshape(-1, 3)
    SP, SA, T = (np.asarray(v, dtype=float).reshape(-1, 3) for v in (spine, axes, tangents))
    SM = np.cross(T, SA)
    x = f[:, 0] * (len(SP) - 1)
    i = np.clip(np.floor(x).astype(int), 0, len(SP) - 2)
    w = (x - i)[:, None]
    c = SP[i] * (1 - w) + SP[i + 1] * w
    w = np.clip(w, 0.0, 1.0)
    a, m = (v[i] * (1 - w) + v[i + 1] * w for v in (SA, SM))
    a, m = (v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12) for v in (a, m))
    R = (c + a * f[:, 1:2] + m * f[:, 2:]).reshape(nt + nb, len(xs), 3)
    xr = 0.5 * float(rails[3]) * (S - 1)
    mid = np.asarray([np.interp(xr, at, q[:, 1]) for q in Q])
    lo, hi = float(mid.min()), float(mid.max())
    shares = []
    for v in (mid[:nt], mid[nt:]):
        sh = np.maximum.accumulate(np.clip((v - lo) / max(hi - lo, 1e-12), 0.0, 1.0))
        sh[0], sh[-1] = 0.0, 1.0
        shares.append(sh)
    return rail_turn(R[:nt], R[nt:], *shares, float(rails[3]), across=across)


def _end_lines(P, rails, out, step: float):
    """Pure (numpy, t245): the rails (point index lists) of a card that ends on a slant as lines that end where the lock
    does along them: one that bends round the end edge onto the end face at its farthest, the few of the narrow edge that
    run along the end edge to the point at the corner. `out` the lock's way near its end, `step` a station's length.
    Returns (lines, arcs, ends, each end along `out`, the card's own point), None when they end within
    `MEASURED_TIP_SLANT` steps of each other."""
    np = _np()
    lines = [P[np.asarray(r, dtype=int)] for r in rails]
    arcs = [np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))] for Q in lines]
    # a rail that bends round the end edge onto the end face ends where it was farthest along its own way
    for j, (Q, s) in enumerate(zip(lines, arcs)):
        a, b = (np.array([np.interp(s[-1] - r * step, s, Q[:, c]) for c in range(3)]) for r in (2.0, 1.0))
        late = np.flatnonzero(s >= s[-1] - step)
        k = int(late[np.argmax(Q[late] @ (b - a))]) + 1
        lines[j], arcs[j] = Q[:k], s[:k]
    ends = np.asarray([Q[-1] for Q in lines])
    far = ends @ out
    if float(np.ptp(far)) < config.MEASURED_TIP_SLANT * step:
        return None
    point = ends[int(np.argmax(far))]
    # the few rails of the card's narrow edge turn at the corner the slant starts from and run on along the end face, between
    # the two sheets, to the point: they end at the corner, or the last ring goes straight from it to the point, across
    # the hollow of the end edge (Helen hair_back_02: 2 cm off the card)
    m = len(lines)
    gap = np.linalg.norm(np.roll(ends, -1, axis=0) - ends, axis=1)
    by = np.argsort(gap)
    if gap[by[-2]] > max(config.MEASURED_TIP_SLANT * step, 2.0 * gap[by[-3]]):       # two leaps apart from every other step
        a, b = sorted(int(j) for j in by[-2:])
        if 2 * (b - a) > m:
            a, b = b, a + m
        for j in range(a + 1, b + 1):
            w = (j - a) / (b + 1 - a)
            corner = ends[a] * (1 - w) + ends[(b + 1) % m] * w
            Q = lines[j % m]
            e = np.diff(Q, axis=0)
            t = np.clip(np.einsum("ij,ij->i", corner - Q[:-1], e) / np.maximum((e * e).sum(1), 1e-30), 0, 1)
            X = Q[:-1] + t[:, None] * e
            k = int(np.argmin(np.linalg.norm(X - corner, axis=1)))
            lines[j % m] = np.vstack([Q[:k + 1], X[k]])
            arcs[j % m] = np.r_[arcs[j % m][:k + 1], arcs[j % m][k] + float(np.linalg.norm(X[k] - Q[k]))]
        ends = np.asarray([Q[-1] for Q in lines])
        far = ends @ out
    return lines, arcs, ends, far, point


def slant_rings(points, rails, rings: CardRings, spine, tangents):
    """Pure (numpy, t248, the user on hair_back_08: "sai từ phần guide"): the loops of a card that ends on a slant, with its
    last ones replaced by rings that turn evenly into the end edge, so a spine through their centres runs down the
    middle of the lock to the middle of that edge. Through the middle of what a plane across the lock still meets
    (`loop_record`'s tip) it jumped to the long side where the short one had ended, then hooked out to the point: 42 and 38
    deg on hair_back_08. Ring k is every rail at the same share of what it has left past loop kx, the last loop where the
    shortest rail has `MEASURED_TIP_KEEP` of what the longest has left (never before `MEASURED_TIP_FROM` of the loops).
    `rails` from `card_rails`, `spine` / `tangents` the record's as measured without it.
    Returns (points, the rings, the rails, kx): the rails as point index lists, one point a ring, so every strand between two of
    them flows the lock's way and ends on the end edge (the few rails that run along the edge to the point carried a bundle of
    strands across the others' ends). None when the card has no slanted end."""
    np = _np()
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    SP, T = (np.asarray(v, dtype=float).reshape(-1, 3) for v in (spine, tangents))
    K, n = len(SP), len(rings.rings)
    step = float(np.linalg.norm(np.diff(SP, axis=0), axis=1).sum()) / max(K - 1, 1)
    if K < 8 or n < 3 or step <= 0:
        return None
    got = _end_lines(P, rails, T[int(round(0.9 * (K - 1)))], step)
    if got is None:
        return None
    lines, arcs, _ends, _far, _point = got
    cen = np.asarray([_ring_centre(P[np.asarray(r, dtype=int)]) for r in rings.rings])
    gone = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(cen, axis=0), axis=1))]
    lo = max(1, int(np.searchsorted(gone, config.MEASURED_TIP_FROM * gone[-1])))
    kx = None
    for k in range(n - 1, lo - 1, -1):
        if any(len(s) <= k for s in arcs):
            continue                                             # a rail has ended before this loop
        left = np.asarray([s[-1] - s[k] for s in arcs])
        kx = k
        if float(left.min()) >= config.MEASURED_TIP_KEEP * float(left.max()):
            break
    if kx is None:
        return None
    left = np.asarray([s[-1] - s[kx] for s in arcs])
    m = max(2, int(math.ceil(float(left.mean()) / step)))
    more = [np.asarray([[np.interp(s[kx] + w * k / m, s, Q[:, c]) for c in range(3)] for Q, s, w in zip(lines, arcs, left)])
            for k in range(1, m + 1)]
    M = len(lines)
    ids = [[len(P) + M * k + j for j in range(M)] for k in range(m)]
    Pn = np.vstack([P] + more)
    cr = CardRings([list(r) for r in rings.rings[:kx + 1]] + ids, rings.cap0, np.zeros(0, dtype=int), "")
    runs = [[int(p) for p in r[:kx + 1]] + [ring[j] for ring in ids] for j, r in enumerate(rails)]
    return Pn, cr, runs, kx


def slanted_record(points, faces, rings: CardRings, grow, spine, tangents, round_section: float = 0.15):
    """Pure (numpy, t248): the record of a card that ends on a slant (one `tip_rings` answers for on the record `spine` /
    `tangents`), read again along `slant_rings`: guide, rails and tip rings all turn into the end edge together.
    Returns (the nine of `loop_record`, rails or None, tip rings), None when the card gives no such rings."""
    np = _np()
    runs, _nr = card_rails(points, faces, rings, grow)
    if runs is None:
        return None
    K = len(spine)
    got = slant_rings(points, runs, rings, spine, tangents)
    if got is None:
        return None
    P, cr, runs, kx = got
    rec = loop_record(P, cr, K, round_section=round_section, faces=faces, slant_from=kx + 1)
    LP, LT, LA, LW, LD, _LTw, _LU, LR, LC = rec
    tips = tip_rings(points, faces, rings, LP, LT, LA, LW, LD, LR, LC, grow)
    if tips is None:
        return None
    cen = np.asarray([_ring_centre(P[np.asarray(r, dtype=int)]) for r in cr.rings])
    gone = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(cen, axis=0), axis=1))]
    S, lo = config.MEASURED_RAIL_SAMPLES, config.MEASURED_RAIL_CAP
    cap = int(np.clip(round(S * (1.0 - gone[kx] / max(float(gone[-1]), 1e-12))), lo, S // 2))
    return rec, rail_record(P, runs, kx + 1, LP, LA, cap=cap, tangents=LT, run_on=True), tips


def tip_rings(points, faces, rings: CardRings, spine, tangents, axes, widths, depths, outline, centre, grow,
              places: int = config.MEASURED_TIP_PLACES):
    """Pure (numpy, t245): where a card that ends on a slant is as a lock nears its end. The stations' sections are cut
    square to the spine, so a slanted end came out in steps, rings crossed where the spine turns, and a spine that
    leaves the card (`loop_record` without its cut tip) ended the lock in a square stub beside the card's point. From
    station i0 on the lock follows the card's RAILS (`card_rails`) instead: ring i0 + k is every rail at k / (K - 1 -
    i0) of what is left of it, so the rings turn evenly from the square section into the card's own end edge, the last
    ring, and none crosses another. i0: the last station where the shortest rail has `MEASURED_TIP_KEEP` of what the
    longest has left, or MEASURED_TIP_FROM if none has; never past a bend so tight that square sections go through each
    other there (`section_advance` under MEASURED_TIP_FOLD).
    Returns None for a card that narrows to its point (its end is less than
    `MEASURED_TIP_END` of its widest across, or its rails end within `MEASURED_TIP_SLANT` station steps along the
    spine's end) or without rails, else the flat record [K, i0, M, v] + (K - 1 - i0) x M x (u, a, b, t): M places round
    the ring at equal angles of the unit section (the outline's: from the width axis toward the depth axis, half box,
    about the section's centre), v the place where the card reaches farthest; a place's u along the spine (station /
    (K - 1)), its offsets there along the width axis, tangent x axis and the tangent, scene units."""
    np = _np()
    rails, nr = card_rails(points, faces, rings, grow)
    if rails is None:
        return None
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    SP, T, A = (np.asarray(v, dtype=float).reshape(-1, 3) for v in (spine, tangents, axes))
    K = len(SP)
    step = float(np.linalg.norm(np.diff(SP, axis=0), axis=1).sum()) / max(K - 1, 1)
    if K < 8 or step <= 0:
        return None
    got = _end_lines(P, rails, T[int(round(0.9 * (K - 1)))], step)
    if got is None:
        return None
    lines, arcs, ends, far, point = got
    m = len(lines)
    across = ends - ends.mean(axis=0)
    across = float(np.ptp(across @ np.linalg.svd(across, full_matrices=False)[2][0]))
    if across < config.MEASURED_TIP_END * float(np.max(widths)):
        return None

    def cross(i):
        """Each rail's arc where it goes through station i's plane, nearest the station; None when one does not."""
        got = []
        for Q, s in zip(lines, arcs):
            d = (Q - SP[i]) @ T[i]
            k = np.flatnonzero((d[:-1] <= 0) & (d[1:] > 0))
            if not len(k):
                return None
            f = -d[k] / np.maximum(d[k + 1] - d[k], 1e-30)
            X = Q[k] + f[:, None] * (Q[k + 1] - Q[k])
            j = int(np.argmin(np.linalg.norm(X - SP[i], axis=1)))
            got.append(s[k[j]] + f[j] * (s[k[j] + 1] - s[k[j]]))
        return np.asarray(got)

    start, lo = None, int(math.ceil(config.MEASURED_TIP_FROM * (K - 1)))
    last = max(K - 1 - config.MEASURED_TIP_RINGS, lo)
    folds = np.flatnonzero(section_advance(SP, T, A, widths, depths, outline, centre)[lo:last] < config.MEASURED_TIP_FOLD)
    if len(folds):
        last = lo + int(folds[0])                                # the rails take the lock through its bend too
    for i in range(last, lo - 1, -1):
        at = cross(i)
        if at is None:
            continue
        left = np.asarray([s[-1] for s in arcs]) - at
        start = (i, at)
        if float(left.min()) >= config.MEASURED_TIP_KEEP * float(left.max()):
            break
    if start is None:
        return None
    i0, at = start

    def on(x):
        """Every rail at arc x (one a rail)."""
        return np.asarray([[np.interp(v, s, Q[:, c]) for c in range(3)] for v, s, Q in zip(x, arcs, lines)])

    # the rails round station i0's section, by the angle of the unit section they stand at
    B = np.cross(T[i0], A[i0])
    hw, hd = _half_box(widths, depths)
    X0 = on(at) - SP[i0]
    C = np.asarray(centre, dtype=float).reshape(K, 2)[i0]
    th = np.arctan2(X0 @ B / hd[i0] - C[1], X0 @ A[i0] / hw[i0] - C[0])
    turn = np.angle(np.exp(1j * (np.roll(th, -1) - th)))
    if turn.sum() < 0:                                           # the loop's own order may run the other way
        order = np.arange(m)[::-1]
    else:
        order = np.arange(m)
    th = th[order]
    if abs(abs(float(turn.sum())) - 2 * math.pi) > 0.1:
        return None                                              # the centre lies outside the section
    j0 = int(np.argmin(np.mod(th, 2 * math.pi)))
    order, th = np.roll(order, -j0), np.mod(np.roll(th, -j0), 2 * math.pi)
    th = np.maximum.accumulate(np.r_[th[:1], th[0] + np.cumsum(np.angle(np.exp(1j * np.diff(th))))])
    tt = np.r_[th[-1] - 2 * math.pi, th, th[0] + 2 * math.pi] + 1e-9 * np.arange(m + 2)
    want = 2 * math.pi * np.arange(places) / places
    x = np.interp(want, tt, np.arange(-1, m + 1, dtype=float))   # the fractional rail (in `order`) at each place
    # towards the end edge the places spread evenly again: where a section folds over many rails lie at one angle, and a
    # ring took them all in one step, straight across the hollow of the end edge (Helen hair_back_02: 2 cm off the card)
    ring = ends[order]
    run = np.r_[0.0, np.cumsum(np.linalg.norm(np.roll(ring, -1, axis=0) - ring, axis=1))]
    drift = np.interp(np.mod(x, m), np.arange(m + 1), run) + run[-1] * np.floor(x / m) - run[-1] * np.arange(places) / places
    reach = np.abs((np.arange(places) + places // 2) % places - places // 2) / (config.MEASURED_TIP_EASE * places)
    w = np.exp(-0.5 * reach ** 2)
    w /= w.sum()
    drift = np.asarray([float(w @ np.roll(drift, -i)) for i in range(places)])
    want = run[-1] * np.arange(places) / places + drift
    xe = np.interp(np.mod(want, run[-1]), run, np.arange(m + 1)) + m * np.floor(want / run[-1])
    tip = int(np.argmax(far[order]))
    off = (tip - xe + 0.5 * m) % m - 0.5 * m
    v = int(np.argmin(np.abs(off)))
    xe[v] += off[v]                                              # one place runs to the card's own point
    end = [s[-1] for s in arcs]
    n = K - 1 - i0

    def ring(a, x):
        R = on(a)[order]
        lo_, f = np.floor(x).astype(int), (x - np.floor(x))[:, None]
        return R[lo_ % m] * (1 - f) + R[(lo_ + 1) % m] * f

    # station i0's section is not quite the card there (its hull, smoothed; loops that lean at a bend): what it is off goes
    # over all the tip rings, or the first one jumped (the Goat's hair_neck_21: 1.3 cm in one step, the strands with it)
    R0 = np.asarray(outline, dtype=float).reshape(K, -1)[i0]
    r = np.interp(np.arange(places) * len(R0) / places, np.arange(len(R0) + 1), np.r_[R0, R0[:1]])
    turn_ = 2 * math.pi * np.arange(places) / places
    off = SP[i0] + np.outer((C[0] + r * np.cos(turn_)) * hw[i0], A[i0]) + np.outer((C[1] + r * np.sin(turn_)) * hd[i0], B)
    off = off - ring(at, x)

    rows = []
    for k in range(1, n + 1):
        X = ring(at + (np.asarray(end) - at) * (k / n), x + (xe - x) * min(2.0 * k / n, 1.0)) + off * (1 - k / n) ** 4
        X[v] += (point - ends[int(np.argmax(far))]) * (k / n) ** 2
        # each place's spine u, looked for round the ring's own station only (a hooked lock's other bend lies near too)
        a0, e = SP[i0:-1], np.diff(SP[i0:], axis=0)
        t = np.clip(np.einsum("nij,ij->ni", X[:, None] - a0[None], e) / np.maximum((e * e).sum(1), 1e-30)[None], 0, 1)
        g = np.argmin(np.linalg.norm(a0[None] + t[..., None] * e[None] - X[:, None], axis=2), axis=1)
        w = t[np.arange(len(X)), g]
        c, tg, ax = _spine_at(SP, T, A, i0 + g + w)
        d = X - c
        rows.append(np.stack([(i0 + g + w) / (K - 1), np.einsum("ij,ij->i", d, ax),
                              np.einsum("ij,ij->i", d, np.cross(tg, ax)), np.einsum("ij,ij->i", d, tg)], axis=1))
    return [float(K), float(i0), float(places), float(v)] + np.asarray(rows).reshape(-1).tolist()


def section_advance(spine, tangents, axes, widths, depths, outline, centre):
    """Per step between two stations, how far the side of the square sections that moves least runs on along the spine,
    as a share of the step: 1 on a straight lock, under 0 where it bends tighter than it is wide and the two sections go
    through each other (t245: the Goat's hair_neck_19 / 21)"""
    np = _np()
    SP, T, A = (np.asarray(v, dtype=float).reshape(-1, 3) for v in (spine, tangents, axes))
    K = len(SP)
    R, C = np.asarray(outline, dtype=float).reshape(K, -1), np.asarray(centre, dtype=float).reshape(K, 2)
    hw, hd = _half_box(widths, depths)
    th = 2 * math.pi * np.arange(R.shape[1]) / R.shape[1]
    X = (SP[:, None] + ((C[:, :1] + R * np.cos(th)) * hw[:, None])[..., None] * A[:, None]
         + ((C[:, 1:] + R * np.sin(th)) * hd[:, None])[..., None] * np.cross(T, A)[:, None])
    t = T[:-1] + T[1:]
    t = t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)
    step = np.maximum(np.linalg.norm(np.diff(SP, axis=0), axis=1), 1e-12)
    return np.einsum("ijk,ik->ij", np.diff(X, axis=0), t).min(axis=1) / step


def _spine_at(SP, T, A, x):
    """The spine's point, tangent and width axis at fractional stations `x`, as the HDA reads them (straight between two
    stations, the axis square to the tangent)."""
    np = _np()
    x = np.asarray(x, dtype=float)
    i = np.clip(np.floor(x).astype(int), 0, len(SP) - 2)
    w = (x - i)[:, None]
    c, t, a = (V[i] * (1 - w) + V[i + 1] * w for V in (SP, T, A))
    t = t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)
    a = a - t * np.einsum("ij,ij->i", a, t)[:, None]
    return c, t, a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)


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


# ---- v0.4 W2: the rig mesh (plan 5.2) ----

class RigSlot(NamedTuple):
    """One lock's frozen place in the rig mesh: its `groom_id` cell and its R rings x S sides."""
    lock_id: int
    slot: int
    rings: int
    sides: int


def rig_layout(lock_ids, record=None) -> dict[int, RigSlot]:
    """{lock id: RigSlot} for the locks the rig mesh builds (`lock_ids`: the locks there are, excluded ones left out;
    ids < 0 skipped). `record`: the scene's `model.RigRecord` (W1a; a copy of the last rig publish's), or None.

    A lock the record holds keeps its slot and its R x S, whatever happened since (a `gone` entry too, if its lock is
    back). A lock the record does not hold (new since that publish, or every lock before the first rig publish) gets a
    PROVISIONAL slot: from `record.next_slot()` (0 without a record) on, in lock id order, and RIG_RINGS x RIG_SIDES;
    the publish that writes the record freezes it (W3 / W4, `RigRecord.take_slot`). A deleted lock's slot is never
    given to another (its entry stays, `next_slot` passes it), so its cell stays empty; before the first rig publish
    nothing is frozen and a deletion moves the provisional slots after it."""
    ids = sorted({int(i) for i in lock_ids if int(i) >= 0})
    out: dict[int, RigSlot] = {}
    nxt = 0
    if record is not None:
        nxt = int(record.next_slot())
        for i in ids:
            e = record.entry(i)
            if e is not None:
                out[i] = RigSlot(i, int(e.slot), int(e.rings), int(e.sides))
    for i in ids:
        if i not in out:
            out[i] = RigSlot(i, nxt, config.RIG_RINGS, config.RIG_SIDES)
            nxt += 1
    return out


def rig_ring_v(ring: int, rings: int) -> float:
    """v inside a `groom_id` cell of side ring `ring` (0 = root) of `rings`; the cap centres sit at 0 and 1."""
    v0 = config.RIG_RING_V0
    return v0 + (1.0 - 2.0 * v0) * ring / max(rings - 1, 1)


def groom_id_uv(slot: int, u: float, v: float) -> tuple[float, float]:
    """The `groom_id` UV of the place (u round the tube, v root to tip, both 0..1) in slot `slot`'s cell. The rig
    mesh's VEX (build_hda.VEX_RIG_MESH) computes the same in float32."""
    cols, g = config.RIG_GRID_COLUMNS, config.RIG_GUTTER
    cell = 1.0 / cols
    cx, cy = slot % cols, slot // cols
    return cell * (cx + g + (1.0 - 2.0 * g) * u), cell * (cy + g + (1.0 - 2.0 * g) * v)


def groom_id_cell(U: float, V: float) -> tuple[int, float, float] | None:
    """(slot, u, v) of a `groom_id` UV, the inverse of groom_id_uv; None when it lies in a gutter or below the grid
    (a point that is no rig-mesh point: the shot reports it)."""
    cols, g = config.RIG_GRID_COLUMNS, config.RIG_GUTTER
    x, y = U * cols, V * cols
    cx, cy = math.floor(x), math.floor(y)
    if cx < 0 or cx >= cols or cy < 0:
        return None
    u, v = (x - cx - g) / (1.0 - 2.0 * g), (y - cy - g) / (1.0 - 2.0 * g)
    tol = 1e-4
    if u < -tol or u > 1 + tol or v < -tol or v > 1 + tol:
        return None
    return int(cy * cols + cx), min(max(u, 0.0), 1.0), min(max(v, 0.0), 1.0)


def rig_points(rings: int, sides: int) -> int:
    """Points of one lock's tube: rings x sides, then the root and the tip cap centres."""
    return rings * sides + 2


# ---- v0.4 W1a: the hair rig's names (plan 5.3) ----

_BONE_BAD = re.compile(r"[^A-Za-z0-9_]+")


def bone_base(name: str) -> str:
    """The frozen base of a lock's (or group's) bone names: its name with anything but letters, digits and "_" made
    "_" (a dot is the side's), starting with config.RIG_BONE_PREFIX ("hair_bang_05"; "bang" -> "hair_bang")."""
    base = _BONE_BAD.sub("_", str(name or "")).strip("_") or "lock"
    return base if base.startswith(config.RIG_BONE_PREFIX) else config.RIG_BONE_PREFIX + base


def bone_names(base: str, joints: int, side: str) -> dict:
    """A lock's bones (decided, plan 5.3): deform `<base>_NN.<side>` (01 at the root), controls `c_` + the same, the
    end joint `<base>_end.<side>` (USD / FBX only, no weight, no control)."""
    if side not in config.RIG_SIDES_NAMES:
        raise ValueError(f"side {side!r} is not one of {config.RIG_SIDES_NAMES}")
    deform = [f"{base}_{i:02d}.{side}" for i in range(1, int(joints) + 1)]
    return {"deform": deform, "control": ["c_" + n for n in deform], "end": f"{base}_end.{side}"}


def group_bone(group: str) -> str:
    """A lock group's control bone, `c_<group>_grp.x` (plan 5.3; "hair_bang" -> "c_hair_bang_grp.x")."""
    return f"c_{bone_base(group)}_grp.x"


def joint_count(length_cm: float) -> int:
    """Deform joints of a lock's chain at its first publish (decided: one per ~8 cm, 4-12), the handles' rule
    (`handle_count`) with config.RIG_JOINT_SPACING_CM."""
    n = int(math.ceil(max(float(length_cm), 0.0) / config.RIG_JOINT_SPACING_CM - 1e-9)) + 1
    return min(config.RIG_JOINTS_MAX, max(config.RIG_JOINTS_MIN, n))


def lock_side(x: float, centre_x: float, unit_cm: float = 1.0, band_cm: float = config.RIG_SIDE_BAND_CM) -> str:
    """P8: "x" when `x` (the lock's tip, `rig.auto_side`) lies within half the centre band of the scalp's centre
    plane, "l" on +x (the character's left, facing +z), "r" on -x."""
    d = (float(x) - float(centre_x)) * float(unit_cm)
    if abs(d) <= 0.5 * float(band_cm):
        return "x"
    return "l" if d > 0 else "r"
