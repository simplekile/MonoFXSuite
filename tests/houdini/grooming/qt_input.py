"""Synthetic input for the API runs of the MONO Grooming GUI acceptance (t173): the same calls as `real_input`, sent as
Qt events to Houdini's own widgets, never through the OS.

The user's cursor, keyboard focus and foreground window are never touched, so an API run needs no gui.lock and can run
while the user works (Houdini's window still opens, on the secondary monitor). What it cannot reach is what only the
OS input path does: Houdini's own hotkeys and handle (T / R / E taken before the state), Qt's spontaneous flag, the
real double-click timing. Those checks live in the real-input runs (`real_input`), see each script's docstring.

A virtual cursor (Qt global logical px) stands for the mouse: a move sends MouseMove to the widget under it (to the
pressed widget while a button is held, as Qt's implicit grab does), a press gives that widget the focus, a second
press within the double-click time and 4 px is sent as MouseButtonDblClick (Qt's own order: press, release,
double-click, release). A key goes to the widget under the cursor when that is Houdini's viewport (Houdini gives the
pane under the mouse the keys), else to the focus widget; ShortcutOverride first, as Qt does."""

from __future__ import annotations

import time

from PySide6 import QtCore, QtGui, QtWidgets

LOG: list = []
OFFSET = [0, 0]          # physical = logical here: nothing is mapped to the OS
LAST = [None]
RECLAIM: dict = {"fn": None, "left": 0, "titles": (), "done": []}
SYNTHETIC = True
_DOUBLE_MS = 500

_K = QtCore.Qt
KEYS = {"enter": _K.Key_Return, "esc": _K.Key_Escape, "tab": _K.Key_Tab, "space": _K.Key_Space,
        "minus": _K.Key_Minus, "equal": _K.Key_Equal, "kp_minus": _K.Key_Minus, "kp_plus": _K.Key_Plus,
        "backspace": _K.Key_Backspace, "delete": _K.Key_Delete, "home": _K.Key_Home, "end": _K.Key_End,
        "period": _K.Key_Period, "bracketleft": _K.Key_BracketLeft, "bracketright": _K.Key_BracketRight,
        "f2": _K.Key_F2, "up": _K.Key_Up, "down": _K.Key_Down,
        "shift": _K.Key_Shift, "ctrl": _K.Key_Control, "alt": _K.Key_Alt}
TEXT = {"enter": "\r", "esc": "\x1b", "tab": "\t", "space": " ", "minus": "-", "equal": "=", "kp_minus": "-",
        "kp_plus": "+", "backspace": "\b", "period": ".", "bracketleft": "[", "bracketright": "]"}
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    KEYS[_c.lower()] = getattr(_K, "Key_" + _c)
    TEXT[_c.lower()] = _c.lower()
for _c in "0123456789":
    KEYS[_c] = getattr(_K, "Key_" + _c)
    TEXT[_c] = _c
MODS = {"shift": _K.ShiftModifier, "ctrl": _K.ControlModifier, "alt": _K.AltModifier}
KEYPAD = {"kp_minus", "kp_plus"}

_S = {"pos": None, "held": set(), "buttons": _K.NoButton, "grab": None, "last_press": None, "viewport": None,
      "grab_last": None}


class Abort(RuntimeError):
    pass


def set_viewport_widget(w) -> None:
    """The viewport's GL widget (the harness's `gl_widget()`): keys over it go to it."""
    _S["viewport"] = w


def _app():
    return QtWidgets.QApplication.instance()


def _mods():
    m = _K.NoModifier
    for name in _S["held"]:
        if name in MODS:
            m |= MODS[name]
    return m


def _pos() -> QtCore.QPoint:
    p = _S["pos"]
    if p is None:
        q = QtGui.QCursor.pos()
        p = _S["pos"] = (q.x(), q.y())
    return QtCore.QPoint(int(round(p[0])), int(round(p[1])))


def logical_cursor() -> tuple[float, float]:
    _pos()
    return float(_S["pos"][0]), float(_S["pos"][1])


def _under(gp: QtCore.QPoint):
    w = _app().widgetAt(gp)
    if w is None:
        mw = None
        try:
            import hou
            mw = hou.qt.mainWindow()
        except Exception:
            pass
        if mw is not None:
            w = mw.childAt(mw.mapFromGlobal(gp))
    return w


def _alive(w) -> bool:
    """False for a widget Qt has deleted (the panel rebuilds its Properties: a held slider goes, t173 v03_api3)."""
    if w is None:
        return False
    try:
        import shiboken6
        return shiboken6.isValid(w)
    except Exception:
        return True


def _mouse(kind, w, gp, button, buttons) -> None:
    if not _alive(w):
        if w is _S["grab"]:
            _S["grab"] = None
        w = _under(gp)
    if not _alive(w):
        return
    lp = QtCore.QPointF(w.mapFromGlobal(gp))
    ev = QtGui.QMouseEvent(kind, lp, QtCore.QPointF(gp), button, buttons, _mods())
    _post(w, ev)


def _post(w, ev) -> None:
    """Posted, not sent: a click that opens a menu with exec() (the effects' +) runs its loop from Qt's own dispatch,
    and the harness's timers keep running in it (sent, the step's generator was stuck inside the call, t173 p02)."""
    _app().postEvent(w, ev)


def left_down() -> bool:
    """The virtual left button (for widgets that poll the button themselves, e.g. the panel's _Slider)."""
    return bool(_S["buttons"] & _K.LeftButton)


def foreground_ours() -> bool:
    return True


def window_at_ours(px: int, py: int) -> bool:
    return True


def cursor() -> tuple[int, int]:
    p = _pos()
    return p.x(), p.y()


def to_phys(gx: float, gy: float) -> tuple[int, int]:
    return int(round(gx)), int(round(gy))


def move(gx: float, gy: float, check_user: bool = True) -> None:
    _S["pos"] = (float(gx), float(gy))
    gp = _pos()
    w = _S["grab"] if _S["grab"] is not None else _under(gp)
    _mouse(QtCore.QEvent.MouseMove, w, gp, _K.NoButton, _S["buttons"])
    LAST[0] = (gp.x(), gp.y())
    LOG.append((time.perf_counter(), "move", (gp.x(), gp.y())))


def move_phys(px: int, py: int, check_user: bool = True) -> None:
    move(px, py, check_user)


def button(down: bool, right: bool = False) -> None:
    gp = _pos()
    b = _K.RightButton if right else _K.LeftButton
    if down:
        w = _under(gp)
        _S["grab"] = w
        _S["grab_last"] = w
        _S["buttons"] = _S["buttons"] | b
        now = time.perf_counter()
        lp = _S["last_press"]
        double = lp is not None and lp[3] == right and (now - lp[0]) * 1000.0 < _DOUBLE_MS and \
            abs(gp.x() - lp[1]) <= 4 and abs(gp.y() - lp[2]) <= 4
        if w is not None and w.focusPolicy() & _K.ClickFocus:
            w.setFocus(_K.MouseFocusReason)
        _mouse(QtCore.QEvent.MouseButtonDblClick if double else QtCore.QEvent.MouseButtonPress, w, gp, b,
               _S["buttons"])
        _S["last_press"] = None if double else (now, gp.x(), gp.y(), right)
        if right and w is not None:
            _post(w, QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Mouse, w.mapFromGlobal(gp), gp, _mods()))
    else:
        w = _S["grab"] if _S["grab"] is not None else _under(gp)
        _S["buttons"] = _S["buttons"] & ~b
        _mouse(QtCore.QEvent.MouseButtonRelease, w, gp, b, _S["buttons"])
        if _S["buttons"] == _K.NoButton:
            _S["grab"] = None
    LOG.append((time.perf_counter(), ("r" if right else "") + ("down" if down else "up"), (gp.x(), gp.y())))


def _key_target():
    vp = _S["viewport"]
    if vp is not None:
        w = _under(_pos())
        while w is not None:
            if w is vp:
                return vp
            w = w.parentWidget()
    last = _S["grab_last"]
    while _alive(last) and not (last.focusPolicy() & _K.ClickFocus) and last.parentWidget() is not None:
        last = last.parentWidget()  # a tree's viewport takes no focus: its tree does
    if _alive(last) and last.focusPolicy() & _K.ClickFocus and last.isVisible():
        return last                 # the keyboard follows the last click, as Qt's click focus does for the user
    w = _app().focusWidget()
    if w is None:                   # Houdini's window is not the active one (the user works elsewhere): its own focus
        try:
            import hou
            w = hou.qt.mainWindow().focusWidget()
        except Exception:
            w = None
    return w if _alive(w) else vp


def _key(name: str, down: bool) -> None:
    w = _key_target()
    if w is None:
        return
    mods = _mods()
    if name in KEYPAD:
        mods |= _K.KeypadModifier
    text = "" if name in MODS else TEXT.get(name, "")
    if text and mods & _K.ShiftModifier and text.isalpha():
        text = text.upper()
    if mods & (_K.ControlModifier | _K.AltModifier):
        text = ""
    if down:
        _post(w, QtGui.QKeyEvent(QtCore.QEvent.ShortcutOverride, KEYS[name], mods, text))
        _post(w, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, KEYS[name], mods, text))
    else:
        _post(w, QtGui.QKeyEvent(QtCore.QEvent.KeyRelease, KEYS[name], mods, text))


def key_down(name: str) -> None:
    _key(name, True)
    _S["held"].add(name)
    LOG.append((time.perf_counter(), "key_down", name))


def key_up(name: str) -> None:
    _S["held"].discard(name)
    _key(name, False)
    LOG.append((time.perf_counter(), "key_up", name))


def tap(name: str, mods: tuple = ()) -> None:
    for m in mods:
        _S["held"].add(m)
    _key(name, True)
    _key(name, False)
    for m in mods:
        _S["held"].discard(m)
    LOG.append((time.perf_counter(), "tap", "+".join(tuple(mods) + (name,))))


def double_click() -> None:
    """A left double-click at the virtual cursor, whatever the time between the harness's ticks: press, release,
    double-click, release as Qt sends them. Timed presses missed it on a loaded machine (t173 v02b_api9: the main
    thread slow, the second press came after 500 ms, Edit was never entered and every step after k4 went wrong)."""
    gp = _pos()
    w = _under(gp)
    if not _alive(w):
        return
    _S["grab_last"] = w
    if w.focusPolicy() & _K.ClickFocus:
        w.setFocus(_K.MouseFocusReason)
    L = _K.LeftButton
    _mouse(QtCore.QEvent.MouseButtonPress, w, gp, L, L)
    _mouse(QtCore.QEvent.MouseButtonRelease, w, gp, L, _K.NoButton)
    _mouse(QtCore.QEvent.MouseButtonDblClick, w, gp, L, L)
    _mouse(QtCore.QEvent.MouseButtonRelease, w, gp, L, _K.NoButton)
    _S["last_press"] = None
    LOG.append((time.perf_counter(), "double", (gp.x(), gp.y())))


def type_text(text: str) -> None:
    for ch in text:
        tap({"-": "minus", ".": "period"}.get(ch, ch.lower()))


def raise_top(hwnd: int) -> None:
    return None


def activate(gx: float, gy: float) -> bool:
    _S["pos"] = (float(gx), float(gy))
    return True


def release_all() -> None:
    for m in list(_S["held"]):
        key_up(m)
    if _S["buttons"] & _K.LeftButton:
        button(False)
    if _S["buttons"] & _K.RightButton:
        button(False, right=True)


def double_click_ms() -> int:
    return _DOUBLE_MS
