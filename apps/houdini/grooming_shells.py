"""Hair shells (docs/plans/grooming_hair_shell_draw.md), the adapter's part: read and write `groom_data.shells` on a
MONO Grooming node, build a shell's mesh over the node's rest scalp, each write ONE undo step (`config.UNDO_SHELL`).
`grooming_adapter` re-exports the public functions. Positions are in the node's space (rest), as the locks' curves;
the node's `unit_cm` turns them into cm.

The HDA reads no shell: a shell write stores `groom_data` and marks no lock for the split, so no hair regrows.
"""
from __future__ import annotations

import math
from typing import Any

try:
    import hou
except ImportError:
    hou = None  # type: ignore[assignment]

from tools.fx.grooming import cap_tool, config, loft_tool, model, shells

KEEP = object()
_SCALP: dict = {}       # node session id -> (IN_SCALP cook count, P, T)
_MESH: dict = {}        # (node session id, scalp key, record text) -> mesh


def _ga():
    from apps.houdini import grooming_adapter
    return grooming_adapter


def _np():
    import numpy as np
    return np


# ------------------------------------------------------------------------------------------------ reading
def scalp_mesh(node):
    """The rest scalp (IN_SCALP) as numpy (points (V, 3), triangles (F, 3)) in the node's space; kept while it has not
    cooked again."""
    np = _np()
    ga = _ga()
    inner = ga._inner(node, "IN_SCALP")
    geo = ga._cooked(node, "IN_SCALP")
    key = (inner.sessionId(), inner.cookCount())
    got = _SCALP.get(node.sessionId())
    if got is None or got[0] != key:
        from apps.houdini import grooming_masks
        from tools.fx.grooming import points_view as pv
        P = np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(np.float64)
        n = geo.intrinsicValue("primitivecount")
        vprim, vpoint = grooming_masks._vertex_tables(geo)
        order = np.argsort(vprim, kind="stable")
        T, _poly = pv.triangulate(np.bincount(vprim, minlength=n), vpoint[order])
        got = (key, P, T)
        _SCALP[node.sessionId()] = got
    return got[1], got[2]


def unit_cm(node) -> float:
    return _ga()._unit(node)


def shells_of(node) -> list[model.Shell]:
    return list(_ga().read_data(node).shells)


def mesh(node, shell_id: int, data: model.GroomData | None = None) -> "shells.LoftMesh":
    """The mesh of a shell, a `shells.LoftMesh` (schema 17: every shell is a loft; a seeded cap is built by the quick
    cap over the rest scalp, a seeded sheet sampled 6 x 5), kept by the record and the scalp's state."""
    import json
    from dataclasses import asdict
    data = data or _ga().read_data(node)
    sh = data.shell(int(shell_id))
    if sh is None:
        raise KeyError(f"no shell {shell_id}")
    P, T = scalp_mesh(node)
    scalp_key = _SCALP[node.sessionId()][0]
    rec = json.dumps(asdict(sh), sort_keys=True)
    key = (node.sessionId(), scalp_key, rec)
    got = _MESH.get(key)
    if got is None:
        if len(_MESH) > 32:
            _MESH.clear()
        got = shells.build(sh, P, T, centre=_centre(P), cm_per_unit=unit_cm(node))
        _MESH[key] = got
    return got


shell_mesh = mesh        # the panel's name for it (Properties, the strip)


def _centre(P):
    """A point inside the head: the scalp's centre moved down by a third of its height (the scalp is a dome)."""
    np = _np()
    c = P.mean(0)
    span = P.max(0) - P.min(0)
    return c - np.array([0.0, span[1] / 3.0, 0.0])


def hairline_cm(node, crown) -> float:
    """The crown to the hairline, cm: the median distance of the scalp's border points."""
    P, T = scalp_mesh(node)
    cap = shells.CapMesh(crown, [[0.0, 0.0]], P, T, centre=_centre(P), cm_per_unit=unit_cm(node))
    return cap.hairline_distance_cm()


# ------------------------------------------------------------------------------------------------ checks
def _point(p, what: str) -> list[float]:
    try:
        v = [float(c) for c in p]
    except (TypeError, ValueError):
        raise ValueError(f"{what} is not a point") from None
    if len(v) != 3 or not all(math.isfinite(c) for c in v):
        raise ValueError(f"{what} is not a point")
    return v


def _on_skin(node, p) -> list[float]:
    snap, _normal = _ga()._skin_snap(node)
    q = snap(p)
    if math.dist(q, p) * unit_cm(node) > config.STROKE_SKIN_MAX_CM:
        raise ValueError(f"the point is {math.dist(q, p) * unit_cm(node):.1f} cm off the scalp")
    return [float(c) for c in q]


def _shell(data: model.GroomData, shell_id) -> model.Shell:
    sh = data.shell(int(shell_id))
    if sh is None:
        raise KeyError(f"no shell {shell_id}")
    return sh


def _cap(data, shell_id) -> model.Shell:
    sh = _shell(data, shell_id)
    if not sh.is_seeded_cap:
        raise ValueError(f"{sh.name} is not a cap the Cap tool edits")
    return sh


def _write(node, data: model.GroomData, step: str, what: str = "") -> None:
    _ga().write_data(node, data, config.UNDO_SHELL[step] + (f": {what}" if what else ""))


# ------------------------------------------------------------------------------------------------ writing
def add_cap(node, crown, keys=None, name: str = "", seeded: bool = False) -> dict:
    """A new cap with its crown on the scalp (snapped there): the quick cap (section 3), the apex and 4 rings x 10
    points on a smooth dome over the head (`shells.dome_cap_sections`, the user 2026-12-12: no longer the scalp lifted
    by profile keys; `keys` are kept for a seeded cap only), stored as points the Shell tool moves. `seeded` keeps the
    crown and keys instead (the D2 Cap tool's record, `set_cap` edits it). ONE undo step "Add cap". Returns {id, name, keys, message}."""
    crown = _on_skin(node, _point(crown, "the crown"))
    if keys is None:
        keys = cap_tool.new_cap_keys(hairline_cm(node, crown))
    why = cap_tool.keys_problem(keys)
    if why:
        raise ValueError(why)
    data = _ga().read_data(node)
    mirror = shells.mirror_on([crown], unit_cm(node))
    if seeded:
        sh = data.add_cap(crown, keys, name, mirror=mirror)
    else:
        P, T = scalp_mesh(node)
        scalp = shells.Scalp.of(P, T, _centre(P), unit_cm(node))
        apex, secs = shells.dome_cap_sections(crown, scalp)
        sh = data.add_loft(secs.tolist(), True, apex.tolist(), "cap", name, mirror=mirror)
    _write(node, data, "add_cap", sh.name)
    cap_tool.VIEW.picked = sh.id
    return {"id": sh.id, "name": sh.name, "keys": [list(k) for k in keys],
            "message": f"{sh.name} added: drag a point or a ring to move it, Shift + drag out or in, P for"
                                                     " a part, Enter when done"}


def set_cap(node, shell_id: int, crown=None, keys=None, part: Any = KEEP, step: str = "keys", what: str = "") -> dict:
    """Change a cap: its crown (snapped onto the scalp), its keys, its part (None removes it). ONE undo step
    (config.UNDO_SHELL[step]: "crown", "keys", "part"). Nothing that differs: no step. Returns {id, changed, message}."""
    data = _ga().read_data(node)
    sh = _cap(data, shell_id)
    before = (list(sh.crown), [list(k) for k in sh.keys], sh.part)
    if crown is not None:
        sh.crown = _on_skin(node, _point(crown, "the crown"))
    if keys is not None:
        why = cap_tool.keys_problem(keys)
        if why:
            raise ValueError(why)
        sh.keys = [[float(r), float(h)] for r, h in sorted(keys)]
    if part is not KEEP:
        sh.part = _clean_part(part, node)
    if (list(sh.crown), [list(k) for k in sh.keys], sh.part) == before:
        return {"id": sh.id, "changed": False, "message": "nothing changed"}
    _write(node, data, step, what or sh.name)
    return {"id": sh.id, "changed": True, "message": f"{sh.name}: {_said(step, sh, what)}"}


def _said(step: str, sh, what: str) -> str:
    return {"crown": "crown moved", "keys": what or "profile changed", "part": "part " + ("set" if sh.part else "removed")
            }.get(step, "changed")


def _clean_part(part, node) -> dict | None:
    if part is None:
        return None
    if not isinstance(part, dict):
        raise ValueError("a part is points, width, depth and fade")
    pts = [_point(p, "a part point") for p in part.get("points") or ()]
    if len(pts) < cap_tool.PART_POINTS_MIN:
        raise ValueError("a part needs a stroke of 2 points or more")
    width = float(part.get("width_cm", cap_tool.PART_WIDTH_CM))
    depth = float(part.get("depth", cap_tool.PART_DEPTH))
    fade = float(part.get("fade_mm", cap_tool.PART_FADE_MM))
    lo, hi = config.SHELL_PART_WIDTH_CM
    if not (math.isfinite(width) and lo <= width <= hi):
        raise ValueError(f"part width is {lo:g} to {hi:g} cm")
    if not (math.isfinite(depth) and 0.0 <= depth <= 1.0):
        raise ValueError("part depth is 0 to 100 %")
    if not (math.isfinite(fade) and 0.0 <= fade <= shells.LOFT_RANGE_MM[1]):
        raise ValueError(f"fade is 0 (none) to {shells.LOFT_RANGE_MM[1]:g} mm")
    return {"points": pts, "width_cm": width, "depth": depth, "fade_mm": fade}


def set_part_stroke(node, shell_id: int, stroke, width_cm: float | None = None) -> dict:
    """The part from a stroke on the skin (each point snapped onto it); the width, depth and fade the cap's part had,
    else the defaults. ONE undo step "Part"."""
    data = _ga().read_data(node)
    sh = _shell(data, shell_id)
    snap, _n = _ga()._skin_snap(node)
    pts = [snap(_point(p, "a stroke point")) for p in stroke]
    old = sh.part or {}
    part = cap_tool.part_from_stroke(pts, unit_cm(node), width_cm or old.get("width_cm", cap_tool.PART_WIDTH_CM),
                                     old.get("depth", cap_tool.PART_DEPTH),
                                     old.get("fade_mm", cap_tool.PART_FADE_MM))
    if part is None:
        return {"id": sh.id, "changed": False, "message": "the part stroke is too short"}
    if sh.is_seeded_cap:
        return set_cap(node, shell_id, part=part, step="part")
    sh.part = _clean_part(part, node)
    _write(node, data, "part", sh.name)
    return {"id": sh.id, "changed": True, "message": f"{sh.name}: part set"}


# ------------------------------------------------------------------------------------------------ the Shell tool (L2)
def _grid(node, sections, apex, closed: bool):
    """Checked points of a loft: (K, M, 3) finite, 2 sections at least (the apex counts), 4 points a ring or 3 a
    row, every point within LOCK_REACH_MAX_CM of the scalp's centre."""
    np = _np()
    try:
        S = np.asarray(sections, float)
    except (TypeError, ValueError):
        raise ValueError("the sections are not points") from None
    if S.ndim != 3 or S.shape[2] != 3 or not np.isfinite(S).all():
        raise ValueError("the sections are not points")
    a = None
    if closed and apex is not None:
        a = np.asarray(_point(apex, "the apex"), float)
    if S.shape[0] + (1 if a is not None else 0) < 2 or S.shape[1] < (4 if closed else 3):
        raise ValueError("a loft needs 2 sections (the apex counts) of 4 points on a ring, 3 on a row")
    span = (S.max(1) - S.min(1)).max(1) * unit_cm(node) * 10.0     # mm across each section
    if (span < 1.0).any():
        raise ValueError(f"section {int(np.argmin(span)) + 1}'s points are all in one place")
    P, _T = scalp_mesh(node)
    c = _centre(P)
    far = np.linalg.norm(S.reshape(-1, 3) - c, axis=1).max() * unit_cm(node)
    if far > config.LOCK_REACH_MAX_CM:
        raise ValueError(f"a point is {far:.0f} cm from the head (at most {config.LOCK_REACH_MAX_CM:g})")
    return S, a


def _same(sh, S, a) -> bool:
    np = _np()
    if sh.seed or not sh.sections:
        return False
    old = np.asarray(sh.sections, float)
    if old.shape != S.shape or not np.allclose(old, S, rtol=0.0, atol=config.SPINE_STILL):
        return False
    if (sh.apex is None) != (a is None):
        return False
    return a is None or np.allclose(sh.apex, a, rtol=0.0, atol=config.SPINE_STILL)


def set_loft(node, shell_id: int, sections, apex: Any = KEEP, step: str = "move", what: str = "") -> dict:
    """A shell's points (the Shell tool's every point gesture): (K, M, 3) sections and, on a closed loft, the apex
    (KEEP: as now, the seeded one's built apex). A seeded shell becomes points and drops its seed. Nothing that
    differs: no step. ONE undo step (config.UNDO_SHELL[step]: move, scale, add_ring, add_point, remove_ring,
    remove_point). Returns {id, changed, message}."""
    data = _ga().read_data(node)
    sh = _shell(data, shell_id)
    if apex is KEEP:
        apex = sh.apex if not sh.seed else (None if mesh(node, sh.id, data).apex is None
                                            else mesh(node, sh.id, data).apex.tolist())
    S, a = _grid(node, sections, apex, sh.closed)
    if _same(sh, S, a):
        return {"id": sh.id, "changed": False, "message": "nothing changed"}
    sh.sections = S.tolist()
    sh.apex = None if a is None else a.tolist()
    sh.seed = None
    _write(node, data, step, what or sh.name)
    said = {"move": "moved", "scale": "scaled", "add_ring": "added", "add_point": "added", "remove_ring": "removed",
            "remove_point": "removed"}.get(step, "changed")
    return {"id": sh.id, "changed": True, "message": f"{sh.name}: {what + ' ' if what else ''}{said}"}


def add_sheet(node, line, length_point=None, name: str = "") -> dict:
    """The quick sheet (section 3): `line` the points across the scalp where it starts (each snapped onto it; any
    count, laid out as SHEET_LINE_POINTS evenly), `length_point` where it ends (default SHEET_FIRST_CM straight down;
    the drag down moves it, `set_sheet_length`). 6 rows (4 under 15 cm) x 5 points, flat between. ONE undo step "Add
    sheet". Returns {id, name, message}."""
    snap, _n = _ga()._skin_snap(node)
    pts = [_on_skin(node, _point(p, "a line point")) for p in line]
    cm = unit_cm(node)
    L = loft_tool.line_points(pts, cm)
    if L is None:
        raise ValueError(f"the sheet's line is under {loft_tool.LINE_MIN_CM:g} cm")
    L = [snap(p.tolist()) for p in L]
    end = loft_tool.first_length_point(L, cm) if length_point is None else _point(length_point, "the length point")
    S, _a = _grid(node, loft_tool.sheet_sections(L, end, cm), None, False)
    data = _ga().read_data(node)
    sh = data.add_loft(S.tolist(), False, None, "sheet", name, mirror=shells.mirror_on(L, cm))
    _write(node, data, "add_sheet", sh.name)
    cap_tool.VIEW.picked = sh.id
    return {"id": sh.id, "name": sh.name, "message": f"{sh.name} added: drag down to where it ends"}


def set_sheet_length(node, shell_id: int, length_point) -> dict:
    """A sheet's length from its first row to `length_point` (the quick sheet's drag down): its rows laid out again
    flat between. ONE undo step "Sheet length"."""
    np = _np()
    data = _ga().read_data(node)
    sh = _shell(data, shell_id)
    if sh.closed:
        raise ValueError(f"{sh.name} is a cap, not a sheet")
    first = np.asarray(mesh(node, sh.id, data).sections[0])
    S = loft_tool.sheet_sections(first, _point(length_point, "the length point"), unit_cm(node))
    drop = float(np.linalg.norm(S[-1].mean(0) - first.mean(0))) * unit_cm(node)
    out = set_loft(node, sh.id, S, None, "length", f"{drop:.1f} cm long")
    out["message"] = f"{sh.name}: {drop:.1f} cm long"
    return out


def set_mirror(node, shell_id: int, on: bool) -> dict:
    """Mirror X on or off (section 5: relative, nothing moves). ONE undo step "Mirror X"."""
    data = _ga().read_data(node)
    sh = _shell(data, shell_id)
    if bool(on) == bool(sh.mirror):
        return {"id": sh.id, "changed": False, "message": "nothing changed"}
    sh.mirror = bool(on)
    _write(node, data, "mirror_x", f"{sh.name} {'on' if on else 'off'}")
    return {"id": sh.id, "changed": True, "message": f"{sh.name}: Mirror X {'on' if on else 'off'}"}


def make_symmetric(node, shell_id: int, side: str = loft_tool.SIDES[0]) -> dict:
    """One side wins (section 5): "left to right" keeps the character's left (+x) and mirrors it. ONE undo step
    "Make symmetric"."""
    data = _ga().read_data(node)
    sh = _shell(data, shell_id)
    m = mesh(node, sh.id, data)
    before = loft_tool.uneven(m.apex, m.sections, m.closed, cm_per_unit=unit_cm(node))
    a, S = loft_tool.make_symmetric(m.apex, m.sections, m.closed, side)
    out = set_loft(node, sh.id, S, None if a is None else a.tolist(), "symmetric", side)
    out["message"] = (f"{sh.name}: made symmetric, {side}" + (f"; {before} points moved" if before else "")
                      if out["changed"] else f"{sh.name} is symmetric already")
    return out


def rename_shell(node, shell_id: int, name: str) -> dict:
    data = _ga().read_data(node)
    sh = _shell(data, shell_id)
    new = str(name).strip()
    if not new or new == sh.name:
        return {"id": sh.id, "changed": False, "message": "nothing changed"}
    if any(s.name == new for s in data.shells if s.id != sh.id):
        raise ValueError(f"another shell is named {new}")
    old = sh.name
    sh.name = new
    _write(node, data, "rename", new)
    return {"id": sh.id, "changed": True, "message": f"{old} renamed {new}"}


def duplicate_shell(node, shell_id: int) -> dict:
    data = _ga().read_data(node)
    sh = _shell(data, shell_id)
    twin = data.duplicate_shell(sh.id)
    _write(node, data, "duplicate", twin.name)
    cap_tool.VIEW.picked = twin.id
    return {"id": twin.id, "name": twin.name, "message": f"{twin.name} made from {sh.name}"}


def mirror_shell(node, shell_id: int) -> dict:
    data = _ga().read_data(node)
    sh = _shell(data, shell_id)
    twin = data.mirror_shell(sh.id)
    _write(node, data, "mirror", twin.name)
    cap_tool.VIEW.picked = twin.id
    return {"id": twin.id, "name": twin.name, "message": f"{twin.name} made, {sh.name} mirrored in X"}


def delete_shell(node, shell_id: int) -> dict:
    """Delete a shell; its locks stay where they are, unbound (section 4). ONE undo step."""
    data = _ga().read_data(node)
    sh = _shell(data, shell_id)
    freed = data.delete_shell(sh.id)
    _write(node, data, "delete", sh.name)
    cap_tool.VIEW.forget(s.id for s in data.shells)
    kept = f"; {cap_tool.lock_count_text(len(freed))} kept, now on no shell" if freed else ""
    return {"id": sh.id, "unbound": freed, "message": f"{sh.name} deleted{kept}"}


def shell_lock_ids(node, shell_id: int) -> list[int]:
    return _ga().read_data(node).shell_locks(int(shell_id))


__all__ = [
    "scalp_mesh", "shells_of", "mesh", "hairline_cm", "add_cap", "set_cap", "set_part_stroke", "rename_shell",
    "set_loft", "add_sheet", "set_sheet_length", "set_mirror", "make_symmetric", "shell_mesh",
    "duplicate_shell", "mirror_shell", "delete_shell", "shell_lock_ids",
]
