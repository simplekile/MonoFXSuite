"""t250: Edit points' Bezier arm grips (`grooming_points_state`, the user's "vẽ kiểu bezier", 2026-12-21). The state needs
Houdini, so its arm methods are taken from the source and run on a stand-in: the tips sit at handle + arm, a drag puts
the dragged tip on the view plane through it and turns the other arm in line keeping its length (Alt: apart), and the
preview spine follows the dragged arms."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from tools.fx.grooming import lock_curve

SRC = (Path(__file__).resolve().parents[1] / "apps/houdini/grooming_points_state.py").read_text(encoding="utf-8")
NAMES = ("_arms_of", "_arm_tips", "_arm_drag", "_preview_spine")


def _methods():
    tree = ast.parse(SRC)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and any(
        isinstance(f, ast.FunctionDef) and f.name == "_arm_drag" for f in n.body))
    got = [f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name in NAMES]
    mod = ast.Module(body=got, type_ignores=[])
    ns = {"_np": lambda: np, "pv": None, "pk": None}
    exec(compile(mod, "points_state_arms", "exec"), ns)
    return {n: ns[n] for n in NAMES}


class Stand:
    def __init__(self):
        m = _methods()
        for n, f in m.items():
            setattr(self, n, f.__get__(self))
        H = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]])
        A = np.zeros((3, 6))
        A[1] = [-0.3, 0.0, 0.0, 0.3, 0.0, 0.0]
        self.locks = {7: {"world": H, "drawn": True, "kind": lock_curve.BEZIER, "arms": A}}
        self.order = [7]
        self.preview = {}
        self.arm_preview = {}
        self.drawn = 0

    def worlds(self):
        return {i: self.preview.get(i, self.locks[i]["world"]) for i in self.order}

    def redraw(self):
        self.drawn += 1

    def _redraw_viewport(self):
        pass


def test_tips_are_handle_plus_arm_and_a_corner_has_none():
    s = Stand()
    tips = s._arm_tips()
    assert set(tips) == {(7, 1, 0), (7, 1, 1)}
    assert np.allclose(tips[(7, 1, 1)][1], [1.3, 0.0, 0.0]) and np.allclose(tips[(7, 1, 0)][1], [0.7, 0.0, 0.0])
    s.locks[7]["kind"] = lock_curve.THROUGH
    assert s._arm_tips() == {}


def test_a_drag_moves_the_tip_on_the_view_plane_and_turns_the_other_arm_in_line():
    s = Stand()
    tip0 = np.array([1.3, 0.0, 0.0])
    c = {"hit": (7, 1, 1), "tip0": tip0, "alt": False}
    s._arm_drag(c, np.array([1.3, 0.5, 5.0]), np.array([0.0, 0.0, -1.0]))     # front view, the cursor 0.5 up
    A = s.arm_preview[7]
    assert np.allclose(A[1][3:], [0.3, 0.5, 0.0])                           # on the plane z = 0 through the tip
    other = A[1][:3]
    assert np.isclose(np.linalg.norm(other), 0.3)                           # its length kept
    assert np.allclose(np.cross(other, A[1][3:]), 0.0) and np.dot(other, A[1][3:]) < 0   # in line, opposite
    assert np.allclose(s.locks[7]["arms"][1], [-0.3, 0, 0, 0.3, 0, 0])      # stored arms untouched until release
    spine = s._preview_spine(s.locks[7], s.worlds()[7])
    assert spine[:, 1].max() > 0.05                                         # the preview follows the dragged arm


def test_alt_drags_one_arm_alone():
    s = Stand()
    c = {"hit": (7, 1, 0), "tip0": np.array([0.7, 0.0, 0.0]), "alt": True}
    s._arm_drag(c, np.array([0.7, -0.4, 5.0]), np.array([0.0, 0.0, -1.0]))
    A = s.arm_preview[7]
    assert np.allclose(A[1][:3], [-0.3, -0.4, 0.0]) and np.allclose(A[1][3:], [0.3, 0.0, 0.0])
