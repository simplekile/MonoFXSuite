"""MONO Grooming hair shells, D4: a Draw stroke landing on a shell (spec `docs/plans/grooming_hair_shell_draw.md`
sections 6 and 7). Pure numpy, no hou.

Shell-type agnostic (lead 105, 2026-12-12: the cap and the sheet become one loft shell): everything here works on a
`Surface`, triangles at the current layer, which `layer_surface(mesh, layer)` makes from whatever shell mesh it gets.
That function, `layer_step` and `layer_text` are the only places that know what a "layer" means for a shell; each
calls the mesh's own method (`shells.LoftMesh`, L1: a layer is mm along the loft's normal on every shell).

What a stroke does (`ShellStroke`):
- it starts where the mouse ray meets the picked shell, at its layer;
- each move lands where the ray meets that shell; past its edge the stroke goes on in the view plane through
  its last point (drawn dashed, the HUD says "past the edge"), and a ray meeting another shown shell there hops onto
  it;
- `finish`: Smooth takes the hand's sideways jitter (the shell keeps the depth), the root goes where the first ray meets
  the scalp (the skin pressed on, seen through the shell; else the scalp under the first point), the start of the
  stroke follows it, and the root ramp rises from the skin to the shell over Rise = max(2 cm, 1.5 x the height there) as a
  smoothstep along the skin's normal; no point is left under the scalp + `GUARD_MM` (the scalp is the guard).
- `ribbon`: the live lock while dragging (P2), a strip of its width and taper along the fitted curve.
- `PenLock` (P3's Pen): the lock clicked handle by handle, each click one handle as it is kept (no refit).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from tools.fx.grooming import config, lock_curve, logic, shells

GUARD_MM = shells.GUARD_MM   # no stroke point under the scalp + this (the scalp is the guard; one constant)
SMOOTH_SIGMA_CM = 2.0    # Smooth 1: a Gaussian along the stroke of this sigma, cm
ROOT_RAY_MAX_CM = 10.0   # the root is where the first ray meets the scalp, when that is within this of the shell hit
ROOT_RAY_NEAR_CM = 1.0   # a first ray that passes just over the scalp (a press on the head's outline): the scalp
#                          point nearest the ray, when it is within this of it
RIBBON_MS = 50           # the live lock refits at most this often
CLOSEST_CHUNK = 64       # points per chunk of the closest-point search (x triangles)


# ----------------------------------------------------------------------------------------------------- surfaces
def _unit(v, axis=-1):
    n = np.linalg.norm(v, axis=axis, keepdims=True)
    return v / np.where(n > 0, n, 1.0)


def vertex_normals(P, T) -> np.ndarray:
    P, T = np.asarray(P, float), np.asarray(T, int)
    fn = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
    N = np.zeros_like(P)
    for k in range(3):
        np.add.at(N, T[:, k], fn)
    return _unit(N)


@dataclass
class Surface:
    """A shell at a layer as triangles: points P (n, 3), triangles T (m, 3), point normals N (outward), `height_mm`
    per point (how far the layer lies over the shell's own surface, for the readout) and a name for texts."""
    P: np.ndarray
    T: np.ndarray
    N: np.ndarray | None = None
    name: str = ""
    sid: int | None = None
    rim: np.ndarray | None = field(default=None, repr=False)     # (b, 2) point pairs of the open edges

    def __post_init__(self):
        self.P = np.asarray(self.P, float)
        self.T = np.asarray(self.T, int)
        self.N = vertex_normals(self.P, self.T) if self.N is None else _unit(np.asarray(self.N, float))
        self._A, self._B, self._C = self.P[self.T[:, 0]], self.P[self.T[:, 1]], self.P[self.T[:, 2]]
        fn = np.cross(self._B - self._A, self._C - self._A)
        nv = self.N[self.T].sum(1)
        self.FN = _unit(np.where((np.einsum("ij,ij->i", fn, nv) < 0)[:, None], -fn, fn))   # face normals, outward
        if self.rim is None:
            E = np.sort(np.concatenate([self.T[:, [0, 1]], self.T[:, [1, 2]], self.T[:, [2, 0]]]), 1)
            u, c = np.unique(E, axis=0, return_counts=True)
            self.rim = u[c == 1]

    def normal_at(self, tri, u, v) -> np.ndarray:
        w = np.stack([1 - np.asarray(u) - np.asarray(v), u, v], -1)
        return _unit(np.einsum("...k,...kj->...j", w, self.N[self.T[tri]]))

    def hit(self, origin, direction):
        """(position, normal) where a ray first meets the surface FROM OUTSIDE (a face turned to the ray), or None.
        A ray that passes the shell's rim and meets its inside further on (the far side of a cap, seen through the
        face) lands nowhere: the shell is drawn on from where it is seen."""
        o = np.asarray(origin, float)
        d = _unit(np.asarray(direction, float))
        e1, e2 = self._B - self._A, self._C - self._A
        p = np.cross(d, e2)
        det = np.einsum("ij,ij->i", e1, p)
        ok = np.abs(det) > 1e-14
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        tv = o - self._A
        u = np.einsum("ij,ij->i", tv, p) * inv
        q = np.cross(tv, e1)
        v = (q @ d) * inv
        t = np.einsum("ij,ij->i", e2, q) * inv
        front = (self.FN @ d) < 0
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9) & front
        if not hit.any():
            return None
        i = int(np.where(hit)[0][np.argmin(t[hit])])
        return o + d * float(t[i]), self.normal_at(i, float(u[i]), float(v[i]))

    def nearest_to_ray(self, origin, direction):
        """(the surface point nearest the ray, its distance to it), over the surface's points ahead of the origin, then
        put on the surface; None when no point lies ahead."""
        o = np.asarray(origin, float)
        d = _unit(np.asarray(direction, float))
        t = (self.P - o) @ d
        ahead = t > 0
        if not ahead.any():
            return None
        dist = np.linalg.norm(self.P - o - t[:, None] * d, axis=1)
        dist[~ahead] = np.inf
        i = int(np.argmin(dist))
        q = self.closest(self.P[i:i + 1])[0][0]
        return q, float(np.linalg.norm(np.cross(q - o, d)))

    def closest(self, X):
        """For each point: (closest point on the surface, outward face normal there, inside: the closest point lies
        inside a triangle, not on the surface's rim)."""
        X = np.atleast_2d(np.asarray(X, float))
        Q = np.empty_like(X)
        F = np.empty(len(X), int)
        inside = np.empty(len(X), bool)
        for a in range(0, len(X), CLOSEST_CHUNK):
            q, f, ins = _closest_on_tris(X[a:a + CLOSEST_CHUNK], self._A, self._B, self._C)
            Q[a:a + CLOSEST_CHUNK], F[a:a + CLOSEST_CHUNK], inside[a:a + CLOSEST_CHUNK] = q, f, ins
        out = ~inside
        if out.any() and len(self.rim):
            # a closest point on an edge two triangles share is still over the surface; on an open edge it is past it
            a, b = self.P[self.rim[:, 0]], self.P[self.rim[:, 1]]
            q = Q[out][:, None, :]
            ab = (b - a)[None]
            t = np.clip(((q - a[None]) * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-30), 0, 1)
            d = np.linalg.norm(a[None] + ab * t[..., None] - q, axis=-1).min(1)
            scale = float(np.linalg.norm(self.P.max(0) - self.P.min(0))) or 1.0
            inside[np.where(out)[0]] = d > 1e-7 * scale
        return Q, self.FN[F], inside


def _closest_on_tris(X, A, B, C):
    """Closest point of every triangle to each of X (Ericson, vectorised): (point, triangle, strictly inside)."""
    p = X[:, None, :]
    ab, ac = (B - A)[None], (C - A)[None]
    ap = p - A[None]
    d1, d2 = (ab * ap).sum(-1), (ac * ap).sum(-1)
    bp = p - B[None]
    d3, d4 = (ab * bp).sum(-1), (ac * bp).sum(-1)
    cp = p - C[None]
    d5, d6 = (ab * cp).sum(-1), (ac * cp).sum(-1)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    den = np.where(np.abs(va + vb + vc) > 1e-30, va + vb + vc, 1e-30)
    v_in, w_in = vb / den, vc / den
    Q = A[None] + ab * v_in[..., None] + ac * w_in[..., None]
    inside = (va >= 0) & (vb >= 0) & (vc >= 0)

    def seg(P0, P1, num, den_):
        t = np.clip(num / np.where(np.abs(den_) > 1e-30, den_, 1e-30), 0, 1)
        return P0 + (P1 - P0) * t[..., None]

    ab_ = seg(A[None], B[None], d1, d1 - d3)
    ac_ = seg(A[None], C[None], d2, d2 - d6)
    bc_ = seg(B[None], C[None], d4 - d3, (d4 - d3) + (d5 - d6))
    cands = np.stack([ab_, ac_, bc_], 0)
    dist = np.linalg.norm(cands - p[None], axis=-1)
    edge = cands[np.argmin(dist, 0), np.arange(len(X))[:, None], np.arange(A.shape[0])[None]]
    Q = np.where(inside[..., None], Q, edge)
    d = np.linalg.norm(Q - p, axis=-1)
    f = np.argmin(d, 1)
    rows = np.arange(len(X))
    return Q[rows, f], f, inside[rows, f]


# ------------------------------------------------------------------------------------- what a layer means
def layer_surface(mesh, layer: float, name: str = "", sid: int | None = None) -> Surface:
    """The shell `mesh` at `layer` as a `Surface`: THE place that turns a shell and a layer into triangles, through the
    mesh's own `layer_surface(layer)` (`shells.LoftMesh`: the loft pushed `layer` mm along its normal, held at the
    guard; or anything else that has one, which may return a `Surface` or (points, triangles, normals))."""
    own = getattr(mesh, "layer_surface", None)
    if not callable(own):
        raise TypeError(f"no layer surface for {type(mesh).__name__}")
    got = own(layer)
    if isinstance(got, Surface):
        got.name, got.sid = got.name or name, sid if got.sid is None else got.sid
        return got
    P, T, N = got
    return Surface(P, T, N, name, sid)


def layer_step(mesh, layer: float, steps: int) -> float:
    """+ / - on the picked shell: its mesh's `step_layer`, else 5 mm steps (`shells.step_layer_mm`)."""
    own = getattr(mesh, "step_layer", None)
    if callable(own):
        return float(own(layer, steps))
    return shells.step_layer_mm(float(layer), int(steps))


def layer_text(mesh, layer: float, height_mm: float | None = None) -> str:
    """The readout: "+2, 10 mm", "0, on the shell", "at the scalp here" (`shells.loft_layer_text`), or the mesh's own.
    No dot joins (the panel's rule)."""
    own = getattr(mesh, "layer_text", None)
    if callable(own):
        return str(own(layer, height_mm))
    return shells.loft_layer_text(layer, height_mm)


# ----------------------------------------------------------------------------------------------------- the stroke
@dataclass
class Landed:
    P: np.ndarray            # (n, 3)
    N: np.ndarray            # (n, 3): the surface (or the plane past the edge) normal at each point
    on: np.ndarray           # (n,) index into `surfaces` of the shell each point lies on, -1 past an edge
    surfaces: list


class ShellStroke:
    """A Draw stroke on shells. `picked` the shell it starts on (a `Surface`), `shown` the other shown shells it may
    hop onto past an edge, `scalp` the rest scalp as a `Surface` (root, ramp, guard)."""

    def __init__(self, picked: Surface, scalp: Surface, shown=(), cm_per_unit: float = 100.0,
                 guard_mm: float = GUARD_MM) -> None:
        self.surfaces = [picked] + [s for s in shown if s is not picked]
        self.scalp = scalp
        self.cm = float(cm_per_unit)
        self.guard = float(guard_mm) * shells.unit_per_mm(self.cm)
        self.P: list = []
        self.N: list = []
        self.on: list[int] = []
        self.cur = 0
        self.hops: list[tuple[int, int]] = []     # (point index, surface index) where the stroke went onto a shell

    # -- the drag
    def start(self, origin, direction) -> bool:
        got = self.surfaces[0].hit(origin, direction)
        if got is None:
            return False
        self.P, self.N, self.on, self.cur = [got[0]], [got[1]], [0], 0
        self.first_ray = (np.asarray(origin, float), np.asarray(direction, float))
        return True

    @property
    def past(self) -> bool:
        return bool(self.on) and self.on[-1] < 0

    def _direction(self) -> np.ndarray:
        P = np.asarray(self.P)
        for k in range(len(P) - 1, 0, -1):
            d = P[-1] - P[k - 1]
            if np.linalg.norm(d) > 1e-9:
                return _unit(d)
        return np.zeros(3)

    def add(self, origin, direction) -> bool:
        """The next mouse ray; True when a point was added."""
        if not self.P:
            return self.start(origin, direction)
        order = [self.cur] + [i for i in range(len(self.surfaces)) if i != self.cur] if self.past else [self.cur]
        for i in order:
            got = self.surfaces[i].hit(origin, direction)
            if got is not None:
                if i != self.cur or self.past:
                    if i != self.cur:
                        self.hops.append((len(self.P), i))
                    self.cur = i
                self.P.append(got[0])
                self.N.append(got[1])
                self.on.append(i)
                return True
        q = past_step(self.P[-1], origin, direction)
        if q is None:
            return False
        self.P.append(q)
        self.N.append(self._past_normal())
        self.on.append(-1)
        return True

    def _past_normal(self) -> np.ndarray:
        k = max(j for j, s in enumerate(self.on) if s >= 0)
        return np.asarray(self.N[k], float)

    def root_at(self, under) -> np.ndarray:
        """The root: where the stroke's first ray meets the scalp (the skin the artist pressed on, seen through the
        shell), when that is within ROOT_RAY_MAX_CM of the first shell point; else the scalp under that point. Under
        the shell's point alone, an oblique view put the root up to 5 cm off (lead 105's 3/4 test)."""
        ray = getattr(self, "first_ray", None)
        if ray is not None and self.P:
            p0 = np.asarray(self.P[0], float)
            got = self.scalp.hit(*ray)
            if got is not None and np.linalg.norm(got[0] - p0) * self.cm <= ROOT_RAY_MAX_CM:
                return got[0]
            near = self.scalp.nearest_to_ray(*ray)
            if near is not None and near[1] * self.cm <= ROOT_RAY_NEAR_CM \
                    and np.linalg.norm(near[0] - p0) * self.cm <= ROOT_RAY_MAX_CM:
                return near[0]
        return np.asarray(under, float)

    def landed(self) -> Landed:
        return Landed(np.asarray(self.P, float), np.asarray(self.N, float), np.asarray(self.on, int), self.surfaces)

    def length_cm(self) -> float:
        P = np.asarray(self.P, float)
        return float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum() * self.cm) if len(P) > 1 else 0.0

    # -- the lock
    def finish(self, smooth: float = 0.0) -> dict:
        """The stroke as the lock is drawn from (node space, root first, root on the scalp) and what it did:
        {"stroke", "root", "rise_cm", "height_mm" (the shell over the root), "past" (points past an edge), "hops"}."""
        L = self.landed()
        P = smooth_on(L, smooth, self.cm)
        foot, n, inside = self.scalp.closest(P)
        h = np.einsum("ij,ij->i", P - foot, n)
        h0 = max(float(h[0]), 0.0)
        rise = shells.rise_cm(h0 * shells.mm_per_unit(self.cm)) / self.cm
        u = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        ramp = shells.root_ramp(u, rise)
        # the root ramp: from the skin under the first point to the shell, along the skin's normal
        lower = inside & (ramp < 1.0)
        P = np.where(lower[:, None], P - n * (h * (1.0 - ramp))[:, None], P)
        root = self.root_at(foot[0])
        P = P + (root - P[0])[None] * (1.0 - ramp)[:, None]     # the start follows the root, faded over the rise
        # the guard: nothing under the scalp + GUARD_MM (it fades in with the ramp, so the root stays on the skin)
        foot, n, inside = self.scalp.closest(P)
        h = np.einsum("ij,ij->i", P - foot, n)
        want = self.guard * np.minimum(1.0, ramp * 4.0)
        low = inside & (h < want)
        low[0] = False
        P = np.where(low[:, None], foot + n * want[:, None], P)
        P[0] = root
        return {"stroke": P, "root": P[0].copy(), "rise_cm": float(rise * self.cm), "height_mm": h0 * shells.mm_per_unit(self.cm),
                "past": int((L.on < 0).sum()), "hops": [self.surfaces[i].name for _k, i in self.hops]}


def past_step(last, origin, direction):
    """Past the edge, where the next ray puts the stroke: on the view plane through the LAST point (Draw's own rule
    without a shell), so a few px on screen stay a few px of lock at that depth; None behind the eye.
    The shell's tangent plane was the first rule (D4): where it grazes the ray a few px became tens of cm (lead 105's
    3/4 test, 2026-12-12: a 62 cm lock for a 17.6 cm stroke), and even clamped (view plane under cos 0.4, steps at most
    2.5 x the view plane's) it carried a fringe stroke forward off the forehead while the hand went down: hair_bang_11
    traced in 16 views, max off the lock 8.2 cm in the 3/4 view against 2.3 cm on the view plane, front 3.6 / 1.4."""
    o = np.asarray(origin, float)
    d = _unit(np.asarray(direction, float))
    tv = float((np.asarray(last, float) - o) @ d)
    return o + d * tv if tv > 0 else None


def smooth_on(L: Landed, smooth: float, cm_per_unit: float) -> np.ndarray:
    """Smooth along the stroke (a Gaussian over arc length, sigma = smooth x SMOOTH_SIGMA_CM, ends kept), then each
    point that lay on a shell back onto it: the hand's sideways jitter goes, the shell's depth stays."""
    P = L.P.copy()
    if smooth <= 0 or len(P) < 3:
        return P
    sigma = float(smooth) * SMOOTH_SIGMA_CM / cm_per_unit
    u = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    W = np.exp(-0.5 * ((u[:, None] - u[None]) / max(sigma, 1e-12)) ** 2)
    S = (W @ P) / W.sum(1, keepdims=True)
    # a fixed end, faded in over a sigma, so the root and the tip do not move
    keep = np.exp(-0.5 * (np.minimum(u, u[-1] - u) / max(sigma, 1e-12)) ** 2)
    S = keep[:, None] * P + (1.0 - keep[:, None]) * S
    for i, surf in enumerate(L.surfaces):
        sel = np.where(L.on == i)[0]
        if len(sel):
            S[sel] = surf.closest(S[sel])[0]
    return S


def handles_of(stroke, unit_cm: float, count: int = 0):
    """The handles a lock keeps of a stroke: Auto (0) the fewest within config.STROKE_TOL_CM, else `count` at equal
    lengths. Returns (handles, gap cm)."""
    Q = np.asarray(stroke, float)
    if count and config.HANDLES_MIN <= int(count) <= config.HANDLES_MAX:
        H = logic._fit_stroke(Q, int(count))
        gap = logic.curve_gap(logic.curve_points(H), Q) * unit_cm
        return np.asarray(H, float), float(gap)
    H, gap = logic.stroke_handles(Q, unit_cm)
    return np.asarray(H, float), float(gap)


def ribbon(handles, up, width_cm: float, taper: float, cm_per_unit: float, per_segment: int = 8,
           kind: str | None = None, arms=None):
    """The live lock (P2): a strip of the lock's width along the curve through its handles, narrowing to `taper` x
    the width at the tip, facing `up` (normals near each curve point: the shell's). (points (2k, 3), triangles).
    `kind` / `arms` (t250): the lock's curve kind (`lock_curve`), the curve through the handles without."""
    C = np.asarray(lock_curve.points(np.asarray(handles, float), kind, arms, per_segment), float)
    if len(C) < 2:
        return np.zeros((0, 3)), np.zeros((0, 3), int)
    tan = _unit(np.gradient(C, axis=0))
    U = np.asarray(up, float)
    if U.ndim == 1:
        U = np.broadcast_to(U, C.shape)
    elif len(U) != len(C):
        idx = np.clip(np.round(np.linspace(0, len(U) - 1, len(C))).astype(int), 0, len(U) - 1)
        U = U[idx]
    side = _unit(np.cross(tan, U))
    s = np.linspace(0.0, 1.0, len(C))
    half = 0.5 * width_cm / cm_per_unit * (1.0 - (1.0 - float(taper)) * s)
    P = np.concatenate([C - side * half[:, None], C + side * half[:, None]])
    k = len(C)
    i = np.arange(k - 1)
    T = np.concatenate([np.stack([i, i + 1, i + k], 1), np.stack([i + 1, i + 1 + k, i + k], 1)])
    return P, T


def status_text(n_handles: int, length_cm: float, shell: str, layer: str, past: bool = False,
                skin_from: str = "") -> str:
    """The status line while drawing: "7 handles, 23.4 cm, on Back +2" (commas: no dot joins)."""
    parts = [f"{n_handles} handles", f"{length_cm:.1f} cm", f"on {shell} {layer}".strip()]
    if past:
        parts.append("past the edge")
    if skin_from:
        parts.append(f"skin from {skin_from}")
    return ", ".join(parts)


# ----------------------------------------------------------------------------------------------------- the pen
PEN_GRAB_PX = 10         # a press within this many px of a placed handle grabs it (move, Ctrl + click removes)
PEN_DOUBLE_S = 0.35      # two presses within this and PEN_GRAB_PX of each other are a double-click (finish)


class PenLock:
    """Pen (spec P3, the user's pick A of three mockups, 2026-12-12): a lock clicked handle by handle, each click one
    handle of the lock as it is drawn (no refit: the lock's curve runs through exactly these handles).

    - The first click is the root, by D4's root rule (`ShellStroke.root_at`): where the click's ray meets the scalp
      seen through the picked shell; a click that misses the shell but meets the scalp roots there.
    - Each later click lands where its ray meets the picked shell at its layer, else another shown shell, else past
      the edge on the view plane through the handle before it (`past_step`), as a stroke does.
    - `set_surfaces` (- / + in Draw): the handles placed so far stay, the next ones land on the new layer.
    - `move(k, ...)` lands handle k again by the same rule; `remove(k)` / `remove_last()`; the root goes only last.
    - `handles()`: the handles with the guard (no handle but the root under the scalp + GUARD_MM).
    - No shell (`picked` None; the user, 2026-12-12: "Có, không cần khung"): the root on the scalp, each later click on
      the view plane through the handle before it (`past_step`, as Blender's curve draw: orbit for depth), a moved
      handle on the view plane through itself; `where` "plane". The guard holds as with a shell.
    """

    def __init__(self, picked: Surface | None, scalp: Surface, shown=(), cm_per_unit: float = 100.0,
                 guard_mm: float = GUARD_MM) -> None:
        self.scalp = scalp
        self.cm = float(cm_per_unit)
        self.guard = float(guard_mm) * shells.unit_per_mm(self.cm)
        self.surfaces: list = []
        self.set_surfaces(picked, shown)
        self.P: list = []        # the handles as clicked (node space)
        self.N: list = []        # the normal where each landed
        self.where: list = []    # "root", a surface's name, or "past"
        self.kind = lock_curve.THROUGH   # t250: the lock's curve kind (the toolbar's Curve when the Pen started)
        self.A: list = []        # t250, Bezier: each handle's arms [in xyz, out xyz] (offsets); a click's are 0 (a corner)

    def set_surfaces(self, picked: Surface | None, shown=()) -> None:
        """The surfaces clicks land on: the picked shell, then the other shown ones; none without a picked shell (the
        view plane then, never a shell that is merely shown)."""
        self.surfaces = [] if picked is None else [picked] + [s for s in shown if s is not picked]

    @property
    def free(self) -> bool:
        """No shell: handles on the view plane."""
        return not self.surfaces

    def __len__(self) -> int:
        return len(self.P)

    # -- where a click lands
    def land(self, origin, direction, k: int):
        """(point, normal, where) for handle k from a click's ray, or None (nothing under the click)."""
        if k == 0:
            return self._root(origin, direction)
        for s in self.surfaces:
            got = s.hit(origin, direction)
            if got is not None:
                return np.asarray(got[0], float), np.asarray(got[1], float), s.name
        if not self.P:
            return None
        ref = self.P[min(k, len(self.P)) - 1]
        q = past_step(ref, origin, direction)
        if q is None:
            return None
        return q, np.asarray(self.N[min(k, len(self.N)) - 1], float), "plane" if self.free else "past"

    def _root(self, origin, direction):
        s = ShellStroke(self.surfaces[0], self.scalp, (), self.cm) if self.surfaces else None
        if s is not None and s.start(origin, direction):
            under = self.scalp.closest(s.P[0])[0][0]
            root = s.root_at(under)
        else:
            got = self.scalp.hit(origin, direction)
            if got is None:
                near = self.scalp.nearest_to_ray(origin, direction)
                if near is None or near[1] * self.cm > ROOT_RAY_NEAR_CM:
                    return None
                got = (near[0], None)
            root = np.asarray(got[0], float)
        _foot, n, _inside = self.scalp.closest(root)
        return np.asarray(root, float), np.asarray(n[0], float), "root"

    # -- the gestures
    def click(self, origin, direction) -> bool:
        """The next handle (the first: the root); False when nothing lies under the click or the lock is full."""
        if len(self.P) >= config.HANDLES_MAX:
            return False
        got = self.land(origin, direction, len(self.P))
        if got is None:
            return False
        self.P.append(got[0])
        self.N.append(got[1])
        self.where.append(got[2])
        self.A.append([0.0] * 6)
        return True

    def pull(self, k: int, origin, direction, both: bool = True) -> bool:
        """t250, Bezier: handle k's out arm to where the ray meets the view plane through the handle (Illustrator's
        click-drag), its in arm the opposite (`both`; Alt: the out arm alone, a broken corner)."""
        if not 0 <= k < len(self.P):
            return False
        q = past_step(self.P[k], origin, direction)
        if q is None:
            return False
        out = np.asarray(q, float) - np.asarray(self.P[k], float)
        old_in = self.A[k][:3]
        self.A[k] = [float(c) for c in (-out if both else np.asarray(old_in, float))] + [float(c) for c in out]
        return True

    def arms(self):
        """The arms for the adapter (Bezier), else None."""
        return [list(a) for a in self.A] if self.kind == lock_curve.BEZIER and self.A else None

    def move(self, k: int, origin, direction) -> bool:
        if not 0 <= k < len(self.P):
            return False
        if self.free and k > 0:
            q = past_step(self.P[k], origin, direction)     # no shell: on the view plane through the handle itself
            if q is None:
                return False
            self.P[k] = q
            return True
        got = self.land(origin, direction, k)
        if got is None:
            return False
        self.P[k], self.N[k], self.where[k] = got
        return True

    def remove(self, k: int) -> bool:
        """Handle k goes; the root only when it is the last one left."""
        if not 0 <= k < len(self.P) or (k == 0 and len(self.P) > 1):
            return False
        for a in (self.P, self.N, self.where, self.A):
            del a[k]
        return True

    def remove_last(self) -> bool:
        return self.remove(len(self.P) - 1)

    def nearest(self, screen_pts, at, px: float = PEN_GRAB_PX):
        """The handle whose screen position (`screen_pts`, one (x, y) a handle) lies within `px` of `at`, else None."""
        best, kbest = px, None
        for k, (x, y) in enumerate(screen_pts):
            d = float(np.hypot(x - at[0], y - at[1]))
            if d <= best:
                best, kbest = d, k
        return kbest

    # -- the lock
    def handles(self, extra=None) -> np.ndarray:
        """The handles, `extra` (the cursor's landing) after them, every one but the root lifted onto the scalp +
        GUARD_MM where it lies lower over the scalp (the guard)."""
        H = [np.asarray(p, float) for p in self.P] + ([np.asarray(extra, float)] if extra is not None else [])
        if not H:
            return np.zeros((0, 3))
        return self._guard(np.array(H))

    def _guard(self, H) -> np.ndarray:
        H = np.array(H, float)
        if len(H) > 1:
            foot, n, inside = self.scalp.closest(H[1:])
            h = np.einsum("ij,ij->i", H[1:] - foot, n)
            low = inside & (h < self.guard)
            H[1:] = np.where(low[:, None], foot + n * self.guard, H[1:])
        return H

    def normals(self, extra_normal=None) -> np.ndarray:
        N = [np.asarray(n, float) for n in self.N] + ([np.asarray(extra_normal, float)] if extra_normal is not None
                                                     else [])
        return np.array(N) if N else np.zeros((0, 3))

    def length_cm(self, H=None) -> float:
        H = self.handles() if H is None else np.asarray(H, float)
        if len(H) < 2:
            return 0.0
        C = np.asarray(self._curve(H), float)
        return float(np.linalg.norm(np.diff(C, axis=0), axis=1).sum() * self.cm)

    def _curve(self, H):
        """The lock's curve through H (t250: its kind; Bezier with the arms placed so far)."""
        arms = self.arms()
        if arms is not None and len(arms) != len(H):
            arms = arms + [[0.0] * 6] * (len(H) - len(arms)) if len(H) > len(arms) else arms[:len(H)]
        return lock_curve.points(H, self.kind, arms)

    def dip_mm(self, H=None) -> float:
        """How far the curve through the handles dips under the scalp at most, mm (0 = nowhere), over the scalp only
        (past the hairline nothing is under)."""
        H = self.handles() if H is None else np.asarray(H, float)
        if len(H) < 2:
            return 0.0
        C = np.asarray(self._curve(H), float)[1:]
        foot, n, inside = self.scalp.closest(C)
        h = np.einsum("ij,ij->i", C - foot, n)
        under = -h[inside]
        return float(max(under.max(), 0.0) * shells.mm_per_unit(self.cm)) if len(under) else 0.0

    def finish(self) -> dict:
        """{"handles", "past" (handles past an edge), "length_cm", "dip_mm"}; needs the root and one handle."""
        if len(self.P) < 2:
            raise ValueError("a pen lock needs the root and at least one handle")
        H = self.handles()
        return {"handles": H, "past": int(sum(w == "past" for w in self.where)), "length_cm": self.length_cm(H),
                "dip_mm": self.dip_mm(H)}

    def twin(self, H) -> np.ndarray:
        """The Mirror X twin of handles H: x -> -x, held by the guard. Not put back onto a surface: a Mirror X shell
        and its twin (`model.mirror_shell`) are exact mirrors, so each mirrored handle already lies on the twin at its
        own layer (projected onto the layer in hand, handles placed before a - / + moved 5 mm, t195)."""
        return self._guard(np.asarray(H, float) * np.array([-1.0, 1.0, 1.0]))


PEN_NEEDS_SCALP = "Pen needs the scalp: wire the scalp into the node's first input"
PEN_NO_LAYER = "Layers need a shell: without one the Pen places handles on the view plane (orbit for depth)"


def pen_text(n_handles: int, length_cm: float, shell: str, layer: str, past: int = 0) -> str:
    """The status line while placing: "Pen: 5 handles, 18.4 cm, on Cap 1 +1, 5 mm" ("root first" before any)."""
    where = f"on {shell} {layer}".strip() if shell else "on the view plane"
    if n_handles == 0:
        return f"Pen {where}: click the root".strip()
    parts = [f"Pen: {n_handles} handle" + ("s" if n_handles != 1 else ""), f"{length_cm:.1f} cm", where]
    if past:
        parts.append(f"{past} past the edge")
    return ", ".join(parts)
