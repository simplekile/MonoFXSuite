"""The Length effect's number is a multiplier in Multiply (0 to 5) and centimetres in Set / Add / Subtract (0 to 500):
its hard range follows the mode, in the panel, in stored data and in what the network gets (#160 held all four to
0..5, so "Set 10 cm" cut to 5 cm). The base Length reads each lock's "Length ×" setting, so that follows too."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_grooming_effects_panel import _influence_shown, app, env, prefs  # noqa: E402,F401  (pytest fixtures)

from tools.fx.grooming import config, effects as fx, effects_net, limits, model  # noqa: E402
from tools.fx.grooming import controller as ctl  # noqa: E402
from tools.fx.grooming.effects_panel import SEL_EFFECT  # noqa: E402

CM_MODES = ("set", "add", "subtract")
BASE = config.EFFECT_BASE_IDS["length"]


def _params(view) -> dict:
    return {s["key"]: s for s in view.props["params"] if "key" in s}


@pytest.fixture
def panel(env):
    adapter, view, c = env
    view.show_properties = lambda props: setattr(view, "props", props)
    return adapter, view, c


@pytest.mark.parametrize("mode", CM_MODES)
def test_an_added_length_keeps_ten_centimetres_down_to_the_network(panel, mode) -> None:
    adapter, view, c = panel
    eid = c.effects_add("length")
    c.effects_set_param(eid, "mode", mode)
    c.effects_set_param(eid, "value", 10.0)
    data = c.data()
    e = data.effect(eid)
    assert e.params["value"] == 10.0
    assert model.GroomData.from_json(adapter.text).effect(eid).params["value"] == 10.0
    spec = _params(view)["value"]
    assert spec["limit"].hi == 500.0 and spec["unit"] == "cm" and spec["range"][1] >= 30.0


def test_multiply_keeps_its_multiplier_range(panel) -> None:
    adapter, view, c = panel
    eid = c.effects_add("length")
    c.effects_set_param(eid, "value", 10.0)
    assert c.data().effect(eid).params["value"] == 5.0
    spec = _params(view)["value"]
    assert spec["limit"].hi == 5.0 and spec["unit"] == "" and spec["range"] == (0.0, 2.0)
    c.select(ctl.SEL_DEFAULTS)
    c.set_value("length_mult", 10.0)
    assert c.data().defaults["length_mult"] == 5.0


def test_past_the_centimetre_range_is_clamped_and_said(panel) -> None:
    _adapter, view, c = panel
    eid = c.effects_add("length")
    c.effects_set_param(eid, "mode", "add")
    c.effects_set_param(eid, "value", 9999.0)
    assert c.data().effect(eid).params["value"] == 500.0
    assert "9999" in view.messages[-1][0] and "500" in view.messages[-1][0]


@pytest.mark.parametrize("mode", CM_MODES)
def test_the_lock_setting_is_centimetres_when_the_base_length_is(panel, mode) -> None:
    adapter, view, c = panel
    c.effects_set_param(BASE, "mode", mode)
    c.select(ctl.SEL_DEFAULTS)
    c.set_value("length_mult", 10.0)
    assert c.data().defaults["length_mult"] == 10.0
    assert model.GroomData.from_json(adapter.text).defaults["length_mult"] == 10.0
    data = c.data()
    assert fx.resolved_params(data.effect(BASE), data.resolve(data.locks[0].id))["value"] == 10.0


def test_back_to_multiply_brings_value_and_setting_back_and_says_so(panel) -> None:
    _adapter, view, c = panel
    eid = c.effects_add("length")
    c.effects_set_param(eid, "mode", "set")
    c.effects_set_param(eid, "value", 40.0)
    c.effects_set_param(eid, "mode", "multiply")
    assert c.data().effect(eid).params["value"] == 5.0
    assert "value 40" in view.messages[-1][0]

    c.effects_set_param(BASE, "mode", "set")
    c.select(ctl.SEL_DEFAULTS)
    c.set_value("length_mult", 40.0)
    c.select(SEL_EFFECT, (BASE,))
    c.effects_set_param(BASE, "mode", "multiply")
    assert c.data().defaults["length_mult"] == 5.0
    assert "length x" in view.messages[-1][0].lower()


@pytest.mark.parametrize("mode", CM_MODES)
def test_the_network_gets_centimetres_in_scene_units(mode) -> None:
    params = limits.clamp_params("length", {"mode": mode, "value": 10.0, "method": "cut", "random_min": 1.0,
                                            "random_max": 1.0, "cull_below_cm": 0.0})
    e = fx.LockEffect(id=20, kind="length", params=params, opacity=1.0, amount=1.0, variation=0.0, seed=0, ramp=None,
                      field=None, masked=False)
    packed, _strings = effects_net.pack_effect(e, 100.0, [])       # a scene in metres
    assert packed[effects_net.P0 + 2] == pytest.approx(0.1)
