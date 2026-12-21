"""v0.4 W6, a lock's Motion (Rig mesh / Houdini sim): the controller's row spec and write with a fake adapter, and the
Settings tab's menu row offscreen. The hook itself (output 4, input 4) is `test_grooming_sim_hook.py` and accept i12."""
from __future__ import annotations

import pytest

from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl
from tools.fx.grooming import motion
from test_grooming_controller import FakeAdapter


class _Node:
    def __init__(self, wired: bool) -> None:
        self._ins = (None, None, None, None, object() if wired else None)

    def path(self) -> str:
        return "/obj/char_Helen/mono_grooming1"

    def inputs(self):
        return self._ins


class _View:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def set_message(self, text, error=False, warn=False) -> None:
        self.messages.append(text)

    def __getattr__(self, name):          # every other view call is a no-op here
        return lambda *a, **k: None


SIM = motion.motion_value(config.MOTION_HOUDINI_SIM)


def _controller(wired: bool = False):
    adapter = FakeAdapter()
    adapter.node = _Node(wired)
    c = ctl.GroomController(adapter, _View())
    c.set_node(adapter.node)
    return adapter, c


def test_values_and_words_follow_the_model() -> None:
    assert motion.MOTION_CHOICES == ((0.0, "Rig mesh"), (1.0, "Modelled mesh"), (2.0, "Houdini sim"))
    assert ctl.SETTING_CHOICES[motion.MOTION_KEY] == motion.MOTION_CHOICES
    assert motion.motion_of(motion.motion_value(config.MOTION_HOUDINI_SIM)) == config.MOTION_HOUDINI_SIM
    assert motion.motion_of(0.0) == config.MOTION_RIG_MESH
    assert motion.motion_of(7.0) == config.MOTION_RIG_MESH and motion.motion_value("bogus") == 0.0
    assert ctl.setting_text(motion.MOTION_KEY, 2.0) == "Houdini sim"


def test_only_a_lock_selection_shows_the_row() -> None:
    adapter, c = _controller()
    c.select(ctl.SEL_DEFAULTS)
    assert "motion_row" not in c.properties()
    c.select_locks([1])
    row = c.properties()["motion_row"]
    assert row["value"] == 0.0 and not row["mixed"] and not row["resettable"] and row["mark"] == ""
    assert row["choices"] == motion.MOTION_CHOICES and row["label"] == "Motion"


def test_set_motion_is_one_undo_step_on_every_selected_lock() -> None:
    adapter, c = _controller()
    c.select_locks([1, 3])
    assert c.set_motion(SIM)
    assert adapter.writes == ["MONO Grooming: Motion Houdini sim on 2 locks"]
    data = adapter.read_data(None)
    assert [lk.motion for lk in data.locks] == [config.MOTION_HOUDINI_SIM, config.MOTION_RIG_MESH,
                                                config.MOTION_HOUDINI_SIM, config.MOTION_RIG_MESH]
    assert "wire the simmed guides into input 4" in c.view.messages[-1]
    assert not c.set_motion(SIM)                 # nothing changes: no step
    assert len(adapter.writes) == 1
    props = c.properties()
    assert props["motion_row"]["mark"] == "own" and props["motion_row"]["resettable"]
    assert ("Motion", "Houdini sim, input 4 not wired: follows the rig mesh") in props["details"]


def test_several_locks_with_both_values_read_mixed() -> None:
    adapter, c = _controller(wired=True)
    c.select_locks([1])
    c.set_motion(SIM)
    c.select_locks([1, 2])
    row = c.properties()["motion_row"]
    assert row["mixed"] and row["mark"] == "some" and row["set_on"] == (1, 2)
    assert ("Motion", "Houdini sim on 1 of 2, input 4 wired") in c.properties()["details"]
    c.set_motion(0.0)
    assert all(lk.motion == config.MOTION_RIG_MESH for lk in adapter.read_data(None).locks)


@pytest.fixture(scope="module")
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    from tools.fx.grooming import ui as ui_mod
    monkeypatch.setattr(ui_mod, "PREFS_PATH", str(tmp_path / "grooming_prefs.json"))
    return ui_mod


def test_the_settings_tab_has_the_motion_menu(app, prefs) -> None:
    from tools.fx.grooming.ui import GroomingUI, _SettingRow
    adapter = FakeAdapter()
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(1100, 820)
    ui.show()
    c.select_locks([1])
    for _ in range(4):
        app.processEvents()
    rows = [r for r in ui.findChildren(_SettingRow) if r.key == motion.MOTION_KEY]
    assert len(rows) == 1 and rows[0].combo is not None
    combo = rows[0].combo
    assert [combo.itemText(i) for i in range(combo.count())] == ["Rig mesh", "Modelled mesh", "Houdini sim"]
    combo.setCurrentIndex(2)
    for _ in range(4):
        app.processEvents()
    assert adapter.read_data(None).lock(1).motion == config.MOTION_HOUDINI_SIM
    assert adapter.writes[-1] == "MONO Grooming: Motion Houdini sim on fringe_01"
    ui.close()


def test_modelled_mesh_is_a_value_of_its_own() -> None:
    adapter, c = _controller()
    c.select_locks([1, 2])
    mod = motion.motion_value(config.MOTION_MODELLED_MESH)
    assert mod == 1.0 and motion.motion_of(mod) == config.MOTION_MODELLED_MESH
    assert c.set_motion(mod)
    assert adapter.writes == ["MONO Grooming: Motion Modelled mesh on 2 locks"]
    assert "its animated card goes into input 2" in c.view.messages[-1]
    data = adapter.read_data(None)
    assert [lk.motion for lk in data.locks][:2] == [config.MOTION_MODELLED_MESH] * 2
    row = c.properties()["motion_row"]
    assert row["value"] == mod and row["mark"] == "own" and row["resettable"]
    assert ("Motion", "Modelled mesh: follows its card in input 2, roots on the scalp") in c.properties()["details"]
    c.select_locks([1, 3])
    row = c.properties()["motion_row"]
    assert row["mixed"] and row["set_on"] == (1, 2)
    assert c.set_motion(0.0)                     # back to the default: one step
    assert len(adapter.writes) == 2
