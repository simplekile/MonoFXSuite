"""SHELLS and the effect shelf hidden by default (the user, 2026-12-16): the Display menu, what stays in reach without
them. The Qt panel offscreen, no Houdini."""

from __future__ import annotations

import pytest

from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl

from test_grooming_controller import app, prefs  # noqa: F401  (pytest fixtures)
from test_grooming_effects_panel import _panel
from test_grooming_shells_panel import ShellAdapter

FRINGE = ("group", "fringe")


@pytest.fixture
def panel(app, prefs):  # noqa: F811
    adapter, ui, c = _panel(app)
    yield adapter, ui, c
    ui.close()


def _acts(menu) -> dict:
    return {a.text().split("\t")[0]: a for a in menu.actions() if a.text()}


def _fill(ui, name):
    from tools.fx.grooming import ui_menubar as MB
    return _acts(MB.fill(ui, name))


def _skin_menu(ui, key=FRINGE):
    from PySide6.QtWidgets import QMenu
    from tools.fx.grooming import ui as U, ui_shelf as SF
    menu = QMenu(ui)
    ui._fire("pick_cell", *key, "skin", keep=True)              # what opening the menu does first
    SF.cell_menu(ui, ui._rows[key].data(U.COL_NAME, U.ROLE_ROW), "skin", menu)
    return menu


def test_both_are_off_until_picked_and_the_pick_is_kept(panel, app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming.ui import GroomingUI, load_prefs
    adapter, ui, c = panel
    writes = len(adapter.writes)
    for w in (ui._shells_box, ui._shelf, ui._stack_on):
        assert not w.isVisibleTo(ui)
    acts = _fill(ui, "Display")
    assert not acts["Shells"].isChecked() and not acts["Effect shelf"].isChecked()
    acts["Shells"].trigger()
    acts["Effect shelf"].trigger()
    for w in (ui._shells_box, ui._shelf, ui._stack_on):
        assert w.isVisibleTo(ui)
    assert _fill(ui, "Display")["Shells"].isChecked() and _fill(ui, "Display")["Effect shelf"].isChecked()
    assert load_prefs() == {"show_shells": True, "show_effect_shelf": True} and len(adapter.writes) == writes
    again = GroomingUI()
    assert again._shelf.isVisibleTo(again) and again._shells_box.isVisibleTo(again)
    again.close()


@pytest.mark.parametrize("width", [400, 760, 1150])
def test_hiding_leaves_no_gap_at_once(app, prefs, width) -> None:  # noqa: F811
    adapter, ui, c = _panel(app, width)
    try:
        def top():
            return ui._tree.mapTo(ui._tree_pane, ui._tree.rect().topLeft()).y()
        low = top()
        ui.set_shells_shown(True)
        ui.set_shelf_shown(True)
        app.processEvents()
        assert top() > low + 60
        ui.set_shells_shown(False)
        ui.set_shelf_shown(False)
        assert top() == low                  # before Qt's own next layout
        app.processEvents()
        assert top() == low and ui._count_label.text() == ui._count_label.full_text()
    finally:
        ui.close()


def test_solo_off_stays_without_the_shelf(panel, app) -> None:  # noqa: F811
    adapter, ui, c = panel
    c.pick_cell(*FRINGE, "guide")
    c.effects_solo(c.effects_add("curl"))
    app.processEvents()
    off = ui._fx_solo_bar
    assert off.isVisible() and not ui._stack_on.isVisible()
    assert off.mapTo(ui._tree_head, off.rect().topRight()).x() >= ui._tree_head.width() - 4
    off.click()
    assert not c.solo_ids


def test_a_node_with_shells_shows_them_anyway_and_the_last_one_gone_hides_it(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming.ui import GroomingUI
    a, ui = ShellAdapter(), GroomingUI()
    c = ctl.GroomController(a, ui)
    ctl.bind(ui, c)
    try:
        assert not ui._shells_box.isVisibleTo(ui)
        c.set_node(a.node)
        assert ui._shells_box.isVisibleTo(ui) and len(ui._shell_rows.rows) == 2
        ui.set_shells_shown(False)
        assert ui._shells_box.isVisibleTo(ui) and "stays while this node has shells" in ui._message_full
        for row in list(ui._shell_rows.rows):
            c.shell_delete(row["id"])
            c.shell_delete(row["id"])
        assert not ui._shell_rows.rows and not ui._shells_box.isVisibleTo(ui)
    finally:
        ui.close()


def test_the_first_shell_is_added_from_the_tools_menu(panel) -> None:
    adapter, ui, c = panel
    fired = []
    ui.on("shell_add_cap", lambda: fired.append("cap"))
    ui.on("shell_add_sheet", lambda: fired.append("sheet"))
    acts = _fill(ui, "Tools")
    acts["Add cap"].trigger()
    acts["Add sheet"].trigger()
    assert fired == ["cap", "sheet"]


def test_density_and_both_masks_are_in_the_skin_cells_menu(panel) -> None:
    """They were greyed there always: the menu picks the row, and the rule asked for a picked layer."""
    adapter, ui, c = panel
    acts = _acts(_skin_menu(ui))
    assert not acts["Add paint mask"].isEnabled() and "needs a density layer" in acts["Add paint mask"].text()
    acts["Add density"].trigger()
    first = c.data().density_layers()[0]
    assert (first.scope, first.group) == ("group", "fringe")
    for kind in ("paint", "fill"):
        act = _acts(_skin_menu(ui))[f"Add {kind} mask"]
        assert act.isEnabled() and act.text().endswith(f"on {first.name}")
        act.trigger()
    assert [m.kind for m in c.data().mask_layers(first.id)] == ["paint", "fill"]
    _acts(_skin_menu(ui))["Add density"].trigger()               # two layers: it asks which one
    sub = _acts(_skin_menu(ui))["Add fill mask"].menu()
    assert len(sub.actions()) == 2
    _acts(sub)[first.name].trigger()
    assert [m.kind for m in c.data().mask_layers(first.id)] == ["paint", "fill", "fill"]


def test_density_and_both_masks_are_in_the_effects_menu(panel) -> None:
    adapter, ui, c = panel
    c.pick_cell(*FRINGE, "skin")
    assert not _fill(ui, "Effects")["New paint mask"].isEnabled()
    _fill(ui, "Effects")["New density layer"].trigger()          # it is picked now: the masks go on it
    layer = c.data().density_layers()[0]
    _fill(ui, "Effects")["New paint mask"].trigger()
    c.pick_cell(*FRINGE, "skin")                                 # only the row picked: its one layer
    _fill(ui, "Effects")["New fill mask"].trigger()
    assert [m.kind for m in c.data().mask_layers(layer.id)] == ["paint", "fill"]


def test_every_effect_is_in_the_guide_cells_menu_and_the_effects_menu(panel) -> None:
    from PySide6.QtWidgets import QMenu
    from tools.fx.grooming import ui as U, ui_shelf as SF
    adapter, ui, c = panel
    for kind in config.EFFECT_ADDABLE:
        n = len(c.data().added_effects())
        menu = SF.cell_menu(ui, ui._rows[FRINGE].data(U.COL_NAME, U.ROLE_ROW), "guide", QMenu(ui))
        menu.kinds[kind].trigger()
        c.pick_cell("group", "back", "guide")
        _acts(_fill(ui, "Effects")["Add effect"].menu())[config.EFFECT_LABELS[kind]].trigger()
        new = c.data().added_effects()[n:]
        assert sorted((e.kind, e.group) for e in new) == [(kind, "back"), (kind, "fringe")]


def test_the_words_name_the_plus_and_the_right_click_not_the_shelf(panel, app) -> None:  # noqa: F811
    from PySide6.QtWidgets import QLabel
    from tools.fx.grooming import ui_stack as ST
    from tools.fx.grooming import ui as U
    adapter, ui, c = panel
    c.pick_cell(*FRINGE, "guide")
    app.processEvents()
    note = ui._rows[ST.stack_key("note", "none", FRINGE)].data(U.COL_NAME, U.ROLE_ROW)
    words = [note["tip"]] + [x.text() for x in ui.findChildren(QLabel) if x.text().startswith("None of its own")]
    assert len(words) == 2
    for text in words:
        assert "+ of" in text and "right click" in text and "shelf" not in text
