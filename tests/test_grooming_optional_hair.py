"""MONO Grooming, the hair mesh input made optional (v0.3.x, t151, the user's report on the Goat: "it still needs
input 1"): the HDA takes one input, Detect locks is refused with nothing wired (it would call every mesh lock
missing), the panel greys Detect and says why in one line. The network itself is checked by hython in the sandbox
(t151: a new node on the scalp alone cooks, draws, splits, publishes; with the mesh wired the groom is the same)."""

from __future__ import annotations

import os

import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl

from test_grooming_controller import FakeAdapter, RecordingView

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Node:
    def __init__(self, *inputs):
        self._inputs = list(inputs)

    def inputs(self):
        return tuple(self._inputs)


# ---------------------------------------------------------------------------
# The HDA: one input needed, the hair mesh behind a switch
# ---------------------------------------------------------------------------
def _build_source() -> str:
    with open(os.path.join(ROOT, "tools", "fx", "grooming", "build_hda.py"), encoding="utf-8") as fh:
        return fh.read()


def test_the_hda_needs_only_the_scalp() -> None:
    src = _build_source()
    assert "min_num_inputs=1," in src
    assert "min_num_inputs=2" not in src


def test_the_hair_mesh_goes_through_a_switch_on_whether_it_is_wired() -> None:
    src = _build_source()
    assert '"switch", "hair_mesh_wired", [rest_hair, no_hair]' in src
    assert '"null", "IN_HAIR", [hair_pick]' in src
    # input 0 of the switch (the mesh as wired) while something is wired: a wired groom reads what it read before
    assert "HAIR_PICK_EXPR = 'if(strcmp(opinputpath(\"..\", 1), \"\"), 0, 1)'" in src


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------
def test_hair_wired_reads_input_index_1() -> None:
    assert ga.hair_wired(_Node("scalp", "hair")) is True
    assert ga.hair_wired(_Node("scalp")) is False
    assert ga.hair_wired(_Node("scalp", None, "anim")) is False
    assert ga.hair_wired(_Node()) is False
    assert "hair_wired" in ga.__all__


def test_detect_is_refused_before_anything_is_read(monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("read the mesh")
    monkeypatch.setattr(ga, "_pieces", boom)
    monkeypatch.setattr(ga, "read_data", boom)
    with pytest.raises(RuntimeError, match="No hair mesh wired"):
        ga.detect(_Node("scalp"))


def test_an_anim_hair_mesh_without_a_rest_one_says_so() -> None:
    assert ga.deform_problem(_Node("scalp", None, "anim")) == "Anim hair mesh: no rest hair mesh wired: no deform"
    assert ga.deform_problem(_Node("scalp")) == ""


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------
class _View(RecordingView):
    hair = None

    def set_hair_mesh(self, wired, why=""):
        self.hair = (wired, why)


def _env(wired):
    adapter = FakeAdapter()
    if wired is not None:
        adapter.hair_wired = lambda node, _w=wired: _w
    view = _View()
    return adapter, view, ctl.GroomController(adapter, view, adapter.node)


def test_without_a_hair_mesh_detect_writes_nothing_and_says_why() -> None:
    adapter, view, c = _env(False)
    assert view.hair == (False, config.NO_HAIR_MESH_TEXT)
    assert c.detect() is None
    assert adapter.writes == []
    assert view.messages[-1] == (config.NO_HAIR_MESH_TEXT, True)


def test_with_a_hair_mesh_detect_runs_as_before() -> None:
    adapter, view, c = _env(True)
    assert view.hair == (True, config.NO_HAIR_MESH_TEXT)
    c.detect()
    assert adapter.writes == ["detect"]


def test_an_adapter_without_the_question_counts_as_wired() -> None:
    adapter, view, c = _env(None)
    assert c.hair_wired() is True
    assert view.hair[0] is True


def test_the_line_is_plain_english_on_one_line() -> None:
    text = config.NO_HAIR_MESH_TEXT
    assert text.isascii() and "\n" not in text and "·" not in text


# ---------------------------------------------------------------------------
# View (offscreen)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    from tools.fx.grooming import ui as ui_mod
    monkeypatch.setattr(ui_mod, "PREFS_PATH", str(tmp_path / "grooming_prefs.json"))
    return ui_mod


def test_the_panel_greys_detect_and_shows_one_line(app, prefs) -> None:
    from tools.fx.grooming.ui import GroomingUI
    adapter = FakeAdapter()
    adapter.hair_wired = lambda node: False
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(900, 700)
    ui.show()
    app.processEvents()
    assert not ui._detect_btn.isEnabled()
    assert ui._no_hair_label.isVisible()
    assert ui._no_hair_label.text() == config.NO_HAIR_MESH_TEXT
    assert ui._detect_btn.toolTip() == config.NO_HAIR_MESH_TEXT
    adapter.hair_wired = lambda node: True
    c.refresh()
    app.processEvents()
    assert ui._detect_btn.isEnabled()
    assert not ui._no_hair_label.isVisible()
    assert ui._detect_btn.toolTip().startswith("Detect locks:")
    ui.close()
