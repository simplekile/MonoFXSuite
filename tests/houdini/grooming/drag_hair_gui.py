"""What a drag's carried hair costs to draw and how it looks (t232), in GUI Houdini, with NO mouse or keyboard input:
the viewer state's own drag functions are called.

    set DRAG_SUITE=<suite> DRAG_SCENE=<a COPY of the Helen groom scene> DRAG_OUT=<out dir>
    houdini.exe -foreground drag_hair_gui.py

On its own HOUDINI_USER_PREF_DIR, on the secondary monitor; it closes its Houdini itself (DRAG_KEEP=1 leaves it open). The
scene is never saved. Writes drag_hair.json, ending with "done": true, and pictures of the viewport widget only (never
the screen). Each step runs from Houdini's idle loop: a Qt timer also fires in the middle of a cook, where reading the
node fails it ("Error while cooking"; the first run stopped there). "error" comes with the node's errors. Per case:
  press_to_picture    from the press to the first moved picture read back: bind, tick, the old hair out, draw
  tick_ms             a tick (the state's redraw in it)
  draw_ms, read_ms    the viewport's draw without reading the picture back (a run of draws, one readback at its end taken
                      off), and what one readback costs: an artist's drag pays tick_ms + draw_ms
  rest_vs_carried     how far the picture changes when the drag's drawing takes over in place (mean grey levels over
                      the pixels either covers): 0 = no flash at the press
  release_vs_real     the same between the last picture of the drag and the first after the release
  release_ms, release_plain_ms   the write with its cook; the same write without a carried lock (what main does)
  esc_vs_rest         after Esc: 0 = all back
Cases: one full lock, a small one, 5 and 20 locks, Shade off and on; "_X" with X on (every lock as strands); and
"back_01_<points>" with other hair budgets (`carry.hair_budget`), to set it by what the viewport draws."""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
import traceback

SUITE, SCENE, OUT = (os.environ[k].replace("\\", "/") for k in ("DRAG_SUITE", "DRAG_SCENE", "DRAG_OUT"))
os.makedirs(OUT, exist_ok=True)
sys.path[:0] = [SUITE, SUITE + "/tests/houdini/grooming"]

import hdefereval  # noqa: E402
import hou  # noqa: E402
import numpy as np  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance()
R: dict = {"suite": SUITE, "scene": SCENE, "cases": {}, "done": False}
clock = time.perf_counter
LOOP = 120                  # ms of Houdini's event loop before a picture that is compared: right after a write or a
#                             hide the viewport still draws the old hair


def save():
    with open(OUT + "/drag_hair.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(R, f, indent=1, default=str)


def viewer():
    return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)


def gl():
    mw = hou.qt.mainWindow()
    w = mw.childAt(mw.mapFromGlobal(viewer().qtScreenGeometry().center()))
    while w is not None and not hasattr(w, "grabFramebuffer"):
        w = w.parentWidget()
    return w


def frame(name=None):
    """The viewport drawn now and read back: (grey picture, ms)."""
    t = clock()
    viewer().curViewport().draw()
    app.processEvents()
    w = gl()
    img = w.grabFramebuffer() if w is not None else QtGui.QImage()
    ms = 1000.0 * (clock() - t)
    if name:
        img.save(f"{OUT}/{name}.png")
    g = img.convertToFormat(QtGui.QImage.Format.Format_Grayscale8)
    a = np.frombuffer(g.constBits(), np.uint8).reshape(g.height(), g.bytesPerLine())[:, :g.width()].astype(float)
    return a, ms


def far(a, b, empty):
    """Mean grey difference over the pixels that either picture covers."""
    if a.shape != b.shape or not a.size:
        return None
    on = (np.abs(a - empty) > 4) | (np.abs(b - empty) > 4)
    return round(float(np.abs(a - b)[on].mean()), 2) if on.any() else None


def draws(step, n=12):
    """(ms a draw, ms a readback): `n` moved pictures drawn, the last read back (so the GPU has finished them all)."""
    w, vp = gl(), viewer().curViewport()
    vp.draw()
    app.processEvents()
    w.grabFramebuffer()
    reads = []
    for _ in range(3):
        t = clock()
        w.grabFramebuffer()
        reads.append(1000 * (clock() - t))
    read, spent = statistics.median(reads), 0.0
    for k in range(n):
        step(k)
        t = clock()
        vp.draw()
        app.processEvents()
        if k == n - 1:
            w.grabFramebuffer()
        spent += 1000 * (clock() - t)
    return round((spent - read) / n, 1), round(read, 1)


def case(ga, node, gps, label, ids, shade, x=False):
    """`x`: every lock drawn as strands."""
    node.parm("shade").set(int(shade))
    gps.enter_points(node, ids, "edit")
    ga.set_strands(node, ga.STRANDS_ALL if x else ids)
    node.cook()
    for _ in range(3):
        yield 400
    ga.set_strands(node, ga.STRANDS_ALL if x else ids)      # the state's own view may have set it
    node.cook()
    s = gps.running()
    ga.frame_locks(node, ids)
    yield 600
    rest, _ = frame(f"{label}_1_rest")
    row = R["cases"][label] = {"rest_draw_ms": draws(lambda k: None)[0]}
    worlds0 = {i: np.asarray(s.locks[i]["world"], float) for i in ids if i in s.locks}
    unit = float(node.evalParm("unit_cm"))

    def drag(to, k):
        s.preview = {i: w + np.linspace(0, 1, len(w))[:, None] ** 2 * [0, 0, k * to / unit] for i, w in worlds0.items()}

    for end in ("esc", "release"):
        c = {"kind": "move", "t0": clock(), "events": 1, "moved": True}
        s.cur = c
        t = clock()
        s._carry_start(c, list(worlds0))
        row["bind_ms"] = round(1000 * (clock() - t), 1)
        drag(3.0, 1.0 / 24.0)
        s._carry_tick(c)
        s.redraw()
        frame()
        row[f"press_to_picture_{end}_ms"] = round(1000 * (clock() - t), 1)   # bind, tick, hide, draw, read back
        drag(3.0, 0.0)
        t = clock()
        s._carry_tick(c)
        row["tick_in_place_ms"] = round(1000 * (clock() - t), 1)
        s.redraw()
        yield LOOP
        placed, _ = frame(f"{label}_2_carried_in_place")
        hair = c["carry"].hair if c.get("carry") is not None else None
        if hair is None:
            row["problem"] = "no carried hair"
            s.cur = None
            s.redraw()
            return
        if end == "esc":
            keep = sorted(s.carry_hides)
            s.d_carry_hair.show(False)
            yield LOOP
            empty, _ = frame()
            s.d_carry_hair.show(True)
            row.update(locks=keep, strands=hair.strands, points=len(hair.P), one_in=hair.one_in,
                       rest_vs_carried=far(rest, placed, empty))
        ticks = []
        for k in range(1, 25):
            drag(3.0, k / 24.0)
            t = clock()
            s._carry_tick(c)
            s.redraw()
            ticks.append(1000 * (clock() - t))
            last, _ = frame(f"{label}_4_dragged" if k == 24 else None)
        if end == "esc":
            def step(k):
                drag(3.0, 1.0 - k / 24.0)
                s._carry_tick(c)
                s.redraw()
            row["draw_ms"], row["read_ms"] = draws(step)
            row.update(tick_ms=round(statistics.median(ticks), 1), tick_max_ms=round(max(ticks), 1))
            gps.escape()
            yield LOOP
            back, _ = frame()
            row["esc_vs_rest"] = far(rest, back, empty)
            row["esc_hidden_left"] = list(ga.carried_ids(node))
            s.cur, s.preview = None, {}
            s.redraw()
            yield 300
            continue
        # a dragged frame while the hair under it is still the old one, and the first one after the write
        yield LOOP
        last, _ = frame(f"{label}_4_before_release")
        worlds = {i: w.copy() for i, w in s.preview.items()}
        s.cur, s.releasing = None, c
        t = clock()
        s._write("move", lambda: s._set_points(worlds, "move"), c)
        s.releasing = None
        s._carry_clear(c)
        s.preview = {}
        s.redraw()
        row["release_ms"] = round(1000 * (clock() - t), 1)
        yield LOOP
        real, _ = frame(f"{label}_5_released")
        row["release_vs_real"] = far(last, real, empty)
        row["hidden_left"] = list(ga.carried_ids(node))
        hou.undos.performUndo()
        yield 800
        # a write like it with nothing carried: what the release costs without this drag (another 0.2 cm: the undo
        # cache still holds the first one's hair)
        other = {i: w + np.linspace(0, 1, len(w))[:, None] ** 2 * [0, 0, 0.2 / unit] for i, w in worlds.items()}
        s.cur, s.preview = {"kind": "move", "t0": clock(), "events": 1, "moved": True}, {}
        t = clock()
        s._write("move", lambda: s._set_points(other, "move"), s.cur)
        s.cur = None
        s.redraw()
        row["release_plain_ms"] = round(1000 * (clock() - t), 1)
        frame()
        hou.undos.performUndo()
        yield 800
    for what, value in (("tilt", 0.7), ("width", 1.6), ("thick", 1.6)):
        c = {"kind": "sdrag", "t0": clock(), "events": 1, "moved": True}
        s.cur = c
        s._carry_section_start(c, list(worlds0))
        s._carry_section(c, what, {i: {1: value, 2: value} for i in worlds0})
        s.redraw()
        yield LOOP
        frame(f"{label}_6_{what}")
        row[what + "_carried"] = c.get("carry") is not None
        s.cur = None
        s.redraw()
    save()


def run():
    second = next((x for x in app.screens() if x is not app.primaryScreen()), None)
    mw = hou.qt.mainWindow()
    if second is not None:
        g = second.availableGeometry()
        mw.showNormal()
        mw.setGeometry(g.x() + 8, g.y() + 40, g.width() - 16, g.height() - 48)
    import accept_lib as lib
    ga, node = lib.open_scene(SUITE, SCENE)
    from apps.houdini import grooming_points_state as gps
    node.parm("shot_deform").set(0)
    ga.set_display(node, "hair", "lock")
    viewer().setPwd(node.parent())
    node.setDisplayFlag(True)
    node.setSelected(True, clear_all_selected=True)
    node.cook()
    yield 2500
    data = ga.read_data(node)
    by = {lk.name: lk.id for lk in data.locks}
    h = ga.lock_handles(node, [by["hair_back_02"]])     # the session's first edit splits the skin in full: not timed
    ga.set_points(node, {i: (np.asarray(v["points"], float) + [[0, 0, 0.01 * k] for k in range(v["count"])]).tolist()
                         for i, v in h.items()})
    node.cook()
    hou.undos.performUndo()
    node.cook()
    first = [by[n] for n in ("hair_back_01", "hair_bang_02")]
    rest = [lk.id for lk in data.locks if lk.id not in first and lk.visible and not lk.excluded and not lk.drawn]
    for shade in (0, 1):
        tail = "_shade" if shade else ""
        for label, ids in (("back_01", first[:1]), ("bang_02", first[1:]), ("5_locks", (first + rest)[:5]),
                           ("20_locks", (first + rest)[:20])):
            yield from case(ga, node, gps, label + tail, ids, shade)
            if label != "bang_02":
                yield from case(ga, node, gps, label + tail + "_X", ids, shade, x=True)
    from apps.houdini import grooming_carry as gc
    shown = gc.shown_hair
    for points in (150_000, 80_000):
        gc.shown_hair = lambda n, i, budget=points: shown(n, i, budget)
        try:
            yield from case(ga, node, gps, f"back_01_{points}", first[:1], 0)
        finally:
            gc.shown_hair = shown


def wrong():
    """The state's own errors and the node's, inner nodes too."""
    import accept_lib as lib
    from apps.houdini import grooming_adapter as ga
    from apps.houdini import grooming_points_state as gps
    R["state_errors"] = gps.STATS["errors"][-10:]
    R["node_errors"] = [e for n in ga.find_nodes() for e in lib.node_errors(n)]


def drive(gen):
    try:
        ms = next(gen)
    except StopIteration:
        return finish()
    except Exception:
        R["error"] = traceback.format_exc()
        return finish()
    QtCore.QTimer.singleShot(int(ms or 0), lambda: hdefereval.executeDeferred(drive, gen))


def finish():
    try:
        wrong()
    except Exception:
        R["wrong"] = traceback.format_exc()
    R["done"] = True
    save()
    if os.environ.get("DRAG_KEEP") == "1":
        # saved under another name: the window can then be closed as an artist closes it, with no question
        hou.hipFile.save(os.path.join(OUT, "kept.hiplc").replace(os.sep, "/"))
        return
    leave()


def leave():
    """End this Houdini at once. `os._exit` still unloads the DLLs, and libFUSE (the radial menus) crashes in that in a
    Houdini with its UI, whatever ran before (t173, t234); `hou.exit` from a Qt timer crashes too (grooming notes)."""
    import ctypes
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    k.TerminateProcess(k.GetCurrentProcess(), 0)


QtCore.QTimer.singleShot(4000, lambda: hdefereval.executeDeferred(drive, run()))
