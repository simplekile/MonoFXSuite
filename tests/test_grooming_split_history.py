"""t148: the kept inputs of the last few region splits, by their token (an undo puts an older split back)."""
from __future__ import annotations

import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config, logic


@pytest.fixture
def clean():
    ga._LAST_SPLIT.pop(-7, None)
    ga._SPLIT_HISTORY.pop(-7, None)
    yield -7
    ga._LAST_SPLIT.pop(-7, None)
    ga._SPLIT_HISTORY.pop(-7, None)


def entry(token):
    return (token,) + (None,) * 14


def test_the_latest_and_older_splits_are_found_by_token(clean):
    sid = clean
    for t in ("a", "b", "c"):
        ga._keep_split(sid, entry(t))
    assert ga._LAST_SPLIT[sid][0] == "c"
    assert ga._split_entry(sid, "c")[0] == "c"
    assert ga._split_entry(sid, "a")[0] == "a"     # an undo two edits back
    assert ga._split_entry(sid, "zz") is None
    assert ga._split_entry(sid, "") is None


def test_only_the_last_few_are_kept(clean):
    sid = clean
    n = config.SPLIT_HISTORY
    for k in range(n + 3):
        ga._keep_split(sid, entry(f"t{k}"))
    kept = [k for k in range(n + 3) if ga._split_entry(sid, f"t{k}") is not None]
    assert kept == list(range(3, n + 3))


def test_a_token_written_again_moves_to_the_newest(clean):
    sid = clean
    n = config.SPLIT_HISTORY
    for k in range(n):
        ga._keep_split(sid, entry(f"t{k}"))
    ga._keep_split(sid, entry("t0"))          # kept again: now the newest, t1 is the oldest
    ga._keep_split(sid, entry("new"))
    assert ga._split_entry(sid, "t0") is not None
    assert ga._split_entry(sid, "t1") is None


class _Frozen:
    """What `_owner_dist_moved` reads of a frozen split: owner_dist per point."""

    def __init__(self, held):
        self.held = held

    def findPointAttrib(self, name):
        return object() if self.held is not None else None

    def pointFloatListAttribValues(self, name):
        return self.held


def _mesh(rows):
    """rows: per point [(dist, lock), ...]"""
    return logic.MeshNear([d for r in rows for d, _ in r], [lid for r in rows for _, lid in r], [len(r) for r in rows])


def test_owner_dist_is_redone_where_an_owners_distance_changed():
    old = _mesh([[(1.0, 1), (2.0, 2)], [(3.0, 1), (4.0, 2)], [(5.0, 1), (6.0, 2)]])
    new = _mesh([[(1.0, 1), (2.5, 2)], [(3.0, 1), (4.5, 2)], [(5.0, 1), (6.0, 2)]])
    owners = [[1], [2], [1, 2]]
    # point 0: lock 2 moved but owns nothing there; point 1: its owner moved; point 2: nothing moved
    assert ga._owner_dist_moved(old, new, owners, _Frozen(None)) == [1]
    assert ga._owner_dist_moved(old, old, owners, _Frozen(None)) == []


def test_another_layout_compares_with_what_the_split_holds():
    new = _mesh([[(1.0, 1), (2.0, 2), (0.5, 3)], [(3.0, 1), (4.0, 2), (0.7, 3)]])
    old = _mesh([[(1.0, 1), (2.0, 2)], [(3.0, 1), (4.0, 2)]])
    owners = [[1], [3]]
    held = [(1.0,), (9.0,)]           # point 1 now owned by the new lock 3: its value differs
    assert ga._owner_dist_moved(old, new, owners, _Frozen(held)) == [1]
    assert ga._owner_dist_moved(old, new, owners, _Frozen(None)) == [0, 1]
