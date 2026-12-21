"""Quick shade's colour ramp (t191, mockup B the user's pick 2026-12-12): the pure ramp, the data levels, the spines,
the HDA text, the controller with a fake adapter and the Shading tab's ramp row offscreen. The network's colours
(an untouched groom byte-equal, a ramp's root / middle / tip, lock > group > node) are checked in hython:
`tests/houdini/grooming/accept_shade_ramp.py`."""
from __future__ import annotations

import math

import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config, model
from tools.fx.grooming import controller as ctl
from tools.fx.grooming import shade_ramp as R
from test_grooming_shade import ShadeAdapter, _look_data, app, build_hda, prefs, _shading  # noqa: F401

HAIR = (0.42, 0.28, 0.16)
TWO = {"blend": "linear", "keys": [{"pos": 0.0, "rgb": [1.0, 0.0, 0.0]}, {"pos": 1.0, "rgb": [0.0, 0.0, 1.0]}]}


def _close(a, b, eps=1e-9) -> bool:
    return all(abs(x - y) <= eps for x, y in zip(a, b))


# ---------------------------------------------------------------------------
# the ramp itself
# ---------------------------------------------------------------------------
def test_a_ramp_is_cleaned_sorted_and_clamped() -> None:
    r = R.clean({"blend": "nope", "keys": [{"pos": 2.0, "mul": 9.0}, {"pos": -1, "rgb": [2, -1, 0.5]},
                                           {"pos": float("nan"), "mul": 1}, "junk", {"pos": True, "mul": 1}]})
    assert r == {"blend": "smooth", "keys": [{"pos": 0.0, "rgb": [1.0, 0.0, 0.5]}, {"pos": 1.0, "mul": 3.0}]}
    assert R.clean({"keys": [{"pos": 0.5, "mul": 1}]}) is None              # under two keys: no ramp
    assert R.clean(None) is None and R.clean({"keys": "x"}) is None
    many = R.clean({"keys": [{"pos": i / 20, "mul": 1} for i in range(20)]})
    assert len(many["keys"]) == R.KEYS_MAX


def test_flat_and_text_go_round() -> None:
    for name in R.PRESETS:
        r = R.preset(name)
        assert R.from_flat(R.to_flat(r)) == R.clean(r)
        assert R.same(R.from_text(R.to_text(r)), r)
    assert R.to_flat(None) == [] and R.to_text(None) == "" and R.from_text("") is None
    assert R.from_text("1 3 0 0") is None and R.from_text("a b") is None   # wrong length / not numbers
    flat = R.to_flat(TWO)
    assert flat == [1.0, 2.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0]


def test_evaluate_blends_as_the_vex_does() -> None:
    assert _close(R.evaluate(TWO, HAIR, 0.25), (0.75, 0.0, 0.25))
    smooth = dict(TWO, blend="smooth")
    assert _close(R.evaluate(smooth, HAIR, 0.25), (1 - 0.15625, 0.0, 0.15625))     # smoothstep(0.25)
    hard = dict(TWO, blend="hard")
    assert _close(R.evaluate(hard, HAIR, 0.99), (1.0, 0.0, 0.0)) and _close(R.evaluate(hard, HAIR, 1.0), (0, 0, 1))
    follow = {"blend": "linear", "keys": [{"pos": 0.2, "mul": 0.5}, {"pos": 0.8, "mul": 2.0}]}
    assert _close(R.evaluate(follow, HAIR, 0.0), [c * 0.5 for c in HAIR])          # before the first key
    assert _close(R.evaluate(follow, HAIR, 0.5), [c * 1.25 for c in HAIR])
    assert _close(R.evaluate(follow, HAIR, 1.0), [c * 2.0 for c in HAIR])


def test_the_classic_profile_is_t166s_formula() -> None:
    def vex(rd, rl, tl, u):   # VEX_SHADE_COLOR's two lines, written apart
        x = min(max(u / max(rl, 1e-3), 0), 1)
        return (rd + (1 - rd) * x * x * (3 - 2 * x)) * (1 + (tl - 1) * u)
    for u in (0, 0.1, 0.37, 0.5, 0.9, 1):
        for args in ((0.35, 1.0, 1.35), (0.6, 0.3, 0.8)):
            assert math.isclose(R.classic_factor(*args, u), vex(*args, u))


def test_natural_stays_near_the_classic_profile() -> None:
    for args in ((0.35, 1.0, 1.35), (0.2, 0.4, 1.6), (0.8, 0.05, 1.0)):
        nat = R.natural(*args)
        worst = max(abs(R.evaluate(nat, (1, 1, 1), i / 100)[0] - R.classic_factor(*args, i / 100))
                    for i in range(101))
        assert worst < 0.12, (args, worst)
    assert R.preset_of(R.preset("Natural")) == "Natural" and R.preset_of(R.preset("Ombré")) == "Ombré"


def test_keys_are_added_and_removed_within_the_limits() -> None:
    r = R.preset("Two-tone")
    got = R.add_key(r, 0.25, HAIR)
    assert got is not None and got[1] == 1 and len(got[0]["keys"]) == 3
    follow = {"blend": "linear", "keys": [{"pos": 0.0, "mul": 0.5}, {"pos": 1.0, "mul": 1.5}]}
    mid = R.add_key(follow, 0.5, HAIR)[0]["keys"][1]
    assert mid == {"pos": 0.5, "mul": 1.0}                                         # a follow key between follow keys
    assert R.remove_key(r, 0) is None                                              # two keys stay
    full = {"blend": "linear", "keys": [{"pos": i / 7, "mul": 1} for i in range(8)]}
    assert R.add_key(full, 0.5, HAIR) is None
    moved = R.with_key(r, 0, pos=0.9)
    assert [k["pos"] for k in moved["keys"]] == [0.5, 0.9]                         # sorted again


# ---------------------------------------------------------------------------
# data, spines, HDA
# ---------------------------------------------------------------------------
def test_a_lock_takes_its_own_ramp_else_its_groups_whole() -> None:
    d = _look_data()
    d.group("g").overrides[model.SHADE_LOOK_SETTING] = {config.SHADE_RAMP_KEY: R.preset("Ombré"), "shade_random": 0.2}
    d.lock(1).overrides[model.SHADE_LOOK_SETTING] = {config.SHADE_RAMP_KEY: TWO}
    d.lock(2).overrides[model.SHADE_LOOK_SETTING] = {config.SHADE_RAMP_KEY: {"keys": "bad"}}
    assert d.resolve_shade_look(1)[config.SHADE_RAMP_KEY] == R.clean(TWO)
    assert d.resolve_shade_look(2)[config.SHADE_RAMP_KEY] == R.clean(R.preset("Ombré"))   # a bad one dropped
    assert config.SHADE_RAMP_KEY not in d.resolve_shade_look(4)
    assert model.numeric(d.group("g").overrides) == {}
    back = model.GroomData.from_json(d.to_json())
    assert back.resolve_shade_look(1) == d.resolve_shade_look(1)
    assert d.shade_material_sets()[1] == {}                                       # a ramp takes no material set
    attrs = ga.lock_display_attribs(d, [1, 2, 4, -1])
    assert attrs[config.SHADE_RAMP_KEY] == [R.to_flat(TWO), R.to_flat(R.preset("Ombré")), [], []]


def test_the_hda_draws_the_ramp_and_keeps_t166s_lines_without_one() -> None:
    vex = build_hda.VEX_SHADE_COLOR
    assert "len(ra) >= 12" in vex
    plain = vex.split("} else {", 1)[1]
    assert "c *= lerp(rd, 1.0, smooth(0.0, max(rl, 1e-3), u));\n    c *= lerp(1.0, tl, u);" in plain
    assert 'f[]@shade_ramp = ramp;' in build_hda.VEX_SHADE_MATERIAL
    assert 'detail(0, "shade_ramp_node")' in build_hda.VEX_SHADE_MATERIAL
    assert 'chs("../shade_ramp")' in build_hda.VEX_SHADE_RAMP_NODE


def test_no_ramp_parm_or_attribute_regrows_a_lock() -> None:
    assert config.SHADE_RAMP_PARM in ga._KEY_SKIP_PARMS
    assert config.SHADE_RAMP_KEY in ga._KEY_SKIP_ATTRIBS


def test_a_bad_node_ramp_writes_nothing() -> None:
    class _Node:
        def parm(self, name):
            raise AssertionError("nothing may be read or set")

        parmTuple = parm
    with pytest.raises(ValueError):
        ga.set_shade_look(_Node(), shade_ramp={"keys": []})


# ---------------------------------------------------------------------------
# controller and the Shading tab
# ---------------------------------------------------------------------------
def test_all_locks_ramp_is_the_nodes(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, page = _shading(app, all_locks=True)
    spec = c.properties()["shade"]["ramp"]
    assert spec["value"] is None and not spec["own"] and spec["classic"] == (0.35, 1.0, 1.35)
    assert c.set_shade_ramp(R.preset("Ombré"))
    assert adapter.look_calls[-1] == {config.SHADE_RAMP_KEY: R.clean(R.preset("Ombré"))}
    assert c.properties()["shade"]["ramp"]["own"]
    assert c.reset_shade_ramp() and adapter.look[config.SHADE_RAMP_KEY] is None
    with pytest.raises(ValueError):
        c.set_shade_ramp({"keys": []})


def test_a_groups_ramp_reaches_its_locks_and_a_lock_wins(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, page = _shading(app)
    data = adapter.read_data(None)
    lid = c.selection[1][0]
    gid = data.lock(lid).group
    c.select(ctl.SEL_GROUP, (gid,))
    n = len(adapter.writes)
    assert c.set_shade_ramp(R.preset("Ombré"))
    assert len(adapter.writes) == n + 1                                         # one undo step
    assert not c.set_shade_ramp(R.preset("Ombré"))                              # the same: nothing written
    c.select_locks([lid])
    spec = c.properties()["shade"]["ramp"]
    assert spec["mark"] == "group" and R.same(spec["value"], R.preset("Ombré")) and spec["source_name"]
    assert c.set_shade_ramp(TWO)
    spec = c.properties()["shade"]["ramp"]
    assert spec["mark"] == "own" and R.same(spec["value"], TWO)
    assert c.reset_selection_look()                                             # Reset look here drops it
    assert R.same(c.properties()["shade"]["ramp"]["value"], R.preset("Ombré"))
    assert adapter.look_calls == []


def test_the_ramp_row_replaces_root_and_tip_rows(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, page = _shading(app)
    assert page.ramp_row is not None
    for gone in ("shade_root_dark", "shade_root_len", "shade_tip_light"):
        assert gone not in page.rows
    assert "shade_random" in page.rows and "shade_rough" in page.rows
    row = page.ramp_row
    assert row.ramp is None and row._keys.count() == 0 and not any(b.isChecked() for b in row.chips.values())


def test_a_chip_a_click_on_the_bar_and_a_remove_each_write_once(app, prefs) -> None:  # noqa: F811
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    adapter, ui, c, page = _shading(app)
    lid = c.selection[1][0]

    def ramp():
        look = adapter.read_data(None).lock(lid).overrides.get(model.SHADE_LOOK_SETTING) or {}
        return look.get(config.SHADE_RAMP_KEY)
    page.ramp_row.chips["Two-tone"].click()
    app.processEvents()
    assert R.same(ramp(), R.preset("Two-tone"))
    row = ui._shading_page.ramp_row
    assert row.chips["Two-tone"].isChecked() and row._keys.count() == 2 and row.blends["hard"].isChecked()
    n = len(adapter.writes)
    bar = row.bar
    bar.resize(300, bar.height())
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(int(bar.x_of(0.25)), bar.height() // 2))
    app.processEvents()
    assert len(adapter.writes) == n + 1 and len(ramp()["keys"]) == 3
    row = ui._shading_page.ramp_row
    assert row.picked == 1                                                      # the new key is picked
    row.remove_key(1)
    app.processEvents()
    assert len(adapter.writes) == n + 2 and len(ramp()["keys"]) == 2
    ui._shading_page.ramp_row.set_blend("linear")
    assert ramp()["blend"] == "linear"


def test_dragging_a_handle_writes_on_release_only(app, prefs) -> None:  # noqa: F811
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    adapter, ui, c, page = _shading(app)
    page.ramp_row.chips["Ombré"].click()
    app.processEvents()
    row = ui._shading_page.ramp_row
    bar = row.bar
    bar.resize(300, bar.height())
    n = len(adapter.writes)
    y = bar.height() // 2
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=QPoint(int(bar.x_of(0.3)), y))
    QTest.mouseMove(bar, QPoint(int(bar.x_of(0.5)), y))
    QTest.mouseMove(bar, QPoint(int(bar.x_of(0.6)), y))
    assert len(adapter.writes) == n                                             # dragging writes nothing
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=QPoint(int(bar.x_of(0.6)), y))
    app.processEvents()
    assert len(adapter.writes) == n + 1
    lid = c.selection[1][0]
    keys = adapter.read_data(None).lock(lid).overrides[model.SHADE_LOOK_SETTING][config.SHADE_RAMP_KEY]["keys"]
    assert abs(keys[1]["pos"] - 0.6) < 0.01


def test_a_key_turns_own_colour_and_back(app, prefs) -> None:  # noqa: F811
    adapter, ui, c, page = _shading(app, all_locks=True)
    row = page.ramp_row
    row.edit_key(2, rgb=[0.9, 0.1, 0.1])                                        # from Natural, the classic keys
    got = adapter.look[config.SHADE_RAMP_KEY]
    assert got["keys"][2]["rgb"] == [0.9, 0.1, 0.1] and len(got["keys"]) == 3
    ui._shading_page.ramp_row.edit_key(2, mul=1.2)
    assert adapter.look[config.SHADE_RAMP_KEY]["keys"][2] == {"pos": 1.0, "mul": 1.2}
