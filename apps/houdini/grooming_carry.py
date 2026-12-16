"""The drag preview (t160, 077's speed round item 1; the lock's own hair since t232), Houdini side of
`tools.fx.grooming.carry`.

While a handle (viewer state) or a Width / Depth field (panel) is dragged nothing is written and no hair grows. A lock
the viewport draws as hair is drawn by the drag itself: the very strands on screen, with their colour and shade, carried
onto the new spine each tick (`Hair`), and the node leaves that lock's hair out meanwhile (`adapter.set_carried`). Over
`carry.HAIR_POINTS` points, 1 in N strands. A lock drawn as mesh or guide shows its spine and made outline, as before. The release writes once, as before: the split,
the other locks and the panel's refresh wait for it. `DragPreview.update` costs a few ms (Helen, one lock: bind ~5 ms
once, a tick ~2-4 ms) where a live write cooked the groom (0.2-0.3 s a tick, and the split with it in the state).

With Shot deform on the hair on screen is not at rest: a few dozen strands from the per-lock cache are drawn over it, as
t160 did (the state the lock was last cooked in, never cooked for this)."""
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


def shown_hair(node, lock_ids, budget: int = carry.HAIR_POINTS):
    """The strands the viewport draws for these locks now, look included (`hair_in_use`: colour, or Shade's colours and
    materials): (frozen geometry, N) with 1 in N strands of each lock, or None (no hair drawn, or a deformed one)."""
    np = _np()
    from apps.houdini import grooming_adapter as ga
    if all(ga.deform_state(node)):
        return None
    sop = node.node("hair_in_use")
    src = sop.geometry() if sop is not None else None
    if src is None or src.findPrimAttrib("lock_id") is None or not src.intrinsicValue("primitivecount"):
        return None
    lid = np.frombuffer(src.primIntAttribValuesAsString("lock_id"), np.int32)
    packed = {}
    for p in src.iterPrims():                        # the packed prims come first, one a lock (`cook_hair_packed`)
        if p.type() != hou.primType.PackedGeometry:
            break
        packed[int(lid[p.number()])] = p
    want = np.isin(lid, [int(i) for i in lock_ids])
    want[:len(packed)] = False
    loose = set(np.unique(lid[want]).tolist())
    own = {} if ga.shade_on(node) or not loose else ga.coloured_hair(node, loose)
    if loose and set(own) == loose:                  # Shade off: a lock's strands as they are, not cut out of the groom
        want[:] = False
        loose = set()
    parts = [packed[i].getEmbeddedGeometry() for i in map(int, lock_ids) if i in packed and i not in loose]
    parts += [own[i] for i in map(int, lock_ids) if i in own and i not in loose]
    parts = [g for g in parts if g is not None and g.intrinsicValue("primitivecount")]
    n_loose = int(want.sum())
    points = sum(g.intrinsicValue("pointcount") for g in parts)
    if n_loose:
        points += sum(g.intrinsicValue("pointcount") for i, _name, g in ga._cached_hair(node.node("hair_packed"))
                      if int(i) in loose)
    if points <= 0:
        return None
    n = carry.one_in(int(points), budget)
    out = hou.Geometry()
    if n_loose:
        out.merge(_thinned(src, lid, want, n))
    for g in parts:
        ids = np.frombuffer(g.primIntAttribValuesAsString("lock_id"), np.int32)
        out.merge(_thinned(g, ids, np.ones(len(ids), dtype=bool), n))
    if n > 1 and out.findPointAttrib("width") is not None:
        w = np.frombuffer(out.pointFloatAttribValuesAsString("width"), np.float32) * np.float32(carry.width_gain(n))
        out.setPointFloatAttribValuesFromString("width", w.tobytes())
    return out.freeze(), n


def _thinned(src, lid, want, n: int):
    """`src` with the prims `want`, every n-th of each lock (its strands are numbered over its skin)."""
    np = _np()
    keep = np.array(want)
    if n > 1:
        for i in np.unique(lid[want]):
            own = np.nonzero(want & (lid == i))[0]
            keep[own] = False
            keep[own[::n]] = True
    if keep.all():
        return src
    g = hou.Geometry(src)
    g.addAttrib(hou.attribType.Prim, "carry_keep", 0)
    g.setPrimIntAttribValuesFromString("carry_keep", keep.astype(np.int32).tobytes())
    verb = hou.sopNodeTypeCategory().nodeVerb("blast")
    verb.setParms({"group": "@carry_keep==1", "grouptype": 4, "negate": 1})
    out = hou.Geometry()
    verb.execute(out, [g])
    out.findPrimAttrib("carry_keep").destroy()
    return out


class Hair:
    """The dragged locks' own strands on their spines (`carry.Affines`), as one geometry a tick."""

    def __init__(self, geo, one_in: int, spines: dict):
        from apps.houdini import grooming_masks
        np = _np()
        self.geo, self.one_in = geo, one_in
        self.P = np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
        vprim, vpoint = grooming_masks._vertex_tables(geo)
        counts = np.bincount(vprim, minlength=geo.intrinsicValue("primitivecount"))
        lid = np.frombuffer(geo.primIntAttribValuesAsString("lock_id"), np.int32)
        self.strands = len(counts)
        order = np.argsort(vprim, kind="stable")
        pts, of = vpoint[order], lid[vprim[order]]
        self.parts, self.counts, self.tips = [], {}, {}
        todo = []
        for i in np.unique(lid):
            rec = spines.get(int(i))
            if rec is None:
                continue
            idx = pts[of == i]
            at = slice(int(idx[0]), int(idx[-1]) + 1) if len(idx) and (np.diff(idx) == 1).all() else idx
            self.counts[int(i)] = counts[lid == i]
            todo.append((int(i), at, rec))
        self.parts = carry.side_by_side(lambda t: (t[0], t[1], carry.Affines(
            self.P[t[1]], t[2]["S"], t[2]["A"], self.counts[t[0]], carry.ROOT_HOLD)), todo)
        self.locks = {i for i, _at, _b in self.parts}

    def geometry(self, spines=None, scale=None, tilt=None, hold=(), tip=None):
        """The strands now: `spines` {lock: new spine}, `scale` {lock: (width, depth)} and `tilt` {lock: radians}, each a
        number or one a spine point, `hold` the locks whose roots stay (their root handle did not move), `tip` {lock:
        (which, share added, its width / depth along the spine)} a measured lock's tip opened (the rest stays)."""
        np = _np()
        spines, scale, tilt = spines or {}, scale or {}, tilt or {}
        X = np.array(self.P)
        for i, at, b in self.parts:
            if tip and i in tip:
                which, more, sizes = tip[i]
                if (i, which) not in self.tips:
                    self.tips[(i, which)] = b.tip_open(sizes, which == "thick", self.counts[i])
                X[at] += self.tips[(i, which)] * np.float32(more)
                continue
            w, d = scale.get(i, (1.0, 1.0))
            X[at] = b.place(spines.get(i, b.S), w, d, tilt.get(i), hold=i in hold)
        g = hou.Geometry(self.geo)
        g.setPointFloatAttribValuesFromString("P", X.tobytes())
        return g


class DragPreview:
    """The dragged locks bound to their spines once; `geometry(...)` places them for a tick (node space), `hair` (None
    when the viewport draws none of them as hair) their own strands."""

    def __init__(self, node, lock_ids, strands: bool | None = None):
        """`strands` None: the strands on screen (`Hair`), and a lock's few cached ones where those are deformed, only where its display draws hair (`carry.shows_strands`, t175: Mesh and
        Guide display show the spine and the outline); True / False: every lock / none."""
        from apps.houdini import grooming_adapter as ga
        np = _np()
        self.locks: dict = {}
        self.hair = None
        spines = ga.lock_spines(node, list(lock_ids))
        modes = ga.display_modes(node, list(spines)) if not strands else {}
        if strands is None:
            shown = [i for i in spines if carry.shows_strands(modes.get(int(i), "hair"))]
            got = shown_hair(node, shown) if shown else None
            if got is not None:
                self.hair = Hair(got[0], got[1], {int(i): {k: np.asarray(spines[i]["spine"][v], dtype=np.float64)
                                                           for k, v in (("S", "P"), ("A", "axis"))} for i in shown})
        carried = self.hair.locks if self.hair is not None else set()
        for lid, rec in spines.items():
            S = np.asarray(rec["spine"]["P"], dtype=np.float64)
            A = np.asarray(rec["spine"]["axis"], dtype=np.float64)
            # its own hair follows (carried, or grown live with `strands` False): no outline, no yellow strands
            own = int(lid) in carried or (strands is False and carry.shows_strands(modes.get(int(lid), "hair")))
            OP, OT = (np.zeros((0, 3)), np.zeros((0, 3), dtype=int)) if own else _outline(node, lid)
            outline = carry.bind(OP, S, A)
            want = False if own else strands if strands is not None else carry.shows_strands(modes.get(int(lid), "hair"))
            hair = bound_strands(node, lid, S, A, outline) if want else carry.bind(np.zeros((0, 3)), S, A, [])
            self.locks[int(lid)] = {"S": S, "A": A, "hair": hair, "outline": outline, "tris": OT,
                                    **{k: rec["spine"][k] for k in ("width", "thick") if k in rec["spine"]}}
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


def section_move(dp, locks: dict, which: str, by: dict, tips: bool):
    """What a tilt / width / depth drag does to the carried hair: the arguments of `Hair.geometry`. `locks` the
    viewer state's records, `by` {lock: {handle: radians added | multiplier}} as the release writes it (`set_tilt` add,
    `set_section` mul, `set_tip` when only `tips` are picked), read between the handles as the network reads it."""
    from tools.fx.grooming import limits, logic
    from tools.fx.grooming import points_keys as pk
    scale, tilt, hold, opened = {}, {}, set(), {}
    for i, ks in by.items():
        rec, lk = dp.locks.get(i), locks.get(i)
        if rec is None or lk is None:
            continue
        S = logic.arc_lengths(lk["measured"] if len(lk["measured"]) == len(rec["S"]) else rec["S"])
        u, K, knots = S / max(float(S[-1]), 1e-12), int(lk["count"]), lk.get("shares") or None
        if which == "tilt":
            was = [float(v) for v in logic.lock_tilts(lk["tilt"], K)]
            now = [limits.clamp_tilt(v + ks[k]) if k in ks else v for k, v in enumerate(was)]
            tilt[i] = logic.tilt_at(now, u, knots) - logic.tilt_at(was, u, knots)
            hold.add(i)                              # a tilt moves no root
            continue
        if tips:
            if rec.get(which) is None:
                continue
            share = float(lk["tip"][which])
            opened[i] = (which, pk.tip_after(share, next(iter(ks.values()))) - share, rec[which])
            continue
        own = {k: v for k, v in ks.items() if not (lk.get("tip") and k == K - 1)}
        was = logic.lock_sections(lk[which], K).tolist()
        now = logic.set_sections(was, K, own, mul=True)
        f = carry.section_profile(u, was, logic.follow_tip(now) if lk.get("tip") else now, knots)
        if 0 not in own:
            hold.add(i)                              # the root handle's section is the root oval: its roots go with it
        scale[i] = (f, 1.0) if which == "width" else (1.0, f)
    return {"scale": scale, "tilt": tilt, "hold": hold, "tip": opened}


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
        had = bool(_PANEL)
        _panel_end()
        if had:
            _redraw()
        return True
    viewer = _viewer()
    if viewer is None or not hou.isUIAvailable():
        return False
    ids = sorted(int(i) for i in scale)
    if _PANEL.get("key") != (node.sessionId(), tuple(ids)):
        _panel_end()
        _PANEL["key"] = (node.sessionId(), tuple(ids))
        dp = _PANEL["dp"] = DragPreview(node, ids)
        _PANEL["node"] = node
        parent = node.parent()
        xf = parent.worldTransform() if hasattr(parent, "worldTransform") else hou.hmath.identityTransform()
        draws = []
        for name in ("lines", "faces") + (("hair",) if dp.hair is not None else ()):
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
    dp = _PANEL["dp"]
    if dp.hair is not None:
        _PANEL["draw"][2].setGeometry(dp.hair.geometry(scale=scale))
        if not _PANEL.get("hidden"):
            from apps.houdini import grooming_adapter as ga
            _PANEL["hidden"] = True
            if ga.carry_can_hide(node):
                ga.set_carried(node, sorted(dp.hair.locks))
    _redraw()
    return True


def _panel_end() -> None:
    """The panel's drag is over: the node draws its hair again first, then the drag's drawing goes."""
    node = _PANEL.get("node")
    try:
        if node is not None and _PANEL.get("hidden"):
            show_again(node)
    except hou.Error:
        pass                                         # the node is gone
    for d in _PANEL.pop("draw", ()):
        try:
            d.show(False)
            d.enable(False)
        except hou.Error:
            pass
    _PANEL.clear()


def show_again(node) -> None:
    """The hair a drag drew itself is the node's again, cooked now: the drawing over it goes only after."""
    from apps.houdini import grooming_adapter as ga
    ga.set_carried(node, None)
    if node.isDisplayFlagSet():
        node.cook()


def _redraw() -> None:
    v = _viewer()
    if v is not None:
        try:
            v.curViewport().draw()
        except hou.Error:
            pass
