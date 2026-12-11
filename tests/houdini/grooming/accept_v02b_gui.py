"""Acceptance of MONO Grooming v0.2b in GUI Houdini: Edit points (the node's own state, Houdini's xform handle,
mockup A of t90), Draw lock and the panel, with REAL input (Win32 SendInput, `real_input.py`; t96).

    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<Helen scene.hiplc> ACCEPT_OUT=<out dir> ACCEPT_RUN=full|scale
        [ACCEPT_STEPS=k1_enter_over_viewport,...] [ACCEPT_DRY=1: nothing sent, the setup only]
    set HOUDINI_UISCALE=100 (full, scale) or 150 (scale)
    houdini.exe -foreground accept_v02b_gui.py

REAL INPUT TAKES THE USER'S MOUSE AND KEYBOARD FOCUS: run it only with the user's OK, on the SECONDARY monitor, one GUI
Houdini at a time across sessions (gui.lock), on its own HOUDINI_USER_PREF_DIR, and kill only the process you started.
A key or a press goes only while Houdini's window is the foreground window and the window under the cursor is ours;
the run stops when the cursor is moved by someone else (`real_input.Abort`). Posted or sent Qt events skip Houdini's
own hotkey and handle paths (t90 / t91: R + drag passed with posted keys and failed with real ones), so they are not
used. File > New is `hipFile.clear` (its menu opens a modal save prompt).

The panel is the real one, docked in the MONO_Grooming desktop at 400 px (at UI 1.5 its minimum, ~570 px). Pictures:
flipbooks, `grabFramebuffer()` of the GL widget, `QWidget.grab()` of the panel; never a screen grab. Writes
<out>/accept_gui.json ({checks: {name: {ok, facts}}}, passed, failed), <out>/accept_gui_log.jsonl ending with DONE,
<out>/keylog.json (every key Qt delivered: spontaneous = real) and <out>/shots/.

The "Done when" lines it owns (docs/plans/grooming_v0_2.md v0.2b): g1b (a dragged root on the skin), k1 (Edit points,
Draw lock and Paint end each other; Esc, another node selected, the node deleted and File > New end the tool with no
traceback), k2 (moves, Houdini's handle modes, redraw, a lock drawn on bare skin), and the redesign's own: real keys
over the viewport and the panel (Enter, Esc, N / Shift+N, - / + / keypad, T / R / E / Y / M, D), picks with
Houdini's modifiers, box, double-click, hover and tooltip after 0.4 s, several handles, the root kept by a rotate,
the tilt ring with Ctrl, the Tilt field, Redraw then a drag, the undo walk of t90 section 3, one writer of the view
(no flicker), disc sizes 24 / 36 px at UI 1 / 1.5.

Brought up to date with v0.3 / W1 (2026-12-10, lead 105's t173): the panel's Tool bar and Edit points strip are built
but never shown, so the tools, Redraw, Tilt, Width x and Reset tilt are reached through the viewport's operation
toolbar (`bar_set`: Houdini's own UI, simulated as tools/fx/grooming/CLAUDE.md says), Draw lock and Paint by their
keys L / B, Edit points by Enter; the tilt rings and width grips take presses only in Section mode (U, `section_mode`);
the handle's pivot is the state's own after a small mouse move (`handle_settle`: since t172c nothing redraws while
the mouse is still)."""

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


def check(name, ok, **facts):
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


def g_key(name, mods=(), settle=600):
    ri.tap(name, mods)
    yield settle


def line(a, b, n=16):
    return [(a[0] + (b[0] - a[0]) * j / float(n), a[1] + (b[1] - a[1]) * j / float(n)) for j in range(n + 1)]


def quiet_spot():
    """A widget and where on it a real click does nothing but give Houdini's window the focus: the menu bar's right
    end (W1: the Tool bar this used is built but never shown; a click at a hidden widget's place landed on the panel's
    top-left and could put the keyboard focus in a field, where Esc and Ctrl+Z then went)."""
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
    """A real click on a quiet spot of the panel: Houdini's window comes to the front."""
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


# ------------------------------------------------------------------------------------------------ W1's toolbar
def bar_set(name, value, settle=1300):
    """A change in the viewport's operation toolbar (W1: the tools, Section, Redraw, Tilt, Width x, Reset tilt left the
    panel for it). That toolbar is Houdini's own UI, not Qt: no real input reaches one of its fields from here, so a
    change typed there is `_setCurrentStateParm` + the state's `onParmChangeEvent`, as tools/fx/grooming/CLAUDE.md says
    ("What GUI tests can and cannot do here"; Houdini's own call is not triggered by a script)."""
    s = st()
    text = str(S["pk"].TOOLS.index(value)) if name == "tool" else S["pk"].toolbar_text(value)
    last0 = (S["gps"].STATS.get("toolbar") or [None])[-1]
    try:
        viewer()._setCurrentStateParm(name, text)
    except Exception as e:
        log("bar_put_err", name=name, e=str(e))
    yield 50
    # t173 h4: when Houdini itself passed the change on (onParmChangeEvent, STATS "toolbar"), a second call would
    # toggle a toggle (Redraw) back off
    tail = list(S["gps"].STATS.get("toolbar", []))
    after = next((i + 1 for i in range(len(tail) - 1, -1, -1) if tail[i] is last0), 0)   # the list keeps its last 20
    passed_on = any(n == name for n, _v in tail[after:])
    S.setdefault("bar_passed_on", []).append((name, passed_on))
    if s is not None and not passed_on:
        s.onParmChangeEvent({"parm_name": name, "parm_value": value, "state_name": S["gps"].STATE})
    S.setdefault("bar_calls", []).append((name, value))
    yield settle


def num(text):
    """The first number in a field's text ("30 deg", "x1.40"), nan when there is none."""
    import re
    m = re.search(r"[-+]?\d+(?:\.\d+)?", str(text or ""))
    return float(m.group(0)) if m else float("nan")


def bar_shown(name):
    """What the toolbar shows for `name` now (the state's last write)."""
    return (getattr(st(), "toolbar_shown", None) or {}).get(name)


def handle_settle():
    """Houdini's xform handle where the picks are now. Since t172c nothing redraws while the mouse is still, so a
    deferred placement and Houdini's `onStateToHandle` wait for the viewport: a small real move over empty space (as an
    artist's mouse does), then the placement done."""
    e = empty_spot()
    yield from g_move((e[0] + 4, e[1] + 3), n=2)
    yield from g_move(e, n=2)
    for _ in range(30):
        s = st()
        if s is None or not getattr(s, "place_queued", False):
            break
        yield 50
    viewer().curViewport().draw()
    pump()
    yield 250


def section_mode(on):
    """U (real, over the viewport): Section mode, where the tilt rings and the width / depth grips show and take
    presses (v0.3 B3, the user's pick A of t110: in T / R / E they neither draw nor hit); T back to Move."""
    yield from g_move(empty_spot())
    yield 120
    if API and not on:
        # T is Houdini's handle hotkey, which a Qt event does not reach (the real entry checks it): the state's own
        # Move, as its menu does
        st().set_handle_mode("move")
        yield 700
        return
    yield from g_key("u" if on else "t", settle=700)


def tool_on_by_enter():
    """Edit points on (Select) with a real Enter over the viewport, the node selected (W1: the panel's Tool bar cell
    this used is no longer shown)."""
    S["node"].setSelected(True, clear_all_selected=True)
    yield from g_move(empty_spot())
    yield 200
    yield from g_key("enter", settle=1500)
    yield from _api_enter()
    for _ in range(12):                      # the state's shapes load a moment after Enter
        if st() is not None and getattr(st(), "smesh", None) is not None:
            break
        yield 250


TOOL_KEYS = {"l": "monofx_grooming_draw_lock", "b": "monofx_grooming_paint"}   # config/Hotkeys: Houdini's own bindings


def _ws_errors():
    try:
        from apps.houdini import grooming_workspace as gw
        return list(gw._kept().get("errors", []))
    except Exception:
        return []


def g_tool_key(letter, settle=1500):
    """L / B over the viewport: Houdini's hotkeys for the shelf tools in TOOL_KEYS. A Qt event does not reach Houdini's
    hotkey table, so an API run runs the shelf tool the key is bound to (the key itself: the real entry's L, B)."""
    if API:
        yield from g_move(empty_spot())
        tool = hou.shelves.tool(TOOL_KEYS[letter])
        exec(compile(tool.script(), TOOL_KEYS[letter], "exec"), {"hou": hou, "kwargs": {}})   # what the key runs
        yield settle
        return
    yield from g_key(letter, settle=settle)


def _api_enter():
    """API runs: when the Qt Enter did not reach Houdini's hotkey (the real entry checks that key), the node's state
    is entered as Houdini's Enter does."""
    if API and S["pk"].STATE.tool != "points":
        viewer().enterCurrentNodeState()
        yield 1500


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
    for _ in range(10):                      # a first start on a new pref dir builds the panel later
        if panels:
            break
        yield 1000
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


@step("full", "scale")
def k1_enter_over_viewport():
    """Tool off, the node selected, the cursor over the viewport: a real Enter enters the node's state = Edit points
    (Select, nothing picked)."""
    yield from g_move(empty_spot())
    yield 300
    t = now()
    yield from g_key("enter", settle=1500)
    s = stats_now()
    check("k1_enter_enters_edit_points", s["current"] == S["gps"].STATE and s["tool"] == "points" and
          s["step"] == "select", state=s, keys=keys_since(t)[:8], panel_tool=S["c"].tool)
    shot("k1_entered")
    panel_shot("k1_entered")


@step("full", "scale")
def m1_hover():
    """Hover over a lock's hair: the white outline at once, the tooltip after 0.4 s without moving."""
    A = S["A"]
    if S["pk"].STATE.tool != "points":      # the API entry: k1's Enter is the real entry's
        yield from tool_on_by_enter()
    yield from g_move(mid_hair(A), n=8)
    t_last = time.perf_counter()
    seen = {"hover_at": None, "tip_at": None}
    for _ in range(40):
        yield 25
        dt = time.perf_counter() - t_last
        if seen["hover_at"] is None and st() is not None and st().hover == ("lock", A):
            seen["hover_at"] = dt
        if seen["tip_at"] is None and QtWidgets.QToolTip.isVisible():
            seen["tip_at"] = dt
            seen["tip"] = QtWidgets.QToolTip.text()
            break
    shot("m1_hover")
    check("m1_hover_outline_at_once", seen["hover_at"] is not None and seen["hover_at"] < 0.15, **seen)
    check("m1_tooltip_after_0_4s", seen["tip_at"] is not None and 0.38 <= seen["tip_at"] <= 0.75 and
          A_NAME in (seen.get("tip") or ""), **seen)


@step("full", "scale")
def m2_click_picks():
    """Click, Shift, Ctrl, Ctrl+Shift click on hair in Select: Houdini's modifiers; a plain click on empty space
    picks nothing; each change one undo step "Pick locks"."""
    A, B = S["A"], S["B"]
    lab_pick = S["config"].UNDO_PICK["locks"]
    rows = []
    for name, lid, mods, want in (("click A", A, (), [A]), ("shift B", B, ("shift",), [A, B]),
                                  ("ctrl A", A, ("ctrl",), [B]), ("ctrl+shift B", B, ("ctrl", "shift"), []),
                                  ("ctrl+shift A", A, ("ctrl", "shift"), [A]), ("empty", None, (), []),
                                  ("click A again", A, (), [A])):
        before = undo_labels()
        gp = mid_hair(lid) if lid is not None else empty_spot()
        yield from g_click(gp, mods=mods, settle=650)
        got = picks().locks
        lab = new_labels(before)
        rows.append({"what": name, "picks": got, "want": want, "new_undo": lab, "ok": sorted(got) == sorted(want)
                     and lab == [lab_pick], "click": S["gps"].STATS["clicks"][-1:]})
        if name == "shift B":
            shot("m2_shift_two")
    check("m2_click_modifiers", all(r["ok"] for r in rows), rows=rows)
    panel_shot("m2_picked_A")
    check("m2_panel_follows", S["c"].selection == ("locks", (A,)), sel=S["c"].selection)


@step("full")
def m3_box_select():
    """A drag over the three locks in Select: a box picks every lock whose spine it crosses."""
    A, B, C = S["A"], S["B"], S["C"]
    M, size = st()._matrix()
    pts = np.concatenate([S["pv"].project(st().spines[i]["P"], M)[0] for i in (A, B, C)])
    lo, hi = pts.min(0), pts.max(0)
    a = vp_to_global(lo[0] - 30, lo[1] + (hi[1] - lo[1]) * 0.45)
    b = vp_to_global(hi[0] + 30, lo[1] + (hi[1] - lo[1]) * 0.6)
    before = undo_labels()
    yield from g_drag(line(a, b), settle=900)
    got = sorted(picks().locks)
    shot("m3_box")
    check("m3_box_picks_locks", got == sorted([A, B, C]) and new_labels(before) == [S["config"].UNDO_PICK["locks"]],
          picks=[S["NAMES"].get(i) for i in got], new_undo=new_labels(before), drag=S["gps"].STATS["drags"][-1:])


@step("full", "scale")
def m4_double_click():
    """A real double-click on B's hair: Edit with B alone."""
    B = S["B"]
    yield from g_double(mid_hair(B), settle=1300)
    s = stats_now()
    check("m4_double_click_edits_one", s["step"] == "edit" and picks().locks == [B], state=s,
          double=S["gps"].STATS.get("double"))
    shot("m4_edit_B")
    panel_shot("m4_edit_B")


@step("full")
def m5_edit_never_picks_other():
    """In Edit a click on another lock's hair picks nothing; the message says how to edit it (the user, 2026-12-09:
    a double-click on another lock in Edit edits it, Shift as well, `points_keys.OTHER_LOCK_HINT`; it said "Esc picks
    other locks" before)."""
    A = S["A"]
    yield from _ensure_edit(S["B"])         # the API entry: m4's double-click (Edit on B) is the real entry's
    before = undo_labels()
    p0 = repr(picks())
    yield from g_click(mid_hair(A), settle=500)
    tip = QtWidgets.QToolTip.text() if QtWidgets.QToolTip.isVisible() else None
    hint = S["pk"].OTHER_LOCK_HINT
    check("m5_edit_no_other_lock", repr(picks()) == p0 and not new_labels(before) and
          hint in (S["pk"].STATE.message or "") + (tip or ""), picks=repr(picks()), msg=S["pk"].STATE.message,
          tip=tip, new_undo=new_labels(before), want=hint)
    shot("m5_other_lock_click")


@step("full", "scale")
def k2_keys_in_edit():
    """Ctrl+A / a click on empty space (B7': N / Shift+N went), - / = / + / numpad -/+ over the viewport in Edit."""
    B = S["B"]
    yield from g_move(empty_spot())
    yield 200
    rows = []
    t = now()
    yield from g_key("a", mods=("ctrl",), settle=700)
    rows.append({"key": "Ctrl+A", "picks": repr(picks()), "ok": picks().handles.get(B) == list(range(count(B)))})
    yield from g_click(empty_spot(), settle=700)
    rows.append({"key": "click empty", "picks": repr(picks()), "ok": not picks().handles.get(B)})
    n0 = count(B)
    for name, mods, d in (("equal", (), 1), ("minus", (), -1), ("equal", ("shift",), 1), ("kp_plus", (), 1),
                          ("kp_minus", (), -1), ("minus", (), -1)):
        before = undo_labels()
        c0 = count(B)
        yield from g_key(name, mods=mods, settle=1200)
        c1 = count(B)
        rows.append({"key": "+".join(mods + (name,)), "count": [c0, c1], "new_undo": new_labels(before),
                     "ok": c1 - c0 == d and new_labels(before) == [S["config"].UNDO_SPINE["handles"]]})
    check("k2_keys_ctrl_a_minus_plus", all(r["ok"] for r in rows), rows=rows, n0=n0, n_end=count(B),
          gps_keys=S["gps"].STATS["keys"][-30:],
          keys=[k for k in keys_since(t) if k["type"] == "press"][:30])
    shot("k2_keys")
    panel_shot("k2_keys")


def _pick_handles(lid, ks, settle=600):
    """Real clicks on discs: the first plain, the rest with Shift."""
    for j, k in enumerate(ks):
        yield from g_click(to_global(handles(lid)[k]), mods=() if j == 0 else ("shift",), settle=settle)


@step("full")
def m6_disc_picks_and_box():
    """Edit: click, Shift, Ctrl, Ctrl+Shift on discs; a box picks handles."""
    B = S["B"]
    rows = []
    for name, k, mods, want in (("click 2", 2, (), [2]), ("shift 3", 3, ("shift",), [2, 3]),
                                ("ctrl 2", 2, ("ctrl",), [3]), ("ctrl+shift 2", 2, ("ctrl", "shift"), [2, 3])):
        before = undo_labels()
        yield from g_click(to_global(handles(B)[k]), mods=mods, settle=600)
        got = sorted(picks().handles.get(B, []))
        rows.append({"what": name, "got": got, "want": want, "new_undo": new_labels(before),
                     "ok": got == want and new_labels(before) == [S["config"].UNDO_PICK["handles"]],
                     "clicks": S["gps"].STATS["clicks"][-1:], "drags": S["gps"].STATS["drags"][-1:],
                     "hover": repr(st().hover) if st() else None, "handle": S["gps"].STATS["handle"][-1:]})
    check("m6_disc_modifiers", all(r["ok"] for r in rows), rows=rows)
    shot("m6_two_picked")
    # a box around handles 0 and 1 (a drag from empty space beside them)
    H = handles(B)
    p0, p1 = to_global(H[0]), to_global(H[1])
    lo = (min(p0[0], p1[0]) - 25, min(p0[1], p1[1]) - 25)
    hi = (max(p0[0], p1[0]) + 25, max(p0[1], p1[1]) + 25)
    before = undo_labels()
    yield from g_drag(line(lo, hi), settle=900)
    got = sorted(picks().handles.get(B, []))
    check("m6_box_picks_handles", 0 in got and 1 in got and 2 not in got and 3 not in got and
          new_labels(before) == [S["config"].UNDO_PICK["handles"]], got=got, new_undo=new_labels(before),
          drag=S["gps"].STATS["drags"][-1:])
    shot("m6_box_handles")


def _pivot_global():
    """The handle's pivot on screen and in the world: the state's own pivot now (`pivot_world`; call `handle_settle`
    first). The last "placed" record could be the one before an undo (k3 R read the pivot of T's undone drag)."""
    s = st()
    piv = getattr(s, "pivot_world", None) if s is not None else None
    if piv is None:
        placed = [e for e in S["gps"].STATS["handle"] if "placed" in e]
        if not placed:
            raise RuntimeError("no handle pivot: the state has no pivot_world and placed no handle (state %s)"
                               % ("off" if s is None else "on"))
        piv = placed[-1]["placed"]
    piv = [float(x) for x in piv]
    w = hou.Vector3(*piv)
    vp = viewer().curViewport()
    s = vp.mapToScreen(w)
    return vp_to_global(s[0], s[1]), np.array(piv)


def _handle_drags_since(n0):
    return [e for e in S["gps"].STATS["handle"] if "mods" in e][n0:]


@step("full", "scale")
def k3_handle_modes():
    """Handles 2 and 3 of B picked; T / R / E / Y / M as real keys over the viewport, then a real drag from the
    pivot each time: Houdini's handle moves, rotates, scales both picked handles; one undo step a drag; Ctrl+Z (real)
    takes it back."""
    B = S["B"]
    yield from _ensure_edit(B)          # run alone (the real-input entry): Edit on B first
    yield from _pick_handles(B, [2, 3])
    yield 600
    rows = []
    for key in ("t", "r", "e", "y", "m"):
        yield from g_move(empty_spot())
        yield 150
        yield from g_key(key, settle=500)
        yield from handle_settle()
        (pg, piv) = _pivot_global()
        H0 = handles(B)
        before = undo_labels()
        n0 = len([e for e in S["gps"].STATS["handle"] if "mods" in e])
        a = (pg[0], pg[1])
        b = (pg[0] + 55, pg[1] - 35)
        yield from g_drag(line(a, b, 18), ms=20, settle=1300)
        H1 = handles(B)
        d = (H1 - H0) * S["unit"]
        drags = _handle_drags_since(n0)
        mods = sorted({m for e in drags for m in e.get("mods", [])})
        moved = np.linalg.norm(d, axis=1)
        P0 = (np.append(H0[[2, 3]], np.ones((2, 1)), 1) @ st().XF)[:, :3]
        P1 = (np.append(H1[[2, 3]], np.ones((2, 1)), 1) @ st().XF)[:, :3]
        r0 = np.linalg.norm(P0 - piv, axis=1)
        r1 = np.linalg.norm(P1 - piv, axis=1)
        row = {"key": key.upper(), "mods": mods, "mode": S["pk"].STATE.mode, "moved_cm": moved.round(4).tolist(),
               "same_vec_cm": float(np.linalg.norm(d[2] - d[3])), "r0": r0.round(5).tolist(),
               "r1": r1.round(5).tolist(), "new_undo": new_labels(before),
               "cooks_during": drags[-1].get("cooks") if drags else None, "events": drags[-1].get("events") if drags
               else None, "others_cm": float(max(moved[0], moved[1], *(moved[4:] if len(moved) > 4 else [0])))}
        lab_ok = len(row["new_undo"]) == 1
        if key == "t":
            row["ok"] = moved[2] > 0.05 and row["same_vec_cm"] < 1e-3 and row["others_cm"] < 1e-4 and lab_ok
        elif key == "r":
            row["ok"] = moved[2] > 0.02 and np.allclose(r0, r1, rtol=1e-3, atol=1e-6) and lab_ok
        elif key == "e":
            ratio = (r1 / np.maximum(r0, 1e-12)).tolist()
            row["ratio"] = ratio
            row["ok"] = abs(ratio[0] - 1.0) > 0.02 and abs(ratio[0] - ratio[1]) < 1e-3 and lab_ok
        else:
            row["ok"] = None          # Y / M: what they do is recorded, judged in the report
        shot(f"k3_{key}")
        # Ctrl+Z (real, over the viewport) takes the drag back
        yield from g_move(empty_spot())
        yield 150
        if row["new_undo"]:
            yield from g_key("z", mods=("ctrl",), settle=1200)
            row["undo_back_cm"] = float(np.linalg.norm(handles(B) - H0, axis=1).max()) * S["unit"]
        rows.append(row)
        log("k3_row", **row)
    yield from g_key("t", settle=400)
    check("k3_T_moves_both", rows[0]["ok"], row=rows[0])
    check("k3_R_rotates_both", rows[1]["ok"], row=rows[1])
    check("k3_E_scales_both", rows[2]["ok"], row=rows[2])
    check("k3_undo_each_back", all(r.get("undo_back_cm", 0.0) < 1e-5 for r in rows if r["new_undo"]),
          backs=[r.get("undo_back_cm") for r in rows])
    RES["k3_Y_M"] = rows[3:]


@step("full")
def k4_d_display_options():
    """D over the viewport: Houdini's Display Options opens; the tool stays as it was."""
    # its own start (t106 nit 9): one lock in Edit, so the second Esc steps back to Select whatever ran before (from
    # Select with nothing picked the Esc ends the tool, by the decided rule)
    yield from _edit_one(S["B"])
    before = {id(w) for w in app.topLevelWidgets() if w.isVisible()}
    s0 = stats_now()
    yield from g_move(empty_spot())
    yield 150
    yield from g_key("d", settle=1500)
    new = [w for w in app.topLevelWidgets() if w.isVisible() and id(w) not in before]
    titles = [w.windowTitle() for w in new]
    s1 = stats_now()
    check("k4_D_opens_display_options", any("isplay" in t for t in titles) and s1["tool"] == s0["tool"] and
          s1["step"] == s0["step"], titles=titles, before=s0, after=s1)
    # B7' (t97 nit 3, a defect): a real Esc with Display Options in front closes it; the tool stays where it was
    opts = [w for w in new if "isplay" in w.windowTitle()]
    e0, x0 = S["gps"].STATS["esc"], S["gps"].STATS.get("esc_elsewhere", 0)
    if opts:
        try:
            opts[0].activateWindow()
            opts[0].raise_()
        except Exception:
            pass
        pump(4)
        yield 400
        ri.tap("esc")
        yield 1200
    s2 = stats_now()
    still = [w for w in opts if w.isVisible()]
    # the user's call (2026-12-03): while Display Options is open, Esc closes it first and the tool stays; the next Esc
    # steps the tool back (Houdini itself leaves it open: k4n)
    check("k4_esc_closes_display_options_first", bool(opts) and not still and s2["tool"] == s0["tool"] and
          s2["step"] == s0["step"] and S["gps"].STATS["esc"] == e0, closed=bool(opts) and not still,
          esc_taken_by_tool=S["gps"].STATS["esc"] - e0,
          esc_left_to_window=S["gps"].STATS.get("esc_elsewhere", 0) - x0, before=s0, after=s2,
          active=(app.activeWindow().windowTitle() if app.activeWindow() else None))
    for w in new:
        try:
            w.close()
        except Exception:
            pass
    pump(6)
    yield 500
    yield from g_activate()
    # the next Esc steps the tool back (Edit -> Select, picks kept), then Enter edits again
    yield from g_move(empty_spot())
    yield from g_key("esc", settle=1000)
    s3 = stats_now()
    check("k4_next_esc_steps_back", s3["tool"] == "points" and s3["step"] == "select" and s3["picks"] == s0["picks"],
          before=s0, after=s3)
    yield from g_key("enter", settle=1300)


@step("full")
def h1_disc_drag_several_and_root():
    """Two picked handles: a real drag on one picked disc moves both by the same vector. Then N (all, the root among
    them): the pivot is the root, R + a drag from it keeps the root where it was."""
    B = S["B"]
    yield from _pick_handles(B, [2, 3])
    H0 = handles(B)
    before = undo_labels()
    a = to_global(H0[3])
    yield from g_drag(line(a, (a[0] + 40, a[1] - 30)), settle=1300)
    d = (handles(B) - H0) * S["unit"]
    check("h1_disc_drag_moves_both", np.linalg.norm(d[3]) > 0.05 and np.linalg.norm(d[2] - d[3]) < 1e-3 and
          len(new_labels(before)) == 1, moved_cm=np.linalg.norm(d, axis=1).round(4).tolist(),
          same_cm=float(np.linalg.norm(d[2] - d[3])), new_undo=new_labels(before))
    shot("h1_two_moved")
    yield from g_move(empty_spot())
    yield 150
    yield from g_key("a", mods=("ctrl",), settle=900)
    yield from handle_settle()
    (pg, piv) = _pivot_global()
    H0 = handles(B)
    root_w = (np.append(H0[0], 1.0) @ st().XF)[:3]
    yield from g_key("r", settle=500)
    before = undo_labels()
    yield from g_drag(line(pg, (pg[0] + 60, pg[1] + 25), 18), settle=1400)
    d = np.linalg.norm(handles(B) - H0, axis=1) * S["unit"]
    check("h1_root_pivot_rotate_keeps_root", float(np.linalg.norm(piv - root_w)) * S["unit"] < 1e-3 and d[0] < 0.01
          and d[-1] > 0.05 and len(new_labels(before)) == 1, pivot_off_cm=float(np.linalg.norm(piv - root_w)) *
          S["unit"], moved_cm=d.round(4).tolist(), new_undo=new_labels(before), mode=S["pk"].STATE.mode)
    shot("h1_root_rotate")
    yield from g_move(empty_spot())
    yield from g_key("t", settle=400)


def _ring_path(lid, k, share=1 / 6.0):
    M, _size = st()._matrix()
    ring, _tick = st()._ring_geometry(M)[(lid, k)]
    s, _w, _z = S["pv"].project(ring, M)
    c = S["pv"].project([handles(lid)[k]], M)[0][0]
    n = len(s)
    far = int(np.argmax(np.hypot(*(s - c).T)))
    return [vp_to_global(*s[(far + j) % n]) for j in range(int(n * share) + 1)]


def _dial_path(lid, k, deg=55.0, n=24):
    """A press on the ring (its point farthest from the handle on screen), then round the handle's centre by `deg`:
    the way the ring's dial reads a drag (an edge-on ring followed along its ellipse turns the dial a few degrees)."""
    p0 = _ring_path(lid, k, 0.0)[0]
    c = to_global(handles(lid)[k])
    r = math.hypot(p0[0] - c[0], p0[1] - c[1])
    a0 = math.atan2(p0[1] - c[1], p0[0] - c[0])
    return [(c[0] + r * math.cos(a0 + math.radians(deg) * j / n), c[1] + r * math.sin(a0 + math.radians(deg) * j / n))
            for j in range(n + 1)]


@step("full", "scale")
def h2_tilt_ring_ctrl():
    """One handle picked; Section mode (U: the rings show only there since v0.3 B3); its ring dragged with Ctrl held
    (real Ctrl): the tilt lands on a 15 deg step."""
    B = S["B"]
    yield from _pick_handles(B, [2])
    yield 600
    yield from section_mode(True)
    t0 = tilts_deg(B)
    before = undo_labels()
    path = _dial_path(B, 2, 55.0)
    yield from g_move(path[0], n=8)
    yield 300
    S["ring_hover"] = repr(st().hover) if st() else None
    shot("h2_ring")
    yield from g_drag(path, ms=22, settle=1500, mid_mods=("ctrl",))
    t1 = tilts_deg(B)
    dk = t1[2] - t0[2]
    last = S["gps"].STATS["tilts"][-1:]
    check("h2_ring_ctrl_snaps_15", abs(dk) > 5 and abs(dk / 15.0 - round(dk / 15.0)) < 1e-3 and
          new_labels(before) == [S["config"].UNDO_SPINE["tilt"]], delta_deg=dk, tilts=t1, new_undo=new_labels(before),
          last=last, drags=S["gps"].STATS["drags"][-2:], handle=S["gps"].STATS["handle"][-2:], path=path[:3],
          picks=repr(picks()), hover=S.get("ring_hover"), mode=S["pk"].STATE.mode)
    shot("h2_tilted")
    panel_shot("h2_tilted")
    yield from section_mode(False)


@step("full")
def h3_tilt_field():
    """The toolbar's Tilt deg field (W1: the panel's strip and its field are no longer shown): each value typed there
    sets the picked handle's tilt, one undo step, and the toolbar shows it back. Houdini's own field decides Enter / Tab
    / a click away now (no real input reaches it from a script, `bar_set`), so the v0.2b panel-field rows went."""
    B = S["B"]
    rows = []
    for text in ("30", "-10", "5"):
        before = undo_labels()
        yield from bar_set("tilt", text)
        t = tilts_deg(B)
        lab = new_labels(before)
        rows.append({"typed": text, "tilt2": t[2], "new_undo": lab, "bar": bar_shown("tilt"), "picks": repr(picks()),
                     "ok": abs(t[2] - float(text)) < 0.01 and lab == [S["config"].UNDO_SPINE["tilt"]] and
                     abs(num(bar_shown("tilt")) - float(text)) < 0.01})
    check("h3_toolbar_tilt_sets_the_handle", all(r["ok"] for r in rows), rows=rows,
          toolbar=S["gps"].STATS.get("toolbar", [])[-6:], errors=S["gps"].STATS["errors"][-2:])
    yield from _pick_handles(B, [2])


@step("full")
def h4_redraw_then_drag():
    """The toolbar's Redraw (W1: the strip's cell is no longer shown; `bar_set`) arms the next drag; a real drag on a
    disc redraws the lock (one undo step); the toggle turns off by itself."""
    B = S["B"]
    why = {"controller_redraw_before": getattr(S["c"], "redraw", None), "shown_before": bar_shown("redraw"),
           "mode_before": S["pk"].STATE.mode, "step": S["pk"].STATE.step}
    yield from bar_set("redraw", True, settle=600)
    why.update(controller_redraw_after=getattr(S["c"], "redraw", None), toolbar_calls=S["gps"].STATS.get("toolbar", [])[-3:],
               ws_errors=[e[-300:] for e in _ws_errors()[-2:]], state_errors=S["gps"].STATS["errors"][-2:],
               bar_passed_on=S.get("bar_passed_on", [])[-1:], toolbar_all=S["gps"].STATS.get("toolbar", [])[-8:])
    armed = S["pk"].STATE.held
    bar_on = bar_shown("redraw")
    H0 = handles(B)
    before = undo_labels()
    a = to_global(H0[1])
    e = to_global(H0[-1])
    mid = ((a[0] + e[0]) / 2 + 40, (a[1] + e[1]) / 2)
    pts = line(a, mid, 10) + line(mid, (e[0] + 30, e[1] + 10), 10)[1:]
    yield from g_drag(pts, ms=22, settle=1600)
    yield 900
    held = S["pk"].STATE.held
    cell = bool(bar_shown("redraw"))
    lab = new_labels(before)
    check("h4_redraw_toggle_then_drag", armed == "redraw" and bar_on and held == "" and not cell and
          lab == [S["config"].UNDO_SPINE["redraw"]], armed=armed, bar_on=bar_on, held_after=held, bar_after=cell,
          new_undo=lab, drag=S["gps"].STATS["drags"][-1:], why=why)
    shot("h4_redrawn")
    # back (real Ctrl+Z over the viewport)
    yield from g_move(empty_spot())
    yield from g_key("z", mods=("ctrl",), settle=1300)


@step("full")
def g1b_root_drag():
    """g1b: a real drag on B's root disc puts the root on the skin (the frozen IN_SCALP, a ray that misses it keeps
    the root: `missed_skin`), one "Move control points" step; Ctrl+Z takes it back."""
    B = S["B"]
    H0 = handles(B)
    a = to_global(H0[0])
    # towards the scalp's middle on screen: from the hairline outward the ray leaves the skin (it keeps the root)
    bb = S["node"].node("IN_SCALP").geometry().boundingBox()
    m = to_global(np.array(tuple(bb.center())))
    d = np.array([m[0] - a[0], m[1] - a[1]])
    d = d / max(float(np.linalg.norm(d)), 1e-9) * 20.0
    before = undo_labels()
    yield from g_drag(line(a, (a[0] + d[0], a[1] + d[1]), 12), settle=1400)
    H1 = handles(B)
    scalp = S["node"].node("IN_SCALP").geometry()
    off = float(scalp.nearestPrim(hou.Vector3(*map(float, H1[0])))[3]) * S["unit"]
    moved = float(np.linalg.norm(H1[0] - H0[0])) * S["unit"]
    lab = new_labels(before)
    drag = S["gps"].STATS["drags"][-1:]
    # an event whose ray misses the skin keeps the root where it was (on the skin): counted, not a failure
    check("g1b_root_drag_on_skin", moved > 0.05 and off < ROOT_SKIN_CM and S["config"].UNDO_SPINE["move"] in lab,
          moved_cm=moved, root_off_skin_cm=off, limit_cm=ROOT_SKIN_CM, new_undo=lab,
          events_missing_the_skin=(drag[0].get("missed_skin", 0) if drag else None), drag=drag)
    shot("g1b_root_dragged")
    yield from g_move(empty_spot())
    for _ in lab:
        yield from g_key("z", mods=("ctrl",), settle=900)
    check("g1b_undo_back", float(np.linalg.norm(handles(B) - H0, axis=1).max()) * S["unit"] < 1e-6,
          back_cm=float(np.linalg.norm(handles(B) - H0, axis=1).max()) * S["unit"])


# ------------------------------------------------------------------ B6' (t97's findings, each a check that can fail)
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


@step("full", "scale")
def b6a_keys_after_the_tilt_field():
    """should-fix 1, as it reads since W1: after a tilt typed in the toolbar (`bar_set`; the panel's Tilt field is no
    longer shown, and which widget holds the keys after Houdini's own field is Houdini's), the viewport's keys still
    reach the tool: = adds a handle, Esc steps back. The focus check of the panel field went with the field."""
    B = S["B"]
    yield from _edit_one(B)
    yield from _pick_handles(B, [2])
    yield 900
    before = undo_labels()
    yield from bar_set("tilt", "25", settle=1700)
    set_ok = abs(tilts_deg(B)[2] - 25.0) < 0.05 if len(tilts_deg(B)) > 2 else False
    rows = []
    for key in ("equal", "esc"):
        yield from g_move(empty_spot())
        yield 400
        fw = app.focusWidget()
        n0, p0, s0 = count(B), picks().copy(), S["pk"].STATE.step
        yield from g_key(key, settle=1500)
        rows.append({"key": key, "focus": (type(fw).__name__ + ":" + fw.objectName()) if fw else None,
                     "esc_count": S["gps"].STATS.get("esc"), "keys": S["gps"].STATS["keys"][-3:],
                     "esc_elsewhere": S["gps"].STATS.get("esc_elsewhere"),
                     "escape": S["gps"].STATS.get("escape", [])[-2:],
                     "hdrag": repr(st().hdrag)[:200] if st() is not None else None,
                     "cur": repr(st().cur)[:200] if st() is not None else None,
                     "count": [n0, count(B)], "picks": [repr(p0), repr(picks())],
                     "picked": len(picks().handles.get(B, [])), "step": [s0, S["pk"].STATE.step]})
    ok = (set_ok
          and rows[0]["count"][1] == rows[0]["count"][0] + 1          # = : one handle more
          and rows[1]["step"] == ["edit", "select"])                  # Esc: back to Select
    check("b6a_keys_after_a_toolbar_tilt", ok, tilt_set=set_ok, tilt_new_undo=new_labels(before), rows=rows)
    panel_shot("b6a_after_keys")
    yield from _undo_new(before)


@step("full")
def b6b_esc_during_drags():
    """should-fix 5 and nit 2: Esc while dragging a disc, a ring or Houdini's handle drops the drag, the held button
    does nothing more (no box, no "Pick handles" step), nothing is written, the tool stays in Edit."""
    B = S["B"]
    res = {}
    # (a) a disc drag: nothing picked, so Houdini's handle is not on the disc
    yield from _edit_one(B)
    yield from g_click(empty_spot(), settle=900)
    a = to_global(handles(B)[3])
    s0 = _snap([B])
    n0 = len(S["gps"].STATS["drags"])
    yield from _drag_with_esc(line(a, (a[0] + 90, a[1] - 60), 24), 10)
    s1 = _snap([B])
    res["disc"] = {"same_data": s1["data"] == s0["data"], "same_picks": s1["picks"] == s0["picks"],
                   "new_undo": new_labels(s0["undo"]), "before_esc": S.get("b6_before_esc"),
                   "after_esc": S.get("b6_after_esc"), "step": S["pk"].STATE.step,
                   "drags": [d.get("kind") for d in S["gps"].STATS["drags"][n0:]]}
    yield from _undo_new(s0["undo"])
    # (b) a tilt ring (Section mode: the rings take presses only there since v0.3 B3)
    yield from _edit_one(B)
    yield from _pick_handles(B, [2])
    yield 900
    yield from section_mode(True)
    path = _dial_path(B, 2, 80.0, 30)
    yield from g_move(path[0], n=8)
    yield 350
    s0 = _snap([B])
    n0 = len(S["gps"].STATS["drags"])
    yield from _drag_with_esc(path, 14)
    s1 = _snap([B])
    res["ring"] = {"same_data": s1["data"] == s0["data"], "same_picks": s1["picks"] == s0["picks"],
                   "new_undo": new_labels(s0["undo"]), "before_esc": S.get("b6_before_esc"),
                   "after_esc": S.get("b6_after_esc"), "step": S["pk"].STATE.step,
                   "drags": [d.get("kind") for d in S["gps"].STATS["drags"][n0:]], "mode": S["pk"].STATE.mode}
    yield from _undo_new(s0["undo"])
    yield from section_mode(False)
    # (c) Houdini's handle (at the picked handle; the press away from our rings and discs)
    yield from _edit_one(B)
    yield from _pick_handles(B, [2])
    yield 900
    yield from handle_settle()
    (pg, _p) = _pivot_global()
    s0 = _snap([B])
    yield from _drag_with_esc(line(pg, (pg[0] + 90, pg[1] - 60), 24), 10)
    s1 = _snap([B])
    res["handle"] = {"same_data": s1["data"] == s0["data"], "same_picks": s1["picks"] == s0["picks"],
                     "new_undo": new_labels(s0["undo"]), "before_esc": S.get("b6_before_esc"),
                     "after_esc": S.get("b6_after_esc"), "step": S["pk"].STATE.step,
                     "moved_cm": float(np.linalg.norm(s1["H"][B] - s0["H"][B], axis=1).max()) * S["unit"],
                     "escape": S["gps"].STATS.get("escape", [])[-3:]}
    yield from _undo_new(s0["undo"])
    for k in ("disc", "ring"):
        r = res[k]
        r["ok"] = r["same_data"] and r["same_picks"] and not r["new_undo"] and r["step"] == "edit" and \
            r["before_esc"]["cur"] in (("disc", "move") if k == "disc" else ("tilt",)) and \
            r["after_esc"]["cur"] == "cancelled" and "box" not in r["drags"]
    h = res["handle"]
    h["ok"] = h["before_esc"]["hdrag"] and h["same_data"] and h["same_picks"] and h["moved_cm"] == 0.0 and \
        h["step"] == "edit" and not any("Pick" in u for u in h["new_undo"])
    for name, r in (("b6b_esc_drops_a_disc_drag", res["disc"]), ("b6b_esc_drops_a_ring_drag", res["ring"]),
                    ("b6b_esc_drops_a_handle_drag", h)):
        check(name, r["ok"], **{k: v for k, v in r.items() if k != "ok"})


def _rbutton(down):
    if API:
        return ri.button(down, right=True)
    px, py = ri.cursor()
    if down:
        ri._need_foreground("right press")
        if not ri.window_at_ours(px, py):
            raise ri.Abort("right press: the window under the cursor is not ours")
    ri._send(ri.INPUT(type=ri.INPUT_MOUSE, u=ri._U(mi=ri.MOUSEINPUT(
        dx=0, dy=0, mouseData=0, dwFlags=0x0008 if down else 0x0010, time=0, dwExtraInfo=0))))
    ri.LOG.append((time.perf_counter(), "rdown" if down else "rup", (px, py)))


def _menu_window():
    """Houdini's right-click menu (a top-level RE_Window). t164's menu A holds every item of the step with submenus:
    taller than v0.2b's (360 px was its limit)."""
    return next((w for w in app.topLevelWidgets() if w.isVisible() and w.objectName() == "RE_Window" and
                 150 < w.width() < 500 and 100 < w.height() < 1000), None)


@step("full")
def b6c_menu_esc_and_labels():
    """should-fix 6 and nit 1: Esc with the right-click menu open closes the menu only (Edit stays); Edit's menu says
    "handles" (onMenuPreOpen's labels)."""
    B = S["B"]
    yield from _edit_one(B)
    yield from g_click(empty_spot(), settle=700)
    yield from g_move(empty_spot())
    yield 200
    opened0 = S["gps"].STATS.get("menu_open", 0)
    _rbutton(True)
    yield 70
    _rbutton(False)
    yield 1200
    w = _menu_window()
    if w is not None:
        w.grab().save(f"{SHOTS}/b6c_menu_edit.png")
    s0, e0 = stats_now(), S["gps"].STATS["esc"]
    yield from g_key("esc", settle=1200)
    s1 = stats_now()
    labels = S["pk"].menu_labels(S["pk"].STATE.step)
    # t164 menu A: Houdini calls onMenuPreOpen once per menu (top level, each submenu, each radio strip), so one
    # right-click raises menu_open by several; that it opened at all is what counts (t175: 13 / 15 on main 707c953)
    check("b6c_esc_closes_the_menu_only", S["gps"].STATS.get("menu_open", 0) > opened0 and _menu_window() is None
          and s1["step"] == s0["step"] == "edit" and s1["tool"] == "points" and S["gps"].STATS["esc"] == e0,
          menu_window_seen=w is not None, still_open=_menu_window() is not None, before=s0, after=s1,
          esc_taken_by_tool=S["gps"].STATS["esc"] - e0, menu_esc=S["gps"].STATS.get("menu_esc"),
          menu_opens=S["gps"].STATS.get("menu_open", 0) - opened0)
    # t164 menu A: keys only in Houdini's hotkey column, never in a label; Edit's "none" item is pick_no_handle
    check("b6c_edit_menu_says_handles", labels.get("pick_all") == "Pick all handles" and
          labels.get("pick_no_handle") == "Pick no handle" and not any(
              "lock" in t.lower() for i, t in labels.items() if i.startswith("pick")),
          labels=labels, picture="b6c_menu_edit.png" if w is not None else None,
          errors=S["gps"].STATS["errors"][-2:])


@step("full", "scale")
def b6d_hud_mode_before_a_drag():
    """should-fix 7: the HUD names the handle mode T / R / E set, before any drag."""
    B = S["B"]
    yield from _edit_one(B)
    yield from _pick_handles(B, [2, 3])
    rows = []
    for key, want in (("r", "Rotate"), ("e", "Scale"), ("t", "Move"), ("e", "Scale"), ("t", "Move")):
        yield from g_move(empty_spot())
        yield from g_key(key, settle=900)
        hud = dict(S["gps"].STATS.get("hud") or {})
        rows.append({"key": key, "hud_mode": hud.get("mode"), "want": want,
                     "read": (S["gps"].STATS.get("handle_mode") or [{}])[-1]})
    shot("b6d_hud_after_keys")
    check("b6d_hud_mode_follows_t_r_e", all(str(r["hud_mode"]).startswith(r["want"]) for r in rows), rows=rows)


@step("full")
def b6e_two_roots_centre_and_preview():
    """should-fix 3 and 4: every handle of two locks picked (roots among them): a press at the gizmo's centre is
    Houdini's handle's (no ring, no tilt step), and in move / rotate / scale the previewed roots lie on the skin where
    the commit puts them."""
    A, B = S["A"], S["B"]
    for _ in range(3):
        if S["pk"].STATE.tool == "points":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=900)
    S["ga"].set_isolate(S["node"], [A, B])
    S["node"].cook()
    look_at([A, B])
    yield 800
    yield from tool_on_by_enter()       # W1: the panel's Tool bar cell is no longer shown
    if S["pk"].STATE.step == "edit":
        yield from g_move(empty_spot())
        yield from g_key("esc", settle=900)
    yield from g_click(empty_spot(), settle=700)
    yield from g_click(mid_hair(A), settle=700)
    yield from g_click(mid_hair(B), mods=("shift",), settle=700)
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1500)
    yield from g_move(empty_spot())
    yield from g_key("a", mods=("ctrl",), settle=1100)
    if not check("b6e_all_handles_of_two", sum(len(v) for v in picks().handles.values()) == count(A) + count(B),
                 picks=repr(picks())):
        return
    scalp = S["node"].node("IN_SCALP").geometry()

    def off(P):
        return float(scalp.nearestPrim(hou.Vector3(*map(float, P)))[3]) * S["unit"]
    res = {}
    for key, delta in (("t", (35, -22)), ("r", (60, 30)), ("e", (45, -30))):
        yield from g_move(empty_spot())
        yield from g_key(key, settle=700)
        yield from handle_settle()
        (pg, _piv) = _pivot_global()
        H0 = {i: handles(i) for i in (A, B)}
        u0 = undo_labels()
        yield from g_move(pg)
        yield 400
        hover = st().hover
        pts = line(pg, (pg[0] + delta[0], pg[1] + delta[1]), 18)
        ri.button(True)
        yield 90
        for pt in pts[1:9]:
            ri.move(*pt)
            yield 40
        yield 300
        took = st().hdrag is not None
        cur = (st().cur or {}).get("kind")
        prev = {i: (np.append(w[0], 1.0) @ st().XFi)[:3] for i, w in st().preview.items()} if took else {}
        for pt in pts[9:]:
            ri.move(*pt)
            yield 30
        yield 400
        if took:
            prev = {i: (np.append(w[0], 1.0) @ st().XFi)[:3] for i, w in st().preview.items()}
        ri.button(False)
        yield 2000
        H1 = {i: handles(i) for i in (A, B)}
        new = new_labels(u0)
        res[key] = {"hover_at_centre": hover, "houdinis_handle_took_it": took, "our_gesture": cur, "new_undo": new,
                    "mode": S["pk"].STATE.mode, "locks": {S["NAMES"][i]: {
                        "preview_root_off_skin_cm": round(off(prev[i]), 5) if i in prev else None,
                        "committed_root_off_skin_cm": round(off(H1[i][0]), 5),
                        "preview_to_commit_cm": round(float(np.linalg.norm(prev[i] - H1[i][0])) * S["unit"], 5)
                        if i in prev else None,
                        "root_moved_cm": round(float(np.linalg.norm(H1[i][0] - H0[i][0])) * S["unit"], 4)}
                        for i in (A, B)}}
        shot("b6e_done_" + key)
        if new:
            yield from _undo_new(u0)
    check("b6e_centre_is_houdinis_handle",
          all(r["houdinis_handle_took_it"] and (r["hover_at_centre"] or ("",))[0] != "ring" and
              S["config"].UNDO_SPINE["tilt"] not in r["new_undo"] for r in res.values()), results=res)
    check("b6e_preview_roots_where_they_land",
          all(r["locks"] and any(l["root_moved_cm"] > 0.01 for l in r["locks"].values()) and
              all(l["preview_to_commit_cm"] is not None and l["preview_to_commit_cm"] < 0.01 and
                  l["preview_root_off_skin_cm"] < ROOT_SKIN_CM for l in r["locks"].values()) for r in res.values()),
          results=res)
    S["ga"].set_isolate(S["node"], [S["A"], S["B"], S["C"]])
    S["node"].cook()


@step("full")
def b6f_unpicked_handle_drag_one_step():
    """nit 6: dragging a handle that is not picked picks it and moves it in ONE undo step; one Ctrl+Z puts both back."""
    B = S["B"]
    yield from _edit_one(B)
    yield from _pick_handles(B, [1])
    yield 700
    s0 = _snap([B])
    a = to_global(handles(B)[3])
    yield from g_drag(line(a, (a[0] + 40, a[1] - 30)), settle=1500)
    s1 = _snap([B])
    new = new_labels(s0["undo"])
    moved = float(np.linalg.norm(s1["H"][B][3] - s0["H"][B][3])) * S["unit"]
    yield from g_move(empty_spot())
    yield from g_key("z", mods=("ctrl",), settle=1300)
    s2 = _snap([B])
    check("b6f_unpicked_drag_is_one_step", len(new) == 1 and new[0] == S["config"].UNDO_SPINE["move"] and
          moved > 0.05 and sorted(picks().handles.get(B, [])) == [1] and s2["data"] == s0["data"] and
          s2["picks"] == s0["picks"], new_undo=new, moved_cm=moved, picks=[s0["picks"], s1["picks"], s2["picks"]],
          back=s2["data"] == s0["data"])


@step("full", "scale")
def k5_esc_over_viewport():
    """Esc (real) over the viewport: Edit -> Select (picks kept), then none picked (B7', the user), then off."""
    yield from _ensure_edit(S["B"])     # its own start: run alone (--only) the tool was off and no Esc reached it
    yield from g_move(empty_spot())
    yield 150
    p0 = repr(picks())
    e0 = S["gps"].STATS["esc"]
    yield from g_key("esc", settle=900)
    s1 = stats_now()
    yield from g_key("esc", settle=1100)
    s2 = stats_now()
    yield from g_key("esc", settle=1100)
    s3 = stats_now()
    check("k5_esc_edit_select_none_off", s1["step"] == "select" and s1["tool"] == "points" and s1["picks"] == p0 and
          s2["tool"] == "points" and not picks().locks and s3["tool"] == "select" and
          s3["current"] != S["gps"].STATE, first=s1, second=s2, third=s3, esc_count=S["gps"].STATS["esc"] - e0)
    shot("k5_off")
    panel_shot("k5_off")


@step("full")
def p1_keys_over_panel():
    """The same keys with the panel focused (a real click on the picked lock's row): Enter (on, then Edit), - / +,
    X (to the state, no panel write), Esc (Edit -> Select -> off, one step a press)."""
    B = S["B"]
    c, ui = S["c"], S["ui"]
    yield from g_focus_tree(B)
    fw = app.focusWidget()
    focus = (type(fw).__name__ + ":" + fw.objectName()) if fw else None
    rows = []
    t = now()
    yield from g_key("enter", settle=1500)
    rows.append({"key": "Enter 1", "state": stats_now(), "ok": S["pk"].STATE.tool == "points"})
    if S["pk"].STATE.step != "edit":
        yield from g_key("enter", settle=1200)
        rows.append({"key": "Enter 2", "state": stats_now(), "ok": S["pk"].STATE.step == "edit"})
    c0 = count(B)
    before = undo_labels()
    yield from g_key("equal", mods=("shift",), settle=1300)
    rows.append({"key": "+", "count": [c0, count(B)], "new_undo": new_labels(before), "ok": count(B) == c0 + 1})
    before = undo_labels()
    yield from g_key("minus", settle=1300)
    rows.append({"key": "-", "count": [c0 + 1, count(B)], "new_undo": new_labels(before), "ok": count(B) == c0})
    w0 = len(WRITES)
    x0 = S["ga"].xray_opacity(S["node"])
    yield from g_key("x", settle=900)
    panel_writes = [w for w in WRITES[w0:] if w["who"] == "panel"]
    rows.append({"key": "X", "panel_writes": panel_writes, "xray": [x0, S["ga"].xray_opacity(S["node"])],
                 "live_xray_on": S["gps"].LIVE.get("xray_on"), "ok": not panel_writes})
    yield from g_key("x", settle=700)
    e0 = S["gps"].STATS["esc"]
    yield from g_key("esc", settle=1000)
    s1 = stats_now()
    rows.append({"key": "Esc 1", "state": s1, "esc_count": S["gps"].STATS["esc"] - e0,
                 "ok": s1["tool"] == "points" and s1["step"] == "select"})
    yield from g_key("esc", settle=1200)
    s2 = stats_now()
    rows.append({"key": "Esc 2", "state": s2, "ok": s2["tool"] == "points" and s2["step"] == "select"
                 and not S["ga"].picks(S["node"]).locks})                  # B7': Select with picks -> none
    yield from g_key("esc", settle=1200)
    s3 = stats_now()
    rows.append({"key": "Esc 3", "state": s3, "ok": s3["tool"] == "select" and s3["current"] != S["gps"].STATE})
    check("p1_keys_over_panel", all(r["ok"] for r in rows), focus=focus, rows=rows,
          keys=[k for k in keys_since(t) if k["type"] == "press"][:30])
    panel_shot("p1_after_keys")


@step("full")
def u1_undo_walk():
    """t90 section 3's walk with real input: pick A, Enter, move A's handle, Esc, pick B, Enter, pick handles 2 and 3,
    move them (T + drag), pick 3 alone, tilt it; then real Ctrl+Z one at a time; the panel follows each."""
    A, B = S["A"], S["B"]
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1200)             # tool on again (Edit when locks are picked, else Select)
    if S["pk"].STATE.step == "edit":
        yield from g_key("esc", settle=900)
    yield from g_click(empty_spot(), settle=600)        # nothing picked
    marks = []

    def mark(what):
        marks.append({"what": what, "depth": len(undo_labels()), "undo_top": undo_labels()[:1],
                      "picks": repr(picks()), "locks": list(picks().locks), "step": S["pk"].STATE.step,
                      "A": handles(A).round(6).tolist(), "B": handles(B).round(6).tolist(), "tiltB": tilts_deg(B)})
    mark("start")
    yield from g_click(mid_hair(A), settle=700)
    mark("pick A")
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1200)
    H = handles(A)
    a = to_global(H[2])
    yield from g_drag(line(a, (a[0] + 35, a[1] - 25)), settle=1300)
    mark("move A handle 2")
    yield from g_move(empty_spot())
    yield from g_key("esc", settle=900)
    yield from g_click(mid_hair(B), settle=700)
    mark("pick B")
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1200)
    yield from g_click(to_global(handles(B)[2]), settle=600)
    mark("pick handle 2")
    yield from g_click(to_global(handles(B)[3]), mods=("shift",), settle=600)
    mark("pick handles 2+3")
    yield from g_move(empty_spot())
    yield from g_key("t", settle=400)
    yield from handle_settle()
    (pg, _piv) = _pivot_global()
    yield from g_drag(line(pg, (pg[0] + 45, pg[1] - 30), 16), settle=1300)
    mark("move 2+3")
    yield from g_click(to_global(handles(B)[3]), settle=600)
    mark("pick 3 alone")
    yield from section_mode(True)            # the rings take a press only in Section (U) since v0.3 B3
    yield from g_drag(_dial_path(B, 3, 40.0), ms=22, settle=1400)
    yield from section_mode(False)
    mark("tilt 3")
    shot("u1_before_undo")
    RES["u1_marks"] = marks
    walk = []
    yield from g_move(empty_spot())
    yield 200
    for i in range(10):
        lab = undo_labels()[:1]
        yield from g_key("z", mods=("ctrl",), settle=1100)
        yield 500
        walk.append({"undone": lab, "depth": len(undo_labels()), "picks": repr(picks()), "locks": list(picks().locks),
                     "step": S["pk"].STATE.step, "panel_sel": S["c"].selection, "who": S["ui"]._strip_who.text(),
                     "A": handles(A).round(6).tolist(), "B": handles(B).round(6).tolist(), "tiltB": tilts_deg(B),
                     "state_picks": repr(st().picks) if st() else None})
        if i == 3:
            shot("u1_after_4")
            panel_shot("u1_after_4")
        if len(undo_labels()) <= marks[0]["depth"]:
            break
    RES["u1_walk"] = walk
    by_depth = {m["depth"]: m for m in marks}
    rows = []
    for i, w in enumerate(walk):
        m = by_depth.get(w["depth"])
        same = m is not None and w["picks"] == m["picks"] and w["A"] == m["A"] and w["B"] == m["B"] and \
            w["tiltB"] == m["tiltB"]
        # every Ctrl+Z must land on a mark (t97 should-fix 10: a depth with no mark passed whatever it held)
        rows.append({"undo": i + 1, "undone": w["undone"], "back_to": m["what"] if m else "(a step between marks)",
                     "ok": same and w["picks"] == w["state_picks"]})
    gaps = [(a["what"], b["what"], b["depth"] - a["depth"]) for a, b in zip(marks, marks[1:])]
    one_each = all(d == 1 for _a, _b, d in gaps)             # each gesture ONE undo step (nit 6: a drag of an
    #                                                          unpicked handle wrote two)
    back_home = bool(walk) and walk[-1]["depth"] == marks[0]["depth"]
    check("u1_undo_walk_one_step_each", all(r["ok"] for r in rows) and one_each and back_home and
          len(walk) == len(marks) - 1, rows=rows, gaps=gaps, back_home=back_home,
          steps=[w["step"] for w in walk], marks=[(m["what"], m["depth"], m["undo_top"]) for m in marks])
    sel = []
    for w in walk:
        want = ("locks", tuple(sorted(w["locks"]))) if w["locks"] else ("none", ())
        got = w["panel_sel"]
        got = (got[0], tuple(sorted(got[1]))) if got and len(got) == 2 else got
        sel.append({"locks": w["locks"], "panel": got, "want": want, "ok": got == want})
    # every row, picks or none (t97 should-fix 10: a panel stuck on ("none", ()) was dropped from the test)
    check("u1_panel_follows", bool(sel) and all(r["ok"] for r in sel) and any(r["locks"] for r in sel) and
          any(not r["locks"] for r in sel), rows=sel, strip=[w["who"] for w in walk])
    check("u1_undo_keeps_step", all(w["step"] == "edit" or not w["locks"] for w in walk),
          steps=[(w["step"], w["locks"]) for w in walk])


# ------------------------------------------------------------------ B7' (the user's second look, t99 / t100)
def _select_step(lids=None):
    """Tool on in Select (nothing picked unless `lids`)."""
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
        for _ in range(12):                      # the state's shapes load a moment after Enter
            if st() is not None and getattr(st(), "smesh", None) is not None:
                break
            yield 250
        if S["pk"].STATE.step == "edit":
            yield from g_key("esc", settle=900)
    yield from g_click(empty_spot(), settle=700)


def _overlap_spot():
    """(viewport x, y, locks drawn there front to back) of a place where at least two shown locks are drawn."""
    s = st()
    M, size = s._matrix()
    best = None
    for y in np.linspace(size[1] * 0.1, size[1] * 0.9, 40):
        for x in np.linspace(size[0] * 0.1, size[0] * 0.9, 40):
            got = s.smesh.hits(M, (x, y), tol=0.0)
            on = sorted((v[1], k) for k, v in got.items() if v[0] <= 0.0)
            if len(on) >= 2 and (best is None or len(on) > len(best[2])):
                best = (float(x), float(y), [k for _z, k in on])
    return best


@step("full", "scale")
def b7a_front_only_then_through():
    """A click where locks overlap picks the one in front (Pick through off, the default); with Pick through on, a
    click again at the same spot picks the next lock behind, then the next."""
    yield from _select_step()
    spot = _overlap_spot()
    if not check("b7a_found_an_overlap", spot is not None, spot=spot):
        return
    x, y, order = spot
    gp = vp_to_global(x, y)
    yield from g_click(gp, settle=800)
    first = list(picks().locks)
    S["gps"].set_through(True)
    yield 300
    seq = []
    for _ in range(len(order)):
        yield from g_click(gp, settle=800)
        seq.append(list(picks().locks))
    S["gps"].set_through(False)
    shot("b7a_through")
    want_seq = [[order[(i + 1) % len(order)]] for i in range(len(order))]
    check("b7a_click_front_only", first == [order[0]], first=first, order=order,
          names=[S["NAMES"].get(i) for i in order])
    check("b7a_click_through_walks_behind", seq == want_seq, seq=seq, want=want_seq)


@step("full")
def b7b_box_front_only_and_through():
    """A box over overlapping locks: only those seen (front only); with Pick through on, the hidden ones too."""
    yield from _select_step()
    s = st()
    M, size = s._matrix()
    box = (size[0] * 0.25, size[1] * 0.25, size[0] * 0.75, size[1] * 0.75)
    front = s.smesh.box(M, box, step=S["pv"].BOX_STEP_PX * hou.ui.globalScaleFactor())
    through = s.smesh.box(M, box, through=True)
    rows = []
    for on, want in ((False, front), (True, through)):
        S["gps"].set_through(on)
        yield from g_click(empty_spot(), settle=600)
        yield from g_drag(line(vp_to_global(box[0], box[1]), vp_to_global(box[2], box[3])), settle=1100)
        rows.append({"through": on, "picks": sorted(picks().locks), "want": sorted(want)})
    S["gps"].set_through(False)
    check("b7b_box_front_only_and_through", rows[0]["picks"] == rows[0]["want"] and
          rows[1]["picks"] == rows[1]["want"] and set(rows[0]["picks"]) <= set(rows[1]["picks"]), rows=rows)


@step("full", "scale")
def b7c_ctrl_a_highlight():
    """Ctrl+A (real) in Select picks every shown lock; the picked locks' shapes and the hovered one are lit."""
    yield from _select_step()
    yield from g_move(empty_spot())
    yield from g_key("a", mods=("ctrl",), settle=900)
    shown = sorted(st().shown)
    got = sorted(picks().locks)
    yield from g_move(mid_hair(S["A"]), n=8)
    yield 400
    hl = dict(S["gps"].STATS.get("highlight") or {})
    shot("b7c_highlight")
    check("b7c_ctrl_a_picks_all", got == shown and len(got) >= 2, picks=got, shown=shown,
          keys=S["gps"].STATS["keys"][-6:])
    check("b7c_highlight_hover_and_picks", hl.get("hover") == S["A"] and hl.get("hover_prims", 0) > 0 and
          hl.get("pick_prims", 0) > 0, highlight=hl)


@step("full")
def b7d_orientations():
    """World / Local / Scalp normal / View: Houdini's xform handle takes the pivot rotation the state asks."""
    B = S["B"]
    yield from _edit_one(B)
    yield from _pick_handles(B, [2])
    rows = []
    for mode in ("world", "local", "normal", "view"):
        S["gps"].set_orient(mode)
        yield 400
        yield from handle_settle()          # t172c: the handle takes it at the next viewport update (a mouse move)
        pr = dict(S["gps"].STATS.get("pivot_rotate") or {})
        asked, landed = pr.get("asked"), pr.get("landed")
        ok = asked is not None and landed is not None and max(abs(a - b) for a, b in zip(asked, landed)) < 0.01
        if mode == "world":
            ok = ok and max(abs(a) for a in asked) < 1e-6
        else:
            ok = ok and max(abs(a) for a in asked) > 0.5
        rows.append({"mode": mode, "asked": asked, "landed": landed, "ok": ok})
        shot(f"b7d_orient_{mode}")
    # a T drag from the handle's centre with Local on: one undo step, the handles moved
    S["gps"].set_orient("local")
    yield 700
    yield from g_move(empty_spot())
    yield from g_key("t", settle=400)
    yield from handle_settle()
    (pg, _piv) = _pivot_global()
    H0 = handles(B)
    before = undo_labels()
    yield from g_drag(line(pg, (pg[0] + 40, pg[1] - 25), 16), settle=1300)
    moved = float(np.linalg.norm(handles(B) - H0, axis=1).max()) * S["unit"]
    S["gps"].set_orient("world")
    check("b7d_orientation_reaches_the_handle", all(r["ok"] for r in rows), rows=rows,
          handle_parm_names=S["gps"].STATS.get("handle_parm_names"))
    check("b7d_local_drag_one_step", moved > 0.05 and len(new_labels(before)) == 1, moved_cm=moved,
          new_undo=new_labels(before))
    yield from _undo_new(before)


@step("full", "scale")
def b7e_width_grip_drag():
    """A real drag of a width grip outwards on the picked handle's ring: its Width x goes up, one undo step."""
    B = S["B"]
    yield from _edit_one(B)
    yield from _pick_handles(B, [2])
    yield 600
    yield from section_mode(True)           # the grips show and take a press only in Section (U) since v0.3 B3
    s = st()
    M, _size = s._matrix()
    grips = s._visible_grips(M)
    # the width grips, else the thickness ones (an axis seen end on has its grips hidden: B7' t100)
    key = next((g for g in grips if g[:3] == (B, 2, "width")), None) or         next((g for g in grips if g[:3] == (B, 2, "thick")), None)
    if not check("b7e_grip_found", key is not None, grips=[list(g) for g in grips]):
        yield from section_mode(False)
        return
    q, _w, _z = S["pv"].project([grips[key]], M)
    c, _w, _z = S["pv"].project([s.worlds()[B][2]], M)
    d = q[0] - c[0]
    d = d / max(np.linalg.norm(d), 1e-9)
    a = vp_to_global(*q[0])
    b = vp_to_global(*(q[0] + d * 45.0))
    which = key[2]
    w0 = widths(B, which)
    before = undo_labels()
    yield from g_drag(line(a, b, 14), settle=1400)
    w1 = widths(B, which)
    shot("b7e_grip")
    check("b7e_grip_widens", w1[2] > w0[2] * 1.1 and new_labels(before) == [S["config"].UNDO_SPINE[which]], which=which,
          before=w0, after=w1, new_undo=new_labels(before), drag=S["gps"].STATS["drags"][-1:],
          grip_vp=[float(v) for v in q[0]], handle_vp=[float(v) for v in c[0]], hover=repr(st().hover),
          mode=S["pk"].STATE.mode)
    yield from _undo_new(before)
    yield from section_mode(False)


@step("full")
def b7f_strip_width_field_and_reset_tilt():
    """The toolbar (W1: the panel's strip is no longer shown; `bar_set`): Width x 1.4 typed: the picked handle's width,
    one step; Tilt 20 then the Reset tilt button: 0, one step."""
    B = S["B"]
    yield from _edit_one(B)
    yield from _pick_handles(B, [2])
    yield 900
    before = undo_labels()
    yield from bar_set("width_x", "1.4", settle=1600)
    w = widths(B)
    lab_w = new_labels(before)
    yield from bar_set("tilt", "20", settle=1600)
    t20 = tilts_deg(B)[2]
    before_r = undo_labels()
    yield from bar_set("reset_tilt", True, settle=1500)
    t0 = tilts_deg(B)[2]
    check("b7f_width_field", abs(w[2] - 1.4) < 1e-3 and lab_w == [S["config"].UNDO_SPINE["width"]], widths=w,
          new_undo=lab_w, bar=bar_shown("width_x"))
    check("b7f_reset_tilt_one_click", abs(t20 - 20.0) < 0.05 and abs(t0) < 0.05 and
          new_labels(before_r) == [S["config"].UNDO_SPINE["tilt"]], tilt_20=t20, tilt_after=t0,
          new_undo=new_labels(before_r), toolbar=S["gps"].STATS.get("toolbar", [])[-4:])
    yield from _undo_new(before)


@step("full", "scale")
def b7g_double_click_one_of_several():
    """B7' item 12: two locks in Edit, a real double-click on one edits it alone; Esc back to Select has both picked."""
    A, B = S["A"], S["B"]
    yield from _select_step()
    yield from g_click(mid_hair(A), settle=700)
    yield from g_click(mid_hair(B), mods=("shift",), settle=700)
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1500)
    two = sorted(picks().locks)
    yield from g_double(mid_hair(A), settle=1400)
    one = sorted(picks().locks)
    s1 = stats_now()
    yield from g_move(empty_spot())
    yield from g_key("esc", settle=1100)
    back = sorted(picks().locks)
    s2 = stats_now()
    shot("b7g_back_to_both")
    check("b7g_double_click_edits_one_esc_gives_both", two == sorted([A, B]) and one == [A] and s1["step"] == "edit"
          and back == sorted([A, B]) and s2["step"] == "select", two=two, one=one, back=back, steps=[s1, s2],
          double=S["gps"].STATS.get("double"))


@step("full")
def b7h_lock_operations():
    """B7' item 13 with real keys: Ctrl+D duplicates the picked lock (picked, Edit, one step); Ctrl+C on B then Ctrl+Shift+V
    on A pastes B's shape (A's root kept, one step); Ctrl+V over bare skin pastes a lock there (one step); Del excludes a
    lock of the mesh (one step). Each undone after."""
    A, B = S["A"], S["B"]
    ga, node, lab = S["ga"], S["node"], S["config"].UNDO_SPINE
    rows = []
    yield from _edit_one(B)
    yield from g_move(empty_spot())
    before = undo_labels()
    n0 = len(ga.read_data(node).locks)
    yield from g_key("d", mods=("ctrl",), settle=2500)
    new = [lk for lk in ga.read_data(node).locks if lk.drawn]
    rows.append({"op": "Ctrl+D", "new_undo": new_labels(before), "locks": [n0, len(ga.read_data(node).locks)],
                 "picks": repr(picks()), "step": S["pk"].STATE.step,
                 "ok": len(ga.read_data(node).locks) == n0 + 1 and new_labels(before) == [lab["duplicate"]] and
                 bool(new) and picks().locks == [new[-1].id] and S["pk"].STATE.step == "edit"})
    shot("b7h_duplicate")
    yield from _undo_new(before)
    yield from _edit_one(B)
    yield from g_move(empty_spot())
    yield from g_key("c", mods=("ctrl",), settle=800)
    frameB = np.array(ga.lock_handles(node, [B])[B]["frame"])
    yield from _edit_one(A)
    yield from g_move(empty_spot())
    before = undo_labels()
    yield from g_key("v", mods=("ctrl", "shift"), settle=2000)
    frameA = np.array(ga.lock_handles(node, [A])[A]["frame"])
    rows.append({"op": "Ctrl+Shift+V", "new_undo": new_labels(before),
                 "ok": new_labels(before) == [lab["paste_shape"]] and frameA.shape == frameB.shape and
                 float(np.abs(frameA[1:] - frameB[1:]).max()) * S["unit"] < 1e-3})
    shot("b7h_paste_shape")
    yield from _undo_new(before)
    look_at([A], pad=0.06)
    yield 600
    sp = np.array(SPOT)
    yield from g_move(to_global(sp), n=8)
    yield 300
    before = undo_labels()
    n0 = len(ga.read_data(node).locks)
    yield from g_key("v", mods=("ctrl",), settle=2500)
    got = [lk for lk in ga.read_data(node).locks if lk.drawn]
    root_off = float(np.linalg.norm(np.array(got[-1].curve[0]) - sp)) * S["unit"] if got else None
    rows.append({"op": "Ctrl+V", "new_undo": new_labels(before), "root_off_cm": root_off,
                 "ok": len(ga.read_data(node).locks) == n0 + 1 and new_labels(before) == [lab["paste_lock"]] and
                 root_off is not None and root_off < 1.0})
    shot("b7h_paste_lock")
    yield from _undo_new(before)
    look_at([A, B, S["C"]])
    yield 600
    yield from _edit_one(B)
    yield from g_move(empty_spot())
    before = undo_labels()
    yield from g_key("delete", settle=1800)
    rows.append({"op": "Del", "new_undo": new_labels(before), "excluded": ga.read_data(node).lock(B).excluded,
                 "ok": ga.read_data(node).lock(B).excluded and new_labels(before) == [lab["remove"]]})
    yield from _undo_new(before)
    check("b7h_lock_operations", all(r["ok"] for r in rows), rows=rows, ops=S["gps"].STATS.get("ops", [])[-6:])


@step("full", "scale")
def b7i_live_mesh_drag():
    """B7' item 14: Display Mesh, a real drag of a disc: the made mesh follows during the drag, one undo step at the
    release; Esc during a second drag puts the data back. Since t163 (the user, 2026-12-09: a drag stuttered in Mesh
    display) the drag follows by the carried preview (`grooming_carry.DragPreview`, STATS "carry_ticks", no cook,
    nothing written until the release); a live write and cook (STATS "live_ticks") only with Live hair on."""
    B, ga, node = S["B"], S["ga"], S["node"]
    disp0 = ga.display_state(node)
    ga.set_display(node, "mesh", disp0[1] if len(disp0) > 1 else "lock")
    node.cook()
    yield from _edit_one(B)
    yield from _pick_handles(B, [3])
    yield 600
    n0 = len(S["gps"].STATS.get("carry_ticks", []))
    nl0 = len(S["gps"].STATS.get("live_ticks", []))
    made0 = S["ga"]._cooked(node, "MADE_MESH").intrinsicValue("pointcount")
    H0 = handles(B)
    a = to_global(H0[3])
    before = undo_labels()
    yield from g_drag(line(a, (a[0] + 50, a[1] - 30), 24), ms=30, settle=1500)
    ticks = S["gps"].STATS.get("carry_ticks", [])[n0:]
    live = S["gps"].STATS.get("live_ticks", [])[nl0:]
    moved = float(np.linalg.norm(handles(B) - H0, axis=1).max()) * S["unit"]
    shot("b7i_live_mesh")
    check("b7i_mesh_follows_the_drag", len(ticks) >= 3 and moved > 0.05 and len(new_labels(before)) == 1 and
          float(np.median(ticks)) < 0.1, ticks=ticks[:30], median_s=float(np.median(ticks)) if ticks else None,
          moved_cm=moved, new_undo=new_labels(before), made_points=made0, live_ticks=live[:10],
          drag=S["gps"].STATS["drags"][-1:], press_at=a, disc=handles(B)[3].tolist(), picks=repr(picks()),
          step=S["pk"].STATE.step, mode=S["pk"].STATE.mode, hdrag=repr(st().hdrag)[:200] if st() else None,
          carry_bind_s=S["gps"].STATS.get("carry_bind_s"))
    yield from _undo_new(before)
    data0 = node.parm(S["config"].DATA_PARM).unexpandedString()
    H1 = handles(B)
    a = to_global(H1[3])
    yield from _drag_with_esc(line(a, (a[0] + 50, a[1] - 30), 24), esc_at=12)
    yield 900
    check("b7i_esc_puts_the_data_back", node.parm(S["config"].DATA_PARM).unexpandedString() == data0,
          moved_cm=float(np.linalg.norm(handles(B) - H1, axis=1).max()) * S["unit"],
          before_esc=S.get("b6_before_esc"), after_esc=S.get("b6_after_esc"), drag=S["gps"].STATS["drags"][-1:],
          escape=S["gps"].STATS.get("escape", [])[-3:],
          esc_count=S["gps"].STATS.get("esc"), new_undo=undo_labels()[:2])
    ga.set_display(node, disp0[0], disp0[1] if len(disp0) > 1 else "lock")
    node.cook()


def _node_errors(node):
    """Errors on the node and every node inside it (t175: Mesh display's move made mesh_color_parts fail in `_splice`,
    "Invalid attribute name", #106)."""
    out = []
    for n in [node] + list(node.allSubChildren()):
        try:
            errs = n.errors()
        except hou.Error:
            continue
        if errs:
            out.append([n.path(), [str(e)[:200] for e in errs]])
    return out


def _point_tri_dist(P, A, B, C):
    """Distance from each point of P (n, 3) to the nearest of the triangles (A, B, C) (m, 3 each): Ericson's closest
    point on a triangle, vectorised, in chunks of points."""
    out = []
    for i in range(0, len(P), 128):
        p = P[i:i + 128, None, :]
        ab, ac, ap = B - A, C - A, p - A
        d1, d2 = (ab * ap).sum(-1), (ac * ap).sum(-1)
        bp = p - B
        d3, d4 = (ab * bp).sum(-1), (ac * bp).sum(-1)
        cp = p - C
        d5, d6 = (ab * cp).sum(-1), (ac * cp).sum(-1)
        va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
        den = np.where(np.abs(va + vb + vc) < 1e-30, 1e-30, va + vb + vc)
        v, w = vb / den, vc / den
        q = A + ab * v[..., None] + ac * w[..., None]                       # inside the face
        e_ab = np.clip(d1 / np.maximum(d1 - d3, 1e-30), 0, 1)
        e_ac = np.clip(d2 / np.maximum(d2 - d6, 1e-30), 0, 1)
        e_bc = np.clip((d4 - d3) / np.maximum((d4 - d3) + (d5 - d6), 1e-30), 0, 1)
        cand = [q, A + ab * e_ab[..., None], A + ac * e_ac[..., None], B + (C - B) * e_bc[..., None]]
        inside = (va >= 0) & (vb >= 0) & (vc >= 0)
        dist = [np.linalg.norm(p - c, axis=-1) for c in cand]
        best = np.minimum.reduce(dist[1:])                                    # the edges (corners are on them)
        best = np.where(inside, np.minimum(best, dist[0]), best)
        out.append(best.min(1))
    return np.concatenate(out) if out else np.zeros(0)


def _outline_gap_cm(carried, tris, made):
    """How far the made outline after the release lies from the last carried one (cm), p90 and max over the made
    points: to the carried SURFACE (its triangles), since the made mesh resamples its rows along a longer spine
    (an E drag) and each point slides along the lock while the shape stays; point by point too, for information."""
    if not len(carried) or not len(made):
        return None
    T = np.asarray(tris, dtype=int)
    d = _point_tri_dist(made, carried[T[:, 0]], carried[T[:, 1]], carried[T[:, 2]]) * S["unit"]
    res = {"p90": round(float(np.percentile(d, 90)), 4), "max": round(float(d.max()), 4),
           "n": [len(carried), len(made)]}
    if len(carried) == len(made):
        dp = np.linalg.norm(made - carried, axis=1) * S["unit"]
        res["point_p90"] = round(float(np.percentile(dp, 90)), 4)
    return res


OUTLINE_MATCH_CM = 0.25     # the carry's own measure (tools/fx/grooming/CLAUDE.md): strands within 0.21 cm p90


def _display_drags(mode):
    """t175 (the user's two bugs in Mesh display, #106 / #107): Display `mode`, B in Edit, handles 2 and 3 picked, then
    T / R / E and a real drag from Houdini's handle each. During the drag the carried preview (`grooming_carry.
    DragPreview`) must draw B's spine and outline and no strands, though the hair cache still holds some; after the
    release no node errors, and the made outline where the last carried one was. Each drag is taken back (Ctrl+Z)."""
    from apps.houdini import grooming_carry as gcarry
    B, ga, node = S["B"], S["ga"], S["node"]
    disp0 = ga.display_state(node)
    held = len(list(gcarry._held_strands(node, B)))       # strands the preview could (wrongly) have drawn
    ga.set_display(node, mode, disp0[1])
    node.cook()
    modes = ga.display_modes(node, [B])
    seen = []
    geometry0 = gcarry.DragPreview.geometry

    def spy(self, spines=None, scale=None):
        lines, faces = geometry0(self, spines, scale)
        seen.append({"hair": {int(k): len(b["hair"]) for k, b in self.locks.items()},
                     "spine_pts": sum(len(b["S"]) for b in self.locks.values()),
                     "line_pts": lines.intrinsicValue("pointcount"),
                     "faces": np.frombuffer(faces.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
                     .astype(np.float64) if faces.intrinsicValue("pointcount") else np.zeros((0, 3)),
                     "tris": np.concatenate([b["tris"] + sum(len(o["outline"]) for o in list(self.locks.values())[:j])
                                             for j, b in enumerate(self.locks.values()) if len(b["tris"])])
                     if any(len(b["tris"]) for b in self.locks.values()) else np.zeros((0, 3), dtype=int)})
        return lines, faces
    rows = []
    gcarry.DragPreview.geometry = spy
    try:
        yield from _edit_one(B)
        yield from _pick_handles(B, [2, 3])
        yield 600
        for key, want in (("t", "move"), ("r", "rotate"), ("e", "scale")):
            yield from g_move(empty_spot())
            yield 150
            yield from g_key(key, settle=500)
            yield from handle_settle()
            hset = {}
            for name in ("translate", "rotate", "scale"):       # Houdini's handle itself, not only the HUD's record
                try:
                    hset[name] = st().handle.settingValue(name)
                except Exception:
                    hset[name] = None
            mode_at_key = S["pk"].STATE.mode
            (pg, _piv) = _pivot_global()
            H0 = handles(B)
            before = undo_labels()
            e0 = len(S["gps"].STATS["errors"])
            del seen[:]
            yield from g_drag(line(pg, (pg[0] + 45, pg[1] - 30), 18), ms=25, settle=1500)
            node.cook()
            made = gcarry._outline(node, B)[0]
            last = seen[-1] if seen else None
            row = {"key": key.upper(), "want": want, "mode_at_key": mode_at_key, "handle_settings": repr(hset),
                   "mode": S["pk"].STATE.mode, "ticks": len(seen),
                   "moved_cm": round(float(np.linalg.norm(handles(B) - H0, axis=1).max()) * S["unit"], 4),
                   "new_undo": new_labels(before), "node_errors": _node_errors(node),
                   "state_errors": S["gps"].STATS["errors"][e0:][-2:],
                   "preview_hair": sorted({n for r in seen for n in r["hair"].values()}),
                   "lines_are_spines": all(r["line_pts"] == r["spine_pts"] for r in seen),
                   "outline": _outline_gap_cm(last["faces"], last["tris"], made) if last else None}
            row["ok_errors"] = not row["node_errors"] and not row["state_errors"]
            row["ok_strands"] = bool(seen) and row["preview_hair"] == [0] and row["lines_are_spines"]
            row["ok_mode"] = mode_at_key == want and row["mode"] == want
            row["ok_outline"] = row["outline"] is not None and row["outline"]["p90"] <= OUTLINE_MATCH_CM and \
                row["moved_cm"] > 0.05 and len(row["new_undo"]) == 1 and row["ok_mode"]
            shot(f"t175_{mode}_{key}")
            yield from _undo_new(before)
            rows.append(row)
            log("t175_display_drag", display=mode, **{k: v for k, v in row.items()})
    finally:                    # no yield here: an Abort raised in the drags goes on out of the step
        gcarry.DragPreview.geometry = geometry0
        ga.set_display(node, disp0[0], disp0[1])
        node.cook()
    yield from g_move(empty_spot())
    yield from g_key("t", settle=400)
    facts = dict(display=modes, held_strand_states=held, rows=rows)
    check(f"t175_{mode}_drags_leave_no_node_errors", len(rows) == 3 and all(r["ok_errors"] for r in rows), **facts)
    check(f"t175_{mode}_preview_draws_no_strands", modes.get(B) == mode and held > 0 and len(rows) == 3 and
          all(r["ok_strands"] for r in rows), **facts)
    check(f"t175_{mode}_release_matches_the_carried_outline", len(rows) == 3 and all(r["ok_outline"] for r in rows),
          match_cm=OUTLINE_MATCH_CM, **facts)


@step("full")
def t175_mesh_display_drags():
    """Mesh display: T / R / E handle drags with the real mouse (#106 `_splice`, #107 drag preview)."""
    yield from _display_drags("mesh")


@step("full")
def t175_guide_display_drags():
    """Guides display: the same drags."""
    yield from _display_drags("guide")


@step("full", "scale")
def b8a_hud_mode_in_rotated_frames():
    """B8' (t106 should fix 2): a real T then E drag from the handle's centre in Local, Scalp normal and View: the HUD's
    handle mode reads Move / Scale after each drag (it read Rotate: Houdini lists rx / ry / rz beside the t* / s* of a
    drag in a rotated frame), and each drag is one undo step."""
    B = S["B"]
    yield from _edit_one(B)
    yield from _pick_handles(B, [2, 3])
    yield 600
    rows = []
    for orient in ("local", "normal", "view"):
        S["gps"].set_orient(orient)
        yield 900
        for key, want in (("t", "move"), ("e", "scale")):
            yield from g_move(empty_spot())
            yield 150
            yield from g_key(key, settle=500)
            yield from handle_settle()
            (pg, _piv) = _pivot_global()
            before = undo_labels()
            yield from g_drag(line(pg, (pg[0] + 45, pg[1] - 30), 16), settle=1300)
            hud = dict(S["gps"].STATS.get("hud") or {})
            mode = S["pk"].STATE.mode
            new = new_labels(before)
            rows.append({"orient": orient, "key": key.upper(), "state_mode": mode, "hud_mode": hud.get("mode"),
                         "new_undo": new, "ok": mode == want and len(new) == 1 and
                         str(hud.get("mode", "")).lower().startswith(want)})
            yield from _undo_new(before)
    S["gps"].set_orient("world")
    yield from g_move(empty_spot())
    yield from g_key("t", settle=400)
    shot("b8a_hud_mode")
    check("b8a_hud_mode_after_move_and_scale_drags", all(r["ok"] for r in rows), rows=rows)


@step("full")
def f1_flicker():
    """Over the whole run: while the tool was on, only the state wrote focus / strands / X-ray; no two focus values
    within 0.5 s."""
    on = [w for w in WRITES if w["tool"] in ("points", "draw")]
    by_panel = [w for w in on if w["who"] == "panel"]
    fl = flicker(WRITES)
    check("f1_one_writer_no_flicker", not by_panel and not fl, writes_on=len(on), by_panel=by_panel[:20],
          flicker=fl[:20], who={k: sum(1 for w in WRITES if w["who"] == k) for k in ("state", "panel", "other")})
    return
    yield


@step("full")
def i1_draw_and_paint_while_points():
    """Edit points on; Draw lock by its key L (real, over the viewport; W1: the panel's Tool bar is no longer shown, the
    tools run from the viewport), a real drag from bare skin draws a lock; then Edit points again from the toolbar's
    tool strip (`bar_set`); then Paint by its key B (needs a paint layer: says so)."""
    ui, c, ga, node = S["ui"], S["c"], S["ga"], S["node"]
    n0 = len(ga.read_data(node).locks)
    if S["pk"].STATE.tool != "points":
        yield from tool_on_by_enter()
    yield from g_move(empty_spot())
    yield 150
    yield from g_tool_key("l", settle=1500)
    s_draw = stats_now()
    ga.set_isolate(node, [])
    node.cook()
    sp = np.array(SPOT)
    g = node.node("IN_SCALP").geometry()
    pr = g.nearestPrim(hou.Vector3(*sp))[0]
    nrm = np.array(pr.normal())
    look_at([S["A"]], pad=0.06)
    yield 600
    a = to_global(sp)
    tip = sp + nrm * 0.03 + np.array([0.0, -0.05, 0.0])
    b = to_global(tip)
    before = undo_labels()
    yield from g_drag(line(a, b, 20), ms=25, settle=1800)
    n1 = len(ga.read_data(node).locks)
    check("i1_draw_lock_from_points", s_draw["tool"] == "draw" and n1 == n0 + 1 and len(new_labels(before)) == 1,
          state=s_draw, locks=[n0, n1], new_undo=new_labels(before), draw=S["gps"].STATS["draws"][-1:])
    shot("i1_drawn")
    yield from bar_set("tool", "points", settle=1500)
    s_pts = stats_now()
    # no paint layer selected: Paint refuses and Edit points stays (W1: the Tool bar whose dimmed cell said so is no
    # longer shown and its "dim" is not kept up; the controller's own reason is read)
    needs = S["c"].paint_needs() if hasattr(S["c"], "paint_needs") else ""
    paint_dim = bool(needs)
    want_paint = "points" if paint_dim else "paint"
    yield from g_move(empty_spot())
    yield 150
    yield from g_tool_key("b", settle=1800)
    s_paint = stats_now()
    said = " ".join(str(m) for m in (S["c"].view.messages[-2:] if hasattr(S["c"], "view") and
                                     hasattr(S["c"].view, "messages") else []))
    check("i1_points_then_paint", s_pts["tool"] == "points" and s_paint["tool"] == want_paint and
          not S["gps"].STATS["errors"], points=s_pts, paint=s_paint, paint_dim=paint_dim, want=want_paint,
          errors=S["gps"].STATS["errors"][-3:], paint_state=S["pk"].STATE.message, said=said, needs=needs)
    panel_shot("i1_paint")
    if S["pk"].STATE.tool == "paint":
        yield from g_move(empty_spot())
        yield from g_key("esc", settle=900)


@step("full")
def i2_other_node_then_file_new():
    """Edit points on; another node selected (a real click in the network editor); then File > New (hipFile.clear:
    its menu would open a modal prompt). The tool ends, no traceback."""
    ui, ga, node = S["ui"], S["ga"], S["node"]
    if S["pk"].STATE.tool != "points":
        yield from tool_on_by_enter()       # W1: the panel's Tool bar cell is no longer shown
    on = stats_now()
    ne = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor)
    ne.setPwd(node.parent())
    pump(4)
    other = next((n for n in node.parent().children() if n != node), None)
    res = {"other": other.path() if other else None}
    if other is not None:
        pos = other.position() + hou.Vector2(0.4, 0.15)
        sp = ne.posToScreen(pos)
        geo = ne.qtScreenGeometry()
        res["ne_geo"] = [geo.x(), geo.y(), geo.width(), geo.height()]
        gp = None
        for flip in (True, False):
            cand = (geo.x() + sp[0], geo.y() + (geo.height() - sp[1] if flip else sp[1]))
            yield from g_move(cand)
            yield 200
            at = ne.cursorPosition(False)
            if (at - pos).length() < 0.6:
                gp = cand
                res["flip"] = flip
                break
        if gp is not None:
            yield from g_click(gp, settle=1500)
        else:
            res["fallback"] = "setSelected (no network point found under the cursor)"
            other.setSelected(True, clear_all_selected=True)
            yield 1500
    yield 1500
    s1 = stats_now()
    res.update(exits=S["gps"].STATS["exits"], enters=S["gps"].STATS["enters"], came_back=S["gps"].STATS["came_back"],
               selected=[n.path() for n in hou.selectedNodes()], panel_tool=S["c"].tool)
    check("i2_other_node_ends_tool", on["tool"] == "points" and s1["tool"] != "points", on=on, after=s1,
          ended=S["gps"].STATS["ended"][-3:], errors=S["gps"].STATS["errors"][-3:], **res)
    node.setSelected(True, clear_all_selected=True)
    yield 800
    yield from tool_on_by_enter()
    on2 = stats_now()
    hou.hipFile.clear(suppress_save_prompt=True)
    yield 2000
    s2 = {"tool": S["pk"].STATE.tool, "current": viewer().currentState()}
    check("i2_file_new_ends_tool", on2["tool"] == "points" and s2["tool"] != "points",
          on=on2, after=s2, ended=S["gps"].STATS["ended"][-3:], errors=S["gps"].STATS["errors"][-5:])


@step("full")
def k1e_node_deleted():
    """k1: the scene opened again, Edit points on by a real Enter over the viewport, then the node deleted: the tool
    ends, no traceback."""
    ga, node = lib.open_scene(SUITE, SCENE)
    S["node"] = node
    node.setSelected(True, clear_all_selected=True)
    viewer().setPwd(node.parent())
    viewer().setCurrentState("select")
    yield 2500
    e0 = len(S["gps"].STATS["errors"])
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1500)
    on = stats_now()
    node.destroy()
    yield 2000
    after = {"tool": S["pk"].STATE.tool, "current": viewer().currentState()}
    check("k1e_node_deleted_ends_tool", on["tool"] == "points" and after["tool"] != "points" and
          len(S["gps"].STATS["errors"]) == e0, on=on, after=after, ended=S["gps"].STATS["ended"][-3:],
          errors=S["gps"].STATS["errors"][e0:])


@step("scale")
def d1_disc_size():
    """Disc diameter on the GL grab against HANDLE_PX x the UI scale (24 / 36 px), Edit on B."""
    B = S["B"]
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1200)
    yield from g_double(mid_hair(B), settle=1300)
    yield from g_click(empty_spot(), settle=700)          # no handle picked: Houdini's handle off the discs
    path = shot("d1_discs")
    img = S.get("last_img")
    rows = []
    w = S["gl"]
    sx = img.width() / (w.width() * w.devicePixelRatioF())
    vp = viewer().curViewport()
    for k, p in enumerate(handles(B)):
        s = vp.mapToScreen(hou.Vector3(*map(float, p)) * S["node"].parent().worldTransform())
        x, y = int(round(s[0] * sx)), int(round(img.height() - s[1] * sx))

        def ring(xx):
            q = QtGui.QColor(img.pixel(xx, y))
            r, g, b = q.red(), q.green(), q.blue()
            return (b > 180 and g > 180 and r < 170) or (r > 200 and g < 140 and b < 140)
        span = [xx for xx in range(max(0, x - 40), min(img.width(), x + 41)) if ring(xx)]
        rows.append({"k": k, "diameter_px": (span[-1] - span[0] + 1) if span else 0})
    want = S["config"].HANDLE_PX * hou.ui.globalScaleFactor()
    check("d1_disc_px", rows and all(abs(r["diameter_px"] - want) <= 2 for r in rows), want_px=want, rows=rows,
          png=path, panel_px=S["ui"].width())
    panel_shot("d1_panel")
    yield from g_key("esc", settle=700)
    yield from g_key("esc", settle=700)


@step("full")
def k4n_esc_display_options_tool_off():
    """For the record (B7'): what a real Esc does to Houdini's Display Options with NO tool of ours on."""
    for _ in range(3):
        if S["pk"].STATE.tool == "points":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=900)
    viewer().setCurrentState("select")
    yield 600
    yield from g_activate()
    before = {id(w) for w in app.topLevelWidgets() if w.isVisible()}
    yield from g_move(empty_spot())
    yield 150
    yield from g_key("d", settle=1500)
    opts = [w for w in app.topLevelWidgets() if w.isVisible() and id(w) not in before and "isplay" in w.windowTitle()]
    if opts:
        opts[0].activateWindow()
        pump(4)
        yield 400
        ri.tap("esc")
        yield 1200
    still = [w for w in opts if w.isVisible()]
    # a fact, not graded: Houdini 22.0.466 itself leaves Display Options open on Esc (t100)
    RES["k4n_native_esc_display_options"] = {"opened": bool(opts), "still_open": bool(still)}
    check("k4n_display_options_opened", bool(opts), opened=bool(opts), still_open=bool(still),
          state=viewer().currentState(), active=(app.activeWindow().windowTitle() if app.activeWindow() else None))
    for w in still:
        w.close()
    pump(4)
    yield 400
    yield from g_activate()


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
