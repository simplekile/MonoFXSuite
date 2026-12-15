"""The hard range of every number MONO Grooming takes, in one place (W8 finding F2). Pure: no Qt, no Houdini.

A slider's span is its SOFT range: typing past it is allowed. Past the HARD range here the value is CLAMPED to the
nearest end, as a Houdini parm with a strict range does, and the panel's message line says so (never a dialog).
The same rule for a typed number, a result of math and, below the panel, for stored data: a script or an old scene
cannot write a value outside it (`model`, `grooming_adapter.write_data`), and the cook is held to
STRANDS_PER_LOCK_MAX / STRANDS_PER_GROOM_MAX whatever the numbers add up to (`held_factors`).

Real grooms the ends are chosen against: Helen (61 locks, 12.6-89.6 cm, 150 /cm², 116 k strands; the painted crown
of the approved v006 reaches 5,104 /cm²), the drawn lock of spike t76 (2 x 0.6 cm)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from tools.fx.grooming import config, numfield


@dataclass(frozen=True)
class Limit:
    """One hard range, in the units the PANEL shows. `why` is the reason for its ends."""

    lo: float
    hi: float
    unit: str = ""
    why: str = ""

    def contains(self, value: float) -> bool:
        return self.lo <= value <= self.hi

    def clamp(self, value: float) -> float:
        return min(self.hi, max(self.lo, float(value)))

    def span(self) -> str:
        """"0 to 10000 /cm²", "-180 to 180°", "0 to 100%"."""
        unit = self.unit if self.unit in ("", "%", "°") else " " + self.unit
        return f"{numfield.text(self.lo)} to {numfield.text(self.hi)}{unit}"


def said(limit: Limit, label: str, typed: float, stored: float | None = None) -> str:
    """The message line when `typed` (shown units) was outside `limit` and `stored` was kept instead."""
    stored = limit.clamp(typed) if stored is None else stored
    return f"{label} is {limit.span()}: {numfield.text(typed)} set to {numfield.text(stored)}"


def clamped(limit: Limit | None, label: str, value: float) -> tuple[float, str]:
    """(the value to store, what to say: "" when `value` was inside). Shown units."""
    if limit is None or limit.contains(value):
        return float(value), ""
    out = limit.clamp(value)
    return out, said(limit, label, value, out)


# ---------------------------------------------------------------------------------------------------------------------
# Lock settings (model.SETTING_KEYS), in the panel's units (twist: degrees; stored in radians)
# ---------------------------------------------------------------------------------------------------------------------
_UNIT_SHARE = Limit(0.0, 1.0, why="a share; the network blends by it")
SETTINGS: dict[str, Limit] = {
    "density": Limit(0.0, config.MASK_DENSITY_MAX, "/cm²",
                     "negative is meaningless (0: no hair); the densest ever painted is Helen's crown, 5,104 /cm²; "
                     "a lock is held to STRANDS_PER_LOCK_MAX whatever is asked"),
    "width_mult": Limit(0.0, 10.0, why="x the measured width; 10 x a 2 cm fringe lock is already 20 cm"),
    "depth_mult": Limit(0.0, 10.0, why="x the measured depth, as Lock width x"),
    "twist_add": Limit(-3600.0, 3600.0, "°", "ten full turns either way (the slider shows one)"),
    "clump": _UNIT_SHARE,
    "length_mult": Limit(0.0, 5.0, why="x the measured length: 5 x Helen's 89.6 cm lock is 4.5 m, past floor "
                                       "length; each strand's points grow with its length"),
    "frizz": _UNIT_SHARE,
    "root_skin": Limit(0.0, 30.0, "cm", "how much of a floating root is bent to the skin; 30 cm covers any head"),
    "join_limit": _UNIT_SHARE,
    "depth_min": _UNIT_SHARE,
    "root_spread_cm": Limit(0.0, 50.0, "cm", "walked along the skin; 50 cm covers the whole scalp (slider 20)"),
    "overlap_strength": Limit(0.0, config.OVERLAP_STRENGTH_MAX, why="config.OVERLAP_STRENGTH_MAX"),
    "overlap_edge": _UNIT_SHARE,
    "overlap_stack": _UNIT_SHARE,
}
# Length in Set / Add / Subtract is a length, not a multiplier: the effect's Value and, for the base Length, each lock's
# "Length x" setting (which it reads) take this range instead
LENGTH_CM = Limit(0.0, 500.0, "cm", "a strand's length, or what is added or taken off: 5 m is past floor length and "
                                    "~5 x Helen's 89.6 cm lock, as far as Multiply's 5 x reaches")


def setting_limit(key: str, length_mode: str = "multiply") -> Limit | None:
    """A lock setting's hard range; `length_mode`: the base Length effect's mode (`GroomData.length_mode`)."""
    if key == "length_mult" and length_mode != "multiply":
        return LENGTH_CM
    return SETTINGS.get(key)


# stored value x scale = the value the panel shows
SETTING_SCALE: dict[str, float] = {"twist_add": 180.0 / math.pi}


def setting_scale(key: str) -> float:
    return SETTING_SCALE.get(key, 1.0)


def clamp_setting(key: str, stored: float, length_mode: str = "multiply") -> float:
    """A lock setting's stored value inside its hard range (a key without one: as given)."""
    limit = setting_limit(key, length_mode)
    if limit is None:
        return float(stored)
    s = setting_scale(key)
    return limit.clamp(float(stored) * s) / s


# ---------------------------------------------------------------------------------------------------------------------
# Layers, drawn locks, handles, ramps
# ---------------------------------------------------------------------------------------------------------------------
LAYER_DENSITY = SETTINGS["density"]
LAYER_OPACITY = Limit(0.0, 100.0, "%", "none to all of the layer")
LAYER_VALUE = Limit(0.0, 1.0, why="a mask's grey: 0 black, 1 white")
TILT = Limit(-720.0, 720.0, "°", "two full turns of a handle's cross-section either way")
TIP_SHARE = Limit(config.TIP_RANGE[0], config.TIP_RANGE[1], why="config.TIP_RANGE")
SECTION_X = Limit(config.SECTION_RANGE[0], config.SECTION_RANGE[1], why="config.SECTION_RANGE")
DRAWN: dict[str, Limit] = {
    "width_cm": Limit(config.DRAWN_WIDTH_RANGE_CM[0], config.DRAWN_WIDTH_RANGE_CM[1], "cm",
                      "a few strands to 10 cm; at 20 cm one lock takes most of the scalp (config)"),
    "thick_cm": Limit(config.DRAWN_THICK_RANGE_CM[0], config.DRAWN_THICK_RANGE_CM[1], "cm", "as its width"),
    "taper": Limit(0.0, 1.0, why="the share of the width left at the tip"),
}
# a Quick shade colour ramp's key (`shade_ramp.clean_key` holds the same ends)
RAMP_KEY: dict[str, Limit] = {"pos": Limit(0.0, 1.0, why="root to tip"),
                              "mul": Limit(0.0, 3.0, why="shade_ramp.MUL_RANGE")}
SHADE: dict[str, Limit] = {key: Limit(spec[2], spec[3], why="config.SHADE_LOOK, the node's parm range")
                           for key, spec in config.SHADE_LOOK.items() if key != "shade_color"}


# ---------------------------------------------------------------------------------------------------------------------
# Effect parameters, (kind, name) in the panel's units (cm where the slider says cm)
# ---------------------------------------------------------------------------------------------------------------------
_EFFECT_SHARE = Limit(0.0, 1.0, why="a share")
EFFECTS: dict[tuple[str, str], Limit] = {
    ("clump", "size"): Limit(0.0, 200.0, "cm", "past Helen's longest lock (89.6 cm); a level larger than its locks is said "
                                           "by the panel, not refused (t113)"),
    ("clump", "tightness"): _EFFECT_SHARE,
    ("clump", "blend"): _EFFECT_SHARE,
    ("clump", "stray_rate"): _EFFECT_SHARE,
    ("clump", "stray_amount"): _EFFECT_SHARE,
    ("clump", "crossover"): _EFFECT_SHARE,
    ("curl", "radius_cm"): Limit(0.0, 10.0, "cm", "a ringlet 20 cm across"),
    ("curl", "turns_per_cm"): Limit(0.0, 5.0, "/cm", "a turn every 2 mm; points are capped at CURL_POINTS_CAP"),
    ("curl", "phase_random"): _EFFECT_SHARE,
    ("kink", "amplitude_cm"): Limit(0.0, 10.0, "cm", "as Curl's radius"),
    ("kink", "frequency_x"): Limit(0.0, 10.0, "/cm", "a kink every millimetre"),
    ("kink", "frequency_y"): Limit(0.0, 10.0, "/cm", "a kink every millimetre"),
    ("frizz", "amplitude"): Limit(0.0, 10.0, "cm", "size of the waves"),
    ("frizz", "frequency"): Limit(0.0, 200.0, why="waves over one strand; a strand has tens of points"),
    ("frizz", "random_frequency"): _EFFECT_SHARE,
    ("frizz", "tip_bias"): Limit(0.0, 4.0, why="effects.clean_params"),
    ("frizz", "value"): _EFFECT_SHARE,
    ("length", "value"): Limit(0.0, 5.0, why="Multiply's (as the Length x setting); else LENGTH_CM, effect_limit"),
    ("length", "random_min"): Limit(0.0, 5.0, why="as the Length x setting"),
    ("length", "random_max"): Limit(0.0, 5.0, why="as the Length x setting"),
    ("length", "cull_below_cm"): Limit(0.0, 500.0, "cm", "past any strand a Length x of 5 gives (LENGTH_CM)"),
    ("bend", "angle_deg"): Limit(-180.0, 180.0, "°", "half a turn either way"),
    ("bend", "start"): _EFFECT_SHARE,
}
# an effect's own row (Amount, Seed...), the same for every kind
EFFECT_ROW: dict[str, Limit] = {
    "opacity": Limit(0.0, 100.0, "%", "none to all of the effect"),
    "amount": Limit(0.0, 100.0, "%", "a share of the strands"),
    "variation": _EFFECT_SHARE,
    "seed": Limit(0.0, config.EFFECT_SEED_MAX, why="config.EFFECT_SEED_MAX"),
}
# a Section shape key
SECTION_KEY: dict[str, Limit] = {
    "roundness": _EFFECT_SHARE,
    "points": Limit(*config.SECTION_STAR_POINTS_RANGE, why="config.SECTION_STAR_POINTS_RANGE"),
    "inner": Limit(*config.SECTION_STAR_INNER_RANGE, why="config.SECTION_STAR_INNER_RANGE"),
    "aspect": Limit(*config.SECTION_ASPECT_RANGE, why="config.SECTION_ASPECT_RANGE"),
}
BRUSH: dict[str, Limit] = {"radius_cm": Limit(0.05, 50.0, "cm", "grooming_masks.set_brush"),
                           "soft": Limit(0.0, 100.0, "%", "a share of the radius")}
# effect parameters stored in scene units (the panel shows cm = stored x unit_cm)
EFFECT_SCENE_UNITS = (("clump", "size"), ("frizz", "amplitude"))


def clamp_tilt(radians: float) -> float:
    """A handle's tilt (radians) inside TILT (degrees)."""
    deg = math.degrees(radians)
    return radians if TILT.contains(deg) else math.radians(TILT.clamp(deg))


def effect_limit(kind: str, name: str, mode: str | None = None) -> Limit | None:
    """An effect parameter's hard range; `mode`: a Length's (its Value is cm in every mode but Multiply)."""
    if (kind, name) == ("length", "value") and mode not in (None, "multiply"):
        return LENGTH_CM
    return EFFECTS.get((kind, name))


def clamp_params(kind: str, params: dict, unit_cm: float | None = None, mode: str | None = None) -> dict:
    """An effect's params (a clump's levels too) inside their hard ranges; without `unit_cm` the ones stored in
    scene units are left (`clean_params` does not know the node's unit). `mode`: a Length's, for `params` that hold
    only some of them (a setter's)."""
    mode = params.get("mode", mode)

    def one(name, value):
        if unit_cm is None and (kind, name) in EFFECT_SCENE_UNITS:
            return value
        return clamp_effect(kind, name, value, unit_cm or 1.0, mode)

    out = {}
    for name, value in params.items():
        if name == "levels" and isinstance(value, (list, tuple)):
            out[name] = [{k: one(k, v) for k, v in lv.items()} if isinstance(lv, dict) else lv for lv in value]
        else:
            out[name] = one(name, value)
    return out


def clamp_effect(kind: str, name: str, stored, unit_cm: float = 1.0, mode: str | None = None):
    """An effect parameter's stored number inside its hard range; anything else (a link, a choice, a key without a
    range) as given. `unit_cm`: the node's, for the two stored in scene units."""
    limit = effect_limit(kind, name, mode)
    if limit is None or isinstance(stored, bool) or not isinstance(stored, (int, float)) or not math.isfinite(stored):
        return stored
    u = unit_cm if (kind, name) in EFFECT_SCENE_UNITS else 1.0
    if limit.contains(float(stored) * u):
        return stored
    return limit.clamp(float(stored) * u) / u


# ---------------------------------------------------------------------------------------------------------------------
# The cook's own limit
# ---------------------------------------------------------------------------------------------------------------------
STRANDS_PER_LOCK_MAX = 100_000    # ~20 x Helen's biggest lock; ~3.3 M points, what her whole groom has today
STRANDS_PER_GROOM_MAX = 600_000   # ~5 x Helen's whole groom


def _snap(factor: float) -> float:
    """A held factor snaps down to PREVIEW_FACTOR_STEP (0.8^k), as the preview's does: it is in every lock's cache
    key, and an exact cap / asked moved with any density edit."""
    if factor >= 1.0:
        return 1.0
    step = config.PREVIEW_FACTOR_STEP
    return step ** math.ceil(math.log(max(factor, 1e-12)) / math.log(step) - 1e-6)


def held_factors(factors: Sequence[float], asked: Sequence[float],
                 per_lock: float = STRANDS_PER_LOCK_MAX, groom: float = STRANDS_PER_GROOM_MAX) -> list[float]:
    """Strand factors (one a lock, 0..1: preview, drag, full) so that no lock grows more than `per_lock` strands and
    all of them together no more than `groom`. `asked`: each lock's strands at factor 1 (0 for one that grows
    nothing). Factors of a groom inside both limits come back unchanged."""
    out = []
    for f, n in zip(factors, asked):
        if n * f > per_lock:
            f = min(f, _snap(per_lock / n))
        out.append(f)
    total = sum(f * n for f, n in zip(out, asked))
    if total > groom:
        all_of = _snap(groom / total)
        out = [f * all_of for f in out]
    return out


def held_message(held: int) -> str:
    """What the panel adds when `held` locks ask for more strands than the cook grows."""
    if not held:
        return ""
    return (f"; {held} lock{'s' if held > 1 else ''} held to the strand limit "
            f"({STRANDS_PER_LOCK_MAX:,} a lock, {STRANDS_PER_GROOM_MAX:,} a groom)")
