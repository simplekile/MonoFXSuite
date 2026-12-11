"""Real key input that an IME hook does not rewrite (t175, lead 105).

UniKey's Telex on the user's PC is a low-level keyboard hook, not a Windows input language: it rewrites letters
after they are sent (b6d: E after T never reached Houdini, "t", "e" became one "te" word and the next "e" an
e-circumflex; s17: "]" became "u-horn"). Switching the window's keyboard layout does not reach it, and its own
on / off is the user's setting, never changed here.

`probe` types a few Telex triggers into a line edit of Houdini's own process with each key mode of `real_input`
(virtual keys, then scan codes) and keeps the first mode whose text arrives as sent AND whose presses carry the Qt
key of each letter with no backspace between (UniKey's rewrite is backspaces and its own characters). With none, the
run stops before any step: turn the IME to English (UniKey: E) and start it again.

Measured on the user's PC (UniKey Telex on, 2026-12-11, t175 v02b_t175b / c): virtual keys "tete ar es dd ow ]" came
out "t\u00eat \u1ea3 \u00e9 \u0111 \u01a1 \u01b0", scan codes kept "tete" and rewrote the rest the same. VK_PACKET
(KEYEVENTF_UNICODE) came through as sent with Qt's keys, but Houdini's own hotkeys ignore it: T / R / E left the
xform handle in Move (the HUD, which reads Qt's key, said Rotate / Scale), so a run in that mode would pass b6d over a
handle that never changed. It is not offered.
"""

from __future__ import annotations

# every Telex rule the steps' keys could trip: ee / aa / oo (circumflex), r / s / f / x / j after a vowel (tones),
# w (horn), dd, a bracket; space ends a Telex word
PROBE = "tete ar es dd ow ]"


class ImeRewrites(RuntimeError):
    pass


def _typed(ri, text):
    for ch in text:
        if ch == "]":
            ri.tap("bracketright")
        elif ch == " ":
            ri.tap("space")
        else:
            ri.tap(ch)
        yield 35


def _want_keys(QtCore):
    K = QtCore.Qt.Key
    named = {" ": K.Key_Space, "]": K.Key_BracketRight}
    return [int(named[ch].value) if ch in named else int(getattr(K, "Key_" + ch.upper()).value) for ch in PROBE]


def probe(ri, QtWidgets, QtCore, parent, where, result: dict):
    """Generator (yields ms to wait). `where` is a point in `parent`'s own coordinates where the probe field sits, a
    child of `parent` (Houdini's main window): UniKey keeps its mode per window, and a probe in a window of its own
    passed while the main window's keys were rewritten ("]" became "u-horn" in s17, t175 v03_t175c / e). `result`
    gets {"mode", "tries": [(mode, text, keys_ok)], "pressed"}. Raises ImeRewrites when every mode is rewritten."""
    field = QtWidgets.QLineEdit(parent)
    field.setObjectName("monofx_ime_probe")
    field.resize(360, 28)
    field.move(int(where[0]), int(where[1]))
    pressed = []

    class Keys(QtCore.QObject):
        def eventFilter(self, obj, ev):
            if ev.type() == QtCore.QEvent.Type.KeyPress and not ev.isAutoRepeat():
                pressed.append(int(ev.key()))
            return False
    spy = Keys(field)
    field.installEventFilter(spy)
    field.show()
    want = _want_keys(QtCore)
    tries = []
    try:
        for mode in ("vk", "scan"):
            ri.KEY_MODE[0] = mode
            del pressed[:]
            field.clear()
            field.raise_()
            parent.activateWindow()
            field.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
            yield 400
            yield from _typed(ri, PROBE)
            yield 400
            got = field.text()
            # UniKey's rewrite sends backspaces and its own characters: they show as extra presses
            keys_ok = [k for k in pressed if k != int(QtCore.Qt.Key.Key_Backspace.value)] == want and \
                int(QtCore.Qt.Key.Key_Backspace.value) not in pressed
            tries.append((mode, got, keys_ok))
            result.setdefault("pressed", {})[mode] = list(pressed)
            if got == PROBE and keys_ok:
                result.update(mode=mode, tries=tries)
                return
        ri.KEY_MODE[0] = "vk"
        result.update(mode=None, tries=tries)
        raise ImeRewrites(
            "a keyboard hook rewrites the keys this run sends (Vietnamese Telex, e.g. UniKey): sent %r, got %s. "
            "Turn the IME to English (UniKey: E) and start the run again; nothing else was sent."
            % (PROBE, ", ".join("%s %r (Qt keys %s)" % (m, g, "right" if k else "wrong") for m, g, k in tries)))
    finally:
        field.hide()
        field.deleteLater()
