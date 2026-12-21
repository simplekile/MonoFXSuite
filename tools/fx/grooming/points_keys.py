"""
The tools of lock control points (v0.2b B3): what the Edit points / Draw lock viewer state shows, how its keys and
gestures read, and the one record of the tool in hand that the state, the state bar, the HUD and the panel share.
Pure: no hou and no Qt, so it is tested without Houdini; `apps/houdini/grooming_points_state.py` binds it to the
viewer state (as `brush_keys.py` is to Paint's).

- `STATE` (a `ToolRecord`): `tool` (`TOOL_SELECT` / `TOOL_POINTS` / `TOOL_DRAW` / `TOOL_PAINT`: who has the viewport),
  `step` (Edit points' `STEP_SELECT` / `STEP_EDIT`), `mode` (the handle's mode, `MODES`: Houdini's T / R / E set it,
  the state mirrors it here for the HUD and the strip), `lock_ids` (the locks whose handles show; after a draw, the
  new lock), `width_cm`, `thick_cm`, `taper` (the next drawn lock's), plus `held` (a mode armed for the next drag
  only: "redraw" from the strip's toggle; "" when none: the panel lights that cell), `message` (the last sentence for
  the panel's line) and `node` (the node's path). `update(**fields)` changes it and calls every `HOOKS["tool"]`
  callable with the record when something changed. The step is not undoable; the picks are (`Picks`).
- The pick model (the Edit points redesign, mockup A, the user 2026-11-30; t90 section 3, plan "Edit points
  redesign" and "Spikes S1-S4 run"):
  - Two steps. Select: a click on hair picks a lock, a drag from empty space boxes locks (a lock is in the box when
    its spine crosses it, `box_locks`); Enter edits the picks, a double-click edits that one lock alone. Edit: the
    picked locks show their handles; a click or box picks handles; a click on another lock's hair does nothing, a
    double-click on it edits it instead (Shift: as well, `edit_switch`; the user, 2026-12-09). Esc: Edit -> Select
    (picks kept) -> tool off (`step_event`).
  - Modifiers as Houdini's viewport (`pick_mode`): none replaces, Shift adds, Ctrl removes, Ctrl + Shift toggles; N
    picks all (every shown lock / every handle of the edited locks), Shift + N none (`key_pick`). A plain click on
    empty space picks nothing (Houdini's rule; Shift / Ctrl on empty space change nothing).
  - Dragging a picked handle moves every picked handle; an unpicked one is picked alone and moved; with nothing
    picked and several locks the same handle of each moves (`drag_targets`, `map_handle`).
  - `Picks` (locks, handles per lock) is what one undo step holds: `to_json` for the node's hidden parm
    `config.PICKS_PARM`, `from_json` reads anything back without raising.
  - Keys: T / R / E / Y are Houdini's own handle modes (sticky; the user's decision), so this module has no held
    rotate / scale key any more; the state's key filter keeps only Esc (`FILTER_KEYS`), letter keys come through
    `onKeyTransitEvent`, auto-repeats are ignored, D is left to Houdini (`key_action`).
- Handles are screen discs of `config.HANDLE_PX` x the UI scale whose picture is the hit area (`handle_pick_px`,
  `handle_draw_radius`). Hover: `lock_tooltip` / `handle_tooltip`, shown after `HOVER_DELAY_S`.
- The HUD (`hud_template(tool, step)` / `hud_values`) and the state bar (`BAR`).
"""

from __future__ import annotations

import math
from typing import Any, Callable, Iterable

from tools.fx.grooming import config, lock_curve

TOOL_SELECT = "select"
TOOL_POINTS = "points"
TOOL_DRAW = "draw"
TOOL_PAINT = "paint"
TOOLS = (TOOL_SELECT, TOOL_POINTS, TOOL_DRAW, TOOL_PAINT)
# "section" (v0.3 B3, the user's pick A of t110, 2026-12-04): the fourth handle mode, U. Houdini's xform handle hides and
# the section edits show (the tilt rings, the width / thickness grips); a drag anywhere turns the picked handles
# (`section_drag`). In move / rotate / scale the rings and grips hide, so nothing overlaps Houdini's handle.
MODES = ("move", "rotate", "scale", "redraw", "section")
MODE_LABELS = {"move": "Move", "rotate": "Rotate", "scale": "Scale", "redraw": "Redraw", "section": "Section"}
MODE_STEP = {"move": "move", "rotate": "rotate", "scale": "scale", "redraw": "redraw",
             "section": "tilt"}   # config.UNDO_SPINE keys
SECTION_MODE = "section"
# Section mode's keys, each the hotkey of a menu item of the state (as + and Ctrl + A are: a key bound in the state's
# own context runs the item before any binding of Houdini's). Checked free in Houdini 22.0.466's default keymap in
# every context that applies while the state and its xform handle are on (t110 section_mode/hotkeys.txt): free and
# unused by MONO Grooming were B, I, L, O, U, Z and [ ]; U sits with T / R / E / Y. Digits are NOT free (1-5, 7, 9
# are Houdini's selection modes, run before a state sees the key, t96), so a typed value goes to the panel's Tilt field.
SECTION_HOTKEY = "U"
FALLOFF_LESS_HOTKEY, FALLOFF_MORE_HOTKEY = "[", "]"
FALLOFF_MAX = 4            # neighbouring handles on each side a section drag reaches (`falloff_weights`)
SECTION_PX_PER_DEG = 2.0   # a section drag: this many px (x the UI scale) sideways a degree of tilt
SECTION_PX_PER_X2 = 200.0  # ... and this many px doubles (or halves) the width / thickness
STEP_SELECT = "select"      # Edit points, first step: pick locks
STEP_EDIT = "edit"          # second step: the picked locks' handles
STEP_OFF = "off"            # what Esc in Select asks: the tool ends (never stored in the record)
STEPS = (STEP_SELECT, STEP_EDIT)
PICK_REPLACE, PICK_ADD, PICK_REMOVE, PICK_TOGGLE = "replace", "add", "remove", "toggle"
PICK_MODES = (PICK_REPLACE, PICK_ADD, PICK_REMOVE, PICK_TOGGLE)
FILTER_KEYS = ("esc", "escape")      # the only key the state's application filter takes (t91 S1)
HOVER_DELAY_S = 0.4         # a tooltip after the mouse rests this long; the white outline at once
TILT_SNAP_DEG = 15.0        # Ctrl + ring drag: the tilt in steps of this
# one handle fewer / more on each lock; Houdini 22 names the keypad's keys "PadMinus" / "PadPlus" (t96, real keys)
LESS_KEYS = ("-", "minus", "_", "kp_subtract", "keypad-", "padminus")
MORE_KEYS = ("+", "=", "plus", "equal", "shift+=", "kp_add", "keypad+", "padplus")
# Shift + = is Houdini's own "Turn On Viewport Subdivision" (h.pane.gview.increase_subd): it ran before the state
# saw the key (t96), so the state binds it as the hotkey of its "handles_more" menu item
MORE_HOTKEY = "Shift+="
# B7' (the user, 2026-12-03): Ctrl + A picks all (N / Shift + N went); a click on empty space or Esc picks none. Bound
# as the state's hotkey of its "pick_all" menu item, as + is, so Houdini's own Ctrl + A does not run first
ALL_KEYS = ("ctrl+a",)
ALL_HOTKEY = "Ctrl+A"
# B7' item 13 (the user, 2026-12-03): lock operations, each one undo step, each a state hotkey (Houdini's own Ctrl + C /
# V / D and Del would run first): op -> (keys key_action reads, Houdini's hotkey spelling, menu label)
LOCK_OPS = {
    "duplicate": (("ctrl+d",), "Ctrl+D", "Duplicate lock"),
    "copy": (("ctrl+c",), "Ctrl+C", "Copy lock"),
    "paste_lock": (("ctrl+v",), "Ctrl+V", "Paste lock at the mouse"),
    "paste_shape": (("ctrl+shift+v",), "Ctrl+Shift+V", "Paste shape on the picked locks"),
    "remove": (("del", "delete"), "Del", "Remove"),
}
# t147 (the Goat's menus, layout A, the user's pick 2026-12-07): blocks under the step's own items, the same in both
# steps: View, the lock operations, Hair, Remove. Each acts on the picked locks (the lock under the mouse when none is
# picked). F frames them (the hotkey of view_frame, as Paint's F); I isolates them (the key filter, `viewport_key`).
VIEW_ITEMS = (("view_isolate", "Isolate the picked locks"), ("view_hide", "Hide the picked locks"),
              ("view_frame", "Frame the picked locks"))
HAIR_ITEMS = (("hair_flip", "Flip root"), ("hair_exclude", "Exclude from hair"), ("hair_reset_shape", "Reset shape"),
              ("hair_card_draw", "Draw from its card"), ("hair_card_measure", "Measure from its card"))
# t250 (the user, 2026-12-21): a lock of the mesh becomes a drawn lock along its card; Measure puts the card's width,
# depth and twist on a drawn lock's handles. Which picked locks each acts on (`card_ready`).
FRAME_HOTKEY = "F"
# the orientation of Houdini's xform handle on the picks (B7', the user): `points_view.ORIENTS`
ORIENTS = ("world", "local", "normal", "view")
ORIENT_LABELS = {"world": "World", "local": "Local", "normal": "Scalp normal", "view": "View"}

HAIR_PICK_PX = 30.0     # a click within this of a lock's spine (screen px) selects that lock
DRAG_PX = 4.0           # a press that moves less than this before release is a click, not a drag
STROKE_STEP_PX = 3.0    # a stroke takes a point every this many px of mouse travel
SCALE_DOUBLE_PX = 200.0  # E + drag: the lock doubles every 200 px to the right (halves to the left)
SCALE_MIN, SCALE_MAX = 0.05, 20.0
WIDTH_MIN_CM, WIDTH_MAX_CM = 0.1, 20.0
THICK_MIN_CM, THICK_MAX_CM = 0.05, 10.0
WHEEL_STEP = 1.1        # one wheel notch: the next lock's width x 1.1 (up) or / 1.1
STEPS_MAX = 200.0

# the state bar: (record field, state parm name, label, tool it shows for)
BAR = (("mode", "drag_mode", "Drag", TOOL_POINTS), ("handles", "handles", "Handles", TOOL_POINTS),
       ("width_cm", "width", "Width", TOOL_DRAW), ("thick_cm", "thickness", "Depth", TOOL_DRAW),
       ("taper", "taper", "Tip taper", TOOL_DRAW))
HANDLES_AUTO = 0        # the bar's Handles 0 = auto (by length)

HOOKS: dict[str, Any] = {"tool": [], "write": None, "panel_window": None}
"""`HOOKS["tool"]`: callables called with `STATE` whenever any of it changes (a list; one callable assigned in its
place is called too). `HOOKS["write"](node, result)`: after the state wrote the node (a drag's release, a draw), to
cook inside the panel's loading line; None: the state cooks the node itself."""


def _finite(x, default: float) -> float:
    try:
        x = float(x)
    except (TypeError, ValueError, OverflowError):
        return default
    return x if math.isfinite(x) else default


def clamp(x, lo: float, hi: float, default: float) -> float:
    return min(max(_finite(x, default), lo), hi)


SMOOTH_DEFAULT = 0.3     # D4: Draw's Smooth for a new session


class ToolRecord:
    """The tool in hand, one source for the state, its bar and HUD, and the panel."""

    FIELDS = ("tool", "step", "mode", "lock_ids", "width_cm", "thick_cm", "taper", "held", "message", "node", "orient",
              "through", "falloff", "live_hair", "rest_note", "smooth", "draw_handles", "pen", "curve_kind")

    def __init__(self) -> None:
        self.tool = TOOL_SELECT
        self.step = STEP_SELECT
        self.mode = "move"
        self.lock_ids: list[int] = []
        self.width_cm = float(config.DRAWN_WIDTH_CM)
        self.thick_cm = float(config.DRAWN_THICK_CM)
        self.taper = float(config.DRAWN_TAPER_NEW)
        self.held = ""
        self.message = ""
        self.node = ""
        self.orient = "world"      # B7': Houdini's xform handle orientation (ORIENTS), view state of the session
        self.through = False       # B7': pick through (False: only the locks in front, Houdini's Select Visible Only)
        self.falloff = 0           # v0.3: Section mode's falloff, neighbouring handles a drag reaches (view state)
        self.live_hair = False     # v0.3 note 7: a drag cooks the hair live too, not only in a view of meshes
        self.rest_note = ""        # W1 (note 54): "" or why the tool put the node in Rest (a HUD row while it is on)
        self.smooth = SMOOTH_DEFAULT  # D4 (P3): Draw's sideways smoothing of a stroke on a shell, 0..1
        self.draw_handles = 0      # D4 (P3): the next drawn lock's handles, 0 = Auto (fewest within the tolerance)
        self.pen = False           # P3 Pen (the user's pick A, 2026-12-12): Draw on a shell places handles by clicks
        self.curve_kind = lock_curve.THROUGH   # t250: the next drawn lock's curve kind (Curve on the toolbar)

    def as_dict(self) -> dict:
        return {f: (list(getattr(self, f)) if f == "lock_ids" else getattr(self, f)) for f in self.FIELDS}

    def __repr__(self) -> str:
        return f"ToolRecord({self.as_dict()!r})"


STATE = ToolRecord()


def normal_fields(fields: dict, rec: ToolRecord | None = None) -> dict:
    """The fields as the record keeps them (ValueError for a tool or mode it does not know)."""
    rec = STATE if rec is None else rec
    out: dict = {}
    for name, value in fields.items():
        if name == "tool":
            if value not in TOOLS:
                raise ValueError(f"tool {value!r}")
            out[name] = value
        elif name == "step":
            if value not in STEPS:
                raise ValueError(f"step {value!r}")
            out[name] = value
        elif name == "mode":
            if value not in MODES:
                raise ValueError(f"drag mode {value!r}")
            out[name] = value
        elif name == "held":
            if value not in ("",) + MODES:
                raise ValueError(f"held mode {value!r}")
            out[name] = value
        elif name == "lock_ids":
            seen: list[int] = []
            for i in value or ():
                if int(i) not in seen:
                    seen.append(int(i))
            out[name] = seen
        elif name == "width_cm":
            out[name] = clamp(value, WIDTH_MIN_CM, WIDTH_MAX_CM, rec.width_cm)
        elif name == "thick_cm":
            out[name] = clamp(value, THICK_MIN_CM, THICK_MAX_CM, rec.thick_cm)
        elif name == "taper":
            out[name] = clamp(value, 0.0, 1.0, rec.taper)
        elif name in ("message", "node", "rest_note"):
            out[name] = "" if value is None else str(value)
        elif name == "orient":
            if value not in ORIENTS:
                raise ValueError(f"orientation {value!r}")
            out[name] = value
        elif name in ("through", "live_hair", "pen"):
            out[name] = value.strip().lower() in ("1", "on", "true") if isinstance(value, str) else bool(value)
        elif name == "falloff":
            out[name] = int(clamp(value, 0, FALLOFF_MAX, rec.falloff))
        elif name == "smooth":
            out[name] = clamp(value, 0.0, 1.0, rec.smooth)
        elif name == "draw_handles":
            n = int(round(clamp(value, 0, config.HANDLES_MAX, rec.draw_handles)))
            out[name] = 0 if n < config.HANDLES_MIN else n
        elif name == "curve_kind":
            kind = curve_value(value)
            if kind is None:
                raise ValueError(f"curve kind {value!r}")
            out[name] = kind
        else:
            raise KeyError(f"no field {name!r} in the tool record")
    return out


def _hooks() -> list[Callable]:
    got = HOOKS.get("tool")
    if got is None:
        return []
    if callable(got):
        return [got]
    return list(got)


def update(rec: ToolRecord | None = None, **fields) -> bool:
    """Change the record; every `HOOKS["tool"]` callable hears of it once when something changed. True then."""
    rec = STATE if rec is None else rec
    new = normal_fields(fields, rec)
    changed = False
    for name, value in new.items():
        if getattr(rec, name) != value:
            setattr(rec, name, value)
            changed = True
    if changed and rec is STATE:
        for fn in _hooks():
            try:
                fn(rec)
            except Exception:      # a panel's hook must never break the tool
                pass
    return changed


def reset(rec: ToolRecord | None = None) -> None:
    """Back to Select with no lock (the next lock's width / thickness / taper and the handle mode stay)."""
    update(rec, tool=TOOL_SELECT, step=STEP_SELECT, lock_ids=[], held="", node="", rest_note="")


# ---------------------------------------------------------------------------
# gestures
# ---------------------------------------------------------------------------

def drag_mode(sticky: str, held: str = "", shift: bool = False) -> str:
    """The mode of one drag: a mode armed for it (`held`: the strip's Redraw toggle) wins, else the handle's mode.
    `shift` is no longer read (Shift adds to the picks, as in Houdini); kept so the first state's call still works."""
    if held in MODES:
        return held
    return sticky if sticky in MODES else "move"


def key_name(key_string: str) -> str:
    """Houdini's keyString ("r", "Shift+=", "Minus" ...) lower case, without spaces."""
    return (key_string or "").strip().lower().replace(" ", "")


def handle_step(key_string: str) -> int:
    """-1 for minus, +1 for plus, 0 for any other key."""
    k = key_name(key_string)
    if k in LESS_KEYS:
        return -1
    if k in MORE_KEYS:
        return 1
    return 0


def next_count(count: int, step: int) -> int:
    """A lock's handle count after one minus / plus, within config.HANDLES_MIN..HANDLES_MAX."""
    return int(min(max(int(count) + int(step), config.HANDLES_MIN), config.HANDLES_MAX))


def bar_handles(value) -> int | None:
    """The bar's Handles field -> `set_handle_count`'s count: 0 (or less) = auto (None), else 4..12."""
    v = int(round(_finite(value, 0.0)))
    if v <= HANDLES_AUTO:
        return None
    return int(min(max(v, config.HANDLES_MIN), config.HANDLES_MAX))


def scale_factor(dx_px: float) -> float:
    """E + drag: the scale about the root from how far the mouse went right (px)."""
    p = min(max(_finite(dx_px, 0.0) / SCALE_DOUBLE_PX, -STEPS_MAX), STEPS_MAX)
    return float(min(max(2.0 ** p, SCALE_MIN), SCALE_MAX))


def wheel_width(width_cm: float, notches: float) -> float:
    p = min(max(_finite(notches, 0.0), -STEPS_MAX), STEPS_MAX)
    return clamp(_finite(width_cm, config.DRAWN_WIDTH_CM) * WHEEL_STEP ** p, WIDTH_MIN_CM, WIDTH_MAX_CM,
                 config.DRAWN_WIDTH_CM)


def signed_angle(a, b, n) -> float:
    """Degrees turning vector a into b about n (right-handed), both projected on the plane normal to n."""
    def dot(u, v):
        return sum(x * y for x, y in zip(u, v))

    def cross(u, v):
        return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    nn = math.sqrt(dot(n, n))
    if nn < 1e-12:
        return 0.0
    k = tuple(x / nn for x in n)
    pa = tuple(x - dot(a, k) * y for x, y in zip(a, k))
    pb = tuple(x - dot(b, k) * y for x, y in zip(b, k))
    if dot(pa, pa) < 1e-24 or dot(pb, pb) < 1e-24:
        return 0.0
    return math.degrees(math.atan2(dot(cross(pa, pb), k), dot(pa, pb)))


def is_drag(press_px, now_px) -> bool:
    return math.hypot(now_px[0] - press_px[0], now_px[1] - press_px[1]) >= DRAG_PX


def map_handle(k: int, count_from: int, count_to: int) -> int:
    """Handle k of a lock with `count_from` handles -> the same handle of one with `count_to`: the root and the
    tip map to the root and the tip, the others by their share of the lock."""
    if count_to <= 1 or count_from <= 1:
        return 0
    if k <= 0:
        return 0
    if k >= count_from - 1:
        return count_to - 1
    return int(min(max(round(k / (count_from - 1) * (count_to - 1)), 1), count_to - 2))


def nearest(dists: dict, limit: float):
    """The key with the smallest distance under `limit` (ties: the smaller key), None when none is."""
    best, got = limit, None
    for key in sorted(dists):
        d = dists[key]
        if d < best:
            best, got = d, key
    return got


# ---------------------------------------------------------------------------
# the pick model (Select / Edit, Houdini's modifiers, the undoable pick record)
# ---------------------------------------------------------------------------

def _ids(values: Iterable) -> list[int]:
    """Whole-number ids in their first order, each once (a bool or a fraction is dropped)."""
    out: list[int] = []
    for v in values or ():
        if isinstance(v, bool):
            continue
        try:
            f = float(v)
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(f) or int(f) != f:
            continue
        if int(f) not in out:
            out.append(int(f))
    return out


class Picks:
    """What is picked: `locks` (ids, in pick order) and `handles` ({lock id: [handle index...]}, only for picked
    locks). One change of it is one undo step ("MONO Grooming: Pick locks" / "Pick handles", `config.UNDO_PICK`),
    stored as `to_json()` in the node's hidden `config.PICKS_PARM`."""

    __slots__ = ("locks", "handles")

    def __init__(self, locks: Iterable = (), handles: dict | None = None) -> None:
        self.locks = _ids(locks)
        self.handles: dict[int, list[int]] = {}
        for lock, ks in (handles or {}).items():
            got = _ids([lock])
            if got and got[0] in self.locks:
                kept = sorted(k for k in _ids(ks) if k >= 0)
                if kept:
                    self.handles[got[0]] = kept

    def __eq__(self, other) -> bool:
        return isinstance(other, Picks) and self.locks == other.locks and self.handles == other.handles

    def __repr__(self) -> str:
        return f"Picks({self.locks!r}, {self.handles!r})"

    def copy(self) -> "Picks":
        return Picks(self.locks, self.handles)

    def handle_list(self) -> list[tuple[int, int]]:
        """(lock, handle) pairs, by lock in pick order."""
        return [(lk, k) for lk in self.locks for k in self.handles.get(lk, [])]

    def fit(self, counts: dict) -> "Picks":
        """The picks with handles past a lock's count (`counts` {lock: K}, after a handle count change or an undo)
        left out."""
        return Picks(self.locks, {lk: [k for k in ks if k < int(counts.get(lk, 0))] for lk, ks in self.handles.items()})

    def to_json(self) -> str:
        """Canonical text: the same picks always give the same text (a write of the same text is no undo step)."""
        import json
        return json.dumps({"locks": self.locks, "handles": {str(k): v for k, v in sorted(self.handles.items())}},
                          sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, text) -> "Picks":
        """The picks a parm holds; empty for "", None or anything not readable (never raises)."""
        import json
        try:
            raw = json.loads(text) if text else {}
        except (TypeError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        handles = raw.get("handles")
        return cls(raw.get("locks") if isinstance(raw.get("locks"), list) else (),
                   {k: v for k, v in handles.items() if isinstance(v, list)} if isinstance(handles, dict) else None)


def pick_mode(shift: bool = False, ctrl: bool = False) -> str:
    """Houdini's viewport rule: no modifier replaces, Shift adds, Ctrl removes, Ctrl + Shift toggles. (The panel's
    tree keeps Qt's Ctrl = toggle.)"""
    if shift and ctrl:
        return PICK_TOGGLE
    if ctrl:
        return PICK_REMOVE
    if shift:
        return PICK_ADD
    return PICK_REPLACE


def apply_pick(current: Iterable, hits: Iterable, mode: str) -> list:
    """The picks after `hits` (a click's one item, a box's items, [] for empty space) by `mode` (`PICK_MODES`).
    Order: what stays keeps its place, what comes is added in the order hit."""
    if mode not in PICK_MODES:
        raise ValueError(f"pick mode {mode!r}")
    cur, new = [], []
    for x in current:
        if x not in cur:
            cur.append(x)
    for x in hits:
        if x not in new:
            new.append(x)
    if mode == PICK_REPLACE:
        return new
    if mode == PICK_ADD:
        return cur + [x for x in new if x not in cur]
    if mode == PICK_REMOVE:
        return [x for x in cur if x not in new]
    return [x for x in cur if x not in new] + [x for x in new if x not in cur]


def _with_handles(picks: Picks, pairs: list) -> Picks:
    out: dict[int, list[int]] = {}
    for lk, k in pairs:
        out.setdefault(lk, []).append(k)
    return Picks(picks.locks, out)


OTHER_LOCK_HINT = "Double-click edits it (Shift: as well)"


def edit_switch(picks: Picks, hit: int | None, add: bool = False):
    """A double-click in Edit on lock `hit` (the user, 2026-12-09: "while editing one lock, double-clicking another lock
    should edit that lock straight away"). The picks to edit, or None (nothing to change):
    - another lock: it alone is edited, no handle picked; with `add` (Shift) it joins the edited locks, their picked
      handles kept;
    - one of several edited locks: that lock alone, its picked handles kept (`solo`, B7' item 12); with `add` nothing.
    The handle mode (Move / Section) and the view stay: only the picks change, one pick step as any pick."""
    if hit is None:
        return None
    hit = int(hit)
    if hit not in picks.locks:
        if add:
            return Picks(list(picks.locks) + [hit], {lk: list(v) for lk, v in picks.handles.items()})
        return Picks([hit], {})
    return None if add else solo(picks, hit)


def click_lock(step: str, picks: Picks, hit: int | None, shift: bool = False, ctrl: bool = False):
    """A click (no drag) on hair, `hit` the lock under it or None (empty space). Returns (picks, message).
    Select: the lock picked by the modifiers (`pick_mode`); a plain click on empty space picks nothing. Edit: the
    locks never change on a click (a double-click switches, `edit_switch`); a click on another lock says so; a plain
    click on empty space or on an edited lock's hair drops the picked handles."""
    mode = pick_mode(shift, ctrl)
    if step == STEP_EDIT:
        if hit is not None and int(hit) not in picks.locks:
            return picks.copy(), OTHER_LOCK_HINT
        if mode == PICK_REPLACE:
            return Picks(picks.locks), ""
        return picks.copy(), ""
    locks = apply_pick(picks.locks, [] if hit is None else [int(hit)], mode)
    return Picks(locks, picks.handles), ""


CLICK_AGAIN_PX = 3.0     # Pick through: a click this near the last one is "again at this spot"


def click_record(mouse, lock: int | None, step: str, picks: Picks | None = None) -> dict:
    """What a click on hair leaves for the next one (`click_walk`): where, the lock it hit, the step and the picks it
    left (None until written: then the next click never walks)."""
    return {"at": (float(mouse[0]), float(mouse[1])), "lock": lock, "step": step,
            "picks": None if picks is None else picks.copy()}


def click_walk(last: dict | None, mouse, step: str, picks: Picks):
    """Pick through: the lock a click at `mouse` walks past (the next one behind it), or None (the front one). Only a
    click again at the last click's spot, with nothing changed since: the same step and the picks that click left.
    t173 f1: the record never expired, so a double-click on a spot clicked minutes before walked on its first click
    (focus to the lock behind, or none) and the double-click then edited the front lock: two focus writes 4 ms apart."""
    if not last or last.get("picks") is None or last.get("step") != step or last["picks"] != picks:
        return None
    x, y = last["at"]
    if abs(x - float(mouse[0])) > CLICK_AGAIN_PX or abs(y - float(mouse[1])) > CLICK_AGAIN_PX:
        return None
    return last["lock"]


def click_handle(picks: Picks, lock: int, k: int, shift: bool = False, ctrl: bool = False) -> Picks:
    """A click on handle k of lock `lock` (an edited lock) in Edit: the handles picked by the modifiers."""
    if int(lock) not in picks.locks:
        return picks.copy()
    return _with_handles(picks, apply_pick(picks.handle_list(), [(int(lock), int(k))], pick_mode(shift, ctrl)))


def box_pick(step: str, picks: Picks, hits: Iterable, shift: bool = False, ctrl: bool = False) -> Picks:
    """A drag from empty space: Select picks the locks `hits` (`box_locks`), Edit the handles `hits` ((lock, k)
    pairs, `box_handles`; only of edited locks), by the modifiers."""
    mode = pick_mode(shift, ctrl)
    if step == STEP_EDIT:
        pairs = [(int(lk), int(k)) for lk, k in hits if int(lk) in picks.locks]
        return _with_handles(picks, apply_pick(picks.handle_list(), pairs, mode))
    return Picks(apply_pick(picks.locks, _ids(hits), mode), picks.handles)


def key_pick(step: str, picks: Picks, key_string: str, shown: Iterable[int] = (), counts: dict | None = None):
    """Ctrl + A: every shown lock (Select) or every handle of the edited locks (Edit, `counts` {lock: K}); "none" (the
    menu's Pick none): none. Returns the new picks, or None for any other key (B7': N / Shift + N went)."""
    k = key_name(key_string)
    if k == "none":
        return Picks(picks.locks) if step == STEP_EDIT else Picks()
    if k not in ALL_KEYS:
        return None
    if step == STEP_EDIT:
        return Picks(picks.locks, {lk: list(range(int((counts or {}).get(lk, 0)))) for lk in picks.locks})
    return Picks(shown, picks.handles)


def solo(picks: Picks, hit: int | None):
    """B7' item 12 (the user, 2026-12-03): a double-click in Edit with several locks on one of them edits that lock
    alone (its picked handles kept). The picks to edit, or None (one lock, or not one of the edited)."""
    if hit is None or int(hit) not in picks.locks or len(picks.locks) < 2:
        return None
    return Picks([int(hit)], {int(hit): list(picks.handles.get(int(hit), []))})


def step_event(step: str, picks: Picks, event: str, hit: int | None = None):
    """Select <-> Edit. `event`: "enter" (Select with locks picked -> Edit them), "double" (a double-click on lock
    `hit`: in Select, Edit that lock alone; in Edit, nothing here: `edit_switch` decides), "esc" (Edit -> Select
    with the picks kept; Select with locks picked -> none picked (B7', the user 2026-12-03); Select with none ->
    `STEP_OFF`). Returns (step, picks); the picks change only by a double-click or Esc in Select, each then one pick
    undo step."""
    if event == "esc":
        if step == STEP_EDIT:
            return STEP_SELECT, picks.copy()
        if picks.locks:
            return STEP_SELECT, Picks()
        return STEP_OFF, picks.copy()
    if event == "enter":
        if step == STEP_SELECT and picks.locks:
            return STEP_EDIT, picks.copy()
        return step, picks.copy()
    if event == "double":
        if step == STEP_SELECT and hit is not None:
            return STEP_EDIT, Picks([int(hit)], {int(hit): picks.handles.get(int(hit), [])})
        return step, picks.copy()
    raise ValueError(f"step event {event!r}")


def drag_targets(picks: Picks, lock: int, k: int, counts: dict):
    """What a drag of handle k of lock `lock` moves in Edit. Returns (picks after, {lock: [handles moved]}):
    - a picked handle: every picked handle (picks unchanged);
    - an unpicked handle while others are picked: it is picked alone and moved;
    - nothing picked: that handle, and with several edited locks the same handle of each (`map_handle`, the first
      state's rule; picks unchanged)."""
    lock, k = int(lock), int(k)
    pairs = picks.handle_list()
    if (lock, k) in pairs:
        moved: dict[int, list[int]] = {}
        for lk, kk in pairs:
            moved.setdefault(lk, []).append(kk)
        return picks.copy(), moved
    if pairs:
        return Picks(picks.locks, {lock: [k]}), {lock: [k]}
    K = int(counts.get(lock, 0))
    moved = {lk: [map_handle(k, K, int(counts.get(lk, 0)))] for lk in picks.locks if int(counts.get(lk, 0)) > 0}
    moved.setdefault(lock, [k])
    return picks.copy(), moved


def key_action(key_string: str, step: str, auto_repeat: bool = False) -> str | None:
    """What a key asks of Edit points (from `onKeyTransitEvent` down, or Esc from the filter): "esc", "enter",
    "all" (Ctrl + A), "less" / "more" (- / +, Edit only), else None (left to Houdini: T / R / E / Y are its handle
    modes, D its Display Options, N its own again since B7'). Auto-repeats ask nothing."""
    if auto_repeat:
        return None
    k = key_name(key_string)
    if k in FILTER_KEYS:
        return "esc"
    if k in ("enter", "return", "keypadenter", "kp_enter"):
        return "enter"
    if k in ALL_KEYS:
        return "all"
    for op, (keys, _hot, _label) in LOCK_OPS.items():
        if k in keys:
            return op
    if step == STEP_EDIT:
        step_n = handle_step(k)
        if step_n:
            return "less" if step_n < 0 else "more"
    return None


def filter_takes(key_string: str) -> bool:
    """The application key filter takes this key (Esc only, t91 S1: a filter on R saw each keystroke twice)."""
    return key_name(key_string) in FILTER_KEYS


# t164 (the user's reports via 077, 2026-12-09: T after drawing a lock, I over the viewport, both left the tool):
# Houdini's viewer binds T / R / E to its own Move / Rotate / Scale tools (`h.pane.gview.state.new_move` ...), Y to
# the handle's cycle and Q to "repeat the last tool". With the state's handle shown they switch the handle (Edit,
# `_place_handle` keeps it shown, parked when it is not wanted); with no handle shown (Select, Draw lock, our own
# drag) they start Houdini's tool and the grooming tool ends. I is the network editor's "jump" and Houdini's state
# changes run before the state sees the key, so the application filter takes them first.
HOUDINI_TOOL_KEYS = ("t", "r", "e", "y", "q")
ISOLATE_KEY = "i"
VIEWPORT_TAKE, VIEWPORT_ISOLATE = "take", "isolate"


def viewport_key(letter: str, tool: str, step: str, handle_shown: bool) -> str | None:
    """What the application filter does with a plain letter pressed over the viewer while the grooming tool is on:
    "isolate" (I: the picked locks, again every lock, as the panel's I), "take" (T / R / E / Y / Q while no handle of
    the state is shown and enabled: swallowed, Houdini's tool never starts), None (left to Houdini: its handle's
    T / R / E / Y). `handle_shown`: shown AND enabled (a parked handle is shown but disabled)."""
    if tool not in (TOOL_POINTS, TOOL_DRAW):
        return None
    k = (letter or "").lower()
    if k == ISOLATE_KEY:
        return VIEWPORT_ISOLATE if tool == TOOL_POINTS else VIEWPORT_TAKE
    if k in HOUDINI_TOOL_KEYS:
        if tool == TOOL_POINTS and step == STEP_EDIT and handle_shown and k != "q":
            return None
        return VIEWPORT_TAKE
    return None


def viewport_key_message(letter: str, tool: str, step: str) -> str:
    """The status line for a T / R / E / Y / Q the filter took."""
    k = (letter or "").lower()
    if k == "q":
        return "MONO Grooming: Q (repeat the last tool) is off while the tool is on"
    if tool == TOOL_DRAW:
        return "MONO Grooming: " + k.upper() + " is off while drawing a lock: Edit points (Enter) moves handles"
    if step != STEP_EDIT:
        return "MONO Grooming: " + k.upper() + " moves picked handles: Enter edits the picked locks first"
    return "MONO Grooming: " + k.upper() + ": pick a handle first"


# ---- the box: a lock is in it when its spine crosses it (the designer's proposal, t90) ----

def _box(box) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = (float(c) for c in box)
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def point_in_box(p, box) -> bool:
    if p is None:
        return False
    x0, y0, x1, y1 = _box(box)
    return x0 <= p[0] <= x1 and y0 <= p[1] <= y1


def segment_crosses_box(a, b, box) -> bool:
    """Segment a-b (screen px) meets the box (inside or across it): Liang-Barsky clipping."""
    x0, y0, x1, y1 = _box(box)
    dx, dy = b[0] - a[0], b[1] - a[1]
    lo, hi = 0.0, 1.0
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if p == 0:
            if q < 0:
                return False
            continue
        r = q / p
        if p < 0:
            lo = max(lo, r)
        else:
            hi = min(hi, r)
        if lo > hi:
            return False
    return True


def spine_in_box(points, box) -> bool:
    """A lock's spine on screen (points, None for one behind the camera, which breaks the line) crosses the box."""
    prev = None
    for p in points:
        if p is None:
            prev = None
            continue
        if point_in_box(p, box) or (prev is not None and segment_crosses_box(prev, p, box)):
            return True
        prev = p
    return False


def box_locks(spines: dict, box) -> list[int]:
    """The locks ({id: screen spine}) whose spine crosses the box, by id."""
    return [i for i in sorted(spines) if spine_in_box(spines[i], box)]


def box_handles(handles: dict, box) -> list[tuple[int, int]]:
    """The handles ({(lock, k): screen point or None}) inside the box, in (lock, k) order."""
    return [key for key in sorted(handles) if point_in_box(handles[key], box)]


# ---- handles on screen ----

def _scale(ui_scale) -> float:
    s = _finite(ui_scale, 1.0)
    return s if s > 0 else 1.0


def handle_pick_px(ui_scale: float = 1.0) -> float:
    """A handle's hit radius on screen (px): half its disc, `config.HANDLE_PX` x the UI scale (12 at 1, 18 at 1.5):
    its picture is its hit area. Where discs overlap the nearest centre wins (`nearest`)."""
    return config.HANDLE_PX * _scale(ui_scale) / 2.0


def handle_draw_radius() -> float:
    """The disc drawable's `radius` parm that draws `config.HANDLE_PX` x the UI scale px. No UI scale argument: Houdini
    scales a drawable's radius by its UI scale itself (t96), so one radius serves every scale (t97 nit 7 dropped the
    argument it ignored)."""
    return config.HANDLE_PX * config.HANDLE_DRAW_RATIO


def snap_tilt_deg(degrees: float, ctrl: bool = False) -> float:
    """A ring drag's angle (degrees), in `TILT_SNAP_DEG` steps while Ctrl is held."""
    d = _finite(degrees, 0.0)
    return round(d / TILT_SNAP_DEG) * TILT_SNAP_DEG if ctrl else d


# ---- hover ----

def deg_text(radians: float) -> str:
    d = round(math.degrees(_finite(radians, 0.0)), 1)
    return f"{d:g} deg" if d else "0 deg"


def lock_tooltip(info: dict, step: str = STEP_SELECT, editing: Iterable[int] = ()) -> str:
    """The tooltip of a lock under the mouse. `info`: {"id", "name", "edited", "count", "length_cm"}. Select: its
    name, edited or not, handles, length, then what a click does; Edit, over a lock not being edited: that Esc picks
    other locks."""
    name = str(info.get("name", ""))
    if step == STEP_EDIT and info.get("id") not in list(editing):
        return f"{name}\nDouble-click edits it; Shift + double-click edits it as well"
    facts = ["edited" if info.get("edited") else "not edited"]
    if info.get("count"):
        facts.append(f"{int(info['count'])} handles")
    if info.get("length_cm"):
        facts.append(cm_text(round(float(info["length_cm"]), 1)))
    if step == STEP_EDIT:
        return f"{name}\n" + ", ".join(facts)
    return (f"{name}\n" + ", ".join(facts) + "\nClick picks it; Shift adds, Ctrl removes, Ctrl + Shift toggles; "
            "double-click edits it")


def handle_tooltip(name: str, k: int, count: int, tilt_rad: float = 0.0, moved_cm: float = 0.0) -> str:
    """The tooltip of a handle under the mouse: "hair_base_15, handle 3 of 5", then its tilt and how far it moved
    (only when it did)."""
    head = f"{name}, " + ("root" if int(k) == 0 else f"handle {int(k) + 1} of {int(count)}")
    facts = []
    if abs(_finite(tilt_rad, 0.0)) > config.TILT_STILL:
        facts.append("tilt " + deg_text(tilt_rad))
    if _finite(moved_cm, 0.0) > 0.005:
        facts.append("moved " + cm_text(round(float(moved_cm), 2)))
    return head + ("\n" + ", ".join(facts) if facts else "")


# ---------------------------------------------------------------------------
# what the viewport says: HUD rows and values, the state bar
# ---------------------------------------------------------------------------

def handles_text(counts: Iterable[int], set_counts: Iterable) -> str:
    """"auto (4 to 6)", "auto (5)", "8" (the artist's own), "mixed" (some set, differing)."""
    counts = [int(c) for c in counts]
    sets = list(set_counts)
    if not counts:
        return ""
    own = [s for s in sets if s is not None]
    if own and len(own) == len(sets) and len(set(own)) == 1:
        return str(own[0])
    if own:
        return "mixed"
    lo, hi = min(counts), max(counts)
    return f"auto ({lo})" if lo == hi else f"auto ({lo} to {hi})"


def locks_text(n_locks: int, n_edited: int, names: Iterable[str] = ()) -> str:
    names = list(names)
    if n_locks <= 0:
        return "Select a lock"
    if n_locks == 1 and names:
        return names[0] + (", edited" if n_edited else "")
    return f"{n_locks}" + (f", {n_edited} edited" if n_edited else "")


# The user's pick 4 after the L1-L5 repro (2026-12-06): while the strands are narrowed to the picked locks (the others
# drawn as outlines), the viewport says so and how to see all; a lock shrinking under the picks read as hair vanishing.
SHOWN_ROW = "Strands"
SHOWN_NARROWED = "picked only: click empty space for all"
SHOWN_ALL = "every lock"


def narrowed_text(names: Iterable[str], n_all: int) -> str:
    """The Scene Viewer's prompt line while the panel draws only `names` (the picked locks) as strands, "" when it
    draws every lock: what is shown, what the rest is drawn as, and the keys that show all (the panel's Esc
    deselects, X turns X-ray off; both draw the whole groom)."""
    names = [str(n) for n in names]
    if not names or len(names) >= n_all:
        return ""
    what = names[0] if len(names) == 1 else (" and ".join(names) if len(names) == 2 else f"{len(names)} picked locks")
    rest = n_all - len(names)
    return (f"Strands of {what} only, the other {rest} lock{'s' if rest != 1 else ''} as outlines. "
            "Show all: Esc or X in the panel")


MODE_ROW = "Handle"          # its value names the mode; its key T / R / E / U; a choice graph under it
MODE_KEYS_TEXT = "T / R / E / U"
HUD_MODES = ("move", "rotate", "scale", "section")   # the choice graph's cells, in the keys' order
# note 28 (W2 builds it: Ctrl + click on the guide inserts a handle, Del removes the picked ones). The HUD shows the two
# rows only once the state does them, so it never lists a key that does nothing; the state does both (075's check).
HANDLES_IN_PLACE = True
TOOL_KEYS = {TOOL_DRAW: "L", TOOL_PAINT: "B"}       # P5 (the user, 2026-12-05): free viewport keys, hotkeys of the state
# P3 Pen: in Draw, O turns the Pen on / off. Not P (lead 105's GUI find, 2026-12-12): P is Houdini's floating
# parameter pane in the Scene Viewer (`h.pane.gview.operation_parameters`) and never reached the state. O is bound in no
# Scene Viewer context of Houdini 22's defaults (`HotkeyDefaultBindings.json`: h, h.pane, h.pane.gview.*) and by no
# MONO Grooming state (L Draw, B Paint, U Section, I isolate, F frame), and sits beside P. Enter
# (`h.pane.gview.accept`) and Backspace (`h.pane.gview.operator_menu`) are Houdini's there too, so the points state's
# application filter takes all three over the viewer while Draw is on (`pen_viewport_key`), as it takes I / T / R / E.
PEN_KEY = "O"
PEN_FINISH_KEYS = ("enter", "return", "keypadenter", "kp_enter")
PEN_BACK_KEYS = ("backspace",)


def pen_key(key_string: str) -> str | None:
    """What a key does in Draw for the Pen: "toggle" (P), "finish" (Enter), "back" (Backspace: the last handle goes),
    else None."""
    k = key_name(key_string)
    if k == PEN_KEY.lower():
        return "toggle"
    if k in PEN_FINISH_KEYS:
        return "finish"
    if k in PEN_BACK_KEYS:
        return "back"
    return None


def pen_viewport_key(letter: str, tool: str, in_progress: bool) -> str | None:
    """What the application filter does with O / Enter / Backspace over the viewer (`letter`: "o", "enter",
    "backspace"): "toggle" (O in Draw), "finish" / "back" (Enter / Backspace while a pen lock is in progress), else None
    (left to Houdini)."""
    if tool != TOOL_DRAW:
        return None
    k = (letter or "").lower()
    if k == PEN_KEY.lower():
        return "toggle"
    if in_progress and k in PEN_FINISH_KEYS:
        return "finish"
    if in_progress and k in PEN_BACK_KEYS:
        return "back"
    return None


SHELL_FILTER_KEYS = ("p", "enter", "backspace", "delete")


def shell_viewport_key(letter: str, shell_tool_on: bool) -> str | None:
    """What the application filter does with a key over the viewer while the Shell tool is on: its name for
    `grooming_loft_state.key` for P (the part), Enter, Backspace and Del, which Houdini 22 binds in the Scene Viewer
    (floating parameter pane, accept, operator menu, delete) and which would run instead (lead 105, 2026-12-12);
    else None. Esc is the Esc filter's own."""
    k = (letter or "").lower()
    return k if shell_tool_on and k in SHELL_FILTER_KEYS else None


def _rows(*groups) -> list[dict]:
    """HUD rows from groups (lists of rows), a divider between two groups (note 15: what you edit and its state, the
    gestures of the mode, picking, then the tools and Esc; one action a row)."""
    out: list[dict] = []
    for g in groups:
        g = [r for r in g if r]
        if not g:
            continue
        if out:
            out.append({"type": "divider"})
        out.extend(g)
    return out


def _rest_rows(rest_note: str) -> list[dict]:
    """Note 54: a tool started in Anim puts the node in Rest; the first row says so while the tool is on."""
    return [{"id": "rest", "label": "Rest", "value": ""}] if rest_note else []


def _tools_rows() -> list[dict]:
    return [{"id": "to_draw", "label": "Draw lock", "key": TOOL_KEYS[TOOL_DRAW]},
            {"id": "to_paint", "label": "Paint", "key": TOOL_KEYS[TOOL_PAINT]}]


def hud_template(tool: str, step: str = STEP_SELECT, mode: str | None = None, rest_note: str = "",
                 shell: str = "", pen: bool = False, pen_need: str = "") -> dict:
    """The HUD's rows of a tool and, for Edit points, of its step and handle mode (set on entering and when any of
    them changes; `hud_values` fills them). `shell`: Draw lands on this hair shell (D4), its layer a row with - / +. Grouped (note 15, the user's yes on P4, 2026-12-05): what you edit and its
    state, the gestures of this mode, picking, the tools, Esc; one action a row. Keys live here and in tooltips, not on
    the panel (t90: no key chips)."""
    rest = _rest_rows(rest_note)
    if tool == TOOL_DRAW and pen and shell:
        # P3 Pen (mockup A): one click a handle, the first the root
        return {"title": "MONO Grooming", "desc": f"Draw lock: Pen on {shell}", "icon": "SOP_curve", "rows": _rows(
            rest + [{"id": "width", "label": "Width", "key": "mousewheel", "value": ""},
                    {"id": "thickness", "label": "Depth", "value": ""},
                    {"id": "taper", "label": "Tip taper", "value": ""}],
            [{"id": "place", "label": "Place a handle (1st: the root)", "key": "LMB"},
             {"id": "move", "label": "Move a placed handle", "key": "LMB drag"},
             {"id": "remove", "label": "Remove a handle: Ctrl + click it", "key": "LMB"},
             {"id": "back", "label": "Remove the last", "key": "Backspace"},
             {"id": "layer", "label": "Layer", "key": "- / +", "value": ""}],
            [{"id": "finish", "label": "Finish the lock", "key": "Enter / double-click"},
             {"id": "pen", "label": "Pen off: drag strokes", "key": PEN_KEY},
             {"id": "last", "label": "Last", "value": ""}],
            [{"id": "to_paint", "label": "Paint", "key": TOOL_KEYS[TOOL_PAINT]},
             {"id": "esc", "label": "Cancel this lock, then Done", "key": "esc"}])}
    if tool == TOOL_DRAW and pen and pen_need:
        # the Pen with nothing to draw on (no scalp wired): say so, never draw a plain lock in its place
        return {"title": "MONO Grooming", "desc": "Draw lock: Pen", "icon": "SOP_curve", "rows": _rows(
            rest + [{"id": "pen_need", "label": pen_need, "value": ""}],
            [{"id": "pen", "label": "Pen off: drag strokes", "key": PEN_KEY},
             {"id": "last", "label": "Last", "value": ""}],
            [{"id": "to_paint", "label": "Paint", "key": TOOL_KEYS[TOOL_PAINT]},
             {"id": "esc", "label": "Done", "key": "esc"}])}
    if tool == TOOL_DRAW and pen:
        # the Pen with no shell (the user, 2026-12-12): the root on the scalp, handles on the view plane
        return {"title": "MONO Grooming", "desc": "Draw lock: Pen on the view plane", "icon": "SOP_curve",
                "rows": _rows(
            rest + [{"id": "width", "label": "Width", "key": "mousewheel", "value": ""},
                    {"id": "thickness", "label": "Depth", "value": ""},
                    {"id": "taper", "label": "Tip taper", "value": ""}],
            [{"id": "place", "label": "Place a handle (1st: the root on the scalp)", "key": "LMB"},
             {"id": "move", "label": "Move a placed handle (orbit for depth)", "key": "LMB drag"},
             {"id": "remove", "label": "Remove a handle: Ctrl + click it", "key": "LMB"},
             {"id": "back", "label": "Remove the last", "key": "Backspace"},
             {"id": "layer", "label": "Layer: needs a shell", "key": "- / +"}],
            [{"id": "finish", "label": "Finish the lock", "key": "Enter / double-click"},
             {"id": "pen", "label": "Pen off: drag strokes", "key": PEN_KEY},
             {"id": "last", "label": "Last", "value": ""}],
            [{"id": "to_paint", "label": "Paint", "key": TOOL_KEYS[TOOL_PAINT]},
             {"id": "esc", "label": "Cancel this lock, then Done", "key": "esc"}])}
    if tool == TOOL_DRAW:
        return {"title": "MONO Grooming", "desc": "Draw lock", "icon": "SOP_curve", "rows": _rows(
            rest + [{"id": "width", "label": "Width", "key": "mousewheel", "value": ""},
                    {"id": "thickness", "label": "Depth", "value": ""},
                    {"id": "taper", "label": "Tip taper", "value": ""}],
            ([{"id": "draw", "label": f"Draw a lock on {shell}", "key": "LMB drag"},
              {"id": "layer", "label": "Layer", "key": "- / +", "value": ""},
              {"id": "pen", "label": "Pen: a handle a click", "key": PEN_KEY}] if shell else
             [{"id": "draw", "label": "Draw a lock from the skin", "key": "LMB drag"}]),
            [{"id": "last", "label": "Last", "value": ""}],
            [{"id": "to_paint", "label": "Paint", "key": TOOL_KEYS[TOOL_PAINT]},
             {"id": "esc", "label": "Done", "key": "esc"}])}
    if step == STEP_EDIT:
        state = rest + [
            {"id": "locks", "label": "Editing", "value": ""},
            {"id": "picked", "label": "Picked handles", "value": ""},
            {"id": "mode", "label": MODE_ROW, "key": MODE_KEYS_TEXT, "value": ""},
            {"id": "mode_g", "type": "choicegraph", "count": len(HUD_MODES)},
        ]
        in_place = ([{"id": "insert", "label": "Insert a handle: Ctrl + click the guide", "key": "LMB"},
                     {"id": "delete", "label": "Remove the picked handles", "key": "Del"}]
                    if HANDLES_IN_PLACE else [])
        picking = [{"id": "pick", "label": "Pick a handle", "key": "LMB"},
                   {"id": "pick_add", "label": "Add (Shift) / remove (Ctrl)", "key": "LMB"},
                   {"id": "all", "label": "All handles", "key": "Ctrl+A"},
                   {"id": "none", "label": "None: click empty space", "key": "LMB"}]
        esc = [{"id": "esc", "label": "Back to picking locks", "key": "esc"}]
        if mode == SECTION_MODE:
            return {"title": "MONO Grooming", "desc": "Edit points: Section", "icon": "SOP_edit", "rows": _rows(
                state + [{"id": "handles", "label": "Handles", "key": "- / +", "value": ""},
                         {"id": "falloff", "label": "Falloff", "key": "[ / ]", "value": ""}],
                [{"id": "tilt", "label": "Tilt", "key": "LMB drag", "value": ""},
                 {"id": "tilt_snap", "label": "Tilt in 15 deg steps: hold Ctrl", "key": "LMB drag"},
                 {"id": "width", "label": "Width \u00d7: hold Shift", "key": "LMB drag", "value": ""},
                 {"id": "thick", "label": "Depth \u00d7: hold Ctrl+Shift", "key": "LMB drag", "value": ""}] + in_place,
                picking, esc)}
        return {"title": "MONO Grooming", "desc": "Edit points", "icon": "SOP_edit", "rows": _rows(
            state + [{"id": "orient", "label": "Orientation", "key": "right-click", "value": ""},
                     {"id": "handles", "label": "Handles", "key": "- / +", "value": ""}],
            [{"id": "move", "label": "Move the picked: drag a handle", "key": "LMB drag"},
             {"id": "ops", "label": "Paste shape on the picked", "key": "Ctrl+Shift+V"},
             {"id": "solo", "label": "Edit another lock", "key": "double-click"},
             # v0.3: tilt, width and thickness are dragged in Section mode (U), not on the rings here
             {"id": "section", "label": "Tilt, width, depth: Section mode", "key": "U"}] + in_place,
            picking + [{"id": "box", "label": "Box", "key": "LMB drag"}], esc)}
    return {"title": "MONO Grooming", "desc": "Edit points: pick locks", "icon": "SOP_edit", "rows": _rows(
        rest + [{"id": "locks", "label": "Picked locks", "value": ""},
                {"id": "shown", "label": SHOWN_ROW, "value": ""},
                {"id": "through", "label": "Pick through", "key": "right-click", "value": ""}],
        [{"id": "enter", "label": "Edit the picked", "key": "enter"},
         {"id": "double", "label": "Edit one lock", "key": "double-click"},
         {"id": "dup", "label": "Duplicate", "key": "Ctrl+D"},
         {"id": "copy", "label": "Copy / paste lock", "key": "Ctrl+C / Ctrl+V"},
         {"id": "remove", "label": "Remove", "key": "Del"}],
        [{"id": "pick", "label": "Pick a lock", "key": "LMB"},
         {"id": "pick_add", "label": "Add (Shift) / remove (Ctrl)", "key": "LMB"},
         {"id": "box", "label": "Box", "key": "LMB drag"},
         {"id": "all", "label": "All locks", "key": "Ctrl+A"},
         {"id": "none", "label": "None: click empty space", "key": "LMB"}],
        _tools_rows() + [{"id": "esc", "label": "Done", "key": "esc"}])}


def cm_text(x: float) -> str:
    return f"{float(x):g} cm"


def hud_values(rec: ToolRecord, locks: dict | None = None, picks: Picks | None = None,
               narrowed: bool = False, layer: str = "") -> dict:
    """The HUD's values for the record, the locks shown ({id: {"name", "edited", "count", "count_set", "tilt"}},
    "tilt" the handles' tilts in radians) and the picks: per step the rows of `hud_template(rec.tool, rec.step)`.
    `narrowed`: only the picked locks are drawn as strands (pick 4: the Strands row says so and how to see all)."""
    rest = {"rest": rec.rest_note} if rec.rest_note else {}
    if rec.tool == TOOL_DRAW:
        return {"width": cm_text(round(rec.width_cm, 2)), "thickness": cm_text(round(rec.thick_cm, 2)),
                "taper": f"{rec.taper:g}", "last": rec.message[:60], **rest, **({"layer": layer} if layer else {})}
    locks = locks or {}
    rows = [locks[i] for i in rec.lock_ids if i in locks]
    text = locks_text(len(rows), sum(1 for r in rows if r.get("edited")), [r.get("name", "") for r in rows])
    if rec.step != STEP_EDIT:
        return {"locks": text, "shown": SHOWN_NARROWED if narrowed else SHOWN_ALL,
                "through": "on" if rec.through else "off (front only)", **rest}
    pairs = picks.handle_list() if picks is not None else []
    tilts = []
    for lk, k in pairs:
        got = list((locks.get(lk) or {}).get("tilt") or ())
        tilts.append(float(got[k]) if k < len(got) else 0.0)
    if not tilts:
        tilt = ""
    elif max(tilts) - min(tilts) <= config.TILT_STILL:
        tilt = deg_text(tilts[0])
    else:
        tilt = "mixed"
    mode = drag_mode(rec.mode, rec.held)
    return {"locks": text, "picked": str(len(pairs)) if pairs else "none",
            "mode": MODE_LABELS[mode] + (" (next drag)" if rec.held else ""), **rest,
            "mode_g": HUD_MODES.index(rec.mode) if rec.mode in HUD_MODES else 0, "tilt": tilt,
            "orient": ORIENT_LABELS.get(rec.orient, "World"), "section": "", "width": "", "thick": "",
            "falloff": falloff_text(rec.falloff),
            "handles": handles_text([r.get("count", 0) for r in rows], [r.get("count_set") for r in rows])}


def hud_ids(template: dict | None) -> set:
    """The ids a HUD template has rows for (Houdini raises KeyError for a value of any other id)."""
    return {r["id"] for r in (template or {}).get("rows", ()) if "id" in r}


def hud_send(on_screen: dict | None, rec: ToolRecord, values: dict, want: dict | None = None
             ) -> tuple[dict | None, dict]:
    """What to send the HUD for `values` (note 26): (the template to send first, or None when the one `on_screen` is
    already the record's), and the values kept to that template's ids. The record's tool / step / mode can change
    without a template switch (the panel, Draw lock ending, an undo); Houdini then raised KeyError 'locks' on every
    update ('through' in B7'), so the template follows the record here, whoever changed it."""
    want = want if want is not None else hud_template(rec.tool, rec.step, rec.mode, rec.rest_note)
    ids = hud_ids(want)
    return (None if want == on_screen else want), {k: v for k, v in values.items() if k in ids}


def hud_plan(viewer_state: str | None, ours: str, on_screen: dict | None, rec: ToolRecord, values: dict,
             want: dict | None = None) -> tuple[dict | None, dict | None, dict | None]:
    """What `show` sends the viewer's HUD: (template to send first or None, values or None, the template on screen
    after). The HUD belongs to the viewer's current state: while that is not this tool (`ours`), nothing goes out and
    nothing is known to be on screen, so the template goes up again first when the tool is back. The user's test
    (2026-12-09, Helen, PR #88 to 053988b alike): the viewer was back in sopview while the module still held the
    state (entered twice, left once), and every `show` sent the Edit rows to sopview's HUD: KeyError 'locks' on
    each one. `want`: another template than the record's (the Cap tool's, `cap_tool.hud_template`)."""
    if viewer_state != ours:
        return None, None, None
    template, kept = hud_send(on_screen, rec, values, want)
    return template, kept, (template if template is not None else on_screen)


def falloff_text(n: int) -> str:
    return "off" if not n else f"{int(n)} handle{'s' if int(n) != 1 else ''} each side"


# ---- Section mode (v0.3 B3, the user's pick A): a drag anywhere ----

def section_drag(dx_px: float, shift: bool = False, ctrl: bool = False, ui_scale: float = 1.0) -> tuple[str, float]:
    """What a sideways drag of `dx_px` asks in Section mode: ("tilt", degrees) by default (SECTION_PX_PER_DEG px a
    degree, Ctrl: TILT_SNAP_DEG steps), ("width", factor) with Shift, ("thick", factor) with Ctrl + Shift (2 ^ (dx /
    SECTION_PX_PER_X2 px), within config.SECTION_RANGE). Right is more."""
    scale = max(_finite(ui_scale, 1.0), 0.1)
    dx = _finite(dx_px, 0.0) / scale
    if shift:
        lo, hi = config.SECTION_RANGE
        f = min(max(2.0 ** min(max(dx / SECTION_PX_PER_X2, -60.0), 60.0), lo), hi)   # a huge drag must not overflow
        return ("thick" if ctrl else "width"), round(f, 4)
    return "tilt", snap_tilt_deg(dx / SECTION_PX_PER_DEG, ctrl)


def tip_after(share: float, factor: float) -> float:
    """t225: a measured lock's tip share after a viewport drag that would multiply a width by `factor`: added, not
    multiplied (a point times anything is a point), config.TIP_PER_X2 for a doubling, kept within config.TIP_RANGE."""
    lo, hi = config.TIP_RANGE
    f = max(_finite(factor, 1.0), 1e-6)
    return round(min(max(float(share) + config.TIP_PER_X2 * math.log2(f), lo), hi), 4)


def section_tag(which: str, value: float, n_picked: int = 0, falloff: int = 0, tip: float | None = None) -> str:
    """The value shown at the cursor during a section drag: "Tilt +35 deg", "Width x1.3"; then what else it reaches.
    `tip` (t225): only tips of measured locks are picked: the first one's share now, "Tip width 0.5"."""
    if tip is not None and which != "tilt":
        head = f"Tip {'width' if which == 'width' else 'depth'} {_finite(tip, 0.0):.2f}"
        return head + (f"  ({int(n_picked)} tips)" if n_picked > 1 else "")
    if which == "tilt":
        v = round(_finite(value, 0.0), 1)
        head = f"Tilt {'+' if v > 0 else ''}{v:g} deg"
    else:
        head = f"{'Width' if which == 'width' else 'Depth'} x{_finite(value, 1.0):.2f}"
    more = []
    if n_picked > 1:
        more.append(f"{int(n_picked)} handles")
    if falloff:
        more.append(f"falloff {int(falloff)}")
    return head + ("  (" + ", ".join(more) + ")" if more else "")


def lock_tilt_signs(pairs, signs: dict, lead=None) -> dict:
    """{lock: sign} of a Section tilt drag: ONE sign a lock for the whole drag, the dragged handle's (`lead`) on its lock,
    else the lock's first picked handle's (`signs`, the view's per handle, note 8). Every handle the drag moves on that
    lock, the falloff's neighbours too, turns the same way: each neighbour's own view sign made a falloff drag twist
    the lock (083's rerun, s17: handle 0 +10 deg while 1-3 went -20 / -30 / -20)."""
    out: dict = {}
    if lead is not None and tuple(lead) in signs:
        out[lead[0]] = signs[tuple(lead)]
    for i, k in pairs:
        if i not in out and (i, k) in signs:
            out[i] = signs[(i, k)]
    return out


def falloff_weights(pairs, counts: dict, n: int) -> dict:
    """{(lock, k): weight}: the picked handles 1, and with falloff `n` the handles up to n places from a picked one on
    the same lock 1 - d / (n + 1) (the largest when two picks reach one). `counts`: {lock: handle count}."""
    out: dict = {}
    n = int(clamp(n, 0, FALLOFF_MAX, 0))
    for lk, k in pairs:
        lk, k = int(lk), int(k)
        out[(lk, k)] = 1.0
    for lk, k in list(out):
        count = int(counts.get(lk, 0))
        for d in range(1, n + 1):
            w = 1.0 - d / (n + 1.0)
            for j in (k - d, k + d):
                if 0 <= j < count and out.get((lk, j), 0.0) < w:
                    out[(lk, j)] = w
    return out


def bar_values(rec: ToolRecord, locks: dict | None = None) -> dict:
    """The state bar's parm values for the record (Handles: the shared own count, else 0 = auto)."""
    locks = locks or {}
    sets = {locks[i].get("count_set") for i in rec.lock_ids if i in locks}
    handles = next(iter(sets)) if len(sets) == 1 and None not in sets else HANDLES_AUTO
    return {"drag_mode": MODES.index(rec.mode), "handles": int(handles or HANDLES_AUTO),
            "width": float(rec.width_cm), "thickness": float(rec.thick_cm), "taper": float(rec.taper)}


def bar_visible(tool: str) -> dict:
    """Which bar parms show for a tool."""
    return {parm: (shown_for == tool) for _f, parm, _l, shown_for in BAR}


def field_change(parm: str, value, rec: ToolRecord) -> dict:
    """What a bar parm the artist changed asks: {"mode": ...} / {"handles": count or None} / {"width_cm": ...}...;
    {} when it is the value the record has (the bar written from the record must not set it again)."""
    if parm == "drag_mode":
        try:
            i = int(round(float(value)))
        except (TypeError, ValueError):
            i = MODES.index(value) if value in MODES else -1
        if not 0 <= i < len(MODES) or MODES[i] == rec.mode:
            return {}
        return {"mode": MODES[i]}
    if parm == "handles":
        return {"handles": bar_handles(value)}
    field = {"width": "width_cm", "thickness": "thick_cm", "taper": "taper", "smooth": "smooth",
             "draw_handles": "draw_handles", "pen": "pen"}.get(parm)
    if field is None:
        return {}
    new = normal_fields({field: value}, rec)[field]
    return {} if math.isclose(new, getattr(rec, field), abs_tol=1e-6) else {field: new}


def field_echo(parm: str, value, rec: ToolRecord) -> bool:
    """t172c: True when a bar parm's change is Houdini echoing what the record already holds (the state's own write
    of the toolbar, `_show_toolbar`), not something to show again. False for a value the record refused (a taper of
    5 kept at 1: the toolbar must show the true value again) and for parms that are not fields.
    The user saw Houdini's CPU high and its status line flicker with Edit points idle. The hidden Tip taper field,
    written on every show, came back as a parm change of the same value, and the state showed again for it: ~225
    events a second, 19 shows a second (each a viewport and HUD redraw).
    The Tool menu too (t199 OL23), as its token or its index: with the record in Select and the viewer still in the
    node's state, its echo dropped `bar_put` and showed again, 16-18 times a second."""
    if parm == "tool":
        if isinstance(value, str) and value in TOOLS:
            return value == rec.tool
        try:
            i = int(round(float(value)))
        except (TypeError, ValueError, OverflowError):
            return False
        return 0 <= i < len(TOOLS) and TOOLS[i] == rec.tool
    if parm == "drag_mode":
        try:
            i = int(round(float(value)))
        except (TypeError, ValueError):
            i = MODES.index(value) if value in MODES else -1
        return 0 <= i < len(MODES) and MODES[i] == rec.mode
    field = {"width": "width_cm", "thickness": "thick_cm", "taper": "taper", "smooth": "smooth",
             "draw_handles": "draw_handles", "pen": "pen"}.get(parm)
    if field is None:
        return False
    try:
        given = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(given) and math.isclose(given, float(getattr(rec, field)), abs_tol=1e-6)


# ---- the operation toolbar (W1, P3 T, notes 1, 2, 16, 29): the four tools, then the tool's own parameters ----
# Houdini's own toolbar above the viewport (`bindParameter`): the panel lost its Tool bar and Edit points strip. Each
# entry: (parm, kind, label, help, shown for). Kinds: "tools" (the menu as an icon strip), "toggle", "int", "float",
# "text" (a field that can read "mixed"), "button". Shown for: a set of "<tool>/<step>" keys (Edit points' Edit step
# only with locks to edit, "points/edit"; its Select step "points/select"; "draw"; every tool "*").
TOOL_ITEMS = ((TOOL_SELECT, "Select", "SOP_xform"), (TOOL_POINTS, "Edit points", "SOP_edit"),
              (TOOL_DRAW, "Draw lock", "SOP_curve"), (TOOL_PAINT, "Paint", "SOP_attribpaint"))
TOOLBAR = (
    ("tool", "tools", "Tool",
     "The tool that has the viewport: Select, Edit points (Enter), Draw lock (L), Paint (B; needs one paint layer"
     " selected in the panel)", {"*"}),
    ("through", "toggle", "Pick through",
     "On: a click or box picks the locks behind the front ones too. Off: only what you see (Houdini's Select Visible"
     " Only)", {"points/select"}),
    ("section", "toggle", "Section",
     "Section mode (U): drag anywhere to tilt the picked handles, Shift + drag width, Ctrl + Shift + drag depth."
     " Off: Houdini's handle moves, rotates or scales them (T / R / E)", {"points/edit"}),
    ("redraw", "toggle", "Redraw",
     "The next drag on a handle redraws the lock from there (once, then back to the handle's mode)", {"points/edit"}),
    ("handles", "int", "Handles",
     "Handles on each edited lock (- / + in the viewport). Auto: one every 8 cm, 4 to 12", {"points/edit"}),
    ("handles_auto", "toggle", "Auto",
     "Handles by the lock's length (one every 8 cm, 4 to 12). Off keeps the number above", {"points/edit"}),
    ("tilt", "text", "Tilt deg",
     "The picked handles' tilt in degrees (type a value; \"mixed\" when they differ). In Section mode a drag does"
     " the same", {"points/edit"}),
    ("reset_tilt", "button", "Reset tilt", "The picked handles back to no tilt, one undo step", {"points/edit"}),
    ("width_x", "text", "Width \u00d7",
     "The picked handles' width, times the measured one (1 = as measured). On a measured lock's last handle the tip:"
     " 0 gathered to a point, 1 as wide as the lock before it", {"points/edit"}),
    ("thick_x", "text", "Depth \u00d7",
     "The picked handles' depth, times the measured one (1 = as measured). On a measured lock's last handle the tip:"
     " 0 gathered to a point, 1 as deep as the lock before it", {"points/edit"}),
    ("reset_shape", "button", "Reset shape",
     "The edited locks back to their measured spine (a drawn lock: the curve as drawn), one undo step",
     {"points/edit"}),
    ("width", "float", "Width", "The next lock's width, cm (the mouse wheel too)", {"draw"}),
    ("thickness", "float", "Depth", "The next lock's depth, cm", {"draw"}),
    ("taper", "float", "Tip taper",
     "The next lock's tip: the share of its width left there, 0 pointed, 1 as wide as the root", {"draw"}),
    ("smooth", "float", "Smooth",
     "On a shell: how much of the hand's sideways jitter a stroke loses, 0 none, 1 most (the shell keeps its depth)",
     {"draw"}),
    ("draw_handles", "int", "Handles",
     "The next lock's handles, 4 to 12; 0 = Auto (the fewest that keep the stroke within 2.5 mm)", {"draw"}),
    ("curve", "menu", "Curve",
     "The lock's curve: Through points (the curve runs through every handle), Smooth (a cubic B-spline the handles"
     " pull on, never a kink) or Bezier (each handle has two arms; with the Pen a click-drag pulls them out). In Draw"
     " lock: the next lock's; in Edit points: the edited drawn locks' (their shape kept as closely as it can)",
     {"draw", "points/edit"}),
    ("pen", "toggle", "Pen",
     "O; on the picked shell, else on the view plane: each click places a handle, the first the root; drag a placed"
     " one to move it, Backspace removes the last, Enter or a double-click finishes, Esc cancels. Off: a drag draws the lock", {"draw"}),
)
TOOLBAR_PARMS = tuple(e[0] for e in TOOLBAR)


CURVE_ITEMS = tuple((k, lock_curve.LABELS[k]) for k in lock_curve.KINDS)


def curve_value(value) -> str | None:
    """t250: a Curve menu value (its token or index) as a kind, None for anything else."""
    if isinstance(value, str) and value in lock_curve.KINDS:
        return value
    try:
        i = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return None
    return lock_curve.KINDS[i] if 0 <= i < len(lock_curve.KINDS) else None


def curve_index(value) -> int:
    """t250: a Curve value as the toolbar menu's record holds it, its item number (Houdini keeps a menu's value as
    one; anything that is no kind is item 0, Through points)."""
    kind = curve_value(value)
    return lock_curve.KINDS.index(kind) if kind is not None else 0


def curve_shown(rec: ToolRecord, locks: dict | None = None) -> str:
    """t250: what the Curve menu shows: in Edit points the edited drawn locks' kind (the first one's when they
    differ), else the next lock's."""
    if rec.tool == TOOL_POINTS and locks:
        for i in rec.lock_ids:
            h = locks.get(i) or {}
            if h.get("drawn"):
                return h.get("kind") or lock_curve.THROUGH
    return rec.curve_kind


def toolbar_key(tool: str, step: str = STEP_SELECT, has_locks: bool = True) -> str:
    if tool == TOOL_POINTS:
        return "points/edit" if step == STEP_EDIT and has_locks else "points/select"
    return tool


def toolbar_visible(tool: str, step: str = STEP_SELECT, has_locks: bool = True) -> dict:
    """{parm: shown} for the tool in hand (the toolbar keeps its place per tool: nothing comes and goes while one tool
    is on, except Edit points' two steps)."""
    key = toolbar_key(tool, step, has_locks)
    return {parm: ("*" in where or key in where) for parm, _k, _l, _h, where in TOOLBAR}


def toolbar_values(rec: ToolRecord, strip: dict | None = None, locks: dict | None = None) -> dict:
    """{parm: value} for the toolbar: the record (tool, Section, Pick through, the next lock), the panel's strip
    (`controller.tool_strip`: handles, tilt, width x, thickness x as the panel showed them) when there is one. A text
    field shows "mixed" when the picked handles differ, "" when none is picked."""
    strip = strip or {}
    bar = bar_values(rec, locks)
    out = {"tool": rec.tool, "through": bool(rec.through), "section": rec.mode == SECTION_MODE,
           "redraw": rec.held == "redraw", "handles": int(bar["handles"]), "handles_auto": True,
           "width": bar["width"], "thickness": bar["thickness"], "taper": bar["taper"],
           "smooth": float(rec.smooth), "draw_handles": int(rec.draw_handles), "pen": bool(rec.pen),
           "curve": curve_shown(rec, locks),
           "tilt": "", "width_x": "", "thick_x": ""}
    h = strip.get("handles") or {}
    if h:
        out["handles_auto"] = not h.get("own")
        try:
            out["handles"] = int(str(h.get("text", "")).split()[-1].strip("()")) if h.get("own") else out["handles"]
        except (ValueError, IndexError):
            pass
    if "held" in strip:
        out["redraw"] = strip.get("held") == "redraw"
    for parm, key in (("tilt", "tilt"), ("width_x", "width"), ("thick_x", "thick")):
        got = strip.get(key) or {}
        out[parm] = "mixed" if got.get("mixed") else str(got.get("text", ""))
    return out


def toolbar_enabled(strip: dict | None = None) -> dict:
    """{parm: enabled}: the handle fields need picked handles, Reset shape an edited lock (the strip says how many)."""
    strip = strip or {}
    n_tilt = int((strip.get("tilt") or {}).get("n", 0))
    return {"tilt": bool(n_tilt), "reset_tilt": bool(n_tilt), "width_x": bool((strip.get("width") or {}).get("n")),
            "thick_x": bool((strip.get("thick") or {}).get("n")), "reset_shape": bool((strip.get("reset") or {}).get("n"))}


def toolbar_text(value) -> str:
    """A value as `_setCurrentStateParm` takes it (text; t115 spike: the toolbar shows it at once)."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        return repr(value)
    return str(value)


def toolbar_change(parm: str, value, now: dict) -> list[tuple]:
    """What a toolbar parm the artist changed asks: controller calls `(name, *args)`, the same the panel's buttons make
    (one code path); [] when it is what the toolbar already shows (written from the record) or not a toolbar parm.
    Pick through, Handles and the next lock's fields are the state's own (`field_change`), not listed here."""
    if parm == "tool":
        tool = value
        if not isinstance(value, str) or value not in TOOLS:
            try:
                tool = TOOLS[int(round(float(value)))]
            except (TypeError, ValueError, IndexError):
                return []
        return [] if tool == now.get("tool") else [("set_tool", tool)]
    if parm in ("section", "redraw", "handles_auto"):
        on = bool(value) if not isinstance(value, str) else value.strip().lower() in ("1", "on", "true")
        if on == bool(now.get(parm)):
            return []
        if parm == "handles_auto":
            return [("handles_auto",)] if on else []      # off alone changes nothing: a number sets an own count
        return [("toggle_section",)] if parm == "section" else [("toggle_redraw",)]
    if parm in ("reset_tilt", "reset_shape"):
        return [(parm,)]
    if parm in ("tilt", "width_x", "thick_x"):
        text = str(value).strip()
        if not text or text == str(now.get(parm, "")) or text == "mixed":
            return []
        if parm == "tilt":
            return [("set_tilt_deg", text)]
        return [("set_section_x", "width" if parm == "width_x" else "thick", text)]
    return []


# ---- the viewport's right-click menu (t164, menu A: the user's pick, 2026-12-09) ----
# One template holds both steps (`menu_tree`); `onMenuPreOpen` shows one step's nodes. Keys show only in Houdini's hotkey
# column, never in a label: an item's hotkey is the state's own bound command ("own", its default key) or, for a key
# Houdini or the application filter handles, Houdini's own symbol, shown there and nothing more ("houdini").

MENU_SEP = ("sep",)
HANDLE_STRIP, ORIENT_STRIP = "handle_mode", "orient"
HANDLE_STRIP_MODES = ("move", "rotate", "scale", SECTION_MODE)
MENU_MODE_LABELS = {"move": "Move", "rotate": "Rotate", "scale": "Scale", SECTION_MODE: "Section (width, depth, tilt)"}
HANDLES_MENU, ORIENT_MENU, LOCK_MENU, HAIR_MENU, TOOLS_MENU = ("menu_handles", "menu_orient", "menu_lock",
                                                               "menu_hair", "menu_tools")
# The tree's lock actions in the viewport (lead 105, the user's pick 2026-12-12: lock actions only, group Rename / Color
# / Delete / Include stay in the tree). Each calls the controller's own action, the one `ui_menus.lock_menu` fires
# (`lock_menu_calls`). Houdini's ViewerStateMenu is fixed when the state is bound, so Move to group › and Whorl › Add
# to › are fixed slots that `onMenuPreOpen` labels with the groom's groups / whorls (`lock_menu_states`).
MOVE_MENU, WHORL_MENU, WHORL_ADD_MENU, DISPLAY_MENU = "menu_move", "menu_whorl", "menu_whorl_add", "menu_display"
SETTINGS_MENU = "menu_settings"
MOVE_SLOTS = 24         # groups Move to group › lists; past it the last slot says the rest are in the panel
WHORL_SLOTS = 12
SEL_LOCKS = "locks"     # the controller's lock selection kind (`controller.SEL_LOCKS`)
LOCK_PANEL_ITEMS = (("lock_copy_settings", "Copy settings"), ("lock_paste_settings", "Paste settings"))
DISPLAY_ITEMS = (("display_auto", "Node display"), ("display_mesh", "Mesh"), ("display_guide", "Guides"),
                 ("display_hair_preview", "Hair preview"), ("display_hair", "Hair"))   # `controller.DISPLAY_LABELS`
LESS_HOTKEY = "-"
ISOLATE_HOTKEY = "I"
# item id -> ("own", default key) | ("houdini", Houdini's symbol for that key)
MENU_HOTKEYS = {
    "mode_move": ("houdini", "h.pane.gview.state.new_move"),
    "mode_rotate": ("houdini", "h.pane.gview.state.new_rotate"),
    "mode_scale": ("houdini", "h.pane.gview.state.new_scale"),
    "mode_section": ("own", SECTION_HOTKEY),
    "edit": ("houdini", "h.pane.gview.accept"),
    "pick_all": ("own", ALL_HOTKEY),
    "pick_none": ("houdini", "h.pane.gview.state.new_view"),
    "handles_less": ("own", LESS_HOTKEY),
    "handles_more": ("own", MORE_HOTKEY),
    "falloff_less": ("own", FALLOFF_LESS_HOTKEY),
    "falloff_more": ("own", FALLOFF_MORE_HOTKEY),
    "view_isolate": ("own", ISOLATE_HOTKEY),
    "view_frame": ("own", FRAME_HOTKEY),
    "tool_" + TOOL_DRAW: ("own", TOOL_KEYS[TOOL_DRAW]),
    "tool_" + TOOL_PAINT: ("own", TOOL_KEYS[TOOL_PAINT]),
    "select": ("houdini", "h.pane.gview.state.new_view"),
    **{f"op_{op}": ("own", hot) for op, (_k, hot, _l) in LOCK_OPS.items()},
}
_BOTH = (STEP_SELECT, STEP_EDIT)
_EDIT = (STEP_EDIT,)
_SELECT = (STEP_SELECT,)


def menu_tree() -> list:
    """Menu A as one template (both steps): nodes ("item" | "toggle", id, label, steps), ("strip", id, heading,
    [(item id, label)], steps), ("menu", id, label, [nodes], steps), `MENU_SEP`. Its order puts a step's items in
    every block between separators (a block hidden in one step would leave two separators next to each other): Select
    has Edit the picked locks where Edit has its shaping items, and Edit's Back sits beside Tools. Blocks by what the
    artist does (lead 105, 2026-12-12): shape, pick, view, the lock's submenus (Lock: the lock and its shape;
    Settings: its settings; Hair: whether and how it grows hair), Remove, tools."""
    tools = dict((i, l) for i, l, _icon in TOOL_ITEMS)
    return [
        # what to shape (Edit: the handles; Select: go and edit the picked locks)
        ("strip", HANDLE_STRIP, "Handle", [(f"mode_{m}", MENU_MODE_LABELS[m]) for m in HANDLE_STRIP_MODES], _EDIT),
        ("item", "redraw_next", "Redraw, next drag", _EDIT),
        ("menu", HANDLES_MENU, "Handles and falloff", [
            ("item", "handles_less", "One handle fewer", _EDIT),
            ("item", "handles_more", "One handle more", _EDIT),
            ("item", "falloff_less", "Falloff: one handle fewer", _EDIT),
            ("item", "falloff_more", "Falloff: one handle more", _EDIT),
            MENU_SEP,
            ("toggle", "live_hair", "Live hair while dragging", _EDIT)], _EDIT),
        ("menu", ORIENT_MENU, "Orientation", [
            ("strip", ORIENT_STRIP, "Orientation", [(f"orient_{o}", ORIENT_LABELS[o]) for o in ORIENTS], _EDIT)],
         _EDIT),
        ("item", "reset_tilt", "Reset tilt", _EDIT),
        ("item", "reset_section", "Reset width and depth", _EDIT),
        ("item", "edit", "Edit the picked locks", _SELECT),
        MENU_SEP,
        # picking
        ("item", "pick_all", {STEP_SELECT: "Pick all locks", STEP_EDIT: "Pick all handles"}, _BOTH),
        ("item", "pick_group", "Pick its group", _BOTH),
        ("item", "pick_none", "Pick no lock", _SELECT),
        ("item", "pick_no_handle", "Pick no handle", _EDIT),
        ("toggle", "pick_through", "Pick through", _BOTH),
        MENU_SEP,
        # what the viewport shows (Display: the locks' own look, where the tree's row menu has it)
    ] + [("item", i, t, _BOTH) for i, t in VIEW_ITEMS] + [
        ("menu", DISPLAY_MENU, "Display", [("toggle", i, t, _BOTH) for i, t in DISPLAY_ITEMS], _BOTH),
        MENU_SEP,
        # the lock as a thing and its shape / its settings / its hair
        ("menu", LOCK_MENU, "Lock", [("item", f"op_{op}", label, _BOTH)
                                     for op, (_k, _h, label) in LOCK_OPS.items() if op != "remove"] + [
            ("item", HAIR_ITEMS[2][0], HAIR_ITEMS[2][1], _BOTH)], _BOTH),
        ("menu", SETTINGS_MENU, "Settings", [("item", i, t, _BOTH) for i, t in LOCK_PANEL_ITEMS] + [
            ("item", "lock_reset_settings", "Reset settings", _BOTH),
            MENU_SEP,
            ("menu", MOVE_MENU, "Move to group", [
                ("item", f"move_{k}", f"Group {k + 1}", _BOTH) for k in range(MOVE_SLOTS)] + [
                MENU_SEP, ("item", "move_new", "New group", _BOTH)], _BOTH),
            ("menu", WHORL_MENU, "Whorl", [
                ("item", "whorl_make", "Make whorl", _BOTH),
                ("menu", WHORL_ADD_MENU, "Add to", [("item", f"whorl_add_{k}", f"Whorl {k + 1}", _BOTH)
                                                    for k in range(WHORL_SLOTS)], _BOTH),
                ("item", "whorl_remove", "Remove from whorl", _BOTH),
                ("item", "whorl_delete", "Delete whorl", _BOTH)], _BOTH),
            MENU_SEP,
            ("item", "hair_confirm", "Confirm match", _BOTH)], _BOTH),
        ("menu", HAIR_MENU, "Hair", [
            ("item", HAIR_ITEMS[1][0], HAIR_ITEMS[1][1], _BOTH),
            ("item", HAIR_ITEMS[0][0], HAIR_ITEMS[0][1], _BOTH),
            ("item", "hair_measure", "Measure from the mesh", _BOTH),
            ("item", "hair_measure_again", "Measure again from the mesh", _BOTH),
            ("item", HAIR_ITEMS[3][0], HAIR_ITEMS[3][1], _BOTH),
            ("item", HAIR_ITEMS[4][0], HAIR_ITEMS[4][1], _BOTH)], _BOTH),
        MENU_SEP,
        ("item", "op_remove", LOCK_OPS["remove"][2], _BOTH),
        MENU_SEP,
        ("menu", TOOLS_MENU, "Tools", [("item", "tool_" + t, tools[t], _BOTH) for t in TOOL_KEYS], _BOTH),
        ("item", "select", "Back to picking locks", _EDIT),
    ]


def node_label(node, step: str) -> str:
    label = node[2]
    return label.get(step, next(iter(label.values()))) if isinstance(label, dict) else label


def menu_hotkey_text(item: str) -> str:
    """The key the hotkey column shows for an item ("" for none): the own command's default key, or the key Houdini
    binds to its symbol."""
    kind, value = MENU_HOTKEYS.get(item, ("", ""))
    if kind == "own":
        return value
    return {"h.pane.gview.state.new_move": "T", "h.pane.gview.state.new_rotate": "R",
            "h.pane.gview.state.new_scale": "E", "h.pane.gview.accept": "Enter",
            "h.pane.gview.state.new_view": "Esc"}.get(value, "")


def menu_layout(step: str = STEP_EDIT, tree: list | None = None) -> list:
    """The menu a step shows: `menu_tree` without the other step's nodes; ("sep",) / ("item" | "toggle", id, label,
    key) / ("strip", id, heading, [(id, label, key)]) / ("menu", id, label, [nodes])."""
    out = []
    for node in menu_tree() if tree is None else tree:
        if node == MENU_SEP:
            out.append(MENU_SEP)
            continue
        kind, ident = node[0], node[1]
        if step not in node[-1]:
            continue
        if kind == "strip":
            out.append((kind, ident, node[2], [(i, t, menu_hotkey_text(i)) for i, t in node[3]]))
        elif kind == "menu":
            out.append((kind, ident, node[2], menu_layout(step, node[3])))
        else:
            out.append((kind, ident, node_label(node, step), menu_hotkey_text(ident)))
    return out


def menu_items(step: str = STEP_EDIT) -> list[tuple[str, str, str]]:
    """Every choice a step's menu has, submenus and strips opened: (item id, label, the key its hotkey column
    shows)."""
    def walk(nodes):
        for node in nodes:
            if node == MENU_SEP:
                continue
            if node[0] == "strip":
                yield from node[3]
            elif node[0] == "menu":
                yield from walk(node[3])
            else:
                yield node[1:4]
    return list(walk(menu_layout(step)))


def menu_blocks(step: str = STEP_EDIT) -> list[list]:
    """A step's top level in its blocks (between separators)."""
    blocks: list = [[]]
    for node in menu_layout(step):
        if node == MENU_SEP:
            blocks.append([])
        else:
            blocks[-1].append(node)
    return blocks


def step_own_items(step: str = STEP_EDIT) -> list[tuple[str, str, str]]:
    """The choices only one step has (Select: Edit the picked locks, Pick no lock; Edit: the handles)."""
    other = {i for i, _t, _k in menu_items(STEP_EDIT if step == STEP_SELECT else STEP_SELECT)}
    return [x for x in menu_items(step) if x[0] not in other]


def step_item_ids(step: str = STEP_EDIT) -> set[str]:
    """Every node id a step shows (t145, the Goat's item 15): items, toggles, strips and submenus."""
    def walk(nodes):
        for node in nodes:
            if node == MENU_SEP:
                continue
            yield node[1]
            if node[0] == "strip":
                yield from (i for i, _t, _k in node[3])
            elif node[0] == "menu":
                yield from walk(node[3])
    return set(walk(menu_layout(step)))


def menu_node_ids() -> set[str]:
    """Every node id of the template (both steps)."""
    return step_item_ids(STEP_SELECT) | step_item_ids(STEP_EDIT)


def _menu_children() -> dict:
    """{menu id (None: the top level): {ids of its direct children}}; a strip's children are its radio items."""
    out: dict = {}

    def walk(key, nodes):
        mine = out.setdefault(key, set())
        for node in nodes:
            if node == MENU_SEP:
                continue
            mine.add(node[1])
            if node[0] == "strip":
                out[node[1]] = {i for i, _t in node[3]}
            elif node[0] == "menu":
                walk(node[1], node[3])
    walk(None, menu_tree())
    return out


def menu_ids() -> list:
    """The template's submenu and strip ids (each gets its own `onMenuPreOpen` call)."""
    return [k for k in _menu_children() if k is not None]


def menu_own_items(menu: str | None) -> set[str]:
    """The items `onMenuPreOpen` may write in the call for `menu` (t186): that menu's own direct children; any id
    that is no submenu or strip is the top level (the template's own name). Houdini 22.0.466 also hands the top-level
    call a stray `display_hair` (the Display submenu's last toggle); writing "value" to it there segfaulted Houdini
    on the next right-click, so a call never writes past these."""
    children = _menu_children()
    return set(children.get(menu, children[None]))


def strip_choice(strip: str, value) -> str | None:
    """The item a radio strip's `onMenuAction` names (Houdini passes the new index; an id is taken too)."""
    items = {HANDLE_STRIP: [f"mode_{m}" for m in HANDLE_STRIP_MODES],
             ORIENT_STRIP: [f"orient_{o}" for o in ORIENTS]}.get(strip)
    if not items:
        return None
    if isinstance(value, str) and value in items:
        return value
    try:
        return items[int(value)]
    except (TypeError, ValueError, IndexError):
        return None


def hair_labels(locks: list) -> dict:
    """The Hair block's labels for the picked locks (objects with `excluded`, `root_flip`): Include when every one is
    left out, Flip back when every root is flipped."""
    every_out = bool(locks) and all(getattr(lk, "excluded", False) for lk in locks)
    every_flip = bool(locks) and all(getattr(lk, "root_flip", False) for lk in locks)
    return {"hair_exclude": "Include in hair" if every_out else "Exclude from hair",
            "hair_flip": "Root back at the scalp end" if every_flip else "Flip root"}


def card_ready(item: str, locks: list) -> list[int]:
    """t250: the picked locks a card item acts on: Draw from its card the locks of the mesh (not drawn), Measure from
    its card the drawn ones."""
    if item == "hair_card_draw":
        return [lk.id for lk in locks if not getattr(lk, "drawn", False)]
    if item == "hair_card_measure":
        return [lk.id for lk in locks if getattr(lk, "drawn", False)]
    return []


def _n_locks(n: int) -> str:
    return f"{n} lock{'s' if n != 1 else ''}"


def _whorl_of(lock_id: int, whorls) -> dict | None:
    return next((w for w in whorls if lock_id in w["locks"]), None)


def lock_menu_states(locks: list, groups: list, whorls: list, source: str = "") -> dict:
    """{item: {"enable", "label", "visible"(, "value")}} of the tree's lock actions for the locks the menu acts on
    (the picked locks, else the one under the mouse; `locks[0]` is the menu's own lock, as the tree's clicked row).
    `groups`: [(id, name)] in the tree's order, Deleted locks left out; `whorls`: [{"id", "name", "locks"}];
    `source`: the copied settings' lock name ("" before a copy). As `ui_menus.lock_menu` decides: Measure only on
    locks of the mesh (fresh / measured), Confirm match only for unsure / new ones, Include in hair when every one is
    excluded, the group they are all in is off in Move to group."""
    out: dict = {}
    has = bool(locks)
    ids = [lk.id for lk in locks]

    def put(item, label=None, enable=True, visible=True, **kw):
        out[item] = {"enable": bool(has and enable), "visible": bool(visible), **kw}
        if label is not None:
            out[item]["label"] = label
    for menu in (MOVE_MENU, WHORL_MENU, DISPLAY_MENU, SETTINGS_MENU):
        put(menu)
    gids = sorted({lk.group for lk in locks})
    names = dict(groups)
    put("pick_group", f"Pick group {names.get(gids[0], gids[0])}" if len(gids) == 1 else
        f"Pick their {len(gids)} groups" if gids else "Pick its group")
    put("lock_copy_settings")
    put("lock_paste_settings", f"Paste settings of {source}" if source else "Paste settings", enable=bool(source))
    put("lock_reset_settings")
    own = {lk.group for lk in locks}
    shown = list(groups)
    over = len(shown) - MOVE_SLOTS
    if over > 0:
        shown = shown[:MOVE_SLOTS - 1]
    for k in range(MOVE_SLOTS):
        if k < len(shown):
            gid, name = shown[k]
            put(f"move_{k}", name, enable=own != {gid})
        elif over > 0 and k == MOVE_SLOTS - 1:
            put(f"move_{k}", f"{over + 1} more groups: the panel's Move to group", enable=False)
        else:
            put(f"move_{k}", visible=False)
    put("move_new")
    put("hair_confirm", enable=any(lk.match in ("unsure", "new") for lk in locks))
    put("hair_exclude", hair_labels(locks)["hair_exclude"])
    mesh = [lk for lk in locks if not lk.drawn]
    put("hair_measure", visible=any(lk.measured is None for lk in mesh))
    put("hair_measure_again", visible=any(lk.measured is not None for lk in mesh))
    put("whorl_make", f"Make whorl of {_n_locks(len(ids))}")
    put(WHORL_ADD_MENU, visible=bool(whorls))
    for k in range(WHORL_SLOTS):
        if k < len(whorls):
            w = whorls[k]
            put(f"whorl_add_{k}", w["name"], enable=not set(ids) <= set(w["locks"]))
        else:
            put(f"whorl_add_{k}", visible=False)
    put("whorl_remove", enable=any(_whorl_of(i, whorls) for i in ids))
    mine = _whorl_of(ids[0], whorls) if ids else None
    put("whorl_delete", f"Delete {mine['name']}" if mine else "Delete whorl", visible=mine is not None)
    looks = {lk.display for lk in locks}
    for item, _t in DISPLAY_ITEMS:
        mode = None if item == "display_auto" else item[len("display_"):]
        put(item, value=looks == {mode})
    return out


def lock_menu_calls(item: str, locks: list, groups: list, whorls: list, primary: int | None = None,
                    every: list | None = None) -> list:
    """The controller calls [(name, args)] one of the tree's lock actions makes from the viewport menu, the same the
    tree's `ui_menus.lock_menu` fires (so the same undo step and result line); [] when it has nothing to act on.
    `primary`: the lock under the mouse (Copy settings copies it), else the first lock; `every`: all the groom's locks
    (Pick its group)."""
    ids = [lk.id for lk in locks]
    if not ids:
        return []
    if item == "pick_group":
        # the tree's group click: one group is its own selection (its row lights, the state picks its locks, Edit
        # keeps editing them); several are their locks, as the tree's Shift+click over group rows
        gids = sorted({lk.group for lk in locks})
        if len(gids) == 1:
            return [("select", ("group", (gids[0],)))]
        return [("select", (SEL_LOCKS, tuple(sorted(lk.id for lk in (every or locks) if lk.group in gids))))]
    if item == "lock_copy_settings":
        return [("copy_settings", (primary if primary in ids else ids[0],))]
    if item == "lock_paste_settings":
        return [("paste_settings", (SEL_LOCKS, ids))]
    if item == "lock_reset_settings":
        return [("select", (SEL_LOCKS, tuple(ids))), ("reset_settings", ())]
    if item.startswith("move_") and item[5:].isdigit():
        k = int(item[5:])
        return [("move_to_group", (ids, groups[k][0]))] if k < min(len(groups), MOVE_SLOTS) else []
    if item == "move_new":
        return [("new_group_for", (ids,))]
    if item == "hair_confirm":
        unsure = [lk.id for lk in locks if lk.match in ("unsure", "new")]
        return [("confirm_matches", (unsure,))] if unsure else []
    if item in ("hair_measure", "hair_measure_again"):
        again = item == "hair_measure_again"
        some = [lk.id for lk in locks if not lk.drawn and (lk.measured is not None) == again]
        return [("measure_again" if again else "measure_locks", (some,))] if some else []
    if item == "whorl_make":
        return [("edit_whorls", ("make", ids))]
    if item.startswith("whorl_add_") and item[10:].isdigit():
        k = int(item[10:])
        return [("edit_whorls", ("add", ids, whorls[k]["id"]))] if k < min(len(whorls), WHORL_SLOTS) else []
    if item == "whorl_remove":
        some = [i for i in ids if _whorl_of(i, whorls)]
        return [("edit_whorls", ("remove", some))] if some else []
    if item == "whorl_delete":
        mine = _whorl_of(ids[0], whorls)
        return [("edit_whorls", ("delete", [], mine["id"]))] if mine else []
    if item in dict(DISPLAY_ITEMS):
        return [("set_row_display", (SEL_LOCKS, ids, None if item == "display_auto" else item[len("display_"):]))]
    return []


def menu_labels(step: str = STEP_EDIT) -> dict:
    """{node id: label} `onMenuPreOpen` sets in a step (pick_all says locks or handles, t97 nit 1)."""
    out = {}

    def walk(nodes):
        for node in nodes:
            if node == MENU_SEP:
                continue
            if node[0] == "strip":
                out.update({i: t for i, t, _k in node[3]})
            elif node[0] == "menu":
                out[node[1]] = node[2]
                walk(node[3])
            else:
                out[node[1]] = node[2]
    walk(menu_layout(step))
    return out


# ---- Esc and Houdini's handle mode ----

GESTURE_CANCELLED = "cancelled"     # an Esc dropped the gesture: the held button does nothing more until released
MODE_KEYS = {"t": "move", "r": "rotate", "e": "scale"}


def escape_action(gesture: str | None, handle_drag: bool = False, handle_cancelled: bool = False) -> str:
    """What an Esc does (`grooming_points_state.escape`), t97 should-fix 5 and nit 2:
    - "cancel_gesture": our drag (disc, ring, box, redraw) is dropped and the button still held does nothing more (the
      next event with it down started a box: a "Pick handles" step that emptied the pick);
    - "cancel_handle": a drag of Houdini's handle writes nothing (it wrote the move: 2.17 cm);
    - "none": that drag was cancelled already;
    - "step": Edit -> Select -> off (`step_event`)."""
    if gesture == GESTURE_CANCELLED:
        return "none"
    if gesture:
        return "cancel_gesture"
    if handle_drag:
        return "none" if handle_cancelled else "cancel_handle"
    return "step"


def gesture_over(left_down: bool, picked: bool = False, changed: bool = False) -> bool:
    """A cancelled gesture lasts until the button is up (or the event is a whole click / Houdini's Changed)."""
    return (not left_down) or bool(picked) or bool(changed)


def mode_key(key_string: str) -> str | None:
    """Houdini's handle mode a key sets (T move, R rotate, E scale; t97 should-fix 7: the HUD named the mode of the last
    drag); None for every other key (Y / M: the state reads the handle's settings instead)."""
    return MODE_KEYS.get(key_name(key_string))


LOCK_MENU_ITEMS = frozenset(
    [i for i, _t in LOCK_PANEL_ITEMS + DISPLAY_ITEMS] + [f"move_{k}" for k in range(MOVE_SLOTS)]
    + [f"whorl_add_{k}" for k in range(WHORL_SLOTS)]
    + ["pick_group", "lock_reset_settings", "move_new", "hair_confirm", "hair_measure", "hair_measure_again",
       "whorl_make",
       "whorl_remove", "whorl_delete"])


def menu_fields(item: str) -> dict:
    """What a menu item asks: {"mode"}, {"held": "redraw"}, {"handles": -1 / +1}, {"pick": "all" / "none"} or
    {"step": "enter" / "esc"} (for `step_event`); {} for one it does not know (the first state's hold_rotate /
    hold_scale too)."""
    if item.startswith("mode_") and item[5:] in MODES and item[5:] != "redraw":
        return {"mode": item[5:]}
    if item.startswith("orient_") and item[7:] in ORIENTS:
        return {"orient": item[7:]}
    if item in ("reset_tilt", "reset_section"):
        return {"reset": item[6:]}
    if item in ("falloff_less", "falloff_more"):
        return {"falloff": -1 if item == "falloff_less" else 1}
    if item == "pick_through":
        return {"through": "toggle"}
    if item == "live_hair":
        return {"live_hair": "toggle"}
    if item.startswith("tool_") and item[5:] in TOOL_KEYS:
        return {"tool": item[5:]}
    if item.startswith("op_") and item[3:] in LOCK_OPS:
        return {"op": item[3:]}
    if item in dict(VIEW_ITEMS):
        return {"view": item[5:]}
    if item in dict(HAIR_ITEMS):
        return {"hair": item[5:]}
    if item in LOCK_MENU_ITEMS:
        return {"lock_menu": item}
    return {"redraw_next": {"held": "redraw"}, "handles_less": {"handles": -1}, "handles_more": {"handles": 1},
            "pick_all": {"pick": "all"}, "pick_none": {"pick": "none"}, "pick_no_handle": {"pick": "none"},
            "edit": {"step": "enter"},
            "select": {"step": "esc"}}.get(item, {})


def status_text(rec: ToolRecord, n_locks: int) -> str:
    """The status bar line while a tool is on."""
    if rec.tool == TOOL_POINTS:
        if rec.step == STEP_EDIT and rec.mode == SECTION_MODE:
            return ("MONO Grooming: Edit points, Section. Drag anywhere to tilt the picked handles (Ctrl: 15 deg), "
                    "Shift + drag width, Ctrl + Shift + drag depth; [ / ] falloff; T / R / E: Houdini's handle")
        if rec.step == STEP_EDIT:
            return ("MONO Grooming: Edit points. Pick handles and drag them (T / R / E: move, rotate, scale); "
                    "U: Section, tilt and width; - / + handles; double-click another lock edits it")
        if n_locks == 0:
            return "MONO Grooming: Edit points. Pick locks: click their hair or drag a box; Esc ends"
        return ("MONO Grooming: Edit points. Enter edits the picked locks, a double-click edits one; "
                "Shift adds, Ctrl removes; Esc picks none")
    if rec.tool == TOOL_DRAW:
        return "MONO Grooming: Draw lock. Drag from the skin; the wheel sets the width; Esc ends"
    return ""


__all__ = ["TOOL_SELECT", "TOOL_POINTS", "TOOL_DRAW", "TOOL_PAINT", "TOOLS", "MODES", "MODE_LABELS", "STATE",
           "HOOKS", "ToolRecord", "update", "reset", "drag_mode", "handle_step", "next_count", "bar_handles",
           "scale_factor", "wheel_width", "signed_angle", "is_drag", "map_handle", "nearest",
           "handles_text", "locks_text", "hud_template", "hud_values", "bar_values", "bar_visible", "field_change",
           "status_text", "menu_items", "menu_blocks", "step_own_items", "hair_labels", "VIEW_ITEMS", "HAIR_ITEMS",
           "card_ready", "CURVE_ITEMS", "curve_value", "curve_index", "curve_shown",
           "FRAME_HOTKEY", "menu_fields", "BAR", "HAIR_PICK_PX", "DRAG_PX",
           "STEP_SELECT", "STEP_EDIT", "STEP_OFF", "STEPS", "PICK_REPLACE", "PICK_ADD", "PICK_REMOVE", "PICK_TOGGLE",
           "PICK_MODES", "FILTER_KEYS", "HOVER_DELAY_S", "TILT_SNAP_DEG", "Picks", "pick_mode", "apply_pick",
           "click_lock", "click_handle", "box_pick", "key_pick", "step_event", "drag_targets", "key_action",
           "filter_takes", "point_in_box", "segment_crosses_box", "spine_in_box", "box_locks", "box_handles",
           "handle_pick_px", "handle_draw_radius", "snap_tilt_deg", "deg_text", "lock_tooltip", "handle_tooltip",
           "menu_labels", "step_item_ids", "MENU_SEP", "HANDLE_STRIP", "ORIENT_STRIP",
           "HANDLE_STRIP_MODES", "MENU_MODE_LABELS", "HANDLES_MENU", "ORIENT_MENU", "LOCK_MENU", "HAIR_MENU",
           "TOOLS_MENU", "SETTINGS_MENU", "MOVE_MENU", "WHORL_MENU", "WHORL_ADD_MENU", "DISPLAY_MENU", "MOVE_SLOTS",
           "WHORL_SLOTS",
           "LOCK_PANEL_ITEMS", "DISPLAY_ITEMS", "LOCK_MENU_ITEMS", "lock_menu_states", "lock_menu_calls",
           "LESS_HOTKEY", "ISOLATE_HOTKEY", "MENU_HOTKEYS", "menu_tree", "node_label", "menu_hotkey_text",
           "menu_layout", "menu_node_ids", "menu_ids", "menu_own_items", "strip_choice", "GESTURE_CANCELLED", "MODE_KEYS", "escape_action", "gesture_over", "mode_key",
           "ALL_KEYS", "ALL_HOTKEY", "ORIENTS", "ORIENT_LABELS", "LOCK_OPS", "solo",
           "SECTION_MODE", "SECTION_HOTKEY", "FALLOFF_LESS_HOTKEY", "FALLOFF_MORE_HOTKEY", "FALLOFF_MAX", "MODE_ROW",
           "section_drag", "section_tag", "tip_after", "falloff_weights", "falloff_text", "HANDLES_IN_PLACE", "TOOL_KEYS", "PEN_KEY", "pen_key", "pen_viewport_key", "shell_viewport_key",
           "HUD_MODES", "TOOL_ITEMS", "TOOLBAR", "TOOLBAR_PARMS", "toolbar_key", "toolbar_visible", "toolbar_values",
           "toolbar_enabled", "toolbar_text", "toolbar_change",
           "HOUDINI_TOOL_KEYS", "ISOLATE_KEY", "VIEWPORT_TAKE", "VIEWPORT_ISOLATE", "viewport_key",
           "viewport_key_message"]
