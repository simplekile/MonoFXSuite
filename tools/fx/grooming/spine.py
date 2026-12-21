"""
MONO Grooming panel, lock shapes (v0.2b, tasks B4 and B4'): the controller's part. Mixed into
`controller.GroomController` before `layers.LayersMixin`. Qt-free and hou-free: what the Tool bar and its strip show
for a selection, their texts, the handle count over several locks, and the commands, each one adapter call (one undo
step) inside `_run`.

The tools: Select / Edit points / Draw lock / Paint, one at a time. Edit points and Draw lock are the node's own
viewer state (B3', `apps/houdini/grooming_points_state.py`; its pure part `tools/fx/grooming/points_keys.py`), Paint
is v0.2a's brush (`layers.LayersMixin.paint_on`). Both modules are imported lazily: without them (outside Houdini)
the panel keeps the tool as its own view state and the strip's Reset, Handles and the drawn lock's values still work
through the adapter alone.

Edit points, mockup A of t90 (the user's pick 2026-11-30): Houdini's own xform handle owns move / rotate / scale
(T / R / E), so the strip has no drag-mode switch; it has the Redraw toggle (the next drag redraws, `set_mode
("redraw")`, the record's `held`), Handles, a Tilt field in degrees for the picked handles (`adapter.set_tilt`) and
Reset shape. ONE WRITER while Edit points is on (t90 F1-F3, the user's flicker between the highlight and the whole
groom): the
state writes focus, strands and X-ray, the panel writes none of them (`state_owns_view`, checked by
`controller._sync_viewport`, `set_xray`, `poll`) and follows the picks the state holds on the node (`adapter.picks`,
the hidden parm `edit_picks`): its poll only reads them. A row clicked in the tree still picks (`set_locks`, one undo
step "Pick locks"), as a click on hair does.

Words (plan "Design gate"): `edited` on a row = the lock's SHAPE was edited (a moved drawn lock too); `drawn` = a
lock drawn on bare skin; both neutral grey words (review 13). A lock with its own settings keeps its grey dot; its
filter word is `own`.
"""

from __future__ import annotations

import contextlib
import importlib
import math
from typing import Any

from tools.fx.grooming import config, limits, lock_curve, logic, model
from tools.fx.grooming import numfield

# The tools and drag modes: the names of points_keys (B3), kept here so the panel runs without it
TOOL_SELECT, TOOL_POINTS, TOOL_DRAW, TOOL_PAINT = "select", "points", "draw", "paint"
TOOLS = (TOOL_SELECT, TOOL_POINTS, TOOL_DRAW, TOOL_PAINT)
MODES = ("move", "rotate", "scale", "redraw", "section")   # points_keys.MODES (v0.3: Section, U)

# (label, icon, tooltip): the cells are icons, the one on names itself from NARROW_PX; keys live in the tooltips
TOOL_WORDS: dict[str, tuple[str, str, str]] = {
    TOOL_SELECT: ("Select", "pointer", "Select (Esc): pick locks in the viewport; Esc ends the tool that is on"),
    TOOL_POINTS: ("Edit points", "spline", "Edit points (Enter): pick locks in the viewport (Shift adds, Ctrl"
                  " removes), Enter edits their handles with Houdini's handle (T move, R rotate, E scale), the ring"
                  " tilts; Esc steps back"),
    TOOL_DRAW: ("Draw lock", "pencil", "Draw lock: drag from the skin; the new lock takes its skin at once (Esc ends)"),
    TOOL_PAINT: ("Paint", "brush", "Paint: the selected paint layer's mask in the viewport (Esc ends)"),
}
SECTION_TIP = ("Section (U): Houdini's handle hides; drag anywhere to tilt the picked handles (Ctrl: 15 deg), Shift +"
               " drag width, Ctrl + Shift + drag depth, [ / ] falloff to neighbouring handles. T / R / E: back to"
               " Houdini's handle")
REDRAW_TIP = ("Redraw: the next drag on a handle draws the lock's curve again from there (one drag; again turns it"
              " off)")
TILT_TIP = ("Tilt of the picked handles, degrees: the lock's cross-section turns about its spine there (the ring"
            " in the viewport does the same); one undo step")
TILT_NONE_TIP = "Tilt: pick a handle in the viewport first (Edit points, then Enter)"
# B7' (the user 2026-12-03, the lead's call for Reset tilt)
RESET_TILT_TIP = "Reset tilt: the picked handles back to 0° (one undo step; right-click a handle: Reset tilt)"
WIDTH_TIP = ("Width × at the picked handles: the lock's width there, times this (1 = as measured, after Lock width ×);"
             " between handles it blends as the tilt does. One undo step")
THICK_TIP = ("Depth × at the picked handles: the lock's depth there, times this (1 = as measured, after Lock"
             " depth ×). One undo step")
# t225: the last handle of a measured lock sets its tip, a share and not a multiplier (the card ends in a point)
TIP_WIDTH_TIP = ("Tip width: how open the lock's end is across. 0 = gathered to a point, 1 = as wide as the lock before its"
                 " tip, up to 2. Until you set it, it shows the card's own tip. Open, the lock keeps its length and Clump"
                 " holds to the strands' ends, so its small clumps stay apart. Reset width and depth: the card's own tip")
TIP_DEPTH_TIP = ("Tip depth: how open the lock's end is through its thickness. 0 = gathered to a point, 1 = as deep as the"
                 " lock before its tip, up to 2 (Minimum depth still holds on an open tip). Until you set it, it shows the"
                 " card's own tip. Reset width and depth: the card's own tip")
TIP_APART = " (the picked tip is left as it is: pick it alone to set it)"
SECTION_NONE_TIP = "Width / depth ×: pick a handle in the viewport first (Edit points, then Enter)"
ORIENT_TIP = ("Handle orientation (Houdini's xform handle): World, Local to the lock at the handle (along, across, "
              "through), Scalp normal at the lock's root, View")
THROUGH_TIP = ("Pick through: a click or box also takes locks hidden behind others. Off (default): only the locks in "
               "front, as Houdini's Select Visible Only")
SELECT_A_LOCK = "Select a lock"
HANDLES_TIP = (f"Handles: how many control points a lock shows. auto = one every {config.HANDLE_SPACING_CM:g} cm,"
               f" {config.HANDLES_MIN} to {config.HANDLES_MAX}. Minus / plus removes or adds one handle on each"
               " selected lock (− / + keys)")
TAPER_TIP = "Tip taper: the share of the width and depth left at the tip; 0 = pointed, 1 = as wide as the root"
# t149: a Width / Depth ramp sets that profile instead of Tip taper (`logic.drawn_profile`); the panel says so
TAPER_RAMP_TIP = ("Tip taper: the share of the width and depth left at the tip; 0 = pointed, 1 = as wide as the root."
                  " Not used where a lock has its own {which} ramp: the ramp sets that profile")
AT_REST_TIP = "At rest in a shot: no Animated scalp wired into input 4 (drawn locks follow it)"
NOT_INSTALLED = ("the control points' viewer state is not installed in this Houdini: Reset, Handles and the drawn"
                 " lock's values still work from the panel")
REST_NOTE = "switched from Anim for editing"   # the HUD row while a tool is on (note 54)
REST_SAID = "Rest: switched from Anim for editing. "


SHORTCUTS: tuple[tuple[str, str], ...] = (
    ("Enter", "Edit points on the selected locks; again: edit the picked locks' handles"),
    ("T / R / E", "In Edit points: Houdini's handle moves, rotates, scales the picked handles; the ring tilts"),
    ("Esc in Edit points", "Edit, then Select, then off"),
    ("− / +", "In Edit points: fewer / more handles on each selected lock"),
    ("Del", "Delete the selected drawn locks, layer or missing locks (a drawn lock's skin goes to its neighbours)"),
    ("C in the viewport", "Radial menu: Edit points, Draw lock, Paint, Erase, Display, Isolate"),
)

DRAWN_RANGES: dict[str, tuple[float, float]] = {"width_cm": (0.1, 10.0), "thick_cm": (0.05, 5.0), "taper": (0.0, 1.0)}
DRAWN_LABELS: dict[str, str] = {"width_cm": "Width", "thick_cm": "Depth", "taper": "Tip taper"}
DRAWN_UNITS: dict[str, str] = {"width_cm": "cm", "thick_cm": "cm", "taper": ""}
# the panel and the adapter still name the depth `thick_cm` (kwargs kept for W1); the stored field is `depth_cm`
LOCK_FIELD: dict[str, str] = {"thick_cm": "depth_cm"}


# ---------------------------------------------------------------------------
# Pure: texts and numbers
# ---------------------------------------------------------------------------
def _names(names: list[str], most: int = 3) -> str:
    shown = ", ".join(names[:most])
    return shown + (f" +{len(names) - most}" if len(names) > most else "")


def handles_summary(counts: list[int], own: list[int | None]) -> dict:
    """What the Handles field shows for these locks: `auto (5)`, `auto (4 to 6)` (every lock by its length), the
    number set for all of them, or `mixed` (some set their own, or different ones). `own` / `mixed` tell the view to
    show the value bold and the "auto" button (back to auto)."""
    if not counts:
        return {"text": "", "own": False, "mixed": False, "min": False, "max": False}
    lo, hi = min(counts), max(counts)
    out = {"min": hi <= config.HANDLES_MIN, "max": lo >= config.HANDLES_MAX}
    if all(o is None for o in own):
        return {**out, "text": f"auto ({lo})" if lo == hi else f"auto ({lo} to {hi})", "own": False, "mixed": False}
    if len(set(own)) == 1:
        return {**out, "text": f"{own[0]}", "own": True, "mixed": False}
    n = sum(o is not None for o in own)
    return {**out, "text": "mixed", "own": True, "mixed": True, "set": n}


def stepped_counts(counts: dict[int, int], delta: int) -> dict[int, list[int]]:
    """{target count: lock ids} for minus / plus on each lock (clamped to HANDLES_MIN..HANDLES_MAX); locks already at
    the end are left out."""
    out: dict[int, list[int]] = {}
    for lid, n in sorted(counts.items()):
        k = min(config.HANDLES_MAX, max(config.HANDLES_MIN, int(n) + int(delta)))
        if k != n:
            out.setdefault(k, []).append(lid)
    return out


def shape_text(lock: model.Lock, count: int) -> str:
    """The Shape detail of one lock: "measured spine", "edited, 5 handles", "as drawn, 4 handles"."""
    own = " (set here)" if lock.handles is not None else ""
    if lock.drawn:
        return f"{'edited' if lock.edited else 'as drawn'}, {count} handles{own}"
    if lock.edited:
        return f"edited, {count} handles{own}"
    return f"measured spine, {count} handles{own}" if own else "measured spine"


def shapes_text(locks: list[model.Lock]) -> str:
    """The Shape detail of several locks: "2 edited: hair_bang_02, hair_bang_04", "measured spines"."""
    edited = [lk.name for lk in locks if lk.edited]
    drawn = sum(lk.drawn for lk in locks)
    parts = [f"{len(edited)} edited: {_names(edited)}"] if edited else []
    if drawn:
        parts.append(f"{drawn} drawn")
    return "; ".join(parts) if parts else "measured spines"


def handle_name(k: int) -> str:
    """A handle as the viewport's tooltip says it: "root", "handle 3" (counted from 1, the root being 1)."""
    return "root" if int(k) == 0 else f"handle {int(k) + 1}"


def who_text(locks: list[model.Lock], handles: list[tuple[int, int]] = ()) -> str:
    """The strip's first words: what Edit points acts on, then the picked handles ("2 locks, handle 3 of
    hair_base_15", "hair_base_15, root", "2 locks, 3 handles")."""
    if not locks:
        return SELECT_A_LOCK
    edited = sum(lk.edited for lk in locks)
    if len(locks) == 1:
        head = locks[0].name + (", edited" if edited else "")
    else:
        head = f"{len(locks)} locks" + (f", {edited} edited" if edited else "")
    handles = list(handles)
    if len(handles) == 1:
        lid, k = handles[0]
        name = next((lk.name for lk in locks if lk.id == lid), "")
        return f"{head}, {handle_name(k)}" + (f" of {name}" if len(locks) > 1 and name else "")
    if handles:
        return f"{head}, {len(handles)} handles"
    return head


def deg_text(degrees: float) -> str:
    """A tilt as the field shows it: "12°", "-7.5°", "0°" (one decimal)."""
    d = round(float(degrees), 1)
    return f"{(d if d else 0.0):g}°"


def parse_degrees(text: Any) -> float | None:
    """A tilt typed in the field ("12", "12°", "-7.5 deg") in degrees; None when it is not a number."""
    return numfield.parse(text, numfield.DEGREES)


def lock_tilt_degrees(lock: model.Lock, count: int) -> list[float]:
    """The lock's tilt at each of its `count` handles, degrees (zeros when it has none)."""
    if count <= 0:
        return []
    return [math.degrees(float(t)) for t in logic.lock_tilts(lock.tilt, int(count))]


def tilt_detail(lock: model.Lock, count: int) -> str:
    """Properties' Tilt of one lock: the tilted handles ("handle 3 12°, handle 4 30°"), "" when none is tilted."""
    if not logic.tilted(lock.tilt):
        return ""
    degs = lock_tilt_degrees(lock, count)
    return ", ".join(f"{handle_name(k)} {deg_text(d)}" for k, d in enumerate(degs) if abs(round(d, 1)) > 0)


def tilts_detail(locks: list[model.Lock]) -> str:
    """Properties' Tilt of several locks: "2 tilted: hair_bang_02, hair_bang_04", "" when none is."""
    names = [lk.name for lk in locks if logic.tilted(lk.tilt)]
    return f"{len(names)} tilted: {_names(names)}" if names else ""


def picked_tilt(data: model.GroomData, handles: list[tuple[int, int]], counts: dict[int, int]) -> dict:
    """What the strip's Tilt field shows for the picked handles: {"n", "text" ("12°", "" when they differ), "mixed",
    "deg" (their value, None when mixed)}."""
    degs = []
    for lid, k in handles:
        lk = data.lock(lid)
        n = counts.get(lid, 0)
        if lk is None or not 0 <= k < n:
            continue
        degs.append(round(lock_tilt_degrees(lk, n)[k], 1))
    if not degs:
        return {"n": 0, "text": "", "mixed": False, "deg": None}
    mixed = max(degs) - min(degs) > 0.05
    return {"n": len(degs), "text": "" if mixed else deg_text(degs[0]), "mixed": mixed,
            "deg": None if mixed else degs[0]}


def x_text(x: float) -> str:
    """A width / thickness multiplier as the field shows it: "×1.3", "×1" (two decimals at most)."""
    return "×" + f"{round(float(x), 2):g}"


def parse_x(text: Any) -> float | None:
    """A multiplier typed in the field ("1.3", "x1.3", "×1.3"), None when it is not a number in
    config.SECTION_RANGE."""
    v = numfield.parse(text, numfield.TIMES)
    lo, hi = config.SECTION_RANGE
    return v if v is not None and lo <= v <= hi else None


def is_tip(lk: model.Lock, k: int, n: int) -> bool:
    """t225: handle k of n sets the lock's tip: the last one of a measured lock (a drawn lock has its Tip taper)."""
    return lk.is_measured and int(k) == int(n) - 1


def tip_text(share: float) -> str:
    """A tip share as the field shows it: "tip 0.5"."""
    return f"tip {round(float(share), 2):g}"


def picked_section(data: model.GroomData, handles: list[tuple[int, int]], counts: dict[int, int], which: str) -> dict:
    """B7': what the strip's Width x / Thickness x field shows for the picked handles: {"n", "text" ("×1.3", "" when
    they differ), "mixed", "x"}. t225: with only tips of measured locks picked (`is_tip`), their shares instead ("tip
    0.5") and "tip": True; a tip picked with other handles is left out, "tips" of them."""
    vals, tips = [], []
    for lid, k in handles:
        lk = data.lock(lid)
        n = counts.get(lid, 0)
        if lk is None or not 0 <= k < n:
            continue
        if is_tip(lk, k, n):
            tips.append(round(lk.tip_share("width" if which == "width" else "depth"), 2))
            continue
        got = logic.lock_sections(lk.widths if which == "width" else lk.depths, n)
        vals.append(round(float(got[k]), 2))
    if tips and not vals:
        mixed = max(tips) - min(tips) > 0.005
        return {"n": len(tips), "text": "" if mixed else tip_text(tips[0]), "mixed": mixed, "x": None if mixed else tips[0],
                "tip_handle": True}
    if not vals:
        return {"n": 0, "text": "", "mixed": False, "x": None}
    mixed = max(vals) - min(vals) > 0.005
    return {"n": len(vals), "text": "" if mixed else x_text(vals[0]), "mixed": mixed, "x": None if mixed else vals[0],
            **({"tips": len(tips)} if tips else {})}


def clean_value(key: str, value: Any) -> float | None:
    """A drawn lock's width / thickness (cm, over 0) or tip taper (0..1) as read from a record; None when it is not
    one. A value typed in the panel goes through `typed_value` instead, which clamps and says so."""
    v = typed_value(key, value)
    if v is None:
        return None
    if key == "taper":
        return min(1.0, max(0.0, v))
    return v if v > 0 else None


def typed_value(key: str, value: Any) -> float | None:
    """The number typed for a drawn lock's width / thickness / taper, None when it is not one (`limits.DRAWN` is
    the caller's)."""
    return numfield.parse(value, () if key == "taper" else ("cm",))


def no_lock_layers(data: model.GroomData) -> list[model.MaskLayer]:
    """Density layers that belonged to one lock that is gone with no orphan to hold it (a deleted drawn lock, t80 N4):
    they stay, with no lock; the tree shows them under All locks with "no lock"."""
    orphans = {o.id for o in data.orphans}
    out = []
    for m in data.density_layers():
        if m.scope == "locks" and not any(data.lock(i) is not None or i in orphans for i in m.locks):
            out.append(m)
    return out


# ---------------------------------------------------------------------------
# B3's modules, lazily
# ---------------------------------------------------------------------------
def points_keys():
    """`tools.fx.grooming.points_keys` (B3's pure part) or None."""
    try:
        return importlib.import_module("tools.fx.grooming.points_keys")
    except Exception:
        return None


class SpineMixin:
    """The Tool bar, Edit points, Draw lock and the lock-shape commands of GroomController (it provides adapter, view,
    node, selection, _run, refresh, data, lock_ids_of, _drawn, _infos, unit_cm, paint_layer_id, paint_needs)."""

    tool: str = TOOL_SELECT       # Edit points / Draw lock as the panel knows it (Paint: `paint_layer_id`)
    redraw: bool = False          # the Redraw toggle: the next drag redraws (the record's `held` "redraw")
    _picks_seen: str | None = None   # the picks parm last followed (its JSON)
    _tool_dirty = False
    _rows_dirty = False          # the tree's "editing" marks wait for the next poll (spine_follow)
    _spine_known: tuple | None = None   # drawn lock ids last shown (a new one while drawing becomes the selection)
    _scalp_cache: tuple | None = None

    # ------------------------------------------------------------------
    # State that lives on the instance (class attributes stay immutable)
    # ------------------------------------------------------------------
    @property
    def new_lock(self) -> dict:
        """What the next drawn lock gets (the strip's Next lock): view state of the session."""
        if "_new_lock" not in self.__dict__:
            self.__dict__["_new_lock"] = {"width_cm": config.DRAWN_WIDTH_CM, "thick_cm": config.DRAWN_THICK_CM,
                                          "taper": config.DRAWN_TAPER_NEW}
        return self.__dict__["_new_lock"]

    @property
    def skin_from(self) -> dict[int, list[str]]:
        """Drawn lock id -> the locks that gave it skin (from Draw's result, this session): Properties' Skin from."""
        return self.__dict__.setdefault("_skin_from", {})

    def points_state(self):
        """B3's viewer state module, or None: the adapter's `points_state` (tests), else the Houdini module, only
        when the adapter is Houdini's own (outside Houdini the import would need hou)."""
        mod = getattr(self.adapter, "points_state", None)
        if mod is not None:
            return mod
        if getattr(self.adapter, "__name__", "") != "apps.houdini.grooming_adapter":
            return None
        try:
            return importlib.import_module("apps.houdini.grooming_points_state")
        except Exception:
            return None

    def _state_call(self, name: str, *args) -> Any:
        """Call the viewer state's `name`; None (and nothing raised) when there is none or it fails."""
        mod = self.points_state()
        fn = getattr(mod, name, None) if mod is not None else None
        if fn is None:
            return None
        try:
            result = fn(*args)
        except Exception as e:
            self.view.set_message(f"{TOOL_WORDS.get(self.tool, (name,))[0]}: {e}", error=True)
            return None
        return True if result is None else result

    def _key_hooks(self) -> dict | None:
        """`points_keys.HOOKS`, the one the viewer state calls (`pk.update`, the state's writes); None without B3."""
        keys = points_keys()
        hooks = getattr(keys, "HOOKS", None) if keys is not None else None
        return hooks if isinstance(hooks, dict) else None

    def _hook_keys(self) -> None:
        """The state tells the panel of a change made in the viewport (Esc, R / E / Shift, the wheel): points_keys'
        `HOOKS["tool"]` (a list of callables, or one), and `HOOKS["write"]` cooks a state's write in the panel's
        loading line."""
        hooks = self._key_hooks()
        if hooks is None:
            return
        got = hooks.get("tool")
        if isinstance(got, list):
            if self._on_tool_record not in got:
                got.append(self._on_tool_record)
        else:
            hooks["tool"] = self._on_tool_record
        hooks["write"] = self._on_state_write
        # B7': the panel's own window, so the state's Esc filter knows an Esc there is the tool's (a floating panel)
        # and an Esc in any other window (Display Options) is that window's
        win = getattr(self.view, "window", None)
        hooks["panel_window"] = win if callable(win) else None

    def _unhook_keys(self) -> None:
        hooks = self._key_hooks()
        if hooks is None:
            return
        got = hooks.get("tool")
        if isinstance(got, list):
            while self._on_tool_record in got:
                got.remove(self._on_tool_record)
        elif got == self._on_tool_record:
            hooks["tool"] = []
        if hooks.get("write") == self._on_state_write:
            hooks["write"] = None
        hooks["panel_window"] = None

    def _on_tool_record(self, record: Any = None) -> None:
        """A change in the viewer state (B3's `STATE`): shown on the next poll (a drag of the wheel must not rebuild
        the panel per notch)."""
        self.__dict__["_record"] = record
        self._tool_dirty = True

    def _on_state_write(self, node: Any = None, result: Any = None) -> None:
        """The state wrote the node (a drag's release, a draw): cook in the panel's loading line; a draw's result
        names the locks that gave skin (Properties' Skin from). t199 P3: the panel's poll then runs as soon as the
        state's handler has returned (`poll_soon`: the timer's own poll), not up to SELECTION_POLL_MS later; a record
        change alone still waits for the timer (`_on_tool_record`)."""
        if isinstance(result, dict) and result.get("id") is not None and result.get("gave"):
            self.skin_from[int(result["id"])] = list(result["gave"])
        if isinstance(result, dict) and ("deleted" in result or "excluded" in result) and result.get("message"):
            self.view.set_message(str(result["message"]))   # t145: Del in the viewport says what went, on the panel too
        with self._busy("Lock shape"):
            pass
        soon = getattr(self.view, "poll_soon", None)
        if callable(soon):
            try:
                soon()
            except Exception:       # the timer's poll still comes; the state's write must go on
                pass

    def tool_now(self) -> str:
        return TOOL_PAINT if getattr(self, "paint_layer_id", None) is not None else self.tool

    # ------------------------------------------------------------------
    # One writer while Edit points is on (t90 F1-F3)
    # ------------------------------------------------------------------
    def state_owns_view(self) -> bool:
        """True while the viewer state's Edit points is on (entered from the panel, or by Enter in the viewport):
        then the state alone writes focus, strands and X-ray, and the panel only follows its picks. Without the
        state (outside Houdini, an older suite) the panel keeps writing the view itself."""
        mod = self.points_state()
        if mod is None or self.node is None:
            return False
        if self.tool == TOOL_POINTS:
            return True
        now = getattr(mod, "current_tool", None)
        try:
            return now is not None and now() == TOOL_POINTS
        except Exception:
            return False

    def picks_now(self):
        """The picks the state holds on the node (`adapter.picks`, a `points_keys.Picks`), or None when the adapter
        has none."""
        read = getattr(self.adapter, "picks", None)
        if read is None or self.node is None:
            return None
        try:
            return read(self.node)
        except Exception:
            return None

    def _picked_handles(self, ids: list[int]) -> list[tuple[int, int]]:
        picks = self.picks_now()
        if picks is None:
            return []
        try:
            return [(int(lk), int(k)) for lk, k in picks.handle_list() if int(lk) in ids]
        except Exception:
            return []

    def _view_back(self) -> None:
        """Edit points ended: the panel writes the view again (its selection, its X-ray level), once."""
        if self.node is None or not self.node_alive():
            return
        try:
            self._sync_viewport(quiet=True)
        except Exception:
            pass
        level = getattr(self.view, "xray_level", None)
        if level is not None:
            try:
                self.set_xray(level())
            except Exception:
                pass

    # ------------------------------------------------------------------
    # What the view shows
    # ------------------------------------------------------------------
    def _length_cm(self, lk: model.Lock) -> float:
        info = getattr(self, "_infos", {}).get(lk.id)
        if info is not None:
            return float(info.length) * self.unit_cm
        return float(lk.length) * self.unit_cm

    def _adapter_counts(self, ids: list[int]) -> dict[int, int]:
        """The handle counts the adapter (and so the viewer state) uses: `lock_handles`' count, from the measured
        spine's own length. `lock_infos`' length is not the same number (t82 GUI: hair_bang_03 read 5 in the panel
        and 4 in the adapter, its length at the 8 cm step). Kept per data shown."""
        read = getattr(self.adapter, "lock_handles", None)
        if read is None or self.node is None or not ids:
            return {}
        key = getattr(self, "_last_json", None)
        cache = self.__dict__.setdefault("_count_cache", {})
        if cache.get("_key") != key:
            cache.clear()
            cache["_key"] = key
        want = [i for i in ids if i not in cache]
        if want:
            try:
                got = read(self.node, want) or {}
            except Exception:
                got = {}
            for i in want:
                cache[i] = int(got[i]["count"]) if i in got and "count" in got[i] else None
        return {i: cache[i] for i in ids if cache.get(i) is not None}

    def handle_count(self, lk: model.Lock) -> int:
        got = self._adapter_counts([lk.id]).get(lk.id)
        if got is not None:
            return got
        try:
            return int(logic.lock_handle_count(lk, self._length_cm(lk)))
        except Exception:
            return logic.handle_count(self._length_cm(lk), lk.handles)

    def _selected_locks(self, data: model.GroomData) -> list[model.Lock]:
        return [lk for lk in (data.lock(i) for i in self.lock_ids_of(data, self.selection)) if lk is not None]

    def edit_targets(self, data: model.GroomData) -> tuple[list[int], str]:
        """(the locks Edit points shows handles on, why some selected ones show none): the selection's locks (a group
        counts as its locks) that the viewport draws; hidden or isolated-out ones are left out (review 8)."""
        if self.selection[0] not in ("locks", "group"):
            return [], ""
        ids = self.lock_ids_of(data, self.selection)
        drawn = self._drawn(data, ids)
        left = [i for i in ids if i not in drawn]
        why = ""
        if left:
            names = [data.lock(i).name for i in left if data.lock(i) is not None]
            out = "outside the isolate" if self._read_isolate() else "hidden"
            why = (f"{_names(names)} {'is' if len(names) == 1 else 'are'} {out}: no handles"
                   f" ({'press I to isolate it' if out != 'hidden' else 'turn its eye on to edit it'})")
        return drawn, why

    def tool_cells(self, data: model.GroomData | None = None) -> list[dict]:
        """The Tool bar: one cell a tool, the one in hand on. Paint dimmed with the reason unless one paint layer is
        selected; a click on it still says why (review 7)."""
        now = self.tool_now()
        problem = ""
        if self.node is not None and now != TOOL_PAINT:
            try:
                problem = self.paint_needs(data=data)
            except Exception:
                problem = ""
        cells = []
        for t in TOOLS:
            label, icon, tip = TOOL_WORDS[t]
            dim = t == TOOL_PAINT and bool(problem)
            cells.append({"id": t, "label": label, "icon": icon, "on": t == now, "dim": dim,
                          "tip": (f"Paint: {problem[0].lower() + problem[1:]}" if dim else tip)})
        return cells

    def tool_strip(self, data: model.GroomData | None = None) -> dict:
        """The tinted strip under the Tool bar: the settings of the tool in hand ({"tool": ...} alone: no strip of
        ours; Paint has v0.2a's Scalp strip)."""
        now = self.tool_now()
        if now == TOOL_DRAW:
            return {"tool": now, **self.new_lock, "tip": TAPER_TIP}
        if now != TOOL_POINTS or self.node is None:
            return {"tool": now}
        data = data or self._data or self.data()
        ids, _why = self.edit_targets(data)
        locks = [data.lock(i) for i in ids]
        self._adapter_counts(ids)                     # one adapter read for all of them
        counts = [self.handle_count(lk) for lk in locks]
        handles = handles_summary(counts, [lk.handles for lk in locks])
        edited = [lk.id for lk in locks if lk.edited]
        n = len(edited)
        auto_tip = "Handles back to auto: one every 8 cm, 4 to 12"
        if handles.get("mixed"):
            auto_tip += f" ({handles['set']} of the {len(locks)} locks have their own number)"
        picked = self._picked_handles(ids)
        tilt = picked_tilt(data, picked, {lk.id: c for lk, c in zip(locks, counts)})
        tilt["tip"] = TILT_TIP if tilt["n"] else TILT_NONE_TIP
        if tilt["mixed"]:
            tilt["tip"] += f" (the {tilt['n']} picked handles differ: a value sets them all)"
        cmap = {lk.id: c for lk, c in zip(locks, counts)}
        width = picked_section(data, picked, cmap, "width")
        thick = picked_section(data, picked, cmap, "thick")
        for got, words, tip_words in ((width, WIDTH_TIP, TIP_WIDTH_TIP), (thick, THICK_TIP, TIP_DEPTH_TIP)):
            got["tip"] = (tip_words if got.get("tip_handle") else words) if got["n"] else SECTION_NONE_TIP
            if got.get("tips"):
                got["tip"] += TIP_APART
        rec = getattr(points_keys(), "STATE", None)
        return {"tool": now, "who": who_text(locks, picked), "lock_ids": ids,
                "held": "redraw" if self.redraw else "", "redraw_tip": REDRAW_TIP, "tilt": tilt,
                "section_mode": getattr(rec, "mode", "") == "section", "section_tip": SECTION_TIP,
                "width": width, "thick": thick, "orient": getattr(rec, "orient", "world"),
                "through": bool(getattr(rec, "through", False)), "orient_tip": ORIENT_TIP, "through_tip": THROUGH_TIP,
                "reset_tilt": {"n": tilt["n"], "tip": RESET_TILT_TIP if tilt["n"] else TILT_NONE_TIP},
                "handles": handles, "handles_tip": HANDLES_TIP, "auto_tip": auto_tip,
                "reset": {"ids": edited, "n": n,
                          "tip": ("Reset shape: back to the measured spine (a drawn lock: the curve as drawn)"
                                  + (f" ({n} edited locks)" if n > 1 else "")) if n else
                          "Reset shape: nothing to reset (no edited lock selected)"}}

    def show_tools(self, data: model.GroomData | None = None) -> None:
        show = getattr(self.view, "show_tools", None)
        if show is None:
            return
        try:
            strip = self.tool_strip(data)
        except Exception:
            strip = {"tool": self.tool_now()}
        show(self.tool_cells(data), strip)

    def scalp_info(self, data: model.GroomData) -> dict:
        """`adapter.animated_scalp(node)` while drawn locks exist (U2), kept per data shown and frame (a scalp that
        is not finite at one frame says so at that frame): {"message": ...}."""
        drawn = tuple(lk.id for lk in data.locks if lk.drawn)
        read = getattr(self.adapter, "animated_scalp", None)
        if not drawn or read is None or self.node is None:
            return {}
        now = getattr(self.adapter, "current_frame", None)
        key = (drawn, getattr(self, "_last_json", None), now() if now is not None else None)
        if self._scalp_cache is not None and self._scalp_cache[0] == key:
            return self._scalp_cache[1]
        try:
            info = dict(read(self.node) or {})
        except Exception:
            info = {}
        self._scalp_cache = (key, info)
        return info

    def attach_spine(self, data: model.GroomData, rows: list[dict]) -> list[dict]:
        """Per lock row: `shape_edited`, `drawn`, `at_rest` (a drawn lock that stays at rest in a shot) and
        `editing` (its handles show); under All locks the density layers whose drawn lock was deleted.
        "editing" only in Edit points' Edit step (Enter, a double-click, a handle dragged), where the viewport shows
        the handles: in its Select step a picked lock is only selected (t179, the user 2026-12-12)."""
        at_rest = bool(self.scalp_info(data).get("message"))
        editing = set(self.edit_targets(data)[0]) if self.in_edit_step() else set()
        for row in rows:
            for child in row.get("children", []):
                if child.get("kind") != "locks":
                    continue
                lk = data.lock(child["id"])
                if lk is None:
                    continue
                child["shape_edited"] = lk.edited
                child["drawn"] = lk.drawn
                child["measured"] = lk.is_measured        # v0.3.x Measured: the lock menu's Measure / Measure again
                child["at_rest"] = lk.drawn and at_rest
                child["editing"] = lk.id in editing
        gone = no_lock_layers(data)
        if gone:
            for row in rows:
                if row.get("kind") == "defaults":
                    extra = []
                    for m in gone:
                        layer = self.layer_row(data, m)
                        layer["no_lock"] = True
                        extra.append(layer)
                    layers = row.setdefault("layers", [])
                    at = next((k for k, r in enumerate(layers) if r.get("layer") == "base"), len(layers))
                    layers[at:at] = extra
        return rows

    def spine_props(self, data: model.GroomData, props: dict) -> dict:
        """Lock / group Properties: the Shape detail, a drawn lock's Kind, Skin from and In shots, the Reset shape
        button (while no tool is on) and the Drawn shape values with Delete lock."""
        kind = props.get("kind")
        if kind not in ("locks", "group"):
            return props
        locks = self._selected_locks(data)
        if not locks:
            return props
        details = list(props.get("details", []))
        shape = shape_text(locks[0], self.handle_count(locks[0])) if len(locks) == 1 else shapes_text(locks)
        at = next((k + 1 for k, d in enumerate(details) if d[0] in ("Group", "Groups")), len(details))
        details.insert(at, ("Shape", shape))
        tilt = tilt_detail(locks[0], self.handle_count(locks[0])) if len(locks) == 1 else tilts_detail(locks)
        if tilt:
            details.insert(at + 1, ("Tilt", tilt))
        drawn = [lk for lk in locks if lk.drawn]
        scalp = self.scalp_info(data)
        if kind == "locks" and len(locks) == 1 and drawn:
            details[0] = ("Kind", "Drawn lock")
            gave = self.skin_from.get(drawn[0].id)
            if gave:
                details.append(("Skin from", ", ".join(gave)))
        if drawn and scalp.get("message"):
            details.append(("In shots", "at rest: no Animated scalp wired" if not scalp.get("wired") else
                            "at rest: the animated scalp's points differ", WARN_COLOR))
        props["details"] = details
        state = props.get("state")
        if isinstance(state, dict) and state:
            state["reset_ids"] = [lk.id for lk in locks if lk.edited]
            state["tool"] = self.tool_now()
            state["drawn_ids"] = [lk.id for lk in drawn] if kind == "locks" and len(drawn) == len(locks) else []
        if kind == "locks" and drawn and len(drawn) == len(locks):
            values = {}
            for key in ("width_cm", "thick_cm", "taper"):
                attr = LOCK_FIELD.get(key, key)        # the panel's key -> the Lock's field (W2B: thick_cm -> depth_cm)
                got = {round(float(getattr(lk, attr)), 4) for lk in drawn}
                values[key] = {"value": float(getattr(drawn[0], attr)), "mixed": len(got) > 1,
                               "range": DRAWN_RANGES[key], "label": DRAWN_LABELS[key], "unit": DRAWN_UNITS[key]}
            ramps = [w for w, on in (("Width", any(lk.width_ramp for lk in drawn)),
                                     ("Depth", any(lk.depth_ramp for lk in drawn))) if on]
            if ramps:   # t149: Tip taper does nothing there (Goat: every drawn lock had a Width ramp)
                values["taper"]["ramp"] = " and ".join(ramps)
            kinds = {lock_curve.clean_kind(lk.curve_kind) for lk in drawn}
            props["drawn_shape"] = {"ids": [lk.id for lk in drawn], "values": values,
                                    "note": "the next lock takes these" if self.tool_now() == TOOL_DRAW else "",
                                    # t250: the curve kind (one menu for the whole lock) and whether a card is known
                                    "curve": next(iter(kinds)) if len(kinds) == 1 else None,
                                    "carded": any(lk.card for lk in drawn)}
        props["drawn_ids"] = [lk.id for lk in drawn] if kind == "locks" and len(drawn) == len(locks) else []
        return props

    def spine_overview(self, data: model.GroomData, rows: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """Nothing selected: drawn and edited counts on the overview."""
        drawn = sum(lk.drawn for lk in data.locks)
        edited = sum(lk.edited for lk in data.locks)
        out = []
        for row in rows:
            if row[0] == "Locks" and drawn:
                row = ("Locks", f"{len(data.locks)}, {drawn} drawn")
            out.append(row)
        if edited:
            out.insert(1, ("Edited", f"{edited} lock{'s' if edited != 1 else ''}"))
        return out

    # ------------------------------------------------------------------
    # The Tool bar
    # ------------------------------------------------------------------
    def set_tool(self, tool: str) -> bool:
        """A Tool bar cell: the tool takes the viewport, the one that was on ends first (one tool at a time)."""
        if tool not in TOOLS:
            raise ValueError(tool)
        if self.node is None:
            return False
        now = self.tool_now()
        if tool == now:
            self.show_tools()
            return False
        if tool == TOOL_PAINT:
            problem = self.paint_needs()
            if problem:       # the dim cell says why on the message line (review 7)
                self.view.set_message(problem, error=True)
                self.show_tools()
                return False
            return bool(self.paint_on())
        if tool == TOOL_SELECT:
            done = bool(self.paint_off()) or self._end_shape_tool()
            self._show_tool_change()
            return done
        if getattr(self, "paint_layer_id", None) is not None:
            self.paint_off()
        rested = self.to_rest()     # W1 (note 54): the tools edit the rest groom
        if self.tool in (TOOL_POINTS, TOOL_DRAW):
            # t145: Edit points <-> Draw lock keeps the viewer in the node's state (it starts again in place)
            self._end_shape_tool(quiet=True, keep_viewer=True)
        self._hook_keys()
        data = self.data()
        self.tool = tool
        installed = self.points_state() is not None
        if tool == TOOL_POINTS:
            ids, why = self.edit_targets(data)
            self.redraw = False
            self._state_call("set_xray_on", bool(getattr(self, "xray", True)))   # Select's view rule
            self._state_call("enter_points", self.node, ids)
            self._picks_seen = None
            if not ids:
                text = ("Edit points: pick locks in the viewport (click their hair, drag a box), then Enter"
                        + (f"; {why}" if why else ""))
            else:
                names = [data.lock(i).name for i in ids]
                text = (f"Edit points on {_names(names)}: pick handles, then T / R / E for Houdini's handle, the"
                        " ring tilts; Esc steps back") + (f"; {why}" if why else "")
        else:
            self._state_call("enter_draw", self.node)
            self._state_call("set_new_lock", self.new_lock["width_cm"], self.new_lock["thick_cm"],
                             self.new_lock["taper"])
            self.__dict__["_draw_from"] = tuple(lk.id for lk in data.locks if lk.drawn)
            text = ("Draw lock: drag from the skin in the viewport; the new lock takes its skin at once and stays"
                    " selected; Esc ends")
        if not installed:
            text += f" ({NOT_INSTALLED})"
        self._state_call("set_rest_note", REST_NOTE if rested else "")
        self.view.set_message((REST_SAID + text) if rested else text)
        self._show_tool_change(data)
        return True

    def to_rest(self) -> bool:
        """W1 (note 54): Edit points, Draw lock and Paint edit the rest groom, so a node on Anim goes to Rest when one
        starts (the viewport's HUD and the result line say so). True when it was on Anim."""
        read = getattr(self, "deform_state", None)
        if read is None or not read()[1]:
            return False
        call = getattr(self.adapter, "set_shot_deform", None)
        if call is None or self.node is None:
            return False
        if self._run("Rest", lambda: call(self.node, False) or True) is None:
            return False
        self.show_deform()
        return True

    def toggle_tool(self, tool: str) -> bool:
        """The radial entries: the tool, or Select when it is already on."""
        return self.set_tool(TOOL_SELECT if self.tool_now() == tool else tool)

    def _state_step(self) -> str:
        mod = self.points_state()
        fn = getattr(mod, "current_step", None) if mod is not None else None
        try:
            return str(fn()) if fn is not None else ""
        except Exception:
            return ""

    def in_edit_step(self) -> bool:
        """Edit points is on and in its Edit step (the picked locks' handles show). A state that cannot say its
        step is not editing."""
        return self.tool_now() == TOOL_POINTS and self._state_step() == "edit"

    def enter_key(self) -> bool:
        """Enter in the panel, as Enter over the viewport: Edit points on; in its Select step, edit the picks."""
        if self.tool_now() != TOOL_POINTS:
            return self.set_tool(TOOL_POINTS)
        if self.points_state() is None or self._state_step() == "edit":
            return False
        self._state_call("set_step", "edit")
        self._tool_dirty = True
        return True

    def _end_shape_tool(self, quiet: bool = False, keep_viewer: bool = False) -> bool:
        """Edit points / Draw lock off (the viewer state left); False when neither was on. The panel writes the view
        again once Edit points has given it back. `keep_viewer`: the other shape tool starts next, so the viewer stays
        in the node's state (t145: leaving it for Select first was taken for the artist's pick, the tool ended)."""
        if self.tool not in (TOOL_POINTS, TOOL_DRAW):
            return False
        was = self.tool
        self.tool = TOOL_SELECT
        self.redraw = False
        if self.node is not None:
            if keep_viewer:
                self._state_call("exit_tool", "switch", False)
            else:
                self._state_call("exit_tool")
        if was == TOOL_POINTS:
            self._view_back()
        if not quiet:
            self.view.set_message("Select: the viewport picks locks again")
        return True

    def tool_off(self) -> bool:
        """Esc: the shape tool steps back first (then Paint, isolate, the selection: `escape`). With the state,
        Edit points goes Edit -> Select -> off as Esc over the viewport does (`escape` of the state)."""
        if self.tool not in (TOOL_POINTS, TOOL_DRAW):
            return False
        mod = self.points_state()
        if self.tool == TOOL_POINTS and getattr(mod, "escape", None) is not None:
            self._state_call("escape")
            now = getattr(mod, "current_tool", None)
            try:
                still = now is not None and now() == TOOL_POINTS
            except Exception:
                still = False
            if still:                  # Edit -> Select: the tool stays on
                self._tool_dirty = True
                self.show_tools()
                return True
            self.tool = TOOL_SELECT
            self.redraw = False
            self._view_back()
            self.view.set_message("Select: the viewport picks locks again")
            self._show_tool_change()
            return True
        if self._end_shape_tool():
            self._show_tool_change()
            return True
        return False

    def _show_tool_change(self, data: model.GroomData | None = None) -> None:
        if self.node is None or not self.node_alive():
            self.show_tools()
            return
        sync = getattr(self, "sync_tool_scalp", None)
        if sync is not None:
            sync()                    # Draw lock shows the scalp while it is on (lead 105, 2026-12-12)
        data = data or self.data()
        self._drop_gone_locks(data)   # poll_spine runs before the poll's refresh: an undo may have removed a pick
        self.view.show_tree(self.tree_rows(data))      # the editing rows' icons
        self.view.set_selection(self.selection)
        self.view.show_properties(self.properties(data))
        self.show_tools(data)

    def paint_on(self, layer_id: int | None = None, quiet: bool = False) -> bool:
        """Paint ends Edit points / Draw lock first (one tool at a time)."""
        if not self.paint_needs(layer_id):
            self._end_shape_tool(quiet=True)
        ok = super().paint_on(layer_id, quiet)   # type: ignore[misc]
        self.show_tools()
        return ok

    def paint_off(self) -> bool:
        done = super().paint_off()   # type: ignore[misc]
        if done:
            self.show_tools()
        return done

    @contextlib.contextmanager
    def inside_selection(self):
        """Inside Qt's selection signal of the tree (a row click): Paint going on / off there must not rebuild the
        tree (`_show_paint`), it waits for the next poll. A rebuild deleted the item Qt was selecting (t82 gui3
        crash) and re-selected the paint layer over the lock just clicked (gui4)."""
        before = self.__dict__.get("_inside_selection", False)
        self.__dict__["_inside_selection"] = True
        try:
            yield
        finally:
            self.__dict__["_inside_selection"] = before

    def _show_paint(self) -> None:
        if not self.__dict__.get("_inside_selection"):
            super()._show_paint()   # type: ignore[misc]
            return
        if hasattr(self.view, "set_paint_state"):
            self.view.set_paint_state(self.paint_layer_id is not None, self.brush_state())   # type: ignore[attr-defined]
        self._rows_dirty = True

    def select_layer(self, layer_id: int) -> None:
        """A layer row: the Paint cell is usable only on one paint layer, so the Tool bar follows."""
        with self.inside_selection():
            super().select_layer(layer_id)   # type: ignore[misc]
        if self.tool == TOOL_POINTS:
            self.spine_follow()
        else:
            self.show_tools()

    def _on_paint_exit(self) -> None:
        super()._on_paint_exit()   # type: ignore[misc]
        self.show_tools()

    def spine_follow(self, data: model.GroomData | None = None) -> None:
        """The selection changed: while Edit points is on its handles follow (hidden locks get none, and the
        message says why)."""
        if self.tool != TOOL_POINTS or self.node is None:
            self.show_tools(data)
            return
        data = data or self.data()
        ids, why = self.edit_targets(data)
        self._state_call("set_locks", ids)
        if why:
            self.view.set_message(why)
        # W1 (defect 10, the flicker on a pick): no tree rebuild here or on the next poll. The rows drew an "editing"
        # icon (note 24 dropped it), so every pick rebuilt the tree on the next poll, then again with the properties
        # when the state's picks came back (`poll_spine`). Never a rebuild inside Qt's selection signal either:
        # it deleted the item Qt was selecting (t82 gui3 crash)
        self.show_tools(data)

    def tool_reset(self) -> None:
        """Another node, or none: the shape tool ends (its state belonged to the old node)."""
        self._unhook_keys()
        if self.tool in (TOOL_POINTS, TOOL_DRAW):
            self.tool = TOOL_SELECT
            mod = self.points_state()
            fn = getattr(mod, "exit_tool", None) if mod is not None else None
            if fn is not None:
                try:
                    fn()
                except Exception:
                    pass
        self.redraw = False
        self._picks_seen = None
        self._scalp_cache = None
        self._spine_known = None

    def toggle_redraw(self, on: bool | None = None) -> bool:
        """The strip's Redraw toggle: the next drag on a handle redraws the lock (`held` "redraw"); again, or after
        that drag, it is off. Move / rotate / scale are Houdini's handle's own (T / R / E): no switch here."""
        on = (not self.redraw) if on is None else bool(on)
        self.redraw = on
        if on:
            self._state_call("set_mode", "redraw")
        else:
            rec = self.__dict__.get("_record")
            mode = getattr(rec, "mode", "move")
            self._state_call("set_mode", mode if mode in MODES and mode != "redraw" else "move")
        self.show_tools()
        return on

    def toggle_section(self, on: bool | None = None) -> bool:
        """The strip's Section toggle (= U in the viewport): Edit points' fourth handle mode; off: Move."""
        rec = getattr(points_keys(), "STATE", None)
        now = getattr(rec, "mode", "move") == "section"
        on = (not now) if on is None else bool(on)
        self._state_call("set_mode", "section" if on else "move")
        self.show_tools()
        return on

    def set_tilt_deg(self, value) -> bool:
        """The strip's Tilt field: the picked handles to this many degrees, one undo step (`adapter.set_tilt`)."""
        if self.node is None:
            return False
        deg = parse_degrees(value)
        if deg is None:
            self.view.set_message(numfield.refusal(value, "Tilt"), error=True)
            self.show_tools()
            return False
        deg, note = limits.clamped(limits.TILT, "Tilt", deg)
        data = self.data()
        ids = self.edit_targets(data)[0]
        picked = self._picked_handles(ids)
        if not picked:
            self.view.set_message(TILT_NONE_TIP, error=True)
            return False
        self._adapter_counts(ids)
        counts = {i: self.handle_count(data.lock(i)) for i in ids}
        now = picked_tilt(data, picked, counts)
        if not now["mixed"] and now["deg"] is not None and abs(now["deg"] - round(deg, 1)) < 0.05:
            self.show_tools()
            if note:
                self._warn(note)
            return False                     # the value it has: no undo step
        changes: dict[int, dict[int, float]] = {}
        for lid, k in picked:
            changes.setdefault(lid, {})[k] = math.radians(deg)
        res = self._spine_call("set_tilt", "Tilt handle", changes)
        if res is None:
            return False
        what = (f"{handle_name(picked[0][1])} of {data.lock(picked[0][0]).name}" if len(picked) == 1
                else f"{len(picked)} handles")
        said = f"Tilt {deg_text(deg)} on {what} (Ctrl+Z takes it back)"
        if note:
            self._warn(f"{note}; {said}")
        else:
            self.view.set_message(said)
        return bool(res.get("locks", True))

    def set_section_x(self, which: str, value) -> bool:
        """B7': the strip's Width x / Thickness x field: the picked handles to this multiplier, one undo step
        (`adapter.set_section`)."""
        if self.node is None:
            return False
        word = "Width" if which == "width" else "Depth"
        data = self.data()
        ids = self.edit_targets(data)[0]
        picked = self._picked_handles(ids)
        if not picked:
            self.view.set_message(SECTION_NONE_TIP, error=True)
            return False
        self._adapter_counts(ids)
        counts = {i: self.handle_count(data.lock(i)) for i in ids}
        now = picked_section(data, picked, counts, which)
        tip = bool(now.get("tip_handle"))             # t225: only tips of measured locks: their share
        field = f"Tip {word.lower()}" if tip else f"{word} ×"
        x = numfield.parse(value, (numfield.TIP,) if tip else numfield.TIMES)
        if x is None:
            self.view.set_message(numfield.refusal(value, field), error=True)
            self.show_tools()
            return False
        x, note = limits.clamped(limits.TIP_SHARE if tip else limits.SECTION_X, field, x)
        unset = tip and any(getattr(data.lock(i), "tip_width" if which == "width" else "tip_depth") is None
                            for i, _k in picked)
        if not now["mixed"] and now["x"] is not None and abs(now["x"] - round(x, 2)) < 0.005 and not unset:
            self.show_tools()
            if note:
                self._warn(note)
            return False
        if tip:
            res = self._spine_call("set_tip", f"Tip {word.lower()}", {lid: x for lid, _k in picked}, which)
            if res is None:
                return False
            what = data.lock(picked[0][0]).name if len(picked) == 1 else f"{len(picked)} locks"
            said = f"Tip {word.lower()} {round(x, 2):g} on {what} (Ctrl+Z takes it back)"
            if note:
                self._warn(f"{note}; {said}")
            else:
                self.view.set_message(said)
            return bool(res.get("locks", True))
        picked = [(lid, k) for lid, k in picked if not is_tip(data.lock(lid), k, counts.get(lid, 0))]
        changes: dict[int, dict[int, float]] = {}
        for lid, k in picked:
            changes.setdefault(lid, {})[k] = x
        res = self._spine_call("set_section", f"Handle {word.lower()}", changes, which)
        if res is None:
            return False
        what = (f"{handle_name(picked[0][1])} of {data.lock(picked[0][0]).name}" if len(picked) == 1
                else f"{len(picked)} handles")
        said = f"{word} {x_text(x)} on {what} (Ctrl+Z takes it back)"
        if note:
            self._warn(f"{note}; {said}")
        else:
            self.view.set_message(said)
        return bool(res.get("locks", True))

    def reset_tilt(self) -> bool:
        """B7' (the lead's call): the picked handles' tilt back to 0 in one click, one undo step."""
        data = self.data()
        ids = self.edit_targets(data)[0]
        picked = self._picked_handles(ids)
        if not picked:
            self.view.set_message(TILT_NONE_TIP, error=True)
            return False
        changes: dict[int, dict[int, float]] = {}
        for lid, k in picked:
            changes.setdefault(lid, {})[k] = 0.0
        res = self._spine_call("set_tilt", "Tilt handle", changes)
        if res is None:
            return False
        if res.get("locks"):
            self.view.set_message(f"Tilt 0° on {len(picked)} handle{'s' if len(picked) > 1 else ''} (Ctrl+Z takes it back)")
        else:
            self.view.set_message("Tilt: already 0°")
        return bool(res.get("locks"))

    def set_orient(self, mode: str) -> None:
        """B7': Houdini's xform handle orientation (World / Local / Scalp normal / View), view state."""
        pk = points_keys()
        if pk is None or mode not in pk.ORIENTS:
            raise ValueError(mode)
        if self._state_call("set_orient", mode) is None and pk.STATE.orient != mode:
            pk.update(orient=mode)
        self.show_tools()

    def toggle_through(self, on: bool | None = None) -> bool:
        """B7': Pick through (on) or only the locks in front (off, default), view state."""
        pk = points_keys()
        if pk is None:
            return False
        want = (not pk.STATE.through) if on is None else bool(on)
        if self._state_call("set_through", want) is None and pk.STATE.through != want:
            pk.update(through=want)
        self.show_tools()
        return want

    def set_new_lock(self, **fields) -> dict:
        """The next drawn lock's width / thickness (cm) and tip taper, from the strip (view state, no undo)."""
        notes: list[str] = []
        for key, value in fields.items():
            if key not in DRAWN_RANGES:
                raise KeyError(key)
            v = typed_value(key, value)
            if v is None:
                self.view.set_message(numfield.refusal(value, DRAWN_LABELS[key]), error=True)
                continue
            self.new_lock[key], note = limits.clamped(limits.DRAWN[key], DRAWN_LABELS[key], v)
            if note:
                notes.append(note)
        self._state_call("set_new_lock", self.new_lock["width_cm"], self.new_lock["thick_cm"], self.new_lock["taper"])
        self.show_tools()
        if notes:
            self._warn("; ".join(notes))
        return dict(self.new_lock)

    # ------------------------------------------------------------------
    # Commands: one adapter call each (its own undo step)
    # ------------------------------------------------------------------
    def _spine_call(self, name: str, what: str, *args, **kwargs) -> dict | None:
        fn = getattr(self.adapter, name, None)
        if fn is None:
            self.view.set_message(f"{what} needs a newer MONO Grooming adapter (v0.2b)", error=True)
            return None
        result = self._run(f"{config.HDA_LABEL}: {what}", lambda: fn(self.node, *args, **kwargs))
        if self.node is not None:
            self.refresh()
        return result

    @contextlib.contextmanager
    def _one_step(self, label: str):
        """Several adapter calls as one undo step: the adapter's `undo_group`, else Houdini's through it."""
        group = getattr(self.adapter, "undo_group", None)
        if group is None:
            undos = getattr(getattr(self.adapter, "hou", None), "undos", None)
            group = getattr(undos, "group", None)
        if group is None:
            yield
            return
        with group(label):
            yield

    def reset_shape(self, ids=None) -> bool:
        """Back to the measured spine (a drawn lock: the curve as drawn), one undo step; the hair comes from the
        cache."""
        data = self.data()
        ids = [int(i) for i in ids] if ids else [lk.id for lk in self._selected_locks(data) if lk.edited]
        if not ids:
            self.view.set_message("Reset shape: no edited lock selected")
            return False
        res = self._spine_call("reset_points", "Reset lock", ids)
        if res is None:
            return False
        self.view.set_message(f"{res.get('message', 'Reset')} (Ctrl+Z takes it back)")
        return bool(res.get("locks"))

    def step_handles(self, delta: int) -> bool:
        """Minus / plus: one handle fewer / more on each lock being edited (one undo step)."""
        if self.node is None:
            return False
        data = self.data()
        ids = self.edit_targets(data)[0] if self.tool_now() == TOOL_POINTS else self.lock_ids_of(data, self.selection)
        locks = [data.lock(i) for i in ids if data.lock(i) is not None]
        if not locks:
            self.view.set_message("Handles: select a lock", error=True)
            return False
        self._adapter_counts([lk.id for lk in locks])
        plan = stepped_counts({lk.id: self.handle_count(lk) for lk in locks}, delta)
        if not plan:
            end = config.HANDLES_MAX if delta > 0 else config.HANDLES_MIN
            self.view.set_message(f"Handles: {end} is the {'most' if delta > 0 else 'fewest'} a lock has")
            return False
        fn = getattr(self.adapter, "set_handle_count", None)
        if fn is None:
            self.view.set_message("Handles needs a newer MONO Grooming adapter (v0.2b)", error=True)
            return False
        label = config.UNDO_SPINE["handles"]

        def run():
            msgs = []
            with self._one_step(label):
                for count, lock_ids in sorted(plan.items()):
                    msgs.append(fn(self.node, lock_ids, count).get("message", ""))
            return msgs

        msgs = self._run(label, run)
        self.refresh()
        if msgs is None:
            return False
        self.view.set_message("; ".join(m for m in msgs if m) + " (Ctrl+Z takes it back)")
        self._state_call("set_locks", self.edit_targets(self.data())[0])
        return True

    def handles_auto(self) -> bool:
        """Back to the number by length on the selected locks that set their own."""
        data = self.data()
        ids = self.edit_targets(data)[0] if self.tool_now() == TOOL_POINTS else self.lock_ids_of(data, self.selection)
        own = [i for i in ids if data.lock(i) is not None and data.lock(i).handles is not None]
        if not own:
            self.view.set_message("Handles: already auto (one every 8 cm)")
            return False
        res = self._spine_call("set_handle_count", "Set handle count", own, None)
        if res is None:
            return False
        self.view.set_message(f"{res.get('message', 'Handles')}: back to auto (Ctrl+Z takes it back)")
        self._state_call("set_locks", self.edit_targets(self.data())[0])
        return True

    def set_drawn_value(self, key: str, value) -> bool:
        """A drawn lock's width / thickness / tip taper from its Drawn shape section, one undo step; the next lock
        drawn takes it too (review 4)."""
        if key not in DRAWN_RANGES:
            raise KeyError(key)
        v = typed_value(key, value)
        if v is None:
            self.view.set_message(numfield.refusal(value, DRAWN_LABELS[key]), error=True)
            return False
        v, note = limits.clamped(limits.DRAWN[key], DRAWN_LABELS[key], v)
        data = self.data()
        ids = [lk.id for lk in self._selected_locks(data) if lk.drawn]
        if not ids:
            return False
        res = self._spine_call("set_drawn", "Drawn lock settings", ids, **{key: v})
        if res is None:
            return False
        self.new_lock[key] = v
        self._state_call("set_new_lock", self.new_lock["width_cm"], self.new_lock["thick_cm"], self.new_lock["taper"])
        self.show_tools()
        text = res.get("message", "Drawn lock")
        if key == "width_cm" and res.get("locks"):
            text += "; regions out of date (its footprint changed): Update regions"
        if note:
            self._warn(f"{note}; {text}")
        else:
            self.view.set_message(text)
        return bool(res.get("locks"))

    def set_curve_kind(self, kind: str) -> bool:
        """t250: the selected drawn locks' curve (Through points / Smooth / Bezier), the shape kept as closely as the
        new kind can; one undo step."""
        kind = lock_curve.clean_kind(kind)
        ids = self.drawn_selected()
        if not ids:
            return False
        res = self._spine_call("set_curve_kind", "Curve", ids, kind)
        if res is None:
            return False
        self.view.set_message(res.get("message", f"Curve: {lock_curve.LABELS[kind]}"))
        return bool(res.get("locks"))

    def card_draw(self, ids=None) -> bool:
        """t250: the selected locks of the hair mesh become drawn locks along their cards (Draw from its card), one undo
        step; the curve is the Draw lock tool's."""
        data = self.data()
        ids = [int(i) for i in ids] if ids else [lk.id for lk in self._selected_locks(data) if not lk.drawn]
        if not ids:
            self.view.set_message("Draw from its card: select a lock of the hair mesh", error=True)
            return False
        kind = getattr(getattr(points_keys(), "STATE", None), "curve_kind", lock_curve.THROUGH)
        res = self._spine_call("convert_cards", "Lock from card", ids, kind=kind)
        if res is None:
            return False
        self.view.set_message(res.get("message", "Drawn from the card"))
        return bool(res.get("locks"))

    def card_measure(self, ids=None) -> bool:
        """t250: Measure from its card: the card's width, depth and twist onto each handle of the selected drawn
        locks, one undo step."""
        ids = [int(i) for i in ids] if ids else self.drawn_selected()
        if not ids:
            self.view.set_message("Measure from its card: select a drawn lock", error=True)
            return False
        res = self._spine_call("measure_from_card", "Measure from card", ids)
        if res is None:
            return False
        self.view.set_message(res.get("message", "Measured from the card"))
        return bool(res.get("locks"))

    def drawn_selected(self) -> list[int]:
        if self.node is None or self.selection[0] != "locks":
            return []
        data = self._data or self.data()
        return [i for i in self.selection[1] if data.lock(i) is not None and data.lock(i).drawn]

    def delete_drawn(self, ids=None) -> bool:
        """Delete drawn locks (the tree's trash, Del, the right-click menu, Properties' Delete lock): one undo step
        that gives their skin back to the neighbours; the message names those that took it."""
        ids = [int(i) for i in ids] if ids else self.drawn_selected()
        if not ids:
            self.view.set_message("Delete: only a drawn lock can be deleted (a lock of the hair mesh goes with its"
                                  " mesh piece)", error=True)
            return False
        res = self._spine_call("delete_drawn_locks", "Delete drawn lock", ids)
        if res is None:
            return False
        for i in res.get("locks", []):
            self.skin_from.pop(i, None)
        self.selection = ("none", ())
        self.view.set_selection(self.selection)
        self.view.show_properties(self.properties(self.data()))
        self._state_call("set_locks", [])
        self.show_tools()
        self.view.set_message(f"{res.get('message', 'Deleted')} (Ctrl+Z brings it back)")
        return bool(res.get("locks"))

    # ------------------------------------------------------------------
    # What the viewer state did (poll)
    # ------------------------------------------------------------------
    def poll_spine(self) -> None:
        """The viewer state ended or changed its tool / mode / next lock in the viewport: the panel follows."""
        if self._rows_dirty and self.node is not None:
            self._rows_dirty = False
            data = self.data()
            self.view.show_tree(self.tree_rows(data))
            self.view.set_selection(self.selection)
        mod = self.points_state()
        now = getattr(mod, "current_tool", None) if mod is not None else None
        changed = False
        was = self.tool
        if now is not None and self.tool in (TOOL_POINTS, TOOL_DRAW):
            try:
                got = now()
            except Exception:
                got = self.tool
            if got in (None, "", TOOL_SELECT, TOOL_PAINT):   # ended, or Paint took the viewport (yield_to_paint)
                self.tool = TOOL_SELECT
                changed = True
        elif now is not None and self.tool == TOOL_SELECT and self._adopt_state_tool(mod):
            changed = True
        if self._tool_dirty:
            self._tool_dirty = False
            rec = self.__dict__.get("_record")
            if rec is not None:
                self.redraw = getattr(rec, "held", "") == "redraw"
                for key in ("width_cm", "thick_cm", "taper"):
                    v = clean_value(key, getattr(rec, key, None))
                    if v is not None:
                        self.new_lock[key] = limits.DRAWN[key].clamp(v)
                t = getattr(rec, "tool", None)
                if t == TOOL_PAINT:
                    t = TOOL_SELECT        # the record says Paint: the panel's Paint is `paint_layer_id`
                if t in (TOOL_SELECT, TOOL_POINTS, TOOL_DRAW) and t != self.tool:
                    self.tool = t
                    changed = True
                text = getattr(rec, "message", "")
                if text:
                    self.view.set_message(str(text))
                if self.picks_now() is None:      # an adapter without the picks parm: the record's locks
                    self._follow_state_locks(rec)
            changed = True
        if self.tool != TOOL_POINTS:
            self.redraw = False
        if was == TOOL_POINTS and self.tool != TOOL_POINTS:
            self._picks_seen = None
            self._view_back()                     # the state gave the view back
        alive = changed and self.node is not None and self.node_alive()
        picks = self._follow_picks(show=not alive)      # a pick: its selection and properties when the locks changed, no
        # more; with a change of the state's record too (a click on hair), the rows and properties come once, below
        if changed:
            if alive:
                self._show_tool_change()
            else:
                self.show_tools()
        elif picks:
            self.show_tools()   # W1 (defect 10): the handles / tilt of the picks; no tree or properties rebuild

    def _adopt_state_tool(self, mod: Any) -> bool:
        """Edit points / Draw lock started in the viewport, not from the Tool bar (Enter over the node, a
        double-click, Houdini's Handles tool): the panel hooks on the state's record and shows the tool, its strip
        and its picks. t96: with only `set_tool` hooking, the panel stayed on Select (no strip, no Tilt field, no
        Redraw) for the whole session. Not on another node's tool, nor over Paint."""
        now = getattr(mod, "current_tool", None)
        try:
            got = now() if now is not None else None
        except Exception:
            return False
        if got not in (TOOL_POINTS, TOOL_DRAW) or self.node is None:
            return False
        if getattr(self, "paint_layer_id", None) is not None:
            return False
        keys = points_keys()
        rec = getattr(keys, "STATE", None) if keys is not None else None
        on = str(getattr(rec, "node", "") or "") if rec is not None else ""
        try:
            mine = str(self.node.path())
        except Exception:
            mine = ""
        if on and mine and on != mine:
            return False
        self._hook_keys()
        self.tool = got
        self._picks_seen = None
        if rec is not None and getattr(rec, "tool", None) == got:     # its message, Redraw, next lock's values
            self.__dict__["_record"] = rec
            self._tool_dirty = True
        return True

    def _follow_picks(self, show: bool = True) -> bool:
        """While the state owns the view, the panel's selection is the state's picked locks (`adapter.picks`): a
        click on hair, a box, N, an undo of a pick. Read only, never written back. True when the picks changed
        (the strip's handles and tilt follow too). `show` False: the caller shows the selection."""
        if not self.state_owns_view():
            self._picks_seen = None
            return False
        picks = self.picks_now()
        if picks is None:
            return False
        try:
            key = picks.to_json()
        except Exception:
            return False
        if key == self._picks_seen:
            return False
        self._picks_seen = key
        data = self.data()
        ids = [int(i) for i in picks.locks if data.lock(int(i)) is not None]
        shown, _why = self.edit_targets(data)
        if sorted(ids) != sorted(shown):
            self.selection = ("locks", tuple(ids)) if ids else ("none", ())
            if show:
                self.view.set_selection(self.selection)
                self.view.show_properties(self.properties(data))
        return True

    def _follow_state_locks(self, rec: Any) -> None:
        """An adapter without the picks parm: a click on hair in Edit points (the record's `lock_ids`) selects those
        locks here too; an empty list changes nothing."""
        if self.tool != TOOL_POINTS or getattr(rec, "tool", None) != TOOL_POINTS or self.node is None:
            return
        try:
            ids = [int(i) for i in (getattr(rec, "lock_ids", None) or ())]
        except (TypeError, ValueError):
            return
        if not ids:
            return
        data = self.data()
        known = {lk.id for lk in data.locks}
        ids = [i for i in ids if i in known]
        shown, _why = self.edit_targets(data)
        if not ids or sorted(ids) == sorted(shown):
            return
        self.selection = ("locks", tuple(ids))
        self.view.set_selection(self.selection)
        self.view.show_properties(self.properties(data))

    def spine_after_refresh(self, data: model.GroomData) -> None:
        """A drawn lock appeared while Draw lock is on: it becomes the selection (review 4) and the line says what
        it took; a drawn lock appeared or the node opened: the U2 line when it stays at rest in a shot."""
        drawn = tuple(lk.id for lk in data.locks if lk.drawn)
        known, self._spine_known = self._spine_known, drawn
        if known is None or self.tool != TOOL_DRAW:
            return
        new = [i for i in drawn if i not in known]
        if not new:
            return
        lk = data.lock(new[-1])
        rec = self.__dict__.get("_record")
        self.selection = ("locks", (lk.id,))
        self.view.set_selection(self.selection)
        self.view.show_properties(self.properties(data))
        text = getattr(rec, "message", "") or f"Drew {lk.name}"
        scalp = self.scalp_info(data).get("message", "")
        self.view.set_message(text + (f". {scalp}" if scalp else ""), error=False)

    def spine_notes(self) -> None:
        """Opening a node with drawn locks: the U2 line when they stay at rest in a shot."""
        if self.node is None:
            return
        try:
            data = self.data()
        except Exception:
            return
        self._spine_known = tuple(lk.id for lk in data.locks if lk.drawn)
        text = self.scalp_info(data).get("message", "")
        if text:
            self._warn(text)

    def _warn(self, text: str) -> None:
        try:
            self.view.set_message(text, warn=True)
        except TypeError:   # a view without the warning tone
            self.view.set_message(text, error=True)


WARN_COLOR = "#f5b14c"   # STATUS_COLORS[STATUS_PINNED]: Qt-free copy for the In shots detail (test holds it equal)

__all__ = ["SECTION_TIP", "SpineMixin", "TOOLS", "MODES", "TOOL_SELECT", "TOOL_POINTS", "TOOL_DRAW", "TOOL_PAINT", "TOOL_WORDS",
           "REDRAW_TIP", "TILT_TIP", "SHORTCUTS", "handles_summary", "stepped_counts", "shape_text", "shapes_text",
           "who_text", "handle_name", "deg_text", "parse_degrees", "lock_tilt_degrees", "tilt_detail", "tilts_detail",
           "picked_tilt", "clean_value", "no_lock_layers", "points_keys", "x_text", "parse_x", "is_tip", "tip_text", "picked_section"]
