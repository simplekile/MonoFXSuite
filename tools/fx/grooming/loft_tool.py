"""Hair shells L2, the Shell tool (docs/plans/grooming_hair_shell_draw.md sections 3-6, mockup A "the cage"): what a
click, a drag or a key does to a loft shell's points, and the texts it shows. Pure (numpy, no hou, no Qt): the viewer
state (`apps/houdini/grooming_loft_state.py`, a mode of the points state; it replaced the D2 Cap tool) hands
`LoftSession` the mouse, the skin under it, the shell's `shells.LoftMesh` and the viewport's matrix (node space ->
px, `points_view.view_matrix`), and does the writes it answers; pytest and hython's accept drive the same session.

A grid point is a key (i, j): section i (0 = the first ring or row; `APEX` = (-1, 0) the apex), column j. A gesture
answers {"write": (adapter function, kwargs) | None, "message": str, "exit": bool}; a write is ONE undo step, a drag
writes once, on release, and shows its points meanwhile (`preview`).

A plain drag follows the cursor (the user, 2026-12-12: "sao drag ko theo vị trí chuột"): the pressed point goes
exactly under the cursor on the view plane through it (`plane_point`; a pressed line keeps the spot pressed under it),
every moving point by the same vector, never to a surface point under the mouse; depth changes by orbiting, as in
Blender. Shift + drag pushes each point out / in along its own normal by what the mouse moved along the pressed point's
normal on screen (`normal_mm`; a normal seen end on falls back to the vertical, `PX_PER_MM`), relative to the press
(D3's lesson). Both readouts give the point's height over the scalp in mm; the guard holds both. Mirror X is relative:
a twin moves by the mirrored move.
"""
from __future__ import annotations

import math
from typing import Iterable

import numpy as np

from tools.fx.grooming import cap_tool, shells

APEX = (-1, 0)
PX_PER_MM = 2.0             # a Shift + drag with the normal seen end on: this many px (x the UI scale) a mm, up = out
POINT_PICK_PX = 10.0        # a press within this of a point takes it (x the UI scale)
LINE_PICK_PX = 8.0          # else within this of a section / column line
VISIBLE_MM = 3.0            # a point this far behind the surface under the mouse is still taken
DRAG_START_PX = 3.0         # under this a press and release is a click
NORMAL_MIN_PX_MM = 0.2      # a normal under this many px a mm on screen is seen end on
MOVE_MAX_MM = 300.0
GUARD_PATH_STEPS = 64       # a move is checked this many steps along for the guard (`guard_path`)
SCALE_RANGE = (0.2, 5.0)
SYM_TOL_MM = 1.0            # a point and its twin's mirror closer than this are even
OFF_SCALP_SHOWN_MM = 50.0   # "off the scalp" shown within this of it
SHEET_LINE_POINTS = 5
SHEET_SECTIONS, SHEET_SECTIONS_SHORT, SHEET_SHORT_CM = 6, 4, 15.0
SHEET_FIRST_CM = 10.0       # the length a sheet has right after its line, before the drag down
LINE_MIN_CM = 2.0
LINE_STEP_CM = 0.25
LINE_SAMPLES = 24           # a section / column drawn as this many segments a span
SIDES = ("left to right", "right to left")   # the character's left is +x


# ------------------------------------------------------------------------------------------------ the grid
def grid_of(mesh: "shells.LoftMesh") -> tuple[np.ndarray | None, np.ndarray]:
    """(apex or None, sections (K, M, 3)) of a mesh, copies."""
    return (None if mesh.apex is None else mesh.apex.copy()), mesh.sections.copy()


def keys_of(apex, S) -> list[tuple[int, int]]:
    out = [APEX] if apex is not None else []
    return out + [(i, j) for i in range(S.shape[0]) for j in range(S.shape[1])]


def get(apex, S, k) -> np.ndarray:
    return np.asarray(apex, float) if tuple(k) == APEX else S[k[0], k[1]]


def put(apex, S, k, p) -> None:
    if tuple(k) == APEX:
        apex[:] = p
    else:
        S[k[0], k[1]] = p


def twin_col(j: int, M: int, closed: bool) -> int:
    """Column j's Mirror X twin: (M - j) mod M on a ring (column 0 at the back), M - 1 - j on a row."""
    return (M - j) % M if closed else M - 1 - j


def twin(k, M: int, closed: bool) -> tuple[int, int]:
    k = tuple(k)
    return APEX if k == APEX else (k[0], twin_col(k[1], M, closed))


def is_centre(k, M: int, closed: bool) -> bool:
    return twin(k, M, closed) == tuple(k)


def s_of(j, M: int, closed: bool) -> float:
    return j / M if closed else j / (M - 1)


def t_of(i, K: int, has_apex: bool) -> float:
    """The loft's t of section i (the apex is t = 0)."""
    total = K + (1 if has_apex else 0)
    return (i + (1 if has_apex else 0)) / (total - 1)


def st_of(mesh, k) -> tuple[float, float]:
    if tuple(k) == APEX:
        return 0.0, 0.0
    return s_of(k[1], mesh.M, mesh.closed), t_of(k[0], mesh.sections.shape[0], mesh.apex is not None)


def normals_at(mesh, keys) -> np.ndarray:
    """The loft's normal at grid points (the apex: its own)."""
    out = np.zeros((len(keys), 3))
    rest = [n for n, k in enumerate(keys) if tuple(k) != APEX]
    if rest:
        st = np.array([st_of(mesh, keys[n]) for n in rest])
        out[rest] = mesh._eval_normal(st[:, 0], st[:, 1])[1]
    for n, k in enumerate(keys):
        if tuple(k) == APEX:
            out[n] = mesh.N[0]
    return out


def mirror_vec(v) -> np.ndarray:
    return np.asarray(v, float) * np.array([-1.0, 1.0, 1.0])


def apply_moves(apex, S, closed: bool, moves: dict, mirror: bool) -> tuple[np.ndarray | None, np.ndarray]:
    """New (apex, S) with each key moved by its vector; Mirror X (relative, section 5): a twin not moved itself moves by
    the mirrored vector, a centre point (its own twin, the apex) keeps its x."""
    a = None if apex is None else np.array(apex, float)
    T = np.array(S, float)
    M = T.shape[1]
    todo = {tuple(k): np.asarray(v, float) for k, v in moves.items()}
    if mirror:
        for k, v in list(todo.items()):
            tw = twin(k, M, closed)
            if tw == k:
                todo[k] = v * np.array([0.0, 1.0, 1.0])
            elif tw not in todo:
                todo[tw] = mirror_vec(v)
    for k, v in todo.items():
        put(a, T, k, get(a, T, k) + v)
    return a, T


def guard(scalp: "shells.Scalp | None", X) -> tuple[np.ndarray, np.ndarray]:
    """Points held at the scalp + GUARD_MM where they lie over the scalp (the loft's rule: not past the hairline):
    (points, held (n,) bool)."""
    X = np.array(X, float).reshape(-1, 3)
    held = np.zeros(len(X), bool)
    if scalp is None or not len(X):
        return X, held
    for _ in range(3):
        f = scalp.nearest(X)
        h = scalp.height_mm(X, f)
        dist = np.linalg.norm(X - scalp.V[f], axis=1) * shells.mm_per_unit(scalp.cm)
        over = ~(scalp.border[f] & (np.abs(h) < 0.8 * dist))
        low = over & (h < shells.GUARD_MM - 1e-3)
        if not low.any():
            break
        X[low] += scalp.Nv[f[low]] * ((shells.GUARD_MM - h[low]) * shells.unit_per_mm(scalp.cm))[:, None]
        held |= low
    return X, held


def _under_guard(scalp, X) -> np.ndarray:
    """Points over the scalp (the guard's rule: not past the hairline) and lower than GUARD_MM: (n,) bool."""
    f = scalp.nearest(X)
    h = scalp.height_mm(X, f)
    dist = np.linalg.norm(X - scalp.V[f], axis=1) * shells.mm_per_unit(scalp.cm)
    return ~(scalp.border[f] & (np.abs(h) < 0.8 * dist)) & (h < shells.GUARD_MM - 1e-3)


def guard_path(scalp: "shells.Scalp | None", X0, X1, steps: int = GUARD_PATH_STEPS) -> tuple[np.ndarray, np.ndarray]:
    """Each point's move X0 -> X1 cut where it first goes under the guard over the scalp (the user's tryout,
    2026-12-12: a point pushed 8 cm in came out past the forehead's hairline, inside the head, where the guard by
    its rule holds nothing). A point that starts under it is left to `guard`. (points, cut (n,) bool)."""
    A = np.array(X0, float).reshape(-1, 3)
    B = np.array(X1, float).reshape(-1, 3)
    cut = np.zeros(len(B), bool)
    if scalp is None or not len(B):
        return B, cut
    t = np.linspace(0.0, 1.0, int(steps) + 1)
    ok0 = ~_under_guard(scalp, A)
    for i in np.where(ok0 & (np.linalg.norm(B - A, axis=1) > 0))[0]:
        P = A[i] + t[:, None] * (B[i] - A[i])
        bad = _under_guard(scalp, P)
        if not bad.any():
            continue
        k = int(np.argmax(bad))
        lo, hi = t[k - 1], t[k]
        for _ in range(24):                     # the last place along the move still over the guard
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if not _under_guard(scalp, (A[i] + mid * (B[i] - A[i]))[None])[0] else (lo, mid)
        B[i] = A[i] + lo * (B[i] - A[i])
        cut[i] = True
    return B, cut


def guarded_grid(scalp, apex, S, keys, start=None) -> tuple[np.ndarray | None, np.ndarray, bool]:
    """(apex, S) with the given keys held at the guard; True when one was. With `start` (apex0, S0), the grid the
    move started from, each key's move is first cut where it goes under the guard (`guard_path`)."""
    a = None if apex is None else np.array(apex, float)
    T = np.array(S, float)
    keys = [tuple(k) for k in keys]
    if scalp is None or not keys:
        return a, T, False
    X = np.array([get(a, T, k) for k in keys])
    cut = np.zeros(len(keys), bool)
    if start is not None:
        a0 = None if start[0] is None else np.asarray(start[0], float)
        X, cut = guard_path(scalp, [get(a0, np.asarray(start[1], float), k) for k in keys], X)
    X, held = guard(scalp, X)
    held = held | cut
    for k, p in zip(keys, X):
        put(a, T, k, p)
    return a, T, bool(held.any())


def line_keys(apex, S, line) -> list[tuple[int, int]]:
    """A line's points: ("section", i) every column of it; ("column", j) that column of every section (with the
    apex)."""
    kind, n = line
    if kind == "section":
        return [(n, j) for j in range(S.shape[1])]
    return ([APEX] if apex is not None else []) + [(i, n) for i in range(S.shape[0])]


def with_twins(keys, M: int, closed: bool) -> list[tuple[int, int]]:
    out = []
    for k in keys:
        for q in (tuple(k), twin(k, M, closed)):
            if q not in out:
                out.append(q)
    return out


# ------------------------------------------------------------------------------------------------ add / remove
def section_ts(mesh) -> np.ndarray:
    return np.array([t_of(i, mesh.sections.shape[0], mesh.apex is not None) for i in range(mesh.sections.shape[0])])


def add_section(mesh, t: float) -> tuple[np.ndarray | None, np.ndarray, int] | None:
    """A section at t, ON the current surface (every column's point there): (apex, S, its index), or None when t is
    not between two sections (past the last one)."""
    apex, S = grid_of(mesh)
    ts = section_ts(mesh)
    t = float(t)
    lo = 0.0 if apex is not None else ts[0]
    if not (lo < t < ts[-1]) or np.min(np.abs(ts - t)) < 1e-3:
        return None
    pos = int(np.searchsorted(ts, t))
    s = np.array([s_of(j, mesh.M, mesh.closed) for j in range(mesh.M)])
    row = mesh._eval(s, np.full(mesh.M, t))
    return apex, np.insert(S, pos, row, axis=0), pos


def _column_at(mesh, s: float) -> tuple[int, np.ndarray]:
    """Where a column at s goes among the columns, and its point in every section (on the surface)."""
    pts = mesh._eval(np.full(mesh.sections.shape[0], s), section_ts(mesh))
    if mesh.closed:
        pos = int(math.floor(s * mesh.M)) + 1
    else:
        pos = int(np.searchsorted([s_of(j, mesh.M, False) for j in range(mesh.M)], s))
    return pos, pts


def add_column(mesh, s: float, mirror: bool) -> tuple[np.ndarray | None, np.ndarray, list[int]] | None:
    """A column at s ON the surface (a point in every section), with Mirror X its twin column too (section 5, open
    point (c)): (apex, S, the new columns' indices), or None (on a column already, or past a row's end)."""
    apex, S = grid_of(mesh)
    M, closed = mesh.M, mesh.closed
    s = float(s) % 1.0 if closed else float(s)
    cols = np.array([s_of(j, M, closed) for j in range(M)])
    gap = 1.0 / M if closed else 1.0 / (M - 1)
    near = np.min(np.minimum(np.abs(cols - s), 1.0 - np.abs(cols - s)) if closed else np.abs(cols - s))
    if near < 0.08 * gap or (not closed and not 0.0 < s < 1.0):
        return None
    ss = [s]
    if mirror:
        tw = (1.0 - s) % 1.0 if closed else 1.0 - s
        d = min(abs(tw - s), 1.0 - abs(tw - s)) if closed else abs(tw - s)
        if d > 0.08 * gap:
            ss.append(tw)
    got = sorted((_column_at(mesh, x) for x in ss), key=lambda c: -c[0])
    for pos, pts in got:                                   # highest first: the lower index stays right
        S = np.insert(S, pos, pts, axis=1)
    new = sorted(pos for pos, _ in got)
    return apex, S, [p + n for n, p in enumerate(new)]


def remove_section(apex, S, i: int) -> np.ndarray | None:
    """Without section i, or None (a loft keeps 2 sections, the apex counting)."""
    if not 0 <= i < S.shape[0] or S.shape[0] - 1 + (1 if apex is not None else 0) < 2:
        return None
    return np.delete(S, i, axis=0)


def remove_column(S, j: int, closed: bool, mirror: bool) -> np.ndarray | None:
    """Without column j (and its twin with Mirror X), or None (4 columns at least on a ring, 3 on a row)."""
    M = S.shape[1]
    cols = {j, twin_col(j, M, closed)} if mirror else {j}
    if not 0 <= j < M or M - len(cols) < (4 if closed else 3):
        return None
    return np.delete(S, sorted(cols), axis=1)


def scale_keys(apex, S, keys, factor: float) -> dict:
    """Moves that scale these points about their centre."""
    P = np.array([get(apex, S, k) for k in keys])
    c = P.mean(0)
    return {tuple(k): (c + (p - c) * factor) - p for k, p in zip(keys, P)}


# ------------------------------------------------------------------------------------------------ Mirror X
def uneven(apex, S, closed: bool, tol_mm: float = SYM_TOL_MM, cm_per_unit: float = 100.0) -> int:
    """How many points differ from their twin's mirror (a centre point: from x = 0) by more than tol."""
    tol = tol_mm * shells.unit_per_mm(cm_per_unit)
    M = S.shape[1]
    n = 0
    for k in keys_of(apex, S):
        tw = twin(k, M, closed)
        p = get(apex, S, k)
        if np.linalg.norm(p - mirror_vec(get(apex, S, tw))) > tol:
            n += 1
    return n


def make_symmetric(apex, S, closed: bool, side: str) -> tuple[np.ndarray | None, np.ndarray]:
    """One side wins (section 5): "left to right" keeps the +x side (the character's left) and mirrors it onto the
    other; centre points and the apex go to x = 0."""
    if side not in SIDES:
        raise ValueError(f"make symmetric is {SIDES[0]} or {SIDES[1]}")
    sign = 1.0 if side == SIDES[0] else -1.0
    a = None if apex is None else np.array(apex, float)
    T = np.array(S, float)
    M = T.shape[1]
    if a is not None:
        a[0] = 0.0
    done = set()
    for j in range(M):
        tj = twin_col(j, M, closed)
        if j in done:
            continue
        done |= {j, tj}
        if tj == j:
            T[:, j, 0] = 0.0
            continue
        win, lose = (j, tj) if sign * T[:, j, 0].mean() >= sign * T[:, tj, 0].mean() else (tj, j)
        T[:, lose] = T[:, win] * np.array([-1.0, 1.0, 1.0])
    return a, T


# ------------------------------------------------------------------------------------------------ quick sheet
def line_points(stroke, cm_per_unit: float, n: int = SHEET_LINE_POINTS) -> np.ndarray | None:
    """A stroke across the scalp -> n points ON it, evenly by length (the first section), or None for a dab."""
    P = np.asarray([p for p in stroke if p is not None], float).reshape(-1, 3)
    if len(P) < 2:
        return None
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    if s[-1] * cm_per_unit < LINE_MIN_CM:
        return None
    u = np.linspace(0.0, s[-1], n)
    return np.stack([np.interp(u, s, P[:, c]) for c in range(3)], 1)


def sheet_sections(line, length_point, cm_per_unit: float) -> np.ndarray:
    """The quick sheet (section 3): the line as the first section, the last one the line moved to the length point
    (its middle there), flat between: 6 sections, 4 under SHEET_SHORT_CM (a fringe). (K, M, 3)."""
    L = np.asarray(line, float)
    d = np.asarray(length_point, float) - L[len(L) // 2]
    K = SHEET_SECTIONS_SHORT if np.linalg.norm(d) * cm_per_unit < SHEET_SHORT_CM else SHEET_SECTIONS
    return np.stack([L + d * k / (K - 1) for k in range(K)])


def first_length_point(line, cm_per_unit: float) -> np.ndarray:
    """Where a new sheet ends before its drag down: SHEET_FIRST_CM straight down from the line's middle."""
    L = np.asarray(line, float)
    return L[len(L) // 2] + np.array([0.0, -SHEET_FIRST_CM / cm_per_unit, 0.0])


# ------------------------------------------------------------------------------------------------ the screen
def project(M, X) -> tuple[np.ndarray, np.ndarray]:
    """Node space -> (px (n, 2), in front (n,))."""
    from tools.fx.grooming import points_view as pv
    s, w, _z = pv.project(np.atleast_2d(np.asarray(X, float)), M)
    return s, w > 0


def plane_point(M, anchor, mouse) -> np.ndarray:
    """The point under the mouse on the view plane through `anchor`."""
    from tools.fx.grooming import points_view as pv
    _s, _w, z = pv.project(np.atleast_2d(np.asarray(anchor, float)), M)
    return pv.unproject(np.atleast_2d(np.asarray(mouse, float)), z, M)[0]


def ray(M, mouse) -> tuple[np.ndarray, np.ndarray]:
    """The view ray under the mouse (origin, unit direction), from the near plane into the scene."""
    from tools.fx.grooming import points_view as pv
    m = np.atleast_2d(np.asarray(mouse, float))
    a = pv.unproject(m, np.array([-0.5]), M)[0]
    b = pv.unproject(m, np.array([0.5]), M)[0]
    d = b - a
    return a, d / max(np.linalg.norm(d), 1e-18)


def line_polys(mesh, apex, S, n: int = LINE_SAMPLES) -> list[tuple[tuple[str, int], np.ndarray]]:
    """The cage's lines on the loft built from (apex, S): every section and every column as polylines in node space."""
    m = mesh if (apex is None or np.allclose(apex, mesh.apex)) and np.array_equal(S, mesh.sections) else \
        shells.LoftMesh(S, mesh.closed, apex, centre=mesh.centre, cm_per_unit=mesh.cm, grid=(8, 8))
    K, Mc = S.shape[:2]
    out = []
    spans = Mc if m.closed else Mc - 1
    s = np.linspace(0.0, 1.0, spans * n + 1)
    for i in range(K):
        out.append((("section", i), m._eval(s, np.full(len(s), t_of(i, K, apex is not None)))))
    t = np.linspace(0.0, 1.0, (K + (1 if apex is not None else 0) - 1) * n + 1)
    for j in range(Mc):
        out.append((("column", j), m._eval(np.full(len(t), s_of(j, Mc, m.closed)), t)))
    return out


PART_LIFT_MM = 2.0


def part_polyline(mesh, points, lift_mm: float = PART_LIFT_MM) -> np.ndarray:
    """A part (or a stroke on the skin) as drawn: each point carried out to the shell and lift_mm over it, so it shows
    above the fill (the D2 rule, lead 105)."""
    X = np.asarray(points, float).reshape(-1, 3)
    if not len(X):
        return X
    s, t, _h, _off = mesh.coords(X)
    return mesh.point(s, t, np.full(len(X), float(lift_mm)))


# ------------------------------------------------------------------------------------------------ texts
def section_name(k, closed: bool) -> str:
    if tuple(k) == APEX:
        return "the apex"
    return f"ring {k[0] + 1}" if closed else f"row {k[0] + 1}"


def direction(p, centre) -> str:
    """Where a point lies round the head (the character's left is +x, front +z)."""
    d = np.asarray(p, float) - np.asarray(centre, float)
    a = math.degrees(math.atan2(d[0], d[2]))            # 0 front, 90 left
    names = ["front", "front left", "left", "back left", "back", "back right", "right", "front right"]
    return names[int(round(a / 45.0)) % 8]


def point_name(mesh, k) -> str:
    if tuple(k) == APEX:
        return "the apex"
    if mesh.closed:
        return f"{section_name(k, True)}, {direction(get(mesh.apex, mesh.sections, k), mesh.centre)}"
    return f"{section_name(k, False)}, point {k[1] + 1} of {mesh.M}"


def line_name(line, closed: bool) -> str:
    kind, n = line
    if kind == "section":
        return f"ring {n + 1}" if closed else f"row {n + 1}"
    return f"column {n + 1}"


def off_scalp_mm(scalp, p) -> float | None:
    if scalp is None:
        return None
    return float(scalp.height_mm(np.atleast_2d(np.asarray(p, float)))[0])


def off_text(h: float | None) -> str:
    if h is None or abs(h) > OFF_SCALP_SHOWN_MM:
        return ""
    if h <= shells.GUARD_MM + 0.05:
        return f"at the scalp, {shells.GUARD_MM:g} mm"
    return f"{h:.0f} mm off the scalp"


def normal_text(mm: float, h: float | None, held: bool) -> str:
    if held:
        return f"{mm:+.0f} mm, at the scalp, {shells.GUARD_MM:g} mm"
    rest = off_text(h)
    return f"{mm:+.0f} mm" + (f", {rest}" if rest else "")


def free_text(v, h: float | None, held: bool, cm_per_unit: float) -> str:
    """A plain drag's readout: the point's height over the scalp in mm first, then its move ("14 mm off the scalp;
    down 0.9 cm")."""
    first = f"at the scalp, {shells.GUARD_MM:g} mm" if held else off_text(h)
    return "; ".join(t for t in (first, axes_text(v, cm_per_unit)) if t)


def axes_text(v, cm_per_unit: float) -> str:
    """A plain drag's move in the head's axes (open point (h)): "down 9.3 cm, forward 0.7 cm", largest first."""
    v = np.asarray(v, float) * cm_per_unit
    words = (("left", "right"), ("up", "down"), ("forward", "back"))
    parts = [(abs(c), f"{w[0] if c > 0 else w[1]} {abs(c):.1f} cm") for c, w in zip(v, words) if abs(c) >= 0.05]
    return ", ".join(t for _a, t in sorted(parts, reverse=True)) or "no move"


def grid_text(K: int, M: int, closed: bool, apex: bool) -> str:
    sec = ("ring" if closed else "row") + ("s" if K != 1 else "")
    return f"{K} {sec}, {M} points" + (" and the apex" if apex else "")


def mirror_text(sh, apex, S, cm_per_unit: float) -> str:
    if not sh.mirror:
        return "off"
    n = uneven(apex, S, sh.closed, cm_per_unit=cm_per_unit)
    return "on" if n == 0 else f"on, uneven: {n} points differ"


def loft_properties(sh, mesh, picks, cm_per_unit: float, data=None) -> list[tuple[str, str]]:
    """Properties of the picked shell and its picked points (section 6), label / value rows, no "·" joins."""
    apex, S = grid_of(mesh)
    rows = [("Shell", "cap" if sh.start == "cap" else "sheet"),
            ("Grid", grid_text(S.shape[0], S.shape[1], mesh.closed, apex is not None)),
            ("Mirror X", mirror_text(sh, apex, S, cm_per_unit))]
    picks = [tuple(k) for k in picks or ()]
    if len(picks) == 1:
        k = picks[0]
        p = get(apex, S, k)
        rows.append(("Picked", point_name(mesh, k)))
        h = off_scalp_mm(mesh.scalp, p)
        if h is not None:
            rows.append(("Off the scalp", f"{h:.0f} mm"))
        if sh.mirror:
            tw = twin(k, S.shape[1], mesh.closed)
            rows.append(("Twin", "itself (the centre)" if tw == k else point_name(mesh, tw)))
    elif picks:
        rows.append(("Picked", f"{len(picks)} points"))
    if sh.part:
        rows += [("Part", f"{cap_tool.part_length_cm(sh.part, cm_per_unit):.1f} cm long"),
                 ("Part width", f"{sh.part['width_cm']:g} cm"), ("Part depth", f"{sh.part['depth'] * 100:.0f} %"),
                 ("Fade at", "none" if not sh.part.get("fade_mm") else f"{sh.part['fade_mm']:g} mm")]
    else:
        rows.append(("Part", "none"))
    if data is not None:
        rows.append(("Locks", cap_tool.lock_count_text(len(data.shell_locks(sh.id)))))
    return rows


HUD_TITLE = "MONO Grooming"
ICON = "SOP_sphere"


def hud_template(mode: str) -> dict:
    """The viewport's hint box while the Shell tool is on. `mode`: "new_cap", "new_sheet", "length", "part", "edit"."""
    esc = {"id": "esc", "label": "Done", "key": "enter / esc"}
    if mode == "new_cap":
        rows = [{"id": "new", "label": "New cap: click its crown on the scalp", "key": "LMB"}]
    elif mode == "new_sheet":
        rows = [{"id": "new", "label": "New sheet: drag across the scalp for its line", "key": "LMB drag"}]
    elif mode == "length":
        rows = [{"id": "shell", "label": "Shell", "value": ""},
                {"id": "length", "label": "Length: drag down to where it ends", "key": "LMB drag"}]
    elif mode == "part":
        rows = [{"id": "shell", "label": "Shell", "value": ""}, {"id": "part", "label": "Part", "value": ""},
                {"type": "divider"},
                {"id": "draw", "label": "Draw the part along the scalp", "key": "LMB drag"},
                {"id": "off", "label": "Part off", "key": "P"}]
    else:
        rows = [{"id": "shell", "label": "Shell", "value": ""}, {"id": "pick", "label": "Point", "value": ""},
                {"type": "divider"},
                {"id": "drag", "label": "Move a point or a line with the mouse", "key": "LMB drag"},
                {"id": "push", "label": "Out / in along the normals", "key": "Shift drag"},
                {"id": "add", "label": "Add a ring or a point", "key": "Ctrl click"},
                {"id": "scale", "label": "Scale a ring", "key": "Ctrl drag"},
                {"id": "del", "label": "Remove the point or ring under the mouse", "key": "Del"},
                {"id": "p", "label": "Part: the next drag", "key": "P"}]
    return {"title": HUD_TITLE, "desc": "Shell", "icon": ICON, "rows": rows + [{"type": "divider"}, esc]}


def prompt_text(mode: str) -> str:
    return {
        "new_cap": "MONO Grooming: Shell. Click the crown of the new cap on the scalp; Esc ends",
        "new_sheet": "MONO Grooming: Shell. Drag across the scalp where the sheet starts; Esc ends",
        "length": "MONO Grooming: Shell. Drag down to where the sheet ends; Enter or Esc keeps it as it is",
        "part": "MONO Grooming: Shell, part. Drag along the scalp where the hair parts; P or Esc: part off",
    }.get(mode, "MONO Grooming: Shell. Drag a point or a line to move it with the mouse (orbit for depth), Shift +"
                " drag out or in, Ctrl + click to add a ring or a point, Del removes, P: part; Enter or Esc when done")


# ------------------------------------------------------------------------------------------------ the session
class LoftSession:
    """The Shell tool's gestures, Houdini-free (section 4). Every call takes the picked shell (`model.Shell` or
    None), its mesh (`shells.LoftMesh` or None) and the viewport's matrix M (node space -> px; y up, as Houdini's
    mouse); `skin` is the scalp point under the mouse or None.

      no shell, start "cap":    click on the scalp = a new cap ("add_cap");
      no shell, start "sheet":  drag across the scalp = a new sheet ("add_sheet"), then drag down = its length
                                ("set_sheet_length"); "sheet_from" starts the length step from a picked section;
      a shell:                  click a point / a line = pick it (Shift: add / take), empty space = drop the pick;
                                drag = the pressed point under the cursor on the view plane; Shift + drag = out /
                                in along each point's normal;
                                Ctrl + drag a line = scale it; Ctrl + click a ring = a column there, elsewhere on the
                                surface = a section there; Del = remove the hovered point's column or the hovered
                                line; P = the next drag on the scalp is the part; Enter / Esc = done."""

    def __init__(self, cm_per_unit: float, ui_scale: float = 1.0, start: str = "") -> None:
        self.cm = float(cm_per_unit)
        self.scale = float(ui_scale)
        self.start = start                      # "cap" / "sheet": the next gesture makes one
        self.drag: dict | None = None
        self.part_mode = False
        self.hover: tuple | None = None         # ("point", key) / ("line", line)
        self.preview: tuple | None = None       # (apex, S) while a drag moves points
        self.length_for: int | None = None      # a new sheet waiting for its drag down
        self.picks: list[tuple[int, int]] = []
        self.readout = ""

    @staticmethod
    def _act(write=None, message: str = "", exit: bool = False) -> dict:
        return {"write": write, "message": message, "exit": exit}

    def after_write(self, name: str, result) -> None:
        """What the state tells the session once a write is done: a new sheet waits for its drag down."""
        if name == "add_sheet":
            sid = result.get("id") if isinstance(result, dict) else result
            self.length_for = sid
            self.start = ""
        elif name == "add_cap":
            self.start = ""
        if name in ("add_cap", "add_sheet"):
            self.picks = []

    # ---- what is drawn now
    def grid_now(self, mesh) -> tuple[np.ndarray | None, np.ndarray]:
        return self.preview if self.preview is not None else grid_of(mesh)

    def mode(self, shell) -> str:
        if self.length_for is not None:
            return "length"
        if shell is None:
            return "new_sheet" if self.start == "sheet" else "new_cap"
        return "part" if self.part_mode else "edit"

    # ---- picking on screen
    def target(self, mesh, M, mouse) -> tuple | None:
        """What a press at `mouse` takes: ("point", key), ("line", line) or None (section 4's order). Only what is
        not behind the shell's own surface under the mouse counts (a ring's back half lies under its front)."""
        if mesh is None:
            return None
        apex, S = grid_of(mesh)
        m = np.asarray(mouse, float)
        o, dvec = ray(M, m)
        hit = mesh.hit(o, dvec, 0.0)
        far = np.inf if hit is None else float((hit[0] - o) @ dvec) + VISIBLE_MM * shells.unit_per_mm(self.cm)

        def seen(X):
            return ((np.asarray(X) - o) @ dvec) <= far

        keys = keys_of(apex, S)
        X = np.array([get(apex, S, k) for k in keys])
        pxs, ok = project(M, X)
        d = np.where(ok & seen(X), np.linalg.norm(pxs - m, axis=1), np.inf)
        n = int(np.argmin(d))
        if d[n] <= POINT_PICK_PX * self.scale:
            return ("point", keys[n])
        best = None
        for line, poly in line_polys(mesh, apex, S):
            sp, okp = project(M, poly)
            dist = np.where(okp & seen(poly), np.linalg.norm(sp - m, axis=1), np.inf).min()
            if dist <= LINE_PICK_PX * self.scale and (best is None or dist < best[0]):
                best = (dist, line)
        return None if best is None else ("line", best[1])

    def hover_at(self, shell, mesh, M, mouse) -> str:
        self.hover = self.target(mesh, M, mouse) if shell is not None and not self.part_mode else None
        if self.hover is None:
            return ""
        if self.hover[0] == "point":
            k = self.hover[1]
            apex, S = grid_of(mesh)
            rest = off_text(off_scalp_mm(mesh.scalp, get(apex, S, k)))
            return point_name(mesh, k) + (f", {rest}" if rest else "")
        return line_name(self.hover[1], mesh.closed)

    # ---- the mouse
    def press(self, shell, mesh, M, mouse, skin, shift: bool = False, ctrl: bool = False) -> dict:
        m = (float(mouse[0]), float(mouse[1]))
        if self.length_for is not None:
            line = self.drag_line_anchor(shell, mesh)
            self.drag = {"kind": "length", "m0": m, "anchor": line, "point": None}
            return self._act()
        if shell is None:
            if self.start == "sheet":
                if skin is None:
                    return self._act(message="Start the sheet's line on the scalp")
                self.drag = {"kind": "line", "stroke": [list(map(float, skin))], "m0": m}
                return self._act()
            if skin is None:
                return self._act(message="Click the crown of the new cap on the scalp")
            return self._act(("add_cap", {"crown": [float(c) for c in skin]}))
        if self.part_mode:
            if skin is None:
                return self._act(message="Start the part on the scalp")
            self.drag = {"kind": "part", "stroke": [list(map(float, skin))], "m0": m}
            return self._act()
        tgt = self.target(mesh, M, m)
        self.drag = {"kind": "press", "m0": m, "target": tgt, "shift": bool(shift), "ctrl": bool(ctrl),
                     "moved": False}
        return self._act()

    def drag_line_anchor(self, shell, mesh):
        return None if mesh is None else mesh.sections[0]

    def _moving_keys(self, mesh, tgt) -> list[tuple[int, int]]:
        apex, S = grid_of(mesh)
        if tgt is None:
            return []
        if tgt[0] == "point":
            k = tuple(tgt[1])
            return list(self.picks) if k in self.picks else [k]
        keys = line_keys(apex, S, tgt[1])
        return list(self.picks) if set(keys) <= set(self.picks) and len(self.picks) > len(keys) else keys

    def _begin(self, shell, mesh, M) -> None:
        d = self.drag
        tgt = d["target"]
        apex, S = grid_of(mesh)
        keys = self._moving_keys(mesh, tgt)
        d["keys"] = keys
        d["grid0"] = (apex, S)
        if d["ctrl"]:
            d["kind"] = "scale" if tgt is not None and tgt[0] == "line" else "none"
            if d["kind"] == "scale":
                P = np.array([get(apex, S, k) for k in keys])
                d["c2d"] = project(M, P.mean(0))[0][0]
            return
        if not keys:
            d["kind"] = "none"
            return
        anchor_key = tuple(tgt[1]) if tgt[0] == "point" else keys[len(keys) // 2]
        d["anchor"] = get(apex, S, anchor_key)
        if not d["shift"]:
            d["kind"] = "free"              # a point goes under the cursor; a line keeps the spot pressed under it
            d["p0"] = d["anchor"] if tgt[0] == "point" else plane_point(M, d["anchor"], d["m0"])
            return
        d["kind"] = "normal"
        d["normals"] = normals_at(mesh, keys)
        n = d["normals"][keys.index(anchor_key)]
        s2, ok = project(M, np.stack([d["anchor"], d["anchor"] + n * shells.unit_per_mm(self.cm)]))
        g = s2[1] - s2[0]
        d["g"] = g if ok.all() and float(g @ g) >= NORMAL_MIN_PX_MM ** 2 else None

    def normal_mm(self, d, mouse) -> float:
        dm = np.asarray(mouse, float) - np.asarray(d["m0"], float)
        if d.get("g") is not None:
            g = d["g"]
            mm = float(dm @ g) / float(g @ g)
        else:
            mm = float(dm[1]) / (PX_PER_MM * max(self.scale, 1e-6))
        return float(max(-MOVE_MAX_MM, min(MOVE_MAX_MM, round(mm * 2) / 2)))

    def move(self, shell, mesh, M, mouse, skin) -> dict:
        d = self.drag
        if d is None:
            return self._act()
        m = (float(mouse[0]), float(mouse[1]))
        if d["kind"] in ("part", "line"):
            if skin is not None:
                last = np.asarray(d["stroke"][-1])
                step = cap_tool.PART_STEP_CM / 4 if d["kind"] == "part" else LINE_STEP_CM
                if np.linalg.norm(np.asarray(skin) - last) * self.cm >= step:
                    d["stroke"].append(list(map(float, skin)))
            return self._act()
        if d["kind"] == "length":
            if d["anchor"] is not None:
                mid = d["anchor"][len(d["anchor"]) // 2]
                d["point"] = plane_point(M, mid, m)
                drop = (mid - d["point"]) * self.cm
                self.readout = f"{float(np.linalg.norm(drop)):.1f} cm long"
            return self._act(message=self.readout)
        if d["kind"] == "press":
            if np.linalg.norm(np.subtract(m, d["m0"])) < DRAG_START_PX * self.scale:
                return self._act()
            if mesh is None:
                d["kind"] = "none"
                return self._act()
            d["moved"] = True
            self._begin(shell, mesh, M)
        apex0, S0 = d["grid0"] if "grid0" in d else (None, None)
        if d["kind"] == "normal":
            mm = self.normal_mm(d, m)
            moves = {k: n * mm * shells.unit_per_mm(self.cm) for k, n in zip(d["keys"], d["normals"])}
        elif d["kind"] == "free":
            v = plane_point(M, d["anchor"], m) - d["p0"]
            moves = {k: v for k in d["keys"]}
        elif d["kind"] == "scale":
            c = np.asarray(d["c2d"], float)
            r0 = max(np.linalg.norm(np.asarray(d["m0"]) - c), 1.0)
            f = float(min(SCALE_RANGE[1], max(SCALE_RANGE[0], np.linalg.norm(np.asarray(m) - c) / r0)))
            d["factor"] = f
            moves = scale_keys(apex0, S0, d["keys"], f)
        else:
            return self._act()
        apex, S = apply_moves(apex0, S0, mesh.closed, moves, bool(shell.mirror))
        moved = with_twins(d["keys"], S.shape[1], mesh.closed) if shell.mirror else d["keys"]
        apex, S, held = guarded_grid(mesh.scalp, apex, S, moved, start=(apex0, S0))
        self.preview = (apex, S)
        d["held"] = held
        k0 = d["keys"][0]
        if d["kind"] == "normal":
            self.readout = normal_text(mm, off_scalp_mm(mesh.scalp, get(apex, S, k0)), held)
        elif d["kind"] == "free":
            p = get(apex, S, k0)
            self.readout = free_text(p - get(apex0, S0, k0), off_scalp_mm(mesh.scalp, p), held, self.cm)
        else:
            self.readout = f"x {d['factor']:.2f}"
        return self._act(message=self.readout)

    def release(self, shell, mesh, M, mouse=None, skin=None) -> dict:
        d, self.drag = self.drag, None
        preview, self.preview = self.preview, None
        if d is None:
            return self._act()
        kind = d["kind"]
        if kind == "part":
            self.part_mode = False
            if len(d["stroke"]) < cap_tool.PART_POINTS_MIN or shell is None:
                return self._act(message="Drag along the scalp for the part")
            return self._act(("set_part_stroke", {"shell_id": shell.id, "stroke": d["stroke"]}))
        if kind == "line":
            line = line_points(d["stroke"], self.cm)
            if line is None:
                return self._act(message=f"Drag at least {LINE_MIN_CM:g} cm across the scalp for the sheet's line")
            return self._act(("add_sheet", {"line": line.tolist()}))
        if kind == "length":
            sid, self.length_for = self.length_for, None
            if d.get("point") is None or sid is None:
                return self._act(message="Sheet length kept")
            return self._act(("set_sheet_length", {"shell_id": sid, "length_point": list(map(float, d["point"]))}))
        if kind == "press":                                  # a click
            return self._click(shell, mesh, M, d)
        if kind in ("normal", "free", "scale") and preview is not None and shell is not None:
            apex, S = preview
            a0, S0 = d["grid0"]
            if np.allclose(S, S0) and (apex is None or np.allclose(apex, a0)):
                return self._act()
            n = len(with_twins(d["keys"], S.shape[1], mesh.closed) if shell.mirror else d["keys"])
            step = "scale" if kind == "scale" else "move"
            what = (f"{line_name(d['target'][1], mesh.closed)} x {d['factor']:.2f}" if kind == "scale"
                    else f"{n} point" + ("s" if n != 1 else ""))
            return self._act(("set_loft", {"shell_id": shell.id, "sections": S.tolist(),
                                           "apex": None if apex is None else apex.tolist(), "step": step,
                                           "what": what}), message=self.readout)
        return self._act()

    def _click(self, shell, mesh, M, d) -> dict:
        tgt = d["target"]
        if d["ctrl"]:
            return self._add(shell, mesh, M, d["m0"], tgt)
        if tgt is None:
            self.picks = []
            return self._act(message="Pick dropped")
        apex, S = grid_of(mesh)
        keys = [tuple(tgt[1])] if tgt[0] == "point" else line_keys(apex, S, tgt[1])
        if d["shift"]:
            if all(k in self.picks for k in keys):
                self.picks = [k for k in self.picks if k not in keys]
            else:
                self.picks += [k for k in keys if k not in self.picks]
        else:
            self.picks = keys
        name = point_name(mesh, keys[0]) if tgt[0] == "point" else line_name(tgt[1], mesh.closed)
        return self._act(message=f"{len(self.picks)} picked" if d["shift"] else f"Picked {name}")

    def _add(self, shell, mesh, M, mouse, tgt) -> dict:
        if shell is None or mesh is None:
            return self._act()
        o, dvec = ray(M, mouse)
        hit = mesh.hit(o, dvec, 0.0)
        if hit is None:
            return self._act(message="Ctrl + click on the shell to add a ring or a point")
        _pos, s, t = hit
        on_section = tgt is not None and tgt[0] == "line" and tgt[1][0] == "section"
        if on_section:
            got = add_column(mesh, s, bool(shell.mirror))
            if got is None:
                return self._act(message="A point is there already")
            apex, S, cols = got
            self.picks = []
            return self._act(("set_loft", {"shell_id": shell.id, "sections": S.tolist(),
                                           "apex": None if apex is None else apex.tolist(), "step": "add_point",
                                           "what": f"column {cols[0] + 1}"}))
        got = add_section(mesh, t)
        if got is None:
            return self._act(message="Ctrl + click between two rings to add one")
        apex, S, pos = got
        self.picks = []
        return self._act(("set_loft", {"shell_id": shell.id, "sections": S.tolist(),
                                       "apex": None if apex is None else apex.tolist(), "step": "add_ring",
                                       "what": line_name(("section", pos), mesh.closed)}))

    # ---- keys
    def key(self, shell, mesh, name: str) -> dict | None:
        """A key (lower case, "enter", "esc", "delete"); None = not the Shell tool's."""
        if name in ("enter", "esc"):
            if self.drag is not None:
                self.drag, self.preview = None, None
                return self._act(message="Drag cancelled")
            if self.part_mode:
                self.part_mode = False
                return self._act(message="Part: off")
            if self.length_for is not None:
                self.length_for = None
                return self._act(message="Sheet length kept")
            return self._act(exit=True)
        if shell is None or mesh is None:
            return None
        if name == "p":
            self.part_mode = not self.part_mode
            return self._act(message="Part: drag along the scalp where the hair parts" if self.part_mode
                             else "Part: off")
        if name in ("delete", "backspace") and self.hover is not None:
            apex, S = grid_of(mesh)
            kind, what = self.hover
            if kind == "point":
                if tuple(what) == APEX:
                    return self._act(message="The apex stays: remove a ring or a point instead")
                new = remove_column(S, what[1], mesh.closed, bool(shell.mirror))
                if new is None:
                    return self._act(message=f"A {'ring keeps 4' if mesh.closed else 'row keeps 3'} points at least")
                step, label = "remove_point", f"column {what[1] + 1}"
            elif what[0] == "section":
                new = remove_section(apex, S, what[1])
                if new is None:
                    return self._act(message="A shell keeps 2 rings at least (the apex counts)")
                step, label = "remove_ring", line_name(what, mesh.closed)
            else:
                new = remove_column(S, what[1], mesh.closed, bool(shell.mirror))
                if new is None:
                    return self._act(message=f"A {'ring keeps 4' if mesh.closed else 'row keeps 3'} points at least")
                step, label = "remove_point", line_name(what, mesh.closed)
            self.hover, self.picks = None, []
            return self._act(("set_loft", {"shell_id": shell.id, "sections": new.tolist(),
                                           "apex": None if apex is None else apex.tolist(), "step": step,
                                           "what": label}))
        return None


__all__ = [
    "APEX", "PX_PER_MM", "POINT_PICK_PX", "LINE_PICK_PX", "SIDES", "grid_of", "keys_of", "twin", "twin_col",
    "is_centre", "normals_at", "apply_moves", "guard", "guard_path", "add_section", "add_column", "remove_section",
    "remove_column", "scale_keys", "uneven", "make_symmetric", "line_points", "sheet_sections", "first_length_point",
    "project", "plane_point", "ray", "line_polys", "point_name", "line_name", "axes_text", "free_text",
    "normal_text", "off_text",
    "grid_text", "mirror_text", "loft_properties", "hud_template", "prompt_text", "LoftSession",
    "part_polyline", "get", "section_ts",
]
