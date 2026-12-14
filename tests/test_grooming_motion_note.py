"""The line under the Motion row (the user's pick B of t210's mockups, 2026-12-14): `modelled.note`, the controller's
`motion_note` from the last shot cook (`shot_status`' "modelled"), and the row offscreen (amber with a warning sign when
input 2 has no card for a Modelled-mesh lock)."""
from __future__ import annotations

import pytest

from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl
from tools.fx.grooming import modelled, motion, shot
from test_grooming_controller import FakeAdapter

NAMES = {1: "hair_back_01", 2: "hair_back_02", 21: "hair_bang_04"}
KINDS = {1: ("hair_back_01", shot.KIND_BACK), 2: ("hair_back_02", shot.KIND_BACK), 21: ("hair_bang_04", shot.KIND_BANG)}
MOD = motion.motion_value(config.MOTION_MODELLED_MESH)


def test_zone_words_say_the_kind_and_its_zone() -> None:
    assert modelled.zone_words(shot.KIND_BACK) == "back zone 10 % / 10 %"
    assert modelled.zone_words(shot.KIND_BANG) == "bang zone 3 / 9 cm"


def test_a_lock_that_follows_names_its_card_and_zone() -> None:
    text, warn = modelled.note([1], {1: (modelled.FOLLOWS, "Geo_HairBack")}, NAMES, KINDS)
    assert text == "Follows its card in input 2 (Geo_HairBack); roots on the scalp, back zone 10 % / 10 %"
    assert not warn


def test_no_card_is_amber_and_says_where_the_lock_stays() -> None:
    text, warn = modelled.note([21], {21: (modelled.NO_CARD, "card mesh Geo_HairBang is not in input 2")}, NAMES,
                               KINDS)
    assert text == "Input 2 has no card for hair_bang_04: it stays at rest on the skin" and warn
    text, warn = modelled.note([1], {1: (modelled.COUNT, "card mesh Geo_HairBack has 5 points in input 2, 6 at rest")},
                               NAMES, KINDS)
    assert warn and text.startswith("hair_back_01: card mesh Geo_HairBack has 5 points") and "at rest on the skin" in text


def test_several_locks_count_and_name_the_ones_without_a_card() -> None:
    st = {1: (modelled.FOLLOWS, "Geo_HairBack"), 2: (modelled.NO_CARD, "card mesh Geo_HairBack is not in input 2")}
    text, warn = modelled.note([1, 2], st, NAMES, KINDS)
    assert warn and text == "Input 2 has no card for 1 of 2 (hair_back_02): it stays at rest on the skin"
    every = {1: st[2], 2: st[2]}
    assert modelled.note([1, 2], every, NAMES, KINDS)[0] == (
        "Input 2 has no card for these 2 locks: they stay at rest on the skin")
    mixed = {1: (modelled.COUNT, "card mesh Geo_HairBack has 5 points in input 2, 6 at rest"), 2: st[2]}
    assert modelled.note([1, 2], mixed, NAMES, KINDS)[0] == (
        "Input 2 has no matching card for these 2 locks: they stay at rest on the skin (node info says why)")
    st[2] = (modelled.FOLLOWS, "Geo_HairBack")
    text, warn = modelled.note([1, 2, 21], {**st, 21: (modelled.FOLLOWS, "Geo_HairBang")}, NAMES, KINDS)
    assert not warn and text == "3 locks follow their cards in input 2; roots on the scalp, root zone by lock kind"


def test_without_a_shot_the_line_says_what_will_happen() -> None:
    assert modelled.note([1], {}, NAMES, KINDS, "none") == (
        "Follows its card once the shot's rig mesh and cards are in input 2", False)
    assert modelled.note([1], {}, NAMES, KINDS, "cards")[0].startswith("Input 2 holds no rig mesh")
    assert "no shot read yet" in modelled.note([1], {}, NAMES, KINDS, "rig")[0]


class _Node:
    def __init__(self) -> None:
        self._ins = (None, None, object(), None, None)

    def path(self) -> str:
        return "/obj/char_Helen/mono_grooming1"

    def inputs(self):
        return self._ins


class _Adapter(FakeAdapter):
    def __init__(self, status: dict) -> None:
        super().__init__()
        self.status = status
        self.node = _Node()

    def shot_status(self, node) -> dict:
        return {"rig": True, "line": "", "info": [], "modelled": self.status}


class _View:
    def set_message(self, *a, **k) -> None:
        pass

    def __getattr__(self, name):
        return lambda *a, **k: None


def _controller(status: dict):
    adapter = _Adapter(status)
    c = ctl.GroomController(adapter, _View())
    c.set_node(adapter.node)
    return adapter, c


def test_the_controller_reads_the_last_shot_cook() -> None:
    adapter, c = _controller({3: (modelled.NO_CARD, "card mesh Geo_HairBack is not in input 2")})
    c.select_locks([3])
    assert c.properties()["motion_note"] is None            # Rig mesh: no line
    assert c.set_motion(MOD)
    text, warn = c.properties()["motion_note"]
    assert warn and text == "Input 2 has no card for back_01: it stays at rest on the skin"
    adapter.status[3] = (modelled.FOLLOWS, "Geo_HairBack")
    text, warn = c.properties()["motion_note"]
    assert not warn and text == "Follows its card in input 2 (Geo_HairBack); roots on the scalp, back zone 10 % / 10 %"
    c.select_locks([3, 4])                                  # one of two on Modelled mesh
    text, _w = c.properties()["motion_note"]
    assert text.startswith("Modelled mesh on 1 of 2: follows its card")


@pytest.fixture(scope="module")
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    from tools.fx.grooming import ui as ui_mod
    monkeypatch.setattr(ui_mod, "PREFS_PATH", str(tmp_path / "grooming_prefs.json"))
    return ui_mod


@pytest.mark.parametrize("width", [400, 1100])
def test_the_line_sits_under_the_motion_row(app, prefs, width) -> None:
    from PySide6.QtWidgets import QLabel, QWidget
    from tools.fx.grooming.ui import WARN, GroomingUI, _SettingRow
    adapter = _Adapter({3: (modelled.NO_CARD, "card mesh Geo_HairBack is not in input 2")})
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(width, 820)
    ui.show()
    c.select_locks([3])
    c.set_motion(MOD)
    for _ in range(6):
        app.processEvents()
    row = [r for r in ui.findChildren(_SettingRow) if r.key == motion.MOTION_KEY][0]
    notes = ui.findChildren(QWidget, "MotionNote")
    assert len(notes) == 1
    note = notes[0]
    text = note.findChild(QLabel, "MotionNoteText")
    assert text.text() == "Input 2 has no card for back_01: it stays at rest on the skin"
    assert WARN.lower() in text.styleSheet().lower()
    assert any(lb.accessibleName() == "Warning" for lb in note.findChildren(QLabel))
    # under the row, never wider than it (the line wraps): offscreen fonts may make the whole column wider than the
    # window, so the row's own edge is the measure
    g_row = row.mapTo(ui, row.rect().bottomLeft())
    g_note = note.mapTo(ui, note.rect().topLeft())
    assert g_note.y() >= g_row.y()
    assert note.geometry().right() <= note.parentWidget().width()   # inside its column
    assert text.mapTo(ui, text.rect().topLeft()).x() > row.mapTo(ui, row.rect().topLeft()).x()   # under the field
    ui.close()
