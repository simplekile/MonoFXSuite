"""GUI check of the local region update after a Width / Depth edit (b1efba3, t144): a live Houdini on the Goat, REAL
input (real_input.py), each edit timed as the artist feels it, from the release / Enter to the viewport drawn again.

Edits (EDITS, the same on any build, so two runs compare), each typed in the panel's field and Enter:
  E0 hair_top_35  Lock width x 1.1   (first edit of the session: a full split, inputs not in memory)
  E1 hair_top_35  Lock width x 1.25
  E2 hair_neck_10 Lock depth x 1.2
then one Ctrl+Z (a real key, the mouse over the viewport): it must remove one undo label and put the regions,
groom_data and output 0 back to what they were before E2. One flipbook after the edits (never a screen grab).

Per edit: written_s (the undo list grew), cooked_s (the node cooked), drawn_s (the viewport asked to draw, Qt's events
run), from the Enter; `update_regions.last` (mode, s); hashes of the regions geometry, groom_data and output 0's P.
The panel / handle helpers (panel_slider, handle_edit) stay for longer runs; Section edits from the handles do not
touch the regions (`grooming_adapter.set_section`).

Rules: run only on the SECONDARY monitor, holding the shared gui.lock, with its own HOUDINI_USER_PREF_DIR (a folder
named houdini22.0), HDA installed after the scene load (accept_lib.open_scene), kill only the process you started.

    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<a sandbox copy of char_Goat_Little_grooming_v001.hiplc> ACCEPT_OUT=<out dir>
    houdini.exe -foreground accept_regions_speed_gui.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import traceback

SUITE = os.environ["ACCEPT_SUITE"].replace("\\", "/")
SCENE = os.environ["ACCEPT_SCENE"].replace("\\", "/")
OUT = os.environ["ACCEPT_OUT"].replace("\\", "/")
HERE = os.environ.get("ACCEPT_HERE", SUITE + "/tests/houdini/grooming").replace("\\", "/")   # no __file__ in -foreground
SHOTS = OUT + "/shots"
os.makedirs(SHOTS, exist_ok=True)
sys.stderr = open(OUT + "/stderr.txt", "a", encoding="utf-8", buffering=1)
for _m in [k for k in list(sys.modules) if k in ("tools", "apps") or k.startswith(("tools.", "apps."))]:
    del sys.modules[_m]
sys.path.insert(0, SUITE)
sys.path.insert(0, HERE)            # accept_lib / real_input from this script's folder: the same input on every build

import hou  # noqa: E402
import numpy as np  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import accept_lib as lib  # noqa: E402
import real_input as ri  # noqa: E402

T0 = time.perf_counter()
app = QtWidgets.QApplication.instance()
SECOND = next((s for s in app.screens() if s is not app.primaryScreen()), None)
LOGF = open(OUT + "/gui_log.jsonl", "a", encoding="utf-8")
S: dict = {}
RES: dict = {"suite": SUITE, "scene": SCENE, "houdini": hou.applicationVersionString(),
             "pref_dir": os.environ.get("HOUDINI_USER_PREF_DIR"), "screens": [s.name() for s in app.screens()],
             "secondary": SECOND.name() if SECOND else None, "edits": [], "undos": [], "checks": {}}
A_NAME, B_NAME = "hair_top_35", "hair_neck_10"
PANEL_PX = 420
EDITS = [("E0_A_width_1.1", "A", "width_mult", 1.1), ("E1_A_width_1.25", "A", "width_mult", 1.25),
         ("E2_B_depth_1.2", "B", "depth_mult", 1.2)]
WAIT_S = 180.0


def now():
    return round(time.perf_counter() - T0, 4)


def log(what, **kw):
    kw.update(t=now(), what=what)
    try:
        LOGF.write(json.dumps(kw, default=str) + "\n")
        LOGF.flush()
    except Exception:
        pass


def save():
    with open(OUT + "/gui_result.json", "w", encoding="utf-8") as fh:
        json.dump(RES, fh, indent=1, default=str)


def check(name, ok, **facts):
    RES["checks"][name] = {"ok": bool(ok), **facts}
    log("check", name=name, ok=bool(ok), **facts)
    save()
    return ok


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


def shot(name, res=(1280, 960)):
    """A flipbook of the viewport (Houdini renders it; never a screen grab)."""
    sv = viewer()
    try:
        s = sv.flipbookSettings().stash()
        f = int(hou.frame())
        s.frameRange((f, f))
        s.output(f"{SHOTS}/{name}.$F4.png")
        s.outputToMPlay(False)
        s.useResolution(True)
        s.resolution(res)
        sv.flipbook(sv.curViewport(), s)
        src = f"{SHOTS}/{name}.{f:04d}.png"
        if os.path.isfile(src):
            os.replace(src, f"{SHOTS}/{name}.png")
    except Exception as e:
        log("flipbook_err", e=str(e))


# ------------------------------------------------------------------------------------------------ reads
def _sha(b):
    return hashlib.sha1(b).hexdigest()[:16]


def geo_hash(g):
    """P, every attribute's values and the topology (as t144's geohash)."""
    if g is None:
        return None
    h = hashlib.sha1()
    h.update(g.pointFloatAttribValuesAsString("P"))
    for cls, attrs in (("pt", g.pointAttribs()), ("pr", g.primAttribs()), ("vx", g.vertexAttribs()),
                       ("d", g.globalAttribs())):
        for a in sorted(attrs, key=lambda a: a.name()):
            n = a.name()
            h.update(f"{cls}:{n}".encode())
            dt = a.dataType()
            try:
                if cls == "d":
                    h.update(repr(g.attribValue(n)).encode())
                    continue
                f = {"pt": "point", "pr": "prim", "vx": "vertex"}[cls]
                if a.isArrayType():
                    kind = {hou.attribData.Int: "Int", hou.attribData.Float: "Float", hou.attribData.String: "String"}[dt]
                    h.update(repr(getattr(g, f"{f}{kind}ListAttribValues")(n)).encode())
                elif dt == hou.attribData.String:
                    h.update(repr(getattr(g, f"{f}StringAttribValues")(n)).encode())
                elif dt == hou.attribData.Int:
                    h.update(getattr(g, f"{f}IntAttribValuesAsString")(n))
                else:
                    h.update(getattr(g, f"{f}FloatAttribValuesAsString")(n))
            except Exception as e:
                h.update(f"ERR {e}".encode())
    h.update(str(g.intrinsicValue("vertexcount")).encode())
    return h.hexdigest()[:16]


def hashes():
    node = S["node"]
    reg = node.parm("regions").evalAsGeometry()
    out0 = node.geometry()
    return {"regions": geo_hash(reg), "data": _sha(node.parm(S["config"].DATA_PARM).unexpandedString().encode()),
            "out0_P": _sha(out0.pointFloatAttribValuesAsString("P")) if out0 is not None else None,
            "out0_n": len(out0.iterPoints()) if out0 is not None else 0}


def undo_labels():
    return list(hou.undos.undoLabels())


def st():
    return S["gps"].LIVE.get("state")


def handles(lid):
    return np.asarray(S["ga"].lock_handles(S["node"], [lid])[lid]["points"], dtype=float)


def section(lid):
    h = S["ga"].lock_handles(S["node"], [lid])[lid]
    return {"width": [round(float(x), 3) for x in h.get("width") or []],
            "thick": [round(float(x), 3) for x in h.get("thick") or []]}


def lock_setting(lid, key):
    lk = S["ga"].read_data(S["node"]).lock(lid)
    return lk.overrides.get(key) if lk is not None else None


def picks():
    return S["ga"].picks(S["node"])


def spines():
    return S["ga"]._spine_rows(S["ga"]._cooked(S["node"], "SPINES"))


# ------------------------------------------------------------------------------------------------ view
def set_view(normal, bbox):
    n = hou.Vector3(*(float(x) for x in normal)).normalized()
    ry = float(np.degrees(np.arctan2(n[0], n[2])))
    rx = -float(np.degrees(np.arcsin(max(-1.0, min(1.0, n[1])))))
    vp = viewer().curViewport()
    vp.changeType(hou.geometryViewportType.Perspective)
    vp.defaultCamera().setRotation(hou.hmath.buildRotate(rx, ry, 0).extractRotationMatrix3())
    vp.frameBoundingBox(bbox)


def look_at(lids, pad=0.03):
    sp = spines()
    P = np.concatenate([sp[i]["P"] for i in lids])
    box = hou.BoundingBox(*(P.min(0) - pad), *(P.max(0) + pad))
    g = S["node"].node("IN_SCALP").geometry()
    pr = g.nearestPrim(hou.Vector3(*sp[lids[0]]["P"][0]))[0]
    n = np.array(pr.normal())
    mid = len(sp[lids[0]]["P"]) // 2
    m = np.cross(sp[lids[0]]["tangent"][mid], sp[lids[0]]["axis"][mid])
    m = m / max(np.linalg.norm(m), 1e-12)
    if np.dot(m, n) < 0:
        m = -m
    set_view(m * 0.8 + n * 0.2, box)
    viewer().curViewport().draw()
    pump()


def to_global(p_node):
    vp = viewer().curViewport()
    s = vp.mapToScreen(hou.Vector3(*map(float, p_node)) * S["node"].parent().worldTransform())
    return vp_to_global(s[0], s[1])


def vp_to_global(x, y):
    w = S["gl"]
    dpr = w.devicePixelRatioF()
    g = w.mapToGlobal(QtCore.QPoint(int(round(x / dpr)), int(round(w.height() - y / dpr))))
    return (float(g.x()), float(g.y()))


def widget_global(w, fx=0.5, fy=0.5):
    r = w.rect()
    g = w.mapToGlobal(QtCore.QPoint(int(r.width() * fx), int(r.height() * fy)))
    return (float(g.x()), float(g.y()))


def mid_hair(lid, share=0.55):
    sp = spines()[lid]["P"]
    s = st()
    if s is not None and getattr(s, "smesh", None) is not None and len(s.smesh):
        M, _size = s._matrix()
        for sh in (share, 0.5, 0.6, 0.45, 0.65, 0.4, 0.7, 0.35, 0.75, 0.3, 0.8):
            q, w, _z = S["pv"].project([sp[int(round((len(sp) - 1) * sh))]], M)
            if w[0] <= 0:
                continue
            for dx, dy in ((0, 0), (5, 0), (-5, 0), (0, 5), (0, -5), (10, 0), (-10, 0), (0, 10), (0, -10)):
                x, y = float(q[0][0] + dx), float(q[0][1] + dy)
                if s.smesh.pick(M, (x, y), tol=0.0) == lid:
                    return vp_to_global(x, y)
    return to_global(sp[int(round((len(sp) - 1) * share))])


def empty_spot():
    w = S["gl"]
    s = st()
    for fx, fy in ((0.92, 0.12), (0.08, 0.12), (0.92, 0.88), (0.08, 0.88), (0.5, 0.06)):
        g = w.mapToGlobal(QtCore.QPoint(int(w.width() * fx), int(w.height() * fy)))
        if s is None or getattr(s, "smesh", None) is None:
            return (float(g.x()), float(g.y()))
        M, _size = s._matrix()
        dpr = w.devicePixelRatioF()
        vx, vy = w.width() * fx * dpr, (w.height() - w.height() * fy) * dpr
        if s.smesh.pick(M, (vx, vy), tol=8.0, through=True) is None:
            return (float(g.x()), float(g.y()))
    g = w.mapToGlobal(QtCore.QPoint(int(w.width() * 0.92), int(w.height() * 0.12)))
    return (float(g.x()), float(g.y()))


# ------------------------------------------------------------------------------------------------ real input
def qcur():
    p = QtGui.QCursor.pos()
    return (float(p.x()), float(p.y()))


def g_move(gp, n=6, ms=14):
    a = qcur()
    for i in range(1, n + 1):
        f = i / float(n)
        ri.move(a[0] + (gp[0] - a[0]) * f, a[1] + (gp[1] - a[1]) * f)
        yield ms


def g_click(gp, mods=(), settle=700):
    yield from g_move(gp)
    yield 120
    for m in mods:
        ri.key_down(m)
        yield 40
    ri.button(True)
    yield 60
    ri.button(False)
    yield 40
    for m in reversed(mods):
        ri.key_up(m)
        yield 25
    yield settle


def g_double(gp, settle=900):
    yield from g_move(gp)
    yield 150
    for _ in range(2):
        ri.button(True)
        yield 45
        ri.button(False)
        yield 70
    yield settle


def g_key(name, mods=(), settle=600):
    ri.tap(name, mods)
    yield settle


def line(a, b, n=16):
    return [(a[0] + (b[0] - a[0]) * j / float(n), a[1] + (b[1] - a[1]) * j / float(n)) for j in range(n + 1)]


def _reclaim_click():
    bar = S["ui"]._node_label
    for _attempt in range(2):
        ri.raise_top(int(hou.qt.mainWindow().winId()))
        ri.activate(*widget_global(bar, 0.5, 0.5))
        t = time.perf_counter()
        while time.perf_counter() - t < 1.5:
            app.processEvents()
            if ri.foreground_ours():
                return
            time.sleep(0.05)


ri.RECLAIM["fn"] = lambda: _reclaim_click() if "ui" in S else None


def g_activate():
    bar = S["ui"]._node_label
    ri.raise_top(int(hou.qt.mainWindow().winId()))
    yield 400
    ri.activate(*widget_global(bar, 0.5, 0.5))
    yield 500
    if not ri.foreground_ours():
        raise ri.Abort("Houdini did not come to the front after a click on its own window")


# ------------------------------------------------------------------------------------------------ panel
def ui():
    return S["ui"]


def tree_row(lid):
    item = ui()._rows[("locks", lid)]
    ui()._tree.scrollToItem(item)
    pump(2)
    r = ui()._tree.visualItemRect(item)
    g = ui()._tree.viewport().mapToGlobal(QtCore.QPoint(r.x() + int(r.width() * 0.5), r.center().y()))
    return (float(g.x()), float(g.y()))


def setting_row(key):
    rows = [w for w in ui().findChildren(QtWidgets.QWidget) if type(w).__name__ == "_SettingRow"
            and getattr(w, "key", None) == key and w.isVisible()]
    if not rows:
        return None
    row = rows[0]
    try:
        ui()._scroll.ensureWidgetVisible(row)
    except Exception:
        pass
    pump(3)
    return [w for w in ui().findChildren(QtWidgets.QWidget) if type(w).__name__ == "_SettingRow"
            and getattr(w, "key", None) == key and w.isVisible()][0]


def select_lock(lid):
    """A real click on the lock's row in the panel's tree."""
    yield from g_click(tree_row(lid), settle=900)
    sel = getattr(S["c"], "selection", None)
    log("selected", lid=lid, sel=repr(sel))


def slider_handle_global(slider):
    opt = QtWidgets.QStyleOptionSlider()
    slider.initStyleOption(opt)
    r = slider.style().subControlRect(QtWidgets.QStyle.ComplexControl.CC_Slider, opt,
                                      QtWidgets.QStyle.SubControl.SC_SliderHandle, slider)
    g = slider.mapToGlobal(r.center())
    return (float(g.x()), float(g.y()))


# ------------------------------------------------------------------------------------------------ timing
def hook_panel():
    """The panel's busy line marks a write and its cook (`controller._busy`: Houdini handles Qt events meanwhile, so
    a timer of this script runs mid-write); update_regions is wrapped to keep its result and wall time."""
    view = S["c"].view
    busy0 = view.set_busy

    def set_busy(what):
        S["busy"].append((time.perf_counter(), what))
        return busy0(what)
    view.set_busy = set_busy
    mod = S["c"].adapter
    ur0 = mod.update_regions

    def update_regions(*a, **k):
        t = time.perf_counter()
        out = ur0(*a, **k)
        S["ur"].append({"t0": t, "wall_s": round(time.perf_counter() - t, 3),
                        "mode": (out or {}).get("mode"), "s": (out or {}).get("s"), "points": (out or {}).get("points")})
        return out
    for k in ("last",):
        if hasattr(ur0, k):
            setattr(update_regions, k, getattr(ur0, k))
    mod.update_regions = update_regions
    RES["hooked"] = {"adapter_is_ga": mod is S["ga"], "adapter": getattr(mod, "__file__", repr(mod))}


def _frame_swapped():
    S["swaps"].append(time.perf_counter())


def measure(name, kind, before, before_hash, t_act, extra=None):
    """From the release / Enter (`t_act`): busy_s = the panel's busy line ended (the write, update_regions and the
    cook `_busy` runs), drawn_s = then the viewport asked to draw and Qt's events run."""
    t_end = None
    while time.perf_counter() - t_act < WAIT_S:
        ends = [t for t, w in S["busy"] if t >= t_act and w is None]
        if ends:
            t_end = ends[-1]
            break
        yield 20
    yield 50
    ends = [t for t, w in S["busy"] if t >= t_act and w is None]
    t_end = ends[-1] if ends else t_end
    starts = [t for t, w in S["busy"] if t >= t_act and w is not None]
    S["swaps"].clear()
    t_c = time.perf_counter()
    viewer().curViewport().draw()
    pump(6)
    t_d = time.perf_counter()
    swap = next((x for x in S["swaps"] if x >= t_c), None)
    labels = undo_labels()
    urs = [u for u in S["ur"] if u["t0"] >= t_act]
    rec = {"name": name, "kind": kind,
           "busy_start_s": round(starts[0] - t_act, 3) if starts else None,
           "busy_s": round(t_end - t_act, 3) if t_end else None,
           "drawn_s": round(t_d - t_act, 3), "swap_s": round(swap - t_act, 3) if swap else None,
           "regions": urs, "new_labels": labels[:max(0, len(labels) - len(before))], "before": before_hash}
    rec["after"] = hashes()
    rec.update(extra or {})
    RES["edits"].append(rec)
    log("edit", **{k: v for k, v in rec.items() if k not in ("before", "after")})
    save()
    yield 300


def _arm():
    return undo_labels(), hashes()


def panel_field(name, lid, key, value):
    yield from select_lock(lid)
    row = setting_row(key)
    if row is None or row.field is None:
        raise RuntimeError(f"{name}: no {key} field in the panel")
    yield from g_click(widget_global(row.field), settle=300)
    yield from g_key("a", mods=("ctrl",), settle=150)
    ri.type_text(f"{value}")
    yield 300
    before, bh = _arm()
    t_act = time.perf_counter()
    ri.tap("enter")
    yield 0
    yield from measure(name, "panel field", before, bh, t_act, {"lock": lid, "key": key, "value": value})
    RES["edits"][-1]["now"] = lock_setting(lid, key)


def panel_slider(name, lid, key, dx_px):
    yield from select_lock(lid)
    row = setting_row(key)
    if row is None or row.slider is None:
        raise RuntimeError(f"{name}: no {key} slider in the panel")
    a = slider_handle_global(row.slider)
    pts = line(a, (a[0] + dx_px, a[1]), 12)
    yield from g_move(pts[0])
    yield 150
    ri.button(True)
    yield 80
    for p in pts[1:]:
        ri.move(*p)
        yield 40
    yield 300
    before, bh = _arm()
    t_act = time.perf_counter()
    ri.button(False)
    yield 0
    yield from measure(name, "panel slider", before, bh, t_act, {"lock": lid, "key": key,
                                                                  "now": lock_setting(lid, key)})


def leave_tool():
    for _ in range(3):
        if S["pk"].STATE.tool == "points":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=800)


def edit_one(lid):
    """Edit points on `lid` alone: Enter in Select (the node selected), then a real double-click on the hair."""
    yield from leave_tool()
    S["node"].setSelected(True, clear_all_selected=True)
    yield from g_move(empty_spot())
    yield 200
    yield from g_key("enter", settle=1500)
    if S["pk"].STATE.step == "edit":
        yield from g_key("esc", settle=900)
    yield from g_double(mid_hair(lid), settle=1500)


def handle_edit(name, lid, mods, dx_px):
    yield from edit_one(lid)
    tool_ok = S["pk"].STATE.tool == "points" and S["pk"].STATE.step == "edit"
    yield from g_click(to_global(handles(lid)[0]), settle=700)
    pk_now = repr(picks())
    yield from g_move(empty_spot())
    yield from g_key("u", settle=600)
    sec_mode = bool(st() is not None and st()._section_mode())
    sec_before = section(lid)
    a = empty_spot()
    pts = line(a, (a[0] + dx_px, a[1]), 20)
    yield from g_move(pts[0])
    yield 120
    for m in mods:
        ri.key_down(m)
        yield 40
    ri.button(True)
    yield 80
    for p in pts[1:]:
        ri.move(*p)
        yield 25
    yield 200
    before, bh = _arm()
    t_act = time.perf_counter()
    ri.button(False)
    yield 0
    for m in reversed(mods):
        ri.key_up(m)
    yield from measure(name, "handle " + "+".join(mods), before, bh, t_act,
                       {"lock": lid, "tool_ok": tool_ok, "picks": pk_now, "section_mode": sec_mode,
                        "section_before": sec_before, "section_after": section(lid)})
    yield from leave_tool()


# ------------------------------------------------------------------------------------------------ steps
def s_open():
    mw = hou.qt.mainWindow()
    if SECOND is None:
        raise ri.Abort("no secondary monitor")
    g = SECOND.availableGeometry()
    mw.showNormal()
    mw.setGeometry(g.x() + 8, g.y() + 40, g.width() - 16, g.height() - 48)
    pump()
    RES["window_screen"] = mw.screen().name()
    t = time.perf_counter()
    ga, node = lib.open_scene(SUITE, SCENE)
    from apps.houdini import grooming_points_state as gps
    from tools.fx.grooming import config, points_keys as pk, points_view as pv, controller as ctl
    S.update(ga=ga, node=node, gps=gps, pk=pk, pv=pv, config=config, ctl=ctl)
    for o in hou.node("/obj").children():
        o.setDisplayFlag(o == node.parent())
    node.cook(force=True)
    RES["open_s"] = round(time.perf_counter() - t, 1)
    names = {lk.id: lk.name for lk in ga.read_data(node).locks}
    ids = {v: k for k, v in names.items()}
    S.update(A=ids[A_NAME], B=ids[B_NAME])
    node.setSelected(True, clear_all_selected=True)
    hou.ui.desktop("MONO_Grooming").setAsCurrent()
    pump(10)
    yield 2500
    panels = ctl.live_panels()
    if not panels:
        raise RuntimeError("no docked panel after the MONO_Grooming desktop")
    ui_, c = panels[-1]
    S.update(ui=ui_, c=c)
    if c.node is None or c.node.path() != node.path():
        c.set_node(node)
    tab = next(t for t in hou.ui.paneTabs() if t.type() == hou.paneTabType.PythonPanel)
    tab.pane().setSplitFraction(PANEL_PX / float(mw.width()))
    pump(10)
    yield 800
    viewer().setPwd(node.parent())
    viewer().setCurrentState("select")
    pump()
    S["gl"] = gl_widget()
    S["swaps"], S["busy"], S["ur"] = [], [], []
    hook_panel()
    try:
        S["gl"].frameSwapped.connect(_frame_swapped)
        RES["frame_swapped"] = True
    except Exception:
        RES["frame_swapped"] = False
    RES.update(gl=type(S["gl"]).__name__, dpr=S["gl"].devicePixelRatioF(), ui_scale=hou.ui.globalScaleFactor(),
               library=node.type().definition().libraryFilePath(), adapter=ga.__file__,
               errors=lib.node_errors(node)[:5])
    look_at([S["A"], S["B"]], pad=0.08)
    cg = SECOND.geometry()
    ri.user32.SetCursorPos(int(cg.center().x()), int(cg.center().y()))
    q = qcur()
    ri.OFFSET[:] = [int(cg.center().x()) - int(q[0]), int(cg.center().y()) - int(q[1])]
    ri.LAST[0] = ri.cursor()
    RES["cursor_offset"] = list(ri.OFFSET)
    save()
    yield from g_activate()
    S["start"] = hashes()
    RES["start"] = S["start"]
    RES["undo_start"] = len(undo_labels())
    check("setup", ri.foreground_ours() and RES["window_screen"] == SECOND.name() and not RES["errors"],
          window_screen=RES["window_screen"], errors=RES["errors"])


def s_edits():
    A, B = S["A"], S["B"]
    for name, lid, key, value in EDITS:
        yield from panel_field(name, {"A": A, "B": B}[lid], key, value)
    for e in RES["edits"]:
        check(f"one_step_{e['name']}", len(e["new_labels"]) == 1, labels=e["new_labels"])
    yield 300
    shot("E_end")


def s_undo():
    yield from leave_tool()
    look_at([S["A"], S["B"]], pad=0.08)
    yield from g_move(empty_spot())
    yield 300
    for e in list(RES["edits"])[-1:]:
        before = undo_labels()
        t_act = time.perf_counter()
        ri.tap("z", ("ctrl",))
        t_w = None
        while time.perf_counter() - t_act < WAIT_S:
            if len(undo_labels()) != len(before):
                t_w = time.perf_counter()
                break
            yield 5
        S["node"].cook()
        t_c = time.perf_counter()
        viewer().curViewport().draw()
        pump(6)
        t_d = time.perf_counter()
        yield 600          # the panel's poll shows the undone data
        h = hashes()
        rec = {"undo_of": e["name"], "removed": len(before) - len(undo_labels()),
               "undone_s": round((t_w or t_c) - t_act, 3), "drawn_s": round(t_d - t_act, 3),
               "same_as_before": {k: h[k] == e["before"][k] for k in ("regions", "data", "out0_P")}, "now": h}
        RES["undos"].append(rec)
        log("undo", **rec)
        check(f"undo_{e['name']}", rec["removed"] == 1 and all(rec["same_as_before"].values()),
              removed=rec["removed"], same=rec["same_as_before"])


def z_done():
    ri.release_all()
    RES["gps_errors"] = S["gps"].STATS["errors"][-10:] if "gps" in S else None
    RES["total_s"] = round(time.perf_counter() - T0, 1)
    RES["passed"] = sum(1 for c in RES["checks"].values() if c["ok"])
    RES["failed"] = [n for n, c in RES["checks"].items() if not c["ok"]]
    save()
    log("DONE")
    print("DONE", flush=True)
    return
    yield


# ------------------------------------------------------------------------------------------------ driver
def run_steps():
    it = iter([s_open, s_edits, s_undo])

    def finish():
        for _ in z_done():
            pass

    def nxt():
        if S.get("abort"):
            return finish()
        try:
            fn = next(it)
        except StopIteration:
            return finish()
        log("step", name=fn.__name__)
        gen = fn()

        def resume():
            try:
                ms = next(gen)
            except StopIteration:
                return QtCore.QTimer.singleShot(300, nxt)
            except Exception as e:
                ri.release_all()
                RES.setdefault("errors_tb", []).append({"step": fn.__name__, "tb": traceback.format_exc()[-2500:]})
                log("step_error", step=fn.__name__, e=str(e))
                S["abort"] = True
                save()
                return QtCore.QTimer.singleShot(300, nxt)
            QtCore.QTimer.singleShot(int(ms or 0), resume)
        resume()
    tries = [0]

    def wait_ui():
        tries[0] += 1
        ok = hou.qt.mainWindow() is not None and hou.ui.paneTabOfType(hou.paneTabType.SceneViewer) is not None
        if ok or tries[0] > 120:
            QtCore.QTimer.singleShot(1500, nxt)
        else:
            QtCore.QTimer.singleShot(500, wait_ui)
    QtCore.QTimer.singleShot(500, wait_ui)


run_steps()
