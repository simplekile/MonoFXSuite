"""The Cap tool in the viewport (hair shells D2, docs/plans/grooming_hair_shell_draw.md), a mode of the node's
viewer state (`grooming_points_state.PointsTool`), not a tool of its own record: Houdini's operation toolbar keeps
its four tools. The gestures are `cap_tool.CapSession` (pure, tested); this module only turns Houdini's events into
its calls, does the writes it answers (each one undo step, `grooming_shells`) and draws the picked cap:

  the cap at layer 1 as a faint fill (`CapMesh.draw_mesh`, cut finer than the scalp), its rings (one a key, white,
  the hovered or dragged one in the accent), the crown as a dot, the part as an accent line just over the cap
  (`cap_tool.part_line`). While a ring is dragged the rings and fill follow the keys being dragged (nothing is written
  until the release). The hint box and the prompt line are the Cap tool's own (`hud`).

Entered from the panel (`enter_cap`: "+ Cap", a cap row's Edit); Enter / Esc, another tool or another node end it.
NOT CHECKED IN THE GUI (no Houdini GUI in this task): the pure part is pytest's, the writes are hython's.
"""
from __future__ import annotations

import traceback

import hou

from tools.fx.grooming import cap_tool, points_keys as pk, shells

ACCENT_RGB = (0.357, 0.549, 1.0)     # #5b8cff, the panel's accent
WHITE = (1.0, 1.0, 1.0)
FILL_ALPHA = 0.2                     # decided with the user (point 5): 20 % cap fill
CAP = {"node": "", "session": None, "kind": "cap"}  # the mode: the node's path while on; kind "sheet": the Sheet tool (D3)


def on(node=None) -> bool:
    if not CAP["node"]:
        return False
    return node is None or (node is not None and node.path() == CAP["node"])


def _ps():
    from apps.houdini import grooming_points_state as ps
    return ps


def _gs():
    from apps.houdini import grooming_shells as gs
    return gs


def session() -> cap_tool.CapSession | None:
    s = CAP["session"]
    return s if isinstance(s, cap_tool.CapSession) else None


def _sheet():
    from apps.houdini import grooming_sheet_state as ss
    return ss


def is_sheet() -> bool:
    return bool(CAP["node"]) and CAP.get("kind") == "sheet"


def enter(node, shell_id=None, kind: str = "cap") -> bool:
    """The Cap tool (kind "cap") or the Sheet tool ("sheet", D3) on this node; `shell_id` the shell to edit (None:
    the next click / drag makes one)."""
    ps = _ps()
    cap_tool.VIEW.picked = None if shell_id is None else int(shell_id)
    CAP["node"] = node.path()
    CAP["kind"] = "sheet" if kind == "sheet" else "cap"
    unit = max(float(node.evalParm("unit_cm")), 1e-9)
    if CAP["kind"] == "sheet":
        from tools.fx.grooming import sheet_tool
        CAP["session"] = sheet_tool.SheetSession(unit, ps._ui_scale())
    else:
        CAP["session"] = cap_tool.CapSession(unit, ps._ui_scale())
    ok = ps._enter(node, pk.TOOL_SELECT, [])
    state = ps.running()
    if state is not None:
        redraw(state)
    if CAP["kind"] == "sheet":
        ps._say("MONO Grooming: Sheet. " + ("Drag a corner, the length point or a bend handle; Ctrl + drag down from"
                                            " the line for another sheet; Enter when done" if shell_id is not None
                                            else "Drag across the scalp for the sheet's line"))
        return ok
    ps._say("MONO Grooming: Cap. " + ("Drag a ring up or down for its height, Shift + drag for its distance; click the"
                                      " scalp for a key, P for a part, Enter when done" if shell_id is not None
                                      else "Click the crown of the new cap on the scalp"))
    return ok


def leave(why: str = "") -> None:
    if not CAP["node"]:
        return
    kind = CAP.get("kind")
    CAP["node"], CAP["session"], CAP["kind"] = "", None, "cap"
    state = _ps().running()
    if state is not None:
        _sheet().hide(state)
        for d in _drawables(state, create=False):
            try:
                d.show(False)
            except hou.Error:
                pass
    if state is not None:
        try:
            state._hud_sent = None             # Edit points' rows go up again
            state.queue_show()
        except Exception:
            pass
    if why:
        _ps()._say(f"MONO Grooming: {'Sheet' if kind == 'sheet' else 'Cap'} tool ended, {why}")


def hud(state) -> tuple[dict, dict, str]:
    """The hint box (template, values) and the prompt line while the Cap tool is on (lead 105, 2026-12-12: they still
    read Edit points)."""
    if is_sheet():
        return _sheet().hud(state)
    s = session()
    sh = _picked(state) if state is not None and state.node is not None else None
    part = bool(s is not None and s.part_mode)
    return (cap_tool.hud_template(sh is not None, part), cap_tool.hud_values(s, sh, getattr(state, "unit", 100.0)),
            cap_tool.prompt_text(sh is not None, part))


# ------------------------------------------------------------------------------------------------ drawing
def _drawables(state, create: bool = True) -> list:
    got = getattr(state, "cap_drawables", None)
    if got is None and create:
        ps = _ps()
        v, G = state.scene_viewer, hou.drawableGeometryType
        dot = hou.drawableGeometryPointStyle.SmoothCircle
        got = [ps._geo_drawable(v, G.Face, "cap_fill", color1=ps._vec4(ACCENT_RGB, FILL_ALPHA), use_cd=False),
               ps._geo_drawable(v, G.Line, "cap_rings", line_width=2.5),
               ps._geo_drawable(v, G.Point, "cap_crown", style=dot, radius=6.0, color1=ps._vec4(WHITE),
                                use_cd=False),
               ps._geo_drawable(v, G.Line, "cap_part", color1=ps._vec4(ACCENT_RGB), line_width=4.0, use_cd=False)]
        for d in got:
            d.setTransform(state.xf)
        state.cap_drawables = got
        state.drawables.extend(got)
    return got or []


def _picked(state):
    sid = cap_tool.VIEW.picked
    if sid is None or state.node is None:
        return None
    sh = _ps()._ga().read_data(state.node).shell(int(sid))
    return sh if sh is not None and sh.kind == "cap" else None


def _cap_mesh(state, sh):
    """The cap with the keys on screen (a drag's preview, else its own)."""
    gs = _gs()
    P, T = gs.scalp_mesh(state.node)
    keys = session().keys_now(sh) if session() is not None else sh.keys
    return shells.CapMesh(sh.crown, keys, P, T, part=sh.part, centre=gs._centre(P), cm_per_unit=state.unit)


def rings_3d(state, sh, cap=None) -> list:
    """Each key's ring at layer 1 (polylines in node space); the crown key is its point."""
    np = _ps()._np()
    cap = cap or _cap_mesh(state, sh)
    out = []
    for r, _h in sorted(cap.keys):
        if r <= 0.05:
            top = cap.points(1.0)[int(np.argmin(np.linalg.norm(cap.V - cap.crown, axis=1)))]
            out.append([np.array([top, top])])
        else:
            out.append(cap_tool.ring_lines(cap, r, 1.0))
    return out


def project(state):
    """Node space -> (viewport px (n, 2), in front of the camera (n,))."""
    ps = _ps()
    M, _size = state._matrix()

    def f(X):
        s, w, _z = ps.pv.project(ps._np().atleast_2d(X), M)
        return s, w > 0
    return f


def ring_2d_at(state, cap):
    """The ring at a distance on the cap (layer 1) as screen polylines."""
    return lambda r: rings_2d(state, [cap_tool.ring_lines(cap, float(r), 1.0)])[0]


def slope(state, cap):
    """What a distance drag follows: the ring's point near the mouse and its px a cm (`cap_tool.ring_slope`)."""
    to_screen = project(state)
    return lambda r, mouse: cap_tool.ring_slope(cap, float(r), mouse, to_screen)


def rings_2d(state, rings) -> list:
    ps = _ps()
    M, _size = state._matrix()
    out = []
    for lines in rings:
        scr = []
        for line in lines:
            s, w, _z = ps.pv.project(line, M)
            scr.append(s[w > 0])
        out.append(scr)
    return out


def redraw(state) -> None:
    """The picked cap's fill, rings, crown and part (empty while none is picked or it is hidden)."""
    if is_sheet():
        return _sheet().redraw(state)
    ds = _drawables(state)
    fill, ring_d, crown_d, part_d = ds
    sh = _picked(state)
    if sh is None or sh.id in cap_tool.VIEW.hidden:
        for d in ds:
            d.setGeometry(hou.Geometry())
            d.show(on())
        state.cap_rings = []
        return
    try:
        cap = _cap_mesh(state, sh)
        g = hou.Geometry()
        Q, TT = cap.draw_mesh(1.0)
        pts = g.createPoints([tuple(map(float, p)) for p in Q])
        for a, b, c in TT:
            poly = g.createPolygon()
            for k in (a, b, c):
                poly.addVertex(pts[int(k)])
        fill.setGeometry(g)
        rings = rings_3d(state, sh, cap)
        state.cap_rings = rings
        s = session()
        hot = s.drag["i"] if s is not None and s.drag and "i" in s.drag else (s.hover if s is not None else None)
        polys, cols = [], []
        for i, lines in enumerate(rings):
            for line in lines:
                polys.append(list(line))
                cols.append(ACCENT_RGB if i == hot else WHITE)
        ring_d.setGeometry(state._lines(polys, colours=cols))
        cg = hou.Geometry()
        cg.createPoint().setPosition(hou.Vector3(*map(float, sh.crown)))
        crown_d.setGeometry(cg)
        stroke = (s.drag or {}).get("stroke") if s is not None else None
        line = stroke or (sh.part or {}).get("points")
        part_d.setGeometry(state._lines([cap_tool.part_line(cap, line)]) if line and len(line) > 1
                           else hou.Geometry())
        for d in ds:
            d.show(True)
    except Exception:
        _ps()._note(traceback.format_exc())
    try:
        state.queue_show()                     # the hint box follows the ring, the part mode, a new cap
    except Exception:
        pass
    state._redraw_viewport()


# ------------------------------------------------------------------------------------------------ events
def _do(state, act: dict) -> None:
    ps = _ps()
    if act.get("message"):
        ps._say("MONO Grooming: " + act["message"])
    write = act.get("write")
    if write:
        name, kwargs = write
        kwargs = dict(kwargs)
        sid = kwargs.pop("shell_id", None)
        fn = getattr(ps._ga(), name)
        try:
            res = fn(state.node, sid, **kwargs) if sid is not None else fn(state.node, **kwargs)
        except (ValueError, KeyError) as e:
            ps._say(f"MONO Grooming: {e}", important=True)
            res = None
        if isinstance(res, dict):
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
    """`PointsTool._mouse` while the Cap tool is on."""
    if is_sheet():
        return _sheet().mouse(state, ui_event)
    s = session()
    if s is None or state.node is None:
        return False
    dev = ui_event.device()
    mx, my = float(dev.mouseX()), float(dev.mouseY())
    left = bool(dev.isLeftButton())
    o, d = state._ray(ui_event)
    hit, _n = state._skin_hit(o, d)
    sh = _picked(state)
    if state.cur is None and not left:
        if sh is not None:
            before = s.hover
            tip = s.hover_at(sh, rings_2d(state, getattr(state, "cap_rings", None) or rings_3d(state, sh)), (mx, my))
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
        rings = rings_2d(state, getattr(state, "cap_rings", None) or (rings_3d(state, sh) if sh else []))
        act = s.press(sh, (mx, my), hit, rings, shift=bool(dev.isShiftKey()), ctrl=bool(dev.isCtrlKey()))
        state.cur = {"kind": "cap"} if s.drag is not None else None
        _do(state, act)
        if ui_event.reason() == hou.uiEventReason.Picked and state.cur is not None:   # press and release as one
            state.cur = None
            _do(state, s.release(sh))
        return True
    if left:
        slide = None
        if s.drag is not None and s.drag.get("kind") == "distance" and sh is not None:
            slide = slope(state, _cap_mesh(state, sh))
        act = s.move(sh, (mx, my), hit, slide)
        if act.get("message"):
            state._prompt(act["message"])
        redraw(state)
        return True
    state.cur = None
    _do(state, s.release(sh))
    return True


def key(state, name: str) -> bool:
    """A key while the Cap tool is on; True when it was the Cap tool's."""
    name = (name or "").lower()
    name = {"return": "enter", "escape": "esc", "del": "delete"}.get(name, name)
    if is_sheet():
        return _sheet().key(state, name)
    s = session()
    if s is None:
        return False
    act = s.key(_picked(state), name)
    if act is None:
        return False
    if s.drag is None:
        state.cur = None
    _do(state, act)
    return True
