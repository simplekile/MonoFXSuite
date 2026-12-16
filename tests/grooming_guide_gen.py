"""The control lists of the MONO Grooming guide (tools/fx/grooming/guide/controls), read from the running panel.

Opens the panel offscreen with the tests' fake adapter (no Houdini), puts it in the states an artist meets and writes
every visible control with its tooltip, the menus, the right-click menus, the viewport's tools, the keys, and a picture
of the panel with its areas numbered. tests/test_grooming_guide.py fails when the lists in the repo differ.
After a change of the panel, from the repo root: python tests/grooming_guide_gen.py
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
ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "tools" / "fx" / "grooming" / "guide"
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QPixmap  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QLabel, QLineEdit, QWidget)  # noqa: E402

PLACES = (("PageBar", "Page bar"), ("ShotBar", "Bottom bar of the Shot page"), ("ShotPage", "Picked character"),
          ("ShellStrip", "SHELLS › picked shell"), ("BonesStrip", "Bones strip"), ("PaintStrip", "Paint strip"),
          ("RowBar", "Bar under the tree"), ("NodeRow", "Node line"), ("RestAnim", "Top bar"), ("TopBar", "Top bar"),
          ("ActionBar", "Bottom bar"), ("ShellsSection", "SHELLS"), ("FolderTabs", "Properties › tabs"),
          ("PropsPane", "Properties"), ("TreePane", "LOCKS tree"))   # the inner ones first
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
            elif spoken == "Shot":         # the same for the shot, its tooltip has the project's path
                name = "the shot's name"
                w.setToolTip("The shot the list is read from. Click: another shot of the project")
            elif place == "Bottom bar of the Shot page":      # "Build and cache 2": the count is the selection's
                name = re.sub(r" \d+$", "", name)
            elif not name:
                kind, name = ICON, re.sub(r" \(\w\)$", "", spoken)
            if place.endswith("tabs"):     # "Effects  5", "Settings 1 set": the count is the scene's
                kind, name = "tab", re.sub(r"\s+\d+( set)?$", "", name)
        elif isinstance(w, QComboBox):
            if spoken in MENU_ROWS:
                continue
            row = [x for x in labels if abs(mid(x).y() - mid(w).y()) < 8 and mid(x).x() < mid(w).x()]
            kind = "menu"
            name = clean(row[0].text()) if row else spoken or {"Top bar": "Display", "Bar under the tree": "Blend"}.get(
                place, "the lock to give them to")
        elif isinstance(w, QLineEdit) and place != "Properties":
            kind, name = "field", clean(w.placeholderText()) or ("version" if place == "Bottom bar" else clean(w.toolTip()))
        elif isinstance(w, QLineEdit):     # a layer's, an effect's value: the words left of its field
            row = [x for x in labels if abs(mid(x).y() - mid(w).y()) < 8 and mid(x).x() < mid(w).x()]
            name = spoken or (clean(row[0].text()) if row else "")
            if not name or any("Inherited from" in (x.toolTip() or "") for x in row):
                continue                   # a setting's field: said by its label
            kind = "field"
            if not w.toolTip() and row:
                w.setToolTip(row[0].toolTip())
        else:
            continue
        tip = tip_of(w, name, spoken)
        if tip in ("Fold this section", "Show this section"):
            continue
        if name in ("On", "Off") and place == "Properties":      # its row says what is on
            row = [x for x in labels if abs(mid(x).y() - mid(w).y()) < 8 and mid(x).x() < mid(w).x()]
            name, kind = (clean(row[0].text()), "on / off button") if row else (name, kind)
        if kind == ICON:               # "Add effect on the picked row", "Remove the picked key (Del)"
            short = re.split(r" \(| on the picked row$", name)[0]
            tip, name = ("" if tip == short else tip), short
        name = re.sub(r"^(Keep the name) .*", r"\1", name)      # the scene's own name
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


def menu_rows(menu, path: str, skip=("Font size", "Move to group", "Viewport keys", "Other locks...", "Move to...",
                                "Copy to...")) -> list:
    out = []
    for a in menu.actions():
        if a.isSeparator() or not a.text():
            continue
        name, _, key = a.text().partition("\t")
        name, _gap, key2 = name.partition("    ")
        key, plain = (key or key2).replace("(Tool bar)", ""), clean(a.toolTip())
        tip = "" if plain in (name, clean(a.text()), "On", "Off") else tip_of(a, name)
        if a.menu():
            if name in skip:     # plain sizes; the scene's own groups
                out.append((name, f"{path} ›", "One choice each: " + (
                    ", ".join(clean(x.text()) for x in a.menu().actions()) if name == "Font size" else
                    {"Viewport keys": "the same list as in keys.md", "Other locks...": "every other lock",
                     "Move to...": "All locks, a group or a lock", "Copy to...": "All locks, a group or a lock"}.get(
                        name, "the groom's groups, New group"))))
            else:
                out += menu_rows(a.menu(), f"{path} › {name}")
        else:
            out.append((re.sub(r" of 1 lock$| \(\d+\)$|(?<=^Keep the name) .*", "", name), path + (f", {key}" if key else ""), tip))
    return out


def cell_rows(ui, row, cell: str) -> list:
    """What a right click on a row's Skin or Guide cell offers."""
    from PySide6.QtWidgets import QMenu
    from tools.fx.grooming import ui as U, ui_shelf as SF
    menu = SF.cell_menu(ui, ui._rows[row].data(U.COL_NAME, U.ROLE_ROW), cell, QMenu(ui))
    for a in menu.actions():                        # the title, the headings and the line for no match
        if not a.isVisible() or (not a.isEnabled() and "mask" not in a.text()):
            a.setText("")
    return menu_rows(menu, "Right click")


def houdini_look(app) -> None:
    """The panel as it looks inside Houdini 22: its default theme's colours (houdini_theme.json, read from a running
    Houdini) and its own fonts. Without them the panel falls back to the MonoFX palette, which no artist sees."""
    roles = json.loads((ROOT / "tests" / "fixtures" / "grooming" / "houdini_theme.json").read_text(encoding="utf-8"))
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


def scene():
    """The fake scene: two groups, a lock with a value of its own, a drawn lock, missing locks, a cap and a sheet."""
    import test_grooming_bones_panel as B
    import test_grooming_effects_panel as T
    import test_grooming_shells_panel as H
    from tools.fx.grooming.model import Orphan

    class Scene(H.ShellAdapter, T.EffectsAdapter):
        def __init__(self) -> None:
            T.EffectsAdapter.__init__(self)
            data = self.read_data(self.node)
            cap = data.add_cap([0.0, 1.7, 0.0], H.KEYS, "Cap")
            data.bind_lock(1, cap.id, [[0, [0.2, 0.2], 1.0]])
            data.orphans += [Orphan(id=9, name="back_old", group="back"), Orphan(id=10, name="back_older", group="back")]
            data.id_high = 10
            self.text = data.to_json()
            self.cap = cap.id

        def rig_review(self, node):
            return dict(B.CHANGED)

        def rig_bone_info(self, node, lock_id, data=None) -> str:
            return ""

    adapter = Scene()
    adapter.points_state = T._state_module()
    return adapter


class Panel:
    def __init__(self) -> None:
        from tools.fx.grooming import controller as ctl, ui as ui_mod
        # the panel saves its open tab on a click: never into the artist's own preferences
        ui_mod.PREFS_PATH = os.path.join(tempfile.mkdtemp(), "grooming_prefs.json")
        ui_mod.houdini_scale = lambda: 1.0
        self.app = QApplication.instance() or QApplication([])
        houdini_look(self.app)
        self.adapter, self.ui = scene(), ui_mod.GroomingUI()
        self.c = ctl.GroomController(self.adapter, self.ui)
        ctl.bind(self.ui, self.c)
        self.c.set_node(self.adapter.node)
        self.ui.resize(1100, 900)
        self.ui.show()
        self.seen: set = set()
        self.app.processEvents()

    def new(self) -> list:
        """Controls not listed before (greyed or not is the same control)."""
        self.app.processEvents()
        key = lambda r: (r[0].split(" › ")[0], r[1], r[2].split(",")[0], r[3])  # noqa: E731
        rows = [r for r in controls(self.ui) if key(r) not in self.seen]
        self.seen.update(key(r) for r in rows)
        return rows

    def pick(self, kind: str, *ids) -> None:
        self.c.select(kind, ids)
        self.ui.set_selection(self.c.selection)
        self.app.processEvents()

    def click(self, spoken: str) -> None:
        b = next((b for b in self.ui.findChildren(QAbstractButton)
                  if spoken in (b.accessibleName(), clean(b.text())) and b.isVisibleTo(self.ui)), None)
        if b is None:
            raise SystemExit(f"the panel has no button {spoken!r} in this state")
        b.click()
        self.app.processEvents()

    def row_menu(self, key) -> list:
        """By a plain walk: Qt keeps a QTreeWidgetItemIterator registered on the tree, and the next change of the rows
        crashed."""
        from tools.fx.grooming import ui as U

        def under(parent):
            for k in range(parent.childCount()):
                yield parent.child(k)
                yield from under(parent.child(k))
        for item in under(self.ui._tree.invisibleRootItem()):
            row = item.data(U.COL_NAME, U.ROLE_ROW) or {}
            if row.get("kind") == key[0] and key[1] in (None, row.get("id")):
                break
        else:
            raise SystemExit(f"the tree has no row {key}")
        self.ui._tree.setCurrentItem(item)
        menu = self.ui._menu()
        self.ui._fill_row_menu(item, menu)
        return menu_rows(menu, "Right click")


def states(heading: str, rows, note: str = "") -> tuple:
    """One section of a state: the words of its place go before the help when they are not the Properties column."""
    return heading, note, [(n, k, t) for _p, n, k, t in rows]


def panel_pages(folder: Path) -> dict[str, str]:
    from tools.fx.grooming import ui_menubar as MB
    from tools.fx.grooming.ui import ORPHANS_ROW as ORPHANS
    P = Panel()
    c, ui = P.c, P.ui
    panel = by_place(P.new())
    P.pick("locks", 1)
    if not any(r[1] == "Latest join" for r in controls(ui)):
        P.click("More settings")
    props = by_place(P.new())
    ui.resize(1100, 1120)                  # tall enough for LOOK and SHOT
    P.app.processEvents()
    picture(ui, folder / "panel.png")
    P.pick("locks", 2)
    props.append(states("A row with its own value", P.new()))
    P.pick("locks", 1, 2)
    props.append(states("Several locks", P.new()))
    P.pick("locks", 5)
    props.append(states("A drawn lock", P.new()))
    P.pick("group", "fringe")
    props.append(states("A group", P.new()))
    P.pick("defaults")
    props.append(states("All locks", P.new()))
    P.pick("orphan", 9)
    props.append(states("A missing lock", P.new()))
    P.pick("locks", 1)
    for tab in ("Effects", "Shading"):
        P.click(f"{tab} tab")
        props += by_place(P.new(), f"{tab} tab › ")
    P.click("Settings tab")
    menus = [(n, "With a lock selected. A right click on its row shows the same." if n == "Locks" else "",
              menu_rows(MB.fill(ui, n), n)) for n in ("File", "Tools", "Display", "Locks", "Effects", "Help")]
    rows = [("Right click a group", "", P.row_menu(("group", "fringe"))),
            ("Right click a drawn lock", "Only what a modelled lock does not have.",
             [r for r in P.row_menu(("locks", 5)) if r[0] not in {x[0] for x in menus[3][2]}]),
            ("Right click a missing lock", "", P.row_menu(("orphan", 9))),
            ("Right click Missing locks", "", P.row_menu((ORPHANS, None)))]

    # lines over the tree
    data = c.data()
    data.lock(3).match, data.lock(4).match = "unsure", "new"
    P.adapter.text = data.to_json()
    c.refresh()
    panel.append(states("After Detect locks", P.new(), "A line over the tree, while locks are new or to check."))
    P.pick("locks", 1)
    c.toggle_isolate()
    panel.append(states("While isolated", P.new(), "A line over the tree."))
    c.toggle_isolate()

    # the shelf: off by default
    ui.set_shelf_shown(True)
    off = "Hidden until Display > Effect shelf. Its buttons add to the cell picked."
    c.pick_cell("group", "fringe", "skin")
    skin_shelf = states("The shelf on a Skin cell", P.new(), off)
    c.pick_cell("group", "fringe", "guide")
    guide_shelf = states("The shelf on a Guide cell", P.new(), off)
    ui.set_shelf_shown(False)
    c.pick_cell("group", "fringe", "skin")

    # density layers and their masks
    P.pick("group", "fringe")
    c.add_density_layer()
    density = c.selection[1][0]
    layers = [states("A density layer", P.new())]
    c.add_mask_layer("paint")
    paint = c.selection[1][0]
    layers.append(states("A paint layer", P.new()))
    c.toggle_paint()
    layers.append(states("While painting", P.new()))
    c.toggle_paint()
    c.add_mask_layer("fill")
    fill = c.selection[1][0]
    layers.append(states("A fill layer", P.new()))
    layers += [("Right click a density layer", "", P.row_menu(("layer", density))),
               ("Right click a paint layer", "", P.row_menu(("layer", paint))),
               ("Right click a fill layer", "", P.row_menu(("layer", fill)))]

    # effects
    c.pick_cell("group", "fringe", "guide")
    effects = []
    effects.append(("Right click a Guide cell", "Also the + on the row.", cell_rows(ui, ("group", "fringe"), "guide")))
    layers += [("Right click a Skin cell", "Also the + on the row. With several density layers a mask asks which one.",
                cell_rows(ui, ("group", "fringe"), "skin")), skin_shelf]
    for kind in ("clump", "curl", "kink", "frizz", "length", "bend"):
        eid = c.effects_add(kind)
        effects.append(states(c.data().effect(eid).name, P.new()))
    mask = c.effects_mask_add("paint", eid)
    effects.append(states("An effect's mask", P.new()))
    effects += [("Right click an effect", "", P.row_menu(("effect", eid))[1:]),       # [0]: the effect's own name
                ("Right click an effect's mask", "", P.row_menu(("effect_mask", mask)))]

    effects.append(guide_shelf)
    c.pick_cell("locks", 1, "guide")                # Fringe's lock: the effects come from its group
    here = list({r[1]: r for r in P.new() if r[1] in ("Make own", "Bend")}.values())       # one effect stands for all
    effects.append(states("Effects tab of a lock", here, "Its own effects, then the ones from its group and from All locks."))
    low = c.effects_add("bend")
    effects.append(("Right click an effect that replaces one above", "Only what another effect does not have.",
                    [r for r in P.row_menu(("effect", low))[1:] if "instead" in r[0]]))
    c.effects_remove(low)
    c.pick_cell("locks", 1, "skin")
    c.section_open()
    effects.append(states("Section shape", P.new(), "Properties, Settings tab, SHAPE: Edit."))
    c.section_back()

    # shells, bones, node settings
    c.shell_pick(P.adapter.cap)
    shells = [("New shell", "", next(s[2] for s in panel if s[0] == "SHELLS")), states("A picked shell", P.new()),
              ("Right click a shell", "", shell_menu(ui))]
    c._bones_review, c._bones_key = None, None
    c.bones_gate("v004")
    panel.append(states("Bones strip", P.new(), "In place of the bottom bar when Publish would change the bone chains."))
    c.bones_back()
    ui.show_settings(ui._ask("settings_info") or {})
    panel.append(states("Node settings", P.new(), "File > Node settings and undo cache…"))
    ui.close()
    return {"panel": page("Panel: what is always there", "The bars, the SHELLS section and the LOCKS tree's own controls.",
                          panel),
            "properties": page("Properties column", "What can be set on the selected lock, group or All locks. Empty until "
                               "a row is selected in the LOCKS tree.", props),
            "layers": page("Density layers and masks", "What shows when a density layer or one of its mask layers is "
                           "selected under a row's Skin cell.", layers),
            "effects": page("Effects", "What shows when an effect is selected under a row's Guide cell. A control is "
                            "listed under the first effect that has it. Section shape is opened from Properties, "
                            "Shape.", effects),
            "shells": page("Shells", "The SHELLS section, above the LOCKS tree. It shows once the node has a shell (Tools > Add cap, "
                           "Add sheet), or always with Display > Shells.", shells),
            "menus": page("Menus", "The menu bar, then the right-click menus of the LOCKS tree.", menus + rows,
                          where=True)}


def shot_page() -> str:
    """The Shot page over a made-up shot of two characters, by what the picked one needs."""
    import test_grooming_shot_page as S
    root = Path(tempfile.mkdtemp())
    for asset in ("char_Helen", "char_Robot"):
        S._groom(root, asset, "v001")
    names = ("char_Helen", "char_Robot")
    S._anim(root, "v001", names)
    P = Panel()
    P.new()                                                  # the Groom page's own are listed apart
    work = P.adapter.shot_work = S.Work(root)
    P.ui.background = lambda run, done: done(run(), None)
    P.ui._page_cells["shot"].click()
    P.c.shot_select(["char_Helen"])
    out = [states("Always there", P.new())]
    P.c.shot_run(only_build=True)
    P.c.shot_select(["char_Helen"])
    out.append(states("A character with a node", P.new()))
    P.ui.shot_running(True)
    out.append(states("While it runs", P.new()))
    P.ui.shot_running(False)
    S._anim(root, "v002", names)
    P.c.shot_refresh(fresh=True)
    P.c.shot_select(["char_Helen"])
    out.append(states("A newer anim or groom is out", P.new()))
    work.rest = {"char_Robot": ["hair_01"]}
    P.c.shot_select(["char_Robot"])
    P.c.shot_run()
    out.append(states("A character that waits for a second click", P.new()))
    work.rest = {}
    P.c.shot_run()
    P.c.shot_select(["char_Robot"])
    out.append(states("Nothing left to do", P.new()))
    P.ui.set_page("groom")
    P.new()
    P.ui.set_shot_node("char_Helen", "sh010")
    out.append(states("On the Groom page, with a shot's node", P.new(), "In the place of Publish and its version."))
    P.ui.close()
    return page("Shot page", "The grooms of a shot: each character's published groom on its anim, then cached. A button is "
                "listed the first time it shows; the number on it is how many characters it takes.", out)


def shell_menu(ui) -> list:
    """The items a right click on a shell shows (its menu is built and run in one go: read when it opens)."""
    from PySide6.QtGui import QContextMenuEvent
    from PySide6.QtWidgets import QMenu
    from tools.fx.grooming import ui_shells as S
    got: list = []
    real = S.QMenu

    class Menu(QMenu):
        def exec(self, *_a):
            got.extend(menu_rows(self, "Right click"))

    S.QMenu = Menu
    try:
        box = next(w for w in ui.findChildren(S._ShellList) if w.isVisibleTo(ui))
        at = QPoint(40, box._row_h() // 2)
        box.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, at, box.mapToGlobal(at)))
    finally:
        S.QMenu = real
    return got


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


def write(folder: Path) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    pages = {**panel_pages(folder), "shot": shot_page(), "viewport": viewport_page(), "keys": keys_page()}
    for name, text in pages.items():
        (folder / f"{name}.md").write_text(text, encoding="utf-8", newline="\n")
    return [f"{name}.md: {text.count('| **')} entries" for name, text in pages.items()]


if __name__ == "__main__":
    print("\n".join(write(Path(sys.argv[1]) if len(sys.argv) > 1 else GUIDE / "controls")))
    print(f"no name and no help: {sorted(stats['left out'])}")
