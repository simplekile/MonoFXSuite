"""A5 look B (t128): Houdini's own theme colours with the A5 guards, Properties as Houdini folder tabs, the strands
count and grows-hair icon on the lock rows, and tight mode under 320 px."""
from __future__ import annotations

import types

import pytest

from tools.fx.grooming import theme_tokens as TT

pytest.importorskip("PySide6")

from test_grooming_effects_panel import _panel, app, prefs  # noqa: E402,F401

# Two themes of the shape Houdini 22 sets (pluto_<role>), one dark and one light whose label, meta and checked
# colours read under the guards' ratios before they are guarded.
DARK = {"bg": "#3a3a3a", "fg": "#e0e0e0", "label": "#5a5a5a", "field": "#2a2a2a", "viewSurface": "#333333",
        "highlightSurface": "#4a5a7a", "primary": "#ffaa33", "button": "#4a4a4a", "checkedBase": "#303030",
        "checkedFg": "#353535", "checkedSurface": "#4a4a4a", "checkedSurfaceFg": "#505050",
        "hcs_ThemeAmber": "#3a3a30"}
LIGHT = {"bg": "#d8d8d8", "fg": "#202020", "label": "#b0b0b0", "field": "#f0f0f0", "viewSurface": "#e4e4e4",
         "highlightSurface": "#8fb0ec", "primary": "#e8e8e8", "button": "#c8c8c8"}


@pytest.mark.parametrize("roles", [DARK, LIGHT], ids=["dark", "light"])
def test_derive_keeps_the_a5_guards(roles) -> None:
    t = TT.derive(roles)
    rows = [t["view"], t["viewAlt"], t["bg"]]
    assert all(TT.ratio(t["inactive"], b) >= 4.5 for b in rows)
    assert all(TT.ratio(t["pick"], b) >= 3.0 for b in (t["sel"], t["view"], t["viewAlt"]))
    assert all(TT.ratio(t["chev"], b) >= 3.0 for b in (t["view"], t["viewAlt"], t["sel"]))
    assert TT.ratio(t["placeholder"], t["field"]) >= 4.5
    assert all(TT.ratio(t["meta"], b) >= 4.5 for b in (t["bg"], t["view"], t["viewAlt"], t["surface"]))
    assert all(TT.ratio(t["label"], b) >= 4.5 for b in (t["bg"], t["surface"]))
    assert TT.ratio(t["headerFg"], t["header"]) >= 4.5
    assert TT.ratio(t["checkedFg"], t["checkedBase"]) >= 3.0
    assert TT.ratio(t["mark"], t["sel"]) >= 3.0
    assert t["light"] == ("1" if roles is LIGHT else "")
    if roles is DARK:
        assert TT.ratio(t["checkedSurfaceFg"], t["checkedSurface"]) >= 4.5
        assert all(TT.ratio(t["st_warn"], b) >= 3.0 for b in (t["bg"], t["view"], t["sel"]))
    # every palette name the panel paints with gets a colour
    assert set(TT.palette(t)) <= set(TT.PALETTE_NAMES)
    # t174 live check: a stack row's checkbox reads 3:1 on every row background, the selection too
    pal = TT.palette(t)
    rows = [t["view"], t["hover"], t["viewAlt"], t["sel"], pal["SELECTED_HOVER"]]
    assert all(TT.ratio(pal[k], b) >= 3.0 for k in ("CHECK_EDGE", "CHECK_FILL") for b in rows)


def test_stack_checkbox_on_houdinis_amber_selection() -> None:
    """t174 live check (Houdini 22's default theme, measured in the window): the selection is #755400 and fieldButton
    #474e62; the unticked box's outline in fieldButton read 1.19:1 there and 1.6:1 on a row."""
    t = TT.derive(dict(DARK, highlightSurface="#755400", viewSurface="#2f2f2f", fieldButton="#474e62"))
    pal = TT.palette(t)
    assert t["sel"] == "#755400"
    for b in (t["view"], t["sel"], pal["SELECTED_HOVER"]):
        assert TT.ratio(pal["CHECK_EDGE"], b) >= 3.0 and TT.ratio(pal["CHECK_FILL"], b) >= 3.0


def test_apply_rebinds_the_palette_names_and_restores_them() -> None:
    mod = types.ModuleType("fake_palette")
    mod.BG_APP, mod.TEXT_PRIMARY, mod.OTHER = "#111111", "#eeeeee", "keep"
    try:
        assert TT.apply([mod], TT.derive(DARK))
        assert TT.current() is not None
        assert mod.BG_APP == TT.palette(TT.current())["BG_APP"] and mod.OTHER == "keep"
        assert TT.fonts(TT.current())[0] == "Source Sans Pro"
    finally:
        TT.restore([mod])
    assert (mod.BG_APP, mod.TEXT_PRIMARY) == ("#111111", "#eeeeee") and TT.current() is None
    assert TT.fonts(None) == ("Inter", "Consolas")


def test_outside_houdini_nothing_changes(app) -> None:  # noqa: F811
    assert TT.read_pluto(app) is None
    assert TT.on_theme_change(lambda: None) is None


def test_the_panel_takes_houdinis_theme_and_gives_it_back(app, prefs) -> None:  # noqa: F811
    from PySide6.QtGui import QColor
    from tools.fx.grooming import ui as U
    before = U.TEXT_PRIMARY
    for k, v in DARK.items():
        app.setProperty("pluto_" + k, QColor(v))
    try:
        adapter, ui, c = _panel(app)
        try:
            assert TT.current() is not None and U.TEXT_PRIMARY != before
            assert "Source Sans Pro" in ui.styleSheet()   # Houdini's own fonts come with its colours
        finally:
            ui.close()
    finally:
        for k in DARK:
            app.setProperty("pluto_" + k, None)
        U.apply_theme()
    assert TT.current() is None and U.TEXT_PRIMARY == before


def test_properties_are_folder_tabs_one_shown_and_remembered(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming import controller as ctl
    from tools.fx.grooming import ui as U
    adapter, ui, c = _panel(app)
    try:
        c.pick_cell(ctl.SEL_LOCKS, 1, "skin")
        app.processEvents()
        tabs = ui._props_tabs
        assert tabs is not None and list(tabs.buttons) == ["settings", "measured", "effects", "shading"]   # v14: no Advanced; t177 Shading
        assert tabs.buttons["settings"].isChecked()
        shown = [k for k, w in ui._props_pages.items() if w.isVisible()]
        assert shown == ["settings"]
        tabs.buttons["measured"].click()
        app.processEvents()
        assert [k for k, w in ui._props_pages.items() if w.isVisible()] == ["measured"]
        assert U.load_prefs().get(U.PREF_PROPS_TAB) == "measured"
        assert "props_tab" not in repr(vars(adapter.read_data(adapter.node)))   # view state, never in groom_data
        # another lock, and a new panel, open on the same tab
        c.pick_cell(ctl.SEL_LOCKS, 2, "skin")
        app.processEvents()
        assert ui._props_tabs.buttons["measured"].isChecked()
        assert [k for k, w in ui._props_pages.items() if w.isVisible()] == ["measured"]
    finally:
        ui.close()
    adapter2, ui2, c2 = _panel(app)
    try:
        c2.pick_cell(ctl.SEL_LOCKS, 1, "skin")
        app.processEvents()
        assert ui2._props_tabs.buttons["measured"].isChecked()
    finally:
        ui2.close()
        U.save_prefs({})


def test_lock_rows_show_strands_and_whether_they_grow_hair(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming import ui as U
    adapter, ui, c = _panel(app)
    try:
        row = ui._rows[("locks", 1)].data(U.COL_NAME, U.ROLE_ROW)
        if row.get("strands") is not None:
            assert U._RowDelegate.parts(row)[0][0] == f"{row['strands']:,}"
        assert U._RowDelegate.grows(row) is True
        assert U._RowDelegate.grows(dict(row, excluded=True)) is False
        assert "Grows hair" in ui._rows[("locks", 1)].toolTip(U.COL_STATUS)
    finally:
        ui.close()


def test_v12_excluded_lock_says_so_and_the_word_includes_it(app, prefs) -> None:  # noqa: F811
    """v11 pick A / v12: no activation icon; an excluded lock shows "–" strands and the word "excluded" (a click
    on the status cell includes it again), a lock that grows nothing says "empty" in WARN."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from tools.fx.grooming import ui as U
    adapter, ui, c = _panel(app)
    try:
        row = dict(ui._rows[("locks", 1)].data(U.COL_NAME, U.ROLE_ROW))
        texts = [t for t, _c in U._RowDelegate.parts(dict(row, excluded=True, strands=900))]
        assert texts[0] == "–" and U.EXCLUDED_WORD in texts
        empty = U._RowDelegate.parts(dict(row, excluded=False, strands=0, pending=False))
        assert empty[0] == ("empty", U.WARN) and empty[1][0] == U.SP.WARN_ICON
        assert not U._RowDelegate.empty(dict(row, strands=0, pending=True))   # catching up: not yet known
        c.set_excluded([1], True)
        app.processEvents()
        item = ui._rows[("locks", 1)]
        assert "to include it again" in item.toolTip(U.COL_STATUS)
        tree = ui._tree
        rect = tree.visualItemRect(item)
        x = tree.header().sectionViewportPosition(U.COL_STATUS) + tree.columnWidth(U.COL_STATUS) // 2
        QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(x, rect.center().y()))
        app.processEvents()
        assert not adapter.read_data(adapter.node).lock(1).excluded
    finally:
        ui.close()


def test_tight_mode_under_320_px(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming import ui as U
    adapter, ui, c = _panel(app, width=1100, scale=1.0)
    try:
        assert not ui._tight
        ui.resize(300, 900)
        app.processEvents()
        assert ui._tight
        assert ui._tree.indentation() == ui.z.px(U.TIGHT_INDENT)
        assert ui._more_action.isVisible()
        assert not any(ui._menus[n]._monofx_action.isVisible() for n in ("Locks", "Effects", "Help"))
        row = ui._rows[("locks", 1)].data(U.COL_NAME, U.ROLE_ROW)
        assert all(t == U.SP.WARN_ICON for t, _c in U._RowDelegate.parts(row, tight=True))
        group = next(it for k, it in ui._rows.items() if k[0] == "group")
        assert " lock" in group.toolTip(U.COL_NAME)   # the counts moved to the name's tooltip
        ui.resize(1100, 900)
        app.processEvents()
        assert not ui._tight and not ui._more_action.isVisible()
        assert all(ui._menus[n]._monofx_action.isVisible() for n in ("Locks", "Effects", "Help"))
    finally:
        ui.close()


def test_role_sizes_hold_when_houdini_renames_the_panel(app, prefs) -> None:  # noqa: F811
    """GUI Houdini renames a Python panel's root widget "QT_Feel" (t128 probe): the sheet is scoped by a property, so
    the labels keep their role sizes (an objectName scope left every label at Houdini's 12 px)."""
    from PySide6.QtWidgets import QLabel
    from tools.fx.grooming import ui as U
    adapter, ui, c = _panel(app, width=1100, scale=1.0)
    try:
        assert "#GroomingWindow" not in ui.styleSheet() and U.ROOT in ui.styleSheet()
        ui.setObjectName("QT_Feel")
        c.pick_cell("locks", 1, "skin")
        app.processEvents()
        sizes = {}
        for lab in ui.findChildren(QLabel):
            role = lab.property("role")
            if role in ("title", "body", "small") and lab.isVisibleTo(ui):
                lab.ensurePolished()
                sizes.setdefault(role, set()).add(lab.font().pixelSize())
        assert sizes.get("title") == {ui.z.px(U.TYPE["title"][0])}
        assert sizes.get("small") == {ui.z.px(U.TYPE["small"][0])}
    finally:
        ui.close()


def test_tight_panel_fits_a_398_px_pane_at_ui_1_5(app, prefs) -> None:  # noqa: F811
    """t128 GUI: docked at 398 px at UI 1.5 (265 layout px) the panel asked 401 px (Publish beside the version field)
    and Properties scrolled sideways (setting rows with their name beside the field). Tight: both stack."""
    from PySide6.QtWidgets import QBoxLayout, QWidget
    from tools.fx.grooming import ui as U
    scale_before = U.houdini_scale
    adapter, ui, c = _panel(app, width=398, scale=1.5)
    try:
        for kind, rid, cell in (("locks", 1, "skin"), ("group", "fringe", "guide"), ("defaults", "", "skin")):
            c.pick_cell(kind, rid, cell)
            ui.set_props_tab("settings")        # a Guide cell shows the Effects tab
            app.processEvents()
            assert ui._tight
            assert ui._action_lay.direction() == QBoxLayout.Direction.TopToBottom
            rows = [r for r in ui._setting_rows.values() if r.isVisibleTo(ui)]
            assert all(isinstance(r.layout(), U.QVBoxLayout) for r in rows)
            # the rows fit the pane (the whole pane is not checked here: pytest's fonts draw boxes, wider than
            # Houdini's; with Houdini's fonts, QT_QPA_FONTDIR, Properties ask 263-275 px of the 387 there are)
            assert max(r.minimumSizeHint().width() for r in rows) <= ui._scroll.viewport().width(), kind
        c.pick_cell("locks", 1, "skin")
        app.processEvents()
        if "measured" in ui._props_pages:      # Measured: one column, wrapped (the real names scrolled it sideways)
            box = ui._props_pages["measured"].findChild(QWidget, "Measured")
            assert box.layout().columnCount() == 1
        ui.resize(1100, 900)
        app.processEvents()
        assert not ui._tight and ui._action_lay.direction() == QBoxLayout.Direction.LeftToRight
        assert all(not isinstance(r.layout(), U.QVBoxLayout) for r in ui._setting_rows.values() if r.isVisibleTo(ui))
    finally:
        ui.close()
        U.houdini_scale = scale_before


def test_v14_stack_rows_are_checkboxes_and_the_stack_line_says_whose(app, prefs) -> None:  # noqa: F811
    """v14: a density layer's / mask's on is a checkbox (the eye is for the viewport), a mask under an off layer
    says "its layer is off"; the head says where the shelf adds ("adds to <lock>, Skin"), following the selection."""
    from PySide6.QtWidgets import QApplication
    from tools.fx.grooming import controller as ctl
    from tools.fx.grooming import ui as U
    from tools.fx.grooming import ui_layers as L
    from test_grooming_layers import LayerAdapter

    adapter = LayerAdapter()
    data = adapter.read_data(None)
    off = data.add_mask("Thin", kind="density", scope="locks", locks=[3], density=0.6)
    off.on = False
    paint = data.add_mask("Paint", kind="paint", parent=off.id)
    adapter.text = data.to_json()
    ui = U.GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    try:
        c.pick_cell(ctl.SEL_LOCKS, 3, "skin")
        QApplication.processEvents()
        layer = ui._rows[(U.SEL_LAYER, off.id)]
        mask = ui._rows[(U.SEL_LAYER, paint.id)]
        assert layer.data(U.COL_EYE, U.ROLE_EYE)[0] == "check-off"
        assert mask.data(U.COL_EYE, U.ROLE_EYE)[:2] == ("check", U.FAINT)
        assert L.layer_parts(mask.data(U.COL_NAME, U.ROLE_ROW))[-1][0] == "its layer is off"
        assert L.layer_parts(layer.data(U.COL_NAME, U.ROLE_ROW))[-1][0] == "off"
        assert ui._stack_on.text() == f"adds to {data.lock(3).name}, Skin"
        c.select_locks([1])                                   # another row: the shelf adds there
        QApplication.processEvents()
        assert ui._stack_on.text().startswith(f"adds to {data.lock(1).name}")
        assert ui._strands_caps.text() == "STRANDS"
    finally:
        ui.close()


def test_v14_footer_words_last_published_and_publish_version(app, prefs) -> None:  # noqa: F811
    from tools.fx.grooming import logic
    from tools.fx.grooming import theme_tokens as TT
    from tools.fx.grooming import ui as U
    adapter, ui, c = _panel(app)
    try:
        assert logic.newest_version(["v001", "v003", "_grooming", "v002"]) == "v003"
        assert logic.newest_version([]) == ""
        ui.set_last_published("v003")
        ui.set_publish_version("v004", "")
        app.processEvents()
        assert ui._last_pub.text() == "Last published v003"
        assert ui._publish_btn.text().strip() == "Publish v004"
        ui.set_publish_warning("2 locks are hidden")
        assert ui._publish_btn.text().strip() == "Publish v004 anyway"
        ui.set_publish_warning("")
        ui._version_edit.setText("next")
        assert ui._publish_btn.text().strip() == "Publish"
        ui.set_regions_stale(True, ["a lock moved"])
        app.processEvents()
        assert ui._stale_text.text() == "Regions out of date" and not ui._stale_text.isHidden()
        assert "PUBLISH_ARMED" in TT.PALETTE_NAMES and "TEXT_ERROR" in TT.PALETTE_NAMES
        t = TT.derive({k: "#808080" for k in TT.NEEDED})
        armed = TT.palette(dict(t, st_warn="#f5b14c"))["PUBLISH_ARMED"]
        assert TT.ratio(t["primarySurfaceFg"], armed) >= 4.5
        assert TT.ratio("#ffffff", U.PUBLISH_ARMED) >= 4.5
    finally:
        ui.close()


def test_states_v02_editing_held_by_solo_and_include_in_hair(app, prefs) -> None:  # noqa: F811
    from PySide6.QtWidgets import QMenu
    from tools.fx.grooming import ui as U
    from tools.fx.grooming import ui_menus as MN
    from tools.fx.grooming import ui_spine as SPN
    from tools.fx.grooming import ui_stack as STK
    assert SPN.status_parts({"editing": True})[0][0] == "editing"
    held = STK.effect_parts({"kind": U.SEL_EFFECT, "opacity": 100, "soloed_out": True, "on": True})
    assert ("held by solo", U.TEXT_LABEL) in held
    assert all(t != "held by solo" for t, _c in STK.effect_parts({"kind": U.SEL_EFFECT, "opacity": 100,
                                                                  "soloed_out": True, "on": False}))
    adapter, ui, c = _panel(app)
    try:
        c.set_excluded([1], True)
        c.select_locks([1])
        app.processEvents()
        item = ui._rows[("locks", 1)]
        ui._tree.setCurrentItem(item)
        menu = QMenu()
        MN.lock_menu(ui, item, item.data(U.COL_NAME, U.ROLE_ROW), menu)
        texts = [a.text() for a in menu.actions()]
        assert "Include in hair" in texts and "Exclude from hair" not in texts
        next(a for a in menu.actions() if a.text() == "Include in hair").trigger()
        app.processEvents()
        assert not adapter.read_data(adapter.node).lock(1).excluded
        item = ui._rows[("locks", 1)]
        menu = QMenu()
        MN.lock_menu(ui, item, item.data(U.COL_NAME, U.ROLE_ROW), menu)
        assert "Exclude from hair" in [a.text() for a in menu.actions()]
    finally:
        ui.close()


def test_states_mixed_set_on_some_node_error_and_shot_anim(app, prefs) -> None:  # noqa: F811
    """states v02 (4): a setting set on some of the picked locks is "some" with "set on 1 of 2"; v03 (5): a node
    that can no longer be read takes the body until Show the node again reads it; v03 (6): "shot anim"."""
    from tools.fx.grooming import ui as U
    from tools.fx.grooming import ui_menubar as MBR
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1, 2])            # the fake's lock 2 sets Lock width × 0.8, lock 1 does not
        app.processEvents()
        clump = next(s for s in c.properties()["settings"] if s["key"] == "width_mult")
        assert clump["mark"] == "some" and clump["set_on"] == (1, 2)
        assert ("some", "on some of them") in c.properties()["legend"]
        row = next(r for r in ui._props_widget.findChildren(U._SettingRow) if r.key == "width_mult")
        assert row._some.text() == "set on 1 of 2" and row._reset.isHidden()

        real = c.data
        c.data = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('no point attribute "lock_id"'))
        c.poll()
        app.processEvents()
        assert ui._node_error.isVisibleTo(ui) and not ui._body.isVisibleTo(ui)
        assert ui._node_error_title.text().endswith("can no longer be read")
        c.data = real
        assert c.show_node_again()
        app.processEvents()
        assert not ui._node_error.isVisibleTo(ui) and ui._body.isVisibleTo(ui)

        ui.resize(ui.z.px(1100), ui.height())
        app.processEvents()
        MBR.set_rest_anim(ui, True, True)
        assert ui._shot_anim.isVisibleTo(ui)
        MBR.set_rest_anim(ui, False, True)
        assert not ui._shot_anim.isVisibleTo(ui)
    finally:
        ui.close()


def test_v14_cross_section_and_viewport_color_are_dropdowns(app, prefs) -> None:  # noqa: F811
    from PySide6.QtWidgets import QComboBox
    from tools.fx.grooming import ui_shade as SHD
    adapter, ui, c = _panel(app)
    try:
        c.select_locks([1])
        app.processEvents()
        combos = {b.accessibleName(): b for b in ui._props_widget.findChildren(QComboBox)}
        sec, col = combos["Section shape"], combos["Hair color"]   # t177: the Viewport color on Shading, as Hair color
        assert sec.currentText() == "Auto" and sec.itemText(sec.count() - 1).startswith("Edit in Section shape")
        assert col.currentText() == "Inherited"
        name = SHD.HAIR_PRESETS[0][0]
        fired = []
        ui._fire, real = (lambda *a: fired.append(a)), ui._fire
        col.activated.emit(col.findText(name))
        sec.activated.emit(sec.findText("Ellipse"))
        sec.activated.emit(sec.count() - 1)
        ui._fire = real
        assert fired[0] == ("set_viewport_color", SHD.HAIR_PRESETS[0][1])
        assert fired[1] == ("section_whole", "ellipse") and fired[2] == ("section_open",)
    finally:
        ui.close()


@pytest.mark.parametrize("width,scale", [(760, 1.0), (1100, 1.5)])
def test_lock_names_get_the_width_first(app, prefs, width, scale) -> None:  # noqa: F811
    """t174 (lead 105, the live check): Helen's names read "hair…k_01" at 760 px while the status column kept room for
    its widest words. The names come first; the status column never goes under its counts; a cut name keeps its end
    (whether Helen's names fit whole depends on the font: checked in the grabs and in Houdini)."""
    from tools.fx.grooming import ui as U
    scale_before = U.houdini_scale
    adapter, ui, c = _panel(app, width=width, scale=scale)
    try:
        data = adapter.read_data(adapter.node)
        for lk in data.locks:
            lk.name = f"hair_back_{lk.id:02d}"
        adapter.text = data.to_json()
        c.refresh()
        app.processEvents()
        ui._after_resize()
        app.processEvents()
        tree, head = ui._tree, ui._tree.header()
        cells = tree.itemDelegateForColumn(U.COL_STATUS)
        rows = [it.data(U.COL_NAME, U.ROLE_ROW) or {} for it in ui._rows.values()]
        floor = max(cells.count_width(r) for r in rows if r.get("kind") in (U.SEL_LOCKS, U.SEL_GROUP, U.SEL_DEFAULTS))
        assert head.sectionSize(U.COL_STATUS) >= floor   # a count is never cut
        room = tree.viewport().width() - head.sectionSize(U.COL_EYE)
        widest, need = ui._status_words(), ui._name_need()
        assert head.sectionSize(U.COL_STATUS) == max(ui.z.px(24), min(widest, max(floor, room - need)))
        assert head.sectionSize(U.COL_NAME) >= min(need, room - max(floor, ui.z.px(24))) - 2
    finally:
        ui.close()
        U.houdini_scale = scale_before


def test_dimmed_text_reads_on_houdinis_amber_selection(app, prefs) -> None:  # noqa: F811
    """The user's "Theo Houdini" (2026-12-11): in Houdini the selection is the theme's amber. A muted name (excluded,
    outside isolate) measured 2.6:1 on it: on a selected row any name or status colour under 4.5:1 is TEXT_PRIMARY."""
    from PySide6.QtGui import QColor
    from tools.fx.grooming import ui as U
    sel_before = U.SELECTED
    adapter, ui, c = _panel(app)
    U.SELECTED = "#755400"   # after the panel's build, which sets the palette
    try:
        c.set_excluded([2], True)
        app.processEvents()
        item = ui._rows[("locks", 2)]
        ui._tree.setCurrentItem(item)
        item.setSelected(True)
        app.processEvents()
        index = ui._tree.indexFromItem(item, U.COL_NAME)
        cells = ui._tree.itemDelegateForColumn(U.COL_NAME)
        assert ui._tree.row_color(index) == "#755400"
        for dim in (U.TEXT_META, U.DIM, U.TEXT_LABEL, U.FAINT):
            got = cells._readable(QColor(dim), index).name()
            assert TT.ratio(got, "#755400") >= 4.5, (dim, got)
        assert cells._readable(QColor(U.TEXT_PRIMARY), index).name() == QColor(U.TEXT_PRIMARY).name()
        other = ui._tree.indexFromItem(ui._rows[("locks", 1)], U.COL_NAME)   # not selected: as it was
        assert cells._readable(QColor(U.TEXT_META), other).name() == QColor(U.TEXT_META).name()
    finally:
        ui.close()
        U.SELECTED = sel_before
