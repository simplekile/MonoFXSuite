"""MONO Grooming v0.4 root areas in the panel (docs/plans/grooming_territory.md; the user, 2026-12-08: no Root area
layers, no Paint root area; the visible names Exclusive, Root spread (cm) and Color by Root area; the internal names
`exclusive`, `root_spread_cm` and Color by "root_area" stay, so saved scenes open).

- Exclusive (`exclusive`) is a setting row like Density, a menu Off / On (Off the default).
- Root spread (`root_spread_cm`, default 0) is under Advanced; Max reach is hidden (t168: the rule never reads it).
- A bake's frozen skin (a hidden "root_area" layer per lock, schema 10) is never a tree row, Properties or menu item.
- No visible text says Root area, Take or Share."""

from __future__ import annotations

import json
import re

import pytest

from tools.fx.grooming import config, model
from tools.fx.grooming import controller as ctl

from test_grooming_layers import LayerAdapter, _env

VISIBLE_OLD_WORDS = re.compile(r"\b(Root area|root area|Take|Share|Strength)\b")


@pytest.fixture
def env():
    return _env(LayerAdapter())


def _baked(adapter: LayerAdapter) -> model.GroomData:
    """Every lock baked as an older scene is (`GroomData.bake_root_area`: a hidden layer each, Root spread no limit)."""
    data = adapter.read_data(None)
    data.bake_root_area()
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


def test_overlap_sliders_are_settings_and_root_spread_is_under_more(env) -> None:
    _adapter, view, c = env
    for select in (lambda: c.select_locks([1]), lambda: c.select(ctl.SEL_DEFAULTS),
                   lambda: c.select(ctl.SEL_GROUP, ["fringe"])):
        select()
        props = view.props
        assert "root_area" not in props and "root_area_paint" not in props and "root_area_info" not in props
        keys = [s["key"] for s in props["settings"]]
        assert keys[-3:] == ["overlap_strength", "overlap_edge", "overlap_stack"]
        assert props["advanced"] == []                                    # v14: no Advanced tab
        assert [s["key"] for s in props["settings"] if s["section"] == "more"] == [
            "root_skin", "join_limit", "depth_min", "root_spread_cm"]     # under More, folded
        by = {s["key"]: s for s in props["settings"]}
        assert [by[k]["label"] for k in ("overlap_strength", "overlap_edge", "overlap_stack")] == [
            "Strength", "Edge", "Stack"]
        assert by["overlap_strength"]["preset"] == "add" and by["overlap_stack"]["value"] == 1.0
        assert by["overlap_strength"]["range"] == (0.0, 4.0) and not by["overlap_edge"].get("choices")
        spread = next(s for s in props["settings"] if s["key"] == "root_spread_cm")
        assert spread["label"] == "Root spread" and spread["unit"] == "cm" and spread["value"] == 0.0
        assert "bald gaps" in spread["tip"] and "0: the root area only" in spread["tip"]


def test_the_adapter_api_has_no_root_area_layer() -> None:
    from apps.houdini import grooming_adapter as ga
    assert not hasattr(ga, "root_area_layer") and "root_area_layer" not in ga.__all__


def test_color_by_root_area_when_the_network_has_it(env, monkeypatch) -> None:
    adapter, view, c = env
    monkeypatch.setattr(config, "COLOR_BY", ("lock", "group", "root_area"))
    monkeypatch.setattr(config, "ROOT_AREA_VIEW", False, raising=False)
    assert not ctl.root_area_view() and not c.set_display(None, "root_area") and c.color_by == "lock"
    assert "Color by Root area needs a newer" in view.messages[-1][0]
    monkeypatch.setattr(config, "ROOT_AREA_VIEW", True, raising=False)
    assert ctl.root_area_view() and c.set_display(None, "root_area") and c.color_by == "root_area"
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

