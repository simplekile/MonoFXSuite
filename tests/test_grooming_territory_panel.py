"""MONO Grooming v0.4 root areas in the panel (docs/plans/grooming_territory.md; the user, 2026-12-08: no Territory
layers, no Paint territory; the visible names Exclusive, Root spread (cm) and Color by Root area; the internal names
`territory_take`, `spread_cm` and Color by "territory" stay, so saved scenes open).

- Exclusive (`territory_take`) is a setting row like Density, a menu Off / On (Off the default).
- Root spread (`spread_cm`, default 0) is under Advanced, with Max reach where a level sets its own.
- A bake's frozen skin (a hidden "territory" layer per lock, schema 10) is never a tree row, Properties or menu item.
- No visible text says Territory, Take or Share."""

from __future__ import annotations

import json
import re

import pytest

from tools.fx.grooming import config, model
from tools.fx.grooming import controller as ctl

from test_grooming_layers import LayerAdapter, _env

VISIBLE_OLD_WORDS = re.compile(r"\b(Territory|territory|Take|Share|Strength)\b")


@pytest.fixture
def env():
    return _env(LayerAdapter())


def _baked(adapter: LayerAdapter) -> model.GroomData:
    """Every lock baked as an older scene is (`GroomData.bake_territory`: a hidden layer each, Root spread no limit)."""
    data = adapter.read_data(None)
    data.bake_territory()
    adapter.text = data.to_json()
    return data


def _strings(obj) -> list[str]:
    """Every string a Properties dict holds, keys left out (they are internal)."""
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, (list, tuple)):
        return [s for v in obj for s in _strings(v)]
    return []


def test_exclusive_is_a_setting_and_root_spread_is_advanced(env) -> None:
    _adapter, view, c = env
    for select in (lambda: c.select_locks([1]), lambda: c.select(ctl.SEL_DEFAULTS),
                   lambda: c.select(ctl.SEL_GROUP, ["fringe"])):
        select()
        props = view.props
        assert "territory" not in props and "territory_paint" not in props and "territory_info" not in props
        keys = [s["key"] for s in props["settings"]]
        assert "territory_take" in keys and "spread_cm" not in keys
        adv = [s["key"] for s in props["advanced"]]
        assert adv == ["spread_cm"]                                  # Max reach only where a level sets its own
        take = next(s for s in props["settings"] if s["key"] == "territory_take")
        assert take["label"] == "Exclusive" and [w for _v, w in take["choices"]] == ["Off", "On"]
        assert take["value"] == 0.0                                  # Off by default
        assert take["tip"].startswith("Where this lock overlaps others, only this lock grows.")
        spread = props["advanced"][0]
        assert spread["label"] == "Root spread" and spread["unit"] == "cm" and spread["value"] == 0.0
        assert "bald gaps" in spread["tip"] and "0: the root area only" in spread["tip"]


def test_no_visible_territory_take_or_share(env) -> None:
    adapter, view, c = env
    _baked(adapter)
    c.refresh()
    for select in (lambda: c.select_locks([1]), lambda: c.select(ctl.SEL_DEFAULTS),
                   lambda: c.select(ctl.SEL_GROUP, ["fringe"])):
        select()
        bad = [s for s in _strings({k: v for k, v in view.props.items() if k != "key"}) if VISIBLE_OLD_WORDS.search(s)]
        assert not bad, bad
    assert ctl.COLOR_BY_LABELS["territory"] == "Root area"
    for key in ("territory_take", "spread_cm", "max_reach_cm"):
        assert not VISIBLE_OLD_WORDS.search(ctl.SETTING_LABELS[key] + " " + ctl.SETTING_TIPS[key]), key


def test_a_baked_lock_reads_no_limit_and_its_skin_is_no_row(env) -> None:
    adapter, view, c = env
    data = _baked(adapter)
    assert data.territory_layers()                                  # the bake's data is there
    c.refresh()
    rows = c.tree_rows(adapter.read_data(None))
    layer_rows = [r for row in rows for r in row.get("layers", [])] + [
        r for row in rows for ch in row.get("children", []) for r in ch.get("layers", [])] + [
        r for row in rows for ch in row.get("children", []) for g in ch.get("children", [])
        for r in g.get("layers", [])]
    assert all(r["layer"] != "territory" for r in layer_rows)
    c.select_locks([1])
    spread = next(s for s in view.props["advanced"] if s["key"] == "spread_cm")
    assert spread["value"] == -1.0 and ctl.setting_text("spread_cm", spread["value"]) == "no limit"


def test_the_adapter_api_has_no_territory_layer() -> None:
    from apps.houdini import grooming_adapter as ga
    assert not hasattr(ga, "territory_layer") and "territory_layer" not in ga.__all__


def test_color_by_root_area_when_the_network_has_it(env, monkeypatch) -> None:
    adapter, view, c = env
    monkeypatch.setattr(config, "COLOR_BY", ("lock", "group", "territory"))
    monkeypatch.setattr(config, "TERRITORY_VIEW", False, raising=False)
    assert not ctl.territory_view() and not c.set_display(None, "territory") and c.color_by == "lock"
    assert "Color by Root area needs a newer" in view.messages[-1][0]
    monkeypatch.setattr(config, "TERRITORY_VIEW", True, raising=False)
    assert ctl.territory_view() and c.set_display(None, "territory") and c.color_by == "territory"
    assert view.messages[-1][0].startswith("Color by Root area:")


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


def _qt_panel(app, adapter=None, width=400):
    from tools.fx.grooming.ui import GroomingUI

    adapter = adapter or LayerAdapter()
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(width, 900)
    ui.show()
    app.processEvents()
    return adapter, ui, c


def test_panel_rows_and_words(app, prefs, monkeypatch) -> None:
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel

    from tools.fx.grooming.ui import _SettingRow
    monkeypatch.setattr(config, "COLOR_BY", ("lock", "group", "territory"))
    monkeypatch.setattr(config, "TERRITORY_VIEW", True, raising=False)
    adapter = LayerAdapter()
    _baked(adapter)
    adapter, ui, c = _qt_panel(app, adapter)
    c.select_locks([1])
    app.processEvents()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    rows = {r.key: r for r in ui._props_widget.findChildren(_SettingRow)}
    assert "territory_take" in rows and "spread_cm" in rows and "influence" not in rows
    assert rows["territory_take"].combo.currentText() == "Off"
    assert not hasattr(ui, "_territory_paint_btn") and not hasattr(ui, "_territory_view_btn")
    texts = [w.text() for w in ui.findChildren(QLabel)] + [w.text() for w in ui.findChildren(QAbstractButton)]
    texts += [w.toolTip() for w in ui.findChildren(QLabel)] + [w.toolTip() for w in ui.findChildren(QAbstractButton)]
    bad = [t for t in texts if t and VISIBLE_OLD_WORDS.search(t)]
    assert not bad, bad
    items = [ui._color_combo.itemText(i) for i in range(ui._color_combo.count())]
    assert any("root area" in t.lower() for t in items) and not any("territory" in t.lower() for t in items)
    tree_words = []
    it = ui._tree.invisibleRootItem()
    stack = [it]
    while stack:
        x = stack.pop()
        for k in range(x.childCount()):
            ch = x.child(k)
            tree_words.append(ch.text(0))
            stack.append(ch)
    assert not any(t.startswith("Territory") for t in tree_words), tree_words
    ui.close()
    json.dumps(adapter.read_data(None).to_json())
