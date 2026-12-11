"""Acceptance of MONO Grooming v0.3 B3 in GUI Houdini with REAL input (t110, gui_steps.md 1-18): the Effects tab, the
stack rows, masks and Paint on an effect's mask, effect parameters and influence, Section shape's editors, the lock's
"Effects on this lock", the 400 px Edit points strip, F2 / Del in the stack, save and reopen; and Edit points' Section
mode (U, the user's pick A): Houdini's handle hidden, drag anywhere to tilt, Shift / Ctrl + Shift width / thickness,
[ / ] falloff, a drag from an unpicked handle, Esc mid-drag.

Made from accept_v02b_gui.py's framework (its setup, real input, driver, s0_open, z_done and a few helpers, copied:
that script runs on import) + accept_v03_gui_steps.py. Same rules: run only with the user's OK, on the SECONDARY
monitor, holding the shared gui.lock, on its own HOUDINI_USER_PREF_DIR, and kill only the process you started.

A5 (t128): the panel's steps p01-p13 drive the A5 tree. B3's Locks / Effects tabs are each row's Skin / Guide cells
(`ensure_guide`, `cell_point`), the effect rows are tree items keyed by `ui_stack.stack_key` (`fx_item`, `row_point`:
the eye column, the name), solo is Alt+click on the eye, an effect's opacity is Properties' Opacity row, and the
tools (Paint, Edit points) come from the Tools menu (`g_menubar_pick`): the Tool bar is built but never shown.

    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<Helen scene.hiplc> ACCEPT_OUT=<out dir> ACCEPT_RUN=full|scale
    set HOUDINI_UISCALE=100 (full) or 150 (scale)
    houdini.exe -foreground accept_v03_gui.py
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import traceback

SUITE = os.environ["ACCEPT_SUITE"].replace("\\", "/")
HANG_S = int(os.environ.get("ACCEPT_HANG_S", "150"))   # the main thread not back in the harness this long: hung
WATCHDOG_S = int(os.environ.get("ACCEPT_WATCHDOG_S", "660"))   # 11 min: under the runner's 12
SCENE = os.environ["ACCEPT_SCENE"].replace("\\", "/")
OUT = os.environ["ACCEPT_OUT"].replace("\\", "/")
RUN = os.environ.get("ACCEPT_RUN", "full")
ONLY = [s for s in os.environ.get("ACCEPT_STEPS", "").split(",") if s]
SKIP = [s for s in os.environ.get("ACCEPT_SKIP", "").split(",") if s]   # t173: steps another entry owns
SHOTS = OUT + "/shots"
os.makedirs(SHOTS, exist_ok=True)
sys.stderr = open(OUT + "/stderr.txt", "a", encoding="utf-8", buffering=1)
for _m in [k for k in list(sys.modules) if k in ("tools", "apps") or k.startswith(("tools.", "apps."))]:
    del sys.modules[_m]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402
import numpy as np  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import accept_lib as lib  # noqa: E402
API = os.environ.get("ACCEPT_INPUT") == "api"   # t173: Qt events to Houdini's widgets, the OS untouched
if API:
    import qt_input as ri  # noqa: E402
else:
    import real_input as ri  # noqa: E402

T0 = time.perf_counter()
app = QtWidgets.QApplication.instance()
SECOND = next((s for s in app.screens() if s is not app.primaryScreen()), None)
LOGF = open(OUT + "/accept_gui_log.jsonl", "a", encoding="utf-8")
S: dict = {}
STEPS: list = []
RES: dict = {"suite": SUITE, "scene": SCENE, "run": RUN, "houdini": hou.applicationVersionString(),
             "pref_dir": os.environ.get("HOUDINI_USER_PREF_DIR"), "uiscale_env": os.environ.get("HOUDINI_UISCALE"),
             "screens": [s.name() for s in app.screens()], "secondary": SECOND.name() if SECOND else None,
             "checks": {}}
A_NAME, B_NAME, C_NAME = "hair_bang_11", "hair_bang_12", "hair_bang_10"
SPOT = (0.02807, 1.51098, 0.00315)      # bare skin 4.8 cm from the nearest root (t76 q5)
PANEL_PX = 400
ROOT_SKIN_CM = 0.001      # g1b: a dragged root on the skin (the plan's line, never tuned)


def now():
    return round(time.perf_counter() - T0, 4)


def _plain(v):
    """JSON-safe: dict keys as text (a tuple key, e.g. a (lock, k) ring, made json.dump raise and the run hang)."""
    if isinstance(v, dict):
        return {k if isinstance(k, (str, int, float, bool)) or k is None else str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def log(what, **kw):
    kw.update(t=now(), what=what)
    try:
        LOGF.write(json.dumps(_plain(kw), default=str) + "\n")
        LOGF.flush()
    except Exception:
        pass


def save():
    try:
        text = json.dumps(_plain(RES), indent=1, default=str)
    except Exception:                        # never let the report stop the run: DONE must still come
        text = json.dumps({"save_error": traceback.format_exc()[-1500:],
                           "failed": [n for n, c in RES.get("checks", {}).items() if not c.get("ok")]})
    with open(OUT + "/accept_gui.json", "w", encoding="utf-8") as fh:
        fh.write(text)


def _plain(v):
    """Facts as JSON takes them: the state's own records (a drag's `pairs`) have tuple keys, and json.dump raised
    inside check(), so s17 logged no result at all (083's rerun)."""
    if isinstance(v, dict):
        return {k if isinstance(k, (str, int, float, bool)) or k is None else str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def check(name, ok, **facts):
    facts = _plain(facts)
    RES["checks"][name] = {"ok": bool(ok), **facts}
    log("check", name=name, ok=bool(ok), **facts)
    save()
    return ok


def step(*runs):
    def wrap(fn):
        fn.runs = runs or ("full",)
        STEPS.append(fn)
        return fn
    return wrap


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


# ------------------------------------------------------------------------------------------------ pictures
def shot(name, res=(1280, 960)):
    sv = viewer()
    sv.curViewport().draw()
    pump()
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
            os.replace(src, f"{SHOTS}/{name}_flipbook.png")
    except Exception as e:
        log("flipbook_err", e=str(e))
    sv.curViewport().draw()
    pump()
    path = f"{SHOTS}/{name}_gl.png"
    try:
        img = S["gl"].grabFramebuffer()
        img.save(path)
        S["last_img"] = img
    except Exception as e:
        log("glgrab_err", e=str(e))
    return path


def panel_shot(name):
    pump(4)
    try:
        S["ui"].grab().save(f"{SHOTS}/{name}_panel.png")
    except Exception as e:
        log("panel_grab_err", e=str(e))


# ------------------------------------------------------------------------------------------------ the scene
def set_view(normal, bbox):
    n = hou.Vector3(*(float(x) for x in normal)).normalized()
    ry = float(np.degrees(np.arctan2(n[0], n[2])))
    rx = -float(np.degrees(np.arcsin(max(-1.0, min(1.0, n[1])))))
    vp = viewer().curViewport()
    vp.changeType(hou.geometryViewportType.Perspective)
    vp.defaultCamera().setRotation(hou.hmath.buildRotate(rx, ry, 0).extractRotationMatrix3())
    vp.frameBoundingBox(bbox)


def spines():
    return S["ga"]._spine_rows(S["ga"]._cooked(S["node"], "SPINES"))


def look_at(lids, pad=0.02):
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


def st():
    return S["gps"].LIVE.get("state")


def handles(lid):
    return np.asarray(S["ga"].lock_handles(S["node"], [lid])[lid]["points"], dtype=float)


def tilts_deg(lid):
    return [round(math.degrees(x), 3) for x in S["ga"].lock_handles(S["node"], [lid])[lid]["tilt"]]


def count(lid):
    return int(S["ga"].lock_handles(S["node"], [lid])[lid]["count"])


def undo_labels():
    return list(hou.undos.undoLabels())


def new_labels(before):
    now_ = undo_labels()
    return now_[:max(0, len(now_) - len(before))]


def picks():
    return S["ga"].picks(S["node"])


def mid_hair(lid, share=0.55):
    """A place on screen where `lid` is DRAWN and in front (B7': a lock is hit where it is drawn, the front one), near
    its spine at `share`; the spine point itself while the tool's shapes are not loaded."""
    sp = spines()[lid]["P"]
    s = st()
    if s is not None and getattr(s, "smesh", None) is not None and len(s.smesh):
        M, _size = s._matrix()
        for sh in (share, 0.5, 0.6, 0.45, 0.65, 0.4, 0.7, 0.35, 0.75, 0.3, 0.8, 0.25, 0.85):
            q, w, _z = S["pv"].project([sp[int(round((len(sp) - 1) * sh))]], M)
            if w[0] <= 0:
                continue
            for dx, dy in ((0, 0), (5, 0), (-5, 0), (0, 5), (0, -5), (10, 0), (-10, 0), (0, 10), (0, -10)):
                x, y = float(q[0][0] + dx), float(q[0][1] + dy)
                if s.smesh.pick(M, (x, y), tol=0.0) == lid:
                    return vp_to_global(x, y)
    return to_global(sp[int(round((len(sp) - 1) * share))])


def empty_spot():
    """A viewport point where no shown lock is drawn (screen px), for clicks on empty space."""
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


def widths(lid, which="width"):
    return [round(float(x), 3) for x in S["ga"].lock_handles(S["node"], [lid])[lid][which]]


def stats_now():
    return {"current": viewer().currentState(), "tool": S["pk"].STATE.tool, "step": S["pk"].STATE.step,
            "picks": repr(picks()), "errors": S["gps"].STATS["errors"][-3:]}


# ------------------------------------------------------------------------------------------------ loggers
WRITES: list = []
VIEW_PARMS = ("focus_ids", "strand_ids", "xray_opacity")
KEYLOG: list = []


def _who():
    stack = "".join(traceback.format_stack()[:-2])
    if "grooming_points_state" in stack:
        return "state"
    if "controller.py" in stack or "spine.py" in stack or "ui.py" in stack:
        return "panel"
    return "other"


def _on_parm(event_type, **kw):
    pt = kw.get("parm_tuple")
    if pt is None or pt.name() not in VIEW_PARMS:
        return
    try:
        val = pt[0].unexpandedString() if pt.parmTemplate().type() == hou.parmTemplateType.String else pt[0].eval()
    except Exception:
        val = "?"
    WRITES.append({"t": now(), "parm": pt.name(), "value": str(val)[:80], "who": _who(),
                   "tool": S["pk"].STATE.tool if "pk" in S else "?"})


def flicker(ws):
    f = [w for w in ws if w["parm"] == "focus_ids"]
    return [(a, b) for a, b in zip(f, f[1:]) if a["value"] != b["value"] and b["t"] - a["t"] < 0.5]


class KeySpy(QtCore.QObject):
    """Every key event Qt delivers while a check runs: proves the keys are real (spontaneous) and says who got them."""

    def eventFilter(self, obj, event):
        try:
            t = event.type()
            if t in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease, QtCore.QEvent.ShortcutOverride):
                if len(KEYLOG) < 4000:
                    fw = app.focusWidget()
                    KEYLOG.append({"t": now(), "type": {QtCore.QEvent.KeyPress: "press",
                                                        QtCore.QEvent.KeyRelease: "release"}.get(t, "override"),
                                   "key": int(event.key()), "text": event.text(), "rep": event.isAutoRepeat(),
                                   "spont": event.spontaneous(), "to": type(obj).__name__,
                                   "focus": (type(fw).__name__ + ":" + fw.objectName()) if fw else None})
        except Exception:
            pass
        return False


def keys_since(t):
    return [k for k in KEYLOG if k["t"] >= t]


# ------------------------------------------------------------------------------------------------ real input
def qcur():
    if API:
        return ri.logical_cursor()
    p = QtGui.QCursor.pos()
    return (float(p.x()), float(p.y()))


def g_move(gp, n=6, ms=14):
    a = qcur()
    for i in range(1, n + 1):
        f = i / float(n)
        ri.move(a[0] + (gp[0] - a[0]) * f, a[1] + (gp[1] - a[1]) * f)
        yield ms


def g_click(gp, mods=(), settle=700, hover_ms=120):
    yield from g_move(gp)
    yield hover_ms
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
    if API:                         # one call: the time between two timed presses is the machine's load, not ours
        ri.double_click()
        yield 120
    else:
        for _ in range(2):
            ri.button(True)
            yield 45
            ri.button(False)
            yield 70
    yield settle


def wait_until(cond, ms=4000, every=100):
    """Ticks until `cond()` is true or `ms` passed: a fixed settle was too short on a loaded machine (t173 v02b_api9)."""
    end = time.perf_counter() + ms / 1000.0
    while not cond() and time.perf_counter() < end:
        yield every


def g_drag(pts, mods=(), ms=18, settle=1100, mid_mods=()):
    yield from g_move(pts[0])
    yield 120
    for m in mods:
        ri.key_down(m)
        yield 40
    ri.button(True)
    yield 80
    half = len(pts) // 3
    for i, p in enumerate(pts[1:], 1):
        if i == half:
            for m in mid_mods:
                ri.key_down(m)
                yield 60
        ri.move(*p)
        yield ms
    yield 100
    ri.button(False)
    yield 60
    for m in reversed(tuple(mods) + tuple(mid_mods)):
        ri.key_up(m)
        yield 25
    yield settle


def g_drag_qdrag(pts, ms=25, settle=1100):
    """A real drag that starts a QDrag: once the press moves far enough the panel calls `QDrag.exec`, Windows' drag
    loop holds the main thread until the release, and a step's moves (sent from the main thread between its yields)
    never come: t175 v03_t175a hung there 151 s. The moves and the release go from a worker thread (SendInput works
    from any thread); the main thread only waits."""
    import threading
    yield from g_move(pts[0])
    yield 120
    ri.button(True)
    yield 80
    done, err = threading.Event(), []

    def drive():
        try:
            for p in pts[1:]:
                ri.move(*p)
                time.sleep(ms / 1000.0)
            time.sleep(0.15)
        except Exception as e:      # the user moved the mouse (Abort): still release below
            err.append(repr(e))
        finally:
            try:
                ri.button(False)
            except Exception as e:
                err.append(repr(e))
            done.set()
    threading.Thread(target=drive, name="accept_qdrag", daemon=True).start()
    while not done.is_set():
        yield 50
    if err:
        raise ri.Abort("drag thread: " + "; ".join(err))
    yield settle


def g_key(name, mods=(), settle=600):
    ri.tap(name, mods)
    yield settle


def line(a, b, n=16):
    return [(a[0] + (b[0] - a[0]) * j / float(n), a[1] + (b[1] - a[1]) * j / float(n)) for j in range(n + 1)]


def quiet_spot():
    """A widget and where on it a real click does nothing but give Houdini's window the focus: the stack's "on X ›
    Guide" line (A5; the B3 Tool bar is built but never shown), else the menu bar's right end."""
    on = S["ui"]._stack_on
    if on.isVisible() and on.width() > 20:
        return on, 0.6, 0.5
    bar = S["ui"].findChild(QtWidgets.QMenuBar, "MenuBar")
    row = bar.parentWidget() or S["ui"]
    # the menu bar is only as wide as its menus (a click at its right end opened Help, and every key after went to
    # that menu): a spot on the row beside it where no child widget is
    for fx in (0.97, 0.9, 0.8, 0.7, 0.6, 0.5):
        pt = QtCore.QPoint(int(row.width() * fx), int(row.height() * 0.5))
        if row.childAt(pt) is None:
            return row, fx, 0.5
    raise RuntimeError("no free spot beside the panel's menu bar to give Houdini the focus")


def g_activate():
    """A real click on the panel's tool bar (its empty stretch): Houdini's window comes to the front."""
    gp = widget_global(*quiet_spot())
    ri.raise_top(int(hou.qt.mainWindow().winId()))
    yield 400
    ri.activate(*gp)
    yield 500
    if not ri.foreground_ours():
        raise ri.Abort("Houdini did not come to the front after a click on its own window")


def g_focus_tree(lid):
    """A real click on a lock's row in the panel's tree (the row already picked: no new pick): the panel has the
    keyboard focus, as an artist gives it."""
    ui = S["ui"]
    item = ui._rows[("locks", lid)]
    ui._tree.scrollToItem(item)
    pump(2)
    r = ui._tree.visualItemRect(item)
    vpw = ui._tree.viewport()
    g = vpw.mapToGlobal(QtCore.QPoint(r.x() + int(r.width() * 0.5), r.center().y()))
    yield from g_click((float(g.x()), float(g.y())), settle=700)


# ------------------------------------------------------------------------------------------------ the driver
class Done(Exception):
    pass


def run_steps():
    todo = [s for s in STEPS if RUN in s.runs and s.__name__ not in SKIP and
            (not ONLY or s.__name__ in ONLY or s.__name__ in ("s0_open", "z_done"))]
    it = iter(todo)

    def finish():
        if S.get("finished"):
            return
        S["finished"] = True
        try:
            ri.release_all()
            z = [s for s in STEPS if s.__name__ == "z_done"][0]
            for _ in z():
                pass
        except Exception:
            log("finish_error", tb=traceback.format_exc()[-2500:])
            log("DONE")
            print("DONE", flush=True)

    def watchdog():                          # a hard stop: whatever hangs, the log still ends with DONE
        if not S.get("finished"):
            RES["abort"] = f"watchdog after {WATCHDOG_S} s in {S.get('step')}"
            log("abort", step=S.get("step"), why="watchdog")
            S["abort"] = True
            finish()
    QtCore.QTimer.singleShot(WATCHDOG_S * 1000, watchdog)

    import threading
    main_id = threading.get_ident()          # set up from Houdini's main thread
    S["tick"] = time.perf_counter()

    def hung(why):
        """The main thread stuck (a modal loop, a cook that never ends: t173 v02b_api8 sat 6 min in b7e): no timer
        runs, so this thread fails the step, keeps the main thread's stack (`hang_stack.txt`: what it was doing, the
        tool's code or the harness's), ends the log with DONE and closes Houdini instead of leaving the run stalled."""
        S["finished"] = True
        name = S.get("step")
        try:
            ri.release_all()        # t175: a button held when the main thread stuck (p05's QDrag) stayed down
        except Exception:
            pass
        try:
            import faulthandler
            with open(os.path.join(OUT, "hang_stack.txt"), "w", encoding="utf-8", newline="\n") as f:
                faulthandler.dump_traceback(file=f, all_threads=True)
        except Exception:
            pass
        try:
            frame = sys._current_frames().get(main_id)
            stack = "".join(traceback.format_stack(frame))[-4000:] if frame is not None else "(no Python frame)"
        except Exception:
            stack = traceback.format_exc()[-1000:]
        RES["abort"] = f"{name}: {why}"
        log("abort", step=name, why=why, idle_s=round(time.perf_counter() - S["tick"], 1))
        check(f"{name}_hung", False, why=why, main_stack=stack, ri_log=[list(e) for e in list(ri.LOG)[-12:]])
        log("DONE")
        print("DONE", flush=True)
        os._exit(4)

    def heartbeat():
        end = time.perf_counter() + WATCHDOG_S + 30
        while not S.get("finished"):
            time.sleep(2.0)
            if S.get("finished"):
                return
            idle = time.perf_counter() - S["tick"]
            if idle > HANG_S:
                return hung(f"main thread not back for {idle:.0f} s")
            if time.perf_counter() > end:
                return hung("main thread blocked: thread watchdog")
    t = threading.Thread(target=heartbeat, name="accept_heartbeat", daemon=True)
    t.start()

    def nxt():
        if S.get("abort"):
            return finish()
        try:
            fn = next(it)
        except StopIteration:
            return
        S["step"] = fn.__name__
        S["tick"] = time.perf_counter()
        log("step", name=fn.__name__)
        gen = fn()
        t_step = time.perf_counter()

        def resume():
            S["tick"] = time.perf_counter()
            try:
                ms = next(gen)
            except StopIteration:
                RES.setdefault("step_s", {})[fn.__name__] = round(time.perf_counter() - t_step, 1)
                return QtCore.QTimer.singleShot(300, nxt)
            except ri.Abort as e:
                RES["abort"] = f"{fn.__name__}: {e}"
                log("abort", step=fn.__name__, why=str(e))
                S["abort"] = True
                save()
                return QtCore.QTimer.singleShot(100, nxt)
            except Exception:
                tb = traceback.format_exc()[-2500:]
                try:
                    ri.release_all()
                    RES.setdefault("errors", []).append({"step": fn.__name__, "tb": tb})
                    log("step_error", step=fn.__name__, tb=tb)
                    # the step's checks that did not run count as one failed check, then the run goes on
                    check(fn.__name__ + "_raised", False, error=tb.strip().splitlines()[-1])
                except Exception:
                    log("step_error_report_failed", step=fn.__name__)
                if fn.__name__ == "s0_open":
                    S["abort"] = True
                return QtCore.QTimer.singleShot(300, nxt)
            QtCore.QTimer.singleShot(int(ms or 0), resume)
        resume()
    S["next"] = nxt
    tries = [0]

    def wait_ui():
        tries[0] += 1
        ok = hou.qt.mainWindow() is not None and hou.ui.paneTabOfType(hou.paneTabType.SceneViewer) is not None
        if ok or tries[0] > 120:
            log("ui_ready", ok=ok, tries=tries[0])
            QtCore.QTimer.singleShot(1500, nxt)
        else:
            QtCore.QTimer.singleShot(500, wait_ui)
    QtCore.QTimer.singleShot(500, wait_ui)


# ------------------------------------------------------------------------------------------------ steps


def _keys_reach_houdini():
    """t175: the real keys must reach Houdini as sent. UniKey's Telex (a keyboard hook) rewrote "e" after "t" (b6d)
    and "]" (s17); `ime_guard.probe` keeps the first key mode it leaves alone (virtual keys, then scan codes), else
    the run stops here, before any step, with what to do."""
    import ime_guard
    mw = hou.qt.mainWindow()
    corner = mw.mapToGlobal(QtCore.QPoint(40, 60))
    got = {}
    try:
        yield from ime_guard.probe(ri, QtWidgets, QtCore, mw, (corner.x(), corner.y()), got)
    except ime_guard.ImeRewrites as e:
        check("s0_keys_reach_houdini", False, tries=got.get("tries"), pressed=got.get("pressed"), why=str(e))
        raise ri.Abort(str(e))
    RES["key_mode"] = got["mode"]
    check("s0_keys_reach_houdini", True, mode=got["mode"], tries=got["tries"], pressed=got.get("pressed"))
    yield from g_activate()


@step("full", "scale")
def s0_open():
    mw = hou.qt.mainWindow()
    if SECOND is None:
        RES["abort"] = "no secondary monitor"
        S["abort"] = True
        return
    g = SECOND.availableGeometry()
    mw.showNormal()
    mw.setGeometry(g.x() + 8, g.y() + 40, g.width() - 16, g.height() - 48)
    pump()
    RES["window_screen"] = mw.screen().name()
    ga, node = lib.open_scene(SUITE, SCENE)
    lib.fresh(ga, node)
    from apps.houdini import grooming_points_state as gps
    from tools.fx.grooming import config, points_keys as pk, points_view as pv, controller as ctl
    S.update(ga=ga, node=node, gps=gps, pk=pk, pv=pv, config=config, ctl=ctl, unit=float(node.evalParm("unit_cm")))
    for o in hou.node("/obj").children():
        o.setDisplayFlag(o == node.parent())
    node.cook(force=True)
    S["NAMES"] = {lk.id: lk.name for lk in ga.read_data(node).locks}
    S["ID"] = {v: k for k, v in S["NAMES"].items()}
    A, B, C = S["ID"][A_NAME], S["ID"][B_NAME], S["ID"][C_NAME]
    S.update(A=A, B=B, C=C)
    node.setSelected(True, clear_all_selected=True)
    # the tool's own desktop: the panel docked (python_panels/ on HOUDINI_PATH), then 400 px wide
    hou.ui.desktop("MONO_Grooming").setAsCurrent()
    pump(10)
    yield 2500
    panels = ctl.live_panels()
    RES["panels"] = len(panels)
    if not panels:
        raise RuntimeError("no docked panel after the MONO_Grooming desktop")
    ui, c = panels[-1]
    S.update(ui=ui, c=c)
    if c.node is None or c.node.path() != node.path():
        c.set_node(node)
    tab = next(t for t in hou.ui.paneTabs() if t.type() == hou.paneTabType.PythonPanel)
    width = mw.width()
    tab.pane().setSplitFraction(PANEL_PX / float(width))
    pump(10)
    yield 800
    RES["panel_px"] = ui.width()
    RES["panel_min_px"] = max(ui.minimumWidth(), ui.minimumSizeHint().width())
    viewer().setPwd(node.parent())
    viewer().setCurrentState("select")
    pump()
    S["gl"] = gl_widget()
    RES["gl"] = type(S["gl"]).__name__
    RES["dpr"] = S["gl"].devicePixelRatioF()
    RES["ui_scale"] = hou.ui.globalScaleFactor()
    RES["gps_file"] = gps.__file__
    RES["library"] = node.type().definition().libraryFilePath()
    node.addEventCallback((hou.nodeEventType.ParmTupleChanged,), _on_parm)
    S["spy"] = KeySpy()
    app.installEventFilter(S["spy"])
    ga.set_isolate(node, [A, B, C])
    node.cook()
    look_at([A, B, C])
    # cursor calibration: physical = logical + offset on our screen
    cg = SECOND.geometry()
    if API:
        ri.set_viewport_widget(S["gl"])
        ri.move(cg.center().x(), cg.center().y())
    elif not os.environ.get("ACCEPT_DRY"):
        ri.user32.SetCursorPos(int(cg.center().x()), int(cg.center().y()))
    q = qcur()
    ri.OFFSET[:] = [int(cg.center().x()) - int(q[0]), int(cg.center().y()) - int(q[1])]
    ri.LAST[0] = ri.cursor()
    RES["cursor_offset"] = list(ri.OFFSET)
    RES["doubleclick_ms"] = ri.double_click_ms()
    log("open", **{k: RES.get(k) for k in ("window_screen", "panel_px", "gl", "dpr", "ui_scale", "cursor_offset",
                                             "library", "gps_file")})
    save()
    yield from g_activate()
    if not API and not os.environ.get("ACCEPT_DRY"):
        yield from _keys_reach_houdini()
    # the panel at the width asked: PANEL_PX, or its own minimum when that is wider; within 8 px BOTH ways (t97
    # should-fix 10: "<= asked + 8" alone held for any panel at its minimum, and for one that never moved)
    want_px = max(PANEL_PX, RES["panel_min_px"])
    RES["panel_want_px"] = want_px
    check("s0_setup", abs(RES["panel_px"] - want_px) <= 8 and RES["panel_px"] >= RES["panel_min_px"] - 1 and
          ri.foreground_ours(), panel_px=RES["panel_px"], panel_min_px=RES["panel_min_px"], want_px=want_px,
          ui_scale=RES["ui_scale"], foreground=ri.foreground_ours())
    shot("s0_open")
    panel_shot("s0_open")


def _pick_handles(lid, ks, settle=600):
    """Real clicks on discs: the first plain, the rest with Shift."""
    for j, k in enumerate(ks):
        yield from g_click(to_global(handles(lid)[k]), mods=() if j == 0 else ("shift",), settle=settle)


def _edit_one(lid):
    """Tool on in Edit with `lid` alone (a real double-click from Select)."""
    for _ in range(3):
        if S["pk"].STATE.tool == "points" and S["pk"].STATE.step == "edit":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=300)
            # a second Esc sent before the first is done steps on, from Select to nothing picked to the tool off
            yield from wait_until(lambda: S["pk"].STATE.step != "edit")
    if S["pk"].STATE.tool != "points":
        S["node"].setSelected(True, clear_all_selected=True)
        yield from g_move(empty_spot())
        yield 200
        yield from g_key("enter", settle=1500)
        yield from _api_enter()
        if S["pk"].STATE.step == "edit":
            yield from g_key("esc", settle=900)
    yield from g_double(mid_hair(lid), settle=600)
    yield from wait_until(lambda: S["pk"].STATE.step == "edit" and picks().locks == [lid])


def _api_enter():
    """API runs: when the Qt Enter did not reach Houdini's hotkey (the real part checks that key), the node's state is
    entered as Houdini's Enter does."""
    if API and S["pk"].STATE.tool != "points":
        viewer().enterCurrentNodeState()
        yield 1500


def _ensure_edit(lid):
    """Edit on `lid` alone unless it already is (nothing sent then): a step run without the ones before it."""
    pk = S["pk"]
    if not (pk.STATE.tool == "points" and pk.STATE.step == "edit" and picks().locks == [lid]):
        yield from _edit_one(lid)


def _snap(lids):
    return {"data": S["node"].parm(S["config"].DATA_PARM).unexpandedString(), "undo": undo_labels(),
            "picks": repr(picks()), "H": {i: handles(i) for i in lids}, "tilt": {i: tilts_deg(i) for i in lids}}


def _undo_new(before):
    yield from g_move(empty_spot())
    for _ in new_labels(before):
        yield from g_key("z", mods=("ctrl",), settle=1100)


def _drag_with_esc(pts, esc_at):
    """Press, move, a real Esc while the button is held, keep moving, release."""
    yield from g_move(pts[0])
    yield 150
    ri.button(True)
    yield 90
    for i, p in enumerate(pts[1:], 1):
        ri.move(*p)
        yield 25
        if i == esc_at:
            yield 150
            S["b6_before_esc"] = {"cur": (st().cur or {}).get("kind") if st() else None,
                                  "hdrag": bool(st() and st().hdrag is not None)}
            ri.tap("esc")
            yield 350
            S["b6_after_esc"] = {"cur": (st().cur or {}).get("kind") if st() else None,
                                 "step": S["pk"].STATE.step, "tool": S["pk"].STATE.tool}
    yield 150
    ri.button(False)
    yield 1600


# v0.3 B3 GUI steps (t110 gui_steps.md 1-18), appended to the v0.2b framework when accept_v03_gui.py is made.
# Every action is REAL input (real_input.py); every check reads the node, the undo list or the state's STATS.

from PySide6.QtWidgets import QToolButton, QWidget  # noqa: E402

FX = {}            # effect / mask ids made by the steps


def _reclaim_click():
    """real_input.RECLAIM's click: our window raised, a real click on the panel's tool bar (its empty stretch), then
    Houdini's events pumped until it is the foreground (a closing Fusion window left NO foreground window for a
    moment, pid 0: one click, checked at once, failed three runs); a second click once if it is not."""
    for _attempt in range(2):
        ri.raise_top(int(hou.qt.mainWindow().winId()))
        ri.activate(*widget_global(*quiet_spot()))
        t = time.perf_counter()
        while time.perf_counter() - t < 1.5:
            app.processEvents()
            if ri.foreground_ours():
                return
            time.sleep(0.05)


ri.RECLAIM["fn"] = lambda: _reclaim_click() if "ui" in S else None
RES["reclaims"] = ri.RECLAIM["done"]
GROUP_NAME = "hair_back"


def ui():
    return S["ui"]


def data():
    return S["ga"].read_data(S["node"])


def eff(eid):
    return data().effect(eid)


def group_id():
    return next(g.id for g in data().groups if g.name == GROUP_NAME)


def config_id(kind):
    return S["config"].EFFECT_BASE_IDS[kind]


def st_mod():
    from tools.fx.grooming import ui_stack as ST
    return ST


def U_mod():
    from tools.fx.grooming import ui as U
    return U


def owner():
    """The row whose stack the toolbar acts on (A5: the picked Skin / Guide cell's row)."""
    return ui()._stack_owner


def cell_point(key, cell):
    """The global point of a lock / group row's Skin or Guide cell (`ui_stack.cell_rects`), scrolled into view."""
    U, ST = U_mod(), st_mod()
    t = ui()._tree
    item = ui()._rows[key]
    t.scrollToItem(item)
    pump(2)
    item = ui()._rows[key]
    name = t.visualRect(t.indexFromItem(item, U.COL_NAME))
    rect = t.visualItemRect(item)
    row = item.data(U.COL_NAME, U.ROLE_ROW)
    r = ST.cell_rects(ui().z, QtCore.QRect(name.left(), rect.top(), name.width(), rect.height()), row)[cell]
    g = t.viewport().mapToGlobal(r.center())
    return (float(g.x()), float(g.y()))


def g_cell(key, cell, settle=900):
    yield from g_click(cell_point(key, cell), settle=settle)


def ensure_guide(key=None):
    """The Guide stack of `key` (default: the group hair_back) open, by a real click on its Guide cell."""
    key = key or ("group", group_id())
    if ui()._stack_cell != "guide" or owner() != (key[0], key[1]):
        yield from g_cell(key, "guide")


def ensure_tab(i):
    """B3's Locks / Effects tabs are A5's Skin / Guide cells: 1 opens the group's Guide stack, 0 changes nothing (the
    tree is always there)."""
    if i == 1:
        yield from ensure_guide()
    else:
        yield 0


def fx_item(kind, i):
    """The tree item of an effect / mask row in the open stack (`ui_stack.stack_key`), scrolled into view."""
    item = ui()._rows.get(st_mod().stack_key(kind, i, owner()))
    if item is not None:
        ui()._tree.scrollToItem(item)
        pump(3)
        item = ui()._rows.get(st_mod().stack_key(kind, i, owner()))
    return item


def fx_row(kind, i):
    return fx_item(kind, i)


def row_point(kind, i, what, fy=0.5):
    """The global point of an effect / mask row's part: "eye" (its eye column), "name" / "grip" (its name: a press
    there selects it, a drag from it moves it)."""
    U = U_mod()
    t = ui()._tree
    item = fx_item(kind, i)
    col = U.COL_EYE if what == "eye" else U.COL_NAME
    r = t.visualRect(t.indexFromItem(item, col))
    x = r.center().x() if what == "eye" else r.left() + min(r.width() // 3, ui().z.px(90))
    g = t.viewport().mapToGlobal(QtCore.QPoint(x, r.top() + int(r.height() * fy)))
    return (float(g.x()), float(g.y()))


def effect_ids():
    return {e.id for e in data().effects}


def new_effect(before_ids):
    new = [e.id for e in data().effects if e.id not in before_ids]
    return new[0] if len(new) == 1 else None


def g_menubar_pick(menu, text, settle=900):
    """A real click on the menu bar's `menu`, then on its item starting with `text`."""
    bar = ui().findChild(QtWidgets.QMenuBar, "MenuBar")
    act = ui()._menus[menu]._monofx_action
    g = bar.mapToGlobal(bar.actionGeometry(act).center())
    yield from g_click((float(g.x()), float(g.y())), settle=500)
    yield from g_menu_pick(text, settle=settle)


def slider_point(sl, frac=None):
    """The global point of a slider's handle (frac None) or of where the handle sits at `frac` of the range: the
    handle's own rect from the style, so a slider at 100% is grabbed on its handle, not past it (t128 GUI: x = width
    missed it and the drag changed nothing)."""
    opt = QtWidgets.QStyleOptionSlider()
    sl.initStyleOption(opt)
    st = sl.style()
    hr = st.subControlRect(QtWidgets.QStyle.ComplexControl.CC_Slider, opt, QtWidgets.QStyle.SubControl.SC_SliderHandle, sl)
    if frac is None:
        p = hr.center()
    else:
        gr = st.subControlRect(QtWidgets.QStyle.ComplexControl.CC_Slider, opt, QtWidgets.QStyle.SubControl.SC_SliderGroove,
                               sl)
        span = max(1, gr.width() - hr.width())
        p = QtCore.QPoint(gr.left() + hr.width() // 2 + int(round(span * frac)), hr.center().y())
    g = sl.mapToGlobal(p)
    return (float(g.x()), float(g.y()))


def param_row(label):
    row = next(w for w in props_widgets("_ParamRow") if w.slider.accessibleName() == label)
    sl = row.slider
    if API and hasattr(sl, "button_down"):
        # the slider polls the button and the cursor itself (Windows' GetAsyncKeyState, QCursor.pos: "tests swap
        # these two"): the virtual ones of qt_input
        sl.button_down = ri.left_down
        sl.cursor_x = lambda w=sl: w.mapFromGlobal(QtCore.QPoint(*map(int, ri.logical_cursor()))).x()
    return row


def _ensure_curl():
    """p02 adds Curl in the API part; the real part's p05 adds it here when it is missing."""
    try:
        there = FX.get("curl") is not None and eff(FX["curl"]) is not None
    except Exception:
        there = False
    if not there:
        yield from ensure_guide()
        ids = effect_ids()
        yield from g_click(widget_global(ui()._fx_tools["add"]), settle=500)
        yield from g_menu_pick("Curl", settle=1500)
        FX["curl"] = new_effect(ids)


def _ensure_kink():
    """p05 (a real QDrag) adds Kink in the real part; the API part's later steps add it here when it is missing."""
    try:
        there = FX.get("kink") is not None and eff(FX["kink"]) is not None
    except Exception:
        there = False
    if not there:
        yield from ensure_guide()
        ids = effect_ids()
        yield from g_click(widget_global(ui()._fx_tools["add"]), settle=500)
        yield from g_menu_pick("Kink", settle=1500)
        FX["kink"] = new_effect(ids)


def props_widgets(cls_name, pred=lambda w: True):
    return [w for w in ui()._props_widget.findChildren(QWidget) if type(w).__name__ == cls_name and w.isVisible()
            and pred(w)]


def props_button(pred):
    return next(b for b in ui()._props_widget.findChildren(QToolButton) if b.isVisible() and pred(b))


def props_click(pred, settle=1600):
    """A real click on a props button, scrolled into view first: at UI 1.5 the Section cell's "+ key" sat below the
    pane's visible part and the click landed on something else (t110 GUI)."""
    b = props_button(pred)
    ui()._scroll.ensureWidgetVisible(b)
    pump(3)
    b = props_button(pred)
    yield from g_click(widget_global(b), settle=settle)


def g_menu_pick(text, settle=900):
    """A real click on the item of the open popup menu whose text starts with `text`."""
    for _ in range(10):
        m = app.activePopupWidget()
        if m is not None and hasattr(m, "actionGeometry"):
            break
        yield 100
    m = app.activePopupWidget()
    if m is None or not hasattr(m, "actionGeometry"):
        raise RuntimeError(f"g_menu_pick({text!r}): no popup menu open (the click that should open it missed)")
    act = next(a for a in m.actions() if a.text().strip().startswith(text))
    g = m.mapToGlobal(m.actionGeometry(act).center())
    yield from g_click((float(g.x()), float(g.y())), settle=settle)


def g_combo_pick(combo, text, settle=900):
    yield from g_click(widget_global(combo), settle=500)
    view = combo.view()
    model = combo.model()
    i = next(j for j in range(model.rowCount()) if str(model.index(j, 0).data()).startswith(text))
    g = view.viewport().mapToGlobal(view.visualRect(model.index(i, 0)).center())
    yield from g_click((float(g.x()), float(g.y())), settle=settle)


def tree_row(kind, i):
    item = ui()._rows[(kind, i)]
    ui()._tree.scrollToItem(item)
    pump(2)
    r = ui()._tree.visualItemRect(item)
    g = ui()._tree.viewport().mapToGlobal(QtCore.QPoint(r.x() + int(r.width() * 0.5), r.center().y()))
    return (float(g.x()), float(g.y()))


def skin_spot(lid):
    """A screen point (global px) whose viewport ray hits the scalp, on the way from the lock's root to the scalp's
    middle on screen: a root at the hairline seen side-on lets the ray pass beside the skin (t110 trace: 0 dabs)."""
    vp = viewer().curViewport()
    scalp = S["node"].node("IN_SCALP").geometry()
    inv = S["node"].parent().worldTransform().inverted()
    root = to_global(spines()[lid]["P"][0])
    mid = to_global(np.array(tuple(scalp.boundingBox().center())))
    w = S["gl"]
    dpr = w.devicePixelRatioF()
    for f in (0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.05):
        gx, gy = root[0] + (mid[0] - root[0]) * f, root[1] + (mid[1] - root[1]) * f
        lp = w.mapFromGlobal(QtCore.QPoint(int(gx), int(gy)))
        d, o = vp.mapToWorld(float(lp.x()) * dpr, float(w.height() - lp.y()) * dpr)
        o, d = o * inv, d.multiplyAsDir(inv)
        pos, nrm, uvw = hou.Vector3(), hou.Vector3(), hou.Vector3()
        if scalp.intersect(o, d, pos, nrm, uvw) >= 0 and nrm.dot(d) < -0.3:
            return (gx, gy)
    return root


def leave_tool():
    for _ in range(3):
        if S["pk"].STATE.tool == "points":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=800)


# ------------------------------------------------------------------------------------------- 1-12 the panel
@step("full", "scale")
def p01_tabs():
    """A5: B3's Locks / Effects tabs are each row's Skin and Guide cells. A click on a cell opens that stack and
    shows its tools; view state, no undo step."""
    yield from leave_tool()
    key = ("group", group_id())
    before = undo_labels()
    yield from g_cell(key, "guide", settle=700)
    on_guide = (ui()._stack_cell == "guide" and owner() == key and ui()._fx_tools["add"].isVisible() and
                not ui()._layer_tools["density"].isVisible())
    panel_shot("p01_guide_cell")
    yield from g_cell(key, "skin", settle=700)
    on_skin = ui()._stack_cell == "skin" and ui()._layer_tools["density"].isVisible() and \
        not ui()._fx_tools["add"].isVisible()
    check("p01_tabs", on_guide and on_skin and new_labels(before) == [], on=ui()._stack_on.text(),
          new_undo=new_labels(before))


@step("full", "scale")
def p02_add_curl():
    yield from ensure_guide()
    before = undo_labels()
    ids = effect_ids()
    yield from g_click(widget_global(ui()._fx_tools["add"]), settle=500)
    t = time.perf_counter()
    yield from g_menu_pick("Curl", settle=1500)
    lab = new_labels(before)
    top = new_effect(ids)
    e = eff(top) if top is not None else None
    FX["curl"] = top
    check("p02_add_curl_one_step_on_top", e is not None and e.kind == "curl" and e.scope == "group" and
          e.group == group_id() and lab == ["MONO Grooming: Add effect: Curl"] and
          S["c"].selection == ("effect", (top,)) and fx_item("effect", top) is not None, new_undo=lab, top=top,
          scope=(e.scope, e.group) if e else None, selection=S["c"].selection, s=round(time.perf_counter() - t, 2))
    panel_shot("p02_curl_added")


@step("full", "scale")
def p03_eye_solo():
    eid = FX["curl"]
    before = undo_labels()
    yield from g_click(row_point("effect", eid, "eye"), settle=1200)
    off = eff(eid).on is False
    yield from g_click(row_point("effect", eid, "eye"), settle=1200)
    lab = new_labels(before)
    check("p03_eye_one_step_each", off and eff(eid).on and len(lab) == 2 and all("on / off" in x for x in lab),
          new_undo=lab)
    before = undo_labels()
    yield from g_click(row_point("effect", eid, "eye"), mods=("alt",), settle=1500)
    solo = list(S["c"].solo_ids)
    parm = S["node"].parm("fx_solo").unexpandedString() if S["node"].parm("fx_solo") else None
    bar = ui()._fx_solo_bar.isVisible()
    panel_shot("p03_solo")
    yield from g_click(widget_global(ui()._fx_solo_bar), settle=1500)     # A5: the "Solo off" button itself
    check("p03_solo_view_state_no_step", solo == [eid] and (parm or "").strip() == str(eid) and bar and
          S["c"].solo_ids == () and new_labels(before) == [] and eff(eid).on, solo=solo, parm=parm, bar=bar,
          new_undo=new_labels(before))


@step("full", "scale")
def p04_opacity_scrub():
    """A5: an effect's opacity is Properties' Opacity row (Strength and spread): a drag on its slider, then a typed
    value, one undo step each."""
    eid = FX["curl"]
    yield from g_click(row_point("effect", eid, "name"), settle=900)
    sl = param_row("Opacity").slider
    ui()._scroll.ensureWidgetVisible(sl)
    pump(3)
    x0, x1 = slider_point(sl), slider_point(sl, 0.7)
    before = undo_labels()
    yield from g_drag(line(x0, x1, 12), settle=1500)
    o1 = eff(eid).opacity
    lab1 = new_labels(before)
    field = param_row("Opacity").field
    before = undo_labels()
    yield from g_click(widget_global(field), settle=300)
    field = param_row("Opacity").field      # Properties may be rebuilt after the drag's commit: the live field
    if not field.hasFocus():
        yield from g_click(widget_global(field), settle=300)
    yield from g_key("a", mods=("ctrl",), settle=150)
    ri.type_text("50")
    yield from g_key("enter", settle=1500)
    o2 = eff(eid).opacity
    lab2 = new_labels(before)
    check("p04_scrub_and_type_one_step_each", abs(o1 - 0.7) < 0.04 and len(lab1) == 1 and abs(o2 - 0.5) < 1e-6
          and len(lab2) == 1, drag_opacity=o1, typed_opacity=o2, new_undo=[lab1, lab2], field_text=field.text(),
          field_focus=field.hasFocus(), focus=repr(app.focusWidget())[:80])
    panel_shot("p04_opacity")


@step("full", "scale")
def p05_drag_reorder():
    # the real part runs p05 without p01-p04 (API part): open the group's Guide stack (the + button is hidden on Skin,
    # where a click on it landed at the panel's corner: no popup, t175) and add the Curl p02 makes there
    yield from leave_tool()
    yield from ensure_guide()
    yield from _ensure_curl()
    ids = effect_ids()
    yield from g_click(widget_global(ui()._fx_tools["add"]), settle=500)
    yield from g_menu_pick("Kink", settle=1500)
    FX["kink"] = new_effect(ids)
    eid = FX["curl"]
    length = config_id("length")
    g = row_point("effect", eid, "grip")
    tb = row_point("effect", length, "name", fy=0.85)     # the lower part of Length's row: dropped under it
    before = undo_labels()
    yield from g_drag_qdrag(line(g, (g[0], tb[1]), 20), ms=25, settle=1600)
    order = [e.id for e in data().effects]
    lab = new_labels(before)
    check("p05_drag_moves_under_length_one_step", order.index(eid) < order.index(length) and
          lab == ["MONO Grooming: Move effect: Curl"], order=order, new_undo=lab)
    panel_shot("p05_reordered")


@step("full", "scale")
def p06_masks_and_paint():
    eid = FX["curl"]
    yield from g_click(row_point("effect", eid, "name"), settle=900)
    before = undo_labels()
    yield from g_click(widget_global(ui()._fx_tools["mask"]), settle=500)
    yield from g_menu_pick("Paint mask", settle=1500)
    lab = new_labels(before)
    mid = S["c"].selection[1][0] if S["c"].selection[0] == "effect_mask" else None
    FX["paint"] = mid
    m = data().mask(mid) if mid is not None else None
    check("p06_paint_mask_one_step", m is not None and m.kind == "effect_paint" and m.parent == eid and len(lab) == 1
          and fx_item("effect_mask", mid) is not None, new_undo=lab, mask=mid)
    yield from g_menubar_pick("Tools", "Paint", settle=1500)      # A5: the Tool bar is the Tools menu
    painting = S["c"].paint_layer_id == mid
    S["paint_state"] = viewer().currentState()
    root = skin_spot(S["A"])
    before = undo_labels()
    yield from g_drag(line((root[0] - 15, root[1]), (root[0] + 15, root[1]), 14), ms=30, settle=2500)
    lab = new_labels(before)
    _v, cov = S["ga"].mask_values(S["node"], mid)
    shot("p06_paint")
    yield from g_move(empty_spot())
    yield from g_key("esc", settle=1200)
    from apps.houdini import grooming_paint_state as gpaint
    pst = {k: gpaint.STATS.get(k) for k in ("events", "refused_strokes", "enters", "exits")}
    pst.update(strokes=gpaint.STATS["strokes"][-1:], errors=gpaint.STATS["errors"][-2:], state=S.get("paint_state"))
    check("p06_paint_stroke_on_effect_mask", painting and len(lab) == 1 and float(np.max(cov)) > 0 and
          S["c"].paint_layer_id is None, painting=painting, new_undo=lab, covered=int((np.asarray(cov) > 0).sum()),
          paint=pst, root_px=root, selected=[n.path() for n in hou.selectedNodes()])
    yield from g_click(row_point("effect", eid, "name"), settle=900)
    yield from g_click(widget_global(ui()._fx_tools["mask"]), settle=500)
    yield from g_menu_pick("Fill mask", settle=1500)
    fid = S["c"].selection[1][0]
    FX["fill"] = fid
    combo = props_widgets("_Combo", lambda w: w.findData("multiply") >= 0)[0]
    before = undo_labels()
    yield from g_combo_pick(combo, "Multiply", settle=1500)
    check("p06_fill_blend_one_step", data().mask(fid).mode == "multiply" and len(new_labels(before)) == 1,
          new_undo=new_labels(before))
    panel_shot("p06_fill")


@step("full", "scale")
def p07_params():
    eid = FX["curl"]
    yield from g_click(row_point("effect", eid, "name"), settle=900)
    sl = param_row("Turns").slider
    ui()._scroll.ensureWidgetVisible(sl)
    pump(3)
    x0, x1 = slider_point(sl), slider_point(sl, 0.45)
    before = undo_labels()
    yield from g_drag(line(x0, x1, 14), settle=1800)
    turns = eff(eid).params["turns_per_cm"]
    lab = new_labels(before)
    warn = next(r["warn"] for r in S["c"].effect_rows(data()) if r["id"] == eid)
    check("p07_turns_drag_one_step_and_warns", turns > 0.3 and len(lab) == 1 and "Dense curl" in warn, turns=turns,
          new_undo=lab)
    seed = param_row("Seed")
    ui()._scroll.ensureWidgetVisible(seed)
    pump(3)
    before = undo_labels()
    yield from g_click(widget_global(seed.field), settle=300)
    yield from g_key("a", mods=("ctrl",), settle=150)
    ri.type_text("7")
    yield from g_key("enter", settle=1500)
    check("p07_seed_typed_one_step", eff(eid).seed == 7 and len(new_labels(before)) == 1, seed=eff(eid).seed,
          new_undo=new_labels(before))
    panel_shot("p07_params")


@step("full", "scale")
def p08_influence():
    eid = FX["curl"]
    yield from g_click(row_point("effect", eid, "name"), settle=900)
    ramp = props_widgets("_Ramp")[0]
    ui()._scroll.ensureWidgetVisible(ramp)
    pump(3)
    before = undo_labels()
    yield from g_click(widget_global(ramp, 0.5, 0.75), settle=1500)
    r1 = eff(eid).ramp
    check("p08_ramp_click_adds_key_one_step", r1 is not None and len(r1["keys"]) == 3 and
          len(new_labels(before)) == 1, ramp=r1, new_undo=new_labels(before))
    scope = props_widgets("_Combo", lambda w: w.findText("All locks") >= 0)[0]
    ui()._scroll.ensureWidgetVisible(scope)
    pump(3)
    before = undo_labels()
    yield from g_combo_pick(scope, "All locks", settle=1500)
    check("p08_scope_one_step", eff(eid).scope == "all" and len(new_labels(before)) == 1,
          new_undo=new_labels(before))
    if not S["config"].SHOW_INFLUENCE:      # Color by influence is hidden until v0.3.1 (the user, 2026-12-04)
        log("p08_color_by_influence_skipped", why="config.SHOW_INFLUENCE is off")
    else:
        before = undo_labels()
        yield from g_menubar_pick("Display", "Color by", settle=500)
        yield from g_menu_pick("Influence", settle=1500)
        shown = S["c"].influence_id
        yield from g_menubar_pick("Display", "Color by", settle=500)
        yield from g_menu_pick("Lock", settle=1500)
        check("p08_color_by_influence_view_state", shown == eid and S["c"].influence_id is None and
              new_labels(before) == [], shown=shown, message=ui().message(), new_undo=new_labels(before))
    panel_shot("p08_influence")


@step("full", "scale")
def p09_section():
    yield from ensure_guide()
    yield from g_click(row_point("effect", config_id("section"), "name"), settle=1200)
    rows = []

    def setting():
        g = data().group(group_id())
        return g.overrides.get("section") if g else None

    before = undo_labels()
    yield from props_click(lambda b: b.accessibleName() == "Star", settle=1600)
    rows.append({"what": "star", "new_undo": new_labels(before), "setting": setting()})
    before = undo_labels()
    yield from props_click(lambda b: b.toolTip().startswith("Add a key"), settle=1600)
    rows.append({"what": "plus key", "new_undo": new_labels(before), "setting": setting()})
    strip = props_widgets("_KeyStrip")[0]
    if len(strip.keys) < 2:
        check("p09_plus_key_added", False, rows=rows, keys=len(strip.keys))
        return
    a = strip.mapToGlobal(QtCore.QPoint(int(strip._x(strip.keys[1]["u"])), strip.height() // 2 - 6))
    before = undo_labels()
    yield from g_drag(line((float(a.x()), float(a.y())), (float(a.x()) - 40, float(a.y())), 10), settle=1600)
    rows.append({"what": "drag key", "new_undo": new_labels(before), "setting": setting()})
    before = undo_labels()
    yield from props_click(lambda b: b.accessibleName() == "Drawn", settle=1800)
    rows.append({"what": "drawn", "new_undo": new_labels(before), "setting": setting(),
                 "outlines": len(data().sections)})
    ed = props_widgets("_Outline")[0]
    ui()._scroll.ensureWidgetVisible(ed)
    pump(3)
    pts = [list(p) for p in ed.points]
    p0 = ed.mapToGlobal(ed._to_px(pts[0]).toPoint())
    before = undo_labels()
    yield from g_drag(line((float(p0.x()), float(p0.y())), (float(p0.x()) + 10, float(p0.y()) - 6), 8), settle=1600)
    after = data().sections[-1].points if data().sections else None
    rows.append({"what": "outline point", "new_undo": new_labels(before),
                 "moved": after is not None and after[0] != pts[0]})
    ed = props_widgets("_Outline")[0]
    c = ed.mapToGlobal(ed.rect().center())
    p2 = ed.mapToGlobal(ed._to_px(ed.points[4]).toPoint())
    beyond = (float(c.x()) + (float(c.x()) - float(p2.x())) * 0.6, float(c.y()) + (float(c.y()) - float(p2.y())) * 0.6)
    before = undo_labels()
    yield from g_drag(line((float(p2.x()), float(p2.y())), beyond, 12), settle=1600)
    rows.append({"what": "through the centre", "new_undo": new_labels(before), "message": ui().message()})
    before = undo_labels()
    yield from props_click(lambda b: b.text().strip() == "Override mesh", settle=1600)
    rows.append({"what": "override", "new_undo": new_labels(before),
                 "override": (setting() or {}).get("override_mesh")})
    panel_shot("p09_section")
    before = undo_labels()
    yield from props_click(lambda b: b.text().strip() == "Reset", settle=1600)
    rows.append({"what": "reset", "new_undo": new_labels(before), "setting": setting()})
    one = [len(r["new_undo"]) == 1 for r in rows]
    ok = (one[0] and rows[0]["setting"]["keys"][0]["shape"] == "star" and one[1] and
          len(rows[1]["setting"]["keys"]) == 2 and one[2] and one[3] and rows[3]["outlines"] >= 1 and one[4] and
          rows[4]["moved"] and rows[5]["new_undo"] == [] and one[6] and rows[6]["override"] is True and one[7] and
          rows[7]["setting"] is None)
    check("p09_section_one_step_each_and_refusal", ok, rows=rows)


@step("full", "scale")
def p10_lock_properties():
    yield from _ensure_kink()
    yield from ensure_tab(0)
    lid = S["ID"]["hair_back_04"]
    yield from g_click(tree_row("locks", lid), settle=1200)
    here = (ui()._props or {}).get("effects_here") or []
    srow = (ui()._props or {}).get("section_row")
    panel_shot("p10_lock")
    tabs = ui()._props_tabs     # A5 look B: "Effects on this lock" is the Effects folder tab
    if tabs is not None and not tabs.buttons["effects"].isChecked():
        yield from g_click(widget_global(tabs.buttons["effects"]), settle=700)
    name = eff(FX["kink"]).name
    target = props_button(lambda b: b.text().strip() == name)
    ui()._scroll.ensureWidgetVisible(target)
    pump(3)
    yield from g_click(widget_global(target), settle=1400)
    check("p10_effects_on_this_lock_opens_the_effect", bool(here) and srow is not None and
          ui()._stack_cell == "guide" and S["c"].selection == ("effect", (FX["kink"],)) and
          S["c"].reach_from == ("locks", (lid,)), here=[(r["name"], r["why"]) for r in here], section=srow,
          selection=S["c"].selection, reach=S["c"].reach_from)


@step("full", "scale")
def p10b_look_b():
    """A5 look B (t128): Houdini's theme on the panel, the folder tabs (one page, remembered), the checkboxes (one
    undo step each), the lock row's strands and grows icon, tight mode under 320 px of layout width."""
    from tools.fx.grooming import theme_tokens as TT
    from tools.fx.grooming import ui as U
    yield from ensure_tab(0)
    lid = S["ID"]["hair_back_04"]
    yield from g_click(tree_row("locks", lid), settle=1000)
    tokens = TT.current()
    pal = TT.palette(tokens) if tokens else {}
    check("p10b_theme_from_houdini", bool(tokens) and U.BG_APP == pal.get("BG_APP") and
          "Source Sans Pro" in ui().styleSheet(), roles=TT.read_pluto(), bg=U.BG_APP)
    tabs = ui()._props_tabs
    seen = {}
    where = {}
    for key in ("measured", "effects", "settings"):   # v14 (t174): no Advanced tab; Effects is a tab of its own
        b = ui()._props_tabs.buttons[key]
        ui()._scroll.ensureWidgetVisible(b)     # wrapped on two lines at UI 1.5, the tabs can sit under the pane
        pump(3)
        b = ui()._props_tabs.buttons[key]
        where[key] = {"at": widget_global(b), "child": getattr(QtWidgets.QApplication.widgetAt(
            *[int(v) for v in widget_global(b)]), "text", lambda: "")(), "hscroll": ui()._scroll.horizontalScrollBar().value()}
        yield from g_click(widget_global(b), settle=600)
        seen[key] = [k for k, w in ui()._props_pages.items() if w.isVisible()]
    pref = U.load_prefs().get(U.PREF_PROPS_TAB)
    check("p10b_folder_tabs_one_page_remembered", tabs is not None and all(v == [k] for k, v in seen.items()) and
          pref == "settings" and "props_tab" not in S["node"].parm("groom_data").unexpandedString(),
          seen=seen, pref=pref, where=where)
    rows = []
    for _ in range(2):
        box = next(b for b in ui()._props_widget.findChildren(QtWidgets.QCheckBox)
                   if b.text().strip() in ("Hidden", "Hide this lock") and b.isVisible())   # v14's words
        before = undo_labels()
        yield from g_click(widget_global(box), settle=1200)
        rows.append({"visible": data().lock(lid).visible, "new_undo": new_labels(before)})
    check("p10b_hidden_checkbox_one_step_each", [r["visible"] for r in rows] == [False, True] and
          all(len(r["new_undo"]) == 1 for r in rows), rows=rows)
    row = ui()._rows[("locks", lid)].data(U.COL_NAME, U.ROLE_ROW)
    parts = U._RowDelegate.parts(row)
    check("p10b_row_strands_and_grows", row.get("strands") is not None and parts[0][0] == f"{row['strands']:,}" and
          U._RowDelegate.grows(row) is True, strands=row.get("strands"), parts=parts)
    panel_shot("p10b_look_b")
    pane = next(t for t in hou.ui.paneTabs() if t.type() == hou.paneTabType.PythonPanel).pane()
    frac, mw_w = pane.getSplitFraction(), hou.qt.mainWindow().width()
    pane.setSplitFraction(int(280 * ui().z.scale / U.UI_SIZES.get(ui()._ui_size, 1.0)) / float(mw_w))   # docked
    pump(8)
    yield 800
    yield from g_click(tree_row("locks", lid), settle=800)
    tight = (ui()._tight, ui()._more_action.isVisible(), ui()._tree.indentation())
    panel_shot("p10b_tight")
    pane.setSplitFraction(frac)
    pump(8)
    yield 800
    wide_px = U.TIGHT_PX * ui().z.scale / U.UI_SIZES.get(ui()._ui_size, 1.0)   # at UI 1.5 the 398 px pane stays tight
    check("p10b_tight_under_320", tight[0] is True and tight[1] and tight[2] == ui().z.px(U.TIGHT_INDENT) and
          ui()._tight == (ui().width() < wide_px), tight=tight, width_after=ui().width(), tight_after=ui()._tight)


@step("full", "scale")
def p11_narrow_edit_points():
    """A5: Edit points runs from the Tools menu (the Tool bar is never shown); while it runs the Guide stack keeps
    room for its rows in the tree."""
    lid = S["ID"]["hair_back_04"]
    yield from g_click(tree_row("locks", lid), settle=1000)
    yield from g_menubar_pick("Tools", "Edit points", settle=1800)
    tool = S["pk"].STATE.tool
    yield from ensure_guide(("locks", lid))
    pump(4)
    t = ui()._tree
    view = t.viewport()
    ST = st_mod()
    U = U_mod()
    seen = []
    for key, item in ui()._rows.items():
        row = item.data(U.COL_NAME, U.ROLE_ROW) or {}
        if not ST.is_stack(row):
            continue
        r = t.visualItemRect(item)
        if r.isValid() and r.top() >= 0 and r.bottom() <= view.height():
            seen.append(key)
    panel_shot("p11_narrow")
    check("p11_tool_bar_folds_and_the_stack_has_room", tool == "points" and not ui()._tool_bar.isVisible() and
          len(seen) >= 7, tool=tool, narrow=ui()._narrow, rows_seen=len(seen), panel_px=ui().width())
    yield from leave_tool()


@step("full", "scale")
def p12_keys_in_stack():
    yield from _ensure_kink()
    eid = FX["kink"]
    yield from ensure_guide()
    yield from g_click(row_point("effect", eid, "name"), settle=900)
    before = undo_labels()
    yield from g_key("f2", settle=500)
    ri.type_text("kinkb2")      # no w / s / f / r / x / j: this PC types through Vietnamese Telex ("wavy" became "ưavy")
    yield from g_key("enter", settle=1500)
    rename = (eff(eid).name, new_labels(before))
    yield from g_click(row_point("effect", config_id("clump"), "name"), settle=900)
    before = undo_labels()
    yield from g_key("delete", settle=1200)
    base = (eff(config_id("clump")) is not None, new_labels(before), ui().message())
    yield from g_click(row_point("effect", eid, "name"), settle=900)
    before = undo_labels()
    yield from g_key("delete", settle=1500)
    gone = (eff(eid) is None, new_labels(before))
    check("p12_f2_and_del", rename[0] == "kinkb2" and len(rename[1]) == 1 and base[0] and base[1] == [] and
          "base effect" in base[2] and gone[0] and len(gone[1]) == 1, rename=rename, base=base, gone=gone)


# ------------------------------------------------------------------------------------------- 14-18 Section mode
def _hud():
    return dict(S["gps"].STATS.get("hud") or {})


def _scale():
    return S["gps"]._ui_scale()


def _ring_hit(lid, k):
    M, _size = st()._matrix()
    rings = st()._ring_geometry(M)
    if (lid, k) not in rings:
        return None
    ring, _t = rings[(lid, k)]
    s, _w, _z = S["pv"].project(ring, M)
    c = S["pv"].project([handles(lid)[k]], M)[0][0]
    far = int(np.argmax(np.hypot(*(s - c).T)))       # the ring's point farthest from its disc (edge-on: the ends)
    return st()._edit_hit(M, tuple(map(float, s[far])))


def _where():
    return {"tool": S["pk"].STATE.tool, "step": S["pk"].STATE.step, "mode": S["pk"].STATE.mode,
            "state": viewer().currentState(), "running": st() is not None,
            "picks": repr(picks()), "menu": S["gps"].STATS.get("menu", [])[-3:]}


@step("full", "scale")
def s14_u_mode():
    B = S["B"]
    trail = []
    yield from _edit_one(B)
    trail.append(("edit_one", _where()))
    yield from _pick_handles(B, [2])
    yield 600
    trail.append(("picked", _where()))
    yield from g_move(empty_spot())
    yield from g_key("u", settle=1200)
    trail.append(("u", _where()))
    sec = S["pk"].STATE.mode == "section"
    hud = _hud()
    hidden = st() is not None and st().handle is not None and not st().handle.isEnabled()
    ring = _ring_hit(B, 2) if st() is not None else None
    # W1: the strip is built but never shown (`ui_spine.show_tools` returns early with the menu bar), so its Section
    # cell is never checked; the panel's Tools menu reads `_tool_state`
    cell = bool((getattr(ui(), "_tool_state", None) or ((), {}))[1].get("section_mode"))
    shot("s14_section")
    panel_shot("s14_section")
    for k in ("w", "w", "m"):
        yield from g_key(k, settle=600)
        trail.append((k, _where()))
    still = S["pk"].STATE.mode == "section"
    yield from g_key("t", settle=1200)
    trail.append(("t", _where()))
    back = S["pk"].STATE.mode
    shown = st() is not None and st().handle is not None and st().handle.isEnabled() and st().handle.visible()
    ring_t = _ring_hit(B, 2) if st() is not None else None
    hud_t = _hud()
    S["s14_trail"] = trail
    log("s14_trail", trail=trail)
    shot("s14_back_to_t")
    check("s14_u_section_hides_handle_t_back", sec and "falloff" in hud and hud.get("mode") == "Section" and hidden
          and ring is not None and ring[0] in ("ring", "grip") and cell and still and back == "move" and shown and
          (ring_t is None or ring_t[0] == "handle") and "falloff" not in hud_t,
          hud=hud, hidden=hidden, ring=repr(ring), cell=cell, still=still, back=back, shown=shown,
          ring_t=repr(ring_t), hud_t=hud_t, keys=S["gps"].STATS.get("keys", [])[-12:], trail=trail)
    for key, mode in (("r", "rotate"), ("e", "scale")):
        yield from g_key("u", settle=900)
        yield from g_key(key, settle=900)
        check(f"s14_{key}_leaves_section", S["pk"].STATE.mode == mode and st() is not None, mode=S["pk"].STATE.mode,
              where=_where())
    # no handle picked: U then T must stay in Edit points (a hidden handle let Houdini's T start its transform tool)
    yield from g_click(empty_spot(), settle=900)
    yield from g_key("u", settle=900)
    parked = S["gps"].STATS.get("handle_parked")
    yield from g_key("t", settle=1200)
    yield from g_key("t", settle=1200)      # T again, in Move with nothing picked (v0.2b: Houdini's transform tool)
    check("s14_t_with_no_picks_stays_in_edit_points", S["pk"].STATE.tool == "points" and st() is not None and
          S["pk"].STATE.mode == "move" and viewer().currentState() == S["gps"].STATE, where=_where(), parked=parked)


def _sdrag(dx_px, mods=(), mid_mods=(), probe=None):
    a = empty_spot()
    pts = line(a, (a[0] + dx_px, a[1]), 20)
    yield from g_move(pts[0])
    yield 120
    for m in mods:
        ri.key_down(m)
        yield 40
    ri.button(True)
    yield 80
    for i, p in enumerate(pts[1:], 1):
        if i == len(pts) // 3:
            for m in mid_mods:
                ri.key_down(m)
                yield 60
        ri.move(*p)
        yield 20
        if probe is not None and i == len(pts) - 3:
            probe["tip"] = QtWidgets.QToolTip.text() if QtWidgets.QToolTip.isVisible() else ""
            probe["hud"] = _hud()
            cur = (st().cur or {}) if st() is not None else {}
            probe["cur"] = {k: v for k, v in cur.items() if k in ("kind", "which", "value")}
    yield 100
    ri.button(False)
    yield 60
    for m in reversed(tuple(mods) + tuple(mid_mods)):
        ri.key_up(m)
        yield 25
    yield 1500


@step("full", "scale")
def s15_drag_anywhere():
    B = S["B"]
    yield from _ensure_edit(B)          # the API part: s14 (U, real keys) is the real part's
    yield from _pick_handles(B, [2])
    yield from g_move(empty_spot())
    if API:     # U is read by Houdini's own key handling, which a Qt event does not reach (as T / R / E)
        st().set_handle_mode("section")
        yield 900
    else:
        yield from g_key("u", settle=900)
    t0 = tilts_deg(B)
    before = undo_labels()
    probe = {}
    yield from _sdrag(70 * _scale(), probe=probe)
    t1 = tilts_deg(B)
    lab = new_labels(before)
    d = t1[2] - t0[2]
    # v0.3 note 8 (0907651): the tilt's sign follows the view, so a drag to the right may turn either way; the tip
    # names the sign the drag writes
    tip_sign = -1.0 if "Tilt -" in probe.get("tip", "") else 1.0
    check("s15_drag_tilts_35_one_step", abs(d * tip_sign - 35) <= 1.0 and lab == [S["config"].UNDO_SPINE["tilt"]] and
          "Tilt" in probe.get("tip", "") and probe.get("cur", {}).get("kind") == "sdrag",
          delta_deg=d, new_undo=lab, probe=probe, others=[round(x - y, 3) for x, y in zip(t1, t0)])
    shot("s15_tilted")
    t0 = tilts_deg(B)
    before = undo_labels()
    yield from _sdrag(80 * _scale(), mid_mods=("ctrl",))
    d = tilts_deg(B)[2] - t0[2]
    check("s15_ctrl_snaps_15", abs(d) > 5 and abs(d / 15.0 - round(d / 15.0)) < 1e-3 and len(new_labels(before)) == 1,
          delta_deg=d, new_undo=new_labels(before))
    tb = tilts_deg(B)
    before = undo_labels()
    yield from g_click(empty_spot(), settle=900)
    check("s15_click_empty_no_tilt", tilts_deg(B) == tb and not picks().handles.get(B),
          new_undo=new_labels(before), picks=repr(picks()))


@step("full", "scale")
def s16_width_thickness():
    B = S["B"]
    yield from _pick_handles(B, [2])
    if S["pk"].STATE.mode != "section":     # run without s15 (the real-input entry): Section mode first
        yield from g_move(empty_spot())
        yield from g_key("u", settle=900)
    w0, th0 = widths(B, "width"), widths(B, "thick")
    before = undo_labels()
    yield from _sdrag(200 * _scale(), mods=("shift",))
    w1 = widths(B, "width")
    lab_w = new_labels(before)
    before = undo_labels()
    yield from _sdrag(-200 * _scale(), mods=("ctrl", "shift"))
    th1 = widths(B, "thick")
    lab_t = new_labels(before)

    def get(v, k):
        return v[k] if k < len(v) else 1.0
    check("s16_shift_width_x2_ctrl_shift_thick_half", abs(get(w1, 2) / get(w0, 2) - 2.0) < 0.06 and
          abs(get(th1, 2) / get(th0, 2) - 0.5) < 0.02 and lab_w == [S["config"].UNDO_SPINE["width"]] and
          lab_t == [S["config"].UNDO_SPINE["thick"]], width=[w0, w1], thick=[th0, th1], new_undo=[lab_w, lab_t])
    shot("s16_section")


@step("full", "scale")
def s17_falloff():
    B = S["B"]
    yield from _pick_handles(B, [2])
    yield from g_move(empty_spot())
    fo0 = S["pk"].STATE.falloff
    m0 = len(S["gps"].STATS.get("menu", []))
    yield from g_key("bracketright", settle=600)
    yield from g_key("bracketright", settle=900)
    # UniKey's Telex (on on the user's machine) rewrites ] to "ư" before Houdini sees it (tools/fx/grooming/
    # CLAUDE.md: "do not map those letters back"): the keys then do nothing, which is the IME, not the tool. The menu
    # items the keys are bound to are chosen then (`onMenuAction`, how a GUI test picks a menu item), and it is said
    telex = S["pk"].STATE.falloff == fo0 and any(k[1] in ("ư", "ơ") for k in S["gps"].STATS["keys"][-6:])
    if telex:
        for _ in range(2):
            st().onMenuAction({"menu_item": "falloff_more"})
            yield 500
    fo = S["pk"].STATE.falloff
    hud = _hud()
    t0 = tilts_deg(B)
    before = undo_labels()
    yield from _sdrag(60 * _scale())
    t1 = tilts_deg(B)
    d = [round(x - y, 2) for x, y in zip(t1, t0)]
    lab = new_labels(before)
    yield from g_key("bracketleft", settle=600)
    yield from g_key("bracketleft", settle=900)
    if telex and S["pk"].STATE.falloff:
        for _ in range(2):
            st().onMenuAction({"menu_item": "falloff_less"})
            yield 500
    want = {2: 30.0, 1: 20.0, 3: 20.0, 0: 10.0, 4: 10.0}
    sign = -1.0 if len(d) > 2 and d[2] < 0 else 1.0     # note 8: the view decides the tilt's sign (s15)
    ok = fo == 2 and hud.get("falloff") == "2 handles each side" and len(lab) == 1 and \
        all(abs(d[k] * sign - v) <= 1.0 for k, v in want.items() if k < len(d)) and S["pk"].STATE.falloff == 0
    check("s17_falloff_neighbours_one_step", ok, falloff=fo, hud=hud, delta=d, new_undo=lab,
          keys=S["gps"].STATS["keys"][-12:], menu=S["gps"].STATS.get("menu", [])[-8:], fo0=fo0,
          menu_new=S["gps"].STATS.get("menu", [])[m0:], keys_rewritten_by_telex_menu_used=telex,
          telex_on=any(k[1] in ("ư", "ơ") for k in S["gps"].STATS["keys"][-12:]),
          drags=S["gps"].STATS.get("drags", [])[-2:])


@step("full", "scale")
def s18_unpicked_and_esc():
    B = S["B"]
    S["pk"].update(falloff=0)       # not what s18 checks (UniKey's Telex can leave s17's [ / ] unapplied)
    yield from _pick_handles(B, [2])
    k = 4 if count(B) > 4 else 1
    t0 = tilts_deg(B)
    before = undo_labels()
    a = to_global(handles(B)[k])
    yield from g_drag(line(a, (a[0] + 60 * _scale(), a[1]), 18), ms=20, settle=1600)
    t1 = tilts_deg(B)
    lab = new_labels(before)
    # note 8: the view gives the sign; what the artist sees is the drag's tip ("Tilt -30 deg"), recorded as `signs`
    last = (S["gps"].STATS.get("drags") or [{}])[-1]
    sign = float((last.get("signs") or {}).get(f"{B},{k}", 1.0))
    check("s18_drag_from_unpicked_picks_and_tilts_one_step", sorted(picks().handles.get(B, [])) == [k] and
          abs((t1[k] - t0[k]) - 30 * sign) <= 1.0 and abs(t1[2] - t0[2]) < 1e-6 and lab == [S["config"].UNDO_SPINE["tilt"]],
          picks=repr(picks()), delta=[round(x - y, 2) for x, y in zip(t1, t0)], new_undo=lab)
    snap = _snap([B])
    e = empty_spot()
    yield from _drag_with_esc(line(e, (e[0] + 80 * _scale(), e[1]), 20), 10)
    check("s18_esc_mid_drag_writes_nothing", _snap([B])["data"] == snap["data"] and undo_labels() == snap["undo"],
          before_esc=S.get("b6_before_esc"), after_esc=S.get("b6_after_esc"), last=S["gps"].STATS["drags"][-1:])
    yield from g_key("t", settle=600)


@step("full", "scale")
def p13_save_reopen():
    yield from leave_tool()
    yield from ensure_tab(1)
    if not S["c"].solo_ids:
        yield from g_click(row_point("effect", FX["curl"], "eye"), mods=("alt",), settle=1200)   # A5: Alt+click eye
    before = data()
    keep = (json.dumps([vars(x) for x in before.effects], default=str), len(before.sections),
            sorted((m.id, m.kind) for m in before.masks))
    path = OUT + "/t110_saved.hiplc"
    hou.hipFile.save(path)
    hou.hipFile.clear(suppress_save_prompt=True)
    pump(6)
    yield 1500
    hou.hipFile.load(path, suppress_save_prompt=True, ignore_load_warnings=True)
    pump(6)
    yield 2500
    node = S["ga"].find_nodes()[0]
    S["node"] = node
    if S["c"].node is None or S["c"].node.path() != node.path():
        S["c"].set_node(node)
    after = S["ga"].read_data(node)
    got = (json.dumps([vars(x) for x in after.effects], default=str), len(after.sections),
           sorted((m.id, m.kind) for m in after.masks))
    solo = node.parm("fx_solo").unexpandedString() if node.parm("fx_solo") else None
    check("p13_save_reopen_keeps_stack_not_solo", got == keep and not (solo or "").strip(), solo=solo,
          effects=len(after.effects), sections=got[1], masks=got[2])
    panel_shot("p13_reopened")


@step("full", "scale")
def z_done():
    ri.release_all()
    gps = S.get("gps")
    if gps is not None:
        RES["gps_errors"] = gps.STATS["errors"][-10:]
        RES["gps_mouse_ms_max"] = max(gps.STATS.get("mouse_ms") or [0.0])
        RES["gps_mouse_ms_p50"] = float(np.median(gps.STATS.get("mouse_ms") or [0.0]))
        RES["gps_keys"] = gps.STATS.get("keys", [])[-40:]
        RES["gps_esc"] = gps.STATS.get("esc")
    RES["writes"] = WRITES[-300:]
    RES["input_events"] = len(ri.LOG)
    RES["keys_real"] = {"total": len(KEYLOG), "spontaneous": sum(1 for k in KEYLOG if k["spont"])}
    RES["total_s"] = round(time.perf_counter() - T0, 1)
    RES["passed"] = sum(1 for c in RES["checks"].values() if c["ok"])
    RES["failed"] = [n for n, c in RES["checks"].items() if not c["ok"]]
    with open(OUT + "/keylog.json", "w", encoding="utf-8") as fh:
        json.dump(KEYLOG, fh, default=str)
    save()
    log("DONE")
    print("DONE", flush=True)
    return
    yield


run_steps()
