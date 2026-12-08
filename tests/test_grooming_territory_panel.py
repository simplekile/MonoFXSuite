"""MONO Grooming v0.4 W3, the Territory panel (docs/plans/grooming_territory.md; the user's pick D, 2026-12-08):
Spread and Where others are (Take / Share) in a TERRITORY section of a lock / group / All locks, Territory layers
under their row with a Strength, Paint territory by the selection (the layer made once), Color by Territory.

The adapter calls of W2 are stubbed here with the names agreed with the lead: `mask_add(kind="territory",
strength=)`, `mask_set(strength=)`, `territory_layer(node, scope, group, locks) -> (territory id, paint id)` (one undo
step), Color by "territory" in `config.COLOR_BY`."""

from __future__ import annotations

import pytest

from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl
from tools.fx.grooming.layers import SEL_LAYER

from test_grooming_layers import LayerAdapter, _env


class TerritoryAdapter(LayerAdapter):
    def mask_add(self, node, name="", mode="normal", opacity=1.0, scope="all", group="", locks=(), kind=None,
                 value=1.0, parent=None, density=config.MASK_DENSITY_DEFAULT, strength=1.0) -> int:
        data = self.read_data(node)
        kind = kind or ("density" if parent is None else "paint")
        layer = data.add_mask(name, mode, opacity, scope, group, locks, kind, value, parent, density, strength)
        self._step(("add", kind, layer.id), data)
        return layer.id

    def territory_layer(self, node, scope="all", group="", locks=()):
        data = self.read_data(node)
        key = (scope, group, list(locks))
        layer = next((m for m in reversed(data.territory_layers()) if (m.scope, m.group, m.locks) == key), None)
        if layer is None:
            layer = data.add_mask(kind="territory", scope=scope, group=group, locks=list(locks))
        paints = [m for m in data.mask_layers(layer.id) if m.kind == "paint"]
        paint = paints[-1] if paints else data.add_mask(kind="paint", parent=layer.id)
        self._step(("territory", layer.id, paint.id), data)       # one undo step for both
        return layer.id, paint.id


@pytest.fixture
def env():
    return _env(TerritoryAdapter())


def test_paint_territory_on_a_lock_makes_its_layer_once_then_paints_it(env) -> None:
    adapter, view, c = env
    c.select_locks([1])
    paint = view.props["territory_paint"]
    assert paint["enabled"] and not paint["has_layer"] and "Makes its Territory layer" in paint["tip"]
    assert c.paint_territory()
    assert [x[0] for x in adapter.calls] == ["territory"]           # one adapter call: one undo step
    data = adapter.read_data(None)
    (layer,) = data.territory_layers()
    assert (layer.scope, layer.locks) == ("locks", [1])
    pid = adapter.calls[0][2]
    assert adapter.painting == pid and c.selection == (SEL_LAYER, (pid,))
    assert "Painting the Territory of" in view.messages[-1][0] and "New " in view.messages[-1][0]
    c.paint_off()
    c.select_locks([1])
    assert view.props["territory_paint"]["has_layer"]
    n = len(adapter.calls)
    assert c.paint_territory()                                      # the second time: nothing is made
    assert len(adapter.calls) == n and adapter.painting == pid
    assert len(adapter.read_data(None).territory_layers()) == 1


def test_paint_territory_on_a_group_paints_the_groups_layer(env) -> None:
    adapter, view, c = env
    c.select(ctl.SEL_GROUP, ["fringe"])
    assert c.paint_territory()
    (layer,) = adapter.read_data(None).territory_layers()
    assert (layer.scope, layer.group) == ("group", "fringe")
    c.select_locks([1, 2])                                          # several locks: refused, says why
    assert not view.props["territory_paint"]["enabled"]
    assert not c.paint_territory()
    assert view.messages[-1][1] and "one lock" in view.messages[-1][0]


def test_layers_on_it_lists_own_group_and_all_locks_layers(env) -> None:
    adapter, view, c = env
    data = adapter.read_data(None)
    g = data.add_mask(name="Fringe edge", kind="territory", scope="group", group="fringe", strength=2.0)
    data.add_mask(name="Mine", kind="territory", scope="locks", locks=[1])
    allk = data.add_mask(name="Whole", kind="territory")
    allk.on = False
    adapter.write_data(None, data, "layers")
    lk1 = data.lock(1)
    assert lk1.group == "fringe"
    c.select_locks([1])
    text = dict(view.props["territory_info"])["Layers on it"]
    # top first, as the tree lists them; one an off layer says so
    assert text == "Whole (All locks', Strength 1, off); Mine (its own, Strength 1); Fringe edge (Fringe's, Strength 2)"
    c.select(ctl.SEL_GROUP, ["fringe"])
    text = dict(view.props["territory_info"])["Layers on it"]
    assert "Mine" not in text and "the group's" in text


def test_a_lock_under_no_layer_says_root_area_and_spread_only(env) -> None:
    adapter, view, c = env
    c.select_locks([1])
    assert dict(view.props["territory_info"])["Layers on it"] == "none: root area and Spread only"


def test_new_territory_layer_and_its_strength(env) -> None:
    adapter, view, c = env
    c.select(ctl.SEL_GROUP, ["fringe"])
    lid = c.add_territory_layer()
    layer = adapter.read_data(None).mask(lid)
    assert (layer.kind, layer.scope, layer.group, layer.strength) == ("territory", "group", "fringe", 1.0)
    assert adapter.calls == [("add", "territory", lid)]
    props = view.props
    assert props["kind"] == SEL_LAYER and props["strength_range"] == (0.0, config.TERRITORY_STRENGTH_MAX)
    assert props["layer"]["strength"] == 1.0
    assert c.set_layer(lid, strength=2.5)
    assert adapter.read_data(None).mask(lid).strength == 2.5
    assert view.messages[-1][0].endswith("Strength 2.5")
    pid = c.add_mask_layer("paint")                                 # its mask layers go under it
    assert adapter.read_data(None).mask(pid).parent == lid
    c.select_locks([1, 2])
    assert c.add_territory_layer() is None
    assert "Territory layer" in view.messages[-1][0] and view.messages[-1][1]


def test_paint_territory_layer_button_adds_a_paint_layer_when_it_has_none(env) -> None:
    adapter, view, c = env
    data = adapter.read_data(None)
    t = data.add_mask(kind="territory", scope="locks", locks=[2])
    adapter.write_data(None, data, "layer")
    assert c.paint_territory_layer(t.id)
    paints = [m for m in adapter.read_data(None).mask_layers(t.id) if m.kind == "paint"]
    assert len(paints) == 1 and adapter.painting == paints[0].id


def test_color_by_territory_needs_the_network_and_says_so(env, monkeypatch) -> None:
    adapter, view, c = env
    if ctl.territory_view():                     # W2 merged: the refusal is gone
        pytest.skip("Color by Territory is on (config.TERRITORY_VIEW)")
    assert not c.set_display(None, "territory")
    assert view.messages[-1][1] and "Color by Territory" in view.messages[-1][0]
    assert c.color_by == "lock"


def test_color_by_territory_when_the_network_has_it(env, monkeypatch) -> None:
    adapter, view, c = env
    monkeypatch.setattr(config, "COLOR_BY", ("lock", "group", "territory"))
    monkeypatch.setattr(config, "TERRITORY_VIEW", True, raising=False)
    assert c.set_display(None, "territory")
    assert c.color_by == "territory" and adapter.display[-1][1] == "territory"
    c.select_locks([1])
    assert view.props["territory_view"]
    assert any(m.startswith("Color by Territory:") for m, _e in view.messages)
    assert ctl.COLOR_BY_LABELS["territory"] == "Territory"


# ---------------------------------------------------------------------------
# The view (offscreen Qt)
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


def _qt_panel(app, width=400):
    from tools.fx.grooming.ui import GroomingUI

    adapter = TerritoryAdapter()
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(width, 900)
    ui.show()
    app.processEvents()
    return adapter, ui, c


def test_territory_section_paints_and_colours(app, prefs, monkeypatch) -> None:
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from tools.fx.grooming.ui import _SettingRow
    monkeypatch.setattr(config, "COLOR_BY", ("lock", "group", "territory"))
    monkeypatch.setattr(config, "TERRITORY_VIEW", True, raising=False)
    adapter, ui, c = _qt_panel(app)
    c.select_locks([1])
    app.processEvents()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    keys = [r.key for r in ui._props_widget.findChildren(_SettingRow)]
    assert keys[:2] == ["spread_cm", "territory_take"] and "influence" not in keys and "influence_mode" not in keys
    btn = ui._territory_paint_btn
    assert btn.isEnabled() and btn.accessibleName() == "Paint territory"
    btn.click()
    app.processEvents()
    assert adapter.painting is not None and c.selection[0] == SEL_LAYER
    c.paint_off()
    c.select_locks([1])
    app.processEvents()
    view = ui._territory_view_btn
    assert not view.isChecked()
    view.click()
    app.processEvents()
    assert c.color_by == "territory" and adapter.display[-1][1] == "territory"
    c.select_locks([1])
    app.processEvents()
    assert ui._territory_view_btn.isChecked()
    ui._territory_view_btn.click()                        # back to the Color by it had
    app.processEvents()
    assert c.color_by == "lock"
    ui.close()


def test_color_by_territory_toggle_unchecks_when_refused(app, prefs) -> None:
    if ctl.territory_view():
        pytest.skip("Color by Territory is on (config.TERRITORY_VIEW)")
    adapter, ui, c = _qt_panel(app)
    c.select_locks([1])
    app.processEvents()
    ui._territory_view_btn.click()
    app.processEvents()
    assert not ui._territory_view_btn.isChecked() and c.color_by == "lock"
    assert "update the suite" in ui.message()
    items = [ui._color_combo.itemText(i) for i in range(ui._color_combo.count())]
    assert items == ["Color by lock", "Color by territory", "Color by group"]
    ui.close()


def test_color_by_territory_waits_for_the_network_flag(env, monkeypatch) -> None:
    """The lead's call (077): "territory" in config.COLOR_BY alone is not enough; W2's config.TERRITORY_VIEW says
    the network draws it."""
    adapter, view, c = env
    monkeypatch.setattr(config, "COLOR_BY", ("lock", "group", "territory"))
    monkeypatch.setattr(config, "TERRITORY_VIEW", False, raising=False)
    assert not ctl.territory_view() and not c.set_display(None, "territory") and c.color_by == "lock"
    monkeypatch.setattr(config, "TERRITORY_VIEW", True, raising=False)
    assert ctl.territory_view() and c.set_display(None, "territory") and c.color_by == "territory"
