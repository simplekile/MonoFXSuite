"""Hair shells, D2: making a cap (docs/plans/grooming_hair_shell_draw.md sections 2 and 4). What the Cap tool does with
a click, a drag on a profile ring, a part stroke; the texts of the HUD, the panel's Shells rows and the Properties of a
cap. Pure (numpy, no hou, no Qt): the viewer state (`apps/houdini/grooming_points_state.py`, tool "cap") and the panel
(`shells_panel.py`, `ui_shells.py`) call it, pytest tests it.

The gestures (section 2), each ONE undo step through the adapter:
- click on the scalp with no cap picked: a new cap there (`new_cap_keys`: rings at 0 / 1/4 / 1/2 / 3/4 of the
  crown-to-hairline distance, heights `DEFAULT_HEIGHTS_MM`); with a cap picked, a click on the skin between rings
  adds a key there (`add_key`, 4 at most, the height the profile has there);
- vertical drag on a ring: its height (`drag_height`, up = higher, `PX_PER_MM` px a mm x the UI scale);
- Shift + drag on a ring: its distance (`move_key`, kept between its neighbours);
- Del on a hovered ring: removes it (`remove_key`, 3 at least);
- P, then a drag along the scalp: the part (`part_from_stroke`); Enter / Done ends the cap.
What the panel and the viewport show of a shell's layer is view state (`ShellView`), never saved.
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
PART_STEP_CM = 0.5          # a part stroke keeps a point every this much
PART_WIDTH_CM = 1.5
PART_DEPTH = shells.PART_DEPTH
PART_FADE_LAYER = 0.0       # 0: no fade (the groove stays on every layer); the artist sets it in Properties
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
    """The profile's height (mm) at a distance from the crown: linear between keys, flat past the last."""
    ks = sorted(keys)
    return float(np.interp(r_cm, [k[0] for k in ks], [k[1] for k in ks]))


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
def ring_lines(cap: "shells.CapMesh", r_cm: float, layer: float = 1.0) -> list[np.ndarray]:
    """The cap's ring at a distance from the crown, at a layer: polylines (each (n, 3)) where the vertex distance field
    crosses r_cm, traced over the scalp's triangles (marching triangles), on the cap's surface at that layer."""
    P = cap.points(layer)
    r = cap.r_cm
    T = cap.T
    d = r[T] - r_cm                                     # (F, 3)
    segs = []
    for f in np.where((d.min(1) < 0) & (d.max(1) >= 0))[0]:
        pts = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            da, db = d[f, a], d[f, b]
            if (da < 0) != (db < 0):
                w = da / (da - db)
                pts.append((1 - w) * P[T[f, a]] + w * P[T[f, b]])
        if len(pts) == 2:
            segs.append(pts)
    return _chain(segs)


def _chain(segs, tol: float = 1e-9) -> list[np.ndarray]:
    """Join segments sharing ends into polylines."""
    left = [list(map(np.asarray, s)) for s in segs]
    out = []
    while left:
        line = left.pop()
        grown = True
        while grown:
            grown = False
            for k, (a, b) in enumerate(left):
                if np.linalg.norm(a - line[-1]) < tol:
                    line.append(b)
                elif np.linalg.norm(b - line[-1]) < tol:
                    line.append(a)
                elif np.linalg.norm(a - line[0]) < tol:
                    line.insert(0, b)
                elif np.linalg.norm(b - line[0]) < tol:
                    line.insert(0, a)
                else:
                    continue
                left.pop(k)
                grown = True
                break
        out.append(np.array(line))
    return out


def ring_handle(lines: Sequence[np.ndarray], eye) -> np.ndarray | None:
    """Where a ring's drag dot sits: its point nearest the eye (so it faces the camera)."""
    pts = [p for line in lines for p in line]
    if not pts:
        return None
    P = np.array(pts)
    return P[int(np.argmin(np.linalg.norm(P - np.asarray(eye, float), axis=1)))]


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
                     fade_layer: float = PART_FADE_LAYER) -> dict | None:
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
            "depth": min(1.0, max(0.0, float(depth))), "fade_layer": max(0.0, float(fade_layer))}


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
        return float(self.layers.get(sh.id, 1.0 if sh.kind == "cap" else 0.0))

    def step(self, sh, steps: int) -> float:
        self.layers[sh.id] = shells.step_layer(sh.kind, self.layer(sh), steps)
        return self.layers[sh.id]

    def forget(self, live_ids: Iterable[int]) -> None:
        """Drop what names a shell no longer there (an undo of Add cap)."""
        live = set(live_ids)
        if self.picked not in live:
            self.picked = None
        self.layers = {k: v for k, v in self.layers.items() if k in live}
        self.hidden &= live


VIEW = ShellView()


def layer_text(kind: str, layer: float, mm_here: float | None = None) -> str:
    """The layer readout: steps from the base layer (a cap: layer 1 = 0; a sheet: 0 mm = 0) and, when known, the mm
    at the mouse ("+2, 18 mm")."""
    if kind == "cap":
        n = round((layer - 1.0) / shells.CAP_LAYER_STEP)
        mm = mm_here
    else:
        n = round(layer / shells.SHEET_STEP_MM)
        mm = (layer or None) if mm_here is None else mm_here   # on the sheet itself: "0", not "0, 0 mm"
    head = f"{n:+d}" if n else "0"
    return head if mm is None else f"{head}, {mm:.0f} mm"


# ------------------------------------------------------------------------------------------------ texts
def key_text(r_cm: float, h_mm: float) -> str:
    """HUD while a ring is hovered or dragged."""
    return f"{r_cm:g} cm from the crown, {h_mm:g} mm"


def lock_count_text(n: int) -> str:
    return "no locks" if n == 0 else ("1 lock" if n == 1 else f"{n} locks")


def shell_rows(data, view: ShellView | None = None) -> list[dict]:
    """The Shells section's rows, in list order, a sheet made from another's line right under it (indent 1):
    {id, name, kind, indent, locks (count), locks_text, layer_text, shown, picked}."""
    view = view or VIEW
    by = {s.id: s for s in data.shells}
    kids: dict = {}
    for s in data.shells:
        if s.kind == "sheet" and isinstance(s.line, dict) and s.line.get("of") in by:
            kids.setdefault(s.line["of"], []).append(s)
    out = []

    def row(s, indent):
        n = len(data.shell_locks(s.id))
        out.append({"id": s.id, "name": s.name, "kind": s.kind, "indent": indent, "locks": n,
                    "locks_text": lock_count_text(n), "layer_text": layer_text(s.kind, view.layer(s)),
                    "shown": s.id not in view.hidden, "picked": s.id == view.picked})

    for s in data.shells:
        if s.kind == "sheet" and isinstance(s.line, dict) and s.line.get("of") in by:
            continue
        row(s, 0)
        for k in kids.get(s.id, ()):
            row(k, 1)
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
                 ("Fade by layer", "none" if not sh.part.get("fade_layer") else f"{sh.part['fade_layer']:g}")]
    else:
        rows.append(("Part", "none"))
    if sh.mirror_of is not None:
        twin = data.shell(sh.mirror_of) if data is not None else None
        rows.append(("Mirror of", twin.name if twin else f"shell {sh.mirror_of}"))
    if data is not None:
        rows.append(("Locks", lock_count_text(len(data.shell_locks(sh.id)))))
    return rows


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
    "ring_lines", "ring_handle", "ring_under", "part_from_stroke", "part_length_cm", "ShellView", "VIEW",
    "layer_text", "key_text", "lock_count_text", "shell_rows", "cap_properties", "keys_problem",
]
