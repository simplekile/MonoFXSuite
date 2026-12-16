"""t157 (the user: a pick of another lock stalls): a pick keeps the Properties page and changes its words, also between
locks whose Properties differ in rows: a Tilt fact, "Thin under floating mesh", the Side and Motion rows' words and
notes, own settings and their ramp, the marks' legend. Every ordered pair is held against the panel's own rebuild, on
every tab, at three widths. And a pick reads the groom once."""

from __future__ import annotations

import itertools

import pytest

from test_grooming_controller import app, prefs  # noqa: F401  (pytest fixtures)
from test_grooming_effects_panel import _panel
from test_grooming_p8_side import _record
from test_grooming_t200_props_in_place import _same_as_rebuilt, _settle

from tools.fx.grooming import config
from tools.fx.grooming import strand_width as sw
from tools.fx.grooming.logic import LockInfo

PICKS = ((1,), (2,), (3,), (4,), (5,), (1, 2), (3, 4))


def _infos(node):
    """Locks 1 and 2 have thin skin under their floating mesh (one measured cell more), the others not."""
    thin = {1: 1.19, 2: 0.426}
    return [LockInfo(i, f"l{i}", "g", (0, 0, 0), 10.0 + i, 1.5, 0.4, 0.2 * i, 1000 * i, 3.0, floating_cm2=thin.get(i, 0.0))
            for i in (1, 2, 3, 4, 5)]


def _differing(adapter) -> None:
    data = adapter.read_data(None)
    one, two, three, four = (data.lock(i) for i in (1, 2, 3, 4))
    one.tilt = [0.0, 0.2, 0.1, 0.0, 0.0]
    one.overrides = {"density": 90.0, "strand_ramp": sw.preset("Thick middle")["keys"]}
    two.motion, two.side = config.MOTION_HOUDINI_SIM, "r"
    three.motion = config.MOTION_MODELLED_MESH
    three.visible = False
    data.group("back").overrides = {"clump": 0.5}                  # the hollow mark, another legend
    four.side = "x"
    data.rig = _record(4, "r")                                     # frozen on another side: an amber note
    adapter.text = data.to_json()
    adapter.lock_infos = _infos
    adapter.rig_auto_sides = lambda node: {1: "l", 2: "r", 3: "x", 4: "r"}         # 5: no side known, "Auto" alone
    adapter.outside_oval = lambda node, ids, data=None: {1: 0.12, 3: 0.0}


def _open(app, width):
    adapter, ui, c = _panel(app, width)
    _differing(adapter)
    c.refresh()
    _settle(app)
    return adapter, ui, c


def _pick(app, c, ids) -> None:
    c.select_locks(list(ids))
    _settle(app)


@pytest.mark.parametrize("width", [400, 760, 1100])
def test_every_pair_of_locks_keeps_the_page_and_shows_what_a_rebuild_shows(app, prefs, width) -> None:  # noqa: F811
    adapter, ui, c = _open(app, width)
    try:
        _pick(app, c, (1,))
        names = {d[0] for d in ui._props["details"]}
        assert "Tilt" in names and any(m[0].startswith("Thin under") for m in ui._props["measured"])
        for tab in ("settings", "measured", "effects"):
            ui.set_props_tab(tab)
            _settle(app)
            for a, b in itertools.permutations(PICKS, 2):
                _pick(app, c, a)
                row = ui._setting_rows["width_mult"]
                _pick(app, c, b)
                # a drawn lock has a section of its own, several locks another Shading tab: built again, as before
                if 5 not in a + b and len(a) == len(b) == 1:
                    assert ui._in_place, (a, b, ui._in_place_miss)
                    assert ui._setting_rows["width_mult"] is row
                wide = ui._scroll.horizontalScrollBar().maximum()
                _same_as_rebuilt(app, ui)
                assert ui._scroll.horizontalScrollBar().maximum() == wide, (a, b)
    finally:
        ui.close()


def test_a_measured_value_that_gets_long_takes_its_row_as_a_rebuild_gives_it(app, prefs) -> None:  # noqa: F811
    """The same cells, one value now a sentence: it takes a whole row of the box, so the box is made again."""
    adapter, ui, c = _open(app, 1100)
    try:
        _pick(app, c, (3,))
        ui.set_props_tab("measured")
        ui.show_properties(ui._props)   # built on this tab (a tab click alone leaves the tabs 1 px off a rebuild's)
        _settle(app)
        for value in ("a value long enough to take a row of its own", "4.2 cm"):
            name = ui._props["measured"][0][0]
            ui.show_properties({**ui._props, "measured": [(name, value), *ui._props["measured"][1:]]})
            _settle(app)
            assert ui._in_place, ui._in_place_miss
            _same_as_rebuilt(app, ui)
    finally:
        ui.close()


def test_the_kept_side_and_motion_rows_write_to_the_lock_picked_now(app, prefs) -> None:  # noqa: F811
    adapter, ui, c = _open(app, 1100)
    try:
        _pick(app, c, (1,))
        side, motion = ui._props_parts["side_row"], ui._props_parts["motion_row"]
        assert side.combo.currentText() == "Auto (Left)"
        _pick(app, c, (3,))
        assert ui._props_parts["side_row"] is side and side.combo.currentText() == "Auto (Centre)"
        side.combo.setCurrentIndex(side.combo.findText("Left"))
        _settle(app)
        motion.combo.setCurrentIndex(motion.combo.findText("Houdini sim"))
        _settle(app)
        assert (c.data().lock(3).side, c.data().lock(3).motion) == ("l", config.MOTION_HOUDINI_SIM)
        assert c.data().lock(1).side is None and c.data().lock(1).motion == config.MOTION_RIG_MESH
        _same_as_rebuilt(app, ui)
    finally:
        ui.close()


def test_a_pick_reads_the_groom_once_and_the_skin_outside_once_a_lock(app, prefs) -> None:  # noqa: F811
    adapter, ui, c = _open(app, 1100)
    try:
        asked, reads, stamp = [], [], [1]
        adapter.outside_oval = lambda node, ids, data=None: asked.append((ids[0], data is not None)) or {ids[0]: 0.5}
        adapter.outside_stamp = lambda node: stamp[0]
        adapter.rig_bone_info = lambda node, lock_id, data=None: "4, frozen at v001" if data is not None else "no data"
        read = adapter.read_data
        adapter.read_data = lambda node: reads.append(1) or read(node)
        c.select_locks([1])
        assert len(reads) == 1 and ("Bones", "4, frozen at v001") in ui._props["details"]
        for lid in (2, 1, 2):
            c.select_locks([lid])
        assert asked == [(1, True), (2, True)]                     # coming back to a lock measures nothing
        stamp[0] = 2                                               # the groom or its split changed: measured again
        c.select_locks([1])
        assert asked[2:] == [(1, True)]
    finally:
        ui.close()
