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

from tools.fx.grooming import cap_tool, config, model, sheet_tool, shells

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


def mesh(node, shell_id: int, data: model.GroomData | None = None, layer_n: int = shells.SHEET_GRID):
    """The mesh of a shell (`shells.CapMesh` / `SheetMesh`), kept by the record and the scalp's state."""
    import json
    from dataclasses import asdict
    data = data or _ga().read_data(node)
    sh = data.shell(int(shell_id))
    if sh is None:
        raise KeyError(f"no shell {shell_id}")
    P, T = scalp_mesh(node)
    scalp_key = _SCALP[node.sessionId()][0]
    rec = json.dumps(asdict(sh), sort_keys=True)
    if sh.kind == "sheet" and isinstance(sh.line, dict):
        rec += json.dumps(shells.resolve_line(sh, data.shells_by_id()))
    key = (node.sessionId(), scalp_key, rec)
    got = _MESH.get(key)
    if got is None:
        if len(_MESH) > 32:
            _MESH.clear()
        got = shells.build(sh, data.shells_by_id(), P, T, centre=_centre(P), n=layer_n, cm_per_unit=unit_cm(node))
        _MESH[key] = got
    return got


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
    if sh.kind != "cap":
        raise ValueError(f"{sh.name} is not a cap")
    return sh


def _write(node, data: model.GroomData, step: str, what: str = "") -> None:
    _ga().write_data(node, data, config.UNDO_SHELL[step] + (f": {what}" if what else ""))


# ------------------------------------------------------------------------------------------------ writing
def add_cap(node, crown, keys=None, name: str = "") -> dict:
    """A new cap with its crown on the scalp (snapped there), the default keys (`cap_tool.new_cap_keys`) unless given.
    ONE undo step "Add cap". Returns {id, name, keys, message}."""
    crown = _on_skin(node, _point(crown, "the crown"))
    if keys is None:
        keys = cap_tool.new_cap_keys(hairline_cm(node, crown))
    why = cap_tool.keys_problem(keys)
    if why:
        raise ValueError(why)
    data = _ga().read_data(node)
    sh = data.add_cap(crown, keys, name)
    _write(node, data, "add_cap", sh.name)
    cap_tool.VIEW.picked = sh.id
    return {"id": sh.id, "name": sh.name, "keys": sh.keys,
            "message": f"{sh.name} added: drag a ring up or down for its height, P for a part, Enter when done"}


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
    fade = float(part.get("fade_layer", cap_tool.PART_FADE_LAYER))
    lo, hi = config.SHELL_PART_WIDTH_CM
    if not (math.isfinite(width) and lo <= width <= hi):
        raise ValueError(f"part width is {lo:g} to {hi:g} cm")
    if not (math.isfinite(depth) and 0.0 <= depth <= 1.0):
        raise ValueError("part depth is 0 to 100 %")
    if not (math.isfinite(fade) and 0.0 <= fade <= shells.CAP_LAYER_RANGE[1] * 4):
        raise ValueError("fade by layer is 0 (none) or a layer")
    return {"points": pts, "width_cm": width, "depth": depth, "fade_layer": fade}


def set_part_stroke(node, shell_id: int, stroke, width_cm: float | None = None) -> dict:
    """The part from a stroke on the skin (each point snapped onto it); the width, depth and fade the cap's part had,
    else the defaults. ONE undo step "Part"."""
    data = _ga().read_data(node)
    sh = _cap(data, shell_id)
    snap, _n = _ga()._skin_snap(node)
    pts = [snap(_point(p, "a stroke point")) for p in stroke]
    old = sh.part or {}
    part = cap_tool.part_from_stroke(pts, unit_cm(node), width_cm or old.get("width_cm", cap_tool.PART_WIDTH_CM),
                                     old.get("depth", cap_tool.PART_DEPTH),
                                     old.get("fade_layer", cap_tool.PART_FADE_LAYER))
    if part is None:
        return {"id": sh.id, "changed": False, "message": "the part stroke is too short"}
    return set_cap(node, shell_id, part=part, step="part")


def _sheet(data, shell_id) -> model.Shell:
    sh = _shell(data, shell_id)
    if sh.kind != "sheet":
        raise ValueError(f"{sh.name} is not a sheet")
    return sh


def _bottom(node, line, bottom) -> list[list[float]]:
    pts = [_point(p, "a bottom point") for p in (bottom or ())]
    if len(pts) != 3:
        raise ValueError("a sheet's bottom is 3 points: left corner, length point, right corner")
    long = sheet_tool.length_cm(line, pts, unit_cm(node))
    if long < sheet_tool.LENGTH_MIN_CM:
        raise ValueError(f"a sheet is {sheet_tool.LENGTH_MIN_CM:g} cm long at least")
    reach = max(math.dist(p, q) for p in pts for q in line) * unit_cm(node)
    if reach > config.LOCK_REACH_MAX_CM:
        raise ValueError(f"a sheet reaches {config.LOCK_REACH_MAX_CM:g} cm from its line at most")
    return pts


def _bend(bend) -> list[list]:
    rows = []
    for row in bend or ():
        try:
            t, v = float(row[0]), row[1]
        except (TypeError, ValueError, IndexError):
            raise ValueError("a bend handle is [t, push cm]") from None
        vec = [float(v)] if isinstance(v, (int, float)) else [float(x) for x in v][:3]
        if not (math.isfinite(t) and 0.0 < t < 1.0) or not all(math.isfinite(x) for x in vec):
            raise ValueError("a bend handle sits between the line and the tip (t 0 to 1)")
        if any(abs(x) > sheet_tool.PUSH_MAX_CM for x in vec):
            raise ValueError(f"a bend handle pushes {sheet_tool.PUSH_MAX_CM:g} cm at most")
        rows.append([t, vec[0] if len(vec) == 1 else vec + [0.0] * (3 - len(vec))])
    return sorted(rows, key=lambda r: r[0])


def add_sheet(node, line, bottom, bend=None, name: str = "") -> dict:
    """A new sheet (D3): `line` 3 points across the scalp (each snapped onto it), or the id of a sheet whose line it
    shares (Ctrl + drag); `bottom` left corner, length point, right corner; `bend` handles (default: flat, 4 down the
    sheet, 3 under 15 cm). Named by where its line lies ("Back", "Bangs", "Left side") unless named. ONE undo step
    "Add sheet". Returns {id, name, message}."""
    data = _ga().read_data(node)
    if isinstance(line, int) and not isinstance(line, bool):
        other = _sheet(data, line)
        pts = shells.resolve_line(other, data.shells_by_id())
    else:
        pts = [_on_skin(node, _point(p, "a line point")) for p in (line or ())]
        if len(pts) != 3:
            raise ValueError("a sheet's line is 3 points across the scalp")
    bot = _bottom(node, pts, bottom)
    rows = _bend(bend) if bend is not None else shells.default_bend(sheet_tool.length_cm(pts, bot, unit_cm(node)))
    if not name.strip():
        P, _T = scalp_mesh(node)
        base = sheet_tool.place_name(pts, _centre(P))
        taken = {s.name for s in data.shells}
        name, n = base, 2
        while name in taken:
            name, n = f"{base} {n}", n + 1
    sh = data.add_sheet(line if isinstance(line, int) and not isinstance(line, bool) else pts, bot, rows, name)
    _write(node, data, "add_sheet", sh.name)
    cap_tool.VIEW.picked = sh.id
    return {"id": sh.id, "name": sh.name,
            "message": f"{sh.name} added: drag its corners out to spread it, its dots to bend it, Enter when done"}


def set_sheet(node, shell_id: int, line=None, bottom=None, bend=None, step: str = "corner", what: str = "") -> dict:
    """Change a sheet: its line (3 points, snapped onto the scalp; a sheet sharing another's line gets its own),
    bottom, bend. ONE undo step (config.UNDO_SHELL[step]: "line", "corner", "length", "bend"); nothing that differs:
    no step. Returns {id, changed, message}."""
    data = _ga().read_data(node)
    sh = _sheet(data, shell_id)
    before = (sh.line if isinstance(sh.line, dict) else [list(p) for p in sh.line], [list(p) for p in sh.bottom],
              [list(b) for b in sh.bend])
    if line is not None:
        pts = [_on_skin(node, _point(p, "a line point")) for p in line]
        if len(pts) != 3:
            raise ValueError("a sheet's line is 3 points across the scalp")
        sh.line = pts
    resolved = shells.resolve_line(sh, data.shells_by_id())
    if bottom is not None:
        sh.bottom = _bottom(node, resolved, bottom)
    if bend is not None:
        sh.bend = _bend(bend)
    after = (sh.line if isinstance(sh.line, dict) else [list(p) for p in sh.line], [list(p) for p in sh.bottom],
             [list(b) for b in sh.bend])
    if after == before:
        return {"id": sh.id, "changed": False, "message": "nothing changed"}
    _write(node, data, step, what or sh.name)
    return {"id": sh.id, "changed": True, "message": f"{sh.name}: {what or step}"}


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
    "scalp_mesh", "shells_of", "mesh", "hairline_cm", "add_cap", "set_cap", "set_part_stroke", "add_sheet", "set_sheet",
    "rename_shell",
    "duplicate_shell", "mirror_shell", "delete_shell", "shell_lock_ids",
]
