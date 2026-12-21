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


class Affines:
    """A lock's whole hair on its spine, fast enough for every strand each tick (the user, 2026-12-16: the lock's own
    hair follows the hand). A tick makes one affine map a spine point (the old frame there onto the new one); a point
    takes the maps of the two spine points round its nearest place, blended by its share between them. The points are
    kept sorted by that segment, so a tick is one small matrix product a segment. On the spine it was bound to every
    map is the identity: the hair starts exactly where it lies."""

    def __init__(self, points, spine_P, spine_axis=None, counts=None, root_fade: float = 0.0):
        """`counts`: points a strand, in order; with `root_fade` > 0 each strand's root can be held (`place(hold=)`), the
        hold fading out over that share of its points."""
        np = _np()
        X = np.asarray(points, dtype=np.float32).reshape(-1, 3)
        self.S = np.asarray(spine_P, dtype=np.float64)
        self.frame = frames(self.S, spine_axis)
        self.n = len(X)
        self.o = self.S.mean(axis=0)                 # float32 near the lock, not at the scene's origin
        x = (X - self.o.astype(np.float32))
        s = (self.S - self.o).astype(np.float32)
        seg, f = _nearest(x, s)
        self.u = seg + f                             # each point's place, in spine points
        self.order = np.argsort(seg, kind="stable")
        self.cuts = np.searchsorted(seg[self.order], np.arange(len(s)))
        xs, fs = x[self.order], f[self.order][:, None]
        one = np.concatenate([xs, np.ones((self.n, 1), np.float32)], axis=1)
        self.W = np.concatenate([one * (1.0 - fs), one * fs], axis=1).astype(np.float32)      # (n, 8)
        self.inv = np.empty(self.n, dtype=np.int64)
        self.inv[self.order] = np.arange(self.n)
        self.hold = None
        if counts is not None and root_fade > 0 and self.n:
            counts = np.asarray(counts, dtype=np.int64)
            starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
            at = np.arange(self.n) - np.repeat(starts, counts)
            u = at / np.maximum(np.repeat(counts, counts) - 1, 1)
            w = np.clip(1.0 - u / root_fade, 0.0, 1.0)
            w = w * w * (3.0 - 2.0 * w)
            idx = np.nonzero(w > 0)[0]
            self.hold = (starts, x[starts], idx, np.repeat(np.arange(len(counts)), counts)[idx],
                         w[idx].astype(np.float32)[:, None])

    def maps(self, spine_P, width=1.0, depth=1.0, tilt=None):
        """(k, 4, 3): the affine map of each spine point (row vectors, about `o`): its old frame onto the new one, the
        tangent's shortest turn, then `tilt` (radians a point) about the tangent, scaled across by `width` / `depth`."""
        np = _np()
        N = np.asarray(spine_P, dtype=np.float64)
        T0, W0, B0 = self.frame
        T1 = tangents(N)
        W1, B1 = turn_rows(T0, T1, W0), turn_rows(T0, T1, B0)
        if tilt is not None:
            c, s = np.cos(np.asarray(tilt))[:, None], np.sin(np.asarray(tilt))[:, None]
            W1, B1 = W1 * c + B1 * s, B1 * c - W1 * s
        k = len(N)
        w = np.broadcast_to(np.asarray(width, dtype=np.float64), (k,))[:, None]
        d = np.broadcast_to(np.asarray(depth, dtype=np.float64), (k,))[:, None]
        M = np.einsum("ki,kj->kij", T0, T1) + np.einsum("ki,kj->kij", W0, W1 * w) + np.einsum("ki,kj->kij", B0, B1 * d)
        t = (N - self.o) - np.einsum("ki,kij->kj", self.S - self.o, M)
        return np.concatenate([M, t[:, None, :]], axis=1).astype(np.float32)

    def place(self, spine_P, width=1.0, depth=1.0, tilt=None, hold: bool = False):
        """Every point on the new spine, (n, 3) float32 in the order given. `hold`: the strands' roots stay where they
        were (the root handle did not move: the network keeps every root then)."""
        np = _np()
        if not self.n:
            return np.zeros((0, 3), np.float32)
        M = self.maps(spine_P, width, depth, tilt)
        out = np.empty((self.n, 3), np.float32)
        for j in range(len(M) - 1):
            a, b = self.cuts[j], self.cuts[j + 1]
            if b > a:
                np.dot(self.W[a:b], np.concatenate([M[j], M[j + 1]]), out=out[a:b])
        out = out[self.inv]
        if hold and self.hold is not None:
            starts, roots, idx, strand, w = self.hold
            out[idx] += (roots - out[starts])[strand] * w
        out += self.o.astype(np.float32)
        return out


    def tip_open(self, sizes, depth: bool, counts):
        """What a measured lock's tip share of 1 more adds to each point, (n, 3): the network adds to a tip, along the
        width axis (`depth`: the thickness axis), the offset the strand has where the lock is widest before it
        (`logic.tip_gain`, VEX tip_profile), so a tip that meets in a point opens too. `sizes` the lock's width / depth
        along its spine, `counts` the points a strand."""
        from tools.fx.grooming import logic
        np = _np()
        one, at = logic.tip_gain(sizes, 1.0)
        ease = logic.tip_gain(sizes, 2.0)[0] - one
        counts = np.asarray(counts, dtype=np.int64)
        starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
        axis = self.frame[2 if depth else 1]
        k = np.minimum(self.u.astype(np.int64), len(self.S) - 2)
        f = (self.u - k)[:, None]
        A = axis[k] * (1.0 - f) + axis[k + 1] * f
        back = np.empty((self.n, 4), np.float32)
        back[self.order] = self.W[:, :4] + self.W[:, 4:]
        off = np.einsum("ij,ij->i", back[:, :3] - (self.S - self.o)[k] * (1.0 - f) - (self.S - self.o)[k + 1] * f, A)
        ref = starts + np.clip(np.add.reduceat(self.u <= at, starts) - 1, 0, counts - 1)
        e = ease[k] * (1.0 - f[:, 0]) + ease[k + 1] * f[:, 0]
        return (A * (e * np.repeat(off[ref], counts))[:, None]).astype(np.float32)


def _nearest(x, s):
    """(segment, share in it) of the nearest place on polyline `s` of each point (float32, chunked)."""
    np = _np()
    n, k = len(x), len(s)
    seg, share = np.zeros(n, dtype=np.int64), np.zeros(n, dtype=np.float32)
    if k < 2:
        return seg, share
    D = np.diff(s, axis=0)
    dd = np.maximum(np.sum(D * D, axis=1), 1e-20)
    ss = np.sum(s * s, axis=1)

    def part(a):
        q = x[a:a + NEAR_CHUNK]
        near = np.argmin(ss[None] - 2.0 * (q @ s.T), axis=1)         # the nearest spine point, then its two segments
        best = None
        for j in (np.maximum(near - 1, 0), np.minimum(near, k - 2)):
            v = q - s[j]
            t = np.clip(np.einsum("ij,ij->i", v, D[j]) / dd[j], 0.0, 1.0)
            r = v - D[j] * t[:, None]
            d = np.einsum("ij,ij->i", r, r)
            if best is None:
                best = (d, j, t)
            else:
                take = d < best[0]
                best = (d, np.where(take, j, best[1]), np.where(take, t, best[2]))
        seg[a:a + NEAR_CHUNK], share[a:a + NEAR_CHUNK] = best[1], best[2]
    side_by_side(part, range(0, n, NEAR_CHUNK))
    return seg, share


NEAR_CHUNK = 16384


def side_by_side(fn, items) -> list:
    """`fn` of each item, on threads (numpy lets go of Python's lock): binding a lock's hair is what a press waits for."""
    items = list(items)
    if len(items) < 2:
        return [fn(i) for i in items]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(8, len(items))) as pool:
        return list(pool.map(fn, items))


ROOT_HOLD = 0.2             # share of a strand over which a held root lets go (`Affines.place(hold=)`)
# points of hair a drag moves each tick; more: 1 in N strands. Up to HAIR_FEW locks 250,000, so one full Helen lock
# (247,000) keeps every strand and its density does not jump (15 ms a tick with its draw, GUI t234); more locks 150,000
HAIR_POINTS, HAIR_FEW, HAIR_POINTS_MANY = 250_000, 5, 150_000


def hair_budget(locks: int) -> int:
    return HAIR_POINTS if locks <= HAIR_FEW else HAIR_POINTS_MANY


def one_in(points: int, budget: int = HAIR_POINTS) -> int:
    """N: a drag of hair with this many points draws 1 in N strands of every dragged lock."""
    return max(1, -(-int(points) // int(budget)))


def width_gain(n: int) -> float:
    """How much wider a strand is drawn when it stands for `n`: a thinned lock does not look bald beside the full one."""
    return min(float(n) ** 0.5, 2.0)


def section_profile(u, before, after, knots=None):
    """What a width / depth drag multiplies the lock's section by at shares `u` of its spine: the handles' multipliers
    `after` over those `before`, each read between its handles as the network does (`logic.section_at`)."""
    from tools.fx.grooming import logic
    np = _np()
    return logic.section_at(after, u, knots) / np.maximum(logic.section_at(before, u, knots), 1e-6)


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
