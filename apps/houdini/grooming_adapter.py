"""
Houdini side of MONO Grooming: the only place that touches `hou` for the tool.

The panel's controller talks to this module only (spec: docs/plans/grooming_v0_1.md, "Adapter API").
Every public function runs on Houdini's main thread. The helpers marked "pure" take plain data and
are tested without Houdini (tests/test_grooming_adapter.py). The HDA network itself is built by
tools/fx/grooming/build_hda.py; its two Python SOPs call `cook_assign` and `cook_frozen_regions`.
"""

from __future__ import annotations

import datetime as _dt
import getpass
import hashlib
import itertools
import json
import math
import os
import re
import sys
import uuid
from collections import OrderedDict
from dataclasses import replace
from typing import Any, Iterable, Sequence

try:
    import hou
except ImportError:
    hou = None  # type: ignore[assignment]

from apps.houdini import grooming_fx, grooming_masks, grooming_scalp, grooming_store
from apps.houdini.grooming_scalp import (  # noqa: F401  (v0.3 W2C, notes 33 / 36 / 37: the panel's Scalp grid)
    fit_to_new_scalp, grid_info, scalp_change, set_grid)
from apps.houdini.grooming_masks import (  # noqa: F401  (the adapter API's mask functions; the HDA's mask_read)
    brush, cook_mask_read, import_masks, mask_add, mask_clear, mask_cover, mask_fill, mask_invert,
    mask_move, mask_problem,
    mask_rebake, mask_remove, mask_set, mask_stroke, mask_values, masks_from_publish, paint_enter, paint_exit,
    paint_layer, set_brush,
)
from apps.houdini.grooming_effects import (  # noqa: F401  (v0.3 B3: the panel's effects_* functions)
    effects_add, effects_copy, effects_put, effects_rehome, effects_step, effects_mask_add, effects_mask_move,
    effects_move, effects_network, effects_outline_add,
    effects_outline_remove, effects_outline_set, effects_remove, effects_section, effects_set, effects_solo,
    effects_solo_ids, effects_view, effects_view_id,
)
from apps.houdini.grooming_rig import (  # noqa: F401  (v0.4 W3: the hair rig's panel commands)
    adopt_rig, bones_shown, joint_near, rename_bones, rename_check, set_bones_overlay)
from apps.houdini.grooming_rig import review as rig_review  # noqa: F401
from apps.houdini.grooming_rig import auto_sides as rig_auto_sides  # noqa: F401  (P8: the Side row's Auto)
from apps.houdini.grooming_shells import (  # noqa: F401  (hair shells: the panel's and the Shell tool's writes)
    add_cap, add_sheet, delete_shell, duplicate_shell, make_symmetric, mirror_shell, rename_shell, set_cap, set_loft,
    set_mirror, set_part_stroke, set_sheet_length, shell_lock_ids, shell_mesh, shells_of,
)
from apps.houdini.grooming_shot import shot_status  # noqa: F401  (v0.4 W5: the shot from the animated rig mesh)
from tools.fx.grooming import config, limits, logic, model, ramp_curve, shade_ramp, shot_files, strand_width, usd_paths
from tools.fx.grooming import card_draw, lock_curve
from tools.fx.grooming.logic import DetectReport, LockInfo, MeshPiece, PublishResult


def _houdini_curve(keys):
    """A ramp's value at a position by hou.Ramp itself (`ramp_curve.use_houdini`): the curve the panel draws and the
    strands read is Houdini's."""
    basis = {"constant": hou.rampBasis.Constant, "linear": hou.rampBasis.Linear,
             "catmull-rom": hou.rampBasis.CatmullRom, "monotonecubic": hou.rampBasis.MonotoneCubic,
             "bezier": hou.rampBasis.Bezier, "bspline": hou.rampBasis.BSpline, "hermite": hou.rampBasis.Hermite}
    # in float32 as hou.Ramp keeps them: it compares what it is given with what it kept, and 0.4 twice came out swapped
    return hou.Ramp([basis[ramp_curve.basis_of(k)] for k in keys], [ramp_curve.f32(k[0]) for k in keys],
                    [k[1] for k in keys]).lookup


if isinstance(getattr(hou, "Ramp", None), type):     # Houdini's own, not a test's stand-in
    ramp_curve.use_houdini(_houdini_curve)

# Color by Root area ("root_area" in the code) is drawn by this adapter (`set_display(node, mode, "root_area")`): the
# panel offers it only while this is true (lead 077's contract with W3; the same as `config.ROOT_AREA_VIEW`).
ROOT_AREA_VIEW = config.ROOT_AREA_VIEW

# Internal nodes of the HDA the adapter reads (names fixed by build_hda.py).
NODE_SPINES_RAW = "SPINES_RAW"       # one spine per hair-mesh piece, measured, no lock ids yet
NODE_SPINES_LOCKS = "SPINES_LOCKS"   # spines with lock_id / name / group and resolved settings
NODE_SPINES = "SPINES"               # spines after settings (width_mult, twist_add ...), the edit and drawn locks
NODE_SPINES_MEASURED = "SPINES_MEASURED"   # v0.2b: spines after Root to skin, before the edit (handles are on them)
NODE_MESH_CARRIED = "MESH_CARRIED"   # v0.2b: the hair mesh with each edited lock's piece on its edited spine
NODE_MADE_MESH = "MADE_MESH"         # B7' item 14: every lock's mesh made from its spine and section (display, output 2)
NODE_ANIM_SCALP = "ANIM_SCALP"       # v0.2b: the animated scalp (input 4) with detail deform_ok / point counts
ATTR_DRAWN = "drawn"                 # v0.2b: prim attribute on spines, 1 for a lock drawn on the skin
ROOT_SAME_CM = config.ROOT_SAME_CM  # a handle given within this of where the root is now: the root did not move
NODE_SCALP_FINE = "SCALP_FINE"       # scalp after the bilinear subdivision used for regions
NODE_SCALP_REGIONS = "SCALP_REGIONS" # scalp prims with lock_owners (shared when stacked), share, density, area_cm2
ATTR_OWNER_DIST = "owner_dist"
ATTR_LOCK_OWNERS = "lock_owners"     # int array: every lock growing hair on a scalp prim
ATTR_OWNER_WEIGHT = "owner_weight"   # float array per frozen point: its owners' weights where they divide the density
ATTR_OWNER_DIV = "owner_div"         # float array per frozen point: what each owner's density is divided by (v0.4 Root area)
                                     # unevenly (Root area: Strength x mask; note 49 Overlap before it), [] = evenly
ATTR_REGION_TOKEN = "region_token"   # detail string on the frozen split: which split this session's note 30 cache is of
NODE_OVAL_COUNT = "oval_count"        # spines with oval_cm2: the skin a lock held to its root oval grows on (lock_infos)
NODE_HAIR = "HAIR"                   # strands at the current density (preview or full)
NODE_PUBLISH_USD = "PUBLISH_USD"     # usdexport SOP fed by the rest groom
NODE_GROOM_REST = "GROOM_REST"       # output 1 "Groom" before the shot deform: every lock, full, contract attribs
NODE_GROOM = "GROOM"                 # output 1 "Groom"

NODE_REGION_MESH = "region_mesh"     # per SCALP_FINE prim: distance to each lock's hair mesh (Update regions)
PARM_REGION_MESH_IDS = "region_mesh_ids"   # hidden: the locks region_mesh measures ("" every lock), undo off
ATTR_ROOT_AREA_RULE = "root_area_rule"     # detail on the frozen regions: the rule they were split by
ATTR_WHORL_LOCKS = "whorl_locks"     # detail on the frozen regions: locks that start at a whorl
ATTR_WHORL_CENTRES = "whorl_centres" # ... and their whorl's centre (3 floats each)
PARM_REGIONS = "regions"             # hidden geometry data parm: the frozen region split
PARM_DISPLAY = "display_mode"
PARM_COLOR_BY = "color_by"
PARM_PREVIEW = "preview_fraction"
PARM_PUBLISH_PATH = "publish_path"   # hidden, read by PUBLISH_USD
PARM_PUBLISH_MESH_PATH = "publish_mesh_path"   # hidden, read by PUBLISH_MESH_USD (B7': output 2 "Mesh")
NODE_PUBLISH_MESH_USD = "PUBLISH_MESH_USD"
PARM_PUBLISH_VERSION = "publish_version"
PARM_ISOLATE = "isolate_ids"         # hidden: locks shown alone ("" = none); display only, never undone
PARM_DRAG_PREVIEW = "preview_ids"    # hidden: locks a slider is dragging, grown light; display only
PARM_STRANDS = "strand_ids"          # hidden: locks drawn as strands, not packed ("all": every lock)
STRANDS_ALL = "all"                  # set_strands(node, STRANDS_ALL): the whole groom as strands
PARM_CARRIED = "carry_ids"           # hidden: locks whose hair a drag draws itself (not drawn by the node)
PARM_FOCUS = "focus_ids"             # hidden: the panel's selection; the other locks are drawn see-through
PARM_DRAG_FACTOR = "drag_factor"     # hidden: strand fraction of the locks a slider drags (1 = real count)
PARM_XRAY = "xray_opacity"           # hidden: alpha per strand of the locks out of focus (the panel's X-ray)
PARM_COOK_ALL = "cook_all"           # hidden: 1 while publishing: every lock, hidden or isolated out
PARM_DISPLAY_EFF = "display_eff"     # hidden expression: the mode drawn (Display, or While playing)
PARM_PLAYING = "playing"             # hidden: 1 while the timeline plays (playbar callback, undo off)

# Parms whose value never reaches the per-lock hair cook (display, publish, deform, what the geometry
# already carries): left out of the cache key, so changing them recooks no lock.
_KEY_SKIP_PARMS = {"mesh_sides", "mesh_modelled", config.DATA_PARM, config.MEASURED_PARM, PARM_REGIONS, config.MASK_PARM, config.UNDO_CACHE_PARM, config.UNDO_DEFORM_PARM, PARM_DISPLAY, PARM_COLOR_BY, PARM_PREVIEW, "preview_max",
                   PARM_PUBLISH_PATH, PARM_PUBLISH_MESH_PATH, "publish_rig_fbx_path", "cache_path", PARM_PUBLISH_VERSION, PARM_ISOLATE, PARM_DRAG_PREVIEW, PARM_STRANDS,
                   PARM_FOCUS, PARM_CARRIED, PARM_DRAG_FACTOR, PARM_COOK_ALL, PARM_XRAY, config.OTHERS_PARM, config.EDIT_XRAY_PARM,
                   "shot_deform", "deform_active", "anim_wired",   # per lock: do_capture; deform_radius stays
                   PARM_DISPLAY_EFF, PARM_PLAYING, "play_display", config.SPLIT_PENDING_PARM,
                   "rest_frame", "detect", "split_regions", "publish", "scalp_wired",
                   config.PICKS_PARM,   # the Edit points picks: a pick is an undo step and cooks nothing
                   "fx_solo"}           # v0.3: soloed effects (a view state): reach a lock through what runs (fx_key)
# Quick shade (t166): drawn after the cache, so neither its on / off nor its look regrows a lock (a colour parm's
# components are named shade_colorr / g / b)
_SHADE_PARMS = {config.SHADE_PARM, config.SHADE_OVERLAY_PARM} | {
    n + c for n, v in config.SHADE_LOOK.items() for c in (("r", "g", "b") if isinstance(v[1], tuple) else ("",))} | {
    config.shade_set_parm(k, n) for n in range(1, config.SHADE_SETS) for k in config.SHADE_MATERIAL_KEYS} | {
    config.SHADE_RAMP_PARM}   # t177, t191
_KEY_SKIP_PARMS |= _SHADE_PARMS
# Spine prim attributes the hair loop does not read (display, filters, cache bookkeeping).
_KEY_SKIP_ATTRIBS = {config.ATTR_NAME,          # t247: a rename regrows nothing (`_stamp_names` writes it)
                     "visible", "shown", "grows", "lock_cd", "group_cd", "whorl_cd", "shade_cd", "shade_set",
                     *config.SHADE_COLOR_KEYS, config.SHADE_RAMP_KEY, "lock_match", "cached", "cache_key",
                     "cache_mode", "disp", "row_display",   # a lock's display reaches its key as its factor
                     "mask_set", "mask_add_n",              # its layers reach it as the digest of their cover
                     "auto_key", "auto_cached",
                     config.ATTR_EDIT_TILT,                 # in the key only when not empty (cook_lock_keys)
                     config.ATTR_EDIT_WIDTH, config.ATTR_EDIT_THICK,    # B7': the same
                     config.ATTR_EDIT_SHARE,                # note 28: the same (it exists on every spine once one
                                                            # lock has uneven handles)
                     config.ATTR_EDIT_TIP, config.ATTR_TIP_QW, config.ATTR_TIP_QD, config.ATTR_TIP_REF,
                     config.ATTR_TIP_HOLD, config.ATTR_TIP_A, config.ATTR_TIP_B,   # t225: the same (what tip_profile makes of edit_tip)
                     "take_ex",                             # t168: in the key only when not empty (cook_lock_keys)
                     "oval_only", "oval_c", "oval_a", "oval_b", "oval_sa", "oval_sb", "oval_ctx", "oval_bare",   # v0.4: in the key
                                                            # only for a lock of oval_only 1 (cook_lock_keys)
                     "mesh_piece",                          # v0.4 W1: a measured lock's piece, read by no step
                                                            # of the loop (-1 with input 1 unwired)
                     config.ATTR_STRAND_RAMP, config.ATTR_STRAND_RAMP_N,    # a lock's Thickness ramp: the same
                     "measured", "rail_d", "rail_n", "tipr_d", "tipr_n",    # t200 OL21: in the key only for a lock with a record
                                                            # (cook_lock_keys)
                     *grooming_fx.KEY_SKIP_ATTRIBS}         # v0.3: the stack reaches the key as `fx_key`
# Spine point attributes left out of a lock's key: B7''s width / thickness factors (edit_section) follow from the
# prim arrays above, which are in the key when not empty; the factors exist on every spine once one lock has some,
# and reading them would recook every lock the first time a handle gets a width
_KEY_SKIP_POINT_ATTRIBS = {config.ATTR_EDIT_WF, config.ATTR_EDIT_TF}
# t200 OL21: a measured lock's section centre (inject_measured): on every spine once one lock is measured, 0 (-0 on a
# flipped root) where a lock has no record; in a lock's key only when not all 0, with its prim record (cook_lock_keys)
_KEY_MEASURED_POINT_ATTRIBS = ("meas_cx", "meas_cy")
# t169 round 2: what the loop's automatic-root steps read of a lock (the For-Each's begin prim and its points), the
# whole of a lock's `auto_key` beside the node's parms, its region, its mesh piece, its factor, capture and drag:
# region_cut, region_frame, region_join, region_start, region_density, hairgen (its expressions) and root_pick
# (`tests/test_grooming_edit_speed.py` reads their VEX and expressions and fails on a read not listed here). A twist
# off the root, an fx setting, a section past what the strand count reads keep the lock's automatic roots.
AUTO_PRIM_ATTRIBS = ("density", "fp_axis", "fp_d", "fp_w", "group", "join_limit", "lock_id", "lock_len", "measured",
                     "piece", "root", "root_flip", "whorl", "whorl_c")
# with oval_only on; oval_ctx (whorl_tag) stands for what region_frame reads round the oval beyond the lock's own prims:
# the split's owners there and its Exclusive locks (t169e, the lead's review: without it a neighbour turned Exclusive
# loaded the lock's old roots)
AUTO_OVAL_ATTRIBS = ("oval_only", "oval_c", "oval_a", "oval_b", "oval_sa", "oval_sb", "oval_ctx", "oval_bare")
AUTO_POINT_ATTRIBS = ("P", "lock_width", "lock_thick")
AUTO_KEY_VERSION = "auto-3"
_CACHE_ATTR = "_mono_grooming_hair_cache"
_PLAYBAR_ATTR = "_mono_grooming_playbar_callback"
MERGED_LOCK = -1                     # LockCache slot of a whole merge (hair_cache / groom_cache), not a lock
MERGED_MODE = "merged:"
CACHE_NET_VERSION = "partial-1-root-spread-8-mask-23-spine-2-tip-b7-fx-9-depth-1-oval-6-measured-1-edge-4-sec-relax-3-tip-open-1-strand-3"      # bump when the per-lock network changes what it makes

DEFAULT_GROUP = "main"
UNDO_PREFIX = "MONO Grooming: "

_GROUP_PALETTE = (
    (0.90, 0.45, 0.30), (0.30, 0.62, 0.90), (0.45, 0.80, 0.40), (0.85, 0.70, 0.25),
    (0.70, 0.45, 0.85), (0.30, 0.80, 0.75), (0.90, 0.40, 0.60), (0.60, 0.60, 0.60),
)
UNDETECTED_COLOR = (0.25, 0.25, 0.25)


# ---------------------------------------------------------------------------
# Pure helpers (no hou)
# ---------------------------------------------------------------------------

def lock_color(lock_id: int) -> tuple[float, float, float]:
    """Display colour of a lock (logic.lock_color, the panel's colour too); grey before Detect."""
    if lock_id < 0:
        return UNDETECTED_COLOR
    return logic.lock_color(lock_id)


def group_color(index: int) -> tuple[float, float, float]:
    return _GROUP_PALETTE[index % len(_GROUP_PALETTE)]


def group_id_from_mesh_name(name: str) -> str:
    """"Geo_HairBang" -> "hair_bang"; "" -> DEFAULT_GROUP. A mesh name shared by several pieces is a
    region of the groom (Helen's Geo_HairBang, Geo_HairBack), so it gives the group, not the lock name."""
    base = re.sub(r"^(geo|msh|mesh)_", "", (name or "").strip().split("/")[-1], flags=re.IGNORECASE)
    base = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", base)
    base = re.sub(r"[^0-9a-zA-Z]+", "_", base).strip("_").lower()
    return base or DEFAULT_GROUP


def unique_names(mesh_names: Sequence[str]) -> list[str]:
    """Per piece: its mesh name when no other piece has it (then it names the lock), else ""."""
    counts: dict[str, int] = {}
    for n in mesh_names:
        counts[n] = counts.get(n, 0) + 1
    return [n if n and counts[n] == 1 else "" for n in mesh_names]


def asset_from_scene(scene_name: str) -> str:
    """"char_Helen_grooming_v007.hiplc" -> "char_Helen"; a name without "_grooming" loses its _vNNN."""
    base = os.path.splitext(os.path.basename(scene_name or ""))[0]
    m = re.match(r"^(.*?)_grooming(?:$|[._])", base, flags=re.IGNORECASE)
    if m and m.group(1):
        return m.group(1)
    return re.sub(r"[._]v\d+$", "", base, flags=re.IGNORECASE) or "asset"


def preview_factor(expected_strands: float, fraction: float = config.PREVIEW_FRACTION,
                   max_strands: int = config.PREVIEW_MAX_STRANDS) -> float:
    """Density factor for "hair_preview": `fraction` of the strands, at most `max_strands` of them.

    Capped factors snap down to a step of PREVIEW_FACTOR_STEP (0.8^k), the same as the HDA's PREVIEW:
    the factor is part of every lock's cache key, and an exact cap / total moved with any density edit
    and recooked every lock."""
    f = max(0.0, min(1.0, float(fraction)))
    if expected_strands > 0 and expected_strands * f > max_strands:
        f = max_strands / float(expected_strands)
        if f > 0:
            step = config.PREVIEW_FACTOR_STEP
            f = step ** math.ceil(math.log(f) / math.log(step) - 1e-6)
    return f


def parse_isolate(text: str | None) -> list[int]:
    """Lock ids of the `isolate_ids` parm ("3 17 20"); empty = nothing isolated."""
    out = []
    for tok in (text or "").replace(",", " ").split():
        try:
            out.append(int(tok))
        except ValueError:
            continue
    return sorted(set(out))


def format_isolate(lock_ids: Iterable[int] | None) -> str:
    return " ".join(str(i) for i in sorted(set(int(i) for i in (lock_ids or ()))))


def lock_key(parts: Iterable[Any]) -> str:
    """Cache key of one lock's hair: a digest of everything its per-lock cook reads."""
    # t201 P47: one update of the parts joined, the same digest as one update a part and a separator after each
    enc = [p if isinstance(p, (bytes, bytearray, memoryview)) else repr(p).encode("utf-8") for p in parts]
    enc.append(b"")
    return hashlib.blake2b(b"\x00".join(enc), digest_size=16).hexdigest()


# (node session id, groom) -> (the columns' names and types, {a lock's raw values: its column digest})
_COLUMN_MEMO: dict[tuple, tuple] = {}


def _column_digests(sid: tuple, head: tuple, columns: list, raws: list, n_prims: int) -> list[str]:
    """t201 P47: per prim the digest of its prim attributes as `lock_keys` takes them (`lock_key` over name, value
    of each column), kept from the last cook by the prim's RAW values: numbers as their bytes (an exact match: 0.0
    and -0.0, 1 and 1.0 apart), strings as they are, anything else by its repr. A lock nothing changed costs a
    lookup; a changed one is digested as before, so every key is the one it was."""
    old_head, memo = _COLUMN_MEMO.get(sid, ((), {}))
    if old_head != head:     # another set of attributes, or of their types: nothing kept
        memo = {}
    rows = list(zip(*raws)) if raws else [()] * n_prims
    out, used = [], {}
    for row in range(n_prims):
        raw = rows[row]
        d = memo.get(raw)
        if d is None:
            d = lock_key(x for name, values in columns for x in (name, values[row]))
        used[raw] = d
        out.append(d)
    _COLUMN_MEMO[sid] = (head, used)     # only this cook's: a lock edited again is digested again
    return out


class LockCache:
    """Hair of each lock, cooked once per input state (`lock_key`), per MONO Grooming node and display
    mode. Pure Python: the values are whatever the adapter stores (frozen hou.Geometry in Houdini).

    Limited by memory, not by a count of states (the user, 2026-11-13: a count of 2 made the second undo
    of a row of strokes regrow its locks). Each entry has a size in bytes (`put(size=)`, else `sizer(value)`);
    per node the cache holds at most its limit (`set_limit`, the node's "Undo cache, GB") and drops the
    states used longest ago when a store goes over it. Never dropped, whatever the limit: the state in use,
    which is the key used last in each (node, lock, mode) slot and everything touched since the node's
    cook began (`begin`), so what `lock_keys` saw as cached is still there when `hair_cache` merges it.
    An undo past what the cache holds finds nothing and the lock is cooked again: slower, never wrong."""

    def __init__(self, sizer=None, limit: int | None = None) -> None:
        self._d: dict[tuple[int, int, str], dict[str, Any]] = {}
        self._meta: dict[tuple[int, int, str], dict[str, list]] = {}    # slot -> key -> [bytes, tick, generation]
        self._bytes: dict[int, int] = {}
        self._limit: dict[int, int] = {}
        self._gen: dict[int, int] = {}
        self._dropped: dict[int, int] = {}
        self._tick = 0
        self._sizer = sizer
        self._default = int(config.UNDO_CACHE_GB * 2 ** 30) if limit is None else int(limit)

    # ---- use ----
    def _touch(self, slot: tuple[int, int, str], key: str) -> None:
        self._tick += 1
        m = self._meta[slot][key]
        m[1], m[2] = self._tick, self._gen.get(slot[0], 0)
        d = self._d[slot]
        d[key] = d.pop(key)             # most recently used last

    def has(self, node_id: int, lock_id: int, mode: str, key: str) -> bool:
        """The state is held. Asking counts as using it: it is not dropped before this cook reads it."""
        slot = (node_id, lock_id, mode)
        if key not in self._d.get(slot, {}):
            return False
        self._touch(slot, key)
        return True

    def get(self, node_id: int, lock_id: int, mode: str, key: str) -> Any:
        slot = (node_id, lock_id, mode)
        d = self._d.get(slot)
        if d is None or key not in d:
            return None
        self._touch(slot, key)
        return d[key]

    def put(self, node_id: int, lock_id: int, mode: str, key: str, value: Any, size: int | None = None) -> None:
        slot = (node_id, lock_id, mode)
        self._forget(slot, key)
        if size is None:
            size = int(self._sizer(value)) if self._sizer is not None else 0
        self._d.setdefault(slot, {})[key] = value
        self._meta.setdefault(slot, {})[key] = [int(size), 0, 0]
        self._bytes[node_id] = self._bytes.get(node_id, 0) + int(size)
        self._touch(slot, key)
        self._trim(node_id)

    def put_derived(self, node_id: int, lock_id: int, mode: str, key: str, value: Any, size: int | None = None) -> None:
        """Store something made from a lock's cooked hair, not a cook of the lock: the display's coloured
        copy, a whole merge, output 1's capture. The same store as `put`, under another name so that what
        counts cooks (tests wrap `put`) counts hair grown by the loop and nothing else."""
        LockCache.put(self, node_id, lock_id, mode, key, value, size)

    def _forget(self, slot: tuple[int, int, str], key: str) -> None:
        d = self._d.get(slot)
        if d is None or key not in d:
            return
        del d[key]
        self._bytes[slot[0]] = self._bytes.get(slot[0], 0) - self._meta[slot].pop(key)[0]
        if not d:
            del self._d[slot]
            del self._meta[slot]

    # ---- the limit ----
    def begin(self, node_id: int) -> None:
        """A cook of the node's keys starts: what is touched from here on is in use until the next one."""
        self._gen[node_id] = self._gen.get(node_id, 0) + 1

    def set_limit(self, node_id: int, limit_bytes: float) -> None:
        self._limit[node_id] = max(0, int(limit_bytes))
        self._trim(node_id)

    def limit(self, node_id: int) -> int:
        return self._limit.get(node_id, self._default)

    def _in_use(self, slot: tuple[int, int, str], key: str) -> bool:
        return next(reversed(self._d[slot])) == key or self._meta[slot][key][2] == self._gen.get(slot[0], 0)

    TRIM_TO = 0.95      # once full, room is made down to this share of the limit: not a sort on every store
    # slots held APART from the limit: the display's deformed states have a limit of their own (the node's
    # "Deformed undo, GB", `keep_bytes`), so they never push a hair state out and no hair state pushes them
    APART = ("deformed:",)

    def apart_bytes(self, node_id: int) -> int:
        return sum(m[0] for slot, keys in self._meta.items()
                   if slot[0] == node_id and slot[2].startswith(self.APART) for m in keys.values())

    def _trim(self, node_id: int) -> None:
        limit = self.limit(node_id)
        used = self._bytes.get(node_id, 0) - self.apart_bytes(node_id)
        if used <= limit:
            return
        old = sorted((m[1], slot, key)
                     for slot, keys in self._meta.items() if slot[0] == node_id and not slot[2].startswith(self.APART)
                     for key, m in keys.items() if not self._in_use(slot, key))
        for _tick, slot, key in old:
            if used <= limit * self.TRIM_TO:
                break
            used -= self._meta[slot][key][0]
            self._forget(slot, key)
            self._dropped[node_id] = self._dropped.get(node_id, 0) + 1

    def usage(self, node_id: int) -> dict:
        """What the node's cache holds against its limit: `bytes` in all, of which `live_bytes` the state in
        use (never dropped) and `undo_bytes` the older states an undo or redo can return to (`undo_states` of
        them); `limit_bytes`; `dropped`: states dropped so far to stay inside the limit. The slots held apart
        (`APART`: the deformed display) are not in those: `deformed_bytes`, `deformed_states`."""
        live = undo = states = entries = apart = apart_n = 0
        for slot, keys in self._meta.items():
            if slot[0] != node_id:
                continue
            if slot[2].startswith(self.APART):
                apart += sum(m[0] for m in keys.values())
                apart_n += len(keys)
                continue
            for key, m in keys.items():
                entries += 1
                if self._in_use(slot, key):
                    live += m[0]
                else:
                    undo += m[0]
                    states += 1
        return {"bytes": live + undo, "live_bytes": live, "undo_bytes": undo, "undo_states": states,
                "entries": entries, "limit_bytes": self.limit(node_id), "dropped": self._dropped.get(node_id, 0),
                "deformed_bytes": apart, "deformed_states": apart_n}

    # ---- housekeeping ----
    def keep_only(self, node_id: int, lock_id: int, mode: str, keys) -> None:
        """Drop every state of the slot but `keys`: for what is made from another entry in a moment (the
        display's coloured copy of a lock's strands), which is not worth undo memory."""
        slot = (node_id, lock_id, mode)
        for key in [k for k in self._d.get(slot, {}) if k not in keys]:
            self._forget(slot, key)

    def drop(self, node_id: int, lock_id: int, mode: str) -> None:
        slot = (node_id, lock_id, mode)
        for key in list(self._d.get(slot, {})):
            self._forget(slot, key)

    def keep_bytes(self, node_id: int, lock_id: int, mode: str, max_bytes: float) -> int:
        """Drop the states of one slot used longest ago until the slot holds at most `max_bytes`; the state
        used last always stays. Returns how many went. For a slot whose states are large and made again
        without growing hair (the deformed display): it must not push the hair's own states out."""
        slot = (node_id, lock_id, mode)
        meta = self._meta.get(slot, {})
        total = sum(m[0] for m in meta.values())
        gone = 0
        for key in list(self._d.get(slot, {}))[:-1]:        # oldest first, never the last one used
            if total <= max_bytes:
                break
            total -= meta[key][0]
            self._forget(slot, key)
            gone += 1
        return gone

    def latest(self, node_id: int, lock_id: int, mode: str) -> Any:
        """The state of a slot used last (not counted as a use), None when the slot is empty."""
        d = self._d.get((node_id, lock_id, mode))
        return d[next(reversed(d))] if d else None

    def values(self, node_id: int, mode: str) -> list:
        """Everything held for a node under one mode, every lock and state."""
        return [v for slot, keys in self._d.items() if slot[0] == node_id and slot[2] == mode for v in keys.values()]

    def nodes(self) -> set[int]:
        return {k[0] for k in self._d}

    def drop_node(self, node_id: int) -> None:
        for slot in [k for k in self._d if k[0] == node_id]:
            self.drop(*slot)
        for table in (self._bytes, self._limit, self._gen, self._dropped):
            table.pop(node_id, None)

    def __len__(self) -> int:
        return sum(len(s) for s in self._d.values())


def _geo_bytes(value: Any) -> int:
    """Memory a cached geometry holds, bytes (its `memoryusage` intrinsic); 0 for anything else."""
    try:
        return int(value.intrinsicValue("memoryusage"))
    except Exception:
        return 0


def hair_cache() -> LockCache:
    """The session's one LockCache. Kept on `sys`, not in this module: reloading the adapter (or
    hou.session code) must not lose it while lock_keys still says a lock is cached."""
    cache = getattr(sys, _CACHE_ATTR, None)
    if cache is None or not hasattr(cache, "usage"):      # none yet, or one of a build before the memory limit
        cache = LockCache(sizer=_geo_bytes)
        setattr(sys, _CACHE_ATTR, cache)
    return cache


def undo_cache_usage(node) -> dict:
    """How much hair the node's cache holds against its limit (the node's "Undo cache, GB"), for the panel:
    `bytes`, `live_bytes` (what the node shows now: never dropped), `undo_bytes` / `undo_states` (older
    states an undo or redo returns to without a recook), `limit_bytes`, `dropped`, `gb` / `limit_gb`, and
    `capture_bytes` (the deforms' captures, one a lock, held apart from the limit)."""
    cache = hair_cache()
    use = cache.usage(node.sessionId())
    use["gb"] = use["bytes"] / 2 ** 30
    use["limit_gb"] = use["limit_bytes"] / 2 ** 30
    use["deformed_limit_bytes"] = undo_deform_limit(node)
    # output 1's Point Deform captures (one a lock, only once the deformed output was read): not hair, not
    # in the limit's count
    use["capture_bytes"] = sum(_geo_bytes(g) for mode in ("hair", "hair_preview", "drag")
                               for g in cache.values(node.sessionId(), capture_slot(mode)))
    use["side"] = side_caches(node)
    use["side_bytes"] = sum(s["bytes"] for s in use["side"])
    use["side_cap_bytes"] = sum(s["cap"] for s in use["side"] if s["cap"])
    return use


def side_caches(node) -> list[dict]:
    """t169f (the lead's review): what the node keeps beside the hair cache, each under a fixed cap of its own and
    outside "Undo cache, GB": [{"name", "bytes", "cap"}] (bytes by `memoryusage`, an upper bound: shared attribute
    data is counted in each; cap None = a count, not bytes). The panel shows them next to the limit."""
    nid = node.sessionId()

    def mem(g) -> int:
        try:
            return int(g.intrinsicValue("memoryusage"))
        except (hou.Error, AttributeError):
            return 0
    from apps.houdini import grooming_fx
    out = [{"name": "Made mesh", "bytes": made_store_bytes(node), "cap": MADE_KEEP_BYTES},
           {"name": "Mesh colour", "bytes": sum(mem(g) for g in _color_store(nid).values()),
            "cap": MESH_COLOR_KEEP_BYTES},
           {"name": "Effect rows", "bytes": sum(grooming_fx._stack_store(nid)["bytes"].values()),
            "cap": grooming_fx.STACK_KEEP_BYTES},
           {"name": "Whole merges", "bytes": sum(mem(r["geo"]) for s, r in _wholes().items() if s[0] == nid)
            + sum(mem(g) for g in hair_cache().values(nid, OTHERS_MODE)),
            "cap": None, "count": "the last of each, made mesh, mesh colour and the groom's strands"},
           {"name": "Splits for undo", "bytes": sum(mem(g) for g in _frozen_by_token().values()),
            "cap": None, "count": f"{_FROZEN_KEEP} splits, all nodes"}]
    return out


def undo_cache_limit(top) -> int:
    """The node's undo cache limit in bytes (its `undo_cache_gb`; a node built before the parm: the default)."""
    parm = top.parm(config.UNDO_CACHE_PARM)
    gb = float(parm.eval()) if parm is not None else config.UNDO_CACHE_GB
    return int(max(gb, 0.0) * 2 ** 30)


def undo_deform_limit(top) -> int:
    """The limit of the display's deformed states in bytes (the node's `undo_deform_gb`, "Deformed undo, GB";
    a node built before the parm: the default)."""
    parm = top.parm(config.UNDO_DEFORM_PARM)
    gb = float(parm.eval()) if parm is not None else config.UNDO_DEFORM_GB
    return int(max(gb, 0.0) * 2 ** 30)


def classify_inputs(cands: Sequence[tuple[str, int]]) -> tuple[int, int] | None:
    """(scalp index, hair index) among selected SOPs given as (node name, primitive count), or None
    when it cannot tell. Names decide first ("scalp", "skin", "head" / "hair", "lock", "driver"), then a
    hair mesh with at least twice the primitives of the other."""
    if len(cands) != 2:
        return None
    scalp_words = ("scalp", "skin", "head")
    hair_words = ("hair", "lock", "driver", "groom")

    def kind(name: str) -> str | None:
        low = name.lower()
        s = any(w in low for w in scalp_words)
        h = any(w in low for w in hair_words)
        return "scalp" if s and not h else "hair" if h and not s else None

    k0, k1 = kind(cands[0][0]), kind(cands[1][0])
    if {k0, k1} == {"scalp", "hair"}:
        return (0, 1) if k0 == "scalp" else (1, 0)
    if k0 == "scalp" or k1 == "hair":
        return 0, 1
    if k1 == "scalp" or k0 == "hair":
        return 1, 0
    n0, n1 = cands[0][1], cands[1][1]
    if n1 >= 2 * max(n0, 1):
        return 0, 1
    if n0 >= 2 * max(n1, 1):
        return 1, 0
    return None


def assign_pieces(pieces: Sequence[tuple[str, tuple[float, float, float], float]],
                  locks: Sequence[model.Lock], crumbs: Sequence[bool] = ()) -> list[int]:
    """Lock id per cooked spine, from what Detect stored: (unique mesh name or "", root, length).

    Same name first, else the nearest stored root within 5 % of the lock length (Detect stores the
    root it measured, so an unchanged mesh matches exactly). Each lock is used once; a piece the JSON
    does not know (mesh changed since Detect) gets -1 and grows no hair until Detect runs again. A crumb
    (`logic.crumb_flags`) gets -1 always, also where an older Detect stored a lock for it."""
    if any(crumbs):
        kept = [i for i, c in enumerate(crumbs) if not c]
        out = [-1] * len(pieces)
        for i, lid in zip(kept, assign_pieces([pieces[i] for i in kept], locks)):
            out[i] = lid
        return out
    out = [-1] * len(pieces)
    free = {lk.id: lk for lk in locks}
    by_name = {lk.mesh_name or lk.name: lk for lk in locks if lk.mesh_name or lk.name}   # t247: the piece's name
    for i, (name, _root, _length) in enumerate(pieces):
        lk = by_name.get(name) if name else None
        if lk is not None and lk.id in free:
            out[i] = lk.id
            del free[lk.id]
    cands = []
    for i, (_name, root, length) in enumerate(pieces):
        if out[i] >= 0:
            continue
        for lk in free.values():
            d = math.dist(root, lk.root)
            if d <= 0.05 * max(length, lk.length, 1e-6):
                cands.append((d, i, lk.id))
    for _d, i, lid in sorted(cands):
        if out[i] < 0 and lid in free:
            out[i] = lid
            del free[lid]
    return out


def apply_detect(data: model.GroomData, pieces: Sequence[MeshPiece], piece_groups: Sequence[str],
                 report: DetectReport, asset: str = "", crumb_ids: Sequence[int] = (),
                 unit_cm: float = 1.0) -> model.GroomData:
    """New GroomData after Detect: matched locks keep id and settings and take the new root / length,
    new pieces become locks (name from the mesh, else `logic.lock_name` of the group), locks with no
    piece move to `orphans` with their settings. Regions go stale whenever a lock is added, removed or
    moved. `piece_groups[i]` is the group of `pieces[i]`; `report.matches` refer to `MeshPiece.index`.
    The first Detect (no locks yet) marks nothing "new": every lock would be, and a status on every row
    says nothing. `crumb_ids`: locks an older Detect made from crumbs of the mesh: removed, not missing."""
    out = model.GroomData.from_json(data.to_json())
    if crumb_ids:
        out.note_ids()
        out.locks = [lk for lk in out.locks if lk.id not in set(crumb_ids)]
    if asset and not out.asset:
        out.asset = asset
    by_index = {p.index: (p, g) for p, g in zip(pieces, piece_groups)}
    old = {lk.id: lk for lk in out.locks}
    first = not old and not out.orphans
    taken = [lk.name for lk in out.locks] + [o.name for o in out.orphans]
    locks: list[model.Lock] = []
    stale = bool(crumb_ids)
    cards = {lk.card for lk in out.locks if lk.drawn and lk.card}
    for m in report.matches:
        piece, group = by_index[m.piece]
        if m.lock_id not in old and cards and card_draw.card_hit(cards, piece.name, piece.root, unit_cm):
            continue                    # t250: a card a drawn lock was made from: that lock is its hair
        # stored unrounded: match_locks' "unchanged" rule compares within 1e-5 x length, and rounding to
        # 6 decimals would already exceed that for a 2 cm lock in a metre scene
        root = tuple(float(c) for c in piece.root)
        length = float(piece.length)
        lk = old.get(m.lock_id)
        if lk is not None and m.status != "new":
            if math.dist(lk.root, root) > 1e-5 or abs(lk.length - length) > 1e-5:
                stale = True
            lk.root, lk.length, lk.match = root, length, m.status  # type: ignore[assignment]
            lk.direction = tuple(round(c, 6) for c in piece.direction)  # type: ignore[assignment]
            locks.append(lk)
            continue
        name = piece.name or logic.lock_name(group, taken)
        own = ""
        if piece.name and any(x.name == name and (x.mesh_name or x.drawn) for x in out.locks):
            # t247: the artist gave that name to another lock: this one is numbered, its piece's name kept
            i = 2
            while f"{piece.name}_{i}" in taken:
                i += 1
            name, own = f"{piece.name}_{i}", piece.name
        taken.append(name)
        locks.append(model.Lock(id=m.lock_id, name=name, group=group, root=root, mesh_name=own,  # type: ignore[arg-type]
                                length=length, match="ok" if first else "new",
                                direction=tuple(round(c, 6) for c in piece.direction)))  # type: ignore[arg-type]
        stale = True
    for lid in report.orphaned:
        lk = old[lid]
        if lk.drawn or lk.is_measured:   # a drawn lock has no mesh piece to miss; a measured one grows from its
            continue                    # record (v0.4 W1): Detect leaves both alone
        # what a missing lock keeps: its settings, flags and control-point edit (v0.2b)
        out.orphans.append(model.Orphan.from_lock(lk))
        stale = True
    # locks drawn on the skin (v0.2b) are not the hair mesh's: kept as they are, never missing, never "new"
    taken_ids = {lk.id for lk in locks}
    locks.extend(lk for lk in old.values() if (lk.drawn or (lk.is_measured and lk.id in report.orphaned))
                 and lk.id not in taken_ids)
    out.locks = sorted(locks, key=lambda lk: lk.id)
    have = {g.id for g in out.groups}
    for lk in out.locks:
        if lk.group not in have:
            out.groups.append(model.Group(id=lk.group, name=lk.group, color=group_color(len(out.groups))))
            have.add(lk.group)
    if stale:
        n_new = sum(m.status == "new" for m in report.matches)
        parts = ([f"{n_new} new"] if n_new else []) + ([f"{len(report.orphaned)} missing"] if report.orphaned else [])
        parts += [f"{len(crumb_ids)} too small to be a lock, removed"] if crumb_ids else []
        out.mark_stale("Detect locks: " + (", ".join(parts) if parts else "roots or lengths moved"), model.ALL_LOCKS)
    if not out.orphans:
        # "new" asks for a decision only while a missing lock's settings could go to it: with none
        # missing, every lock Detect found is simply the groom
        for lk in out.locks:
            if lk.match == "new":
                lk.match = "ok"
    out.note_ids()
    return out


def mesh_locks(data: model.GroomData) -> list[model.Lock]:
    """Pure: the locks of the hair mesh (Detect matches them to its pieces); locks drawn on the skin left out."""
    return [lk for lk in data.locks if not lk.drawn]


def edit_cp_values(data: model.GroomData, lock_ids: Sequence[int]) -> list[list[float]]:
    """Pure: per spine prim (lock id or -1) the stored control points as the flat array `config.ATTR_EDIT_CP`
    (`logic.flat_handles`), [] for a lock not edited (or drawn, or unknown): what cook_assign writes. The array is
    a prim attribute, so it is in that lock's cache key only."""
    out = []
    for lid in lock_ids:
        lk = data.lock(lid) if lid >= 0 else None
        out.append(logic.flat_handles(lk.spine) if lk is not None and lk.spine else [])
    return out


def edit_tilt_values(data: model.GroomData, lock_ids: Sequence[int]) -> list[list[float]]:
    """Pure: per spine prim (lock id or -1) the stored tilts as the flat array `config.ATTR_EDIT_TILT`
    (`logic.flat_tilts`: radians, one a handle), [] for a lock not tilted (or unknown): what cook_assign writes
    for the locks of the mesh and cook_drawn_locks for the drawn ones. [] makes the network skip the turn."""
    out = []
    for lid in lock_ids:
        lk = data.lock(lid) if lid >= 0 else None
        out.append(logic.flat_tilts(lk.tilt) if lk is not None else [])
    return out


def edit_share_values(data: model.GroomData, lock_ids: Sequence[int]) -> list[list[float]]:
    """Pure (note 28): per spine prim (lock id or -1) the handles' own shares as the flat array
    `config.ATTR_EDIT_SHARE` (`logic.flat_shares`), [] for even handles: the network then takes k / (K - 1)."""
    out = []
    for lid in lock_ids:
        lk = data.lock(lid) if lid >= 0 else None
        out.append(logic.flat_shares(lk.shares) if lk is not None else [])
    return out


def edit_section_values(data: model.GroomData, lock_ids: Sequence[int]) -> tuple[list[list[float]], list[list[float]]]:
    """Pure (B7'): per spine prim (lock id or -1) the stored width and thickness multipliers as the flat arrays
    `config.ATTR_EDIT_WIDTH` / `config.ATTR_EDIT_THICK` (`logic.flat_sections`), [] for none: what cook_assign and
    cook_drawn_locks write. [] everywhere leaves the groom byte-equal (edit_section writes nothing)."""
    widths, thicks = [], []
    for lid in lock_ids:
        lk = data.lock(lid) if lid >= 0 else None
        widths.append(logic.flat_sections(lk.widths) if lk is not None else [])
        thicks.append(logic.flat_sections(lk.depths) if lk is not None else [])
    return widths, thicks


def edit_tip_values(data: model.GroomData, lock_ids: Sequence[int]) -> list[list[float]]:
    """Pure (t225): per spine prim (lock id or -1) the tip shares [width, depth] its last handle set, -1 for one not set,
    as `config.ATTR_EDIT_TIP`; [] on a lock with none (or not measured): its hair and meshes as before."""
    out = []
    for lid in lock_ids:
        lk = data.lock(lid) if lid >= 0 else None
        out.append([-1.0 if v is None else float(v) for v in (lk.tip_width, lk.tip_depth)]
                   if lk is not None and lk.tipped else [])
    return out


NO_SHADE_COLOR = (-1.0, -1.0, -1.0)   # shade_cd of a lock with no Viewport color (Quick shade: the hair colour)


def lock_display_attribs(data: model.GroomData, lock_ids: Sequence[int]) -> dict[str, list]:
    """Per spine prim (lock id or -1): name, group, colours, visibility and every resolved setting.
    What the in-network "assign" Python SOP writes, kept here so it is testable."""
    out: dict[str, list] = {k: [] for k in ("name", "group", "lock_cd", "group_cd", "whorl_cd", "shade_cd", "visible",
                                           "lock_match", "root_flip", "excluded", "row_display", "shade_set",
                                           *config.SHADE_COLOR_KEYS, config.SHADE_RAMP_KEY, config.ATTR_STRAND_RAMP,
                                           config.ATTR_STRAND_RAMP_N,
                                           *model.SETTING_KEYS)}
    _sets, set_of, _over = data.shade_material_sets()   # t177: each lock's material set (0 = the groom's)
    for lid in lock_ids:
        lk = data.lock(lid) if lid >= 0 else None
        g = data.group(lk.group) if lk is not None else None
        settings = data.resolve(lid) if lk is not None else dict(model.BUILTIN_DEFAULTS)
        out["name"].append(lk.name if lk else "")
        out["group"].append(lk.group if lk else "")
        out["lock_cd"].append(lock_color(lid))
        out["group_cd"].append(tuple(g.color) if g else UNDETECTED_COLOR)
        w = data.whorl_of(lid) if lk is not None else None
        out["whorl_cd"].append(logic.whorl_color(w.id if w is not None else None))
        # schema 13: the Viewport color Quick shade draws the lock in (lock > group), -1 = the groom's hair colour
        vc = data.resolve_viewport_color(lid) if lk is not None else None
        out["shade_cd"].append(tuple(vc) if vc is not None else NO_SHADE_COLOR)
        # t177: the lock's own look (lock > group), -1 = the node's; its material set
        look = data.resolve_shade_look(lid) if lk is not None else {}
        for k in config.SHADE_COLOR_KEYS:
            out[k].append(float(look.get(k, -1.0)))
        # t191: the lock's own colour ramp (lock > group, whole) as the network's floats, [] = the node's
        out[config.SHADE_RAMP_KEY].append(shade_ramp.to_flat(look.get(config.SHADE_RAMP_KEY)))
        out["shade_set"].append(int(set_of.get(lid, 0)))
        out["visible"].append(int(lk is not None and lk.shown(g)))
        out["lock_match"].append(lk.match if lk else "undetected")
        out["root_flip"].append(int(lk is not None and lk.root_flip))
        out["excluded"].append(int(lk is not None and lk.excluded))
        # the row's own Display (lock, else its group), as an index of DISPLAY_MODES; -1 = the node's
        own = (lk.display if lk is not None else None) or (g.display if g is not None else None)
        out["row_display"].append(config.DISPLAY_MODES.index(own) if own in config.DISPLAY_MODES else -1)
        for k in model.SETTING_KEYS:
            out[k].append(float(settings[k]))
        ramp = strand_width.to_flat(data.resolve_strand_ramp(lid)) if lk is not None else []
        out[config.ATTR_STRAND_RAMP].append(ramp)
        out[config.ATTR_STRAND_RAMP_N].append(len(ramp) // 2)
    return out


def publish_record(asset: str, version: str, usd: str, scene: str, data: model.GroomData,
                   strands: int, node_path: str, houdini: str = "", masks: dict | None = None) -> dict[str, Any]:
    """What publish.json holds next to grooming_data.json. `masks`: where the painted mask layers are
    (grooming_masks.publish_masks: file, layer ids, points), {} when the groom has none."""
    return {
        "masks": dict(masks or {}),
        "asset": asset, "version": version, "department": "grooming", "usd": usd, "scene": scene,
        "node": node_path, "houdini": houdini, "user": getpass.getuser(),
        "date": _dt.datetime.now().isoformat(timespec="seconds"),
        "locks": len(data.locks), "groups": len(data.groups), "strands": strands,
        "regions_stale": data.regions_stale, "schema": data.schema,
        # v0.2b: which locks carry a control-point edit and which were drawn (grooming_data.json holds them)
        "spines": spine_record(data),
        # v0.3 (plan section 8): the stack as published, bottom (first applied) first, with each effect's scope; the
        # effects' parameters and masks are in grooming_data.json. Solo is a view state: never recorded, never published
        "effects": effects_record(data),
    }


def effects_record(data: model.GroomData) -> list[dict]:
    """publish.json's list of the effects in stack order: what shaped the hair, for a later version or a review."""
    out = []
    for e in getattr(data, "effects", None) or []:
        row = {"id": e.id, "kind": e.kind, "name": e.name, "on": bool(e.on), "base": bool(e.base),
               "scope": e.scope, "opacity": e.opacity, "amount": e.amount}
        if e.scope == "group":
            row["group"] = e.group
        elif e.scope == "locks":
            names = {lk.id: lk.name for lk in data.locks}
            row["locks"] = [names.get(i, str(i)) for i in e.locks]
        row["masks"] = len(data.effect_masks(e.id)) if hasattr(data, "effect_masks") else 0
        out.append(row)
    return out


# ---------------------------------------------------------------------------
# hou helpers
# ---------------------------------------------------------------------------

def _require_hou() -> None:
    if hou is None:
        raise RuntimeError("MONO Grooming adapter needs Houdini (hou)")


def _node_type():
    return hou.nodeType(hou.sopNodeTypeCategory(), config.HDA_TYPE)


def _inner(node, name: str):
    inner = node.node(name)
    if inner is None:
        raise RuntimeError(f"{node.path()} has no {name}: not a {config.HDA_LABEL} node of this version")
    return inner


def _cooked(node, name: str):
    inner = _inner(node, name)
    inner.cook()
    return inner.geometry()


def _status(text: str, error: bool = False) -> None:
    if hou is not None and hou.isUIAvailable():
        sev = hou.severityType.Error if error else hou.severityType.Message
        hou.ui.setStatusMessage(text, severity=sev)
    else:
        print(("ERROR: " if error else "") + text)


def _place_new(node) -> None:
    node.moveToGoodPosition(move_inputs=False, move_outputs=False, move_unconnected=False)


def _prim_values(geo, name: str, kind: str) -> list:
    if geo.findPrimAttrib(name) is None:
        return []
    if kind == "s":
        return list(geo.primStringAttribValues(name))
    if kind == "i":
        return list(geo.primIntAttribValues(name))
    if kind == "f":
        return list(geo.primFloatAttribValues(name))
    size = geo.findPrimAttrib(name).size()
    flat = geo.primFloatAttribValues(name)
    return [tuple(flat[i:i + size]) for i in range(0, len(flat), size)]


# ---------------------------------------------------------------------------
# Adapter API
# ---------------------------------------------------------------------------

def find_nodes() -> list:
    """MONO Grooming nodes in the scene, selected ones first."""
    _require_hou()
    nt = _node_type()
    if nt is None:
        return []
    nodes = list(nt.instances())
    return sorted(nodes, key=lambda n: (not n.isSelected(), n.path()))


def selected_groom_nodes() -> list:
    """MONO Grooming nodes among Houdini's selected nodes, in selection order (the panel's Follow selection, t212).
    Reads the selection only: nothing cooks, nothing is written."""
    _require_hou()
    nt = _node_type()
    if nt is None:
        return []
    return [n for n in hou.selectedNodes() if n.type() == nt]


def select_node(node) -> None:
    """Make *node* Houdini's only selected and current node (the panel's node menu pick, t213). View only: no undo
    step."""
    _require_hou()
    with hou.undos.disabler():
        node.setSelected(True, clear_all_selected=True)
        node.setCurrent(True, clear_all_selected=True)


def show_in_network(node) -> None:
    """Select *node* alone and frame it in a Network Editor showing its network (the first one, else any made
    to show it). View only: the selection change is not an undo step."""
    select_node(node)
    if not hou.isUIAvailable():
        return
    editors = [t for t in hou.ui.paneTabs() if t.type() == hou.paneTabType.NetworkEditor]
    if not editors:
        return
    here = [e for e in editors if e.pwd() == node.parent()]
    editor = here[0] if here else editors[0]
    if not here:
        editor.setPwd(node.parent())
    editor.setCurrentNode(node)
    editor.homeToSelection()


def create_node(parent=None):
    """New node wired to a selected scalp + hair mesh when it can tell which is which, else unwired."""
    _require_hou()
    if _node_type() is None:  # checked first: nothing is created when the HDA is missing
        raise RuntimeError(f"{config.HDA_LABEL} ({config.HDA_TYPE}) is not installed: otls/mono_grooming.hdalc "
                           "is missing from the MonoFX Suite folder")
    sel = [n for n in hou.selectedNodes() if n.type().category() == hou.sopNodeTypeCategory()]
    if parent is None:
        parent = sel[0].parent() if sel else None
    with hou.undos.group(UNDO_PREFIX + "Create"):
        if parent is None:
            parent = hou.node("/obj").createNode("geo", "grooming")
            _place_new(parent)
        node = parent.createNode(config.HDA_TYPE, "mono_grooming")
        same = [n for n in sel if n.parent() == parent]
        if len(same) == 2:
            counts = []
            for n in same:
                try:
                    counts.append((n.name(), len(n.geometry().iterPrims())))
                except hou.Error:
                    counts.append((n.name(), 0))
            pick = classify_inputs(counts)
            if pick is not None:
                node.setInput(0, same[pick[0]])
                node.setInput(1, same[pick[1]])
        _place_new(node)
        node.setDisplayFlag(True)
        node.setRenderFlag(True)
        node.setSelected(True, clear_all_selected=True)
    return node


def data_text(node) -> str:
    """The stored `groom_data` text as written, never expanded (t84 recheck: `evalParm` expands a backslash, a
    backtick and `$`, so a name `c\\` broke the JSON, `cost $5` read back as `cost ` and ``a`b`c`` as `abc`)."""
    return node.parm(config.DATA_PARM).unexpandedString()


def read_data(node) -> model.GroomData:
    """The node's groom_data; an older schema migrates with the node's own v0.2b clump / frizz parms (B1: the base
    effects take them, so the network gets the floats the parms gave)."""
    return grooming_store.read(node, legacy=grooming_fx.legacy_of(node))


def view_data(node) -> model.GroomData:
    """`read_data` without the copy, for a cook that only reads the groom (`grooming_store.view`): never change it."""
    return grooming_store.view(node, legacy=grooming_fx.legacy_of(node))


def outside_stamp(node) -> tuple:
    """t157: what `outside_oval` reads, named without reading it: the groom last read (`grooming_store.stamp`), the
    split and the fine scalp (`_region_area_key`), the spines' cook."""
    _cooked(node, NODE_SPINES)
    spines = _inner(node, NODE_SPINES)
    return grooming_store.stamp(node), _region_area_key(node), spines.sessionId(), spines.cookCount()


_LIVE = {"depth": 0}


class live_writes:
    """`with live_writes():` writes made inside (a drag's ticks, undo off) store the data and split nothing (t160,
    077's speed round): the drag's release puts the data from before it back and writes once, and that write splits
    what changed since the stored data, as any edit does. A tick cooked the split (0.1-1 s on Helen / Goat)."""

    def __enter__(self):
        _LIVE["depth"] += 1
        return self

    def __exit__(self, *exc):
        _LIVE["depth"] -= 1
        return False


def write_data(node, data: model.GroomData, label: str) -> None:
    """Store `groom_data`; one undo step named `label`. When the edit named locks whose root, root oval, group or
    mesh changed (`data.mark_stale(..., ids)`, note 30), the regions near them are split again in the same step.
    Inside `live_writes` the data is stored and nothing is split. Every number is brought inside its hard range
    first (`GroomData.clamp_numbers`): a script cannot write a value that would hang the cook."""
    data.clamp_numbers()
    if _LIVE["depth"]:
        grooming_store.store(node, data)
        return
    pending = data.pending_split(take=True)
    if pending != model.ALL_LOCKS:
        moved = _split_inputs_changed(node, data)
        if moved:
            pending = set(pending or ()) | moved
    if pending and pending != model.ALL_LOCKS and node.parm(config.SPLIT_PENDING_PARM) is not None:
        st = split_pending(node)
        if not st["valid"] and st["base"] != st["token"] and not st["locks"]:
            catch_up_split(node)       # an undo past a catch-up: the split it names is put back first (undo off)
    if pending and pending != model.ALL_LOCKS and _defer_split(node, data):
        # t169f: no shown lock grows hair: the data is stored and the split left to catch up (`split_pending`). The
        # split now on the node is kept by its token and named in the parm before the step, so an undo of this edit
        # after the catch-up finds it again
        st0 = split_pending(node)
        _keep_frozen(node.parm(PARM_REGIONS).evalAsGeometry())
        if not node.parm(config.SPLIT_PENDING_PARM).eval():
            with hou.undos.disabler():
                _set_pending(node, st0["token"], [])
        with hou.undos.group(label):
            data.clear_stale()
            grooming_store.store(node, data)
            st = split_pending(node)
            _set_pending(node, st["base"], set(st["locks"]) | {int(i) for i in pending}, step=True)
        _catch_up_later(node)
        return
    with hou.undos.group(label):
        if pending and _regions_by_older_rule(node):
            # an older rule's split is never updated piece by piece (Update regions is the way): say that, last, rather
            # than the lock's own reason (075's check: Exclude on helen_v01 read "out of date: excluded from hair")
            data.stale_why = [w for w in data.stale_why if w != OLD_REGIONS_WHY]
            data.mark_stale(OLD_REGIONS_WHY)
        elif pending and _split_updates(node):
            # t169: the split's write clears the note anyway (`grooming_root_area._common`); cleared here, its second
            # store of the data is the same text and is skipped, so the spines are not cooked twice for one edit
            data.clear_stale()
        grooming_store.store(node, data)
        if pending:
            update_regions(node, data, pending)


# ---------------------------------------------------------------------------
# t169f: the Root area split left to catch up after a Mesh display edit
#
# While no shown lock grows hair (every lock Mesh / Guide) an edit that names locks for the split stores the data and
# notes them in the hidden parm `split_pending` ({"base": region token of the split they apply to, "locks": [...]}),
# in the edit's undo step; the split runs later (`catch_up_split`): after SPLIT_CATCH_UP_MS quiet, before a save, and
# before anything reads it (a lock shown as hair, Color by Root area, the Groom output, publish, Update regions).
# The catch-up writes with undo off; an undo of the edit puts `split_pending` back, whose base then names the split
# from before the catch-up, kept in memory by its token (`_FROZEN_BY_TOKEN`) and put back with undo off.
# ---------------------------------------------------------------------------

DEFER_SPLIT = None          # None: only with a UI (an idle loop to catch up in); tests set True / False
_FROZEN_KEEP = 12           # splits kept by token for an undo past a catch-up (~6.5 MB each on Helen)
_FROZEN_ATTR = "_mono_grooming_frozen_by_token"


def _frozen_by_token() -> "OrderedDict":
    got = getattr(sys, _FROZEN_ATTR, None)
    if got is None:
        got = OrderedDict()
        setattr(sys, _FROZEN_ATTR, got)
    return got


def _region_token(frozen) -> str:
    if frozen is None or frozen.findGlobalAttrib(ATTR_REGION_TOKEN) is None:
        return ""
    return str(frozen.attribValue(ATTR_REGION_TOKEN) or "")


def _keep_frozen(frozen) -> str:
    """Remembers the split by its token (for an undo past a catch-up); returns the token."""
    tok = _region_token(frozen)
    if tok:
        kept = _frozen_by_token()
        if tok not in kept:
            kept[tok] = frozen if frozen.isReadOnly() else hou.Geometry(frozen).freeze(read_only=True)
        kept.move_to_end(tok)
        while len(kept) > _FROZEN_KEEP:
            kept.popitem(last=False)
    return tok


def split_pending(node) -> dict:
    """{"base", "locks", "valid"}: the split left to catch up. valid = the split on the node is the one the groom data
    stands on (nothing pending, and the stored split is the one `base` names; an empty parm, a scene before t169f,
    is valid)."""
    parm = node.parm(config.SPLIT_PENDING_PARM) if node is not None else None
    text = parm.eval() if parm is not None else ""
    regions = node.parm(PARM_REGIONS) if parm is not None else None
    frozen = regions.evalAsGeometry() if regions is not None else None
    tok = _region_token(frozen)
    if not text or not tok:     # nothing left to catch up, or no split at all (Update regions makes the first)
        return {"base": tok, "locks": [], "valid": True, "token": tok}
    try:
        rec = json.loads(text)
        base, locks = str(rec.get("base", "")), rec.get("locks", [])
        locks = model.ALL_LOCKS if locks == model.ALL_LOCKS else sorted({int(i) for i in locks})
    except (ValueError, TypeError, AttributeError):
        return {"base": "", "locks": model.ALL_LOCKS, "valid": False, "token": tok}
    return {"base": base, "locks": locks, "valid": not locks and base == tok, "token": tok}


def split_behind(node) -> bool:
    """The panel's question (t169f): are the regions catching up with the last edit? Its strand counts and Thin under
    floating mesh then read as pending. Reads parms only, never cooks or catches up."""
    try:
        return node is not None and node.parm(config.SPLIT_PENDING_PARM) is not None and not split_pending(node)["valid"]
    except hou.Error:
        return False


def _set_pending(node, base: str, locks, step: bool = False) -> None:
    """`step`: a deferred edit's own value (a new "n" each time), so its undo step always holds the parm and an undo
    puts back the value from before it, whatever a catch-up wrote meanwhile with undo off."""
    parm = node.parm(config.SPLIT_PENDING_PARM)
    if parm is None:
        return
    locks = locks if locks == model.ALL_LOCKS else sorted({int(i) for i in locks})
    rec = {"base": base, "locks": locks}
    if step:
        rec["n"] = uuid.uuid4().hex[:8]
    text = json.dumps(rec, separators=(",", ":"))
    if parm.eval() != text:
        parm.set(text)


def _grows_any(node, data: model.GroomData) -> bool:
    """Some lock the display draws would grow hair (shown, not excluded, its Display / its group's / the node's is Hair
    preview or Hair), by `data` as it is being written (the network's lock_shown rule)."""
    p = node.parm(PARM_DISPLAY_EFF) or node.parm(PARM_DISPLAY)
    node_mode = config.DISPLAY_MODES[int(p.eval())] if p is not None else "hair"
    iso = set(isolate_ids(node))
    for lk in data.locks:
        g = data.group(lk.group)
        on = (lk.id in iso) if iso else lk.shown(g)
        mode = lk.display or (g.display if g is not None else None) or node_mode
        if on and not lk.excluded and config.DISPLAY_MODES.index(mode) >= 2:
            return True
    return False


def _defer_split(node, data: model.GroomData) -> bool:
    """t169f: this write may leave the split to catch up (see above)."""
    on = DEFER_SPLIT if DEFER_SPLIT is not None else hou.isUIAvailable()
    if not on or node.parm(config.SPLIT_PENDING_PARM) is None:
        return False
    if not _split_updates(node) or _regions_by_older_rule(node):
        return False
    st = split_pending(node)
    if st["locks"] == model.ALL_LOCKS or st["base"] != st["token"]:
        return False
    from apps.houdini import grooming_root_area
    if grooming_root_area.view_wanted(node) or grooming_masks.PAINT.get("node") == node.path():
        return False
    return not _grows_any(node, data)


_CATCH_UP_FAILED: dict = {}    # node session id -> (split_pending text it failed on, the error)


def split_error(node) -> str:
    """The error of the last catch-up of this node's split, while nothing was written since ("" = none)."""
    got = _CATCH_UP_FAILED.get(node.sessionId()) if node is not None else None
    parm = node.parm(config.SPLIT_PENDING_PARM) if got is not None else None
    if got is None or parm is None or parm.eval() != got[0]:
        return ""
    return got[1]


def catch_up_split(node) -> dict:
    """Runs the split left to catch up, undo off: puts back the split `base` names when an undo left another on the
    node, then splits the pending locks. {} when nothing was pending. A failure is kept with the pending text it
    failed on (`split_error`), said on the status line, and not tried again until the next write changes that
    text: {"error": text}."""
    st = split_pending(node)
    if st["valid"]:
        return {}
    err = split_error(node)
    if err:
        return {"error": err}
    text = node.parm(config.SPLIT_PENDING_PARM).eval()
    try:
        return _catch_up(node, st)
    except Exception as e:      # a hou.Error or not: kept, said once, never retried on every cook
        msg = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
        _CATCH_UP_FAILED[node.sessionId()] = (text, msg)
        _status(f"{config.HDA_LABEL}: " + SPLIT_FAILED_TEXT.format(err=msg), error=True)
        return {"error": msg}


SPLIT_FAILED_TEXT = "Regions could not catch up with the last edit ({err}); edit again or Update regions"


def _catch_up(node, st: dict) -> dict:
    data = read_data(node)
    out: dict = {}
    with hou.undos.disabler():
        if st["base"] != st["token"]:
            kept = _frozen_by_token().get(st["base"])
            if kept is not None:
                node.parm(PARM_REGIONS).set(kept)
                out["restored"] = st["base"]
            else:                  # not kept (another session): the split from the data, every lock
                st = {**st, "locks": model.ALL_LOCKS}
                out["full"] = True
        locks = st["locks"]
        if locks:
            out.update(update_regions(node, data, locks, full=locks == model.ALL_LOCKS, _pending=False))
        tok = _keep_frozen(node.parm(PARM_REGIONS).evalAsGeometry())
        _set_pending(node, tok, [])     # the split it stands on, not "": a redo puts back the value of undo time
    return out


def ensure_split(node) -> dict:
    """The split is current before something reads it (a no-op when it is)."""
    if node is None or node.parm(config.SPLIT_PENDING_PARM) is None:
        return {}
    return catch_up_split(node) if not split_pending(node)["valid"] else {}


def split_now_needed(node) -> bool:
    """Something the node shows reads the split: a lock that grows hair, or Color by Root area."""
    from apps.houdini import grooming_root_area
    return grooming_root_area.view_wanted(node) or _grows_any(node, read_data(node))


def after_view_change(node) -> None:
    """A view, an undo or a redo may now read a split left to catch up: catch up now when it does, else later."""
    parm = node.parm(config.SPLIT_PENDING_PARM) if node is not None else None
    if parm is None or not parm.eval() or split_pending(node)["valid"]:
        return
    if split_now_needed(node):
        ensure_split(node)
    else:
        _catch_up_later(node)


def _hook_node(node) -> None:
    """Houdini's own undo / redo (Ctrl+Z in the viewport) changes `split_pending` without the panel: it is handled as
    a view change, from Houdini's loop."""
    hooked = getattr(sys, "_mono_grooming_split_hooked", None)
    if hooked is None:
        hooked = set()
        sys._mono_grooming_split_hooked = hooked
    if node.sessionId() in hooked:
        return

    def changed(event_type, **kw):
        pt, nd = kw.get("parm_tuple"), kw.get("node")
        if pt is None or nd is None or pt.name() != config.SPLIT_PENDING_PARM:
            return
        try:
            import hdefereval
            hdefereval.executeDeferred(lambda nid=nd.sessionId(): _after_id(nid))
        except ImportError:
            pass
    node.addEventCallback((hou.nodeEventType.ParmTupleChanged,), changed)
    hooked.add(node.sessionId())


def _after_id(nid: int) -> None:
    from apps.houdini import grooming_adapter as ga
    node = hou.nodeBySessionId(nid)
    if node is not None:
        ga.after_view_change(node)


_CATCH_UP = {"timer": None, "nodes": set()}


def _catch_up_later(node) -> None:
    """Catch up after SPLIT_CATCH_UP_MS with nothing else written (restarted by each deferred write), from Qt's
    loop; never while a mouse button is held (a drag). Also hooks the save (`_before_save`)."""
    _hook_save()
    _CATCH_UP["nodes"].add(node.sessionId())
    if not hou.isUIAvailable():
        return
    _hook_node(node)
    try:
        from PySide6 import QtCore, QtWidgets
    except ImportError:
        from PySide2 import QtCore, QtWidgets
    t = _CATCH_UP["timer"]
    if t is None:
        t = QtCore.QTimer()
        t.setSingleShot(True)

        def fire():
            if QtWidgets.QApplication.mouseButtons():
                t.start(config.SPLIT_CATCH_UP_MS)
                return
            catch_up_all()
        t.timeout.connect(fire)
        _CATCH_UP["timer"] = t
    t.start(config.SPLIT_CATCH_UP_MS)


def catch_up_all() -> None:
    """Every node with a split left to catch up (the idle timer, a save)."""
    ids, _CATCH_UP["nodes"] = set(_CATCH_UP["nodes"]), set()
    for nid in ids:
        node = hou.nodeBySessionId(nid)
        if node is None:
            continue
        try:
            ensure_split(node)
        except hou.Error:
            pass


def _before_save(event_type) -> None:
    """A scene is saved with its split caught up (every MONO Grooming node, the module as it is now)."""
    if event_type != hou.hipFileEventType.BeforeSave:
        return
    from apps.houdini import grooming_adapter as ga
    t = ga._node_type()
    for node in (t.instances() if t is not None else ()):
        try:
            ga.ensure_split(node)
        except hou.Error:
            pass


def _hook_save() -> None:
    if getattr(sys, "_mono_grooming_save_hook", False):
        return
    hou.hipFile.addEventCallback(_before_save)
    sys._mono_grooming_save_hook = True


def _split_updates(node) -> bool:
    """`update_regions` will split (and so write the data with its stale note cleared): the node holds a split by the
    current rule (`grooming_root_area.update` returns "none" otherwise)."""
    parm = node.parm(PARM_REGIONS)
    frozen = parm.evalAsGeometry() if parm is not None else None
    return (frozen is not None and bool(frozen.intrinsicValue("pointcount"))
            and root_area_rule(frozen) >= config.ROOT_AREA_RULE)


def _regions_by_older_rule(node) -> bool:
    """The node holds a split made by an older rule (`config.ROOT_AREA_RULE`), which `update_regions` leaves alone until
    Update regions."""
    parm = node.parm(PARM_REGIONS)
    frozen = parm.evalAsGeometry() if parm is not None else None
    return (frozen is not None and bool(frozen.intrinsicValue("pointcount"))
            and root_area_rule(frozen) < config.ROOT_AREA_RULE)


# what of a lock the split reads (Root area: root, oval, group, Spread, Take; `grooming_root_area` also finds a changed
# lock by its inputs), and what moves its mesh (a shape edit anywhere along the lock: its `owner_dist` is measured again)
_SPLIT_SETTINGS = ("root_spread_cm", "overlap_strength", "overlap_edge", "overlap_stack", "width_mult", "depth_mult")
_SPLIT_FIELDS = ("group", "root_flip", "excluded", "spine", "handles", "curve", "width_cm", "depth_cm", "taper",
                 "width_ramp", "depth_ramp", "tilt", "widths", "depths")


def _split_fingerprints(data: model.GroomData) -> dict[int, tuple]:
    out = {}
    for lk in data.locks:
        s = data.resolve(lk.id)
        out[lk.id] = (tuple(repr(getattr(lk, f, None)) for f in _SPLIT_FIELDS),
                      tuple(s.get(k) for k in _SPLIT_SETTINGS), repr(data.resolve_section(lk.id)))
    return out


def _split_inputs_changed(node, data: model.GroomData) -> set[int]:
    """Locks of `data` (and locks gone from it) whose split inputs differ from the data stored on the node; empty
    when the node has no split yet."""
    parm = node.parm(PARM_REGIONS)
    if parm is None or not parm.eval():
        return set()
    try:
        before = view_data(node)    # t199 OL2: read only, no copy (read(node), legacy None, missed the kept groom)
    except Exception:    # an unreadable older store: the edit's own marks decide
        return set()
    a, b = _split_fingerprints(before), _split_fingerprints(data)
    return {lid for lid in set(a) | set(b) if a.get(lid) != b.get(lid)}


def undo(node, redo: bool = False) -> str:
    """Houdini's undo (or redo) of the last step, from the panel: with the panel focused, Ctrl+Z never
    reaches Houdini's hotkeys. Returns the step's label, "" when there was none."""
    labels = hou.undos.redoLabels() if redo else hou.undos.undoLabels()
    if not labels:
        return ""
    if redo:
        hou.undos.performRedo()
    else:
        hou.undos.performUndo()
    after_view_change(node)    # t169f: an undo past a catch-up names the split from before it
    return labels[0]


def write_data_live(node, data: model.GroomData) -> None:
    """Store `groom_data` with no undo step: the ticks of a slider drag. The drag's release writes the
    final value with write_data, after putting the value from before the drag back, so one undo returns
    to where the drag started."""
    data.clamp_numbers()
    with hou.undos.disabler():
        grooming_store.store(node, data)


def drag_carry(node, scale: dict | None) -> bool:
    """The panel's Width / Depth drag drawn (t160): {lock: (width, depth) x of the value before the drag}, None
    ends it (after the release's write, so the hair it drew stays until the new hair is there); nothing is written or cooked (`grooming_carry.panel_preview`). False: no viewer to draw in."""
    from apps.houdini import grooming_carry
    return grooming_carry.panel_preview(node, scale)


def lock_infos(node) -> list[LockInfo]:
    """From the cooked spines: id, name, group, root, length, width, thick, twist, strands, region area.
    Widths and thicknesses are measured (SPINES_LOCKS); root and length are the spine's after the edit (v0.2b:
    an edited lock's length is the edited one), and a drawn lock is read from SPINES (it has no measured spine)."""
    geo = _cooked(node, NODE_SPINES_LOCKS)
    after = _cooked(node, NODE_SPINES)
    scalp, area, floating = _region_areas(node)
    ovals = _oval_areas(node, after)
    infos = []
    rows: dict[int, dict] = {}
    # v0.2b: the root and length after the edit, and the drawn locks (in SPINES only)
    edited_at: dict[int, tuple] = {}
    drawn_prims = []
    if after.findPrimAttrib(config.ATTR_EDITED) is not None or after.findPrimAttrib(ATTR_DRAWN) is not None:
        for prim in after.iterPrims():
            lid = prim.intAttribValue(config.ATTR_LOCK_ID)
            if lid < 0:
                continue
            if after.findPrimAttrib(ATTR_DRAWN) is not None and prim.intAttribValue(ATTR_DRAWN):
                drawn_prims.append(prim)
            elif after.findPrimAttrib(config.ATTR_EDITED) is not None and prim.intAttribValue(config.ATTR_EDITED):
                edited_at[lid] = (tuple(prim.attribValue("root")), prim.floatAttribValue("length"))
    # W3: each spine's points read in bulk (prim.points() and a floatAttribValue per point were 0.1 s of every
    # panel release); the same float values in the same (vertex) order
    measured = _spine_point_values(geo)
    # note 49: each lock's root oval as the network's root_oval wrote it on SPINES (after the edit, drawn locks too)
    root_fp = {}
    for prim in after.iterPrims():
        lid = prim.intAttribValue(config.ATTR_LOCK_ID)
        if lid >= 0:
            root_fp[lid] = _root_frame(after, prim)
    unit_cm = float(node.evalParm("unit_cm"))
    drawn_vals = _spine_point_values(after) if drawn_prims else []
    for prim, table in [(p, measured) for p in geo.iterPrims()] + [(p, drawn_vals) for p in drawn_prims]:
        lid = prim.intAttribValue(config.ATTR_LOCK_ID)
        if lid < 0:
            continue
        widths, thicks, twists = table[prim.number()]
        a = area.get(lid, 0.0)
        # note 49: density x its skin, no section floor (as the HDA's region_frame); the root oval for the warning. A lock
        # held to its root oval (Spread 0) grows on the oval's free skin, not on the prims it owns
        grow = ovals.get(lid, a)
        strands = logic.lock_strands(prim.floatAttribValue("density"), grow)
        fw, fd, _ax, _tn = root_fp.get(lid, (0.0, 0.0, None, None))
        root_cm2 = logic.oval_cm2(fw, fd, unit_cm)
        root = tuple(prim.attribValue("root"))
        length = prim.floatAttribValue("length")
        if lid in edited_at:
            root, length = edited_at[lid]
        # region_frame's footprint (note 49: its root oval; the layers' estimate takes the larger half as a radius)
        rows[lid] = {"strands": strands, "root": root, "foot": 0.5 * max(fw, fd)}
        infos.append(LockInfo(
            id=lid, name=prim.stringAttribValue(config.ATTR_NAME), group=prim.stringAttribValue(config.ATTR_GROUP),
            root=root, length=length,  # type: ignore[arg-type]
            width=sum(widths) / max(len(widths), 1), thick=sum(thicks) / max(len(thicks), 1),
            twist=twists[-1] if twists else 0.0,
            strands=int(round(strands)), region_area_cm2=a, grow_cm2=grow,
            floating_cm2=floating.get(lid, 0.0),
            auto_strands=int(round(strands)), root_cm2=root_cm2, few_strands=logic.few_strands(a, root_cm2),
        ))
    # density layers (v0.2a): what the network grows under them. Its automatic roots are kept by the layers'
    # keep where they end up (an estimate of that share, `lock_layer_counts`), and the layers scatter their
    # own roots on its skin (the exact count the network is given)
    cache, sid = hair_cache(), node.sessionId()

    def auto_roots(lock_id):       # the lock's automatic roots as the loop last laid them out, full density
        return cache.latest(sid, lock_id, AUTO_MODE + "hair")

    for lid, (keep, add) in grooming_masks.lock_layer_counts(node, scalp, rows, auto_roots).items():
        for k, info in enumerate(infos):
            if info.id == lid:
                n = int(round(rows[lid]["strands"] * keep + add))
                infos[k] = replace(info, strands=n, layer_strands=int(round(add)), keep_share=float(keep),
                                   mask_share=n / max(rows[lid]["strands"], 1e-9), layered=True)
    # the cook's strand limits (limits.held_factors), as lock_keys applies them: the counts the panel shows
    for k, f in enumerate(limits.held_factors([1.0] * len(infos), [i.strands for i in infos])):
        if f < 1.0:
            infos[k] = replace(infos[k], strands=int(round(infos[k].strands * f)), held=True)
    return sorted(infos, key=lambda i: i.id)


# t199 P2: lock_infos' region-area pass, kept per node (session id -> (key, area, floating)) while what it reads is
# the same: 29 of lock_infos' 43 ms on Helen, paid on every panel refresh that reads it. The last few nodes only.
_REGION_AREAS: dict = {}
_REGION_AREAS_KEEP = 8


_OVAL_AREAS: dict = {}      # session id -> (key, {lock: cm2}), the last few nodes only (as _REGION_AREAS)


def _oval_areas(node, spines) -> dict[int, float]:
    """Per lock held to its root oval, the skin it grows on in cm2 (`build_hda.VEX_OVAL_COUNT`, region_frame's own
    rule); no other lock is in it. {} on a node built before the count. Kept while the split (`_region_area_key`: the
    ovals, owners and Exclusive locks are the split's) and the locks' groups are the same: the node reads the spines, so
    it would cook on every edit (0.7 s on Helen at the hair's own sample count)."""
    if node.node(NODE_OVAL_COUNT) is None:
        return {}

    def now():
        split = _region_area_key(node)
        return None if split is None else (split, tuple(spines.primIntAttribValues(config.ATTR_LOCK_ID)),
                                           tuple(spines.primStringAttribValues(config.ATTR_GROUP)))

    key = now()
    kept = _OVAL_AREAS.get(node.sessionId()) if key is not None else None
    if kept is not None and kept[0] == key:
        return kept[1]
    geo = _cooked(node, NODE_OVAL_COUNT)
    if geo.findPrimAttrib("oval_cm2") is None or geo.findPrimAttrib(config.ATTR_LOCK_ID) is None:
        return {}
    out = {lid: cm2 for lid, cm2 in zip(geo.primIntAttribValues(config.ATTR_LOCK_ID),
                                        geo.primFloatAttribValues("oval_cm2")) if lid >= 0 and cm2 >= 0}
    if key is not None and now() == key:        # Houdini handles Qt events mid-cook: keep only what one state gave
        _OVAL_AREAS.pop(node.sessionId(), None)
        _OVAL_AREAS[node.sessionId()] = (key, out)
        while len(_OVAL_AREAS) > _REGION_AREAS_KEEP:
            del _OVAL_AREAS[next(iter(_OVAL_AREAS))]
    return out


def _region_area_key(node):
    """What `_region_areas` reads, named by what makes it; None (nothing kept, the pass runs every time): no split, or a
    part not readable. Never SCALP_REGIONS' own cook: region_prims reads density from SPINES, so it cooks again on
    every edit. With a split, region_prims (VEX_REGION_PRIMS) gives each prim the owners and owner_dist of the
    frozen_regions point nearest its centre (a split without owner_dist leaves the fine scalp's own prim value) and
    its area from SCALP_FINE x unit_cm^2; mask_read and fx_read only add attributes. So: frozen_regions' and
    SCALP_FINE's cooks (session id and cook count: an older rule's split has no token, Fit to the new scalp moves the
    points under the same one), the split's token, SCALP_FINE's P and topology data ids, unit_cm, root_far_cm and the
    falloff. Without a split each prim's owner is the nearest spine root, which no key here names."""
    try:
        frozen = node.node("frozen_regions")
        fine = node.node(NODE_SCALP_FINE)
        if frozen is None or fine is None or not frozen.geometry().intrinsicValue("pointcount"):
            return None
        g = fine.geometry()
        parm = node.parm(PARM_REGIONS)
        return (node.sessionId(), frozen.sessionId(), frozen.cookCount(), fine.sessionId(), fine.cookCount(),
                _region_token(parm.evalAsGeometry() if parm is not None else None),
                tuple(g.findPointAttrib("P").dataId().vexAttribDataId()), tuple(g.topologyDataId().vexAttribDataId()),
                *_unit_far(node), config.ROOT_FAR_SOFT, logic.falloff)
    except Exception:       # an older build or Houdini: the pass runs every time, as before
        return None


def _unit_far(node) -> tuple[float, float]:
    """unit_cm and root_far_cm (config.ROOT_FAR_CM on a node built before the parm), as the region-area pass reads."""
    unit = float(node.evalParm("unit_cm"))
    far = float(node.evalParm("root_far_cm")) if node.parm("root_far_cm") is not None else config.ROOT_FAR_CM
    return unit, far


def _region_areas(node):
    """lock_infos' region-area pass: SCALP_REGIONS cooked (returned, lock_infos reads it again), and per lock its skin
    in cm2 and its skin under floating mesh. Kept per node while `_region_area_key` is the same before SCALP_REGIONS
    cooks, after it and after the reads: Houdini handles Qt events mid-cook, so a parm written meanwhile makes it
    read the prims as before and keep nothing. The caller only reads the dicts and works out strands (density x area)
    on every call."""
    held = _region_area_key(node)
    scalp = _cooked(node, NODE_SCALP_REGIONS)
    area: dict[int, float] = {}   # a shared prim counts 1/share for each of its owners
    floating: dict[int, float] = {}   # skin under floating mesh, weighted by the falloff (region_join far_w)
    if scalp.findPrimAttrib(ATTR_LOCK_OWNERS) and scalp.findPrimAttrib("area_cm2"):
        key = held if held is not None and _region_area_key(node) == held else None
        kept = _REGION_AREAS.get(node.sessionId()) if key is not None else None
        if kept is not None and kept[0] == key:
            return scalp, kept[1], kept[2]
        # bulk reads: one attribValue call per scalp prim (24k on Helen) cost 2 s on every panel refresh
        owners = scalp.primIntListAttribValues(ATTR_LOCK_OWNERS)
        areas = scalp.primFloatAttribValues("area_cm2")
        dists = scalp.primFloatListAttribValues(ATTR_OWNER_DIST) if scalp.findPrimAttrib(ATTR_OWNER_DIST) else None
        unit, far = _unit_far(node)
        for k, (own, a) in enumerate(zip(owners, areas)):
            for j, lid in enumerate(own):
                area[lid] = area.get(lid, 0.0) + a / len(own)
                if dists is not None and j < len(dists[k]) and dists[k][j] >= 0 and far > 0:
                    w = logic.falloff(dists[k][j] * unit, far, config.ROOT_FAR_SOFT)
                    if w > 0:
                        floating[lid] = floating.get(lid, 0.0) + w * a / len(own)
        if key is not None and _region_area_key(node) == key:
            _REGION_AREAS.pop(node.sessionId(), None)
            _REGION_AREAS[node.sessionId()] = (key, area, floating)
            while len(_REGION_AREAS) > _REGION_AREAS_KEEP:
                del _REGION_AREAS[next(iter(_REGION_AREAS))]
    return scalp, area, floating


def _spine_point_values(g) -> list[tuple[list, list, list]]:
    """Per prim of a spine geometry: its points' lock width, thickness and twist in vertex order (what
    prim.points() and floatAttribValue give, read in bulk); 0.0 where an attribute is missing."""
    n_prims = g.intrinsicValue("primitivecount")
    if not n_prims:
        return []
    import numpy as np
    vertex_prim, vertex_point = grooming_masks._vertex_tables(g)
    order = np.argsort(vertex_prim, kind="stable")
    per_prim = np.split(vertex_point[order], np.cumsum(np.bincount(vertex_prim, minlength=n_prims))[:-1])
    cols = []
    for name in (config.ATTR_LOCK_WIDTH, config.ATTR_LOCK_THICK, config.ATTR_LOCK_TWIST):
        cols.append(g.pointFloatAttribValues(name) if g.findPointAttrib(name) is not None
                    else (0.0,) * g.intrinsicValue("pointcount"))
    out = []
    for pts in per_prim:
        idx = pts.tolist()
        out.append(tuple([col[i] for i in idx] for col in cols))
    return out


def _pieces(node) -> tuple[list[MeshPiece], list[str]]:
    geo = _cooked(node, NODE_SPINES_RAW)
    mesh_names = _prim_values(geo, "mesh_name", "s") or [""] * len(geo.iterPrims())
    names = unique_names(mesh_names)
    roots = _prim_values(geo, "root", "v")
    lengths = _prim_values(geo, "length", "f")
    dirs = _prim_values(geo, "direction", "v")
    idx = _prim_values(geo, "piece", "i")
    pieces = [MeshPiece(index=idx[i], name=names[i], root=roots[i], length=lengths[i], direction=dirs[i])
              for i in range(len(idx))]
    groups = [group_id_from_mesh_name(mesh_names[i]) if mesh_names[i] and not names[i] else DEFAULT_GROUP
              for i in range(len(idx))]
    return pieces, groups


def _crumbs(geo, unit_cm: float) -> tuple[list[bool], list[tuple[str, float, tuple]]]:
    """Per spine prim of `geo` whether its piece is a crumb, and (mesh name, spine cm, root) of each crumb."""
    lengths = _prim_values(geo, "length", "f")
    flags = logic.crumb_flags(lengths, unit_cm)
    if not any(flags):
        return flags, []
    names = _prim_values(geo, "mesh_name", "s") or [""] * len(flags)
    roots = _prim_values(geo, "root", "v")
    return flags, [(names[i], lengths[i] * unit_cm, tuple(roots[i])) for i, c in enumerate(flags) if c]


def strand_width_mm(node) -> float:
    """The node's Strand width (parm `strand_width`, scene units) in mm."""
    return float(node.evalParm("strand_width")) * _unit_cm(node) * 10.0


def _unit_cm(node) -> float:
    return float(node.evalParm("unit_cm")) if node.parm("unit_cm") is not None else 100.0


def _stored_crumb_ids(geo, flags: Sequence[bool], data: model.GroomData) -> list[int]:
    """The lock ids the data holds for crumb pieces (a Detect from before the rule)."""
    if not any(flags):
        return []
    names = unique_names(_prim_values(geo, "mesh_name", "s") or [""] * len(flags))
    pieces = list(zip(names, _prim_values(geo, "root", "v"), _prim_values(geo, "length", "f")))
    ids = assign_pieces(pieces, mesh_locks(data))
    return [lid for lid, c in zip(ids, flags) if c and lid >= 0]


def _winding(node, assign_geo, unit_cm: float) -> list[tuple[str, float, float]]:
    """(lock name, spine cm, spine length / mesh bbox diagonal) of the locks whose spine winds (`logic.winds`)."""
    import numpy as np
    pieces = node.node("pieces")
    if pieces is None:
        return []
    mesh = pieces.geometry()
    # t199 OL19: each piece's box in bulk (a loop over every point took 150 ms on Helen), as that loop's min / max
    # kept it: a NaN counts only on the piece's first point. Read as 64-bit, the values the per-point reads gave
    of_point = np.frombuffer(mesh.pointIntAttribValuesAsString("piece", int_type=hou.numericData.Int64), np.int64)
    at = np.frombuffer(mesh.pointFloatAttribValuesAsString("P", float_type=hou.numericData.Float64), np.float64)
    lo: dict[int, list[float]] = {}
    hi: dict[int, list[float]] = {}
    if len(of_point):
        order = np.argsort(of_point, kind="stable")
        ks, P = of_point[order], at.reshape(-1, 3)[order]
        cut = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1]])
        nan0 = np.isnan(P[cut])
        mins = np.where(nan0, np.nan, np.fmin.reduceat(P, cut, axis=0))
        maxs = np.where(nan0, np.nan, np.fmax.reduceat(P, cut, axis=0))
        for k, a, b in zip(ks[cut].tolist(), mins.tolist(), maxs.tolist()):
            lo[k], hi[k] = a, b
    spines = _cooked(node, NODE_SPINES_RAW)
    names = {i: n for i, n in zip(_prim_values(assign_geo, "piece", "i"), _prim_values(assign_geo, "name", "s"))}
    out = []
    for prim, k, length in zip(spines.prims(), _prim_values(spines, "piece", "i"), _prim_values(spines, "length", "f")):
        size = math.dist(lo[k], hi[k]) if k in lo else 0.0
        if size <= 0.0 or length / size <= config.WINDING_LEN_OVER_SIZE:
            continue
        turn = logic.spine_turn([tuple(v.point().position()) for v in prim.vertices()])
        if logic.winds(turn, length / size) and names.get(k):
            out.append((names[k], length * unit_cm, length / size))
    return out


def detect(node) -> DetectReport:
    """Detect locks from the hair mesh, match ids against the JSON (logic.match_locks), write the JSON. Refused
    (RuntimeError, nothing written) while no hair mesh is wired: every lock of the mesh would go missing."""
    if not hair_wired(node):
        raise RuntimeError(config.NO_HAIR_MESH_TEXT)
    pieces, groups = _pieces(node)
    data = read_data(node)
    geo = _cooked(node, NODE_SPINES_RAW)
    flags, _found = _crumbs(geo, _unit_cm(node))
    stored = _stored_crumb_ids(geo, flags, data)
    if any(flags):   # a crumb is not a lock: no match, no new lock
        pieces = [p for p, c in zip(pieces, flags) if not c]
        groups = [g for g, c in zip(groups, flags) if not c]
    # only the hair mesh's locks are matched to its pieces: a drawn lock has none (v0.2b)
    locks = [lk for lk in mesh_locks(data) if lk.id not in stored]
    report = logic.match_locks(pieces, locks, data.next_lock_id())
    asset = asset_from_scene(hou.hipFile.basename())
    new = apply_detect(data, pieces, groups, report, asset=asset, crumb_ids=stored, unit_cm=_unit_cm(node))
    first_split = node.parm(PARM_REGIONS) is not None and node.parm(PARM_REGIONS).evalAsGeometry() is None
    with hou.undos.group(UNDO_PREFIX + "Detect locks"):
        write_data(node, new, UNDO_PREFIX + "Detect locks")
        # v0.3.x Measured (the user's pick 2026-12-08, "Chi khi bam"): Detect never measures; only the artist's
        # Measure locks does, so a scene stays byte for byte as it was until someone measures
        if first_split and new.locks:
            # no split to keep yet: "regions out of date" right after the first Detect only asked for a
            # click every artist had to learn (review t48 P2-6); later Detects never re-split silently
            split_regions(node)
    report.floating = floating_roots(node)
    c = report.counts
    if not data.locks and not data.orphans:
        _status(f"{config.HDA_LABEL}: found {len(pieces)} locks" + (", regions split" if first_split else ""))
    else:
        _status(f"{config.HDA_LABEL}: {len(pieces)} locks - ok {c['ok']}, to check {c['unsure']}, "
                f"new {c['new']}, missing {c['orphaned']}"
                + (" - " + logic.floating_text(report.floating) if report.floating else ""))
    return report


def _head_move(node):
    """(rotation, rest centre, centre now) of the animated scalp against the rest scalp while the node shows the shot
    (row vectors: (p - rest centre) @ rotation + centre now), None at rest."""
    import numpy as np
    p = node.parm("shot_deform")
    if p is None or not p.eval() or not animated_scalp(node)["ok"]:
        return None
    a, b = (np.frombuffer(_cooked(node, n).pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(float)
            for n in ("IN_SCALP", NODE_ANIM_SCALP))
    ca, cb = a.mean(0), b.mean(0)
    u, _s, vt = np.linalg.svd((a - ca).T @ (b - cb))
    return u @ np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt))]) @ vt, ca, cb


def locks_box(node, lock_ids: Sequence[int] | None):
    """The box of these locks' spines in the node's space (None: every lock), where the shot puts the head while the
    node shows the shot; None without a lock."""
    import numpy as np
    geo = _cooked(node, NODE_SPINES)
    want = None if lock_ids is None else {int(i) for i in lock_ids}
    pts = [v.point().position() for prim, lid in zip(geo.iterPrims(), geo.primIntAttribValues(config.ATTR_LOCK_ID))
           if want is None or lid in want for v in prim.vertices()]
    if not pts:
        return None
    P = np.array(pts, float).reshape(-1, 3)
    move = _head_move(node)
    if move is not None:
        turn, rest, now = move
        P = (P - rest) @ turn + now
    return hou.BoundingBox(*P.min(0), *P.max(0))


def frame_locks(node, lock_ids: Sequence[int] | None) -> None:
    """Frame these locks (their spines, in world space) in the Scene Viewer, None: every lock. No undo."""
    viewer = _scene_viewer()
    if viewer is None:
        return
    box = locks_box(node, lock_ids)
    if box is None:
        return
    xf = node.parent().worldTransform() if hasattr(node.parent(), "worldTransform") else None
    if xf is not None:
        corners = [hou.Vector3(x, y, z) * xf for x in (box.minvec()[0], box.maxvec()[0])
                   for y in (box.minvec()[1], box.maxvec()[1]) for z in (box.minvec()[2], box.maxvec()[2])]
        box = hou.BoundingBox(*corners[0], *corners[0])
        for c in corners[1:]:
            box.enlargeToContain(c)
    viewer.curViewport().frameBoundingBox(box)


def preflight(node) -> dict:
    """What can make the groom wrong without an error (review t48 P1-1 / P1-2): mesh pieces Detect has not
    matched to a lock (they grow nothing and are not published), and inputs that break the units: a scalp
    whose size in cm (unit_cm) is not a head's, a scalp without uv, an object transformed or scaled.
    Crumbs of the mesh (`logic.crumb_flags`) are no locks: warned about, not counted as undetected.
    {"undetected": int, "warnings": [str]}."""
    out: dict = {"undetected": 0, "warnings": []}
    assign = node.node("assign_locks")
    if assign is not None:
        try:
            assign.cook()
            geo = assign.geometry()
            ids = geo.primIntAttribValues(config.ATTR_LOCK_ID)
            flags, found = _crumbs(geo, _unit_cm(node))
            out["undetected"] = sum(1 for k, i in enumerate(ids) if i < 0 and not (found and flags[k]))
            if found:
                stored = _stored_crumb_ids(geo, flags, read_data(node))
                out["warnings"].append(logic.crumb_text(found, len(stored)))
            winding = _winding(node, geo, _unit_cm(node))
            if winding:
                out["warnings"].append(logic.winding_text(winding))
        except hou.Error:
            pass
    scalp = node.node("IN_SCALP")
    try:
        g = scalp.geometry() if scalp is not None else None
    except hou.Error:
        g = None
    if g is not None and len(g.iterPrims()):
        unit = float(node.evalParm("unit_cm")) if node.parm("unit_cm") is not None else 100.0
        size_cm = max(g.boundingBox().sizevec()) * unit
        lo, hi = config.SCALP_SIZE_CM
        if not lo <= size_cm <= hi:
            out["warnings"].append(f"the scalp measures {size_cm:,.3g} cm across (a head is {lo}-{hi} cm):"
                                   f" check Units (cm per scene unit, now {unit:g})")
        if g.findVertexAttrib("uv") is None and g.findPointAttrib("uv") is None:
            out["warnings"].append("the scalp has no uv")
    obj = node.parent()
    try:
        xf = obj.worldTransform() if hasattr(obj, "worldTransform") else None
    except hou.Error:
        xf = None
    if xf is not None and not xf.isAlmostEqual(hou.hmath.identityTransform()):
        out["warnings"].append(f"{obj.name()} is moved or scaled: the groom is made in its own space, so"
                               " density and widths follow its scale")
    problem = deform_problem(node)   # output 1 deforms by itself: a refused anim would cache the rest groom
    if problem:
        out["warnings"].append(problem)
    elif problem == "" and node.node("RIG_TOPO") is not None:
        st = shot_status(node)       # v0.4 W5: locks left at rest in a shot from the rig mesh
        if st["rig"] and st["line"]:
            out["warnings"].append("Animated rig mesh: " + st["line"])
    return out


def floating_roots(node) -> list[tuple[str, float]]:
    """(name, cm) of each lock whose mesh root edge lies over config.ROOT_GAP_CM off the skin (`root_gap`
    on the spines, the root end the user chose)."""
    geo = _cooked(node, NODE_SPINES_LOCKS)
    if geo.findPrimAttrib("root_gap") is None:
        return []
    unit = node.evalParm("unit_cm")
    names = _prim_values(geo, config.ATTR_NAME, "s")
    gaps = _prim_values(geo, "root_gap", "f")
    ids = _prim_values(geo, config.ATTR_LOCK_ID, "i")
    return [(n, g * unit) for n, g, i in zip(names, gaps, ids) if i >= 0 and g * unit > config.ROOT_GAP_CM]


def _roots_on_skin(roots: dict[int, tuple[float, float, float]],
                   centroids: list[tuple[float, float, float]], scalp=None, with_normals: bool = False):
    """Each root moved to the nearest scalp prim centre: a cap whose root end lies on another cap sits
    ~1 cm off the skin (Helen hair_base_08/11/17), so its footprint (0.7 cm) covered no skin, the cap
    beneath took it, and the first quarter of the cap grew no hair. `with_normals` (note 49): also each root's skin
    normal there (that prim's normal in `scalp`), returned as a second dict."""
    normals: dict[int, tuple[float, float, float]] = {}
    if not centroids:
        return (roots, {lid: (0.0, 1.0, 0.0) for lid in roots}) if with_normals else roots
    import numpy as np
    c = logic._as_points(np, centroids)
    out = {}
    memo = getattr(centroids, "memo", None)     # a root's prim, kept per scalp (logic.ScalpList)
    for lid, r in roots.items():
        key = ("skin", tuple(float(v) for v in r))
        i = memo.get(key) if memo is not None else None
        if i is None:
            i = int(np.argmin(((c - np.asarray(r, dtype=float)) ** 2).sum(axis=1)))
            if memo is not None:
                if len(memo) > 4096:
                    memo.clear()
                memo[key] = i
        out[lid] = tuple(float(v) for v in c[i])
        if with_normals:
            normals[lid] = tuple(scalp.prim(i).normal()) if scalp is not None else (0.0, 1.0, 0.0)
    return (out, normals) if with_normals else out


def _root_frame(spines, prim) -> tuple[float, float, tuple, tuple]:
    """A spine prim's root section as the network's root_oval wrote it (note 49): (Width, Depth, the width axis
    turned by the tilt, the tangent), scene units. Before root_oval cooked (an old HDA): the first point's own."""
    if spines.findPrimAttrib("fp_w") is not None:
        return (prim.floatAttribValue("fp_w"), prim.floatAttribValue("fp_d"), tuple(prim.attribValue("fp_axis")),
                tuple(prim.attribValue("fp_tan")))
    pts = prim.points()
    if len(pts) < 2:
        return (0.0, 0.0, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    p0, p1 = pts[0].position(), pts[1].position()
    return (pts[0].floatAttribValue(config.ATTR_LOCK_WIDTH), pts[0].floatAttribValue(config.ATTR_LOCK_THICK),
            tuple(pts[0].attribValue("lock_axis")), tuple(p1 - p0))


def split_regions(node) -> None:
    """Update regions: split the whole skin again by the Root area rule (v0.4, `grooming_root_area`: each lock's root
    oval plus its Spread along the skin, Share / Take) and freeze it, clear `regions_stale`. One undo step. Frozen as
    one point per fine scalp prim with `lock_owners` (int array), the locks reaching it (`root_area_reach`),
    `owner_weight` where Strength x mask divide the density unevenly, and the detail `root_area_rule`
    (config.ROOT_AREA_RULE)."""
    data = read_data(node)
    with hou.undos.group(UNDO_PREFIX + "Update regions"):
        res = update_regions(node, data, model.ALL_LOCKS, full=True)
    regions = node.parm(PARM_REGIONS).evalAsGeometry()
    owners = regions.pointIntListAttribValues(ATTR_LOCK_OWNERS) if regions is not None else []
    grown = {lid for own in owners for lid in own}
    shared = sum(1 for own in owners if len(own) > 1)
    bare = sum(1 for own in owners if not own)
    _status(f"{config.HDA_LABEL}: regions updated for {len(grown)}/{len(data.locks)} locks, {len(owners)} skin"
            f" prims, {shared} shared, {bare} bare" + (f" ({res['s']:.2f} s)" if res.get("s") else ""))


def update_regions(node, data: model.GroomData, changed, full: bool = False, _pending: bool = True) -> dict:
    """Note 30 by the Root area rule (v0.4, `grooming_root_area.update`): after locks were added, deleted, or had their
    root, root oval, group, Spread or Take / Share changed, split again only the skin those locks reach
    now or reached before (the same owners as a full split: a lock's root area depends only on its own root, oval,
    group and Spread). What the next edit needs is stored on the split (`root_area_reach`, `root_area_inputs`), never in
    memory, so the first edit after opening a scene, an undo or a redo update locally too. A full split when `full`,
    or the split has no reach lists yet or lies on another scalp. Nothing when there is no split yet or it was made
    with an older rule (Update regions stays the way to those). Call inside the edit's undo
    group; writes the regions and the data. Returns {"mode": "local" | "full" | "none", "points", "s", ...}.
    Python's cyclic garbage collector is paused meanwhile (its full collections cost 0.05-0.2 s at random, t144)."""
    import gc
    from apps.houdini import grooming_root_area
    if _pending and node.parm(config.SPLIT_PENDING_PARM) is not None:
        # t169f: what a Mesh display edit left to catch up is split with this one (after the split it applies to is
        # put back, should an undo have left another)
        st = split_pending(node)
        if not st["valid"]:
            if st["base"] != st["token"]:
                catch_up_split(node)
            elif st["locks"] == model.ALL_LOCKS or changed == model.ALL_LOCKS:
                changed = model.ALL_LOCKS
            else:
                changed = set(changed or ()) | set(st["locks"])
    was = gc.isenabled()
    gc.disable()
    try:
        out = grooming_root_area.update(node, data, changed, full=full)
    finally:
        if was:
            gc.enable()
    if _pending and node.parm(config.SPLIT_PENDING_PARM) is not None and node.parm(config.SPLIT_PENDING_PARM).eval():
        # only once a split was left to catch up on this node: before that the parm stays empty (valid whatever sets
        # `regions`), so a session that never defers (hython, a farm job) runs as before t169f
        frozen = node.parm(PARM_REGIONS).evalAsGeometry()
        _set_pending(node, _keep_frozen(frozen) if frozen is not None else "", [])
    update_regions.last = out
    return out


update_regions.last = {}


def _same_scalp(frozen, centroids) -> bool:
    """True while the frozen split's points are these prim centres (same scalp, same prim order)."""
    import numpy as np
    fp = np.frombuffer(frozen.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
    c = logic._as_points(np, centroids).astype(np.float32)
    return fp.shape == c.shape and bool(np.array_equal(fp, c))


def _new_frozen(centroids, owners, mesh_near):
    frozen = hou.Geometry()
    frozen.addAttrib(hou.attribType.Global, ATTR_ROOT_AREA_RULE, 0)
    # whorls: locks whose roots converge on one spot get extra roots packed there (build_hda root_spread)
    frozen.addArrayAttrib(hou.attribType.Global, ATTR_WHORL_LOCKS, hou.attribData.Int)
    frozen.addArrayAttrib(hou.attribType.Global, ATTR_WHORL_CENTRES, hou.attribData.Float)
    frozen.createPoints(centroids)
    frozen.addArrayAttrib(hou.attribType.Point, ATTR_LOCK_OWNERS, hou.attribData.Int)
    frozen.addAttrib(hou.attribType.Point, config.ATTR_LOCK_OWNER, config.NO_OWNER)
    # how high each owner's mesh lies over the prim (scene units, -1 unknown): the panel's "thin under
    # floating mesh" reads it without cooking region_mesh on every edit
    frozen.addArrayAttrib(hou.attribType.Point, ATTR_OWNER_DIST, hou.attribData.Float)
    # W3: the owners' mesh distances in bulk, the single owner in one call; the two arrays in one go too
    # (`set_point_arrays`: a call a point was 0.2 s of Helen's Update regions)
    dists = owner_dists(owners, mesh_near)
    frozen.setPointIntAttribValues(config.ATTR_LOCK_OWNER, [own[0] if own else config.NO_OWNER for own in owners])
    set_point_arrays(frozen, {ATTR_LOCK_OWNERS: owners, ATTR_OWNER_DIST: dists})
    return frozen


_ARRAY_TMP = "__mfx_arr"


def set_point_arrays(geo, values: dict, points: Sequence[int] | None = None) -> None:
    """Set point array attributes in bulk: {name: per point a list} for `points` (else every point, in order). Each
    attribute must exist already (`addArrayAttrib`); its type (int / float) decides how the values are stored. hou has
    no bulk setter for array attributes and `Point.setAttribValue` a point cost 3 us (Helen's Update regions: 122 k
    calls, 0.39 s); here the values go flat onto the detail with their offsets and one detail wrangle (a SOP verb, run
    once) gives each point its slice. The same values as a call a point: an int array stays int, a float array is
    stored at the attribute's own precision either way."""
    if not values:
        return
    import numpy as np
    n = geo.intrinsicValue("pointcount")
    rows = list(range(n)) if points is None else [int(i) for i in points]
    if not rows:
        return
    code = ['int rows[] = detail(0, "%s_rows");' % _ARRAY_TMP]
    made = [_ARRAY_TMP + "_rows"]
    geo.addArrayAttrib(hou.attribType.Global, _ARRAY_TMP + "_rows", hou.attribData.Int)
    geo.setGlobalAttribValue(_ARRAY_TMP + "_rows", rows)
    for k, (name, lists) in enumerate(values.items()):
        a = geo.findPointAttrib(name)
        if a is None:
            raise ValueError(f"no point attribute {name}")
        is_int = a.dataType() == hou.attribData.Int
        lists = list(lists)
        if len(lists) != len(rows):
            raise ValueError(f"{name}: {len(lists)} lists for {len(rows)} points")
        counts = np.fromiter(map(len, lists), np.int64, len(lists))
        off = np.zeros(len(lists) + 1, np.int64)
        np.cumsum(counts, out=off[1:])
        flat = np.fromiter(itertools.chain.from_iterable(lists), np.int64 if is_int else np.float64, int(off[-1]))
        vn, on = f"{_ARRAY_TMP}_v{k}", f"{_ARRAY_TMP}_o{k}"
        geo.addArrayAttrib(hou.attribType.Global, vn, hou.attribData.Int if is_int else hou.attribData.Float)
        geo.addArrayAttrib(hou.attribType.Global, on, hou.attribData.Int)
        geo.setGlobalAttribValue(vn, flat.tolist())
        geo.setGlobalAttribValue(on, off.tolist())
        made += [vn, on]
        t = "int" if is_int else "float"
        code.append('{ %s v[] = detail(0, "%s"); int o[] = detail(0, "%s");' % (t, vn, on)
                    + ' for (int r = 0; r < len(rows); r++) setpointattrib(0, "%s", rows[r], v[o[r]:o[r + 1]]); }'
                    % name)
    verb = hou.sopNodeTypeCategory().nodeVerb("attribvop")      # an Attribute Wrangle is this verb with a snippet
    verb.setParms({"bindclass": 0, "vexsrc": 3, "vexsnippet": "\n".join(code)})
    out = hou.Geometry()
    verb.execute(out, [geo])
    for name in made:
        out.findGlobalAttrib(name).destroy()
    geo.clear()
    geo.merge(out)




_ADJACENCY: dict = {}     # the last scalp's touching prims: (prim count, vertex tables' hash) -> logic.Adjacency


_SCALP: dict = {}   # the fine scalp as last read: (node, SCALP_FINE, its cook count, P digest) -> its tables


def _scalp_info(node, scalp, has_group: bool) -> dict:
    """The fine scalp's vertex tables, prim centres and groups (`_prim_centres`) and a digest of what region_mesh reads
    of it, kept while SCALP_FINE has not cooked again and its points are where they were (a lock edit leaves it alone:
    0.3 s of every local update on Goat's 95 k prims)."""
    import hashlib
    import numpy as np
    P = scalp.pointFloatAttribValuesAsString("P")
    inner = _inner(node, NODE_SCALP_FINE)
    key = (node.sessionId(), inner.sessionId(), inner.cookCount(), has_group, hashlib.sha1(P).hexdigest())
    if _SCALP.get("key") == key:
        return _SCALP["info"]
    vprim, vpoint = grooming_masks._vertex_tables(scalp)
    centroids, groups = _prim_centres(scalp, has_group, (vprim, vpoint))
    # kept with their arrays: logic reads them as arrays in many places (logic.ScalpList)
    centroids = logic.ScalpList(centroids, np.asarray(centroids, dtype=np.float64).reshape(-1, 3))
    groups = logic.ScalpList(groups, np.asarray(list(groups), dtype=object))
    h = hashlib.sha1(P + vprim.tobytes() + vpoint.tobytes())
    if scalp.findPointAttrib(config.ATTR_GROUP) is not None:
        h.update("\0".join(scalp.pointStringAttribValues(config.ATTR_GROUP)).encode())
    info = {"vt": (vprim, vpoint), "centroids": centroids, "groups": groups, "digest": h.digest(),
            "cache": {}}    # logic's per-scalp cache (overlap_owners' root distances)
    _SCALP.clear()
    _SCALP.update(key=key, info=info)
    return info


def _scalp_adjacency(scalp, centroids, vt=None):
    """The fine scalp's prims that share a point (`logic.Adjacency`, links as long as their centres lie apart): the
    skin Root spread walks along. Kept for the same scalp (its vertex tables unchanged)."""
    import hashlib
    import numpy as np
    n = len(centroids)
    if not n:
        return None
    vprim, vpoint = vt if vt is not None else grooming_masks._vertex_tables(scalp)
    key = (n, hashlib.sha1(vprim.tobytes() + vpoint.tobytes()).hexdigest())
    got = _ADJACENCY.get("key") == key and _ADJACENCY.get("adj")
    if got and np.array_equal(_ADJACENCY["centroids"], logic._as_points(np, centroids)):
        return got
    order = np.lexsort((vprim, vpoint))
    vp, vr = vpoint[order], vprim[order]
    pairs = []
    start = np.concatenate([[0], np.nonzero(np.diff(vp))[0] + 1, [len(vp)]])
    size = np.diff(start)
    for k in range(2, int(size.max()) + 1 if len(size) else 0):
        # every pair of prims meeting at a point with exactly k prims
        at = start[:-1][size == k]
        for a in range(k):
            for b in range(a + 1, k):
                pairs.append(np.stack([vr[at + a], vr[at + b]], axis=1))
    pairs = np.concatenate(pairs) if pairs else np.zeros((0, 2), dtype=np.int64)
    adj = logic.Adjacency(n, pairs, centroids)
    _ADJACENCY.clear()
    _ADJACENCY.update(key=key, adj=adj, centroids=np.asarray(centroids, dtype=np.float64))
    return adj


def _prim_centres(scalp, has_group: bool, vt=None):
    """Per prim of a polygon geometry its centre (the mean of its points, summed in vertex order as the per-prim
    loop it replaces did) and the `group` of its first point, read in bulk (the loop made ~250 k hou calls on Helen's
    fine scalp: 3.6 s of every Update regions and of a drawn lock's delete)."""
    import numpy as np
    n = scalp.intrinsicValue("primitivecount")
    if not n:
        return [], []
    P = np.frombuffer(scalp.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(np.float64)
    vprim, vpoint = vt if vt is not None else grooming_masks._vertex_tables(scalp)
    order = np.argsort(vprim, kind="stable")
    vprim, vpoint = vprim[order], vpoint[order]
    counts = np.bincount(vprim, minlength=n)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    pts = P[vpoint]
    # sums per prim strictly in vertex order, one vertex slot at a time: the same floats as the old loop, bit for bit
    # (np.add.reduceat did not add in order: 4e-19 off, which may flip a footprint test)
    sums = np.zeros((n, 3))
    for k in range(int(counts.max()) if n else 0):
        has_k = counts > k
        sums[has_k] = sums[has_k] + pts[starts[has_k] + k]
    cen = sums / np.maximum(counts, 1)[:, None]
    centroids = [tuple(float(c) for c in row) for row in cen]
    if has_group:
        names = scalp.pointStringAttribValues(config.ATTR_GROUP)
        groups = [names[vpoint[st]] if c else "" for st, c in zip(starts, counts)]
    else:
        groups = [""] * n
    return centroids, groups


def _mesh_near(near) -> "logic.MeshNear":
    """`region_mesh`'s per-prim (mesh_dist, mesh_lock) lists as one logic.MeshNear, read in bulk."""
    import itertools
    import numpy as np
    dists = near.primFloatListAttribValues("mesh_dist")
    locks = near.primIntListAttribValues("mesh_lock")
    # t169: the lengths by map(len) (a generator a prim and an all() over them were ~0.03 s an edit)
    nd = np.fromiter(map(len, dists), np.int64, len(dists))
    nk = np.fromiter(map(len, locks), np.int64, len(locks))
    same = bool(np.array_equal(nd, nk))
    counts = nd if same else np.minimum(nd, nk)
    if len(dists) and same and int(counts.min()) == int(counts.max()):
        # every prim lists every lock (Helen: 61 each): one 2D array, no generator over 1.5 M entries
        return logic.MeshNear(np.asarray(dists, np.float64).reshape(-1), np.asarray(locks, np.int64).reshape(-1), counts)
    if same:
        n = int(counts.sum())
        d = np.fromiter(itertools.chain.from_iterable(dists), np.float64, n)
        k = np.fromiter(itertools.chain.from_iterable(locks), np.int64, n)
    else:   # zip's rule: the shorter list of a prim decides
        d = np.fromiter((x for dd, kk in zip(dists, locks) for x in dd[:len(kk)]), np.float64, int(counts.sum()))
        k = np.fromiter((x for dd, kk in zip(dists, locks) for x in kk[:len(dd)]), np.int64, int(counts.sum()))
    return logic.MeshNear(d, k, counts)


def owner_dists(owners, mesh_near) -> list[list[float]]:
    """Per point, each owner's mesh distance from `mesh_near` (-1 where the owner is not listed; a lock listed twice:
    its last entry, as the dict it replaces kept), in bulk."""
    import numpy as np
    mn = mesh_near if isinstance(mesh_near, logic.MeshNear) else logic.MeshNear.from_lists(mesh_near)
    n = len(owners)
    if not n:
        return []
    pt_of = np.repeat(np.arange(n, dtype=np.int64), np.diff(mn.start))
    span = int(max(int(mn.lock.max()) if len(mn.lock) else 0,
                   max((max(o) for o in owners if o), default=0))) + 2
    keys = pt_of * span + (mn.lock + 1)
    if len(keys) < 2 or bool(np.all(keys[1:] > keys[:-1])):
        uk, ud = keys, mn.dist          # region_mesh lists each lock once, in order: already sorted and unique
    else:
        # the last entry of each (point, lock): unique on the reversed keys keeps the first seen there
        uk, first = np.unique(keys[::-1], return_index=True)
        ud = mn.dist[::-1][first]
    counts = [len(o) for o in owners]
    q_pt = np.repeat(np.arange(n, dtype=np.int64), counts)
    q_l = np.fromiter((lid for o in owners for lid in o), np.int64, sum(counts))
    q = q_pt * span + (q_l + 1)
    at = np.searchsorted(uk, q)
    at_c = np.minimum(at, max(len(uk) - 1, 0))
    hit = (at < len(uk)) & (uk[at_c] == q) if len(uk) else np.zeros(len(q), bool)
    vals = np.where(hit, ud[at_c] if len(uk) else 0.0, -1.0).tolist()
    out, a = [], 0
    for c in counts:
        out.append([float(v) for v in vals[a:a + c]])
        a += c
    return out


def set_display(node, mode: str, color_by: str, preview: float = config.PREVIEW_FRACTION) -> None:
    """`mode` in mesh/guide/hair_preview/hair; `color_by` in lock/group/root area (Root area: the skin coloured by who
    grows there and the root ovals, drawn over the viewers by `grooming_root_area.set_view`); `preview` = hair_preview
    fraction."""
    if mode not in config.DISPLAY_MODES or color_by not in config.COLOR_BY:
        raise ValueError(f"display {mode!r} / colour by {color_by!r}")
    with hou.undos.group(UNDO_PREFIX + "Display"):
        node.parm(PARM_DISPLAY).set(config.DISPLAY_MODES.index(mode))
        node.parm(PARM_COLOR_BY).set(config.COLOR_BY.index(color_by))
        node.parm(PARM_PREVIEW).set(float(preview))
    after_view_change(node)        # t169f: Hair or Color by Root area read the split
    from apps.houdini import grooming_root_area
    grooming_root_area.set_view(node, color_by == "root_area")


def display_modes(node, lock_ids: Sequence[int]) -> dict[int, str]:
    """{lock: the Display it is drawn in} (its own, its group's, else the node's drawn mode, `carry.lock_mode`); a lock
    not in the data is left out."""
    from tools.fx.grooming import carry
    data = read_data(node)
    p = node.parm(PARM_DISPLAY_EFF) or node.parm(PARM_DISPLAY)
    node_mode = config.DISPLAY_MODES[int(p.eval())] if p is not None else "hair"
    out: dict[int, str] = {}
    for lid in lock_ids:
        lk = data.lock(int(lid))
        if lk is None:
            continue
        g = data.group(lk.group)
        out[int(lid)] = carry.lock_mode(lk.display, g.display if g is not None else None, node_mode)
    return out


def shown_as_mesh(node, lock_ids: Sequence[int]) -> bool:
    """B7' item 14: every one of these locks is drawn as its mesh now (its own Display, its group's, else the node's
    drawn mode): an Edit points drag then shows the made mesh live (nothing of the hair cooks in that view)."""
    ids = [int(i) for i in lock_ids]
    if not ids:
        return False
    modes = display_modes(node, ids)
    return len(modes) == len(ids) and all(m == "mesh" for m in modes.values())


def set_isolate(node, lock_ids: Sequence[int] | None) -> None:
    """Show only `lock_ids` (None or empty: back to every shown lock). A temporary view: no undo step,
    cleared when the scene is loaded again (the HDA's OnLoaded), the eyes underneath stay as they are.
    Only those locks cook; isolated locks are drawn even when their eye is off."""
    with hou.undos.disabler():
        node.parm(PARM_ISOLATE).set(format_isolate(lock_ids))
    after_view_change(node)


def isolate_ids(node) -> list[int]:
    """The isolated locks, [] when nothing is isolated."""
    return parse_isolate(node.evalParm(PARM_ISOLATE))


def deform_state(node) -> tuple[bool, bool]:
    """(an animated hair mesh is wired in, Shot deform is on)."""
    wired = len(node.inputs()) > 2 and node.inputs()[2] is not None
    p = node.parm("shot_deform")
    return wired, bool(p.eval()) if p is not None else True


def anim_mismatch_text(anim_points: int, rest_points: int, bad_points: int = 0) -> str:
    """Why the shot deform is refused, "" when it can run: the animated hair mesh must have the rest hair
    mesh's points (another count would move the wrong points), all finite at this frame (`bad_points`: inf / NaN,
    a broken cache frame). The same words as the HDA's warnings."""
    if anim_points == rest_points and rest_points > 0:
        if bad_points > 0:
            return f"Anim hair mesh: {bad_points} points not finite at this frame: no deform"
        return ""
    if anim_points <= 0:
        return "Anim hair mesh: no prims named like the rest hair mesh: no deform"
    return f"Anim hair mesh: {anim_points} points, rest hair mesh {rest_points}: no deform"


def deform_problem(node) -> str:
    """With an animated hair mesh wired in: why the deform does not run ("" when it does). Cooks the anim
    input's hair (ANIM_HAIR) once; call it when the deform is turned on, not per frame. v0.4 W5: an animated RIG
    mesh (it carries groom_id) drives the hair by its tubes instead; then only "every lock at rest" is a problem
    (`shot_status`' line says it), a few locks at rest are the shot's line, not a refusal."""
    if not (len(node.inputs()) > 2 and node.inputs()[2] is not None):
        return ""
    if not hair_wired(node):    # t151: the anim hair mesh is matched to the rest one, which is not there
        return "Anim hair mesh: no rest hair mesh wired: no deform"
    anim, rest = node.node("ANIM_HAIR"), node.node("IN_HAIR")
    try:
        ga, gr = anim.geometry(), rest.geometry()
    except (AttributeError, hou.Error):
        return ""
    if ga is None or gr is None:
        return ""
    bad = int(ga.attribValue("bad_points")) if ga.findGlobalAttrib("bad_points") is not None else 0
    text = anim_mismatch_text(len(ga.iterPoints()), len(gr.iterPoints()), bad)
    if text and not bad:
        st = shot_status(node)
        if st["rig"]:
            return "" if st["moving"] else ("Animated rig mesh: " + (st["line"] or "no lock follows its tube"))
    return text


def set_shot_deform(node, on: bool) -> None:
    """Shot deform on / off: a view choice, no undo step; in the UI a scene opens with it off
    (OnLoaded); without a UI it stays as saved."""
    p = node.parm("shot_deform")
    if p is not None:
        with hou.undos.disabler():
            p.set(int(bool(on)))
        after_view_change(node)
        try:   # turned on or off mid-playback: the While playing display follows at once
            playing = hou.isUIAvailable() and hou.playbar.isPlaying()
        except (AttributeError, hou.Error):
            playing = False
        _set_playing(node, playing_flag(playing, _deforming(node)))


_DRAG_HOLD: dict = {}      # (node session id, lock, auto slot) -> the automatic roots' key of the drag's first tick


def set_drag_preview(node, lock_ids: Sequence[int] | None, factor: float = 1.0) -> None:
    """While a slider drags: these locks grow at `factor` of their strands (1: their real count,
    `logic.drag_factor`) with DRAG_SEGMENTS points a strand; the rest keep their display. None clears it
    (the release grows them in full). No undo step, never saved (OnLoaded clears it), never during
    publish. A node built before drag_factor grows them at the preview fraction."""
    p = node.parm(PARM_DRAG_PREVIEW)
    if p is None:
        return
    sid = node.sessionId()
    for k in [k for k in _DRAG_HOLD if k[0] == sid]:      # a drag starts or ends: its kept roots go
        del _DRAG_HOLD[k]
    with hou.undos.disabler():
        p.set(format_isolate(lock_ids))
        f = node.parm(PARM_DRAG_FACTOR)
        if f is not None and abs(f.eval() - float(factor)) > 1e-9:
            f.set(float(factor))


def xray_opacity(node) -> float:
    """Alpha per strand of the locks out of focus (config.GHOST_ALPHA on an HDA without the parm)."""
    p = node.parm(PARM_XRAY)
    return float(p.eval()) if p is not None else config.GHOST_ALPHA


def set_xray_opacity(node, alpha: float) -> None:
    """The panel's X-ray strength: a view choice, no undo step, no lock regrows (a ghost copy per lock and
    alpha is made once and kept)."""
    p = node.parm(PARM_XRAY)
    if p is not None and abs(p.eval() - float(alpha)) > 1e-6:
        with hou.undos.disabler():
            p.set(float(alpha))


def shade_on(node) -> bool:
    """Quick shade is on (False on an HDA without the parm)."""
    p = node.parm(config.SHADE_PARM)
    return p is not None and bool(p.eval())


def set_shade(node, on: bool) -> None:
    """Quick shade on / off (t166): every lock drawn as strands at its width in the hair look. A view state like
    X-ray: no undo step, cleared by OnLoaded, no lock regrows."""
    p = node.parm(config.SHADE_PARM)
    if p is not None and bool(p.eval()) != bool(on):
        with hou.undos.disabler():
            p.set(1 if on else 0)


def shade_overlay(node) -> float:
    """How much of the lock colour shows over the hair colour (0 hair colour only, 1 lock colour only)."""
    p = node.parm(config.SHADE_OVERLAY_PARM)
    return float(p.eval()) if p is not None else config.SHADE_OVERLAY_DEFAULT


def set_shade_overlay(node, amount: float) -> None:
    """The overlay chip: a view state, no undo step."""
    p = node.parm(config.SHADE_OVERLAY_PARM)
    v = min(max(float(amount), 0.0), 1.0)
    if p is not None and abs(p.eval() - v) > 1e-6:
        with hou.undos.disabler():
            p.set(v)


def shade_look(node) -> dict:
    """The groom's Quick shade look: {parm: value} (a colour as a 3-tuple), the defaults where a parm is missing;
    `config.SHADE_RAMP_KEY` the node's colour ramp (t191), None for none (the classic profile)."""
    p = node.parm(config.SHADE_RAMP_PARM)
    out = {config.SHADE_RAMP_KEY: shade_ramp.from_text(p.unexpandedString()) if p is not None else None}
    for name, (_label, default, _lo, _hi) in config.SHADE_LOOK.items():
        t = node.parmTuple(name)
        if t is None:
            out[name] = default
        elif isinstance(default, tuple):
            out[name] = tuple(float(x) for x in t.eval())
        else:
            out[name] = float(t.eval()[0])
    return out


def set_shade_look(node, **values) -> list[str]:
    """Set parts of the look, one undo step for the call ("MONO Grooming: Hair look"); a name outside
    config.SHADE_LOOK or a value that is not finite raises ValueError before anything is set. Returns what changed.
    t191: `shade_ramp=` a ramp (`shade_ramp.clean`; one it cannot clean raises) or None (the classic profile)."""
    import math
    clean = {}
    ramp_text = None
    if config.SHADE_RAMP_KEY in values:
        ramp = values.pop(config.SHADE_RAMP_KEY)
        cleaned = shade_ramp.clean(ramp) if ramp is not None else None
        if ramp is not None and cleaned is None:
            raise ValueError(f"not a colour ramp: {ramp!r}")
        ramp_text = shade_ramp.to_text(cleaned)
    for name, v in values.items():
        if name not in config.SHADE_LOOK:
            raise ValueError(f"not a hair look setting: {name}")
        _label, default, lo, hi = config.SHADE_LOOK[name]
        vals = tuple(v) if isinstance(default, tuple) else (v,)
        if len(vals) != (3 if isinstance(default, tuple) else 1):
            raise ValueError(f"{name}: wrong number of values")
        vals = tuple(float(x) for x in vals)
        if not all(math.isfinite(x) for x in vals):
            raise ValueError(f"{name}: not a finite number")
        clean[name] = tuple(min(max(x, lo), hi) for x in vals)
    changed = []
    with hou.undos.group(UNDO_PREFIX + "Hair look"):
        p = node.parm(config.SHADE_RAMP_PARM) if ramp_text is not None else None
        if p is not None and p.unexpandedString() != ramp_text:
            p.set(ramp_text)
            changed.append(config.SHADE_RAMP_KEY)
        for name, vals in clean.items():
            t = node.parmTuple(name)
            if t is None or all(abs(a - b) < 1e-7 for a, b in zip(t.eval(), vals)):
                continue
            t.set(vals)
            changed.append(name)
    return changed


def others_mode(node) -> str:
    """How the locks out of focus are drawn (config.OTHERS_MODES); Outline on an HDA without the parm (P7 D)."""
    p = node.parm(config.OTHERS_PARM)
    if p is None:
        return "Outline"
    i = int(p.eval())
    return config.OTHERS_MODES[i] if 0 <= i < len(config.OTHERS_MODES) else config.OTHERS_DEFAULT


def set_others_mode(node, mode: str) -> None:
    """The panel's choice for the locks out of focus: a view state, no undo step, no lock regrows."""
    if mode not in config.OTHERS_MODES:
        raise ValueError(f"others mode {mode!r}: one of {', '.join(config.OTHERS_MODES)}")
    p = node.parm(config.OTHERS_PARM)
    i = config.OTHERS_MODES.index(mode)
    if p is not None and int(p.eval()) != i:
        with hou.undos.disabler():
            p.set(i)


def edit_xray(node) -> bool:
    p = node.parm(config.EDIT_XRAY_PARM)
    return bool(p.eval()) if p is not None else False


def set_edit_xray(node, on: bool) -> None:
    """The panel's X-ray of the edited locks (the points state draws them over everything): view state, no undo."""
    p = node.parm(config.EDIT_XRAY_PARM)
    if p is not None and bool(p.eval()) != bool(on):
        with hou.undos.disabler():
            p.set(1 if on else 0)


def set_focus(node, lock_ids: Sequence[int] | None) -> None:
    """The panel's selection: those locks keep their colour, the others are drawn see-through and grey
    (None: every lock in its colour). It replaces Houdini's selection highlight, which painted the
    selected lock over in one colour: the viewport selection of this node is cleared. A view state:
    no undo step, never saved (OnLoaded clears it), no lock recooks."""
    p = node.parm(PARM_FOCUS)
    if p is None:
        return
    text = format_isolate(lock_ids)
    with hou.undos.disabler():
        if p.eval() != text:
            p.set(text)
        viewer = _scene_viewer()
        try:
            sel = viewer.currentGeometrySelection() if viewer is not None else None
            if sel is not None and node in sel.nodes() and any(s.selectionString(node.geometry())
                                                               for s in sel.selections()):
                viewer.setCurrentGeometrySelection(hou.geometryType.Primitives, (node,), (
                    hou.Selection(hou.geometryType.Primitives),))
        except hou.Error:
            pass   # no active selector (a view state): nothing is highlighted there


def set_carried(node, lock_ids: Sequence[int] | None) -> None:
    """The hair of these locks is left out of the display: a drag draws it on the new spine itself
    (`grooming_carry`). A view state as focus: no undo step, never saved, no lock's hair cooks (None: drawn again)."""
    p = node.parm(PARM_CARRIED)
    text = format_isolate(lock_ids)
    if p is not None and p.eval() != text:
        with hou.undos.disabler():
            p.set(text)


def coloured_hair(node, lock_ids: Sequence[int]) -> dict:
    """{lock: its strands in its colour} as `cook_hair_packed` last made them, from the cache; nothing is cooked."""
    sop = node.node("hair_packed")
    cd_attr = {1: "group_cd", 3: "whorl_cd"}.get(int(node.evalParm("color_by")), "lock_cd")
    want, cache, out = {int(i) for i in lock_ids}, hair_cache(), {}
    for lid, _name, _g, sp in _cached_hair(sop, with_prim=True):
        if lid in want:
            cd = tuple(round(c, 4) for c in sp.attribValue(cd_attr))
            g = cache.get(node.sessionId(), lid, sp.stringAttribValue("cache_mode") + "#cd",
                          f"{sp.stringAttribValue('cache_key')}|{cd}")
            if g is not None:
                out[lid] = g
    return out


def carried_ids(node) -> list[int]:
    p = node.parm(PARM_CARRIED)
    return parse_isolate(p.eval()) if p is not None else []


def focus_ids(node) -> list[int]:
    """The locks in focus, [] when every lock is drawn in its colour."""
    p = node.parm(PARM_FOCUS)
    return parse_isolate(p.eval()) if p is not None else []


def set_strands(node, lock_ids: Sequence[int] | str | None) -> None:
    """Draw these locks as their strands (None: every lock packed; STRANDS_ALL: the whole groom). The
    viewport draws a packed lock's strands as a flat band of one width; unpacked, it draws each strand's
    width, thinning to the tip. A view state like isolate: no undo step, cleared when the scene is loaded
    again. It changes no lock's hair, only how `hair_packed` hands it to the viewport."""
    p = node.parm(PARM_STRANDS)
    if p is None:
        return
    if lock_ids == STRANDS_ALL:
        text = STRANDS_ALL
    else:
        text = format_isolate(sorted(set(int(i) for i in (lock_ids or ()))))
    if p.eval() != text:
        with hou.undos.disabler():
            p.set(text)


def strands_all(node) -> bool:
    """The whole groom is drawn as strands (set_strands(node, STRANDS_ALL))."""
    p = node.parm(PARM_STRANDS)
    return p is not None and p.eval().strip() == STRANDS_ALL


def cook_display(node) -> None:
    """Cook the node now when the viewport draws it, so the panel's loading line covers the wait (the
    viewport would cook it on its next draw anyway). A cook error stays on the node."""
    after_view_change(node)       # t169f: a view that reads the split catches it up first
    try:
        if node.isDisplayFlagSet() and node.parent().isDisplayFlagSet():
            node.cook()
    except hou.OperationFailed:
        pass


def strand_ids(node) -> list[int]:
    """The locks drawn as strands by id, [] when every lock is packed or all are (strands_all)."""
    p = node.parm(PARM_STRANDS)
    if p is None or p.eval().strip() == STRANDS_ALL:
        return []
    return parse_isolate(p.eval())


def _set_lock_flag(node, lock_ids: Iterable[int], field_name: str, value: bool, label: str) -> int:
    data = read_data(node)
    want = set(int(i) for i in lock_ids)
    names, ids = [], []
    for lk in data.locks:
        if lk.id in want and getattr(lk, field_name) != bool(value):
            setattr(lk, field_name, bool(value))
            names.append(lk.name or f"lock {lk.id}")
            ids.append(lk.id)
    changed = len(names)
    if changed:
        # the lock's root moves, or it stops taking scalp: the regions near it are split again (note 30)
        who = names[0] if changed == 1 else f"{changed} locks"
        data.mark_stale(f"{who}: {label.lower()}", ids)
        write_data(node, data, UNDO_PREFIX + label)
    return changed


_WHORL_OPS = ("make", "add", "remove", "delete", "rename")


def edit_whorls(node, op: str, lock_ids: Iterable[int] = (), whorl_id: int | None = None, name: str = "") -> dict:
    """Whorls tagged by hand (the user, 2026-12-09: no detection): `op` make (a new whorl of these locks, named "Whorl
    N" unless `name`), add (these locks into `whorl_id`), remove (these locks from theirs), delete (`whorl_id`; its
    locks stay, untagged), rename. A lock is in one whorl at most. One undo step, in which the split's whorl centres
    (the mean of each whorl's roots on the skin) follow; no lock is split again. Returns {"changed", "whorl", "locks",
    "message"}."""
    if op not in _WHORL_OPS:
        raise ValueError(f"whorl op {op!r}")
    from apps.houdini import grooming_root_area
    data = read_data(node)
    ids = [int(i) for i in lock_ids]
    names = lambda ls: (data.lock(ls[0]).name or f"lock {ls[0]}") if len(ls) == 1 else f"{len(ls)} locks"  # noqa: E731
    wid, locks, label = whorl_id, [], "Whorl"
    if op == "make":
        w = data.make_whorl(ids, name)
        wid, locks, label = w.id, list(w.locks), f"Made {w.name}"
        msg = f"{w.name}: {names(locks)} start round one centre (extra roots there)"
    elif op == "add":
        w = data.whorl(int(whorl_id)) if whorl_id is not None else None
        if w is None:
            raise ValueError("no such whorl")
        locks = data.add_to_whorl(w.id, ids)
        label, msg = f"Added to {w.name}", f"{names(locks)} added to {w.name}" if locks else f"Already in {w.name}"
    elif op == "remove":
        locks = data.remove_from_whorl(ids)
        label, msg = "Removed from whorl", f"{names(locks)} no longer in a whorl" if locks else "Not in a whorl"
    elif op == "delete":
        w = data.whorl(int(whorl_id)) if whorl_id is not None else None
        wname = w.name if w is not None else "whorl"
        locks = data.delete_whorl(int(whorl_id)) if whorl_id is not None else []
        label, msg = f"Deleted {wname}", f"Deleted {wname} (its locks stay, untagged)" if w is not None else "No such whorl"
    else:
        w = data.whorl(int(whorl_id)) if whorl_id is not None else None
        if w is None:
            raise ValueError("no such whorl")
        old = w.name
        new = data.rename_whorl(w.id, name)
        locks, label, msg = list(w.locks), "Renamed whorl", f"{old} renamed {new}" if new != old else ""
    changed = bool(locks) or op == "rename" and bool(msg)
    if changed:
        with hou.undos.group(UNDO_PREFIX + label):
            write_data(node, data, UNDO_PREFIX + label)
            if op != "rename" and not split_pending(node)["locks"]:
                grooming_root_area.refresh_whorls(node, data)
    return {"changed": changed, "whorl": wid, "locks": locks, "message": msg}


def set_root_flip(node, lock_ids: Iterable[int], flip: bool) -> int:
    """Root at the mesh piece's other end (`flip`) or back at the end nearer the scalp, for these locks.
    One undo step; kept through re-Detect; marks regions out of date. Returns how many locks changed."""
    return _set_lock_flag(node, lock_ids, "root_flip", flip, "Root flipped" if flip else "Root back at the scalp end")


def set_excluded(node, lock_ids: Iterable[int], excluded: bool) -> int:
    """Leave these locks out of the hair (no strands, not published) or take them back. Mesh and guide
    still show them. One undo step; kept through re-Detect; marks regions out of date (Update regions gives
    their scalp to the other locks). Returns how many locks changed."""
    return _set_lock_flag(node, lock_ids, "excluded", excluded, "Excluded from hair" if excluded else "Grows hair again")


def _scene_viewer():
    if not hou.isUIAvailable():
        return None
    return hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)


def _index_ranges(indices: Iterable[int]) -> str:
    """0 1 2 5 -> "0-2 5": a selection string Houdini resolves in C++, not one hou.Prim per item."""
    out, run = [], None
    for i in sorted(indices):
        if run and i == run[1] + 1:
            run[1] = i
        else:
            if run:
                out.append(f"{run[0]}-{run[1]}" if run[1] > run[0] else str(run[0]))
            run = [i, i]
    if run:
        out.append(f"{run[0]}-{run[1]}" if run[1] > run[0] else str(run[0]))
    return " ".join(out)


def _parse_ranges(text: str) -> list[int]:
    out: list[int] = []
    for part in text.split():
        if "-" in part:
            lo, hi = part.split("-", 1)
            if lo.isdigit() and hi.isdigit():
                out.extend(range(int(lo), int(hi) + 1))
        elif part.isdigit():
            out.append(int(part))
    return out


_LOCK_OF_PRIM: dict[int, tuple] = {}   # node session id -> (cookCount, lock_id per prim, frozen output)


def _lock_of_prim(node) -> tuple[list[int], "hou.Geometry"] | None:
    """lock_id of each output prim, read again only after the node has cooked again. The panel polls
    the viewport selection while Houdini handles events in the middle of a cook (Anim on: ~1.4 s), and
    node.geometry() there cooks the node inside its own cook: "Infinite recursion in evaluation", and
    the cook fails. needsToCook() cannot tell (it stays true on this node)."""
    count = node.cookCount()
    hit = _LOCK_OF_PRIM.get(node.sessionId())
    if hit is not None and hit[0] == count:
        return hit[1], hit[2]
    geo = node.geometry()
    if geo.findPrimAttrib(config.ATTR_LOCK_ID) is None:
        return None
    ids = list(geo.primIntAttribValues(config.ATTR_LOCK_ID))
    frozen = geo.freeze(read_only=True)   # shares the cooked data; resolves selection strings later
    _LOCK_OF_PRIM[node.sessionId()] = (node.cookCount(), ids, frozen)
    return ids, frozen


def selected_lock_ids(node) -> list[int]:
    """Locks whose spines, strands or mesh pieces are selected in the viewport (empty when none).
    Bulk reads: the panel polls this, and one hou.Prim per selected strand made every tick lag."""
    viewer = _scene_viewer()
    if viewer is None:
        return []
    try:
        sel = viewer.currentGeometrySelection()
    except hou.Error:
        return []
    if sel is None or node not in sel.nodes():
        return []
    read = _lock_of_prim(node)
    if read is None:
        return []
    lock_of_prim, geo = read
    ids: set[int] = set()
    for s in sel.selections():
        if s.selectionType() == hou.geometryType.Primitives:
            ids.update(lock_of_prim[i] for i in _parse_ranges(s.selectionString(geo)) if i < len(lock_of_prim))
        else:   # points: few in practice, take their prims
            for pt in s.points(geo):
                ids.update(p.intAttribValue(config.ATTR_LOCK_ID) for p in pt.prims())
    return sorted(i for i in ids if i >= 0)


def select_locks(node, ids: Iterable[int]) -> None:
    """Select those locks' primitives in the viewport (nothing without a UI)."""
    viewer = _scene_viewer()
    if viewer is None:
        return
    # Geometry selection exists only while the viewer shows the node's own network (inside the geo
    # object); at /obj level Houdini refuses it, so the panel's selection simply is not mirrored there.
    if viewer.pwd() != node.parent():
        return
    want = set(ids)
    geo = node.geometry()
    if geo.findPrimAttrib(config.ATTR_LOCK_ID) is None:
        return
    # one bulk read and a range string: a hou.Prim per strand (116 k on Helen) made each selection lag
    picked = [i for i, lid in enumerate(geo.primIntAttribValues(config.ATTR_LOCK_ID)) if lid in want]
    try:
        # no undo step: Houdini records a viewport selection, and the panel selects again after an edit
        # (the prim numbers of locks drawn as strands change), so Ctrl+Z undid that, not the edit
        with hou.undos.disabler():
            node.setCurrent(True, clear_all_selected=True)
            viewer.setCurrentGeometrySelection(hou.geometryType.Primitives, (node,), (
                hou.Selection(geo, hou.geometryType.Primitives, _index_ranges(picked)),))
    except hou.Error:
        # The viewer has no active selector (view state, not a select state): Houdini refuses with
        # "Not available in this context / no active selector found". The panel's selection simply is
        # not mirrored there; that is not an error the user has to see.
        pass


def display_state(node) -> tuple[str, str]:
    """The node's own display mode and colour-by, for the panel to show on open."""
    return (config.DISPLAY_MODES[node.evalParm(PARM_DISPLAY)], config.COLOR_BY[node.evalParm(PARM_COLOR_BY)])


def _existing_versions(hip_dir: str, asset: str) -> list[str]:
    usd0, _ = logic.publish_paths(hip_dir, asset, "v001")
    pub_dir = os.path.dirname(os.path.dirname(usd0))
    return sorted(os.listdir(pub_dir)) if os.path.isdir(pub_dir) else []


def publish_context(node) -> tuple[str, list[str]]:
    """(scene name without extension, versions already published) for logic.publish_version."""
    data = read_data(node)
    scene = hou.hipFile.basename()
    asset = data.asset or asset_from_scene(scene)
    return os.path.splitext(scene)[0], _existing_versions(os.path.dirname(hou.hipFile.path()), asset)


def publish_changes(node) -> str:
    """What the last publish has that this groom would not: renamed or gone group and lock prims (a note before
    Publish writes: lookdev materials bound there no longer reach the hair), "" when nothing is."""
    data = read_data(node)
    asset = data.asset or asset_from_scene(hou.hipFile.basename())
    return _prim_changes(data, os.path.dirname(hou.hipFile.path()), asset)


def published_prim(node, lock_id: int) -> tuple[str, str] | None:
    """(version, "<group>/<lock>") of lock `lock_id` in the last publish, None when it holds none (t247: a rename of a
    published lock says its materials need binding again)."""
    data = view_data(node)
    asset = data.asset or asset_from_scene(hou.hipFile.basename())
    hip_dir = os.path.dirname(hou.hipFile.path())
    usd0, _ = logic.publish_paths(hip_dir, asset, "v001")
    version, old = usd_paths.last_published(os.path.dirname(os.path.dirname(usd0)), _existing_versions(hip_dir, asset))
    path = old.locks.get(int(lock_id)) if old is not None else None
    return (version, path) if path else None


def _prim_changes(data: model.GroomData, hip_dir: str, asset: str) -> str:
    usd0, _ = logic.publish_paths(hip_dir, asset, "v001")
    folder = os.path.dirname(os.path.dirname(usd0))
    version, old = usd_paths.last_published(folder, _existing_versions(hip_dir, asset))
    return usd_paths.changes_text(version, old, usd_paths.prims_of(data))


SHOT_USER_DATA = "monofx_groom_shot"     # on a node `grooming_shot_work.bring_in` made: the shot and the character


def shot_of(node) -> dict:
    """{"root", "shot", "instance", ...} of a node the Shot page built, {} for any other."""
    try:
        info = json.loads(node.userData(SHOT_USER_DATA) or "{}")
    except (ValueError, hou.Error):
        return {}
    return info if isinstance(info, dict) else {}


def publish_refusal(node) -> str:
    """Why this node never publishes: it holds a shot's groom (changed there, wired to its anim), and Publish writes the
    asset's next version. "" for any other node."""
    info = shot_of(node)
    if not info:
        return ""
    return (f"this node is {info.get('instance', 'a character')} in shot {info.get('shot', '?')}: Publish writes the asset's"
            " groom, the Shot page caches this one")


def publish(node, version: str | None = None) -> PublishResult:
    """Write the asset groom USD and `vNNN/_grooming/` (grooming_data.json, publish.json); never overwrite.

    Every file goes to a temp name next to its final one and is renamed only once all are written
    (`logic.StagedFiles`, the USD last); a failure removes this publish's own temp files and the
    folders it made, so nothing half written is left and an earlier publish stays as it was.
    """
    refusal = publish_refusal(node)
    if refusal:
        return PublishResult(False, "", version or "", refusal)
    ensure_split(node)        # t169f: the published groom grows from the split as it stands now
    data = read_data(node)
    scene = hou.hipFile.basename()
    asset = data.asset or asset_from_scene(scene)
    hip_dir = os.path.dirname(hou.hipFile.path())
    note = ""
    try:
        if not version:
            version, note = logic.publish_version(os.path.splitext(scene)[0], _existing_versions(hip_dir, asset))
        usd, tool_dir = logic.publish_paths(hip_dir, asset, version)
        prim_changes = _prim_changes(data, hip_dir, asset)
        version = os.path.basename(os.path.dirname(usd))  # the normalised spelling (v7 -> v007)
    except (ValueError, OSError) as exc:
        return PublishResult(False, "", version or "", f"Cannot publish: {exc}")
    mesh_usd = logic.publish_mesh_path(usd, asset)
    rig_usd_path, rig_fbx_path = logic.publish_rig_paths(usd, asset)
    there = next((p for p in (usd, tool_dir, mesh_usd, rig_usd_path, rig_fbx_path) if os.path.exists(p)), None)
    if there is not None:
        return PublishResult(False, usd, version, f"{version} is already published, not overwritten: {there}")
    # v0.4 W4: the hair rig. P2: the scene's copy of the frozen record must be the newest publish's, or names could
    # change; refused before anything is written
    from apps.houdini import grooming_rig
    from tools.fx.grooming import rig as rig_rules
    published = None
    adopted = ""
    if grooming_rig.has_export(node):
        # W8 F1: a scene without the last publish's record (an undo of its step, the scene reopened as last saved)
        # takes it back when every chain still live in it finds its lock; else Publish stops and the review strip
        # offers "Use vNNN's bone names". Either way names never change silently (P2) and Publish never locks
        try:
            published = rig_rules.last_rig_map(os.path.dirname(os.path.dirname(usd)))
            taken = rig_rules.adoption(data.rig, data.rig_pending, published, [(lk.id, lk.name) for lk in data.locks])
        except ValueError as exc:
            return PublishResult(False, usd, version, f"Publish refused: {exc}")
        if taken is not None:
            if not taken.auto:
                return PublishResult(False, usd, version, f"Publish refused: {taken.ask_text()} (Publish's review "
                                                          "strip)")
            data = grooming_rig.adopt(node, data, taken)
            adopted = taken.done_text()
    with_rig = grooming_rig.has_export(node) and rig_rules.publish_has_rig(data.rig, [lk.excluded for lk in data.locks])
    if with_rig:
        refusal = rig_rules.publish_refusal(data.rig, published)
        if refusal:
            return PublishResult(False, usd, version, refusal)

    exporter = _inner(node, NODE_PUBLISH_USD)
    mesh_exporter = node.node(NODE_PUBLISH_MESH_USD) or next(
        (c for c in node.allSubChildren() if c.name() == NODE_PUBLISH_MESH_USD), None)
    staged = logic.StagedFiles()
    try:
        staged.make_dirs(tool_dir)
        usd_tmp = staged.stage(usd, last=True)
        with hou.undos.disabler():  # export settings are not an edit of the groom
            node.parm(PARM_PUBLISH_PATH).set(usd_tmp)
            try:
                # the Groom output's rest path: every lock not excluded, full hair, whatever the view
                hair = _cooked(node, NODE_GROOM_REST)
                strands = hair.intrinsicValue("primitivecount")
                exporter.parm("execute").pressButton()
            finally:
                node.parm(PARM_PUBLISH_PATH).set("")
        errors = exporter.errors()
        if errors or not os.path.isfile(usd_tmp):
            raise RuntimeError("; ".join(errors) or "USD export wrote no file")
        # B7': output 2 "Mesh" beside it (the hair mesh as groomed + the drawn locks' proxy cards), for modelling
        mesh_written = ""
        if mesh_exporter is not None and node.parm(PARM_PUBLISH_MESH_PATH) is not None:
            mesh_tmp = staged.stage(mesh_usd)
            with hou.undos.disabler():
                node.parm(PARM_PUBLISH_MESH_PATH).set(mesh_tmp)
                try:
                    mesh_exporter.parm("execute").pressButton()
                finally:
                    node.parm(PARM_PUBLISH_MESH_PATH).set("")
            merr = mesh_exporter.errors()
            if merr or not os.path.isfile(mesh_tmp):
                raise RuntimeError("mesh: " + ("; ".join(merr) or "USD export wrote no file"))
            mesh_written = mesh_usd
        rig_record = rig_summary = None
        if with_rig:
            rig_record, rig_summary = grooming_rig.export_files(
                node, data, version, staged, rig_usd_path, rig_fbx_path,
                os.path.join(tool_dir, rig_rules.RIG_MAP_NAME).replace("\\", "/"))
            # the publish's grooming_data.json is the scene as it stands after it: the record frozen, nothing pending
            data.rig, data.rig_pending = rig_record, []
        staged.write_text(os.path.join(tool_dir, "grooming_data.json").replace("\\", "/"), data.to_json())
        # the mask layers' painted values, so a later version (or another scene) can read them back
        mask_record = grooming_masks.publish_masks(node, staged, tool_dir)
        record = publish_record(asset, version, usd, hou.hipFile.path(), data, strands, node.path(),
                                hou.applicationVersionString(), masks=mask_record)
        record[usd_paths.RECORD_KEY] = usd_paths.prims_of(data).record()   # the next publish tells what changed
        from apps.houdini import grooming_shot_work
        record[shot_files.KIT_KEY] = grooming_shot_work.stage_kit(node, staged, tool_dir)   # F6: a shot is built from it
        record["mesh_usd"] = mesh_written       # B7': output 2 "Mesh", "" from a node built before it
        if with_rig:
            record["rig_usd"], record["rig_fbx"] = rig_usd_path, rig_fbx_path
        staged.write_text(os.path.join(tool_dir, "publish.json").replace("\\", "/"),
                          json.dumps(record, ensure_ascii=False, indent=1))
        staged.commit()
    except Exception as exc:  # noqa: BLE001 - reported to the panel, never a dialog
        left = staged.abort()
        msg = f"Publish {version} failed, nothing written: {logic.publish_error(exc)}"
        if left:
            msg += f" (could not remove {', '.join(left)})"
        return PublishResult(False, usd, version, msg)
    msg = f"Published {asset} {version}: {strands:,} strands, {len(data.locks)} locks"
    if rig_record is not None:
        # the scene's copy follows the publish (P2): one undo step, the groom itself unchanged. Kept an undo step on
        # purpose (W8 F1): the copy lives in the same parm as the groom, so any undo past this point brings an older
        # copy back whatever this step is; what keeps Publish open is that the next one takes the folder's record
        # back (`rig.adoption`), and an undo shows in Houdini's list what it took away
        with hou.undos.group(f"{config.HDA_LABEL}: Publish {version} (hair rig record)"):
            node.parm(config.DATA_PARM).set(data.to_json())
        msg += f", hair rig {rig_summary.text()}"
    if adopted:
        msg += f"; {adopted}"
    if data.regions_stale:
        msg += " (regions out of date)"
    if prim_changes:
        msg += f". Prims {prim_changes}"
    if note:
        msg += f". {note}"
    _status(f"{config.HDA_LABEL}: {msg}")
    return PublishResult(True, usd, version, msg, note=adopted)


# ---------------------------------------------------------------------------
# Called from inside the HDA
# ---------------------------------------------------------------------------

def on_button(node, action: str) -> None:
    """Parm button callbacks of the HDA: results go to the status bar, never a dialog."""
    try:
        if action == "detect":
            detect(node)
        elif action == "split_regions":
            split_regions(node)
        elif action == "publish":
            res = publish(node, node.evalParm(PARM_PUBLISH_VERSION).strip() or None)
            _status(f"{config.HDA_LABEL}: {res.message}", error=not res.ok)
    except Exception as exc:  # noqa: BLE001
        _status(f"{config.HDA_LABEL}: {action} failed: {exc}", error=True)


def cook_usd_paths(sop) -> None:
    """Python SOP before a groom USD export (Publish, a shot's cache): each strand's `usd_path`, "<group>/<lock>" of its
    lock (usd_paths.prims_of). `name`, the path attribute before, goes: it would become a primvar."""
    geo = sop.geometry()
    locks = usd_paths.prims_of(view_data(sop.parent())).locks
    ids = _prim_values(geo, config.ATTR_LOCK_ID, "i") or []
    unknown = sorted({i for i in ids if i not in locks})
    if unknown:
        raise hou.NodeError(f"hair of locks that are not in the groom data: {unknown[:5]}")
    geo.addAttrib(hou.attribType.Prim, usd_paths.ATTR, "")
    if ids:
        geo.setPrimStringAttribValues(usd_paths.ATTR, [locks[i] for i in ids])
    old = geo.findPrimAttrib("name")
    if old is not None:
        old.destroy()


def cook_assign(sop) -> None:
    """Python SOP "assign": lock_id, name, group, colours, visibility and resolved settings per spine."""
    top = sop.parent()
    geo = sop.geometry()
    data = view_data(top)     # t169 round 4: read only, no copy
    names = _prim_values(geo, "mesh_name", "s") or [""] * len(geo.iterPrims())
    uniq = unique_names(names)
    pieces = list(zip(uniq, _prim_values(geo, "root", "v"), _prim_values(geo, "length", "f")))
    flags, crumbs = _crumbs(geo, _unit_cm(top))
    ids = assign_pieces(pieces, mesh_locks(data), flags)   # a drawn lock (v0.2b) is never a mesh piece
    piece_ids = list(ids)       # t250: per piece, before measured locks are put in (inject_measured)
    # v0.4 W1: a measured lock grows from its record, not its piece (the same with input 1 unwired)
    if any(lk.is_measured for lk in data.locks):
        ids = inject_measured(geo, ids, data, grooming_store.measured_token(top))
    attrs = lock_display_attribs(data, ids)
    geo.addAttrib(hou.attribType.Prim, config.ATTR_LOCK_ID, -1)
    geo.setPrimIntAttribValues(config.ATTR_LOCK_ID, ids)
    for key in ("name", "group", "lock_match"):
        geo.addAttrib(hou.attribType.Prim, key, "")
        geo.setPrimStringAttribValues(key, attrs[key])
    for key in ("lock_cd", "group_cd", "whorl_cd", "shade_cd"):
        geo.addAttrib(hou.attribType.Prim, key, (0.0, 0.0, 0.0))
        geo.setPrimFloatAttribValues(key, [c for rgb in attrs[key] for c in rgb])
    for key in config.SHADE_COLOR_KEYS:   # t177: a lock's own look, -1 = the node's
        geo.addAttrib(hou.attribType.Prim, key, -1.0)
        geo.setPrimFloatAttribValues(key, attrs[key])
    ramp = geo.addArrayAttrib(hou.attribType.Prim, config.SHADE_RAMP_KEY, hou.attribData.Float, 1)   # t191
    for prim, values in zip(geo.prims(), attrs[config.SHADE_RAMP_KEY]):
        if values:
            prim.setAttribValue(ramp, values)
    for key, default in (("visible", 1), ("root_flip", 0), ("excluded", 0), ("row_display", -1), ("shade_set", 0),
                         (config.ATTR_STRAND_RAMP_N, 0)):
        geo.addAttrib(hou.attribType.Prim, key, default)
        geo.setPrimIntAttribValues(key, attrs[key])
    for key in model.SETTING_KEYS:
        geo.addAttrib(hou.attribType.Prim, key, 0.0)
        geo.setPrimFloatAttribValues(key, attrs[key])
    ramp = geo.addArrayAttrib(hou.attribType.Prim, config.ATTR_STRAND_RAMP, hou.attribData.Float, 1)
    for prim, values in zip(geo.prims(), attrs[config.ATTR_STRAND_RAMP]):
        if values:
            prim.setAttribValue(ramp, values)
    # v0.2b: each lock's control points (spine_edit bends its spine by them), and the drawn flag (0: of the mesh)
    edit = geo.addArrayAttrib(hou.attribType.Prim, config.ATTR_EDIT_CP, hou.attribData.Float, 1)
    for prim, values in zip(geo.prims(), edit_cp_values(data, ids)):
        if values:
            prim.setAttribValue(edit, values)
    # the redesign's tilt (radians a handle; [] = none, the network skips the turn)
    tilt = geo.addArrayAttrib(hou.attribType.Prim, config.ATTR_EDIT_TILT, hou.attribData.Float, 1)
    for prim, values in zip(geo.prims(), edit_tilt_values(data, ids)):
        if values:
            prim.setAttribValue(tilt, values)
    # B7': width / thickness per handle (multipliers; [] = none, edit_section leaves the lock as it was)
    widths, thicks = edit_section_values(data, ids)
    for name, rows in ((config.ATTR_EDIT_WIDTH, widths), (config.ATTR_EDIT_THICK, thicks)):
        attr = geo.addArrayAttrib(hou.attribType.Prim, name, hou.attribData.Float, 1)
        for prim, values in zip(geo.prims(), rows):
            if values:
                prim.setAttribValue(attr, values)
    # note 28: uneven handles' shares, only while some lock has them (no attribute: the groom as before, byte-equal)
    if any(lk.shares for lk in data.locks):
        attr = geo.addArrayAttrib(hou.attribType.Prim, config.ATTR_EDIT_SHARE, hou.attribData.Float, 1)
        for prim, values in zip(geo.prims(), edit_share_values(data, ids)):
            if values:
                prim.setAttribValue(attr, values)
    # t225: a measured lock's tip shares, the same way (tip_profile reads them)
    if any(lk.tipped for lk in data.locks):
        attr = geo.addArrayAttrib(hou.attribType.Prim, config.ATTR_EDIT_TIP, hou.attribData.Float, 1)
        for prim, values in zip(geo.prims(), edit_tip_values(data, ids)):
            if values:
                prim.setAttribValue(attr, values)
    geo.addAttrib(hou.attribType.Prim, ATTR_DRAWN, 0)
    cards = {lk.card for lk in data.locks if lk.drawn and lk.card}
    taken = sum(1 for i, pc in zip(piece_ids, pieces) if i == -1 and cards          # t250: drawn from its card
                and card_draw.card_hit(cards, pc[0], pc[1], _unit_cm(top)))
    missing = ids.count(-1) - len(crumbs) - taken
    if missing:
        sop.addWarning(f"{missing} locks are not in the groom data yet: press Detect locks")
    if crumbs:
        sop.addWarning(logic.crumb_text(crumbs, len(_stored_crumb_ids(geo, flags, data))))


# ---------------------------------------------------------------------------
# v0.4 W1: measured locks (docs/plans/grooming_v0_4.md, blocks "W1a model contract" and "W1")
# ---------------------------------------------------------------------------

# SPINES_RAW's point attributes a measured spine carries (name, default); the vectors are set from the record.
# A measured spine has no mesh lookup: its mesh_* extents are 0 and the network treats it as it treats a drawn lock
# (prim `measured` 1, piece -1); `mesh_piece` keeps the piece it was measured from for the readers of the modelled mesh
_MEASURED_FLOATS = (("curveu", 0.0), ("lock_width", 0.0), ("lock_thick", 0.0), ("lock_twist", 0.0), ("lock_flat", 1.0),
                    ("mesh_w", 0.0), ("mesh_alo", 0.0), ("mesh_ahi", 0.0), ("mesh_mlo", 0.0), ("mesh_mhi", 0.0),
                    ("meas_cx", 0.0), ("meas_cy", 0.0))
_MEASURED_VECTORS = ("tangentu", "lock_axis", "lock_minor")
ATTR_MEASURED = "measured"
ATTR_MESH_PIECE = "mesh_piece"
ATTR_RAILS = "rail_d"          # t165 round 3: a Loop record's rails on its spine prim (`model.Measured.rails`)
ATTR_RAIL_N = "rail_n"         # ... and their count (0: none), read per point where the array would be copied
ATTR_TIP_RINGS = "tipr_d"      # t245: the rings of a card's slanted end the same way (`model.Measured.tip_rings`)
ATTR_TIP_RING_N = "tipr_n"     # ... and their places a ring (0: none)


def _ensure(geo, kind, name: str, default):
    if (geo.findPointAttrib(name) if kind == hou.attribType.Point else geo.findPrimAttrib(name)) is None:
        geo.addAttrib(kind, name, default)


def inject_measured(geo, ids: list[int], data: model.GroomData, token=None) -> list[int]:
    """cook_assign (v0.4 W1): the spines of measured locks out, their records in. Every spine the mesh gave for a
    measured lock is deleted; one spine per measured lock is added after the others, in lock id order, from its
    record (the values SPINES_RAW had when it was measured, float32 exact), piece -1 and prim `measured` 1, so the
    lock grows from its guide and section only and the same with input 1 unwired. Returns the lock id per spine."""
    meas = {lk.id: lk for lk in data.locks if lk.is_measured}
    prims = list(geo.prims())
    pieces = _prim_values(geo, "piece", "i") or [-1] * len(prims)
    _ensure(geo, hou.attribType.Prim, ATTR_MEASURED, 0)
    _ensure(geo, hou.attribType.Prim, ATTR_MESH_PIECE, -1)
    if prims:
        geo.setPrimIntAttribValues(ATTR_MESH_PIECE, pieces)
    from_piece = {lid: pc for lid, pc in zip(ids, pieces) if lid in meas}
    gone = [pr for pr, lid in zip(prims, ids) if lid in meas]
    kept = [lid for lid in ids if lid not in meas]
    if gone:
        geo.deletePrims(gone, keep_points=False)
    P = hou.attribType.Point
    for name, default in _MEASURED_FLOATS:
        _ensure(geo, P, name, default)
    for name in _MEASURED_VECTORS:
        _ensure(geo, P, name, (0.0, 0.0, 0.0))
    R = hou.attribType.Prim
    for name, default in (("piece", 0), ("mesh_name", ""), ("length", 0.0), ("root_gap0", 0.0), ("root_gap1", 0.0)):
        _ensure(geo, R, name, default)
    for name in ("root", "direction", "root_gap_v0", "root_gap_v1"):
        _ensure(geo, R, name, (0.0, 0.0, 0.0))
    if not meas:
        return kept
    import numpy as np
    order = sorted(meas)
    recs = [meas[lid].measured for lid in order]
    pre = _measured_arrays(order, recs, token)
    n0 = len(geo.iterPoints())
    geo.createPoints(pre["P_tuples"])
    polys = geo.createPolygons(pre["polys"](n0), False)

    def put(name, vals, size=1):
        buf = np.frombuffer(geo.pointFloatAttribValuesAsString(name), np.float32).copy()
        buf[n0 * size:] = vals
        geo.setPointFloatAttribValuesFromString(name, buf.tobytes())

    for name, size in (("curveu", 1), ("lock_width", 1), ("lock_thick", 1), ("lock_twist", 1), ("meas_cx", 1),
                       ("meas_cy", 1), ("tangentu", 3), ("lock_axis", 3), ("lock_minor", 3)):
        put(name, pre[name], size)
    # t165 round 3: a Loop record's rails as the prim array `rail_d` (its numbers as stored), only while some record has
    # them: without it every spine is as before
    if any(m.rails for m in recs):
        ra = geo.addArrayAttrib(hou.attribType.Prim, ATTR_RAILS, hou.attribData.Float, 1) \
            if geo.findPrimAttrib(ATTR_RAILS) is None else geo.findPrimAttrib(ATTR_RAILS)
        _ensure(geo, hou.attribType.Prim, ATTR_RAIL_N, 0)
        for m, poly in zip(recs, polys):
            if m.rails:
                rv = m.values("rails")
                poly.setAttribValue(ra, rv)
                poly.setAttribValue(ATTR_RAIL_N, int(rv[0]) + int(rv[1]))
    if any(m.tip_rings for m in recs):
        ta = geo.findPrimAttrib(ATTR_TIP_RINGS) or geo.addArrayAttrib(hou.attribType.Prim, ATTR_TIP_RINGS,
                                                                      hou.attribData.Float, 1)
        _ensure(geo, hou.attribType.Prim, ATTR_TIP_RING_N, 0)
        for m, poly in zip(recs, polys):
            if m.tip_rings:
                tv = m.values("tip_rings")
                poly.setAttribValue(ta, tv)
                poly.setAttribValue(ATTR_TIP_RING_N, int(tv[2]))
    # t169f: the new spines' prim values in bulk (one call an attribute; was 11 calls a spine)
    m0 = len(kept)

    def tail_i(name, vals):
        cur = list(geo.primIntAttribValues(name))
        cur[m0:] = vals
        geo.setPrimIntAttribValues(name, cur)

    def tail_f(name, vals, size=1):
        cur = list(geo.primFloatAttribValues(name))
        cur[m0 * size:] = vals
        geo.setPrimFloatAttribValues(name, cur)

    n = len(order)
    tail_i("piece", [-1] * n)
    tail_i(ATTR_MEASURED, [1] * n)
    tail_i(ATTR_MESH_PIECE, [int(from_piece.get(lid, -1)) for lid in order])
    names = list(geo.primStringAttribValues("mesh_name"))
    names[m0:] = [m.piece for m in recs]
    geo.setPrimStringAttribValues("mesh_name", names)
    tail_f("root", pre["root"], 3)
    tail_f("length", pre["length"])
    tail_f("direction", pre["direction"], 3)
    tail_f("root_gap0", pre["root_gap0"])
    tail_f("root_gap1", pre["root_gap1"])
    tail_f("root_gap_v0", pre["root_gap_v0"], 3)
    tail_f("root_gap_v1", pre["root_gap_v1"], 3)
    kept.extend(order)
    return kept


_MEASURED_PRE: dict = {}     # (measured text token, lock ids) -> what inject_measured writes, as plain values


def _measured_arrays(order: list, recs: list, token) -> dict:
    """What `inject_measured` writes of these records, worked out once per state of the measured text (`token`,
    `grooming_store.measured_token`; None: not kept): a lock edit leaves the records as they were (16 ms a cook on
    the dense Helen)."""
    import numpy as np
    key = (token, tuple(order)) if token is not None else None
    got = _MEASURED_PRE.get(key) if key is not None else None
    if got is not None:
        return got
    # bulk (W1 round 2): one call per attribute, not one per point (195 ms a recook on Helen's 61 x 49 points)
    P = np.concatenate([np.asarray(m.values("points"), np.float64).reshape(-1, 3) for m in recs])
    ks = [m.k for m in recs]
    ends = np.cumsum(ks)
    starts = ends - np.asarray(ks)
    spans = [(int(a), int(b)) for a, b in zip(starts, ends)]
    cat = lambda name: np.concatenate([np.asarray(m.values(name), np.float64) for m in recs])
    f32 = lambda v: np.asarray(v, np.float32).reshape(-1)
    C = cat("centre").reshape(-1, 2)
    T, A = cat("tangent").reshape(-1, 3), cat("axis").reshape(-1, 3)
    M = np.cross(T, A)
    ln = np.linalg.norm(M, axis=1, keepdims=True)
    out = {"P_tuples": [tuple(x) for x in P],
           "polys": lambda n0: tuple(tuple(range(n0 + a, n0 + b)) for a, b in spans),
           "curveu": f32(cat("u")), "lock_width": f32(cat("width")), "lock_thick": f32(cat("depth")),
           "lock_twist": f32(cat("twist")), "meas_cx": f32(C[:, 0]), "meas_cy": f32(C[:, 1]),
           "tangentu": f32(T), "lock_axis": f32(A),
           "lock_minor": f32(np.where(ln > 0, M / np.where(ln > 0, ln, 1.0), 0.0)),
           "root": [], "length": [], "direction": [], "root_gap0": [], "root_gap1": [], "root_gap_v0": [],
           "root_gap_v1": []}
    for m in recs:
        pts_xyz = np.asarray(m.values("points"), np.float64).reshape(-1, 3)
        arc = float(np.linalg.norm(np.diff(pts_xyz, axis=0), axis=1).sum())
        g0, g1 = m.values("root_gap")
        gv = m.values("root_gap_v")
        d = hou.Vector3(tuple(pts_xyz[-1])) - hou.Vector3(tuple(pts_xyz[0]))
        out["root"].extend(float(x) for x in pts_xyz[0])
        out["length"].append(arc)
        out["direction"].extend(tuple(d.normalized()) if d.length() > 0 else (0.0, 0.0, 0.0))
        out["root_gap0"].append(float(g0))
        out["root_gap1"].append(float(g1))
        out["root_gap_v0"].extend(float(x) for x in gv[0:3])
        out["root_gap_v1"].extend(float(x) for x in gv[3:6])
    if key is not None:
        if len(_MEASURED_PRE) > 8:
            _MEASURED_PRE.clear()
        _MEASURED_PRE[key] = out
    return out


def _point_array(geo, name: str, size: int):
    import numpy as np
    a = np.frombuffer(geo.pointFloatAttribValuesAsString(name), dtype=np.float32)
    return a.reshape(-1, size) if size > 1 else a


def measure_records(node, lock_ids: Iterable[int] | None = None,
                    method: str = config.MEASURE_DEFAULT, cards: Iterable[str] | None = None) -> dict:
    """{lock id: Measured} of these mesh locks (None: every mesh lock whose piece the mesh has), measured from the
    hair mesh as Detect sees it (SPINES_RAW, before the root flip and settings). `method` "loop" (t165, the default):
    a card that is a clean loop strip (`logic.card_rings`) is read by its own edge loops (`logic.loop_record`, as many
    stations as SPINES_RAW, evenly along the arc); any other card, and every card with "sample", by its face samples
    (the `measure_samples` points of the piece): each station's width, depth, twist and the outline
    (`logic.spine_offsets`, `logic.measured_outline`, the sliced tip). The record says which (`method`, and `note` why
    a Loop fell back). A lock whose piece the mesh does not have is left out. Reads only; no undo. `cards` (t250): the
    pieces of these names (unique mesh names) instead, keyed by name, the root end as Detect took it (no flip)."""
    import numpy as np
    if method not in config.MEASURE_METHODS:
        raise ValueError(f"unknown measure method {method!r}")
    raw = _cooked(node, NODE_SPINES_RAW)
    data = read_data(node)
    names = _prim_values(raw, "mesh_name", "s") or [""] * len(raw.iterPrims())
    uniq = unique_names(names)
    ids = assign_pieces(list(zip(uniq, _prim_values(raw, "root", "v"), _prim_values(raw, "length", "f"))),
                        mesh_locks(data))
    want = None if lock_ids is None else {int(i) for i in lock_ids}
    if cards is not None:      # t250: by card key (its unique name, else its root: `card_draw.card_hit`)
        keys = [str(c) for c in cards]
        roots_ = _prim_values(raw, "root", "v")
        unit_ = float(node.evalParm("unit_cm")) if node.parm("unit_cm") is not None else 100.0
        ids = [card_draw.card_hit(keys, n, r, unit_) or -1 for n, r in zip(uniq, roots_)]
        want = None
    if not raw.iterPrims():
        return {}
    samples = _cooked(node, "measure_samples")
    SP = _point_array(samples, "P", 3).astype(float)
    spc = np.asarray(samples.pointIntAttribValues("piece"), dtype=np.int64)
    order = np.argsort(spc, kind="stable")
    starts = np.searchsorted(spc[order], np.arange(spc.max() + 2 if len(spc) else 1))
    arrays = {name: _point_array(raw, name, size) for name, size in
              (("P", 3), ("tangentu", 3), ("lock_axis", 3), ("lock_width", 1), ("lock_thick", 1), ("lock_twist", 1),
               ("curveu", 1))}
    pieces = _prim_values(raw, "piece", "i")
    g0s, g1s = _prim_values(raw, "root_gap0", "f"), _prim_values(raw, "root_gap1", "f")
    v0s, v1s = _prim_values(raw, "root_gap_v0", "v"), _prim_values(raw, "root_gap_v1", "v")
    # each piece's own points (dist_from_root holds the hair mesh with `piece`): its point is one of them (pointed tips)
    dg = _cooked(node, "dist_from_root")
    DP = _point_array(dg, "P", 3).astype(float)
    dpc = np.asarray(dg.pointIntAttribValues("piece"), dtype=np.int64)
    dorder = np.argsort(dpc, kind="stable")
    dstarts = np.searchsorted(dpc[dorder], np.arange(dpc.max() + 2 if len(dpc) else 1))
    unit = float(node.evalParm("unit_cm")) if node.parm("unit_cm") is not None else 100.0
    n_samples = int(node.evalParm("measure_samples")) if node.parm("measure_samples") is not None else 0
    edges = _piece_edges(dg, DP, dpc)          # t164: the card's own cuts at the stations near its tip
    # t199 OL16: the face lists of the measured locks' pieces only (every piece's took 0.36 s on Helen)
    wanted = None if want is None else {int(pc) for lid, pc in zip(ids, pieces) if lid >= 0 and lid in want}
    if cards is not None:
        wanted = {int(pc) for lid, pc in zip(ids, pieces) if lid != -1}
    faces = _piece_faces(dg, dpc, wanted) if method == config.MEASURE_LOOP else {}
    dist = np.asarray(dg.pointFloatAttribValues("dist"), dtype=float) if faces and dg.findPointAttrib("dist") else None
    round_section = float(node.evalParm("round_section")) if node.parm("round_section") is not None else 0.15
    today = _dt.date.today().isoformat()
    out: dict[int, model.Measured] = {}
    for i, prim in enumerate(raw.iterPrims()):
        lid = ids[i]
        if lid == -1 or (cards is None and lid < 0) or (want is not None and lid not in want):
            continue
        pts = np.asarray([v.point().number() for v in prim.vertices()], dtype=np.int64)
        pc = pieces[i]
        sel = SP[order[starts[pc]:starts[pc + 1]]] if 0 <= pc < len(starts) - 1 else SP[:0]
        P, T, A = arrays["P"][pts], arrays["tangentu"][pts], arrays["lock_axis"][pts]
        W, D = arrays["lock_width"][pts], arrays["lock_thick"][pts]
        U, Tw = arrays["curveu"][pts], arrays["lock_twist"][pts]
        # pointed tips (2026-12-08): the record runs on past the spine's tip end to the card's own point
        lk = data.lock(lid) if cards is None else None
        flip = bool(lk is not None and lk.root_flip)
        verts = DP[dorder[dstarts[pc]:dstarts[pc + 1]]] if 0 <= pc < len(dstarts) - 1 else DP[:0]
        gaps = dict(root_gap=(g0s[i] if g0s else 0.0, g1s[i] if g1s else 0.0),
                    root_gap_v=(v0s[i] if v0s else (0.0, 0.0, 0.0), v1s[i] if v1s else (0.0, 0.0, 0.0)),
                    date=today, piece=names[i] or uniq[i], unit_cm=unit)
        note = ""
        if method == config.MEASURE_LOOP:
            got = faces.get(int(pc))
            if got is None:
                note = "no faces"
            else:
                local, fcs = got
                cr = logic.card_rings(fcs, DP[local], first=P[0])
                note = cr.why
                if not note:
                    LP, LT, LA, LW, LD, LTw, LU, LR, LC = logic.loop_record(
                        DP[local], cr, len(P), tip_at_start=flip, round_section=round_section, faces=fcs)
                    # t165 round 3: the card's rails, strands run between them to the card's end edge (a lock whose
                    # root is the mesh's other end keeps the spine path: its tip cap lies before the first loop)
                    rails = None
                    if not flip and dist is not None:
                        got, nr = logic.card_rails(DP[local], fcs, cr, dist[local])
                        if got is not None:
                            rails = logic.rail_record(DP[local], got, nr, LP, LA, tangents=LT)
                    if rails is None:
                        # no rails (or rails whose strands would bend, `logic.rail_turn`): round 1's path, the loops'
                        # centres and the tip kept by `tip_keep`; round 2's cut tip bent the Goat's tubes. The card's
                        # cuts still give the sections near the tip where the loops lean (t218: leaning loops read
                        # Helen's hair_back_20 11.4 cm wide at 0.86, its twin back_12 on rails 5.6)
                        LP, LT, LA, LW, LD, LTw, LU, LR, LC = logic.loop_record(
                            DP[local], cr, len(P), tip_at_start=flip, round_section=round_section, faces=fcs,
                            cut_tip=False)
                    # t245: a card that ends on a slant: the lock's last rings turn into its end edge
                    tips = None
                    if not flip and dist is not None:
                        tips = logic.tip_rings(DP[local], fcs, cr, LP, LT, LA, LW, LD, LR, LC, dist[local])
                        # t248: its guide and strands too: read again along rings that turn into that edge
                        again = logic.slanted_record(DP[local], fcs, cr, dist[local], LP, LT, round_section) if tips else None
                        if again is not None:
                            (LP, LT, LA, LW, LD, LTw, LU, LR, LC), rails, tips = again
                    out[lid] = model.Measured.make(u=LU, points=LP, tangent=LT, axis=LA, width=LW, depth=LD,
                                                   twist=LTw, outline=LR, centre=LC, samples=0,
                                                   method=config.MEASURE_LOOP, rails=rails, tip_rings=tips, **gaps)
                    continue
        tag = dict(method=config.MEASURE_SAMPLE, note=note) if method == config.MEASURE_LOOP else \
            dict(method=config.MEASURE_SAMPLE)
        P, T, A, W, D, Tw, Ux, added = logic.measured_tip(P, T, A, W, D, Tw, sel, at_start=flip, vertices=verts)
        if added:
            U = Ux
        e0, e1 = edges.get(int(pc), (DP[:0], DP[:0]))
        if len(e0):
            P, T, A, W, D, Tw, U, R, C, _n = logic.measured_sliced(
                P, T, A, W, D, Tw, sel, e0, e1, run_on=added, at_start=flip)   # its own smoothing inside
            out[lid] = model.Measured.make(
                u=U, points=P, tangent=T, axis=A, width=W, depth=D, twist=Tw,
                outline=R, samples=n_samples, centre=C, **gaps, **tag)
            continue
        st, a, b = logic.spine_offsets(P, T, A, sel)
        C = logic.measured_centre(a, b, st, W, D)
        R = logic.measured_outline(a, b, st, W, D, centre=C)
        if added:
            # the run-on's stations keep the last spine station's outline and centre (in the half box, so the centre's
            # offset shrinks with the width to the point): their width is near 0, where a few stray samples gave rays
            # at the clip and the strands tangled; a centre of 0 there moved hair_base_03's hair 0.23 cm at once
            tip = slice(0, added) if lk is not None and lk.root_flip else slice(len(R) - added, len(R))
            last = added if lk is not None and lk.root_flip else len(R) - added - 1
            R[tip], C[tip] = R[last], C[last]
        R, C = logic.measured_smooth(R, C)     # round 3: sampling noise along the stations (config)
        out[lid] = model.Measured.make(
            u=U, points=P, tangent=T, axis=A, width=W, depth=D, twist=Tw,
            outline=R, samples=n_samples, centre=C, **gaps, **tag)
    return out


def _piece_faces(geo, piece_of_point, only=None) -> dict:
    """t165: {piece: (its points' numbers, its faces as lists of indices into them)} of the hair mesh as modelled
    (`dist_from_root`), read in bulk (`grooming_masks._vertex_tables`); `only`: these pieces' (None: every one)."""
    import numpy as np
    from apps.houdini import grooming_masks
    if not geo.intrinsicValue("primitivecount"):
        return {}
    vpr, vpt = grooming_masks._vertex_tables(geo)
    if not len(vpr):
        return {}
    cut = np.flatnonzero(np.r_[True, vpr[1:] != vpr[:-1], True])
    first = vpt[cut[:-1]]
    pcs = np.asarray(piece_of_point)[first]
    out: dict = {}
    for pc in np.unique(pcs):
        if only is not None and int(pc) not in only:
            continue
        prs = np.flatnonzero(pcs == pc)
        pts = np.unique(np.concatenate([vpt[cut[r]:cut[r + 1]] for r in prs]))
        index = {int(p): j for j, p in enumerate(pts)}
        out[int(pc)] = (pts, [[index[int(p)] for p in vpt[cut[r]:cut[r + 1]]] for r in prs])
    return out


def _piece_edges(geo, points, piece_of_point) -> dict:
    """t164: {piece: (e0, e1)} the polygon edges of each piece of the hair mesh as modelled (`dist_from_root`), as
    (n, 3) arrays of their end points, read in bulk (`grooming_masks._vertex_tables`)."""
    import numpy as np
    from apps.houdini import grooming_masks
    if not geo.intrinsicValue("primitivecount"):
        return {}
    vpr, vpt = grooming_masks._vertex_tables(geo)
    n = len(vpr)
    if n < 2:
        return {}
    first = np.r_[True, vpr[1:] != vpr[:-1]]
    start = np.maximum.accumulate(np.where(first, np.arange(n), 0))
    last = np.r_[vpr[1:] != vpr[:-1], True]
    nxt = np.where(last, start, np.arange(n) + 1)
    a, b = vpt, vpt[nxt]
    keep = a != b
    a, b = a[keep], b[keep]
    pc = np.asarray(piece_of_point)[a]
    order = np.argsort(pc, kind="stable")
    a, b, pc = a[order], b[order], pc[order]
    cut = np.flatnonzero(np.r_[True, pc[1:] != pc[:-1], True])
    return {int(pc[i]): (points[a[i:j]], points[b[i:j]]) for i, j in zip(cut[:-1], cut[1:])}


def unmeasured_ids(data: model.GroomData) -> list[int]:
    """Pure: the mesh locks with no measured record (what "Measure locks" measures)."""
    return [lk.id for lk in data.locks if not lk.drawn and lk.measured is None]


MEASURE_OFFER = "{n} locks still follow the modelled mesh: Measure locks"


def measure_offer(node) -> str:
    """The panel's offer line (A5, plan P1 (a)): "" when every mesh lock is measured."""
    n = len(unmeasured_ids(read_data(node)))
    return MEASURE_OFFER.format(n=n) if n else ""


def measured_by(m: model.Measured | None) -> str:
    """How a record was measured, as the panel says it (`model.measured_by`)."""
    return model.measured_by(m)


def measure_summary(data: model.GroomData, ids: Iterable[int]) -> str:
    """Pure (t165): how the locks just measured were read, for the result line: "3 by edge loops, 1 by samples
    (hair_bang_18: it has triangles)"; "" when none."""
    loop, sample, why = 0, 0, []
    for i in ids:
        lk = data.lock(int(i))
        if lk is None or lk.measured is None:
            continue
        if lk.measured.method == config.MEASURE_LOOP:
            loop += 1
        else:
            sample += 1
            if lk.measured.note:
                why.append(f"{lk.name}: {lk.measured.note}")
    parts = ([f"{loop} by edge loops"] if loop else []) + ([f"{sample} by samples"] if sample else [])
    text = ", ".join(parts)
    if why:
        text += " (" + "; ".join(why[:3]) + ("; ..." if len(why) > 3 else "") + ")"
    return text


def _measure_into(node, data: model.GroomData, lock_ids: Iterable[int] | None,
                  method: str = config.MEASURE_DEFAULT) -> list[int]:
    recs = measure_records(node, lock_ids, method)
    got = []
    for lid, rec in recs.items():
        lk = data.lock(lid)
        if lk is not None and not lk.drawn:
            lk.measured = rec
            got.append(lk.id)
    if got:
        # t205: a record gives the lock its card's root oval and moves its mesh, both split inputs: the measured locks
        # are named for the split, so write_data updates the regions in Measure's own undo step. Unnamed, the next
        # edit's split found every measured lock's key changed and re-split them all (the user's report 2026-12-13:
        # the first root move of any lock changed all 61 locks' hair, 44 lost 10-30 % of their points)
        who = data.lock(got[0]).name if len(got) == 1 else f"{len(got)} locks"
        data.mark_stale(f"{who}: measured from the mesh", got)
    return sorted(recs)


def measure_locks(node, lock_ids: Iterable[int] | None = None, method: str = config.MEASURE_DEFAULT) -> dict:
    """"Measure locks" (plan P1 (a)): the mesh locks not measured yet (or these) measured from the mesh by `method`
    (t165: "loop", falling back to samples per card, or "sample"), one undo step (config.UNDO_MEASURE). Returns
    {"measured": [ids], "missing": [ids the mesh has no piece for], "by": how they were read (`measure_summary`)}."""
    data = read_data(node)
    want = unmeasured_ids(data) if lock_ids is None else [int(i) for i in lock_ids]
    if not want:
        return {"measured": [], "missing": [], "by": ""}
    got = _measure_into(node, data, want, method)
    if got:
        write_data(node, data, config.UNDO_MEASURE)
    missing = sorted(set(want) - set(got))
    by = measure_summary(data, got)
    _status(f"{config.HDA_LABEL}: measured {len(got)} locks" + (f" ({by})" if by else "")
            + (f", {len(missing)} not on the mesh" if missing else ""))
    return {"measured": got, "missing": missing, "by": by}


MEASURE_AGAIN_WARN = ("Measure again drops the Section edits of {names}: click Measure again from the mesh once more "
                      "to go on")


def section_edits(lk: model.Lock) -> bool:
    """Pure: the lock has Section edits Measure again would drop: its own `section` setting, per-handle widths or
    depths."""
    return model.SECTION_SETTING in lk.overrides or bool(lk.widths) or bool(lk.depths)


def measure_again(node, lock_ids: Iterable[int], drop_edits: bool = False,
                  method: str = config.MEASURE_DEFAULT) -> dict:
    """"Measure again from the mesh" (plan 5.1, lock row menu in A5): these mesh locks measured anew, one undo step
    (config.UNDO_MEASURE_AGAIN). A lock with Section edits is measured only with `drop_edits` (the panel's second
    click after the warn line), which drops them: {"needs_confirm": True, "warn": line} otherwise, nothing changed.
    Returns {"measured": [ids], "missing": [ids], "needs_confirm": bool, "warn": str}."""
    data = read_data(node)
    ids = [int(i) for i in lock_ids if data.lock(int(i)) is not None and not data.lock(int(i)).drawn]
    edited = [data.lock(i) for i in ids if section_edits(data.lock(i))]
    if edited and not drop_edits:
        return {"measured": [], "missing": [], "needs_confirm": True, "by": "",
                "warn": MEASURE_AGAIN_WARN.format(names=", ".join(lk.name for lk in edited))}
    got = _measure_into(node, data, ids, method)
    for lid in got:
        lk = data.lock(lid)
        lk.overrides.pop(model.SECTION_SETTING, None)
        lk.widths, lk.depths = [], []
    if got:
        write_data(node, data, config.UNDO_MEASURE_AGAIN)
    return {"measured": got, "missing": sorted(set(ids) - set(got)), "needs_confirm": False, "warn": "",
            "by": measure_summary(data, got)}


def loaded_resets(ui: bool) -> tuple[tuple[str, Any], ...]:
    """(parm, value) OnLoaded puts back. View state always; Shot deform only in the UI: grooming is the
    main mode there, but hython / hbatch / a farm job opening a shot scene to cache output 1 must keep
    the deform it was saved with, else every frame of the cache is the rest groom (t56)."""
    resets = ((PARM_ISOLATE, ""), (PARM_DRAG_PREVIEW, ""), (PARM_STRANDS, ""), (PARM_CARRIED, ""), (PARM_FOCUS, ""), (PARM_PLAYING, 0),
              (config.PICKS_PARM, ""), (grooming_fx.SOLO_PARM, ""), (config.SHADE_PARM, 0))
    return resets + (("shot_deform", 0),) if ui else resets


def on_loaded(node) -> None:
    """HDA OnLoaded: isolate is a temporary view, so a scene saved while isolated opens showing all;
    a scene saved while playing opens at its Display; in the UI a scene saved with Shot deform on opens
    at rest (grooming is the main mode: with the deform every lock is drawn as strands and focus cannot
    see through the others). Without a UI (caching a shot) the deform stays as saved."""
    with hou.undos.disabler():
        for name, empty in loaded_resets(hou.isUIAvailable()):
            p = node.parm(name)
            if p is not None and p.eval():
                p.set(empty)
        # the toggle first: mark_old_regions may write the data again, in today's schema (t66 N1)
        kept = keep_old_lookup(node)
        mark_old_regions(node)
    ensure_split(node)        # t169f: a scene saved with a split left to catch up (a save hook that did not run)
    if node.parm(config.SPLIT_PENDING_PARM) is not None and split_pending(node)["valid"]:
        with hou.undos.disabler():
            node.parm(config.SPLIT_PENDING_PARM).set("")
    if kept:
        _status(f"{config.HDA_LABEL}: {LOOKUP_KEPT_TEXT}")
    install_playbar_callback()
    register_points_state()


LOOKUP_PARM = "lookup_per_piece"         # the node's "Fit lookup per lock"
LOOKUP_SINCE_SCHEMA = 4                  # no build under schema 4 had the parm; every build from 5 on has it
LOOKUP_NOTE = "monofx_fit_lookup"        # node user data: the choice for a scene from before the parm was made
LOOKUP_KEPT_TEXT = ("this scene was saved before \"Fit lookup per lock\": it is off, so the groom is the one "
                    "the scene was saved with. Turn it on on the node for faster strokes (strand points then "
                    "move: by up to 1 cm on the Helen test scene)")


def hip_holds(path: str | None, name: str) -> bool | None:
    """The saved scene file holds a value of the parm: True / False, None when there is no file to read (a
    scene never saved). A hip stores each parm of a node as a record line of its own, `<name>\t[ ...`, in
    plain text, a .hiplc / .hipnc too. The record, not the word: the name in a sticky note, a comment, a node
    name or an expression does not count (t68: a sticky note holding the name opened an old scene with the
    lookup on), and neither does an embedded definition's `name "<name>"`."""
    if not path or not os.path.isfile(path):
        return None
    record, tail = b"\n" + name.encode("ascii") + b"\t[", b"\n"   # the file's first line counts as after a \n
    try:
        with open(path, "rb") as fh:
            while True:
                block = fh.read(1 << 20)
                if not block:
                    return False
                if record in tail + block:
                    return True
                tail = block[-(len(record) - 1):]
    except OSError:
        return None


def scene_before_lookup(stored: str | None, held: bool | None = None) -> bool:
    """Pure: the node comes from a scene saved before "Fit lookup per lock" existed. `held`, whether the
    saved scene file holds the parm (`hip_holds`), is the fact itself and decides whenever it is known,
    whatever the data's schema: the parm came in the middle of the schema 4 test builds (245f480 has it, on;
    two schema 4 commits before it do not), so the schema cannot tell (t66 N2), and the data may have been
    written again in today's schema before this library took over (t67: a scene opened with a library of
    another checkout that has no such parm; its OnLoaded `mark_old_regions` rewrote the data, then OnUpdated
    read schema 6). A v0.1 scene saved again by a build with the parm keeps what it was saved with. Without a
    file to read (None) the schema decides: under 4 no build had it, from 5 on every build had it. A node with
    no data yet is a new node: not such a scene (a node made in this session carries the note from
    `on_created` and is never judged)."""
    if not stored or not stored.strip():
        return False
    try:
        schema = int(json.loads(stored).get("schema", 1))
    except (ValueError, TypeError, AttributeError):
        return False
    if held is not None:
        return not held
    return schema < LOOKUP_SINCE_SCHEMA


def keep_old_lookup(node) -> bool:
    """OnLoaded: a scene saved before "Fit lookup per lock" existed opens with it OFF, written on the node (the
    user's decision, 2026-11-15, t64 B4): such a scene holds no value for the parm, so it would take the
    default, on, and its groom would no longer be the one it was saved and published with (same roots and
    strand counts, strand points moved: up to 0.47 cm on a fresh Helen groom, 0.96 cm on the Helen scene as
    v0.1 saved it, t66). Off, the groom is v0.1's within v0.1's own run-to-run difference (a few strands by
    0.0024 cm over 10 runs, t68). Must run before anything writes `groom_data` again (OnLoaded's
    `mark_old_regions` rewrote a schema 1 scene as today's schema first: N1). Done once a node (user data
    `monofx_fit_lookup`, saved with the hip): after that the parm is the artist's, who may turn it on. A new
    node keeps the default, on. A node merged from another file is judged by the scene it is merged INTO
    (the file Houdini names). True when the parm was set."""
    p = node.parm(LOOKUP_PARM)
    if p is None or node.userData(LOOKUP_NOTE) is not None:
        return False
    if not scene_before_lookup(data_text(node), hip_holds(hou.hipFile.path(), LOOKUP_PARM)):
        return False
    with hou.undos.disabler():
        p.set(0)
        node.setUserData(LOOKUP_NOTE, "off: the scene was saved before the parm existed")
    return True


LOOKUP_NOTE_BY_HAND = {1: "on: set by hand", 0: "off: set by hand"}


def on_lookup_changed(node, recorded: bool = False) -> None:
    """The toggle's callback: the artist set "Fit lookup per lock" by hand, so the note says so (it said "off:
    the scene was saved before the parm existed" after the artist had turned it on, t68). Any note means the
    choice is made: OnLoaded / OnUpdated never judge the node again. `recorded`: the note goes into the undo step
    being made (the panel's `set_node_setting`), so one undo puts back the value AND the note; the parm's own
    callback writes it with undo off, as before."""
    p = node.parm(LOOKUP_PARM)
    if p is None:
        return
    note = LOOKUP_NOTE_BY_HAND[1 if p.eval() else 0]
    if recorded:
        node.setUserData(LOOKUP_NOTE, note)
        return
    with hou.undos.disabler():
        node.setUserData(LOOKUP_NOTE, note)


LOOKUP_KEPT_NOTE = "off: the scene was saved before the parm existed"   # what keep_old_lookup writes
NODE_SETTING_PARMS = {"lookup": LOOKUP_PARM, "undo_cache_gb": config.UNDO_CACHE_PARM,
                      "undo_deform_gb": config.UNDO_DEFORM_PARM}
NODE_SETTING_LABELS = {"lookup": "Fit lookup per lock", "undo_cache_gb": "Undo cache, GB",
                       "undo_deform_gb": "Deformed undo, GB"}
NODE_SETTING_GB = (0.01, 16.0)   # the two limits from the panel are clamped to this (a typo of 99999 GB lifted the cap)


def node_settings(node) -> dict:
    """The node's own values the panel's settings page shows: "Fit lookup per lock" (`lookup`, and
    `lookup_kept` with `lookup_text` while it is off because the scene was saved before it existed), "Undo cache,
    GB" and "Deformed undo, GB". A parm the node does not have (an older build) is left out."""
    out: dict = {}
    for key, name in NODE_SETTING_PARMS.items():
        p = node.parm(name)
        if p is not None:
            out[key] = bool(p.eval()) if key == "lookup" else float(p.eval())
    if "lookup" in out:
        out["lookup_kept"] = not out["lookup"] and node.userData(LOOKUP_NOTE) == LOOKUP_KEPT_NOTE
        out["lookup_text"] = LOOKUP_KEPT_TEXT
    return out


def set_node_setting(node, key: str, value) -> None:
    """Set one of `node_settings` from the panel: one undo step named "MONO Grooming: <label>". Only the three
    keys of NODE_SETTING_PARMS (anything else: KeyError). The lookup toggle also records that the artist chose it
    (`on_lookup_changed(recorded=True)`: "on/off: set by hand", in the same undo step; a parm set from Python runs
    no callback). The undo limits are not in a lock's cache key (setting them regrows nothing); the lookup is in
    every lock's key. A lowered "Deformed undo, GB" frees nothing until the next deformed state is stored. The two
    limits are clamped to NODE_SETTING_GB (0.01-16)."""
    if key not in NODE_SETTING_PARMS:
        raise KeyError(f"not a node setting the panel sets: {key!r}")
    name = NODE_SETTING_PARMS[key]
    p = node.parm(name)
    if p is None:
        raise KeyError(f"{node.path()} has no parm {name} (an older build of the node)")
    with hou.undos.group(f"{UNDO_PREFIX}{NODE_SETTING_LABELS[key]}"):
        if key == "lookup":
            p.set(1 if value else 0)
            on_lookup_changed(node, recorded=True)
        else:
            p.set(min(max(float(value), NODE_SETTING_GB[0]), NODE_SETTING_GB[1]))


def on_created(node) -> None:
    """HDA OnCreated: a node made now keeps "Fit lookup per lock" at its default, on, whatever scene it is made
    in (the note marks the choice made, so OnLoaded / OnUpdated never force it off), and the playbar
    callback."""
    try:
        if node.parm(LOOKUP_PARM) is not None and node.userData(LOOKUP_NOTE) is None:
            node.setUserData(LOOKUP_NOTE, "new node: the default")
    except hou.Error:
        pass
    new_node_smoothing(node)
    new_node_display(node)
    install_playbar_callback()
    register_points_state()


def new_node_smoothing(node) -> bool:
    """W2C note 36: a node made now subdivides its fine scalp Catmull-Clark (`scalp.METHOD_NEW`); the parm's default
    stays Bilinear so a scene saved before (no value of the parm in its file) opens unchanged. A node pasted with a
    groom (its data already holds locks) keeps what it was copied with. Undo off: part of making the node. True when
    set."""
    return _set_on_new(node, grooming_scalp.PARM_METHOD, grooming_scalp.sc.METHODS.index(grooming_scalp.sc.METHOD_NEW))


def new_node_display(node) -> bool:
    """A node made now draws Hair (`config.DISPLAY_NEW`; the user, 2026-12-17). The parm's default stays Hair preview:
    a scene saved at the default holds no value of the parm, so it opens as it was. As `new_node_smoothing`."""
    return _set_on_new(node, PARM_DISPLAY, config.DISPLAY_MODES.index(config.DISPLAY_NEW))


def _set_on_new(node, name: str, value: int) -> bool:
    """Set a menu parm of a node just made, undo off; not on a node pasted with a groom (its data holds locks)."""
    p = node.parm(name)
    if p is None:
        return False
    text = data_text(node)
    if text.strip() not in ("", "{}"):
        try:
            held = model.GroomData.from_json(text)
        except Exception:
            return False
        if held.locks or held.orphans:
            return False
    try:
        with hou.undos.disabler():
            p.set(value)
    except hou.Error:
        return False
    return True


def on_updated(node) -> None:
    """HDA OnUpdated (the node's definition was replaced: a scene opened with another copy of the library
    before this one took over, so this HDA's OnLoaded never ran for it): the same choice for a scene from
    before "Fit lookup per lock" (`keep_old_lookup`)."""
    if keep_old_lookup(node):
        _status(f"{config.HDA_LABEL}: {LOOKUP_KEPT_TEXT}")


OLD_REGIONS_WHY = "Regions were split by an older rule: Update regions"


def root_area_rule(frozen) -> int:
    """The rule a stored split was made with (0: before the rule was recorded)."""
    if frozen is None or frozen.findGlobalAttrib(ATTR_ROOT_AREA_RULE) is None:
        return 0
    return int(frozen.attribValue(ATTR_ROOT_AREA_RULE))


def mark_old_regions(node) -> bool:
    """A scene whose regions were split by an older rule (config.ROOT_AREA_RULE) shows them out of date,
    with the reason, until Update regions. No undo step (called while loading). True when marked."""
    frozen = node.parm(PARM_REGIONS).evalAsGeometry() if node.parm(PARM_REGIONS) is not None else None
    if frozen is None or not frozen.intrinsicValue("pointcount") or root_area_rule(frozen) >= config.ROOT_AREA_RULE:
        return False
    data = read_data(node)
    if data.regions_stale and OLD_REGIONS_WHY in data.stale_why:
        return False
    data.mark_stale(OLD_REGIONS_WHY)
    with hou.undos.disabler():
        grooming_store.store(node, data)
    return True


def playing_state(event_name: str) -> bool | None:
    """Pure: the `playing` value for a playbar event (by name), None when the event changes nothing."""
    if event_name == "Started":
        return True
    if event_name == "Stopped":
        return False
    return None


def playing_flag(playing: bool, deforming: bool) -> int:
    """Pure: the node's `playing` parm. Only a node with Shot deform on draws lighter while playing:
    without the deform nothing cooks per frame (Helen hair full plays at the 30 fps cap), so switching to
    Hair preview only recooked on Start and Stop, and regrew every lock's preview on the first play."""
    return int(playing and deforming)


def _deforming(node) -> bool:
    p = node.parm("deform_active")
    return bool(p.eval()) if p is not None else False


def _set_playing(node, value: int) -> None:
    p = node.parm(PARM_PLAYING)
    if p is not None and p.eval() != value:
        with hou.undos.disabler():
            p.set(value)


def _on_playbar(event_type, frame) -> None:
    state = playing_state(str(event_type).rsplit(".", 1)[-1])
    if state is None:
        return
    try:
        nodes = find_nodes()
    except hou.Error:
        return
    for n in nodes:
        _set_playing(n, playing_flag(state, _deforming(n)))


def install_playbar_callback() -> None:
    """Once per session (kept on `sys`, like the cache): while the timeline plays, every MONO Grooming
    node with Shot deform on draws its While playing mode (`display_eff`). Only with a UI; hython has
    no playbar."""
    if hou is None or not hou.isUIAvailable() or getattr(sys, _PLAYBAR_ATTR, False):
        return
    hou.playbar.addEventCallback(_on_playbar_trampoline)
    setattr(sys, _PLAYBAR_ATTR, True)


def register_points_state() -> None:
    """Edit points is the node's own viewer state (B3', the redesign): registered once a session when a MONO Grooming
    node is loaded or made in the UI (OnLoaded / OnCreated), so Enter in the viewport over the node finds it before
    the panel was ever opened. Deferred: a state registered while the scene loads is not wanted mid-load. Only with a
    UI; never raises (a scene must load whatever the state does)."""
    if hou is None or not hou.isUIAvailable():
        return
    try:
        from apps.houdini import grooming_points_state
        import hdefereval
        hdefereval.executeDeferred(grooming_points_state.register)
    except Exception:
        pass


def _on_playbar_trampoline(event_type, frame) -> None:
    # registered once; looks the handler up again so a reloaded adapter's code runs
    from apps.houdini import grooming_adapter as current
    current._on_playbar(event_type, frame)


def _definition_stamp(top) -> str:
    try:
        d = top.type().definition()
        return f"{d.libraryFilePath()}@{d.modificationTime()}" if d is not None else ""
    except hou.Error:
        return ""


def _key_parms(top) -> list[tuple[str, str]]:
    out = []
    for p in top.parms():
        name = p.name()
        if name in _KEY_SKIP_PARMS:
            continue
        try:
            out.append((name, p.evalAsString()))
        except hou.Error:
            continue
    return out


def capture_flag(groom: bool, wired: bool, deforming: bool) -> int:
    """Whether a lock's strands are cooked with the Point Deform capture inside the per-lock loop
    (`do_capture`, in the key): never (0), for either output.

    Output 1 stopped in round 3 (t62) and the display with Shot deform on in t65: a lock's hair is the rest
    strands whatever deforms it, one cache entry shared by the display at rest, the display deformed, output 1
    and publish, and the capture a deform needs is made per lock from cached strands (`cook_groom_captured`),
    kept apart (`capture_slot`), one a lock, only once a deformed output is read. Captured in the loop, every
    state of every lock held 800 B a point (Helen: 3.3 GB live, 400 MB a stroke over 6 locks): no undo cache
    limit could hold that, so with Shot deform on every undo regrew its locks, the cache stayed at 7.5 GB
    after the deform was switched off (the captured strands were "what the node shows" in their own slot),
    and switching Shot deform on regrew the whole groom once (t64 B6)."""
    return 0


CAPTURE_MODE = "+capture"


def cache_mode(drag: bool, factor: float, capture: int) -> str:
    """Pure: the LockCache slot of a lock's hair. A dragged lock's coarser strands, its preview and its full
    hair are kept apart, and so are strands cooked with the Point Deform capture: with an anim wired the
    Groom output captures and the display at rest does not, so the same lock has two keys at once. In one
    slot of KEEP 2 those two filled it, and an undo found the hair from before the edit gone and regrew the
    lock (0.65-1.5 s instead of 0.04 s, t57)."""
    mode = "drag" if drag else "hair" if factor >= 1.0 else "hair_preview"
    return mode + CAPTURE_MODE if capture else mode


STALE_SPLIT_TEXT = "Regions are catching up with the last edit: the hair grows once they have"


def _refuse_stale_split(top, geo, groom: bool) -> None:
    """t169f: no hair grows from a split left to catch up. The keys' cook fails (the loop grows nothing) and the
    catch-up runs from Houdini's loop, whose write cooks the node again; panel and adapter paths catch up first
    (`ensure_split`), so this is for a reader they do not see (a node wired to output 1, the parm pane's Display)."""
    parm = top.parm(config.SPLIT_PENDING_PARM)
    if parm is None or not parm.eval():
        return
    st = split_pending(top)
    if st["valid"]:
        return
    grows = geo.primIntAttribValues("grows") if geo.findPrimAttrib("grows") is not None else ()
    if not groom and not any(grows):
        return
    err = split_error(top)
    if err:       # it failed: say why, and do not try again on every cook
        raise hou.NodeError(SPLIT_FAILED_TEXT.format(err=err))
    if hou.isUIAvailable():
        try:
            import hdefereval
            hdefereval.executeDeferred(lambda nid=top.sessionId(): _catch_up_id(nid))
        except ImportError:
            pass
    raise hou.NodeError(STALE_SPLIT_TEXT)


def _catch_up_id(nid: int) -> None:
    node = hou.nodeBySessionId(nid)
    if node is not None:
        ensure_split(node)


def _held_factors(geo, rk, mask_sets, mask_adds, lock_ids, excluded, disps, mode, light, dragged, drag_f,
                  publishing, groom) -> list[float]:
    """One strand factor a spine row, under the cook's strand limits (`limits.held_factors`): what the view asks
    of the lock (preview / drag / full), lowered so no lock passes STRANDS_PER_LOCK_MAX and the groom
    STRANDS_PER_GROOM_MAX. Asked at factor 1: density x the lock's skin (region_frame) plus its layers' roots;
    a lock that grows nothing here asks none."""
    n = len(lock_ids)
    density = geo.primFloatAttribValues("density") if geo.findPrimAttrib("density") is not None else [0.0] * n
    grows = geo.primIntAttribValues("grows") if geo.findPrimAttrib("grows") is not None else [1] * n
    base, asked = [], []
    for row, lid in enumerate(lock_ids):
        disp = disps[row] if disps is not None else config.DISPLAY_MODES.index(mode) \
            if mode in config.DISPLAY_MODES else len(config.DISPLAY_MODES) - 1
        f = light if disp == config.DISPLAY_MODES.index("hair_preview") else 1.0
        if lid in dragged and not publishing:
            f = min(f, drag_f)
        base.append(1.0 if publishing else f)
        region = rk.get(lid)
        adds = float(mask_adds[lid]) if 0 <= lid < len(mask_sets) and mask_sets[lid] >= 0 and lid < len(mask_adds) \
            else 0.0
        on = (not excluded[row]) if groom else grows[row]
        asked.append(density[row] * region[1] + adds if region and on and lid >= 0 else 0.0)
    return limits.held_factors(base, asked)


def cook_lock_keys(sop, groom: bool = False) -> None:
    """Python SOP "lock_keys", hair modes only: per spine `cache_key` (a digest of everything the
    per-lock hair loop reads for that lock: its spine and settings, its region, its mesh piece, the
    parms the loop uses, the display mode and preview factor) and `cached` (its hair is in the cache).

    groom=True ("groom_keys", the Groom output and publish): the view is ignored. Every lock not
    excluded grows, at full density, never as a drag; a lock the display shows as full hair gets the
    same key, so both outputs share its cached strands.

    Inputs: 0 the shown spines (`grows`), 1 PREVIEW (detail `factor`), 2 SURFACE_KEYS (detail
    `surface_keys`: per piece 9 floats of its lookup cloud), 3 SCALP_REGIONS (each lock's region
    fingerprint: grooming_masks.region_keys)."""
    import numpy as np

    top = sop.parent()
    geo = sop.geometry()
    _refuse_stale_split(top, geo, groom)
    ins = sop.inputs()
    preview = ins[1].geometry()
    surface = ins[2].geometry()
    mode = str(top.evalParm(PARM_DISPLAY_EFF))
    factor = preview.attribValue("factor") if preview.findGlobalAttrib("factor") else 1.0
    light = preview.attribValue("preview_factor") if preview.findGlobalAttrib("preview_factor") else factor
    publishing = groom
    if groom:       # v0.3: the Groom output runs the whole stack, never the soloed view (grooming_fx)
        grooming_fx.use_groom_stack(geo)
    wired = bool(top.evalParm("anim_wired")) if top.parm("anim_wired") is not None else False
    deforming = bool(top.evalParm("deform_active")) if top.parm("deform_active") is not None else False
    dragged = set(parse_isolate(top.evalParm(PARM_DRAG_PREVIEW))) \
        if top.parm(PARM_DRAG_PREVIEW) is not None and not groom else set()
    # dragged locks: their real count (or the panel's fraction) with fewer points a strand; a node
    # built before drag_factor: the preview fraction
    drag_f = top.evalParm(PARM_DRAG_FACTOR) if top.parm(PARM_DRAG_FACTOR) is not None else light
    # each lock's region fingerprint (numpy, kept per split: grooming_masks.region_keys); input 3 SCALP_REGIONS
    rk = grooming_masks.region_keys(top, ins[3].geometry()) if len(ins) > 3 and ins[3] is not None else {}
    # density masks (mask_read): per lock its scope set and a digest of the factor on its own skin; the 9
    # region sums would miss a stroke that moves density inside a region
    mask_sets, mask_hashes, mask_adds = grooming_masks.lock_mask_keys(preview)
    sk = surface.floatListAttribValue("surface_keys") if surface.findGlobalAttrib("surface_keys") else ()
    # the mode is per lock (its `disp`, lock_shown): only its strand factor reaches the hair, so the
    # node's mode is not in the key and a lock keeps its cache when the node's Display changes
    shared = lock_key([CACHE_NET_VERSION, _definition_stamp(top), _key_parms(top)])

    pattrs = [a for a in geo.pointAttribs() if a.dataType() == hou.attribData.Float
              and a.name() not in _KEY_SKIP_POINT_ATTRIBS and a.name() not in _KEY_MEASURED_POINT_ATTRIBS]
    parrays = [np.frombuffer(geo.pointFloatAttribValuesAsString(a.name()), dtype=np.float32).reshape(-1, a.size())
               for a in pattrs]
    auto_parrays = [arr for a, arr in zip(pattrs, parrays) if a.name() in AUTO_POINT_ATTRIBS]
    meas_arrays = [(a.name(), np.frombuffer(geo.pointFloatAttribValuesAsString(a.name()), dtype=np.float32)
                    .reshape(-1, a.size())) for a in geo.pointAttribs()
                   if a.dataType() == hou.attribData.Float and a.name() in _KEY_MEASURED_POINT_ATTRIBS]
    rattrs = sorted((a for a in geo.primAttribs() if a.name() not in _KEY_SKIP_ATTRIBS), key=lambda a: a.name())
    n_prims = geo.intrinsicValue("primitivecount")
    columns = []                    # per attribute its values by prim, read in one call
    raws: list = []                 # t201 P47: per attribute, per prim, its raw value (_column_digests' memo key)
    num_f, num_i = [], []           # numeric columns as float64 / int64, one row a prim
    for a in rattrs:
        name, size = a.name(), a.size()
        if a.isArrayType() and a.dataType() in (hou.attribData.Float, hou.attribData.Int):
            # t169: numeric arrays (a measured lock's records: rail_d ~2,000 floats a lock) as bytes, read in one call;
            # repr'd three times a lock they were most of lock_keys (0.18 s on the dense Helen)
            fl = a.dataType() == hou.attribData.Float
            rows = geo.primFloatListAttribValues(name) if fl else geo.primIntListAttribValues(name)
            col = [np.asarray(r, np.float64 if fl else np.int64).tobytes() for r in rows]
            columns.append((name, col))
            raws.append(col)
            continue
        if a.isArrayType() or a.dataType() not in (hou.attribData.Float, hou.attribData.Int, hou.attribData.String):
            col = [prim.attribValue(a) for prim in geo.iterPrims()]
            columns.append((name, col))
            raws.append([repr(v) for v in col])
            continue
        flat = (geo.primFloatAttribValues(name) if a.dataType() == hou.attribData.Float
                else geo.primIntAttribValues(name) if a.dataType() == hou.attribData.Int
                else geo.primStringAttribValues(name))
        columns.append((name, list(flat) if size == 1 else [tuple(flat[i * size:(i + 1) * size]) for i in range(n_prims)]))
        if a.dataType() == hou.attribData.Float:
            num_f.append(np.asarray(flat, np.float64).reshape(n_prims, size))
        elif a.dataType() == hou.attribData.Int:
            num_i.append(np.asarray(flat, np.int64).reshape(n_prims, size))
        else:
            raws.append(list(flat))
    for parts_ in (num_f, num_i):
        if parts_:
            mat = np.ascontiguousarray(np.concatenate(parts_, axis=1))
            raws.append([mat[i].tobytes() for i in range(n_prims)])
    head = tuple((a.name(), str(a.dataType()), a.size(), a.isArrayType()) for a in rattrs)
    col_digests = _column_digests((top.sessionId(), groom), head, columns, raws, n_prims)

    # t169 round 2: the automatic roots' own columns (AUTO_PRIM_ATTRIBS), read whatever the skip list says
    auto_columns = []
    for name in AUTO_PRIM_ATTRIBS:
        at = geo.findPrimAttrib(name) if name != ATTR_MEASURED else None    # t200 OL21: per row, below
        if at is not None:
            auto_columns.append((name, [prim.attribValue(at) for prim in geo.iterPrims()]
                                 if at.isArrayType() or at.size() > 1 else
                                 list(geo.primFloatAttribValues(name) if at.dataType() == hou.attribData.Float
                                      else geo.primIntAttribValues(name) if at.dataType() == hou.attribData.Int
                                      else geo.primStringAttribValues(name))))
    auto_ovals = [(name, [prim.attribValue(name) for prim in geo.iterPrims()])
                  for name in AUTO_OVAL_ATTRIBS if geo.findPrimAttrib(name) is not None]

    def column(name, default):
        return list(geo.primIntAttribValues(name)) if geo.findPrimAttrib(name) is not None else [default] * n_prims

    # t200 OL21: a lock's measured record (prim `measured`, its rails `rail_d` / `rail_n`, its points' meas_cx /
    # meas_cy) is in its key only when it has one, as take_ex below: the first Measure adds the attributes to every
    # spine, 0 / empty where a lock has none, which the loop reads as no attribute (`prim()` 0, `rail_d` only under
    # rail_n > 0, the section box moved by 0), so the other locks keep their hair
    meas, rail_n = column(ATTR_MEASURED, 0), column(ATTR_RAIL_N, 0)
    rails = ([np.asarray(r, np.float64).tobytes() for r in geo.primFloatListAttribValues(ATTR_RAILS)]
             if geo.findPrimAttrib(ATTR_RAILS) is not None else [b""] * n_prims)
    tips = ([np.asarray(r, np.float64).tobytes() for r in geo.primFloatListAttribValues(ATTR_TIP_RINGS)]
            if geo.findPrimAttrib(ATTR_TIP_RINGS) is not None else [b""] * n_prims)      # t245: the same

    # the tilt (an array a prim) is in a lock's key only when it has one: an untilted lock's key stays what it was
    # before the attribute existed (no recook of the groom for a new, empty attribute)
    tilt_attr = geo.findPrimAttrib(config.ATTR_EDIT_TILT)
    tilts = [tuple(p.attribValue(tilt_attr)) for p in geo.iterPrims()] if tilt_attr is not None else [()] * n_prims
    # t168: the Exclusive root ovals a lock's roots stay out of (whorl_tag's take_ex), in the key only when not empty
    take_attr = geo.findPrimAttrib("take_ex")
    take_ex = [tuple(p.attribValue(take_attr)) for p in geo.iterPrims()] if take_attr is not None else [()] * n_prims
    # v0.4 Root area: a lock of Spread 0 keeps its roots inside its root oval (whorl_tag's oval_only, root_pick); in the
    # key only when on, so the first such lock in a scene does not recook every other lock
    ovals = column("oval_only", 0)
    oval_cols = [(name, [prim.attribValue(name) for prim in geo.iterPrims()])
                 for name in ("oval_c", "oval_a", "oval_b", "oval_sa", "oval_sb", "oval_ctx", "oval_bare")
                 if geo.findPrimAttrib(name) is not None]
    sections = []           # B7': (attribute, values by prim) of the width / thickness multipliers, the same way
    for name in (config.ATTR_EDIT_WIDTH, config.ATTR_EDIT_THICK, config.ATTR_EDIT_SHARE, config.ATTR_EDIT_TIP,
                 config.ATTR_STRAND_RAMP):      # (and a lock's Thickness ramp)
        at = geo.findPrimAttrib(name)
        if at is not None:
            sections.append((name, [tuple(p.attribValue(at)) for p in geo.iterPrims()]))

    lock_ids, excluded = column(config.ATTR_LOCK_ID, -1), column("excluded", 0)
    fx_keys = (list(geo.primStringAttribValues("fx_key")) if geo.findPrimAttrib("fx_key") is not None
               else [""] * n_prims)
    fx_pkeys = (list(geo.primStringAttribValues("fx_pkey")) if geo.findPrimAttrib("fx_pkey") is not None
                else [""] * n_prims)
    fx_ns = list(geo.primIntAttribValues("fx_n")) if geo.findPrimAttrib("fx_n") is not None else [0] * n_prims
    prefix_keys, starts, loads = [], [], []
    disps, pieces = column("disp", -1), column("piece", -1)
    # each spine's points, from one read of the vertices (prim.points() per lock was 16 ms of every cook)
    vertex_prim, vertex_point = grooming_masks._vertex_tables(geo)
    order = np.argsort(vertex_prim, kind="stable")
    spine_points = np.split(vertex_point[order], np.cumsum(np.bincount(vertex_prim, minlength=n_prims))[:-1])         if n_prims else []
    for name, default in (("cache_key", ""), ("cache_mode", ""), ("cached", 0), ("strand_factor", 1.0),
                          ("do_capture", 0), ("drag_seg", 0)):
        if geo.findPrimAttrib(name) is None:
            geo.addAttrib(hou.attribType.Prim, name, default)
    cache = hair_cache()
    for nid in cache.nodes():           # nodes deleted, or from a scene loaded before
        if hou.nodeBySessionId(nid) is None:
            cache.drop_node(nid)
            _drop_merge_layout(nid)
    sid = top.sessionId()
    cache.begin(sid)                    # what this cook touches is in use: never dropped to make room
    if not groom and not deforming:
        # the display at rest reads neither its deformed hair nor the merge that fed the deform: left in
        # the cache they were "what the node shows" (the last state of their slot is never dropped), 270 MB
        # of Helen's limit gone for good once Shot deform had been on
        cache.drop(sid, MERGED_LOCK, DEFORMED_MODE + "hair")
        cache.drop(sid, MERGED_LOCK, MERGED_MODE + "hair_cache")
        _drop_merge_layout(sid, MERGED_MODE + "hair_cache")
    cache.set_limit(sid, undo_cache_limit(top))
    has_disp = geo.findPrimAttrib("disp") is not None
    preview_mode = config.DISPLAY_MODES.index("hair_preview")
    strand_caps = _held_factors(geo, rk, mask_sets, mask_adds, lock_ids, excluded, disps if has_disp else None, mode,
                         light, dragged, drag_f, publishing, groom)
    keys, flags, factors, modes, captures, drags, grows, msets, madds = [], [], [], [], [], [], [], [], []
    akeys, aflags = [], []
    has_excluded = geo.findPrimAttrib("excluded") is not None
    for row in range(n_prims):
        lid = lock_ids[row]
        if groom:   # every lock that is not excluded, whatever its eye, isolate or Display
            grows.append(int(not (has_excluded and excluded[row])))
        disp = disps[row] if has_disp else config.DISPLAY_MODES.index(mode) \
            if mode in config.DISPLAY_MODES else len(config.DISPLAY_MODES) - 1
        # hairgen's density x this (strand_factor): the preview fraction for a lock shown as preview or
        # being dragged, else full; publishing is always full
        f = light if disp == preview_mode else 1.0
        drag = lid in dragged and not publishing
        if drag:
            f = min(f, drag_f)
        if publishing:
            f = 1.0
        f = min(f, strand_caps[row])
        factors.append(f)
        drags.append(int(drag))
        # captured only where a deform reads it (capture_flag): the display while Shot deform is on,
        # the Groom output whenever an anim is wired (it cooks only when something reads it)
        cap = capture_flag(groom, wired, deforming)
        captures.append(cap)
        # a dragged lock's strands are coarser (DRAG_SEGMENTS): kept apart from its full hair, and
        # captured strands apart from plain ones (cache_mode)
        lock_mode = cache_mode(drag, f, cap)
        modes.append(lock_mode)
        piece = pieces[row]
        idx = spine_points[row]
        # the lock's prim attributes digested once (the three keys below share them)
        parts: list[Any] = [shared, col_digests[row]]
        parts.extend(arr[idx].tobytes() for arr in parrays)
        parts.append(rk.get(lid, ()))
        parts.append(tuple(sk[piece * 9:piece * 9 + 9]) if piece >= 0 else ())
        parts.append(f)
        parts.append(cap)
        parts.append(int(drag))
        if tilts[row]:
            parts.append((config.ATTR_EDIT_TILT, tilts[row]))
        if take_ex[row]:
            parts.append(("take_ex", take_ex[row]))
        if meas[row] or rail_n[row] or rails[row] or any(arr[idx].any() for _n, arr in meas_arrays):
            parts.append((ATTR_MEASURED, lock_key([meas[row], rail_n[row], rails[row], tips[row]]
                                                  + [x for n, arr in meas_arrays for x in (n, arr[idx].tobytes())])))
        if ovals[row]:
            parts.append(("oval_only", 1, tuple((name, values[row]) for name, values in oval_cols)))
        for name, values in sections:
            if values[row]:
                parts.append((name, values[row]))
        # the lock's automatic roots: their own key (cook_auto_store), of what their steps read (AUTO_PRIM_ATTRIBS) and
        # no layer and no effect (t169 round 2: it was every prim attribute, so a twist laid out the roots again)
        aparts: list[Any] = [AUTO_KEY_VERSION, shared, lock_key(x for name, values in auto_columns
                                                                for x in (name, values[row]))]
        aparts.extend(arr[idx].tobytes() for arr in auto_parrays)
        aparts.append(rk.get(lid, ()))
        aparts.append(tuple(sk[piece * 9:piece * 9 + 9]) if piece >= 0 else ())
        aparts.extend((f, cap, int(drag)))
        if meas[row]:       # t200 OL21: as in the lock's key, only a measured lock's
            aparts.append((ATTR_MEASURED, meas[row]))
        if ovals[row]:
            aparts.append(("oval_only", 1, tuple((name, values[row]) for name, values in auto_ovals)))
        akey = lock_key(aparts)
        akeys.append(akey)
        # 0 not kept, 1 kept, 2 kept with the order they are thinned in (thin_u: made the first time a layer
        # covers the lock, thin_store)
        if drag:
            # t169 round 2: a drag's ticks keep the automatic roots of its first tick (the release, not a drag, grows
            # the lock in full and lays them out again); `set_drag_preview` forgets them when a drag starts or ends
            hold = (sid, lid, AUTO_MODE + lock_mode)
            kept = _DRAG_HOLD.get(hold)
            if kept is not None and cache.get(sid, lid, AUTO_MODE + lock_mode, kept) is not None:
                akey = akeys[-1] = kept
            else:
                _DRAG_HOLD[hold] = akey
        held = cache.get(sid, lid, AUTO_MODE + lock_mode, akey)
        aflags.append(0 if held is None else 2 if held.findPrimAttrib("thin_u") is not None else 1)
        mset = mask_sets[lid] if 0 <= lid < len(mask_sets) else -1
        msets.append(mset)
        madds.append(float(mask_adds[lid]) if mset >= 0 and lid < len(mask_adds) else 0.0)
        parts.append(mask_hashes[lid] if mset >= 0 else "")
        # v0.3 round 8: the key of the lock's strands under its top effect (the same parts, the stack without it)
        pkey = lock_key(parts + [("fx", fx_pkeys[row])]) if fx_pkeys[row] else ""
        # v0.3: the effects that reach the lock (grooming_fx.cook_fx_stack; "" when none does: the key as before)
        if fx_keys[row]:
            parts.append(("fx", fx_keys[row]))
        key = lock_key(parts)
        keys.append(key)
        held = cache.has(sid, lid, lock_mode, key)
        flags.append(int(held))
        # an edit of the top effect: its strands under it are kept, so the loop loads them and runs that effect alone
        prefix_keys.append(pkey)
        # W3: a lock of one effect has a prefix too (its strands before any effect), so fx_start (the passes skipped)
        # alone does not say whether the prefix is loaded: fx_load does
        load = bool(pkey) and not held and cache.has(sid, lid, PREFIX_MODE + lock_mode, pkey)
        loads.append(int(load))
        starts.append(fx_ns[row] - 1 if load else 0)
    geo.setPrimStringAttribValues("cache_key", keys)
    geo.setPrimStringAttribValues("cache_mode", modes)
    geo.setPrimFloatAttribValues("strand_factor", factors)
    geo.setPrimIntAttribValues("do_capture", captures)
    geo.setPrimIntAttribValues("drag_seg", drags)
    geo.setPrimIntAttribValues("cached", flags)
    geo.addAttrib(hou.attribType.Prim, "fx_prefix_key", "")
    geo.setPrimStringAttribValues("fx_prefix_key", prefix_keys)
    geo.addAttrib(hou.attribType.Prim, "fx_start", 0)
    geo.setPrimIntAttribValues("fx_start", starts)
    geo.addAttrib(hou.attribType.Prim, "fx_load", 0)
    geo.setPrimIntAttribValues("fx_load", loads)
    # density layers: the lock's scope set (mask_skin reads mask_keep_<set> / mask_add_<set>; -1: no layer
    # covers it, the v0.1 nodes alone) and the strands its second scatter lays out
    geo.addAttrib(hou.attribType.Prim, "mask_set", -1)
    geo.setPrimIntAttribValues("mask_set", msets)
    geo.addAttrib(hou.attribType.Prim, "mask_add_n", 0.0)
    geo.setPrimFloatAttribValues("mask_add_n", madds)
    geo.addAttrib(hou.attribType.Prim, "auto_key", "")
    geo.setPrimStringAttribValues("auto_key", akeys)
    geo.addAttrib(hou.attribType.Prim, "auto_cached", 0)
    geo.setPrimIntAttribValues("auto_cached", aflags)
    if groom:
        geo.setPrimIntAttribValues("grows", grows)


AUTO_MODE = "auto:"      # LockCache slot (+ the hair's mode) of a lock's automatic roots, before the layers
PREFIX_MODE = "under:"   # LockCache slot (+ the hair's mode) of a lock's strands under its top effect (v0.3 round 8)


def cook_loop_feed(sop) -> None:
    """Python SOP "loop_feed" before the per-lock loop (W3: a compiled block runs no Python): for every lock to cook
    whose automatic roots (`auto_cached`) or strands under its top effect (`fx_load`) `lock_keys` found in the
    cache, one packed prim holding them, tagged `lock_id` and `feed` (config.LOOP_FEED); the loop takes its own
    (`build_hda._feed_take`). Input 0 is the keyed spines of the locks to cook."""
    geo = sop.geometry()
    geo.clear()
    spines = sop.inputs()[0].geometry()
    if spines is None or spines.findPrimAttrib("auto_key") is None:
        return
    geo.addAttrib(hou.attribType.Prim, config.ATTR_LOCK_ID, 0)
    geo.addAttrib(hou.attribType.Prim, "feed", 0)
    cache = hair_cache()
    sid = sop.parent().sessionId()
    for p in spines.iterPrims():
        lid = p.intAttribValue(config.ATTR_LOCK_ID)
        mode = p.stringAttribValue("cache_mode")
        want = []
        if p.intAttribValue("auto_cached") >= 1:
            want.append((config.LOOP_FEED["auto"], AUTO_MODE + mode, p.stringAttribValue("auto_key"),
                         "the lock's automatic roots"))
        if p.intAttribValue("fx_load"):
            want.append((config.LOOP_FEED["under"], PREFIX_MODE + mode, p.stringAttribValue("fx_prefix_key"),
                         "the lock's strands under its top effect"))
        for kind, slot, key, what in want:
            got = cache.get(sid, lid, slot, key)
            if got is None:
                raise hou.NodeError(what + " are not in the cache")
            packed = geo.createPacked("PackedGeometry")
            packed.setEmbeddedGeometry(got)
            packed.setAttribValue(config.ATTR_LOCK_ID, lid)
            packed.setAttribValue("feed", kind)


def store_lock_hair(sop, spine, hair) -> None:
    """Keep one lock's strands as the per-lock loop grew them (`hair`, a geometry) under its key: the one `put` of
    a lock's hair (tests wrap `put` to count hair grown; qc_tamper / qc_fault wrap this). `spine` is the lock's
    keyed spine prim; `sop` the node that stores (loop_store)."""
    hair_cache().put(sop.parent().sessionId(), spine.intAttribValue(config.ATTR_LOCK_ID),
                     spine.stringAttribValue("cache_mode"), spine.stringAttribValue("cache_key"),
                     hair.freeze(read_only=True))


def cook_loop_store(sop) -> None:
    """Python SOP "loop_store" after the per-lock loop (W3): what each lock's pass left packed (config.LOOP_EMIT), kept
    in the cache as the Python SOPs inside the loop kept it before: its automatic roots (auto_store, then thin_store
    with their thinning order: one state a lock), its strands under and after its top effect (fx_prefix_tap: those
    two states a lock), its strands (cache_store), in that order a lock and the locks in the loop's order. Outputs
    nothing (the merge is hair_cache's). Input 0 the loop, input 1 the keyed spines of the locks it cooked."""
    geo = sop.geometry()
    out = sop.inputs()[0].geometry()
    keyed = sop.inputs()[1].geometry()
    geo.clear()
    if out is None or keyed is None or out.findPrimAttrib("emit") is None:
        return
    spines = {p.intAttribValue(config.ATTR_LOCK_ID): p for p in keyed.iterPrims()}
    cache = hair_cache()
    sid = sop.parent().sessionId()
    emit = config.LOOP_EMIT
    for prim in out.iterPrims():
        spine = spines.get(prim.intAttribValue(config.ATTR_LOCK_ID))
        if spine is None:
            continue
        kind = prim.intAttribValue("emit")
        hair = prim.getEmbeddedGeometry()
        lid = spine.intAttribValue(config.ATTR_LOCK_ID)
        mode = spine.stringAttribValue("cache_mode")
        if kind == emit["strands"]:
            store_lock_hair(sop, spine, hair)
        elif kind in (emit["auto"], emit["thin"]):
            akey = spine.stringAttribValue("auto_key")
            if akey:
                cache.put_derived(sid, lid, AUTO_MODE + mode, akey, hair.freeze(read_only=True))
                cache.keep_only(sid, lid, AUTO_MODE + mode, (akey,))
        elif kind in (emit["under"], emit["top"]):
            pkey = spine.stringAttribValue("fx_prefix_key")
            full = spine.stringAttribValue("cache_key")
            if pkey:
                key = full if kind == emit["top"] else pkey
                cache.put_derived(sid, lid, PREFIX_MODE + mode, key, hair.freeze(read_only=True))
                cache.keep_only(sid, lid, PREFIX_MODE + mode, (pkey, full))


def _cached_hair(sop, with_prim: bool = False):
    """(lock id, name, frozen strands) of every lock that grows, from the cache; input 1 = keyed spines.
    with_prim: (lock id, name, frozen strands, its keyed spine prim)."""
    keyed = sop.inputs()[1].geometry()
    cache = hair_cache()
    sid = sop.parent().sessionId()
    grows = keyed.findPrimAttrib("grows") is not None
    named = keyed.findPrimAttrib(config.ATTR_NAME) is not None
    missing = 0
    for p in keyed.iterPrims():
        if grows and p.intAttribValue("grows") == 0:
            continue
        lid = p.intAttribValue(config.ATTR_LOCK_ID)
        g = cache.get(sid, lid, p.stringAttribValue("cache_mode"), p.stringAttribValue("cache_key"))
        if g is None:
            missing += 1
        else:
            name = p.stringAttribValue(config.ATTR_NAME) if named else ""
            yield (lid, name, g, p) if with_prim else (lid, name, g)
    if missing:
        sop.addWarning(f"{missing} locks have no hair in the cache: change Display and back to cook them")


def outside_oval(node, lock_ids: Sequence[int], data: model.GroomData | None = None) -> dict[int, float]:
    """t152 (the user's pick C): per lock, the share of its skin in the frozen split that lies outside its root oval
    (`logic.share_outside_oval`, its root moved onto the skin as the split does). Locks owning no skin, or with no
    split yet, are left out. Reads only: the spines and the fine scalp as cooked, the frozen split. `data`: the groom
    when the caller has just read it."""
    import numpy as np
    frozen = node.parm(PARM_REGIONS).evalAsGeometry()
    if frozen is None or not len(frozen.iterPoints()):
        return {}
    data = data or view_data(node)
    want = {int(i) for i in lock_ids if data.lock(int(i)) is not None}
    if not want:
        return {}
    spines = _cooked(node, NODE_SPINES)
    scalp = _cooked(node, NODE_SCALP_FINE)
    roots, frames = {}, {}
    for prim in spines.iterPrims():
        lid = prim.intAttribValue(config.ATTR_LOCK_ID)
        if lid in want:
            roots[lid] = tuple(prim.attribValue("root"))
            frames[lid] = _root_frame(spines, prim)
    if not roots:
        return {}
    sinfo = _scalp_info(node, scalp, scalp.findPointAttrib(config.ATTR_GROUP) is not None)
    roots, normals = _roots_on_skin(roots, sinfo["centroids"], scalp, with_normals=True)
    P = np.frombuffer(frozen.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
    owners = frozen.pointIntListAttribValues(ATTR_LOCK_OWNERS)
    weights = frozen.pointFloatListAttribValues(ATTR_OWNER_WEIGHT) \
        if frozen.findPointAttrib(ATTR_OWNER_WEIGHT) is not None else None
    out = {}
    for lid, (w, d, axis, tan) in frames.items():
        fp = logic.root_oval(axis, tan, normals[lid], 0.0, w, d)
        s = logic.share_outside_oval(P, owners, lid, roots[lid], fp, weights)
        if s is not None:
            out[lid] = s
    return out


def geo_stats(node, lock_ids: Sequence[int] | None = None) -> dict:
    """What the hair of these locks (None: every lock that grows) holds as the node shows it now: locks,
    prims (one strand each), points, and the attribute names by class. Read from the per-lock cache
    (geometry intrinsics, no copy), so it costs nothing to ask on every selection."""
    packed = _HAIR_PACKED_PATHS.get(node.sessionId())
    sop = hou.node(packed) if packed else None
    if sop is None:
        sop = next((n for n in node.allSubChildren() if n.name() == "hair_packed"), None)
        if sop is None:
            return {}
        _HAIR_PACKED_PATHS[node.sessionId()] = sop.path()
    shown = node.node("hair_in_use")
    if shown is not None and not shown.evalParm("input"):
        # t163: no shown lock is drawn as hair (Mesh, Guides): nothing of the hair is shown, and reading the keys cooked
        # lock_keys, PREVIEW and SCALP_REGIONS on every edit in Mesh display (the panel's Properties after each one)
        return {}
    want = None if lock_ids is None else {int(i) for i in lock_ids}
    cache = hair_cache()
    sid = node.sessionId()
    keyed = sop.inputs()[1].geometry()
    if keyed is None or keyed.findPrimAttrib("cache_key") is None:
        return {}
    grows = keyed.findPrimAttrib("grows") is not None
    out = {"locks": 0, "prims": 0, "points": 0, "attribs": {}, "mode": ""}
    for p in keyed.iterPrims():
        lid = p.intAttribValue(config.ATTR_LOCK_ID)
        if (want is not None and lid not in want) or (grows and p.intAttribValue("grows") == 0):
            continue
        g = cache.get(sid, lid, p.stringAttribValue("cache_mode"), p.stringAttribValue("cache_key"))
        if g is None:
            continue
        out["locks"] += 1
        out["prims"] += g.intrinsicValue("primitivecount")
        out["points"] += g.intrinsicValue("pointcount")
        # the panel reads "hair" / "hair_preview" / "drag": whether the strands carry the capture is not its
        out["mode"] = out["mode"] or p.stringAttribValue("cache_mode").replace(CAPTURE_MODE, "")
        if not out["attribs"]:
            out["attribs"] = {
                "point": sorted(a.name() for a in g.pointAttribs()),
                "prim": sorted(a.name() for a in g.primAttribs()),
                "vertex": sorted(a.name() for a in g.vertexAttribs()),
                "detail": sorted(a.name() for a in g.globalAttribs()),
            }
    return out


_HAIR_PACKED_PATHS: dict[int, str] = {}


def _stamp_names(geo, keyed, parts) -> None:
    """t247: prim `name` of the merged strands says each lock's name now. A rename regrows nothing, so a kept lock's
    strands still say the name they were grown with. `parts`: (keyed spine, its kept strands); read one strand a
    lock, written only when some lock's differs."""
    attr = config.ATTR_NAME
    if keyed.findPrimAttrib(attr) is None or geo.findPrimAttrib(attr) is None:
        return
    for spine, g in parts:
        if g.findPrimAttrib(attr) is not None and g.intrinsicValue("primitivecount") \
                and g.prim(0).stringAttribValue(attr) != spine.stringAttribValue(attr):
            break
    else:
        return
    now = {p.intAttribValue(config.ATTR_LOCK_ID): p.stringAttribValue(attr) for p in keyed.iterPrims()}
    ids = geo.primIntAttribValues(config.ATTR_LOCK_ID)
    geo.setPrimStringAttribValues(attr, [now.get(i, was) for i, was in zip(ids, geo.primStringAttribValues(attr))])


def cook_hair_cache(sop) -> None:
    """Python SOPs "hair_cache" (the display's strands: every lock shown and not excluded; the display's
    shot deform reads it) and "groom_cache" (output 1 "Groom" and publish: every lock not excluded, full):
    the strands of every lock that grows, from the cache, merged. Input 0 is the per-lock loop (it
    stored the missing ones), input 1 the keyed spines."""
    geo = sop.geometry()
    geo.clear()
    parts = list(_cached_hair(sop, with_prim=True))
    # The merge of every lock (4 M points on Helen, 0.23 s) is kept frozen, by the locks and keys it
    # holds: an eye, isolate or Display change recooks this node with the same locks, and merging the
    # one frozen geometry costs 0.006 s. Only the last merge per node and output is kept.
    which = MERGED_MODE + sop.name()
    key = lock_key([(lid, p.stringAttribValue("cache_mode"), p.stringAttribValue("cache_key"))
                    for lid, _name, _g, p in parts])
    cache = hair_cache()
    sid = sop.parent().sessionId()
    whole = cache.get(sid, MERGED_LOCK, which, key)
    if whole is None:
        items = [(lid, p.stringAttribValue("cache_mode"), p.stringAttribValue("cache_key"))
                 for lid, _name, _g, p in parts]
        geos = [g for _lid, _name, g, _p in parts]
        # W3: a few locks changed with the same strands and points (an effect or a look edit): the last
        # merge with those locks' values written over (0.03-0.06 s on Helen against 0.25 s); else merge all
        whole = _splice_merge(cache, sid, which, items, geos)
        if whole is None:
            merged = hou.Geometry()
            for g in geos:
                merged.merge(g)
            whole = merged.freeze(read_only=True)
        cache.drop(sid, MERGED_LOCK, which)
        cache.put_derived(sid, MERGED_LOCK, which, key, whole)
        _MERGE_LAYOUT[(sid, which)] = (key, items, geos)
    geo.merge(whole)
    _stamp_names(geo, sop.inputs()[1].geometry(), [(p, g) for _lid, _name, g, p in parts])


# W3: what each node's last merge (hair_cache / groom_cache) was made of: (key, [(lock, mode, cache key)], the
# frozen parts in order). The next merge with a few locks changed writes their values over a copy of it.
_MERGE_LAYOUT: dict = {}
SPLICE_MAX_LOCKS = 6                 # more changed locks than this: merging every lock is as fast (10: 0.36 s)
_SPLICE_TYPES = {
    "Float32": (hou.numericData.Float32, "<f4"), "Float64": (hou.numericData.Float64, "<f8"),
    "Int32": (hou.numericData.Int32, "<i4"), "Int64": (hou.numericData.Int64, "<i8"),
} if hou is not None else {}


def _drop_merge_layout(sid: int, which: str | None = None) -> None:
    for k in [k for k in _MERGE_LAYOUT if k[0] == sid and (which is None or k[1] == which)]:
        del _MERGE_LAYOUT[k]


def _part_schema(g):
    """What a part's merge depends on beyond its values: its attributes (class, name, type, size, default),
    groups and detail values. Two parts with the same schema and topology merge into the same layout."""
    out = []
    for cls, attribs in (("pt", g.pointAttribs()), ("prim", g.primAttribs()), ("vtx", g.vertexAttribs()),
                         ("det", g.globalAttribs())):
        for a in attribs:
            numeric = a.dataType() in (hou.attribData.Float, hou.attribData.Int)
            out.append((cls, a.name(), str(a.dataType()), str(a.numericDataType()) if numeric else "",
                        a.size(), a.isArrayType(), a.qualifier(), repr(a.defaultValue())))
    out.append(("groups", tuple(x.name() for x in g.pointGroups()), tuple(x.name() for x in g.primGroups()),
                tuple(x.name() for x in g.edgeGroups()), tuple(x.name() for x in g.vertexGroups())))
    out.append(("det_values", tuple(repr(g.attribValue(a.name())) for a in g.globalAttribs())))
    return out


def _part_topology(g):
    """Counts, and each prim's type, closed flag, vertex count and first point: strands whose points run in
    prim order (what the per-lock loop makes) have the same topology when these are equal."""
    sig = [g.intrinsicValue("pointcount"), g.intrinsicValue("vertexcount"), g.intrinsicValue("primitivecount")]
    for p in g.iterPrims():
        n = p.numVertices()
        sig.append((p.type(), n, p.vertex(0).point().number() if n else -1,
                    p.intrinsicValue("closed") if n else 0))
    return sig


def _splice_merge(cache, sid: int, which: str, items: list, geos: list):
    """The merge of these parts made from the last one (`_MERGE_LAYOUT`), when the locks are the same in the
    same order and each changed part has the same topology and attributes as the one it replaces; None when
    it cannot be (then everything is merged). The result is the same geometry as a fresh merge: the same
    prims, points and vertices in the same order and every attribute value, the changed parts' values
    written over their ranges."""
    rec = _MERGE_LAYOUT.get((sid, which))
    if rec is None or hou is None:
        return None
    import numpy as np
    old_key, old_items, old_geos = rec
    if len(old_items) != len(items) or any(a[0] != b[0] for a, b in zip(old_items, items)):
        return None
    changed = [i for i, (a, b) in enumerate(zip(old_items, items)) if a != b or old_geos[i] is not geos[i]]
    if not changed or len(changed) > SPLICE_MAX_LOCKS:
        return None
    last = cache.get(sid, MERGED_LOCK, which, old_key)
    if last is None:
        return None
    for i in changed:
        if _part_schema(old_geos[i]) != _part_schema(geos[i]) or \
                _part_topology(old_geos[i]) != _part_topology(geos[i]):
            return None
    if any(a.isArrayType() for attribs in (last.pointAttribs(), last.primAttribs(), last.vertexAttribs())
           for a in attribs):
        return None
    # where each part starts in the merge
    starts = {"pt": [0], "prim": [0], "vtx": [0]}
    for g in old_geos:
        starts["pt"].append(starts["pt"][-1] + g.intrinsicValue("pointcount"))
        starts["prim"].append(starts["prim"][-1] + g.intrinsicValue("primitivecount"))
        starts["vtx"].append(starts["vtx"][-1] + g.intrinsicValue("vertexcount"))
    out = hou.Geometry()
    out.merge(last)
    for cls, attribs, get_f, set_f, get_i, set_i, get_s, set_s in (
            ("pt", out.pointAttribs(), out.pointFloatAttribValuesAsString, out.setPointFloatAttribValuesFromString,
             out.pointIntAttribValuesAsString, out.setPointIntAttribValuesFromString,
             out.pointStringAttribValues, out.setPointStringAttribValues),
            ("prim", out.primAttribs(), out.primFloatAttribValuesAsString, out.setPrimFloatAttribValuesFromString,
             out.primIntAttribValuesAsString, out.setPrimIntAttribValuesFromString,
             out.primStringAttribValues, out.setPrimStringAttribValues),
            ("vtx", out.vertexAttribs(), out.vertexFloatAttribValuesAsString,
             out.setVertexFloatAttribValuesFromString, out.vertexIntAttribValuesAsString,
             out.setVertexIntAttribValuesFromString, out.vertexStringAttribValues,
             out.setVertexStringAttribValues)):
        st = starts[cls]
        find = {"pt": "findPointAttrib", "prim": "findPrimAttrib", "vtx": "findVertexAttrib"}[cls]
        for a in attribs:
            name = a.name()
            kind = a.dataType()
            # an attribute another lock brought into the merge: the changed parts lack it as their old parts
            # did (same schema), so their range holds the attribute's default before and after (t118: an
            # added Length's attribute on one lock, a second Length on another)
            has = [i for i in changed if getattr(geos[i], find)(name) is not None]
            if not has:
                continue
            if kind == hou.attribData.String:
                news = {i: _part_values(geos[i], cls, name, None) for i in has}
                if all(news[i] == _part_values(old_geos[i], cls, name, None) for i in has):
                    continue
                vals = list(get_s(name))
                for i in has:
                    vals[st[i]:st[i + 1]] = news[i]
                set_s(name, vals)
                continue
            if kind not in (hou.attribData.Float, hou.attribData.Int):
                return None
            spec = _SPLICE_TYPES.get(str(a.numericDataType()).split(".")[-1])
            if spec is None:
                return None
            ntype, dtype = spec
            news = {i: _part_values(geos[i], cls, name, ntype) for i in has}
            if all(news[i] == _part_values(old_geos[i], cls, name, ntype) for i in has):
                continue
            getter, setter = (get_f, set_f) if kind == hou.attribData.Float else (get_i, set_i)
            arr = np.frombuffer(getter(name, ntype), dtype=dtype).copy()
            size = a.size()
            for i in has:
                arr[st[i] * size:st[i + 1] * size] = np.frombuffer(news[i], dtype=dtype)
            setter(name, arr.tobytes(), ntype)
    return out.freeze(read_only=True)


def _part_values(g, cls: str, name: str, ntype):
    """One attribute's values of a part: bytes in `ntype` (numeric) or a tuple of strings (ntype None)."""
    if ntype is None:
        return {"pt": g.pointStringAttribValues, "prim": g.primStringAttribValues,
                "vtx": g.vertexStringAttribValues}[cls](name)
    a = {"pt": g.findPointAttrib, "prim": g.findPrimAttrib, "vtx": g.findVertexAttrib}[cls](name)
    if a.dataType() == hou.attribData.Float:
        return {"pt": g.pointFloatAttribValuesAsString, "prim": g.primFloatAttribValuesAsString,
                "vtx": g.vertexFloatAttribValuesAsString}[cls](name, ntype)
    return {"pt": g.pointIntAttribValuesAsString, "prim": g.primIntAttribValuesAsString,
            "vtx": g.vertexIntAttribValuesAsString}[cls](name, ntype)


def _display_copy(g):
    """A lock's cached strands for the packed display, without the shot deform's capture: the packed
    display is never deformed, and pCaptPts / pCaptWeights (~800 B a point at maxpt 100) copied into the
    coloured and see-through versions took Helen to 5.9-9.5 GB with the anim wired (review t48)."""
    out = hou.Geometry()
    out.merge(g)
    for name in ("pCaptPts", "pCaptWeights"):
        a = out.findPointAttrib(name)
        if a is not None:
            a.destroy()
    return out


GROOM_CAPTURE_MODE = "groom:capture"     # LockCache slot of a lock's captured strands (full hair) for a deform
DEFORMED_MODE = "deformed:"              # LockCache slot (MERGED_LOCK) of the display's deformed hair, a state
DEFORM_KIND = "piece-u-1"                # which shot deform made a deformed state (in its key)


def capture_slot(hair_mode: str) -> str:
    """The LockCache slot of a lock's captured strands by the slot of the hair they were made from: the full
    hair's (output 1, and the display in Hair) is GROOM_CAPTURE_MODE, a preview's or a drag's its own, so the
    display in Hair preview and output 1 do not take turns in the one capture a lock keeps."""
    return GROOM_CAPTURE_MODE if hair_mode == "hair" else GROOM_CAPTURE_MODE + ":" + hair_mode


def _deform_key(sop, keyed, anim) -> str:
    """Key of the display's deformed hair: the locks that grow with the state of their hair, and what deforms
    them (the animated mesh's points at this frame, the capture radius)."""
    grows = keyed.findPrimAttrib("grows") is not None
    locks = [(p.intAttribValue(config.ATTR_LOCK_ID), p.stringAttribValue("cache_mode"), p.stringAttribValue("cache_key"))
             for p in keyed.iterPrims() if not grows or p.intAttribValue("grows")]
    top = sop.parent()
    radius = top.evalParm("deform_radius") if top.parm("deform_radius") is not None else 0.0
    # DEFORM_KIND: the state is what the piece deform made (v0.2b B-3), never a v0.1 Point Deform state of the session
    return lock_key([anim.pointFloatAttribValuesAsString("P"), radius, locks, DEFORM_KIND])


def cook_deform_keys(sop) -> None:
    """Python SOP "deform_keys" (display, Shot deform on): the detail `deform_key` (`_deform_key`) and
    `deform_cached`: the deformed hair of exactly this state is in the cache, so the switch after it reads it
    there and neither the capture loop nor the Point Deform cooks. An undo with Shot deform on then costs what
    it costs at rest. Input 0 the keyed spines (`lock_keys`), input 1 ANIM_HAIR."""
    keyed, anim = (i.geometry() for i in sop.inputs()[:2])
    key = _deform_key(sop, keyed, anim)
    if len(sop.inputs()) > 2 and keyed.findPrimAttrib(ATTR_DRAWN) is not None and any(keyed.primIntAttribValues(ATTR_DRAWN)):
        # drawn locks follow the animated scalp (v0.2b U2): its points at this frame are part of the state
        key = lock_key([key, sop.inputs()[2].geometry().pointFloatAttribValuesAsString("P")])
    geo = sop.geometry()
    geo.clear()
    geo.addAttrib(hou.attribType.Global, "deform_key", "")
    geo.setGlobalAttribValue("deform_key", key)
    geo.addAttrib(hou.attribType.Global, "deform_cached", 0)
    geo.setGlobalAttribValue("deform_cached", int(hair_cache().has(sop.parent().sessionId(), MERGED_LOCK, DEFORMED_MODE + "hair", key)))


def cook_deform_store(sop) -> None:
    """Python SOP "deform_store": keep the display's deformed hair (input 0, without the capture) under
    `deform_keys`' key (input 1) and pass it on. States of another frame are dropped first (they can never be
    read again but by going back to that frame), and the states together hold at most the node's "Deformed
    undo, GB" (`undo_deform_limit`; the user's decision on B6, 2026-11-15: memory, not a packed display), the
    oldest going first; the state in use always stays. A state is the whole deformed groom, so it is large;
    it is held apart from "Undo cache, GB" (`LockCache.APART`), so the hair's own states and the deformed ones
    never push each other out, and neither limit is exceeded."""
    keys = sop.inputs()[1].geometry()
    key = keys.attribValue("deform_key")
    cache = hair_cache()
    top = sop.parent()
    sid = top.sessionId()
    slot = DEFORMED_MODE + "hair"
    frame = hou.frame()
    if _DEFORM_FRAME.get(sid) != frame:
        cache.drop(sid, MERGED_LOCK, slot)
        _DEFORM_FRAME[sid] = frame
    cache.put_derived(sid, MERGED_LOCK, slot, key, sop.geometry().freeze(read_only=True))
    cache.keep_bytes(sid, MERGED_LOCK, slot, undo_deform_limit(top))


_DEFORM_FRAME: dict[int, float] = {}     # node session id -> the frame its deformed states are of


def cook_deform_load(sop) -> None:
    """Python SOP "deform_load": the display's deformed hair of this state from the cache (`deform_keys`,
    input 0, saw it there)."""
    geo = sop.geometry()
    key = geo.attribValue("deform_key") if geo.findGlobalAttrib("deform_key") is not None else ""
    geo.clear()
    got = hair_cache().get(sop.parent().sessionId(), MERGED_LOCK, DEFORMED_MODE + "hair", key)
    if got is None:
        raise hou.NodeError("the deformed hair is not in the cache")
    geo.merge(got)


def cook_capture_keys(sop) -> None:
    """Python SOP "groom_capture_keys": the keyed spines of output 1 (input 0, `groom_keys`) with
    `capt_cached` per lock: its captured strands for this state of its hair are in the cache. Input 1 is
    `groom_cache`: read so that every lock's hair is in the cache before the capture loop asks for it."""
    geo = sop.geometry()
    sop.inputs()[1].geometry()
    cache = hair_cache()
    sid = sop.parent().sessionId()
    geo.addAttrib(hou.attribType.Prim, "capt_cached", 0)
    geo.setPrimIntAttribValues("capt_cached", [
        int(cache.has(sid, p.intAttribValue(config.ATTR_LOCK_ID), capture_slot(p.stringAttribValue("cache_mode")),
                      p.stringAttribValue("cache_key")))
        for p in geo.iterPrims()])


def cook_capture_load(sop) -> None:
    """Python SOP "groom_capture_load", first node of the capture loop: this lock's cached strands with the
    contract's attributes only (what GROOM_REST keeps). Input 0 is the lock's keyed spine."""
    geo = sop.geometry()
    prims = geo.prims()
    spine = prims[0] if prims else None
    key = (spine.intAttribValue(config.ATTR_LOCK_ID), spine.stringAttribValue("cache_mode"),
           spine.stringAttribValue("cache_key")) if spine is not None else None
    geo.clear()
    if key is None:
        return
    g = hair_cache().get(sop.parent().sessionId(), *key)
    if g is None:
        sop.addWarning("a lock's hair is not in the cache: read output 1 again")
        return
    geo.merge(g)
    keep = set(config.GROOM_ATTRIBS)
    for attribs in (geo.pointAttribs(), geo.primAttribs(), geo.vertexAttribs(), geo.globalAttribs()):
        for a in attribs:
            if a.name() != "P" and a.name() not in keep:
                a.destroy()


def cook_capture_store(sop) -> None:
    """Python SOP "groom_capture_store", last node of the capture loop: keep this lock's captured strands
    under its hair's key (GROOM_CAPTURE_MODE), then output nothing. Input 1 is the lock's keyed spine.
    Stored with `put_derived`: a capture from cached strands, not a cook of the lock's hair."""
    geo = sop.geometry()
    prims = sop.inputs()[1].geometry().prims()
    if prims:
        p = prims[0]
        sid, lid, key = sop.parent().sessionId(), p.intAttribValue(config.ATTR_LOCK_ID), p.stringAttribValue("cache_key")
        # one capture a lock, outside the undo cache's count (size 0): the captures of a whole groom are
        # larger than any sensible limit (Helen 3.3 GB) and would push every hair state out of it, while a
        # capture is made again from cached strands in a moment. `undo_cache_usage` reports them apart
        cache = hair_cache()
        slot = capture_slot(p.stringAttribValue("cache_mode"))
        cache.put_derived(sid, lid, slot, key, geo.freeze(read_only=True), size=0)
        cache.keep_only(sid, lid, slot, (key,))
    geo.clear()


def cook_groom_captured(sop) -> None:
    """Python SOP "groom_capture_all" (output 1's deform reads it; it cooks only when the deformed output is
    read): every lock of the rest groom with its Point Deform capture to the rest hair mesh, merged.
    Input 0 the capture loop (it stored what was missing), 1 the keyed spines (`groom_capture_keys`).

    A lock is captured once per state of its hair (its cache key) and kept under GROOM_CAPTURE_MODE: an edit
    captures the locks it changed, a frame change nothing. These entries are 800 B a point: only the one of
    the hair's current state is kept per lock (an undo captures its locks again from their cached strands,
    it regrows nothing)."""
    geo = sop.geometry()
    geo.clear()
    keyed = sop.inputs()[1].geometry()
    cache = hair_cache()
    sid = sop.parent().sessionId()
    grows = keyed.findPrimAttrib("grows") is not None
    missing = 0
    parts = []
    for p in keyed.iterPrims():
        if grows and p.intAttribValue("grows") == 0:
            continue
        got = cache.get(sid, p.intAttribValue(config.ATTR_LOCK_ID), capture_slot(p.stringAttribValue("cache_mode")),
                        p.stringAttribValue("cache_key"))
        if got is None:
            missing += 1
        else:
            geo.merge(got)
            parts.append((p, got))
    _stamp_names(geo, keyed, parts)
    if missing:
        sop.addWarning(f"{missing} locks have no capture in the cache: read output 1 again")


def cook_hair_packed(sop) -> None:
    """Python SOP "hair_packed": the display's hair, one packed primitive per lock embedding its cached
    strands (no copy). Merging 4 M points into one geometry made every edit and every hide re-upload the
    whole groom to the viewport; packed, the viewport keeps the locks that did not change.
    Locks in `strand_ids` are drawn as strands (the viewport draws no width ramp inside a packed prim):
    their packed prim stays, empty, so every lock keeps prim number = its place among the packed prims
    and a viewport selection of packed locks still means the same locks; their strands come after.
    A lock out of focus is drawn as `others_mode` says (config.OTHERS_MODES, the user's pick 2026-12-09): input 2
    holds one packed fragment a lock by name, the smooth Ghost (`made_ghost_pack`) or P7 D's outline
    (`made_outline_pack`), embedded as it is; Nearby keeps only the locks input 3 names (`made_near`), Hidden none
    (their packed prims stay, empty, so prim numbers keep their locks); a lock with no fragment keeps the
    see-through copy of its strands. As displayed (t203) embeds no fragment: every lock out of focus keeps its own
    display, its hair as that copy, its colour mixed further towards the grey (config.as_displayed_mix)."""
    geo = sop.geometry()
    geo.clear()
    lid_attr = geo.addAttrib(hou.attribType.Prim, config.ATTR_LOCK_ID, -1)
    name_attr = geo.addAttrib(hou.attribType.Prim, config.ATTR_NAME, "")
    cd_attr = {1: "group_cd", 3: "whorl_cd"}.get(int(sop.parent().evalParm("color_by")), "lock_cd")
    cache = hair_cache()
    sid = sop.parent().sessionId()
    # Quick shade (t166): every lock drawn as strands (ribbons at their width) but those out of focus, which keep
    # the drawing others_mode gives them
    shade = shade_on(sop.parent())
    every = strands_all(sop.parent()) or shade
    strands = set(strand_ids(sop.parent()))
    focus = set(focus_ids(sop.parent()))
    carried = set(carried_ids(sop.parent()))
    alpha = round(xray_opacity(sop.parent()), 4)
    empty = _EMPTY_FROZEN() if strands or every or carried else None
    outlines = _outline_fragments(sop) if focus else {}
    others = others_mode(sop.parent()) if focus else "Outline"
    near = _near_locks(sop) if others == "Nearby" else None
    gmix = round(config.as_displayed_mix(alpha) if others == config.OTHERS_AS_DISPLAYED else config.GHOST_MIX, 4)
    unpacked = []
    whole, rows = every and not shade, []       # the whole groom as strands: its merge is kept (`_whole_strands`)
    if shade:
        _drop_whole(sid)
    for lid, name, g, sp in _cached_hair(sop, with_prim=True):
        # The viewport does not tint embedded geometry with the packed prim's Cd (it drew Helen white):
        # the colour goes inside, on a copy of the lock's strands made once per colour and kept in the
        # cache, so a colour change copies, an edit copies one lock, and nothing regrows.
        cd = tuple(round(c, 4) for c in sp.attribValue(cd_attr))
        mode, key = sp.stringAttribValue("cache_mode") + "#cd", f"{sp.stringAttribValue('cache_key')}|{cd}"
        coloured = cache.get(sid, lid, mode, key)
        if coloured is None:
            tinted = _display_copy(g)
            # the colour is the attribute's default: every strand has it and no value is written per strand
            # (a tuple of 3 floats a strand through Python was most of the 30 ms this node cost after an undo)
            tinted.addAttrib(hou.attribType.Prim, "Cd", cd)
            coloured = tinted.freeze(read_only=True)
            cache.put_derived(sid, lid, mode, key, coloured)
        gkey = f"{key}|ghost|{alpha}|{gmix}"
        # only the copies of the hair shown now are kept: a copy is made in a few ms from the lock's cached
        # strands, so the copies of earlier states (as large as the hair itself, by the count) would only
        # halve what the undo cache holds
        cache.keep_only(sid, lid, mode, (key, gkey))
        rows.append((lid, name, key, coloured))
        if whole:
            continue
        prim = geo.createPacked("PackedGeometry")
        if lid in carried:
            prim.setEmbeddedGeometry(empty)      # a drag draws this lock's hair on its new spine
            if (every or lid in strands) and not (shade and focus and lid not in focus):
                unpacked.append(_stand_in(coloured))
        elif (every or lid in strands) and not (shade and focus and lid not in focus):
            # hair_packed_color gives them their colour, or the see-through grey
            prim.setEmbeddedGeometry(empty)
            unpacked.append(coloured)
        elif focus and lid not in focus and (others == "Hidden" or (near is not None and lid not in near)):
            prim.setEmbeddedGeometry(_EMPTY_FROZEN())
        elif focus and lid not in focus and name in outlines:
            prim.setEmbeddedGeometry(outlines[name])
        elif focus and lid not in focus:
            # out of focus: see-through grey, a copy made once per colour and kept like the coloured one
            ghost = cache.get(sid, lid, mode, gkey)
            if ghost is None:
                m = gmix
                gcd = tuple(c * (1 - m) + t * m for c, t in zip(cd, config.GHOST_TINT))
                tinted = _display_copy(g)
                tinted.addAttrib(hou.attribType.Prim, "Cd", gcd)
                tinted.addAttrib(hou.attribType.Prim, "Alpha", float(alpha))
                ghost = tinted.freeze(read_only=True)
                cache.put_derived(sid, lid, mode, gkey, ghost)
            prim.setEmbeddedGeometry(ghost)
        else:
            prim.setEmbeddedGeometry(coloured)
        prim.setAttribValue(lid_attr, lid)
        prim.setAttribValue(name_attr, name)
    for g in unpacked:  # the cached strands carry lock_id and name
        geo.merge(g)
    if whole:
        _whole_strands(geo, rows, focus | carried, carried, cache, sid, empty)
        _watch_whole(sop.parent())
    elif not _whole_usable(rows, sid):
        _drop_whole(sid)


def _stand_in(strands):
    """One strand of a carried lock, all its points on its root (nothing to see). With the only lock drawn as strands
    left out whole, the display lost every open curve and their attributes (`gl_shadeopencurves`, `width` ...), and the
    viewport drew the packed locks round it much fainter until the release (t235)."""
    out = hou.Geometry()
    if not strands.intrinsicValue("primitivecount"):
        return out
    verb = hou.sopNodeTypeCategory().nodeVerb("blast")
    verb.setParms({"group": "0", "grouptype": 4, "negate": 1})
    verb.execute(out, [strands])
    n = out.intrinsicValue("pointcount")
    if n:
        out.setPointFloatAttribValues("P", tuple(out.iterPoints()[0].position()) * n)
    return out


OTHERS_MODE = "others#"


def _drop_whole(sid: int) -> None:
    hair_cache().drop(sid, MERGED_LOCK, OTHERS_MODE)
    _drop_merge_layout(sid, OTHERS_MODE)


def _whole_usable(rows, sid: int) -> bool:
    """X off with locks picked: the whole groom's merge is not drawn but kept (the user, 2026-12-17: "Dung them RAM"), so
    clearing the pick does not merge every lock again. Not once it could not be written over any more: more locks changed
    than `_splice_strands` takes, a lock it does not hold, or a merge without the locks being edited (`_strands_apart`).
    That also bounds the older strands its record holds to those few locks. Hidden locks may be missing here."""
    rec = _MERGE_LAYOUT.get((sid, OTHERS_MODE))
    if rec is None or not rows:
        return False
    was = {lid: key for lid, _mode, key in rec[1][1:]}
    return all(lid in was and repr((lid, name)) in rec[1][0][2] for lid, name, _key, _g in rows) and \
        sum(was[lid] != key for lid, _name, key, _g in rows) <= SPLICE_MAX_LOCKS


def _watch_whole(node) -> None:
    """The kept merge goes with its node or its scene: the cache itself only looks for deleted nodes when another MONO
    Grooming node cooks. An undo of the delete merges again."""
    watched = getattr(sys, "_mono_grooming_whole_watched", None)
    if watched is None:
        watched = sys._mono_grooming_whole_watched = set()
        hou.hipFile.addEventCallback(_scene_gone)
    sid = node.sessionId()
    if sid not in watched:
        watched.add(sid)
        node.addEventCallback((hou.nodeEventType.BeingDeleted,), _node_gone)


def _node_gone(event_type=None, node=None, **_kw) -> None:
    sid = node.sessionId()
    _drop_whole(sid)
    getattr(sys, "_mono_grooming_whole_watched", set()).discard(sid)


def _scene_gone(event_type) -> None:
    if event_type not in (hou.hipFileEventType.BeforeClear, hou.hipFileEventType.BeforeLoad):
        return
    for sid in [k[0] for k in _MERGE_LAYOUT if k[1] == OTHERS_MODE] + list(hair_cache().nodes()):
        _drop_whole(sid)
    getattr(sys, "_mono_grooming_whole_watched", set()).clear()


def _whole_strands(geo, rows, apart: set, carried: set, cache, sid: int, empty) -> None:
    """Every lock as strands, Shade off: the packed prims, then the locks in their order. Merging them (6.5 M points on
    Helen) takes 0.35-0.45 s, so ONE frozen merge of the groom is kept, whatever is picked and with X off too
    (`_whole_usable`): a pick costs nothing, a few changed locks are written over it or cut out and added again at the
    end (`_splice_strands`), and a drag folds its locks' strands on their roots. With X on, an edit that gives the
    locks in focus other points keeps the rest merged without them instead (`_strands_apart`), so the edits after it cost those locks' own copy.
    As large as the groom (~0.4 GB on Helen), outside the undo cache's count (`side_caches` shows it)."""
    items = [(-1, "", repr([(lid, name) for lid, name, _key, _g in rows]))] + [(lid, "", key) for lid, _n, key, _g in rows]
    key, rec = repr(items), _MERGE_LAYOUT.get((sid, OTHERS_MODE))
    whole = cache.get(sid, MERGED_LOCK, OTHERS_MODE, key) if rec is not None and rec[0] == key else None
    if whole is None:
        base_key = _apart_key(rows, apart)
        if apart and cache.has(sid, MERGED_LOCK, OTHERS_MODE, base_key):
            _strands_apart(geo, rows, apart, carried, cache, sid, empty)
            return
        packs = rec[2][0] if rec is not None and rec[1][0] == items[0] else _empty_packs(rows, empty)
        geos = [packs] + [g for _lid, _name, _key, g in rows]
        # only locks in focus changed, X on: more edits of them follow, each cheaper without them in the merge than cut
        editing = apart and rec is not None and len(rec[1]) == len(items) and \
            set(items) - set(rec[1]) <= {it for it in items if it[0] in apart}
        spliced = _splice_strands(cache, sid, items, geos, may_cut=not editing)
        whole, order = spliced if spliced is not None else (None, list(range(len(items))))
        if whole is None and editing:
            _strands_apart(geo, rows, apart, carried, cache, sid, empty)
            return
        if whole is None:
            cache.drop(sid, MERGED_LOCK, OTHERS_MODE)       # before the new one is made: never two
            work = hou.Geometry()
            for g in geos:
                work.merge(g)
            whole = work.freeze(read_only=True)
        cache.drop(sid, MERGED_LOCK, OTHERS_MODE)
        cache.put_derived(sid, MERGED_LOCK, OTHERS_MODE, key, whole, 0)
        rec = _MERGE_LAYOUT[(sid, OTHERS_MODE)] = (key, [items[i] for i in order], [geos[i] for i in order])
    geo.clear()
    geo.merge(whole)
    if carried:
        _fold_strands(geo, [(it[0], g.intrinsicValue("pointcount")) for it, g in zip(rec[1][1:], rec[2][1:])], carried)


def _wrangle_range(geo, code: str, cls: str, first: int, count: int, other=None):
    """`geo` with a snippet run on one range of its points ("pt") or prims ("prim"); `other` is input 1. A few ms on 6.5 M
    points, where reading and writing P through Python took 85."""
    verb = hou.sopNodeTypeCategory().nodeVerb("attribvop")      # an Attribute Wrangle is this verb with a snippet
    verb.setParms({"bindclass": 2 if cls == "pt" else 1, "bindgrouptype": 3 if cls == "pt" else 4, "vexsrc": 3,
                   "bindgroup": f"{first}-{first + count - 1}", "vexsnippet": code})
    out = hou.Geometry()
    verb.execute(out, [geo] if other is None else [geo, other])
    return out


def _fold_strands(geo, counts: list, lids: set) -> None:
    """The strands of `lids` on one place each, their first root: nothing to see, and the display keeps its curves and
    their attributes (as `_stand_in`). counts: (lock, its points) in the geometry's order, after the packed prims' own."""
    at = geo.intrinsicValue("pointcount") - sum(n for _lid, n in counts)
    for lid, n in counts:
        if lid in lids and n:
            out = _wrangle_range(geo, f'v@P = point(0, "P", {at});', "pt", at, n)
            geo.clear()
            geo.merge(out)
        at += n


_VEX_BIND = {("Float", 1): "f", ("Float", 2): "u", ("Float", 3): "v", ("Float", 4): "p", ("Int", 1): "i", ("String", 1): "s"}


def _splice_strands(cache, sid: int, items: list, geos: list, may_cut: bool = True):
    """The whole groom's merge with a few locks changed, from the last one: (geometry, the parts' order in it, as places
    in `items`), or None (other locks, too many changed, another attribute, a kind VEX does not bind here). A lock with the
    same strands and counts gets its new values by VEX on its own range (10 ms); one with other strands (its width, its
    density, a longer shape) is cut out and merged again at the end (0.15-0.3 s on Helen, where all of them take 0.35-0.45);
    not `may_cut`: None then."""
    import numpy as np
    from apps.houdini import grooming_masks
    rec = _MERGE_LAYOUT.get((sid, OTHERS_MODE))
    if rec is None or rec[1][0] != items[0]:
        return None
    old_key, old_items, old_geos = rec
    place = {it[0]: i for i, it in enumerate(items)}
    if len(old_items) != len(items) or {it[0] for it in old_items} != set(place):
        return None
    order = [place[it[0]] for it in old_items]              # where each part of the last merge is in `items`
    changed = [k for k, i in enumerate(order) if old_items[k] != items[i]]
    last = cache.get(sid, MERGED_LOCK, OTHERS_MODE, old_key)
    if last is None or not changed or len(changed) > SPLICE_MAX_LOCKS:
        return None

    def first(cls: str, k: int) -> int:
        return sum(g.intrinsicValue(cls) for g in old_geos[:k])

    work, cut = [], []
    for k in changed:
        was, now = old_geos[k], geos[order[k]]
        if _part_schema(was) != _part_schema(now) or now.vertexAttribs():
            return None
        if any(was.intrinsicValue(n) != now.intrinsicValue(n) for n in ("pointcount", "vertexcount", "primitivecount")) \
                or not all(np.array_equal(a, b) for a, b in zip(grooming_masks._vertex_tables(was),
                                                                grooming_masks._vertex_tables(now))):
            if not may_cut:
                return None
            cut.append(k)
            continue
        for cls, count, attribs in (("pt", "pointcount", now.pointAttribs()), ("prim", "primitivecount", now.primAttribs())):
            at, code = first(count, k), []
            for a in attribs:
                kind = str(a.dataType()).split(".")[-1]
                spec = None if kind == "String" else _SPLICE_TYPES.get(str(a.numericDataType()).split(".")[-1])
                if a.isArrayType() or (kind != "String" and spec is None):
                    return None
                ntype = spec[0] if spec else None
                if _part_values(was, cls, a.name(), ntype) == _part_values(now, cls, a.name(), ntype):
                    continue
                bind = _VEX_BIND.get((kind, a.size()))
                if bind is None or a.name() == "group":
                    return None
                code.append(f'{bind}@{a.name()} = {"point" if cls == "pt" else "prim"}(1, "{a.name()}", '
                            f'@{"ptnum" if cls == "pt" else "primnum"} - {at});')
            if code:
                work.append(("\n".join(code), cls, at, now.intrinsicValue(count), now))
    out = last
    for code, cls, at, count, now in work:
        out = _wrangle_range(out, code, cls, at, count, now)
    if cut:
        ranges = [(first("pointcount", k), old_geos[k].intrinsicValue("pointcount")) for k in cut]
        out = _without_points(out, [(at, n) for at, n in ranges if n])
        for k in cut:
            out.merge(geos[order[k]])
        order = [i for k, i in enumerate(order) if k not in cut] + [order[k] for k in cut]
    return out.freeze(read_only=True), order


def _without_points(geo, ranges: list):
    """A copy of `geo` without these ranges of points (first, count) and the strands on them. By points: cutting the
    same strands by their primitives took ten times as long (0.5 s on 6.5 M points)."""
    out = hou.Geometry()
    if not ranges:
        out.merge(geo)
        return out
    verb = hou.sopNodeTypeCategory().nodeVerb("blast")
    verb.setParms({"group": " ".join(f"{at}-{at + n - 1}" for at, n in ranges), "grouptype": 3})
    verb.execute(out, [geo])
    return out


def _empty_packs(rows, empty):
    """A packed prim a lock, with nothing inside: prim number = the lock's place among them (cook_hair_packed)."""
    work = hou.Geometry()
    lid_attr = work.addAttrib(hou.attribType.Prim, config.ATTR_LOCK_ID, -1)
    name_attr = work.addAttrib(hou.attribType.Prim, config.ATTR_NAME, "")
    for lid, name, _key, _g in rows:
        prim = work.createPacked("PackedGeometry")
        prim.setEmbeddedGeometry(empty)
        prim.setAttribValue(lid_attr, lid)
        prim.setAttribValue(name_attr, name)
    return work.freeze(read_only=True)


def _apart_key(rows, apart: set) -> str:
    return repr([(lid, name, None if lid in apart else key) for lid, name, key, _g in rows])


def _strands_apart(geo, rows, apart: set, carried: set, cache, sid: int, empty) -> None:
    """The locks in focus are being edited (`_whole_strands`): every lock as strands, those in focus last. The packed
    prims and the other locks' strands are merged once and kept frozen in place of the whole merge, so an edit costs the
    focused locks' own copy and a drag's hide a few ms."""
    key = _apart_key(rows, apart)
    base = cache.get(sid, MERGED_LOCK, OTHERS_MODE, key)
    if base is None:
        cache.drop(sid, MERGED_LOCK, OTHERS_MODE)
        _drop_merge_layout(sid, OTHERS_MODE)
        work = hou.Geometry()
        work.merge(_empty_packs(rows, empty))
        for lid, _name, _key, g in rows:
            if lid not in apart:
                work.merge(g)
        base = work.freeze(read_only=True)
        cache.put_derived(sid, MERGED_LOCK, OTHERS_MODE, key, base, 0)
    geo.clear()
    geo.merge(base)
    for lid, _name, _key, g in rows:
        if lid in apart:
            geo.merge(_stand_in(g) if lid in carried else g)


_OUTLINE_ATTR = "_monofx_grooming_outline_keep"
OUTLINE_KEEP_STATES = 8   # outlines kept a node: an undo / redo of a few mesh edits takes one back without a recook


def _outline_store() -> dict:
    """{node session id: OrderedDict(key -> frozen outline)}, on `sys` like the hair cache (survives a reload)."""
    store = getattr(sys, _OUTLINE_ATTR, None)
    if store is None:
        store = {}
        setattr(sys, _OUTLINE_ATTR, store)
    return store


def _attrib_bytes(geo, kind: str, a) -> bytes:
    """One attribute's values on every point / prim (or the detail value) as bytes, for a key."""
    n = a.name()
    if kind == "dt":
        return repr(geo.attribValue(a)).encode()
    if not a.isArrayType():
        dt = a.dataType()
        pt = kind == "pt"
        if dt == hou.attribData.Float:
            return (geo.pointFloatAttribValuesAsString(n) if pt else geo.primFloatAttribValuesAsString(n))
        if dt == hou.attribData.Int:
            return (geo.pointIntAttribValuesAsString(n) if pt else geo.primIntAttribValuesAsString(n))
        if dt == hou.attribData.String:
            return repr(geo.pointStringAttribValues(n) if pt else geo.primStringAttribValues(n)).encode()
    items = geo.points() if kind == "pt" else geo.prims()
    return repr([it.attribValue(a) for it in items]).encode()


def outline_key(geos, names, parm_values, tag: str = "") -> str:
    """The key of made_outline_keep: the attributes in `names` (point, prim, detail) of each geometry, its point
    count and every prim's vertex count (the spines' topology), the parms' values and the code's tag."""
    names = set(names)
    h = hashlib.sha1(tag.encode())
    for i, g in enumerate(geos):
        h.update(b"|in%d|" % i)
        if g is None:
            continue
        h.update(repr((len(g.iterPoints()), [p.numVertices() for p in g.iterPrims()])).encode())
        for kind, attribs in (("pt", g.pointAttribs()), ("pr", g.primAttribs()), ("dt", g.globalAttribs())):
            for a in sorted(attribs, key=lambda x: x.name()):
                if a.name() in names:
                    h.update(f"{kind}:{a.name()}=".encode())
                    h.update(_attrib_bytes(g, kind, a))
    h.update(repr(sorted(parm_values.items())).encode())
    return h.hexdigest()


def cook_outline_keep(sop, names, parms, tag: str = "", source: str = "made_outline_pack") -> None:
    """Python SOP "made_outline_keep" (W4, t122 item 1): made_outline_pack as it is, kept by what the made mesh
    and its outline read (`build_hda.outline_reads`) of its inputs (SPINES, fx_stack) and the node's parms. An edit
    that changes none of it gives the kept outline back and MADE_MESH is not cooked; the pack is read (and cooked)
    only for a key not kept. Keys are content: an undo to a kept state takes it back too."""
    geo = sop.geometry()
    geo.clear()
    top = sop.parent()
    ins = list(sop.inputs()) + [None, None]
    vals = {}
    for p in parms:
        parm = top.parm(p)
        vals[p] = parm.eval() if parm is not None else None
    key = outline_key([ins[0].geometry() if ins[0] is not None else None,
                       ins[1].geometry() if ins[1] is not None else None], names, vals, tag)
    store = _outline_store().setdefault(top.sessionId(), OrderedDict())
    got = store.get(key)
    if got is None:
        src = sop.node("../" + source)
        g = src.geometry() if src is not None else None
        got = g.freeze(read_only=True) if g is not None else hou.Geometry().freeze(read_only=True)
        store[key] = got
        while len(store) > OUTLINE_KEEP_STATES:
            store.popitem(last=False)
    else:
        store.move_to_end(key)
    geo.merge(got)


_MADE_ATTR = "_monofx_grooming_made_mesh"
MADE_KEEP_LOCKS = 4000      # lock meshes kept a node (each a few hundred points): every lock's now, the rest for undo
# t169e (the lead's review): and at most this many bytes a node (`memoryusage`, an upper bound) beyond what the cook uses
# now: Helen's 62 locks are ~50 MB a state of the whole mesh (~0.8 MB a lock), so 4000 entries could hold 3 GB outside
# "Undo cache, GB"
MADE_KEEP_BYTES = 256 * 2 ** 20
MADE_VEX_NODE = "made_mesh_vex"     # the made mesh's VEX (build_hda.VEX_DRAWN_CARDS), kept on a wrangle never cooked
_MADE_LOOP = "for (int pr = 0; pr < nprimitives(1); pr++) {"


def made_store_bytes(node) -> int:
    """What the node's kept made meshes hold, by Houdini's `memoryusage` intrinsic (shared attribute data counted in
    each, so an upper bound)."""
    return sum(int(g.intrinsicValue("memoryusage")) for g in _made_store().get(node.sessionId(), {}).values())


def _made_sizes(node_id: int) -> dict:
    """{lock key: bytes} of the node's kept made meshes (`MADE_KEEP_BYTES`), beside `_made_store`."""
    every = getattr(sys, _MADE_ATTR + "_bytes", None)
    if every is None:
        every = {}
        setattr(sys, _MADE_ATTR + "_bytes", every)
    return every.setdefault(node_id, {})


# t169f: a merge of many parts kept whole, and an edit that changes some parts' values but not their topology written
# into a copy of it. Merging the 62 made meshes of Helen cost 57 ms an edit; merging one frozen geometry into an empty
# one shares its data (~1 ms), and the values of the parts that changed are written over in bulk.
_WHOLE_ATTR = "_monofx_grooming_whole_merges"
_SIG_ATTR = "_monofx_grooming_part_sigs"
SPLICE_MAX_SHARE = 0.25     # more parts changed than this share: a plain merge


def _wholes() -> dict:
    got = getattr(sys, _WHOLE_ATTR, None)
    if got is None:
        got = {}
        setattr(sys, _WHOLE_ATTR, got)
    return got


def _part_sigs(slot) -> dict:
    every = getattr(sys, _SIG_ATTR, None)
    if every is None:
        every = {}
        setattr(sys, _SIG_ATTR, every)
    return every.setdefault(slot, {})


def _schema(g) -> tuple:
    out = []
    for kind, attribs in (("pt", g.pointAttribs()), ("pr", g.primAttribs()), ("vx", g.vertexAttribs()),
                          ("dt", g.globalAttribs())):
        for a in attribs:
            out.append((kind, a.name(), str(a.dataType()), a.size(), a.isArrayType(), repr(a.defaultValue())))
    return tuple(out) + tuple(("grp", gr.name()) for gr in (*g.pointGroups(), *g.primGroups(), *g.vertexGroups()))


def part_signature(g) -> str:
    """A part's topology and attribute set: two parts with the same signature lay out the same in a merge."""
    vprim, vpoint = grooming_masks._vertex_tables(g)
    h = hashlib.sha1(repr((g.intrinsicValue("pointcount"), g.intrinsicValue("primitivecount"),
                           g.intrinsicValue("vertexcount"), _schema(g))).encode())
    h.update(vprim.tobytes())
    h.update(vpoint.tobytes())
    return h.hexdigest()


_SPLICE_IO = {
    ("pt", "f"): ("pointFloatAttribValuesAsString", "setPointFloatAttribValuesFromString", "float_type"),
    ("pt", "i"): ("pointIntAttribValuesAsString", "setPointIntAttribValuesFromString", "int_type"),
    ("pr", "f"): ("primFloatAttribValuesAsString", "setPrimFloatAttribValuesFromString", "float_type"),
    ("pr", "i"): ("primIntAttribValuesAsString", "setPrimIntAttribValuesFromString", "int_type"),
    ("vx", "f"): ("vertexFloatAttribValuesAsString", "setVertexFloatAttribValuesFromString", "float_type"),
    ("vx", "i"): ("vertexIntAttribValuesAsString", "setVertexIntAttribValuesFromString", "int_type"),
}


def _splice(geo, offs: list, rows: list, news: list, olds: list) -> bool:
    """Writes each new part's values over its range of `geo` (a copy of the whole merge); the parts have the old
    parts' (`olds`) signatures, and an attribute whose values no new part changed is not read at all. False (geo left
    as it is) when an attribute cannot be written in bulk, or the geometry has a group (the parts' signatures hold
    attribute names, not group members, which a splice would leave as the old parts had them)."""
    import numpy as np
    if geo.pointGroups() or geo.primGroups() or geo.vertexGroups() or geo.edgeGroups():
        return False
    plan = []
    for kind, attribs in (("pt", geo.pointAttribs()), ("pr", geo.primAttribs()), ("vx", geo.vertexAttribs())):
        col = {"pt": 0, "pr": 2, "vx": 4}[kind]
        for a in attribs:
            if a.isArrayType():
                return False
            n, dt = a.name(), a.dataType()
            if dt == hou.attribData.String:
                if kind != "pr":
                    return False
                plan.append((kind, n, "s", None, col, a.size()))
                continue
            if dt not in (hou.attribData.Float, hou.attribData.Int):
                return False
            plan.append((kind, n, "f" if dt == hou.attribData.Float else "i", a.numericDataType(), col, a.size()))
    find = {"pt": "findPointAttrib", "pr": "findPrimAttrib", "vx": "findVertexAttrib"}
    for kind, n, t, ndt, col, size in plan:
        # the merge holds the union of every part's attributes: a changed part can lack one (same signature, so its old
        # part too); its range keeps the merge's default there, as a plain merge gives. Only one of the two having it
        # cannot happen with the same signature: a plain merge then
        has = [(getattr(g, find[kind])(n) is not None, getattr(og, find[kind])(n) is not None)
               for g, og in zip(news, olds)]
        if any(a != b for a, b in has):
            return False
        news_n = [x for x, (a, _) in zip(zip(rows, news, olds), has) if a]
        if t == "s":
            moved = [(r, nv) for r, g, og in news_n
                     for nv in (g.primStringAttribValues(n),) if tuple(nv) != tuple(og.primStringAttribValues(n))]
            if moved:
                vals = list(geo.primStringAttribValues(n))
                for r, nv in moved:
                    o, c = offs[r][col], offs[r][col + 1]
                    vals[o:o + c] = nv
                geo.setPrimStringAttribValues(n, vals)
            continue
        get, put, kw = _SPLICE_IO[(kind, t)]
        npdt = {hou.numericData.Float32: np.float32, hou.numericData.Float64: np.float64,
                hou.numericData.Float16: np.float16, hou.numericData.Int32: np.int32, hou.numericData.Int64: np.int64,
                hou.numericData.Int16: np.int16, hou.numericData.Int8: np.int8}.get(ndt)
        if npdt is None:
            return False
        arr = None
        for r, g, og in news_n:
            o, c = offs[r][col], offs[r][col + 1]
            raw = getattr(g, get)(n, **{kw: ndt})
            if raw == getattr(og, get)(n, **{kw: ndt}):
                continue
            if arr is None:
                arr = np.frombuffer(getattr(geo, get)(n, **{kw: ndt}), npdt).copy()
            arr[o * size:(o + c) * size] = np.frombuffer(raw, npdt)
        if arr is not None:
            getattr(geo, put)(n, arr.tobytes(), **{kw: ndt})
    return True


def merge_parts(geo, slot, seq: list, part_of) -> str:
    """`geo` += the parts `part_of(key)` for the keys of `seq`, in order: what one merge each gives, made from the last
    whole merge of `slot` when only some parts changed (their values, not their layout). Returns "whole" (the same
    parts), "splice" or "merge"."""
    wholes = _wholes()
    rec = wholes.get(slot)
    sigs = _part_sigs(slot)

    def sig(k):
        s = sigs.get(k)
        if s is None:
            s = sigs[k] = part_signature(part_of(k))
        return s

    def old_sig(r, i):          # the last merge's part i, from the part it kept (its key may be gone from the store)
        k = r["seq"][i]
        s = sigs.get(k)
        if s is None:
            s = sigs[k] = part_signature(r["parts"][i])
        return s
    if rec is not None and rec["seq"] == seq:
        geo.merge(rec["geo"])
        return "whole"
    mode = "merge"
    if rec is not None and len(rec["seq"]) == len(seq) and not geo.intrinsicValue("pointcount"):
        rows = [i for i, (a, b) in enumerate(zip(rec["seq"], seq)) if a != b]
        if rows and len(rows) <= max(1, int(len(seq) * SPLICE_MAX_SHARE)) and all(
                old_sig(rec, i) == sig(seq[i]) for i in rows):
            geo.merge(rec["geo"])
            if _splice(geo, rec["offs"], rows, [part_of(seq[i]) for i in rows], [rec["parts"][i] for i in rows]):
                mode = "splice"
            else:
                geo.clear()
    if mode == "merge":
        for k in seq:
            geo.merge(part_of(k))
    offs, at = [], [0, 0, 0]
    for k in seq:
        g = part_of(k)
        c = (g.intrinsicValue("pointcount"), g.intrinsicValue("primitivecount"), g.intrinsicValue("vertexcount"))
        offs.append((at[0], c[0], at[1], c[1], at[2], c[2]))
        at = [at[0] + c[0], at[1] + c[1], at[2] + c[2]]
    # signatures are made only for the parts a later splice compares (old and new of a changed row): every part's on a
    # full merge cost ~90 ms on the cold made mesh, which Edit points' Enter waits for (t173 d1)
    wholes[slot] = {"seq": list(seq), "geo": geo.freeze(read_only=True), "offs": offs,
                    "parts": [part_of(k) for k in seq]}     # frozen: a reference each, kept for the next splice
    keep = set(seq)
    for k in [k for k in sigs if k not in keep and len(sigs) > 4 * len(seq) + 64]:
        del sigs[k]
    return mode


MESH_COLOR_NODE = "mesh_color"       # the mesh display's colour wrangle: run per lock as a verb (cook_mesh_color)
MESH_COLOR_KEEP_BYTES = 128 * 2 ** 20
_COLOR_ATTR = "_monofx_grooming_mesh_color_parts"
# what the colour VEX reads of a lock's spine row (input 1) are all its prim attributes (`_prim_rows`); of input 2 the
# detail `focus`, which reaches a lock only as whether it is drawn see-through (`_ghosted`); its channels are put in
# the code as values (`_made_code`), so the code's digest holds them
MESH_COLOR_KEY_NOTE = {"focus": "ghosted: len(focus) > 0 and the lock not in it"}


def _color_store(node_id: int) -> "OrderedDict":
    every = getattr(sys, _COLOR_ATTR, None)
    if every is None:
        every = {}
        setattr(sys, _COLOR_ATTR, every)
    for nid in [n for n in every if n != node_id and hou.nodeBySessionId(n) is None]:
        del every[nid]
    return every.setdefault(node_id, OrderedDict())


COLOR_STATS = {"hit": 0, "miss": 0}     # the last cook_mesh_color: parts kept / coloured again (tests)


def _part_ids() -> dict:
    """made part key -> (card locks, pieces) its prims name; the key holds the part, so this never goes stale."""
    got = getattr(sys, "_monofx_grooming_part_ids", None)
    if got is None or len(got) > 20000:
        got = {}
        setattr(sys, "_monofx_grooming_part_ids", got)
    return got


def _prim_rows(g) -> tuple:
    """(column names, per prim a digest of every prim attribute's value) of `g`, read in bulk."""
    names = sorted(a.name() for a in g.primAttribs())
    cols = _made_columns(g, set(names), "pr")
    n = g.intrinsicValue("primitivecount")
    out = []
    for row in range(n):
        h = hashlib.sha1()
        for name, vals in cols:
            v = vals[row]
            h.update(name.encode() + b"=" + (v if isinstance(v, bytes) else v.tobytes()))
        out.append(h.digest())
    return tuple(names), out


def cook_mesh_color(sop) -> None:
    """Python SOP "mesh_color_parts" (t169f): the mesh display's colour (`mesh_color`'s VEX) a lock at a time on the
    made mesh's parts (`made_mesh`), each kept by what the VEX reads of it: the part, its spine rows (every prim
    attribute of the input-1 prims whose piece / lock the part's prims name), whether it is see-through, the code
    with the node's channels. The output is the parts merged in order (`merge_parts`), the wrangle's own output on
    the whole made mesh without uv. Without the made mesh's parts (another cook path) the VEX runs on the whole."""
    import numpy as np
    geo = sop.geometry()
    geo.clear()
    top = sop.parent()
    ins = list(sop.inputs()) + [None, None, None]
    made = ins[0].geometry() if ins[0] is not None else None
    shown = ins[1].geometry() if ins[1] is not None else hou.Geometry()
    focus = ins[2].geometry() if ins[2] is not None else hou.Geometry()
    code = _made_code_plain(top, sop.node("../" + MESH_COLOR_NODE).parm("snippet").unexpandedString())
    rec = _wholes().get((top.sessionId(), "made"))
    store = _made_store().get(top.sessionId(), {})
    verb = hou.sopNodeTypeCategory().nodeVerb("attribvop")
    verb.setParms({"bindclass": 1, "vexsrc": 3, "vexsnippet": code})

    def run(part):           # made_mesh_view: the made mesh without uv (Attribute Delete has no verb)
        out = hou.Geometry()
        bare = hou.Geometry(part)
        uv = bare.findVertexAttrib("uv")
        if uv is not None:
            uv.destroy()
        verb.execute(out, [bare, shown, focus])
        return out
    if (made is None or rec is None or any(k not in store for k in rec["seq"])
            or rec["offs"][-1][0] + rec["offs"][-1][1] != made.intrinsicValue("pointcount")):
        if made is not None:
            geo.merge(run(made))
        return
    fo = focus.attribValue("focus") if focus.findGlobalAttrib("focus") is not None else ()
    fo = set(int(x) for x in (fo or ()))
    names, rows = _prim_rows(shown)
    lid_of = shown.primIntAttribValues(config.ATTR_LOCK_ID) if shown.findPrimAttrib(config.ATTR_LOCK_ID) else ()
    by_piece: dict = {}
    pa = "mesh_piece" if shown.findPrimAttrib("mesh_piece") is not None else "piece"
    if shown.findPrimAttrib(pa) is not None:
        for i, k in enumerate(shown.primIntAttribValues(pa)):
            by_piece.setdefault(int(k), i)          # findattribval: the first prim with that value
    by_lock: dict = {}
    for i, l in enumerate(lid_of):
        by_lock.setdefault(int(l), i)
    base = hashlib.sha1(code.encode() + repr((names, pa, bool(fo), -1 in fo)).encode())
    cstore = _color_store(top.sessionId())
    seq = []
    parts = {}
    ids = _part_ids()
    COLOR_STATS["hit"] = COLOR_STATS["miss"] = 0
    for k in rec["seq"]:
        part = store[k]
        got = ids.get(k)
        if got is None:          # what the part's prims name: card locks and the piece of each prim's first point
            cards, pieces = set(), set()
            if part.findPrimAttrib("card_lock") is not None:
                cards = set(np.unique(np.frombuffer(part.primIntAttribValuesAsString("card_lock"), np.int32)).tolist())
            if part.findPointAttrib("piece") is not None and part.intrinsicValue("primitivecount"):
                vprim, vpoint = grooming_masks._vertex_tables(part)
                first = np.full(part.intrinsicValue("primitivecount"), -1, np.int64)
                first[vprim[::-1]] = vpoint[::-1]
                pv = np.frombuffer(part.pointIntAttribValuesAsString("piece"), np.int32)
                pieces = set(np.unique(pv[first[first >= 0]]).tolist())
            got = ids[k] = (cards, pieces)
        cards, pieces = got
        sp = sorted({by_lock[c] for c in cards if c >= 0 and c in by_lock}
                    | {by_piece[p] for p in pieces if p in by_piece})
        h = base.copy()
        h.update(k.encode())
        h.update(repr(sorted(cards)).encode() + repr(sorted(pieces)).encode())
        for i in sp:
            ghost = bool(fo) and int(lid_of[i]) not in fo
            h.update(b"%d:" % i + rows[i] + (b"g" if ghost else b"-"))
        ck = h.hexdigest()
        if ck not in cstore:
            cstore[ck] = run(part).freeze(read_only=True)
            COLOR_STATS["miss"] += 1
        else:
            COLOR_STATS["hit"] += 1
        cstore.move_to_end(ck)
        seq.append(ck)
        parts[ck] = cstore[ck]
    merge_parts(geo, (top.sessionId(), "mesh_color"), seq, parts.__getitem__)
    used, total = set(seq), sum(int(g.intrinsicValue("memoryusage")) for g in cstore.values())
    for k in list(cstore):
        if total <= MESH_COLOR_KEEP_BYTES:
            break
        if k not in used:
            total -= int(cstore[k].intrinsicValue("memoryusage"))
            del cstore[k]


def _made_code_plain(top, code: str) -> str:
    """A wrangle's VEX as a verb's snippet: the node's channels (`ch("../x")`) read now, as `_made_code` does."""
    import re

    def chan(m):
        fn, name = m.group(1), m.group(2)
        p = top.parm(name)
        if fn == "chs":
            return json.dumps(p.evalAsString() if p is not None else "")
        v = p.eval() if p is not None else 0
        return repr(float(v)) if fn in ("ch", "chf") else str(int(v))
    return re.sub(r'\b(chs|chf|chi|ch)\("\.\./(\w+)"\)', chan, code)


def drop_merges(node_id: int) -> None:
    """A deleted node's whole merges and part signatures."""
    for slot in [s for s in _wholes() if s[0] == node_id]:
        del _wholes()[slot]
    every = getattr(sys, _SIG_ATTR, {})
    for slot in [s for s in every if s[0] == node_id]:
        del every[slot]


def _made_store() -> dict:
    """{node session id: OrderedDict(lock key -> frozen made mesh of that lock)}, on `sys` (survives a reload)."""
    store = getattr(sys, _MADE_ATTR, None)
    if store is None:
        store = {}
        setattr(sys, _MADE_ATTR, store)
    return store


def _made_code(top, code: str) -> str:
    """The made mesh's detail wrangle as a verb's snippet: the node's channels read now (a verb has no node to read
    `ch("../x")` from) and the loop over the spines turned into one over the prims the detail array `mm_only` names."""
    import re

    def chan(m):
        fn, name = m.group(1), m.group(2)
        p = top.parm(name)
        if fn == "chs":
            return json.dumps(p.evalAsString() if p is not None else "")
        v = p.eval() if p is not None else 0
        return repr(float(v)) if fn in ("ch", "chf") else str(int(v))
    code = re.sub(r'\b(chs|chf|chi|ch)\("\.\./(\w+)"\)', chan, code)
    if _MADE_LOOP not in code:
        raise RuntimeError("made mesh: the VEX has no loop over the spines to restrict")
    return code.replace(_MADE_LOOP, 'int mm_only[] = detail(0, "mm_only");\nforeach (int pr; mm_only) {', 1)


def _made_run(code: str, spines, fx, prims) -> "hou.Geometry":
    """The made mesh of the spine prims `prims` (in that order), by the wrangle's own VEX run as a SOP verb."""
    g0 = hou.Geometry()
    g0.addArrayAttrib(hou.attribType.Global, "mm_only", hou.attribData.Int)
    g0.setGlobalAttribValue("mm_only", [int(p) for p in prims])
    verb = hou.sopNodeTypeCategory().nodeVerb("attribvop")
    verb.setParms({"bindclass": 0, "vexsrc": 3, "vexsnippet": code})
    out = hou.Geometry()
    verb.execute(out, [g0, spines, fx if fx is not None else hou.Geometry()])
    a = out.findGlobalAttrib("mm_only")
    if a is not None:
        a.destroy()
    return out


def _made_columns(g, names, kind: str) -> list:
    """[(name, per row bytes)] of the attributes in `names` of class `kind` ("pr" / "pt") of `g`, read in bulk."""
    import numpy as np
    out = []
    attribs = g.primAttribs() if kind == "pr" else g.pointAttribs()
    for a in sorted(attribs, key=lambda x: x.name()):
        n = a.name()
        if n not in names:
            continue
        dt = a.dataType()
        if a.isArrayType():
            if kind != "pr":
                vals = [repr(p.attribValue(a)).encode() for p in g.iterPoints()]
            elif dt in (hou.attribData.Float, hou.attribData.Int):
                fl = dt == hou.attribData.Float
                rows = g.primFloatListAttribValues(n) if fl else g.primIntListAttribValues(n)
                vals = [np.asarray(r, np.float64 if fl else np.int64).tobytes() for r in rows]
            else:
                vals = [repr(v).encode() for v in g.primStringListAttribValues(n)]
            out.append((n, vals))
            continue
        if dt == hou.attribData.String:
            vals = g.primStringAttribValues(n) if kind == "pr" else g.pointStringAttribValues(n)
            out.append((n, [v.encode() for v in vals]))
            continue
        if dt == hou.attribData.Float:
            raw = g.primFloatAttribValuesAsString(n) if kind == "pr" else g.pointFloatAttribValuesAsString(n)
        else:
            raw = g.primIntAttribValuesAsString(n) if kind == "pr" else g.pointIntAttribValuesAsString(n)
        rows = g.intrinsicValue("primitivecount" if kind == "pr" else "pointcount")
        out.append((n, np.frombuffer(raw, np.uint8).reshape(rows, -1) if rows else np.zeros((0, 1), np.uint8)))
    return out


# t200 OL5 (t199 P38): attributes that appear on every spine the first time one lock needs them, at a default the made
# mesh's VEX reads as it reads no attribute: edit_wf / edit_tf (edit_section adds both, 1 on a lock without a Width or
# Depth handle; read only as `hw ? point(1, "edit_wf", p) : 1.0`) and edit_share (cook_assign, [] on a lock with even
# handles; read only as `prim(1, "edit_share", pr)`, [] when missing; input 2's never). Their existence is left out of
# made_shared_key and a lock's values out of made_lock_keys while they are that default, so the scene's first Width /
# Depth handle or uneven handle builds the made mesh of the locks it changed, not of every lock
_MADE_ONE_F32 = b"\x00\x00\x80\x3f"         # float32 1.0, as pointFloatAttribValuesAsString gives it


def _made_quiet(g) -> set:
    """(kind, name) of the t200 OL5 attributes `g` has in the form the VEX reads (edit_wf and edit_tf both, floats)."""
    out = set()
    fs = [g.findPointAttrib(n) for n in (config.ATTR_EDIT_WF, config.ATTR_EDIT_TF)]
    if all(a is not None and a.dataType() == hou.attribData.Float and a.size() == 1 and not a.isArrayType()
           for a in fs):
        out |= {("pt", config.ATTR_EDIT_WF), ("pt", config.ATTR_EDIT_TF)}
    sh = g.findPrimAttrib(config.ATTR_EDIT_SHARE)
    if sh is not None and sh.isArrayType() and sh.dataType() == hou.attribData.Float:
        out.add(("pr", config.ATTR_EDIT_SHARE))
    return out


def made_lock_keys(spines, fx, names, shared: str) -> tuple:
    """(per spine prim its key, the prims' lock ids) for the made mesh: what VEX_DRAWN_CARDS reads of that lock only,
    the spine prim's attributes, its points', the effects stack's prim of its lock id, on top of `shared` (the code,
    the node's channels, which attributes exist and the detail values the code reads)."""
    import numpy as np
    from apps.houdini import grooming_masks
    names = set(names)
    n_prims = spines.intrinsicValue("primitivecount")
    if not n_prims:
        return [], []
    lids = np.frombuffer(spines.primIntAttribValuesAsString(config.ATTR_LOCK_ID), np.int32)
    vprim, vpoint = grooming_masks._vertex_tables(spines)
    order = np.argsort(vprim, kind="stable")
    pts = np.split(vpoint[order], np.cumsum(np.bincount(vprim, minlength=n_prims))[:-1])
    pr_cols = _made_columns(spines, names, "pr")
    pt_cols = _made_columns(spines, names, "pt")
    quiet, fx_quiet = _made_quiet(spines), set()      # t200 OL5: their defaults hash as no attribute
    one = np.frombuffer(_MADE_ONE_F32, np.uint8)
    fx_row: dict = {}
    fx_cols: list = []
    if fx is not None and fx.findPrimAttrib(config.ATTR_LOCK_ID) is not None:
        for i, l in enumerate(np.frombuffer(fx.primIntAttribValuesAsString(config.ATTR_LOCK_ID), np.int32)):
            fx_row.setdefault(int(l), i)
        fx_cols = _made_columns(fx, names, "pr")
        fx_quiet = _made_quiet(fx)
    keys = []
    for row in range(n_prims):
        h = hashlib.sha1(shared.encode())
        for n, vals in pr_cols:
            v = vals[row]
            if ("pr", n) in quiet and v == b"":
                continue
            h.update(n.encode())
            h.update(v if isinstance(v, bytes) else v.tobytes())
        idx = pts[row]
        h.update(b"|pt%d|" % len(idx))
        for n, vals in pt_cols:
            if ("pt", n) in quiet and (vals[idx] == one).all():
                continue
            h.update(n.encode())
            if isinstance(vals, list):
                for i in idx:
                    h.update(vals[int(i)])
            else:
                h.update(vals[idx].tobytes())
        f = fx_row.get(int(lids[row]))
        h.update(b"|fx|" if f is not None else b"|no fx|")
        if f is not None:
            for n, vals in fx_cols:
                v = vals[f]
                if ("pr", n) in fx_quiet and v == b"":
                    continue
                h.update(n.encode())
                h.update(v if isinstance(v, bytes) else v.tobytes())
        keys.append(h.hexdigest())
    return keys, [int(x) for x in lids]


def made_shared_key(top, code: str, spines, fx, names) -> str:
    """What every lock's made mesh shares: the verb's code (channels read in), which attributes exist on both inputs
    (`has*attrib` branches), and the detail values the code reads (the effects' tables)."""
    h = hashlib.sha1(code.encode())
    for i, g in enumerate((spines, fx)):
        h.update(b"|in%d|" % i)
        if g is None:
            continue
        quiet = _made_quiet(g)          # t200 OL5: hashed as missing (made_lock_keys hashes a lock's when not default)
        for kind, attribs in (("pt", g.pointAttribs()), ("pr", g.primAttribs()), ("dt", g.globalAttribs())):
            for a in sorted(attribs, key=lambda x: x.name()):
                if (kind, a.name()) in quiet:
                    continue
                h.update(f"{kind}:{a.name()}:{a.dataType()}:{a.size()}:{a.isArrayType()};".encode())
                if kind == "dt" and a.name() in names:
                    h.update(_attrib_bytes(g, kind, a))
    return h.hexdigest()


def cook_made_mesh(sop, names) -> None:
    """Python SOP "made_mesh" (t169 round 4): the made mesh (B7' items 11 / 14) a lock at a time, each lock's kept by
    what the VEX reads of it (`made_lock_keys`), so an edit builds only the locks it changed: the detail wrangle built
    every lock's tube on each cook (650 ms on the dense Helen, single-threaded). The VEX is the wrangle's, run as a
    verb on the locks not kept; the output is those meshes merged in spine order, byte for byte the wrangle's."""
    geo = sop.geometry()
    geo.clear()
    top = sop.parent()
    ins = list(sop.inputs()) + [None, None, None]
    spines = ins[1].geometry() if ins[1] is not None else None
    fx = ins[2].geometry() if ins[2] is not None else None
    code = _made_code(top, sop.node("../" + MADE_VEX_NODE).parm("snippet").unexpandedString())
    every = _made_store()
    for nid in [n for n in every if n != top.sessionId()]:     # nodes deleted, or from a scene loaded before
        if hou.nodeBySessionId(nid) is None:
            del every[nid]
            _made_sizes(nid).clear()
            drop_merges(nid)
    store = every.setdefault(top.sessionId(), OrderedDict())
    tkey = "template:" + hashlib.sha1(code.encode()).hexdigest()
    tmpl = store.get(tkey)
    if tmpl is None:
        tmpl = _made_run(code, spines if spines is not None else hou.Geometry(), fx, []).freeze(read_only=True)
        store[tkey] = tmpl
    store.move_to_end(tkey)
    if spines is None:
        geo.merge(tmpl)
        return
    shared = made_shared_key(top, code, spines, fx, set(names))
    keys, _lids = made_lock_keys(spines, fx, names, shared)
    miss = [row for row, k in enumerate(keys) if k not in store]
    if miss:
        built = {row: _made_run(code, spines, fx, [row]).freeze(read_only=True) for row in miss}
        for row, g in built.items():
            store[keys[row]] = g
    for k in keys:
        store.move_to_end(k)
    # t169f: the last whole merge with the changed locks written over it (`merge_parts`), when their layout is the same
    merge_parts(geo, (top.sessionId(), "made"), [tkey] + list(keys), store.__getitem__)
    sizes = _made_sizes(top.sessionId())
    for k in list(sizes):
        if k not in store:
            del sizes[k]
    for k in store:
        if k not in sizes:
            sizes[k] = int(store[k].intrinsicValue("memoryusage"))
    used = set(keys) | {tkey}
    total = sum(sizes.values())
    for k in list(store):           # oldest first; never what this cook merged
        if len(store) <= MADE_KEEP_LOCKS + 1 and total <= MADE_KEEP_BYTES:
            break
        if k in used:
            continue
        total -= sizes.pop(k, 0)
        del store[k]


def _EMPTY_FROZEN():
    g = getattr(sys, "_monofx_grooming_empty_geo", None)
    if g is None:
        g = hou.Geometry().freeze(read_only=True)
        setattr(sys, "_monofx_grooming_empty_geo", g)
    return g


def _near_locks(sop) -> set:
    """Nearby: the lock ids input 3 (`made_near`) names, every lock with an outline point within NEARBY_CM of a lock
    in focus."""
    ins = sop.inputs()
    if len(ins) < 4 or ins[3] is None:
        return set()
    g = ins[3].geometry()
    if g is None or g.findPointAttrib("near_lock") is None:
        return set()
    import numpy as np
    v = np.frombuffer(g.pointIntAttribValuesAsString("near_lock"), dtype=np.int32)
    return set(int(x) for x in np.unique(v) if x >= 0)


def _outline_fragments(sop) -> dict:
    """{lock name: frozen outline geometry} from hair_packed's input 2 (P7 D), {} when it is not wired or empty."""
    ins = sop.inputs()
    if len(ins) < 3 or ins[2] is None:
        return {}
    g = ins[2].geometry()
    if g is None or not len(g.iterPrims()):
        return {}
    names = g.primStringAttribValues("name") if g.findPrimAttrib("name") is not None else []
    out = {}
    for pr, nm in zip(g.prims(), names):
        if pr.type() == hou.primType.PackedFragment or pr.type() == hou.primType.PackedGeometry:
            emb = pr.getEmbeddedGeometry()
            if emb is not None:
                out[nm] = emb
    return out


def cook_frozen_regions(sop) -> None:
    """Python SOP "frozen regions": the split stored on the node's `regions` parm, or nothing. On another fine scalp
    than the split's its points are carried there (`grooming_scalp.cook_frozen`, W2C note 33)."""
    grooming_scalp.cook_frozen(sop)


# ---------------------------------------------------------------------------
# v0.2b lock redraw and control points (docs/plans/grooming_v0_2.md "v0.2b"; B1's model and logic)
#
# Places are in the node's own space (its SOP geometry, scene units) unless said: a viewer state turns world
# rays into it with the object's transform. A lock of the hair mesh keeps its handles in its ROOT FRAME (B1:
# `Lock.spine`, relative to SPINES_MEASURED, the spine as Root to skin left it); a drawn lock keeps its curve in
# rest scene space (`Lock.curve`). Every change below is ONE undo step named from config.UNDO_SPINE and may act
# on several locks at once.
# ---------------------------------------------------------------------------

def drawn_spine_arrays(curve, n_points: int, unit_cm: float, width_cm: float, thick_cm: float,
                       taper: float = config.DRAWN_TAPER_DEFAULT, width_mult: float = 1.0, thick_mult: float = 1.0,
                       twist_add: float = 0.0, root_on_skin=None, skin_normal=None, width_ramp=None,
                       depth_ramp=None, kind=None, arms=None) -> dict:
    """Pure (numpy): a drawn lock's spine as the network writes it (`cook_drawn_locks`). Its curve through the
    handles at `n_points` equal lengths (`logic.drawn_spine`); the root moved onto the skin (`root_on_skin`), the
    move fading over the first quarter (the spike's drawn lock); the frame from "across the lock, lying on the
    skin" at the root (`skin_normal` x the tangent), carried along without twist, then turned by `twist_add` x u as
    apply_settings turns a measured lock's; width and thickness by `logic.drawn_profile` x the lock's width_mult /
    thick_mult, in scene units. Returns P, tangent, axis, minor, curveu, width, thick, twist (per point) and root,
    direction, length."""
    import numpy as np
    P = np.asarray(lock_curve.spine(curve, int(n_points), kind, arms), dtype=float)   # t250: its curve kind
    S = logic.arc_lengths(P)
    U = S / S[-1] if S[-1] > 0 else np.zeros(len(P))
    if root_on_skin is not None:
        P = P + (np.asarray(root_on_skin, dtype=float) - P[0]) * (1 - np.clip(U / config.DRAWN_ROOT_FADE, 0, 1))[:, None]
        S = logic.arc_lengths(P)
        U = S / S[-1] if S[-1] > 0 else np.zeros(len(P))
    n = len(P)
    idx = np.arange(n)
    T = P[np.minimum(idx + 1, n - 1)] - P[np.maximum(idx - 1, 0)]
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    nrm = np.asarray(skin_normal if skin_normal is not None else (0.0, 1.0, 0.0), dtype=float)
    a = np.cross(nrm, T[0])
    if np.linalg.norm(a) < 1e-4:
        a = np.cross(T[0], (0.0, 1.0, 0.0) if abs(T[0][1]) < 0.9 else (1.0, 0.0, 0.0))
    A = np.zeros_like(P)
    for i in range(n):
        a = a - T[i] * np.dot(a, T[i])
        a = a / max(np.linalg.norm(a), 1e-12)
        A[i] = a
    tw = float(twist_add) * U
    A = A * np.cos(tw)[:, None] + np.cross(T, A) * np.sin(tw)[:, None]      # about the tangent, right-handed
    W, TH = logic.drawn_profile(U, width_cm, thick_cm, taper, width_ramp, depth_ramp)
    unit = max(float(unit_cm), 1e-9)
    span = P[-1] - P[0]
    return {"P": P, "tangent": T, "axis": A, "minor": np.cross(T, A), "curveu": U,
            "width": W / unit * float(width_mult), "thick": TH / unit * float(thick_mult), "twist": tw,
            "root": P[0].copy(), "direction": span / max(np.linalg.norm(span), 1e-12), "length": float(S[-1])}


def drawn_group(lock_ids: Iterable[int]) -> str:
    """Pure: the Blast group of the strands of these locks (the deform's split, `build_hda._deform_drawn`). No lock:
    a group that matches no strand (an EMPTY Blast group deletes everything: with an edited lock and no drawn one,
    every strand went to the drawn branch and stayed at rest)."""
    return " ".join(f"@lock_id=={int(i)}" for i in lock_ids) or "@lock_id==-1"


def footprint_owners(centres, owners: Sequence[Sequence[int]], root, radius) -> tuple[list[int], list[int]]:
    """Pure (numpy): the frozen region points (one per fine scalp prim, its centre) a drawn lock takes as its
    footprint (U3): those its footprint covers (`radius` a radius round its root on the skin, or note 49's
    `logic.Oval`), at least the nearest one. Returns (their indices, the other locks that owned them before, sorted)."""
    import numpy as np
    c = np.asarray(centres, dtype=float).reshape(-1, 3)
    if not len(c):
        return [], []
    dv = c - np.asarray(root, dtype=float)
    d = np.linalg.norm(dv, axis=1)
    if isinstance(radius, logic.Oval):
        if radius.sa > 0 and radius.sb > 0:
            x = dv @ np.asarray(radius.a, dtype=float) / radius.sa
            y = dv @ np.asarray(radius.b, dtype=float) / radius.sb
            inside = x * x + y * y <= 1.0
        else:
            inside = np.zeros(len(c), bool)
    else:
        inside = d <= float(radius)
    sel = [int(i) for i in np.nonzero(inside)[0]] or [int(np.argmin(d))]
    gave = sorted({int(o) for i in sel for o in owners[i]})
    return sel, gave


def drawn_root_oval(centres, H, unit_cm: float, width_cm: float, depth_cm: float, width_ramp=None,
                    depth_ramp=None) -> "logic.Oval":
    """Pure (numpy): a new drawn lock's root oval (note 49) before the network has cooked it: Width x Depth at its root
    (ramps at u 0), its axis as `drawn_spine_arrays` makes it, laid on the skin, whose normal is the least spread
    direction of the region points within 3 widths of the root (the frozen regions hold no normals)."""
    import numpy as np
    H = np.asarray(H, dtype=float)
    unit = max(float(unit_cm), 1e-6)
    reach = 1.5 * max(float(width_cm), float(depth_cm), 1e-3) / unit
    c = np.asarray(centres, dtype=float).reshape(-1, 3)
    near = c[np.linalg.norm(c - H[0], axis=1) <= reach] if len(c) else c
    normal = None
    if len(near) >= 3:
        y = near - near.mean(0)
        normal = np.linalg.eigh(y.T @ y)[1][:, 0]
        if len(H) > 1 and float(np.dot(normal, H[-1] - H[0])) < 0:   # outward: the way the lock leaves
            normal = -normal
    a = drawn_spine_arrays(H.tolist(), 12, unit, width_cm, depth_cm, 0.0, skin_normal=normal,
                           width_ramp=width_ramp, depth_ramp=depth_ramp)
    w, d = float(a["width"][0]), float(a["thick"][0])
    if normal is None:
        normal = np.cross(a["axis"][0], a["tangent"][0])
    return logic.root_oval(tuple(a["axis"][0]), tuple(a["tangent"][0]), tuple(normal), 0.0, w, d)


def scalp_text(drawn: int, wired: bool, anim_points: int, rest_points: int, bad_points: int = 0) -> str:
    """Pure: the panel's line for the drawn locks in a shot (U2), "" when there is nothing to say (no drawn lock,
    or the animated scalp follows)."""
    if drawn <= 0:
        return ""
    locks = "the drawn lock stays" if drawn == 1 else f"the {drawn} drawn locks stay"
    if not wired:
        return f"No animated scalp wired into input 4: {locks} at rest in a shot (the mesh locks deform as before)"
    if anim_points != rest_points or rest_points <= 0:
        return (f"Animated scalp: {anim_points} points, rest scalp {rest_points}: {locks} at rest "
                "(the mesh locks deform as before)")
    if bad_points > 0:
        return (f"Animated scalp: {bad_points} points not finite at this frame: {locks} at rest "
                "(the mesh locks deform as before)")
    return ""


def _spine_rows(geo) -> dict[int, dict]:
    """{lock id: P, tangent, axis (numpy, scene units), prim number, depth_min} of a spine geometry, read in bulk."""
    import numpy as np
    if geo.findPrimAttrib(config.ATTR_LOCK_ID) is None:
        return {}

    def pts(name):
        return np.frombuffer(geo.pointFloatAttribValuesAsString(name), np.float32).reshape(-1, 3).astype(np.float64)

    P, T, A = pts("P"), pts("tangentu"), pts("lock_axis")
    vprim, vpoint = grooming_masks._vertex_tables(geo)
    order = np.argsort(vprim, kind="stable")
    n = geo.intrinsicValue("primitivecount")
    rows = np.split(vpoint[order], np.cumsum(np.bincount(vprim, minlength=n))[:-1]) if n else []
    sizes = {k: np.frombuffer(geo.pointFloatAttribValuesAsString(a), np.float32).astype(np.float64)
             for k, a in (("width", "lock_width"), ("thick", "lock_thick")) if geo.findPointAttrib(a) is not None}
    dmin = geo.primFloatAttribValues("depth_min") if geo.findPrimAttrib("depth_min") is not None else [0.0] * n
    out = {}
    for k, lid in enumerate(geo.primIntAttribValues(config.ATTR_LOCK_ID)):
        if lid >= 0:
            idx = rows[k]
            out[int(lid)] = {"P": P[idx], "tangent": T[idx], "axis": A[idx], "prim": k, "depth_min": dmin[k],
                             **{name: v[idx] for name, v in sizes.items()}}
    return out


_SHAPES_CACHE: dict = {}


def lock_shapes(node, lock_ids: Sequence[int] | None = None):
    """B7' (the user, 2026-12-03: a lock is hit where it is drawn): the locks' drawn shapes as triangles in the node's
    space, for the Edit points state's picking and highlight (`points_view.ScreenMesh`): the MADE MESH (item 14: each
    lock built from its spine and section as its hair is grown, a drawn lock's card among them; prim `card_lock` its
    id). Returns (points (n, 3), triangles (k, 3), lock id per triangle (k,)), numpy; locks not in `lock_ids` (None:
    all) left out. Kept per state of MADE_MESH (its cook count)."""
    import numpy as np
    from tools.fx.grooming import points_view as pv
    made_node = _inner(node, NODE_MADE_MESH)
    geo = _cooked(node, NODE_MADE_MESH)
    key = (node.sessionId(), made_node.cookCount())
    got = _SHAPES_CACHE.get("all")
    if got is None or got[0] != key:
        n = geo.intrinsicValue("primitivecount")
        P = np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(np.float64)
        if n and geo.findPrimAttrib("card_lock") is not None:
            vprim, vpoint = grooming_masks._vertex_tables(geo)
            order = np.argsort(vprim, kind="stable")
            T, poly = pv.triangulate(np.bincount(vprim, minlength=n), vpoint[order])
            L = np.frombuffer(geo.primIntAttribValuesAsString("card_lock"), np.int32)[poly].astype(int)
        else:
            T, L = np.zeros((0, 3), dtype=int), np.zeros(0, dtype=int)
        got = (key, P, T, L)
        _SHAPES_CACHE["all"] = got
    _key, P, T, L = got
    if lock_ids is None:
        return P, T, L
    keep = np.isin(L, np.asarray(sorted(int(i) for i in lock_ids), dtype=int))
    return P, T[keep], L[keep]


def _skin_snap(node):
    """A function putting a place (node space) on the rest scalp, as the network's xyzdist does, and the scalp's
    normal there: (snap(p) -> p, normal(p) -> n)."""
    geo = _cooked(node, "IN_SCALP")

    def nearest(p):
        hit = geo.nearestPrim(hou.Vector3(*[float(c) for c in p]))
        return hit[0], hit[1], hit[2]

    def snap(p):
        prim, u, v = nearest(p)
        return tuple(prim.positionAtInterior(u, v)) if prim is not None else tuple(float(c) for c in p)

    def normal(p):
        prim, _u, _v = nearest(p)
        return tuple(prim.normal()) if prim is not None else (0.0, 1.0, 0.0)

    return snap, normal


def _unit(node) -> float:
    return max(float(node.evalParm("unit_cm")), 1e-9)


def _lock_or_raise(data: model.GroomData, lock_id: int) -> model.Lock:
    lk = data.lock(int(lock_id))
    if lk is None:
        raise KeyError(f"no lock {lock_id}")
    return lk


def _finite(values, what: str):
    """t84 B-1: the one guard of every adapter write that takes numbers (handles, strokes, axes, factors, widths):
    a float array, or ValueError naming `what` before anything is written (a NaN handle was stored and wrote
    `NaN` into groom_data)."""
    import numpy as np
    try:
        a = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        raise ValueError(f"{what}: not numbers") from None
    if a.size == 0 or not np.all(np.isfinite(a)):
        raise ValueError(f"{what}: a value that is not a finite number" if a.size else f"{what}: empty")
    return a


def _lock_id(value) -> int:
    """A lock id: a whole number (31, 31.0, numpy ints; text of a whole number is left, as the plan leaves soft
    coercions that corrupt nothing). A bool or a fraction is refused (t84 recheck: `True` turned lock 1, 31.5 lock
    31)."""
    import numbers
    if isinstance(value, bool) or (hasattr(value, "dtype") and getattr(value.dtype, "kind", "") == "b"):
        raise ValueError(f"lock id {value!r}: a whole number, not a bool")
    if isinstance(value, str):
        text = value.strip()
        if not text.lstrip("-").isdigit():
            raise ValueError(f"lock id {value!r}: a whole number")
        return int(text)
    if isinstance(value, numbers.Real) and math.isfinite(float(value)) and float(value) == int(value):
        return int(value)
    raise ValueError(f"lock id {value!r}: a whole number")


def _lock_ids(lock_ids) -> list[int]:
    """Lock ids in their order, each once (t84 recheck: `rotate_points(node, [7, 7], ...)` turned lock 7 twice, scale
    [7, 7] x 2 scaled it 4 x): one edit per lock a call."""
    out: list[int] = []
    for v in lock_ids:
        i = _lock_id(v)
        if i not in out:
            out.append(i)
    return out


def _places(values, what: str, lo: int, hi: int):
    """`values` as (K, 3) finite places with lo <= K <= hi, else ValueError (t84 B-1, minor 2)."""
    a = _finite(values, what)
    if a.ndim != 2 or a.shape[1] != 3:
        raise ValueError(f"{what}: places of 3 numbers each")
    if not lo <= len(a) <= hi:
        raise ValueError(f"{what}: {len(a)} given, from {lo} to {hi}" if hi < 10 ** 9 else
                         f"{what}: {len(a)} given, at least {lo}")
    return a.copy()


def _in_range(value, rng: tuple[float, float], what: str) -> float:
    """A finite number within `rng` (a config limit), else ValueError naming the limit (t84 B-2)."""
    v = float(_finite(value, what).reshape(-1)[0]) if not isinstance(value, bool) else float("nan")
    if not rng[0] <= v <= rng[1]:
        raise ValueError(f"{what} {value!r}: from {rng[0]:g} to {rng[1]:g} (config)")
    return v


def _reach(points, root, unit: float, what: str) -> None:
    """Every place within config.LOCK_REACH_MAX_CM of `root` (t84 B-2: a lock scaled 1e9 x crashed the cook)."""
    import numpy as np
    far = float(np.linalg.norm(np.asarray(points, dtype=float) - np.asarray(root, dtype=float), axis=-1).max()) * unit
    if far > config.LOCK_REACH_MAX_CM:
        raise ValueError(f"{what}: {far:.0f} cm from the lock's root, at most {config.LOCK_REACH_MAX_CM:g} cm "
                         "(config.LOCK_REACH_MAX_CM)")


def _stroke_on_skin(node, stroke, unit: float, snap):
    """A stroke (draw, redraw) checked: finite places, at least 2, starting within config.STROKE_SKIN_MAX_CM of
    the skin and reaching no further than config.LOCK_REACH_MAX_CM from its start (t84 B-2: a stroke 1e6 cm off
    the skin ran for minutes). Returns it as an array."""
    import numpy as np
    Q = _places(stroke, "stroke", 2, 10 ** 9)
    if float(np.linalg.norm(np.diff(Q, axis=0), axis=1).sum()) <= 0.0:
        raise ValueError("stroke: needs two points apart")         # as logic._stroke (t84 recheck: draw took one)
    off = float(np.linalg.norm(Q[0] - np.asarray(snap(Q[0]), dtype=float))) * unit
    if off > config.STROKE_SKIN_MAX_CM:
        raise ValueError(f"stroke: starts {off:.1f} cm off the skin, at most {config.STROKE_SKIN_MAX_CM:g} cm "
                         "(config.STROKE_SKIN_MAX_CM)")
    _reach(Q, Q[0], unit, "stroke")
    return thin_stroke(Q, config.STROKE_POINTS_MAX)


def thin_stroke(stroke, most: int):
    """Pure: a stroke of more than `most` points as `most` of its own points, evenly by index, first and last kept
    (config.STROKE_POINTS_MAX: the fit costs ~0.1 ms a point and jumps past ~10,000; t84 recheck: 400,000 points
    took 159 s). A stroke of `most` or fewer is returned as it is."""
    import numpy as np
    Q = np.asarray(stroke, dtype=float)
    if len(Q) <= most:
        return Q
    keep = np.unique(np.round(np.linspace(0, len(Q) - 1, int(most))).astype(int))
    return Q[keep]


def _handles_now(lk: model.Lock, row: dict | None, unit: float):
    """(handles in the root frame, origin, R) of a lock of the mesh now: its edit, else the measured spine's at its
    count (`logic.handle_count`). `row` is its SPINES_MEASURED row."""
    origin, R = logic.root_frame(row["P"], row["tangent"], row["axis"])
    if lk.spine:            # a tilt alone (edited, spine []) has the measured handles
        H = logic._arr(lk.spine)
    else:
        length_cm = float(logic.arc_lengths(row["P"])[-1]) * unit
        K = len(lk.shares) if lk.shares else logic.handle_count(length_cm, lk.handles)
        H = logic.measured_handles(row["P"], row["tangent"], row["axis"], K, lk.shares)
    return H, origin, R


def lock_handles(node, lock_ids: Sequence[int] | None = None) -> dict[int, dict]:
    """The handles of these locks (None: every lock), for the viewer state (B3) and the panel (B4). Per lock id:
    `points` the handles in the node's space (a moved root where the network put it, on the skin), `frame` the
    same in its root frame (a drawn lock: in its drawn spine's root frame), `origin` / `axes` that frame (rows:
    tangent, width axis, thickness axis), `count`, `edited`, `drawn`, `root_moved`, `spine` (the cooked spine after
    the edit, node space), `measured` (the spine before it; a drawn lock: its spine), `length_cm` (the measured
    length; a drawn lock its own), `default_count` (by length), `count_set` (the artist's number or None), `tilt`
    (radians, one a handle of `count`: `logic.lock_tilts`, zeros when the lock has none; positive turns the width axis
    towards the thickness axis about the spine's tangent, root -> tip), `tilted`."""
    import numpy as np
    data = view_data(node)      # t199 OL4: read only, no copy
    unit = _unit(node)
    measured = _spine_rows(_cooked(node, NODE_SPINES_MEASURED))
    after = _spine_rows(_cooked(node, NODE_SPINES))
    want = [lk.id for lk in data.locks] if lock_ids is None else [int(i) for i in lock_ids]
    out: dict[int, dict] = {}
    for lid in want:
        lk = data.lock(lid)
        if lk is None or lid not in after:
            continue
        cooked = after[lid]
        if lk.drawn:
            origin, R = logic.root_frame(cooked["P"], cooked["tangent"], cooked["axis"])
            world = logic._arr(lk.curve).copy()
            world[0] = cooked["P"][0]                       # on the skin, as the network put it
            H = logic.world_to_frame(world, origin, R)
            length_cm = float(logic.arc_lengths(cooked["P"])[-1]) * unit
            base = cooked["P"]
            moved = False
        else:
            row = measured.get(lid)
            if row is None:
                continue
            H, origin, R = _handles_now(lk, row, unit)
            world = logic.frame_to_world(H, origin, R)
            moved = logic.root_moved(H)
            if moved:
                world[0] = cooked["P"][0]
            length_cm = float(logic.arc_lengths(row["P"])[-1]) * unit
            base = row["P"]
        out[lid] = {
            "points": [tuple(map(float, p)) for p in world], "frame": [tuple(map(float, p)) for p in H],
            "origin": tuple(map(float, origin)), "axes": [tuple(map(float, r)) for r in R], "count": int(len(H)),
            "edited": bool(lk.edited), "drawn": bool(lk.drawn), "root_moved": bool(moved),
            "spine": np.asarray(cooked["P"]).tolist(), "measured": np.asarray(base).tolist(),
            "length_cm": length_cm, "default_count": logic.handle_count(length_cm), "count_set": lk.handles,
            "tilt": [float(t) for t in logic.lock_tilts(lk.tilt, len(H))], "tilted": bool(lk.tilted),
            "width": [float(v) for v in logic.lock_sections(lk.widths, len(H))],
            "thick": [float(v) for v in logic.lock_sections(lk.depths, len(H))], "sectioned": bool(lk.sectioned),
            # t225: a measured lock's last handle sets its tip: its shares of the width / depth before it (the card's own
            # while not set), None on any other lock
            "tip": {"width": lk.tip_share("width"), "thick": lk.tip_share("depth"), "set": bool(lk.tipped)}
            if lk.is_measured else None,
            "depth_min": float(cooked.get("depth_min", 0.0)),     # Minimum depth, as resolved
            "shares": [float(v) for v in logic.lock_shares(lk.shares, len(H))], "uneven": bool(lk.shares),
            # t250: a drawn lock's curve kind, its Bezier arms (offsets from each handle, node space) and where each
            # handle's place lies on its curve (a Smooth lock's handles are off it)
            "kind": lk.curve_args()[0] if lk.drawn else lock_curve.THROUGH,
            "arms": [list(map(float, a)) for a in lk.arms] if lk.drawn and lk.curve_kind == lock_curve.BEZIER else [],
            "on_curve": (np.asarray(lock_curve.on_curve(world, *lk.curve_args())).tolist() if lk.drawn
                         else [tuple(map(float, p)) for p in world]),
            "card": lk.card}
    return out


def lock_spines(node, lock_ids: Sequence[int] | None = None) -> dict[int, dict]:
    """The spines of these locks (None: every lock), for the viewer state (B3), read in bulk. Per lock id:
    `spine` the spine after the edit (SPINES: edits and drawn locks) and `measured` the spine before it
    (SPINES_MEASURED, after Root to skin; None for a drawn lock), each {"P", "tangent", "axis"} as (n, 3) numpy
    arrays in the node's space (scene units), and `drawn`. Cooks both nodes."""
    measured = _spine_rows(_cooked(node, NODE_SPINES_MEASURED))
    after = _spine_rows(_cooked(node, NODE_SPINES))
    want = sorted(after) if lock_ids is None else [int(i) for i in lock_ids]
    keep = ("P", "tangent", "axis")
    out: dict[int, dict] = {}
    for lid in want:
        if lid not in after:
            continue
        m = measured.get(lid)
        out[lid] = {"spine": {k: after[lid][k] for k in keep + ("width", "thick") if k in after[lid]},
                    "measured": None if m is None else {k: m[k] for k in keep}, "drawn": m is None}
    return out


def _measured_rows(node) -> dict[int, dict]:
    return _spine_rows(_cooked(node, NODE_SPINES_MEASURED))


def _store_points(lk: model.Lock, row: dict | None, points, space: str, unit: float, data: model.GroomData,
                  snap=None) -> tuple[bool, bool]:
    """Write new handles on `lk` (in `data`). `space` "points" (node space) or "frame". Returns (changed, root
    moved by this write). A root given where it already is keeps the stored root (a root never moved stays the
    measured one); a moved root marks the regions out of date with its reason (v0.1's rule, U3). Raises
    ValueError, before anything is changed, for a handle that is not a finite number, a count outside
    HANDLES_MIN..HANDLES_MAX or a handle past config.LOCK_REACH_MAX_CM (t84). A result within config.SPINE_STILL
    of what is stored or measured changes nothing (t84 minor 1)."""
    import numpy as np
    same = ROOT_SAME_CM / unit
    pts = _places(points, f"{lk.name}: handles", config.HANDLES_MIN, config.HANDLES_MAX)
    if lk.drawn:
        if space == "frame":
            raise ValueError("a drawn lock's points are given in the node's space")
        new = pts
        old = logic._arr(lk.curve)
        _reach(new, new[0], unit, f"{lk.name}: a handle")
        _reach(new[:1], old[0], unit, f"{lk.name}: the root")
        # given where the root is stored, or where the network put it on the skin (`row`: its cooked spine): not moved
        root_moved = float(np.linalg.norm(new[0] - old[0])) > same and (
            row is None or float(np.linalg.norm(new[0] - row["P"][0])) > same)
        if root_moved and snap is not None:
            new[0] = snap(new[0])
        if not root_moved:
            new[0] = old[0]
        if len(old) == len(new) and float(np.abs(old - new).max()) <= config.SPINE_STILL:
            return False, False
        _recount(lk, len(new))                                     # kept by share (redraw, another count)
        if lk.curve_kind == lock_curve.BEZIER and len(lk.arms) != len(new):
            lk.arms = lock_curve.through_arms(new).reshape(len(new), 6).tolist()   # t250: a redraw's own arms
        lk.curve = [tuple(map(float, p)) for p in new]
        lk.root = lk.curve[0]
        lk.length = float(logic.arc_lengths(new)[-1])
        span = new[-1] - new[0]
        lk.direction = tuple(float(c) for c in span / max(np.linalg.norm(span), 1e-12))
        if root_moved:
            data.mark_stale(f"{lk.name}: a root moved", [lk.id])
        return True, root_moved
    H_now, origin, R = _handles_now(lk, row, unit)
    H = pts if space == "frame" else logic.world_to_frame(pts, origin, R)
    # where the root is now (frame): the stored root, or the origin (the measured root)
    root_was = H_now[0] if len(H_now) else np.zeros(3)
    _reach(H, H[0], unit, f"{lk.name}: a handle")
    _reach(H[:1], root_was, unit, f"{lk.name}: the root")
    root_moved = float(np.linalg.norm(H[0] - root_was)) > same
    if not root_moved:
        H[0] = root_was
    new = [tuple(map(float, p)) for p in H]
    if lk.spine == new or (len(H_now) == len(H) and float(np.abs(H - H_now).max()) <= config.SPINE_STILL):
        return False, False
    lk.spine = new
    _recount(lk, len(new))                                         # kept by share (redraw, another count)
    if root_moved:
        data.mark_stale(f"{lk.name}: a root moved", [lk.id])
    return True, root_moved


def _store_arms(lk: model.Lock, arms, unit: float) -> bool:
    """t250: a Bezier drawn lock's arms, checked (finite, one a handle, each within config.LOCK_REACH_MAX_CM) before
    anything is stored. True when they changed."""
    import numpy as np
    if not lk.drawn or lk.curve_kind != lock_curve.BEZIER:
        raise ValueError(f"{lk.name}: arms are a Bezier lock's (its curve is {lk.curve_args()[0]})")
    A = lock_curve.clean_arms(arms, len(lk.curve))
    if A and float(np.abs(np.asarray(A)).max()) * unit > config.LOCK_REACH_MAX_CM:
        raise ValueError(f"{lk.name}: an arm longer than {config.LOCK_REACH_MAX_CM:g} cm")
    if len(A) == len(lk.arms) and (not A or float(np.abs(np.asarray(A) - np.asarray(lk.arms)).max())
                                   <= config.SPINE_STILL):
        return False
    lk.arms = A
    return True


def set_curve_kind(node, lock_ids: Iterable[int], kind: str) -> dict:
    """t250: the curve kind of these drawn locks (Through points / Smooth / Bezier, `lock_curve`), ONE undo step
    "Curve kind". Each keeps its shape as closely as the kind can (`lock_curve.convert`: through -> Bezier exactly,
    other ways by its handles' places on the curve), its handle count, root, tilts and sections; its curve as drawn
    (Reset shape) is made the same kind. Locks of the mesh are left alone. Returns {"locks", "gap_cm": {id: cm},
    "message"}."""
    import numpy as np
    kind = lock_curve.clean_kind(kind)
    data = read_data(node)
    unit = _unit(node)
    changed, gaps = [], {}
    for lid in _lock_ids(lock_ids):
        lk = _lock_or_raise(data, lid)
        if not lk.drawn or lk.curve_args()[0] == kind:
            continue
        old_kind = lk.curve_args()[0]
        new, A, gaps[lk.id] = lock_curve.convert(lk.curve, old_kind, kind, lk.arms, unit)
        new = np.asarray(new, dtype=float)
        new[0] = lk.curve[0]
        if len(lk.drawn_curve):
            dn, dA, _g = lock_curve.convert(lk.drawn_curve, old_kind, kind, lk.drawn_arms or None, unit)
            dn = np.asarray(dn, dtype=float)
            dn[0] = lk.drawn_curve[0]
            same = list(lk.curve) == list(lk.drawn_curve) and list(lk.arms) == list(lk.drawn_arms)
            lk.drawn_curve = [tuple(map(float, p)) for p in (new if same else dn)]
            lk.drawn_arms = [list(a) for a in (A if same else dA)]
        lk.curve = [tuple(map(float, p)) for p in new]
        lk.arms = [list(a) for a in A]
        lk.curve_kind = "" if kind == lock_curve.THROUGH else kind
        changed.append(lk.id)
    if changed:
        write_data(node, data, config.UNDO_SPINE["curve_kind"])
    res = _spine_result(changed, [], data, f"Curve {lock_curve.LABELS[kind]}")
    far = {i: g for i, g in gaps.items() if g > config.RESAMPLE_TOL_CM}
    if far:
        res["message"] += "; the guide moved " + ", ".join(f"{data.lock(i).name} {g:.2f} cm" for i, g in far.items())
    res["gap_cm"] = gaps
    return res


def _card_shapes(node, keys) -> dict:
    """t250: {card key: card_draw.CardShape} of these pieces of the hair mesh (`measure_records(cards=)`, the root end
    as Detect took it). A key the mesh does not hold is left out."""
    from tools.fx.grooming import card_draw
    keys = [k for k in keys if k]
    if not keys:
        return {}
    return {key: _shape_of(m) for key, m in measure_records(node, cards=keys).items()}


def _shape_of(m):
    return card_draw.CardShape(m.rows("points"), m.values("width"), m.values("depth"), m.rows("axis"))


def _card_keys(node, data) -> dict:
    """t250: {lock id: card key} of the mesh locks whose piece the hair mesh holds (`card_draw.card_key`: the piece's
    unique name, else its root), and "pieces": the keys of every piece."""
    raw = _cooked(node, NODE_SPINES_RAW)
    names = _prim_values(raw, "mesh_name", "s") or [""] * len(raw.iterPrims())
    uniq = unique_names(names)
    roots = _prim_values(raw, "root", "v")
    ids = assign_pieces(list(zip(uniq, roots, _prim_values(raw, "length", "f"))), mesh_locks(data))
    keys = [card_draw.card_key(n, r) for n, r in zip(uniq, roots)]
    out = {int(i): k for i, k in zip(ids, keys) if i >= 0}
    out["pieces"] = keys
    return out


def convert_cards(node, lock_ids: Iterable[int], kind: str | None = None) -> dict:
    """t250 (the user, 2026-12-21: "chọn 1 lọn, convert lọn đó thành các guide có các handle"): these locks of the mesh
    become DRAWN locks in place, ONE undo step "Lock from card": same id, name, group, settings, layers and effects;
    their guide the card's middle line through the fewest handles within config.STROKE_TOL_CM
    (`card_draw.guide_handles`), root on the skin, Width / Depth the card's at its root, no taper, no tilt (Measure
    puts the card's width, depth and twist on the handles). `kind` the curve kind (None: Through points). The lock
    remembers its card (`Lock.card`, `card_draw.card_key`): Detect does not bring the card back as a new lock. Returns {"locks",
    "gap_cm", "message"}."""
    import numpy as np
    from tools.fx.grooming import card_draw
    kind = lock_curve.clean_kind(kind)
    data = read_data(node)
    unit = _unit(node)
    snap = _skin_snap(node)[0]
    locks = [_lock_or_raise(data, lid) for lid in _lock_ids(lock_ids)]
    locks = [lk for lk in locks if not lk.drawn]
    keys = _card_keys(node, data)
    shapes = {lid: _shape_of(m) for lid, m in measure_records(node, [lk.id for lk in locks]).items()}
    changed, gaps, skipped = [], {}, []
    lo_w, hi_w = config.DRAWN_WIDTH_RANGE_CM
    lo_d, hi_d = config.DRAWN_THICK_RANGE_CM
    for lk in locks:
        card = shapes.get(lk.id)
        if card is None or lk.id not in keys or len(card.P) < 2 or card.length() <= 0:
            skipped.append(lk.name)
            continue
        card = card.reversed() if lk.root_flip else card
        root = np.asarray(snap(card.P[0]), dtype=float)
        H, gaps[lk.id] = card_draw.guide_handles(card, root, unit)
        A = None
        if kind != lock_curve.THROUGH:
            H, A, _g = lock_curve.convert(H, lock_curve.THROUGH, kind, None, unit)
            H = np.asarray(H, dtype=float)
            H[0] = root
        pts = [tuple(map(float, p)) for p in H]
        lk.card = keys[lk.id]
        lk.source = config.SOURCE_DRAWN
        lk.curve, lk.drawn_curve = pts, list(pts)
        lk.curve_kind = "" if kind == lock_curve.THROUGH else kind
        lk.arms = [list(map(float, a)) for a in A] if A is not None else []
        lk.drawn_arms = [list(a) for a in lk.arms]
        lk.width_cm = min(max(card_draw.root_size(card.W) * unit, lo_w), hi_w)
        lk.depth_cm = min(max(card_draw.root_size(card.D) * unit, lo_d), hi_d)
        lk.taper = config.DRAWN_TAPER_NEW
        lk.width_ramp, lk.depth_ramp = [], []
        lk.tilt, lk.widths, lk.depths, lk.shares = [], [], [], []
        lk.spine, lk.handles = [], None
        lk.measured, lk.shell = None, None
        lk.tip_width = lk.tip_depth = None
        lk.root_flip, lk.match = False, "ok"
        lk.root = tuple(map(float, root))
        changed.append(lk.id)
    if changed:
        data.mark_stale("locks drawn from their cards", changed)
        write_data(node, data, config.UNDO_SPINE["card"])
    res = _spine_result(changed, [], data, "Drawn from card")
    if skipped:
        res["message"] += "; no card found for " + ", ".join(skipped)
    far = {i: g for i, g in gaps.items() if g > config.STROKE_TOL_CM}
    if far:
        res["message"] += "; the guide misses its card by " + ", ".join(
            f"{data.lock(i).name} {g:.2f} cm" for i, g in far.items())
    res["gap_cm"] = gaps
    return res


def measure_from_card(node, lock_ids: Iterable[int], card: str | None = None) -> dict:
    """t250 (the user: "user bấm vào đo, tool sẽ áp các số đo đc cho width depth twist"): these drawn locks read
    their card again at each handle as the lock is now (`card_draw.measure`), ONE undo step "Measure from card":
    Width / Depth the card's at the root, each handle's Width x / Depth x and tilt (the card's twist against the
    lock's own frame). The card: `card` when given, else the lock's own (`Lock.card`), else the card whose middle line
    lies nearest its guide (`card_draw.nearest_card`, within 2 cm). Returns {"locks", "off_cm": {id: worst handle
    off its card, cm}, "message"}."""
    import numpy as np
    from tools.fx.grooming import card_draw
    data = read_data(node)
    unit = _unit(node)
    snap, normal = _skin_snap(node)
    locks = [lk for lk in (_lock_or_raise(data, lid) for lid in _lock_ids(lock_ids)) if lk.drawn]
    want = {card} if card else {lk.card for lk in locks if lk.card}
    if not card and any(not lk.card for lk in locks):
        taken = {x.card for x in data.locks if x.drawn and x.card}
        want |= {k for k in _card_keys(node, data)["pieces"] if k not in taken}
    shapes = _card_shapes(node, sorted(want))
    changed, offs, skipped = [], {}, []
    n = 48
    for lk in locks:
        name = card or lk.card or card_draw.nearest_card(lk.curve, shapes, unit)
        shape = shapes.get(name)
        if shape is None:
            skipped.append(lk.name)
            continue
        root = np.asarray(snap(lk.curve[0]), dtype=float)
        a = drawn_spine_arrays(lk.curve, n, unit, 1.0, 1.0, 1.0, root_on_skin=root, skin_normal=normal(lk.curve[0]),
                               kind=lk.curve_args()[0], arms=lk.curve_args()[1])
        K = len(lk.curve)
        shares = logic.lock_shares(lk.shares, K)     # where the network puts a handle's tilt and sections
        m = card_draw.measure(shape.rooted_at(root), a["P"], a["tangent"], a["axis"], shares, unit)
        lk.width_cm, lk.depth_cm = m.width_cm, m.depth_cm
        lk.taper = 1.0
        lk.width_ramp, lk.depth_ramp = [], []
        lk.widths, lk.depths, lk.tilt = m.widths, m.depths, m.tilt
        lk.card = name
        offs[lk.id] = max(m.off_cm) if m.off_cm else 0.0
        changed.append(lk.id)
    if changed:
        data.mark_stale("locks measured from their cards", changed)
        write_data(node, data, config.UNDO_SPINE["measure_card"])
    res = _spine_result(changed, [], data, "Measured from card")
    if skipped:
        res["message"] += "; no card found for " + ", ".join(skipped)
    far = {i: o for i, o in offs.items() if o > 1.0}
    if far:
        res["message"] += "; handles off their card: " + ", ".join(f"{data.lock(i).name} {o:.1f} cm"
                                                                     for i, o in far.items())
    res["off_cm"] = offs
    return res


def _spine_result(changed: list[int], roots: list[int], data: model.GroomData, what: str) -> dict:
    names = [(data.lock(i).name if data.lock(i) else str(i)) for i in changed]
    msg = f"{what}: {', '.join(names)}" if names else f"{what}: nothing changed"
    if roots:
        msg += "; regions out of date (a root moved): Update regions"
    return {"locks": changed, "roots_moved": roots, "message": msg}


def set_points(node, points: dict, space: str = "points", step: str = "move", arms: dict | None = None) -> dict:
    """Set the handles of one or several locks in ONE undo step (config.UNDO_SPINE[step], "move" by default: a
    viewer-state drag writes once on release). `points`: {lock id: K places}, in the node's space ("points") or the
    lock's root frame ("frame"; locks of the mesh only). A different K re-counts the handles. Returns {"locks":
    ids changed, "roots_moved": ids, "message"}. `arms` (t250): {lock id: arms} of Bezier drawn locks, set in the same
    step (one [in xyz, out xyz] a handle, offsets in the node's space)."""
    if space not in ("points", "frame"):
        raise ValueError(f"space {space!r}")
    given: dict[int, object] = {}
    for key, pts in points.items():
        lid = _lock_id(key)
        if lid in given:
            raise ValueError(f"lock {lid} given twice")       # one edit per lock a call (t84 recheck)
        given[lid] = pts
    data = read_data(node)
    unit = _unit(node)
    rows = _measured_rows(node)
    snap = _skin_snap(node)[0]
    drawn_rows = _spine_rows(_cooked(node, NODE_SPINES)) if any(
        (data.lock(i) is not None and data.lock(i).drawn) for i in given) else {}
    changed, roots = [], []
    for lid, pts in given.items():
        lk = _lock_or_raise(data, lid)
        row = drawn_rows.get(lk.id) if lk.drawn else rows.get(lk.id)
        ch, rm = _store_points(lk, row, pts, space, unit, data, snap)
        if arms and lid in {_lock_id(k) for k in arms}:
            ch = _store_arms(lk, next(v for k, v in arms.items() if _lock_id(k) == lid), unit) or ch
        if ch:
            changed.append(lk.id)
        if rm:
            roots.append(lk.id)
    if changed:
        write_data(node, data, config.UNDO_SPINE[step])
    return _spine_result(changed, roots, data, {"move": "Moved", "rotate": "Turned", "scale": "Scaled",
                                                "redraw": "Redrawn"}.get(step, "Changed"))


def reset_points(node, lock_ids: Iterable[int]) -> dict:
    """Back to the measured spine, or for a drawn lock back to its curve as drawn (`Lock.drawn_curve`), one undo
    step "Reset lock". The hair comes from the cache (no lock regrown). A root that had moved comes back: regions
    out of date."""
    ids = _lock_ids(lock_ids)
    data = read_data(node)
    want = set(ids)
    moved = [lk.id for lk in data.locks if lk.id in want and lk.edited and (
        (lk.drawn and tuple(lk.curve[0]) != tuple(lk.drawn_curve[0])) or
        (not lk.drawn and logic.root_moved(lk.spine)))]
    done = logic.reset_locks(data.locks, ids)
    for lid in moved:
        data.mark_stale(f"{data.lock(lid).name}: a root moved", [lid])
    if done:
        write_data(node, data, config.UNDO_SPINE["reset"])
    return _spine_result(done, moved, data, "Reset")


def _transform(node, lock_ids, fn, step: str) -> dict:
    import numpy as np
    data = read_data(node)
    unit = _unit(node)
    rows = _measured_rows(node)
    changed = []
    for lid in lock_ids:
        lk = _lock_or_raise(data, lid)
        if lk.drawn:
            new = fn(logic._arr(lk.curve), None)
            arms = lock_curve.transform_arms(lk.arms, lambda A: fn(np.vstack([np.zeros(3), A]), None)[1:])
            ch, _ = _store_points(lk, None, new, "points", unit, data)
            if arms != lk.arms:
                lk.arms, ch = arms, True
        else:
            row = rows.get(lk.id)
            if row is None:
                continue
            H, _origin, R = _handles_now(lk, row, unit)
            ch, _ = _store_points(lk, row, fn(H, R), "frame", unit, data)
        if ch:
            changed.append(lk.id)
    if changed:
        write_data(node, data, config.UNDO_SPINE[step])
    return _spine_result(changed, [], data, {"rotate": "Turned", "scale": "Scaled"}[step])


def rotate_points(node, lock_ids: Iterable[int], axis, degrees: float) -> dict:
    """Turn these locks about their roots by `degrees` round `axis` (a direction in the node's space), one undo
    step "Rotate lock". The root stays."""
    ax = _finite(axis, "axis").reshape(-1)
    if ax.size != 3:
        raise ValueError("axis: 3 numbers")
    big = float(abs(ax).max())
    if big > 0:
        ax = ax / big       # t84 recheck: (1e200, 1e200, 0) overflowed the norm, (1e-160, 1e-160, 0) underflowed it
    degrees = float(_finite(degrees, "degrees").reshape(-1)[0])
    return _transform(node, _lock_ids(lock_ids),
                      lambda H, R: logic.rotate_about_root(H, ax if R is None else logic.direction_to_frame(ax, R),
                                                           degrees), "rotate")


def scale_points(node, lock_ids: Iterable[int], factor: float) -> dict:
    """Scale these locks about their roots (a longer or shorter lock), one undo step "Scale lock". The factor is
    within config.SCALE_RANGE and the result within config.LOCK_REACH_MAX_CM, else ValueError (t84 B-2)."""
    factor = _in_range(factor, config.SCALE_RANGE, "scale factor")
    return _transform(node, _lock_ids(lock_ids), lambda H, R: logic.scale_about_root(H, factor), "scale")


def set_handle_count(node, lock_ids: Iterable[int], count: int | None) -> dict:
    """The number of handles of these locks (U1; None: back to the default by length), one undo step "Set handle
    count". An edited lock keeps its shape: its moves are re-fitted onto the new handles (`logic.resample_spine`);
    a drawn lock's curve is sampled again. Returns {"locks", "gap_cm": {id: how far the spine moved}, "message"}:
    past config.RESAMPLE_TOL_CM the message says how far (the change is still made)."""
    import numbers
    if count is not None:
        # t84 minor 2: a whole number (7.5 and "7" were taken through int())
        whole = isinstance(count, numbers.Real) and not isinstance(count, bool) and math.isfinite(float(count)) \
            and float(count) == int(count)
        if not whole or not config.HANDLES_MIN <= int(count) <= config.HANDLES_MAX:
            raise ValueError(f"handle count {count!r}: a whole number from {config.HANDLES_MIN} to "
                             f"{config.HANDLES_MAX}")
        count = int(count)
    ids = _lock_ids(lock_ids)
    data = read_data(node)
    unit = _unit(node)
    rows = _measured_rows(node)
    gaps: dict[int, float] = {}
    changed = []
    for lid in ids:
        lk = _lock_or_raise(data, lid)
        if lk.drawn:
            length_cm = float(logic.arc_lengths(lock_curve.points(lk.curve, *lk.curve_args()))[-1]) * unit
            K = logic.handle_count(length_cm, count)
            if K == len(lk.curve) and lk.handles == count and not lk.shares:
                continue
            if lk.curve_kind:       # t250: the same curve of its kind on K handles
                new, lk.arms, gaps[lk.id] = lock_curve.resample(lk.curve, K, *lk.curve_args(), unit_cm=unit)
            else:
                new, gaps[lk.id] = logic.drawn_handle_count(lk.curve, K, unit)      # t80 N6: the public refit
            lk.curve = [tuple(map(float, p)) for p in new]
            _recount(lk, K, force=True)                     # note 28: even handles again
        else:
            row = rows.get(lk.id)
            if row is None:
                continue
            length_cm = float(logic.arc_lengths(row["P"])[-1]) * unit
            K = logic.handle_count(length_cm, count)
            if lk.spine and (K != len(lk.spine) or lk.shares):
                # note 28: uneven handles are refitted onto even ones, the old shares read where the moves were
                new, gap = logic.resample_spine(row["P"], row["tangent"], row["axis"], lk.spine, K, unit, lk.shares)
                lk.spine = [tuple(map(float, p)) for p in new]
                gaps[lk.id] = gap
            elif lk.handles == count and not lk.shares:
                continue
            else:
                gaps[lk.id] = 0.0
            _recount(lk, K, force=bool(lk.shares))          # the tilts by share on the new handles
        lk.handles = None if count is None else int(count)
        changed.append(lk.id)
    if changed:
        write_data(node, data, config.UNDO_SPINE["handles"])
    res = _spine_result(changed, [], data, "Handles")
    far = {i: g for i, g in gaps.items() if g > config.RESAMPLE_TOL_CM}
    if far:
        res["message"] += "; the spine moved " + ", ".join(
            f"{data.lock(i).name} {g:.2f} cm" for i, g in sorted(far.items())) + " (fewer handles cannot hold the edit)"
    res["gap_cm"] = gaps
    return res


def handle_share_at(node, lock_id: int, point) -> float:
    """Note 28: the share along a lock at the point of its guide (the spine after the edit) nearest `point` (node
    space): a lock of the mesh along its MEASURED spine (the edit keeps each point's place along it), a drawn lock
    along its curve. Where a Ctrl + click inserts a handle."""
    import numpy as np
    lid = _lock_id(lock_id)
    data = read_data(node)
    lk = _lock_or_raise(data, lid)
    after = _spine_rows(_cooked(node, NODE_SPINES))
    if lid not in after:
        raise KeyError(f"lock {lid} has no spine (not detected)")
    N = np.asarray(after[lid]["P"], dtype=float)
    q = _finite(point, "point").reshape(-1)[:3]
    a, b = N[:-1], N[1:]
    ab = b - a
    t = np.clip(((q - a) * ab).sum(1) / np.maximum((ab ** 2).sum(1), 1e-18), 0.0, 1.0)
    d = np.linalg.norm(a + t[:, None] * ab - q, axis=1)
    i = int(np.argmin(d))
    if lk.drawn:
        S = logic.arc_lengths(N)
    else:
        row = _measured_rows(node).get(lid)
        if row is None or len(row["P"]) != len(N):
            raise KeyError(f"lock {lid} has no measured spine")
        S = logic.arc_lengths(row["P"])
    L = max(float(S[-1]), 1e-12)
    return float((S[i] + t[i] * (S[i + 1] - S[i])) / L)


def insert_handle(node, lock_id: int, share: float | None = None, point=None) -> dict:
    """Note 28: a handle inserted on a lock at `share` of its length (or at the guide point nearest `point`, node
    space), ONE undo step "Insert handle". Every other handle keeps its place; the new one takes the curve's place,
    tilt, width and thickness there (`logic.insert_handle`). Refused (ValueError, nothing written) at the root or tip,
    within `logic.share_gap` of a handle, past config.HANDLES_MAX. Returns {"locks", "index", "gap_cm", "message"}."""
    lid = _lock_id(lock_id)
    if share is None:
        if point is None:
            raise ValueError("insert at a share or a point")
        share = handle_share_at(node, lid, point)
    share = float(_finite(share, "share").reshape(-1)[0])
    data = read_data(node)
    lk = _lock_or_raise(data, lid)
    unit = _unit(node)
    if lk.drawn:
        ch = _insert_drawn(lk, share, unit)
        lk.curve = [tuple(map(float, p)) for p in ch.spine]
        lk.arms = getattr(ch, "arms", lk.arms)
    else:
        row = _measured_rows(node).get(lid)
        if row is None:
            raise KeyError(f"lock {lid} has no spine (not detected)")
        H, _o, _R = _handles_now(lk, row, unit)
        ch = logic.insert_handle(row["P"], row["tangent"], row["axis"], H, lk.shares, share, unit, bool(lk.spine),
                                 lk.tilt, lk.widths, lk.depths)
        lk.spine = ch.spine
    lk.shares, lk.tilt, lk.widths, lk.depths = ch.shares, ch.tilt, ch.widths, ch.depths
    lk.handles = int(len(lk.curve) if lk.drawn else len(H) + 1)
    write_data(node, data, config.UNDO_SPINE["insert"])
    msg = f"Inserted a handle on {lk.name} ({lk.handles} handles)"
    if ch.gap_cm > config.RESAMPLE_TOL_CM:
        msg += f"; the guide moved {ch.gap_cm:.2f} cm"
    return {"locks": [lid], "index": ch.index, "gap_cm": ch.gap_cm, "message": msg}


class _KindChange:
    """A logic.HandleChange with the drawn lock's new arms (t250)."""

    def __init__(self, ch, spine, arms):
        self.__dict__.update(ch._asdict() if hasattr(ch, "_asdict") else dict(ch.__dict__))
        self.spine, self.arms = spine, arms


def _insert_drawn(lk: model.Lock, share: float, unit: float):
    """A handle inserted on a drawn lock of any curve kind (t250). Through: `logic.insert_drawn_handle` as before.
    Tilts, widths, depths and shares come from the same call on the handles' places on the curve; the new handles:
    a Bezier lock split exactly there (de Casteljau), a Smooth lock's places with the new one fitted again."""
    import numpy as np
    kind, arms = lk.curve_args()
    if kind == lock_curve.THROUGH:
        return logic.insert_drawn_handle(lk.curve, lk.shares, share, unit, lk.tilt, lk.widths, lk.depths)
    on = lock_curve.on_curve(lk.curve, kind, arms)
    ch = logic.insert_drawn_handle(on, lk.shares, share, unit, lk.tilt, lk.widths, lk.depths)
    if kind == lock_curve.BEZIER:
        H, A, _j = lock_curve.split_bezier(lk.curve, arms, share)
        H[0] = np.asarray(lk.curve[0], dtype=float)
        return _KindChange(ch, [tuple(map(float, p)) for p in H], A)
    S = lock_curve.smooth_through(ch.spine)
    S[0] = np.asarray(lk.curve[0], dtype=float)
    return _KindChange(ch, [tuple(map(float, p)) for p in S], [])


def _delete_drawn(lk: model.Lock, ks):
    """Handles removed from a drawn lock of any curve kind (t250): the neighbours keep their places on the curve."""
    kind, arms = lk.curve_args()
    if kind == lock_curve.THROUGH:
        return logic.delete_drawn_handles(lk.curve, lk.shares, ks, lk.tilt, lk.widths, lk.depths)
    on = lock_curve.on_curve(lk.curve, kind, arms)
    ch = logic.delete_drawn_handles(on, lk.shares, ks, lk.tilt, lk.widths, lk.depths)
    keep = [k for k in range(len(lk.curve)) if k not in set(int(x) for x in ks)]
    if kind == lock_curve.BEZIER:
        return _KindChange(ch, [tuple(map(float, lk.curve[k])) for k in keep], [list(arms[k]) for k in keep])
    S = lock_curve.smooth_through(ch.spine)
    S[0] = lk.curve[0]
    return _KindChange(ch, [tuple(map(float, p)) for p in S], [])


def remove_handles(node, picks: dict) -> dict:
    """Note 28: the picked handles removed, {lock id: [handle k, ...]}, ONE undo step "Remove handle": with their
    moves, tilts, widths and thicknesses; the curve runs through the neighbours, which keep their places. The root and
    tip stay, and a lock keeps config.HANDLES_MIN (ValueError, nothing written). Returns {"locks", "message"}."""
    given: dict[int, list[int]] = {}
    for key, ks in dict(picks).items():
        lid = _lock_id(key)
        if lid in given:
            raise ValueError(f"lock {lid} given twice")
        given[lid] = [int(k) for k in ks]
    data = read_data(node)
    unit = _unit(node)
    rows = None
    changes = {}
    for lid, ks in given.items():
        lk = _lock_or_raise(data, lid)
        try:
            if lk.drawn:
                ch = _delete_drawn(lk, ks)
                K = len(lk.curve)
            else:
                rows = _measured_rows(node) if rows is None else rows
                row = rows.get(lid)
                if row is None:
                    raise KeyError(f"lock {lid} has no spine (not detected)")
                H, _o, _R = _handles_now(lk, row, unit)
                ch = logic.delete_handles(H, lk.shares, ks, bool(lk.spine), lk.tilt, lk.widths, lk.depths)
                K = len(H)
        except ValueError as e:
            raise ValueError(f"{lk.name}: {e}") from None
        changes[lid] = (ch, K)
    for lid, (ch, K) in changes.items():
        lk = data.lock(lid)
        if lk.drawn:
            lk.curve = [tuple(map(float, p)) for p in ch.spine]
            lk.arms = getattr(ch, "arms", lk.arms)
        else:
            lk.spine = ch.spine
        lk.shares, lk.tilt, lk.widths, lk.depths = ch.shares, ch.tilt, ch.widths, ch.depths
        lk.handles = int(K - len(set(given[lid])))
    write_data(node, data, config.UNDO_SPINE["remove_handles"])
    names = [data.lock(i).name for i in changes]
    return {"locks": list(changes), "message": f"Removed handles: {', '.join(names)}"}


def set_tilt(node, tilts: dict, add: bool = False) -> dict:
    """Tilt handles of one or several locks (the Edit points redesign), ONE undo step config.UNDO_SPINE["tilt"].
    `tilts`: {lock id: {handle k: radians}} on the lock's handles as `lock_handles` gives them (its `count`); `add`
    turns each by that much instead (a ring drag over several picked handles). At a handle the lock's cross-section
    turns about the spine (right-handed about the tangent, root -> tip), the spine unchanged; between handles the
    monotone rule of `logic.tilt_at`; tilts all within config.TILT_STILL are no tilt. Regions and roots are not
    touched. Raises ValueError (nothing written) for a lock id, a handle or a value that is not valid, KeyError for
    an unknown lock. Returns {"locks": ids changed, "message"}."""
    import numbers
    given: dict[int, dict[int, float]] = {}
    for key, changes in dict(tilts).items():
        lid = _lock_id(key)
        if lid in given:
            raise ValueError(f"lock {lid} given twice")
        if not isinstance(changes, dict) or not changes:
            raise ValueError(f"lock {lid}: tilts as {{handle: radians}}")
        out: dict[int, float] = {}
        for k, v in changes.items():
            if isinstance(k, bool) or not isinstance(k, numbers.Integral):
                raise ValueError(f"lock {lid}: handle {k!r} is not a whole number")
            out[int(k)] = float(_finite(v, f"lock {lid}: tilt of handle {k}").reshape(-1)[0]) \
                if not isinstance(v, bool) else float("nan")
            if not math.isfinite(out[int(k)]):
                raise ValueError(f"lock {lid}: tilt of handle {k}: a finite number")
        given[lid] = out
    data = read_data(node)
    unit = _unit(node)
    rows = None
    changed: list[int] = []
    new_tilts: dict[int, list[float]] = {}
    for lid, changes in given.items():
        lk = _lock_or_raise(data, lid)
        if lk.drawn:
            K = len(lk.curve)
        else:
            rows = _measured_rows(node) if rows is None else rows
            row = rows.get(lk.id)
            if row is None:
                raise KeyError(f"lock {lid} has no spine (not detected)")
            K = len(_handles_now(lk, row, unit)[0])
        new_tilts[lid] = [limits.clamp_tilt(t) for t in
                          logic.set_tilts(lk.tilt, K, changes, add=add)]     # ValueError for a handle outside 0..K-1
    for lid, new in new_tilts.items():
        lk = data.lock(lid)
        if new != list(lk.tilt):
            lk.tilt = new
            changed.append(lid)
    if changed:
        write_data(node, data, config.UNDO_SPINE["tilt"])
    names = [data.lock(i).name for i in changed]
    return {"locks": changed, "message": f"Tilted: {', '.join(names)}" if names else "Tilted: nothing changed"}


def _resample_sections(lk: model.Lock, K: int, knots=None) -> None:
    """B7': a lock's width / thickness multipliers on K handles, kept by share like its tilts (`knots`: the old
    handles' own shares, note 28)."""
    if lk.widths and (len(lk.widths) != K or knots):
        lk.widths = logic.resample_sections(lk.widths, K, knots)
    if lk.depths and (len(lk.depths) != K or knots):
        lk.depths = logic.resample_sections(lk.depths, K, knots)


def _recount(lk: model.Lock, K: int, force: bool = False) -> None:
    """A lock's tilts and per-handle sections on K even handles, read by share from what it has (its own shares,
    note 28, when it has them). Only when the count changes, or `force` (handles spaced evenly again); then the
    lock's shares go ([] = even)."""
    if not force and (not lk.shares or len(lk.shares) == K) and (
            not lk.tilt or len(lk.tilt) == K) and (not lk.widths or len(lk.widths) == K) and (
            not lk.depths or len(lk.depths) == K):
        return
    if lk.shares and len(lk.shares) == K and not force:
        return
    knots = lk.shares or None
    if lk.tilt and (len(lk.tilt) != K or knots):
        lk.tilt = logic.resample_tilts(lk.tilt, K, knots)
    _resample_sections(lk, K, knots)
    lk.shares = []


def set_section(node, values: dict, which: str, mul: bool = False) -> dict:
    """Width or thickness of handles of one or several locks (B7', the user 2026-12-03, "like tilt"), ONE undo step
    config.UNDO_SPINE["width" | "thick"]. `values`: {lock id: {handle k: multiplier}} on the lock's handles as
    `lock_handles` gives them (1 = the lock as measured, after Lock width x / Lock thickness x); `mul` multiplies each
    instead (a viewport drag over several picked handles). Between handles the monotone rule of `logic.section_at`;
    multipliers all within config.SECTION_STILL of 1 are none (the groom as before). Regions and roots are not
    touched. Raises ValueError (nothing written) for a lock id, a handle or a value that is not valid (outside
    config.SECTION_RANGE), KeyError for an unknown lock. Returns {"locks": ids changed, "message"}."""
    import numbers
    if which not in ("width", "thick"):
        raise ValueError(f"which {which!r}: 'width' or 'thick'")
    field_name = "widths" if which == "width" else "depths"
    given: dict[int, dict[int, float]] = {}
    for key, changes in dict(values).items():
        lid = _lock_id(key)
        if lid in given:
            raise ValueError(f"lock {lid} given twice")
        if not isinstance(changes, dict) or not changes:
            raise ValueError(f"lock {lid}: {which} as {{handle: multiplier}}")
        out: dict[int, float] = {}
        for k, v in changes.items():
            if isinstance(k, bool) or not isinstance(k, numbers.Integral):
                raise ValueError(f"lock {lid}: handle {k!r} is not a whole number")
            if isinstance(v, bool):
                raise ValueError(f"lock {lid}: {which} of handle {k}: a number")
            out[int(k)] = float(_finite(v, f"lock {lid}: {which} of handle {k}").reshape(-1)[0])
        given[lid] = out
    data = read_data(node)
    unit = _unit(node)
    rows = None
    new_values: dict[int, list[float]] = {}
    tips: list[str] = []
    for lid, changes in given.items():
        lk = _lock_or_raise(data, lid)
        if lk.drawn:
            K = len(lk.curve)
        else:
            rows = _measured_rows(node) if rows is None else rows
            row = rows.get(lk.id)
            if row is None:
                raise KeyError(f"lock {lid} has no spine (not detected)")
            K = len(_handles_now(lk, row, unit)[0])
        if lk.is_measured and K - 1 in changes:        # t225: its last handle is the tip (`set_tip`)
            tips.append(lk.name)
            changes = {k: v for k, v in changes.items() if k != K - 1}
            if not changes:
                continue
        new = logic.set_sections(getattr(lk, field_name), K, changes, mul=mul)
        new_values[lid] = logic.follow_tip(new) if lk.is_measured else new
    changed: list[int] = []
    for lid, new in new_values.items():
        lk = data.lock(lid)
        if new != list(getattr(lk, field_name)):
            setattr(lk, field_name, new)
            changed.append(lid)
            if 0 in given[lid]:
                # note 49: Width / Depth at the root handle is the root oval: the skin near it is split again
                data.mark_stale(f"{lk.name}: root {'width' if which == 'width' else 'depth'} changed", [lid])
    if changed:
        write_data(node, data, config.UNDO_SPINE[which])
    names = [data.lock(i).name for i in changed]
    word = "Width" if which == "width" else "Depth"
    said = f"{word}: {', '.join(names)}" if names else f"{word}: nothing changed"
    if tips:
        said += "; the tip is set apart (pick the last handle alone)"
    return {"locks": changed, "message": said}


def set_tip(node, values: dict, which: str, add: bool = False) -> dict:
    """t225: how open the tip of measured locks is (their last handle), ONE undo step config.UNDO_SPINE["width" |
    "thick"]. `values`: {lock id: share}, the share of the lock's width / depth (`which` "width" / "thick") left at its
    end: 0 the hair meets in a point, 1 as wide as the lock before its tip, None back to the card's own tip. `add` adds it
    to what the tip has (a viewport drag). Clamped to config.TIP_RANGE. Raises ValueError (nothing written) for a value
    that is no number or a lock that is not measured (a drawn lock's tip is its Tip taper). Roots and regions are not
    touched. Returns {"locks": ids changed, "message"}."""
    if which not in ("width", "thick"):
        raise ValueError(f"which {which!r}: 'width' or 'thick'")
    side = "width" if which == "width" else "depth"
    given = {}
    for key, v in dict(values).items():
        lid = _lock_id(key)
        if isinstance(v, bool) or (v is None and add):
            raise ValueError(f"lock {lid}: tip {side}: a number")
        given[lid] = None if v is None else float(_finite(v, f"lock {lid}: tip {side}").reshape(-1)[0])
    data = read_data(node)
    changed = []
    for lid, v in given.items():
        lk = _lock_or_raise(data, lid)
        if not lk.is_measured:
            raise ValueError(f"{lk.name} is not a measured lock: its last handle has a Width and Depth \u00d7")
        new = logic.clean_tip(v if v is None or not add else lk.tip_share(side) + v)
        if new != getattr(lk, "tip_" + side):
            setattr(lk, "tip_" + side, new)
            changed.append(lid)
    if changed:
        write_data(node, data, config.UNDO_SPINE[which])
    names = [data.lock(i).name for i in changed]
    return {"locks": changed, "message": f"Tip {side}: {', '.join(names)}" if names else f"Tip {side}: nothing changed"}


def picks(node):
    """The Edit points tool's picks held on the node (`config.PICKS_PARM`), as `points_keys.Picks` (empty when none
    or unreadable: `Picks.from_json` never raises). Read raw, as groom_data is."""
    from tools.fx.grooming import points_keys
    p = node.parm(config.PICKS_PARM)
    return points_keys.Picks.from_json(p.unexpandedString() if p is not None else "")


def set_picks(node, new) -> bool:
    """Hold the Edit points picks (`points_keys.Picks`, or its JSON) on the node WITH undo: one step,
    config.UNDO_PICK["locks"] when the picked locks change, else ["handles"] (a pick is a step of Ctrl+Z, as in
    Houdini). The parm is in no lock's key and read by no inner node, so a pick cooks nothing. The same picks
    write nothing (no step). Returns True when written."""
    from tools.fx.grooming import points_keys
    p = node.parm(config.PICKS_PARM)
    if p is None:
        raise KeyError(f"{node.path()} has no {config.PICKS_PARM} parm: an older MONO Grooming build")
    if not isinstance(new, points_keys.Picks):
        new = points_keys.Picks.from_json(str(new) if new is not None else "")
    old = points_keys.Picks.from_json(p.unexpandedString())
    text = new.to_json()
    if text == old.to_json():
        return False
    label = config.UNDO_PICK["locks" if list(new.locks) != list(old.locks) else "handles"]
    with hou.undos.group(label):
        p.set(text)
    return True


def redraw_lock(node, lock_id: int, stroke, tol_cm: float = config.STROKE_TOL_CM) -> dict:
    """The lock redrawn along `stroke` (node space, root first), one undo step "Redraw lock": a lock of the mesh
    takes the fewest handles whose edit lies within `tol_cm` of the stroke (`logic.redraw_handles`), a drawn lock
    the fewest whose curve does (`logic.stroke_handles`). A stroke starting off the root moves the root (on the
    skin). Returns {"locks", "roots_moved", "gap_cm", "count", "message"}."""
    tol_cm = _in_range(tol_cm, config.STROKE_TOL_RANGE_CM, "tolerance (cm)")
    data = read_data(node)
    unit = _unit(node)
    lk = _lock_or_raise(data, _lock_id(lock_id))
    snap = _skin_snap(node)[0]
    stroke = _stroke_on_skin(node, stroke, unit, snap)
    if lk.drawn:
        H, gap = logic.stroke_handles(stroke, unit, tol_cm)
        ch, rm = _store_points(lk, None, H, "points", unit, data, snap)
    else:
        row = _measured_rows(node).get(lk.id)
        if row is None:
            raise KeyError(f"lock {lock_id} has no spine (not detected)")
        H, gap = logic.redraw_handles(row["P"], row["tangent"], row["axis"], stroke, unit, tol_cm, snap)
        ch, rm = _store_points(lk, row, H, "frame", unit, data)
    if ch:
        write_data(node, data, config.UNDO_SPINE["redraw"])
    res = _spine_result([lk.id] if ch else [], [lk.id] if rm else [], data, "Redrawn")
    res.update(gap_cm=float(gap), count=int(len(H)))
    res["message"] += _gap_text(gap, len(H), tol_cm)
    return res


def _gap_text(gap: float, count: int, tol_cm: float) -> str:
    """A stroke 12 handles cannot hold is still taken (the manager, 2026-11-21): the message says how far."""
    if gap <= tol_cm:
        return ""
    return f"; {count} handles lie {gap:.2f} cm from the stroke at most (the most a lock has)"


def _default_group(data: model.GroomData, frozen, root) -> str:
    """A drawn lock's group: the group of the lock owning the skin under its root, else the first group."""
    import numpy as np
    if frozen is not None and len(frozen.iterPoints()):
        P = np.frombuffer(frozen.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
        i = int(np.argmin(((P - np.asarray(root, dtype=np.float32)) ** 2).sum(1)))
        for lid in frozen.iterPoints()[i].intListAttribValue(ATTR_LOCK_OWNERS):
            lk = data.lock(lid)
            if lk is not None:
                return lk.group
    return data.groups[0].id if data.groups else DEFAULT_GROUP


DRAWN_PREFIX = "drawn"     # a drawn lock with no group: drawn_NN; in a group <group>_NN (t147)


def most_skin_group(data: model.GroomData, owners: Sequence[Sequence[int]]) -> str:
    """Pure: the group of the lock that owned the most of this skin (a shared prim counts 1 / its owners for each),
    "" when none of them is a lock of the data. Ties go to the lower lock id."""
    share: dict[int, float] = {}
    for own in owners:
        for lid in own:
            share[lid] = share.get(lid, 0.0) + 1.0 / max(len(own), 1)
    for lid, _w in sorted(share.items(), key=lambda kv: (-kv[1], kv[0])):
        lk = data.lock(lid)
        if lk is not None:
            return lk.group
    return ""


def draw_lock(node, stroke, width_cm: float = config.DRAWN_WIDTH_CM, thick_cm: float = config.DRAWN_THICK_CM,
              taper: float = config.DRAWN_TAPER_NEW, group: str | None = None, name: str = "",
              tol_cm: float = config.STROKE_TOL_CM, handles: int | None = None, exact: bool = False,
              label: str = "draw", kind: str | None = None, arms=None) -> dict:
    """A new lock drawn on bare skin along `stroke` (node space, root first; the root goes onto the skin), with
    its width, thickness and tip taper. ONE undo step "Draw lock" that also gives it its footprint (U3: the frozen
    region points within `logic.drawn_footprint_cm(width)` of its root, taken from the locks that owned them), so
    it has hair at once and only the locks that gave skin recook. Returns {"id", "name", "gave": [names of the
    locks that gave skin], "gave_ids", "gap_cm", "count", "message"}. `exact` (the Pen, P3): `stroke` IS the
    handles, kept as given (2 to config.HANDLES_MAX; under HANDLES_MIN the same curve at HANDLES_MIN equal lengths).
    `kind` (t250, `lock_curve.KINDS`, None = through): a stroke's handles are fitted as today, then made that kind with
    the same shape; the Pen's handles are that kind's own (Smooth: control points; Bezier: anchors with `arms`, one
    [in xyz, out xyz] a handle, none = the Catmull-Rom's)."""
    import numpy as np
    kind = lock_curve.clean_kind(kind)
    data = read_data(node)
    unit = _unit(node)
    width_cm = _in_range(width_cm, config.DRAWN_WIDTH_RANGE_CM, "width (cm)")
    thick_cm = _in_range(thick_cm, config.DRAWN_THICK_RANGE_CM, "depth (cm)")
    taper = _in_range(taper, (0.0, 1.0), "taper")
    tol_cm = _in_range(tol_cm, config.STROKE_TOL_RANGE_CM, "tolerance (cm)")
    if name is not None and not isinstance(name, str):
        raise ValueError(f"name {name!r}: text")
    if name and not name.strip():
        raise ValueError("name: not only spaces")
    if name and name in {x.name for x in data.locks} | {o.name for o in data.orphans}:
        raise ValueError(f"name {name!r}: another lock has it")      # t84 recheck: two locks of one name
    if group is not None and not isinstance(group, str):
        raise ValueError(f"group {group!r}: a group's id")       # t84 round 2: a list raised TypeError
    if group is not None and group not in {g.id for g in data.groups} | ({DEFAULT_GROUP} if not data.groups else set()):
        raise ValueError(f"no group {group!r}")      # t84 minor 3
    snap = _skin_snap(node)[0]
    Q = _stroke_on_skin(node, stroke, unit, snap)
    Q[0] = snap(Q[0])
    if exact:
        if len(Q) > config.HANDLES_MAX:
            raise ValueError(f"handles: {len(Q)}, at most {config.HANDLES_MAX}")
        H, gap = (Q, 0.0) if len(Q) >= config.HANDLES_MIN else logic.drawn_handle_count(Q, config.HANDLES_MIN, unit)
    elif handles:
        # D4 (P3): the Draw strip's Handles, a count at equal lengths (0 / None = Auto, the fewest within tol_cm)
        if isinstance(handles, bool) or int(handles) != handles \
                or not config.HANDLES_MIN <= int(handles) <= config.HANDLES_MAX:
            raise ValueError(f"handles {handles!r}: a whole number {config.HANDLES_MIN} to {config.HANDLES_MAX}")
        H = np.asarray(logic._fit_stroke(Q, int(handles)), dtype=float)
        gap = logic.curve_gap(logic.curve_points(H), Q) * unit
    else:
        H, gap = logic.stroke_handles(Q, unit, tol_cm)
    H = np.asarray(H, dtype=float)
    H[0] = Q[0]
    A: list = []
    if kind != lock_curve.THROUGH:
        if exact:
            given = arms is not None and len(arms) == len(Q) == len(H)
            if kind == lock_curve.BEZIER:
                A = lock_curve.clean_arms(arms, len(H)) if given else \
                    lock_curve.through_arms(H).reshape(len(H), 6).tolist()
        else:
            H, A, _g = lock_curve.convert(H, lock_curve.THROUGH, kind, unit_cm=unit)
            H = np.asarray(H, dtype=float)
            H[0] = Q[0]
            gap = logic.curve_gap(lock_curve.points(H, kind, A), Q) * unit

    def edit(lk):
        if kind != lock_curve.THROUGH:
            lk.curve_kind = kind
            lk.arms = [list(a) for a in A]
            lk.drawn_arms = [list(a) for a in A]
    lk, gave, gave_ids, no_regions = _new_drawn(node, data, H, width_cm, thick_cm, taper, group, name,
                                                config.UNDO_SPINE[label], edit)
    took = "shares skin with" if _regions_by_older_rule(node) else "skin from"     # older rule: nobody loses skin
    msg = f"Drew {lk.name}" + (f"; {took} {', '.join(gave)}" if gave else "") + _gap_text(gap, len(H), tol_cm)
    if no_regions:
        msg += "; no regions yet: Update regions gives it skin"
    return {"id": lk.id, "name": lk.name, "gave": gave, "gave_ids": gave_ids, "gap_cm": float(gap),
            "count": int(len(H)), "message": msg}


def pen_lock(node, handles, width_cm: float = config.DRAWN_WIDTH_CM, thick_cm: float = config.DRAWN_THICK_CM,
             taper: float = config.DRAWN_TAPER_NEW, twin=None, group: str | None = None, name: str = "",
             kind: str | None = None, arms=None, twin_arms=None) -> dict:
    """The Pen's lock (P3): a drawn lock with exactly `handles` (node space, root first, the root snapped onto the
    skin; `draw_lock(exact=True)`), and with `twin` (the Mirror X twin's handles) a second one, both in ONE undo step
    "Pen lock". Returns draw_lock's result, with "twin" (the twin's) when one was drawn."""
    with hou.undos.group(config.UNDO_SPINE["pen"]):
        res = draw_lock(node, handles, width_cm, thick_cm, taper, group, name, exact=True, label="pen", kind=kind,
                        arms=arms)
        if twin is not None:
            if twin_arms is None and arms is not None:
                twin_arms = lock_curve.mirror_arms(arms)
            res["twin"] = draw_lock(node, twin, width_cm, thick_cm, taper, group, exact=True, label="pen", kind=kind,
                                    arms=twin_arms)
            res["message"] += f"; its Mirror X twin {res['twin']['name']}"
    return res


def _new_drawn(node, data, H, width_cm, thick_cm, taper, group, name, label, edit=None):
    """A new drawn lock with handles H (node space, root on the skin), ONE undo step `label` that also splits the
    skin near it again (note 30; before: its footprint only, U3). `edit(lk)` sets more of it before the write (B7': a copy's tilt and per-handle width /
    thickness). Returns (lock, names that gave skin, their ids, no regions yet)."""
    import numpy as np
    unit = _unit(node)
    H = np.asarray(H, dtype=float)
    Q0 = H[0]
    frozen = node.parm(PARM_REGIONS).evalAsGeometry()
    stale_before = (data.regions_stale, list(data.stale_why))
    sel: list[int] = []
    gave_ids: list[int] = []
    owners: list = []
    if frozen is not None and len(frozen.iterPoints()):
        P = np.frombuffer(frozen.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
        owners = frozen.pointIntListAttribValues(ATTR_LOCK_OWNERS)
        sel, gave_ids = footprint_owners(P, owners, Q0, drawn_root_oval(P, H, _unit(node), width_cm, thick_cm))
    # its group: the group of the lock that gave it most skin (the user, 2026-11-20; it resolves that group's
    # settings); named after that group (<group>_NN, t147), drawn_NN without one
    if group is None:
        group = most_skin_group(data, [owners[i] for i in sel]) or _default_group(data, frozen, Q0)
    if not name:
        g = data.group(group)   # t147: named after its group (hair_top_NN), drawn_NN only without one
        prefix = logic.drawn_lock_prefix(group, g.name if g is not None else None, DRAWN_PREFIX)
        name = logic.lock_name(prefix, [x.name for x in data.locks] + [o.name for o in data.orphans])
    lk = data.add_drawn_lock(group, H.tolist(), width_cm, thick_cm, taper, name)
    # t152 (the user's pick C), t168: the nearest lock's Exclusive and Root spread (its group first), not All locks'
    # (`logic.NEIGHBOUR_SETTINGS`)
    nb = logic.drawn_neighbour(Q0, group, [(x.id, x.group, x.root) for x in data.locks if x.id != lk.id])
    lk.overrides.update(logic.new_drawn_overrides(data.resolve(lk.id), data.resolve(nb) if nb is not None else None))
    if edit is not None:
        edit(lk)
    data.pending_split(take=True)
    has_regions = frozen is not None and len(frozen.iterPoints()) > 0
    with hou.undos.group(label):
        grooming_store.store(node, data)
        res = update_regions(node, data, {lk.id}) if has_regions else {"mode": "none"}
        if res["mode"] == "none":
            data.regions_stale, data.stale_why = stale_before
            grooming_store.store(node, data)
            if not has_regions and not hair_wired(node):
                # t151: with no hair mesh there is no Detect to make the first split, so the first drawn lock makes
                # it, in the same undo step (as Detect does); with a mesh wired nothing changes
                split_regions(node)
                has_regions = True
            elif has_regions and _regions_by_older_rule(node):
                # F5 (W8): the local update leaves an older rule's split alone, so the lock had no skin and no hair
                _edit_old_split(node, sel, add=lk.id)
    if res["mode"] != "none":
        # note 30: the new lock takes skin by the split rule (its root area), the skin near it split again; who gave
        # skin = the locks that left a prim it now holds
        after = node.parm(PARM_REGIONS).evalAsGeometry().pointIntListAttribValues(ATTR_LOCK_OWNERS)
        gave_set: set[int] = set()
        if len(after) == len(owners):
            for a_, b_ in zip(owners, after):
                if lk.id in b_:
                    gave_set.update(set(a_) - set(b_))
        gave_ids = sorted(gave_set)
    gave = [data.lock(i).name for i in gave_ids if data.lock(i) is not None]
    return lk, gave, gave_ids, not has_regions


# ---------------------------------------------------------------------------
# B7' item 13 (the user, 2026-12-03): Duplicate, Copy / Paste shape, Copy / Paste lock, Remove (Del)
# ---------------------------------------------------------------------------

def lock_record(node, lock_id: int) -> dict:
    """What Copy keeps of a lock: its handles (node space and its root frame), tilt, and its section as a drawn lock
    has it (width / thickness at the root in cm, taper, per-handle multipliers). A lock of the mesh: its measured
    section (lock_width / lock_thick along its spine, after its settings) as the widest of it at the root with no
    taper and per-handle multipliers for the rest (times its own per-handle ones), so a copy keeps its profile."""
    import numpy as np
    data = read_data(node)
    lk = _lock_or_raise(data, _lock_id(lock_id))
    unit = _unit(node)
    h = lock_handles(node, [lk.id])[lk.id]
    K = int(h["count"])
    rec = {"source": lk.name, "group": lk.group, "points": h["points"], "frame": h["frame"], "tilt": list(h["tilt"]),
           "widths": list(h["width"]), "depths": list(h["thick"]), "drawn": bool(lk.drawn),
           "shares": list(lk.shares)}
    if lk.is_measured:
        rec["tip"] = [lk.tip_width, lk.tip_depth]          # t225 (Paste shape on a measured lock)
    if lk.drawn:
        rec.update(width_cm=lk.width_cm, depth_cm=lk.depth_cm, taper=lk.taper, width_ramp=list(lk.width_ramp),
                   depth_ramp=list(lk.depth_ramp), card_widths=list(rec["widths"]),
                   card_depths=list(rec["depths"]), kind=lk.curve_args()[0], arms=[list(a) for a in lk.arms])
        return rec
    geo = _cooked(node, NODE_SPINES)
    row = _spine_rows(geo).get(lk.id)
    pr = geo.prim(row["prim"])
    W = np.array([v.point().floatAttribValue("lock_width") for v in pr.vertices()]) * unit
    T = np.array([v.point().floatAttribValue("lock_thick") for v in pr.vertices()]) * unit
    if lk.tipped and geo.findPrimAttrib(config.ATTR_TIP_QW) is not None:    # t225: a drawn copy keeps the open tip
        qw, qd = (np.array(pr.attribValue(a)) for a in (config.ATTR_TIP_QW, config.ATTR_TIP_QD))
        if len(qw) == len(W) and len(qd) == len(T):
            iw, it = pr.attribValue(config.ATTR_TIP_REF)
            W, T = np.maximum(W + W[iw] * qw, 0.0), np.maximum(T + T[it] * qd, 0.0)
    S = logic.arc_lengths(row["P"])
    S = S / max(float(S[-1]), 1e-12)
    shares = logic.handle_shares(K) if K > 1 else np.array([0.0])
    wk, tk = np.interp(shares, S, W), np.interp(shares, S, T)
    lo_w, hi_w = config.DRAWN_WIDTH_RANGE_CM
    lo_t, hi_t = config.DRAWN_THICK_RANGE_CM
    wc = float(min(max(wk.max(), lo_w), hi_w))
    tc = float(min(max(tk.max(), lo_t), hi_t))
    lo, hi = config.SECTION_RANGE
    # `widths` / `depths` stay the lock's own edit (Paste shape); a new drawn lock gets the measured profile on top
    # (`card_*`: what a copy needs to look like it, t100 probe_ops: pasting the profile put 0.24 on a mesh lock's root)
    rec.update(width_cm=wc, depth_cm=tc, taper=1.0,
               card_widths=[float(min(max(a / wc * b, lo), hi)) for a, b in zip(wk, rec["widths"])],
               card_depths=[float(min(max(a / tc * b, lo), hi)) for a, b in zip(tk, rec["depths"])])
    return rec


def _rec_shares(rec: dict, K: int) -> list[float]:
    """A copied lock's handle shares (note 28) for K handles; [] (even) when it had none or they do not fit."""
    try:
        return logic.clean_shares(rec.get("shares") or [], K)
    except ValueError:
        return []


def _rec_get(rec: dict, key: str, old: str, default=None):
    """A copied lock record's field, by its name before the Thickness -> Depth rename (W2B) when it has that one."""
    return rec[key] if key in rec else rec.get(old, default)


def _lock_from_record(node, rec: dict, root, label: str, verb: str) -> dict:
    import numpy as np
    data = read_data(node)
    snap = _skin_snap(node)[0]
    H = np.asarray(rec["points"], dtype=float)
    to = np.asarray(snap(np.asarray(root, dtype=float)), dtype=float)
    H = H - H[0] + to
    H[0] = to

    def edit(lk):
        K = len(H)
        if rec.get("effects_of") is not None:      # Duplicate: the effects lying on the lock itself come along
            data.copy_lock_effects(int(rec["effects_of"]), lk.id)
        lk.tilt = logic.clean_tilts(logic.resample_tilts(rec.get("tilt") or [], K) if logic.tilted(rec.get("tilt"))
                                    else [])
        lk.widths = logic.resample_sections(rec.get("card_widths", rec.get("widths")) or [], K)
        lk.width_ramp = logic.clean_ramp(rec.get("width_ramp"))
        lk.depth_ramp = logic.clean_ramp(rec.get("depth_ramp"))
        lk.depths = logic.resample_sections(_rec_get(rec, "card_depths", "card_thicks",
                                                     _rec_get(rec, "depths", "thicks")) or [], K)
        lk.shares = _rec_shares(rec, K)
        kind = rec.get("kind") or lock_curve.THROUGH         # t250: a copy keeps its curve kind and arms
        if kind in lock_curve.KINDS and kind != lock_curve.THROUGH:
            A = rec.get("arms") or []
            if kind == lock_curve.BEZIER and len(A) != K:
                A = lock_curve.through_arms(H).reshape(K, 6).tolist()
            lk.curve_kind = kind
            lk.arms = [list(map(float, a)) for a in A] if kind == lock_curve.BEZIER else []
            lk.drawn_arms = [list(a) for a in lk.arms]
    group = rec.get("group") if rec.get("group") in {g.id for g in data.groups} else None
    lk, gave, gave_ids, no_regions = _new_drawn(
        node, data, H, _in_range(rec["width_cm"], config.DRAWN_WIDTH_RANGE_CM, "width (cm)"),
        _in_range(_rec_get(rec, "depth_cm", "thick_cm"), config.DRAWN_THICK_RANGE_CM, "depth (cm)"),
        _in_range(rec.get("taper", 1.0), (0.0, 1.0), "taper"), group, "", label, edit)
    msg = f"{verb} {rec.get('source', 'a lock')} as {lk.name}" + (f"; skin from {logic.names_text(gave)}" if gave else "")
    if no_regions:
        msg += "; no regions yet: Update regions gives it skin"
    return {"id": lk.id, "name": lk.name, "gave": gave, "gave_ids": gave_ids, "message": msg}


def duplicate_lock(node, lock_id: int) -> dict:
    """Duplicate (Ctrl + D): a new drawn lock with the source's guide, section, tilt and per-handle width / thickness,
    its root beside the source's on the skin (1.2 x its width along the root's width axis), ONE undo step
    "Duplicate lock" with its footprint. Returns as draw_lock."""
    import numpy as np
    rec = dict(lock_record(node, lock_id), effects_of=_lock_id(lock_id))
    unit = _unit(node)
    h = lock_handles(node, [_lock_id(lock_id)])[_lock_id(lock_id)]
    axis = np.asarray(h["axes"][1], dtype=float)
    root = np.asarray(rec["points"][0], dtype=float) + axis * (1.2 * rec["width_cm"] / unit)
    return _lock_from_record(node, rec, root, config.UNDO_SPINE["duplicate"], "Duplicated")


def paste_lock(node, rec: dict, at) -> dict:
    """Paste lock: a new drawn lock from a copied `lock_record`, its root at `at` (node space) put on the skin, ONE
    undo step "Paste lock"."""
    return _lock_from_record(node, rec, at, config.UNDO_SPINE["paste_lock"], "Pasted")


def paste_shape(node, rec: dict, lock_ids: Iterable[int]) -> dict:
    """Paste shape: a copied lock's edit (handles in its root frame, tilt, per-handle width / thickness) onto these
    locks, each keeping its own root (handle 0 stays where it is), ONE undo step "Paste shape". Roots do not move:
    regions are not touched."""
    import numpy as np
    data = read_data(node)
    unit = _unit(node)
    F = np.asarray(rec["frame"], dtype=float)
    K = len(F)
    rows = _measured_rows(node)
    ids = [i for i in _lock_ids(lock_ids)]
    hs = lock_handles(node, ids)
    changed = []
    for lid in ids:
        lk = _lock_or_raise(data, lid)
        h = hs.get(lid)
        if h is None:
            continue
        H = F.copy()
        H[0] = np.asarray(h["frame"][0], dtype=float)          # its own root
        if lk.drawn:
            world = logic.frame_to_world(H, np.asarray(h["origin"]), np.asarray(h["axes"]))
            world[0] = np.asarray(lk.curve[0], dtype=float)
            ch, _r = _store_points(lk, None, world, "points", unit, data)
        else:
            ch, _r = _store_points(lk, rows.get(lid), H, "frame", unit, data)
        lk.tilt = logic.resample_tilts(rec.get("tilt") or [], K) if logic.tilted(rec.get("tilt")) else []
        lk.widths = logic.resample_sections(rec.get("widths") or [], K)
        lk.depths = logic.resample_sections(_rec_get(rec, "depths", "thicks") or [], K)
        lk.shares = _rec_shares(rec, K)
        if lk.is_measured and rec.get("tip"):
            lk.tip_width, lk.tip_depth = rec["tip"]
        changed.append(lid)
    if changed:
        write_data(node, data, config.UNDO_SPINE["paste_shape"])
    return _spine_result(changed, [], data, "Pasted the shape of " + str(rec.get("source", "a lock")) + " on")


def remove_locks(node, lock_ids: Iterable[int]) -> dict:
    """Del: a lock of the mesh is left out of the hair (Exclude, its mesh kept), a drawn lock is deleted, ONE undo step
    "Remove locks" (regions out of date where they change, as each does on its own)."""
    data = read_data(node)
    ids = _lock_ids(lock_ids)
    drawn = [i for i in ids if data.lock(i) is not None and data.lock(i).drawn]
    mesh = [i for i in ids if data.lock(i) is not None and not data.lock(i).drawn and not data.lock(i).excluded]
    msgs = []
    with hou.undos.group(config.UNDO_SPINE["remove"]):
        if mesh:
            set_excluded(node, mesh, True)
            msgs.append("left out of the hair: " + ", ".join(data.lock(i).name for i in mesh))
        if drawn:
            msgs.append(delete_drawn_locks(node, drawn)["message"])
    text = "; ".join(msgs) if msgs else "Remove: nothing to remove"
    if len(mesh) + len(drawn) > 1:          # t145: a multi-delete says how many on the result line
        text = f"Removed {len(mesh) + len(drawn)} locks: " + text + " (Ctrl+Z brings them back)"
    return {"locks": mesh + drawn, "excluded": mesh, "deleted": drawn, "message": text}


def set_drawn(node, lock_ids: Iterable[int], width_cm: float | None = None, thick_cm: float | None = None,
              taper: float | None = None) -> dict:
    """Width, thickness (cm, at the root) and tip taper (0..1) of drawn locks, one undo step (config.UNDO_SPINE
    "drawn"). A new width changes the footprint the lock would get: regions out of date with that reason."""
    data = read_data(node)
    changed = []
    for v, rng, what in ((width_cm, config.DRAWN_WIDTH_RANGE_CM, "width (cm)"),
                         (thick_cm, config.DRAWN_THICK_RANGE_CM, "depth (cm)")):
        if v is not None:
            _in_range(v, rng, what)                   # every value checked before any lock changes
    if taper is not None:
        _in_range(taper, (0.0, 1.0), "taper")         # as draw_lock (t84 recheck: 7 was clamped to 1)
    for lid in _lock_ids(lock_ids):
        lk = _lock_or_raise(data, lid)
        if not lk.drawn:
            continue
        before = (lk.width_cm, lk.depth_cm, lk.taper)
        if width_cm is not None:
            lk.width_cm = _in_range(width_cm, config.DRAWN_WIDTH_RANGE_CM, "width (cm)")
        if thick_cm is not None:
            lk.depth_cm = _in_range(thick_cm, config.DRAWN_THICK_RANGE_CM, "depth (cm)")
        if taper is not None:
            lk.taper = _in_range(taper, (0.0, 1.0), "taper")
        if (lk.width_cm, lk.depth_cm, lk.taper) != before:
            changed.append(lk.id)
            if lk.width_cm != before[0]:
                data.mark_stale(f"{lk.name}: width changed", [lk.id])
    if changed:
        write_data(node, data, config.UNDO_SPINE["drawn"])
    return _spine_result(changed, [], data, "Drawn lock")


def drawn_ramp(node, lock_id: int, which: str) -> dict:
    """A drawn lock's Width or Depth ramp root to tip (W2B, note 51; `which` "width" | "depth"): {keys, own}, `own`
    False when the lock has none and the keys are its Tip taper's curve (`logic.taper_keys`), what an editor starts
    from."""
    if which not in ("width", "depth"):
        raise ValueError(f"which {which!r}: 'width' or 'depth'")
    lk = _lock_or_raise(read_data(node), _lock_id(lock_id))
    if not lk.drawn:
        raise ValueError(f"{lk.name} is not a drawn lock: only drawn locks have a Width / Depth ramp")
    own = lk.width_ramp if which == "width" else lk.depth_ramp
    return {"keys": [list(k) for k in own] if own else logic.taper_keys(lk.taper), "own": bool(own)}


def set_drawn_ramp(node, lock_ids: Iterable[int], which: str, keys) -> dict:
    """The Width or Depth ramp root to tip of drawn locks (W2B, note 51), one undo step (config.UNDO_SPINE "drawn").
    `keys` [[u, value], ...] (`logic.clean_ramp`: u 0 root .. 1 tip, value x the width / depth set at the root),
    None or [] = none (the Tip taper's curve again). A lock of the mesh is skipped. Checked before anything is
    written. Regions are not touched (the footprint is the width set at the root; note 49 is part 2)."""
    if which not in ("width", "depth"):
        raise ValueError(f"which {which!r}: 'width' or 'depth'")
    clean = logic.clean_ramp(keys)
    data = read_data(node)
    changed = []
    for lid in _lock_ids(lock_ids):
        lk = _lock_or_raise(data, lid)
        if not lk.drawn:
            continue
        field_name = "width_ramp" if which == "width" else "depth_ramp"
        if getattr(lk, field_name) != clean:
            setattr(lk, field_name, [list(k) for k in clean])
            changed.append(lk.id)
    if changed:
        write_data(node, data, config.UNDO_SPINE["drawn"])
    return _spine_result(changed, [], data, "Drawn lock " + which + " ramp")


def give_back(owners: Sequence[Sequence[int]], gone: set[int]) -> tuple[list[int], list[list[int]]]:
    """Pure: of the frozen region points, (those owned by none but the `gone` locks, every point's owners without
    them). The first need new owners; a shared point just loses the gone locks."""
    freed, kept = [], []
    for i, own in enumerate(owners):
        rest = [o for o in own if o not in gone]
        if len(rest) != len(own) and not rest:
            freed.append(i)
        kept.append(rest)
    return freed, kept


def add_owner(owners: Sequence[int], values: dict, lock_id: int) -> tuple[list[int], dict]:
    """Pure: one frozen region point with `lock_id` added as a co-owner that takes nothing from the others (an older
    rule's split). `owner_div`, what each owner's density is divided by, keeps every old owner's divisor (its own,
    else by `owner_weight`, else the number of owners) and gives the new one 1: their strands do not change and the
    new lock grows at full density. `owner_dist` gets -1 (not measured); `owner_weight` is left as it is."""
    out = dict(values)
    n = len(owners)
    if lock_id in owners:
        return list(owners), out
    if len(out.get("owner_dist", ())) == n and "owner_dist" in out:
        out["owner_dist"] = list(out["owner_dist"]) + [-1.0]
    if n:
        div, w = list(out.get("owner_div") or ()), list(out.get("owner_weight") or ())
        if len(div) != n:
            div = [sum(w) / max(x, 1e-6) for x in w] if len(w) == n else [float(n)] * n
        out["owner_div"] = div + [1.0]
    return list(owners) + [lock_id], out


def drop_owners(owners: Sequence[int], values: dict, gone: set[int]) -> tuple[list[int], dict]:
    """Pure: one frozen region point without the `gone` locks, its per-owner arrays cut alike. An `owner_div` that
    only says the number of owners is emptied again (as before `add_owner`)."""
    keep = [k for k, o in enumerate(owners) if o not in gone]
    out = {n: [v[k] for k in keep] if len(v) == len(owners) else list(v) for n, v in values.items()}
    if out.get("owner_div") and all(x == len(keep) for x in out["owner_div"]):
        out["owner_div"] = []
    return [owners[k] for k in keep], out


def _edit_old_split(node, points=(), add: int | None = None, gone: set[int] | None = None) -> int:
    """A split made by an older rule is never split again piece by piece (`update_regions` leaves it until Update
    regions), so a drawn lock's skin is written into it directly: `add` joins the owners of `points` (nobody loses a
    prim or a strand), and `gone` (a deleted drawn lock) leaves every point it is in, which puts those points back as they were.
    Call inside the edit's undo step. Returns how many points changed."""
    parm = node.parm(PARM_REGIONS)
    frozen = hou.Geometry(parm.evalAsGeometry())
    if add is not None and frozen.findPointAttrib(ATTR_OWNER_DIV) is None:
        frozen.addArrayAttrib(hou.attribType.Point, ATTR_OWNER_DIV, hou.attribData.Float)
    pts = frozen.points()
    owners = frozen.pointIntListAttribValues(ATTR_LOCK_OWNERS)
    arrays = {n: frozen.pointFloatListAttribValues(n) for n in (ATTR_OWNER_DIST, ATTR_OWNER_DIV, ATTR_OWNER_WEIGHT)
              if frozen.findPointAttrib(n) is not None}
    primary = frozen.findPointAttrib(config.ATTR_LOCK_OWNER) is not None
    rows = points if add is not None else [i for i, own in enumerate(owners) if set(own) & gone]
    changed = 0
    for i in rows:
        values = {n: list(a[i]) for n, a in arrays.items()}
        own, new = (add_owner(list(owners[i]), values, add) if add is not None
                    else drop_owners(list(owners[i]), values, gone))
        if own == list(owners[i]):
            continue
        pts[i].setAttribValue(ATTR_LOCK_OWNERS, own)
        if primary:
            pts[i].setAttribValue(config.ATTR_LOCK_OWNER, own[0] if own else config.NO_OWNER)
        for n, v in new.items():
            pts[i].setAttribValue(n, v)
        changed += 1
    if changed:
        parm.set(frozen)
    return changed


def delete_drawn_locks(node, lock_ids: Iterable[int]) -> dict:
    """Delete drawn locks, ONE undo step "Delete drawn lock" that also gives their skin back (the user,
    2026-11-20): the regions are split again where their going can change them (note 30, `update_regions`: the
    owners a full split would give, computed only there). Their ids are
    never used again. Returns {"locks", "took": [names of the locks that took skin], "took_ids", "message"}."""
    data = read_data(node)
    names = []
    done = []
    stale_before = (data.regions_stale, list(data.stale_why))
    for lid in _lock_ids(lock_ids):
        lk = data.lock(lid)
        if lk is not None and lk.drawn:
            names.append(lk.name)
            if data.remove_drawn_lock(lk.id):
                done.append(lk.id)
    if not done:
        return {"locks": [], "took": [], "took_ids": [], "message": "Deleted: no drawn lock among these"}
    parm = node.parm(PARM_REGIONS)
    frozen = parm.evalAsGeometry() if parm is not None else None
    before = frozen.pointIntListAttribValues(ATTR_LOCK_OWNERS) if frozen is not None and len(frozen.iterPoints())         else None
    took: set[int] = set()
    data.pending_split(take=True)
    with hou.undos.group(config.UNDO_SPINE["delete"]):
        grooming_store.store(node, data)
        # note 30: the skin they held, and only what their going can change, split again (the full split's owners)
        res = update_regions(node, data, set(done)) if before is not None else {"mode": "none"}
        if res["mode"] == "none":
            data.regions_stale, data.stale_why = stale_before
            grooming_store.store(node, data)
            if before is not None and _regions_by_older_rule(node):
                _edit_old_split(node, gone=set(done))
    if before is not None and res["mode"] != "none":
        after = node.parm(PARM_REGIONS).evalAsGeometry().pointIntListAttribValues(ATTR_LOCK_OWNERS)
        if len(after) == len(before):
            for a, b in zip(before, after):
                took.update(set(b) - set(a))
    regions = before
    took_names = sorted(data.lock(i).name for i in took if data.lock(i) is not None)
    msg = f"Deleted {', '.join(names)}" + (f"; its skin to {', '.join(took_names)}" if took_names else "")
    if regions is None:
        msg += "; no regions yet"
    return {"locks": done, "took": took_names, "took_ids": sorted(took), "message": msg}


def edited_ids(node) -> list[int]:
    """Locks whose control points differ from the measured spine."""
    return read_data(node).edited_locks()


def drawn_ids(node) -> list[int]:
    """Locks drawn on the skin."""
    return [lk.id for lk in read_data(node).locks if lk.drawn]


def hair_wired(node) -> bool:
    """A rest hair mesh is wired into input "Hair mesh (rest)" (index 1). Optional since t151: without it the node
    grooms drawn locks on the scalp alone (the HDA's `hair_mesh_wired` switch feeds an empty geometry)."""
    ins = node.inputs()
    return len(ins) > 1 and ins[1] is not None


def scalp_wired(node) -> bool:
    """An animated scalp is wired into input 4 (U2)."""
    return len(node.inputs()) > 3 and node.inputs()[3] is not None


OVERLAY_SOURCES = ("off", "wired", "carried")   # W1 (note 56): Display > Source mesh
_OVERLAYS: dict = {}   # node path -> the drawables of its overlays (view only: never in the node's output, no undo)
_SCALP_GREY = (0.78, 0.78, 0.8)
_SOURCE_GREY = (0.55, 0.55, 0.6)


def _overlay_geo(source, grey) -> "hou.Geometry":
    geo = hou.Geometry()
    geo.merge(source)
    if geo.findPointAttrib("Cd") is None:
        geo.addAttrib(hou.attribType.Point, "Cd", grey)
    geo.setPointFloatAttribValues("Cd", tuple(grey) * len(geo.iterPoints()))
    return geo


def overlay_defaults(node) -> dict:
    """What a node opens with: a scene saved with Advanced's Show modelled mesh on shows the source mesh carried by
    the edits (W1, note 56: the setting moved to Display > Source mesh, old scenes keep it)."""
    p = node.parm("mesh_modelled")
    return {"scalp": False, "source": "carried" if p is not None and p.eval() else "off"}


def set_overlays(node, scalp: bool, source: str) -> None:
    """W1 (note 56): the scalp (light grey, shaded) and the source hair mesh (Off / As wired = input 2 / Carried by
    edits = each edited lock's piece on its edited spine) drawn over the groom in every Scene Viewer. View only: the
    node's output, its parms and the undo stack never see them. Called again after a cook to follow the edits."""
    for d in _OVERLAYS.pop(node.path(), []):
        try:
            d.show(False)
            d.enable(False)
        except hou.Error:
            pass
    if source not in OVERLAY_SOURCES:
        raise ValueError(source)
    ins = node.inputs()
    geos = []
    if scalp and ins and ins[0] is not None:
        geos.append(("scalp", ins[0].geometry(), _SCALP_GREY, hou.drawableDisplayMode.CurrentViewportMode))
    if source == "wired" and len(ins) > 1 and ins[1] is not None:
        geos.append(("source", ins[1].geometry(), _SOURCE_GREY, hou.drawableDisplayMode.WireframeMode))
    elif source == "carried":
        inner = _inner(node, NODE_MESH_CARRIED)
        if inner is not None:
            geos.append(("source", inner.geometry(), _SOURCE_GREY, hou.drawableDisplayMode.WireframeMode))
    if not geos or not hou.isUIAvailable():
        return
    parent = node.parent()
    xform = parent.worldTransform() if hasattr(parent, "worldTransform") else hou.hmath.identityTransform()
    made = []
    for k, pane in enumerate(p for p in hou.ui.paneTabs() if p.type() == hou.paneTabType.SceneViewer):
        for name, geo, grey, mode in geos:
            if geo is None:
                continue
            d = hou.SimpleDrawable(pane, _overlay_geo(geo, grey), f"mono_grooming_{name}_{k}")
            d.setDisplayMode(mode)
            d.setTransform(xform)
            if name == "source":
                d.setUseWireframeColor(True)
                d.setWireframeColor(hou.Color(grey))
            d.enable(True)
            d.show(True)
            made.append(d)
    _OVERLAYS[node.path()] = made


def overlays_lost(node) -> bool:
    """t164 (the user's report: Display > Scalp gone after Esc left Edit points, and not back on entering again): a
    viewer state change (ours, Paint, Houdini's own tools) disables every SimpleDrawable of the viewer made before it,
    entering and leaving alike, and nothing enables them again. True when one of this node's overlays is so (or its
    viewer went), so the panel's poll draws them again."""
    for d in _OVERLAYS.get(node.path(), []):
        try:
            if not d.enabled():
                return True
        except (hou.Error, RuntimeError):
            return True
    return False


def viewer_states() -> tuple:
    """t172c: the state each Scene Viewer is in, in pane order: the panel redraws lost overlays again only when this
    changes, never in a loop (`GroomController.poll_overlays`)."""
    out = []
    for pane in hou.ui.paneTabs() if hou.isUIAvailable() else ():
        if pane.type() == hou.paneTabType.SceneViewer:
            try:
                out.append(str(pane.currentState()))
            except hou.Error:
                out.append("")
    return tuple(out)


def show_help(node) -> None:
    """The node's help page in Houdini's help browser (W1, note 59)."""
    hou.ui.displayNodeHelp(node.type())


def viewport_prompt(text: str) -> None:
    """W1 (note 52): the Scene Viewers' prompt line says `text` ("" clears it). A viewer state that runs sets its own."""
    for pane in hou.ui.paneTabs():
        if pane.type() != hou.paneTabType.SceneViewer:
            continue
        try:
            if text:
                pane.setPromptMessage(text)
            else:
                pane.clearPromptMessage()
        except hou.Error:
            pass


def current_frame() -> float:
    """The frame Houdini is at: what the panel keeps a per-frame message by."""
    _require_hou()
    return float(hou.frame())


def animated_scalp(node) -> dict:
    """What the drawn locks do in a shot (U2): {"wired", "ok" (they follow it), "anim_points", "rest_points",
    "drawn", "message"} (the panel's line, "" when nothing needs saying). Never an error or a warning on the node:
    unwired or with another point count than the rest scalp they stay at rest. Cooks ANIM_SCALP when wired."""
    drawn = len(drawn_ids(node))
    wired = scalp_wired(node)
    a = r = bad = 0
    if wired:
        try:
            g = _cooked(node, NODE_ANIM_SCALP)
            a, r = int(g.attribValue("anim_points")), int(g.attribValue("rest_points"))
            bad = int(g.attribValue("bad_points")) if g.findGlobalAttrib("bad_points") is not None else 0
        except (hou.Error, hou.OperationFailed):
            pass
    msg = scalp_text(drawn, wired, a, r, bad)
    return {"wired": wired, "ok": wired and a == r and r > 0 and bad == 0, "anim_points": a, "rest_points": r,
            "bad_points": bad, "drawn": drawn, "message": msg}


def spine_record(data: model.GroomData) -> dict:
    """Pure: what publish.json says of the v0.2b edits (grooming_data.json holds them in full)."""
    return {"edited": sorted(lk.name for lk in data.locks if lk.edited),
            "drawn": sorted(lk.name for lk in data.locks if lk.drawn)}


def spines_from_publish(data: model.GroomData, published: model.GroomData) -> tuple[model.GroomData, dict]:
    """Pure: `data` with a publish's control-point edits and drawn locks (its grooming_data.json): an edit goes to
    the lock of the mesh with the same name (its handle count too); a drawn lock comes in with its id when no lock
    here ever had that id (the id seeds its scatter: the same hair), else a new one. Regions are marked out of date.
    Returns (new data, {"edited": names, "drawn": names, "not_found": names})."""
    out = model.GroomData.from_json(data.to_json())
    by_name = {lk.mesh_name or lk.name: lk for lk in out.locks if not lk.drawn}   # t247: a renamed lock: its piece
    got = {"edited": [], "drawn": [], "not_found": []}
    for p in published.locks:
        if p.drawn:
            same = next((lk for lk in out.locks if lk.drawn and lk.curve == p.curve
                         and (lk.name == p.name or lk.id == p.id)), None)      # t247: renamed since
            if same is not None:
                # the same drawn lock is here already: the publish's tilt still comes in, as a mesh lock's does
                # (t97 should-fix 2: it was dropped silently); a publish without one keeps the scene's
                if p.tilt and list(p.tilt) != list(same.tilt):
                    same.tilt, same.shares = list(p.tilt), list(p.shares)
                    got["edited"].append(p.name)
                continue
            lk = replace(p, curve=list(p.curve), overrides=dict(p.overrides), spine=[], tilt=list(p.tilt))
            if lk.id <= out.id_high or out.lock(lk.id) is not None:
                lk.id = out.next_lock_id()
            if lk.group not in {g.id for g in out.groups}:
                lk.group = out.groups[0].id if out.groups else DEFAULT_GROUP
            out.locks.append(lk)
            out.note_ids()
            out.copy_lock_effects(p.id, lk.id, published)
            got["drawn"].append(lk.name)
        elif p.edited or p.handles is not None:
            lk = by_name.get(p.mesh_name or p.name)
            if lk is None:
                got["not_found"].append(p.name)
                continue
            lk.spine, lk.handles, lk.tilt = list(p.spine), p.handles, list(p.tilt)
            lk.shares = list(p.shares)          # note 28: uneven handles go with the edit
            lk.tip_width, lk.tip_depth = p.tip_width, p.tip_depth      # t225
            if p.edited:
                got["edited"].append(p.name)
    if got["drawn"] or got["edited"]:
        out.locks.sort(key=lambda x: x.id)
        out.mark_stale("edits from a publish")
    return out, got


def import_spines(node, tool_dir: str) -> dict:
    """A publish's edits and drawn locks (its `_grooming/` folder) into this node, one undo step. Regions out of
    date: Update regions gives the drawn locks their skin (then the hair is the published one)."""
    with open(os.path.join(tool_dir, "grooming_data.json"), encoding="utf-8") as fh:
        published = model.GroomData.from_json(fh.read())
    new, got = spines_from_publish(read_data(node), published)
    if got["drawn"] or got["edited"]:
        write_data(node, new, UNDO_PREFIX + "Edits from a publish")
    return got


_DRAWN_MEMO: dict[int, dict] = {}   # node session id -> {inputs of a drawn lock's spine: drawn_spine_arrays' result}


def cook_drawn_locks(sop) -> None:
    """Python SOP "drawn_locks" (after spine_edit): every lock drawn on the skin (v0.2b) becomes one more spine,
    shaped like the measured ones (the same point count and attributes), piece -1 (no mesh), `drawn` 1, with its
    own resolved settings (defaults -> group -> lock, `lock_display_attribs`) and its width / thickness / taper.
    The detail attributes the network switches on: `edited_count` (spines the edit moved), `drawn_count`,
    `drawn_group` (the Blast group of the drawn locks' strands). Input 1 the rest scalp (the root on the skin)."""
    import numpy as np
    top = sop.parent()
    geo = sop.geometry()
    data = view_data(top)     # t169 round 4: read only, no copy
    drawn = [lk for lk in data.locks if lk.drawn and len(lk.curve) >= 2]
    flags = geo.primIntAttribValues(config.ATTR_EDITED) if geo.findPrimAttrib(config.ATTR_EDITED) else ()
    edited_ids = [lid for lid, e in zip(geo.primIntAttribValues(config.ATTR_LOCK_ID), flags) if e] if flags else []
    edited = len(edited_ids)
    # edited_group: the Blast group of the edited locks' strands (U4 changed: they ride their spine in a shot)
    for name, value in (("edited_count", edited), ("drawn_count", len(drawn)),
                        ("drawn_group", drawn_group(lk.id for lk in drawn)), ("edited_group", drawn_group(edited_ids))):
        geo.addAttrib(hou.attribType.Global, name, "" if isinstance(value, str) else 0)
        geo.setGlobalAttribValue(name, value)
    if not drawn:
        return
    scalp = sop.inputs()[1].geometry() if len(sop.inputs()) > 1 and sop.inputs()[1] is not None else None
    unit = _unit(top)
    prims = geo.prims()
    n = len(prims[0].vertices()) if prims else int(top.evalParm("spine_points")) + 1
    ids = [lk.id for lk in drawn]
    attrs = lock_display_attribs(data, ids)
    for name, default in (("piece", 0), (ATTR_DRAWN, 0), (config.ATTR_EDITED, 0)):
        if geo.findPrimAttrib(name) is None:
            geo.addAttrib(hou.attribType.Prim, name, default)
    tilt_attr = geo.findPrimAttrib(config.ATTR_EDIT_TILT)
    ramp_attr = geo.findPrimAttrib(config.ATTR_STRAND_RAMP)
    share_attr = geo.findPrimAttrib(config.ATTR_EDIT_SHARE)
    section_attrs = {name: geo.findPrimAttrib(name) for name in (config.ATTR_EDIT_WIDTH, config.ATTR_EDIT_THICK)}
    for name, default in (("curveu", 0.0), ("tangentu", (0.0, 0.0, 0.0)), ("lock_axis", (0.0, 0.0, 0.0)),
                          ("lock_minor", (0.0, 0.0, 0.0)), ("lock_width", 0.0), ("lock_thick", 0.0),
                          ("lock_twist", 0.0)):
        if geo.findPointAttrib(name) is None:
            geo.addAttrib(hou.attribType.Point, name, default)
    # t148: each drawn lock's arrays kept by everything they are made from (its curve, section, settings, the rest
    # scalp's cook): a density or frizz edit recooked this node and remade them all (Goat, 11 drawn locks: ~40 of its
    # ~45 ms, catmull_rom and nearestPrim)
    scalp_in = sop.inputs()[1] if len(sop.inputs()) > 1 else None
    scalp_key = (scalp_in.sessionId(), scalp_in.cookCount()) if scalp_in is not None else None
    memo = _DRAWN_MEMO.setdefault(top.sessionId(), {})
    used: dict = {}
    first_new = geo.intrinsicValue("pointcount")
    made = []           # t201 P47: each drawn lock's arrays, their point attributes written in one call each below
    for k, lk in enumerate(drawn):
        s = data.resolve(lk.id)
        key = (scalp_key, repr(lk.curve), n, unit, lk.width_cm, lk.depth_cm, lk.taper, s.get("width_mult", 1.0),
               s.get("depth_mult", 1.0), s.get("twist_add", 0.0), repr(lk.width_ramp), repr(lk.depth_ramp),
               lk.curve_kind, repr(lk.arms))
        a = memo.get(key)
        if a is None:
            on = nrm = None
            if scalp is not None and len(scalp.iterPrims()):
                hit = scalp.nearestPrim(hou.Vector3(*lk.curve[0]))
                if hit[0] is not None:
                    on, nrm = tuple(hit[0].positionAtInterior(hit[1], hit[2])), tuple(hit[0].normal())
            a = drawn_spine_arrays(lk.curve, n, unit, lk.width_cm, lk.depth_cm, lk.taper, s.get("width_mult", 1.0),
                                   s.get("depth_mult", 1.0), s.get("twist_add", 0.0), on, nrm,
                                   lk.width_ramp, lk.depth_ramp, *lk.curve_args())
        used[key] = a
        pts = geo.createPoints([tuple(p) for p in a["P"]])
        made.append(a)
        poly = geo.createPolygon(is_closed=False)
        for pt in pts:
            poly.addVertex(pt)
        own: dict[str, Any] = {key: attrs[key][k] for key in attrs}
        own.update({config.ATTR_LOCK_ID: lk.id, "piece": -1, "mesh_name": "", "root": tuple(a["root"]),
                    "direction": tuple(a["direction"]), "length": a["length"], ATTR_DRAWN: 1, config.ATTR_EDITED: 0})
        for key, value in own.items():
            attr = geo.findPrimAttrib(key)
            if attr is None or attr.isArrayType():
                continue
            if isinstance(value, (list, tuple)) and attr.size() != len(value):
                continue
            poly.setAttribValue(attr, value)
        if attrs[config.ATTR_STRAND_RAMP][k] and ramp_attr is not None:
            poly.setAttribValue(ramp_attr, attrs[config.ATTR_STRAND_RAMP][k])
        tilt = logic.flat_tilts(lk.tilt)
        if tilt and tilt_attr is not None:
            poly.setAttribValue(tilt_attr, tilt)       # the strands turn after strand_smooth as a mesh lock's do
        for name, values in ((config.ATTR_EDIT_WIDTH, lk.widths), (config.ATTR_EDIT_THICK, lk.depths)):
            flat = logic.flat_sections(values)
            if flat and section_attrs[name] is not None:
                poly.setAttribValue(section_attrs[name], flat)     # B7': as a mesh lock's (edit_section)
        if lk.shares and share_attr is not None:
            poly.setAttribValue(share_attr, logic.flat_shares(lk.shares))   # note 28: where its tilts / sections sit
    _DRAWN_MEMO[top.sessionId()] = used      # only this cook's: an undo's state is cheap to make again
    # the new points are the last ones, in the order made: each attribute's values for them in one write (a
    # setAttribValue a point was ~3,700 calls on the Goat's 11 drawn locks, 14 ms of every edit's cook)
    for name, src, size in (("curveu", "curveu", 1), ("tangentu", "tangent", 3), ("lock_axis", "axis", 3),
                            ("lock_minor", "minor", 3), ("lock_width", "width", 1), ("lock_thick", "thick", 1),
                            ("lock_twist", "twist", 1)):
        values = list(geo.pointFloatAttribValues(name))
        new = [float(x) for a in made for x in np.asarray(a[src], dtype=np.float64).reshape(-1)[:len(a["P"]) * size]]
        values[first_new * size:] = new
        geo.setPointFloatAttribValues(name, values)


def radial_on() -> bool:
    """The viewport's radial menu becomes MONO Grooming while the panel is shown (grooming_workspace)."""
    from apps.houdini import grooming_workspace
    return grooming_workspace.radial_on()


def radial_off() -> bool:
    """The user's radial menu back once no panel is shown (grooming_workspace)."""
    from apps.houdini import grooming_workspace
    return grooming_workspace.radial_off()



def rig_bone_info(node, lock_id: int, data: model.GroomData | None = None) -> str:
    """v0.4 W3: Guide Properties' "Bones" meta ("6, frozen at v003"; "" before the lock's first rig publish). `data`:
    the groom when the caller has just read it."""
    from apps.houdini import grooming_rig
    return grooming_rig.bone_info(data or view_data(node), lock_id)


__all__ = [
    "radial_on", "radial_off",
    "undo_cache_usage",
    "find_nodes", "selected_groom_nodes", "select_node", "show_in_network", "create_node", "read_data", "outside_stamp", "write_data", "write_data_live", "lock_infos", "detect", "split_regions",
    "set_display", "display_state", "selected_lock_ids", "select_locks", "publish_context", "publish",
    "undo", "set_isolate", "isolate_ids", "set_strands", "strand_ids", "frame_locks", "preflight", "geo_stats", "outside_oval", "inject_measured", "measure_again", "measure_locks", "measure_offer", "measure_records", "measured_by", "measure_summary", "section_edits", "unmeasured_ids", "strands_all", "STRANDS_ALL", "cook_display", "set_focus", "focus_ids", "set_carried", "carried_ids", "xray_opacity", "set_xray_opacity", "others_mode", "set_others_mode", "edit_xray", "set_edit_xray", "set_drag_preview", "deform_state", "deform_problem", "viewport_prompt", "show_help", "set_overlays", "overlays_lost", "viewer_states", "overlay_defaults", "OVERLAY_SOURCES", "capture_flag", "set_shot_deform", "set_root_flip",
    "set_excluded",
    "edit_whorls",
    # v0.2a density masks (apps/houdini/grooming_masks.py)
    "mask_add", "mask_remove", "mask_move", "mask_set", "mask_fill", "mask_clear", "mask_invert", "mask_values",
    "mask_cover",
    "mask_stroke", "mask_problem", "mask_rebake", "set_brush", "brush", "paint_enter", "paint_exit", "paint_layer",
    "import_masks", "masks_from_publish",
    # v0.2b control points and drawn locks (the viewer state B3 and the panel B4)
    "lock_handles", "lock_spines", "set_points", "set_curve_kind", "convert_cards", "measure_from_card", "reset_points", "rotate_points", "scale_points", "set_handle_count", "insert_handle", "remove_handles",
    "handle_share_at", "redraw_lock",
    "set_tilt", "picks", "set_picks", "edit_tilt_values", "set_section", "set_tip", "edit_tip_values", "edit_section_values", "lock_shapes",
    "lock_record", "duplicate_lock", "paste_lock", "paste_shape", "remove_locks", "shown_as_mesh",
    "draw_lock", "pen_lock", "set_drawn", "drawn_ramp", "set_drawn_ramp", "delete_drawn_locks", "edited_ids", "drawn_ids", "hair_wired", "scalp_wired", "animated_scalp", "current_frame",
    "import_spines", "spines_from_publish", "spine_record", "NODE_SPINES_MEASURED", "NODE_MESH_CARRIED",
    # v0.3 effects stack, the panel's part (B3; apps/houdini/grooming_effects.py)
    "effects_add", "effects_copy", "effects_put", "effects_rehome", "effects_step", "effects_remove", "effects_move",
    "effects_set", "effects_mask_add", "effects_mask_move",
    "effects_section", "effects_outline_add", "effects_outline_set", "effects_outline_remove",
    "effects_solo", "effects_solo_ids", "effects_view", "effects_view_id", "effects_network",
    # v0.3 W2C: the scalp's grid and a new scalp (apps/houdini/grooming_scalp.py; notes 33 / 36 / 37)
    "grid_info", "set_grid", "scalp_change", "fit_to_new_scalp",
    # v0.4: the setting rows' node settings
    "set_node_setting",
    # v0.4 W3: the hair rig (apps/houdini/grooming_rig.py)
    "rig_review", "rename_bones", "set_bones_overlay", "bones_shown", "joint_near", "rig_bone_info",
    "rig_auto_sides", "adopt_rig", "rename_check",
    # v0.4 W5: the shot from the animated rig mesh (apps/houdini/grooming_shot.py)
    "shot_status",
]
