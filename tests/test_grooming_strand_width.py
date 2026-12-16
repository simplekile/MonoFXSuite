"""Thickness (mm) and its ramp along the strand, each inherited All locks > group > lock; set nowhere, the node's Strand
width under Hair Generate's own taper, as before. The widths themselves (viewport, publish, shot cache) are checked
on a scene by tests/houdini/grooming/accept_strand_width.py."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_grooming_controller import _setting, env  # noqa: F401,E402

from apps.houdini import grooming_adapter as ga  # noqa: E402
from tools.fx.grooming import config, model, ramp_curve  # noqa: E402
from tools.fx.grooming import strand_width as sw  # noqa: E402
from tools.fx.grooming.controller import NODE_STRAND_NAME, SETTING_SECTIONS, setting_text  # noqa: E402
from tools.fx.grooming.strand import TAPER_SOURCE  # noqa: E402

BUILD = (Path(__file__).parent.parent / "tools/fx/grooming/build_hda.py").read_text(encoding="utf-8")


def _data():
    return model.GroomData(groups=[model.Group(id="g", name="G")],
                           locks=[model.Lock(id=1, name="a", group="g"), model.Lock(id=2, name="b", group="g")])


def test_set_nowhere_a_lock_follows_the_node():
    out = ga.lock_display_attribs(_data(), [1, -1])
    assert out["strand_thickness"] == [config.STRAND_NODE] * 2
    assert out["strand_ramp"] == [[], []] and out["strand_ramp_n"] == [0, 0]


def test_the_number_and_the_ramp_are_inherited_apart():
    d = _data()
    d.defaults["strand_thickness"] = 0.2
    d.group("g").overrides["strand_ramp"] = sw.preset("Even")
    d.lock(1).overrides["strand_thickness"] = 0.3
    d.lock(2).overrides["strand_ramp"] = sw.preset("Thick middle")
    d = model.GroomData.from_json(d.to_json())
    out = ga.lock_display_attribs(d, [1, 2])
    assert out["strand_thickness"] == [0.3, 0.2]
    assert out["strand_ramp"] == [[0.0, 1.0, 1.0, 1.0], sw.to_flat(sw.preset("Thick middle"))]
    assert out["strand_ramp_n"] == [2, len(sw.to_flat(sw.preset("Thick middle"))) // 2]
    assert d.source_of(1, "strand_ramp") == "group" and d.source_of(2, "strand_ramp") == "lock"
    assert all(isinstance(v, float) for v in d.resolve(2).values())      # `resolve` gives numbers only


def test_a_stored_value_stays_in_its_range_and_a_bad_ramp_is_dropped():
    d = _data()
    d.lock(1).overrides.update(strand_thickness=99.0, strand_ramp={"unit": "cm", "keys": [[0, 1], [9, 1]]})
    d.lock(2).overrides.update(strand_thickness=-1.0, strand_ramp="no")
    d = model.GroomData.from_json(d.to_json())
    assert d.lock(1).overrides == {"strand_thickness": 5.0} and d.lock(2).overrides == {"strand_thickness": 0.0}


def test_the_network_changes_only_a_lock_that_sets_one():
    i = BUILD.index("strand_on = _node(")
    gate = BUILD[i:i + 420]
    assert '"strand_thickness", 0) >= 0' in gate and '"strand_ramp_n", 0) > 0' in gate
    assert "VEX_HAIR_OUT, PRIM, [strand_on]" in BUILD
    assert {"strand_ramp", "strand_ramp_n"} <= ga._KEY_SKIP_ATTRIBS     # in a lock's key only when it has one


# ---- the presets ----
HAND = [float(x) for x in ("0.05 .0854 .0942 .0975 .0989 .0995 .0998 .0999 .1 .1 .1 .1 .0999 .0999 .0997 .0995 .0992 .0989"
                           " .0984 .0978 .0971 .0963 .0953 .0941 .0927 .091 .089 .0865 .0835 .0797 .075 .0694 .0623 .0533"
                           " .0422 .0271 .01").split()]
HAIRGEN_33 = [1.0] * 10 + [0.99996, 0.99954, 0.99838, 0.99635, 0.99326, 0.98896, 0.98307, 0.97578, 0.96669, 0.95553, 0.94195,
                           0.92492, 0.90486, 0.88041, 0.85023, 0.81215, 0.76201, 0.70048, 0.62267, 0.52315, 0.38785, 0.20971, 0.0]


def _at(ramp, u):
    return ramp_curve.python_curve(ramp["keys"])(u)


def test_thick_middle_is_the_hand_grooms_strand():
    r = sw.preset("Thick middle")
    assert max(abs(0.1 * _at(r, i / 36) - w) for i, w in enumerate(HAND)) < 0.0005
    assert len(r["keys"]) == 5 and {ramp_curve.basis_of(k) for k in r["keys"]} == {"bspline"}


def test_taper_to_a_point_is_hairgens():
    r = sw.preset(sw.TAPER_NAME)
    assert max(abs(_at(r, i / 32) - f) for i, f in enumerate(HAIRGEN_33)) < 0.015


def test_a_preset_is_known_by_its_keys():
    for name in sw.PRESETS:
        assert sw.clean(sw.preset(name)) == sw.preset(name) and sw.preset_of(sw.preset(name)) == name
    assert sw.preset_of(None) is None and sw.preset_of({"unit": "share", "keys": [[0, 1], [1, 0.4]]}) is None


# ---- schema 20's Strand root / Strand tip ----
def _old(defaults=None, group=None, lock=None, orphan=None):
    raw = json.loads(_data().to_json())
    raw["schema"] = 20
    raw["defaults"].update(defaults or {})
    raw["groups"][0]["overrides"] = dict(group or {})
    raw["locks"][0]["overrides"] = dict(lock or {})
    raw["orphans"] = [{"id": 9, "name": "x", "group": "g", "overrides": dict(orphan or {})}]
    return raw


OLD_CASES = [
    ({"strand_root": 0.05}, {}, {}),
    ({"strand_root": 0.05}, {"strand_tip": 0.02}, {}),
    ({"strand_root": 0.05}, {"strand_tip": 0.02}, {"strand_tip": 0.0}),
    ({"strand_root": 0.05}, {"strand_tip": 0.02}, {"strand_root": 0.2}),
    ({}, {"strand_tip": 0.2}, {"strand_tip": 0.01}),
    ({}, {}, {"strand_tip": 0.04}),
    ({}, {"strand_root": 0.03, "strand_tip": 0.12}, {}),
    ({}, {"strand_root": 0.0, "strand_tip": 0.08}, {"strand_root": 0.08}),
    ({}, {"strand_root": 0.0}, {"strand_tip": 0.05}),
    ({"strand_tip": 0.05}, {}, {"strand_root": 0.05}),
]


@pytest.mark.parametrize("defaults, group, lock", OLD_CASES)
@pytest.mark.parametrize("node_mm", [0.1, 0.06])
def test_an_old_file_keeps_every_strands_shape(defaults, group, lock, node_mm):
    raw = _old(defaults, group, lock)
    before = json.dumps(raw)
    d = model.GroomData.from_json(before, {"strand_mm": node_mm})
    assert d.schema == model.SCHEMA and "strand_root" not in d.to_json() and "strand_tip" not in d.to_json()
    for lid, levels in ((1, (defaults, group, lock)), (2, (defaults, group))):
        old = {"strand_root": node_mm, "strand_tip": 0.0}
        for lv in levels:
            old.update(lv)
        number, ramp = d.resolve(lid)["strand_thickness"], d.resolve_strand_ramp(lid)
        full = node_mm if number < 0 else number
        for i, f in enumerate(HAIRGEN_33):
            was = old["strand_tip"] + (old["strand_root"] - old["strand_tip"]) * f
            now = full * (f if ramp is None else _at(ramp, i / 32))
            assert abs(was - now) < 0.003, (lid, i, was, now)
    again = model.GroomData.from_json(d.to_json(), {"strand_mm": node_mm})
    assert again.to_json() == d.to_json()


def test_an_old_root_alone_is_thickness_and_no_ramp():
    d = model.GroomData.from_json(json.dumps(_old({"strand_root": 0.05}, orphan={"strand_tip": 0.05})))
    assert d.defaults["strand_thickness"] == 0.05 and "strand_ramp" not in d.defaults
    assert d.lock(1).overrides == {} and sw.preset_of(d.orphans[0].overrides["strand_ramp"]) == "Even"


def test_a_file_without_them_is_not_touched():
    raw = _old()
    assert sw.migrate(raw) is raw


# ---- the panel ----
def test_beside_density():
    assert SETTING_SECTIONS["shape"][:2] == ("density", "strand_thickness")
    assert setting_text("strand_thickness", -1.0) == "the node's" and setting_text("strand_thickness", 0.2) == "0.2"


def test_the_panel_shows_the_nodes_width_until_one_is_set(env):  # noqa: F811
    adapter, view, c = env
    adapter.strand_width_mm = lambda node: adapter.node_mm
    adapter.node_mm = 0.08
    c.select_locks([1, 2])
    row = _setting(view, "strand_thickness")
    assert row["value"] == 0.08 and row["source_name"] == NODE_STRAND_NAME and row["unit"] == "mm"
    assert not row["mixed"] and not row["resettable"]
    adapter.node_mm = 0.12                          # the node's own parm, or an undo of it
    c.poll()
    assert _setting(view, "strand_thickness")["value"] == 0.12
    c.set_value("strand_thickness", 0.3)
    assert adapter.read_data(None).lock(1).overrides["strand_thickness"] == 0.3
    c.reset_value("strand_thickness")
    assert "strand_thickness" not in adapter.read_data(None).lock(1).overrides
    assert _setting(view, "strand_thickness")["value"] == 0.12


def _ramp(c):
    return c.properties()["strand_ramp"]


def test_the_ramp_row_says_where_its_ramp_comes_from(env):  # noqa: F811
    adapter, view, c = env
    c.select_locks([1])
    spec = _ramp(c)
    assert spec["value"] is None and spec["source_name"] == TAPER_SOURCE and spec["mark"] == "" and not spec["own"]
    writes = len(adapter.writes) if hasattr(adapter, "writes") else None
    assert c.set_strand_preset("Thick middle")
    if writes is not None:
        assert len(adapter.writes) == writes + 1         # one undo step
    spec = _ramp(c)
    assert sw.preset_of(spec["value"]) == "Thick middle" and spec["mark"] == "own" and spec["own"]
    assert not c.set_strand_preset("Thick middle")       # the same again writes nothing
    gid = adapter.read_data(None).lock(1).group
    c.select_locks([1, 2])
    assert _ramp(c)["mark"] == "some" and _ramp(c)["mixed"] and _ramp(c)["set_on"] == (1, 2)
    c.select_group(gid)
    assert _ramp(c)["below"]["locks"] and _ramp(c)["value"] is None
    assert c.set_strand_ramp({"unit": "share", "keys": [[0, 0.5], [1, 1]]})
    c.select_locks([1])
    assert c.reset_strand_ramp()
    spec = _ramp(c)
    assert spec["source"] == "group" and spec["mark"] == "group" and spec["value"]["keys"] == [[0.0, 0.5], [1.0, 1.0]]
    assert not c.reset_strand_ramp()


def test_reset_settings_takes_the_ramp_too(env):  # noqa: F811
    adapter, _view, c = env
    c.select_locks([1])
    c.set_strand_preset("Even")
    assert c.reset_settings() and "strand_ramp" not in adapter.read_data(None).lock(1).overrides


def test_a_points_interpolation_is_stored_and_read_back(env):  # noqa: F811
    adapter, _view, c = env
    c.select_locks([1])
    keys = [[i / 59, 0.5 + 0.4 * (i % 2), "bspline"] for i in range(59)] + [[1.0, 0.1]]
    assert c.set_strand_ramp({"unit": "share", "keys": keys})
    d = model.GroomData.from_json(adapter.read_data(None).to_json())
    assert d.resolve_strand_ramp(1)["keys"] == keys
    keys[3] = [*keys[3][:2], "hermite"]         # the same points, another interpolation: a change
    assert c.set_strand_ramp({"unit": "share", "keys": keys})


def test_a_ramp_that_is_none_is_refused(env):  # noqa: F811
    _adapter, _view, c = env
    c.select_locks([1])
    with pytest.raises(ValueError):
        c.set_strand_ramp({"unit": "cm", "keys": [[0, 1], [4, 1]]})


def test_the_row_updates_in_place():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from tools.fx.grooming import ui as U
    from tools.fx.grooming.ui_strand import StrandRampRow
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841

    class Panel:
        z = U.Sz(1.0)
        fired: list = []

        def _fire(self, *a):
            self.fired.append(a)
    spec = {"value": None, "mixed": False, "source": "builtin", "own": False, "mark": "", "set_on": None,
            "source_name": TAPER_SOURCE, "below": None, "level": "lock"}
    row = StrandRampRow(Panel(), spec, False, False)
    assert row.source.text() == TAPER_SOURCE and row.curve.unset
    assert row.curve.keys == sw.preset(sw.TAPER_NAME)["keys"] and row._reset.isHidden()
    acts = {a.text(): a for a in row.curve.preset_btn.menu().actions() if a.text()}
    assert list(acts)[:3] == list(sw.PRESETS) and acts["Thick middle"].toolTip() == sw.PRESET_TIPS["Thick middle"]
    row.curve.mark_preset()
    assert row.curve.marked is None                             # shown, set by nobody
    acts[sw.TAPER_NAME].trigger()                               # the shape shown already: set here all the same
    app.processEvents()
    assert Panel.fired == [("set_strand_ramp", {"unit": "share", "keys": sw.preset(sw.TAPER_NAME)["keys"]})]
    curve = row.curve
    row.update_from(dict(spec, value=sw.preset("Even"), source="lock", own=True, mark="own"))
    assert row.curve is curve and curve.keys == [[0.0, 1.0], [1.0, 1.0]]
    row.curve.mark_preset()
    assert row.curve.marked == "Even" and not acts["Even"].icon().isNull()
    assert row.source.text() == "set here, Even" and not row._reset.isHidden()


def test_every_name_fits_the_label_column_in_bold():
    """A value set on the level is bold: "Strand root mm" once lost its last letter in a docked panel (400 px)."""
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
        for key, label in (*SETTING_LABELS.items(), ("", sw.RAMP_LABEL)):
            unit = SETTING_UNITS.get(key, "")
            need = QFontMetrics(bold).horizontalAdvance(label + (" " if unit else ""))
            need += QFontMetrics(small).horizontalAdvance(unit)
            assert need <= U.label_width(z, True), (label, scale)
