"""Strand root / Strand tip: a lock's own strand width in mm, inherited All locks > group > lock; set nowhere, the root is
the node's Strand width and the tip a point, as before. The widths themselves (viewport, publish, shot cache) are checked
on a scene by tests/houdini/grooming/accept_strand_width.py."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_grooming_controller import _setting, env  # noqa: F401,E402

from apps.houdini import grooming_adapter as ga  # noqa: E402
from tools.fx.grooming import config, model  # noqa: E402
from tools.fx.grooming.controller import NODE_STRAND_NAME, SETTING_SECTIONS, setting_text  # noqa: E402

BUILD = (Path(__file__).parent.parent / "tools/fx/grooming/build_hda.py").read_text(encoding="utf-8")


def _data():
    return model.GroomData(groups=[model.Group(id="g", name="G")],
                           locks=[model.Lock(id=1, name="a", group="g"), model.Lock(id=2, name="b", group="g")])


def test_set_nowhere_a_lock_follows_the_node():
    out = ga.lock_display_attribs(_data(), [1, -1])
    assert out["strand_root"] == [config.STRAND_ROOT_NODE] * 2 and out["strand_tip"] == [0.0, 0.0]


def test_inherited_all_locks_group_lock():
    d = _data()
    d.defaults["strand_root"] = 0.2
    d.group("g").overrides["strand_tip"] = 0.05
    d.lock(1).overrides["strand_root"] = 0.3
    out = ga.lock_display_attribs(model.GroomData.from_json(d.to_json()), [1, 2])
    assert out["strand_root"] == [0.3, 0.2] and out["strand_tip"] == [0.05, 0.05]


def test_a_stored_width_stays_in_its_range():
    d = _data()
    d.lock(1).overrides.update(strand_root=-1.0, strand_tip=99.0)
    s = model.GroomData.from_json(d.to_json()).resolve(1)
    assert s["strand_root"] == 0.0 and s["strand_tip"] == 5.0


def test_the_network_changes_only_a_lock_that_sets_one():
    i = BUILD.index('strand_on = _node(')
    gate = BUILD[i:i + 420]
    assert '"strand_root", 0) >= 0' in gate and '"strand_tip", 0) > 0' in gate
    assert 'VEX_HAIR_OUT, PRIM, [strand_on]' in BUILD


def test_beside_density():
    assert SETTING_SECTIONS["shape"][:3] == ("density", "strand_root", "strand_tip")
    assert setting_text("strand_root", -1.0) == "the node's" and setting_text("strand_root", 0.2) == "0.2"


def test_the_panel_shows_the_nodes_width_until_one_is_set(env):  # noqa: F811
    adapter, view, c = env
    adapter.strand_width_mm = lambda node: adapter.node_mm
    adapter.node_mm = 0.08
    c.select_locks([1, 2])
    row = _setting(view, "strand_root")
    assert row["value"] == 0.08 and row["source_name"] == NODE_STRAND_NAME and row["unit"] == "mm"
    assert not row["mixed"] and not row["resettable"]
    adapter.node_mm = 0.12                          # the node's own parm, or an undo of it
    c.poll()
    assert _setting(view, "strand_root")["value"] == 0.12
    c.set_value("strand_root", 0.3)
    assert adapter.read_data(None).lock(1).overrides["strand_root"] == 0.3
    c.reset_value("strand_root")
    assert "strand_root" not in adapter.read_data(None).lock(1).overrides
    assert _setting(view, "strand_root")["value"] == 0.12


def test_every_name_fits_the_label_column_in_bold():
    """A value set on the level is bold: "Strand root mm" lost its last letter in a docked panel (400 px)."""
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtGui import QFontDatabase, QFontMetrics

    from tools.fx.grooming import ui as U
    from tools.fx.grooming.controller import SETTING_LABELS, SETTING_UNITS
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    if not QFontDatabase.families():
        pytest.skip("no fonts")
    for scale in (1.0, 1.5):
        z = U.Sz(scale)
        bold, small = z.font("body"), z.font("body")
        bold.setBold(True)
        small.setPixelSize(z.px(13))
        for key, label in SETTING_LABELS.items():
            unit = SETTING_UNITS.get(key, "")
            need = QFontMetrics(bold).horizontalAdvance(label + (" " if unit else ""))
            need += QFontMetrics(small).horizontalAdvance(unit)
            assert need <= U.label_width(z, True), (label, scale)
