"""t205 (the user's report 2026-12-13): Measure changes split inputs (the lock's root oval from its card, its mesh), so
it names the measured locks for the split (note 30): write_data then updates the regions in Measure's own undo step,
and the first edit after Measure no longer re-splits every lock. The hair check is hython in the sandbox
(`tests/t205_measure_regions/`)."""
from __future__ import annotations

import types

import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import model


def _data() -> model.GroomData:
    return model.GroomData(groups=[model.Group(id="g", name="g")],
                           locks=[model.Lock(id=1, name="g_01", group="g", root=(0, 0, 0), length=10.0),
                                  model.Lock(id=2, name="g_02", group="g", root=(5, 0, 0), length=10.0),
                                  model.Lock(id=3, name="drawn_01", group="g", source="drawn",
                                             curve=[(0, 0, 0), (0, 1, 0)], width_cm=1.0, depth_cm=0.3)])


@pytest.fixture
def adapter(monkeypatch):
    """measure_locks / measure_again with the node's reads and writes replaced: `written` holds (label, the locks
    named for the split) of each write_data."""
    d = _data()
    written = []
    monkeypatch.setattr(ga, "read_data", lambda node: d)
    rec = types.SimpleNamespace(method="loop", note="")
    monkeypatch.setattr(ga, "measure_records", lambda node, ids, method: {int(i): rec for i in ids})
    monkeypatch.setattr(ga, "write_data", lambda node, data, label: written.append((label, data.pending_split())))
    monkeypatch.setattr(ga, "_status", lambda text: None)
    return d, written


def test_measure_names_the_measured_locks_for_the_split(adapter):
    d, written = adapter
    out = ga.measure_locks(None)
    assert out["measured"] == [1, 2]
    assert written == [(ga.config.UNDO_MEASURE, {1, 2})]
    assert d.regions_stale and "2 locks: measured from the mesh" in d.stale_why


def test_measure_again_names_the_measured_locks_for_the_split(adapter):
    d, written = adapter
    out = ga.measure_again(None, [2, 3])         # the drawn lock is never measured
    assert out["measured"] == [2]
    assert written == [(ga.config.UNDO_MEASURE_AGAIN, {2})]
    assert "g_02: measured from the mesh" in d.stale_why


def test_nothing_measured_names_nothing(adapter, monkeypatch):
    d, written = adapter
    monkeypatch.setattr(ga, "measure_records", lambda node, ids, method: {})
    assert ga.measure_locks(None, [1])["measured"] == []
    assert written == [] and d.pending_split() is None and not d.regions_stale
