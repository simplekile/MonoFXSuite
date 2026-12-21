"""
The effects stack of MONO Grooming v0.3 (docs/plans/grooming_v0_3.md, sections 2-6; the B1 contract block there):
what an effect is in `groom_data` (schema 8), how a stored one is cleaned, and the pure rules the network (B2), the
panel (B3) and grooming-check (B4) share: ramps along the strand, the influence product, which effects reach a lock
and its key digest (S3), the Curl points rule and turn-density target (S2, Q16 B), Kink's frequency limit (S2), and
the section shapes as polar tables with the star-shaped check and the outer envelope (S4, Q11, Q13 D). No `hou`.

Units: a parameter ending in `_cm` is centimetres, `_deg` degrees, `turns_per_cm` / `frequency_x` / `frequency_y`
per centimetre. The numbers the v0.2b node parms held (`clump.levels[].size`, `frizz.amplitude`) stay in SCENE UNITS
and `frizz.frequency` in cycles over the whole strand, as the parms were, so a migrated scene passes the network the
same floats (byte-equal is B2's).
"""

from __future__ import annotations

import copy
import functools
import hashlib
import json
import math
from dataclasses import dataclass, field as _field
from typing import Any

from tools.fx.grooming import config, limits, ramp_curve

LINK = config.EFFECT_SETTING_LINK


# ---------------------------------------------------------------------------------------------------------------------
# numbers
# ---------------------------------------------------------------------------------------------------------------------

def _num(raw, default: float, lo: float | None = None, hi: float | None = None) -> float:
    """A finite number (not a bool), clamped into [lo, hi]; else `default`."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return default
    f = float(raw)
    if not math.isfinite(f):
        return default
    if lo is not None:
        f = max(lo, f)
    if hi is not None:
        f = min(hi, f)
    return f


def _int(raw, default: int, lo: int | None = None, hi: int | None = None) -> int:
    """A whole number (an int, or a float holding one; not a bool), clamped; else `default`."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return default
    if isinstance(raw, float) and (not math.isfinite(raw) or int(raw) != raw):
        return default
    i = int(raw)
    if lo is not None:
        i = max(lo, i)
    if hi is not None:
        i = min(hi, i)
    return i


def _choice(raw, choices, default):
    return raw if isinstance(raw, str) and raw in choices else default


def _bool(raw, default: bool) -> bool:
    return raw if isinstance(raw, bool) else default


# ---------------------------------------------------------------------------------------------------------------------
# ramps: along the strand (an effect's influence) or a parameter's profile
# ---------------------------------------------------------------------------------------------------------------------

def clean_ramp(raw) -> dict | None:
    """{"unit": "share" | "cm", "keys": [[u, v] or [u, v, basis], ...]} (`ramp_curve.clean`), u ascending (share 0..1,
    cm >= 0), v 0..1; None = no ramp (1 all along), as anything that is not a ramp reads."""
    return ramp_curve.clean(raw)


@functools.lru_cache(maxsize=256)
def _pairs(keys: tuple) -> tuple:
    return keys if ramp_curve.is_linear(keys) else tuple(ramp_curve.samples(keys))


def ramp_pairs(ramp: dict) -> tuple:
    """The ramp as straight pieces, (u, v) each: what the strands read. A linear one is its own points."""
    return _pairs(tuple((k[0], k[1]) if ramp_curve.basis_of(k) == ramp_curve.LINEAR else tuple(k) for k in ramp["keys"]))


@functools.lru_cache(maxsize=64)
def _curve(keys: tuple):
    return ramp_curve.curve(keys)


def ramp_at(ramp: dict | None, u_share: float, length_cm: float = 0.0) -> float:
    """The ramp's value at a point: `u_share` its arc share of the strand (0 root, 1 tip), `length_cm` the strand's
    length (for a ramp in cm). Houdini's own curve, held past the ends (the VEX reads it within 1e-4). No ramp: 1."""
    if not ramp:
        return 1.0
    keys = ramp["keys"]
    x = u_share * length_cm if ramp.get("unit") == "cm" else u_share
    if not ramp_curve.is_linear(keys):
        return float(_curve(tuple(tuple(k) for k in keys))(x))
    if x <= keys[0][0]:
        return float(keys[0][1])
    for (u0, v0), (u1, v1) in zip(keys, keys[1:]):
        if x <= u1:
            t = (x - u0) / (u1 - u0) if u1 > u0 else 1.0
            return float(v0 + (v1 - v0) * t)
    return float(keys[-1][1])


def influence(opacity: float, in_scope: bool, layer: float = 1.0, ramp: float = 1.0, field_w: float = 1.0,
              picked: bool = True) -> float:
    """An effect's weight w at a strand point (plan section 3, Q5 A): the influences multiply. `layer` is the
    effect's painted mask at the strand's root (1 with no mask), `ramp` its ramp at the point, `field_w` 1 (Q4: no
    field in v0.3), `picked` whether the strand is in the `amount` share."""
    if not in_scope or not picked:
        return 0.0
    return max(0.0, min(1.0, float(opacity) * float(layer) * float(ramp) * float(field_w)))


# ---------------------------------------------------------------------------------------------------------------------
# section shapes: specs (what is stored), outlines and polar tables (S4)
# ---------------------------------------------------------------------------------------------------------------------

def _shape_name(raw) -> str | None:
    if not isinstance(raw, str):
        return None
    if raw in (config.SECTION_AUTO, config.SECTION_MEASURED) or raw in config.SECTION_PRESETS:
        return raw
    if raw.startswith(config.SECTION_REF):
        sid = raw[len(config.SECTION_REF):]
        if sid.isdigit():
            return f"{config.SECTION_REF}{int(sid)}"
    return None


def clean_key(raw) -> dict | None:
    """One shape key along the lock: {"u", "shape", [roundness | points, inner], ["aspect"]}. A shape is "auto"
    (today's section), a preset (config.SECTION_PRESETS) with its parameters, or "section:<id>". None = garbage."""
    if isinstance(raw, str):
        raw = {"u": 0.0, "shape": raw}
    if not isinstance(raw, dict):
        return None
    shape = _shape_name(raw.get("shape"))
    if shape is None:
        return None
    out: dict[str, Any] = {"u": _num(raw.get("u"), 0.0, 0.0, 1.0), "shape": shape}
    if shape == "box":
        out["roundness"] = _num(raw.get("roundness"), config.SECTION_BOX_ROUNDNESS, 0.0, 1.0)
    elif shape == "star":
        out["points"] = _int(raw.get("points"), config.SECTION_STAR_POINTS, *config.SECTION_STAR_POINTS_RANGE)
        out["inner"] = _num(raw.get("inner"), config.SECTION_STAR_INNER, *config.SECTION_STAR_INNER_RANGE)
    aspect = raw.get("aspect")
    if aspect is not None:
        a = _num(aspect, math.nan)
        if not math.isnan(a):
            out["aspect"] = max(config.SECTION_ASPECT_RANGE[0], min(config.SECTION_ASPECT_RANGE[1], a))
    return out


def section_auto() -> dict:
    """Today's section: the setting's built-in value (no strand moves)."""
    return {"keys": [{"u": 0.0, "shape": config.SECTION_AUTO}], "override_mesh": False}


def clean_section(raw) -> dict | None:
    """A lock's (group's, the groom's) `section` setting: {"keys": [key, ...], "override_mesh": bool}, keys sorted by
    u, 1 to SECTION_KEYS_MAX of them. A plain shape name is one key. None = garbage (the override is dropped)."""
    if isinstance(raw, str):
        raw = {"keys": [raw]}
    if not isinstance(raw, dict) or not isinstance(raw.get("keys"), (list, tuple)):
        return None
    keys = [clean_key(k) for k in raw["keys"]]
    if not keys or any(k is None for k in keys) or len(keys) > config.SECTION_KEYS_MAX:
        return None
    keys.sort(key=lambda k: k["u"])
    return {"keys": keys, "override_mesh": _bool(raw.get("override_mesh"), False)}


def section_is_auto(spec: dict | None) -> bool:
    """The spec moves no strand: every key "auto" (aspect does not apply to today's section)."""
    return spec is None or all(k["shape"] == config.SECTION_AUTO for k in spec["keys"])


def section_refs(spec: dict | None) -> set[int]:
    """Ids of the drawn outlines a spec names."""
    out = set()
    for k in (spec or {}).get("keys", ()):
        if k["shape"].startswith(config.SECTION_REF):
            out.add(int(k["shape"][len(config.SECTION_REF):]))
    return out


def _np():
    import numpy as np
    return np


def outline_ellipse(n: int = 128):
    np = _np()
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.stack([np.cos(a), np.sin(a)], 1)


def outline_box(roundness: float = config.SECTION_BOX_ROUNDNESS, n_corner: int = 12):
    """The unit square with corners of radius `roundness` (0 sharp, 1 a circle)."""
    np = _np()
    r = max(0.0, min(1.0, float(roundness)))
    if r <= 1e-6:
        return np.array([[1.0, 1.0], [-1.0, 1.0], [-1.0, -1.0], [1.0, -1.0]])
    pts = []
    for cx, cy, a0 in ((1, 1, 0.0), (-1, 1, 0.5 * math.pi), (-1, -1, math.pi), (1, -1, 1.5 * math.pi)):
        c = np.array([cx * (1 - r), cy * (1 - r)])
        for a in np.linspace(a0, a0 + 0.5 * math.pi, n_corner):
            pts.append(c + r * np.array([math.cos(a), math.sin(a)]))
    return np.array(pts)


def outline_diamond():
    np = _np()
    return np.array([[1.0, 0.0], [0.0, 1.0], [-1.0, 0.0], [0.0, -1.0]])


def outline_star(points: int = config.SECTION_STAR_POINTS, inner: float = config.SECTION_STAR_INNER):
    np = _np()
    out = []
    for k in range(2 * points):
        a = 0.5 * math.pi + k * math.pi / points
        rr = 1.0 if k % 2 == 0 else inner
        out.append([rr * math.cos(a), rr * math.sin(a)])
    return np.array(out)


def _ray_hits(poly, ang: float):
    """Distances along the ray from the centre at angle `ang` to every crossing of the closed outline."""
    np = _np()
    d = np.array([math.cos(ang), math.sin(ang)])
    a, b = poly, np.roll(poly, -1, 0)
    e = b - a
    den = d[0] * e[:, 1] - d[1] * e[:, 0]
    ok = np.abs(den) > 1e-12
    t = (a[:, 0] * e[:, 1] - a[:, 1] * e[:, 0]) / np.where(ok, den, 1)
    s = (a[:, 0] * d[1] - a[:, 1] * d[0]) / np.where(ok, den, 1)
    hit = ok & (t > 1e-9) & (s >= -1e-9) & (s < 1 - 1e-9)
    return np.sort(t[hit])


def outline_problem(points) -> str:
    """Why a drawn outline cannot be stored, "" when it can (Q11: the editor refuses the others): 8-64 points, each
    two finite numbers inside the unit box [-1, 1]^2, an outline of some area around the centre, every ray from the
    centre (0, 0) crossing it once (star-shaped from its centre)."""
    np = _np()
    try:
        P = np.asarray(points, dtype=float)
    except (TypeError, ValueError):
        return "an outline is a list of [x, y] points"
    lo, hi = config.SECTION_POINTS_RANGE
    if P.ndim != 2 or P.shape[1] != 2:
        return "an outline is a list of [x, y] points"
    if not lo <= len(P) <= hi:
        return f"an outline has {lo} to {hi} points ({len(P)} given)"
    if not np.isfinite(P).all():
        return "an outline's points are finite numbers"
    if (np.abs(P) > 1.0 + 1e-9).any():
        return "an outline lies inside the unit box [-1, 1]"
    if (np.hypot(P[:, 0], P[:, 1]) < 1e-6).any():
        return "an outline does not pass through its centre"
    if not star_shaped(P):
        return "every ray from the centre must cross the outline once (star-shaped from its centre)"
    return ""


def star_shaped(poly, rays: int = 1440) -> bool:
    """Q11: every ray from the centre crosses the closed outline exactly once."""
    np = _np()
    P = np.asarray(poly, dtype=float)
    for ang in np.linspace(0, 2 * math.pi, rays, endpoint=False) + 1e-4:
        if len(_ray_hits(P, float(ang))) != 1:
            return False
    return True


def table(poly, rays: int = config.SECTION_RAYS):
    """The outline's polar radius R at `rays` equal angles theta_j = 2 pi j / rays (ValueError when a ray does not
    cross it once)."""
    np = _np()
    P = np.asarray(poly, dtype=float)
    out = np.empty(rays)
    for j in range(rays):
        h = _ray_hits(P, 2 * math.pi * j / rays + 1e-9)
        if len(h) != 1:
            raise ValueError(f"outline is not star-shaped from its centre (ray {j} crosses it {len(h)} times)")
        out[j] = h[0]
    return out


def box_table(rays: int = config.SECTION_RAYS):
    """Today's section in the lock's normalised frame, the box [-1, 1]^2 (width x thickness): a drawn lock fills it
    (S4), the made mesh is it. The base of the outer envelope."""
    np = _np()
    th = 2 * math.pi * np.arange(rays) / rays
    return 1.0 / np.maximum(np.abs(np.cos(th)), np.abs(np.sin(th)))


def key_outline(key: dict, sections: dict | None = None):
    """The outline of a key's shape (an "auto" key is today's box). `sections`: {id: points} of the drawn ones."""
    shape = key["shape"]
    if shape in (config.SECTION_AUTO, config.SECTION_MEASURED):    # "measured" on a lock with no record: the box
        return outline_box(0.0)
    if shape == "ellipse":
        return outline_ellipse()
    if shape == "box":
        return outline_box(key.get("roundness", config.SECTION_BOX_ROUNDNESS))
    if shape == "diamond":
        return outline_diamond()
    if shape == "star":
        return outline_star(key.get("points", config.SECTION_STAR_POINTS), key.get("inner", config.SECTION_STAR_INNER))
    sid = int(shape[len(config.SECTION_REF):])
    if not sections or sid not in sections:
        raise KeyError(sid)
    return _np().asarray(sections[sid], dtype=float)


def key_table(key: dict, sections: dict | None = None, rays: int = config.SECTION_RAYS):
    return table(key_outline(key, sections), rays)


def section_tables(spec: dict, sections: dict | None = None, rays: int = config.SECTION_RAYS):
    """[(u, R, aspect or None)] of a spec's keys, each key's outline resampled to the same rays."""
    return [(k["u"], key_table(k, sections, rays), k.get("aspect")) for k in spec["keys"]]


def table_at(keys, u: float):
    """(R, aspect) at share u along the lock: keys blended by lerping their tables (the plan's "resample every key to
    one count and interpolate"), held past the ends. aspect None = the lock's own; one side None takes the other."""
    us = [k[0] for k in keys]
    if u <= us[0]:
        return keys[0][1], keys[0][2]
    if u >= us[-1]:
        return keys[-1][1], keys[-1][2]
    i = max(j for j in range(len(us)) if us[j] <= u)
    f = (u - us[i]) / max(us[i + 1] - us[i], 1e-12)
    a0, a1 = keys[i][2], keys[i + 1][2]
    asp = None if a0 is None and a1 is None else (a0 if a1 is None else a1 if a0 is None else a0 + (a1 - a0) * f)
    return keys[i][1] * (1 - f) + keys[i + 1][1] * f, asp


def r_at(R, theta):
    """The shape's radius at any angle. Between two rays R^2 is linear in the angle: the one model of a table that
    `area`, `cum_area` and `area_map` share (each sector's area is then exactly the trapezoid on R^2), so a point the
    map places is never outside by this radius."""
    np = _np()
    k = len(R)
    x = np.mod(theta, 2 * math.pi) / (2 * math.pi) * k
    j = np.floor(x).astype(int) % k
    f = x - np.floor(x)
    return np.sqrt(R[j] ** 2 * (1 - f) + R[(j + 1) % k] ** 2 * f)


def area(R) -> float:
    np = _np()
    k = len(R)
    return 0.5 * float(np.sum(0.5 * (R ** 2 + np.roll(R, -1) ** 2))) * 2 * math.pi / k


def cum_area(R):
    """The cumulative area share F at the k + 1 table angles (trapezoid on R^2), 0 .. 1."""
    np = _np()
    k = len(R)
    r2 = R ** 2
    seg = 0.5 * (r2 + np.roll(r2, -1)) * (2 * math.pi / k)
    F = np.concatenate([[0.0], np.cumsum(seg)])
    return F / F[-1]


def polar_rank(s, t):
    """(rho, theta) even in the unit disc from strands' places across the lock (s, t) (S4: root_spread ranks one
    axis at a time, so a footprint's corners stay bare; re-ranked in polar form they fill the disc): theta = the rank
    of the angle about the centre, evenly spaced; inside sqrt(n) angle sectors rho = sqrt of the rank of the
    distance. Neighbours stay neighbours. (S4 also adds a golden offset per root_spread strip: B2's.)"""
    np = _np()
    s = np.asarray(s, float)
    t = np.asarray(t, float)
    n = len(s)
    th0 = np.arctan2(t, s)
    r0 = np.hypot(s, t)
    o = np.argsort(th0, kind="stable")
    theta = np.empty(n)
    theta[o] = -math.pi + (np.arange(n) + 0.5) / n * 2 * math.pi
    rho = np.empty(n)
    ns = max(1, int(round(math.sqrt(n))))
    for j in range(ns):
        ids = o[j * n // ns:(j + 1) * n // ns]
        m = len(ids)
        rr = np.empty(m)
        rr[np.argsort(r0[ids], kind="stable")] = np.sqrt((np.arange(m) + 0.5) / m)
        rho[ids] = rr
    return rho, theta


def area_map(rho, theta, R):
    """A point of the unit disc (rho, theta) to the shape R keeping area (S4, exact): theta re-spaced by the shape's
    cumulative area, the radius rho x R there. Returns (x, y) in the lock's normalised frame."""
    np = _np()
    rho = np.asarray(rho, float)
    F = cum_area(R)
    k = len(R)
    q = np.mod(theta, 2 * math.pi) / (2 * math.pi)
    j = np.clip(np.searchsorted(F, q, side="right") - 1, 0, k - 1)
    r0, r1 = R[j] ** 2, R[(j + 1) % k] ** 2
    total = float(np.sum(0.5 * (R ** 2 + np.roll(R, -1) ** 2)))
    need = (q - F[j]) * total
    a, b = 0.5 * (r1 - r0), r0
    with np.errstate(divide="ignore", invalid="ignore"):
        f = np.where(np.abs(a) > 1e-12, (-b + np.sqrt(np.maximum(b * b + 4 * a * need, 0))) / (2 * a),
                     need / np.maximum(b, 1e-12))
    f = np.clip(f, 0, 1)
    th2 = (j + f) * 2 * math.pi / k
    rr = rho * np.sqrt(r0 + (r1 - r0) * f)
    return rr * np.cos(th2), rr * np.sin(th2)


def scaled_table(R, sy: float, rays: int | None = None):
    """The table of the outline R stretched by `sy` across (y): a key's aspect against the lock's own (sy = key
    aspect / lock thickness-to-width). Stretching keeps an outline star-shaped."""
    np = _np()
    k = len(R)
    th = 2 * math.pi * np.arange(k) / k
    pts = np.stack([R * np.cos(th), R * np.sin(th) * float(sy)], 1)
    return table(pts, rays or k)


def outer_envelope(R_shape, R_base=None, sy: float = 1.0):
    """Q13 D: the made mesh's section while the shape is only partly applied (a painted layer, a ramp, amount under
    1): per ray the larger of today's section (`R_base`, the box when None) and the shape (stretched by `sy`, its
    aspect against the lock's). It always contains the hair; with w = 1 on every strand the mesh is the shape itself
    (B2 decides which it builds)."""
    np = _np()
    shape = R_shape if abs(float(sy) - 1.0) < 1e-12 else scaled_table(R_shape, sy, len(R_shape))
    base = box_table(len(shape)) if R_base is None else np.asarray(R_base, float)
    if len(base) != len(shape):
        raise ValueError("tables of different ray counts")
    return np.maximum(shape, base)


# ---------------------------------------------------------------------------------------------------------------------
# parameters of each kind
# ---------------------------------------------------------------------------------------------------------------------

def _level(raw, base_size: float) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    return {"size": _num(raw.get("size"), base_size, 0.0),
            "tightness": _num(raw.get("tightness"), 0.5, 0.0, 1.0),
            "profile": clean_profile(raw.get("profile"))}


def clean_profile(raw) -> dict | None:
    """A clump level's Profile (Hair Clump's Clump Profile, u along the clump): a ramp in shares of the strand with at
    most config.CLUMP_PROFILE_KEYS keys (the HDA drives that many of the ramp's keys); more keys keep the first ones
    and the last. A ramp in cm (no such unit for Hair Clump's ramp) reads None. None = Hair Clump's default ramp."""
    r = clean_ramp(raw)
    if r is None or r["unit"] != "share":
        return None
    keys = r["keys"]
    n = config.CLUMP_PROFILE_KEYS
    if len(keys) > n:
        keys = keys[:n - 1] + keys[-1:]
    return {"unit": "share", "keys": keys}


def default_params(kind: str, base: bool = False, legacy: dict | None = None) -> dict:
    """The parameters a new effect of `kind` starts with (`legacy`: the v0.2b node parms' values,
    config.LEGACY_EFFECT_PARMS by default). Section shape links the lock's `section` setting; `base` is not read."""
    del base
    lg = dict(config.LEGACY_EFFECT_PARMS)
    lg.update(legacy or {})
    if kind == "section":
        return {"value": LINK + "section"}
    if kind == "tilt":
        return {}
    if kind == "clump":
        return {"levels": [{"size": float(lg["clump_size"]), "tightness": 0.5, "profile": None}],
                "blend": config.CLUMP_BLEND_NEW, "stray_amount": 1.0, "stray_rate": 0.0,
                "preserve_length": True, "crossover": 0.0}
    if kind == "length":
        return {"mode": "multiply", "method": "cut", "value": 1.0,
                "random_min": 1.0, "random_max": 1.0, "cull_below_cm": 0.0, "per": "strand"}
    if kind == "frizz":
        return {"amplitude": float(lg["frizz_amp"]), "frequency": float(lg["frizz_freq"]),
                "random_frequency": 0.0, "tip_bias": 1.0, "value": 1.0, "per": "strand"}
    if kind == "curl":
        return {"radius_cm": 0.5, "turns_per_cm": config.CURL_TARGET_TURNS_PER_CM, "direction": "strand",
                "axis": [0.0, 1.0, 0.0], "phase_random": 0.0, "radius_ramp": None, "turns_ramp": None}
    if kind == "kink":
        return {"amplitude_cm": 0.25, "frequency_x": 0.6, "frequency_y": 0.9, "limit_frequency": True}
    if kind == "bend":
        return {"angle_deg": 30.0, "axis": "down", "start": 0.0, "stiffness": None}
    raise ValueError(f"effect kind {kind!r}")


PARAM_KEYS: dict[str, tuple[str, ...]] = {k: tuple(default_params(k)) for k in config.EFFECT_KINDS}
LENGTH_MODES = ("multiply", "set", "add", "subtract")
LENGTH_METHODS = ("cut", "scale")
CURL_DIRECTIONS = ("strand", "axis")
# Length's and Frizz's random draw (t251): each strand its own, or one a clump (its finest level), so a clump's strands
# end at one length and wave as one body, as SideFX's Guide Process on child guides then Hair Clump
PER_CHOICES = ("strand", "clump")
BEND_AXES = ("down", "lock_width", "lock_thick", "random")
# the settings an effect reads, by kind and param: the lock's section shape only (schema 20)
LINKS: dict[tuple[str, str], str] = {("section", "value"): "section"}


def clean_params(kind: str, raw, base: bool = False) -> dict:
    """`_clean_params`, then every number with a range inside it (`limits`; W8: a stored value that would hang the
    cook is brought back)."""
    return limits.clamp_params(kind, _clean_params(kind, raw, base))


def _clean_params(kind: str, raw, base: bool = False) -> dict:
    """A stored effect's parameters cleaned to its kind's: garbage values take the default. Unknown keys are refused
    before this, by `unknown_params`."""
    d = default_params(kind, base)
    raw = raw if isinstance(raw, dict) else {}
    if kind == "section":
        return {"value": LINK + "section"}
    if kind == "tilt":
        return {}
    if kind == "clump":
        size0 = d["levels"][0]["size"]
        levels = raw.get("levels")
        lv = [_level(x, size0) for x in levels] if isinstance(levels, (list, tuple)) else []
        lo, hi = config.EFFECT_CLUMP_LEVELS
        lv = lv[:hi] if len(lv) >= lo else d["levels"]
        return {"levels": lv, "blend": _num(raw.get("blend"), 1.0, 0.0, 1.0),
                "stray_amount": _num(raw.get("stray_amount"), 1.0, 0.0, 1.0),
                "stray_rate": _num(raw.get("stray_rate"), 0.0, 0.0, 1.0),
                "preserve_length": _bool(raw.get("preserve_length"), True),
                "crossover": _num(raw.get("crossover"), 0.0, 0.0, 1.0)}
    if kind == "length":
        lo = _num(raw.get("random_min"), 1.0, 0.0)
        hi = _num(raw.get("random_max"), 1.0, 0.0)
        return {"mode": _choice(raw.get("mode"), LENGTH_MODES, "multiply"),
                "method": _choice(raw.get("method"), LENGTH_METHODS, "cut"),
                "value": _num(raw.get("value"), 1.0, 0.0),
                "random_min": min(lo, hi), "random_max": max(lo, hi),
                "cull_below_cm": _num(raw.get("cull_below_cm"), 0.0, 0.0),
                "per": _choice(raw.get("per"), PER_CHOICES, "strand")}
    if kind == "frizz":
        return {"amplitude": _num(raw.get("amplitude"), d["amplitude"], 0.0),
                "frequency": _num(raw.get("frequency"), d["frequency"], 0.0),
                "random_frequency": _num(raw.get("random_frequency"), 0.0, 0.0, 1.0),
                "tip_bias": _num(raw.get("tip_bias"), 1.0, 0.0, 4.0),
                "value": _num(raw.get("value"), 1.0, 0.0, 1.0),
                "per": _choice(raw.get("per"), PER_CHOICES, "strand")}
    if kind == "curl":
        axis = raw.get("axis")
        try:
            ax = [float(c) for c in axis] if isinstance(axis, (list, tuple)) and len(axis) == 3 else None
        except (TypeError, ValueError):
            ax = None
        if ax is None or not all(math.isfinite(c) for c in ax) or math.hypot(*ax) < 1e-9:
            ax = list(d["axis"])
        else:
            n = math.hypot(*ax)
            ax = [c / n for c in ax]
        return {"radius_cm": _num(raw.get("radius_cm"), d["radius_cm"], 0.0),
                "turns_per_cm": _num(raw.get("turns_per_cm"), d["turns_per_cm"], 0.0),
                "direction": _choice(raw.get("direction"), CURL_DIRECTIONS, "strand"), "axis": ax,
                "phase_random": _num(raw.get("phase_random"), 0.0, 0.0, 1.0),
                "radius_ramp": clean_ramp(raw.get("radius_ramp")), "turns_ramp": clean_ramp(raw.get("turns_ramp"))}
    if kind == "kink":
        return {"amplitude_cm": _num(raw.get("amplitude_cm"), d["amplitude_cm"], 0.0),
                "frequency_x": _num(raw.get("frequency_x"), d["frequency_x"], 0.0),
                "frequency_y": _num(raw.get("frequency_y"), d["frequency_y"], 0.0),
                "limit_frequency": _bool(raw.get("limit_frequency"), True)}
    if kind == "bend":
        return {"angle_deg": _num(raw.get("angle_deg"), d["angle_deg"], -180.0, 180.0),
                "axis": _choice(raw.get("axis"), BEND_AXES, "down"),
                "start": _num(raw.get("start"), 0.0, 0.0, 1.0), "stiffness": clean_ramp(raw.get("stiffness"))}
    raise ValueError(f"effect kind {kind!r}")


# ---------------------------------------------------------------------------------------------------------------------
# the effect record
# ---------------------------------------------------------------------------------------------------------------------

# fields of a stored effect. `solo` (a view state, plan section 3) and `mask` (the plan's first sketch: the mask is the
# MaskLayer rows naming the effect as `parent`) are known and ignored; anything else is a newer build's: refused
EFFECT_FIELDS = ("id", "kind", "name", "on", "base", "opacity", "amount", "variation", "seed", "scope", "group",
                 "locks", "ramp", "field", "params", "on_top", "classic")
EFFECT_IGNORED = ("solo", "mask")


@dataclass
class Effect:
    """One row of the stack (plan section 5). Order = place in `GroomData.effects`, bottom (first applied) first.
    `base`: one of config.EFFECT_BASE_KINDS with its fixed id (config.EFFECT_BASE_IDS), never removed; `params` hold
    "setting:<key>" links to the lock's resolved setting where Q3 / Q10 say so. Influence (Q5 A, multiplied):
    `scope` / `group` / `locks` (config.MASK_SCOPES, as a density layer's owner), the painted mask (MaskLayer rows of
    config.EFFECT_MASK_KINDS with `parent` = this id; none = 1 everywhere), `ramp` along the strand, `field` (Q4: no
    field in v0.3; the slot is kept), `amount` (share of strands, a random pick per strand and `seed`), `opacity`.
    `variation`: random spread of the strength per strand. The Lock tilt row (kind "tilt") is always on and carries
    no influence.
    `on_top` (schema 20): off, the effect replaces one of its kind lying higher up (All locks < group < lock) on the
    locks it takes (`running`); on, both run. `classic`: a Length converted from a base one of schema 19, which keeps that
    arithmetic (v0.2b's cut), so an old groom keeps its hair."""
    id: int
    kind: str
    name: str = ""
    on: bool = True
    base: bool = False
    opacity: float = 1.0
    amount: float = 1.0
    variation: float = 0.0
    seed: int = 0
    scope: str = "all"
    group: str = ""
    locks: list[int] = _field(default_factory=list)
    ramp: dict | None = None
    field: dict | None = None
    params: dict = _field(default_factory=dict)
    on_top: bool = False
    classic: bool = False

    @property
    def level(self) -> int:
        """How specific the row it lies on is: 0 All locks, 1 a group, 2 locks."""
        return LEVELS.get(self.scope, 0)

    def owner(self) -> tuple:
        """The row (or rows) it lies on as one value: ("all",), ("group", id), ("locks", (ids))."""
        if self.scope == "group":
            return ("group", self.group)
        if self.scope == "locks":
            return ("locks", tuple(self.locks))
        return ("all",)

    def applies(self, lock_id: int, group_id: str) -> bool:
        """The lock is in the effect's scope (whatever `on` says)."""
        if self.scope == "group":
            return group_id == self.group
        if self.scope == "locks":
            return lock_id in self.locks
        return True

    def links(self) -> dict[str, str]:
        """{param: setting key} of the params that read the lock's settings."""
        return {k: v[len(LINK):] for k, v in self.params.items() if isinstance(v, str) and v.startswith(LINK)}


def base_effect(kind: str, legacy: dict | None = None) -> Effect:
    return Effect(id=config.EFFECT_BASE_IDS[kind], kind=kind, name=config.EFFECT_LABELS[kind], base=True,
                  params=default_params(kind, True, legacy))


LEVELS: dict[str, int] = {"all": 0, "group": 1, "locks": 2}


def running(effects, lock_id: int, group_id: str) -> list[Effect]:
    """The effects of `effects` (bottom first) that are on and lie on a row the lock is under, without the replaced ones:
    of the plain effects of one kind only those on the lowest row run (its lock, else its group, else All locks), the
    ones above them are replaced there. An effect with `on_top` always runs and replaces nothing. One that is off does
    not count; one whose numbers do nothing does (a Clump of 0 on a lock is how that lock gets none)."""
    here = [e for e in effects if e.on and e.applies(lock_id, group_id)]
    low: dict[str, int] = {}
    for e in here:
        if not e.base and not e.on_top:
            low[e.kind] = max(low.get(e.kind, 0), e.level)
    return [e for e in here if e.base or e.on_top or e.level == low[e.kind]]


def base_stack(legacy: dict | None = None) -> list[Effect]:
    """The stack of a new groom: no effect, only the lock's own shape (Section shape at the bottom, Q12, Lock tilt)."""
    return [base_effect(k, legacy) for k in config.EFFECT_BASE_ORDER]


class NewerEffect(ValueError):
    """A stored effect of a kind or with a field this build does not know (a newer build's): refused, never dropped."""


def unknown_fields(raw: dict) -> list[str]:
    """Fields of a stored effect (and of its params) this build does not know."""
    out = [f"{k}" for k in raw if k not in EFFECT_FIELDS and k not in EFFECT_IGNORED]
    kind = raw.get("kind")
    params = raw.get("params")
    if isinstance(kind, str) and kind in PARAM_KEYS and isinstance(params, dict):
        out += [f"params.{k}" for k in params if k not in PARAM_KEYS[kind]]
    return out


def check_known(raw_effects) -> None:
    """Refuse (NewerEffect) a stored stack holding a kind or a field this build does not know (plan section 5).
    Garbage that is no newer build's (an effect that is not a dict, no kind or one that is not text) is left to
    `clean_effects`, which drops it."""
    if not isinstance(raw_effects, (list, tuple)):
        return
    for e in raw_effects:
        if not isinstance(e, dict):
            continue
        kind = e.get("kind")
        if not isinstance(kind, str):
            continue                    # no kind: garbage, not a newer build's effect
        if kind not in config.EFFECT_KINDS:
            raise NewerEffect(f"effect kind {kind!r} is not known to this tool; update MonoFX Suite")
        bad = unknown_fields(e)
        if bad:
            raise NewerEffect(f"effect fields {', '.join(bad)} are not known to this tool; update MonoFX Suite")


def clean_locks(raw) -> list[int]:
    if not isinstance(raw, (list, tuple)):
        return []
    return sorted({int(i) for i in raw if isinstance(i, int) and not isinstance(i, bool)})


def clean_effect(raw) -> Effect | None:
    """One stored effect, cleaned; None when it cannot be one (not a dict, no whole-number id, an unknown kind)."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get("kind")
    eid = _int(raw.get("id"), -1)
    if not isinstance(kind, str) or kind not in config.EFFECT_KINDS or eid < 0:
        return None
    base = kind in config.EFFECT_BASE_KINDS and (raw.get("base") is True or kind in ("section", "tilt"))
    if base:
        eid = config.EFFECT_BASE_IDS[kind]
    name = raw.get("name")
    fld = raw.get("field")
    try:
        fld = json.loads(json.dumps(fld)) if isinstance(fld, dict) else None   # kept as plain JSON, unread in v0.3
    except (TypeError, ValueError):
        fld = None
    e = Effect(id=eid, kind=kind, name=name if isinstance(name, str) and name.strip() else config.EFFECT_LABELS[kind],
               on=_bool(raw.get("on"), True), base=base,
               opacity=_num(raw.get("opacity"), 1.0, 0.0, 1.0), amount=_num(raw.get("amount"), 1.0, 0.0, 1.0),
               variation=_num(raw.get("variation"), 0.0, 0.0, 1.0),
               seed=_int(raw.get("seed"), 0, 0, config.EFFECT_SEED_MAX),
               scope=_choice(raw.get("scope"), config.MASK_SCOPES, "all"),
               group=raw.get("group") if isinstance(raw.get("group"), str) else "",
               locks=clean_locks(raw.get("locks")), ramp=clean_ramp(raw.get("ramp")), field=fld,
               params=clean_params(kind, raw.get("params"), base),
               on_top=not base and _bool(raw.get("on_top"), False),
               classic=kind == "length" and _bool(raw.get("classic"), False))
    return tidy(e)


def tidy(e: Effect) -> Effect:
    """What an effect's kind allows: the Lock tilt row is on and full, with no influence; scope fields that the scope
    does not use are cleared."""
    if e.kind == "tilt":
        e.on, e.opacity, e.amount, e.variation, e.seed = True, 1.0, 1.0, 0.0, 0
        e.scope, e.group, e.locks, e.ramp, e.field = "all", "", [], None, None
    if e.scope != "group":
        e.group = ""
    if e.scope != "locks":
        e.locks = []
    return e


def normalize_effects(effects: list[Effect], legacy: dict | None = None) -> list[Effect]:
    """The stack in its one form: one effect of each base kind (made at its default place when missing; a second
    one of a kind is dropped, so is a non-base Section shape or Lock tilt), Section shape at the bottom (Q12), ids
    unique (a later duplicate is dropped)."""
    seen_ids: set[int] = set()
    seen_base: set[str] = set()
    out: list[Effect] = []
    for e in effects:
        if e.kind in ("section", "tilt") and not e.base:
            continue
        if e.base and e.kind in seen_base:
            continue
        if not e.base and e.id in config.EFFECT_BASE_IDS.values():
            continue
        if e.id in seen_ids:
            continue
        seen_ids.add(e.id)
        if e.base:
            seen_base.add(e.kind)
        out.append(e)
    for i, kind in enumerate(config.EFFECT_BASE_ORDER):
        if kind not in seen_base:
            # at its default place among the base effects already there
            before = [b for b in config.EFFECT_BASE_ORDER[:i] if b in seen_base or b == "section"]
            at = 0
            for j, e in enumerate(out):
                if e.base and e.kind in before:
                    at = j + 1
            out.insert(at, base_effect(kind, legacy))
            seen_base.add(kind)
    section = next(e for e in out if e.kind == "section")
    return [section] + [e for e in out if e is not section]


def clean_effects(raw, legacy: dict | None = None) -> list[Effect]:
    """A stored stack, cleaned and normalised. Not a list: the base stack."""
    rows = raw if isinstance(raw, (list, tuple)) else []
    return normalize_effects([e for e in (clean_effect(r) for r in rows) if e is not None], legacy)


# ---------------------------------------------------------------------------------------------------------------------
# a lock's stack: links resolved, what reaches it, its key digest (S3)
# ---------------------------------------------------------------------------------------------------------------------

def resolved_params(effect: Effect, settings: dict, section: dict | None = None) -> dict:
    """The effect's params for one lock: each "setting:<key>" replaced by the lock's resolved setting (`settings`,
    GroomData.resolve; `section`, GroomData.resolve_section)."""
    out = copy.deepcopy(effect.params)
    for name, key in effect.links().items():
        out[name] = copy.deepcopy(section if key == "section" else settings[key])
    return out


@dataclass
class LockEffect:
    """One effect as it acts on one lock: what the network runs (B2) and what goes in the lock's key."""
    id: int
    kind: str
    params: dict
    opacity: float
    amount: float
    variation: float
    seed: int
    ramp: dict | None
    field: dict | None
    masked: bool        # it has mask rows: its layer is read per strand root, and over the lock's region for the key
    classic: bool = False

    def digest(self) -> str:
        """Its part of the lock's key (S3 rule 3): kind, params as resolved, opacity, ramp, amount / variation /
        seed, field. Not its name, solo, Show influence or scope (scope only decides whether the lock has a part)."""
        # `per` strand (t251) is the draw every older key was made with: left out, so those keys stay as they were
        params = {k: v for k, v in self.params.items() if not (k == "per" and v == "strand")}
        keyed = {"kind": self.kind, "params": params, "opacity": self.opacity, "amount": self.amount,
                 "variation": self.variation, "seed": self.seed, "ramp": self.ramp, "field": self.field}
        if self.classic:
            keyed["classic"] = True
        text = json.dumps(keyed, sort_keys=True, separators=(",", ":"))
        return hashlib.blake2b(text.encode(), digest_size=8).hexdigest()


def runs_on(effect: Effect, lock_id: int, group_id: str, tilted: bool, section: dict | None,
            drawn: bool, solo=()) -> bool:
    """The effect does something to the lock, from the data alone (S3 rule 2 without the layer): on, opacity and
    amount over 0, its scope takes the lock, and while any effect is soloed it is one of them (Lock tilt always runs:
    it is the lock's edit). Lock tilt only on a tilted lock; Section shape only where the resolved section moves
    strands: a drawn lock, or a mesh lock with Override mesh (2b), and a shape other than today's."""
    if effect.kind == "tilt":
        return tilted
    if solo and effect.id not in solo:
        return False
    if not effect.on or effect.opacity <= 0.0 or effect.amount <= 0.0 or not effect.applies(lock_id, group_id):
        return False
    if effect.kind == "section":
        return not section_is_auto(section) and (drawn or bool(section and section.get("override_mesh")))
    return True


def lock_key(parts: list[tuple[int, str, str]]) -> str:
    """The effects' part of a lock's key: "" when no effect reaches it (its key stays today's, S3 rule 1), else a
    digest of (effect digest, layer digest) in stack order (rule 4: the relative order of what reaches the lock)."""
    if not parts:
        return ""
    text = "|".join(f"{d}:{layer}" for _, d, layer in parts)
    return hashlib.blake2b(text.encode(), digest_size=8).hexdigest()


def reaching(stack: list[LockEffect], layer_digests: dict | None = None) -> list[tuple[int, str, str]]:
    """[(id, effect digest, layer digest)] of the effects in a lock's stack that reach it. `layer_digests`: per masked
    effect id the digest of its layer (mask stack x opacity, float32) over the lock's region points, "" when it is
    0 on every one of them (that effect does not reach the lock, S3 rule 2). An unmasked effect's layer is 1: "1".
    A masked effect missing from `layer_digests` raises KeyError (the caller has to look)."""
    out = []
    for e in stack:
        if e.masked:
            layer = (layer_digests or {})[e.id]
            if not layer:
                continue
        else:
            layer = "1"
        out.append((e.id, e.digest(), layer))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Curl and Kink: points (S2, Q16 B)
# ---------------------------------------------------------------------------------------------------------------------

def curl_turns_max(params: dict) -> float:
    """The densest turns per cm a Curl asks anywhere along the strand (its turns ramp's largest value x turns)."""
    t = float(params.get("turns_per_cm", 0.0))
    ramp = params.get("turns_ramp")
    return t * max(v for _, v in ramp_pairs(ramp)) if ramp else t     # a spline goes past its points


def curl_segments(length_cm: float, turns_per_cm: float, segments: int,
                  per_turn: int = config.CURL_POINTS_PER_TURN, cap: int = config.CURL_POINTS_CAP) -> tuple[int, bool]:
    """(segments, capped) of a strand a Curl reaches (S2's rule): ceil(length x turns x per_turn) when it has fewer,
    its own count otherwise; at most cap - 1 segments (cap points), and `capped` says the rule asked for more (the
    curl is then angular: reported, never silent). A strand the curl does not reach keeps its points (caller)."""
    seg = max(1, int(segments))
    if not (length_cm > 0 and turns_per_cm > 0) or not math.isfinite(length_cm * turns_per_cm):
        return seg, False
    need = int(math.ceil(length_cm * turns_per_cm * per_turn - 1e-9))
    capped = need > cap - 1 and seg < need
    return max(seg, min(need, cap - 1)), capped


def curl_points_ratio(lengths_cm, segments, turns_per_cm: float, per_turn: int = config.CURL_POINTS_PER_TURN,
                      cap: int = config.CURL_POINTS_CAP) -> float:
    """Points after the curl over points before, over strands of `lengths_cm` with `segments` each (all reached):
    the panel's cost bar (Q16 B: 3x at 0.16 turns / cm on Helen is the target, a tick on the bar)."""
    before = after = 0
    for L, s in zip(lengths_cm, segments):
        n, _ = curl_segments(float(L), turns_per_cm, int(s), per_turn, cap)
        before += int(s) + 1
        after += n + 1
    return after / before if before else 1.0


def curl_over_target(turns_per_cm: float) -> bool:
    """Denser than the turn density the cook targets are stated at (Q16 B): the panel says so in amber; nothing is
    refused."""
    return turns_per_cm > config.CURL_TARGET_TURNS_PER_CM + 1e-12


def kink_frequency(frequency_cm: float, segment_cm: float, limit: bool = True) -> float:
    """The frequency (per cm) Kink uses: limited to what the strand's points carry (1 / (KINK_POINTS_PER_PERIOD x
    segment)) unless `limit` is off (S2: Guide Process Frizz's Limit Frequency, on by default)."""
    f = max(0.0, float(frequency_cm))
    if not limit or not segment_cm > 0:
        return f
    return min(f, 1.0 / (config.KINK_POINTS_PER_PERIOD * float(segment_cm)))


def kink_frequency_judged(frequency_cm: float, segment_cm: float) -> bool:
    """grooming-check judges Kink's frequency only where a noise period has KINK_JUDGED_POINTS points or more."""
    return frequency_cm > 0 and segment_cm > 0 and 1.0 / (frequency_cm * segment_cm) >= config.KINK_JUDGED_POINTS


def kink_noise_scale(amplitude_cm: float) -> float:
    """What Houdini's noise() is multiplied by so the per-strand p95 offset is the amplitude set (S2: x 2.18)."""
    return float(amplitude_cm) * config.KINK_NOISE_GAIN


def clump_level_warns(size_cm: float, density_per_cm2: float) -> bool:
    """A clump level smaller than CLUMP_LEVEL_MIN_SPACINGS x the strand spacing is mostly single strands (S2)."""
    if not density_per_cm2 > 0:
        return False
    return float(size_cm) < config.CLUMP_LEVEL_MIN_SPACINGS / math.sqrt(float(density_per_cm2))


# ---- what a setter cleaned (t113 nit 1: a number is never changed silently) ----

_GONE = object()


def _show(v) -> str:
    if v is _GONE:
        return "(dropped)"
    if isinstance(v, bool) or v is None:
        return str(v)
    if isinstance(v, (int, float)):
        return f"{float(v):g}" if math.isfinite(float(v)) else str(float(v))
    if isinstance(v, (list, tuple)):
        return f"{len(v)} item{'s' if len(v) != 1 else ''}"
    return repr(v)


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _diff(asked, stored, path: str, out: list[str]) -> None:
    if isinstance(asked, dict):
        if isinstance(stored, dict):
            for k, v in asked.items():
                _diff(v, stored.get(k, _GONE), f"{path}/{k}" if path else str(k), out)
            return
    elif isinstance(asked, (list, tuple)):
        if isinstance(stored, (list, tuple)) and len(stored) == len(asked):
            for i, (v, w) in enumerate(zip(asked, stored)):
                _diff(v, w, f"{path}/{i}", out)
            return
    elif _is_num(asked) and (_is_num(stored) or isinstance(stored, bool)):
        a, b = float(asked), float(stored)
        if math.isfinite(a) and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12):
            return
    elif asked == stored:
        return
    out.append(f"{path} {_show(asked)} -> {_show(stored)}")


def cleaned_fields(asked: dict, stored: dict) -> list[str]:
    """What of `asked` (fields given to a setter: nested dicts and lists, e.g. params / levels / ramp keys) was stored
    as something else after cleaning: ["params/radius_cm -2 -> 0", "params/turns_per_cm nan -> 0.16", ...]. Numbers
    equal within 1e-9 count as kept."""
    out: list[str] = []
    _diff(asked, stored, "", out)
    return out


class SetResult:
    """A setter's answer: truthy when something changed (as the bool it replaces), with `cleaned`, the asked values
    that were stored as something else (`cleaned_fields`)."""

    __slots__ = ("changed", "cleaned")

    def __init__(self, changed: bool, cleaned=()) -> None:
        self.changed = bool(changed)
        self.cleaned = list(cleaned)

    def __bool__(self) -> bool:
        return self.changed

    def __eq__(self, other) -> bool:
        if isinstance(other, SetResult):
            return (self.changed, self.cleaned) == (other.changed, other.cleaned)
        return self.changed == other

    def __hash__(self) -> int:
        return hash(self.changed)

    def __repr__(self) -> str:
        return f"SetResult({self.changed}, cleaned={self.cleaned!r})"


class NewId(int):
    """A new item's id (an int, as before) with `cleaned`: the asked values stored as something else."""

    cleaned: list[str]

    def __new__(cls, value: int, cleaned=()):
        obj = int.__new__(cls, value)
        obj.cleaned = list(cleaned)
        return obj


def cleaned_note(cleaned) -> str:
    """The result line's part: "kept as: radius cm -2 -> 0, ..." or ""."""
    if not cleaned:
        return ""
    words = [c.replace("params/", "").replace("_", " ") for c in cleaned]
    return "cleaned: " + ", ".join(words[:4]) + (f" (+{len(words) - 4} more)" if len(words) > 4 else "")


__all__ = [
    "cleaned_fields", "SetResult", "NewId", "cleaned_note",
    "Effect", "LEVELS", "running", "LockEffect", "NewerEffect", "base_effect", "base_stack", "clean_effect", "clean_effects",
    "normalize_effects", "check_known", "unknown_fields", "clean_params", "default_params", "clean_ramp", "ramp_at",
    "influence", "clean_key", "clean_section", "section_auto", "section_is_auto", "section_refs", "outline_problem",
    "star_shaped", "table", "box_table", "key_table", "section_tables", "table_at", "r_at", "area", "cum_area",
    "polar_rank", "area_map", "scaled_table", "outer_envelope", "resolved_params", "runs_on", "reaching", "lock_key",
    "curl_turns_max", "curl_segments", "curl_points_ratio", "curl_over_target", "kink_frequency",
    "kink_frequency_judged", "kink_noise_scale", "clump_level_warns",
]
