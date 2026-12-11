"""Quick shade, the controller's part (t166; the view is `ui_shade.py`, the node's part `build_hda._shade_branch`).

Shade on / off and the overlay are view state: the adapter sets them with undo off and OnLoaded turns Shade off. The
look is the groom's: `adapter.set_shade_look` is one undo step a call. Qt-free, so it runs with a fake adapter.
"""
from __future__ import annotations

from tools.fx.grooming import config, model

SEL_GROUP, SEL_LOCKS = "group", "locks"   # controller's selection kinds
UNDO_PREFIX = f"{config.HDA_LABEL}: "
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
            refresh()
        if changed and not self.shade_on():
            self.view.set_message("Hair look set; it shows while Shade is on")
        return True

    def reset_shade_look(self) -> bool:
        return self.set_shade_look(**{k: v[1] for k, v in config.SHADE_LOOK.items()})

    def attach_shade(self) -> None:
        """On attach: the overlay is the artist's own (the panel's prefs), the toggle the node's."""
        overlay = getattr(self.view, "shade_overlay", None)
        if overlay is not None:
            self.set_shade_overlay(overlay())
        self.show_shade()

    # ---- schema 13: a lock's / group's Viewport color ----
    def shade_props(self, data: model.GroomData, props: dict) -> dict:
        """The Settings tab's Viewport color row, for a group or locks (lock > group > none; All locks has none)."""
        kind, ids = self.selection
        if kind == SEL_GROUP:
            g = data.group(ids[0])
            own = model.clean_viewport_color((g.overrides if g is not None else {}).get(model.VIEWPORT_COLOR_SETTING))
            props["viewport_color_row"] = {"value": own, "source": "", "own": own is not None, "mixed": False,
                                           "tip": VIEWPORT_COLOR_TIP}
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
        return props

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
