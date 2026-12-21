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
                       override mesh, full, and 1 when the lock grows on its card's rails, t165 round 3;
                       1 and those rings' corner factors when its last rings follow
                       the card's slanted end, t245)
  fx_key    string     the effects' part of the lock's cache key (effects.lock_key: "" when nothing reaches it)

Lengths are SCENE UNITS in the arrays (`unit_cm` = cm per scene unit): what the VEX compares with P. A base
effect's numbers that came from the v0.2b node parms are passed as they are stored (scene units, cycles over the
strand), so a migrated scene's loop gets the same floats it got from the parms.
"""

from __future__ import annotations

import functools
import itertools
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
# t251: Length's / Frizz's "per clump" slot, 1 only where a Clump runs before it on the lock (`pack_lock`): above any
# Clump every strand still carries clumpid = its lock_id, one "clump" the whole lock, so it draws per strand there
PER_CLUMP_SLOT: dict[str, int] = {"length": P0 + 6, "frizz": P0 + 5}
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
        p[P0 + 6] = 1.0 if q.get("per") == "clump" else 0.0
    elif k == "frizz":
        p[P0] = float(q["amplitude"])                # scene units (the v0.2b parm's)
        p[P0 + 1] = float(q["frequency"])            # cycles over the strand
        p[P0 + 2] = float(q["random_frequency"])
        p[P0 + 3] = float(q["tip_bias"])
        p[P0 + 4] = _num(q["value"])
        p[P0 + 5] = 1.0 if q.get("per") == "clump" else 0.0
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
    clumped = False
    for e in stack:
        pe, se = pack_effect(e, unit_cm, ramps)
        if e.kind in PER_CLUMP_SLOT and not clumped:
            pe[PER_CLUMP_SLOT[e.kind]] = 0.0          # no clump ids yet: per strand
        clumped = clumped or e.kind == "clump"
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
            # t245: a 5th, the same way, for a record whose last rings follow its card's slanted end (`tip_rings`)
            if measured is not None and (measured.rails or measured.tip_rings) and not flip and all(
                    k["shape"] == config.SECTION_MEASURED for k in e.params["value"]["keys"]):
                sec.append(1.0 if measured.rails else 0.0)
                if measured.tip_rings:
                    sec.append(1.0)
    envelope = sec[0] > 0 and sec[2] <= 0
    hit = _RAYS_BY_KEYS.get(id(keys_obj)) if sec_R else None
    if hit is not None and hit[0] is keys_obj and hit[1] == envelope:
        rays, lean = list(hit[2]), list(hit[3])     # v0.4 W1: a measured lock's cached keys (the same list object)
    else:
        rays, lean = section_ring(
            [sec_R[i:i + config.SECTION_RAYS] for i in range(0, len(sec_R), config.SECTION_RAYS)], envelope=envelope,
            sizes=key_sizes(keys_obj, measured, flip) if measured is not None else None) if sec_R else ([], [])
        if sec_R and measured is not None:
            if len(_RAYS_BY_KEYS) > 512:
                _RAYS_BY_KEYS.clear()
            _RAYS_BY_KEYS[id(keys_obj)] = (keys_obj, envelope, list(rays), list(lean))     # holds the list: its id stays its own
    if len(sec) > 4:
        rays, lean, tips = tip_ring(measured, keys_obj)
        sec = sec + tips
    return {"fx_n": len(kinds), "fx_kind": kinds, "fx_p": p, "fx_s": s, "fx_r": ramps,
            "fx_sec_u": sec_u, "fx_sec_a": sec_a, "fx_sec_R": sec_R, "fx_sec": sec, "fx_sec_rays": rays,
            "fx_sec_lean": lean}


_TIP_RAYS: dict = {}


def tip_ring(measured, keys_obj) -> tuple[list[int], list[float], list[float]]:
    """t245: (rays, lean, tip lean) of a lock whose last rings follow its card's slanted end (`Measured.tip_rings`): as
    `section_ring`, the rays picked for the sections and those rings together (a ring's corners lie elsewhere on the
    end edge than on a section), one of them always the card's own point; the tip lean a factor per tip ring and ray."""
    from tools.fx.grooming import logic, model
    key = (model.measured_digest(measured), hash(repr(keys_obj)))
    if key not in _TIP_RAYS:
        import numpy as np
        kr, v = config.SECTION_RAYS, np.asarray(measured.values("tip_rings"))
        k, i0, m, tip = (int(x) for x in v[:4])
        Y = v[4:].reshape(k - 1 - i0, m, 4)
        SP, T, A = (np.asarray(measured.values(a)).reshape(-1, 3) for a in ("points", "tangent", "axis"))
        at = np.arange(kr) * m / kr
        lo, f = np.floor(at).astype(int), (at - np.floor(at))[:, None]
        tips, sides, at3 = [], [], []
        for L in Y:
            c, t, a = logic._spine_at(SP, T, A, L[:, 0] * (k - 1))
            Q = c + a * L[:, 1:2] + np.cross(t, a) * L[:, 2:3] + t * L[:, 3:4]
            at3.append(Q[lo] * (1 - f) + Q[(lo + 1) % m] * f)
            Q = Q - Q.mean(0)
            Z = Q @ np.linalg.svd(Q, full_matrices=False)[2].T
            X = Z[:, :2].copy()
            if float((X[:, 0] * np.roll(X[:, 1], -1) - np.roll(X[:, 0], -1) * X[:, 1]).sum()) < 0:
                X[:, 1] *= -1
            tips.append(X[lo] * (1 - f) + X[(lo + 1) % m] * f)
            Z = Z[:, [0, 2]]                                     # an end edge is no flat ring: its waves seen from the side
            sides.append(Z[lo] * (1 - f) + Z[(lo + 1) % m] * f)
        tips, sides, at3 = np.asarray(tips), np.asarray(sides), np.asarray(at3)
        th = 2 * math.pi * np.arange(kr) / kr
        secs = np.asarray([q[1] for q in keys_obj], dtype=float)[:, :, None] * np.stack([np.cos(th), np.sin(th)], 1)
        secs = secs * key_sizes(keys_obj, measured)[:, None, :]
        ease = (np.arange(1, len(tips) + 1) / len(tips)) ** 2
        # the square sections on the lock's lower half, above the tip rings: the same rays draw them, through a bend too
        up = np.arange(k // 2, i0 + 1)
        R, C = np.asarray(measured.values("outline")).reshape(k, -1), np.asarray(measured.values("centre")).reshape(k, 2)
        at = np.arange(kr) * R.shape[1] / kr
        lo, f = np.floor(at).astype(int), at - np.floor(at)
        half = 0.5 * np.stack([measured.values("width"), measured.values("depth")], 1)
        flat = (R[:, lo] * (1 - f) + R[:, (lo + 1) % R.shape[1]] * f)[:, :, None] * np.stack([np.cos(th), np.sin(th)], 1)
        flat = flat * half[:, None]
        above = (SP[:, None] + (C * half)[:, None, :1] * A[:, None] + (C * half)[:, None, 1:] * np.cross(T, A)[:, None]
                 + flat[..., :1] * A[:, None] + flat[..., 1:] * np.cross(T, A)[:, None])[up]
        point = int(round(tip * kr / m)) % kr
        # the card is thinnest at its end edge, and waves: rays that miss a wave put one sheet through the other there. The
        # rays of the rings seen flat, then seen from the side too, the end edge counting more: the first whose
        # rings go clear of each other, else those that cross least
        best = None
        for side, weight in itertools.product((0.0, 1.0, 0.5, 2.0), (1.0, 2.0, 1.5, 4.0)):
            more = 1.0 + (weight - 1.0) * ease[:, None, None]
            rays = _best_rays(np.concatenate([secs, tips * more] + ([sides * more * side] if side else [])),
                              config.SECTION_RING_MAX)
            if point not in rays:
                rays[int(np.argmin([abs((r - point + kr // 2) % kr - kr // 2) for r in rays]))] = point
                rays.sort()
            lean = np.asarray(_ring_lean(tips, rays)).reshape(len(tips), -1)
            # the last ring lies on the card's own end edge, its two sheets a few mm apart: a corner leant out from the
            # ring's middle crossed the other sheet there
            lean += (1.0 - lean) * ease[:, None]
            C = at3[:, rays]
            mid = C.mean(axis=1, keepdims=True)
            crossed = _strip_crossings(np.concatenate([above[:, rays], mid + (C - mid) * lean[:, :, None]]))
            if best is None or crossed < best[0]:
                best = (crossed, rays, lean)
            if not crossed:
                break
        _, rays, lean = best
        if len(_TIP_RAYS) > 512:
            _TIP_RAYS.clear()
        _TIP_RAYS[key] = (rays, _ring_lean(secs, rays), [float(x) for x in lean.ravel()])
    rays, lean, tips = _TIP_RAYS[key]
    return list(rays), list(lean), list(tips)


# the made mesh of a reshaped lock keeps only the rays its outline needs: an outline is simplified (Douglas-Peucker on
# the closed ring of SECTION_RAYS points, in the unit box) within this distance (t113 nit 3: 128 rays a ring gave 6,146
# prims a lock; ellipse -> 32 rays, rounded box 25, star 5 / 0.45 17-21, diamond 4-8)
SECTION_RING_TOL = 0.005
_RAYS: dict[bytes, list[int]] = {}
_RAYS_ALL: dict[bytes, tuple[list[int], list[float]]] = {}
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


def _ring_errors(X, longest: int):
    """E[a, L]: over every outline of X (n, SECTION_RAYS, 2), the farthest a point strictly between the rays a and a + L
    lies from the straight line between them."""
    import numpy as np
    k = X.shape[1]
    at = np.arange(k)
    E = np.zeros((k, longest + 1))
    for L in range(2, longest + 1):
        ab = X[:, (at + L) % k] - X                                              # n, k, 2
        l2 = np.maximum((ab ** 2).sum(-1), 1e-18)
        Q = X[:, (at[:, None] + np.arange(1, L)) % k] - X[:, :, None]            # n, k, L - 1, 2
        t = np.clip((Q[..., 0] * ab[:, :, None, 0] + Q[..., 1] * ab[:, :, None, 1]) / l2[:, :, None], 0.0, 1.0)
        dx, dy = Q[..., 0] - t * ab[:, :, None, 0], Q[..., 1] - t * ab[:, :, None, 1]
        E[:, L] = np.sqrt((dx * dx + dy * dy).max(axis=(0, 2)))
    return E


def _best_rays(X, count: int) -> list[int]:
    """At most `count` rays, one set for every outline of X, whose largest error (`_ring_errors`) is the least any set
    has; of the sets that reach it, one of the least sum of squared errors."""
    import numpy as np
    k = X.shape[1]
    longest = min(k // 2, 3 * -(-k // count))
    E = _ring_errors(X, longest)
    far = np.maximum.accumulate(E, axis=1)
    start = np.arange(k)

    def closes(limit):
        """The rays from which `count` steps, each as long as the limit lets it be, go round."""
        step = (far <= limit).sum(axis=1) - 1
        pos = start.copy()
        for _ in range(count):
            pos = pos + step[pos % k]
        return np.flatnonzero(pos - start >= k)

    levels = np.unique(far)
    lo, hi = 0, len(levels) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if len(closes(levels[mid])):
            hi = mid
        else:
            lo = mid + 1
    s = int(closes(levels[lo])[0])
    cost = np.where(E <= levels[lo], E ** 2, np.inf)
    D = np.full(k + 1, np.inf)                              # the least sum from ray s to s + i in c segments
    D[0] = 0.0
    back = []
    at = np.arange(k + 1)[:, None] - np.arange(1, longest + 1)          # where a segment of length L ending at i starts
    seg = np.where(at >= 0, cost[(s + at) % k, np.arange(1, longest + 1)], np.inf)
    best, best_c = np.inf, 0
    for c in range(count):
        way = np.where(at >= 0, D[at], np.inf) + seg
        L = np.argmin(way, axis=1)
        D = way[np.arange(k + 1), L]
        back.append(L + 1)
        if D[k] < best:
            best, best_c = D[k], c
    out, i = [], k
    for c in range(best_c, -1, -1):
        i -= int(back[c][i])
        out.append((s + i) % k)
    return sorted(out)


def _strip_crossings(R) -> int:
    """How often a side of the mesh over the rings R (rings x corners x 3) goes through a face of the same strip or of the
    one beside it (faces that share a corner with the side left out)."""
    import numpy as np
    n, m, _ = R.shape
    P = R.reshape(-1, 3)
    j, k = np.arange(m), (np.arange(m) + 1) % m
    sides, faces = [], []
    for g in range(n - 1):
        a, b, c, d = g * m + j, g * m + k, (g + 1) * m + k, (g + 1) * m + j
        ac = (np.linalg.norm(P[a] - P[c], axis=1) <= np.linalg.norm(P[b] - P[d], axis=1))[:, None]   # the shorter diagonal
        sides.append(np.concatenate([np.stack([a, d], 1), np.where(ac, np.stack([a, c], 1), np.stack([b, d], 1)),
                                     np.stack([d, c], 1)]))
        faces.append(np.concatenate([np.where(ac, np.stack([a, b, c], 1), np.stack([a, b, d], 1)),
                                     np.where(ac, np.stack([a, c, d], 1), np.stack([b, c, d], 1))]))
    hits = 0
    for s, E in enumerate(sides):
        T = np.concatenate(faces[max(s - 1, 0):s + 2])
        a, u, v = P[T[:, 0]], P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]
        c = np.cross(u, v)
        cc = np.maximum((c * c).sum(1), 1e-30)
        p, d = P[E[:, 0]][:, None], (P[E[:, 1]] - P[E[:, 0]])[:, None]
        den = (d * c).sum(-1)
        t = ((a - p) * c).sum(-1) / np.where(np.abs(den) > 1e-18, den, np.inf)
        x = p + t[..., None] * d - a
        y = (np.cross(x, v) * c).sum(-1) / cc
        z = (np.cross(u, x) * c).sum(-1) / cc
        apart = ~(E[:, None, :, None] == T[None, :, None, :]).any(axis=(2, 3))
        hits += int((apart & (t > 1e-3) & (t < 0.999) & (y > 1e-3) & (z > 1e-3) & (y + z < 0.999)).sum())
    return hits


def _ring_lean(X, rays) -> list[float]:
    """Per outline of X, a factor a ray kept: how far out from the centre the ring's corner goes so the points left out
    lie on both sides of the ring, not all outside it (`config.SECTION_RING_LEAN` of what would hold them all). X in
    the section's real proportions: a corner never goes out by more than the points beside it lie off the ring (by the
    ratio alone a flat card's thin edge, far from the centre, went out 0.31 cm for 0.13 cm cut off its side)."""
    import numpy as np
    k, m = X.shape[1], len(rays)
    out = np.ones((len(X), m))
    for q in range(m):
        a, b = rays[q], rays[(q + 1) % m]
        L = (b - a) % k
        if L < 2:
            continue
        A, B, Q = X[:, a, None], X[:, b, None], X[:, (a + np.arange(1, L)) % k]
        den = A[..., 0] * B[..., 1] - A[..., 1] * B[..., 0]
        # Q = x A + y B; on the line between the corners x + y = 1
        s = ((Q[..., 0] * B[..., 1] - Q[..., 1] * B[..., 0]) + (A[..., 0] * Q[..., 1] - A[..., 1] * Q[..., 0]))
        s = np.where(den > 1e-12, s / np.maximum(den, 1e-12), 1.0).max(axis=1)
        AB = B - A
        off = np.abs(AB[..., 0] * (Q - A)[..., 1] - AB[..., 1] * (Q - A)[..., 0])
        off = (off / np.maximum(np.linalg.norm(AB, axis=-1), 1e-12)).max(axis=1)
        for r, C in ((q, A), ((q + 1) % m, B)):
            most = off / np.maximum(np.linalg.norm(C[:, 0], axis=-1), 1e-12)
            f = 1.0 + config.SECTION_RING_LEAN * np.clip(s - 1.0, 0.0, 1.5 * most)
            out[:, r] = np.maximum(out[:, r], f)
    # every ring's longest line (corner to corner) keeps the same share of its section's, that of the ring where it is
    # least. Uneven, it read as a waist: hair_base_20's root ring came out 0.44 % too long, the ring where the lock is
    # narrowest none (0.0276 -> 0.0301). The two corners of a line too long each give up half of what is over
    def lines(P):
        pp = (P ** 2).sum(axis=-1)
        return np.sqrt(np.maximum(pp[:, :, None] + pp[:, None] - 2.0 * np.einsum("nie,nje->nij", P, P), 0.0))

    C = X[:, rays]
    reach = np.maximum(np.linalg.norm(C, axis=-1), 1e-12)
    section = np.maximum(lines(X).max(axis=(1, 2)), 1e-12)
    most = section * float((lines(C * out[..., None]).max(axis=(1, 2)) / section).min())
    for _ in range(8):
        over = lines(C * out[..., None]).max(axis=2) - most[:, None]             # n, m: each corner's longest line
        if over.max() <= 1e-6 * section.max():
            break
        out = np.maximum(1.0, out - 0.5 * np.maximum(over, 0.0) / reach)
    return [float(v) for v in out.ravel()]


def section_ring(tables, envelope: bool = False, tol: float = SECTION_RING_TOL, sizes=None) -> tuple[list[int], list[float]]:
    """(rays, lean) of a reshaped lock's made-mesh ring, the same rays on every ring of the lock. The rays: the union
    over its keys' outlines of the rays a closed-polyline simplification within `tol` keeps (and, when the shape is partly
    applied, of the outer envelope's: the larger of today's box and the shape on each ray); lean [], the ring lies on the
    shape. Over `config.SECTION_RING_MAX` of them: the best that many for all the keys together (`_best_rays`), measured
    in the section's real proportions with `sizes` (half width, half depth a key; a measured lock's card), so a flat
    card keeps its two thin edges; lean a factor per key and ray (`_ring_lean`)."""
    import hashlib
    import numpy as np
    k = config.SECTION_RAYS
    tables = [np.asarray(R, dtype=float) for R in tables]
    # v0.4 W1: a measured lock has a key a station (25 on Helen, 1,525 tables a groom, past _RAYS' 512): its whole set
    # is kept by one digest, so a cook looks it up once per lock
    whole = hashlib.blake2b(b"".join(R.tobytes() for R in tables) + bytes([int(envelope)]) + repr(tol).encode()
                            + (b"" if sizes is None else np.asarray(sizes, dtype=float).tobytes()), digest_size=16).digest()
    if whole in _RAYS_ALL:
        rays, lean = _RAYS_ALL[whole]
        return list(rays), list(lean)
    th = 2 * math.pi * np.arange(k) / k
    cs = np.stack([np.cos(th), np.sin(th)], 1)
    out: set[int] = set()
    box = fx.box_table(k)
    for R in tables:
        key = R.tobytes() + bytes([int(envelope)]) + repr(tol).encode()
        hit = _RAYS.get(key)
        if hit is None:
            hit = set()
            for r in ([R, np.maximum(R, box)] if envelope else [R]):
                hit |= {int(j) for j in _dp_closed(r[:, None] * cs, tol)}
            if len(_RAYS) > 512:
                _RAYS.clear()
            _RAYS[key] = sorted(hit)
            hit = _RAYS[key]
        out |= set(hit)
        if len(out) > config.SECTION_RING_MAX:
            break
    rays, lean = sorted(out), []
    if len(rays) > config.SECTION_RING_MAX:
        T = np.stack(tables)
        if envelope:                        # what the ring is while the shape is partly applied
            T = np.maximum(T, box)
        X = T[:, :, None] * cs
        size = np.ones((len(T), 2)) if sizes is None else np.asarray(sizes, dtype=float)
        X = X * size[:, None, :]
        rays = _best_rays(X, config.SECTION_RING_MAX)
        lean = _ring_lean(X, rays)
    if len(_RAYS_ALL) > 512:
        _RAYS_ALL.clear()
    _RAYS_ALL[whole] = (rays, lean)
    return list(rays), list(lean)


def section_rays(tables, envelope: bool = False, tol: float = SECTION_RING_TOL) -> list[int]:
    """The ray indices (of SECTION_RAYS) of `section_ring`."""
    return section_ring(tables, envelope, tol)[0]


def key_sizes(keys, measured, flip: bool = False):
    """(half width, half depth) of a measured lock's section at each key, as it was measured; a key with an aspect of
    its own takes its depth from the width. The handles' factors are left out: only the proportions matter."""
    import numpy as np
    u = np.asarray(measured.values("u"), dtype=float)
    at = np.asarray([k[0] for k in keys], dtype=float)
    if flip:
        at = 1.0 - at
    w, d = (0.5 * np.interp(at, u, np.asarray(measured.values(n), dtype=float)) for n in ("width", "depth"))
    asp = np.asarray([k[2] for k in keys], dtype=float)
    return np.stack([w, np.where(asp > 0, asp * w, d)], 1)


def _f32(v) -> float:
    """The number as the network's float32 attribute holds it."""
    import struct
    return struct.unpack("f", struct.pack("f", float(v)))[0]


def per_clump(stack: list[fx.LockEffect], effect_id: int) -> bool | None:
    """t251: whether the effect `effect_id` of a lock's stack (bottom first) draws per clump there: it asks for it and a
    Clump runs before it; None when it is not in the stack."""
    clumped = False
    for e in stack:
        if e.id == effect_id:
            return e.kind in PER_CLUMP_SLOT and e.params.get("per") == "clump" and clumped
        clumped = clumped or e.kind == "clump"
    return None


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


ARRAY_ATTRIBS = ("fx_kind", "fx_p", "fx_s", "fx_r", "fx_sec_u", "fx_sec_a", "fx_sec_R", "fx_sec", "fx_sec_rays",
                 "fx_sec_lean")

__all__ = ["KIND_CODES", "STRIDE", "STR_STRIDE", "P0", "ROOT_FADE_CM", "kink_gain", "acts", "per_clump", "PER_CLUMP_SLOT", "pack_effect", "pack_lock", "section_full",
           "section_keys", "section_rays", "section_ring", "key_sizes", "stack_key", "reaching_stack", "ARRAY_ATTRIBS"]
