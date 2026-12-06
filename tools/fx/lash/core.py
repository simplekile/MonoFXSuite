"""MONO Lash core (numpy only, no hou): eyelashes grown along lid lines. Spec: docs/plans/lash_v0_1.md.

An eye is two lid lines (upper, lower), each a 3D polyline from the inner corner to the outer corner. The lid frame
at u (0 inner .. 1 outer, by arc length): t the lid's tangent, f the eye's forward (the normal of the eye
opening's plane, made normal to t), a away from the opening (up on the upper lid, down on the lower).

Per lid, ramps read u' 0..1 from the lid's first lash (Start) to its last (End):
  length     x the eye's width (corner to corner), x the node's Length
  elevation  degrees from f toward a of the strand's root direction (upper lashes leave pointing a little down)
  curl       degrees the strand turns toward a from root to tip, evenly (one bend, never a kink)
  fan        degrees the strand is turned toward the outer corner
  density    roots per lid length, relative to the lid's average
  width      x Width (cm): finer lashes toward the corners (each strand's `thick`)
Clumps (v0.2, measured on the AOV strand meshes): `clumped` of the lid's lashes are in clumps, the rest stay single.
Clump sizes are drawn around `clump_size` (lashes, at least 2) with `clump_size_var` (0 all the same, 1 many small
and a few big: an exponential tail, as ALS's 2-3 lash clumps with a 9-11 one between them), and clumps and single
lashes are shuffled along the lid, so big and small alternate. Each clump's lashes are pulled toward its middle
lash by `clump_amount` (x 1 +- `clump_amount_var` per clump), nothing at the root, fully at the tip (XGen's
clumpScale closing toward the tips). `stray` of the single lashes are turned by up to `stray_angle` degrees about
their root, a random way (XGen's noise strays; a lash in a clump is gathered by it). Order: groups, strays, Keep off
Skin per lash, the pull, then Keep off Skin again for a pulled lash that crosses."""
import math

import numpy as np

ROOT_BAND = .012      # roots spread this far onto the lid skin, x eye width (the lash rows of a real lid margin)
CLUMP_POWER = 1.5     # pull along the strand: curveu ** CLUMP_POWER
KEEP_OFF_STEP, KEEP_OFF_MAX = 4.0, 60.0   # degrees a strand that crosses the skin turns toward the eye, per step / at most


def ramp(keys, u):
    k = np.asarray(keys, float)
    return np.interp(u, k[:, 0], k[:, 1])


class Lid:
    """A lid line resampled by arc length; pos / tan at u 0 (inner corner) .. 1 (outer corner). `before` / `after`:
    the line on past the corners (points running into pts[0], points running on from pts[-1]), so u below 0 or
    above 1 lies on them (Start / End past the corners); P, u, T and length stay the lid's own."""

    def __init__(self, pts, n=200, before=None, after=None):
        P = _dedupe(np.asarray(pts, float))
        s = _arc(P)
        self.length = float(s[-1])
        self.u = np.linspace(0, 1, n)
        self.P = np.stack([np.interp(self.u * s[-1], s, P[:, k]) for k in range(3)], 1)
        T = np.gradient(self.P, axis=0)
        self.T = T / np.linalg.norm(T, axis=1, keepdims=True)
        B = np.zeros((0, 3)) if before is None or not len(before) else np.asarray(before, float)
        A = np.zeros((0, 3)) if after is None or not len(after) else np.asarray(after, float)
        if not len(B) and not len(A):
            self.ue, self.Pe, self.Te = self.u, self.P, self.T
            return
        X = _dedupe(np.vstack([B, P, A]))
        sx = _arc(X)
        s0 = float(_arc(_dedupe(np.vstack([B, P[:1]])))[-1]) if len(B) else 0.0
        ue = (sx - s0) / self.length
        step = 1.0 / (n - 1)
        gb = -np.arange(int(np.floor(-ue[0] / step)), 0, -1) * step      # the lid's own samples kept exactly, so
        ga = 1 + np.arange(1, int(np.floor((ue[-1] - 1) / step)) + 1) * step   # 0..1 reads as without the run-on
        self.ue = np.r_[gb, self.u, ga]
        at = lambda g: np.stack([np.interp(g, ue, X[:, k]) for k in range(3)], 1).reshape(-1, 3)
        self.Pe = np.vstack([at(gb), self.P, at(ga)])
        T = np.gradient(self.Pe, axis=0)
        T[len(gb):len(gb) + n] = self.T
        self.Te = T / np.linalg.norm(T, axis=1, keepdims=True)

    def pos(self, u):
        u = np.atleast_1d(u)
        return np.stack([np.interp(u, self.ue, self.Pe[:, k]) for k in range(3)], 1)

    def tan(self, u):
        u = np.atleast_1d(u)
        T = np.stack([np.interp(u, self.ue, self.Te[:, k]) for k in range(3)], 1)
        return T / np.linalg.norm(T, axis=1, keepdims=True)


def _dedupe(P):
    return P[np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 1e-12]]


def _arc(P):
    return np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]


CORNER_MEET = .05    # lids whose ends lie closer than this (x the upper lid's corner-to-corner width) share a corner
LID_REACH = .5       # how far Start / End may go past a corner, x the lid's own length


def _run_on(P, L):
    """P (a polyline) cut to its first L of arc length."""
    s = _arc(P)
    k = int(np.searchsorted(s, L))
    if k >= len(P):
        return P
    t = (L - s[k - 1]) / max(s[k] - s[k - 1], 1e-12)
    return np.vstack([P[:k], P[k - 1] + t * (P[k] - P[k - 1])])


def lid_pair(upper, lower, n=200, reach=LID_REACH):
    """Lid objects for an eye's two lines (both inner -> outer corner). Past a corner each lid runs on along the other
    lid's line when the two meet there (a closed loop, or chains sharing the corner), else straight along its end:
    Start below 0 / End above 1 then still lie on the eye's edge, for eyes whose corner is not where the tool puts it
    (ShaJia's upper lashes run on past its outer corner, down the eye's outer edge)."""
    U, D = np.asarray(upper, float), np.asarray(lower, float)
    meet = CORNER_MEET * max(np.linalg.norm(U[-1] - U[0]), 1e-9)

    def ext(P, Q):
        L = _arc(P)[-1] * reach
        if np.linalg.norm(P[0] - Q[0]) < meet:
            before = _run_on(Q[1:], L)[::-1]                    # along Q from the inner corner, run into P[0]
        else:
            t = (P[0] - P[1]) / max(np.linalg.norm(P[0] - P[1]), 1e-12)
            before = (P[0] + np.outer(np.linspace(L, 0, 9)[:-1], t))
        if np.linalg.norm(P[-1] - Q[-1]) < meet:
            after = _run_on(Q[::-1][1:], L)                      # along Q back from the outer corner
        else:
            t = (P[-1] - P[-2]) / max(np.linalg.norm(P[-1] - P[-2]), 1e-12)
            after = (P[-1] + np.outer(np.linspace(0, L, 9)[1:], t))
        return Lid(P, n, before, after)
    return ext(U, D), ext(D, U)


def eye_axes(upper, lower, out_hint):
    """Forward axis of an eye (normal of the opening's best plane, on the side of out_hint: e.g. the skin normal
    averaged along the lids) and the opening's centre."""
    X = np.vstack([upper.P, lower.P])
    c = X.mean(0)
    f = np.linalg.svd(X - c)[2][2]
    if f @ np.asarray(out_hint, float) < 0:
        f = -f
    return f, c


def frame(lid, u, f0, centre):
    """(t, f, a) at u: a points away from the eye opening. t x f keeps to one side of the lid all along it, so its
    sign is read once, at the lid's middle: tested per root, a flipped near the corners, where a root lies beside
    the opening's centre rather than above or below it (Su's lower lid, u 0.1-0.2: lashes curled up into the eye)."""
    def axes(u):
        t = lid.tan(u)
        f = f0 - t * (t @ f0)[:, None]
        f /= np.linalg.norm(f, axis=1, keepdims=True)
        return t, f, np.cross(t, f)
    t, f, a = axes(np.atleast_1d(np.asarray(u, float)))
    m = np.array([.5])
    if axes(m)[2][0] @ (lid.pos(m)[0] - centre) < 0:
        a = -a
    return t, f, a


def place_roots(n, start, end, density, rng):
    """u of n roots between start and end, spread by the density ramp (keys over 0..1 = start..end): stratified."""
    if n <= 0 or end <= start:
        return np.zeros(0)
    x = np.linspace(0, 1, 401)
    d = np.maximum(ramp(density, x), 1e-3) if density else np.ones_like(x)
    cdf = np.r_[0, np.cumsum((d[1:] + d[:-1]) / 2)]
    cdf /= cdf[-1]
    q = (np.arange(n) + rng.uniform(.15, .85, n)) / n
    return start + (end - start) * np.interp(q, cdf, x)


def strand(p0, d, b, length, curl, npts):
    """Points of a strand from p0, leaving along d and turning `curl` degrees toward b evenly (an arc)."""
    s = np.linspace(0, 1, npts)
    c = math.radians(curl)
    if abs(c) < 1e-6:
        return p0 + np.outer(s * length, d)
    # arc of radius R = length / c in the (d, b) plane
    R = length / c
    th = c * s
    return p0 + np.outer(R * np.sin(th), d) + np.outer(R * (1 - np.cos(th)), b)


def rotate(pts, origin, axis, deg):
    """Points turned `deg` degrees about the line through origin along axis (right hand)."""
    k = axis / np.linalg.norm(axis)
    th = math.radians(deg)
    v = pts - origin
    return origin + v * math.cos(th) + np.cross(k, v) * math.sin(th) + np.outer(v @ k, k) * (1 - math.cos(th))


def keep_off(pts, t, f, a, crosses):
    """A strand that crosses the skin (crosses(pts) -> bool) turns about the lid's tangent at its root, away from the
    lid skin toward the eye, in KEEP_OFF_STEP steps up to KEEP_OFF_MAX. Returns (pts, degrees turned, still crossing)."""
    axis = np.cross(a, f)                                   # turns a toward f
    deg = 0.0
    while crosses(pts) and deg < KEEP_OFF_MAX:
        pts = rotate(pts, pts[0], axis, KEEP_OFF_STEP)
        deg += KEEP_OFF_STEP
    return pts, deg, deg >= KEEP_OFF_MAX and crosses(pts)


SCALED = ('length', 'curl')         # value x ramp (`<k>_base`, default 1)
RANGED = ('elevation', 'fan')       # Min + ramp x (Max - Min) (`<k>_min` / `<k>_max`, default 0 / 1): they cross 0


def value(P, k, v):
    """A lid parameter at u' v: Length / Curl = Value x ramp, Elevation / Fan = Min + ramp x (Max - Min). Without
    those keys the ramp alone (Value 1, Min 0, Max 1), as before they existed."""
    r = float(ramp(P[k], v))
    if k in SCALED:
        return r * float(P.get(f'{k}_base', 1.0))
    lo, hi = float(P.get(f'{k}_min', 0.0)), float(P.get(f'{k}_max', 1.0))
    return lo + r * (hi - lo)


def generate_lid(lid, f0, centre, P, width, rng, npts=12, length_mult=1.0, jitter=0.0, crosses=None):
    """Strands of one lid: list of dict(u, pts (npts, 3), clump, turned). P: the lid's parms (count, start, end, ramps
    length / elevation / curl / fan / density / width, clumped, clump_size, clump_size_var, clump_amount,
    clump_amount_var, stray, stray_angle). crosses(pts) -> bool (optional): the strand
    passes through the skin; such a strand is turned off it (keep_off)."""
    us = place_roots(int(P.get('count', 0)), P.get('start', 0.0), P.get('end', 1.0), P.get('density'), rng)
    if not len(us):
        return []
    t, f, a = frame(lid, us, f0, centre)
    span = max(P.get('end', 1.0) - P.get('start', 0.0), 1e-6)
    v = (us - P.get('start', 0.0)) / span                       # u' along the lashed part of the lid
    roots = lid.pos(us) + a * (rng.random(len(us)) * ROOT_BAND * width)[:, None]
    out = []
    for i in range(len(us)):
        e = math.radians(value(P, 'elevation', v[i]) + rng.normal(0, jitter))
        fa = math.radians(value(P, 'fan', v[i]) + rng.normal(0, jitter * .7))
        curl = value(P, 'curl', v[i]) * (1 + rng.normal(0, .1 if jitter > 0 else 0))
        L = value(P, 'length', v[i]) * width * length_mult * (1 + rng.normal(0, .08 if jitter > 0 else 0))
        d0 = math.cos(e) * f[i] + math.sin(e) * a[i]
        d = math.cos(fa) * d0 + math.sin(fa) * t[i]
        d /= np.linalg.norm(d)
        b = a[i] - d * (d @ a[i])                               # curl toward a, in the plane holding d
        nb = np.linalg.norm(b)
        b = b / nb if nb > 1e-6 else np.cross(t[i], d) / max(np.linalg.norm(np.cross(t[i], d)), 1e-9)
        thick = float(ramp(P['width'], v[i])) if P.get('width') else 1.0   # x Width (cm), along the lid
        out.append(dict(u=float(us[i]), pts=strand(roots[i], d, b, max(L, 1e-6), curl, npts), frame=(t[i], f[i], a[i]),
                        thick=thick))
    groups = clump_groups(out, rng, P)
    strays([s for s in out if s['single']], rng, float(P.get('stray', 0.0)), float(P.get('stray_angle', 0.0)))
    for s in out:                    # off the skin before the pull, so a clump gathers to lashes already off it
        s['turned'], s['crossing'] = 0.0, False
        if crosses is not None:
            s['pts'], s['turned'], s['crossing'] = keep_off(s['pts'], *s['frame'], crosses)
    pull(out, groups)
    for s in out:                    # a pulled lash that now crosses turns off the skin again
        fr = s.pop('frame')
        if crosses is not None and not s['single'] and crosses(s['pts']):
            s['pts'], deg, s['crossing'] = keep_off(s['pts'], *fr, crosses)
            s['turned'] += deg
    return out


def clump_sizes(n, rng, clumped, size, var):
    """Group sizes along a lid of n lashes, in order: clumps (>= 2 lashes) and single lashes (1) shuffled together.
    About n * clumped lashes are in clumps; a clump's size is 2 + a gamma draw of mean size - 2 and shape 1 / var^2
    (var 0: every clump `size`; var 1: exponential, many small and a few big), at most 4 x size."""
    if n <= 0:
        return []
    clumped = min(max(clumped, 0.0), 1.0)
    size = max(size, 2.0)
    want = int(round(n * clumped))
    groups = []
    while want >= 2:
        if var <= 1e-3:
            k = int(round(size))
        else:
            sh = 1.0 / min(var, 2.0) ** 2
            k = 2 + int(round(rng.gamma(sh, (size - 2.0) / sh))) if size > 2 else 2
        k = int(min(max(k, 2), max(2, round(4 * size)), want))
        groups.append(k)
        want -= k
    groups += [1] * (n - sum(groups))
    rng.shuffle(groups)
    return groups


def clump_groups(strands, rng, P):
    """Group the lid's strands (see the module's doc) from P's `clumped`, `clump_size`, `clump_size_var`,
    `clump_amount`, `clump_amount_var`. Every strand gets `clump` (its group's number along the lid; a single lash is
    a group of its own) and `single`. Returns [(strand indices, amount)] of the clumps, for pull(). Drawn after the
    strands, so clumping never moves a root or changes another strand."""
    n = len(strands)
    if not n:
        return []
    order = np.argsort([s['u'] for s in strands])
    amount = float(P.get('clump_amount', 0.0))
    if amount <= 0 or float(P.get('clumped', 0.0)) <= 0:
        sizes = [1] * n
    else:
        sizes = clump_sizes(n, rng, float(P.get('clumped', 0.0)), float(P.get('clump_size', 2.0)),
                            float(P.get('clump_size_var', 0.0)))
    var = float(P.get('clump_amount_var', 0.0))
    at, out = 0, []
    for g, k in enumerate(sizes):
        idx = order[at:at + k]
        at += k
        for i in idx:
            strands[i]['clump'] = int(g)
            strands[i]['single'] = k == 1
        if k > 1:
            out.append((idx, min(max(amount * (1 + rng.uniform(-var, var)), 0.0), 1.0)))
    return out


def pull(strands, groups):
    """Each clump's strands toward its middle strand: nothing at the root, `amount` at the tip."""
    for idx, a_g in groups:
        mid = strands[idx[len(idx) // 2]]['pts'].copy()
        for i in idx:
            S = strands[i]['pts']
            w = (np.linspace(0, 1, len(S)) ** CLUMP_POWER * a_g)[:, None]
            strands[i]['pts'] = S + (mid - S) * w


def clump(strands, rng, P):
    """clump_groups() then pull(), without strays or the skin (tests, tools)."""
    pull(strands, clump_groups(strands, rng, P))


def strays(strands, rng, frac, angle):
    """`frac` of the strands turn about their root by angle x U(0.5, 1) degrees, about a random axis normal to the
    strand's root direction (XGen's noise strays: a few lashes off the others' line)."""
    if frac <= 0 or angle <= 0:
        return
    for s in strands:
        if rng.random() >= frac:
            continue
        S = s['pts']
        d = S[1] - S[0]
        d /= max(np.linalg.norm(d), 1e-12)
        r = rng.normal(size=3)
        ax = r - d * (r @ d)
        if np.linalg.norm(ax) < 1e-9:
            continue
        s['pts'] = rotate(S, S[0], ax, angle * rng.uniform(.5, 1.0))
        s['stray'] = True


def split_loop(pts, lateral):
    """A closed lid loop (the eye opening as one ring) -> (upper, lower), each inner -> outer corner. `lateral`:
    the direction toward the outer corner; corners are the loop's extremes along it. The upper half is the one
    farther along `up` = the loop's mean side (decided by the caller): returned as (a, b), b the other half."""
    P = np.asarray(pts, float)
    x = P @ np.asarray(lateral, float)
    i_in, i_out = int(np.argmin(x)), int(np.argmax(x))
    n = len(P)
    h1 = [P[(i_in + k) % n] for k in range(((i_out - i_in) % n) + 1)]
    h2 = [P[(i_in - k) % n] for k in range(((i_in - i_out) % n) + 1)]
    return np.array(h1), np.array(h2)


def eyes_from_lines(lines, up=(0.0, 1.0, 0.0)):
    """Lid lines grouped into eyes. `lines`: list of (points, closed). Each eye: dict(side, upper, lower) with
    both lids inner -> outer corner. The side is the sign of x (a face looks down +z, its left eye at +x); the
    inner corner is the end nearer x = 0. Two open lines meeting at the corners or one closed loop make an eye."""
    up = np.asarray(up, float)
    items = []
    for pts, closed in lines:
        P = np.asarray(pts, float)
        if len(P) < 2:
            continue
        items.append((P, bool(closed)))
    # group by side, then by proximity (two lines of one eye share corners)
    eyes = []
    for sgn, side in ((1, 'L'), (-1, 'R')):
        mine = [it for it in items if np.sign(it[0][:, 0].mean()) == sgn or (sgn == 1 and it[0][:, 0].mean() == 0)]
        lateral = np.array([sgn, 0.0, 0.0])
        while mine:
            P, closed = mine.pop(0)
            if closed or len(mine) == 0:
                a, b = split_loop(P, lateral)
            else:
                j = int(np.argmin([min(np.linalg.norm(Q[[0, -1]][:, None] - P[[0, -1]][None], axis=2).ravel())
                                   for Q, _ in mine]))
                Q, _ = mine.pop(j)
                a, b = P, Q
            a, b = [x if (x[-1] - x[0]) @ lateral >= 0 else x[::-1] for x in (a, b)]
            upper, lower = (a, b) if a.mean(0) @ up >= b.mean(0) @ up else (b, a)
            eyes.append(dict(side=side, upper=upper, lower=lower))
    return eyes


def chains(edges):
    """Edge list (pairs of point numbers) -> list of (ordered point numbers, closed)."""
    nbr = {}
    for a, b in edges:
        nbr.setdefault(a, set()).add(b)
        nbr.setdefault(b, set()).add(a)
    seen, out = set(), []
    starts = [v for v, s in nbr.items() if len(s) == 1] + list(nbr)
    for v0 in starts:
        if v0 in seen:
            continue
        path, prev, cur = [v0], None, v0
        seen.add(v0)
        while True:
            nxt = [w for w in nbr[cur] if w != prev and w not in seen]
            if not nxt:
                closed = len(path) > 2 and v0 in nbr[cur] and prev is not None
                break
            prev, cur = cur, nxt[0]
            path.append(cur)
            seen.add(cur)
        out.append((path, closed))
    return out
