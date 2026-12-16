"""A strand's width (2026-12-16, the user: "ramp thickness như hairgen"): one number, Thickness (`strand_thickness`, mm),
times one ramp from root (0) to tip (1) (`strand_ramp`), each inherited All locks > group > lock by itself, the ramp whole.

Neither set: the node's Strand width thinned to 0 by Hair Generate, byte for byte what hairgen wrote. Only Thickness
set: that number under hairgen's own taper (its width read back). A ramp set: Thickness (or the node's width) x the ramp
at the point's share of the strand, by point number, as hairgen tapers.

`migrate` turns schema 20's Strand root / Strand tip into the two, each level's shape kept. Pure Python: the panel, the
tests and the VEX (`flat_taper`) use the numbers here."""
from __future__ import annotations

import copy
import math

from tools.fx.grooming import config, effects, limits

NUMBER = "strand_thickness"
RAMP = "strand_ramp"
RAMP_LABEL = "Thickness ramp"
TAPER_NAME = "Taper to a point"
# Hair Generate 22's own taper, measured on Helen (nine strand lengths, 33-48 points): these keys lie within 0.0096 of it
TAPER = ((0.0, 1.0), (0.485, 0.994), (0.628, 0.94), (0.743, 0.861), (0.825, 0.739), (0.897, 0.565), (0.953, 0.314),
         (1.0, 0.0))
# the hand groom of Helen (char_Helen_groom v006, Hair_Back: medians of 37 points, mm / 0.1), within 0.0148
THICK_MIDDLE = ((0.0, 0.5), (0.019, 0.845), (0.087, 0.998), (0.586, 0.974), (0.75, 0.865), (0.875, 0.685),
                (0.946, 0.425), (1.0, 0.1))
PRESETS: dict[str, tuple] = {TAPER_NAME: TAPER, "Thick middle": THICK_MIDDLE, "Even": ((0.0, 1.0), (1.0, 1.0))}
PRESET_TIPS = {
    TAPER_NAME: "Full from the root to the middle, then thinner to a point: Hair Generate's own taper",
    "Thick middle": "Half at the root, full from a tenth of the strand to past its middle, a tenth at the tip (measured"
                    " on Helen's hand groom)",
    "Even": "The same thickness from root to tip"}


def _ramp(keys) -> dict:
    return {"unit": "share", "keys": [[float(u), float(v)] for u, v in keys]}


def preset(name: str) -> dict:
    return _ramp(PRESETS[name])


def clean(raw) -> dict | None:
    """A ramp along the strand (`effects.clean_ramp`, shares only); anything else None."""
    ramp = effects.clean_ramp(raw)
    return ramp if ramp is not None and ramp["unit"] == "share" else None


def same(a, b, eps: float = 1e-6) -> bool:
    a, b = clean(a), clean(b)
    if a is None or b is None:
        return a is b
    return len(a["keys"]) == len(b["keys"]) and all(
        abs(x - y) <= eps for k, m in zip(a["keys"], b["keys"]) for x, y in zip(k, m))


def preset_of(ramp) -> str | None:
    return next((n for n in PRESETS if ramp is not None and same(ramp, preset(n))), None)


def to_flat(ramp) -> list[float]:
    """What the network reads: u, v of each key; [] for none."""
    r = clean(ramp)
    return [] if r is None else [x for k in r["keys"] for x in k]


def flat_taper() -> str:
    """The taper's keys as a VEX array's numbers: what stands in for hairgen's where the node's Strand width is 0."""
    return ", ".join(repr(float(x)) for k in TAPER for x in k)


# ---- schema 20 -> 21 --------------------------------------------------------------------------------------------------
OLD_ROOT, OLD_TIP = "strand_root", "strand_tip"


def _num(d: dict, key: str) -> float | None:
    v = d.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return limits.SETTINGS[NUMBER].clamp(float(v))


def _form(root: float | None, tip: float, node_mm: float) -> tuple[float | None, dict | None]:
    """(Thickness, ramp) of a strand `root` mm thick at its root (None: the node's), `tip` at its tip, following
    hairgen's taper between them. No number: the node's; no ramp: hairgen's taper."""
    a = node_mm if root is None else root
    if tip <= 0:
        return root, None
    top = max(a, tip)
    ramp = _ramp((u, round((tip + (a - tip) * f) / top, 5)) for u, f in (TAPER if a != tip else PRESETS["Even"]))
    return (None if root is None and tip <= a else top), ramp


def migrate(raw: dict, node_mm: float = 0.1) -> dict:
    """`raw` (schema 20) with every level's Strand root / Strand tip as a Thickness and a ramp: each level that set one of
    them keeps what a lock there got from both, whatever the levels above give. `node_mm`: the node's Strand width."""
    levels = [raw.get("defaults")] + [r.get("overrides") for k in ("groups", "locks", "orphans")
                                      for r in (raw.get(k) if isinstance(raw.get(k), (list, tuple)) else ())
                                      if isinstance(r, dict)]
    if not any(isinstance(d, dict) and (OLD_ROOT in d or OLD_TIP in d) for d in levels):
        return raw
    raw = copy.deepcopy(raw)

    def level(d, old, new):
        """Rewrites one level; (its resolved root / tip, its resolved Thickness / ramp)."""
        if not isinstance(d, dict):
            return old, new
        root, tip = _num(d, OLD_ROOT), _num(d, OLD_TIP)
        d.pop(OLD_ROOT, None)
        d.pop(OLD_TIP, None)
        if root is None and tip is None:
            return old, new
        now = (old[0] if root is None else root, old[1] if tip is None else tip)
        number, ramp = _form(*now, node_mm)
        if root is not None or number != new[0]:
            d[NUMBER] = node_mm if number is None else number
        if (ramp is not None and (tip is not None or not same(ramp, new[1]))) or (ramp is None and new[1] is not None):
            d[RAMP] = ramp or preset(TAPER_NAME)
        return now, (d.get(NUMBER, new[0]), d.get(RAMP, new[1]))

    top = level(raw.get("defaults"), (None, 0.0), (None, None))
    of = {}
    for g in raw.get("groups") or ():
        if isinstance(g, dict):
            of[g.get("id")] = level(g.get("overrides"), *top)
    for k in ("locks", "orphans"):
        for r in raw.get(k) or ():
            if isinstance(r, dict):
                level(r.get("overrides"), *of.get(r.get("group"), top))
    return raw


__all__ = ["NUMBER", "RAMP", "RAMP_LABEL", "TAPER", "TAPER_NAME", "PRESETS", "PRESET_TIPS", "preset", "preset_of", "clean",
           "same", "to_flat", "flat_taper", "migrate"]
