"""v0.4 acceptance item 15 (plan section 7): a groom with no hair mesh. Detect without a mesh changes nothing and
says so (adapter and panel), the HDA takes one input, and accept_v04's judging of the item. The network half runs in
hython (`tests/houdini/grooming/accept_v04_i15.py`, sandbox t144_i15)."""
from __future__ import annotations

import importlib.util
import os

import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config
from tools.fx.grooming.logic import DetectReport

from tests.test_grooming_controller import env  # noqa: F401  (the controller's fixture)

HERE = os.path.dirname(os.path.abspath(__file__))


class _Node:
    def __init__(self, *inputs):
        self._inputs = inputs

    def inputs(self):
        return self._inputs


def test_detect_without_a_mesh_reads_and_writes_nothing(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("read or wrote the node")
    for name in ("_pieces", "read_data", "write_data"):
        monkeypatch.setattr(ga, name, boom)
    said = []
    monkeypatch.setattr(ga, "_status", lambda text, error=False: said.append(text))
    for node in (_Node("scalp"), _Node("scalp", None), _Node("scalp", None, None, None)):
        rep = ga.detect(node)
        assert rep.no_mesh and rep.counts == {"ok": 0, "unsure": 0, "new": 0, "orphaned": 0}
    assert said == [config.DETECT_NO_MESH] * 3
    assert ga.hair_mesh_wired(_Node("scalp", "mesh")) and not ga.hair_mesh_wired(_Node())


def test_panel_says_detect_needs_a_mesh(env):  # noqa: F811
    adapter, view, c = env
    adapter.report = DetectReport(no_mesh=True)
    before = len(adapter.writes)
    c.detect()
    assert view.messages[-1] == (config.DETECT_NO_MESH, False)
    assert adapter.writes[before:] == ["detect"]      # the fake logs the call; no split, no other write


def test_the_hda_takes_the_scalp_alone():
    src = open(os.path.join(HERE, "..", "tools", "fx", "grooming", "build_hda.py"), encoding="utf-8").read()
    assert "min_num_inputs=1," in src and "min_num_inputs=2" not in src
    assert src.count('_no_capture(sub, "') == 2      # both capture cleanups guarded (no "no match" warning)
    assert 'sub, "publish_clean", hair,' in src and '"attribdelete", "publish_clean"' not in src  # Publish's too


@pytest.fixture(scope="module")
def av():
    spec = importlib.util.spec_from_file_location(
        "accept_v04_i15_judge", os.path.join(HERE, "houdini", "grooming", "accept_v04.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _runs():
    outs = {"0": {"points": 3}, "1": {"points": 9, "sha1": "a"}, "2": {"points": 9, "sha1": "b"},
            "3": {"points": 3 * 194, "sha1": "c"}}
    locks = [{"id": i, "name": f"drawn_0{i}", "source": "drawn"} for i in (1, 2, 3)]
    rig = {str(i): {"slot": i - 1, "bones": {}, "side": "x"} for i in (1, 2, 3)}
    skel = {"points": 29, "names_all": ["a"]}
    clean = {"errors": [], "warnings": []}
    build = {"empty": {"outputs": {}, **clean},
             "detect_empty": {"no_mesh": True, "locks": [], "status": [config.DETECT_NO_MESH]},
             "drawn": {"locks": locks, "outputs": outs, "rig": rig, "skeleton": skel, **clean},
             "detect_drawn": {"no_mesh": True, "locks": locks, "outputs_same": True,
                              "status": [config.DETECT_NO_MESH]}}
    opened = [{"opened": {"outputs": outs, "rig": rig, "skeleton": skel, **clean}} for _ in range(2)]
    wire = {"opened": opened[0]["opened"], "wired": {"no_mesh": False, "mesh_locks": 61, "drawn_kept": True,
                                                     "drawn_rig_kept": {"1": True, "2": True, "3": True},
                                                     "skeleton_names_kept": [], **clean}}
    return build, opened, wire


def _judge(av, build, opened, wire):
    return {r[0]: r[1] for r in av.judge_i15(build, opened, wire, config.DETECT_NO_MESH, 194)}


def test_judge_passes_a_clean_run(av):
    got = _judge(av, *_runs())
    assert got == {k: True for k in ("i15_cooks_clean", "i15_detect_without_mesh", "i15_outputs_hold_drawn",
                                     "i15_same_after_reopen", "i15_mesh_later_keeps_drawn")}


@pytest.mark.parametrize("break_it,item", [
    (lambda b, o, w: b["drawn"].update(warnings=["x: no match"]), "i15_cooks_clean"),
    (lambda b, o, w: b.update(raised="Traceback"), "i15_cooks_clean"),
    (lambda b, o, w: b["detect_empty"].update(no_mesh=False), "i15_detect_without_mesh"),
    (lambda b, o, w: b["detect_drawn"].update(outputs_same=False), "i15_detect_without_mesh"),
    (lambda b, o, w: b["drawn"]["outputs"]["3"].update(points=500), "i15_outputs_hold_drawn"),
    (lambda b, o, w: o[1]["opened"].update(outputs={**o[1]["opened"]["outputs"], "1": {"sha1": "z"}}),
     "i15_same_after_reopen"),
    (lambda b, o, w: w["wired"]["drawn_rig_kept"].update({"2": False}), "i15_mesh_later_keeps_drawn"),
    (lambda b, o, w: w["wired"].update(skeleton_names_kept=["hair_drawn_01_01.x"]), "i15_mesh_later_keeps_drawn"),
])
def test_judge_fails_each_break(av, break_it, item):
    b, o, w = _runs()
    break_it(b, o, w)
    got = _judge(av, b, o, w)
    assert got[item] is False and sum(not v for v in got.values()) >= 1


def test_item_15_publish_waits_for_w4(av):
    assert av.NOT_HERE["i15_publish"][0] == "W4"
