"""MONO Grooming P5 from Select too (the user, 2026-12-06): L = Draw lock, B = Paint as Houdini hotkeys outside the
node's own viewer state, shipped as config/Hotkeys default bindings of two shelf tools. Real key presses are a GUI
check (tests/houdini/grooming/accept_lb_hotkeys_gui.py)."""
from __future__ import annotations

import importlib
import json
import os
import sys
import types
import xml.dom.minidom

import pytest

from tools.fx.grooming import workspace as ws

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_l_draws_a_lock_and_b_paints():
    assert {(e, k) for e, k, _t, _l in ws.HOTKEYS} == {("draw", "L"), ("paint", "B")}
    assert all(e in ws.entry_ids() for e, *_ in ws.HOTKEYS)          # the radial menu's own entries run
    assert ws.HOTKEY_CONTEXT == "h.pane.gview"
    assert ws.hotkey_symbol("monofx_grooming_paint") == "h.pane.gview.tool:monofx_grooming_paint"


def test_the_key_acts_on_a_selected_node_first_then_the_displayed_one():
    assert ws.hotkey_target(["a", "b"], "d") == "a"
    assert ws.hotkey_target([], "d") == "d"
    assert ws.hotkey_target([], None) is None


def test_the_shelf_holds_the_two_tools_off_the_shelf_tab():
    doc = xml.dom.minidom.parse(os.path.join(ROOT, "toolbar", "MonoFX.shelf"))
    tools = {t.getAttribute("name"): t for t in doc.getElementsByTagName("tool")}
    members = {m.getAttribute("name") for m in doc.getElementsByTagName("memberTool")}
    for entry, _key, tool, _label in ws.HOTKEYS:
        assert tool in tools and tool not in members
        script = tools[tool].getElementsByTagName("script")[0].firstChild.data
        assert f'grooming_workspace.hotkey("{entry}")' in script
        # only a tool in the viewer's Tab menu gets its h.pane.gview.tool: command (GUI run lb1), and only in SOP
        ctx = tools[tool].getElementsByTagName("toolMenuContext")
        assert [c.getAttribute("name") for c in ctx] == ["viewer"]
        assert [n.firstChild.data for n in ctx[0].getElementsByTagName("contextNetType")] == ["SOP"]


def _hotkey_file(name):
    with open(os.path.join(ROOT, "config", "Hotkeys", name), encoding="utf-8") as fh:
        return json.load(fh)


def test_the_suite_binds_l_and_b_in_the_scene_viewer_only():
    binds = _hotkey_file("HotkeyDefaultBindings.json")
    assert binds["version"] == 2
    assert [c["symbol"] for c in binds["contexts"]] == [ws.HOTKEY_CONTEXT]      # no other context, no state's
    got = {b["action"]: b["keys"] for b in binds["contexts"][0]["bindings"]}
    assert got == {ws.hotkey_symbol(tool): [key] for _e, key, tool, _l in ws.HOTKEYS}


def test_every_bound_action_is_declared_with_a_label():
    acts = _hotkey_file("HotkeyActions.json")
    assert acts["version"] == 1
    declared = {a["symbol"]: a["label"] for c in acts["categories"] if c["symbol"] == ws.HOTKEY_CONTEXT
                for a in c["actions"]}
    assert set(declared) == {ws.hotkey_symbol(tool) for _e, _k, tool, _l in ws.HOTKEYS}
    assert all(lbl.startswith("MONO Grooming: ") for lbl in declared.values())


def test_the_installer_ships_config():
    iss = open(os.path.join(ROOT, "build", "installer", "MonoFXSuite.iss"), encoding="utf-8", errors="replace").read()
    assert r'Source: "..\..\config\*"; DestDir: "{app}\config"' in iss and "recursesubdirs" in iss


@pytest.fixture
def gw(monkeypatch):
    said = []
    fake = types.ModuleType("hou")
    fake.session = types.SimpleNamespace()
    fake.ui = types.SimpleNamespace(setStatusMessage=lambda text, *a, **k: said.append(text))
    fake.severityType = types.SimpleNamespace(Warning=1, Message=0)
    monkeypatch.setitem(sys.modules, "hou", fake)
    monkeypatch.delitem(sys.modules, "apps.houdini.grooming_workspace", raising=False)
    mod = importlib.import_module("apps.houdini.grooming_workspace")
    yield mod, said
    sys.modules.pop("apps.houdini.grooming_workspace", None)


def test_no_node_in_a_sop_network_says_how_and_does_nothing(gw):
    mod, said = gw
    mod.hotkey_target = lambda: (None, True)
    assert mod.hotkey("draw") is False and said == [ws.NO_TARGET]


def test_no_node_outside_sop_says_nothing(gw):
    mod, said = gw
    mod.hotkey_target = lambda: (None, False)
    assert mod.hotkey("paint") is False and said == []


def test_a_failure_is_said_and_kept_never_raised(gw):
    mod, said = gw

    def boom():
        raise RuntimeError("no viewer")
    mod.hotkey_target = boom
    assert mod.hotkey("draw") is False
    assert said and "draw failed: no viewer" in said[-1]
    assert "RuntimeError" in mod._kept()["errors"][-1]


def test_a_radial_paint_with_no_paint_layer_says_why_on_the_status_line(gw, monkeypatch):
    """075's item 5: the reason goes to Houdini's status line too, again once the radial menu has closed."""
    from tools.fx.grooming.layers import PAINT_NEEDS
    mod, said = gw
    later = []
    monkeypatch.setitem(sys.modules, "hdefereval", types.SimpleNamespace(executeDeferred=later.append))
    panel = []

    class View:
        def set_message(self, text, error=False):
            panel.append((text, error))

    class C:
        node = object()
        paint_layer_id = None
        view = View()

        def toggle_paint(self):
            self.view.set_message(PAINT_NEEDS, error=True)
            return False

    c = C()
    mod.controller = lambda: c
    assert mod.radial("paint") is False
    assert panel == [(PAINT_NEEDS, True)]
    assert said == ["MONO Grooming: " + PAINT_NEEDS]
    assert len(later) == 1
    later[0]()
    assert said[-1] == said[0] and len(said) == 2
    assert "set_message" not in vars(c.view)        # the view's own method again
