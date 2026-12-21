"""
MONO Grooming v0.4 W3, the pure part of the hair rig (docs/plans/grooming_v0_4.md 5.3 and its "Lead's calls").

A chain of bones per lock along its guide at rest, ARP two layers (controls `c_*`, deform bones without), a group
bone per lock group and one root. Names, joint count, side, slot, rig-mesh resolution and the Z side are frozen at
the first publish; later publishes re-place the joints on the edited guide. The truth is the last publish's
`_grooming/rig_map.json` (P2). No `hou`, no UI; positions are in scene units, `unit_cm` cm each.

The character's left is +X (`.l`).
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Iterable, Sequence

import numpy as np

from tools.fx.grooming import config, logic, model

RIG_MAP_VERSION = 1
RIG_MAP_NAME = "rig_map.json"
ROOT_BONE = "c_hair_root.x"
SIDES = ("l", "r", "x")
CENTRE_BAND_CM = config.RIG_SIDE_BAND_CM   # P8: the centre band's whole width, |x - centre| <= half of it is ".x"
LONG_BONE_FACTOR = 2.0      # P14: warn when a bone is over this many times its first length
IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))      # rows X, Y, Z
_EPS = 1e-9
_VERSION_RE = re.compile(r"^v(\d+)$", re.IGNORECASE)

Point = tuple[float, float, float]


# ---------------------------------------------------------------------------
# The record is W1a's `model.RigRecord` (one record: the scene's `GroomData.rig`, W2's `logic.rig_layout` and this
# module read and write the same one). A chain is a `model.RigLock`; its group bones `model.RigGroup`; a pending
# "Rename bones" `model.RigPending` (kept beside the copy, `GroomData.rig_pending`).

RigRecord, RigLock, RigGroup, RigPending = model.RigRecord, model.RigLock, model.RigGroup, model.RigPending


def deform_names(entry: RigLock) -> list[str]:
    return entry.bones()["deform"]


def control_names(entry: RigLock) -> list[str]:
    return entry.bones()["control"]


def end_name(entry: RigLock) -> str:
    return entry.bones()["end"]


def _key(base: str, side: str) -> str:
    """A base and side as a rename keeps them ("hair_a.l"); a base never holds a dot."""
    return f"{base}.{side}"


def _unkey(key: str) -> tuple[str, str]:
    base, _, side = key.rpartition(".")
    return base, side


# ---------------------------------------------------------------------------
# Inputs and outputs

@dataclass
class LockGuide:
    """One lock as it is now, at rest."""
    lock_id: int
    name: str
    group: str                          # group id, "" = none
    group_name: str
    guide: Sequence[Point]              # the guide's points, root first, scene units
    depth: Sequence[Point]              # the lock's depth axis at each of them (any sign, any length)
    outward: Point                      # away from the head at the root (the scalp's normal there)
    side: str | None = None             # the artist's override (P8)
    excluded: bool = False              # grows no hair: no chain; a published one is gone
    slot: int = -1                      # read for a new chain only, like rings and sides (P9)
    rings: int = 24
    sides: int = 8


@dataclass
class LongBone:
    lock_id: int
    name: str
    bone_cm: float
    first_cm: float

    def text(self) -> str:
        return (f"{self.name}: its bones are {self.bone_cm:.1f} cm, over {LONG_BONE_FACTOR:g} x the first "
                f"{self.first_cm:.1f} cm; the count stays")


@dataclass
class RollKept:
    """A lock whose depth axis now lies over 90 deg from where it was at `since`: its bones keep their roll side."""
    lock_id: int
    name: str
    since: str

    def text(self) -> str:
        return f"{self.name}: bone roll kept from {self.since}"


@dataclass
class Summary:
    """The pre-publish list: (lock id, lock name) in each state. A lock is in one of new / frozen / renamed / gone /
    still_gone; `gone` are the chains that go now, `still_gone` the ones gone since an earlier publish."""
    new: list[tuple[int, str]] = field(default_factory=list)
    frozen: list[tuple[int, str]] = field(default_factory=list)
    gone: list[tuple[int, str]] = field(default_factory=list)
    renamed: list[tuple[int, str]] = field(default_factory=list)     # by "Rename bones", not a lock rename
    still_gone: list[tuple[int, str]] = field(default_factory=list)
    long: list[LongBone] = field(default_factory=list)               # P14
    turned: list[RollKept] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {k: len(getattr(self, k)) for k in ("new", "frozen", "gone", "renamed")}

    def text(self) -> str:
        return ", ".join(f"{n} {k}" for k, n in self.counts().items())

    @property
    def changed(self) -> bool:
        """There is something to show before publishing."""
        return bool(self.new or self.gone or self.renamed or self.long or self.turned)

    def warning_lines(self) -> list[str]:
        return [w.text() for w in self.long + self.turned]


@dataclass
class Bone:
    name: str
    parent: str | None
    position: Point
    axes: tuple[Point, Point, Point]    # rows X, Y (along the bone), Z
    kind: str                           # "root" | "group" | "control" | "deform" | "end"
    lock_id: int | None = None
    gone: bool = False

    @property
    def weighted(self) -> bool:
        return self.kind == "deform" and not self.gone


# ---------------------------------------------------------------------------
# Names, sides, counts

def bone_base(name: str) -> str:
    """The lock's (or group's) name as bone names begin: `hair_` in front when missing, and nothing a bone name or
    its USD form cannot hold (a dot would read as the side)."""
    clean = re.sub(r"[^A-Za-z0-9_]", "_", name or "")
    return clean if clean.startswith("hair_") else "hair_" + clean


def _free(base: str, taken: set[str]) -> str:
    """`base`, or with b, c, ... z, bb, ... after it when another chain holds it."""
    if base not in taken:
        return base
    i = 1
    while True:
        n, suffix = i, ""
        while n >= 0:
            suffix = "abcdefghijklmnopqrstuvwxyz"[n % 26] + suffix
            n = n // 26 - 1
        if base + suffix not in taken:
            return base + suffix
        i += 1


def side_of(x: float, centre_x: float, unit_cm: float, band_cm: float = CENTRE_BAND_CM) -> str:
    """P8: an x (the lock's tip, `auto_side`) against the scalp's centre plane x = `centre_x`."""
    off = (float(x) - float(centre_x)) * float(unit_cm)
    if abs(off) <= band_cm * 0.5 + _EPS:
        return "x"
    return "l" if off > 0 else "r"


def auto_side(guide: Sequence[Point], centre_x: float, unit_cm: float) -> str:
    """P8's Auto: the side a lock gets when the artist set none (`Lock.side` None). The one place the rule reads the
    guide, so a change of the point it measures stays here. The TIP (the user's pick, 2026-12-14): where the lock ends
    up hanging; its root may lie on a parting at the centre while the lock falls to one side (Helen's fringe)."""
    return side_of(guide[-1][0], centre_x, unit_cm)


def _side(lock: LockGuide, centre_x: float, unit_cm: float) -> str:
    if lock.side is None:
        return auto_side(lock.guide, centre_x, unit_cm)
    if lock.side not in SIDES:
        raise ValueError(f"{lock.name}: side must be one of {', '.join(SIDES)}, not {lock.side!r}")
    return lock.side


def joint_count(length_cm: float) -> int:
    """Bones of a chain, by the handles' rule (one per ~8 cm, 4-12); the artist's handle count does not enter."""
    return logic.handle_count(length_cm)


def _taken_bases(record: RigRecord | None, pending: Iterable[RigPending] = (), own: int | None = None) -> set[str]:
    """Bases a chain may not take: every chain's (gone ones too), every one renamed away (anim may have keyed it)
    and every pending one. `own`: the lock id asking, which may take back what was its own."""
    out = {p.name for p in pending}
    if record is not None:
        for e in record.locks:
            if e.lock_id != own:
                out.add(e.name)
                out |= {_unkey(r[0])[0] for r in e.renames}
    return out


# ---------------------------------------------------------------------------
# Roll (P15) and placement

def _unit(v) -> np.ndarray | None:
    v = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else None


def _square_to(v, y: np.ndarray) -> np.ndarray | None:
    u = _unit(v)
    return None if u is None else _unit(u - y * float(np.dot(u, y)))


def _tuple(v) -> Point:
    return (float(v[0]), float(v[1]), float(v[2]))


def roll_frame(tangent, depth, ref) -> tuple[Point, Point, Point]:
    """(X, Y, Z) of a joint: Y along `tangent`, Z the lock's `depth` axis square to Y, turned to the side of `ref`
    (the first joint's: outward, or the side of the publish before; a later joint's: the Z before it), X = Y x Z. A depth
    axis along the bone gives way to `ref`."""
    y = _unit(tangent)
    if y is None:
        raise ValueError("roll_frame needs a tangent with a length")
    z = _square_to(depth, y)
    if z is not None:
        if float(np.dot(np.asarray(depth, dtype=float), np.asarray(ref, dtype=float))) < 0:
            z = -z
    else:
        z = _square_to(ref, y)
        if z is None:
            z = _square_to(np.eye(3)[int(np.argmin(np.abs(y)))], y)
    return _tuple(np.cross(y, z)), _tuple(y), _tuple(z)


def _checked(lock: LockGuide) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(points, depth axes, arc lengths) of a lock's guide, or ValueError naming the lock."""
    try:
        P = np.asarray(lock.guide, dtype=float).reshape(-1, 3)
        D = np.asarray(lock.depth, dtype=float).reshape(-1, 3)
    except (TypeError, ValueError):
        raise ValueError(f"{lock.name}: the guide and depth axes must be lists of 3D points") from None
    if len(P) < 2 or len(D) != len(P) or not (np.isfinite(P).all() and np.isfinite(D).all()):
        raise ValueError(f"{lock.name}: the guide needs 2 or more finite points with a depth axis each")
    S = logic.arc_lengths(P)
    if not S[-1] > 0:
        raise ValueError(f"{lock.name}: its guide has no length")
    return P, D, S


def _tangents(J: np.ndarray, P: np.ndarray) -> list[np.ndarray]:
    """Each joint's bone direction (the end joint keeps the last bone's)."""
    last = _unit(P[1] - P[0])
    if last is None:
        last = _unit(P[-1] - P[0])
    if last is None:
        last = np.array((0.0, -1.0, 0.0))
    out = []
    for k in range(len(J) - 1):
        t = _unit(J[k + 1] - J[k])
        last = last if t is None else t
        out.append(last)
    return out + [last]


def _carried(z, old: np.ndarray, new: np.ndarray) -> np.ndarray:
    """`z` turned by the shortest turn that takes the direction `old` to `new` (both unit), so a side stays the
    same side of a bone that moved. A bone turned right round turns about `z`."""
    z = np.asarray(z, dtype=float)
    v, c = np.cross(old, new), float(np.dot(old, new))
    if c < -1.0 + 1e-6:
        return z
    return z * c + np.cross(v, z) + v * float(np.dot(v, z)) / (1.0 + c)


def _place(lock: LockGuide, count: int, before: RigLock | None = None):
    """(joints, zaxes, depth axis at the root) of `count` bones at equal arc length on the guide. The first joint's
    Z takes the side it had in the publish `before`, carried with the bone; None = first publish, outward."""
    P, D, S = _checked(lock)
    s = np.linspace(0.0, S[-1], count + 1)
    J = logic.at_lengths(P, s)
    depth = np.stack([np.interp(s, S, D[:, i]) for i in range(3)], axis=1)
    tangents = _tangents(J, P)
    if before is None:
        ref = lock.outward
    else:
        old = np.asarray(before.rest_points(), dtype=float)
        ref = _carried(before.zaxis_rows()[0], _tangents(old, old)[0], tangents[0])
    zaxes: list[Point] = []
    for y, d in zip(tangents, depth):
        _, _, z = roll_frame(y, d, ref)
        zaxes.append(z)
        ref = z
    return [_tuple(p) for p in J], zaxes, _tuple(depth[0])


# ---------------------------------------------------------------------------
# Rename bones

class NothingToRename(ValueError):
    """Rename bones has nothing to do on a lock: no published bones, or they are named that already."""


def rename_bones(record: RigRecord | None, pending: Sequence[RigPending], lock: LockGuide, *,
                 centre_x: float, unit_cm: float) -> list[RigPending]:
    """The "Rename bones" command on one lock: its chain's names derived again from the lock's name and side as they
    are now, carried out by the next publish. Returns the new pending list (`pending` is left alone).
    `NothingToRename` when the lock has no published bones, or they are named that already."""
    entry = None if record is None else record.entry(lock.lock_id)
    if entry is None or entry.gone:
        raise NothingToRename(f"{lock.name} has no bones published: they take its name at the next publish")
    others = [p for p in pending if p.lock_id != lock.lock_id]
    _checked(lock)
    side = _side(lock, centre_x, unit_cm)
    base = _free(bone_base(lock.name), _taken_bases(record, others, own=lock.lock_id))
    if (base, side) == (entry.name, entry.side):
        if len(others) != len(pending):         # named back: the pending rename is dropped
            return others
        raise NothingToRename(f"{lock.name}: its bones are already named {entry.name}, side {entry.side}")
    return others + [RigPending(lock.lock_id, base, side)]


def rename_plan(record: RigRecord | None, pending: Sequence[RigPending], locks: Sequence[LockGuide], *,
                centre_x: float, unit_cm: float) -> tuple[list[RigPending], dict[str, list[int]]]:
    """Rename bones on several locks, one after the other: (the new pending list, the lock ids by what happens).
    "rename": takes new names at the next publish. "cancel": named back, a waiting rename is dropped. "same": nothing
    to do (no published bones, already named so, or already waiting to be)."""
    out: dict[str, list[int]] = {"rename": [], "cancel": [], "same": []}
    now = list(pending)
    for lock in locks:
        old = next((p for p in now if p.lock_id == lock.lock_id), None)
        try:
            after = rename_bones(record, now, lock, centre_x=centre_x, unit_cm=unit_cm)
        except NothingToRename:
            out["same"].append(lock.lock_id)
            continue
        new = next((p for p in after if p.lock_id == lock.lock_id), None)
        out["cancel" if new is None else "same" if new == old else "rename"].append(lock.lock_id)
        now = after
    return now, out


def rename_pairs(old: str, new: str, joints: int) -> list[tuple[str, str]]:
    """(old name, new name) of every bone a rename (`RigLock.renames` entry: old / new "base.side") touched:
    controls, deform bones, end joint."""
    def all_names(key):
        base, side = _unkey(key)
        n = logic.bone_names(base, joints, side)
        return n["control"] + n["deform"] + [n["end"]]
    return list(zip(all_names(old), all_names(new)))


# ---------------------------------------------------------------------------
# Freeze and re-place

def _copy(record: RigRecord) -> RigRecord:
    """A deep copy, read back as the scene would (a record before W3 has no chain yet: not refused here)."""
    return model.clean_rig(json.loads(json.dumps(asdict(record))))


def next_record(previous: RigRecord | None, locks: Sequence[LockGuide], *, version: str, unit_cm: float,
                centre_x: float, root: Point, pending: Sequence[RigPending] = (),
                moved: dict[int, int] | None = None) -> tuple[RigRecord, Summary]:
    """The record publish `version` writes, from the last one (None: the first) and the locks as they are now, and
    the pre-publish summary. Pure: `previous` is not changed, so the panel can call it to show the list.

    A chain follows its lock id; `moved` {old id: new id} follows a missing lock reassigned to another. Kept chains
    keep names, count, side, slot, R, S and Z side. A chain whose lock is not there (or excluded) is gone and stays.
    A new chain takes its lock's `slot` (the provisional one of `logic.rig_layout`), or the record's next, and the
    record's `slot_high` passes it (frozen). `root` is where `c_hair_root.x` sits; `centre_x` the scalp's centre
    plane."""
    if previous is not None and previous.unit_cm and abs(previous.unit_cm - unit_cm) > 1e-9:
        raise ValueError(f"the rig was published with {previous.unit_cm:g} cm a unit, the scene has {unit_cm:g}: "
                         "the unit must not change")
    ids = [lk.lock_id for lk in locks]
    if len(set(ids)) != len(ids):
        raise ValueError("a lock is given twice")
    live = {lk.lock_id: lk for lk in locks if not lk.excluded}
    rec = _copy(previous) if previous is not None else RigRecord()
    rec.version, rec.unit_cm, rec.root = version, float(unit_cm), list(_tuple(root))
    for entry in rec.locks:
        entry.lock_id = (moved or {}).get(entry.lock_id, entry.lock_id)
    if len({e.lock_id for e in rec.locks}) != len(rec.locks):
        raise ValueError("a chain was moved onto a lock that has one already")
    summary = Summary()
    asked = {p.lock_id: p for p in pending}

    for entry in rec.locks:
        lock = live.get(entry.lock_id)
        if lock is None:
            (summary.still_gone if entry.gone else summary.gone).append((entry.lock_id, entry.lock_name))
            entry.gone = True
            continue
        entry.gone = False
        entry.lock_name, entry.group = lock.name, lock.group
        rename = asked.get(entry.lock_id)
        if rename is not None and (rename.name, rename.side) != (entry.name, entry.side):
            if rename.name in _taken_bases(rec, own=entry.lock_id):
                raise ValueError(f"{lock.name}: another chain holds the bone name {rename.name}")
            entry.renames.append([_key(entry.name, entry.side), _key(rename.name, rename.side), version])
            entry.name, entry.side = rename.name, rename.side
            summary.renamed.append((entry.lock_id, lock.name))
        else:
            summary.frozen.append((entry.lock_id, lock.name))
        joints, zaxes, depth = _place(lock, entry.joints, entry if entry.zaxes else None)
        entry.rest, entry.zaxes = model.rig_numbers(joints), model.rig_numbers(zaxes)
        if not any(entry.depth_first):          # a record from before W3 (W2's check): frozen now
            entry.depth_first = list(depth)
        if float(np.dot(depth, entry.depth_first)) < 0:
            summary.turned.append(RollKept(entry.lock_id, lock.name, entry.first_version))
        bone_cm = float(logic.arc_lengths(np.asarray(lock.guide, dtype=float))[-1]) * unit_cm / entry.joints
        if not entry.first_bone_cm:
            entry.first_bone_cm = bone_cm
        if bone_cm > LONG_BONE_FACTOR * entry.first_bone_cm + 1e-6:
            summary.long.append(LongBone(entry.lock_id, lock.name, bone_cm, entry.first_bone_cm))

    have = {e.lock_id for e in rec.locks}
    taken = _taken_bases(rec)
    used = {e.slot for e in rec.locks if e.slot >= 0}
    for lock in sorted(locks, key=lambda lk: lk.lock_id):
        if lock.excluded or lock.lock_id in have:
            continue
        _, _, S = _checked(lock)
        length_cm = float(S[-1]) * unit_cm
        count = joint_count(length_cm)
        joints, zaxes, depth = _place(lock, count)
        base = _free(bone_base(lock.name), taken)
        taken.add(base)
        slot = int(lock.slot) if lock.slot >= 0 else rec.next_slot()
        if slot in used:
            raise ValueError(f"{lock.name}: two chains have the same slot {slot}")
        if slot <= rec.slot_high and previous is not None:
            raise ValueError(f"{lock.name}: slot {slot} was given before and is never given again")
        used.add(slot)
        rec.slot_high = max(rec.slot_high, slot)
        rec.locks.append(RigLock(
            lock_id=lock.lock_id, slot=slot, side=_side(lock, centre_x, unit_cm), name=base, group=lock.group,
            joints=count, rings=int(lock.rings), sides=int(lock.sides), first_version=version,
            lock_name=lock.name, first_bone_cm=length_cm / count, rest=model.rig_numbers(joints),
            zaxes=model.rig_numbers(zaxes), depth_first=list(depth)))
        summary.new.append((lock.lock_id, lock.name))

    _place_groups(rec, live)
    return rec, summary


def _place_groups(rec: RigRecord, live: dict[int, LockGuide]) -> None:
    """A bone for every group a chain is in, at the centre of its live chains' roots. A group bone once published
    stays (anim may have keyed it), where it was when it has no live chain."""
    names = {g.group_id: g.name for g in rec.groups}
    taken = {n[len("c_"):-len("_grp.x")] for n in names.values()}
    for entry in rec.locks:
        gid = entry.group
        if not gid or gid in names or entry.gone:
            continue
        lock = live[entry.lock_id]
        base = _free(bone_base(lock.group_name or gid), taken)
        taken.add(base)
        names[gid] = f"c_{base}_grp.x"
        rec.groups.append(RigGroup(gid, names[gid], list(entry.rest_points()[0])))
    for group in rec.groups:
        roots = [e.rest_points()[0] for e in rec.locks if e.group == group.group_id and not e.gone]
        if roots:
            group.position = list(_tuple(np.mean(np.asarray(roots), axis=0)))


# ---------------------------------------------------------------------------
# The hierarchy as data

def hierarchy(record: RigRecord) -> list[Bone]:
    """Every bone, parents first: the root, the group bones, then per chain its controls (a chain), its deform bones
    (each under its control) and its end joint. Root and group bones are not turned."""
    bones = [Bone(ROOT_BONE, None, _tuple(record.root), IDENTITY, "root")]
    group_names = {}
    for g in record.groups:
        group_names[g.group_id] = g.name
        bones.append(Bone(g.name, ROOT_BONE, _tuple(g.position), IDENTITY, "group"))
    for entry in record.locks:
        joints = entry.rest_points()
        J = np.asarray(joints, dtype=float)
        tangents = _tangents(J, J)
        axes = [roll_frame(y, z, z) for y, z in zip(tangents, entry.zaxis_rows())]
        names = entry.bones()
        controls, deform = names["control"], names["deform"]
        parent = group_names.get(entry.group, ROOT_BONE)
        for i, name in enumerate(controls):
            bones.append(Bone(name, parent, joints[i], axes[i], "control", entry.lock_id, entry.gone))
            parent = name
        for i, name in enumerate(deform):
            bones.append(Bone(name, controls[i], joints[i], axes[i], "deform", entry.lock_id, entry.gone))
        bones.append(Bone(names["end"], deform[-1], joints[-1], axes[-1], "end", entry.lock_id, entry.gone))
    return bones


# ---------------------------------------------------------------------------
# What the network reads (W3's network half): pure, so the two-process check and pytest see the same numbers

def ring_weights(rings: int, joints: int) -> list[tuple[tuple[int, float], ...]]:
    """Each rig-mesh ring's skin weights (plan 5.3), ring 0 at the root: ((deform bone index, weight), ...). Rings sit
    at equal arc length along the spine as the joints do, so ring r lies at r / (R - 1) x N joints; it is weighted to
    the deform bones whose joints lie around it, linearly; past the last deform joint (towards the end joint, which
    carries no weight) it is the last bone's alone. Caps take the ring they close."""
    if rings < 2 or joints < 1:
        raise ValueError(f"{rings} rings, {joints} joints")
    out = []
    for r in range(rings):
        x = r * joints / (rings - 1)
        j = min(int(math.floor(x + 1e-9)), joints - 1)
        t = x - j
        if j + 1 < joints and t > 1e-9:
            out.append(((j, 1.0 - t), (j + 1, t)))
        else:
            out.append(((j, 1.0),))
    return out


def scalp_place(points) -> tuple[float, Point]:
    """(centre_x, root): where the head's centre plane is (P8) and `c_hair_root.x` sits, from the rest scalp: the
    centre of its bounding box (the 077 lead's "chosen by W3's network half"; the rigger parents the root to the head
    bone, so only its place at rest is ours)."""
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    if not len(P) or not np.isfinite(P).all():
        raise ValueError("the scalp has no finite points")
    c = (P.min(axis=0) + P.max(axis=0)) * 0.5
    return float(c[0]), _tuple(c)


def depth_along(guide, ring_depths) -> list[Point]:
    """The depth axis at each guide point, from the rig mesh's rings (ring r at arc fraction r / (R - 1); its depth
    axis side S/4 minus the ring's centre, so the tilt counts), each component linear between rings."""
    G = np.asarray(guide, dtype=float).reshape(-1, 3)
    D = np.asarray(ring_depths, dtype=float).reshape(-1, 3)
    S = logic.arc_lengths(G)
    f = S / S[-1] if S[-1] > 0 else np.zeros(len(G))
    rf = np.linspace(0.0, 1.0, len(D))
    return [_tuple(v) for v in np.stack([np.interp(f, rf, D[:, i]) for i in range(3)], axis=1)]


# ---------------------------------------------------------------------------
# rig_map.json: the record as the scene keeps it (`model.RigRecord`), with the schema and every chain's names
# spelled out for readers without MonoFX (W4b's import, the shot)

def to_json(record: RigRecord) -> str:
    raw = asdict(record)
    for entry, out in zip(record.locks, raw["locks"]):
        out["names"] = entry.bones()
    return json.dumps(dict(raw, schema=RIG_MAP_VERSION, root_name=ROOT_BONE), indent=1, allow_nan=False,
                      sort_keys=True)


def chains_view(record: RigRecord) -> list[dict]:
    """Every chain as W4b's Blender import reads it (`hair_rig_import_logic.gone_bones`): lock id, the bones' base and
    side, gone, and the names as "controls" / "deform" / "end"."""
    out = []
    for e in record.locks:
        names = e.bones()
        out.append({"lock_id": e.lock_id, "name": e.name, "side": e.side, "gone": bool(e.gone),
                    "names": {"controls": names["control"], "deform": names["deform"], "end": names["end"]}})
    return out


def rig_map_text(record: RigRecord, point_table: dict | None = None) -> str:
    """`_grooming/rig_map.json` as Publish writes it (W4): the record (`to_json`), `chains` for readers without
    MonoFX (W4b's import reads `gone` there), and the rig mesh's point-order table (`shot.point_table`, keyed by mesh
    name) when given. `from_json` reads the record back and leaves the other two to their readers."""
    raw = json.loads(to_json(record))
    raw["chains"] = chains_view(record)
    if point_table is not None:
        raw["point_table"] = point_table
    return json.dumps(raw, indent=1, allow_nan=False, sort_keys=True)


def point_table_of(text: str) -> dict | None:
    """The point-order table a `rig_map.json` holds (W5's fallback match), None for one written before W4."""
    table = json.loads(text).get("point_table")
    return table if isinstance(table, dict) else None


def from_json(text: str) -> RigRecord:
    """The record of a `rig_map.json`. It holds the frozen names, so one that does not add up is refused, never
    repaired: ValueError."""
    try:
        raw = json.loads(text)
        if not isinstance(raw, dict):
            raise ValueError("not a record")
        raw.pop("point_table", None)
        chains = raw.pop("chains", None)
        schema = int(raw.pop("schema"))
        if schema > RIG_MAP_VERSION:
            raise ValueError(f"made by a newer MonoFX (schema {schema}): update MonoFX")
        if raw.pop("root_name", ROOT_BONE) != ROOT_BONE:
            raise ValueError("the root bone's name")
        names = []
        for e in raw["locks"]:
            names.append(e.pop("names"))
        record = model.clean_rig(raw)
        for entry, want in zip(record.locks, names):
            if entry.joints < 1 or len(entry.rest_points()) != entry.joints + 1 \
                    or len(entry.zaxis_rows()) != entry.joints + 1:
                raise ValueError(f"{entry.lock_name}: {entry.joints} bones do not match its joints")
            if want != entry.bones():
                raise ValueError(f"{entry.lock_name}: its bone names do not match its base, side and count")
        if chains is not None and chains != chains_view(record):
            raise ValueError("its chains do not match its record")
        return record
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"{RIG_MAP_NAME} cannot be read: {e}") from None


def last_rig_map(publish_dir: str) -> RigRecord | None:
    """The record of the newest publish under `publish_dir` (the folder of the vNNN folders) that holds one, or
    None when none does. The newest one unreadable raises (ValueError naming its version): an older one is not the
    truth."""
    try:
        entries = os.listdir(publish_dir)
    except FileNotFoundError:
        return None
    versions = sorted(((int(m.group(1)), name) for name in entries if (m := _VERSION_RE.match(name))), reverse=True)
    for _, name in versions:
        path = os.path.join(publish_dir, name, config.TOOL_DATA_DIR, RIG_MAP_NAME)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                return from_json(fh.read())
        except ValueError as e:
            raise ValueError(f"{name}: {e}") from None
    return None


# ---------------------------------------------------------------------------
# W4: whether a publish writes the hair rig

def publish_has_rig(copy: RigRecord | None, excluded: Sequence[bool]) -> bool:
    """Whether Publish writes the rig's three files: a lock that grows a chain (`excluded`: each lock's flag), or a
    record to carry on (its chains stay, gone ones too). A groom with neither (no locks, never rigged) publishes
    exactly the files it did before W4: an empty skeleton would be no rig at all."""
    return copy is not None or any(not x for x in excluded)


# ---------------------------------------------------------------------------
# P2: the scene's copy against the last publish

def _version_number(version: str) -> int | None:
    m = _VERSION_RE.match(version or "")
    return int(m.group(1)) if m else None


@dataclass
class Adoption:
    """The last publish's record taken into a scene that has no copy of it, or an older one (W8 F1: one undo after
    Publish, or the scene reopened as last saved, left the copy behind and P2 refused every publish after).

    `record` is the published record itself, never changed: P2 compares the copy with it byte for byte. `auto` when
    every chain still live in it finds its lock in the scene by lock id with the lock name it was published with:
    Publish takes it without asking. Else `missing` (no lock with that id) and `renamed` (the id is there under
    another name, maybe another lock) stop it until the artist says "Use vNNN's bone names": a missing lock's chain
    is then gone (W3), a renamed one keeps its bones' names as any renamed lock does."""
    record: RigRecord
    pending: list[RigPending]
    missing: list[str] = field(default_factory=list)     # lock names as published
    renamed: list[tuple[str, str]] = field(default_factory=list)    # (published lock name, the scene's)

    @property
    def version(self) -> str:
        return self.record.version

    @property
    def auto(self) -> bool:
        return not self.missing and not self.renamed

    def done_text(self) -> str:
        """The result line once taken."""
        text = f"took {self.version}'s bone names from its publish"
        if self.missing:
            text += (f"; {len(self.missing)} of its chains have no lock here and go at the next publish "
                     f"({logic.names_text(self.missing)})")
        if self.renamed:
            text += f"; {len(self.renamed)} kept by lock id under another name ({self._renamed_text()})"
        return text

    def _renamed_text(self) -> str:
        return logic.names_text([f"{old} now {new}" for old, new in self.renamed])

    def ask_text(self) -> str:
        """Why it was not taken by itself, and the way on."""
        parts = []
        if self.missing:
            parts.append(f"{len(self.missing)} of its chains have no lock here ({logic.names_text(self.missing)})")
        if self.renamed:
            parts.append(f"{len(self.renamed)} of its chains have their lock id under another name "
                         f"({self._renamed_text()})")
        return (f"{self.version} has a hair rig and this scene has no copy of it: {'; '.join(parts)}. "
                f"Use {self.version}'s bone names to go on: the others keep theirs, chains without a lock go")


def adoption(copy: RigRecord | None, pending: Sequence[RigPending], published: RigRecord | None,
             locks: Sequence[tuple[int, str]]) -> Adoption | None:
    """The publish's record for a scene whose copy is missing or older (`locks`: the scene's (id, name), excluded
    ones too), or None when there is nothing to take: no publish with a record, the copy is it already, or the copy
    is as new or newer (a copy that differs at the same version, or one ahead of the folder, stays P2's refusal:
    taking the folder's would undo what the scene says was published). Pending renames the record already holds
    are dropped; the others stay pending."""
    if published is None or copy == published:
        return None
    if copy is not None:
        have, newest = _version_number(copy.version), _version_number(published.version)
        if have is None or newest is None or have >= newest:
            return None
    names = {int(i): n for i, n in locks}
    missing: list[str] = []
    renamed: list[tuple[str, str]] = []
    for entry in published.locks:
        if entry.gone:
            continue                    # gone already: comes back with its names if its lock does (W3)
        if entry.lock_id not in names:
            missing.append(entry.lock_name or f"lock {entry.lock_id}")
        elif names[entry.lock_id] != entry.lock_name:
            renamed.append((entry.lock_name or f"lock {entry.lock_id}", names[entry.lock_id]))
    keep = []
    for p in pending:
        e = published.entry(p.lock_id)
        if e is not None and (e.name, e.side) == (p.name, p.side):
            continue
        keep.append(p)
    return Adoption(record=_copy(published), pending=keep, missing=missing, renamed=renamed)


def publish_refusal(copy: RigRecord | None, published: RigRecord | None) -> str:
    """"" when Publish may go on: the scene's copy equals the last publish's record (or neither exists). Else the
    line that says why not."""
    if copy is None and published is None:
        return ""
    if copy is None:
        return (f"Publish refused: {published.version} has a hair rig and this scene has no copy of it, "
                "so its bone names could change")
    if published is None:
        return (f"Publish refused: this scene has the rig of {copy.version} and there is no publish with a "
                f"{RIG_MAP_NAME} to compare it with")
    if copy == published:
        return ""
    if copy.version != published.version:
        return (f"Publish refused: this scene's rig is from {copy.version}, the last publish is "
                f"{published.version}")
    ids = [e.lock_id for e in published.locks] + [e.lock_id for e in copy.locks if published.entry(e.lock_id) is None]
    differ = [(published.entry(i) or copy.entry(i)).lock_name for i in ids if copy.entry(i) != published.entry(i)]
    what = logic.names_text(differ) if differ else "the root, group bones or rename list"
    return f"Publish refused: this scene's rig differs from {published.version} ({what})"
