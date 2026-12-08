"""t152 (the user's pick C, 2026-12-08; docs/plans/grooming_influence_review.md): a new drawn lock grows as its
neighbour does (Influence Mode, Influence, Max reach); an Influence layer over a lock at 0 says it does nothing; the panel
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


def test_overrides_are_the_neighbours_where_they_differ() -> None:
    goat = {"influence_mode": 1.0, "influence": 0.0, "max_reach_cm": 6.0}       # Goat's All locks
    fore = {"influence_mode": 0.0, "influence": 0.0, "max_reach_cm": 2.5}       # its forehead drawn locks
    assert logic.new_drawn_overrides(goat, fore) == {"influence_mode": 0.0, "max_reach_cm": 2.5}
    assert logic.new_drawn_overrides(goat, goat) == {}                          # the crown's locks inherit: nothing
    assert logic.new_drawn_overrides(dict(model.BUILTIN_DEFAULTS), dict(model.BUILTIN_DEFAULTS)) == {}
    assert logic.new_drawn_overrides(goat, None) == {}                          # no lock: All locks' values
    assert logic.new_drawn_overrides(goat, {"influence": 1.5}) == {"influence": 1.5}


def test_goat_like_data_gives_the_new_lock_its_neighbours_settings() -> None:
    d = GroomData(defaults={"influence_mode": 1.0, "influence": 0.0, "max_reach_cm": 6.0},
                  groups=[Group(id="fore", name="forehead"), Group(id="top", name="hair_top")],
                  locks=[Lock(id=1, name="forehead_01", group="fore", root=(0, 0, 0),
                              overrides={"influence_mode": 0.0, "max_reach_cm": 2.5}),
                         Lock(id=2, name="hair_top_01", group="top", root=(0.2, 0, 0))])
    lk = d.add_drawn_lock("fore", [[0.1, 0, 0], [0.1, 1, 0]], 2.0, 0.6)
    nb = logic.drawn_neighbour(lk.curve[0], lk.group, [(x.id, x.group, x.root) for x in d.locks if x.id != lk.id])
    assert nb == 1
    lk.overrides.update(logic.new_drawn_overrides(d.resolve(lk.id), d.resolve(nb)))
    s = d.resolve(lk.id)
    assert (s["influence_mode"], s["influence"], s["max_reach_cm"]) == (0.0, 0.0, 2.5)
    assert set(lk.overrides) == {"influence_mode", "max_reach_cm"}
    assert d.resolve(2)["max_reach_cm"] == 6.0        # the others keep what they had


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

def test_influence_layer_says_it_does_nothing_on_a_lock_at_zero() -> None:
    d = GroomData(groups=[Group(id="g", name="G")],
                  locks=[Lock(id=1, name="a", group="g", overrides={"influence": 0.0}),
                         Lock(id=2, name="b", group="g"),
                         Lock(id=3, name="c", group="g", overrides={"influence": 0.0}, excluded=True)])
    lay = d.add_mask(kind="influence", scope="group", group="g")
    assert [lk.name for lk in layers.influence_zero_locks(d, lay)] == ["a"]     # excluded c grows nothing
    d.lock(1).overrides["influence"] = 0.4
    assert layers.influence_zero_locks(d, lay) == []
    assert layers._names_short(list("abcdef")) == "a, b, c, d and 2 more"


# ---- the panel ----

class _Adapter(tc.FakeAdapter):
    def __init__(self):
        super().__init__()
        self.asked = []

    def outside_oval(self, node, ids):
        self.asked.append(list(ids))
        return {2: 0.61}


def test_panel_shows_outside_root_area_for_one_lock() -> None:
    adapter = _Adapter()
    view = tc.RecordingView()
    c = ctl.GroomController(adapter, view, adapter.node)
    c.select_locks([2])
    assert ("Outside root area", "61 % of its skin") in view.props["territory_info"]   # v0.4: TERRITORY section
    n = len(adapter.asked)
    c.select_locks([2])                       # same data: read once
    assert len(adapter.asked) == n
    c.select_locks([1])                       # owns no skin: no row
    assert not any(k == "Outside root area" for k, _v in view.props["territory_info"])
    c.select_locks([1, 2])                    # several locks: no row
    assert not any(k == "Outside root area" for k, _v in view.props["territory_info"])


def test_influence_tip_says_zero_is_not_always_the_oval() -> None:
    tip = ctl.SETTING_TIPS["influence"]
    assert "Outside root area" in tip and "changes nothing on a lock at 0" in tip
