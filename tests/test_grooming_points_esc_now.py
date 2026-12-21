"""t173 (session 113, the user's "Mở session 113 sửa đi", 2026-12-10): three Edit points key bugs found by 112's GUI
scripts, all from the application key filter handing its work to hdefereval. In a GUI Houdini a deferred call ran only
at the NEXT input event (112's real-input run: the HUD record after R still held T's read; Esc counted, its step came
with the next Esc), so:
1. Esc during a drag ran after the release: the drag had written its undo step, then the late Esc stepped Edit back.
2. The HUD named the mode of the key before (R -> Section, E -> Rotate, T -> Scale).
3. The first Esc after a focus change seemed swallowed (each Esc acted one press late).
The filter now runs Esc and T / R / E at once, as the state's own `onKeyTransitEvent` already ran `escape()`; the HUD
is shown at once and T / R / E name their mode before Houdini's handle settings are read."""
from __future__ import annotations

import sys
import types
from unittest import mock

import pytest

from tools.fx.grooming import points_keys as pk


@pytest.fixture()
def S(monkeypatch):
    monkeypatch.setitem(sys.modules, "hou", sys.modules.get("hou") or mock.MagicMock())
    from apps.houdini import grooming_points_state as S
    rec = pk.ToolRecord()
    monkeypatch.setattr(pk, "STATE", rec)
    pk.update(rec, tool=pk.TOOL_POINTS, step=pk.STEP_EDIT, mode="move")
    monkeypatch.setitem(S.LIVE, "esc_at", -1e9)
    monkeypatch.setitem(S.LIVE, "key_at", {})
    monkeypatch.setattr(S, "_on", lambda: True)
    monkeypatch.setattr(S, "_menu_takes_esc", lambda: False)
    monkeypatch.setattr(S, "_close_display_options", lambda: False)
    monkeypatch.setattr(S, "_esc_elsewhere", lambda: False)
    deferred = []
    monkeypatch.setattr(S, "_defer", lambda fn: deferred.append(fn))
    S._test_deferred = deferred
    monkeypatch.setitem(S.STATS, "esc", 0)
    return S


def _key(qt_key, kind=None, text=""):
    from PySide6 import QtCore, QtGui
    return QtGui.QKeyEvent(kind or QtCore.QEvent.KeyPress, qt_key, QtCore.Qt.NoModifier, text)


def _esc(S, kinds=("override", "press")):
    from PySide6 import QtCore
    f = S._key_filter()
    took = []
    for k in kinds:
        kind = QtCore.QEvent.ShortcutOverride if k == "override" else QtCore.QEvent.KeyPress
        took.append(f.eventFilter(None, _key(QtCore.Qt.Key_Escape, kind)))
    return took


class _State:
    """The parts of PointsTool that `escape` and the key paths touch."""

    def __init__(self, cur=None, hdrag=None):
        self.cur, self.hdrag = cur, hdrag
        self.calls = []
        self.preview, self.tilt_preview, self.tilt_signs = {"x": 1}, 1.0, {1: 1}
        self.section_preview, self.box, self.ring_key = ("width", 2.0), (0, 0, 1, 1), "k"
        self.handle = None
        self.picks = pk.Picks([1], {1: [2]})

    def _live_back(self, rec):
        self.calls.append(("live_back", dict(rec) if rec else rec))

    def _draw_box(self):
        self.calls.append("draw_box")

    def redraw(self):
        self.calls.append("redraw")

    def _step_event(self, event):
        self.calls.append(("step_event", event))

    def show(self):
        self.calls.append("show")


def test_esc_during_a_disc_or_ring_drag_drops_it_at_once(S, monkeypatch):
    """b6b disc / ring, b7i: the drag is cancelled while the button is still down, so its release writes nothing."""
    for kind in ("move", "tilt", "sdrag"):
        st = _State(cur={"kind": kind, "events": 3, "moved": True, "press_px": (1, 2), "t0": 0.0, "data0": "{}"})
        monkeypatch.setattr(S, "running", lambda st=st: st)
        S.LIVE["esc_at"] = -1e9
        assert _esc(S) == [True, True]
        assert st.cur["kind"] == pk.GESTURE_CANCELLED and st.cur["was"] == kind, kind
        assert ("live_back", {"kind": kind, "events": 3, "moved": True, "press_px": (1, 2), "t0": 0.0,
                              "data0": "{}"}) in st.calls          # a live drag's data put back
        assert ("step_event", "esc") not in st.calls and pk.STATE.step == pk.STEP_EDIT
        assert not [fn for fn in S._test_deferred if fn is S.escape]


def test_esc_during_houdinis_handle_drag_cancels_it_at_once(S, monkeypatch):
    """b6b handle: the drag is marked cancelled before the release, so onEndHandleToState writes nothing."""
    h = {"t0": 0.0, "base": {}, "worlds": {1: "w"}, "committed": False}
    st = _State(hdrag=h)
    monkeypatch.setattr(S, "running", lambda: st)
    monkeypatch.setattr(S, "_say", lambda text: None)
    _esc(S)
    assert h["cancelled"] is True and h["worlds"] is None
    assert ("step_event", "esc") not in st.calls


def test_the_first_esc_steps_at_once(S, monkeypatch):
    """p1 / k5: with nothing dragged, the first Esc is the step (Edit -> Select), not one press later."""
    st = _State()
    monkeypatch.setattr(S, "running", lambda: st)
    took = _esc(S)
    assert took == [True, True]
    assert st.calls == [("step_event", "esc")]                # one step for the two sights of one press
    assert S.STATS["esc"] == 1 and S.STATS["escape"][-1] == "step"
    S.LIVE["esc_at"] = -1e9                                    # the next press
    _esc(S, kinds=("press",))
    assert st.calls == [("step_event", "esc")] * 2


def test_a_taken_mode_key_sets_the_mode_and_shows_the_hud_at_once(S, monkeypatch):
    """b6d (handle parked: the filter takes T / R / E): the record and the HUD follow the key itself."""
    from PySide6 import QtCore
    st = _State()
    modes = []
    st.set_handle_mode = lambda mode: (modes.append(mode), pk.update(mode=mode))
    st.handle = None
    st.scene_viewer = types.SimpleNamespace(qtScreenGeometry=lambda: types.SimpleNamespace(contains=lambda p: True))
    monkeypatch.setattr(S, "running", lambda: st)
    monkeypatch.setattr(S, "_say", lambda text: None)
    S.LIVE["test_cursor"] = (1, 1)
    try:
        f = S._key_filter()
        for key, want in ((QtCore.Qt.Key_R, "rotate"), (QtCore.Qt.Key_E, "scale"), (QtCore.Qt.Key_T, "move")):
            S.LIVE["key_at"] = {}
            assert f.eventFilter(None, _key(key, QtCore.QEvent.ShortcutOverride)) is True
            assert f.eventFilter(None, _key(key)) is True
            assert modes[-1] == want and pk.STATE.mode == want
            assert st.calls[-1] == "show"
    finally:
        S.LIVE.pop("test_cursor", None)
    assert not S._test_deferred


def test_a_seen_mode_key_names_its_own_mode_over_the_handles_old_setting(S, monkeypatch):
    """b6d (handle shown: Houdini's handle takes T / R / E after the filter): the handle's settings still hold the mode
    before the key when the filter reads them, so the key's own mode wins, and the HUD shows it at once."""
    st = _State()
    st.handle = types.SimpleNamespace(settingValue=lambda name: {"translate": 1, "rotate": 0, "scale": 0}[name])
    st._section_mode = lambda: False
    st._mode_changed = lambda: st.calls.append("changed")
    st._sync_handle_mode = lambda key: S.PointsTool._sync_handle_mode(st, key)
    st.scene_viewer = types.SimpleNamespace(qtScreenGeometry=lambda: types.SimpleNamespace(contains=lambda p: True))
    monkeypatch.setattr(S, "running", lambda: st)
    from PySide6 import QtGui
    monkeypatch.setattr(QtGui.QCursor, "pos", staticmethod(lambda: (1, 1)))
    S.PointsTool._sync_handle_mode(st, "r")
    assert pk.STATE.mode == "rotate" and st.calls == ["changed"]
    S._mode_key_seen("e")
    assert pk.STATE.mode == "scale" and st.calls[-2:] == ["changed", "show"]
    S.PointsTool._sync_handle_mode(st, "w")                 # not a mode key: the handle's settings decide
    assert pk.STATE.mode == "move"


def test_the_filter_reads_t_r_e_at_once(S, monkeypatch):
    """The filter's sight of T / R / E (handle shown) runs `_mode_key_seen` at once, not deferred."""
    from PySide6 import QtCore
    seen = []
    monkeypatch.setattr(S, "_mode_key_seen", lambda k: seen.append(k))
    monkeypatch.setattr(S, "_viewport_key", lambda *a: False)
    f = S._key_filter()
    assert f.eventFilter(None, _key(QtCore.Qt.Key_E)) is False      # never taken: Houdini's handle gets it
    assert seen == ["e"] and not S._test_deferred


def test_the_shell_tools_p_enter_backspace_del_go_to_the_shell_tool_not_houdini(S, monkeypatch):
    """Lead 105 (2026-12-12): with the Shell tool on, P (Houdini's floating parameter pane), Enter, Backspace and Del
    over the viewer are taken by the filter (ShortcutOverride accepted) and handed to `grooming_loft_state.key`; with it
    off P is left to Houdini."""
    from PySide6 import QtCore
    st = _State()
    st.node = object()
    st.scene_viewer = types.SimpleNamespace(qtScreenGeometry=lambda: types.SimpleNamespace(contains=lambda p: True))
    monkeypatch.setattr(S, "running", lambda: st)
    got = []
    loft = types.SimpleNamespace(on=lambda node=None: True, key=lambda state, name: got.append(name) or True)
    monkeypatch.setattr(S, "_cap", lambda: loft)
    S.LIVE["test_cursor"] = (1, 1)
    try:
        f = S._key_filter()
        for key, name in ((QtCore.Qt.Key_P, "p"), (QtCore.Qt.Key_Return, "enter"),
                          (QtCore.Qt.Key_Backspace, "backspace"), (QtCore.Qt.Key_Delete, "delete")):
            S.LIVE["key_at"] = {}
            over = _key(key, QtCore.QEvent.ShortcutOverride)
            assert f.eventFilter(None, over) is True and over.isAccepted()
            assert f.eventFilter(None, _key(key)) is True
            for fn in S._test_deferred:
                fn()
            S._test_deferred.clear()
            assert got[-1] == name
        loft.on = lambda node=None: False                       # Shell tool off: P is Houdini's again
        S.LIVE["key_at"] = {}
        assert f.eventFilter(None, _key(QtCore.Qt.Key_P, QtCore.QEvent.ShortcutOverride)) is False
    finally:
        S.LIVE.pop("test_cursor", None)
