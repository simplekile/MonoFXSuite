"""
Edit points and Draw lock of MONO Grooming (v0.2b, the Edit points redesign B3'): the grooming node's OWN Python
viewer state (`config.POINTS_STATE` == the node type `mono::grooming::0.1`), entered with `enterCurrentNodeState()`
(the panel, or Enter in the viewport over the node), `onEnter` with the node. A nodeless state cannot bind a handle
(t91 S2); as the node's state it has Houdini's own `xform` handle on the picked handles (mockup A, the user
2026-11-30; plan "Edit points redesign", "Spikes S1-S4 run ... and the user's answers").

Edit points has two steps (`points_keys.STATE.step`):
- Select: a click on hair picks a lock (Shift adds, Ctrl removes, Ctrl + Shift toggles, a plain click on empty space
  picks nothing), a drag boxes locks (a lock whose spine crosses the box), N all, Shift + N none; Enter edits the
  picks, a double-click edits one lock; Esc ends the tool.
- Edit: the picked locks' handles are screen discs (`config.HANDLE_PX` x the UI scale, the picture is the hit area)
  drawn over the hair; a click or a box picks handles with the same modifiers; N / Shift + N all / none; a drag on a
  disc moves it (every picked handle when it is picked, it alone when not; the view plane, a root on the skin), or
  redraws the lock when the strip armed Redraw; Houdini's xform handle sits on the picks (the picks' centre, the
  root when a root is picked) and moves, rotates and scales them: T / R / E / Y are Houdini's sticky handle modes, our
  code takes no letter key; a pink ring about the spine at each picked handle tilts them all (Ctrl: 15 deg steps);
  - / + one handle fewer / more on each lock. Edit never picks another lock (its tooltip says Esc). Esc goes back
  to Select (the picks kept). The other locks go to X-ray Strong and grey while editing, whatever the panel says.

Picks live in the node's hidden `config.PICKS_PARM` through `grooming_adapter.set_picks`: a pick is one undo step, so
Ctrl+Z walks picks and edits (an undo re-reads them through the node's ParmTupleChanged callback). One writer while
the tool is on: the state writes the node's focus / strands / X-ray itself, in the same call as its pick (t91 S1: the
panel's poll was 3.1 s behind a click), and never calls `setCurrentGeometrySelection` (it writes the focus parm
itself, not through `set_focus`).

It never writes the groom's data except through ONE adapter call a gesture (`set_points`, `set_tilt`, `redraw_lock`,
`set_handle_count`, `draw_lock`; one undo step each). Houdini's handle writes once, at its Changed, inside its own drag
(t91 S2: one undo step a drag); the empty begin / end pair each M press sends writes nothing.

Keys: Esc only through an application event filter (it also comes while a mouse button is held and from other
panes); every other key from `onKeyTransitEvent` down (t91 S1: a real key reaches the filter twice a keystroke),
auto-repeats ignored; D, T, R, E, Y, M are left to Houdini.

Screen work is numpy (`tools/fx/grooming/points_view.py`) from the viewport's matrices: one product a mouse move.
Draw lock (`enter_draw`) is the same state with the record's tool "draw": a drag from the skin draws a lock.
"""

from __future__ import annotations

import math
import time
import traceback

import hou

from tools.fx.grooming import config
from tools.fx.grooming import points_keys as pk
from tools.fx.grooming import points_view as pv

STATE = config.POINTS_STATE        # == config.HDA_TYPE: the node's own state
LABEL = "MONO Grooming: Edit points"
HANDLE = "picks_xform"             # the dynamic xform handle bound to the state
HOTKEY_CONTEXT = "h.pane.gview.state.sop." + hou.text.encode(STATE)   # Houdini's own rule (viewerstate.utils)
LIVE: dict = {"xray_on": True}     # "state": the running state object, "prev": the viewer's state before the tool
STATS: dict = {"drags": [], "draws": [], "clicks": [], "keys": [], "events": 0, "enters": 0, "exits": 0,
               "came_back": 0, "errors": [], "ended": [], "esc": 0, "picks": [], "handle": [], "tilts": [],
               "passive": 0, "reselected": 0, "mouse_trace": []}
REENTER_MAX = 6
REENTER_WINDOW_S = 2.0
ESC_SAME_S = 0.15        # Esc seen again within this (window and widget, ShortcutOverride and KeyPress): one press
USER_STATES = ("select", "view", "scriptselect", "xform", "edit", "scenegraphselect")
DRAW_MIN_CM = 0.8        # a drawn stroke shorter than this draws nothing
DOUBLE_PRESS_S = 0.6     # t172: a press this soon after a double-click, near it, is the double-click's own (never Houdini's)
DOUBLE_PRESS_PX = 8.0

# colours (t90 section 3; contrast measured there against Houdini's default background)
CYAN, RED, YELLOW, WHITE = (0.45, 0.95, 1.0), (1.0, 0.35, 0.35), (1.0, 0.85, 0.1), (1.0, 1.0, 1.0)
DARK = (0.04, 0.05, 0.06)
DISC_ALPHA = 0.65
TILT_RGB = (1.0, 0.651, 0.957)     # #ffa6f4
GUIDE_DEPTH_RGB = (0.72, 0.72, 0.76)  # t164: the section guide's depth axis (neutral, dashed)
HL_HOVER_ALPHA = 0.18              # B7': the hovered lock's shape, white, faint
LIVE_MESH_S = 0.03                 # B7' item 14: a mesh-only view's drag writes the handles at most this often
GRIP_RADIUS = 5.0                  # B7': a width / thickness grip's drawable radius (~8 px at UI 1, see HANDLE_DRAW_RATIO)
GRIP_HIT_PX = 5.0                  # a press within this (x the UI scale) of a grip takes it
GRIP_OUT = 1.4                     # a grip stands at least this far out (x the ring's radius), however small its section: on
#                                    the ring, its far point (where a ring is grabbed) was a grip, t100 GUI h2 / b6b
GRIP_EDGE_PX = 14.0                # t226: a grip past the viewport's edge stands this far inside it (x the UI scale)
CARRY_FACE_ALPHA = 0.18           # t160: the dragged locks' outline while they are dragged (no cook)
HL_PICK_ALPHA = 0.22               # B7': the picked locks' shapes, yellow (Houdini's picked colour), faint
LINE_RGB = (0.25, 0.55, 1.0)       # Draw lock's stroke preview
RING_PX = 2.0                      # the tilt ring's radius, x the disc's (px on screen, seen face on)
RING_HIT_PX = 6.0                  # a press within this (x the UI scale) of a ring grabs it
GIZMO_PX = 90.0                    # a plain click this close (x the UI scale) to the xform handle is the handle's
GIZMO_CENTRE_PX = 16.0             # within this (x the UI scale) of the handle's centre no ring is hit (t97 s-f 4)
TRS_ORDERS = ("srt", "str", "rst", "rts", "tsr", "trs")
XYZ_ORDERS = ("xyz", "xzy", "yxz", "yzx", "zxy", "zyx")


def _np():
    import numpy as np
    return np


def _ga():
    from apps.houdini import grooming_adapter as ga
    return ga


def _viewer():
    return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer) if hou.isUIAvailable() else None


def _note(text: str) -> None:
    STATS["errors"].append(text)
    del STATS["errors"][:-20]


def _settings_source() -> str:
    """The panel's copied settings (Paste settings of <lock>), "" without a copy."""
    from apps.houdini import grooming_workspace as gw
    return gw.settings_source()


def _menu_groups(data) -> list:
    """[(id, name)] Move to group > lists: the groups in the tree's order (`controller._group_order`: the data's, then
    groups only the locks name), Deleted locks left out, as the tree's menu."""
    from tools.fx.grooming import controller as ctl
    names = {g.id: (g.name or g.id) for g in data.groups}
    return [(gid, names.get(gid, gid)) for gid in ctl.GroomController._group_order(data)
            if gid != config.DELETED_GROUP]


# the items `_menu_lock_states` writes: a menu holding none of them skips its data read (t186)
_LOCK_STATE_ITEMS = frozenset([i for i, _t in pk.VIEW_ITEMS + pk.HAIR_ITEMS]) | pk.LOCK_MENU_ITEMS | frozenset(
    [pk.MOVE_MENU, pk.WHORL_MENU, pk.WHORL_ADD_MENU, pk.DISPLAY_MENU, pk.SETTINGS_MENU])


def _menu_whorls(data) -> list:
    return [{"id": w.id, "name": w.name, "locks": list(w.locks)} for w in getattr(data, "whorls", [])]


def _say(text: str, important: bool = False) -> None:
    pk.update(message=text)
    try:
        hou.ui.setStatusMessage(text, hou.severityType.ImportantMessage if important else hou.severityType.Message)
    except hou.Error:
        pass


def _node():
    return hou.node(pk.STATE.node) if pk.STATE.node else None


def _cap():
    from apps.houdini import grooming_loft_state as ls   # L2: the Shell tool (it replaced D2's Cap tool), a mode
    return ls


def _on() -> bool:
    if _cap().on():
        return hou.node(_cap().LOFT["node"]) is not None
    return pk.STATE.tool in (pk.TOOL_POINTS, pk.TOOL_DRAW) and _node() is not None


def _not_ours(node) -> str:
    from apps.houdini import grooming_paint_state as ps
    return ps._not_ours(node)


def _keep_selected(node) -> str:
    """t172: why the tool ends on `node` ("" when it goes on). Another node selected ends it (that node's tool is
    wanted). Nothing selected does not: the viewer is in this node's state, so it is this node's; the node is selected
    again, undo off. Houdini enters a node's state on Enter for the CURRENT node, selected or not (after Ctrl+Z
    undid a selection, a click in the network editor's empty space), and a click Houdini handles itself (a press
    the state leaves to its handle) can clear the selection: the tool then ended on the next press, a double-click's
    first click (the user: "a double-click on a lock exits Edit points"; STATS["ended"] five times "the node is no
    longer selected")."""
    from apps.houdini import grooming_paint_state as ps
    if node is None:
        return "the node is gone"
    if ps._others_selected(node):
        return "another node is selected"
    if not node.isSelected():
        try:
            with hou.undos.disabler():
                node.setSelected(True, clear_all_selected=True)
            STATS["reselected"] = STATS.get("reselected", 0) + 1
        except hou.Error:
            return "the node is no longer selected"
    return ""


def _trace(what: str, **info) -> None:
    """t172: the last mouse events with the node's selection, for a GUI check of who deselects it."""
    node = _node()
    try:
        sel = bool(node is not None and node.isSelected())
        others = len([n for n in hou.selectedNodes() if node is None or n != node])
    except hou.Error:
        sel, others = None, None
    STATS.setdefault("mouse_trace", []).append(dict(info, what=what, t=round(time.perf_counter(), 3),
                                                    step=pk.STATE.step, selected=sel, others=others))
    del STATS["mouse_trace"][:-80]


def _ui_scale() -> float:
    try:
        return float(hou.ui.globalScaleFactor())
    except (AttributeError, hou.Error):
        return 1.0


def _defer(fn) -> None:
    import hdefereval
    hdefereval.executeDeferred(fn)


def _key(dev) -> str:
    return pv.key_text(dev.keyString())


# ---------------------------------------------------------------------------
# Esc, seen by the application (a state gets no key while a mouse button is down, nor from other panes)
# ---------------------------------------------------------------------------

def _qt():
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
    except ImportError:
        from PySide2 import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def _esc_once() -> bool:
    """True for the first sight of an Esc press: the filter sees it at the window and at the widget, as
    ShortcutOverride and as KeyPress, and the state's own transit may see it too (t91 S1)."""
    now = time.perf_counter()
    if now - LIVE.get("esc_at", -1e9) < ESC_SAME_S:
        return False
    LIVE["esc_at"] = now
    return True


def _close_display_options() -> bool:
    """B7' (the user, 2026-12-03): while Houdini's Display Options is open, Esc closes it first (Houdini itself leaves it
    open, t100 k4n); the next Esc steps the tool back. True when one was open and is closed now."""
    try:
        _QtCore, _QtGui, QtWidgets = _qt()
        shut = False
        for w in QtWidgets.QApplication.topLevelWidgets():
            if w.isVisible() and w.windowTitle().startswith("Display Options"):
                w.close()
                shut = True
        return shut
    except Exception:
        _note(traceback.format_exc())
        return False


def _esc_elsewhere() -> bool:
    """B7' (t97 nit 3, the user: a defect): an Esc meant for another window. Houdini's Display Options (D) and every
    other floating window or dialog, a popup or a modal box: Esc closes it, the tool stays where it is. The filter
    took that Esc for the tool, so Display Options never closed."""
    try:
        _QtCore, _QtGui, QtWidgets = _qt()
        app = QtWidgets.QApplication
        if app.activeModalWidget() is not None or app.activePopupWidget() is not None:
            return True
        win = app.activeWindow()
        main = hou.qt.mainWindow()
        if win is None or main is None:
            return False
        if int(win.winId()) == int(main.winId()):
            return False
        panel = pk.HOOKS.get("panel_window")
        if panel is not None:
            try:
                if int(win.winId()) == int(panel().winId()):
                    return False            # the grooming panel floating: its Esc is the tool's
            except Exception:
                pass
        return True
    except Exception:
        _note(traceback.format_exc())
        return False


def _menu_takes_esc() -> bool:
    """True while the state's right-click menu is open (`onMenuPreOpen` until the next action, mouse or key event in the
    viewer), and for the other sights of the Esc that closed it. The menu is Houdini's own window: Qt's popup check
    does not see it (t97 should-fix 6)."""
    now = time.perf_counter()
    if LIVE.get("menu_open"):
        LIVE["menu_open"] = False
        LIVE["menu_esc_at"] = now
        STATS["menu_esc"] = STATS.get("menu_esc", 0) + 1
        return True
    return now - LIVE.get("menu_esc_at", -1e9) < ESC_SAME_S


MODE_QT_KEYS = {0x54: "t", 0x52: "r", 0x45: "e"}    # Qt.Key_T / Key_R / Key_E


def _mode_key_seen(key: str) -> None:
    """A T / R / E press while the mouse is over the viewer and Edit is on: the HUD's handle mode."""
    try:
        state = running()
        if state is None or pk.STATE.tool != pk.TOOL_POINTS or pk.STATE.step != pk.STEP_EDIT:
            return
        _QtCore, QtGui, QtWidgets = _qt()
        focus = QtWidgets.QApplication.focusWidget()
        if isinstance(focus, (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit)):
            return
        if not state.scene_viewer.qtScreenGeometry().contains(QtGui.QCursor.pos()):
            return                              # a key over another pane is that pane's
        state._sync_handle_mode(key)
        state.show()                            # the HUD's values now, not at the next input event (t173 b6d)
    except Exception:
        _note(traceback.format_exc())


VIEWPORT_QT_KEYS = {0x54: "t", 0x52: "r", 0x45: "e", 0x59: "y", 0x51: "q", 0x49: "i",   # Qt.Key_T ... Key_I
                    # the Pen (`points_keys.pen_viewport_key`): O, Enter (Return / keypad Enter), Backspace
                    0x4F: "o", 0x01000004: "enter", 0x01000005: "enter", 0x01000003: "backspace",
                    # the Shell tool's part and Del (`points_keys.shell_viewport_key`)
                    0x50: "p", 0x01000007: "delete"}


def _key_once(letter: str) -> bool:
    """True for the first sight of a press of `letter`: the filter sees each keystroke at the window and the widget."""
    now = time.perf_counter()
    seen = LIVE.setdefault("key_at", {})
    if now - seen.get(letter, -1e9) < ESC_SAME_S:
        return False
    seen[letter] = now
    return True


def _viewport_key(letter: str, kind, event) -> bool:
    """t164: a T / R / E / Y / Q / I over the viewer while the tool is on (`points_keys.viewport_key`). True when the
    filter takes it: Houdini's Move / Rotate / Scale tool, its repeat-last-tool or the network editor's jump never
    run, so the grooming tool stays; I isolates the picked locks."""
    QtCore, QtGui, QtWidgets = _qt()
    state = running()
    if state is None:
        return False
    focus = QtWidgets.QApplication.focusWidget()
    if isinstance(focus, (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit)):
        return False
    if not state.scene_viewer.qtScreenGeometry().contains(LIVE.get("test_cursor") or QtGui.QCursor.pos()):
        return False                            # a key over another pane is that pane's (a GUI test sets test_cursor)
    try:
        # shown AND enabled: a parked handle (Section, nothing picked) is shown but disabled, and Houdini's translate
        # tool left the state over it (t164, `enterTranslateToolState` with the handle disabled went to "edit")
        shown = state.handle is not None and bool(state.handle.visible()) and bool(state.handle.isEnabled())
    except hou.Error:
        shown = False
    rec = pk.STATE
    shell_node = getattr(state, "node", None)
    shell_key = pk.shell_viewport_key(letter, shell_node is not None and _cap().on(shell_node))
    if shell_key is not None:
        # the Shell tool's P (part), Enter, Backspace and Del (lead 105, 2026-12-12): Houdini's parameter pane,
        # accept, operator menu and delete would run instead; taken here as the Pen's keys are
        if kind == QtCore.QEvent.ShortcutOverride:
            event.accept()
            return True
        if event.isAutoRepeat() or not _key_once(letter):
            return True
        STATS["viewport_keys"] = (STATS.get("viewport_keys", []) + [(letter, "shell_" + shell_key, rec.tool,
                                                                     rec.step, shown)])[-20:]
        _defer(lambda: _cap().key(state, shell_key))
        return True
    pen = pk.pen_viewport_key(letter, rec.tool, getattr(state, "pen_lock", None) is not None)
    if pen is not None:
        # P3 Pen (lead 105's GUI find, 2026-12-12): O / Enter / Backspace are taken here, before Houdini's hotkeys
        # (Enter = accept, Backspace = the operator menu), as I / T / R / E are
        if kind == QtCore.QEvent.ShortcutOverride:
            event.accept()
            return True
        if event.isAutoRepeat() or not _key_once(letter):
            return True
        STATS["viewport_keys"] = (STATS.get("viewport_keys", []) + [(letter, "pen_" + pen, rec.tool, rec.step,
                                                                     shown)])[-20:]
        _defer(lambda: _sds().pen_key(state, pen))
        return True
    what = pk.viewport_key(letter, rec.tool, rec.step, shown)
    if what is None:
        return False
    if kind == QtCore.QEvent.ShortcutOverride:
        event.accept()                          # its KeyPress comes next, and is taken too
        return True
    if event.isAutoRepeat() or not _key_once(letter):
        return True
    STATS["viewport_keys"] = (STATS.get("viewport_keys", []) + [(letter, what, rec.tool, rec.step, shown)])[-20:]
    if what == pk.VIEWPORT_ISOLATE:
        LIVE["menu_mouse"] = state.last_mouse   # none picked: the lock under the mouse, as the menu's Isolate
        _defer(lambda: state.menu_lock_action("isolate"))
    elif letter in pk.MODE_KEYS and rec.tool == pk.TOOL_POINTS and rec.step == pk.STEP_EDIT:
        # Edit with the handle parked (Section, no handle picked, or the moment before a placement enables it again):
        # the state sets the mode, on its record AND on Houdini's handle, which never got the key (t164 real keys:
        # R after Section left the HUD on Rotate and the handle on Scale). T / R / E leave Section, as its line says.
        picked = bool(state.picks.handle_list())

        state.set_handle_mode(pk.MODE_KEYS[letter])    # at once, the HUD too (t173 b6d: deferred, it lagged a key)
        state.show()
        if not picked:
            _defer(lambda: _say(pk.viewport_key_message(letter, rec.tool, rec.step)))
    else:
        _defer(lambda: _say(pk.viewport_key_message(letter, rec.tool, rec.step)))
    return True


def _key_filter():
    got = LIVE.get("key_filter")
    if got is not None:
        return got
    QtCore, _QtGui, QtWidgets = _qt()

    class _KeyFilter(QtCore.QObject):
        """Esc (`points_keys.FILTER_KEYS`): Edit -> Select -> off, from anywhere in Houdini's window; over the viewer
        T / R / E / Y / Q while no handle is shown and I (`_viewport_key`, t164). Every other key reaches the state
        through onKeyTransitEvent."""

        def eventFilter(self, obj, event):
            try:
                kind = event.type()
                if kind not in (QtCore.QEvent.KeyPress, QtCore.QEvent.ShortcutOverride):
                    return False
                vk = VIEWPORT_QT_KEYS.get(int(event.key()))
                if vk and _on() and not (event.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.AltModifier |
                                                              QtCore.Qt.MetaModifier)) and                         _viewport_key(vk, kind, event):
                    return True             # t164: T / R / E / Y / Q with no handle shown, I: never Houdini's
                letter = MODE_QT_KEYS.get(int(event.key()))
                if letter and kind == QtCore.QEvent.KeyPress and not event.isAutoRepeat() and _on() and \
                        not (event.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.AltModifier |
                                                  QtCore.Qt.ShiftModifier | QtCore.Qt.MetaModifier)):
                    # seen, never taken: Houdini's handle takes T / R / E before the state's transit sees them
                    # (t98 GUI b6d: the HUD stayed on Move), so the mode the HUD names is read here, at once (t173:
                    # deferred, it ran at the next key and the HUD named the key before)
                    _mode_key_seen(letter)
                if event.key() != QtCore.Qt.Key_Escape or not _on():
                    return False
                if _menu_takes_esc():
                    return False            # the right-click menu closes; the tool stays where it is (t97 s-f 6)
                if kind == QtCore.QEvent.KeyPress and not event.isAutoRepeat() and _close_display_options():
                    STATS["display_options_closed"] = STATS.get("display_options_closed", 0) + 1
                    return True             # Display Options open: this Esc closes it, the tool stays (the user)
                if any(w.isVisible() and w.windowTitle().startswith("Display Options")
                       for w in QtWidgets.QApplication.topLevelWidgets()):
                    if kind == QtCore.QEvent.ShortcutOverride:
                        event.accept()      # its KeyPress comes next and closes it
                    return True
                if _esc_elsewhere():
                    STATS["esc_elsewhere"] = STATS.get("esc_elsewhere", 0) + 1
                    return False            # another dialog: Esc is theirs (B7')
                focus = QtWidgets.QApplication.focusWidget()
                if isinstance(focus, (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit)):
                    return False
                if kind == QtCore.QEvent.ShortcutOverride:
                    event.accept()
                if event.isAutoRepeat() or not _esc_once():
                    return True
                STATS["esc"] += 1
                # at once, as onKeyTransitEvent runs it (t173): hdefereval ran it only at the next input event, so
                # an Esc during a drag came after the release had written it, and every Esc acted one press late
                escape()
                return True
            except Exception:
                _note(traceback.format_exc())
                return False

    LIVE["key_filter"] = _KeyFilter()
    return LIVE["key_filter"]


def _watch_keys(on: bool) -> None:
    try:
        _QtCore, _QtGui, QtWidgets = _qt()
        app = QtWidgets.QApplication.instance()
        if app is None:
            return
        if on and not LIVE.get("keys_on"):
            app.installEventFilter(_key_filter())
            LIVE["keys_on"] = True
        elif not on and LIVE.get("keys_on"):
            app.removeEventFilter(_key_filter())
            LIVE["keys_on"] = False
    except Exception:
        _note(traceback.format_exc())


def _scene_cleared(event_type) -> None:
    """File > New / Open: the tool ends before the node goes."""
    try:
        if event_type in (hou.hipFileEventType.BeforeClear, hou.hipFileEventType.BeforeLoad) and \
                pk.STATE.tool in (pk.TOOL_POINTS, pk.TOOL_DRAW):
            _end("the scene was cleared", leave_viewer=False)
    except Exception:
        _note(traceback.format_exc())


def _watch_scene() -> None:
    if not LIVE.get("scene_cb"):
        hou.hipFile.addEventCallback(_scene_cleared)
        LIVE["scene_cb"] = True


class _Nothing:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _geo_drawable(viewer, kind, name, **params):
    params.setdefault("fade_factor", 1.0)        # drawn over the hair, wherever it lies in depth
    d = hou.GeometryDrawable(viewer, kind, STATE.replace(":", "_") + "_" + name, params=params)
    d.show(True)
    return d


def _vec4(rgb, alpha: float = 1.0):
    return hou.Vector4(rgb[0], rgb[1], rgb[2], alpha)


# ---------------------------------------------------------------------------
# the state
# ---------------------------------------------------------------------------

class PointsTool(object):
    def __init__(self, state_name, scene_viewer):
        self.state_name = state_name
        self.scene_viewer = scene_viewer
        self.node = None
        self.passive = False
        self.d_carry_hair = None    # t232: the dragged locks' own hair (a SimpleDrawable, made at a drag's first tick)
        self.carry_hides: set = set()       # the locks the node leaves out for it
        self.as_hair: set = set()           # the shown picked locks whose own hair is on screen (`load`)
        self.releasing = None       # the gesture being written
        self.prompt = None          # t172: the prompt this state put on the status line (None: none)
        self.bar_put: dict = {}     # t172c: toolbar parm -> the text last written with _setCurrentStateParm
        self.picks = pk.Picks()
        self.locks: dict = {}       # edited lock id -> {"world", "frame", "origin", "axes", "measured", "count", ...}
        self.order: list = []       # edited ids with handles, in pick order
        self.spines: dict = {}      # shown lock id -> {"P", "tangent", "axis"} (node space)
        self.shown: set = set()
        self.names: dict = {}
        self.cur = None             # our gesture while the button is down
        self.hdrag = None           # Houdini's xform handle drag
        self.preview: dict = {}     # lock id -> (K, 3) handles shown while a gesture runs
        self.tilt_preview = 0.0     # radians added to the picked handles' rings while the ring is dragged
        self.tilt_signs = {}        # v0.3 note 8: per picked handle, the sign a Section drag's tilt takes (the view)
        self.hover = None           # ("lock", id) / ("handle", (id, k)) / ("ring", (id, k)) / ("other", id)
        self.writing = False
        self.stale = False
        self.picks_stale = False
        self.view_due = False       # t173 f1: a press refreshed without the view; the click or the release writes it
        self.parms = None
        self.show_queued = False
        self.place_queued = False
        self.callbacks = False
        self.handle = None
        self.drawables: list = []
        self.draw_ring = None
        self.unit = 1.0
        self.xf = None
        self.XF = None
        self.XFi = None
        self.with_xf = True
        self.pivot_world = None
        self.ring_key = None
        self.tip_timer = None
        self.tip = None
        self.last_mouse = None
        self.box = None
        self.smesh = None           # B7': the shown locks' drawn shapes on screen (points_view.ScreenMesh)
        self.pivot_rotate = (0.0, 0.0, 0.0)
        self.section_preview = None  # B7': (which, factor) while a grip is dragged
        self.hl_cache: dict = {}    # B7': lock id -> its highlight geometry
        self._hud_sent = None       # note 26: the HUD template this state last put up (None: not known)
        self.guide_shapes: dict = {}   # t164: (lock, k) -> (made mesh key, its section shape) for the guide
        self.guide_key = None
        self.guides_kept: tuple = (None, {})    # t226: `_section_guides` (its key, its answer)
        self.vp_size = None         # t226: the viewport's (w, h) at the last `_matrix`

    # ---- entering and leaving ----
    def onEnter(self, kwargs):
        self.parms = kwargs.get("state_parms")
        try:
            self._enter_node(kwargs.get("node"))
        except Exception:
            _note(traceback.format_exc())
            raise

    def onGenerate(self, kwargs):
        """Not expected for a node state; kept so a call by name with request_new_on_generate=False still runs on
        the record's node."""
        self.parms = kwargs.get("state_parms")
        try:
            self._enter_node(_node())
        except Exception:
            _note(traceback.format_exc())
            raise

    def _enter_node(self, node) -> None:
        LIVE["state"] = self
        STATS["enters"] += 1
        # t250 GUI: Houdini gives every enter a new toolbar at its defaults; what was written before is not on it, so
        # nothing counts as written (a Smooth lock's Curve read "Through points" after Edit points was entered again)
        self.bar_put = {}
        self.bar_visible = {}
        if node is None:
            return
        rec = pk.STATE
        if rec.tool == pk.TOOL_PAINT:
            # the node was selected again while Paint is on: Houdini enters the node's state, Paint takes it back
            self.passive = True
            STATS["passive"] += 1
            return
        if rec.tool not in (pk.TOOL_POINTS, pk.TOOL_DRAW) or rec.node != node.path():
            # Houdini entered the node's state by itself (Enter over the viewport, the Handles tool): Edit points
            _end_paint_first()
            picks = _ga().picks(node)
            pk.update(tool=pk.TOOL_POINTS, node=node.path(), lock_ids=picks.locks, held="", message="",
                      step=pk.STEP_EDIT if picks.locks else pk.STEP_SELECT)
            if LIVE.get("prev") in (None, STATE):
                LIVE["prev"] = "select"
        self._open(node)

    def _open(self, node) -> None:
        t0 = time.perf_counter()
        np = _np()
        self.node = node
        self.unit = max(float(node.evalParm("unit_cm")), 1e-9)
        parent = node.parent()
        self.xf = parent.worldTransform() if hasattr(parent, "worldTransform") else hou.hmath.identityTransform()
        self.XF = np.array(self.xf.asTupleOfTuples(), dtype=float)
        self.XFi = np.linalg.inv(self.XF)
        self.scalp = node.node("IN_SCALP").geometry().freeze()
        v = self.scene_viewer
        G = hou.drawableGeometryType
        dot = hou.drawableGeometryPointStyle.SmoothCircle
        r = pk.handle_draw_radius()
        # B7' (the user): hover and picks light the lock's whole drawn shape faintly, not only its guide
        self.d_hl_pick = _geo_drawable(v, G.Face, "hl_pick", color1=_vec4(YELLOW, HL_PICK_ALPHA), use_cd=False)
        self.d_hl_hover = _geo_drawable(v, G.Face, "hl_hover", color1=_vec4(WHITE, HL_HOVER_ALPHA), use_cd=False)
        self.d_under = _geo_drawable(v, G.Line, "under", color1=_vec4(DARK, 0.85), line_width=5.0, use_cd=False)
        self.d_spine = _geo_drawable(v, G.Line, "spine", color1=_vec4(WHITE), line_width=2.5, use_cd=False)
        self.d_hover = _geo_drawable(v, G.Line, "hover", color1=_vec4(WHITE), line_width=3.0, use_cd=False)
        self.d_rings = _geo_drawable(v, G.Line, "rings", line_width=2.0)
        # B7': width (square) and depth (round) grips, at the ends of the section guide's axes (t226)
        square = getattr(hou.drawableGeometryPointStyle, "SmoothSquare", dot)
        self.d_grip_w = _geo_drawable(v, G.Point, "grips_width", style=square, radius=GRIP_RADIUS, use_cd=True)
        self.d_grip_t = _geo_drawable(v, G.Point, "grips_thick", style=dot, radius=GRIP_RADIUS, use_cd=True)
        self.d_ring = _geo_drawable(v, G.Point, "disc_ring", style=dot, radius=r)
        self.d_fill = _geo_drawable(v, G.Point, "disc_fill", style=dot, radius=r * (config.HANDLE_PX - 5.0) /
                                    config.HANDLE_PX, color1=_vec4(DARK, DISC_ALPHA), use_cd=False)
        self.d_core = _geo_drawable(v, G.Point, "disc_core", style=dot,
                                    radius=config.HANDLE_CORE_PX * config.HANDLE_DRAW_RATIO)
        self.d_box = _geo_drawable(v, G.Line, "box", color1=_vec4(WHITE), line_width=1.5, use_cd=False)
        # t164: the true-size section guide at each picked handle (the made mesh's cut there)
        self.d_guide = _geo_drawable(v, G.Line, "section_guide", line_width=2.0)
        # t160: the dragged locks, light (a few dozen strands and the outline carried onto the new spine)
        self.d_carry_faces = _geo_drawable(v, G.Face, "carry_faces", color1=_vec4(YELLOW, CARRY_FACE_ALPHA),
                                           use_cd=False)
        self.d_carry_lines = _geo_drawable(v, G.Line, "carry_lines", color1=_vec4(YELLOW, 0.9), line_width=1.0,
                                           use_cd=False)
        self.drawables = [self.d_hl_pick, self.d_hl_hover, self.d_carry_faces, self.d_carry_lines, self.d_under,
                          self.d_spine, self.d_hover, self.d_rings, self.d_grip_w, self.d_grip_t, self.d_ring,
                          self.d_fill, self.d_core, self.d_box, self.d_guide]
        for d in self.drawables:
            if d is not self.d_box:
                d.setTransform(self.xf)
        ring = hou.Geometry()
        pts = ring.createPoints([(float(np.cos(a)), float(np.sin(a)), 0.0) for a in np.linspace(0, 2 * np.pi, 49)[:-1]])
        poly = ring.createPolygon(is_closed=True)
        for p in pts:
            poly.addVertex(p)
        self.draw_ring = _geo_drawable(v, G.Line, "draw_ring", color1=_vec4(WHITE), line_width=2.0, use_cd=False)
        self.draw_ring.setGeometry(ring)
        self.draw_ring.show(False)
        self.drawables.append(self.draw_ring)
        try:
            self.handle = hou.Handle(v, HANDLE)
            with hou.undos.disabler():
                self.handle.show(False)
        except hou.Error:
            self.handle = None
            _note(traceback.format_exc())
        node.addEventCallback((hou.nodeEventType.ParmTupleChanged,), self._parm_changed)
        node.addEventCallback((hou.nodeEventType.BeingDeleted,), self._deleted)
        self.callbacks = True
        try:
            QtCore, _QtGui, _QtWidgets = _qt()
            self.tip_timer = QtCore.QTimer()
            self.tip_timer.setSingleShot(True)
            self.tip_timer.timeout.connect(self._show_tip)
        except Exception:
            self.tip_timer = None
        _watch_keys(True)
        _watch_scene()
        self.picks = _ga().picks(node)
        self.load()
        self._check_projection()
        if pk.STATE.tool == pk.TOOL_POINTS:
            self._apply_view()
        self._hud_sent = None               # another state (Paint) may have put its own rows up (note 26)
        self._hud_template()
        self.show()
        self._place_handle_soon()
        STATS["enter_s"] = time.perf_counter() - t0

    def onExit(self, kwargs):
        STATS["exits"] += 1
        self._close()
        if LIVE.get("state") is self:
            LIVE.pop("state", None)
        # the record's tool, not `_on()`: a node deleted is gone by the time Houdini exits its state, `_close` has
        # taken the BeingDeleted callback off, and the record stayed on Edit points (t96 k1e); `_came_back` ends it
        if not self.passive and pk.STATE.tool in (pk.TOOL_POINTS, pk.TOOL_DRAW) and not LIVE.get("leaving"):
            _defer(_came_back)

    def _close(self) -> None:
        self.cur = None
        self.hdrag = None
        self.releasing = None
        self._carry_clear(None)
        self.pen_lock = None        # P3 Pen: a lock in progress is dropped with the state (nothing was written)
        if self.node is not None and self.callbacks:
            for kind, fn in (((hou.nodeEventType.ParmTupleChanged,), self._parm_changed),
                             ((hou.nodeEventType.BeingDeleted,), self._deleted)):
                try:
                    self.node.removeEventCallback(kind, fn)
                except Exception:
                    pass
            self.callbacks = False
        for d in self.drawables:
            try:
                d.show(False)
            except hou.Error:
                pass
        self._xray_off()
        if self.handle is not None:
            try:
                with hou.undos.disabler():
                    self.handle.show(False)
            except hou.Error:
                pass
        self._hide_tip()
        if self.prompt:
            try:
                self.scene_viewer.clearPromptMessage()
            except hou.Error:
                pass
        self.prompt = None
        if not _on():
            _watch_keys(False)

    def onInterrupt(self, kwargs):
        self._set_hover(None)
        if self.draw_ring is not None:
            self.draw_ring.show(False)

    def _deleted(self, node=None, event_type=None, **kwargs):
        self.callbacks = False      # the node's callbacks go with it
        self.node = None
        _defer(lambda: _end("the node was deleted"))

    # ---- the data ----
    def _parm_changed(self, node=None, event_type=None, parm_tuple=None, **kwargs):
        if self.writing or parm_tuple is None:
            return
        name = parm_tuple.name()
        if name == config.PICKS_PARM:
            self.picks_stale = True
            _defer(self.refresh)
        elif name in (config.DATA_PARM, config.MEASURED_PARM, "regions", "isolate_ids"):
            self.stale = True
            _defer(self.refresh)
        elif name == config.EDIT_XRAY_PARM:
            _defer(self.redraw)                 # the panel's X-ray of the edited locks
        elif name in (_ga().PARM_DISPLAY, "shot_deform"):
            _defer(self._display_changed)

    def refresh(self, view: bool = True) -> None:
        """What the node holds now (an undo or redo of an edit or a pick, the panel), never during a gesture. A press
        passes `view` False (`view_due`): its click may pick again at once, and focus written here first, then by the
        click, flickered (t173 f1: the refresh deferred after an undo had not run yet, focus 31 then 32 6 ms apart)."""
        if self.node is None or self.cur is not None or self.hdrag is not None:
            return
        if not (self.stale or self.picks_stale):
            return
        try:
            was = self.picks
            if self.picks_stale:
                self.picks_stale = False
                self.picks = _ga().picks(self.node)
            if self.stale:
                self.stale = False
                if self.node.isDisplayFlagSet():
                    self.node.cook()
            self.load()
            if pk.STATE.tool == pk.TOOL_POINTS:
                if pk.STATE.step == pk.STEP_EDIT and not self.order:
                    pk.update(step=pk.STEP_SELECT)          # an undo took the last edited lock away
                    self._hud_template()
                pk.update(lock_ids=self.picks.locks)
                if view:
                    self._apply_view()
                else:
                    self.view_due = True
            STATS["refresh"] = {"picks_before": repr(was), "picks": repr(self.picks)}
            self.show()
            self._place_handle_soon()
        except Exception:
            _note(traceback.format_exc())

    def pickable(self) -> set:
        """Locks the viewport shows (isolated ones, else every shown lock): only they get handles, a click or a box."""
        ga = _ga()
        iso = set(ga.isolate_ids(self.node))
        data = ga.view_data(self.node)      # t199 OL3: read only (here, `_hud_locks`, `_tip_text`), no copy
        self.names = {lk.id: lk.name for lk in data.locks}
        self.data = data
        # t145 (the Goat's items 8 / 10): a lock left out of the hair grows nothing to see, so a click, a box or
        # Ctrl + A never takes it (Ctrl + A then Del deleted 8 excluded drawn locks unseen); one the panel picked by
        # name (Edit points on it) keeps its handles
        picked = set(getattr(getattr(self, "picks", None), "locks", None) or ())
        if iso:
            return {lk.id for lk in data.locks if lk.id in iso and (not lk.excluded or lk.id in picked)}
        return {lk.id for lk in data.locks if lk.shown(data.group(lk.group)) and (not lk.excluded or lk.id in picked)}

    def load(self) -> None:
        """The shown locks' spines (hover, click, box) and, in Edit, the edited locks' handles."""
        np = _np()
        ga = _ga()
        t0 = time.perf_counter()
        self.locks, self.order, self.preview = {}, [], {}
        self.shown = self.pickable()
        spines = ga.lock_spines(self.node, sorted(self.shown))
        self.spines = {i: r["spine"] for i, r in spines.items()}
        try:
            self.smesh = pv.ScreenMesh(*ga.lock_shapes(self.node, sorted(self.shown)))
        except Exception:
            self.smesh = None                   # picks by the guide then, as before B7'
            _note(traceback.format_exc())
        self.hl_cache = {}
        self.as_hair = self._shown_as_hair()
        STATS["shapes"] = {"triangles": len(self.smesh) if self.smesh is not None else None}
        why = ""
        rec = pk.STATE
        if rec.tool == pk.TOOL_POINTS and rec.step == pk.STEP_EDIT and self.picks.locks:
            want = [i for i in self.picks.locks if i in self.shown]
            hidden = [i for i in self.picks.locks if i not in self.shown]
            for lid, h in ga.lock_handles(self.node, want).items():
                self.locks[lid] = {"world": np.asarray(h["points"], dtype=float),
                                   "frame": np.asarray(h["frame"], dtype=float),
                                   "origin": np.asarray(h["origin"], dtype=float),
                                   "axes": np.asarray(h["axes"], dtype=float),
                                   "measured": np.asarray(h["measured"], dtype=float), "count": h["count"],
                                   "count_set": h["count_set"], "edited": h["edited"], "drawn": h["drawn"],
                                   "root_moved": h["root_moved"], "length_cm": h["length_cm"],
                                   "tilt": list(h.get("tilt") or []), "width": list(h.get("width") or []),
                                   "thick": list(h.get("thick") or []), "name": self.names.get(lid, str(lid)),
                                   "shares": list(h.get("shares") or []) if h.get("uneven") else [], "tip": h.get("tip"), "depth_min": float(h.get("depth_min") or 0.0),
                                   # t250: a drawn lock's curve kind and, Bezier, its arms (offsets, node space)
                                   "kind": h.get("kind") or "through",
                                   "arms": np.asarray(h.get("arms") or [], dtype=float).reshape(-1, 6)}
            self.order = [i for i in want if i in self.locks]
            counts = {i: self.locks[i]["count"] for i in self.order}
            fitted = self.picks.fit({i: counts.get(i, 0) for i in self.picks.locks})
            if fitted != self.picks:
                self.picks = fitted           # handles past a lock's count (a count change, an undo): left out
            if hidden:
                why = "no handles for " + ", ".join(self.names.get(i, str(i)) for i in hidden) + \
                      " (hidden or not isolated)"
        STATS["load_s"] = time.perf_counter() - t0
        STATS["load"] = {"tool": rec.tool, "step": rec.step, "picks": repr(self.picks), "shown": len(self.shown),
                         "order": list(self.order), "spines": len(self.spines), "why": why}
        if why:
            _say("MONO Grooming: " + why)
        self.redraw()

    def counts(self) -> dict:
        return {i: self.locks[i]["count"] for i in self.order}

    def worlds(self) -> dict:
        return {i: self.preview.get(i, self.locks[i]["world"]) for i in self.order}

    # ---- screen ----
    def _matrix(self):
        """(node space -> viewport px, viewport (w, h))."""
        vp = self.scene_viewer.curViewport()
        M = pv.view_matrix(vp.cameraToModelTransform().inverted().asTupleOfTuples(),
                           vp.ndcToCameraTransform().asTupleOfTuples(), vp.viewportToNDCTransform().asTupleOfTuples())
        _x, _y, w, h = vp.size()
        self.vp_size = (w, h)
        return (self.XF @ M if self.with_xf else M), (w, h)

    def _check_projection(self) -> None:
        """The numpy projection against `mapToScreen` on one spine point: with the node's world transform (the
        model space is the scene's world) or without it; the closer one is used (STATS["projection_px"])."""
        np = _np()
        try:
            P = next((r["P"] for r in self.spines.values() if len(r["P"])), None)
            if P is None:
                return
            p = P[len(P) // 2]
            vp = self.scene_viewer.curViewport()
            ref = np.array(tuple(vp.mapToScreen(hou.Vector3(*map(float, p)) * self.xf))[:2])
            errs = {}
            for flag in (True, False):
                self.with_xf = flag
                s, _w, _z = pv.project([p], self._matrix()[0])
                errs[flag] = float(np.abs(s[0] - ref).max())
            self.with_xf = errs[True] <= errs[False]
            STATS["projection_px"] = {"with_xf": errs[True], "without": errs[False], "used": self.with_xf}
        except Exception:
            self.with_xf = True
            _note(traceback.format_exc())

    def _lock_at(self, M, size, mouse, click: bool = False):
        """B7': the lock under the mouse where it is DRAWN (its carried mesh, a drawn lock's ribbon), the one in front
        unless Pick through is on; the guide within HAIR_PICK_PX only when there are no shapes."""
        if self.smesh is not None and len(self.smesh):
            # Pick through: a click again at this spot, nothing changed since, walks to the lock behind (t173 f1)
            after = pk.click_walk(LIVE.get("last_click"), mouse, pk.STATE.step, self.picks) if click else None
            got = self.smesh.pick(M, mouse, through=bool(pk.STATE.through), tol=pv.PICK_TOL_PX * _ui_scale(),
                                  size=size, after=after)
            if click:
                LIVE["last_click"] = pk.click_record(mouse, got, pk.STATE.step)    # picks: `_click` adds them
            return got
        spines = {i: r["P"] for i, r in self.spines.items()}
        lid, _d = pv.nearest_spine(spines, M, mouse, pk.HAIR_PICK_PX * _ui_scale(), size)
        return lid

    def _disc_hit(self, M, mouse):
        if not self.order:
            return None
        keys = [(i, k) for i in self.order for k in range(len(self.worlds()[i]))]
        P = _np().concatenate([self.worlds()[i] for i in self.order])
        s, w, _z = pv.project(P, M)
        j = pv.nearest_disc(s, pv.in_front(w), mouse, pk.handle_pick_px(_ui_scale()))
        return keys[j] if j is not None else None

    def _ring_geometry(self, M):
        """{(lock, k): (ring points node space (n, 3), tick (2, 3))} for the picked handles of the edited locks, at
        a screen radius of RING_PX x the disc."""
        np = _np()
        out = {}
        pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
        if not pairs:
            return out
        W = self.worlds()
        centres = np.array([W[i][k] for i, k in pairs])
        px = pv.pixel_size(centres, M)
        radius_px = RING_PX * config.HANDLE_PX * _ui_scale() / 2.0
        for (i, k), c, size in zip(pairs, centres, px):
            t, a = self._frame_at(i, k)
            tilt = self._tilt(i, k) + self.tilt_preview * self.tilt_signs.get((i, k), 1.0)
            r = float(size) * radius_px
            out[(i, k)] = (pv.ring_points(c, t, a, r, tilt), pv.tick_points(c, t, a, r, tilt))
        return out

    def _tips_only(self, pairs) -> bool:
        """t225: every picked handle sets a tip (the last one of a measured lock): Width and Depth are its share."""
        pairs = list(pairs)
        return bool(pairs) and all(self.locks[i].get("tip") and k == self.locks[i]["count"] - 1 for i, k in pairs)

    def _tip_now(self, which: str, factor: float, pairs=None) -> float | None:
        """The first picked tip's share after a drag by `factor`; None unless only tips are picked."""
        if pairs is None:
            pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
        return pk.tip_after(self.locks[pairs[0][0]]["tip"][which], factor) if self._tips_only(pairs) else None

    def _live_shape(self, i: int, k: int, shape: dict) -> dict:
        """The section shown at a picked handle while a width / depth drag runs: as the release will write it
        (`_write_section`): a multiplier, a tip's new share, or nothing for a tip picked with other handles."""
        if self.section_preview is None:
            return shape
        which, f = self.section_preview
        key = "width" if which == "width" else "depth"
        pairs = [(j, m) for j, m in self.picks.handle_list() if j in self.locks]
        if not self._tips_only([(i, k)]):
            size = shape[key] * f
        elif self._tips_only(pairs):
            share = self.locks[i]["tip"][which]
            size = pv.tip_size(shape[key], share, pk.tip_after(share, f), shape["body"][key])
        else:
            return shape
        out = {**shape, key: size}
        if k > 0:                           # Minimum depth as the network keeps it: none on the root's own section (t227)
            out["depth"] = max(out["depth"], self.locks[i].get("depth_min", 0.0) * out["width"])
        return out

    def _write_section(self, by: dict, which: str, mul: bool = False) -> dict:
        """{lock: {handle: multiplier}} written: with only tips in it their share (a drag adds, the field sets), else
        the multipliers with the tips left out."""
        pairs = [(i, k) for i, ks in by.items() for k in ks]
        if self._tips_only(pairs):
            if mul:
                return _ga().set_tip(self.node, {i: config.TIP_PER_X2 * math.log2(max(f, 1e-6))
                                                 for i, ks in by.items() for f in ks.values()}, which, add=True)
            return _ga().set_tip(self.node, {i: f for i, ks in by.items() for f in ks.values()}, which)
        body = {i: {k: f for k, f in ks.items() if not self._tips_only([(i, k)])} for i, ks in by.items()}
        return _ga().set_section(self.node, {i: ks for i, ks in body.items() if ks}, which, mul=mul)

    def _grips(self, M) -> dict:
        """{(lock, k, which, sign): node-space point} of the width / depth grips of the picked handles, at the ends of
        their section guide's axes (t226), so they follow its size, angle and place live (`points_view.grip_places`:
        never nearer the handle than GRIP_OUT rings, never past the viewport's edge)."""
        out = {}
        pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
        if not pairs:
            return out
        W = self.worlds()
        px = pv.pixel_size(_np().array([W[i][k] for i, k in pairs]), M)
        least_px = GRIP_OUT * RING_PX * config.HANDLE_PX * _ui_scale() / 2.0
        guides = self._section_guides(pairs)
        for (i, k), size in zip(pairs, px):
            g = guides.get((i, k))
            if g is None:                   # no made mesh to read: round the handle, on its tilted axes
                none = {"angle": 0.0, "width": 0.0, "depth": 0.0, "offset": (0.0, 0.0)}
                g = pv.section_guide(W[i][k], *self._frame_at(i, k), none, self._tilt(i, k))
            for (which, sign), p in pv.grip_places(W[i][k], g["centre"], g["axes"], g["half"], float(size) * least_px, M,
                                                   self.vp_size, GRIP_EDGE_PX * _ui_scale()).items():
                out[(i, k, which, sign)] = p
        return out

    def _section_centre(self, i: int, k: int):
        """The middle of the section guide at a handle (the handle itself without one): a grip drag is measured from it."""
        g = self._section_guides([(i, k)]).get((i, k))
        return self.worlds()[i][k] if g is None else g["centre"]

    def _grip_hit(self, M, mouse):
        np = _np()
        grips = self._visible_grips(M)
        if not grips:
            return None
        keys = list(grips)
        s, w, _z = pv.project(np.array([grips[g] for g in keys]), M)
        j = pv.nearest_disc(s, pv.in_front(w), mouse, GRIP_HIT_PX * _ui_scale())
        return keys[j] if j is not None else None

    def _visible_grips(self, M) -> dict:
        """The grips that stand clear of their handle's disc on screen, and of their section's centre (a drag is measured
        from it): an axis seen end on puts its grips on the disc (t100 GUI: a lock seen face on, its thickness grips lay
        over the disc and took its clicks)."""
        np = _np()
        grips = self._grips(M)
        if not grips:
            return grips
        keys = list(grips)
        s, w, _z = pv.project(np.array([grips[g] for g in keys]), M)
        W = self.worlds()
        guides = self._section_guides([(i, k) for i, k in self.picks.handle_list() if i in self.locks])
        mid = {pr: guides[pr]["centre"] if pr in guides else W[pr[0]][pr[1]] for pr in {g[:2] for g in keys}}
        c, _w, _z = pv.project(np.array([W[g[0]][g[1]] for g in keys]), M)
        m, _w, _z = pv.project(np.array([mid[g[:2]] for g in keys]), M)
        clear = config.HANDLE_PX * _ui_scale() * 0.75
        far = np.minimum(np.hypot(*(s - c).T), np.hypot(*(s - m).T))
        return {g: grips[g] for g, d, ok in zip(keys, far, w) if ok > 0 and d > clear}

    def _frame_at(self, lid, k):
        """(tangent, width axis) of the lock's spine at its handle k (the spine point nearest the handle)."""
        np = _np()
        sp = self.spines.get(lid)
        if sp is None or len(sp["P"]) < 2:
            W = self.worlds()[lid]
            t = W[min(k + 1, len(W) - 1)] - W[max(k - 1, 0)]
            return t, np.array([1.0, 0.0, 0.0])
        j = self._station(lid, k)
        return sp["tangent"][j], sp["axis"][j]

    def _station(self, lid, k) -> int:
        """The spine point nearest the lock's handle k."""
        np = _np()
        return int(np.argmin(np.linalg.norm(self.spines[lid]["P"] - self.worlds()[lid][k], axis=1)))

    def _tilt(self, lid, k) -> float:
        got = self.locks.get(lid, {}).get("tilt") or []
        return float(got[k]) if k < len(got) else 0.0

    def _ring_hit(self, M, mouse):
        best, got = RING_HIT_PX * _ui_scale(), None
        for key, (ring, _tick) in self._ring_geometry(M).items():
            s, w, _z = pv.project(ring, M)
            d = pv.ring_distance(s, pv.in_front(w), mouse)
            if d < best:
                best, got = d, key
        return got

    def _edit_hit(self, M, mouse):
        """("ring", key) / ("handle", key) / None under the mouse in Edit. A ring seen at a slant is an ellipse whose
        near side crosses its own disc (t94 run1: 14.5 px from the centre, inside the 15 px disc): there the ring wins
        outside the disc's core, so the core still drags the handle."""
        np = _np()
        if not self._section_mode():
            # v0.3 B3: in T / R / E the rings and grips are hidden: only the discs and Houdini's handle take a press
            hit = self._disc_hit(M, mouse)
            return ("handle", hit) if hit is not None else None
        centre = self._gizmo_centre(M)
        if pv.near_centre(mouse, centre, GIZMO_CENTRE_PX * _ui_scale()):
            ring = None                     # Houdini's handle wins at its centre (t97 should-fix 4)
        else:
            grip = self._grip_hit(M, mouse)
            if grip is not None:
                return ("grip", grip)       # B7': a grip on the ring wins over the ring itself
            ring = self._ring_hit(M, mouse)
        if ring is not None:
            s, _w, _z = pv.project([self.worlds()[ring[0]][ring[1]]], M)
            if float(np.hypot(*(s[0] - np.asarray(mouse)))) > config.HANDLE_CORE_PX * _ui_scale() / 2.0 + 1.0:
                return ("ring", ring)
        hit = self._disc_hit(M, mouse)
        if hit is not None:
            return ("handle", hit)
        return ("ring", ring) if ring is not None else None

    @staticmethod
    def _section_mode() -> bool:
        """v0.3 B3 (the user's pick A, 2026-12-04): Edit points' fourth handle mode, U."""
        return pk.STATE.mode == pk.SECTION_MODE

    def _mode_changed(self) -> None:
        """The handle mode changed (U, T / R / E, the menu, the panel's Section cell): the HUD's rows, Houdini's handle
        (hidden in Section), the rings and grips (shown only in Section) again."""
        self._hud_template()
        self.ring_key = None
        self._hide_tip()
        self.redraw()
        self._place_handle_soon()
        self.queue_show()

    def _gizmo_centre(self, M):
        """Houdini's handle's centre on screen (px), None while it is not on the picks."""
        if self.pivot_world is None or pk.STATE.step != pk.STEP_EDIT or self.handle is None or self._section_mode():
            return None
        np = _np()
        p = (np.append(self.pivot_world, 1.0) @ self.XFi)[:3]
        s, w, _z = pv.project([p], M)
        return tuple(map(float, s[0])) if w[0] > 0 else None

    def _gizmo_near(self, M, mouse) -> bool:
        if self.pivot_world is None or pk.STATE.step != pk.STEP_EDIT or self._section_mode():
            return False
        np = _np()
        p = (np.append(self.pivot_world, 1.0) @ self.XFi)[:3]
        s, w, _z = pv.project([p], M)
        return bool(w[0] > 0 and np.hypot(*(s[0] - np.asarray(mouse))) < GIZMO_PX * _ui_scale())

    # ---- drawing ----
    def _preview_spine(self, lk, world):
        """The spine these handles give (the network's rule: each handle's move along the measured spine,
        Catmull-Rom; a drawn lock: the curve through its handles)."""
        from tools.fx.grooming import logic
        np = _np()
        if lk["drawn"]:
            from tools.fx.grooming import lock_curve
            arms = self._arms_of(lk)
            return lock_curve.spine(world, 49, lk.get("kind") or lock_curve.THROUGH,
                                    arms if arms is not None and len(arms) == len(world) else None)
        M = lk["measured"]
        S = logic.arc_lengths(M)
        K = len(world)
        if K < 2 or S[-1] <= 0:
            return M
        knots = lk.get("shares") or None                     # note 28: uneven handles at their own shares
        at = logic.at_lengths(M, S[-1] * logic.lock_shares(knots, K))
        return M + logic.catmull_rom_at(world - at, S / S[-1], knots)

    def _arms_of(self, lk):
        """t250: a Bezier drawn lock's arms ((K, 6) offsets), the dragged ones while an arm drag runs; else None."""
        if lk.get("kind") != "bezier" or not len(lk.get("arms", ())):
            return None
        got = getattr(self, "arm_preview", None) or {}
        lid = next((i for i, v in self.locks.items() if v is lk), None)
        return got.get(lid, lk["arms"])

    def _arm_tips(self) -> dict:
        """t250: {(lock, k, side): (handle, tip)} node space, side 0 the in arm, 1 the out arm, for the edited Bezier
        locks (an arm of length 0, a corner, has no tip to grab)."""
        np = _np()
        out = {}
        W = self.worlds()
        for i in self.order:
            A = self._arms_of(self.locks[i])
            if A is None or len(A) != len(W[i]):
                continue
            for k, w in enumerate(W[i]):
                for side in (0, 1):
                    a = np.asarray(A[k][3 * side:3 * side + 3], dtype=float)
                    if float(np.linalg.norm(a)) > 1e-9:
                        out[(i, k, side)] = (np.asarray(w, float), np.asarray(w, float) + a)
        return out

    def _arm_hit(self, M, mouse):
        """t250: the arm tip under the mouse ((lock, k, side)), or None."""
        tips = self._arm_tips()
        if not tips:
            return None
        keys = list(tips)
        s, w, _z = pv.project(_np().array([tips[k][1] for k in keys]), M)
        j = pv.nearest_disc(s, pv.in_front(w), mouse, pk.handle_pick_px(_ui_scale()))
        return keys[j] if j is not None else None

    def _arm_drag(self, c, o, d) -> None:
        """t250: the dragged arm's tip on the view plane through it; the opposite arm keeps its length and turns to
        stay in line (a smooth point), unless Alt (a broken corner) or it is a corner (length 0)."""
        from tools.fx.grooming import shell_draw as sd
        np = _np()
        lid, k, side = c["hit"]
        lk = self.locks[lid]
        h = np.asarray(self.worlds()[lid][k], float)
        q = sd.past_step(c["tip0"], o, d)
        if q is None:
            return
        A = np.array(lk["arms"], dtype=float)
        new = np.asarray(q, float) - h
        A[k][3 * side:3 * side + 3] = new
        other = A[k][3 * (1 - side):3 * (1 - side) + 3]
        n_other, n_new = float(np.linalg.norm(other)), float(np.linalg.norm(new))
        if not c.get("alt") and n_other > 1e-9 and n_new > 1e-9:
            A[k][3 * (1 - side):3 * (1 - side) + 3] = -new / n_new * n_other
        self.arm_preview = {lid: A}
        self.redraw()
        self._redraw_viewport()

    def _arm_release(self, c) -> None:
        """t250: the dragged arms written, one undo step (`set_points` with `arms`)."""
        got = getattr(self, "arm_preview", None) or {}
        self.arm_preview = {}
        if not got:
            return
        lid = c["hit"][0]
        world = {lid: _np().asarray(self.locks[lid]["world"]).tolist()}
        arms = {lid: _np().asarray(got[lid]).tolist()}
        c["result"] = self._write("move", lambda: _ga().set_points(self.node, world, arms=arms), c)

    @staticmethod
    def _lines(polylines, closed: bool = False, colours=None):
        g = hou.Geometry()
        if colours is not None:
            g.addAttrib(hou.attribType.Point, "Cd", (1.0, 1.0, 1.0))
        for n, line in enumerate(polylines):
            if line is None or len(line) < 2:
                continue
            poly = g.createPolygon(is_closed=closed)
            pts = g.createPoints([hou.Vector3(*map(float, p)) for p in line])
            for p in pts:
                if colours is not None:
                    p.setAttribValue("Cd", colours[n])
                poly.addVertex(p)
        return g

    def redraw(self, stroke=None) -> None:
        """Spines, discs and the hover outline (rings are placed in onDraw: their size follows the zoom)."""
        if not self.drawables or self.node is None:
            return
        if not any(isinstance(c, dict) and c.get("carry") is not None for c in (self.cur, self.hdrag, self.releasing)):
            self._carry_clear(None)             # t160: no drag holds the light preview (released, cancelled)
        rec = pk.STATE
        editing = rec.tool == pk.TOOL_POINTS and rec.step == pk.STEP_EDIT
        W = self.worlds()
        lines = [self._preview_spine(self.locks[i], W[i]) for i in self.order] if editing else []
        tips = self._arm_tips() if editing else {}
        lines += [[h, t] for h, t in tips.values()]     # t250: a Bezier lock's arms, handle to tip
        if stroke is not None and len(stroke) > 1:
            lines.append(stroke)
        g = self._lines(lines)
        self.d_under.setGeometry(g)
        self.d_spine.setGeometry(g)
        picked = set(self.picks.handle_list())
        hover = self.hover[1] if self.hover and self.hover[0] == "handle" else None
        d = hou.Geometry()
        d.addAttrib(hou.attribType.Point, "Cd", (1.0, 1.0, 1.0))
        c = hou.Geometry()
        c.addAttrib(hou.attribType.Point, "Cd", (1.0, 1.0, 1.0))
        if editing:
            for i in self.order:
                for k, w in enumerate(W[i]):
                    key = (i, k)
                    ring = WHITE if key == hover else (YELLOW if key in picked else CYAN)
                    core = YELLOW if key in picked else (RED if k == 0 else CYAN)
                    p = d.createPoint()
                    p.setPosition(hou.Vector3(*map(float, w)))
                    p.setAttribValue("Cd", ring)
                    q = c.createPoint()
                    q.setPosition(hou.Vector3(*map(float, w)))
                    q.setAttribValue("Cd", core)
            hover_arm = self.hover[1] if self.hover and self.hover[0] == "arm" else None
            for key, (_h, t) in tips.items():
                q = c.createPoint()                 # t250: an arm's tip, a small dot to drag
                q.setPosition(hou.Vector3(*map(float, t)))
                q.setAttribValue("Cd", WHITE if key == hover_arm else CYAN)
        self.d_ring.setGeometry(d)
        self.d_fill.setGeometry(d)
        self.d_core.setGeometry(c)
        hl = []
        if self.hover and self.hover[0] == "lock" and self.hover[1] in self.spines:
            hl = [self.spines[self.hover[1]]["P"]]
        self.d_hover.setGeometry(self._lines(hl))
        # B7': the hovered lock and the picked locks, their drawn shapes faintly (white / yellow)
        hover_lock = self.hover[1] if self.hover and self.hover[0] in ("lock", "other") else None
        # a lock whose hair a drag carries: its highlight and X-ray wire are the old shape's, left out meanwhile
        # (nor, in Edit, on a lock shown as hair: the tint went at the press and came back at the release, the lock
        # turning from yellow to its colour and back; its handles and spine say which lock is edited)
        picked_locks = [i for i in self.picks.locks if i in self.shown and i != hover_lock and
                        i not in self.carry_hides and not (editing and i in self.as_hair)]
        g_hover = self._shapes([hover_lock] if hover_lock is not None else [])
        g_pick = self._shapes(picked_locks)
        self.d_hl_hover.setGeometry(g_hover)
        self.d_hl_pick.setGeometry(g_pick)
        STATS["highlight"] = {"hover": hover_lock, "hover_prims": g_hover.intrinsicValue("primitivecount"),
                              "picked": picked_locks, "pick_prims": g_pick.intrinsicValue("primitivecount")}
        self.ring_key = None                    # rings again on the next draw
        STATS["drawn_handles"] = sum(len(W[i]) for i in self.order) if editing else 0
        self._xray_edited(editing)
        self._redraw_viewport()

    def _xray_edited(self, editing: bool) -> None:
        """X-ray of the edited locks (the panel's view setting `edit_xray`, the user's pick 2026-12-09): the picked
        locks' made outline as a wire drawn over everything, so the lock reads inside the groom and behind the
        others. A SimpleDrawable: only it draws in X-ray. Kept by the outline's cook and the locks."""
        ids = sorted(i for i in self.picks.locks if i in self.shown and i not in self.carry_hides)
        on = editing and bool(ids) and self.node is not None and _ga().edit_xray(self.node)
        if not on:
            self._xray_off()
            return
        try:
            sop = self.node.node("made_outline_lines")
            g = sop.geometry() if sop is not None else None
        except hou.Error:
            g = None
        if g is None:
            self._xray_off()
            return
        key = (sop.cookCount(), tuple(ids))
        if key != getattr(self, "xray_key", None) or getattr(self, "d_xray", None) is None:
            np = _np()
            out = hou.Geometry(g)
            if out.findPrimAttrib("card_lock") is not None:
                lk = np.frombuffer(out.primIntAttribValuesAsString("card_lock"), dtype=np.int32)
                drop = np.nonzero(~np.isin(lk, ids))[0]
                prims = out.prims()
                out.deletePrims([prims[int(i)] for i in drop])
            for a in ("Cd", "Alpha"):
                for at in (out.findPrimAttrib(a), out.findPointAttrib(a)):
                    if at is not None:
                        at.destroy()
            out.addAttrib(hou.attribType.Prim, "Cd", tuple(WHITE))
            d = getattr(self, "d_xray", None)
            if d is None:
                d = hou.SimpleDrawable(self.scene_viewer, out, STATE.replace(":", "_") + "_edit_xray")
                d.setXray(True)
                d.setDrawOutline(False)
                d.setTransform(self.xf)
                d.enable(True)
                self.d_xray = d
            else:
                d.setGeometry(out)
            self.xray_key = key
            STATS["edit_xray"] = {"locks": ids, "prims": out.intrinsicValue("primitivecount")}
        self.d_xray.show(True)

    def _xray_off(self) -> None:
        d = getattr(self, "d_xray", None)
        if d is not None:
            try:
                d.show(False)
            except hou.Error:
                pass

    def _shapes(self, ids) -> "hou.Geometry":
        """The drawn shapes of these locks as one geometry (each lock's kept in `hl_cache` until the next load)."""
        g = hou.Geometry()
        if self.smesh is None:
            return g
        for lid in ids:
            got = self.hl_cache.get(lid)
            if got is None:
                got = hou.Geometry()
                P, T = self.smesh.lock_triangles(lid)
                if len(T):
                    pts = got.createPoints([hou.Vector3(*map(float, p)) for p in P])
                    got.createPolygons([tuple(int(i) for i in t) for t in T])
                    del pts
                self.hl_cache[lid] = got
            g.merge(got)
        return g

    def _redraw_viewport(self) -> None:
        try:
            self.scene_viewer.curViewport().draw()
        except hou.Error:
            pass

    def _draw_box(self) -> None:
        if self.box is None:
            self.d_box.setGeometry(hou.Geometry())
            return
        np = _np()
        vp = self.scene_viewer.curViewport()
        x0, y0, x1, y1 = self.box
        pts = []
        centre = None
        if self.spines:
            allP = np.concatenate([r["P"] for r in self.spines.values()])
            centre = (np.append(allP.mean(0), 1.0) @ self.XF)[:3]
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            d, o = vp.mapToWorld(float(x), float(y))
            o, d = np.array(tuple(o)), np.array(tuple(d))
            dist = 0.5 * float(np.linalg.norm(centre - o)) if centre is not None else 1.0
            pts.append(o + pv.unit(d) * max(dist, 1e-3))
        self.d_box.setGeometry(self._lines([pts], closed=True))

    def onDraw(self, kwargs):
        try:
            handle = kwargs["draw_handle"]
            self._draw_guides()
            if self.node is not None and pk.STATE.step == pk.STEP_EDIT and pk.STATE.tool == pk.TOOL_POINTS \
                    and self._section_mode():
                M, _size = self._matrix()
                key = (M.tobytes(), self.tilt_preview, repr(self.picks), id(self.preview), self.section_preview,
                       repr(self.hover), self.vp_size, _ga()._SHAPES_CACHE.get("all", (None,))[0])
                if pk.STATE.orient == "view" and key != self.ring_key and self.hdrag is None and self.cur is None:
                    self._place_handle_soon()       # B7': the View orientation follows the camera
                if key != self.ring_key:
                    self.ring_key = key
                    rings = self._ring_geometry(M)
                    hover = self.hover[1] if self.hover and self.hover[0] == "ring" else None
                    polys, cols = [], []
                    for k, (ring, tick) in rings.items():
                        col = WHITE if k == hover else TILT_RGB
                        polys += [list(ring) + [ring[0]], tick]
                        cols += [col, col]
                    self.d_rings.setGeometry(self._lines(polys, colours=cols))
                    hover_grip = self.hover[1] if self.hover and self.hover[0] == "grip" else None
                    gw, gt = hou.Geometry(), hou.Geometry()
                    for g in (gw, gt):
                        g.addAttrib(hou.attribType.Point, "Cd", (1.0, 1.0, 1.0))
                    for key, p in self._visible_grips(M).items():
                        g = gw if key[2] == "width" else gt
                        q = g.createPoint()
                        q.setPosition(hou.Vector3(*map(float, p)))
                        q.setAttribValue("Cd", WHITE if key == hover_grip else (YELLOW if key[2] == "width" else CYAN))
                    self.d_grip_w.setGeometry(gw)
                    self.d_grip_t.setGeometry(gt)
            elif self.ring_key != "empty":
                # t172c: emptied once, not on every draw (a new geometry each draw for nothing)
                self.ring_key = "empty"
                self.d_rings.setGeometry(hou.Geometry())
                self.d_grip_w.setGeometry(hou.Geometry())
                self.d_grip_t.setGeometry(hou.Geometry())
            STATS["ondraw"] = STATS.get("ondraw", 0) + 1
            for d in self.drawables:
                d.draw(handle)
        except Exception:
            _note(traceback.format_exc())

    def _guide_shapes(self, pairs) -> dict:
        """t164: {(lock, k): section shape} of the picked handles, from the made mesh's ring there
        (`points_view.section_rings` / `section_shape`): what the cook grows there, record, factors and twist included; a
        tip's holds "body" too, the lock's widest and deepest section before it (`tip_size`).
        Read again only when the made mesh cooked again and no drag runs (a drag keeps the shape and moves it with the
        handle: the made mesh has not cooked yet)."""
        dragging = (self.hdrag is not None or self.cur is not None or self.section_preview is not None
                    or self.tilt_preview)
        key = _ga()._SHAPES_CACHE.get("all", (None,))[0]
        need = [pr for pr in pairs if pr not in self.guide_shapes or
                (not dragging and self.guide_shapes[pr][0] != key)]
        if need and not dragging:
            ids = sorted({i for i, _k in need})
            try:
                P, T, L = _ga().lock_shapes(self.node, ids)
                key = _ga()._SHAPES_CACHE.get("all", (None,))[0]
            except Exception:
                P, T, L = None, None, None
                _note(traceback.format_exc())
            W = self.worlds()
            rings = {}
            if P is not None:
                rings = {i: pv.section_rings(P, T[L == i], len(self.spines[i]["P"])) for i in ids if i in self.spines}
            for i, k in need:
                shape, R = None, rings.get(i)
                if R is not None:
                    shape = pv.section_shape(R[self._station(i, k)], W[i][k], *self._frame_at(i, k), self._tilt(i, k))
                    if shape is not None and self._tips_only([(i, k)]):
                        sp = self.spines[i]
                        before = [pv.section_shape(R[j], sp["P"][j], sp["tangent"][j], sp["axis"][j])
                                  for j in range(int(config.TIP_BODY_FROM * (len(R) - 1) + 0.5), len(R))]
                        shape["body"] = {x: max(b[x] for b in before) for x in ("width", "depth")}
                self.guide_shapes[(i, k)] = (key, shape)
        out = {}
        for pr in pairs:
            got = self.guide_shapes.get(pr)
            if got is not None and got[1] is not None:
                out[pr] = got[1]
        return out

    def _section_guides(self, pairs) -> dict:
        """{(lock, k): `points_view.section_guide`} of these handles as they are now, a running drag's move, size and turn
        in it: what `_draw_guides` draws and the grips sit on. Kept until one of those changes (a tick asks three
        times)."""
        W = self.worlds()
        key = self._guides_key(pairs, W)
        if self.guides_kept[0] == key:
            return self.guides_kept[1]
        got = {(i, k): pv.section_guide(W[i][k], *self._frame_at(i, k), self._live_shape(i, k, shape), self._tilt(i, k)
                                        + self.tilt_preview * self.tilt_signs.get((i, k), 1.0))
               for (i, k), shape in self._guide_shapes(pairs).items()}
        if len(got) == len(pairs):          # a press may ask before its shapes were read
            self.guides_kept = (key, got)
        return got

    def _guides_key(self, pairs, W) -> tuple:
        return (tuple(pairs), tuple(W[i][k].tobytes() for i, k in pairs), self.section_preview, self.tilt_preview,
                tuple(self.tilt_signs.items()), _ga()._SHAPES_CACHE.get("all", (None,))[0] if pairs else None)

    def _draw_guides(self) -> None:
        """t164 (the user via 077: "the shape of W x D and T reflects the handle's actual size and angle"): at each
        picked handle in Edit, an ellipse of the section's real width x depth at its real angle, the width axis solid
        in the picked colour, the depth axis dashed neutral; a grip drag's factor and a tilt drag size and turn it
        live. No text."""
        try:
            t0 = time.perf_counter()
            rec = pk.STATE
            pairs = []
            if self.node is not None and rec.tool == pk.TOOL_POINTS and rec.step == pk.STEP_EDIT:
                pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
            W = self.worlds() if pairs else {}
            key = self._guides_key(pairs, W)
            if key == self.guide_key:
                return
            self.guide_key = key
            polys, cols = [], []
            for g in (self._section_guides(pairs) if pairs else {}).values():
                polys += [list(g["ellipse"]) + [g["ellipse"][0]], g["width"]] + list(g["depth"])
                cols += [YELLOW, YELLOW] + [GUIDE_DEPTH_RGB] * len(g["depth"])
            self.d_guide.setGeometry(self._lines(polys, colours=cols) if polys else hou.Geometry())
            STATS["guide_ms"] = (STATS.get("guide_ms", []) + [round(1000.0 * (time.perf_counter() - t0), 2)])[-50:]
        except Exception:
            _note(traceback.format_exc())

    def _place_draw_ring(self, pos, nrm) -> None:
        radius = 0.5 * pk.STATE.width_cm / self.unit
        z = nrm.normalized()
        x = z.cross(hou.Vector3(0, 1, 0) if abs(z[1]) < 0.9 else hou.Vector3(1, 0, 0)).normalized()
        y = z.cross(x)
        lift = z * (0.02 * radius)
        self.draw_ring.setTransform(hou.Matrix4((
            (x[0] * radius, x[1] * radius, x[2] * radius, 0), (y[0] * radius, y[1] * radius, y[2] * radius, 0),
            (z[0], z[1], z[2], 0), (pos[0] + lift[0], pos[1] + lift[1], pos[2] + lift[2], 1))) * self.xf)

    # ---- the HUD, the bar and the status line (one source: points_keys.STATE) ----
    def _viewer_state(self) -> str | None:
        try:
            return self.scene_viewer.currentState()
        except Exception:
            return None

    def _hud_template(self) -> None:
        try:
            if self._viewer_state() != STATE:   # another state's HUD (`pk.hud_plan`): `show` puts ours up when back
                self._hud_sent = None
                return
            if _cap().on(self.node):
                template = _cap().hud(self)[0]      # the Shell tool's own rows (D2 rule, lead 105, 2026-12-12)
            else:
                template = pk.hud_template(pk.STATE.tool, pk.STATE.step, pk.STATE.mode, pk.STATE.rest_note,
                                           shell=_sds().hud_shell(self), pen=pk.STATE.pen,
                                           pen_need=_sds().pen_blocker(self.node) if pk.STATE.pen else "")
            self.scene_viewer.hudInfo(template=template)
            self._hud_sent = template       # what is on screen: `show` sends its values only to these rows (note 26)
        except Exception:
            self._hud_sent = None
            _note(traceback.format_exc())

    def _hud_locks(self) -> dict:
        if pk.STATE.step == pk.STEP_EDIT:
            return {i: self.locks[i] for i in self.order}
        data = getattr(self, "data", None)
        out = {}
        for i in pk.STATE.lock_ids:
            lk = data.lock(i) if data is not None else None
            out[i] = {"name": self.names.get(i, str(i)), "edited": bool(lk.edited) if lk is not None else False}
        return out

    def _display_changed(self) -> None:
        if self.node is None or self.cur is not None or self.hdrag is not None:
            return
        self.as_hair = self._shown_as_hair()
        self.redraw()

    def _shown_as_hair(self) -> set:
        """The picked locks whose own hair is on screen, what a drag carries (`grooming_carry.DragPreview`)."""
        from tools.fx.grooming import carry
        ga = _ga()
        ids = [i for i in self.picks.locks if i in self.shown]
        if not ids or all(ga.deform_state(self.node)):
            return set()
        return {int(i) for i, m in ga.display_modes(self.node, ids).items() if carry.shows_strands(m)}

    def show(self) -> None:
        self.show_queued = False
        if self.node is None or LIVE.get("state") is not self:
            return
        rec = pk.STATE
        if _cap().on(self.node):
            self._show_cap(rec)
            return
        info = self._hud_locks()
        view = STATS.get("view") or {}
        values = pk.hud_values(rec, info, self.picks, view.get("strands") not in (None, "all"),
                               layer=_sds().hud_layer(self) if rec.tool == pk.TOOL_DRAW else "")
        if rec.tool == pk.TOOL_POINTS and rec.step == pk.STEP_EDIT and self.section_preview is not None:
            which, f = self.section_preview
            tip = self._tip_now(which, f)
            values["width" if which == "width" else "thick"] = f"x{f:.2f}" if tip is None else f"tip {tip:.2f}"
        if rec.tool == pk.TOOL_POINTS and rec.step == pk.STEP_EDIT and self.cur is not None and \
                self.cur.get("kind") == "sdrag" and self.cur.get("which") in ("width", "thick"):
            f = float(self.cur.get("value", 1.0))
            tip = self._tip_now(self.cur["which"], f, self.cur.get("pairs") or None)
            values[self.cur["which"]] = f"x{f:.2f}" if tip is None else f"tip {tip:.2f}"
        if rec.tool == pk.TOOL_POINTS and rec.step == pk.STEP_EDIT and self.cur is not None and \
                self.cur.get("kind") in ("tilt", "sdrag") and self.cur.get("which", "tilt") == "tilt":
            # the turn the first picked handle gets (a Section drag's sign follows the view, note 8)
            shown = self.tilt_preview * (next(iter(self.tilt_signs.values())) if self.tilt_signs else 1.0)
            values["tilt"] = "+" + pk.deg_text(shown) if shown >= 0 else pk.deg_text(shown)
        # only the rows the HUD shows now (the template follows the step and the handle mode, v0.3 Section)
        # (note 26: the record's tool / step / mode may have moved without a template switch, by the panel, Draw lock
        # ending or an undo; Houdini raised KeyError 'locks' on every update: that template goes up first)
        # and only while the viewer runs this tool: its HUD is the current state's (the user's test, 2026-12-09:
        # sopview's HUD got the Edit rows' values, KeyError 'locks' on every show)
        self._hud_send(rec, values)
        self._show_toolbar(rec, info)
        self._prompt(pk.status_text(rec, len(rec.lock_ids)))

    def _show_cap(self, rec) -> None:
        """While the Shell tool is on, the hint box and the prompt line are its own (`grooming_loft_state.hud`; the D2
        rule: they read Edit points' keys, lead 105, 2026-12-12)."""
        want, values, prompt = _cap().hud(self)
        self._hud_send(rec, values, want)
        self._prompt(prompt)

    def _hud_send(self, rec, values, want=None) -> None:
        """The one place HUD values go out, by `pk.hud_plan` (the template first; `want`: another tool's rows)."""
        template, values, self._hud_sent = pk.hud_plan(self._viewer_state(), STATE, self._hud_sent, rec, values, want)
        try:
            if template is not None:
                self.scene_viewer.hudInfo(template=template)
            if values is not None:
                self.scene_viewer.hudInfo(values=values)
        except Exception:
            self._hud_sent = None           # not known what is on screen: the template goes up again first
            _note(traceback.format_exc())
        STATS["hud"] = values

    def _prompt(self, text: str) -> None:
        """t172 (the user: the status line flickers while Edit points is on): what the tool asks for goes on the line
        as the viewer state's PROMPT (`setPromptMessage`), which Houdini keeps and puts back itself while the state
        runs, and only when the text changes. A `hou.ui.setStatusMessage` on every update shared the line with
        Houdini's own prompt for the state, and the two took turns. One-off messages still go through `_say`."""
        text = text or ""
        if text == self.prompt:
            return
        try:
            if text:
                self.scene_viewer.setPromptMessage(text, hou.promptMessageType.Prompt)
            else:
                self.scene_viewer.clearPromptMessage()
            self.prompt = text
            STATS["prompts"] = STATS.get("prompts", 0) + 1
        except hou.Error:
            self.prompt = None

    def _show_toolbar(self, rec, info: dict) -> None:
        """W1 (P3 T): the operation toolbar from the tool record and the panel's strip (one source with the panel):
        values, which fields show for this tool / step, and which wait for picked handles. Written as text with
        `_setCurrentStateParm` (t115 spike: the toolbar shows it at once; the state_parms dict alone does not reach
        it). t172c: a write CAN come back as `onParmChangeEvent` (the hidden Tip taper did, measured), so a parm is
        written only when its text changed (`bar_put`) and an echo of the record's value shows nothing again."""
        from apps.houdini import grooming_workspace as gw
        strip = gw.toolbar_strip() if rec.tool == pk.TOOL_POINTS else {}
        values = pk.toolbar_values(rec, strip, info)
        visible = pk.toolbar_visible(rec.tool, rec.step, bool(rec.lock_ids))
        enabled = pk.toolbar_enabled(strip)
        self.toolbar_shown = values
        STATS["bar"] = values
        put = getattr(self.scene_viewer, "_setCurrentStateParm", None)
        ours = self.scene_viewer.currentState() == STATE
        was_visible = getattr(self, "bar_visible", None) or {}
        self.bar_visible = dict(visible)
        for name in pk.TOOLBAR_PARMS:
            value = values.get(name)
            if visible.get(name) and not was_visible.get(name):
                # t250 GUI: a value written while the field was hidden (Curve in Edit points' select step) did not
                # reach it; the field showed its default ("Through points" over a Smooth lock) until written again
                self.bar_put.pop(name, None)
            if self.parms is not None:
                try:
                    p = self.parms[name]
                    if p.get("visible") != visible[name]:
                        p["visible"] = visible[name]
                    if name in enabled and p.get("enable") != enabled[name]:
                        p["enable"] = enabled[name]
                    held = value
                    if name == "curve" and value is not None:
                        # t250 GUI: a menu's record holds its index (Tool's is 0); the token "smooth" there made
                        # Houdini's rebuild of the toolbar, a moment after entering, show item 0, "Through points"
                        held = pk.curve_index(value)
                    if held is not None and name != "tool" and p["value"] != held:
                        p["value"] = held
                except (KeyError, TypeError, AttributeError):
                    pass
            if value is None or put is None or not ours:
                continue
            text = str(pk.TOOLS.index(value)) if name == "tool" else pk.toolbar_text(value)
            if self.bar_put.get(name) == text:
                continue                    # t172c: unchanged, not written again (every write is a parm event)
            try:
                put(name, text)
                self.bar_put[name] = text
            except hou.Error:
                self.bar_put.pop(name, None)

    def queue_show(self) -> None:
        if self.show_queued:
            return
        self.show_queued = True
        _defer(self._show_deferred)

    def _show_deferred(self) -> None:
        try:
            self.show()
        except Exception:
            _note(traceback.format_exc())

    def onParmChangeEvent(self, kwargs):
        """The operation toolbar: Pick through, Handles and the next lock's fields are the state's own; the tools and
        the handle fields call the panel's controller (`grooming_workspace.toolbar`), as its buttons did."""
        try:
            name, value = kwargs["parm_name"], kwargs["parm_value"]
            STATS["toolbar"] = (STATS.get("toolbar", []) + [(name, value)])[-20:]
            echo = pk.field_echo(name, value, pk.STATE)
            if not echo:
                self.bar_put.pop(name, None)    # the toolbar holds what came in: the next show writes the true value
            if name == "through":
                on = bool(value) if not isinstance(value, str) else value.strip().lower() in ("1", "on", "true")
                if on != pk.STATE.through:
                    set_through(on)
                return
            if name == "curve":
                self._curve_changed(value)
                return
            calls = pk.toolbar_change(name, value, getattr(self, "toolbar_shown", None) or {})
            if calls:
                from apps.houdini import grooming_workspace as gw
                for call in calls:
                    gw.toolbar(*call)
                self.queue_show()
                return
            asked = pk.field_change(name, value, pk.STATE)
            if "pen" in asked:
                _sds().pen_key(self, "toggle")     # P3 Pen from the toolbar: as P (off finishes a lock in progress)
                return
            if "handles" in asked:
                ids = list(self.order)
                if ids and any(self.locks[i]["count_set"] != asked["handles"] for i in ids):
                    self._write("handles", lambda: _ga().set_handle_count(self.node, ids, asked["handles"]))
            elif asked and "mode" not in asked:
                pk.update(**asked)
                self.queue_show()
            elif not echo:
                self.queue_show()          # a refused value: the toolbar shows what is true again
            # else: Houdini echoing the state's own write of the record's value (t172c: showing again for it looped)
        except Exception:
            _note(traceback.format_exc())

    def _curve_changed(self, value) -> None:
        """t250: the toolbar's Curve. Edit points with drawn locks being edited: their kind (one undo step, their shape
        kept, `set_curve_kind`); and always the next drawn lock's."""
        kind = pk.curve_value(value)
        shown = (getattr(self, "toolbar_shown", None) or {}).get("curve")
        if kind is None or kind == shown:
            return                       # Houdini echoing the toolbar's own write
        ids = [i for i in self.order if (self.locks.get(i) or {}).get("drawn")] \
            if pk.STATE.tool == pk.TOOL_POINTS else []
        if pk.STATE.curve_kind != kind:
            pk.update(curve_kind=kind)
        if ids:
            self._write("curve_kind", lambda: _ga().set_curve_kind(self.node, ids, kind))
        self.queue_show()

    def lock_op(self, op: str):
        """B7' item 13: Duplicate / Copy / Paste lock / Paste shape / Remove on the picked locks (the lock under the
        mouse when none is picked), each ONE undo step; a new lock (duplicate, paste) becomes the pick, in Edit."""
        ga = _ga()
        node = self.node
        ids = list(self.picks.locks)
        if not ids and self.hover and self.hover[0] in ("lock", "other"):
            ids = [self.hover[1]]
        c = {"kind": "op_" + op, "ids": ids}
        STATS["ops"] = (STATS.get("ops", []) + [c])[-20:]
        if op == "copy":
            if not ids:
                return _say("MONO Grooming: Copy: pick a lock first")
            LIVE["clip"] = ga.lock_record(node, ids[0])
            c["copied"] = LIVE["clip"]["source"]
            return _say(f"MONO Grooming: copied {LIVE['clip']['source']} (Ctrl + V pastes it at the mouse, "
                        "Ctrl + Shift + V its shape on the picked locks)")
        if op in ("paste_lock", "paste_shape") and not LIVE.get("clip"):
            return _say("MONO Grooming: nothing copied yet (Ctrl + C on a lock)")
        if op == "paste_shape" and not ids:
            return _say("MONO Grooming: Paste shape: pick the locks to shape")
        if op == "remove" and self._remove_picked_handles(c):
            return None
        if op in ("duplicate", "remove") and not ids:
            return _say(f"MONO Grooming: {op.capitalize()}: pick a lock first")
        at = None
        if op == "paste_lock":
            at = self._skin_at(LIVE.get("menu_mouse") or self.last_mouse)
            if at is None:
                return _say("MONO Grooming: Paste lock: point at the skin")
        label = config.UNDO_SPINE[op]

        def go():
            with hou.undos.group(label):
                if op == "duplicate":
                    res = ga.duplicate_lock(node, ids[0])
                elif op == "paste_lock":
                    res = ga.paste_lock(node, LIVE["clip"], at)
                elif op == "paste_shape":
                    return ga.paste_shape(node, LIVE["clip"], ids)
                else:
                    res = ga.remove_locks(node, ids)
                    keep = [i for i in self.picks.locks if i not in res.get("deleted", [])]
                    if keep != list(self.picks.locks):
                        ga.set_picks(node, pk.Picks(keep, {i: self.picks.handles.get(i, []) for i in keep}))
                    return res
                ga.set_picks(node, pk.Picks([res["id"]]))       # the new lock, picked to be moved
                return res
        res = self._write(op if op in config.UNDO_SPINE else "move", go, c)
        c["result"] = res
        if res and op in ("duplicate", "paste_lock"):
            self.picks = ga.picks(node)
            pk.update(lock_ids=self.picks.locks, step=pk.STEP_EDIT)
            self._set_step_view(pk.STEP_EDIT)
        elif res:
            self.picks = ga.picks(node)
            pk.update(lock_ids=self.picks.locks)
            if not self.picks.locks and pk.STATE.step == pk.STEP_EDIT:
                pk.update(step=pk.STEP_SELECT)
            self._set_step_view(pk.STATE.step)
        return res

    def _menu_ids(self) -> list:
        """What the View and Hair items act on: the picked locks, else the lock under the mouse."""
        ids = list(self.picks.locks)
        if not ids and self.hover and self.hover[0] in ("lock", "other"):
            ids = [self.hover[1]]
        return ids

    def _menu_lock_states(self, states) -> None:
        """t147: the Hair block's words follow the picked locks (Include, Root back), and View / Hair are off with no
        lock to act on; Reset shape only for an edited one."""
        ids = self._menu_ids()
        data = _ga().read_data(self.node) if ids else None
        locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None] if data is not None else []
        labels = pk.hair_labels(locks)
        for item, _t in pk.VIEW_ITEMS + pk.HAIR_ITEMS:
            try:
                states[item]["enable"] = bool(locks) and (item != "hair_reset_shape"
                                                          or any(lk.edited for lk in locks)) and (
                    item not in ("hair_card_draw", "hair_card_measure") or bool(pk.card_ready(item, locks)))
                if item in labels:
                    states[item]["label"] = labels[item]
            except (KeyError, TypeError):
                pass
        # the tree's lock actions (lead 105, 2026-12-12): labels, slots (groups, whorls), Display's tick
        if data is None:
            data = _ga().read_data(self.node)
        try:
            source = _settings_source() if locks else ""
        except Exception:
            source = ""
        for item, st in pk.lock_menu_states(locks, _menu_groups(data), _menu_whorls(data), source).items():
            try:
                states[item].update(st)
            except (KeyError, TypeError):
                pass

    def menu_panel_action(self, item: str):
        """One of the tree's lock actions from the viewport menu (Pick its group, Copy / Paste / Reset settings, Move to
        group, Confirm match, Whorl, Measure, Display): the controller's own action, the one the tree's menu fires
        (one undo step, its result line also on the status line), on the picked locks or the lock under the mouse.
        Deferred: the controller syncs the panel's selection and the viewport, never from inside this state's own
        callback."""
        ids = self._menu_ids()
        c = {"kind": "menu_" + item, "ids": ids}
        STATS["ops"] = (STATS.get("ops", []) + [c])[-20:]
        if not ids:
            return _say("MONO Grooming: pick a lock first")
        data = _ga().read_data(self.node)
        locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None]
        hover = self.hover[1] if self.hover and self.hover[0] in ("lock", "other") else None
        calls = pk.lock_menu_calls(item, locks, _menu_groups(data), _menu_whorls(data), hover, every=data.locks)
        c["calls"] = calls
        if not calls:
            return _say("MONO Grooming: nothing to do on the picked locks")

        def run():
            from apps.houdini import grooming_workspace as gw
            gw.menu_calls(calls)
        _defer(run)
        return None

    def menu_lock_action(self, what: str):
        """t147 (the Goat's item 1): Isolate / Hide / Frame / Flip root / Exclude / Reset shape on the picked locks
        (the lock under the mouse when none is picked), as the panel's row menu. Hide, flip, exclude and reset are
        ONE undo step each; isolate and frame are view states (no undo), as in the panel."""
        ga = _ga()
        node = self.node
        ids = self._menu_ids()
        c = {"kind": "menu_" + what, "ids": ids}
        STATS["ops"] = (STATS.get("ops", []) + [c])[-20:]
        if not ids:
            return _say("MONO Grooming: pick a lock first")
        n = f"{len(ids)} lock{'s' if len(ids) != 1 else ''}"
        if what == "frame":
            ga.frame_locks(node, ids)
            return _say(f"MONO Grooming: framed {n}")
        if what == "isolate":
            now = list(ga.isolate_ids(node) or [])
            ga.set_isolate(node, None if sorted(now) == sorted(ids) else ids)
            c["result"] = ga.isolate_ids(node)
            return _say(f"MONO Grooming: isolated {n} (again: every lock)" if c["result"] else
                        "MONO Grooming: isolate off: every shown lock")
        data = ga.read_data(node)
        locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None]
        if what == "hide":
            for lk in locks:
                lk.visible = False

            def hide():
                ga.write_data(node, data, f"{config.HDA_LABEL}: hide {n}")
                return {"locks": [lk.id for lk in locks]}
            c["result"] = self._write("move", hide, c)
            return _say(f"MONO Grooming: hid {n} (the panel's eye shows it again)")
        labels = pk.hair_labels(locks)
        if what == "flip":
            on = labels["hair_flip"] == "Flip root"
            c["result"] = self._write("move", lambda: {"changed": ga.set_root_flip(node, ids, on)}, c)
            return _say(f"MONO Grooming: {'root flipped on' if on else 'root back at the scalp end of'} {n}")
        if what == "exclude":
            out = labels["hair_exclude"] == "Exclude from hair"
            c["result"] = self._write("move", lambda: {"changed": ga.set_excluded(node, ids, out)}, c)
            return _say(f"MONO Grooming: {'excluded' if out else 'included'} {n}")
        if what in ("card_draw", "card_measure"):
            # t250: one undo step each; the adapter's message says what it did and what it could not
            got = pk.card_ready("hair_" + what, locks)
            if not got:
                return _say("MONO Grooming: " + ("Draw from its card: pick a lock of the hair mesh"
                                                 if what == "card_draw" else "Measure from its card: pick a drawn lock"))
            fn = ga.convert_cards if what == "card_draw" else ga.measure_from_card
            c["result"] = self._write("card", lambda: fn(node, got, **({"kind": pk.STATE.curve_kind}
                                                                       if what == "card_draw" else {})), c)
            return None
        if what == "reset_shape":
            edited = [lk.id for lk in locks if lk.edited]
            if not edited:
                return _say("MONO Grooming: Reset shape: no edited lock picked")
            c["result"] = self._write("move", lambda: ga.reset_points(node, edited), c)
            return None      # `_write` says the adapter's message
        return None

    def _skin_at(self, mouse):
        """The skin under a viewport point (px, y up), node space, or None."""
        if mouse is None:
            return None
        np = _np()
        try:
            vp = self.scene_viewer.curViewport()
            d, o = vp.mapToWorld(float(mouse[0]), float(mouse[1]))
            inv = self.xf.inverted()
            o2 = np.array(tuple(o * inv), dtype=float)
            d2 = np.array(tuple(d.multiplyAsDir(inv).normalized()), dtype=float)
            hit, _n = self._skin_hit(o2, d2)
            return hit
        except Exception:
            _note(traceback.format_exc())
            return None

    def onMenuPreOpen(self, kwargs):
        """The menu's labels for the step (t97 nit 1: Edit said "Pick all locks"); marks the menu open, so its Esc
        closes it and does not step the tool back (should-fix 6)."""
        try:
            LIVE["menu_open"] = True
            LIVE["menu_mouse"] = self.last_mouse       # where Paste lock puts a lock from the menu
            STATS["menu_open"] = STATS.get("menu_open", 0) + 1
            # t164 (menu A): Houdini calls this once per menu (the top level, each submenu, each radio strip), each
            # with its own items; one template holds both steps, each step shows its own nodes (t145)
            step = pk.STATE.step
            own = pk.step_item_ids(step)
            labels = pk.menu_labels(step)
            menu_id = kwargs.get("menu")
            menu_states = kwargs.get("menu_states")
            if menu_id in (pk.HANDLE_STRIP, pk.ORIENT_STRIP) and menu_states is not None:
                try:
                    menu_states["visible"] = menu_id in own
                    menu_states["value"] = ("mode_" + (pk.STATE.mode if pk.STATE.mode in pk.HANDLE_STRIP_MODES
                                                       else "move") if menu_id == pk.HANDLE_STRIP
                                            else "orient_" + pk.STATE.orient)
                except (KeyError, TypeError):
                    pass
            states = kwargs.get("menu_item_states")
            if states is None:
                return
            # t186: write only the items this menu holds. Houdini 22.0.466 also hands the top-level call a stray
            # `display_hair` (the Display submenu's last toggle); "value" written to it there stopped the submenus'
            # calls and the next right-click segfaulted Houdini.
            mine = pk.menu_own_items(menu_id)
            states = {k: states[k] for k in mine if k in states}
            if not states:
                return
            for item in pk.menu_node_ids():
                try:
                    states[item]["visible"] = item in own
                    if item in labels:
                        states[item]["label"] = labels[item]
                    if item == "pick_through":
                        states[item]["value"] = bool(pk.STATE.through)
                    elif item == "live_hair":
                        states[item]["value"] = bool(pk.STATE.live_hair)
                except (KeyError, TypeError):
                    pass
            if not mine.isdisjoint(_LOCK_STATE_ITEMS):
                self._menu_lock_states(states)
        except Exception:
            _note(traceback.format_exc())

    def onMenuAction(self, kwargs):
        LIVE["menu_open"] = False
        try:
            item = kwargs["menu_item"]
            STATS["menu"] = (STATS.get("menu", []) + [item])[-20:]
            if item.startswith("tool_") and self.cur is None and self.hdrag is None:
                # L / B (P5): the same as the toolbar's tool strip; again on the tool in hand ends it. Deferred
                # (t145, the Goat's item 6): run inside this state's own callback, leaving the viewer for Select
                # was applied after the tool had come back, so `_came_back` saw Select and ended the tool
                from apps.houdini import grooming_workspace as gw
                tool = item[5:]
                want = pk.TOOL_SELECT if pk.STATE.tool == tool else tool
                STATS["tool_switch"] = (STATS.get("tool_switch", []) + [want])[-20:]
                _defer(lambda: gw.toolbar("set_tool", want))
                return
            if self.cur is not None or self.hdrag is not None or pk.STATE.tool != pk.TOOL_POINTS:
                return
            if item in (pk.HANDLE_STRIP, pk.ORIENT_STRIP):
                item = pk.strip_choice(item, kwargs.get(item)) or ""
            asked = pk.menu_fields(item)
            if asked.get("mode") in ("move", "rotate", "scale"):
                # t164 (menu A): Houdini's handle mode from the menu, as T / R / E
                self.set_handle_mode(asked["mode"])
            elif asked.get("mode") == pk.SECTION_MODE:
                # U (its hotkey) or the menu: Section on; again: back to Houdini's handle (Move)
                pk.update(mode="move" if self._section_mode() else pk.SECTION_MODE, held="")
                self._mode_changed()
                _say("MONO Grooming: " + ("Section: drag anywhere to tilt the picked handles; T / R / E back to"
                                          " Houdini's handle" if self._section_mode() else "Section off: Move"))
            elif "falloff" in asked:
                pk.update(falloff=pk.STATE.falloff + asked["falloff"])
                self.queue_show()
                _say("MONO Grooming: falloff " + pk.falloff_text(pk.STATE.falloff))
            elif "handles" in asked:
                self.step_handles(asked["handles"])
            elif "pick" in asked:
                self._key_pick("ctrl+a" if asked["pick"] == "all" else "none")
            elif "orient" in asked:
                set_orient(asked["orient"])
            elif "through" in asked:
                on = kwargs.get(item)
                set_through(bool(on) if isinstance(on, (bool, int)) else not pk.STATE.through)
            elif "live_hair" in asked:
                on = kwargs.get(item)
                pk.update(live_hair=bool(on) if isinstance(on, (bool, int)) else not pk.STATE.live_hair)
                _say("MONO Grooming: live hair while dragging " + ("on: every drag cooks the hair it changes"
                                                                  if pk.STATE.live_hair else "off"))
            elif "reset" in asked:
                self.reset_handles(asked["reset"])
            elif "op" in asked:
                self.lock_op(asked["op"])
            elif "view" in asked or "hair" in asked:
                self.menu_lock_action(asked.get("view") or asked["hair"])
            elif "lock_menu" in asked:
                self.menu_panel_action(asked["lock_menu"])
            elif "step" in asked:
                self._step_event(asked["step"])
            elif "held" in asked:
                pk.update(held=asked["held"])
                self.queue_show()
        except Exception:
            _note(traceback.format_exc())

    # ---- picks, steps, the view ----
    def _write_picks(self, new: pk.Picks, why: str = "") -> bool:
        """The picks, one undo step (`set_picks`), with the view and the record in the same call (one writer)."""
        if new == self.picks:
            return False
        before = self.picks
        self.writing = True
        try:
            written = _ga().set_picks(self.node, new)
        except Exception as exc:
            _note(traceback.format_exc())
            _say(f"MONO Grooming: picks not kept: {exc}", important=True)
            return False
        finally:
            self.writing = False
        self.picks = new
        self.view_due = False                   # `_apply_view` below writes it
        STATS["picks"] = (STATS["picks"] + [{"why": why, "before": repr(before), "after": repr(new),
                                             "written": written}])[-50:]
        pk.update(lock_ids=new.locks)
        locks_changed = list(before.locks) != list(new.locks)
        if pk.STATE.step == pk.STEP_EDIT and locks_changed:
            self.load()
        self._apply_view()
        self.redraw()
        self.show()
        self._place_handle_soon()
        return True

    def _set_step(self, step: str) -> None:
        if pk.STATE.step == step:
            return
        pk.update(step=step)
        self._set_hover(None)
        self.load()
        self._apply_view()
        self._hud_template()
        self.show()
        self._place_handle_soon()

    def _step_event(self, event: str, hit=None) -> None:
        """A step change by a key or a double-click. An undo's refresh waits for the next input (hdefereval): an Esc
        acting before it stepped on the old picks, then the refresh wrote focus again, and the click after it a third
        time (t173 f1, b7h: focus 31 then 32 0.14 s apart). What is pending is read here without the view, and the
        step writes the view once."""
        if self.stale or self.picks_stale:
            self.refresh(view=False)
        try:
            self._step_event_now(event, hit)
        finally:
            self._view_if_due()

    def _step_event_now(self, event: str, hit=None) -> None:
        if event == "esc" and pk.STATE.step == pk.STEP_EDIT and LIVE.get("solo_from"):
            # B7' item 12: Esc from a lock edited alone: Select with every lock picked before (one pick step)
            back = LIVE.pop("solo_from")
            pk.update(step=pk.STEP_SELECT)
            self._hud_template()          # the Select rows before their values (B7' GUI pass 2: KeyError 'through')
            self._write_picks(back, "esc: the earlier picks")
            self._set_step_view(pk.STEP_SELECT)
            return
        step, picks = pk.step_event(pk.STATE.step, self.picks, event, hit)
        if step == pk.STEP_OFF:
            exit_tool("Esc")
            return
        if picks != self.picks:
            stepped = pk.STATE.step != step
            pk.update(step=step)          # the picks are written in the step they belong to (a double-click)
            if stepped:
                self._hud_template()      # that step's HUD rows before `_write_picks` shows their values
            self._write_picks(picks, event)
            self._set_step_view(step)
            return
        self._set_step(step)

    def _set_step_view(self, step: str) -> None:
        self.load()
        self._apply_view()
        self._hud_template()
        self.show()
        self._place_handle_soon()

    def _apply_view(self) -> None:
        """Focus, strands and X-ray of the node by the step and the picks (`points_view.view_rule`), with no undo
        step and without touching Houdini's geometry selection (t90 F3)."""
        ga = _ga()
        node = self.node
        if node is None:
            return
        self.view_due = False                   # written now: nothing left for `_view_if_due`
        focus, strands, strong = pv.view_rule(pk.STATE.step, self.picks.locks, self.shown, LIVE.get("xray_on", True))
        try:
            with hou.undos.disabler():
                p = node.parm(ga.PARM_FOCUS)
                text = ga.format_isolate(focus)
                if p is not None and p.eval() != text:
                    p.set(text)
            ga.set_strands(node, ga.STRANDS_ALL if strands == "all" else strands)
            if strong:
                if "xray_before" not in LIVE:
                    LIVE["xray_before"] = (node.path(), ga.xray_opacity(node))
                ga.set_xray_opacity(node, config.XRAY_LEVELS[pv.STRONG])
            else:
                _restore_xray()
        except hou.Error:
            _note(traceback.format_exc())
        STATS["view"] = {"focus": focus, "strands": strands, "strong": strong}

    def _key_pick(self, key: str) -> None:
        new = pk.key_pick(pk.STATE.step, self.picks, key, sorted(self.shown), self.counts())
        if new is not None:
            if pk.STATE.step == pk.STEP_SELECT:
                new = pk.Picks(new.locks, self.picks.handles)
            self._write_picks(new, "key " + key)

    # ---- keys ----
    def onKeyTransitEvent(self, kwargs):
        try:
            dev = kwargs["ui_event"].device()
            key = _key(dev)
            STATS["keys"] = (STATS["keys"] + [("transit", key, bool(dev.isKeyDown()), bool(dev.isAutoRepeat()))])[-40:]
            LIVE["menu_open"] = False
            if not dev.isKeyDown():
                return False
            if _cap().on(self.node):
                return bool(dev.isAutoRepeat()) or _cap().key(self, key)
            if pk.STATE.tool == pk.TOOL_DRAW and pk.handle_step(key) and (_sds().active(self) or pk.STATE.pen):
                # D4: - / + step the picked shell's layer in Draw (they did nothing there, t181); the Pen without a
                # shell: the line says layers need one
                return bool(dev.isAutoRepeat()) or _sds().step(self, pk.handle_step(key))
            if pk.STATE.tool == pk.TOOL_DRAW and pk.pen_key(key) and (pk.pen_key(key) == "toggle" or
                                                                      getattr(self, "pen_lock", None) is not None):
                # P3 Pen: O on / off, Enter finishes, Backspace removes the last handle (with or without a shell)
                return bool(dev.isAutoRepeat()) or _sds().pen_key(self, pk.pen_key(key))
            used = self._key_down(key, bool(dev.isAutoRepeat()))
            if not used and not dev.isAutoRepeat():
                _defer(lambda k=key: self._sync_handle_mode(k))     # after Houdini's handle took T / R / E / Y
            return used
        except Exception:
            _note(traceback.format_exc())
        return False

    def onKeyEvent(self, kwargs):
        """Keys reach here when onKeyTransitEvent did not take them (auto-repeats among them): ours are consumed
        without acting a second time, so Houdini's own N / Enter / - / + do not run while the tool is on."""
        try:
            dev = kwargs["ui_event"].device()
            key = _key(dev)
            STATS["keys"] = (STATS["keys"] + [("key", key, bool(dev.isAutoRepeat()))])[-40:]
            if _cap().on(self.node):
                return key in _cap().KEYS                 # taken by onKeyTransitEvent
            if pk.STATE.tool == pk.TOOL_DRAW and pk.handle_step(key) and (_sds().active(self) or pk.STATE.pen):
                return True                         # D4: taken by onKeyTransitEvent (the shell's layer)
            if pk.STATE.tool == pk.TOOL_DRAW and pk.pen_key(key) and (pk.pen_key(key) == "toggle" or
                                                                      getattr(self, "pen_lock", None) is not None):
                return True                         # the Pen's keys: taken by onKeyTransitEvent
            if pk.STATE.tool != pk.TOOL_POINTS:
                return False
            ours = pk.key_action(key, pk.STATE.step) is not None
            last = LIVE.get("transit_key")
            just = last is not None and last[0] == key and time.perf_counter() - last[1] < 0.5
            if ours and not dev.isAutoRepeat() and not just:
                return self._key_down(key, False)
            return ours
        except Exception:
            _note(traceback.format_exc())
        return False

    def _key_down(self, key: str, repeat: bool) -> bool:
        rec = pk.STATE
        action = pk.key_action(key, rec.step, repeat)
        if action is None:
            return False                    # T / R / E / Y / D / M ...: Houdini's
        LIVE["transit_key"] = (key, time.perf_counter())
        if action == "esc":
            if _esc_once():
                escape()
            return True
        if rec.tool != pk.TOOL_POINTS or self.cur is not None or self.hdrag is not None:
            return True
        if action == "enter":
            self._step_event("enter")
        elif action in ("all", "none"):
            self._key_pick(key)
        elif action in ("less", "more"):
            self.step_handles(-1 if action == "less" else 1)
        elif action in pk.LOCK_OPS:
            LIVE["menu_mouse"] = None
            self.lock_op(action)
        return True

    def set_handle_mode(self, mode: str) -> None:
        """t164 (menu A): Move / Rotate / Scale from the menu: Houdini's xform handle to that mode
        (`applySettings`, checked in H22: the rings show) and the record, leaving Section as T / R / E do."""
        try:
            if self.handle is not None:
                self.handle.applySettings(" ".join(f"{m}({int(m == {'move': 'translate'}.get(mode, mode))})"
                                                   for m in ("translate", "rotate", "scale")))
        except Exception:
            _note(traceback.format_exc())
        STATS["handle_mode"] = (STATS.get("handle_mode", []) + [{"menu": mode}])[-20:]
        if pk.STATE.mode != mode or pk.STATE.held:
            pk.update(mode=mode, held="")
            self._mode_changed()

    def _sync_handle_mode(self, key: str = "") -> None:
        """The HUD's handle mode now (t97 should-fix 7: it named the last drag's): T / R / E name their own mode (t173
        b6d: read at the key, the handle's settings still held the mode before it), any other key reads Houdini's
        handle settings ("translate" / "rotate" / "scale")."""
        try:
            if self._section_mode():
                # v0.3: Houdini's handle is hidden and keeps its own setting; only T / R / E leave Section (a W, a D or
                # any other key read the handle's old setting and left it, the first version)
                mode = pk.mode_key(key)
                if mode:
                    pk.update(mode=mode)
                    self._mode_changed()
                return
            got, mode = {}, pk.mode_key(key)
            if mode is None and self.handle is not None:
                for name in ("translate", "rotate", "scale"):
                    try:
                        got[name] = self.handle.settingValue(name)
                    except Exception:
                        got[name] = None
                mode = pv.mode_from_settings(got)
            if mode is None:
                mode = pk.mode_key(key)
            STATS["handle_mode"] = (STATS.get("handle_mode", []) + [{"key": key, "settings": repr(got),
                                                                       "mode": mode}])[-20:]
            if mode and mode != pk.STATE.mode:
                pk.update(mode=mode)
                self._mode_changed()
        except Exception:
            _note(traceback.format_exc())

    def step_handles(self, step: int) -> None:
        """Minus / plus: one handle fewer / more on EACH edited lock (a lock at its limit stays); one undo step."""
        ids = list(self.order)
        STATS["handles_step"] = {"step": step, "ids": ids, "counts": [self.locks[i]["count"] for i in ids]}
        if not ids:
            _say("MONO Grooming: Enter edits the picked locks")
            return
        by: dict = {}
        for lid in ids:
            to = pk.next_count(self.locks[lid]["count"], step)
            if to != self.locks[lid]["count"]:
                by.setdefault(to, []).append(lid)
        if not by:
            _say(f"MONO Grooming: Handles at {'least' if step < 0 else 'most'} already "
                 f"({config.HANDLES_MIN if step < 0 else config.HANDLES_MAX})")
            return

        def go():
            out = {"locks": [], "message": "", "gap_cm": {}}
            msgs = []
            with hou.undos.group(config.UNDO_SPINE["handles"]):
                for to, lids in sorted(by.items()):
                    res = _ga().set_handle_count(self.node, lids, to)
                    out["locks"] += res["locks"]
                    out["gap_cm"].update(res.get("gap_cm", {}))
                    msgs.append(res["message"])
            out["message"] = "; ".join(msgs)
            return out
        c = {"kind": "handles", "step": step, "to": {str(k): v for k, v in by.items()}}
        c["result"] = self._write("handles", go, c)
        STATS["drags"].append(c)

    def onMouseWheelEvent(self, kwargs):
        if pk.STATE.tool != pk.TOOL_DRAW or self.node is None:
            return False
        try:
            notches = kwargs["ui_event"].device().mouseWheel()
            pk.update(width_cm=pk.wheel_width(pk.STATE.width_cm, notches))
            STATS["wheel"] = STATS.get("wheel", 0) + 1
            if LIVE.get("ring_at") is not None:
                self._place_draw_ring(*LIVE["ring_at"])
            self.queue_show()
        except Exception:
            _note(traceback.format_exc())
        return True

    # ---- hover ----
    def _hover_target(self, M, size, mouse):
        rec = pk.STATE
        if rec.step == pk.STEP_EDIT:
            got = self._edit_hit(M, mouse)
            if got is not None:
                return got
        lid = self._lock_at(M, size, mouse)
        if lid is None:
            return None
        if rec.step == pk.STEP_EDIT and lid not in self.picks.locks:
            return ("other", lid)
        return ("lock", lid)

    def _set_hover(self, target) -> None:
        if target == self.hover:
            return
        was_ring = bool(self.hover and self.hover[0] in ("ring", "grip"))
        self.hover = target
        # Houdini's handle takes a press over any of its parts before the state sees it, and its arrows cross the
        # tilt rings (t94 run2): over a ring the handle steps aside, and comes back when the mouse leaves the ring
        if target is not None and target[0] in ("ring", "grip") and self.handle is not None:
            try:
                with hou.undos.disabler():
                    self.handle.show(False)
            except hou.Error:
                pass
        elif was_ring:
            self._place_handle()            # at once: a quick press after leaving a ring is the handle's (t97 s-f 4)
        self._hide_tip()
        self.redraw()

    def _tip_text(self, target) -> str:
        from tools.fx.grooming import logic
        kind, key = target
        rec = pk.STATE
        if kind == "handle":
            lid, k = key
            lk = self.locks[lid]
            W = self.worlds()[lid]
            M = lk["measured"]
            moved = 0.0
            if not lk["drawn"] and len(M) > 1:
                S = logic.arc_lengths(M)
                at = logic.at_lengths(M, _np().linspace(0.0, S[-1], len(W)))
                moved = float(_np().linalg.norm(W[k] - at[k])) * self.unit
            return pk.handle_tooltip(lk["name"], k, len(W), self._tilt(lid, k), moved)
        if kind == "grip":
            lid, k, which, _sign = key
            if self._tips_only([(lid, k)]):
                return (f"{self.locks[lid]['name']}, tip {'width' if which == 'width' else 'depth'} "
                        f"{self.locks[lid]['tip'][which]:.2f}\nDrag out to open the tip, in to gather it: 0 a point, 1 as "
                        f"{'wide' if which == 'width' else 'deep'} as the lock before it")
            got = self.locks[lid].get(which) or []
            x = float(got[k]) if k < len(got) else 1.0
            word = "Width" if which == "width" else "Depth"
            return (f"{self.locks[lid]['name']}, {word.lower()} x{x:g}\nDrag out to widen, in to thin the picked "
                    f"handles' {word.lower()}; Ctrl: steps of 0.1")
        if kind == "ring":
            lid, k = key
            return (f"{self.locks[lid]['name']}, tilt " + pk.deg_text(self._tilt(lid, k)) +
                    "\nDrag the ring to tilt the picked handles; Ctrl: 15 deg steps")
        lid = key
        data = getattr(self, "data", None)
        lk = data.lock(lid) if data is not None else None
        sp = self.spines.get(lid)
        length_cm = float(logic.arc_lengths(sp["P"])[-1]) * self.unit if sp is not None and len(sp["P"]) > 1 else 0.0
        count = 0
        if lk is not None:
            count = len(lk.curve) if lk.drawn else (len(lk.spine) if lk.spine else logic.handle_count(length_cm,
                                                                                                    lk.handles))
        info = {"id": lid, "name": self.names.get(lid, str(lid)), "edited": bool(lk.edited) if lk else False,
                "count": count, "length_cm": length_cm}
        return pk.lock_tooltip(info, rec.step, self.picks.locks)

    def _show_tip(self) -> None:
        try:
            if self.hover is None or self.cur is not None or self.hdrag is not None:
                return
            _QtCore, QtGui, QtWidgets = _qt()
            self.tip = self._tip_text(self.hover)
            QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), self.tip)
            STATS["tip"] = self.tip
        except Exception:
            _note(traceback.format_exc())

    def _hide_tip(self) -> None:
        try:
            if self.tip_timer is not None:
                self.tip_timer.stop()
            if self.tip:
                _QtCore, _QtGui, QtWidgets = _qt()
                QtWidgets.QToolTip.hideText()
                self.tip = None
        except Exception:
            pass

    # ---- the mouse ----
    def onMouseEvent(self, kwargs):
        t0 = time.perf_counter()
        try:
            used = self._mouse(kwargs["ui_event"])
        except Exception:
            _note(traceback.format_exc())
            raise
        STATS["events"] += 1
        ms = (time.perf_counter() - t0) * 1000.0
        STATS.setdefault("mouse_ms", []).append(ms)
        del STATS["mouse_ms"][:-200]
        return used

    def onMouseDoubleClickEvent(self, kwargs):
        """A double-click on a lock in Select edits it alone. In Edit (the user, 2026-12-09) it edits the lock under the
        mouse straight away, whichever is drawn (hair, mesh or outline: `_lock_at`), no handle picked; Shift adds it to
        the edited locks; on one of several edited locks it edits that one alone (B7' item 12). The mode and the view
        stay (`pk.edit_switch`). In Edit, on empty space (no lock, handle, ring or grip) it leaves the lock as Esc
        does (t172d)."""
        try:
            if not self.passive and self.node is not None and pk.STATE.tool == pk.TOOL_DRAW \
                    and getattr(self, "pen_lock", None) is not None and self.cur is None:
                return _sds().pen_finish(self)     # P3 Pen: a double-click finishes the lock
            if self.passive or self.node is None or pk.STATE.tool != pk.TOOL_POINTS:
                return False
            dev = kwargs["ui_event"].device()
            mx, my = float(dev.mouseX()), float(dev.mouseY())
            LIVE["double_at"] = (time.perf_counter(), mx, my)
            LIVE.pop("last_click", None)    # its two clicks are one gesture: the next click is not "again" (t173 f1)
            M, size = self._matrix()
            lid = self._lock_at(M, size, (mx, my))
            shift = bool(dev.isShiftKey())
            STATS["double"] = {"hit": lid, "step": pk.STATE.step, "shift": shift}
            _trace("double", x=mx, y=my, hit=lid)
            if pk.STATE.step == pk.STEP_EDIT and lid is None and self._edit_hit(M, (mx, my)) is None:
                # t172d (the user, 2026-12-10): a double-click on empty space leaves the lock, as Esc does (Select,
                # the lock still picked; from a lock edited alone, the earlier picks). On a handle, ring or grip: nothing
                self.cur = None
                STATS["double"]["left"] = True
                self._step_event("esc")
                return True
            if pk.STATE.step == pk.STEP_EDIT:
                other = lid is not None and int(lid) not in self.picks.locks
                if other:
                    new = pk.edit_switch(self.picks, lid, add=shift)
                    LIVE.pop("solo_from", None)     # a new lock to edit: Esc goes back to Select with it picked
                    why = "double-click: edit another lock" + (" as well" if shift else "")
                else:
                    # B7' item 12: with several locks, a double-click edits that one alone; Esc brings the others back
                    new = None if shift else pk.solo(LIVE.get("solo_from") or self.picks, lid)
                    if new is not None and not LIVE.get("solo_from"):
                        LIVE["solo_from"] = self.picks.copy()
                    why = "double-click: one lock"
                self.cur = None
                if new is not None:
                    self._write_picks(new, why)
                return True
            self.cur = None
            if lid is not None:
                self._step_event("double", lid)
            # t172: consumed even when it changes nothing: Houdini's own double-click (no selector here, so nothing of
            # ours needs it) picks in the viewport and may change the node selection, which ends the tool
            return True
        except Exception:
            _note(traceback.format_exc())
        return True

    def _ray(self, ui_event):
        np = _np()
        origin, direction = ui_event.ray()
        inv = self.xf.inverted()
        o = origin * inv
        d = direction.multiplyAsDir(inv)
        return np.array(tuple(o), dtype=float), np.array(tuple(d.normalized()), dtype=float)

    def _skin_hit(self, o, d):
        pos, nrm, uvw = hou.Vector3(), hou.Vector3(), hou.Vector3()
        if self.scalp.intersect(hou.Vector3(*map(float, o)), hou.Vector3(*map(float, d)), pos, nrm, uvw) >= 0:
            return _np().array(tuple(pos)), nrm
        return None, None

    def on_skin(self, p):
        np = _np()
        pr, u, v, _dist = self.scalp.nearestPrim(hou.Vector3(*map(float, p)))
        return np.array(tuple(pr.positionAtInterior(u, v))) if pr is not None else np.asarray(p, dtype=float)

    @staticmethod
    def _on_plane(o, d, point, normal):
        np = _np()
        den = float(np.dot(d, normal))
        if abs(den) < 1e-9:
            return None
        return o + d * (float(np.dot(point - o, normal)) / den)

    def _mouse(self, ui_event) -> bool:
        if self.node is None or self.passive:
            return False
        if not _on():
            _defer(_leave_viewer)
            return False
        LIVE["menu_open"] = False
        dev = ui_event.device()
        mx, my = float(dev.mouseX()), float(dev.mouseY())
        self.last_mouse = (mx, my)
        LIVE["last_mouse"] = (mx, my)
        reason = ui_event.reason()
        left = bool(dev.isLeftButton())
        if _cap().on(self.node):
            return _cap().mouse(self, ui_event)
        if pk.STATE.tool == pk.TOOL_DRAW:
            o, d = self._ray(ui_event)
            return self._mouse_draw(dev, left, mx, my, o, d)
        if self.hdrag is not None:
            if self.cur is not None:
                self.cur = None                  # the press went to Houdini's handle after all
            return False
        M, size = self._matrix()
        picked = reason == hou.uiEventReason.Picked
        if self.cur is None and not left:
            self._set_hover(self._hover_target(M, size, (mx, my)))
            if self.hover is not None and self.tip_timer is not None:
                self.tip_timer.start(int(pk.HOVER_DELAY_S * 1000))
            return False
        if self.cur is None:
            why = _keep_selected(self.node)
            _trace("press", x=mx, y=my, ended=why)
            if why:
                _end(why)
                return False
            if self._double_press(mx, my):
                return True
            if self.stale or self.picks_stale:
                self.refresh(view=False)
                _defer(self._view_if_due)       # a press Houdini's handle takes never reaches `_release`
            self._hide_tip()
            used = self._press(dev, mx, my, M, size, ui_event)
            if picked:                              # press and release as one event (t81 r11): a whole click
                if self.cur is not None:
                    self._release(mx, my, M, size)
                return used
            return used
        c = self.cur
        c["events"] += 1
        if c["kind"] == pk.GESTURE_CANCELLED:
            # Esc dropped this gesture: the button still held does nothing (t97 s-f 5: it started a box)
            if pk.gesture_over(left, picked, reason == hou.uiEventReason.Changed):
                self.cur = None
                STATS["drags"].append(c)
                del STATS["drags"][:-100]
                self._place_handle_soon()
                if self.stale or self.picks_stale:
                    _defer(self.refresh)
            return True
        if not c["moved"] and pk.is_drag(c["press_px"], (mx, my)):
            c["moved"] = True
            self._drag_start(c, M)
        if c["moved"]:
            o, d = self._ray(ui_event)
            # t199 OL1: the release event's tick computes the last value, but writes nothing live (`_live_write`)
            c["releasing"] = not left or picked or reason == hou.uiEventReason.Changed
            self._drag(c, mx, my, o, d, M)
        if not left or picked or reason == hou.uiEventReason.Changed:
            self._release(mx, my, M, size)
        return True

    def _double_press(self, mx: float, my: float) -> bool:
        """t172: a press within DOUBLE_PRESS_S and DOUBLE_PRESS_PX of a double-click is that double-click's (Houdini
        may send the second press again after `onMouseDoubleClickEvent`): consumed as nothing, so it is not left to
        Houdini (in Edit a press on no handle is) and does not undo what the double-click did."""
        at = LIVE.get("double_at")
        if not at or time.perf_counter() - at[0] > DOUBLE_PRESS_S:
            return False
        if abs(mx - at[1]) > DOUBLE_PRESS_PX or abs(my - at[2]) > DOUBLE_PRESS_PX:
            return False
        if pk.STATE.step == pk.STEP_EDIT and self._edit_hit(self._matrix()[0], (mx, my)) is not None:
            return False                    # a handle, ring or grip: the artist's next gesture, not the double-click's
        self.cur = {"kind": pk.GESTURE_CANCELLED, "t0": time.perf_counter(), "events": 0, "moved": False,
                    "press_px": (mx, my), "step": pk.STATE.step, "after_double": True}
        _trace("double_press", x=mx, y=my)
        return True

    def _press(self, dev, mx, my, M, size, ui_event) -> bool:
        """Starts our gesture. Returns whether the event is ours: a press on empty space in Edit is left to
        Houdini's handle (it takes the drag when the press is on it; `hdrag` then drops ours)."""
        rec = pk.STATE
        mouse = (mx, my)
        c = {"t0": time.perf_counter(), "events": 0, "moved": False, "press_px": mouse, "shift": bool(dev.isShiftKey()),
             "ctrl": bool(dev.isCtrlKey()), "step": rec.step}
        o, d = self._ray(ui_event)
        c["ray"] = (o, d)
        if rec.step == pk.STEP_EDIT:
            arm = self._arm_hit(M, mouse)
            if arm is not None:
                lid, k, side = arm
                tip = _np().asarray(self.worlds()[lid][k], float) + self.locks[lid]["arms"][k][3 * side:3 * side + 3]
                c.update(kind="arm", hit=arm, tip0=tip, alt=bool(dev.isAltKey()))
                self.cur = c
                return True
            got = self._edit_hit(M, mouse)
            if got is not None and got[0] == "handle":
                c.update(kind="disc", hit=got[1])
                self.cur = c
                return True
            if got is not None and got[0] == "ring":
                c.update(kind="tilt", hit=got[1], angle=0.0, raw=0.0)
                self.cur = c
                return True
            if got is not None and got[0] == "grip":
                lid, k, which, _sign = got[1]
                c.update(kind="section", hit=(lid, k), which=which, factor=1.0)
                self.cur = c
                return True
            if pk.drag_mode(rec.mode, rec.held) == "redraw" and self.order:
                c.update(kind="space", redraw=True)
                self.cur = c
                return True
            c.update(kind="space")
            self.cur = c
            return self._section_mode()     # Section: a drag anywhere is ours; else Houdini's xform handle may take it
        c.update(kind="space")
        self.cur = c
        return True

    def _drag_start(self, c, M) -> None:
        """The press became a drag: a disc moves (or redraws), the ring turns, empty space boxes."""
        if self._section_mode() and c["kind"] in ("disc", "space") and not c.get("redraw"):
            self._section_start(c)
            return
        if c["kind"] == "disc":
            lid, k = c["hit"]
            if pk.drag_mode(pk.STATE.mode, pk.STATE.held) == "redraw":
                c.update(kind="redraw", lock=lid)
                self._redraw_start(c, lid, k == 0)
                return
            new, moved = pk.drag_targets(self.picks, lid, k, self.counts())
            if new != self.picks:
                c["new_picks"] = new        # written with the move at release: one undo step (t97 nit 6)
            c.update(kind="move", lock=lid, k=k, moved_handles=moved, start={i: self.locks[i]["world"].copy()
                                                                            for i in self.order},
                     normal=c["ray"][1].copy())
            self._carry_start(c, [j for j in moved if j in self.locks])
            if self.handle is not None:
                with hou.undos.disabler():
                    self.handle.show(False)
        elif c["kind"] == "section":
            s, _w, _z = pv.project([self._section_centre(*c["hit"])], M)
            c["centre_px"] = tuple(s[0])
            self._carry_section_start(c, [i for i, _k in self.picks.handle_list()])
        elif c["kind"] == "tilt":
            np = _np()
            lid, k = c["hit"]
            p = self.worlds()[lid][k]
            s, _w, _z = pv.project([p], M)
            c["centre_px"] = tuple(s[0])
            t, _a = self._frame_at(lid, k)
            vp = self.scene_viewer.curViewport()
            ahead = vp.mapToWorld(vp.size()[2] * 0.5, vp.size()[3] * 0.5)[0]
            view_dir = np.array(tuple(ahead.multiplyAsDir(self.xf.inverted())))
            c["sign"] = pv.tilt_sign(t, view_dir)
            c["last_px"] = c["press_px"]
            self._carry_section_start(c, [i for i, _k in self.picks.handle_list()])
        elif c["kind"] == "space":
            if c.get("redraw"):
                lid = self._nearest_edited(c["press_px"], M)
                c.update(kind="redraw", lock=lid)
                self._redraw_start(c, lid, False)
            else:
                c["kind"] = "box"

    def _section_start(self, c) -> None:
        """v0.3 B3: a section drag (Section mode, from empty space or a handle): sideways turns the picked handles, Shift
        widens, Ctrl + Shift thickens (`points_keys.section_drag`), weighted onto neighbours by the falloff. From an
        unpicked handle that handle becomes the pick, written with the drag at release (one undo step)."""
        pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
        lead = None
        if c["kind"] == "disc":
            lid, k = c["hit"]
            lead = (lid, k)
            if (lid, k) not in pairs:
                new = pk.click_handle(self.picks, lid, k, c["shift"] and not c["ctrl"], False)
                c["new_picks"] = new
                pairs = [(i, kk) for i, kk in new.handle_list() if i in self.locks]
        which, _v = pk.section_drag(0.0, c["shift"], c["ctrl"], _ui_scale())
        c.update(kind="sdrag", which=which, value=0.0 if which == "tilt" else 1.0, pairs=pairs)
        # v0.3 note 8: the tilt's sign follows the view (a handle's tangent against the camera), so the part of the
        # section the viewer watches turns the way the mouse goes, from the root side, the tip side or side-on. ONE sign
        # a lock for the drag (`points_keys.lock_tilt_signs`): the handle dragged from, else the lock's first picked;
        # each handle's own sign twisted the lock under a falloff (083's rerun, s17)
        c["view"] = self._view_dirs()
        own = {(i, k): self._section_sign(i, k, c["view"]) for i, k in pairs} if which == "tilt" else {}
        c["lock_signs"] = pk.lock_tilt_signs(pairs, own, lead)
        self.tilt_signs = {(i, k): c["lock_signs"][i] for i, k in pairs if i in c["lock_signs"]}
        if not pairs:
            _say("MONO Grooming: pick handles first (click a disc, Ctrl + A all)")
        self._carry_section_start(c, [i for i, _k in pairs])

    def _view_dirs(self):
        """(look, up, right) of the viewport's camera in the node's space (from its centre pixel: perspective or not)."""
        np = _np()
        vp = self.scene_viewer.curViewport()
        w, h = vp.size()[2], vp.size()[3]
        inv = self.xf.inverted()

        def at(x, y):
            d, o = vp.mapToWorld(x, y)
            return np.array(tuple((o + d).__mul__(inv))), np.array(tuple(d.multiplyAsDir(inv)))
        c, look = at(w * 0.5, h * 0.5)
        r, _ = at(w * 0.5 + 100.0, h * 0.5)
        u, _ = at(w * 0.5, h * 0.5 + 100.0)
        return look, u - c, r - c

    def _section_sign(self, lid, k, view) -> float:
        t, _a = self._frame_at(lid, k)
        return pv.section_tilt_sign(t, *view) if view is not None else 1.0

    def _nearest_edited(self, mouse, M):
        np = _np()
        best, got = np.inf, self.order[0]
        for lid in self.order:
            s, w, _z = pv.project(self.worlds()[lid], M)
            d = np.hypot(s[:, 0] - mouse[0], s[:, 1] - mouse[1])
            d[w <= 0] = np.inf
            if d.min() < best:
                best, got = float(d.min()), lid
        return got

    def _redraw_start(self, c, lid, from_root: bool) -> None:
        o, d = c["ray"]
        root = self.locks[lid]["world"][0]
        if from_root:
            first = root.copy()                     # from the root handle: the root stays
        else:
            first, _n = self._skin_hit(o, d)        # from the skin: the root moves there
            if first is None:
                first = self._on_plane(o, d, root, d)
        c.update(stroke=[first] if first is not None else [], last_px=c["press_px"], plane=root, normal=d.copy())

    def _drag(self, c, mx, my, o, d, M) -> None:
        kind = c["kind"]
        if kind == "arm":
            self._arm_drag(c, o, d)
        elif kind == "move":
            self._drag_move(c, o, d)
        elif kind == "tilt":
            raw = pv.dial_degrees(c["centre_px"], c["press_px"], (mx, my))
            c["raw"] = pv.unwrap_degrees(c["raw"], raw)
            deg = pk.snap_tilt_deg(c["raw"], bool(_qt_ctrl()))
            c["angle"] = deg * c["sign"]
            self.tilt_preview = _np().radians(c["angle"])
            self.ring_key = None
            self._carry_section(c, "tilt", self._picked_by(float(self.tilt_preview)))
            self._redraw_viewport()
            self.queue_show()
        elif kind == "sdrag":
            if not c["pairs"]:
                return
            ctrl = c["ctrl"] if c["which"] != "tilt" else bool(_qt_ctrl())    # Ctrl snaps the tilt, live
            which, value = pk.section_drag(mx - c["press_px"][0], c["which"] != "tilt", c["which"] == "thick" or
                                           (c["which"] == "tilt" and ctrl), _ui_scale())
            c["value"] = value
            if which == "tilt":
                self.tilt_preview = _np().radians(value)
            else:
                self.section_preview = (which, value)
            self.ring_key = None
            shown = value * next(iter(self.tilt_signs.values())) if which == "tilt" and self.tilt_signs else value
            self._show_tip_now(pk.section_tag(
                which, shown, len(c["pairs"]), pk.STATE.falloff,
                tip=None if which == "tilt" else self._tip_now(which, value, c["pairs"])))
            self._live_section(c)
            if c.get("carry") is not None:
                self._carry_section(c, which, self._section_by(c, value)[0])
            self._redraw_viewport()
            self.queue_show()
        elif kind == "section":
            c["factor"] = pv.section_factor(c["centre_px"], c["press_px"], (mx, my), bool(_qt_ctrl()))
            self.section_preview = (c["which"], c["factor"])
            self.ring_key = None
            self._carry_section(c, c["which"], self._picked_by(c["factor"]))
            self._redraw_viewport()
            self.queue_show()
        elif kind == "redraw":
            if not c["stroke"]:
                return
            lx, ly = c["last_px"]
            if ((mx - lx) ** 2 + (my - ly) ** 2) ** 0.5 < pk.STROKE_STEP_PX:
                return
            p = self._on_plane(o, d, c["plane"], c["normal"])
            if p is not None:
                c["stroke"].append(p)
                c["last_px"] = (mx, my)
                self.redraw(stroke=c["stroke"])
        elif kind == "box":
            x0, y0 = c["press_px"]
            self.box = (x0, y0, mx, my)
            self._draw_box()
            self._redraw_viewport()

    def _carry_start(self, c: dict, ids: list) -> None:
        """Bind the dragged locks once (`grooming_carry.DragPreview`), so each tick draws them on the new spine with no
        cook: a lock on screen as hair by its own strands (t232: the node leaves them out from the first tick to the
        release), any other by its outline. With Live hair on the real hair follows: no strands of ours."""
        if not ids or self.node is None:
            return
        t0 = time.perf_counter()
        try:
            from apps.houdini import grooming_carry
            c["carry"] = grooming_carry.DragPreview(self.node, ids, strands=False if pk.STATE.live_hair else None)
        except Exception:
            _note(traceback.format_exc())
            return
        STATS["carry_bind_s"] = round(time.perf_counter() - t0, 4)

    def _carry_tick(self, c: dict) -> None:
        dp = c.get("carry")
        if dp is None:
            return
        t0 = time.perf_counter()
        try:
            spines = {j: self._preview_spine(self.locks[j], w) for j, w in self.preview.items()
                      if j in dp.locks and j in self.locks}
            if dp.hair is None or set(dp.locks) - dp.hair.locks:     # else the spine line is drawn already
                lines, faces = dp.geometry(spines)
                self.d_carry_lines.setGeometry(lines)
                self.d_carry_faces.setGeometry(faces)
            if dp.hair is not None:
                still = {j for j, w in self.preview.items() if j in self.locks and
                         not _np().any(w[0] != self.locks[j]["world"][0])}
                self._carry_hair(dp, spines=spines, hold=still)
        except Exception:
            _note(traceback.format_exc())
            self._carry_clear(c)
            return
        STATS.setdefault("carry_ticks", []).append(round(time.perf_counter() - t0, 4))
        del STATS["carry_ticks"][:-200]

    def _carry_hair(self, dp, **move) -> None:
        """The carried hair of this tick, drawn by a SimpleDrawable (it keeps the strands' widths, colours and
        materials); on the first tick the node leaves those locks' hair out, after ours is there."""
        g = dp.hair.geometry(**move)
        d = self.d_carry_hair
        first = d is None
        if first:
            d = hou.SimpleDrawable(self.scene_viewer, g, STATE.replace(":", "_") + "_carry_hair")
            d.setDisplayMode(hou.drawableDisplayMode.CurrentViewportMode)
            d.setTransform(self.xf)
            d.enable(True)
            self.d_carry_hair = d
        else:
            d.setGeometry(g)
        d.show(True)
        if first:
            self.carry_hides = set(dp.hair.locks)
            _ga().set_carried(self.node, sorted(self.carry_hides))
            STATS["carry_hair"] = {"locks": sorted(dp.hair.locks), "strands": dp.hair.strands,
                                   "points": len(dp.hair.P), "one_in": dp.hair.one_in}

    def _picked_by(self, value: float) -> dict:
        """{lock: {handle: value}} of the picked handles, as a ring or grip drag writes them."""
        by: dict = {}
        for i, k in self.picks.handle_list():
            if i in self.locks:
                by.setdefault(i, {})[k] = value
        return by

    def _carry_section_start(self, c: dict, ids: list) -> None:
        """A tilt / width / depth drag: the locks on screen as hair are carried; with none of them (Mesh, Guides) the
        drag shows what it did before."""
        self._carry_start(c, [i for i in dict.fromkeys(ids) if i in self.locks])
        if c.get("carry") is not None and c["carry"].hair is None:
            c.pop("carry")

    def _carry_section(self, c: dict, which: str, by: dict) -> None:
        """One tick of it: `by` {lock: {handle: radians added | multiplier}} as the release will write it, read between
        the handles as the network reads it, turns the carried hair about its spine or scales it across."""
        dp = c.get("carry")
        if dp is None:
            return
        t0 = time.perf_counter()
        try:
            from apps.houdini import grooming_carry
            self._carry_hair(dp, **grooming_carry.section_move(dp, self.locks, which, by, self._tips_only(
                [(i, k) for i, ks in by.items() for k in ks])))
        except Exception:
            _note(traceback.format_exc())
            self._carry_clear(c)
            return
        STATS.setdefault("carry_ticks", []).append(round(time.perf_counter() - t0, 4))
        del STATS["carry_ticks"][:-200]

    def _carry_clear(self, c: dict | None) -> None:
        if c is not None:
            c.pop("carry", None)
        if self.carry_hides:
            # the node's own hair first (cooked: new after a release, as it was after Esc), then ours goes
            self.carry_hides = set()
            try:
                from apps.houdini import grooming_carry
                if self.node is not None:
                    grooming_carry.show_again(self.node)
            except Exception:
                _note(traceback.format_exc())
        if self.d_carry_hair is not None:
            try:
                self.d_carry_hair.show(False)
                self.d_carry_hair.enable(False)
            except hou.Error:
                pass
            self.d_carry_hair = None
        if self.drawables:
            self.d_carry_lines.setGeometry(hou.Geometry())
            self.d_carry_faces.setGeometry(hou.Geometry())

    def _live_mesh(self, rec: dict, worlds: dict) -> None:
        """B7' item 14 (the user: no visible delay in mesh-only view): while every edited lock is drawn as its mesh, a
        drag writes the handles with undo off and cooks, so the made mesh follows the drag (it is made from the spine
        and section: no hair grows in that view). The data before the drag is kept in `rec["data0"]` and put back
        before the release's write, which is the one undo step. Never in a view that draws hair (unless Live hair).
        t163 (the user, 2026-12-09: a handle drag stutters in Mesh display, smooth in Hair): a drag holding the carried
        preview (`_carry_start`: the made outline and the spine follow it at ~2-6 ms a tick) writes nothing until the
        release, in Mesh display as in Hair. A live tick cooked the groom (~0.1 s on Helen, the made mesh of every
        lock); Live hair still asks for it."""
        if rec.get("carry") is not None and not pk.STATE.live_hair:
            return
        if worlds:
            self._live_write(rec, list(worlds), lambda: self._set_points({i: w.copy() for i, w in worlds.items()},
                                                                         "move"))

    def _live_write(self, rec: dict, ids: list, write, relative: bool = False) -> None:
        """One live tick of a drag (`_live_mesh`; v0.3 note 7: Section drags too): `write()` with undo off, then a
        cook, at most every LIVE_MESH_S. In a view of meshes only, or anywhere with Live hair on (`pk.STATE.live_hair`,
        the menu). A `relative` write (a tilt added, a width multiplied) starts each tick from the data before the
        drag, so ticks do not pile up."""
        if not ids or self.node is None:
            return
        if rec.get("releasing") and "data0" in rec:
            return      # t199 OL1: the release puts data0 back before its one write: a live write now is thrown away
        now = time.perf_counter()
        if now - rec.get("live_at", -1e9) < LIVE_MESH_S:
            return
        if "live_mesh" not in rec:
            rec["live_mesh"] = bool(pk.STATE.live_hair or _ga().shown_as_mesh(self.node, list(ids)))
        if not rec["live_mesh"]:
            return
        parm = self.node.parm(config.DATA_PARM)
        if "data0" not in rec:
            rec["data0"] = parm.unexpandedString()
            # t169 round 2: the dragged locks grow as a slider drag's do (fewer points a strand, the first tick's
            # automatic roots kept); `_live_back` ends it, so the release grows them in full
            light = getattr(_ga(), "set_drag_preview", None)
            if light is not None:
                try:
                    light(self.node, [int(i) for i in ids], 1.0)
                    rec["drag_ids"] = list(ids)
                except Exception:
                    _note(traceback.format_exc())
        t0 = time.perf_counter()
        self.writing = True
        try:
            live = getattr(_ga(), "live_writes", None)
            with hou.undos.disabler(), (live() if live is not None else _Nothing()):
                if relative:                    # t160: a tick splits nothing; the release's write does, once
                    parm.set(rec["data0"])
                write()
            self.node.cook()
        except Exception:
            _note(traceback.format_exc())
        finally:
            self.writing = False
        rec["live_at"] = time.perf_counter()
        STATS.setdefault("live_ticks", []).append(round(time.perf_counter() - t0, 4))
        del STATS["live_ticks"][:-200]

    def _live_back(self, rec: dict | None) -> None:
        """The data as it was before a live drag (undo off), before its one undo step or when it is cancelled."""
        if rec and rec.pop("drag_ids", None) is not None and self.node is not None:
            light = getattr(_ga(), "set_drag_preview", None)
            if light is not None:
                try:
                    light(self.node, None)
                except Exception:
                    _note(traceback.format_exc())
        if not rec or "data0" not in rec or self.node is None:
            return
        self.writing = True
        try:
            with hou.undos.disabler():
                self.node.parm(config.DATA_PARM).set(rec.pop("data0"))
        finally:
            self.writing = False

    def _drag_move(self, c, o, d) -> None:
        lid, k = c["lock"], c["k"]
        startp = c["start"][lid][k]
        if k == 0:
            new, _n = self._skin_hit(o, d)        # a ray that misses the skin leaves the root where it was
            if new is None:
                c["missed_skin"] = c.get("missed_skin", 0) + 1
        else:
            new = self._on_plane(o, d, startp, c["normal"])
        if new is None:
            return
        delta = new - startp
        roots = {}
        for j, ks in c["moved_handles"].items():
            if j not in c["start"]:
                continue
            w = c["start"][j].copy()
            for kk in ks:
                if (j, kk) == (lid, k):
                    w[kk] = new
                else:
                    w[kk] = w[kk] + delta
                if kk == 0:
                    w[0] = w[0] if (j, kk) == (lid, k) else self.on_skin(w[0])
                    roots[j] = tuple(map(float, w[0]))
            self.preview[j] = w
        c["roots"] = roots
        self._carry_tick(c)
        self.redraw()
        self._live_mesh(c, {i: w for i, w in self.preview.items()})

    def _release(self, mx, my, M, size) -> None:
        c, self.cur = self.cur, None
        if c is None:
            return
        c["drag_s"] = time.perf_counter() - c["t0"]
        kind = c["kind"]
        self.releasing = c          # what the drag drew stays until the write has cooked (`redraw` clears it else)
        try:
            if not c["moved"]:
                self._click(c, mx, my, M, size)
            elif kind == "move":
                worlds = {i: w for i, w in self.preview.items()}
                self._live_back(c)
                new = c.pop("new_picks", None)
                if worlds or new is not None:
                    # an unpicked handle dragged: its pick and its move are ONE undo step (t97 nit 6)
                    with hou.undos.group(config.UNDO_SPINE["move"]):
                        if new is not None:
                            self._write_picks(new, "drag an unpicked handle")
                            c["picked"] = repr(new)
                        if worlds:
                            c["result"] = self._write("move", lambda: self._set_points(worlds, "move"), c)
                else:
                    self.redraw()
            elif kind == "arm":
                self._arm_release(c)
            elif kind == "sdrag":
                self._section_release(c)
            elif kind == "tilt":
                self._tilt_release(c)
            elif kind == "section":
                f = float(c.get("factor", 1.0))
                if abs(f - 1.0) > 1e-3:
                    c["result"] = self.set_section(c["which"], f, mul=True)
            elif kind == "redraw":
                np = _np()
                if len(c.get("stroke") or []) >= 2:
                    stroke = np.array(c["stroke"]).tolist()
                    lid = c["lock"]
                    c["result"] = self._write("redraw", lambda: _ga().redraw_lock(self.node, lid, stroke), c)
                if pk.STATE.held == "redraw":
                    pk.update(held="")              # the strip armed it for that one drag
                self.redraw()
            elif kind == "box":
                self._box_release(c)
        finally:
            self.releasing = None
            self._view_if_due()
            self._carry_clear(c)
            self.preview = {}
            self.tilt_preview = 0.0
            self.tilt_signs = {}
            self.section_preview = None
            self.box = None
            self._draw_box()
            self.redraw()
            self._place_handle_soon()
            for key in ("ray", "start", "normal", "plane"):
                c.pop(key, None)
            if "stroke" in c:
                c["stroke"] = [list(map(float, p)) for p in c["stroke"] if p is not None]
            STATS["drags"].append(c)
            del STATS["drags"][:-100]

    def _view_if_due(self) -> None:
        """The view a press's refresh left out (`refresh(view=False)`), unless a pick wrote it since."""
        if not self.view_due or self.node is None or self.cur is not None:
            return
        self.view_due = False
        try:
            self._apply_view()
        except Exception:
            _note(traceback.format_exc())

    def _click(self, c, mx, my, M, size) -> None:
        """A click without a drag: a disc picks that handle; hair picks a lock (Select), says Esc (another lock in
        Edit) or drops the picked handles (Edit, a plain click on an edited lock or empty space)."""
        rec = pk.STATE
        shift, ctrl = c["shift"], c["ctrl"]
        if c["kind"] == "arm":
            return                                  # t250: a click on an arm's tip changes nothing
        if c["kind"] == "disc":
            lid, k = c["hit"]
            new = pk.click_handle(self.picks, lid, k, shift, ctrl)
            STATS["clicks"].append({"on_handle": [lid, k], "picks": repr(new)})
            self._write_picks(new, "click a handle")
            return
        if c["kind"] in ("tilt", "section"):
            return
        if rec.step == pk.STEP_EDIT and self._gizmo_near(M, (mx, my)):
            STATS["clicks"].append({"gizmo": True, "at": (mx, my)})
            return                          # a click on Houdini's handle, which did not take it
        if rec.step == pk.STEP_EDIT and ctrl and not shift and self.order and self._insert_at(M, size, (mx, my), c):
            return                          # note 28: Ctrl + click on a picked lock's guide inserts a handle there
        hit = self._lock_at(M, size, (mx, my), click=True)
        new, message = pk.click_lock(rec.step, self.picks, hit, shift, ctrl)
        STATS["clicks"].append({"hit": hit, "through": bool(pk.STATE.through), "step": rec.step, "shift": shift,
                                "ctrl": ctrl,
                                "before": repr(self.picks), "after": repr(new), "message": message})
        del STATS["clicks"][:-50]
        if message:
            _say("MONO Grooming: " + message)
            self._show_tip_now(f"{self.names.get(hit, '')}\n{message}".strip())
        self._write_picks(new, "click")
        last = LIVE.get("last_click")
        if last is not None:                # what this click left: a click again walks only while it is unchanged
            last["picks"], last["step"] = self.picks.copy(), rec.step

    def _insert_at(self, M, size, mouse, c) -> bool:
        """Note 28: a handle inserted where a picked lock's guide is nearest the mouse (within HAIR_PICK_PX); the new
        handle picked, the others dropped. False when no guide is that near (the click goes on as a pick)."""
        W = self.worlds()
        lines = {i: self._preview_spine(self.locks[i], W[i]) for i in self.order}
        lid, point, _d = pv.nearest_spine_point(lines, M, mouse, pk.HAIR_PICK_PX * _ui_scale(), size)
        if lid is None:
            return False
        ga = _ga()
        node = self.node
        # one undo step with the pick of the new handle (075's check: "Pick handles" came apart as a second step)
        with hou.undos.group(config.UNDO_SPINE["insert"]):
            res = self._write("insert", lambda: ga.insert_handle(node, lid, point=[float(x) for x in point]), c)
            STATS["clicks"].append({"insert": [lid, None if res is None else res.get("index")]})
            if res:
                self._write_picks(pk.Picks(list(self.picks.locks), {lid: [int(res["index"])]}), "insert a handle")
        return True

    def _remove_picked_handles(self, c) -> bool:
        """Note 28: Del in Edit with handles picked removes them (the root and tip stay); False when no handle is
        picked (Del then removes the picked locks as before)."""
        picked = {i: [k for k in ks] for i, ks in self.picks.handles.items() if ks and i in self.picks.locks}
        if pk.STATE.step != pk.STEP_EDIT or not picked:
            return False
        ga = _ga()
        node = self.node
        with hou.undos.group(config.UNDO_SPINE["remove_handles"]):    # one undo step with the pick dropped
            res = self._write("remove_handles", lambda: ga.remove_handles(node, picked), c)
            if res:
                self._write_picks(pk.Picks(list(self.picks.locks)), "remove handles")
        return True

    def _show_tip_now(self, text: str) -> None:
        try:
            _QtCore, QtGui, QtWidgets = _qt()
            QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), text)
            self.tip = text
        except Exception:
            pass

    def _box_release(self, c) -> None:
        M, size = self._matrix()
        x0, y0 = c["press_px"]
        x1, y1 = self.last_mouse or c["press_px"]
        box = (x0, y0, x1, y1)
        if pk.STATE.step == pk.STEP_EDIT:
            hits = pk.box_handles(pv.screen_handles(self.worlds(), M), box)
        elif self.smesh is not None and len(self.smesh):
            # B7': the locks drawn in the box, only those seen unless Pick through is on
            hits = self.smesh.box(M, box, through=bool(pk.STATE.through),
                                  step=pv.BOX_STEP_PX * _ui_scale())
        else:
            spines = {i: r["P"] for i, r in self.spines.items()}
            hits = pk.box_locks(pv.screen_spines(spines, M, size), box)
        new = pk.box_pick(pk.STATE.step, self.picks, hits, c["shift"], c["ctrl"])
        c.update(box=box, hits=[list(h) if isinstance(h, tuple) else h for h in hits], picks=repr(new))
        self._write_picks(new, "box")

    def _tilt_release(self, c) -> None:
        import math
        deg = float(c.get("angle", 0.0))
        pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
        c["degrees"] = deg
        if abs(deg) < 1e-3 or not pairs:
            return
        rad = math.radians(deg)
        tilts: dict = {}
        for i, k in pairs:
            tilts.setdefault(i, {})[k] = rad
        c["tilts"] = {str(i): v for i, v in tilts.items()}
        c["result"] = self._write("tilt", lambda: _ga().set_tilt(self.node, tilts, add=True), c)
        STATS["tilts"] = (STATS["tilts"] + [{"deg": deg, "pairs": pairs}])[-30:]

    def _section_by(self, c, value: float):
        """{lock: {handle: radians added | multiplier}} a section drag at `value` writes: the picked handles' own, x the
        falloff's weight on their neighbours (tilt signed by the view, one sign a lock: `lock_tilt_signs`); and the
        weights."""
        import math
        which = c["which"]
        if "weights_raw" not in c:
            c["weights_raw"] = pk.falloff_weights(c.get("pairs") or [], {i: len(self.worlds()[i]) for i in self.order},
                                                  0 if which != "tilt" and self._tips_only(c.get("pairs") or [])
                                                  else pk.STATE.falloff)
        weights = c["weights_raw"]
        by: dict = {}
        for (i, k), w in weights.items():
            if which == "tilt":
                sign = (c.get("lock_signs") or {}).get(i) or self.tilt_signs.get((i, k)) or \
                    self._section_sign(i, k, c.get("view"))
                by.setdefault(i, {})[k] = math.radians(value) * w * sign
            else:
                by.setdefault(i, {})[k] = value ** w
        return by, weights

    def _live_section(self, c) -> None:
        """v0.3 note 7: a Section drag updates the made mesh live in a mesh view (and the hair with Live hair on), as
        the T / R / E handle does (`_live_write`, relative: each tick from the data before the drag)."""
        which, value = c["which"], float(c.get("value", 0.0 if c["which"] == "tilt" else 1.0))
        if not c.get("pairs"):
            return
        by, _w = self._section_by(c, value)
        ga = _ga()
        ids = sorted({i for i, _k in c["pairs"]})
        if which == "tilt":
            self._live_write(c, ids, lambda: ga.set_tilt(self.node, by, add=True), relative=True)
        else:
            self._live_write(c, ids, lambda: self._write_section(by, which, mul=True), relative=True)

    def _section_release(self, c) -> None:
        """A section drag's ONE undo step: the tilt added (or width / thickness multiplied) on the picked handles, x the
        falloff's weight on their neighbours; with the pick of an unpicked handle it was started from."""
        self._hide_tip()
        self._live_back(c)                          # the data before the drag, then the one undo step
        pairs = c.get("pairs") or []
        which, value = c["which"], float(c.get("value", 0.0 if c["which"] == "tilt" else 1.0))
        still = abs(value) < 1e-3 if which == "tilt" else abs(value - 1.0) < 1e-3
        new = c.pop("new_picks", None)
        if not pairs or (still and new is None):
            return
        by, weights = self._section_by(c, value)
        c.update(weights={f"{i},{k}": round(w, 3) for (i, k), w in weights.items()}, degrees=value)
        c["signs"] = {f"{i},{k}": s for (i, k), s in self.tilt_signs.items()}

        def go():
            with hou.undos.group(config.UNDO_SPINE["tilt" if which == "tilt" else which]):
                if new is not None:
                    self._write_picks(new, "section drag from an unpicked handle")
                if still:
                    return {"locks": [], "message": ""}
                if which == "tilt":
                    return _ga().set_tilt(self.node, by, add=True)
                return self._write_section(by, which, mul=True)
        c["result"] = self._write("tilt" if which == "tilt" else which, go, c)
        STATS["tilts"] = (STATS["tilts"] + [{"deg": value, "which": which, "pairs": pairs,
                                              "falloff": pk.STATE.falloff}])[-30:]

    def _set_points(self, worlds: dict, step: str = "move") -> dict:
        """The handles after a move, ONE undo step: a lock of the mesh by its root frame with the handles that did
        not move kept exactly (a moved root on the skin off the stored one must not read as moved again), a drawn
        lock in the node's space."""
        from tools.fx.grooming import logic
        np = _np()
        ga = _ga()
        frame, points = {}, {}
        for lid, w in worlds.items():
            lk = self.locks[lid]
            if lk["drawn"]:
                points[lid] = np.asarray(w).tolist()
                continue
            H = lk["frame"].copy()
            moved = np.linalg.norm(np.asarray(w) - lk["world"], axis=1) > 0.0
            if moved.any():
                H[moved] = logic.world_to_frame(np.asarray(w)[moved], lk["origin"], lk["axes"])
            frame[lid] = H.tolist()
        if frame and points:
            with hou.undos.group(config.UNDO_SPINE[step]):
                a = ga.set_points(self.node, frame, space="frame", step=step)
                b = ga.set_points(self.node, points, space="points", step=step)
            return {"locks": a["locks"] + b["locks"], "roots_moved": a["roots_moved"] + b["roots_moved"],
                    "message": a["message"] + "; " + b["message"]}
        if frame:
            return ga.set_points(self.node, frame, space="frame", step=step)
        return ga.set_points(self.node, points, space="points", step=step)

    def reset_handles(self, what: str) -> dict | None:
        """B7': Reset tilt ("tilt": the picked handles' tilt back to 0) or their width and thickness ("section": x 1),
        one undo step, from the strip's button or the right-click menu (the lead's call: one click, not typing 0)."""
        pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
        if not pairs:
            _say("MONO Grooming: pick handles first (click a disc, Ctrl + A all)")
            return None
        by: dict = {}
        for i, k in pairs:
            by.setdefault(i, {})[k] = 0.0 if what == "tilt" else 1.0
        c = {"kind": "reset_" + what, "pairs": pairs}
        if what == "tilt":
            res = self._write("tilt", lambda: _ga().set_tilt(self.node, by), c)
        else:
            def go():
                with hou.undos.group("MONO Grooming: Reset width and depth"):
                    tips = {i: None for i, k in pairs if self._tips_only([(i, k)])}     # t225: the card's own tip
                    body = {i: {k: 1.0 for k in ks if not self._tips_only([(i, k)])} for i, ks in by.items()}
                    body = {i: ks for i, ks in body.items() if ks}
                    got = [f(self.node, v, w) for w in ("width", "thick")
                           for f, v in ((_ga().set_section, body), (_ga().set_tip, tips)) if v]
                    locks = sorted({i for g in got for i in g["locks"]})
                return {"locks": locks,
                        "message": ("Tip back to the card's own" if not body else "Width and depth back to x1") if locks
                        else "Width and depth: nothing changed"}
            res = self._write("width", go, c)
        c["result"] = res
        STATS["drags"].append(c)
        return res

    def set_section(self, which: str, value: float, mul: bool = False) -> dict | None:
        """B7': width or thickness x of the picked handles (the strip's field sets, a viewport drag multiplies), one
        undo step."""
        pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
        if not pairs:
            _say("MONO Grooming: pick handles first")
            return None
        by: dict = {}
        for i, k in pairs:
            by.setdefault(i, {})[k] = float(value)
        c = {"kind": "section_" + which, "pairs": pairs, "value": value, "mul": mul}
        c["result"] = self._write(which, lambda: self._write_section(by, which, mul=mul), c)
        STATS["drags"].append(c)
        return c["result"]

    def _write(self, step: str, fn, c: dict | None = None):
        """Run one adapter write (one undo step), then cook (or the panel's hook), then read the handles again."""
        t = time.perf_counter()
        self.writing = True
        try:
            res = fn()
        except Exception as exc:
            _note(traceback.format_exc())
            _say(f"MONO Grooming: {step} refused: {exc}", important=True)
            self.preview = {}
            self.redraw()
            return None
        finally:
            self.writing = False
        write_s = time.perf_counter() - t
        t = time.perf_counter()
        if self.carry_hides:
            _ga().set_carried(self.node, None)      # one cook brings the new hair back; ours stays until `_carry_clear`
        self._cook(res)
        cook_s = time.perf_counter() - t
        self.load()
        if res and res.get("message"):
            _say("MONO Grooming: " + res["message"])
        self.show()
        if c is not None:
            c.update(write_s=write_s, cook_s=cook_s)
        return res

    def _cook(self, res) -> None:
        hook = pk.HOOKS.get("write")
        try:
            if hook is not None:
                hook(self.node, res)
            elif self.node.isDisplayFlagSet():
                self.node.cook()
        except hou.Error:
            pass                       # a cook error stays on the node

    # ---- Houdini's xform handle on the picks ----
    def _place_handle_soon(self) -> None:
        """The handle at the picks once they settle (t91 S2: a pivot sent between quick picks was not the one that
        landed): one deferred placement however many picks came."""
        if self.place_queued:
            return
        self.place_queued = True
        _defer(self._place_handle)

    def _place_handle(self) -> None:
        self.place_queued = False
        if self.handle is None or self.node is None or LIVE.get("state") is not self:
            return
        np = _np()
        try:
            pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
            show = pk.STATE.tool == pk.TOOL_POINTS and pk.STATE.step == pk.STEP_EDIT and bool(pairs) and \
                self.cur is None and self.hdrag is None
            # v0.3 Section (U): the handle stays SHOWN but DISABLED (no draw, no mouse, no key): hidden with show(False),
            # Houdini's own T / R / E found no handle and started its transform tool, which ended Edit points (t110 GUI
            # s14). Shown, T / R / E switch the handle's mode as always, and `_sync_handle_mode` leaves Section.
            on_ring = bool(self.hover and self.hover[0] in ("ring", "grip")) and not self._section_mode()   # T / R / E
            editing = pk.STATE.tool == pk.TOOL_POINTS and pk.STATE.step == pk.STEP_EDIT and self.hdrag is None
            if editing and (self._section_mode() or not show or on_ring):
                # Edit with the handle not wanted where it is (Section, no pick, our drag, a ring under the mouse):
                # parked, never hidden: with no shown handle Houdini's T / R / E start its transform tool, which ended
                # Edit points (t110 GUI s14; T with nothing picked did it in v0.2b already)
                self._park_handle(keep_pivot=on_ring and show and not self._section_mode())
                return
            with hou.undos.disabler():
                if not show or on_ring:
                    if not show:
                        self.pivot_world = None
                    self.handle.show(False)
                    return
                pivot = pv.handle_pivot({i: self.locks[i]["world"] for i in self.order}, pairs)
                self.pivot_world = (np.append(pivot, 1.0) @ self.XF)[:3]
                p = self.pivot_world
                pr = self._handle_rotates(pairs)
                self.pivot_rotate = pr
                values = {"tx": 0.0, "ty": 0.0, "tz": 0.0, "rx": 0.0, "ry": 0.0, "rz": 0.0, "sx": 1.0, "sy": 1.0,
                          "sz": 1.0, "uniform_scale": 1.0, "px": float(p[0]), "py": float(p[1]), "pz": float(p[2]),
                          "pivot_rx": pr[0], "pivot_ry": pr[1], "pivot_rz": pr[2]}
                self.handle.update(True, values=values)
                self.handle.show(True)
                self._handle_enabled()
            STATS["handle"] = (STATS["handle"] + [{"placed": [round(float(x), 6) for x in p],
                                                   "pairs": pairs}])[-30:]
        except Exception:
            _note(traceback.format_exc())

    def _park_handle(self, keep_pivot: bool = False) -> None:
        """Section (U): Houdini's handle SHOWN (picks or not, during a drag too), DISABLED and placed behind the camera,
        where it draws nothing (disabled alone, it drew as a grey ghost over the section ring, t110 GUI). Hidden,
        Houdini's T / R / E would find no handle and start its transform tool (t110 GUI s14)."""
        np = _np()
        if not keep_pivot:
            self.pivot_world = None
        try:
            C = np.array(self.scene_viewer.curViewport().viewTransform().asTupleOfTuples(), dtype=float)
            eye, back = C[3, :3], C[2, :3]          # the camera's position and its +Z (it looks down -Z)
            span = 1.0
            if self.spines:
                allP = np.concatenate([r["P"] for r in self.spines.values()])
                span = max(float(np.linalg.norm(allP.max(0) - allP.min(0))), 1e-3)
            p = eye + back / max(float(np.linalg.norm(back)), 1e-12) * span * 10.0
        except Exception:
            _note(traceback.format_exc())
            p = np.zeros(3)
        with hou.undos.disabler():
            values = {"tx": 0.0, "ty": 0.0, "tz": 0.0, "rx": 0.0, "ry": 0.0, "rz": 0.0, "sx": 1.0, "sy": 1.0,
                      "sz": 1.0, "uniform_scale": 1.0, "px": float(p[0]), "py": float(p[1]), "pz": float(p[2])}
            self.handle.update(True, values=values)
            self.handle.show(True)
            self.handle.disable()           # parked: never drawn, never takes a press or a key of its own
        STATS["handle_parked"] = [round(float(x), 4) for x in p]

    def _handle_enabled(self) -> None:
        """v0.3 Section (U): Houdini's handle stays SHOWN but DISABLED (no draw, no mouse, no key), set after `show`
        (which enables it again: the first build disabled it before and the rotate rings stayed drawn, t110 GUI).
        Hidden with show(False), Houdini's own T / R / E found no handle and started its transform tool, which ended
        Edit points (t110 GUI s14); shown, they switch its mode and `_sync_handle_mode` leaves Section."""
        try:
            if self._section_mode():
                self.handle.disable()
            else:
                self.handle.enable()
        except hou.Error:
            pass
        STATS["handle_enabled"] = (STATS.get("handle_enabled", []) + [not self._section_mode()])[-10:]

    def _handle_axes(self, pairs):
        """B7': the handle's axes (rows, world space) for the orientation in the record (`points_view.orient_axes`):
        World, Local to the lock at the last picked handle, the scalp's normal at that lock's root, or View."""
        np = _np()
        mode = pk.STATE.orient
        if mode == "world" or not pairs:
            return np.eye(3)
        lid, k = pairs[-1]
        XF3 = self.XF[:3, :3]
        if mode == "view":
            try:
                C = np.array(self.scene_viewer.curViewport().viewTransform().asTupleOfTuples(), dtype=float)
                R = pv.orient_axes("view", view_right=C[0, :3], view_up=C[1, :3])
            except Exception:
                _note(traceback.format_exc())
                return np.eye(3)
            return R
        if mode == "local":
            t, a = self._frame_at(lid, k)
            R = pv.orient_axes("local", t, a, self._tilt(lid, k))
        else:
            W = self.worlds()[lid]
            nrm = None
            try:
                pr, _u, _v, _d = self.scalp.nearestPrim(hou.Vector3(*map(float, W[0])))
                if pr is not None:
                    nrm = np.array(tuple(pr.normal()), dtype=float)
            except hou.Error:
                pass
            R = pv.orient_axes("normal", skin_normal=nrm, to_tip=W[-1] - W[0])
        R = R @ XF3                                 # node space -> world (row vectors)
        q, _r = np.linalg.qr(R.T)                   # orthonormal again under a scaled object
        q = q * np.sign(np.diag(_r))
        return q.T

    def _handle_rotates(self, pairs) -> tuple:
        """The xform handle's pivot rotation (degrees, xyz) that turns its axes to `_handle_axes`."""
        R = self._handle_axes(pairs)
        try:
            m = hou.Matrix3(tuple(tuple(float(x) for x in row) for row in R))
            r = m.extractRotates("xyz")
            return (float(r[0]), float(r[1]), float(r[2]))
        except Exception:
            _note(traceback.format_exc())
            return (0.0, 0.0, 0.0)

    def onStateToHandle(self, kwargs):
        if kwargs.get("handle") != HANDLE:
            return
        parms = kwargs["parms"]
        for name, value in (kwargs.get("values") or {}).items():
            if name in parms:
                parms[name] = value
        STATS["handle_parm_names"] = sorted(str(k) for k in parms.keys())
        if all(n in parms for n in ("pivot_rx", "pivot_ry", "pivot_rz")):
            STATS["pivot_rotate"] = {"asked": list(self.pivot_rotate),
                                     "landed": [parms["pivot_rx"], parms["pivot_ry"], parms["pivot_rz"]]}
        if self.pivot_world is not None and all(n in parms for n in ("px", "py", "pz")):
            np = _np()
            landed = np.array([parms["px"], parms["py"], parms["pz"]], dtype=float)
            STATS["pivot_off_cm"] = float(np.linalg.norm(landed - self.pivot_world)) * self.unit

    def onBeginHandleToState(self, kwargs):
        if kwargs.get("handle") != HANDLE or self.node is None:
            return
        self.cur = None
        self._hide_tip()
        pairs = [(i, k) for i, k in self.picks.handle_list() if i in self.locks]
        self.hdrag = {"t0": time.perf_counter(), "base": {i: self.locks[i]["world"].copy() for i in self.order},
                      "pairs": pairs, "events": 0, "mods": [], "worlds": None, "committed": False,
                      "pivot": None if self.pivot_world is None else self.pivot_world.copy(),
                      "cooks0": self.node.cookCount(), "set_mode": self._settings_mode()}
        self._carry_start(self.hdrag, [i for i in dict.fromkeys(i for i, _k in pairs)])   # t163: as a disc drag

    def _settings_mode(self):
        """The mode Houdini's handle is in now (its translate / rotate / scale settings), None when unreadable."""
        if self.handle is None:
            return None
        got = {}
        for name in ("translate", "rotate", "scale"):
            try:
                got[name] = self.handle.settingValue(name)
            except Exception:
                got[name] = None
        return pv.mode_from_settings(got)

    def _handle_matrix(self, parms, pivot):
        """The handle's transform (world space, row vectors) about OUR pivot (the one placed; t91 S2: the handle's
        own could be a stale one), as node space: XF @ M @ XF^-1."""
        np = _np()
        g = parms.get
        trs = g("trs_order", "srt")
        xyz = g("xyz_order", "xyz")
        trs = TRS_ORDERS[int(trs)] if isinstance(trs, (int, float)) and 0 <= int(trs) < 6 else str(trs or "srt")
        xyz = XYZ_ORDERS[int(xyz)] if isinstance(xyz, (int, float)) and 0 <= int(xyz) < 6 else str(xyz or "xyz")
        u = float(g("uniform_scale", 1.0) or 1.0)
        if pivot is None:
            pivot = (g("px", 0.0), g("py", 0.0), g("pz", 0.0))
        # B7': the handle's orientation is its pivot rotation (the xform handle's pivot_rx / _ry / _rz, t100 GUI), the
        # frame the Transform SOP's handle uses
        prot = (g("pivot_rx", 0.0), g("pivot_ry", 0.0), g("pivot_rz", 0.0))
        M = hou.hmath.buildTransform({"translate": (g("tx", 0.0), g("ty", 0.0), g("tz", 0.0)),
                                      "rotate": (g("rx", 0.0), g("ry", 0.0), g("rz", 0.0)),
                                      "scale": (g("sx", 1.0) * u, g("sy", 1.0) * u, g("sz", 1.0) * u),
                                      "pivot": tuple(float(x) for x in pivot),
                                      "pivot_rotate": tuple(float(x or 0.0) for x in prot)},
                                     transform_order=trs, rotate_order=xyz)
        Mw = np.array(M.asTupleOfTuples(), dtype=float)
        return self.XF @ Mw @ self.XFi, Mw

    def onHandleToState(self, kwargs):
        if kwargs.get("handle") != HANDLE or self.node is None:
            return
        t0 = time.perf_counter()
        try:
            if self.hdrag is None:
                self.onBeginHandleToState(kwargs)
            h = self.hdrag
            h["events"] += 1
            if h.get("cancelled"):
                return                              # Esc: this drag writes nothing (t97 nit 2)
            parms = kwargs["parms"]
            mods = list(kwargs.get("mod_parms") or [])
            h["mods"] = sorted(set(h["mods"]) | set(mods))
            reason = kwargs["ui_event"].reason() if kwargs.get("ui_event") is not None else None
            Mn, Mw = self._handle_matrix(parms, h["pivot"])
            mode = pv.drag_mode(h.get("set_mode"), h["mods"])
            if mode and mode != pk.STATE.mode:
                pk.update(mode=mode)
                self.queue_show()
            if pv.is_identity(Mw, 1e-9):
                self.preview, h["worlds"] = {}, None
            else:
                worlds = pv.moved_handles(h["base"], h["pairs"], Mn)
                # a picked root stays on the skin in every mode: the commit puts it there, so the preview does too
                # (t97 should-fix 3: rotate / scale showed the roots 0.34-0.43 cm off where they landed)
                pv.snap_roots(worlds, h["pairs"], self.on_skin, h["base"], 1e-6 / self.unit)   # 1e-6 cm: float noise of the pivot transform
                h["worlds"] = worlds
                self.preview = {i: w.copy() for i, w in worlds.items()}
                self._live_mesh(h, worlds)
            self._carry_tick(h)                     # t163: back at the start too (an empty preview: as bound)
            self.redraw()
            h.setdefault("ms", []).append((time.perf_counter() - t0) * 1000.0)
            h["cooks"] = self.node.cookCount() - h["cooks0"]
            if reason == hou.uiEventReason.Changed:
                self._handle_commit()
        except Exception:
            _note(traceback.format_exc())

    def _handle_commit(self) -> None:
        h = self.hdrag
        if h is None or h["committed"] or h.get("cancelled"):
            return
        h["committed"] = True
        self._live_back(h)
        if not h["worlds"]:
            return                          # the empty begin / end of an M press, or a drag back to the start
        mode = pv.drag_mode(h.get("set_mode"), h["mods"]) or "move"
        worlds = {i: w for i, w in h["worlds"].items()}
        before = list(hou.undos.undoLabels())[:1]
        h["result"] = self._write(mode, lambda: self._set_points(worlds, mode), h)
        h["undo_top"] = list(hou.undos.undoLabels())[:2]
        h["undo_before"] = before

    def onEndHandleToState(self, kwargs):
        if kwargs.get("handle") != HANDLE:
            return
        h, self.hdrag = self.hdrag, None
        if h is not None:
            if not h["committed"] and h.get("worlds") and not h.get("cancelled"):
                self.hdrag = h
                self._handle_commit()
                self.hdrag = None
            self._live_back(h)               # a live drag that wrote nothing in the end (back to the start)
            ms = h.pop("ms", [])
            h["ms_median"] = float(sorted(ms)[len(ms) // 2]) if ms else 0.0
            h["ms_max"] = float(max(ms)) if ms else 0.0
            h["drag_s"] = time.perf_counter() - h["t0"]
            for key in ("base", "worlds"):
                h.pop(key, None)
            h["pivot"] = None if h["pivot"] is None else [float(x) for x in h["pivot"]]
            STATS["handle"] = (STATS["handle"] + [h])[-30:]
        self.preview = {}
        self.redraw()
        self._place_handle_soon()

    # ---- Draw lock ----
    def _mouse_draw(self, dev, left, mx, my, o, d) -> bool:
        np = _np()
        if (self.cur is None and (_sds().active(self) or pk.STATE.pen)) or \
                (self.cur or {}).get("kind") == "shell_draw":
            # D4 on a shell; the Pen with or without a shell (without: the view plane, the user 2026-12-12)
            self.draw_ring.show(False)
            return _sds().mouse(self, left, mx, my, o, d, bool(dev.isCtrlKey()),     # D4 / the Pen: on the shell
                                bool(dev.isAltKey()))
        if self.cur is None:
            _sds().hide(self)
            _sds()._hud_follow(self)                            # the HUD back to "from the skin"
        hit, nrm = self._skin_hit(o, d)
        if self.cur is None:
            if hit is not None:
                LIVE["ring_at"] = (hou.Vector3(*map(float, hit)), hou.Vector3(nrm))
                self._place_draw_ring(*LIVE["ring_at"])
            self.draw_ring.show(hit is not None)
            if not left:
                return False
            why = _keep_selected(self.node)
            if why:
                _end(why)
                return False
            if hit is None:
                _say("MONO Grooming: start the lock on the skin")
                return True
            self.cur = {"kind": "draw", "t0": time.perf_counter(), "events": 0, "stroke": [hit], "plane": hit,
                        "normal": d.copy(), "last_px": (mx, my), "press_px": (mx, my), "moved": False}
            return True
        c = self.cur
        c["events"] += 1
        c["moved"] = c["moved"] or pk.is_drag(c["press_px"], (mx, my))
        lx, ly = c["last_px"]
        if ((mx - lx) ** 2 + (my - ly) ** 2) ** 0.5 >= pk.STROKE_STEP_PX:
            p = self._on_plane(o, d, c["plane"], c["normal"])
            if p is not None:
                c["stroke"].append(p)
                c["last_px"] = (mx, my)
                self.redraw(stroke=c["stroke"])
        if not left:
            self.cur = None
            self.draw_ring.show(False)
            c["drag_s"] = time.perf_counter() - c["t0"]
            stroke = np.array(c["stroke"])
            length_cm = float(np.linalg.norm(np.diff(stroke, axis=0), axis=1).sum()) * self.unit \
                if len(stroke) > 1 else 0.0
            c["length_cm"] = length_cm
            if not c["moved"] or length_cm < DRAW_MIN_CM:
                _say("MONO Grooming: drag from the skin to draw a lock")
                self.redraw()
            else:
                rec = pk.STATE
                args = (stroke.tolist(), rec.width_cm, rec.thick_cm, rec.taper)
                res = self._write("draw", lambda: _ga().draw_lock(self.node, *args, kind=rec.curve_kind), c)
                c["result"] = res
                if res:
                    # the new lock is the selection while Draw lock stays on (review_b finding 4)
                    pk.update(lock_ids=[res["id"]])
                    self.redraw()
            c["stroke"] = [list(map(float, p)) for p in c["stroke"]]
            for key in ("plane", "normal"):
                c.pop(key, None)
            STATS["draws"].append(c)
            del STATS["draws"][:-50]
        return True


def _sds():
    from apps.houdini import grooming_shell_draw_state as sds   # D4: Draw on a shell
    return sds


def _qt_ctrl() -> bool:
    try:
        QtCore, _QtGui, QtWidgets = _qt()
        return bool(QtWidgets.QApplication.keyboardModifiers() & QtCore.Qt.ControlModifier)
    except Exception:
        return False


def _restore_xray() -> None:
    """The X-ray the node had before Edit (it went to Strong while editing)."""
    got = LIVE.pop("xray_before", None)
    if got is None:
        return
    node = hou.node(got[0])
    if node is not None:
        try:
            _ga().set_xray_opacity(node, got[1])
        except hou.Error:
            pass


# ---------------------------------------------------------------------------
# registered once a session (as the node type's state), driven by the functions below (the panel's interface)
# ---------------------------------------------------------------------------

def bind_toolbar(t) -> None:
    """W1 (P3 T): the operation toolbar of `points_keys.TOOLBAR`, the four tools first (an icon strip), then the tool's
    parameters; Paint's state binds the same tool strip first (`grooming_paint_state`)."""
    defaults = pk.toolbar_values(pk.STATE)
    T = hou.parmTemplateType
    for parm, kind, label, help_, _where in pk.TOOLBAR:
        if kind == "tools":
            t.bindParameter(T.Menu, name=parm, label=label, help=help_, menu_as_button_strip=True, hide_label=True,
                            default_value=pk.TOOL_SELECT, menu_items=[tuple(i) for i in pk.TOOL_ITEMS])
        elif kind == "toggle":
            t.bindParameter(T.Toggle, name=parm, label=label, help=help_, default_value=bool(defaults[parm]))
        elif kind == "menu":       # t250: Curve
            t.bindParameter(T.Menu, name=parm, label=label, help=help_, default_value=str(defaults[parm]),
                            menu_items=[tuple(i) for i in pk.CURVE_ITEMS])
        elif kind == "int":
            t.bindParameter(T.Int, name=parm, label=label, help=help_, min_limit=0, max_limit=config.HANDLES_MAX,
                            default_value=int(defaults[parm]))
        elif kind == "float":
            lo, hi = {"width": (pk.WIDTH_MIN_CM, 10.0), "thickness": (pk.THICK_MIN_CM, 5.0),
                      "taper": (0.0, 1.0), "smooth": (0.0, 1.0)}[parm]
            t.bindParameter(T.Float, name=parm, label=label, help=help_, min_limit=lo, max_limit=hi,
                            default_value=float(defaults[parm]))
        elif kind == "text":
            t.bindParameter(T.String, name=parm, label=label, help=help_, default_value=str(defaults[parm]))
        elif kind == "button":
            t.bindParameter(T.Button, name=parm, label=label, help=help_,
                            button_icon={"reset_tilt": "BUTTONS_reload", "reset_shape": "BUTTONS_reload"}.get(parm))


def _build_menu(menu, nodes, hotkeys: dict) -> None:
    """`pk.menu_tree` into a `hou.ViewerStateMenu` (both steps; `onMenuPreOpen` hides the other step's nodes)."""
    for node in nodes:
        if node == pk.MENU_SEP:
            menu.addSeparator()
            continue
        kind, ident = node[0], node[1]
        label = pk.node_label(node, pk.STEP_EDIT)
        if kind == "strip":
            first = node[3][0][0]
            menu.addRadioStrip(ident, node[2], first)
            for item, text in node[3]:
                menu.addRadioStripItem(ident, item, text, hotkey=hotkeys.get(item, ""))
        elif kind == "menu":
            sub = hou.ViewerStateMenu(ident, label)
            _build_menu(sub, node[3], hotkeys)
            menu.addMenu(sub)
        elif kind == "toggle":
            menu.addToggleItem(ident, label, False, hotkey=hotkeys.get(ident, ""))
        else:
            menu.addActionItem(ident, label, hotkey=hotkeys.get(ident, ""))


def template():
    """The state's template: named after the node type, so it is the node's own state (Enter in the viewport,
    `enterCurrentNodeState`), with Houdini's xform handle bound dynamically."""
    t = hou.ViewerStateTemplate(STATE, LABEL, hou.sopNodeTypeCategory())
    t.bindFactory(PointsTool)
    t.bindIcon("SOP_edit")
    t.bindHandle("xform", HANDLE, cache_previous_parms=True)
    bind_toolbar(t)
    # t164 (menu A, the user's pick 2026-12-09): every key shows in the menu's hotkey column only
    # (`pk.MENU_HOTKEYS`). "own": a command of the state with its default key: Houdini runs the item on that key
    # (+ was Houdini's "Turn On Viewport Subdivision" (t96), Ctrl + A / C / V / D and Del its own (B7'), U [ ] - L B F
    # are free where the state runs). I is the application filter's first (`_viewport_key`), so its command only
    # shows the key. "houdini": Houdini's own symbol for a key it or the filter handles (T / R / E, Enter, Esc), shown
    # beside the item that does the same.
    keys = hou.PluginHotkeyDefinitions()
    keys.addContext(HOTKEY_CONTEXT, LABEL, "Edit points of MONO Grooming")
    keys.addCommandCategory(HOTKEY_CONTEXT, LABEL, "Edit points of MONO Grooming")
    labels = {**pk.menu_labels(pk.STEP_SELECT), **pk.menu_labels(pk.STEP_EDIT)}
    hotkeys = {}
    for item, (kind, value) in pk.MENU_HOTKEYS.items():
        if kind == "houdini":
            hotkeys[item] = value
            continue
        cmd = HOTKEY_CONTEXT + "." + item
        keys.addCommand(cmd, labels.get(item, item), labels.get(item, item) + " (MONO Grooming)")
        keys.addDefaultBinding(HOTKEY_CONTEXT, cmd, [value])
        hotkeys[item] = cmd
    t.bindHotkeyDefinitions(keys)
    menu = hou.ViewerStateMenu(STATE.replace(":", "_") + "_menu", LABEL)
    _build_menu(menu, pk.menu_tree(), hotkeys)
    t.bindMenu(menu)
    return t


def register(force: bool = False) -> None:
    """Register the node's state once a session (again with `force`, after this module was reloaded). The HDA's
    OnLoaded / OnCreated call it (through `grooming_adapter.register_points_state`), so Enter in the viewport finds
    it before the panel has ever been opened."""
    if not hou.isUIAvailable():
        return
    if hou.ui.isRegisteredViewerState(STATE):
        if not force:
            return
        hou.ui.unregisterViewerState(STATE)
    hou.ui.registerViewerState(template())


def running():
    viewer = _viewer()
    state = LIVE.get("state")
    return state if state is not None and not state.passive and viewer is not None and \
        viewer.currentState() == STATE else None


def _end_paint_first() -> None:
    from apps.houdini import grooming_masks as gm
    if gm.PAINT["node"] is not None:
        gm.paint_exit()


def _enter(node, tool: str, lock_ids, step: str | None = None) -> bool:
    _end_paint_first()
    register()
    ga = _ga()
    picks = ga.picks(node)
    if tool == pk.TOOL_POINTS:
        ids = [int(i) for i in (lock_ids or ())]
        if lock_ids is not None and ids and ids != picks.locks:
            new = pk.Picks(ids, {i: ks for i, ks in picks.handles.items() if i in ids})
            ga.set_picks(node, new)            # the panel's selection is the picks (one undo step)
            picks = new
        if step is None:
            step = pk.STEP_EDIT if picks.locks else pk.STEP_SELECT
        pk.update(tool=tool, node=node.path(), step=step, lock_ids=picks.locks, held="", message="")
    else:
        pk.update(tool=tool, node=node.path(), step=pk.STEP_SELECT, lock_ids=[], held="", message="")
    viewer = _viewer()
    if viewer is None:
        return False
    with hou.undos.disabler():
        if viewer.pwd() != node.parent():
            viewer.setPwd(node.parent())
        if _not_ours(node):
            node.setSelected(True, clear_all_selected=True)
        current = viewer.currentState()
        if current != STATE:
            LIVE["prev"] = current
        state = LIVE.get("state")
        same = state is not None and current == STATE and (state.node is None or state.node.path() == node.path())
        if same:                         # already on this node (or passive under Paint): start again in place
            parms = state.parms
            state._close()
            state.__init__(state.state_name, state.scene_viewer)
            state.parms = parms
            state._enter_node(node)
        else:
            try:
                viewer.enterCurrentNodeState()
            except hou.Error:
                _note(traceback.format_exc())
                return False
    if tool == pk.TOOL_POINTS and not pk.STATE.lock_ids:
        _say("MONO Grooming: Edit points. Pick locks: click their hair or drag a box")
    return True


def enter_points(node, lock_ids=None, step: str | None = None) -> bool:
    """Edit points on this node. `lock_ids` (the panel's selection) become the picks when given and not empty (one
    undo step "Pick locks"); `step` Select / Edit (None: Edit when locks are picked, else Select). True when the
    viewer was asked to enter the node's state."""
    return _enter(node, pk.TOOL_POINTS, lock_ids, step)


def shell_tool_on(node) -> bool:
    """Draw lock or the Shell tool is on for this node: the panel shows the scalp meanwhile."""
    if node is None:
        return False
    if _cap().on(node):
        return True
    return pk.STATE.tool == pk.TOOL_DRAW and pk.STATE.node == node.path() and _node() is not None


def enter_shell(node, shell_id=None, start: str = "") -> bool:
    """L2: the Shell tool on this node (`grooming_loft_state`); `shell_id` the shell to edit, else `start` "cap" (click
    a new crown) or "sheet" (drag a new sheet's line)."""
    if pk.STATE.tool in (pk.TOOL_POINTS, pk.TOOL_DRAW):
        exit_tool("Shell tool", leave_viewer=False)
    return _cap().enter(node, shell_id, start)


def enter_cap(node, shell_id=None) -> bool:
    """The D2 name, kept for callers: the Shell tool with a new cap (or `shell_id` to edit)."""
    return enter_shell(node, shell_id, "cap")


def enter_draw(node) -> bool:
    """Draw lock on this node. True when the viewer was asked to enter the node's state."""
    return _enter(node, pk.TOOL_DRAW, [])


def current_tool() -> str:
    return pk.STATE.tool


def current_step() -> str:
    return pk.STATE.step


def current_picks():
    """The picks the tool works on (`points_keys.Picks`), as held on the node."""
    state = running()
    if state is not None:
        return state.picks.copy()
    node = _node()
    return _ga().picks(node) if node is not None else pk.Picks()


def set_step(step: str) -> None:
    """Select / Edit from the panel (Enter / Esc do it in the viewport). Edit needs picked locks."""
    state = running()
    if state is None or pk.STATE.tool != pk.TOOL_POINTS:
        return
    if step == pk.STEP_EDIT:
        state._step_event("enter")
    elif step == pk.STEP_SELECT and pk.STATE.step == pk.STEP_EDIT:
        state._set_step(pk.STEP_SELECT)


def set_mode(mode: str) -> None:
    """The strip's mode cells. Move / Rotate / Scale are Houdini's handle modes (T / R / E): only mirrored in the
    record for the HUD. "redraw" arms the next drag on a handle as a redraw (`held`)."""
    if mode == "redraw":
        pk.update(held="redraw")
    else:
        pk.update(mode=mode, held="")
    state = running()
    if state is not None:
        state._mode_changed()      # v0.3: Section hides Houdini's handle and shows the rings (and back)


def set_locks(lock_ids) -> None:
    """The panel's selection while Edit points is on: the picked locks (one undo step when they change). In Edit
    the edited locks follow; none left goes back to Select."""
    ids = [int(i) for i in (lock_ids or ())]
    state = running()
    if state is None or pk.STATE.tool != pk.TOOL_POINTS or state.cur is not None or state.hdrag is not None:
        pk.update(lock_ids=ids)
        return
    new = pk.Picks(ids, {i: ks for i, ks in state.picks.handles.items() if i in ids})
    state._write_picks(new, "panel")
    if pk.STATE.step == pk.STEP_EDIT and not new.locks:
        state._set_step(pk.STEP_SELECT)


def set_rest_note(text: str) -> None:
    """W1 (note 54): why the tool put the node in Rest ("" = it was there already), a HUD row while the tool is on."""
    pk.update(rest_note=str(text or ""))
    state = running()
    if state is not None:
        state.queue_show()


def set_xray_on(on: bool) -> None:
    """The panel's X-ray toggle, for Select's view rule (Edit forces Strong whatever it says)."""
    LIVE["xray_on"] = bool(on)
    state = running()
    if state is not None and pk.STATE.tool == pk.TOOL_POINTS:
        state._apply_view()


def set_new_lock(width_cm: float | None = None, thick_cm: float | None = None, taper: float | None = None) -> None:
    """The next drawn lock's width, thickness (cm) and tip taper (shared with the state bar)."""
    fields = {k: v for k, v in (("width_cm", width_cm), ("thick_cm", thick_cm), ("taper", taper)) if v is not None}
    pk.update(**fields)
    state = running()
    if state is not None:
        state.queue_show()


def lock_op(op: str):
    """B7' item 13 from the panel or a script: Duplicate / Copy / Paste lock / Paste shape / Remove."""
    state = running()
    if state is None or pk.STATE.tool != pk.TOOL_POINTS:
        return None
    return state.lock_op(op)


def set_orient(mode: str) -> None:
    """B7': the xform handle's orientation (World / Local / Scalp normal / View); view state of the session."""
    pk.update(orient=mode)
    state = running()
    if state is not None:
        state._place_handle_soon()
        state.queue_show()


def set_through(on: bool) -> None:
    """B7': Pick through (on) or only the locks in front (off, the default, as Houdini's Select Visible Only)."""
    pk.update(through=bool(on))
    state = running()
    if state is not None:
        state.queue_show()


def reset_handles(what: str):
    """B7': Reset tilt ("tilt") or width and thickness ("section") of the picked handles, one undo step."""
    state = running()
    if state is None or pk.STATE.tool != pk.TOOL_POINTS or pk.STATE.step != pk.STEP_EDIT:
        return None
    return state.reset_handles(what)


def set_section(which: str, value: float, mul: bool = False):
    """B7': width / thickness x of the picked handles (the strip's field), one undo step."""
    state = running()
    if state is None or pk.STATE.tool != pk.TOOL_POINTS or pk.STATE.step != pk.STEP_EDIT:
        return None
    return state.set_section(which, value, mul)


def escape() -> None:
    """Esc: a gesture in progress is dropped; else Edit -> Select (picks kept) -> the tool off."""
    state = running()
    if _cap().on():
        if state is None or not _cap().key(state, "esc"):
            _cap().leave("Esc")
        return
    if pk.STATE.tool == pk.TOOL_DRAW and state is not None and _sds().pen_cancel(state):
        return                              # P3 Pen: Esc drops the lock in progress first, then ends Draw
    if pk.STATE.tool == pk.TOOL_DRAW or state is None:
        exit_tool("Esc")
        return
    h = state.hdrag
    what = pk.escape_action(state.cur["kind"] if state.cur is not None else None, h is not None,
                            bool(h and h.get("cancelled")))
    STATS["escape"] = (STATS.get("escape", []) + [what])[-20:]
    if what == "cancel_gesture":
        # dropped, and the button still held does nothing more until it is up (t97 should-fix 5)
        c = state.cur
        state._live_back(c)
        state.cur = {"kind": pk.GESTURE_CANCELLED, "was": c.get("kind"), "events": 0, "moved": True,
                     "press_px": c.get("press_px"), "t0": c.get("t0", time.perf_counter())}
        state.preview = {}
        state.tilt_preview = 0.0
        state.tilt_signs = {}
        state.section_preview = None
        state.box = None
        state._draw_box()
        state.ring_key = None
        state.redraw()
        if c.get("kind") == "redraw" and pk.STATE.held == "redraw":
            pk.update(held="")
        return
    if what == "cancel_handle":
        h["cancelled"] = True                      # Houdini's handle drag writes nothing (t97 nit 2)
        h["worlds"] = None
        state._live_back(h)
        state._carry_clear(h)                      # its hair back at once, not when the button goes up
        state.preview = {}
        state.redraw()
        _say("MONO Grooming: handle drag cancelled")
        return
    if what == "none":
        return
    state._step_event("esc")


def _leave_viewer() -> None:
    viewer = _viewer()
    if viewer is None or viewer.currentState() != STATE:
        return
    LIVE["leaving"] = True
    try:
        prev = LIVE.get("prev") or "select"
        with hou.undos.disabler():
            try:
                # never the node's own state again (that is this tool): the tool the viewport had, else Select
                viewer.setCurrentState(prev if (prev in USER_STATES or prev == "sopview") else "select")
            except hou.Error:
                viewer.setCurrentState("select")
    finally:
        LIVE["leaving"] = False


def _end(why: str, leave_viewer: bool = True) -> None:
    """The tool off without the artist asking (another node, the node deleted, the scene cleared)."""
    LIVE.pop("solo_from", None)
    _cap().leave(why if _cap().on() else "")
    if pk.STATE.tool not in (pk.TOOL_POINTS, pk.TOOL_DRAW):
        return
    STATS["ended"] = (STATS["ended"] + [why])[-20:]
    _restore_xray()
    pk.reset()
    if leave_viewer:
        _leave_viewer()
    _watch_keys(False)
    _say(f"MONO Grooming: Edit points / Draw lock ended, {why}")


def exit_tool(why: str = "", leave_viewer: bool = True) -> None:
    """Edit points / Draw lock off: back to the tool the viewport had (Select in the record). `leave_viewer` False:
    the other shape tool starts next on the same node (t145): the viewer stays in the node's state, which starts
    again in place, so no Select comes between to be taken for the artist's pick."""
    LIVE.pop("solo_from", None)
    _cap().leave()
    st = LIVE.get("state")
    if st is not None:
        st.pen_lock = None          # P3 Pen: Draw ends, a lock in progress goes (nothing was written)
    if pk.STATE.tool in (pk.TOOL_POINTS, pk.TOOL_DRAW):
        STATS["ended"] = (STATS["ended"] + [why or "exit_tool"])[-20:]
        _restore_xray()
        pk.reset()
        if leave_viewer:
            _leave_viewer()
        _watch_keys(False)


def yield_to_paint() -> None:
    """Paint is entering (`grooming_paint_state.enter`): this tool ends first, and the record says Paint."""
    if pk.STATE.tool in (pk.TOOL_POINTS, pk.TOOL_DRAW):
        STATS["ended"] = (STATS["ended"] + ["paint"])[-20:]
        _restore_xray()
        _leave_viewer()
        _watch_keys(False)
    pk.update(tool=pk.TOOL_PAINT, held="", step=pk.STEP_SELECT)


def paint_ended() -> None:
    """Paint is over (`grooming_paint_state.leave` / its own end): the record goes back to Select."""
    if pk.STATE.tool == pk.TOOL_PAINT:
        pk.update(tool=pk.TOOL_SELECT)


def _came_back() -> None:
    """Houdini took the state away while the tool is on. The artist picked a tool by hand, another node is selected,
    or it keeps being taken: the tool ends. Else (the node's state left for no reason of the artist's) it comes back."""
    try:
        viewer = _viewer()
        if viewer is None or not _on():
            if pk.STATE.tool in (pk.TOOL_POINTS, pk.TOOL_DRAW) and _node() is None:
                _end("the node is gone", leave_viewer=False)
            return
        current = viewer.currentState()
        if current == STATE:
            return
        node = _node()
        now = time.perf_counter()
        recent = [t for t in LIVE.get("reenters", []) if now - t < REENTER_WINDOW_S]
        if current in USER_STATES or len(recent) >= REENTER_MAX:
            _end(f"the {current} tool was picked" if current in USER_STATES else "the viewport keeps leaving it",
                 leave_viewer=False)
            return
        other = _keep_selected(node)            # t172: nothing selected is not a reason to end (selected again)
        if other:
            _end(other, leave_viewer=False)
            return
        LIVE["reenters"] = recent + [now]
        STATS["came_back"] += 1
        try:
            with hou.undos.disabler():
                if viewer.pwd() != node.parent():
                    viewer.setPwd(node.parent())
                viewer.enterCurrentNodeState()
        except hou.Error:
            _end("the viewport left the node's network", leave_viewer=False)
    except Exception:
        _note(traceback.format_exc())


__all__ = ["enter_points", "enter_draw", "enter_shell", "enter_cap", "exit_tool", "escape", "set_mode", "set_locks", "set_step", "set_xray_on", "set_rest_note",
           "set_orient", "set_through", "reset_handles", "set_section", "lock_op",
           "set_new_lock", "current_tool", "current_step", "current_picks", "running", "register", "template",
           "yield_to_paint", "paint_ended", "STATS", "STATE", "LABEL", "HANDLE"]
