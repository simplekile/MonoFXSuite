"""Hair shells, D2: the panel's Shells section (`shells_panel.ShellsMixin`, `ui_shells`)."""
from __future__ import annotations

import pytest

from tools.fx.grooming import cap_tool, config
from tools.fx.grooming import controller as ctl
from tools.fx.grooming.model import GroomData

from test_grooming_controller import FakeAdapter, RecordingView, app, prefs  # noqa: F401  (pytest fixtures)

KEYS = [[0.0, 23.0], [6.0, 18.0], [12.0, 15.0], [18.0, 41.0]]


class ShellAdapter(FakeAdapter):
    """FakeAdapter + grooming_shells' writes, each one step."""

    def __init__(self) -> None:
        super().__init__()
        data = self.read_data(self.node)
        cap = data.add_cap([0.0, 1.7, 0.0], KEYS, "Cap")
        data.bind_lock(data.locks[0].id, cap.id, [[0, [0.2, 0.2], 1.0]])
        data.add_sheet([[-1, 0, 0], [0, 0, 0], [1, 0, 0]], [[-1, -1, 0], [0, -1, 0], [1, -1, 0]], name="Back")
        self.text = data.to_json()

    def unit_cm(self, node) -> float:
        return 100.0

    def _go(self, step, fn):
        data = self.read_data(self.node)
        out = fn(data)
        self.write_data(self.node, data, config.UNDO_SHELL[step])
        return out

    def rename_shell(self, node, sid, name):
        def f(d):
            d.shell(sid).name = name
            return {"message": f"renamed {name}"}
        return self._go("rename", f)

    def duplicate_shell(self, node, sid):
        return self._go("duplicate", lambda d: {"message": d.duplicate_shell(sid).name + " made"})

    def mirror_shell(self, node, sid):
        return self._go("mirror", lambda d: {"message": d.mirror_shell(sid).name + " made"})

    def delete_shell(self, node, sid):
        return self._go("delete", lambda d: {"message": f"deleted {len(d.delete_shell(sid))}"})


@pytest.fixture(autouse=True)
def _view_state():
    cap_tool.VIEW.__init__()
    yield
    cap_tool.VIEW.__init__()


class ShellView(RecordingView):
    def __init__(self) -> None:
        super().__init__()
        self.shells = None

    def show_shells(self, rows, props=None):
        self.shells = (rows, props)


def _ctl():
    a, v = ShellAdapter(), ShellView()
    c = ctl.GroomController(a, v)
    c.set_node(a.node)
    return a, v, c


def test_refresh_shows_the_rows_and_a_picked_caps_properties():
    a, v, c = _ctl()
    rows, props = v.shells
    assert [r["name"] for r in rows] == ["Cap", "Back"] and rows[0]["locks"] == 1 and props == []
    c.shell_pick(rows[0]["id"])
    rows, props = v.shells
    assert rows[0]["picked"] and ("Key 4", "18 cm, 41 mm") in props
    c.shell_pick(rows[0]["id"])
    assert v.shells[1] == [] and not a.writes            # picking is view state: nothing written


def test_eye_and_layer_step_are_view_state():
    a, v, c = _ctl()
    sid = v.shells[0][0]["id"]
    c.shell_eye(sid)
    assert not v.shells[0][0]["shown"] and sid in cap_tool.VIEW.hidden
    c.shell_layer_step(sid, 2)
    assert v.shells[0][0]["layer_text"] == "+2, 10 mm" and not a.writes


def test_writes_are_one_step_each_and_delete_asks_a_second_click():
    a, v, c = _ctl()
    sid = v.shells[0][0]["id"]
    c.shell_rename(sid, "Helen cap")
    c.shell_duplicate(sid)
    c.shell_mirror(sid)
    assert a.writes == [config.UNDO_SHELL[k] for k in ("rename", "duplicate", "mirror")]
    assert [r["name"] for r in v.shells[0]][:1] == ["Helen cap"] and len(v.shells[0]) == 4
    c.shell_delete(sid)
    assert len(a.writes) == 3 and "again" in v.messages[-1][0] and "1 lock" in v.messages[-1][0]
    c.shell_delete(sid)
    assert a.writes[-1] == config.UNDO_SHELL["delete"] and len(v.shells[0]) == 3


def test_select_its_locks_selects_them_in_the_tree():
    a, v, c = _ctl()
    c.shell_select_locks(v.shells[0][0]["id"])
    assert c.selection[1] == (GroomData.from_json(a.text).locks[0].id,)


def test_add_cap_without_the_state_says_so():
    a, v, c = _ctl()
    c.shell_add_cap()
    assert "not installed" in v.messages[-1][0] and not a.writes


def test_the_section_in_the_panel(app, prefs):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from tools.fx.grooming.ui import GroomingUI

    a = ShellAdapter()
    ui = GroomingUI()
    c = ctl.GroomController(a, ui)
    ctl.bind(ui, c)
    c.set_node(a.node)
    ui.resize(900, 700)
    ui.show()
    app.processEvents()
    lst = ui._shell_rows
    assert lst.isVisible() and not ui._shell_hint.isVisible() and len(lst.rows) == 2
    h = lst._row_h()
    QTest.mouseClick(lst, Qt.MouseButton.LeftButton, pos=QPoint(lst.width() // 2, h // 2))
    app.processEvents()
    assert lst.rows[0]["picked"] and ui._shell_props.isVisible()
    QTest.mouseClick(lst, Qt.MouseButton.LeftButton, pos=QPoint(4, h // 2))   # the eye
    app.processEvents()
    assert not lst.rows[0]["shown"]
    lst.rename(0)
    lst._edit.setText("Crown cap")
    QTest.keyClick(lst._edit, Qt.Key.Key_Return)
    app.processEvents()
    assert lst.rows[0]["name"] == "Crown cap" and a.writes == [config.UNDO_SHELL["rename"]]
    lst.rename(0)
    lst._edit.setText("Other")
    QTest.keyClick(lst._edit, Qt.Key.Key_Escape)
    app.processEvents()
    assert lst.rows[0]["name"] == "Crown cap" and len(a.writes) == 1
    img = ui.grab().toImage()
    assert img.width() > 0
    ui.close()


def test_the_right_click_menu_opens_and_its_delete_asks_twice(app, prefs, monkeypatch):
    """2026-12-15: its Delete asked for an icon the table does not hold (KeyError), so the menu never opened."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QContextMenuEvent
    from PySide6.QtWidgets import QMenu

    from tools.fx.grooming import ui_shells
    from tools.fx.grooming.ui import GroomingUI

    seen: list[list[str]] = []

    class Menu(QMenu):   # exec waits for a click: read the items and pick Delete instead
        def exec(self, *_a):
            acts = [x for x in self.actions() if not x.isSeparator()]
            assert all(not x.icon().isNull() for x in acts)
            seen.append([x.text().split("\t")[0] for x in acts])
            acts[-1].trigger()

    monkeypatch.setattr(ui_shells, "QMenu", Menu)
    a = ShellAdapter()
    ui = GroomingUI()
    c = ctl.GroomController(a, ui)
    ctl.bind(ui, c)
    c.set_node(a.node)
    ui.resize(900, 700)
    ui.show()
    app.processEvents()
    lst = ui._shell_rows
    at = QPoint(lst.width() // 2, lst._row_h() // 2)
    for writes in ([], [config.UNDO_SHELL["delete"]]):
        lst.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, at, lst.mapToGlobal(at)))
        app.processEvents()
        assert a.writes == writes
    assert seen[0][:4] == ["Edit in the Shell tool", "Rename", "Duplicate", "Mirror in X"] and seen[0][-1] == "Delete"
    ui.close()


# ------------------------------------------------------------------------------------------------ L2, the Shell tool
def _loft_ctl():
    import math

    import numpy as np
    a, v, c = _ctl()
    data = GroomData.from_json(a.text)
    secs = [[[0.1 * math.sin(t) * math.sin(p), 1.6 + 0.1 * math.cos(t), -0.1 * math.sin(t) * math.cos(p)]
             for p in np.linspace(0, 2 * math.pi, 10, endpoint=False)] for t in np.linspace(0.4, 1.0, 4)]
    sh = data.add_loft(secs, True, [0.0, 1.7, 0.0], "cap", "Loft", mirror=True)
    a.text = data.to_json()

    def set_mirror(node, sid, on):
        def f(d):
            d.shell(sid).mirror = on
            return {"message": f"Mirror X {'on' if on else 'off'}"}
        return a._go("mirror_x", f)

    def make_symmetric(node, sid, side):
        return a._go("symmetric", lambda d: {"message": f"made symmetric, {side}"})

    a.set_mirror, a.make_symmetric = set_mirror, make_symmetric
    c.refresh() if hasattr(c, "refresh") else None
    return a, v, c, sh.id


def test_a_loft_row_shows_mirror_x_and_its_strip_and_properties():
    a, v, c, sid = _loft_ctl()
    c.shell_pick(sid)
    rows, props = v.shells
    row = next(r for r in rows if r["id"] == sid)
    assert row["mirror"] and row["picked"]
    strip = c.shell_strip()
    assert strip["mirror"] and strip["grid"] == "4 rings, 10 points and the apex" and strip["uneven"] == 0
    got = dict(props)
    assert got["Grid"] == "4 rings, 10 points and the apex" and got["Mirror X"] == "on"
    assert not any("\u00b7" in f"{k}{x}" for k, x in props)


def test_mirror_x_and_make_symmetric_are_one_step_each():
    a, v, c, sid = _loft_ctl()
    c.shell_mirror_x(sid)
    c.shell_symmetric(sid, "right to left")
    assert a.writes[-2:] == [config.UNDO_SHELL["mirror_x"], config.UNDO_SHELL["symmetric"]]
    assert not GroomData.from_json(a.text).shell(sid).mirror


def test_add_sheet_enters_the_shell_tool_for_a_sheet():
    a, v, c = _ctl()
    got = {}
    from types import SimpleNamespace
    a.points_state = SimpleNamespace(enter_shell=lambda node, sid, start: got.update(sid=sid, start=start),
                                     shell_tool_on=lambda node: True)
    c.shell_add_sheet()
    assert got == {"sid": None, "start": "sheet"} and not a.writes
