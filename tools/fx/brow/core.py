"""MONO Brow core (numpy only, no hou): a brow generated from one centre curve. Spec: docs/plans/brow_v0_1.md.

The generator: a brow from one centre curve, two layers, ramps along the brow.

The brow plane: x along the brow from the head (0) to the tail (1 = the brow's length along x), y up the
forehead, both divided by that length. Roots fill a band around the centre curve; below it is the bottom layer,
above it the top layer. Per layer, ramps along u (head 0 -> tail 1):
  follow       0 bottom: grows straight across the curve / top: lies parallel; 1: the tip lands on the curve;
               below 0 (top layer): rises (brushed-up brows)
  follow_edge  the same for strands at the band's edge (the two are blended by distance from the curve)
  length       strand length, x brow length
  bend         total turn of the strand, degrees, always clockwise (toward the tail), once
  bendpos      optional: where along the strand it bends (0.5, even, when absent: the AOV brows all measure ~0.5)
  density      roots per area, relative to the brow's average
The band is either a height ramp split by curve_pos, or two outlines (top / bottom) given as the distance from
the curve to each at every u (Curve(..., sides=...)).
From u = tail_converge on, every strand's follow is pulled to 1, so both layers close into one tail.
The head (u < head_len) fans: its strands lean from head_bottom / head_top degrees (to the curve) to the body's."""
import math
import numpy as np

HEAD_LEN = .15      # u of the head fan: the same in all five AOV brows
CURVE_POS = .5     # the centre curve sits in the middle of the root band (no outlines)


def ramp(keys, u):
    k = np.asarray(keys, float)
    return float(np.interp(u, k[:, 0], k[:, 1]))


class Curve:
    """Centre curve in the brow plane (normalised so the roots run from x 0 to 1), extended straight past the head
    and, past its drawn end, along a circle that keeps the bend of its last stretch (a tail that droops keeps
    drooping). Roots grow from s 0 to self.L: the whole drawn curve, or root_len of it (Roots End)."""

    def __init__(self, pts2d, band, sides=None, root_len=None):
        P = np.asarray(pts2d, float)
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1); keep = np.concatenate([[True], seg > 1e-9]); P = P[keep]
        t0 = P[1] - P[0]; t0 /= np.linalg.norm(t0)
        ext0 = [P[0] - t0 * k for k in np.linspace(.4, .01, 25)]
        # the tail continues with the curvature of the last quarter of the drawn curve (a least-squares fit of
        # heading against length, so one kink does not decide it), turning at most 60 degrees, then straight
        sl = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        i0 = min(int(np.searchsorted(sl, sl[-1] * .75)), len(P) - 3)
        hd = np.unwrap(np.arctan2(*np.diff(P[i0:], axis=0).T[::-1])); sm = (sl[i0:-1] + sl[i0 + 1:]) / 2
        kappa = float(np.polyfit(sm, hd, 1)[0]) if len(hd) > 2 else 0.0
        kappa = float(np.clip(kappa, -4, 4))
        th = float(np.arctan2(*(P[-1] - P[-2])[::-1])); p = P[-1].copy(); ext1 = []; turned = 0.0
        for _ in range(60):                                # 0.6 brow lengths in steps of 0.01
            if abs(turned) < math.radians(60):
                th += kappa * .01; turned += kappa * .01
            p = p + .01 * np.array([math.cos(th), math.sin(th)]); ext1.append(p.copy())
        Q = np.vstack([ext0, P, ext1])
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
        s0 = s[len(ext0)]; s1 = s[len(ext0) + len(P) - 1]
        self.P, self.s, self.L = Q, s - s0, (s1 - s0 if root_len is None else root_len)
        T = np.gradient(Q, axis=0); T /= np.linalg.norm(T, axis=1, keepdims=True)
        self.T, self.N = T, np.column_stack([-T[:, 1], T[:, 0]])
        self.band = band                                   # callable u -> band height (normalised)
        self.sides = sides                                 # optional callable u -> (below, above): the outlines

    def to_sd(self, pts):
        """(s along the curve, d across it) of 2D points: their projection on the curve."""
        a, b = self.P[:-1], self.P[1:]; ab = b - a; l2 = (ab * ab).sum(1); out = []
        for p in np.atleast_2d(pts):
            w = np.clip(((p - a) * ab).sum(1) / l2, 0, 1); q = a + ab * w[:, None]
            i = int(np.argmin(((q - p) ** 2).sum(1)))
            out.append((self.s[i] + w[i] * (self.s[i + 1] - self.s[i]), float((p - q[i]) @ self.N[i])))
        return np.array(out)

    def u_at(self, s):
        return float(np.clip(np.interp(s, self.s, self.P[:, 0]), -.5, 1.6))

    def h(self, u):
        if self.sides:
            lo, hi = self.sides(min(max(u, 0), 1)); return max(lo + hi, 1e-4)
        return max(float(self.band(min(max(u, 0), 1))), 1e-4)

    def below(self, u, cp):
        """Distance from the curve down to the band's bottom edge (and up to its top edge, above())."""
        return max(self.sides(min(max(u, 0), 1))[0], 0) if self.sides else cp * self.h(u)

    def above(self, u, cp):
        return max(self.sides(min(max(u, 0), 1))[1], 0) if self.sides else (1 - cp) * self.h(u)

    def world(self, s, d):
        s = np.atleast_1d(s); d = np.atleast_1d(d)
        p = np.column_stack([np.interp(s, self.s, self.P[:, k]) for k in (0, 1)])
        n = np.column_stack([np.interp(s, self.s, self.N[:, k]) for k in (0, 1)])
        return p + n * d[:, None]


def arc(p0, chord_ang, length, bend, n=12, bendpos=.5):
    """Strand from p0 to the tip at chord_ang / length turning `bend` deg clockwise, monotonically (no wiggle)."""
    bp = min(max(bendpos, .05), .95); gamma = math.log(.5) / math.log(bp)
    t = np.linspace(0, 1, 200); th = -math.radians(max(bend, 0)) * t ** gamma
    xy = np.column_stack([np.cumsum(np.cos(th)), np.cumsum(np.sin(th))]); xy = np.vstack([[0, 0], xy[:-1]])
    end = xy[-1]; rot = math.radians(chord_ang) - math.atan2(end[1], end[0]); k = length / max(np.linalg.norm(end), 1e-9)
    R = np.array([[math.cos(rot), -math.sin(rot)], [math.sin(rot), math.cos(rot)]])
    pts = (xy @ R.T) * k + p0
    return pts[np.linspace(0, len(pts) - 1, n).round().astype(int)]


def generate(C, P, n=180, seed=1, npts=12):
    """Strands in the brow plane: list of dict(layer, u, pts (npts, 2), length)."""
    cp = P.get('curve_pos', CURVE_POS)

    def dens(L_, u):
        r = P.get(L_, {}).get('density')
        return max(ramp(r, u), .05) if r else 1.0
    uu = np.linspace(0, 1, 200); area = float(np.trapezoid([C.h(x) for x in uu], uu)); step0 = math.sqrt(area / max(n, 1))

    def place(step, rng):
        roots = []; s = step / 2
        while s < C.L:
            u = C.u_at(s); bl, ab = C.below(u, cp), C.above(u, cp)
            dmean = .5 * (dens('bottom', u) + dens('top', u))
            head = u < P.get('head_len', HEAD_LEN); jv, js = (.5, .6) if head else (.25, .4)
            for L_, lo, hi in (('bottom', -bl, 0), ('top', 0, ab)):
                rows = int((hi - lo) / step * dens(L_, u) / math.sqrt(dmean) + rng.random())
                for r in range(rows):
                    # rows from the band's edge to half a row short of the curve: an edge row and no gap at the
                    # curve; a lone row (narrow band) lands anywhere across its half, column by column
                    e = rng.random() if rows == 1 else r / (rows - 1) * (1 - .5 / rows)   # 0 edge .. half a row short of the curve
                    e = min(max(e + rng.uniform(-jv, jv) / max(rows, 2), 0), 1)
                    t = e if L_ == 'bottom' else 1 - e                              # t: 0 bottom edge .. 1 top edge
                    d = lo + (hi - lo) * t
                    if (L_ == 'top' and d <= 0) or (L_ == 'bottom' and d > 0):
                        continue
                    roots.append((s + rng.uniform(-js, js) * step / math.sqrt(dmean), d))
            s += step * .9 / math.sqrt(dmean)
        return roots
    step = step0
    for _ in range(8):
        roots = place(step, np.random.default_rng(seed))
        if abs(len(roots) - n) <= max(2, n * .03):
            break
        step *= math.sqrt(len(roots) / max(n, 1))
    out = []
    for s0, d0 in roots:
        u = C.u_at(s0); L_ = 'top' if d0 > 0 else 'bottom'; R = P[L_]; hu = C.h(u)
        e = min(abs(d0) / max(C.below(u, cp) if L_ == 'bottom' else C.above(u, cp), 1e-4), 1.0)
        f_in = ramp(R['follow'], u); f_out = ramp(R['follow_edge'], u) if R.get('follow_edge') else f_in
        f = f_in + (f_out - f_in) * min(max((e - .25) / .5, 0), 1)        # ramps are measured at e .25 / .75
        tc = P.get('tail_converge', .75)                                     # from here on every strand closes on
        if u > tc:                                                           # the curve: one tail, not two
            w = min((u - tc) / max(1 - tc, 1e-3), 1); w = w * w * (3 - 2 * w); f = f + (1 - f) * w
        f = float(np.clip(f, -1 if L_ == 'top' else 0, 1))
        Ln = ramp(R['length'], u); bend = ramp(R['bend'], u)
        if L_ == 'bottom':
            d_tip = (1 - f) * (d0 + Ln)
        else:
            d_tip = (1 - f) * d0 if f >= 0 else d0 - f * Ln * .7
        dd = d_tip - d0; ds = math.sqrt(max(Ln ** 2 - dd ** 2, (.3 * dd) ** 2))
        hl = P.get('head_len', HEAD_LEN)
        if hl > 0 and u < hl:
            vv = min(max((d0 + C.below(u, cp)) / hu, 0), 1)
            a_head = P['head_bottom'] + (P['head_top'] - P['head_bottom']) * vv
            w = (1 - max(u, 0) / hl) ** 1.5
            a = math.radians(w * a_head + (1 - w) * math.degrees(math.atan2(dd, ds)))
            ds, dd = Ln * math.cos(a), Ln * math.sin(a); d_tip = d0 + dd
        bpos = ramp(R.get('bendpos') or [(0, .5), (1, .5)], u)

        def build(ds, d_tip):
            ends = C.world(np.array([s0, s0 + ds]), np.array([d0, d_tip])); v = ends[1] - ends[0]
            return arc(ends[0], math.degrees(math.atan2(v[1], v[0])), float(np.linalg.norm(v)), bend, npts, bpos)
        pts = build(ds, d_tip)
        lim = P.get('tip_limit')
        if lim is not None:
            # soft limit: no point of the strand may pass the band's edge by more than lim x band height there;
            # a strand that does keeps its length and lies flatter (its tip comes down toward the curve)
            Ls = math.hypot(ds, d_tip - d0)
            for _ in range(8):
                sd = C.to_sd(pts); uq = [C.u_at(x) for x in sd[:, 0]]
                up = float((sd[:, 1] - np.array([C.above(x, cp) + lim * C.h(x) for x in uq])).max())
                dn = float((-sd[:, 1] - np.array([C.below(x, cp) + lim * C.h(x) for x in uq])).max())
                if up <= 1e-4 and dn <= 1e-4:
                    break
                d_tip += (-up * 1.1 if up > 1e-4 else 0) + (dn * 1.1 if dn > 1e-4 else 0)
                dd = d_tip - d0; ds = math.sqrt(max(Ls ** 2 - dd ** 2, (.3 * dd) ** 2))
                pts = build(ds, d_tip)
        out.append(dict(layer=L_, u=u, pts=pts, length=float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())))
    return out
