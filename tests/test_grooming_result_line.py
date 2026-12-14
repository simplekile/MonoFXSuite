"""The action bar's result line (W8 L4): beside the buttons it takes the free width, and is cut only when two lines
of that width do not hold it, the whole text then in the tooltip. Offscreen Qt with a fake adapter."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_grooming_bones_panel import app, panel  # noqa: E402,F401

def _resize(app, ui, width) -> None:
    ui.resize(width, 820)
    for _ in range(3):
        app.processEvents()


def _words(label, px: float) -> str:
    """A message about `px` wide in the label's own font (offscreen may have no real one)."""
    text = "locks kept their settings"
    while label.fontMetrics().horizontalAdvance(text) < px:
        text += " and their names"
    return text


def test_wide_the_line_takes_the_free_width(panel, app) -> None:
    _adapter, ui, _c = panel
    _resize(app, ui, 1600)
    label, row = ui._message_label, ui._groom_lay
    free = row.geometry().width() - ui._detect_btn.width() - ui._split_btn.width()
    text = _words(label, free * 1.3)          # two lines of the free width hold it, two of half of it do not
    ui.set_message(text)
    app.processEvents()
    assert label.width() >= free - 4 * row.spacing()
    assert label.text() == text and label.toolTip() == ""


def test_the_text_is_fitted_again_when_the_room_changes(panel, app) -> None:
    _adapter, ui, _c = panel
    _resize(app, ui, 400)
    label = ui._message_label
    text = _words(label, label.width() * 2.6)
    ui.set_message(text)
    app.processEvents()
    narrow = label.text()
    assert narrow.endswith("\u2026") and label.toolTip() == text and ui.message() == text
    _resize(app, ui, 2400)
    assert label.text() == text and label.toolTip() == ""
    _resize(app, ui, 400)
    assert label.text() == narrow
