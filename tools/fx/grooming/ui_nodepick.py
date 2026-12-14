"""The panel's node menu and Follow selection toggle (t212; the controller's part is `node_pick.NodePickMixin`).

The menu is filled when it opens, from `controller.node_menu()` (asked through the `node_menu` event): every MONO
Grooming node of the scene by name, its network on the right, the open one ticked; then Follow selection (checked
while on) and Show in Network Editor. A pick fires `pick_node(path)`; the toggle saves the pref `follow_selection`
(view state, per user) and fires `set_follow(on)`. Nothing here writes to a node.
"""
from __future__ import annotations

from PySide6.QtWidgets import QApplication, QMenu

from tools.fx.auto_material.ui import LUCIDE, TEXT_LABEL
from tools.fx.grooming.node_pick import split_path

LUCIDE.setdefault("mouse-pointer-click",
                  '<path d="M14 4.1 12 6"/><path d="m5.1 8-2.9-.8"/><path d="m6 12-1.9 2"/><path d="M7.2 2.2 8 5.1"/>'
                  '<path d="M9.037 9.69a.498.498 0 0 1 .653-.653l11 4.5a.5.5 0 0 1-.074.949l-4.349 1.041a1 1 0 0 0-.74.739'
                  'l-1.04 4.35a.5.5 0 0 1-.95.074z"/>')
LUCIDE.setdefault("locate", '<line x1="2" x2="5" y1="12" y2="12"/><line x1="19" x2="22" y1="12" y2="12"/>'
                            '<line x1="12" x2="12" y1="2" y2="5"/><line x1="12" x2="12" y1="19" y2="22"/>'
                            '<circle cx="12" cy="12" r="7"/>')

PREF_FOLLOW = "follow_selection"
FOLLOW_DEFAULT = True     # t212: the user picked mockup B with Follow selection on ("B, bật sẵn", 2026-12-14)
FOLLOW_TIP = ("Follow selection: selecting another MONO Grooming node in the Network Editor opens it here. Other"
              " nodes change nothing; it waits while you drag, paint, edit points or draw a lock")
SHOW_TIP = "Select this node and frame it in the Network Editor"
NO_NODES = "No MONO Grooming node in the scene"


def _ui():
    from tools.fx.grooming import ui as U
    return U


def follow_pref() -> bool:
    return bool(_ui().load_prefs().get(PREF_FOLLOW, FOLLOW_DEFAULT))


def save_follow(on: bool) -> None:
    U = _ui()
    prefs = U.load_prefs()
    prefs[PREF_FOLLOW] = bool(on)
    U.save_prefs(prefs)


def pointer_held() -> bool:
    """A mouse button is down anywhere in Houdini's Qt windows: a drag (a node, a slider, a box) is going on."""
    app = QApplication.instance()
    try:
        return bool(app is not None and app.mouseButtons().value)
    except AttributeError:   # PySide6 flags without .value
        return bool(app is not None and int(app.mouseButtons()))


def fill_node_menu(ui, menu: QMenu, with_follow: bool = True) -> None:
    """The node menu as it is now (cleared and filled on every open)."""
    menu.clear()
    info = ui._ask("node_menu") or {"nodes": [], "follow": ui.follow_selection(), "can_show": False}
    nodes = info.get("nodes") or []
    if not nodes:
        act = menu.addAction(NO_NODES)
        act.setEnabled(False)
    for row in nodes:
        act = menu.addAction(f"{row['name']}\t{row['network']}")
        act.setCheckable(True)
        act.setChecked(bool(row.get("current")))
        act.setToolTip(row["path"])
        act.triggered.connect(lambda _c=False, p=row["path"]: ui._fire("pick_node", p))
    if nodes:   # Qt sizes the shortcut column under the sheet's font: the network was cut ("/obj/char_Merma")
        from PySide6.QtGui import QFont, QFontMetrics
        font = QFont(menu.font())
        font.setPixelSize(ui.z.px(16))
        fm = QFontMetrics(font)
        wide = max(fm.horizontalAdvance(r["name"]) for r in nodes) + max(fm.horizontalAdvance(r["network"])
                                                                          for r in nodes)
        menu.setMinimumWidth(wide + ui.z.px(260))
    menu.addSeparator()
    if with_follow:
        act = menu.addAction("Follow selection")
        act.setCheckable(True)
        act.setChecked(ui.follow_selection())
        act.setToolTip(FOLLOW_TIP)
        act.triggered.connect(lambda on: ui.set_follow_selection(on))
    from tools.fx.grooming import ui_look as K
    act = menu.addAction(K._crisp_icon("locate", ui.z.px(15), TEXT_LABEL), "Show in Network Editor")
    act.setToolTip(SHOW_TIP)
    act.setEnabled(bool(info.get("can_show")))
    act.triggered.connect(lambda: ui._fire("show_in_network"))


__all__ = ["PREF_FOLLOW", "FOLLOW_DEFAULT", "FOLLOW_TIP", "split_path", "follow_pref", "save_follow", "pointer_held",
           "fill_node_menu"]
