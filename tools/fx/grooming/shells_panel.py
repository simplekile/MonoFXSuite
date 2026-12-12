"""
MONO Grooming panel, hair shells (D2): the controller's part, mixed into `controller.GroomController`. Qt-free.

The view (`ui_shells`) fires shell_pick / shell_eye / shell_layer_step / shell_rename / shell_duplicate / shell_mirror
/ shell_delete / shell_select_locks / shell_add_cap / shell_edit; each write is ONE adapter call (its own undo step,
`config.UNDO_SHELL`) inside `_run`. What is picked, hidden and the layer looked at are view state
(`cap_tool.VIEW`), never written to the node. The viewer state's Cap tool shares the same VIEW and reads its picks
from it; `points_keys.HOOKS["shells"]` (when set by the state) is told to redraw after a view change.
"""

from __future__ import annotations

from typing import Any

from tools.fx.grooming import cap_tool, config

TOOL_CAP = "cap"
DELETE_AGAIN = "Click Delete again to delete {name}; {locks} stay where they are, on no shell"
NO_CAP_TOOL = "The Cap tool is not installed here (Houdini's viewer state): the shell list still works"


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
        data = data or self.data()
        sid = cap_tool.VIEW.picked
        sh = data.shell(sid) if sid is not None else None
        if sh is None or sh.kind != "cap":
            return []
        return cap_tool.cap_properties(sh, self._shell_unit(), data)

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
        self.view.set_message(f"{sh.name}: layer {cap_tool.layer_text(sh.kind, cap_tool.VIEW.layer(sh))}")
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

    # ------------------------------------------------------------------ the Cap tool
    def shell_add_cap(self) -> None:
        cap_tool.VIEW.picked = None
        self._cap_tool()

    def shell_edit(self, sid: int) -> None:
        cap_tool.VIEW.picked = int(sid)
        self._cap_tool()

    def _cap_tool(self) -> None:
        state = getattr(self.adapter, "points_state", None)
        if state is None and getattr(self.adapter, "__name__", "") == "apps.houdini.grooming_adapter":
            try:
                from apps.houdini import grooming_points_state as state
            except Exception:
                state = None
        enter = getattr(state, "enter_cap", None) if state is not None else None
        if enter is None or self.node is None:
            self._say(NO_CAP_TOOL, warn=True)
            self._shells_changed()
            return
        try:
            enter(self.node, cap_tool.VIEW.picked)
        except Exception as e:
            self._say(f"Cap tool: {e}", error=True)
        self._shells_changed()
