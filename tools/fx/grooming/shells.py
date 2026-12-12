"""Hair shells (docs/plans/grooming_hair_shell_draw.md, D1): the geometry of a cap and a sheet built from their record
(`model.Shell`), a point's coordinates on a shell, a ray hit, and a lock's binding. numpy only (no hou, no scipy), so
the panel, the viewer state and pytest share it. Meshes are never stored: they are built from the record when needed.

Units: positions in scene units (rest space), `cm_per_unit` scene units to cm (Helen: metres, 100). Record values
keep the units the artist reads: profile keys [r_cm, h_mm], sheet bend push in cm, a lock's height on a sheet in mm.

- Cap (t183 / t184): the rest scalp pushed out along its normal by the profile, a height per vertex interpolated
  linearly by the vertex's straight distance to the crown (cm); a part pinches it toward the skin. Its layer
  coordinate is the share of the profile: layer 1 = the profile, 0 = the skin.
- Sheet (t184 SheetV2): the line across (3 points ON the curve) lofted straight to the bottom (left corner, length
  point, right corner, ON the curve), then pushed by the bend: a natural cubic spline through the handles along the
  loft parameter t, 0 at the line and at the tip, along the flat sheet's normal (+ away from the head); a handle may
  also hold [normal, across, along] (Shift + drag in 3D). Its height coordinate is mm along the bent sheet's normal.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np

SHEET_GRID = 64             # loft samples a side: what is drawn and hit (1.1 ms at 64, spec section 9)
CAP_LAYER_STEP = 0.25       # + / - on a cap: a quarter of the profile
CAP_LAYER_RANGE = (0.0, 1.5)
SHEET_STEP_MM = 5.0         # + / - on a sheet
SHEET_RANGE_MM = (-30.0, 50.0)
BEND_T = (0.2, 0.4, 0.6, 0.8)
BEND_T_SHORT = (0.25, 0.5, 0.75)
SHORT_SHEET_CM = 15.0       # a sheet shorter than this gets 3 bend handles
KEY_SHARES = (0.0, 0.25, 0.5, 0.75)   # default profile key distances: shares of the crown-to-hairline distance
PART_DEPTH = 0.7
_NEWTON = 8
OFF_SIDE = 0.6          # off a sheet: the part beside it over this share of the distance (t184)
CAP_CANDIDATES = 3      # triangles refined per point on a cap
CAP_NORMAL_SIGMA_CM = 1.5   # a cap pushes along the scalp's normal blurred over this (Gaussian, cm): Helen's scalp has
                            # ~1,100 sliver triangles whose own normals turned 644 of the cap's faces inside out at 42 mm
CAP_DRAW_EDGE_CM = 0.6      # the drawn cap: each scalp triangle cut until its edges are under this (a smooth dome)
CAP_DRAW_SPLIT_MAX = 8


# ----------------------------------------------------------------------------------------------------- curves
def profile_mm(keys, r_cm) -> np.ndarray:
    """A cap's profile (mm) at distances from the crown (cm): a monotone cubic through the keys (no overshoot, no kink
    at a key: a linear profile kinked every ring), flat at the first and last key and past them."""
    ks = sorted([[float(a), float(b)] for a, b in keys])
    xs = np.array([k[0] for k in ks])
    ys = np.array([k[1] for k in ks])
    x = np.asarray(r_cm, float)
    if len(xs) < 2:
        return np.full(x.shape, ys[0] if len(ys) else 0.0)
    h = np.maximum(np.diff(xs), 1e-9)
    d = np.diff(ys) / h
    m = np.zeros(len(xs))
    for i in range(1, len(xs) - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    xc = np.clip(x, xs[0], xs[-1])
    k = np.clip(np.searchsorted(xs, xc, side="right") - 1, 0, len(xs) - 2)
    t = (xc - xs[k]) / h[k]
    t2, t3 = t * t, t * t * t
    return ((2 * t3 - 3 * t2 + 1) * ys[k] + (t3 - 2 * t2 + t) * h[k] * m[k] + (-2 * t3 + 3 * t2) * ys[k + 1]
            + (t3 - t2) * h[k] * m[k + 1])


_NORMALS: dict = {}


def smooth_normals(V, T, centre, cm_per_unit: float, sigma_cm: float = CAP_NORMAL_SIGMA_CM) -> np.ndarray:
    """Per vertex the area-weighted face normals within a Gaussian of sigma_cm, pointing away from `centre`; kept per
    scalp (a drag redraws the cap on every mouse move)."""
    import hashlib
    V = np.asarray(V, float)
    T = np.asarray(T, int)
    key = hashlib.sha1(V.tobytes() + T.tobytes() + np.asarray(centre, float).tobytes()
                       + repr((float(cm_per_unit), float(sigma_cm))).encode()).hexdigest()
    got = _NORMALS.get(key)
    if got is not None:
        return got
    A, B, C = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    fn = np.cross(B - A, C - A)                          # |fn| = 2 x area: area-weighted
    cen = (A + B + C) / 3
    c = np.asarray(centre, float)
    if np.einsum("ij,ij->i", fn, cen - c).sum() < 0:
        fn = -fn
    s2 = (float(sigma_cm) / float(cm_per_unit)) ** 2
    N = np.zeros_like(V)
    for a in range(0, len(V), 512):
        x = V[a:a + 512]
        d2 = (x * x).sum(1)[:, None] - 2.0 * (x @ cen.T) + (cen * cen).sum(1)[None]
        N[a:a + 512] = np.exp(-np.maximum(d2, 0.0) / (2 * s2)) @ fn
    N = _unit(N)
    flip = np.einsum("ij,ij->i", N, V - c) < 0
    N[flip] *= -1
    if len(_NORMALS) > 8:
        _NORMALS.clear()
    _NORMALS[key] = N
    return N


def natural_spline(xs: Sequence[float], ys, x) -> np.ndarray:
    """A natural cubic spline through (xs, ys) (xs increasing; ys a list of numbers or of vectors) at x."""
    xs = np.asarray(xs, float)
    ys = np.asarray(ys, float)
    x = np.asarray(x, float)
    vec = ys.ndim == 2
    Y = ys if vec else ys[:, None]
    n = len(xs)
    if n < 2:
        out = np.repeat(Y[:1], len(np.atleast_1d(x)), axis=0)
        return out if vec else out[:, 0]
    h = np.diff(xs)
    M = np.zeros((n, Y.shape[1]))
    if n > 2:
        A = np.zeros((n - 2, n - 2))
        r = np.zeros((n - 2, Y.shape[1]))
        for i in range(1, n - 1):
            A[i - 1, i - 1] = 2 * (h[i - 1] + h[i])
            if i > 1:
                A[i - 1, i - 2] = h[i - 1]
            if i < n - 2:
                A[i - 1, i] = h[i]
            r[i - 1] = 6 * ((Y[i + 1] - Y[i]) / h[i] - (Y[i] - Y[i - 1]) / h[i - 1])
        M[1:-1] = np.linalg.solve(A, r)
    xx = np.atleast_1d(x)
    k = np.clip(np.searchsorted(xs, xx, side="right") - 1, 0, n - 2)
    a = (xs[k + 1] - xx) / h[k]
    b = (xx - xs[k]) / h[k]
    out = (a[:, None] * Y[k] + b[:, None] * Y[k + 1]
           + ((a ** 3 - a)[:, None] * M[k] + (b ** 3 - b)[:, None] * M[k + 1]) * (h[k] ** 2)[:, None] / 6)
    return out if vec else out[:, 0]


def curve_through(p3, s) -> np.ndarray:
    """The quadratic curve through three points ON it (left, middle at s = 0.5, right) at s: what the artist
    clicked is where it goes (t183's Bezier controls missed the middle)."""
    a, m, c = (np.asarray(p, float) for p in p3)
    b = 2 * m - 0.5 * (a + c)
    s = np.asarray(s, float)[:, None]
    return (1 - s) ** 2 * a + 2 * s * (1 - s) * b + s ** 2 * c


def _unit(v, axis=-1):
    n = np.linalg.norm(v, axis=axis, keepdims=True)
    return v / np.where(n > 0, n, 1.0)


def _ray_tris(origin, direction, A, B, C, both: bool = True):
    """Möller-Trumbore against every triangle: (distance, triangle index, u, v) of the nearest hit in front, or None."""
    o = np.asarray(origin, float)
    d = _unit(np.asarray(direction, float))
    e1, e2 = B - A, C - A
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-14 if both else det > 1e-14
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    tv = o - A
    u = np.einsum("ij,ij->i", tv, p) * inv
    q = np.cross(tv, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9)
    if not hit.any():
        return None
    i = int(np.where(hit)[0][np.argmin(t[hit])])
    return float(t[i]), i, float(u[i]), float(v[i])


def _nearest(X, P, chunk: int = 2048) -> np.ndarray:
    """Index of the nearest of P for each of X (|x|^2 - 2 x.p + |p|^2 by matrix products, in chunks)."""
    P2 = (P * P).sum(1)
    out = np.empty(len(X), int)
    for a in range(0, len(X), chunk):
        x = X[a:a + chunk]
        out[a:a + chunk] = np.argmin(P2[None, :] - 2.0 * (x @ P.T), 1)
    return out


def _grid_tris(n: int) -> np.ndarray:
    i, j = np.meshgrid(np.arange(n - 1), np.arange(n - 1), indexing="ij")
    a = (i * n + j).ravel()
    b, c, dd = a + n, a + 1, a + n + 1
    return np.concatenate([np.stack([a, b, c], 1), np.stack([c, b, dd], 1)])


# ----------------------------------------------------------------------------------------------------- sheet
def bend_values(bend) -> tuple[list[float], np.ndarray]:
    """A stored bend ([[t, push_cm] or [t, [n, a, l]], ...]) as (ts, (K, 3) cm in the sheet's frame: normal, across,
    along), sorted by t, t inside (0, 1)."""
    rows = []
    for row in bend or ():
        t, v = float(row[0]), row[1]
        if not 0.0 < t < 1.0:
            continue
        vec = [float(v), 0.0, 0.0] if isinstance(v, (int, float)) else [float(x) for x in v][:3]
        rows.append((t, vec + [0.0] * (3 - len(vec))))
    rows.sort(key=lambda r: r[0])
    return [r[0] for r in rows], np.array([r[1] for r in rows], float).reshape(-1, 3)


def default_bend(length_cm: float) -> list[list[float]]:
    """Flat handles: 4 down the sheet, 3 for a sheet under SHORT_SHEET_CM (bangs)."""
    ts = BEND_T_SHORT if length_cm < SHORT_SHEET_CM else BEND_T
    return [[t, 0.0] for t in ts]


class SheetMesh:
    """A sheet built from its record. `line`: the resolved 3 points across (a sheet made from another's line passes
    that one's); `centre`: a point inside the head (the normal points away from it); `n`: samples a side."""

    def __init__(self, line, bottom, bend=(), centre=(0.0, 0.0, 0.0), n: int = SHEET_GRID, cm_per_unit: float = 100.0):
        self.n, self.cm = int(n), float(cm_per_unit)
        self.centre = np.asarray(centre, float)
        s = np.linspace(0.0, 1.0, self.n)
        top, bot = curve_through(line, s), curve_through(bottom, s)
        t = s
        G0 = (1 - t)[None, :, None] * top[:, None] + t[None, :, None] * bot[:, None]
        ds = np.gradient(G0, axis=0)
        dt = np.gradient(G0, axis=1)
        N0 = _unit(np.cross(ds, dt))
        # "out" = away from the head's vertical axis (through `centre`), read level: back sheets push back, bangs
        # forward, side sheets sideways. Away from the centre itself was ambiguous for a sheet hanging from the head,
        # which lies nearly along the rays from the centre: Helen's back sheet flipped "out" into the body with a
        # centre 7 cm lower (D3, 2026-12-12; t184's outer bend was fitted with that flipped normal)
        away = G0 - self.centre
        away[..., 1] = 0.0
        if np.einsum("ijk,ijk->", N0, away) < 0:
            N0 = -N0
        self.flat, self.flat_normal = G0, N0
        ts, vals = bend_values(bend)
        G = G0
        if len(ts):
            push = natural_spline([0.0, *ts, 1.0], np.vstack([np.zeros(3), vals, np.zeros(3)]), t) / self.cm   # (n, 3)
            S, T = _unit(ds), _unit(dt)
            G = G0 + (push[None, :, 0:1] * N0 + push[None, :, 1:2] * S + push[None, :, 2:3] * T)
        self.G = G
        dsb, dtb = np.gradient(G, axis=0), np.gradient(G, axis=1)
        N = _unit(np.cross(dsb, dtb))
        if np.einsum("ijk,ijk->", N, N0) < 0:            # the bent sheet's normal on the flat one's side
            N = -N
        self.N = N
        self.tris = _grid_tris(self.n)

    # ---- parameters <-> positions
    def _interp(self, A, s, t):
        f = np.clip(np.asarray(s, float), 0, 1) * (self.n - 1)
        g = np.clip(np.asarray(t, float), 0, 1) * (self.n - 1)
        i = np.clip(np.floor(f).astype(int), 0, self.n - 2)
        j = np.clip(np.floor(g).astype(int), 0, self.n - 2)
        a, b = (f - i)[:, None], (g - j)[:, None]
        return ((1 - a) * (1 - b) * A[i, j] + a * (1 - b) * A[i + 1, j]
                + (1 - a) * b * A[i, j + 1] + a * b * A[i + 1, j + 1])

    def point(self, s, t, h_mm=0.0) -> np.ndarray:
        """Positions at (s across, t down, h mm along the normal); arrays broadcast."""
        s, t = np.atleast_1d(np.asarray(s, float)), np.atleast_1d(np.asarray(t, float))
        h = np.broadcast_to(np.asarray(h_mm, float), s.shape) / 1000.0 * (self.cm / 100.0)
        return self._interp(self.G, s, t) + h[:, None] * _unit(self._interp(self.N, s, t))

    def coords(self, X) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(s, t, h mm, off) of each point: the sheet point it lies over and its height along the normal there; `off`
        where it lies past a side or the tip (the line's edge is the root side and never off)."""
        X = np.atleast_2d(np.asarray(X, float))
        P = self.G.reshape(-1, 3)
        idx = _nearest(X, P)
        s = (idx // self.n) / (self.n - 1)
        t = (idx % self.n) / (self.n - 1)
        unit_mm = 1000.0 * 100.0 / self.cm
        h = np.einsum("ij,ij->i", X - self._interp(self.G, s, t), _unit(self._interp(self.N, s, t))) * unit_mm
        eps = 1e-4
        for _ in range(_NEWTON):
            F = self.point(s, t, h) - X
            Js = (self.point(s + eps, t, h) - self.point(s - eps, t, h)) / (2 * eps)
            Jt = (self.point(s, t + eps, h) - self.point(s, t - eps, h)) / (2 * eps)
            Jh = (self.point(s, t, h + 1.0) - self.point(s, t, h))
            J = np.stack([Js, Jt, Jh], axis=2)
            try:
                step = np.linalg.solve(J, -F[:, :, None])[:, :, 0]
            except np.linalg.LinAlgError:
                step = np.linalg.lstsq(J.reshape(-1, 3), -F.reshape(-1), rcond=None)[0].reshape(-1, 3)
            s = np.clip(s + step[:, 0], 0.0, 1.0)
            t = np.clip(t + step[:, 1], 0.0, 1.0)
            h = h + step[:, 2]
            if np.abs(step[:, :2]).max() < 1e-7 and np.abs(step[:, 2]).max() < 1e-4:
                break
        resid = np.linalg.norm(self.point(s, t, h) - X, axis=1) * unit_mm
        # past a side or the tip, and mostly beside the sheet rather than over it (t184's rule: under 0.8 of the
        # distance along the normal); a point over the edge keeps its height
        off = ((s <= 0.0) | (s >= 1.0) | (t >= 1.0)) & (resid > 0.5) & (resid > OFF_SIDE * np.hypot(resid, h))
        return s, t, h, off

    def hit(self, origin, direction, h_mm=0.0):
        """Where a ray meets the sheet pushed h mm along its normal: (position, s, t), or None."""
        P = self.G.reshape(-1, 3) + self.N.reshape(-1, 3) * (h_mm / 1000.0 * self.cm / 100.0)
        A, B, C = P[self.tris[:, 0]], P[self.tris[:, 1]], P[self.tris[:, 2]]
        r = _ray_tris(origin, direction, A, B, C)
        if r is None:
            return None
        dist, i, u, v = r
        st = np.stack([np.divmod(self.tris[i], self.n)[0], np.divmod(self.tris[i], self.n)[1]], 1) / (self.n - 1)
        s_, t_ = (1 - u - v) * st[0] + u * st[1] + v * st[2]
        pos = np.asarray(origin, float) + _unit(np.asarray(direction, float)) * dist
        return pos, float(s_), float(t_)

    def length_cm(self) -> float:
        mid = self.flat[self.n // 2]
        return float(np.linalg.norm(np.diff(mid, axis=0), axis=1).sum() * self.cm)


# ----------------------------------------------------------------------------------------------------- cap
class CapMesh:
    """A cap built from its record over the rest scalp (`scalp_P` (V, 3), `scalp_T` (F, 3)); `centre` a point inside
    the head that orients the scalp's normals outward."""

    def __init__(self, crown, keys, scalp_P, scalp_T, part=None, centre=None, cm_per_unit: float = 100.0):
        self.cm = float(cm_per_unit)
        self.V = np.asarray(scalp_P, float)
        self.T = np.asarray(scalp_T, int)
        self.crown = np.asarray(crown, float)
        c = self.V.mean(0) if centre is None else np.asarray(centre, float)
        A, B, C = self.V[self.T[:, 0]], self.V[self.T[:, 1]], self.V[self.T[:, 2]]
        fn = np.cross(B - A, C - A)
        if np.einsum("ij,ij->i", fn, (A + B + C) / 3 - c).sum() < 0:
            self.T = self.T[:, [0, 2, 1]]
        self.Nv = smooth_normals(self.V, self.T, c, self.cm)
        keys = sorted([[float(r), float(h)] for r, h in keys])
        self.keys = keys
        r_cm = np.linalg.norm(self.V - self.crown, axis=1) * self.cm
        self.r_cm = r_cm
        self.prof_mm = profile_mm(keys, r_cm)
        self.part = part
        self.pinch = self._pinch(part)

    def _pinch(self, part) -> np.ndarray:
        """The share (0..depth) each vertex is pulled toward the skin by the part: depth at the part line, 0 past
        half its width (smoothstep)."""
        if not part or len(part.get("points") or ()) < 2:
            return np.zeros(len(self.V))
        pts = np.asarray(part["points"], float)
        half = max(1e-6, float(part.get("width_cm", 1.0)) / 2.0 / self.cm)
        depth = float(part.get("depth", PART_DEPTH))
        a, b = pts[:-1], pts[1:]
        ab = b - a
        w = self.V[:, None, :] - a[None]
        u = np.clip(np.einsum("vkj,kj->vk", w, ab) / np.maximum((ab ** 2).sum(1), 1e-18), 0, 1)
        dist = np.linalg.norm(w - u[..., None] * ab[None], axis=2).min(1)
        x = np.clip(dist / half, 0, 1)
        return depth * (1 - x * x * (3 - 2 * x))

    def heights_mm(self, layer: float) -> np.ndarray:
        """Each scalp vertex's height (mm) at a layer: layer x the profile, less the part's pinch; the pinch fades
        to 0 at the part's `fade_layer`."""
        fade = float(self.part.get("fade_layer", 0.0)) if self.part else 0.0
        k = max(0.0, 1.0 - layer / fade) if fade > 0 else 1.0
        return layer * self.prof_mm * (1.0 - self.pinch * k)

    def points(self, layer: float) -> np.ndarray:
        """The cap's vertices at a layer (same topology as the scalp)."""
        return self.V + self.Nv * (self.heights_mm(layer) / 1000.0 * self.cm / 100.0)[:, None]

    def _surf(self, tri, u, v):
        w = np.stack([1 - u - v, u, v], 1)
        ids = self.T[tri]
        P = np.einsum("ik,ikj->ij", w, self.V[ids])
        N = _unit(np.einsum("ik,ikj->ij", w, self.Nv[ids]))
        # the profile at the point's own distance (a large scalp triangle would otherwise be one flat slope)
        prof = profile_mm(self.keys, np.linalg.norm(P - self.crown, axis=1) * self.cm) \
            * (1.0 - np.einsum("ik,ik->i", w, self.pinch[ids]))
        return P, N, prof

    def point(self, tri, u, v, layer) -> np.ndarray:
        """Positions at (scalp triangle, its barycentric u v, layer)."""
        tri = np.atleast_1d(np.asarray(tri, int))
        u, v = np.atleast_1d(np.asarray(u, float)), np.atleast_1d(np.asarray(v, float))
        layer = np.broadcast_to(np.asarray(layer, float), tri.shape)
        P, N, prof = self._surf(tri, u, v)
        return P + N * (layer * prof / 1000.0 * self.cm / 100.0)[:, None]

    def _rings(self) -> np.ndarray:
        """Per scalp vertex, the triangles touching it or its neighbours (padded with -1); built once, on first use."""
        if getattr(self, "_ring2", None) is None:
            V, T = len(self.V), self.T
            order = np.argsort(T.ravel(), kind="stable")
            vert = T.ravel()[order]
            tri = order // 3
            starts = np.searchsorted(vert, np.arange(V + 1))
            one = np.full((V, max(1, int(np.diff(starts).max()))), -1, int)
            one[vert, np.arange(len(vert)) - starts[vert]] = tri
            nb = np.where(one[:, :, None] >= 0, T[np.maximum(one, 0)], -1).reshape(V, -1)     # neighbour vertices
            two = np.where(nb[:, :, None] >= 0, one[np.maximum(nb, 0)], -1).reshape(V, -1)
            two.sort(axis=1)
            dup = np.zeros_like(two, bool)
            dup[:, 1:] = two[:, 1:] == two[:, :-1]
            two[dup] = -1
            two.sort(axis=1)
            keep = int((two >= 0).sum(1).max())
            self._ring2 = two[:, two.shape[1] - keep:]
        return self._ring2

    def _nearest_vertex(self, X) -> np.ndarray:
        return _nearest(X, self.V)

    def coords(self, X) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(triangle, u, v, layer, off) of each point: the scalp point it lies over (along the interpolated normal)
        and its share of the profile there; `off` past the hairline (no triangle holds it). Vectorised: the
        triangles round the nearest scalp vertex are ranked by a flat projection, the best few refined by Newton."""
        X = np.atleast_2d(np.asarray(X, float))
        unit_mm = 1000.0 * 100.0 / self.cm
        cand = self._rings()[self._nearest_vertex(X)]                       # (n, K), -1 padded
        valid = cand >= 0
        c = np.maximum(cand, 0)
        A, B, C = self.V[self.T[c, 0]], self.V[self.T[c, 1]], self.V[self.T[c, 2]]
        e1, e2, w = B - A, C - A, X[:, None, :] - A
        d11, d12, d22 = (e1 * e1).sum(-1), (e1 * e2).sum(-1), (e2 * e2).sum(-1)
        w1, w2 = (w * e1).sum(-1), (w * e2).sum(-1)
        det = d11 * d22 - d12 ** 2
        det = np.where(np.abs(det) > 1e-30, det, 1e-30)
        u0, v0 = (d22 * w1 - d12 * w2) / det, (d11 * w2 - d12 * w1) / det
        outside = np.maximum.reduce([np.zeros_like(u0), -u0, -v0, u0 + v0 - 1])
        rank = np.where(valid, outside, np.inf)
        k = min(CAP_CANDIDATES, cand.shape[1])
        pick = np.argsort(rank, axis=1)[:, :k]
        F = np.take_along_axis(c, pick, 1).ravel()
        ok = np.take_along_axis(valid, pick, 1).ravel()
        Xr = np.repeat(X, k, axis=0)
        q = np.stack([np.take_along_axis(u0, pick, 1).ravel(), np.take_along_axis(v0, pick, 1).ravel(),
                      np.zeros(len(F))], 1)
        ids = self.T[F]
        A, B, C = self.V[ids[:, 0]], self.V[ids[:, 1]], self.V[ids[:, 2]]
        NA, NB, NC = self.Nv[ids[:, 0]], self.Nv[ids[:, 1]], self.Nv[ids[:, 2]]

        def at(q):
            u, v, h = q[:, 0:1], q[:, 1:2], q[:, 2:3]
            return A + u * (B - A) + v * (C - A) + h * _unit((1 - u - v) * NA + u * NB + v * NC)

        eps = 1e-6
        for _ in range(_NEWTON):
            R = at(q) - Xr
            J = np.stack([(at(q + e) - at(q - e)) / (2 * eps) for e in np.eye(3) * eps], 2)
            bad = np.abs(np.linalg.det(J)) < 1e-30
            J[bad] = np.eye(3)
            q = q - np.linalg.solve(J, R[:, :, None])[:, :, 0] * (~bad)[:, None]
        u, v, h = q[:, 0], q[:, 1], q[:, 2]
        out = np.maximum.reduce([np.zeros_like(u), -u, -v, u + v - 1]) + np.where(ok, 0.0, np.inf)
        key = out.reshape(-1, k) * 1e6 + np.abs(h).reshape(-1, k)
        sel = np.arange(len(X)) * k + np.argmin(key, 1)
        out_t, out_u, out_v = F[sel], u[sel], v[sel]
        off = out[sel] > 1e-3
        _, _, prof = self._surf(out_t, out_u, out_v)
        layer = h[sel] * unit_mm / np.maximum(prof, 1e-6)
        return out_t, out_u, out_v, layer, off

    def draw_mesh(self, layer: float, edge_cm: float = CAP_DRAW_EDGE_CM) -> tuple[np.ndarray, np.ndarray]:
        """The cap at a layer as drawn: (points (n, 3), triangles (m, 3)), each scalp triangle cut into k x k (its
        longest edge / edge_cm, at most CAP_DRAW_SPLIT_MAX) and placed by `point`, so a large scalp triangle draws as
        part of the dome, not as a flat plane."""
        A, B, C = self.V[self.T[:, 0]], self.V[self.T[:, 1]], self.V[self.T[:, 2]]
        longest = np.maximum.reduce([np.linalg.norm(B - A, axis=1), np.linalg.norm(C - B, axis=1),
                                     np.linalg.norm(A - C, axis=1)]) * self.cm
        ks = np.clip(np.ceil(longest / max(edge_cm, 1e-6)).astype(int), 1, CAP_DRAW_SPLIT_MAX)
        pts, tris, base = [], [], 0
        for k in np.unique(ks):
            sel = np.where(ks == k)[0]
            ii, jj = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing="ij")
            keep = (ii + jj) <= k
            u, v = (ii[keep] / k), (jj[keep] / k)                 # local grid, row-major over (i, j)
            idx = -np.ones((k + 1, k + 1), int)
            idx[keep] = np.arange(keep.sum())
            loc = []
            for i in range(k):
                for j in range(k - i):
                    loc.append((idx[i, j], idx[i + 1, j], idx[i, j + 1]))
                    if j < k - i - 1:
                        loc.append((idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]))
            loc = np.array(loc, int)
            n = len(u)
            tri = np.repeat(sel, n)
            pts.append(self.point(tri, np.tile(u, len(sel)), np.tile(v, len(sel)), layer))
            tris.append((loc[None] + (base + np.arange(len(sel)) * n)[:, None, None]).reshape(-1, 3))
            base += n * len(sel)
        return np.concatenate(pts), np.concatenate(tris)

    def hit(self, origin, direction, layer: float):
        """Where a ray meets the cap at a layer: (position, triangle, u, v), or None."""
        P = self.points(layer)
        r = _ray_tris(origin, direction, P[self.T[:, 0]], P[self.T[:, 1]], P[self.T[:, 2]])
        if r is None:
            return None
        dist, i, u, v = r
        return np.asarray(origin, float) + _unit(np.asarray(direction, float)) * dist, i, u, v

    def hairline_distance_cm(self, border: Sequence[int] | None = None) -> float:
        """The crown to the hairline: the median distance of the scalp's border vertices (default key spacing)."""
        if border is None:
            from collections import Counter
            E = Counter()
            for t in self.T:
                for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                    E[(min(a, b), max(a, b))] += 1
            border = sorted({x for e, c in E.items() if c == 1 for x in e})
        return float(np.median(self.r_cm[list(border)])) if len(border) else float(self.r_cm.max())

    def default_key_distances(self) -> list[float]:
        """Where new profile keys go: 0, 1/4, 1/2, 3/4 of the crown-to-hairline distance, rounded to 0.5 cm."""
        d = self.hairline_distance_cm()
        return [round(k * d * 2) / 2 for k in KEY_SHARES]


# ----------------------------------------------------------------------------------------------------- layers
def step_layer(kind: str, value: float, steps: int) -> float:
    """+ / - on the picked shell: a cap by CAP_LAYER_STEP of the profile, a sheet by SHEET_STEP_MM, clamped."""
    if kind == "cap":
        lo, hi = CAP_LAYER_RANGE
        return min(hi, max(lo, round((value + steps * CAP_LAYER_STEP) / CAP_LAYER_STEP) * CAP_LAYER_STEP))
    lo, hi = SHEET_RANGE_MM
    return min(hi, max(lo, round((value + steps * SHEET_STEP_MM) / SHEET_STEP_MM) * SHEET_STEP_MM))


def root_ramp(u: np.ndarray, rise: float) -> np.ndarray:
    """The share of the shell height reached at arc distance u from the root (same units as rise): a smoothstep."""
    x = np.clip(np.asarray(u, float) / max(rise, 1e-9), 0.0, 1.0)
    return x * x * (3 - 2 * x)


def rise_cm(height_mm: float) -> float:
    """The root ramp's length: max(2 cm, 1.5 x the shell's height there)."""
    return max(2.0, 1.5 * height_mm / 10.0)


# ----------------------------------------------------------------------------------------------------- bindings
def bind(mesh, points) -> list[list[float]]:
    """A lock's binding coordinates for its handle positions: [s, t, h_mm] on a sheet, [triangle, u, v, layer]
    packed as [triangle, [u, v], layer] on a cap (spec: a = prim, b = uv, h = layer)."""
    if isinstance(mesh, SheetMesh):
        s, t, h, _off = mesh.coords(points)
        return [[float(a), float(b), float(c)] for a, b, c in zip(s, t, h)]
    tri, u, v, layer, _off = mesh.coords(points)
    return [[int(f), [float(a), float(b)], float(c)] for f, a, b, c in zip(tri, u, v, layer)]


def rebuild(mesh, coords) -> np.ndarray:
    """Handle positions from a binding on the (possibly edited) shell."""
    if not coords:
        return np.zeros((0, 3))
    if isinstance(mesh, SheetMesh):
        c = np.asarray(coords, float)
        return mesh.point(c[:, 0], c[:, 1], c[:, 2])
    tri = [int(c[0]) for c in coords]
    u = [float(c[1][0]) for c in coords]
    v = [float(c[1][1]) for c in coords]
    layer = [float(c[2]) for c in coords]
    return mesh.point(tri, u, v, layer)


def build(shell, shells_by_id: dict, scalp_P=None, scalp_T=None, centre=(0.0, 0.0, 0.0), n: int = SHEET_GRID,
          cm_per_unit: float = 100.0):
    """The mesh of a `model.Shell` (a sheet whose line is another's takes that line, `resolve_line`)."""
    if shell.kind == "cap":
        if scalp_P is None or scalp_T is None:
            raise ValueError("a cap needs the rest scalp")
        return CapMesh(shell.crown, shell.keys, scalp_P, scalp_T, shell.part, centre, cm_per_unit)
    return SheetMesh(resolve_line(shell, shells_by_id), shell.bottom, shell.bend, centre, n, cm_per_unit)


def resolve_line(shell, shells_by_id: dict):
    """The 3 points of a sheet's line, following {"of": id} links (a loop or a missing sheet raises KeyError)."""
    seen = set()
    s = shell
    while isinstance(s.line, dict):
        if s.id in seen:
            raise KeyError(f"line loop at shell {s.id}")
        seen.add(s.id)
        s = shells_by_id[int(s.line["of"])]
    return s.line


def mirror_point(p) -> list[float]:
    return [-float(p[0]), float(p[1]), float(p[2])]


__all__ = [
    "SHEET_GRID", "CAP_LAYER_STEP", "CAP_LAYER_RANGE", "SHEET_STEP_MM", "SHEET_RANGE_MM", "BEND_T", "BEND_T_SHORT",
    "natural_spline", "curve_through", "profile_mm", "smooth_normals", "CAP_NORMAL_SIGMA_CM", "bend_values", "default_bend", "SheetMesh", "CapMesh", "step_layer",
    "root_ramp", "rise_cm", "bind", "rebuild", "build", "resolve_line", "mirror_point",
]
