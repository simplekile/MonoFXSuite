"""The Goat's menus (v0.3.x, t147; the user's picks 2026-12-07, layout A): the lock row's Duplicate, Copy / Paste
settings and Move to group, the group row's Rename, Exclude group and Delete group, and Deleted locks.

Each action is ONE undo step and ends in a sentence on the result line; nothing asks in a dialog. A mixin of
`controller.GroomController` (no Qt, no hou): the adapter does what touches the scene.

Delete group (the user: "xóa group thì xóa lock", then "cho vào 1 group đặc biệt ở cuối tương tự như group missing"):
its drawn locks are deleted with their skin; its locks of the mesh, whose pieces are still in the hair mesh, go to
Deleted locks (`config.DELETED_GROUP`, last in the tree, left out of the hair). Move to group brings one back into
the hair.
"""
from __future__ import annotations

import copy
from typing import Any

from tools.fx.grooming import config
from tools.fx.grooming import model
from tools.fx.grooming import usd_paths

SEL_GROUP, SEL_LOCKS = "group", "locks"
UNDO_PREFIX = f"{config.HDA_LABEL}: "


def _names(names: list[str], most: int = 3) -> str:
    names = list(names)
    if len(names) <= most:
        return ", ".join(names)
    return ", ".join(names[:most]) + f" and {len(names) - most} more"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n != 1 else ''}"


class MenusMixin:
    """Needs the controller's `node`, `adapter`, `view`, `selection`, `data()`, `refresh()`, `_edit()`,
    `_one_step()`, `_lock_flag()`, `_apply_move()` and `delete_drawn`'s adapter call."""

    settings_clip: dict | None = None          # Copy settings: {"source", "overrides"}; the panel's, not the scene's

    # ---- Duplicate (the panel's, as Ctrl + D in the viewport) ----
    def duplicate_locks(self, ids) -> bool:
        """Each lock gets a drawn copy beside it (the viewport's Duplicate, `adapter.duplicate_lock`), all in ONE
        undo step; the copies become the selection."""
        ids = [int(i) for i in ids or []]
        fn = getattr(self.adapter, "duplicate_lock", None)
        if self.node is None or not ids:
            return False
        if fn is None:
            self.view.set_message("Duplicate needs a newer MONO Grooming adapter", error=True)
            return False
        label = f"{UNDO_PREFIX}duplicate {_plural(len(ids), 'lock')}"
        made: list[dict] = []

        def run():
            with self._one_step(label):
                for i in ids:
                    made.append(fn(self.node, i))
            return True
        if self._run(label, run) is None:
            return False
        new = [m["id"] for m in made if m and "id" in m]
        self.refresh()
        if new:
            self.select(SEL_LOCKS, tuple(new))
        if len(made) == 1:
            text = made[0].get("message") or f"Duplicated as {made[0].get('name')}"
        else:
            text = f"Duplicated {len(made)} locks as {_names([m.get('name', '?') for m in made])}"
        self.view.set_message(text + " (Ctrl+Z takes it back)")
        return bool(new)

    # ---- Copy / Paste settings ----
    def copy_settings(self, lock_id: int) -> bool:
        """Keep the lock's own settings (every value it sets itself, its Section too) for Paste settings."""
        data = self.data()
        lk = data.lock(int(lock_id))
        if lk is None:
            return False
        self.settings_clip = {"source": lk.name or f"lock {lk.id}", "overrides": copy.deepcopy(lk.overrides)}
        n = len(lk.overrides)
        self.view.set_message(f"Copied the settings of {self.settings_clip['source']} ({_plural(n, 'own value')});"
                              " right click › Paste settings on other locks or a group")
        return True

    def settings_source(self) -> str:
        """The copied settings' lock name, "" before a copy (the menu's Paste item names it)."""
        return (self.settings_clip or {}).get("source", "")

    def paste_settings(self, kind: str, ids) -> bool:
        """The copied settings become these locks' (or groups') own: what they set before is replaced, values the
        copy does not set come from the level below again. ONE undo step."""
        clip = self.settings_clip
        ids = list(ids or [])
        if not clip:
            self.view.set_message("Paste settings: copy a lock's settings first (right click › Copy settings)")
            return False
        if kind not in (SEL_LOCKS, SEL_GROUP) or not ids:
            return False
        holder: dict = {}

        def change(data: model.GroomData):
            rows = [self._ensure_group(data, gid) for gid in ids if gid != config.DELETED_GROUP] \
                if kind == SEL_GROUP else [lk for lk in (data.lock(int(i)) for i in ids) if lk is not None]
            if not rows:
                return False
            if all(r.overrides == clip["overrides"] for r in rows):
                holder["same"] = True
                return False
            for r in rows:
                r.overrides = copy.deepcopy(clip["overrides"])
            holder["names"] = [r.name or str(r.id) for r in rows]

        what = _plural(len(ids), "group" if kind == SEL_GROUP else "lock")
        ok = self._edit(f"{UNDO_PREFIX}paste settings of {clip['source']} on {what}", change)
        if ok:
            self.view.set_message(f"Pasted the settings of {clip['source']} on {_names(holder['names'])}"
                                  " (Ctrl+Z takes them back)")
        elif holder.get("same"):
            self.view.set_message(f"{_names([str(i) for i in ids])} already have the settings of {clip['source']}")
        return ok

    # ---- Move to group, New group ----
    def move_to_group(self, ids, gid: str) -> bool:
        """Locks into group *gid* (at its end), as a drop on the group does; out of Deleted locks they grow hair
        again. ONE undo step."""
        ids = [int(i) for i in ids or []]
        if not ids or gid == config.DELETED_GROUP:
            if gid == config.DELETED_GROUP:
                self.view.set_message("Not moved: Delete group sends locks to Deleted locks")
            return False
        return self._apply_move({"locks": ids, "group": gid, "before": None, "menu": True})

    def new_group_for(self, ids) -> str | None:
        """A new group (`group_N`) holding these locks, ONE undo step; returns its id for the panel to start the
        rename, None when nothing changed."""
        ids = [int(i) for i in ids or []]
        if not ids:
            return None
        holder: dict = {}
        color = getattr(self.adapter, "group_color", None)

        def change(data: model.GroomData):
            if not any(data.lock(i) is not None for i in ids):
                return False
            n = len([g for g in data.groups if g.id != config.DELETED_GROUP])
            g = data.new_group(color=color(n) if callable(color) else (0.6, 0.6, 0.6))
            holder["gid"] = g.id
            moving = [i for i in ids if data.lock(i) is not None]
            back = [i for i in moving if data.lock(i).group == config.DELETED_GROUP]
            data.move_locks(moving, g.id)
            for i in back:
                data.lock(i).excluded = False
            data.mark_stale(f"{_plural(len(moving), 'lock')} moved to {g.name}", moving)
            holder["back"] = back

        ok = self._edit(f"{UNDO_PREFIX}new group with {_plural(len(ids), 'lock')}", change)
        if not ok:
            return None
        gid = holder["gid"]
        self.select(SEL_GROUP, (gid,))
        text = f"New group {gid} with {_plural(len(ids), 'lock')}; type its name (F2 renames it later)"
        if holder["back"]:
            text += f"; {_plural(len(holder['back']), 'lock')} back in the hair"
        self.view.set_message(text + "; regions out of date")
        return gid

    # ---- Rename a lock (t247) ----
    def rename_lock(self, lock_id: int, name: str) -> bool:
        """The row's new name, ONE undo step; a refused one writes nothing and says why. A lock the last publish holds
        under another prim is named: materials are bound on that prim."""
        data = self.data()
        lk = data.lock(lock_id)
        clean = " ".join(str(name).split())
        if lk is None or clean == lk.name:
            self.refresh()           # the row shows the name it has
            return False
        try:
            old = data.rename_lock(lock_id, name)       # on this copy first: the refusals, before anything is written
        except ValueError as e:
            self.view.set_message(f"Not renamed: {e}", error=True)
            self.refresh()
            return False

        def change(stored: model.GroomData):
            if stored.lock(lock_id) is None:
                return False
            stored.rename_lock(lock_id, clean)

        if not self._edit(f"{UNDO_PREFIX}rename lock", change):
            return False
        self.view.set_message(f"Renamed {old} to {clean}" + self._renamed_prim_note(lock_id, clean))
        return True

    def _renamed_prim_note(self, lock_id: int, name: str) -> str:
        """What a rename changes in the USD: the published prim it leaves, and the number a shared prim name gets."""
        data = self.data()
        now = usd_paths.prims_of(data).locks.get(lock_id, "")     # "" for a lock left out of the hair
        leaf, wanted = now.rpartition("/")[2], usd_paths.prim_name(name)
        note = ""
        if leaf and leaf != wanted:
            note += f"; in the USD it is {leaf} (another lock has {wanted})"
        published = getattr(self.adapter, "published_prim", None)
        was = None
        if published is not None:
            try:
                was = published(self.node, lock_id)
            except Exception:       # no project around the scene: Publish itself says so
                was = None
        if was and was[1].rpartition("/")[2] != (leaf or wanted):
            note += f"; {was[0]} has it as /{usd_paths.ROOT.strip('/')}/{was[1]}: materials bound there need binding again"
        return note

    # ---- Rename, Exclude, Delete group ----
    def rename_group(self, gid: str, name: str) -> bool:
        holder: dict = {}

        def change(data: model.GroomData):
            self._ensure_group(data, gid)
            g = data.group(gid)
            if g.name == " ".join(str(name).split()):
                return False
            holder["old"] = data.rename_group(gid, name)
            holder["new"] = g.name

        try:
            ok = self._edit(f"{UNDO_PREFIX}rename group {gid}", change)
        except ValueError as e:      # `_edit` reports other errors itself
            self.view.set_message(f"Not renamed: {e}", error=True)
            self.refresh()
            return False
        if ok:
            self.view.set_message(f"Renamed {holder['old']} to {holder['new']}")
        else:
            self.refresh()           # the row shows the name it has
        return ok

    def group_lock_ids(self, gid: str) -> list[int]:
        return [lk.id for lk in self.data().locks if lk.group == gid]

    def set_group_excluded(self, gid: str, excluded: bool) -> bool:
        """Every lock of the group left out of the hair, or back in (one undo step, as Exclude from hair on them)."""
        data = self.data()
        ids = [lk.id for lk in data.locks if lk.group == gid and lk.excluded != excluded]
        g = data.group(gid)
        name = (g.name if g else gid) or gid
        if not ids:
            self.view.set_message(f"Every lock of {name} " + ("is left out of the hair already" if excluded
                                                               else "grows hair already"))
            return False
        return self._lock_flag("set_excluded", ids, excluded,
                               f"{name} excluded from hair" if excluded else f"{name} grows hair again")

    def delete_group(self, gid: str) -> bool:
        """Delete the group and its locks, ONE undo step: drawn locks are deleted with their skin, locks of the mesh
        go to Deleted locks (left out of the hair). Layers and effects scoped to the group are kept and named."""
        if gid == config.DELETED_GROUP:
            return False
        data = self.data()
        g = data.group(gid)
        name = (g.name if g else gid) or gid
        scoped = [m.name for m in data.masks if m.scope == "group" and m.group == gid] + \
            [e.name for e in data.effects if e.scope == "group" and e.group == gid]
        label = f"{UNDO_PREFIX}delete group {name}"
        holder: dict = {}

        def change(d: model.GroomData):
            holder["drawn"], holder["mesh"] = d.delete_group(gid)

        delete = getattr(self.adapter, "delete_drawn_locks", None)

        def run():
            with self._one_step(label):
                if not self._edit(label, change):
                    return False
                if holder["drawn"]:
                    if delete is None:
                        raise RuntimeError("deleting drawn locks needs a newer MONO Grooming adapter")
                    delete(self.node, holder["drawn"])
            return True
        if not self._run(label, run):
            return False
        for i in holder.get("drawn", []):
            getattr(self, "skin_from", {}).pop(i, None)
        self.selection = ("none", ())
        self.refresh()
        parts = []
        if holder["drawn"]:
            parts.append(f"{_plural(len(holder['drawn']), 'drawn lock')} deleted")
        if holder["mesh"]:
            parts.append(f"{_plural(len(holder['mesh']), 'lock')} of the mesh to {config.DELETED_GROUP_NAME}"
                         " (no hair; Move to group brings one back)")
        text = f"Deleted {name}" + (": " + ", ".join(parts) if parts else "")
        if scoped:
            text += f"; {_names(scoped)} reach no lock now"
        self.view.set_message(text + " (Ctrl+Z brings it back)")
        return True

    def whorl_list(self) -> list[dict[str, Any]]:
        """The groom's whorls, tagged by hand (the lock menu's Add to whorl ›, Delete whorl)."""
        data = self.data()
        return [{"id": w.id, "name": w.name, "locks": list(w.locks)} for w in data.whorls]

    def edit_whorls(self, op: str, ids=(), whorl_id: int | None = None, name: str = "") -> bool:
        """Whorls tagged by hand (the user, 2026-12-09): `op` make (these locks, a new whorl), add (into `whorl_id`),
        remove (these locks from theirs), delete (`whorl_id`), rename. One undo step; the split's whorl centres follow."""
        call = getattr(self.adapter, "edit_whorls", None)
        if call is None or self.node is None:
            if call is None:
                self.view.set_message("Whorls need a newer MONO Grooming adapter", error=True)
            return False
        ids = [int(i) for i in (ids or [])]
        got = self._run("Whorl", lambda: call(self.node, op, ids, whorl_id, name))
        if got is None:
            return False
        self.refresh()
        self.view.set_message(got.get("message", ""))
        return bool(got.get("changed"))

    def group_menu_state(self, gid: str) -> dict[str, Any]:
        """What the group row's menu shows: every lock excluded (Include group), its lock count."""
        data = self.data()
        locks = [lk for lk in data.locks if lk.group == gid]
        return {"count": len(locks), "all_excluded": bool(locks) and all(lk.excluded for lk in locks)}
