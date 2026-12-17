"""The Shot page's logic (no Qt, no hou): every character of a shot with a groom, what each one needs, and a run over
the selected ones. The user's pick: mockup B (2026-12-16), pages Groom | Shot; the view is `ui_shot.py`, the scene's
part `apps/houdini/grooming_shot_work.py`, the files `shot_files.py`.

Rules:
  - A row is an instance of the shot's newest anim publish whose asset has a groom publish; a clone has its own row.
  - The primary does what the selected rows need: build (no node here), update (a newer groom or anim), cache. When
    none of them needs anything it caches them again. "Build only" stops before the cache, to look first.
  - A run goes row by row. One that fails is named and the others go on. What the check before a cache finds is told
    once: that row waits, a second click caches it as it is (the panel's rule at Publish). Cancel stops the row it is
    at, which leaves nothing; caches finished before it stay.
  - Reading the project's files runs off the main thread (`view.background`), the scene's nodes are read before it.
"""
from __future__ import annotations

import contextlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from tools.fx.anim_loader import logic as loader_logic
from tools.fx.grooming import shot_files

CHECK_SHARE = 0.15          # of a character's part of the bar: its check, before the cache
OK, NEW, WARN, ERROR, PLAIN = "ok", "new", "warn", "error", "plain"     # a state's colour (the word says it too)


@dataclass
class Row:
    """One character of the shot: what is published, what this scene has, what the last run said."""
    anim: shot_files.ShotAnim               # the newest anim publish's file of this instance
    groom: str = ""                         # the newest groom version a shot can use
    refused: str = ""                       # why none can be used
    times: tuple | None = None              # (fps, first, last) of the anim
    cache: str = ""                         # the newest version the loader takes for this instance
    cache_folder: str = ""
    cache_meta: dict = field(default_factory=dict)      # {} for one made outside this page
    next_cache: str = ""
    node: str = ""                          # this scene's node
    node_groom: str = ""
    node_anim: str = ""
    hair: str = ""                          # digest of the node's hair settings now
    edited: bool = False                    # they are not the published groom's any more
    check: shot_files.ShotCheck | None = None
    checked_all: bool = False               # every frame, not only the first
    locks: int = 0
    held: list = field(default_factory=list)            # what waits for a second click
    error: str = ""

    @property
    def name(self) -> str:
        return self.anim.instance

    def notes(self) -> list[str]:
        """What there is to look at: what it waits for, what its check found, else what its cache was made with."""
        if self.held or self.check:
            return list(self.held) or self.check.lines()
        return [str(n) for n in self.cache_meta.get("notes") or []] if cache_state(self) == "" else []


@dataclass
class Shot:
    """What the project's files say about a shot."""
    root: str = ""
    shot: str = ""
    shots: list = field(default_factory=list)
    anim: str = ""
    rows: list = field(default_factory=list)
    without: list = field(default_factory=list)         # instances whose asset has no groom publish
    problem: str = ""


def find_shot(scene: str, picked: tuple[str, str] | None = None, roots: Sequence[str] = ()) -> tuple[str, str]:
    """(project, shot): the one picked, else the scene file's own. A scene outside any project takes the project its
    grooms came from. "" where nothing says it."""
    root = loader_logic.find_project_root(Path(scene)) if scene else None
    home = root.as_posix() if root else next((r for r in roots if r), "")
    if picked and (root is None or Path(picked[0]) == root):
        return picked
    if root is None or loader_logic.detect_asset(root, Path(scene)) is not None:
        return home, ""
    return home, loader_logic.detect_shot(Path(scene).relative_to(root)) or ""


def read_shot(root: str, shot: str) -> Shot:
    """The shot's rows from the project's files: no scene, so it may run on a worker thread."""
    out = Shot(root, shot)
    if not root:
        out.problem = "This scene is not in a project. Save it in a shot's folder"
        return out
    out.shots = loader_logic.list_shots(Path(root))
    if not shot:
        out.problem = "This scene belongs to no shot. Pick one above" if out.shots else \
            "No shot of this project has an anim publish yet"
        return out
    out.shot = shot = next((s for s in out.shots if s.lower() == shot.lower()), shot)
    anims = shot_files.shot_instances(root, shot)
    if not anims:
        out.problem = f"{shot} has no anim publish yet"
        return out
    out.anim = anims[0].version
    assets = loader_logic.list_asset_dirs(Path(root))
    publish = shot_files.publish_dir(root, shot)
    caches = loader_logic.list_versions(publish)
    grooms: dict[str, list] = {}
    for anim in anims:
        if anim.asset not in grooms:
            folder = assets.get(anim.asset)
            grooms[anim.asset] = shot_files.groom_versions(folder) if folder else []
        versions = grooms[anim.asset]
        if not versions:
            out.without.append(anim.instance)
            continue
        usable = [v for v, why in versions if not why]
        row = Row(anim, usable[-1] if usable else "", "" if usable else versions[-1][1], shot_files.timeline(anim),
                  next_cache=shot_files.next_version(publish))
        inst = loader_logic.Instance(anim.instance, anim.file, "geo", anim.asset, 1, False)
        for version in reversed(caches):    # the version the loader takes: the newest holding this instance
            hit = loader_logic.fx_match(Path(root), shot, shot_files.TASK, version, inst, len(anims))
            if hit.folder is not None:
                row.cache, row.cache_folder = version, Path(hit.folder).as_posix()
                row.cache_meta = _meta(Path(hit.folder))
                break
        out.rows.append(row)
    if not out.rows:
        out.problem = f"No character of {shot} has a published groom"
    return out


def _meta(folder: Path) -> dict:
    try:
        data = json.loads((folder / shot_files.META_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("groom_version") else {}


# ---- states -----------------------------------------------------------------

def behind(row: Row) -> list[str]:
    """What is newer than this scene's node: "groom", "anim"."""
    if not row.node or row.refused:
        return []
    return [what for what, here, newest in (("groom", row.node_groom, row.groom),
                                            ("anim", row.node_anim, row.anim.version)) if here != newest]


def cache_state(row: Row) -> str:
    """"" when the cache is this groom on this anim, whole; else "none", "hand", "older", "changed" or "frames"."""
    m = row.cache_meta
    if not row.cache:
        return "none"
    if not m:
        return "hand"
    if (m.get("groom_version"), m.get("anim_version")) != (row.groom, row.anim.version):
        return "older"
    if row.node and row.hair and m.get("hair") and m["hair"] != row.hair:
        return "changed"
    a, b = (m.get("playback_range") or [None, None])[:2]
    if row.times and (a is None or b is None or a > row.times[1] or b < row.times[2]):
        return "frames"
    return ""


def needs(row: Row) -> tuple[str, ...]:
    """What the primary does for a row: "build" or "update", then "cache"; () when it is done or cannot be."""
    if row.refused or not row.groom:
        return ()
    if behind(row):
        return ("update", "cache")
    if cache_state(row) in ("", "hand"):
        return ()
    return ("cache",) if row.node else ("build", "cache")


_CACHE_WORDS = {"": ("up to date", OK), "none": ("not cached", NEW), "hand": ("cached elsewhere", PLAIN),
                "older": ("cache is older", WARN), "changed": ("hair changed", WARN), "frames": ("some frames", WARN)}


def found_word(lines: Sequence[str]) -> str:
    """What a check found, short enough for the State column: its first line's (the inspector has them all)."""
    if "from the animated scalp" in lines[0]:
        return "hair off head"
    rest = re.match(r"(\d+) locks? at rest", lines[0])
    if rest:
        return f"{rest.group(1)} at rest"
    return "scalp at rest" if "scalp" in lines[0].lower() else "see the notes"


def state(row: Row) -> tuple[str, str]:
    """(word, colour) of a row. "up to date" and "not cached" give way to what its check found: "2 at rest"."""
    if row.error:
        return "failed", ERROR
    if row.refused:
        return "publish again", WARN
    if row.held:
        return "have a look", WARN
    late = behind(row)
    if late:
        return (f"{late[0]} is newer" if len(late) == 1 else "both are newer"), WARN
    if needs(row)[:1] == ("build",):
        return "not built", NEW
    cache, lines = cache_state(row), row.notes()
    return (found_word(lines), WARN) if lines and cache in ("", "none") else _CACHE_WORDS[cache]


def _found(row: Row) -> str | None:
    lines = row.notes()
    return found_word(lines) if lines else None


def state_help(row: Row, notes: bool = True) -> str:
    """The state in a sentence, for the tooltip; without `notes` for the inspector, which lists them apart."""
    if row.error or row.refused:
        return row.error or row.refused
    if row.held:
        return "; ".join(row.held) if notes else "it waits for your go-ahead"
    if behind(row):
        return "; ".join(f"{w} {new} is out, this scene has {here or 'none'}" for w, here, new in
                         (("groom", row.node_groom, row.groom), ("anim", row.node_anim, row.anim.version))
                         if here != new)
    cache, m = cache_state(row), row.cache_meta
    lines = row.notes() if notes and cache in ("", "none") else []
    a, b = (m.get("playback_range") or ["?", "?"])[:2]
    told = {"": f"cache {row.cache} is groom {row.groom} on anim {row.anim.version}",
            "none": "nothing is cached for it yet",
            "hand": f"cache {row.cache} was not made on this page: what it was made from is not known",
            "older": f"cache {row.cache} is groom {m.get('groom_version')} on anim {m.get('anim_version')}",
            "changed": f"the hair was changed in this scene since cache {row.cache}",
            "frames": f"cache {row.cache} holds only frames {a}-{b}"}[cache]
    return "; ".join(["no node in this scene"] * (needs(row)[:1] == ("build",)) + [told] + lines)


# ---- what the selection needs -------------------------------------------------

@dataclass
class Plan:
    """What the primary would do: rows to build, to update, to cache (every row that is worked on is cached)."""
    build: list = field(default_factory=list)
    update: list = field(default_factory=list)
    cache: list = field(default_factory=list)
    again: bool = False
    refused: list = field(default_factory=list)

    @property
    def text(self) -> str:
        """The primary's words."""
        n, made = len(self.cache), len(self.build) + len(self.update)
        if n and all(r.held for r in self.cache):
            return "Go on anyway" if made else "Cache anyway"
        if not n or self.again:
            return "Cache again" if n else "Cache"
        if not made:
            return f"Cache {n}"
        word = "Build" if self.build else "Update"
        return f"{word} and cache {n}" if made == n else f"{word} {made}, cache {n}"

    @property
    def only_text(self) -> str:
        return ("Build only" if self.build else "Update only") if self.build or self.update else ""


def plan(rows: Sequence[Row]) -> Plan:
    out = Plan(refused=[r for r in rows if r.refused])
    usable = [r for r in rows if not r.refused]
    work = [r for r in usable if needs(r)]
    if usable and not work:
        out.again, work = True, usable
    out.cache = work
    out.update = [r for r in work if behind(r)]
    out.build = [r for r in work if not r.node]
    return out


def replaces(row: Row) -> bool:
    """An update would put the published groom over hair changed in this scene."""
    return row.edited and "groom" in behind(row)


def time_words(seconds: float) -> str:
    """"under a minute", "about 4 min", "about 1 h 10 min"."""
    if seconds < 50:
        return "under a minute"
    minutes = max(1, round(seconds / 60))
    if minutes < 60:
        return f"about {minutes} min"
    minutes = 5 * round(minutes / 5)
    return f"about {minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")


def count(row: Row, frames: tuple[int, int] | None) -> int:
    a, b = frames or (row.times[1:] if row.times else (1, 1))
    return max(0, b - a + 1)


def estimate(rows: Sequence[Row], frames: tuple[int, int] | None, pace: dict[str, float]) -> float | None:
    """Seconds the rows take, from what a frame took before (this session, else written with the last cache; a
    character never timed takes the others' mean). None when none was timed."""
    known = {r.name: pace.get(r.name) or r.cache_meta.get("seconds_per_frame") for r in rows}
    timed = [v for v in known.values() if v]
    if not timed:
        return None
    mean = sum(timed) / len(timed)
    return sum((known[r.name] or mean) * count(r, frames) for r in rows)


def summary(p: Plan, seconds: float | None) -> str:
    """The line beside the primary."""
    if not p.cache:
        return "; ".join(dict.fromkeys(f"{r.anim.asset} {r.refused}" for r in p.refused)) or "Select a character"
    said = [f"{len(rows)} to {word}" for rows, word in ((p.build, "build"), (p.update, "update")) if rows]
    said.append(f"{len(p.cache)} to cache" + (" again" if p.again else ""))
    if seconds is not None:
        said.append(time_words(seconds))
    return ", ".join(said)


def inspector(row: Row) -> dict:
    """What the inspector shows of a row."""
    late = behind(row)
    groom = f"{row.groom}, latest" if row.groom else "none a shot can use"
    if "groom" in late:
        groom = f"{row.node_groom or 'none'}, {row.groom} is out"
    anim = f"{row.node_anim or 'none'}, {row.anim.version} is out" if "anim" in late else f"{row.anim.version}, latest"
    rows = [("Groom", groom, WARN if "groom" in late or row.refused else PLAIN),
            ("Anim", anim, WARN if "anim" in late else PLAIN)]
    check = row.check
    if row.node and check is None:
        rows.append(("Locks", "not checked yet", PLAIN))
    elif row.node and not check.blocked:
        follow = row.locks - len(check.at_rest)
        rows.append(("Locks", f"{follow} of {row.locks} follow the anim", WARN if check.at_rest else PLAIN))
        rows.append(("Scalp", f"{check.off_by} from the hair" if check.off else "not followed" if check.scalp else
                     "found", WARN if check.off or check.scalp else OK))
    if row.node and row.edited:
        rows.append(("Hair", "changed in this scene", PLAIN))
    rows.append(("Cache", row.cache or "none", PLAIN))
    if not row.refused:
        rows.append(("Writes", f"{row.next_cache}/{row.name}", PLAIN))
    return {"title": row.name, "state": state(row), "help": state_help(row, notes=False), "rows": rows,
            "notes": [] if row.error else row.notes(), "error": row.error, "node": row.node,
            "at_rest": list(check.at_rest) if row.node and check else [],
            "can_check": bool(row.node and not row.checked_all), "folder": row.cache_folder}


def outcomes(what: str, said: dict, left_out: str) -> list[dict]:
    """A run's result, a line each with its own tone: who failed and why, who waits and for what, what was done."""
    verb = {"cache": "Cached", "build": "Built", "check": "Checked"}[what]
    out = [{"tone": ERROR, "icon": "triangle-alert", "name": n, "text": f"{n} failed: {t}"} for n, t in said["failed"]]
    out += [{"tone": WARN, "icon": "triangle-alert", "name": n, "text": f"{n} waits: {t}"} for n, t in said["held"]]
    if said["done"]:
        out.append({"tone": PLAIN, "icon": "check", "name": "", "text": f"{verb} " + ", ".join(
            f"{n}: {t}" if what == "check" else f"{n} {t}" for n, t in said["done"])})
    if left_out:
        out.append({"tone": PLAIN, "icon": "x", "name": "", "text": f"Cancelled, not done: {left_out}"})
    return out


def what_next(line: dict, rows: Sequence[Row], p: Plan) -> str:
    """What to do about a line's character, naming the button as it reads now and who else it would take along."""
    row = next((r for r in rows if r.name == line["name"]), None)
    if row is None or not (row.held if line["tone"] == WARN else row.error):
        return ""                                   # it was settled since
    if row not in p.cache:
        return f"Select {row.name} to go on with it" if row.held else f"Select {row.name} to try it again"
    others = [r.name for r in p.cache if r is not row]
    also = f", along with {others[0] if len(others) == 1 else f'{len(others)} others'}" if others else ""
    if row.held:
        does = f"updates {row.name} anyway" if replaces(row) else f"caches {row.name} as it is"
    else:
        does = f"tries {row.name} again"
    return f'"{p.text}" {does}{also}'


# ---- the controller's part ------------------------------------------------------

class Stop(Exception):
    """The artist cancelled."""


class ShotPageMixin:
    """`adapter.shot_work` (tests) or `apps.houdini.grooming_shot_work` does the scene's work."""

    shot_on = False
    shot_busy = False
    _shot: Shot | None = None
    _shot_picked: tuple | None = None
    _shot_names: tuple = ()             # the selected rows
    _shot_current = ""
    _shot_frames: tuple | None = None   # None: the anim's own
    _shot_seen: Any = None              # the scene as last read (`scene_mark`)
    _shot_said: Sequence = ()           # the last run's lines (`outcomes`), shown until the next action
    _shot_read = 0                      # the newest read: an older one's answer is dropped

    def _shot_memory(self) -> dict:
        """What this session's runs said: "check" {(project, shot, node path): (hair, anim, check, every frame)},
        and by instance "error", "held", "held_at" (the hair and anim it was said of) and "pace" (seconds a frame)."""
        if not hasattr(self, "_shot_mem"):
            self._shot_mem = {"check": {}, "error": {}, "held": {}, "held_at": {}, "pace": {}}
        return self._shot_mem

    def _work(self) -> Any:
        work = getattr(self.adapter, "shot_work", None)
        if work is None and getattr(self.adapter, "__name__", "") == "apps.houdini.grooming_adapter":
            import apps.houdini.grooming_shot_work as work
        return work

    # -- the page ---------------------------------------------------------
    def shot_page(self, on: bool) -> None:
        """The artist changed page. The tool in hand belongs to the Groom page: it ends."""
        on = bool(on)
        if on == self.shot_on:
            return
        if on:
            self.paint_off()
            self.tool_reset()
        self.shot_on = on
        if on:
            self.shot_refresh(fresh=True)
        else:
            self.poll()

    def shot_refresh(self, fresh: bool = False) -> None:
        """Read the scene, then the project's files, and show the list. `fresh`: select what needs work."""
        work = self._work()
        if work is None or self.shot_busy:
            return
        try:
            self._shot_seen = work.scene_mark()
            scene, nodes = work.scene_file(), work.scene_nodes()
        except Exception as e:
            self._shot_tell(f"The scene could not be read: {e}", "error")
            return
        root, shot = find_shot(scene, self._shot_picked, [n["root"] for n in nodes.values()])
        self._shot_read += 1
        turn = self._shot_read

        def done(got: Shot | None, error: BaseException | None) -> None:
            if turn != self._shot_read or self.shot_busy:
                return
            if error is not None:
                self._shot_tell(f"The shot could not be read: {error}", "error")
                return
            self._shot_take(got, nodes, fresh)

        self.view.background(lambda: read_shot(root, shot), done)

    def shot_reread(self) -> None:
        """Read again, by hand: what failed before is forgotten too."""
        if not self.shot_busy:
            self._shot_memory()["error"] = {}
            self._shot_tell("")
            self.shot_refresh()

    def _shot_take(self, got: Shot, nodes: dict, fresh: bool) -> None:
        moved = self._shot is None or (self._shot.root, self._shot.shot) != (got.root, got.shot)
        self._shot = got
        mem = self._shot_memory()
        if moved:
            self._shot_frames = None
            mem["error"], mem["held"], mem["held_at"] = {}, {}, {}
            if self._shot_said:
                self._shot_tell("")
        for row in got.rows:
            here = nodes.get((got.root.lower(), got.shot.lower(), row.name))
            if here:
                row.node, row.node_groom, row.node_anim = here["path"], here["groom"], here["anim"]
                row.hair, row.edited, row.locks = here["hair"], here["edited"], here["locks"]
                known = mem["check"].get((got.root, got.shot, row.node))
                if known and known[:2] == (row.hair, row.node_anim):
                    row.check, row.checked_all = known[2:]
            if row.name in mem["held"]:     # the hair or the anim is another since it was said: ask again
                if mem["held_at"].setdefault(row.name, (row.hair, row.node_anim)) != (row.hair, row.node_anim):
                    mem["held"].pop(row.name)
            if row.name not in mem["held"]:
                mem["held_at"].pop(row.name, None)
            row.error = mem["error"].get(row.name, "")
            row.held = list(mem["held"].get(row.name, ()))
        names = [r.name for r in got.rows]
        kept = [n for n in self._shot_names if n in names]
        if moved or fresh or not kept:
            kept = [r.name for r in got.rows if needs(r)] or names[:1]
        want, self._shot_want = self.__dict__.get("_shot_want", ""), ""
        if want in names:
            kept, self._shot_current = [want], want
        self._shot_names = tuple(kept)
        if self._shot_current not in kept:
            self._shot_current = kept[0] if kept else ""
        self.shot_show()
        if want and want not in names:
            self._shot_tell(f"{want} is not in {got.shot or 'this shot'}'s newest anim publish", "warn")

    def shot_rows(self) -> list[Row]:
        return list(self._shot.rows) if self._shot else []

    def _picked_rows(self) -> list[Row]:
        return [r for r in self.shot_rows() if r.name in self._shot_names]

    def shot_show(self) -> None:
        """Everything the page shows, from what was read."""
        s = self._shot
        if s is None:
            return
        self.view.show_shot({
            "shot": s.shot, "root": s.root, "shots": s.shots, "anim": s.anim, "problem": s.problem,
            "without": s.without, "selected": list(self._shot_names), "current": self._shot_current,
            "rows": [{"name": r.name, "groom": r.node_groom or r.groom or "none",
                      "anim": r.node_anim or r.anim.version, "cache": r.cache or "none", "state": state(r),
                      "help": state_help(r), "late": behind(r), "mark": bool(r.error or r.held) or state(r)[0] == _found(r)}
                     for r in s.rows]})
        self._shot_selection()

    def _shot_selection(self) -> None:
        rows = self._picked_rows()
        current = next((r for r in rows if r.name == self._shot_current), rows[0] if rows else None)
        p = plan(rows)
        times = next((r.times for r in rows if r.times), None)
        self.view.show_shot_selection({
            "inspector": inspector(current) if current else None, "count": len(rows),
            "summary": summary(p, estimate(p.cache, self._shot_frames, self._shot_memory()["pace"])) if rows else "",
            "primary": p.text, "can_run": bool(p.cache), "armed": any(r.held for r in p.cache),
            "only": p.only_text, "frames": self._shot_frames or (tuple(times[1:]) if times else None)})
        self._shot_results()

    def _shot_tell(self, text: str, kind: str = "") -> None:
        """One line of its own; the last run's go."""
        self._shot_said = ()
        self.view.shot_message(text, kind)

    def _shot_results(self) -> None:
        """The last run's lines; what each says to do follows the selection and the button's words."""
        if self._shot_said:
            rows, p = self.shot_rows(), plan(self._picked_rows())
            self.view.shot_results([{**line, "next": what_next(line, rows, p)}
                                    for line in self._shot_said])

    def shot_select(self, names: Sequence[str], current: str = "") -> None:
        self._shot_names = tuple(names)
        self._shot_current = current if current in names else (names[0] if names else "")
        self._shot_selection()

    def shot_pick(self, shot: str) -> None:
        """Another shot of the project, for this panel (nothing is written)."""
        if self._shot is None or not self._shot.root:
            return
        self._shot_picked = (self._shot.root, shot)
        self._shot_tell("")
        self.shot_refresh(fresh=True)

    def shot_set_frames(self, first: str, last: str) -> bool:
        """The frames to cache; both empty: the anim's own."""
        texts, wrong = (str(first).strip(), str(last).strip()), ""
        if not any(texts):
            self._shot_frames = None
        else:
            try:
                a, b = (int(t) for t in texts)
                wrong = f"The last frame ({b}) is before the first ({a})" if b < a else ""
            except ValueError:
                wrong = "Frames are whole numbers"
            if not wrong:
                times = next((r.times for r in self._picked_rows() if r.times), None)
                self._shot_frames = None if times and (a, b) == tuple(times[1:]) else (a, b)
        self._shot_tell(wrong, "error" if wrong else "")
        self._shot_selection()
        return not wrong

    def poll_shot(self) -> bool:
        """From the poll: True while the Shot page is shown (the Groom page's part of the poll is not needed)."""
        if self.shot_busy or not self.shot_on:
            return self.shot_busy
        work = self._work()
        if work is not None:
            try:
                changed = work.scene_mark() != self._shot_seen      # a node made or deleted, another scene
            except Exception:
                changed = False
            if changed:
                self.shot_refresh()
        return True

    # -- the Groom page's primary on a shot's node -----------------------------
    def shot_of_node(self) -> dict:
        """{"root", "shot", "instance"} when the panel's node holds a shot's character, else {}."""
        read = getattr(self.adapter, "shot_of", None)
        if read is None or self.node is None:
            return {}
        try:
            return dict(read(self.node) or {})
        except Exception:           # the node is gone: the poll says so
            return {}

    def show_primary(self) -> None:
        """Publish on an asset's node, "Open in Shot" on a shot's (the user's pick, 2026-12-16): Publish writes the
        asset's next version, which a shot's hair must never be."""
        self._primary_shown = info = self.shot_of_node()
        if hasattr(self.view, "set_shot_node"):
            self.view.set_shot_node(info.get("instance", ""), info.get("shot", ""))

    def open_in_shot(self) -> bool:
        """The Shot page with this node's character selected, in its own shot."""
        info = self.shot_of_node()
        if not info.get("instance") or self.shot_busy:
            return False
        self._shot_picked = (info["root"], info["shot"])
        self._shot_want = info["instance"]
        self.view.set_page("shot")
        return True

    # -- one row's node -----------------------------------------------------
    def shot_open(self) -> bool:
        """The current row's node on the Groom page; its locks that stay at rest selected."""
        row = next((r for r in self.shot_rows() if r.name == self._shot_current), None)
        node = self._node_at(row.node) if row and row.node else None
        if node is None:
            self._shot_tell("It has no node in this scene: build it first", "error")
            return False
        self.view.set_page("groom")
        if self._current_path() != row.node:
            self._switch_to(node, why="")
            self._select(node)
        names = set(row.check.at_rest) if row.check else set()
        # t247: a lock renamed since the check is found by its piece's name
        ids = [lk.id for lk in self.data().locks if lk.name in names or getattr(lk, "mesh_name", "") in names]
        if ids:
            self.select_locks(ids)
            self.view.set_selection(self.selection)
            self.view.set_message(f"{row.name}: the {len(ids)} locks at rest are selected" if len(ids) > 1 else
                                  f"{row.name}: the lock at rest is selected")
        show = getattr(self.adapter, "frame_locks", None)
        if show is not None:        # a character stands where its shot put it, often far from the last view
            self._run("Frame", lambda: show(self.node, ids or None) or True)
        return True

    def shot_check(self) -> None:
        """Check every frame of the current row now."""
        row = next((r for r in self.shot_rows() if r.name == self._shot_current and r.node), None)
        if row is not None:
            self._shot_go([row], "check")

    # -- the run --------------------------------------------------------------
    def shot_run(self, only_build: bool = False) -> None:
        """The primary (or Build only) over the selected rows."""
        p = plan(self._picked_rows())
        rows = [r for r in p.cache if r in p.build or r in p.update] if only_build else p.cache
        if rows:
            self._shot_go(rows, "build" if only_build else "cache")

    def _shot_go(self, rows: list[Row], what: str) -> None:
        work = self._work()
        if work is None or self.shot_busy:
            return
        self.shot_busy = True
        mem, said = self._shot_memory(), {"done": [], "failed": [], "held": []}
        left_out = ""
        self._shot_tell("")
        self.view.shot_running(True)
        undo = getattr(work, "undo_step", None)
        try:
            with undo(f"{what} {len(rows)} in {self._shot.shot}") if undo else contextlib.nullcontext():
                for i, row in enumerate(rows):
                    try:
                        kind, text = self._shot_one(work, row, what, self._teller(rows, i, what), first=i == 0)
                    except (Stop, *work.STOPPED):
                        left_out = ", ".join(r.name for r in rows[i:])
                        break
                    except Exception as e:  # noqa: BLE001 - one character's error never stops the others
                        kind, text = "failed", str(e) or type(e).__name__
                    mem["error"].pop(row.name, None)
                    if kind == "failed":
                        mem["error"][row.name] = text
                    mem["held_at"].pop(row.name, None)
                    if kind != "held":
                        mem["held"].pop(row.name, None)
                    said[kind].append((row.name, text))
        finally:
            self.shot_busy = False
            self.view.shot_running(False)
            self.shot_refresh()
        self._shot_said = outcomes(what, said, left_out)
        self._shot_results()

    def _teller(self, rows: list[Row], i: int, what: str) -> Callable[..., None]:
        """tell(part 0..1 of this row, words, seconds a frame of it takes, its frames left) shows it; Stop on Cancel."""
        pace, row, after = self._shot_memory()["pace"], rows[i], rows[i + 1:]

        def tell(part: float, text: str, per_frame: float | None = None, frames_left: int = 0) -> None:
            side = [f"{i + 1} of {len(rows)}"] if len(rows) > 1 else []
            rate = per_frame or pace.get(row.name) or row.cache_meta.get("seconds_per_frame")
            if what == "cache" and rate:
                rest = estimate([row, *after], self._shot_frames, {**pace, row.name: rate}) if after else 0.0
                done = rate * (count(row, self._shot_frames) - frames_left) if after else -rate * frames_left
                side.append(f"{time_words(max(0.0, rest - done))} left")
            if self.view.shot_progress((i + part) / len(rows), text, ", ".join(side)) is False:
                raise Stop
        return tell

    def _shot_one(self, work: Any, row: Row, what: str, tell: Callable[..., None], first: bool) -> tuple[str, str]:
        """One character: ("done" | "held" | "failed", words). Raises Stop or one of work.STOPPED on Cancel."""
        mem, name = self._shot_memory(), row.name
        a, b = self._shot_frames or (row.times[1:] if row.times else (None, None))
        frames, making = count(row, self._shot_frames), what != "check" and (not row.node or bool(behind(row)))
        known = set(row.check.lines()) if row.check else set()      # told before: in the list and the inspector
        if row.check and row.check.off:
            known.discard(row.check.off)        # hair away from its head always asks, even when the list said so
        known |= set(mem["held"].get(name, ()))
        tell(0.0, f"{'Updating' if row.node else 'Building'} {name}" if making else f"Checking {name}", None, frames)
        if making:
            if replaces(row):
                lost = f"its hair was changed in this scene, groom {row.groom} replaces it"
                if lost not in known:
                    mem["held"][name] = [lost]
                    return "held", lost
            got = work.bring_in(row.anim, row.groom, set_timeline=first)
            if not got.ok:
                return "failed", got.message
            node = got.node
            if what == "build":
                check = work.check_shot(node, a, a)     # one frame: which locks follow, at once
                self._keep_check(work, node, check, False)
                return ("failed", check.blocked) if check.blocked else ("done", f"with groom {row.groom}")
        else:
            node = self._node_at(row.node)
            if node is None:
                return "failed", f"{row.node} is no longer in the scene"

        def shown(*args: Any) -> bool:      # the work cleans up after a False: nothing of ours is raised through it
            try:
                tell(*args)
            except Stop:
                return False
            return True

        def checking(done: int, total: int, _text: str) -> bool:
            return shown(CHECK_SHARE * done / max(1, total), f"Checking {name}, frame {done + 1} of {total}", None, frames)

        check = work.check_shot(node, a, b, checking)
        self._keep_check(work, node, check, True)
        if check.blocked:
            return "failed", check.blocked
        if what == "check":
            return "done", "; ".join(check.lines()) or "every lock follows the anim"
        new = [line for line in check.lines() if line not in known]
        if new:
            mem["held"][name] = check.lines()
            return "held", "; ".join(new)
        started = time.perf_counter()

        def caching(done: int, total: int, _text: str) -> bool:
            each = (time.perf_counter() - started) / done if done >= 2 else None
            return shown(CHECK_SHARE + (1 - CHECK_SHARE) * done / max(1, total),
                         f"Caching {name}, frame {min(done + 1, total)} of {total}", each, total - done)

        result = work.cache_shot(node, a, b, caching, check)
        if result.cancelled:
            raise Stop
        if not result.ok:
            return "failed", result.message
        mem["pace"][name] = (time.perf_counter() - started) / max(1, frames)
        return "done", result.version

    def _keep_check(self, work: Any, node: Any, check: shot_files.ShotCheck, whole: bool) -> None:
        here = work.node_state(node)
        self._shot_memory()["check"][(self._shot.root, self._shot.shot, here["path"])] = (here["hair"], here["anim"], check, whole)


__all__ = ["Plan", "Row", "Shot", "ShotPageMixin", "behind", "cache_state", "count", "estimate", "find_shot",
           "found_word", "inspector", "needs", "outcomes", "plan", "read_shot", "replaces", "state", "state_help", "summary",
           "time_words", "what_next"]
