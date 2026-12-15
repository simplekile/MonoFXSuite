"""A shot's groom on disk (no hou): where a cache goes, what its publish_meta.json says, how a half written one never
looks finished, and what is wrong with a shot before it is cached.

`<project>/02_shots/<shot>/02_fx/groom/publish/vNNN/<instance>/<shot>_groom.####.usd`: the folder the MonoFX Loader
reads (`anim_loader.logic.fx_match`), one folder an instance, so a clone never reads another's hair.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

from tools.fx.anim_loader import logic as loader_logic

TASK = "groom"
META_NAME = loader_logic.META_NAME
_VERSION_RE = re.compile(r"^v(\d+)$", re.IGNORECASE)
RENAME_TRIES = 20           # a sync client or a virus scanner holds a new file for a moment: the folder is renamed again
RENAME_WAIT_S = 0.25


@dataclass(frozen=True)
class ShotAnim:
    """One instance of an asset in an anim publish: what a groom in the shot follows."""
    root: str
    shot: str
    version: str            # the anim publish's vNNN
    file: str               # its file name
    instance: str
    asset: str = ""

    @property
    def path(self) -> str:
        return (loader_logic.anim_publish_dir(Path(self.root), self.shot) / self.version / self.file).as_posix()


def anim_of_path(path: str) -> ShotAnim | None:
    """The instance an anim publish's file holds, None for any other path."""
    m = re.match(r"^(.+)/02_shots/([^/]+)/01_anim/publish/(v\d+)/([^/]+)$", (path or "").replace("\\", "/"),
                 re.IGNORECASE)
    if not m:
        return None
    root, shot, version, name = m.groups()
    folder = loader_logic.anim_publish_dir(Path(root), shot) / version
    out = next((o for o in loader_logic.read_outputs(folder) if o.file.lower() == name.lower()),
               loader_logic.Output(name, "geo"))
    if out.kind != "geo":
        return None
    inst = loader_logic.resolve_instance(out, set(loader_logic.list_asset_dirs(Path(root))))
    return ShotAnim(root, shot, version, name, inst.name, inst.asset or "")


def shot_instances(root: str, shot: str, version: str = "") -> list[ShotAnim]:
    """Every asset instance of a shot's anim publish (the newest one by default), cameras left out."""
    publish = loader_logic.anim_publish_dir(Path(root), shot)
    versions = loader_logic.list_versions(publish)
    version = version or (versions[-1] if versions else "")
    if version not in versions:
        return []
    found = [anim_of_path((publish / version / o.file).as_posix())
             for o in loader_logic.read_outputs(publish / version) if o.kind == "geo"]
    return [a for a in found if a is not None]


def timeline(anim: ShotAnim) -> tuple[float, int, int] | None:
    """(fps, first, last) of the anim publish, from its publish_meta.json."""
    return loader_logic.read_timeline(Path(anim.path).parent)


def publish_dir(root: str, shot: str) -> Path:
    return loader_logic.fx_publish_dir(Path(root), shot, TASK)


def next_version(folder: Path) -> str:
    """The version after the newest one there, whatever instance that holds: a version is never added to."""
    numbers = [int(_VERSION_RE.match(v).group(1)) for v in loader_logic.list_versions(folder)]
    return f"v{max(numbers, default=0) + 1:03d}"


def frame_name(shot: str, frame: int) -> str:
    return f"{shot}_{TASK}.{frame:04d}.usd"


def frames_text(frames: Iterable[int]) -> str:
    """"5-7, 12": the frames as ranges."""
    out: list[list[int]] = []
    for f in sorted(set(frames)):
        if out and f == out[-1][1] + 1:
            out[-1][1] = f
        else:
            out.append([f, f])
    return ", ".join(f"{a}-{b}" if b > a else str(a) for a, b in out)


def cache_meta(anim: ShotAnim, version: str, fps: float, first: int, last: int, groom_version: str,
               groom_usd: str = "", notes: Sequence[str] = (), **more) -> dict:
    """The cache's publish_meta.json. `playback_range` and `fps` as the anim publish spells them."""
    return {"fps": float(fps), "playback_range": [int(first), int(last)], "asset": anim.asset,
            "instance": anim.instance, "shot": anim.shot, "version": version,
            "groom_version": groom_version, "groom": groom_usd,
            "anim_version": anim.version, "anim": anim.path, "notes": list(notes),
            "date": _dt.datetime.now().isoformat(timespec="seconds"), **more}


class StagedCache:
    """A cache written into a hidden folder beside the versions, moved to `vNNN/<instance>` whole by one rename.

    Until then there is no version, so a cancel, an error or Houdini closing leaves nothing that looks finished.
    `commit` takes the next version free at that moment: two artists caching at once get one each.
    """

    def __init__(self, root: str, shot: str, instance: str, token: str | None = None):
        self.publish, self.shot, self.instance = publish_dir(root, shot), shot, instance
        self.folder = self.publish / f".{instance}.{token or uuid.uuid4().hex[:8]}.tmp"
        self._made: list[Path] = []

    def _make(self, path: Path) -> None:
        missing = []
        while not path.is_dir():
            missing.append(path)
            path = path.parent
        for p in reversed(missing):
            p.mkdir()
            self._made.append(p)

    def open(self) -> None:
        self._make(self.folder)

    def frame_path(self, frame: int) -> str:
        return (self.folder / frame_name(self.shot, frame)).as_posix()

    def commit(self, frames: Sequence[int], meta) -> tuple[str, str]:
        """`meta(version)` gives publish_meta.json's dict. Returns (version, the instance's folder)."""
        lost = [f for f in frames if not os.path.isfile(self.frame_path(f))]
        if lost:
            raise RuntimeError(f"no file was written for frame {frames_text(lost)}")
        while True:
            version = next_version(self.publish)
            with open(self.folder / META_NAME, "w", encoding="utf-8") as fh:
                json.dump(meta(version), fh, ensure_ascii=False, indent=1)
                fh.flush()
                os.fsync(fh.fileno())
            home = self.publish / version
            try:
                home.mkdir()            # made here or not at all: nobody else's version
            except FileExistsError:
                continue
            try:
                self._rename(home / self.instance)
            except OSError:
                home.rmdir()
                raise
            return version, (home / self.instance).as_posix()

    def _rename(self, final: Path) -> None:
        for left in range(RENAME_TRIES - 1, -1, -1):
            try:
                os.rename(self.folder, final)
                return
            except PermissionError:
                if not left:
                    raise
                time.sleep(RENAME_WAIT_S)

    def abort(self) -> str:
        """Removes this run's folder and the empty folders it made; what could not be removed, "" when all is."""
        if self.folder.is_dir():
            shutil.rmtree(self.folder, ignore_errors=True)
        for p in reversed(self._made):
            try:
                p.rmdir()
            except OSError:
                pass
        return self.folder.as_posix() if self.folder.is_dir() else ""


# A lock's root may move this share of the scalp's size away from its place on the animated scalp before the anim's hair
# and head are said to be apart. Measured (t229 drift.py, Helen, scalp 22 cm, the limit 5.5 cm): sh020 0.03 cm at most,
# sh025 1.64 cm with the head moving 37 cm a frame, so no real motion comes near; it scales with the character.
ROOT_OFF_SHARE = 0.25


def far_text(cm: float) -> str:
    return f"{cm / 100:,.0f} m" if cm >= 1000 else f"{cm / 100:.1f} m" if cm >= 100 else f"{cm:.0f} cm"


@dataclass
class FrameState:
    """What the groom does at one frame of a shot."""
    frame: int
    moving: frozenset = frozenset()     # ids of the locks that follow the anim
    scalp: str = ""                     # why the animated scalp does not carry the roots, "" when it does
    off: dict[int, float] = field(default_factory=dict)     # {lock id: cm its root is away from the animated scalp}


@dataclass
class ShotCheck:
    """What a shot's groom has wrong before it is cached. `blocked`: why it cannot be cached at all."""
    blocked: str = ""
    off: str = ""                                           # the anim's hair is not on its head
    off_by: str = ""                                        # how far, "" when it is
    at_rest: list[str] = field(default_factory=list)        # lock names, the whole range
    scalp: str = ""                                         # no animated scalp on any frame
    bad_frames: dict[str, list[int]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not self.lines()

    def lines(self) -> list[str]:
        out = [x for x in (self.blocked, self.off) if x]
        if self.at_rest:
            n = len(self.at_rest)
            out.append(f"{n} lock{'s' if n > 1 else ''} at rest: " + ", ".join(self.at_rest))
        if self.scalp:
            out.append(self.scalp)
        out += [f"Frame{'s' if len(f) > 1 else ''} {frames_text(f)}: {why}" for why, f in self.bad_frames.items()]
        return out + self.notes


def judge(states: Sequence[FrameState], locks: dict[int, str], anim_range: tuple[int, int] | None) -> ShotCheck:
    """`locks`: {id: name} of the locks that grow hair."""
    out = ShotCheck()
    if not states or not locks:
        out.blocked = "No frame to cache" if locks else "The groom has no hair"
        return out
    ever = frozenset().union(*(s.moving for s in states)) & set(locks)
    if not ever:
        out.blocked = "No lock follows the anim: the cache would be the groom at rest"
        return out
    out.at_rest = [locks[i] for i in sorted(set(locks) - ever, key=lambda i: locks[i])]
    far: dict[int, float] = {}
    inside = [s for s in states if not anim_range or anim_range[0] <= s.frame <= anim_range[1]]    # past it: said below
    for s in inside:
        for i, cm in s.off.items():
            if i in locks:
                far[i] = max(cm, far.get(i, 0.0))
    if far:
        out.off_by = far_text(max(far.values()))
        when = [s.frame for s in inside if s.off]
        on = "" if len(when) == len(inside) else f" on frame{'s' if len(when) > 1 else ''} {frames_text(when)}"
        names = sorted(locks[i] for i in far)
        if len(far) == len(ever):
            who = "the anim's hair is"
        else:
            few = ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")
            who = f"{few} {'is' if len(names) == 1 else 'are'}"
        out.off = f"{who} {out.off_by} from the animated scalp{on}: check the anim publish"
    if all(s.scalp for s in states):
        out.scalp = states[0].scalp
    bad: dict[str, list[int]] = {}
    for s in states:
        if anim_range and not anim_range[0] <= s.frame <= anim_range[1]:
            bad.setdefault(f"outside the anim ({anim_range[0]}-{anim_range[1]})", []).append(s.frame)
        lost = ever - s.moving
        if lost:
            names = sorted(locks[i] for i in lost)
            few = ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")
            bad.setdefault(f"{few} back at rest", []).append(s.frame)
        if s.scalp and not out.scalp:
            bad.setdefault(s.scalp, []).append(s.frame)
    out.bad_frames = bad
    return out


# ---- the asset's side: a groom publish a shot can be built from ----

KIT_KEY = "shot"            # in _grooming/publish.json: the files and parameters `bring_in` rebuilds the node from


def groom_versions(asset_dir: Path) -> list[tuple[str, str]]:
    """[(version, why a shot cannot use it or "")] of an asset's groom publishes, oldest first. A version this tool
    did not write (no _grooming folder) is left out."""
    folder = loader_logic.groom_publish_dir(asset_dir)
    out = []
    for version in loader_logic.list_versions(folder):
        record = read_record(folder / version)
        if record is not None:
            out.append((version, "" if isinstance(record.get(KIT_KEY), dict) else
                        f"{version} was published before a shot could be built from it: publish the groom again"))
    return out


def read_record(version_dir: Path) -> dict | None:
    from tools.fx.grooming import config
    try:
        data = json.loads((version_dir / config.TOOL_DATA_DIR / "publish.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def match_mesh(want: tuple[int, str], name: str, found: dict[str, tuple[int, str]]) -> str | None:
    """The path in `found` ({prim path: (points, topology digest)}) of the mesh `want`, called `name` where it was
    modelled. Several with that topology: the one that kept its name (or added to it); None when that does not tell."""
    same = [p for p, sig in found.items() if sig == want]
    for test in (lambda leaf: leaf == name, lambda leaf: leaf.startswith(name), lambda leaf: True):
        hits = [p for p in same if test(p.rsplit("/", 1)[-1])]
        if len(hits) == 1:
            return hits[0]
    return None
