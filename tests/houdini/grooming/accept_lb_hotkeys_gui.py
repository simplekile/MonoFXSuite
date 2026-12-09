"""MONO Grooming P5 from Select too (the user, 2026-12-06): REAL L / B presses in GUI Houdini.

Run only with the user's OK for GUI checks, on the SECONDARY monitor, holding the shared gui.lock, on its own
HOUDINI_USER_PREF_DIR, killing only the process it started (see t122's run_gui.sh):
    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<Helen scene.hiplc> ACCEPT_OUT=<out dir>
    houdini.exe -foreground accept_lb_hotkeys_gui.py
Checks: L / B bound in h.pane.gview from the suite's config/Hotkeys; then over the viewport in Houdini's Select with
the node selected: L -> Draw lock; B with no paint layer selected says why and changes nothing; with the node only
displayed: L -> Draw lock; the panel with a paint layer selected: B -> Paint, B again -> off; in another SOP network
without a groom: L / B change nothing and say how; F3 (a SideFX default of the same context) still works.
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


def state():
    from tools.fx.grooming import points_keys as pk
    return {"current": viewer().currentState(), "tool": pk.STATE.tool}


def over_viewport():
    """The viewport's middle (Qt global px)."""
    c = viewer().qtScreenGeometry().center()
    return float(c.x()), float(c.y())


def g_move(gp, n=6, ms=14):
    p = QtGui.QCursor.pos()
    a = (float(p.x()), float(p.y()))
    for i in range(1, n + 1):
        f = i / float(n)
        ri.move(a[0] + (gp[0] - a[0]) * f, a[1] + (gp[1] - a[1]) * f)
        yield ms


def press(key, settle=900):
    yield from g_move(S["vp"])
    yield 150
    ri.tap(key)
    yield settle


def s0_open():
    mw = hou.qt.mainWindow()
    if SECOND is None:
        raise ri.Abort("no secondary monitor")
    g = SECOND.availableGeometry()
    mw.showNormal()
    mw.setGeometry(g.x() + 8, g.y() + 40, g.width() - 16, g.height() - 48)
    pump()
    RES["window_screen"] = mw.screen().name()
    ga, node = lib.open_scene(SUITE, SCENE)
    lib.fresh(ga, node)
    for o in hou.node("/obj").children():
        o.setDisplayFlag(o == node.parent())
    node.cook(force=True)
    S.update(ga=ga, node=node)
    v = viewer()
    v.setPwd(node.parent())
    v.setCurrentState("select")
    node.setSelected(True, clear_all_selected=True)
    pump(10)
    yield 3000                                    # the deferred registration (points state)
    from apps.houdini import grooming_workspace as gw
    from tools.fx.grooming import workspace as ws
    S.update(gw=gw, ws=ws)
    assigned = {e: sorted(str(k) for k in hou.hotkeys.assignments(ws.HOTKEY_CONTEXT, ws.hotkey_symbol(t)))
                for e, _k, t, _l in ws.HOTKEYS}
    check("h0_bound_from_the_suite", assigned == {"draw": ["L"], "paint": ["B"]}
          and all(hou.shelves.tool(t) is not None for _e, _k, t, _l in ws.HOTKEYS),
          assigned=assigned, overrides_file=os.path.exists(os.path.join(
              os.environ.get("HOUDINI_USER_PREF_DIR", ""), "Houdini.keymap2.overrides")))
    cg = SECOND.geometry()
    ri.user32.SetCursorPos(int(cg.center().x()), int(cg.center().y()))
    q = QtGui.QCursor.pos()
    ri.OFFSET[:] = [int(cg.center().x()) - q.x(), int(cg.center().y()) - q.y()]
    ri.LAST[0] = ri.cursor()
    S["vp"] = over_viewport()
    # foreground: a real click on our own title bar
    ri.raise_top(int(mw.winId()))
    yield 400
    r = viewer().qtScreenGeometry()            # a click on our own viewport's corner (the node is selected again)
    ri.activate(float(r.left() + 30), float(r.bottom() - 30))
    yield 600
    if not ri.foreground_ours():
        raise ri.Abort("Houdini did not come to the front")
    node.setSelected(True, clear_all_selected=True)
    viewer().setCurrentState("select")
    yield 500


def watch():
    """Every hotkey() call and every status line it sets, in S["calls"] / S["said"]."""
    gw = S["gw"]
    calls, said = S.setdefault("calls", []), S.setdefault("said", [])
    orig, status = gw.hotkey, gw._status

    def spy(entry):
        calls.append(entry)
        return orig(entry)

    def spy_status(text, error=False):
        said.append(text)
        return status(text, error)
    gw.hotkey, gw._status = spy, spy_status
    # the shelf tools' scripts call grooming_workspace.hotkey through the module: the spy is what runs
    yield 100


def s1_selected():
    """Select, the node selected: L -> Draw lock. In Draw lock L is the points state's own key (tool_draw), which
    stays on Draw lock: only checked to run no hotkey() of ours."""
    yield from watch()
    node = S["node"]
    viewer().setCurrentState("select")
    node.setSelected(True, clear_all_selected=True)
    yield 500
    before = state()
    n0 = len(S["calls"])
    yield from press("l")
    after_l = state()
    n1 = len(S["calls"])
    yield from press("l")
    after_ll = state()
    check("h1_l_from_select_draws", before["current"] == "select" and after_l["tool"] == "draw"
          and "grooming" in after_l["current"] and S["calls"][n0:n1] == ["draw"] and len(S["calls"]) == n1
          and after_ll["tool"] == "draw", before=before, after_l=after_l, after_l_again=after_ll,
          calls=S["calls"][n0:], errors=S["gw"]._kept().get("errors", [])[-2:])


def s2_b_without_a_paint_layer():
    """Select, no panel: B runs Paint, which needs a paint layer selected in the panel; it says so on the status line
    and changes nothing (the radial menu's Paint does the same)."""
    viewer().setCurrentState("select")
    S["node"].setSelected(True, clear_all_selected=True)
    yield 500
    before, n0, m0 = state(), len(S["calls"]), len(S["said"])
    yield from press("b", settle=1200)
    after = state()
    said = S["said"][m0:]
    check("h2_b_without_a_paint_layer_says_why", S["calls"][n0:] == ["paint"] and after == before
          and any("paint layer" in t for t in said), before=before, after=after, said=said, calls=S["calls"][n0:])


def s3_b_paints_the_panel_layer():
    """The MONO_Grooming desktop's panel on the node with a paint layer selected; Select again: B -> Paint on that
    layer, B again (Paint's state binds only F, so the viewer's B is ours) -> Paint off."""
    from tools.fx.grooming import controller as ctl
    node = S["node"]
    hou.ui.desktop("MONO_Grooming").setAsCurrent()
    pump(10)
    yield 2500
    panels = ctl.live_panels()
    if not panels:
        raise ri.Abort("no docked panel after the MONO_Grooming desktop")
    _ui, c = panels[-1]
    if c.node is None or c.node.path() != node.path():
        c.set_node(node)
    data = c.data()
    layer = next((m for m in data.masks if m.kind == "paint"), None)
    made = None
    if layer is None:
        dens = [m for m in data.masks if m.kind in ("density", "influence")]
        if not dens:                                # helen_v01 has none: one undoable layer for the check
            did = c.add_density_layer()
            if did is None:
                raise ri.Abort("could not add a density layer")
            dens = [c.data().mask(did)]
        c.select_layer(dens[0].id)
        made = c.add_mask_layer("paint")
        layer = c.data().mask(made)
    c.select_layer(layer.id)
    S["c"] = c
    r = viewer().qtScreenGeometry()
    S["vp"] = over_viewport()
    ri.activate(float(r.left() + 30), float(r.bottom() - 30))
    yield 600
    viewer().setCurrentState("select")
    node.setSelected(True, clear_all_selected=True)
    yield 500
    n0 = len(S["calls"])
    yield from press("b", settle=1500)
    on = c.paint_layer_id
    cur_on = viewer().currentState()
    yield from press("b", settle=1500)
    off = c.paint_layer_id
    check("h3_b_from_select_paints_the_selected_layer", on == layer.id and off is None
          and S["calls"][n0:] == ["paint", "paint"], layer=layer.id, made=made, paint_on=on, state_on=cur_on,
          paint_after_b_again=off, state_off=viewer().currentState(), calls=S["calls"][n0:],
          said=S["said"][-3:])


def s4_displayed():
    """Not selected, only displayed: L -> Draw lock on the displayed node."""
    node = S["node"]
    viewer().setCurrentState("select")
    for n in hou.selectedNodes():
        n.setSelected(False)
    yield 600
    before, was_selected, n0 = state(), node.isSelected(), len(S["calls"])
    yield from press("l")
    after = state()
    check("h4_l_with_the_node_only_displayed", after["tool"] == "draw" and not was_selected
          and S["calls"][n0:] == ["draw"], before=before, after=after, calls=S["calls"][n0:])
    viewer().setCurrentState("select")
    yield 600


def s5_other_network():
    """Another SOP network, no groom: L / B leave the state alone and say how to use them; F3 (a SideFX default
    of the same context) still works, so the shipped bindings did not replace Houdini's."""
    geo = hou.node("/obj").createNode("geo", "lb_other")
    geo.createNode("box")
    v = viewer()
    v.setCurrentState("select")
    v.setPwd(geo)
    yield 800
    before, m0 = state(), len(S["said"])
    yield from press("l")
    yield from press("b")
    after = state()
    said = S["said"][m0:]
    pick0 = str(v.pickStyle())
    ri.VK.setdefault("f3", 0x72)
    yield from press("f3")
    pick1 = str(v.pickStyle())
    check("h5_no_groom_here_nothing_changes", after == before and after["tool"] not in ("draw", "paint")
          and said and all(t == S["ws"].NO_TARGET for t in said), before=before, after=after, said=said)
    check("h6_houdini_defaults_kept", pick1 != pick0, pick_before=pick0, pick_after_f3=pick1)


EXPECTED = 7                                       # h0-h6
STEPS = [s0_open, s1_selected, s2_b_without_a_paint_layer, s4_displayed, s3_b_paints_the_panel_layer, s5_other_network]


def run():
    it = iter(STEPS)

    def done():
        ri.release_all()
        RES["done"] = True
        RES["passed"] = (bool(RES["checks"]) and all(c["ok"] for c in RES["checks"].values())
                         and not RES.get("abort") and not RES.get("errors")
                         and len(RES["checks"]) == EXPECTED)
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
