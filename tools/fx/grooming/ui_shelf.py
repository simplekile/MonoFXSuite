"""
MONO Grooming panel: the shelf over the lock tree and the menus that add, move and copy effects (t231).

The user's pick (2026-12-16): mockup D, "the shelf". Filled buttons, an icon and a word each, for the cell picked in the
tree: Skin = Density, Paint mask, Fill mask; Guide = the effect kinds. The head over it says where a click adds ("adds to
hair_bang, Guide"). A button can also be dragged onto any row. The + of a row and a right click on a cell open the same
menus: Skin (`skin_menu`) and Guide (`add_effect_menu`, with a search field and groups, so it holds with 30 effects).
Off by default (the user, 2026-12-16): Display > Effect shelf shows it with its "adds to" line. So everything it adds is in
the cells' menus and the menu bar too, and texts name those, not the shelf.
The shelf keeps one height for both cells: picking a cell never moves the rows under the mouse.
Not built (the user): pinning an effect on the shelf, saved effects.
No data is kept here: drawing, hit tests and events fired through `ui._fire`.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QMenu, QToolButton, QWidget, QWidgetAction

from tools.fx.auto_material.ui import ACCENT, TEXT_LABEL, TEXT_PRIMARY
from tools.fx.grooming import ui_look as K
from tools.fx.grooming.cells import CELL_GUIDE, CELL_SKIN, CELL_WORDS
from tools.fx.grooming.effects_panel import ADD_GROUPS, ADD_LABELS, KIND_LINES, KIND_TIPS, KIND_WORDS

KIND_MIME = "application/x-monofx-groom-effect"
SKIN_TOOLS = (("density", "layers", "Density", "New density layer on the row picked: its own roots per cm²"),
              ("paint", "fx-brush", "Paint mask", "New paint mask on the selected density layer: where it applies"),
              ("fill", "fx-fill", "Fill mask", "New fill mask on the selected density layer: one value over all the"
                                               " skin"))


def _ui():
    from tools.fx.grooming import ui as U
    return U


def _kind_icon(ui, kind: str, px: int = 15, color: str = TEXT_LABEL):
    from tools.fx.grooming.ui_effects import KIND_ICON
    return K._crisp_icon(KIND_ICON[kind], ui.z.px(px), color)


class _ShelfButton(QToolButton):
    """A shelf button: a click adds to the picked row; an effect kind can also be dragged onto a row of the tree."""

    def __init__(self, ui, kind: str | None) -> None:
        super().__init__()
        self._ui, self._kind = ui, kind
        self._from: QPoint | None = None

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._from = e.position().toPoint() if e.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if (self._kind and self._from is not None and e.buttons() & Qt.MouseButton.LeftButton
                and (e.position().toPoint() - self._from).manhattanLength() >= QApplication.startDragDistance()):
            self._from = None
            self.setDown(False)         # the press became a drag: no click on its release
            drag = QDrag(self)
            data = QMimeData()
            data.setData(KIND_MIME, self._kind.encode())
            drag.setMimeData(data)
            drag.setPixmap(self.grab())
            drag.setHotSpot(e.position().toPoint())
            drag.exec(Qt.DropAction.CopyAction)
            return
        super().mouseMoveEvent(e)


class Shelf(QWidget):
    """The buttons of both cells, one set shown; wrapped to the width, the height of the taller set."""

    def __init__(self, ui) -> None:
        super().__init__()
        self._ui = ui
        self.cell = CELL_SKIN
        self.sets: dict[str, dict[str, QToolButton]] = {CELL_SKIN: {}, CELL_GUIDE: {}}
        for key, icon, word, tip in SKIN_TOOLS:
            fire = (lambda: ui._fire("add_density_layer")) if key == "density" else \
                (lambda k=key: ui._fire("add_mask_layer", k))
            self._button(CELL_SKIN, key, K._crisp_icon(icon, ui.z.px(15), TEXT_LABEL), word, tip, fire)
        for kind, word in ADD_LABELS.items():
            self._button(CELL_GUIDE, kind, _kind_icon(ui, kind), word,
                         f"{KIND_TIPS[kind]}. Click: add it to the row picked. Drag: onto any row",
                         lambda k=kind: ui._fire("effects_add", k), kind)
        self.set_cell(CELL_SKIN)

    def _button(self, cell: str, key: str, icon, word: str, tip: str, fire, kind: str | None = None) -> None:
        z = self._ui.z
        b = _ShelfButton(self._ui, kind)
        b.setParent(self)
        b.setObjectName("ShelfButton")
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setIcon(icon)
        b.setIconSize(QSize(z.px(15), z.px(15)))
        b.setText(f" {word}")
        b.setToolTip(tip)
        b.setAccessibleName(f"Add {word}")
        b.clicked.connect(lambda: fire())
        self.sets[cell][key] = b

    def _plan(self, cell: str, width: int) -> list[tuple[QToolButton, int, int]]:
        gap, x, y = self._ui.z.px(6), 0, 0
        h = self._row_h()
        out = []
        for b in self.sets[cell].values():
            w = b.sizeHint().width()
            if x and x + w > width:
                x, y = 0, y + h + gap
            out.append((b, x, y))
            x += w + gap
        return out

    def _row_h(self) -> int:
        return max(24, self._ui.z.px(28))

    def _height(self, width: int) -> int:
        return max(self._plan(c, width)[-1][2] for c in self.sets) + self._row_h()

    def refit(self) -> None:
        for cell in self.sets:
            for b, x, y in self._plan(cell, max(self.width(), 1)):
                b.setGeometry(x, y, min(b.sizeHint().width(), max(self.width(), 1)), self._row_h())
        self.setFixedHeight(self._height(max(self.width(), 1)))

    def set_cell(self, cell: str) -> None:
        self.cell = cell
        for c, buttons in self.sets.items():
            for b in buttons.values():
                b.setVisible(c == cell)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.refit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refit()                # the sheet's font is on the buttons only now

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._ui.z.px(200), self._height(max(self.width(), self._ui.z.px(200))))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(max(b.sizeHint().width() for s in self.sets.values() for b in s.values()), self._row_h())


def build_shelf(ui) -> QWidget:
    shelf = Shelf(ui)
    ui._shelf = shelf
    ui._layer_tools = shelf.sets[CELL_SKIN]
    ui._fx_tools = shelf.sets[CELL_GUIDE]
    return shelf


def set_target(ui) -> None:
    """The head's "adds to hair_bang, Guide": the row the shelf's buttons add to."""
    label = getattr(ui, "_stack_on", None)
    if label is None:
        return
    cell = getattr(ui, "_stack_cell", CELL_SKIN)
    head = (getattr(ui, "_fx_data", None) or ([], {}))[1]
    name = head.get("target" if cell == CELL_GUIDE else "skin_target") or "All locks"
    label.set_forms(f"adds to {name}, {CELL_WORDS[cell]}", f"to {name}", CELL_WORDS[cell])
    label.setToolTip(f"The buttons under this line add to {name}'s {CELL_WORDS[cell]} cell. Pick another row or cell to"
                     " change it")


def sheet(z) -> str:
    U = _ui()
    p, b = z.px, K._border_px(z.scale)
    return f"""
    {U.ROOT} QToolButton#ShelfButton {{ background: {K.BUTTON}; color: {TEXT_PRIMARY}; border: {b}px solid transparent;
        border-radius: {p(6)}px; padding: 0px {p(7)}px; font-size: {p(14)}px; }}
    {U.ROOT} QToolButton#ShelfButton:hover {{ background: {K.BUTTON_HOVER}; }}
    {U.ROOT} QToolButton#ShelfButton:pressed {{ background: {K.BUTTON_PRESSED}; }}
    {U.ROOT} QToolButton#ShelfButton:disabled {{ background: {K.BUTTON_DISABLED}; color: {U.TEXT_META}; }}
    {U.ROOT} QLabel#DropTag {{ background: {U.BG_RAISED}; color: {TEXT_PRIMARY}; border: {b}px solid {ACCENT};
        border-radius: {p(6)}px; padding: {p(4)}px {p(8)}px; font-size: {p(14)}px; }}
"""


# ---------------------------------------------------------------------------
# The tag beside the mouse while an effect is dragged: what the drop would do
# ---------------------------------------------------------------------------
def show_tag(tree, pos: QPoint, text: str) -> None:
    tag = getattr(tree, "_drop_tag", None)
    if not text:
        if tag is not None:
            tag.hide()
        return
    if tag is None:
        tag = QLabel(tree.viewport())
        tag.setObjectName("DropTag")
        tag.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        tag.setWordWrap(True)
        tree._drop_tag = tag
    view = tree.viewport()
    if tag.text() != text:
        tag.setText(text)
    tag.ensurePolished()
    one = tag.fontMetrics().horizontalAdvance(text) + tree.z.px(24)
    width = min(one, view.width() - 8)
    height = tag.heightForWidth(width)
    tag.resize(width, height if height > 0 else tag.sizeHint().height())
    x = min(max(4, pos.x() + tree.z.px(14)), max(4, view.width() - width - 4))
    y = pos.y() + tree.z.px(18)
    if y + tag.height() > view.height():
        y = max(0, pos.y() - tag.height() - tree.z.px(8))
    tag.move(x, y)
    tag.show()
    tag.raise_()


# ---------------------------------------------------------------------------
# Menus
# ---------------------------------------------------------------------------
class _SearchKeys(QObject):
    """The search field's keys in its menu: Up / Down light an effect, Enter adds the lit one, Esc closes."""

    def __init__(self, menu: QMenu, kinds: dict) -> None:
        super().__init__(menu)
        self._menu, self._kinds = menu, kinds

    def shown(self) -> list:
        return [a for a in self._kinds.values() if a.isVisible()]

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() not in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            return False
        key = event.key()
        if key not in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            return False
        event.accept()
        if event.type() == QEvent.Type.ShortcutOverride:
            return True
        shown = self.shown()
        lit = self._menu.activeAction()
        at = shown.index(lit) if lit in shown else -1
        if key == Qt.Key.Key_Escape:
            self._menu.close()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if shown:
                pick = shown[max(at, 0)]
                self._menu.close()
                pick.trigger()
        elif shown:
            step = 1 if key == Qt.Key.Key_Down else -1
            self._menu.setActiveAction(shown[(at + step) % len(shown) if at >= 0 else (0 if step > 0 else -1)])
            obj.setFocus()
        return True


def head_action(menu: QMenu, text: str):
    act = menu.addAction(text)
    act.setEnabled(False)
    return act


def add_effect_menu(ui, menu: QMenu, words: str, row=None) -> QMenu:
    """"Add an effect to hair_bang, 20 locks": a search field, then the kinds in groups. The search reads the kinds'
    names and their short lines ("wav" finds Frizz); Enter adds the lit one. `row`: where it adds (None: the row picked)."""
    z = ui.z
    head_action(menu, f"Add an effect to {words}" if words else "Add an effect")
    field = QLineEdit()
    field.setPlaceholderText("Search effects")
    field.setAccessibleName("Search effects")
    field.setClearButtonEnabled(True)
    field.setMinimumHeight(max(24, z.px(30)))
    holder = QWidgetAction(menu)
    holder.setDefaultWidget(field)
    menu.addAction(holder)
    kinds: dict[str, Any] = {}
    groups = []
    for title, members in ADD_GROUPS:
        head = head_action(menu, title)
        mine = []
        for kind in members:
            act = menu.addAction(_kind_icon(ui, kind, 16), f"{ADD_LABELS[kind]}\t{KIND_WORDS[kind]}")
            act.setToolTip(KIND_TIPS[kind])
            act.triggered.connect(lambda _c=False, k=kind: ui._fire("effects_add", k, *((row,) if row else ())))
            kinds[kind] = act
            mine.append(act)
        groups.append((head, mine))
    none = head_action(menu, "No effect has that name")
    none.setVisible(False)

    def narrow(text: str) -> None:
        text = text.strip().lower()
        for kind, act in kinds.items():
            act.setVisible(not text or any(text in s.lower() for s in (
                ADD_LABELS[kind], KIND_WORDS[kind], KIND_LINES[kind], KIND_TIPS[kind])))
        for head, mine in groups:
            head.setVisible(any(a.isVisible() for a in mine))
        shown = [a for a in kinds.values() if a.isVisible()]
        none.setVisible(not shown)
        menu.setActiveAction(shown[0] if text and shown else None)
        field.setFocus()

    field.textChanged.connect(narrow)
    field.installEventFilter(_SearchKeys(menu, kinds))
    menu.aboutToShow.connect(lambda: QTimer.singleShot(0, field.setFocus))
    menu.setToolTipsVisible(True)
    menu.search, menu.kinds = field, kinds     # what a test and the guide read
    return menu


def skin_menu(ui, menu: QMenu, words: str, row: dict | None = None) -> QMenu:
    """"Skin of hair_bang, 20 locks": a density layer, and masks on the row's density layers."""
    z = ui.z
    head_action(menu, f"Skin of {words}")
    menu.addAction(K._crisp_icon("layers", z.px(16), TEXT_LABEL), "Add density\troots per cm²").triggered.connect(
        lambda: ui._fire("add_density_layer"))
    mask_actions(ui, menu, "Add", row)
    return menu


def mask_actions(ui, menu: QMenu, verb: str, row: dict | None) -> None:
    """"Add paint mask", "Add fill mask" on the density layers of `row`: the only one at once, several in a submenu by
    name; none: greyed, saying why. (The mask's own layer picked is no help here: opening a cell's menu picks the row.)"""
    z = ui.z
    layers = [r for r in (row or {}).get("layers", []) if r.get("layer") != "base"]
    for key, icon, word in (("paint", "fx-brush", "paint mask"), ("fill", "fx-fill", "fill mask")):
        ic, text = K._crisp_icon(icon, z.px(16), TEXT_LABEL), f"{verb} {word}"
        if len(layers) > 1:
            sub = QMenu(text, menu)
            sub.setIcon(ic)
            for r in layers:
                sub.addAction(r["name"]).triggered.connect(
                    lambda _c=False, k=key, i=r["id"]: ui._fire("add_mask_layer", k, i))
            menu.addMenu(sub)
            continue
        act = menu.addAction(ic, f"{text}\t" + (f"on {layers[0]['name']}" if layers else "needs a density layer"))
        act.setEnabled(bool(layers))
        if layers:
            act.triggered.connect(lambda _c=False, k=key, i=layers[0]["id"]: ui._fire("add_mask_layer", k, i))


def row_words(row: dict) -> str:
    """"hair_bang, 20 locks", "hair_bang_05": a tree row in a menu's head."""
    if row.get("kind") == "locks":
        return row.get("name", "")
    n = row.get("count")
    if n is None:
        n = len(row.get("children", []))
    return f"{row.get('name', '')}, {n} lock{'s' if n != 1 else ''}"


def cell_menu(ui, row: dict, cell: str, menu: QMenu) -> QMenu:
    """The right click on a cell, and the +: what can be added there."""
    words = row_words(row)
    target = None
    if row["kind"] == "locks":
        _kind, ids = ui._targets(row)
        if len(ids) > 1:
            words, target = f"{len(ids)} locks", ("locks", tuple(ids))
    if cell == CELL_GUIDE:
        return add_effect_menu(ui, menu, words, target or (row["kind"], "" if row["kind"] == "defaults" else row["id"]))
    return skin_menu(ui, menu, words, row)


def open_cell_menu(ui, row: dict, cell: str, at: QPoint) -> None:
    """Pick the cell (several locks picked stay picked), then its menu at `at` (global)."""
    ui._fire("pick_cell", row["kind"], row["id"], cell, keep=True)
    if not ui.is_alive():
        return
    cell_menu(ui, row, cell, ui._menu()).exec(at)


def to_menu(ui, parent: QMenu, title: str, icon: str, event: str, eid: int, owner: tuple | None) -> QMenu:
    """Move to... / Copy to...: All locks, then a submenu a group (all of it, then each lock). The row the effect lies on
    is greyed for a move (`owner`)."""
    U = _ui()
    z = ui.z
    sub = QMenu(title, parent)
    sub.setIcon(K._crisp_icon(icon, z.px(15), TEXT_LABEL))

    def add(menu: QMenu, text: str, kind: str, rid) -> None:
        act = menu.addAction(text)
        act.setEnabled(owner is None or owner != (("group", rid) if kind == "group" else ("locks", (rid,))
                                                  if kind == "locks" else ("all",)))
        act.triggered.connect(lambda _c=False: ui._fire(event, eid, (kind, rid)))

    rows = getattr(ui, "_tree_rows", None) or []
    for row in rows:
        if row.get("kind") == U.SEL_DEFAULTS:
            add(sub, row_words(row), "defaults", "")
            sub.addSeparator()
    for row in rows:
        if row.get("kind") != U.SEL_GROUP or row.get("deleted"):
            continue
        g = QMenu(row["name"], sub)
        g.setIcon(U._swatch(row.get("color", (0.6, 0.6, 0.6)), z.px(14)))
        locks = [c for c in row.get("children", []) if c.get("kind") == U.SEL_LOCKS]
        add(g, f"All of {row['name']}, {len(locks)} lock{'s' if len(locks) != 1 else ''}", "group", row["id"])
        g.addSeparator()
        for c in locks:
            add(g, c["name"], "locks", c["id"])
        sub.addMenu(g)
    parent.addMenu(sub)
    return sub


__all__ = ["Shelf", "build_shelf", "set_target", "sheet", "show_tag", "add_effect_menu", "skin_menu", "mask_actions", "cell_menu",
           "open_cell_menu", "to_menu", "head_action", "row_words", "KIND_MIME"]
