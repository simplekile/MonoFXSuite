"""
MONO Grooming's workspace in Houdini (v0.2a last task; the entries and what they call:
`tools.fx.grooming.workspace`).

- `radial(entry)`: what the radial menu "MONO Grooming" runs. It finds the open panel's controller (the
  same function as the panel's button) or, without a panel, a controller on the scene's MONO Grooming node
  whose messages go to Houdini's status line; with no such node it says so on the status line, never raises.
- `radial_on()` / `radial_off()`: the panel shown puts the viewport's radial menu (key C) on "MONO Grooming"
  and remembers the user's; the last panel hidden (closed, or its desktop left) puts the user's back, unless
  the user picked another meanwhile. Houdini 22 has no public call for it: `hou.ui._setActiveRadialMenu` /
  `_getActiveRadialMenu` (spike t72). Without them both return False and the panel asks the user once to
  pick it by hand (the plan's fallback). A desktop's own `radial menu set` line is not used: switching back
  to the user's desktop did not put their radial menu back (spike t72).
- `open_workspace()` / `leave_workspace()`: the desktop "MONO_Grooming" (`desktop/MONO_Grooming.desk`), and
  back to the desktop the user had before. The user picks the desktop from Houdini's desktop list; these are
  for scripts and tests.
"""

from __future__ import annotations

import traceback

import hou

from tools.fx.grooming import workspace as ws

_KEPT = "_mono_grooming_workspace"      # on hou.session: survives a reload of this module


def _kept() -> dict:
    got = getattr(hou.session, _KEPT, None)
    if got is None:
        got = {"radial_before": None, "desk_before": None, "errors": []}
        setattr(hou.session, _KEPT, got)
    return got


def _status(text: str, error: bool = False) -> None:
    try:
        hou.ui.setStatusMessage(text, hou.severityType.Warning if error else hou.severityType.Message)
    except Exception:
        pass


class StatusView:
    """A controller's view without a panel: the message line is Houdini's status line, the rest does nothing."""

    def set_message(self, text: str, error: bool = False) -> None:
        if text:
            _status("MONO Grooming: " + text if not text.startswith("MONO Grooming") else text, error)

    def __getattr__(self, name):
        return lambda *a, **k: None


def _panels() -> list:
    from tools.fx.grooming import controller as ctl
    return ctl.live_panels()


def controller():
    """The open panel's controller (a visible one first), else one without a panel on the scene's MONO
    Grooming node, else None."""
    panels = _panels()
    shown = [c for ui, c in panels if _visible(ui)]
    if shown or panels:
        return (shown or [c for _ui, c in panels])[-1]
    from tools.fx.grooming import controller as ctl
    adapter = ctl._adapter()
    nodes = adapter.find_nodes()
    if not nodes:
        return None
    c = ctl.GroomController(adapter, StatusView())
    c.set_node(nodes[0])
    return c


def _visible(ui) -> bool:
    try:
        return bool(ui.isVisible())
    except RuntimeError:
        return False


def radial(entry: str) -> bool:
    """A radial menu entry. Never raises: a failure goes to the status line."""
    try:
        c = controller()
        if c is None:
            _status(ws.NO_NODE, error=True)
            return False
        return _said(c, lambda: ws.run(c, entry))
    except Exception as e:
        _kept()["errors"] = (_kept()["errors"] + [traceback.format_exc()])[-10:]
        label = next((e[1] for e in ws.ENTRIES if e[0] == entry), entry)
        _status(f"MONO Grooming: {label} failed: {e}", error=True)
        return False


def _status_after_menu(text: str, error: bool = False) -> None:
    """The status line now and once more after the radial menu has closed: an entry's script runs while the menu is
    up, and what it put on the status line was gone once it closed (075's item 5: a radial Paint with no paint layer
    said nothing, the panel's line said why)."""
    _status(text, error)
    try:
        import hdefereval
        hdefereval.executeDeferred(lambda: _status(text, error))
    except Exception:          # no UI (hython, tests)
        pass


def _said(c, call):
    """Run a radial entry with what the panel says also put on the status line: the artist is looking at the
    viewport, not at the panel (t73: Paint with a lock selected said nothing where it was used)."""
    view = c.view
    own = getattr(view, "set_message", None)
    if own is None or isinstance(view, StatusView):
        return call()

    def both(text, error=False, *a, **k):
        own(text, error, *a, **k)
        if text:
            _status_after_menu("MONO Grooming: " + text if not text.startswith("MONO Grooming") else text, error)
    had_own = "set_message" in getattr(view, "__dict__", {})   # set on the instance before (a test's spy)
    view.set_message = both
    try:
        return call()
    finally:
        if had_own:
            view.set_message = own
        else:
            del view.set_message           # the class's own method again


# ---------------------------------------------------------------------------
# The operation toolbar (W1, P3 T): the viewer states' bar calls the panel's controller, as the radial menu does
# ---------------------------------------------------------------------------

TOOLBAR_CALLS = ("set_tool", "toggle_section", "toggle_redraw", "handles_auto", "reset_tilt", "reset_shape",
                 "set_tilt_deg", "set_section_x")


def toolbar(name: str, *args) -> bool:
    """A toolbar change (`points_keys.toolbar_change` gives `name` and `args`): the controller's own function, the one
    the panel's button called before the toolbar replaced it. Never raises: a failure goes to the status line."""
    if name not in TOOLBAR_CALLS:
        raise KeyError(name)
    try:
        c = controller()
        if c is None:
            _status(ws.NO_NODE, error=True)
            return False
        return bool(_said(c, lambda: getattr(c, name)(*args)))
    except Exception as e:
        _kept()["errors"] = (_kept()["errors"] + [traceback.format_exc()])[-10:]
        _status(f"MONO Grooming: {name} failed: {e}", error=True)
        return False


# The tree's lock actions from the viewport's right-click menu (`points_keys.lock_menu_calls`): the controller's own
# functions, the ones the tree's `ui_menus.lock_menu` fires. Group actions are not here: they stay in the tree.
MENU_CALLS = ("copy_settings", "paste_settings", "select", "reset_settings", "move_to_group", "new_group_for",
              "confirm_matches", "measure_locks", "measure_again", "edit_whorls", "set_row_display")


def menu_calls(calls) -> bool:
    """Run [(name, args)] on the panel's controller, its messages on the status line too; the result of the last.
    New group with a panel open goes through the tree's own `ui_menus.new_group`, which then starts its rename (F2).
    Never raises: a failure goes to the status line."""
    calls = list(calls)
    for name, _args in calls:
        if name not in MENU_CALLS:
            raise KeyError(name)
    try:
        c = controller()
        if c is None:
            _status(ws.NO_NODE, error=True)
            return False
        ok = False
        for name, args in calls:
            ui = next((u for u, pc in _panels() if pc is c), None) if name == "new_group_for" else None
            if ui is not None:
                from tools.fx.grooming import ui_menus
                ok = bool(_said(c, lambda: ui_menus.new_group(ui, list(args[0])) or True))
            else:
                ok = bool(_said(c, lambda n=name, a=args: getattr(c, n)(*a)))
        return ok
    except Exception as e:
        _kept()["errors"] = (_kept()["errors"] + [traceback.format_exc()])[-10:]
        _status(f"MONO Grooming: {calls[-1][0] if calls else 'menu'} failed: {e}", error=True)
        return False


def settings_source() -> str:
    """The copied settings' lock name for the menu's Paste settings ("" before a copy or with no panel open: a
    controller made without a panel holds no copy)."""
    try:
        panels = _panels()
        c = (([c for ui, c in panels if _visible(ui)] or [c for _ui, c in panels]) or [None])[-1]
        return str(c.settings_source() or "") if c is not None else ""
    except Exception:
        return ""


def toolbar_strip() -> dict:
    """What the panel shows for the tool in hand (`controller.tool_strip`), for the toolbar's values; {} without an
    open panel (the toolbar then shows the tool record alone)."""
    try:
        panels = _panels()
        c = (([c for ui, c in panels if _visible(ui)] or [c for _ui, c in panels]) or [None])[-1]
        return dict(c.tool_strip()) if c is not None and getattr(c, "node", None) is not None else {}
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# L / B from Select too (P5, the user 2026-12-06): the shelf tools config/Hotkeys binds in the Scene Viewer
# ---------------------------------------------------------------------------

def _scene_viewer():
    """The Scene Viewer under the cursor, else the first one."""
    try:
        pane = hou.ui.paneTabUnderCursor()
        if pane is not None and pane.type() == hou.paneTabType.SceneViewer:
            return pane
        return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)
    except Exception:
        return None


def hotkey_target():
    """(node, in a SOP network): the MONO Grooming node L / B act on in the viewer's network, selected first, else
    the displayed one (`workspace.hotkey_target`), else None."""
    from apps.houdini import grooming_adapter as ga
    nt = ga._node_type()
    viewer = _scene_viewer()
    net = viewer.pwd() if viewer is not None else None
    sop = net is not None and net.childTypeCategory() == hou.sopNodeTypeCategory()
    if nt is None:
        return None, sop
    selected = [n for n in hou.selectedNodes() if n.type() == nt]
    here = [n for n in selected if net is not None and n.parent() == net]
    shown = net.displayNode() if sop else None
    displayed = shown if shown is not None and shown.type() == nt else None
    return ws.hotkey_target(here or selected, displayed), sop


def hotkey(entry: str) -> bool:
    """L / B outside Edit points (the shelf tools `workspace.HOTKEYS` assigns): the radial menu's Draw lock / Paint on
    the selected or displayed MONO Grooming node. None there: nothing happens (outside a SOP network not even a
    message: the key does nothing there either without us). Never raises."""
    try:
        node, sop = hotkey_target()
        if node is None:
            if sop:
                _status(ws.NO_TARGET)
            return False
        c = controller()
        if c is None or getattr(c, "node", None) is None or c.node.path() != node.path():
            if c is not None and not isinstance(getattr(c, "view", None), StatusView):
                c.set_node(node)            # the panel moves to the node the key acts on
            else:
                from tools.fx.grooming import controller as ctl
                c = ctl.GroomController(ctl._adapter(), StatusView())
                c.set_node(node)
        return bool(_said(c, lambda: ws.run(c, entry)))
    except Exception as e:
        _kept()["errors"] = (_kept()["errors"] + [traceback.format_exc()])[-10:]
        _status(f"MONO Grooming: {entry} failed: {e}", error=True)
        return False


def checked(entry: str) -> bool:
    """The radial menu's check mark of a toggle entry; never raises (Houdini evaluates it on opening)."""
    try:
        panels = _panels()
        c = (([c for ui, c in panels if _visible(ui)] or [c for _ui, c in panels]) or [None])[-1]
        return ws.checked(c, entry)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# The radial menu (key C in the viewport)
# ---------------------------------------------------------------------------

def _radial_api():
    get = getattr(hou.ui, "_getActiveRadialMenu", None)
    put = getattr(hou.ui, "_setActiveRadialMenu", None)
    return (get, put) if get is not None and put is not None and hou.ui.radialMenu(ws.RADIAL_NAME) is not None \
        else (None, None)


def active_radial() -> str | None:
    get, _put = _radial_api()
    return get() if get is not None else None


def radial_on() -> bool:
    """The viewport's radial menu becomes MONO Grooming; the user's is remembered. False when Houdini does not
    allow it (no such call, or the menu file is not installed)."""
    if not hou.isUIAvailable():
        return False
    get, put = _radial_api()
    if put is None:
        return False
    now = get()
    if now != ws.RADIAL_NAME:
        _kept()["radial_before"] = now
        put(ws.RADIAL_NAME)
    return get() == ws.RADIAL_NAME


def radial_off(still_shown: bool | None = None) -> bool:
    """The user's radial menu back, once no panel is shown. True when it was put back."""
    if not hou.isUIAvailable():
        return False
    if still_shown is None:
        still_shown = any(_visible(ui) for ui, _c in _panels())
    if still_shown:
        return False
    get, put = _radial_api()
    before = _kept().get("radial_before")
    if put is None or not before or get() != ws.RADIAL_NAME:
        return False         # the user picked another radial menu meanwhile: theirs stays
    put(before)
    _kept()["radial_before"] = None
    return get() == before


# ---------------------------------------------------------------------------
# The desktop
# ---------------------------------------------------------------------------

def open_workspace() -> bool:
    """Switch to the desktop MONO_Grooming, remembering the user's."""
    desk = hou.ui.desktop(ws.DESK_NAME)
    if desk is None:
        _status(f"MONO Grooming: the desktop {ws.DESK_NAME} is not installed", error=True)
        return False
    cur = hou.ui.curDesktop().name()
    if cur != ws.DESK_NAME:
        _kept()["desk_before"] = cur
    desk.setAsCurrent()
    return hou.ui.curDesktop().name() == ws.DESK_NAME


def leave_workspace() -> bool:
    """Back to the desktop the user had before `open_workspace`."""
    before = _kept().get("desk_before")
    desk = hou.ui.desktop(before) if before else None
    if desk is None:
        return False
    desk.setAsCurrent()
    return hou.ui.curDesktop().name() == before


__all__ = ["radial", "checked", "toolbar", "toolbar_strip", "TOOLBAR_CALLS", "menu_calls", "MENU_CALLS",
           "settings_source", "controller", "radial_on", "radial_off", "active_radial", "open_workspace",
           "leave_workspace", "StatusView"]
