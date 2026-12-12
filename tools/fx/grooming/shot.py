"""MONO Grooming v0.4 W5, the pure part: the shot reads the animated rig mesh (docs/plans/grooming_v0_4.md 5.5,
block "W5 logic"). No `hou`, no network, no UI: numpy over what the network half reads from input 2.

- `match`: once per input change. Every animated point -> (lock, ring, side) by its per-point `groom_id` (P5 after
  S-ORDER), else by rig_map.json's point-order table for a mesh whose point count and topology hash are the rig
  publish's. A mesh or a lock that cannot be read for certain is refused with a line, never matched by a guess.
- `solve_frame`: per frame. Each matched lock's rings -> spine points and section frames; the locks that stay at rest.
- `root_on_scalp`, `lock_kind`, `root_zone`: the root zone of plan 5.5 by lock kind (P7, the user's pick 2026-12-07).
- `sim_centres`, `sim_frames`, `sim_lines`: W6 (plan 5.6, P11 (a)): a lock whose motion is Houdini sim takes its ring
  frames from the FX artist's simmed guide (input 4 "Sim guides") instead of its tube.

A ring is R x S + 2 points' worth of W2's rig mesh: ring root to tip, side 0 on the width axis turning to the depth
axis (side S / 4 on it), then the root and tip cap centres. Local index of a point in its lock: ring * S + side, R * S
the root cap, R * S + 1 the tip cap.
"""
from __future__ import annotations

import hashlib
import math
from typing import NamedTuple

import numpy as np

from tools.fx.grooming import config, logic

MATCHED = "matched"
MISSING = "missing"                # no point of its cell in the input
DUPLICATE = "duplicate"            # two tubes on one cell
WRONG_GRID = "wrong_grid"          # another R x S, another point count, or UVs off the grid
BAD_TOPOLOGY = "bad_topology"      # the faces do not agree with the groom_id
REFUSED = "refused"                # its mesh was refused (point-order table)
NOT_PUBLISHED = "not_published"    # no frozen cell: made after the rig publish

PATH_RIG = "rig"                   # carried by its tube
PATH_REST = "rest"                 # plan 5.5: at rest, moving with its root zone only: the whole strand carried
                                   # rigidly by the skin at its root (the follicle frame, as a drawn lock in v0.2b)

BY_GROOM_ID = "groom_id"
BY_TABLE = "table"

GRID_TOL = 1e-3                    # how far a point may sit off its grid node, in cell units (a side is 0.125)
SCALE_LIMIT = 10.0                 # a rig mesh this much smaller or larger than the groom's is a units mistake
FLAT_TOL = 1e-6                    # a ring thinner than this share of its lock's widest ring gives no axes

# P7, the user's pick (2026-12-07, "Zone per lock kind"; plan section 4 "S-ROOT on a clean anim"): the root zone by lock
# kind, (start, blend, share): share True = parts of the strand's length, else cm. Back and base locks pass every limit
# on both clean anims with 10 % / 10 %; the bangs fail every zone on sh020's transfer-made anim, so theirs is the
# closest measured (3 / 9 cm), provisional until a real bang anim decides it, and the per-lock report says so.
KIND_BACK, KIND_BASE, KIND_BANG = "back", "base", "bang"
ROOT_ZONES = {KIND_BACK: (0.10, 0.10, True), KIND_BASE: (0.10, 0.10, True), KIND_BANG: (3.0, 9.0, False)}
PROVISIONAL_KINDS = (KIND_BANG,)
KIND_WORDS = ((KIND_BANG, ("bang", "fringe")), (KIND_BACK, ("back",)))


class AnimMesh(NamedTuple):
    """One mesh of input 2. `count` points; faces as USD / Houdini keep them (`face_counts`, `face_indices` into this
    mesh's points, Houdini's winding, as VEX_RIG_MESH wrote them); `groom_id` (count, 2) one UV per point (NaN = none),
    or None when the cache holds none. `name` is the key of the point-order table."""
    name: str
    count: int
    face_counts: object
    face_indices: object
    groom_id: object = None


class ShotLayout(NamedTuple):
    slots: dict                    # {lock id: logic.RigSlot} of the locks the rig publish gave a cell
    unpublished: tuple             # lock ids of the groom with no cell
    slot_names: dict               # {slot: bone base} of every record entry, gone ones too
    has_record: bool


class LockMatch(NamedTuple):
    lock_id: int
    name: str
    slot: int
    rings: int
    sides: int
    status: str
    why: str                       # "" when matched
    index: object                  # (rings * sides + 2,) point numbers in the concatenated input, or None
    by: str                        # BY_GROOM_ID / BY_TABLE / ""


class Extra(NamedTuple):
    slot: int
    name: str                      # the record's bone base, "" for a slot the record does not know
    points: int


class Match(NamedTuple):
    locks: dict                    # {lock id: LockMatch}, in lock id order
    extra: list                    # [Extra]: cells with points and no lock
    refused: list                  # [(mesh name, why)]
    stray: int                     # points outside every cell
    points: int                    # points of the whole input

    def counts(self) -> dict:
        got = [x.status for x in self.locks.values()]
        n = {"matched": got.count(MATCHED), "missing": got.count(MISSING), "extra": len(self.extra),
             "wrong_grid": got.count(WRONG_GRID)}
        n["other"] = len(got) - n["matched"] - n["missing"] - n["wrong_grid"]
        return n


class Frames(NamedTuple):
    """Per ring, root to tip (R rows): the spine point (the ring's centre), the unit width and depth axes, the normal
    (width x depth, towards the tip), the ring's full width and depth, and whether the ring gave its own axes."""
    centre: np.ndarray
    width_axis: np.ndarray
    depth_axis: np.ndarray
    normal: np.ndarray
    width: np.ndarray
    depth: np.ndarray
    ok: np.ndarray


class Frame(NamedTuple):
    paths: dict                    # {lock id: PATH_RIG / PATH_REST} for this frame
    frames: dict                   # {lock id: Frames} of the PATH_RIG locks
    lines: list                    # what went to rest at this frame, beyond the match's own report
    scale: float                   # animated size / rest size (1.0 without `rest`)


# ---- the layout ------------------------------------------------------------------------------------------------------

def shot_layout(lock_ids, record=None) -> ShotLayout:
    """The cells the shot may match, from the frozen record alone (`model.RigRecord`). Unlike `logic.rig_layout` it
    gives no provisional slot: a lock the record does not hold has no tube in any anim, and the slot it would get next
    may hold another lock's tube in an anim made from a newer rig publish."""
    ids = sorted({int(i) for i in lock_ids if int(i) >= 0})
    slots, unpublished = {}, []
    for i in ids:
        e = record.entry(i) if record is not None else None
        if e is None:
            unpublished.append(i)
        else:
            slots[i] = logic.RigSlot(i, int(e.slot), int(e.rings), int(e.sides))
    if len({s.slot for s in slots.values()}) != len(slots):
        raise ValueError("the hair rig record gives one groom_id cell to two locks")
    names = {int(e.slot): e.name for e in record.locks} if record is not None else {}
    return ShotLayout(slots, tuple(unpublished), names, record is not None)


# ---- groom_id --------------------------------------------------------------------------------------------------------

def _cell(uv):
    U, V = float(uv[0]), float(uv[1])
    if not (math.isfinite(U) and math.isfinite(V)):
        return None
    return logic.groom_id_cell(U, V)


def _node(u: float, v: float, rings: int, sides: int):
    """(ring, side) of a place in a cell (ring -1 the root cap, `rings` the tip cap), None off the R x S grid."""
    if abs(v) <= GRID_TOL or abs(v - 1.0) <= GRID_TOL:
        if abs(u - 0.5) > GRID_TOL:
            return None
        return (-1, 0) if v < 0.5 else (rings, 0)
    v0 = config.RIG_RING_V0
    step = (1.0 - 2.0 * v0) / max(rings - 1, 1)
    r = int(round((v - v0) / step))
    s = int(round(u * sides))
    if not 0 <= r < rings or abs(v - logic.rig_ring_v(r, rings)) > GRID_TOL or abs(u - s / sides) > GRID_TOL:
        return None
    return r, s % sides


def _local(node, rings: int, sides: int) -> int:
    r, s = node
    if r < 0:
        return rings * sides
    if r >= rings:
        return rings * sides + 1
    return r * sides + s


def _node_of_local(local: int, rings: int, sides: int):
    if local == rings * sides:
        return -1, 0
    if local == rings * sides + 1:
        return rings, 0
    return divmod(local, sides)


def per_point_gid(vertex_uv, face_indices, count: int) -> np.ndarray:
    """One `groom_id` a point from the vertex map (output 3, the rig publish): u of side 0 written as 0, the seam's 1
    dropped (P5 after S-ORDER). A point on no face, or whose corners name different places, gets none (NaN)."""
    out = np.full((count, 2), np.nan)
    seen, bad = {}, set()
    for uv, i in zip(np.asarray(vertex_uv, dtype=float), face_indices):
        i = int(i)
        c = _cell(uv)
        if c is None:
            bad.add(i)
            continue
        slot, u, v = c
        if u > 1.0 - GRID_TOL:
            u = 0.0
        had = seen.setdefault(i, (slot, u, v))
        if had[0] != slot or abs(had[1] - u) > GRID_TOL or abs(had[2] - v) > GRID_TOL:
            bad.add(i)
    for i, (slot, u, v) in seen.items():
        if i not in bad:
            out[i] = logic.groom_id_uv(slot, u, v)
    return out


# ---- the point-order table -------------------------------------------------------------------------------------------

def topology_hash(face_counts, face_indices) -> str:
    """S-ORDER (b')'s hash of a mesh's faceVertexCounts / Indices. Both sides must read them from the same writer: a
    face that starts at another corner, or faces in another order, is another hash (the mesh is then reported)."""
    a = np.asarray(face_counts, dtype=np.int32)
    b = np.asarray(face_indices, dtype=np.int32)
    return hashlib.sha1(a.tobytes() + b.tobytes()).hexdigest()[:16]


def point_table(meshes, layout: ShotLayout) -> dict:
    """The point-order table of a rig publish, for rig_map.json: per mesh name its point count, topology hash and per
    point its slot and local index (-1 = no rig point). ValueError unless every lock it holds matches cleanly."""
    meshes = list(meshes)
    names = [m.name for m in meshes]
    if len(set(names)) != len(names):
        raise ValueError("two meshes of the rig have one name")
    if any(m.groom_id is None for m in meshes):
        raise ValueError("a rig mesh without groom_id cannot make the point-order table")
    wrong = [x for x in match(meshes, layout).locks.values() if x.status not in (MATCHED, MISSING, NOT_PUBLISHED)]
    if wrong:
        raise ValueError(f"the rig mesh does not match its record: {wrong[0].name} {wrong[0].why}")
    by_slot = {s.slot: s for s in layout.slots.values()}
    out = {}
    for m in meshes:
        slot, local = [-1] * m.count, [-1] * m.count
        for i, uv in enumerate(np.asarray(m.groom_id, dtype=float)):
            c = _cell(uv)
            s = by_slot.get(c[0]) if c else None
            if s is None:
                continue
            slot[i] = s.slot
            local[i] = _local(_node(c[1], c[2], s.rings, s.sides), s.rings, s.sides)
        out[m.name] = {"count": int(m.count), "topo": topology_hash(m.face_counts, m.face_indices),
                       "slot": slot, "local": local}
    return out


def _entry_ok(e) -> bool:
    if not isinstance(e, dict) or not isinstance(e.get("count"), int) or not isinstance(e.get("topo"), str):
        return False
    for key in ("slot", "local"):
        v = e.get(key)
        if not isinstance(v, list) or len(v) != e["count"] or any(not isinstance(x, int) for x in v):
            return False
    return True


# ---- the match -------------------------------------------------------------------------------------------------------

class _Claims:
    """What the input says about one lock's cell."""

    def __init__(self, slot):
        self.slot = slot
        self.points = []           # (point number, u, v, node or None)
        self.used = set()          # point numbers a good face holds
        self.bad_faces = 0
        self.refused = ""
        self.by = ""


def _face_good(nodes, rings: int, sides: int) -> bool:
    """Whether one face of one lock lies as the rig mesh's do: inside one grid cell (a quad, or half of it once
    triangulated) wound as VEX_RIG_MESH winds it, or a triangle of a cap's fan."""
    if len(set(nodes)) != len(nodes):
        return False
    caps = [i for i, (r, _s) in enumerate(nodes) if r < 0 or r >= rings]
    if caps:
        if len(caps) != 1 or len(nodes) != 3:
            return False
        k = caps[0]
        tip = nodes[k][0] >= rings
        (ra, sa), (rb, sb) = nodes[(k + 1) % 3], nodes[(k + 2) % 3]
        ring = rings - 1 if tip else 0
        return ra == rb == ring and sb == (sa + (-1 if tip else 1)) % sides
    if len(nodes) not in (3, 4):
        return False
    base = nodes[0][1]
    xy = [((s - base + sides // 2) % sides - sides // 2, r) for r, s in nodes]
    xs, ys = [x for x, _y in xy], [y for _x, y in xy]
    if max(xs) - min(xs) != 1 or max(ys) - min(ys) != 1:
        return False
    area = sum(xy[i][0] * xy[(i + 1) % len(xy)][1] - xy[(i + 1) % len(xy)][0] * xy[i][1] for i in range(len(xy)))
    return area < 0                # Houdini's winding facing out, in (side, ring)


def _check_faces(mesh, offset: int, labels: list, claims: dict, layout: ShotLayout) -> None:
    """`labels`: per point of the mesh (lock id, node or None), or None for a point of no lock."""
    at = 0
    idx = [int(i) for i in mesh.face_indices]
    for n in mesh.face_counts:
        face = idx[at:at + int(n)]
        at += int(n)
        got = [labels[i] for i in face]
        ids = {g[0] for g in got if g is not None}
        if not ids:
            continue
        if len(ids) > 1 or any(g is None for g in got):
            for i in ids:
                claims[i].bad_faces += 1
            continue
        lid = ids.pop()
        nodes = [g[1] for g in got]
        if any(node is None for node in nodes):
            continue               # off the grid: said by the grid check
        s = layout.slots[lid]
        if _face_good(nodes, s.rings, s.sides):
            claims[lid].used.update(offset + i for i in face)
        else:
            claims[lid].bad_faces += 1


def _found_grid(points):
    """(rings, sides) of the tube a cell's points would be."""
    vs = {round(v, 3) for _i, _u, v, _n in points if GRID_TOL < v < 1.0 - GRID_TOL}
    us = {round(u, 3) % 1.0 for _i, u, v, _n in points if GRID_TOL < v < 1.0 - GRID_TOL}
    return len(vs), len(us)


def _judge(c: _Claims, s):
    """(status, why, index) of one lock."""
    want = logic.rig_points(s.rings, s.sides)
    if c.refused:
        return REFUSED, c.refused, None
    got = len(c.points)
    if got == 0:
        return MISSING, "no tube in the animated mesh", None
    if c.by == BY_GROOM_ID:
        rings, sides = _found_grid(c.points)
        if (rings, sides) != (s.rings, s.sides) and logic.rig_points(rings, sides) == got:
            return WRONG_GRID, f"the mesh holds {rings} x {sides}, the rig is {s.rings} x {s.sides}", None
    index = np.full(want, -1, dtype=np.int64)
    twice, off = 0, 0
    for i, _u, _v, node in c.points:
        if node is None:
            off += 1
            continue
        k = _local(node, s.rings, s.sides)
        if index[k] >= 0:
            twice += 1
        index[k] = i
    if twice and not off:
        return DUPLICATE, f"two tubes on one cell ({twice} points claimed twice)", None
    if got != want:
        return WRONG_GRID, f"point count {want} -> {got}", None
    if off or (index < 0).any():
        return WRONG_GRID, f"groom_id is not on the {s.rings} x {s.sides} grid (unwrapped again?)", None
    if c.by == BY_GROOM_ID:
        if c.bad_faces:
            return BAD_TOPOLOGY, f"{c.bad_faces} faces do not agree with groom_id (unwrapped again, or flipped)", None
        loose = sum(1 for i, _u, _v, _n in c.points if i not in c.used)
        if loose:
            return BAD_TOPOLOGY, f"{loose} points on no face, its faces cannot be checked", None
    return MATCHED, "", index


def match(meshes, layout: ShotLayout, names=None, table=None) -> Match:
    """Every point of input 2 to (lock, ring, side). `meshes`: [AnimMesh]; point numbers in the result run on through
    them in this order. `names`: {lock id: lock name} for the lines. `table`: `point_table`'s, from rig_map.json, read
    only for a mesh without groom_id."""
    names = dict(names or {})
    by_slot = {s.slot: s.lock_id for s in layout.slots.values()}
    claims = {i: _Claims(s.slot) for i, s in layout.slots.items()}
    extra, refused, stray, offset = {}, [], 0, 0
    for mesh in meshes:
        gid = None if mesh.groom_id is None else np.asarray(mesh.groom_id, dtype=float).reshape(-1, 2)
        if gid is not None and len(gid) != mesh.count:
            refused.append((mesh.name, f"{len(gid)} groom_id values for {mesh.count} points"))
        elif gid is not None and np.isfinite(gid).all(axis=1).any():
            labels = [None] * mesh.count
            for i, uv in enumerate(gid):
                c = _cell(uv)
                if c is None:
                    stray += 1
                    continue
                slot, u, v = c
                lid = by_slot.get(slot)
                if lid is None:
                    extra[slot] = extra.get(slot, 0) + 1
                    continue
                s = layout.slots[lid]
                node = _node(u, v, s.rings, s.sides)
                labels[i] = (lid, node)
                claims[lid].by = BY_GROOM_ID
                claims[lid].points.append((offset + i, u, v, node))
            _check_faces(mesh, offset, labels, claims, layout)
        else:
            stray += _read_table(mesh, offset, table, layout, by_slot, claims, extra, refused)
        offset += mesh.count
    locks = {}
    for i in sorted(list(layout.slots) + list(layout.unpublished)):
        s = layout.slots.get(i)
        name = names.get(i) or (layout.slot_names.get(s.slot) if s else None) or f"lock {i}"
        if s is None:
            why = ("made after the rig publish" if layout.has_record else "this groom has no rig publish record")
            locks[i] = LockMatch(i, name, -1, 0, 0, NOT_PUBLISHED, why, None, "")
            continue
        status, why, index = _judge(claims[i], s)
        locks[i] = LockMatch(i, name, s.slot, s.rings, s.sides, status, why, index, claims[i].by)
    cells = [Extra(slot, layout.slot_names.get(slot, ""), n) for slot, n in sorted(extra.items())]
    return Match(locks, cells, refused, stray, offset)


def _read_table(mesh, offset, table, layout, by_slot, claims, extra, refused) -> int:
    """A mesh without groom_id through the point-order table; returns its points of no lock."""
    e = (table or {}).get(mesh.name)
    if e is None:
        refused.append((mesh.name, "not in the point-order table" if table else "no groom_id"))
        return 0
    if not _entry_ok(e):
        refused.append((mesh.name, "its point-order table entry cannot be read"))
        return 0
    why = ""
    if e["count"] != mesh.count:
        why = f"point count {e['count']} -> {mesh.count}"
    elif topology_hash(mesh.face_counts, mesh.face_indices) != e["topo"]:
        why = "topology differs from the rig publish (points re-sorted or faces changed)"
    else:
        for slot, local in zip(e["slot"], e["local"]):
            s = layout.slots.get(by_slot.get(slot))
            if s is not None and not 0 <= local < logic.rig_points(s.rings, s.sides):
                why = "its point-order table does not fit the rig record"
                break
    if why:
        refused.append((mesh.name, why))
        for slot in set(e["slot"]):
            if slot in by_slot:
                claims[by_slot[slot]].refused = why
        return 0
    stray = 0
    for i, (slot, local) in enumerate(zip(e["slot"], e["local"])):
        if slot < 0:
            stray += 1
        elif slot not in by_slot:
            extra[slot] = extra.get(slot, 0) + 1
        else:
            c = claims[by_slot[slot]]
            s = layout.slots[by_slot[slot]]
            c.by = c.by or BY_TABLE
            c.points.append((offset + i, 0.0, 0.0, _node_of_local(local, s.rings, s.sides)))
    return stray


def is_rig_input(meshes, table=None) -> bool:
    """Whether input 2 holds a rig mesh (plan 5.5): a point with a `groom_id` cell, or a mesh the point-order table
    names. False = the animated modelled pieces, v0.2b's piece deform."""
    for mesh in meshes:
        if table and mesh.name in table:
            return True
        if mesh.groom_id is not None and any(_cell(uv) for uv in np.asarray(mesh.groom_id, dtype=float)):
            return True
    return False


# ---- ring frames -----------------------------------------------------------------------------------------------------

def _unit(v):
    n = np.linalg.norm(v, axis=1, keepdims=True)
    return v / np.where(n > 0, n, 1.0), n[:, 0]


def frames_of(rings) -> Frames:
    """Each ring's frame from its points, `rings` (R, S, 3). Normal: the centre line's tangent (central differences;
    a single ring: its own plane's). Width axis: side S / 2 to side 0, made square to the normal. Depth axis: normal x
    width (a single ring: side 3S / 4 to side S / 4, made square to the width axis). The pairs lie on the rig mesh's
    section axes whatever the shape (S not a multiple of 4: the ring's first harmonic). Width and depth are the ring's extents along them. The centre
    is the mean of the ring's points: not the groom's spine point where a section box sits off its spine, so rest and
    animated frames must both come from here. A ring with no section takes the nearest good ring's axes (ok False)."""
    Q = np.asarray(rings, dtype=float)
    R, S = Q.shape[0], Q.shape[1]
    centre = Q.mean(axis=1)
    if S % 4 == 0:
        x = Q[:, 0] - Q[:, S // 2]
        y = Q[:, S // 4] - Q[:, 3 * S // 4]
    else:
        th = 2.0 * math.pi * np.arange(S) / S
        x = np.einsum("s,rsk->rk", np.cos(th), Q - centre[:, None]) * 4.0 / S
        y = np.einsum("s,rsk->rk", np.sin(th), Q - centre[:, None]) * 4.0 / S
    a, la = _unit(x)
    b, lb = _unit(y - a * np.einsum("rk,rk->r", y, a)[:, None])
    if R > 1:
        # the normal is the centre line's tangent (S-ROOT's frame, t197): a ring's own plane wobbles as its points
        # deform near the scalp, and the root zone turns with the root's frame (hair_bang_11 sh025 f45: step 1.69 x
        # its tube's move with the ring's normal, 1.03 with the tangent)
        T = np.empty_like(centre)
        T[1:-1] = centre[2:] - centre[:-2]
        T[0], T[-1] = centre[1] - centre[0], centre[-1] - centre[-2]
        T, lt = _unit(T)
        a, la = _unit(x - T * np.einsum("rk,rk->r", x, T)[:, None])
        b = np.cross(T, a)
        lb = la
    floor = max(FLAT_TOL * float(la.max(initial=0.0)), 1e-12)
    ok = (la > floor) & (lb > floor)
    if ok.any() and not ok.all():
        good = np.flatnonzero(ok)
        for r in np.flatnonzero(~ok):
            near = good[np.argmin(np.abs(good - r))]
            a[r], b[r] = a[near], b[near]
    off = Q - centre[:, None]
    width = np.ptp(np.einsum("rsk,rk->rs", off, a), axis=1)
    depth = np.ptp(np.einsum("rsk,rk->rs", off, b), axis=1)
    return Frames(centre, a, b, np.cross(a, b), width, depth, ok)


def ring_frames(points, lock: LockMatch) -> Frames:
    """`frames_of` a matched lock's rings; `points`: the whole input's, in the order `match` numbered them."""
    P = np.asarray(points, dtype=float)
    return frames_of(P[lock.index[:lock.rings * lock.sides]].reshape(lock.rings, lock.sides, 3))


def _length(centre) -> float:
    return float(np.linalg.norm(np.diff(centre, axis=0), axis=1).sum())


def solve_frame(m: Match, points, rest=None) -> Frame:
    """One frame of the shot. `rest`: {lock id: Frames} of the groom's own rig mesh at rest (output 3 matched and read
    by this module), used for the units check: the median over the locks of animated / rest spine length outside
    1 / SCALE_LIMIT .. SCALE_LIMIT sends every lock to rest (a mesh at 0.01 would shrink the hair onto its spines)."""
    P = np.asarray(points, dtype=float)
    paths = {i: PATH_REST for i in m.locks}
    if len(P) != m.points:
        return Frame(paths, {}, [f"the animated mesh has {len(P)} points, {m.points} when it was matched: match again"],
                     1.0)
    frames, lines = {}, []
    for i, x in m.locks.items():
        if x.status != MATCHED:
            continue
        if not np.isfinite(P[x.index]).all():
            lines.append(f"{x.name}: a point of its tube is not a number at this frame")
            continue
        f = ring_frames(P, x)
        if not f.ok.any():
            lines.append(f"{x.name}: its tube has no size at this frame")
            continue
        frames[i] = f
        paths[i] = PATH_RIG
    scale = 1.0
    if rest:
        ratios = [_length(f.centre) / _length(rest[i].centre) for i, f in frames.items()
                  if i in rest and _length(rest[i].centre) > 0]
        if ratios:
            scale = float(np.median(ratios))
            if not 1.0 / SCALE_LIMIT < scale < SCALE_LIMIT:
                return Frame({i: PATH_REST for i in m.locks}, {},
                             [f"the animated rig mesh is {scale:.3g} x the groom's size: check its units "
                              f"(FBX Convert Units)"], scale)
    return Frame(paths, frames, lines, scale)


# ---- the lines -------------------------------------------------------------------------------------------------------

def _count(n: int, word: str, many: str = "") -> str:
    return f"{n} {word if n == 1 else many or word + 's'}"


def report(m: Match):
    """(the panel's line, the node info's list); ("", []) when every lock matched and the input held nothing else."""
    rest = [x for x in m.locks.values() if x.status != MATCHED]
    parts, lines = [], []
    if rest:
        head = f"{len(rest)} of {_count(len(m.locks), 'lock')} at rest: {rest[0].name} {rest[0].why}"
        if len(rest) > 1:
            head += f", and {len(rest) - 1} more"
        parts.append(head)
        lines += [f"{x.name}: {x.why}" for x in rest]
    if m.extra:
        parts.append(f"{_count(len(m.extra), 'tube')} with no lock")
        lines += [f"slot {e.slot}{f' ({e.name})' if e.name else ''}: {e.points} points in a cell no lock holds"
                  for e in m.extra]
    if m.refused:
        parts.append(f"{_count(len(m.refused), 'mesh', 'meshes')} not read")
        lines += [f"{name}: {why}" for name, why in m.refused]
    if m.stray:
        text = f"{_count(m.stray, 'point')} outside every cell"
        parts.append(text)
        lines.append(text)
    return "; ".join(parts), lines


# ---- the root on the animated scalp (plan 5.5) ------------------------------------------------------------------------
# 5.5: "each strand's root bound to its scalp prim at rest (barycentric); the root zone blended into the tube-carried
# strand as S-ROOT found (pick P7). A frame where input 4 has another point count or a non-finite point falls back to
# the tube-carried root for that frame and says so." The network (build_hda VEX_SHOT_DEFORM) does this per strand in
# VEX; `root_on_scalp` is the same blend in numpy, its reference. The scalp-carried point is the root's place on the
# animated scalp + (rest point - rest root) turned by the tube's frame at the root's station (S-ROOT's "tube"
# rotation: the scalp's own rotation was worse everywhere).

def root_ring(frames: Frames):
    """The tube's root: ring 0's centre, width axis and depth axis."""
    return frames.centre[0], frames.width_axis[0], frames.depth_axis[0]


def lock_kind(name: str, group_name: str = "") -> str:
    """The lock's kind for its root zone (P7): a word of its group's name (the rig's group bone, as W3's `rig.py`
    reads the lock's group), else of its own name: "bang..." / "fringe..." a bang, "back..." a back lock, anything else
    a base lock. Helen: hair_back_NN / hair_bang_NN / hair_base_NN."""
    for text in (group_name or "", name or ""):
        words = [w for w in "".join(c if c.isalpha() else " " for c in text.lower()).split()]
        for kind, starts in KIND_WORDS:
            if any(w.startswith(x) for w in words for x in starts):
                return kind
    return KIND_BASE


def root_zone(kind: str, length_cm: float) -> tuple[float, float]:
    """(zone start, blend length) in cm for a strand of `length_cm` of this kind."""
    z0, zb, share = ROOT_ZONES.get(kind, ROOT_ZONES[KIND_BASE])
    return (z0 * length_cm, zb * length_cm) if share else (z0, zb)


def zone_text(kind: str) -> str:
    """The zone in words: "10 % of the strand blended over 10 %" or "3 / 9 cm"."""
    z0, zb, share = ROOT_ZONES.get(kind, ROOT_ZONES[KIND_BASE])
    if share:
        return f"{z0 * 100:g} % of the strand blended over {zb * 100:g} %"
    return f"{z0:g} / {zb:g} cm"


def zone_lines(kinds: dict) -> list:
    """The per-lock report's lines on the root zone: one a lock whose kind's zone is provisional. `kinds`: {lock id:
    (name, kind)}."""
    return [f"{name}: {kind}, root zone {zone_text(kind)} (provisional until a real {kind} anim)"
            for _i, (name, kind) in sorted(kinds.items()) if kind in PROVISIONAL_KINDS]


def root_on_scalp(tube, scalp, s_cm, zone_cm, blend_cm):
    """Strand points: mix(scalp-carried, tube-carried, smoothstep(zone, zone + blend, s)), `s_cm` each point's length
    along its strand in cm, `zone_cm` / `blend_cm` from `root_zone`. `scalp` None (a bad scalp frame, `scalp_line`):
    the tube-carried points."""
    T = np.asarray(tube, dtype=float)
    if scalp is None:
        return T
    C = np.asarray(scalp, dtype=float)
    t = np.clip((np.asarray(s_cm, dtype=float) - zone_cm) / max(blend_cm, 1e-9), 0.0, 1.0)
    return C + (T - C) * (t * t * (3.0 - 2.0 * t))[:, None]


def scalp_line(points, rest_count: int) -> str:
    """"" when the animated scalp (input 4) can carry the roots at this frame, else what the panel says."""
    tail = ": roots follow the tube at this frame"
    if points is None:
        return "the animated scalp is not wired" + tail
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    if len(P) != rest_count:
        return f"animated scalp point count {rest_count} -> {len(P)}" + tail
    bad = int((~np.isfinite(P).all(axis=1)).sum())
    return f"animated scalp: {_count(bad, 'point')} not a number" + tail if bad else ""


def shot_lines(m: Match, kinds: dict, frame: Frame | None = None, scalp: str = ""):
    """(the panel's line, the node info's list) of the shot at this frame: `report`'s, then what went to rest at this
    frame (`solve_frame`'s lines), the scalp's line, and the provisional root zones (`zone_lines`). The panel's line
    is "" while every lock follows its tube and the scalp is good: the zones are said in the list only."""
    head, lines = report(m)
    now = list(frame.lines) if frame is not None else []
    parts = [x for x in (head, "; ".join(now), scalp) if x]
    return "; ".join(parts), lines + now + ([scalp] if scalp else []) + zone_lines(kinds)


# ---- W6: locks that follow a Houdini hair sim (plan 5.6, P11 (a): the hook only) --------------------------------------
# A sim lock's guide (output 4 "Sim guides") is SIM_ROOT_POINTS root point on the scalp, then one point a ring centre
# of its rig-mesh tube (R). The simmed guide comes back on input 4 by prim `lock_id`; its centres replace the tube's.

SIM_ROOT_POINTS = 1


def _arcs(points) -> np.ndarray:
    P = np.asarray(points, dtype=float)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    return np.concatenate([[0.0], np.cumsum(seg)])


def resample(points, fractions) -> np.ndarray:
    """`points` (N, 3), a polyline, at `fractions` (0 .. 1) of its arc length."""
    P = np.asarray(points, dtype=float)
    arc = _arcs(P)
    total = arc[-1]
    if total <= 0.0:
        return np.repeat(P[:1], len(fractions), axis=0)
    t = np.clip(np.asarray(fractions, dtype=float), 0.0, 1.0) * total
    return np.stack([np.interp(t, arc, P[:, k]) for k in range(3)], axis=1)


def sim_centres(sim_points, guide_points):
    """(the R ring centres of a simmed guide, "" | why it cannot be read). `guide_points`: this lock's guide as output
    4 wrote it this frame (SIM_ROOT_POINTS + R points). A simmed guide with the same count is read point for point
    (Vellum keeps the points); another count is resampled at the guide's own arc fractions."""
    G = np.asarray(guide_points, dtype=float)
    S = np.asarray(sim_points, dtype=float).reshape(-1, 3)
    if len(S) < 2:
        return None, "the simmed guide has fewer than 2 points"
    if not np.isfinite(S).all():
        return None, "the simmed guide has a point that is not a number"
    if len(S) != len(G):
        arc = _arcs(G)
        S = resample(S, arc / arc[-1] if arc[-1] > 0 else np.linspace(0.0, 1.0, len(G)))
    return S[SIM_ROOT_POINTS:], ""


def _turn(v, u, w):
    """`v` (R, 3) turned by the smallest rotation taking unit `u` to unit `w` (per row)."""
    k = np.cross(u, w)
    c = np.einsum("rk,rk->r", u, w)
    f = 1.0 / np.maximum(1.0 + c, 1e-12)
    out = v * c[:, None] + np.cross(k, v) + k * (np.einsum("rk,rk->r", k, v) * f)[:, None]
    flip = c < -1.0 + 1e-9                     # opposite: no smallest rotation; the projection below decides
    out[flip] = v[flip]
    return out


def sim_frames(centres, ref: Frames, rest: Frames) -> Frames:
    """A sim lock's ring frames this frame: centres from the simmed guide, the normal its centre line's tangent (as
    `frames_of`), the width axis the reference frame's (the tube's this frame, else rest) turned by the smallest
    rotation from the reference normal to that tangent, the section (width, depth) kept from rest. A guide equal to
    the reference centres gives the reference frames back (the hook wired with nothing simmed = the rig)."""
    C = np.asarray(centres, dtype=float)
    R = len(C)
    if R > 1:
        T = np.empty_like(C)
        T[1:-1] = C[2:] - C[:-2]
        T[0], T[-1] = C[1] - C[0], C[-1] - C[-2]
        T, lt = _unit(T)
        bad = lt <= 1e-12
        T[bad] = np.asarray(ref.normal, float)[bad]
    else:
        T = np.asarray(ref.normal, dtype=float).copy()
    a = _turn(np.asarray(ref.width_axis, float), np.asarray(ref.normal, float), T)
    a, la = _unit(a - T * np.einsum("rk,rk->r", a, T)[:, None])
    if (la <= 1e-12).any():                    # the width axis along the tangent: any square axis
        alt = np.cross(T, np.asarray(ref.depth_axis, float))
        a[la <= 1e-12] = _unit(alt[la <= 1e-12])[0]
    b = np.cross(T, a)
    return Frames(C, a, b, np.cross(a, b), np.asarray(rest.width, float).copy(),
                  np.asarray(rest.depth, float).copy(), np.ones(R, bool))


def sim_lines(names: dict, following: list, missing: list, refused: dict, wired: bool) -> tuple[str, list]:
    """(the panel's part, the node info's lines) for the sim locks. `names` {lock id: name} of every lock marked
    Houdini sim that the shot holds; `following` ids that take the simmed guide; `missing` ids with no guide on input
    4; `refused` {id: why}. Unwired, the marked locks follow the rig, which is said once."""
    if not names:
        return "", []
    nm = lambda i: names.get(i, f"lock {i}")                     # noqa: E731
    if not wired:
        verb = "follows" if len(names) == 1 else "follow"
        return "", [f"{_count(len(names), 'lock')} marked Houdini sim {verb} the rig: input 4 (Sim guides) is not wired"]
    verb = "follows" if len(following) == 1 else "follow"
    info = [f"{_count(len(following), 'lock')} {verb} the simmed guides"] if following else []
    info += [f"{nm(i)}: no simmed guide on input 4, follows the rig" for i in missing]
    info += [f"{nm(i)}: {why}, follows the rig" for i, why in sorted(refused.items())]
    off = len(missing) + len(refused)
    line = f"{_count(off, 'sim lock')} without a usable simmed guide (follow the rig)" if off else ""
    return line, info
