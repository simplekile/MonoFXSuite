"""
MONO Grooming panel, hair shells (D2, L2): the controller's part, mixed into `controller.GroomController`. Qt-free.

The view (`ui_shells`) fires shell_pick / shell_eye / shell_layer_step / shell_rename / shell_duplicate / shell_mirror
/ shell_delete / shell_select_locks / shell_add_cap / shell_add_sheet / shell_edit / shell_mirror_x / shell_symmetric
/ shell_part; each write is ONE adapter call (its own undo step, `config.UNDO_SHELL`) inside `_run`. What is picked,
hidden and the layer looked at are view state (`cap_tool.VIEW`), never written to the node. The viewer state's Shell
tool (L2, `grooming_loft_state`; it replaced D2's Cap tool) shares the same VIEW and reads its picks from it;
`points_keys.HOOKS["shells"]` (when set by the state) is told to redraw after a view change.
"""

from __future__ import annotations

from typing import Any

from tools.fx.grooming import cap_tool, config, loft_tool

TOOL_CAP = "cap"
DELETE_AGAIN = "Click Delete again to delete {name}; {locks} stay where they are, on no shell"
NO_CAP_TOOL = "The Shell tool is not installed here (Houdini's viewer state): the shell list still works"
TOOL_SCALP: dict[str, bool] = {}   # node path -> Display > Scalp as the artist had it, while a shell tool shows it


class ShellsMixin:
    """The Shells section's answers. Needs `self.adapter`, `self.node`, `self.view`, `self.data()`, `self._run`,
    `self.select` (the lock tree's selection)."""

    _shell_delete_armed: int | None = None

    # ------------------------------------------------------------------ showing
    def shell_rows(self, data=None) -> list[dict]:
        data = data or self.data()
        cap_tool.VIEW.forget(s.id for s in data.shells)
        return cap_tool.shell_rows(data, cap_tool.VIEW)

    def shell_props(self, data=None) -> list[tuple[str, str]]:
        """The picked shell's Properties (section 6): a seeded cap (not moved by the Shell tool yet) its crown and
        keys, any other its grid, Mirror X, the picked point, how far off the scalp it is and its twin."""
        data = data or self.data()
        sid = cap_tool.VIEW.picked
        sh = data.shell(sid) if sid is not None else None
        if sh is None:
            return []
        if sh.seeded:
            return cap_tool.cap_properties(sh, self._shell_unit(), data) if sh.is_seeded_cap else []
        m = self._shell_mesh(sh)
        return [] if m is None else loft_tool.loft_properties(sh, m, self._shell_picks(sh.id), self._shell_unit(), data)

    def _shell_mesh(self, sh):
        """The shell's `LoftMesh`: the adapter's (over the rest scalp), else from its points alone."""
        fn = getattr(self.adapter, "shell_mesh", None)
        try:
            if fn is not None:
                return fn(self.node, sh.id)
            from tools.fx.grooming import shells
            return shells.LoftMesh(sh.sections, sh.closed, sh.apex, cm_per_unit=self._shell_unit())
        except Exception:
            return None

    def _shell_picks(self, sid: int) -> list:
        """The Shell tool's picked points, while it edits this shell."""
        try:
            from apps.houdini import grooming_loft_state as ls
        except Exception:
            return []
        s = ls.session() if ls.on() else None
        return list(s.picks) if s is not None and cap_tool.VIEW.picked == sid else []

    def shell_strip(self, data=None) -> dict | None:
        """The picked shell's strip (section 6): name, Mirror X, the grid text and the hint line; None: nothing
        picked."""
        data = data or self.data()
        sid = cap_tool.VIEW.picked
        sh = data.shell(sid) if sid is not None else None
        if sh is None:
            return None
        m = None if sh.seeded and not getattr(self.adapter, "shell_mesh", None) else self._shell_mesh(sh)
        grid = "" if m is None else loft_tool.grid_text(m.sections.shape[0], m.M, m.closed, m.apex is not None)
        uneven = 0
        if m is not None and sh.mirror:
            uneven = loft_tool.uneven(m.apex, m.sections, m.closed, cm_per_unit=self._shell_unit())
        on = self.shell_tool_on()
        hint = ("Drag a point or a ring to move it with the mouse; Shift + drag pushes it out or in; Ctrl + click adds"
                " a ring or a point"
                if on else "Edit opens the Shell tool in the viewport")
        return {"id": sh.id, "name": sh.name, "mirror": bool(sh.mirror), "uneven": uneven, "grid": grid,
                "part": bool(sh.part), "hint": hint, "tool_on": on}

    def _shell_unit(self) -> float:
        unit = getattr(self.adapter, "unit_cm", None)
        try:
            return float(unit(self.node)) if unit is not None else 1.0
        except Exception:
            return 1.0

    def show_shells(self, data=None) -> None:
        show = getattr(self.view, "show_shells", None)
        if show is None or self.node is None:
            return
        try:
            data = data or self.data()
        except Exception:
            return
        try:
            show(self.shell_rows(data), self.shell_props(data), self.shell_strip(data))
        except TypeError:          # a view from before L2's strip
            show(self.shell_rows(data), self.shell_props(data))

    def _shells_changed(self) -> None:
        """A view change: the list again, and the viewport's shells drawn again."""
        self.show_shells()
        from tools.fx.grooming import points_keys
        redraw = points_keys.HOOKS.get("shells") if hasattr(points_keys, "HOOKS") else None
        if callable(redraw):
            try:
                redraw()
            except Exception:
                pass

    def _say(self, text: str, warn: bool = False, error: bool = False) -> None:
        try:
            self.view.set_message(text, error=error, warn=warn)
        except TypeError:   # a view without warnings
            self.view.set_message(text, error=error or warn)

    # ------------------------------------------------------------------ view state
    def shell_pick(self, sid: int) -> None:
        v = cap_tool.VIEW
        v.picked = None if v.picked == sid else int(sid)
        self._shell_delete_armed = None
        self._shells_changed()

    def shell_eye(self, sid: int) -> None:
        v = cap_tool.VIEW
        sid = int(sid)
        if sid in v.hidden:
            v.hidden.discard(sid)
        else:
            v.hidden.add(sid)
        self._shells_changed()

    def shell_layer_step(self, sid: int, n: int) -> None:
        data = self.data()
        sh = data.shell(int(sid))
        if sh is None:
            return
        cap_tool.VIEW.step(sh, int(n))
        self.view.set_message(f"{sh.name}: layer {cap_tool.layer_text(cap_tool.VIEW.layer(sh))}")
        self._shells_changed()

    def shell_select_locks(self, sid: int) -> None:
        ids = self.data().shell_locks(int(sid))
        if not ids:
            self.view.set_message("No lock is made on this shell yet")
            return
        from tools.fx.grooming.controller import SEL_LOCKS
        self.select(SEL_LOCKS, tuple(ids))

    # ------------------------------------------------------------------ writes
    def _shell_write(self, step: str, call) -> Any:
        result = self._run(config.UNDO_SHELL[step], call)
        if isinstance(result, dict) and result.get("message"):
            self.view.set_message(result["message"])
        self._shells_changed()
        return result

    def shell_rename(self, sid: int, name: str) -> None:
        self._shell_write("rename", lambda: self.adapter.rename_shell(self.node, int(sid), name))

    def shell_duplicate(self, sid: int) -> None:
        self._shell_write("duplicate", lambda: self.adapter.duplicate_shell(self.node, int(sid)))

    def shell_mirror(self, sid: int) -> None:
        self._shell_write("mirror", lambda: self.adapter.mirror_shell(self.node, int(sid)))

    def shell_delete(self, sid: int) -> None:
        """The second click deletes (the panel's rule for what cannot be seen again without Undo)."""
        sid = int(sid)
        data = self.data()
        sh = data.shell(sid)
        if sh is None:
            return
        if self._shell_delete_armed != sid:
            self._shell_delete_armed = sid
            n = len(data.shell_locks(sid))
            self._say(DELETE_AGAIN.format(name=sh.name, locks=cap_tool.lock_count_text(n)), warn=True)
            return
        self._shell_delete_armed = None
        self._shell_write("delete", lambda: self.adapter.delete_shell(self.node, sid))

    def shell_mirror_x(self, sid: int, on: bool | None = None) -> None:
        """Mirror X on / off (None: the other way)."""
        sh = self.data().shell(int(sid))
        if sh is None:
            return
        value = (not sh.mirror) if on is None else bool(on)
        self._shell_write("mirror_x", lambda: self.adapter.set_mirror(self.node, sh.id, value))

    def shell_symmetric(self, sid: int, side: str = loft_tool.SIDES[0]) -> None:
        self._shell_write("symmetric", lambda: self.adapter.make_symmetric(self.node, int(sid), side))

    # ------------------------------------------------------------------ the Shell tool (L2)
    def shell_add_cap(self) -> None:
        cap_tool.VIEW.picked = None
        self._shell_tool("cap")

    def shell_add_sheet(self) -> None:
        cap_tool.VIEW.picked = None
        self._shell_tool("sheet")

    def shell_edit(self, sid: int) -> None:
        cap_tool.VIEW.picked = int(sid)
        self._shell_tool("")

    def shell_part(self, sid: int) -> None:
        """Part (P): the Shell tool on this shell with the next drag on the scalp as its part."""
        cap_tool.VIEW.picked = int(sid)
        if self._shell_tool(""):
            try:
                from apps.houdini import grooming_loft_state as ls
                if ls.session() is not None:
                    ls.session().part_mode = True
                    self._say("Part: drag along the scalp where the hair parts")
            except Exception:
                pass

    # ------------------------------------------------------------------ the scalp while a shell tool is on
    def shell_tool_on(self) -> bool:
        """Draw lock or a shell-making mode (the Cap tool, the sheet tool to come) is on for this node: they click on
        the skin. The viewer state says (`shell_tool_on`, for any panel on the node), else this panel's own tool."""
        if self.node is None:
            return False
        if getattr(self, "tool", None) == "draw":
            return True
        mod = self.points_state() if hasattr(self, "points_state") else None
        fn = getattr(mod, "shell_tool_on", None) if mod is not None else None
        try:
            return bool(fn(self.node)) if fn is not None else False
        except Exception:
            return False

    def sync_tool_scalp(self) -> bool:
        """Lead 105 (2026-12-12): Display > Scalp shows by itself while a shell tool is on, and goes back to what the
        artist had when it ends. A toggle meanwhile is the artist's: it holds and is what comes back (`set_overlay`).
        Scalp X-ray is left alone. View only: the overlays' own drawing, no undo step, no node write. Kept by node
        path (`TOOL_SCALP`), so two panels on one node hold it once. True when the scalp was drawn again."""
        if self.node is None:
            return False
        try:
            path = self.node_path()
        except Exception:
            return False
        on = self.shell_tool_on()
        o = getattr(self, "overlays", None) or {"scalp": False, "source": "off"}
        if on and path not in TOOL_SCALP:
            TOOL_SCALP[path] = bool(o.get("scalp"))
            return False if o.get("scalp") else self._show_scalp(True)
        if not on and path in TOOL_SCALP:
            before = TOOL_SCALP.pop(path)
            return False if bool(o.get("scalp")) == before else self._show_scalp(before)
        return False

    def tool_scalp_choice(self, value: bool) -> None:
        """The artist toggled Display > Scalp: while a shell tool shows it, that is what comes back after."""
        try:
            path = self.node_path()
        except Exception:
            return
        if path in TOOL_SCALP:
            TOOL_SCALP[path] = bool(value)

    def tool_scalp_drop(self) -> None:
        """Another node: what the old one had is not put back on the new one."""
        try:
            TOOL_SCALP.pop(self.node_path(), None)
        except Exception:
            pass

    def _show_scalp(self, value: bool) -> bool:
        self.overlays = {**(getattr(self, "overlays", None) or {"scalp": False, "source": "off"}), "scalp": value}
        if hasattr(self.view, "set_overlays"):
            self.view.set_overlays(dict(self.overlays))
        for ui, c in self._siblings():
            c.overlays = dict(self.overlays)
            if hasattr(ui, "set_overlays"):
                ui.set_overlays(dict(self.overlays))
        return self._draw_overlays()

    def _shell_tool(self, start: str = "") -> bool:
        """The Shell tool on this node: the picked shell to edit, else `start` "cap" / "sheet" makes one."""
        state = getattr(self.adapter, "points_state", None)
        if state is None and getattr(self.adapter, "__name__", "") == "apps.houdini.grooming_adapter":
            try:
                from apps.houdini import grooming_points_state as state
            except Exception:
                state = None
        shell = getattr(state, "enter_shell", None) if state is not None else None
        cap = getattr(state, "enter_cap", None) if state is not None else None
        if (shell is None and cap is None) or self.node is None:
            self._say(NO_CAP_TOOL, warn=True)
            self._shells_changed()
            return False
        ok = True
        try:
            if shell is not None:
                shell(self.node, cap_tool.VIEW.picked, start)
            else:
                cap(self.node, cap_tool.VIEW.picked)
        except Exception as e:
            self._say(f"Shell tool: {e}", error=True)
            ok = False
        self.sync_tool_scalp()
        self._shells_changed()
        return ok

    _cap_tool = _shell_tool
