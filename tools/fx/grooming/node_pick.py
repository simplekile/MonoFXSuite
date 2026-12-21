"""Which MONO Grooming node the panel edits: the node menu and Follows selection (t212, the user's "làm cả hai").

With several MONO Grooming nodes in a scene the panel used to stay on the node it opened on: only the shelf tool
re-targeted it, and only a floating window (a docked Python Panel never changed node). Now:
  - the node menu lists every MONO Grooming node in the scene; a pick switches the panel to it (`set_node`, which
    ends Paint / Edit points / Draw lock of the old node first) and makes it Houdini's selected node, so panel and
    selection agree; Show in Network Editor selects and frames it;
  - Follows selection (a view pref of the panel, `grooming_prefs.json`): while on, a MONO Grooming node selected in
    the Network Editor becomes the panel's node. Only a CHANGE of the selection counts: every `set_node` (a pick, the
    shelf tool, opening the panel) remembers the selection as it is, so what was already selected never takes the
    panel back; turning the toggle on forgets it. Selecting anything else changes nothing. It never switches while a
    mouse button is held (a drag), a slider is dragged, a change is cooking, or a tool runs on the node (Paint, Edit
    points, Draw lock): the message line says to end the tool once, and the switch happens at the next poll after.
Both are view state: no undo step, nothing is written to any node. The read is `adapter.selected_groom_nodes()`
from the panel's poll, which runs from Houdini's idle loop (`controller._when_idle`), never inside a cook.

The pure parts (`follow_target`, `switch_blocked`, `menu_entries`) take paths and flags, so tests need no Houdini.
"""
from __future__ import annotations

from typing import Any

TOOL_WORDS = {"paint": "Paint", "points": "Edit points", "draw": "Draw lock"}


def _path(node: Any) -> str:
    path = getattr(node, "path", None)
    try:
        return path() if callable(path) else str(node or "")
    except Exception:   # a deleted node
        return ""


def split_path(path: str) -> tuple[str, str]:
    """(name, network) of a node path: "/obj/char_Helen/groom_hair" -> ("groom_hair", "/obj/char_Helen")."""
    network, _, name = path.rstrip("/").rpartition("/")
    return name or path, network or "/"


def follow_target(current: str, selected: list[str], seen: list[str] | None = None) -> str | None:
    """The MONO Grooming node the panel should follow, from those selected (in selection order), or None to stay.
    The current node among the selection keeps the panel where it is (no jumping between two selected grooms);
    otherwise the one selected last. `seen` is the selection the panel already answered (None: none yet): the same
    one again is no new choice, unless the panel has no node."""
    if not selected or current in selected or (current and selected == seen):
        return None
    return selected[-1]


def switch_blocked(tool: str, slider_drag: bool, held: bool, busy: bool) -> tuple[str, bool]:
    """Why Follows selection must wait now: (reason, say it). A held mouse button (a drag in any pane), a slider
    drag and a running change end by themselves, so they wait silently; a tool waits for the artist, who is told."""
    if held or slider_drag or busy:
        return ("held" if held else "slider" if slider_drag else "busy"), False
    word = TOOL_WORDS.get(tool or "")
    if word:
        return word, True
    return "", False


def menu_entries(paths: list[str], current: str) -> list[dict]:
    """The node menu's rows: every MONO Grooming node by path, the open one marked."""
    rows = []
    for path in sorted(set(paths)):
        name, network = split_path(path)
        rows.append({"path": path, "name": name, "network": network, "current": path == current})
    return rows


class NodePickMixin:
    """The controller's part: `node_menu`, `pick_node`, `show_in_network`, `set_follow`, `poll_follow`."""

    follow = False
    _follow_seen: list | None = None       # the selection already answered (paths); None: none yet
    _follow_refused: tuple | None = None   # (target, reason) said once on the message line

    # -- the menu --------------------------------------------------------
    def _scene_nodes(self) -> list:
        find = getattr(self.adapter, "find_nodes", None)
        if find is None:
            return []
        try:
            return list(find())
        except Exception:
            return []

    def _current_path(self) -> str:
        return _path(self.node) if self.node is not None else ""

    def node_menu(self) -> dict:
        """What the node menu shows: the nodes, the follow toggle, whether Show in Network Editor can run."""
        rows = menu_entries([p for p in (_path(n) for n in self._scene_nodes()) if p], self._current_path())
        return {"nodes": rows, "follow": bool(self.follow), "can_show": self.node is not None}

    def _node_at(self, path: str) -> Any:
        for node in self._scene_nodes():
            if _path(node) == path:
                return node
        return None

    def _selection(self) -> list | None:
        """Houdini's selected MONO Grooming nodes, None when they cannot be read."""
        read = getattr(self.adapter, "selected_groom_nodes", None)
        if read is None:
            return None
        try:
            return list(read())
        except Exception:
            return None

    def remember_selection(self) -> None:
        """The selection as it is now is answered: Follows selection acts on the next change only (`set_node`)."""
        selected = self._selection()
        if selected is not None:
            self._follow_seen = [p for p in (_path(n) for n in selected) if p]

    def _select(self, node: Any) -> None:
        """Make the picked node Houdini's selected node (view only: no undo step)."""
        call = getattr(self.adapter, "select_node", None)
        if call is None:
            return
        try:
            call(node)
        except Exception as e:
            self.view.set_message(f"Could not select the node: {e}", error=True)
            return
        self.remember_selection()

    def pick_node(self, path: str) -> bool:
        """The node menu's pick: the panel edits that node (a tool on the old node ends, as `set_node` does) and
        Houdini selects it."""
        if not path:
            return False
        if path == self._current_path():
            if self.node_alive():
                self._select(self.node)
            return False
        node = self._node_at(path)
        if node is None:
            self.view.set_message(f"{path} is no longer in the scene", error=True)
            return False
        self._switch_to(node, why="")
        self._select(node)    # after the switch: the old node's tool has ended
        return True

    def _switch_to(self, node: Any, why: str) -> None:
        tool = getattr(self, "tool_now", lambda: "select")()
        ended = TOOL_WORDS.get(tool or "")
        self._follow_refused = None
        if self.node is not None and not self.node_alive():
            self.node_gone()     # the old node was deleted: nothing may be called on it (set_node ends its tools)
            ended = None
        self.set_node(node)
        name, network = split_path(_path(node))
        text = f"Editing {name} in {network}" + (f" ({why})" if why else "")
        if ended:
            text += f"; {ended} ended on the node before"
        self.view.set_message(text)

    def show_in_network(self) -> bool:
        """Select the panel's node and frame it in the Network Editor (view only: no undo step)."""
        call = getattr(self.adapter, "show_in_network", None)
        if call is None or self.node is None:
            return False
        try:
            call(self.node)
        except Exception as e:
            self.view.set_message(f"Show in Network Editor failed: {e}", error=True)
            return False
        return True

    # -- Follows selection -------------------------------------------------
    def set_follow(self, on: bool) -> None:
        """The view's toggle (it saves the pref); turning it on follows the current selection at the next poll."""
        self.follow = bool(on)
        self._follow_seen = None
        self._follow_refused = None

    def _held(self) -> bool:
        held = getattr(self.view, "pointer_held", None)
        try:
            return bool(held()) if held is not None else False
        except Exception:
            return False

    def _busy_now(self) -> bool:
        busy = getattr(self.view, "change_running", None)
        try:
            return bool(busy()) if busy is not None else False
        except Exception:
            return False

    def poll_follow(self) -> bool:
        """Follows selection, from the poll: True when the panel switched node (the poll then has nothing left)."""
        if not self.follow:
            return False
        selected = self._selection()
        if selected is None:
            return False
        paths = [_path(n) for n in selected]
        named = [p for p in paths if p]
        current = self._current_path() if self.node_alive() else ""
        target = follow_target(current, named, self._follow_seen)
        if target is None:
            self._follow_seen, self._follow_refused = named, None
            return False
        tool = getattr(self, "tool_now", lambda: "select")() if self.node is not None else "select"
        reason, say = switch_blocked(tool, getattr(self, "_drag_origin", None) is not None, self._held(),
                                     self._busy_now())
        if reason:
            if say and self._follow_refused != (target, reason):
                name = split_path(target)[0]
                self.view.set_message(f"{name} is selected: end {reason} first (Esc), then the panel follows it")
            self._follow_refused = (target, reason)
            return False
        node = selected[paths.index(target)]
        self._switch_to(node, why="follows selection")
        return True


__all__ = ["NodePickMixin", "follow_target", "switch_blocked", "menu_entries", "split_path", "TOOL_WORDS"]
