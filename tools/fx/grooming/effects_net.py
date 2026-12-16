"""
MONO Grooming v0.3, B2: a lock's resolved effects stack as the flat arrays the HDA's per-lock loop reads
(docs/plans/grooming_v0_3.md, S1's feedback loop; the B1 contract block). Pure: no `hou`, numpy only for the
section tables.

The Python SOP `fx_stack` (apps/houdini/grooming_fx.py) writes, per keyed spine prim (one lock):
  fx_n      int        effects to run, in stack order (bottom first)
  fx_kind   int[]      KIND_CODES of each
  fx_p      float[]    STRIDE floats each (common slots, then the kind's, see SLOT_* and pack_effect)
  fx_s      string[]   STR_STRIDE strings each: numbers hscript reads as doubles (hairclump's size and tightness:
                       the v0.2b node gave hairclump the parm's double, a float32 attribute would not be the same)
  fx_r      float[]    every ramp of the lock's stack, (u, v) pairs on its curve (a Clump's Profile: u, v, basis); an
                       effect's slots give offset and count
  fx_sec_*  float[]    the Section shape's keys (u, aspect or -1, SECTION_RAYS radii each), its flags (fx_sec: present,
                       override mesh, full, and 1 when the lock grows on its card's rails, t165 round 3)
  fx_key    string     the effects' part of the lock's cache key (effects.lock_key: "" when nothing reaches it)

Lengths are SCENE UNITS in the arrays (`unit_cm` = cm per scene unit): what the VEX compares with P. A base
effect's numbers that came from the v0.2b node parms are passed as they are stored (scene units, cycles over the
strand), so a migrated scene's loop gets the same floats it got from the parms.
"""

from __future__ import annotations

import functools
import json
import math

from tools.fx.grooming import config, ramp_curve
from tools.fx.grooming import effects as fx

KIND_CODES: dict[str, int] = {"section": 1, "clump": 2, "tilt": 3, "length": 4, "frizz": 5, "curl": 6, "kink": 7,
                              "bend": 8}
STRIDE = 32
STR_STRIDE = 6
# common slots of every effect
SLOT_OPACITY, SLOT_AMOUNT, SLOT_VARIATION, SLOT_SEED, SLOT_MASK, SLOT_RAMP, SLOT_RAMP_N, SLOT_RAMP_UNIT = range(8)
SLOT_ID = 8                     # the effect's id (for Show influence / tests; not read by the hair)
SLOT_BASE = 9                   # 1 for a classic Length (it keeps v0.2b's code: byte-equal)
P0 = 10                         # first slot of the kind's own params
LENGTH_MODES = {"multiply": 0, "set": 1, "add": 2, "subtract": 3}
BEND_AXES = {"down": 0, "lock_width": 1, "lock_thick": 2, "random": 3}
# a Curl or Kink starts from the root over this length (cm): a full offset at the second point made a corner at the
# root (S2 used 1.5 cm as the root fade)
ROOT_FADE_CM = 1.5
# points a turn of a Curl while a slider drags its lock (the drag preview, DRAG_SEGMENTS points a strand): the release
# grows it at CURL_POINTS_PER_TURN. 6 draws a hexagonal helix: a preview of where the curl goes, not its look
CURL_DRAG_POINTS_PER_TURN = 6
# Kink's gain follows the noise cycles a strand spans (the lead's call, 2026-12-04; t109 round 3): with the fixed
# x 2.18 (effects.kink_noise_scale, S2 at 0.6 / 0.9 per cm) a strand spanning few cycles reached less of the asked
# amplitude (the per-strand p95 offset across the strand, median over strands: 0.58 at 0.3 cycles, 0.86 at 2.5, 1.00
# past 12; Helen, Kink 0.25 cm at 0.1-1.5 per cm). Fitted on that: ratio(c) = 1 - A exp(-sqrt(c / B)), within 2.2 % of
# the medians from 0.3 to 17 cycles. The noise is multiplied by 1 / ratio(c) on top of x 2.18; c = the strand's length
# x the mean of its two (limited) frequencies, held at KINK_GAIN_CYCLES_MIN or more (a strand spanning almost no
# cycle would get a runaway gain: x 1.83 at the hold).
KINK_GAIN_A = 0.75
KINK_GAIN_B = 0.8
KINK_GAIN_CYCLES_MIN = 0.2


def kink_gain(cycles: float) -> float:
    """The factor on Kink's noise (over effects.kink_noise_scale) for a strand spanning `cycles` noise cycles: the
    VEX in build_hda (VEX_FX_KINK) computes the same per strand."""
    c = max(float(cycles), KINK_GAIN_CYCLES_MIN)
    return 1.0 / (1.0 - KINK_GAIN_A * math.exp(-math.sqrt(c / KINK_GAIN_B)))


def _ramp(ramp: dict | None, unit_cm: float, out: list[float]) -> tuple[float, float, float]:
    """(offset, keys, unit) of `ramp` appended to `out` (u in shares, or in scene units for a ramp in cm); no ramp
    (1 all along) is (-1, 0, 0)."""
    if not ramp:
        return -1.0, 0.0, 0.0
    off = len(out)
    cm = ramp.get("unit") == "cm"
    pairs = fx.ramp_pairs(ramp)
    for u, v in pairs:
        out.extend((float(u) / unit_cm if cm else float(u), float(v)))
    return float(off), float(len(pairs)), 1.0 if cm else 0.0


@functools.lru_cache(maxsize=256)
def _slots(keys: tuple) -> tuple:
    return tuple(tuple(k) for k in ramp_curve.in_slots(keys, config.CLUMP_PROFILE_SLOTS))


BASIS_CODES = {b: i for i, b in enumerate(ramp_curve.BASES)}    # hou.rampBasis, as a ramp parm's interp takes it


def _profile(profile: dict | None, out: list[float]) -> tuple[float, float]:
    """(offset, points) of a clump level's Profile appended to `out`: config.CLUMP_PROFILE_SLOTS points (u, v, basis),
    what Hair Clump's own ramp parm holds (`fx_pf<level>`); Hair Clump's default when the level has none."""
    off = len(out)
    for u, v, b in _slots(tuple(tuple(k) for k in (profile["keys"] if profile else config.CLUMP_PROFILE_DEFAULT))):
        out.extend((float(u), float(v), float(BASIS_CODES[b])))
    return float(off), float(config.CLUMP_PROFILE_SLOTS)


def _num(v) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def pack_effect(e: fx.LockEffect, unit_cm: float, ramps: list[float]) -> tuple[list[float], list[str]]:
    """One effect's STRIDE floats and STR_STRIDE strings. `ramps` grows by its ramps."""
    u = max(float(unit_cm), 1e-9)
    p = [0.0] * STRIDE
    s = [""] * STR_STRIDE
    p[SLOT_OPACITY], p[SLOT_AMOUNT], p[SLOT_VARIATION] = float(e.opacity), float(e.amount), float(e.variation)
    p[SLOT_SEED] = float(e.seed % 16777216)          # float32 holds every whole number up to 2^24
    p[SLOT_MASK] = float(e.id) if e.masked else -1.0
    p[SLOT_RAMP], p[SLOT_RAMP_N], p[SLOT_RAMP_UNIT] = _ramp(e.ramp, u, ramps)
    p[SLOT_ID] = float(e.id)
    p[SLOT_BASE] = 1.0 if e.classic else 0.0         # a Length of an older groom: v0.2b's cut (VEX_FX_LENGTH)
    q = e.params
    k = e.kind
    if k == "clump":
        levels = q["levels"]
        p[P0] = float(len(levels))
        p[P0 + 1] = _num(q["blend"])
        p[P0 + 2] = float(q["stray_amount"])
        p[P0 + 3] = float(q["stray_rate"])
        p[P0 + 4] = 1.0 if q["preserve_length"] else 0.0
        p[P0 + 5] = float(q["crossover"])
        for i, lv in enumerate(levels[:3]):
            p[P0 + 6 + i] = float(lv["tightness"])
            s[i] = repr(float(lv["size"]))           # hscript atof(): the double hairclump got from the parm
            s[3 + i] = repr(float(lv["tightness"]))
            p[P0 + 9 + i], p[P0 + 12 + i] = _profile(lv.get("profile"), ramps)
    elif k == "length":
        mode = LENGTH_MODES[q["mode"]]
        p[P0] = float(mode)
        p[P0 + 1] = 1.0 if q["method"] == "scale" else 0.0
        v = _num(q["value"])
        p[P0 + 2] = v if mode == 0 else v / u        # set / add / subtract: cm -> scene units
        p[P0 + 3] = float(q["random_min"])
        p[P0 + 4] = float(q["random_max"])
        p[P0 + 5] = float(q["cull_below_cm"]) / u
    elif k == "frizz":
        p[P0] = float(q["amplitude"])                # scene units (the v0.2b parm's)
        p[P0 + 1] = float(q["frequency"])            # cycles over the strand
        p[P0 + 2] = float(q["random_frequency"])
        p[P0 + 3] = float(q["tip_bias"])
        p[P0 + 4] = _num(q["value"])
    elif k == "curl":
        p[P0] = float(q["radius_cm"]) / u
        p[P0 + 1] = float(q["turns_per_cm"]) * u     # turns per scene unit
        p[P0 + 2] = 1.0 if q["direction"] == "axis" else 0.0
        p[P0 + 3:P0 + 6] = [float(c) for c in q["axis"]]
        p[P0 + 6] = float(q["phase_random"])
        p[P0 + 7:P0 + 10] = _ramp(q["radius_ramp"], u, ramps)
        p[P0 + 10:P0 + 13] = _ramp(q["turns_ramp"], u, ramps)
        p[P0 + 13] = float(config.CURL_POINTS_PER_TURN)
        p[P0 + 14] = float(config.CURL_POINTS_CAP)
        p[P0 + 15] = ROOT_FADE_CM / u
        p[P0 + 16] = fx.curl_turns_max(q) * u        # the densest turns asked: the points rule
        p[P0 + 17] = float(CURL_DRAG_POINTS_PER_TURN)  # the same rule while a slider drags the lock
    elif k == "kink":
        p[P0] = fx.kink_noise_scale(float(q["amplitude_cm"])) / u
        p[P0 + 1] = float(q["frequency_x"]) * u
        p[P0 + 2] = float(q["frequency_y"]) * u
        p[P0 + 3] = 1.0 if q["limit_frequency"] else 0.0
        p[P0 + 4] = float(config.KINK_POINTS_PER_PERIOD)
        p[P0 + 5] = ROOT_FADE_CM / u
        p[P0 + 6], p[P0 + 7], p[P0 + 8] = KINK_GAIN_A, KINK_GAIN_B, KINK_GAIN_CYCLES_MIN   # kink_gain's curve
    elif k == "bend":
        p[P0] = math.radians(float(q["angle_deg"]))
        p[P0 + 1] = float(BEND_AXES[q["axis"]])
        p[P0 + 2] = float(q["start"])
        p[P0 + 3:P0 + 6] = _ramp(q["stiffness"], u, ramps)
    elif k == "section":
        spec = q.get("value") or {}
        p[P0] = 1.0 if spec.get("override_mesh") else 0.0
        p[P0 + 1] = 1.0 if section_full(e) else 0.0
    return p, s


def section_full(e: fx.LockEffect) -> bool:
    """Every strand of the lock takes the whole shape (w = 1 on every point): opacity and amount 1, no ramp under
    1, no painted mask. Then the made mesh is the shape itself, else the outer envelope (Q13 D)."""
    if e.opacity < 1.0 or e.amount < 1.0 or e.masked:
        return False
    return not e.ramp or all(v >= 1.0 for _, v in fx.ramp_pairs(e.ramp))


_TABLES: dict[str, list] = {}


def _key_table(k: dict, outlines: dict | None) -> list[float]:
    key = json.dumps([k, (outlines or {}).get(int(k["shape"][len(config.SECTION_REF):]))
                      if k["shape"].startswith(config.SECTION_REF) else None], sort_keys=True)
    R = _TABLES.get(key)
    if R is None:
        try:
            R = [float(x) for x in fx.key_table(k, outlines)]
        except KeyError:
            R = [float(x) for x in fx.box_table()]
        if len(_TABLES) > 512:
            _TABLES.clear()
        _TABLES[key] = R
    return R


# v0.4 W1: a measured lock's expanded keys by (spec, outlines, record digest): built once, not on every cook (accept_v03's
# recook steps took 2.7 s on a converted Helen rebuilding 61 x 25 stations each cook)
_MEASURED_KEYS: dict[str, list] = {}


def measured_tables(measured, flip: bool = False):
    """v0.4 W1: (u, R) of a measured record's stations along the lock as the network grows it: u from the root, R the
    outline at SECTION_RAYS rays (`logic.outline_rays`). A flipped lock (root_flip) reads its stations from the other
    end, and its thickness side turns over (spine_flip), so each outline is mirrored across the width axis."""
    import numpy as np
    from tools.fx.grooming import logic
    u = np.asarray(measured.values("u"), dtype=float)
    R = np.asarray([logic.outline_rays(r) for r in measured.rows("outline")], dtype=float)
    if flip:
        n = R.shape[1]
        u = 1.0 - u[::-1]
        R = R[::-1][:, (-np.arange(n)) % n]
    keep = merged_stations(u, R)
    return u[keep], R[keep]


def merged_stations(u, R, tol: float = config.MEASURED_KEY_TOL) -> list[int]:
    """v0.4 W1 round 2: the stations kept as section keys, ends always: a station is left out when its outline is
    within `tol` (largest radius off on any ray) of the outlines of the kept stations either side, blended by u as
    `keys_at` blends them (Douglas-Peucker along the lock). Fewer keys, fewer rays to blend in made_mesh."""
    import numpy as np
    n = len(u)
    if n <= 2:
        return list(range(n))
    keep = {0, n - 1}
    todo = [(0, n - 1)]
    while todo:
        i, j = todo.pop()
        if j - i < 2:
            continue
        f = ((u[i + 1:j] - u[i]) / max(u[j] - u[i], 1e-12))[:, None]
        err = np.max(np.abs(R[i + 1:j] - (R[i] + (R[j] - R[i]) * f)), axis=1)
        k = int(np.argmax(err))
        if err[k] > tol:
            m = i + 1 + k
            keep.add(m)
            todo += [(i, m), (m, j)]
    return sorted(keep)


def section_keys(spec: dict, outlines: dict | None, measured=None,
                 flip: bool = False) -> list[tuple[float, list[float], float]]:
    """[(u, SECTION_RAYS radii, aspect or -1)] of a resolved section spec; a key naming a drawn outline that is gone
    reads as today's section (B1: "a key naming a missing outline reads as auto"). Tables are kept by spec.
    v0.4 W1: with a lock's measured record, a "measured" key is the stored card: the keys come out at every station
    and every spec key's u, each the spec keys blended there as `keys_at` blends them (a measured key read at that u)."""
    keys = spec["keys"]
    if measured is None or not any(k["shape"] == config.SECTION_MEASURED for k in keys):
        out = []
        for k in keys:
            a = k.get("aspect")
            out.append((float(k["u"]), _key_table(k, outlines), float(a) if a is not None else -1.0))
        return out
    from tools.fx.grooming import model
    ckey = json.dumps([keys, outlines and {str(k): v for k, v in outlines.items()}, model.measured_digest(measured, flip)],
                      sort_keys=True)
    hit = _MEASURED_KEYS.get(ckey)
    if hit is not None:
        return hit
    import numpy as np
    mu, mR = measured_tables(measured, flip)

    def m_at(x: float):
        if x <= mu[0]:
            return mR[0]
        if x >= mu[-1]:
            return mR[-1]
        j = int(np.searchsorted(mu, x, side="right")) - 1
        j = min(max(j, 0), len(mu) - 2)
        f = (x - mu[j]) / max(mu[j + 1] - mu[j], 1e-9)
        return mR[j] + (mR[j + 1] - mR[j]) * f

    ku = [float(k["u"]) for k in keys]
    ka = [float(k["aspect"]) if k.get("aspect") is not None else -1.0 for k in keys]
    tabs = [None if k["shape"] == config.SECTION_MEASURED else np.asarray(_key_table(k, outlines)) for k in keys]
    out = []
    for x in sorted(set(ku) | {float(v) for v in mu}):
        nk = len(keys)
        if x <= ku[0]:
            i0 = i1 = 0
            f = 0.0
        elif x >= ku[-1]:
            i0 = i1 = nk - 1
            f = 0.0
        else:
            i0 = max(i for i in range(nk - 1) if ku[i] <= x)
            i1 = i0 + 1
            f = (x - ku[i0]) / max(ku[i1] - ku[i0], 1e-9)
        R0 = m_at(x) if tabs[i0] is None else tabs[i0]
        R1 = m_at(x) if tabs[i1] is None else tabs[i1]
        a0, a1 = ka[i0], ka[i1]
        asp = -1.0 if a0 < 0 and a1 < 0 else (a1 if a0 < 0 else (a0 if a1 < 0 else a0 + (a1 - a0) * f))
        out.append((x, [float(v) for v in R0 + (R1 - R0) * f], asp))
    if len(_MEASURED_KEYS) > 256:
        _MEASURED_KEYS.clear()
    _MEASURED_KEYS[ckey] = out
    return out


def pack_lock(stack: list[fx.LockEffect], unit_cm: float, outlines: dict | None = None, measured=None,
              flip: bool = False) -> dict:
    """The arrays of one lock (module docstring). `stack`: the effects that reach it, bottom first. `measured` /
    `flip`: a measured lock's record and root end (v0.4 W1: its "measured" section keys)."""
    kinds, p, s, ramps = [], [], [], []
    sec_u, sec_a, sec_R, sec = [], [], [], [0.0, 0.0, 0.0]
    keys_obj = None
    for e in stack:
        pe, se = pack_effect(e, unit_cm, ramps)
        kinds.append(KIND_CODES[e.kind])
        p.extend(pe)
        s.extend(se)
        if e.kind == "section":
            keys_obj = section_keys(e.params["value"], outlines, measured, flip)
            for u, R, a in keys_obj:
                sec_u.append(u)
                sec_a.append(a)
                sec_R.extend(R)
            sec = [1.0, pe[P0], pe[P0 + 1]]          # present, override_mesh, full
            # t165 round 3: a Loop record with rails, every key the measured card: the strands stay on the rails
            # (fx_section leaves them; a 4th number only then, so every other lock's arrays are as before)
            if measured is not None and getattr(measured, "rails", "") and not flip and all(
                    k["shape"] == config.SECTION_MEASURED for k in e.params["value"]["keys"]):
                sec.append(1.0)
    envelope = sec[0] > 0 and sec[2] <= 0
    hit = _RAYS_BY_KEYS.get(id(keys_obj)) if sec_R else None
    if hit is not None and hit[0] is keys_obj and hit[1] == envelope:
        rays = list(hit[2])     # v0.4 W1: a measured lock's cached keys (the same list object): no digest of its tables
    else:
        rays = section_rays([sec_R[i:i + config.SECTION_RAYS] for i in range(0, len(sec_R), config.SECTION_RAYS)],
                            envelope=envelope) if sec_R else []
        if sec_R and measured is not None:
            if len(_RAYS_BY_KEYS) > 512:
                _RAYS_BY_KEYS.clear()
            _RAYS_BY_KEYS[id(keys_obj)] = (keys_obj, envelope, list(rays))     # holds the list: its id stays its own
    return {"fx_n": len(kinds), "fx_kind": kinds, "fx_p": p, "fx_s": s, "fx_r": ramps,
            "fx_sec_u": sec_u, "fx_sec_a": sec_a, "fx_sec_R": sec_R, "fx_sec": sec, "fx_sec_rays": rays}


# the made mesh of a reshaped lock keeps only the rays its outline needs: an outline is simplified (Douglas-Peucker on
# the closed ring of SECTION_RAYS points, in the unit box) within this distance (t113 nit 3: 128 rays a ring gave 6,146
# prims a lock; ellipse -> 32 rays, rounded box 25, star 5 / 0.45 17-21, diamond 4-8)
SECTION_RING_TOL = 0.005
_RAYS: dict[bytes, list[int]] = {}
_RAYS_ALL: dict[bytes, list[int]] = {}
_RAYS_BY_KEYS: dict[int, tuple] = {}


def _dp_closed(P, tol: float):
    import numpy as np
    n = len(P)
    keep = np.zeros(n, dtype=bool)
    i1 = int(np.argmax(np.linalg.norm(P - P[0], axis=1)))
    keep[[0, i1]] = True
    stack = [(0, i1), (i1, 0)]
    while stack:
        a, b = stack.pop()
        idx = [(a + k) % n for k in range(1, (b - a) % n)]
        if not idx:
            continue
        A, ab = P[a], P[b] - P[a]
        L = float(np.hypot(ab[0], ab[1]))
        Q = P[idx] - A
        d = np.abs(ab[0] * Q[:, 1] - ab[1] * Q[:, 0]) / L if L > 1e-12 else np.hypot(Q[:, 0], Q[:, 1])
        j = int(np.argmax(d))
        if d[j] > tol:
            m = idx[j]
            keep[m] = True
            stack += [(a, m), (m, b)]
    return np.flatnonzero(keep)


def section_rays(tables, envelope: bool = False, tol: float = SECTION_RING_TOL) -> list[int]:
    """The ray indices (of SECTION_RAYS) a reshaped lock's made-mesh ring keeps: the union over its keys' outlines of the
    rays a closed-polyline simplification within `tol` keeps (and, when the shape is partly applied, of the outer
    envelope's: the larger of today's box and the shape on each ray). The same rays on every ring of the lock."""
    import hashlib
    import numpy as np
    k = config.SECTION_RAYS
    # v0.4 W1: a measured lock has a key a station (25 on Helen, 1,525 tables a groom, past _RAYS' 512): its whole set
    # is kept by one digest, so a cook looks it up once per lock
    whole = hashlib.blake2b(b"".join(np.asarray(R, dtype=float).tobytes() for R in tables)
                            + bytes([int(envelope)]) + repr(tol).encode(), digest_size=16).digest()
    if whole in _RAYS_ALL:
        return list(_RAYS_ALL[whole])
    th = 2 * math.pi * np.arange(k) / k
    out: set[int] = set()
    box = fx.box_table(k)
    for R in tables:
        R = np.asarray(R, dtype=float)
        key = R.tobytes() + bytes([int(envelope)]) + repr(tol).encode()
        hit = _RAYS.get(key)
        if hit is None:
            hit = set()
            for r in ([R, np.maximum(R, box)] if envelope else [R]):
                hit |= {int(j) for j in _dp_closed(np.stack([r * np.cos(th), r * np.sin(th)], 1), tol)}
            if len(_RAYS) > 512:
                _RAYS.clear()
            _RAYS[key] = sorted(hit)
            hit = _RAYS[key]
        out |= set(hit)
    if len(_RAYS_ALL) > 512:
        _RAYS_ALL.clear()
    _RAYS_ALL[whole] = sorted(out)
    return sorted(out)


def _f32(v) -> float:
    """The number as the network's float32 attribute holds it."""
    import struct
    return struct.unpack("f", struct.pack("f", float(v)))[0]


def acts(e: fx.LockEffect) -> bool:
    """False for an effect whose numbers move no strand: the network's own early returns (Frizz at 0, Length x1 with
    no random factor or cull, Kink or Curl of no amplitude, Bend of 0 deg). Such an effect is neither run nor in the
    lock's key, so editing a number it does not use (the base Frizz amplitude on a lock whose frizz is 0) recooks
    nothing, and the hair is the same bytes as running it."""
    q = e.params
    if e.kind == "frizz":
        return _f32(_num(q["value"])) > 0 and float(q["amplitude"]) > 0
    if e.kind == "length":
        if q["mode"] != "multiply" or q["random_min"] != 1.0 or q["random_max"] != 1.0 or q["cull_below_cm"] > 0:
            return True
        v = _f32(_num(q["value"]))
        if v == 1.0 or v <= 0.0:
            return False
        return not (e.variation == 0 and abs(v - 1.0) <= 1e-4)
    if e.kind == "kink":
        return float(q["amplitude_cm"]) > 0
    if e.kind == "curl":
        return float(q["radius_cm"]) > 0
    if e.kind == "bend":
        return float(q["angle_deg"]) != 0.0
    return True


def stack_key(stack: list[fx.LockEffect], layer_digests: dict | None = None) -> str:
    """The effects' part of the lock's key (S3, B1's rule): "" when none reaches it."""
    return fx.lock_key(fx.reaching(stack, layer_digests))


def reaching_stack(stack: list[fx.LockEffect], layer_digests: dict | None = None) -> list[fx.LockEffect]:
    """The effects of `stack` that reach the lock: a masked effect whose layer is 0 over the lock's region does
    not run there (and is not in its key)."""
    ids = {i for i, _, _ in fx.reaching(stack, layer_digests)}
    return [e for e in stack if e.id in ids]


ARRAY_ATTRIBS = ("fx_kind", "fx_p", "fx_s", "fx_r", "fx_sec_u", "fx_sec_a", "fx_sec_R", "fx_sec", "fx_sec_rays")

__all__ = ["KIND_CODES", "STRIDE", "STR_STRIDE", "P0", "ROOT_FADE_CM", "kink_gain", "acts", "pack_effect", "pack_lock", "section_full",
           "section_keys", "section_rays", "stack_key", "reaching_stack", "ARRAY_ATTRIBS"]
