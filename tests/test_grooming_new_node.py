"""What OnCreated sets on a node made now: Display at Hair (the user, 2026-12-17), while the parm's own default stays
Hair preview, so a scene saved at that default (which holds no value of the parm) opens as it was."""
from __future__ import annotations

import contextlib
import re
import types
from pathlib import Path

import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config, model

BUILD = (Path(__file__).resolve().parents[1] / "tools/fx/grooming/build_hda.py").read_text(encoding="utf-8")


class _Node:
    def __init__(self, text: str = "") -> None:
        self.text, self.values = text, {ga.PARM_DISPLAY: 2}

    def parm(self, name):
        if name not in self.values:
            return None
        return types.SimpleNamespace(set=lambda v: self.values.__setitem__(name, v))


@pytest.fixture(autouse=True)
def _hou(monkeypatch):
    undos = types.SimpleNamespace(disabler=contextlib.nullcontext)
    monkeypatch.setattr(ga, "hou", types.SimpleNamespace(undos=undos, Error=RuntimeError))
    monkeypatch.setattr(ga, "data_text", lambda node: node.text)


def test_a_new_node_draws_hair():
    n = _Node()
    assert ga.new_node_display(n) and config.DISPLAY_MODES[n.values[ga.PARM_DISPLAY]] == "hair"


def test_a_node_pasted_with_a_groom_keeps_its_display():
    data = model.GroomData()
    data.locks.append(model.Lock(id=1, name="a", group="g"))
    n = _Node(data.to_json())
    assert not ga.new_node_display(n) and n.values[ga.PARM_DISPLAY] == 2


def test_the_parms_default_stays_hair_preview():
    got = re.search(r'"display_mode", "Display".*?default_value=(\d)', BUILD, re.S)
    assert config.DISPLAY_MODES[int(got.group(1))] == "hair_preview"
