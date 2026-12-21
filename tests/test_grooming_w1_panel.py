"""W1 of v0.3's fix round: the panel's menu bar, Rest | Anim (note 52), the tools going to Rest (note 54), the Display
overlays (note 56) and Reset settings on picked rows (note 25)."""
from __future__ import annotations

import pytest

from tools.fx.grooming import spine as S

pytest.importorskip("PySide6")

from test_grooming_effects_panel import _panel, app, prefs  # noqa: E402,F401


def _deformable(adapter, wired=True, on=False):
    adapter.deform = [wired, on]
    adapter.deform_state = lambda node: tuple(adapter.deform)
    adapter.set_shot_deform = lambda node, on: adapter.deform.__setitem__(1, bool(on))
    adapter.prompts = []
    adapter.viewport_prompt = adapter.prompts.append
    adapter.current_frame = lambda: 12.0


def test_menu_bar_has_the_menus_of_board_b(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming import ui_menubar as MB
    adapter, ui, c = _panel(app)
    try:
        shown = [a.text() for a in ui._menu_bar.actions() if a.isVisible()]   # "…" waits hidden for tight mode
        assert shown == ["File", "Tools", "Display", "Locks", "Effects", "Help"]
        file_ = [a.text() for a in MB.fill(ui, "File").actions() if a.text()]
        assert file_[:4] == ["Detect locks", "Update regions", "Fit to the new scalp", "Publish"] and "Font size" in file_
        display = [a.text().split("\t")[0] for a in MB.fill(ui, "Display").actions() if a.text()]
        assert {"Color by", "Isolate", "X-ray", "Scalp", "Source mesh"} <= set(display)
        # the old top-row words are gone from the panel: gear, dock and Color by combo hidden
        assert not ui._settings_btn.isVisible() and not ui._dock_btn.isVisible()
        assert not ui._color_combo.isVisible()
    finally:
        ui.close()


def test_rest_anim_greys_anim_until_a_mesh_is_wired_and_switches(app, prefs) -> None:  # noqa: F811
    adapter, ui, c = _panel(app)
    try:
        _deformable(adapter, wired=False)
        c.set_node(adapter.node)
        rest, anim = ui._rest_anim["rest"], ui._rest_anim["anim"]
        assert rest.isChecked() and not anim.isEnabled() and "input 3" in anim.toolTip()
        adapter.deform[0] = True
        c.set_node(adapter.node)
        assert anim.isEnabled()
        anim.click()
        app.processEvents()
        assert adapter.deform[1] and anim.isChecked() and not rest.isChecked()
        assert adapter.prompts and adapter.prompts[-1].startswith("Anim, frame 12:")
        assert "each edit deforms it again" in ui._message_full
        rest.click()
        assert not adapter.deform[1] and adapter.prompts[-1] == ""
    finally:
        ui.close()


def test_edit_points_draw_lock_and_paint_go_to_rest_and_say_so(app, prefs) -> None:  # noqa: F811
    adapter, ui, c = _panel(app)
    try:
        _deformable(adapter, wired=True, on=True)
        c.select_locks([1])
        ui.set_selection(c.selection)
        n = len(adapter.points_state.calls)
        c.set_tool(S.TOOL_POINTS)
        assert not adapter.deform[1] and ui._rest_anim["rest"].isChecked()
        assert ("set_rest_note", (S.REST_NOTE,)) in adapter.points_state.calls[n:]
        assert ui._message_full.startswith("Rest: switched from Anim")
        c.set_tool(S.TOOL_SELECT)
        n = len(adapter.points_state.calls)
        c.set_tool(S.TOOL_DRAW)      # already at rest: nothing said, the HUD row cleared
        assert ("set_rest_note", ("",)) in adapter.points_state.calls[n:]
        assert not ui._message_full.startswith("Rest:")
    finally:
        ui.close()


def test_overlays_are_view_only_and_follow_the_node(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming import ui_menubar as MB
    adapter, ui, c = _panel(app)
    try:
        drawn = []
        adapter.set_overlays = lambda node, scalp, source: drawn.append((scalp, source))
        writes = len(adapter.writes)
        acts = {a.text(): a for a in MB.fill(ui, "Display").actions()}
        acts["Scalp"].trigger()
        assert drawn[-1] == (True, "off") and ui._overlays["scalp"]
        src = {a.text(): a for a in acts["Source mesh"].menu().actions()}
        assert list(src) == ["Off", "As wired", "Carried by edits"]
        src["Carried by edits"].trigger()
        assert drawn[-1] == (True, "carried")
        n = len(drawn)
        c.refresh()                         # the carried mesh follows each edit
        assert len(drawn) == n + 1
        assert len(adapter.writes) == writes    # nothing written to the node
        with pytest.raises(ValueError):
            c.set_overlay("source", "modelled")
    finally:
        ui.close()


def test_two_panels_on_one_node_share_the_source_mesh(app, prefs) -> None:  # noqa: F811
    """075's item 4: a docked and a floating panel on one node draw one set of overlays; a pick in one is the
    other's too, and a panel opened later on the node starts with it."""
    from tools.fx.grooming import controller as ctl
    from tools.fx.grooming import ui_menubar as MB
    adapter, ui, c = _panel(app)
    ctl._LIVE.append((ui, c))           # as create_panel does
    ui2, c2 = ctl.create_panel(adapter, adapter.node)
    try:
        drawn = []
        adapter.set_overlays = lambda node, scalp, source: drawn.append((scalp, source))
        c2.set_overlay("source", "wired")
        assert c.overlays["source"] == "wired" and ui._overlays["source"] == "wired"
        src = {a.text(): a for a in next(a for a in MB.fill(ui, "Display").actions()
                                         if a.text() == "Source mesh").menu().actions()}
        src["Carried by edits"].trigger()
        assert drawn[-1] == (False, "carried")
        for u, k in ((ui, c), (ui2, c2)):
            assert k.overlays["source"] == "carried" and u._overlays["source"] == "carried"
        c2.refresh()
        assert drawn[-1] == (False, "carried")      # the other panel's redraw keeps the pick
        ui3, c3 = ctl.create_panel(adapter, adapter.node)
        try:
            assert c3.overlays["source"] == "carried" and ui3._overlays["source"] == "carried"
        finally:
            ui3.close()
    finally:
        ui2.close()
        ui.close()


def test_an_old_scene_with_show_modelled_mesh_opens_with_the_carried_source_mesh(app, prefs) -> None:  # noqa: F811
    adapter, ui, c = _panel(app)
    try:
        drawn = []
        adapter.set_overlays = lambda node, scalp, source: drawn.append((scalp, source))
        adapter.overlay_defaults = lambda node: {"scalp": False, "source": "carried"}
        c.set_node(adapter.node)
        assert c.overlays["source"] == "carried" and drawn[-1] == (False, "carried")
        assert ui._overlays["source"] == "carried"
    finally:
        ui.close()


def test_reset_settings_takes_every_override_of_the_picked_rows_in_one_step(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming.controller import SETTING_LABELS
    adapter, ui, c = _panel(app)
    try:
        key = next(iter(SETTING_LABELS))
        data = adapter.read_data(adapter.node)
        for lk in data.locks[:2]:
            lk.overrides[key] = 0.5
        adapter.text = data.to_json()
        c.refresh()
        ids = [lk.id for lk in data.locks[:2]]
        c.select_locks(ids)
        steps = len(adapter.writes)
        assert c.reset_settings()
        after = adapter.read_data(adapter.node)
        assert all(key not in after.lock(i).overrides for i in ids)
        assert len(adapter.writes) == steps + 1 and "reset settings" in adapter.writes[-1]
        assert not c.reset_settings()       # nothing of their own left: said, nothing written
    finally:
        ui.close()


def test_the_poll_draws_the_overlays_again_after_a_viewer_state_change(app, prefs) -> None:  # noqa: F811
    """t164 (the user's report): Display > Scalp on, Esc out of Edit points, the scalp was gone and entering again did
    not bring it back. A viewer state change disables the viewer's drawables (`adapter.overlays_lost`); the poll draws
    them again whatever the step, never while Paint draws its own scalp, never when none is asked."""
    adapter, ui, c = _panel(app)
    try:
        drawn, lost = [], [False]
        adapter.set_overlays = lambda node, scalp, source: (drawn.append((scalp, source)), lost.__setitem__(0, False))
        adapter.overlays_lost = lambda node: lost[0]
        lost[0] = True
        assert not c.poll_overlays() and drawn == []          # nothing asked: nothing drawn
        c.set_overlay("scalp", True)
        n = len(drawn)
        assert not c.poll_overlays() and len(drawn) == n      # drawn and enabled: left alone
        for step in ("enter Edit points", "Esc to Select", "Esc out of the state"):
            adapter.viewer_states = lambda step=step: (step,)     # each step is a viewer state change
            lost[0] = True
            c.poll()
            assert drawn[-1] == (True, "off") and not lost[0], step
        c.paint_layer_id = 99                                  # Paint draws its own scalp
        lost[0] = True
        n = len(drawn)
        assert not c.poll_overlays() and len(drawn) == n
        c.paint_layer_id = None
        assert c.poll_overlays() and drawn[-1] == (True, "off")
        c.set_overlay("scalp", False)
        lost[0] = True
        n = len(drawn)
        assert not c.poll_overlays() and len(drawn) == n
    finally:
        ui.close()


def test_overlays_a_viewer_keeps_disabling_are_not_redrawn_on_every_poll(app, prefs) -> None:  # noqa: F811
    """t172c (the user: Houdini's CPU high and its status line flickering while Edit points sat idle): drawables the
    viewer disables again at once were copied and drawn again on every poll tick. At most OVERLAY_RETRIES in a row for
    one viewer state; a state change, or overlays that stayed drawn once, let the poll try again."""
    adapter, ui, c = _panel(app)
    try:
        drawn = []
        adapter.set_overlays = lambda node, scalp, source: drawn.append((scalp, source))
        adapter.overlays_lost = lambda node: True                # disabled again whatever is done
        states = ["edit"]
        adapter.viewer_states = lambda: tuple(states)
        c.set_overlay("scalp", True)
        n = len(drawn)
        for _tick in range(20):
            c.poll()
        assert len(drawn) - n == c.OVERLAY_RETRIES
        states[0] = "select"                                     # a real state change: drawn again
        c.poll()
        assert len(drawn) - n == c.OVERLAY_RETRIES + 1
        adapter.overlays_lost = lambda node: False               # they stayed: the count starts again
        c.poll()
        adapter.overlays_lost = lambda node: True
        for _tick in range(20):
            c.poll()
        assert len(drawn) - n == 2 * c.OVERLAY_RETRIES + 1
    finally:
        ui.close()


def test_the_scalp_shows_while_a_shell_tool_is_on_and_goes_back_after(app, prefs) -> None:  # noqa: F811
    """Lead 105 (2026-12-12): Draw lock and the Cap tool click on the skin, so the scalp shows by itself while one is
    on; leaving puts back what the artist had; a toggle meanwhile is the artist's and is what comes back. View only."""
    from tools.fx.grooming import shells_panel as SP
    adapter, ui, c = _panel(app)
    try:
        drawn = []
        adapter.set_overlays = lambda node, scalp, source: drawn.append((scalp, source))
        writes = len(adapter.writes)
        c.select_locks([1])
        c.set_tool(S.TOOL_DRAW)
        assert drawn[-1] == (True, "off") and ui._overlays["scalp"]       # on with the tool, the menu ticked
        c.poll()
        c.set_tool(S.TOOL_SELECT)
        assert drawn[-1] == (False, "off") and not ui._overlays["scalp"]  # back as it was
        c.set_overlay("scalp", True)                                       # on already: stays on, nothing put back
        c.set_tool(S.TOOL_DRAW)
        n = len(drawn)
        c.set_tool(S.TOOL_SELECT)
        assert ui._overlays["scalp"] and all(d[0] for d in drawn[n - 1:])
        c.set_overlay("scalp", False)
        c.set_tool(S.TOOL_DRAW)
        c.set_overlay("scalp", False)                                      # the artist's pick while drawing holds
        assert drawn[-1] == (False, "off")
        c.poll()
        assert drawn[-1] == (False, "off")
        c.set_overlay("scalp", True)
        c.set_tool(S.TOOL_SELECT)
        assert ui._overlays["scalp"] and drawn[-1] == (True, "off")       # ... and is what comes back
        c.set_overlay("scalp", False)
        on = {"cap": False}                                                # the Cap tool, a mode of the viewer state
        adapter.points_state.shell_tool_on = lambda node: on["cap"]
        adapter.points_state.enter_cap = lambda node, sid: on.__setitem__("cap", True)
        c.shell_add_cap()
        assert drawn[-1] == (True, "off") and ui._overlays["scalp"]
        on["cap"] = False                                                  # Enter / Esc in the viewport
        c.poll()
        assert drawn[-1] == (False, "off") and not ui._overlays["scalp"]
        assert len(adapter.writes) == writes and not SP.TOOL_SCALP          # nothing written, nothing left held
    finally:
        ui.close()
