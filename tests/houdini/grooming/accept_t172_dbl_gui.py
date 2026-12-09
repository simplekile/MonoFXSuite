"""t172 in GUI Houdini with REAL input: a double-click on a lock keeps Edit points on, and the drag preview carries
no strands of an older shape of the lock.

Run only with the user's OK for GUI checks, on the SECONDARY monitor, holding the shared gui.lock, on its own
HOUDINI_USER_PREF_DIR, killing only the process it started (as t170's run.sh):
    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<a COPY of helen_live_check_r2.hiplc> ACCEPT_OUT=<out dir>
    houdini.exe -foreground accept_t172_dbl_gui.py
The scene is used as saved (no `fresh`): hair_bang_01 must be in it. It writes <out>/accept_gui.json ({checks},
passed), <out>/accept_gui_log.jsonl ending with DONE, and the state's own mouse trace (`STATS["mouse_trace"]`: each
press / double-click with whether the node was selected) in every check, so a failure says who deselected the node.

Checks (the user's report, 2026-12-10: "select the node, Enter in the viewport, double-click a lock: the tool ends";
the record had five ends "the node is no longer selected"):
  d1 Enter over the viewport with the node selected, a real double-click on hair_bang_01: Edit points on, step Edit,
     hair_bang_01 picked, the node still selected; then a real click on its hair: still on.
  d2 Esc back to Select, double-click again; then a double-click in Edit on that same lock (it changed nothing and was
     left to Houdini before): still on, node selected.
  d3 the node deselected while the tool is on (as Ctrl+Z past a selection does), then a real double-click: still on,
     the node selected again (`STATS["reselected"]` up).
  d4 the node shown as Mesh, hair_bang_01 bent 8 cm there (no hair cooks in that view, so its cached strands are of
     the shape before), Edit, a real drag of its middle handle: while the button is held the preview binds no strand
     of the older shape (0 strands) and its outline follows; released, one move written.
  d5 another node selected while the tool is on: a real click ends it ("another node is selected"), as before.
  d6 (t172d, run after d3) in Edit, a real double-click on empty space: back to Select with the lock still picked, as
     Esc, the tool on and the node selected.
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
for _m in [k for k in list(sys.modules) if k in ("tools", "apps") or k.startswith(("tools.", "apps."))]:
    del sys.modules[_m]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402
import numpy as np  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import accept_lib as lib  # noqa: E402
import real_input as ri  # noqa: E402

LOCK = "hair_bang_01"
app = QtWidgets.QApplication.instance()
SECOND = next((s for s in app.screens() if s is not app.primaryScreen()), None)
LOGF = open(OUT + "/accept_gui_log.jsonl", "a", encoding="utf-8")
RES: dict = {"suite": SUITE, "scene": SCENE, "houdini": hou.applicationVersionString(), "checks": {}}
S: dict = {}
T0 = time.perf_counter()


def log(what, **kw):
    kw.update(what=what, t=round(time.perf_counter() - T0, 3))
    LOGF.write(json.dumps(kw, default=str) + "\n")
    LOGF.flush()


def save():
    with open(OUT + "/accept_gui.json", "w", encoding="utf-8") as fh:
        json.dump(RES, fh, indent=1, default=str)


def check(name, ok, **facts):
    facts["trace"] = S["gps"].STATS.get("mouse_trace", [])[-8:]
    facts["ended"] = S["gps"].STATS.get("ended", [])[-3:]
    facts["errors"] = S["gps"].STATS.get("errors", [])[-2:]
    RES["checks"][name] = dict(ok=bool(ok), **facts)
    log("check", name=name, ok=bool(ok))
    save()


def pump(n=6):
    for _ in range(n):
        app.processEvents()


def viewer():
    return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)


def gl_widget():
    c = viewer().qtScreenGeometry().center()
    mw = hou.qt.mainWindow()
    w = app.widgetAt(c)
    return w if w is not None and w.window() is mw else mw.childAt(mw.mapFromGlobal(c))


def now_state():
    pk, node = S["pk"], S["node"]
    return {"current": viewer().currentState(), "tool": pk.STATE.tool, "step": pk.STATE.step,
            "picks": list(S["ga"].picks(node).locks), "selected": node.isSelected(),
            "others": [n.path() for n in hou.selectedNodes() if n != node]}


def on(s):
    return s["tool"] == "points" and s["current"] == S["gps"].STATE


def st():
    return S["gps"].LIVE.get("state")


def spines():
    return S["ga"]._spine_rows(S["ga"]._cooked(S["node"], "SPINES"))


def set_view(normal, bbox):
    n = hou.Vector3(*(float(x) for x in normal)).normalized()
    ry = float(np.degrees(np.arctan2(n[0], n[2])))
    rx = -float(np.degrees(np.arcsin(max(-1.0, min(1.0, n[1])))))
    vp = viewer().curViewport()
    vp.changeType(hou.geometryViewportType.Perspective)
    vp.defaultCamera().setRotation(hou.hmath.buildRotate(rx, ry, 0).extractRotationMatrix3())
    vp.frameBoundingBox(bbox)


def look_at(lid, pad=0.02):
    sp = spines()[lid]
    P = sp["P"]
    box = hou.BoundingBox(*(P.min(0) - pad), *(P.max(0) + pad))
    mid = len(P) // 2
    m = np.cross(sp["tangent"][mid], sp["axis"][mid])
    m = m / max(np.linalg.norm(m), 1e-12)
    set_view(m, box)
    viewer().curViewport().draw()
    pump()


def vp_to_global(x, y):
    w = S["gl"]
    dpr = w.devicePixelRatioF()
    g = w.mapToGlobal(QtCore.QPoint(int(round(x / dpr)), int(round(w.height() - y / dpr))))
    return (float(g.x()), float(g.y()))


def to_global(p_node):
    vp = viewer().curViewport()
    s = vp.mapToScreen(hou.Vector3(*map(float, p_node)) * S["node"].parent().worldTransform())
    return vp_to_global(s[0], s[1])


def mid_hair(lid, share=0.55):
    """A screen place where the lock is drawn and in front (the state's own pick), else its spine point."""
    sp = spines()[lid]["P"]
    s = st()
    if s is not None and getattr(s, "smesh", None) is not None and len(s.smesh):
        M, _size = s._matrix()
        for sh in (share, 0.5, 0.6, 0.45, 0.65, 0.4, 0.7, 0.35, 0.75):
            q, w, _z = S["pv"].project([sp[int(round((len(sp) - 1) * sh))]], M)
            if w[0] <= 0:
                continue
            for dx, dy in ((0, 0), (5, 0), (-5, 0), (0, 5), (0, -5), (10, 0), (-10, 0)):
                x, y = float(q[0][0] + dx), float(q[0][1] + dy)
                if s.smesh.pick(M, (x, y), tol=0.0) == lid:
                    return vp_to_global(x, y)
    return to_global(sp[int(round((len(sp) - 1) * share))])


def qcur():
    p = QtGui.QCursor.pos()
    return (float(p.x()), float(p.y()))


def g_move(gp, n=6, ms=14):
    a = qcur()
    for i in range(1, n + 1):
        f = i / float(n)
        ri.move(a[0] + (gp[0] - a[0]) * f, a[1] + (gp[1] - a[1]) * f)
        yield ms


def g_click(gp, settle=900):
    yield from g_move(gp)
    yield 150
    ri.button(True)
    yield 60
    ri.button(False)
    yield settle


def g_double(gp, settle=1300):
    yield from g_move(gp)
    yield 150
    for _ in range(2):
        ri.button(True)
        yield 45
        ri.button(False)
        yield 70
    yield settle


def g_key(name, settle=900):
    ri.tap(name)
    yield settle


def enter_tool():
    """Select, the node selected, the cursor over the viewport: a real Enter enters Edit points."""
    node = S["node"]
    if S["pk"].STATE.tool == "points":
        S["gps"].exit_tool("t172 reset")
    viewer().setCurrentState("select")
    node.setSelected(True, clear_all_selected=True)
    yield 600
    c = viewer().qtScreenGeometry()
    yield from g_move((float(c.left() + 40), float(c.top() + 60)))
    yield 200
    yield from g_key("enter", settle=1500)


# ------------------------------------------------------------------------------------------------ steps
def s0_open():
    mw = hou.qt.mainWindow()
    if SECOND is None:
        raise ri.Abort("no secondary monitor")
    g = SECOND.availableGeometry()
    mw.showNormal()
    mw.setGeometry(g.x() + 8, g.y() + 40, g.width() - 16, g.height() - 48)
    pump()
    ga, node = lib.open_scene(SUITE, SCENE)
    from apps.houdini import grooming_points_state as gps
    from tools.fx.grooming import points_keys as pk, points_view as pv
    S.update(ga=ga, node=node, gps=gps, pk=pk, pv=pv)
    RES["gps_file"] = gps.__file__
    for o in hou.node("/obj").children():
        o.setDisplayFlag(o == node.parent())
    names = {lk.name: lk.id for lk in ga.read_data(node).locks}
    if LOCK not in names:
        raise ri.Abort(f"{LOCK} is not in the scene")
    S["lid"] = names[LOCK]
    ga.set_display(node, "hair", "lock")
    ga.set_isolate(node, [S["lid"]])
    node.cook(force=True)
    v = viewer()
    v.setPwd(node.parent())
    v.setCurrentState("select")
    node.setSelected(True, clear_all_selected=True)
    pump(10)
    yield 3000                                    # the deferred registration of the points state
    S["gl"] = gl_widget()
    look_at(S["lid"])
    cg = SECOND.geometry()
    ri.user32.SetCursorPos(int(cg.center().x()), int(cg.center().y()))
    q = qcur()
    ri.OFFSET[:] = [int(cg.center().x()) - int(q[0]), int(cg.center().y()) - int(q[1])]
    ri.LAST[0] = ri.cursor()
    RES["doubleclick_ms"] = ri.double_click_ms()
    ri.raise_top(int(mw.winId()))
    yield 400
    r = viewer().qtScreenGeometry()
    ri.activate(float(r.left() + 30), float(r.bottom() - 30))
    yield 600
    if not ri.foreground_ours():
        raise ri.Abort("Houdini did not come to the front")
    node.setSelected(True, clear_all_selected=True)
    viewer().setCurrentState("select")
    yield 500


def d1_double_click_from_select():
    yield from enter_tool()
    entered = now_state()
    lid = S["lid"]
    yield from g_double(mid_hair(lid))
    after = now_state()
    yield from g_click(mid_hair(lid))
    later = now_state()
    check("d1_double_click_keeps_the_tool", on(entered) and entered["step"] == "select" and on(after)
          and after["step"] == "edit" and after["picks"] == [lid] and after["selected"] and on(later)
          and later["selected"], entered=entered, after_double=after, after_click=later,
          double=S["gps"].STATS.get("double"))


def d2_double_click_again_and_in_edit():
    lid = S["lid"]
    yield from g_key("esc", settle=1000)
    back = now_state()
    yield from g_double(mid_hair(lid))
    again = now_state()
    yield from g_double(mid_hair(lid, 0.45))      # in Edit on the lock already edited alone: changes nothing
    same = now_state()
    yield from g_click(mid_hair(lid, 0.5))
    last = now_state()
    check("d2_double_click_in_edit_on_the_same_lock", on(back) and back["step"] == "select" and on(again)
          and again["step"] == "edit" and on(same) and same["step"] == "edit" and same["picks"] == [lid]
          and same["selected"] and on(last) and last["selected"], esc=back, double=again, double_in_edit=same,
          click=last)


def d3_deselected_then_double_click():
    lid = S["lid"]
    yield from g_key("esc", settle=1000)          # Select
    node = S["node"]
    r0 = S["gps"].STATS.get("reselected", 0)
    with hou.undos.disabler():
        node.setSelected(False)                   # as Ctrl+Z past the selection, or a click on empty network space
    yield 800
    before = now_state()
    yield from g_double(mid_hair(lid))
    after = now_state()
    check("d3_nothing_selected_reselects_and_goes_on", not before["selected"] and on(after) and after["step"] == "edit" and after["selected"]
          and S["gps"].STATS.get("reselected", 0) > r0, before=before, after=after,
          reselected=S["gps"].STATS.get("reselected", 0) - r0)


def d4_drag_preview_after_a_mesh_edit():
    ga, node, lid = S["ga"], S["node"], S["lid"]
    if S["pk"].STATE.tool == "points":
        S["gps"].exit_tool("t172 d4")
    ga.set_display(node, "mesh", "lock")
    node.cook(force=True)
    h = ga.lock_handles(node, [lid])[lid]
    unit = float(node.evalParm("unit_cm"))
    w = np.asarray(h["points"], float)
    ax = np.asarray(h["axes"], float)
    k = len(w) // 2
    w[k] = w[k] - ax[1] * (8.0 / unit) + ax[2] * (4.0 / unit)
    ga.set_points(node, {lid: [tuple(map(float, p)) for p in w]}, "points", "move")
    node.cook(force=True)
    look_at(lid)
    yield 500
    yield from enter_tool()
    yield from g_double(mid_hair(lid))
    s = st()
    if s is None or lid not in getattr(s, "locks", {}):
        check("d4_no_strands_of_an_older_shape", False, why="the tool is not editing the lock", state=now_state())
        return
    world = s.worlds()[lid]
    start = to_global(world[k])
    M, _size = s._matrix()
    end = (start[0] + 120.0, start[1] - 40.0)
    yield from g_move(start)
    yield 200
    ri.button(True)
    yield 80
    for i in range(1, 13):
        ri.move(start[0] + (end[0] - start[0]) * i / 12.0, start[1] + (end[1] - start[1]) * i / 12.0)
        yield 25
    yield 300
    cur = st().cur if st() is not None else None
    dp = cur.get("carry") if isinstance(cur, dict) else None
    facts = {"kind": None if cur is None else cur.get("kind")}
    if dp is not None and lid in dp.locks:
        b = dp.locks[lid]
        facts.update(strands=len(b["hair"].lines or []), outline_points=len(b["outline"]))
        lines, faces = dp.geometry({lid: s._preview_spine(s.locks[lid], s.preview.get(lid, world))})
        facts.update(line_points=lines.intrinsicValue("pointcount"), face_points=faces.intrinsicValue("pointcount"))
    undo0 = len(hou.undos.undoLabels())
    ri.button(False)
    yield 1500
    facts["undo_new"] = list(hou.undos.undoLabels())[:max(0, len(hou.undos.undoLabels()) - undo0)]
    check("d4_no_strands_of_an_older_shape", dp is not None and facts.get("strands") == 0
          and facts.get("outline_points", 0) > 0 and on(now_state()), **facts)
    ga.set_display(node, "hair", "lock")


def empty_place():
    """A viewport place with no lock, handle, ring or grip under it (the state's own picks), near a corner."""
    s = st()
    M, size = s._matrix()
    w, h = size
    for fx, fy in ((0.08, 0.9), (0.92, 0.9), (0.08, 0.12), (0.92, 0.12), (0.5, 0.92), (0.2, 0.5), (0.8, 0.5)):
        x, y = w * fx, h * fy
        if s._lock_at(M, size, (x, y)) is None and s._edit_hit(M, (x, y)) is None:
            return vp_to_global(x, y)
    return None


def d6_double_click_on_empty_space_leaves_the_lock():
    """t172d (the user, 2026-12-10): in Edit a double-click on empty space leaves the lock as Esc does: Select, the
    lock still picked, the tool on, the node selected."""
    lid = S["lid"]
    before = now_state()
    if before["step"] != "edit":
        yield from g_double(mid_hair(lid))
        before = now_state()
    gp = empty_place()
    if gp is None:
        check("d6_double_click_on_empty_space_leaves_the_lock", False, why="no empty place in the viewport")
        return
    yield from g_double(gp)
    after = now_state()
    check("d6_double_click_on_empty_space_leaves_the_lock", on(before) and before["step"] == "edit" and on(after)
          and after["step"] == "select" and after["picks"] == [lid] and after["selected"], before=before,
          after=after, double=S["gps"].STATS.get("double"), at=gp)


def d5_another_node_still_ends_it():
    node = S["node"]
    yield from enter_tool()
    other = node.parent().createNode("null", "t172_other")
    other.setSelected(True, clear_all_selected=True)
    yield 900
    yield from g_click(mid_hair(S["lid"]))
    after = now_state()
    check("d5_another_node_selected_ends_the_tool", after["tool"] != "points",
          after=after, last_end=S["gps"].STATS.get("ended", [])[-1:])
    other.destroy()


EXPECTED = 6
STEPS = [s0_open, d1_double_click_from_select, d2_double_click_again_and_in_edit, d3_deselected_then_double_click,
         d6_double_click_on_empty_space_leaves_the_lock,
         d4_drag_preview_after_a_mesh_edit, d5_another_node_still_ends_it]


def run():
    it = iter(STEPS)

    def done():
        ri.release_all()
        RES["done"] = True
        RES["passed"] = (bool(RES["checks"]) and all(c["ok"] for c in RES["checks"].values())
                         and not RES.get("abort") and not RES.get("errors") and len(RES["checks"]) == EXPECTED)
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
                ri.release_all()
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
