"""
MONO Grooming panel, A5 (note 63, the user's pick "A5", 2026-12-07): the controller's part of the one Layers panel.

A lock is a layer row with two cells, Skin and Guide, as a Painter layer's content and mask thumbnails. All locks and
the groups are folders and carry the same two cells. Each row remembers which cell is picked; the row whose cell was
picked last is the one the Layers toolbar acts on (`cell_row`). Under a row its picked cell's stack shows:
  - Skin: the row's density and influence layers with their masks (v0.2a, `layers.LayersMixin`);
  - Guide: the effects that act on the row (v0.3, `effects_panel.EffectsMixin`), top first, each with its masks:
    a lock's Guide stack holds every effect whose scope takes the lock (All locks', its group's and its own), a
    group's every effect that takes any of its locks, All locks' the whole stack. An effect added there takes that
    row as its scope (`reach_from`, as the Effects tab did).
Everything here is view state: never in groom_data, never undone, not saved with the scene. No Qt, no `hou`.
"""

from __future__ import annotations

from typing import Any

from tools.fx.grooming import model

CELL_SKIN, CELL_GUIDE = "skin", "guide"
CELLS = (CELL_SKIN, CELL_GUIDE)
CELL_WORDS = {CELL_SKIN: "Skin", CELL_GUIDE: "Guide"}
CELL_ROW_KINDS = ("defaults", "group", "locks")
# The Guide cell's strand: what the added effects that reach the row (and are on) do to it, first match wins
STRAND_OF_KIND = (("curl", "curl"), ("kink", "frizz"), ("frizz", "frizz"), ("bend", "twist"))


def _key(kind: str, rid: Any) -> tuple[str, Any]:
    return (kind, "" if kind == "defaults" else rid)


class CellsMixin:
    """The cells of the lock rows (mixed into GroomController: data, selection, select, view, effect_rows,
    reach_from, tree_rows)."""

    cell_row: tuple[str, Any] | None = None

    # ------------------------------------------------------------------
    # View state
    # ------------------------------------------------------------------
    def _cell_map(self) -> dict[tuple[str, Any], str]:
        cells = self.__dict__.get("_cells")
        if cells is None:
            cells = self.__dict__["_cells"] = {}
        return cells

    def cell_of(self, kind: str, rid: Any) -> str:
        return self._cell_map().get(_key(kind, rid), CELL_SKIN)

    def stack_target(self, data: model.GroomData | None = None) -> dict:
        """What the Layers toolbar acts on: the row whose cell was picked last, its cell and its name."""
        if self.cell_row is None:
            return {"kind": "", "id": None, "cell": "", "name": ""}
        data = data or self.data()
        kind, rid = self.cell_row
        return {"kind": kind, "id": rid, "cell": self.cell_of(kind, rid), "name": self._row_name(data, kind, rid)}

    @staticmethod
    def _row_name(data: model.GroomData, kind: str, rid: Any) -> str:
        if kind == "defaults":
            return "All locks"
        if kind == "group":
            g = data.group(rid)
            return (g.name if g else rid) or "(no group)"
        lk = data.lock(rid)
        return (lk.name or f"lock {lk.id}") if lk is not None else f"lock {rid}"

    def _row_locks(self, data: model.GroomData, kind: str, rid: Any) -> list:
        if kind == "defaults":
            return list(data.locks)
        if kind == "group":
            return [lk for lk in data.locks if lk.group == rid]
        lk = data.lock(rid)
        return [lk] if lk is not None else []

    # ------------------------------------------------------------------
    # Rows for the tree
    # ------------------------------------------------------------------
    def _strand(self, data: model.GroomData, kind: str, locks: list) -> str:
        if kind != "locks":
            return "many"
        kinds = {e.kind for e in data.effects if not e.base and e.on and any(e.applies(lk.id, lk.group) for lk in locks)}
        return next((icon for k, icon in STRAND_OF_KIND if k in kinds), "plain")

    def guide_rows(self, data: model.GroomData, kind: str, rid: Any, rows: list[dict] | None = None) -> list[dict]:
        """The Guide stack of a row: the effect rows (top first, with their masks) whose scope takes any of the row's
        locks, Lock tilt's divider kept. Each row and mask carries its owner row (`owner`), since one effect can show
        under several rows."""
        rows = rows if rows is not None else self.effect_rows(data)
        locks = self._row_locks(data, kind, rid)
        ids = None
        if kind != "defaults":
            ids = {e.id for e in data.effects if any(e.applies(lk.id, lk.group) for lk in locks)}
        owner = _key(kind, rid)
        out = []
        for r in rows:
            if r["kind"] != "divider" and ids is not None and r["id"] not in ids:
                continue
            out.append(dict(r, owner=owner, reach=None,
                            masks=[dict(m, owner=owner) for m in r.get("masks", [])]))
        return out

    def attach_cells(self, data: model.GroomData, rows: list[dict]) -> list[dict]:
        """Each lock row (All locks, a group, a lock) gets its cells: which is picked (`cell`), whether it is the one
        the toolbar acts on (`cell_cur`), the Guide cell's strand, and, while Guide is picked, its stack (`guide`)."""
        fx_rows = self.effect_rows(data)

        def put(row: dict) -> None:
            kind = row["kind"]
            if kind not in CELL_ROW_KINDS:
                return
            rid = row["id"]
            cell = self.cell_of(kind, rid)
            locks = self._row_locks(data, kind, rid)
            row["cell"] = cell
            row["cell_cur"] = self.cell_row == _key(kind, rid)
            row["strand"] = self._strand(data, kind, locks)
            row["strands_n"] = len(locks)
            if cell == CELL_GUIDE:
                row["guide"] = self.guide_rows(data, kind, rid, fx_rows)

        for row in rows:
            put(row)
            for child in row.get("children", []):
                put(child)
        return rows

    # ------------------------------------------------------------------
    # Events from the view
    # ------------------------------------------------------------------
    def pick_cell(self, kind: str, rid: Any, cell: str) -> None:
        """A click on a row's Skin or Guide cell: that cell's stack shows under the row and the toolbar acts on it.
        The row is selected as a click on it would (its Properties show). Only a lock row opens: a group row's fold
        also shows its locks, so a click on its cell keeps the fold as it is (the user's report, t147)."""
        if kind not in CELL_ROW_KINDS or cell not in CELLS:
            return
        key = _key(kind, rid)
        self._cell_map()[key] = cell
        self.cell_row = key
        ids = () if kind == "defaults" else (rid,)
        if kind == "locks":   # t147: a group's or All locks' fold is the artist's; a cell click leaves it as it is
            self._open(key)
        self.select(kind, ids)
        self.view.show_tree(self.tree_rows(self.data()))
        self.view.set_selection(self.selection)

    def _open(self, key) -> None:
        """The row whose cell was just picked opens its stack (the view's fold state, `open_row`)."""
        opener = getattr(self.view, "open_row", None)
        if opener is not None:
            opener(key)

    def select_in_stack(self, owner_kind: str, owner_id: Any, kind: str, ids) -> None:
        """A row of a stack was picked (a density layer or a mask, an effect or its mask): its owner row is the one
        the toolbar acts on, and for an effect the reach (Section shape edits that row's locks)."""
        key = _key(owner_kind, owner_id)
        if owner_kind in CELL_ROW_KINDS:
            self.cell_row = key
            self._cell_map()[key] = CELL_GUIDE if kind in ("effect", "effect_mask") else CELL_SKIN
            if kind in ("effect", "effect_mask"):
                self.reach_from = (owner_kind, (owner_id,)) if owner_kind in ("group", "locks") else ("none", ())
        self.select(kind, ids)

    def open_effect(self, effect_id: int | None = None) -> None:
        """Properties' "Effects on this lock" and Section, the Effects menu: the lock row's Guide stack opens (the
        row selected, else the row whose cell was picked last, else All locks), with that effect picked."""
        kind, ids = self.selection
        if kind in ("group", "locks") and ids:
            key = _key(kind, ids[0])
        elif kind == "defaults":
            key = _key(kind, "")
        else:
            key = self.cell_row or _key("defaults", "")
        self._cell_map()[key] = CELL_GUIDE
        self.cell_row = key
        self.reach_from = (key[0], (key[1],)) if key[0] in ("group", "locks") else ("none", ())
        self._open(key)
        data = self.data()
        if effect_id is not None and data.effect(effect_id) is not None:
            self.select("effect", (effect_id,))
        self.view.show_tree(self.tree_rows(data))
        self.view.set_selection(self.selection)

    def section_open(self) -> None:
        """The lock settings' Section row: the lock row's Guide stack opens on Section shape (it edits that row)."""
        self.open_effect(self.data().base_effect("section").id)

    def guide_stacks(self, data: model.GroomData) -> dict:
        """Every open Guide stack (by its row) and the row the toolbar acts on: the view refreshes them in place when
        the effects change, without rebuilding the tree."""
        fx_rows = self.effect_rows(data)
        stacks = {key: self.guide_rows(data, key[0], key[1], fx_rows)
                  for key, cell in self._cell_map().items() if cell == CELL_GUIDE}
        return {"stacks": stacks, "owner": self.cell_row}

    def show_effects(self, data: model.GroomData | None = None) -> None:
        super().show_effects(data)   # type: ignore[misc]   # the head's state (solo, what the tools can do)
        show = getattr(self.view, "show_guides", None)
        if show is not None and self.node is not None:
            show(self.guide_stacks(data or self.data()))
