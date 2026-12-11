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
from tools.fx.grooming import logic

SCHEMA = 13     # 2: `masks` (v0.2a); 3: fill layers, folders; 4: only "= D" layers; 5: one 0..1 mask, blend modes;
                # 6: density layers, each with its own number and its own mask stack; 7 (v0.2b): a lock's control
                # points (`spine`, `handles`) and drawn locks (`source` "drawn": `curve`, `width_cm`, `thick_cm`,
                # `taper`); also 7 (v0.2b is not released): a lock's `tilt` per handle, absent = no tilt;
                # 8 (v0.3): the effects stack `effects`, drawn section outlines `sections`, the `section` setting
                # 9 (v0.3 W2B, note 50): Thickness -> Depth: `depth_cm`, `depths`, settings `depth_mult` /
                # `depth_min` (were `thick_cm`, `thicks`, `thick_mult`, `thick_min`); a drawn lock's `width_ramp` /
                # `depth_ramp` (note 51, absent = its Tip taper)
                # 10 (v0.4 Territory, docs/plans/grooming_territory.md): settings `spread_cm` / `territory_take`,
                # layer kind "territory" with `strength`; Influence layers become Territory layers turned off;
                # `territory_bake` asks the adapter to keep an older scene's split (`GroomData.bake_territory`)
                # 11 (v0.3.x Measured): a mesh lock's `measured` (its card measured once, `Measured`, the artist's
                # Measure locks), with `centre`, the card's section centre per station (the outline's rays start there; a
                # record without it reads 0 0, the spine). A schema 10 file has none: every lock follows its card
                # 12 (t165 round 3): a Loop record's `rails` (the card's lengthwise edges, `Measured.rails`); a schema 11
                # file has none. The v0.4 line's rig record, planned as 12, moves to 14 (the lead, 2026-12-09)
                # 13 (t166 Quick shade): a lock's / group's `viewport_color` override [r, g, b]; a schema 12 file has none

# Built-in defaults: the bottom of the resolution chain (defaults -> data.defaults -> group -> lock).
BUILTIN_DEFAULTS: dict[str, float] = {
    "density": 150.0,     # strands per cm2
    "width_mult": 1.0,    # x measured lock width
    "depth_mult": 1.0,    # x measured lock thickness
    "twist_add": 0.0,     # + measured twist, radians
    "clump": 0.2,         # 0..1
    "length_mult": 1.0,   # x measured length
    "frizz": 0.0,         # 0..1
    "root_skin": 3.0,     # cm of the spine bent down to the skin, only where the root floats (ROOT_GAP_CM)
    "join_limit": 1.0,    # 0..1 of the lock: an own root joining past it starts the lock instead (1: off, v0.1)
    "depth_min": 0.3,     # B7': the lock at least this share of its width thick, after Lock thickness x (0: off;
                          # 0.3 the user's pick from the t100 flipbooks, 2026-12-03)
    "influence": 1.0,     # note 49 (the user, 2026-12-06): how strongly the lock claims the skin past its root oval: the
                          # open skin goes to the least (distance in its root oval's frame) / influence; 0: only its oval
    "max_reach_cm": 25.0,  # note 49 (the user, 2026-12-06): skin farther than this from the lock's root (cm, a straight
                           # line) is never the lock's, whatever the rule; Influence does not scale it. Helen's farthest
                           # owned skin: 18.0 cm (lead split), 20.3 cm (mesh-limited split, t119): none bare at 25
    "influence_mode": 0.0,  # note 49 Influence Mode (the user, 2026-12-06): 0 Compete (takes skin from the others),
                            # 1 Overlap (grows on skin others own too, where its mesh lies over it; shares its density
                            # there by effective influence). Read as Overlap from 0.5
    # Territory (docs/plans/grooming_territory.md; W1 stores them, the adapter reads them from W2 on): the lock's
    # territory is its root oval plus `spread_cm` walked along the skin (negative = no limit); where territories
    # overlap the locks Share, unless `territory_take` (from config.TERRITORY_TAKE_FROM) makes the lock Take
    "spread_cm": config.TERRITORY_SPREAD_CM,
    "territory_take": 0.0,
}
SETTING_KEYS: tuple[str, ...] = tuple(BUILTIN_DEFAULTS)


# The one setting that is not a number (Q10, v0.3): the lock's section shape, {"keys": [...], "override_mesh"}
# (`effects.clean_section`), read by the base Section shape effect. Resolved like the others (built-in ->
# defaults -> group -> lock) by `GroomData.resolve_section`; `resolve` gives the numbers only.
SECTION_SETTING = "section"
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


def _clean_overrides(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only known keys with numeric values, and a `section` that cleans to a section spec (Q10's typed
    exception); unknown keys from a newer schema and garbage values are dropped."""
    out: dict[str, Any] = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if k in BUILTIN_DEFAULTS and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            out[k] = float(v)
        elif k == SECTION_SETTING:
            spec = fx.clean_section(v)
            if spec is not None:
                out[k] = spec
        elif k == VIEWPORT_COLOR_SETTING:
            rgb = clean_viewport_color(v)
            if rgb is not None:
                out[k] = list(rgb)
    return out


def numeric(overrides: dict[str, Any]) -> dict[str, float]:
    """The numeric settings of an overrides dict (`section` left out): what code that formats settings as numbers
    iterates."""
    return {k: v for k, v in overrides.items() if k not in (SECTION_SETTING, VIEWPORT_COLOR_SETTING)}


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
        out.append(f)
    return out if any(abs(f) > config.TILT_STILL for f in out) else []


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
             unit_cm: float = 1.0, centre=None, method: str = "", note: str = "", rails=None) -> "Measured":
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
                rails=_encode(flat(rails)) if rails is not None and len(rails) else "")
        out = clean_measured(asdict(m))
        if out is None:
            raise ValueError("not a measured lock record")
        return out


def measured_raw(m: "Measured") -> dict:
    """A record as stored: `method`, `note`, `rails` only when set (t165: a record made before stays as it was)."""
    out = asdict(m)
    for name in ("method", "note", "rails"):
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
        for name in ("date", "piece", "method", "note", "rails"):
            if not isinstance(raw.get(name, ""), str):
                return None
        if raw.get("rails", "") and not rails_ok(_decode(raw["rails"])):
            return None
        if raw.get("method", "") not in ("",) + config.MEASURE_METHODS:
            raise NewerRecord(f"a measured lock was measured by {raw.get('method')!r}: made by a newer MonoFX Suite; "
                              "update it")
        u = _decode(out["u"])
        if any(b < a for a, b in zip(u, u[1:])):
            return None
        return Measured(date=raw.get("date", ""), piece=raw.get("piece", ""), samples=samples, unit_cm=float(unit),
                        k=k, method=raw.get("method", ""), note=raw.get("note", ""), rails=raw.get("rails", ""),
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
    for name in ("method", "note", "rails"):
        if not out.get(name):
            out.pop(name, None)
    return out


def rails_ok(v) -> bool:
    """A record's `rails` numbers hang together: two chains of 2 rails at least, 2 places at least, the count right."""
    if len(v) < 4 or any(x != int(x) for x in v[:3]):
        return False
    nt, nb, ns = int(v[0]), int(v[1]), int(v[2])
    return nt >= 2 and nb >= 2 and ns >= 2 and 0.0 < v[3] <= 1.0 and len(v) == 4 + (nt + nb) * (1 + ns * 3)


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
        if self.tilted or self.sectioned:
            return True
        if self.drawn:
            return len(self.drawn_curve) > 0 and list(self.curve) != list(self.drawn_curve)
        return len(self.spine) > 0

    def reset_spine(self) -> bool:
        """Back to the measured spine (the handle count the artist set stays), or for a drawn lock back to the curve
        as drawn (its root, length and direction with it); the tilt goes to 0 ([]) on both. False when there was no
        edit."""
        if not self.edited:
            had = bool(self.shares)          # note 28: uneven handles on the measured spine go even again
            self.tilt, self.widths, self.depths, self.shares = [], [], [], []
            return had
        self.tilt, self.widths, self.depths, self.shares = [], [], [], []
        if self.drawn:
            if len(self.drawn_curve) > 0:
                self.curve = list(self.drawn_curve)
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
    # a density layer read from a file of an older test build (schema 2 / 3 / 5): its mask layers blend as that
    # build's 0..1 mask did (`logic.legacy_mask`: black = no hair, white = D, Multiply / Min thin what is below)
    legacy: bool = False
    # a territory layer's Strength (0..config.TERRITORY_STRENGTH_MAX): the locks it applies to claim skin this much
    # more strongly where its mask is white (the layers on a lock multiply)
    strength: float = 1.0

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
        legacy=bool(raw.get("legacy", False)) and raw.get("kind") == "density",
        strength=min(config.TERRITORY_STRENGTH_MAX, max(0.0, _number(raw.get("strength"), 1.0))),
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
            m.scope, m.group, m.locks, m.legacy = "all", "", [], False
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
    # the effects stack (v0.3, `effects.Effect`), bottom (first applied) first: always the base effects, Section
    # shape at the bottom
    effects: list[fx.Effect] = field(default_factory=fx.base_stack)
    effect_id_high: int = max(config.EFFECT_BASE_IDS.values())   # highest effect id ever given: never reused
    sections: list[Section] = field(default_factory=list)       # drawn section outlines (v0.3)
    section_id_high: int = -1
    # schema 10: an older scene with locks, whose split the adapter keeps by `bake_territory` on its next write
    territory_bake: bool = False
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

    def influence_layers(self) -> list[MaskLayer]:
        """The Influence layers (note 49), bottom first: they multiply Influence, they are not density."""
        return [m for m in self.masks if m.kind == "influence"]

    def territory_layers(self, lock_id: int | None = None) -> list[MaskLayer]:
        """The Territory layers, bottom first; with `lock_id` only those that apply to that lock (on or off)."""
        out = [m for m in self.masks if m.kind == "territory"]
        if lock_id is None:
            return out
        lk = self.lock(lock_id)
        group = lk.group if lk is not None else ""
        return [m for m in out if m.applies(lock_id, group)]

    def territory_strength(self, lock_id: int) -> float:
        """The lock's Strength: the product of the Strength of the Territory layers on it that are on (Q3:
        multiply, as masks do); 1 with none. Each layer's mask scales it per point, which the adapter reads."""
        out = 1.0
        for m in self.territory_layers(lock_id):
            if m.on:
                out *= m.strength
        return out

    def bake_territory(self, known=None) -> dict[int, int]:
        """Keep an old scene's split (schema 10, `territory_bake`): per lock a Territory layer on that lock alone
        (Strength 1) with one paint layer, and the lock's Spread set to no limit (-1), so that with Share the
        owners are the split's (`logic.territory_bake` gives each paint layer's values: white where the lock owns
        the skin). `known`: the locks the old split holds (None: every lock); a lock it does not hold is new, made
        by the edit the bake runs in (the first drawn lock after opening an older scene), and keeps the rule: baked,
        its layer was empty and its Spread no limit, so it grew no hair. Returns {lock id: its paint layer's id},
        for the adapter to write the values; clears the flag."""
        made = {}
        for lk in sorted(self.locks, key=lambda x: x.id):
            if known is not None and lk.id not in known:
                continue
            layer = self.add_mask(name=f"Territory {lk.name}", kind="territory", scope="locks", locks=[lk.id])
            made[lk.id] = self.add_mask(name="Baked split", kind="paint", parent=layer.id).id
            lk.overrides = {**lk.overrides, "spread_cm": -1.0}
        self.territory_bake = False
        return made

    def parent_layers(self) -> list[MaskLayer]:
        """Density and Influence layers in their one order, bottom first (the rows the lock tree lists)."""
        return [m for m in self.masks if m.kind in config.MASK_PARENT_KINDS]

    def mask_layers(self, parent: int) -> list[MaskLayer]:
        """The mask stack of density (or Influence) layer `parent`, bottom first."""
        return [m for m in self.masks if m.kind in ("paint", "fill") and m.parent == parent]

    def has_layers(self) -> bool:
        return any(m.kind != "base" for m in self.masks)

    def add_mask(self, name: str = "", mode: str = "normal", opacity: float = 1.0, scope: str = "all",
                 group: str = "", locks=(), kind: str = "paint", value: float = 1.0,
                 parent: int | None = None, density: float = config.MASK_DENSITY_DEFAULT,
                 strength: float = 1.0) -> MaskLayer:
        """A new layer; its id is never one a layer had before. `kind` "density": a density layer on top of the
        stack (`density`, opacity, owner); "paint" / "fill": a mask layer on top of density layer `parent`'s
        mask (`mode`, opacity, a fill layer's `value`); "influence": an Influence layer on top (owner, opacity; its
        paint / fill layers make a mask from white that multiplies Influence, note 49); "territory": a Territory
        layer on top (owner, `strength`; its paint / fill layers make the mask of where its locks may grow)."""
        if kind not in ("density", "paint", "fill", "influence", "territory"):
            raise ValueError(f"layer kind {kind!r}")
        top = kind in config.MASK_PARENT_KINDS
        if not top:
            owner = self.mask(parent) if parent is not None else None
            if owner is None or owner.kind not in config.MASK_PARENT_KINDS:
                raise ValueError(f"a {kind} layer belongs to a density layer's mask: {parent!r} is not one")
        layer_id = max([self.mask_id_high] + [m.id for m in self.masks]) + 1
        taken = {m.name for m in self.masks}
        if not name:
            word = {"density": "Density", "paint": "Paint", "fill": "Fill", "influence": "Influence",
                    "territory": "Territory"}[kind]
            n = len([m for m in self.masks if m.kind == kind and (top or m.parent == parent)]) + 1
            while f"{word} {n}" in taken:
                n += 1
            name = f"{word} {n}"
        layer = _clean_mask({"id": layer_id, "name": name, "mode": mode, "opacity": opacity, "scope": scope,
                             "group": group, "locks": list(locks), "kind": kind, "value": value,
                             "parent": None if top else parent, "density": density, "strength": strength})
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
        for e in self.effects:
            if lock_id in e.locks:
                e.locks = [i for i in e.locks if i != lock_id]
        self.mark_stale(f"{lk.name} deleted", [lock_id])
        return True

    def edited_locks(self) -> list[int]:
        """Ids of the locks whose control points differ from the measured spine."""
        return [lk.id for lk in self.locks if lk.edited]

    # ---- settings ----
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
        return drawn, mesh

    # ---- the effects stack (v0.3): order = place in `effects`, bottom (first applied) first ----
    def effect(self, effect_id: int) -> fx.Effect | None:
        return next((e for e in self.effects if e.id == effect_id), None)

    def base_effect(self, kind: str) -> fx.Effect:
        """The base effect of `kind` (config.EFFECT_BASE_KINDS): always there."""
        return next(e for e in self.effects if e.base and e.kind == kind)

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
            taken = {e.name for e in self.effects}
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
            raise ValueError(f"the base effect {e.name!r} cannot be deleted")
        gone = [m.id for m in self.effect_masks(effect_id)]
        self.effects.remove(e)
        self.masks = _normalize([m for m in self.masks if m.id not in gone])
        return gone

    def move_effect(self, effect_id: int, index: int) -> None:
        """Put the effect at place `index` of the stack (0 = bottom; past the end = top). Section shape stays at the
        bottom (Q12): it is never moved and nothing goes under it."""
        e = self.effect(effect_id)
        if e is None:
            raise KeyError(effect_id)
        if e.kind == "section":
            raise ValueError("Section shape stays at the bottom of the stack")
        rest = [x for x in self.effects if x is not e]
        at = max(1, min(int(index), len(rest)))
        self.effects = rest[:at] + [e] + rest[at:]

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
        it moves strands), their "setting:<key>" links replaced by the lock's resolved settings. Whether a masked
        effect's layer reaches the lock's region is the network's to read (`effects.reaching`). `solo`: the ids
        soloed now (a view state, never saved)."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        settings, section = self.resolve(lock_id), self.resolve_section(lock_id)
        if lk.is_measured:
            section = measured_section(section, lk.measured, lk.root_flip)
        masked = {m.parent for m in self.masks if m.kind in config.EFFECT_MASK_KINDS}
        out = []
        for e in self.effects:
            if not fx.runs_on(e, lk.id, lk.group, lk.tilted, section, lk.drawn or lk.is_measured, set(solo)):
                continue
            out.append(fx.LockEffect(id=e.id, kind=e.kind, params=fx.resolved_params(e, settings, section),
                                     opacity=e.opacity, amount=e.amount, variation=e.variation, seed=e.seed,
                                     ramp=e.ramp, field=e.field, masked=e.id in masked))
        return out

    def effects_on(self, lock_id: int) -> list[int]:
        """Ids of the effects whose scope takes the lock and that are on (the Effects tab dims the others for a
        selected lock: "not here"); the painted layer is not looked at."""
        lk = self.lock(lock_id)
        if lk is None:
            raise KeyError(lock_id)
        return [e.id for e in self.effects if e.on and e.applies(lk.id, lk.group)]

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

    # ---- (de)serialise ----
    def to_json(self, measured: bool = True) -> str:
        """`measured` False: without the measured records (t169: they live in `config.MEASURED_PARM`,
        `measured_text`)."""
        out = asdict(self)
        for o in out.get("orphans", []):
            if o.get("root") is None:
                o.pop("root", None)          # t145: an orphan's root only when known (older data stays as it was)
        for lk in out.get("locks", []):
            if not lk.get("mesh_name"):
                lk.pop("mesh_name", None)    # t147: only on a lock that took another name (older data stays as it was)
            if lk.get("measured") is None or not measured:
                lk.pop("measured", None)     # schema 11: only on a measured lock (older data stays as it was)
            else:
                for name in ("method", "note", "rails"):   # t165: only when set (a record made before stays as it was)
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
                    width_cm=max(0.0, _number(lk.get("width_cm"), 0.0)),
                    depth_cm=max(0.0, _number(lk.get("depth_cm"), 0.0)),
                    taper=min(1.0, max(0.0, _number(lk.get("taper"), config.DRAWN_TAPER_DEFAULT))),
                    width_ramp=_ramp(lk.get("width_ramp")), depth_ramp=_ramp(lk.get("depth_ramp")),
                    tilt=_tilts(lk.get("tilt")),
                    widths=_sections(lk.get("widths")), depths=_sections(lk.get("depths")),
                    shares=_shares(lk.get("shares")), mesh_name=str(lk.get("mesh_name") or ""),
                    measured=clean_measured(lk.get("measured")) if _source(lk.get("source")) == config.SOURCE_MESH
                    else None,
                )
                for lk in raw.get("locks", [])
            ],
            orphans=[
                Orphan(id=int(o["id"]), name=str(o.get("name", "")), group=str(o.get("group", "")),
                       overrides=_clean_overrides(o.get("overrides")),
                       root_flip=bool(o.get("root_flip", False)), excluded=bool(o.get("excluded", False)),
                       spine=_points(o.get("spine")), handles=_handles(o.get("handles")), tilt=_tilts(o.get("tilt")),
                       widths=_sections(o.get("widths")), depths=_sections(o.get("depths")),
                       shares=_shares(o.get("shares")), root=_root_or_none(o.get("root")))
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
            territory_bake=bool(raw.get("territory_bake", False)),
            schema=SCHEMA,
        )


def migrate(raw: dict[str, Any], legacy: dict | None = None) -> dict[str, Any]:
    """Bring older JSON up to SCHEMA. A newer schema than this code knows is refused, never guessed; so is a stored
    stack holding an effect kind or field this code does not know (`effects.NewerEffect`). `legacy`: the node's
    v0.2b parms (config.LEGACY_EFFECT_PARMS) for the 7 -> 8 step."""
    version = int(raw.get("schema", 1))
    if version > SCHEMA:
        raise ValueError(f"groom_data schema {version} is newer than this tool ({SCHEMA}); update MonoFX Suite")
    if version >= 8:
        fx.check_known(raw.get("effects"))
    if version < 2:
        # v0.1 -> v0.2a: density mask layers. A v0.1 scene has none, so nothing in its hair changes; the
        # JSON on the node is rewritten only by the next edit
        raw = dict(raw)
        raw.setdefault("masks", [])
        raw.setdefault("mask_id_high", -1)
        raw["schema"] = 2
    if int(raw.get("schema", 2)) < 3:
        # 2 -> 3: the layers of the first v0.2a build held a value painted per point ("paint" layers)
        raw = dict(raw)
        raw["masks"] = [dict(m, kind=m.get("kind", "paint")) for m in raw.get("masks", [])]
        raw["schema"] = 3
    if int(raw.get("schema", 3)) < 6:
        # -> 6: density layers, each with its own number and its own mask stack (config.MASK_MODES has the
        # model). Schemas 2 to 5 were never released (dev files only); `_density_layers` says how each kind of
        # layer comes over. Dropped layers are named in `masks_dropped`, the others in `masks_converted` (the
        # panel and OnLoaded say so; the JSON on the node is rewritten only by the next edit)
        raw = dict(raw)
        keep, dropped, converted, high = _density_layers(raw, int(raw.get("schema", 3)))
        raw["masks"] = keep
        raw["masks_dropped"] = dropped
        raw["masks_converted"] = converted
        raw["mask_id_high"] = high
        raw["schema"] = 6
    if int(raw.get("schema", 6)) < 7:
        # 6 -> 7 (v0.2b): control points and drawn locks. A schema 6 file has neither (no `spine`: every lock is
        # its measured spine; every lock is of the mesh), so only the number changes; the JSON on the node is
        # rewritten only by the next edit
        raw = dict(raw)
        raw["schema"] = 7
    if int(raw.get("schema", 7)) < 8:
        # 7 -> 8 (v0.3): the effects stack. Today's per-lock clump / length_mult / frizz become the base effects,
        # in today's order (Clump, Lock tilt, Length, Frizz; Section shape pinned under them, reading the `section`
        # setting whose built-in is today's section), linking the same settings, so every lock resolves the values it
        # had. The node's clump_size / frizz_amp / frizz_freq move into them with the scene's values (`legacy`). No
        # drawn outline. The JSON on the node is rewritten only by the next edit
        raw = dict(raw)
        raw["effects"] = [json.loads(json.dumps(asdict(e))) for e in fx.base_stack(legacy_parms(legacy))]
        raw["effect_id_high"] = max(config.EFFECT_BASE_IDS.values())
        raw["sections"] = []
        raw["section_id_high"] = -1
        raw["schema"] = 8
    if int(raw.get("schema", 8)) < 9:
        # 8 -> 9 (v0.3 W2B, note 50): the lock's section Thickness is called Depth (Width x Depth). Only names
        # change, every value comes over as it was; the JSON on the node is rewritten only by the next edit
        raw = _thick_to_depth(raw)
        raw["schema"] = 9
    if int(raw.get("schema", 9)) < 10:
        # 9 -> 10 (v0.4 Territory): the split rule changes (root oval + Spread, Share), so a scene with locks keeps
        # the split it has by a bake of each lock's owners (`territory_bake`, done by the adapter, which holds the
        # split); Influence layers become Territory layers turned off, their masks kept
        raw = dict(raw)
        raw["territory_bake"] = bool(_rows(raw.get("locks")))
        raw["masks"] = [dict(m, kind="territory", on=False) if isinstance(m, dict) and m.get("kind") == "influence"
                        else m for m in _rows(raw.get("masks"))]
        raw["schema"] = 10
    if int(raw.get("schema", 10)) < 11:
        # 10 -> 11 (v0.3.x Measured): a mesh lock's `measured` is new and set only by the artist's Measure locks. A
        # schema 10 file has none, so every lock follows its card byte for byte; only the number changes
        raw = dict(raw)
        raw["schema"] = 11
    if int(raw.get("schema", 11)) < 12:
        # 11 -> 12 (t165 round 3): a Loop record may hold `rails`; a schema 11 file has none, so only the number changes
        raw = dict(raw)
        raw["schema"] = 12
    if int(raw.get("schema", 12)) < 13:
        # 12 -> 13 (t166): a lock's or group's `viewport_color` is new; a schema 12 file has none, so only the number
        # changes and the groom reads the same
        raw = dict(raw)
        raw["schema"] = 13
    return raw


_DEPTH_RENAMES = {"thick_cm": "depth_cm", "thicks": "depths"}
_DEPTH_SETTINGS = {"thick_mult": "depth_mult", "thick_min": "depth_min"}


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


def _thick_to_depth(raw: dict[str, Any]) -> dict[str, Any]:
    """Schema 8 JSON with the Thickness names (`thick_cm`, `thicks`, settings `thick_mult` / `thick_min`) as Depth."""
    raw = dict(raw)
    raw["defaults"] = _renamed(raw.get("defaults"), _DEPTH_SETTINGS)
    for key in ("groups", "locks", "orphans"):
        rows = []
        for row in _rows(raw.get(key)):
            if isinstance(row, dict):
                row = _renamed(row, _DEPTH_RENAMES)
                row["overrides"] = _renamed(row.get("overrides"), _DEPTH_SETTINGS)
                if row["overrides"] is None:
                    del row["overrides"]
            rows.append(row)
        if key in raw:
            raw[key] = rows
    if raw["defaults"] is None:
        del raw["defaults"]
    return raw


def legacy_parms(values: dict | None) -> dict[str, float]:
    """The v0.2b node parms the base effects take on migration: config.LEGACY_EFFECT_PARMS, each replaced by a finite
    number of `values` when there is one."""
    out = dict(config.LEGACY_EFFECT_PARMS)
    for k, v in (values or {}).items():
        if k in out and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            out[k] = float(v)
    return out


def _owner_density(raw: dict[str, Any], layer: dict[str, Any]) -> float:
    """The Density setting of a layer's owner in stored JSON: the lock's (the first one named), its group's,
    else the groom's."""
    def number(d, fallback):
        v = (d or {}).get("density")
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else fallback
    out = number(raw.get("defaults"), BUILTIN_DEFAULTS["density"])
    groups = {str(g.get("id")): g for g in raw.get("groups", [])}
    scope = layer.get("scope", "all")
    if scope == "group":
        return number((groups.get(str(layer.get("group", ""))) or {}).get("overrides"), out)
    if scope == "locks":
        ids = [int(i) for i in layer.get("locks", ())]
        lock = next((lk for lk in raw.get("locks", []) if int(lk.get("id", -1)) in ids), None)
        if lock is not None:
            out = number((groups.get(str(lock.get("group", ""))) or {}).get("overrides"), out)
            return number(lock.get("overrides"), out)
    return out


def _layer_name(m: dict[str, Any]) -> str:
    return str(m.get("name") or m.get("id", "?"))


def _density_layers(raw: dict[str, Any], version: int) -> tuple[list[dict], list[str], list[str], int]:
    """The layers of a schema 2 to 5 file as schema 6 rows: (rows, names dropped, names converted, the highest
    layer id now in use). What a stored layer becomes:
      - "= D strands / cm2" under a painted mask (every schema 4 layer; a schema 3 fill layer in strands / cm2,
        Replace): a density layer of that D, opacity and owner, whose mask is one paint layer holding the
        stored mask (it keeps the old id, so the paint on the node is found). The same result as before.
      - a layer of the 0..1 mask (schema 5; schema 2 / 3 paint layers and factor fills 0..1, read as schema 5
        read them): the layers of one owner become the mask stack of ONE density layer of that owner, marked
        `legacy`, whose D is the owner's Density setting when the file is read. A legacy layer's mask blends by
        the older build's own rule (`logic.legacy_mask`), so it gives what it gave: white the owner's Density,
        black no hair, Multiply / Min / a grey fill the automatic groom thinned (a factor m over unpainted skin
        is exactly a layer of D = 0 with the mask 1 - m: m x the density below). What differs: the older build
        blended the layers of every owner that reach a lock as ONE stack in the list's order, here each
        owner's stack starts on its own and the owners apply all locks, group, lock; Normal, Multiply, Add and
        Subtract give the same either way, a Min or Max layer of a group or lock over skin an all-locks layer
        also painted compares with its own stack only.
      - a folder: gone; its opacity is multiplied into its layers', its eye switches them off.
      - dropped: a factor over 1 and a strands / cm2 layer in another blend mode than Replace (schema 3)."""
    stored = list(raw.get("masks", []))
    high = max([int(raw.get("mask_id_high", -1))] + [int(m["id"]) for m in stored])
    folders = {int(m["id"]): m for m in stored if m.get("kind") == "folder"}
    dropped, converted, rows = [], [], []
    by_owner: dict[tuple, dict] = {}

    def through_folder(m, row):
        folder = folders.get(m.get("parent")) if isinstance(m.get("parent"), int) else None
        if folder is not None:
            row["opacity"] = _number(row.get("opacity"), 1.0) * _number(folder.get("opacity"), 1.0)
            row["on"] = bool(row.get("on", True)) and bool(folder.get("on", True))
        return row

    for m in stored:
        kind = m.get("kind", "paint" if version < 4 else "fill")
        if kind == "folder":
            continue
        absolute = version == 4 or (version < 4 and kind == "fill" and m.get("unit") == "density")
        if absolute:
            if version < 4 and m.get("mode", "replace") != "replace":
                dropped.append(_layer_name(m))
                continue
            high += 1
            rows.append(through_folder(m, {
                "id": high, "kind": "density", "name": _layer_name(m), "on": m.get("on", True),
                "opacity": m.get("opacity", 1.0), "density": m.get("value", config.MASK_DENSITY_DEFAULT),
                "scope": m.get("scope", "all"), "group": m.get("group", ""), "locks": list(m.get("locks", ()))}))
            rows.append({"id": int(m["id"]), "kind": "paint", "name": "Mask", "parent": high, "value": 1.0})
            converted.append(_layer_name(m))
            continue
        row = _carry_mask(m, version) if version < 5 else dict(m)
        if row is None:
            dropped.append(_layer_name(m))
            continue
        key = (row.get("scope", "all"), row.get("group", ""), tuple(sorted(int(i) for i in row.get("locks", ()))))
        owner = by_owner.get(key)
        if owner is None:
            high += 1
            owner = {"id": high, "kind": "density", "name": f"Older build {len(by_owner) + 1}", "on": True,
                     "opacity": 1.0, "density": _owner_density(raw, row), "scope": key[0], "group": key[1],
                     "locks": list(key[2]), "legacy": True}
            by_owner[key] = owner
            rows.append(owner)
        rows.append(through_folder(m, {
            "id": int(row["id"]), "kind": "fill" if row.get("kind") == "fill" else "paint", "name": _layer_name(row),
            "on": row.get("on", True), "mode": row.get("mode", "normal"), "opacity": row.get("opacity", 1.0),
            "value": row.get("value", 1.0), "parent": owner["id"]}))
        converted.append(_layer_name(m))
    return rows, dropped, converted, high


def _carry_mask(raw: dict[str, Any], version: int) -> dict[str, Any] | None:
    """A 0..1 layer of schema 2 or 3 as schema 5 read it, None when it has no meaning as a mask value: a paint
    layer stays (its values were factors, used up to 8: stored values are read clamped to 0..1; "replace" is
    Normal); a fill layer with a factor in 0..1 becomes a paint layer of that one value under the mask it had
    (its stored mask is its coverage). None: a factor over 1."""
    kind = raw.get("kind", "paint")
    out = {k: v for k, v in raw.items() if k != "unit"}
    mode = raw.get("mode", "multiply")
    out["mode"] = "normal" if mode == "replace" else mode
    if kind == "paint":
        return dict(out, kind="paint", value=1.0)
    value = raw.get("value", 1.0)
    if raw.get("unit", "factor") != "factor" or not isinstance(value, (int, float)) or not 0.0 <= value <= 1.0:
        return None
    return dict(out, kind="paint", value=float(value))


def dropped_masks(text: str | None) -> list[str]:
    """Names of the layers a stored `groom_data` holds that this version drops on reading (`migrate`). Empty
    for anything else, unreadable JSON too."""
    return _migration_names(text, "masks_dropped")


def converted_masks(text: str | None) -> list[str]:
    """Names of the layers of an older test build that this version reads as density layers (`migrate`)."""
    return _migration_names(text, "masks_converted")


def _migration_names(text: str | None, key: str) -> list[str]:
    if not text or not text.strip():
        return []
    try:
        raw = json.loads(text)
        return list(migrate(raw).get(key, [])) if int(raw.get("schema", 1)) < SCHEMA else []
    except (ValueError, TypeError, KeyError, AttributeError):
        return []


def _names(names: list[str]) -> str:
    return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")


def dropped_text(names: list[str], converted: list[str] | None = None) -> str:
    """What the artist is told when a scene of an older test build was opened: layers dropped, layers read
    as density layers. "" for none."""
    parts = []
    if names:
        parts.append(f"{len(names)} layer{'s' if len(names) != 1 else ''} from an older test build dropped "
                     f"({_names(names)})")
    if converted:
        parts.append(f"{len(converted)} layer{'s' if len(converted) != 1 else ''} from an older test build "
                     f"{'are' if len(converted) != 1 else 'is'} now in density layers ({_names(converted)}): "
                     'a "= D" layer became a density layer of D under its mask; 0..1 mask layers are kept in '
                     '"Older build" layers that blend as before (white = the Density setting, black = no hair, '
                     "Multiply and Min thin the automatic groom)")
    return "; ".join(parts)


__all__ = [
    "SCHEMA", "BUILTIN_DEFAULTS", "SETTING_KEYS", "SECTION_SETTING", "VIEWPORT_COLOR_SETTING", "PAINT_KINDS", "FILL_KINDS",
    "Measured", "NewerRecord", "clean_measured", "MEASURED_ARRAYS", "rails_ok",
    "measured_digest", "measured_section", "measured_by",
    "Group", "Lock", "Orphan", "MaskLayer", "Section", "Point", "GroomData", "migrate", "legacy_parms", "numeric",
    "dropped_masks", "converted_masks", "dropped_text", "base_layer",
]
