"""Where each lock's hair sits in a groom USD: /Groom/<group>/<lock>, for Publish and a shot's cache alike (no hou).

Lookdev binds a material on the group and a lock may override it, so the two prims are names the artist sees, made
valid for USD. One rule for both files, or a material bound on the asset's groom binds nothing in the shot.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable

from tools.fx.grooming import config

ROOT = "/Groom"                 # the MonoFX Loader's GROOM_ROOT: outside Geo, where lookdev binds hair
NO_GROUP = "no_group"           # the group prim of the locks in no group: one prim to bind them all on
ATTR = "usd_path"               # prim attribute the export reads: "<group>/<lock>"
RECORD_KEY = "prims"            # in publish.json: what `prims_of` gives


def prim_name(name: str) -> str:
    """`name` as a USD prim name in plain ASCII: accents off ("Tóc mái" -> Toc_mai), any other character "_", a
    leading digit after "_"; "" stays a name ("_")."""
    text = unicodedata.normalize("NFKD", (name or "").replace("đ", "d").replace("Đ", "D"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^0-9A-Za-z_]", "_", text) or "_"
    return "_" + text if text[0].isdigit() else text


def _distinct(names: list[tuple[object, str]]) -> dict:
    """{key: prim name}, no two the same. A name that is valid as it is keeps it before one that had to change, then
    the first in the list does; the others get _2, _3... So a lock never takes the prim of one that was there."""
    out, taken = {}, set()
    for changed in (False, True):
        for key, name in names:
            prim = prim_name(name)
            if key in out or (prim != name) != changed or (not changed and prim in taken):
                continue
            if changed:
                base, i = prim, 2
                while prim in taken:
                    prim, i = f"{base}_{i}", i + 1
            out[key] = prim
            taken.add(prim)
    for key, name in names:         # a second lock of one name
        if key not in out:
            base, i = prim_name(name), 2
            while f"{base}_{i}" in taken:
                i += 1
            out[key] = f"{base}_{i}"
            taken.add(out[key])
    return out


@dataclass(frozen=True)
class Prims:
    """The prims of a groom: {group id: prim name} and {lock id: "<group>/<lock>"}. The group id of the locks in no
    group is ""."""
    groups: dict[str, str] = field(default_factory=dict)
    locks: dict[int, str] = field(default_factory=dict)

    def record(self) -> dict:
        return {"root": ROOT, "groups": dict(self.groups), "locks": {str(k): v for k, v in self.locks.items()}}


def prims_of(data) -> Prims:
    """Where each lock that grows goes (model.GroomData). Ids decide who keeps a shared name, not the tree's order,
    and a lock left out of the hair still holds its name: neither moves another lock's prim."""
    shown = {g.id: g.name or g.id for g in data.groups}
    used = {lk.group if lk.group in shown else "" for lk in data.locks if not lk.excluded}
    real = sorted((gid, name) for gid, name in shown.items() if gid != config.DELETED_GROUP)
    groups = _distinct([*real, ("", NO_GROUP)])
    locks: dict[int, str] = {}
    for gid in [g for g in groups if g in used]:
        mine = sorted((lk.id, lk.name or f"lock_{lk.id}") for lk in data.locks
                      if (lk.group if lk.group in shown else "") == gid)
        names = _distinct(mine)
        locks.update({i: f"{groups[gid]}/{names[i]}" for i in names})
    grows = {lk.id for lk in data.locks if not lk.excluded}
    return Prims({g: p for g, p in groups.items() if g in used}, {i: p for i, p in locks.items() if i in grows})


def from_record(record: dict) -> Prims | None:
    """`Prims.record` read back from publish.json; None for a publish without it (the layout before this one)."""
    raw = record.get(RECORD_KEY) if isinstance(record, dict) else None
    if not isinstance(raw, dict):
        return None
    try:
        return Prims({str(k): str(v) for k, v in raw["groups"].items()},
                     {int(k): str(v) for k, v in raw["locks"].items()})
    except (KeyError, AttributeError, ValueError, TypeError):
        return None


def last_published(publish_dir: str, versions: Iterable[str]) -> tuple[str, Prims | None]:
    """(version, its prims) of the newest publish in `publish_dir`: ("", None) when there is none."""
    found = sorted((int(m.group(1)), v) for v in versions if (m := re.match(r"^v(\d+)$", v, re.IGNORECASE)))
    for _, version in reversed(found):
        path = os.path.join(publish_dir, version, config.TOOL_DATA_DIR, "publish.json")
        try:
            with open(path, encoding="utf-8") as fh:
                return version, from_record(json.load(fh))
        except FileNotFoundError:
            continue                # not a groom publish of this tool
        except (OSError, ValueError):
            return version, None
    return "", None


def _few(items: list[str], limit: int = 3) -> str:
    return ", ".join(items[:limit]) + (f" +{len(items) - limit}" if len(items) > limit else "")


def changes_text(version: str, old: Prims | None, new: Prims) -> str:
    """What of the last publish is renamed or gone, "" when nothing is: lookdev materials bound there no longer reach
    the hair. A lock that only follows its renamed group is told by the group."""
    if old is None:
        return ""
    parts = []

    def say(word: str, renamed: list[str], gone: list[str]) -> None:
        for what, items in (("renamed", renamed), ("gone", gone)):
            if items:
                parts.append(f"{len(items)} {word}{'s' if len(items) != 1 else ''} {what} ({_few(items)})")

    prims, paths = set(new.groups.values()), set(new.locks.values())
    # {old group prim: its new name, "" when no group of the groom has that prim any more}
    moved = {p: new.groups.get(g, "") for g, p in old.groups.items()
             if new.groups.get(g) != p and (g in new.groups or p not in prims)}
    say("group", [f"{p} -> {q}" for p, q in sorted(moved.items()) if q], sorted(p for p, q in moved.items() if not q))
    renamed, gone = [], []
    for lid, path in sorted(old.locks.items()):
        group, _, name = path.partition("/")
        now = new.locks.get(lid)
        home = moved.get(group, group)      # where its group's prim is now ("": gone, and its locks with it)
        if now is None:
            if home and f"{home}/{name}" not in paths:      # a lock drawn again under the name holds the prim
                gone.append(name)
        elif now != f"{home}/{name}":
            renamed.append(f"{name} -> {now.partition('/')[2] if now.startswith(home + '/') else now}")
    say("lock", renamed, gone)
    return f"since {version}: " + ", ".join(parts) + "; materials bound there need binding again" if parts else ""
