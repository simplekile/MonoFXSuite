"""The strand count the panel shows for a lock held to its root oval (Spread 0): density x the oval's free skin, which is
where its roots grow, not density x the prims it owns (the user's Helen: 110,195 said, 173,233 grown). The real count is
checked on a scene by tests/houdini/grooming/accept_lock_counts.py; fakes stand in for hou here."""
from __future__ import annotations

from pathlib import Path

import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config

BUILD = (Path(__file__).parent.parent / "tools/fx/grooming/build_hda.py").read_text(encoding="utf-8")


class _Geo:
    def __init__(self, **attribs):
        self.attribs = attribs

    def findPrimAttrib(self, name):
        return name if name in self.attribs else None

    def primIntAttribValues(self, name):
        return self.attribs[name]

    primFloatAttribValues = primStringAttribValues = primIntAttribValues


class _Node:
    def __init__(self, has=True):
        self.has = has

    def node(self, name):
        return self if self.has and name == ga.NODE_OVAL_COUNT else None

    def sessionId(self):
        return 991


@pytest.fixture
def scene(monkeypatch):
    state = {"split": 1, "cooks": 0, "areas": [4.5, -1.0, 0.0, 2.0]}

    def cooked(_node, name):
        assert name == ga.NODE_OVAL_COUNT
        state["cooks"] += 1
        return _Geo(**{config.ATTR_LOCK_ID: (1, 2, 3, -1), "oval_cm2": tuple(state["areas"])})

    monkeypatch.setattr(ga, "_cooked", cooked)
    monkeypatch.setattr(ga, "_region_area_key", lambda node: state["split"])
    monkeypatch.setattr(ga, "_OVAL_AREAS", {})
    return state


def _spines(groups=("a", "a", "b", "")):
    return _Geo(**{config.ATTR_LOCK_ID: (1, 2, 3, -1), config.ATTR_GROUP: tuple(groups)})


def test_only_locks_held_to_their_oval_have_an_area(scene):
    # lock 2 is not held to its oval (its count stays density x the prims it owns), lock 3 has no free skin: 0 strands
    assert ga._oval_areas(_Node(), _spines()) == {1: 4.5, 3: 0.0}


def test_the_areas_are_kept_until_the_split_or_a_group_changes(scene):
    node = _Node()
    ga._oval_areas(node, _spines())
    ga._oval_areas(node, _spines())             # a density edit: the same split and groups
    assert scene["cooks"] == 1
    scene["split"], scene["areas"] = 2, [5.0, -1.0, 0.0, 2.0]
    assert ga._oval_areas(node, _spines())[1] == 5.0
    ga._oval_areas(node, _spines(("a", "b", "b", "")))
    assert scene["cooks"] == 3


def test_nothing_is_kept_without_a_split_and_an_older_node_has_no_count(scene):
    scene["split"] = None
    ga._oval_areas(_Node(), _spines())
    ga._oval_areas(_Node(), _spines())
    assert scene["cooks"] == 2
    assert ga._oval_areas(_Node(has=False), _spines()) == {}


def test_the_hair_and_the_count_read_one_rule():
    frame = BUILD[BUILD.index("VEX_REGION_FRAME = "):BUILD.index("VEX_OVAL_COUNT = ")]
    count = BUILD[BUILD.index("VEX_OVAL_COUNT = "):BUILD.index("VEX_FP_OUT = ")]
    assert "VEX_OVAL_SAMPLES" in frame and "VEX_OVAL_SAMPLES" in count
    assert BUILD.count("wgt /= max(dv[at], 1.0)") == 1
