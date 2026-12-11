"""The light drag preview (t160, 077's speed round item 1), Houdini side of `tools.fx.grooming.carry`.

While a handle (viewer state) or a Width / Depth field (panel) is dragged nothing is written and nothing cooks: the
dragged locks are drawn light over the viewport, their spine, a few dozen of their cooked strands and their made
outline, carried onto the new spine (or scaled across it) each tick. The release writes once, as before: the split,
the other locks and the panel's refresh wait for it. `DragPreview.update` costs a few ms (Helen, one lock: bind ~5 ms
once, a tick ~2-4 ms) where a live write cooked the groom (0.2-0.3 s a tick, and the split with it in the state).

Strands come from the per-lock cache (the state the lock was last cooked in: full hair, preview or a drag's), never
cooked for this; a lock with none cached, or drawn in Mesh / Guide display (t175), shows its spine and outline only."""
from __future__ import annotations

import hou

from tools.fx.grooming import carry

PREVIEW_RGB = (1.0, 0.78, 0.25)       # the picked colour of the state (YELLOW), for every carried line


def _np():
    import numpy as np
    return np


def _curves(geo, n: int):
    """`n` curves of a strand geometry spread over it: (points (m, 3), point count per curve)."""
    np = _np()
    from apps.houdini import grooming_masks
    if geo is None or not geo.intrinsicValue("primitivecount"):
        return np.zeros((0, 3)), []
    P = np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(np.float64)
    vprim, vpoint = grooming_masks._vertex_tables(geo)
    order = np.argsort(vprim, kind="stable")
    counts = np.bincount(vprim, minlength=geo.intrinsicValue("primitivecount"))
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    pick = carry.pick_strands(counts, n)
    idx = np.concatenate([vpoint[order][starts[i]:starts[i] + counts[i]] for i in pick]) if len(pick) else \
        np.zeros(0, dtype=int)
    return P[idx], [int(counts[i]) for i in pick]


def cached_strands(node, lid: int, n: int = carry.PREVIEW_STRANDS):
    """A few of the lock's cooked strands from the per-lock cache (no cook): (points, counts) or None."""
    got = list(_held_strands(node, lid, n))
    return got[0] if got else None


def _held_strands(node, lid: int, n: int = carry.PREVIEW_STRANDS):
    """Every state the cache holds for the lock, newest first a mode (hair, hair_preview, drag): (points, counts)."""
    from apps.houdini import grooming_adapter as ga
    cache = ga.hair_cache()
    sid = node.sessionId()
    for mode in ("hair", "hair_preview", "drag"):
        held = cache._d.get((sid, int(lid), mode)) or {}
        for key in reversed(list(held)):
            g = held[key]
            if g is not None and g.intrinsicValue("primitivecount"):
                yield _curves(g, n)


def bound_strands(node, lid: int, S, A, outline):
    """t172: the newest held state of the lock's strands that fits its spine now (`carry.fits` against its bound
    outline), bound to it; none fits: an empty bind (spine and outline only). Edited in Mesh / Guides display, a lock
    cooks no hair, so the newest strands held can be an older shape's (the user's hair_bang_01: kinked strands off
    the lock while its outline followed the drag)."""
    np = _np()
    for X, counts in _held_strands(node, lid):
        b = carry.bind(X, S, A, counts)
        if carry.fits(b, outline):
            return b
    return carry.bind(np.zeros((0, 3)), S, A, [])


def _outline(node, lid: int):
    """The lock's made outline (MADE_MESH, as the state picks it): (points (k, 3), triangles (t, 3) into them)."""
    np = _np()
    from apps.houdini import grooming_adapter as ga
    try:
        P, T, _L = ga.lock_shapes(node, [lid])
    except Exception:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
    if not len(T):
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
    used, inv = np.unique(T.reshape(-1), return_inverse=True)
    if len(used) > carry.PREVIEW_POINTS_MAX:          # a huge card: its edges only matter for the look
        T = T[:: int(np.ceil(len(used) / carry.PREVIEW_POINTS_MAX))]
        used, inv = np.unique(T.reshape(-1), return_inverse=True)
    return P[used], inv.reshape(-1, 3)


class DragPreview:
    """The dragged locks bound to their spines once; `geometry(...)` places them for a tick (node space)."""

    def __init__(self, node, lock_ids, strands: bool | None = None):
        """`strands` None: a lock's strands only where its display draws hair (`carry.shows_strands`, t175: Mesh and
        Guide display show the spine and the outline); True / False: every lock / none."""
        from apps.houdini import grooming_adapter as ga
        np = _np()
        self.locks: dict = {}
        spines = ga.lock_spines(node, list(lock_ids))
        modes = ga.display_modes(node, list(spines)) if strands is None else {}
        for lid, rec in spines.items():
            S = np.asarray(rec["spine"]["P"], dtype=np.float64)
            A = np.asarray(rec["spine"]["axis"], dtype=np.float64)
            OP, OT = _outline(node, lid)
            outline = carry.bind(OP, S, A)
            want = strands if strands is not None else carry.shows_strands(modes.get(int(lid), "hair"))
            hair = bound_strands(node, lid, S, A, outline) if want else carry.bind(np.zeros((0, 3)), S, A, [])
            self.locks[int(lid)] = {"S": S, "A": A, "hair": hair, "outline": outline, "tris": OT}
        self._templates()

    def _templates(self) -> None:
        """The lines and faces once (topology fixed for the drag): a tick copies them and sets P from one buffer."""
        self.lines, self.faces = hou.Geometry(), hou.Geometry()
        for b in self.locks.values():
            for n in list(b["hair"].lines or []) + [len(b["S"])]:
                pts = self.lines.createPoints([hou.Vector3()] * n)
                poly = self.lines.createPolygon(is_closed=False)
                for q in pts:
                    poly.addVertex(q)
            if len(b["outline"]):
                base = self.faces.intrinsicValue("pointcount")
                self.faces.createPoints([hou.Vector3()] * len(b["outline"]))
                self.faces.createPolygons([tuple(int(base + i) for i in t) for t in b["tris"]])
        for g in (self.lines, self.faces):
            g.addAttrib(hou.attribType.Prim, "Cd", PREVIEW_RGB)
        self.n_lines = self.lines.intrinsicValue("pointcount")
        self.n_faces = self.faces.intrinsicValue("pointcount")

    def positions(self, spines: dict | None = None, scale: dict | None = None):
        """(line points, face points) as (n, 3) arrays in the templates' order: `spines` {lock: new spine P}
        (missing: as bound), `scale` {lock: (width, depth)} (missing: 1, 1)."""
        np = _np()
        spines, scale = spines or {}, scale or {}
        L, F = [], []
        for lid, b in self.locks.items():
            S = np.asarray(spines.get(lid, b["S"]), dtype=np.float64)
            w, d = scale.get(lid, (1.0, 1.0))
            if len(b["hair"]):
                L.append(carry.place(b["hair"], S, b["S"], b["A"], w, d))
            L.append(S)
            if len(b["outline"]):
                F.append(carry.place(b["outline"], S, b["S"], b["A"], w, d))
        cat = (lambda xs: np.concatenate(xs) if xs else np.zeros((0, 3)))
        return cat(L), cat(F)

    def geometry(self, spines: dict | None = None, scale: dict | None = None):
        """(lines, faces) hou.Geometry for this tick (node space)."""
        np = _np()
        Lp, Fp = self.positions(spines, scale)
        lines, faces = hou.Geometry(self.lines), hou.Geometry(self.faces)
        if len(Lp) == self.n_lines and len(Lp):
            lines.setPointFloatAttribValuesFromString("P", Lp.astype(np.float32).tobytes())
        if len(Fp) == self.n_faces and len(Fp):
            faces.setPointFloatAttribValuesFromString("P", Fp.astype(np.float32).tobytes())
        return lines, faces


# ---- the panel's Width / Depth drag: drawn with SimpleDrawables (no viewer state needed) ----

_PANEL: dict = {}


def _viewer():
    try:
        return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)
    except Exception:
        return None


def panel_preview(node, scale: dict | None) -> bool:
    """The panel's drag of a lock's Width / Depth: `scale` {lock: (width, depth)} against the value before the drag;
    None ends it. Binds the locks on the first tick of a drag. Returns False when there is no viewer to draw in (the
    panel then falls back to the live write)."""
    if scale is None:
        for d in _PANEL.pop("draw", ()):
            try:
                d.show(False)
                d.enable(False)
            except hou.Error:
                pass
        _PANEL.clear()
        _redraw()
        return True
    viewer = _viewer()
    if viewer is None or not hou.isUIAvailable():
        return False
    ids = sorted(int(i) for i in scale)
    if _PANEL.get("key") != (node.sessionId(), tuple(ids)):
        panel_preview(node, None)
        _PANEL["key"] = (node.sessionId(), tuple(ids))
        _PANEL["dp"] = DragPreview(node, ids)
        parent = node.parent()
        xf = parent.worldTransform() if hasattr(parent, "worldTransform") else hou.hmath.identityTransform()
        draws = []
        for name in ("lines", "faces"):
            d = hou.SimpleDrawable(viewer, hou.Geometry(), "mono_grooming_drag_" + name)
            d.setTransform(xf)
            d.setDisplayMode(hou.drawableDisplayMode.CurrentViewportMode)
            d.enable(True)
            d.show(True)
            draws.append(d)
        _PANEL["draw"] = draws
    lines, faces = _PANEL["dp"].geometry(scale=scale)
    _PANEL["draw"][0].setGeometry(lines)
    _PANEL["draw"][1].setGeometry(faces)
    _redraw()
    return True


def _redraw() -> None:
    v = _viewer()
    if v is not None:
        try:
            v.curViewport().draw()
        except hou.Error:
            pass
