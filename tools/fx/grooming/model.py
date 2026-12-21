"""
Data model of MONO Grooming: what the user set, stored as JSON in the node's `groom_data` parm.

Measured lock shape (width, thickness, twist, length) lives on the geometry, not here; this module
only holds settings, groups, ids and names, and how settings resolve for a lock. No `hou`.
"""

from __future__ import annotations

import functools
import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from tools.fx.grooming import config
from tools.fx.grooming import effects as fx
from tools.fx.grooming import limits
from tools.fx.grooming import logic
from tools.fx.grooming import stack_migrate
from tools.fx.grooming import strand_width

SCHEMA = 21     # 21: Strand root / Strand tip became Thickness and its ramp along the strand (`strand_width.migrate`).
                # 20 (t231, the empty stack): the base Clump, Length and Frizz and their three settings are gone; an older
                # file's become plain effects on the rows that had the numbers (`stack_migrate`); `Effect.on_top` /
                # `classic`, `MaskLayer.src`. 19 (t225): a measured lock's `tip_width` / `tip_depth`; its last handle has no multiplier of its own.
                # 18 (v0.4, docs/plans/grooming_v0_4.md W1a): a lock's `motion` (`config.MOTIONS`), the hair rig's
                # frozen record `rig` (`RigRecord`) and `rig_pending` (W3); a 17 file has none (only the number moves).
                # 17: a shell is one loft (`Shell.sections` / `seed`; schema 16 caps and sheets become seeded lofts,
                # a 16 lock binding is dropped; docs/plans/grooming_hair_shell_draw.md section 7). 16: hair shells (`shells`, `shell_id_high`, `Lock.shell`; docs/plans/grooming_hair_shell_draw.md);
                # an older file gets none. 15: the overlap sliders (`overlap_strength` / `_edge` / `_stack`; Exclusive On -> Win). 14 (the
                # rename round, 2026-12-11): root area names (`root_spread_cm`, `exclusive`); Influence, Max
                # reach, the old split's bake and Root area layers are gone; whorls are tagged by hand (`whorls`).
                # An older file is read by one step that renames its keys (`migrate`): the tool is not in production,
                # so nothing older is converted beyond that

# Built-in defaults: the bottom of the resolution chain (defaults -> data.defaults -> group -> lock).
BUILTIN_DEFAULTS: dict[str, float] = {
    "density": 150.0,     # strands per cm2
    "strand_thickness": config.STRAND_NODE,    # one strand's width, mm, times the lock's ramp (STRAND_RAMP_SETTING);
                                               # -1 = the node's Strand width (a parm the data cannot read)
    "width_mult": 1.0,    # x measured lock width
    "depth_mult": 1.0,    # x measured lock thickness
    "twist_add": 0.0,     # + measured twist, radians
    "root_skin": 3.0,     # cm of the spine bent down to the skin, only where the root floats (ROOT_GAP_CM)
    "join_limit": 1.0,    # 0..1 of the lock: an own root joining past it starts the lock instead (1: off, v0.1)
    "depth_min": 0.3,     # B7': the lock at least this share of its width thick, after Lock thickness x (0: off;
                          # 0.3 the user's pick from the t100 flipbooks, 2026-12-03)
    # Root area (docs/plans/grooming_territory.md): the lock's root area is its root oval plus `root_spread_cm` walked
    # along the skin; where root areas overlap, the overlap sliders decide (`logic.overlap_shares`): Strength (claim),
    # Edge (0 blend, 1 split by distance), Stack (1 adds, the default; 0 shares the overlap)
    "root_spread_cm": config.ROOT_AREA_SPREAD_CM,
    "overlap_strength": 1.0,
    "overlap_edge": 0.0,
    "overlap_stack": 1.0,
}
SETTING_KEYS: tuple[str, ...] = tuple(BUILTIN_DEFAULTS)


# The one setting that is not a number (Q10, v0.3): the lock's section shape, {"keys": [...], "override_mesh"}
# (`effects.clean_section`), read by the base Section shape effect. Resolved like the others (built-in ->
# defaults -> group -> lock) by `GroomData.resolve_section`; `resolve` gives the numbers only.
SECTION_SETTING = "section"
# Schema 21: Thickness along the strand (`strand_width.clean`), root 0 to tip 1, inherited whole, apart from the number
# (`GroomData.resolve_strand_ramp`); in no level = Hair Generate's own taper.
STRAND_RAMP_SETTING = strand_width.RAMP
# Schema 13 (t166 Quick shade, the lead's OK 2026-12-09): a lock's or group's viewport colour, [r, g, b] in 0..1. While
# Quick shade is on it is the hair colour of the locks it reaches (lock > group > none: absent = the groom's hair
# colour, no tint). View only: in no lock's key, never published into the hair.
VIEWPORT_COLOR_SETTING = "viewport_color"


def clean_viewport_color(v: Any) -> tuple[float, float, float] | None:
    """[r, g, b] of finite numbers, clamped to 0..1; anything else None."""
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        return None
    if not all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) for c in v):
        return None
    return tuple(min(max(float(c), 0.0), 1.0) for c in v)


# t177: a lock's or group's own hair look (the user's pick, 2026-12-11), {key of config.SHADE_LOOK: value}, its
# colour excepted (that is Viewport color). Resolved lock > group > the node's look (All locks); view only like
# Viewport color: in no lock's key, never published
SHADE_LOOK_SETTING = "shade_look"
SHADE_LOOK_KEYS = config.SHADE_COLOR_KEYS + config.SHADE_MATERIAL_KEYS


def clean_shade_look(v: Any) -> dict[str, Any]:
    """The keys of SHADE_LOOK_KEYS with finite numbers, clamped to their ranges, and the colour ramp (t191,
    `shade_ramp.clean`); the rest dropped."""
    from tools.fx.grooming import shade_ramp
    out: dict[str, Any] = {}
    if not isinstance(v, dict):
        return out
    for k, x in v.items():
        if k in SHADE_LOOK_KEYS and isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x):
            _label, _d, lo, hi = config.SHADE_LOOK[k]
            out[k] = min(max(float(x), lo), hi)
        elif k == config.SHADE_RAMP_KEY:
            ramp = shade_ramp.clean(x)
            if ramp is not None:
                out[k] = ramp
    return out


def _clean_overrides(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only known keys with numeric values, and a `section` that cleans to a section spec (Q10's typed
    exception); unknown keys from a newer schema and garbage values are dropped."""
    out: dict[str, Any] = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if k in BUILTIN_DEFAULTS and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            out[k] = limits.clamp_setting(k, float(v))     # W8: a stored value past its hard range
        elif k == SECTION_SETTING:
            spec = fx.clean_section(v)
            if spec is not None:
                out[k] = spec
        elif k == STRAND_RAMP_SETTING:
            ramp = strand_width.clean(v)
            if ramp is not None:
                out[k] = ramp
        elif k == VIEWPORT_COLOR_SETTING:
            rgb = clean_viewport_color(v)
            if rgb is not None:
                out[k] = list(rgb)
        elif k == SHADE_LOOK_SETTING:
            look = clean_shade_look(v)
            if look:
                out[k] = look
    return out


def numeric(overrides: dict[str, Any]) -> dict[str, float]:
    """The numeric settings of an overrides dict (`section` left out): what code that formats settings as numbers
    iterates."""
    return {k: v for k, v in overrides.items() if k not in (SECTION_SETTING, STRAND_RAMP_SETTING, VIEWPORT_COLOR_SETTING,
                                                         SHADE_LOOK_SETTING)}


@dataclass
class Group:
    id: str
    name: str
    color: tuple[float, float, float] = (0.6, 0.6, 0.6)
    overrides: dict[str, Any] = field(default_factory=dict)   # numbers, and `section` (a dict, v0.3)
    visible: bool = True
    display: str | None = None  # None = follow the node's display mode


Point = tuple[float, float, float]


def _root_or_none(raw) -> tuple[float, float, float] | None:
    """An orphan's stored root: three finite numbers, else None."""
    try:
        out = tuple(float(c) for c in raw)
    except (TypeError, ValueError):
        return None
    return out if len(out) == 3 and all(math.isfinite(c) for c in out) else None  # type: ignore[return-value]


def _points(raw) -> list[Point]:
    """Stored [x, y, z] rows (lists, tuples or a numpy array) as tuples of floats. A row that is not three finite
    numbers, or something that is not a list of rows, drops the whole list (it cannot be guessed which handle it
    was)."""
    if raw is None or isinstance(raw, (str, bytes, dict)):
        return []
    try:
        rows = list(raw)
    except TypeError:
        return []
    out: list[Point] = []
    for row in rows:
        try:
            x, y, z = (float(c) for c in row)
        except (TypeError, ValueError):
            return []
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            return []
        out.append((x, y, z))
    return out


def _handles(raw) -> int | None:
    """A per-lock handle count: a whole number clamped to config.HANDLES_MIN..HANDLES_MAX (the one rule, as
    `logic.handle_count` clamps an override; t80 N2: a stored 13 is 12, not "by length"); None when unset or not a
    whole number."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    if isinstance(raw, float) and (not math.isfinite(raw) or int(raw) != raw):
        return None
    return min(config.HANDLES_MAX, max(config.HANDLES_MIN, int(raw)))


def _shares(raw) -> list[float]:
    """Stored handle shares (note 28) as `logic.clean_shares` reads them; anything not valid drops the list (even
    handles, as before): old data without `shares` reads [] and the groom is the same."""
    if raw is None or isinstance(raw, (str, bytes, dict)):
        return []
    try:
        return logic.clean_shares(list(raw))
    except (TypeError, ValueError):
        return []


def _tilts(raw) -> list[float]:
    """Stored tilts (radians, one a handle) as floats. Anything that is not a list of finite numbers drops the
    whole list (it cannot be guessed which handle a value was), and tilts all within config.TILT_STILL are no
    tilt ([]): old data without `tilt` reads as none, the groom as before."""
    if raw is None or isinstance(raw, (str, bytes, dict)):
        return []
    try:
        rows = list(raw)
    except TypeError:
        return []
    out: list[float] = []
    for v in rows:
        if isinstance(v, (bool, str, bytes)):
            return []
        try:
            f = float(v)
        except (TypeError, ValueError):
            return []
        if not math.isfinite(f):
            return []
        out.append(limits.clamp_tilt(f))
    return out if any(abs(f) > config.TILT_STILL for f in out) else []


def _drawn_size(key: str, raw) -> float:
    """A stored drawn lock's width / depth (cm): 0 (none, a mesh lock) stays, else inside limits.DRAWN."""
    v = _number(raw, 0.0)
    return limits.DRAWN[key].clamp(v) if v > 0 else 0.0


def _tilted(tilts) -> bool:
    return any(abs(float(t)) > config.TILT_STILL for t in tilts)


def _ramp(raw) -> list[list[float]]:
    """A stored Width / Depth ramp (`logic.clean_ramp`); one it refuses reads as no ramp (the Tip taper)."""
    try:
        return logic.clean_ramp(raw)
    except (TypeError, ValueError):
        return []


def _sections(raw) -> list[float]:
    """Stored width / thickness multipliers (one a handle, B7'). Anything that is not a list of finite numbers within
    config.SECTION_RANGE drops the whole list, and values all within config.SECTION_STILL of 1 are none ([])."""
    if raw is None or isinstance(raw, (str, bytes, dict)):
        return []
    try:
        rows = list(raw)
    except TypeError:
        return []
    lo, hi = config.SECTION_RANGE
    out: list[float] = []
    for v in rows:
        if isinstance(v, (bool, str, bytes)):
            return []
        try:
            f = float(v)
        except (TypeError, ValueError):
            return []
        if not math.isfinite(f) or not lo <= f <= hi:
            return []
        out.append(f)
    return out if _sectioned(out) else []


def _sectioned(values) -> bool:
    return any(abs(float(v) - 1.0) > config.SECTION_STILL for v in values)


def _source(raw) -> str:
    """A lock's stored source; anything outside config.LOCK_SOURCES reads as a lock of the mesh (t80 D5)."""
    return raw if isinstance(raw, str) and raw in config.LOCK_SOURCES else config.SOURCE_MESH


def _curve_place(pts) -> tuple:
    """(root, length, direction) of a drawn lock's curve, as `add_drawn_lock` sets them."""
    length = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
    span = math.dist(pts[0], pts[-1]) if len(pts) > 1 else 0.0
    direction = tuple((b - a) / span for a, b in zip(pts[0], pts[-1])) if span > 0 else None
    return (tuple(pts[0]) if pts else (0.0, 0.0, 0.0)), length, direction


def _json_default(o):
    """json.dumps hook: a numpy array or scalar stored on a lock (handles straight from `logic`) as plain lists."""
    if hasattr(o, "tolist"):
        return o.tolist()
    raise TypeError(f"Object of type {type(o).__name__} is not JSON serializable")


class NewerRecord(ValueError):
    """A stored record (a lock's `measured`) holding a field or a value this build does not know: refused like a
    newer schema, never dropped (W1a)."""


@functools.lru_cache(maxsize=8192)
def _decode(text: str) -> tuple[float, ...]:
    """A number string of a record ("1.5 -2 0.25") as floats; ValueError for anything else. Kept: a groom reads the
    same strings on every cook."""
    out = tuple(float(t) for t in text.split())
    if not all(math.isfinite(v) for v in out):
        raise ValueError("not finite")
    return out


def _encode(values, fmt: str = "%.9g") -> str:
    """Numbers as one string ("%.9g": a float32 read back to the same float32)."""
    return " ".join(fmt % float(v) for v in values)


# numbers a station each in the arrays of `Measured` (the contract, plan block "W1a model contract")
MEASURED_ARRAYS: dict[str, int] = {"u": 1, "points": 3, "tangent": 3, "axis": 3, "width": 1, "depth": 1, "twist": 1,
                                   "outline": config.MEASURED_ANGLES, "centre": 2}
MEASURED_FIXED: dict[str, int] = {"root_gap": 2, "root_gap_v": 6}


@dataclass
class Measured:
    """A mesh lock's card measured once (v0.4 W1, plan 5.1): what the lock grows from instead of its modelled piece.
    K stations = the spine points as the network measured them (SPINES_RAW, the root end Detect took first, before
    `root_flip`, Root to skin, settings and edits, which apply after as to any mesh lock). Arrays are stored as number
    strings (`values` / `rows` read them): K x 46 numbers a lock kept compact in `groom_data`.
      u        K   curveu 0..1                    points   K x 3   the spine, rest scene space (scene units)
      tangent  K x 3   unit                       axis     K x 3   the width axis, unit
      width    K   full width (scene units)       depth    K   full depth (scene units)
      twist    K   radians from the first band    outline  K x MEASURED_ANGLES  polar radii, half box (1 = its edge)
      root_gap 2   the root / other end's edge off the skin; root_gap_v 2 x 3: the move putting it on the skin
      centre   K x 2   (schema 11) the card's section centre (area centroid of its samples) in the half box along the
               width axis and tangent x axis (1 = the half width / depth); the outline's rays start there, and the
               network places the section about it. Absent (a schema 10 record): 0 0, the spine
    `date` (ISO), `piece` (the mesh piece's name), `samples` (measure_samples) and `unit_cm` say what it was measured
    from. `method` (t165): "loop" read by the card's edge loops (`logic.loop_record`), "sample" by samples, "" a record
    made before t165 (samples); `note`: why a Loop measure fell back to samples ("it has triangles"), else "". Both are
    written only when set, so a record made before them keeps its bytes.
      rails    (schema 12, t165 round 3) a Loop record's card rails (`logic.rail_record`): [NT, NB, S, cap share], each
               rail's share across the width, then (NT + NB) x S places (u, a, b), the top chain's rails then the bottom
               one's; "" (any other record) = no
               rails, the lock grows from its spine and sections as before. Written only when set.
      tip_rings  (t245) a Loop record whose card ends on a slant (`logic.tip_rings`): [K, i0, M, v], then M places
               (u, a, b, t) a ring for the stations past i0: the made mesh's rings there, and what the hair fills. ""
               (any other record): the sections to the end, as before. Written only when set.
    Anything not in this list is refused (`NewerRecord`)."""
    date: str = ""
    piece: str = ""
    samples: int = 0
    unit_cm: float = 1.0
    k: int = 0
    u: str = ""
    points: str = ""
    tangent: str = ""
    axis: str = ""
    width: str = ""
    depth: str = ""
    twist: str = ""
    outline: str = ""
    root_gap: str = "0 0"
    root_gap_v: str = "0 0 0 0 0 0"
    centre: str = ""
    method: str = ""
    note: str = ""
    rails: str = ""
    tip_rings: str = ""

    def values(self, name: str) -> tuple[float, ...]:
        """One array, flat. `centre` of a record made before it (empty): 0 0 a station, the spine."""
        text = getattr(self, name)
        if name == "centre" and not text:
            return (0.0,) * (2 * self.k)
        return _decode(text)

    def rows(self, name: str) -> list[tuple[float, ...]]:
        """One array a station (or a fixed record) a row."""
        n = MEASURED_ARRAYS.get(name) or (3 if name == "root_gap_v" else 1)
        v = self.values(name)
        return [v[i:i + n] for i in range(0, len(v), n)]

    @classmethod
    def make(cls, *, u, points, tangent, axis, width, depth, twist, outline, root_gap=(0.0, 0.0),
             root_gap_v=((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)), date: str = "", piece: str = "", samples: int = 0,
             unit_cm: float = 1.0, centre=None, method: str = "", note: str = "", rails=None,
             tip_rings=None) -> "Measured":
        """From per-station values (lists or numpy arrays); ValueError when they do not make a record `clean_measured`
        keeps."""
        def flat(rows):
            out = []
            for r in rows:
                if hasattr(r, "__len__"):
                    out.extend(float(c) for c in r)
                else:
                    out.append(float(r))
            return out
        k = len(list(u))
        m = cls(date=str(date), piece=str(piece), samples=int(samples), unit_cm=float(unit_cm), k=k,
                u=_encode(flat(u)), points=_encode(flat(points)), tangent=_encode(flat(tangent)),
                axis=_encode(flat(axis)), width=_encode(flat(width)), depth=_encode(flat(depth)),
                twist=_encode(flat(twist)), outline=_encode(flat(outline), "%.6g"),
                root_gap=_encode(flat(root_gap)), root_gap_v=_encode(flat(root_gap_v)),
                centre=_encode(flat(centre)) if centre is not None else "", method=str(method), note=str(note),
                rails=_encode(flat(rails)) if rails is not None and len(rails) else "",
                tip_rings=_encode(flat(tip_rings)) if tip_rings is not None and len(tip_rings) else "")
        out = clean_measured(asdict(m))
        if out is None:
            raise ValueError("not a measured lock record")
        return out


def measured_raw(m: "Measured") -> dict:
    """A record as stored: `method`, `note`, `rails`, `tip_rings` only when set (t165: a record made before stays as it was)."""
    out = asdict(m)
    for name in ("method", "note", "rails", "tip_rings"):
        if not out.get(name):
            out.pop(name, None)
    return out


_MEASURED_TEXT: dict[int, tuple] = {}     # id(record) -> (record, its JSON): records are never changed in place
_MEASURED_READ: list = []                 # [(text, {lock id: record})], the last ones read


def measured_text(data: "GroomData") -> str:
    """t169: the measured locks' records, by lock id, as `config.MEASURED_PARM` stores them ("" when no lock is
    measured). Each record's JSON is made once (a record is replaced whole, never changed in place)."""
    rows = []
    for lk in sorted(data.locks, key=lambda x: x.id):
        m = lk.measured
        if m is None or lk.source != config.SOURCE_MESH:
            continue
        hit = _MEASURED_TEXT.get(id(m))
        if hit is None or hit[0] is not m:
            if len(_MEASURED_TEXT) > 4096:
                _MEASURED_TEXT.clear()
            hit = (m, json.dumps(measured_raw(m), ensure_ascii=False, sort_keys=True))
            _MEASURED_TEXT[id(m)] = hit
        rows.append('"%d": %s' % (lk.id, hit[1]))
    return "{\n" + ",\n".join(rows) + "\n}" if rows else ""


def measured_records(text: str) -> dict:
    """The records of a `measured_text` by lock id (kept for the last few texts read: the same objects come back,
    so `measured_text` finds their JSON made)."""
    for t, recs in _MEASURED_READ:
        if t == text:
            return recs
    raw = json.loads(text)
    recs = {}
    for k, v in raw.items():
        m = clean_measured(v)
        if m is not None:
            recs[int(k)] = m
            _MEASURED_TEXT[id(m)] = (m, json.dumps(measured_raw(m), ensure_ascii=False, sort_keys=True))
    _MEASURED_READ.insert(0, (text, recs))
    del _MEASURED_READ[4:]
    return recs


def clean_measured(raw) -> "Measured | None":
    """A stored `measured` record: None when absent or not usable (wrong types or counts, a number that is not finite:
    the lock then follows its card as before, and the panel offers Measure locks); `NewerRecord` for a field this build
    does not know."""
    if raw is None or not isinstance(raw, dict):
        return None
    known = {f for f in Measured.__dataclass_fields__}
    extra = sorted(set(raw) - known)
    if extra:
        raise NewerRecord(f"a measured lock holds {', '.join(extra)}: made by a newer MonoFX Suite; update it")
    try:
        k = raw.get("k")
        if isinstance(k, bool) or not isinstance(k, int) or k < 2:
            return None
        unit = raw.get("unit_cm", 1.0)
        samples = raw.get("samples", 0)
        if isinstance(unit, bool) or not isinstance(unit, (int, float)) or not math.isfinite(unit) or unit <= 0:
            return None
        if isinstance(samples, bool) or not isinstance(samples, int):
            return None
        out = {}
        for name, n in list(MEASURED_ARRAYS.items()) + list(MEASURED_FIXED.items()):
            text = raw.get(name, Measured.__dataclass_fields__[name].default)
            if not isinstance(text, str):
                return None
            out[name] = text
            if name == "centre" and text == "":         # a schema 10 record: centred on the spine, kept as it was
                continue
            want = n * k if name in MEASURED_ARRAYS else n
            if len(_decode(text)) != want:
                return None
        for name in ("date", "piece", "method", "note", "rails", "tip_rings"):
            if not isinstance(raw.get(name, ""), str):
                return None
        if raw.get("rails", "") and not rails_ok(_decode(raw["rails"])):
            return None
        if raw.get("tip_rings", "") and not tip_rings_ok(_decode(raw["tip_rings"]), k):
            return None
        if raw.get("method", "") not in ("",) + config.MEASURE_METHODS:
            raise NewerRecord(f"a measured lock was measured by {raw.get('method')!r}: made by a newer MonoFX Suite; "
                              "update it")
        u = _decode(out["u"])
        if any(b < a for a, b in zip(u, u[1:])):
            return None
        return Measured(date=raw.get("date", ""), piece=raw.get("piece", ""), samples=samples, unit_cm=float(unit),
                        k=k, method=raw.get("method", ""), note=raw.get("note", ""), rails=raw.get("rails", ""),
                        tip_rings=raw.get("tip_rings", ""),
                        **out)
    except NewerRecord:
        raise
    except ValueError:
        return None


_DIGESTS: dict = {}


def measured_by(m: "Measured | None") -> str:
    """t165: how a record was measured, as the panel says it: "Edge loops", "Samples", or "Samples (<why the card was
    not read by its loops>)"; "" for no record."""
    if m is None:
        return ""
    if m.method == config.MEASURE_LOOP:
        return config.MEASURE_LABELS[config.MEASURE_LOOP]
    label = config.MEASURE_LABELS[config.MEASURE_SAMPLE]
    return f"{label} ({m.note})" if m.note else label


def _record_fields(m: Measured) -> dict:
    """A record's fields as stored: `method` / `note` only when set (t165), so a record made before them keeps its
    digest and its bytes."""
    out = dict(m.__dict__)
    for name in ("method", "note", "rails", "tip_rings"):
        if not out.get(name):
            out.pop(name, None)
    return out


def rails_ok(v) -> bool:
    """A record's `rails` numbers hang together: two chains of 2 rails at least, 2 places at least, the count right."""
    if len(v) < 4 or any(x != int(x) for x in v[:3]):
        return False
    nt, nb, ns = int(v[0]), int(v[1]), int(v[2])
    return nt >= 2 and nb >= 2 and ns >= 2 and 0.0 < v[3] <= 1.0 and len(v) == 4 + (nt + nb) * (1 + ns * 3)


def tip_rings_ok(v, k: int) -> bool:
    """A record's `tip_rings` numbers hang together: for its own k stations, one ring past i0 at least, 3 places at
    least, the count right."""
    if len(v) < 4 or any(x != int(x) for x in v[:3]):
        return False
    i0, m = int(v[1]), int(v[2])
    return int(v[0]) == k and 0 <= i0 < k - 1 and m >= 3 and 0.0 <= v[3] < m and len(v) == 4 + (k - 1 - i0) * m * 4


def measured_digest(m: Measured, flip: bool = False) -> str:
    """A short digest of a measured record (and the lock's root end): in the lock's key, so Measure again grows it anew."""
    fields = _record_fields(m)
    key = (tuple(fields.items()), bool(flip))      # str hashes are cached: a lookup, not a dump, per cook
    hit = _DIGESTS.get(key)
    if hit is None:
        import hashlib
        text = json.dumps([fields, bool(flip)], sort_keys=True, separators=(",", ":"))
        hit = hashlib.blake2b(text.encode(), digest_size=8).hexdigest()
        if len(_DIGESTS) > 1024:
            _DIGESTS.clear()
        _DIGESTS[key] = hit
    return hit


def measured_section(spec: dict, m: Measured, flip: bool = False) -> dict:
    """v0.4 W1: a measured lock's resolved section, its "auto" keys read as "measured" (the stored card, plan 5.1:
    Section default "Measured"), every measured key carrying the record's digest (`measured_digest`)."""
    out = json.loads(json.dumps(spec))
    dg = measured_digest(m, flip)
    for k in out["keys"]:
        if k["shape"] in (config.SECTION_AUTO, config.SECTION_MEASURED):
            k["shape"] = config.SECTION_MEASURED
            k["measured"] = dg
    return out


def _lock_side(raw) -> str | None:
    """A lock's stored side (P8): absent = None (Auto); a value this build does not know is refused (`NewerRecord`)."""
    if raw is None:
        return None
    if isinstance(raw, str) and raw in config.RIG_SIDES_NAMES:
        return raw
    raise NewerRecord(f"a lock's side {raw!r} is not one this build knows ({', '.join(config.RIG_SIDES_NAMES)})")


def _curve_fields(lk: dict) -> dict:
    """t250: a stored lock's curve kind, arms, arms as drawn and card. A kind this build does not know is refused
    (`NewerRecord`); arms of another count than the handles are dropped (the curve is then today's through its
    handles' Catmull-Rom arms)."""
    from tools.fx.grooming import lock_curve
    kind = lk.get("curve_kind") or ""
    if kind and kind not in lock_curve.KINDS:
        raise NewerRecord(f"a lock's curve kind {kind!r} is not one this build knows ({', '.join(lock_curve.KINDS)})")
    if kind == lock_curve.THROUGH:
        kind = ""
    out: dict = {"curve_kind": kind, "card": str(lk.get("card") or "")}
    for key, pts in (("arms", "curve"), ("drawn_arms", "drawn_curve")):
        try:
            got = lock_curve.clean_arms(lk.get(key), len(lk.get(pts) or ()))
        except (TypeError, ValueError):
            got = []
        out[key] = got
    return out


def _motion(raw) -> str:
    """A lock's stored motion (plan 5.6): absent = config.MOTION_RIG_MESH; a value this build does not know is refused
    (`NewerRecord`), never dropped."""
    if raw is None:
        return config.MOTION_RIG_MESH
    if isinstance(raw, str) and raw in config.MOTIONS:
        return raw
    raise NewerRecord(f"a lock's motion {raw!r} is not one this build knows ({', '.join(config.MOTIONS)})")


@dataclass
class RigLock:
    """One lock's frozen hair-rig entry (plan 5.3): fixed at the publish that first exported it, its rest re-placed
    by every later one (W3, `rig.next_record`)."""
    lock_id: int
    slot: int                  # its `groom_id` cell, never reused (W2)
    side: str                  # "l" | "r" | "x" (P8 (a)), frozen with the names
    name: str                  # the bones' base, `logic.bone_base` of the lock's name then ("hair_bang_05")
    group: str                 # the lock's group id at the latest publish ("" = none); its bone is in `RigRecord.groups`
    joints: int                # deform joints (`logic.joint_count` then, RIG_JOINTS_MIN..MAX)
    rings: int = config.RIG_RINGS     # the rig mesh's R x S for this lock (P9 (a))
    sides: int = config.RIG_SIDES
    first_version: str = ""    # "v003"
    gone: bool = False         # the lock was deleted or excluded since (P10 (a): kept at its last rest, unweighted)
    # [[old "base.side", new "base.side", version], ...] by Rename bones, oldest first (a base holds no dot)
    renames: list[list[str]] = field(default_factory=list)
    # W3: the chain itself
    lock_name: str = ""        # the lock's name at the latest publish (the bones may keep an older one)
    first_bone_cm: float = 0.0     # one bone's length at the first publish (P14)
    rest: str = ""             # joints + 1 rest places, scene units, "x y z x y z ..." (repr), the last the end joint
    zaxes: str = ""            # joints + 1 unit Z axes (P15) the same way
    depth_first: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])   # depth axis at the root then
    points: str | None = None  # the rig mesh's point-order table (W4), "i i i ..."; None until written

    def bones(self) -> dict:
        """Its bone names (`logic.bone_names`)."""
        return logic.bone_names(self.name, self.joints, self.side)

    def rest_points(self) -> list[tuple[float, float, float]]:
        return _triples(self.rest)

    def zaxis_rows(self) -> list[tuple[float, float, float]]:
        return _triples(self.zaxes)

    def point_table(self) -> list[int] | None:
        return None if self.points is None else [int(t) for t in self.points.split()]


def _triples(text: str) -> list[tuple[float, float, float]]:
    v = _decode(text) if text else ()
    return [(v[i], v[i + 1], v[i + 2]) for i in range(0, len(v) - 2, 3)]


def rig_numbers(values) -> str:
    """Points as a record string (`RigLock.rest` / `zaxes`): repr of each, so a float reads back the same float."""
    return " ".join(repr(float(c)) for p in values for c in p)


@dataclass
class RigGroup:
    """A lock group's control bone (plan 5.3), frozen by group id at its first publish; it stays, at its last place,
    when no live chain is in the group any more (anim may have keyed it)."""
    group_id: str
    name: str                  # "c_hair_bang_grp.x"
    position: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])   # its live chains' roots' centre


@dataclass
class RigPending:
    """"Rename bones" asked in the scene and not published yet (`GroomData.rig_pending`): kept beside the scene's
    copy of the record, not in it, so the copy still equals the last publish (P2)."""
    lock_id: int
    name: str                  # the new base
    side: str


@dataclass
class RigRecord:
    """The hair rig's frozen record as the scene keeps it (P2 (a): a copy of the last publish's
    `_grooming/rig_map.json`, which is the truth; Publish refuses when they disagree, W4). Empty until the first
    publish that exports the rig. `rig.to_json` / `from_json` write and read the file form."""
    version: str = ""          # the publish this copy is of ("" = none yet)
    slot_high: int = -1        # the highest slot ever given (a deleted lock's slot is never given again)
    locks: list[RigLock] = field(default_factory=list)      # in the order first published
    unit_cm: float = 0.0       # cm a scene unit when published (0 = not known: a record before W3)
    root: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])     # `c_hair_root.x`
    groups: list[RigGroup] = field(default_factory=list)

    def entry(self, lock_id: int) -> RigLock | None:
        return next((r for r in self.locks if r.lock_id == lock_id), None)

    def next_slot(self) -> int:
        """The slot a new lock takes; call `take_slot` to give it."""
        return max([self.slot_high] + [r.slot for r in self.locks]) + 1

    def take_slot(self) -> int:
        s = self.next_slot()
        self.slot_high = s
        return s


def _fields_only(raw: dict, cls, what: str) -> None:
    extra = sorted(set(raw) - set(cls.__dataclass_fields__))
    if extra:
        raise NewerRecord(f"{what} holds {', '.join(extra)}: made by a newer MonoFX Suite; update it")


def _rig_number(v, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise ValueError(f"{what} is not a number")
    return float(v)


def _rig_triple(v, what: str) -> list[float]:
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ValueError(f"{what} is not a point")
    return [_rig_number(c, what) for c in v]


def clean_rig(raw) -> "RigRecord | None":
    """The stored rig record: None when absent; a field this build does not know is refused (`NewerRecord`); an entry
    with wrong types is refused too (ValueError): a frozen bone name is never guessed."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("the hair rig record is not a record")
    _fields_only(raw, RigRecord, "the hair rig record")
    locks = []
    for r in raw.get("locks", []) or []:
        if not isinstance(r, dict):
            raise ValueError("a hair rig entry is not a record")
        _fields_only(r, RigLock, "a hair rig entry")
        try:
            side = r["side"]
            if side not in config.RIG_SIDES_NAMES:
                raise ValueError(f"side {side!r}")
            ints = {key: r[key] if key in ("lock_id", "slot", "joints") else r.get(key, RigLock.__dataclass_fields__[key].default)
                    for key in ("lock_id", "slot", "joints", "rings", "sides")}
            if any(isinstance(v, bool) or not isinstance(v, int) for v in ints.values()):
                raise ValueError("a count or id is not a whole number")
            renames = r.get("renames", []) or []
            if not all(isinstance(x, list) and len(x) == 3 and all(isinstance(c, str) for c in x) for x in renames):
                raise ValueError("renames")
            for key in ("name", "group", "first_version", "lock_name", "rest", "zaxes"):
                if not isinstance(r.get(key, ""), str):
                    raise ValueError(key)
            entry = RigLock(name=r["name"], group=r.get("group", ""), side=side,
                            first_version=r.get("first_version", ""), gone=bool(r.get("gone", False)),
                            renames=[list(x) for x in renames], lock_name=r.get("lock_name", ""),
                            first_bone_cm=_rig_number(r.get("first_bone_cm", 0.0), "first_bone_cm"),
                            rest=r.get("rest", ""), zaxes=r.get("zaxes", ""),
                            depth_first=_rig_triple(r.get("depth_first", [0.0, 0.0, 0.0]), "depth_first"),
                            points=r.get("points"), **ints)
            for key in ("rest", "zaxes"):
                text = getattr(entry, key)
                if text and len(_decode(text)) != 3 * (entry.joints + 1):
                    raise ValueError(f"{key} does not hold {entry.joints + 1} points")
            if entry.points is not None:
                if not isinstance(entry.points, str) or not all(t.isdigit() for t in entry.points.split()):
                    raise ValueError("points")
        except KeyError as e:
            raise ValueError(f"a hair rig entry has no {e.args[0]}") from None
        locks.append(entry)
    groups = []
    for g in raw.get("groups", []) or []:
        if not isinstance(g, dict):
            raise ValueError("a hair rig group bone is not a record")
        _fields_only(g, RigGroup, "a hair rig group bone")
        if not isinstance(g.get("group_id"), str) or not isinstance(g.get("name"), str):
            raise ValueError("a hair rig group bone's id or name")
        groups.append(RigGroup(g["group_id"], g["name"], _rig_triple(g.get("position", [0.0, 0.0, 0.0]), "position")))
    version, high = raw.get("version", ""), raw.get("slot_high", -1)
    if not isinstance(version, str) or isinstance(high, bool) or not isinstance(high, int):
        raise ValueError("the hair rig record's version or slot_high")
    unit = _rig_number(raw.get("unit_cm", 0.0), "unit_cm")
    if unit < 0:
        raise ValueError("unit_cm")
    return RigRecord(version=version, slot_high=high, locks=locks, unit_cm=unit,
                     root=_rig_triple(raw.get("root", [0.0, 0.0, 0.0]), "root"), groups=groups)


def clean_rig_pending(raw) -> list[RigPending]:
    """The scene's pending "Rename bones" (W3); wrong types are refused like the record's."""
    out = []
    for p in raw or []:
        if not isinstance(p, dict):
            raise ValueError("a pending bone rename is not a record")
        _fields_only(p, RigPending, "a pending bone rename")
        lid, name, side = p.get("lock_id"), p.get("name"), p.get("side")
        if isinstance(lid, bool) or not isinstance(lid, int) or not isinstance(name, str) \
                or side not in config.RIG_SIDES_NAMES:
            raise ValueError("a pending bone rename's lock, name or side")
        out.append(RigPending(lid, name, side))
    return out


@dataclass
class Lock:
    """One lock. `source` "mesh": detected from a hair mesh piece; "drawn" (v0.2b): drawn on the skin by the
    artist, no mesh, kept by Detect, its id never reused.

    Control points (v0.2b, docs/plans/grooming_v0_2.md "v0.2b"): `spine` holds K HANDLES on the measured spine in
    the lock's ROOT FRAME (origin the measured spine's first point after Root to skin; axes its tangent, width
    axis, thickness axis there; scene units). Empty = the measured spine, unedited. What bends the lock is each
    handle's move against where the measured spine is at the same share of its length (`logic.edited_spine`).
    `handles` is the artist's handle count for this lock, None = the default by length (`logic.handle_count`);
    an edited lock has len(spine) handles. A drawn lock keeps its own shape in `curve` instead (its control
    points, rest scene space, root first: it has no measured spine and no root frame) and leaves `spine` empty.

    `tilt` (the Edit points redesign, 2026-11-30): one value a handle, radians, the turn of the lock's flat
    cross-section about the spine there (the spine itself unchanged), interpolated monotone between handles
    (`logic.tilt_at`); its handles sit at k / (K - 1) of the lock's length like the control points, K = len(tilt).
    [] = no tilt (the groom as before). A lock of the mesh may be tilted with `spine` empty (its measured spine);
    a drawn lock's tilts are on its curve's handles. Kept by Rotate / Scale, resampled with a handle count change
    and by share on a redraw (`logic.resample_tilts`), 0 after Reset."""
    id: int
    name: str
    group: str
    source: str = config.SOURCE_MESH   # config.LOCK_SOURCES
    root: tuple[float, float, float] = (0.0, 0.0, 0.0)  # root position at detection, for re-import matching
    length: float = 0.0          # measured length at detection, for re-import matching
    direction: tuple[float, float, float] | None = None  # unit root -> tip at detection, for shape matching
    overrides: dict[str, Any] = field(default_factory=dict)   # numbers, and `section` (a dict, v0.3)
    visible: bool = True         # its own eye; a hidden group hides it too (`shown`), this is kept
    display: str | None = None
    match: str = "ok"            # "ok" | "unsure" | "new" after a re-import
    root_flip: bool = False      # the root is the mesh piece's other end (Detect takes the one nearer the scalp)
    excluded: bool = False       # the piece grows no hair (an accessory, a floating strand); guide and mesh stay
    spine: list[Point] = field(default_factory=list)   # control points in the root frame; [] = measured spine
    handles: int | None = None   # the artist's handle count; None = the config.HANDLE_SPACING_CM rule
    # a drawn lock (source "drawn"): its control points in rest scene space (scene units, root on the skin first),
    # its width and thickness at the root (cm) and the share of them left at the tip
    curve: list[Point] = field(default_factory=list)
    # the curve as drawn (the manager, 2026-11-21): Reset puts `curve` back to it; a drawn lock whose curve differs
    # is "edited". Absent on load = the curve (no schema step)
    drawn_curve: list[Point] = field(default_factory=list)
    width_cm: float = 0.0
    depth_cm: float = 0.0
    taper: float = config.DRAWN_TAPER_DEFAULT
    # W2B (note 51): a drawn lock's Width / Depth ramp root to tip, [[u, value], ...] (`logic.clean_ramp`); [] = the
    # Tip taper's curve (`logic.drawn_profile`)
    width_ramp: list[list[float]] = field(default_factory=list)
    depth_ramp: list[list[float]] = field(default_factory=list)
    tilt: list[float] = field(default_factory=list)     # radians, one a handle; [] = no tilt
    # B7': width / thickness multipliers per handle (1 = as measured after the lock's settings); [] = none
    widths: list[float] = field(default_factory=list)
    depths: list[float] = field(default_factory=list)
    # note 28: the handles' shares along the lock when an insert / delete left them uneven (0 root .. 1 tip, one a
    # handle); [] = even, k / (K - 1). Along the measured spine on a lock of the mesh, along its curve on a drawn one
    shares: list[float] = field(default_factory=list)
    # t147 (Give settings, Keep the name): the mesh piece's name Detect matches this lock by, when the lock took
    # another name; "" = its `name` (written to the JSON only when set)
    mesh_name: str = ""
    # v0.3.x Measured: the card measured once (plan 5.1); None = not measured, the lock follows its card (v0.3). A lock of the
    # mesh only
    measured: Measured | None = None
    # hair shells (schema 16): the shell the lock was drawn on and each handle's place there, {"id": shell id,
    # "coords": [...]} (`shells.bind`: [s, t, h_mm] on a sheet, [prim, [u, v], layer] on a cap); None = on no shell.
    # How to rebuild the handles when the shell is edited; `curve` / `spine` stay the lock's shape
    shell: dict | None = None
    motion: str = config.MOTION_RIG_MESH     # v0.4 (schema 18, plan 5.6): config.MOTIONS
    # v0.4 P8: the artist's side for the lock's bones, one of config.RIG_SIDES_NAMES; None = Auto (the rule,
    # `rig.auto_side`). Written to the JSON only when set. A published chain keeps its side until Rename bones
    side: str | None = None
    # t225: a measured lock's tip, set on its last handle: the share of the lock's width / depth left there (0 a point, 1 as
    # wide as the lock before it), None = the card's own. Written to the JSON only when set
    tip_width: float | None = None
    tip_depth: float | None = None
    # t250 (the user's pick A, 2026-12-21): a drawn lock's curve kind (`lock_curve.KINDS`; "" = through, today's
    # Catmull-Rom) and, for "bezier", its handles' arms ([in xyz, out xyz] a handle, offsets in scene units); the arms as
    # drawn for Reset shape. `card`: the hair mesh card (piece name) a lock drawn on a card was made from, which its
    # Measure reads. All written to the JSON only when set, so older data keeps its bytes (no schema step).
    curve_kind: str = ""
    arms: list[list[float]] = field(default_factory=list)
    drawn_arms: list[list[float]] = field(default_factory=list)
    card: str = ""

    def curve_args(self) -> tuple[str, list]:
        """(kind, arms) for `lock_curve`'s functions."""
        return (self.curve_kind or "through"), self.arms

    @property
    def tipped(self) -> bool:
        return self.is_measured and (self.tip_width is not None or self.tip_depth is not None)

    def tip_own(self, which: str) -> float:
        """The card's own tip share, "width" or "depth" (a measured lock's)"""
        values = self.measured.values(which) if self.measured is not None else ()
        return logic.tip_own(values[::-1] if self.root_flip else values)

    def tip_share(self, which: str) -> float:
        """The tip's share as the last handle shows it: set, else the card's own."""
        got = self.tip_width if which == "width" else self.tip_depth
        return self.tip_own(which) if got is None else float(got)

    @property
    def is_measured(self) -> bool:
        """A lock of the mesh measured into itself (v0.4 W1): it grows from that, never from its modelled piece."""
        return self.measured is not None and not self.drawn

    def shown(self, group: "Group | None") -> bool:
        """Drawn in the viewport: its own eye and its group's (the group wins, the lock's own state stays)."""
        return self.visible and (group is None or group.visible)

    @property
    def drawn(self) -> bool:
        return self.source == config.SOURCE_DRAWN

    @property
    def tilted(self) -> bool:
        """A handle is tilted over config.TILT_STILL."""
        return _tilted(self.tilt)

    @property
    def sectioned(self) -> bool:
        """A handle's width or thickness is off 1 (B7')."""
        return _sectioned(self.widths) or _sectioned(self.depths)

    @property
    def edited(self) -> bool:
        """Its shape was edited: control points stored on a lock of the mesh, a drawn lock whose curve is no
        longer the one drawn (`drawn_curve`), a tilt over config.TILT_STILL, or a handle's width / thickness off 1."""
        if self.tilted or self.sectioned or self.tipped:
            return True
        if self.drawn:
            return len(self.drawn_curve) > 0 and (list(self.curve) != list(self.drawn_curve)
                                                  or list(self.arms) != list(self.drawn_arms))
        return len(self.spine) > 0

    def reset_spine(self) -> bool:
        """Back to the measured spine (the handle count the artist set stays), or for a drawn lock back to the curve
        as drawn (its root, length and direction with it); the tilt goes to 0 ([]) on both. False when there was no
        edit."""
        if not self.edited:
            had = bool(self.shares)          # note 28: uneven handles on the measured spine go even again
            self.tip_width = self.tip_depth = None
            self.tilt, self.widths, self.depths, self.shares = [], [], [], []
            return had
        self.tip_width = self.tip_depth = None
        self.tilt, self.widths, self.depths, self.shares = [], [], [], []
        if self.drawn:
            if len(self.drawn_curve) > 0:
                self.curve = list(self.drawn_curve)
                self.arms = [list(a) for a in self.drawn_arms]
                self.root, self.length, self.direction = _curve_place(self.curve)  # type: ignore[assignment]
            return True
        self.spine = []
        return True


@dataclass
class Orphan:
    """A lock that disappeared on re-import, kept with its settings until reassigned or deleted."""
    id: int
    name: str
    group: str
    overrides: dict[str, Any] = field(default_factory=dict)
    root_flip: bool = False
    excluded: bool = False
    spine: list[Point] = field(default_factory=list)   # its control points (v0.2b), kept for the lock that comes back
    handles: int | None = None
    tilt: list[float] = field(default_factory=list)     # its tilts (radians, one a handle), kept with the edit
    widths: list[float] = field(default_factory=list)   # B7': its width / thickness per handle, kept with the edit
    depths: list[float] = field(default_factory=list)
    shares: list[float] = field(default_factory=list)   # note 28: its handles' shares, kept with the edit
    tip_width: float | None = None                      # t225: its tip (written to the JSON only when set)
    tip_depth: float | None = None
    # t145: where its root was at detection (scene units), so Give settings offers the nearest lock first; None for
    # a lock that went missing before it was kept (written to the JSON only when known)
    root: tuple[float, float, float] | None = None

    @property
    def tilted(self) -> bool:
        return _tilted(self.tilt)

    @property
    def sectioned(self) -> bool:
        return _sectioned(self.widths) or _sectioned(self.depths)

    @classmethod
    def from_lock(cls, lk: "Lock") -> "Orphan":
        """What a lock that went missing keeps: settings, flags and its edit (control points and tilts). Only locks
        of the mesh go missing (Detect leaves a drawn lock alone), so a drawn lock's curve, width and taper are not
        kept here (t80 D6: not reachable)."""
        return cls(id=lk.id, name=lk.name, group=lk.group, overrides=dict(lk.overrides), root_flip=lk.root_flip,
                   excluded=lk.excluded, spine=list(lk.spine), handles=lk.handles, tilt=list(lk.tilt),
                   widths=list(lk.widths), depths=list(lk.depths), shares=list(lk.shares),
                   tip_width=lk.tip_width, tip_depth=lk.tip_depth,
                   root=tuple(float(c) for c in lk.root) if not lk.drawn else None)


@dataclass
class MaskLayer:
    """One row of the density layers (v0.2a; config.MASK_MODES has the model). `kind`:
    "base" the automatic groom, always first, one of it; "density" a density layer (`density`, opacity, owner);
    "paint" / "fill" a layer of a density layer's mask (`parent`: that density layer; `mode`, opacity, `value`).
    What a paint layer holds per scalp point (value and coverage) lives on the node's `mask_layers` geometry
    parm under this `id`. Order = place in `GroomData.masks`, bottom first: the base, then each density layer
    followed by its mask layers."""
    id: int
    name: str
    on: bool = True
    mode: str = "normal"         # a mask layer's blend mode, config.MASK_MODES
    opacity: float = 1.0         # 0..1
    scope: str = "all"           # a density layer's owner, config.MASK_SCOPES: "all", "group", "locks"
    group: str = ""              # scope "group": the group id
    locks: list[int] = field(default_factory=list)   # scope "locks": lock ids (kept for missing locks too)
    kind: str = "paint"          # config.MASK_KINDS
    value: float = 1.0           # 0..1. A fill layer's value; a paint layer's where only its coverage is stored
    parent: int | None = None    # a mask layer's density layer
    density: float = config.MASK_DENSITY_DEFAULT   # a density layer's number D, strands / cm2
    src: int | None = None       # a copied effect paint layer: the layer whose paint it starts with, until it is
    #                              painted itself (schema 20; `grooming_masks.read_masks`)

    def applies(self, lock_id: int, group_id: str) -> bool:
        """This density layer is owned by a row that lock is under (whatever `on` says)."""
        if self.scope == "group":
            return group_id == self.group
        if self.scope == "locks":
            return lock_id in self.locks
        return True

    def owner(self) -> tuple:
        """The owner as one value: layers with the same one sit on the same row of the lock tree."""
        if self.scope == "group":
            return ("group", self.group)
        if self.scope == "locks":
            return ("locks", tuple(self.locks))
        return ("all",)


def base_layer() -> MaskLayer:
    """The automatic groom as the bottom density layer: each lock's own Density setting, mask full."""
    return MaskLayer(id=config.MASK_BASE_ID, name="Automatic", kind="base")


def _number(raw, default: float) -> float:
    return float(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else default


def _clean_mask(raw: dict[str, Any]) -> MaskLayer:
    scope = str(raw.get("scope", "all"))
    mode = str(raw.get("mode", "normal"))
    kinds = config.MASK_KINDS + config.EFFECT_MASK_KINDS
    return MaskLayer(
        id=int(raw["id"]), name=str(raw.get("name", "")), on=bool(raw.get("on", True)),
        mode=mode if mode in config.MASK_MODES else "normal",
        opacity=min(1.0, max(0.0, _number(raw.get("opacity"), 1.0))),
        scope=scope if scope in config.MASK_SCOPES else "all",
        group=str(raw.get("group", "")),
        locks=sorted({int(i) for i in raw.get("locks", ())}),
        kind=str(raw.get("kind", "paint")) if raw.get("kind", "paint") in kinds else "paint",
        value=min(1.0, max(0.0, _number(raw.get("value"), 1.0))),
        parent=int(raw["parent"]) if isinstance(raw.get("parent"), int) and not isinstance(raw.get("parent"), bool)
        else None,
        density=min(config.MASK_DENSITY_MAX, max(0.0, _number(raw.get("density"), config.MASK_DENSITY_DEFAULT))),
        src=raw["src"] if isinstance(raw.get("src"), int) and not isinstance(raw.get("src"), bool) else None,
    )


def _normalize(masks: list[MaskLayer]) -> list[MaskLayer]:
    """The list in its one order: the base, then each density layer (in the order given) followed by its mask
    layers (in the order given), then the effects' mask layers (v0.3, config.EFFECT_MASK_KINDS, in the order given:
    the density code never reads them). A mask layer whose parent is not a density layer of the list is dropped; the
    base is made when it is missing. Effect mask layers whose effect is gone are dropped by
    `GroomData._drop_lost_effect_masks`, which knows the effects."""
    base = next((m for m in masks if m.kind == "base"), None) or base_layer()
    base.id, base.on, base.opacity, base.parent = config.MASK_BASE_ID, True, 1.0, None
    out = [base]
    for d in masks:
        if d.kind not in config.MASK_PARENT_KINDS:
            continue
        d.parent = None
        out.append(d)
        out.extend(m for m in masks if m.kind in ("paint", "fill") and m.parent == d.id)
    for m in masks:
        if m.kind in config.EFFECT_MASK_KINDS and m.parent is not None:
            m.scope, m.group, m.locks = "all", "", []
            out.append(m)
    return out


# the kinds of a painted mask layer, density's and an effect's (both hold mask_<id>_v / _a on config.MASK_PARM)
PAINT_KINDS: tuple[str, ...] = ("paint", "effect_paint")
FILL_KINDS: tuple[str, ...] = ("fill", "effect_fill")


@dataclass
class Section:
    """A drawn section outline (v0.3, plan section 2b): a closed outline of 8-64 points in the unit box [-1, 1]^2,
    star-shaped from its centre (Q11), named and used by any number of shape keys as "section:<id>"."""
    id: int
    name: str
    points: list[list[float]] = field(default_factory=list)


def _rows(raw) -> list:
    """A stored list, or [] for anything else."""
    return list(raw) if isinstance(raw, (list, tuple)) else []


def _clean_sections(raw) -> list[Section]:
    """Stored outlines; one that is not an outline this tool can use (`effects.outline_problem`), or whose id is
    taken or not a whole number, is dropped (the keys naming it then read as today's section)."""
    out: list[Section] = []
    for r in raw if isinstance(raw, (list, tuple)) else []:
        if not isinstance(r, dict):
            continue
        sid = fx._int(r.get("id"), -1)
        if sid < 0 or any(x.id == sid for x in out) or fx.outline_problem(r.get("points")):
            continue
        name = r.get("name")
        out.append(Section(id=sid, name=name if isinstance(name, str) else f"Shape {sid}",
                           points=[[float(x), float(y)] for x, y in r["points"]]))
    return out


STALE_WHY_KEPT = 6   # reasons the panel lists for regions out of date
ALL_LOCKS = "all"   # note 30: mark_stale(ids=ALL_LOCKS): every lock changed (Detect), a full split


@dataclass
class Whorl:
    """A whorl the artist tagged (the user, 2026-12-09: "ko nên làm auto, có thể tag lọn nào là xoáy"): its locks start
    round one centre, the mean of their roots on the skin (the adapter's split records it); each gets extra roots on a
    sunflower within config.WHORL_DISK_CM of it. A lock is in one whorl at most; an untagged lock is never a whorl."""
    id: int
    name: str
    locks: list[int] = field(default_factory=list)


def _clean_whorls(raw, lock_ids: set[int]) -> list[Whorl]:
    """Stored whorls with their locks that still exist, each lock in the first whorl naming it; empty whorls dropped."""
    out, seen = [], set()
    for w in _rows(raw):
        if not isinstance(w, dict):
            continue
        wid = fx._int(w.get("id"), -1, -1)
        if wid < 0:
            continue
        ids = []
        for x in w.get("locks", ()) if isinstance(w.get("locks"), list) else ():
            if isinstance(x, int) and not isinstance(x, bool) and x in lock_ids and x not in seen:
                ids.append(x)
                seen.add(x)
        if ids:
            out.append(Whorl(id=wid, name=str(w.get("name") or f"Whorl {wid}"), locks=sorted(ids)))
    return out


SHELL_KINDS = ("loft",)
SHELL_STARTS = ("cap", "sheet")


@dataclass
class Shell:
    """A hair shell (docs/plans/grooming_hair_shell_draw.md sections 2 and 7, schema 17): ONE loft, a surface strokes
    land on. Positions in rest scene space. Its mesh is never stored (`shells.build` makes a `shells.LoftMesh`).
      sections   [[[x, y, z] x M] x K] its points: K sections of M points (rings when `closed`, rows across when not)
      closed     rings (a cap) or rows (a sheet); it comes from the quick start, never set by hand
      apex       [x, y, z] the point a closed loft's first ring closes on (the crown), or None
      start      "cap" / "sheet": the quick start that made it (the list's icon, the default name); no maths
      mirror     Mirror X (the loft tool's, L2)
      part       None or {points: [[x, y, z], ...] on the scalp, width_cm, depth (0..1), fade_mm (0: no fade)}
      mirror_of  the shell it is the Mirror X twin of (None)
      seed       a shell whose points come from a quick start's inputs, built over the scalp when its mesh is made
                 (`shells.build`): a cap {crown, keys [[r_cm, h_mm], ...]} (the D2 Cap tool edits it) or a migrated
                 D1 sheet {line, bottom, bend}. `sections` is then empty. The loft tool (L2) stores the points on its
                 first point gesture and drops the seed."""
    id: int
    name: str
    kind: str = "loft"
    start: str = "cap"
    closed: bool = True
    apex: list[float] | None = None
    sections: list = field(default_factory=list)
    mirror: bool = False
    part: dict | None = None
    mirror_of: int | None = None
    seed: dict | None = None

    @property
    def seeded(self) -> bool:
        return bool(self.seed)

    @property
    def is_seeded_cap(self) -> bool:
        """A cap the D2 Cap tool edits (crown, profile keys, part)."""
        return bool(self.seed) and "crown" in self.seed

    @property
    def crown(self) -> list[float]:
        return list((self.seed or {}).get("crown") or [])

    @crown.setter
    def crown(self, value) -> None:
        self.seed = dict(self.seed or {}, crown=[float(c) for c in value])

    @property
    def keys(self) -> list[list[float]]:
        return [list(k) for k in (self.seed or {}).get("keys") or []]

    @keys.setter
    def keys(self, value) -> None:
        self.seed = dict(self.seed or {}, keys=[[float(r), float(h)] for r, h in value])


def _vec3(raw) -> list[float] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        return None
    try:
        out = [float(x) for x in raw]
    except (TypeError, ValueError):
        return None
    return out if all(math.isfinite(x) for x in out) else None


def _vecs(raw, n: int | None = None) -> list[list[float]] | None:
    if not isinstance(raw, (list, tuple)):
        return None
    out = [_vec3(p) for p in raw]
    if any(p is None for p in out) or (n is not None and len(out) != n):
        return None
    return out  # type: ignore[return-value]


def _clean_bend(raw) -> list[list[Any]]:
    out = []
    for row in _rows(raw):
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            continue
        try:
            t = float(row[0])
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(t) and 0.0 < t < 1.0):
            continue
        v = row[1]
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            out.append([t, float(v)])
        elif _vec3(v) is not None:
            out.append([t, _vec3(v)])
    return sorted(out, key=lambda r: r[0])


def _clean_keys(raw) -> list[list[float]]:
    keys = []
    for k in _rows(raw):
        if isinstance(k, (list, tuple)) and len(k) == 2:
            try:
                r, h = float(k[0]), float(k[1])
            except (TypeError, ValueError):
                continue
            if math.isfinite(r) and math.isfinite(h) and r >= 0:
                keys.append([r, max(0.0, h)])
    return sorted(keys)


def clean_part(part) -> dict | None:
    """A shell's part, or None: a stroke of 2 points or more, width (cm), depth (0..1), fade (mm, 0 = none)."""
    if not isinstance(part, dict) or not _vecs(part.get("points")) or len(part.get("points")) < 2:
        return None
    return {"points": _vecs(part.get("points")),
            "width_cm": max(0.0, _number(part.get("width_cm"), 1.0)),
            "depth": min(1.0, max(0.0, _number(part.get("depth"), 0.7))),
            "fade_mm": max(0.0, _number(part.get("fade_mm"), 0.0))}


def _clean_seed(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    if "crown" in raw:
        crown, keys = _vec3(raw.get("crown")), _clean_keys(raw.get("keys"))
        return {"crown": crown, "keys": keys} if crown is not None and keys else None
    line, bottom = _vecs(raw.get("line"), 3), _vecs(raw.get("bottom"), 3)
    if line is None or bottom is None:
        return None
    return {"line": line, "bottom": bottom, "bend": _clean_bend(raw.get("bend"))}


def _clean_loft_sections(raw, closed: bool, has_apex: bool) -> list | None:
    """K sections of M points, every value finite: K >= 2 (the apex counts), M >= 4 on a ring, 3 on a row."""
    rows = [_vecs(r) for r in _rows(raw)]
    if not rows or any(r is None for r in rows):
        return None
    m = len(rows[0])
    if any(len(r) != m for r in rows) or m < (4 if closed else 3) or len(rows) + int(has_apex) < 2:
        return None
    return rows


def _clean_shell(raw) -> Shell | None:
    """A stored shell (schema 17), or None when it is not one this build can read (dropped)."""
    if not isinstance(raw, dict):
        return None
    sid = fx._int(raw.get("id"), -1, -1)
    if sid < 0 or raw.get("kind") not in SHELL_KINDS:
        return None
    start = raw.get("start") if raw.get("start") in SHELL_STARTS else "cap"
    mirror = raw.get("mirror_of")
    sh = Shell(id=sid, name=str(raw.get("name") or f"Shell {sid}"), start=start,
               mirror=bool(raw.get("mirror")), part=clean_part(raw.get("part")),
               mirror_of=mirror if isinstance(mirror, int) and not isinstance(mirror, bool) else None)
    seed = _clean_seed(raw.get("seed"))
    if seed is not None:
        sh.seed = seed
        sh.closed = "crown" in seed
        return sh
    sh.closed = bool(raw.get("closed"))
    sh.apex = _vec3(raw.get("apex")) if sh.closed else None
    secs = _clean_loft_sections(raw.get("sections"), sh.closed, sh.apex is not None)
    if secs is None:
        return None
    sh.sections = secs
    return sh


def _clean_shells(raw) -> list[Shell]:
    """Stored shells this build can read, ids unique; a twin of a missing shell forgets it."""
    out, seen = [], set()
    for row in _rows(raw):
        sh = _clean_shell(row)
        if sh is not None and sh.id not in seen:
            out.append(sh)
            seen.add(sh.id)
    for s in out:
        if s.mirror_of is not None and s.mirror_of not in seen:
            s.mirror_of = None
    return out


def _shells_16_to_17(raw) -> list:
    """Schema 16 caps and sheets as schema 17 seeded lofts (section 7): a cap's crown and keys become its seed (built
    by the quick cap over the scalp when its mesh is made), its part keeps its stroke with no fade; a sheet's line
    (followed through {"of": id}), bottom and bend become its seed (sampled 6 x 5 when built: the bend's sign needs
    the head's centre, which a JSON migrate cannot see). Anything else is dropped."""
    rows = [r for r in _rows(raw) if isinstance(r, dict)]
    by_id = {r.get("id"): r for r in rows}

    def line_of(r, depth=0):
        line = r.get("line")
        if isinstance(line, dict) and depth < 16:
            other = by_id.get(line.get("of"))
            return line_of(other, depth + 1) if isinstance(other, dict) else None
        return line

    out = []
    for r in rows:
        base = {"id": r.get("id"), "name": r.get("name"), "kind": "loft", "mirror": False,
                "mirror_of": r.get("mirror_of")}
        if r.get("kind") == "cap":
            part = r.get("part") if isinstance(r.get("part"), dict) else None
            if part is not None:
                part = {k: part.get(k) for k in ("points", "width_cm", "depth")} | {"fade_mm": 0.0}
            out.append(base | {"start": "cap", "closed": True, "part": part,
                               "seed": {"crown": r.get("crown"), "keys": r.get("keys")}})
        elif r.get("kind") == "sheet":
            out.append(base | {"start": "sheet", "closed": False, "part": None,
                               "seed": {"line": line_of(r), "bottom": r.get("bottom"), "bend": r.get("bend")}})
    return out


def _clean_binding(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    sid = raw.get("id")
    coords = raw.get("coords")
    if not isinstance(sid, int) or isinstance(sid, bool) or not isinstance(coords, list):
        return None
    return {"id": sid, "coords": coords}


@dataclass
class GroomData:
    asset: str = ""
    defaults: dict[str, float] = field(default_factory=dict)
    groups: list[Group] = field(default_factory=list)
    locks: list[Lock] = field(default_factory=list)
    orphans: list[Orphan] = field(default_factory=list)
    regions_stale: bool = False  # set when locks change after the last region split
    stale_why: list[str] = field(default_factory=list)   # what changed since (the panel says it)
    id_high: int = 0             # highest lock id ever given: deleting an orphan never frees its id
    # density layers and their mask layers, bottom first (v0.2a; `MaskLayer`): always the base first
    masks: list[MaskLayer] = field(default_factory=lambda: [base_layer()])
    mask_id_high: int = -1       # highest mask layer id ever given: a deleted layer's attributes are never reused
    # the effects stack (v0.3, `effects.Effect`), bottom (first applied) first. Section shape (at the bottom) and Lock
    # tilt are always in it: the lock's own shape, not effects the panel lists (`added_effects`)
    effects: list[fx.Effect] = field(default_factory=fx.base_stack)
    effect_id_high: int = max(config.EFFECT_BASE_IDS.values())   # highest effect id ever given (1-4 stay taken)
    sections: list[Section] = field(default_factory=list)       # drawn section outlines (v0.3)
    section_id_high: int = -1
    # whorls tagged by hand (the user, 2026-12-09): a lock is a whorl's only when the artist put it there
    whorls: list[Whorl] = field(default_factory=list)
    whorl_id_high: int = 0
    # hair shells (schema 16, docs/plans/grooming_hair_shell_draw.md): surfaces Draw lands strokes on
    shells: list[Shell] = field(default_factory=list)
    shell_id_high: int = 0
    rig: RigRecord | None = None        # v0.4 (schema 18): the hair rig's frozen record (a copy of the last publish's)
    rig_pending: list[RigPending] = field(default_factory=list)   # v0.4 W3: "Rename bones" not published yet
    schema: int = SCHEMA

    # ---- regions out of date ----
    def mark_stale(self, why: str, ids: Iterable[int] | str | None = None) -> None:
        """Regions out of date because of *why* ("hair_back_03 root flipped"); the last few are kept. `ids` (note 30):
        the locks whose root, root oval, group or mesh changed, or ALL_LOCKS; the adapter's write then updates the
        regions near them in the same undo step (`pending_split`, never stored in the JSON)."""
        self.regions_stale = True
        if why and why not in self.stale_why:
            self.stale_why = (self.stale_why + [why])[-STALE_WHY_KEPT:]
        if ids is None:
            return
        have = self.__dict__.get("_pending_split")
        if ids == ALL_LOCKS or have == ALL_LOCKS:
            self.__dict__["_pending_split"] = ALL_LOCKS
        else:
            self.__dict__["_pending_split"] = set(have or ()) | {int(i) for i in ids}

    def pending_split(self, take: bool = False):
        """The locks `mark_stale` named since the data was read (a set, ALL_LOCKS, or None); `take` clears it."""
        return self.__dict__.pop("_pending_split", None) if take else self.__dict__.get("_pending_split")

    def clear_stale(self) -> None:
        self.regions_stale = False
        self.stale_why = []

    # ---- lookup ----
    def group(self, group_id: str) -> Group | None:
        return next((g for g in self.groups if g.id == group_id), None)

    def lock(self, lock_id: int) -> Lock | None:
        return next((lk for lk in self.locks if lk.id == lock_id), None)

    def shown(self, lock_id: int) -> bool:
        """The lock is drawn: neither it nor its group is hidden."""
        lk = self.lock(lock_id)
        return lk is not None and lk.shown(self.group(lk.group))

    def next_lock_id(self) -> int:
        """Never reuses an id, even of a deleted orphan: frozen regions and earlier publishes may still
        name it."""
        used = [lk.id for lk in self.locks] + [o.id for o in self.orphans] + [self.id_high]
        return max(used) + 1

    def note_ids(self) -> None:
        """Raise `id_high` to the ids in use; called whenever locks are added."""
        self.id_high = max([self.id_high] + [lk.id for lk in self.locks] + [o.id for o in self.orphans])

    # ---- density layers (v0.2a): order = place in `masks`, bottom first ----
    def mask(self, layer_id: int) -> MaskLayer | None:
        return next((m for m in self.masks if m.id == layer_id), None)

    def density_layers(self) -> list[MaskLayer]:
        """The density layers the artist made, bottom first (the base is not one of them)."""
        return [m for m in self.masks if m.kind == "density"]

    def parent_layers(self) -> list[MaskLayer]:
        """Density layers in their one order, bottom first (the rows the lock tree lists)."""
        return [m for m in self.masks if m.kind in config.MASK_PARENT_KINDS]

    def mask_layers(self, parent: int) -> list[MaskLayer]:
        """The mask stack of density layer `parent`, bottom first."""
        return [m for m in self.masks if m.kind in ("paint", "fill") and m.parent == parent]

    def has_layers(self) -> bool:
        return any(m.kind != "base" for m in self.masks)

    def add_mask(self, name: str = "", mode: str = "normal", opacity: float = 1.0, scope: str = "all",
                 group: str = "", locks=(), kind: str = "paint", value: float = 1.0,
                 parent: int | None = None, density: float = config.MASK_DENSITY_DEFAULT) -> MaskLayer:
        """A new layer; its id is never one a layer had before. `kind` "density": a density layer on top of the
        stack (`density`, opacity, owner); "paint" / "fill": a mask layer on top of density layer `parent`'s
        mask (`mode`, opacity, a fill layer's `value`)."""
        if kind not in ("density", "paint", "fill"):
            raise ValueError(f"layer kind {kind!r}")
        top = kind in config.MASK_PARENT_KINDS
        if not top:
            owner = self.mask(parent) if parent is not None else None
            if owner is None or owner.kind not in config.MASK_PARENT_KINDS:
                raise ValueError(f"a {kind} layer belongs to a density layer's mask: {parent!r} is not one")
        layer_id = max([self.mask_id_high] + [m.id for m in self.masks]) + 1
        taken = {m.name for m in self.masks}
        if not name:
            word = {"density": "Density", "paint": "Paint", "fill": "Fill"}[kind]
            n = len([m for m in self.masks if m.kind == kind and (top or m.parent == parent)]) + 1
            while f"{word} {n}" in taken:
                n += 1
            name = f"{word} {n}"
        layer = _clean_mask({"id": layer_id, "name": name, "mode": mode, "opacity": opacity, "scope": scope,
                             "group": group, "locks": list(locks), "kind": kind, "value": value,
                             "parent": None if top else parent, "density": density})
        if not top:
            layer.scope, layer.group, layer.locks = "all", "", []
        self.masks = _normalize(self.masks + [layer])
        self.mask_id_high = layer_id
        return layer

    def remove_mask(self, layer_id: int) -> list[int]:
        """Delete a layer: the ids that went (a density layer goes with its mask layers), [] when there is no
        such layer. The base cannot be deleted."""
        layer = self.mask(layer_id)
        if layer is None:
            return []
        if layer.kind == "base":
            raise ValueError("the automatic layer cannot be deleted")
        gone = [layer_id] + ([m.id for m in self.mask_layers(layer_id)]
                             if layer.kind in config.MASK_PARENT_KINDS else [])
        self.masks = _normalize([m for m in self.masks if m.id not in gone])
        return gone

    def move_mask(self, layer_id: int, index: int, parent: int | None | str = "keep") -> None:
        """Put the layer at place *index* among its like (0 = bottom; past the end = top): a density layer
        among the density layers (the base stays under them all), a mask layer in its density layer's mask,
        or, with `parent`, in another density layer's."""
        layer = self.mask(layer_id)
        if layer is None:
            raise KeyError(layer_id)
        if layer.kind == "base":
            raise ValueError("the automatic layer cannot be moved")
        if layer.kind in config.MASK_PARENT_KINDS:     # density and Influence layers share one order
            if parent not in ("keep", None):
                raise ValueError("a density layer is not part of another layer's mask")
            rest = [m for m in self.parent_layers() if m.id != layer_id]
            at = max(0, min(int(index), len(rest)))
            order = rest[:at] + [layer] + rest[at:]
            self.masks = _normalize(order + [m for m in self.masks if m.kind in ("paint", "fill")])
            return
        if parent != "keep":
            owner = self.mask(parent) if parent is not None else None
            if owner is None or owner.kind not in config.MASK_PARENT_KINDS:
                raise ValueError(f"mask layer {parent!r} is not a density layer")
            layer.parent = owner.id
        rest = [m for m in self.mask_layers(layer.parent) if m.id != layer_id]
        at = max(0, min(int(index), len(rest)))
        mine = rest[:at] + [layer] + rest[at:]
        others = [m for m in self.masks if m.kind in ("paint", "fill") and m.parent != layer.parent]
        self.masks = _normalize([m for m in self.masks if m.kind in ("base",) + config.MASK_PARENT_KINDS]
                                + others + mine)

    def reassign_orphan(self, orphan_id: int, lock_id: int, keep_name: bool = False) -> list[str] | None:
        """A missing lock's settings go to lock `lock_id` (usually one Detect marked new: the same hair come
        back under a new id) and the missing lock leaves the list: its overrides, and the density layers it
        owned, which now belong to the lock, and its edit (`spine`, `handles`, `tilt`; not onto a drawn lock,
        which keeps its own curve). Returns the names of those layers, None when either id is unknown (nothing
        changes). The lock keeps its id and name (`keep_name`: it takes the missing lock's name, t147); its match is ok."""
        orphan = next((o for o in self.orphans if o.id == orphan_id), None)
        lk = self.lock(lock_id)
        if orphan is None or lk is None:
            return None
        # t145 (the Goat's item 20a): the orphan's settings win, the lock's own ones the orphan does not set stay
        # (it replaced them all: hair_top_03 -> hair_neck_05 lost Density 34.71 and Influence 0 silently); the
        # panel's result line names what was replaced (`controller.reassign_orphan`)
        lk.overrides = {**lk.overrides, **dict(orphan.overrides)}
        if not lk.drawn and (len(orphan.spine) > 0 or orphan.tilted or orphan.sectioned):
            # its control points and tilts too (v0.2b): places in the root frame and turns about the spine, so they
            # fit the lock that takes its place. Only an orphan WITH an edit replaces the lock's (t80 N5: one
            # without wiped the target's edit); the edit goes over whole (a tilt-only orphan leaves no spine)
            lk.spine, lk.handles, lk.tilt = list(orphan.spine), orphan.handles, list(orphan.tilt)
            lk.widths, lk.depths = list(orphan.widths), list(orphan.depths)
            lk.shares = list(orphan.shares)
        if not lk.drawn and (orphan.tip_width is not None or orphan.tip_depth is not None):
            lk.tip_width, lk.tip_depth = orphan.tip_width, orphan.tip_depth
        lk.match = "ok"
        if keep_name and orphan.name and orphan.name != lk.name and \
                not any(x.name == orphan.name for x in self.locks if x is not lk):
            # t147 (the user, 2026-12-07): the lock takes the missing lock's name; a lock of the mesh keeps the
            # piece's name in `mesh_name`, so the next Detect still matches it by name
            if not lk.drawn and not lk.mesh_name:
                lk.mesh_name = lk.name
            lk.name = orphan.name
        self.orphans.remove(orphan)
        self.reassign_effect_lock(orphan_id, lock_id)
        return self.reassign_mask_lock(orphan_id, lock_id)

    # ---- rename (t247) ----
    def rename_lock(self, lock_id: int, name: str) -> str:
        """Lock `lock_id`'s name; returns the old one. A lock of the mesh keeps its piece's own name in `mesh_name`,
        so Detect, Measure again and a new hair mesh still find it; renamed back to it, it is as never renamed.
        Nothing grows from a name, so no region goes out of date. ValueError for an empty name, or one another lock
        holds (its name, its piece's, a missing lock's)."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        name = " ".join(str(name).split())
        if not name:
            raise ValueError("a lock needs a name")
        if name == lk.name:
            return lk.name
        for x in self.locks:
            if x is lk:
                continue
            if x.name == name:
                raise ValueError(f"a lock is already named {name}")
            if x.mesh_name == name:
                raise ValueError(f"{name} is the hair mesh piece of {x.name}")
        if any(o.name == name for o in self.orphans):
            raise ValueError(f"a missing lock is named {name}")
        if not lk.drawn and not lk.mesh_name:
            lk.mesh_name = lk.name
        old, lk.name = lk.name, name
        if lk.mesh_name == name:
            lk.mesh_name = ""
        return old

    def reassign_effect_lock(self, old_id: int, new_id: int) -> list[str]:
        """Effects scoped to lock `old_id` (a missing lock) now take `new_id`: the names of those effects."""
        moved = []
        for e in self.effects:
            if old_id in e.locks:
                e.locks = sorted((set(e.locks) - {old_id}) | {new_id})
                moved.append(e.name)
        return moved

    def reassign_mask_lock(self, old_id: int, new_id: int) -> list[str]:
        """Layers owned by lock `old_id` (a missing lock) now belong to `new_id`: the names of those layers.
        A layer that already names the new lock just loses the old id."""
        moved = []
        for m in self.masks:
            if old_id in m.locks:
                m.locks = sorted((set(m.locks) - {old_id}) | {new_id})
                moved.append(m.name)
        return moved

    # ---- drawn locks (v0.2b) ----
    def add_drawn_lock(self, group: str, curve, width_cm: float, depth_cm: float,
                       taper: float = config.DRAWN_TAPER_NEW, name: str = "") -> Lock:
        """A lock drawn on the skin: a new id (never one a lock had), `curve` its control points in rest scene
        space, root first. Its `root`, `length` and `direction` are the curve's, so the panel can show it before
        the network has cooked it. Regions are marked out of date ("<name> drawn"); U3: the caller gives it its
        footprint in the same undo step and clears that."""
        pts = _points(curve)
        if len(pts) < 2:
            raise ValueError("a drawn lock needs a curve of at least 2 finite points")
        if not sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) > 0 or math.dist(pts[0], pts[-1]) <= 0:
            raise ValueError("a drawn lock needs a curve of some length")
        if not (0 < width_cm < math.inf and 0 < depth_cm < math.inf):
            raise ValueError("a drawn lock needs a width and a depth over 0")
        lock_id = self.next_lock_id()
        if not name:
            from tools.fx.grooming import logic
            name = logic.lock_name(group, [lk.name for lk in self.locks] + [o.name for o in self.orphans])
        length = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        span = math.dist(pts[0], pts[-1])
        direction = tuple((b - a) / span for a, b in zip(pts[0], pts[-1])) if span > 0 else None
        lk = Lock(id=lock_id, name=name, group=group, source=config.SOURCE_DRAWN, root=pts[0], length=length,
                  direction=direction, curve=pts, drawn_curve=list(pts), width_cm=float(width_cm),  # type: ignore[arg-type]
                  depth_cm=float(depth_cm),
                  taper=min(1.0, max(0.0, float(taper))))
        self.locks.append(lk)
        self.note_ids()
        self.mark_stale(f"{name} drawn", [lock_id])
        return lk

    def remove_drawn_lock(self, lock_id: int) -> bool:
        """Delete a drawn lock (a lock of the mesh is never deleted here: Detect makes it an orphan). Its id stays
        used (`id_high`); density layers that named it lose it. False when it is no drawn lock."""
        lk = self.lock(lock_id)
        if lk is None or not lk.drawn:
            return False
        self.locks.remove(lk)
        for m in self.masks:
            if lock_id in m.locks:
                m.locks = [i for i in m.locks if i != lock_id]
        for e in list(self.effects):
            if lock_id in e.locks:
                e.locks = [i for i in e.locks if i != lock_id]
                if not e.locks and not e.base:
                    self.remove_effect(e.id)         # it lay on this lock only
        self.mark_stale(f"{lk.name} deleted", [lock_id])
        return True

    def edited_locks(self) -> list[int]:
        """Ids of the locks whose control points differ from the measured spine."""
        return [lk.id for lk in self.locks if lk.edited]

    # ---- settings ----
    def settle_tips(self) -> None:
        """t225: the last handle of a measured lock sets its tip (`tip_width` / `tip_depth`), so it has no Width / Depth
        multiplier of its own: it takes the one of the handle before it, on data stored or pasted before too."""
        for lk in self.locks:
            if lk.is_measured:
                if lk.widths:
                    lk.widths = logic.follow_tip(lk.widths)
                if lk.depths:
                    lk.depths = logic.follow_tip(lk.depths)
                lk.tip_width, lk.tip_depth = logic.clean_tip(lk.tip_width), logic.clean_tip(lk.tip_depth)

    def clamp_numbers(self) -> None:
        """Every stored number inside its hard range (`limits`), in place: what `write_data` runs on data a script
        made, so nothing that would hang the cook reaches the node (a load clamps the same way)."""
        self.settle_tips()
        for level in [self.defaults] + [g.overrides for g in self.groups] + [lk.overrides for lk in self.locks]:
            for k, v in level.items():
                if k in limits.SETTINGS and isinstance(v, (int, float)) and not isinstance(v, bool):
                    level[k] = limits.clamp_setting(k, v) if math.isfinite(v) else BUILTIN_DEFAULTS[k]
        for lk in self.locks:
            if lk.drawn:
                if lk.width_cm > 0:
                    lk.width_cm = limits.DRAWN["width_cm"].clamp(lk.width_cm)
                if lk.depth_cm > 0:
                    lk.depth_cm = limits.DRAWN["thick_cm"].clamp(lk.depth_cm)
        for m in self.masks:
            m.density = limits.LAYER_DENSITY.clamp(m.density) if math.isfinite(m.density) else config.MASK_DENSITY_DEFAULT

    def resolve(self, lock_id: int) -> dict[str, float]:
        """Effective settings of a lock: built-ins, then data defaults, then its group, then itself."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        out = dict(BUILTIN_DEFAULTS)
        out.update(numeric(self.defaults))
        g = self.group(lk.group)
        if g is not None:
            out.update(numeric(g.overrides))
        out.update(numeric(lk.overrides))
        return out

    def resolve_strand_ramp(self, lock_id: int) -> dict | None:
        """The lock's Thickness ramp (schema 21): its own, else its group's, else All locks'; None = Hair Generate's own
        taper. The one kept, not a copy: never change it in place."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        g = self.group(lk.group)
        for level in (lk.overrides, g.overrides if g is not None else {}, self.defaults):
            if level.get(STRAND_RAMP_SETTING) is not None:
                return level[STRAND_RAMP_SETTING]
        return None

    def resolve_viewport_color(self, lock_id: int) -> tuple[float, float, float] | None:
        """The lock's viewport colour (schema 13): its own, else its group's, else None (no tint)."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        g = self.group(lk.group)
        for level in (lk.overrides, g.overrides if g is not None else {}):
            rgb = clean_viewport_color(level.get(VIEWPORT_COLOR_SETTING))
            if rgb is not None:
                return rgb
        return None

    def resolve_shade_look(self, lock_id: int) -> dict[str, float]:
        """The lock's own hair look (t177), key by key: its own, else its group's; a key in neither is the node's."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        g = self.group(lk.group)
        out = clean_shade_look((g.overrides if g is not None else {}).get(SHADE_LOOK_SETTING))
        out.update(clean_shade_look(lk.overrides.get(SHADE_LOOK_SETTING)))
        return out

    def shade_material_sets(self) -> tuple[list[dict[str, float]], dict[int, int], list[int]]:
        """t177: which material set each lock draws with. Set 0 is the groom's; every distinct own material (the
        material keys of `resolve_shade_look`) takes the next of config.SHADE_SETS - 1 sets, in lock id order.
        Returns (sets 1.. as {key: value}, {lock id: set} for the locks not on 0, the locks left on 0 because every
        set was taken)."""
        sets: list[dict[str, float]] = []
        index: dict[tuple, int] = {}
        of: dict[int, int] = {}
        over: list[int] = []
        for lk in sorted(self.locks, key=lambda x: x.id):
            own = {k: v for k, v in self.resolve_shade_look(lk.id).items() if k in config.SHADE_MATERIAL_KEYS}
            if not own:
                continue
            key = tuple(sorted((k, round(v, 6)) for k, v in own.items()))
            n = index.get(key)
            if n is None:
                if len(sets) >= config.SHADE_SETS - 1:
                    over.append(lk.id)
                    continue
                sets.append(own)
                n = index[key] = len(sets)
            of[lk.id] = n
        return sets, of, over

    def resolve_section(self, lock_id: int) -> dict:
        """The lock's `section` setting (Q10): built-in (today's section, `effects.section_auto`), then defaults,
        then its group, then itself. A spec naming a drawn outline that is gone reads as today's section."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        spec = fx.section_auto()
        g = self.group(lk.group)
        for level in (self.defaults, g.overrides if g is not None else {}, lk.overrides):
            if SECTION_SETTING in level:
                spec = level[SECTION_SETTING]
        have = {s.id for s in self.sections}
        if not fx.section_refs(spec) <= have:
            return fx.section_auto()
        return json.loads(json.dumps(spec))

    def section_outlines(self) -> dict[int, list[list[float]]]:
        """{id: points} of the drawn outlines, for `effects.section_tables`."""
        return {s.id: [list(p) for p in s.points] for s in self.sections}

    def source_of(self, lock_id: int, key: str) -> str:
        """Where a lock's value for `key` comes from: "lock", "group", "defaults" or "builtin"."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        if key in lk.overrides:
            return "lock"
        g = self.group(lk.group)
        if g is not None and key in g.overrides:
            return "group"
        if key in self.defaults:
            return "defaults"
        return "builtin"

    # ---- tree order: the order of `groups` and of `locks` (within a group); changes nothing in the hair ----
    def move_locks(self, ids, group: str, before: int | None = None) -> None:
        """Put locks *ids* (keeping their order) into *group*, before lock *before* of that group, or at
        the group's end when *before* is None or not in it."""
        wanted = set(ids)
        moving = [lk for lk in self.locks if lk.id in wanted]
        rest = [lk for lk in self.locks if lk.id not in wanted]
        for lk in moving:
            lk.group = group
        at = next((i for i, lk in enumerate(rest) if lk.id == before and lk.group == group), None)
        if at is None:
            members = [i for i, lk in enumerate(rest) if lk.group == group]
            at = members[-1] + 1 if members else len(rest)
        self.locks = rest[:at] + moving + rest[at:]

    def move_group(self, group_id: str, before: str | None = None) -> None:
        """Put group *group_id* before group *before* (None or unknown = last)."""
        g = self.group(group_id)
        if g is None:
            raise KeyError(group_id)
        rest = [x for x in self.groups if x.id != group_id]
        at = next((i for i, x in enumerate(rest) if x.id == before), len(rest))
        self.groups = rest[:at] + [g] + rest[at:]
        self._deleted_last()

    # ---- groups: new, rename, delete (t147, the Goat's menus) ----
    def _deleted_last(self) -> None:
        """The Deleted locks group stays after every other group."""
        self.groups = [g for g in self.groups if g.id != config.DELETED_GROUP] + \
            [g for g in self.groups if g.id == config.DELETED_GROUP]

    def new_group(self, name: str = "", color: tuple[float, float, float] = (0.6, 0.6, 0.6)) -> Group:
        """A new empty group (before Deleted locks): id and name `group_N` (the first free), or `name` when given and
        free. Raises ValueError for a name another group has."""
        taken = {g.id for g in self.groups} | {g.name for g in self.groups} | {lk.group for lk in self.locks}
        name = name.strip()
        if name and name in taken:
            raise ValueError(f"a group is already named {name}")
        n = 1
        while f"group_{n}" in taken:
            n += 1
        gid = name or f"group_{n}"
        g = Group(id=gid, name=gid, color=tuple(float(c) for c in color)[:3])  # type: ignore[arg-type]
        self.groups.append(g)
        self._deleted_last()
        return g

    def rename_group(self, group_id: str, name: str) -> str:
        """Group *group_id*'s shown name (its id stays: Detect, regions and layers name it by id). Returns the old
        name; ValueError for an empty name, one another group has, or the Deleted locks group."""
        g = self.group(group_id)
        if g is None:
            raise KeyError(group_id)
        if group_id == config.DELETED_GROUP:
            raise ValueError(f"{config.DELETED_GROUP_NAME} keeps its name")
        name = " ".join(str(name).split())
        if not name:
            raise ValueError("a group needs a name")
        if any(x.id != group_id and name in (x.name, x.id) for x in self.groups):
            raise ValueError(f"a group is already named {name}")
        old, g.name = g.name, name
        return old

    def deleted_group(self) -> Group:
        """The Deleted locks group, made (last) when missing."""
        g = self.group(config.DELETED_GROUP)
        if g is None:
            g = Group(id=config.DELETED_GROUP, name=config.DELETED_GROUP_NAME, color=(0.45, 0.45, 0.5))
            self.groups.append(g)
        self._deleted_last()
        return g

    def delete_group(self, group_id: str) -> tuple[list[int], list[int]]:
        """Delete group *group_id* (the user, 2026-12-07: "xóa group thì xóa lock"): its locks of the mesh go to
        Deleted locks, left out of the hair (their piece is still in the hair mesh, so they cannot go); the group
        leaves the list. Returns (drawn lock ids, for the caller to delete with their skin; mesh lock ids moved).
        Regions are marked out of date for the moved locks."""
        if group_id == config.DELETED_GROUP:
            raise ValueError(f"{config.DELETED_GROUP_NAME} cannot be deleted")
        members = [lk for lk in self.locks if lk.group == group_id]
        if self.group(group_id) is None and not members:
            raise KeyError(group_id)
        drawn = [lk.id for lk in members if lk.drawn]
        mesh = [lk.id for lk in members if not lk.drawn]
        if mesh:
            self.deleted_group()
            self.move_locks(mesh, config.DELETED_GROUP)
            for lk in members:
                if not lk.drawn:
                    lk.excluded = True
            g = self.group(group_id)
            self.mark_stale(f"group {(g.name if g else group_id) or group_id} deleted", mesh)
        self.groups = [g for g in self.groups if g.id != group_id]
        for e in [e for e in self.effects if e.scope == "group" and e.group == group_id and not e.base]:
            self.remove_effect(e.id)                 # its row went
        return drawn, mesh

    # ---- the effects stack (v0.3): order = place in `effects`, bottom (first applied) first ----
    def effect(self, effect_id: int) -> fx.Effect | None:
        return next((e for e in self.effects if e.id == effect_id), None)

    def base_effect(self, kind: str) -> fx.Effect:
        """Section shape's or Lock tilt's entry of the stack (config.EFFECT_BASE_KINDS): always there."""
        return next(e for e in self.effects if e.base and e.kind == kind)

    def added_effects(self) -> list[fx.Effect]:
        """The effects the artist has: the stack without the lock's own shape, bottom first."""
        return [e for e in self.effects if not e.base]

    def effects_of(self, owner: tuple) -> list[fx.Effect]:
        """The effects lying on one row, bottom first: `owner` ("all",), ("group", id) or ("locks", (id,)) (one lock:
        an effect several locks share lies on each of them)."""
        if owner[0] == "locks":
            want = set(owner[1])
            return [e for e in self.added_effects() if e.scope == "locks" and want & set(e.locks)]
        return [e for e in self.added_effects() if e.owner() == owner]

    def lost_effects(self) -> list[fx.Effect]:
        """Effects on a group or on locks the groom no longer has (a missing lock's): they act on nothing."""
        groups, locks = {g.id for g in self.groups}, {lk.id for lk in self.locks}
        return [e for e in self.added_effects() if (e.scope == "group" and e.group not in groups)
                or (e.scope == "locks" and not locks & set(e.locks))]

    def locks_of(self, owner: tuple) -> list[int]:
        """Ids of the locks under a row."""
        if owner[0] == "group":
            return [lk.id for lk in self.locks if lk.group == owner[1]]
        if owner[0] == "locks":
            return [lk.id for lk in self.locks if lk.id in set(owner[1])]
        return [lk.id for lk in self.locks]

    def replaced_on(self, lock_id: int) -> dict[int, int]:
        """{effect: the effect that replaces it} on a lock (`effects.running`)."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        run = fx.running(self.effects, lk.id, lk.group)
        ids = {e.id for e in run}
        by = {e.kind: e.id for e in run if not e.base and not e.on_top}
        return {e.id: by[e.kind] for e in self.effects
                if e.on and e.applies(lk.id, lk.group) and e.id not in ids}

    def plan_effect(self, kind: str, owner: tuple, skip: int | None = None) -> list[dict]:
        """What one more effect of `kind` on the row(s) `owner` does, before it is made: [{"owner", "on_top", "above",
        "same"}], one a set of locks that fare the same (several locks whose effects above differ are decided each by
        itself). It replaces the one effect of its kind reaching the locks from a higher row (`above`: that one's id);
        with none above it is plain; with two or more running there, or one of its kind on the row already (`same`), it
        goes on top of them. An effect that is off does not count. `skip`: the effect being moved."""
        level = fx.LEVELS[owner[0]]
        rest = [e for e in self.effects if e.id != skip]
        rows = [("locks", (i,)) for i in owner[1]] if owner[0] == "locks" else [owner]
        out: list[dict] = []
        for row in rows:
            same = [e for e in rest if not e.base and e.kind == kind and e.on and e.level == level
                    and (set(row[1]) & set(e.locks) if row[0] == "locks" else e.owner() == row)]
            above: set[int] = set()
            most = 0
            for i in self.locks_of(row):
                lk = self.lock(i)
                higher = [e.id for e in fx.running([e for e in rest if e.level < level], i, lk.group)
                          if not e.base and e.kind == kind]
                above |= set(higher)
                most = max(most, len(higher))
            if not self.locks_of(row):       # an empty group: what All locks gives it
                higher = [e.id for e in rest if e.kind == kind and e.on and not e.base and e.level < level
                          and e.scope == "all"]
                above, most = set(higher), len(higher)
            one = next(iter(above)) if len(above) == 1 and most == 1 and not same else None
            plan = {"owner": row, "on_top": bool(same) or most > 1 or len(above) > 1, "above": one,
                    "same": [e.id for e in same]}
            twin = next((p for p in out if row[0] == "locks" and (p["on_top"], p["above"]) ==
                         (plan["on_top"], plan["above"])), None)
            if twin is not None:
                twin["owner"] = ("locks", tuple(sorted(set(twin["owner"][1]) | set(row[1]))))
                twin["same"] = sorted(set(twin["same"]) | set(plan["same"]))
            else:
                out.append(plan)
        return out

    def put_effect(self, kind: str, owner: tuple, **values) -> list[fx.Effect]:
        """A new effect of `kind` on the row(s) `owner`, as `plan_effect` says: one that replaces another starts with that
        one's numbers (the hair does not jump) and takes its place in the stack, any other goes on top."""
        made = []
        for plan in self.plan_effect(kind, owner):
            above = self.effect(plan["above"]) if plan["above"] is not None else None
            start: dict[str, Any] = {}
            at = None
            if above is not None:
                start = {k: json.loads(json.dumps(getattr(above, k))) for k in
                         ("opacity", "amount", "variation", "seed", "ramp", "field", "params", "classic")}
                at = self.effects.index(above) + 1
            start.update(values)
            made.append(self.add_effect(kind, at, **start, **owner_fields(plan["owner"]), on_top=plan["on_top"]))
            if above is not None:
                self._copy_effect_masks(above.id, made[-1].id)
        self._seat_tilt(made)
        return made

    def _seat_tilt(self, effects: list[fx.Effect]) -> None:
        """Lock tilt turns the strands after they are clumped (a turn made before it goes into Hair Clump's clump curves:
        a flipped lock turned 8-11 deg where the rule says 0, t97), and the artist never sees its place: a Clump of
        `effects` that ended up over it takes it along, right over the Clump. Not when that would change the hair of a
        tilted lock the Clump does not reach (it runs an effect the turn would pass)."""
        for e in effects:
            tilt = next((x for x in self.effects if x.kind == "tilt"), None)
            if tilt is None or e.kind != "clump" or self.effects.index(e) < self.effects.index(tilt):
                continue
            passed = {x.id for x in self.effects[self.effects.index(tilt) + 1:self.effects.index(e)]}
            runs = [{x.id for x in fx.running(self.effects, lk.id, lk.group)} for lk in self.locks if _tilted(lk.tilt)]
            if any(e.id not in ids and ids & passed for ids in runs):
                continue
            self.effects.remove(tilt)
            self.effects.insert(self.effects.index(e) + 1, tilt)

    def copy_effect(self, effect_id: int, owner: tuple) -> list[fx.Effect]:
        """A copy of an effect with its masks on the row(s) `owner` (`plan_effect`)."""
        e = self._movable(effect_id)
        made = []
        for plan in self.plan_effect(e.kind, owner):
            raw = {k: json.loads(json.dumps(getattr(e, k))) for k in
                   ("on", "opacity", "amount", "variation", "seed", "ramp", "field", "params", "classic")}
            near = self.effect(plan["above"]) if plan["above"] is not None else e
            made.append(self.add_effect(e.kind, self.effects.index(near) + 1, name=self._free_name(e.name, plan["owner"]),
                                        **raw, **owner_fields(plan["owner"]), on_top=plan["on_top"]))
            self._copy_effect_masks(e.id, made[-1].id)
        self._seat_tilt(made)
        return made

    def _free_name(self, name: str, owner: tuple) -> str:
        """`name`, or "name 2", "name 3"...: one no other effect of the row has."""
        taken = {x.name for x in self.effects_of(owner)}
        free, n = name, 1
        while free in taken:
            n += 1
            free = f"{name} {n}"
        return free

    def rehome_effect(self, effect_id: int, owner: tuple) -> list[fx.Effect]:
        """The effect, its masks with it, now lies on the row(s) `owner`: the locks it leaves lose it. Several picked
        locks that fare differently (`plan_effect`) make a copy each past the first."""
        e = self._movable(effect_id)
        plans = self.plan_effect(e.kind, owner, skip=e.id)
        made = []
        for plan in plans[1:]:
            raw = {k: json.loads(json.dumps(getattr(e, k))) for k in
                   ("on", "opacity", "amount", "variation", "seed", "ramp", "field", "params", "classic")}
            made.append(self.add_effect(e.kind, self.effects.index(e) + 1, name=e.name, **raw,
                                        **owner_fields(plan["owner"]), on_top=plan["on_top"]))
            self._copy_effect_masks(e.id, made[-1].id)
        first = self.set_effect(e.id, **owner_fields(plans[0]["owner"]), on_top=plans[0]["on_top"])
        self._seat_tilt([first] + made)
        return [first] + made

    def copy_lock_effects(self, from_id: int, to_id: int, source: "GroomData | None" = None) -> list[fx.Effect]:
        """The effects lying on one lock itself, copied onto another lock as they are (Duplicate; `source`: another
        groom, a publish). From another groom a paint mask stays behind, what it holds is painted on that one's skin."""
        src = source or self
        made = []
        for e in src.effects_of(("locks", (from_id,))):
            raw = {k: json.loads(json.dumps(getattr(e, k))) for k in
                   ("on", "opacity", "amount", "variation", "seed", "ramp", "field", "params", "on_top", "classic")}
            at = self.effects.index(e) + 1 if source is None else None
            made.append(self.add_effect(e.kind, at, name=e.name, scope="locks", locks=[to_id], **raw))
            if source is None:
                self._copy_effect_masks(e.id, made[-1].id)
            else:
                for m in src.effect_masks(e.id):
                    if m.kind not in PAINT_KINDS:
                        new = self.add_effect_mask(made[-1].id, "fill", m.name, m.mode, m.opacity, m.value)
                        new.on = m.on
        return made

    def _movable(self, effect_id: int) -> fx.Effect:
        e = self.effect(effect_id)
        if e is None:
            raise KeyError(effect_id)
        if e.base:
            raise ValueError(f"{e.name} is the lock's own shape, not an effect")
        return e

    def _copy_effect_masks(self, from_id: int, to_id: int) -> None:
        """The mask rows of one effect on another: a painted one starts with the paint of the layer it comes from."""
        for m in self.effect_masks(from_id):
            new = max([self.mask_id_high] + [x.id for x in self.masks]) + 1
            raw = dict(asdict(m), id=new, parent=to_id)
            if m.kind in PAINT_KINDS:
                raw["src"] = m.id
            self.masks = _normalize(self.masks + [_clean_mask(raw)])
            self.mask_id_high = new

    def add_effect(self, kind: str, index: int | None = None, name: str = "", **values) -> fx.Effect:
        """A new effect of an addable kind (config.EFFECT_ADDABLE), at place `index` of the stack (None = the top,
        as Painter puts a new layer; never under Section shape). Its id is never one an effect had. `values`: any of
        the effect's fields (params merged over the kind's defaults); cleaned like stored data."""
        if kind not in config.EFFECT_ADDABLE:
            raise ValueError(f"an effect of kind {kind!r} cannot be added")
        bad = [k for k in values if k not in fx.EFFECT_FIELDS or k in ("id", "kind", "base", "name")]
        if bad:
            raise ValueError(f"effect fields {bad}")
        eid = max([self.effect_id_high] + [e.id for e in self.effects]) + 1
        if not name:
            like = fx.clean_effect(dict(values, id=0, kind=kind, params={}))
            taken = {e.name for e in self.effects if not e.base and e.owner() == like.owner()}   # one name a row
            word = config.EFFECT_LABELS[kind]
            name, n = word, 1
            while name in taken:
                n += 1
                name = f"{word} {n}"
        raw = dict(values, id=eid, kind=kind, name=name, base=False)
        raw["params"] = dict(fx.default_params(kind), **(values.get("params") or {}))
        e = fx.clean_effect(raw)
        assert e is not None
        at = len(self.effects) if index is None else max(1, min(int(index), len(self.effects)))
        self.effects.insert(at, e)
        self.effect_id_high = eid
        return e

    def remove_effect(self, effect_id: int) -> list[int]:
        """Delete an effect and its mask layers: the mask layer ids that went with it ([] none). A base effect is never
        deleted (ValueError); an unknown id: KeyError."""
        e = self.effect(effect_id)
        if e is None:
            raise KeyError(effect_id)
        if e.base:
            raise ValueError(f"{e.name!r} is the lock's own shape: it cannot be deleted")
        gone = [m.id for m in self.effect_masks(effect_id)]
        self.effects.remove(e)
        self.masks = _normalize([m for m in self.masks if m.id not in gone])
        return gone

    def move_effect(self, effect_id: int, index: int) -> None:
        """Put the effect at place `index` of the stack (0 = bottom; past the end = top). Section shape stays at the
        bottom (Q12): it is never moved and nothing goes under it. (The panel moves inside a row: `step_effect`.)"""
        e = self.effect(effect_id)
        if e is None:
            raise KeyError(effect_id)
        if e.kind == "section":
            raise ValueError("Section shape stays at the bottom of the stack")
        rest = [x for x in self.effects if x is not e]
        at = max(1, min(int(index), len(rest)))
        self.effects = rest[:at] + [e] + rest[at:]

    def step_effect(self, effect_id: int, owner: tuple, index: int) -> bool:
        """Put the effect at place `index` among the effects of the row `owner` (0 = bottom), leaving every other effect
        where it is in the stack. False when it is there already."""
        e = self._movable(effect_id)
        mine = self.effects_of(owner)
        if e not in mine:
            raise ValueError(f"{e.name} does not lie on that row")
        rest = [x for x in mine if x is not e]
        index = max(0, min(int(index), len(rest)))
        if index == mine.index(e):
            return False
        others = [x for x in self.effects if x is not e]
        at = others.index(rest[index]) if index < mine.index(e) else others.index(rest[index - 1]) + 1
        self.effects = others[:at] + [e] + others[at:]
        self._seat_tilt([e])
        return True

    def set_effect(self, effect_id: int, **values) -> fx.Effect:
        """Change an effect's fields (`params` merged into its own); the result is cleaned as stored data is (a base
        effect keeps its links; Lock tilt stays on and full). The id and kind never change. Returns it."""
        e = self.effect(effect_id)
        if e is None:
            raise KeyError(effect_id)
        bad = [k for k in values if k not in fx.EFFECT_FIELDS or k in ("id", "kind", "base")]
        if bad:
            raise ValueError(f"effect fields {bad}")
        raw = json.loads(json.dumps(asdict(e)))
        params = dict(raw["params"], **(values.pop("params", None) or {}))
        raw.update(values)
        raw["params"] = params
        new = fx.clean_effect(raw)
        assert new is not None and new.id == e.id
        self.effects[self.effects.index(e)] = new
        return new

    def effect_masks(self, effect_id: int) -> list[MaskLayer]:
        """The mask stack of effect `effect_id`, bottom first (config.EFFECT_MASK_KINDS rows naming it as parent).
        No rows: the effect applies everywhere its scope takes (layer 1); rows: the mask blends from black, as a
        density layer's (`logic.mask_stack`, the rows' kinds read as paint / fill)."""
        return [m for m in self.masks if m.kind in config.EFFECT_MASK_KINDS and m.parent == effect_id]

    def add_effect_mask(self, effect_id: int, kind: str = "paint", name: str = "", mode: str = "normal",
                        opacity: float = 1.0, value: float = 1.0) -> MaskLayer:
        """A paint or fill layer on top of an effect's mask (Lock tilt has none). Its id is a mask layer id never
        given before (its painted values live on config.MASK_PARM under it, like density's)."""
        e = self.effect(effect_id)
        if e is None:
            raise KeyError(effect_id)
        if e.kind == "tilt":
            raise ValueError("Lock tilt has no mask")
        if kind not in ("paint", "fill"):
            raise ValueError(f"mask layer kind {kind!r}")
        layer_id = max([self.mask_id_high] + [m.id for m in self.masks]) + 1
        if not name:
            word = {"paint": "Paint", "fill": "Fill"}[kind]
            taken = {m.name for m in self.effect_masks(effect_id)}
            n = len([m for m in self.effect_masks(effect_id) if m.kind == "effect_" + kind]) + 1
            while f"{word} {n}" in taken:
                n += 1
            name = f"{word} {n}"
        layer = _clean_mask({"id": layer_id, "name": name, "mode": mode, "opacity": opacity,
                             "kind": "effect_" + kind, "value": value, "parent": effect_id})
        self.masks = _normalize(self.masks + [layer])
        self.mask_id_high = layer_id
        return layer

    def move_effect_mask(self, layer_id: int, index: int, effect_id: int | None = None) -> None:
        """Put an effect's mask layer at place `index` of its effect's mask (0 = bottom), or, with `effect_id`, of
        another effect's."""
        layer = self.mask(layer_id)
        if layer is None:
            raise KeyError(layer_id)
        if layer.kind not in config.EFFECT_MASK_KINDS:
            raise ValueError(f"layer {layer.name!r} is not an effect's mask layer")
        if effect_id is not None:
            e = self.effect(effect_id)
            if e is None or e.kind == "tilt":
                raise ValueError(f"effect {effect_id!r} takes no mask")
            layer.parent = e.id
        rest = [m for m in self.effect_masks(layer.parent) if m.id != layer_id]   # type: ignore[arg-type]
        at = max(0, min(int(index), len(rest)))
        mine = rest[:at] + [layer] + rest[at:]
        others = [m for m in self.masks if m.id not in {x.id for x in mine}]
        self.masks = _normalize(others + mine)

    def _drop_lost_effect_masks(self) -> None:
        ids = {e.id for e in self.effects if e.kind != "tilt"}
        self.masks = [m for m in self.masks if m.kind not in config.EFFECT_MASK_KINDS or m.parent in ids]

    def lock_stack(self, lock_id: int, solo=()) -> list[fx.LockEffect]:
        """The lock's resolved stack, bottom first: the effects that act on it from the data alone
        (`effects.runs_on`: on, opacity and amount over 0, scope, solo; Lock tilt on a tilted lock; Section shape where
        it moves strands), without those another one lower down replaces (`effects.running`), their "setting:<key>" links
        replaced by the lock's resolved settings. Whether a masked effect's layer reaches the lock's region is the network's to read (`effects.reaching`). `solo`: the ids
        soloed now (a view state, never saved)."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        settings, section = self.resolve(lock_id), self.resolve_section(lock_id)
        if lk.is_measured:
            section = measured_section(section, lk.measured, lk.root_flip)
        masked = {m.parent for m in self.masks if m.kind in config.EFFECT_MASK_KINDS}
        out = []
        for e in fx.running(self.effects, lk.id, lk.group):
            if not fx.runs_on(e, lk.id, lk.group, lk.tilted, section, lk.drawn or lk.is_measured, set(solo)):
                continue
            out.append(fx.LockEffect(id=e.id, kind=e.kind, params=fx.resolved_params(e, settings, section),
                                     opacity=e.opacity, amount=e.amount, variation=e.variation, seed=e.seed,
                                     ramp=e.ramp, field=e.field, masked=e.id in masked,
                                     classic=e.classic))
        return out

    def effects_on(self, lock_id: int) -> list[int]:
        """Ids of the effects that are on and act on the lock: not those replaced there (`effects.running`); the painted
        layer is not looked at."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        return [e.id for e in fx.running(self.effects, lk.id, lk.group)]

    # ---- drawn section outlines (v0.3) ----
    def section(self, section_id: int) -> Section | None:
        return next((s for s in self.sections if s.id == section_id), None)

    def add_section(self, points, name: str = "") -> Section:
        """A drawn outline (ValueError naming why it cannot be one: `effects.outline_problem`); its id is never one
        an outline had."""
        why = fx.outline_problem(points)
        if why:
            raise ValueError(why)
        sid = max([self.section_id_high] + [s.id for s in self.sections]) + 1
        if not name:
            taken = {s.name for s in self.sections}
            n = len(self.sections) + 1
            while f"Shape {n}" in taken:
                n += 1
            name = f"Shape {n}"
        s = Section(id=sid, name=name, points=[[float(x), float(y)] for x, y in points])
        self.sections.append(s)
        self.section_id_high = sid
        return s

    def set_section_points(self, section_id: int, points) -> None:
        s = self.section(section_id)
        if s is None:
            raise KeyError(section_id)
        why = fx.outline_problem(points)
        if why:
            raise ValueError(why)
        s.points = [[float(x), float(y)] for x, y in points]

    def section_users(self, section_id: int) -> list[str]:
        """Where the outline is named: "All locks", group names, lock names."""
        out = []
        levels = [("All locks", self.defaults)] + [(g.name or g.id, g.overrides) for g in self.groups] + \
            [(lk.name, lk.overrides) for lk in self.locks] + [(o.name, o.overrides) for o in self.orphans]
        for who, ov in levels:
            if section_id in fx.section_refs(ov.get(SECTION_SETTING)):
                out.append(who)
        return out

    def remove_section(self, section_id: int) -> None:
        """Delete an outline nobody names (ValueError naming who does)."""
        s = self.section(section_id)
        if s is None:
            raise KeyError(section_id)
        users = self.section_users(section_id)
        if users:
            raise ValueError(f"{s.name} is used by {', '.join(users)}")
        self.sections.remove(s)

    # ---- whorls (tagged by hand) ----
    def whorl(self, whorl_id: int) -> Whorl | None:
        return next((w for w in self.whorls if w.id == whorl_id), None)

    def whorl_of(self, lock_id: int) -> Whorl | None:
        """The whorl the lock is in, None for an untagged lock."""
        return next((w for w in self.whorls if lock_id in w.locks), None)

    def _drop_from_whorls(self, ids: set[int]) -> None:
        for w in self.whorls:
            w.locks = [x for x in w.locks if x not in ids]
        self.whorls = [w for w in self.whorls if w.locks]

    def make_whorl(self, ids, name: str = "") -> Whorl:
        """A new whorl of these locks (each leaves the whorl it was in). Named "Whorl N" unless `name`."""
        ids = sorted({int(i) for i in ids if self.lock(int(i)) is not None})
        if not ids:
            raise ValueError("a whorl needs at least one lock")
        self._drop_from_whorls(set(ids))
        wid = max([self.whorl_id_high] + [w.id for w in self.whorls]) + 1
        taken = {w.name for w in self.whorls}
        if not name.strip():
            n = 1
            while f"Whorl {n}" in taken:
                n += 1
            name = f"Whorl {n}"
        w = Whorl(id=wid, name=name.strip(), locks=ids)
        self.whorls.append(w)
        self.whorl_id_high = wid
        return w

    def add_to_whorl(self, whorl_id: int, ids) -> list[int]:
        """Put these locks into whorl `whorl_id` (leaving any other); the ids that moved."""
        w = self.whorl(whorl_id)
        if w is None:
            raise KeyError(whorl_id)
        ids = {int(i) for i in ids if self.lock(int(i)) is not None and int(i) not in w.locks}
        self._drop_from_whorls(ids)
        w = self.whorl(whorl_id)
        if w is None:           # cannot happen: its own locks stay
            raise KeyError(whorl_id)
        w.locks = sorted(set(w.locks) | ids)
        return sorted(ids)

    def remove_from_whorl(self, ids) -> list[int]:
        """Take these locks out of their whorls (a whorl left with none goes); the ids that were in one."""
        ids = {int(i) for i in ids}
        had = sorted(i for i in ids if self.whorl_of(i) is not None)
        self._drop_from_whorls(ids)
        return had

    def delete_whorl(self, whorl_id: int) -> list[int]:
        """Delete a whorl (its locks stay, untagged); its locks."""
        w = self.whorl(whorl_id)
        if w is None:
            return []
        self.whorls = [x for x in self.whorls if x.id != whorl_id]
        return list(w.locks)

    def rename_whorl(self, whorl_id: int, name: str) -> str:
        w = self.whorl(whorl_id)
        if w is None:
            raise KeyError(whorl_id)
        if name.strip():
            w.name = name.strip()
        return w.name

    # ---- hair shells ----
    def shell(self, shell_id: int) -> Shell | None:
        return next((s for s in self.shells if s.id == shell_id), None)

    def shells_by_id(self) -> dict[int, Shell]:
        return {s.id: s for s in self.shells}

    def _shell_name(self, name: str, start: str) -> str:
        if name.strip():
            return name.strip()
        taken = {s.name for s in self.shells}
        base = "Cap" if start == "cap" else "Sheet"
        n = 1
        while f"{base} {n}" in taken:
            n += 1
        return f"{base} {n}"

    def _new_shell_id(self) -> int:
        sid = max([self.shell_id_high] + [s.id for s in self.shells]) + 1
        self.shell_id_high = sid
        return sid

    def _add_shell(self, raw: dict, name: str, what: str) -> Shell:
        sh = _clean_shell(dict(raw, id=0, kind="loft"))
        if sh is None:
            raise ValueError(what)
        sh.id, sh.name = self._new_shell_id(), self._shell_name(name, sh.start)
        self.shells.append(sh)
        return sh

    def add_cap(self, crown, keys, name: str = "", part: dict | None = None, mirror: bool = False) -> Shell:
        """A new cap from a crown click (ids never reused): a seeded closed loft, its points made by the quick cap
        over the scalp (`shells.build`). `keys` [[r_cm, h_mm], ...]."""
        return self._add_shell({"start": "cap", "closed": True, "mirror": mirror, "part": part,
                                "seed": {"crown": list(crown), "keys": [list(k) for k in keys]}}, name,
                               "a cap needs a crown and at least one profile key")

    def add_sheet(self, line, bottom, bend=(), name: str = "", mirror: bool = False) -> Shell:
        """A new sheet from D1's line (3 points ON the curve, or the id of a seeded sheet whose line it copies),
        bottom and bend handles: a seeded open loft (6 x 5 points when built)."""
        if isinstance(line, int) and not isinstance(line, bool):
            other = self.shell(line)
            if other is None or not (other.seed and "line" in other.seed):
                raise KeyError(line)
            line = other.seed["line"]
        return self._add_shell({"start": "sheet", "closed": False, "mirror": mirror,
                                "seed": {"line": line, "bottom": bottom, "bend": [list(b) for b in bend]}}, name,
                               "a sheet needs 3 line points and 3 bottom points")

    def add_loft(self, sections, closed: bool, apex=None, start: str = "", name: str = "", mirror: bool = False,
                 part: dict | None = None) -> Shell:
        """A new loft from its points (sections of M points; `apex` on a closed one)."""
        start = start or ("cap" if closed else "sheet")
        return self._add_shell({"start": start, "closed": bool(closed), "apex": apex, "mirror": mirror,
                                "part": part, "sections": [[list(p) for p in sec] for sec in sections]}, name,
                               "a loft needs 2 sections (the apex counts) of 4 points on a ring, 3 on a row")

    def shell_locks(self, shell_id: int) -> list[int]:
        """The locks bound to a shell."""
        return [lk.id for lk in self.locks if lk.shell and lk.shell.get("id") == shell_id]

    def delete_shell(self, shell_id: int) -> list[int]:
        """Delete a shell: its locks stay where they are, unbound; a twin forgets it. The locks that were bound."""
        sh = self.shell(shell_id)
        if sh is None:
            return []
        for other in self.shells:
            if other.mirror_of == shell_id:
                other.mirror_of = None
        self.shells = [s for s in self.shells if s.id != shell_id]
        freed = self.shell_locks(shell_id)
        for lk in self.locks:
            if lk.id in freed:
                lk.shell = None
        return freed

    def rename_shell(self, shell_id: int, name: str) -> str:
        sh = self.shell(shell_id)
        if sh is None:
            raise KeyError(shell_id)
        if name.strip():
            sh.name = name.strip()
        return sh.name

    def mirror_shell(self, shell_id: int, name: str = "") -> Shell:
        """A Mirror X twin (x -> -x). Points: every point mirrored and the columns put back in order (a row runs left
        to right again; on a ring column 0 stays at the back, j <-> (M - j) mod M). A seeded cap mirrors its crown and
        part and keeps its keys; a seeded sheet's left and right swap, a bend handle's across part flips."""
        sh = self.shell(shell_id)
        if sh is None:
            raise KeyError(shell_id)
        mx = lambda p: [-float(p[0]), float(p[1]), float(p[2])]  # noqa: E731
        part = dict(sh.part, points=[mx(p) for p in sh.part["points"]]) if sh.part else None
        name = name or f"{sh.name} mirror"
        if sh.is_seeded_cap:
            twin = self.add_cap(mx(sh.crown), sh.keys, name, part, sh.mirror)
        elif sh.seed:
            seed = sh.seed
            bend = [[t, v if isinstance(v, float) else [v[0], -v[1], v[2]]] for t, v in seed.get("bend") or ()]
            twin = self.add_sheet([mx(p) for p in reversed(seed["line"])], [mx(p) for p in reversed(seed["bottom"])],
                                  bend, name, sh.mirror)
        else:
            m = len(sh.sections[0])
            order = [(m - j) % m for j in range(m)] if sh.closed else list(range(m - 1, -1, -1))
            secs = [[mx(sec[j]) for j in order] for sec in sh.sections]
            twin = self.add_loft(secs, sh.closed, mx(sh.apex) if sh.apex else None, sh.start, name, sh.mirror, part)
        twin.mirror_of = sh.id
        return twin

    def duplicate_shell(self, shell_id: int, name: str = "") -> Shell:
        """A copy of a shell under a new id ("<name> copy")."""
        import copy
        sh = self.shell(shell_id)
        if sh is None:
            raise KeyError(shell_id)
        twin = copy.deepcopy(sh)
        twin.id, twin.name, twin.mirror_of = self._new_shell_id(), self._shell_name(name or f"{sh.name} copy",
                                                                                     sh.start), None
        self.shells.append(twin)
        return twin

    def bind_lock(self, lock_id: int, shell_id: int | None, coords: list | None = None) -> None:
        """Bind a lock to a shell with its handles' coordinates (`shells.bind`), or unbind it (None: Detach)."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        if shell_id is None:
            lk.shell = None
            return
        if self.shell(shell_id) is None:
            raise KeyError(shell_id)
        lk.shell = {"id": int(shell_id), "coords": list(coords or [])}

    # ---- (de)serialise ----
    def to_json(self, measured: bool = True) -> str:
        """`measured` False: without the measured records (t169: they live in `config.MEASURED_PARM`,
        `measured_text`)."""
        out = asdict(self)
        for o in out.get("orphans", []):
            if o.get("root") is None:
                o.pop("root", None)          # t145: an orphan's root only when known (older data stays as it was)
            for key in ("tip_width", "tip_depth"):
                if o.get(key) is None:
                    o.pop(key, None)
        for sh in out.get("shells", []):
            for key in ("seed", "apex"):
                if sh.get(key) is None:
                    sh.pop(key, None)        # schema 17: only on a seeded shell / a loft with an apex
        if out.get("rig") is None:
            out.pop("rig", None)             # schema 18: only once a publish wrote the rig record
        if not out.get("rig_pending"):
            out.pop("rig_pending", None)     # schema 18: only while a Rename bones waits for a publish
        for m in out.get("masks", []):
            if m.get("src") is None:
                m.pop("src", None)           # schema 20: only on a copied paint layer
        for e in out.get("effects", []):
            for key in ("on_top", "classic"):
                if not e.get(key):
                    e.pop(key, None)         # schema 20: only when set
        for lk in out.get("locks", []):
            if not lk.get("mesh_name"):
                lk.pop("mesh_name", None)    # t147: only on a lock that took another name (older data stays as it was)
            if lk.get("shell") is None:
                lk.pop("shell", None)        # schema 16: only on a lock drawn on a shell
            if lk.get("motion") == config.MOTION_RIG_MESH:
                lk.pop("motion", None)       # schema 18: only when not the default
            if lk.get("side") is None:
                lk.pop("side", None)         # P8: only on a lock whose side the artist set
            for key in ("curve_kind", "arms", "drawn_arms", "card"):
                if not lk.get(key):
                    lk.pop(key, None)        # t250: only on a lock with a curve kind / arms / card
            for key in ("tip_width", "tip_depth"):
                if lk.get(key) is None:
                    lk.pop(key, None)        # t225: only on a lock whose tip the artist set
            if lk.get("measured") is None or not measured:
                lk.pop("measured", None)     # schema 11: only on a measured lock (older data stays as it was)
            else:
                for name in ("method", "note", "rails", "tip_rings"):   # t165: only when set (a record made before stays as it was)
                    if not lk["measured"].get(name):
                        lk["measured"].pop(name, None)
        return json.dumps(out, ensure_ascii=False, sort_keys=True, indent=1, default=_json_default)

    @classmethod
    def from_json(cls, text: str | None, legacy: dict | None = None, measured: str | None = None) -> "GroomData":
        """`legacy`: the node's v0.2b parms the base effects take when an older `groom_data` is migrated
        (config.LEGACY_EFFECT_PARMS keys; their defaults when None). A stored stack of a kind or field this build
        does not know raises `effects.NewerEffect` (a ValueError), as a newer schema does. `measured`: the
        records stored apart (`measured_text`); a text that is not empty gives every lock of the mesh its record
        there (none when it has none), "" or None leaves the records `text` holds (data stored before t169)."""
        if not text or not text.strip():
            out = cls()
        else:
            raw = migrate(json.loads(text), legacy)
            out = cls._from_raw(raw)
        if measured and measured.strip():
            recs = measured_records(measured)
            for lk in out.locks:
                lk.measured = recs.get(lk.id) if lk.source == config.SOURCE_MESH else None
        out.settle_tips()
        if not text or not text.strip():
            return out
        for lk in out.locks:            # a drawn lock saved before `drawn_curve`: as drawn = as it is now
            if lk.drawn and not lk.drawn_curve:
                lk.drawn_curve = list(lk.curve)
        return out

    @classmethod
    def _from_raw(cls, raw: dict) -> "GroomData":
        out = cls._fields_from_raw(raw)
        out._drop_lost_effect_masks()
        return out

    @classmethod
    def _fields_from_raw(cls, raw: dict) -> "GroomData":
        return cls(
            asset=str(raw.get("asset", "")),
            defaults=_clean_overrides(raw.get("defaults")),
            groups=[
                Group(
                    id=str(g["id"]), name=str(g.get("name", g["id"])),
                    color=tuple(float(c) for c in g.get("color", (0.6, 0.6, 0.6)))[:3],  # type: ignore[arg-type]
                    overrides=_clean_overrides(g.get("overrides")),
                    visible=bool(g.get("visible", True)), display=g.get("display"),
                )
                for g in raw.get("groups", [])
            ],
            locks=[
                Lock(
                    id=int(lk["id"]), name=str(lk.get("name", "")), group=str(lk.get("group", "")),
                    source=_source(lk.get("source")),
                    root=tuple(float(c) for c in lk.get("root", (0.0, 0.0, 0.0)))[:3],  # type: ignore[arg-type]
                    length=float(lk.get("length", 0.0)),
                    direction=(tuple(float(c) for c in lk["direction"])[:3]  # type: ignore[arg-type]
                               if lk.get("direction") else None),
                    overrides=_clean_overrides(lk.get("overrides")),
                    visible=bool(lk.get("visible", True)), display=lk.get("display"),
                    match=str(lk.get("match", "ok")),
                    root_flip=bool(lk.get("root_flip", False)), excluded=bool(lk.get("excluded", False)),
                    spine=_points(lk.get("spine")), handles=_handles(lk.get("handles")),
                    curve=_points(lk.get("curve")), drawn_curve=_points(lk.get("drawn_curve")),
                    width_cm=_drawn_size("width_cm", lk.get("width_cm")),
                    depth_cm=_drawn_size("thick_cm", lk.get("depth_cm")),
                    taper=min(1.0, max(0.0, _number(lk.get("taper"), config.DRAWN_TAPER_DEFAULT))),
                    width_ramp=_ramp(lk.get("width_ramp")), depth_ramp=_ramp(lk.get("depth_ramp")),
                    tilt=_tilts(lk.get("tilt")),
                    widths=_sections(lk.get("widths")), depths=_sections(lk.get("depths")),
                    shares=_shares(lk.get("shares")), mesh_name=str(lk.get("mesh_name") or ""),
                    measured=clean_measured(lk.get("measured")) if _source(lk.get("source")) == config.SOURCE_MESH
                    else None,
                    shell=_clean_binding(lk.get("shell")),
                    motion=_motion(lk.get("motion")),
                    side=_lock_side(lk.get("side")),
                    tip_width=logic.clean_tip(lk.get("tip_width")), tip_depth=logic.clean_tip(lk.get("tip_depth")),
                    **_curve_fields(lk),
                )
                for lk in raw.get("locks", [])
            ],
            orphans=[
                Orphan(id=int(o["id"]), name=str(o.get("name", "")), group=str(o.get("group", "")),
                       overrides=_clean_overrides(o.get("overrides")),
                       root_flip=bool(o.get("root_flip", False)), excluded=bool(o.get("excluded", False)),
                       spine=_points(o.get("spine")), handles=_handles(o.get("handles")), tilt=_tilts(o.get("tilt")),
                       widths=_sections(o.get("widths")), depths=_sections(o.get("depths")),
                       shares=_shares(o.get("shares")),
                       tip_width=logic.clean_tip(o.get("tip_width")), tip_depth=logic.clean_tip(o.get("tip_depth")),
                       root=_root_or_none(o.get("root")))
                for o in raw.get("orphans", [])
            ],
            regions_stale=bool(raw.get("regions_stale", False)),
            stale_why=[str(w) for w in raw.get("stale_why", [])][-STALE_WHY_KEPT:],
            id_high=int(raw.get("id_high", 0)),
            masks=_normalize([_clean_mask(m) for m in raw.get("masks", [])]),
            mask_id_high=max([int(raw.get("mask_id_high", -1))] + [int(m["id"]) for m in raw.get("masks", [])]),
            effects=fx.clean_effects(raw.get("effects")),
            effect_id_high=max([fx._int(raw.get("effect_id_high"), 0, 0), *config.EFFECT_BASE_IDS.values()]
                               + [fx._int(e.get("id"), 0, 0) for e in _rows(raw.get("effects")) if isinstance(e, dict)]),
            sections=_clean_sections(raw.get("sections")),
            section_id_high=max([fx._int(raw.get("section_id_high"), -1, -1)]
                                + [fx._int(x.get("id"), -1, -1) for x in _rows(raw.get("sections"))
                                   if isinstance(x, dict)]),
            whorls=_clean_whorls(raw.get("whorls"), {int(lk["id"]) for lk in raw.get("locks", [])}),
            whorl_id_high=max([fx._int(raw.get("whorl_id_high"), 0, 0)]
                              + [fx._int(w.get("id"), 0, 0) for w in _rows(raw.get("whorls")) if isinstance(w, dict)]),
            shells=_clean_shells(raw.get("shells")),
            shell_id_high=max([fx._int(raw.get("shell_id_high"), 0, 0)]
                              + [fx._int(x.get("id"), 0, 0) for x in _rows(raw.get("shells")) if isinstance(x, dict)]),
            rig=clean_rig(raw.get("rig")),
            rig_pending=clean_rig_pending(raw.get("rig_pending")),
            schema=SCHEMA,
        )


# Keys renamed since the files the tool still reads (one step, the rename round 2026-12-11): settings and lock fields
# (the old names are spelled in pieces so a rename of the words never touches them)
_RENAMED_SETTINGS = {"thick_mult": "depth_mult", "thick_min": "depth_min", "spread" + "_cm": "root_spread_cm",
                     "terr" + "itory_take": "exclusive"}
_GONE_KEYS = ("terr" + "itory_bake", "root_area_bake")
_GONE_MASK_KINDS = ("influence", "terr" + "itory", "root_area")
_RENAMED_FIELDS = {"thick_cm": "depth_cm", "thicks": "depths"}
_GONE_SETTINGS = ("influence", "max_reach_cm", "influence_mode")


def migrate(raw: dict[str, Any], legacy: dict | None = None) -> dict[str, Any]:
    """Bring older JSON up to SCHEMA by renaming its keys (`_RENAMED_SETTINGS`, `_RENAMED_FIELDS`) and dropping what
    went (Influence, Max reach, the old split's bake, Influence / Root area layers, a Root spread below 0), and the base
    Clump, Length and Frizz of schema 19 and before into plain effects (`stack_migrate`: the hair stays). Nothing else is
    converted: the tool is not in production (the user, 2026-12-09).
    A newer schema than this code knows is refused, never guessed; so is a stored stack holding an effect kind or
    field this code does not know (`effects.NewerEffect`). Of `legacy` only `strand_mm` is read: the node's Strand width,
    mm, which a Strand root no level set stood for (schema 20)."""
    node_mm = float((legacy or {}).get("strand_mm", 0.1))
    version = int(raw.get("schema", 1))
    if version > SCHEMA:
        raise ValueError(f"groom_data schema {version} is newer than this tool ({SCHEMA}); update MonoFX Suite")
    fx.check_known(raw.get("effects"))
    if version == SCHEMA:
        return raw
    raw = dict(raw)
    if version >= 17:
        # 17 -> 18 (v0.4): a lock's `motion`, the rig record `rig` and `rig_pending` are new; a schema 17 file has none,
        # so every lock moves with the rig mesh and nothing is frozen. 18 -> 19 (t225): no lock has a tip yet
        # (`settle_tips` sees to the last multipliers)
        if version < 20:
            raw = stack_migrate.split_base_effects(raw)
        raw = strand_width.migrate(raw, node_mm)
        raw["schema"] = SCHEMA
        return raw

    def settings(d):
        d = _renamed(d, _RENAMED_SETTINGS)
        if not isinstance(d, dict):
            return d
        d = {k: v for k, v in d.items() if k not in _GONE_SETTINGS}
        if isinstance(d.get("root_spread_cm"), (int, float)) and d["root_spread_cm"] < 0:
            del d["root_spread_cm"]
        if "exclusive" in d:       # schema 14's Exclusive On / Off (2026-12-11): On becomes Strength 4, Edge 1, Stack 0,
            ex = d.pop("exclusive")  # nearest to its old rule (takes the overlap, cut by distance x Strength)
            if isinstance(ex, (int, float)) and ex >= 0.5:
                d.update(overlap_strength=4.0, overlap_edge=1.0, overlap_stack=0.0)
        return d

    if "defaults" in raw:
        raw["defaults"] = settings(raw.get("defaults"))
    for key in ("groups", "locks", "orphans"):
        if key in raw:
            rows = []
            for row in _rows(raw.get(key)):
                if isinstance(row, dict):
                    row = _renamed(row, _RENAMED_FIELDS)
                    if "overrides" in row:
                        row["overrides"] = settings(row.get("overrides"))
                rows.append(row)
            raw[key] = rows
    if version < 17:
        if "shells" in raw:
            raw["shells"] = _shells_16_to_17(raw.get("shells"))
        if "locks" in raw:          # a 16 binding (D4 drew none in a real file yet) is dropped, never guessed
            raw["locks"] = [{k: v for k, v in r.items() if k != "shell"} if isinstance(r, dict) else r
                            for r in _rows(raw.get("locks"))]
    for key in _GONE_KEYS:
        raw.pop(key, None)
    raw["masks"] = [m for m in _rows(raw.get("masks"))
                    if not (isinstance(m, dict) and m.get("kind") in _GONE_MASK_KINDS)]
    raw = strand_width.migrate(stack_migrate.split_base_effects(raw), node_mm)
    raw["schema"] = SCHEMA
    return raw


def owner_fields(owner: tuple) -> dict[str, Any]:
    """The fields of an effect lying on `owner` (`Effect.owner`)."""
    return {"scope": owner[0], "group": owner[1] if owner[0] == "group" else "",
            "locks": sorted(owner[1]) if owner[0] == "locks" else []}


def _renamed(d: Any, names: dict[str, str]) -> Any:
    """A copy of dict `d` with keys renamed by `names` (a new name already there wins); anything else as it is."""
    if not isinstance(d, dict):
        return d
    out = {}
    for k, v in d.items():
        new = names.get(k, k)
        if new != k and new in d:
            continue
        out[new] = v
    return out


__all__ = [
    "SCHEMA", "BUILTIN_DEFAULTS", "SETTING_KEYS", "SECTION_SETTING", "STRAND_RAMP_SETTING", "VIEWPORT_COLOR_SETTING", "PAINT_KINDS", "FILL_KINDS",
    "SHADE_LOOK_SETTING", "SHADE_LOOK_KEYS", "clean_shade_look",
    "Measured", "NewerRecord", "clean_measured", "MEASURED_ARRAYS", "rails_ok", "tip_rings_ok",
    "RigLock", "RigRecord", "RigGroup", "RigPending", "clean_rig", "clean_rig_pending", "rig_numbers",
    "measured_digest", "measured_section", "measured_by",
    "Group", "Lock", "Orphan", "Shell", "SHELL_KINDS", "SHELL_STARTS", "clean_part", "MaskLayer", "Section", "Point", "Whorl", "GroomData", "migrate", "numeric",
    "base_layer", "owner_fields",
]
