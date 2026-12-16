"""Houdini's ramp in the panel: `ramp_curve` (what a ramp is, its curve, its straight pieces for the network) against values
hou.Ramp gave (`fixtures/grooming/hou_ramps.json`, made by tests/houdini/grooming/accept_ramp_curve.py, which compares many
more inside Houdini), and `ui_ramp`, the widget."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.fx.grooming import ramp_curve as rc

HOU = json.loads((Path(__file__).parent / "fixtures/grooming/hou_ramps.json").read_text(encoding="utf-8"))


def _lines(pairs):
    def at(u):
        if u <= pairs[0][0]:
            return pairs[0][1]
        for (a, x), (b, y) in zip(pairs, pairs[1:]):
            if u <= b:
                return x + (y - x) * (u - a) / (b - a) if b > a else y
        return pairs[-1][1]
    return at


@pytest.mark.parametrize("lot", sorted({r["lot"] for r in HOU}))
def test_the_curve_is_hou_ramps(lot):
    rows = [r for r in HOU if r["lot"] == lot]
    assert len(rows) >= 10
    for r in rows:
        f = rc.python_curve(r["keys"])
        assert max(abs(f(i / 40) - y) for i, y in enumerate(r["y"])) < 1e-4, r["keys"]


@pytest.mark.parametrize("basis", rc.BASES)
def test_the_networks_lines_lie_on_the_curve(basis):
    keys = [[0.0, 0.2, basis], [0.13, 0.9, basis], [0.4, 0.5, basis], [0.71, 1.0, basis], [0.8, 0.1, basis], [1.0, 0.6]]
    f, g = rc.python_curve(keys), _lines(rc.samples(keys))
    assert max(abs(f(rc.f32(i / 96)) - g(rc.f32(i / 96))) for i in range(97)) < 1e-4


def test_straight_lines_stay_their_own_points():
    """A ramp stored before bases existed gives the network the same numbers as before."""
    keys = [[0.0, 0.5], [0.019, 0.845], [1.0, 0.1]]
    assert rc.samples(keys) == [tuple(k) for k in keys]
    assert rc.clean({"keys": keys}) == {"unit": "share", "keys": keys}
    assert rc.clean({"keys": [[0, 1, "linear"], [1, 0]]})["keys"] == [[0.0, 1.0], [1.0, 0.0]]


def test_a_step_is_taken_at_its_point():
    g = _lines(rc.samples([[0.0, 0.2, "constant"], [0.5, 0.9, "constant"]]))
    assert (g(0.0), g(0.4999), g(0.5), g(1.0)) == pytest.approx((0.2, 0.2, 0.9, 0.9))


def test_a_ramp_in_cm_is_the_same_curve_stretched():
    """hou.Ramp holds positions in 0..1."""
    keys = [[0.0, 0.2, "bspline"], [0.3, 0.9, "hermite"], [0.5, 0.4, "bezier"], [0.8, 1.0, "monotonecubic"], [1.0, 0.1]]
    long = [[k[0] * 25.0, *k[1:]] for k in keys]
    f, g, lines = rc.curve(keys), rc.curve(long), _lines(rc.samples(long))
    for i in range(1, 60):
        assert g(i / 60 * 25) == pytest.approx(f(i / 60), abs=1e-4) and lines(i / 60 * 25) == pytest.approx(f(i / 60), abs=2e-4)


@pytest.mark.parametrize("basis", rc.BASES)
def test_a_ramp_in_a_fixed_number_of_points(basis):
    """Hair Clump's profile parm, driven by the HDA."""
    for keys in ([[0.0, 1.0, basis], [1.0, 0.0, basis]], [[0.0, 0.1, basis], [0.35, 0.8, basis], [1.0, 1.0, basis]],
                 [[i / 7, (i * 5 % 8) / 7, basis] for i in range(8)]):
        got = rc.in_slots(keys, 22)
        f, g = rc.curve(keys), rc.curve(got)
        assert len(got) == 22 and max(abs(f(i / 50) - g(i / 50)) for i in range(51)) < 1e-4, (basis, got)


def test_what_is_no_ramp():
    for raw in (None, {}, {"keys": []}, {"keys": [[0, 1, "wavy"]]}, {"keys": [[0, float("nan")]]}, {"keys": [[0, 1], [1]]},
                {"unit": "m", "keys": [[0, 1], [1, 1]]}, {"keys": [[0, True], [1, 1]]}, {"keys": [[0, 1, ["x"]]]}):
        assert rc.clean(raw) is None, raw
    assert rc.clean({"keys": [[0.9, 2, "bezier"], [0.1, -1]]})["keys"] == [[0.1, 0.0], [0.9, 1.0, "bezier"]]
    assert len(rc.clean({"keys": [[i / 99, 0.5, "bspline"] for i in range(100)]})["keys"]) == 100
    a = {"unit": "share", "keys": [[0.0, 1.0], [1.0, 0.0]]}
    assert not rc.same(a, {"unit": "share", "keys": [[0.0, 1.0, "bspline"], [1.0, 0.0]]}) and rc.same(a, a)


# ---- the widget ----
@pytest.fixture
def ramp(tmp_path, monkeypatch):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from tools.fx.grooming import ui as U
    from tools.fx.grooming.ui_ramp import RampEditor
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr(U, "PREFS_PATH", str(tmp_path / "prefs.json"))

    class Panel:
        z = U.Sz(1.0)
        said: list = []

        def set_message(self, text, **_k):
            self.said.append(text)
    wrote: list = []
    made: list = []

    def make(keys, unit="share", span=1.0):
        e = RampEditor(Panel(), {"unit": unit, "keys": keys}, span, wrote.append, presets={"Ours": ({"keys": [[0, 1], [1, 0]]}, "its tip")})
        e.resize(400, 300)
        e.show()
        app.processEvents()
        wrote.clear()
        made.append(e)
        e.wrote, e.app = wrote, app
        return e
    yield make
    for e in made:
        e.close()


def _mouse(e, *places, mods=None):
    """Press at the first place, move over the rest, let go; returns the writes."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    f, left, none = e.field, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    mods = mods or Qt.KeyboardModifier.NoModifier

    def send(kind, q, button, held):
        q = QPointF(q)
        e.app.sendEvent(f, QMouseEvent(kind, q, f.mapToGlobal(q), button, held, mods))
    send(QEvent.Type.MouseButtonPress, places[0], left, left)
    for q in places[1:]:
        send(QEvent.Type.MouseMove, q, none, left)
        assert not e.wrote      # one write, on release
    send(QEvent.Type.MouseButtonRelease, places[-1], left, none)
    e.app.processEvents()
    out = list(e.wrote)
    e.wrote.clear()
    return out


def _key(e, key):
    from PySide6.QtTest import QTest
    QTest.keyClick(e.field, key)
    e.app.processEvents()
    out = list(e.wrote)
    e.wrote.clear()
    return out


def test_the_mouse_as_houdinis(ramp):
    from PySide6.QtCore import Qt
    mod = Qt.KeyboardModifier
    e = ramp([[0.0, 1.0, "bspline"], [1.0, 0.0]])
    f = e.field
    [w] = _mouse(e, f.to_px([0.5, 0.25]))                                   # an empty place: a point there
    assert len(w["keys"]) == 3 and w["keys"][1][2] == "bspline" and w["keys"][1][:2] == pytest.approx([0.5, 0.25], abs=0.02)
    assert f.sel == [1] and e._rows["point"][0].text() == "2"
    assert _mouse(e, f.to_px(f.pts[0])) == [] and f.sel == [0]              # a click only selects
    assert _mouse(e, f.to_px(f.pts[2]), mods=mod.ControlModifier) == [] and f.sel == [0, 2]
    assert _mouse(e, f.to_px(f.pts[2]), mods=mod.ControlModifier) == [] and f.sel == [0]
    assert _mouse(e, f.to_px(f.pts[2]), mods=mod.ShiftModifier) == [] and sorted(f.sel) == [0, 1, 2]
    _mouse(e, f.to_px(f.pts[0]))
    [w] = _mouse(e, f.to_px([0.25, 0.1]), mods=mod.ControlModifier)         # Ctrl: on the curve
    u, v = w["keys"][1][:2]
    assert v == pytest.approx(rc.python_curve([[0.0, 1.0, "bspline"], *w["keys"][2:]])(u), abs=1e-3)
    # past its neighbour: the points change places, the one in hand stays in hand
    f.load([[0.0, 1.0], [0.3, 0.5, "constant"], [0.6, 0.5], [1.0, 0.0]])
    e.app.processEvents()
    e.wrote.clear()
    [w] = _mouse(e, f.to_px(f.pts[1]), f.to_px([0.5, 0.5]), f.to_px([0.8, 0.5]))
    assert [k[0] for k in w["keys"]] == pytest.approx([0.0, 0.6, 0.8, 1.0], abs=0.01) and w["keys"][2][2] == "constant"
    assert f.sel == [2]
    f.keep_order = True
    [w] = _mouse(e, f.to_px(f.pts[2]), f.to_px([0.3, 0.5]))
    assert w["keys"][2][0] == w["keys"][1][0]
    f.keep_order = False
    [w] = _mouse(e, f.to_px(f.pts[2]), f.to_px([0.62, 0.9]), mods=mod.AltModifier)      # along one axis
    assert w["keys"][2][0] == pytest.approx(0.6, abs=1e-3) and w["keys"][2][1] > 0.8
    h = f.handle_rect(f.pts[3]).center()                                    # the handle: position only
    [w] = _mouse(e, h, h - (f.to_px([0.2, 0]) - f.to_px([0.0, 0])))
    assert w["keys"][3] == pytest.approx([0.8, 0.0], abs=0.01)
    assert _mouse(e, f.to_px([0.5, 0.1]), f.to_px([0.9, 1.0]), mods=mod.AltModifier) == [] and f.sel == [1, 2]     # a box


def test_the_keys_and_the_buttons(ramp):
    from PySide6.QtCore import Qt
    e = ramp([[0.0, 1.0], [0.5, 0.2, "bezier"], [1.0, 0.0]])
    f = e.field
    assert _key(e, Qt.Key.Key_PageDown) == [] and f.sel == [1]
    [w] = _key(e, Qt.Key.Key_Delete)
    assert w["keys"] == [[0.0, 1.0], [1.0, 0.0]]
    f.pick([0])
    e.add_btn.click()
    e.app.processEvents()
    assert e.wrote.pop()["keys"] == [[0.0, 1.0], [0.5, 0.5], [1.0, 0.0]] and f.sel == [1]
    for _ in range(5):
        e.remove_btn.click()
    e.app.processEvents()
    assert len(f.pts) == 1 and not e.remove_btn.isEnabled()
    f.load([[0.0, 1.0, "constant"], [0.25, 0.5, "bspline"], [1.0, 0.0]])
    e.reverse_btn.click()
    assert e.keys == [[0.0, 0.0, "bspline"], [0.75, 0.5, "constant"], [1.0, 1.0]]
    e.complement_btn.click()
    assert [k[1] for k in e.keys] == [1.0, 0.5, 0.0]
    [a for a in e.all_btn.menu().actions() if a.text() == "Catmull-Rom"][0].trigger()
    assert {k[2] for k in e.keys} == {"catmull-rom"}
    names = [a.text() for a in e.preset_btn.menu().actions() if a.text()]
    assert names == ["Ours", *rc.HOUDINI_PRESETS]
    [a for a in e.preset_btn.menu().actions() if a.text() == "Steps"][0].trigger()
    assert rc.same(rc.clean({"keys": e.keys}), rc.clean({"keys": rc.HOUDINI_PRESETS["Steps"]}))
    assert [a.text() for a in f.menu().actions()[0].menu().actions()] == list(rc.BASES.values())


def test_the_fields(ramp):
    e = ramp([[0.0, 1.0], [0.5, 0.2], [1.0, 0.0]])
    point, position, value = (e._rows[k][0] for k in ("point", "position", "value"))

    def type_in(f, text):
        f.setText(text)
        f.editingFinished.emit()
        e.app.processEvents()
        out = list(e.wrote)
        e.wrote.clear()
        return out
    assert type_in(point, "2") == [] and (position.text(), value.text()) == ("0.5", "0.2")
    [w] = type_in(position, "1/4")
    assert w["keys"][1] == [0.25, 0.2]
    [w] = type_in(value, "3")
    assert w["keys"][1] == [0.25, 1.0] and value.text() == "1" and "0 to 1" in e.ui.said[-1]
    assert type_in(value, "abc") == [] and value.text() == "1"
    e.basis.setCurrentIndex(list(rc.BASES).index("hermite"))
    e.app.processEvents()
    assert e.wrote.pop()["keys"][1] == [0.25, 1.0, "hermite"]
    s = e._rows["position"][1]          # a slider writes once, when let go
    s.setSliderDown(True)
    for at in (300, 500, 700):
        s.setValue(at)
    e.app.processEvents()
    assert not e.wrote and e.keys[1][0] == 0.7
    s.setSliderDown(False)
    e.app.processEvents()
    assert len(e.wrote) == 1 and e.wrote[0]["keys"][1][0] == 0.7


def test_bezier_handles(ramp):
    from PySide6.QtCore import Qt
    b = "bezier"
    keys = [[0.0, 0.0, b], [0.1, 0.3, b], [0.3, 0.5, b], [0.5, 0.5, b], [0.7, 0.5, b], [0.9, 1.0, b], [1.0, 1.0]]
    from tools.fx.grooming.ui_ramp import points, tangents
    assert tangents(points(keys)) == {1: 0, 2: 3, 4: 3, 5: 6}
    e = ramp(keys)
    f = e.field
    [w] = _mouse(e, f.to_px(f.pts[3]), f.to_px([0.55, 0.6]))                # a point takes its handles along
    assert [round(w["keys"][i][0] - keys[i][0], 2) for i in (2, 3, 4)] == [0.05] * 3
    f.load(keys)
    e.app.processEvents()
    e.wrote.clear()
    [w] = _mouse(e, f.to_px(f.pts[4]), f.to_px([0.7, 0.8]))                 # its pair turns with a handle
    assert w["keys"][2][1] < 0.45
    f.load(keys)
    e.app.processEvents()
    e.wrote.clear()
    [w] = _mouse(e, f.to_px(f.pts[4]), f.to_px([0.7, 0.8]), mods=Qt.KeyboardModifier.ControlModifier)
    assert w["keys"][2] == keys[2]
    [w] = _key(e, Qt.Key.Key_0)
    assert w["keys"][4][1] == w["keys"][3][1]


def test_the_view_is_kept_for_the_user_and_writes_nothing(ramp):
    from tools.fx.grooming import ui as U
    e = ramp([[0.0, 1.0], [1.0, 0.0]])
    low = e.field.height()
    e.open_btn.click()
    e.tall_btn.click()
    e.gray_btn.click()
    e.app.processEvents()
    assert e.controls.isHidden() and e.field.height() > low and e.field.gray and not e.wrote
    prefs = U.load_prefs()
    assert prefs["ramp_controls"] is False and prefs["ramp_tall"] is True
    assert ramp([[0.0, 1.0], [1.0, 0.0]]).controls.isHidden()


def test_another_ramp_in_place_keeps_the_point_in_hand(ramp):
    e = ramp([[0.0, 1.0], [0.5, 0.5], [1.0, 0.0]])
    e.field.pick([1])
    e.show_keys([[0.0, 1.0], [0.6, 0.5], [1.0, 0.0]])
    assert e.field.sel == [1] and e._rows["position"][0].text() == "0.6" and not e.wrote
    e.show_keys([[0.0, 1.0]])
    assert e.field.sel == [0]


def test_a_ramp_in_cm(ramp):
    e = ramp([[0.0, 1.0], [10.0, 0.0]], "cm", 20.0)
    e.field.pick([1])
    e._rows["position"][0].setText("15 cm")
    e._rows["position"][0].editingFinished.emit()
    e.app.processEvents()
    assert e.wrote == [{"unit": "cm", "keys": [[0.0, 1.0], [15.0, 0.0]]}]


def test_the_page_made_again_keeps_the_point_in_hand_and_the_view(ramp):
    from tools.fx.grooming.ui_ramp import RampEditor
    e = ramp([[0.0, 1.0], [0.5, 0.5], [1.0, 0.0]])
    made = {"unit": "share", "keys": [[0.0, 1.0], [0.5, 0.5], [1.0, 0.0]]}
    a = RampEditor(e.ui, made, 1.0, print, keep="7/ramp")
    a.field.pick([2])
    a.gray_btn.click()
    b = RampEditor(e.ui, made, 1.0, print, keep="7/ramp")
    assert b.field.sel == [2] and b.field.gray and b._rows["point"][0].text() == "3"
    assert RampEditor(e.ui, made, 1.0, print, keep="8/ramp").field.sel == [0]
