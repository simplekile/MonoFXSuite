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

from tools.fx.grooming import config, logic

RIG_MAP_VERSION = 1
RIG_MAP_NAME = "rig_map.json"
ROOT_BONE = "c_hair_root.x"
SIDES = ("l", "r", "x")
CENTRE_BAND_CM = 1.0        # P8: the centre band's whole width, |x - centre| <= half of it is ".x"
LONG_BONE_FACTOR = 2.0      # P14: warn when a bone is over this many times its first length
IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))      # rows X, Y, Z
_EPS = 1e-9
_VERSION_RE = re.compile(r"^v(\d+)$", re.IGNORECASE)

Point = tuple[float, float, float]


# ---------------------------------------------------------------------------
# The record. TO REPLACE with `model.RigRecord` (W1a, session 083) once its commit exists: no such commit on
# 2026-12-07. The JSON of `to_json` is what the publish holds; keep its keys when swapping the classes.

@dataclass
class Chain:
    lock_id: int
    lock_name: str              # the lock's name at the latest publish (the bones may keep an older one)
    base: str                   # bone names without number and side, frozen
    side: str                   # "l" | "r" | "x", frozen
    count: int                  # deform bones (and controls), frozen
    slot: int                   # the rig mesh's `groom_id` cell (W2), frozen; -1 = none given
    rings: int                  # rig mesh R, frozen
    sides: int                  # rig mesh S, frozen
    first_version: str
    first_bone_cm: float        # one bone's length at the first publish (P14)
    group: str                  # group id, "" = none
    joints: list[Point]         # count + 1 rest places, the last one the end joint
    zaxes: list[Point]          # count + 1 Z axes (P15)
    depth_first: Point          # the lock's depth axis at the root at the first publish, as given (no fixed sign)
    gone: bool = False          # its lock is deleted or excluded (P10): kept at its last rest, unweighted
    points: list[int] | None = None     # the rig mesh's point-order table (filled by the export, W4)

    def deform_names(self) -> list[str]:
        return [f"{self.base}_{i:02d}.{self.side}" for i in range(1, self.count + 1)]

    def control_names(self) -> list[str]:
        return ["c_" + n for n in self.deform_names()]

    def end_name(self) -> str:
        return f"{self.base}_end.{self.side}"


@dataclass
class GroupBone:
    group_id: str
    name: str                   # frozen by group id
    position: Point             # the centre of its live chains' roots


@dataclass
class Rename:
    """One "Rename bones" the publish `version` carried out."""
    lock_id: int
    old_base: str
    old_side: str
    new_base: str
    new_side: str
    version: str


@dataclass
class RigRecord:
    version: str                # the publish that wrote it
    unit_cm: float
    root: Point                 # `c_hair_root.x`
    chains: list[Chain] = field(default_factory=list)       # in the order first published
    groups: list[GroupBone] = field(default_factory=list)
    renames: list[Rename] = field(default_factory=list)     # every one so far, oldest first

    def chain(self, lock_id: int) -> Chain | None:
        return next((c for c in self.chains if c.lock_id == lock_id), None)


@dataclass
class PendingRename:
    """"Rename bones" asked in the scene and not published yet. Kept beside the scene's copy of the record, not in
    it, so the copy still equals the last publish (P2)."""
    lock_id: int
    base: str
    side: str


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


def side_of(root_x: float, centre_x: float, unit_cm: float, band_cm: float = CENTRE_BAND_CM) -> str:
    """P8: the root against the scalp's centre plane x = `centre_x`."""
    off = (float(root_x) - float(centre_x)) * float(unit_cm)
    if abs(off) <= band_cm * 0.5 + _EPS:
        return "x"
    return "l" if off > 0 else "r"


def _side(lock: LockGuide, centre_x: float, unit_cm: float) -> str:
    if lock.side is None:
        return side_of(lock.guide[0][0], centre_x, unit_cm)
    if lock.side not in SIDES:
        raise ValueError(f"{lock.name}: side must be one of {', '.join(SIDES)}, not {lock.side!r}")
    return lock.side


def joint_count(length_cm: float) -> int:
    """Bones of a chain, by the handles' rule (one per ~8 cm, 4-12); the artist's handle count does not enter."""
    return logic.handle_count(length_cm)


def _taken_bases(record: RigRecord | None, pending: Iterable[PendingRename] = (), own: int | None = None) -> set[str]:
    """Bases a chain may not take: every chain's (gone ones too), every one renamed away (anim may have keyed it)
    and every pending one. `own`: the lock id asking, which may take back what was its own."""
    out = {p.base for p in pending}
    if record is not None:
        out |= {c.base for c in record.chains if c.lock_id != own}
        out |= {r.old_base for r in record.renames if r.lock_id != own}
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


def _place(lock: LockGuide, count: int, before: Chain | None = None):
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
        old = np.asarray(before.joints, dtype=float)
        ref = _carried(before.zaxes[0], _tangents(old, old)[0], tangents[0])
    zaxes: list[Point] = []
    for y, d in zip(tangents, depth):
        _, _, z = roll_frame(y, d, ref)
        zaxes.append(z)
        ref = z
    return [_tuple(p) for p in J], zaxes, _tuple(depth[0])


# ---------------------------------------------------------------------------
# Rename bones

def rename_bones(record: RigRecord | None, pending: Sequence[PendingRename], lock: LockGuide, *,
                 centre_x: float, unit_cm: float) -> list[PendingRename]:
    """The "Rename bones" command on one lock: its chain's names derived again from the lock's name and side as they
    are now, carried out by the next publish. Returns the new pending list (`pending` is left alone). ValueError when
    the lock has no published bones, or they are named that already."""
    chain = None if record is None else record.chain(lock.lock_id)
    if chain is None or chain.gone:
        raise ValueError(f"{lock.name} has no bones published: they take its name at the next publish")
    others = [p for p in pending if p.lock_id != lock.lock_id]
    _checked(lock)
    side = _side(lock, centre_x, unit_cm)
    base = _free(bone_base(lock.name), _taken_bases(record, others, own=lock.lock_id))
    if (base, side) == (chain.base, chain.side):
        if len(others) != len(pending):         # named back: the pending rename is dropped
            return others
        raise ValueError(f"{lock.name}: its bones are already named {chain.base}, side {chain.side}")
    return others + [PendingRename(lock.lock_id, base, side)]


def rename_pairs(entry: Rename, count: int) -> list[tuple[str, str]]:
    """(old name, new name) of every bone a rename touched: controls, deform bones, end joint."""
    def all_names(base, side):
        c = Chain(0, "", base, side, count, -1, 0, 0, "", 0.0, "", [], [], (0, 0, 0))
        return c.control_names() + c.deform_names() + [c.end_name()]
    return list(zip(all_names(entry.old_base, entry.old_side), all_names(entry.new_base, entry.new_side)))


# ---------------------------------------------------------------------------
# Freeze and re-place

def _copy(record: RigRecord) -> RigRecord:
    return from_json(to_json(record))


def next_record(previous: RigRecord | None, locks: Sequence[LockGuide], *, version: str, unit_cm: float,
                centre_x: float, root: Point, pending: Sequence[PendingRename] = (),
                moved: dict[int, int] | None = None) -> tuple[RigRecord, Summary]:
    """The record publish `version` writes, from the last one (None: the first) and the locks as they are now, and
    the pre-publish summary. Pure: `previous` is not changed, so the panel can call it to show the list.

    A chain follows its lock id; `moved` {old id: new id} follows a missing lock reassigned to another. Kept chains
    keep names, count, side, slot, R, S and Z side. A chain whose lock is not there (or excluded) is gone and stays.
    `root` is where `c_hair_root.x` sits; `centre_x` the scalp's centre plane."""
    if previous is not None and abs(previous.unit_cm - unit_cm) > 1e-9:
        raise ValueError(f"the rig was published with {previous.unit_cm:g} cm a unit, the scene has {unit_cm:g}: "
                         "the unit must not change")
    ids = [lk.lock_id for lk in locks]
    if len(set(ids)) != len(ids):
        raise ValueError("a lock is given twice")
    live = {lk.lock_id: lk for lk in locks if not lk.excluded}
    old = _copy(previous) if previous is not None else None
    rec = RigRecord(version=version, unit_cm=float(unit_cm), root=_tuple(root))
    if old is not None:
        rec.chains, rec.groups, rec.renames = old.chains, old.groups, old.renames
        for item in rec.chains + rec.renames:
            item.lock_id = (moved or {}).get(item.lock_id, item.lock_id)
        if len({c.lock_id for c in rec.chains}) != len(rec.chains):
            raise ValueError("a chain was moved onto a lock that has one already")
    summary = Summary()
    asked = {p.lock_id: p for p in pending}

    for chain in rec.chains:
        lock = live.get(chain.lock_id)
        if lock is None:
            (summary.still_gone if chain.gone else summary.gone).append((chain.lock_id, chain.lock_name))
            chain.gone = True
            continue
        chain.gone = False
        chain.lock_name, chain.group = lock.name, lock.group
        rename = asked.get(chain.lock_id)
        if rename is not None and (rename.base, rename.side) != (chain.base, chain.side):
            if rename.base in _taken_bases(rec, own=chain.lock_id):
                raise ValueError(f"{lock.name}: another chain holds the bone name {rename.base}")
            rec.renames.append(Rename(chain.lock_id, chain.base, chain.side, rename.base, rename.side, version))
            chain.base, chain.side = rename.base, rename.side
            summary.renamed.append((chain.lock_id, lock.name))
        else:
            summary.frozen.append((chain.lock_id, lock.name))
        chain.joints, chain.zaxes, depth = _place(lock, chain.count, chain)
        if float(np.dot(depth, chain.depth_first)) < 0:
            summary.turned.append(RollKept(chain.lock_id, lock.name, chain.first_version))
        bone_cm = float(logic.arc_lengths(np.asarray(lock.guide, dtype=float))[-1]) * unit_cm / chain.count
        if bone_cm > LONG_BONE_FACTOR * chain.first_bone_cm + 1e-6:
            summary.long.append(LongBone(chain.lock_id, lock.name, bone_cm, chain.first_bone_cm))

    have = {c.lock_id for c in rec.chains}
    taken = _taken_bases(rec)
    for lock in locks:
        if lock.excluded or lock.lock_id in have:
            continue
        _, _, S = _checked(lock)
        length_cm = float(S[-1]) * unit_cm
        count = joint_count(length_cm)
        joints, zaxes, depth = _place(lock, count)
        base = _free(bone_base(lock.name), taken)
        taken.add(base)
        rec.chains.append(Chain(
            lock_id=lock.lock_id, lock_name=lock.name, base=base, side=_side(lock, centre_x, unit_cm), count=count,
            slot=lock.slot, rings=lock.rings, sides=lock.sides, first_version=version,
            first_bone_cm=length_cm / count, group=lock.group, joints=joints, zaxes=zaxes, depth_first=depth))
        summary.new.append((lock.lock_id, lock.name))

    slots = [c.slot for c in rec.chains if c.slot >= 0]
    if len(set(slots)) != len(slots):
        raise ValueError("two chains have the same slot")
    _place_groups(rec, live)
    return rec, summary


def _place_groups(rec: RigRecord, live: dict[int, LockGuide]) -> None:
    """A bone for every group a chain is in, at the centre of its live chains' roots. A group bone once published
    stays (anim may have keyed it), where it was when it has no live chain."""
    names = {g.group_id: g.name for g in rec.groups}
    taken = {n[len("c_"):-len("_grp.x")] for n in names.values()}
    for chain in rec.chains:
        gid = chain.group
        if not gid or gid in names or chain.gone:
            continue
        lock = live[chain.lock_id]
        base = _free(bone_base(lock.group_name or gid), taken)
        taken.add(base)
        names[gid] = f"c_{base}_grp.x"
        rec.groups.append(GroupBone(gid, names[gid], chain.joints[0]))
    for group in rec.groups:
        roots = [c.joints[0] for c in rec.chains if c.group == group.group_id and not c.gone]
        if roots:
            group.position = _tuple(np.mean(np.asarray(roots), axis=0))


# ---------------------------------------------------------------------------
# The hierarchy as data

def hierarchy(record: RigRecord) -> list[Bone]:
    """Every bone, parents first: the root, the group bones, then per chain its controls (a chain), its deform bones
    (each under its control) and its end joint. Root and group bones are not turned."""
    bones = [Bone(ROOT_BONE, None, record.root, IDENTITY, "root")]
    group_names = {}
    for g in record.groups:
        group_names[g.group_id] = g.name
        bones.append(Bone(g.name, ROOT_BONE, g.position, IDENTITY, "group"))
    for chain in record.chains:
        J = np.asarray(chain.joints, dtype=float)
        tangents = _tangents(J, J)
        axes = [roll_frame(y, z, z) for y, z in zip(tangents, chain.zaxes)]
        controls, deform = chain.control_names(), chain.deform_names()
        parent = group_names.get(chain.group, ROOT_BONE)
        for i, name in enumerate(controls):
            bones.append(Bone(name, parent, chain.joints[i], axes[i], "control", chain.lock_id, chain.gone))
            parent = name
        for i, name in enumerate(deform):
            bones.append(Bone(name, controls[i], chain.joints[i], axes[i], "deform", chain.lock_id, chain.gone))
        bones.append(Bone(chain.end_name(), deform[-1], chain.joints[-1], axes[-1], "end", chain.lock_id,
                          chain.gone))
    return bones


# ---------------------------------------------------------------------------
# rig_map.json

def to_json(record: RigRecord) -> str:
    chains = []
    for c in record.chains:
        raw = asdict(c)
        raw["names"] = {"controls": c.control_names(), "deform": c.deform_names(), "end": c.end_name()}
        chains.append(raw)
    return json.dumps({
        "schema": RIG_MAP_VERSION, "version": record.version, "unit_cm": record.unit_cm,
        "root": {"name": ROOT_BONE, "position": list(record.root)},
        "groups": [asdict(g) for g in record.groups],
        "chains": chains,
        "renames": [asdict(r) for r in record.renames],
    }, indent=1, allow_nan=False)


def _point(raw) -> Point:
    x, y, z = (float(v) for v in raw)
    if not all(math.isfinite(v) for v in (x, y, z)):
        raise ValueError("a point is not finite")
    return (x, y, z)


def _chain_from(raw: dict) -> Chain:
    chain = Chain(
        lock_id=int(raw["lock_id"]), lock_name=str(raw["lock_name"]), base=str(raw["base"]), side=str(raw["side"]),
        count=int(raw["count"]), slot=int(raw["slot"]), rings=int(raw["rings"]), sides=int(raw["sides"]),
        first_version=str(raw["first_version"]), first_bone_cm=float(raw["first_bone_cm"]), group=str(raw["group"]),
        joints=[_point(p) for p in raw["joints"]], zaxes=[_point(p) for p in raw["zaxes"]],
        depth_first=_point(raw["depth_first"]), gone=bool(raw["gone"]),
        points=None if raw["points"] is None else [int(i) for i in raw["points"]])
    if chain.side not in SIDES:
        raise ValueError(f"{chain.lock_name}: side {chain.side!r}")
    if chain.count < 1 or len(chain.joints) != chain.count + 1 or len(chain.zaxes) != chain.count + 1:
        raise ValueError(f"{chain.lock_name}: {chain.count} bones do not match its joints")
    names = raw["names"]
    if (names["deform"], names["controls"], names["end"]) != \
            (chain.deform_names(), chain.control_names(), chain.end_name()):
        raise ValueError(f"{chain.lock_name}: its bone names do not match its base, side and count")
    return chain


def from_json(text: str) -> RigRecord:
    """The record of a `rig_map.json`. It holds the frozen names, so one that does not add up is refused, never
    repaired: ValueError."""
    try:
        raw = json.loads(text)
        schema = int(raw["schema"])
        if schema > RIG_MAP_VERSION:
            raise ValueError(f"made by a newer MonoFX (schema {schema}): update MonoFX")
        return RigRecord(
            version=str(raw["version"]), unit_cm=float(raw["unit_cm"]), root=_point(raw["root"]["position"]),
            chains=[_chain_from(c) for c in raw["chains"]],
            groups=[GroupBone(str(g["group_id"]), str(g["name"]), _point(g["position"])) for g in raw["groups"]],
            renames=[Rename(int(r["lock_id"]), str(r["old_base"]), str(r["old_side"]), str(r["new_base"]),
                            str(r["new_side"]), str(r["version"])) for r in raw["renames"]])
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
# P2: the scene's copy against the last publish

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
    ids = [c.lock_id for c in published.chains] + [c.lock_id for c in copy.chains if published.chain(c.lock_id) is None]
    differ = [(published.chain(i) or copy.chain(i)).lock_name for i in ids if copy.chain(i) != published.chain(i)]
    what = logic.names_text(differ) if differ else "the root, group bones or rename list"
    return f"Publish refused: this scene's rig differs from {published.version} ({what})"
