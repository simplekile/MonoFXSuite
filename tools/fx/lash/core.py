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
Clumps: the lid's strands are grouped by u into `clumps` groups; each strand is pulled toward its group's middle
strand by `clump_amount`, nothing at the root and fully at the tip (XGen's clumpScale closing toward the tips)."""
import math

import numpy as np

ROOT_BAND = .012      # roots spread this far onto the lid skin, x eye width (the lash rows of a real lid margin)
CLUMP_POWER = 1.5     # pull along the strand: curveu ** CLUMP_POWER
KEEP_OFF_STEP, KEEP_OFF_MAX = 4.0, 60.0   # degrees a strand that crosses the skin turns toward the eye, per step / at most


def ramp(keys, u):
    k = np.asarray(keys, float)
    return np.interp(u, k[:, 0], k[:, 1])


class Lid:
    """A lid line resampled by arc length; pos / tan at u 0 (inner corner) .. 1 (outer corner)."""

    def __init__(self, pts, n=200):
        P = np.asarray(pts, float)
        keep = np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 1e-12]
        P = P[keep]
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        self.length = float(s[-1])
        self.u = np.linspace(0, 1, n)
        self.P = np.stack([np.interp(self.u * s[-1], s, P[:, k]) for k in range(3)], 1)
        T = np.gradient(self.P, axis=0)
        self.T = T / np.linalg.norm(T, axis=1, keepdims=True)

    def pos(self, u):
        u = np.atleast_1d(u)
        return np.stack([np.interp(u, self.u, self.P[:, k]) for k in range(3)], 1)

    def tan(self, u):
        u = np.atleast_1d(u)
        T = np.stack([np.interp(u, self.u, self.T[:, k]) for k in range(3)], 1)
        return T / np.linalg.norm(T, axis=1, keepdims=True)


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
    """(t, f, a) at u: a points away from the eye opening."""
    p, t = lid.pos(u), lid.tan(u)
    f = f0 - t * (t @ f0)[:, None]
    f /= np.linalg.norm(f, axis=1, keepdims=True)
    a = np.cross(t, f)
    away = p - centre
    a *= np.where((a * away).sum(1) >= 0, 1.0, -1.0)[:, None]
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


def generate_lid(lid, f0, centre, P, width, rng, npts=12, length_mult=1.0, jitter=0.0, crosses=None):
    """Strands of one lid: list of dict(u, pts (npts, 3), clump, turned). P: the lid's parms (count, start, end, ramps
    length / elevation / curl / fan / density, clumps, clump_amount). crosses(pts) -> bool (optional): the strand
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
        e = math.radians(float(ramp(P['elevation'], v[i])) + rng.normal(0, jitter))
        fa = math.radians(float(ramp(P['fan'], v[i])) + rng.normal(0, jitter * .7))
        curl = float(ramp(P['curl'], v[i])) * (1 + rng.normal(0, .1 if jitter > 0 else 0))
        L = float(ramp(P['length'], v[i])) * width * length_mult * (1 + rng.normal(0, .08 if jitter > 0 else 0))
        d0 = math.cos(e) * f[i] + math.sin(e) * a[i]
        d = math.cos(fa) * d0 + math.sin(fa) * t[i]
        d /= np.linalg.norm(d)
        b = a[i] - d * (d @ a[i])                               # curl toward a, in the plane holding d
        nb = np.linalg.norm(b)
        b = b / nb if nb > 1e-6 else np.cross(t[i], d) / max(np.linalg.norm(np.cross(t[i], d)), 1e-9)
        out.append(dict(u=float(us[i]), pts=strand(roots[i], d, b, max(L, 1e-6), curl, npts), frame=(t[i], f[i], a[i])))
    clump(out, int(P.get('clumps', 0)), float(P.get('clump_amount', 0.0)))
    for s in out:
        fr = s.pop('frame')
        s['turned'], s['crossing'] = 0.0, False
        if crosses is not None:
            s['pts'], s['turned'], s['crossing'] = keep_off(s['pts'], *fr, crosses)
    return out


def clump(strands, k, amount):
    """Group strands by u into k clumps; pull each toward its clump's middle strand, growing to the tip."""
    n = len(strands)
    if not n:
        return
    order = np.argsort([s['u'] for s in strands])
    k = min(max(k, 0), n)
    if k <= 0 or amount <= 0:
        for rank, i in enumerate(order):
            strands[i]['clump'] = int(rank)
        return
    groups = np.array_split(order, k)
    for g, idx in enumerate(groups):
        mid = strands[idx[len(idx) // 2]]['pts']
        for i in idx:
            S = strands[i]['pts']
            w = (np.linspace(0, 1, len(S)) ** CLUMP_POWER * min(amount, 1.0))[:, None]
            strands[i]['pts'] = S + (mid - S) * w
            strands[i]['clump'] = int(g)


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
