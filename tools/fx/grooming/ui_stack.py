"""
MONO Grooming panel, A5 (note 63, the user's pick "A5", 2026-12-07): the view's part of the one Layers panel.

No Locks list over a Layers panel any more: All locks and the groups are folders, every lock is a layer row, and each
of these rows carries two cells, Skin and Guide (Painter's content and mask thumbnails):
  - the Skin cell is the row's skin swatch (skin tint, density dots, its root area patch in the lock's colour), the
    Guide cell its strand (what the effects that reach it do: plain, curl, frizz, twist; many on a folder);
  - a click on a cell picks it: its stack shows under the row as indented sub-rows (Skin: the density layers and their
    masks; Guide: the effects lying on that row, t231, and one quiet line for what reaches it from above), and the shelf
    over the tree adds to it (`ui_shelf`). The picked cell of that row is outlined in the pick colour, with a guide line
    down its stack; another row's open cell keeps a thin outline in the meta colour;
  - the + at the right end of the picked row, and a right click on a cell, open what can be added there;
  - a stack row is a tree item like any other: its eye (Alt+click solos an effect), F2 / double click renames, Del
    deletes; a drag inside the stack reorders, onto another row moves the effect there, with Ctrl it copies, and a tag
    beside the mouse says what the drop does; a right click opens the row's menu.
The controller's part is `cells.CellsMixin`; `ui.py` (CRLF) has only the hooks. Everything here is drawing, hit tests
and events fired through `ui._fire`. No data is kept here but what the tree shows.
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QSizePolicy, QToolButton, QTreeWidgetItem, QWidget

from tools.fx.auto_material.ui import ACCENT, LUCIDE, TEXT_LABEL, TEXT_META, TEXT_PRIMARY
from tools.fx.grooming import config
from tools.fx.grooming import ui_look as K
from tools.fx.grooming import ui_shelf as SF
from tools.fx.grooming.cells import CELL_GUIDE, CELL_ROW_KINDS, CELL_SKIN
from tools.fx.grooming.effects_panel import SEL_EFFECT, SEL_EFFECT_MASK
from tools.fx.grooming.layers import MODE_SHORT, SEL_LAYER

LUCIDE.setdefault("chevrons-down-up", '<path d="m7 20 5-5 5 5"/><path d="m7 4 5 5 5-5"/>')

NOTE = "note"            # the quiet line under a Guide stack: what comes from the rows above
STACK_KINDS = (SEL_EFFECT, SEL_EFFECT_MASK, NOTE)
PLUS_PX = 24             # the + at the right end of the picked (and the hovered) row
ROW_PX, STACK_PX, MASK_PX = 36, 30, 24      # a lock row, a stack row, a mask row (the mockup's .kr / .er / .mr)
CELL_PX, STACK_CELL_PX, CELL_GAP = 28, 22, 3
STACK_BG = "#1c1c21"     # the open row and its stack (the mockup's viewAlt): one step over PANE, under BG_HOVER
SKIN_TOP, SKIN_BOTTOM, SKIN_DOT = "#d9b49a", "#b98468", "#2b1d14"
GUIDE_BG, GUIDE_FG = "#2a2a31", "#d8d8de"   # the strand on the field colour: 10.6:1
RAINBOW = ("#5b8cff", "#c6ef5c", "#e45cd0", "#5ce8d6", "#efa25c")


def _ui():
    from tools.fx.grooming import ui as U   # ui imports this module at its top: import it late
    return U


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0.0, min(1.0, float(c))) * 255) for c in rgb)


# ---------------------------------------------------------------------------
# Row heights and colours
# ---------------------------------------------------------------------------
def row_px(row: dict | None) -> int:
    """A row's height at scale 1: lock rows 36, stack rows 30, masks 24."""
    row = row or {}
    kind = row.get("kind")
    if kind in (SEL_EFFECT_MASK, NOTE) or (kind == SEL_LAYER and row.get("layer") in ("paint", "fill")):
        return MASK_PX
    if kind in (SEL_EFFECT, SEL_LAYER):
        return STACK_PX
    return ROW_PX


def is_stack(row: dict | None) -> bool:
    return bool(row) and (row.get("kind") in STACK_KINDS or row.get("kind") == SEL_LAYER)


def base_color(tree, index, row: dict | None) -> str:
    """The row's own colour before hover / selection: a stack row and its open row sit on STACK_BG."""
    U = _ui()
    if is_stack(row):
        return STACK_BG
    item = tree._item_of(index)
    if row and row.get("kind") in CELL_ROW_KINDS and item is not None and item.isExpanded() and row.get("cell_cur"):
        return STACK_BG
    return U.PANE


# ---------------------------------------------------------------------------
# The two cells
# ---------------------------------------------------------------------------
FOLDER_PX, FOLDER_GAP = 16, 6   # a group row's folder icon, between its chevron and its cells (the user's ask, 2026-12-07)


def lead_px(z, row: dict | None) -> int:
    """What comes before the cells: a group's folder icon, nothing on other rows."""
    return z.px(FOLDER_PX + FOLDER_GAP) if row and row.get("kind") == _ui().SEL_GROUP else 0


def cell_rects(z, rect: QRect, row: dict | None = None) -> dict[str, QRect]:
    """Where the Skin and Guide cells sit in a lock row's name cell (paint and hit test share it)."""
    size = z.px(CELL_PX)
    left = rect.left() + z.px(4) + lead_px(z, row)
    top = rect.center().y() - size // 2 + 1
    return {CELL_SKIN: QRect(left, top, size, size),
            CELL_GUIDE: QRect(left + size + z.px(CELL_GAP), top, size, size)}


def cells_width(z, row: dict | None = None) -> int:
    return z.px(4) + lead_px(z, row) + 2 * z.px(CELL_PX) + z.px(CELL_GAP) + z.px(8)


def _skin(painter: QPainter, r: QRect, row: dict, z) -> None:
    grad = QLinearGradient(QPointF(r.topLeft()), QPointF(r.bottomRight()))
    grad.setColorAt(0.0, QColor(SKIN_TOP))
    grad.setColorAt(1.0, QColor(SKIN_BOTTOM))
    painter.fillRect(r, grad)
    step = max(3.0, z.px(6) * (1.25 if row.get("dimmed") else 1.0))
    dot = QColor(SKIN_DOT)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(dot)
    rad = max(0.8, z.px(1) * 0.9)
    y = r.top() + step / 2
    while y < r.bottom():
        x = r.left() + step / 2
        while x < r.right():
            painter.drawEllipse(QPointF(x, y), rad, rad)
            x += step
        y += step
    kind = row.get("kind")
    if kind == "defaults":   # every lock's root area: a band of colours along the bottom
        band = QRect(r.left(), r.bottom() - z.px(9) + 1, r.width(), z.px(9))
        g = QLinearGradient(QPointF(band.topLeft()), QPointF(band.topRight()))
        for k, c in enumerate(RAINBOW):
            g.setColorAt(k / (len(RAINBOW) - 1), QColor(c))
        painter.fillRect(band, g)
        return
    color = QColor(_hex(row.get("color", (0.6, 0.6, 0.6))))   # its root area, in the lock's (group's) colour
    side = z.px(13)
    patch = QPainterPath()
    patch.moveTo(r.right() + 1, r.bottom() + 1)
    patch.lineTo(r.right() + 1, r.bottom() + 1 - side)
    patch.arcTo(QRectF(r.right() + 1 - side, r.bottom() + 1 - side, 2 * side, 2 * side), 90, 90)
    patch.lineTo(r.right() + 1 - side, r.bottom() + 1)
    patch.closeSubpath()
    painter.fillPath(patch, color)


def _strand_path(kind: str, r: QRectF) -> QPainterPath:
    """The Guide cell's strand: root at the bottom, tip at the top."""
    path = QPainterPath()
    x0, x1, y0, y1 = r.left(), r.right(), r.bottom(), r.top()
    w, h = x1 - x0, y0 - y1
    cx = x0 + w / 2
    if kind == "curl":
        path.moveTo(cx, y0)
        n = 60
        for k in range(1, n + 1):
            t = k / n
            path.lineTo(cx + math.sin(t * 3 * 2 * math.pi) * w * 0.32, y0 - t * h)
        return path
    if kind == "frizz":
        path.moveTo(cx - w * 0.1, y0)
        for k in range(1, 8):
            t = k / 7
            path.lineTo(cx + (w * 0.28 if k % 2 else -w * 0.28) * (0.4 + t * 0.6), y0 - t * h)
        return path
    if kind == "twist":
        for side in (-1, 1):
            path.moveTo(cx, y0)
            n = 40
            for k in range(1, n + 1):
                t = k / n
                path.lineTo(cx + side * math.sin(t * 2 * math.pi) * w * 0.28, y0 - t * h)
        return path
    if kind == "many":
        for dx in (-0.28, 0.0, 0.28):
            path.moveTo(cx + dx * w, y0)
            path.cubicTo(cx + dx * w, y0 - h * 0.45, cx + dx * w + w * 0.2, y0 - h * 0.6, cx + dx * w + w * 0.12, y1)
        return path
    path.moveTo(cx - w * 0.15, y0)   # plain: a gentle S
    path.cubicTo(cx - w * 0.15, y0 - h * 0.5, cx + w * 0.3, y0 - h * 0.5, cx + w * 0.1, y1)
    return path


def _guide(painter: QPainter, r: QRect, strand: str, z, dim: bool = False) -> None:
    painter.fillRect(r, QColor(GUIDE_BG))
    inner = QRectF(r).adjusted(z.px(4), z.px(3), -z.px(4), -z.px(3))
    c = QColor(GUIDE_FG)
    if dim:
        c.setAlphaF(0.5)
    pen = QPen(c, max(1.2, z.px(1) * 1.6))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(_strand_path(strand, inner))


def _outline(painter: QPainter, r: QRect, color: str, width: float) -> None:
    pen = QPen(QColor(color), width)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    off = width / 2 + 1
    painter.drawRect(QRectF(r).adjusted(-off, -off, off, off))


def paint_cells(tree, painter: QPainter, rect: QRect, index, row: dict) -> int:
    """A lock row's two cells; returns where the name starts. The picked cell of the row the toolbar acts on is
    outlined in the pick colour; a picked cell whose stack is open on another row keeps a thin meta outline."""
    z = tree.z
    rects = cell_rects(z, rect, row)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    lead = lead_px(z, row)
    icon = index.data(Qt.ItemDataRole.DecorationRole) if lead else None
    if isinstance(icon, QIcon) and not icon.isNull():   # the group's folder, in its colour (set by the tree build)
        size = z.px(FOLDER_PX)
        icon.paint(painter, QRect(rect.left() + z.px(4), rect.center().y() - size // 2 + 1, size, size))
    painter.setClipRect(rects[CELL_SKIN].united(rects[CELL_GUIDE]).adjusted(-z.px(4), -z.px(4), z.px(4), z.px(4)))
    if row.get("excluded") and row.get("kind") == _ui().SEL_LOCKS:
        painter.setOpacity(0.35)        # v12: an excluded lock's cells, still clickable
    _skin(painter, rects[CELL_SKIN], row, z)
    _guide(painter, rects[CELL_GUIDE], row.get("strand", "plain"), z, bool(row.get("dimmed")))
    painter.setOpacity(1.0)
    cell = row.get("cell", CELL_SKIN)
    item = tree._item_of(index)
    open_ = item is not None and item.isExpanded() and item.childCount() > 0
    if row.get("cell_cur"):
        _outline(painter, rects[cell], ACCENT, max(2.0, z.px(2)))
    elif open_ and _has_stack(item):
        _outline(painter, rects[cell], TEXT_META, 1.0)
    painter.restore()
    return rects[CELL_GUIDE].right() + z.px(8)


def _has_stack(item) -> bool:
    U = _ui()
    return any(is_stack(item.child(k).data(U.COL_NAME, U.ROLE_ROW)) for k in range(item.childCount()))


def cell_at(tree, item, pos: QPoint) -> str | None:
    """The cell under a press, if the item is a lock row."""
    U = _ui()
    row = item.data(U.COL_NAME, U.ROLE_ROW) if item is not None else None
    if not row or row.get("kind") not in CELL_ROW_KINDS:
        return None
    rect = tree.visualItemRect(item)
    name = tree.visualRect(tree.indexFromItem(item, U.COL_NAME))
    rect = QRect(name.left(), rect.top(), name.width(), rect.height())
    slack = tree.z.px(2)
    for cell, r in cell_rects(tree.z, rect, row).items():
        if r.adjusted(-slack, -slack, slack, slack).contains(pos):
            return cell
    return None


def _name_rect(tree, item) -> QRect:
    U = _ui()
    rect = tree.visualItemRect(item)
    name = tree.visualRect(tree.indexFromItem(item, U.COL_NAME))
    return QRect(name.left(), rect.top(), name.width(), rect.height())


def name_left(tree, item) -> int:
    """Where a lock row's name starts (after its cells, as `paint_cells` leaves it)."""
    row = item.data(_ui().COL_NAME, _ui().ROLE_ROW)
    return cell_rects(tree.z, _name_rect(tree, item), row)[CELL_GUIDE].right() + tree.z.px(8)


def plus_rect(z, rect: QRect) -> QRect:
    """The + in a lock row's name cell (paint and hit test share it)."""
    size = max(24, z.px(PLUS_PX))
    return QRect(rect.right() - size - z.px(2), rect.center().y() - size // 2 + 1, size, size)


def has_plus(tree, index, row: dict | None) -> bool:
    """The + shows on the picked rows and the one under the mouse."""
    return bool(row) and row.get("kind") in CELL_ROW_KINDS and not row.get("deleted") and (
        tree.is_selected(index) or tree.is_hovered(index))


def paint_plus(tree, painter: QPainter, rect: QRect) -> None:
    z = tree.z
    r = plus_rect(z, rect)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(K.BUTTON_HOVER))
    painter.drawRoundedRect(r.adjusted(1, 1, -1, -1), z.px(5), z.px(5))
    size = z.px(14)
    K._crisp_icon("fx-plus", size, TEXT_PRIMARY).paint(painter, QRect(r.center().x() - size // 2 + 1,
                                                                      r.center().y() - size // 2 + 1, size, size))
    painter.restore()


def plus_at(tree, item, pos: QPoint) -> bool:
    U = _ui()
    if item is None:
        return False
    index = tree.indexFromItem(item, U.COL_NAME)
    return has_plus(tree, index, item.data(U.COL_NAME, U.ROLE_ROW)) and plus_rect(
        tree.z, _name_rect(tree, item)).contains(pos)


# ---------------------------------------------------------------------------
# The guide line down an open stack
# ---------------------------------------------------------------------------
def paint_guide_line(tree, painter: QPainter, rect: QRect, index, row: dict) -> None:
    """In a stack row's branch area: a line at its owner row's indent, the pick colour under the row the toolbar
    acts on, a thin meta line under another open row."""
    if not is_stack(row):
        return
    depth = 2 if row.get("kind") == SEL_EFFECT_MASK or (row.get("kind") == SEL_LAYER and row.get("layer") in
                                                         ("paint", "fill")) else 1
    x = rect.right() + 1 - depth * tree.indentation() + tree.z.px(4)
    if x < rect.left():
        return
    cur = bool(row.get("owner_cur"))
    w = max(2, tree.z.px(2)) if cur else 1
    painter.fillRect(QRect(x, rect.top(), w, rect.height()), QColor(ACCENT if cur else TEXT_META))


# ---------------------------------------------------------------------------
# Guide stack items
# ---------------------------------------------------------------------------
def effect_parts(row: dict) -> list[tuple[str, str]]:
    """The status words of an effect / mask row, right to left (the delegate draws them so)."""
    U = _ui()
    parts: list[tuple[str, str]] = []
    if row["kind"] == SEL_EFFECT:
        pct = row.get("opacity", 100)
        if row.get("value"):      # its main number, then its opacity
            parts.append((row["value"], TEXT_LABEL))
        parts.append((f"{pct:g}%" if isinstance(pct, (int, float)) else str(pct), TEXT_LABEL))
        if row.get("solo"):
            parts.append(("solo", TEXT_PRIMARY))
        elif row.get("soloed_out") and row.get("on", True):   # states v02 (2): ticked, but solo holds it
            parts.append(("held by solo", TEXT_LABEL))
        if row.get("warn"):
            parts.append(("dense", U.WARN))
    elif row["kind"] == SEL_EFFECT_MASK:
        if row.get("on", True) and not row.get("effect_on", True):   # v14
            return [("its effect is off", TEXT_LABEL)]
        if row.get("painting"):
            parts.append(("painting", TEXT_PRIMARY))
        short = MODE_SHORT.get(row.get("mode"), "")
        pct = row.get("opacity", 100)
        bits = ([short] if short else []) + ([f"{pct:g}%"] if short or pct != 100 else [])
        if row.get("layer") == "fill":
            bits.append(f"= {row.get('value', 0):g}")
        if bits:
            parts.append((" ".join(bits), TEXT_LABEL))
    return parts


def _stack_item(ui, row: dict, owner_cur: bool) -> QTreeWidgetItem:
    U = _ui()
    z = ui.z
    E = U.E
    item = QTreeWidgetItem()
    kind = row["kind"]
    dim = (kind == SEL_EFFECT and (not row.get("on", True) or row.get("soloed_out"))) or \
          (kind == SEL_EFFECT_MASK and (not row.get("on", True) or not row.get("effect_on", True)))
    row = dict(row, parts=effect_parts(row), dimmed=bool(dim), owner_cur=owner_cur)
    row.pop("masks", None)
    item.setData(U.COL_NAME, U.ROLE_ROW, row)
    item.setText(U.COL_NAME, row["name"])
    item.setFont(U.COL_NAME, z.font("body") if kind != NOTE else z.font("small"))
    flags = item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled
    if kind != SEL_EFFECT:
        flags &= ~Qt.ItemFlag.ItemIsDragEnabled
    if kind == NOTE:
        flags &= ~Qt.ItemFlag.ItemIsSelectable      # a line to read; a click goes to the row it names
    else:
        flags |= Qt.ItemFlag.ItemIsEditable          # F2 / double click renames
    item.setFlags(flags)
    if kind == NOTE:
        item.setForeground(U.COL_NAME, QColor(TEXT_LABEL))
        if row.get("go"):
            item.setIcon(U.COL_NAME, K._crisp_icon("fx-up", z.px(13), TEXT_LABEL))
        item.setToolTip(U.COL_NAME, row.get("tip", ""))
    elif kind == SEL_EFFECT:
        color = U.DIM if dim else TEXT_LABEL
        item.setIcon(U.COL_NAME, K._crisp_icon(E.KIND_ICON.get(row.get("effect"), "fx-section"), z.px(15), color))
        item.setToolTip(U.COL_NAME, row.get("tip") or row["name"])
        item.setToolTip(U.COL_STATUS, row.get("warn", "") or "Its main number, and its opacity")
        on = row.get("on", True)
        eye_color = U.FAINT if on and row.get("soloed_out") else TEXT_LABEL
        item.setData(U.COL_EYE, U.ROLE_ICON, U._check_icon(on, z.px(16), on and bool(row.get("soloed_out")),
                                                           ring=on and bool(row.get("solo"))))
        item.setData(U.COL_EYE, U.ROLE_EYE, ("check" if on else "check-off", eye_color, z.px(16)))
        item.setToolTip(U.COL_EYE, ("On: click to turn it off" if on else "Off: click to turn it on")
                        + ". Alt+click: solo it alone")
    else:
        color = U.DIM if dim else TEXT_LABEL
        if row.get("layer") == "fill":
            v = max(0.0, min(1.0, float(row.get("value", 1.0))))
            item.setIcon(U.COL_NAME, U._swatch((v, v, v), z.px(13), 0.35 if dim else 1.0))
        else:
            item.setIcon(U.COL_NAME, K._crisp_icon("fx-brush", z.px(14), ACCENT if row.get("painting") else color))
        item.setToolTip(U.COL_NAME, "Mask of the effect: where it is darker the effect acts less")
        on = row.get("on", True)
        faint = on and not row.get("effect_on", True)
        item.setData(U.COL_EYE, U.ROLE_ICON, U._check_icon(on, z.px(16), faint))   # v14: a checkbox
        item.setData(U.COL_EYE, U.ROLE_EYE, ("check" if on else "check-off", U.FAINT if faint else TEXT_LABEL,
                                             z.px(16)))
        item.setToolTip(U.COL_EYE, "On: click to turn it off" if on else "Off: click to turn it on")
    if dim:
        item.setForeground(U.COL_NAME, QColor(U.DIM))
    item.setData(U.COL_EYE, U.ROLE_QUIET, False)
    return item


def stack_key(kind: str, rid: Any, owner) -> tuple:
    return (kind, (tuple(owner) if owner else None, rid))


def add_guide(ui, item: QTreeWidgetItem, row: dict) -> None:
    """A lock row's Guide stack as its first children: the effects (top first), each with its masks."""
    owner = (row["kind"], "" if row["kind"] == "defaults" else row["id"])
    cur = bool(row.get("cell_cur"))
    at = 0
    for r in row.get("guide", []):
        child = _stack_item(ui, dict(r, owner=owner), cur)
        item.insertChild(at, child)
        at += 1
        ui._rows[stack_key(r["kind"], r["id"], owner)] = child
        for m in r.get("masks", []):
            mi = _stack_item(ui, dict(m, owner=owner), cur)
            child.addChild(mi)
            ui._rows[stack_key(SEL_EFFECT_MASK, m["id"], owner)] = mi


def mark_layers(ui, item: QTreeWidgetItem, row: dict) -> None:
    """A Skin stack's layer rows carry their owner row (the guide line, the toolbar's target)."""
    U = _ui()
    owner = (row["kind"], "" if row["kind"] == "defaults" else row["id"])
    cur = bool(row.get("cell_cur"))

    def walk(it) -> None:
        for k in range(it.childCount()):
            c = it.child(k)
            r = c.data(U.COL_NAME, U.ROLE_ROW) or {}
            if r.get("kind") == SEL_LAYER:
                c.setData(U.COL_NAME, U.ROLE_ROW, dict(r, owner=owner, owner_cur=cur))
                walk(c)
    walk(item)


def add_stack(ui, item: QTreeWidgetItem, row: dict, collapsed: set) -> None:
    """The picked cell's stack under a lock row: Skin = its layers (ui_layers), Guide = its effects."""
    U = _ui()
    if row.get("kind") not in CELL_ROW_KINDS:
        U.L.add_layers(ui, item, row, collapsed)
        return
    if row.get("cell") == CELL_GUIDE:
        add_guide(ui, item, row)
    else:
        U.L.add_layers(ui, item, row, collapsed)
        mark_layers(ui, item, row)


def expand_stacks(ui, collapsed: set, open_key) -> None:
    """Effects with masks open unless closed by hand; the row whose cell was just picked opens its stack."""
    for key, item in ui._rows.items():
        if key[0] in (SEL_EFFECT,) and isinstance(key[1], tuple) and item.childCount():
            item.setExpanded(key not in collapsed)
    if open_key is not None and open_key in ui._rows:
        it = ui._rows[open_key]
        if it.childCount():
            it.setExpanded(True)


def show_guides(ui, state: dict) -> bool:
    """The effects changed (a toggle, a reorder, a mask): every open Guide stack is refreshed in place, so the rest of
    the tree (scroll, folds, the lock rows) stays as it is. True when an item was changed (t147: the next show_tree
    then builds again instead of keeping rows it thinks unchanged)."""
    U = _ui()
    if not hasattr(ui, "_rows"):
        return False
    shown = repr(state)
    if shown == getattr(ui, "_guides_shown", None):
        # the same stacks: no rebuild. A press on a row selects it, which shows the effects again; rebuilt then, the
        # pressed item was deleted under the mouse and a drag never started (the Effects tab's t110 GUI p05)
        return False
    ui._guides_shown = shown
    changed = False
    ui._filling, was = True, getattr(ui, "_filling", False)
    try:
        current = ui._tree.currentItem()
        current_key = next((k for k, it in ui._rows.items() if it is current), None) if current is not None else None
        folded = {k for k, it in ui._rows.items() if k[0] == SEL_EFFECT and isinstance(k[1], tuple)
                  and it.childCount() and not it.isExpanded()}
        for (owner_kind, owner_id), rows in state.get("stacks", {}).items():
            item = ui._rows.get((owner_kind, owner_id))
            if item is None:
                continue
            row = item.data(U.COL_NAME, U.ROLE_ROW) or {}
            if row.get("cell") != CELL_GUIDE or row.get("guide") == rows:
                continue   # t147: a stack that already shows these rows (the tree was just built) is left alone
            changed = True
            for k in reversed(range(item.childCount())):
                c = item.child(k)
                r = c.data(U.COL_NAME, U.ROLE_ROW) or {}
                if r.get("kind") in STACK_KINDS:
                    item.takeChild(k)
            for key in [k for k in ui._rows if isinstance(k[1], tuple) and k[1][0] == (owner_kind, owner_id)]:
                del ui._rows[key]
            row = dict(row, guide=rows)
            item.setData(U.COL_NAME, U.ROLE_ROW, row)
            add_guide(ui, item, row)
        expand_stacks(ui, folded, None)
        if current_key in ui._rows:
            from PySide6.QtCore import QItemSelectionModel
            ui._tree.setCurrentItem(ui._rows[current_key], U.COL_NAME, QItemSelectionModel.SelectionFlag.NoUpdate)
    finally:
        ui._filling = was
    if changed:   # t200 P4: no stack changed, no item changed: nothing to repaint (it repainted every row)
        ui._tree.viewport().update()
    return changed


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------
def owner_key(ui) -> tuple | None:
    """The row the toolbar acts on, as the tree shows it."""
    return getattr(ui, "_stack_owner", None)


def press(tree, event) -> bool:
    """A press the stack handles: a cell (pick it), an effect's or a mask's eye. True when handled."""
    U = _ui()
    ui = tree._ui
    pos = event.position().toPoint()
    item = tree.itemAt(pos)
    if item is None or event.button() != Qt.MouseButton.LeftButton:
        return False
    row = item.data(U.COL_NAME, U.ROLE_ROW) or {}
    if tree.columnAt(pos.x()) == U.COL_NAME:
        cell = cell_at(tree, item, pos)
        if cell is not None:
            QTimer.singleShot(0, lambda: ui._fire("pick_cell", row["kind"], row["id"], cell))
            event.accept()
            return True
        if plus_at(tree, item, pos):       # the +: the picked cell's menu, under it
            at = tree.viewport().mapToGlobal(plus_rect(tree.z, _name_rect(tree, item)).bottomLeft())
            QTimer.singleShot(0, lambda: SF.open_cell_menu(ui, row, row.get("cell", CELL_SKIN), at))
            event.accept()
            return True
        if row.get("kind") == NOTE:
            if row.get("go"):
                QTimer.singleShot(0, lambda: ui._fire("go_row", *row["go"]))
            event.accept()
            return True
    if tree.columnAt(pos.x()) == U.COL_EYE and row.get("kind") in (SEL_EFFECT, SEL_EFFECT_MASK):
        if row["kind"] == SEL_EFFECT:
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                ui._fire("effects_solo", row["id"], True)
            else:
                ui._fire("effects_toggle", row["id"])
        else:
            ui._fire("effects_mask_set", row["id"], on=not row.get("on", True))
        event.accept()
        return True
    if row.get("kind") == NOTE:
        event.accept()
        return True
    return False


def selected(ui, rows: list[dict], current: dict | None) -> bool:
    """The tree's selection holds a stack row: select that one (the one clicked last) through its owner row. True
    when handled."""
    stack = [r for r in rows if r.get("kind") in STACK_KINDS or (r.get("kind") == SEL_LAYER and r.get("owner"))]
    if not stack:
        return False
    pick = current if current in stack else stack[0]
    kind = pick["kind"]
    owner = pick.get("owner")
    if owner and owner[0] in CELL_ROW_KINDS:
        ui._fire("select_in_stack", owner[0], owner[1], kind, (pick["id"],))
    else:
        ui._fire("select", kind, (pick["id"],))
    return True


def set_selection(ui, selection: tuple[str, tuple]) -> bool:
    """An effect or its mask selected: the item under the row the toolbar acts on. True when handled."""
    U = _ui()
    kind, ids = selection
    if kind not in (SEL_EFFECT, SEL_EFFECT_MASK) or not ids:
        return False
    owner = owner_key(ui)
    item = ui._rows.get(stack_key(kind, ids[0], owner))
    if item is None:   # under another open row
        item = next((it for k, it in ui._rows.items() if k[0] == kind and isinstance(k[1], tuple)
                     and k[1][1] == ids[0]), None)
    if item is None:   # Section shape has no row: the row it edits stays lit
        back = (ui._props or {}).get("row") or owner
        item = ui._rows.get(tuple(back)) if back else None
    ui._filling = True
    try:
        ui._tree.clearSelection()
        if item is not None:
            item.setSelected(True)
            from PySide6.QtCore import QItemSelectionModel
            ui._tree.setCurrentItem(item, U.COL_NAME, QItemSelectionModel.SelectionFlag.NoUpdate)
            ui._tree.scrollToItem(item)
    finally:
        ui._filling = False
    return True


def renamed(ui, row: dict, name: str) -> bool:
    if row.get("kind") == SEL_EFFECT and name and name != row.get("name"):
        QTimer.singleShot(0, lambda: ui._fire("rename_effect", row["id"], name))
        return True
    if row.get("kind") == SEL_EFFECT_MASK and name and name != row.get("name"):
        QTimer.singleShot(0, lambda: ui._fire("effects_mask_set", row["id"], name=name))
        return True
    return row.get("kind") in STACK_KINDS


def delete(ui) -> bool:
    """Del on a stack row: the effect (with its masks) or the mask. True when handled."""
    kind = (ui._props or {}).get("kind")
    if kind == SEL_EFFECT:
        ui._fire("effects_remove")
        return True
    if kind == SEL_EFFECT_MASK:
        ui._fire("effects_mask_remove", (ui._props or {}).get("id"))
        return True
    return False


def menu(ui, row: dict, menu_: QMenu) -> bool:
    """A stack row's right click. True when handled."""
    if row.get("kind") not in (SEL_EFFECT, SEL_EFFECT_MASK):
        return row.get("kind") == NOTE
    z = ui.z
    icon = lambda n: K._crisp_icon(n, z.px(15), TEXT_LABEL)   # noqa: E731
    if row["kind"] == SEL_EFFECT:
        eid = row["id"]
        st = ui._ask("effect_menu", eid) or {}
        SF.head_action(menu_, st.get("title", row["name"]))
        if st.get("above") or st.get("on_top"):
            top = bool(st.get("on_top"))
            act = menu_.addAction(icon("layers"), "Replace instead" if top else "Add on top instead")
            act.setToolTip("Only this one acts on these locks" if top else
                           "The one from the row above runs too, then this one")
            act.triggered.connect(lambda: ui._fire("effects_on_top", eid, not top))
        SF.to_menu(ui, menu_, "Move to...", "folder-input", "effects_move_to", eid, st.get("owner"))
        SF.to_menu(ui, menu_, "Copy to...", "fx-copy", "effects_copy_to", eid, None)
        menu_.addAction(icon("copy-plus"), "Duplicate").triggered.connect(lambda: ui._fire("effects_duplicate", eid))
        menu_.addSeparator()
        for up, word in ((True, "Move up: acts later"), (False, "Move down: acts earlier")):
            act = menu_.addAction(icon("fx-up" if up else "fx-down"), word)
            act.setEnabled(bool(st.get("can_up" if up else "can_down")))
            act.triggered.connect(lambda _c=False, u=up: ui._fire("effects_step", u, eid))
        menu_.addSeparator()
        menu_.addAction(icon("eye"), "Turn off" if row.get("on", True) else "Turn on").triggered.connect(
            lambda: ui._fire("effects_toggle", eid))
        menu_.addAction(icon("fx-solo"), "Solo it alone    Alt+click eye").triggered.connect(
            lambda: ui._fire("effects_solo", eid, True))
        if config.SHOW_INFLUENCE:
            menu_.addAction(icon("fx-influence"), "Color by its influence").triggered.connect(
                lambda: ui._fire("set_influence", eid))
        menu_.addAction(icon("fx-brush"), "Add paint mask").triggered.connect(
            lambda: ui._fire("effects_mask_add", "paint", eid))
        menu_.addAction(icon("fx-fill"), "Add fill mask").triggered.connect(
            lambda: ui._fire("effects_mask_add", "fill", eid))
        menu_.addSeparator()
        menu_.addAction(icon("pencil"), "Rename    F2").triggered.connect(lambda: _edit(ui, row))
        menu_.addAction(icon("fx-trash"), "Delete    Del").triggered.connect(lambda: ui._fire("effects_remove", eid))
        menu_.setToolTipsVisible(True)
    else:
        mid = row["id"]
        menu_.addAction(icon("eye"), "Turn off" if row.get("on", True) else "Turn on").triggered.connect(
            lambda: ui._fire("effects_mask_set", mid, on=not row.get("on", True)))
        if row.get("layer") == "paint":
            menu_.addAction(icon("fx-brush"), "Paint    (Tool bar)").triggered.connect(lambda: ui._fire("toggle_paint"))
            menu_.addAction("Fill white").triggered.connect(lambda: ui._fire("paint_layer_action", "fill", mid))
            menu_.addAction("Invert").triggered.connect(lambda: ui._fire("paint_layer_action", "invert", mid))
        menu_.addSeparator()
        menu_.addAction("Rename    F2").triggered.connect(lambda: _edit(ui, row))
        menu_.addAction(icon("fx-trash"), "Delete    Del").triggered.connect(
            lambda: ui._fire("effects_mask_remove", mid))
    return True


def _edit(ui, row: dict) -> None:
    key = stack_key(row["kind"], row["id"], row.get("owner"))
    item = ui._rows.get(key)
    if item is not None:
        ui._tree.editItem(item, _ui().COL_NAME)


# ---- drag an effect: inside its stack it reorders, onto another row it moves (Ctrl: copies); a shelf button adds ----
def dragged_effect(tree) -> dict | None:
    U = _ui()
    rows = [it.data(U.COL_NAME, U.ROLE_ROW) for it in tree.selectedItems()]
    rows = [r for r in rows if r and r.get("kind") == SEL_EFFECT]
    return rows[0] if len(rows) == 1 else None


def dragged_kind(event) -> str:
    """The effect kind of a shelf button's drag, else ""."""
    mime = event.mimeData()
    return bytes(mime.data(SF.KIND_MIME)).decode() if mime is not None and mime.hasFormat(SF.KIND_MIME) else ""


def drop_index(order_top_first: list[int], dragged: int, target: int, above: bool) -> int | None:
    """The stack place (0 = bottom) that puts `dragged` just above / below `target` in a list shown top first.
    `effects_move` takes the place the effect has once it is moved."""
    if dragged == target or dragged not in order_top_first or target not in order_top_first:
        return None
    bottom = list(reversed(order_top_first))
    rest = [e for e in bottom if e != dragged]
    t = rest.index(target)
    return t + 1 if above else t


def plan_effect_drop(tree, pos: QPoint, copy: bool = False, kind: str = "") -> dict | None:
    """What dropping here does: {"ok", "text", "rect", "line" (a place between two rows, else the row lit), "fire" (the
    command and its arguments)}. None: nothing to drop on."""
    U = _ui()
    ui = tree._ui
    eff = None if kind else dragged_effect(tree)
    item = tree.itemAt(pos)
    if item is None or (eff is None and not kind):
        return None
    row = item.data(U.COL_NAME, U.ROLE_ROW) or {}
    if row.get("kind") == SEL_EFFECT_MASK:   # onto a mask: its effect
        item = item.parent()
        row = item.data(U.COL_NAME, U.ROLE_ROW) or {} if item is not None else {}

    def wide(it) -> QRect:
        r = tree.visualItemRect(it)
        return QRect(0, r.top(), tree.viewport().width(), r.height())

    owner = None
    if is_stack(row):
        owner = row.get("owner")
    elif row.get("kind") in CELL_ROW_KINDS and not row.get("deleted"):
        owner = (row["kind"], "" if row["kind"] == "defaults" else row["id"])
    if owner is None:
        return None
    owner = tuple(owner)
    holder = ui._rows.get(owner)
    if eff is not None and not copy and not eff.get("lost") and row.get("kind") == SEL_EFFECT \
            and not row.get("lost") and owner == tuple(eff.get("owner") or ()):        # inside its own stack: its place
        rect = wide(item)
        above = (pos.y() - rect.top()) < rect.height() / 2
        rows = ((holder.data(U.COL_NAME, U.ROLE_ROW) or {}).get("guide") or []) if holder is not None else []
        index = drop_index([r["id"] for r in rows if r["kind"] == SEL_EFFECT and not r.get("lost")], eff["id"],
                           row["id"], above)
        if index is None:
            return None
        return {"ok": True, "text": "", "line": True, "fire": ("effects_move", eff["id"], index, owner),
                "rect": QRect(0, rect.top() if above else rect.bottom() + 1, rect.width(), 0)}
    to: tuple = owner
    if kind and owner[0] == "locks" and not is_stack(row):      # onto one of several picked locks: all of them
        ids = ui._targets(row)[1]
        to = ("locks", tuple(ids)) if len(ids) > 1 else to
    plan = ui._ask("effect_drop", kind or eff["id"], to, copy) or {}
    fire = ("effects_add", kind, to) if kind else ("effects_copy_to" if copy else "effects_move_to", eff["id"], to)
    return {"ok": bool(plan.get("ok")), "text": plan.get("text", ""), "line": False, "fire": fire,
            "rect": wide(holder if holder is not None else item)}


# ---------------------------------------------------------------------------
# The head's right end: where the shelf adds, and Solo off
# ---------------------------------------------------------------------------
def _on_label(ui):
    """A right-aligned line that asks for little and takes what is left (`_FitLabel` is ui.py's: made here, late)."""
    U = _ui()

    class Label(U._FitLabel):
        def sizeHint(self):  # noqa: N802
            hint = super().sizeHint()
            hint.setWidth(ui.z.px(90))     # fixed: the head's one line / two lines never follows the row picked
            return hint

    lab = Label("small")
    lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    lab.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    return lab


def build_on_line(ui) -> QWidget:
    """"adds to hair_bang, Guide", and Solo off at its left while an effect is soloed (view state)."""
    z = ui.z
    line = QWidget()
    line.setObjectName("StackOn")
    h = QHBoxLayout(line)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(z.px(6))
    off = QToolButton()
    off.setProperty("flat", True)
    off.setText("Solo off")
    off.setToolTip("Every effect that is on runs again")
    off.setFixedHeight(max(24, z.px(24)))
    off.clicked.connect(lambda: ui._fire("effects_solo_off"))
    h.addWidget(off, 0, Qt.AlignmentFlag.AlignRight)     # alone at the right end while the shelf is hidden
    off.setVisible(False)
    label = _on_label(ui)
    h.addWidget(label, stretch=1)
    ui._stack_on = label
    ui._fx_solo_bar = off
    line.setFixedHeight(max(24, z.px(24)))
    return line


def clear_marks(ui) -> None:
    """No row is the one the toolbar acts on: the accent outline of its cell, its tint and its stack's accent line go,
    on the items themselves (a rebuild would take the row from under a double click)."""
    U = _ui()
    ui._filling, was = True, getattr(ui, "_filling", False)
    try:
        for item in ui._rows.values():
            row = item.data(U.COL_NAME, U.ROLE_ROW) or {}
            marked = [k for k in ("cell_cur", "owner_cur") if row.get(k)]
            if marked:
                item.setData(U.COL_NAME, U.ROLE_ROW, dict(row, **dict.fromkeys(marked, False)))
    finally:
        ui._filling = was
    for row in ui._tree_rows:       # what the next rows are compared with
        for r in [row] + list(row.get("children", [])):
            if r.get("cell_cur"):
                r["cell_cur"] = False
    show_target(ui, ui._tree_rows)
    ui._tree.viewport().update()


def show_target(ui, rows: list[dict]) -> None:
    """After the tree is built: the row and the cell the shelf acts on."""
    ui._guides_shown = None   # the stacks were built from the rows: the next show_guides compares with nothing
    target = None
    for row in rows:
        for r in [row] + list(row.get("children", [])):
            if r.get("cell_cur"):
                target = r
    ui._stack_owner = (target["kind"], "" if target["kind"] == "defaults" else target["id"]) if target else None
    ui._stack_cell = target.get("cell", CELL_SKIN) if target else CELL_SKIN
    shelf = getattr(ui, "_shelf", None)
    if shelf is not None:
        shelf.set_cell(ui._stack_cell)
    SF.set_target(ui)


def collapse_all(ui) -> None:
    """Fold every row but All locks: the groups and every open stack."""
    U = _ui()
    for key, item in ui._rows.items():
        if key[0] != U.SEL_DEFAULTS and item.childCount():
            item.setExpanded(False)


__all__ = ["row_px", "paint_cells", "cell_at", "press", "add_stack", "expand_stacks", "show_guides", "show_target",
           "set_selection", "selected", "renamed", "delete", "menu", "plan_effect_drop", "drop_index",
           "dragged_effect", "dragged_kind", "has_plus", "paint_plus", "plus_at", "plus_rect",
           "build_on_line", "collapse_all", "base_color", "paint_guide_line", "cells_width", "is_stack"]
_ = (QLabel, QPainterPath)
