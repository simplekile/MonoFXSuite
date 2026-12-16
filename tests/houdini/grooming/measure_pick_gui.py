"""Press to picture for a lock pick, in GUI Houdini (the headless half is measure_pick.py). A measurement, not a
check. NO OS mouse or keyboard: tree clicks are Qt events of this Houdini's own panel, a viewport pick is the state's
own `_write_picks` (what a click calls after its hit test).

    set PICK_SUITE=<suite> PICK_SCENE=<a COPY of the groom scene> PICK_OUT=<out dir>
    houdini.exe -foreground measure_pick_gui.py

On its own HOUDINI_USER_PREF_DIR and APPDATA (the panel saves prefs), on the secondary monitor; it ends its own
Houdini. The scene is never saved. Writes pick_gui.json ("done": true at the end) and pictures of the viewport
widget only.

One sample: the action, then the viewport read back every turn of the idle loop until it stands (see `sample`).
The panel's own poll timer runs, as in use.
Variants patch a function in THIS process only, to read what a fix would give; no file is changed."""
from __future__ import annotations

import ctypes
import json
import os
import statistics
import sys
import time
import traceback

SUITE, SCENE, OUT = (os.environ[k].replace("\\", "/") for k in ("PICK_SUITE", "PICK_SCENE", "PICK_OUT"))
os.makedirs(OUT, exist_ok=True)
sys.path[:0] = [SUITE, SUITE + "/packages/monofx_pipeline_common/src"]

import hdefereval  # noqa: E402
import hou  # noqa: E402
import numpy as np  # noqa: E402
from PySide6 import QtCore, QtGui, QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance()
clock = time.perf_counter
R: dict = {"suite": SUITE, "scene": SCENE, "cases": [], "log": [], "done": False}
N = 7
S: dict = {}


def log(*a):
    R["log"].append(f"{time.strftime('%H:%M:%S')} " + " ".join(str(x) for x in a))
    save()


def save():
    with open(OUT + "/pick_gui.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(R, f, indent=1, default=str)


def leave():
    save()
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.TerminateProcess(ctypes.c_void_p(k.GetCurrentProcess()), 0)


def viewer():
    return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)


def gl():
    mw = hou.qt.mainWindow()
    w = mw.childAt(mw.mapFromGlobal(viewer().qtScreenGeometry().center()))
    while w is not None and not hasattr(w, "grabFramebuffer"):
        w = w.parentWidget()
    return w


def frame():
    t = clock()
    viewer().curViewport().draw()
    app.processEvents()
    img = gl().grabFramebuffer()
    return img, 1000.0 * (clock() - t)


def grey(img):
    g = img.convertToFormat(QtGui.QImage.Format.Format_Grayscale8)
    return np.frombuffer(g.constBits(), np.uint8).reshape(g.height(), g.bytesPerLine())[:, :g.width()].astype(float)


# ------------------------------------------------------------------ parts of one action
SPENT: dict = {}


def part(owner, name, label):
    fn = getattr(owner, name)

    def run(*a, **k):
        t = clock()
        try:
            return fn(*a, **k)
        finally:
            SPENT[label] = SPENT.get(label, 0.0) + 1000.0 * (clock() - t)

    setattr(owner, name, run)


def small(img):
    return grey(img)[::2, ::2].astype(np.int16)


def differs(a, b):
    return float((np.abs(a - b) > 4).mean()) if a.shape == b.shape else 1.0


def sample(act, window=1.8):
    """The action, then the viewport drawn and read back once a turn of Houdini's idle loop (the hair is only
    re-uploaded there), for `window` seconds. picture_ms = from the press to the first read that already equals the
    settled picture (every later read too); first_change_ms = the first read that differs from before the press.
    Resolution: one turn, about one draw and readback."""
    before = small(frame()[0])
    SPENT.clear()
    hp = S["node"].node("hair_packed")
    n0 = hp.cookCount()
    t = clock()
    act()
    action = 1000.0 * (clock() - t)
    seen = []
    while True:
        img, _ = frame()
        seen.append((1000.0 * (clock() - t), small(img), img))
        if clock() - t > window and len(seen) > 4:
            break
        yield 0
    last = seen[-1][1]
    k = len(seen) - 1
    while k > 0 and differs(seen[k - 1][1], last) < 0.0003:
        k -= 1
    first = next((ms for ms, g, _ in seen if differs(g, before) > 0.0015), None)
    return {"picture_ms": seen[k][0], "first_change_ms": first if first is not None else -1.0, "action_ms": action,
            "changed": differs(last, before), "cooks": hp.cookCount() - n0, "hair_packed_ms": hp.lastCookTime(),
            "parts": dict(SPENT), "_img": seen[-1][2]}


def med(v):
    return round(statistics.median(v), 1)


def report(label, got):
    row = {"case": label}
    got[-1]["_img"].save(f"{OUT}/case_{len(R['cases']):02d}.png")
    for k in ("picture_ms", "first_change_ms", "action_ms", "hair_packed_ms", "cooks"):
        row[k] = med([g[k] for g in got])
    row["picture_min_max"] = [round(min(g["picture_ms"] for g in got), 1), round(max(g["picture_ms"] for g in got), 1)]
    row["changed_share"] = round(statistics.median(g["changed"] for g in got), 4)
    names = sorted({k for g in got for k in g["parts"]})
    row["parts"] = {k: med([g["parts"].get(k, 0.0) for g in got]) for k in names}
    R["cases"].append(row)
    log(label, f"picture {row['picture_ms']} ms (first change {row['first_change_ms']}), action {row['action_ms']}, "
        f"changed {row['changed_share']}")


# ------------------------------------------------------------------ the run, one step a turn of Houdini's idle loop
def steps():
    log("start", hou.applicationVersionString())
    lib = SUITE + "/otls/mono_grooming.hdalc"
    hou.hda.installFile(lib)
    hou.hipFile.load(SCENE, suppress_save_prompt=True, ignore_load_warnings=True)
    hou.hda.installFile(lib, force_use_assets=True)
    for d in hou.hda.definitionsInFile(lib):
        d.setIsPreferred(True)
    yield 2000
    w = hou.qt.mainWindow()
    others = [s for s in QtGui.QGuiApplication.screens() if s is not QtGui.QGuiApplication.primaryScreen()]
    if not others:
        raise RuntimeError("no secondary screen: not run on the user's main one")
    w.showNormal()
    w.setGeometry(others[0].availableGeometry())
    w.showMaximized()
    yield 1500
    from apps.houdini import grooming_adapter as ga, grooming_points_state as gps, grooming_workspace
    from apps.houdini import grooming_rig
    from tools.fx.grooming import controller as ctl, points_keys as pk
    node = S["node"] = ga.find_nodes()[0]
    node.setSelected(True, clear_all_selected=True)
    node.setDisplayFlag(True)
    log("workspace", grooming_workspace.open_workspace())
    yield 6000
    panels = ctl.live_panels()
    log("panels", len(panels))
    ui, c = panels[0]
    node.parm("shot_deform").set(0)
    node.parm("shade").set(0)
    c.set_node(node) if c.node != node else None
    ga.set_display(node, "hair", "lock")
    ga.set_others_mode(node, "As displayed")
    node.cook()
    yield 4000
    ga.frame_locks(node, None)
    yield 3000
    data = ga.read_data(node)
    shown = [lk.id for lk in data.locks if data.shown(lk.id) and not lk.excluded]
    step = max(1, len(shown) // (N + 1))
    A = [shown[i * step] for i in range(N)]
    B = [shown[i * step + 1] for i in range(N)]
    R["scene"] = {"locks": len(shown), "panel": [ui.width(), ui.height()], "viewport": [gl().width(), gl().height()],
                  "others": ga.others_mode(node), "xray": ga.xray_opacity(node), "A": A, "B": B,
                  "state_at_start": {"focus": ga.focus_ids(node), "shade": ga.shade_on(node),
                                     "hair_packed_ms": node.node("hair_packed").lastCookTime()}}
    frame()[0].save(OUT + "/start.png")

    part(c, "select", "controller.select")
    part(c, "properties", "controller.properties")
    part(c, "_sync_viewport", "controller._sync_viewport")
    part(ga, "cook_display", "adapter.cook_display")
    part(ga, "rig_auto_sides", "adapter.rig_auto_sides")

    def click(lid):
        item = ui._rows[(ctl.SEL_LOCKS, lid)]
        tree = ui._tree
        p = item.parent()
        while p is not None:
            p.setExpanded(True)
            p = p.parent()
        tree.scrollToItem(item)
        app.processEvents()
        r = tree.visualItemRect(item)
        at = QtCore.QPoint(tree.header().sectionViewportPosition(1) + 40, r.center().y())
        return lambda: QtTest.QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton,
                                               QtCore.Qt.KeyboardModifier.NoModifier, at)

    def none():
        c.select("none", ())

    def run_case(label, start, act_of, n=N):
        got = []
        for i in range(n + 1):
            start(i % N)
            yield 250
            act = act_of(i % N)
            yield 100
            got.append((yield from sample(act)))
            yield 100
        report(label, got[1:])

    def to_none(_i):
        none()

    def to_a(i):
        click(A[i])()

    original_sides = ga.rig_auto_sides
    original_keep = ga.LockCache.keep_only

    def tips_only(n):
        """Fix 1 as a probe: the guides' last points read in bulk (the same answers)."""
        from apps.houdini import grooming_masks as gm
        t = clock()
        slots, scalp = grooming_rig._cooked(n, grooming_rig.NODE_RIG_SLOTS), grooming_rig._cooked(
            n, grooming_rig.NODE_IN_SCALP)
        pts = scalp.pointFloatAttribValues("P")
        cx, unit = grooming_rig.rig.scalp_place(pts)[0], grooming_rig._unit_cm(n)
        P = np.frombuffer(slots.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
        vprim, vpoint = gm._vertex_tables(slots)
        last = dict(zip(vprim.tolist(), vpoint.tolist()))
        out = {int(lid): grooming_rig.rig.auto_side([P[last[k]].tolist()], cx, unit)
               for k, lid in enumerate(slots.primIntAttribValues("lock_id")) if lid >= 0 and k in last}
        SPENT["adapter.rig_auto_sides"] = SPENT.get("adapter.rig_auto_sides", 0.0) + 1000.0 * (clock() - t)
        return out

    def keep_all(self, node_id, lock_id, mode, keys):
        """Fix 3 as a probe: no display copy is dropped."""

    for others in ("As displayed", "Ghost"):
        ga.set_others_mode(node, others)
        none()
        node.cook()
        yield 1500
        yield from run_case(f"{others}, tree click: none -> 1", to_none, lambda i: click(A[i]))
        yield from run_case(f"{others}, tree click: A -> B", to_a, lambda i: click(B[i]))
        yield from run_case(f"{others}, 1 -> none (deselect)", to_a, lambda i: none)

    ga.set_others_mode(node, "As displayed")
    ga.LockCache.keep_only = keep_all
    for i in range(N):                      # every lock's copies made once, then kept
        click(A[i])()
        none()
    yield 1500
    yield from run_case("As displayed + probe fix 3 (copies kept): none -> 1", to_none, lambda i: click(A[i]))
    ga.LockCache.keep_only = original_keep

    ga.rig_auto_sides = tips_only
    yield from run_case("As displayed + probe fix 1 (Side bulk): A -> B", to_a, lambda i: click(B[i]))
    ga.LockCache.keep_only = keep_all
    for i in range(N):
        click(A[i])()
        none()
    yield 1500
    yield from run_case("As displayed + probe fix 1 and 3: none -> 1", to_none, lambda i: click(A[i]))
    ga.LockCache.keep_only = original_keep
    ga.rig_auto_sides = original_sides

    # ---- the viewport's pick (Edit points, its Select step) ----
    none()
    node.cook()
    c.set_tool(pk.TOOL_POINTS)
    yield 3000
    st = gps.running()
    R["state_running"] = st is not None
    if st is None:
        log("Edit points' state is not running: viewport picks skipped")
    else:
        def pick(ids):
            return lambda: st._write_picks(pk.Picks(ids), "probe")

        for label, start_ids, end_ids in (("viewport pick: none -> 1", lambda i: [], lambda i: [A[i]]),
                                          ("viewport pick: A -> B", lambda i: [A[i]], lambda i: [B[i]])):
            got = []
            for i in range(N + 1):
                pick(start_ids(i % N))()
                yield 1500
                got.append((yield from sample(pick(end_ids(i % N)))))
                yield 100
            report(label, got[1:])
        # the click's hit test (before the pick is written)
        pick([])()
        yield 500
        times = []
        M, size = st._matrix()
        for i in range(N):
            t = clock()
            hit = st._lock_at(M, size, (size[0] * (0.4 + 0.03 * i), size[1] * 0.55), click=True)
            times.append(1000.0 * (clock() - t))
        R["hit_test_ms"] = med(times)
        R["state_mouse_ms"] = gps.STATS.get("mouse_ms", [])[-20:]
        log("hit test", R["hit_test_ms"], "ms; last hit", hit)
        c.set_tool(pk.TOOL_SELECT)
        yield 1500
    frame()[0].save(OUT + "/end.png")
    R["done"] = True
    log("done")


GEN = steps()


def advance():
    try:
        wait = next(GEN)
    except StopIteration:
        leave()
        return
    except Exception:
        R["error"] = traceback.format_exc()
        log("error", R["error"][-600:])
        leave()
        return
    QtCore.QTimer.singleShot(wait, lambda: hdefereval.executeDeferred(advance))


hdefereval.executeDeferred(advance)
