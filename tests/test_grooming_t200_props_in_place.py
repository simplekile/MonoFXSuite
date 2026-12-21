"""P1 (t200, the lag audit t199: a Properties rebuild took 55-104 ms of each edit's refresh): a refresh that changes
the head (title, facts), the checkboxes line, a measured number, an effect's flags or a tab's count sets Properties in
place while their parts stay the same (the same fact names, measured cells and effect rows). What it shows is what a
rebuild shows: the same texts, visibility, enabled state, order, tooltips, places and Tab order."""

from __future__ import annotations

from test_grooming_controller import app, prefs  # noqa: F401  (pytest fixtures)
from test_grooming_effects_panel import _panel

from tools.fx.grooming import config
from tools.fx.grooming.logic import LockInfo


def _settle(app) -> None:
    for _ in range(4):
        app.processEvents()


def _shown(ui) -> list:
    """Everything Properties shows, in its layouts' order: each widget's kind, visibility, enabled state, texts, check,
    icon pixels, tooltip, style sheet, dynamic properties, font weight, focus policy and place in the column."""
    from PySide6.QtCore import QBuffer, QIODevice, QPoint
    from PySide6.QtWidgets import QAbstractButton, QAbstractSlider, QComboBox, QGridLayout, QLabel, QLineEdit

    root = ui._props_lay.parentWidget()

    def pixels(w) -> bytes:
        if w.icon().isNull():
            return b""
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        w.icon().pixmap(w.iconSize()).toImage().save(buf, "PNG")
        return bytes(buf.data())

    def widget(w) -> tuple:
        said: list = []
        if isinstance(w, QLabel):
            said.append(w.text())
        if isinstance(w, QAbstractButton):
            said += [w.text(), w.isChecked(), pixels(w)]
        if isinstance(w, QLineEdit):
            said += [w.text(), w.placeholderText()]
        if isinstance(w, QAbstractSlider):
            said.append(w.value())
        if isinstance(w, QComboBox):
            said += [w.currentText(), [w.itemText(i) for i in range(w.count())]]
        names = [n for n in (bytes(n).decode() for n in w.dynamicPropertyNames()) if not n.startswith("_q_")]
        at = w.mapTo(root, QPoint(0, 0))
        return (type(w).__name__, w.isVisibleTo(root), w.isEnabled(), said, w.toolTip(), w.styleSheet(),
                sorted((n, str(w.property(n))) for n in names), str(w.font().weight()), str(w.focusPolicy()),
                (at.x(), at.y(), w.width(), w.height()) if w.isVisibleTo(root) else None,   # a hidden tab: not laid out
                layout(w.layout()) if w.layout() is not None else None)

    def layout(lay) -> list:
        items = [(lay.getItemPosition(i)[:2] if isinstance(lay, QGridLayout) else (i,), lay.itemAt(i))
                 for i in range(lay.count())]
        items.sort(key=lambda x: x[0])   # a grid by cell: one placed again lists its items in another order
        out = []
        for _at, it in items:
            if it.widget() is not None:
                out.append(widget(it.widget()))
            elif it.layout() is not None:
                out.append(layout(it.layout()))
            else:
                out.append(("space", it.sizeHint().width(), it.sizeHint().height()))
        return out

    return layout(ui._props_lay)


def _tab_order(ui) -> list:
    """The widgets of Properties Tab goes through, in the panel's focus chain (shown ones that take Tab)."""
    from PySide6.QtCore import Qt

    root = ui._props_lay.parentWidget()
    out, w = [], ui.nextInFocusChain()
    while w is not ui:
        if root.isAncestorOf(w) and w.isVisibleTo(root) and w.focusPolicy() & Qt.FocusPolicy.TabFocus:
            out.append((type(w).__name__, getattr(w, "text", lambda: "")(), w.toolTip()))
        w = w.nextInFocusChain()
    return out


def _first_diff(a, b, at="") -> str:
    """Where two `_shown` results first differ (the assertion's message)."""
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        for n, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return _first_diff(x, y, f"{at}[{n}]")
        return f"{at}: {len(a)} items, then {len(b)}"
    return f"{at}: {a!r:.300} != {b!r:.300}"


def _same_as_rebuilt(app, ui) -> None:
    """What Properties show and their Tab order equal the panel's own rebuild of the same props."""
    shown, tabs = _shown(ui), _tab_order(ui)
    ui.show_properties(ui._props)   # the shown dict itself: never in place (`_settings_in_place`)
    _settle(app)
    assert not ui._in_place
    again = _shown(ui)
    assert shown == again, _first_diff(shown, again)
    assert tabs == _tab_order(ui), (tabs, _tab_order(ui))


def _infos(strands: int, length: float):
    return lambda node: [LockInfo(i, f"l{i}", "g", (0, 0, 0), length, 1.5, 0.4, 0.2, strands, 3.0)
                         for i in (1, 2, 3, 4)]


def test_a_measured_number_and_the_facts_are_set_in_place_as_a_rebuild_shows_them(app, prefs) -> None:
    """The cook after an edit measured the lock again ("changed: measured" rebuilt Properties on every write)."""
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        c.set_value("width_mult", 0.33)
        _settle(app)
        row, title = ui._setting_rows["width_mult"], ui._props_parts["title"]
        adapter.lock_infos = _infos(1234, 12.5)
        c.set_value("width_mult", 0.37)
        _settle(app)
        assert ui._in_place, ui._in_place_miss
        assert ui._setting_rows["width_mult"] is row and ui._props_parts["title"] is title
        cells = {lab.text() for lab in ui._props_parts["measured"]}
        assert "1,234" in cells, cells
        _same_as_rebuilt(app, ui)
    finally:
        ui.close()


def _effect_on(app, c, kind: str, rid, effect: str = "frizz") -> int:
    """An effect on a row, Properties back on nothing."""
    from tools.fx.grooming import controller as ctl
    c.pick_cell(kind, rid, "guide")
    eid = c.effects_add(effect)
    c.effects_set_param(eid, "value", 0.4)
    c.select(ctl.SEL_DEFAULTS)
    _settle(app)
    return eid


def test_an_effect_turned_off_sets_its_row_in_place(app, prefs) -> None:
    """The Effects tab's rows dim and say why ("changed: effects_here" rebuilt)."""
    adapter, ui, c = _panel(app)
    try:
        _effect_on(app, c, "locks", 1)
        c.select_locks([1])
        _settle(app)
        here = ui._props["effects_here"]
        runs = next(r for r in here if r["runs"])
        button, why, _value = ui._props_parts["effects"][here.index(runs)]
        assert c.effects_toggle(runs["id"])
        _settle(app)
        assert ui._in_place, ui._in_place_miss
        assert ui._props_parts["effects"][here.index(runs)][:2] == (button, why)
        assert why.text() == "off" and "62626c" in button.styleSheet().lower()
        _same_as_rebuilt(app, ui)
    finally:
        ui.close()


def test_a_first_edit_sets_the_settings_count_and_the_more_line_in_place(app, prefs) -> None:
    """Main's in-place refresh left "Settings" without "1 set" and More without "(1 set here)" until a rebuild."""
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        _settle(app)
        more = next(s["key"] for s in ui._props["settings"] if s.get("section") == "more")
        tab = ui._props_tabs.buttons["settings"]
        assert tab.text() == "Settings"
        c.set_value(more, float(ui._setting_rows[more]._spec["range"][1]))
        _settle(app)
        assert ui._in_place, ui._in_place_miss
        assert ui._props_tabs.buttons["settings"] is tab and tab.text() == "Settings  1 set"
        assert ui._props_parts["more"].text().endswith("(1 set here)")
        _same_as_rebuilt(app, ui)
    finally:
        ui.close()


def _box(line, start: str):
    from PySide6.QtWidgets import QCheckBox
    return next(b for b in line.findChildren(QCheckBox) if b.text().startswith(start))


def test_a_flag_makes_the_checkboxes_line_again_in_its_place(app, prefs) -> None:
    """Flip root (or Exclude, an eye of the group): the line's boxes act on the state they were made for, so the line is
    made again where it was, in the same Tab order; the rest stays."""
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        _settle(app)
        line, row = ui._props_parts["state"], ui._setting_rows["width_mult"]
        at = ui._props_lay.indexOf(line)
        assert c.set_root_flip([1], True)
        _settle(app)
        assert ui._in_place, ui._in_place_miss
        new = ui._props_parts["state"]
        assert new is not line and ui._props_lay.indexOf(new) == at and ui._setting_rows["width_mult"] is row
        flip = _box(new, "Flip root")
        assert flip.isChecked() and flip.isVisible()
        _same_as_rebuilt(app, ui)
        _box(ui._props_parts["state"], "Flip root").click()            # the new box flips the root back
        _settle(app)
        assert not next(lk for lk in c.data().locks if lk.id == 1).root_flip
    finally:
        ui.close()


def test_the_selection_hidden_adds_a_fact_in_place(app, prefs) -> None:
    """Its eye off adds "Viewport: hidden" to the facts: they alone are made again (t157; Properties were)."""
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        _settle(app)
        row = ui._setting_rows["width_mult"]
        assert c.set_visible("locks", [1], False)
        _settle(app)
        assert ui._in_place, ui._in_place_miss
        assert ui._setting_rows["width_mult"] is row
        assert "Viewport" in [d[0] for d in ui._props["details"]]
        assert _box(ui._props_parts["state"], "Hide ").isChecked()
        _same_as_rebuilt(app, ui)
    finally:
        ui.close()


def test_the_line_with_the_focus_is_rebuilt_as_before(app, prefs) -> None:
    """A box of the line has the keyboard focus (its click flipped the root): Properties are built again, as before."""
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        _settle(app)
        ui.activateWindow()
        flip = _box(ui._props_parts["state"], "Flip root")
        flip.setFocus()
        _settle(app)
        if not flip.hasFocus():   # a platform that gives no focus offscreen: nothing to check here
            return
        row = ui._setting_rows["width_mult"]
        assert c.set_root_flip([1], True)
        _settle(app)
        assert not ui._in_place and ui._in_place_miss == "changed: state, with the focus on its line"
        assert ui._setting_rows["width_mult"] is not row
    finally:
        ui.close()


def test_another_lock_with_the_same_rows_is_shown_in_place_as_a_rebuild_shows_it(app, prefs) -> None:
    """A pick of another lock whose Properties have the same parts (t199 row 5: a tree pick rebuilt them); lock 1's
    Reset shape (its shape edited) leaves the line with lock 2, and the Effects tab says lock 2's name."""
    from tools.fx.grooming import controller as ctl
    adapter, ui, c = _panel(app)
    try:
        _effect_on(app, c, ctl.SEL_DEFAULTS, "")
        c.select_locks([1])
        _settle(app)
        row = ui._setting_rows["width_mult"]
        assert ui._props["state"]["reset_ids"] == [1]
        c.select_locks([2])
        _settle(app)
        assert ui._in_place, ui._in_place_miss
        assert ui._setting_rows["width_mult"] is row and ui._props_parts["title"].text() == "fringe_02"
        boxes = ui._props_parts["state"].layout().itemAt(0).widget()._buttons
        assert "Reset shape" not in [b.text().strip() for b in boxes]
        _same_as_rebuilt(app, ui)
        c.select(ctl.SEL_GROUP, ("fringe",))                          # a group: other parts, built again
        _settle(app)
        assert not ui._in_place and "kind" in ui._in_place_miss
    finally:
        ui.close()


def test_a_tool_switch_sets_the_line_in_place(app, prefs) -> None:
    """Edit points on / off changes the line's state (Reset shape hides while it is on): "changed: state" rebuilt."""
    from tools.fx.grooming import spine as S
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        _settle(app)
        row = ui._setting_rows["width_mult"]
        c.set_tool(S.TOOL_POINTS)
        _settle(app)
        assert c.tool_now() == S.TOOL_POINTS
        assert ui._in_place, ui._in_place_miss
        assert ui._setting_rows["width_mult"] is row
        _same_as_rebuilt(app, ui)
    finally:
        ui.close()


def test_a_lock_with_an_effect_of_its_own_builds_the_effects_tab_again(app, prefs) -> None:
    """The effects a lock has are the Effects tab's shape: a lock with one of its own, then one without, builds again."""
    adapter, ui, c = _panel(app)
    try:
        _effect_on(app, c, "locks", 1)
        c.select_locks([1])
        _settle(app)
        assert ui._props.get("effects_here")
        c.select_locks([2])
        _settle(app)
        assert not ui._in_place
    finally:
        ui.close()


def test_a_tree_pick_set_in_place_draws_properties_whole_inside_the_pick(app, prefs) -> None:
    """t180's check on a pick that goes in place (and makes the checkboxes line again): what a paint inside the pick
    (Houdini's calls from spine_follow) would show is the finished column, every widget in its place (main's rebuild
    drew the checkboxes and the folder tabs in their old columns there, and the page 1 px short)."""
    from tools.fx.grooming import controller as ctl
    from test_grooming_layers import _qt_panel
    from test_grooming_tree_select_all import _click

    adapter, ui, c, ids = _qt_panel(app)
    try:
        _click(app, ui, ui._rows[(ctl.SEL_LOCKS, 1)])
        line = ui._props_parts["state"]
        seen = []
        follow = c.spine_follow

        def spy(*a, **k):
            seen.append(_shown(ui))
            return follow(*a, **k)

        c.spine_follow = spy
        _click(app, ui, ui._rows[(ctl.SEL_LOCKS, 2)])
        c.spine_follow = follow
        assert c.selection == (ctl.SEL_LOCKS, (2,)) and ui._in_place, ui._in_place_miss
        assert ui._props_parts["state"] is not line                   # another lock: its line made again
        assert seen, "the pick did not reach spine_follow"
        after = _shown(ui)
        assert seen[0] == after, _first_diff(seen[0], after)
        _same_as_rebuilt(app, ui)
    finally:
        ui.close()
