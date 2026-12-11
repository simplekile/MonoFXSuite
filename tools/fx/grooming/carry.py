"""Light preview while a lock is dragged (t160, 077's speed round item 1): no cook, no regions, no panel refresh. A
few dozen of the lock's cooked strands and its made outline are bound to its spine once, at the start of the drag:
each point keeps its share along the spine (by arc length) and its offset in the spine's frame there (tangent, width
axis, thickness axis). Each tick places them on the new spine, the frame turned with the tangent by the shortest
turn (the network's rule for an edited spine, `spine_edit`), the offset across scaled by a Width / Depth factor.
It is a picture of the lock, not its hair: the release grows the real hair once. Pure numpy, no Houdini."""
from __future__ import annotations

PREVIEW_STRANDS = 48          # strands a lock shows while dragged (a few dozen: the shape, not the density)
PREVIEW_POINTS_MAX = 20000    # points the outline keeps at most (evenly by index; a cap has ~5,000)


def _np():
    import numpy as np
    return np


def _unit(v):
    np = _np()
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n > 1e-12, n, 1.0)


def tangents(P):
    """Unit tangents of a polyline (central differences, one-sided at the ends)."""
    np = _np()
    P = np.asarray(P, dtype=np.float64)
    if len(P) < 2:
        return np.tile([1.0, 0.0, 0.0], (len(P), 1))
    T = np.empty_like(P)
    T[1:-1] = P[2:] - P[:-2]
    T[0] = P[1] - P[0]
    T[-1] = P[-1] - P[-2]
    return _unit(T)


def shares(P):
    """Arc-length share 0..1 of each point of a polyline."""
    np = _np()
    P = np.asarray(P, dtype=np.float64)
    if len(P) < 2:
        return np.zeros(len(P))
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return s / s[-1] if s[-1] > 0 else np.linspace(0.0, 1.0, len(P))


def frames(P, axis=None):
    """(T, W, B) per spine point: tangent, width axis (`axis` made square to T, else parallel transported), B = T x W."""
    np = _np()
    T = tangents(P)
    n = len(T)
    W = np.empty_like(T)
    if axis is not None and len(axis) == n:
        A = np.asarray(axis, dtype=np.float64)
        W = A - T * np.sum(A * T, axis=1, keepdims=True)
        bad = np.linalg.norm(W, axis=1) < 1e-9
        W = _unit(W)
        if bad.any():
            W[bad] = _unit(np.cross(T[bad], [0.0, 0.0, 1.0]))
    else:
        ref = np.array([0.0, 0.0, 1.0]) if abs(T[0][2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        w = _unit(ref - T[0] * T[0].dot(ref))
        for i in range(n):
            if i:
                w = _turn(T[i - 1], T[i], w)
            W[i] = w
    B = np.cross(T, W)
    return T, W, B


def _turn(a, b, v):
    """v turned by the shortest turn taking unit a onto unit b (Rodrigues)."""
    np = _np()
    c = float(np.dot(a, b))
    k = np.cross(a, b)
    s = float(np.linalg.norm(k))
    if s < 1e-12:
        return v if c > 0 else -v
    k = k / s
    return v * c + np.cross(k, v) * s + k * np.dot(k, v) * (1.0 - c)


def turn_rows(A, B, V):
    """Row-wise `_turn`: each V[i] turned by the shortest turn taking A[i] onto B[i] (all unit)."""
    np = _np()
    c = np.sum(A * B, axis=1, keepdims=True)
    K = np.cross(A, B)
    s = np.linalg.norm(K, axis=1, keepdims=True)
    Kn = K / np.where(s > 1e-12, s, 1.0)
    out = V * c + np.cross(Kn, V) * s + Kn * np.sum(Kn * V, axis=1, keepdims=True) * (1.0 - c)
    flip = (s[:, 0] <= 1e-12) & (c[:, 0] < 0)
    out[flip] = -V[flip]
    return out


class Bound:
    """Points bound to a spine: share `u`, offset (along T, along W, along B) in the frame at that share."""

    def __init__(self, u, off, lines):
        self.u, self.off, self.lines = u, off, lines

    def __len__(self):
        return len(self.u)


def _at(u, su, X):
    """X (n, 3) per spine point, linearly at shares `u` (spine shares `su`)."""
    np = _np()
    return np.stack([np.interp(u, su, X[:, j]) for j in range(3)], axis=1)


def bind(points, spine_P, spine_axis=None, lines=None) -> Bound:
    """Bind `points` (n, 3) to the spine: each to its nearest place along it (segment projection), its offset in the
    frame there. `lines`: the point count of each polyline the points make (kept for drawing)."""
    np = _np()
    X = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    S = np.asarray(spine_P, dtype=np.float64)
    su = shares(S)
    T, W, B = frames(S, spine_axis)
    if len(S) < 2 or not len(X):
        return Bound(np.zeros(len(X)), np.zeros((len(X), 3)), lines)
    A, D = S[:-1], np.diff(S, axis=0)
    dd = np.maximum(np.sum(D * D, axis=1), 1e-24)
    best_u = np.zeros(len(X))
    best_d = np.full(len(X), np.inf)
    step = max(1, 400000 // max(len(A), 1))
    for a in range(0, len(X), step):          # (points x segments) in chunks: memory stays small
        x = X[a:a + step]
        t = np.clip(np.einsum("nsk,sk->ns", x[:, None, :] - A[None], D) / dd[None], 0.0, 1.0)
        q = A[None] + t[..., None] * D[None]
        d = np.sum((x[:, None, :] - q) ** 2, axis=2)
        j = np.argmin(d, axis=1)
        r = np.arange(len(x))
        best_d[a:a + step] = d[r, j]
        best_u[a:a + step] = su[j] + t[r, j] * (su[j + 1] - su[j])
    P0 = _at(best_u, su, S)
    T0, W0, B0 = (_unit(_at(best_u, su, F)) for F in (T, W, B))
    v = X - P0
    off = np.stack([np.sum(v * T0, axis=1), np.sum(v * W0, axis=1), np.sum(v * B0, axis=1)], axis=1)
    return Bound(best_u, off, lines)


def place(b: Bound, spine_P, ref_P, ref_axis=None, width: float = 1.0, depth: float = 1.0):
    """The bound points on a new spine `spine_P`: the frame of the spine they were bound to (`ref_P`, `ref_axis`)
    turned at each share by the shortest turn of its tangent onto the new tangent; across scaled by `width` (W) and
    `depth` (B). Returns (n, 3)."""
    np = _np()
    S = np.asarray(spine_P, dtype=np.float64)
    R = np.asarray(ref_P, dtype=np.float64)
    if not len(b):
        return np.zeros((0, 3))
    su, ru = shares(S), shares(R)
    T0, W0, B0 = frames(R, ref_axis)
    T1 = tangents(S)
    t0, w0, b0 = (_unit(_at(b.u, ru, F)) for F in (T0, W0, B0))
    t1 = _unit(_at(b.u, su, T1))
    w1, b1 = turn_rows(t0, t1, w0), turn_rows(t0, t1, b0)
    P1 = _at(b.u, su, S)
    return P1 + t1 * b.off[:, :1] + w1 * (b.off[:, 1:2] * width) + b1 * (b.off[:, 2:3] * depth)


FIT_ACROSS = 1.0      # bound strands fit the lock when FIT_SHARE of their points lie within this x the outline's half-size
FIT_SHARE = 75        # per cent (roots spread on the skin and frizz put a lock's own tail past its outline)
FIT_FLOOR = 0.05      # the outline's half-size is never taken under this share of its larger one (a flat card)


def fits(hair: Bound, outline: Bound) -> bool:
    """t172: whether strands bound to a spine are this spine's hair. The per-lock cache keeps a lock's strands from its
    last hair cook; edited in Mesh or Guides display no hair cooks, so its latest strands can be an older shape's.
    Bound to the new spine by their nearest place they come out kinked and off the lock (hair_bang_01 edited 8 cm in
    Mesh display: carried strands 3.3 cm out of a 1.2 x 0.43 cm outline). They fit when FIT_SHARE % of their points lie
    within FIT_ACROSS x the outline's half-size across (width W, thickness B: its largest bound offset on each).
    Measured on Helen (34 locks cooked as hair): a lock's own strands 0.40-0.79 at the 75th percentile (up to 2.9 at the
    95th: root spread, frizz); hair_bang_01's strands from before an edit in Mesh display 0.59 / 0.74 / 1.23 / 1.70 /
    2.77 for 0.5 / 1 / 2 / 3 / 8 cm. No outline to judge by: they fit."""
    np = _np()
    if not len(hair) or not len(outline):
        return True
    half = np.abs(outline.off[:, 1:]).max(axis=0)
    if half.max() <= 0:
        return True
    half = np.maximum(half, half.max() * FIT_FLOOR)
    r = np.sqrt(np.sum((hair.off[:, 1:] / half) ** 2, axis=1))
    return bool(np.percentile(r, FIT_SHARE) <= FIT_ACROSS)


STRAND_MODES = ("hair_preview", "hair")   # the displays whose drag preview draws the lock's strands


def lock_mode(lock_display, group_display, node_mode: str) -> str:
    """The Display a lock is drawn in: its own, else its group's, else the node's (the network's rule)."""
    return lock_display or group_display or node_mode


def shows_strands(mode: str) -> bool:
    """t175 (the user, moving a lock in Mesh display: "the guide preview still shows, and it does not match the mesh
    preview"): a drag preview draws what the lock's display shows. Mesh and Guide display grow no hair, so the cache's
    strands are from the lock's last hair cook, an older shape: they passed `fits` (it judges against the outline's
    widest half-size, so strands a width off a thin tip still fit) and floated beside the carried mesh. Only Hair and
    Hair preview draw strands; the others draw the spine and the made outline."""
    return mode in STRAND_MODES


def pick_strands(counts, n: int = PREVIEW_STRANDS):
    """Indices of `n` curves spread evenly over `counts` curves (all when fewer)."""
    np = _np()
    m = len(counts)
    if m <= n:
        return np.arange(m)
    return np.unique(np.linspace(0, m - 1, n).round().astype(int))
