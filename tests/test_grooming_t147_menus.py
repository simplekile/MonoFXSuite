"""t147: the Goat's menus (layout A, the user's picks 2026-12-07): Duplicate, Copy / Paste settings, Move to group,
Rename / Exclude / Delete group, Deleted locks, Give settings › Keep the name."""
from __future__ import annotations

import contextlib

import pytest

from tools.fx.grooming import config, logic
from tools.fx.grooming import controller as ctl
from tools.fx.grooming.model import GroomData, Lock, Orphan

from test_grooming_controller import FakeAdapter, RecordingView

DRAWN = dict(source=config.SOURCE_DRAWN, curve=[[0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 2.0, 0.0], [0.0, 3.0, 0.0]])


class MenuAdapter(FakeAdapter):
    """Adds what the menus call: Duplicate, Delete drawn locks, one undo group (counted)."""

    def __init__(self) -> None:
        super().__init__()
        self.groups: list[str] = []
        self.duplicated: list[int] = []
        self.deleted_drawn: list[list[int]] = []

    @contextlib.contextmanager
    def undo_group(self, label):
        self.groups.append(label)
        yield

    def duplicate_lock(self, node, lock_id):
        data = self.read_data(node)
        src = data.lock(lock_id)
        new = Lock(id=data.next_lock_id(), name=f"drawn_{lock_id:02d}", group=src.group, **DRAWN)
        data.locks.append(new)
        data.id_high = max(data.id_high, new.id)
        self.write_data(node, data, "Duplicate lock")
        self.duplicated.append(lock_id)
        return {"id": new.id, "name": new.name, "message": f"Duplicated {src.name} as {new.name}"}

    def delete_drawn_locks(self, node, ids):
        data = self.read_data(node)
        ids = list(ids)
        data.locks = [lk for lk in data.locks if lk.id not in ids]
        self.write_data(node, data, "Delete drawn lock")
        self.deleted_drawn.append(ids)
        return {"locks": ids, "took": [], "took_ids": [], "message": "Deleted"}

    def group_color(self, n):
        return (0.2, 0.3, 0.4)


@pytest.fixture
def env():
    adapter = MenuAdapter()
    data = adapter.read_data(None)
    data.locks.append(Lock(id=5, name="drawn_05", group="back", **DRAWN))
    data.id_high = max(data.id_high, 9)
    adapter.write_data(None, data, "setup")
    adapter.writes.clear()
    view = RecordingView()
    c = ctl.GroomController(adapter, view, adapter.node)
    return adapter, view, c


def _data(adapter) -> GroomData:
    return adapter.read_data(None)


# ---- Duplicate ----
def test_duplicate_is_one_undo_step_and_selects_the_copies(env) -> None:
    adapter, view, c = env
    assert c.duplicate_locks([1, 3])
    assert adapter.duplicated == [1, 3]
    assert len(adapter.groups) == 1 and "duplicate 2 locks" in adapter.groups[0]
    kind, ids = c.selection
    assert kind == ctl.SEL_LOCKS and len(ids) == 2 and all(_data(adapter).lock(i).drawn for i in ids)
    assert "Duplicated 2 locks" in view.messages[-1][0]


def test_duplicate_one_lock_says_the_adapters_words(env) -> None:
    adapter, view, c = env
    assert c.duplicate_locks([1])
    assert view.messages[-1][0].startswith("Duplicated fringe_01 as drawn_01")


# ---- Copy / Paste settings ----
def test_paste_before_copy_says_how(env) -> None:
    adapter, view, c = env
    assert not c.paste_settings(ctl.SEL_LOCKS, [1])
    assert "copy a lock's settings first" in view.messages[-1][0]
    assert adapter.writes == []


def test_copy_then_paste_replaces_the_targets_own_settings(env) -> None:
    adapter, view, c = env
    data = _data(adapter)
    data.lock(3).overrides = {"frizz": 0.5}
    adapter.write_data(None, data, "setup")
    adapter.writes.clear()
    assert c.copy_settings(2)
    assert c.settings_source() == "fringe_02"
    assert c.paste_settings(ctl.SEL_LOCKS, [3, 4])
    after = _data(adapter)
    assert after.lock(3).overrides == {"clump": 0.8} and after.lock(4).overrides == {"clump": 0.8}
    assert len(adapter.writes) == 1 and "paste settings of fringe_02" in adapter.writes[0]
    assert "Pasted the settings of fringe_02 on back_01, back_02" in view.messages[-1][0]


def test_paste_on_a_group(env) -> None:
    adapter, view, c = env
    c.copy_settings(2)
    assert c.paste_settings(ctl.SEL_GROUP, ["back"])
    assert _data(adapter).group("back").overrides == {"clump": 0.8}


def test_paste_the_same_settings_writes_nothing(env) -> None:
    adapter, view, c = env
    c.copy_settings(2)
    assert not c.paste_settings(ctl.SEL_LOCKS, [2])
    assert adapter.writes == [] and "already have" in view.messages[-1][0]


def test_copied_settings_are_a_copy(env) -> None:
    adapter, view, c = env
    c.copy_settings(2)
    c.settings_clip["overrides"]["clump"] = 0.1
    assert _data(adapter).lock(2).overrides == {"clump": 0.8}


# ---- Move to group, New group ----
def test_move_to_group_is_the_drops_move(env) -> None:
    adapter, view, c = env
    assert c.move_to_group([1], "back")
    data = _data(adapter)
    assert data.lock(1).group == "back" and data.regions_stale
    assert [lk.id for lk in data.locks if lk.group == "back"][-1] == 1
    assert "Moved lock 1 to Back" in view.messages[-1][0]
    assert len(adapter.writes) == 1


def test_move_to_the_group_it_is_in_says_so(env) -> None:
    adapter, view, c = env
    assert not c.move_to_group([1], "fringe")
    assert adapter.writes == [] and view.messages[-1][0] == "Already in Fringe"


def test_new_group_holds_the_locks_and_is_selected(env) -> None:
    adapter, view, c = env
    gid = c.new_group_for([1, 2])
    data = _data(adapter)
    assert gid == "group_1" and data.group(gid) is not None
    assert {lk.id for lk in data.locks if lk.group == gid} == {1, 2}
    assert c.selection == (ctl.SEL_GROUP, (gid,))
    assert len(adapter.writes) == 1 and "F2" in view.messages[-1][0]


# ---- Rename group ----
def test_rename_group_keeps_its_id(env) -> None:
    adapter, view, c = env
    assert c.rename_group("fringe", "  Crown  top ")
    data = _data(adapter)
    assert data.group("fringe").name == "Crown top"
    assert all(lk.group == "fringe" for lk in data.locks if lk.id in (1, 2))
    assert view.messages[-1][0] == "Renamed Fringe to Crown top"


@pytest.mark.parametrize("name, why", [("", "a group needs a name"), ("Back", "already named Back"),
                                       ("back", "already named back")])
def test_rename_refuses_on_the_result_line(env, name, why) -> None:
    adapter, view, c = env
    assert not c.rename_group("fringe", name)
    assert adapter.writes == []
    text, error = view.messages[-1]
    assert why in text and error


def test_rename_to_the_same_name_writes_nothing(env) -> None:
    adapter, view, c = env
    assert not c.rename_group("fringe", "Fringe")
    assert adapter.writes == []


# ---- Exclude group ----
def test_exclude_group_and_include_it_again(env) -> None:
    adapter, view, c = env
    assert c.set_group_excluded("back", True)
    data = _data(adapter)
    assert all(lk.excluded for lk in data.locks if lk.group == "back")
    assert not any(lk.excluded for lk in data.locks if lk.group == "fringe")
    assert c.group_menu_state("back")["all_excluded"]
    assert "Back excluded from hair" in view.messages[-1][0]
    assert not c.set_group_excluded("back", True)
    assert "already" in view.messages[-1][0]
    assert c.set_group_excluded("back", False)
    assert not c.group_menu_state("back")["all_excluded"]


# ---- Delete group, Deleted locks ----
def test_delete_group_deletes_drawn_locks_and_parks_mesh_locks(env) -> None:
    adapter, view, c = env
    assert c.delete_group("back")
    data = _data(adapter)
    assert data.group("back") is None
    assert data.lock(5) is None and adapter.deleted_drawn == [[5]]
    parked = [lk for lk in data.locks if lk.group == config.DELETED_GROUP]
    assert {lk.id for lk in parked} == {3, 4} and all(lk.excluded for lk in parked)
    assert data.groups[-1].id == config.DELETED_GROUP
    assert data.regions_stale
    assert len(adapter.groups) == 1 and "delete group Back" in adapter.groups[0]
    text = view.messages[-1][0]
    assert "Deleted Back" in text and "1 drawn lock deleted" in text and "2 locks of the mesh" in text
    assert c.selection == (ctl.SEL_NONE, ())


def test_deleted_locks_row_is_last_and_all_locks_does_not_count_it(env) -> None:
    adapter, view, c = env
    c.delete_group("back")
    rows = c.tree_rows(_data(adapter))
    assert rows[0]["count"] == 2
    last = rows[-1]
    assert last.get("deleted") and last["name"] == config.DELETED_GROUP_NAME
    assert rows[-2]["kind"] == ctl.ORPHANS_ROW
    assert [r["id"] for r in last["children"]] == [3, 4]
    assert not any(r.get("deleted") for r in rows[1:-1])


def test_a_new_group_goes_before_deleted_locks(env) -> None:
    adapter, view, c = env
    c.delete_group("back")
    gid = c.new_group_for([1])
    assert [g.id for g in _data(adapter).groups][-2:] == [gid, config.DELETED_GROUP]


def test_move_to_group_brings_a_deleted_lock_back_into_the_hair(env) -> None:
    adapter, view, c = env
    c.delete_group("back")
    assert c.move_to_group([3], "fringe")
    lk = _data(adapter).lock(3)
    assert lk.group == "fringe" and not lk.excluded
    assert "back in the hair" in view.messages[-1][0]


def test_deleted_locks_takes_no_drop_and_stays_last(env) -> None:
    adapter, view, c = env
    c.delete_group("back")
    c.refresh()
    assert "takes locks only from Delete group" in c.plan_drop([(ctl.SEL_LOCKS, 1)], (ctl.SEL_GROUP, config.DELETED_GROUP), ctl.DROP_ON)
    assert "takes locks only from Delete group" in c.plan_drop([(ctl.SEL_LOCKS, 1)], (ctl.SEL_LOCKS, 3), ctl.DROP_BELOW)
    assert "stays last" in c.plan_drop([(ctl.SEL_GROUP, config.DELETED_GROUP)], (ctl.SEL_GROUP, "fringe"), ctl.DROP_ABOVE)
    assert not c.move_to_group([1], config.DELETED_GROUP)
    plan = c.plan_drop([(ctl.SEL_LOCKS, 3)], (ctl.SEL_GROUP, "fringe"), ctl.DROP_ON)
    assert isinstance(plan, dict) and plan["group"] == "fringe"
    assert c.drop([(ctl.SEL_LOCKS, 3)], (ctl.SEL_GROUP, "fringe"), ctl.DROP_ON)
    assert not _data(adapter).lock(3).excluded


def test_deleted_locks_cannot_be_deleted_or_renamed(env) -> None:
    adapter, view, c = env
    c.delete_group("back")
    assert not c.delete_group(config.DELETED_GROUP)
    assert not c.rename_group(config.DELETED_GROUP, "x")


def test_delete_group_names_layers_left_reaching_no_lock(env) -> None:
    adapter, view, c = env
    data = _data(adapter)
    data.add_mask("Thin back", scope="group", group="back", kind="density", density=20.0)
    adapter.write_data(None, data, "setup")
    assert c.delete_group("back")
    assert "Thin back reach no lock now" in view.messages[-1][0]


def test_delete_group_is_undone_as_one_write_of_data(env) -> None:
    adapter, view, c = env
    adapter.writes.clear()
    c.delete_group("fringe")   # no drawn lock: data only
    assert adapter.deleted_drawn == [] and len(adapter.writes) == 1


# ---- Give settings › Keep the name ----
def test_keep_the_name_gives_the_lock_the_missing_locks_name(env) -> None:
    adapter, view, c = env
    c.set_keep_name(True)
    assert c.reassign_orphan(9, 4)
    lk = _data(adapter).lock(4)
    assert lk.name == "back_old" and lk.mesh_name == "back_02"
    assert view.messages[-1][0].startswith("back_02 is now back_old, with its settings")


def test_without_keep_the_name_the_lock_keeps_its_own(env) -> None:
    adapter, view, c = env
    assert c.reassign_orphan(9, 4)
    lk = _data(adapter).lock(4)
    assert lk.name == "back_02" and lk.mesh_name == ""


def test_keep_the_name_refuses_a_name_another_lock_has(env) -> None:
    adapter, view, c = env
    data = _data(adapter)
    data.orphans.append(Orphan(id=8, name="fringe_01", group="back"))
    adapter.write_data(None, data, "setup")
    assert c.reassign_orphan(8, 4, keep_name=True)
    assert _data(adapter).lock(4).name == "back_02"
    assert "another lock is named fringe_01" in view.messages[-1][0]


def test_detect_still_matches_a_renamed_lock_by_its_piece_name(env) -> None:
    adapter, view, c = env
    c.reassign_orphan(9, 4, keep_name=True)
    data = _data(adapter)
    assert GroomData.from_json(data.to_json()).lock(4).mesh_name == "back_02"
    lk = data.lock(4)
    assert (getattr(lk, "mesh_name", "") or lk.name) == "back_02"


def test_mesh_name_is_not_written_when_empty() -> None:
    assert "mesh_name" not in GroomData(locks=[Lock(id=1, name="a", group="g")]).to_json()


def test_the_menus_are_bound() -> None:
    names = []

    class UI:
        def on(self, name, fn):
            names.append(name)
    ctl.bind(UI(), ctl.GroomController(MenuAdapter(), RecordingView(), None))
    for n in ("duplicate_locks", "copy_settings", "paste_settings", "move_to_group", "new_group_for",
              "rename_group", "set_group_excluded", "delete_group", "set_keep_name"):
        assert n in names


# ---------------------------------------------------------------------------
# The panel, offscreen: layout A's menus, Deleted locks, F2, Keep the name
# ---------------------------------------------------------------------------
from test_grooming_controller import app, prefs  # noqa: E402,F401  (pytest fixtures)


@pytest.fixture
def panel(app, prefs, env):
    from tools.fx.grooming.ui import GroomingUI
    adapter, _view, _c = env
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    yield adapter, ui, c
    ui.close()
    ui.deleteLater()


def _menu_texts(ui, key):
    from PySide6.QtWidgets import QMenu
    menu = QMenu()
    ui._fill_row_menu(ui._rows[key], menu)
    return menu, [a.text() for a in menu.actions()]


def _sub(menu, title):
    return next(a.menu() for a in menu.actions() if a.menu() is not None and a.text().startswith(title))


def test_lock_menu_is_layout_a(panel) -> None:
    adapter, ui, c = panel
    menu, texts = _menu_texts(ui, (ctl.SEL_LOCKS, 1))
    words = [t for t in texts if t]
    assert words == ["Hide", "Isolate    I", "Frame    F", "Display", "Duplicate    Ctrl+D", "Copy settings",
                     "Paste settings", "Move to group", "Confirm match", "Flip root", "Exclude from hair",
                     "Whorl", "Reset settings", "Reset shape", "Measure from the mesh", "Edit points    Enter"]
    assert texts.count("") == 3   # separators between the blocks
    assert all(not a.icon().isNull() for a in menu.actions() if a.text())
    paste = next(a for a in menu.actions() if a.text() == "Paste settings")
    assert not paste.isEnabled()
    moves = [a.text() for a in _sub(menu, "Move to group").actions() if a.text()]
    assert moves == ["Move 1 lock to", "Fringe", "Back", "New group"]
    current = next(a for a in _sub(menu, "Move to group").actions() if a.text() == "Fringe")
    assert not current.isEnabled()


def test_paste_names_the_copied_lock_and_a_drawn_lock_can_be_deleted(panel) -> None:
    adapter, ui, c = panel
    c.copy_settings(2)
    _menu, texts = _menu_texts(ui, (ctl.SEL_LOCKS, 5))
    assert "Paste settings of fringe_02" in texts and "Delete drawn lock    Del" in texts


def test_move_to_group_from_the_menu(panel) -> None:
    adapter, ui, c = panel
    menu, _ = _menu_texts(ui, (ctl.SEL_LOCKS, 1))
    next(a for a in _sub(menu, "Move to group").actions() if a.text() == "Back").trigger()
    assert _data(adapter).lock(1).group == "back"


def test_group_menu_is_layout_a_and_delete_is_red(panel) -> None:
    adapter, ui, c = panel
    menu, texts = _menu_texts(ui, (ctl.SEL_GROUP, "back"))
    assert [t for t in texts if t] == ["Hide", "Isolate    I", "Frame    F", "Display", "Rename    F2", "Color",
                                       "Paste settings", "Exclude group from hair", "Reset settings",
                                       "Delete group"]
    next(a for a in menu.actions() if a.text() == "Exclude group from hair").trigger()
    _menu, texts = _menu_texts(ui, (ctl.SEL_GROUP, "back"))
    assert "Include group in hair" in texts


def test_delete_group_from_the_menu_shows_deleted_locks_last_at_the_top_level(panel) -> None:
    adapter, ui, c = panel
    menu, _ = _menu_texts(ui, (ctl.SEL_GROUP, "back"))
    next(a for a in menu.actions() if a.text() == "Delete group").trigger()
    item = ui._rows[(ctl.SEL_GROUP, config.DELETED_GROUP)]
    tree = ui._tree
    assert item.parent() is None and tree.indexOfTopLevelItem(item) == tree.topLevelItemCount() - 1
    assert item.text(0) == config.DELETED_GROUP_NAME
    from PySide6.QtCore import Qt
    assert not item.flags() & Qt.ItemFlag.ItemIsEditable and not item.flags() & Qt.ItemFlag.ItemIsDragEnabled
    assert (ctl.SEL_GROUP, "back") not in ui._rows
    _menu, texts = _menu_texts(ui, (ctl.SEL_GROUP, config.DELETED_GROUP))
    assert [t for t in texts if t] == ["Hide", "Isolate    I", "Frame    F", "Display"]
    assert ui._count_label.text().startswith("2 locks, 1 groups")


def test_f2_renames_a_group(panel, app) -> None:
    adapter, ui, c = panel
    from PySide6.QtCore import Qt
    item = ui._rows[(ctl.SEL_GROUP, "fringe")]
    assert item.flags() & Qt.ItemFlag.ItemIsEditable
    item.setText(0, "Crown")   # what the editor writes back
    app.processEvents()
    assert _data(adapter).group("fringe").name == "Crown"


def test_f2_opens_the_editor_on_the_selected_group(panel, app) -> None:
    """The GUI check (t147 m4): a group selected, F2 went to All locks (the current row left from before); the tree
    also takes F2 before Houdini's shortcuts (ShortcutOverride)."""
    adapter, ui, c = panel
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QAbstractItemView
    ui.show()
    app.processEvents()
    tree = ui._tree
    tree.setCurrentItem(ui._rows[(ctl.SEL_DEFAULTS, "")])
    c.select(ctl.SEL_GROUP, ("back",))
    ui.set_selection(c.selection)   # what the panel does after a pick from the viewport, a menu or a refresh
    app.processEvents()
    assert tree.currentItem() is ui._rows[(ctl.SEL_GROUP, "back")]
    tree.setFocus()
    over = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_F2, Qt.KeyboardModifier.NoModifier)
    assert tree.event(over) and over.isAccepted()
    tree.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F2, Qt.KeyboardModifier.NoModifier))
    app.processEvents()
    assert tree.state() == QAbstractItemView.State.EditingState


def test_give_settings_starts_with_keep_the_name_and_remembers_it(panel, prefs) -> None:
    adapter, ui, c = panel
    menu, _ = _menu_texts(ui, (ctl.SEL_ORPHAN, 9))
    give = _sub(menu, "Give settings of back_old")
    keep = give.actions()[0]
    assert keep.text() == "Keep the name back_old" and keep.isCheckable() and not keep.isChecked()
    keep.setChecked(True)
    assert prefs.load_prefs()["keep_name"] is True and c.keep_name
    target = next(a for a in give.actions() if a.text().startswith("back_02"))
    target.trigger()
    assert _data(adapter).lock(4).name == "back_old"


def test_ctrl_d_and_the_menu_duplicate(panel) -> None:
    adapter, ui, c = panel
    menu, _ = _menu_texts(ui, (ctl.SEL_LOCKS, 1))
    next(a for a in menu.actions() if a.text().startswith("Duplicate")).trigger()
    assert adapter.duplicated == [1]


def test_the_missing_locks_properties_have_the_same_tick(panel, prefs) -> None:
    adapter, ui, c = panel
    from PySide6.QtWidgets import QToolButton
    prefs.save_prefs({"keep_name": True})
    ui._rows[(ctl.SEL_ORPHAN, 9)].setSelected(True)
    c.select(ctl.SEL_ORPHAN, (9,))
    boxes = [b for b in ui.findChildren(QToolButton) if b.text().strip().startswith("Keep the name")]
    assert boxes and boxes[-1].text().strip() == "Keep the name back_old" and boxes[-1].isChecked()
    boxes[-1].click()
    assert prefs.load_prefs()["keep_name"] is False and not c.keep_name


# ---------------------------------------------------------------------------
# The viewport's right-click menu (both steps of Edit points)
# ---------------------------------------------------------------------------
from tools.fx.grooming import points_keys as pk  # noqa: E402


def _ids(nodes):
    return [n[1] for n in nodes]


def test_menu_a_layout_in_both_steps() -> None:
    """t164 (menu A, the user's pick 2026-12-09): Handle modes on top, submenus for the less used groups, Back last;
    Select the same order where its items apply. No block is empty in a step (no two separators side by side)."""
    edit = pk.menu_blocks(pk.STEP_EDIT)
    assert [_ids(b) for b in edit] == [
        ["handle_mode", "redraw_next"], ["pick_all", "pick_no_handle", "pick_through"],
        ["menu_handles", "menu_orient", "reset_tilt", "reset_section", "view_isolate", "view_hide", "view_frame",
         "menu_display"],
        ["menu_lock", "menu_hair"], ["op_remove"], ["menu_tools", "select"]]
    sel = pk.menu_blocks(pk.STEP_SELECT)
    assert [_ids(b) for b in sel] == [
        ["edit"], ["pick_all", "pick_none", "pick_through"], ["view_isolate", "view_hide", "view_frame", "menu_display"],
        ["menu_lock", "menu_hair"], ["op_remove"], ["menu_tools"]]
    for step in (pk.STEP_SELECT, pk.STEP_EDIT):
        assert all(pk.menu_blocks(step))
        assert {"view_frame", "hair_exclude", "op_duplicate", "tool_draw"} <= pk.step_item_ids(step)
    strip = edit[0][0]
    assert strip[0] == "strip" and strip[2] == "Handle"
    assert [i for i, _t, _k in strip[3]] == ["mode_move", "mode_rotate", "mode_scale", "mode_section"]
    subs = {n[1]: n for b in edit for n in b if n[0] == "menu"}
    inner = [n for n in subs["menu_handles"][3] if n != pk.MENU_SEP]
    assert _ids(inner) == ["handles_less", "handles_more", "falloff_less", "falloff_more", "live_hair"]
    assert subs["menu_orient"][3][0][0] == "strip" and [i for i, _t, _k in subs["menu_orient"][3][0][3]] == [
        "orient_world", "orient_local", "orient_normal", "orient_view"]
    # the tree's lock actions joined these two (lead 105, 2026-12-12; `test_grooming_viewport_lock_menu.py`)
    assert _ids([n for n in subs["menu_lock"][3] if n != pk.MENU_SEP])[:4] == [
        "op_duplicate", "op_copy", "op_paste_lock", "op_paste_shape"]
    assert {"hair_flip", "hair_exclude", "hair_reset_shape"} <= set(_ids(subs["menu_hair"][3]))
    assert _ids(subs["menu_tools"][3]) == ["tool_draw", "tool_paint"]


def test_menu_a_keys_only_in_the_hotkey_column() -> None:
    every = pk.menu_items(pk.STEP_SELECT) + pk.menu_items(pk.STEP_EDIT)
    assert not [t for _i, t, _k in every if "(" in t and ")" in t and not t.startswith("Section")]
    keys = {i: k for i, _t, k in every}
    assert keys["mode_move"] == "T" and keys["mode_rotate"] == "R" and keys["mode_scale"] == "E"
    assert keys["mode_section"] == "U" and keys["handles_less"] == "-" and keys["handles_more"] == "Shift+="
    assert keys["falloff_less"] == "[" and keys["falloff_more"] == "]" and keys["pick_all"] == "Ctrl+A"
    assert keys["view_isolate"] == "I" and keys["view_frame"] == "F" and keys["op_remove"] == "Del"
    assert keys["op_paste_shape"] == "Ctrl+Shift+V" and keys["tool_draw"] == "L" and keys["tool_paint"] == "B"
    assert keys["select"] == "Esc" and keys["pick_none"] == "Esc" and keys["edit"] == "Enter"
    assert keys["pick_no_handle"] == ""          # Esc steps back to Select, it does not unpick
    labels = {**pk.menu_labels(pk.STEP_SELECT)}
    assert labels["pick_all"] == "Pick all locks" and pk.menu_labels(pk.STEP_EDIT)["pick_all"] == "Pick all handles"


def test_strip_choices_name_their_item() -> None:
    assert pk.strip_choice(pk.HANDLE_STRIP, 1) == "mode_rotate"
    assert pk.strip_choice(pk.HANDLE_STRIP, "mode_section") == "mode_section"
    assert pk.strip_choice(pk.ORIENT_STRIP, 2) == "orient_normal"
    assert pk.strip_choice(pk.HANDLE_STRIP, 9) is None and pk.strip_choice("nope", 0) is None
    assert pk.menu_fields("mode_rotate") == {"mode": "rotate"} and pk.menu_fields("pick_no_handle") == {"pick": "none"}


def test_the_new_items_ask_for_their_action() -> None:
    assert pk.menu_fields("view_isolate") == {"view": "isolate"} and pk.menu_fields("view_frame") == {"view": "frame"}
    assert pk.menu_fields("hair_flip") == {"hair": "flip"}
    assert pk.menu_fields("hair_reset_shape") == {"hair": "reset_shape"}


def test_hair_labels_follow_the_picks() -> None:
    a, b = Lock(id=1, name="a", group="g", excluded=True), Lock(id=2, name="b", group="g", root_flip=True)
    assert pk.hair_labels([a]) == {"hair_exclude": "Include in hair", "hair_flip": "Flip root"}
    assert pk.hair_labels([a, b]) == {"hair_exclude": "Exclude from hair", "hair_flip": "Flip root"}
    assert pk.hair_labels([b])["hair_flip"] == "Root back at the scalp end"


@pytest.fixture
def state(monkeypatch):
    """The state's methods on a stand-in `self`, hou mocked, the adapter faked (no Houdini)."""
    import sys
    import types
    from unittest import mock
    monkeypatch.setitem(sys.modules, "hou", sys.modules.get("hou") or mock.MagicMock())
    from apps.houdini import grooming_points_state as S
    adapter = MenuAdapter()
    calls: list = []
    fake = types.SimpleNamespace(
        read_data=adapter.read_data, write_data=adapter.write_data, isolate_ids=adapter.isolate_ids,
        set_isolate=adapter.set_isolate, set_root_flip=adapter.set_root_flip, set_excluded=adapter.set_excluded,
        frame_locks=lambda node, ids: calls.append(("frame", list(ids))),
        reset_points=lambda node, ids: calls.append(("reset", list(ids))) or {"message": "Reset"})
    monkeypatch.setattr(S, "_ga", lambda: fake)
    said: list = []
    monkeypatch.setattr(S, "_say", lambda text, important=False: said.append(text))
    me = types.SimpleNamespace(node=adapter.node, picks=pk.Picks([3, 4]), hover=None,
                               _write=lambda step, fn, c=None: fn())
    me._menu_ids = types.MethodType(S.PointsTool._menu_ids, me)
    act = types.MethodType(S.PointsTool.menu_lock_action, me)
    states = types.MethodType(S.PointsTool._menu_lock_states, me)
    return adapter, me, act, states, calls, said


def test_viewport_isolate_hide_frame(state) -> None:
    adapter, me, act, _states, calls, said = state
    act("isolate")
    assert adapter.isolated == [3, 4] and "isolated 2 locks" in said[-1]
    act("isolate")
    assert adapter.isolated is None
    act("frame")
    assert calls[-1] == ("frame", [3, 4])
    act("hide")
    data = adapter.read_data(None)
    assert not data.lock(3).visible and not data.lock(4).visible and data.lock(1).visible
    assert len(adapter.writes) == 1


def test_viewport_flip_and_exclude_toggle_on_the_picks(state) -> None:
    adapter, me, act, _states, calls, said = state
    act("exclude")
    assert all(adapter.read_data(None).lock(i).excluded for i in (3, 4))
    act("exclude")
    assert not any(adapter.read_data(None).lock(i).excluded for i in (3, 4))
    act("flip")
    assert all(adapter.read_data(None).lock(i).root_flip for i in (3, 4))


def test_viewport_reset_shape_only_on_edited_locks(state) -> None:
    adapter, me, act, _states, calls, said = state
    act("reset_shape")
    assert calls == [] and "no edited lock" in said[-1]
    data = adapter.read_data(None)
    data.lock(4).spine = [[0.0, 0.0, 0.0]] * 4
    adapter.write_data(None, data, "edit")
    act("reset_shape")
    assert calls[-1] == ("reset", [4])


def test_viewport_menu_greys_and_words_follow_the_picks(state) -> None:
    adapter, me, act, states, calls, said = state
    s = {i: {} for i, _t in pk.VIEW_ITEMS + pk.HAIR_ITEMS}
    states(s)
    assert s["view_hide"]["enable"] and not s["hair_reset_shape"]["enable"]
    assert s["hair_exclude"]["label"] == "Exclude from hair"
    me.picks = pk.Picks([])
    states(s)
    assert not s["view_hide"]["enable"]
    act("hide")
    assert said[-1] == "MONO Grooming: pick a lock first"


def test_the_template_builds_menu_a_and_binds_its_keys() -> None:
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[1] / "apps/houdini/grooming_points_state.py").read_text("utf-8")
    assert "_build_menu(menu, pk.menu_tree(), hotkeys)" in src and "pk.MENU_HOTKEYS.items()" in src
    assert src.count("t.bindHotkeyDefinitions(keys)") == 1
    assert 'self.menu_lock_action(asked.get("view") or asked["hair"])' in src
    assert "self._menu_lock_states(states)" in src


def test_a_drawn_lock_is_named_after_its_group() -> None:
    """t147 (the user's ask): a lock drawn into "hair_top" is hair_top_NN, the next free number; drawn_NN only without
    a group or in Deleted locks."""
    from tools.fx.grooming import config, logic
    p = logic.drawn_lock_prefix
    assert p("hair_top", "hair_top") == "hair_top"
    assert p("g3", "Hair top") == "Hair_top"                     # the name the artist sees, spaces made "_"
    assert p("g3", "") == "g3"
    assert p(None, None) == "drawn" and p(config.DELETED_GROUP, config.DELETED_GROUP_NAME) == "drawn"
    taken = ["hair_top_01", "hair_top_03", "drawn_01"]
    assert logic.lock_name(p("hair_top", "hair_top"), taken) == "hair_top_04"


# ---- Measure (v0.3.x Measured: only the artist's click measures, the user's pick 2026-12-08) ----
def _measure_adapter(adapter):
    calls = []

    def measure_locks(node, ids=None):
        d = adapter.read_data(None)
        got = [i for i in ids if d.lock(i) is not None and not d.lock(i).drawn]
        calls.append(("measure", list(ids)))
        return {"measured": got, "missing": []}

    def measure_again(node, ids, drop_edits=False):
        calls.append(("again", list(ids), drop_edits))
        if not drop_edits:
            return {"measured": [], "missing": [], "needs_confirm": True, "warn": "drops the Section edits"}
        return {"measured": list(ids), "missing": [], "needs_confirm": False, "warn": ""}
    adapter.measure_locks, adapter.measure_again = measure_locks, measure_again
    return calls


def test_measure_from_the_lock_menu_measures_that_lock(panel) -> None:
    adapter, ui, c = panel
    calls = _measure_adapter(adapter)
    menu, _ = _menu_texts(ui, (ctl.SEL_LOCKS, 1))
    next(a for a in menu.actions() if a.text() == "Measure from the mesh").trigger()
    assert calls == [("measure", [1])]


def test_a_drawn_lock_has_no_measure_and_a_measured_one_measures_again(panel) -> None:
    adapter, ui, c = panel
    _menu, texts = _menu_texts(ui, (ctl.SEL_LOCKS, 5))
    assert "Measure from the mesh" not in texts and "Measure again from the mesh" not in texts
    from tools.fx.grooming import ui as U
    item = ui._rows[(ctl.SEL_LOCKS, 1)]
    item.setData(U.COL_NAME, U.ROLE_ROW, dict(item.data(U.COL_NAME, U.ROLE_ROW), measured=True))
    _menu, texts = _menu_texts(ui, (ctl.SEL_LOCKS, 1))
    assert "Measure again from the mesh" in texts and "Measure from the mesh" not in texts


def test_measure_again_asks_once_then_the_second_click_goes_on(panel) -> None:
    adapter, ui, c = panel
    calls = _measure_adapter(adapter)
    assert not c.measure_again([1])
    assert c.measure_again([1])
    assert calls == [("again", [1], False), ("again", [1], True)]


def test_lock_menu_whorl_submenu(panel) -> None:
    """Whorls tagged by hand (2026-12-10): the lock menu's Whorl › makes, adds, removes and deletes."""
    adapter, ui, c = panel
    menu, _texts = _menu_texts(ui, (ctl.SEL_LOCKS, 1))
    sub = next(a.menu() for a in menu.actions() if a.text() == "Whorl")
    words = [a.text() for a in sub.actions() if a.text()]
    assert words[0] == "Make whorl of 1 lock" and "Remove from whorl" in words
