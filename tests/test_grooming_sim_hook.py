"""v0.4 W6, the sim fallback hook (plan 5.6, P11 (a)): shot.sim_centres / sim_frames / sim_lines and the network
half's wiring in build_hda (no Houdini)."""
from __future__ import annotations

import math

import ast
import os

import numpy as np
import pytest

from tools.fx.grooming import config, shot

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = open(os.path.join(ROOT, "tools", "fx", "grooming", "build_hda.py"), encoding="utf-8").read()


def _value(name: str):
    """A module-level constant of build_hda.py (it imports hou: read as text)."""
    for node in ast.parse(BUILD).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


def _tube(R=24, S=8, bend=0.0):
    """A rig-mesh tube: rings along a curve in x-z, radius 1 x 0.5."""
    rings = []
    for r in range(R):
        u = r / (R - 1)
        ang = bend * u
        c = np.array([math.sin(ang) * 10 * u, 0.0, math.cos(ang) * 10 * u])
        t = np.array([math.sin(ang), 0.0, math.cos(ang)])
        x = np.array([0.0, 1.0, 0.0])
        y = np.cross(t, x)
        th = 2 * math.pi * np.arange(S) / S
        rings.append(c + np.outer(np.cos(th), x) * 1.0 + np.outer(np.sin(th), y) * 0.5)
    return np.array(rings)


def test_sim_frames_of_the_reference_centres_give_the_reference_back():
    ref = shot.frames_of(_tube(bend=0.6))
    rest = shot.frames_of(_tube())
    got = shot.sim_frames(ref.centre, ref, rest)
    for k in ("centre", "width_axis", "depth_axis", "normal"):
        assert np.allclose(getattr(got, k), getattr(ref, k), atol=1e-9), k
    assert np.allclose(got.width, rest.width) and np.allclose(got.depth, rest.depth)
    assert got.ok.all()


def test_sim_frames_follow_a_turned_guide():
    rest = shot.frames_of(_tube())
    ang = 0.7
    m = np.array([[math.cos(ang), 0, math.sin(ang)], [0, 1, 0], [-math.sin(ang), 0, math.cos(ang)]])
    moved = rest.centre @ m.T + np.array([3.0, 1.0, 2.0])
    got = shot.sim_frames(moved, rest, rest)
    assert np.allclose(got.normal, rest.normal @ m.T, atol=1e-6)
    assert np.allclose(got.width_axis, rest.width_axis @ m.T, atol=1e-6)
    assert np.allclose(np.einsum("rk,rk->r", got.width_axis, got.normal), 0, atol=1e-9)


def test_sim_centres_same_count_and_resampled():
    guide = np.concatenate([[[0.0, 0.0, -0.5]], np.c_[np.zeros(24), np.zeros(24), np.linspace(0, 10, 24)]])
    c, why = shot.sim_centres(guide + 1.0, guide)
    assert why == "" and len(c) == 24 and np.allclose(c, guide[1:] + 1.0)
    dense = shot.resample(guide, np.linspace(0, 1, 97))
    c2, why2 = shot.sim_centres(dense, guide)
    assert why2 == "" and np.allclose(c2, guide[1:], atol=1e-9)


@pytest.mark.parametrize("pts,word", [([[0, 0, 0]], "fewer than 2"), ([[0, 0, 0], [0, float("nan"), 1]], "not a number")])
def test_sim_centres_refuses(pts, word):
    c, why = shot.sim_centres(np.array(pts, float), np.zeros((25, 3)))
    assert c is None and word in why


def test_sim_lines():
    names = {3: "hair_back_03", 5: "hair_back_05", 9: "hair_back_09"}
    assert shot.sim_lines({}, [], [], {}, True) == ("", [])
    line, info = shot.sim_lines(names, [], [], {}, False)
    assert line == "" and "not wired" in info[0] and "3 locks" in info[0]
    line, info = shot.sim_lines(names, [3], [5], {9: "the simmed guide has a point that is not a number"}, True)
    assert line == "2 sim locks without a usable simmed guide (follow the rig)"
    assert info[0] == "1 lock follows the simmed guides"
    assert any("hair_back_05: no simmed guide" in x for x in info)
    assert any(x.startswith("hair_back_09: the simmed guide") for x in info)


def test_inputs_outputs_and_hook_code():
    labels = _value("INPUT_LABELS")
    assert labels[4] == "Sim guides" and len(labels) == 5
    assert config.OUTPUT_LABELS[4] == "Sim guides"
    assert len(_value("INPUT_HELP")) == len(labels) and len(_value("OUTPUT_HELP")) == len(config.OUTPUT_LABELS)
    # unwired input 4: the switch passes RIG_SHOT itself (outputs as W5 cooked them)
    assert _value("SIM_WIRED_EXPR") == 'if(strcmp(opinputpath("..", 4), ""), 1, 0)'
    assert "grooming_shot.cook_sim(" in _value("PY_RIG_SIM") and "cook_sim_rest(" in _value("PY_SIM_REST")
    vex = _value("VEX_SIM_GUIDES")
    assert 'detail(3, "deform_ok", 0)' in vex and '"pin"' in vex
    net = BUILD[BUILD.index("def _shot_net"):BUILD.index("def _copy_loop")]
    assert '"rig_sim_wired", [rig_shot, rig_sim]' in net and '"output4"' in net and "setInput(4)" not in net
    # the deforms read the switch, so both output 1 and the display take the simmed frames
    assert net.index('"rig_sim_wired"') < net.index('_shot_rig_deform(sub, "groom_rig"')
    assert config.MOTION_HOUDINI_SIM in config.MOTIONS


def test_the_hook_functions_are_exported():
    from apps.houdini import grooming_shot as gs
    for name in ("cook_sim_rest", "cook_sim", "sim_lock_ids", "sim_wired"):
        assert name in gs.__all__ and callable(getattr(gs, name))
