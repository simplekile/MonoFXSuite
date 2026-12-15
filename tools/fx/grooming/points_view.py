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


def nearest_spine_point(spines: dict, M, mouse, limit: float, size=None):
    """Note 28: as `nearest_spine`, with the point of that spine nearest the mouse on screen, back in model space
    (the segment's ends mixed by the screen place, enough for a click): (lock id, point, px) or (None, None, inf)."""
    ids = [i for i in sorted(spines) if len(spines[i]) >= 2]
    if not ids:
        return None, None, math.inf
    P = np.concatenate([np.asarray(spines[i], dtype=float) for i in ids])
    owner = np.concatenate([np.full(len(spines[i]), i) for i in ids])
    s, w, _z = project(P, M)
    ok = in_front(w, s, size)
    keep = (owner[:-1] == owner[1:]) & ok[:-1] & ok[1:]
    if not keep.any():
        return None, None, math.inf
    d = segment_distance(s[:-1], s[1:], mouse)
    d[~keep] = np.inf
    j = int(np.argmin(d))
    if d[j] > limit:
        return None, None, math.inf
    a, b = s[j], s[j + 1]
    ab = b - a
    t = float(np.clip(np.dot(np.asarray(mouse, dtype=float) - a, ab) / max(float(np.dot(ab, ab)), 1e-12), 0.0, 1.0))
    return int(owner[j]), P[j] * (1 - t) + P[j + 1] * t, float(d[j])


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


def grip_places(handle, centre, axes, half, least: float, M=None, size=None, margin: float = 0.0) -> dict:
    """The width / depth grips of a handle, at the ends of its section guide's own axes (t226; before, at a fixed size on
    the tilt ring, which read as the lock's size): {("width", +1 / -1): point, ("thick", +1 / -1): point}. `centre`,
    `axes` (width, depth) and `half` (their half lengths) from `section_guide`. A grip stands at least `least` (world)
    from the handle and from the centre, pushed out along its axis: a small section's, a closed tip's keep clear of the
    disc and the ring. With `M` and the viewport's `size`, a grip past the viewport's edge slides in along its axis to
    `margin` px from it (while the centre is in view), never nearer than `least`."""
    c = np.asarray(centre, dtype=float)
    o = c - np.asarray(handle, dtype=float)
    out = {}
    for which, axis, r in zip(("width", "thick"), axes, half):
        for sign in (1, -1):
            d = sign * np.asarray(axis, dtype=float)
            along = float(np.dot(o, d))
            q2 = least * least - (float(np.dot(o, o)) - along * along)
            q = math.sqrt(q2) if q2 > 0 else 0.0        # within -along -+ q the axis runs too near the handle

            def clear(x: float) -> float:
                x = max(x, least)
                return q - along if -along - q < x < q - along else x
            x = clear(float(r))
            if M is not None and size is not None:
                x = min(x, clear(_edge_reach(c, d, M, size, margin)))
            out[(which, sign)] = c + d * x
    return out


def _edge_reach(c, d, M, size, margin: float) -> float:
    """How far from `c` along `d` (world) the viewport's edge less `margin` px is; inf when `c` is itself out of it."""
    M = np.asarray(M, dtype=float)
    h0, h1 = np.append(c, 1.0) @ M, np.append(d, 0.0) @ M
    reach = math.inf
    for i in (0, 1):
        for a, b in ((1.0, -margin), (-1.0, float(size[i]) - margin)):      # a x px + b x w >= 0, linear along d
            g0, g1 = a * h0[i] + b * h0[3], a * h1[i] + b * h1[3]
            if h0[3] <= 0 or g0 < 0:
                return math.inf
            if g1 < 0:
                reach = min(reach, -g0 / g1)
    return float(reach)


def section_rings(points, tris, stations: int):
    """A lock's made mesh (`points`, its triangles `tris`, node space) as its rings, one a spine point from the root:
    (stations, n, 3); None when the points are not whole rings. The network adds them ring by ring (VEX_DRAWN_CARDS).
    The section guide reads a handle's ring, not the mesh cut by a plane (t164's way): at the two ends the plane lies on
    the cap, or crosses an open tip's leaning one, and gave half the section (t226: 1.46 cm for 2.81)."""
    used = np.unique(np.asarray(tris, dtype=int))
    n = int(stations)
    if n < 1 or not len(used) or len(used) % n:
        return None
    return np.asarray(points, dtype=float)[used].reshape(n, -1, 3)


def section_shape(ring, center, tangent, axis, tilt: float = 0.0) -> dict | None:
    """t164: what the section guide draws from a section's points (a ring of `section_rings`), in the handle's frame:
    {"angle": the section's width direction from the (tilted) width axis, radians, within 45 deg, "width", "depth": its
    extents along that direction and across it, "offset": (along the width axis, along the thickness side) of the box
    centre from `center`}. The direction is the section's own principal axis nearest the tilted axis when it is clearly
    flat (spread ratio over 1.15), else the tilted axis (a round one has no direction of its own). None under 2 points
    (a ribbon's ring has 2)."""
    X = np.asarray(ring, dtype=float).reshape(-1, 3)
    if len(X) < 2:
        return None
    t, a, b = frame_at(tangent, axis)
    d0 = math.cos(tilt) * a + math.sin(tilt) * b
    e0 = np.cross(t, d0)
    Q = X - np.asarray(center, dtype=float)
    u, v = Q @ d0, Q @ e0
    m = np.column_stack([u - u.mean(), v - v.mean()])
    ev, vec = np.linalg.eigh(m.T @ m)
    ang = 0.0
    if ev[1] > 0 and ev[1] > 1.15 ** 2 * ev[0]:
        ang = math.atan2(vec[1, 1], vec[0, 1])
        ang -= math.pi / 2 * round(ang / (math.pi / 2))     # a tip deeper than wide: its long axis is the depth
    ca, sa = math.cos(ang), math.sin(ang)
    pu, pv_ = u * ca + v * sa, -u * sa + v * ca
    cu, cv = 0.5 * (pu.min() + pu.max()), 0.5 * (pv_.min() + pv_.max())
    return {"angle": ang, "width": float(np.ptp(pu)), "depth": float(np.ptp(pv_)),
            "offset": (cu * ca - cv * sa, cu * sa + cv * ca)}


def tip_size(now: float, share: float, new: float, body: float) -> float:
    """An open tip's width (or depth) at the share `new`, from its size `now` at `share`: what a share adds is that part of
    the lock before the tip (`body`, read off the mesh; a tip already open says it itself)."""
    ref = now / share if share >= 0.1 else body
    return max(now + (new - share) * ref, 0.0)


def section_guide(center, tangent, axis, shape: dict, tilt: float = 0.0, n: int = 48, dashes: int = 7) -> dict:
    """t164: the section guide's lines (node space) for one handle: {"ellipse": (n, 3) closed, "width": (2, 3) the
    width axis end to end, "depth": [(2, 3) ...] the depth axis as `dashes` dashes}, and for its grips (`grip_places`)
    "centre", "axes" (width, depth directions) and "half" (their half lengths). `shape` from `section_shape` (a drag's
    size already in it); `tilt` the handle's tilt now (a tilt drag's preview included)."""
    t, a, b = frame_at(tangent, axis)
    d0 = math.cos(tilt) * a + math.sin(tilt) * b
    e0 = np.cross(t, d0)
    ang = shape["angle"]
    d = math.cos(ang) * d0 + math.sin(ang) * e0
    e = np.cross(t, d)
    ou, ov = shape["offset"]
    c = np.asarray(center, dtype=float) + ou * d0 + ov * e0
    rw, rd = 0.5 * shape["width"], 0.5 * shape["depth"]
    th = np.linspace(0.0, 2.0 * math.pi, n, endpoint=False)
    ellipse = c + rw * np.cos(th)[:, None] * d + rd * np.sin(th)[:, None] * e
    k = max(int(dashes), 1)
    cuts = np.linspace(-rd, rd, 2 * k)
    dash = [np.array([c + cuts[2 * i] * e, c + cuts[2 * i + 1] * e]) for i in range(k)]
    return {"ellipse": ellipse, "width": np.array([c - rw * d, c + rw * d]), "depth": dash,
            "centre": c, "axes": (d, e), "half": (rw, rd)}


def section_factor(center_px, press_px, now_px, ctrl: bool = False, lo: float = 0.05, hi: float = 20.0) -> float:
    """B7': a grip drag's multiplier: how far the mouse is from the section's centre on screen over how far the press was
    (outwards widens, inwards thins), within lo..hi; Ctrl: steps of 0.1."""
    d0 = math.hypot(press_px[0] - center_px[0], press_px[1] - center_px[1])
    d1 = math.hypot(now_px[0] - center_px[0], now_px[1] - center_px[1])
    f = d1 / max(d0, 1.0)
    if ctrl:
        f = round(f * 10.0) / 10.0
    return min(max(f, lo), hi)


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


SECTION_SIGN_UP = 0.15     # how much the top of the screen counts against the near side (section_tilt_sign)


def section_tilt_sign(tangent, view_dir, up_dir, right_dir) -> float:
    """The sign a Section-mode drag's degrees take as a tilt about `tangent` (v0.3 user look, note 8: a drag right
    turned the section left when the camera looked at the lock from its tip): the part of the section the viewer
    watches moves the way the mouse does. That part is the side facing the eye, or the top of the screen where the
    lock points along the view (end-on: the top moves right, a clockwise turn, as the ring dial's `tilt_sign`). A
    positive tilt moves a point o of the section along tangent x o; +1 when that goes right on screen. A lock lying
    across the screen left to right turns its near side up or down under a sideways drag, with no right or left:
    +1. Directions in one space; `view_dir` from the eye into the scene.
    The watched point is the side facing the eye plus SECTION_SIGN_UP x up: the near side wherever the lock is seen
    from its side, the top where it is seen end-on. One view gives no answer (the two cancel: about 8.5 deg off end-on,
    from below, where the near side is the bottom of the screen and the top would turn the other way): +1 there."""
    t = unit(tangent)
    o = -unit(view_dir) + SECTION_SIGN_UP * unit(up_dir)
    o = o - t * float(np.dot(o, t))
    if float(np.linalg.norm(o)) < 1e-9:
        return 1.0
    m = float(np.dot(np.cross(t, unit(o)), unit(right_dir)))
    if abs(m) < 1e-3:
        return 1.0
    return 1.0 if m > 0 else -1.0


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
    """The handle's mode from the parms a drag changed (`onHandleToState`'s mod_parms): sx.. / uniform_scale scale,
    else tx.. move, else rx.. rotate; None when it says nothing (the HUD keeps the last one). In a rotated frame
    (Local, Scalp normal, View) Houdini lists rx / ry / rz beside the t* or s* of a move or scale drag (t106 should
    fix 2: Local T ['ry', 'rz', 'tx', 'ty', 'tz']), so rotate is only what changes the rotation alone."""
    mods = set(mod_parms or ())
    if mods & {"sx", "sy", "sz", "uniform_scale"}:
        return "scale"
    if mods & {"tx", "ty", "tz"}:
        return "move"
    if mods & {"rx", "ry", "rz"}:
        return "rotate"
    return None


def drag_mode(settings_mode: str | None, mod_parms: Iterable[str] | None) -> str | None:
    """A drag's mode: the one Houdini's handle is in (`mode_from_settings`) when it says one, else read from the parms
    the drag changed (`handle_mode`; a Scalp normal / View T drag gave none and the HUD kept the last mode)."""
    return settings_mode or handle_mode(mod_parms)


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
    or "all", force Strong X-ray). Edit: with the panel's X-ray on, the edited locks in focus and as strands, the
    others X-ray Strong and grey; with it off the whole groom as it renders, like Select (the artist's off wins,
    t176: Strong was forced whatever the panel said). Select: the panel's own rule on the picks (`_sync_viewport`):
    nothing picked, every shown lock picked or X-ray off -> the whole groom as it renders."""
    shown = [int(i) for i in shown]
    drawn = [int(i) for i in locks if int(i) in shown]
    if step == "edit":
        if not drawn or not xray_on:
            return None, "all", False
        return sorted(drawn), sorted(drawn), True
    if not drawn or not xray_on or set(drawn) >= set(shown):
        return None, "all", False
    return sorted(drawn), sorted(drawn), False


# ---------------------------------------------------------------------------
# B7' (the user, 2026-12-03): a lock is hit where it is DRAWN (its mesh on screen, not its guide within 30 px), and
# only a lock in front by default (as Houdini's Select Visible Only; a toggle picks through)
# ---------------------------------------------------------------------------

PICK_TOL_PX = 4.0       # a click this close (x the UI scale) to a lock's drawn shape still hits it (strands stand past
                        # the mesh's edge; a lock seen edge on is a line)
BOX_STEP_PX = 6.0       # front-only box: the box is sampled every this many px (x the UI scale), at most BOX_SAMPLES
BOX_SAMPLES = 1600


def ribbon(P, axis, width, thick=None):
    """A lock with no mesh (a drawn lock) as triangles: a ribbon of `width` (per point) across the spine `P` (n, 3)
    along its width `axis` (n, 3), and with `thick` a second one through it along the thickness side, so it is hit
    seen from the side too. Returns (points (m, 3), triangles (k, 3) indices)."""
    P = np.asarray(P, dtype=float)
    A = np.asarray(axis, dtype=float)
    n = len(P)
    if n < 2:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
    T = np.gradient(P, axis=0)
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    A = A - T * np.sum(A * T, axis=1, keepdims=True)
    A /= np.maximum(np.linalg.norm(A, axis=1, keepdims=True), 1e-12)
    w = np.broadcast_to(np.asarray(width, dtype=float), (n,))[:, None] * 0.5
    sheets = [A * w]
    if thick is not None:
        B = np.cross(T, A)
        sheets.append(B * np.broadcast_to(np.asarray(thick, dtype=float), (n,))[:, None] * 0.5)
    pts, tris = [], []
    base = 0
    for off in sheets:
        pts += [P - off, P + off]
        i = np.arange(n - 1)
        a, b, c, d = base + i, base + i + 1, base + n + i, base + n + i + 1
        tris += [np.stack([a, c, b], 1), np.stack([b, c, d], 1)]
        base += 2 * n
    return np.concatenate(pts), np.concatenate(tris).astype(int)


def triangulate(counts, flat_points):
    """Polygons as a fan of triangles: `counts` (vertices a polygon) and `flat_points` (their points, polygon after
    polygon). Returns (k, 3) point indices and (k,) the polygon of each triangle."""
    counts = np.asarray(counts, dtype=int)
    flat = np.asarray(flat_points, dtype=int)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    n_tri = np.maximum(counts - 2, 0)
    poly = np.repeat(np.arange(len(counts)), n_tri)
    j = np.arange(int(n_tri.sum())) - np.repeat(np.cumsum(n_tri) - n_tri, n_tri)
    s = starts[poly]
    tri = np.stack([flat[s], flat[s + j + 1], flat[s + j + 2]], 1)
    return tri, poly


class ScreenMesh:
    """The shown locks' drawn shapes as triangles (node space), tagged by lock, hit-tested on screen: `pick` the lock
    under the mouse (front-most by default; with `through` the one whose shape is nearest the mouse, hidden or not),
    `box` the locks in a screen box (front-only: those seen at a sample of the box). The projection is kept until
    the view (the matrix) changes."""

    def __init__(self, points, tris, tri_lock):
        self.P = np.asarray(points, dtype=float).reshape(-1, 3)
        self.T = np.asarray(tris, dtype=int).reshape(-1, 3)
        self.L = np.asarray(tri_lock, dtype=int).reshape(-1)
        self._key = None

    def __len__(self) -> int:
        return len(self.T)

    def locks(self) -> list[int]:
        return sorted({int(i) for i in self.L})

    def _project(self, M) -> None:
        key = np.asarray(M, dtype=float).tobytes()
        if key == self._key:
            return
        self._key = key
        s, w, z = project(self.P, M)
        ok = w > 0
        A, B, C = s[self.T[:, 0]], s[self.T[:, 1]], s[self.T[:, 2]]
        self.S = (A, B, C)
        self.Z = (z[self.T[:, 0]], z[self.T[:, 1]], z[self.T[:, 2]])
        self.ok = ok[self.T].all(1)
        xs = np.stack([A[:, 0], B[:, 0], C[:, 0]], 1)
        ys = np.stack([A[:, 1], B[:, 1], C[:, 1]], 1)
        self.box_lo = np.stack([xs.min(1), ys.min(1)], 1)
        self.box_hi = np.stack([xs.max(1), ys.max(1)], 1)
        # triangles by the centre of their box across x: a mouse needs only the slice within the widest half box (one
        # comparison of every triangle was 3 ms a mouse move on 400 k triangles)
        cx = np.where(self.ok, (self.box_lo[:, 0] + self.box_hi[:, 0]) * 0.5, np.inf)
        self.order = np.argsort(cx, kind="stable")
        self.cx = cx[self.order]
        half = (self.box_hi[:, 0] - self.box_lo[:, 0]) * 0.5
        self.half = float(half[self.ok].max()) if self.ok.any() else 0.0

    def _slice(self, x0: float, x1: float):
        """Triangles (in front of the eye) whose box may reach screen x0..x1, as indices."""
        a = int(np.searchsorted(self.cx, x0 - self.half, "left"))
        b = int(np.searchsorted(self.cx, x1 + self.half, "right"))
        return self.order[a:b]

    def _near(self, idx, x, y):
        """For triangles `idx`: (inside, distance px to the triangle (0 inside), depth at the mouse's place)."""
        A, B, C = (v[idx] for v in self.S)
        za, zb, zc = (v[idx] for v in self.Z)
        p = np.array([x, y], dtype=float)
        v0, v1, v2 = B - A, C - A, p - A
        d00 = (v0 * v0).sum(1)
        d01 = (v0 * v1).sum(1)
        d11 = (v1 * v1).sum(1)
        d20 = (v2 * v0).sum(1)
        d21 = (v2 * v1).sum(1)
        den = d00 * d11 - d01 * d01
        good = np.abs(den) > 1e-12
        den = np.where(good, den, 1.0)
        v = (d11 * d20 - d01 * d21) / den
        w = (d00 * d21 - d01 * d20) / den
        u = 1.0 - v - w
        inside = good & (u >= 0) & (v >= 0) & (w >= 0)
        dist = np.minimum(np.minimum(segment_distance(A, B, p), segment_distance(B, C, p)), segment_distance(C, A, p))
        dist = np.where(inside, 0.0, dist)
        uc, vc, wc = np.clip(u, 0, 1), np.clip(v, 0, 1), np.clip(w, 0, 1)
        tot = np.maximum(uc + vc + wc, 1e-12)
        depth = (uc * za + vc * zb + wc * zc) / tot
        return inside, dist, depth

    def hits(self, M, mouse, tol: float = PICK_TOL_PX, size=None) -> dict:
        """{lock: (distance px, depth)} of every lock whose drawn shape lies within `tol` px of the mouse (0 when the
        mouse is on it); its nearest depth among those triangles."""
        if not len(self.T):
            return {}
        self._project(M)
        x, y = float(mouse[0]), float(mouse[1])
        sl = self._slice(x - tol, x + tol)
        cand = (self.box_lo[sl, 0] <= x + tol) & (self.box_hi[sl, 0] >= x - tol) & \
            (self.box_lo[sl, 1] <= y + tol) & (self.box_hi[sl, 1] >= y - tol)
        idx = sl[cand]
        if not len(idx):
            return {}
        _inside, dist, depth = self._near(idx, x, y)
        keep = dist <= tol
        out: dict = {}
        for lk, d, z in zip(self.L[idx][keep], dist[keep], depth[keep]):
            lk = int(lk)
            got = out.get(lk)
            if got is None or (d, z) < got:
                out[lk] = (float(d), float(z))
        return out

    def pick(self, M, mouse, through: bool = False, tol: float = PICK_TOL_PX, size=None, after=None):
        """The lock under the mouse, None for none. Front only (default): of the locks drawn AT the mouse the nearest
        to the eye; if none is at it, the one within `tol` px nearest the eye. `through` (Pick through): the same
        first, and `after` (the lock a click at this spot took last) gives the next one behind it, round to the front
        again: clicking again at one spot walks through the locks drawn there."""
        got = self.hits(M, mouse, tol, size)
        if not got:
            return None
        on = {k: v for k, v in got.items() if v[0] <= 0.0}
        pool = on or got
        order = sorted(pool, key=lambda k: (pool[k][1], pool[k][0], k))
        if through and after is not None and after in order and len(order) > 1:
            return order[(order.index(after) + 1) % len(order)]
        return order[0]

    def box(self, M, box, through: bool = False, step: float = BOX_STEP_PX, samples: int = BOX_SAMPLES) -> list[int]:
        """The locks in a screen box. `through`: every lock with a triangle corner or centre inside the box (hidden ones
        too). Front only: the locks seen at a grid of samples inside the box, every `step` px (wider when the box would
        need more than `samples`), each sample taking the lock nearest the eye there."""
        if not len(self.T):
            return []
        self._project(M)
        x0, y0 = min(box[0], box[2]), min(box[1], box[3])
        x1, y1 = max(box[0], box[2]), max(box[1], box[3])
        sl = self._slice(x0, x1)
        over = (self.box_lo[sl, 0] <= x1) & (self.box_hi[sl, 0] >= x0) & \
            (self.box_lo[sl, 1] <= y1) & (self.box_hi[sl, 1] >= y0)
        idx = sl[over]
        if not len(idx):
            return []
        if through:
            A, B, C = (v[idx] for v in self.S)
            pts = np.stack([A, B, C, (A + B + C) / 3.0], 1)
            inb = ((pts[..., 0] >= x0) & (pts[..., 0] <= x1) & (pts[..., 1] >= y0) & (pts[..., 1] <= y1)).any(1)
            return sorted({int(i) for i in self.L[idx][inb]})
        w, h = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
        st = max(float(step), math.sqrt(w * h / max(int(samples), 1)))
        xs = np.arange(x0 + st * 0.5, x1, st) if w > st else np.array([(x0 + x1) * 0.5])
        ys = np.arange(y0 + st * 0.5, y1, st) if h > st else np.array([(y0 + y1) * 0.5])
        seen: set = set()
        lo, hi = self.box_lo[idx], self.box_hi[idx]
        for y in ys:
            row = idx[(lo[:, 1] <= y) & (hi[:, 1] >= y)]
            if not len(row):
                continue
            rlo, rhi = self.box_lo[row], self.box_hi[row]
            for x in xs:
                sub = row[(rlo[:, 0] <= x) & (rhi[:, 0] >= x)]
                if not len(sub):
                    continue
                inside, _d, depth = self._near(sub, x, y)
                if inside.any():
                    j = int(np.argmin(np.where(inside, depth, np.inf)))
                    seen.add(int(self.L[sub][j]))
        return sorted(seen)

    def lock_triangles(self, lock: int):
        """(points (m, 3), triangles (k, 3)) of one lock, re-indexed: the highlight's geometry."""
        sel = self.L == int(lock)
        T = self.T[sel]
        if not len(T):
            return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
        used, inv = np.unique(T.reshape(-1), return_inverse=True)
        return self.P[used], inv.reshape(-1, 3)


# ---------------------------------------------------------------------------
# B7': the orientation of Houdini's xform handle on the picks (the user, 2026-12-03)
# ---------------------------------------------------------------------------

ORIENTS = ("world", "local", "normal", "view")
ORIENT_LABELS = {"world": "World", "local": "Local", "normal": "Scalp normal", "view": "View"}


def orient_axes(mode: str, tangent=None, axis=None, tilt: float = 0.0, skin_normal=None, to_tip=None,
                view_right=None, view_up=None) -> np.ndarray:
    """The handle's axes as rows (x, y, z), orthonormal and right-handed, node space:
    - "world": the identity;
    - "local": x along the lock at the handle (`tangent`), y across it (the width `axis`, turned by the handle's
      `tilt` like the cross-section), z through it (the flat section's normal);
    - "normal": y the skin's normal at the lock's root, z towards the tip (`to_tip` made normal to it), x = y x z;
    - "view": x the camera's right, y its up, z towards the eye.
    Missing or degenerate input falls back to the identity (world)."""
    if mode == "local" and tangent is not None and axis is not None:
        t, a, b = frame_at(tangent, axis)
        c, s = math.cos(tilt), math.sin(tilt)
        a2 = c * a + s * b
        return np.array([t, a2, np.cross(t, a2)])
    if mode == "normal" and skin_normal is not None:
        y = unit(skin_normal)
        z = np.asarray(to_tip if to_tip is not None else (0.0, 0.0, 1.0), dtype=float)
        z = z - y * float(np.dot(z, y))
        if np.linalg.norm(z) < 1e-9:
            z = np.cross(y, [1.0, 0.0, 0.0]) if abs(y[0]) < 0.9 else np.cross(y, [0.0, 0.0, 1.0])
        z = unit(z)
        return np.array([np.cross(y, z), y, z])
    if mode == "view" and view_right is not None and view_up is not None:
        x = unit(view_right)
        y = np.asarray(view_up, dtype=float) - x * float(np.dot(view_up, x))
        if np.linalg.norm(y) > 1e-9:
            y = unit(y)
            return np.array([x, y, np.cross(x, y)])
    return np.eye(3)


__all__ = ["section_rings", "tip_size", "section_shape", "section_guide", "mode_from_settings", "snap_roots", "near_centre", "view_matrix", "project", "unproject", "pixel_size", "in_front", "nearest_disc", "segment_distance",
           "nearest_spine", "screen_spines", "screen_handles", "unit", "frame_at", "ring_points", "tick_points",
           "ring_distance", "dial_degrees", "tilt_sign", "unwrap_degrees", "handle_pivot", "moved_handles",
           "is_identity", "handle_mode", "key_text", "view_rule", "STRONG", "ScreenMesh", "ribbon", "triangulate",
           "orient_axes", "ORIENTS", "ORIENT_LABELS", "PICK_TOL_PX", "BOX_STEP_PX", "BOX_SAMPLES", "grip_places",
           "section_factor"]
