"""The Goat's menus in the panel (v0.3.x, t147): the lock row's and the group row's right-click menus, Give settings ›
with Keep the name, and the Ctrl+D key. The view's part; the actions are `menus.MenusMixin`'s.

Layout A, the user's pick of three mockups (2026-12-07; sandbox `tests/t147_ui_menus/mockups/`, `DESIGN.md`): one
level, blocks in the same order everywhere, a line between them:

    lock row   Hide / Isolate I / Frame F / Display ›
               Duplicate Ctrl+D / Copy settings / Paste settings of <lock> / Move to group ›
               Confirm match / Flip root / Exclude from hair / Reset settings / Reset shape /
               Measure from the mesh (Measure again from the mesh; locks of the mesh, v0.3.x Measured)
               Edit points Enter / Delete drawn lock Del
    group row  Hide / Isolate I / Frame F / Display ›
               Rename F2 / Color › / Paste settings of <lock> / Exclude group (Include group) / Reset settings
               Delete group (red: its drawn locks are deleted, its locks of the mesh go to Deleted locks)
    missing    Give settings of <name> to › : a "Keep the name <name>" tick first (remembered in the prefs,
               `keep_name`; the same tick in the missing lock's Properties), then the locks

Every item has an icon (menus never use the check icon for an action); a toggle's icon is the accent while on
(Qt draws no check beside an icon). A toggle at the top of
Give settings › keeps the menu open (`_StayMenu`), so the artist ticks it and then picks the lock. Deleted locks (the
group row with `deleted`) is not renamed, coloured or deleted: its menu has the view block only.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QMenu

from tools.fx.auto_material.ui import ACCENT, LUCIDE, TEXT_ERROR, _lucide_icon

PREF_KEEP_NAME = "keep_name"

# Lucide icons the panel lacked (lucide.dev, ISC)
LUCIDE.setdefault("copy", '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/>'
                          '<path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>')
LUCIDE.setdefault("copy-plus", '<line x1="15" x2="15" y1="12" y2="18"/><line x1="12" x2="18" y1="15" y2="15"/>'
                               '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/>'
                               '<path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>')
LUCIDE.setdefault("clipboard-paste", '<path d="M11 14h10"/><path d="M16 4h2a2 2 0 0 1 2 2v1.344"/>'
                                     '<path d="m17 18 4-4-4-4"/><path d="M8 4H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 '
                                     '2 0 0 0 1.793-1.113"/><rect x="8" y="2" width="8" height="4" rx="1"/>')
# whorls (tagged by hand, 2026-12-10): Lucide "tornado"
LUCIDE.setdefault("minus", '<path d="M5 12h14"/>')
LUCIDE.setdefault("tornado", '<path d="M21 4H3"/><path d="M18 8H6"/><path d="M19 12H9"/><path d="M16 16h-6"/>'
                  '<path d="M11 20H9"/>')
LUCIDE.setdefault("folder-input", '<path d="M2 9V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H20a2 '
                                  '2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-1"/><path d="M2 13h10"/>'
                                  '<path d="m9 16 3-3-3-3"/>')
LUCIDE.setdefault("folder-plus", '<path d="M12 10v6"/><path d="M9 13h6"/><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 '
                                 '0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 '
                                 '0 2 2Z"/>')
LUCIDE.setdefault("folder-x", '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 '
                              '0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/><path d="m9.5 10.5 5 5"/>'
                              '<path d="m14.5 10.5-5 5"/>')
LUCIDE.setdefault("tag", '<path d="M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 '
                         '8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"/>'
                         '<circle cx="7.5" cy="7.5" r=".5" fill="currentColor"/>')
LUCIDE.setdefault("sprout", '<path d="M14 9.536V7a4 4 0 0 1 4-4h1.5a.5.5 0 0 1 .5.5V5a4 4 0 0 1-4 4 4 4 0 0 0-4 4c0 2 1 3 '
                            '1 5a5 5 0 0 1-1 3"/><path d="M4 9a5 5 0 0 1 8 4 5 5 0 0 1-8-4"/><path d="M5 21h14"/>')
LUCIDE.setdefault("ruler", '<path d="M21.3 15.3a2.4 2.4 0 0 1 0 3.4l-2.6 2.6a2.4 2.4 0 0 1-3.4 0L2.7 8.7a2.41 2.41 0 0 '
                           '1 0-3.4l2.6-2.6a2.41 2.41 0 0 1 3.4 0Z"/><path d="m14.5 12.5 2-2"/><path d="m11.5 9.5 '
                           '2-2"/><path d="m8.5 6.5 2-2"/><path d="m17.5 15.5 2-2"/>')
LUCIDE.setdefault("archive", '<rect width="20" height="5" x="2" y="3" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 '
                             '0 2-2V8"/><path d="M10 12h4"/>')

SEL_GROUP, SEL_LOCKS = "group", "locks"


def _U():
    from tools.fx.grooming import ui as U   # ui imports this module at its top: import it late
    return U


class _StayMenu(QMenu):
    """A menu whose checkable items marked `stay` toggle without closing it (the Loader's `_ToggleMenu`)."""

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        act = self.activeAction()
        if act is not None and act.isCheckable() and act.property("stay") and act.isEnabled():
            act.trigger()
            event.accept()
            return
        super().mouseReleaseEvent(event)


# ---------------------------------------------------------------------------
# prefs
# ---------------------------------------------------------------------------
def keep_name(ui=None) -> bool:
    return bool(_U().load_prefs().get(PREF_KEEP_NAME, False))


def set_keep_name(ui, on: bool) -> None:
    U = _U()
    prefs = U.load_prefs()
    prefs[PREF_KEEP_NAME] = bool(on)
    U.save_prefs(prefs)
    ui._fire("set_keep_name", bool(on))


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _icon(ui, name: str, color: str | None = None):
    return _lucide_icon(name, ui.z.px(15), color) if color else _lucide_icon(name, ui.z.px(15))


def _picked(ui, row: dict, key: str | None = None) -> list:
    """Ids of the picked rows of the row's kind (the clicked row's alone when it is not picked); `key`: only rows with
    that flag."""
    same = [r for r in ui._selected_rows() if r.get("kind") == row["kind"]]
    rows = same if any(r["id"] == row["id"] for r in same) else [row]
    return [r["id"] for r in rows if key is None or r.get(key)]


def _row_of(ui, lock_id) -> dict:
    """The lock row of this id (picked rows first; {} when the panel has none)."""
    for r in ui._selected_rows():
        if r.get("kind") == SEL_LOCKS and r["id"] == lock_id:
            return r
    item = getattr(ui, "_rows", {}).get((SEL_LOCKS, lock_id))
    return (item.data(_U().COL_NAME, _U().ROLE_ROW) or {}) if item is not None else {}


def _groups(ui) -> list[dict]:
    return [r for r in (getattr(ui, "_tree_rows", None) or []) if r.get("kind") == SEL_GROUP and not r.get("deleted")]


def _toggle_item(ui, menu: QMenu, icon: str, text: str, on: bool, act) -> QAction:
    """A toggle with an icon: Qt draws no check beside an icon, so the icon is the accent while on (as the panel's
    toggle buttons), its tooltip says the state."""
    a = menu.addAction(_icon(ui, icon, ACCENT if on else None), text)
    a.setCheckable(True)
    a.setChecked(on)
    a.setToolTip("On" if on else "Off")
    a.toggled.connect(lambda now: a.setIcon(_icon(ui, icon, ACCENT if now else None)))
    a.triggered.connect(act)
    return a


def _paste_item(ui, menu: QMenu, kind: str, ids: list) -> None:
    source = ui._ask("settings_source") or ""
    act = menu.addAction(_icon(ui, "clipboard-paste"), f"Paste settings of {source}" if source else "Paste settings")
    act.setEnabled(bool(source))
    if not source:
        act.setToolTip("Copy a lock's settings first")
    act.triggered.connect(lambda: ui._fire("paste_settings", kind, list(ids)))


def _view_block(ui, row: dict, menu: QMenu) -> None:
    kind, ids = ui._targets(row)
    visible = row.get("visible", True)
    menu.addAction(_icon(ui, "eye-off" if visible else "eye"), "Hide" if visible else "Show") \
        .triggered.connect(lambda: ui._fire("set_visible", kind, ids, not visible))
    menu.addAction(_icon(ui, "focus"), "Isolate    I").triggered.connect(lambda: ui._fire("isolate"))
    menu.addAction(_icon(ui, "scan-search"), "Frame    F").triggered.connect(lambda: ui._fire("frame"))
    ui._display_menu(row, menu.addMenu(_icon(ui, "monitor"), "Display"))


def _move_menu(ui, menu: QMenu, ids: list[int], current: str) -> None:
    U = _U()
    sub = QMenu("Move to group", menu)
    sub.setIcon(_icon(ui, "folder-input"))
    head = sub.addAction(f"Move {len(ids)} lock{'s' if len(ids) != 1 else ''} to")
    head.setEnabled(False)
    for g in _groups(ui):
        act = sub.addAction(U._swatch(g.get("color", (0.6, 0.6, 0.6)), ui.z.px(14)), g["name"])
        if g["id"] == current:
            act.setEnabled(False)
            act.setToolTip("Already in it")
        act.triggered.connect(lambda _c=False, gid=g["id"]: ui._fire("move_to_group", list(ids), gid))
    sub.addSeparator()
    sub.addAction(_icon(ui, "folder-plus"), "New group").triggered.connect(lambda: new_group(ui, ids))
    menu.addMenu(sub)


def _whorl_menu(ui, menu: QMenu, row: dict, ids: list[int]) -> None:
    """Whorl ›: Make whorl of the picked locks, Add to <whorl>, Remove from whorl, Delete <the row's whorl> (whorls
    tagged by hand, the user 2026-12-09: their locks start round one centre, extra roots there)."""
    sub = QMenu("Whorl", menu)
    sub.setIcon(_icon(ui, "tornado"))
    whorls = ui._ask("whorl_list") or []
    own = row.get("whorl") or None
    n = f"{len(ids)} lock{'s' if len(ids) != 1 else ''}"
    sub.addAction(_icon(ui, "plus"), f"Make whorl of {n}").triggered.connect(
        lambda: ui._fire("edit_whorls", "make", list(ids)))
    if whorls:
        add = QMenu("Add to", sub)
        for w in whorls:
            act = add.addAction(w["name"])
            if set(ids) <= set(w["locks"]):
                act.setEnabled(False)
                act.setToolTip("Already in it")
            act.triggered.connect(lambda _c=False, wid=w["id"]: ui._fire("edit_whorls", "add", list(ids), wid))
        sub.addMenu(add)
    in_one = [i for i in ids if (_row_of(ui, i).get("whorl") or (row.get("whorl") if i == row["id"] else None))]
    act = sub.addAction(_icon(ui, "minus"), "Remove from whorl")
    act.setEnabled(bool(in_one))
    act.triggered.connect(lambda: ui._fire("edit_whorls", "remove", in_one))
    if own:
        sub.addSeparator()
        sub.addAction(_icon(ui, "trash", TEXT_ERROR), f"Delete {own['name']}").triggered.connect(
            lambda: ui._fire("edit_whorls", "delete", [], own["id"]))
    menu.addMenu(sub)


def new_group(ui, ids: list[int]) -> None:
    """New group with these locks, then its name in place (as F2)."""
    gid = ui._ask("new_group_for", list(ids))
    if gid:
        QTimer.singleShot(0, lambda: rename(ui, gid))


def rename(ui, row_id, kind: str = SEL_GROUP) -> None:
    """The name of a group's or a lock's row, typed in place (F2, the menu's Rename)."""
    item = ui._rows.get((kind, row_id)) if ui.is_alive() else None
    if item is not None and item.flags() & Qt.ItemFlag.ItemIsEditable:
        ui._tree.scrollToItem(item)
        ui._tree.setCurrentItem(item)
        ui._tree.editItem(item, _U().COL_NAME)


# ---------------------------------------------------------------------------
# the menus
# ---------------------------------------------------------------------------
def lock_menu(ui, item, row: dict, menu: QMenu) -> None:
    from tools.fx.grooming import spine as S
    _view_block(ui, row, menu)
    menu.addSeparator()
    _kind, ids = ui._targets(row)
    menu.addAction(_icon(ui, "pencil"), "Rename    F2").triggered.connect(   # t247: the row clicked only
        lambda: rename(ui, row["id"], SEL_LOCKS))
    menu.addAction(_icon(ui, "copy-plus"), "Duplicate    Ctrl+D").triggered.connect(
        lambda: ui._fire("duplicate_locks", list(ids)))
    menu.addAction(_icon(ui, "copy"), "Copy settings").triggered.connect(lambda: ui._fire("copy_settings", row["id"]))
    _paste_item(ui, menu, SEL_LOCKS, ids)
    parent = item.parent()
    current = (parent.data(_U().COL_NAME, _U().ROLE_ROW) or {}).get("id") if parent is not None else None
    _move_menu(ui, menu, ids, current)
    menu.addSeparator()
    unsure = [r["id"] for r in ui._selected_rows() if r.get("kind") == SEL_LOCKS
              and ({"unsure", "new"} & set(r.get("badges", [])))] or \
             ([row["id"]] if {"unsure", "new"} & set(row.get("badges", [])) else [])
    act = menu.addAction(_icon(ui, "badge-check"), "Confirm match")   # not "check": reads as ticked
    act.setEnabled(bool(unsure))
    act.triggered.connect(lambda: ui._fire("confirm", unsure))
    _toggle_item(ui, menu, "flip-vertical", "Flip root", bool(row.get("root_flip")),
                 lambda on: ui._fire("set_root_flip", ids, on))
    picked = [r for r in ui._selected_rows() if r.get("kind") == SEL_LOCKS] or [row]
    if picked and all(r.get("excluded") for r in picked):   # states v02 (6): as the group menu says it
        menu.addAction(_icon(ui, "sprout"), "Include in hair").triggered.connect(
            lambda: ui._fire("set_excluded", ids, False))
    else:   # none or some excluded: Exclude, as the viewport menu
        menu.addAction(_icon(ui, "circle-slash"), "Exclude from hair").triggered.connect(
            lambda: ui._fire("set_excluded", ids, True))
    _whorl_menu(ui, menu, row, list(ids))
    menu.addAction(_icon(ui, "rotate-ccw"), "Reset settings").triggered.connect(
        lambda: (ui._fire("select", SEL_LOCKS, tuple(ids)), ui._fire("reset_settings")))
    edited = [i for i in _picked(ui, row, "shape_edited")]
    act = menu.addAction(_icon(ui, "untilt"), "Reset shape")
    act.setEnabled(bool(edited))
    act.triggered.connect(lambda: ui._fire("reset_shape", edited))
    # Measured (v0.3.x): a lock of the mesh grows from its card measured once, only when the artist asks (one undo
    # step, the lock or the picked locks); a measured one may be measured again (its Section edits asked first)
    mesh = [i for i in _picked(ui, row) if not _row_of(ui, i).get("drawn")]
    fresh = [i for i in mesh if not _row_of(ui, i).get("measured")]
    again = [i for i in mesh if _row_of(ui, i).get("measured")]
    if fresh:
        menu.addAction(_icon(ui, "ruler"), "Measure from the mesh").triggered.connect(
            lambda: ui._fire("measure_locks", fresh))
    if again:
        menu.addAction(_icon(ui, "refresh"), "Measure again from the mesh").triggered.connect(
            lambda: ui._fire("measure_again", again))
    if mesh:    # t250: the lock of the hair mesh becomes a drawn lock along its card
        menu.addAction(_icon(ui, "handles"), "Draw from its card").triggered.connect(lambda: ui._fire("card_draw", mesh))
    drawn = _picked(ui, row, "drawn")
    if drawn:   # t250: the card's width, depth and twist on each handle
        menu.addAction(_icon(ui, "ruler"), "Measure from its card").triggered.connect(
            lambda: ui._fire("card_measure", drawn))
    menu.addSeparator()
    menu.addAction(_icon(ui, "handles"), "Edit points    Enter").triggered.connect(
        lambda: (ui._fire("select", SEL_LOCKS, tuple(ids)), ui._fire("set_tool", S.TOOL_POINTS)))
    if drawn:
        menu.addAction(_icon(ui, "trash", TEXT_ERROR), "Delete drawn lock    Del").triggered.connect(
            lambda: ui._fire("delete_drawn", drawn))


def group_menu(ui, item, row: dict, menu: QMenu) -> None:
    _view_block(ui, row, menu)
    if row.get("deleted"):   # Deleted locks: nothing to rename, colour or delete
        return
    U = _U()
    kind, ids = ui._targets(row)
    gid = row["id"]
    menu.addSeparator()
    menu.addAction(_icon(ui, "pencil"), "Rename    F2").triggered.connect(lambda: rename(ui, gid))
    colors = menu.addMenu(_icon(ui, "palette"), "Color")
    for rgb in U.SWATCHES:
        colors.addAction(U._swatch(rgb, ui.z.px(14)), "").triggered.connect(
            lambda _c=False, c=rgb: ui._fire("set_group_color", gid, c))
    _paste_item(ui, menu, SEL_GROUP, ids)
    state = ui._ask("group_menu_state", gid) or {}
    all_out = bool(state.get("all_excluded"))
    act = menu.addAction(_icon(ui, "sprout" if all_out else "circle-slash"),
                         "Include group in hair" if all_out else "Exclude group from hair")
    act.setEnabled(bool(state.get("count", 1)))
    act.triggered.connect(lambda: ui._fire("set_group_excluded", gid, not all_out))
    menu.addAction(_icon(ui, "rotate-ccw"), "Reset settings").triggered.connect(
        lambda: (ui._fire("select", kind, tuple(ids)), ui._fire("reset_settings")))
    menu.addSeparator()
    act = menu.addAction(_icon(ui, "folder-x", TEXT_ERROR), "Delete group")
    act.setToolTip("Deletes its drawn locks; its locks of the mesh go to Deleted locks, without hair (Ctrl+Z brings"
                   " it all back)")
    act.triggered.connect(lambda: ui._fire("delete_group", gid))


def give_menu(ui, row: dict, menu: QMenu, targets: list) -> QMenu:
    """Give settings of <name> to ›: the Keep the name tick first (stays open), then the locks."""
    sub = _StayMenu(f"Give settings of {row['name']} to", menu)
    sub.setIcon(_icon(ui, "git-merge"))
    on = keep_name(ui)
    keep = QAction(_icon(ui, "tag", ACCENT if on else None), f"Keep the name {row['name']}", sub)
    keep.setCheckable(True)
    keep.setChecked(on)
    keep.setProperty("stay", True)
    keep.setToolTip("The lock that takes the settings takes this name too (Detect still matches it by its piece)")
    keep.toggled.connect(lambda now: (keep.setIcon(_icon(ui, "tag", ACCENT if now else None)), set_keep_name(ui, now)))
    sub.addAction(keep)
    sub.addSeparator()
    others = None
    for lock_id, name, match, tier in targets:
        where = sub
        if tier == "other":
            if others is None:
                sub.addSeparator()
                others = QMenu("Other locks...", sub)
                sub.addMenu(others)
            where = others
        where.addAction(name + (f"  ({match})" if match != "ok" else "")).triggered.connect(
            lambda _c=False, o=row["id"], t=lock_id: ui._fire("reassign_orphan", o, t, keep_name=keep.isChecked()))
    for a in sub.actions()[2:]:
        a.setEnabled(bool(targets))
    menu.addMenu(sub)
    return sub


def keep_name_box(ui, name: str):
    """The missing lock's Properties: the same tick as Give settings ›, a toggle like Flip root / Exclude."""
    from tools.fx.grooming import ui_effects as E
    from tools.fx.auto_material.ui import ACCENT, TEXT_LABEL
    from tools.fx.grooming import ui_look as K
    z = ui.z

    def act(on: bool) -> None:
        box.setIcon(K._crisp_icon("tag", z.px(15), ACCENT if on else TEXT_LABEL))
        set_keep_name(ui, on)
    box = E._toggle(ui, f"Keep the name {name}", keep_name(ui),
                    "The lock that takes the settings takes this name too (Detect still matches it by its piece)",
                    act, icon="tag")
    return box


def renamed(ui, row: dict, text: str) -> bool:
    """A name typed on a lock or group row (the controller refuses a taken or empty one on the result line)."""
    if row.get("kind") == SEL_LOCKS:             # t247: an empty one goes on too, to be refused with a line
        if text != row.get("name"):
            QTimer.singleShot(0, lambda: ui._fire("rename_lock", row["id"], text))
        return True
    if row.get("kind") != SEL_GROUP or row.get("deleted"):
        return False
    if text and text != row.get("name"):
        QTimer.singleShot(0, lambda: ui._fire("rename_group", row["id"], text))
    elif not text:
        QTimer.singleShot(0, lambda: ui._fire("refresh"))
    return True


def install_keys(ui) -> None:
    """Ctrl+D duplicates the picked locks (as in the viewport)."""
    sc = QShortcut(QKeySequence("Ctrl+D"), ui)
    sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def duplicate() -> None:
        ids = [r["id"] for r in ui._selected_rows() if r.get("kind") == SEL_LOCKS]
        if ids:
            ui._fire("duplicate_locks", ids)
    sc.activated.connect(duplicate)


__all__ = ["lock_menu", "group_menu", "give_menu", "keep_name_box", "renamed", "install_keys", "new_group", "rename",
           "keep_name", "set_keep_name", "PREF_KEEP_NAME"]
