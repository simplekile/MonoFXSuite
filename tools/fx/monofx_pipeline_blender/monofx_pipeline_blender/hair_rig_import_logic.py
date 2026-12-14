"""
"Import MONO hair rig": every decision that needs no Blender (grooming v0.4, wave W4b).

The numbers behind them are spikes S-SKEL and S-UV (``docs/plans/grooming_v0_4.md`` section 4):
Blender's importers guess bone lengths, its USD import names bones after the joint path (dots lost),
ROP FBX orders UV sets by name (so ``groom_id`` becomes render-active), and an export without
Convert Units or Remove Scaling from Joint Transforms lands wrong.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Mapping, Optional, Sequence

ROOT_BONE = "c_hair_root.x"
RIG_MAP_SCHEMA = 1
GROOM_ID = "groom_id"
_TEXTURE_NAMES = ("uv", "st")
_SMALLEST_HAIR_M = 0.03
_UNIT_FIX = 100.0
_SMALLEST_BONE_SHARE = 0.5

_CHAIN = re.compile(r"^(c_)?(.+)_(\d\d)\.([lrx])$")
_END = re.compile(r"_end\.[lrx]$")
_SIDE_UNDERSCORE = re.compile(r"_([lrx])$")
_VERSION_DIR = re.compile(r"^v(\d{3,})$", re.IGNORECASE)


def parse_chain(name: str) -> Optional[tuple[bool, str, int, str]]:
    """``(is control, base, index, side)`` of a chain bone name, ``None`` for any other bone."""
    m = _CHAIN.match(name)
    if m is None:
        return None
    return bool(m.group(1)), m.group(2), int(m.group(3)), m.group(4)


def is_end_bone(name: str) -> bool:
    return bool(_END.search(name))


def usd_renames(joint_paths: Sequence[str], joint_names: Sequence[str]) -> dict[str, str]:
    """``{name Blender gave: real name}``. USD joint paths cannot hold a dot; the Skeleton's
    ``jointNames`` hold the real names, else the side's dot is put back."""
    out: dict[str, str] = {}
    for i, path in enumerate(joint_paths):
        leaf = str(path).split("/")[-1]
        if i < len(joint_names):
            real = str(joint_names[i])
        else:
            real = _SIDE_UNDERSCORE.sub(r".\1", leaf)
        if real != leaf:
            out[leaf] = real
    return out


def plan_tails(heads: Mapping[str, tuple], tails: Mapping[str, tuple]) -> dict[str, tuple]:
    """``{chain bone: where its tail belongs}``: on the chain's next joint, the last on the end joint.

    When the importer dropped the end joint, the last control takes its deform twin's tail.
    """
    out: dict[str, tuple] = {}
    for name in heads:
        parsed = parse_chain(name)
        if parsed is None:
            continue
        control, base, index, side = parsed
        prefix = "c_" if control else ""
        target = heads.get(f"{prefix}{base}_{index + 1:02d}.{side}")
        if target is None:
            target = heads.get(f"{base}_end.{side}")
        if target is None and control:
            target = tails.get(f"{base}_{index:02d}.{side}")
        if target is not None:
            out[name] = target
    return out


def render_uv_name(names: Sequence[str], active: str) -> Optional[str]:
    """The map to make render-active instead of ``groom_id``; ``None`` to leave things as they are."""
    if active != GROOM_ID:
        return None
    others = [n for n in names if n != GROOM_ID]
    for wanted in _TEXTURE_NAMES:
        if wanted in others:
            return wanted
    return others[0] if others else None


def unit_factor(mesh_diagonal_m: float) -> float:
    """100 for a hair that arrived 100 times too small (written without Convert Units), else 1."""
    return _UNIT_FIX if mesh_diagonal_m < _SMALLEST_HAIR_M else 1.0


def joint_scale_fault(*, bone_diagonal: float, mesh_diagonal: float) -> bool:
    """True when the joints sit collapsed inside the hair (Remove Scaling from Joint Transforms was off)."""
    return bone_diagonal < mesh_diagonal * _SMALLEST_BONE_SHARE


def identity_bind_count(matrices: Sequence) -> int:
    """Joints whose bind transform is the identity: Houdini's unfixed UsdSkel writes that for every
    joint without weight, and Blender would build its rest pose from it."""
    count = 0
    for m in matrices:
        if all(abs(float(m[r][c]) - (1.0 if r == c else 0.0)) < 1e-9 for r in range(4) for c in range(4)):
            count += 1
    return count


def update_plan(*, old: Sequence[str], new: Sequence[str]) -> tuple[list[str], list[str], list[str]]:
    """``(kept, added, gone)`` bone names between the rig in the file and the newer publish."""
    old_set, new_set = set(old), set(new)
    return (
        [n for n in old if n in new_set],
        [n for n in new if n not in old_set],
        [n for n in old if n not in new_set],
    )


def gone_bones(rig_map_text: str) -> set[str]:
    """Controls and deform bones of the chains ``rig_map.json`` marks gone (pick P10)."""
    try:
        raw = json.loads(rig_map_text)
        if int(raw["schema"]) > RIG_MAP_SCHEMA:
            raise ValueError("rig_map.json was made by a newer MonoFX: update MonoFX")
        out: set[str] = set()
        for chain in raw["chains"]:
            if chain["gone"]:
                out.update(chain["names"]["controls"])
                out.update(chain["names"]["deform"])
        return out
    except (KeyError, TypeError) as exc:
        raise ValueError(f"rig_map.json cannot be read: {exc}") from None


def renamed_bones(rig_map_text: str) -> dict[str, str]:
    """``{old bone name: name now}`` for the controls and deform bones "Rename bones" renamed, from
    ``rig_map.json``'s record (its ``locks``; each rename is ``["base.side", "base.side", version]``)."""
    try:
        raw = json.loads(rig_map_text)
        out: dict[str, str] = {}
        for lock in raw.get("locks", []):
            now = lock.get("names") or {}
            current = [*now.get("controls", []), *now.get("deform", [])]
            for old_key, *_ in lock.get("renames", []):
                base, _, side = str(old_key).rpartition(".")
                for name in current:
                    parsed = parse_chain(name)
                    if parsed is None:
                        continue
                    control, _now_base, index, _now_side = parsed
                    was = f"{'c_' if control else ''}{base}_{index:02d}.{side}"
                    if was != name:
                        out[was] = name
        return out
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"rig_map.json cannot be read: {exc}") from None


def weights_digest(points: Sequence[Mapping[str, float]], bones: set[str]) -> str:
    """A digest of the weights on ``bones``' groups, point by point: how the import tells whether
    the rigger painted them since. Groups of other names (the rigger's own) do not count."""
    h = hashlib.sha1()
    for weights in points:
        h.update(repr(sorted((n, round(w, 4)) for n, w in weights.items()
                             if n in bones and w > 1e-4)).encode("utf-8"))
        h.update(b";")
    return h.hexdigest()


def rig_map_path(rig_file: Path) -> Path:
    return Path(rig_file).parent / "_grooming" / "rig_map.json"


def latest_rig_file(scene_path: Optional[Path]) -> Optional[Path]:
    """The newest grooming publish's rig FBX (pick P4) of the asset the .blend belongs to."""
    if scene_path is None:
        return None
    parts = list(Path(scene_path).parts)
    low = [p.casefold() for p in parts]
    if "01_assets" not in low:
        return None
    i = low.index("01_assets")
    if i + 3 >= len(parts):
        return None
    publish = Path(*parts[: i + 3]) / "04_grooming" / "publish"
    if not publish.is_dir():
        return None
    versions = []
    for child in publish.iterdir():
        m = _VERSION_DIR.match(child.name)
        if m and child.is_dir():
            versions.append((int(m.group(1)), child))
    for _, folder in sorted(versions, reverse=True):
        found = sorted(folder.glob("*_grooming_rig.fbx"))
        if found:
            return found[0]
    return None
