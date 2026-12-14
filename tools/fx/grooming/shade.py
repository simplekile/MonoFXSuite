"""Quick shade, the controller's part (t166; the view is `ui_shade.py`, the node's part `build_hda._shade_branch`).

Shade on / off and the overlay are view state: the adapter sets them with undo off and OnLoaded turns Shade off. The
look is the groom's: `adapter.set_shade_look` is one undo step a call. Qt-free, so it runs with a fake adapter.
"""
from __future__ import annotations

from tools.fx.grooming import config, limits, model, shade_ramp

SEL_DEFAULTS, SEL_GROUP, SEL_LOCKS = "defaults", "group", "locks"   # controller's selection kinds
UNDO_PREFIX = f"{config.HDA_LABEL}: "
SHADE_TIPS = {
    "shade_root_dark": "How dark the hair is at the root (0 black, 1 no darker)",
    "shade_root_len": "How far up the strand the root darkness reaches (share of the strand's length)",
    "shade_tip_light": "Tip brightness against the hair color (1: the same)",
    "shade_random": "A random brightness per strand",
    "shade_rough": "The material's roughness: low is a sharp highlight",
    "shade_rough_rand": "A random roughness per strand (five materials, stepped)",
    "shade_rough_min": "The lowest roughness a strand gets from the random",
    "shade_metallic": "Metallic: the highlight takes the hair color",
    "shade_reflect": "How strong the highlight is",
}
VIEWPORT_COLOR_TIP = ("The hair color this lock draws in while Shade is on (a group's reaches its locks; none = the"
                      " groom's hair color). View only: never in the hair or the publish")

SHADE_ON_TEXT = ("Shade on: every lock as strands at its real width in the hair look; Properties › Shading sets the"
                 " color, roots, tips and the material")
SHADE_OFF_TEXT = "Shade off: locks in their own colors again"


class ShadeMixin:
    def shade_on(self) -> bool:
        call = getattr(self.adapter, "shade_on", None)
        return bool(call(self.node)) if call is not None and self.node is not None else False

    def show_shade(self) -> None:
        """The view bar's toggle as the node has it (OnLoaded turns it off; another panel may have turned it on)."""
        show = getattr(self.view, "set_shade_state", None)
        if show is not None:
            show(self.shade_on())

    def set_shade(self, on: bool) -> bool:
        call = getattr(self.adapter, "set_shade", None)
        if call is None or self.node is None:
            return False
        done = self._run("Shade", lambda: call(self.node, bool(on)) or True) is not None
        self.show_shade()
        if done:
            self.view.set_message(SHADE_ON_TEXT if on else SHADE_OFF_TEXT)
        return done

    def toggle_shade(self) -> bool:
        return self.set_shade(not self.shade_on())

    def set_shade_overlay(self, amount: float) -> bool:
        call = getattr(self.adapter, "set_shade_overlay", None)
        if call is None or self.node is None:
            return False
        return self._run("Shade", lambda: call(self.node, float(amount)) or True) is not None

    def shade_look(self) -> dict:
        call = getattr(self.adapter, "shade_look", None)
        if call is None or self.node is None:
            return {k: v[1] for k, v in config.SHADE_LOOK.items()}
        return call(self.node)

    def set_shade_look(self, **values) -> bool:
        """Part of the hair look (one undo step). A change while Shade is off is kept for when it is on."""
        call = getattr(self.adapter, "set_shade_look", None)
        if call is None or self.node is None or not values:
            return False
        changed = self._run("Hair look", lambda: call(self.node, **values))
        if changed is None:
            return False
        refresh = getattr(self.view, "refresh_shade_look", None)   # t177: the Shading tab shows what the node has
        if refresh is not None:
            refresh(self.shade_props(self.data(), {}).get("shade"))
        if changed and not self.shade_on():
            self.view.set_message("Hair look set; it shows while Shade is on")
        return True

    def reset_shade_look(self) -> bool:
        return self.set_shade_look(**{k: v[1] for k, v in config.SHADE_LOOK.items()}, **{config.SHADE_RAMP_KEY: None})

    def attach_shade(self) -> None:
        """On attach: the overlay is the artist's own (the panel's prefs), the toggle the node's."""
        overlay = getattr(self.view, "shade_overlay", None)
        if overlay is not None:
            self.set_shade_overlay(overlay())
        self.show_shade()

    # ---- t177: the Shading tab, the look by level (All locks = the node's, group / locks = groom_data) ----
    def shade_props(self, data: model.GroomData, props: dict) -> dict:
        """props["shade"] for the Shading tab: the level, its rows as Settings rows (lock > group > All locks) and
        the colour; plus the schema 13 "viewport_color_row" for a group or locks (All locks has the node's colour)."""
        kind, ids = self.selection
        if kind not in (SEL_GROUP, SEL_LOCKS, SEL_DEFAULTS):
            return props
        groom = self.shade_look()
        if kind == SEL_GROUP:
            g = data.group(ids[0])
            own = model.clean_viewport_color((g.overrides if g is not None else {}).get(model.VIEWPORT_COLOR_SETTING))
            props["viewport_color_row"] = {"value": own, "source": "", "own": own is not None, "mixed": False,
                                           "tip": VIEWPORT_COLOR_TIP}
            props["shade"] = self._shade_rows(data, kind, [g] if g is not None else [], groom)
        elif kind == SEL_LOCKS:
            locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None]
            if not locks:
                return props
            vals = [data.resolve_viewport_color(lk.id) for lk in locks]
            owns = [model.VIEWPORT_COLOR_SETTING in lk.overrides for lk in locks]
            mixed = any(v != vals[0] for v in vals[1:])
            g = data.group(locks[0].group)
            source = "" if all(owns) else ((g.name or g.id) if g is not None and vals[0] is not None else "")
            props["viewport_color_row"] = {"value": vals[0], "source": source, "own": any(owns), "mixed": mixed,
                                           "tip": VIEWPORT_COLOR_TIP}
            props["shade"] = self._shade_rows(data, kind, locks, groom)
        else:
            props["shade"] = self._shade_rows(data, kind, [], groom)
        return props

    def _shade_rows(self, data: model.GroomData, kind: str, items: list, groom: dict) -> dict:
        """One row spec per look key, the shape `_SettingRow` takes. All locks: the node's value, Reset while it is
        not the default. A group: its own, else All locks'. Locks: own > group > All locks, mixed / "set on N of M"."""
        rows = []
        for key in model.SHADE_LOOK_KEYS:
            label, default, lo, hi = config.SHADE_LOOK[key]
            spec = {"key": key, "label": label, "unit": "", "range": (lo, hi), "tip": SHADE_TIPS.get(key, ""),
                    "source": "defaults", "source_name": "All locks", "mark": "", "mixed": False,
                    "limit": limits.SHADE.get(key)}
            if kind == SEL_DEFAULTS:
                v = float(groom.get(key, default))
                spec.update(value=v, resettable=abs(v - float(default)) > 1e-6, source="default",
                            source_name="the tool's default")
            elif kind == SEL_GROUP:
                own = model.clean_shade_look((items[0].overrides if items else {}).get(model.SHADE_LOOK_SETTING))
                v = own.get(key, float(groom.get(key, default)))
                spec.update(value=v, resettable=key in own, mark="own" if key in own else "")
            else:
                vals, n_own, group_set = [], 0, ""
                for lk in items:
                    own = model.clean_shade_look(lk.overrides.get(model.SHADE_LOOK_SETTING))
                    n_own += key in own
                    vals.append(data.resolve_shade_look(lk.id).get(key, float(groom.get(key, default))))
                    g = data.group(lk.group)
                    if key not in own and g is not None and key in model.clean_shade_look(
                            g.overrides.get(model.SHADE_LOOK_SETTING)):
                        group_set = group_set or (g.name or g.id)
                mark = ("own" if n_own == len(items) else "some" if n_own else "group" if group_set else "")
                spec.update(value=vals[0], mixed=any(abs(v - vals[0]) > 1e-6 for v in vals[1:]),
                            resettable=n_own > 0, mark=mark, set_on=(n_own, len(items)),
                            source="group" if group_set else "defaults", source_name=group_set or "All locks")
            rows.append(spec)
        sets, _of, over = data.shade_material_sets()
        legend = []
        if kind != SEL_DEFAULTS:   # the marks in words, as on Settings; what no level sets is All locks'
            here = "this group" if kind == SEL_GROUP else "this lock"
            legend = ([("own", "set on all of them"), ("some", "on some of them")]
                      if any(r["mark"] == "some" for r in rows) else [("own", f"set on {here}")])
            if kind == SEL_LOCKS:
                legend.append(("group", "set on its group"))
            legend[-1] = (legend[-1][0], legend[-1][1] + "; the rest come from All locks")
        return {"level": kind, "rows": rows, "legend": legend, "color": tuple(groom.get("shade_color", config.SHADE_LOOK["shade_color"][1])),
                "sets_used": len(sets), "over": [lid for lid in over], "ramp": self._ramp_spec(data, kind, items, groom)}

    def _ramp_spec(self, data: model.GroomData, kind: str, items: list, groom: dict) -> dict:
        """t191: the Color ramp row: the ramp this level draws with (None: the classic profile), whether it is set
        here (mark as Settings' rows), and what to paint a follow key and the classic profile with (the level's Hair
        color and Root darkness / length, Tip lightness)."""
        key = config.SHADE_RAMP_KEY
        node_ramp = shade_ramp.clean(groom.get(key))
        hair = tuple(groom.get("shade_color", config.SHADE_LOOK["shade_color"][1]))

        def classic(look: dict) -> tuple:
            return tuple(float(look.get(k, groom.get(k, config.SHADE_LOOK[k][1])))
                         for k in ("shade_root_dark", "shade_root_len", "shade_tip_light"))
        spec = {"mark": "", "mixed": False, "source_name": "All locks", "set_on": None}
        if kind == SEL_DEFAULTS:
            spec.update(value=node_ramp, own=node_ramp is not None, hair=hair, classic=classic({}),
                        source_name="the tool's default")
        elif kind == SEL_GROUP:
            g = items[0] if items else None
            own_look = model.clean_shade_look((g.overrides if g is not None else {}).get(model.SHADE_LOOK_SETTING))
            own = own_look.get(key)
            vc = model.clean_viewport_color((g.overrides if g is not None else {}).get(model.VIEWPORT_COLOR_SETTING))
            spec.update(value=own or node_ramp, own=own is not None, mark="own" if own is not None else "",
                        hair=vc or hair, classic=classic(own_look))
        else:
            vals, n_own, group_set = [], 0, ""
            for lk in items:
                own = model.clean_shade_look(lk.overrides.get(model.SHADE_LOOK_SETTING)).get(key)
                n_own += own is not None
                look = data.resolve_shade_look(lk.id)
                vals.append(look.get(key) or node_ramp)
                g = data.group(lk.group)
                if own is None and g is not None and key in model.clean_shade_look(
                        g.overrides.get(model.SHADE_LOOK_SETTING)):
                    group_set = group_set or (g.name or g.id)
            first = items[0]
            spec.update(value=vals[0], own=n_own > 0, mixed=any(not shade_ramp.same(v, vals[0]) for v in vals[1:]),
                        mark="own" if n_own == len(items) else "some" if n_own else "group" if group_set else "",
                        set_on=(n_own, len(items)), source_name=group_set or "All locks",
                        hair=data.resolve_viewport_color(first.id) or hair,
                        classic=classic(data.resolve_shade_look(first.id)))
        return spec

    def set_shade_ramp(self, ramp) -> bool:
        """The selection level's colour ramp (t191), one undo step: All locks = the node's, a group / locks = their
        own in groom_data; None takes it off (All locks: back to the classic profile)."""
        clean = shade_ramp.clean(ramp) if ramp is not None else None
        if ramp is not None and clean is None:
            raise ValueError(f"not a colour ramp: {ramp!r}")
        if self.selection[0] == SEL_DEFAULTS:
            return self.set_shade_look(**{config.SHADE_RAMP_KEY: clean})
        key = config.SHADE_RAMP_KEY

        def change(data: model.GroomData):
            hit = False
            for lv in self._look_levels(data):
                look = dict(lv.get(model.SHADE_LOOK_SETTING) or {})
                if clean is None:
                    if look.pop(key, None) is None:
                        continue
                elif shade_ramp.same(look.get(key), clean, eps=1e-7):
                    continue
                else:
                    look[key] = clean
                hit = True
                if look:
                    lv[model.SHADE_LOOK_SETTING] = look
                else:
                    lv.pop(model.SHADE_LOOK_SETTING, None)
            return None if hit else False
        word = "reset Color ramp" if clean is None else "Color ramp"
        ok = self._edit(f"{UNDO_PREFIX}{word} on {self._label_target()}", change)
        if ok:
            self._say_look(f"Color ramp {'reset' if clean is None else 'set'} on {self._label_target()}")
        return bool(ok)

    def reset_shade_ramp(self) -> bool:
        return self.set_shade_ramp(None)

    def _look_levels(self, data: model.GroomData) -> list[dict]:
        """The overrides dicts the Shading tab writes for the selection (a group, or every selected lock)."""
        kind, ids = self.selection
        if kind == SEL_GROUP:
            return [self._ensure_group(data, ids[0]).overrides]
        if kind == SEL_LOCKS:
            return [lk.overrides for lk in (data.lock(i) for i in ids) if lk is not None]
        return []

    def set_shade_value(self, key: str, value: float) -> bool:
        """One look setting on the selection's level, one undo step: All locks = the node's look, a group / locks =
        their own (groom_data)."""
        if key not in model.SHADE_LOOK_KEYS:
            raise ValueError(f"not a hair look setting: {key}")
        if self.selection[0] == SEL_DEFAULTS:
            return self.set_shade_look(**{key: float(value)})
        clean = model.clean_shade_look({key: value})
        if not clean:
            raise ValueError(f"{key}: not a finite number")

        def change(data: model.GroomData):
            hit = False
            for lv in self._look_levels(data):
                look = dict(lv.get(model.SHADE_LOOK_SETTING) or {})
                if look.get(key) != clean[key]:
                    look[key] = clean[key]
                    lv[model.SHADE_LOOK_SETTING] = look
                    hit = True
            return None if hit else False
        label = config.SHADE_LOOK[key][0]
        ok = self._edit(f"{UNDO_PREFIX}{label} on {self._label_target()}", change)
        if ok:
            self._say_look(f"{label} set on {self._label_target()}")
        return bool(ok)

    def reset_shade_value(self, key: str) -> bool:
        """Back to the level above (All locks: the tool's default), one undo step; nothing set writes nothing."""
        if self.selection[0] == SEL_DEFAULTS:
            return self.set_shade_look(**{key: config.SHADE_LOOK[key][1]})

        def change(data: model.GroomData):
            hit = False
            for lv in self._look_levels(data):
                look = dict(lv.get(model.SHADE_LOOK_SETTING) or {})
                if look.pop(key, None) is not None:
                    hit = True
                    if look:
                        lv[model.SHADE_LOOK_SETTING] = look
                    else:
                        lv.pop(model.SHADE_LOOK_SETTING, None)
            return None if hit else False
        label = config.SHADE_LOOK[key][0]
        ok = self._edit(f"{UNDO_PREFIX}reset {label} on {self._label_target()}", change)
        if ok:
            self._say_look(f"{label} reset on {self._label_target()}")
        return bool(ok)

    def reset_selection_look(self) -> bool:
        """Reset look: All locks puts the node's look back to the defaults; a group / locks drop their own look and
        Viewport color (one undo step)."""
        if self.selection[0] == SEL_DEFAULTS:
            return self.reset_shade_look()

        def change(data: model.GroomData):
            hit = False
            for lv in self._look_levels(data):
                for k in (model.SHADE_LOOK_SETTING, model.VIEWPORT_COLOR_SETTING):
                    hit = lv.pop(k, None) is not None or hit
            return None if hit else False
        ok = self._edit(f"{UNDO_PREFIX}reset look on {self._label_target()}", change)
        if ok:
            self._say_look(f"Look reset on {self._label_target()}: it follows its group / All locks again")
        return bool(ok)

    def _say_look(self, text: str) -> None:
        """The result line after a group / lock look edit: every material set taken, or Shade off, said too."""
        over = self.data().shade_material_sets()[2]
        if over:
            self.view.set_message(f"{text}; every material set is taken ({config.SHADE_SETS - 1}): {len(over)} locks"
                                  " draw with All locks' material", warn=True)
        else:
            self.view.set_message(text + ("" if self.shade_on() else "; it shows while Shade is on"))

    def set_viewport_color(self, rgb) -> bool:
        """Set the selection's own Viewport color (a group, or every selected lock), one undo step; None resets it."""
        clean = model.clean_viewport_color(rgb) if rgb is not None else None
        if rgb is not None and clean is None:
            raise ValueError(f"not a colour: {rgb!r}")
        kind, ids = self.selection
        if kind not in (SEL_GROUP, SEL_LOCKS):
            return False
        key = model.VIEWPORT_COLOR_SETTING

        def change(data: model.GroomData):
            if kind == SEL_GROUP:
                levels = [self._ensure_group(data, ids[0]).overrides]
            else:
                levels = [lk.overrides for lk in (data.lock(i) for i in ids) if lk is not None]
            hit = False
            for lv in levels:
                if clean is None:
                    hit = lv.pop(key, None) is not None or hit
                elif lv.get(key) != list(clean):
                    lv[key] = list(clean)
                    hit = True
            return None if hit else False

        word = "reset Viewport color" if clean is None else "Viewport color"
        ok = self._edit(f"{UNDO_PREFIX}{word} on {self._label_target()}", change)
        if ok:
            self.view.set_message(f"Viewport color {'reset' if clean is None else 'set'} on {self._label_target()}"
                                  + ("" if self.shade_on() else "; it shows while Shade is on"))
        return bool(ok)

    def reset_viewport_color(self) -> bool:
        return self.set_viewport_color(None)
