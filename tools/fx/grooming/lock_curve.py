"""A drawn lock's curve kinds (t250, the user's pick A, 2026-12-21: "vẽ kiểu bezier, cubic,..."): the kind is the
whole lock's, picked from the Curve menu (Draw lock toolbar, Edit points toolbar, Properties).

  through  the curve goes through every handle: the uniform Catmull-Rom, ends clamped (`logic.curve_points`), as every
           drawn lock before t250. A lock with no kind stored is this one, byte for byte.
  smooth   a cubic B-spline (uniform, clamped: it starts on the root and ends on the tip): the handles pull the curve
           towards them and it never kinks, as Houdini's Curve SOP with NURBS / B-spline. Handle k's place on the curve
           is the curve at its Greville abscissa (the mean of its three inner knots).
  bezier   cubic Bezier segments between the handles (anchors, on the curve), each handle with two arms (`arms`: per
           handle [in x, y, z, out x, y, z], offsets from the handle in scene units). The root's in arm and the tip's
           out arm are kept but not used.

Every function takes `kind` and `arms` with defaults that give "through", so callers that know nothing of kinds keep
their numbers. Switching kind (`convert`) keeps the shape: through -> bezier exactly (a Catmull-Rom segment is a cubic
Hermite, its Bezier arms are the slopes / 3), through -> smooth through the same points (B-spline interpolation), the
other ways by points on the old curve, the gap returned in cm. Pure (numpy)."""
from __future__ import annotations

import math

from tools.fx.grooming import config, logic

THROUGH = "through"
SMOOTH = "smooth"
BEZIER = "bezier"
KINDS = (THROUGH, SMOOTH, BEZIER)
LABELS = {THROUGH: "Through points", SMOOTH: "Smooth (B-spline)", BEZIER: "Bezier"}
HELP = {THROUGH: "The curve goes through every handle (Catmull-Rom)",
        SMOOTH: "A cubic B-spline: the handles pull the curve towards them, it never kinks",
        BEZIER: "Each handle has two arms: drag them to bend the curve (as Houdini's Curve SOP or a Pen tool)"}


def _np():
    import numpy as np
    return np


def clean_kind(kind) -> str:
    """A kind as stored: one of KINDS; None / "" = through. Anything else raises ValueError."""
    if kind in (None, ""):
        return THROUGH
    if kind not in KINDS:
        raise ValueError(f"unknown curve kind {kind!r}")
    return str(kind)


def clean_arms(arms, K: int | None = None) -> list[list[float]]:
    """Arms as stored: one [in x, y, z, out x, y, z] per handle, finite floats; [] = none. With K, a list for another
    count raises ValueError."""
    if arms is None:
        return []
    rows = list(arms)
    if not rows:
        return []
    if K is not None and len(rows) != int(K):
        raise ValueError(f"{len(rows)} arms for {K} handles")
    out = []
    for row in rows:
        vals = [float(v) for v in row]
        if len(vals) != 6 or not all(math.isfinite(v) for v in vals):
            raise ValueError(f"an arm is 6 finite numbers, not {row!r}")
        out.append(vals)
    return out


def _arms(H, arms):
    """(K, 2, 3) arms for handles H: the stored ones, else the Catmull-Rom's (`through_arms`)."""
    np = _np()
    K = len(H)
    if arms is not None and len(arms) == K:
        return np.asarray(arms, dtype=float).reshape(K, 2, 3)
    return through_arms(H)


def through_arms(handles):
    """(K, 2, 3): the Bezier arms that make the same curve as `logic.curve_points` through these handles: at handle k
    the slope m_k = (H_(k+1) - H_(k-1)) / 2 (ends clamped), out = m / 3, in = -m / 3."""
    np = _np()
    H = logic._arr(handles)
    K = len(H)
    if K == 0:
        return np.zeros((0, 2, 3))
    prev = H[np.maximum(np.arange(K) - 1, 0)]
    nxt = H[np.minimum(np.arange(K) + 1, K - 1)]
    m = (nxt - prev) / 2.0
    return np.stack([-m / 3.0, m / 3.0], axis=1)


# --- B-spline -------------------------------------------------------------------------------------------------------

def _degree(K: int) -> int:
    return max(1, min(3, K - 1))


def _knots(K: int):
    """Clamped uniform knots for K control points: degree p, K + p + 1 knots from 0 to K - p."""
    np = _np()
    p = _degree(K)
    inner = np.arange(1, K - p, dtype=float)
    return np.concatenate([np.zeros(p + 1), inner, np.full(p + 1, float(K - p))]), p


def _basis(K: int, t):
    """(len(t), K) B-spline basis values (Cox-de Boor) at parameters t in [0, K - p]."""
    np = _np()
    U, p = _knots(K)
    t = np.clip(np.asarray(t, dtype=float), 0.0, U[-1])
    n = len(U) - 1
    N = np.zeros((len(t), n))
    for i in range(n):
        N[:, i] = (U[i] <= t) & (t < U[i + 1])
    last = np.searchsorted(U, U[-1]) - 1        # t at the end belongs to the last non-empty span
    N[t >= U[-1], :] = 0.0
    N[t >= U[-1], last] = 1.0
    for d in range(1, p + 1):
        M = np.zeros((len(t), n - d))
        for i in range(n - d):
            a = U[i + d] - U[i]
            b = U[i + d + 1] - U[i + 1]
            left = (t - U[i]) / a * N[:, i] if a > 0 else 0.0
            right = (U[i + d + 1] - t) / b * N[:, i + 1] if b > 0 else 0.0
            M[:, i] = left + right
        N = M
    return N[:, :K]


def greville(K: int):
    """The parameter each of K control points belongs to (the mean of its p inner knots)."""
    np = _np()
    U, p = _knots(K)
    return np.asarray([U[i + 1:i + p + 1].mean() for i in range(K)])


def smooth_points(handles, per_segment: int = config.CURVE_SAMPLES):
    np = _np()
    H = logic._arr(handles)
    K = len(H)
    if K < 2:
        return H.copy()
    U, _p = _knots(K)
    t = np.linspace(0.0, U[-1], per_segment * (K - 1) + 1)
    return _basis(K, t) @ H


def smooth_through(points):
    """Control points of the smooth curve that goes through `points` at its Greville parameters (so each new handle's
    place on the curve is the old point)."""
    np = _np()
    Q = logic._arr(points)
    K = len(Q)
    if K < 3:
        return Q.copy()
    N = _basis(K, greville(K))
    return np.linalg.solve(N, Q)


# --- Bezier ---------------------------------------------------------------------------------------------------------

def bezier_points(handles, arms=None, per_segment: int = config.CURVE_SAMPLES):
    np = _np()
    H = logic._arr(handles)
    K = len(H)
    if K < 2:
        return H.copy()
    A = _arms(H, arms)
    f = np.linspace(0.0, 1.0, per_segment + 1)[:, None]
    out = [H[:1]]
    for k in range(K - 1):
        p0, p1, p2, p3 = H[k], H[k] + A[k, 1], H[k + 1] + A[k + 1, 0], H[k + 1]
        seg = ((1 - f) ** 3) * p0 + 3 * ((1 - f) ** 2) * f * p1 + 3 * (1 - f) * f * f * p2 + (f ** 3) * p3
        out.append(seg[1:])
    return np.concatenate(out)


# --- any kind ---------------------------------------------------------------------------------------------------------

def points(handles, kind: str = THROUGH, arms=None, per_segment: int = config.CURVE_SAMPLES):
    """The curve of a drawn lock's handles, densely sampled (`logic.curve_points` for through)."""
    kind = clean_kind(kind)
    if kind == SMOOTH:
        return smooth_points(handles, per_segment)
    if kind == BEZIER:
        return bezier_points(handles, arms, per_segment)
    return logic.curve_points(handles, per_segment)


def spine(handles, n_points: int, kind: str = THROUGH, arms=None):
    """A drawn lock's spine: its curve at n_points equal lengths, root first (`logic.drawn_spine` for through)."""
    np = _np()
    if clean_kind(kind) == THROUGH:
        return logic.drawn_spine(handles, n_points)
    C = points(handles, kind, arms)
    if len(C) < 2:
        return C
    return logic.at_lengths(C, np.linspace(0.0, logic.arc_lengths(C)[-1], int(n_points)))


def on_curve(handles, kind: str = THROUGH, arms=None):
    """(K, 3): where each handle's place on the curve is (the handles themselves but for smooth)."""
    np = _np()
    H = logic._arr(handles)
    if clean_kind(kind) != SMOOTH or len(H) < 3:
        return H.copy()
    return _basis(len(H), greville(len(H))) @ H


def handle_places(handles, kind: str = THROUGH, arms=None):
    """The share along the curve (its arc length) at which each handle's place lies (`logic.drawn_handle_places`)."""
    np = _np()
    kind = clean_kind(kind)
    if kind == THROUGH:
        return logic.drawn_handle_places(handles)
    H = logic._arr(handles)
    K = len(H)
    C = points(H, kind, arms)
    S = logic.arc_lengths(C)
    if kind == BEZIER or K < 3:
        idx = np.arange(K) * config.CURVE_SAMPLES
        return S[idx] / max(S[-1], 1e-12)
    U, _p = _knots(K)
    g = greville(K) / U[-1] * (len(C) - 1)       # samples are even in the parameter
    return np.interp(g, np.arange(len(C)), S) / max(S[-1], 1e-12)


def gap_cm(a, b, unit_cm: float) -> float:
    return logic.curve_gap(a, b) * float(unit_cm)


def convert(handles, kind_from: str, kind_to: str, arms=None, unit_cm: float = 100.0):
    """The handles (and arms, [] unless bezier) of the same curve in another kind, and how far the new curve lies
    from the old one at most (cm). Handle count kept."""
    np = _np()
    kind_from, kind_to = clean_kind(kind_from), clean_kind(kind_to)
    H = logic._arr(handles)
    old = points(H, kind_from, arms)
    if kind_from == kind_to:
        return H.copy(), (clean_arms(arms, len(H)) if kind_to == BEZIER else []), 0.0
    if kind_to == BEZIER:
        if kind_from == THROUGH:
            A = through_arms(H)
            Q = H.copy()
        else:
            Q = on_curve(H, kind_from, arms)
            Q[0], Q[-1] = old[0], old[-1]
            A = _fit_arms(old, Q, handle_places(H, kind_from, arms))
        new = (Q, A.reshape(len(Q), 6).tolist())
    elif kind_to == SMOOTH:
        Q = on_curve(H, kind_from, arms)
        tries = [smooth_through(Q)]
        if kind_from != SMOOTH:     # the old curve sampled per handle segment: fit it whole, ends kept
            tries.append(_fit_smooth(old, len(H)))
        best = min(tries, key=lambda S: logic.curve_gap(points(S, SMOOTH), old))
        new = (best, [])
    else:
        new = (on_curve(H, kind_from, arms), [])
    gap = gap_cm(points(new[0], kind_to, new[1]), old, unit_cm)
    return new[0], new[1], gap


def _fit_smooth(C, K: int):
    """K smooth control points fitting the dense curve C, sampled evenly per segment between K places (handle k at
    sample k x per segment), each place at its Greville parameter; root and tip kept (least squares)."""
    np = _np()
    C = logic._arr(C)
    if K < 4:
        return smooth_through(C[np.linspace(0, len(C) - 1, K).round().astype(int)])
    g = greville(K)
    idx = np.linspace(0.0, K - 1, len(C))
    t = np.interp(idx, np.arange(K), g)
    N = _basis(K, t)
    P = np.zeros((K, 3))
    P[0], P[-1] = C[0], C[-1]
    rhs = C - np.outer(N[:, 0], P[0]) - np.outer(N[:, -1], P[-1])
    P[1:-1] = np.linalg.lstsq(N[:, 1:-1], rhs, rcond=None)[0]
    return P


def _fit_arms(C, Q, places):
    """Bezier arms for anchors Q on the dense curve C (at shares `places` of its length): each arm along C's direction
    at its anchor, a third of the way to the next anchor (by length along C)."""
    np = _np()
    S = logic.arc_lengths(C)
    L = S[-1]
    K = len(Q)
    A = np.zeros((K, 2, 3))
    for k in range(K):
        s = places[k] * L
        h = max(L * 1e-4, 1e-9)
        d = logic.at_lengths(C, [min(s + h, L)])[0] - logic.at_lengths(C, [max(s - h, 0.0)])[0]
        d = d / max(np.linalg.norm(d), 1e-12)
        if k > 0:
            A[k, 0] = -d * (places[k] - places[k - 1]) * L / 3.0
        if k < K - 1:
            A[k, 1] = d * (places[k + 1] - places[k]) * L / 3.0
    return A


def resample(handles, K: int, kind: str = THROUGH, arms=None, unit_cm: float = 100.0):
    """K handles for the same curve (a handle count change): points on the old curve at K equal lengths, root and tip
    kept, as the kind needs them. Returns (handles, arms, gap cm)."""
    np = _np()
    kind = clean_kind(kind)
    K = min(config.HANDLES_MAX, max(config.HANDLES_MIN, int(K)))
    H = logic._arr(handles)
    old = points(H, kind, arms)
    Q = logic.at_lengths(old, np.linspace(0.0, logic.arc_lengths(old)[-1], K))
    Q[0] = H[0]
    if kind == SMOOTH:
        new, A = smooth_through(Q), []
    elif kind == BEZIER:
        new = Q
        A = _fit_arms(old, Q, np.linspace(0.0, 1.0, K)).reshape(K, 6).tolist()
    else:
        new, A = Q, []
    return new, A, gap_cm(points(new, kind, A), old, unit_cm)


def transform_arms(arms, fn):
    """Arms turned / scaled by `fn` (a linear map of (n, 3) vectors, no translation): rotate / scale about the root."""
    np = _np()
    if not arms:
        return []
    A = np.asarray(arms, dtype=float).reshape(-1, 3)
    return np.asarray(fn(A), dtype=float).reshape(-1, 6).tolist()


def mirror_arms(arms):
    """Arms mirrored in x (a Mirror X twin)."""
    if not arms:
        return []
    return [[-a[0], a[1], a[2], -a[3], a[4], a[5]] for a in arms]


def split_bezier(handles, arms, share: float):
    """A handle inserted at `share` (of the length) of a Bezier lock, the curve kept exactly (de Casteljau). Returns
    (handles, arms, index of the new handle)."""
    np = _np()
    H = logic._arr(handles)
    K = len(H)
    A = _arms(H, arms)
    places = handle_places(H, BEZIER, A.reshape(K, 6))
    s = float(share)
    j = int(np.clip(np.searchsorted(places, s), 1, K - 1))
    # the segment's own parameter at that length
    f_grid = np.linspace(0.0, 1.0, 401)
    p0, p1, p2, p3 = H[j - 1], H[j - 1] + A[j - 1, 1], H[j] + A[j, 0], H[j]
    g = f_grid[:, None]
    seg = ((1 - g) ** 3) * p0 + 3 * ((1 - g) ** 2) * g * p1 + 3 * (1 - g) * g * g * p2 + (g ** 3) * p3
    C = bezier_points(H, A.reshape(K, 6))
    L = logic.arc_lengths(C)[-1]
    want = (s - places[j - 1]) * L
    Ls = logic.arc_lengths(seg)
    f = float(np.interp(want, Ls, f_grid))
    a = p0 + (p1 - p0) * f
    b = p1 + (p2 - p1) * f
    c = p2 + (p3 - p2) * f
    d = a + (b - a) * f
    e = b + (c - b) * f
    m = d + (e - d) * f
    A[j - 1, 1] = a - p0
    A[j, 0] = c - p3
    newH = np.insert(H, j, m, axis=0)
    newA = np.insert(A, j, np.stack([d - m, e - m]), axis=0)
    return newH, newA.reshape(K + 1, 6).tolist(), j


__all__ = ["THROUGH", "SMOOTH", "BEZIER", "KINDS", "LABELS", "HELP", "clean_kind", "clean_arms", "through_arms",
           "greville", "smooth_points", "smooth_through", "bezier_points", "points", "spine", "on_curve",
           "handle_places", "convert", "resample", "transform_arms", "mirror_arms", "split_bezier"]
