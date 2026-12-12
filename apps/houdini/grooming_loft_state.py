"""The Shell tool in the viewport (hair shells L2, docs/plans/grooming_hair_shell_draw.md sections 3-6, mockup A "the
cage"), a mode of the node's viewer state (`grooming_points_state.PointsTool`), as the D2 Cap tool it replaced:
Houdini's operation toolbar keeps its four tools. The gestures are `loft_tool.LoftSession` (pure, tested); this module
only turns Houdini's events into its calls, does the writes it answers (each one undo step, `grooming_shells`) and
draws the picked shell:

  the shell as a fill at 20 % (the others at 8 %), its cage (every section and column as a line, the hovered one in
  the accent), its points (white; picked and hovered in the accent; with Mirror X the picks' twins as amber rings),
  and its part as an accent line just over it. While a drag moves points the whole cage follows them (nothing is
  written until the release). The hint box and the prompt line are the Shell tool's own (`hud`).

Entered from the panel (`enter`: "+ Cap", "+ Sheet", a row's Edit); Enter / Esc, another tool or another node end it.
NOT CHECKED IN THE GUI (no Houdini GUI in this task): the pure part is pytest's, the writes are hython's.
"""
from __future__ import annotations

import traceback

import hou

from tools.fx.grooming import cap_tool, loft_tool, points_keys as pk, shells

ACCENT_RGB = (0.357, 0.549, 1.0)     # #5b8cff, the panel's accent
AMBER_RGB = (0.96, 0.69, 0.25)       # a pick's Mirror X twin
WHITE = (1.0, 1.0, 1.0)
FILL_ALPHA = 0.2                     # decided with the user (D2 point 5): 20 % fill
OTHER_ALPHA = 0.08
CAGE_RGB = (0.85, 0.85, 0.88)
LOFT = {"node": "", "session": None}  # the mode: the node's path while on


def on(node=None) -> bool:
    if not LOFT["node"]:
        return False
    return node is None or (node is not None and node.path() == LOFT["node"])


def _ps():
    from apps.houdini import grooming_points_state as ps
    return ps


def _gs():
    from apps.houdini import grooming_shells as gs
    return gs


def session() -> loft_tool.LoftSession | None:
    return LOFT["session"]


def enter(node, shell_id=None, start: str = "") -> bool:
    """The Shell tool on this node; `shell_id` the shell to edit, else `start` "cap" (the next click on the scalp is
    a new cap's crown) or "sheet" (the next drag across it a new sheet's line)."""
    ps = _ps()
    cap_tool.VIEW.picked = None if shell_id is None else int(shell_id)
    LOFT["node"] = node.path()
    LOFT["session"] = loft_tool.LoftSession(max(float(node.evalParm("unit_cm")), 1e-9), ps._ui_scale(),
                                            "" if shell_id is not None else (start or "cap"))
    ok = ps._enter(node, pk.TOOL_SELECT, [])
    state = ps.running()
    if state is not None:
        redraw(state)
    ps._say(loft_tool.prompt_text(session().mode(None if shell_id is None else True)))
    return ok


def leave(why: str = "") -> None:
    if not LOFT["node"]:
        return
    LOFT["node"], LOFT["session"] = "", None
    state = _ps().running()
    if state is not None:
        for d in _drawables(state, create=False):
            try:
                d.show(False)
            except hou.Error:
                pass
        try:
            state._hud_sent = None             # Edit points' rows go up again
            state.queue_show()
        except Exception:
            pass
    if why:
        _ps()._say(f"MONO Grooming: Shell tool ended, {why}")


def _picked(state):
    sid = cap_tool.VIEW.picked
    if sid is None or state.node is None:
        return None
    return _ps()._ga().read_data(state.node).shell(int(sid))


def _mesh(state, sh):
    return None if sh is None else _gs().mesh(state.node, sh.id)


def _matrix(state):
    return state._matrix()[0]


def hud(state) -> tuple[dict, dict, str]:
    """The hint box (template, values) and the prompt line while the Shell tool is on."""
    s = session()
    sh = _picked(state) if state is not None and state.node is not None else None
    mode = s.mode(sh) if s is not None else "edit"
    values = {}
    if sh is not None:
        values["shell"] = sh.name
        if mode == "part":
            values["part"] = "set" if sh.part else "none"
        elif mode == "edit" and s is not None:
            values["pick"] = s.readout or (f"{len(s.picks)} picked" if s.picks else "none")
    return loft_tool.hud_template(mode), values, loft_tool.prompt_text(mode)


# ------------------------------------------------------------------------------------------------ drawing
def _drawables(state, create: bool = True) -> list:
    got = getattr(state, "loft_drawables", None)
    if got is None and create:
        ps = _ps()
        v, G = state.scene_viewer, hou.drawableGeometryType
        dot = hou.drawableGeometryPointStyle.SmoothCircle
        ring = hou.drawableGeometryPointStyle.LinearCircle
        got = [ps._geo_drawable(v, G.Face, "loft_fill", color1=ps._vec4(ACCENT_RGB, FILL_ALPHA), use_cd=False),
               ps._geo_drawable(v, G.Face, "loft_others", color1=ps._vec4(CAGE_RGB, OTHER_ALPHA), use_cd=False),
               ps._geo_drawable(v, G.Line, "loft_cage", line_width=1.5),
               ps._geo_drawable(v, G.Point, "loft_points", style=dot, radius=5.0, color1=ps._vec4(WHITE),
                                use_cd=False),
               ps._geo_drawable(v, G.Point, "loft_picked", style=dot, radius=7.0, color1=ps._vec4(ACCENT_RGB),
                                use_cd=False),
               ps._geo_drawable(v, G.Point, "loft_twins", style=ring, radius=7.0, color1=ps._vec4(AMBER_RGB),
                                use_cd=False),
               ps._geo_drawable(v, G.Line, "loft_part", color1=ps._vec4(ACCENT_RGB), line_width=4.0, use_cd=False)]
        for d in got:
            d.setTransform(state.xf)
        state.loft_drawables = got
        state.drawables.extend(got)
    return got or []


def _faces(X, T) -> hou.Geometry:
    g = hou.Geometry()
    pts = g.createPoints([tuple(map(float, p)) for p in X])
    for a, b, c in T:
        poly = g.createPolygon()
        for k in (a, b, c):
            poly.addVertex(pts[int(k)])
    return g


def _dots(X) -> hou.Geometry:
    g = hou.Geometry()
    if len(X):
        g.createPoints([tuple(map(float, p)) for p in X])
    return g


def redraw(state) -> None:
    """The picked shell's fill, cage, points and part, the other shells' faint fills."""
    ds = _drawables(state)
    fill, others, cage, dots, picked_d, twins_d, part_d = ds
    s = session()
    sh = _picked(state)
    try:
        data = _ps()._ga().read_data(state.node)
        rest = [o for o in data.shells if (sh is None or o.id != sh.id) and o.id not in cap_tool.VIEW.hidden]
        oX, oT, base = [], [], 0
        for o in rest:
            om = _gs().mesh(state.node, o.id, data)
            oX.append(om.P0)
            oT.append(om.T + base)
            base += len(om.P0)
        np = _ps()._np()
        others.setGeometry(_faces(np.concatenate(oX), np.concatenate(oT)) if oX else hou.Geometry())
        others.show(True)
        if sh is None or sh.id in cap_tool.VIEW.hidden:
            for d in (fill, cage, dots, picked_d, twins_d, part_d):
                d.setGeometry(hou.Geometry())
                d.show(on())
        else:
            m = _mesh(state, sh)
            apex, S = s.grid_now(m) if s is not None else loft_tool.grid_of(m)
            shown = m if s is None or s.preview is None else shells.LoftMesh(
                S, m.closed, apex, centre=m.centre, cm_per_unit=m.cm)
            fill.setGeometry(_faces(shown.P0, shown.T))
            hot = s.hover if s is not None else None
            polys, cols = [], []
            for line, poly in loft_tool.line_polys(m, apex, S):
                polys.append(list(poly))
                cols.append(ACCENT_RGB if hot == ("line", line) else CAGE_RGB)
            cage.setGeometry(state._lines(polys, colours=cols))
            keys = loft_tool.keys_of(apex, S)
            picks = set(s.picks) if s is not None else set()
            if hot is not None and hot[0] == "point":
                picks.add(tuple(hot[1]))
            dots.setGeometry(_dots([loft_tool.get(apex, S, k) for k in keys if k not in picks]))
            picked_d.setGeometry(_dots([loft_tool.get(apex, S, k) for k in keys if k in picks]))
            tw = set()
            if sh.mirror:
                tw = {loft_tool.twin(k, S.shape[1], m.closed) for k in picks} - picks
            twins_d.setGeometry(_dots([loft_tool.get(apex, S, k) for k in sorted(tw)]))
            stroke = (s.drag or {}).get("stroke") if s is not None and (s.drag or {}).get("kind") == "part" else None
            line = stroke or (sh.part or {}).get("points")
            part_d.setGeometry(state._lines([loft_tool.part_polyline(shown, line)]) if line and len(line) > 1
                               else hou.Geometry())
            for d in (fill, cage, dots, picked_d, twins_d, part_d):
                d.show(True)
    except Exception:
        _ps()._note(traceback.format_exc())
    try:
        state.queue_show()
    except Exception:
        pass
    state._redraw_viewport()


# ------------------------------------------------------------------------------------------------ events
def _do(state, act: dict) -> None:
    ps = _ps()
    s = session()
    if act.get("message"):
        ps._say("MONO Grooming: " + act["message"])
    write = act.get("write")
    if write:
        name, kwargs = write
        fn = getattr(ps._ga(), name)
        try:
            res = fn(state.node, **kwargs)
        except (ValueError, KeyError) as e:
            ps._say(f"MONO Grooming: {e}", important=True)
            res = None
        if isinstance(res, dict):
            if s is not None:
                s.after_write(name, res)
            if name in ("add_cap", "add_sheet"):
                cap_tool.VIEW.picked = res["id"]
            if res.get("message"):
                ps._say("MONO Grooming: " + res["message"])
            hook = pk.HOOKS.get("write") if hasattr(pk, "HOOKS") else None
            if callable(hook):
                try:
                    hook(state.node, res)
                except Exception:
                    pass
    if act.get("exit"):
        leave()
        ps._leave_viewer()
        return
    redraw(state)


def mouse(state, ui_event) -> bool:
    """`PointsTool._mouse` while the Shell tool is on."""
    s = session()
    if s is None or state.node is None:
        return False
    dev = ui_event.device()
    mxy = (float(dev.mouseX()), float(dev.mouseY()))
    left = bool(dev.isLeftButton())
    o, d = state._ray(ui_event)
    hit, _n = state._skin_hit(o, d)
    sh = _picked(state)
    m = _mesh(state, sh)
    M = _matrix(state)
    if state.cur is None and not left:
        before = s.hover
        tip = s.hover_at(sh, m, M, mxy) if sh is not None else ""
        if s.hover != before:
            redraw(state)
        if tip:
            state._prompt(tip)
        return False
    if state.cur is None:
        why = _ps()._keep_selected(state.node)
        if why:
            leave(why)
            _ps()._end(why)
            return False
        act = s.press(sh, m, M, mxy, hit, shift=bool(dev.isShiftKey()), ctrl=bool(dev.isCtrlKey()))
        state.cur = {"kind": "loft"} if s.drag is not None else None
        _do(state, act)
        if ui_event.reason() == hou.uiEventReason.Picked and state.cur is not None:   # press and release as one
            state.cur = None
            _do(state, s.release(sh, m, M, mxy, hit))
        return True
    if left:
        act = s.move(sh, m, M, mxy, hit)
        if act.get("message"):
            state._prompt(act["message"])
        redraw(state)
        return True
    state.cur = None
    _do(state, s.release(sh, m, M, mxy, hit))
    return True


def key(state, name: str) -> bool:
    """A key while the Shell tool is on; True when it was the Shell tool's."""
    s = session()
    if s is None:
        return False
    name = (name or "").lower()
    name = {"return": "enter", "escape": "esc", "del": "delete"}.get(name, name)
    sh = _picked(state)
    act = s.key(sh, _mesh(state, sh), name)
    if act is None:
        return False
    if s.drag is None:
        state.cur = None
    _do(state, act)
    return True


KEYS = ("p", "enter", "esc", "del", "delete", "backspace")
