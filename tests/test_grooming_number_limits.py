"""Every number MONO Grooming takes has a hard range (`limits`): past it the value is clamped and the message line
says so, in the panel, in stored data and in the cook (W8 finding F2: Density 999999 hung Houdini, -20 was stored)."""

import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_grooming_controller import app, prefs  # noqa: E402,F401  (pytest fixtures)

from tools.fx.grooming import config, controller, limits, model, shade_ramp  # noqa: E402


def _every_limit():
    yield from ((f"setting {k}", v) for k, v in limits.SETTINGS.items())
    yield from ((f"effect {k}", v) for k, v in limits.EFFECTS.items())
    for table in (limits.EFFECT_ROW, limits.DRAWN, limits.RAMP_KEY, limits.SHADE, limits.SECTION_KEY, limits.BRUSH):
        yield from table.items()
    for name in ("LAYER_DENSITY", "LAYER_OPACITY", "LAYER_VALUE", "TILT", "SECTION_X"):
        yield name, getattr(limits, name)


@pytest.mark.parametrize("name,limit", list(_every_limit()), ids=[str(n) for n, _ in _every_limit()])
def test_every_limit_clamps_both_ends_and_says_so(name, limit) -> None:
    assert limit.lo < limit.hi and limit.why
    assert limits.clamped(limit, "X", limit.lo) == (limit.lo, "")
    assert limits.clamped(limit, "X", limit.hi) == (limit.hi, "")
    for typed, end in ((limit.lo - 1.0, limit.lo), (limit.hi + 1.0, limit.hi), (1e12, limit.hi)):
        value, note = limits.clamped(limit, "X", typed)
        assert value == end and note.startswith("X is ") and "set to" in note


def test_every_numeric_setting_has_a_limit_and_its_slider_lies_inside() -> None:
    for key, (lo, hi) in controller.SETTING_RANGES.items():
        if key in controller.SETTING_CHOICES:
            continue
        limit = limits.SETTINGS[key]
        s = limits.setting_scale(key)
        scale = controller.SETTING_SCALE.get(key, 1.0)
        assert math.isclose(s, scale), key
        assert limit.lo <= lo * scale + 1e-9 and hi * scale <= limit.hi + 1e-9, key
    for key, (_label, default, lo, hi) in config.SHADE_LOOK.items():
        if key != "shade_color":
            assert (limits.SHADE[key].lo, limits.SHADE[key].hi) == (lo, hi)
    assert limits.RAMP_KEY["mul"].hi == shade_ramp.MUL_RANGE[1]


def test_stored_data_is_clamped_on_load() -> None:
    data = model.GroomData(defaults={"density": -20.0, "root_skin": -1.0},
                           locks=[model.Lock(id=1, name="a", group="g", overrides={"density": 999999.0, "root_skin": -3.0})])
    loaded = model.GroomData.from_json(data.to_json())
    loaded.clamp_numbers()
    assert loaded.defaults["density"] == 0.0 and loaded.defaults["root_skin"] == 0.0
    assert loaded.locks[0].overrides == {"density": config.MASK_DENSITY_MAX, "root_skin": 0.0}


def test_a_value_that_is_not_finite_falls_back_to_the_default() -> None:
    data = model.GroomData(defaults={"density": float("nan"), "root_skin": float("inf")})
    data.clamp_numbers()
    assert data.defaults["density"] == model.BUILTIN_DEFAULTS["density"]
    assert data.defaults["root_skin"] == model.BUILTIN_DEFAULTS["root_skin"]
    json.loads(data.to_json())


def test_effect_params_are_clamped_and_scene_units_need_the_unit() -> None:
    got = limits.clamp_params("curl", {"radius_cm": 1e6, "turns_per_cm": -1.0, "direction": "axis"})
    assert got == {"radius_cm": 10.0, "turns_per_cm": 0.0, "direction": "axis"}
    levels = {"levels": [{"size": 5000.0, "tightness": 3.0}]}
    assert limits.clamp_params("clump", levels)["levels"][0] == {"size": 5000.0, "tightness": 1.0}
    assert limits.clamp_params("clump", levels, unit_cm=100.0)["levels"][0]["size"] == 2.0   # 200 cm in metres


def test_a_lock_and_the_groom_are_held_to_the_strand_limit() -> None:
    inside = [1.0, 0.1, 1.0]
    assert limits.held_factors(inside, [2000, 3000, 0]) == inside
    one = limits.held_factors([1.0, 1.0], [1_000_000, 500])
    assert one[0] * 1_000_000 <= limits.STRANDS_PER_LOCK_MAX and one[1] == 1.0
    many = limits.held_factors([1.0] * 61, [200_000] * 61)
    assert sum(f * 200_000 for f in many) <= limits.STRANDS_PER_GROOM_MAX * 1.0001
    assert limits.held_message(0) == "" and "2 locks" in limits.held_message(2)


# ---------------------------------------------------------------------------------------------------------------------
# The panel's fields
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def ui(app, prefs):  # noqa: F811
    from tools.fx.grooming.ui import GroomingUI

    panel = GroomingUI()
    panel.fired = []
    panel._fire = lambda event, *a, **k: panel.fired.append((event, a, k))
    yield panel
    panel.deleteLater()


def _type(field, text):
    field.setText(text)
    field.editingFinished.emit()


def _said(ui) -> str:
    return ui._message_full


@pytest.mark.parametrize("key", sorted(k for k in limits.SETTINGS if k != "influence_mode"))
def test_a_setting_row_clamps_and_says_so(ui, key) -> None:
    from tools.fx.grooming import ui as U

    limit = limits.SETTINGS[key]
    got = []
    spec = {"key": key, "label": "Thing", "value": limit.lo, "range": (limit.lo, limit.hi), "unit": "",
            "resettable": True, "source": "lock", "tip": "", "limit": limit}
    row = U._SettingRow(spec, ui.z, lambda k, v: got.append(v), lambda k: None)
    row.setParent(ui)
    _type(row.field, f"{limit.hi}*2+1000000")
    assert got == [pytest.approx(limit.hi)] and float(row.field.text()) == pytest.approx(limit.hi)
    assert _said(ui).startswith("Thing is ")
    _type(row.field, "-1000000")
    assert got[-1] == pytest.approx(limit.lo) and float(row.field.text()) == pytest.approx(limit.lo)


def test_the_note_stays_beside_what_the_commit_says(ui) -> None:
    from tools.fx.grooming import ui as U

    U.commit_noted(ui, "Density is 0 to 10000 /cm²: -20 set to 0", lambda: ui.set_message("Density = 0 on All"))
    assert _said(ui) == "Density is 0 to 10000 /cm²: -20 set to 0; Density = 0 on All"
    ui.set_message("next")
    assert _said(ui) == "next"


def test_a_value_row_and_the_quick_field_clamp(ui) -> None:
    from tools.fx.grooming import ui_layers as L

    got = []
    row = L._ValueRow(ui, "Density", 100.0, 0.0, 400.0, got.append, unit="/cm²", limit=limits.LAYER_DENSITY)
    _type(row.field, "999999")
    assert got == [config.MASK_DENSITY_MAX] and _said(ui).startswith("Density is 0 to 10000 /cm²")
    _type(row.field, "-20")
    assert got[-1] == 0.0
    f = L._field(ui, "50%", 62, "Opacity, %", got.append, "Opacity", ("%",), limit=limits.LAYER_OPACITY)
    _type(f, "500")
    assert got[-1] == 100.0 and f.text() == "100%" and _said(ui).startswith("Opacity is 0 to 100%")


def test_an_effect_row_clamps(ui, app) -> None:  # noqa: F811
    from tools.fx.grooming import ui_effects as E

    got = []
    row = E._ParamRow(ui, {"label": "Radius", "unit": "cm", "value": 1.0, "range": (0.0, 3.0),
                           "limit": limits.EFFECTS[("curl", "radius_cm")]}, got.append)
    _type(row.field, "5000")
    app.processEvents()
    assert got == [10.0] and row.field.text() == "10" and _said(ui).startswith("Radius is 0 to 10 cm")


def test_slider_drags_stay_inside_the_hard_range(ui) -> None:
    for key, (lo, hi) in controller.SETTING_RANGES.items():
        if key in controller.SETTING_CHOICES:
            continue
        for v in (lo, hi):
            assert limits.clamp_setting(key, v) == pytest.approx(v), key
