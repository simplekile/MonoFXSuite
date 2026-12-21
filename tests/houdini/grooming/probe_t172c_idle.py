"""t172c: what runs while Edit points sits idle, in a GUI Houdini (run through the fxhoudini MCP, two calls).

The user saw Houdini's CPU high and its status line flicker with Edit points on, no mouse moving. This probe counts
what can run by itself between two calls, with the mouse left alone:

    # 1st call (Edit points on, Display > Scalp on): load this file by path, keep it on hou.session
    import hou, importlib.util as u
    s = u.spec_from_file_location("probe_t172c", r"<suite>/tests/houdini/grooming/probe_t172c_idle.py")
    p = u.module_from_spec(s); s.loader.exec_module(p); hou.session.t172c = p; p.mark()
    # wait ~10 s, touch nothing; 2nd call:
    hou.session.t172c.report()      # -> dict, also written to $T172C_OUT

`report()` gives the process CPU over the wait (share of one core, from GetProcessTimes), the state's draws
(`STATS["ondraw"]`, present only in the t172c build), the panel's overlay redraws (`overlay_redraws`, t172c), the
overlays' drawables made meanwhile (ids in the adapter's `_OVERLAYS`), the state's prompt sends and HUD / bar / events.
Run it on the build before t172c and after, with the same scene, the same tool and Display settings.
"""
from __future__ import annotations

import ctypes
import json
import os
import time

import hou

_MARK: dict = {}


def _cpu_s() -> float:
    k = ctypes.windll.kernel32
    h = k.GetCurrentProcess()
    c, e, kt, ut = (ctypes.c_ulonglong() for _ in range(4))
    k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut))
    return (kt.value + ut.value) / 1e7


def _counters() -> dict:
    from apps.houdini import grooming_adapter as ga
    from apps.houdini import grooming_points_state as ps
    from tools.fx.grooming import controller as ctl
    st = ps.STATS
    panels = ctl.live_panels()
    over = [id(d) for ds in getattr(ga, "_OVERLAYS", {}).values() for d in ds]
    return {
        "t": time.perf_counter(), "cpu_s": _cpu_s(),
        "ondraw": st.get("ondraw"), "prompts": st.get("prompts"), "events": st.get("events"),
        "hud": len(st.get("hud", []) or []) if isinstance(st.get("hud"), list) else st.get("hud"),
        "overlay_redraws": [getattr(c, "overlay_redraws", None) for _ui, c in panels],
        "overlay_ids": over,
        "tool": [getattr(c, "tool", None) for _ui, c in panels],
        "overlays": [dict(getattr(c, "overlays", {}) or {}) for _ui, c in panels],
        "viewer_states": [p.currentState() for p in hou.ui.paneTabs() if p.type() == hou.paneTabType.SceneViewer],
    }


def mark() -> dict:
    _MARK.clear()
    _MARK.update(_counters())
    return {k: v for k, v in _MARK.items() if k != "overlay_ids"}


def report() -> dict:
    if not _MARK:
        raise RuntimeError("mark() first")
    now = _counters()
    wall = now["t"] - _MARK["t"]

    def delta(key):
        a, b = _MARK.get(key), now.get(key)
        return (b - a) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None

    out = {
        "wall_s": round(wall, 2),
        "cpu_core_share": round((now["cpu_s"] - _MARK["cpu_s"]) / max(wall, 1e-6), 3),
        "ondraw": delta("ondraw"), "prompts": delta("prompts"), "events": delta("events"),
        "overlay_redraws": [None if a is None or b is None else b - a
                            for a, b in zip(_MARK["overlay_redraws"], now["overlay_redraws"])],
        "overlay_drawables_replaced": len(set(_MARK["overlay_ids"]) ^ set(now["overlay_ids"])) // 2,
        "tool": now["tool"], "overlays": now["overlays"], "viewer_states": now["viewer_states"],
    }
    path = os.environ.get("T172C_OUT")
    if path:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(out, f, indent=1)
    return out
