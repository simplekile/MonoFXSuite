"""
MONO Grooming panel: the effects stack (v0.3, docs/plans/grooming_v0_3.md), the controller's part. Mixed into
`controller.GroomController`; the view's part is `ui_effects.py`.

Picked mockup (t231, the user, 2026-12-16): D, "the shelf". A new groom has no effect. An effect lies on a row of the
lock tree: All locks, a group or a lock, and shows in that row's Guide stack only; the row says in one quiet line what
comes from above ("+ 1 from All locks, Clump replaced"). One of a kind already coming from above is REPLACED on those
locks (`effects.running`), "Add on top instead" runs both; deleting the lower one brings the higher one back. The shelf
over the tree adds to the picked cell (Skin: density and masks, Guide: an effect); the + of the picked row and a cell's
right click do the same; a drag moves an effect, Ctrl + drag copies it, Move to / Copy to do it without dragging.
Section shape and Lock tilt are the lock's own shape: they have no row, a lock's Properties, Shape, edit them
(`reach_from` = the rows the Section editor edits). Inside a row the top effect acts last (Painter's order).
Not built (the user): pinning on the shelf, saved effects.

Every write is ONE adapter call, its own undo step (`apps/houdini/grooming_effects.py`: effects_put, effects_copy,
effects_rehome, effects_step, effects_set, effects_remove, effects_mask_add, effects_section, effects_outline_*; an effect's mask rows use the
density layers' mask_set / mask_remove / mask_fill / paint_enter, which take `model.PAINT_KINDS`). A slider drag
writes once on release.

View state (never in groom_data, never undone): solo (adapter.effects_solo), Color by influence
(adapter.effects_view), the picked shape key and outline point, the tab.
"""

from __future__ import annotations

import math
from typing import Any

from tools.fx.grooming import config, effects_net, limits, model
from tools.fx.grooming import effects as fx

SEL_EFFECT, SEL_EFFECT_MASK = "effect", "effect_mask"
EFFECT_KINDS_SEL = (SEL_EFFECT, SEL_EFFECT_MASK)
LOCK_ROW_KINDS = ("defaults", "group", "locks")

ADD_LABELS: dict[str, str] = {"clump": "Clump", "length": "Length", "frizz": "Frizz", "curl": "Curl", "kink": "Kink",
                              "bend": "Bend"}       # the shelf's order
# a word or two beside the name in the add menu (its search reads them too)
KIND_WORDS: dict[str, str] = {"clump": "gathers strands", "length": "cuts or extends", "curl": "ringlets",
                              "bend": "bends strands", "frizz": "random waves", "kink": "irregular kinks"}
ADD_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Gather", ("clump",)), ("Length", ("length",)), ("Strand shape", ("curl", "bend")), ("Roughen", ("frizz", "kink")))
KIND_LINES: dict[str, str] = {
    "clump": "Gathers strands into clumps, up to 3 levels",
    "length": "Cuts or extends strands, the same or at random",
    "frizz": "Random waves, growing to the tip",
    "curl": "Ringlets around each clump's centre",
    "kink": "Irregular kinks across the strand",
    "bend": "Bends strands down, or along a lock's axis",
}
KIND_TIPS: dict[str, str] = {
    "clump": "Gathers strands into clumps, up to 3 levels (Hair Clump per level, Clump Within Clumps)",
    "curl": "Ringlets: a helix around each clump's centre (or a fixed axis)",
    "kink": "Irregular kinks: noise across the strand (C4D Kink)",
    "frizz": "Random waves along each strand, growing to the tip",
    "length": "Cut or extend the strands",
    "bend": "Bend the strands, toward world down (gravity at rest), a lock axis or at random",
    "section": "Section shape: how a lock's strands are laid out across it",
}
MODE_LABELS = {"normal": "Normal", "multiply": "Multiply", "add": "Add", "subtract": "Subtract", "min": "Min",
               "max": "Max"}
SHAPE_LABELS = {"auto": "Auto", "ellipse": "Ellipse", "box": "Box", "diamond": "Diamond", "star": "Star",
                "drawn": "Drawn"}
SHAPE_TIPS = {
    "auto": "Today's section: the card's own for a mesh lock, the box a drawn lock fills (no strand moves)",
    "ellipse": "Ellipse: the strands laid out in an oval across the lock",
    "box": "Box: a rectangle with rounded corners (Roundness)",
    "diamond": "Diamond: a square turned 45°",
    "star": "Star: points and their inner depth",
    "drawn": "Drawn: an outline you edit below (8 to 64 points, star-shaped from the centre)",
}
SOLO_TEXT = "Solo is a view state: it is not saved and never published"
# What solo does, as the build runs it (`grooming_fx.solo_view`): the other effects stop, the lock's own shape (Section
# shape, Lock tilt) stays.
SOLO_RULE = "while an effect is soloed every other effect stops; the locks keep their section shape and tilt"
NO_EFFECT = "No effect: strands follow the mesh"
NEW_OUTLINE = "section:new"   # the adapter's effects_section(..., outline=) names the outline it makes so
DRAWN_POINTS = 16          # a drawn outline made from a preset starts with this many points
RAMP_SPAN_CM = 40.0        # the ramp editor's span when its unit is cm and no lock is measured


def _soloed_out(e, solo) -> bool:
    """The effect stops while `solo` is soloed: not in it (the lock's own shape always runs, SOLO_RULE)."""
    return bool(solo) and not e.base and e.id not in solo


def _pct(v: float) -> int:
    return int(round(float(v) * 100))


def _fmt(v: float) -> str:
    return f"{v:.3g}" if abs(v) < 1000 else f"{v:.0f}"


def shape_word(key: dict, outlines: dict | None = None) -> str:
    shape = key.get("shape", "auto")
    if shape.startswith(config.SECTION_REF):
        sid = int(shape[len(config.SECTION_REF):])
        name = (outlines or {}).get(sid, {}).get("name") if outlines else None
        return name or "Drawn"
    return SHAPE_LABELS.get(shape, shape)


def section_words(spec: dict | None, outlines: dict | None = None) -> str:
    """"Star to flat box" / "Ellipse" / "Today's": a section setting in a few words."""
    if spec is None:
        return SHAPE_LABELS["auto"]
    keys = spec.get("keys") or [{"shape": "auto"}]
    first, last = keys[0], keys[-1]
    a = shape_word(first, outlines)
    if len(keys) == 1:
        return a
    b = shape_word(last, outlines)
    if last.get("aspect") is not None and last["aspect"] < 0.6:
        b = f"flat {b.lower()}"
    return f"{a} to {b.lower() if b != b.upper() else b}" if a != b or len(keys) > 2 else a


def preset_name(key: dict) -> str:
    shape = key.get("shape", "auto")
    return "drawn" if shape.startswith(config.SECTION_REF) else shape


class EffectsMixin:
    """The effects-stack actions of GroomController (it provides adapter, view, node, selection, _run, refresh,
    data, unit_cm, _infos, lock_ids_of, paint_on / paint_off, brush_state, _call)."""

    reach_from: tuple[str, tuple] = ("none", ())
    section_key: int = 0          # the picked shape key (view state)
    section_point: int | None = None   # the picked point of a drawn outline (view state)
    solo_ids: tuple[int, ...] = ()
    influence_id: int | None = None
    _fx_network: dict | None = None

    # ------------------------------------------------------------------
    # View state read from the adapter
    # ------------------------------------------------------------------
    def effects_view_state(self) -> None:
        """Solo and Color by influence as the node holds them (another panel, undo of nothing: they are not undone)."""
        if self.node is None:
            return
        for name, attr in (("effects_solo_ids", "solo_ids"), ("effects_view_id", "influence_id")):
            if attr == "influence_id" and not config.SHOW_INFLUENCE:
                self.influence_id = None          # hidden until v0.3.1 (config.SHOW_INFLUENCE)
                continue
            fn = getattr(self.adapter, name, None)
            if fn is None:
                continue
            try:
                value = fn(self.node)
            except Exception:
                continue
            setattr(self, attr, tuple(value) if attr == "solo_ids" else value)
        net = getattr(self.adapter, "effects_network", None)
        try:
            self._fx_network = net(self.node) if net is not None else None
        except Exception:
            self._fx_network = None

    # ------------------------------------------------------------------
    # The stack's rows
    # ------------------------------------------------------------------
    @staticmethod
    def owner_of(kind: str, rid: Any) -> tuple:
        """The effects' owner (`effects.Effect.owner`) of a tree row."""
        return ("group", rid) if kind == "group" else ("locks", (rid,)) if kind == "locks" else ("all",)

    @staticmethod
    def row_of(owner: tuple) -> tuple[str, Any]:
        """The tree row (kind, id) an owner shows under: the first lock of several."""
        return ("group", owner[1]) if owner[0] == "group" else ("locks", owner[1][0]) if owner[0] == "locks" and owner[1] \
            else ("defaults", "")

    @staticmethod
    def owner_name(data: model.GroomData, owner: tuple) -> str:
        if owner[0] == "group":
            g = data.group(owner[1])
            return (g.name if g else owner[1]) or "(no group)"
        if owner[0] == "locks":
            if len(owner[1]) != 1:
                return f"{len(owner[1])} locks"
            lk = data.lock(owner[1][0])
            return (lk.name or f"lock {lk.id}") if lk else f"lock {owner[1][0]}"
        return "All locks"

    def owner_words(self, data: model.GroomData, owner: tuple) -> str:
        """"hair_bang, 20 locks", "All locks, 61 locks", "hair_bang_05", "3 locks"."""
        name, n = self.owner_name(data, owner), len(data.locks_of(owner))
        return name if owner[0] == "locks" else f"{name}, {n} lock{'s' if n != 1 else ''}"

    def add_target(self, data: model.GroomData) -> tuple:
        """The row(s) the shelf, the + and the keys add to: the lock rows selected (several locks: all of them), the row
        an effect or a layer was picked under, the row whose cell was picked, else All locks."""
        kind, ids = getattr(self, "selection", ("none", ()))
        if kind == "group":
            return ("group", ids[0])
        if kind == "locks" and ids:
            live = tuple(sorted(i for i in ids if data.lock(i) is not None))
            if live:
                return ("locks", live)
        if kind == "defaults":
            return ("all",)
        row = getattr(self, "cell_row", None)
        if row is not None and (row[0] == "defaults" or (data.group(row[1]) if row[0] == "group" else data.lock(row[1]))
                                is not None):
            return self.owner_of(*row)
        return ("all",)

    def effect_facts(self, data: model.GroomData, owner: tuple) -> dict:
        """What reaches a row from the rows above it: {"runs": [effects], "replaced": {id: the id that replaces it
        there}, "off": [...]}, bottom first."""
        out: dict[str, Any] = {"runs": [], "replaced": {}, "off": []}
        if owner[0] == "all":
            return out
        level = fx.LEVELS[owner[0]]
        upto = [e for e in data.effects if e.level <= level and not e.base]
        rows = [(i, data.lock(i).group) for i in owner[1] if data.lock(i) is not None] if owner[0] == "locks" \
            else [(-1, owner[1])]
        for i, gid in rows:
            run = fx.running(upto, i, gid)
            by = {e.kind: e.id for e in run if not e.on_top}
            ids = {e.id for e in run}
            for e in upto:
                if e.level >= level or not e.applies(i, gid):
                    continue
                if not e.on:
                    where = out["off"]
                elif e.id in ids:
                    where = out["runs"]
                else:
                    out["replaced"][e.id] = by[e.kind]
                    continue
                if e not in where:
                    where.append(e)
        for e in out["runs"]:            # replaced on some of several picked locks only: it runs there
            out["replaced"].pop(e.id, None)
        return out

    def inherited_words(self, data: model.GroomData, owner: tuple, brief: bool = False) -> str:
        """The quiet line under a row: "+ 2 from All locks", "+ 1 from All locks, Clump replaced". `brief`: what runs
        comes alone when a whole row above is replaced ("+ 1 from hair_bang"), else "Clump replaced": the full line was cut
        in a docked panel and is the note's tooltip."""
        facts = self.effect_facts(data, owner)
        parts, gone_parts = [], []
        sources: list[tuple] = []
        for e in data.added_effects():
            if (e in facts["runs"] or e.id in facts["replaced"]) and e.owner() not in sources:
                sources.append(e.owner())
        for src in sorted(sources, key=lambda o: fx.LEVELS[o[0]]):
            n = sum(e.owner() == src for e in facts["runs"])
            gone = [data.effect(i).name for i in facts["replaced"] if data.effect(i).owner() == src]
            name = self.owner_name(data, src)
            if n:
                parts.append(f"+ {n} from {name}" + (f", {', '.join(gone)} replaced" if gone else ""))
            else:
                gone_parts.append(', '.join(gone) + ("" if brief else f" from {name}") + " replaced")
        return "; ".join(parts if brief and parts else parts + gone_parts)

    def _replaces(self, data: model.GroomData) -> dict[int, dict[int, list[int]]]:
        """{effect: {effect it replaces: the locks where it does}} over the groom."""
        out: dict[int, dict[int, list[int]]] = {}
        for lk in data.locks:
            for gone, by in data.replaced_on(lk.id).items():
                out.setdefault(by, {}).setdefault(gone, []).append(lk.id)
        return out

    def mask_row(self, data: model.GroomData, m: model.MaskLayer, e: fx.Effect) -> dict:
        kind = "paint" if m.kind in model.PAINT_KINDS else "fill"
        return {"kind": SEL_EFFECT_MASK, "id": m.id, "layer": kind, "name": m.name, "on": m.on, "mode": m.mode,
                "mode_text": MODE_LABELS.get(m.mode, m.mode), "opacity": _pct(m.opacity), "value": m.value,
                "effect": e.id, "effect_on": e.on, "painting": m.id == getattr(self, "paint_layer_id", None)}

    def value_words(self, e: fx.Effect) -> str:
        """The effect's main number on its row: "0.2", "0.85 to 1", "0.4 cm", "30°"."""
        p = e.params
        if e.kind == "clump":
            return _fmt(p["blend"])
        if e.kind == "frizz":
            return _fmt(p["value"])
        if e.kind == "length":
            if p["mode"] != "multiply":
                return f"{_fmt(p['value'])} cm"
            lo, hi = sorted((p["random_min"] * p["value"], p["random_max"] * p["value"]))
            return _fmt(hi) if abs(hi - lo) < 1e-6 else f"{_fmt(lo)} to {_fmt(hi)}"
        if e.kind == "curl":
            return f"{_fmt(p['radius_cm'])} cm"
        if e.kind == "kink":
            return f"{_fmt(p['amplitude_cm'])} cm"
        if e.kind == "bend":
            return f"{_fmt(p['angle_deg'])}°"
        return ""

    def effect_row(self, data: model.GroomData, e: fx.Effect, replaces: dict, lost: set) -> dict:
        solo = set(self.solo_ids)
        warn = ""
        if e.kind == "curl" and fx.curl_over_target(fx.curl_turns_max(e.params)):
            warn = (f"Dense curl: over {config.CURL_TARGET_TURNS_PER_CM:g} turns/cm, where the cook target (3x the"
                    " points, 2x the cook) is stated. Measured, not refused")
        owner = e.owner()
        names = []
        for i in replaces.get(e.id, {}):
            n = self.owner_name(data, data.effect(i).owner())
            if n not in names:
                names.append(n)
        after = f"replaces {', '.join(names)}" if names else ""
        if owner[0] == "locks" and len(owner[1]) > 1:    # one effect on several locks: an edit changes them all
            after = f"on {len(owner[1])} locks" + (f", {after}" if after else "")
        if e.id in lost:
            after = "no group" if owner[0] == "group" else "no lock"
        masks = [self.mask_row(data, m, e) for m in reversed(data.effect_masks(e.id))]
        tip = KIND_TIPS.get(e.kind, "") + f". Acts on {self.owner_words(data, owner)}"
        if names:
            tip += f", in place of the {config.EFFECT_LABELS[e.kind]} on {', '.join(names)}"
        if e.id in lost:
            tip += (". The groom no longer has it: move the effect to another row, or delete it")
        return {"kind": SEL_EFFECT, "id": e.id, "effect": e.kind, "name": e.name or config.EFFECT_LABELS[e.kind],
                "on": e.on, "base": False, "pinned": False, "opacity": _pct(e.opacity), "value": self.value_words(e),
                "after": after, "on_top": e.on_top, "solo": e.id in solo, "soloed_out": _soloed_out(e, solo),
                "lost": e.id in lost, "warn": warn, "masks": masks, "tip": tip}

    def effect_rows(self, data: model.GroomData) -> list[dict]:
        """Every effect of the groom, top first, each with its mask rows (top first); `cells.guide_rows` picks a tree
        row's own from them."""
        replaces = self._replaces(data)
        lost = {e.id for e in data.lost_effects()}
        return [self.effect_row(data, e, replaces, lost) for e in reversed(data.added_effects())]

    def _skin_target(self, data: model.GroomData) -> str:
        """The row a new density layer goes on (`layers._new_owner`), as the shelf's head says it."""
        owner = self._new_owner(data)
        if isinstance(owner, str):
            return "one lock at a time"
        return self.owner_name(data, ("group", owner["group"]) if owner["scope"] == "group" else
                               ("locks", tuple(owner["locks"])) if owner["scope"] == "locks" else ("all",))

    def _row_stack(self, data: model.GroomData, e: fx.Effect) -> tuple[tuple, list[fx.Effect]]:
        """(owner, effects bottom first) of the row an effect is picked under: one of its locks when several share it."""
        row = getattr(self, "cell_row", None)
        if row is not None:
            owner = self.owner_of(*row)
            mine = data.effects_of(owner)
            if e in mine:
                return owner, mine
        owner = e.owner()
        if owner[0] == "locks" and owner[1]:
            owner = ("locks", (owner[1][0],))
        return owner, data.effects_of(owner)

    def effects_head(self, data: model.GroomData) -> dict:
        kind, ids = self.selection
        sel = self._selected_effect(data)
        if sel is not None and sel.base:
            sel = None
        _owner, mine = self._row_stack(data, sel) if sel is not None else ((), [])
        index = mine.index(sel) if sel in mine else -1
        target = self.add_target(data)
        added = len(data.added_effects())
        return {"count": added, "added": added, "solo": bool(self.solo_ids),
                "target": self.owner_name(data, target), "target_words": self.owner_words(data, target),
                "skin_target": self._skin_target(data),
                "can_mask": sel is not None, "can_delete": kind == SEL_EFFECT_MASK or sel is not None,
                "can_up": 0 <= index < len(mine) - 1, "can_down": index > 0, "can_copy": sel is not None,
                "addable": [(k, ADD_LABELS[k], KIND_TIPS[k]) for k in ADD_LABELS],
                "solo_note": SOLO_TEXT if self.solo_ids else "",
                "network": dict(self._fx_network or {})}

    def show_effects(self, data: model.GroomData | None = None) -> None:
        show = getattr(self.view, "show_effects", None)
        if show is None or self.node is None:
            return
        data = data or self.data()
        show(self.effect_rows(data), self.effects_head(data))

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------
    def select_effect(self, kind: str, ids) -> None:
        data = self.data()
        target = data.effect(ids[0]) if kind == SEL_EFFECT else data.mask(ids[0]) if ids else None
        if target is None or (kind == SEL_EFFECT_MASK and target.kind not in config.EFFECT_MASK_KINDS):
            self.selection = ("none", ())
        else:
            self.selection = (kind, (ids[0],))
        if kind == SEL_EFFECT and target is not None and target.kind == "section":
            self.section_key = min(self.section_key, len(self._section_spec(data)[0]["keys"]) - 1)
        paint = getattr(self, "paint_layer_id", None)
        if paint is not None and (kind != SEL_EFFECT_MASK or ids[0] != paint):
            # the brush follows the selection: another paint mask takes it, anything else ends Paint
            if kind == SEL_EFFECT_MASK and target is not None and target.kind in model.PAINT_KINDS:
                self.paint_on(ids[0], quiet=True)
            else:
                self.paint_off()
        self.view.show_properties(self.properties(data))
        self.show_effects(data)
        self.view.set_selection(self.selection)   # the row picked (the Locks tab's rows stay as they are)
        self.show_tools(data)
        if self.influence_id is not None and kind == SEL_EFFECT and target is not None and target.kind != "tilt"                 and self.influence_id != target.id:
            self.set_influence(target.id, quiet=True)   # Color by influence follows the selected effect

    def note_lock_selection(self, kind: str, ids) -> None:
        """A lock row was selected (Locks tab): the Effects tab marks what reaches it, Section shape edits it."""
        if kind in LOCK_ROW_KINDS:
            if (kind, tuple(ids)) != self.reach_from:
                self.reach_from = (kind, tuple(ids))
                self.section_key = 0
        elif kind == "none":
            self.reach_from = ("none", ())

    def effects_drop_gone(self, data: model.GroomData) -> None:
        kind, ids = self.selection
        if kind == SEL_EFFECT and data.effect(ids[0]) is None:
            self.selection = ("none", ())
        elif kind == SEL_EFFECT_MASK:
            m = data.mask(ids[0])
            if m is None or m.kind not in config.EFFECT_MASK_KINDS:
                if getattr(self, "paint_layer_id", None) == ids[0]:
                    self.paint_off()
                self.selection = ("none", ())
        rk, rids = self.reach_from
        if rk == "locks":
            kept = tuple(i for i in rids if data.lock(i) is not None)
            self.reach_from = ("locks", kept) if kept else ("none", ())
        self.solo_ids = tuple(i for i in self.solo_ids if data.effect(i) is not None)

    def _selected_effect(self, data: model.GroomData) -> fx.Effect | None:
        kind, ids = self.selection
        if kind == SEL_EFFECT:
            return data.effect(ids[0])
        if kind == SEL_EFFECT_MASK:
            m = data.mask(ids[0])
            return data.effect(m.parent) if m is not None and m.parent is not None else None
        return None

    # ------------------------------------------------------------------
    # Properties of an effect, a mask row
    # ------------------------------------------------------------------
    def _slider(self, key: str, label: str, value: float, rng: tuple[float, float], unit: str = "",
                tip: str = "", scale: float = 1.0, integer: bool = False) -> dict:
        return {"type": "slider", "key": key, "label": label, "value": float(value), "range": rng, "unit": unit,
                "tip": tip, "scale": scale, "integer": integer}

    @staticmethod
    def _choice(key: str, label: str, value: str, choices: list[tuple[str, str]], tip: str = "") -> dict:
        return {"type": "choice", "key": key, "label": label, "value": value, "choices": choices, "tip": tip}

    @staticmethod
    def _segment(key: str, label: str, value: str, choices: list[tuple[str, str, str]], tip: str = "") -> dict:
        """Joined buttons, one checked: (value, text, tip) each."""
        return {"type": "segment", "key": key, "label": label, "value": value, "choices": choices, "tip": tip}

    def _per_rows(self, data: model.GroomData, e: fx.Effect, what: str) -> list[dict]:
        """t251: Length's / Frizz's draw per strand or per clump, and a line where per clump falls back to per strand."""
        out = [self._segment("per", "Per", e.params.get("per", "strand"),
                             [("strand", "Strand", f"Each strand its own {what}"),
                              ("clump", "Clump", f"One {what} a clump (its finest level): its strands as one body,"
                                                 " as Guide Process on child guides. Needs a Clump before it")],
                             "Who shares the random draw")]
        if e.params.get("per") == "clump":
            reached = alone = 0
            for lk in data.locks:
                try:
                    stack = [x for x in data.lock_stack(lk.id, self.solo_ids) if effects_net.acts(x)]
                except KeyError:
                    continue
                per = effects_net.per_clump(stack, e.id)
                if per is None:
                    continue
                reached += 1
                alone += 0 if per else 1
            if alone and alone == reached:
                out.append(self._note("No Clump acts before it: per strand.", warn=True))
            elif alone:
                out.append(self._note(f"No Clump acts before it on {alone} of {reached} locks: per strand there.",
                                      warn=True))
        return out

    @staticmethod
    def _note(text: str, warn: bool = False) -> dict:
        return {"type": "warn" if warn else "note", "text": text}

    def _density_mean(self, data: model.GroomData, e: fx.Effect) -> float:
        ids = [lk.id for lk in data.locks if e.applies(lk.id, lk.group)] or [lk.id for lk in data.locks]
        if not ids:
            return model.BUILTIN_DEFAULTS["density"]
        return sum(data.resolve(i)["density"] for i in ids) / len(ids)

    def _curl_cost(self, data: model.GroomData, e: fx.Effect) -> dict:
        """The points bar (Q16 B): points of the groom with this curl over without it, from the measured locks."""
        turns = fx.curl_turns_max(e.params)
        infos = [i for i in self._infos.values()]
        pts = None
        read = getattr(self.adapter, "geo_stats", None)
        if read is not None and self.node is not None:
            try:
                st = read(self.node, None) or {}
                if st.get("prims"):
                    pts = st["points"] / st["prims"]
            except Exception:
                pts = None
        estimated = pts is None
        seg = max(1, int(round((pts or 32.0) - 1)))
        before = after = 0.0
        capped = 0
        for info in infos:
            lk = data.lock(info.id)
            if lk is None or lk.excluded:
                continue
            n = max(info.strands, 0)
            reach = e.on and e.applies(lk.id, lk.group)
            length_cm = info.length * self.unit_cm
            s, cap = fx.curl_segments(length_cm, turns, seg) if reach else (seg, False)
            capped += n if cap else 0
            before += n * (seg + 1)
            after += n * ((s if reach else seg) + 1) if reach else n * (seg + 1)
        ratio = after / before if before else 1.0
        over = fx.curl_over_target(turns)
        text = ""
        if over:
            text = (f"Dense curl: about {ratio:.1f}x the points of this groom. The 3x points / 2x cook target holds up"
                    f" to {config.CURL_TARGET_TURNS_PER_CM:g} turns/cm; denser curls are measured, not refused.")
        if capped:
            text += (" " if text else "") + (f"{capped:,} strands would need more than {config.CURL_POINTS_CAP}"
                                             " points: capped there, so their curl is angular.")
        return {"ratio": ratio, "target": config.CURL_TARGET_POINTS_X, "top": 10.0, "over": over, "text": text,
                "measured": bool(infos), "estimated": estimated, "turns": turns}

    def _kind_params(self, data: model.GroomData, e: fx.Effect) -> list[dict]:
        p, u = e.params, max(self.unit_cm, 1e-9)
        out: list[dict] = []
        if e.kind == "clump":
            out.append({"type": "levels", "key": "levels", "label": "Levels", "value": len(p["levels"]),
                        "range": config.EFFECT_CLUMP_LEVELS})
            density = self._density_mean(data, e)
            for k, lv in enumerate(p["levels"]):
                out.append({"type": "head", "text": f"Level {k + 1}"})
                out.append(self._slider(f"levels/{k}/size", "Size", lv["size"], (0.0, 2.0 / u), "cm",
                                        "Clump radius (Hair Clump › Clump Size)", scale=u))
                out.append(self._slider(f"levels/{k}/tightness", "Tightness", lv["tightness"], (0.0, 1.0), "",
                                        "How close the strands come to the clump's centre (Hair Clump › Tightness)"))
                out.append({"type": "profile", "key": f"levels/{k}/profile", "label": "Profile",
                            "value": lv.get("profile"),
                            "default": [list(x) for x in config.CLUMP_PROFILE_DEFAULT],
                            "max_keys": config.CLUMP_PROFILE_KEYS,
                            "tip": "Hair Clump › Clump Profile: the clump's tightness along its length, root left, tip"
                                   " right (1: strands stay where they are, 0: drawn to the clump's centre)."
                                   " Default: Hair Clump's own (smooth)"})
                if fx.clump_level_warns(lv["size"] * u, density):
                    out.append(self._note(
                        f"Level {k + 1} is under {config.CLUMP_LEVEL_MIN_SPACINGS:g}x the strand spacing"
                        f" ({1 / math.sqrt(density):.2f} cm at {density:.0f} /cm²): about half its clumps are single"
                        " strands.", warn=True))
            out += [self._note(t, warn=True) for t in self.clump_size_warnings(data, e)]
            out.append(self._slider("stray_rate", "Stray share", p["stray_rate"], (0.0, 1.0), "",
                                    "Hair Clump › Stray Rate: the share of strands allowed to stray from their clump"))
            stray = self._slider("stray_amount", "Stray amount", p["stray_amount"], (0.0, 1.0), "",
                                 "Hair Clump › Stray Amount: how far a straying strand leaves its clump (higher, the"
                                 " clump pulls it less). No strand strays while Stray share is 0")
            stray["enabled"] = p["stray_rate"] > 0.0
            out.append(stray)
            out.append(self._slider("crossover", "Crossover", p["crossover"], (0.0, 1.0), "",
                                    "Strands that cross to a neighbouring clump"))
            out.append({"type": "toggle", "key": "preserve_length", "label": "Preserve length",
                        "value": bool(p["preserve_length"]),
                        "tip": "Hair Clump › Preserve Length Differences: a clump's strands keep their own lengths;"
                               " off, every strand is moved toward the clump and their tips meet."
                               " Always off on a lock whose tip you opened (Edit points, last handle)"})
            out.insert(0, self._slider("blend", "Blend", p["blend"], (0.0, 1.0), "",
                                       "Hair Clump › Blend: 0 no clumping, 1 fully gathered."
                                       f" A new Clump starts at {_fmt(config.CLUMP_BLEND_NEW)}"))
        elif e.kind == "curl":
            out.append(self._slider("radius_cm", "Radius", p["radius_cm"], (0.0, 3.0), "cm", "Radius of the helix"))
            out.append(self._slider("turns_per_cm", "Turns", p["turns_per_cm"], (0.0, 1.0), "/cm",
                                    "Turns per cm along the strand"))
            out.append(self._slider("phase_random", "Phase random", p["phase_random"], (0.0, 1.0), "",
                                    "0: a clump's strands curl in step (ringlets), 1: each strand its own phase"))
            out.append(self._choice("direction", "Around", p["direction"],
                                    [("strand", "The clump's centre"), ("axis", "A fixed axis")],
                                    "What the helix turns around"))
            out.append({"type": "cost", **self._curl_cost(data, e)})
        elif e.kind == "kink":
            out.append(self._slider("amplitude_cm", "Amplitude", p["amplitude_cm"], (0.0, 2.0), "cm",
                                    "The p95 offset across the strand"))
            out.append(self._slider("frequency_x", "Frequency X", p["frequency_x"], (0.0, 2.0), "/cm",
                                    "Kinks per cm along the strand, across its width"))
            out.append(self._slider("frequency_y", "Frequency Y", p["frequency_y"], (0.0, 2.0), "/cm",
                                    "Kinks per cm along the strand, across its thickness"))
            out.append({"type": "toggle", "key": "limit_frequency", "label": "Limit to the strand's points",
                        "value": bool(p["limit_frequency"]),
                        "tip": "As Guide Process › Frizz › Limit Frequency: today's 0.74 cm segments carry up to"
                               " ~0.5 kinks per cm. Off: denser kinks need more points"})
            if p["limit_frequency"] and max(p["frequency_x"], p["frequency_y"]) > fx.kink_frequency(9.0, 0.74):
                out.append(self._note(f"Limited to the strand's points: about {fx.kink_frequency(9.0, 0.74):.2f} per"
                                      " cm on today's 0.74 cm segments."))
        elif e.kind == "frizz":
            out.append(self._slider("amplitude", "Amplitude", p["amplitude"], (0.0, 2.0 / u), "cm",
                                    "Size of the waves", scale=u))
            out.append(self._slider("frequency", "Frequency", p["frequency"], (0.0, 40.0), "",
                                    "Waves over the whole strand"))
            out.append(self._slider("random_frequency", "Random frequency", p["random_frequency"], (0.0, 1.0)))
            out.append(self._slider("tip_bias", "Tip bias", p["tip_bias"], (0.0, 4.0), "",
                                    "1: grows linearly to the tip (today's frizz)"))
            out += self._per_rows(data, e, "wave")
            out.insert(0, self._slider("value", "Strength", p["value"], (0.0, 1.0), "", "0 no frizz, 1 the whole"
                                       " Amplitude"))
        elif e.kind == "length":
            out.append(self._choice("mode", "Mode", p["mode"], [(m, m.capitalize()) for m in fx.LENGTH_MODES]))
            out.append(self._choice("method", "Method", p["method"],
                                    [("cut", "Cut or extend"), ("scale", "Scale")]))
            # Multiply's is a factor; the others' is a length in cm (the slider's span only: typing goes past it)
            span, unit = {"multiply": ((0.0, 2.0), ""), "set": ((0.0, 100.0), "cm")}.get(p["mode"], ((0.0, 30.0), "cm"))
            out.append(self._slider("value", "Value", p["value"], span, unit))
            out.append(self._slider("random_min", "Random min", p["random_min"], (0.0, 2.0)))
            out.append(self._slider("random_max", "Random max", p["random_max"], (0.0, 2.0)))
            out.append(self._slider("cull_below_cm", "Cull below", p["cull_below_cm"], (0.0, 10.0), "cm",
                                    "Strands shorter than this after the effect are removed"))
            out += self._per_rows(data, e, "length factor")
        elif e.kind == "bend":
            out.append(self._choice("axis", "Toward", p["axis"],
                                    [("down", "World down (at rest)"), ("lock_width", "Lock width axis"),
                                     ("lock_thick", "Lock depth axis"), ("random", "Random")]))
            out.append(self._slider("angle_deg", "Angle", p["angle_deg"], (-180.0, 180.0), "°"))
            out.append(self._slider("start", "Start", p["start"], (0.0, 1.0), "",
                                    "Share of the strand from the root where the bend starts"))
            if p["axis"] == "down":
                out.append(self._note("World down is gravity at rest: in a shot it turns with the head."))
        for s in out:
            if s["type"] == "slider":     # "levels/0/size" -> size
                s["limit"] = limits.effect_limit(e.kind, s["key"].rsplit("/", 1)[-1], e.params.get("mode"))
        return out

    def clump_size_warnings(self, data: model.GroomData, e: fx.Effect) -> list[str]:
        """B2's finding (t109, plan "B2 HDA"): a clump level nests inside the clumps already made (Clump Within Clumps on
        `clumpid`), so a level as large as or larger than the one it nests in gives FEWER clumps (sizes 2.4 / 1.2 / 0.6
        cm: 131 ids, then 25). Said, never refused: within the effect, and against the finest level of a Clump that runs
        before it (under it in the stack)."""
        u = max(self.unit_cm, 1e-9)
        sizes = [float(lv["size"]) for lv in e.params.get("levels", [])]
        out = []
        for k in range(1, len(sizes)):
            if sizes[k] >= sizes[k - 1] - 1e-12:
                out.append(f"Level {k + 1} ({sizes[k] * u:.2f} cm) is not smaller than level {k} ({sizes[k - 1] * u:.2f}"
                           f" cm): it nests in level {k}'s clumps and gives fewer clumps. Make each level smaller.")
        for prev in self._clumps_before(data, e) if sizes else ():
            finest = float(prev.params["levels"][-1]["size"])
            if sizes[0] >= finest - 1e-12:
                out.append(f"Level 1 ({sizes[0] * u:.2f} cm) is not smaller than {prev.name}'s finest level"
                           f" ({finest * u:.2f} cm), which runs before it: it nests in those clumps and gives fewer."
                           f" Make it smaller, or move it under {prev.name}.")
                break
        out += self._clump_over_lock(data, e, sizes)
        return out

    def _clumps_before(self, data: model.GroomData, e: fx.Effect) -> list[fx.Effect]:
        """The Clumps whose clumps this one nests in: on each lock it runs on, the last one that runs there before it. One
        it replaces, or one on other locks, never does."""
        out: list[fx.Effect] = []
        for i in data.locks_of(e.owner()):
            run = data.effects_on(i)
            if e.id not in run:
                continue
            before = [x for x in map(data.effect, run[:run.index(e.id)]) if x.kind == "clump" and x.params.get("levels")]
            if before and before[-1] not in out:
                out.append(before[-1])
        return out

    def _clump_over_lock(self, data: model.GroomData, e: fx.Effect, sizes: list[float]) -> list[str]:
        """t113 should fix 5: a level whose radius is larger than the locks it runs in (90 cm on Helen) makes each of
        them one clump. A lock's radius: the larger of its skin region's disc and half its measured width. Said when the
        level is larger than at least half the measured locks in its scope (the real Helen's smallest locks are 0.36-0.59
        cm: the default 0.6 cm level would have warned on a fresh groom); never refused."""
        u = max(self.unit_cm, 1e-9)
        radii = []
        for lk in data.locks:
            info = self._infos.get(lk.id)
            if info is None or not e.applies(lk.id, lk.group):
                continue
            radii.append(max(math.sqrt(max(float(info.region_area_cm2), 0.0) / math.pi), float(info.width) * u / 2.0))
        out = []
        if not radii:
            return out
        for k, size in enumerate(sizes):
            r = size * u
            over = sum(1 for x in radii if r > x)
            if over and 2 * over >= len(radii):
                out.append(f"Level {k + 1} ({r:.2f} cm) is larger than {over} of its {len(radii)} locks (the largest is"
                           f" {max(radii):.2f} cm in radius): each of those is one clump. Make it smaller.")
        return out

    def _spread(self, e: fx.Effect) -> list[dict]:
        out = [self._slider("opacity", "Opacity", e.opacity, (0.0, 1.0), "%", "How much of the effect: 0 none",
                             scale=100.0),
                self._slider("amount", "Amount", e.amount, (0.0, 1.0), "%",
                             "Share of strands it touches (a random draw per strand and seed)", scale=100.0),
                self._slider("variation", "Variation", e.variation, (0.0, 1.0), "",
                             "Random spread of its strength per strand"),
                self._slider("seed", "Seed", e.seed, (0.0, 100.0), "", "The random draw of Amount and Variation",
                             integer=True)]
        for s in out:
            s["limit"] = limits.EFFECT_ROW[s["key"]]
        return out

    def _influence(self, data: model.GroomData, e: fx.Effect) -> dict:
        masks = data.effect_masks(e.id)
        words = ", ".join(f"{m.name} ({MODE_LABELS.get(m.mode, m.mode).lower()}, {_pct(m.opacity)})"
                          for m in reversed(masks)) if masks else "none"
        lengths = [i.length * self.unit_cm for i in self._infos.values()]
        span = max(lengths) if lengths else RAMP_SPAN_CM
        return {"masks": words, "has_masks": bool(masks), "mask_ids": [m.id for m in masks], "ramp": e.ramp,
                "masks_tip": "No mask: it acts on the whole lock" if not masks else "", "span_cm": float(math.ceil(span))}

    def where_words(self, data: model.GroomData, e: fx.Effect) -> str:
        """"On hair_bang: changes 18 locks. hair_bang_05 and hair_bang_08 have their own." """
        mine = data.locks_of(e.owner())
        other: dict[int, int] = {}
        for i in mine:
            by = data.replaced_on(i).get(e.id)
            if by is not None:
                other[i] = by
        n = len(mine) - len(other)
        name = self.owner_name(data, e.owner())
        if e in data.lost_effects():
            return f"On {'a group' if e.scope == 'group' else 'a lock'} the groom no longer has: changes nothing."
        if not e.on:
            return f"On {name}: off, changes nothing."
        text = f"On {name}: changes {n} lock{'s' if n != 1 else ''}."
        groups = []                       # whole groups by their name, the rest by lock
        left = dict(other)
        for g in data.groups:
            ids = set(data.locks_of(("group", g.id)))
            if ids and e.scope == "all" and ids <= set(left) and any(
                    data.effect(left[i]).scope == "group" for i in ids):
                groups.append(g.name or g.id)
                left = {i: b for i, b in left.items() if i not in ids}
        names = groups + [data.lock(i).name or f"lock {i}" for i in left]
        if names:
            shown = names[:3] if len(names) > 3 else names
            tail = f" and {len(names) - 3} more" if len(names) > 3 else ""
            joined = ", ".join(shown) + tail if tail or len(shown) == 1 else ", ".join(shown[:-1]) + f" and {shown[-1]}"
            text += f" {joined} {'has its' if len(names) == 1 else 'have their'} own."
        if e.scope == "locks" and len(e.locks) > 1:
            text += " An edit changes them all."
        return text

    def effect_properties(self, data: model.GroomData) -> dict:
        kind, ids = self.selection
        if kind == SEL_EFFECT_MASK:
            return self.effect_mask_properties(data)
        e = data.effect(ids[0])
        if e is None:
            return {"kind": "none", "title": "", "settings": [], "measured": []}
        word = config.EFFECT_LABELS[e.kind]
        props: dict[str, Any] = {"kind": SEL_EFFECT, "id": e.id, "effect": e.kind, "title": e.name or word,
                                 "subtitle": KIND_LINES.get(e.kind, ""), "on": e.on,
                                 "base": e.base, "settings": [], "measured": []}
        if e.kind == "section":          # the lock's own shape, opened from its Properties
            kind_, ids_, name = self._section_level(data)
            props["subtitle"] = f"The cross-section of {name}"
            props["back"] = name
            props["section"] = self.section_properties(data)
            props["notes"] = []
            return props
        owner, _mine = self._row_stack(data, e)
        props["row"] = self.row_of(owner)
        props["where"] = self.where_words(data, e)
        props["params"] = self._kind_params(data, e)
        props["spread"] = self._spread(e)
        props["influence"] = self._influence(data, e)
        solo = set(self.solo_ids)
        # W1 (notes 3, 21): no line comes and goes above the On button (it moved the panel); the button says On /
        # Off with the eye's state, the subtitle says "not soloed", the sentences are tooltips
        props["notes"] = []
        props["on_tip"] = ("On: click to turn it off" if e.on else
                           "Off: the groom grows as if it were not there. Click to turn it on")
        if _soloed_out(e, solo):
            props["subtitle"] += "; not soloed"
            props["subtitle_tip"] = f"Not soloed: {SOLO_RULE} (view only)"
        props["influence_on"] = self.influence_id == e.id
        return props

    def effect_mask_properties(self, data: model.GroomData) -> dict:
        m = data.mask(self.selection[1][0])
        if m is None:
            return {"kind": "none", "title": "", "settings": [], "measured": []}
        e = data.effect(m.parent) if m.parent is not None else None
        row = self.mask_row(data, m, e) if e is not None else {}
        paint = m.kind in model.PAINT_KINDS
        props: dict[str, Any] = {
            "kind": SEL_EFFECT_MASK, "id": m.id, "title": m.name, "layer": row, "settings": [], "measured": [],
            "subtitle": f"{'Paint' if paint else 'Fill'} mask of {e.name if e else '?'}",
            "details": [("Kind", "Paint mask" if paint else "Fill mask"), ("Mask of", e.name if e else "?"),
                        ("Blend", f"{MODE_LABELS.get(m.mode, m.mode)}, {_pct(m.opacity)}%")],
            "modes": [(k, MODE_LABELS[k]) for k in config.MASK_MODES], "opacity": m.opacity,
            "note": ("White: the effect acts, black: it does not. The mask rows blend from black, so an effect with"
                     " a mask acts only where they paint or fill it. Painted on the scalp, kept through Detect and"
                     " Update regions, as density layers are."),
        }
        props["value_picks"] = list(config.MASK_VALUE_PICKS)
        props["radius_range"] = (0.1, 5.0)
        if paint:
            props["painting"] = getattr(self, "paint_layer_id", None) == m.id
            props["brush"] = self.brush_state()
        else:
            props["value"] = m.value
        return props

    # ------------------------------------------------------------------
    # Section shape: the reach selection's `section` setting
    # ------------------------------------------------------------------
    def _section_level(self, data: model.GroomData) -> tuple[str, list, str]:
        """(target, ids, name): the level the Section shape effect edits: the lock rows last selected, else All
        locks."""
        now, picked = getattr(self, "selection", ("none", ()))
        if now in LOCK_ROW_KINDS and (now, tuple(picked)) != self.reach_from:
            self.reach_from = (now, tuple(picked))     # a pick in the viewport or Edit points (W1, defect 4)
        kind, ids = self.reach_from
        if kind == "group":
            return "group", [ids[0]], self.owner_name(data, ("group", ids[0]))
        if kind == "locks" and ids:
            return "locks", list(ids), self.owner_name(data, ("locks", tuple(ids)))
        return "defaults", [], "All locks"

    def _section_spec(self, data: model.GroomData) -> tuple[dict, str, bool, bool]:
        """(spec, source name, set at this level, mixed): the section the edited level has (resolved)."""
        target, ids, _name = self._section_level(data)
        key = model.SECTION_SETTING
        if target == "defaults":
            own = key in data.defaults
            return (fx.clean_section(data.defaults[key]) if own else None) or fx.section_auto(), \
                ("All locks" if own else "tool default"), own, False
        if target == "group":
            g = data.group(ids[0])
            if g is not None and key in g.overrides:
                return fx.clean_section(g.overrides[key]) or fx.section_auto(), g.name or g.id, True, False
            if key in data.defaults:
                return fx.clean_section(data.defaults[key]) or fx.section_auto(), "All locks", False, False
            return fx.section_auto(), "tool default", False, False
        specs = [data.resolve_section(i) for i in ids if data.lock(i) is not None]
        spec = specs[0] if specs else fx.section_auto()
        mixed = any(s != spec for s in specs[1:])
        own = all(key in data.lock(i).overrides for i in ids if data.lock(i) is not None)
        if own:
            source = "this lock" if len(ids) == 1 else "these locks"
        else:
            src = {data.source_of(i, key) for i in ids if data.lock(i) is not None}
            if src == {"group"}:
                gids = {data.lock(i).group for i in ids if data.lock(i) is not None}
                g = data.group(next(iter(gids))) if len(gids) == 1 else None
                source = (g.name if g else "group") if len(gids) == 1 else "groups"
            elif src == {"defaults"}:
                source = "All locks"
            elif src == {"builtin"}:
                source = "tool default"
            else:
                source = "mixed"
        return spec, source, own, mixed

    def outlines(self, data: model.GroomData) -> dict[int, dict]:
        return {s.id: {"name": s.name, "points": [list(p) for p in s.points], "users": data.section_users(s.id)}
                for s in data.sections}

    @staticmethod
    def _glyph(key: dict, outlines: dict, n: int = 32) -> list[list[float]]:
        """The key's shape as n points round its centre (the key strip draws it), flattened by its aspect."""
        try:
            R = fx.table(fx.key_outline(key, {i: o["points"] for i, o in outlines.items()}), 128)
        except KeyError:
            return []
        sy = min(1.0, float(key.get("aspect", 1.0)))
        out = []
        for i in range(n):
            th = 2 * math.pi * i / n
            r = float(fx.r_at(R, th))
            out.append([round(r * math.cos(th), 3), round(r * math.sin(th) * sy, 3)])
        return out

    def section_properties(self, data: model.GroomData) -> dict:
        spec, source, own, mixed = self._section_spec(data)
        target, ids, name = self._section_level(data)
        keys = spec["keys"]
        k = max(0, min(self.section_key, len(keys) - 1))
        key = keys[k]
        outlines = self.outlines(data)
        drawn_id = int(key["shape"][len(config.SECTION_REF):]) if key["shape"].startswith(config.SECTION_REF) else None
        try:
            pts = fx.key_outline(key, {i: o["points"] for i, o in outlines.items()})
            outline = [[float(x), float(y)] for x, y in pts]
        except KeyError:
            outline = []
        if drawn_id is None and len(outline) > 64:
            outline = outline[:: max(1, len(outline) // 64)]
        problem = fx.outline_problem(outline) if drawn_id is not None else ""
        levels = []
        if model.SECTION_SETTING in data.defaults:
            levels.append(f"All locks {section_words(data.defaults[model.SECTION_SETTING], outlines).lower()}")
        else:
            levels.append("All locks today's")
        for g in data.groups:
            if model.SECTION_SETTING in g.overrides:
                levels.append(f"{g.name or g.id} {section_words(g.overrides[model.SECTION_SETTING], outlines).lower()}")
        own_locks = [lk for lk in data.locks if model.SECTION_SETTING in lk.overrides]
        if own_locks:
            levels.append(f"{len(own_locks)} lock{'s' if len(own_locks) != 1 else ''} set their own")
        return {
            "target": target, "ids": ids, "target_name": name, "source": source, "own": own, "mixed": mixed,
            "keys": [{"u": kk["u"], "shape": kk["shape"], "preset": preset_name(kk), "aspect": kk.get("aspect"),
                      "word": shape_word(kk, outlines), "glyph": self._glyph(kk, outlines)} for kk in keys],
            "picked": k, "key": dict(key), "preset": preset_name(key), "override_mesh": bool(spec["override_mesh"]),
            "outline": outline, "drawn_id": drawn_id, "drawn_name": outlines.get(drawn_id, {}).get("name", ""),
            "drawn_users": outlines.get(drawn_id, {}).get("users", []), "problem": problem,
            "point": self.section_point, "keys_max": config.SECTION_KEYS_MAX,
            "points_range": config.SECTION_POINTS_RANGE,
            "levels_text": "Per lock (Properties, Shape): " + ", ".join(levels) + ".",
            "mesh_text": ("Made mesh and a drawn lock's card (Mesh display, output 2): this shape where every strand"
                          " takes it fully, else the outer envelope (today's box)."),
            "size_text": ("Sized by the lock: Lock width ×, Lock depth ×, Lock depth min and each handle's"
                          " Width × / Depth × (Edit points)."),
            "words": section_words(spec, outlines),
        }

    # ------------------------------------------------------------------
    # Lock properties: "Effects on this lock" and the Section row
    # ------------------------------------------------------------------
    def effects_lock_props(self, data: model.GroomData, props: dict) -> dict:
        kind, ids = self.selection
        if kind not in LOCK_ROW_KINDS:
            return props
        lock_ids = self.lock_ids_of(data, self.selection) if kind != "defaults" else []
        spec, source, own, mixed = self._section_spec(data)
        props["section_row"] = {"text": "mixed" if mixed else section_words(spec, self.outlines(data)),
                                "source": "" if own else source, "own": own, "mixed": bool(mixed),
                                "keys": len((spec or {}).get("keys") or [{}]),
                                "shape": ((spec or {}).get("keys") or [{"shape": "auto"}])[0].get("shape", "auto"),
                                "tip": "The lock's cross-section shape: click to edit it"}
        if kind == "locks":
            tilted = sum(bool(data.lock(i) and data.lock(i).tilt) for i in lock_ids)
            props["tilt_row"] = {"text": "none" if not tilted else "set" if tilted == len(lock_ids) else
                                 f"set on {tilted} of {len(lock_ids)} locks"}
        props.update(self.effect_lists(data))
        return props

    def effect_lists(self, data: model.GroomData) -> dict:
        """What Properties' Effects tab shows for the lock rows selected: `effects_here`, the row's own effects first
        (`own`), then the ones from the rows above, top first in each, with how they fare here (`runs`, `why`);
        `effects_owner` / `effects_words` the row; `effects_empty` while the groom has none on All locks."""
        kind, ids = self.selection
        owner = self.add_target(data)
        locks = data.locks_of(owner)
        facts = self.effect_facts(data, owner)
        own = [e for e in data.added_effects() if e.owner() == owner or (owner[0] == "locks" and e.scope == "locks"
                                                                         and set(e.locks) & set(owner[1]))]
        above = [e for e in data.added_effects() if e in facts["runs"] or e in facts["off"] or e.id in facts["replaced"]]
        stacks: dict = {}
        runs = {i: {e.id for e in fx.running(data.effects, i, data.lock(i).group)} for i in locks}
        rows = []
        for mine, part in ((True, own), (False, above)):
            for e in reversed(part):
                acts, why = self._fares(data, e, locks, runs, stacks)
                by = None if mine else data.effect(facts["replaced"].get(e.id, -1))
                if by is not None:
                    acts, why = False, f"replaced by the one on {self.owner_name(data, by.owner())}" \
                        if by.owner() != owner else "replaced here"
                rows.append({"id": e.id, "effect": e.kind, "name": e.name or config.EFFECT_LABELS[e.kind], "runs": acts,
                             "why": why, "own": mine, "value": self.value_words(e),
                             "source": self.owner_name(data, e.owner()), "replaced": by is not None,
                             "can_own": not mine and e.on and by is None})
        _ = ids
        return {"effects_here": rows, "effects_owner": kind, "effects_words": self.owner_words(data, owner),
                "effects_name": self.owner_name(data, owner),
                "effects_empty": kind == "defaults" and not own,
                "effects_none_at_all": not data.added_effects()}

    def _fares(self, data: model.GroomData, e: fx.Effect, locks: list[int], runs: dict, stacks: dict) -> tuple[bool, str]:
        """(acts, why) of an effect on these locks."""
        in_scope = [i for i in locks if e.applies(i, data.lock(i).group)]
        live = [i for i in in_scope if e.id in runs[i]]
        if not e.on:
            return False, "off"
        if not in_scope:
            return False, "no lock" if not locks else "not in its scope"
        if _soloed_out(e, set(self.solo_ids)):
            return False, "not soloed"
        if e.opacity <= 0 or e.amount <= 0:
            return False, "opacity or amount 0"
        if not live:
            return False, "replaced below"
        if self._moves_nothing(data, e, live, stacks):
            return False, "its numbers move nothing here"   # B2's effects_net.acts: not run
        if data.effect_masks(e.id):
            return True, "its mask decides where"
        if len(live) < len(locks):
            return True, f"{len(live)} of {len(locks)} locks"
        return True, ""

    @staticmethod
    def _moves_nothing(data: model.GroomData, e: fx.Effect, lock_ids: list[int], stacks: dict) -> bool:
        """B2's rule (`effects_net.acts`): an effect whose resolved numbers move no strand on any of these locks
        (Frizz 0, Length x1, no amplitude, 0 deg) is neither run nor keyed there."""
        try:
            from tools.fx.grooming import effects_net
        except ImportError:
            return False
        seen = False
        for i in lock_ids:
            if i not in stacks:
                stacks[i] = {le.id: le for le in data.lock_stack(i)}
            le = stacks[i].get(e.id)
            if le is None:
                continue
            seen = True
            if effects_net.acts(le):
                return False
        return seen

    # ------------------------------------------------------------------
    # Commands: one adapter call each (one undo step)
    # ------------------------------------------------------------------
    def _fx_call(self, name: str):
        fn = getattr(self.adapter, name, None)
        if fn is None:
            self.view.set_message(f"This MONO Grooming adapter has no {name}: update the suite", error=True)
        return fn

    def _fx_run(self, what: str, call) -> Any:
        result = self._run(f"{config.HDA_LABEL}: {what}", call)
        if self.node is not None:
            self.refresh()
        return result

    def _say(self, text: str, warn: bool = False) -> None:
        """The result line; amber for a note that needs the v0.3 network (a view without `warn` gets it plain)."""
        try:
            self.view.set_message(text, warn=warn)
        except TypeError:
            self.view.set_message(text)

    def _reselect(self) -> None:
        self.view.set_selection(self.selection)

    def _row_owner(self, data: model.GroomData, row) -> tuple:
        """The owner a command names: a tree row (kind, id), several locks ("locks", (ids)), None = `add_target`."""
        if row is None:
            return self.add_target(data)
        kind, rid = row
        if kind == "locks" and isinstance(rid, (tuple, list)):
            return ("locks", tuple(sorted(rid)))
        return self.owner_of(kind, rid)

    def _show_effect(self, effect_id: int, owner: tuple | None = None) -> None:
        """Pick an effect in its row's Guide stack, opened."""
        data = self.data()
        e = data.effect(effect_id)
        if e is None:
            return
        row = self.row_of(owner if owner is not None and e in data.effects_of(owner) else e.owner())
        if row[0] == "locks" and data.lock(row[1]) is None or row[0] == "group" and data.group(row[1]) is None:
            row = ("defaults", "")
        self._cell_map()[row] = "guide"
        self.cell_row = row
        self.reach_from = (row[0], (row[1],)) if row[0] != "defaults" else ("none", ())
        self._open(row)
        self.select(SEL_EFFECT, (effect_id,))
        self.view.show_tree(self.tree_rows(data))
        self._reselect()

    def _on_what(self, data: model.GroomData, eid: int) -> str:
        """", in place of the one on All locks" / ", on top of the one on All locks" for an effect just put somewhere."""
        e = data.effect(eid)
        gone = {i for by in (data.replaced_on(k) for k in data.locks_of(e.owner())) for i, b in by.items() if b == eid}
        if gone:
            names = []
            for i in gone:
                n = self.owner_name(data, data.effect(i).owner())
                if n not in names:
                    names.append(n)
            return f", in place of the one on {', '.join(names)}"
        return f", on top of the {config.EFFECT_LABELS[e.kind]} already there" if e.on_top else ""

    def effects_add(self, kind: str, row=None, **fields) -> int | None:
        """A new effect on a row (None: what the shelf says). The replace rule is `GroomData.plan_effect`'s."""
        put = self._fx_call("effects_put")
        if put is None or self.node is None:
            return None
        if kind not in config.EFFECT_ADDABLE:
            self.view.set_message(f"{config.EFFECT_LABELS.get(kind, kind)} is not an effect: a lock's Properties, Shape,"
                                  " edits it", error=True)
            return None
        owner = self._row_owner(self.data(), row)
        ids = self._fx_run(f"Add {ADD_LABELS[kind]}", lambda: put(self.node, kind, owner, **fields))
        if not ids:
            return None
        self._show_effect(ids[0], owner)
        data = self.data()
        self.view.set_message(f"{data.effect(ids[0]).name} added on {self.owner_words(data, owner)}"
                              f"{self._on_what(data, ids[0])} (Ctrl+Z takes it back)")
        return ids[0]

    def effects_copy_to(self, effect_id: int, row=None) -> int | None:
        """A copy of an effect, with its masks, on a row."""
        put = self._fx_call("effects_copy")
        data = self.data()
        e = data.effect(effect_id)
        if put is None or e is None or e.base:
            return None
        owner = self._row_owner(data, row)
        ids = self._fx_run(f"Copy {e.name}", lambda: put(self.node, effect_id, owner))
        if not ids:
            return None
        self._show_effect(ids[0], owner)
        data = self.data()
        self.view.set_message(f"Copied {e.name} to {self.owner_words(data, owner)}{self._on_what(data, ids[0])}"
                              " (Ctrl+Z takes it back)")
        return ids[0]

    def effects_make_own(self, effect_id: int) -> int | None:
        """"Make own": a copy on the selected row in place of the one that reaches it from above."""
        return self.effects_copy_to(effect_id)

    def _lost_words(self, data: model.GroomData, old: tuple, new: tuple) -> str:
        """"; hair_bang's 20 locks lose it": whose locks no longer have an effect moved from `old` to `new`."""
        had = data.locks_of(old)
        lost = sorted(set(had) - set(data.locks_of(new)))
        n = len(lost)
        if not n:
            return ""
        if old[0] == "locks":
            return f"; {data.lock(lost[0]).name} loses it" if n == 1 else f"; the {n} locks it was on lose it"
        other = "other " if n < len(had) else ""
        whose = f"the {other}" if old[0] == "all" else f"{self.owner_name(data, old)}'s {other}"
        return f"; {whose}{n} lock{'s lose' if n != 1 else ' loses'} it"

    def effects_move_to(self, effect_id: int, row) -> bool:
        """The effect, with its masks, now lies on another row: the locks it leaves lose it."""
        put = self._fx_call("effects_rehome")
        data = self.data()
        e = data.effect(effect_id)
        if put is None or e is None or e.base:
            return False
        owner = self._row_owner(data, row)
        lost = self._lost_words(data, e.owner(), owner)
        ids = self._fx_run(f"Move {e.name}", lambda: put(self.node, effect_id, owner))
        if ids is None:
            return False
        if not ids:
            self.view.set_message(f"{e.name} already lies on {self.owner_name(data, owner)}")
            return False
        self._show_effect(ids[0], owner)
        data = self.data()
        self.view.set_message(f"Moved {e.name} to {self.owner_words(data, owner)}{self._on_what(data, ids[0])}"
                              f"{lost} (Ctrl+Z takes it back)")
        return True

    def effects_duplicate(self, effect_id: int | None = None) -> int | None:
        data = self.data()
        e = data.effect(effect_id) if effect_id is not None else self._selected_effect(data)
        if e is None or e.base:
            return None
        owner = e.owner()
        return self.effects_copy_to(e.id, (owner[0], owner[1]) if owner[0] != "all" else ("defaults", ""))

    def effects_on_top(self, effect_id: int, on: bool) -> bool:
        """"Add on top instead" (both run) / "Replace instead" of an effect one of its kind reaches from above."""
        data = self.data()
        if not self.effects_set(effect_id, on_top=bool(on)):
            return False
        data = self.data()
        e = data.effect(effect_id)
        self.view.set_message(f"{e.name} on {self.owner_name(data, e.owner())} " + (
            "now runs on top: the one from above runs too" if on else "now replaces the one from above"))
        return True

    def effect_drop(self, what, row, copy: bool = False) -> dict:
        """What dropping on a row would do, said before the drop: {"ok", "text"}. `what`: an effect id, or the kind of a
        shelf button."""
        data = self.data()
        owner = self._row_owner(data, row)
        to, lost = self.owner_words(data, owner), ""
        if isinstance(what, str):
            plans, text = data.plan_effect(what, owner), f"Add {ADD_LABELS[what]} to {to}"
        else:
            e = data.effect(what)
            if e is None:
                return {"ok": False, "text": ""}
            if copy:
                plans, text = data.plan_effect(e.kind, owner), f"Copy {e.name} to {to}"
            else:
                if e.owner() == owner:
                    return {"ok": False, "text": f"{e.name} already lies on {self.owner_name(data, owner)}"}
                plans = data.plan_effect(e.kind, owner, skip=e.id)
                text, lost = f"Move {e.name} to {to}", self._lost_words(data, e.owner(), owner)
        above = next((p["above"] for p in plans if p["above"] is not None), None)
        if above is not None:
            text += f", in place of the one on {self.owner_name(data, data.effect(above).owner())}"
        elif any(p["on_top"] for p in plans):
            text += ", on top"
        return {"ok": True, "text": text + lost}

    def effect_menu(self, effect_id: int) -> dict:
        """What an effect's right-click menu needs: its title, its state, whether one of its kind reaches it from above."""
        data = self.data()
        e = data.effect(effect_id)
        if e is None or e.base:
            return {}
        owner, mine = self._row_stack(data, e)
        higher = any(x.kind == e.kind and x.on and x.level < e.level and x.applies(i, data.lock(i).group)
                     for x in data.added_effects() for i in data.locks_of(e.owner()))
        at = mine.index(e) if e in mine else 0
        return {"title": f"{e.name} on {self.owner_name(data, e.owner())}", "on": e.on, "on_top": e.on_top,
                "above": higher, "can_up": at < len(mine) - 1, "can_down": at > 0, "row": self.row_of(owner),
                "owner": e.owner()}

    def effects_remove(self, effect_id: int | None = None) -> bool:
        data = self.data()
        kind, ids = self.selection
        if effect_id is None and kind == SEL_EFFECT_MASK:
            return self.effects_mask_remove(ids[0])
        e = data.effect(effect_id) if effect_id is not None else self._selected_effect(data)
        if e is None:
            return False
        if e.base:
            self.view.set_message(f"{e.name} is the locks' own shape, not an effect: a lock's Properties, Shape, sets it",
                                  error=True)
            return False
        remove = self._fx_call("effects_remove")
        if remove is None:
            return False
        masks = [m.id for m in data.effect_masks(e.id)]
        if getattr(self, "paint_layer_id", None) in masks:
            self.paint_off()
        if self.influence_id == e.id:
            self.set_influence(None, quiet=True)
        row, mine = self._row_stack(data, e)
        at = mine.index(e) if e in mine else 0
        back = {i for k in data.locks_of(e.owner()) for i, by in data.replaced_on(k).items() if by == e.id}
        if self._fx_run(f"Delete {e.name}", lambda: remove(self.node, e.id) or True) is None:
            return False
        data = self.data()
        left = data.effects_of(row)
        names = [self.owner_name(data, data.effect(i).owner()) for i in sorted(back) if data.effect(i) is not None]
        if left:
            self._show_effect(left[max(0, min(at - 1, len(left) - 1))].id, row)
        else:            # nothing left on the row: the row itself, its Guide cell still picked
            kind, rid = self.row_of(row)
            self.select(kind, () if kind == "defaults" else (rid,))
            self.view.show_tree(self.tree_rows(data))
            self._reselect()
        what = config.EFFECT_LABELS[e.kind]
        self.view.set_message(f"Deleted {e.name}" + (" and its masks" if masks else "") + (
            f"; the {what} on {', '.join(names)} acts here again" if names else "") + " (Ctrl+Z brings it back)")
        return True

    def effects_move(self, effect_id: int, index: int, row=None) -> bool:
        """Put the effect at place `index` (0 = bottom) among the effects of its row."""
        step = self._fx_call("effects_step")
        data = self.data()
        e = data.effect(effect_id)
        if step is None or e is None or e.base:
            return False
        owner = self._row_owner(data, row) if row is not None else self._row_stack(data, e)[0]
        done = self._fx_run(f"Move {e.name}", lambda: step(self.node, effect_id, owner, int(index)))
        if not done:
            return False
        self._reselect()
        data = self.data()
        mine = data.effects_of(owner)
        at = [x.id for x in mine].index(effect_id)
        above = mine[at + 1].name if at + 1 < len(mine) else ""
        self.view.set_message(f"{e.name} moved" + (f" under {above}" if above else " to the top (it acts last)"))
        return True

    def effects_step(self, up: bool, effect_id: int | None = None) -> bool:
        data = self.data()
        e = data.effect(effect_id) if effect_id is not None else self._selected_effect(data)
        if e is None or e.base:
            return False
        owner, mine = self._row_stack(data, e)
        index = mine.index(e) + (1 if up else -1) if e in mine else -1
        if not 0 <= index < len(mine):
            self.view.set_message(f"{e.name} is already at the {'top' if up else 'bottom'} of "
                                  f"{self.owner_name(data, owner)}")
            return False
        return self.effects_move(e.id, index, (owner[0], owner[1]) if owner[0] != "all" else ("defaults", ""))

    def effects_set(self, effect_id: int, **fields) -> bool:
        put = self._fx_call("effects_set")
        data = self.data()
        e = data.effect(effect_id)
        if put is None or e is None:
            return False
        if e.kind == "tilt":
            self.view.set_message("Lock tilt is fixed: it has nothing to set here (Edit points sets each lock's tilt)")
            return False
        if "name" in fields:
            fields["name"] = str(fields["name"]).strip()
            if not fields["name"]:
                self.view.set_message(f"An effect needs a name: it stays {e.name}", error=True)
                self.show_effects(data)
                return False
        what = "on / off" if set(fields) == {"on"} else ", ".join(sorted(fields))
        changed = self._fx_run(f"{e.name}: {what}", lambda: put(self.node, effect_id, **fields))
        note = fx.cleaned_note(getattr(changed, "cleaned", ()))     # t113 nit 1: never change a number silently
        if not changed:
            if note:
                self._say(f"{e.name}: nothing changed, {note}", warn=True)
            return False
        self._reselect()
        new = self.data().effect(effect_id)
        said = self._said(new, fields)
        if note:
            self._say(f"{said}; {note}", warn=True)
        else:
            self.view.set_message(said)
        return True

    def _said(self, e: fx.Effect, fields: dict) -> str:
        if set(fields) == {"on"}:
            return f"{e.name} is {'on' if e.on else 'off: the groom grows as if it were not there'}"
        if set(fields) == {"name"}:
            return f"Renamed to {e.name}"
        parts = []
        for k in ("opacity", "amount"):
            if k in fields:
                parts.append(f"{k} {_pct(getattr(e, k))} %")
        for k in ("variation", "seed"):
            if k in fields:
                parts.append(f"{k} {_fmt(getattr(e, k))}")
        if {"scope", "group", "locks"} & set(fields):
            parts.append(f"on {self._scope_words(self.data(), e)}")
        if "ramp" in fields:
            parts.append("ramp along the strand " + ("off" if e.ramp is None else f"{len(e.ramp['keys'])} points"))
        if "params" in fields:
            for k, v in fields["params"].items():
                v = e.params.get(k, v)          # what was stored, not what was asked (t113 nit 1)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    parts.append(f"{k.replace('_', ' ')} {_fmt(v)}")
                elif k == "levels":
                    parts.append(f"{len(e.params['levels'])} clump level{'s' if len(e.params['levels']) != 1 else ''}")
                else:
                    parts.append(f"{k.replace('_', ' ')} {v}")
        return f"{e.name}: " + (", ".join(parts) or "changed")

    def effects_set_param(self, effect_id: int, key: str, value) -> bool:
        """One parameter, by key; a clump level's by path "levels/<k>/<name>", the level count by "levels"."""
        data = self.data()
        e = data.effect(effect_id)
        if e is None:
            return False
        if key in ("opacity", "amount", "variation", "seed"):
            v = int(round(float(value))) if key == "seed" else float(value)
            return self.effects_set(effect_id, **{key: v})
        if key == "levels":
            n = max(config.EFFECT_CLUMP_LEVELS[0], min(config.EFFECT_CLUMP_LEVELS[1], int(value)))
            levels = [dict(lv) for lv in e.params["levels"]]
            while len(levels) < n:     # a new level: half the size of the one above it, tighter
                last = levels[-1]
                levels.append({"size": last["size"] * 0.5, "tightness": min(1.0, last["tightness"] + 0.2),
                               "profile": None})
            return self.effects_set(effect_id, params={"levels": levels[:n]})
        if key.startswith("levels/"):
            _l, k, name = key.split("/")
            levels = [dict(lv) for lv in e.params["levels"]]
            levels[int(k)][name] = fx.clean_profile(value) if name == "profile" else float(value)
            return self.effects_set(effect_id, params={"levels": levels})
        return self.effects_set(effect_id, params={key: value})

    def effects_toggle(self, effect_id: int) -> bool:
        e = self.data().effect(effect_id)
        return e is not None and self.effects_set(effect_id, on=not e.on)

    def effects_set_ramp(self, effect_id: int, ramp: dict | None) -> bool:
        clean = fx.clean_ramp(ramp) if ramp is not None else None
        return self.effects_set(effect_id, ramp=clean)

    def rename_effect(self, effect_id: int, name: str) -> bool:
        return self.effects_set(effect_id, name=name)

    # ---- solo and Color by influence: view state ----
    def effects_solo(self, effect_id: int, only: bool = False) -> bool:
        """S on a row (or Alt+click its eye): solo that effect on / off. `only`: solo it alone (or none when it
        already is)."""
        put = self._fx_call("effects_solo")
        if put is None or self.node is None:
            return False
        now = set(self.solo_ids)
        if only:
            new = set() if now == {effect_id} else {effect_id}
        else:
            new = now ^ {effect_id}
        try:
            shown = put(self.node, sorted(new))
        except Exception as e:
            self.view.set_message(f"Solo failed: {e}", error=True)
            return False
        self.solo_ids = tuple(sorted(new))
        data = self.data()
        self.show_effects(data)
        if self.selection[0] in EFFECT_KINDS_SEL:
            self.view.show_properties(self.properties(data))
        names = [data.effect(i).name for i in self.solo_ids if data.effect(i) is not None]
        text = (f"Solo: {', '.join(names)}; every other effect stops. {SOLO_TEXT}"
                if names else "Solo off: every effect that is on runs")
        if not shown:
            text += ". This node's HDA does not run solo yet (the v0.3 network): the groom is unchanged"
        self._say(text, warn=not shown)
        return True

    def effects_solo_off(self) -> bool:
        if not self.solo_ids:
            return False
        put = self._fx_call("effects_solo")
        if put is None or self.node is None:
            return False
        try:
            put(self.node, [])
        except Exception as e:
            self.view.set_message(f"Solo failed: {e}", error=True)
            return False
        self.solo_ids = ()
        data = self.data()
        self.show_effects(data)
        if self.selection[0] in EFFECT_KINDS_SEL:
            self.view.show_properties(self.properties(data))
        self.view.set_message("Solo off: every effect that is on runs")
        return True

    def set_influence(self, effect_id: int | None, quiet: bool = False) -> bool:
        """Color by influence: the display coloured by this effect's weight (None: back to Color by lock / group).
        View state. Hidden until v0.3.1 (config.SHOW_INFLUENCE): nothing to turn on, so no "not drawn yet" line."""
        put = self._fx_call("effects_view")
        if put is None or self.node is None:
            return False
        if effect_id is not None and not config.SHOW_INFLUENCE:
            return False
        try:
            shown = put(self.node, effect_id)
        except Exception as e:
            self.view.set_message(f"Color by influence failed: {e}", error=True)
            return False
        self.influence_id = effect_id
        data = self.data()
        e = data.effect(effect_id) if effect_id is not None else None
        if hasattr(self.view, "set_influence_state"):
            self.view.set_influence_state(e.name if e else "", effect_id is not None)
        if self.selection[0] == SEL_EFFECT:   # its "Color by influence" toggle and Color by follow
            self.view.show_properties(self.properties(data))
        if not quiet:
            if e is None:
                self.view.set_message("Color by influence off")
            else:
                text = f"Color by influence: {e.name}'s weight (white 1, dark 0); view only"
                if not shown:
                    text += ". This node's HDA does not draw it yet (the v0.3 network)"
                self._say(text, warn=not shown)
        return True

    def influence_choice(self) -> str:
        """The name Color by offers for influence: the selected effect, else the one shown."""
        data = self._data or self.data()
        e = self._selected_effect(data)
        if e is not None and e.kind != "tilt":
            return e.name
        shown = data.effect(self.influence_id) if self.influence_id is not None else None
        return shown.name if shown else ""

    def color_by_influence(self) -> bool:
        data = self.data()
        e = self._selected_effect(data)
        if e is None or e.kind == "tilt":
            e = data.effect(self.influence_id) if self.influence_id is not None else None
        if e is None:
            self.view.set_message("Select an effect to color the groom by its influence", error=True)
            return False
        return self.set_influence(e.id)

    # ---- an effect's mask rows ----
    def effects_mask_add(self, kind: str = "paint", effect_id: int | None = None) -> int | None:
        add = self._fx_call("effects_mask_add")
        data = self.data()
        e = data.effect(effect_id) if effect_id is not None else self._selected_effect(data)
        if add is None or e is None:
            self.view.set_message("Select an effect to add a mask to", error=True)
            return None
        if e.base:
            self.view.set_message(f"{e.name} is the locks' own shape: it has no mask", error=True)
            return None
        first = not data.effect_masks(e.id)
        lid = self._fx_run(f"New {kind} mask on {e.name}", lambda: add(self.node, e.id, kind))
        if lid is None:
            return None
        new = self.data().mask(lid)
        self.select_effect(SEL_EFFECT_MASK, (lid,))
        self._reselect()
        if kind == "paint":
            now = (f", so {e.name} acts nowhere until it is painted" if first else "")
            self.view.set_message(f"New paint mask {new.name} on {e.name}: nothing painted yet{now}. Paint turns the"
                                  " viewport's tool into the brush")
        else:
            self.view.set_message(f"New fill mask {new.name} on {e.name}: white everywhere")
        return lid

    def effects_mask_set(self, layer_id: int, **fields) -> bool:
        put = self._fx_call("mask_set")
        data = self.data()
        m = data.mask(layer_id)
        if put is None or m is None:
            return False
        if "name" in fields and not str(fields["name"]).strip():
            self.view.set_message(f"A mask needs a name: it stays {m.name}", error=True)
            self.show_effects(data)
            return False
        what = ", ".join(sorted(fields))
        changed = self._fx_run(f"{m.name}: {what}", lambda: put(self.node, layer_id, **fields))
        if not changed:
            return False
        self._reselect()
        new = self.data().mask(layer_id)
        if "on" in fields:
            self.view.set_message(f"{new.name} is {'on' if new.on else 'off'}")
        elif "name" in fields:
            self.view.set_message(f"Renamed to {new.name}")
        else:
            self.view.set_message(f"{new.name}: blend {MODE_LABELS.get(new.mode, new.mode)},"
                                  f" opacity {_pct(new.opacity)} %" + (f", value {new.value:g}"
                                                                       if new.kind in model.FILL_KINDS else ""))
        return True

    def effects_mask_remove(self, layer_id: int) -> bool:
        remove = self._fx_call("mask_remove")
        data = self.data()
        m = data.mask(layer_id)
        if remove is None or m is None:
            return False
        if getattr(self, "paint_layer_id", None) == layer_id:
            self.paint_off()
        parent = m.parent
        if self._fx_run(f"Delete {m.name}", lambda: remove(self.node, layer_id)) is None:
            return False
        self.selection = (SEL_EFFECT, (parent,)) if parent is not None else ("none", ())
        data = self.data()
        self.view.show_properties(self.properties(data))
        self.show_effects(data)
        self._reselect()
        self.view.set_message(f"Deleted {m.name} (Ctrl+Z brings it back)")
        return True

    def effects_mask_move(self, layer_id: int, index: int, effect_id: int | None = None) -> bool:
        move = self._fx_call("effects_mask_move")
        data = self.data()
        m = data.mask(layer_id)
        if move is None or m is None:
            return False
        if self._fx_run(f"Move {m.name}", lambda: move(self.node, layer_id, index, effect_id) or True) is None:
            return False
        self._reselect()
        self.view.set_message(f"{m.name} moved")
        return True

    # ---- Section shape ----
    def _write_section(self, spec: dict | None, what: str, outline=None) -> bool:
        put = self._fx_call("effects_section")
        data = self.data()
        target, ids, name = self._section_level(data)
        if put is None:
            return False
        extra = {"outline": outline} if outline is not None else {}
        changed = self._fx_run(f"Section shape on {name}: {what}",
                               lambda: put(self.node, target, ids, spec, **extra))
        if not changed:
            return False
        self._reselect()
        new = self._section_spec(self.data())[0]
        self.view.set_message(f"Section shape on {name}: {section_words(new, self.outlines(self.data()))} ({what});"
                              " Ctrl+Z takes it back")
        return True

    def section_pick(self, index: int) -> None:
        """Pick a shape key (view state)."""
        self.section_key = max(0, int(index))
        self.section_point = None
        data = self.data()
        self.view.show_properties(self.properties(data))

    def section_set_key(self, index: int, **fields) -> bool:
        """Change shape key `index`: u, shape (a preset name or "section:<id>"), roundness, points, inner, aspect
        (None removes it: the lock's own)."""
        data = self.data()
        spec = self._section_spec(data)[0]
        keys = [dict(k) for k in spec["keys"]]
        if not 0 <= index < len(keys):
            return False
        key = keys[index]
        if "shape" in fields and fields["shape"] != key["shape"]:
            key = {"u": key["u"], "shape": fields["shape"], **({"aspect": key["aspect"]} if "aspect" in key else {})}
        for k, v in fields.items():
            if k == "shape":
                continue
            if v is None:
                key.pop(k, None)
            else:
                key[k] = v
        keys[index] = key
        new = {"keys": keys, "override_mesh": spec["override_mesh"]}
        if fx.clean_section(new) is None:
            self.view.set_message("That shape key is not valid", error=True)
            return False
        what = ", ".join(sorted(fields))
        ok = self._write_section(new, f"key {index + 1} {what}")
        if ok and "u" in fields:   # keys re-sort by u: keep the moved key picked
            clean = fx.clean_section(new)
            self.section_key = next((i for i, k in enumerate(clean["keys"]) if k == fx.clean_key(key)), index)
            self.view.show_properties(self.properties(self.data()))
        return ok

    def section_preset(self, preset: str) -> bool:
        """The picked key takes a preset (auto, ellipse, box, diamond, star), or "drawn": a drawn outline made
        from the key's shape as it is, which the editor then edits."""
        if preset == "drawn":
            return self.section_draw()
        if preset not in (config.SECTION_AUTO,) + config.SECTION_PRESETS:
            raise ValueError(preset)
        return self.section_set_key(self.section_key, shape=preset)

    def section_draw(self) -> bool:
        """Start a drawn outline from the picked key's shape (16 points round it), and point the key at it: one
        adapter call (`effects_section(..., outline=)`), one undo step."""
        data = self.data()
        spec = self._section_spec(data)[0]
        index = min(self.section_key, len(spec["keys"]) - 1)
        key = spec["keys"][index]
        if key["shape"].startswith(config.SECTION_REF):
            return False
        np_pts = fx.key_outline(key if key["shape"] != "auto" else {"shape": "ellipse"},
                                {s.id: s.points for s in data.sections})
        # 16 points round the outline at even angles (its own radius there): star-shaped by construction
        R = fx.table(np_pts, 256)
        pts = []
        for i in range(DRAWN_POINTS):
            th = 2 * math.pi * i / DRAWN_POINTS
            r = min(0.98, float(fx.r_at(R, th)))
            pts.append([round(r * math.cos(th), 4), round(r * math.sin(th), 4)])
        keys = [dict(k) for k in spec["keys"]]
        keys[index] = {"u": key["u"], "shape": NEW_OUTLINE, **({"aspect": key["aspect"]} if "aspect" in key else {})}
        return self._write_section({"keys": keys, "override_mesh": spec["override_mesh"]}, f"key {index + 1} drawn",
                                   outline=pts)

    def section_add_key(self) -> bool:
        data = self.data()
        spec = self._section_spec(data)[0]
        keys = [dict(k) for k in spec["keys"]]
        if len(keys) >= config.SECTION_KEYS_MAX:
            self.view.set_message(f"At most {config.SECTION_KEYS_MAX} keys along a lock", error=True)
            return False
        # in the widest gap: between two keys, or after the last up to the tip
        us = [k["u"] for k in keys]
        gaps = [(us[0], 0.0, 0)] if us[0] > 0 else []
        gaps += [(us[i + 1] - us[i], (us[i] + us[i + 1]) / 2, i) for i in range(len(us) - 1)]
        if us[-1] < 1.0:
            gaps.append((1.0 - us[-1], 1.0, len(us) - 1))
        if not gaps:
            gaps = [(0.0, 0.5, 0)]
        _w, u, src = max(gaps)
        new_key = dict(keys[min(src, len(keys) - 1)], u=round(u, 3))
        keys.append(new_key)
        ok = self._write_section({"keys": keys, "override_mesh": spec["override_mesh"]}, f"key at {u:.2f}")
        if ok:
            clean = self._section_spec(self.data())[0]
            self.section_key = next((i for i, k in enumerate(clean["keys"]) if abs(k["u"] - u) < 1e-6), 0)
            self.view.show_properties(self.properties(self.data()))
        return ok

    def section_remove_key(self, index: int | None = None) -> bool:
        data = self.data()
        spec = self._section_spec(data)[0]
        index = self.section_key if index is None else index
        keys = [dict(k) for k in spec["keys"]]
        if len(keys) <= 1:
            self.view.set_message("A section has one key at least", error=True)
            return False
        keys.pop(index)
        self.section_key = max(0, index - 1)
        return self._write_section({"keys": keys, "override_mesh": spec["override_mesh"]}, f"key {index + 1} removed")

    def section_override(self, on: bool) -> bool:
        spec = self._section_spec(self.data())[0]
        return self._write_section({"keys": spec["keys"], "override_mesh": bool(on)},
                                   "Override mesh " + ("on" if on else "off"))

    def section_reset(self) -> bool:
        """Take the edited level's own section off: the level below decides again."""
        return self._write_section(None, "reset")

    def section_set_points(self, points, point: int | None = None) -> bool:
        """The drawn outline of the picked key, edited (a drag's release, a point added or deleted, Mirror,
        Smooth). Refused with the reason when it is not 8-64 points star-shaped from the centre."""
        put = self._fx_call("effects_outline_set")
        data = self.data()
        sp = self.section_properties(data)
        sid = sp["drawn_id"]
        if put is None or sid is None:
            return False
        why = fx.outline_problem(points)
        if why:
            self.view.set_message(f"Not this outline: {why}", error=True)
            self.view.show_properties(self.properties(data))
            return False
        self.section_point = point
        changed = self._fx_run(f"Drawn section {sp['drawn_name']}", lambda: put(self.node, sid, points))
        if not changed:
            return False
        self._reselect()
        users = data.section_users(sid)
        self.view.set_message(f"{sp['drawn_name']}: {len(points)} points" + (
            f" (used by {', '.join(users)})" if len(users) > 1 else ""))
        return True

    def section_pick_point(self, point: int | None) -> None:
        self.section_point = point

    def section_whole(self, preset: str) -> bool:
        """v14's Cross-section dropdown: one shape for the whole strand, while the section has a single key (more keys
        change along the strand: the editor's)."""
        spec = self._section_spec(self.data())[0]
        if len((spec or {}).get("keys") or [{}]) != 1:
            self.view.set_message("This section changes along the strand: edit it in Section shape", warn=True)
            return False
        self.section_key = 0
        return self.section_preset(preset)

    def section_open(self) -> None:
        """The lock settings' Section row: select the Section shape effect, keeping the lock rows it edits."""
        data = self.data()
        e = data.base_effect("section")
        if hasattr(self.view, "show_effects_tab"):
            self.view.show_effects_tab()
        self.select_effect(SEL_EFFECT, (e.id,))
        self._reselect()


__all__ = ["EffectsMixin", "SEL_EFFECT", "SEL_EFFECT_MASK", "EFFECT_KINDS_SEL", "ADD_LABELS", "SHAPE_LABELS",
           "SHAPE_TIPS", "MODE_LABELS", "section_words", "shape_word", "preset_name"]
