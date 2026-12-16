"""Where the time goes after a lock pick, in GUI Houdini: what 159's measure_pick_gui.py left as one number is split here.
A measurement, not a check: nothing passes or fails. Opens a Houdini window: only with the user's yes.

    python measure_pick_draw_gui.py --launch <groom scene> <out dir>     opens its own Houdini, returns at once
    hython measure_pick_draw_gui.py --dry <groom scene> <out dir>        no window: the script's own logic only, the
                                                                         numbers mean nothing (QT_QPA_PLATFORM=offscreen)

Other Houdinis are left alone: --launch copies the scene, gives its Houdini prefs and an APPDATA of its own under
<out dir>, uses the secondary screen only (none: it ends), no OS mouse or keyboard, and the only process ever ended is
itself (TerminateProcess on its own handle; a watchdog thread does it after DEADLINE_S). The scene is never saved.

Every step runs from hdefereval, Houdini's idle loop, and posts the next one itself. No QTimer anywhere: a timer fires
inside a cook (Houdini handles Qt events while it polls Esc), and geometry read there crashes Houdini. The two things
that can run at another moment, the viewport's frameSwapped slot and the watchdog thread, only read the clock.

Each case is taken two ways:
  plain   the action, then nothing but the clock at every idle turn: what the artist waits for, nothing added by us.
          stall_ms = from the press to the end of the last idle turn longer than an idle turn at rest;
          swap_ms  = from the press to the last picture the viewport showed within that stall (when it says so).
  read    every idle turn also draws the viewport and reads it back, as 159 did, each part timed apart: waiting for the
          turn, draw, Qt events, readback, conversion to grey. picture_ms = the first read equal to the settled picture.
The null recook draws the same picture from a new output, so only its stall and its turns say anything.

Cases (As displayed): none -> A, A -> B, A -> none with the panel open, open with its poll stopped, and hidden behind
another tab (the viewport keeps its size); A -> B written by the script with the panel open, to compare with hidden; the
null recook; then A -> B on frozen copies of the output: whole, whole but nothing different, and the other locks in an
object of their own.
Writes pick_draw.json ("done": true at the end), pick_draw.txt, one picture and one Performance Monitor CSV a case."""
from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.abspath(__file__).replace("\\", "/")
SUITE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
HOUDINI = "C:/Program Files/Side Effects Software/Houdini 22.0.466/bin/houdini.exe"
DEADLINE_S = 20 * 60


def launch(scene: str, out: str) -> None:
    out = os.path.abspath(out).replace("\\", "/")
    if os.path.exists(out + "/pick_draw.json"):
        raise SystemExit(f"{out} already holds a run: give another folder")
    prefs, appdata = out + "/houdini22.0", out + "/appdata"
    for d in (prefs, appdata):
        os.makedirs(d, exist_ok=True)
    copy = out + "/scene_copy" + os.path.splitext(scene)[1]
    shutil.copyfile(scene, copy)
    env = dict(os.environ)
    for name in ("QT_QPA_PLATFORM", "QT_QPA_FONTDIR", "PICK_DRY"):
        env.pop(name, None)
    env.update({"PICK_SCENE": copy, "PICK_OUT": out, "HOUDINI_USER_PREF_DIR": prefs, "APPDATA": appdata,
                "HOUDINI_PATH": SUITE + ";&", "PYTHONPATH": SUITE + ";" + SUITE + "/packages/monofx_pipeline_common/src",
                "HOUDINI_NO_START_PAGE_SPLASH": "1", "HOUDINI_ANONYMOUS_STATISTICS": "0",
                "PYTHONDONTWRITEBYTECODE": "1"})
    p = subprocess.Popen([HOUDINI, "-foreground", HERE], cwd=out, env=env)
    with open(out + "/pid.txt", "w", encoding="ascii", newline="\n") as f:
        f.write(str(p.pid))
    print(f"Houdini pid {p.pid}; done when {out}/pick_draw.json has \"done\": true")


if "--launch" in sys.argv:
    launch(*sys.argv[sys.argv.index("--launch") + 1:][:2])
    raise SystemExit(0)

DRY = "--dry" in sys.argv
if DRY:
    SCENE, OUT = (os.path.abspath(a).replace("\\", "/") for a in sys.argv[sys.argv.index("--dry") + 1:][:2])
else:
    SCENE, OUT = (os.environ[k].replace("\\", "/") for k in ("PICK_SCENE", "PICK_OUT"))
os.makedirs(OUT, exist_ok=True)
sys.path[:0] = [SUITE, SUITE + "/packages/monofx_pipeline_common/src"]

import hou  # noqa: E402
import numpy as np  # noqa: E402
from PySide6 import QtCore, QtGui, QtTest, QtWidgets  # noqa: E402

clock = time.perf_counter
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
N = 2 if DRY else 5                    # samples kept a case; one more is taken first and dropped
PLAIN_S, READ_S = (0.05, 0.05) if DRY else (1.2, 1.6)
REST_TURNS = 12
R: dict = {"suite": SUITE, "scene": SCENE, "dry": DRY, "cases": [], "log": [], "done": False}
SWAPS: list = []


def save():
    with open(OUT + "/pick_draw.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(R, f, indent=1, default=str)


def log(*a):
    R["log"].append(f"{time.strftime('%H:%M:%S')} " + " ".join(str(x) for x in a))
    save()


def end_self():
    """This process only, by its own handle: quitting normally crashes a scripted GUI Houdini."""
    import ctypes
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.TerminateProcess(ctypes.c_void_p(k.GetCurrentProcess()), 0)


def watchdog():
    time.sleep(DEADLINE_S)
    with open(OUT + "/timed_out.txt", "w", encoding="ascii", newline="\n") as f:
        f.write(f"ended by its own watchdog after {DEADLINE_S} s\n")
    end_self()


# ------------------------------------------------------------------ the idle loop
if DRY:
    QUEUE: list = []
    post = QUEUE.append
else:
    import hdefereval
    post = hdefereval.executeDeferred


def drive(gen):
    """Runs the generator one step an idle turn. `yield 0`: the next turn; `yield ms`: the first turn after that long
    (turns before it do nothing but post themselves again)."""
    due = [0.0]

    def turn():
        if clock() < due[0]:
            post(turn)
            return
        try:
            wait = next(gen)
        except StopIteration:
            finish()
            return
        except Exception:
            R["error"] = traceback.format_exc()
            log("error", R["error"][-900:])
            finish()
            return
        due[0] = clock() + (0.0 if DRY else (wait or 0) / 1000.0)
        post(turn)

    post(turn)


def finish():
    table()
    save()
    if not DRY:
        end_self()


# ------------------------------------------------------------------ the viewport
def viewer():
    return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)


_GL = [None]


def gl():
    import shiboken6
    if _GL[0] is None or not shiboken6.isValid(_GL[0]):
        mw = hou.qt.mainWindow()
        w = mw.childAt(mw.mapFromGlobal(viewer().qtScreenGeometry().center()))
        while w is not None and not hasattr(w, "grabFramebuffer"):
            w = w.parentWidget()
        _GL[0] = w
        signal = getattr(w, "frameSwapped", None)
        R["frame_swapped"] = signal is not None
        if signal is not None:
            signal.connect(lambda: SWAPS.append(clock()))      # the clock only: this may run inside a cook
    return _GL[0]


def ms_of(call):
    t = clock()
    out = call()
    return out, 1000.0 * (clock() - t)


def grab():
    if DRY:
        img = QtGui.QImage(64, 64, QtGui.QImage.Format.Format_RGB32)
        img.fill(0)
        return img
    return gl().grabFramebuffer()


def small(img):
    g = img.convertToFormat(QtGui.QImage.Format.Format_Grayscale8)
    a = np.frombuffer(g.constBits(), np.uint8).reshape(g.height(), g.bytesPerLine())[:, :g.width()]
    return a[::2, ::2].astype(np.int16)


def read_back():
    """One draw and readback, each part in ms."""
    _, draw = ms_of((lambda: None) if DRY else (lambda: viewer().curViewport().draw()))
    _, events = ms_of(app.processEvents)
    img, readback = ms_of(grab)
    g, grey = ms_of(lambda: small(img))
    return img, g, {"draw": draw, "events": events, "readback": readback, "grey": grey}


def differs(a, b):
    return float((np.abs(a - b) > 4).mean()) if a.shape == b.shape else 1.0


# ------------------------------------------------------------------ one sample
def rest():
    """Idle turns with nothing to do: how long one is here."""
    gaps, t = [], clock()
    for _ in range(REST_TURNS):
        yield 0
        now = clock()
        gaps.append(1000.0 * (now - t))
        t = now
    return gaps


def plain(act):
    quiet = yield from rest()
    limit = 2.0 * statistics.median(quiet) + 15.0
    SWAPS.clear()
    t0 = clock()
    act()
    action = 1000.0 * (clock() - t0)
    turns, last = [], clock()
    while clock() - t0 < PLAIN_S + action / 1000.0 or len(turns) < 5:
        yield 0
        now = clock()
        turns.append((1000.0 * (now - t0), 1000.0 * (now - last)))       # when the turn ended, how long it was
        last = now
    long_ones = [x for x in turns if x[1] > limit]
    stall = long_ones[-1][0] if long_ones else action
    swaps = [1000.0 * (s - t0) for s in SWAPS]
    within = [s for s in swaps if s <= stall + 1.0]
    return {"action_ms": action, "stall_ms": stall, "rest_turn_ms": statistics.median(quiet), "rest_limit_ms": limit,
            "long_turns": [[round(a, 1), round(b, 1)] for a, b in long_ones],
            "swap_ms": within[-1] if within else (swaps[0] if swaps else None), "swaps": [round(s, 1) for s in swaps]}


def read(act):
    img, before, _ = read_back()
    yield 0
    t0 = clock()
    act()
    action = 1000.0 * (clock() - t0)
    seen, last = [], clock()
    while True:
        waited = 1000.0 * (clock() - last)
        img, g, parts = read_back()
        seen.append((1000.0 * (clock() - t0), g, {"wait": waited, **parts}))
        last = clock()
        if clock() - t0 > READ_S + action / 1000.0 and len(seen) > 4:
            break
        yield 0
    k = len(seen) - 1
    while k > 0 and differs(seen[k - 1][1], seen[-1][1]) < 0.0003:
        k -= 1
    return {"action_ms": action, "picture_ms": seen[k][0], "turns_to_picture": k + 1,
            "changed": differs(seen[-1][1], before), "first_turns": [x[2] for x in seen[:max(k + 1, 4)]],
            "settled_turn": seen[-1][2], "_img": img}


def med(v):
    v = [x for x in v if x is not None]
    return round(statistics.median(v), 1) if v else None


def case(label, start, act_of, n_ids):
    """The case both ways, then once under the Performance Monitor (apart: it slows what it measures)."""
    row = {"case": label}
    for way, sample in (("plain", plain), ("read", read)):
        got = []
        for i in range(N + 1):
            start(i % n_ids)
            yield 350
            act = act_of(i % n_ids)                 # a tree click is prepared (scrolled to) before the clock starts
            yield 100
            got.append((yield from sample(act)))
        img = got[-1].pop("_img", None)
        for g in got:
            g.pop("_img", None)
        if img is not None:
            img.save(f"{OUT}/case_{len(R['cases']):02d}.png")
        row[way] = got[1:]
        row[way + "_first"] = got[0]
    start(0)
    yield 350
    act = act_of(0)
    yield 100
    try:
        options = hou.PerfMonRecordOptions(cook_stats=True, draw_stats=True, gpu_draw_stats=True, viewport_stats=True)
        profile = hou.perfMon.startProfile(label, options)
        act()
        for _ in range(6):
            if not DRY:
                viewer().curViewport().draw()
            yield 0
        profile.stop()
        profile.exportAsCSV(f"{OUT}/case_{len(R['cases']):02d}.csv")
    except (hou.Error, TypeError) as e:
        row["perfmon_error"] = str(e)
    p, r = row["plain"], row["read"]
    row["median"] = {"action": med([g["action_ms"] for g in p]), "stall": med([g["stall_ms"] for g in p]),
                     "swap": med([g["swap_ms"] for g in p]), "rest_turn": med([g["rest_turn_ms"] for g in p]),
                     "picture": med([g["picture_ms"] for g in r]), "turns": med([g["turns_to_picture"] for g in r]),
                     "first_draw": med([g["first_turns"][0]["draw"] for g in r]),
                     "settled_draw": med([g["settled_turn"]["draw"] for g in r]),
                     "readback": med([g["settled_turn"]["readback"] for g in r]),
                     "grey": med([g["settled_turn"]["grey"] for g in r]),
                     "wait": med([x["wait"] for g in r for x in g["first_turns"][1:]]),
                     "events_first": med([g["first_turns"][0]["events"] for g in r])}
    row["viewport"] = [0, 0] if DRY else [gl().width(), gl().height()]
    R["cases"].append(row)
    log(label, row["median"])


def table():
    keys = ("action", "stall", "swap", "picture", "turns", "first_draw", "settled_draw", "events_first", "wait",
            "readback", "grey", "rest_turn")
    lines = ["ms, medians; DRY RUN, the numbers mean nothing" if DRY else "ms, medians",
             f"{'case':44s}" + "".join(f"{k:>13s}" for k in keys)]
    for row in R["cases"]:
        lines.append(f"{row['case']:44s}" + "".join(f"{str(row['median'][k]):>13s}" for k in keys))
    with open(OUT + "/pick_draw.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    if DRY:
        print("\n".join(lines))


# ------------------------------------------------------------------ the run
def open_scene():
    lib = SUITE + "/otls/mono_grooming.hdalc"
    hou.hda.installFile(lib)
    hou.hipFile.load(SCENE, suppress_save_prompt=True, ignore_load_warnings=True)
    hou.hda.installFile(lib, force_use_assets=True)
    for d in hou.hda.definitionsInFile(lib):
        d.setIsPreferred(True)


def secondary_screen():
    others = [s for s in QtGui.QGuiApplication.screens() if s is not QtGui.QGuiApplication.primaryScreen()]
    if not others:
        raise RuntimeError("no secondary screen: not run on the user's main one")
    w = hou.qt.mainWindow()
    w.showNormal()
    w.setGeometry(others[0].availableGeometry())
    w.showMaximized()


def panel_pane(ui):
    """The pane tab that holds the grooming panel."""
    for tab in hou.ui.paneTabs():
        if tab.type() == hou.paneTabType.PythonPanel:
            root = tab.activeInterfaceRootWidget()
            if root is not None and (root is ui or root.isAncestorOf(ui) or ui.isAncestorOf(root)):
                return tab
    raise RuntimeError("the grooming panel's pane tab was not found")


def is_pack(p):
    return p.type() == hou.primType.PackedGeometry


def only(geo, packs: bool):
    g = hou.Geometry(geo)
    g.deletePrims([p for p in g.prims() if is_pack(p) != packs])
    return g.freeze()


def probe(name, parent, states):
    """An object of its own at the groom's place that shows states[k], by its switch."""
    o = hou.node("/obj").createNode("geo", name)
    o.setWorldTransform(parent.worldTransform())
    sw = o.createNode("switch", "pick")
    for i, g in enumerate(states):
        st = o.createNode("stash", f"state{i}")
        st.parm("stash").set(g)
        sw.setInput(i, st)
    sw.setDisplayFlag(True)
    sw.setRenderFlag(True)
    return o, sw


def steps():
    log("start", hou.applicationVersionString())
    open_scene()
    yield 2000
    if not DRY:
        secondary_screen()
        yield 1500
    from apps.houdini import grooming_adapter as ga
    from tools.fx.grooming import controller as ctl
    node = ga.find_nodes()[0]
    node.setSelected(True, clear_all_selected=True)
    node.setDisplayFlag(True)
    node.parm("shot_deform").set(0)
    node.parm("shade").set(0)
    if DRY:
        made, _ = ctl.create_panel(ga, node)
        made.resize(1150, 1798)
        made.show()
        app.processEvents()
    else:
        from apps.houdini import grooming_workspace
        log("workspace", grooming_workspace.open_workspace())
        yield 6000
    ui, c = ctl.live_panels()[0]
    if c.node != node:
        c.set_node(node)
    ga.set_display(node, "hair", "lock")
    ga.set_others_mode(node, "As displayed")
    node.cook()
    yield 4000
    if not DRY:
        ga.frame_locks(node, None)
    yield 3000
    data = ga.read_data(node)
    shown = [lk.id for lk in data.locks if data.shown(lk.id) and not lk.excluded]
    step = max(1, len(shown) // (N + 1))
    A = [shown[i * step] for i in range(N)]
    B = [shown[i * step + 1] for i in range(N)]
    R["scene_info"] = {"locks": len(shown), "A": A, "B": B, "panel": [ui.width(), ui.height()],
                       "xray": ga.xray_opacity(node), "others": ga.others_mode(node)}
    read_back()[0].save(OUT + "/start.png")

    def click(lid):
        """A left click on the lock's row, ready to send (a Qt event to this panel, not the OS mouse)."""
        item, tree = ui._rows[(ctl.SEL_LOCKS, lid)], ui._tree
        p = item.parent()
        while p is not None:
            p.setExpanded(True)
            p = p.parent()
        tree.scrollToItem(item)
        app.processEvents()
        at = QtCore.QPoint(tree.header().sectionViewportPosition(1) + 40, tree.visualItemRect(item).center().y())
        return lambda: QtTest.QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton,
                                               QtCore.Qt.KeyboardModifier.NoModifier, at)

    def none():
        c.select("none", ())

    def write(locks):
        """The pick as the panel writes it to the node, without the panel."""
        ga.set_focus(node, locks)
        ga.set_strands(node, locks or ga.STRANDS_ALL)
        ga.cook_display(node)

    def by_panel(where):
        yield from case(f"{where}: none -> A", lambda i: none(), lambda i: click(A[i]), N)
        yield from case(f"{where}: A -> B", lambda i: click(A[i])(), lambda i: click(B[i]), N)
        yield from case(f"{where}: A -> none", lambda i: click(A[i])(), lambda i: none, N)

    yield from by_panel("panel open")
    ui._timer.stop() if ui._timer is not None else None
    log("poll stopped")
    yield from by_panel("open, poll stopped")
    yield from case("open, poll stopped, by script: A -> B", lambda i: write([A[i]]),
                    lambda i: lambda: write([B[i]]), N)

    none()
    if DRY:
        ui.hide()
    else:
        try:
            panel_pane(ui).pane().createTab(hou.paneTabType.Textport).setIsCurrentTab()
        except (RuntimeError, AttributeError, hou.Error) as e:
            log("pane tab not switched, the panel hidden by itself:", e)
            ui.hide()
    yield 2000
    R["panel_hidden"] = not ui.isVisible()
    log("panel hidden", R["panel_hidden"])
    yield from case("panel hidden: none -> A", lambda i: write(None), lambda i: lambda: write([A[i]]), N)
    yield from case("panel hidden: A -> B", lambda i: write([A[i]]), lambda i: lambda: write([B[i]]), N)
    yield from case("panel hidden: A -> none", lambda i: write([A[i]]), lambda i: lambda: write(None), N)

    def null_recook(i):
        write([B[i]])
        write([A[i]])

    yield from case("panel hidden: null recook (two cooks)", lambda i: write([A[i]]), lambda i: lambda: null_recook(i), N)

    # ---- frozen copies of the output, so no cook of ours is in the numbers ----
    write([A[0]])
    a = node.geometry().freeze()
    write([B[0]])
    b = node.geometry().freeze()
    packs, n_packs = only(a, True), sum(1 for p in a.prims() if is_pack(p))
    R["probe"] = {"packed": n_packs, "points_a": a.intrinsicValue("pointcount"),
                  "points_inside": sum(p.getEmbeddedGeometry().intrinsicValue("pointcount") for p in packs.prims())}
    groom = node.parent()
    while groom.type().category() != hou.objNodeTypeCategory():
        groom = groom.parent()
    if not DRY:
        v = viewer()
        view = v.curViewport().defaultCamera().stash()
        v.setPwd(hou.node("/obj"))
        yield 500
        v.curViewport().setDefaultCamera(view)
    for o in hou.node("/obj").children():
        if hasattr(o, "setDisplayFlag"):
            o.setDisplayFlag(False)
    whole, whole_sw = probe("probe_whole", groom, [a, b, hou.Geometry(a).freeze()])
    still, _ = probe("probe_still", groom, [packs])
    move, move_sw = probe("probe_move", groom, [only(a, False), only(b, False)])
    log("probes", R["probe"])

    def switched(sw, to):
        def act():
            sw.parm("input").set(to)
            sw.cook()
        return act

    for o, on in ((whole, True), (still, False), (move, False)):
        o.setDisplayFlag(on)
    yield 2000
    yield from case("frozen, whole output: A -> B", lambda i: switched(whole_sw, 0)(), lambda i: switched(whole_sw, 1), 1)
    yield from case("frozen, whole output: nothing different", lambda i: switched(whole_sw, 0)(),
                    lambda i: switched(whole_sw, 2), 1)
    for o, on in ((whole, False), (still, True), (move, True)):
        o.setDisplayFlag(on)
    yield 2000
    yield from case("frozen, other locks in their own object: A -> B", lambda i: switched(move_sw, 0)(),
                    lambda i: switched(move_sw, 1), 1)
    read_back()[0].save(OUT + "/end.png")
    R["done"] = True
    log("done")


if DRY:
    drive(steps())
    while QUEUE:
        app.processEvents()
        QUEUE.pop(0)()
    sys.exit(0 if R["done"] else 1)
threading.Thread(target=watchdog, daemon=True).start()
drive(steps())
