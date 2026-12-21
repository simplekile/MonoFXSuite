"""MONO Grooming hair shells, D4: Draw lock on a shell, the viewport side (the pure part is
`tools/fx/grooming/shell_draw.py`). The points state's Draw tool hands its mouse here while a shell is picked in the
panel (and shown): the stroke lands on that shell at its layer, - / + step the layer with a readout, past the shell's
edge the stroke goes on in its tangent plane (dashed) and onto another shown shell, the live lock is a ribbon refitted
every `shell_draw.RIBBON_MS`, and the release draws the lock (`grooming_adapter.draw_lock`, one undo step) with the
strip's Smooth and Handles.

The Pen (P3, the user's pick A of three mockups, 2026-12-12; `shell_draw.PenLock`): O or the toolbar's Pen turns it on
in Draw, on the picked shell or, with none, on the view plane (the root on the scalp). A click places a handle (the first the root), a press on a placed handle drags it, Ctrl + click removes one,
Backspace the last, Enter or a double-click finishes (`grooming_adapter.pen_lock`, one undo step with the Mirror X
twin), Esc cancels the lock in progress. Between clicks the live ribbon runs through the handles to the cursor.

Shell-type agnostic: the surfaces come from `grooming_shells.mesh` through `shell_draw.layer_surface`; nothing here
reads a cap's keys or a sheet's line.
"""
from __future__ import annotations

import time

import hou

from tools.fx.grooming import cap_tool, points_keys as pk, points_view as pv, shell_draw as sd

PICKED_ALPHA = 0.20      # the picked shell at 20 % with a rim, the others at 8 % (spec section 10)
OTHER_ALPHA = 0.08
SHELL_RGB = (0.36, 0.62, 1.0)
RIBBON_RGB = (1.0, 0.82, 0.35)
PAST_RGB = (0.75, 0.75, 0.8)

CACHE: dict = {}         # (node path, data text, layers, hidden) -> the surfaces
SCALP: dict = {}         # the scalp Surface, by the arrays `grooming_shells.scalp_mesh` keeps


def _ps():
    from apps.houdini import grooming_points_state as ps
    return ps


def _gs():
    from apps.houdini import grooming_shells as gs
    return gs


def _shells():
    from tools.fx.grooming import shells
    return shells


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
    """The rest scalp as a `shell_draw.Surface`, its normals outward (from the head's inside point); kept while
    `grooming_shells.scalp_mesh` hands back the same arrays (the scalp has not cooked again)."""
    np = _np()
    gs = _gs()
    P, T = gs.scalp_mesh(node)
    got = SCALP.get("value")
    if got is not None and SCALP.get("key") == (id(P), id(T)):
        return got
    N = sd.vertex_normals(P, T)
    if float(np.einsum("ij,ij->", N, P - gs._centre(P))) < 0:
        N = -N
    value = sd.Surface(P, T, N, "scalp")
    SCALP.clear()
    SCALP.update(key=(id(P), id(T)), value=value, arrays=(P, T))      # the arrays kept: their ids stay theirs
    return value


def scalp_or_none(node):
    """The scalp Surface, or None when the node has none to read (no scalp wired)."""
    if node is None:
        return None
    try:
        return scalp_surface(node)
    except Exception:
        return None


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


def pen_blocker(node) -> str:
    """Why the Pen cannot place a handle: only a node without a scalp (`shell_draw.PEN_NEEDS_SCALP`); "" otherwise.
    With no shell picked the Pen works on the view plane (the user, 2026-12-12), whatever Show shells says."""
    return "" if scalp_or_none(node) is not None else sd.PEN_NEEDS_SCALP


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
    if not now and pk.STATE.pen:
        now = ("", pen_blocker(state.node))        # the Pen's "needs a shell" line follows its reason too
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
    live = getattr(state, "shell_live", None) or {}
    if got is None and not live:
        hide(state)
        return
    # t250 GUI: a Pen lock with no shell picked (root on the scalp, handles on the view plane) is drawn too; before,
    # no shell hid everything and the Pen showed nothing until the lock was finished
    picked, others = (got[0], got[1]) if got is not None else (None, [])
    np = _np()
    ds["picked"].setGeometry(_tri_geo(picked.P, picked.T) if picked is not None else hou.Geometry())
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


def mouse(state, left: bool, mx: float, my: float, o, d, ctrl: bool = False, alt: bool = False) -> bool:
    """The Draw tool's mouse while a shell is picked: press on the shell, drag, release draws the lock (the Pen:
    `pen_mouse`)."""
    if pk.STATE.pen or getattr(state, "pen_lock", None) is not None:
        return pen_mouse(state, left, mx, my, o, d, ctrl, alt)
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
        kw = {"handles": rec.draw_handles or None, "kind": rec.curve_kind}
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
    """- / + in Draw: the picked shell's layer, with the readout. True when a shell took it; with the Pen and no shell
    they do nothing and the line says so (True: taken)."""
    got = picked_shell(state.node)
    if got is None and pk.STATE.pen and pk.STATE.tool == pk.TOOL_DRAW:
        _ps()._say("MONO Grooming: " + sd.PEN_NO_LAYER)
        return True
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


# ----------------------------------------------------------------------------------------------------- the pen
def _pen_new(state):
    got = surfaces(state.node)
    if got is None:
        scalp = scalp_or_none(state.node)      # no shell picked: the root on the scalp, handles on the view plane
        if scalp is None:
            return None
        picked, others = None, []
    else:
        picked, others, scalp, _mesh = got
    pen = getattr(state, "pen_lock", None)
    if pen is None:
        pen = sd.PenLock(picked, scalp, others, state.unit)
        pen.kind = pk.STATE.curve_kind          # t250: the toolbar's Curve, for this lock
        state.pen_lock = pen
    else:
        pen.set_surfaces(picked, others)        # - / + since the last click: the next handles land on the new layer
    return pen


def _pen_screen(state, pen):
    """The placed handles on screen, px (None behind the eye)."""
    np = _np()
    if not len(pen):
        return []
    M, _size = state._matrix()
    S, w, _z = pv.project(np.asarray(pen.P, float), M)
    return [tuple(S[k]) if w[k] > 0 else (np.inf, np.inf) for k in range(len(S))]


def _pen_live(state, pen, o=None, d=None) -> None:
    """The live lock: the ribbon through the placed handles and, between clicks, the cursor's landing."""
    np = _np()
    rec = pk.STATE
    extra = None
    if o is not None and len(pen) and len(pen) < pk.config.HANDLES_MAX:
        got = pen.land(o, d, len(pen))
        extra = got
    H = pen.handles(extra[0] if extra else None)
    N = pen.normals(extra[1] if extra else None)
    out = {"t": time.perf_counter(), "handles": np.asarray(pen.handles()), "count": len(pen)}
    if len(H) >= 2:
        arms = pen.arms()
        if arms is not None and len(arms) < len(H):
            arms = arms + [[0.0] * 6] * (len(H) - len(arms))
        out["ribbon"] = sd.ribbon(H, N, rec.width_cm, rec.taper, state.unit, kind=pen.kind, arms=arms)
    past = [k for k, w in enumerate(pen.where) if w == "past"] + ([len(pen)] if extra and extra[2] == "past" else [])
    if past:
        out["past"] = H[max(0, past[0] - 1):past[-1] + 1]
    state.shell_live = out


def pen_readout(state) -> str:
    got = picked_shell(state.node)
    if got is None:
        pen = getattr(state, "pen_lock", None)
        if pen is None:
            return sd.pen_text(0, 0.0, "", "")
        return sd.pen_text(len(pen), pen.length_cm(), "", "")
    sh, _data = got
    s = surfaces(state.node)
    layer = cap_tool.VIEW.layer(sh)
    text = sd.layer_text(s[3], layer) if s else f"{layer:g}"
    pen = getattr(state, "pen_lock", None)
    if pen is None:
        return sd.pen_text(0, 0.0, sh.name, text)
    return sd.pen_text(len(pen), pen.length_cm(), sh.name, text, sum(w == "past" for w in pen.where))


def pen_mouse(state, left: bool, mx: float, my: float, o, d, ctrl: bool = False, alt: bool = False) -> bool:
    """Pen: a press places a handle (the first the root) or grabs a placed one (Ctrl: removes it), a drag moves the
    handle under the press (a new one too), a second press within PEN_DOUBLE_S where the first was finishes.
    t250, Curve Bezier: a drag right after placing a handle pulls its arms out instead (Alt: the out arm alone)."""
    ps = _ps()
    c = state.cur
    pen = getattr(state, "pen_lock", None)
    if c is None and not left:
        _hud_follow(state)
        if pen is not None:
            if time.perf_counter() - (getattr(state, "shell_live", None) or {}).get("t", 0.0) < sd.RIBBON_MS / 1000.0:
                return False
            _pen_live(state, pen, o, d)
        redraw(state)
        return False
    if c is None:
        why = ps._keep_selected(state.node)
        if why:
            ps._end(why)
            return False
        now = time.perf_counter()
        last = getattr(state, "pen_press", None)
        state.pen_press = (now, mx, my)
        if pen is not None and last is not None and now - last[0] <= sd.PEN_DOUBLE_S \
                and ((mx - last[1]) ** 2 + (my - last[2]) ** 2) ** 0.5 <= sd.PEN_GRAB_PX * ps._ui_scale():
            state.pen_press = None
            state.cur = {"kind": "shell_draw", "pen": "done", "press_px": (mx, my)}
            pen_finish(state)
            return True
        pen = _pen_new(state)
        if pen is None:
            ps._say("MONO Grooming: " + (pen_blocker(state.node) or "nothing to draw on"))
            state.cur = {"kind": "shell_draw", "pen": "done", "press_px": (mx, my)}
            return True
        k = pen.nearest(_pen_screen(state, pen), (mx, my), sd.PEN_GRAB_PX * ps._ui_scale())
        if k is not None and ctrl:
            if not pen.remove(k):
                ps._say("MONO Grooming: the root goes last (Esc cancels the lock)")
            state.cur = {"kind": "shell_draw", "pen": "done", "press_px": (mx, my)}
        elif k is not None:
            state.cur = {"kind": "shell_draw", "pen": "move", "k": k, "press_px": (mx, my)}
        else:
            if len(pen) >= pk.config.HANDLES_MAX:
                ps._say(f"MONO Grooming: {pk.config.HANDLES_MAX} handles at most: Enter finishes the lock")
                state.cur = {"kind": "shell_draw", "pen": "done", "press_px": (mx, my)}
                return True
            if not pen.click(o, d):
                ps._say("MONO Grooming: " + ("click the root on the head" if not len(pen) else "nothing under the click"))
                if not len(pen):
                    state.pen_lock = None
                state.cur = {"kind": "shell_draw", "pen": "done", "press_px": (mx, my)}
                return True
            state.cur = {"kind": "shell_draw", "pen": "pull" if pen.kind == sd.lock_curve.BEZIER else "move",
                         "k": len(pen) - 1, "press_px": (mx, my)}
        _pen_live(state, pen)
        ps._say("MONO Grooming: " + pen_readout(state))
        redraw(state)
        return True
    if c.get("pen") == "move" and pen is not None and pk.is_drag(c["press_px"], (mx, my)):
        if pen.move(c["k"], o, d):
            _pen_live(state, pen)
            redraw(state)
    if c.get("pen") == "pull" and pen is not None and pk.is_drag(c["press_px"], (mx, my)):
        if pen.pull(c["k"], o, d, both=not alt):
            _pen_live(state, pen)
            redraw(state)
    if left:
        return True
    state.cur = None
    if pen is not None:
        _pen_live(state, pen, o, d)
        ps._say("MONO Grooming: " + pen_readout(state))
    redraw(state)
    return True


def has_twin(state) -> bool:
    """A pen lock gets a Mirror X twin: the picked shell is Mirror X itself, or it has a twin shell (`mirror_of` either
    way); with no shell, the scalp lies about x = 0 (`shells.scalp_symmetric`, the dome's rule)."""
    got = picked_shell(state.node)
    if got is None:
        scalp = scalp_or_none(state.node)
        return scalp is not None and _shells().scalp_symmetric(scalp.P, state.unit)
    sh, data = got
    return bool(sh.mirror) or any(o.id != sh.id and (o.mirror_of == sh.id or sh.mirror_of == o.id)
                                  for o in data.shells)


def pen_finish(state) -> bool:
    """Enter / double-click: the lock with exactly the placed handles (and its Mirror X twin), one undo step."""
    ps = _ps()
    pen = getattr(state, "pen_lock", None)
    if pen is None:
        return False
    if len(pen) < 2:
        ps._say("MONO Grooming: the root and one handle at least (Esc cancels)")
        return True
    out = pen.finish()
    rec = pk.STATE
    H = out["handles"]
    twin = None
    off_middle = abs(float(H[0][0])) * state.unit > rec.width_cm
    no_twin = ""
    if has_twin(state) and off_middle:
        twin = pen.twin(H).tolist()            # a root on the middle (within a width of x = 0) has no twin
    elif off_middle and pen.free:
        no_twin = "; no Mirror X twin: the scalp is not symmetric about x = 0"
    c = {"kind": "pen", "t0": time.perf_counter(), "handles": len(H), "twin": twin is not None,
         "dip_mm": out["dip_mm"], "past": out["past"]}
    arms = pen.arms()
    res = state._write("pen", lambda: ps._ga().pen_lock(state.node, H.tolist(), rec.width_cm, rec.thick_cm, rec.taper,
                                                       twin=twin, kind=pen.kind, arms=arms), c)
    c["result"] = res
    if res and no_twin:
        res["message"] = res.get("message", "") + no_twin
        ps._say("MONO Grooming: " + res["message"])
    c["no_twin"] = bool(no_twin)
    state.pen_lock = None
    state.shell_live = {}
    if res:
        ids = [res["id"]] + ([res["twin"]["id"]] if res.get("twin") else [])
        pk.update(lock_ids=ids)
        if out["dip_mm"] > sd.GUARD_MM:
            ps._say(f"MONO Grooming: {res['message']}; its curve dips {out['dip_mm']:.1f} mm into the skin between "
                    "two handles: add a handle there", important=True)
    ps.STATS["draws"].append(c)
    del ps.STATS["draws"][:-50]
    state.redraw()
    redraw(state)
    return True


def pen_cancel(state) -> bool:
    """Esc with a pen lock in progress: it goes (nothing was written). False when there was none."""
    if getattr(state, "pen_lock", None) is None:
        return False
    state.pen_lock = None
    state.shell_live = {}
    state.cur = None
    _ps()._say("MONO Grooming: pen lock cancelled")
    redraw(state)
    return True


def pen_key(state, action: str) -> bool:
    """P (toggle), Enter (finish), Backspace (the last handle) in Draw on a shell."""
    ps = _ps()
    if action == "toggle":
        if state.cur is not None:
            return True
        on = not pk.STATE.pen
        if not on and getattr(state, "pen_lock", None) is not None:
            pen_finish(state)
        pk.update(pen=on)
        need = pen_blocker(state.node) if on else ""
        ps._say("MONO Grooming: " + (need if need else
                                     "Pen on: click the root, then each handle" if on else "Pen off: drag a lock"))
        if hasattr(state, "_hud_template"):
            state._hud_template()
        if hasattr(state, "show"):
            state.show()
        return True
    pen = getattr(state, "pen_lock", None)
    if pen is None or state.cur is not None:
        return action in ("finish", "back") and pk.STATE.pen
    if action == "finish":
        return pen_finish(state)
    if action == "back":
        pen.remove_last()
        if not len(pen):
            state.pen_lock = None
            state.shell_live = {}
        else:
            _pen_live(state, pen)
        ps._say("MONO Grooming: " + pen_readout(state))
        redraw(state)
        return True
    return False
