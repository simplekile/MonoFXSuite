"""v0.4 P8, a lock's side (`.l` / `.r` / `.x`): the stored override (`Lock.side`), the rig's use of it (Auto = the rule,
`rig.auto_side`; a published chain keeps its side until Rename bones), and the controller's Side row and write with a
fake adapter. The Qt row is built after the user's pick of the mockups."""
from __future__ import annotations

import json

import pytest

from tools.fx.grooming import config, model, rig, side
from tools.fx.grooming import controller as ctl
from test_grooming_controller import FakeAdapter
from test_grooming_motion import _controller


# ---- the model ----

def _data_with_side(value):
    data = model.GroomData(locks=[model.Lock(id=1, name="hair_bang_05", group="")])
    data.locks[0].side = value
    return data


def test_auto_is_not_written_and_a_set_side_round_trips() -> None:
    raw = json.loads(_data_with_side(None).to_json())
    assert "side" not in raw["locks"][0]               # a groom never given a side: its JSON as before
    for s in config.RIG_SIDES_NAMES:
        text = _data_with_side(s).to_json()
        assert json.loads(text)["locks"][0]["side"] == s
        assert model.GroomData.from_json(text).locks[0].side == s
    assert model.GroomData.from_json(_data_with_side(None).to_json()).locks[0].side is None


def test_a_side_this_build_does_not_know_is_refused() -> None:
    raw = json.loads(_data_with_side("l").to_json())
    raw["locks"][0]["side"] = "left"
    with pytest.raises(model.NewerRecord):
        model.GroomData.from_json(json.dumps(raw))


# ---- the rig ----

def _guide(x0: float, x1: float) -> list:
    return [(x0, 1.7, 0.06), ((x0 + x1) / 2, 1.6, 0.08), (x1, 1.5, 0.09)]


def _lock(lid: int, x0: float, x1: float, s=None) -> rig.LockGuide:
    g = _guide(x0, x1)
    return rig.LockGuide(lock_id=lid, name=f"hair_bang_{lid:02d}", group="g", group_name="hair_bang", guide=g,
                         depth=[(0.0, 0.0, 1.0)] * len(g), outward=(0.0, 0.0, 1.0), side=s, slot=-1)


def test_auto_side_follows_the_rule_and_the_override_wins() -> None:
    assert rig.auto_side(_guide(0.03, 0.05), 0.0, 100.0) == "l"
    assert rig.auto_side(_guide(-0.03, -0.05), 0.0, 100.0) == "r"
    rec, _ = rig.next_record(None, [_lock(1, 0.03, 0.05), _lock(2, 0.03, 0.05, "x"), _lock(3, -0.03, -0.05, "l")],
                             version="v001", unit_cm=100.0, centre_x=0.0, root=(0.0, 1.6, 0.0))
    assert [rec.entry(i).side for i in (1, 2, 3)] == ["l", "x", "l"]


def test_a_published_chain_keeps_its_side_until_rename_bones() -> None:
    kw = dict(unit_cm=100.0, centre_x=0.0, root=(0.0, 1.6, 0.0))
    rec, _ = rig.next_record(None, [_lock(1, 0.03, 0.05)], version="v001", **kw)
    assert rec.entry(1).side == "l"
    turned = _lock(1, 0.03, 0.05, "x")
    rec2, _ = rig.next_record(rec, [turned], version="v002", **kw)
    assert rec2.entry(1).side == "l"                    # frozen with the names
    pending = rig.rename_bones(rec2, [], turned, centre_x=0.0, unit_cm=100.0)
    assert [(p.lock_id, p.side) for p in pending] == [(1, "x")]
    rec3, _ = rig.next_record(rec2, [turned], version="v003", pending=pending, **kw)
    assert rec3.entry(1).side == "x" and rec3.entry(1).name == "hair_bang_01"


# ---- the note under the row ----

def test_side_note_keeps_the_published_side_apart_from_the_pending_one() -> None:
    """W8 L1: after Rename bones v001 still has .l; .r only comes with the next publish."""
    rec = _record(1, "l")
    lk = model.Lock(id=1, name="hair_bang_01", group="", side="r")
    pend = [model.RigPending(1, "hair_bang_01", "r")]
    text, warn = side.side_note([lk], {1: "l"}, rec, pend)
    assert (text, warn) == ("Bones end in .l at v001; .r from the next publish (Rename bones).", False)
    # undone: the pending list is empty again
    assert side.side_note([lk], {1: "l"}, rec, [])[0].startswith("Bones stay .l, frozen at v001. Rename bones gives")
    # the Side changed again while the rename waits
    lk.side = "x"
    text, warn = side.side_note([lk], {1: "l"}, rec, pend)
    assert warn and text.startswith("Bones end in .l at v001; .r from the next publish (Rename bones). Rename bones "
                                    "again gives them .x")


def test_side_note_dates_a_side_from_the_publish_that_renamed_it() -> None:
    rec = _record(1, "l")
    entry = rec.entry(1)
    entry.side, rec.version = "r", "v004"
    entry.renames.append(["hair_bang_01.l", "hair_bang_01.r", "v003"])
    lk = model.Lock(id=1, name="hair_bang_01", group="", side="r")
    assert side.side_note([lk], {}, rec, []) == ("Bones end in .r, frozen at v003.", False)


def _record(lid: int, s: str, version: str = "v001") -> model.RigRecord:
    rec, _ = rig.next_record(None, [_lock(lid, 0.03 if s == "l" else -0.03, 0.05 if s == "l" else -0.05)],
                             version=version, unit_cm=100.0, centre_x=0.0, root=(0.0, 1.6, 0.0))
    return rec


def test_side_note_says_what_the_bones_end_in() -> None:
    lk = model.Lock(id=1, name="hair_bang_01", group="")
    assert side.side_note([lk], {1: "r"}, None, []) == ("Bones end in .r: by where the lock lies.", False)
    lk.side = "x"
    assert side.side_note([lk], {1: "r"}, None, []) == ("Bones end in .x (Auto would give .r).", False)
    rec = _record(1, "r")
    text, warn = side.side_note([lk], {1: "r"}, rec, [])
    assert warn and text.startswith("Bones stay .r, frozen at v001. Rename bones gives them .x")
    pend = [model.RigPending(1, "hair_bang_01", "x")]
    assert side.side_note([lk], {1: "r"}, rec, pend) == (
        "Bones end in .r at v001; .x from the next publish (Rename bones).", False)
    lk.side = None
    assert side.side_note([lk], {1: "r"}, rec, []) == ("Bones end in .r, frozen at v001.", False)


def test_several_locks_count_the_frozen_ones() -> None:
    a, b = model.Lock(id=1, name="a", group="", side="x"), model.Lock(id=2, name="b", group="")
    rec = _record(1, "r")
    text, warn = side.side_note([a, b], {1: "r", 2: "l"}, rec, [])
    assert warn and text.startswith("1 of 2 locks keep their frozen side")
    a.side = None
    assert side.side_note([a, b], {1: "r", 2: "l"}, rec, []) == (
        "1 of 2 locks have bones published: their side is frozen.", False)
    assert side.side_note([b], {}, None, []) == ("Bones take the side the rule gives at the publish.", False)


# ---- the controller ----

def test_values_and_words() -> None:
    assert side.SIDE_CHOICES == ((0.0, "Auto"), (1.0, "Left"), (2.0, "Right"), (3.0, "Centre"))
    assert ctl.SETTING_CHOICES[side.SIDE_KEY] == side.SIDE_CHOICES
    assert side.side_of_value(0.0) is None and side.side_of_value(3.0) == "x" and side.side_of_value(9) is None
    assert side.side_value(None) == 0.0 and side.side_value("r") == 2.0


def test_the_row_shows_for_locks_only_with_auto_named() -> None:
    adapter, c = _controller()
    adapter.rig_auto_sides = lambda node: {1: "r", 2: "r", 3: "l"}
    c.select(ctl.SEL_DEFAULTS)
    assert "side_row" not in c.properties()
    c.select_locks([1, 2])
    props = c.properties()
    row = props["side_row"]
    assert row["value"] == 0.0 and not row["mixed"] and row["mark"] == "" and not row["resettable"]
    assert row["choices"][0] == (0.0, "Auto (Right)") and row["label"] == "Side"
    c.select_locks([1, 3])
    assert c.properties()["side_row"]["choices"][0] == (0.0, "Auto")     # two Auto sides: no word


def test_set_side_is_one_undo_step_on_every_selected_lock() -> None:
    adapter, c = _controller()
    c.select_locks([1, 3])
    assert c.set_side(3.0)
    assert adapter.writes == ["MONO Grooming: Side Centre on 2 locks"]
    data = adapter.read_data(None)
    assert [lk.side for lk in data.locks] == ["x", None, "x", None]
    assert c.view.messages[-1] == "Side = Centre on 2 locks"
    assert not c.set_side(3.0) and len(adapter.writes) == 1          # nothing changes: no step
    c.select_locks([1, 2])
    row = c.properties()["side_row"]
    assert row["mixed"] and row["mark"] == "some" and row["set_on"] == (1, 2)
    assert c.set_side(0.0)
    assert [lk.side for lk in adapter.read_data(None).locks] == [None, None, "x", None]


def test_a_frozen_lock_is_told_its_bones_wait_for_rename() -> None:
    adapter, c = _controller()
    data = adapter.read_data(None)
    lid = data.locks[0].id
    data.rig = _record(lid, "r")
    adapter.write_data(None, data, "setup")
    adapter.writes.clear()
    c.select_locks([lid])
    assert c.set_side(1.0)
    assert c.view.messages[-1].endswith("bones published already keep theirs until Rename bones")
    note = c.properties()["side_note"]
    assert note[1] and ".r, frozen at v001" in note[0]


# ---- the row offscreen (mockup A, the user's pick 2026-12-14) ----

@pytest.fixture(scope="module")
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    from tools.fx.grooming import ui as ui_mod
    monkeypatch.setattr(ui_mod, "PREFS_PATH", str(tmp_path / "grooming_prefs.json"))
    return ui_mod


def _panel(app, width: int, frozen: bool):
    from tools.fx.grooming.ui import GroomingUI
    adapter, _c = _controller()
    adapter.rig_auto_sides = lambda node: {lk.id: "r" for lk in adapter.read_data(None).locks}
    data = adapter.read_data(None)
    lid = data.locks[0].id
    if frozen:
        data.rig = _record(lid, "r")
        adapter.write_data(None, data, "setup")
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(width, 900)
    ui.show()
    c.select_locks([lid])
    return ui, c


@pytest.mark.parametrize("width", [400, 1100])
def test_the_side_row_sits_under_motion_with_its_line(app, prefs, width) -> None:
    from PySide6.QtWidgets import QLabel, QWidget
    from tools.fx.grooming.ui import WARN, _SettingRow
    ui, c = _panel(app, width, frozen=True)
    for _ in range(6):
        app.processEvents()
    rows = {r.key: r for r in ui.findChildren(_SettingRow)}
    assert side.SIDE_KEY in rows
    motion_y = rows["motion"].mapTo(ui, rows["motion"].rect().topLeft()).y()
    side_row = rows[side.SIDE_KEY]
    assert side_row.mapTo(ui, side_row.rect().topLeft()).y() > motion_y
    text = ui.findChild(QWidget, "SideNote").findChild(QLabel, "SideNoteText")
    assert text.text() == "Bones end in .r, frozen at v001." and WARN.lower() not in text.styleSheet().lower()
    c.set_side(3.0)                                           # Centre on a chain frozen as .r: amber
    for _ in range(6):
        app.processEvents()
    note = [n for n in ui.findChildren(QWidget, "SideNote") if n.isVisible()][-1]   # the panel rebuilt it
    text = note.findChild(QLabel, "SideNoteText")
    assert text.text().startswith("Bones stay .r, frozen at v001. Rename bones gives them .x")
    assert WARN.lower() in text.styleSheet().lower()
    assert any(lb.accessibleName() == "Warning" for lb in note.findChildren(QLabel))
    assert note.geometry().right() <= note.parentWidget().width()
    ui.close()
