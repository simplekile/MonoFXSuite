"""t152 (the user's pick C, 2026-12-08; docs/plans/grooming_influence_review.md): a new drawn lock grows as its
neighbour does (Exclusive, Root spread since t168); an Influence layer over a lock at 0 says it does nothing; the panel
shows a lock's share of skin outside its root oval. No Houdini."""

from __future__ import annotations

import numpy as np
import pytest

from tools.fx.grooming import layers, logic, model
from tools.fx.grooming import controller as ctl
from tools.fx.grooming.model import GroomData, Group, Lock

import tests.test_grooming_controller as tc


# ---- the neighbour and the overrides ----

def test_neighbour_is_the_nearest_root_of_its_group_else_any() -> None:
    locks = [(1, "a", (0.0, 0.0, 0.0)), (2, "b", (0.5, 0.0, 0.0)), (3, "a", (3.0, 0.0, 0.0)), (4, "a", None)]
    assert logic.drawn_neighbour((0.4, 0.0, 0.0), "a", locks) == 1          # 2 is nearer but of another group
    assert logic.drawn_neighbour((0.4, 0.0, 0.0), "c", locks) == 2          # none of its group: the nearest
    assert logic.drawn_neighbour((0.0, 0.0, 0.0), "a", [(4, "a", None)]) is None
    assert logic.drawn_neighbour((1.5, 0.0, 0.0), "a", [(7, "a", (0, 0, 0)), (5, "a", (3, 0, 0))]) == 5  # tie: lower id


def test_data_gives_the_new_lock_its_neighbours_settings() -> None:
    d = GroomData(defaults={"overlap_stack": 1.0, "root_spread_cm": 0.0},
                  groups=[Group(id="fore", name="forehead"), Group(id="top", name="hair_top")],
                  locks=[Lock(id=1, name="forehead_01", group="fore", root=(0, 0, 0),
                              overrides={"overlap_stack": 0.0, "overlap_edge": 1.0, "root_spread_cm": 0.4}),
                         Lock(id=2, name="hair_top_01", group="top", root=(0.2, 0, 0))])
    lk = d.add_drawn_lock("fore", [[0.1, 0, 0], [0.1, 1, 0]], 2.0, 0.6)
    nb = logic.drawn_neighbour(lk.curve[0], lk.group, [(x.id, x.group, x.root) for x in d.locks if x.id != lk.id])
    assert nb == 1
    lk.overrides.update(logic.new_drawn_overrides(d.resolve(lk.id), d.resolve(nb)))
    s = d.resolve(lk.id)
    assert (s["overlap_stack"], s["overlap_edge"], s["root_spread_cm"]) == (0.0, 1.0, 0.4)
    assert set(lk.overrides) == {"overlap_stack", "overlap_edge", "root_spread_cm"}
    assert d.resolve(2)["root_spread_cm"] == 0.0           # the others keep what they had


# ---- share outside the oval ----

def _oval(w=2.0, d=0.6):
    return logic.root_oval((1, 0, 0), (0, 1, 0), (0, 0, 1), 0.0, w, d)


def test_share_outside_oval_counts_by_weight() -> None:
    fp = _oval()          # half axes 1.0 (x) and 0.3 (y)
    P = np.array([[0, 0, 0], [0.5, 0, 0], [2.0, 0, 0], [0, 1.0, 0], [5, 5, 0]], dtype=float)
    owners = [[7], [7], [7], [7, 8], [8]]
    assert logic.share_outside_oval(P, owners, 7, (0, 0, 0), fp) == pytest.approx(1.5 / 3.5)
    w = [[], [], [], [0.25, 0.75], []]            # [] = even, as the frozen split writes it
    assert logic.share_outside_oval(P, owners, 7, (0, 0, 0), fp, w) == pytest.approx(1.25 / 3.25)
    assert logic.share_outside_oval(P, owners, 9, (0, 0, 0), fp) is None
    assert logic.share_outside_oval(P, owners, 8, (0, 0, 0), fp) == 1.0


# ---- the Influence layer's notice ----

# ---- the panel ----

class _Adapter(tc.FakeAdapter):
    def __init__(self):
        super().__init__()
        self.asked = []

    def outside_oval(self, node, ids, data=None):
        self.asked.append(list(ids))
        return {2: 0.61}


def test_panel_shows_outside_root_area_for_one_lock() -> None:
    adapter = _Adapter()
    view = tc.RecordingView()
    c = ctl.GroomController(adapter, view, adapter.node)
    c.select_locks([2])
    assert ("Outside root area", "61 % of its skin") in view.props["measured"]
    n = len(adapter.asked)
    c.select_locks([2])                       # same data: read once
    assert len(adapter.asked) == n
    c.select_locks([1])                       # owns no skin: no row
    assert not any(k == "Outside root area" for k, _v in view.props["measured"])
    c.select_locks([1, 2])                    # several locks: no row
    assert not any(k == "Outside root area" for k, _v in view.props["measured"])

