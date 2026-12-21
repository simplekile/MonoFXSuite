"""W1 of v0.3's fix round: the panel's menu bar and the Rest | Anim switch (P1 B, board B of t115; note 52 mockup A).

The menu bar holds what the old top, view and tool rows held in words: File (Detect locks, Update regions, Fit to the new scalp (W2C note 37), Publish,
settings, Dock), Tools (the four tools, their keys), Display (what each lock draws, Color by, Isolate, X-ray and the
overlays of note 56: Scalp, Source mesh; Scalp grid, W2C notes 33 / 36), Locks (the selected rows' own menu: the same as a right click), Effects
(add a layer, the Effects tab) and Help. The tools themselves are run from the viewport now (the operation toolbar of
the viewer state, `points_keys.TOOLBAR`): the panel no longer has the Tool bar row or the Edit points strip.

Rest | Anim (mockup A, the user's pick 2026-12-05): two words on the top bar beside the Hair display, the state that is
on filled. Anim is greyed while no animated hair mesh is wired in, its tooltip says why.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu, QMenuBar, QSizePolicy, QToolButton, QWidget, QHBoxLayout

from tools.fx.grooming import config
from tools.fx.grooming import spine as S

SOURCE_LABELS = {"off": "Off", "wired": "As wired", "carried": "Carried by edits"}
SOURCE_TIPS = {
    "off": "No source mesh",
    "wired": "The hair mesh wired into input 2, as modelled",
    "carried": "The hair mesh with each edited lock's piece carried on its edited spine",
}
TOOL_MENU = ((S.TOOL_SELECT, "Select", ""), (S.TOOL_POINTS, "Edit points", "Enter"),
             (S.TOOL_DRAW, "Draw lock", "L"), (S.TOOL_PAINT, "Paint", "B"))
ANIM_TIP = ("Anim: the hair follows the animated hair mesh wired into input 3 (Point Deform), as in the shot; each"
            " edit deforms it again. Edit points, Draw lock and Paint go back to Rest when they start")
REST_TIP = "Rest: the groom as modelled, edits are fast"
NO_ANIM_TIP = "Anim needs an animated hair mesh wired into input 3"


def _ui():
    from tools.fx.grooming import ui as U
    return U


def _act(menu: QMenu, text: str, key: str = "", fn=None, checkable: bool = False, checked: bool = False,
         enabled: bool = True, tip: str = ""):
    act = menu.addAction(text + (f"\t{key}" if key else ""))
    act.setCheckable(checkable)
    if checkable:
        act.setChecked(bool(checked))
    act.setEnabled(bool(enabled))
    if tip:
        act.setToolTip(tip)
    if fn is not None:
        act.triggered.connect(fn)
    return act


def build_menu_bar(ui) -> QMenuBar:
    """The menu bar of the top row. Each menu is filled when it opens, from the panel as it is then."""
    bar = QMenuBar()
    bar.setObjectName("MenuBar")
    bar.setNativeMenuBar(False)
    bar.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
    menus = {}
    for name, fill in (("File", _fill_file), ("Tools", _fill_tools), ("Display", _fill_display),
                       ("Locks", _fill_locks), ("Effects", _fill_effects), ("Help", _fill_help)):
        menu = ui._menu()
        menu.setTitle(name)
        menu.setToolTipsVisible(True)
        menu.aboutToShow.connect(lambda m=menu, f=fill: (m.clear(), f(ui, m)))
        menus[name] = menu
        menu._monofx_action = bar.addMenu(menu)
    # A5 look B, tight (under 320 px of layout width): the last menus sit behind "…" (`set_tight`)
    more = ui._menu()
    more.setTitle("…")
    more.setToolTip("More menus")
    more.menuAction().setToolTip("More menus")
    fills = {"Locks": _fill_locks, "Effects": _fill_effects, "Help": _fill_help}
    for name in TIGHT_MORE:   # their own submenus: a QMenu's action is one, hiding it on the bar hid it here too
        sub = ui._menu()
        sub.setTitle(name)
        sub.setToolTipsVisible(True)
        sub.aboutToShow.connect(lambda m=sub, f=fills[name]: (m.clear(), f(ui, m)))
        more.addMenu(sub)
    ui._more_action = bar.addMenu(more)
    ui._more_action.setVisible(False)
    ui._menus = menus
    return bar


TIGHT_MORE = ("Locks", "Effects", "Help")   # behind "…" in tight mode


def set_tight(ui, tight: bool) -> None:
    """Tight: Locks, Effects and Help go behind "…" (a menu of the three); else each on the bar."""
    menus = getattr(ui, "_menus", None)
    if not menus:
        return
    for name in TIGHT_MORE:
        menus[name]._monofx_action.setVisible(not tight)
    ui._more_action.setVisible(bool(tight))


def fill(ui, name: str) -> QMenu:
    """The menu `name` as it shows now (tests, grabs)."""
    menu = ui._menus[name]
    menu.clear()
    {"File": _fill_file, "Tools": _fill_tools, "Display": _fill_display, "Locks": _fill_locks,
     "Effects": _fill_effects, "Help": _fill_help}[name](ui, menu)
    return menu


def _fill_file(ui, m: QMenu) -> None:
    _act(m, "Detect locks", fn=lambda: ui._fire("detect"),
         tip="Find the locks in the hair mesh again; each keeps its id and settings")
    _act(m, "Update regions", fn=lambda: ui._fire("split_regions"),
         tip="Give each lock its growth region on the skin again")
    note = ui._ask("scalp_note") or ""
    _act(m, "Fit to the new scalp", fn=lambda: ui._fire("fit_new_scalp"), enabled=bool(note),
         tip=note or "The scalp is the one Update regions saw: nothing to fit")
    m.addSeparator()
    if ui._in_shot_btn.isVisibleTo(ui):         # a shot's node: what the bottom bar shows there
        _act(m, "Open in Shot", fn=lambda: ui._fire("open_in_shot"), tip=ui._in_shot_btn.toolTip())
    else:
        _act(m, "Publish", fn=lambda: ui._fire("publish", ui._version_edit.text()),
             tip="04_grooming/publish/vNNN: every lock, hidden or not; never overwrites")
    m.addSeparator()
    m.addMenu(ui._settings_menus["font"])
    m.addMenu(ui._settings_menus["xray"])
    m.addMenu(ui._settings_menus["others"])
    if "measure" in ui._settings_menus:        # t165
        m.addMenu(ui._settings_menus["measure"])
    _act(m, "Node settings and undo cache…", fn=lambda: ui.show_settings(ui._ask("settings_info") or {}))
    if not ui._docked:
        m.addSeparator()
        _act(m, "Dock", fn=lambda: ui._fire("dock"), tip="Put the panel in a Houdini pane tab")


def _fill_tools(ui, m: QMenu) -> None:
    cells = {c["id"]: c for c in (getattr(ui, "_tool_state", (None, None))[0] or [])}
    for tool, label, key in TOOL_MENU:
        c = cells.get(tool, {})
        _act(m, label, key, fn=lambda _c=False, t=tool: ui._fire("set_tool", t), checkable=True,
             checked=bool(c.get("on")), enabled=not c.get("dim"), tip=c.get("tip", ""))
    from tools.fx.grooming import ui_shells as SHL
    m.addSeparator()     # SHELLS is hidden until a node has one: the first is made from here
    _act(m, "Add cap", fn=lambda: ui._fire("shell_add_cap"), tip=SHL.ADD_CAP_TIP)
    _act(m, "Add sheet", fn=lambda: ui._fire("shell_add_sheet"), tip=SHL.ADD_SHEET_TIP)


def _fill_display(ui, m: QMenu) -> None:
    U = _ui()
    combo = ui._display_combo
    for i in range(combo.count()):
        mode = combo.itemData(i)
        _act(m, combo.itemText(i), fn=lambda _c=False, d=mode: ui._fire("set_display", d, None), checkable=True,
             checked=i == combo.currentIndex())
    colors = m.addMenu("Color by")
    cc = ui._color_combo
    for i in range(cc.count()):
        _act(colors, cc.itemText(i).replace("Color by ", "").capitalize(),
             fn=lambda _c=False, d=cc.itemData(i): ui._fire("set_display", None, d), checkable=True,
             checked=i == cc.currentIndex())
    m.addSeparator()
    _act(m, "Isolate", "I", fn=lambda: ui._fire("isolate"), checkable=True, checked=ui._isolate_btn.isChecked())
    _act(m, "X-ray", "X", fn=lambda: ui._fire("xray"), checkable=True, checked=ui._xray_toggle.isChecked())
    from tools.fx.grooming import ui_bones as BN
    BN.menu_action(ui, m, _act)   # v0.4 W3: Display > Bones (the view bar's bone toggle)
    shade = getattr(ui, "_shade", None)
    if shade is not None:   # t166 Quick shade (the view bar's Shade toggle)
        _act(m, "Shade", fn=lambda on: ui._fire("set_shade", bool(on)), checkable=True,
             checked=shade["button"].isChecked(), tip="Every lock as strands in the hair look (view only)")
    m.addSeparator()
    o = getattr(ui, "_overlays", {"scalp": False, "source": "off"})
    _act(m, "Scalp", fn=lambda on: ui._fire("set_overlay", "scalp", on), checkable=True, checked=o["scalp"],
         tip="The scalp, light grey and shaded, under the groom (view only)")
    src = m.addMenu("Source mesh")
    src.setToolTipsVisible(True)
    for key, label in SOURCE_LABELS.items():
        _act(src, label, fn=lambda _c=False, k=key: ui._fire("set_overlay", "source", k), checkable=True,
             checked=o["source"] == key, tip=SOURCE_TIPS[key] + (" (view only)" if key != "off" else ""))
    _fill_scalp_grid(ui, m)
    m.addSeparator()     # parts of the panel, kept for this user
    _act(m, "Shells", fn=lambda on: ui.set_shells_shown(on), checkable=True, checked=ui._shells_on, tip=SHELLS_TIP)
    _act(m, "Effect shelf", fn=lambda on: ui.set_shelf_shown(on), checkable=True, checked=ui._shelf_on, tip=SHELF_TIP)
    _ = U


SHELLS_TIP = "The SHELLS section over the LOCKS tree. Off, it still shows while the node has shells"
SHELF_TIP = ("Buttons over the LOCKS tree that add to the picked cell: density and masks, or effects. Off: the + of a row, a"
             " right click on its Skin or Guide cell, or the Effects menu")
GRID_TIP = ("The scalp's grid for painting and regions; each level x4 polygons. Masks and regions are carried to the "
            "new grid; Update regions splits on it")


def _fill_scalp_grid(ui, m: QMenu) -> None:
    """W2C (notes 33 / 36): the fine scalp's level and smoothing, in reach of the panel (they were only in the node's
    Advanced tab). One undo step a pick; the message line says how masks and regions were carried."""
    info = ui._ask("scalp_grid") or {}
    if not info:
        return
    grid = m.addMenu("Scalp grid")
    grid.setToolTipsVisible(True)
    grid.menuAction().setToolTip(GRID_TIP)
    for lv in info.get("levels", []):
        _act(grid, f"Level {lv}", fn=lambda _c=False, v=lv: ui._fire("set_scalp_grid", level=v), checkable=True,
             checked=lv == info.get("level"), tip=GRID_TIP)
    methods = info.get("methods", [])
    if len(methods) > 1:
        grid.addSeparator()
        labels = info.get("labels", {})
        for meth in methods:
            _act(grid, labels.get(meth, meth), fn=lambda _c=False, v=meth: ui._fire("set_scalp_grid", method=v),
                 checkable=True, checked=meth == info.get("method"),
                 tip="Smooth: a rounder grid, its points on the scalp; Flat: the scalp's polygons cut up")


def _fill_locks(ui, m: QMenu) -> None:
    """The selected rows' own menu: the same as a right click on them."""
    item = ui._tree.currentItem()
    picked = ui._tree.selectedItems()
    if item is None or (picked and item not in picked):
        item = picked[0] if picked else None
    if item is None:
        _act(m, "Select locks in the tree or the viewport", enabled=False)
        return
    ui._fill_row_menu(item, m)
    if m.isEmpty():
        _act(m, "Nothing to do on this row", enabled=False)


def _fill_effects(ui, m: QMenu) -> None:
    _act(m, "Show the picked row's effects", fn=ui.show_effects_tab)
    from tools.fx.grooming.effects_panel import ADD_LABELS
    sub = m.addMenu("Add effect")
    for kind, word in ADD_LABELS.items():
        _act(sub, word, fn=lambda _c=False, k=kind: ui._fire("effects_add", k))   # Qt hands `checked` over first
    m.addSeparator()
    _act(m, "New density layer", fn=lambda: ui._fire("add_density_layer"))
    from tools.fx.grooming import ui_shelf as SF
    if ui._layer_tools["paint"].isEnabled():       # a density layer (or one of its masks) is picked: on that one
        _act(m, "New paint mask", fn=lambda: ui._fire("add_mask_layer", "paint"))
        _act(m, "New fill mask", fn=lambda: ui._fire("add_mask_layer", "fill"))
    else:
        U, item = _ui(), ui._rows.get(getattr(ui, "_stack_owner", None))
        SF.mask_actions(ui, m, "New", item.data(U.COL_NAME, U.ROLE_ROW) if item is not None else None)


def _fill_help(ui, m: QMenu) -> None:
    _act(m, f"{config.HDA_LABEL} help", "F1", fn=lambda: ui._fire("help"),
         tip="The node's help page: every parameter and the panel")
    keys = m.addMenu("Viewport keys")
    for key, words in S.SHORTCUTS:
        _act(keys, words, key, enabled=False)


# ---------------------------------------------------------------------------
# Rest | Anim
# ---------------------------------------------------------------------------
def build_rest_anim(ui) -> QWidget:
    holder = QWidget()
    holder.setObjectName("RestAnim")
    lay = QHBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    cells = {}
    for k, (key, text, tip) in enumerate((("rest", "Rest", REST_TIP), ("anim", "Anim", ANIM_TIP))):
        b = QToolButton()
        b.setText(text)
        b.setCheckable(True)
        b.setProperty("toggle", True)
        b.setProperty("cell", True)
        b.setProperty("seg", "left" if k == 0 else "right")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(tip)
        b.setAccessibleName(text)
        b.clicked.connect(lambda _c=False, on=(key == "anim"): _clicked(ui, on))
        lay.addWidget(b)
        cells[key] = b
    ui._rest_anim = cells
    set_rest_anim(ui, False, False)
    return holder


def _clicked(ui, anim: bool) -> None:
    wired, on = getattr(ui, "_deform", (False, False))
    set_rest_anim(ui, wired, on)    # the controller says what happened (refused: it stays)
    if anim != on:
        ui._fire("set_shot_deform", anim)


def set_rest_anim(ui, wired: bool, on: bool) -> None:
    ui._deform = (bool(wired), bool(on and wired))
    rest, anim = ui._rest_anim["rest"], ui._rest_anim["anim"]
    rest.setChecked(not (on and wired))
    anim.setChecked(bool(on and wired))
    anim.setEnabled(bool(wired))
    anim.setToolTip(ANIM_TIP if wired else NO_ANIM_TIP)
    if getattr(ui, "_shot_anim", None) is not None:   # states v03 (6): "shot anim" while Anim runs
        ui._show_shot_anim()


__all__ = ["build_menu_bar", "build_rest_anim", "set_rest_anim", "fill", "SOURCE_LABELS", "TOOL_MENU"]
