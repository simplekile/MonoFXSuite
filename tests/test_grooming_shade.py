"""Quick shade (t166, layout C, the user's pick 2026-12-09): the HDA pieces as text, the adapter's view-state rules,
the controller with a fake adapter and the view bar's Shade toggle, look popover and overlay chip offscreen.
Houdini itself (materials on curves, cook times on Helen) is checked with hython in the sandbox (t166)."""
from __future__ import annotations

import importlib
import sys
import types

import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl
from test_grooming_layers import LayerAdapter, _layered


def _build_hda():
    if "hou" in sys.modules or "tools.fx.grooming.build_hda" in sys.modules:
        return importlib.import_module("tools.fx.grooming.build_hda")
    sys.modules["hou"] = types.ModuleType("hou")
    try:
        return importlib.import_module("tools.fx.grooming.build_hda")
    finally:
        del sys.modules["hou"]


build_hda = _build_hda()


class ShadeAdapter(LayerAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.shade = False
        self.overlay = config.SHADE_OVERLAY_DEFAULT
        self.look = {k: v[1] for k, v in config.SHADE_LOOK.items()}
        self.look_calls: list[dict] = []

    def shade_on(self, node):
        return self.shade

    def set_shade(self, node, on):
        self.shade = bool(on)

    def set_shade_overlay(self, node, amount):
        self.overlay = float(amount)

    def shade_look(self, node):
        return dict(self.look)

    def set_shade_look(self, node, **values):
        self.look_calls.append(values)
        changed = [k for k, v in values.items() if self.look.get(k) != v]
        self.look.update(values)
        return changed


# ---------------------------------------------------------------------------
# config and the HDA
# ---------------------------------------------------------------------------
def test_the_look_has_the_users_values() -> None:
    look = config.SHADE_LOOK
    assert look["shade_metallic"][1] == 1.0          # the user's metallic 1
    assert look["shade_root_dark"][1] == 0.35 and look["shade_tip_light"][1] == 1.35
    for name, (_label, default, lo, hi) in look.items():
        vals = default if isinstance(default, tuple) else (default,)
        assert all(lo <= v <= hi for v in vals), name
    assert 0 < config.SHADE_OVERLAY_DEFAULT < 1 and config.SHADE_MATERIALS >= 2


def test_the_shade_colour_keeps_ghosts_and_packed_prims() -> None:
    code = build_hda.VEX_SHADE_COLOR
    assert "if (nv < 2) return;" in code                           # a packed prim has one vertex
    assert 'prim(0, "Alpha", pr)' in code and "v@Cd = lockc; return;" in code
    assert 'lerp(c, lockc, chf("../shade_overlay"))' in code
    for name, (_l, default, _lo, _hi) in config.SHADE_LOOK.items():
        if name.startswith("shade_rough") or name in ("shade_metallic", "shade_reflect"):
            continue
        assert f'"../{name}"' in code, name


def test_a_strand_picks_one_of_the_materials() -> None:
    code = build_hda.VEX_SHADE_MATERIAL
    assert '"gl_shadeopencurves", 1' in code
    assert "%d - 1" % config.SHADE_MATERIALS in code
    assert 's@shop_materialpath = chs("mat_root") + itoa(b);' in code
    exprs = [build_hda.shade_rough_expr(i) for i in range(config.SHADE_MATERIALS)]
    assert len(set(exprs)) == config.SHADE_MATERIALS
    assert all('ch("../../shade_rough_min")' in e for e in exprs)


def test_both_displays_go_through_the_shade_switch() -> None:
    import inspect
    src = inspect.getsource(build_hda)
    assert '_shade_branch(sub, "hair_shade", packed_col, shade_mats, spines)' in src
    assert '_shade_branch(sub, "hair_shade_deformed", hair_col_d, shade_mats, spines)' in src
    assert "sw.parm(\"input\").setExpression('ch(\"../%s\")' % config.SHADE_PARM)" in src


# ---------------------------------------------------------------------------
# adapter: view state, never a lock regrown
# ---------------------------------------------------------------------------
def test_no_shade_parm_regrows_a_lock() -> None:
    for name in (config.SHADE_PARM, config.SHADE_OVERLAY_PARM, "shade_colorr", "shade_colorg", "shade_colorb",
                 "shade_rough", "shade_metallic", "shade_reflect", "shade_root_dark"):
        assert name in ga._KEY_SKIP_PARMS, name


def test_shade_is_off_when_the_scene_opens() -> None:
    assert (config.SHADE_PARM, 0) in ga.loaded_resets(False)
    assert (config.SHADE_OVERLAY_PARM, 0) not in ga.loaded_resets(True)


def test_a_bad_look_value_writes_nothing() -> None:
    class _Node:
        def parmTuple(self, name):
            raise AssertionError("nothing may be read or set")
    with pytest.raises(ValueError):
        ga.set_shade_look(_Node(), shade_rough=float("nan"))
    with pytest.raises(ValueError):
        ga.set_shade_look(_Node(), not_a_look=1.0)
    with pytest.raises(ValueError):
        ga.set_shade_look(_Node(), shade_color=(1.0, 0.0))


# ---------------------------------------------------------------------------
# controller and view
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    from tools.fx.grooming import ui as ui_mod
    monkeypatch.setattr(ui_mod, "PREFS_PATH", str(tmp_path / "grooming_prefs.json"))
    return ui_mod


def _panel(app, width=1100):
    from tools.fx.grooming.ui import GroomingUI
    adapter = ShadeAdapter()
    _layered(adapter)
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(width, 820)
    ui.show()
    for _ in range(4):
        app.processEvents()
    return adapter, ui, c


def _shading(app, width=1100):
    """A panel with a lock selected and Properties › Shading open (t177 A)."""
    adapter, ui, c = _panel(app, width)
    c.select_locks([adapter.read_data(None).locks[0].id])
    ui.set_props_tab("shading")
    for _ in range(2):
        app.processEvents()
    return adapter, ui, c, ui._shading_page


def test_the_view_bar_keeps_only_the_toggle_and_the_tab_says_on(app, prefs) -> None:
    adapter, ui, c, page = _shading(app)
    s = ui._shade
    assert set(s) == {"button"}                       # t177: no arrow, no chip on the view bar
    assert not s["button"].isChecked() and not page.check.isChecked()
    assert ui._props_tabs.buttons["shading"].text() == "Shading"
    s["button"].click()
    app.processEvents()
    assert adapter.shade and page.check.isChecked()
    assert ui._props_tabs.buttons["shading"].text() == "Shading  on"
    page.check.click()                                 # the tab's checkbox is the same toggle
    app.processEvents()
    assert not adapter.shade and not s["button"].isChecked()


def test_the_shading_tab_is_there_for_a_group_and_all_locks(app, prefs) -> None:
    adapter, ui, c, page = _shading(app)
    gid = adapter.read_data(None).groups[0].id
    for kind, ids in ((ctl.SEL_GROUP, (gid,)), (ctl.SEL_DEFAULTS, ())):
        c.select(kind, ids)
        app.processEvents()
        assert "shading" in ui._props_pages and ui._props_pages["shading"].isVisible(), kind


def test_the_overlay_is_the_artists_and_reaches_the_node(app, prefs) -> None:
    adapter, ui, c, page = _shading(app)
    ui.set_shade_overlay(0.75)
    assert adapter.overlay == 0.75
    assert prefs.load_prefs()["shade_overlay"] == 0.75
    assert page.rows["shade_overlay"].field.text() == "75"
    _a2, ui2, _c2 = _panel(app)                       # a new panel takes it from the prefs and sends it
    assert ui2.shade_overlay() == 0.75 and _a2.overlay == 0.75


def test_the_overlay_row_previews_while_dragging_and_saves_on_release(app, prefs) -> None:
    adapter, ui, c, page = _shading(app)
    row = page.rows["shade_overlay"]
    row.field.setText("50")
    row.field.editingFinished.emit()
    assert adapter.overlay == 0.5 and prefs.load_prefs()["shade_overlay"] == 0.5
    assert row._reset.isVisibleTo(row)                # differs from the default: Reset shows
    row._reset.click()
    assert adapter.overlay == config.SHADE_OVERLAY_DEFAULT


def test_a_slider_writes_once_on_release(app, prefs) -> None:
    adapter, ui, c, page = _shading(app)
    sl = page.rows["shade_rough"].slider
    sl.setSliderDown(True)
    sl.setValue(sl.value() + 100)
    sl.setValue(sl.value() + 100)
    assert adapter.look_calls == []                   # dragging writes nothing
    sl.setSliderDown(False)                           # Qt emits sliderReleased
    assert len(adapter.look_calls) == 1 and "shade_rough" in adapter.look_calls[0]
    assert abs(adapter.look["shade_rough"] - 0.55) < 1e-2
    sl.setValue(sl.value() + 10)                      # a keyboard step: one write
    assert len(adapter.look_calls) == 2


def test_a_look_row_resets_to_the_default_and_an_undo_reaches_the_tab(app, prefs) -> None:
    adapter, ui, c, page = _shading(app)
    row = page.rows["shade_metallic"]
    assert not row._reset.isVisibleTo(row)            # the default: no Reset
    c.set_shade_look(shade_metallic=0.25)
    assert row.field.text() == "0.25" and row._reset.isVisibleTo(row)
    row._reset.click()
    assert adapter.look["shade_metallic"] == config.SHADE_LOOK["shade_metallic"][1]
    adapter.look["shade_metallic"] = 0.4              # as an undo would leave the node
    c.refresh()
    app.processEvents()
    assert ui._shading_page.rows["shade_metallic"].field.text() == "0.4"


def test_reset_look_puts_every_default_back_in_one_call(app, prefs) -> None:
    adapter, ui, c, page = _shading(app)
    c.set_shade_look(shade_rough=0.9, shade_color=(1.0, 0.0, 0.0))
    ui._fire("reset_shade_look")
    assert len(adapter.look_calls) == 2
    assert adapter.look == {k: v[1] for k, v in config.SHADE_LOOK.items()}


def test_the_color_dropdown_names_a_preset(app, prefs) -> None:
    from tools.fx.grooming import ui_shade
    adapter, ui, c, page = _shading(app)
    assert page._color_combo.currentText() == "Brown"   # the default colour is the Brown preset
    c.set_shade_look(shade_color=(0.2, 0.9, 0.1))
    app.processEvents()
    assert page._color_combo.currentText() == "Custom"
    assert dict(ui_shade.HAIR_PRESETS)["Brown"] == config.SHADE_LOOK["shade_color"][1]
    combo = page._color_combo
    i = combo.findText("Blonde")
    combo.activated.emit(i)                           # a pick: one write
    assert adapter.look["shade_color"] == dict(ui_shade.HAIR_PRESETS)["Blonde"]


def test_viewport_color_is_on_the_shading_tab_not_settings(app, prefs) -> None:
    adapter, ui, c, page = _shading(app)
    from PySide6.QtWidgets import QComboBox
    names = lambda w: [x.accessibleName() for x in w.findChildren(QComboBox)]   # noqa: E731
    assert "Viewport color" in names(page)
    assert "Viewport color" not in names(ui._props_pages["settings"])


def test_the_display_menu_has_shade(app, prefs) -> None:
    from PySide6.QtWidgets import QMenu
    from tools.fx.grooming import ui_menubar
    adapter, ui, c = _panel(app)
    m = QMenu()
    ui_menubar._fill_display(ui, m)
    acts = [a for a in m.actions() if a.text() == "Shade"]
    assert len(acts) == 1 and not acts[0].isChecked()
    acts[0].trigger()
    assert adapter.shade


# ---------------------------------------------------------------------------
# schema 13: a lock's / group's Viewport color
# ---------------------------------------------------------------------------
def test_viewport_color_is_inherited_lock_over_group_and_absent_is_none() -> None:
    from tools.fx.grooming.model import GroomData, Group, Lock
    data = GroomData(locks=[Lock(id=1, name="a", group="g"), Lock(id=2, name="b", group="g"),
                            Lock(id=3, name="c", group="h")],
                     groups=[Group(id="g", name="G"), Group(id="h", name="H")])
    data.group("g").overrides["viewport_color"] = [0.8, 0.6, 0.2]
    data.lock(2).overrides["viewport_color"] = [0.1, 0.2, 0.3]
    again = GroomData.from_json(data.to_json())
    assert again.resolve_viewport_color(1) == (0.8, 0.6, 0.2)
    assert again.resolve_viewport_color(2) == (0.1, 0.2, 0.3)
    assert again.resolve_viewport_color(3) is None
    assert "viewport_color" not in again.resolve(2)                 # never in a lock's settings or its key
    out = ga.lock_display_attribs(again, [1, 2, 3, -1])
    assert out["shade_cd"] == [(0.8, 0.6, 0.2), (0.1, 0.2, 0.3), ga.NO_SHADE_COLOR, ga.NO_SHADE_COLOR]
    assert "shade_cd" in ga._KEY_SKIP_ATTRIBS


def test_a_bad_viewport_color_is_dropped_and_values_are_clamped() -> None:
    from tools.fx.grooming import model
    assert model._clean_overrides({"viewport_color": [2, -1, 0.5]}) == {"viewport_color": [1.0, 0.0, 0.5]}
    for bad in ([1, 2], "red", [1, float("nan"), 0], [True, 0, 0]):
        assert model._clean_overrides({"viewport_color": bad}) == {}


def test_the_shade_reads_the_locks_viewport_color() -> None:
    assert 'prim(1, "shade_cd", sp)' in build_hda.VEX_SHADE_MATERIAL
    assert "if (own.x >= 0) c = own;" in build_hda.VEX_SHADE_COLOR


def test_settings_show_a_viewport_color_row_for_a_group_and_locks(app, prefs) -> None:
    adapter, ui, c = _panel(app)
    data = adapter.read_data(None)
    gid = data.groups[0].id
    c.select(ctl.SEL_GROUP, (gid,))
    row = c.properties()["viewport_color_row"]
    assert row["value"] is None and not row["own"]
    assert c.set_viewport_color((0.45, 0.16, 0.07))                 # one write
    lid = [lk.id for lk in adapter.read_data(None).locks if lk.group == gid][0]
    c.select(ctl.SEL_LOCKS, (lid,))
    row = c.properties()["viewport_color_row"]
    assert row["value"] == (0.45, 0.16, 0.07) and not row["own"] and row["source"]
    c.select(ctl.SEL_DEFAULTS, ())
    assert "viewport_color_row" not in c.properties()               # All locks has none (lock > group > none)
    c.select(ctl.SEL_GROUP, (gid,))
    assert c.reset_viewport_color()
    assert adapter.read_data(None).resolve_viewport_color(lid) is None
    assert not c.reset_viewport_color()                              # nothing left to reset: no undo step
    with pytest.raises(ValueError):
        c.set_viewport_color(("red", 0, 0))
