"""Every event the panel fires or asks reaches the controller. `GroomingUI._fire` drops an event nobody listens to without a
word: the Thickness ramp was drawn on screen and never written (PR 179), its tests had called the two ends apart."""
from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tools.fx.grooming import controller as ctl, strand_width as sw  # noqa: E402

from test_grooming_controller import FakeAdapter, RecordingView, app, prefs  # noqa: E402,F401  (pytest fixtures)

FOLDER = Path(ctl.__file__).parent
AT_OPEN = {"poll", "dock"}          # `create_panel` listens to these itself
# Buttons that do nothing today (found 2026-12-16, on main): their controller methods are there, `bind` lacks them.
# Wired one day, they leave this list.
DEAD = {"shell_add_sheet", "shell_mirror_x", "shell_part", "shell_symmetric"}


def _texts(node) -> set[str]:
    """The words an argument can be: a plain string, or either side of an `if`."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return _texts(node.body) | _texts(node.orelse)
    return set()


def _name(call: ast.Call) -> str:
    return getattr(call.func, "attr", getattr(call.func, "id", ""))


def fired(trees: list) -> set[str]:
    """Every event named in a `_fire` / `_ask`, in a call of a helper that fires its `event` argument, or in a drop
    plan's "fire"."""
    out: set[str] = set()
    for tree in trees:
        helpers = {}
        for f in ast.walk(tree):
            if isinstance(f, ast.FunctionDef) and any(
                    isinstance(c, ast.Call) and _name(c) == "_fire" and c.args and isinstance(c.args[0], ast.Name)
                    and c.args[0].id == "event" for c in ast.walk(f)):
                names = [a.arg for a in f.args.args if a.arg != "self"]
                if "event" in names:
                    helpers[f.name] = names.index("event")
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                at = 0 if _name(n) in ("_fire", "_ask") else helpers.get(_name(n))
                if at is not None and len(n.args) > at:
                    out |= _texts(n.args[at])
            elif isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if isinstance(k, ast.Constant) and k.value == "fire" and isinstance(v, ast.Tuple) and v.elts:
                        out |= _texts(v.elts[0])
    return out


def test_every_event_of_the_panel_has_a_handler() -> None:
    adapter = FakeAdapter()
    heard: dict = {}

    class Ui:
        def on(self, event, callback) -> None:
            heard[event] = callback
    ctl.bind(Ui(), ctl.GroomController(adapter, RecordingView(), adapter.node))
    events = fired([ast.parse(p.read_text(encoding="utf-8")) for p in sorted(FOLDER.glob("*.py"))])
    assert len(events) > 120 and {"set_strand_ramp", "effects_set_ramp", "effects_set_param", "shell_edit"} <= events
    assert events - set(heard) - AT_OPEN == DEAD


@pytest.fixture
def panel(app, prefs):  # noqa: F811
    from tools.fx.grooming.ui import GroomingUI
    adapter = FakeAdapter()
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui, adapter.node)
    ctl.bind(ui, c)
    c.refresh()
    yield app, ui, c
    ui.close()


def test_the_thickness_ramp_of_the_panel_is_written_and_reset(panel) -> None:
    app, ui, c = panel
    c.select_locks([1])
    row = ui._props_parts["strand_ramp"]
    row.curve.field.load(sw.preset("Thick middle")["keys"])     # what a drag, a button and the gear's menu end in
    app.processEvents()
    got = c.data().lock(1).overrides.get("strand_ramp")
    assert sw.preset_of(got) == "Thick middle"
    row = ui._props_parts["strand_ramp"]
    assert row.source.text() == "set here, Thick middle"
    row._reset.click()
    app.processEvents()
    assert "strand_ramp" not in c.data().lock(1).overrides


def test_an_effects_ramps_of_the_panel_are_written(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming.ui_ramp import RampEditor

    from test_grooming_effects_panel import _panel
    _adapter, ui, c = _panel(app)
    ui._fire("select", "effect", (c.effects_add("clump"),))
    app.processEvents()
    shape = [[0.0, 0.2, "bspline"], [0.5, 0.9, "constant"], [1.0, 0.4]]
    for name in ("Ramp along the strand", "Profile ramp"):
        ed = next(w for w in ui.findChildren(RampEditor) if w.name == name and w.isVisibleTo(ui))
        ed.field.load(shape)
        app.processEvents()
    e = next(e for e in c.data().effects if e.kind == "clump")
    assert e.ramp["keys"] == shape and e.params["levels"][0]["profile"]["keys"] == shape
    ui.close()
