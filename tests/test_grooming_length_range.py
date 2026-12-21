"""The Length effect's number is a multiplier in Multiply (0 to 5) and centimetres in Set / Add / Subtract (0 to 500):
its hard range follows the mode, in the panel, in stored data and in what the network gets (#160 held all four to
0..5, so "Set 10 cm" cut to 5 cm). Since schema 20 a Length on a lock holds its own number."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_grooming_effects_panel import _influence_shown, app, env, prefs  # noqa: E402,F401  (pytest fixtures)

from tools.fx.grooming import effects as fx, effects_net, limits, model  # noqa: E402
from tools.fx.grooming import controller as ctl  # noqa: E402

CM_MODES = ("set", "add", "subtract")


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


def test_past_the_centimetre_range_is_clamped_and_said(panel) -> None:
    _adapter, view, c = panel
    eid = c.effects_add("length")
    c.effects_set_param(eid, "mode", "add")
    c.effects_set_param(eid, "value", 9999.0)
    assert c.data().effect(eid).params["value"] == 500.0
    assert "9999" in view.messages[-1][0] and "500" in view.messages[-1][0]


@pytest.mark.parametrize("mode", CM_MODES)
def test_a_length_on_one_lock_keeps_its_centimetres(panel, mode) -> None:
    adapter, view, c = panel
    c.select(ctl.SEL_DEFAULTS)
    c.effects_add("length")
    c.select(ctl.SEL_LOCKS, (1,))
    eid = c.effects_add("length", params={"mode": mode, "value": 10.0})
    data = model.GroomData.from_json(adapter.text)
    assert [e.id for e in data.lock_stack(1)] == [eid] and data.lock_stack(1)[0].params["value"] == 10.0


def test_back_to_multiply_brings_the_value_back_and_says_so(panel) -> None:
    _adapter, view, c = panel
    eid = c.effects_add("length")
    c.effects_set_param(eid, "mode", "set")
    c.effects_set_param(eid, "value", 40.0)
    c.effects_set_param(eid, "mode", "multiply")
    assert c.data().effect(eid).params["value"] == 5.0
    assert "value 40" in view.messages[-1][0]


@pytest.mark.parametrize("mode", CM_MODES)
def test_the_network_gets_centimetres_in_scene_units(mode) -> None:
    params = limits.clamp_params("length", {"mode": mode, "value": 10.0, "method": "cut", "random_min": 1.0,
                                            "random_max": 1.0, "cull_below_cm": 0.0})
    e = fx.LockEffect(id=20, kind="length", params=params, opacity=1.0, amount=1.0, variation=0.0, seed=0, ramp=None,
                      field=None, masked=False)
    packed, _strings = effects_net.pack_effect(e, 100.0, [])       # a scene in metres
    assert packed[effects_net.P0 + 2] == pytest.approx(0.1)
