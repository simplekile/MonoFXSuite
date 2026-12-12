"""MONO Grooming hair shells, D4: Draw lock on a shell, the viewport side (the pure part is
`tools/fx/grooming/shell_draw.py`). The points state's Draw tool hands its mouse here while a shell is picked in the
panel (and shown): the stroke lands on that shell at its layer, - / + step the layer with a readout, past the shell's
edge the stroke goes on in its tangent plane (dashed) and onto another shown shell, the live lock is a ribbon refitted
every `shell_draw.RIBBON_MS`, and the release draws the lock (`grooming_adapter.draw_lock`, one undo step) with the
strip's Smooth and Handles.

Shell-type agnostic: the surfaces come from `grooming_shells.mesh` through `shell_draw.layer_surface`; nothing here
reads a cap's keys or a sheet's line.
"""
from __future__ import annotations

import time

import hou

from tools.fx.grooming import cap_tool, points_keys as pk, shell_draw as sd

PICKED_ALPHA = 0.20      # the picked shell at 20 % with a rim, the others at 8 % (spec section 10)
OTHER_ALPHA = 0.08
SHELL_RGB = (0.36, 0.62, 1.0)
RIBBON_RGB = (1.0, 0.82, 0.35)
PAST_RGB = (0.75, 0.75, 0.8)

CACHE: dict = {}         # (node path, data text, layers, hidden) -> the surfaces


def _ps():
    from apps.houdini import grooming_points_state as ps
    return ps


def _gs():
    from apps.houdini import grooming_shells as gs
    return gs


def _np():
    import numpy as np
    return np


# ----------------------------------------------------------------------------------------------------- what is hit
def picked_shell(node):
    """The shell strokes land on: the panel's pick while Show shells is on and its eye is open, else None."""
    sid = cap_tool.VIEW.picked
    if node is None or sid is None or not cap_tool.VIEW.show or sid in cap_tool.VIEW.hidden:
        return None
    data = _ps()._ga().read_data(node)
    sh = data.shell(int(sid))
    return (sh, data) if sh is not None else None


def scalp_surface(node):
    """The rest scalp as a `shell_draw.Surface`, its normals outward (from the head's inside point)."""
    np = _np()
    gs = _gs()
    P, T = gs.scalp_mesh(node)
    N = sd.vertex_normals(P, T)
    if float(np.einsum("ij,ij->", N, P - gs._centre(P))) < 0:
        N = -N
    return sd.Surface(P, T, N, "scalp")


def surfaces(node):
    """(picked Surface, the other shown shells' Surfaces, scalp Surface, the picked shell's mesh), or None."""
    got = picked_shell(node)
    if got is None:
        return None
    sh, data = got
    V = cap_tool.VIEW
    key = (node.path(), _ps()._ga().data_text(node), tuple(sorted(V.layers.items())), tuple(sorted(V.hidden)))
    if CACHE.get("key") == key:
        return CACHE["value"]
    gs = _gs()
    mesh = gs.mesh(node, sh.id, data)
    picked = sd.layer_surface(mesh, V.layer(sh), sh.name, sh.id)
    others = []
    for o in data.shells:
        if o.id == sh.id or o.id in V.hidden:
            continue
        try:
            others.append(sd.layer_surface(gs.mesh(node, o.id, data), V.layer(o), o.name, o.id))
        except (KeyError, ValueError, TypeError):
            continue
    value = (picked, others, scalp_surface(node), mesh)
    CACHE.clear()
    CACHE.update(key=key, value=value)
    return value


def active(state) -> bool:
    return pk.STATE.tool == pk.TOOL_DRAW and picked_shell(state.node) is not None


def hud_shell(state) -> str:
    """The shell Draw lands on, for the HUD's "Draw a lock on <shell>" ("" = from the skin; lead 105's GUI test: the HUD
    said "from the skin" while a shell was picked)."""
    try:
        got = picked_shell(state.node) if pk.STATE.tool == pk.TOOL_DRAW else None
    except Exception:
        return ""
    return got[0].name if got else ""


def hud_layer(state) -> str:
    got = picked_shell(state.node) if state.node is not None else None
    if got is None:
        return ""
    s = surfaces(state.node)
    layer = cap_tool.VIEW.layer(got[0])
    return sd.layer_text(s[3], layer) if s else f"{layer:g}"


def _hud_follow(state) -> None:
    """A shell picked or dropped in the panel while Draw is on: the HUD's template follows (on the next mouse move)."""
    now = hud_shell(state)
    if getattr(state, "hud_shell_sent", None) != now:
        state.hud_shell_sent = now
        if hasattr(state, "_hud_template"):
            state._hud_template()


# ----------------------------------------------------------------------------------------------------- drawables
def _drawables(state):
    got = getattr(state, "shell_draw_drawables", None)
    if got is None:
        ps = _ps()
        v, G = state.scene_viewer, hou.drawableGeometryType
        got = {"picked": ps._geo_drawable(v, G.Face, "sd_picked", color1=ps._vec4(SHELL_RGB, PICKED_ALPHA),
                                          use_cd=False),
               "others": ps._geo_drawable(v, G.Face, "sd_others", color1=ps._vec4(SHELL_RGB, OTHER_ALPHA),
                                          use_cd=False),
               "ribbon": ps._geo_drawable(v, G.Face, "sd_ribbon", color1=ps._vec4(RIBBON_RGB, 0.85), use_cd=False),
               "past": ps._geo_drawable(v, G.Line, "sd_past", color1=ps._vec4(PAST_RGB), line_width=2.0,
                                        use_cd=False, style=hou.drawableGeometryLineStyle.Dash2),
               "dots": ps._geo_drawable(v, G.Point, "sd_dots", color1=ps._vec4((1.0, 1.0, 1.0)), use_cd=False,
                                        style=hou.drawableGeometryPointStyle.SmoothCircle, radius=5.0)}
        for d in got.values():
            d.setTransform(state.xf)
        state.shell_draw_drawables = got
        state.drawables.extend(got.values())
    return got


def _tri_geo(P, T):
    g = hou.Geometry()
    if len(P) and len(T):
        g.createPoints([tuple(map(float, p)) for p in P])
        g.createPolygons([tuple(int(i) for i in t) for t in T])
    return g


def _line_geo(P):
    g = hou.Geometry()
    if len(P) > 1:
        pts = g.createPoints([tuple(map(float, p)) for p in P])
        poly = g.createPolygon(is_closed=False)
        for p in pts:
            poly.addVertex(p)
    return g


def _point_geo(P):
    g = hou.Geometry()
    if len(P):
        g.createPoints([tuple(map(float, p)) for p in P])
    return g


def redraw(state) -> None:
    """The picked shell, the other shown ones, and while drawing the live lock, its handles and the dashed part."""
    ds = _drawables(state)
    got = surfaces(state.node) if state.node is not None else None
    if got is None:
        hide(state)
        return
    picked, others, _scalp, _mesh = got
    np = _np()
    ds["picked"].setGeometry(_tri_geo(picked.P, picked.T))
    if others:
        P = np.concatenate([o.P for o in others])
        base = np.cumsum([0] + [len(o.P) for o in others[:-1]])
        T = np.concatenate([o.T + b for o, b in zip(others, base)])
        ds["others"].setGeometry(_tri_geo(P, T))
    else:
        ds["others"].setGeometry(hou.Geometry())
    live = getattr(state, "shell_live", None) or {}
    ds["ribbon"].setGeometry(_tri_geo(*live["ribbon"]) if live.get("ribbon") else hou.Geometry())
    ds["dots"].setGeometry(_point_geo(live.get("handles", ())))
    ds["past"].setGeometry(_line_geo(live.get("past", ())))
    for d in ds.values():
        d.show(True)


def hide(state) -> None:
    for d in (getattr(state, "shell_draw_drawables", None) or {}).values():
        d.show(False)


# ----------------------------------------------------------------------------------------------------- the mouse
def _live(state, stroke: sd.ShellStroke, now: float, force: bool = False) -> None:
    """The live lock (P2): refit at most every RIBBON_MS, a ribbon of the strip's width and taper."""
    np = _np()
    last = getattr(state, "shell_live", None) or {}
    if not force and now - last.get("t", 0.0) < sd.RIBBON_MS / 1000.0:
        return
    rec = pk.STATE
    L = stroke.landed()
    out = {"t": now}
    if len(L.P) >= 3:
        S = sd.smooth_on(L, rec.smooth, state.unit)
        H, _gap = sd.handles_of(S, state.unit, rec.draw_handles)
        out["handles"] = H
        out["ribbon"] = sd.ribbon(H, L.N, rec.width_cm, rec.taper, state.unit)
        out["count"] = len(H)
    past = np.where(L.on < 0)[0]
    if len(past):
        out["past"] = L.P[max(0, past[0] - 1):]
    state.shell_live = out


def _readout(state, stroke: sd.ShellStroke | None = None) -> str:
    got = picked_shell(state.node)
    if got is None:
        return ""
    sh, _data = got
    s = surfaces(state.node)
    layer = cap_tool.VIEW.layer(sh)
    text = sd.layer_text(s[3], layer) if s else f"{layer:g}"
    if stroke is None:
        return f"Draw on {sh.name} {text}"
    live = getattr(state, "shell_live", None) or {}
    return sd.status_text(int(live.get("count", 0)), stroke.length_cm(), sh.name, text, stroke.past)


def mouse(state, left: bool, mx: float, my: float, o, d) -> bool:
    """The Draw tool's mouse while a shell is picked: press on the shell, drag, release draws the lock."""
    ps = _ps()
    c = state.cur
    if c is None:
        _hud_follow(state)
        redraw(state)
        if not left:
            return False
        why = ps._keep_selected(state.node)
        if why:
            ps._end(why)
            return False
        got = surfaces(state.node)
        picked, others, scalp, _mesh = got
        stroke = sd.ShellStroke(picked, scalp, others, state.unit)
        if not stroke.start(o, d):
            ps._say(f"MONO Grooming: start the lock on {picked.name}")
            return True
        state.cur = {"kind": "shell_draw", "t0": time.perf_counter(), "events": 0, "shell": stroke,
                     "last_px": (mx, my), "press_px": (mx, my), "moved": False}
        state.shell_live = {}
        return True
    stroke: sd.ShellStroke = c["shell"]
    c["events"] += 1
    c["moved"] = c["moved"] or pk.is_drag(c["press_px"], (mx, my))
    lx, ly = c["last_px"]
    if ((mx - lx) ** 2 + (my - ly) ** 2) ** 0.5 >= pk.STROKE_STEP_PX and stroke.add(o, d):
        c["last_px"] = (mx, my)
        _live(state, stroke, time.perf_counter())
        ps._say("MONO Grooming: " + _readout(state, stroke))
        redraw(state)
    if left:
        return True
    state.cur = None
    c["drag_s"] = time.perf_counter() - c["t0"]
    c["length_cm"] = stroke.length_cm()
    if not c["moved"] or c["length_cm"] < ps.DRAW_MIN_CM:
        ps._say("MONO Grooming: drag on the shell to draw a lock")
    else:
        rec = pk.STATE
        out = stroke.finish(rec.smooth)
        args = (out["stroke"].tolist(), rec.width_cm, rec.thick_cm, rec.taper)
        kw = {"handles": rec.draw_handles or None}
        res = state._write("draw", lambda: ps._ga().draw_lock(state.node, *args, **kw), c)
        c["result"], c["finish"] = res, {k: v for k, v in out.items() if k != "stroke"}
        if res:
            pk.update(lock_ids=[res["id"]])
    state.shell_live = {}
    c.pop("shell", None)
    ps.STATS["draws"].append(c)
    del ps.STATS["draws"][:-50]
    state.redraw()
    redraw(state)
    return True


def step(state, steps: int) -> bool:
    """- / + in Draw: the picked shell's layer, with the readout. True when a shell took it."""
    got = picked_shell(state.node)
    if got is None or state.cur is not None:
        return False
    sh, _data = got
    s = surfaces(state.node)
    if s is None:
        return False
    cap_tool.VIEW.layers[sh.id] = sd.layer_step(s[3], cap_tool.VIEW.layer(sh), steps)
    _ps()._say("MONO Grooming: " + _readout(state))
    if hasattr(state, "show"):
        state.show()                        # the HUD's Layer row
    redraw(state)
    return True
