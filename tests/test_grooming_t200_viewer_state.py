"""t200 (t199 lag audit), group viewer_state: P3 the panel's poll right after a viewer state's write, OL23 the toolbar's
Tool menu echo, OL1 no live write on a drag's release event. The state imports hou: its methods are read from its
source and run with stand-ins, as test_grooming_mesh_display_cook does."""
from __future__ import annotations

import ast
import contextlib
import os
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tools.fx.grooming import config, controller as ctl, points_keys as pk  # noqa: E402

from test_grooming_controller import FakeAdapter, RecordingView, app, prefs  # noqa: E402,F401  (pytest fixtures)

ROOT = Path(__file__).resolve().parents[1]
STATE_SRC = (ROOT / "apps" / "houdini" / "grooming_points_state.py").read_text(encoding="utf-8")


def _method_node(name: str) -> ast.FunctionDef:
    for node in ast.walk(ast.parse(STATE_SRC)):
        if isinstance(node, ast.ClassDef) and node.name == "PointsTool":
            for f in node.body:
                if isinstance(f, ast.FunctionDef) and f.name == name:
                    return f
    raise KeyError(name)


def _state_method(name: str, **globs):
    """`PointsTool.<name>` as a plain function over the given module globals."""
    f = _method_node(name)
    f.decorator_list = []
    ns = dict(globs)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[f], type_ignores=[])), "<%s>" % name, "exec"), ns)
    return ns[name]


@pytest.fixture(autouse=True)
def _record():
    saved = pk.STATE.as_dict()
    yield
    for k, v in saved.items():
        setattr(pk.STATE, k, v)


# ---------------------------------------------------------------------------------------------------- OL23
def test_ol23_the_tool_menus_echo_is_the_records_tool_as_token_or_index() -> None:
    rec = pk.ToolRecord()
    rec.tool = pk.TOOL_SELECT
    for value in (pk.TOOL_SELECT, 0, "0", 0.0, "0.0"):
        assert pk.field_echo("tool", value, rec), value
    for value in (pk.TOOL_POINTS, 1, "1", 3, 4, -1, "-1", "abc", None, float("nan"), float("inf")):
        assert not pk.field_echo("tool", value, rec), value
    rec.tool = pk.TOOL_DRAW
    assert pk.field_echo("tool", pk.TOOL_DRAW, rec) and pk.field_echo("tool", pk.TOOLS.index(pk.TOOL_DRAW), rec)
    assert not pk.field_echo("tool", pk.TOOL_SELECT, rec)


class _Bar:
    """The state's toolbar bookkeeping as `onParmChangeEvent` reads it."""

    def __init__(self, shown_tool: str, put: dict) -> None:
        self.bar_put = dict(put)
        self.toolbar_shown = {"tool": shown_tool}
        self.shows = 0
        self.order: list = []
        self.locks: dict = {}

    def queue_show(self) -> None:
        self.shows += 1


def _on_parm_change(errors: list):
    def never(*a, **k):
        raise AssertionError("not for the Tool menu")
    return _state_method("onParmChangeEvent", pk=pk, STATS={}, set_through=never, _sds=never, _ga=never,
                         _note=errors.append, traceback=traceback)


def test_ol23_an_echo_of_the_tool_keeps_bar_put_and_shows_nothing_again() -> None:
    """q16: Edit points ended with exit_tool(leave_viewer=False), the viewer still in the node's state: the toolbar's
    write of Select came back as onParmChangeEvent("tool", "select"), which dropped `bar_put` and showed again, which
    wrote it again: 16-18 shows and viewport redraws a second, idle. An echo of the record's tool now ends there."""
    errors: list = []
    ev = _on_parm_change(errors)
    pk.STATE.tool = pk.TOOL_SELECT
    for value in (pk.TOOL_SELECT, 0, "0"):
        bar = _Bar(pk.TOOL_SELECT, {"tool": "0"})
        ev(bar, {"parm_name": "tool", "parm_value": value})
        assert bar.bar_put == {"tool": "0"} and bar.shows == 0 and not errors, value
    # a tool the record does not hold is no echo: the toolbar shows the true value again, as before
    pk.STATE.tool = pk.TOOL_POINTS
    bar = _Bar(pk.TOOL_SELECT, {"tool": "0"})
    ev(bar, {"parm_name": "tool", "parm_value": pk.TOOL_SELECT})
    assert bar.bar_put == {} and bar.shows == 1 and not errors


# ---------------------------------------------------------------------------------------------------- OL1
class _Parm:
    def __init__(self, text: str) -> None:
        self.text = text

    def unexpandedString(self) -> str:      # noqa: N802
        return self.text

    def set(self, value) -> None:
        self.text = value


class _Node:
    def __init__(self) -> None:
        self.data = _Parm("data before the drag")
        self.cooks = 0

    def parm(self, name: str) -> _Parm:
        assert name == config.DATA_PARM
        return self.data

    def cook(self) -> None:
        self.cooks += 1


class _Ga:
    def __init__(self) -> None:
        self.previews: list = []

    def shown_as_mesh(self, node, ids) -> bool:
        return True

    def set_drag_preview(self, node, ids, factor: float = 1.0) -> None:
        self.previews.append((ids, factor))

    def live_writes(self):
        return contextlib.nullcontext()


def _live_write(ga: _Ga, errors: list):
    hou = SimpleNamespace(undos=SimpleNamespace(disabler=contextlib.nullcontext))
    return _state_method("_live_write", time=time, LIVE_MESH_S=0.0, pk=pk, _ga=lambda: ga, config=config, hou=hou,
                         _Nothing=contextlib.nullcontext, _note=errors.append, traceback=traceback, STATS={})


def test_ol1_the_release_events_tick_writes_nothing_live_once_a_tick_wrote() -> None:
    """The release event runs the drag's tick first (its last value, which the release writes); a live write there
    was put back by `_live_back` at once, before the release's one write: 54-132 ms thrown away after a still hand."""
    ga, errors = _Ga(), []
    live = _live_write(ga, errors)
    tool = SimpleNamespace(node=_Node(), writing=False)
    writes: list = []
    rec: dict = {}
    live(tool, rec, [7], lambda: writes.append("tick"))
    assert writes == ["tick"] and rec["data0"] == "data before the drag" and tool.node.cooks == 1
    assert ga.previews == [([7], 1.0)]
    rec["releasing"] = True
    live(tool, rec, [7], lambda: writes.append("release"))
    assert writes == ["tick"] and tool.node.cooks == 1 and ga.previews == [([7], 1.0)]
    # released on the drag's first tick (no live write yet): written as before, `_live_back` takes it back the same
    flick: dict = {"releasing": True}
    live(tool, flick, [7], lambda: writes.append("flick"))
    assert writes == ["tick", "flick"] and flick["data0"] == "data before the drag" and not errors


def test_ol1_the_release_event_is_marked_before_its_tick() -> None:
    mouse = ast.unparse(_method_node("_mouse"))
    mark = "c['releasing'] = not left or picked or reason == hou.uiEventReason.Changed"
    assert mark in mouse
    assert mouse.index(mark) < mouse.index("self._drag(c, mx, my, o, d, M)") < mouse.rindex(
        "self._release(mx, my, M, size)")
    write = ast.unparse(_method_node("_live_write"))
    assert "if rec.get('releasing') and 'data0' in rec:" in write
    assert "pk.STATE.live_hair or" in write and "LIVE_MESH_S" in write


# ---------------------------------------------------------------------------------------------------- P3
class _SoonView(RecordingView):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list = []

    def set_busy(self, what) -> None:
        self.calls.append(("busy", what))

    def poll_soon(self) -> None:
        self.calls.append(("poll_soon",))


def test_p3_a_state_write_asks_for_the_poll_after_its_cook_and_never_polls_inside() -> None:
    """The panel showed a release or a draw at its next 400 ms poll (0-400 ms of waiting): the state's write now asks
    the view for that poll at once. The poll runs from the view's loop, after the state's handler (which reads its
    record and the node after the write): never inside the hook."""
    adapter = FakeAdapter()
    view = _SoonView()
    c = ctl.GroomController(adapter, view, adapter.node)
    polled: list = []
    c.poll = lambda: polled.append(1)
    before = c._last_json
    c._on_state_write(adapter.node, {"locks": [1], "message": "Moved"})
    assert view.calls[-3:] == [("busy", "Lock shape"), ("busy", None), ("poll_soon",)]
    assert not polled and c._last_json == before


def test_p3_a_record_change_alone_still_waits_for_the_timer() -> None:
    adapter = FakeAdapter()
    view = _SoonView()
    c = ctl.GroomController(adapter, view, adapter.node)
    c._on_tool_record(SimpleNamespace(tool=pk.TOOL_POINTS, message="Turned"))
    assert ("poll_soon",) not in view.calls and c._tool_dirty


def test_p3_a_view_without_poll_soon_or_a_failing_one_leaves_the_write_as_it_was() -> None:
    adapter = FakeAdapter()
    c = ctl.GroomController(adapter, RecordingView(), adapter.node)
    c._on_state_write(adapter.node, None)

    def broken() -> None:
        raise RuntimeError("the panel's C++ object is gone")
    view = _SoonView()
    view.poll_soon = broken
    ctl.GroomController(adapter, view, adapter.node)._on_state_write(adapter.node, None)


def test_p3_the_panels_poll_soon_is_the_timers_poll_on_the_next_loop_turn(app, prefs) -> None:  # noqa: F811
    from PySide6.QtWidgets import QApplication

    from tools.fx.grooming.ui import GroomingUI

    def spin(want: int) -> None:
        end = time.perf_counter() + 1.0
        while len(got) < want and time.perf_counter() < end:
            QApplication.processEvents()
        for _ in range(3):
            QApplication.processEvents()

    ui = GroomingUI()
    got: list = []
    ui.on("poll", lambda: got.append(1))
    ui.show()
    ui.poll_soon()                      # the panel does not poll yet: nothing, as its timer
    spin(1)
    assert got == []
    ui.start_polling(3_600_000)         # polling; the timer's own tick an hour away
    ui.poll_soon()
    assert got == []                    # never inside the caller (the viewer state's handler)
    spin(1)
    assert got == [1]
    ui.hide()
    ui.poll_soon()
    spin(2)
    assert got == [1]                   # hidden: no poll, as the timer
    ui.close()
