"""REAL input through Windows (SendInput), from inside the Houdini it drives (t96, the v0.2b GUI acceptance).

Every event goes through the OS input queue, as a keyboard or a mouse would send it (Qt sees spontaneous events,
Houdini's own shortcut and hotkey paths run). Safety, since the cursor and the keyboard focus are the user's:
- a key or a button goes only while the foreground window belongs to THIS process (else `Abort`);
- a button goes only when the window under the cursor belongs to this process (never a click on another app);
- before each move the cursor must still be where we left it (the user moved the mouse: `Abort`);
- `activate()` is the one exception to the foreground rule: a real click on our own window's title bar.
Coordinates: Qt global (logical) px, mapped to the cursor's physical px by an offset measured on our screen."""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x0001, 0x0002, 0x0008
MOUSEEVENTF_MOVE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0001, 0x0002, 0x0004
MOUSEEVENTF_ABSOLUTE, MOUSEEVENTF_VIRTUALDESK = 0x8000, 0x4000

VK = {"enter": 0x0D, "esc": 0x1B, "tab": 0x09, "shift": 0x10, "ctrl": 0x11, "alt": 0x12, "space": 0x20,
      "minus": 0xBD, "equal": 0xBB, "kp_minus": 0x6D, "kp_plus": 0x6B, "backspace": 0x08, "delete": 0x2E,
      "home": 0x24, "end": 0x23, "period": 0xBE,
      "bracketleft": 0xDB, "bracketright": 0xDD, "f2": 0x71, "up": 0x26, "down": 0x28}   # v0.3 B3 (t110)
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
    VK[_c.lower()] = ord(_c)
EXTENDED = {VK["delete"], VK["home"], VK["end"], VK["up"], VK["down"]}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.WindowFromPoint.argtypes = (wintypes.POINT,)
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
user32.GetAncestor.restype = wintypes.HWND
PID = os.getpid()
LOG: list = []          # every event sent: (t, kind, detail)
OFFSET = [0, 0]         # physical = logical + OFFSET (measured by calibrate)
LAST = [None]           # the cursor position we left


class Abort(RuntimeError):
    pass


def _pid_of(hwnd) -> int:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def foreground_ours() -> bool:
    h = user32.GetForegroundWindow()
    return bool(h) and _pid_of(h) == PID


def window_at_ours(px: int, py: int) -> bool:
    h = user32.WindowFromPoint(wintypes.POINT(int(px), int(py)))
    return bool(h) and _pid_of(h) == PID


def cursor() -> tuple[int, int]:
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return int(p.x), int(p.y)


def _send(*inputs) -> None:
    arr = (INPUT * len(inputs))(*inputs)
    n = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if n != len(inputs):
        raise Abort(f"SendInput sent {n} of {len(inputs)} (error {ctypes.get_last_error()})")


# t175: how a key goes out. "vk" (virtual key + its scan code, as before) or "scan" (KEYEVENTF_SCANCODE, wVk 0: Windows
# turns the scan code into the key, as a keyboard does). `ime_guard.probe` keeps the first one an IME hook leaves alone,
# or stops the run. A VK_PACKET (KEYEVENTF_UNICODE) passes UniKey, but Houdini's own hotkeys ignore it (t175: R and E
# left the handle in Move while the HUD, which reads Qt's key, said Rotate / Scale), so it is not a mode.
KEY_MODE = ["vk"]


def _key_input(vk: int, up: bool) -> INPUT:
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0)
    if KEY_MODE[0] == "scan":
        flags |= KEYEVENTF_SCANCODE
        vk = 0
    return INPUT(type=INPUT_KEYBOARD, u=_U(ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)))


# t110 (v0.3 B3): another session's short-lived Fusion renders took the foreground every few seconds and stopped every
# run. A harness may set RECLAIM["fn"] (a real click on its own window, `activate`): when the window in front is one
# of RECLAIM["titles"] and no mouse button is held, the foreground is taken back at most RECLAIM["left"] times a run,
# the cursor put back where it was, and each one logged. Unset (older harnesses): the run stops as before.
RECLAIM: dict = {"fn": None, "left": 12, "titles": ("Fusion",), "done": []}


def _reclaim(what: str) -> bool:
    h = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(h, buf, 256)
    title = buf.value
    if RECLAIM["fn"] is None or RECLAIM["left"] <= 0 or not title.startswith(tuple(RECLAIM["titles"])):
        return False
    if user32.GetAsyncKeyState(0x01) & 0x8000:
        return False                            # a press is held: never click anywhere else meanwhile
    back = cursor()
    RECLAIM["left"] -= 1
    try:
        RECLAIM["fn"]()                         # the harness's click; it waits for the foreground itself
    except Abort:
        return False
    if not os.environ.get("ACCEPT_DRY"):
        user32.SetCursorPos(*back)
    LAST[0] = cursor()
    RECLAIM["done"].append({"t": time.perf_counter(), "before": what, "from": _describe(h), "ok": foreground_ours()})
    LOG.append((time.perf_counter(), "reclaim", title[:40]))
    return foreground_ours()


def _need_foreground(what: str) -> None:
    if not foreground_ours() and _reclaim(what):
        return
    if not foreground_ours():
        # who has it (t98: two runs stopped here with no hint of the window that took the foreground)
        raise Abort(f"not the foreground window before {what}: nothing sent; foreground: "
                    f"{_describe(user32.GetForegroundWindow())}")


def key_down(name: str) -> None:
    _need_foreground("key " + name)
    _send(_key_input(VK[name], False))
    LOG.append((time.perf_counter(), "key_down", name))


def key_up(name: str) -> None:
    # a key up is always sent: a key left held would stay held for the user (a release acts on nothing)
    _send(_key_input(VK[name], True))
    LOG.append((time.perf_counter(), "key_up", name))


def tap(name: str, mods: tuple = ()) -> None:
    """One keystroke with modifiers held (down mods, down key, up key, up mods): one SendInput batch."""
    _need_foreground("tap " + "+".join(mods + (name,)))
    seq = [_key_input(VK[m], False) for m in mods] + [_key_input(VK[name], False), _key_input(VK[name], True)] + \
        [_key_input(VK[m], True) for m in reversed(mods)]
    _send(*seq)
    LOG.append((time.perf_counter(), "tap", "+".join(mods + (name,))))


def type_text(text: str) -> None:
    for ch in text:
        if ch == "-":
            tap("minus")
        elif ch == ".":
            tap("period")
        elif ch == " ":
            tap("space")
        else:
            tap(ch.lower())


def _virtual():
    return (user32.GetSystemMetrics(76), user32.GetSystemMetrics(77), user32.GetSystemMetrics(78),
            user32.GetSystemMetrics(79))


def to_phys(gx: float, gy: float) -> tuple[int, int]:
    return int(round(gx + OFFSET[0])), int(round(gy + OFFSET[1]))


def move_phys(px: int, py: int, check_user: bool = True) -> None:
    if check_user and LAST[0] is not None:
        now = cursor()
        if abs(now[0] - LAST[0][0]) > 3 or abs(now[1] - LAST[0][1]) > 3:
            raise Abort(f"the cursor moved by someone else ({LAST[0]} -> {now}): stopped")
    vx, vy, vw, vh = _virtual()
    dx = int(round((px - vx) * 65535.0 / max(vw - 1, 1)))
    dy = int(round((py - vy) * 65535.0 / max(vh - 1, 1)))
    _send(INPUT(type=INPUT_MOUSE, u=_U(mi=MOUSEINPUT(dx=dx, dy=dy, mouseData=0, dwFlags=MOUSEEVENTF_MOVE |
                                                     MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, time=0,
                                                     dwExtraInfo=0))))
    got = cursor()
    if abs(got[0] - px) > 1 or abs(got[1] - py) > 1:          # rounding of the 0..65535 grid: fall back
        if not os.environ.get("ACCEPT_DRY"):
            user32.SetCursorPos(int(px), int(py))
        got = cursor()
    LAST[0] = got
    LOG.append((time.perf_counter(), "move", (px, py)))


def move(gx: float, gy: float, check_user: bool = True) -> None:
    move_phys(*to_phys(gx, gy), check_user=check_user)


def button(down: bool, right: bool = False) -> None:
    """The left (or, t147, the right) mouse button at the cursor."""
    px, py = cursor()
    if down:
        _need_foreground("press")
        if not window_at_ours(px, py):
            raise Abort(f"the window under ({px}, {py}) is not ours: no press")
    elif not foreground_ours():
        # still release (a held button must not stay down), it goes where the press went
        pass
    _send(INPUT(type=INPUT_MOUSE, u=_U(mi=MOUSEINPUT(dx=0, dy=0, mouseData=0,
                                                     dwFlags=(0x0008 if down else 0x0010) if right else
                                                     MOUSEEVENTF_LEFTDOWN if down else MOUSEEVENTF_LEFTUP,
                                                     time=0, dwExtraInfo=0))))
    LOG.append((time.perf_counter(), ("r" if right else "") + ("down" if down else "up"), (px, py)))


def _describe(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return f"pid {_pid_of(hwnd)} '{buf.value[:60]}'"


def raise_top(hwnd: int) -> None:
    """Our own window to the top of the z-order (topmost, then not), without touching any other window."""
    if os.environ.get("ACCEPT_DRY"):
        return
    SWP = 0x0001 | 0x0002 | 0x0010            # NOSIZE | NOMOVE | NOACTIVATE
    user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-1), 0, 0, 0, 0, SWP)
    user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-2), 0, 0, 0, 0, SWP)


def activate(gx: float, gy: float) -> bool:
    """A real click on our own window (its title bar) to make it the foreground window. Only when the window under
    that point is ours."""
    px, py = to_phys(gx, gy)
    if not window_at_ours(px, py):
        h = user32.WindowFromPoint(wintypes.POINT(int(px), int(py)))
        raise Abort(f"activate: the window under ({px}, {py}) is not ours: {_describe(h)}")
    if not os.environ.get("ACCEPT_DRY"):
        user32.SetCursorPos(px, py)
    LAST[0] = cursor()
    _send(INPUT(type=INPUT_MOUSE, u=_U(mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_LEFTDOWN,
                                                     time=0, dwExtraInfo=0))),
          INPUT(type=INPUT_MOUSE, u=_U(mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_LEFTUP,
                                                     time=0, dwExtraInfo=0))))
    LOG.append((time.perf_counter(), "activate", (px, py)))
    return True


def release_all() -> None:
    """Safety at the end or on an abort: every modifier and the left button up (to our window only)."""
    for m in ("shift", "ctrl", "alt"):
        if user32.GetAsyncKeyState(VK[m]) & 0x8000:
            _send(_key_input(VK[m], True))
    if user32.GetAsyncKeyState(0x01) & 0x8000:
        _send(INPUT(type=INPUT_MOUSE, u=_U(mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_LEFTUP,
                                                         time=0, dwExtraInfo=0))))


def double_click_ms() -> int:
    return int(user32.GetDoubleClickTime())


if os.environ.get("ACCEPT_DRY"):
    # a dry run: nothing reaches the OS (the harness's setup is checked without taking the user's mouse)
    def _send(*inputs) -> None:  # noqa: F811
        LOG.append((time.perf_counter(), "dry", len(inputs)))

    def foreground_ours() -> bool:  # noqa: F811
        return True

    def window_at_ours(px: int, py: int) -> bool:  # noqa: F811
        return True

    def move_phys(px: int, py: int, check_user: bool = True) -> None:  # noqa: F811
        LAST[0] = (int(px), int(py))
        LOG.append((time.perf_counter(), "dry_move", (px, py)))
