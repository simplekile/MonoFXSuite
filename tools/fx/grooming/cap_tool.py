"""Hair shells: a cap's profile keys, the part stroke, the view state and the panel's Shells rows (docs/plans/
grooming_hair_shell_draw.md sections 2 and 4). Pure (numpy, no hou, no Qt).

The D2 Cap tool (a crown and profile keys dragged as rings) was replaced by L2's Shell tool (`loft_tool`, the cage):
its viewer mode and `CapSession` are gone. What stays here: the quick cap's first keys (`new_cap_keys`), the key edits
`grooming_shells.set_cap` still runs on a SEEDED cap (a migrated record, until its first point gesture), the part
from a stroke, `ShellView` (what the viewport and the panel show of a shell's layer: view state, never saved), the
panel's rows and texts.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np

from tools.fx.grooming import shells

KEYS_MIN, KEYS_MAX = 3, 4
DEFAULT_HEIGHTS_MM = (22.0, 18.0, 15.0, 20.0)   # a first cap; Helen by eye was 23 / 18 / 15 / 41 (t184)
HEIGHT_MAX_MM = 150.0
KEY_GAP_CM = 1.0            # two keys never closer than this
PX_PER_MM = 2.0             # a ring drag: this many px (x the UI scale) a mm
RING_PICK_PX = 10.0         # a press within this of a ring (screen px x the UI scale) takes the ring
RING_SLOPE_CM = 0.5         # a distance drag reads the ring's way on screen over this much of the scalp
RING_SLOPE_MIN_PX = 2.0     # a ring moving less than this a cm on screen (seen edge on) does not follow the mouse
RING_STEP_MAX_CM = 2.0      # nor more than this a mouse move
PART_STEP_CM = 0.5          # a part stroke keeps a point every this much
PART_WIDTH_CM = 1.5
PART_DEPTH = shells.PART_DEPTH
PART_FADE_MM = 0.0          # 0: no fade (the groove stays on every layer); else the layer (mm) where it is gone
PART_POINTS_MIN = 2
PART_MIN_CM = 1.0          # a shorter stroke is a dab, not a part


# ------------------------------------------------------------------------------------------------ keys
def new_cap_keys(hairline_cm: float) -> list[list[float]]:
    """A first cap's keys: 0 and 1/4, 1/2, 3/4 of the crown-to-hairline distance (0.5 cm steps), heights
    DEFAULT_HEIGHTS_MM."""
    d = max(float(hairline_cm), 4.0)
    rs = [round(k * d * 2) / 2 for k in shells.KEY_SHARES]
    return [[r, h] for r, h in zip(rs, DEFAULT_HEIGHTS_MM)]


def profile_at(keys, r_cm: float) -> float:
    """The profile's height (mm) at a distance from the crown: the cap's own curve (`shells.profile_mm`)."""
    return float(shells.profile_mm(keys, float(r_cm)))


def _sorted(keys) -> list[list[float]]:
    return [[float(r), float(h)] for r, h in sorted(keys)]


def add_key(keys, r_cm: float) -> tuple[list[list[float]], int] | None:
    """A key at r_cm with the profile's height there: (new keys, its index), or None (4 already, or within KEY_GAP_CM
    of a key)."""
    ks = _sorted(keys)
    r = float(r_cm)
    if len(ks) >= KEYS_MAX or not math.isfinite(r) or r < 0 or any(abs(k[0] - r) < KEY_GAP_CM for k in ks):
        return None
    ks.append([r, profile_at(ks, r)])
    ks.sort()
    return ks, [k[0] for k in ks].index(r)


def remove_key(keys, i: int) -> list[list[float]] | None:
    """Without key i, or None (it would leave fewer than KEYS_MIN)."""
    ks = _sorted(keys)
    if len(ks) <= KEYS_MIN or not 0 <= i < len(ks):
        return None
    return ks[:i] + ks[i + 1:]


def move_key(keys, i: int, r_cm: float) -> list[list[float]]:
    """Key i at another distance, kept KEY_GAP_CM inside its neighbours (the order never changes)."""
    ks = _sorted(keys)
    lo = ks[i - 1][0] + KEY_GAP_CM if i > 0 else 0.0
    hi = ks[i + 1][0] - KEY_GAP_CM if i + 1 < len(ks) else float("inf")
    r = float(r_cm) if math.isfinite(r_cm) else ks[i][0]
    ks[i][0] = round(min(hi, max(lo, r)) * 10) / 10
    return ks


def set_height(keys, i: int, h_mm: float) -> list[list[float]]:
    ks = _sorted(keys)
    h = float(h_mm) if math.isfinite(h_mm) else ks[i][1]
    ks[i][1] = round(min(HEIGHT_MAX_MM, max(0.0, h)) * 2) / 2
    return ks


def drag_height(h0_mm: float, dy_px: float, scale: float = 1.0) -> float:
    """A ring's height after a vertical drag of dy_px (screen y grows down: up = higher), in 0.5 mm steps."""
    h = h0_mm - float(dy_px) / (PX_PER_MM * max(scale, 1e-6))
    return round(min(HEIGHT_MAX_MM, max(0.0, h)) * 2) / 2


def distance_cm(crown, point, cm_per_unit: float) -> float:
    """A skin point's straight distance to the crown, cm (what a key's distance means)."""
    return float(np.linalg.norm(np.asarray(point, float) - np.asarray(crown, float)) * cm_per_unit)


# ------------------------------------------------------------------------------------------------ rings
RING_STEP_CM = 0.4          # a ring crossing a large scalp triangle gets a point every this much (it follows the dome)


def ring_lines(cap: "shells.CapMesh", r_cm: float, layer: float = 1.0) -> list[np.ndarray]:
    """The cap's ring at a distance from the crown, at a layer: polylines (each (n, 3)) where the vertex distance field
    crosses r_cm, traced over the scalp's triangles (marching triangles) and placed on the cap by `cap.point`, a point
    every RING_STEP_CM inside a triangle, so the ring bends with the dome (lifted at the scalp's vertices only it
    kinked on every large triangle)."""
    r = cap.r_cm
    T = cap.T
    d = r[T] - r_cm                                     # (F, 3)
    segs = []
    for f in np.where((d.min(1) < 0) & (d.max(1) >= 0))[0]:
        ends = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            da, db = d[f, a], d[f, b]
            if (da < 0) != (db < 0):
                w = da / (da - db)
                bary = np.zeros(3)
                bary[a], bary[b] = 1 - w, w
                ends.append(bary)
        if len(ends) != 2:
            continue
        base = ends[0] @ cap.V[T[f]], ends[1] @ cap.V[T[f]]
        n = max(1, int(np.ceil(np.linalg.norm(base[1] - base[0]) * cap.cm / RING_STEP_CM)))
        s = np.linspace(0.0, 1.0, n + 1)[:, None]
        B = (1 - s) * ends[0] + s * ends[1]
        segs.append(cap.point(np.full(len(B), f), B[:, 1], B[:, 2], layer))
    return _chain(segs)


def _chain(segs, tol: float = 1e-9) -> list[np.ndarray]:
    """Join polylines sharing ends (each (k, 3), k >= 2) into longer ones."""
    left = [np.asarray(s, float) for s in segs]
    out = []
    while left:
        line = left.pop()
        grown = True
        while grown:
            grown = False
            for k, seg in enumerate(left):
                a, b = seg[0], seg[-1]
                if np.linalg.norm(a - line[-1]) < tol:
                    line = np.vstack([line, seg[1:]])
                elif np.linalg.norm(b - line[-1]) < tol:
                    line = np.vstack([line, seg[::-1][1:]])
                elif np.linalg.norm(b - line[0]) < tol:
                    line = np.vstack([seg[:-1], line])
                elif np.linalg.norm(a - line[0]) < tol:
                    line = np.vstack([seg[::-1][:-1], line])
                else:
                    continue
                left.pop(k)
                grown = True
                break
        out.append(line)
    return out


def ring_handle(lines: Sequence[np.ndarray], eye) -> np.ndarray | None:
    """Where a ring's drag dot sits: its point nearest the eye (so it faces the camera)."""
    pts = [p for line in lines for p in line]
    if not pts:
        return None
    P = np.array(pts)
    return P[int(np.argmin(np.linalg.norm(P - np.asarray(eye, float), axis=1)))]


def _nearest_on(lines: Sequence[np.ndarray], m) -> tuple[float, np.ndarray] | None:
    """(distance, point) of the polylines' point nearest m (2D), or None."""
    best = None
    for line in lines:
        L = np.asarray(line, float)
        if len(L) == 1:
            L = np.vstack([L, L])
        if len(L) < 2:
            continue
        a, b = L[:-1], L[1:]
        ab = b - a
        t = np.clip(((m - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
        q = a + t[:, None] * ab
        d = np.linalg.norm(q - m, axis=1)
        k = int(np.argmin(d))
        if best is None or d[k] < best[0]:
            best = (float(d[k]), q[k])
    return best


def ring_slope(cap: "shells.CapMesh", r_cm: float, mouse, project) -> tuple[np.ndarray, np.ndarray] | None:
    """Where the ring at r_cm is on screen near `mouse` and which way it goes there as it grows: (its point in px, px a
    cm). Read in 3D: the ring's point nearest the mouse on screen, moved along the scalp away from the crown and
    projected, so it holds where rings crowd on screen (the head's side). `project(X)` -> (screen (n, 2), in front
    (n,) bool)."""
    lines = ring_lines(cap, float(r_cm), 1.0)
    if not lines:
        return None
    X = np.concatenate(lines)
    S, ok = project(X)
    S, ok = np.asarray(S, float), np.asarray(ok, bool)
    if not ok.any():
        return None
    d = np.where(ok, np.linalg.norm(S - np.asarray(mouse, float), axis=1), np.inf)
    k = int(np.argmin(d))
    tri, u, v, _layer, _off = cap.coords(X[k:k + 1])
    base, N, _prof = cap._surf(tri, u, v)
    out = base[0] - cap.crown
    way = out - (out @ N[0]) * N[0]
    if np.linalg.norm(way) < 1e-12:
        return None
    step = RING_SLOPE_CM / cap.cm * way / np.linalg.norm(way)
    dr = (np.linalg.norm(base[0] + step - cap.crown) - np.linalg.norm(out)) * cap.cm
    t2, u2, v2, _l, _o = cap.coords((base[0] + step)[None])               # that skin point, up on the cap
    S2, ok2 = project(cap.point(t2, u2, v2, 1.0))
    if not np.asarray(ok2, bool)[0] or abs(dr) < 1e-6:
        return None
    return S[k], (np.asarray(S2, float)[0] - S[k]) / dr


def ring_slide(r_cm: float, last_mouse, mouse, slope) -> float:
    """A distance drag's next ring distance: the ring moves by what the mouse moved along the ring's own way on screen
    there (`slope(r, mouse)` -> (point px, px a cm) or None: `ring_slope`), so it stays under the hand wherever the
    mouse is, off the scalp too. The first version took the skin point under the mouse, which sits below the lifted
    ring: the ring jumped inward on the first move and stopped off the scalp (lead 105, 2026-12-12: ring 3 dragged 40
    px out went 12 -> 11.4 cm)."""
    m0, m = np.asarray(last_mouse, float), np.asarray(mouse, float)
    if not np.all(np.isfinite(m)) or np.allclose(m, m0):
        return float(r_cm)
    got = slope(r_cm, m0)
    if got is None:
        return float(r_cm)
    g = np.asarray(got[1], float)
    g2 = float(g @ g)
    if g2 < RING_SLOPE_MIN_PX ** 2:
        return float(r_cm)
    dr = float((m - m0) @ g) / g2
    return float(max(0.0, r_cm + max(-RING_STEP_MAX_CM, min(RING_STEP_MAX_CM, dr))))


def ring_under(rings_2d: Sequence[Sequence[np.ndarray]], mouse, px: float) -> int | None:
    """The ring (index) whose drawn line passes within px of the mouse on screen, nearest first; rings_2d[i] is the
    ring's polylines in screen px."""
    m = np.asarray(mouse, float)
    best = None
    for i, lines in enumerate(rings_2d):
        for line in lines:
            L = np.asarray(line, float)
            if len(L) < 2:
                continue
            a, b = L[:-1], L[1:]
            ab = b - a
            t = np.clip(((m - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
            dist = float(np.min(np.linalg.norm(a + t[:, None] * ab - m, axis=1)))
            if dist <= px and (best is None or dist < best[0]):
                best = (dist, i)
    return None if best is None else best[1]


# ------------------------------------------------------------------------------------------------ part
def part_from_stroke(points: Iterable, cm_per_unit: float, width_cm: float = PART_WIDTH_CM, depth: float = PART_DEPTH,
                     fade_mm: float = PART_FADE_MM) -> dict | None:
    """A part record from a stroke on the skin (points kept every PART_STEP_CM), or None (too short)."""
    P = [np.asarray(p, float) for p in points if np.all(np.isfinite(np.asarray(p, float)))]
    if not P:
        return None
    kept = [P[0]]
    for p in P[1:]:
        if np.linalg.norm(p - kept[-1]) * cm_per_unit >= PART_STEP_CM - 1e-9:
            kept.append(p)
    if len(P) > 1 and np.linalg.norm(P[-1] - kept[-1]) > 0:      # the stroke ends where it ended
        if len(kept) > 1 and np.linalg.norm(P[-1] - kept[-1]) * cm_per_unit < PART_STEP_CM / 2:
            kept[-1] = P[-1]
        else:
            kept.append(P[-1])
    if len(kept) < PART_POINTS_MIN or np.linalg.norm(np.diff(kept, axis=0), axis=1).sum() * cm_per_unit < PART_MIN_CM:
        return None
    return {"points": [[float(c) for c in p] for p in kept], "width_cm": float(width_cm),
            "depth": min(1.0, max(0.0, float(depth))), "fade_mm": max(0.0, float(fade_mm))}


PART_LIFT_MM = 2.0          # the part line is drawn this much over the cap (at the skin it was under the cap's fill)


def part_line(cap: "shells.CapMesh", points, layer: float = 1.0, lift_mm: float = PART_LIFT_MM) -> np.ndarray:
    """A part (or a stroke on the skin) as drawn: each point carried up to the cap at `layer` (into its groove when the
    part is stored) and lift_mm over it, so it shows above the cap's fill (lead 105, 2026-12-12: drawn at the skin it
    could not be seen)."""
    X = np.asarray(points, float).reshape(-1, 3)
    if not len(X):
        return X
    tri, u, v, _layer, _off = cap.coords(X)
    _P, N, _prof = cap._surf(tri, u, v)
    return cap.point(tri, u, v, layer) + N * (float(lift_mm) * shells.unit_per_mm(cap.cm))


def part_length_cm(part: dict | None, cm_per_unit: float) -> float:
    if not part or len(part.get("points") or ()) < 2:
        return 0.0
    P = np.asarray(part["points"], float)
    return float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum() * cm_per_unit)


# ------------------------------------------------------------------------------------------------ view state
@dataclass
class ShellView:
    """What the viewport and the panel show of the shells: never saved, never undoable (section 5, "Not saved").
    `picked` the shell strokes land on; `layers` per shell its current layer (a cap: share of the profile; a sheet:
    mm); `hidden` the shells whose eye is off; `show` Show shells."""
    picked: int | None = None
    layers: dict = field(default_factory=dict)
    hidden: set = field(default_factory=set)
    show: bool = True

    def layer(self, sh) -> float:
        return float(self.layers.get(sh.id, 0.0))

    def step(self, sh, steps: int) -> float:
        self.layers[sh.id] = shells.step_layer_mm(self.layer(sh), steps)
        return self.layers[sh.id]

    def forget(self, live_ids: Iterable[int]) -> None:
        """Drop what names a shell no longer there (an undo of Add cap)."""
        live = set(live_ids)
        if self.picked not in live:
            self.picked = None
        self.layers = {k: v for k, v in self.layers.items() if k in live}
        self.hidden &= live


VIEW = ShellView()


def layer_text(layer: float, mm_here: float | None = None) -> str:
    """The layer readout of a shell row and the panel (`shells.loft_layer_text`): mm along the shell's normal, the same
    on every shell (schema 17)."""
    return shells.loft_layer_text(layer, mm_here)


# ------------------------------------------------------------------------------------------------ texts
def key_text(r_cm: float, h_mm: float) -> str:
    """HUD while a ring is hovered or dragged."""
    return f"{r_cm:g} cm from the crown, {h_mm:g} mm"


def lock_count_text(n: int) -> str:
    return "no locks" if n == 0 else ("1 lock" if n == 1 else f"{n} locks")


def shell_rows(data, view: ShellView | None = None) -> list[dict]:
    """The Shells section's rows, in list order: {id, name, kind (the quick start: cap / sheet), indent, locks
    (count), mirror (Mirror X on: the row shows a twin arrow), locks_text, layer_text, shown, picked}."""
    view = view or VIEW
    out = []
    for s in data.shells:
        n = len(data.shell_locks(s.id))
        out.append({"id": s.id, "name": s.name, "kind": s.start, "indent": 0, "locks": n, "mirror": bool(s.mirror),
                    "locks_text": lock_count_text(n), "layer_text": layer_text(view.layer(s)),
                    "shown": s.id not in view.hidden, "picked": s.id == view.picked})
    return out


def _xyz(p, cm_per_unit: float) -> str:
    return ", ".join(f"{float(c) * cm_per_unit:.1f}" for c in p) + " cm"


def cap_properties(sh, cm_per_unit: float, data=None) -> list[tuple[str, str]]:
    """Properties of a picked cap, label / value rows (no "·" joins)."""
    rows = [("Crown", _xyz(sh.crown, cm_per_unit))]   # the row's icon says it is a cap
    for i, (r, h) in enumerate(sorted(sh.keys)):
        rows.append((f"Key {i + 1}", f"{r:g} cm, {h:g} mm"))
    if sh.part:
        rows += [("Part", f"{part_length_cm(sh.part, cm_per_unit):.1f} cm long"),
                 ("Part width", f"{sh.part['width_cm']:g} cm"), ("Part depth", f"{sh.part['depth'] * 100:.0f} %"),
                 ("Fade at", "none" if not sh.part.get("fade_mm") else f"{sh.part['fade_mm']:g} mm")]
    else:
        rows.append(("Part", "none"))
    if sh.mirror_of is not None:
        twin = data.shell(sh.mirror_of) if data is not None else None
        rows.append(("Mirror of", twin.name if twin else f"shell {sh.mirror_of}"))
    if data is not None:
        rows.append(("Locks", lock_count_text(len(data.shell_locks(sh.id)))))
    return rows


HUD_TITLE = "MONO Grooming"


def keys_problem(keys) -> str:
    """Why a set of keys cannot be stored ("" when it can): count, distances apart, finite values."""
    try:
        ks = _sorted(keys)
    except (TypeError, ValueError):
        return "a key is a distance (cm) and a height (mm)"
    if not KEYS_MIN <= len(ks) <= KEYS_MAX:
        return f"a cap has {KEYS_MIN} or {KEYS_MAX} keys"
    if not all(math.isfinite(r) and math.isfinite(h) for r, h in ks):
        return "a key is not a number"
    if any(r < 0 for r, _ in ks) or any(not 0 <= h <= HEIGHT_MAX_MM for _, h in ks):
        return f"a distance is 0 cm or more and a height 0 to {HEIGHT_MAX_MM:g} mm"
    if any(b[0] - a[0] < KEY_GAP_CM - 1e-9 for a, b in zip(ks, ks[1:])):
        return f"keys are at least {KEY_GAP_CM:g} cm apart"
    return ""


__all__ = [
    "KEYS_MIN", "KEYS_MAX", "DEFAULT_HEIGHTS_MM", "HEIGHT_MAX_MM", "KEY_GAP_CM", "PX_PER_MM", "RING_PICK_PX",
    "new_cap_keys", "profile_at", "add_key", "remove_key", "move_key", "set_height", "drag_height", "distance_cm",
    "ring_lines", "ring_handle", "ring_under", "ring_slide", "ring_slope", "part_from_stroke", "part_length_cm", "ShellView", "VIEW",
    "layer_text", "key_text", "lock_count_text", "shell_rows", "cap_properties", "keys_problem", "part_line",
]
