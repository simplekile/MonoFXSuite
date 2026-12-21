"""A ramp as Houdini's own float ramp (2026-12-16, the user: "lam giong het"): points with a position, a value and an
interpolation of their own, evaluated as `hou.Ramp` does.

Stored: {"unit": "share" | "cm", "keys": [[u, v] or [u, v, basis], ...]}, sorted by u; no basis = linear, so a ramp
stored before bases existed is the same ramp. A point's basis rules the segment after it.

In Houdini the values ARE hou.Ramp's (the adapter calls `use_houdini`); elsewhere `_value` gives them, measured against
hou.Ramp 22.0.466 (`tests/houdini/grooming/accept_ramp_curve.py`). What its splines do, none of it in the help:
  - Catmull-Rom and Monotone Cubic go by the points' order, not their spacing. Monotone's slope is
    `ramp_slope_mc` of SideFX's pyro_utils.h with the values' steps x (points - 1) in its weights.
  - Bezier, B-Spline and Hermite are curves in position AND value: the place along one is solved from the position (the
    lowest, when the positions fold back). Bezier takes points in fours sharing ends, B-Spline clamps its neighbours,
    both inside their run of points of that basis; Hermite takes pairs (point, tangent).
  - A Hermite run ending on a pair's first point goes on, past half its curve, along the next pair's.
Where the position's cubic term is within rounding of 0 (a Hermite's points evenly spaced) hou.Ramp itself is off by up
to 0.002 of its own curve; `_value` is not.

`samples` is the same curve as straight pieces, for VEX. Pure Python."""
from __future__ import annotations

import math
import struct
from bisect import bisect_right
from typing import Callable

LINEAR = "linear"
# Houdini's tokens and labels, in its menu's order
BASES = {"constant": "Constant", LINEAR: "Linear", "catmull-rom": "Catmull-Rom", "monotonecubic": "Monotone Cubic",
         "bezier": "Bezier", "bspline": "B-Spline", "hermite": "Hermite"}
UNITS = ("share", "cm")
KEYS_MAX = 256                  # a guard against a broken file, not a limit an artist meets
TOL = 4e-5                      # how far a straight piece may lie off the curve (`samples`), in the ramp's 0..1
# Houdini's float ramp presets (houdini/ramp/float.ramp), by its labels and in its order
HOUDINI_PRESETS: dict[str, tuple] = {
    "Flat": ((0.0, 1.0, "constant"),),
    "Hill": ((0.0, 0.0, "monotonecubic"), (0.5, 1.0, "monotonecubic"), (1.0, 0.0, "monotonecubic")),
    "Linear": ((0.0, 0.0), (1.0, 1.0)),
    "Round": ((0.0, 0.0, "bezier"), (0.8, 0.0, "bezier"), (0.9, 0.0, "bezier"), (1.0, 1.0, "bezier")),
    "Sharp": ((0.0, 0.0, "bezier"), (0.0001, 1.0, "bezier"), (0.5, 1.0, "bezier"), (1.0, 1.0, "bezier")),
    "Smooth": ((0.0, 0.0, "monotonecubic"), (1.0, 1.0, "monotonecubic")),
    "Steps": ((0.0, 0.0, "constant"), (0.25, 0.3333, "constant"), (0.5, 0.6666, "constant"), (0.75, 1.0, "constant")),
    "Valley": ((0.0, 1.0, "monotonecubic"), (0.5, 0.0, "monotonecubic"), (1.0, 1.0, "monotonecubic")),
}


# ---- what is stored ---------------------------------------------------------------------------------------------------
def basis_of(key) -> str:
    return key[2] if len(key) > 2 else LINEAR


def key(u: float, v: float, basis: str = LINEAR) -> list:
    """A point as it is stored: a linear one without its basis."""
    return [u, v] if basis == LINEAR else [u, v, basis]


def _num(x) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        return None
    return float(x)


def clean(raw) -> dict | None:
    """A ramp with its points sorted (coincident ones keep their order) and inside 0..1 (a position in cm: 0 and up);
    None for anything that is not a ramp."""
    if not isinstance(raw, dict) or raw.get("unit", "share") not in UNITS:
        return None
    unit, keys = raw.get("unit", "share"), raw.get("keys")
    if not isinstance(keys, (list, tuple)) or not 1 <= len(keys) <= KEYS_MAX:
        return None
    out = []
    for k in keys:
        if not isinstance(k, (list, tuple)) or len(k) not in (2, 3):
            return None
        u, v, b = _num(k[0]), _num(k[1]), basis_of(k)
        if u is None or v is None or not isinstance(b, str) or b not in BASES:
            return None
        out.append(key(max(0.0, u) if unit == "cm" else min(1.0, max(0.0, u)), min(1.0, max(0.0, v)), b))
    out.sort(key=lambda k: k[0])
    return {"unit": unit, "keys": out}


def same(a: dict | None, b: dict | None, eps: float = 1e-6) -> bool:
    """Two clean ramps alike, bases too."""
    if a is None or b is None:
        return a is b
    return (a["unit"] == b["unit"] and len(a["keys"]) == len(b["keys"])
            and all(basis_of(k) == basis_of(m) and abs(k[0] - m[0]) <= eps and abs(k[1] - m[1]) <= eps
                    for k, m in zip(a["keys"], b["keys"])))


# ---- hou.Ramp's evaluation --------------------------------------------------------------------------------------------
def _dot(w, p) -> float:
    return w[0] * p[0] + w[1] * p[1] + w[2] * p[2] + w[3] * p[3]


def _bezier(t):
    s = 1.0 - t
    return s * s * s, 3 * s * s * t, 3 * s * t * t, t * t * t


def _bspline(t):
    s = 1.0 - t
    return s * s * s / 6, (4 - 6 * t * t + 3 * t ** 3) / 6, (1 + 3 * t + 3 * t * t - 3 * t ** 3) / 6, t ** 3 / 6


def _hermite(t):
    """Of (value 0, tangent 0, value 1, tangent 1), the order a Hermite ramp's points have."""
    return 2 * t ** 3 - 3 * t * t + 1, t ** 3 - 2 * t * t + t, 3 * t * t - 2 * t ** 3, t ** 3 - t * t


def _catmull(t):
    return ((-t + 2 * t * t - t ** 3) / 2, (2 - 5 * t * t + 3 * t ** 3) / 2, (t + 4 * t * t - 3 * t ** 3) / 2,
            (t ** 3 - t * t) / 2)


def _slope(a: float, b: float, c: float, n: int) -> float:
    """Monotone Cubic's slope at b, over one segment."""
    m0, m1 = b - a, c - b
    if m0 * m1 < 0 or abs(m0) < 1e-5 or abs(m1) < 1e-5:
        return 0.0
    if abs(m1) < abs(m0):
        m0, m1 = m1, m0
    a0, a1 = abs(m0), abs(m1)
    w = (1 - a0 / a1) / (1 + (a0 * (n - 1) + 1) / (a1 * (n - 1) + 1))
    return (1 + 2 * w) * m0


def _solve(weights, x, u: float) -> float:
    """The lowest t in 0..1 where the curve through `x` is at `u`."""
    def off(t: float) -> float:
        return _dot(weights(t), x) - u

    p0, p1, p2, p3 = off(0.0), off(1 / 3), off(2 / 3), off(1.0)
    a = 3 * (-9 * p0 + 27 * p1 - 27 * p2 + 9 * p3) / 2
    b = 18 * p0 - 45 * p1 + 36 * p2 - 9 * p3
    c = (-11 * p0 + 18 * p1 - 9 * p2 + 2 * p3) / 2
    turns = []
    if abs(a) > 1e-12:
        d = b * b - 4 * a * c
        if d > 0:
            turns = sorted(((-b - math.sqrt(d)) / (2 * a), (-b + math.sqrt(d)) / (2 * a)))
    elif abs(b) > 1e-12:
        turns = [-c / b]
    cuts = [0.0, *(t for t in turns if 0 < t < 1), 1.0]
    for lo, hi in zip(cuts, cuts[1:]):
        at = off(lo)
        if at == 0:
            return lo
        if at * off(hi) > 0:
            continue
        for _ in range(48):
            mid = (lo + hi) / 2
            if (off(mid) < 0) == (at < 0):
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2
    return 0.0 if abs(p0) < abs(p3) else 1.0


def _value(ks: list[float], vs: list[float], bs: list[str], u: float) -> float:
    n = len(ks)
    if u < ks[0]:
        return vs[0]
    if u >= ks[-1]:
        return vs[-1]
    i = bisect_right(ks, u) - 1
    basis = bs[i]
    if u == ks[0] and i > 0 and basis in ("bezier", "bspline", "hermite"):
        # points on top of each other at the start: hou.Ramp reads the first pair, half way
        i, basis, t = 0, bs[0], 0.5
        if basis in ("bspline", "hermite") or (basis == "bezier" and bs[1] == basis):
            return vs[0]
        if basis == "bezier":
            basis = LINEAR
    else:
        t = (u - ks[i]) / (ks[i + 1] - ks[i])
    if basis == "constant":
        return vs[i]
    if basis == LINEAR:
        return vs[i] + (vs[i + 1] - vs[i]) * t
    if basis == "catmull-rom":
        return _dot(_catmull(t), [vs[min(max(j, 0), n - 1)] for j in range(i - 1, i + 3)])
    if basis == "monotonecubic":
        m0 = _slope(vs[i - 1], vs[i], vs[i + 1], n) if i > 0 else 0.0
        m1 = _slope(vs[i], vs[i + 1], vs[i + 2], n) if i + 2 < n else 0.0
        return _dot(_hermite(t), (vs[i], m0, vs[i + 1], m1))
    first = i
    while first > 0 and bs[first - 1] == basis:
        first -= 1
    last = i
    while last < n - 1 and bs[last] == basis:
        last += 1
    if basis == "bspline":
        for s in (i, i - 1, i + 1):     # the curve runs inside its points: a position may lie on the next piece
            x = [ks[min(max(j, first), last)] for j in range(s - 1, s + 3)]
            if _dot(_bspline(0.0), x) <= u <= _dot(_bspline(1.0), x):
                break
        return _dot(_bspline(_solve(_bspline, x, u)), [vs[min(max(j, first), last)] for j in range(s - 1, s + 3)])
    if basis == "bezier":
        at = first + (i - first) // 3 * 3
        four = [min(j, last) for j in range(at, at + 4)]
        return _dot(_bezier(_solve(_bezier, [ks[j] for j in four], u)), [vs[j] for j in four])
    at = first + (i - first) // 2 * 2
    t = _solve(_hermite, [ks[min(j, n - 1)] for j in range(at, at + 4)], u)
    if at == i and last == i + 1 < n - 1 and t > 0.5:
        at, t = at + 1, (2 * t - 1) / min(2, n - 2 - at)
    return _dot(_hermite(t), [vs[min(j, n - 1)] for j in range(at, at + 4)])


def f32(x: float) -> float:
    return struct.unpack("f", struct.pack("f", x))[0]


def python_curve(keys) -> Callable[[float], float]:
    """hou.Ramp's value at a position, without Houdini."""
    ks, vs, bs = [f32(k[0]) for k in keys], [float(k[1]) for k in keys], [basis_of(k) for k in keys]
    return lambda u: _value(ks, vs, bs, u)


_houdini: Callable | None = None


def use_houdini(make: Callable | None) -> None:
    """`make(keys)` -> a ramp's value at a position, by hou.Ramp (the adapter's); None: `python_curve`."""
    global _houdini
    _houdini = make


def curve(keys) -> Callable[[float], float]:
    """The ramp's value at a position (the unit of its points), as hou.Ramp gives it; held past the ends."""
    make, end = _houdini or python_curve, float(keys[-1][0])
    if end <= 1.0:
        return make(keys)
    f = make([[k[0] / end, *k[1:]] for k in keys])      # cm: hou.Ramp holds positions in 0..1, and no basis minds the scale
    return lambda u: f(u / end)


# ---- the curve as straight pieces -------------------------------------------------------------------------------------
def is_linear(keys) -> bool:
    return all(basis_of(k) == LINEAR for k in keys)


def samples(keys, tol: float = TOL) -> list[tuple[float, float]]:
    """(position, value) pairs whose straight lines lie within `tol` of the curve: what the strands read. Linear points
    apart from each other are themselves; a step is two pairs one float apart, the later one at the step, as a lookup
    there answers."""
    end = float(keys[-1][0])
    if end > 1.0 and not is_linear(keys):       # cm, as `curve`
        return [(u * end, v) for u, v in samples([[k[0] / end, *k[1:]] for k in keys], tol)]
    if len(keys) == 1:
        return [(0.0, float(keys[0][1])), (max(1.0, float(keys[0][0])), float(keys[0][1]))]
    ks = [f32(k[0]) for k in keys]
    if is_linear(keys) and all(b > a for a, b in zip(ks, ks[1:])):
        return [(float(k[0]), float(k[1])) for k in keys]
    f = curve(keys)
    tiny = lambda u: max(1e-7, abs(u) * 1.2e-7)     # past one float32 step, so two pairs stay two
    out: list[tuple[float, float]] = []

    def add(u: float, v: float) -> None:
        out.append((u, v))

    def piece(u0, v0, u1, v1, depth: int) -> None:
        """What lies between two pairs, the second one left to the caller."""
        mid = (u0 + u1) / 2
        if not u0 < mid < u1 or u1 - u0 < 4 * tiny(u1):
            return
        vm = f(mid)
        if depth >= 4 and abs(vm - (v0 + v1) / 2) <= tol:
            if abs(f(u0 + 0.3 * (u1 - u0)) - (v0 + 0.3 * (v1 - v0))) <= tol:    # nor an S whose middle is on the line
                return
        if depth >= 10 and abs(v1 - v0) < 0.0003:   # hou.Ramp's own rounding is no shape; a jump is followed to its place
            return
        piece(u0, v0, mid, vm, depth + 1)
        add(mid, vm)
        piece(mid, vm, u1, v1, depth + 1)

    stops = sorted(set(ks))
    after = [f(u + tiny(u)) for u in stops]
    before = [f(u - tiny(u)) for u in stops]
    spans = {}
    for i, b in enumerate(basis_of(k) for k in keys):
        spans[ks[i]] = b                            # the last of coincident points rules the segment
    for j, u in enumerate(stops):
        at = f(u)
        if abs(before[j] - at) > tol:
            add(u - tiny(u), before[j])
        add(u, at)
        if j == len(stops) - 1:
            break
        u0, v0, u1, v1 = u, at, stops[j + 1], before[j + 1]
        if abs(after[j] - at) > tol:
            u0, v0 = u + tiny(u), after[j]
            add(u0, v0)
        if spans[u] not in ("constant", LINEAR):
            piece(u0, v0, u1, v1, 0)
    return out


def in_slots(keys, n: int) -> list[list]:
    """`keys` as exactly `n` points [u, v, basis] of the same curve, for a ramp parameter whose number of points is fixed
    (Hair Clump's Clump Profile): the last one repeated, which changes no basis but Monotone Cubic (its slopes weigh the
    number of points). Its segments become Bezier ones: give 3 x segments + 1."""
    full = [[float(k[0]), float(k[1]), basis_of(k)] for k in keys[:n]]
    padded = full + [full[-1]] * (n - len(full))
    if len(full) == n or all(k[2] != "monotonecubic" for k in full[:-1]):
        return padded
    vs, out = [k[1] for k in full], []
    for i, (u, v, b) in enumerate(full):
        out.append([u, v, "bezier" if b == "monotonecubic" else b])
        if b == "monotonecubic" and i < len(full) - 1:
            h = (full[i + 1][0] - u) / 3
            m0 = _slope(vs[i - 1], v, vs[i + 1], len(full)) if i else 0.0
            m1 = _slope(v, vs[i + 1], vs[i + 2], len(full)) if i + 2 < len(full) else 0.0
            out += [[u + h, v + m0 / 3, "bezier"], [u + 2 * h, vs[i + 1] - m1 / 3, "bezier"]]
    if len(out) > n:
        return padded
    out += [out[-1]] * (n - len(out))
    f = curve(full)

    def off(points) -> float:
        g = curve(points)
        return max(abs(f(i / 64) - g(i / 64)) for i in range(65))
    return min((out, padded), key=off)      # Bezier points after a Bezier run of the artist's own may pair up wrongly


__all__ = ["LINEAR", "BASES", "UNITS", "KEYS_MAX", "TOL", "HOUDINI_PRESETS", "basis_of", "key", "clean", "same",
           "python_curve", "use_houdini", "curve", "f32", "is_linear", "samples", "in_slots"]
