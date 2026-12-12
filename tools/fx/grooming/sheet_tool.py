"""The Sheet tool's pure part (hair shells D3, docs/plans/grooming_hair_shell_draw.md section 3): from the artist's
gestures to a sheet record (`model.Shell`, kind "sheet"), Houdini-free so pytest covers it. The viewer state
(`apps/houdini/grooming_sheet_state.py`) hands `SheetSession` what the mouse hits and does the writes it answers.

Every drag moves what it holds RELATIVE TO THE PRESS (lead 105, 2026-12-12, after the Cap tool's ring went against the
hand): a corner or the length point by what the mouse moved, on the view plane through that point (`plane(mouse)`,
the point on that plane under the mouse); a bend handle along the flat sheet's normal by what the mouse moved along
that normal's way on screen (`push_slope`). Never to a surface point under the mouse, so the drag holds off the head.
"""
from __future__ import annotations

from typing import Callable

import numpy as np

from tools.fx.grooming import shells

HANDLE_PICK_PX = 10.0       # a press within this of a handle (screen px x the UI scale) takes it
LINE_PICK_PX = 8.0          # Ctrl + press within this of a sheet's line starts another sheet from it
LINE_MIN_CM = 2.0           # a shorter stroke across is a dab, not a line
LENGTH_MIN_CM = 2.0         # a sheet shorter than this is not made
LINE_STEP_CM = 0.25         # a line stroke keeps a point every this much
PUSH_SLOPE_CM = 1.0         # a bend drag reads the normal's way on screen over this much
PUSH_SLOPE_MIN_PX = 2.0     # a normal seen end on (under this px a cm) does not follow the mouse: turn the view
PUSH_MAX_CM = 50.0          # a bend handle's push, either way
CORNERS = ("left corner", "length point", "right corner")
STEP_OF = ("corner", "length", "corner")

Plane = Callable[[tuple], np.ndarray]


# ------------------------------------------------------------------------------------------------ geometry
def _arc(P: np.ndarray) -> np.ndarray:
    return np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]


def line_from_stroke(points, cm_per_unit: float) -> list[list[float]] | None:
    """A stroke across the scalp -> the line's 3 points ON the curve: its two ends and the point halfway along it
    (what the artist drew is where the curve goes, spec section 3). None for a dab."""
    P = np.asarray([p for p in points if p is not None], float).reshape(-1, 3)
    if len(P) < 2:
        return None
    s = _arc(P)
    if s[-1] * cm_per_unit < LINE_MIN_CM:
        return None
    k = int(np.searchsorted(s, s[-1] / 2.0))
    k = min(max(k, 1), len(P) - 1)
    f = (s[-1] / 2.0 - s[k - 1]) / max(s[k] - s[k - 1], 1e-12)
    mid = P[k - 1] + (P[k] - P[k - 1]) * f
    return [list(map(float, P[0])), list(map(float, mid)), list(map(float, P[-1]))]


def first_bottom(line, length_point) -> list[list[float]]:
    """The flat sheet a drag down makes: the bottom middle where the drag ended, the corners the line's ends moved by
    the same, so the sheet keeps the line's width at that length (spec section 3, step 3)."""
    L = np.asarray(line, float)
    d = np.asarray(length_point, float) - L[1]
    return [list(map(float, L[0] + d)), list(map(float, L[1] + d)), list(map(float, L[2] + d))]


def length_cm(line, bottom, cm_per_unit: float) -> float:
    return float(np.linalg.norm(np.asarray(bottom, float)[1] - np.asarray(line, float)[1]) * cm_per_unit)


def place_name(line, centre) -> str:
    """A new sheet's name from where its line lies round the head's centre (spec 10 (a)): Bangs in front, Back
    behind, Left side / Right side (the character's) on a side."""
    d = np.asarray(line, float)[1] - np.asarray(centre, float)
    if abs(d[0]) > abs(d[2]):
        return "Left side" if d[0] > 0 else "Right side"
    return "Bangs" if d[2] > 0 else "Back"


def push_of(bend, i: int) -> float:
    """Bend handle i's push along the normal, cm."""
    _ts, vals = shells.bend_values(bend)
    return float(vals[i][0]) if i < len(vals) else 0.0


def with_push(bend, i: int, push_cm: float) -> list[list]:
    """The bend with handle i (sorted by t) pushed `push_cm` along the normal; a 3D handle keeps its other parts."""
    rows = sorted([[float(r[0]), r[1]] for r in bend or ()], key=lambda r: r[0])
    push = float(max(-PUSH_MAX_CM, min(PUSH_MAX_CM, push_cm)))
    t, v = rows[i]
    rows[i] = [t, round(push, 3) if isinstance(v, (int, float)) else [round(push, 3), *list(v)[1:3]]]
    return rows


def handles_3d(mesh: "shells.SheetMesh", bottom, bend) -> list[dict]:
    """What a press can take on a sheet: the left corner, the length point, the right corner (on the bottom curve) and
    the bend handles down its middle (on the bent sheet), each {kind, i, P}."""
    out = [{"kind": "point", "i": j, "P": np.asarray(bottom[j], float)} for j in range(3)]
    ts, _vals = shells.bend_values(bend)
    for i, t in enumerate(ts):
        out.append({"kind": "bend", "i": i, "P": mesh.point(0.5, t)[0]})
    return out


def spine_line(mesh: "shells.SheetMesh", n: int = 33) -> np.ndarray:
    """The sheet's middle from the line to the tip (the bend reads from the side, spec section 3)."""
    t = np.linspace(0.0, 1.0, n)
    return mesh.point(np.full(n, 0.5), t)


def push_slope(mesh: "shells.SheetMesh", t: float, project) -> tuple[np.ndarray, np.ndarray] | None:
    """Bend handle at t on screen: (its point px, px a cm along the flat sheet's normal there). A handle pushed by p cm
    moves by exactly p along that normal (the bend is a spline THROUGH the handles), so this slope is the drag's."""
    P = mesh.point(0.5, t)[0]
    N = shells._unit(mesh._interp(mesh.flat_normal, np.array([0.5]), np.array([t])))[0]
    S, ok = project(np.stack([P, P + N * PUSH_SLOPE_CM / mesh.cm]))
    S, ok = np.asarray(S, float), np.asarray(ok, bool)
    if not ok.all():
        return None
    return S[0], (S[1] - S[0]) / PUSH_SLOPE_CM


def push_slide(push_cm: float, last_mouse, mouse, slope) -> float:
    """A bend drag's next push: what the mouse moved along the normal's way on screen, in cm (`slope` from
    `push_slope`); a normal seen end on does not move."""
    if slope is None:
        return float(push_cm)
    g = np.asarray(slope[1], float)
    g2 = float(g @ g)
    if g2 < PUSH_SLOPE_MIN_PX ** 2:
        return float(push_cm)
    dm = np.asarray(mouse, float) - np.asarray(last_mouse, float)
    return float(max(-PUSH_MAX_CM, min(PUSH_MAX_CM, push_cm + float(dm @ g) / g2)))


def _near(points_2d, mouse, px: float) -> int | None:
    best, got = px, None
    m = np.asarray(mouse, float)
    for k, p in enumerate(points_2d):
        if p is None:
            continue
        d = float(np.linalg.norm(np.asarray(p, float) - m))
        if d <= best:
            best, got = d, k
    return got


def _near_line(line_2d: np.ndarray | None, mouse, px: float) -> bool:
    if line_2d is None or len(line_2d) < 2:
        return False
    A, B = np.asarray(line_2d[:-1], float), np.asarray(line_2d[1:], float)
    m = np.asarray(mouse, float)
    d = B - A
    t = np.clip(np.einsum("ij,ij->i", m - A, d) / np.maximum(np.einsum("ij,ij->i", d, d), 1e-12), 0, 1)
    return bool(np.min(np.linalg.norm(A + d * t[:, None] - m, axis=1)) <= px)


# ------------------------------------------------------------------------------------------------ texts
def handle_text(kind: str, i: int, bend=None, length: float | None = None) -> str:
    if kind == "bend":
        ts, _v = shells.bend_values(bend)
        p = push_of(bend, i)
        way = "out" if p >= 0 else "in"
        return f"{round(ts[i] * 100):d} %, {way} {abs(p):.1f} cm"
    text = CORNERS[i]
    return text + (f", {length:.1f} cm long" if length is not None and i == 1 else "")


def sheet_properties(sh, line, cm_per_unit: float, data=None) -> list[tuple[str, str]]:
    """Label / value rows of a picked sheet (no "·" joins)."""
    def xyz(p):
        return ", ".join(f"{float(c) * cm_per_unit:.1f}" for c in p)

    rows = []
    if isinstance(sh.line, dict) and data is not None:
        other = data.shell(int(sh.line["of"]))
        rows.append(("Line", f"from {other.name}" if other is not None else "from another sheet"))
    else:
        rows.append(("Line", f"{_span(line, cm_per_unit):.1f} cm across"))
    rows.append(("Length", f"{length_cm(line, sh.bottom, cm_per_unit):.1f} cm"))
    rows.append(("Left corner", xyz(sh.bottom[0]) + " cm"))
    rows.append(("Right corner", xyz(sh.bottom[2]) + " cm"))
    ts, vals = shells.bend_values(sh.bend)
    rows.append(("Bend", ", ".join(f"{round(t * 100):d} % {v[0]:+.1f}" for t, v in zip(ts, vals)) + " cm" if ts
                 else "flat"))
    if data is not None:
        n = len(data.shell_locks(sh.id))
        rows.append(("Locks", f"{n} lock" + ("" if n == 1 else "s")))
    return rows


def _span(line, cm_per_unit: float) -> float:
    return float(_arc(shells.curve_through(line, np.linspace(0, 1, 33)))[-1] * cm_per_unit)


HUD_TITLE = "MONO Grooming"


def hud_template(has_sheet: bool, line_pending: bool = False) -> dict:
    """The Sheet tool's hint box (as `cap_tool.hud_template`)."""
    if not has_sheet:
        desc = "Sheet: drag down to its length" if line_pending else "Sheet: new sheet"
        keys = ([("LMB drag", "down from the line: the length")] if line_pending
                else [("LMB drag", "across the scalp: the line")])
        rows = [{"id": "sheet", "label": "Sheet", "value": ""}]
    else:
        desc = "Sheet"
        keys = [("LMB drag", "a corner, the length point or a bend handle"),
                ("Ctrl + LMB drag", "down from the line: another sheet"),
                ("LMB drag", "across the scalp: a new sheet")]
        rows = [{"id": "sheet", "label": "Sheet", "value": ""}, {"id": "handle", "label": "Handle", "value": ""}]
    keys.append(("Enter / Esc", "done"))
    rows += [{"type": "divider", "label": "Keys"}] + [{"key": k, "label": v} for k, v in keys]
    return {"title": HUD_TITLE, "desc": desc, "icon": "SOP_grid", "rows": rows}


def hud_values(session: "SheetSession | None", shell, text: str = "") -> dict:
    out = {"sheet": shell.name if shell is not None else ("line drawn" if session is not None
                                                           and session.pending is not None else "none")}
    if shell is not None:
        out["handle"] = text or "hover a handle"
    return out


def prompt_text(has_sheet: bool, line_pending: bool = False) -> str:
    if line_pending:
        return "Sheet: drag down from the line to the sheet's length (Esc drops the line)"
    if not has_sheet:
        return "Sheet: drag across the scalp for the sheet's line (the nape for long hair, the hairline for bangs)"
    return ("Sheet: drag a corner, the length point or a bend handle; Ctrl + drag down from the line for another "
            "sheet; Enter when done")


# ------------------------------------------------------------------------------------------------ the session
class SheetSession:
    """The Sheet tool's gestures, Houdini-free. The state gives it what the mouse hits: a skin point in the node's
    space or None, the mouse in viewport px (y UP), the picked sheet's handles and line on screen, and two callables:
    `plane_at(P)` -> `plane(mouse)` (the point on the view plane through P under the mouse) and `slope(i, bend)` (the
    bend handle i's `push_slope` with that bend). It answers {"write": (adapter function, kwargs) | None, "message",
    "exit"}; a drag writes once, on release, and shows its result meanwhile (`preview`).

      no sheet picked:  drag across the scalp = the line; then drag (anywhere) = down to the length -> the sheet;
      a sheet picked:   drag a corner / the length point = it moves with the mouse; drag a bend handle = it pushes
                        along the sheet's normal; Ctrl + drag from its line = another sheet sharing the line; a drag
                        across the scalp off its handles = a new sheet's line; Enter / Esc = done."""

    def __init__(self, cm_per_unit: float, ui_scale: float = 1.0) -> None:
        self.cm = float(cm_per_unit)
        self.scale = float(ui_scale)
        self.drag: dict | None = None
        self.pending: list[list[float]] | None = None      # a line drawn, waiting for its length
        self.preview: dict | None = None                    # {"line", "bottom", "bend"} while a drag is held
        self.hover: int | None = None

    @staticmethod
    def _act(write=None, message: str = "", exit: bool = False) -> dict:
        return {"write": write, "message": message, "exit": exit}

    def shown(self, shell, line) -> dict:
        """What to draw: the drag's preview, else the sheet as stored ({"line", "bottom", "bend"})."""
        if self.preview is not None:
            return self.preview
        if shell is None:
            return {}
        return {"line": line, "bottom": [list(p) for p in shell.bottom], "bend": [list(b) for b in shell.bend]}

    def hover_at(self, shell, handles_2d, mouse) -> int | None:
        self.hover = _near(handles_2d, mouse, HANDLE_PICK_PX * self.scale) if shell is not None else None
        return self.hover

    def press(self, shell, mouse, skin_hit, handles_2d=(), line_2d=None, plane_at=None, line=None,
              ctrl: bool = False) -> dict:
        m = (float(mouse[0]), float(mouse[1]))
        if self.pending is not None and plane_at is not None:
            P0 = np.asarray(self.pending[1], float)
            self.drag = {"kind": "length", "P0": P0, "plane": plane_at(P0), "m0": m}
            self.preview = {"line": self.pending, "bottom": first_bottom(self.pending, P0), "bend": []}
            return self._act(message="Drag down to the sheet's length")
        if shell is not None and line is not None and plane_at is not None:
            if ctrl and _near_line(line_2d, m, LINE_PICK_PX * self.scale):
                P0 = np.asarray(line[1], float)
                self.drag = {"kind": "new", "P0": P0, "plane": plane_at(P0), "m0": m, "of": shell.id}
                self.preview = {"line": line, "bottom": first_bottom(line, P0), "bend": []}
                return self._act(message="Drag down to the new sheet's length")
            k = _near(handles_2d, m, HANDLE_PICK_PX * self.scale)
            if k is not None:
                shown = self.shown(shell, line)
                if k < 3:
                    P0 = np.asarray(shell.bottom[k], float)
                    self.drag = {"kind": "point", "j": k, "P0": P0, "plane": plane_at(P0), "m0": m}
                else:
                    i = k - 3
                    self.drag = {"kind": "bend", "i": i, "push": push_of(shell.bend, i), "m": m}
                self.preview = {"line": shown["line"], "bottom": [list(p) for p in shell.bottom],
                                "bend": [list(b) for b in shell.bend]}
                return self._act(message=self._text())
        if skin_hit is None:
            return self._act(message="Drag across the scalp for a sheet's line" if shell is None
                             else "Drag a corner, the length point or a bend handle")
        self.drag = {"kind": "line", "stroke": [list(map(float, skin_hit))]}
        return self._act()

    def _text(self) -> str:
        d, p = self.drag or {}, self.preview or {}
        if d.get("kind") == "bend":
            return handle_text("bend", d["i"], p.get("bend"))
        if d.get("kind") in ("point", "length", "new") and p.get("bottom"):
            j = d.get("j", 1)
            return handle_text("point", j, length=length_cm(p["line"], p["bottom"], self.cm))
        return ""

    def move(self, shell, mouse, skin_hit, slope=None) -> dict:
        """A mouse move with the button down. `slope(i, bend)`: bend handle i's `push_slope` with that bend."""
        d = self.drag
        if d is None:
            return self._act()
        m = (float(mouse[0]), float(mouse[1]))
        if d["kind"] == "line":
            if skin_hit is not None:
                last = np.asarray(d["stroke"][-1])
                if np.linalg.norm(np.asarray(skin_hit) - last) * self.cm >= LINE_STEP_CM:
                    d["stroke"].append(list(map(float, skin_hit)))
            return self._act()
        p = self.preview
        if d["kind"] == "bend":
            got = slope(d["i"], p["bend"]) if slope is not None else None
            d["push"] = push_slide(d["push"], d["m"], m, got)
            d["m"] = m
            p["bend"] = with_push(p["bend"], d["i"], d["push"])
            return self._act(message=self._text())
        moved = d["P0"] + (np.asarray(d["plane"](m), float) - np.asarray(d["plane"](d["m0"]), float))
        if d["kind"] == "point":
            p["bottom"][d["j"]] = list(map(float, moved))
        else:                                                         # length / new: the whole flat sheet
            p["bottom"] = first_bottom(p["line"], moved)
        return self._act(message=self._text())

    def release(self, shell) -> dict:
        d, p = self.drag, self.preview
        self.drag, self.preview = None, None
        if d is None:
            return self._act()
        if d["kind"] == "line":
            line = line_from_stroke(d["stroke"], self.cm)
            if line is None:
                return self._act(message=f"Drag at least {LINE_MIN_CM:g} cm across the scalp for the line")
            self.pending = line
            return self._act(message="Now drag down from the line to the sheet's length")
        if d["kind"] in ("length", "new"):
            long = length_cm(p["line"], p["bottom"], self.cm)
            if long < LENGTH_MIN_CM:
                return self._act(message=f"Drag at least {LENGTH_MIN_CM:g} cm down for the sheet")
            bend = shells.default_bend(long)
            if d["kind"] == "length":
                self.pending = None
                return self._act(("add_sheet", {"line": p["line"], "bottom": p["bottom"], "bend": bend}))
            return self._act(("add_sheet", {"line": int(d["of"]), "bottom": p["bottom"], "bend": bend}))
        if shell is None:
            return self._act()
        if d["kind"] == "bend":
            if p["bend"] == sorted([list(b) for b in shell.bend], key=lambda r: r[0]):
                return self._act()
            return self._act(("set_sheet", {"shell_id": shell.id, "bend": p["bend"], "step": "bend",
                                            "what": handle_text("bend", d["i"], p["bend"])}))
        if np.allclose(np.asarray(p["bottom"], float), np.asarray(shell.bottom, float), atol=1e-9):
            return self._act()
        return self._act(("set_sheet", {"shell_id": shell.id, "bottom": p["bottom"], "step": STEP_OF[d["j"]],
                                        "what": CORNERS[d["j"]]}))

    def key(self, shell, name: str) -> dict | None:
        """A key ("enter", "esc", ...); None = not the Sheet tool's."""
        if name in ("enter", "esc"):
            if self.drag is not None:
                self.drag, self.preview = None, None
                return self._act(message="Drag cancelled")
            if self.pending is not None:
                self.pending = None
                return self._act(message="Line dropped")
            return self._act(exit=True)
        return None


__all__ = [
    "HANDLE_PICK_PX", "LINE_MIN_CM", "LENGTH_MIN_CM", "PUSH_MAX_CM", "line_from_stroke", "first_bottom", "length_cm",
    "place_name", "push_of", "with_push", "handles_3d", "spine_line", "push_slope", "push_slide", "handle_text",
    "sheet_properties", "hud_template", "hud_values", "prompt_text", "SheetSession",
]
