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
RING_SLOPE_CM = 0.5         # a distance drag reads the ring's way on screen over this much of the scalp
RING_SLOPE_MIN_PX = 2.0     # a ring moving less than this a cm on screen (seen edge on) does not follow the mouse
RING_STEP_MAX_CM = 2.0      # nor more than this a mouse move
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
    return cap.point(tri, u, v, layer) + N * (float(lift_mm) / 1000.0 * cap.cm / 100.0)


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


HUD_TITLE = "MONO Grooming"


def hud_template(has_cap: bool, part_mode: bool = False) -> dict:
    """The viewport's hint box while the Cap tool is on (it showed Edit points' keys, lead 105, 2026-12-12): what is
    edited, the gestures, Done. Same row shape as `points_keys.hud_template`."""
    if not has_cap:
        return {"title": HUD_TITLE, "desc": "Cap: new cap", "icon": "SOP_sphere", "rows": [
            {"id": "new", "label": "New cap: click its crown on the scalp", "key": "LMB"},
            {"type": "divider"},
            {"id": "esc", "label": "Done", "key": "esc"}]}
    if part_mode:
        return {"title": HUD_TITLE, "desc": "Cap: part", "icon": "SOP_sphere", "rows": [
            {"id": "cap", "label": "Cap", "value": ""},
            {"id": "part", "label": "Part", "value": ""},
            {"type": "divider"},
            {"id": "draw", "label": "Draw the part along the scalp", "key": "LMB drag"},
            {"type": "divider"},
            {"id": "off", "label": "Part off", "key": "P"},
            {"id": "esc", "label": "Part off", "key": "esc"}]}
    return {"title": HUD_TITLE, "desc": "Cap", "icon": "SOP_sphere", "rows": [
        {"id": "cap", "label": "Cap", "value": ""},
        {"id": "key", "label": "Ring", "value": ""},
        {"id": "part", "label": "Part", "value": ""},
        {"type": "divider"},
        {"id": "height", "label": "Height: drag a ring up / down", "key": "LMB drag"},
        {"id": "dist", "label": "Distance: Shift + drag a ring", "key": "LMB drag"},
        {"id": "add", "label": "Add a key: click the scalp off the rings", "key": "LMB"},
        {"id": "crown", "label": "Move the crown: Ctrl + click", "key": "LMB"},
        {"id": "del", "label": "Remove the ring under the mouse", "key": "Del"},
        {"id": "p", "label": "Part: the next drag", "key": "P"},
        {"type": "divider"},
        {"id": "esc", "label": "Done", "key": "enter / esc"}]}


def hud_values(session: "CapSession | None", shell, cm_per_unit: float = 100.0) -> dict:
    """The hint box's values for `hud_template(shell is not None, session.part_mode)`."""
    if shell is None:
        return {}
    out = {"cap": shell.name,
           "part": ("drag along the scalp" if session is not None and session.part_mode else
                    (f"{part_length_cm(shell.part, cm_per_unit):.1f} cm" if shell.part else "none"))}
    if session is None or not session.part_mode:
        keys = session.keys_now(shell) if session is not None else sorted(shell.keys)
        i = None
        if session is not None:
            i = session.drag["i"] if session.drag and "i" in session.drag else session.hover
        out["key"] = key_text(*keys[i]) if i is not None and i < len(keys) else "hover a ring"
    return out


def prompt_text(has_cap: bool, part_mode: bool = False) -> str:
    """The viewport's prompt line while the Cap tool is on."""
    if not has_cap:
        return "MONO Grooming: Cap. Click the crown of the new cap on the scalp; Esc ends"
    if part_mode:
        return "MONO Grooming: Cap, part. Drag along the scalp where the hair parts; P or Esc: part off"
    return ("MONO Grooming: Cap. Drag a ring up or down for its height, Shift + drag for its distance; click the scalp "
            "for a key, Ctrl + click moves the crown, P: part; Enter or Esc when done")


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
    "hud_template", "hud_values", "prompt_text",
]


# ------------------------------------------------------------------------------------------------ the Cap tool
class CapSession:
    """The Cap tool's gestures, Houdini-free. The viewer state hands it what the mouse hits (a skin point in the
    node's space or None, the mouse in viewport px with y UP as Houdini gives it, each ring's polylines on screen) and
    does what it answers: {"write": (adapter function, kwargs) | None, "message": str, "exit": bool}. A write is one
    undo step; a drag writes once, on release, and shows its keys meanwhile (`preview`).

      no cap picked:  click on the scalp = a new cap with its crown there;
      a cap picked:   drag a ring up / down = that key's height; Shift + drag = its distance (the ring follows the
                      mouse on screen, `ring_slide`); click on the scalp off the rings = a key there; Ctrl + click = the crown moves there;
                      Del (a ring under the mouse) = that key goes; P = the next drag on the scalp is the part;
                      Enter / Esc = done."""

    def __init__(self, cm_per_unit: float, ui_scale: float = 1.0) -> None:
        self.cm = float(cm_per_unit)
        self.scale = float(ui_scale)
        self.drag: dict | None = None
        self.part_mode = False
        self.hover: int | None = None
        self.preview: list[list[float]] | None = None

    @staticmethod
    def _act(write=None, message: str = "", exit: bool = False) -> dict:
        return {"write": write, "message": message, "exit": exit}

    def ring_at(self, rings_2d, mouse) -> int | None:
        return ring_under(rings_2d, mouse, RING_PICK_PX * self.scale)

    def keys_now(self, shell) -> list[list[float]]:
        return self.preview if self.preview is not None else [list(k) for k in shell.keys]

    def hover_at(self, shell, rings_2d, mouse) -> str:
        """Mouse moved with no button: the ring under it (HUD text, or "")."""
        self.hover = self.ring_at(rings_2d, mouse) if shell is not None else None
        if self.hover is None:
            return ""
        r, h = sorted(shell.keys)[self.hover]
        return key_text(r, h)

    def press(self, shell, mouse, skin_hit, rings_2d, shift: bool = False, ctrl: bool = False) -> dict:
        if shell is None:
            if skin_hit is None:
                return self._act(message="Click the crown of the new cap on the scalp")
            return self._act(("add_cap", {"crown": [float(c) for c in skin_hit]}))
        if self.part_mode:
            if skin_hit is None:
                return self._act(message="Start the part on the scalp")
            self.drag = {"kind": "part", "stroke": [list(map(float, skin_hit))]}
            return self._act()
        if ctrl:
            if skin_hit is None:
                return self._act(message="Ctrl + click the new crown on the scalp")
            return self._act(("set_cap", {"shell_id": shell.id, "crown": [float(c) for c in skin_hit],
                                          "step": "crown"}))
        i = self.ring_at(rings_2d, mouse)
        keys = sorted([list(k) for k in shell.keys])
        if i is not None:
            self.drag = {"kind": "distance" if shift else "height", "i": i, "y0": float(mouse[1]),
                         "h0": keys[i][1], "r": keys[i][0], "m": (float(mouse[0]), float(mouse[1]))}
            self.preview = keys
            return self._act(message=key_text(*keys[i]))
        if skin_hit is None:
            return self._act()
        got = add_key(keys, distance_cm(shell.crown, skin_hit, self.cm))
        if got is None:
            return self._act(message=f"A cap has {KEYS_MAX} keys at most, {KEY_GAP_CM:g} cm apart at least")
        new, i = got
        return self._act(("set_cap", {"shell_id": shell.id, "keys": new, "step": "keys",
                                      "what": f"key {i + 1} added"}))

    def move(self, shell, mouse, skin_hit, slope=None) -> dict:
        """A mouse move with the button down. `slope(r, mouse)`: where the ring at distance r is on screen near the
        mouse and its px a cm (`ring_slope`), for a distance drag."""
        d = self.drag
        if d is None or shell is None:
            return self._act()
        if d["kind"] == "part":
            if skin_hit is not None:
                last = np.asarray(d["stroke"][-1])
                if np.linalg.norm(np.asarray(skin_hit) - last) * self.cm >= PART_STEP_CM / 4:
                    d["stroke"].append(list(map(float, skin_hit)))
            return self._act()
        keys = self.preview or sorted([list(k) for k in shell.keys])
        i = d["i"]
        if d["kind"] == "height":
            up = float(mouse[1]) - d["y0"]                      # Houdini's y goes up: up = higher
            keys = set_height(keys, i, drag_height(d["h0"], -up, self.scale))
        elif slope is not None:
            d["r"] = ring_slide(d["r"], d["m"], mouse, slope)
            d["m"] = (float(mouse[0]), float(mouse[1]))
            keys = move_key(keys, i, d["r"])
            d["r"] = min(max(d["r"], keys[i][0] - 0.05), keys[i][0] + 0.05)   # held at a neighbour: no slack to undo
        self.preview = keys
        return self._act(message=key_text(*keys[i]))

    def release(self, shell) -> dict:
        d, self.drag = self.drag, None
        if d is None or shell is None:
            self.preview = None
            return self._act()
        if d["kind"] == "part":
            self.part_mode = False
            if len(d["stroke"]) < PART_POINTS_MIN:
                return self._act(message="Drag along the scalp for the part")
            return self._act(("set_part_stroke", {"shell_id": shell.id, "stroke": d["stroke"]}))
        keys, self.preview = self.preview, None
        if keys is None or keys == sorted([list(k) for k in shell.keys]):
            return self._act()
        i = d["i"]
        what = (f"key {i + 1} at {keys[i][0]:g} cm" if d["kind"] == "distance" else f"key {i + 1} {keys[i][1]:g} mm")
        return self._act(("set_cap", {"shell_id": shell.id, "keys": keys, "step": "keys", "what": what}))

    def key(self, shell, name: str) -> dict | None:
        """A key pressed (lower case, "enter", "esc", "delete"); None = not the Cap tool's."""
        if name in ("enter", "esc"):
            if self.drag is not None:                           # Esc mid-drag: the drag goes, the tool stays
                self.drag, self.preview = None, None
                return self._act(message="Drag cancelled")
            if self.part_mode:
                self.part_mode = False
                return self._act(message="Part: off")
            return self._act(exit=True)
        if shell is None:
            return None
        if name == "p":
            self.part_mode = not self.part_mode
            return self._act(message="Part: drag along the scalp where the hair parts" if self.part_mode
                             else "Part: off")
        if name in ("delete", "backspace") and self.hover is not None:
            new = remove_key(sorted([list(k) for k in shell.keys]), self.hover)
            if new is None:
                return self._act(message=f"A cap keeps {KEYS_MIN} keys at least")
            i, self.hover = self.hover, None
            return self._act(("set_cap", {"shell_id": shell.id, "keys": new, "step": "keys",
                                          "what": f"key {i + 1} removed"}))
        return None
