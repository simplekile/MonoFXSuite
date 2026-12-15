"""Prototype (research, not shipped): the MONO Grooming control reference, read from the running panel.

Opens the panel offscreen with the tests' fake adapter (no Houdini), puts it in a few states and writes every visible
control with its tooltip, the menus, the viewport's tools by what the artist does, the keys, and a picture of the panel
with its areas numbered. Laid out as Houdini's help: one sentence, "On this page", two-column tables.
Run from the repo root: python docs/research/agent_tool_guide/gen_controls.py <out folder>
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")   # offscreen has no fonts of its own
sys.path[:0] = [os.getcwd(), str(Path("tests").resolve())]

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QPixmap  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QLabel, QLineEdit, QWidget)  # noqa: E402

PLACES = (("NodeRow", "Node line"), ("RestAnim", "Top bar"), ("TopBar", "Top bar"), ("ActionBar", "Bottom bar"),
          ("ShellsSection", "SHELLS"), ("FolderTabs", "Properties › tabs"), ("PropsPane", "Properties"),
          ("TreePane", "LOCKS tree"))
AREAS = (("NodeRow", 1), ("TopBar", 2), ("ShellsSection", 3), ("TreePane", 4), ("PropsPane", 5), ("ActionBar", 6))
MENU_ROWS = ("Motion", "Side")     # rows whose value is a menu: the row says it, the menu itself is skipped
KINDS = {"QCheckBox": "checkbox", "QPushButton": "button", "QToolButton": "button"}
ICON = "icon, no words on screen"
stats = {"controls": 0, "left out": set()}


def clean(text: str) -> str:
    text = re.sub(r"<span.*?</span>", "", text or "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"</?(?:b|i|br|p|div|font|nobr)\b[^>]*>", "", text))).strip()


def tip_of(w, *names: str) -> str:
    tip = clean(re.split(r"\n\s*\n?Inherited from", w.toolTip() or "")[0])
    if tip.startswith("Inherited from"):
        return ""
    for name in names:
        if name and tip.lower().startswith(name.lower() + ":"):
            tip = tip[len(name) + 2:]
    return tip[:1].upper() + tip[1:]


# ---- the page form: one sentence, contents, tables ----
def cell(text: str) -> str:
    return text.replace("|", "\\|")


def table(rows, where: bool = False) -> list[str]:
    """rows: (name, what it is, what it does); `where`: (name, where it is or its key, what it does)."""
    if where:
        return ["", "| What | Where, and what it does |", "|---|---|"] + [
            f"| **{cell(name)}** | {cell(at)}{'. ' + cell(text) if text else ''} |" for name, at, text in rows]
    return ["", "| Control | What it does |", "|---|---|"] + [
        f"| **{cell(name)}** ({cell(kind)}) | {cell(text)} |" for name, kind, text in rows]


def page(title: str, summary: str, sections, where: bool = False) -> str:
    """sections: (heading, note, rows); empty ones are left out."""
    sections = [s for s in sections if s[2]]
    out = [f"# {title}", "", summary]
    if len(sections) > 2:
        out += ["", "On this page: " + " · ".join(
            f"[{s[0]}](#{re.sub(r'[^a-z0-9 -]', '', s[0].lower()).replace(' ', '-')})" for s in sections)]
    for heading, note, rows in sections:
        out += ["", f"## {heading}"] + (["", note] if note else []) + table(rows, where)
    return "\n".join(out) + "\n"


# ---- the panel ----
def place_of(w) -> str:
    names, p = [], w
    while p is not None:
        names.append(p.objectName())
        p = p.parentWidget()
    return next((label for key, label in PLACES if key in names), "")


def controls(ui) -> list[tuple[str, str, str, str]]:
    """(place, name, kind, help) of every control that shows."""
    out = []
    mid = lambda w: w.mapTo(ui, QPoint(0, w.height() // 2))  # noqa: E731
    labels = [x for x in ui.findChildren(QLabel) if x.isVisibleTo(ui) and place_of(x) == "Properties" and clean(x.text())]
    # OVERLAP, LOOK, SHOT ...: the words beside a control whose own words repeat ("Add", "Reset")
    heads = sorted((mid(x).y(), clean(x.text())) for x in labels if clean(x.text()).isupper())
    for w in ui.findChildren(QWidget):
        if not w.isVisibleTo(ui):
            continue
        place, spoken = place_of(w), clean(w.accessibleName())
        if isinstance(w, QLabel):          # a setting's row: its label carries the name and the help
            if "Inherited from" not in (w.toolTip() or ""):
                continue
            name = clean(w.text())
            kind = "menu" if name in MENU_ROWS else "slider and field"
        elif isinstance(w, QAbstractButton):
            kind, name = KINDS.get(type(w).__name__, "button"), clean(w.text())
            if spoken == "Node":           # reads the node's own name
                name = "the node's name"
            elif not name:
                kind, name = ICON, re.sub(r" \(\w\)$", "", spoken)
            if place.endswith("tabs"):     # "Effects  5", "Settings 1 set": the count is the scene's
                kind, name = "tab", re.sub(r"\s+\d+( set)?$", "", name)
        elif isinstance(w, QComboBox):
            if spoken in MENU_ROWS:
                continue
            row = [x for x in labels if abs(mid(x).y() - mid(w).y()) < 8 and mid(x).x() < mid(w).x()]
            kind, name = "menu", clean(row[-1].text()) if row else (spoken or "Display")
        elif isinstance(w, QLineEdit) and place != "Properties":
            kind, name = "field", clean(w.placeholderText()) or ("version" if place == "Bottom bar" else "search")
        else:
            continue                       # sliders and fields of Properties: said by their row's label
        tip = tip_of(w, name, spoken)
        if not tip and (not name or kind == ICON):
            stats["left out"].add(f"{type(w).__name__} in {place}")
            continue
        if not w.isEnabled():
            kind += ", greyed until it can act"
        stats["controls"] += 1
        section = [text for y, text in heads if y <= mid(w).y()][-1:] if place == "Properties" else []
        out.append((" › ".join([place, *section]), name, kind, tip))
    return out


def by_place(rows, first: str = "") -> list:
    """Sections from rows, the places in the order they came."""
    out: dict = {}
    for place, name, kind, tip in rows:
        out.setdefault(place, []).append((name, kind, tip))
    return [(first + p, "", r) for p, r in out.items()]


def menu_rows(menu, path: str, skip=("Font size", "Move to group")) -> list:
    out = []
    for a in menu.actions():
        if a.isSeparator() or not a.text():
            continue
        name, _, key = a.text().partition("\t")
        name, _gap, key2 = name.partition("    ")
        key, plain = key or key2, clean(a.toolTip())
        tip = "" if plain in (name, clean(a.text()), "On", "Off") else tip_of(a, name)
        if a.menu():
            if name in skip:     # plain sizes; the scene's own groups
                out.append((name, f"{path} ›", "One choice each: " + (
                    ", ".join(clean(x.text()) for x in a.menu().actions()) if name == "Font size" else
                    "the groom's groups, New group")))
            else:
                out += menu_rows(a.menu(), f"{path} › {name}")
        else:
            out.append((re.sub(r" of 1 lock$", "", name), path + (f", {key}" if key else ""), tip))
    return out


def houdini_look(app) -> None:
    """The panel as it looks inside Houdini 22: its default theme's colours (houdini_theme.json, read from a running
    Houdini) and its own fonts. Without them the panel falls back to the MonoFX palette, which no artist sees."""
    roles = json.loads((Path(__file__).parent / "houdini_theme.json").read_text(encoding="utf-8"))
    for role, colour in roles.items():
        app.setProperty("pluto_" + role, QColor(colour))
    folder = next(iter(sorted(Path("C:/Program Files/Side Effects Software").glob("Houdini 22*/houdini/fonts"))), None)
    for font in folder.glob("Source*.[ot]tf") if folder else ():
        QFontDatabase.addApplicationFont(str(font))
    if "Source Sans Pro" not in QFontDatabase.families():
        print("note: Houdini's font was not found: the picture uses another one")


def picture(ui, path: Path) -> None:
    """The panel with its areas numbered, as Houdini's help marks a screenshot."""
    grab, side = ui.grab(), 44
    shot = QPixmap(grab.width() + 2 * side, grab.height())
    shot.fill(QColor("#ffffff"))
    p = QPainter(shot)
    p.drawPixmap(side, 0, grab)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont("Segoe UI")
    font.setPixelSize(20)
    font.setBold(True)
    p.setFont(font)
    for name, number in AREAS:
        w = next((x for x in ui.findChildren(QWidget, name) if x.isVisibleTo(ui)), None)
        if w is None:
            continue
        r = w.visibleRegion().boundingRect()      # a scrolled column: only what shows
        if name == "ShellsSection":               # its words start at its own edge: the frame goes round them
            r.adjust(-6, -4, 4, 2)
        r = QRect(w.mapTo(ui, r.topLeft()) + QPoint(side, 0), r.size()).intersected(
            QRect(side, 0, grab.width(), grab.height())).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor("#f59e0b"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r)
        left = r.center().x() < grab.width() * 0.6           # the number beside its area, never over a word
        dot = QRect(7 if left else shot.width() - 37, r.center().y() - 15, 30, 30)
        p.setBrush(QColor("#f59e0b"))
        p.drawEllipse(dot)
        p.setPen(QColor("#111111"))
        p.drawText(dot, Qt.AlignmentFlag.AlignCenter, str(number))
    p.end()
    shot.save(str(path))


def panel_pages(folder: Path) -> dict[str, str]:
    import test_grooming_effects_panel as T
    from tools.fx.grooming import ui as ui_mod, ui_menubar as MB
    # the panel saves its open tab on a click: never into the artist's own preferences
    ui_mod.PREFS_PATH = os.path.join(tempfile.mkdtemp(), "grooming_prefs.json")
    app = QApplication.instance() or QApplication([])
    houdini_look(app)
    _adapter, ui, c = T._panel(app)
    button = lambda spoken: next((b for b in ui.findChildren(QAbstractButton)  # noqa: E731
                                  if b.accessibleName() == spoken and b.isVisibleTo(ui)), None)
    seen: set = set()
    key = lambda r: (r[0], r[1], r[2].split(',')[0])  # noqa: E731 - greyed or not is the same control

    def new() -> list:
        app.processEvents()
        rows = [r for r in controls(ui) if key(r) not in seen]
        seen.update(key(r) for r in rows)
        return rows

    def pick(lock_id: int) -> None:
        c.select_locks([lock_id])
        ui.set_selection(c.selection)
        app.processEvents()

    panel = by_place(new())
    pick(1)
    if button("More settings") is not None and not any(r[1] == "Latest join" for r in controls(ui)):
        button("More settings").click()
    props = by_place(new())
    ui.resize(1100, 1120)                  # tall enough for LOOK and SHOT
    app.processEvents()
    picture(ui, folder / "panel.png")
    pick(2)                                # a lock with a value of its own: its row gets a reset button
    props += [("A row with its own value", "", [r[1:] for r in new()])]
    pick(1)
    for tab in ("Effects", "Shading"):
        if button(f"{tab} tab") is not None:
            button(f"{tab} tab").click()
            props += by_place(new(), f"{tab} tab › ")
    menus = [(n, "A lock selected. A right click on its row shows the same." if n == "Locks" else "",
              menu_rows(MB.fill(ui, n), n)) for n in ("File", "Tools", "Display", "Locks", "Effects")]
    ui.close()
    return {"panel": page("Panel: what is always there", "The bars, the SHELLS section and the buttons of the LOCKS tree.",
                          panel),
            "properties": page("Properties column", "What can be set on the selected lock, group or All locks. Empty until "
                               "a row is selected in the LOCKS tree.", props),
            "menus": page("Menu bar", "Every item of the panel's menus, and the menu it sits in.", menus,
                          where=True)}


# ---- the viewport, by what the artist does ----
def viewport_page() -> str:
    from tools.fx.grooming import points_keys as pk

    def bar(shown: str) -> list:
        return [(label, "Toolbar", tip) for _p, _k, label, tip, at in pk.TOOLBAR if shown in at]

    def keys(tool, step, mode=None) -> list:
        return [(r["label"], "Key: " + r["key"].replace("LMB", "left mouse"), "") for r in pk.hud_template(tool, step, mode)["rows"] if r.get("key")]

    def right(nodes, path="Right click") -> list:
        out = []
        for n in nodes:
            if n == pk.MENU_SEP or str(n[1]).startswith(("move_", "whorl_add_")):   # the scene's groups and whorls
                continue
            if n[0] == "strip":
                out += [(t, path + (f", {k}" if k else ""), "") for _i, t, k in n[3]]
            elif n[0] == "menu":
                out += right(n[3], f"{path} › {n[2]}")
            else:
                out.append((n[2], path + (f", {n[3]}" if n[3] else ""), ""))
        return out

    select, edit = right(pk.menu_layout(pk.STEP_SELECT)), right(pk.menu_layout(pk.STEP_EDIT))
    both = [r for r in select if r in edit]
    pick_keys = keys(pk.TOOL_POINTS, pk.STEP_SELECT)
    edit_keys = keys(pk.TOOL_POINTS, pk.STEP_EDIT, "move")
    section_keys = [r for r in keys(pk.TOOL_POINTS, pk.STEP_EDIT, "section") if r not in edit_keys]
    in_section = ("Section", "Tilt deg", "Reset tilt", "Width ×", "Depth ×")
    menu_section = ("Section (width, depth, tilt)", "Falloff: one handle fewer", "Falloff: one handle more", "Reset tilt",
                    "Reset width and depth")
    edit_only = [r for r in edit if r not in both]
    return page(
        "Viewport", "What each tool does in Houdini's Scene Viewer: the toolbar above it, the keys (also in the HUD) and "
        "the right-click menu.", [
            ("Choose a tool", "The toolbar shows while a tool is on. In the panel: the Tools menu.", bar("*")),
            ("Pick locks", "Edit points, first step.", bar("points/select") + pick_keys
             + [r for r in select if r not in both]),
            ("Move, rotate, scale handles", "Edit points, second step: the handles of the picked locks show.",
             [r for r in bar("points/edit") if r[0] not in in_section] + edit_keys
             + [r for r in edit_only if r[0] not in menu_section]),
            ("Tilt, width and depth at a handle", "Section mode, inside Edit points' second step.",
             [r for r in bar("points/edit") if r[0] in in_section] + section_keys
             + [r for r in edit_only if r[0] in menu_section]),
            ("Act on the picked locks", "The right-click menu in both steps of Edit points.", both),
            ("Draw a lock", "", bar("draw") + keys(pk.TOOL_DRAW, pk.STEP_SELECT))], where=True)


def keys_page() -> str:
    from tools.fx.grooming import controller as ctl
    return page("Keys", "The panel's keys and clicks.", [("Keys", "", [(k, t, "") for k, t in ctl.SHORTCUTS])], where=True)


if __name__ == "__main__":
    out_folder = Path(sys.argv[1])
    out_folder.mkdir(parents=True, exist_ok=True)
    pages = {**panel_pages(out_folder), "viewport": viewport_page(), "keys": keys_page()}
    for page_name, page_text in pages.items():
        (out_folder / f"{page_name}.md").write_text(page_text, encoding="utf-8", newline="\n")
        print(f"{page_name}.md: {len(page_text)} characters, {page_text.count('| **')} entries")
    print(f"left out: {sorted(stats['left out'])}")
