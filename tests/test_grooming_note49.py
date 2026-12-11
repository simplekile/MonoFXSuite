"""MONO Grooming v0.3 note 49 (the user, 2026-12-04; plan `docs/plans/grooming_v0_3.md` "W2 phase B part 2"): a lock's
root area is its section at the root handle, the oval Width x Depth turned by its tilt and laid on the skin; it is the
footprint of the skin split; the section floor goes (a warning instead). The pure parts."""
from __future__ import annotations

import math
import random

import numpy as np
import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import logic
from tools.fx.grooming.logic import Oval


def test_root_oval_lays_the_section_on_the_skin_and_turns_with_the_tilt():
    # a lock lying along +z on a skin facing +y, its width across (+x): width axis x, depth axis along the lock
    o = logic.root_oval((1, 0, 0), (0, 0, 1), (0, 1, 0), 0.0, 2.0, 0.6)
    assert np.allclose(o.a, (1, 0, 0)) and o.sa == pytest.approx(1.0) and o.sb == pytest.approx(0.3)
    assert abs(np.dot(o.a, o.b)) < 1e-12 and abs(np.dot(o.b, (0, 1, 0))) < 1e-12
    # a quarter turn of tilt about the tangent turns the width axis onto the minor axis (cross(t, a) = -y here),
    # which lies along the normal: laid on the skin it is degenerate, so the oval becomes a circle of the larger half
    q = logic.root_oval((1, 0, 0), (0, 0, 1), (0, 1, 0), math.pi / 2, 2.0, 0.6)
    assert q.sa == pytest.approx(1.0) and q.sb == pytest.approx(1.0)
    # a lock standing up from the skin (tangent = normal): a tilt turns the oval in the skin's plane
    s = logic.root_oval((1, 0, 0), (0, 1, 0), (0, 1, 0), math.pi / 2, 2.0, 0.6)
    assert np.allclose(np.abs(s.a), (0, 0, 1), atol=1e-12)


def test_oval_distance_is_one_on_the_oval():
    o = Oval((1, 0, 0), (0, 0, 1), 0.4, 0.1)
    assert logic.oval_distance((0.4, 0, 0), (0, 0, 0), o) == pytest.approx(1.0)
    assert logic.oval_distance((0, 0.0, 0.1), (0, 0, 0), o) == pytest.approx(1.0)
    # t119: the normal part counts, over the larger half (an ellipsoid, not a cylinder through the head)
    assert logic.oval_distance((0, 0.3, 0.1), (0, 0, 0), o) == pytest.approx(1.25)
    assert logic.oval_distance((1, 0, 0), (0, 0, 0), Oval((1, 0, 0), (0, 0, 1), 0.0, 0.1)) == math.inf
    assert logic.oval_distance((0.3, 0.4, 0), (0, 0, 0), 0.5) == pytest.approx(1.0)
    assert logic.oval_distance((0.3, 0.4, 0), (0, 0, 0), 0.0) == math.inf

