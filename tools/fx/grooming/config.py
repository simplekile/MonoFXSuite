"""
Constants of MONO Grooming: attribute names, node names, limits. No `hou`. Spec: docs/plans/grooming_v0_1.md
"""

from __future__ import annotations

HDA_TYPE = "mono::grooming::0.1"
HDA_LABEL = "MONO Grooming"
DATA_PARM = "groom_data"            # hidden multi-line string parm holding GroomData JSON
# t169: the measured locks' records (3 of Helen's 3.1 MB) in a parm of their own, so an edit's undo step copies
# only the small groom_data (Houdini copies a string parm's text into the undo step: 0.14 s for 3 MB)
MEASURED_PARM = "measured_data"
WINDOW_TITLE = "MONO Grooming"

# Geometry attributes (the contract between the HDA network and the tool).
ATTR_LOCK_ID = "lock_id"
ATTR_NAME = "name"
ATTR_GROUP = "group"
ATTR_CURVEU = "curveu"
ATTR_LOCK_WIDTH = "lock_width"       # lock cross-section width; Houdini's `width` stays strand thickness
ATTR_LOCK_THICK = "lock_thick"
ATTR_LOCK_TWIST = "lock_twist"
ATTR_LOCK_OWNER = "lock_owner"       # on scalp points: lock id growing hair there, -1 none
ATTR_DENSITY = "density"
ATTR_CLUMP_ID = "clump_id"

NO_OWNER = -1

DISPLAY_MODES: tuple[str, ...] = ("mesh", "guide", "hair_preview", "hair")
DISPLAY_NEW = "hair"     # what a node made now draws (OnCreated); the parm's default stays Hair preview (saved scenes)
COLOR_BY: tuple[str, ...] = ("lock", "group", "root_area", "whorl")
# Color by Whorl (item 3, 2026-12-10): a tagged lock in its whorl's colour (`logic.whorl_color`), the others grey
NO_WHORL_COLOR: tuple[float, float, float] = (0.32, 0.32, 0.32)
# v0.4 Root area W2: Color by Root area (the HDA's `color_by` item 2) colours the skin by who grows there and draws
# each lock's root oval (`grooming_root_area.set_view`); the hair keeps its lock colours. The panel checks this flag
ROOT_AREA_VIEW = True
PLAY_DISPLAY: tuple[str, ...] = ("same", "guide", "hair_preview")  # index = the DISPLAY_MODES index it caps at
PREVIEW_FRACTION = 0.10
PREVIEW_MAX_STRANDS = 20_000
PREVIEW_FACTOR_STEP = 0.8      # a capped preview factor snaps down to 0.8^k (it is in every lock's cache key)
# A strand gathers from its root on the region into its lock's shape over this many times the root's
# distance from the mesh root (build_hda fit_root; at least root_blend of the lock, at most half)
ROOT_CONVERGE = 3.0
ROOT_CONVERGE_START = 1.0   # the strands that start a lock gather into it quicker
# Skin with its lock's mesh over ROOT_FAR_CM above it roots its strands round the lock's root (build_hda
# region_join / root_pick), fading over +-ROOT_FAR_SOFT of it: the strands crossing that gap were Helen's spike /
# fuzz / fin. Taken from the hand groom v006, its density over what the regions ask against the mesh's height
# over the skin: <0.3 cm 1.7, 0.3-0.5 0.50, 0.5-0.7 0.35, 0.7-0.9 0.11, over 1.1 cm ~0 (t52)
ROOT_FAR_CM = 0.5
ROOT_FAR_SOFT = 0.5
# A lock whose mesh root edge lies over ROOT_GAP_CM off the skin floats at its root (a mesh fault: hair does
# not grow out of the air): Detect lists it, and Root to skin (setting root_skin, cm) bends its spine's start
# down to the skin
ROOT_GAP_CM = 0.3
# a lock's start extras lie on a disc round its root, wide enough to stay under this x the lock's density
START_DENSITY_MAX = 6.0
# A scalp's size across (cm) that Detect accepts without a units warning
SCALP_SIZE_CM = (8.0, 60.0)
# Prim attributes only the per-lock loop needs (hairgen, fit_to_lock, hairclump): dropped before the cache
LOOP_ONLY_ATTRIBS = ("tightness", "clumpblend", "fit_s", "fit_t", "fit_u0", "fit_c0", "fit_root", "fit_blend", "root_at", "rx", "ry", "start_k", "start_cnt", "start_pos", "thin_u", "mask_root", "length_mult", "frizz",
                     "clumpid", "skinprim", "skinprimuv")
# The HDA's output 1 "Groom" (and the publish) carry only these besides P, in whatever class the cache has
# them (docs/plans/grooming_v0_1.md, Geometry contract); output 0 "Display" is what the viewport draws
STRAND_NODE = -1.0          # the setting `strand_thickness` of a lock no level sets: the node's parm Strand width
ATTR_STRAND_RAMP = "strand_ramp"       # spine prim: a lock's Thickness ramp (u, v a key), [] = Hair Generate's own taper
ATTR_STRAND_RAMP_N = "strand_ramp_n"   # and its key count
GROOM_ATTRIBS = ("width", "lock_id", "name", "group", "clump_id", "id")
OUTPUT_LABELS = ("Display", "Groom", "Mesh", "Rig mesh", "Sim guides")   # B7' item 11: output 2, the hair mesh as groomed + drawn
# locks' cards; v0.4 W2: output 3, the rig mesh (frozen topology per lock, for rig / anim)
# v0.4 W2: the rig mesh's R x S per lock are RIG_RINGS / RIG_SIDES below (P9 (a), frozen in `model.RigLock`)
# `groom_id` UV (plan 5.2, laid out as spike S-UV's test mesh, t130): a cell per frozen slot, RIG_GRID_COLUMNS cells a
# row (slot % columns across, slot // columns up: rows past v = 1 for slot 64 on, so no cell ever moves when slots are
# added), RIG_GUTTER of the cell on each side; inside a cell u round the tube (0..1, the seam duplicated), v root to tip
# with the side rings at RIG_RING_V0 .. 1 - RIG_RING_V0 and the cap centres at 0 / 1. Frozen: changing any of these
# re-unwraps every published rig mesh (the shot reports it as a break)
RIG_GRID_COLUMNS = 8
RIG_GUTTER = 0.01
RIG_RING_V0 = 0.05
# A slider drag grows the dragged locks at their real strand count, with fewer points a strand (a drag
# tick on one Helen lock: 0.14 s, its largest 0.36 s); past this many strands (a group) a fraction of
# them, snapped to PREVIEW_FACTOR_STEP, and the panel says which fraction
DRAG_STRAND_BUDGET = 10_000
# W3: the compiled per-lock loop (build_hda._compile_loop). Python cannot run inside it, so what it loads from the
# cache comes in packed, tagged `feed` (loop_feed), and what it keeps leaves it packed, tagged `emit` (loop_store)
LOOP_FEED = {"auto": 1, "under": 2}         # the lock's automatic roots; its strands under its top effect
LOOP_EMIT = {"strands": 0, "auto": 1, "thin": 2, "under": 3, "top": 4}
FX_NO_EFFECT_KEY = "none"     # the effects part of the prefix key of a lock of one effect: its strands before any effect
DRAG_SEGMENTS = 12
# Focus (the panel's selection): the selected locks keep their colour, the others are drawn see-through
GHOST_ALPHA = 0.15            # per strand: a lock is thousands of strands deep, so it adds up; 0.04-0.12
                              # read as too faint to place a lock against its neighbours (the user, t40)
# X-ray strength the artist picks in the view bar (alpha per strand of the locks out of focus)
XRAY_LEVELS: dict[str, float] = {"Light": 0.08, "Medium": 0.15, "Strong": 0.25, "Solid": 0.4}
XRAY_DEFAULT = "Medium"
GHOST_TINT = (0.30, 0.31, 0.35)
GHOST_MIX = 0.5               # how far the others' colour goes to GHOST_TINT
# How the locks out of focus are drawn (the user's pick of the t164 X-ray sheet, 2026-12-09; a view state kept by the
# panel, hidden parm `others_mode`): Ghost = each lock's made mesh, smooth shaded (point normals), no wire, in its own
# colour, see-through at GHOST_SURFACE_ALPHA (sheet tile 12); Outline = P7 D's coloured wire; Nearby = that wire only
# for the locks within NEARBY_CM of a lock in focus; Hidden = nothing. The X-ray of the edited lock (`edit_xray`)
# draws the locks in focus as a wire over everything (the points state's X-ray drawable). As displayed (t203, the
# user's "test xem", 2026-12-13, then "mờ đi"): each lock keeps its own display (hair, mesh, guide), dimmed: towards
# GHOST_TINT and see-through at the X-ray level (`xray_opacity`). Last, so the parm's index of the four before stays.
OTHERS_MODES: tuple[str, ...] = ("Ghost", "Outline", "Nearby", "Hidden", "As displayed")
OTHERS_AS_DISPLAYED = "As displayed"
# As displayed mixes the others' colour this far towards GHOST_TINT: 1 - the X-ray level (Light 0.92, Medium 0.85,
# Strong 0.75, Solid 0.6), so a higher level shows more of them, as the level means. Strand Alpha alone does not dim
# hair: it adds up over a lock's thousands of strands (and the OpenGL ROP ignores it), and GHOST_MIX's 0.5 read only
# half dim (t203 grabs: neighbours' contrast -47 % against Ghost's -94 %).


def as_displayed_mix(level: float) -> float:
    return min(1.0, max(0.0, 1.0 - float(level)))
OTHERS_DEFAULT = "Ghost"
OTHERS_PARM = "others_mode"
EDIT_XRAY_PARM = "edit_xray"
GHOST_SURFACE_ALPHA = 0.2     # one surface a lock, not thousands of strands: a higher alpha than GHOST_ALPHA
# Quick shade (t166, the user's picks 2026-12-09): the viewport hair in one hair colour, darker roots, lighter tips, a
# random per strand, the lock (or group) colour as an overlay, every lock drawn as strands at its real `width`
# (gl_shadeopencurves), and a classic Principled hair material (the Vulkan viewport applies it to curves; MaterialX
# it ignores there) in SHADE_MATERIALS copies of stepped roughness, one picked at random per strand (the viewport
# reads no per-strand roughness attribute). Shade on/off and the overlay are view state (undo off); the look is the
# groom's (HDA parms, one undo step an edit).
SHADE_PARM = "shade"
SHADE_OVERLAY_PARM = "shade_overlay"
SHADE_OVERLAY_DEFAULT = 0.35
SHADE_MATERIALS = 5
# {parm: (label, default, min, max)}; shade_color is the colour (3 floats), the rest one float each
SHADE_LOOK: dict[str, tuple[str, object, float, float]] = {
    "shade_color": ("Hair color", (0.42, 0.28, 0.16), 0.0, 1.0),
    "shade_root_dark": ("Root darkness", 0.35, 0.0, 1.0),
    "shade_root_len": ("Root length", 1.0, 0.01, 1.5),
    "shade_tip_light": ("Tip lightness", 1.35, 0.5, 2.0),
    "shade_random": ("Random", 0.1, 0.0, 0.5),
    "shade_rough": ("Roughness", 0.35, 0.0, 1.0),
    "shade_rough_rand": ("Rough random", 0.1, 0.0, 0.5),
    "shade_rough_min": ("Rough min", 0.2, 0.0, 1.0),
    "shade_metallic": ("Metallic", 1.0, 0.0, 1.0),
    "shade_reflect": ("Reflect", 0.5, 0.0, 1.0),
}
# t177 (the user's pick, 2026-12-11): every look setting but the colour may be set on a group or a lock (Settings'
# rule: lock > group > the node's look, which is All locks'). The colour ones reach each strand as attributes; the
# material ones cannot (the viewport reads no per-strand roughness), so a group / lock with its own material takes one
# of SHADE_SETS - 1 more sets of SHADE_MATERIALS materials (set 0 is the groom's). Its parms are `<key>_s<n>`,
# -1 = the groom's value
SHADE_SETS = 8
SHADE_COLOR_KEYS = ("shade_root_dark", "shade_root_len", "shade_tip_light", "shade_random")
SHADE_MATERIAL_KEYS = ("shade_rough", "shade_rough_rand", "shade_rough_min", "shade_metallic", "shade_reflect")
# t191 (the user's pick B, 2026-12-12): a root-to-tip colour ramp (`shade_ramp.py`) replaces Root darkness / length
# and Tip lightness where it is set. The node's is this hidden string parm (the ramp's floats by spaces, "" = none:
# the classic profile); a group's / lock's is groom_data shade_look[SHADE_RAMP_KEY], reaching each strand as the
# spine prim float array of the same name ([] = the node's)
SHADE_RAMP_PARM = "shade_ramp"
SHADE_RAMP_KEY = "shade_ramp"


def shade_set_parm(key: str, n: int) -> str:
    return f"{key}_s{n}"


NEARBY_CM = 3.0               # as the t164 sheet's Nearby tiles the user picked from
CLUMP_ID_STRIDE = 100_000      # clump_id = lock_id x this + hairclump's clump: clumped per lock, unique per groom

# Publish layout (department name "grooming").
DEPARTMENT_DIR = "04_grooming"
PUBLISH_FILE_TEMPLATE = "{asset}_grooming_publish.usd"   # asset = "char_Helen"
# B7' item 11 (the user, 2026-12-03): Publish also writes output 2 "Mesh" (the hair mesh as groomed + the drawn locks'
# proxy cards) beside the groom, in the same version folder, for modelling
PUBLISH_MESH_TEMPLATE = "{asset}_grooming_mesh.usd"
# v0.4 W4 (plan 5.4): the hair rig beside them, UsdSkel and FBX (`_grooming/rig_map.json` is rig.RIG_MAP_NAME)
PUBLISH_RIG_USD_TEMPLATE = "{asset}_grooming_rig.usd"
PUBLISH_RIG_FBX_TEMPLATE = "{asset}_grooming_rig.fbx"
TOOL_DATA_DIR = "_grooming"
# the root prim of a groom USD, publish and shot cache: <root>/<group>/<lock> (the user's call, 2026-12-15: lower case).
# The MonoFX Loader has the same one in its config (GROOM_ROOT; tests/test_grooming_usd_paths.py holds them equal).
GROOM_USD_ROOT = "/groom"

# Re-import matching (logic.match_locks). Distances are fractions of the lock's length, so the rule is the
# same for a 2 cm fringe lock and a 40 cm back lock, in any scene unit.
MATCH_NAME_ROOT_TOL = 0.5      # same name, root moved <= 0.5 x length -> "ok"; farther -> "unsure"
MATCH_ROOT_TOL = 0.25          # no name match: root moved <= 0.25 x length ...
MATCH_ROOT_LENGTH_RATIO = 1.5  # ... and length within x1.5 either way -> "unsure"
MATCH_SHAPE_ROOT_TOL = 1.0     # shape only: root moved <= 1 x length ...
MATCH_SHAPE_LENGTH_RATIO = 1.1  # ... length within x1.1 ...
MATCH_SHAPE_MIN_DOT = 0.9      # ... and direction within ~25 degrees (when the lock knows its direction)

MATCH_UNCHANGED_TOL = 1e-5     # root and length within 1e-5 x length: the mesh did not change -> "ok"

# A crumb of the hair mesh is not a lock (logic.crumb_flags, t139): its spine is under CRUMB_CM and under
# CRUMB_SHARE of the mesh's longest piece (the second keeps wrong Units from dropping real locks).
# Measured: the Goat's crumb 0.023 cm; shortest real lock Goat 10.6 cm, Helen 13.2 cm.
CRUMB_CM = 0.5
CRUMB_SHARE = 0.1
# A piece whose spine winds over its mesh may not be one lock (logic.winds: both). Measured: the Goat's forehead
# tuft 478 deg and 1.94; the largest among the real locks of the Goat and Helen 340 deg and 1.51.
WINDING_TURN_DEG = 400.0
WINDING_LEN_OVER_SIZE = 1.7

# A drawn lock's footprint radius = this x its width (logic.drawn_footprint_cm)
REGION_FOOTPRINT = 0.5
# Root area (docs/plans/grooming_territory.md, the user's pick 2026-12-08: only the root oval, a mesh gives none): a
# lock's default root area is its root oval plus this many cm walked along the skin (setting `root_spread_cm`, never below
# 0). The one place the default is set
ROOT_AREA_SPREAD_CM = 0.0
# Overlap sliders (the user's pick of mockup B, 2026-12-09; rule OK'd 2026-12-11, `logic.overlap_shares`): per lock
# Strength 0..OVERLAP_STRENGTH_MAX (its claim, x a mask later), Edge 0..1 (0 blend, 1 split by distance), Stack 0..1
# (1 adds on another Stack 1 lock, 0 shares the overlap). A preset sets (Strength, Edge, Stack); Add sets Stack only.
OVERLAP_STRENGTH_MAX = 4.0
OVERLAP_MIN_SHARE = 1e-3       # an owner whose share of a prim is under this does not own it
OVERLAP_PRESETS: dict[str, tuple[float, float, float]] = {
    "add": (1.0, 0.0, 1.0),
    "blend": (1.0, 0.0, 0.0),
    "split": (1.0, 1.0, 0.0),
    "win": (4.0, 0.0, 0.0),     # Edge as Blend: next to an Add lock it shares by claim, ~80 / 20
}
# Rule the stored split was made with (detail `root_area_rule` on the frozen regions): older splits are
# marked out of date when the scene loads. 2 = footprint, then the mesh lying over the scalp
ROOT_AREA_RULE = 4     # 4 (v0.4): Root area (root oval + Spread; the overlap sliders give the same split for Add); an older split is made again
# Color by Root area (grooming_root_area.set_view): skin no lock grows on, skin several locks share; root ovals lifted
ROOT_AREA_BARE_CD = (0.32, 0.32, 0.34)
ROOT_AREA_SHARED_CD = (0.95, 0.95, 0.95)
ROOT_AREA_OVAL_LIFT_CM = 0.05
# Whorl (tagged by hand, the user 2026-12-09: `GroomData.whorls`): a lock of a whorl gets extra roots inside
# WHORL_DISK_CM of the whorl's centre (the mean of its locks' roots on the skin), enough for its start's
# cross-section at the set density (build_hda root_spread). The approved Helen v006: 17.5 % of its roots
# within 1 cm of its crown whorl, ~4,800 / cm2
WHORL_DISK_CM = 0.7
# Start extras (build_hda region_frame): strands rooted round a lock's root on top of its count, as many as
# bring the hair in its first 3/10 to START_TARGET x the mesh's share there: v006's worst start share (t52, 0.47).
# With roots under floating mesh starting their lock, Helen needs none (worst 0.56 without any, t53)
START_TARGET = 0.47
WHORL_FILL = 0.3     # extra strands at a whorl, x the lock's start cross-section
REGION_SUBDIV = 2              # bilinear subdivisions of the scalp before the split (x4 points each)
SECTION_MIN_THICK_RATIO = 0.3  # cross-section floor of a lock: thickness counted as >= 30 % of its width
FEW_ROOT_SHARE = 0.5           # note 49 / P8: a lock whose skin is under this share of its root oval gets a warning

LOCK_NAME_DIGITS = 2           # fringe_01

# ---- v0.2a density layers (docs/plans/grooming_v0_2.md) ----
# The model (the user, final, 2026-11-15: "the automatic density is a density layer of its own; the user makes
# a new density layer with another number and a mask, to override the density"). It replaces the one 0..1 mask
# x the lock's own Density of 2026-11-14, where a layer could never be denser than the automatic groom and
# black meant "no hair".
#   A DENSITY LAYER has its own number D (strands / cm2, absolute), an opacity, an eye, an owner (all locks, a
#   group, a lock) and a MASK: a stack of paint and fill layers, values 0..1, blended bottom to top as the layer
#   stack of a mask in Substance Painter, starting from black. At a skin point, layer over what lies below:
#       density = below + (D - below) x mask x opacity
#   Black in a mask = the layer does not apply there (the density below shows); no hair = a layer with D = 0
#   painted white. The bottom of the stack is the BASE layer, the automatic groom (D = each lock's own Density
#   setting, mask full): never deleted, never moved; with no other layer the groom is v0.1's.
#   Density layers stack as Normal only, in this order: all locks, then the lock's group, then the lock; inside
#   one owner the upper layer wins.
# Blend modes of a MASK layer (logic.mask_stack): m = below + (blend(below, value) - below) x coverage x opacity
MASK_MODES: tuple[str, ...] = ("normal", "multiply", "add", "subtract", "min", "max")
MASK_SCOPES: tuple[str, ...] = ("all", "group", "locks")   # a density layer's owner: every lock, a group, a lock
#   "base"    the automatic groom, always first in the list (id MASK_BASE_ID); holds no mask layer
#   "density" a density layer: `density` (D), opacity, owner; its mask layers name it as their `parent`
#   "paint"   a mask layer: the brush paints a value and a coverage per skin point; unpainted skin is transparent
#   "fill"    a mask layer: one value over all the skin, full coverage
MASK_KINDS: tuple[str, ...] = ("base", "density", "paint", "fill")
MASK_PARENT_KINDS: tuple[str, ...] = ("density",)   # rows that own a mask of paint / fill layers
MASK_BASE_ID = -1
MASK_DENSITY_MAX = 10000.0     # hard end of a density, lock setting or layer (limits.SETTINGS); Helen's crown: 5,104 / cm2
MASK_DENSITY_DEFAULT = 150.0   # a new density layer's number
MASK_DENSITY_PICKS: tuple[float, ...] = (0.0, 75.0, 150.0, 300.0)   # the panel's quick picks for a layer's density
MASK_VALUE_PICKS: tuple[float, ...] = (0.0, 0.5, 1.0)     # ... and for the grey the brush paints into a mask
MASK_PARM = "mask_layers"      # hidden geometry parm: per fine-scalp point P, uv, mask_<id>_v, mask_<id>_a
MASK_VALUE_ATTR = "mask_%d_v"  # a paint layer's value per scalp point, 0..1
MASK_COVER_ATTR = "mask_%d_a"  # ... and its coverage there: 0 not painted, 1 painted, a dab's soft edge between
# on SCALP_REGIONS, per scope set (logic.mask_scope_sets): density of a lock = automatic x keep + add.
# `keep` (point): how much of the automatic groom stays; `add` (VERTEX: a prim's corner): the density the layers
# ask of one lock of the set there, strands / cm2, already divided among the locks a layer's D is shared by
MASK_KEEP_ATTR = "mask_keep_%d"
MASK_ADD_ATTR = "mask_add_%d"
BRUSH_RADIUS_CM = 1.0
BRUSH_SOFT = 0.5               # share of the radius over which a dab fades out
BRUSH_VALUE = 1.0              # what the brush paints into a mask: 1 white (the layer applies), 0 black
# A dab reaches only skin connected to the point under the cursor and facing its way: the angle between a
# point's normal and the hit's stays under this (the skin behind an ear is not painted through it)
BRUSH_FACING_DEG = 75.0
# What the scalp shows while painting (set_brush(view=...)); decided with the user, 2026-11-13 (Substance
# Painter's way: the final result, or one mask alone by Alt+click on it):
#   "density" the result: roots / cm2 as the groom has them (counted from the cooked hair, so relocated
#             roots are in it); while a stroke is down, what the layers ask of that count (automatic x keep +
#             the layers' density); before any hair is known, the density asked
#   "layer"   the painted layer alone: its value (white 1, black 0) where it has coverage, dark elsewhere
#   "roots"   a dot at every root of the full groom on a plain scalp
MASK_VIEWS: tuple[str, ...] = ("layer", "density", "roots")
ROOT_DENSITY_CELL_CM = 0.5     # roots and skin are counted in boxes of 3 cells of this size across
PAINT_STATE = "mono_grooming_mask_paint"   # the Python viewer state (apps/houdini/grooming_paint_state.py)
UNDO_CACHE_PARM = "undo_cache_gb"   # how much hair the per-lock cache may hold (GB): what undo finds without a recook
UNDO_CACHE_GB = 2.0
# kept inputs of the last region splits per node (`grooming_adapter._SPLIT_HISTORY`): undo / redo up to this many region
# edits back still updates the regions locally. Goat: one entry ~0.1-0.2 GB at most (its mesh distances), most shared
SPLIT_HISTORY = 4
# the display's deformed states (Shot deform on): one a stroke, each the WHOLE deformed groom, held apart from the
# limit above with a limit of their own (the user, 2026-11-15, t66 B6). The default and what it holds on Helen:
# tools/fx/grooming/CLAUDE.md, "t67"
UNDO_DEFORM_PARM = "undo_deform_gb"
UNDO_DEFORM_GB = 4.0

# ---- v0.2b lock redraw and control points (docs/plans/grooming_v0_2.md "v0.2b"; logic.py "Control points") ----
# Field names in `groom_data` (model.Lock / model.Orphan, schema 7) are the contract for the network (B2), the
# viewer state (B3) and the panel (B4): `spine` (K control points in the root frame, [] = the measured spine),
# `handles` (the artist's count, None = by length), and for a drawn lock `source` SOURCE_DRAWN, `curve`,
# `width_cm`, `thick_cm`, `taper`.
SOURCE_MESH = "mesh"           # a lock detected from a hair mesh piece
SOURCE_DRAWN = "drawn"         # a lock drawn on the skin (no mesh; Detect leaves it alone)
# v0.3.x (the user, 2026-12-07, t147): Delete group deletes its drawn locks; its locks of the mesh (their piece is still
# in the hair mesh) go to this group, drawn last in the tree like Missing locks, left out of the hair. Move to group
# brings one back
DELETED_GROUP = "_deleted"
DELETED_GROUP_NAME = "Deleted locks"
LOCK_SOURCES: tuple[str, ...] = (SOURCE_MESH, SOURCE_DRAWN)
# How many handles a lock shows (the user, U1, 2026-11-20): one every HANDLE_SPACING_CM of its length, at least
# HANDLES_MIN, at most HANDLES_MAX (Helen: fringe 4-5, the 89.6 cm back locks 12); a per-lock number (`handles`)
# overrides it, in the same range
HANDLE_SPACING_CM = 8.0
HANDLES_MIN = 4
HANDLES_MAX = 12
# A redrawn or drawn curve keeps as few control points as hold it within this of the stroke (spike t76 Q4:
# 4 to 15 a lock on curves like Helen's), at most HANDLES_MAX (the manager, 2026-11-21: 12 everywhere); a stroke
# 12 cannot hold is still taken, and the gap it leaves goes into the message
STROKE_TOL_CM = 0.25
# Changing the handle count of an edited lock re-fits its moves (logic.resample_spine); the edited spine is
# expected to stay within this. Fewer handles than the edit was made with may not hold it (a local bend needs
# handles close together): the function returns the distance so the caller can say so
RESAMPLE_TOL_CM = 0.25
# Note 28 (the user, t114): Ctrl + click on a picked lock's guide inserts a handle there, Del removes picked ones; the
# others stay where they are. A click within SHARE_GAP of the lock's length (or SHARE_GAP_CM, the larger) of a handle
# inserts nothing. Uneven handles store their shares (`Lock.shares`, prim array ATTR_EDIT_SHARE); shares within
# SHARES_EVEN_EPS of k / (K - 1) are stored as [] (even, the groom byte-equal)
SHARE_GAP = 0.03
SHARE_GAP_CM = 0.5
SHARES_EVEN_EPS = 1e-6
# A stored root at the root frame's origin (within this, scene units) was never moved: it stays the measured root
# (the spike's VEX rule); a moved root goes onto the skin (U5)
ROOT_MOVED_EPS = 1e-7
# Handles within this (scene units) of where they are now change nothing: the network's spine_edit leaves a spine
# whose every handle lies this close to the measured one untouched (the per-lock loop is chaotic in the last bit:
# 1e-7 in P moved hair 0.04 cm), and the adapter writes nothing for a result this close to what is stored or
# measured (t84 minor 1: no undo step, "nothing changed"). 1e-4 cm in Helen's metres
SPINE_STILL = 1e-6
# A handle given within this of where the root is now (cm): the root did not move (it stays the measured one)
ROOT_SAME_CM = 1e-4
# A drawn lock's root goes onto the skin, the move fading out over this share of its length (the spike's drawn lock)
DRAWN_ROOT_FADE = 0.25
# A drawn lock (U3: it gets its footprint, REGION_FOOTPRINT x its width round its root, in the same undo step)
DRAWN_WIDTH_CM = 2.0           # the panel's first values for a new drawn lock (spike t76 Q5's test lock)
DRAWN_THICK_CM = 0.6
DRAWN_TAPER_DEFAULT = 0.3      # share of the width and thickness left at the tip, for a stored lock without one
# A NEW drawn lock's Tip taper (t149, the user's pick 2026-12-07): 0, its hair ends in a point. 0.3 left the tip 30 %
# of the root (a 2 cm lock 0.61 cm wide at its end). Locks already drawn keep the taper they stored (byte-equal).
DRAWN_TAPER_NEW = 0.0
# The hair mesh input is optional (v0.3.x, t151, the user's report on the Goat): a groom of drawn locks needs only
# the scalp. With nothing wired Detect locks is off (it would call every lock of the mesh missing) and the panel
# says so in one line; regions, density, Draw lock and Publish run as usual.
NO_HAIR_MESH_TEXT = ("No hair mesh wired (input \"Hair mesh (rest)\"): Detect locks is off. Draw locks on the skin;"
                     " wire a hair mesh to groom from it")
# A drawn lock's Width / Depth ramp root to tip (W2B, note 51): keys [u, value], u 0 root .. 1 tip, value a
# multiplier of the width / depth set at the root, linear between keys, held past the ends. No ramp ([]) = the Tip
# taper's curve 1 - (1 - taper) u^2 (`logic.taper_keys` gives it as keys for a ramp editor to start from).
RAMP_VALUE_RANGE = (0.0, 2.0)
RAMP_KEYS_MAX = 32
RAMP_TAPER_KEYS = 9            # keys a ramp editor starts from when the lock has only its taper
# Limits of what an edit may ask for (t84 B-2: a scale of 1e9 crashed the cook, a width of 1e6 cm or a stroke
# 1e6 cm off the skin ran for minutes). Past them the adapter raises ValueError naming the limit and writes nothing.
# Chosen from what an artist can mean, with room (Helen: locks 12.6-89.6 cm, a drawn lock 2 x 0.6 cm):
# - LOCK_REACH_MAX_CM: every handle (and stroke point) within this of the lock's root. Floor-length hair on a 2 m
#   character is under 2 m; 3 m leaves room for a lock laid out and back. Cost measured on Helen (t79 limits.out).
# - STROKE_SKIN_MAX_CM: a stroke (draw, redraw) starts this close to the skin: the viewer state starts it on the
#   skin; a few cm allows a start over the hair. Its root goes onto the skin, so further off the lock gets a jump
#   (t84 minor 4: an 80 cm one was taken).
# - SCALE_RANGE: one Scale is one drag; 0.1 x to 10 x (a 12.6 cm fringe lock to 126 cm), the result still within
#   the reach.
# - DRAWN_WIDTH_RANGE_CM / DRAWN_THICK_RANGE_CM: a drawn lock from a few strands to 10 cm wide. Its footprint is
#   REGION_FOOTPRINT x the width round its root: on Helen 10 cm took skin from 5 locks, 20 cm from 42 of 61 (half
#   the head) and 40 cm from all of them, which no artist means by one lock (t79 limits.out).
# - STROKE_POINTS_MAX: a stroke (draw, redraw) of more points is thinned to this many of its own points, evenly by
#   index, before the fit (`grooming_adapter.thin_stroke`). The fit (`logic.stroke_handles`) measured on a 40 cm
#   stroke with 0.05 cm of hand noise: 200 points 0.08 s, 1,000 0.10 s, 2,000 0.27 s, 4,000 0.39 s, 8,000 0.78 s,
#   16,000 5.6 s (t84 recheck: 400,000 took 159 s). A mouse or pen stroke is a few hundred points; 2,000 keeps a
#   point every 0.02 cm on a 40 cm lock, far under STROKE_TOL_CM, and the fit under 0.3 s.
# - STROKE_TOL_RANGE_CM: the tolerance a fit may be given (t84 recheck: 0, negative, NaN and inf were taken). Below
#   0.01 cm every stroke takes HANDLES_MAX (a hand's noise is larger), past 10 cm every one HANDLES_MIN.
LOCK_REACH_MAX_CM = 300.0
STROKE_SKIN_MAX_CM = 5.0
STROKE_POINTS_MAX = 2000
STROKE_TOL_RANGE_CM = (0.01, 10.0)
SCALE_RANGE = (0.1, 10.0)
DRAWN_WIDTH_RANGE_CM = (0.05, 10.0)
DRAWN_THICK_RANGE_CM = (0.02, 5.0)
# prim attributes the network writes on a spine (B2): the stored control points as a flat float array (in each
# lock's cache key like any prim attribute), and 1 on a lock whose spine the edit moved
ATTR_EDIT_CP = "edit_cp"
ATTR_EDITED = "edited"
# the redesign's tilt (B2'): `logic.flat_tilts` as a prim float array beside edit_cp ([] = no tilt: the turn is
# skipped, and lock_keys leaves an empty one out of the key, so an untilted lock's key is what it was)
ATTR_EDIT_TILT = "edit_tilt"
# note 28: the shares of a lock's handles along it when they are uneven (`logic.flat_shares`; absent or [] = even)
ATTR_EDIT_SHARE = "edit_share"
# the Python viewer state of Edit points / Draw lock: the node's OWN state since the redesign (B3', the user
# 2026-11-30: a nodeless state cannot bind Houdini's xform handle, t91 S2), so it is named after the node type
POINTS_STATE = HDA_TYPE
# The shot deform (v0.2b, B-3 decided 2026-11-22: v0.1's Point Deform gave a strand point the motion of every rest
# mesh point within 2 cm, whatever lock it belongs to, and folded fringe locks whose piece does not fold). Each lock
# follows ITS OWN piece by place along it (`pu`): PIECE_SAMPLES places along the piece, each the centre and best
# rotation of the piece's points in a Gaussian window of PIECE_SIGMA_BINS samples by `pu` (t79 report 9.5: 48 / 1.5
# gave 0 folds on sh020 and sh025 at every graded frame). Near the skin a strand takes the translation of the rest
# mesh points within ROOT_ANCHOR_CM of its root (every piece: roots stay on the skin as v0.1's; own piece only left
# fringe roots up to 0.3 cm further off) with the piece's rotation there, blending into the place-along-the-piece
# deform over its first ROOT_BLEND of length (0.2 stretched strands rooted under a far part of their lock: 1.19 p95
# on hair_bang_20, 0.35 1.17, 0.5 1.15).
PIECE_SAMPLES = 48
PIECE_SIGMA_BINS = 1.5
ROOT_ANCHOR_CM = 1.5
ROOT_ANCHOR_POINTS = 48
ROOT_BLEND = 0.35
# Undo step names (one undo step each, docs/plans/grooming_v0_2.md "Done when")
UNDO_SPINE: dict[str, str] = {
    "move": "MONO Grooming: Move control points",
    "rotate": "MONO Grooming: Rotate lock",
    "scale": "MONO Grooming: Scale lock",
    "redraw": "MONO Grooming: Redraw lock",
    "reset": "MONO Grooming: Reset lock",
    "handles": "MONO Grooming: Set handle count",
    "draw": "MONO Grooming: Draw lock",
    "pen": "MONO Grooming: Pen lock",                   # P3: a lock clicked handle by handle (+ its twin)
    "delete": "MONO Grooming: Delete drawn lock",
    "drawn": "MONO Grooming: Drawn lock settings",     # width, thickness, taper of drawn locks
    "tilt": "MONO Grooming: Tilt handle",               # v0.2b redesign: a handle's tilt (ring, strip field)
    "width": "MONO Grooming: Handle width",             # B7': a handle's width x (strip field, viewport gesture)
    "thick": "MONO Grooming: Handle depth",         # B7': a handle's thickness x
    "insert": "MONO Grooming: Insert handle",           # note 28 (Ctrl + click on the guide)
    "remove_handles": "MONO Grooming: Remove handle",   # note 28 (Del with handles picked)
    "duplicate": "MONO Grooming: Duplicate lock",       # B7' item 13 (Ctrl + D)
    "paste_shape": "MONO Grooming: Paste shape",
    "paste_lock": "MONO Grooming: Paste lock",
    "remove": "MONO Grooming: Remove locks",            # Del: exclude a mesh lock, delete a drawn one
    "curve_kind": "MONO Grooming: Curve kind",          # t250: Through points / Smooth / Bezier of drawn locks
    "arms": "MONO Grooming: Move arms",                 # t250: a Bezier handle's arms dragged
    "card": "MONO Grooming: Lock from card",            # t250: a card of the hair mesh made a drawn lock
    "measure_card": "MONO Grooming: Measure from card", # t250: width / depth / tilt at each handle from its card
}
# Hair shells (docs/plans/grooming_hair_shell_draw.md): one undo step per gesture
UNDO_SHELL: dict[str, str] = {
    "add_cap": "MONO Grooming: Add cap",
    "crown": "MONO Grooming: Move crown",
    "keys": "MONO Grooming: Profile key",
    "part": "MONO Grooming: Part",
    "rename": "MONO Grooming: Rename shell",
    "duplicate": "MONO Grooming: Duplicate shell",
    "mirror": "MONO Grooming: Mirror shell",
    "delete": "MONO Grooming: Delete shell",
    # the Shell tool (L2): every point gesture is one step
    "move": "MONO Grooming: Move shell points",
    "scale": "MONO Grooming: Scale shell points",
    "add_ring": "MONO Grooming: Add ring",
    "add_point": "MONO Grooming: Add shell point",
    "remove_ring": "MONO Grooming: Remove ring",
    "remove_point": "MONO Grooming: Remove shell point",
    "add_sheet": "MONO Grooming: Add sheet",
    "length": "MONO Grooming: Sheet length",
    "mirror_x": "MONO Grooming: Mirror X",
    "symmetric": "MONO Grooming: Make symmetric",
}
SHELL_PART_WIDTH_CM = (0.2, 10.0)   # a part's width (cm)
# Tilt (the Edit points redesign, the user 2026-11-30; plan "Spikes S1-S4 run ... and the user's answers"): at a
# handle the lock's flat cross-section turns about the spine by `Lock.tilt[k]` radians (shown in degrees), the spine
# unchanged. Between handles the tilt is interpolated MONOTONE (`logic.tilt_at`; Catmull-Rom overshot 12 % with
# reversed lobes, t91 S4: 45 stays 45), and the network applies it after `strand_smooth` as a turn of each strand's
# offset about the spine. Tilts all within TILT_STILL (radians; 0.01 deg) are no tilt: stored as [] (the groom as
# before, byte-equal) and not "edited".
TILT_STILL = 1.7453292519943295e-4
# Width and thickness per handle (B7', the user 2026-12-03, "like tilt"): `Lock.widths` / `Lock.thicks`, one
# multiplier a handle of the lock's width / thickness there (1 = as measured, after Lock width x / Lock thickness x),
# interpolated along the lock by the same monotone rule as the tilt (`logic.section_at`). Values all within
# SECTION_STILL of 1 are none: stored as [] (the groom byte-equal) and not "edited". SECTION_RANGE bounds a value.
# The network writes them as the prim arrays ATTR_EDIT_WIDTH / ATTR_EDIT_THICK (factors) and, on the spines of the
# locks that have one, the per point factors ATTR_EDIT_WF / ATTR_EDIT_TF that fit_to_lock and mesh_carry read.
SECTION_STILL = 1e-4
SECTION_RANGE = (0.05, 5.0)
ATTR_EDIT_WIDTH = "edit_width"
ATTR_EDIT_THICK = "edit_thick"
ATTR_EDIT_WF = "edit_wf"
ATTR_EDIT_TF = "edit_tf"
# t225, a measured lock's tip (the user, 2026-12-15): its last handle sets how open the lock's end is, `Lock.tip_width` /
# `tip_depth`: a share of the lock's own width / depth before the tip narrows (0 = the hair meets in a point, 1 = as wide
# as the lock there), None = never set: the card's own tip. A share, not a multiplier: the card's point is ~0 wide, so a
# multiplier opened nothing; not cm: a share follows Lock width x, a copy to another lock and Measure again. "Before
# the tip" = the widest station past TIP_BODY_FROM of the spine. A card whose own tip is under TIP_POINT is a point: a
# share at or under its own leaves it as it is. Own share over TIP_FLAT: no narrowing to read the ease from, a smoothstep.
# Clump holds to the strands' ends by smoothstep(0, TIP_HOLD, share) (`MEASURED_TIP_UNCLUMP` takes the rest back)
TIP_RANGE = (0.0, 2.0)
TIP_BODY_FROM = 0.6
TIP_POINT = 0.1
TIP_FLAT = 0.95
TIP_HOLD = 0.3
# The open part is laid on the lock's frame blurred by this many stations (sigma): Helen hair_base_08's spine turns 53 deg
# in one step at u 0.88, tighter than its opened half width, and 14 of its 157 strands folded back there at share 1
TIP_FRAME_SMOOTH = 3.0
TIP_PER_X2 = 0.5                       # a viewport drag that would double a width adds this share at a tip
ATTR_EDIT_TIP = "edit_tip"             # prim float[2] (width, depth; -1 not set), only while some lock has one
ATTR_TIP_QW, ATTR_TIP_QD, ATTR_TIP_REF, ATTR_TIP_HOLD = "tip_qw", "tip_qd", "tip_ref", "tip_hold"   # tip_profile's
ATTR_TIP_A, ATTR_TIP_B = "tip_a", "tip_b"     # ...and its blurred width and depth axes, a vector a station
# Picks of the Edit points tool (t90 section 3): a change of the picked locks or handles is one undo step, held in
# one hidden parm of the node (B2' builds it; listed in `_KEY_SKIP_PARMS`, so a pick cooks nothing; JSON from
# `points_keys.Picks.to_json`). Enter / Esc (Select <-> Edit) are not steps.
PICKS_PARM = "edit_picks"
UNDO_PICK: dict[str, str] = {
    "locks": "MONO Grooming: Pick locks",
    "handles": "MONO Grooming: Pick handles",
}
# A handle is a disc of HANDLE_PX on screen at UI scale 1 (x Houdini's UI scale: 36 at 1.5), whatever the zoom; its
# picture is its hit area (t90 section 3; the user's "hit area smaller than its picture"). It replaces the
# octahedron of HANDLE_CM (0.4 cm in the world, 3.5-64 px on screen) and the fixed PICK_PX 14 of the first state.
# A drawable's disc `radius` is not in screen px, and Houdini multiplies it by its own UI scale: a radius r draws
# ~1.24 x r x the UI scale px (t91 S3 at UI 1.25: 15.5 drew 24 px; t94 at 1.25: 19.4 drew 30; t96 at 1.5: 23.25 drew
# 43). So the radius is the same at every UI scale, HANDLE_DRAW_RATIO = radius / (px at UI scale 1). Read as "15.5
# draws 24 at scale 1" (S3 ran at 1.25), the discs were drawn 1.24 x the UI scale too big: 43 px over a 36 px hit
# area at 1.5, 19 px under 24 at 1 (t96).
HANDLE_PX = 24.0
HANDLE_CORE_PX = 11.0
HANDLE_DRAW_RATIO = 15.5 * 1.25 / 24.0
# a drawn lock's curve through its handles is sampled this many times a segment (the spike's Q4 fit)
CURVE_SAMPLES = 40

# ---- v0.3 effects stack (docs/plans/grooming_v0_3.md; B1 contract block there; tools/fx/grooming/effects.py) ----
# `groom_data` schema 8 adds `effects` (the stack, bottom = first applied) and `sections` (drawn section outlines).
# Kinds of effect. Two are the lock's own shape, kept in `effects` with fixed ids and never shown as effects (Properties,
# Shape has them): Section shape (pinned at the bottom, Q12; it reads the lock's `section` setting) and Lock tilt (never
# off, carries no influence). Every other effect is one the artist added: a new groom has none (the user, 2026-12-16;
# until schema 19 Clump, Length and Frizz were base effects too, ids 1-3: `stack_migrate`).
EFFECT_KINDS: tuple[str, ...] = ("section", "clump", "tilt", "length", "frizz", "curl", "kink", "bend")
EFFECT_BASE_KINDS: tuple[str, ...] = ("section", "tilt")
EFFECT_ADDABLE: tuple[str, ...] = ("clump", "curl", "kink", "frizz", "length", "bend")   # the Add menu (Q2 A)
EFFECT_BASE_IDS: dict[str, int] = {"tilt": 0, "section": 4}
# Show influence / Color by "Influence: <effect>": hidden until v0.3.1 (the user, 2026-12-04, t113 should fix 1: the
# HDA does not draw it yet, `effect_view` is a stub). The code stays; True brings the toggle, the row menu item and the
# Color by entry back.
SHOW_INFLUENCE = False
EFFECT_BASE_ORDER: tuple[str, ...] = ("section", "tilt")
EFFECT_LABELS: dict[str, str] = {"section": "Section shape", "clump": "Clump", "tilt": "Lock tilt",
                                 "length": "Length", "frizz": "Frizz", "curl": "Curl", "kink": "Kink",
                                 "bend": "Bend"}
EFFECT_SETTING_LINK = "setting:"        # a param "setting:<key>" = the lock's resolved setting <key>
# An effect's painted mask: MaskLayer rows with these kinds and `parent` = the effect's id (plan section 5). Their
# per-point data sits on MASK_PARM like a density mask's; the density code never reads them.
EFFECT_MASK_KINDS: tuple[str, ...] = ("effect_paint", "effect_fill")
EFFECT_RAMP_UNITS: tuple[str, ...] = ("share", "cm")   # u = arc share of the strand, or cm from the root
CLUMP_BLEND_NEW = 0.2     # a Clump the artist adds (the user's pick, 2026-12-16: what every groom's own Clump was); one
                          # stored without a blend still reads 1 (`effects._clean_params`)
EFFECT_CLUMP_LEVELS = (1, 3)
# A clump level's Profile is Hair Clump's Clump Profile ramp (u along the clump from root to tip; 1 = the strand stays
# where it is, 0 = it is drawn all the way to the clump's centre). The HDA drives a fixed number of the ramp's keys
# (unused ones repeat the last key, which Hair Clump reads the same: measured, 2026-12-13), so a profile holds at most
# CLUMP_PROFILE_KEYS keys. No profile = Hair Clump's own default ramp (B-spline, CLUMP_PROFILE_DEFAULT): what every
# Clump gave before the Profile reached the HDA.
CLUMP_PROFILE_KEYS = 8
# the points of Hair Clump's ramp parm the HDA drives: 8 points whose segments are all Monotone Cubic, as Bezier ones
# (`ramp_curve.in_slots`)
CLUMP_PROFILE_SLOTS = 3 * (CLUMP_PROFILE_KEYS - 1) + 1
CLUMP_PROFILE_DEFAULT: tuple[tuple[float, float, str], ...] = (
    (0.0, 1.0, "bspline"), (0.14254385232925415, 0.48605579137802124, "bspline"),
    (0.5679824352264404, 0.11952191591262817, "bspline"), (1.0, 0.0, "bspline"))
EFFECT_SEED_MAX = 2 ** 31 - 1
# The node's Advanced parms that v0.2b read and the base effects now hold (scene units / cycles over the strand, as
# the parms were). `migrate(raw, legacy=...)` takes a scene's own values; these are the HDA's defaults.
LEGACY_EFFECT_PARMS: dict[str, float] = {"clump_size": 0.006, "frizz_amp": 0.004, "frizz_freq": 8.0}
# Curl (S2, plan section 6; Q16 B): a strand the curl reaches gets ceil(length x turns x CURL_POINTS_PER_TURN)
# segments when it has fewer; at most CURL_POINTS_CAP points a strand (a capped strand is reported, never silent).
# The cook targets hold at CURL_TARGET_TURNS_PER_CM on Helen: at most CURL_TARGET_COOK_X x v0.2b's cook and
# CURL_TARGET_POINTS_X x its points; denser curls are measured and recorded with their cost, not refused.
CURL_POINTS_PER_TURN = 16
CURL_POINTS_CAP = 400
CURL_TARGET_TURNS_PER_CM = 0.16
CURL_TARGET_POINTS_X = 3.0
CURL_TARGET_COOK_X = 2.0
# Kink (S2): the amplitude the artist sets is the per-strand p95 offset: Houdini's noise() reaches ~0.46 of its range
# at p95, so the noise is scaled by KINK_NOISE_GAIN. Its frequency is limited to the strand's points by default (Guide
# Process Frizz's Limit Frequency): at most 1 / (KINK_POINTS_PER_PERIOD x segment length), which is the plan's
# "today's 0.74 cm segments carry up to ~0.5 per cm". grooming-check judges the frequency only where a noise period
# has KINK_JUDGED_POINTS points or more.
KINK_NOISE_GAIN = 2.18
KINK_POINTS_PER_PERIOD = 2.7
KINK_JUDGED_POINTS = 4
# Clump levels (S2): a level under this x the strand spacing (1 / sqrt(density)) is mostly single strands: the panel
# warns (Helen at 150 / cm2: 0.33 cm)
CLUMP_LEVEL_MIN_SPACINGS = 4.0
# Section shape (S4, Q10-Q15). A shape is a closed outline in the unit box [-1, 1]^2, star-shaped from its centre
# (Q11), held as its polar radius at SECTION_RAYS equal angles (S4's VEX used 128). SECTION_AUTO = today's section
# (the card for a mesh lock, the drawn lock's box fill): the built-in setting, so a migrated scene is unchanged.
SECTION_RAYS = 128
# the made mesh's ring of a reshaped or measured lock (2026-12-17, the user: "Giam luoi"): at most SECTION_RING_MAX of
# those rays (a measured lock's many outlines together asked for 89-126: 5,858 faces on hair_base_06). Its corners then
# lean out by SECTION_RING_LEAN of what would hold every point left out, less where the ring would grow longer than the
# lock's others (effects_net._ring_lean): 0.65 leaves as much hair outside the mesh as all 128 rays do (Helen 11.9 %,
# Goat 9.4 %; 0.5: 12.1 / 9.6; no lean: 12.7 / 10.1)
SECTION_RING_MAX = 24
SECTION_RING_LEAN = 0.65
SECTION_PRESETS: tuple[str, ...] = ("ellipse", "box", "diamond", "star")
SECTION_AUTO = "auto"
SECTION_REF = "section:"               # a key's shape "section:<id>" = a drawn outline in `groom_data.sections`
SECTION_POINTS_RANGE = (8, 64)          # points of a drawn outline
SECTION_KEYS_MAX = 16                  # shape keys along a lock
SECTION_ASPECT_RANGE = (0.05, 10.0)    # a key's thickness / width; absent = the lock's own
SECTION_BOX_ROUNDNESS = 0.2            # first values of the presets (S4's)
SECTION_STAR_POINTS = 5
SECTION_STAR_POINTS_RANGE = (3, 12)
SECTION_STAR_INNER = 0.45
SECTION_STAR_INNER_RANGE = (0.05, 0.95)
UNDO_EFFECT: dict[str, str] = {
    "add": "MONO Grooming: Add effect",
    "remove": "MONO Grooming: Delete effect",
    "move": "MONO Grooming: Move effect",
    "copy": "MONO Grooming: Copy effect",
    "toggle": "MONO Grooming: Effect on / off",
    "rename": "MONO Grooming: Rename effect",
    "set": "MONO Grooming: Effect settings",
    "mask": "MONO Grooming: Effect mask",
    "section": "MONO Grooming: Section shape",
    "outline": "MONO Grooming: Drawn section",
}

# ---- Measured (v0.3.x, from v0.4 W1a; docs/plans/grooming_v0_4.md, blocks "W1a model contract" and W1) ----
# Measured conversion (plan 5.1): a mesh lock's card measured once into the lock (`model.Measured`). Its outline is
# the polar radius at MEASURED_ANGLES equal angles about its section centre (`centre`, schema 11; the spine before), in
# the half width x half depth box (1 = the box's edge on the width / depth axis), angle 0 along the width axis, counter-clockwise towards tangent x axis.
SECTION_MEASURED = "measured"          # a shape key's shape: the lock's own measured outline at that place
MEASURED_ANGLES = 32
MEASURED_R_MIN = 0.05                  # an outline radius is kept within these (a sector with no sample interpolated)
MEASURED_R_MAX = 4.0
# v0.4 W1 round 2: the stations a measured lock's section keys keep (effects_net.measured_tables): a station whose
# outline is within this of the line between the kept stations either side (largest radius off, 1 = the half box) is
# left out, so a lock whose card keeps its shape carries a few keys, not one a station
MEASURED_KEY_TOL = 0.01
# v0.4 W1 round 3: a measured outline and centre are smoothed along the lock's stations (Gaussian, this sigma in
# stations; the outline as R^2, an area). Helen's cards give ~80 samples a station at measure_samples 4000: alone the
# outline moved ~20 % station to station and Section's area map zigzagged the strands (stack kink 109 deg); sigma 3
# cleared that and section_outside (round 2's diagnostic, t136 qc_sm3)
MEASURED_SMOOTH_STATIONS = 3.0
# v0.4 W1 (2026-12-08, the user's pick for pointed mesh-lock tips, v0.3 note 19): the record runs on past the spine's
# tip end to the mesh's own point (`logic.measured_tip`): Helen's spines stop 0.4-1.6 cm short of it, where the card is
# still wide, so the hair stopped on a flat line. The point = this percentile of the samples' reach past the end;
# no extension when fewer samples than MIN lie past the end or the reach is under SHARE of a station's spacing
MEASURED_TIP_PCT = 99.0
MEASURED_TIP_MIN_SAMPLES = 8
MEASURED_TIP_MIN_SHARE = 0.25
MEASURED_TIP_MAX_SHARE = 0.2           # a run-on is at most this share of the spine's length (a curled cap's far side
                                       # lies past its end too; only samples nearest the last station count)
MEASURED_TIP_STATIONS_MIN = 3
MEASURED_TIP_SCALE = (0.5, 4.0)       # the last station's recorded width over its samples' extent, kept within
                                       # this (hair_base_03: 2.2)
# t202 (edge fill, 2026-12-13): Clump keeps the lock's outline. hairclump pulls each strand to its clump's centre, and a
# clump at the lock's edge has its centre inside it (Helen hair_base_17: hair 0.91 of its mesh before Clump, 0.81 after).
# After the clump levels, per stretch of the lock (CLUMP_EDGE_BANDS of u) and per direction about the section box's centre
# (CLUMP_EDGE_SECTORS, box units) the clumped offsets are scaled along their own direction by the hair's farthest reach
# before Clump over after it, at most CLUMP_EDGE_MAX (per axis, a lens filled out to its box's corners).
# Clump's scale never takes the hair past the lock's section box (the made mesh's: lock_width / the mesh's extents), so a
# tip that was wider than its mesh before Clump stays as Clump left it.
CLUMP_EDGE_BANDS = 16
CLUMP_EDGE_MAX = 1.5
CLUMP_EDGE_SECTORS = 8                 # directions about the section box's centre (t202)
CLUMP_EDGE_ROOT_FADE = 0.1             # the restore eases in over this share of a strand after its root fan
# The outer strand of each root_spread strip (and the outer ring of each Section sector) sits on the lock's edge, the
# others keep their even places: a strip of m strands at (r + 0.5) / m left its outer strand 1 / m of the half width
# inside (hair_base_17, m 12: 0.917). Eased in by the strip's size, smoothstep(EDGE_RANK_M[0], EDGE_RANK_M[1], m): a
# fringe lock of 8-15 strands (m 3-4) with every outer strand on the edge read 1.45 x its mesh width by mass. (3, 8) left
# hair_bang_01 / 11 (22-24 strands) at edge reach 0.87; (2, 6): Helen's lowest 0.905, widest tenth 1.16 (t202).
EDGE_RANK_M = (2.0, 6.0)
ROOT_ORDER = True                      # t202: root_spread hands the strips' places out in the roots' order across the whole lock
TIP_GATHER = 0.85                      # t202: strand_smooth eases a strand's offset from the spine to this share of itself...
TIP_GATHER_FROM = 0.94                 # ... from this u to the tip (Helen / Goat fresh tip_end_wide with root order)
# t202: Section's outer ring on a measured / drawn lock with the strip ranks (SECTION_BLUE_NOISE off), as a share of
# the shape's radius (1.0 put a star's hair outside its made mesh)
EDGE_RHO = 0.97
# t202: both edge pushes (Section's ring scale, fx_clump_edge) ease out over this stretch of u towards the tip: the lock
# narrows there, and Helen measured hair_back_04 read 0.305 outside its mesh at 0.8-0.9 (limit 0.30)
EDGE_TIP_FADE = (0.7, 0.85)
# t202 blue noise (the user's ask 2026-12-13): Section lays a measured / drawn lock's strands on a sunflower (Vogel)
# spiral, as even as blue noise (hair_base_17: nearest-gap CV 0.62-0.66 -> 0.16-0.19), its outer slots at
# BLUE_EDGE_RHO of the shape, the same all along the lock. Off: the strip ranks with EDGE_RHO and the tip fade. A spiral
# eased inwards to 0.92 by the tip left hair_back_05's outer cells bare (bare over even 0.12, limit 0.05)
SECTION_BLUE_NOISE = True
BLUE_EDGE_RHO = 1.0
BLUE_ROOT_RHO = 0.92                   # ... from this share of it by the root (Goat measured width_bulge)
BLUE_ROOT_FADE = (0.1, 0.2)            # ... to all of it over this stretch of u
MEASURED_TIP_UNCLUMP = 0.1             # a measured lock's strands leave Hair Clump over its last share (they
                                       # meet at the card's point; clumped they ended 0.2-1.9 cm round it)
MEASURED_TIP_WIDTH_MIN = 0.02          # the point's width and depth, a share of the last spine station's
# t164 (the user via 077, 2026-12-09: "the original mesh is already pointed, but Measure does not see it"): over the
# last MEASURED_SLICE_SHARE of the record (by arc, from the tip) each station's section is the card's own cut by the
# station's plane (`logic.measured_sliced`), not the samples nearest it: a station took every sample within half a
# spacing (~1.5 cm on Helen's 77 cm locks), so where the card narrows to its point the last spine station read the
# wide part, 1.5-2.2 x the card (hair_back_11 3.10 cm where its card is 1.45), and the run-on pinched the rest into a
# point. The first MEASURED_SLICE_BLEND of that span blends from the samples' outline into the cuts. The stations
# stay where they are: added ones (denser where the width changes fast) or ones moved onto the cut's middle bent the
# strands (the HDA reads a spine by point index, the outline by arc; tail corners p95 39 -> 62-125 deg on Helen).
MEASURED_SLICE_SHARE = 0.4
MEASURED_SLICE_BLEND = 0.1
# t165 (the user, 2026-12-09: "để 2 cách, mặc định đọc theo loop"): Measure has two methods. Loop (default) reads a card
# that is a clean quad strip or tube by its own edge loops across it (`logic.card_rings`, `logic.loop_record`): each
# section is a loop's (width, depth, twist, outline, centre), the tip the card's own vertex past the last loop, and the
# stations are spaced evenly along the arc (the HDA reads a spine by point index, the outline by arc). Sample is the
# method before (bands, measure_samples, sliced tip); a card that is not a clean loop strip falls back to it by itself
# and the record says why (`Measured.note`). The pick is the artist's (panel prefs `measure_method`, File > Measure by).
MEASURE_LOOP = "loop"
MEASURE_SAMPLE = "sample"
MEASURE_METHODS = (MEASURE_LOOP, MEASURE_SAMPLE)
MEASURE_DEFAULT = MEASURE_LOOP
MEASURE_LABELS = {MEASURE_LOOP: "Edge loops", MEASURE_SAMPLE: "Samples"}
MEASURED_LOOP_MIN = 4                  # fewer loops across the card than this: not a loop strip
MEASURED_LOOP_COVER = 0.5              # the loops' strip must hold at least this share of the card's faces
MEASURED_LOOP_ACROSS_COS = 0.5         # a loop is across the lock when its plane's normal is within 60 deg of the lock
MEASURED_LOOP_ACROSS_SHARE = 0.9       # ... for at least this share of the loops (the end ones may lean)
MEASURED_LOOP_SMOOTH = 1.0             # a loop record's outline and centre smoothed along the stations (sigma, stations)
# A loop's direction along the lock is read to a neighbour at least this share of a station step away: the loops at a
# root cap lie 0.01-0.04 cm apart (hair_back_17's section was read 64 deg off the lock). Longer reads a bent card's
# loops flatter (0.125: two of Helen's 60 cards 6 % farther from their mesh)
MEASURED_CHAIN_REACH = 0.0625
# The width axis turns at most so fast that a section's edge runs this much sideways per unit of length (tan ~27 deg,
# at the section's spread about its centre). Lower spreads a real turn farther: 0.3 took hair_back_04 / 20's section
# 12-14 % farther from the card (p95), 0.5 leaves it within 3 %
MEASURED_AXIS_SHEAR = 0.5
# A blunt card end (short past its last loop): the tip's half-width falls at most this much per unit of length
# (tan ~27 deg). hair_back_11 (5 cm wide, 0.9 cm past its last loop) narrowed to a point there and its strands
# kinked: 426 strands over 60 deg with Sample, 1,295 with a point. Read only by a Loop record without rails (round 1's
# path): round 2's 0.84 there turned the Goat's hair_neck_20 0 -> 433 (t165 round 3)
MEASURED_LOOP_TIP_SLOPE = 0.5
# t165 round 2 (the user's drawing of hair_back_08): over this last share of a loop record a section is the card's
# own cut by the station's plane, when that cut is no wider than MEASURED_LOOP_CUT_WIDER x the loops' section there
MEASURED_LOOP_CUT_SHARE = 0.4
MEASURED_LOOP_CUT_WIDER = 1.15
# ... and only where the loops lean this far (deg) from square to the lock, or past the last loop: on cards whose
# loops stand square (the Goat's, 29 loops) a cut through the faceted card was noisier than the loops (hair_top_04
# 2 -> 1,790 strands over 60 deg)
MEASURED_LOOP_CUT_LEAN = 15.0
# t165 round 3 (the user, 2026-12-09: "Làm vào HDA"): a Loop record of a clean strip also keeps the card's RAILS, its
# lengthwise edges followed loop to loop and on through the tip cap to the card's end edge (`logic.card_rails`); a
# strand then runs between its two neighbouring rails to where they end (`logic.rail_record`, the HDA's rail path).
# Each rail is kept at MEASURED_RAIL_SAMPLES places (the loops evenly, the cap past the last loop by MEASURED_RAIL_CAP
# of them, by its own arc), at most MEASURED_RAILS_MAX rails (every other one past that)
MEASURED_RAIL_SAMPLES = 32
MEASURED_RAIL_CAP = 8
MEASURED_RAILS_MAX = 64
MEASURED_RAIL_TURN = 60.0               # deg: a rail's run past the last loop stops where it turns this much
MEASURED_RAIL_STRAND_TURN = 45.0        # deg: a card whose rail strands would turn more keeps the spine's path
MEASURED_RAIL_TRACK = 2                 # spine segments a rail's next place may look back (`logic.rail_record`)
# t245 (the user, 2026-12-17: the made mesh's tail against the card's): a card whose rails end MEASURED_TIP_SLANT station
# steps apart or more ends on a slant, and its lock follows the rails over its last stations (`logic.tip_rings`): from the
# last one where the shortest rail has MEASURED_TIP_KEEP of what the longest has left, never before MEASURED_TIP_FROM
MEASURED_TIP_SLANT = 1.0
MEASURED_TIP_END = 0.4                  # ... and that end at least this share of the lock's widest across (Goat: a pointed
                                        # lock's 0.02-0.33, a slanted end's 0.44 and up; a pointed one keeps its sections)
MEASURED_TIP_KEEP = 0.5
MEASURED_TIP_RINGS = 8                 # the fewest of those rings
MEASURED_TIP_FROM = 0.5
MEASURED_TIP_FOLD = 0.35                # ... and never after a bend where a side of the square sections runs on by less than this
                                        # share of the spine's step: under 0 they go through each other (Goat hair_neck_21
                                        # -0.44; Helen's slanted locks 0.3 and up)
MEASURED_TIP_PLACES = 64               # places round each of those rings
MEASURED_TIP_EASE = 0.06               # ... spread evenly towards the end edge within this share of a ring
UNDO_MEASURE ="MONO Grooming: Measure locks"
UNDO_MEASURE_AGAIN = "MONO Grooming: Measure again from the mesh"

# ---- v0.4 W1a (docs/plans/grooming_v0_4.md, block "W1a model contract"; schema 18) ----
# A lock's motion in a shot (plan 5.6, P11 (a)): follow the rig mesh (default) or a Houdini hair sim of its guide
MOTION_RIG_MESH = "rig_mesh"
MOTION_HOUDINI_SIM = "houdini_sim"
# Modelled mesh (the user's ask, 2026-12-14; `modelled.py`): the lock follows its ORIGINAL animated card piece in input 2
# (v0.2b's piece deform) with W5's root zone on the scalp, while the other locks follow their tubes. Stored by name, so
# the menu's order is free; an older build refuses the value (model._motion, NewerRecord)
MOTION_MODELLED_MESH = "modelled_mesh"
MOTIONS: tuple[str, ...] = (MOTION_RIG_MESH, MOTION_MODELLED_MESH, MOTION_HOUDINI_SIM)
# The hair rig's frozen record (plan 5.3, P2 (a): the last publish's `_grooming/rig_map.json` is the truth, the scene
# keeps a copy). Joints per lock: one per RIG_JOINT_SPACING_CM of its length, RIG_JOINTS_MIN..MAX, frozen at the first
# publish. Rig mesh resolution (P9 (a)): RIG_SIDES x RIG_RINGS, frozen per lock. Side (P8, the user's pick 2026-12-14:
# "Tip 6 cm"): the TIP's x against the scalp's centre plane, a centre band RIG_SIDE_BAND_CM wide in all (+-half of it
# reads centre). The root could not tell: Helen's fringe and crown locks all start at one parting point and fan out
RIG_JOINT_SPACING_CM = 8.0
RIG_JOINTS_MIN = 4
RIG_JOINTS_MAX = 12
RIG_RINGS = 24
RIG_SIDES = 8
RIG_SIDE_BAND_CM = 6.0
RIG_SIDES_NAMES: tuple[str, ...] = ("l", "r", "x")
RIG_BONE_PREFIX = "hair_"
RIG_ROOT_BONE = "c_hair_root.x"

# t169f: a Mesh display edit leaves the Root area split to catch up (grooming_adapter.split_pending): the hidden parm,
# and how long the panel waits quiet before it catches up by itself
SPLIT_PENDING_PARM = "split_pending"
SPLIT_CATCH_UP_MS = 1000
