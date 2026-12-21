"""t176 in GUI Houdini (no real mouse): the panel's X-ray off reaches the viewport while Edit points is on.

Run only with the user's OK, on the secondary monitor, own HOUDINI_USER_PREF_DIR, killing only the process it started:
    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<a COPY of helen_live_check_r2.hiplc> ACCEPT_OUT=<out dir>
    houdini.exe -foreground accept_xray_off_edit_gui.py
Writes <out>/accept_gui.json. The panel's X goes to the state through `set_xray_on` (controller.toggle_xray)."""
from __future__ import annotations

import json
import os
import sys
import traceback

SUITE = os.environ["ACCEPT_SUITE"].replace("\\", "/")
SCENE = os.environ["ACCEPT_SCENE"].replace("\\", "/")
OUT = os.environ["ACCEPT_OUT"].replace("\\", "/")
os.makedirs(OUT, exist_ok=True)
for _m in [k for k in list(sys.modules) if k in ("tools", "apps") or k.startswith(("tools.", "apps."))]:
    del sys.modules[_m]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

import accept_lib as lib  # noqa: E402

RES: dict = {"suite": SUITE, "checks": {}}
app = QtWidgets.QApplication.instance()


def save():
    open(OUT + "/accept_gui.json", "w", encoding="utf-8", newline="\n").write(json.dumps(RES, indent=1, default=str))


def run():
    def steps():
        mw = hou.qt.mainWindow()
        sec = next((s for s in app.screens() if s is not app.primaryScreen()), None)
        if sec is not None:
            g = sec.availableGeometry()
            mw.showNormal()
            mw.setGeometry(g.x() + 8, g.y() + 40, g.width() - 16, g.height() - 48)
        ga, node = lib.open_scene(SUITE, SCENE)
        from apps.houdini import grooming_points_state as gps
        from tools.fx.grooming import points_keys as pk
        RES["gps_file"] = gps.__file__
        lid = {lk.name: lk.id for lk in ga.read_data(node).locks}["hair_bang_01"]
        v = hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)
        v.setPwd(node.parent())
        v.setCurrentState("select")
        node.setSelected(True, clear_all_selected=True)
        yield 3000
        before = ga.xray_opacity(node)
        gps.set_xray_on(True)
        gps.enter_points(node, [lid], "edit")
        yield 2500
        def snap():
            return {"tool": pk.STATE.tool, "step": pk.STATE.step, "xray": ga.xray_opacity(node),
                    "focus": node.parm(ga.PARM_FOCUS).eval(), "view": gps.STATS.get("view")}
        on1 = snap()
        gps.set_xray_on(False)
        yield 1500
        off = snap()
        gps.set_xray_on(True)
        yield 1500
        on2 = snap()
        gps.set_xray_on(False)
        yield 800
        gps.exit_tool("accept")
        yield 1500
        end = {"xray": ga.xray_opacity(node)}
        strong = ga.config.XRAY_LEVELS["Strong"] if "Strong" in ga.config.XRAY_LEVELS else 0.25
        RES["before"] = before
        RES["snaps"] = dict(on1=on1, off=off, on2=on2, end=end)
        RES["checks"]["on_is_strong"] = on1["tool"] == "points" and abs(on1["xray"] - strong) < 1e-6
        RES["checks"]["off_is_not_strong_and_whole_groom"] = (abs(off["xray"] - before) < 1e-6 and off["focus"] in ("", "*")
                                                              and off["view"]["strong"] is False)
        RES["checks"]["on_again_strong"] = abs(on2["xray"] - strong) < 1e-6 and on2["view"]["strong"] is True
        RES["checks"]["left_edit_restores"] = abs(end["xray"] - before) < 1e-6
        RES["passed"] = all(RES["checks"].values())
        save()

    it = steps()

    def nxt():
        try:
            ms = next(it)
        except StopIteration:
            return
        except Exception:
            RES["error"] = traceback.format_exc()[-2500:]
            save()
            return
        QtCore.QTimer.singleShot(int(ms), nxt)

    QtCore.QTimer.singleShot(8000, nxt)


run()
