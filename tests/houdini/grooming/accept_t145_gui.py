"""MONO Grooming v0.3 patch t145 (Goat findings 6-20): REAL input in GUI Houdini.

Run only with the user's OK for GUI checks, on the SECONDARY monitor, holding the shared gui.lock, on its own
HOUDINI_USER_PREF_DIR (a folder named houdini22.0), killing only the process it started:
    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<a COPY of the Goat scene> ACCEPT_OUT=<out dir>
    houdini.exe -foreground accept_t145_gui.py
Checks (real keys and clicks through SendInput; set-up and reading through hou / the controller):
  g1 L in Edit points' Select step starts Draw lock (it ended the tool); L again ends Draw lock
  g2 the same from the Edit step (Enter first)
  g3 radial (C) > Edit points starts Edit points on the selected locks
  g4 radial (C) > Isolate selected locks isolates them
  g5 Ctrl+A in the Select step picks no excluded lock
  g6 Del in the panel tree deletes the selected drawn lock, then a density layer
  g7 Del in the panel tree deletes two selected missing locks in one undo step, with a result line
  g8 Paint (B) then Esc: Display > Scalp drawn again, the viewer's network and the display as before
  g9 a short drawn lock selected (focus) still outputs its strands (finding 13)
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


def s1_l_in_select_step():
    yield from tool_select()
    ids = mesh_locks(2)
    yield from _points_on(ids, "select")
    before = state()
    yield from press("l", settle=1500)
    after = state()
    yield from press("l", settle=1500)
    again = state()
    check("g1_l_in_select_step_draws", before["tool"] == "points" and before["step"] == "select" and after["tool"] == "draw"
          and "grooming" in str(after["current"]) and again["tool"] != "draw",
          before=before, after_l=after, after_l_again=again, switches=gps().STATS.get("tool_switch"),
          said=c().view._message_full if hasattr(c().view, "_message_full") else None)


def s2_l_in_edit_step():
    yield from tool_select()
    ids = mesh_locks(1)
    yield from _points_on(ids)
    yield from press("enter", settle=1500)
    before = state()
    yield from press("l", settle=1500)
    after = state()
    check("g2_l_in_edit_step_draws", before["step"] == "edit" and after["tool"] == "draw"
          and "grooming" in str(after["current"]), before=before, after_l=after,
          switches=gps().STATS.get("tool_switch"))
    yield from tool_select()


def _radial(direction, settle=1800):
    """C over the viewport, then a click toward `direction` (Houdini's radial picks by angle)."""
    gw = S["gw"]
    calls = S.setdefault("radial_calls", [])
    if not S.get("radial_spy"):
        orig = gw.radial

        def spy(entry):
            calls.append(entry)
            return orig(entry)
        gw.radial = spy
        S["radial_spy"] = True
    n0 = len(calls)
    yield from press("c", settle=700)
    k = 130.0 * max(1.0, float(os.environ.get("HOUDINI_UISCALE", "100")) / 100.0)
    d = {"top_left": (-0.7, -0.7), "bottom_left": (-0.7, 0.7), "right": (1.0, 0.0)}[direction]
    tgt = (S["vp"][0] + d[0] * k, S["vp"][1] + d[1] * k)
    for ms in g_move(tgt, n=10, ms=20):
        yield ms
    yield 250
    ri.button(True)
    yield 60
    ri.button(False)
    yield settle
    return calls[n0:]


def s3_radial_points():
    yield from tool_select()
    ids = mesh_locks(2)
    c().select_locks(ids)
    yield 600
    got = yield from _radial("top_left")
    after = state()
    check("g3_radial_edit_points", after["tool"] == "points" and "grooming" in str(after["current"]),
          radial_calls=got, after=after, radial=S["gw"].active_radial(),
          errors=S["gw"]._kept().get("errors", [])[-2:], picks=sorted(gps().current_picks().locks))


def s4_radial_isolate():
    yield from tool_select()
    ids = mesh_locks(2)
    c().select_locks(ids)
    yield 600
    got = yield from _radial("bottom_left")
    iso = c().isolated
    check("g4_radial_isolate", iso is not None and sorted(iso) == sorted(ids), radial_calls=got, isolated=iso,
          ids=ids, node_isolate=S["ga"].isolate_ids(node()), errors=S["gw"]._kept().get("errors", [])[-2:])
    yield from tool_select()


def s5_ctrl_a_skips_excluded():
    yield from tool_select()
    d = data()
    ex = [lk.id for lk in d.locks if not getattr(lk, "drawn", False)][:2]
    S["ga"].set_excluded(node(), ex, True)
    c().refresh()
    yield 500
    ids = mesh_locks(1)
    yield from _points_on(ids, "select")
    step = state()["step"]
    yield from press("a", mods=("ctrl",), settle=1500)
    picks = sorted(gps().current_picks().locks)
    check("g5_ctrl_a_skips_excluded", step == "select" and len(picks) > 1 and not set(picks) & set(ex), step=step,
          excluded=ex,
          picked=len(picks), excluded_picked=sorted(set(picks) & set(ex)))
    yield from tool_select()
    S["ga"].set_excluded(node(), ex, False)
    c().refresh()


def _click_row(kind, rid):
    """A real click on the tree row of (kind, id): selects it and puts the keyboard focus in the tree."""
    from tools.fx.grooming import ui as U
    tree = S["ui"]._tree
    it = QtWidgets.QTreeWidgetItemIterator(tree)
    item = None
    while it.value() is not None:
        row = it.value().data(U.COL_NAME, U.ROLE_ROW) or {}
        if row.get("id") == rid and (kind is None or row.get("kind") == kind):
            item = it.value()
            break
        it += 1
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


def s6_del_in_tree():
    yield from tool_select()
    res = S["ga"].draw_lock(node(), _stroke(3.4))
    lid = res["id"]
    c().refresh()
    yield 600
    yield from _click_row(None, lid)
    props = {k: (S["ui"]._props or {}).get(k) for k in ("kind", "drawn_ids", "title")}
    focus = type(QtWidgets.QApplication.focusWidget()).__name__
    yield from _tree_key()
    gone = data().lock(lid) is None
    S["deleted_by"] = "real click on the row, then Del"
    said_lock = getattr(S["ui"], "_message_full", None)
    focus_after = type(QtWidgets.QApplication.focusWidget()).__name__
    lay = c().add_density_layer()
    yield 600
    yield from _click_row("layer", lay)
    yield from _tree_key()
    layer_gone = data().mask(lay) is None
    check("g6_del_in_tree", gone and layer_gone, drawn=lid, lock_gone=gone, props=props, focus=focus,
          focus_after=focus_after, said_lock=said_lock, layer=lay, layer_gone=layer_gone,
          said=getattr(S["ui"], "_message_full", None))


def s7_del_missing():
    yield from tool_select()
    ga = S["ga"]
    d = data()
    from tools.fx.grooming import model
    made = []
    for k in range(3):
        d.id_high += 1
        d.orphans.append(model.Orphan(id=d.id_high, name=f"gone_{k + 1:02d}", group="main"))
        made.append(d.id_high)
    ga.write_data(node(), d, "t145 missing locks")
    c().refresh()
    from tools.fx.grooming.controller import SEL_ORPHAN
    c().select(SEL_ORPHAN, tuple(made[:2]))
    S["ui"].set_selection(c().selection)
    yield 600
    undo0 = len(hou.undos.undoLabels())
    yield from _tree_key()
    left = sorted(o.id for o in data().orphans)
    said = getattr(S["ui"], "_message_full", "") or ""
    steps = len(hou.undos.undoLabels()) - undo0
    check("g7_del_missing_locks", left == [made[2]] and steps == 1 and "2 missing" in said,
          made=made, left=left, undo_steps=steps, said=said)


def s8_paint_esc():
    yield from tool_select()
    cc = c()
    cc.set_overlay("scalp", True)
    yield 500
    d = data()
    dens = [m for m in d.masks if m.kind in ("density", "influence")]
    if not dens:
        did = cc.add_density_layer()
        dens = [data().mask(did)]
    cc.select_layer(dens[0].id)
    made = cc.add_mask_layer("paint")
    cc.select_layer(made)
    S["ui"].set_selection(cc.selection)
    yield 600
    ga = S["ga"]
    before = {"pwd": viewer().pwd().path(), "display": cc.display_mode,
              "overlays": len(ga._OVERLAYS.get(node().path(), []))}
    r = viewer().qtScreenGeometry()
    ri.activate(float(r.left() + 30), float(r.bottom() - 30))
    yield 600
    S["vp"] = over_viewport()
    yield from press("b", settle=2000)
    on = cc.paint_layer_id
    during = {"state": viewer().currentState(), "overlays": len(ga._OVERLAYS.get(node().path(), []))}
    yield from press("esc", settle=2000)
    after = {"pwd": viewer().pwd().path(), "display": cc.display_mode,
             "overlays": len(ga._OVERLAYS.get(node().path(), [])),
             "shown": [bool(dd.isVisible()) if hasattr(dd, "isVisible") else None
                       for dd in ga._OVERLAYS.get(node().path(), [])]}
    check("g8_paint_esc_restores", on == made and cc.paint_layer_id is None and after["pwd"] == before["pwd"]
          and after["display"] == before["display"] and after["overlays"] >= 1, layer=made, paint_on=on,
          before=before, during=during, after=after)
    cc.set_overlay("scalp", False)


def s9_short_drawn_focus():
    yield from tool_select()
    res = S["ga"].draw_lock(node(), _stroke(3.4))
    lid = res["id"]
    c().refresh()
    c().select_locks([lid])
    S["ui"].set_selection(c().selection)
    yield 1500
    node().cook()
    g = node().geometry()
    own = 0
    packed = 0
    for p in g.prims():
        if p.type() == hou.primType.PackedGeometry:
            e = p.getEmbeddedGeometry()
            if e is not None and g.findPrimAttrib("lock_id") is not None and p.attribValue("lock_id") == lid:
                packed += len(e.prims())
            elif e is not None and e.findPrimAttrib("lock_id") is not None:
                packed += sum(1 for q in e.prims() if q.attribValue("lock_id") == lid)
        elif g.findPrimAttrib("lock_id") is not None and p.attribValue("lock_id") == lid:
            own += 1
    check("g9_short_drawn_lock_draws_when_selected", own + packed > 0, lock=lid, strands_unpacked=own,
          in_packed=packed, focus=S["ga"].focus_ids(node()) if hasattr(S["ga"], "focus_ids") else None)


EXPECTED = 9
STEPS = [s0_open, s1_l_in_select_step, s2_l_in_edit_step, s3_radial_points, s4_radial_isolate,
         s5_ctrl_a_skips_excluded, s6_del_in_tree, s7_del_missing, s8_paint_esc, s9_short_drawn_focus]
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
