"""t212: the node menu and Follows selection of the MONO Grooming panel (no Houdini, no Qt)."""
from __future__ import annotations

import pytest

from test_grooming_controller import FakeAdapter, RecordingView
from tools.fx.grooming import controller as ctl
from tools.fx.grooming import node_pick as NP
from tools.fx.grooming.spine import TOOL_DRAW, TOOL_POINTS


class Node:
    def __init__(self, path: str) -> None:
        self._path = path
        self.dead = False

    def path(self) -> str:
        if self.dead:
            raise RuntimeError("deleted")
        return self._path


class SceneAdapter(FakeAdapter):
    """FakeAdapter with several MONO Grooming nodes and Houdini's node selection."""

    def __init__(self) -> None:
        super().__init__()
        self.nodes = [Node("/obj/char_Helen/groom_hair"), Node("/obj/char_Helen/groom_brows"),
                      Node("/obj/char_Mermaid/groom_hair")]
        self.node = self.nodes[0]
        self.picked: list = []
        self.shown: list = []
        self.selected_calls: list = []

    def select_node(self, node) -> None:
        self.selected_calls.append(node.path())
        self.picked = [node]

    def find_nodes(self):
        return [n for n in self.nodes if not n.dead]

    def selected_groom_nodes(self):
        return list(self.picked)

    def show_in_network(self, node) -> None:
        self.shown.append(node.path())


class View(RecordingView):
    held = False
    busy = False

    def pointer_held(self):
        return self.held

    def change_running(self):
        return self.busy


@pytest.fixture
def env():
    adapter = SceneAdapter()
    view = View()
    c = ctl.GroomController(adapter, view, adapter.node)
    return adapter, view, c


# -- pure parts -----------------------------------------------------------------
def test_follow_target_stays_on_the_current_node_when_it_is_selected() -> None:
    assert NP.follow_target("/a", []) is None
    assert NP.follow_target("/a", ["/a"]) is None
    assert NP.follow_target("/a", ["/b", "/a"]) is None     # no jumping between two selected grooms


def test_follow_target_takes_the_node_selected_last() -> None:
    assert NP.follow_target("/a", ["/b"]) == "/b"
    assert NP.follow_target("/a", ["/b", "/c"]) == "/c"
    assert NP.follow_target("", ["/b"]) == "/b"              # no node open: the selection opens one


def test_follow_target_reacts_only_to_a_change_of_the_selection() -> None:
    assert NP.follow_target("/a", ["/b"], ["/b"]) is None    # already there when last looked: not a new choice
    assert NP.follow_target("/a", ["/b"], []) == "/b"
    assert NP.follow_target("/a", ["/b"], ["/c"]) == "/b"
    assert NP.follow_target("/a", ["/b"], None) == "/b"      # nothing seen yet (the toggle just went on)
    assert NP.follow_target("", ["/b"], ["/b"]) == "/b"      # no node open: the selection opens one


def test_switch_blocked_waits_silently_for_a_drag_or_a_cook_and_tells_about_a_tool() -> None:
    assert NP.switch_blocked("select", False, False, False) == ("", False)
    assert NP.switch_blocked("select", False, True, False) == ("held", False)
    assert NP.switch_blocked("select", True, False, False) == ("slider", False)
    assert NP.switch_blocked("select", False, False, True) == ("busy", False)
    assert NP.switch_blocked("paint", False, False, False) == ("Paint", True)
    assert NP.switch_blocked(TOOL_POINTS, False, False, False) == ("Edit points", True)
    assert NP.switch_blocked(TOOL_DRAW, False, False, False) == ("Draw lock", True)
    assert NP.switch_blocked("paint", False, True, False) == ("held", False)   # a held button first: it ends soon


def test_menu_entries_sort_by_path_and_mark_the_open_node() -> None:
    rows = NP.menu_entries(["/obj/b/groom", "/obj/a/groom", "/obj/b/groom"], "/obj/b/groom")
    assert [r["path"] for r in rows] == ["/obj/a/groom", "/obj/b/groom"]
    assert [r["current"] for r in rows] == [False, True]
    assert rows[0]["name"] == "groom" and rows[0]["network"] == "/obj/a"
    assert NP.split_path("/groom") == ("groom", "/")


# -- the controller ---------------------------------------------------------------
def test_node_menu_lists_every_node_and_the_follow_state(env) -> None:
    adapter, view, c = env
    menu = c.node_menu()
    assert [r["path"] for r in menu["nodes"]] == sorted(n.path() for n in adapter.nodes)
    assert [r["path"] for r in menu["nodes"] if r["current"]] == ["/obj/char_Helen/groom_hair"]
    assert menu["follow"] is False and menu["can_show"] is True


def test_pick_node_switches_writes_nothing_and_says_where(env) -> None:
    adapter, view, c = env
    assert c.pick_node("/obj/char_Mermaid/groom_hair")
    assert c.node is adapter.nodes[2]
    assert adapter.writes == []                       # view state: no undo step
    assert "Editing groom_hair in /obj/char_Mermaid" in view.messages[-1][0]
    assert not c.pick_node("/obj/char_Mermaid/groom_hair")   # already there: nothing


def test_pick_node_of_a_node_gone_says_so(env) -> None:
    adapter, view, c = env
    assert not c.pick_node("/obj/nowhere/groom")
    assert view.messages[-1] == ("/obj/nowhere/groom is no longer in the scene", True)
    assert c.node is adapter.nodes[0]


def test_pick_node_ends_the_tool_of_the_old_node(env) -> None:
    adapter, view, c = env
    c.tool = TOOL_POINTS
    assert c.pick_node("/obj/char_Helen/groom_brows")
    assert c.tool != TOOL_POINTS
    assert "Edit points ended" in view.messages[-1][0]


def test_show_in_network_frames_the_panels_node(env) -> None:
    adapter, view, c = env
    assert c.show_in_network()
    assert adapter.shown == ["/obj/char_Helen/groom_hair"]
    assert adapter.writes == []


def test_follow_off_never_switches(env) -> None:
    adapter, view, c = env
    adapter.picked = [adapter.nodes[1]]
    c.poll()
    assert c.node is adapter.nodes[0]


def test_follow_on_switches_to_the_selected_grooming_node(env) -> None:
    adapter, view, c = env
    c.set_follow(True)
    adapter.picked = [adapter.nodes[1]]
    c.poll()
    assert c.node is adapter.nodes[1]
    assert "follows selection" in view.messages[-1][0]
    assert adapter.writes == []


def test_follow_ignores_a_selection_without_grooming_nodes_and_keeps_the_current(env) -> None:
    adapter, view, c = env
    c.set_follow(True)
    adapter.picked = []                           # a scalp, a null...: not MONO Grooming nodes
    c.poll()
    assert c.node is adapter.nodes[0]
    adapter.picked = [adapter.nodes[2], adapter.nodes[0]]   # the current one among them: stay
    c.poll()
    assert c.node is adapter.nodes[0]


def test_follow_waits_while_a_button_is_held_or_a_slider_drags_or_a_change_cooks(env) -> None:
    adapter, view, c = env
    c.set_follow(True)
    adapter.picked = [adapter.nodes[1]]
    said = len(view.messages)
    view.held = True
    c.poll()
    assert c.node is adapter.nodes[0]
    view.held = False
    c._drag_origin = "{}"
    c.poll()
    assert c.node is adapter.nodes[0]
    c._drag_origin = None
    view.busy = True
    c.poll()
    assert c.node is adapter.nodes[0]
    assert len(view.messages) == said             # silent: these end by themselves
    view.busy = False
    c.poll()
    assert c.node is adapter.nodes[1]


def test_follow_refuses_while_a_tool_runs_says_it_once_then_follows_when_it_ends(env) -> None:
    adapter, view, c = env
    c.set_follow(True)
    c.tool = TOOL_POINTS
    adapter.picked = [adapter.nodes[1]]
    c.poll()
    c.poll()
    assert c.node is adapter.nodes[0]
    refusals = [m for m, _e in view.messages if "end Edit points first" in m]
    assert refusals == ["groom_brows is selected: end Edit points first (Esc), then the panel follows it"]
    c.tool = "select"
    c.poll()
    assert c.node is adapter.nodes[1]


def test_follow_refuses_while_painting(env) -> None:
    adapter, view, c = env
    c.set_follow(True)
    c.paint_layer_id = 7
    adapter.picked = [adapter.nodes[2]]
    c.poll()
    assert c.node is adapter.nodes[0]
    assert "end Paint first" in view.messages[-1][0]


def test_follow_opens_a_node_after_the_panels_node_was_deleted(env) -> None:
    adapter, view, c = env
    c.set_follow(True)
    adapter.nodes[0].dead = True
    adapter.picked = [adapter.nodes[1]]
    c.poll()
    assert c.node is adapter.nodes[1]


def test_follow_opens_a_node_when_the_panel_has_none() -> None:
    adapter = SceneAdapter()
    view = View()
    c = ctl.GroomController(adapter, view, None)
    c.set_follow(True)
    adapter.picked = [adapter.nodes[2]]
    c.poll()
    assert c.node is adapter.nodes[2]


def test_create_panel_binds_the_node_menu_events() -> None:
    import inspect
    src = inspect.getsource(ctl.bind) + inspect.getsource(ctl.create_panel)
    for event in ("node_menu", "pick_node", "show_in_network", "set_follow"):
        assert f'"{event}"' in src
    assert "follow_selection" in src


def test_pick_is_not_undone_by_the_selection_already_there(env) -> None:
    """The user's report: the copy selected, the original picked in the menu, the panel jumped back."""
    adapter, view, c = env
    c.set_follow(True)
    adapter.picked = [adapter.nodes[1]]
    c.poll()
    assert c.pick_node("/obj/char_Helen/groom_hair")
    assert adapter.selected_calls == ["/obj/char_Helen/groom_hair"]   # panel and Houdini's selection agree
    c.poll()
    assert c.node is adapter.nodes[0]
    assert adapter.writes == []


def test_pick_holds_when_the_adapter_cannot_select(env) -> None:
    adapter, view, c = env
    c.set_follow(True)
    adapter.picked = [adapter.nodes[1]]
    c.poll()
    adapter.select_node = None
    assert c.pick_node("/obj/char_Helen/groom_hair")
    c.poll()
    assert c.node is adapter.nodes[0]


def test_pick_of_the_open_node_selects_it_too(env) -> None:
    adapter, view, c = env
    assert not c.pick_node("/obj/char_Helen/groom_hair")
    assert adapter.selected_calls == ["/obj/char_Helen/groom_hair"]


def test_a_node_opened_by_the_shelf_or_the_panel_is_not_undone_by_an_old_selection(env) -> None:
    adapter, view, c = env
    adapter.picked = [adapter.nodes[1]]
    c.set_follow(True)          # create_panel: the pref, then the node
    c.set_node(adapter.node)
    c.poll()
    assert c.node is adapter.nodes[0]
    c.set_node(adapter.nodes[2])    # the shelf tool
    c.poll()
    assert c.node is adapter.nodes[2]


def test_follow_takes_a_selection_again_once_it_changed(env) -> None:
    adapter, view, c = env
    c.set_follow(True)
    adapter.picked = [adapter.nodes[1]]
    c.set_node(adapter.node)
    adapter.picked = []
    c.poll()
    adapter.picked = [adapter.nodes[1]]      # clicked away and back
    c.poll()
    assert c.node is adapter.nodes[1]


def test_the_toggle_turned_on_opens_what_is_selected(env) -> None:
    adapter, view, c = env
    adapter.picked = [adapter.nodes[1]]
    c.poll()
    c.set_follow(True)
    c.poll()
    assert c.node is adapter.nodes[1]


def test_the_adapter_selects_alone_without_an_undo_step(monkeypatch) -> None:
    from contextlib import contextmanager
    from apps.houdini import grooming_adapter as A

    calls: list = []

    @contextmanager
    def disabler():
        calls.append("undo off")
        yield
        calls.append("undo on")

    class Hou:
        class undos:
            pass

    Hou.undos.disabler = staticmethod(disabler)

    class N:
        def setSelected(self, on, clear_all_selected=False):
            calls.append(("selected", on, clear_all_selected))

        def setCurrent(self, on, clear_all_selected=False):
            calls.append(("current", on, clear_all_selected))

    monkeypatch.setattr(A, "hou", Hou, raising=False)
    monkeypatch.setattr(A, "_require_hou", lambda: None)
    A.select_node(N())
    assert calls == ["undo off", ("selected", True, True), ("current", True, True), "undo on"]
    assert "select_node" in A.__all__


# -- the panel (offscreen): mockup B, the user's pick ------------------------------
@pytest.fixture
def panel(tmp_path, monkeypatch):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from tools.fx.grooming import ui as ui_mod
    monkeypatch.setattr(ui_mod, "PREFS_PATH", str(tmp_path / "grooming_prefs.json"))
    adapter = SceneAdapter()
    ui = ui_mod.GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_follow(ui.follow_selection())
    c.set_node(adapter.node)
    ui.resize(400, 820)
    ui.show()
    for _ in range(4):
        app.processEvents()
    yield app, adapter, ui, c, ui_mod
    ui.close()


def test_the_node_row_names_the_node_and_its_network(panel) -> None:
    app, adapter, ui, c, U = panel
    assert ui._node_chip.text() == "groom_hair"
    assert ui._node_net.text() == "/obj/char_Helen"
    assert ui._node_chip.isVisible() and ui._follow_btn.isVisible()
    c.pick_node("/obj/char_Mermaid/groom_hair")
    assert ui._node_net.text() == "/obj/char_Mermaid"


def test_follow_selection_is_on_by_default_and_the_toggle_is_saved(panel) -> None:
    app, adapter, ui, c, U = panel
    assert ui.follow_selection() is True and ui._follow_btn.isChecked() and c.follow is True
    ui._follow_btn.click()
    assert c.follow is False and ui.follow_selection() is False
    assert U.load_prefs()["follow_selection"] is False
    assert adapter.writes == []                    # view state: nothing on the node


def test_the_node_menu_lists_the_nodes_and_a_pick_switches(panel) -> None:
    app, adapter, ui, c, U = panel
    from tools.fx.grooming import ui_nodepick as NPU
    NPU.fill_node_menu(ui, ui._node_menu, with_follow=False)
    texts = [a.text() for a in ui._node_menu.actions() if not a.isSeparator()]
    assert texts[:3] == ["groom_brows\t/obj/char_Helen", "groom_hair\t/obj/char_Helen", "groom_hair\t/obj/char_Mermaid"]
    assert [a.isChecked() for a in ui._node_menu.actions()[:3]] == [False, True, False]
    assert texts[-1] == "Show in Network Editor"
    assert not ui._node_menu.toolTipsVisible()     # nothing is cut: a tip only covered the rows
    ui._node_menu.actions()[0].trigger()
    assert c.node is adapter.nodes[1]
    NPU.fill_node_menu(ui, ui._node_menu, with_follow=False)
    ui._node_menu.actions()[-1].trigger()
    assert adapter.shown == ["/obj/char_Helen/groom_brows"]


def test_is_busy_covers_a_change_before_its_line_shows(panel) -> None:
    app, adapter, ui, c, U = panel
    ui.set_busy("Detect locks")
    assert ui.change_running() and not ui.is_busy()   # running before its line shows
    ui.set_busy(None)
    assert not ui.change_running()
