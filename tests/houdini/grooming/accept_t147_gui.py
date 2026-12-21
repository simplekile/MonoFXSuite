"""MONO Grooming v0.3.x t147 (the Goat's menus, layout A): REAL input in GUI Houdini.

Run only on the SECONDARY monitor, holding the shared gui.lock, on its own HOUDINI_USER_PREF_DIR (a folder named
houdini22.0), killing only the process it started:
    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<a COPY of the Goat scene> ACCEPT_OUT=<out dir>
    houdini.exe -foreground accept_t147_gui.py
Checks (real right clicks, clicks on menu items, keys through SendInput; set-up and reading through hou / the
controller; each menu is grabbed from its own widget):
  m1 lock row menu > Duplicate: one drawn copy, one undo step
  m2 Copy settings on a lock, Paste settings on another: the same overrides, one undo step
  m3 Move to group > <group> (a submenu): the lock moves, one undo step
  m4 F2 on a group row, a name typed, Enter: renamed, one undo step
  m5 group menu > Exclude group from hair, then Include group in hair
  m6 group menu > Delete group: its drawn lock deleted, its mesh lock in Deleted locks (last top row), one undo
     step; Ctrl+Z in the panel brings it all back
  m7 a missing lock's Give settings > Keep the name (the menu stays open) > a lock: it takes name and settings
  v1 a right click in the viewport (points tool, Select step) opens the state menu with the View / Hair items on;
     its Isolate, Flip root, Exclude, Hide act on the picked locks (each write one undo step)
  v2 F in the viewport frames the picked locks
  c1 a click on a group row's Skin / Guide cell picks it and leaves the group folded (077's item 1)
  f1 a setting edit paints no frame with the Properties or the tree scrolled elsewhere (077's item 2: flicker)
  d1 a lock drawn into a group is named <group>_NN (077's item 3)
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback

SUITE = os.environ["ACCEPT_SUITE"].replace("\\", "/")
SCENE = os.environ["ACCEPT_SCENE"].replace("\\", "/")
OUT = os.environ["ACCEPT_OUT"].replace("\\", "/")
import faulthandler  # noqa: E402  (a crash in Qt leaves the Python stack here)
_FAULT = open(os.path.join(OUT, "faulthandler.txt"), "w")
faulthandler.enable(file=_FAULT, all_threads=False)
os.makedirs(OUT, exist_ok=True)
sys.stderr = open(OUT + "/stderr.txt", "a", encoding="utf-8", buffering=1)
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import accept_lib as lib  # noqa: E402
import real_input as ri  # noqa: E402

app = QtWidgets.QApplication.instance()
SECOND = next((s for s in app.screens() if s is not app.primaryScreen()), None)
LOGF = open(OUT + "/accept_gui_log.jsonl", "a", encoding="utf-8")
RES: dict = {"suite": SUITE, "scene": SCENE, "houdini": hou.applicationVersionString(), "checks": {}}
S: dict = {}
T0 = time.perf_counter()
ONLY = [s for s in os.environ.get("ACCEPT_STEPS", "").split(",") if s]


def log(what, **kw):
    kw.update(what=what, t=round(time.perf_counter() - T0, 3))
    LOGF.write(json.dumps(kw, default=str) + "\n")
    LOGF.flush()


def save():
    with open(OUT + "/accept_gui.json", "w", encoding="utf-8") as fh:
        json.dump(RES, fh, indent=1, default=str)


def check(name, ok, **facts):
    RES["checks"][name] = dict(ok=bool(ok), **facts)
    log("check", name=name, ok=bool(ok), **facts)
    save()


def pump(n=6):
    for _ in range(n):
        app.processEvents()


def viewer():
    return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)


def gps():
    from apps.houdini import grooming_points_state as m
    return m


def pk():
    from tools.fx.grooming import points_keys as m
    return m


def state():
    return {"current": viewer().currentState(), "tool": pk().STATE.tool, "step": pk().STATE.step}


def over_viewport(dx=0.0, dy=0.0):
    c = viewer().qtScreenGeometry().center()
    return float(c.x()) + dx, float(c.y()) + dy


def g_move(gp, n=6, ms=14):
    p = QtGui.QCursor.pos()
    a = (float(p.x()), float(p.y()))
    for i in range(1, n + 1):
        f = i / float(n)
        ri.move(a[0] + (gp[0] - a[0]) * f, a[1] + (gp[1] - a[1]) * f)
        yield ms


def press(key, settle=900, mods=()):
    yield from g_move(S["vp"])
    yield 150
    ri.tap(key, mods)
    yield settle


def click_at(gp, settle=700):
    yield from g_move(gp)
    yield 120
    ri.button(True)
    yield 60
    ri.button(False)
    yield settle


def node():
    return S["node"]


def c():
    return S["c"]


def data():
    return S["ga"].read_data(node())


def tool_select():
    """Back to a known start: no tool, nothing isolated, Select in the viewer, the node selected."""
    cc = c()
    try:
        cc.tool_off()
    except Exception:
        pass
    try:
        cc.paint_off()
    except Exception:
        pass
    try:
        cc.isolate_off()
    except Exception:
        pass
    v = viewer()
    if v.pwd() != node().parent():
        v.setPwd(node().parent())
    v.setCurrentState("select")
    node().setSelected(True, clear_all_selected=True)
    yield 700


def mesh_locks(n=3):
    d = data()
    return [lk.id for lk in d.locks if not lk.excluded and not getattr(lk, "drawn", False)][:n]


def s0_open():
    mw = hou.qt.mainWindow()
    if SECOND is None:
        raise ri.Abort("no secondary monitor")
    g = SECOND.availableGeometry()
    mw.showNormal()
    mw.setGeometry(g.x() + 8, g.y() + 40, g.width() - 16, g.height() - 48)
    pump()
    RES["window_screen"] = mw.screen().name()
    ga, nd = lib.open_scene(SUITE, SCENE)
    nd.setDisplayFlag(True)
    nd.cook(force=True)
    S.update(ga=ga, node=nd)
    from tools.fx.grooming import controller as ctl
    hou.ui.desktop("MONO_Grooming").setAsCurrent()
    pump(10)
    yield 3000
    panels = ctl.live_panels()
    if not panels:
        raise ri.Abort("no docked panel after the MONO_Grooming desktop")
    ui, cc = panels[-1]
    if cc.node is None or cc.node.path() != nd.path():
        cc.set_node(nd)
    S.update(ui=ui, c=cc, ctl=ctl)
    v = viewer()
    v.setPwd(nd.parent())
    v.setCurrentState("select")
    nd.setSelected(True, clear_all_selected=True)
    pump(10)
    yield 2000
    cg = SECOND.geometry()
    ri.user32.SetCursorPos(int(cg.center().x()), int(cg.center().y()))
    q = QtGui.QCursor.pos()
    ri.OFFSET[:] = [int(cg.center().x()) - q.x(), int(cg.center().y()) - q.y()]
    ri.LAST[0] = ri.cursor()
    S["vp"] = over_viewport()
    mw.setGeometry(g.x() + 8, g.y() + 40, g.width() - 16, g.height() - 48)
    pump(10)
    yield 800
    ri.raise_top(int(mw.winId()))
    yield 400
    r = viewer().qtScreenGeometry()
    RES["viewer_rect"] = [r.left(), r.top(), r.width(), r.height()]
    RES["window_rect"] = [mw.geometry().x(), mw.geometry().y(), mw.geometry().width(), mw.geometry().height()]
    ri.activate(float(r.left() + 30), float(r.bottom() - 30))
    yield 600
    if not ri.foreground_ours():
        raise ri.Abort("Houdini did not come to the front")
    from apps.houdini import grooming_workspace as gw
    S["gw"] = gw
    RES["radial"] = gw.active_radial()
    yield from tool_select()


def _points_on(ids, step=None):
    cc = c()
    cc.select_locks(ids)
    yield 400
    cc.set_tool("points")
    yield 1500
    if step:
        gps().set_step(step)
        yield 800
    S["vp"] = over_viewport()


def _find_item(tree, kind, rid):
    """The tree item of (kind, id), by a plain walk. Never a QTreeWidgetItemIterator: Qt keeps it registered on the
    model, and after the panel rebuilds the tree it points at deleted items, so the panel's next takeChild crashed
    Houdini (r7, r9, r10: show_guides after c1)."""
    from tools.fx.grooming import ui as U
    todo = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while todo:
        item = todo.pop(0)
        row = item.data(U.COL_NAME, U.ROLE_ROW) or {}
        if row.get("id") == rid and (kind is None or row.get("kind") == kind):
            return item
        todo[:0] = [item.child(k) for k in range(item.childCount())]
    return None


def _click_row(kind, rid):
    """A real click on the tree row of (kind, id): selects it and puts the keyboard focus in the tree."""
    from tools.fx.grooming import ui as U
    tree = S["ui"]._tree
    item = _find_item(tree, kind, rid)
    if item is None:
        raise RuntimeError(f"no tree row for {kind} {rid}")
    tree.scrollToItem(item)
    pump()
    r = tree.visualItemRect(item)
    gp = tree.viewport().mapToGlobal(QtCore.QPoint(r.left() + min(120, r.width() // 2), r.center().y()))
    yield from click_at((float(gp.x()), float(gp.y())))


def _tree_key(key="delete"):
    tree = S["ui"]._tree
    tree.window().activateWindow()
    tree.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
    pump()
    r = tree.rect()
    gp = tree.mapToGlobal(QtCore.QPoint(r.center().x(), r.center().y()))
    for ms in g_move((float(gp.x()), float(gp.y()))):
        yield ms
    yield 200
    ri.tap(key)
    yield 1500


def _stroke(cm=3.4):
    import numpy as np
    d = data()
    src = next(lk for lk in d.locks if lk.curve and not lk.excluded)
    cv = np.array(src.curve, float)
    seg = np.linalg.norm(np.diff(cv, axis=0), axis=1) * S["c"].unit_cm
    cum = np.concatenate([[0], np.cumsum(seg)])
    return [tuple(p) for p in cv[cum <= cm]]


def _row_item(kind, rid):
    from tools.fx.grooming import ui as U
    tree = S["ui"]._tree
    item = _find_item(tree, kind, rid)
    if item is None:
        raise RuntimeError(f"no tree row for {kind} {rid}")
    return item, item.data(U.COL_NAME, U.ROLE_ROW) or {}


def _row_point(kind, rid):
    tree = S["ui"]._tree
    item, _row = _row_item(kind, rid)
    tree.scrollToItem(item)
    pump()
    r = tree.visualItemRect(item)
    gp = tree.viewport().mapToGlobal(QtCore.QPoint(r.left() + min(120, r.width() // 2), r.center().y()))
    return float(gp.x()), float(gp.y())


def _popup():
    w = QtWidgets.QApplication.activePopupWidget()
    return w if isinstance(w, QtWidgets.QMenu) else None


def _texts(menu):
    return [a.text() for a in menu.actions() if not a.isSeparator() and a.isVisible()]


def _grab(menu, name):
    try:
        menu.grab().save(f"{OUT}/{name}.png")
    except Exception as e:      # noqa: BLE001
        log("grab_failed", name=name, error=str(e))


def _right_click(gp, settle=900):
    yield from g_move(gp)
    yield 150
    ri.button(True, right=True)
    yield 60
    ri.button(False, right=True)
    yield settle


def _pick(menu, text, settle=1500, sub=False):
    """A real click on the menu's item whose text starts with `text` (hover first for a submenu)."""
    act = next((a for a in menu.actions() if a.text().startswith(text) and a.isVisible()), None)
    if act is None:
        raise RuntimeError(f"no item {text!r} in {_texts(menu)}")
    r = menu.actionGeometry(act)
    gp = menu.mapToGlobal(r.center())
    yield from g_move((float(gp.x()), float(gp.y())))
    yield 500 if sub else 150
    if sub:
        return act.menu()
    ri.button(True)
    yield 60
    ri.button(False)
    yield settle
    return None


def _open_row_menu(kind, rid, name):
    """Right click on the row; returns the menu (kept open) through S["menu"]."""
    S["menu"] = None
    yield from _right_click(_row_point(kind, rid))
    m = _popup()
    S["menu"] = m
    if m is not None:
        S.setdefault("menus", {})[name] = _texts(m)
        _grab(m, name)


def _undo_n():
    return len(hou.undos.undoLabels())


def _said():
    return getattr(S["ui"], "_message_full", None) or getattr(c().view, "_message_full", None)


def p1_duplicate():
    yield from tool_select()
    ids = mesh_locks(1)
    lid = ids[0]
    c().select_locks([lid])
    S["ui"].set_selection(c().selection)
    yield 600
    n0 = len(data().locks)
    u0 = _undo_n()
    yield from _open_row_menu("locks", lid, "menu_lock")
    if S["menu"] is None:
        check("m1_lock_menu_duplicate", False, why="no menu after a right click")
        return
    texts = S["menus"]["menu_lock"]
    yield from _pick(S["menu"], "Duplicate", settle=3000)
    d = data()
    new = [lk for lk in d.locks if lk.id not in {x.id for x in d.locks[:n0]}]
    check("m1_lock_menu_duplicate", len(d.locks) == n0 + 1 and _undo_n() - u0 == 1,
          menu=texts, locks_before=n0, locks_after=len(d.locks), undo_steps=_undo_n() - u0,
          new=[(lk.id, lk.name, lk.source) for lk in new], said=_said(), selection=c().selection)
    S["dup_id"] = new[0].id if new else None


def p2_copy_paste():
    yield from tool_select()
    a, b = mesh_locks(3)[1:3]
    S["ga"].read_data(node())
    # give a its own value first, so the paste moves something
    d = data()
    d.lock(a).overrides["clump"] = 0.61
    S["ga"].write_data(node(), d, "t147 own value")
    c().refresh()
    yield 800
    yield from _open_row_menu("locks", a, "menu_copy")
    if S["menu"] is None:
        check("m2_copy_paste_settings", False, why="no menu")
        return
    yield from _pick(S["menu"], "Copy settings", settle=800)
    copied = _said()
    c().select_locks([b])
    S["ui"].set_selection(c().selection)
    yield 600
    u0 = _undo_n()
    yield from _open_row_menu("locks", b, "menu_paste")
    if S["menu"] is None:
        check("m2_copy_paste_settings", False, why="no menu on b")
        return
    texts = S["menus"]["menu_paste"]
    yield from _pick(S["menu"], "Paste settings", settle=2500)
    got = data().lock(b).overrides
    check("m2_copy_paste_settings", got == data().lock(a).overrides and _undo_n() - u0 == 1,
          paste_item=[t for t in texts if t.startswith("Paste")], copied=copied, b_overrides=got,
          undo_steps=_undo_n() - u0, said=_said())


def p3_move_to_group():
    yield from tool_select()
    lid = mesh_locks(4)[3]
    d = data()
    here = d.lock(lid).group
    other = next(g for g in d.groups if g.id != here and g.id != "_deleted")
    c().select_locks([lid])
    S["ui"].set_selection(c().selection)
    yield 600
    u0 = _undo_n()
    yield from _open_row_menu("locks", lid, "menu_move")
    if S["menu"] is None:
        check("m3_move_to_group", False, why="no menu")
        return
    sub = yield from _pick(S["menu"], "Move to group", sub=True)
    yield 400
    if sub is None or not sub.isVisible():
        check("m3_move_to_group", False, why="the submenu did not open", sub=bool(sub))
        ri.tap("esc")
        yield 300
        ri.tap("esc")
        yield 500
        return
    S["menus"]["menu_move_sub"] = _texts(sub)
    _grab(sub, "menu_move_sub")
    yield from _pick(sub, other.name, settle=2500)
    now = data().lock(lid).group
    check("m3_move_to_group", now == other.id and _undo_n() - u0 == 1, lock=lid, before=here, after=now,
          wanted=other.id, sub=S["menus"]["menu_move_sub"], undo_steps=_undo_n() - u0, said=_said())


def p4_f2_rename():
    yield from tool_select()
    d = data()
    g = next(g for g in d.groups if g.id != "_deleted")
    old = g.name
    yield from _click_row("group", g.id)
    tree = S["ui"]._tree
    tree.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
    pump()
    u0 = _undo_n()
    keys = []

    class Spy(QtCore.QObject):
        def eventFilter(self, obj, ev):      # noqa: N802
            if ev.type() in (QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.ShortcutOverride,
                             QtCore.QEvent.Type.Shortcut) and len(keys) < 40:
                try:
                    k = ev.key() if hasattr(ev, "key") else None
                except Exception:      # noqa: BLE001
                    k = None
                keys.append((str(ev.type()).split(".")[-1], k, type(obj).__name__, obj.objectName()))
            return False
    spy = Spy()
    app.installEventFilter(spy)
    from tools.fx.grooming import ui as U
    cur = tree.currentItem()
    before = {"focus": type(QtWidgets.QApplication.focusWidget()).__name__,
              "current": (cur.data(U.COL_NAME, U.ROLE_ROW) or {}).get("id") if cur else None,
              "editable": bool(cur.flags() & QtCore.Qt.ItemFlag.ItemIsEditable) if cur else None,
              "triggers": int(tree.editTriggers().value) if hasattr(tree.editTriggers(), "value") else str(tree.editTriggers())}
    ri.tap("f2")
    yield 700
    app.removeEventFilter(spy)
    S["f2_diag"] = {"before": before, "keys": keys}
    editing = tree.state() == QtWidgets.QAbstractItemView.State.EditingState
    if editing:
        ri.tap("a", ("ctrl",))
        yield 100
        ri.type_text("renamed1")
        yield 200
        ri.tap("enter")
        yield 2000
    new = data().group(g.id).name
    check("m4_f2_renames_group", editing and new == "renamed1" and _undo_n() - u0 == 1, group=g.id, old=old, new=new,
          editor_opened=editing, undo_steps=_undo_n() - u0, said=_said(), diag=S.get("f2_diag"))
    S["renamed_group"] = (g.id, old)
    # back
    c().rename_group(g.id, old)
    yield 800


def p5_exclude_group():
    yield from tool_select()
    d = data()
    g = next(g for g in d.groups if g.id != "_deleted" and any(lk.group == g.id for lk in d.locks))
    ids = [lk.id for lk in d.locks if lk.group == g.id]
    c().select("group", (g.id,))
    S["ui"].set_selection(c().selection)
    yield 600
    u0 = _undo_n()
    yield from _open_row_menu("group", g.id, "menu_group")
    if S["menu"] is None:
        check("m5_exclude_group", False, why="no menu")
        return
    yield from _pick(S["menu"], "Exclude group", settle=3000)
    out = all(data().lock(i).excluded for i in ids)
    steps = _undo_n() - u0
    yield from _open_row_menu("group", g.id, "menu_group_excluded")
    item = [t for t in (S["menus"].get("menu_group_excluded") or []) if "group" in t and "hair" in t]
    if S["menu"] is not None:
        yield from _pick(S["menu"], "Include group", settle=3000)
    back = not any(data().lock(i).excluded for i in ids)
    check("m5_exclude_group", out and back and steps == 1, group=g.id, locks=len(ids), excluded=out,
          undo_steps=steps, then_item=item, included_again=back, said=_said())


def p6_delete_group():
    yield from tool_select()
    ga = S["ga"]
    res = ga.draw_lock(node(), _stroke(3.4))
    drawn = res["id"]
    mesh = mesh_locks(6)[5]
    c().refresh()
    gid = c().new_group_for([drawn, mesh])
    yield 1500
    name = data().group(gid).name
    c().select("group", (gid,))
    S["ui"].set_selection(c().selection)
    yield 600
    u0 = _undo_n()
    yield from _open_row_menu("group", gid, "menu_group_delete")
    if S["menu"] is None:
        check("m6_delete_group", False, why="no menu")
        return
    yield from _pick(S["menu"], "Delete group", settle=3500)
    d = data()
    steps = _undo_n() - u0
    gone = d.group(gid) is None and d.lock(drawn) is None
    lk = d.lock(mesh)
    to_deleted = lk is not None and lk.group == "_deleted" and lk.excluded
    from tools.fx.grooming import ui as U
    tops = [S["ui"]._tree.topLevelItem(i).data(U.COL_NAME, U.ROLE_ROW) or {}
            for i in range(S["ui"]._tree.topLevelItemCount())]
    last = [(r.get("kind"), r.get("id"), r.get("name")) for r in tops][-2:]
    said = _said()
    yield from _open_row_menu("group", "_deleted", "menu_deleted")
    deleted_menu = S["menus"].get("menu_deleted")
    if S["menu"] is not None:
        ri.tap("esc")
        yield 600
    # Ctrl+Z in the panel brings it all back
    tree = S["ui"]._tree
    tree.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
    pump()
    ri.tap("z", ("ctrl",))
    yield 3000
    d2 = data()
    back = d2.group(gid) is not None and d2.lock(drawn) is not None and d2.lock(mesh).group == gid
    check("m6_delete_group", gone and to_deleted and steps == 1 and back and last[-1][1] == "_deleted",
          group=name, drawn=drawn, mesh=mesh, undo_steps=steps, group_gone=gone, mesh_to_deleted=to_deleted,
          last_top_rows=last, deleted_menu=deleted_menu, said=said, ctrl_z_back=back)
    # clean: drop the group again without the menu
    c().delete_group(gid)
    yield 1500


def p7_give_keep_name():
    yield from tool_select()
    from tools.fx.grooming import model
    from tools.fx.grooming.controller import SEL_ORPHAN
    d = data()
    tgt = mesh_locks(8)[7]
    tname = d.lock(tgt).name
    d.id_high += 1
    oid = d.id_high
    d.orphans.append(model.Orphan(id=oid, name="gone_keep", group=d.lock(tgt).group,
                                  overrides={"clump": 0.33}))
    S["ga"].write_data(node(), d, "t147 a missing lock")
    c().refresh()
    yield 800
    c().select(SEL_ORPHAN, (oid,))
    S["ui"].set_selection(c().selection)
    yield 600
    yield from _open_row_menu("orphan", oid, "menu_orphan")
    if S["menu"] is None:
        check("m7_give_keep_name", False, why="no menu")
        return
    sub = yield from _pick(S["menu"], "Give settings", sub=True)
    yield 400
    if sub is None or not sub.isVisible():
        check("m7_give_keep_name", False, why="no submenu")
        ri.tap("esc")
        yield 300
        ri.tap("esc")
        yield 500
        return
    S["menus"]["menu_give"] = _texts(sub)
    keep = next(a for a in sub.actions() if a.text().startswith("Keep the name"))
    was = keep.isChecked()
    if not was:
        yield from _pick(sub, "Keep the name", settle=600)
    stays = sub.isVisible()
    now = keep.isChecked()
    _grab(sub, "menu_give")
    tgt_text = next((a.text() for a in sub.actions() if a.text().startswith(tname)), None)
    if tgt_text is None:
        others = next((a for a in sub.actions() if a.text().startswith("Other locks")), None)
        if others is not None:
            sub2 = yield from _pick(sub, "Other locks", sub=True)
            yield 400
            yield from _pick(sub2, tname, settle=3000)
    else:
        yield from _pick(sub, tname, settle=3000)
    d2 = data()
    lk = d2.lock(tgt)
    ok = lk is not None and lk.name == "gone_keep" and all(o.id != oid for o in d2.orphans) \
        and lk.overrides.get("clump") == 0.33
    check("m7_give_keep_name", ok and stays and now, target=tgt, target_name_before=tname,
          target_name_after=lk.name if lk else None, mesh_name=getattr(lk, "mesh_name", None), keep_was=was,
          keep_now=now, menu_stayed_open=stays, give=S["menus"]["menu_give"], said=_said())


def v1_viewport_menu():
    yield from tool_select()
    ids = mesh_locks(2)
    yield from _points_on(ids, "select")
    st = gps().LIVE.get("state")
    seen = {}
    if st is not None:
        orig = st._menu_lock_states

        def spy(states):
            orig(states)
            for k in ("view_isolate", "view_hide", "view_frame", "hair_flip", "hair_exclude", "hair_reset_shape"):
                try:
                    seen[k] = {"label": states[k].get("label"), "enable": states[k].get("enable")}
                except Exception:      # noqa: BLE001
                    pass
        st._menu_lock_states = spy
    n0 = gps().STATS.get("menu_open", 0)
    yield from _right_click(S["vp"], settle=1200)
    opened = gps().STATS.get("menu_open", 0) - n0
    ri.tap("esc")
    yield 800
    tool_after_esc = state()
    ga = S["ga"]
    res = {}
    if st is not None:
        st.onMenuAction({"menu_item": "view_isolate"})
        yield 1200
        res["isolate"] = sorted(ga.isolate_ids(node()) or [])
        st.onMenuAction({"menu_item": "view_isolate"})
        yield 1200
        res["isolate_again"] = ga.isolate_ids(node())
        u0 = _undo_n()
        st.onMenuAction({"menu_item": "hair_flip"})
        yield 2500
        res["flip"] = [data().lock(i).root_flip for i in ids]
        st.onMenuAction({"menu_item": "hair_flip"})
        yield 2500
        res["flip_back"] = [data().lock(i).root_flip for i in ids]
        st.onMenuAction({"menu_item": "hair_exclude"})
        yield 2500
        res["excluded"] = [data().lock(i).excluded for i in ids]
        st.onMenuAction({"menu_item": "hair_exclude"})
        yield 2500
        res["included"] = [data().lock(i).excluded for i in ids]
        res["undo_steps_4"] = _undo_n() - u0
        st.onMenuAction({"menu_item": "view_hide"})
        yield 2000
        res["hidden"] = [data().lock(i).visible for i in ids]
        ops = gps().STATS.get("ops", [])[-8:]
        res["ops"] = [(o.get("kind"), str(o.get("result"))[:80]) for o in ops]
    ok = (opened >= 1 and seen.get("view_isolate", {}).get("enable") is True and res.get("isolate") == sorted(ids)
          and not res.get("isolate_again") and res.get("flip") == [True, True] and res.get("flip_back") == [False, False]
          and res.get("excluded") == [True, True] and res.get("included") == [False, False]
          and res.get("undo_steps_4") == 4 and res.get("hidden") == [False, False])
    check("v1_viewport_menu_acts_on_picks", ok, menus_opened=opened, labels=seen, esc_after=tool_after_esc, **res)
    for i in ids:
        dd = data()
        dd.lock(i).visible = True
        S["ga"].write_data(node(), dd, "t147 show again")
    c().refresh()
    yield from tool_select()


def v2_f_frames():
    yield from tool_select()
    ids = mesh_locks(2)
    yield from _points_on(ids, "select")
    calls = []
    ga = S["ga"]
    orig = ga.frame_locks

    def spy(nd, lids=None, *a, **k):
        calls.append(sorted(lids or []))
        return orig(nd, lids, *a, **k)
    ga.frame_locks = spy
    cam0 = viewer().curViewport().viewTransform()
    yield from press("f", settle=1500)
    cam1 = viewer().curViewport().viewTransform()
    ga.frame_locks = orig
    check("v2_f_frames_picked_locks", bool(calls) and calls[-1] == sorted(ids), frame_calls=calls,
          view_moved=cam0 != cam1, keys=gps().STATS.get("keys", [])[-3:])
    yield from tool_select()


def c1_group_cell_keeps_fold():
    """077 item 1: a click on a group row's Skin / Guide cell picks the cell and leaves the group's fold alone."""
    yield from tool_select()
    from tools.fx.grooming import ui as U
    from tools.fx.grooming import ui_stack as STK
    d = data()
    g = next(g for g in d.groups if g.id != "_deleted" and any(lk.group == g.id for lk in d.locks))
    tree = S["ui"]._tree
    item, row = _row_item("group", g.id)
    item.setExpanded(False)
    pump()
    res = {}
    for cell in ("skin", "guide"):
        item, row = _row_item("group", g.id)
        tree.scrollToItem(item)
        pump()
        rect = tree.visualItemRect(item)
        name = tree.visualRect(tree.indexFromItem(item, U.COL_NAME))
        r = STK.cell_rects(tree.z, QtCore.QRect(name.left(), rect.top(), name.width(), rect.height()), row)[cell]
        gp = tree.viewport().mapToGlobal(r.center())
        yield from click_at((float(gp.x()), float(gp.y())), settle=1500)
        item, _row = _row_item("group", g.id)
        res[cell] = {"expanded": item.isExpanded(), "cell_row": c().cell_row,
                     "cell": c()._cell_map().get(c().cell_row)}
    check("c1_group_cell_keeps_fold", all(not v["expanded"] for v in res.values())
          and res["guide"]["cell"] == "guide" and res["skin"]["cell"] == "skin", group=g.id, **res)


def f1_edit_paints_no_jump():
    """077 item 2: a setting edit repaints the panel in place: no frame painted with the Properties or the tree
    scrolled elsewhere, no frame of empty Properties."""
    yield from tool_select()
    mw = hou.qt.mainWindow()
    geo = mw.geometry()
    mw.setGeometry(geo.x(), geo.y(), geo.width(), 620)   # short: the Properties and the tree both scroll
    pump(5)
    lid = mesh_locks(2)[1]
    c().select_locks([lid])
    S["ui"].set_selection(c().selection)
    c().set_value("clump", 0.33)   # the first edit marks the lock edited (a badge on its row): that one rebuilds
    yield 1500
    ui = S["ui"]
    widget, items = ui._setting_rows.get("clump"), dict(ui._rows)
    sb, tb = ui._scroll.verticalScrollBar(), ui._tree.verticalScrollBar()
    sb.setValue(sb.maximum())
    tb.setValue(tb.maximum())
    pump()
    yield 600
    pv, tv = ui._scroll.viewport(), ui._tree.viewport()

    def place(w):
        return [w.mapTo(ui, QtCore.QPoint(0, 0)).y(), w.height()]
    before = {"props": sb.value(), "props_max": sb.maximum(), "tree": tb.value(), "props_geo": place(pv),
              "tree_geo": place(tv)}
    frames = []
    T = time.perf_counter()

    class Spy(QtCore.QObject):
        def eventFilter(self, obj, ev):      # noqa: N802
            if ev.type() == QtCore.QEvent.Type.Paint and len(frames) < 400:
                if obj is ui._scroll.viewport():
                    lay = ui._props_lay
                    ws = [lay.itemAt(i).widget() for i in range(lay.count())]
                    ws = [w for w in ws if w is not None]
                    frames.append(("props", round(time.perf_counter() - T, 3), sb.value(), len(ws), place(pv),
                                   ui._busy.isVisible(), sum(not w.isVisible() for w in ws)))
                elif obj is ui._tree.viewport():
                    frames.append(("tree", round(time.perf_counter() - T, 3), tb.value(),
                                   ui._tree.topLevelItemCount(), place(tv), ui._busy.isVisible()))
            return False
    spy = Spy()
    app.installEventFilter(spy)
    d = data()
    val = 0.37 if d.lock(lid).overrides.get("clump") != 0.37 else 0.41
    t0 = time.perf_counter()
    c().set_value("clump", val)
    took = round(time.perf_counter() - t0, 3)
    yield 2500
    app.removeEventFilter(spy)
    after = {"props": sb.value(), "tree": tb.value()}
    mw.setGeometry(geo)
    pump(5)
    jumps = [f for f in frames if (f[0] == "props" and f[2] != before["props"])
             or (f[0] == "tree" and f[2] != before["tree"]) or (f[0] == "props" and f[3] == 0)
             or f[4] != before[f[0] + "_geo"] or (f[0] == "props" and f[6])]
    in_place = ui._setting_rows.get("clump") is widget and all(ui._rows.get(k) is it for k, it in items.items())
    check("f1_edit_paints_no_jump", data().lock(lid).overrides.get("clump") == val and not jumps and in_place
          and before["props_max"] > 0 and before["props"] > 0 and before["tree"] > 0
          and after == {"props": before["props"], "tree": before["tree"]}, lock=lid, before=before, after=after,
          paints=len(frames), jumps=jumps[:20], first=frames[:12], set_value_s=took, in_place=in_place)


def f2_slider_drag_keeps_its_widget():
    """077 item 2 with the real mouse: drag a setting's slider and let go. The value is written (one undo step) and
    the row is set in place: the slider under the mouse is the same widget after the release."""
    yield from tool_select()
    lid = mesh_locks(2)[1]
    c().select_locks([lid])
    S["ui"].set_selection(c().selection)
    c().set_value("clump", 0.33)
    yield 1500
    ui = S["ui"]
    row = ui._setting_rows["clump"]
    ui._scroll.ensureWidgetVisible(row)
    pump()
    yield 400
    sl = row.slider
    opt = QtWidgets.QStyleOptionSlider()
    sl.initStyleOption(opt)
    handle = sl.style().subControlRect(QtWidgets.QStyle.ComplexControl.CC_Slider, opt,
                                       QtWidgets.QStyle.SubControl.SC_SliderHandle, sl)
    a = sl.mapToGlobal(handle.center())
    b = QtCore.QPoint(a.x() + max(30, sl.width() // 5), a.y())
    before = data().lock(lid).overrides.get("clump")
    undo0 = len(hou.undos.undoLabels()) if hasattr(hou.undos, "undoLabels") else None
    yield from g_move((float(a.x()), float(a.y())))
    yield 150
    ri.button(True)
    yield 80
    for ms in g_move((float(b.x()), float(b.y())), n=10, ms=30):
        yield ms
    yield 300
    ri.button(False)
    yield 2500
    after = data().lock(lid).overrides.get("clump")
    same = ui._setting_rows.get("clump") is row
    shown = ui._setting_rows["clump"].field.text() if "clump" in ui._setting_rows else None
    check("f2_slider_drag_keeps_its_widget", after is not None and abs(after - (before or 0)) > 1e-3 and same
          and abs(ui._setting_rows["clump"]._value - after) < 1e-3, lock=lid, before=before, after=after,
          same_widget=same, shown=shown, miss=getattr(ui, "_in_place_miss", None), undo_labels_before=undo0)


def d1_drawn_named_after_group():
    """077 item 3: a lock drawn into a group is named after it, the next free <group>_NN."""
    yield from tool_select()
    d = data()
    g = next(g for g in d.groups if g.id != "_deleted" and any(lk.group == g.id for lk in d.locks))
    res = S["ga"].draw_lock(node(), _stroke(3.4), group=g.id)
    c().refresh()
    yield 800
    lk = data().lock(res["id"])
    import re
    names = {x.name for x in data().locks if x.id != lk.id}
    from tools.fx.grooming import logic
    stem = logic.drawn_lock_prefix(g.id, g.name)
    ok = bool(re.fullmatch(re.escape(stem) + r"_\d{2,}", lk.name or "")) and lk.name not in names
    check("d1_drawn_named_after_group", ok and lk.group == g.id, group=g.name, lock=lk.name, said=res.get("message"))
    S["ga"].delete_drawn_locks(node(), [lk.id])
    c().refresh()
    yield 600


EXPECTED = 13
STEPS = [s0_open, p1_duplicate, p2_copy_paste, p3_move_to_group, p4_f2_rename, p5_exclude_group, p6_delete_group,
         p7_give_keep_name, v1_viewport_menu, v2_f_frames, c1_group_cell_keeps_fold, f1_edit_paints_no_jump,
         f2_slider_drag_keeps_its_widget,
         d1_drawn_named_after_group]
if ONLY:
    STEPS = [STEPS[0]] + [s for s in STEPS[1:] if s.__name__.split("_")[0] in ONLY]


def run():
    it = iter(STEPS)

    def done():
        ri.release_all()
        RES["done"] = True
        RES["passed"] = (bool(RES["checks"]) and all(x["ok"] for x in RES["checks"].values())
                         and not RES.get("abort") and not RES.get("errors")
                         and (len(RES["checks"]) == EXPECTED or bool(ONLY)))
        RES["stats"] = {k: v for k, v in gps().STATS.items() if k in ("tool_switch", "enters", "exits")}
        save()
        log("DONE", passed=RES["passed"])

    def nxt():
        if S.get("abort"):
            return done()
        try:
            fn = next(it)
        except StopIteration:
            return done()
        log("step", name=fn.__name__)
        gen = fn()

        def resume():
            try:
                ms = next(gen)
            except StopIteration:
                return QtCore.QTimer.singleShot(300, nxt)
            except ri.Abort as e:
                RES["abort"] = f"{fn.__name__}: {e}"
                S["abort"] = True
                save()
                return QtCore.QTimer.singleShot(100, nxt)
            except Exception:
                ri.release_all()
                RES.setdefault("errors", []).append({"step": fn.__name__, "tb": traceback.format_exc()[-2500:]})
                save()
                if fn.__name__ == "s0_open":
                    S["abort"] = True
                return QtCore.QTimer.singleShot(300, nxt)
            QtCore.QTimer.singleShot(int(ms or 0), resume)
        resume()

    tries = [0]

    def wait_ui():
        tries[0] += 1
        if (hou.qt.mainWindow() is not None and viewer() is not None) or tries[0] > 120:
            QtCore.QTimer.singleShot(1500, nxt)
        else:
            QtCore.QTimer.singleShot(500, wait_ui)
    QtCore.QTimer.singleShot(500, wait_ui)


run()
