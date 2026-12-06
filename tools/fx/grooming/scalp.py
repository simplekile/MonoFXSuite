"""
The scalp's grid and the scalp itself changing under a groom (v0.3 W2 phase B part 2c: notes 33, 36, 37,
docs/plans/grooming_v0_3.md). Pure numpy, no hou: `apps/houdini/grooming_masks.py` finds the nearest points (Houdini's
point lookup) and calls these to decide how what is stored per point of the old grid (painted masks, the frozen
region split) is carried to the new one, and what to say about it.

- Carried by UV when both grids share one (`uv_shared`: the points found by UV land where a move / turn / uniform
  scale of the old scalp puts them), else by the closest position.
- `fit` is that move / turn / scale (Umeyama), what "Fit to the new scalp" applies to drawn locks, edits and masks.
- `signature` records the input scalp at Update regions; `change_text` is the panel's one line when it changed.
"""

from __future__ import annotations

import hashlib
from typing import Any, Sequence

import numpy as np

# The fine scalp's subdivision (note 36): the node's `region_subdiv_method` menu, in its order
METHODS: tuple[str, ...] = ("bilinear", "catmullclark")
METHOD_LABELS = {"bilinear": "Flat (Bilinear)", "catmullclark": "Smooth (Catmull-Clark)"}
METHOD_NEW = "catmullclark"          # a node made now (OnCreated); a scene saved before keeps the parm's default
LEVELS: tuple[int, ...] = (0, 1, 2, 3, 4)   # Region subdivisions, each x4 polygons

# Carrying (notes 33, 37)
UV_SHARED_CM = 1.0      # found by UV, the old point lies within this of the fitted new one (or 3 x the grid's own gap)
FAR_CM = 1.0            # a carried value whose source lies further than this is a guess ("far")
FAR_SAY = 0.01          # say the far share from 1 % of the points
SIZE_SAY = 0.02         # a scalp bigger / smaller by 2 % or more is "size changed"
MOVE_SAY_CM = 0.5       # moved by more than this is "moved"
SAMPLE = 4000           # points the UV check fits on (every point when fewer)


def p_digest(P) -> str:
    """A digest of a point array (float32 bytes): the same grid, point for point."""
    a = np.ascontiguousarray(np.asarray(P, dtype=np.float32))
    return hashlib.blake2b(a.tobytes(), digest_size=12).hexdigest()


def signature(P, prims: int) -> dict:
    """What Update regions records of the input scalp: point and prim count, bounding box (scene units), digest."""
    a = np.asarray(P, dtype=np.float64).reshape(-1, 3)
    lo = a.min(axis=0) if len(a) else np.zeros(3)
    hi = a.max(axis=0) if len(a) else np.zeros(3)
    return {"points": int(len(a)), "prims": int(prims), "lo": [float(v) for v in lo], "hi": [float(v) for v in hi],
            "digest": p_digest(a.astype(np.float32))}


def sig_to_list(sig: dict) -> list[float]:
    """The signature's numbers as one float array (a detail attribute): points, prims, lo xyz, hi xyz."""
    return [float(sig["points"]), float(sig["prims"]), *sig["lo"], *sig["hi"]]


def sig_from_list(values: Sequence[float], digest: str = "") -> dict | None:
    v = [float(x) for x in values]
    if len(v) < 8:
        return None
    return {"points": int(v[0]), "prims": int(v[1]), "lo": v[2:5], "hi": v[5:8], "digest": digest}


def _diag(sig: dict) -> float:
    return float(np.linalg.norm(np.asarray(sig["hi"], float) - np.asarray(sig["lo"], float)))


def _centre(sig: dict) -> np.ndarray:
    return (np.asarray(sig["hi"], float) + np.asarray(sig["lo"], float)) / 2


def compare(old: dict | None, new: dict, unit_cm: float) -> dict:
    """How the input scalp differs from the one Update regions saw: {"changed", "topology" (old, new points) or None,
    "size" (ratio of the box diagonals) or None, "moved_cm" or None}. `old` None (a split from before the record):
    nothing is known, nothing is said."""
    out: dict[str, Any] = {"changed": False, "topology": None, "size": None, "moved_cm": None}
    if not old:
        return out
    if old.get("digest") and old["digest"] == new.get("digest"):
        return out
    if old["points"] != new["points"] or old["prims"] != new["prims"]:
        out["topology"] = (old["points"], new["points"])
    d0, d1 = _diag(old), _diag(new)
    ratio = d1 / d0 if d0 > 0 else 1.0
    if abs(ratio - 1.0) >= SIZE_SAY:
        out["size"] = ratio
    moved = float(np.linalg.norm(_centre(new) - _centre(old))) * float(unit_cm)
    if moved > MOVE_SAY_CM:
        out["moved_cm"] = moved
    out["changed"] = True     # the digest differs: points moved, even a little
    return out


def fit(src, dst, scale: bool = True):
    """Umeyama: s, R, t with dst ~ s R src + t (least squares; a reflection is never returned). (s, R, t, rms)."""
    a = np.asarray(src, dtype=np.float64).reshape(-1, 3)
    b = np.asarray(dst, dtype=np.float64).reshape(-1, 3)
    n = len(a)
    if n == 0:
        return 1.0, np.eye(3), np.zeros(3), 0.0
    ma, mb = a.mean(axis=0), b.mean(axis=0)
    A, B = a - ma, b - mb
    if n < 3:
        R = np.eye(3)
        s = 1.0
    else:
        H = B.T @ A / n
        U, S, Vt = np.linalg.svd(H)
        D = np.eye(3)
        if np.linalg.det(U) * np.linalg.det(Vt) < 0:
            D[2, 2] = -1.0
        R = U @ D @ Vt
        var = (A ** 2).sum() / n
        s = float((S * np.diag(D)).sum() / var) if scale and var > 0 else 1.0
    t = mb - s * (R @ ma)
    res = b - (s * (a @ R.T) + t)
    return s, R, t, float(np.sqrt((res ** 2).sum(axis=1).mean()))


def apply(s: float, R, t, P):
    """s R P + t, P (n, 3) or one point."""
    a = np.asarray(P, dtype=np.float64)
    return s * (a @ np.asarray(R, float).T) + np.asarray(t, float)


def _sample(n: int, k: int = SAMPLE) -> np.ndarray:
    if n <= k:
        return np.arange(n)
    return np.linspace(0, n - 1, k).round().astype(np.int64)


def uv_shared(new_P, old_P_by_uv, gap: float, unit_cm: float) -> tuple[bool, float]:
    """Do the two grids share one UV? `old_P_by_uv`: for each new point, the old point found nearest in UV. Shared
    when, after the move / turn / uniform scale that best puts the old scalp on the new one (`fit`), 90 % of them lie
    within UV_SHARED_CM of their new point, or within 3 x `gap` (the grid's own spacing, scene units) when that is
    larger: an old grid coarser than the new one is never nearer than its own gap. Returns (shared, p90 in cm)."""
    a = np.asarray(new_P, dtype=np.float64).reshape(-1, 3)
    b = np.asarray(old_P_by_uv, dtype=np.float64).reshape(-1, 3)
    if not len(a):
        return False, 0.0
    idx = _sample(len(a))
    s, R, t, _rms = fit(b[idx], a[idx])
    res = np.linalg.norm(a[idx] - apply(s, R, t, b[idx]), axis=1) * float(unit_cm)
    p90 = float(np.percentile(res, 90))
    limit = max(UV_SHARED_CM, 3.0 * float(gap) * float(unit_cm))
    return p90 <= limit, p90


def carried_places(old_P, matched_P, cell: float):
    """Where the points of the old grid lie on the new one when the grids share a uv: `matched_P` is, per old point, the
    new grid's place found by uv (a prim centre: up to half a cell off when the grids differ in level). When those
    matches fit a move / turn / uniform scale of the old points within `cell` (median, scene units: the new grid's own
    cell; matches over 2 cells off, at uv seams, left out of the fit), the old points moved by that fit (exact for a scaled or moved scalp and for another level of the same
    scalp); else (the scalp reshaped by more than a cell) the matches. Returns (places, "fit" | "match")."""
    a = np.asarray(old_P, dtype=np.float64).reshape(-1, 3)
    b = np.asarray(matched_P, dtype=np.float64).reshape(-1, 3)
    if not len(a):
        return b, "match"
    s, R, t, _rms = fit(a, b)
    res = np.linalg.norm(b - apply(s, R, t, a), axis=1)
    for _ in range(3):                       # uv seams and sliver prims match far off: fit again without them
        keep = res <= max(2.0 * float(cell), float(np.median(res)))
        if keep.all() or keep.sum() < 3:
            break
        s, R, t, _rms = fit(a[keep], b[keep])
        res = np.linalg.norm(b - apply(s, R, t, a), axis=1)
    if float(np.median(res)) <= float(cell):
        return apply(s, R, t, a), "fit"
    return b, "match"


def far_share(dist, limit: float) -> float:
    """Share of carried values whose source lies further than `limit` (same units as `dist`)."""
    d = np.asarray(dist, dtype=np.float64)
    return float((d > limit).mean()) if len(d) else 0.0


def carried_text(by: str, far: float, what: str = "Mask layers") -> str:
    """The line for what was carried to another grid: by UV or by the closest position, and the share that is a
    guess."""
    how = "by UV" if by == "uv" else "by the closest position"
    text = f"{what} were painted on another scalp grid: carried {how}"
    if far >= FAR_SAY:
        text += f", {far:.0%} of the skin far from where they were painted (check there)"
    return text + ", check them"


def change_text(diff: dict, by: str | None = None, far: float = 0.0) -> str:
    """The panel's one line when the input scalp changed since Update regions (note 37), "" when it did not."""
    if not diff.get("changed"):
        return ""
    parts = []
    if diff.get("topology"):
        a, b = diff["topology"]
        parts.append(f"topology changed ({a:,} -> {b:,} points)")
    if diff.get("size"):
        parts.append(f"size x{diff['size']:.2f}")
    if diff.get("moved_cm"):
        parts.append(f"moved {diff['moved_cm']:.1f} cm")
    head = "Scalp changed since Update regions" + (": " + ", ".join(parts) if parts else " (points moved)")
    tail = []
    if by:
        tail.append("regions and masks carried " + ("by UV" if by == "uv" else "by the closest position"))
        if far >= FAR_SAY:
            tail.append(f"{far:.0%} of the skin far from the old scalp")
    if diff.get("size") or diff.get("moved_cm"):
        tail.append("Fit to the new scalp moves drawn locks, edits and masks with it")
        tail.append("Update regions once the hair mesh matches the new scalp")
    else:
        tail.append("then Update regions")
    return head + ". " + "; ".join(tail)


def level_text(level: int, method: str, points: int | None = None) -> str:
    """'Scalp grid: level 2, Smooth (Catmull-Clark), 24,501 points'."""
    text = f"Scalp grid: level {int(level)}, {METHOD_LABELS.get(method, method)}"
    return text + (f", {int(points):,} points" if points else "")


def method_of(value) -> str:
    """The menu's value (index or token) as a method name; anything else is bilinear (today's)."""
    if isinstance(value, str) and value in METHODS:
        return value
    try:
        i = int(value)
    except (TypeError, ValueError):
        return METHODS[0]
    return METHODS[i] if 0 <= i < len(METHODS) else METHODS[0]


__all__ = ["METHODS", "METHOD_LABELS", "METHOD_NEW", "LEVELS", "UV_SHARED_CM", "FAR_CM", "p_digest", "signature",
           "sig_to_list", "sig_from_list", "compare", "fit", "apply", "uv_shared", "carried_places", "far_share",
           "carried_text", "change_text", "level_text", "method_of"]
