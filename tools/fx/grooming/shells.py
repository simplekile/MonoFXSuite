"""Hair shells (docs/plans/grooming_hair_shell_draw.md): the geometry of a shell built from its record (`model.Shell`),
a point's coordinates on it, a ray hit, its layers and a lock's binding. numpy only (no hou, no scipy), so the panel,
the viewer states and pytest share it. Meshes are never stored: they are built from the record when needed.

Units: positions in scene units (rest space), `cm_per_unit` scene units to cm (Helen: metres, 100). Record values
keep the units the artist reads: profile keys [r_cm, h_mm], sheet bend push in cm, heights and layers in mm.

- Loft (L1, schema 17: every shell): `LoftMesh`, K sections of M points lofted into an interpolating surface; the
  scalp is only its guard (`GUARD_MM`, shared with D4's stroke) and where a quick cap starts (`quick_cap_sections`).
  Its layer is mm along its normal on every shell. `build` makes one from any record; a seeded record (a D2 cap's
  crown and keys, a migrated D1 sheet) gets its points from the seed.
- Cap (D2, t183 / t184): `CapMesh`, the rest scalp pushed out along its normal by the profile. The Cap tool still draws
  its rings with it (L2 replaces that tool); its layer is the share of the profile.
- Sheet (D1, t184 SheetV2): `SheetMesh`, a line across lofted straight to the bottom, pushed by the bend handles. Only a
  migrated sheet's seed is sampled on it now (`sheet_sections`).
"""
from __future__ import annotations

import math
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

def mm_per_unit(cm_per_unit: float) -> float:
    """Millimetres in one scene unit: 10 x cm_per_unit (Helen, metres: 1000). Every mm <-> scene unit conversion of
    the shell code goes through this or `unit_per_mm` (before L1 some wrote mm / 1000 x cm / 100, right only at 100)."""
    return 10.0 * float(cm_per_unit)


def unit_per_mm(cm_per_unit: float) -> float:
    """Scene units in one mm: 1 / (10 x cm_per_unit)."""
    return 1.0 / mm_per_unit(cm_per_unit)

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
        if np.einsum("ijk,ijk->", N0, G0 - self.centre) < 0:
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
        if np.einsum("ijk,ijk->", N, G - self.centre) < 0:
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
        h = np.broadcast_to(np.asarray(h_mm, float), s.shape) * unit_per_mm(self.cm)
        return self._interp(self.G, s, t) + h[:, None] * _unit(self._interp(self.N, s, t))

    def coords(self, X) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(s, t, h mm, off) of each point: the sheet point it lies over and its height along the normal there; `off`
        where it lies past a side or the tip (the line's edge is the root side and never off)."""
        X = np.atleast_2d(np.asarray(X, float))
        P = self.G.reshape(-1, 3)
        idx = _nearest(X, P)
        s = (idx // self.n) / (self.n - 1)
        t = (idx % self.n) / (self.n - 1)
        unit_mm = mm_per_unit(self.cm)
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
        P = self.G.reshape(-1, 3) + self.N.reshape(-1, 3) * (h_mm * unit_per_mm(self.cm))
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
        to 0 where that height reaches the part's `fade_mm` (schema 17; 0: no fade)."""
        fade = float(self.part.get("fade_mm") or 0.0) if self.part else 0.0
        h = layer * self.prof_mm
        k = np.clip(1.0 - h / fade, 0.0, 1.0) if fade > 0 else 1.0
        return h * (1.0 - self.pinch * k)

    def points(self, layer: float) -> np.ndarray:
        """The cap's vertices at a layer (same topology as the scalp)."""
        return self.V + self.Nv * (self.heights_mm(layer) * unit_per_mm(self.cm))[:, None]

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
        return P + N * (layer * prof * unit_per_mm(self.cm))[:, None]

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
        unit_mm = mm_per_unit(self.cm)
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


# ----------------------------------------------------------------------------------------------------- loft (L1)
# The loft shell (docs/plans/grooming_hair_shell_draw.md sections 2, 3, 7): K sections of M points, closed (rings,
# maybe an apex) or open (rows across), an interpolating surface: Catmull-Rom across each section, a natural cubic
# along the sections (uniform). The scalp is only the guard (and where a quick cap starts).
GUARD_MM = 2.0              # no point of a shell or a stroke under the scalp + this (D4 imports it)
LOFT_STEP_MM = 5.0          # + / - on any shell
LOFT_RANGE_MM = (-50.0, 50.0)
LOFT_SHEET_FLOOR_MM = -30.0  # - on a shell that is nowhere over the scalp (nothing to stop at)
LOFT_GRID_CLOSED = (96, 48)  # around x along: what is drawn and hit (1.2 ms, t188)
LOFT_GRID_OPEN = (64, 64)    # across x along
QUICK_CAP_RINGS = 4
QUICK_CAP_POINTS = 10
DOME_HEIGHT_MM = 15.0       # the quick cap's dome (the user, 2026-12-12): DOME_COVER of the scalp at least this under it
DOME_COVER = 0.95           # the rest (a few points at the hairline) is the guard's: t193, every grid point 5 mm up or more
QUICK_SHEET_SECTIONS = 6
QUICK_SHEET_POINTS = 5
MIRROR_ON_CM = 1.0          # a quick start within this of x = 0 starts with Mirror X on
_HAIRLINE_BINS = 72


def _phantom(m: int, end: bool) -> np.ndarray:
    """The weights of an open row's phantom end point: 3 P0 - 3 P1 + P2 (a parabola stays one), 2 P0 - P1 for 2."""
    w = np.zeros(m)
    idx = list(range(m - 1, -1, -1)) if end else list(range(m))
    if m >= 3:
        w[idx[0]] += 3.0
        w[idx[1]] -= 3.0
        w[idx[2]] += 1.0
    else:
        w[idx[0]] += 2.0
        w[idx[-1]] -= 1.0
    return w


def catmull_weights(s, m: int, closed: bool) -> np.ndarray:
    """Weights (n, m) of a section's m points for the Catmull-Rom curve through them at s in 0..1: periodic on a ring
    (point j at s = j / m), open from point 0 at s = 0 to point m - 1 at s = 1 with `_phantom` ends."""
    s = np.atleast_1d(np.asarray(s, float))
    if closed:
        x, segs = np.mod(s, 1.0) * m, m
    else:
        x, segs = np.clip(s, 0.0, 1.0) * (m - 1), m - 1
    i = np.clip(np.floor(x).astype(int), 0, segs - 1)
    u = x - i
    u2, u3 = u * u, u * u * u
    b = np.stack([0.5 * (-u + 2 * u2 - u3), 0.5 * (2 - 5 * u2 + 3 * u3), 0.5 * (u + 4 * u2 - 3 * u3),
                  0.5 * (u3 - u2)], 1)
    W = np.zeros((len(s), m))
    rows = np.arange(len(s))
    for k in range(4):
        idx = i - 1 + k
        if closed:
            np.add.at(W, (rows, idx % m), b[:, k])
            continue
        mid = (idx >= 0) & (idx <= m - 1)
        np.add.at(W, (rows[mid], idx[mid]), b[mid, k])
        for sel, end in ((idx < 0, False), (idx > m - 1, True)):
            if sel.any():
                W[sel] += b[sel, k][:, None] * _phantom(m, end)[None]
    return W


def spline_weights(t, k: int) -> np.ndarray:
    """Weights (n, k) of k sections for the natural cubic spline through them at t in 0..1 (section i at i / (k-1))."""
    return natural_spline(np.linspace(0.0, 1.0, k), np.eye(k), np.clip(np.atleast_1d(np.asarray(t, float)), 0, 1))


_SCALPS: dict = {}


class Scalp:
    """The rest scalp as a loft reads it: triangles turned outward, normals blurred (`smooth_normals`), its border
    vertices (the hairline), the nearest vertex of a point and a point's height over it. Kept per scalp (`of`)."""

    def __init__(self, V, T, centre=None, cm_per_unit: float = 100.0):
        self.cm = float(cm_per_unit)
        self.V = np.asarray(V, float)
        self.T = np.asarray(T, int)
        self.centre = self.V.mean(0) if centre is None else np.asarray(centre, float)
        A, B, C = self.V[self.T[:, 0]], self.V[self.T[:, 1]], self.V[self.T[:, 2]]
        if np.einsum("ij,ij->i", np.cross(B - A, C - A), (A + B + C) / 3 - self.centre).sum() < 0:
            self.T = self.T[:, [0, 2, 1]]
        self.Nv = smooth_normals(self.V, self.T, self.centre, self.cm)
        E = np.sort(np.concatenate([self.T[:, [0, 1]], self.T[:, [1, 2]], self.T[:, [2, 0]]]), 1)
        e, c = np.unique(E, axis=0, return_counts=True)
        self.border = np.zeros(len(self.V), bool)
        self.border[e[c == 1].ravel()] = True

    @classmethod
    def of(cls, V, T, centre=None, cm_per_unit: float = 100.0) -> "Scalp":
        import hashlib
        V, T = np.asarray(V, float), np.asarray(T, int)
        key = hashlib.sha1(V.tobytes() + T.tobytes() + np.asarray(
            V.mean(0) if centre is None else centre, float).tobytes() + repr(float(cm_per_unit)).encode()).hexdigest()
        got = _SCALPS.get(key)
        if got is None:
            if len(_SCALPS) > 4:
                _SCALPS.clear()
            got = _SCALPS[key] = cls(V, T, centre, cm_per_unit)
        return got

    def nearest(self, X) -> np.ndarray:
        return _nearest(np.atleast_2d(np.asarray(X, float)), self.V)

    def height_mm(self, X, foot=None) -> np.ndarray:
        """Signed height (mm) of each point over its nearest scalp vertex, along that vertex's blurred normal."""
        X = np.atleast_2d(np.asarray(X, float))
        foot = self.nearest(X) if foot is None else foot
        return np.einsum("ij,ij->i", X - self.V[foot], self.Nv[foot]) * mm_per_unit(self.cm)

    def samples(self) -> tuple[np.ndarray, np.ndarray]:
        """Points on the scalp, denser than its vertices (each triangle's centre and edge middles too), with their
        blurred normals: where a quick start places its points."""
        if getattr(self, "_samples", None) is None:
            T, V, N = self.T, self.V, self.Nv
            w = np.array([[1 / 3, 1 / 3, 1 / 3], [0.5, 0.5, 0.0], [0.0, 0.5, 0.5], [0.5, 0.0, 0.5]])
            P = [V] + [np.einsum("k,fkj->fj", x, V[T]) for x in w]
            Q = [N] + [np.einsum("k,fkj->fj", x, N[T]) for x in w]
            self._samples = (np.concatenate(P), _unit(np.concatenate(Q)))
        return self._samples


def _az(P, crown) -> np.ndarray:
    """Azimuth round the crown seen from above (y up): 0 in front (+z), +-pi at the back, +pi/2 at +x."""
    d = np.atleast_2d(P) - np.asarray(crown, float)
    return np.arctan2(d[:, 0], d[:, 2])


def hairline_by_azimuth(scalp: Scalp, crown, bins: int = _HAIRLINE_BINS) -> tuple[np.ndarray, np.ndarray]:
    """The crown to the hairline (straight, scene units) per azimuth: the median distance of the border vertices
    within 6 degrees, gaps filled round the circle, smoothed over 5 bins. (azimuths, distances)."""
    B = scalp.V[scalp.border]
    az, r = _az(B, crown), np.linalg.norm(B - np.asarray(crown, float), axis=1)
    th = np.linspace(-np.pi, np.pi, bins, endpoint=False)
    out = np.full(bins, np.nan)
    for i, b in enumerate(th):
        k = np.abs((az - b + np.pi) % (2 * np.pi) - np.pi) < np.radians(6)
        if k.any():
            out[i] = np.median(r[k])
    good = ~np.isnan(out)
    if not good.any():
        out[:] = np.linalg.norm(scalp.V - np.asarray(crown, float), axis=1).max()
    else:
        out = np.interp(np.arange(bins), np.where(good)[0], out[good], period=bins)
    out = np.convolve(np.r_[out[-2:], out, out[:2]], np.ones(5) / 5, "valid")
    return th, out


def quick_cap_sections(crown, keys, scalp: Scalp, rings: int = QUICK_CAP_RINGS, points: int = QUICK_CAP_POINTS):
    """The crown click (section 3): the apex over the crown and `rings` rings of `points` points on the scalp at
    1/rings .. 1 of each direction's crown-to-hairline distance (the last ring is the hairline), each lifted along the
    blurred normal by the profile `keys` ([[r_cm, h_mm], ...]) at its distance. Columns start at the back and go
    evenly round, so column j and column (points - j) mod points mirror each other across x = 0. (apex, (rings,
    points, 3))."""
    crown = np.asarray(crown, float)
    SP, SN = scalp.samples()
    rr = np.linalg.norm(SP - crown, axis=1)
    lift = lambda P, N: P + N * (profile_mm(keys, np.linalg.norm(P - crown, axis=1) * scalp.cm)  # noqa: E731
                                 * unit_per_mm(scalp.cm))[:, None]
    i0 = int(np.argmin(rr))
    apex = lift(SP[i0:i0 + 1], SN[i0:i0 + 1])[0]
    return apex, np.array([lift(SP[idx], SN[idx]) for idx in _cap_feet(crown, scalp, SP, rings, points)])


def dome_fit(scalp: Scalp) -> tuple[np.ndarray, np.ndarray]:
    """An ellipsoid with its axes along x / y / z fitted to the scalp's points: least squares of
    A x^2 + B y^2 + C z^2 + D x + E y + F z = 1 (linear), centre and radii by completing the squares. The x terms
    are about 0 and D is left out when the scalp lies about x = 0, so Mirror X stays exact. Falls back to a sphere
    round the scalp's centre when the fit is not an ellipsoid. (centre, radii)."""
    V = np.asarray(scalp.V, float)
    sym = scalp_symmetric(V, scalp.cm)
    o = V.mean(0)
    if sym:
        o[0] = 0.0
    X = V - o
    cols = [X[:, 0] ** 2, X[:, 1] ** 2, X[:, 2] ** 2, X[:, 1], X[:, 2]] + ([] if sym else [X[:, 0]])
    w, *_r = np.linalg.lstsq(np.stack(cols, 1), np.ones(len(X)), rcond=None)
    A, B, C, E, F = w[:5]
    D = 0.0 if sym else w[5]
    span = V.max(0) - V.min(0)
    if min(A, B, C) > 1e-12:
        c = np.array([-D / (2 * A), -E / (2 * B), -F / (2 * C)])
        g = 1.0 + A * c[0] ** 2 + B * c[1] ** 2 + C * c[2] ** 2
        if g > 0:
            r = np.sqrt(g / np.array([A, B, C]))
            if np.all(r < 4.0 * span.max()):
                return o + c, r
    c = np.array(scalp.centre, float)
    return c, np.full(3, float(np.linalg.norm(V - c, axis=1).mean()))


def dome_cap_sections(crown, scalp: Scalp, height_mm: float = DOME_HEIGHT_MM, rings: int = QUICK_CAP_RINGS,
                      points: int = QUICK_CAP_POINTS, cover: float = DOME_COVER):
    """The crown click (section 3, the user 2026-12-12: "cap vẫn theo form đầu à?"): a smooth dome, not the scalp
    lifted. `dome_fit`'s ellipsoid with every radius grown by the least amount that leaves `cover` of the scalp's points
    at least `height_mm` under it (along the ray from its centre); the apex over the crown and `rings` rings of `points`
    points. Each ring is a round, tilted plane cut of the dome (`_dome_ring`, the user 2026-12-12: rings through the
    feet copied the hairline's wobble, 11-13 % out of plane): the plane fitted to where the rays through the quick cap's
    feet on the scalp (1/rings .. 1 of each direction's crown-to-hairline distance) meet the dome, its points even by
    arc length. Columns as `quick_cap_sections`. The scalp is only the guard after that. (apex, (rings, points, 3))."""
    crown = np.asarray(crown, float)
    c, r = dome_fit(scalp)
    h = float(height_mm) * unit_per_mm(scalp.cm)
    V = scalp.V - c
    dist = np.linalg.norm(V, axis=1)

    def clearance(grow):
        return dist / np.sqrt(((V / (r + grow)) ** 2).sum(1)) - dist

    lo, hi = -0.5 * float(r.min()), float(r.max()) + 10.0 * h
    for _ in range(48):                         # the least growth that leaves every scalp point h under the dome
        mid = 0.5 * (lo + hi)
        lo, hi = (lo, mid) if np.quantile(clearance(mid), 1.0 - cover) >= h else (mid, hi)
    R = r + hi

    def on_dome(P):
        d = np.atleast_2d(P) - c
        return c + d / np.sqrt(((d / R) ** 2).sum(1))[:, None]

    SP, _SN = scalp.samples()
    feet = _cap_feet(crown, scalp, SP, rings, points)
    apex = on_dome(crown)[0]
    sym = abs(float(c[0])) * scalp.cm <= 1e-9 * max(1.0, scalp.cm)
    return apex, np.array([_dome_ring(on_dome(SP[idx]), c, R, points, sym) for idx in feet])


def _dome_ring(F, c, R, points: int, sym: bool) -> np.ndarray:
    """One ring of the dome cap (the user, 2026-12-12, after the wavy lines): the plane fitted to the ring's feet on
    the dome (least squares; its normal kept in the y-z plane when the dome lies about x = 0, so Mirror X is exact) cuts
    the ellipsoid (centre `c`, radii `R`) in an ellipse; `points` points go evenly round it by arc length, column 0 at
    the back (the azimuth seen from above nearest -pi), then towards -x as the feet go. With `sym` column j and column
    (points - j) are exact twins across x = 0. A plane that misses the dome keeps the feet. (points, 3)."""
    F = np.asarray(F, float)
    o = F.mean(0)
    if sym:
        o[0] = 0.0
        d = F[:, 1:] - o[1:]
        _w, v = np.linalg.eigh(d.T @ d)
        n = np.array([0.0, v[0, 0], v[1, 0]])
    else:
        d = F - o
        _w, v = np.linalg.eigh(d.T @ d)
        n = v[:, 0]
    n = n / np.linalg.norm(n)
    e1 = np.array([1.0, 0.0, 0.0]) - n[0] * n
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(n, e1)
    E = np.stack([e1, e2], 1)                                   # 3 x 2, the plane's axes
    Q = np.diag(1.0 / np.asarray(R, float) ** 2)
    M = E.T @ Q @ E
    b = E.T @ Q @ (o - c)
    k = float((o - c) @ Q @ (o - c))
    w0 = -np.linalg.solve(M, b)
    s = 1.0 - k + float(b @ np.linalg.solve(M, b))
    if s <= 1e-12:
        return F
    lam, U = np.linalg.eigh(M / s)                               # (w - w0)^T (M / s) (w - w0) = 1
    t = np.linspace(0.0, 2.0 * np.pi, 4097)
    W = w0[None] + (U @ np.stack([np.cos(t) / np.sqrt(lam[0]), np.sin(t) / np.sqrt(lam[1])])).T
    P = o + W @ E.T                                              # dense ring, closed (last = first)
    mid = P[:-1].mean(0)
    az = np.arctan2(P[:-1, 0] - mid[0], P[:-1, 2] - mid[2])
    i0 = int(np.argmax(np.abs(az)))                              # nearest the back, +-pi
    P = np.vstack([np.roll(P[:-1], -i0, 0), np.roll(P[:-1], -i0, 0)[:1]])
    if np.sign(np.mean(F[: len(F) // 2, 0] - mid[0])) != np.sign(np.mean(P[1:len(P) // 2, 0] - mid[0])):
        P = P[::-1]                                              # the same way round as the feet
    if sym:                                                      # the back point exactly on x = 0
        P[0, 0] = P[-1, 0] = 0.0
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    L = np.r_[0.0, np.cumsum(seg)]
    want = L[-1] * np.arange(points) / points
    ring = np.stack([np.interp(want, L, P[:, i]) for i in range(3)], 1)
    if sym:
        for j in range(1, (points + 1) // 2):
            ring[points - j] = ring[j] * [-1.0, 1.0, 1.0]
        ring[0, 0] = 0.0
        if points % 2 == 0:
            ring[points // 2, 0] = 0.0
    return ring


def _cap_feet(crown, scalp: Scalp, SP, rings: int, points: int) -> list[list[int]]:
    """The quick cap's feet: per ring, the scalp sample nearest each column's direction at its share of the way to the
    hairline."""
    th, rh = hairline_by_azimuth(scalp, crown)
    thetas = -np.pi + 2 * np.pi * np.arange(points) / points
    r_line = np.interp(thetas, th, rh, period=2 * np.pi)
    az, rr = _az(SP, crown), np.linalg.norm(SP - crown, axis=1)
    out = []
    for k in range(1, rings + 1):
        share = k / rings
        idx = []
        for th_j, r_j in zip(thetas, r_line):
            r = share * r_j
            da = np.abs((az - th_j + np.pi) % (2 * np.pi) - np.pi)
            idx.append(int(np.argmin((da * max(r, 0.01 * 100.0 / scalp.cm)) ** 2 + (rr - r) ** 2)))
        out.append(idx)
    return out


def sheet_sections(line, bottom, bend=(), centre=(0.0, 0.0, 0.0), cm_per_unit: float = 100.0,
                   sections: int = QUICK_SHEET_SECTIONS, points: int = QUICK_SHEET_POINTS) -> np.ndarray:
    """A D1 / D3 sheet (line, bottom, bend handles) sampled as an open loft: `sections` rows from the line down to the
    tip, `points` across each, ON the bent sheet (`SheetMesh`). (sections, points, 3)."""
    sm = SheetMesh(line, bottom, bend, centre, SHEET_GRID, cm_per_unit)
    s, t = np.meshgrid(np.linspace(0, 1, points), np.linspace(0, 1, sections))
    return sm.point(s.ravel(), t.ravel()).reshape(sections, points, 3)


def scalp_symmetric(V, cm_per_unit: float) -> bool:
    """The scalp lies about x = 0 (its points' mean x within MIRROR_ON_CM): the dome's rule (`dome_fit`), and the Pen's
    for a Mirror X twin without a shell."""
    V = np.asarray(V, float).reshape(-1, 3)
    return bool(len(V)) and abs(float(V[:, 0].mean())) * float(cm_per_unit) <= MIRROR_ON_CM


def mirror_on(points, cm_per_unit: float) -> bool:
    """Mirror X starts on for a quick start within MIRROR_ON_CM of x = 0."""
    return abs(float(np.asarray(points, float).reshape(-1, 3)[:, 0].mean())) * cm_per_unit <= MIRROR_ON_CM


def loft_layer_text(layer_mm: float, height_mm: float | None = None) -> str:
    """The layer readout on any shell: steps and mm ("+2, 10 mm"), "0, on the shell", "at the scalp here" where the
    guard holds the layer up. No dot joins."""
    if height_mm is not None and height_mm <= GUARD_MM + 0.5:
        return "at the scalp here"
    n = int(round(float(layer_mm) / LOFT_STEP_MM))
    if n == 0 and abs(float(layer_mm)) < 0.5:
        return "0, on the shell"
    return f"{n:+d}, {float(layer_mm):.0f} mm"


def step_layer_mm(value: float, steps: int, lo: float = LOFT_RANGE_MM[0], hi: float = LOFT_RANGE_MM[1]) -> float:
    """+ / - by LOFT_STEP_MM, on the step grid, clamped to [lo, hi]."""
    v = round((float(value) + int(steps) * LOFT_STEP_MM) / LOFT_STEP_MM) * LOFT_STEP_MM
    return float(min(hi, max(lo, v)))


class LoftMesh:
    """A loft shell built from its points (section 2). `sections` (K, M, 3) in rest space; `closed` rings or rows;
    `apex` the point a closed loft's first ring closes on (or None). With the rest scalp (`scalp_P`, `scalp_T`) it
    keeps the guard (no point under the scalp + GUARD_MM where it lies over the scalp) and the part's pinch.

    Coordinates (s, t, h_mm): s across (0..1, periodic on a ring, column j at j / M; open: j / (M - 1)), t along
    (section i at i / (K - 1), the apex counting as section 0), h mm along the normal. They are on the loft itself,
    before the part and the guard (a binding stays put when the part changes). Normals point away from the head's
    centre on a closed loft, level away from the head's vertical axis on an open one (D3's rule)."""

    def __init__(self, sections, closed: bool = False, apex=None, scalp_P=None, scalp_T=None, centre=None,
                 part: dict | None = None, cm_per_unit: float = 100.0, grid: tuple[int, int] | None = None):
        self.cm = float(cm_per_unit)
        self.closed = bool(closed)
        S = np.asarray(sections, float)
        if S.ndim != 3 or S.shape[2] != 3:
            raise ValueError("a loft is sections of points")
        self.sections = S.copy()
        self.apex = np.asarray(apex, float) if (apex is not None and self.closed) else None
        if self.apex is not None:
            S = np.concatenate([np.repeat(self.apex[None, None], S.shape[1], 1), S])
        self.S, (self.K, self.M) = S, S.shape[:2]
        if self.K < 2 or self.M < (4 if self.closed else 3):
            raise ValueError("a loft needs 2 sections (the apex counts) of 4 points on a ring, 3 on a row")
        self.scalp = Scalp.of(scalp_P, scalp_T, centre, self.cm) if scalp_P is not None else None
        if centre is not None:
            self.centre = np.asarray(centre, float)
        elif self.scalp is not None:
            self.centre = self.scalp.centre
        else:
            self.centre = S.reshape(-1, 3).mean(0)
        nu, nv = grid or (LOFT_GRID_CLOSED if self.closed else LOFT_GRID_OPEN)
        self.nu, self.nv = int(nu), int(nv)
        su = np.arange(self.nu) / self.nu if self.closed else np.linspace(0.0, 1.0, self.nu)
        tv = np.linspace(0.0, 1.0, self.nv)
        s, t = np.meshgrid(su, tv)                             # (nv, nu)
        st = np.stack([s.ravel(), t.ravel()], 1)
        vid = np.arange(self.nv * self.nu).reshape(self.nv, self.nu)
        if self.apex is not None:                               # the apex row is one point
            vid = vid - (self.nu - 1)
            vid[0] = 0
            st = np.concatenate([[[0.0, 0.0]], st[self.nu:]])
        self.st = st
        self._sign = 1.0
        X, N = self._grid(su, tv)
        if self.apex is not None:
            X, N = np.concatenate([X[:1], X[self.nu:]]), np.concatenate([N[:1], N[self.nu:]])
            N[0] = _unit(N[1:1 + self.nu].mean(0))
        if self._outward(X, N) < 0:
            self._sign = -1.0
            N = -N
        self.P0, self.N = X, N
        cols = self.nu if self.closed else self.nu - 1
        ii, jj = np.meshgrid(np.arange(self.nv - 1), np.arange(cols), indexing="ij")
        kk = (jj + 1) % self.nu
        a, b, c, d = vid[ii, jj].ravel(), vid[ii + 1, jj].ravel(), vid[ii, kk].ravel(), vid[ii + 1, kk].ravel()
        first = a != c                                          # at the apex a quad is one triangle
        self.T = np.concatenate([np.stack([a, b, c], 1)[first], np.stack([c, b, d], 1)])
        self.part = part
        if self.scalp is not None:
            self.foot = self.scalp.nearest(self.P0)
            self.height_mm = self.scalp.height_mm(self.P0, self.foot)
            dist = np.linalg.norm(self.P0 - self.scalp.V[self.foot], axis=1) * mm_per_unit(self.cm)
            # over the scalp unless its nearest scalp point is on the border and it lies mostly beside it (past the
            # hairline: bangs over the forehead, sheets down the back)
            self.guarded = ~(self.scalp.border[self.foot] & (np.abs(self.height_mm) < 0.8 * dist))
            self.pinch = self._pinch(part)
        else:
            self.foot = None
            self.guarded = np.zeros(len(self.P0), bool)
            self.height_mm = np.full(len(self.P0), np.nan)
            self.pinch = np.zeros(len(self.P0))
        self._layers: dict = {}

    # ---- the surface
    def _outward(self, X, N) -> float:
        d = X - self.centre
        if self.closed:
            return float(np.einsum("ij,ij->", N, d))
        d[:, 1] = 0.0
        n = N.copy()
        n[:, 1] = 0.0
        return float(np.einsum("ij,ij->", n, d))

    def _grid(self, su, tv) -> tuple[np.ndarray, np.ndarray]:
        """Points and raw normals of the whole (nv x nu) grid from separable weights (a drag redraws in ~1 ms)."""
        e = 1e-4
        Ws = catmull_weights(su, self.M, self.closed)
        if self.closed:
            dWs = (catmull_weights(su + e, self.M, True) - catmull_weights(su - e, self.M, True)) / (2 * e)
        else:
            sp, sm = np.minimum(su + e, 1.0), np.maximum(su - e, 0.0)
            dWs = (catmull_weights(sp, self.M, False) - catmull_weights(sm, self.M, False)) / (sp - sm)[:, None]
        tp, tm = np.minimum(tv + e, 1.0), np.maximum(tv - e, 0.0)
        Wt = spline_weights(tv, self.K)
        dWt = (spline_weights(tp, self.K) - spline_weights(tm, self.K)) / (tp - tm)[:, None]
        X = np.einsum("vk,uj,kjd->vud", Wt, Ws, self.S).reshape(-1, 3)
        Xs = np.einsum("vk,uj,kjd->vud", Wt, dWs, self.S).reshape(-1, 3)
        Xt = np.einsum("vk,uj,kjd->vud", dWt, Ws, self.S).reshape(-1, 3)
        return X, _unit(np.cross(Xs, Xt))

    def _eval(self, s, t) -> np.ndarray:
        s, t = np.atleast_1d(np.asarray(s, float)), np.atleast_1d(np.asarray(t, float))
        return np.einsum("nk,nj,kjd->nd", spline_weights(t, self.K), catmull_weights(s, self.M, self.closed), self.S)

    def _eval_normal(self, s, t) -> tuple[np.ndarray, np.ndarray]:
        s, t = np.atleast_1d(np.asarray(s, float)), np.clip(np.atleast_1d(np.asarray(t, float)), 0.0, 1.0)
        if not self.closed:
            s = np.clip(s, 0.0, 1.0)
        e = 1e-4
        X = self._eval(s, t)
        if self.closed:
            Xs = (self._eval(s + e, t) - self._eval(s - e, t)) / (2 * e)
        else:
            sp, sm = np.minimum(s + e, 1.0), np.maximum(s - e, 0.0)
            Xs = (self._eval(sp, t) - self._eval(sm, t)) / (sp - sm)[:, None]
        tp, tm = np.minimum(t + e, 1.0), np.maximum(t - e, 0.0)
        Xt = (self._eval(s, tp) - self._eval(s, tm)) / (tp - tm)[:, None]
        C = np.cross(Xs, Xt)
        bad = np.linalg.norm(C, axis=1) < 1e-12 * max(1.0, float(np.abs(self.S).max())) ** 2
        if bad.any():                                           # the apex: the normal just below it
            t2 = np.minimum(t[bad] + 0.02, 1.0 - e)
            Xs2 = (self._eval(s[bad] + e, t2) - self._eval(s[bad] - e, t2)) / (2 * e)
            Xt2 = (self._eval(s[bad], t2 + e) - self._eval(s[bad], np.maximum(t2 - e, 0.0))) / (2 * e)
            C[bad] = np.cross(Xs2, Xt2)
        return X, self._sign * _unit(C)

    def _unit_mm(self) -> float:
        """Scene units in a mm."""
        return unit_per_mm(self.cm)

    def point(self, s, t, h_mm=0.0) -> np.ndarray:
        """Positions at (s, t, h mm along the normal) on the loft (no part, no guard); arrays broadcast."""
        s, t = np.atleast_1d(np.asarray(s, float)), np.atleast_1d(np.asarray(t, float))
        s, t = np.broadcast_arrays(s, t)
        h = np.broadcast_to(np.asarray(h_mm, float), s.shape)
        X, N = self._eval_normal(s, t)
        return X + N * (h * self._unit_mm())[:, None]

    def _pinch(self, part) -> np.ndarray:
        """Each vertex's share (0..depth) pulled toward the scalp by the part, from its scalp point's distance to the
        part line: depth on it, 0 past half its width (smoothstep)."""
        if not part or len(part.get("points") or ()) < 2:
            return np.zeros(len(self.P0))
        pts = np.asarray(part["points"], float)
        half = max(1e-6, float(part.get("width_cm", 1.0)) / 2.0 / self.cm)
        depth = float(part.get("depth", PART_DEPTH))
        a, ab = pts[:-1], pts[1:] - pts[:-1]
        F = self.scalp.V[self.foot]
        w = F[:, None, :] - a[None]
        u = np.clip(np.einsum("vkj,kj->vk", w, ab) / np.maximum((ab ** 2).sum(1), 1e-18), 0, 1)
        dist = np.linalg.norm(w - u[..., None] * ab[None], axis=2).min(1)
        x = np.clip(dist / half, 0, 1)
        return depth * (1 - x * x * (3 - 2 * x))

    def layer_points(self, layer_mm: float = 0.0) -> np.ndarray:
        """The drawn grid at a layer: the loft pushed `layer_mm` along its normal, pinched by the part (gone at the
        part's `fade_mm`), held at the scalp + GUARD_MM where it lies over the scalp."""
        key = round(float(layer_mm), 6)
        got = self._layers.get(key)
        if got is not None:
            return got
        X = self.P0 + self.N * (float(layer_mm) * self._unit_mm())
        if self.scalp is not None:
            Nf = self.scalp.Nv[self.foot]
            h = self.scalp.height_mm(X, self.foot)
            fade = float((self.part or {}).get("fade_mm") or 0.0)
            k = min(1.0, max(0.0, 1.0 - float(layer_mm) / fade)) if fade > 0 else 1.0
            pull = np.maximum(h, 0.0) * self.pinch * k
            X = X - Nf * (pull * self._unit_mm())[:, None]
            h = h - pull
            low = self.guarded & (h < GUARD_MM)
            X[low] += Nf[low] * ((GUARD_MM - h[low]) * self._unit_mm())[:, None]
            # pushed (or close) points again against their own nearest scalp vertex: deep layers move a point over
            # another vertex, whose blurred normal leans otherwise (Helen at -40 mm: 0.55 mm over, not 2)
            idx = np.where(self.guarded & (h < GUARD_MM + 3.0))[0]
            for _ in range(3):
                if not len(idx):
                    break
                f2 = self.scalp.nearest(X[idx])
                h2 = self.scalp.height_mm(X[idx], f2)
                bad = h2 < GUARD_MM - 1e-3
                idx, f2, h2 = idx[bad], f2[bad], h2[bad]
                X[idx] += self.scalp.Nv[f2] * ((GUARD_MM - h2) * self._unit_mm())[:, None]
        if len(self._layers) > 16:
            self._layers.clear()
        self._layers[key] = X
        return X

    def layer_surface(self, layer_mm: float = 0.0):
        """D4's contract (section 7): (points, triangles, normals) of the shell at a layer in mm."""
        return self.layer_points(layer_mm), self.T, self.N

    def layer_floor_mm(self) -> float:
        """The lowest layer: where the thickest guarded part reaches the guard (a step below), else
        LOFT_SHEET_FLOOR_MM."""
        h = self.height_mm[self.guarded]
        if not len(h):
            return LOFT_SHEET_FLOOR_MM
        return max(LOFT_RANGE_MM[0], -math.ceil(max(0.0, float(h.max()) - GUARD_MM) / LOFT_STEP_MM) * LOFT_STEP_MM)

    def step_layer(self, layer_mm: float, steps: int) -> float:
        return step_layer_mm(layer_mm, steps, self.layer_floor_mm(), LOFT_RANGE_MM[1])

    def layer_text(self, layer_mm: float, height_mm: float | None = None) -> str:
        return loft_layer_text(layer_mm, height_mm)

    # ---- points -> coordinates
    def coords(self, X) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(s, t, h mm, off) of each point: the loft point it lies over and its height along the normal there; `off`
        where it lies past the last section or an open loft's sides, mostly beside the loft (t184's rule). A Newton
        solve from the nearest grid point."""
        X = np.atleast_2d(np.asarray(X, float))
        i = _nearest(X, self.P0)
        s, t = self.st[i, 0].copy(), self.st[i, 1].copy()
        if self.apex is not None:
            t = np.maximum(t, 0.5 / (self.nv - 1))
        h = np.einsum("ij,ij->i", X - self.P0[i], self.N[i]) / self._unit_mm()
        e = 1e-4

        def diff(lo_hi, a, b):
            return (self.point(*lo_hi[1], h) - self.point(*lo_hi[0], h)) / np.maximum(b - a, 1e-12)[:, None]

        for _ in range(_NEWTON + 4):
            F = self.point(s, t, h) - X
            if self.closed:
                sp, sm = s + e, s - e
            else:
                sp, sm = np.minimum(s + e, 1.0), np.maximum(s - e, 0.0)
            tp, tm = np.minimum(t + e, 1.0), np.maximum(t - e, 0.0)
            Js = diff(((sm, t), (sp, t)), sm, sp)
            Jt = diff(((s, tm), (s, tp)), tm, tp)
            Jh = self.point(s, t, h + 1.0) - self.point(s, t, h)
            J = np.stack([Js, Jt, Jh], axis=2)
            bad = np.abs(np.linalg.det(J)) < 1e-30
            J[bad] = np.eye(3)
            step = np.linalg.solve(J, -F[:, :, None])[:, :, 0] * (~bad)[:, None]
            step[:, :2] = np.clip(step[:, :2], -0.1, 0.1)
            s = np.mod(s + step[:, 0], 1.0) if self.closed else np.clip(s + step[:, 0], 0.0, 1.0)
            t = np.clip(t + step[:, 1], 0.0, 1.0)
            h = h + step[:, 2]
            if np.abs(step[:, :2]).max() < 1e-8 and np.abs(step[:, 2]).max() < 1e-5:
                break
        resid = np.linalg.norm(self.point(s, t, h) - X, axis=1) / self._unit_mm()
        edge = t >= 1.0
        if not self.closed:
            edge |= (s <= 0.0) | (s >= 1.0)
        off = edge & (resid > 0.5) & (resid > OFF_SIDE * np.hypot(resid, h))
        return s, t, h, off

    def hit(self, origin, direction, layer_mm: float = 0.0):
        """Where a ray meets the shell at a layer from its outside (faces turned away from the ray are skipped):
        (position, s, t), or None."""
        P = self.layer_points(layer_mm)
        A, B, C = P[self.T[:, 0]], P[self.T[:, 1]], P[self.T[:, 2]]
        fn = np.cross(B - A, C - A)
        fn = np.where((np.einsum("ij,ij->i", fn, self.N[self.T].sum(1)) < 0)[:, None], -fn, fn)
        d = _unit(np.asarray(direction, float))
        front = fn @ d < 0
        if not front.any():
            return None
        r = _ray_tris(origin, d, A[front], B[front], C[front])
        if r is None:
            return None
        pos = np.asarray(origin, float) + d * r[0]
        s, t, _h, _off = self.coords(pos[None])
        return pos, float(s[0]), float(t[0])

    def length_cm(self) -> float:
        """The loft along its middle column, cm."""
        mid = self.point(np.full(32, 0.5 if not self.closed else 0.0), np.linspace(0, 1, 32))
        return float(np.linalg.norm(np.diff(mid, axis=0), axis=1).sum() * self.cm)


def _seed_part(part) -> dict | None:
    return part if part and len(part.get("points") or ()) >= 2 else None


def build(shell, scalp_P=None, scalp_T=None, centre=None, cm_per_unit: float = 100.0,
          grid: tuple[int, int] | None = None) -> LoftMesh:
    """The `LoftMesh` of a `model.Shell` (schema 17). A seeded shell (`seed`: a cap's crown and profile keys, or a
    D1 sheet's line, bottom and bend; migrated records and the D2 Cap tool's caps) gets its points from the seed:
    the quick cap over the scalp, or the sheet sampled at 6 x 5."""
    seed = getattr(shell, "seed", None)
    if seed and "crown" in seed:
        if scalp_P is None or scalp_T is None:
            raise ValueError("a cap needs the rest scalp")
        scalp = Scalp.of(scalp_P, scalp_T, centre, cm_per_unit)
        apex, secs = quick_cap_sections(seed["crown"], seed["keys"], scalp)
        return LoftMesh(secs, True, apex, scalp_P, scalp_T, scalp.centre, _seed_part(shell.part), cm_per_unit, grid)
    if seed and "line" in seed:
        c = centre if centre is not None else (np.asarray(scalp_P, float).mean(0) if scalp_P is not None else (0, 0, 0))
        secs = sheet_sections(seed["line"], seed["bottom"], seed.get("bend") or (), c, cm_per_unit)
        return LoftMesh(secs, False, None, scalp_P, scalp_T, centre, _seed_part(shell.part), cm_per_unit, grid)
    return LoftMesh(shell.sections, shell.closed, shell.apex, scalp_P, scalp_T, centre, _seed_part(shell.part),
                    cm_per_unit, grid)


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
    """A lock's binding coordinates for its handle positions: [s, t, h_mm] on a loft (or a D1 sheet), [triangle, [u, v],
    layer] on a D2 `CapMesh`."""
    if isinstance(mesh, (LoftMesh, SheetMesh)):
        s, t, h, _off = mesh.coords(points)
        return [[float(a), float(b), float(c)] for a, b, c in zip(s, t, h)]
    tri, u, v, layer, _off = mesh.coords(points)
    return [[int(f), [float(a), float(b)], float(c)] for f, a, b, c in zip(tri, u, v, layer)]


def rebuild(mesh, coords) -> np.ndarray:
    """Handle positions from a binding on the (possibly edited) shell."""
    if not coords:
        return np.zeros((0, 3))
    if isinstance(mesh, (LoftMesh, SheetMesh)):
        c = np.asarray(coords, float)
        return mesh.point(c[:, 0], c[:, 1], c[:, 2])
    tri = [int(c[0]) for c in coords]
    u = [float(c[1][0]) for c in coords]
    v = [float(c[1][1]) for c in coords]
    layer = [float(c[2]) for c in coords]
    return mesh.point(tri, u, v, layer)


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
    "mm_per_unit", "unit_per_mm",
    "SHEET_GRID", "CAP_LAYER_STEP", "CAP_LAYER_RANGE", "SHEET_STEP_MM", "SHEET_RANGE_MM", "BEND_T", "BEND_T_SHORT",
    "natural_spline", "curve_through", "profile_mm", "smooth_normals", "CAP_NORMAL_SIGMA_CM", "bend_values", "default_bend", "SheetMesh", "CapMesh", "step_layer",
    "root_ramp", "rise_cm", "bind", "rebuild", "build", "resolve_line", "mirror_point",
    "GUARD_MM", "LOFT_STEP_MM", "LOFT_RANGE_MM", "LOFT_GRID_CLOSED", "LOFT_GRID_OPEN", "QUICK_CAP_RINGS", "QUICK_CAP_POINTS",
    "QUICK_SHEET_SECTIONS", "QUICK_SHEET_POINTS", "MIRROR_ON_CM", "catmull_weights", "spline_weights", "Scalp",
    "hairline_by_azimuth", "quick_cap_sections", "dome_fit", "dome_cap_sections", "DOME_HEIGHT_MM", "DOME_COVER", "sheet_sections", "scalp_symmetric", "mirror_on", "loft_layer_text", "step_layer_mm",
    "LoftMesh",
]
