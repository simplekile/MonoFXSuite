"""The Sheet tool in the viewport (hair shells D3, docs/plans/grooming_hair_shell_draw.md section 3): the same mode of
the node's viewer state as the Cap tool (`grooming_cap_state.CAP`, kind "sheet"), so the points state's hooks need
nothing new. The gestures are `sheet_tool.SheetSession` (pure, tested); this module turns Houdini's events into its
calls, does the writes it answers (each ONE undo step, `grooming_shells.add_sheet` / `set_sheet`) and draws:

  the picked sheet at layer 0 as a faint fill with its rim, its line on the scalp, the corners and the length point
  as squares, the bend handles as dots, the spine down its middle (the bend reads from the side); a line drawn and
  waiting for its length, and the stroke being drawn. While a drag is held all of it follows the preview.

Entered from the panel ("+ Sheet", a sheet row's Edit). NOT CHECKED IN THE GUI: hython drives it through a stand-in
state (`accept_shells.py --only sheet`).
"""
from __future__ import annotations

import traceback

import hou

from tools.fx.grooming import cap_tool, sheet_tool, shells

ACCENT_RGB = (0.357, 0.549, 1.0)
WHITE = (1.0, 1.0, 1.0)
FILL_ALPHA = 0.2


def _cs():
    from apps.houdini import grooming_cap_state as cs
    return cs


def _ps():
    return _cs()._ps()


def _gs():
    return _cs()._gs()


def session() -> sheet_tool.SheetSession | None:
    s = _cs().CAP.get("session")
    return s if isinstance(s, sheet_tool.SheetSession) else None


def hud(state) -> tuple[dict, dict, str]:
    s = session()
    sh = picked(state) if state is not None and getattr(state, "node", None) is not None else None
    pending = bool(s is not None and s.pending is not None)
    text = getattr(state, "sheet_text", "") if state is not None else ""
    return (sheet_tool.hud_template(sh is not None, pending), sheet_tool.hud_values(s, sh, text),
            sheet_tool.prompt_text(sh is not None, pending))


def picked(state):
    sid = cap_tool.VIEW.picked
    if sid is None or state.node is None:
        return None
    sh = _ps()._ga().read_data(state.node).shell(int(sid))
    return sh if sh is not None and sh.kind == "sheet" else None


def line_of(state, sh):
    data = _ps()._ga().read_data(state.node)
    return [list(p) for p in shells.resolve_line(sh, data.shells_by_id())]


def mesh_of(state, shown: dict):
    """The sheet as shown (the drag's preview, else as stored)."""
    P, _T = _gs().scalp_mesh(state.node)
    return shells.SheetMesh(shown["line"], shown["bottom"], shown.get("bend") or (), centre=_gs()._centre(P),
                            cm_per_unit=state.unit)


def plane_at(state):
    """P -> plane(mouse): the point on the view plane through P under the mouse (the viewport's own projection)."""
    ps = _ps()
    np = ps._np()
    M, _size = state._matrix()

    def at(P):
        _s, _w, z = ps.pv.project(np.atleast_2d(P), M)
        return lambda m: ps.pv.unproject(np.array([m], float), z[:1], M)[0]
    return at


def slope(state, sh):
    """Bend handle i's screen slope with a given bend (`sheet_tool.push_slope`)."""
    to_screen = _cs().project(state)
    line = line_of(state, sh)

    def f(i, bend):
        m = mesh_of(state, {"line": line, "bottom": sh.bottom, "bend": bend})
        ts, _v = shells.bend_values(bend)
        return sheet_tool.push_slope(m, ts[i], to_screen)
    return f


def screen(state, sh, shown=None):
    """(handles on screen (corners, length point, then bend handles; None behind the eye), the line on screen)."""
    np = _ps()._np()
    shown = shown or session().shown(sh, line_of(state, sh))
    m = mesh_of(state, shown)
    H = sheet_tool.handles_3d(m, shown["bottom"], shown["bend"])
    to_screen = _cs().project(state)
    S, ok = to_screen(np.stack([h["P"] for h in H]))
    handles = [S[k] if ok[k] else None for k in range(len(H))]
    L, okl = to_screen(shells.curve_through(shown["line"], np.linspace(0, 1, 33)))
    return handles, L[okl]


# ------------------------------------------------------------------------------------------------ drawing
def _drawables(state, create: bool = True) -> list:
    got = getattr(state, "sheet_drawables", None)
    if got is None and create:
        ps = _ps()
        v, G = state.scene_viewer, hou.drawableGeometryType
        got = [ps._geo_drawable(v, G.Face, "sheet_fill", color1=ps._vec4(ACCENT_RGB, FILL_ALPHA), use_cd=False),
               ps._geo_drawable(v, G.Line, "sheet_lines", line_width=2.5),
               ps._geo_drawable(v, G.Point, "sheet_corners", style=hou.drawableGeometryPointStyle.LinearSquare,
                                radius=6.0),
               ps._geo_drawable(v, G.Point, "sheet_bend", style=hou.drawableGeometryPointStyle.SmoothCircle,
                                radius=6.0)]
        for d in got:
            d.setTransform(state.xf)
        state.sheet_drawables = got
        state.drawables.extend(got)
    return got or []


def hide(state) -> None:
    for d in _drawables(state, create=False):
        try:
            d.show(False)
        except hou.Error:
            pass


def _points(state, P, colours):
    g = hou.Geometry()
    cd = g.addAttrib(hou.attribType.Point, "Cd", (1.0, 1.0, 1.0))
    for p, c in zip(P, colours):
        pt = g.createPoint()
        pt.setPosition(hou.Vector3(*map(float, p)))
        pt.setAttribValue(cd, tuple(map(float, c)))
    return g


def redraw(state) -> None:
    np = _ps()._np()
    ds = _drawables(state)
    fill, lines_d, corners_d, bend_d = ds
    s = session()
    sh = picked(state)
    try:
        polys, cols = [], []
        if s is not None and s.drag is not None and s.drag.get("kind") == "line" and len(s.drag["stroke"]) > 1:
            polys.append(s.drag["stroke"])
            cols.append(ACCENT_RGB)
        shown = None
        if s is not None and s.preview is not None:
            shown = s.preview
        elif sh is not None and sh.id not in cap_tool.VIEW.hidden:
            shown = s.shown(sh, line_of(state, sh))
        if s is not None and s.pending is not None:
            polys.append(list(shells.curve_through(s.pending, np.linspace(0, 1, 33))))
            cols.append(ACCENT_RGB)
        g = hou.Geometry()
        cp, bp, cc, bc = [], [], [], []
        if shown and shown.get("bottom"):
            m = mesh_of(state, shown)
            Q = m.G.reshape(-1, 3)
            pts = g.createPoints([tuple(map(float, p)) for p in Q])
            for a, b, c in m.tris:
                poly = g.createPolygon()
                for k in (a, b, c):
                    poly.addVertex(pts[int(k)])
            G = m.G
            for rim in (G[0, :], G[-1, :], G[:, -1], G[:, 0]):
                polys.append(list(rim))
                cols.append(WHITE)
            polys.append(list(sheet_tool.spine_line(m)))
            cols.append(ACCENT_RGB)
            hot = None
            if s.drag is not None and s.drag.get("kind") in ("point", "bend"):
                hot = s.drag.get("j") if s.drag["kind"] == "point" else 3 + s.drag["i"]
            elif s.hover is not None:
                hot = s.hover
            for k, h in enumerate(sheet_tool.handles_3d(m, shown["bottom"], shown["bend"])):
                (cp if k < 3 else bp).append(h["P"])
                (cc if k < 3 else bc).append(ACCENT_RGB if k == hot else WHITE)
        fill.setGeometry(g)
        lines_d.setGeometry(state._lines(polys, colours=cols) if polys else hou.Geometry())
        corners_d.setGeometry(_points(state, cp, cc))
        bend_d.setGeometry(_points(state, bp, bc))
        for d in ds:
            d.show(True)
    except Exception:
        _ps()._note(traceback.format_exc())
    try:
        state.queue_show()
    except Exception:
        pass
    state._redraw_viewport()


# ------------------------------------------------------------------------------------------------ events
def mouse(state, ui_event) -> bool:
    """`PointsTool._mouse` while the Sheet tool is on."""
    s = session()
    if s is None or state.node is None:
        return False
    cs = _cs()
    dev = ui_event.device()
    mx, my = float(dev.mouseX()), float(dev.mouseY())
    left = bool(dev.isLeftButton())
    o, d = state._ray(ui_event)
    hit, _n = state._skin_hit(o, d)
    sh = picked(state)
    if state.cur is None and not left:
        if sh is not None:
            before = s.hover
            handles, _line = screen(state, sh)
            s.hover_at(sh, handles, (mx, my))
            if s.hover != before:
                bend = [list(b) for b in sh.bend]
                state.sheet_text = ("" if s.hover is None else
                                    sheet_tool.handle_text("bend", s.hover - 3, bend) if s.hover >= 3
                                    else sheet_tool.handle_text("point", s.hover))
                redraw(state)
        return False
    if state.cur is None:
        why = _ps()._keep_selected(state.node)
        if why:
            cs.leave(why)
            _ps()._end(why)
            return False
        handles, line2d = screen(state, sh) if sh is not None else ((), None)
        act = s.press(sh, (mx, my), hit, handles, line2d, plane_at(state), line_of(state, sh) if sh else None,
                      ctrl=bool(dev.isCtrlKey()))
        state.cur = {"kind": "sheet"} if s.drag is not None else None
        cs._do(state, act)
        if ui_event.reason() == hou.uiEventReason.Picked and state.cur is not None:
            state.cur = None
            cs._do(state, s.release(sh))
        return True
    if left:
        act = s.move(sh, (mx, my), hit, slope(state, sh) if sh is not None else None)
        if act.get("message"):
            state.sheet_text = act["message"]
            state._prompt(act["message"])
        redraw(state)
        return True
    state.cur = None
    cs._do(state, s.release(sh))
    return True


def key(state, name: str) -> bool:
    s = session()
    if s is None:
        return False
    act = s.key(picked(state), name)
    if act is None:
        return False
    if s.drag is None:
        state.cur = None
    _cs()._do(state, act)
    return True
