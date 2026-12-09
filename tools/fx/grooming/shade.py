"""Quick shade, the controller's part (t166; the view is `ui_shade.py`, the node's part `build_hda._shade_branch`).

Shade on / off and the overlay are view state: the adapter sets them with undo off and OnLoaded turns Shade off. The
look is the groom's: `adapter.set_shade_look` is one undo step a call. Qt-free, so it runs with a fake adapter.
"""
from __future__ import annotations

from tools.fx.grooming import config

SHADE_ON_TEXT = ("Shade on: every lock as strands at its real width in the hair look; the arrow beside it sets the"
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
