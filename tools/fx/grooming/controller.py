"""
MONO Grooming panel controller: the panel's actions on one MONO Grooming node, through the adapter only.

The controller holds no copy of the node's data: every action reads `adapter.read_data(node)`, changes
it and stores it back with one `adapter.write_data(node, data, label)` (one undo step). It never imports
Qt or `hou`, so tests drive it with a fake adapter and a recording view. `run()` is the Houdini entry:
it imports `apps.houdini.grooming_adapter` and the Qt panel only then.

What the controller calls on its view (ui.GroomingUI, or a fake in tests):
  show_node(path, asset), show_tree(rows), set_selection(selection), show_properties(props),
  set_message(text, error=False), set_regions_stale(stale), set_display_state(mode, color_by),
  set_publish_version(version, note), set_isolate(text), set_publish_warning(text), set_xray_on(on)
"""

from __future__ import annotations

import contextlib

import math
from typing import Any, Callable

from tools.fx.grooming import config, limits, logic, model, strand_width, workspace
from tools.fx.grooming import numfield
from tools.fx.grooming.bones import BonesMixin
from tools.fx.grooming.layers import SEL_LAYER, LayersMixin
from tools.fx.grooming.effects_panel import EFFECT_KINDS_SEL, EffectsMixin
from tools.fx.grooming import spine
from tools.fx.grooming import points_keys as pk
from tools.fx.grooming.spine import SpineMixin
from tools.fx.grooming.cells import CellsMixin
from tools.fx.grooming.menus import MenusMixin
from tools.fx.grooming.shade import ShadeMixin
from tools.fx.grooming.shells_panel import ShellsMixin
from tools.fx.grooming.motion import MOTION_CHOICES, MOTION_KEY, MotionMixin
from tools.fx.grooming.side import SIDE_CHOICES, SIDE_KEY, SideMixin
from tools.fx.grooming.strand import StrandMixin
from tools.fx.grooming.node_pick import NodePickMixin
from tools.fx.grooming.shot_page import ShotPageMixin

# How often the panel reads the viewport selection and the node's data (ms)
SELECTION_POLL_MS = 400

# Slider range of each setting (the value itself is not clamped: a typed value outside stays)
SETTING_RANGES: dict[str, tuple[float, float]] = {
    "density": (0.0, 400.0),
    "strand_thickness": (0.0, 0.5),
    "width_mult": (0.0, 3.0),
    "depth_mult": (0.0, 3.0),
    "twist_add": (-6.2832, 6.2832),
    "root_skin": (0.0, 10.0),
    "join_limit": (0.0, 1.0),
    "depth_min": (0.0, 1.0),
    "root_spread_cm": (0.0, 20.0),
    "overlap_strength": (0.0, config.OVERLAP_STRENGTH_MAX),
    "overlap_edge": (0.0, 1.0),
    "overlap_stack": (0.0, 1.0),
}
# Names as Houdini uses them: Hair Generate's "Thickness" (and the `width` attribute) is one strand's, so
# the lock's measured cross-section is "Lock width" / "Lock depth" (W2B), never plain Width / Thickness.
SETTING_LABELS: dict[str, str] = {
    "density": "Density",
    "strand_thickness": "Thickness",
    "width_mult": "Lock width ×",
    "depth_mult": "Lock depth ×",
    "twist_add": "Twist +",
    "root_skin": "Root to skin",
    "join_limit": "Latest join",
    "depth_min": "Lock depth min",
    "root_spread_cm": "Root spread",
    "overlap_strength": "Strength",
    "overlap_edge": "Edge",
    "overlap_stack": "Stack",
}
# Settings that are a menu, not a slider: (stored value, word) per item. A stored value between items reads as the
# nearest one, a tie as the later one.
SETTING_CHOICES: dict[str, tuple[tuple[float, str], ...]] = {}
SETTING_CHOICES[MOTION_KEY] = MOTION_CHOICES   # v0.4 W6: the lock's Motion menu (not a setting: `motion.py`)
SETTING_CHOICES[SIDE_KEY] = SIDE_CHOICES       # v0.4 P8: the lock's Side menu (not a setting: `side.py`)
# The overlap sliders' presets (mockup B, the user's pick 2026-12-09): the row above Strength / Edge / Stack
OVERLAP_KEYS = ("overlap_strength", "overlap_edge", "overlap_stack")
OVERLAP_PRESET_LABELS: dict[str, str] = {"add": "Add", "blend": "Blend", "split": "Split", "win": "Win"}
OVERLAP_PRESET_TIPS: dict[str, str] = {
    "add": "Stack 1: where this lock overlaps another lock that adds too, both grow at full density",
    "blend": "Stack 0, Edge 0, Strength 1: the overlap is shared, more of it to the lock whose root is nearer",
    "split": "Stack 0, Edge 1, Strength 1: the overlap is cut by distance, each part to the nearer lock; the other "
             "locks' roots stay out of this lock's root area",
    "win": "Stack 0, Edge 0, Strength 4: this lock claims most of the overlap (about 80 / 20 next to a lock of "
           "Strength 1; it is relative); the other locks' roots stay out of its root area",
}


def choice_index(key: str, value: float) -> int:
    """The menu item a stored value reads as (`SETTING_CHOICES`)."""
    items = SETTING_CHOICES[key]
    return min(range(len(items)), key=lambda i: (abs(float(value) - items[i][0]), -items[i][0]))


def setting_text(key: str, value: float) -> str:
    """A setting's stored value as the panel says it: a menu's word (Compete / Overlap), else the number."""
    if key in SETTING_CHOICES:
        return SETTING_CHOICES[key][choice_index(key, value)][1]
    if key == "strand_thickness" and value < 0:
        return "the node's"
    return numfield.text(float(value) * SETTING_SCALE.get(key, 1.0)) + ("°" if key == "twist_add" else "")


# v0.4 root areas (docs/plans/grooming_territory.md; the user, 2026-12-08): Exclusive is a setting like Density;
# Root spread (`root_spread_cm`, default 0) sits under Advanced, folded
ADVANCED_SETTINGS: tuple[str, ...] = ()     # v14 (2026-12-10): the Advanced tab is gone, Root spread is under More
# v14 (the user's pick of v11 "A", drawn as v14, 2026-12-10): the Settings tab in sections, in this order. Shape rows
# first, then More (folded: settings most grooms never change), then OVERLAP (Preset + Strength / Edge / Stack)
SETTING_SECTIONS: dict[str, tuple[str, ...]] = {
    "shape": ("density", "strand_thickness", "width_mult", "depth_mult", "twist_add"),
    "more": ("root_skin", "join_limit", "depth_min", "root_spread_cm"),
    "overlap": ("overlap_strength", "overlap_edge", "overlap_stack"),
}
SECTION_CAPTIONS: dict[str, str] = {"overlap": "where this lock meets its neighbours", "look": "the lock's own cross-section and tilt",
                                     "shot": "how the lock moves with the animation"}
OWN_ONLY_SETTINGS: tuple[str, ...] = ()
SETTING_UNITS: dict[str, str] = {"density": "/cm²", "strand_thickness": "mm", "twist_add": "°", "root_skin": "cm", "root_spread_cm": "cm"}
# Stored value x scale = the value the panel shows (twist is stored in radians, shown in degrees like the
# measured twist)
SETTING_SCALE: dict[str, float] = {"twist_add": 180.0 / math.pi}
SETTING_TIPS: dict[str, str] = {
    "density": "Strands per cm² of skin (Hair Generate › Density); where locks overlap, their densities add "
               "unless the overlap row (Strength / Edge / Stack) shares it",
    "strand_thickness": "How thick each strand is, in mm (Hair Generate › Thickness), times the Thickness ramp under it. "
                        "Set nowhere: the node's Strand width. Drawn in the viewport, published and cached in shots",
    "width_mult": "Multiplies the lock's measured width (its hair mesh piece). Not the strand thickness",
    "depth_mult": "Multiplies the lock's measured depth (across the ribbon, square to its width). Not Hair Generate's strand "
                  "Thickness",
    "twist_add": "Degrees added to the lock's measured twist along its length",
    "root_skin": "Where the lock's root floats off the skin (a mesh lying on another lock), this length of it is "
                 "bent down so its strands grow from the skin, as guides do. Locks whose root touches the skin "
                 "are never changed. 0: off",
    "join_limit": "How far along the lock a strand may join it. A strand rooted past this share of the lock's "
                  "length grows from the lock's root instead, so a lock hanging free past the skin it lies on "
                  "gets no short strands joining it halfway. 1: off (strands join where their root is)",
    "depth_min": "The lock is at least this share of its width deep, after Lock depth ×: a flat ribbon gets "
                 "depth, an oval across (full in the middle, none at the edges). 0: off",
    "root_spread_cm": "How far past its root area (Width x Depth at the root) the lock may grow, in cm along the "
                      "skin, to fill bald gaps between locks. 0: the root area only",
    "overlap_strength": "How strongly this lock claims skin it overlaps with others (0-4): the share goes by Strength "
                        "/ distance from each root",
    "overlap_edge": "0: the overlap blends from one lock to the other; 1: it is cut by distance, each part to the "
                    "stronger claim",
    "overlap_stack": "1: on another lock that stacks too, both grow at full density (they add); 0: the overlap is "
                     "shared. Between a 1 and a 0 the overlap is shared",
}

DISPLAY_LABELS: dict[str, str] = {
    "mesh": "Mesh", "guide": "Guides", "hair_preview": "Hair preview", "hair": "Hair",
}
# "root_area" is Color by Root area (the user's name, 2026-12-08); the key stays for saved scenes
COLOR_BY_LABELS: dict[str, str] = {"lock": "Lock", "root_area": "Root area", "group": "Group",   # mockup D's order
                                    "whorl": "Whorl"}


def root_area_view() -> bool:
    """Can the node draw Color by Root area (`config.COLOR_BY` "root_area", index 2, the HDA's menu item)? Until it
    can, the panel says "update the suite"."""
    return bool(getattr(config, "ROOT_AREA_VIEW", False)) and "root_area" in config.COLOR_BY
# Match states as the panel words them ("unsure" is the data's word)
MATCH_LABELS: dict[str, str] = {"unsure": "check match", "new": "new", "ok": "ok"}

# Every undo step of the tool says whose it is, the same as the HDA's buttons (adapter.UNDO_PREFIX)
UNDO_PREFIX = f"{config.HDA_LABEL}: "
# t160 (077's speed round): settings a drag shows light (carried strands, no cook) and settings only the split reads
# (a tick shows nothing; the release writes and splits once)
CARRY_KEYS = ("width_mult", "depth_mult")
SPLIT_ONLY_KEYS = ("root_spread_cm", "overlap_strength", "overlap_edge", "overlap_stack")

# The defaults level is the tree's root group: every group sits inside it
ALL_LOCKS = "All locks"
NODE_STRAND_NAME = "the node's Strand width"      # where a Thickness no level sets comes from
STRAND_MM_DEFAULT = 0.1                           # that parm's default, for an adapter that cannot read it
SOURCE_NAMES: dict[str, str] = {"defaults": ALL_LOCKS, "builtin": "tool default", "mixed": "mixed"}

# Keys of the panel, listed while nothing is selected
SHORTCUTS: tuple[tuple[str, str], ...] = (
    ("Click a lock", "Edit it: it shows its real strands, the others x-ray"),
    ("F", "Frame the locks being edited in the viewport (nothing selected: the whole groom)"),
    ("X", "X-ray off / on: see the selection inside the real groom"),
    ("I", "Isolate the selection (again: show all), in the panel and over the viewport while Edit points is on"),
    ("Esc", "Leave isolate, else deselect: the whole groom as strands"),
    ("Alt+click an eye", "Show only that lock or group (again: the eyes as they were)"),
    ("Double-click a lock's name", "Rename it: Enter or a click elsewhere keeps the name, Esc leaves the old one"),
    ("F2", "Rename the current lock, group or layer"),
    ("Right-click a row", "Rename, Display, Flip root, Exclude from hair, Rename bones, Confirm match, group color"),
    ("Drag rows", "Reorder, or move locks into another group"),
    ("Ctrl+Z / Ctrl+Shift+Z", "Undo / redo"),
    ("Shift / Ctrl click", "Select several locks"),
) + spine.SHORTCUTS   # v0.2b: Enter, T / R / E, Esc, minus / plus, Del, C

# Selection kinds: what the properties column edits
SEL_NONE, SEL_DEFAULTS, SEL_GROUP, SEL_LOCKS, SEL_ORPHAN = "none", "defaults", "group", "locks", "orphan"

ORPHANS_ROW = "__orphans__"

# Drop positions in the tree (the view maps Qt's indicator to these)
DROP_ABOVE, DROP_BELOW, DROP_ON = "above", "below", "on"

# Scene units -> cm when neither the adapter nor the node says (scenes in metres)
DEFAULT_UNIT_CM = 100.0


def lock_color(lock_id: int) -> tuple[float, float, float]:
    """Colour of a lock when colouring by lock: logic.lock_color, the viewport's colour too."""
    return logic.lock_color(lock_id)


def report_text(counts: dict[str, int]) -> str:
    """One line for a DetectReport's counts."""
    total = counts.get("ok", 0) + counts.get("unsure", 0) + counts.get("new", 0)
    parts = [f"{counts.get('ok', 0)} ok"]
    if counts.get("unsure"):
        parts.append(f"{counts['unsure']} to check (Confirm all, or right click › Confirm match)")
    if counts.get("new"):
        parts.append(f"{counts['new']} new")
    if counts.get("orphaned"):
        parts.append(f"{counts['orphaned']} missing (kept with their settings)")
    return f"Detect locks: {total} lock{'s' if total != 1 else ''}, " + ", ".join(parts)


def _fmt(value: float) -> str:
    return f"{value:.3g}" if abs(value) < 1000 else f"{value:,.0f}"


def _floating_row(cm2: float, pending: bool = False) -> list[tuple[str, str]]:
    """The skin left thin on purpose under floating mesh: its roots start the lock, as a hand groom's do
    (no hair crossing the gap). Said in the panel so the artist does not read it as a fault. `pending`: the
    regions are catching up with the last edit, so the number is the one from before it (t169f)."""
    if cm2 < 0.05:
        return []
    if pending:
        return [("Thin under floating mesh", f"{_fmt(cm2)} cm² {PENDING_WORD}")]
    return [("Thin under floating mesh", f"{_fmt(cm2)} cm² (roots start the lock instead)")]


# t169f: a Mesh display edit leaves the Root area split to catch up (a second or so, or as soon as something reads
# it); meanwhile the numbers the split gives (strands, Thin under floating mesh) are the ones from before the edit
PENDING_WORD = "(updating)"
PENDING_HELP = "Regions are catching up with the last edit: this count is from before it and updates in a moment"
SPLIT_FAILED_TEXT = "Regions could not catch up with the last edit ({err}); edit again or Update regions"


def _cm(value: float) -> str:
    """A length in cm: one decimal from 10 cm, two below (a 4 mm fringe lock still reads)."""
    return f"{value:.1f} cm" if abs(value) >= 10 else f"{value:.2f} cm"


def _names(names: list[str], most: int = 3) -> str:
    """'a, b, c' or 'a, b, c +4'."""
    shown = ", ".join(names[:most])
    return shown + (f" +{len(names) - most}" if len(names) > most else "")


class GroomController(ShellsMixin, ShadeMixin, MenusMixin, CellsMixin, BonesMixin, SpineMixin, LayersMixin, EffectsMixin,
                      MotionMixin, SideMixin, StrandMixin, NodePickMixin, ShotPageMixin):
    """The panel's actions on one node. *view* gets what to show (see the module docstring)."""

    def __init__(self, adapter: Any, view: Any, node: Any = None) -> None:
        self.adapter = adapter
        self.view = view
        self.node = node
        self.selection: tuple[str, tuple] = (SEL_NONE, ())
        self.display_mode = "guide"
        self.color_by = "lock"
        self._last_json: str | None = None
        self._viewport_ids: list[int] = []
        self._infos: dict[int, logic.LockInfo] = {}
        self._node_lost = False
        self._data: model.GroomData | None = None   # last data shown: drag feedback reads it, never writes
        self.isolated: tuple[int, ...] | None = None  # lock ids shown alone in the viewport; None = all
        self.xray = True        # selected: the others see-through bands (False: every lock as strands)
        self._solo_before: dict | None = None   # eyes before an Alt+click, put back by the next one
        self._publish_armed: tuple | None = None      # what the publish warning named; a 2nd click goes on
        self._measure_armed: tuple | None = None      # the locks Measure again warned about; a 2nd click goes on
        self.unit_cm = DEFAULT_UNIT_CM
        self._drag_origin: str | None = None   # groom_data before a slider drag (preview_value)
        self._infos_for: str | None = None    # _infos_key of the data lock_infos was read for
        self._drag_preview = True             # dragged locks grow light (adapter.set_drag_preview)
        self._drag_origin_new = False
        self._drag_warned = False
        self._drag_factor: float | None = None
        self._carrying = False                  # t160: a Width / Depth drag is drawn light (adapter.drag_carry)   # the strand fraction a drag shows (logic.drag_factor)
        self._radial_said = False   # the panel asked once to pick the radial menu by hand
        if node is not None:
            self.set_node(node)

    # ------------------------------------------------------------------
    # Node and reading
    # ------------------------------------------------------------------
    def set_node(self, node: Any) -> None:
        self.paint_off()
        self.tool_reset()   # Edit points / Draw lock belonged to the old node
        self.focus_off()
        if self.node is not None:
            self.tool_scalp_drop()
        o = getattr(self, "overlays", None)
        if self.node is not None and o and (o["scalp"] or o["source"] != "off") and not self._siblings():
            self.overlays = {"scalp": False, "source": "off"}   # the old node's overlays go with it (unless shown elsewhere)
            self._draw_overlays()
        self.node = node
        self._path = self.node_path() if node is not None else ""   # said when the node is gone
        self._node_lost = False
        self.selection = (SEL_NONE, ())
        self.reach_from = (SEL_NONE, ())    # v0.3: the lock rows the Effects tab marks reach for
        self.section_key, self.section_point = 0, None
        self._viewport_ids = []
        self._publish_armed = None
        self.unit_cm = self._read_unit_cm()
        state = getattr(self.adapter, "display_state", None)  # optional: the node's own display parms
        if state is not None:
            try:
                self.display_mode, self.color_by = state(node)
            except Exception:
                pass
        self.overlays = {"scalp": False, "source": "off"}
        shared = self._sibling_overlays()
        defaults = getattr(self.adapter, "overlay_defaults", None)
        if shared is not None:
            self.overlays.update(shared)    # another panel on this node: its overlays (one set a node, 075's item 4)
        elif defaults is not None and node is not None:
            try:
                self.overlays.update(defaults(node))
            except Exception:
                pass
        self.refresh()
        self.view.set_display_state(self.display_mode, self.color_by)
        if hasattr(self.view, "set_overlays"):
            self.view.set_overlays(dict(self.overlays))
        if node is not None and (self.overlays["scalp"] or self.overlays["source"] != "off"):
            self._draw_overlays()
        self.show_deform()
        self.refresh_publish_version()
        self.show_primary()
        self.bones_reset()   # v0.4 W3: the Bones toggle says what is drawn for this node
        self.load_notes()
        self.spine_notes()
        self.show_tools()
        level = getattr(self.view, "xray_level", None)
        if level is not None:
            self.set_xray(level())
        others = getattr(self.view, "others_mode", None)
        if others is not None:
            self.set_others_mode(others())
        exr = getattr(self.view, "edit_xray_on", None)
        if exr is not None:
            self.set_edit_xray(exr())
        self.attach_shade()   # t166 Quick shade
        self.remember_selection()   # Follows selection: what is selected now does not take the panel back

    def set_xray(self, level: str) -> bool:
        """X-ray strength of the locks out of focus (the artist's own choice, kept by the panel)."""
        call = getattr(self.adapter, "set_xray_opacity", None)
        alpha = config.XRAY_LEVELS.get(level)
        if call is None or alpha is None or self.node is None:
            return False
        if self.state_owns_view():   # one writer while Edit points is on: the level is set again when it ends
            return False
        return self._run("X-ray", lambda: call(self.node, alpha) or True) is not None

    def set_others_mode(self, mode: str) -> bool:
        """How the locks out of focus are drawn (config.OTHERS_MODES; the artist's choice, kept by the panel). A view
        setting: no undo step, and Edit points does not write it, so it applies while the tool runs too."""
        call = getattr(self.adapter, "set_others_mode", None)
        if call is None or self.node is None or mode not in config.OTHERS_MODES:
            return False
        return self._run("Other locks", lambda: call(self.node, mode) or True) is not None

    def set_edit_xray(self, on: bool) -> bool:
        """The edited locks in X-ray while Edit points runs (the points state draws them)."""
        call = getattr(self.adapter, "set_edit_xray", None)
        if call is None or self.node is None:
            return False
        return self._run("X-ray", lambda: call(self.node, bool(on)) or True) is not None

    def data(self) -> model.GroomData:
        return self.adapter.read_data(self.node)

    def _read_unit_cm(self) -> float:
        """cm per scene unit: `adapter.unit_cm(node)` when it has it, else the node's `unit_cm` parm."""
        for read in (getattr(self.adapter, "unit_cm", None), lambda n: n.evalParm("unit_cm")):
            if read is None:
                continue
            try:
                value = float(read(self.node))
            except Exception:
                continue
            if value > 0:
                return value
        return DEFAULT_UNIT_CM

    def _read_isolate(self) -> tuple[int, ...] | None:
        read = getattr(self.adapter, "isolate_ids", None)  # session 009's adapter; absent = never isolated
        if read is None or self.node is None:
            return None
        try:
            ids = read(self.node)
        except Exception:
            return None
        return tuple(sorted(ids)) if ids else None

    def _prune_isolate(self, data: model.GroomData) -> tuple[int, ...] | None:
        """The isolate, without locks the data no longer holds (t145, the Goat's item 12: the panel once read
        "Isolated:" with no lock and every lock was hidden). Ids gone (a drawn lock deleted or undone while
        isolated) leave the isolate; none left ends it, so an isolate never hides every lock."""
        ids = self._read_isolate()
        if not ids:
            return None
        live = {lk.id for lk in data.locks}
        keep = tuple(i for i in ids if i in live)
        if keep == ids:
            return ids
        call = getattr(self.adapter, "set_isolate", None)
        if call is not None:
            try:
                call(self.node, list(keep) or None)
            except Exception:
                pass
        if not keep:
            self.view.set_message("Isolate ended: its locks are gone; every lock shows again")
        return keep or None

    def node_path(self) -> str:
        path = getattr(self.node, "path", None)
        return path() if callable(path) else str(self.node or "")

    def node_alive(self) -> bool:
        """False once the node was deleted (or File > New): Houdini raises on any call to it then."""
        if self.node is None:
            return False
        try:
            self.node_path()
        except Exception:
            return False
        return True

    def node_gone(self) -> None:
        """The node is gone: the panel shows no node, says so once, and the poll stops reading it (the poll
        returns at once while there is no node). Nothing is called on the dead node."""
        path = getattr(self, "_path", "") or "The MONO Grooming node"
        self.paint_layer_id = None
        self._display_before_paint = None
        self.tool_reset()
        exit_ = getattr(self.adapter, "paint_exit", None)
        if exit_ is not None:
            try:
                exit_(None)   # the brush state, not the node
            except Exception:
                pass
        self.node = None
        self._data = None
        self._last_json = None
        self.selection = (SEL_NONE, ())
        self._viewport_ids = []
        self.view.show_node("", "")
        self.view.show_tree([])
        self.view.set_selection(self.selection)
        self.view.show_properties({"kind": SEL_NONE, "title": "", "settings": [], "measured": [],
                                   "overview": [], "attribs": "", "shortcuts": SHORTCUTS})
        if hasattr(self.view, "set_paint_state"):
            self.view.set_paint_state(False, self.brush_state())
        self.view.set_message(f"{path} no longer exists (deleted, or a new scene): pick a MONO Grooming node from the"
                              " node menu, or select one with Follow selection on", error=True)

    def refresh(self, data: model.GroomData | None = None) -> None:
        """Show the node again: tree, properties, warnings. Measured values are read from the cook."""
        if self.node is None:
            return
        data = data or self.data()
        self._last_json = data.to_json()
        self._strand_mm_shown = self.node_strand_mm()
        self._data = data
        self.isolated = self._prune_isolate(data)
        self.effects_view_state()   # v0.3: solo, Color by influence (view state on the node)
        self.split_pending = self._split_behind()
        key = self._infos_key(data) + ("|pending" if self.split_pending else "")
        if key != self._infos_for:      # an eye, a display or the order measures nothing new
            try:
                self._infos = {info.id: info for info in self.adapter.lock_infos(self.node)}
                self._infos_for = key
            except Exception:
                self._infos, self._infos_for = {}, None
        self._drop_gone_selection(data)
        self.view.show_node(self.node_path(), data.asset)
        self.view.show_tree(self.tree_rows(data))
        self.view.set_selection(self.selection)
        self.view.show_properties(self.properties(data))
        self.show_tools(data)
        self.spine_after_refresh(data)
        self.show_effects(data)   # v0.3: the Effects tab
        self.show_shells(data)    # D2: hair shells
        if getattr(self, "overlays", {}).get("source") == "carried":
            self._draw_overlays()     # the carried mesh follows each edit
        self.bones_redraw()           # v0.4 W3: the drawn chains follow the guides
        try:
            self.view.set_regions_stale(data.regions_stale, data.stale_why)
        except TypeError:   # a view without the reasons
            self.view.set_regions_stale(data.regions_stale)
        if hasattr(self.view, "set_review"):
            self.view.set_review(*self.review_counts(data))
        self.view.set_isolate(self.isolate_text(data))
        if hasattr(self.view, "set_hair_mesh"):     # t151: no hair mesh wired, Detect off and one line why
            self.view.set_hair_mesh(self.hair_wired(), config.NO_HAIR_MESH_TEXT)
        if hasattr(self.adapter, "set_focus"):
            # an eye or a group's eye may have hidden or shown the selection: focus and strands only on
            # drawn locks (the adapter writes only when they change)
            self._sync_viewport(data, quiet=True)
        if self._publish_armed is not None and self._publish_armed != self._publish_risks(data):
            self._publish_armed = None  # what was hidden changed: the warning no longer says what is true
            self.view.set_publish_warning("")

    def _say_split_error(self) -> None:
        """t169f: a catch-up of the split that failed goes on the result line once (the adapter's `split_error`)."""
        fn = getattr(self.adapter, "split_error", None)
        try:
            err = fn(self.node) if fn is not None and self.node is not None else ""
        except Exception:
            err = ""
        if err and err != getattr(self, "_split_error_said", ""):
            self.view.set_message(SPLIT_FAILED_TEXT.format(err=err), error=True)
        self._split_error_said = err

    def _split_behind(self) -> bool:
        """t169f: the regions are catching up with a Mesh display edit (the adapter's `split_behind`)."""
        fn = getattr(self.adapter, "split_behind", None)
        try:
            return bool(fn(self.node)) if fn is not None and self.node is not None else False
        except Exception:
            return False

    @staticmethod
    def _infos_key(data: model.GroomData) -> str:
        """What the measured values (lock_infos) depend on: the data without eyes, displays and order.
        Reading them costs a cook of the spines and regions, so a hide or a show does not."""
        d = model.GroomData.from_json(data.to_json())
        for row in [*d.locks, *d.groups]:
            row.visible, row.display = True, None
        d.locks.sort(key=lambda lk: lk.id)
        d.groups.sort(key=lambda g: g.id)
        return d.to_json()

    def _drop_gone_locks(self, data: model.GroomData) -> None:
        """Lock ids that no longer exist leave the selection; none left = SEL_NONE. An undo can remove a lock
        between two refreshes, and the poll's other readers (`poll_spine`) run before the refresh."""
        kind, ids = self.selection
        if kind == SEL_LOCKS:
            kept = tuple(i for i in ids if data.lock(i) is not None)
            if kept != tuple(ids):
                self.selection = (SEL_LOCKS, kept) if kept else (SEL_NONE, ())

    def _drop_gone_selection(self, data: model.GroomData) -> None:
        kind, ids = self.selection
        if kind == SEL_LOCKS:
            self._drop_gone_locks(data)
        elif kind == SEL_GROUP and not any(lk.group == ids[0] for lk in data.locks) and data.group(ids[0]) is None:
            self.selection = (SEL_NONE, ())
        elif kind == SEL_ORPHAN:
            kept = tuple(i for i in ids if any(o.id == i for o in data.orphans))
            self.selection = (SEL_ORPHAN, kept) if kept else (SEL_NONE, ())
        elif kind == SEL_LAYER and data.mask(ids[0]) is None:   # deleted, or undone away
            if self.paint_layer_id == ids[0]:
                self.paint_off()
            self.selection = (SEL_NONE, ())
        self.effects_drop_gone(data)   # v0.3: an effect or its mask deleted or undone away

    # ------------------------------------------------------------------
    # What the view shows
    # ------------------------------------------------------------------
    def row_color(self, data: model.GroomData, lock: model.Lock) -> tuple[float, float, float]:
        if self.color_by == "group":
            g = data.group(lock.group)
            return tuple(g.color) if g else (0.6, 0.6, 0.6)  # type: ignore[return-value]
        if self.color_by == "whorl":
            w = data.whorl_of(lock.id)
            return logic.whorl_color(w.id if w is not None else None)
        return lock_color(lock.id)

    def _strands_of(self, lock_id: int) -> int | None:
        """The strands a lock grows as last measured (`lock_infos`), None before a measure."""
        info = self._infos.get(lock_id)
        return int(info.strands) if info is not None else None

    def tree_rows(self, data: model.GroomData) -> list[dict]:
        """All locks (the defaults: the view shows the groups inside it), then group › lock rows, then
        Missing locks. Locks of a group the data does not list still get a row (named by the group id),
        so no lock is out of sight."""
        rows: list[dict] = [{"kind": SEL_DEFAULTS, "id": "", "name": ALL_LOCKS, "badges":
                             ["edited"] if data.defaults else [],
                             # the lock count on the row (the user's ask, 2026-12-07); Deleted locks not in it
                             "count": sum(lk.group != config.DELETED_GROUP for lk in data.locks),
                             "meta": "Settings every lock takes, unless its group or the lock sets its own"}]
        isolated = set(self.isolated) if self.isolated else None
        deleted_row = None
        for gid in self._group_order(data):
            g = data.group(gid)
            group_visible = g.visible if g else True
            locks = [lk for lk in data.locks if lk.group == gid]
            children = [{
                "kind": SEL_LOCKS, "id": lk.id, "name": lk.name or f"lock {lk.id}",
                "color": self.row_color(data, lk), "visible": lk.visible, "display": lk.display,
                # The group wins: a shown lock of a hidden group is hidden, its own state kept for later
                "hidden_by_group": not group_visible,
                "isolated_out": isolated is not None and lk.id not in isolated,
                "isolated_in": isolated is not None and lk.id in isolated,
                "root_flip": lk.root_flip, "excluded": lk.excluded,
                # whorls tagged by hand (2026-12-10): the row names its whorl, the menu adds / removes
                "whorl": (lambda w: {"id": w.id, "name": w.name} if w is not None else None)(data.whorl_of(lk.id)),
                # A5 look B: the strands it grows (lock_infos, the last cook), None before the first measure
                "strands": self._strands_of(lk.id),
                # "new" only while a missing lock's settings could go to it; "unsure" always asks
                "badges": (["edited"] if lk.overrides else []) + ([lk.match] if lk.match == "unsure" or
                                                                   (lk.match == "new" and data.orphans) else []),
            } for lk in locks]
            badges = ["edited"] if g and g.overrides else []
            if any(c["strands"] is not None for c in children):
                group_strands = sum(c["strands"] or 0 for c in children if not c["excluded"])
            else:
                group_strands = None
            if any("unsure" in c["badges"] for c in children):
                badges.append("unsure")
            if any("new" in c["badges"] for c in children):
                badges.append("new")
            rows.append({
                "kind": SEL_GROUP, "id": gid, "name": (g.name if g else gid) or "(no group)",
                "color": tuple(g.color) if g else (0.6, 0.6, 0.6),
                "visible": group_visible, "display": g.display if g else None,
                "isolated_out": isolated is not None and not any(lk.id in isolated for lk in locks),
                "isolated_in": isolated is not None and any(lk.id in isolated for lk in locks),
                "badges": badges, "meta": f"{len(locks)} lock{'s' if len(locks) != 1 else ''}",
                "count": len(locks), "strands": group_strands,
                "children": children,
            })
            if gid == config.DELETED_GROUP:   # t147: after Missing locks, at the tree's top level, as Missing locks
                deleted_row = rows.pop()
                deleted_row.update(deleted=True, badges=[], display=None, strands=None,
                                   meta=f"{len(locks)} of deleted groups, no hair; Move to group brings one back")
        if data.orphans:
            rows.append({
                "kind": ORPHANS_ROW, "id": ORPHANS_ROW, "name": "Missing locks", "badges": [],
                "meta": f"{len(data.orphans)} no longer in the hair mesh, settings kept",
                "children": [{"kind": SEL_ORPHAN, "id": o.id, "name": o.name or f"lock {o.id}",
                              "badges": ["edited"] if o.overrides else [], "meta": o.group}
                             for o in data.orphans],
            })
        if deleted_row is not None and deleted_row["children"]:
            rows.append(deleted_row)
        counted = [r["strands"] for r in rows if r.get("kind") == SEL_GROUP and not r.get("deleted")
                   and r.get("strands") is not None]
        rows[0]["strands"] = sum(counted) if counted else None
        if getattr(self, "split_pending", False):     # t169f: the counts are from before the last edit
            for r in rows:
                if r.get("strands") is not None:
                    r["pending"] = True
        rows = self.attach_cells(data, self.attach_spine(data, self.attach_layers(data, rows)))   # A5: Skin / Guide
        return self.attach_bones(data, rows)   # v0.4 W3: Show of the review strip

    @staticmethod
    def _group_order(data: model.GroomData) -> list[str]:
        """Groups as the tree shows them: the data's order, then groups only the locks name."""
        group_ids = [g.id for g in data.groups if g.id != config.DELETED_GROUP]
        order = group_ids + sorted({lk.group for lk in data.locks} - set(group_ids) - {config.DELETED_GROUP})
        has_deleted = data.group(config.DELETED_GROUP) is not None or \
            any(lk.group == config.DELETED_GROUP for lk in data.locks)
        return order + [config.DELETED_GROUP] if has_deleted else order   # t147: Deleted locks always last

    def _own_level(self, data: model.GroomData) -> tuple[str, list[dict[str, float]]]:
        """(source name of the selection's own level, the override dicts an edit writes into)."""
        kind, ids = self.selection
        if kind == SEL_DEFAULTS:
            return "defaults", [data.defaults]
        if kind == SEL_GROUP:
            return "group", [self._ensure_group(data, ids[0]).overrides]
        if kind == SEL_LOCKS:
            return "lock", [lk.overrides for lk in (data.lock(i) for i in ids) if lk is not None]
        return "", []

    def node_strand_mm(self) -> float:
        """The node's Strand width in mm: what Thickness shows while no level sets it."""
        read = getattr(self.adapter, "strand_width_mm", None)
        try:
            return float(read(self.node)) if read is not None and self.node is not None else STRAND_MM_DEFAULT
        except Exception:
            return STRAND_MM_DEFAULT

    def _value_and_source(self, data: model.GroomData, key: str) -> tuple[float, str, bool]:
        """`_stored_value`, with the node's Strand width in the place of a Thickness no level sets."""
        value, source, mixed = self._stored_value(data, key)
        if key == "strand_thickness" and value < 0:
            value = self.node_strand_mm()
        return value, source, mixed

    def _stored_value(self, data: model.GroomData, key: str) -> tuple[float, str, bool]:
        """(value, where it comes from, whether the selected locks differ). Several locks whose values
        differ show "mixed" (the value given is the first lock's, for the slider); sources that differ
        give the source "mixed"."""
        kind, ids = self.selection
        if kind == SEL_DEFAULTS:
            if key in data.defaults:
                return data.defaults[key], "defaults", False
            return model.BUILTIN_DEFAULTS[key], "builtin", False
        if kind == SEL_GROUP:
            g = data.group(ids[0])
            if g is not None and key in g.overrides:
                return g.overrides[key], "group", False
            if key in data.defaults:
                return data.defaults[key], "defaults", False
            return model.BUILTIN_DEFAULTS[key], "builtin", False
        values = [(data.resolve(i)[key], data.source_of(i, key)) for i in ids if data.lock(i) is not None]
        if not values:       # no lock of the selection exists (callers drop them first; never raise in a poll)
            return model.BUILTIN_DEFAULTS[key], "builtin", False
        value, source = values[0]
        same = (lambda a, b: choice_index(key, a) == choice_index(key, b)) if key in SETTING_CHOICES             else (lambda a, b: a == b)      # a menu: 0.7 and 1 are both Overlap, not "mixed"
        mixed = any(not same(v, value) for v, _s in values[1:])
        if any(s != source for _v, s in values[1:]):
            source = "mixed"
        return value, source, mixed

    def properties(self, data: model.GroomData | None = None) -> dict:
        """What the properties column shows for the selection: a title, a slider per setting (value,
        where it comes from, whether Reset applies) and the measured values."""
        data = data or self.data()
        self._drop_gone_locks(data)   # a poll must never raise on ids an undo removed
        kind, ids = self.selection
        if kind == SEL_LAYER:
            return self.layer_properties(data)
        if kind in EFFECT_KINDS_SEL:
            return self.effect_properties(data)
        if kind == SEL_NONE:
            overview, attribs = self._with_geometry(self.spine_overview(data, self._overview(data)), None)
            return {"kind": SEL_NONE, "title": "", "settings": [], "measured": [],
                    "overview": overview, "attribs": attribs, "shortcuts": SHORTCUTS}
        if kind == SEL_ORPHAN:
            picked = [o for o in data.orphans if o.id in ids]
            if len(picked) > 1:          # t145: several missing locks: their names, Delete acts on all of them
                return {"kind": kind, "title": f"{len(picked)} missing locks",
                        "subtitle": "No longer in the hair mesh; settings kept until deleted or given to a lock",
                        "settings": [], "measured": [("Missing", _names([o.name or f"lock {o.id}" for o in picked], 6))],
                        "targets": [], "orphan_ids": [o.id for o in picked]}
            o = picked[0]
            kept = ", ".join(f"{SETTING_LABELS[k]} {setting_text(k, v)}" for k, v in model.numeric(o.overrides).items()
                             if k in SETTING_LABELS) + (", Section" if model.SECTION_SETTING in o.overrides else "") + (
                                 f", {strand_width.RAMP_LABEL}" if model.STRAND_RAMP_SETTING in o.overrides else "")
            kept = kept.lstrip(", ") or "none"
            return {"kind": kind, "title": o.name or f"lock {o.id}",
                    "subtitle": f"Missing lock from {o.group or 'no group'}: no longer in the hair mesh",
                    "settings": [], "measured": [("Kept settings", kept)],
                    "targets": self.give_targets(data, o), "orphan_ids": [o.id]}
        own, levels = self._own_level(data)
        settings, advanced = [], []
        for key in model.SETTING_KEYS:
            value, source, mixed = self._value_and_source(data, key)
            if key in OWN_ONLY_SETTINGS and not any(key in lv for lv in levels) and source != "mixed":
                continue        # t152: shown only where this level sets its own (a drawn lock does)
            section = next((n for n, ks in SETTING_SECTIONS.items() if key in ks), "more")
            n_set = sum(key in lv for lv in levels)
            # states v02 (4): set on every picked lock = "own"; on some of them = "some" (a dashed bar, "set on 1 of 3")
            mark = ("own" if levels and n_set == len(levels) else "some" if n_set else
                    "group" if kind == SEL_LOCKS and source == "group" else "")
            (advanced if key in ADVANCED_SETTINGS else settings).append({
                "section": section, "mark": mark, "set_on": (n_set, len(levels)) if mark == "some" else None,
                "key": key, "label": SETTING_LABELS[key], "unit": SETTING_UNITS.get(key, ""),
                "value": value, "source": source, "source_name": (
                    NODE_STRAND_NAME if key == "strand_thickness" and source == "builtin" else self._source_name(data, source)),
                "below": self._below(data, key), "mixed": mixed, "range": SETTING_RANGES[key],
                "resettable": any(key in lv for lv in levels), "scale": SETTING_SCALE.get(key, 1.0),
                "tip": SETTING_TIPS.get(key, ""), "choices": SETTING_CHOICES.get(key), "limit": limits.setting_limit(key),
            })
        order = [k for ks in SETTING_SECTIONS.values() for k in ks]
        settings.sort(key=lambda x: order.index(x["key"]) if x["key"] in order else len(order))
        by_key = {x["key"]: x for x in settings}
        if all(k in by_key for k in OVERLAP_KEYS):
            by_key["overlap_strength"]["preset"] = (
                "mixed" if any(by_key[k]["mixed"] for k in OVERLAP_KEYS)
                else logic.overlap_preset(*(float(by_key[k]["value"]) for k in OVERLAP_KEYS)))
        if kind == SEL_DEFAULTS:
            title, subtitle = ALL_LOCKS, f"{len(data.locks)} locks, a group or a lock can set its own value"
            details = [("Locks", f"{len(data.locks)}"), ("Below", "a group or a lock can set its own value")]
            infos = list(self._infos.values())
        elif kind == SEL_GROUP:
            g = data.group(ids[0])
            title = (g.name if g else ids[0]) or "(no group)"
            members = [lk for lk in data.locks if lk.group == ids[0]]
            subtitle = f"Group, {len(members)} locks"
            details = [("Kind", "Group"), ("Locks", f"{len(members)}")]
            infos = [self._infos[lk.id] for lk in members if lk.id in self._infos]
        else:
            locks = [data.lock(i) for i in ids]
            title = locks[0].name if len(locks) == 1 else f"{len(locks)} locks"
            groups = sorted({lk.group for lk in locks})
            g = data.group(groups[0])
            in_group = (g.name if g else groups[0]) if len(groups) == 1 else f"{len(groups)} groups"
            subtitle = ("Lock, " if len(locks) == 1 else "Locks, ") + in_group
            details = [("Kind", "Lock" if len(locks) == 1 else f"{len(locks)} locks"),
                       ("Group" if len(groups) == 1 else "Groups", in_group)]
            if len(locks) == 1 and locks[0].is_measured:      # t165: how its card was read
                details.append(("Measured by", model.measured_by(locks[0].measured)))
            if len(locks) == 1 and (locks[0].match == "unsure" or (locks[0].match == "new" and data.orphans)):
                subtitle += f", {MATCH_LABELS.get(locks[0].match, locks[0].match)}"
                details.append(("Match", MATCH_LABELS.get(locks[0].match, locks[0].match)))
            infos = [self._infos[i] for i in ids if i in self._infos]
        state = self._state(data, kind, ids)
        if state.get("note"):
            subtitle += f", {state['note']}"
            details.append(("Viewport", state["note"]))
        measured, attribs = self._with_geometry(self._measured(kind, infos),
                                                None if kind == SEL_DEFAULTS else self.lock_ids_of(data, self.selection))
        outside = self._outside_oval_row(data, ids[0]) if kind == SEL_LOCKS and len(ids) == 1 else []
        ramp = self.strand_ramp_spec(data)
        props = self.spine_props(data, {"kind": kind, "title": title, "subtitle": subtitle, "details": details,
                                        "own": own, "state": state, "settings": settings, "advanced": advanced,
                                        "strand_ramp": ramp, "legend": self._legend(kind, [*settings, ramp]),
                                        "measured": measured + outside, "attribs": attribs})
        # v0.3: the Section row, Effects on this lock; t166 (schema 13): the Viewport color row
        props = self.shade_props(data, self.effects_lock_props(data, props))
        props = self.bones_props(data, props)           # v0.4 W3: Bones 6, frozen at v003
        props = self.motion_props(data, props)          # v0.4 W6: the lock's Motion (Rig mesh / Houdini sim)
        return self.side_props(data, props)             # v0.4 P8: the lock's Side (Auto / Left / Right / Centre)

    def _outside_oval_row(self, data: model.GroomData, lock_id: int) -> list[tuple[str, str]]:
        """t152 (the user's pick C): the share of the lock's skin outside its root oval, about its roots outside it
        (`adapter.outside_oval`), kept per lock while the groom and its split stay as read (t157: `adapter.outside_stamp`, the
        data text without it): it reads the frozen split, which only a write moves."""
        read = getattr(self.adapter, "outside_oval", None)
        if read is None or self.node is None:
            return []
        stamp = getattr(self.adapter, "outside_stamp", None)
        try:
            key = stamp(self.node) if stamp is not None else data.to_json()
        except Exception:
            return []
        kept, memo = self.__dict__.get("_outside_memo", (None, {}))
        if kept != key:
            memo = {}
            self._outside_memo = (key, memo)
        if lock_id not in memo:
            try:
                memo[lock_id] = read(self.node, [lock_id], data).get(lock_id)
            except Exception:
                memo[lock_id] = None
        share = memo[lock_id]
        return [] if share is None else [("Outside root area", f"{share * 100:.0f} % of its skin")]

    def _with_geometry(self, measured: list[tuple[str, str]], lock_ids) -> tuple[list[tuple[str, str]], str]:
        """The measured cells plus what the hair geometry holds (adapter.geo_stats): the real strand
        count replaces the estimate, then points, points a strand; and the attribute names, one line."""
        read = getattr(self.adapter, "geo_stats", None)
        if read is None or self.node is None:
            return measured, ""
        try:
            st = read(self.node, lock_ids)
        except Exception:
            return measured, ""
        if not st or not st.get("prims"):
            return measured, ""
        light = st.get("mode") not in ("", "hair")
        label = "Strands (preview)" if light else "Strands"
        cells = [(k, v) for k, v in measured if k != "Strands"]
        cells += [(label, f"{st['prims']:,}"), ("Points", f"{st['points']:,}"),
                  ("Points / strand", f"{st['points'] / st['prims']:.0f}")]
        attribs = st.get("attribs") or {}
        # what a reader of the publish gets: the deform capture and viewport hints stay out of the list
        shown = {cls: [n for n in names if not n.startswith(("pCapt", "gl_"))] for cls, names in attribs.items()}
        line = "; ".join(f"{cls}: {', '.join(names)}" for cls, names in shown.items() if names)
        return cells, line

    def _below(self, data: model.GroomData, key: str) -> dict | None:
        """On All locks or a group: the levels below that set their own *key* (so an edit here does not
        reach them), or none (every one follows). None for a lock: nothing is below it."""
        kind, ids = self.selection
        if kind == SEL_DEFAULTS:
            groups = [g.name or g.id for g in data.groups if key in g.overrides]
            locks = [lk.name or f"lock {lk.id}" for lk in data.locks if key in lk.overrides]
            total = len(data.groups) + len(data.locks)
        elif kind == SEL_GROUP:
            groups = []
            members = [lk for lk in data.locks if lk.group == ids[0]]
            locks = [lk.name or f"lock {lk.id}" for lk in members if key in lk.overrides]
            total = len(members)
        else:
            return None
        return {"groups": groups, "locks": locks, "total": total}

    @staticmethod
    def _legend(kind: str, settings: list[dict]) -> list[tuple[str, str]]:
        """v13 / v14: the marks above the Settings rows, as (mark, words): a solid bar set on this level, a hollow bar
        set on its group (a lock only), then where the rest come from."""
        here = {SEL_LOCKS: "this lock", SEL_GROUP: "this group", SEL_DEFAULTS: "All locks"}.get(kind)
        if here is None:
            return []
        out = [("own", f"set on {here}")]
        if any(s["mark"] == "some" for s in settings):   # several locks: set on some of them
            out = [("own", "set on all of them"), ("some", "on some of them")]
        if kind == SEL_LOCKS:
            out.append(("group", "set on its group"))
        rest = {s["source"] for s in settings if not s["mark"]}
        if kind == SEL_DEFAULTS:
            return out + [("", "the rest come from the tool default")]
        names = [n for k, n in (("defaults", ALL_LOCKS), ("builtin", "the tool default")) if k in rest]
        if names:
            out[-1] = (out[-1][0], out[-1][1] + "; the rest come from " + " or ".join(names))
        return out

    def _source_name(self, data: model.GroomData, source: str) -> str:
        """Where an inherited value comes from, as the tree names it: the group's name, All locks, or
        the tool's own default."""
        if source == "group":
            kind, ids = self.selection
            gids = {ids[0]} if kind == SEL_GROUP else {lk.group for lk in (data.lock(i) for i in ids) if lk}
            if len(gids) == 1:
                g = data.group(next(iter(gids)))
                return (g.name if g else next(iter(gids))) or "group"
            return "groups"
        return SOURCE_NAMES.get(source, source)

    def _state(self, data: model.GroomData, kind: str, ids) -> dict:
        """What the viewport does with the selection, for the properties' action row and its subtitle:
        isolated, shown, root flipped, excluded (None when the locks differ), and a
        note when the selection is not drawn (its edits would be invisible)."""
        if kind not in (SEL_GROUP, SEL_LOCKS):
            return {}
        lock_ids = self.lock_ids_of(data, self.selection)
        locks = [lk for lk in (data.lock(i) for i in lock_ids) if lk is not None]
        if not locks:
            return {}

        def same(values):
            values = set(values)
            return values.pop() if len(values) == 1 else None

        if kind == SEL_GROUP:
            g = data.group(ids[0])
            visible = g.visible if g else True
        else:
            visible = same(lk.visible for lk in locks)
        drawn = self._drawn(data, lock_ids)
        isolated = set(self.isolated or ())
        if not drawn:
            note = "outside isolate" if isolated else ("hidden by its group" if all(lk.visible for lk in locks)
                                                         else "hidden")
        elif any(lk.excluded for lk in locks) and kind == SEL_LOCKS and len(locks) == 1:
            note = "excluded from hair"
        else:
            note = ""
        return {"kind": kind, "ids": list(ids), "lock_ids": lock_ids, "visible": visible,
                "isolated": bool(isolated) and set(lock_ids) <= isolated,
                "root_flip": same(lk.root_flip for lk in locks) if kind == SEL_LOCKS else None,
                "excluded": same(lk.excluded for lk in locks) if kind == SEL_LOCKS else None,
                "note": note}

    def _overview(self, data: model.GroomData) -> list[tuple[str, str]]:
        """The whole groom, shown while nothing is selected."""
        infos = list(self._infos.values())
        to_check = sum(lk.match == "unsure" or (lk.match == "new" and bool(data.orphans)) for lk in data.locks)
        hidden = len(self._unseen(data)[0])
        rows = [("Locks", f"{len(data.locks)}"), ("Groups", f"{len(data.groups)}"),
                ("Strands", f"{sum(i.strands for i in infos):,}" if infos else "not cooked yet"),
                ("Regions", ("out of date: " + "; ".join(data.stale_why[-2:]) if data.stale_why else "out of date")
                 if data.regions_stale else "up to date"),
                ("To check", f"{to_check}" if to_check else "none"),
                ("Hidden", f"{hidden}" if hidden else "none")]
        if data.orphans:
            rows.append(("Missing locks", f"{len(data.orphans)}"))
        return rows

    def _measured(self, kind: str, infos: list[logic.LockInfo]) -> list[tuple[str, str]]:
        """Measured shape in cm (scene units x `unit_cm`), twist in degrees."""
        if not infos:
            return [("Measured", "not cooked yet")]
        u = self.unit_cm
        pend = bool(getattr(self, "split_pending", False))
        if len(infos) == 1 and kind == SEL_LOCKS:
            i = infos[0]
            return [("Lock width", _cm(i.width * u)), ("Lock depth", _cm(i.thick * u)),
                    ("Length", _cm(i.length * u)), ("Twist", f"{math.degrees(i.twist):.0f}°"),
                    ("Strands", f"{i.strands:,}" + (f" {PENDING_WORD}" if pend else "")),
                    ("Skin area", f"{_fmt(i.region_area_cm2)} cm²")] + _floating_row(i.floating_cm2, pend)
        n = len(infos)
        return [("Lock width, mean", _cm(sum(i.width for i in infos) / n * u)),
                ("Lock depth, mean", _cm(sum(i.thick for i in infos) / n * u)),
                ("Length, mean", _cm(sum(i.length for i in infos) / n * u)),
                ("Locks", f"{n}"),
                ("Strands", f"{sum(i.strands for i in infos):,}" + (f" {PENDING_WORD}" if pend else "")),
                ("Skin area", f"{_fmt(sum(i.region_area_cm2 for i in infos))} cm²")] + _floating_row(
                    sum(i.floating_cm2 for i in infos), pend)

    # ------------------------------------------------------------------
    # Writing: one read, one change, one write (one undo step)
    # ------------------------------------------------------------------
    def _edit(self, label: str, change: Callable[[model.GroomData], Any]) -> bool:
        if self.node is None:
            return False
        try:
            data = self.data()
            if change(data) is False:
                return False
            with self._busy(label):
                self.adapter.write_data(self.node, data, label)
        except Exception as e:
            self.view.set_message(f"{label} failed: {e}", error=True)
            return False
        self.refresh()
        return True

    @staticmethod
    def _ensure_group(data: model.GroomData, gid: str) -> model.Group:
        g = data.group(gid)
        if g is None:  # a group the locks name but the data does not list yet
            g = model.Group(id=gid, name=gid)
            data.groups.append(g)
        return g

    def _selection_name(self, data: model.GroomData) -> str:
        kind, ids = self.selection
        if kind == SEL_DEFAULTS:
            return ALL_LOCKS
        if kind == SEL_GROUP:
            g = data.group(ids[0])
            return (g.name if g else ids[0]) or "no group"
        if len(ids) == 1:
            lk = data.lock(ids[0])
            return lk.name if lk else str(ids[0])
        return f"{len(ids)} locks"

    def preview_value(self, key: str, value: float) -> bool:
        """A slider tick while dragging: the viewport follows at once, with no undo step and no panel
        refresh. The first tick keeps the data from before the drag; set_value (the release) puts it back
        and writes the final value as one undo step."""
        live = getattr(self.adapter, "write_data_live", None)
        if live is None or self.node is None or key not in model.BUILTIN_DEFAULTS:
            return False
        if self.deform_state() == (True, True):
            # Anim on: each tick would deform the whole groom (~1.3-1.8 s) and Houdini's interrupt popup
            # would take the mouse from the slider; the value applies on release instead
            if not self._drag_warned:
                self._drag_warned = True
                self.view.set_message("Deform is on: the value applies when you let go. Turn Deform off to see it live")
            return False
        if key in SPLIT_ONLY_KEYS:
            return True                         # t160: nothing shows until the split, which the release makes once
        try:
            data = self.data()
            if self._drag_origin is None:
                self._drag_origin = data.to_json()
                self._drag_origin_new = True
            _own, levels = self._own_level(data)
            if not levels:
                return False
            for lv in levels:
                lv[key] = float(value)
            if key in CARRY_KEYS and self._carry_tick(data, key):
                return True
            # While dragging, the locks being changed regrow at their real strand count with fewer points a
            # strand (a tick on one Helen lock ~0.14 s); a selection of more than DRAG_STRAND_BUDGET strands
            # (a group) at a fraction of them, which the panel says. The release restores the data from
            # before the drag, so the locks' own display comes back and they grow in full once.
            first = self._drag_origin_new
            self._drag_origin_new = False
            light = getattr(self.adapter, "set_drag_preview", None)
            if self._drag_preview and light is not None:
                ids = self.lock_ids_of(data, self.selection)
                factor = logic.drag_factor(self._drag_strands(data, ids, key, float(value)))
                if first or factor != self._drag_factor:
                    self._drag_factor = factor
                    try:
                        light(self.node, ids, factor)
                    except TypeError:   # an adapter from before the drag factor
                        light(self.node, ids)
                    self.view.set_message("" if factor >= 1.0 else
                                          f"Dragging {len(ids)} locks: showing 1 in {round(1 / factor)} strands "
                                          "until you let go")
            live(self.node, data)
        except Exception as e:
            self.view.set_message(f"{SETTING_LABELS.get(key, key)} failed: {e}", error=True)
            return False
        return True

    def _carry_tick(self, data: model.GroomData, key: str) -> bool:
        """t160 (077's speed round item 1): a Width / Depth drag draws the selected locks light (a few dozen strands
        and the outline scaled across, `adapter.drag_carry`): nothing written, nothing cooked until the release.
        False when the adapter cannot (no viewer): the live write runs as before."""
        carry = getattr(self.adapter, "drag_carry", None)
        if carry is None or self._drag_origin is None:
            return False
        origin = model.GroomData.from_json(self._drag_origin)
        scale = {}
        for i in self.lock_ids_of(data, self.selection):
            a, b = origin.resolve(i), data.resolve(i)
            w0, d0 = float(a.get("width_mult", 1.0)), float(a.get("depth_mult", 1.0))
            scale[i] = (float(b.get("width_mult", 1.0)) / w0 if w0 > 0 else 1.0,
                        float(b.get("depth_mult", 1.0)) / d0 if d0 > 0 else 1.0)
        if not scale:
            return False
        try:
            ok = bool(carry(self.node, scale))
        except Exception:
            ok = False
        self._carrying = self._carrying or ok
        return ok

    def _drag_strands(self, data: model.GroomData, ids: list[int], key: str, value: float) -> float:
        """Strands the dragged locks have at this tick's value (a density drag changes their count)."""
        total = 0.0
        origin = None       # t199 OL13: the drag's origin parsed once a tick, not once a lock (20 locks 19.6 -> 1.4 ms)
        for i in ids:
            info = self._infos.get(i)
            if info is None:
                continue
            n = float(info.strands)
            if key == "density":
                if origin is None:
                    origin = model.GroomData.from_json(self._drag_origin) if self._drag_origin else data
                base = origin.resolve(i).get("density", 0.0)
                n = n * value / base if base > 0 else n
            total += n
        return total

    def _end_carry(self) -> None:
        """The Width / Depth drag's own drawing goes (`adapter.drag_carry`)."""
        if not self._carrying:
            return
        self._carrying = False
        carry = getattr(self.adapter, "drag_carry", None)
        if carry is not None and self.node is not None:
            try:
                carry(self.node, None)
            except Exception:
                pass

    def _end_drag(self, carry: bool = True) -> None:
        """Put back the data from before a drag (no undo step), so the release's write is the only step. `carry` False:
        the drag's drawing stays until the caller ends it after its write (the old hair showed in between)."""
        origin, self._drag_origin = self._drag_origin, None
        self._drag_warned = False
        self._drag_factor = None
        if carry:
            self._end_carry()
        light = getattr(self.adapter, "set_drag_preview", None)
        if origin is not None and light is not None and self.node is not None:
            light(self.node, None)          # the release grows them in full
        live = getattr(self.adapter, "write_data_live", None)
        if origin is not None and live is not None and self.node is not None:
            live(self.node, model.GroomData.from_json(origin))

    def set_value(self, key: str, value: float) -> bool:
        """Write *value* for *key* at the selection's own level (defaults, the group or every selected lock)."""
        if key not in model.BUILTIN_DEFAULTS:
            raise KeyError(key)
        self._end_drag(carry=False)
        try:
            return self._set_value(key, value)
        finally:
            self._end_carry()

    def _set_value(self, key: str, value: float) -> bool:
        holder: dict = {}
        asked, value = float(value), limits.clamp_setting(key, float(value))
        clamp_note = ""
        if value != asked:
            s = limits.setting_scale(key)
            clamp_note = limits.said(limits.setting_limit(key), SETTING_LABELS[key], asked * s, value * s)

        def change(data: model.GroomData):
            _own, levels = self._own_level(data)
            if not levels:
                return False
            for lv in levels:
                lv[key] = float(value)
            holder["name"] = self._selection_name(data)

        data_name = self._label_target()
        ok = self._edit(f"{UNDO_PREFIX}{SETTING_LABELS[key]} on {data_name}", change)
        if ok:
            below = self._below(self._data or self.data(), key)   # t199 OL15: _edit's refresh just read it (no copy)
            keep = (below["groups"] + below["locks"]) if below else []
            note = (f"; {_names(keep)} keep their own (Reset there to follow)" if keep else "")
            held = limits.held_message(sum(bool(getattr(i, "held", False)) for i in self._infos.values()))
            said = f"{SETTING_LABELS[key]} = {setting_text(key, value)} on {holder['name']}{note}{held}"
            if clamp_note or held:
                self._warn(f"{clamp_note}; {said}" if clamp_note else said)
            else:
                self.view.set_message(said)
        elif clamp_note:
            self._warn(clamp_note)
        return ok

    def set_overlap_preset(self, name: str) -> bool:
        """The overlap row's preset (`config.OVERLAP_PRESETS`) at the selection's own level, one undo step: Add sets
        Stack 1 only; Blend / Split / Win set Strength, Edge and Stack."""
        if name not in config.OVERLAP_PRESETS:
            raise KeyError(name)
        self._end_drag()
        vals = dict(zip(OVERLAP_KEYS, config.OVERLAP_PRESETS[name]))
        if name == "add":
            vals = {"overlap_stack": 1.0}
        holder: dict = {}

        def change(data: model.GroomData):
            _own, levels = self._own_level(data)
            if not levels:
                return False
            for lv in levels:
                lv.update(vals)
            holder["name"] = self._selection_name(data)

        label = OVERLAP_PRESET_LABELS[name]
        ok = self._edit(f"{UNDO_PREFIX}Overlap {label} on {self._label_target()}", change)
        if ok:
            self.view.set_message(f"Overlap = {label} on {holder['name']}")
        return ok

    def reset_value(self, key: str) -> bool:
        """Remove the selection's own override of *key*: the value comes from the level below again."""
        def change(data: model.GroomData):
            _own, levels = self._own_level(data)
            hit = [lv for lv in levels if key in lv]
            if not hit:
                return False
            for lv in hit:
                del lv[key]

        ok = self._edit(f"{UNDO_PREFIX}reset {SETTING_LABELS[key]} on {self._label_target()}", change)
        if ok:
            self.view.set_message(f"{SETTING_LABELS[key]} reset on {self._label_target()}")
        return ok

    def reset_settings(self) -> bool:
        """W1 (note 25): a row menu's Reset settings: every override of every picked row goes (the values come from
        the level below again), one undo step."""
        names = (*SETTING_LABELS, model.STRAND_RAMP_SETTING)

        def change(data: model.GroomData):
            _own, levels = self._own_level(data)
            hit = [lv for lv in levels if any(k in lv for k in names)]
            if not hit:
                return False
            for lv in hit:
                for k in [k for k in lv if k in names]:
                    del lv[k]

        target = self._label_target()
        ok = self._edit(f"{UNDO_PREFIX}reset settings on {target}", change)
        self.view.set_message(f"Settings reset on {target}" if ok else f"{target} has no settings of its own")
        return bool(ok)

    def _label_target(self) -> str:
        try:
            return self._selection_name(self.data())
        except Exception:
            return "selection"

    def _rows_of(self, data: model.GroomData, kind: str, ids) -> list:
        if kind == SEL_GROUP:
            return [self._ensure_group(data, gid) for gid in ids]
        return [lk for lk in (data.lock(i) for i in ids) if lk is not None]

    def set_visible(self, kind: str, ids, visible: bool) -> bool:
        """Eye toggle of group or lock rows (the HDA leaves hidden ones out of the output)."""
        def change(data: model.GroomData):
            rows = self._rows_of(data, kind, ids)
            if not rows:
                return False
            for row in rows:
                row.visible = visible

        what = "Show" if visible else "Hide"
        return self._edit(f"{UNDO_PREFIX}{what} {self._count(kind, ids)}", change)

    def solo_visible(self, kind: str, ids) -> bool:
        """Alt+click on an eye: only these locks (or groups) shown, every other one hidden, as plain eye
        states (saved, one undo step). Again on the same rows while they still are all that is shown: the
        eyes go back to what they were before the first Alt+click (locks hidden then stay hidden); with no
        such record (another session, the scene reopened) everything is shown."""
        ids = list(ids)
        key = (kind, tuple(sorted(ids, key=str)))
        holder: dict = {}

        def change(data: model.GroomData):
            for lk in data.locks:
                self._ensure_group(data, lk.group)
            if kind == SEL_GROUP:
                keep_groups = set(ids)
                keep_locks = {lk.id for lk in data.locks if lk.group in keep_groups}
            else:
                keep_locks = {int(i) for i in ids}
                keep_groups = {lk.group for lk in data.locks if lk.id in keep_locks}
            shown = {lk.id for lk in data.locks if lk.visible and data.group(lk.group).visible}
            eyes = ({g.id: g.visible for g in data.groups}, {lk.id: lk.visible for lk in data.locks})
            before = self._solo_before
            if before is not None and before["key"] == key and before["after"] == eyes:
                for g in data.groups:                  # the second Alt+click: the eyes as they were
                    g.visible = before["groups"].get(g.id, True)
                for lk in data.locks:
                    lk.visible = before["locks"].get(lk.id, True)
                holder["back"] = True
                self._solo_before = None
                return None
            if shown == keep_locks and before is None:  # only these shown already, no record: show all
                for g in data.groups:
                    g.visible = True
                for lk in data.locks:
                    lk.visible = True
                holder["all"] = True
                return None
            for g in data.groups:
                g.visible = g.id in keep_groups
            for lk in data.locks:
                lk.visible = lk.id in keep_locks if kind == SEL_LOCKS else (lk.group in keep_groups and lk.visible)
            self._solo_before = {"key": key, "groups": eyes[0], "locks": eyes[1],
                                 "after": ({g.id: g.visible for g in data.groups},
                                           {lk.id: lk.visible for lk in data.locks})}
            return None

        what = self._count(kind, ids)
        ok = self._edit(f"{UNDO_PREFIX}show only {what}", change)
        if ok:
            self.view.set_message("Eyes back as they were" if holder.get("back") else
                                  "Every lock shown again" if holder.get("all") else
                                  f"Showing only {what} (Alt+click its eye again to put the others back)")
        return ok

    def set_row_display(self, kind: str, ids, mode: str | None) -> bool:
        """Per-row display override; None follows the node's display mode."""
        if mode is not None and mode not in config.DISPLAY_MODES:
            raise ValueError(mode)

        def change(data: model.GroomData):
            rows = self._rows_of(data, kind, ids)
            if not rows:
                return False
            for row in rows:
                row.display = mode

        label = DISPLAY_LABELS[mode] if mode else "node display"
        return self._edit(f"{UNDO_PREFIX}{self._count(kind, ids)} shows {label}", change)

    def set_group_color(self, gid: str, color: tuple[float, float, float]) -> bool:
        def change(data: model.GroomData):
            self._ensure_group(data, gid).color = tuple(float(c) for c in color)[:3]

        return self._edit(f"{UNDO_PREFIX}colour of {gid}", change)

    def confirm_matches(self, ids) -> bool:
        """Accept unsure / new re-import matches: the badges go."""
        def change(data: model.GroomData):
            locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None and lk.match != "ok"]
            if not locks:
                return False
            for lk in locks:
                lk.match = "ok"

        ok = self._edit(f"{UNDO_PREFIX}confirm {self._count(SEL_LOCKS, ids)}", change)
        if ok:
            self.view.set_message(f"Confirmed {self._count(SEL_LOCKS, ids)}")
        return ok

    def confirm_all(self) -> bool:
        """The tree's "Confirm all": every new and to-check lock accepted as it is."""
        ids = [lk.id for lk in self.data().locks if lk.match != "ok"]
        return self.confirm_matches(ids) if ids else False

    def review_counts(self, data: model.GroomData) -> tuple[int, int]:
        """(new locks, locks to check): what the tree's Confirm all line offers."""
        new = sum(lk.match == "new" for lk in data.locks) if data.orphans else 0
        return new, sum(lk.match == "unsure" for lk in data.locks)

    @staticmethod
    def give_targets(data: model.GroomData, orphan: model.Orphan) -> list[tuple[int, str, str, str]]:
        """Where a missing lock's settings may go (t145, the Goat's item 20b: the list held all 79 locks, new ones
        first by name, and hair_top_03 defaulted to hair_neck_22 of another group): (lock id, name, match, "offer"
        | "other"). Offered: locks Detect marked new or to check (not drawn, not left out of the hair), those of
        the missing lock's group first, each part nearest its root first (by name for an orphan kept before its root
        was); every other lock after them as "other" ("Other locks..." in the panel)."""
        def dist(lk: model.Lock) -> float:
            if orphan.root is None or lk.drawn:
                return math.inf
            return sum((a - b) ** 2 for a, b in zip(lk.root, orphan.root))

        def order(lk: model.Lock):
            return (lk.group != orphan.group, dist(lk), lk.name)
        offer = [lk for lk in data.locks if lk.match in ("new", "unsure") and not lk.drawn and not lk.excluded]
        rest = [lk for lk in data.locks if lk not in offer]
        return ([(lk.id, lk.name, lk.match, "offer") for lk in sorted(offer, key=order)]
                + [(lk.id, lk.name, lk.match, "other") for lk in sorted(rest, key=order)])

    def give_targets_of(self, orphan_id: int) -> list[tuple[int, str, str, str]]:
        """`give_targets` for a missing lock by id ([] when it is gone)."""
        data = self.data()
        orphan = next((o for o in data.orphans if o.id == orphan_id), None)
        return self.give_targets(data, orphan) if orphan is not None else []

    keep_name: bool = False   # t147: Give settings › Keep the name (the panel sets it from its prefs)

    def set_keep_name(self, on: bool) -> None:
        self.keep_name = bool(on)

    def reassign_orphan(self, orphan_id: int, lock_id: int, keep_name: bool | None = None) -> bool:
        """An orphan's settings and the density layers it owned go to *lock_id* (usually a lock detect
        marked new), and the orphan leaves the list. The lock keeps its id and its name (the hair-mesh piece's name, which the next
        Detect matches by), so the geometry stays matched; its match is ok. *keep_name* (None: the panel's Keep the
        name tick) gives the lock the missing lock's name; a lock of the mesh still matches its piece by `mesh_name`."""
        keep = self.keep_name if keep_name is None else bool(keep_name)
        holder: dict = {}

        def change(data: model.GroomData):
            orphan = next((o for o in data.orphans if o.id == orphan_id), None)
            lk = data.lock(lock_id)
            if orphan is None or lk is None:
                return False
            # t145: the lock's own settings the missing lock also sets are replaced (named on the line), the rest
            # stay (`GroomData.reassign_orphan` merges)
            def said(key, value):
                return f"{SETTING_LABELS[key]} {setting_text(key, value)}" if key in SETTING_LABELS else key
            own = model.numeric(lk.overrides)
            theirs = model.numeric(orphan.overrides)
            replaced = [f"{said(k, own[k])} -> {setting_text(k, theirs[k]) if k in SETTING_LABELS else theirs[k]}"
                        for k in sorted(own) if k in theirs and theirs[k] != own[k]]
            if model.SECTION_SETTING in lk.overrides and model.SECTION_SETTING in orphan.overrides \
                    and lk.overrides[model.SECTION_SETTING] != orphan.overrides[model.SECTION_SETTING]:
                replaced.append("Section")
            kept = [said(k, own[k]) for k in sorted(own) if k not in theirs]
            mine, its = (o.overrides.get(model.STRAND_RAMP_SETTING) for o in (lk, orphan))
            if mine is not None and its is None:
                kept.append(strand_width.RAMP_LABEL)
            elif mine is not None and not strand_width.same(mine, its):
                replaced.append(strand_width.RAMP_LABEL)
            old_name = lk.name or f"lock {lk.id}"
            # its settings and the density layers it owned (v0.2a: a layer owned by a lock follows it)
            layers = data.reassign_orphan(orphan_id, lock_id, keep_name=keep) or []
            if keep and lk.name == orphan.name and orphan.name and orphan.name != old_name:
                holder["text"] = f"{old_name} is now {lk.name}, with its settings"
            else:
                holder["text"] = f"{orphan.name or orphan.id} reassigned to lock {lk.id}"
                if keep and orphan.name and lk.name != orphan.name:
                    holder["text"] += f" (kept {old_name}: another lock is named {orphan.name})"
            if layers:
                holder["text"] += f" with its {len(layers)} density layer{'s' if len(layers) != 1 else ''}"
            if replaced:
                holder["text"] += f"; replaced {old_name}'s own " + ", ".join(replaced)
            if kept:
                holder["text"] += f"; kept {old_name}'s own " + ", ".join(kept)

        ok = self._edit(f"{UNDO_PREFIX}reassign orphan {orphan_id}", change)
        if ok:
            self.selection = (SEL_LOCKS, (lock_id,))
            self.refresh()
            self.view.set_message(holder["text"])
        return ok

    def delete_orphan(self, orphan_id: int) -> bool:
        return self.delete_orphans([orphan_id])

    def delete_orphans(self, orphan_ids) -> bool:
        """t145 (the Goat's item 19): every delete path acts on the selection, one undo step for all of them."""
        ids = [int(i) for i in orphan_ids]
        holder: dict = {}

        def change(data: model.GroomData):
            gone = [o for o in data.orphans if o.id in ids]
            if not gone:
                return False
            data.orphans = [o for o in data.orphans if o.id not in ids]
            holder["names"] = [o.name or f"lock {o.id}" for o in gone]

        label = f"delete orphan {ids[0]}" if len(ids) == 1 else f"delete {len(ids)} missing locks"
        ok = self._edit(f"{UNDO_PREFIX}{label}", change)
        if ok:
            names = holder["names"]
            self.view.set_message(f"Missing lock {names[0]} deleted (Ctrl+Z brings it back)" if len(names) == 1 else
                                  f"Deleted {len(names)} missing locks: {_names(names, 4)} (Ctrl+Z brings them back)")
        return ok

    def delete_all_orphans(self) -> bool:
        """The Missing locks header's Delete all missing: every missing lock, one undo step."""
        data = self.data()
        return bool(data.orphans) and self.delete_orphans([o.id for o in data.orphans])

    @staticmethod
    def _count(kind: str, ids) -> str:
        ids = list(ids)
        if kind == SEL_GROUP:
            return f"group {ids[0]}" if len(ids) == 1 else f"{len(ids)} groups"
        return f"lock {ids[0]}" if len(ids) == 1 else f"{len(ids)} locks"

    # ------------------------------------------------------------------
    # Node actions: Detect, Split regions, display, Publish
    # ------------------------------------------------------------------
    def _run(self, what: str, call: Callable[[], Any]) -> Any:
        if self.node is None:
            return None
        try:
            with self._busy(what):
                return call()
        except Exception as e:
            self.view.set_message(f"{what} failed: {e}", error=True)
            return None

    @contextlib.contextmanager
    def _busy(self, what: str):
        """A change and the cook it causes, with the panel's loading line: the view shows it only when
        the work outlasts a moment (Houdini handles Qt events mid-cook). The node is cooked here, not
        when the viewport next draws, so the line covers the wait the user feels."""
        busy = getattr(self.view, "set_busy", None)
        if busy is not None:
            busy(what.removeprefix(UNDO_PREFIX))
        try:
            yield
            cook = getattr(self.adapter, "cook_display", None)
            if cook is not None and self.node is not None:
                cook(self.node)
        finally:
            if busy is not None:
                busy(None)

    def hair_wired(self) -> bool:
        """A rest hair mesh is wired in (t151: optional; an adapter without the question has one)."""
        read = getattr(self.adapter, "hair_wired", None)
        if read is None or self.node is None:
            return True
        try:
            return bool(read(self.node))
        except Exception:
            return True

    def detect(self) -> logic.DetectReport | None:
        if self.node is not None and not self.hair_wired():   # t151: nothing to detect from; nothing written
            self.view.set_message(config.NO_HAIR_MESH_TEXT, error=True)
            return None
        first = not self.data().locks
        report = self._run("Detect locks", lambda: self.adapter.detect(self.node))
        if report is None:
            return None
        self.refresh()
        c = report.counts
        if first and not c.get("unsure") and not c.get("orphaned"):   # nothing to match against yet
            n = c.get("new", 0) + c.get("ok", 0)
            text = f"Detect locks: found {n} lock{'s' if n != 1 else ''}"
        else:
            text = report_text(c)
        if getattr(report, "floating", None):
            text += "; " + logic.floating_text(report.floating)
        if self.data().regions_stale:
            text += "; regions out of date: Update regions"
        # t199 OL20: _run cleared the loading line; the checks after it take 0.2-0.4 s, under the line too
        busy = getattr(self.view, "set_busy", None)
        if busy is not None:
            busy("Detect locks")
        try:
            warnings = self._preflight().get("warnings", [])
        finally:
            if busy is not None:
                busy(None)
        if warnings:
            text += ". Check: " + "; ".join(warnings)
        self.view.set_message(text, error=bool(warnings))
        return report

    def _preflight(self) -> dict:
        read = getattr(self.adapter, "preflight", None)
        if read is None or self.node is None:
            return {}
        try:
            return read(self.node) or {}
        except Exception:
            return {}

    def split_regions(self) -> bool:
        if self._run("Split regions", lambda: self.adapter.split_regions(self.node) or True) is None:
            return False
        self.refresh()
        self.view.set_message("Regions updated: each lock grows from its own skin area again (kept until the next update)")
        return True

    def set_display(self, mode: str | None = None, color_by: str | None = None) -> bool:
        if color_by == "influence":   # v0.3: Color by "Influence: <effect>" is the effects' view state
            return self.color_by_influence()
        if color_by is not None and self.influence_id is not None:
            self.set_influence(None, quiet=True)
            if color_by == self.color_by and mode in (None, self.display_mode):
                # back from influence to the Color by the node has: view state only, no "Display" step (t110 GUI p08)
                self.view.set_display_state(self.display_mode, self.color_by)
                return True
        mode = mode or self.display_mode
        color_by = color_by or self.color_by
        if color_by == "root_area" and not root_area_view():
            self.view.set_message("Color by Root area needs a newer MONO Grooming node: update the suite", error=True)
            self.view.set_display_state(self.display_mode, self.color_by)
            return False
        if mode not in config.DISPLAY_MODES or color_by not in config.COLOR_BY:
            raise ValueError((mode, color_by))
        done = self._run("Display", lambda: self.adapter.set_display(
            self.node, mode, color_by, config.PREVIEW_FRACTION) or True)
        if done is None:
            return False
        recolor = color_by != self.color_by
        self.display_mode, self.color_by = mode, color_by
        self.view.set_display_state(mode, color_by)
        if recolor and color_by == "root_area":
            self.view.set_message("Color by Root area: each lock's skin in its colour, its root area outlined, "
                                  "bare skin grey, skin several locks grow on white; view only")
        if recolor:
            self.view.show_tree(self.tree_rows(self.data()))
            self.view.set_selection(self.selection)
        return True

    def deform_state(self) -> tuple[bool, bool]:
        """(an animated hair mesh is wired in, Shot deform on); (False, False) with an older adapter."""
        read = getattr(self.adapter, "deform_state", None)
        if read is None or self.node is None:
            return False, False
        try:
            return tuple(read(self.node))  # type: ignore[return-value]
        except Exception:
            return False, False

    def show_deform(self) -> None:
        """Rest | Anim as the node has it."""
        if hasattr(self.view, "set_deform_state"):
            self._deform_shown = (self.node, self.deform_state())
            self.view.set_deform_state(*self._deform_shown[1])

    def poll_deform(self) -> None:
        """The Shot page, an undo or the node's own parm turned Shot deform, or an input was wired: the switch follows."""
        now = self.deform_state()
        if self.__dict__.get("_deform_shown") == (self.node, now):
            return
        self.show_deform()
        self._say_in_viewport("anim", self.anim_words() if now == (True, True) else "")

    def set_shot_deform(self, on: bool) -> bool:
        """Follow the animation or stay at rest. Off while grooming: an edit then costs no deform."""
        call = getattr(self.adapter, "set_shot_deform", None)
        if call is None or self.node is None:
            return False
        if self._run("Shot deform", lambda: call(self.node, bool(on)) or True) is None:
            return False
        self.show_deform()
        problem = self._deform_problem() if on else ""
        if problem:   # the anim cannot drive this groom: say so, the hair stays at rest
            why = "" if "not finite" in problem else \
                " (the animated hair mesh needs the rest hair mesh's points, in the same order)"
            self.view.set_message(problem + ": the hair stays at rest" + why, error=True)
            return True
        text = self.anim_words() if on else "Rest: the hair stays at rest, edits are fast"
        shot = self._shot_line() if on else ""
        self.view.set_message(text + ("  " + shot if shot else ""))   # v0.4 W5: locks at rest on a rig mesh shot
        self._say_in_viewport("anim", text if on else "")   # W1 (note 52): the viewport says it too, while Anim is on
        return True

    def _say_in_viewport(self, part: str, text: str) -> None:
        """The Scene Viewer's prompt line, shared by what the panel has to say there: `part` "anim" (W1 note 52, while
        Anim is on) and "narrowed" (pick 4: the strands narrowed to the selection). Each part keeps its text until it
        is set to ""; the line shows those not empty, and is cleared only when it was the panel's."""
        prompt = getattr(self.adapter, "viewport_prompt", None)
        parts = self.__dict__.setdefault("_prompt_parts", {})
        if prompt is None or parts.get(part, "") == text:
            return
        parts[part] = text
        line = "  |  ".join(t for _k, t in sorted(parts.items()) if t)
        try:
            prompt(line)
        except Exception:
            pass

    OVERLAY_WORDS = {"off": "Source mesh off", "wired": "Source mesh as wired",
                     "carried": "Source mesh carried by the edits"}

    def set_overlay(self, name: str, value) -> bool:
        """W1 (note 56): Display > Scalp (on / off) and Source mesh (off / wired / carried), drawn over the groom.
        View only: no undo step, nothing in the node's output."""
        if name == "scalp":
            value = bool(value)
        elif name != "source" or value not in self.OVERLAY_WORDS:
            raise ValueError(f"{name}={value!r}")
        if self.node is None:
            return False
        self.overlays = {**getattr(self, "overlays", {"scalp": False, "source": "off"}), name: value}
        if name == "scalp":
            self.tool_scalp_choice(value)   # while a shell tool shows the scalp, the artist's pick comes back after
        if hasattr(self.view, "set_overlays"):
            self.view.set_overlays(dict(self.overlays))
        for ui, c in self._siblings():   # the drawables are one set a node: every panel on it says the same
            c.overlays = dict(self.overlays)
            if hasattr(ui, "set_overlays"):
                ui.set_overlays(dict(self.overlays))
        if not self._draw_overlays():
            return False
        self.view.set_message(("Scalp shown" if value else "Scalp hidden") if name == "scalp"
                              else self.OVERLAY_WORDS[value])
        return True

    def _siblings(self) -> list:
        """(ui, controller) of the other open panels on this node: Display's overlays are drawn once a node
        (adapter `_OVERLAYS` by path), so a docked and a floating panel on one node share them (075's item 4: a click
        in one left the other on As wired, and the next draw of either took the other's pick)."""
        if self.node is None:
            return []
        try:
            path = self.node_path()
            return [(ui, c) for ui, c in live_panels()
                    if c is not self and getattr(c, "node", None) is not None and c.node_path() == path]
        except Exception:
            return []

    def _sibling_overlays(self):
        for _ui, c in self._siblings():
            o = getattr(c, "overlays", None)
            if o:
                return dict(o)
        return None

    def poll_overlays(self) -> bool:
        """t164: Display's scalp / source mesh drawn again when a viewer state change disabled them (Esc out of Edit
        points, entering it, Houdini's own tools: `adapter.overlays_lost`), so the drawing always follows the
        setting. Not while Paint is on: it draws its own scalp, and its exit draws them again (`_restore_display`).
        True when they were drawn again.

        t172c: at most `OVERLAY_RETRIES` redraws in a row for one tool and setting. If the new drawables are disabled
        again by the next tick, the poll stops trying until they stay drawn once, or the tool, the setting or a viewer's
        state (`adapter.viewer_states`) changes.
        Without this limit, a viewer that keeps disabling them got the scalp / source mesh copied and drawn again every
        `SELECTION_POLL_MS`, with the mouse still."""
        o = getattr(self, "overlays", None)
        lost = getattr(self.adapter, "overlays_lost", None)
        draw = getattr(self.adapter, "set_overlays", None)
        if (not o or lost is None or draw is None or self.node is None
                or not (o.get("scalp") or o.get("source", "off") != "off")
                or getattr(self, "paint_layer_id", None) is not None):
            return False
        states = getattr(self.adapter, "viewer_states", None)
        try:
            viewers = states() if states is not None else ()
        except Exception:
            viewers = ()
        key = (getattr(self, "tool", None), o.get("scalp"), o.get("source"), viewers)
        tries = self.__dict__.get("_overlay_tries")
        if tries is None or tries[0] != key:
            tries = self.__dict__["_overlay_tries"] = [key, 0]
        try:
            if not lost(self.node):
                tries[1] = 0
                return False
            if tries[1] >= self.OVERLAY_RETRIES:
                return False
            tries[1] += 1
            draw(self.node, o["scalp"], o["source"])
        except Exception:
            return False
        self.overlay_redraws = getattr(self, "overlay_redraws", 0) + 1
        return True

    OVERLAY_RETRIES = 2

    def _draw_overlays(self) -> bool:
        call = getattr(self.adapter, "set_overlays", None)
        if call is None or self.node is None:
            return False
        o = getattr(self, "overlays", {"scalp": False, "source": "off"})
        return self._run("Display", lambda: call(self.node, o["scalp"], o["source"]) or True) is not None

    def show_help(self) -> bool:
        """Help > the node's help page (W1, note 59: the parm help and the Help section are made from the same words)."""
        call = getattr(self.adapter, "show_help", None)
        if call is None or self.node is None:
            self.view.set_message("Help: pick a MONO Grooming node first" if call is not None else
                                  "Help needs Houdini")
            return False
        return self._run("Help", lambda: call(self.node) or True) is not None

    def anim_words(self) -> str:
        """W1 (note 52): what Anim means, with the frame shown: each edit deforms the groom again."""
        read = getattr(self.adapter, "current_frame", None)
        try:
            frame = f" frame {float(read()):g}" if read is not None else ""
        except Exception:
            frame = ""
        return (f"Anim,{frame}: the hair follows the animated hair mesh and each edit deforms it again;"
                " every lock is drawn as strands, the others only dimmed") if frame else (
                "Anim: the hair follows the animated hair mesh and each edit deforms it again; every lock is"
                " drawn as strands, the others only dimmed")

    def _shot_line(self) -> str:
        """v0.4 W5, an animated rig mesh on input 3: the shot's one line ("" when every lock follows its tube and the
        scalp is good, or with an older adapter). Not an error: the locks that do not match stay at rest."""
        read = getattr(self.adapter, "shot_status", None)
        if read is None or self.node is None:
            return ""
        try:
            st = read(self.node) or {}
        except Exception:
            return ""
        return ("Rig mesh: " + str(st.get("line") or "")) if st.get("rig") and st.get("line") else ""

    def _deform_problem(self) -> str:
        """Why the deform does not run ("" when it does, or with an older adapter)."""
        read = getattr(self.adapter, "deform_problem", None)
        if read is None or self.node is None:
            return ""
        try:
            return str(read(self.node) or "")
        except Exception:
            return ""

    def refresh_publish_version(self) -> str:
        """Prefill the publish version from logic.publish_version, when the adapter can say what the
        scene is called and what is already published (`publish_context`); else empty = adapter default."""
        version, note = "", "Empty: the adapter picks the scene's version"
        ctx = getattr(self.adapter, "publish_context", None)
        last = ""
        if ctx is not None and self.node is not None:
            try:
                scene_name, existing = ctx(self.node)
                last = logic.newest_version(list(existing))
                version, note = logic.publish_version(scene_name, list(existing))
            except Exception as e:  # logic not written yet, or no project around the scene
                note = f"No default version: {e}" if str(e) else note
        self.view.set_publish_version(version, note)
        if hasattr(self.view, "set_last_published"):   # v14: "Last published v003"
            self.view.set_last_published(last)
        return version

    def _unseen(self, data: model.GroomData) -> tuple:
        """(hidden lock names, isolated or not): what Publish warns about. A lock is hidden by its own
        eye or by its group's."""
        hidden_groups = {g.id for g in data.groups if not g.visible}
        hidden = tuple(lk.name or f"lock {lk.id}" for lk in data.locks
                       if not lk.visible or lk.group in hidden_groups)
        return hidden, self.isolated is not None

    def _publish_risks(self, data: model.GroomData) -> tuple:
        """What Publish warns about before it goes on (a second click with the same risks publishes):
        hidden locks, isolate, locks whose match is to check, new locks while some are missing (settings
        that may belong to them), regions out of date."""
        hidden, isolated = self._unseen(data)
        to_check = tuple(lk.name for lk in data.locks if lk.match == "unsure")
        new = tuple(lk.name for lk in data.locks if lk.match == "new") if data.orphans else ()
        # v0.3 (plan section 8): solo is a view state; the publish writes the whole stack, so a soloed view is said
        names = {e.id: e.name for e in getattr(data, "effects", None) or []}
        soloed = tuple(names.get(i, str(i)) for i in tuple(getattr(self, "solo_ids", ()) or ()) if i in names)
        # groups and locks of the last publish that are renamed or gone: lookdev binds materials on their prims
        changes = getattr(self.adapter, "publish_changes", None)
        prims = ""
        if changes is not None and self.node is not None:
            try:
                prims = str(changes(self.node) or "")
            except Exception:       # no project around the scene: Publish itself says so
                prims = ""
        return hidden, isolated, to_check, new, bool(data.regions_stale), soloed, prims

    def publish_warning(self, data: model.GroomData) -> str:
        """What the panel says next to Publish before it goes on, or "" when nothing is at risk."""
        hidden, isolated, to_check, new, stale, soloed, prims = self._publish_risks(data)
        parts = []
        if to_check:
            parts.append(f"{len(to_check)} lock{'s' if len(to_check) != 1 else ''} to check ({_names(list(to_check))})")
        if new:
            parts.append(f"{len(new)} new while {len(data.orphans)} missing keep settings")
        if stale:
            parts.append("regions out of date")
        if hidden:
            parts.append(f"{len(hidden)} hidden lock{'s' if len(hidden) != 1 else ''} ({_names(list(hidden))})")
        if isolated:
            parts.append(f"isolated on {len(self.isolated or ())} lock{'s' if len(self.isolated or ()) != 1 else ''}")
        if soloed:
            parts.append(f"{len(soloed)} effect{'s' if len(soloed) != 1 else ''} soloed ({_names(list(soloed))}): "
                         "the whole stack is published")
        if prims:
            parts.append(prims)
        if not parts:
            return ""
        return "; ".join(parts) + ": Publish writes every lock as it is now. Click again to publish"

    def publish(self, version: str | None) -> logic.PublishResult | None:
        """Publish always writes every lock. When some are hidden or the view is isolated, the first click
        only says so next to the button (no dialog: it would block Houdini); a second click with the same
        locks hidden publishes."""
        if self.node is None:
            return None
        refusal = getattr(self.adapter, "publish_refusal", lambda _n: "")(self.node)
        if refusal:     # a shot's node: said before the review strip can change anything
            self.view.set_message(f"Not published: {refusal}", error=True)
            return None
        data = self.data()
        # t199 OL20: the loading line is armed at the click: the checks before the export take 0.3-0.6 s
        busy = getattr(self.view, "set_busy", None)
        if busy is not None:
            busy("Publish")
        go = False
        try:
            undetected = int(self._preflight().get("undetected", 0))
            if undetected:
                # they grow nothing and would be missing from the publish without a word (review t48 P1-1)
                self.view.set_message(f"Not published: {undetected} piece{'s' if undetected != 1 else ''} of the hair"
                                      " mesh {} not detected. Detect locks first".format("are" if undetected != 1 else "is"),
                                      error=True)
                return None
            unseen = self._publish_risks(data)
            warning = self.publish_warning(data)
            if warning and self._publish_armed != unseen:
                self._publish_armed = unseen
                self.view.set_publish_warning(warning)
                return None
            if not self.bones_gate(version):   # v0.4 W3: the chains change, the review strip first
                return None
            self._publish_armed = None
            self.view.set_publish_warning("")
            version = (version or "").strip() or None
            go = True
        finally:
            if busy is not None and not go:
                busy(None)      # stopped before the export: no loading line
        result = self._run("Publish", lambda: self.adapter.publish(self.node, version))
        if result is None:
            return None
        if result.ok:
            note = f" ({result.note})" if getattr(result, "note", "") else ""
            self.view.set_message(f"Published {result.version}: {result.path}{note}", error=False)
            self.refresh_publish_version()
        else:
            self.view.set_message(f"Not published: {result.message}", error=True)
            # a version taken meanwhile (another publish) or a folder made: propose the next free one
            self.refresh_publish_version()
        return result

    # ------------------------------------------------------------------
    # Isolate: a view state of the adapter (not saved, not undoable); hidden states stay as they are
    # ------------------------------------------------------------------
    def isolate_text(self, data: model.GroomData | None = None) -> str:
        """'' when not isolated, else what is shown alone."""
        if self.isolated is None:
            return ""
        data = data or self._data or self.data()
        names = [lk.name or f"lock {lk.id}" for lk in data.locks if lk.id in set(self.isolated)]
        groups = {lk.group for lk in data.locks if lk.id in set(self.isolated)}
        if len(groups) == 1 and all(lk.id in self.isolated for lk in data.locks if lk.group in groups):
            gid = next(iter(groups))
            g = data.group(gid)
            return f"Isolated: {(g.name if g else gid) or gid}, {len(names)} lock{'s' if len(names) != 1 else ''}"
        return f"Isolated: {_names(names)}"

    def toggle_isolate(self) -> bool:
        """Isolate the selected locks or group; while isolated, other locks selected are isolated in their
        place (no need to show everything first), the same locks again show everything."""
        data = self.data()
        ids = self.lock_ids_of(data, self.selection)
        if self.isolated is not None and (not ids or sorted(ids) == sorted(self.isolated)):
            return self.isolate_off()
        if not ids:
            self.view.set_message("Isolate: select a lock or a group first")
            return False
        return self._set_isolate(ids)

    def isolate_off(self) -> bool:
        if self.isolated is None:
            return False
        return self._set_isolate(None)

    def escape(self) -> bool:
        """Esc / the banner's button: Edit points / Draw lock off first, then Paint, then out of isolate; else
        nothing selected. The review strip and Rename bones' warning (v0.4 W3) go first."""
        if self.rename_bones_cancel() or self.bones_back():
            return True
        if self.tool_off():
            return True
        if self.paint_off():
            return True
        if self.isolate_off():
            return True
        if self.selection[0] == SEL_NONE:
            return False
        self.select(SEL_NONE)
        if hasattr(self.view, "set_selection"):
            self.view.set_selection(self.selection)
        return True

    # ------------------------------------------------------------------
    # The workspace: the viewport's radial menu while the panel is shown (v0.2a last task)
    # ------------------------------------------------------------------
    def panel_shown(self) -> None:
        """The panel shown (opened, or its desktop chosen): the viewport follows it again and its radial menu
        (key C) becomes MONO Grooming; the user's is remembered (`adapter.radial_on`)."""
        if self.node is not None:
            self._sync_viewport()
        call = getattr(self.adapter, "radial_on", None)
        if call is None:
            return
        try:
            ok = call()
        except Exception:
            ok = False
        if not ok and not self._radial_said:
            self._radial_said = True
            self.view.set_message(workspace.RADIAL_BY_HAND)

    def panel_hidden(self) -> None:
        """The panel hidden (closed, or its desktop left): Paint off, every lock in its colour, and the user's
        radial menu back once no panel is shown."""
        self.paint_off()
        self.tool_reset()
        self.focus_off()
        call = getattr(self.adapter, "radial_off", None)
        if call is not None:
            try:
                call()
            except Exception:
                pass

    def focus_off(self) -> None:
        """The panel closes or changes node: every lock in its colour again."""
        focus = getattr(self.adapter, "set_focus", None)
        if focus is not None and self.node is not None:
            try:
                focus(self.node, None)
            except Exception:
                pass

    def undo(self, redo: bool = False) -> bool:
        """Ctrl+Z / Ctrl+Shift+Z (Ctrl+Y) in the panel: Houdini's undo or redo, then the panel follows."""
        call = getattr(self.adapter, "undo", None)
        if call is None or self.node is None:
            return False
        self._end_drag()
        label = self._run("Redo" if redo else "Undo", lambda: call(self.node, redo))
        if label is None:   # failed: _run said why
            return False
        if not label:
            self.view.set_message("Nothing to redo" if redo else "Nothing to undo")
            return False
        self.refresh()
        self.view.set_message(f"{'Redone' if redo else 'Undone'}: {label}")
        return True

    def _set_isolate(self, ids: list[int] | None) -> bool:
        call = getattr(self.adapter, "set_isolate", None)
        if call is None:
            self.view.set_message("Isolate needs a newer MONO Grooming adapter", error=True)
            return False
        if self._run("Isolate", lambda: call(self.node, ids) or True) is None:
            return False
        self.refresh()
        self._sync_viewport()   # the output's prim numbers changed: keep the same locks selected
        # the banner says what is isolated; the message line only says what changed back
        self.view.set_message("" if self.isolated else "Showing every lock again")
        return True

    # ------------------------------------------------------------------
    # How the viewport draws: it follows the work, nothing to switch or remember. Selected (drawn)
    # locks are their real strands and the others x-ray bands (packed, see-through: only packed geometry
    # can be see-through in the viewport); X turns the x-ray off to see the selection among the real
    # groom; nothing selected shows the whole groom as strands. t41 (GUI Helen): select 0.04-0.08 s,
    # a group of 20 0.16 s, back to the whole groom 0.37 s, an edit 0.50 s (x-ray) / 0.84 s (all strands).
    # ------------------------------------------------------------------
    def frame(self) -> bool:
        """F: the viewport frames the locks being edited (drawn ones), else the whole groom. Houdini's own F
        frames its selection, which focus clears (it painted the lock over), so the panel does it."""
        call = getattr(self.adapter, "frame_locks", None)
        if call is None or self.node is None:
            return False
        data = self._data or self.data()
        ids = self._drawn(data, self.lock_ids_of(data, self.selection)) or None
        return self._run("Frame", lambda: call(self.node, ids) or True) is not None

    def toggle_xray(self) -> bool:
        """X / the view bar's X-ray: the others as see-through bands (on) or as real strands (off)."""
        self.xray = not self.xray
        if hasattr(self.view, "set_xray_on"):
            self.view.set_xray_on(self.xray)
        if self.state_owns_view():   # Edit points writes the view: it applies X-ray to its Select step
            self._state_call("set_xray_on", self.xray)
        self._sync_viewport()
        if self.selection[0] in (SEL_LOCKS, SEL_GROUP):
            self.view.set_message("X-ray on: the locks you are not editing are see-through bands" if self.xray
                                  else "X-ray off: every lock as real strands, the selection still edits"
                                       " (edits are slower: X turns it back on)")
        return True

    # ------------------------------------------------------------------
    # Per lock: which end is the root, and whether it grows hair at all
    # ------------------------------------------------------------------
    def set_root_flip(self, ids, flip: bool) -> bool:
        """Root at the mesh piece's other end, for a loop or a piece Detect read the wrong way round."""
        return self._lock_flag("set_root_flip", ids, flip,
                               "Root flipped" if flip else "Root at the end nearer the scalp")

    # ------------------------------------------------------------------
    # Measured locks (v0.3.x, from v0.4 W1, plan 5.1): only the artist's click measures (the user's pick
    # 2026-12-08); the lock row menu's "Measure from the mesh" / "Measure again from the mesh"
    # ------------------------------------------------------------------
    def measure_offer(self) -> str:
        """The offer line ("N locks still follow the modelled mesh: Measure locks"), "" when none does."""
        call = getattr(self.adapter, "measure_offer", None)
        if call is None or self.node is None:
            return ""
        return self._run("Measure locks", lambda: call(self.node)) or ""

    def measure_method(self) -> str:
        """t165: how Measure reads a card, the artist's pick (File > Measure locks by, saved per user): "loop" (the
        default, edge loops; a card that is not a loop strip falls back to samples by itself) or "sample"."""
        pick = getattr(self.view, "measure_method", None)
        method = pick() if callable(pick) else config.MEASURE_DEFAULT
        return method if method in config.MEASURE_METHODS else config.MEASURE_DEFAULT

    def _measure_call(self, call, *args):
        """The adapter's measure call with the picked method (an adapter without the argument: as before t165)."""
        try:
            return call(*args, method=self.measure_method())
        except TypeError as e:
            if "method" not in str(e):
                raise
            return call(*args)

    def measure_locks(self, ids=None) -> bool:
        """Measure locks: the mesh locks not measured yet (or *ids*) grow from their measured card, one undo step."""
        call = getattr(self.adapter, "measure_locks", None)
        if call is None or self.node is None:
            return False
        got = self._run("Measure locks", lambda: self._measure_call(
            call, self.node, None if ids is None else [int(i) for i in ids]))
        if got is None:
            return False
        self.refresh()
        n, missing = len(got["measured"]), len(got["missing"])
        by = got.get("by") or ""
        self.view.set_message(f"Measured {n} lock{'s' if n != 1 else ''}" + (f": {by}" if by else "")
                              + (f"; {missing} not on the hair mesh" if missing else ""))
        return n > 0

    def measure_again(self, ids, drop_edits: bool = False) -> bool:
        """Measure again from the mesh. A lock with Section edits needs a second call with *drop_edits* (the
        warn line first, the publish-risk pattern)."""
        call = getattr(self.adapter, "measure_again", None)
        ids = [int(i) for i in (ids or [])]
        if call is None or self.node is None or not ids:
            return False
        key = tuple(sorted(ids))
        drop_edits = drop_edits or self._measure_armed == key     # the second click on the same locks goes on
        self._measure_armed = None
        got = self._run("Measure again", lambda: self._measure_call(call, self.node, ids, drop_edits))
        if got is None:
            return False
        if got["needs_confirm"]:
            self._measure_armed = key
            self.view.set_message(got["warn"], error=True)
            return False
        self.refresh()
        n = len(got["measured"])
        by = got.get("by") or ""
        self.view.set_message(f"Measured {n} lock{'s' if n != 1 else ''} again from the mesh" + (f": {by}" if by else ""))
        return n > 0

    def set_excluded(self, ids, excluded: bool) -> bool:
        """No hair for these locks (an accessory, a floating piece); mesh and guide still show them."""
        return self._lock_flag("set_excluded", ids, excluded,
                               "Excluded from hair" if excluded else "Grows hair again")

    def _lock_flag(self, name: str, ids, value: bool, what: str) -> bool:
        call = getattr(self.adapter, name, None)
        ids = [int(i) for i in (ids or [])]
        if call is None or not ids:
            if call is None:
                self.view.set_message(f"{what} needs a newer MONO Grooming adapter", error=True)
            return False
        changed = self._run(what, lambda: call(self.node, ids, value))
        if changed is None:
            return False
        self.refresh()
        n = len(ids)
        data = self._data
        if data is not None and not data.regions_stale:     # the regions near them were split again (note 30)
            self.view.set_message(f"{what}: {n} lock{'s' if n != 1 else ''}. Regions updated")
        else:
            why = data.stale_why[-1] if data is not None and data.stale_why else ""
            if "Update regions" not in why:      # an older rule's split says so itself
                why = "Regions are out of date: Update regions"
            self.view.set_message(f"{what}: {n} lock{'s' if n != 1 else ''}. {why}")
        return bool(changed)

    # ------------------------------------------------------------------
    # Drag and drop in the tree: order, and locks into another group
    # ------------------------------------------------------------------
    def plan_drop(self, dragged, target, where: str) -> dict | str:
        """What dropping the rows *dragged* ([(kind, id)]) at *target* ((kind, id), None = below the last
        row) *where* (above / below / on) does: {"locks": ids, "group": gid, "before": id | None} or
        {"group_id": gid, "before": gid | None}, or the reason it is refused. Reads the last data shown,
        so the view can ask on every mouse move."""
        data = self._data
        if data is None:
            return "Nothing to move"
        kinds = {k for k, _i in dragged}
        if not dragged or kinds - {SEL_LOCKS, SEL_GROUP}:
            return "Only locks and groups move"
        if kinds == {SEL_LOCKS, SEL_GROUP}:
            return "Drag locks or one group, not both"
        order = self._group_order(data)
        tkind, tid = target if target is not None else (None, None)
        if kinds == {SEL_GROUP}:
            if len(dragged) != 1:
                return "Drag one group at a time"
            gid = dragged[0][1]
            if gid == config.DELETED_GROUP:
                return f"{config.DELETED_GROUP_NAME} stays last"
            if tkind is None:
                before = None
            elif tkind == SEL_DEFAULTS:
                if where == DROP_ABOVE:
                    return f"{ALL_LOCKS} stays first"
                before = order[0] if order else None
            elif tkind == SEL_GROUP:
                if tid == gid:
                    return "A group cannot go onto itself"
                if tid == config.DELETED_GROUP:
                    return f"{config.DELETED_GROUP_NAME} stays last"
                if where == DROP_ON:
                    return "Groups do not nest"
                at = order.index(tid) + (1 if where == DROP_BELOW else 0)
                before = order[at] if at < len(order) else None
            elif tkind == SEL_LOCKS:
                return "Groups do not nest: drop it between groups"
            else:  # Orphans
                before = None
            rest = [g for g in order if g != gid]
            if (rest.index(before) if before in rest else len(rest)) == order.index(gid):
                return "Already there"
            return {"group_id": gid, "before": before}
        ids = [i for _k, i in dragged]
        if tkind is None:
            return "Drop locks into a group"
        if tkind == SEL_DEFAULTS:
            return f"{ALL_LOCKS} holds the groups: drop the locks into a group"
        if tkind in (SEL_ORPHAN, ORPHANS_ROW):
            return "Missing locks are no longer in the hair mesh: drop into a group"
        if tkind == SEL_GROUP and tid == config.DELETED_GROUP:
            return f"{config.DELETED_GROUP_NAME} takes locks only from Delete group: drop into a group"
        if tkind == SEL_LOCKS and data.lock(tid) is not None and data.lock(tid).group == config.DELETED_GROUP:
            return f"{config.DELETED_GROUP_NAME} takes locks only from Delete group: drop into a group"
        if tkind == SEL_GROUP:
            group, before = tid, None
            if where == DROP_BELOW:  # just under the group's own row: first in it
                first = next((lk.id for lk in data.locks if lk.group == tid and lk.id not in ids), None)
                before = first
            elif where == DROP_ABOVE:  # above a group's row: the end of the group before it
                at = order.index(tid)
                if at == 0:
                    return "Drop locks into a group"
                group = order[at - 1]
        else:
            lk = data.lock(tid)
            if lk is None:
                return "Nothing to move"
            if tid in ids:
                return "A lock cannot go onto itself"
            group = lk.group
            members = [m.id for m in data.locks if m.group == group and m.id not in ids]
            at = members.index(tid) + (0 if where == DROP_ABOVE else 1)
            before = members[at] if at < len(members) else None
        trial = model.GroomData.from_json(data.to_json())
        trial.move_locks(ids, group, before)
        if [(lk.id, lk.group) for lk in trial.locks] == [(lk.id, lk.group) for lk in data.locks]:
            return "Already there"
        return {"locks": ids, "group": group, "before": before}

    def drop(self, dragged, target, where: str) -> bool:
        """Apply a drop (one undo step). Locks moved to another group keep their own settings; values they
        took from the old group now come from the new one, and the message says which changed. Regions
        may depend on the group, so they are marked out of date, never split again silently."""
        plan = self.plan_drop(dragged, target, where)
        if isinstance(plan, str):
            if plan != "Already there":
                self.view.set_message(f"Not moved: {plan}")
            return False
        return self._apply_move(plan)

    def _apply_move(self, plan: dict) -> bool:
        """A drop's plan (or Move to group's), ONE undo step. Locks out of Deleted locks grow hair again (t147)."""
        holder: dict = {}

        def change(data: model.GroomData):
            if "group_id" in plan:
                self._ensure_group(data, plan["group_id"])
                data.move_group(plan["group_id"], plan["before"])
                holder["text"] = f"Moved group {plan['group_id']}"
                return None
            ids, gid = [i for i in plan["locks"] if data.lock(i) is not None], plan["group"]
            if not ids:
                return False
            before = {i: data.resolve(i) for i in ids}
            ramps = {i: data.resolve_strand_ramp(i) for i in ids}
            changed_group = any(data.lock(i).group != gid for i in ids)
            back = [i for i in ids if data.lock(i).group == config.DELETED_GROUP and gid != config.DELETED_GROUP]
            if not changed_group and plan.get("before") is None and plan.get("menu"):
                g = data.group(gid)
                holder["text"] = f"Already in {(g.name if g else gid) or gid}"
                return False
            self._ensure_group(data, gid)
            data.move_locks(ids, gid, plan["before"])
            for i in back:
                data.lock(i).excluded = False
            g = data.group(gid)
            where_to = (g.name if g else gid) or gid
            text = f"Moved {self._count(SEL_LOCKS, ids)} to {where_to}" if changed_group else \
                f"Reordered {self._count(SEL_LOCKS, ids)}"
            if changed_group:
                data.mark_stale(f"{self._count(SEL_LOCKS, ids)} moved to {where_to}", ids)
                diffs = []
                for key in model.SETTING_KEYS:
                    olds = {before[i][key] for i in ids}
                    new = {data.resolve(i)[key] for i in ids}
                    if olds != new:
                        was = setting_text(key, next(iter(olds))) if len(olds) == 1 else "mixed"
                        now = setting_text(key, next(iter(new))) if len(new) == 1 else "mixed"
                        diffs.append(f"{SETTING_LABELS[key]} {was} → {now}")
                if any(not strand_width.same(ramps[i], data.resolve_strand_ramp(i)) for i in ids):
                    diffs.append(strand_width.RAMP_LABEL)
                text += ("; from the new group: " + ", ".join(diffs)) if diffs else "; settings unchanged"
                if back:
                    text += f"; {self._count(SEL_LOCKS, back)} back in the hair"
                text += "; regions out of date"
            holder["text"] = text

        what = "group" if "group_id" in plan else self._count(SEL_LOCKS, plan["locks"])
        ok = self._edit(f"{UNDO_PREFIX}move {what}", change)
        if ok or holder.get("text"):
            self.view.set_message(holder["text"])
        return ok

    # ------------------------------------------------------------------
    # Selection, both ways
    # ------------------------------------------------------------------
    def lock_ids_of(self, data: model.GroomData, selection: tuple[str, tuple]) -> list[int]:
        kind, ids = selection
        if kind == SEL_LOCKS:
            return sorted(ids)
        if kind == SEL_GROUP:
            return sorted(lk.id for lk in data.locks if lk.group == ids[0])
        if kind == SEL_LAYER:
            return self.layer_lock_ids(data, ids[0])
        if kind in EFFECT_KINDS_SEL and self.reach_from[0] in (SEL_GROUP, SEL_LOCKS):
            # v0.3: an effect picked keeps the lock rows selected on the Locks tab (Edit points' strip, F, focus)
            return self.lock_ids_of(data, self.reach_from)
        return []

    def select(self, kind: str, ids=()) -> None:
        """The panel's selection changed: show its properties and select its locks in the viewport."""
        if kind == SEL_LAYER:
            self.select_layer(ids[0])
            return
        if kind in EFFECT_KINDS_SEL:   # v0.3: a row of the Effects tab; the lock rows stay the reach selection
            self.select_effect(kind, ids)
            return
        if self.paint_layer_id is not None:   # a lock row paints nothing: Paint ends
            with self.inside_selection():   # the tree is rebuilt on the next poll, not inside its signal
                self.paint_off()
        data = self.data()
        if kind == SEL_LOCKS:
            ids = [i for i in ids if data.lock(i) is not None]
        self.selection = (kind, tuple(ids)) if ids or kind == SEL_DEFAULTS else (SEL_NONE, ())
        kind = self.selection[0]
        self.note_lock_selection(*self.selection)
        if any(i not in self._infos for i in self.lock_ids_of(data, self.selection)):
            try:  # the panel opened before the node cooked: measure now
                self._infos = {info.id: info for info in self.adapter.lock_infos(self.node)}
            except Exception:
                pass
        self.view.show_properties(self.properties(data))
        self.show_effects(data)   # v0.3: "not here" follows the lock rows
        if kind in (SEL_LOCKS, SEL_GROUP) or hasattr(self.adapter, "set_focus"):
            self._sync_viewport(data)   # nothing selected: every lock in its colour again
        self.spine_follow(data)   # Edit points: the handles follow the selection

    def _sync_viewport(self, data: model.GroomData | None = None, quiet: bool = False) -> None:
        """Show the panel's selection in the viewport: the selected locks keep their colour and the others
        go see-through (adapter.set_focus, by lock id, which also clears Houdini's selection highlight that
        painted the lock over). Only drawn locks take focus: a selection that is hidden or outside the
        isolate would leave nothing solid on screen, every lock see-through, so then nothing is ghosted and
        the message says why. An adapter without focus selects the locks' prims instead.
        While Edit points is on the viewer state is the ONE writer of focus, strands and X-ray (t90 F1-F3: two
        writers made the display flicker between the highlight and the whole groom): nothing is written here then,
        not even Houdini's geometry selection."""
        if self.state_owns_view():
            return
        data = data or self._data or self.data()
        lock_ids = self.lock_ids_of(data, self.selection)
        focus = getattr(self.adapter, "set_focus", None)
        if focus is not None:
            drawn = self._drawn(data, lock_ids)
            every = self._drawn(data, [lk.id for lk in data.locks])
            # the whole groom as it will render: nothing (drawn) selected, all of it, or X-ray off
            look = not drawn or not self.xray or set(drawn) >= set(every)
            strands = getattr(self.adapter, "set_strands", None)
            whole = getattr(self.adapter, "STRANDS_ALL", "all")
            # no cap on how many: a group of 21 drawn as bands while one of 20 showed strands read as two
            # different behaviours (the user); the whole groom as strands costs only ~0.37 s anyway

            def show():
                focus(self.node, None if look else drawn)
                if strands is not None:
                    strands(self.node, whole if look else drawn)
                return True

            self._run("Focus", show)
            self._viewport_ids = []
            # pick 4 (the user, 2026-12-06): the viewport says the strands are narrowed and how to see all
            names = [lk.name or f"lock {lk.id}" for lk in (data.lock(i) for i in drawn) if lk is not None]
            self._say_in_viewport("narrowed", "" if look else pk.narrowed_text(names, len(every)))
            if lock_ids and not drawn and not quiet:
                names = ", ".join(lk.name for lk in (data.lock(i) for i in lock_ids[:3]) if lk is not None)
                more = f" and {len(lock_ids) - 3} more" if len(lock_ids) > 3 else ""
                why = ("outside the isolate: press I to isolate it" if self._read_isolate()
                       else "hidden: turn its eye on to see it")
                self.view.set_message(f"{names}{more} is {why}")
            return
        if not lock_ids:
            return
        self._run("Select", lambda: self.adapter.select_locks(self.node, lock_ids))
        # Remember what the viewport reports now (hidden locks are not in its geometry), so the next
        # poll does not take that subset for a new viewport selection and replace the panel's.
        try:
            self._viewport_ids = sorted(self.adapter.selected_lock_ids(self.node))
        except Exception:
            self._viewport_ids = lock_ids

    def _drawn(self, data: model.GroomData, lock_ids) -> list[int]:
        """The locks among `lock_ids` the viewport draws: the isolated ones while isolated (even with
        their eye off), else those shown by their eye and their group's."""
        isolated = self._read_isolate()
        if isolated:
            return [i for i in lock_ids if i in isolated]
        return [i for i in lock_ids if data.shown(i)]

    def select_locks(self, ids) -> None:
        self.select(SEL_LOCKS, tuple(ids))

    def select_group(self, gid: str) -> None:
        self.select(SEL_GROUP, (gid,))

    def _show_node_error(self) -> None:
        """states v03 (5): the panel's body says it, with the one way on; the result line keeps the code's message."""
        if hasattr(self.view, "set_node_error"):
            name = (self.node_path() or "The node").rsplit("/", 1)[-1]
            self.view.set_node_error(f"{name} can no longer be read",
                                     "Locks and settings stay as they were published. Fix the node's inputs, then "
                                     "read it again.")

    def show_node_again(self) -> bool:
        """The error card's button: read the node again; the body comes back once it reads."""
        try:
            data = self.data()
        except Exception as e:
            self.view.set_message(f"{self.node_path() or 'The node'} can no longer be read: {e}", error=True)
            return False
        self._node_lost = False
        if hasattr(self.view, "set_node_error"):
            self.view.set_node_error("")
        self.refresh(data)
        return True

    def poll(self) -> None:
        """Timer tick: the node's data changed outside (undo, the HDA's parms) → show it again; the
        viewport selection changed → select those locks here."""
        alive = getattr(self.view, "is_alive", None)
        if alive is not None and not alive():   # a poll queued (hdefereval) before the panel was closed
            return
        if self.poll_shot():            # v0.4 F5 / F6: the Shot page is shown, or a run of it cooks
            return
        if self.poll_follow():          # t212: Follows selection switched the panel to another node
            return
        if self.node is None:
            return
        if not self.node_alive():
            self.node_gone()
            return
        self.poll_paint()
        self.poll_spine()
        self.sync_tool_scalp()          # Draw lock / the Cap tool ended in the viewport: the scalp as it was
        self.poll_overlays()
        if self._drag_origin is not None:
            # a slider is being dragged: its ticks change groom_data, and showing it again would rebuild
            # the settings under the mouse and end the drag
            return
        try:
            data = self.data()
        except Exception as e:
            if not self._node_lost:
                self._node_lost = True
                self.view.set_message(f"{self.node_path() or 'The node'} can no longer be read: {e}", error=True)
                self._show_node_error()
            return
        if self._node_lost and hasattr(self.view, "set_node_error"):
            self.view.set_node_error("")
        self._node_lost = False
        self._say_split_error()
        self.poll_deform()
        if self.shot_of_node() != self.__dict__.get("_primary_shown"):     # the Shot page built this node, or an undo
            self.show_primary()
        if (data.to_json() != self._last_json or self._read_isolate() != self.isolated
                or self.node_strand_mm() != self.__dict__.get("_strand_mm_shown")     # the node's own parm
                or self._split_behind() != getattr(self, "split_pending", False)):   # t169f: caught up
            self.refresh(data)
        elif data.locks and not self._infos:  # opened before the first cook: measure once it has cooked
            try:
                self._infos = {info.id: info for info in self.adapter.lock_infos(self.node)}
            except Exception:
                self._infos = {}
            if self._infos and self.selection[0] != SEL_NONE:
                self.view.show_properties(self.properties(data))
        state = getattr(self.adapter, "display_state", None)  # undo or the HDA's own parms changed it
        if state is not None:
            try:
                mode, color_by = state(self.node)
            except Exception:
                mode, color_by = self.display_mode, self.color_by
            if (mode, color_by) != (self.display_mode, self.color_by):
                recolor = color_by != self.color_by
                self.display_mode, self.color_by = mode, color_by
                self.view.set_display_state(mode, color_by)
                if recolor:
                    self.view.show_tree(self.tree_rows(data))
                    self.view.set_selection(self.selection)
        if self.state_owns_view():   # the state's picks are the selection (poll_spine follows them)
            return
        try:
            ids = sorted(self.adapter.selected_lock_ids(self.node))
        except Exception:
            return
        if ids == self._viewport_ids:
            return
        self._viewport_ids = ids
        known = [i for i in ids if data.lock(i) is not None]
        if known and known != self.lock_ids_of(data, self.selection):
            self.selection = (SEL_LOCKS, tuple(known))
            self.note_lock_selection(*self.selection)
            self.view.set_selection(self.selection)
            self.view.show_properties(self.properties(data))
            self.show_effects(data)
        if known and hasattr(self.adapter, "set_focus"):
            self._sync_viewport(data)   # a pick in the viewport: focus instead of Houdini's highlight
        if known:
            self.spine_follow(data)


# ----------------------------------------------------------------------
# Houdini entry
# ----------------------------------------------------------------------
_PANELS: list = []  # (ui, controller) of open floating windows, so run() reuses one
_LIVE: list = []    # (ui, controller) of every panel made, docked or floating (the radial menu finds them)


def live_panels() -> list:
    """(ui, controller) of the panels still open (a closed or deleted one is dropped)."""
    alive = []
    for ui, c in list(_LIVE):
        try:
            gone = not ui.is_alive() if hasattr(ui, "is_alive") else False
        except RuntimeError:
            gone = True
        if gone:
            _LIVE.remove((ui, c))
        else:
            alive.append((ui, c))
    return alive


def bind(ui: Any, controller: GroomController) -> None:
    """Wire the Qt panel's events to the controller."""
    ui.on("select", controller.select)
    for _ev in ("shell_pick", "shell_eye", "shell_layer_step", "shell_rename", "shell_duplicate", "shell_mirror",
                "shell_delete", "shell_select_locks", "shell_add_cap", "shell_edit"):   # D2: hair shells
        ui.on(_ev, getattr(controller, _ev))
    ui.on("pick_cell", controller.pick_cell)            # A5 (note 63): a lock row's Skin / Guide cell
    ui.on("select_in_stack", controller.select_in_stack)
    ui.on("open_effect", controller.open_effect)
    ui.on("set_value", controller.set_value)
    ui.on("set_motion", controller.set_motion)
    ui.on("set_side", controller.set_side)
    ui.on("preview_value", controller.preview_value)
    ui.on("reset_value", controller.reset_value)
    ui.on("set_strand_ramp", controller.set_strand_ramp)        # the Thickness ramp, and its Reset
    ui.on("reset_strand_ramp", controller.reset_strand_ramp)
    ui.on("reset_settings", controller.reset_settings)   # W1 (note 25): the row menu's Reset settings
    ui.on("set_visible", controller.set_visible)
    ui.on("set_row_display", controller.set_row_display)
    ui.on("set_group_color", controller.set_group_color)
    ui.on("confirm", controller.confirm_matches)
    ui.on("reassign_orphan", controller.reassign_orphan)
    ui.on("delete_orphan", controller.delete_orphan)
    ui.on("delete_orphans", controller.delete_orphans)
    ui.on("delete_all_orphans", controller.delete_all_orphans)
    ui.on("give_targets", controller.give_targets_of)
    ui.on("detect", controller.detect)
    ui.on("split_regions", controller.split_regions)
    ui.on("set_display", controller.set_display)
    ui.on("publish", controller.publish)
    ui.on("isolate", controller.toggle_isolate)
    ui.on("isolate_off", controller.isolate_off)
    ui.on("escape", controller.escape)
    ui.on("undo", controller.undo)
    ui.on("hidden", controller.panel_hidden)
    ui.on("shown", controller.panel_shown)
    ui.on("redo", lambda: controller.undo(redo=True))
    ui.on("xray", controller.toggle_xray)
    ui.on("frame", controller.frame)
    ui.on("confirm_all", controller.confirm_all)
    ui.on("solo_visible", controller.solo_visible)
    ui.on("set_xray", controller.set_xray)
    ui.on("set_others_mode", controller.set_others_mode)
    ui.on("set_edit_xray", controller.set_edit_xray)
    for name in ("set_shade", "set_shade_overlay", "shade_look", "set_shade_look", "reset_shade_look",   # t166, t177
                 "set_shade_value", "reset_shade_value", "reset_selection_look",
                 "set_viewport_color", "reset_viewport_color", "set_shade_ramp", "reset_shade_ramp"):
        ui.on(name, getattr(controller, name))
    ui.on("set_root_flip", controller.set_root_flip)
    ui.on("set_shot_deform", controller.set_shot_deform)
    ui.on("set_overlay", controller.set_overlay)
    ui.on("toggle_bones", controller.toggle_bones)          # v0.4 W3: the hair rig's chains
    ui.on("bones_show", controller.bones_show)
    ui.on("bones_back", controller.bones_back)
    ui.on("bones_adopt", controller.bones_adopt)
    ui.on("rename_bones", controller.rename_bones)
    ui.on("rename_bones_again", controller.rename_bones_again)
    ui.on("help", controller.show_help)              # W1 (note 59): Help > the node's help, F1     # W1 (note 56): Display > Scalp, Source mesh
    ui.on("set_excluded", controller.set_excluded)
    ui.on("set_overlap_preset", controller.set_overlap_preset)
    ui.on("show_node_again", controller.show_node_again)
    ui.on("can_drop", controller.plan_drop)
    ui.on("drop", controller.drop)
    # t147, the Goat's menus (layout A): lock row, group row, Give settings › Keep the name
    for name in ("duplicate_locks", "copy_settings", "paste_settings", "settings_source", "move_to_group",
                 "new_group_for", "rename_group", "rename_lock", "set_group_excluded", "delete_group", "group_menu_state",
                 "set_keep_name", "whorl_list", "edit_whorls"):
        ui.on(name, getattr(controller, name))
    ui.on("poll", controller.poll)
    ui.on("refresh", controller.refresh)
    # t212: the node menu and Follows selection (view state)
    ui.on("node_menu", controller.node_menu)
    ui.on("pick_node", controller.pick_node)
    ui.on("show_in_network", controller.show_in_network)
    # v0.4 F5 / F6: the Shot page
    for name in ("shot_page", "shot_refresh", "shot_reread", "shot_select", "shot_pick", "shot_open", "shot_check", "shot_run",
                 "open_in_shot"):
        ui.on(name, getattr(controller, name))
    ui.on("shot_build", lambda: controller.shot_run(only_build=True))
    ui.on("shot_frames", controller.shot_set_frames)
    ui.on("set_follow", controller.set_follow)
    # density layers (v0.2a)
    ui.on("add_density_layer", controller.add_density_layer)
    ui.on("add_mask_layer", controller.add_mask_layer)
    ui.on("delete_layer", controller.delete_layer)
    ui.on("move_layer", controller.move_layer)
    ui.on("set_layer", controller.set_layer)
    ui.on("set_layer_on", controller.set_layer_on)
    ui.on("set_layer_owner", controller.set_layer_owner)
    ui.on("rename_layer", controller.rename_layer)
    ui.on("paint_layer_action", controller.paint_layer_action)
    ui.on("toggle_paint", controller.toggle_paint)
    ui.on("paint_off", controller.paint_off)
    ui.on("set_brush", controller.set_brush)
    ui.on("settings_info", controller.settings_info)
    ui.on("set_node_setting", controller.set_node_setting)
    ui.on("scalp_grid", controller.scalp_grid)            # W2C notes 33 / 36: Display > Scalp grid
    ui.on("set_scalp_grid", controller.set_scalp_grid)
    ui.on("fit_new_scalp", controller.fit_new_scalp)      # note 37: File > Fit to the new scalp
    ui.on("scalp_note", controller.scalp_note)
    # lock shapes (v0.2b): the Tool bar, its strip, Reset shape, drawn locks
    ui.on("set_tool", controller.set_tool)
    ui.on("toggle_tool", controller.toggle_tool)
    ui.on("enter_key", controller.enter_key)
    ui.on("toggle_redraw", controller.toggle_redraw)
    ui.on("toggle_section", controller.toggle_section)   # v0.3: Edit points' Section mode (U)
    ui.on("set_tilt_deg", controller.set_tilt_deg)
    ui.on("reset_tilt", controller.reset_tilt)        # B7'
    ui.on("set_section_x", controller.set_section_x)  # B7': Width x / Thickness x of the picked handles
    ui.on("set_new_lock", controller.set_new_lock)
    ui.on("step_handles", controller.step_handles)
    ui.on("handles_auto", controller.handles_auto)
    ui.on("reset_shape", controller.reset_shape)
    ui.on("measure_locks", controller.measure_locks)      # v0.3.x Measured: the lock menu, a lock or the selection
    ui.on("measure_again", controller.measure_again)
    ui.on("set_drawn_value", controller.set_drawn_value)
    ui.on("delete_drawn", controller.delete_drawn)
    ui.on("drawn_selected", controller.drawn_selected)
    # the effects stack (v0.3): the Effects tab, an effect's properties, Section shape
    for name in ("effects_add", "effects_duplicate", "effects_remove", "effects_move", "effects_step", "effects_set",
                 "effects_set_param", "effects_toggle", "effects_set_ramp", "rename_effect", "effects_copy_to",
                 "effects_move_to", "effects_make_own", "effects_on_top", "effect_menu", "effect_drop",
                 "go_row", "section_back",
                 "effects_solo", "effects_solo_off", "set_influence", "effects_mask_add", "effects_mask_set", "effects_mask_remove",
                 "effects_mask_move", "section_pick", "section_set_key", "section_preset", "section_add_key",
                 "section_remove_key", "section_override", "section_reset", "section_set_points",
                 "section_pick_point", "section_open", "section_whole"):
        ui.on(name, getattr(controller, name))


def _adapter():
    import importlib
    import apps.houdini.grooming_adapter as adapter
    return importlib.reload(adapter)


def _shelf_node(adapter: Any) -> Any:
    """The selected MONO Grooming node first, else the first in the scene, else a new one."""
    nodes = adapter.find_nodes()
    return nodes[0] if nodes else adapter.create_node()


def _when_idle(poll: Callable[[], None]) -> Callable[[], None]:
    """The poll's timer, run when Houdini's event loop is idle. Houdini handles Qt events in the middle
    of a long cook (Anim on: ~1.4 s), and the poll then asked the viewer for its selection on the node
    being cooked: a cook inside the cook, "Infinite recursion in evaluation", and the cook failed.
    hdefereval runs the call from the event loop, never inside a cook; one at a time."""
    try:
        import hdefereval
    except ImportError:   # outside Houdini
        return poll
    pending = [False]

    def run_it() -> None:
        pending[0] = False
        poll()

    def tick() -> None:
        if not pending[0]:
            pending[0] = True
            hdefereval.executeDeferred(run_it)
    return tick


def create_panel(adapter: Any = None, node: Any = None, docked: bool = False):
    """A panel widget with its controller; the Python Panel (docked) and run() (floating) both use it."""
    from tools.fx.grooming.ui import GroomingUI

    adapter = adapter or _adapter()
    if node is None:
        nodes = adapter.find_nodes()
        node = nodes[0] if nodes else None
    ui = GroomingUI(docked=docked)
    controller = GroomController(adapter, ui)
    bind(ui, controller)
    ui.on("poll", _when_idle(controller.poll))
    ui.on("dock", lambda: _dock(ui))
    follow = getattr(ui, "follow_selection", None)    # t212: the panel's pref, read once; the toggle fires set_follow
    controller.set_follow(bool(follow()) if follow is not None else False)
    if node is not None:
        controller.set_node(node)
    else:
        ui.set_message("No MONO Grooming node in the scene: run the Grooming shelf tool", error=True)
    ui.start_polling(SELECTION_POLL_MS)
    _LIVE.append((ui, controller))
    return ui, controller


def run() -> None:
    """Shelf tool: open the panel on the selected (else first, else a new) MONO Grooming node."""
    adapter = _adapter()
    node = _shelf_node(adapter)
    for ui, controller in list(_PANELS):
        try:
            ui.isVisible()
        except RuntimeError:  # the Qt object is gone
            _PANELS.remove((ui, controller))
            continue
        controller.adapter = adapter
        controller.set_node(node)
        ui.show()
        ui.raise_()
        ui.activateWindow()
        return
    ui, controller = create_panel(adapter, node)
    import hou
    from PySide6.QtCore import Qt

    # Owned by Houdini's main window: stays above Houdini only, not above other apps
    ui.setParent(hou.qt.mainWindow(), ui.windowFlags() | Qt.WindowType.Window)
    _PANELS.append((ui, controller))
    ui.show()


PYPANEL_NAME = "mono_grooming"


def _dock(ui: Any) -> None:
    """Move the floating window into a Python Panel tab next to the Network Editor (Houdini lets the
    user tear it off again)."""
    import os

    import hou

    # the suite root's python_panels/ (on HOUDINI_PATH: Houdini loads it at start, the desktop uses it)
    path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "python_panels", "mono_grooming.pypanel")
    try:
        hou.pypanel.installFile(path)
        interface = hou.pypanel.interfaceByName(PYPANEL_NAME)
        editor = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor)
        pane = editor.pane() if editor is not None else None
        tab = pane.createTab(hou.paneTabType.PythonPanel) if pane is not None else \
            hou.ui.curDesktop().createFloatingPaneTab(hou.paneTabType.PythonPanel)
        tab.setActiveInterface(interface)
        tab.setIsCurrentTab()
    except Exception as e:
        ui.set_message(f"Dock failed: {e}", error=True)
        return
    for entry in list(_PANELS):
        if entry[0] is ui:
            _PANELS.remove(entry)
    ui.close()


__all__ = [
    "GroomController", "SELECTION_POLL_MS", "SETTING_RANGES", "SETTING_CHOICES", "choice_index", "SETTING_LABELS",
    "bind", "create_panel", "run", "lock_color", "report_text", "live_panels",
]
