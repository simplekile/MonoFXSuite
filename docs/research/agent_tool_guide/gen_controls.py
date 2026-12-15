"""Prototype (research, not shipped): the MONO Grooming control reference, read from the running panel.

Opens the panel offscreen with the tests' fake adapter (no Houdini), puts it in a few states and writes every visible
control with its tooltip, the menus, the viewport toolbar, the viewport's right-click menu and the HUD's keys.
Run from the repo root: python docs/research/agent_tool_guide/gen_controls.py <out folder>
"""
from __future__ import annotations

import html
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = [os.getcwd(), str(Path("tests").resolve())]

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QLabel, QLineEdit, QAbstractSlider,  # noqa: E402
                               QWidget)

PLACES = (("NodeRow", "Top line (node)"), ("RestAnim", "Top bar"), ("TopBar", "Top bar"),
          ("ActionBar", "Bottom bar"), ("ShellsSection", "SHELLS section (above the tree)"),
          ("FolderTabs", "Properties column: tabs"), ("PropsPane", "Properties column"), ("TreePane", "LOCKS tree"))
MENU_ROWS = ("Motion", "Side")     # rows whose value is a menu: the row says it, the menu itself is skipped
KINDS = {"QCheckBox": "checkbox", "QLineEdit": "field", "QPushButton": "button", "QToolButton": "button"}
stats = {"controls": 0, "skipped": [], "no_tip": [], "no_name": []}


def clean(text: str) -> str:
    text = re.sub(r"<span.*?</span>", "", text or "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"</?(?:b|i|br|p|div|font|nobr)\b[^>]*>", "", text))).strip()


def tip_of(w, name: str) -> str:
    tip = re.split(r"\n\s*\n?Inherited from", w.toolTip() or "")[0]
    tip = clean(tip)
    if tip.startswith("Inherited from"):
        return ""
    return tip[len(name) + 2:] if name and tip.lower().startswith(name.lower() + ":") else tip


def place_of(w) -> str:
    names, p = [], w
    while p is not None:
        names.append(p.objectName())
        p = p.parentWidget()
    return next((label for key, label in PLACES if key in names), "")


def controls(ui) -> list[tuple[str, str, str, str]]:
    out = []
    top = lambda w: w.mapTo(ui, QPoint(0, w.height() // 2)).y()  # noqa: E731
    # OVERLAP, LOOK, SHOT ...: the words beside a control whose own words repeat ("Add", "Reset")
    heads = sorted((top(x), clean(x.text())) for x in ui.findChildren(QLabel)
                   if x.isVisibleTo(ui) and place_of(x) == "Properties column" and clean(x.text()).isupper())
    for w in ui.findChildren(QWidget):
        if not w.isVisibleTo(ui):
            continue
        if isinstance(w, QLabel):          # a setting's row: its label carries the name and the help
            if "Inherited from" not in (w.toolTip() or ""):
                continue
            name = clean(w.text())
            kind = "menu" if name in MENU_ROWS else "setting: slider + field"
        elif isinstance(w, QAbstractButton):
            kind, name = KINDS.get(type(w).__name__, "button"), clean(w.text())
            if not name or len(w.accessibleName()) > len(name):
                spoken = clean(w.accessibleName())
                kind, name = (kind, f"{name}" if name else f"{spoken}") if name else ("icon button", spoken)
        elif isinstance(w, QComboBox):
            kind, name = "menu", clean(w.accessibleName()) or clean(w.currentText())
            if name in MENU_ROWS:
                continue
        else:
            if isinstance(w, QLineEdit) and place_of(w) != "Properties column":
                stats["skipped"].append(f"field in {place_of(w)}: {clean(w.toolTip())[:40]}")
            continue                       # sliders and fields: said by their row's label
        tip = tip_of(w, name)
        if not w.isEnabled():
            kind += ", greyed in this state"
        if not name and not tip:
            stats["skipped"].append(f"{type(w).__name__} in {place_of(w)}")
            continue
        stats["controls"] += 1
        if not tip:
            stats["no_tip"].append(name)
        if not name:
            stats["no_name"].append(tip[:60])
        place = place_of(w)
        section = [text for y, text in heads if y <= top(w)][-1:] if place == "Properties column" else []
        place = " › ".join([place, *section])
        out.append((place, name or "(no name)", kind, tip))
    return out


def menu_lines(menu, depth=0) -> list[str]:
    out = []
    for a in menu.actions():
        if a.isSeparator() or not a.text():
            continue
        name, _, key = a.text().partition("\t")
        name, gap, key2 = name.partition("    ")
        key = key or key2
        tip = clean(a.toolTip())
        tip = "" if tip.split(" ")[0:2] == clean(a.text()).split(" ")[0:2] and len(tip) <= len(clean(a.text())) else tip
        out.append("  " * depth + f"- {name}" + (f" [{key}]" if key else "") + (f": {tip}" if tip else ""))
        if a.menu():
            out += menu_lines(a.menu(), depth + 1)
    return out


def table(rows, state: str) -> list[str]:
    out, last = [], None
    for place, name, kind, tip in rows:
        if place != last:
            out += ["", f"### {place}" + (f" ({state})" if state else "")]
            last = place
        out.append(f"- **{name}** ({kind})" + (f": {tip}" if tip else ""))
    return out


def panel_pages() -> dict[str, str]:
    import test_grooming_effects_panel as T
    from tools.fx.grooming import ui as ui_mod, ui_menubar as MB
    # the panel saves its open tab on a click: never into the artist's own preferences
    ui_mod.PREFS_PATH = os.path.join(tempfile.mkdtemp(), "grooming_prefs.json")
    app = QApplication.instance() or QApplication([])
    _adapter, ui, c = T._panel(app)
    key = lambda r: r[:3]  # noqa: E731
    first = controls(ui)
    seen = {key(r) for r in first}
    panel = ["# Panel: always there"] + table(first, "")
    c.select_locks([1])
    ui.set_selection(c.selection)
    app.processEvents()
    more = next((b for b in ui.findChildren(QAbstractButton) if b.accessibleName() == "More settings"), None)
    if more is not None and not any(isinstance(w, QLabel) and w.isVisibleTo(ui) and clean(w.text()) == "Latest join"
               for w in ui.findChildren(QLabel)):
        more.click()
        app.processEvents()
    lock = [r for r in controls(ui) if key(r) not in seen]
    seen |= {key(r) for r in lock}
    props = ["# Properties column: one or more locks selected", "Shown only while a lock, a group or All locks is selected "
             "in the LOCKS tree."] + table(lock, "a lock selected")
    c.select_locks([2])                    # a lock with a value of its own: its row gets a reset button
    ui.set_selection(c.selection)
    app.processEvents()
    own = [r for r in controls(ui) if key(r) not in seen]
    seen |= {key(r) for r in own}
    props += table(own, "a setting has its own value")
    c.select_locks([1])
    ui.set_selection(c.selection)
    app.processEvents()
    for tab in ("Effects tab", "Shading tab"):
        b = next((x for x in ui.findChildren(QAbstractButton) if x.accessibleName() == tab), None)
        if b is None:          # an older panel without this tab
            continue
        b.click()
        app.processEvents()
        more = [r for r in controls(ui) if key(r) not in seen]
        seen |= {key(r) for r in more}
        if more:
            props += ["", f"## After a click on the {tab}"] + table(more, "")
    menus = ["# Menu bar"]
    for name in ("File", "Tools", "Display", "Locks", "Effects"):
        menus += ["", f"### {name}" + (" (a lock selected; a right click on its row shows the same)" if name == "Locks"
                                         else "")] + menu_lines(MB.fill(ui, name))
    ui.close()
    return {"panel": "\n".join(panel), "properties": "\n".join(props), "menus": "\n".join(menus)}


def viewport_page() -> str:
    from tools.fx.grooming import points_keys as pk
    where = {"*": "always, with a tool on", "points/select": "Edit points while picking locks",
             "points/edit": "Edit points while editing handles", "draw": "Draw lock"}
    out = ["# Viewport (Houdini's Scene Viewer, not the panel)", "", "## Toolbar above the viewport"]
    for shown in where:
        out += ["", f"### Shown: {where[shown]}"]
        out += [f"- **{label}** ({kind}): {tip}" for _p, kind, label, tip, at in pk.TOOLBAR if shown in at]

    def walk(nodes, depth=0):
        for n in nodes:
            if n == pk.MENU_SEP:
                continue
            if n[0] == "strip":
                yield "  " * depth + f"- {n[2]}: " + ", ".join(t + (f" [{k}]" if k else "") for _i, t, k in n[3])
            elif n[0] == "menu":
                yield "  " * depth + f"- {n[2]} ›"
                yield from walk([x for x in n[3] if not str(x[1:2]).startswith(("('move_", "('whorl_add_"))], depth + 1)
            else:
                yield "  " * depth + f"- {n[2]}" + (f" [{n[3]}]" if n[3] else "")
    for step, words in ((pk.STEP_SELECT, "picking locks"), (pk.STEP_EDIT, "editing handles")):
        out += ["", f"## Right-click menu, Edit points, {words}"] + list(walk(pk.menu_layout(step)))
    huds = ((pk.TOOL_POINTS, pk.STEP_SELECT, None, "Edit points, picking locks"),
            (pk.TOOL_POINTS, pk.STEP_EDIT, "move", "Edit points, editing handles (Move / Rotate / Scale)"),
            (pk.TOOL_POINTS, pk.STEP_EDIT, "section", "Edit points, editing handles (Section mode)"),
            (pk.TOOL_DRAW, pk.STEP_SELECT, None, "Draw lock"))
    for tool, step, mode, words in huds:
        out += ["", f"## Keys: {words}"]
        out += [f"- {r['label']}: {r['key']}" for r in pk.hud_template(tool, step, mode)["rows"] if r.get("key")]
    return "\n".join(out)


def keys_page() -> str:
    from tools.fx.grooming import controller as ctl
    return "# Keys\n\n" + "\n".join(f"- {k}: {t}" for k, t in ctl.SHORTCUTS)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    pages = {**panel_pages(), "viewport": viewport_page(), "keys": keys_page()}
    for name, text in pages.items():
        (folder / f"{name}.md").write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"{name}.md: {len(text)} characters")
    print(f"{stats['controls']} panel controls; no help: {len(stats['no_tip'])} {stats['no_tip']};"
          f" no name: {len(stats['no_name'])} {stats['no_name']};"
          f" left out: {sorted(set(stats['skipped']))}")
