"""t247: rename a lock in the LOCKS tree (the user, 2026-12-17: "chưa có rename lock à", "thêm thao tác click
double"): double-click its name, F2 on its row, or Rename in the row's menu."""
from __future__ import annotations

import pytest

from tools.fx.grooming import controller as ctl
from tools.fx.grooming import logic
from tools.fx.grooming.model import GroomData, Lock, Orphan

from test_grooming_controller import app, prefs  # noqa: F401  (pytest fixtures)
from test_grooming_t147_menus import DRAWN, MenuAdapter, RecordingView


def _groom() -> GroomData:
    return GroomData(locks=[Lock(id=1, name="fringe_01", group="f"), Lock(id=2, name="fringe_02", group="f"),
                            Lock(id=5, name="drawn_05", group="f", **DRAWN)],
                     orphans=[Orphan(id=9, name="back_old", group="f")])


# ---- model ----
def test_a_mesh_lock_keeps_its_pieces_name() -> None:
    data = _groom()
    assert data.rename_lock(1, "  bang   left ") == "fringe_01"
    lk = data.lock(1)
    assert (lk.name, lk.mesh_name) == ("bang left", "fringe_01")
    data.rename_lock(1, "bang")
    assert (data.lock(1).name, data.lock(1).mesh_name) == ("bang", "fringe_01")


def test_back_to_the_pieces_name_is_as_never_renamed() -> None:
    data = _groom()
    before = data.to_json()
    data.rename_lock(1, "bang")
    data.rename_lock(1, "fringe_01")
    assert data.lock(1).mesh_name == "" and data.to_json() == before


def test_a_drawn_lock_has_no_piece_name() -> None:
    data = _groom()
    data.rename_lock(5, "wisp")
    assert (data.lock(5).name, data.lock(5).mesh_name) == ("wisp", "")


def test_a_rename_marks_no_region_out_of_date() -> None:
    data = _groom()
    data.rename_lock(1, "bang")
    assert not data.regions_stale and not data.stale_why and data.pending_split(take=False) in (None, set())


@pytest.mark.parametrize("name, why", [
    ("", "needs a name"), ("   ", "needs a name"),
    ("fringe_02", "a lock is already named fringe_02"),
    ("back_old", "a missing lock is named back_old"),
])
def test_refused_names(name, why) -> None:
    data = _groom()
    before = data.to_json()
    with pytest.raises(ValueError, match=why):
        data.rename_lock(1, name)
    assert data.to_json() == before


def test_another_locks_piece_name_is_held_too() -> None:
    data = _groom()
    data.rename_lock(1, "bang")
    with pytest.raises(ValueError, match="fringe_01 is the hair mesh piece of bang"):
        data.rename_lock(5, "fringe_01")


def test_detect_still_finds_a_renamed_lock() -> None:
    data = _groom()
    data.rename_lock(1, "bang")
    data.lock(1).length = 1.0
    piece = logic.MeshPiece(index=0, name="fringe_01", root=(0.0, 0.0, 0.0), length=1.0, direction=(0.0, -1.0, 0.0))
    report = logic.match_locks([piece], data.locks, 10)
    assert [(m.lock_id, m.status) for m in report.matches] == [(1, "ok")]


# ---- controller ----
class RenameAdapter(MenuAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.published: dict[int, tuple[str, str]] = {}

    def published_prim(self, node, lock_id):
        return self.published.get(lock_id)


@pytest.fixture
def env():
    adapter = RenameAdapter()
    view = RecordingView()
    c = ctl.GroomController(adapter, view, adapter.node)
    adapter.writes.clear()
    return adapter, view, c


def _data(adapter) -> GroomData:
    return adapter.read_data(None)


def test_rename_is_one_write_and_says_so(env) -> None:
    adapter, view, c = env
    assert c.rename_lock(1, "bang")
    assert len(adapter.writes) == 1 and "rename lock" in adapter.writes[0]
    assert _data(adapter).lock(1).name == "bang" and _data(adapter).lock(2).name == "fringe_02"
    assert view.messages[-1] == ("Renamed fringe_01 to bang", False)


@pytest.mark.parametrize("name, why", [("", "needs a name"), ("back_01", "already named back_01"),
                                       ("back_old", "a missing lock is named")])
def test_a_refused_rename_writes_nothing_and_says_why(env, name, why) -> None:
    adapter, view, c = env
    assert not c.rename_lock(1, name)
    assert adapter.writes == [] and _data(adapter).lock(1).name == "fringe_01"
    text, error = view.messages[-1]
    assert error and text.startswith("Not renamed: ") and why in text


def test_the_same_name_writes_nothing(env) -> None:
    adapter, _view, c = env
    assert not c.rename_lock(1, " fringe_01 ")
    assert adapter.writes == []


def test_a_published_lock_says_materials_need_binding_again(env) -> None:
    adapter, view, c = env
    adapter.published[1] = ("v003", "Fringe/fringe_01")
    assert c.rename_lock(1, "bang")
    assert view.messages[-1][0] == ("Renamed fringe_01 to bang; v003 has it as /groom/Fringe/fringe_01: materials "
                                    "bound there need binding again")


def test_renamed_back_to_the_published_name_says_nothing_of_materials(env) -> None:
    adapter, view, c = env
    adapter.published[1] = ("v003", "Fringe/fringe_01")
    c.rename_lock(1, "bang")
    c.rename_lock(1, "fringe_01")
    assert view.messages[-1][0] == "Renamed bang to fringe_01"


def test_two_names_of_one_usd_prim_are_said(env) -> None:
    adapter, view, c = env
    assert c.rename_lock(2, "toc mai") and c.rename_lock(1, "toc_mai")     # not refused: usd_paths numbers one
    assert "in the USD" not in view.messages[-1][0]                        # the valid name keeps its prim
    assert c.rename_lock(2, "toc.mai")
    assert view.messages[-1][0].endswith("in the USD it is toc_mai_2 (another lock has toc_mai)")


def test_rename_is_bound(env) -> None:
    names = []

    class UI:
        def on(self, name, fn):
            names.append(name)
    ctl.bind(UI(), env[2])
    assert "rename_lock" in names


# ---------------------------------------------------------------------------
# The panel, offscreen
# ---------------------------------------------------------------------------
@pytest.fixture
def panel(app, prefs, env):
    from tools.fx.grooming.ui import GroomingUI
    adapter, _view, _c = env
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(760, 900)
    ui.show()
    ui.activateWindow()
    app.processEvents()
    adapter.writes.clear()
    yield adapter, ui, c
    ui.close()
    ui.deleteLater()


def _editor(ui):
    from PySide6.QtWidgets import QLineEdit
    return next((w for w in ui._tree.findChildren(QLineEdit) if w.isVisible()), None)


def _type(app, ui, text, end):
    from PySide6.QtTest import QTest
    editor = _editor(ui)
    assert editor is not None
    editor.setFocus()
    editor.selectAll()
    QTest.keyClicks(editor, text)
    QTest.keyClick(editor, end)
    app.processEvents()
    app.processEvents()


def _double_click(app, ui, pos):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    view = ui._tree.viewport()
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    QTest.mouseDClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    app.processEvents()


def _name_pos(ui, lock_id):
    """A point on the lock's name: just right of its Skin and Guide cells."""
    from PySide6.QtCore import QPoint
    from tools.fx.grooming import ui_stack as ST
    tree = ui._tree
    item = ui._rows[(ctl.SEL_LOCKS, lock_id)]
    tree.scrollToItem(item)
    rect = ST._name_rect(tree, item)
    cells = ST.cell_rects(tree.z, rect, item.data(0, 0x0100))
    return QPoint(max(r.right() for r in cells.values()) + tree.z.px(14), rect.center().y())


def test_double_click_on_the_name_renames(panel, app) -> None:
    from PySide6.QtCore import Qt
    adapter, ui, _c = panel
    _double_click(app, ui, _name_pos(ui, 1))
    editor = _editor(ui)
    assert editor is not None and editor.text() == "fringe_01"
    assert editor.geometry().left() >= _name_pos(ui, 1).x() - ui._tree.z.px(16)   # beside the cells, not over them
    _type(app, ui, "bang", Qt.Key.Key_Return)
    assert _data(adapter).lock(1).name == "bang"
    assert ui._rows[(ctl.SEL_LOCKS, 1)].text(0) == "bang"


def test_esc_leaves_the_old_name(panel, app) -> None:
    from PySide6.QtCore import Qt
    adapter, ui, _c = panel
    _double_click(app, ui, _name_pos(ui, 1))
    _type(app, ui, "bang", Qt.Key.Key_Escape)
    assert _editor(ui) is None and adapter.writes == [] and ui._rows[(ctl.SEL_LOCKS, 1)].text(0) == "fringe_01"


def test_a_click_elsewhere_keeps_the_typed_name(panel, app) -> None:
    from PySide6.QtTest import QTest
    adapter, ui, _c = panel
    _double_click(app, ui, _name_pos(ui, 1))
    editor = _editor(ui)
    editor.selectAll()
    QTest.keyClicks(editor, "bang")
    ui._tree.setFocus()
    app.processEvents()
    app.processEvents()
    assert _data(adapter).lock(1).name == "bang"


def test_an_empty_name_is_refused_with_a_line(panel, app) -> None:
    from PySide6.QtCore import Qt
    adapter, ui, _c = panel
    _double_click(app, ui, _name_pos(ui, 1))
    editor = _editor(ui)
    editor.clear()
    from PySide6.QtTest import QTest
    QTest.keyClick(editor, Qt.Key.Key_Return)
    app.processEvents()
    app.processEvents()
    assert adapter.writes == [] and ui._rows[(ctl.SEL_LOCKS, 1)].text(0) == "fringe_01"
    assert "needs a name" in ui.message()


def test_f2_renames_the_current_lock_from_any_column(panel, app) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    adapter, ui, c = panel
    tree = ui._tree
    tree.setCurrentItem(ui._rows[(ctl.SEL_LOCKS, 2)], 1)     # the status column is the current one
    tree.setFocus()
    QTest.keyClick(tree, Qt.Key.Key_F2)
    app.processEvents()
    assert _editor(ui) is not None and _editor(ui).text() == "fringe_02"
    _type(app, ui, "tail", Qt.Key.Key_Return)
    assert _data(adapter).lock(2).name == "tail"


def test_the_menus_rename_renames_only_the_row_clicked(panel, app) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMenu
    adapter, ui, c = panel
    c.select(ctl.SEL_LOCKS, (1, 2, 3))
    ui.set_selection(c.selection)
    menu = QMenu()
    ui._fill_row_menu(ui._rows[(ctl.SEL_LOCKS, 2)], menu)
    next(a for a in menu.actions() if a.text() == "Rename    F2").trigger()
    app.processEvents()
    _type(app, ui, "tail", Qt.Key.Key_Return)
    assert [lk.name for lk in _data(adapter).locks][:3] == ["fringe_01", "tail", "back_01"]


def test_the_cells_and_the_eye_keep_their_double_click(panel, app) -> None:
    from PySide6.QtCore import QPoint
    from tools.fx.grooming import ui_stack as ST
    adapter, ui, _c = panel
    tree = ui._tree
    item = ui._rows[(ctl.SEL_LOCKS, 1)]
    rect = ST._name_rect(tree, item)
    for cell in ST.cell_rects(tree.z, rect, item.data(0, 0x0100)).values():
        _double_click(app, ui, cell.center())
        assert _editor(ui) is None
        item = ui._rows[(ctl.SEL_LOCKS, 1)]
    eye = tree.visualRect(tree.indexFromItem(item, 2)).center()
    _double_click(app, ui, QPoint(eye.x(), rect.center().y()))
    assert _editor(ui) is None


def _with_child(ui, lock_id):
    """A lock row with a row under it, as one with effects."""
    from PySide6.QtWidgets import QTreeWidgetItem
    item = ui._rows[(ctl.SEL_LOCKS, lock_id)]
    child = QTreeWidgetItem()
    child.setData(0, 0x0100, {"kind": "note", "id": "x", "name": "x"})
    ui._filling = True
    item.addChild(child)
    ui._filling = False
    return item


@pytest.mark.parametrize("open_", [False, True])
def test_the_name_neither_folds_nor_opens_the_row(panel, app, open_) -> None:
    adapter, ui, _c = panel
    item = _with_child(ui, 1)
    item.setExpanded(open_)
    app.processEvents()
    _double_click(app, ui, _name_pos(ui, 1))
    assert _editor(ui) is not None
    assert ui._rows[(ctl.SEL_LOCKS, 1)].isExpanded() == open_


def test_the_fold_arrow_opens_no_editor(panel, app) -> None:
    from PySide6.QtCore import QPoint
    adapter, ui, _c = panel
    item = _with_child(ui, 1)
    app.processEvents()
    rect = ui._tree.visualRect(ui._tree.indexFromItem(item, 0))
    _double_click(app, ui, QPoint(rect.left() - ui._tree.indentation() // 2, rect.center().y()))
    assert _editor(ui) is None


def test_a_double_click_on_a_group_row_is_as_before(panel, app) -> None:
    from tools.fx.grooming import ui_stack as ST
    adapter, ui, _c = panel
    item = ui._rows[(ctl.SEL_GROUP, "fringe")]
    was = item.isExpanded()
    _double_click(app, ui, ST._name_rect(ui._tree, item).center())
    assert _editor(ui) is None and ui._rows[(ctl.SEL_GROUP, "fringe")].isExpanded() != was


# ---------------------------------------------------------------------------
# Whatever finds a lock by its name finds a renamed one (the adapter's hou-free parts)
# ---------------------------------------------------------------------------
def test_cooked_pieces_go_to_the_renamed_lock() -> None:
    from apps.houdini import grooming_adapter as ga
    data = _groom()
    data.rename_lock(1, "bang")
    data.rename_lock(2, "tail")
    for lk in data.locks:
        lk.length = 0.2
    pieces = [("fringe_02", (5.0, 0.0, 0.0), 0.2), ("fringe_01", (9.0, 0.0, 0.0), 0.2)]   # moved: only by name
    assert ga.assign_pieces(pieces, data.locks[:2]) == [2, 1]


def test_a_new_piece_named_like_a_renamed_lock_gets_its_own_name() -> None:
    from apps.houdini import grooming_adapter as ga
    from tools.fx.grooming.logic import DetectReport, Match, MeshPiece
    data = _groom()
    data.locks = data.locks[:1]
    data.rename_lock(1, "bang")
    piece = lambda i, name, x: MeshPiece(index=i, name=name, root=(x, 0, 0), length=0.2, direction=(0.0, -1.0, 0.0))  # noqa: E731
    report = DetectReport(matches=[Match(0, 1, "ok"), Match(1, 20, "new")])
    out = ga.apply_detect(data, [piece(0, "fringe_01", 0.0), piece(1, "bang", 3.0)], ["f", "f"], report)
    assert [(lk.id, lk.name, lk.mesh_name) for lk in out.locks] == [(1, "bang", "fringe_01"), (20, "bang_2", "bang")]


def test_edits_from_a_publish_reach_a_lock_renamed_since() -> None:
    from apps.houdini import grooming_adapter as ga
    published = _groom()
    published.lock(1).handles = 5
    data = _groom()
    data.rename_lock(1, "bang")
    data.rename_lock(5, "wisp")
    out, got = ga.spines_from_publish(data, GroomData.from_json(published.to_json()))   # as read from the publish
    assert out.lock(1).handles == 5 and got["not_found"] == []
    assert [lk.id for lk in out.locks] == [1, 2, 5]        # the drawn lock is not brought in a second time


# ---------------------------------------------------------------------------
# A click on a row's name puts the picked cell down (the user's ask, 2026-12-17)
# ---------------------------------------------------------------------------
ROWS = [(ctl.SEL_LOCKS, 1), (ctl.SEL_GROUP, "fringe"), (ctl.SEL_DEFAULTS, "")]


from tools.fx.grooming.ui import ROLE_ROW  # noqa: E402


def _row(ui, key) -> dict:
    return ui._rows[key].data(0, ROLE_ROW)


def _name_of(ui, key):
    """A point on a row's name: right of its cells."""
    from PySide6.QtCore import QPoint
    from tools.fx.grooming import ui_stack as ST
    tree = ui._tree
    item = ui._rows[key]
    tree.scrollToItem(item)
    return QPoint(ST.name_left(tree, item) + tree.z.px(14), tree.visualItemRect(item).center().y())


def _click(app, ui, pos, button="left", mods="NoModifier") -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    b = Qt.MouseButton.RightButton if button == "right" else Qt.MouseButton.LeftButton
    QTest.mouseClick(ui._tree.viewport(), b, getattr(Qt.KeyboardModifier, mods), pos)
    app.processEvents()


def _picked(app, ui, c, key, cell="guide") -> None:
    c.pick_cell(*key, cell)
    app.processEvents()
    assert c.cell_row == key and _row(ui, key)["cell_cur"]


@pytest.mark.parametrize("key", ROWS)
def test_a_click_on_the_name_puts_the_cell_down(panel, app, key) -> None:
    adapter, ui, c = panel
    never = c.effects_head(c.data())
    _picked(app, ui, c, key)
    item, open_ = ui._rows[key], ui._rows[key].isExpanded()
    _click(app, ui, _name_of(ui, key))
    assert c.cell_row is None and c.stack_target()["kind"] == ""
    assert ui._rows[key] is item and item.isExpanded() == open_     # in place: nothing built again
    assert not _row(ui, key)["cell_cur"] and ui._stack_owner is None and ui._stack_cell == "skin"
    assert c.cell_of(*key) == "guide" and _row(ui, key)["cell"] == "guide"    # its stack stays open
    assert not [item.child(k) for k in range(item.childCount()) if item.child(k).data(0, ROLE_ROW).get("owner_cur")]
    assert c.selection[0] == key[0] and adapter.writes == []
    if key[0] != ctl.SEL_LOCKS:                                     # the head says what it did before any pick
        assert c.effects_head(c.data())["target"] != "" and never is not None
    c.view.show_tree(c.tree_rows(c.data()))                         # the next refresh agrees: no rebuild either
    assert ui._rows[key] is item and not _row(ui, key)["cell_cur"]


def test_another_rows_name_puts_the_cell_down_and_the_shelf_follows_the_selection(panel, app) -> None:
    _adapter, ui, c = panel
    _picked(app, ui, c, (ctl.SEL_LOCKS, 1))
    _click(app, ui, _name_of(ui, (ctl.SEL_LOCKS, 2)))
    assert c.cell_row is None and c.selection == (ctl.SEL_LOCKS, (2,))
    assert c.add_target(c.data()) == ("locks", (2,))
    assert not any(_row(ui, k).get("cell_cur") for k in ui._rows if k[0] in ("locks", "group", "defaults"))


@pytest.mark.parametrize("mods", ["ShiftModifier", "ControlModifier"])
def test_shift_and_ctrl_clicks_put_it_down_and_keep_their_selection(panel, app, mods) -> None:
    _adapter, ui, c = panel
    _picked(app, ui, c, (ctl.SEL_LOCKS, 1))
    _click(app, ui, _name_of(ui, (ctl.SEL_LOCKS, 2)), mods=mods)
    assert c.cell_row is None and sorted(c.selection[1]) == [1, 2]


def test_double_click_after_a_picked_cell_renames_and_esc_leaves_it_down(panel, app) -> None:
    from PySide6.QtCore import Qt
    adapter, ui, c = panel
    key = (ctl.SEL_LOCKS, 1)
    _picked(app, ui, c, key)
    _double_click(app, ui, _name_of(ui, key))
    assert _editor(ui) is not None and _editor(ui).text() == "fringe_01" and c.cell_row is None
    _type(app, ui, "bang", Qt.Key.Key_Escape)
    assert _editor(ui) is None and c.cell_row is None and adapter.writes == []


def test_other_clicks_leave_the_picked_cell(panel, app) -> None:
    from PySide6.QtCore import QPoint
    from tools.fx.grooming import ui_stack as ST
    _adapter, ui, c = panel
    key = (ctl.SEL_LOCKS, 1)
    _with_child(ui, 2)
    tree = ui._tree

    def y(k):
        return tree.visualItemRect(ui._rows[k]).center().y()

    def column(k, col):
        return QPoint(tree.visualRect(tree.indexFromItem(ui._rows[k], col)).center().x(), y(k))

    other = (ctl.SEL_LOCKS, 2)
    arrow = QPoint(tree.visualRect(tree.indexFromItem(ui._rows[other], 0)).left() - tree.indentation() // 2, y(other))
    _picked(app, ui, c, key)
    for where, button in ((column(other, 1), "left"), (column(other, 2), "left"), (arrow, "left"),
                          (_name_of(ui, other), "right")):
        _click(app, ui, where, button)
        assert c.cell_row == key, (where, button)
    item = ui._rows[other]
    for cell, rect in ST.cell_rects(tree.z, ST._name_rect(tree, item), item.data(0, ROLE_ROW)).items():
        _click(app, ui, rect.center())
        assert c.cell_row == other and c.cell_of(*other) == cell
