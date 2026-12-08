"""t128 A5 GUI p12: docked in Houdini, a press in the panel ends with Houdini's own setFocus on the panel's root
widget a few ms after Qt gave the clicked widget the focus, so F2 / typed names / Del went to Houdini's hotkeys. The
root hands the focus back to the widget that took it on that press (`GroomingUI._focus_back`)."""
from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")

from test_grooming_effects_panel import _panel, app, prefs  # noqa: E402,F401


def _settle(app, n=6):  # noqa: F811
    for _ in range(n):
        app.processEvents()


def test_a_press_that_houdini_refocuses_on_the_root_keeps_the_tree(app, prefs) -> None:  # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    _adapter, ui, _c = _panel(app)
    try:
        ui.activateWindow()
        ui._tree.setFocus(Qt.FocusReason.MouseFocusReason)     # Qt, on the press
        _settle(app)
        ui.setFocus(Qt.FocusReason.MouseFocusReason)           # Houdini's pane, a few ms later
        _settle(app)
        if QApplication.focusWidget() is None:
            pytest.skip("this platform gives no widget focus offscreen")
        assert QApplication.focusWidget() is ui._tree
    finally:
        ui.close()


def test_the_root_keeps_the_focus_when_no_child_just_took_it(app, prefs) -> None:  # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    _adapter, ui, _c = _panel(app)
    try:
        ui.activateWindow()
        ui._tree.setFocus(Qt.FocusReason.MouseFocusReason)
        _settle(app)
        if QApplication.focusWidget() is None:
            pytest.skip("this platform gives no widget focus offscreen")
        ui._child_focus = (ui._tree, time.perf_counter() - 1.0)   # taken long before: not this press
        ui.setFocus(Qt.FocusReason.OtherFocusReason)
        _settle(app)
        assert QApplication.focusWidget() is ui
    finally:
        ui.close()
