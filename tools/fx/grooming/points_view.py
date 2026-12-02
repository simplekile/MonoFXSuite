"""
What the Edit points viewer state (B3', `apps/houdini/grooming_points_state.py`) computes on screen, in numpy and
without hou: the projection of the node's points into viewport pixels from the viewport's own matrices (one matrix
product a mouse move for every spine point and handle, not one `mapToScreen` a point; t91 S3: 0.68 ms at most for 61
locks, and equal to `mapToScreen` to 0.0 px), the hit tests (handle discs, spines, tilt rings), the size of a pixel
in the world (rings and discs drawn at a screen size), the pivot of Houdini's xform handle, the tilt dial and the view
rule (focus / strands / X-ray while a step is on).

Conventions: points are rows; a 4x4 matrix multiplies row vectors (`[x, y, z, 1] @ M`), as Houdini's `hou.Matrix4`.
The viewport matrix `M` = model -> camera -> NDC -> viewport pixels (`view_matrix`); a projected point is
(px x, px y) with y up (Houdini's viewport coordinates, the same as `ui_event.device().mouseX()/mouseY()`), and its
`w` > 0 when it lies in front of the camera.
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np

STRONG = "Strong"      # config.XRAY_LEVELS key the other locks go to while editing (the user, 2026-11-30)


def view_matrix(model_to_camera, ndc_to_camera, viewport_to_ndc) -> np.ndarray:
    """Model space (the scene's world; the state multiplies node points by the node's world transform first) ->
    viewport pixels, from `cameraToModelTransform().inverted()`, `ndcToCameraTransform()` and
    `viewportToNDCTransform()` as 4x4 nested tuples (the last two are inverted here)."""
    C = np.asarray(model_to_camera, dtype=float)
    N = np.linalg.inv(np.asarray(ndc_to_camera, dtype=float))
    V = np.linalg.inv(np.asarray(viewport_to_ndc, dtype=float))
    return C @ N @ V


def project(points, M) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(n, 3) points -> (screen (n, 2) px, w (n,), NDC depth (n,)). A point with w <= 0 is behind the eye: its
    screen place is meaningless (callers mask it with `w > 0`)."""
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    h = np.concatenate([P, np.ones((len(P), 1))], 1) @ np.asarray(M, dtype=float)
    w = h[:, 3]
    safe = np.where(np.abs(w) < 1e-12, 1e-12, w)
    return h[:, :2] / safe[:, None], w, h[:, 2] / safe


def unproject(screen, depth, M) -> np.ndarray:
    """Screen px (n, 2) at NDC depths (n,) -> model points (n, 3): the inverse of `project`."""
    S = np.asarray(screen, dtype=float).reshape(-1, 2)
    z = np.broadcast_to(np.asarray(depth, dtype=float), (len(S),))
    h = np.concatenate([S, z[:, None], np.ones((len(S), 1))], 1) @ np.linalg.inv(np.asarray(M, dtype=float))
    return h[:, :3] / h[:, 3:4]


def pixel_size(points, M) -> np.ndarray:
    """The world length of one screen pixel at each point (n,): how big a thing drawn there must be to be that many
    px on screen, at any zoom. Points behind the eye get the size at their mirror (never 0)."""
    s, _w, z = project(points, M)
    a = unproject(s, z, M)
    b = unproject(s + np.array([1.0, 0.0]), z, M)
    return np.maximum(np.linalg.norm(b - a, axis=1), 1e-12)


def in_front(w, screen=None, size=None) -> np.ndarray:
    """Points in front of the eye (and inside the viewport `size` (w, h) when given)."""
    ok = np.asarray(w) > 0
    if screen is not None and size is not None:
        S = np.asarray(screen)
        ok &= (S[:, 0] >= 0) & (S[:, 0] <= size[0]) & (S[:, 1] >= 0) & (S[:, 1] <= size[1])
    return ok


# ---------------------------------------------------------------------------
# hit tests
# ---------------------------------------------------------------------------

def nearest_disc(screen, ok, mouse, radius: float):
    """The index of the disc whose centre is nearest the mouse and within `radius` px (its picture is its hit area:
    `points_keys.handle_pick_px`), None when none is. Where discs overlap the nearest centre wins."""
    S = np.asarray(screen, dtype=float).reshape(-1, 2)
    if not len(S):
        return None
    d = np.hypot(S[:, 0] - mouse[0], S[:, 1] - mouse[1])
    d[~np.asarray(ok, dtype=bool)] = np.inf
    i = int(np.argmin(d))
    return i if d[i] <= radius else None


def segment_distance(a, b, m) -> np.ndarray:
    """Distance (px) from point m to each segment a[i]-b[i] (n, 2)."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    ab = b - a
    t = np.clip(((np.asarray(m, dtype=float) - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0.0, 1.0)
    q = a + ab * t[:, None]
    return np.hypot(q[:, 0] - m[0], q[:, 1] - m[1])


def nearest_spine(spines: dict, M, mouse, limit: float, size=None):
    """The lock whose spine passes nearest the mouse on screen, within `limit` px: (lock id, px) or (None, inf).
    `spines` {id: (n, 3) points, model space}. A segment with an end behind the eye (or outside the viewport when
    `size` is given) is left out: a point behind maps mirrored, one far outside lands anywhere."""
    ids = [i for i in sorted(spines) if len(spines[i]) >= 2]
    if not ids:
        return None, math.inf
    P = np.concatenate([np.asarray(spines[i], dtype=float) for i in ids])
    owner = np.concatenate([np.full(len(spines[i]), i) for i in ids])
    s, w, _z = project(P, M)
    ok = in_front(w, s, size)
    keep = (owner[:-1] == owner[1:]) & ok[:-1] & ok[1:]
    if not keep.any():
        return None, math.inf
    d = segment_distance(s[:-1], s[1:], mouse)
    d[~keep] = np.inf
    j = int(np.argmin(d))
    if d[j] > limit:
        return None, math.inf
    return int(owner[j]), float(d[j])


def screen_spines(spines: dict, M, size=None) -> dict:
    """{id: [screen point or None]} for `points_keys.box_locks` (None for a point behind the eye, which breaks the
    line)."""
    out = {}
    for i, P in spines.items():
        s, w, _z = project(P, M)
        ok = in_front(w, s, size) if size is not None else in_front(w)
        out[i] = [(float(p[0]), float(p[1])) if g else None for p, g in zip(s, ok)]
    return out


def screen_handles(worlds: dict, M) -> dict:
    """{(lock, k): screen point or None} of the handles {lock: (K, 3)} for `points_keys.box_handles`."""
    out = {}
    for lid, W in worlds.items():
        s, w, _z = project(W, M)
        for k in range(len(W)):
            out[(int(lid), k)] = (float(s[k, 0]), float(s[k, 1])) if w[k] > 0 else None
    return out


# ---------------------------------------------------------------------------
# the tilt ring
# ---------------------------------------------------------------------------

def unit(v, fallback=(1.0, 0.0, 0.0)) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else np.asarray(fallback, dtype=float)


def frame_at(tangent, axis) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(t, a, b): the tangent, the width axis made normal to it, and b = t x a (the thickness side): positive tilt
    turns a towards b about t (B2', right-handed)."""
    t = unit(tangent)
    a = np.asarray(axis, dtype=float) - t * float(np.dot(axis, t))
    if np.linalg.norm(a) < 1e-9:
        a = np.cross(t, [0.0, 1.0, 0.0]) if abs(t[1]) < 0.9 else np.cross(t, [1.0, 0.0, 0.0])
    a = unit(a)
    return t, a, np.cross(t, a)


def ring_points(center, tangent, axis, radius: float, tilt: float = 0.0, n: int = 40) -> np.ndarray:
    """A circle of `radius` about `center` in the plane normal to `tangent`, its first point on the width axis
    turned by `tilt` radians (the ring's tick): (n, 3)."""
    t, a, b = frame_at(tangent, axis)
    ang = tilt + np.linspace(0.0, 2.0 * np.pi, n, endpoint=False)
    return np.asarray(center, dtype=float) + radius * (np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b)


def tick_points(center, tangent, axis, radius: float, tilt: float = 0.0, inner: float = 0.55) -> np.ndarray:
    """The ring's tick: from `inner` x radius to radius along the (tilted) width axis: (2, 3)."""
    t, a, b = frame_at(tangent, axis)
    d = math.cos(tilt) * a + math.sin(tilt) * b
    c = np.asarray(center, dtype=float)
    return np.array([c + inner * radius * d, c + radius * d])


def ring_distance(ring_screen, ok, mouse) -> float:
    """Distance (px) from the mouse to a closed ring on screen (points in front only); inf when it is not drawn."""
    S = np.asarray(ring_screen, dtype=float)
    ok = np.asarray(ok, dtype=bool)
    if len(S) < 2 or not ok.all():
        return math.inf
    d = segment_distance(S, np.roll(S, -1, axis=0), mouse)
    return float(d.min())


def dial_degrees(center, a, b) -> float:
    """The signed angle (degrees, counter-clockwise on screen with y up) from a to b about the centre: a dial."""
    ax, ay = a[0] - center[0], a[1] - center[1]
    bx, by = b[0] - center[0], b[1] - center[1]
    if math.hypot(ax, ay) < 1e-9 or math.hypot(bx, by) < 1e-9:
        return 0.0
    return math.degrees(math.atan2(ax * by - ay * bx, ax * bx + ay * by))


def tilt_sign(tangent, view_dir) -> float:
    """+1 when a counter-clockwise turn on screen is a positive tilt about `tangent` (the tangent points towards
    the eye), -1 when it points away. `view_dir` is the camera's look direction (from the eye into the scene)."""
    return 1.0 if float(np.dot(unit(tangent), unit(view_dir))) <= 0.0 else -1.0


def unwrap_degrees(previous: float, raw: float) -> float:
    """A dial's total angle carried past +-180 (the mouse going round more than half a turn)."""
    d = (raw - previous + 180.0) % 360.0 - 180.0
    return previous + d


# ---------------------------------------------------------------------------
# Houdini's xform handle on the picks
# ---------------------------------------------------------------------------

def handle_pivot(points: dict, pairs: Iterable) -> np.ndarray | None:
    """Where Houdini's xform handle sits for the picked handles `pairs` [(lock, k)] of `points` {lock: (K, 3)}:
    the centre of the picks, or, when a root (k 0) is among them, the root (the mean of the picked roots), so N then
    rotate turns the lock about its root (t90, mockup A). None when nothing is picked."""
    pairs = [(int(lk), int(k)) for lk, k in pairs if int(lk) in points and 0 <= int(k) < len(points[int(lk)])]
    if not pairs:
        return None
    roots = [np.asarray(points[lk][0], dtype=float) for lk, k in pairs if k == 0]
    if roots:
        return np.mean(roots, axis=0)
    return np.mean([np.asarray(points[lk][k], dtype=float) for lk, k in pairs], axis=0)


def moved_handles(base: dict, pairs: Iterable, M) -> dict:
    """{lock: (K, 3)}: `base` with the picked handles `pairs` multiplied by M (row vectors, node space in and out).
    Only locks with a picked handle are returned."""
    M = np.asarray(M, dtype=float)
    out: dict = {}
    for lk, k in pairs:
        lk, k = int(lk), int(k)
        if lk not in base or not 0 <= k < len(base[lk]):
            continue
        W = out.setdefault(lk, np.asarray(base[lk], dtype=float).copy())
        W[k] = (np.append(W[k], 1.0) @ M)[:3]
    return out


def is_identity(M, tol: float = 1e-9) -> bool:
    return bool(np.allclose(np.asarray(M, dtype=float), np.eye(4), atol=tol))


def handle_mode(mod_parms: Iterable[str]) -> str | None:
    """The handle's mode from the parms a drag changed (`onHandleToState`'s mod_parms): tx.. move, rx.. rotate,
    sx.. / uniform_scale scale; None when it says nothing (the HUD keeps the last one)."""
    mods = set(mod_parms or ())
    if mods & {"rx", "ry", "rz"}:
        return "rotate"
    if mods & {"sx", "sy", "sz", "uniform_scale"}:
        return "scale"
    if mods & {"tx", "ty", "tz"}:
        return "move"
    return None


def mode_from_settings(values: dict) -> str | None:
    """The xform handle's mode from its settings (`hou.Handle.settingValue` of "translate" / "rotate" / "scale", 1 on,
    0 off): the one that is on, None when none or several are (or a value is not a number): then the HUD keeps the
    mode it had (t97 should-fix 7)."""
    on = []
    for name, mode in (("translate", "move"), ("rotate", "rotate"), ("scale", "scale")):
        v = (values or {}).get(name)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        if v:
            on.append(mode)
    return on[0] if len(on) == 1 else None


def snap_roots(worlds: dict, pairs: Iterable, on_skin, base: dict | None = None, still: float = 1e-9) -> dict:
    """The handles a drag of Houdini's handle previews, with every picked ROOT the drag MOVED put back on the skin
    (`on_skin(point) -> point`) whatever the mode: the commit puts it there (`set_points`), so a rotate or scale preview
    that did not showed the roots 0.34-0.43 cm off where they landed (t97 should-fix 3). A root the transform left
    where it was (`base`, e.g. a rotate about that root) is kept exactly: the commit keeps an unmoved handle as stored,
    and snapping a root that sits off the skin moved it 0.40 cm (t98 GUI h1). Changes `worlds` in place, returns it."""
    roots = {int(i) for i, k in pairs if int(k) == 0}
    for lid, W in worlds.items():
        if lid in roots and len(W):
            if base is not None and lid in base and len(base[lid]) and                     float(np.linalg.norm(np.asarray(W[0], dtype=float) - np.asarray(base[lid][0], dtype=float))) <= still:
                continue
            W[0] = np.asarray(on_skin(W[0]), dtype=float)
    return worlds


def near_centre(mouse, centre, radius: float) -> bool:
    """A press within `radius` px of Houdini's handle's centre is the handle's (t97 should-fix 4): there a tilt ring of
    a picked root (the pivot is the roots' mean, among their rings) must not take it. False without a centre."""
    if centre is None:
        return False
    return bool(math.hypot(float(mouse[0]) - float(centre[0]), float(mouse[1]) - float(centre[1])) <= radius)


# ---------------------------------------------------------------------------
# clicks and the view rule
# ---------------------------------------------------------------------------

def key_text(key_string: str) -> str:
    """Houdini's keyString ("Shift N", "shift+n", "Enter", "+") as `points_keys.key_action` reads it ("shift+n",
    "enter", "+")."""
    s = (key_string or "").strip().lower()
    if not s:
        return ""
    if " " in s:
        parts = s.split()
    else:
        parts = [p for p in s.split("+") if p]
        if s.endswith("+"):
            parts.append("+")
    return "+".join(parts)


def view_rule(step: str, locks: Iterable[int], shown: Iterable[int], xray_on: bool = True):
    """What the viewport draws while Edit points is on (the one writer, t90 F1-F3): (focus ids or None, strand ids
    or "all", force Strong X-ray). Edit: the edited locks in focus and as strands, the others X-ray Strong and grey
    whatever the panel's X-ray says (the user). Select: the panel's own rule on the picks (`_sync_viewport`):
    nothing picked, every shown lock picked or X-ray off -> the whole groom as it renders."""
    shown = [int(i) for i in shown]
    drawn = [int(i) for i in locks if int(i) in shown]
    if step == "edit":
        if not drawn:
            return None, "all", False
        return sorted(drawn), sorted(drawn), True
    if not drawn or not xray_on or set(drawn) >= set(shown):
        return None, "all", False
    return sorted(drawn), sorted(drawn), False


__all__ = ["mode_from_settings", "snap_roots", "near_centre", "view_matrix", "project", "unproject", "pixel_size", "in_front", "nearest_disc", "segment_distance",
           "nearest_spine", "screen_spines", "screen_handles", "unit", "frame_at", "ring_points", "tick_points",
           "ring_distance", "dial_degrees", "tilt_sign", "unwrap_degrees", "handle_pivot", "moved_handles",
           "is_identity", "handle_mode", "key_text", "view_rule", "STRONG"]
