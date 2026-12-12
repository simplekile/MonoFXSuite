"""MONO Grooming hair shells, D4: a Draw stroke landing on a shell (spec `docs/plans/grooming_hair_shell_draw.md`
sections 6 and 7). Pure numpy, no hou.

Shell-type agnostic (lead 105, 2026-12-12: the cap and the sheet become one loft shell): everything here works on a
`Surface`, triangles at the current layer, which `layer_surface(mesh, layer)` makes from whatever shell mesh it gets.
That function, `layer_step` and `layer_text` are the only places that know what a "layer" means for a shell; the loft
replaces them (or gives its mesh a `layer_surface` / `step_layer` / `layer_text` method, which they call first).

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
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from tools.fx.grooming import config, logic, shells

GUARD_MM = 2.0           # no stroke point under the scalp + this (the scalp is the guard)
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
    """The shell `mesh` at `layer` as a `Surface`: THE place that turns a shell and a layer into triangles (the loft
    gives its mesh a `layer_surface(layer)` method, called first). Today: a cap is its profile x the layer over the
    scalp (`CapMesh.points`, the scalp's triangles); a sheet is its loft pushed `layer` mm along its normal."""
    own = getattr(mesh, "layer_surface", None)
    if callable(own):
        got = own(layer)
        if isinstance(got, Surface):
            got.name, got.sid = got.name or name, sid if got.sid is None else got.sid
            return got
        P, T, N = got
        return Surface(P, T, N, name, sid)
    if isinstance(mesh, shells.CapMesh):
        return Surface(mesh.points(layer), mesh.T, mesh.Nv, name, sid)
    if isinstance(mesh, shells.SheetMesh):
        P = mesh.G.reshape(-1, 3) + mesh.N.reshape(-1, 3) * (float(layer) / 1000.0 * mesh.cm / 100.0)
        return Surface(P, mesh.tris, mesh.N.reshape(-1, 3), name, sid)
    raise TypeError(f"no layer surface for {type(mesh).__name__}")


def layer_kind(mesh) -> str:
    return "cap" if isinstance(mesh, shells.CapMesh) else "sheet"


def layer_step(mesh, layer: float, steps: int) -> float:
    """+ / - on the picked shell (the loft's mesh may give `step_layer(layer, steps)`)."""
    own = getattr(mesh, "step_layer", None)
    if callable(own):
        return float(own(layer, steps))
    return shells.step_layer(layer_kind(mesh), float(layer), int(steps))


_QUARTERS = {0: "0", 1: "¼", 2: "½", 3: "¾", 4: "1", 5: "1¼", 6: "1½"}


def layer_text(mesh, layer: float, height_mm: float | None = None) -> str:
    """The readout: what the layer is and what it means here. Cap: "3/4, 14 mm here" (its profile under the cursor);
    sheet: "+2, 10 mm". No dot joins (the panel's rule)."""
    own = getattr(mesh, "layer_text", None)
    if callable(own):
        return str(own(layer, height_mm))
    if layer_kind(mesh) == "cap":
        q = int(round(float(layer) / shells.CAP_LAYER_STEP))
        word = _QUARTERS.get(q, f"{layer:g}")
        return word if height_mm is None else f"{word}, {height_mm:.0f} mm here"
    n = int(round(float(layer) / shells.SHEET_STEP_MM))
    return f"{n:+d}, {float(layer):.0f} mm" if n else "0, on the sheet"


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
        self.guard = float(guard_mm) / 1000.0 * 100.0 / self.cm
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
        rise = shells.rise_cm(h0 * self.cm * 10.0) / self.cm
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
        return {"stroke": P, "root": P[0].copy(), "rise_cm": float(rise * self.cm), "height_mm": h0 * self.cm * 10.0,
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


def ribbon(handles, up, width_cm: float, taper: float, cm_per_unit: float, per_segment: int = 8):
    """The live lock (P2): a strip of the lock's width along the curve through its handles, narrowing to `taper` x
    the width at the tip, facing `up` (normals near each curve point: the shell's). (points (2k, 3), triangles)."""
    C = np.asarray(logic.curve_points(np.asarray(handles, float), per_segment), float)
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
