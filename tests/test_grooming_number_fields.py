"""Every number field of the panel reads and shows a number through `numfield` (offscreen widgets, no Houdini).

The user's report: "1,500" in Density became 1.5. The field itself showed 1500 as "1,500", so even tabbing through
it committed 1.5."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_grooming_controller import app, prefs  # noqa: E402,F401  (pytest fixtures)


@pytest.fixture
def ui(app, prefs):  # noqa: F811
    from tools.fx.grooming.ui import GroomingUI

    panel = GroomingUI()
    panel.said = []
    panel.fired = []
    panel.set_message = lambda text, error=False, warn=False: panel.said.append((text, error))
    panel._fire = lambda event, *a, **k: panel.fired.append((event, a, k))
    yield panel
    panel.deleteLater()


def _type(field, text):
    field.setText(text)
    field.editingFinished.emit()


def _setting(ui, value, unit="/cm²", key="density", label="Density", **more):
    from tools.fx.grooming import ui as U

    got = []
    spec = dict({"key": key, "label": label, "value": value, "range": (0.0, 500.0), "unit": unit,
                 "resettable": True, "source": "lock", "tip": ""}, **more)
    row = U._SettingRow(spec, ui.z, lambda k, v: got.append(v), lambda k: None)
    row.setParent(ui)
    return row, got


def test_a_setting_of_1500_is_shown_and_kept_as_1500(ui) -> None:
    row, got = _setting(ui, 1500.0)
    assert row.field.text() == "1500"
    row.field.editingFinished.emit()                    # the user's click in and out
    assert got == [] and row.field.text() == "1500"


def test_a_setting_refuses_a_comma_and_keeps_its_value(ui) -> None:
    row, got = _setting(ui, 150.0)
    _type(row.field, "1,500")
    assert got == [] and row.field.text() == "150"
    assert ui.said[-1] == ('"1,500" is not a number: Density stays 150 (decimals take ".", no thousands separator)',
                           True)


def test_a_setting_evaluates_math_takes_its_unit_and_shows_the_result(ui) -> None:
    row, got = _setting(ui, 150.0)
    _type(row.field, "2*750 /cm²")
    assert got == [1500.0] and row.field.text() == "1500"
    _type(row.field, "1.500")
    assert got[-1] == 1.5 and row.field.text() == "1.5"
    _type(row.field, "1.50")                            # the same number: nothing written, shown as usual
    assert len(got) == 2 and row.field.text() == "1.5"


def test_an_untouched_field_never_rounds_the_stored_value(ui) -> None:
    row, got = _setting(ui, 150.123456)
    assert row.field.text() == "150.123"
    row.field.editingFinished.emit()
    assert got == []


def test_a_mixed_setting_left_empty_says_nothing(ui) -> None:
    row, got = _setting(ui, 150.0, mixed=True)
    row.field.editingFinished.emit()
    assert got == [] and ui.said == []


def test_a_slider_drag_stores_the_number_it_shows(ui) -> None:
    row, got = _setting(ui, 150.0)
    row.slider.setValue(row.slider.maximum() // 3)
    assert got and row.field.text() == f"{got[-1]:g}"


def test_the_quick_fields_under_the_tree(ui) -> None:
    from tools.fx.grooming import ui_layers as L

    got = []
    f = L._field(ui, "1500", 64, "D", got.append, "Density", ("/cm²",))
    f.editingFinished.emit()
    assert got == [] and f.text() == "1500"
    _type(f, "1,500")
    assert got == [] and f.text() == "1500" and ui.said[-1][1]
    _type(f, "3*100/cm²")
    assert got == [300.0] and f.text() == "300"
    _type(f, "300")                                     # what it now holds: nothing written again
    assert got == [300.0]
    percent = L._field(ui, "50%", 62, "Opacity, %", got.append, "Opacity", ("%",))
    _type(percent, "50")                                # the same opacity without its sign: nothing written
    assert got == [300.0] and percent.text() == "50%"


def test_a_layer_value_row(ui) -> None:
    from tools.fx.grooming import ui_layers as L

    got = []
    row = L._ValueRow(ui, "Density", 1500.0, 0.0, 20000.0, got.append, unit="/cm²", clamp=True)
    assert row.field.text() == "1500"
    row.field.editingFinished.emit()
    _type(row.field, "1,5")
    assert got == [] and row.field.text() == "1500" and ui.said[-1][0].startswith('"1,5" is not a number: Density')
    _type(row.field, "2e3 /cm2")
    assert got == [2000.0] and row.field.text() == "2000"
    _type(row.field, "1e6")                             # clamped, as before
    assert got[-1] == 20000.0 and row.field.text() == "20000"


def test_an_effect_parameter_row(ui, app) -> None:  # noqa: F811
    from tools.fx.grooming import ui_effects as E

    got = []
    row = E._ParamRow(ui, {"label": "Opacity", "unit": "%", "value": 0.5, "range": (0.0, 1.0), "scale": 100.0},
                      got.append)
    assert row.field.text() == "50"
    _type(row.field, "12,5")
    assert row.field.text() == "50" and ui.said[-1][1]
    _type(row.field, "25/2 %")
    app.processEvents()
    assert got == [0.125] and row.field.text() == "12.5"


def test_a_whole_number_effect_row(ui, app) -> None:  # noqa: F811
    from tools.fx.grooming import ui_effects as E

    got = []
    row = E._ParamRow(ui, {"label": "Points", "value": 5, "range": (3, 12), "integer": True}, got.append)
    _type(row.field, "13/2")                            # 6.5: a Houdini int parm takes 7
    app.processEvents()
    assert got == [7.0] and row.field.text() == "7"


def test_a_ramp_key_field(ui) -> None:
    from tools.fx.grooming import ui_shade as S

    ramp = {"keys": [{"pos": 0.0, "mul": 0.5}, {"pos": 1.0, "mul": 1.0}], "blend": "linear"}
    typed = []
    row = type("R", (), {"ui": ui, "spec": {}, "base": lambda self: ramp,
                         "update_from": lambda self, spec: typed.append("reverted"),
                         "move_key": lambda self, i, v: typed.append(("pos", v)),
                         "edit_key": lambda self, i, **kw: typed.append(("mul", kw["mul"]))})()
    S.RampRow._typed(row, 0, "mul", "1,5")
    assert typed == ["reverted"] and ui.said[-1][1]
    S.RampRow._typed(row, 0, "mul", "3/4")
    assert typed[-1] == ("mul", 0.75)
    typed.clear()
    S.RampRow._typed(row, 0, "mul", S._num_text(ramp["keys"][0]["mul"]))     # untouched
    assert typed == []
