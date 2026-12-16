"""
MONO Grooming panel, the hair rig's bones (v0.4 W3, mockup A of t141, the user's pick 2026-12-07): the controller's
part. No Qt, no `hou`: the view is `ui_bones.py`, the rig itself `rig.py` and `apps/houdini/grooming_rig.py`.

  - Bones (view bar icon toggle beside Isolate / X-ray, also Display > Bones): the chains that would be exported drawn
    over the groom (`adapter.set_bones_overlay`). View only: no undo step, nothing in the node's output.
  - Publish while the chains change (`adapter.rig_review`, a dry run of `rig.next_record`): the action bar becomes the
    review strip (title "Bones in v004", counts in words, warn lines, Show / Back / Publish v004). Show filters the tree
    to those locks with a word on each row; Back or Esc gives the bar back; the strip's Publish goes on.
  - Rename bones (a lock row's menu): the first click warns on the action bar ("breaks anim that keyed them"), a
    second click with the same locks renames (one undo step, `adapter.rename_bones`). Only locks whose bones would
    change count (`adapter.rename_check`, a dry run): with none, one calm line and no warning; a lock that only drops a
    waiting rename (named back) needs no warning.
  - Properties of one lock: "Bones 6, frozen at v003" (`adapter.rig_bone_info`).
  - A scene without the last publish's record (W8 F1: an undo after Publish, the scene reopened as last saved): the
    strip counts against the published record ("61 frozen", never "61 new"). When Publish cannot take it by itself
    (a published chain whose lock is not found by id and name), the strip says which and its Publish becomes "Use
    v001's bone names" (`adapter.adopt_rig`, one undo step); the strip then shows what the next publish does.
"""

from __future__ import annotations

import json

from tools.fx.grooming import logic, model

BONE_STATES = ("new", "renamed", "gone", "frozen")
# the word a lock row shows while Show is on (the status column), and its kind for the colour
ROW_WORDS = {"new": "new chain", "renamed": "renamed", "gone": "chain gone"}
COUNT_WORDS = {"new": "new", "frozen": "frozen", "gone": "gone", "renamed": "renamed"}
RENAME_WARN = ("Renaming bones breaks anim that keyed them: from the next publish the bones of {names} follow "
               "{whose}. Click Rename bones again to rename")
RENAME_WHOSE = ("its lock's name and side", "their locks' names and sides")     # one lock, several
RENAME_NOTHING = "Rename bones: nothing to rename, the bones of {names} already match {whose}"
BONES_ON = "Bones shown: the chains as the next publish would export them (view only)"
BONES_OFF = "Bones hidden"
BONES_NONE = "Bones: pick a MONO Grooming node first"


ADOPT_AUTO = "Bone names from {version}'s publish: this scene had no copy of them"


def adopt_label(version: str) -> str:
    return f"Use {version}'s bone names"


def review_view(summary: dict, version: str) -> dict:
    """What the review strip shows for `rig_review`'s summary: the title, the counts (word, state; zeros left out,
    frozen last), the warn lines, each lock's state for the rows, and `adopt` (the published version whose names
    the scene must take first, "" when Publish may go on)."""
    if summary.get("error"):
        return {"title": f"Bones in {version}" if version else "Bones", "counts": [],
                "warnings": [f"The hair rig cannot be made: {summary['error']}"], "states": {}, "gone_rows": [],
                "adopt": ""}
    adopt = summary.get("adopt") or {}
    first = []
    if adopt:
        first = [str(adopt.get("text") or "")] if not adopt.get("auto") else [
            ADOPT_AUTO.format(version=adopt.get("version", ""))]
    counts = []
    for key in ("new", "renamed", "gone", "frozen"):
        n = len(summary.get(key) or ())
        if n:
            counts.append((f"{n} {COUNT_WORDS[key]}", key))
    states: dict[int, str] = {}
    for key in ("new", "renamed", "gone"):
        for lid, _name in summary.get(key) or ():
            states[int(lid)] = key
    gone_rows = [(int(lid), name) for lid, name in summary.get("gone") or ()]
    return {"title": f"Bones in {version}" if version else "Bones in the next publish", "counts": counts,
            "warnings": first + list(summary.get("warnings") or ()), "states": states, "gone_rows": gone_rows,
            "adopt": "" if not adopt or adopt.get("auto") else str(adopt.get("version") or "")}


def review_key(summary: dict) -> str:
    """What the strip was shown for: a second Publish goes on only while this is the same."""
    keep = {k: summary.get(k) for k in ("new", "gone", "renamed", "warnings", "error", "adopt")}
    return json.dumps(keep, sort_keys=True, default=str)


class BonesMixin:
    """Mixed into GroomController (node, adapter, view, data, refresh, selection, lock_ids_of)."""

    bones_on: bool = False
    _bones_review: dict | None = None     # the strip as shown (review_view), None = the action bar
    _bones_key: str | None = None         # review_key of what the strip shows
    _bones_rows: bool = False             # Show: the tree filtered to the changed locks
    _rename_armed: tuple | None = None    # the locks Rename bones warned about

    # ------------------------------------------------------------------
    # The toggle (view state)
    # ------------------------------------------------------------------
    def bones_reset(self) -> None:
        """A node is set: the toggle says what is drawn for it (another panel may show its bones)."""
        self._bones_review, self._bones_key, self._bones_rows, self._rename_armed = None, None, False, None
        shown = getattr(self.adapter, "bones_shown", None)
        try:
            self.bones_on = bool(shown(self.node)) if shown is not None and self.node is not None else False
        except Exception:
            self.bones_on = False
        if hasattr(self.view, "set_bones_on"):
            self.view.set_bones_on(self.bones_on)
        if hasattr(self.view, "show_bones_review"):
            self.view.show_bones_review(None)
            self.view.set_bones_warning("")

    def toggle_bones(self, on: bool | None = None) -> bool:
        call = getattr(self.adapter, "set_bones_overlay", None)
        if call is None or self.node is None:
            self.view.set_message(BONES_NONE if call is not None else "Bones need Houdini")
            if hasattr(self.view, "set_bones_on"):
                self.view.set_bones_on(False)
            return False
        on = (not self.bones_on) if on is None else bool(on)
        if self._run("Bones", lambda: call(self.node, on) or True) is None:
            if hasattr(self.view, "set_bones_on"):
                self.view.set_bones_on(self.bones_on)
            return False
        self.bones_on = on
        if hasattr(self.view, "set_bones_on"):
            self.view.set_bones_on(on)
        self.view.set_message(BONES_ON if on else BONES_OFF)
        return True

    def bones_redraw(self) -> None:
        """After an edit: the drawn chains follow the guides (the drawables hold a frozen copy)."""
        call = getattr(self.adapter, "set_bones_overlay", None)
        if not self.bones_on or call is None or self.node is None:
            return
        try:
            call(self.node, True)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # The review strip before Publish
    # ------------------------------------------------------------------
    def bones_gate(self, version: str | None) -> bool:
        """True when Publish may go on: the chains do not change, or the strip showing them was clicked through."""
        call = getattr(self.adapter, "rig_review", None)
        if call is None or self.node is None:
            return True
        try:
            summary = call(self.node)
        except Exception as e:      # the rig is W4's to export: a failing dry run is said, it does not block
            summary = {"error": str(e)}
        if not summary.get("error") and not summary.get("changed"):
            self.bones_back()
            return True
        key = review_key(summary)
        # while the names must be taken first (W8 F1) the strip stays: a second Publish never goes on
        if self._bones_review is not None and self._bones_key == key and not self._bones_review.get("adopt"):
            self.bones_back()
            return True
        self._bones_key = key
        self._bones_review = review_view(summary, (version or "").strip())
        if hasattr(self.view, "show_bones_review"):
            self.view.show_bones_review(self._bones_review)
        return False

    def bones_adopt(self, version: str | None = None) -> bool:
        """The strip's "Use vNNN's bone names": the last publish's record into the scene (one undo step), then the
        strip again for what the next publish does (or the bar when nothing changes)."""
        call = getattr(self.adapter, "adopt_rig", None)
        if call is None or self.node is None:
            self.view.set_message("Bone names need Houdini")
            return False
        result = self._run("Bone names", lambda: call(self.node))     # a refusal says why on the line
        if result is None:
            return False
        self._bones_review, self._bones_key = None, None
        self.refresh()
        self.bones_gate(version)
        self.view.set_message(str(result))
        return True

    def bones_back(self) -> bool:
        """Back / Esc: the action bar again, the tree unfiltered."""
        if self._bones_review is None:
            return False
        self._bones_review, self._bones_key = None, None
        if hasattr(self.view, "show_bones_review"):
            self.view.show_bones_review(None)
        if self._bones_rows:
            self._bones_rows = False
            if hasattr(self.view, "filter_bones"):
                self.view.filter_bones(False)
            self.refresh()
        return True

    def bones_show(self) -> bool:
        """Show: the tree filtered to the locks whose chains change, a word on each; chains of locks no longer in the
        tree are named on the message line."""
        if self._bones_review is None:
            return False
        self._bones_rows = True
        self.refresh()
        if hasattr(self.view, "filter_bones"):
            self.view.filter_bones(True)
        here = {lk.id for lk in self.data().locks}
        away = [name or f"lock {lid}" for lid, name in self._bones_review.get("gone_rows") or () if lid not in here]
        if away:
            self.view.set_message(f"Gone with their lock (not in the tree): {', '.join(away)}")
        return True

    def attach_bones(self, data: model.GroomData, rows: list[dict]) -> list[dict]:
        """While Show is on, each lock row whose chain changes carries its state (`bones`)."""
        states = (self._bones_review or {}).get("states") or {} if self._bones_rows else {}
        if not states:
            return rows

        def put(row: dict) -> None:
            if row.get("kind") == "locks":
                state = states.get(row.get("id"))
                if state:
                    row["bones"] = state
            for child in row.get("children") or ():
                put(child)

        for row in rows:
            put(row)
        return rows

    # ------------------------------------------------------------------
    # Rename bones
    # ------------------------------------------------------------------
    def rename_bones(self, ids) -> bool:
        """A lock row's Rename bones: the first click warns next to the action bar, the second with the same locks
        renames (one undo step)."""
        ids = tuple(sorted(int(i) for i in ids or ()))
        call = getattr(self.adapter, "rename_bones", None)
        if call is None or self.node is None or not ids:
            self.view.set_message("Rename bones: pick a lock first" if call is not None else "Rename bones needs Houdini")
            return False
        data = self.data()
        if data.rig is None or not any(data.rig.entry(i) is not None for i in ids):
            self.view.set_message("Rename bones: these locks have no published bones yet; their names come from the"
                                  " lock at the next publish")
            return False
        check = getattr(self.adapter, "rename_check", None)
        what = self._run("Rename bones", lambda: check(self.node, list(ids))) if check is not None else None
        if check is not None and what is None:     # the dry run said why
            return False
        what = what or {"rename": list(ids), "cancel": [], "same": []}
        todo = [i for i in ids if i in what["rename"] or i in what["cancel"]]
        if not todo:
            self.rename_bones_cancel()
            names = [lk.name for lk in data.locks if lk.id in ids]
            self.view.set_message(RENAME_NOTHING.format(names=logic.names_text(names) or "these locks",
                                                        whose=RENAME_WHOSE[len(ids) > 1]))
            return False
        if what["rename"] and self._rename_armed != ids:
            self._rename_armed = ids
            names = [lk.name for lk in data.locks if lk.id in what["rename"]]
            if hasattr(self.view, "set_bones_warning"):
                self.view.set_bones_warning(RENAME_WARN.format(names=logic.names_text(names) or "these locks",
                                                               whose=RENAME_WHOSE[len(names) > 1]))
            return False
        self._rename_armed = None
        if hasattr(self.view, "set_bones_warning"):
            self.view.set_bones_warning("")
        result = self._run("Rename bones", lambda: call(self.node, todo))   # a refusal says why on the line
        if result is None:
            return False
        self.refresh()
        self.view.set_message(str(result))
        return True

    def rename_bones_again(self) -> bool:
        """The warn line's own button: the second click."""
        return self.rename_bones(self._rename_armed or ())

    def rename_bones_cancel(self) -> bool:
        if self._rename_armed is None:
            return False
        self._rename_armed = None
        if hasattr(self.view, "set_bones_warning"):
            self.view.set_bones_warning("")
        return True

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------
    def bone_detail(self, lock_id: int, data: model.GroomData | None = None) -> str:
        call = getattr(self.adapter, "rig_bone_info", None)
        if call is None or self.node is None:
            return ""
        try:
            return str(call(self.node, lock_id, data) or "")
        except Exception:
            return ""

    def bones_props(self, data: model.GroomData, props: dict) -> dict:
        """One lock: "Bones 6, frozen at v003" in Details (nothing before its first publish)."""
        kind, ids = self.selection
        if kind != "locks" or len(ids) != 1:
            return props
        text = self.bone_detail(ids[0], data)
        if text:
            props.setdefault("details", []).append(("Bones", text))
        return props


__all__ = ["ADOPT_AUTO", "BONE_STATES", "BonesMixin", "COUNT_WORDS", "RENAME_WARN", "ROW_WORDS", "adopt_label",
           "review_key", "review_view"]
