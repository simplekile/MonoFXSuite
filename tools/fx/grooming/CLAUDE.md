# MONO Grooming (Houdini, `tools/fx/grooming/` + `apps/houdini/grooming_adapter.py`)

Notes for working on MONO Grooming, moved out of the suite's root `CLAUDE.md` (2026-11-13) so sessions on
the other tools do not load them. The contract is `docs/plans/grooming_v0_1.md`, the next version's
plan `docs/plans/grooming_v0_2.md` (masks, lock redraw, brush); read their scope before proposing a feature. v0.2 work
runs by the roles and gates in that plan ("How the work runs": manager, executor, checker, the test ladder,
the acceptance script per part, the GUI lock). Claude Code loads this file when it works on files in `tools/fx/grooming/`; when
working only on `apps/houdini/grooming_adapter.py` or the `grooming-check` skill, read it first.

- User guide (the user's pick, 2026-12-15): `guide/` beside this file, for the artist and for an agent leading them: `index.md`
  and `howto/*.md` by hand, `controls/` made from the panel by `python tests/grooming_guide_gen.py` (no Houdini; never edit it).
  Changed a control, a tooltip or a menu: run it again, then check the how-tos that name it (`tests/test_grooming_guide.py`
  fails until then; no test sees a step that became wrong). Why this form: `docs/research/agent_tool_guide.md`.
  A new feature needs a how-to of its own in the same PR (`howto/<task>.md` + its line in `index.md`), not only a control
  in the lists. The generator walks the tree by `child()`: its `QTreeWidgetItemIterator` crashed the next tree change.
- Contract for v0.1: `docs/plans/grooming_v0_1.md` (scope, data model, geometry attributes, processing
  order, adapter API). One SOP HDA `mono::grooming::0.1` built from code by `tools/fx/grooming/build_hda.py`
  into `otls/` (the suite root is the package `hpath`).
- Node icon (the user's pick, 2026-12-04, made with Codex CLI): `icons/mono_grooming.png`, embedded by the build as
  the HDA section `IconImage.png` (`build_hda.ICON_SECTION`, `icon_spec`), so it needs no icon folder. The spec is
  spelled out, `opdef:/mono::Sop/grooming::0.1?IconImage.png`, in the HDA and on the shelf: a namespaced type puts its
  namespace BEFORE the category (`opdef:/Sop/mono::grooming::0.1?...` is "Invalid file name"). Until 2026-12-09 the
  section was `IconImage` with `opdef:.?IconImage` and the node drew NO icon (the user's report): Houdini reads an icon
  section by its name's extension, a name without one as a .pic (SideFX's own `IconImage` sections are PIC), and
  `hou.qt.Icon` cannot resolve `opdef:.`. Check a new icon with `hou.qt.Icon(spec)` in a GUI Houdini (hython has no
  `hou.qt`); `tests/test_hda_icon_sections.py` holds the names. MONO Brow / Lash use the same family and rule.
- What the user set lives as JSON in the node's hidden `groom_data` parm (`model.GroomData`): a parm, so
  edits are undoable and saved with the hip. Measured lock shape lives on the geometry, never in the JSON.
  Settings resolve built-in â†’ `defaults` â†’ group â†’ lock.
- A lock is spine + `lock_width` / `lock_thick` / `lock_twist` along `curveu`; the hair mesh is only an
  input. `lock_width` is the lock's width; Houdini's `width` stays the strand thickness.
- Growth regions are frozen in the node and change only on Update regions: editing one lock never changes
  another lock's look without telling. Today's rule is the Root area one (see "v0.4 rename round" below); the rest
  of this bullet and the note 49 / 30, Max reach, Overlap and Influence notes after it describe code removed on
  2026-12-11 (history only). Rule before (`logic.region_owners`): the scalp is subdivided bilinearly
  (`region_subdiv`), each prim belongs to every lock whose footprint (0.5 x widest head width, centred on
  the root moved onto the skin: `_roots_on_skin`, a cap whose root lies on another cap sits ~1 cm up and
  its footprint covered no skin) covers its centroid, else the lock of its group whose hair MESH lies nearest over it (HDA node `region_mesh`, layers
  within `REGION_MESH_SHARE_CM` share), else the nearest root; stacked locks share prims (`lock_owners`,
  `share`) and divide the density. Nearest-root alone left 19/61 Helen fringe locks bare (roots 1-4 mm
  apart), and past the footprints it gave scalp to locks lying elsewhere: 0.8 cm fringe locks owned 8 x 8
  cm, and with roots at the set density 59 % sat over 1 cm from their own mesh, under a neighbour's (by
  mesh: 25 %). Update regions also records whorls (`logic.whorls`: a lock with 2+ other roots within
  `WHORL_RADIUS_CM` 1.5 of its own starts at one; detail `whorl_locks` / `whorl_centres`, read per lock by
  `whorl_tag` into the cache key). The frozen split is read back by position (`nearpoint`), never by prim
  number; it records its rule (detail `region_rule`, `config.REGION_RULE` 3), and a scene split by an older
  rule opens with regions out of date and the reason (`mark_old_regions` in OnLoaded): existing scenes
  need Update regions.
- Note 49 / 30 (the user, 2026-12-04 / 06; branch `claude/grooming-v03-w2b-note49-wip`) replace parts of the rule above:
  the footprint is the root oval (Width x Depth at the root handle turned by the tilt, `logic.root_oval`); skin no
  oval covers goes to the least d / Influence (d in the oval's frame, `oval_distance`; Influence 0 = oval only)
  among the locks of its group whose own mesh lies within `REGION_MESH_OVER_CM` (0.1, the share) of the nearest mesh
  there (the mesh limit); skin none of them can take keeps the rule before (nearest mesh, else nearest root).
  Above Influence 1 (effective, x its mask) a lock passes the mesh limit too, by the same d / Influence (the user's
  pick 1 after the L1-L5 repro, 2026-12-06: from 0.15 to 3 Influence moved nothing around a fringe lock); at 1 and
  below the split is as before to the bit. Past its own mesh it grows by distance (the user's pick, 2026-12-06): only
  within (Influence - 1) x `config.INFLUENCE_BAND_CM` (10 cm, straight line) of its territory, the skin it holds by the
  mesh limit or its root oval (`logic.band_territory`, always measured on the whole scalp: a partial split passes it).
  Without the band it was a step at 1 (bang_03 2,033 at 1, 10,628 at 1.05); with it 2,120 at 1.05, 9,218 at 1.5.
  A local update re-splits, per lock above 1 that changed or shares a changed lock's group, what it owned plus its
  band (`region_candidates(territory=)`). KNOWN, the update's time above 1 (2285d37, Helen bang_03, medians of 5, idle;
  the lock's own value changed / a lock of its group changed): 1: 0.44 s (455 points); 1.5: 0.74 / 0.73 s (10,578);
  2: 0.79 / 0.89 s (13,270); 3: 1.01 / 0.88 s (24,320). Past 0.74-1.0 s only at 3, by 0.01 s. 1.05 and 1.25 not timed.
- The band above 1 is measured along the skin (the user's pick, 2026-12-06): a walk over the fine scalp's prims that
  share a point (`logic.Adjacency`, built by the adapter, `_scalp_adjacency`), from the piece of the territory that holds
  the root oval (`band_geodesic`, the lead's (a)); a prim outside the territory stays the lock's only while a chain of its
  own prims links it to that piece (`_detached`, `_settle`). bang_03's mesh lies over a forehead patch 4.8-12.7 cm from
  its root (269 prims, its own at 1): kept, never grown from. A straight line took prims across the part.
- Below 1 (the user's pick (a), 2026-12-06): the lock competes as at 1, then gives up, from its edge inwards, the prims
  whose depth (distance to the nearest prim it does not own) is at most (1 - Influence) x its deepest prim's depth, never
  its root oval (`_shrink_given`). A band in cm was tried first: Helen's fringe territories are about 1 cm deep, so 10 cm
  emptied them by 0.88. The split at 1 (`stats["first"]`, `_LAST_SPLIT[11]`) is what a local update starts from; then
  only the prims given up are split again. Helen 0 -> 1: bang_03 93 / 169 / 441 / 1,072 / 1,728 / 2,021 / 2,033, base_20
  284 -> 8,829; local update 0.48-0.59 s.
- deform_capture reads its rest hair through `deform_capture_piece` (a constant prim attribute `mx_deform_piece`
  as its Piece Attribute, Pre-Separate off): SideFX's Point Deform cooks its inner attribpromote1 on the Piece
  Attribute even when it is empty and warned "Output attribute name not legal." on every cook. One piece: the same
  capture.
  Max reach (`max_reach_cm`, the user's pick of cm, 2026-12-06; inherited like Influence, default 25): skin farther
  than it from a lock's root, in a straight line, is never that lock's by any rule (oval, weighted, the mesh limit's
  nearest mesh, fallback, every_lock); Influence does not scale it. It never cuts the lock's own root oval
  (`logic.reach_floor` in `_split_parts`: raised to the oval's larger half; pick 3, 2026-12-06). Helen's farthest owned skin was 18.0 cm (lead
  split) / 20.3 cm (mesh-limited), so 25 leaves none bare. It replaced `influence_max` (10 oval sizes), which stays
  as the internal `config.REGION_WEIGHT_OVALS` for the weighted pick only (the lead's call): without it 610 prims left
  the fallback, which shares stacked layers within the share distance while the weighted pick never shares;
  hair_bang_08 lost the 24 prims it shared with hair_bang_20 and its strands sat 0.9 cm lower at 3/10, outside its
  mesh (0.99). Overlap mode is meant to take that over. Without the mesh limit, crown skin went to fringe locks 21 cm away whose roots then crossed
  over to their mesh (lock_dmax 9.4 cm). Regions update by themselves (note 30): `data.mark_stale(why, ids)` on add
  / delete / root move / flip / exclude / root Width or Depth / group move, then `write_data` calls `update_regions`
  in the same undo step: `logic.region_owners_local` splits again only `region_candidates` (old prims of the
  changed locks; with a Max reach now and before, only the skin within it, now and before; else their oval and where
  their mesh is or was near the nearest mesh; every lock's nearest point) and gives the full split's owners (pytest: random trials; hython `t119_w2b/n30_local.py` on Helen: every
  edit equal to a full split). Changed = the named locks plus every lock whose root, oval, group, Influence or
  mesh distances differ from the last split (`_changed_since`: a Width edit higher up reshapes the mesh, which
  the mesh limit reads). `write_data` also marks every lock whose split inputs differ from the data stored on the
  node (`_split_inputs_changed`: Influence, Max reach, any shape edit along the lock, the lead's call 2026-12-06).
  Measure / Measure again name the locks they measured (`_measure_into`, t205, 2026-12-13): a record gives a lock its
  card's root oval and moves its mesh, which `_split_inputs_changed` does not see (the record is stored apart); unnamed,
  the split stayed as before Measure and the next edit anywhere re-split every measured lock (Helen: a 0.5 cm root move
  of hair_base_10 changed all 61 locks' hair, hair_back_01 3564 -> 2484 points). Any new write of `Lock.measured`
  must name its locks the same way.
  The inputs of the last splits live only in memory (`_LAST_SPLIT`, and the last `config.SPLIT_HISTORY` by the frozen
  split's `region_token`, t148): the first edit in a session, after more undos than that, or on another scalp is a full split. Detect is a
  full split.
- Start roots (note 49, 2026-12-06): root_pick lays a lock's start roots (its own roots under floating mesh, the start
  extras) on the whole skin round its root (`pick_skin`: the region, then SCALP_FINE without its detail attributes),
  not only on its region. With the root oval as footprint the region round a cap's root shrank to a third of the old
  disc, and hair_base_16 / 17 placed 280 / 301 of ~2,400 far roots (start_share 0.30 / 0.21); now 49,844 start roots
  against the lead split's 51,038.
- Strands per lock = density x max(its share of the scalp, its own cross-section) (`logic.lock_strands`,
  same rule in the HDA's `region_frame`): fringe locks whose roots converge on one spot still get hair
  matching their mesh. In VEX, type every `prim()` read used in arithmetic (`float a = prim(...)`):
  inside an int expression it returns int and areas of 0.03 cmÂ² became 0.
- Partial cook: each lock's hair is cooked once per state of what it reads and kept in a per-lock
  cache (`grooming_adapter.LockCache`, on `sys` so a module reload keeps it). `lock_keys` (Python SOP,
  hair modes only) digests per lock its spine and resolved settings, its region (`region_keys`, 9 sums
  per lock from PREVIEW), its mesh piece (`surface_keys`), the loop's parms, display mode and preview
  factor; colour and visibility are left out, so they recook nothing. Only locks that grow and miss go
  through the For-Each (`to_cook`); `cache_store` keeps each, `hair_cache` merges every growing lock
  (one copy: 4 M points in ~0.25 s, most of what a hide costs). Earlier states of a lock are kept while
  the node's "Undo cache, GB" lasts (round 3 below; it was the last 2 keys), so undo finds the previous hair. Hairclump, length, frizz run inside the loop on the lock's own
  region (`clump_id` = lock_id x `CLUMP_ID_STRIDE` + its clump): a whole-groom node after the cache
  made every edit pay for 116 k strands again. A capped preview factor snaps to 0.8^k steps (it is in
  every key; cap / total moved with any density edit). Helen hair full: one lock edit 9.5 -> ~1 s,
  hide 9.5 -> 0.3-0.4 s, isolate 0.03 s; a group edit still costs its locks (20 locks ~4.8 s).
- Two outputs (labels in the DialogScript, `config.OUTPUT_LABELS`): 0 **Display**, what the viewport
  draws (hidden / isolated-out locks left out, packed, coloured, ghosts with Alpha, preview density,
  deformed with Shot deform on); 1 **Groom** (`GROOM`), the groom itself whatever the view: every lock
  not excluded, full density, only P + `config.GROOM_ATTRIBS` (width, lock_id, name, group, clump_id,
  id), deformed whenever a matching anim is wired (Shot deform drives only output 0; `groom_use_deform`
  reads `anim_wired`, `capture_flag(groom=True)` captures its locks whenever wired), else at rest; it
  cooks only when read (since round 3 its locks are never captured in the loop: see "Undo cache" below; the
  sentence above about `capture_flag(groom=True)` is how v0.1 did it). Anything downstream (File Cache, SOP Import, a
  ROP, Guide Process) reads output 1; the review (t48 P0-1) found output 0 changing with every hide,
  isolate, focus and Display. Output 1 has its own keys (`groom_keys` = `cook_lock_keys(groom=True)`:
  factor 1, no drag, every lock not excluded) and its own copy of the per-lock loop (`groom_*`,
  `build_hda._copy_loop`: copies whatever the loop section holds and renames paths to its nodes, never
  a `ch("../x")` channel reference: `ch("../strand_smooth")` names the HDA parm, renamed it read 0 and
  the copy's strands came out unsmoothed, kink p95 26 -> 82 deg)
  through the same LockCache: a lock the display shows as full hair has the same key, so both share
  its strands. It cooks only when read: display cooks never touch it, no parm is set during a cook
  (the old publish toggled `cook_all`, now unused and kept hidden for old scenes). Rejected: one loop
  fed by the union of what both outputs miss (Houdini cooks a node once per state, so every display
  edit in preview, or of a hidden lock, would also grow the full hair: +0.3-0.5 s a lock, t50).
  `hair_cache` / `groom_cache` keep their last merge frozen by the locks and keys in it
  (`MERGED_LOCK`): merging that one geometry costs 0.006 s against 0.23 s for 61 locks, so an eye,
  isolate or Display change costs output 1 ~0.03 s. A node wired to output 1 cooks only output 1;
  `node.geometry(1)` from Python cooks output 0 too (tests read through a downstream null). t50 (hython
  Helen, `t50_groom.py`): hide, group eye, isolate, focus + strands, X-ray, all strands, colour by,
  preview, guide, drag preview change no byte of output 1; reading it after them 0-0.05 s, 0 locks
  cooked; after an edit in full display 0.25-0.3 s (the merge, 0 locks), in preview or of a hidden lock
  0.3-0.6 s (1 lock); cold, its own loop cooks all 61 locks in 11 s, equal to the display loop's (ids
  exact, P within 0.08 mm: the per-lock loop itself differs by up to 0.1 mm from one cook to the next,
  so compare copies with a tolerance, never bytes); deformed it equals the previous deform within
  0.5 mm; Deform on, a frame of output 1 costs ~1.1 s (hair full) and a view change ~0.9 s, only when
  something reads it. Display timings unchanged (hide 0.04-0.06 s, select 0.01-0.05 s).
- Hidden locks (the lock's eye, or its group's: `Lock.shown`, the group wins and the lock keeps its own
  state) and locks isolated out are not cooked for display at all; the Groom output (below) cooks
  every lock. Hidden locks keep their region (the provisional split ignores visibility), so hiding never
  changes another lock's strands. Isolate (`set_isolate` / `isolate_ids`) is the hidden `isolate_ids`
  parm, set with undo off and cleared by the HDA's OnLoaded: a temporary view, not restored with the
  scene; isolated locks draw even with their eye off.
- Per lock `root_flip` (root at the piece's other end) and `excluded` (no hair, not published, guide
  and mesh stay) are in the model, kept through re-Detect (matching uses the measured root, SPINES_RAW),
  set by `set_root_flip` / `set_excluded` (one undo step, marks regions stale; Update regions skips excluded
  locks). A flip reverses the spine after `assign_locks` (`spine_flip`); the surface cloud stays on the
  unflipped spine, so `fit_to_lock` reads it at 1 - u and the other thickness side. In the panel: the
  lock row's right-click menu ("Root at the other end", "Leave out of the hair", several locks at once);
  the row says "flipped" / "no hair" in its status column (neutral colour, the name is never shortened)
  and an excluded lock is dimmed.
- Interactive feel (judge it in GUI Houdini, until the viewport has drawn: `tests/t24_feel/t24_gui.py`
  in the sandbox; hython numbers missed all of the below):
  - Display without a shot deform is one packed prim per lock (`hair_packed`, embedding the cached
    frozen strands, coloured per packed prim). The merged 4 M points re-uploaded the whole groom to the
    viewport on every edit and hide. `HAIR` (merged) stays for the display's deform; tests and QC read
    strands from output 1 (`GROOM` / `GROOM_REST`), not from the display.
  - The viewport draws a packed lock as a flat band of one width: Houdini ignores curve width inside
    any packed prim (Pack SOP fragments, packed disk too). The view follows the work, nothing to switch
    or remember (the user: a strands set of its own, kept while the selection moved on, left grey solid
    locks over the one being edited): the selected, drawn locks are their real strands (unpacked, width
    ramp) and the others see-through bands (packed: only packed geometry can be see-through); **X**
    (view bar X-ray) turns the bands into real strands to judge the selection inside the groom, the
    selection still edits; nothing selected, All locks, or a selection that is all that is drawn shows
    the whole groom as strands (`set_strands(node, STRANDS_ALL)`, hidden parm `strand_ids` = "all").
    No cap on how many (a cap of 20 drew hair_base's 21 as bands while hair_bang showed strands). `controller.
    _sync_viewport` sets focus and strands together on every selection change and refresh. Esc leaves
    isolate, then deselects. No strands icon, button, menu or Enter. Their packed prim stays, empty, so
    prim number = place among the packed prims for every lock. t41/t42 (GUI Helen): select 0.04-0.10 s,
    a group of 20 0.16 s, back to the whole groom 0.37 s, an edit 0.5-0.86 s with X-ray, 0.84-1.18 s
    without. Rejected (t29/t30): one geo object per lock, since with dependencies every edit recooks all
    61 (3.2-3.5 s).
  - Focus, not Houdini's selection highlight (the user: the highlight paints the lock over; the others
    should go x-ray): the panel's selection is the hidden parm `focus_ids` (`set_focus`, by lock id,
    undo off, cleared by OnLoaded and when the panel hides). Locks in focus keep their colour, the
    others get `GHOST_TINT` and `GHOST_ALPHA`: a copy per lock inside its packed prim (cached, like the
    colour), `_vex_ghost` on the mesh, guide and unpacked strands. The viewport draws Alpha inside
    packed geometry only (t35: Alpha on unpacked curves or on the packed prim is ignored) and adds it up
    over the thousands of strands in a lock. The user found 0.04-0.12 too see-through (t40): the strength is
    the hidden parm `xray_opacity` (`set_xray_opacity`, undo off, in the ghost copy's cache key), set by the
    panel from the artist's choice (`config.XRAY_LEVELS` Light 0.08 / Medium 0.15 default / Strong 0.25 /
    Solid 0.4, saved in the panel prefs as `xray`). Ghosts in front of
    the lock still cover it (they write depth). set_focus clears this node's viewport selection, so a
    pick in the viewport becomes the panel's selection and focus. A focus change: ~0.01 s, the first
    0.03 s. Only drawn locks take focus (`controller._drawn`): a selection hidden by its eye or outside
    the isolate would ghost every drawn lock, so then nothing is ghosted and the message says why; eyes
    refocus on every refresh. No "editing" word in the tree (the user: the packed / strands icon says more).
  - Loading: every change through the controller (`_run`, `_edit`) runs in `_busy`: the panel's loading
    line ("Cooking: â€¦", a moving bar) is armed for `BUSY_DELAY_MS` (150), and the node is cooked there
    (`adapter.cook_display`), not on the viewport's next draw. Houdini handles Qt events mid-cook, so the
    line shows during a long cook (t37: a group density edit of 4.3 s showed it at 0.17 s) and never
    for a quick one. A first click on a lock makes the ghost copies of the others once (~0.1 s).
  - Undo keeps working with the panel focused: Ctrl+Z / Ctrl+Shift+Z / Ctrl+Y are panel shortcuts that
    call `hou.undos.performUndo` / `performRedo` (`adapter.undo`): Houdini's own hotkeys never see keys
    sent to the panel. `select_locks` (adapters without focus) runs with undo off: Houdini records a
    viewport selection, and Ctrl+Z undid that instead of the edit.
  - The panel's poll runs from Houdini's idle loop (`controller._when_idle`, hdefereval): Houdini
    handles Qt events mid-cook, and the poll asking the viewer for its selection on a node being cooked
    (Anim on, ~1.4 s) failed the cook with "Infinite recursion in evaluation". `needsToCook()` cannot
    tell (always true on this node). `selected_lock_ids` keeps lock_id per prim by `cookCount()`.
  - Selection reads `lock_id` in bulk and builds a range string (`_index_ranges`); one hou.Prim per
    strand (116 k) made each selection and every poll lag.
  - `lock_infos` reads the scalp areas in bulk, and the panel re-reads it only when settings, regions
    or flags change (`_infos_key`: not eyes, displays, order). It cost 2 s, then 0.12 s, on every edit.
    Its per-lock skin and floating skin are kept per node (`_region_areas`, t199 P2: 29 of 43 ms on Helen) by
    what makes those prims with a split (`_region_area_key`: frozen_regions' and SCALP_FINE's cook counts, the
    token, SCALP_FINE's P / topology ids, unit_cm, root_far_cm), never by SCALP_REGIONS' cook (density from SPINES
    recooks it on every edit); no split, nothing kept. The key is read before SCALP_REGIONS cooks, after it and
    after the reads: Houdini handles Qt events mid-cook, so if they differ the prims are read as before and
    nothing is kept. A new input of region_prims' owners, area or owner_dist goes in that key.
  - A slider drag writes each tick with no undo step (`write_data_live`, at most every 120 ms); the
    dragged locks (`set_drag_preview`, hidden parm `preview_ids`, read by `lock_keys`) grow at their
    real strand count with `DRAG_SEGMENTS` points a strand (cache mode "drag", hairgen's segments read
    `drag_seg`): the preview fraction (a tenth) did not show what the density would look like. Past
    `DRAG_STRAND_BUDGET` strands (a group) at `logic.drag_factor` of them (hidden parm `drag_factor`,
    0.8^k steps), and the panel says "showing 1 in N strands". The release puts the pre-drag data back
    without undo and writes the final value: one undo step, full hair once. A tick on one Helen lock
    (3-5 k strands): cook 0.21-0.23 s, a frame 0.29-0.35 s (preview fraction was 0.07-0.09 s).
  - The "popup that flashes on every change" was the panel's own Reset button: a setting row showed it
    before adding it to its layout, so for a moment it was a window of its own, on every rebuild of the
    settings, and it took the mouse from the slider being dragged (`test_rebuilding_the_settings_shows_no_window_of_its_own`).
    It was first blamed on Houdini's cook-interrupt button: a spy on window Show events in GUI Houdini
    found no other window, Anim on included. Show a widget only once it has a parent. `ui._Slider` also
    follows a drag itself (a 15 ms timer reads the cursor and the system's button state,
    `_left_button_down`), so a window popping up mid-drag no longer ends it; the poll skips while a
    slider is down (a rebuild under the mouse ends it).
  - GUI Helen, hair full: select (focus) 0.06-0.13 s, hide / show 0.08 s, a drag tick ~0.3 s, release
    0.35 s, Ctrl+Z 0.03-0.04 s.
- Per-lock Display: `assign_locks` writes `row_display` (the lock's own Display, else its group's, -1 =
  the node's); `lock_shown` turns it into `disp` (lighter while playing) and
  `grows` (only preview and hair grow). `lock_keys` gives each lock its `strand_factor` (preview or
  full; the node's mode is not in the key, so a lock keeps its cache when the node's Display changes).
  The display merges mesh, guide and packed hair (switches `mesh_in_use` / `guide_in_use` skip a branch
  no lock uses: colouring 196 k mesh polygons on every edit doubled the cost). The packed hair carries
  its colour inside (a copy per lock and colour, in the hair cache): the viewport ignores a packed
  prim's Cd and drew the groom white.
- Shot deform: toggle `shot_deform` (panel: the Anim button, shown when an animated hair mesh is wired;
  no undo step). Off is the main mode: the default, and OnLoaded turns it off in the UI only
  (`loaded_resets(hou.isUIAvailable())`: a hython / farm job caching output 1 kept getting the rest groom
  on every frame, t56) (the user groomed a scene
  saved with it on: every lock drawn as strands, focus only dimming, so select looked like strands /
  isolate). GUI tests open scenes as saved (t36), not with the deform forced off. Hidden `anim_wired` / `deform_active`. With it on, every edit deforms all 4 M points
  (~1.2 s), so grooming is done with it off (edits 0.1 s); with it on a drag applies on release. Each lock is captured to the rest hair mesh inside the per-lock loop and cached
  with its strands (`lock_capture`, per-lock `do_capture` in the key) **only while the deform runs**:
  capturing every full-hair lock whenever the anim was wired held ~800 B a point (Helen, anim wired:
  5.8 GB after a cook, 9.5 GB after an All-locks edit; now 2.1 / 2.7 GB, t49). The first Deform on
  regrows the groom once (~12 s, was 1.7 s); frames and the deformed hair are the same (max 0.5 mm off).
  (Since t65 the display captures outside the loop too, as output 1 does: no lock is captured in the loop,
  Deform on regrows nothing, and the deformed hair is kept by its state. See the t65 notes below.)
  The packed display's coloured / see-through copies never carry the capture (`_display_copy`);
  capturing the merged 4 M points cost 3-9 s per hide or show. Only mesh / guide parts are captured at
  display time. Two switches (`use_deform`, `deform_ok`): one hscript if() evaluated both sides and
  unpacked the anim USD on every frame with the deform off. Publish strips `pCaptPts` / `pCaptWeights`.
  Test scenes that keep the anim wired (`T24_ANIM=on|off` in t24) show what artists feel; earlier
  measurements had unwired it and missed all of this.
- GUI timings swing with machine load (the same profile ran 1.6-1.9x slower with other apps at 60 %
  CPU): compare against an action whose code did not change (select) before calling a regression.
- Test scripts reload the suite's HDA with `force_use_assets=True` after loading a scene: a hip names
  the library it was saved with (another session's worktree), and Houdini prefers the newest file.
- Lock ids are never reused (`GroomData.id_high`): frozen regions and old publishes may still name them.
  Detect stores roots unrounded, so an unchanged unnamed mesh re-matches "ok".
- Root end: the root of a ribbon is one END of it, never "every point near the scalp" (that took the
  whole underside of Helen's hair_base caps as root: 20 cm wide roots, strands in a cone, worst lock
  74 mm off its mesh). Two sweeps of distance along the mesh find both ends (`root_seed0` -> `end_a`
  -> `root_end`); the end nearer the scalp is the root, `root_tolerance` widens it to a band. Detect
  stores roots by this rule: a scene detected before it re-matches "unsure"; Detect again.
- Spine and measure (`build_hda.py` `spine_build`): bands by distance along the mesh from the root end,
  not by projection on a straight axis, so bent or folded ribbons still give one
  cross-section per band; per band a 2D principal-axis fit in a parallel-transported frame gives width,
  thickness and twist (a near-round band keeps the previous axis). Lock ids reach the network by the
  root Detect stored (`assign_pieces`), so Detect must run after the hair mesh changes.
- `spine_smooth` blurs the frame's angle by how flat each band is (`lock_flat`, spine_build's anisotropy; v0.3,
  the user 2026-12-06): a round band (under ~0.6) takes its flat neighbours' angle through the long blur, a flat band
  (0.85 up) keeps its own with a light blur (a quarter of the passes). One even long blur spread a real 110 deg mesh
  twist over ~20 spine points and put hair_back_04 / back_20's hair on the mesh's thin axis (lock_outside 0.405 /
  0.383 -> 0.176 / 0.208). The centroid blur is unchanged. Its blurs run in place (no array copy a pass); the node
  still costs ~0.3 ms more (3.55 -> 3.85 ms on helen_v01) and does not cook on a one-lock panel edit.
  The frame is rebuilt with `det_cossin` (+ and * only), not cos() / sin(): VEX's sin() gave a value 1 ulp off for the
  same argument in some single-threaded runs, which changed a publish's bytes (v0.3, 2026-12-06). Transcendental VEX
  functions are not byte-stable run to run; keep them off any value whose bytes a check holds.
- Hair QC also measures roots against density, the skin between locks, the width profile along each lock
  against its mesh, the hair's share at each lock's start, folds, hair turned off its lock and hair outside
  its lock (grooming-check). Decided (the user, 2026-11-13, plan "Root spread"; was the OPEN `root_pull`
  question): `root_pull` (v0.1, 0.85) gathered each lock's roots into its mesh's root cross-section (bases
  20-30x denser than set, scalp between them bare); roots now lie evenly at the set density where a lock's
  mesh lies within reach of the skin, and where it floats higher than `root_far_cm` (0.5, fading over +-50 %)
  they start the lock, so that skin is thin on purpose, as the hand groom v006 does (its density over what the
  regions ask, against the mesh's height over the skin: <0.3 cm 1.7, 0.3-0.5 0.50, 0.5-0.7 0.35, 0.7-0.9
  0.11, over 1.1 cm ~0; t52). Strands that crossed that 1-2.5 cm gap were the spike / fuzz / standing strands
  (hair_base_08 / 11 / 17) and the fringe's fin; even roots under floating caps (9593a15) left outside-the-lock
  0.53, Root to skin alone did not help past the root. The panel's measured cells say "Thin under floating
  mesh" (cm2, falloff-weighted, from `owner_dist` that Update regions records per owner), and the skin check
  leaves that skin out (Helen: 359 cm2, 304 thin, reported apart). Rejected on the way: a fixed share of each
  lock's roots moved to its start (7e33860: 60 % of roots, skin between thin), even roots everywhere (fringe fan
  2.3-3.9x, fin), rising at most 20-30 deg (worse), start extras at 0.63 (+23 % strands, +24 % cook).
  Helen (t53 k1; v006 / v0.1 / now, same skin and split for all): strands 86,338 / 118,380 / 118,705; start
  share worst 0.47 / 0.83 / 0.56 with no start extras (START_TARGET 0.47 = v006 asks none on Helen); outside
  worst 0.97* / 0.25 / 0.27 (back locks' tenth 8, as v0.1); turned 0.78* / 0.05 / 0.08; root clumped 0.32 / 0.75
  / 0.04, spacing 0.51 / 0.12 / 0.84; whorl densest 1 cm disc 18.6 % / 8.1 % / 18.7 % of roots (5,104 / 3,042 /
  7,059 per cm2). *v006 per lock is not measurable (a guide groom: its strands do not follow the cards).
  QC limits carry v006's value and a reason where they are stricter. Cook of the full groom (output 1),
  alternating with v0.1's HAIR (cook_all): median 9.17 vs 8.52 s, +7 % (pairs 0-23 %, a noisy machine).
  Root to skin (`root_skin`, cm, default 3) stays for locks whose mesh root edge floats over `ROOT_GAP_CM`
  (0.3; `root_gap`, the points in the first 3 % of `dist` from the root band nearest the skin): 25 Helen locks
  (hair_base_01/02/04/06-18, upper fringe layers), bent 0.43-1.36 cm, no lock touching the skin moved; Detect
  lists them with the gap in cm.
- Workflow GUI check (t46): drag ticks ~0.43 s (the first 2.5 s), release 0.7 s, undo 0.47 s, Deform
  frames ~1.5 s (first 4.4 s), publish 0.7 s with 118,380 strands and only contract primvars. GUI tests
  cannot play the timeline inside one step (Houdini's playback runs in its own loop): start it in one
  step, read it in the next (t47: frames timed by a playbar callback, cookCount of every inner node,
  perfMon per node; a step that reads the 118 k-prim output mid-play adds a ~0.9 s gap of its own).
- Playback (t47, GUI Helen, 30 fps realtime): with Deform off nothing is time dependent and nothing cooks
  per frame; the whole groom as strands, hair full, plays at the cap (28.5-28.8 fps, one lock selected
  the same). t46's "3.3 fps with Deform off" did not reproduce (the same harness again: 24 fps); it is
  the Deform-on number. Deform on, per frame (Hair preview, 422 k points): the scene's anim input 125 ms
  (`shot_anim_usd` unpacking the whole character 86 ms + a blast 37 ms), `deform` 101 ms, GPU draw
  ~21 ms: 3.7 fps; with the USD Import left packed (the node unpacks only the hair gprims) 6.1 fps;
  While playing Guide 5.4 fps; hair full 1.0 fps (the deform of 4 M points ~0.76 s).
- The first drag tick's 2.5 s did not come back (t47, same scene, lock hair_back_04, same commit; 5 GUI
  runs: t46's order with the hip saved first, a freshly built HDA, two drags a run): first tick 0.32-0.38 s
  (cook 0.19-0.24 s, the same as later ticks; hython 0.25 vs 0.21 s), later ticks 0.17-0.28 s, release
  0.5-0.6 s. What the first tick does add, every drag, is ~0.13 s of viewport draw (strands going from 46 to
  13 points). The 2.5 s was most likely the machine (t46's later ticks were 1.8x slower too): measure a tick
  against select before calling it a regression. A real mouse drag in a GUI test does not cook: the viewport
  cooks on Houdini's own idle loop, which a test's `processEvents` pump never reaches.
- Hair quality is judged by the skill `.claude/skills/grooming-check` (numbers per strand and per lock
  against the approved groom, plus XGen-style shaded viewport shots); run it after any change to the
  network. Medians and averages passed a groom whose every strand had a 150 deg corner and half of
  whose mesh had no hair near it.
- hairgen only scatters roots on the lock's region (no guides); `fit_to_lock` places each strand on the
  lock's own mesh surface. `surface_params` gives every mesh point (along u, across s) and its offset
  from the spine; `SURFACE_CLOUD` keeps the mesh faces at (u x `surface_along_weight`, s, piece x
  `PIECE_GAP`), the underside (dt < 0) another `SHEET_GAP` away: top and underside share (u, s), and one
  lookup for both made strands jump between them (zigzags). `xyzdist` + `primuv` on the faces (not the
  nearest point) gives a continuous offset; top and underside are blended by the strand's t.
  The piece in z replaces a per-lock blast that cost 73 ms a lock.
- Cross-sections are fitted to `measure_samples` (4000) points spread over each lock's faces, not to the
  mesh's own points: a low-res lock (Helen hair_base_03, 254 points) left ~5 points a band, measured
  1.6 cm across a 4 cm cap and its hair came out a narrow twisted ribbon. Lock shape was not the cause.
- Strand shape: spines have 48 points, smoothed along their length (`spine_smooth`, a wrangle:
  Attribute Blur pins every point of an open curve), which also writes the new `tangentu` (Resample's
  is stale after the blur and turned the frame again). The frame is not blurred as vectors: a band's
  principal axis has no sign and is near random on round bands (crown caps turned 145 deg between
  points); it is an angle around the spine from a parallel-transported frame, doubled, unwrapped,
  smoothed, rebuilt. `ps` (across) is stretched per piece to the mesh's real edges, interpolated along
  the lock. Each strand: `fit_root` (per strand: s, t, root, root placement) then `fit_to_lock` (per
  point; writing points from a prim wrangle was 2.5x slower); its offset from the spine gets a median
  of 3 and a blur, and its first fifth is relaxed with a fading weight (`strand_smooth`). Segments:
  at least 32, more on long locks (`strand_segment_cm`); 12 left curled short locks with 80 deg corners.
  Root spread (`root_spread`, a detail wrangle before `fit_root`): roots stay where hairgen scattered
  them (`root_pull` 0); each strand joins its lock at `fit_u0`, the `pu` of its own mesh's nearest point
  to the root (a lock lying over its region takes the strands rooted under it there: sent to the root
  end, Helen's fringe folded 11 %), the joins stretched so the earliest starts at u 0; (s, t) is the
  rank of the root's offset across the lock at u0, inside strips of sqrt(n) sorted by u0 (an even
  spread that keeps neighbours together: a random (s, t) crossed strands; ranking along the region's
  axes mixed along and across on caps). The strand runs u0 -> tip and leaves its root over
  `fit_blend` = max(`root_blend`, `root_converge` x offset / length), at most half.
  Root steps: `region_frame` (detail: frame, footprint, whorl_n, own_n), `region_join` (prim, parallel:
  where the strands of each region prim join, and `root_far`), `region_start` (detail: start_x),
  `root_pick` (detail: picks whorl roots and start extras at random among hairgen's, so the lock's own roots
  stay even; lays out the start roots), `root_place` (prim: `root_at`, raw join `fit_u0`, `rx` / `ry`),
  `root_spread` (detail: stretch and ranks). Start extras (`start_extra`) are strands ON TOP of the lock's
  count, as many as bring its first 3/10 to `start_target` (0.47, v006's worst) x the mesh's share there,
  estimated from the region's joins; on Helen none is needed any more. Own roots keep their
  place: a fixed share of them moved round the root (7e33860) left the skin between locks thin. Roots under
  floating mesh (`region_join` `far_w`: smoothstep of the lock's mesh height over the skin from 0.25 to 0.75 cm
  at `root_far_cm` 0.5, `ROOT_FAR_SOFT` 0.5; a root moves with that chance) start the lock, for every lock,
  and the start-share estimate counts them as full length.
  **Latest join** (setting `join_limit`, the user's decision 2026-11-23, a per-group override like the others): an own
  root whose join would fall past this share of the lock starts the lock too, laid out with the far roots. Default 1
  (off: every lock as v0.1, r1 byte-equal, grooming-check unchanged). It runs in `root_pick` with each root's own
  join, computed as `root_place` will (own piece's nearest `pu` on the mesh as modelled, input 3; inside the footprint
  the spine's nearest place), before the roots are laid out: not in `region_start` / `region_join` (a region prim's
  centre joins elsewhere than its roots: on hair_bang_02 / 03 it moved none of their late roots), not in `root_place`
  (a late root kept in place but joined at the start runs back up the lock, a hairpin). root_spread's stretch leaves
  the join as it is once the lock has a start root, which every root it moves becomes. Why a setting and not a rule:
  the fringe's tuft (hair_bang_19 / 20: 36 % of strands joining 0.4-0.9 along, 0.39 of the lock's length) and the caps
  lying along the scalp (42-46 % late, 0.75-0.86 of their lock) cannot be told apart by length or skin distance
  (t79 report 9.11). Helen's fringe at 0.3: no strand starts past 0.3 on bang_02 / 03 / 19 / 20, other groups
  byte-equal, counts unchanged; their own skin goes 22 % -> 81 % bare (no root within 5 mm) (v006: 97 %), so grooming-check's
  `skin_thin_share` 0.017 -> 0.128 and `lock_skin_thin_worst` 0.031 -> 0.414 fail their limits (0.05, 0.2; at 0.5:
  0.101, 0.341). The limits were not moved: that is the artist's trade on that group (t79 report 9.13).
  grooming-check (3a84bbe) leaves skin owned by a lock with Latest join under 1 out of skin_thin_* and judges it on
  `latest_skin_uncovered` (no hair point within 5 mm, bare at the skin's surface, not what a camera sees; at most
  0.05): fringe at 0.5 0.003 pass, at 0.3 0.077 fail (t79 9.14); hair over the skin further up is not counted (t84).
  Start roots are laid out as one sunflower on a disc round the lock's root at up to
  `START_DENSITY_MAX` (6) x its density, each point moved onto the region (a point off it is dropped, the
  disc grows to at most 3x: grown without bound it reached skin 4 cm away, hair_bang_03, and its strands ran
  back in a hairpin); extras with no place are dropped. Footprint roots join at the spine's nearest point,
  never behind it (sent to u 0, the half of the footprint ahead of the root made small hairpins: the crown
  caps' fuzz in their third tenth, turned 0.36). Joining strands rise over `root_converge` (3) x their
  offset (at 1 they rose straight up to the floating meshes: spike / fuzz, turned 0.2-0.27), starting ones
  over `root_converge_start` (1). A lock starting at a whorl gets `whorl_n` = `whorl_fill`
  (0.3) x density x the cross-section of its first `START_SPAN` (0.3) extra strands on top of its count,
  rooted on a sunflower within `WHORL_DISK_CM` (0.7) of the whorl's centre (`whorl_root`); whorl roots and
  start extras are left out of the root and skin checks, counted apart. With the crown's start extras the
  densest 1 cm disc is 18,111 roots, 5,765 / cm2 (v006 16,035 / 5,104). The crown shot keeps a light patch
  where the caps meet at the whorl; v006's crown shot has the same. Raising the density attribute in the
  footprint did nothing: hairgen's relax evens density out. `root_reach_cm` (0) can bring every far root
  closer. Strand count uses the lock's widest band anywhere (the first quarter gave
  long hair_back ribbons 800 strands: see-through). Scenes keep the parm values they saved
  (`spine_points` 24 in older scenes): revert them to the defaults to get this result.
- Hairclump runs per lock (inside the loop), `clumpid` = `lock_id` going in, so clumps stay in a lock. The lock's clump
  setting drives hairclump's `blend` (per strand `clumpblend`): its tightness alone never switches
  clumping off (tightness 0 still left 27 % of Helen's mesh bare). Default clump 0.2.
  The frozen split lives on the node's hidden geometry parm `regions` (not a stash SOP: inner nodes of a
  locked HDA cannot be set); Python SOPs inside the HDA call `grooming_adapter.cook_assign` / `cook_frozen_regions`.
- hairgen's `skinprim` indexes the per-lock region cut inside the loop, which is also hairclump's skin
  there (`v@rest` added), so no skin lookup is needed.
- Strand display colour is a prim `Cd` looked up on the spines after the cache (116 k prims, not 4 M
  points); the cached strands carry no colour.
- The scalp and rest hair mesh are read at `rest_frame` (timeshift): a USD Import is time dependent even
  for a static file, so the whole groom recooked every frame; now only the shot deform does (0.7 s/frame).
- Inside the HDA every stage is a titled network box, one column each (`_layout_sections`): one
  `layoutChildren` over everything made a knot of crossing wires.
- Helen (sandbox t12/t16/t18): 61/61 locks with hair, 116 k strands, 4 M points, hair check PASS (corner
  p95 26 deg vs 43 for v006, mesh uncovered 6 % vs 3.5 %, every lock at least 0.76 of its mesh's width), full cook 5.3 s, density edit 5 s, shot frame 1 s,
  detect 2.6 s, split 4 s, publish 5 s / 50 MB (47â€“56 s before regions were frozen). GUI checks run Houdini with a startup script on the secondary monitor and grab the panel.
  Quitting Houdini with `hou.exit` from a Qt timer segfaults even in an empty session (fxhoudinimcp
  loaded): not this tool; kill leftover test sessions after a GUI run. `os._exit` in a GUI Houdini crashes as well
  (0xc0000005 in libFUSE.dll + 0x1fb503, `FUSE_RadialRegistry::find`, as the DLLs unload): all three times a script
  did it (t173 2026-12-11, before the drag of the hair existed; t234 twice). End a GUI script with `TerminateProcess`
  on itself (`drag_hair_gui.leave`). A window closed by hand after a drag is not checked yet.
- Anim input (input 2) may be a USD Import left packed (one PackedUSD prim): inside, `unpackusd` to
  gprims as packed prims, keep those whose name / path / last path part is a rest hair mesh prim name
  (`rest_names`; "Hair" alone would take Helen's HairProxy eyebrows), unpack only them to polygons, no
  primvars. Unpacking the whole character cost 0.1-0.3 s a frame; packed per frame on sh020: guide
  0.06 s, mesh 0.10, preview 0.14 (unpacked 0.22 / 0.25 / 0.30). An unpacked input goes through as
  before. The deform runs only when the anim has the rest mesh's point count (`ANIM_HAIR` `deform_ok`,
  else a warning). Point Deform is split: `deform_capture` (mode capture, time independent, once) and
  `deform` (mode deform); hair full is still ~1 s a frame, all of it the deform of 4 M points
  (`maxpt` 100; 32 is 3x faster but moves some points 2.6 cm, so it stays).
- While playing (`play_display`, default Hair preview): during playback with Shot deform on the node
  draws min(Display, While playing) through the hidden `display_eff` expression (every inner reference to
  the mode reads it, the cache key too); the adapter's playbar callback (installed once by OnCreated /
  OnLoaded, UI only) sets the hidden `playing`, undo off, only on nodes whose deform is on
  (`playing_flag`; `set_shot_deform` mid-play follows). With the deform off it changes nothing: playback
  cooks nothing per frame, and switching to preview recooked 24 nodes on Start and on Stop (0.3-0.6 s
  each) and, the first time, regrew every lock's preview (Helen 2.8 s), for no gain. Publish and the
  Groom output never read it.
- Shots: Karma's hair procedural (Generate) does not reproduce clump/frizz, so publishes carry full
  strands and shots Point Deform them (sandbox t02).
- Panel (`ui.py` view, `controller.py` logic): three zones on their own surfaces with a line between (tree
  and bars `PANE`, settings on the window colour); one accent (Publish, selection, drop target), status
  colours only for unsure / new / regions out of date / errors. Sizes go through `ui.Sz`: Houdini's UI scale
  (`hou.ui.scaledSize`) x the panel's own UI size (top bar, `%APPDATA%/MonoFXSuite/grooming_prefs.json`);
  type roles 22/16/16/15/14/13 px at 1. Font sizes Small 0.8 / Medium 0.9 (default: the user's old Small) /
  Large 1.0 / Larger / Largest / Huge, pref `font_size`; an old `ui_size` moves by value (`_UI_SIZE_RENAMED`). Style rules are prefixed `QWidget#GroomingWindow` (Houdini's own
  sheet wins over a bare `QLabel[role]`), and the tree's rows, branches and selection have opaque colours:
  Houdini's style paints item views grey under transparent ones. A setting is one row (name, slider, value,
  source as plain text, Reset only when set at this level); several locks that differ show "mixed"; a
  drag writes once on release (one undo step). Sliders and combos ignore the wheel, so it scrolls the panel.
  Measured values in cm (`adapter.unit_cm(node)` when there, else the node's `unit_cm` parm).
- Panel layout (2026-11-12 redesign): top bar (node, asset, Settings âš™: Font size and X-ray, saved per user; Dock), then a view bar (Display,
  Color by, Deform, Isolate: viewing never sits next to an action that writes), the tree (filter, a Confirm
  all line while locks are new / to check, banner, rows), the settings (title, subtitle with what the
  viewport does with the selection, toggles Strands / Isolate / Hidden / Flip root / Exclude in a `_WrapRow`
  that wraps to the width, measured cells, settings), the action bar (loading, result line that fades
  after `MESSAGE_MS`, Detect locks, Update regions, version, Publish). Nothing selected shows the whole
  groom and the keys. Below `NARROW_PX` (760 x scale) the tree sits above the settings, both bars stack,
  rows go compact and cells two a line; the floating window's minimum is 400 x scale. A width-dependent
  widget wraps itself on resize (`_WrapRow`): building to a measured width failed, the layout had not
  given the column its new width yet. The eye is painted by `_IconDelegate` (`ROLE_ICON`) and always shows:
  drawing it only on hover hid the control used most (the user asked why it vanished). The first Detect marks no lock "new" (every row would say it).
- Inheritance in the panel: the defaults level is the tree's root group **All locks** (`ALL_LOCKS`), the
  groups sit inside it (the data still keeps `defaults` apart; only the view nests). A setting's source
  column names the level an inherited value comes from: the group by its name, All locks, or "tool
  default" (`model.BUILTIN_DEFAULTS`). On All locks or a group a last column says whether the levels
  below follow ("all follow") or how many set their own ("2 set own", tooltip names them; narrow: "â†“2"),
  and an edit there says who keeps their own value (`controller._below`).
- Everything the artist reads is English (panel, status bar, node warnings, undo labels, publish notes); the
  user found Vietnamese mixed in. Regions out of date say why: `GroomData.mark_stale(why)` keeps the last
  `STALE_WHY_KEPT` reasons (Detect locks, a root flipped, excluded, locks moved to another group), shown in
  the Update regions tooltip and the overview; Update regions clears them. "new" shows only while there are
  missing locks whose settings could go to it; Detect with none missing marks nothing new.
- The measured cells add what the geometry holds (`adapter.geo_stats`, intrinsics of the per-lock cache,
  under 5 ms for the whole groom): real strand count (replacing the estimate; "(preview)" in preview
  display), points, points a strand, and the attribute names by class under the cells.
- The per-lock loop drops what only it needs (`config.LOOP_ONLY_ATTRIBS`: tightness, clumpblend, fit_*,
  length_mult, frizz, clumpid, skinprim / skinprimuv, which index the loop's region cut) in `lock_clean`
  before the cache: the cache, display and deform carry P, width, lock_id, name, group, clump_id, id (+ the
  deform capture); `tightness` alone was 4 M floats on Helen. Publish writes `GROOM_REST` (output 1 at
  rest: contract attributes only, every lock not excluded, whatever the view); `publish_clean` drops the capture.
- From the review (t48), done here: Detect checks the scalp's size in cm against a head
  (`config.SCALP_SIZE_CM`, catches a wrong `unit_cm`), its uv and the object's transform
  (`adapter.preflight`, warnings on the result line) and, while no split exists, splits regions in the same
  undo step (the first "regions out of date" only taught a click). Publish refuses pieces Detect has not
  matched (they grow nothing) and warns, with the second-click rule, about locks to check, new locks while
  some are missing, regions out of date, hidden / isolated locks (`_publish_risks`). **F** frames the
  locks being edited, or the whole groom (`adapter.frame_locks`; Houdini's own F frames its selection,
  which focus clears; an empty `hou.BoundingBox()` already holds the origin). One undo prefix,
  "MONO Grooming: ", for the HDA's buttons and the panel's edits; the HDA's labels match the panel's
  (Hair, Guides, Color by, Detect locks). The overview lists every key and gesture (`SHORTCUTS`).
- Names as Houdini uses them (checked against SideFX's Hair Generate / Hair Clump pages): Thickness and
  `width` are one strand's, so the lock's cross-section is "Lock width" / "Lock thickness" (settings and
  measured); the scalp is "skin" (Skin area); Clump drives Hair Clump's Blend (tooltip); Guides; Hair /
  Hair preview (10%); Color (US spelling); Deform, not "Anim" with a play icon (it read as playback);
  Update regions (pairs with "Regions out of date"), Detect locks, Pack all, Flip root, Exclude from hair,
  check match (the data keeps "unsure"), Missing locks (data: orphans). Twist is shown in degrees
  (`SETTING_SCALE`, stored in radians) like the measured twist. Data keys never changed.
- The eye: its shape says what the viewport draws (open = drawn, crossed = not drawn), its tone says why
  (normal = the row's own eye, faint `FAINT` = its group or isolate decided, accent = drawn because
  isolated); a click always toggles the row's own eye and the tooltip says it. Before, a lock under a
  hidden group showed an open eye and an isolated lock with its eye off a crossed one, while the viewport
  did the opposite. Alt+click on an eye shows only those rows and hides every other lock and group
  (`controller.solo_visible`, eye states, one undo step); again on the same rows puts every eye back as it
  was before (`_solo_before`, kept while the eyes are still what the solo set; locks hidden before stay
  hidden: the user found the first version showing them all). The isolate button turns its icon accent when on, not only its background; menu
  actions never use the check icon (it reads as a ticked option): Confirm match is `badge-check`.
- A hidden group dims its row and its locks ("hidden by group"; their own eye kept). Isolate (I, Esc) is
  `adapter.set_isolate(node, ids | None)` / `isolate_ids(node)`: a view state, never in `groom_data`.
  I on other locks while isolated isolates them at once; I on the same locks shows everything.
  Drag and drop: the controller's `plan_drop` decides on every mouse move (refusals say why: Defaults,
  onto itself, group into group, locks with a group); Qt never moves items, the drop is one write.
  Tree order = order of `GroomData.groups` / `.locks` (`move_locks`, `move_group`). Locks moved to another
  group keep their overrides; the message lists values that now come from the new group, and regions
  are marked out of date. Publish with hidden locks or while isolated: the first click only warns next to
  the button (names, count), a second click with the same locks hidden publishes everything.
- Names follow the department: `grooming` (`04_grooming/publish/vNNN/char_<name>_grooming_publish.usd`,
  tool data in `vNNN/_grooming/`). Publish version defaults to the scene's `_vNNN` and never overwrites.
- Publish writes nothing half done (`logic.StagedFiles`): the USD (the inner `PUBLISH_USD` exports to
  the temp name through `publish_path`), `grooming_data.json` and `publish.json` go to
  `<name>.<token>.tmp<ext>` next to their final names (same folder: the rename never crosses a disk; the
  extension kept: USD picks the format by it), then `commit` renames them with `os.replace`, the USD
  last, so a USD on disk always has its records; a final name that appeared meanwhile is refused, not
  overwritten. On any failure `abort` removes this publish's own temp files by name (never a glob:
  another publish may be writing beside it), what it had already renamed, and the folders it made while
  empty; earlier versions are not touched. JSON is fsynced so a full disk fails before the rename.
  `logic.publish_error` names what the artist can fix (disk full, folder not writable, already
  published, a file where a folder should be); the panel shows it on the message line and proposes the
  next free version again. hython t54 (`sandbox/.../t54_publish/`): ok, same version, disk full on the
  2nd rename, failure after the USD export, no permission, no `_vNNN` in the scene, file in the way: no
  temp file left, the renamed USD reads back with every strand (118,622 on Helen).
- Shot check t56 (sh020 / sh025, sandbox `tests/t56_shot/`): the deform follows the anim (strands p95
  0.54 cm off the animated mesh, as at rest, while it moves 76-195 cm); output 1 1.1 s a frame, output 0
  +0.9 s, first frame after Deform on 12 s. A warning inside the locked HDA (ANIM_HAIR's point-count
  check) never reaches `node.warnings()`, even on the cook chain: say it in the panel
  (`deform_problem`, shown by Deform on), not only in VEX. v0.1 has no shot cache: a stock File Cache on
  output 1, Deform on. `qc_capture.py` with `QC_FRAMES=0,60,120` keeps the anim and shoots
  `shot_<view>_f<frame>` and the animated mesh beside it.
- Output 1 deforms whenever a matching anim is wired (t56b): with the display at rest a lock edit cooks
  no deform node (output 1 is not read), and a File Cache on output 1 caches deformed with Shot deform off.
- v0.2a mask spike (t57, sandbox `tests/t57_mask_spike/`; decisions and numbers in the v0.2 plan):
  - Painting is our own Python viewer state: it reads `SCALP_FINE`, keeps the stroke in numpy, writes the
    HDA node's parms once on release (one undo step). Nothing cooks while the button is down, so the brush
    runs at the redraw rate (1.4-1.9 ms a dab on 24.5 k points) whatever the hair costs. Attribute Paint on
    an editable inner node works in a locked HDA, but cooks the groom below it on every dab (1.4 a second).
  - A state entered by name (`setCurrentState`) gets `onGenerate`, not `onEnter`, and no node in kwargs.
    Selecting the node afterwards (`setCurrent`) makes Houdini enter the node's own state on its next
    event loop and drops ours silently: `currentState()` still said ours right after the call.
  - `hou.SimpleDrawable.setGeometry` with the same `hou.Geometry` object does not re-read `Cd`: hand it a
    copy (`hou.Geometry(geo)`, 0.5 ms). `hou.GeometryDrawable` Face draws flat, no `Cd`. Drawables are in
    flipbook shots.
  - GUI tests can paint without the user's cursor: `QApplication.sendEvent` of QMouseEvents to the
    widget under the viewport (`RE_WindowDrawable`), one a timer tick (Houdini merges several moves sent
    in one tick; `postEvent`, QTest and Win32 messages did not reach the state). Real input
    (`SetCursorPos`) fights the user's own mouse.
  - hairgen's scatter follows the point `density` attribute, hard edges and soft ones (count x2.0 where
    painted 2, 0 where painted 0, spacing 0.86-1.04, clumped 0): masks need no scatter of our own. What
    does not follow it by itself: the start disc (`root_pick`) and whorl roots, which are placed by us.
  - Every parm of the node is in each lock's key unless listed in `_KEY_SKIP_PARMS`: a new storage parm
    must go there, or its first write regrows the groom.
  - `node.parm(data_parm).set(hou.Geometry)` undoes and redoes exactly and is saved with the hip; a spare
    parm can be added to a locked HDA node.
  - A scene keeps its saved parms: `t17_check/char_Helen_grooming_v007.hiplc` still has `root_pull` 0.85
    and Shot deform on (hython does not reset it), which bunches every root and deforms output 1; make a
    scene with the current defaults first (`t57_make.py`). Output 1 is deformed while an anim is wired:
    read roots from `GROOM_REST`.
- v0.2a density masks, the core (t58, sandbox `tests/t58_mask_core/`; what was decided is in the v0.2 plan,
  the acceptance scripts are `tests/houdini/grooming/accept_v02a.py` (hython) and `accept_v02a_gui.py`):
  - Code: `apps/houdini/grooming_masks.py` (storage, `cook_mask_read`, `ScalpBrush`, `PaintSession`, the layer
    functions; the adapter re-exports them) and `apps/houdini/grooming_paint_state.py` (the viewer state). The
    panel is not built yet: it calls `mask_*`, `paint_enter` / `paint_exit`, `set_brush` and sets `HOOKS`.
  - There is no `attribwrangle` SOP verb (it is an HDA), but the `attribvop` verb runs a VEX snippet on a
    `hou.Geometry` (`setParms({"bindclass": 0, "vexsrc": 3, "vexsnippet": code})`; vexsrc 0-2 fail to compile, VEX
    strings in double quotes; the first compile in a session ~0.08 s): `grooming_adapter.set_point_arrays` (t160).
    `attribpromote`, `normal`, `attribtransfer` have verbs. Topology in bulk: a point and a prim number
    attribute promoted to vertices and read with `vertexIntAttribValuesAsString` (`_vertex_tables`); one hou
    call per vertex of the fine scalp is over a second.
  - A node outside a locked HDA cannot be wired to a node inside it (`setInput` fails): tests read
    `GROOM_REST` through an Object Merge.
  - `mask_read` is in line and cooks on every edit, so what depends only on the split is kept per node by a
    digest of it (`_region_tables`), and the mask's mean per prim is numpy's: looked up per owner and point
    in PREVIEW's VEX it cost 45 ms an edit and took the undo of a stroke to 0.09 s (now 0.04-0.08 s).
  - "No layer = v0.1" holds because `mask_read` adds nothing then and the automatic groom's nodes never read
    a layer; a lock whose skin no layer covers (keep all 1) gets no `mask_set` and no digest, so an empty
    layer regrows nothing, and the layer nodes of the loop sit behind switches on `mask_set`.
  - A scalp attribute named `mask_keep_<n>` of the user's cannot leak in: a lock without a set never reads
    it, and with one `mask_read` has just written it.
  - The state: entered by name it gets `onGenerate`; Houdini goes to the node's own state
    (`mono::grooming::0.1`) when the node is selected again, and the state comes back by itself while Paint
    is on (`_came_back`); a tool the artist picks (`USER_STATES`: select, view ...) ends Paint. Undo while
    painting: a `ParmTupleChanged` callback on the node reloads the brush's data. `ui_event.ray()` is in
    world space: the state moves it into the object's space.
  - GUI test of the brush: a stroke's release is handled after the tick that sent it (it stores and cooks),
    so wait for the state's stroke count, not a fixed time. Screen positions of points on the skin: fit
    global pixels to `viewport.mapToScreen` from a few test moves (no guess about toolbars or pixel ratio).
    Esc reaches the state as a QKeyEvent sent to the viewport widget after `setFocus()`.
  - Helen's scalp has a band of sliver polygons by the ears (half the fine scalp's prims on 1.7 cm2): pick
    test patches away from prims under 0.001 cm2, and never snap a path to the nearest scalp point.
  - Full-cook timing in one process: drop the node's LockCache and force `groom_keys` (forcing `GROOM_REST`
    alone cooks nothing: 0.0 s). Single cold cooks swing 9.5-13.4 s on this machine: compare medians of 5.
  - After the user's own try (2026-11-13): a factor colour does not show the density. `set_brush(view=)`
    (`density` / `layer`, Painter's "result or one mask alone"; the factor view went with the factors) and `set_brush(roots=True)` (a dot
    a root of the full groom, `grooming_masks.display_roots`; in Guides display on the bare skin) are in the
    state; the base row and Alt+click are the panel's. A `hou.GeometryDrawable` of type Point with
    `params={"radius", "style": hou.drawableGeometryPointStyle.LinearCircle}` draws 119 k dots fine.
    Tool changes made by our code run inside `hou.undos.disabler()`: Houdini records them as "Change
    selection", which sat between strokes in the undo stack. `set_display` still records its own step.
    A GUI test finds the viewport widget inside Houdini's own window (`mw.childAt`): `QApplication.widgetAt`
    is None when another window (the user's Houdini) lies over it.
  - Layer model, FINAL (the user, 2026-11-15; plan "What" and "The layer model"; built in t63 on round 3's
    network. It replaces t62's ONE 0..1 mask x the lock's own Density, commit 2b45a21, where no layer could be
    denser than the automatic groom and black meant "no hair"): DENSITY LAYERS over the automatic groom, each
    with its own number D (strands / cm2), opacity, eye, owner (`scope`: all locks / a group / a lock) and its
    own mask: paint and fill layers, values 0..1, six blend modes (`config.MASK_MODES`), blended from BLACK
    (`logic.mask_stack`). density = below + (D - below) x mask x opacity; density layers stack as Normal only,
    all-locks layers first, then the lock's group's, then the lock's, inside one owner in the list's order
    (`logic.density_order`). Black in a mask = the layer does not apply there (the density below shows); no hair
    = D 0 painted white; D may be over the lock's own Density. The automatic groom is the base layer, stored as
    the first row (`kind` "base", id `config.MASK_BASE_ID` -1, `model.base_layer()`): never deleted, moved or
    edited (`mask_remove` / `mask_move` / `mask_set` raise ValueError). No folders (plan, "What" 7). One list,
    `groom_data.masks`, in one order (`model._normalize`): the base, then each density layer followed by its
    mask layers (`MaskLayer.parent`); `GroomData.density_layers()`, `.mask_layers(id)`. A paint layer holds per
    point `mask_<id>_v` and `mask_<id>_a` as before (erase takes coverage away, never paints black); a fill
    layer one `value`. Quick picks are densities, `config.MASK_DENSITY_PICKS` 0 / 75 / 150 / 300.
    `groom_data` schema 6; schemas 2 to 5 open (`model._density_layers`: a "= D" layer under a mask becomes a
    density layer whose paint layer keeps the old id; the 0..1 layers of one owner become the mask of one
    density layer of the owner's Density; folders fold into their layers; a factor over 1 is dropped), named
    by `model.dropped_masks` / `converted_masks`, OnLoaded's status line and `mask_dropped`.
  - What "= D" means on skin several locks share (`grooming_masks.layer_divisor`, `logic.owners_sharing`;
    measured, t63 `o2`): D is what the locks the layer is owned for give there TOGETHER. All locks: every owner
    of the prim (D / owners each). A group: its locks on that prim. One lock: that lock alone, on every prim it
    owns, whole (0.998 / 1.051 / 1.022 / 1.027 of 120 on its own skin (it would read 4.215-4.667 x if the 120 were shared by the 4.223-4.441 owners of that skin) on the most stacked skin; the other locks' roots unchanged).
  - The rule in numbers (`logic.density_over`, `density_compose`, `layer_density`): the bottom is the automatic
    ROOTS, not a number, so the stack carries (keep, add) per point: keep = the product of (1 - mask x opacity)
    over the layers that reach the lock (the share of its automatic roots left), add = the layers' own density
    in strands / cm2 (add x (1 - e) + D x e), density = automatic x keep + add. `mask_read` writes per scope set
    (`logic.mask_scope_sets`: the ordered density layers reaching a lock) the POINT attribute `mask_keep_<k>` and
    the VERTEX attribute `mask_add_<k>`: add is one lock's part, each layer's D divided per PRIM by the owners
    it is shared by, and a point of the scalp belongs to prims with different owner lists. `mask_add_n` = the
    sum over the lock's prims of (mean of its corners' add) x area. `MaskData.weights` gives keep and each
    layer's weight (its e x the (1 - e) of the layers over it).
  - How the network does it (t62; why: the plan's "Why two sets of roots"): the automatic roots are grown
    by v0.1's own nodes and each stays while its threshold `thin_u` < keep where it ends up (`mask_thin`, by
    `root_at`); the layers' roots come from a second scatter (`hairgen_layers` on `mask_skin`: `mask_add_<k>`
    read per vertex on unshared points, strands / cm2, `mask_add_n` roots) merged in before `root_place`. Never
    multiply hairgen's density attribute by a mask again: it could not thin relocated roots (whorl, lock
    starts), and a forced count re-placed every root for a mask of 0.03.
  - Even thinning (`thin_order`, a detail wrangle after `root_pick`, cached with the automatic roots, so a
    stroke never pays it; plan "Even thinning"): `thin_u` per automatic root. Start roots and scattered roots
    are each ordered by PAIRING (nearest unpaired root; one of the pair to the first half, the one farther
    from the roots already there; each half paired again, `THIN_ORDER_BITS` 10 times; the halves are thin_u's
    binary digits), so a share is kept locally and per lock. Roots sorted along a Z-order curve, a partner
    looked for among the next `THIN_ORDER_WINDOW` 10 (all of them in a half of `THIN_ORDER_EXACT` 64 or
    fewer). A start grid of `THIN_ORDER_SMALL` 400 roots or fewer: farthest-point order. Whorl roots: the
    bit-reversed sunflower number. `mask_apart` (after `mask_thin`) moves a layer root off a kept automatic
    root (`MASK_APART` 0.45 of the spacing asked there, up to 6 moves, on the skin; it changes `root_at` only).
    Its nearest automatic root comes from a point lookup (`apart_cloud`, group `auto_at`): a VEX loop of every
    layer root against every automatic one took a 3-lock stroke from 0.4 to 0.72 s (limit 0.7).
    What failed on the way, do not retry: a random number (start grids left in bunches, clumped 0.014 ->
    0.616); the root's `id` in hairgen's scatter (it numbers patch by patch: a keep of 0.5 left 0.35 to 1.85 of
    the roots); a golden-ratio step of the sunflower index (that IS the angle); a dither of the position
    through R2 (stripes), and on whole cells (+0.06 to +0.10 at 0.25); a farthest-point order of everything
    (even in space, not a share: the rim first; inside a large start grid 0.8, stacked skin 1.17, floating
    mesh 0.56, also with distances in the roots' own spacing); pairing every root against every other (+13 s
    cold; VEX array loops run ~40-100 ns a step, keep n x n under a few million); pairs taken in turn instead
    of by distance to the first half (a 163-root start grid at a quarter: +0.15 to +0.19). VEX has no shift
    operators (`r = r * 2 + k % 2; k /= 2`). Cold cook 6.8 -> ~10 s.
  - A few v0.1 start roots float off the skin (hair_base_20: 1 of 7,172 strands starts 0.24 cm up); the mask
    judges a root where it lands on its lock's region, so such a strand can stay over skin painted black
    when that landing is the patch's rim. (By the distance to the SURFACE no root of the groom is over
    0.002 cm off the skin: the "0.24 cm up" was the distance to the nearest prim CENTRE on a large prim. The
    acceptance counts every root since t65.)
  - Measured (t62 `accept.json`, Helen, discs of 1.3 cm, 8 kinds of skin, all locks together and each lock on
    its own skin): see `report.md` there. Shared points (the lock's share averaged at a point) gave 1.08-1.10
    on the top of the head: hence `mask_split` (Facet, unique points).
  - Evenness under a layer is judged per lock on the lock's OWN skin in the patch (`accept_lib.lock_even`):
    a lock holding a strip of a painted patch has all its roots on that strip, which reads as "clumped"
    against the whole patch's area (t61's hair_base_21 0.756). All locks together on stacked skin are near a
    random pattern (0.15-0.29), as the automatic groom is there (0.17-0.43).
  - `lock_infos` under layers: `strands` = `auto_strands` x `keep_share` + `layer_strands` (whorl roots apart,
    as before). `layer_strands` is the network's own count (the layers' density over its skin, `mask_add_of`); `keep_share` follows the network's steps on the
    region's prims (`grooming_masks.lock_layer_counts`: scatter by area / share, `far_w` from `owner_dist`
    moved to root_pick's disc, kept by the keep where it lands). `mask_share` = strands / auto_strands.
  - The density view counts real roots: `display_roots` reads the per-lock cache (the display's full hair,
    else output 1's), `root_density` sums roots and skin area in the same 3 x 3 x 3 boxes of 0.5 cm cells
    (right on curved skin, edges and Helen's sliver band; it adds up to the strand count within 1 %).
    Entering Paint counts as choosing the view (v0.3 W2B, note 34: `reroot(cook=True)` for the density / roots
    views; before, entering showed the last count until the view was clicked again). While the
    button is down the view shows the counted density x factor now / factor then.
  - The acceptance (`accept_v02a.py`, rewritten in t63 for density layers): s* stroke speed, u* undo chains and the
    cache's memory, d* a layer of D painted white, black and the eraser, a tiny mask, grey masks and opacity, a soft
    edge; o* owner order and what D means for one lock; b* the mask's blend modes and Multiply as the top layer; m*
    compose and fill layers; r* no layer = v0.1; q* QC after painting (two-sided: `qc_tamper.py --drop 0.3` and
    `-0.3`); p* persistence, publish, a missing lock, schemas 3 / 4 / 5. Every density check grades all locks
    together AND each lock on its own skin in the patch (`_grade`, expectation from `_want`, written apart from the
    tool's code). Run timing checks with no other Houdini cooking: with two GUI
    sessions open and pytest running, stroke cooks were 1.5x slower and one missed its limit.
  - Timing checks are absolute limits: with Blender and Resolve running the whole machine was 1.45x slower
    (v0.1's own full cook 14.4 s instead of 9.7) and `dw3_stroke_speed` missed one stroke. Time v0.1 right
    before (`--time-only`) and read stroke limits only from a quiet run.
- Undo cache by memory, and output 1's capture apart from the hair (round 3, t62; the user's decision 2):
  - `LockCache` holds states while memory lasts, not a count of 2: per node a limit (parm `undo_cache_gb`,
    "Undo cache, GB", default 2, in `_KEY_SKIP_PARMS`, read by `lock_keys` every cook), each entry sized by its
    geometry's `memoryusage` intrinsic, the states used longest ago dropped when a store goes over. Never
    dropped: the key used last in each (node, lock, mode) slot and everything touched since the node's keys
    last cooked (`begin`; `has` counts as a touch, so what `lock_keys` saw is there when `hair_cache` merges).
    `undo_cache_usage(node)` gives the panel bytes / live / undo / limit / dropped / capture_bytes.
  - `put` is a cook of a lock's hair by the loop (`cache_store`) and nothing else; copies made from cached
    hair go through `put_derived` (the display's coloured copy, the whole merges, output 1's captures), so a
    test wrapping `put` counts hair grown. The display's coloured / ghost copies of earlier states are not
    kept (`keep_only`): by `memoryusage` they are as large as the hair and halved what the limit held, and
    making one again costs ~1 ms a lock (Houdini shares the attribute data of a copy: 6-11 MB real for a
    78 MB geometry, t62 `cow.py`, which the intrinsic does not show; the count stays the careful one).
  - Output 1 with an anim wired no longer captures inside the per-lock loop (`capture_flag(groom=True)` is
    0): `groom_keys` gives the same keys as the display's full hair, so GROOM_REST, publish and the density
    view read the display's strands (GROOM_REST after a display cook: 13.6 s in v0.1, 0.34 s now). The
    capture the deform needs is a second loop after `groom_cache` (`groom_capture_keys` -> `groom_capture_load`
    (the lock's cached strands, contract attributes) -> `groom_capture_lock` (Point Deform, capture) ->
    `groom_capture_store` -> `groom_capture_all`), cooked only when the deformed output is read. Why: captured
    strands are 800 B a point (Helen 3.3 GB for one state of the groom, 400 MB for one stroke over 6 locks),
    so no limit could hold undo states of them, and they pushed the hair's own states out. One capture a
    lock is kept, outside the limit's count (size 0, reported as `capture_bytes`); an undo with the deformed
    output read captures its locks again from cached strands (5 locks: counted apart, no hair regrown).
    The deformed output is point for point v0.1's (frames 0 / 24 / 48, max difference 0.0 cm); its first
    read after a display cook 4.5 s (v0.1 ~15 s), a frame 1.2 s as before.
  - Point Deform is an HDA of wrangles: it has no SOP verb (`nodeVerb("pointdeform")` is None), hence a
    loop of nodes for the capture, not a Python verb call. A node copied by `_copy_loop` takes the prefix
    `groom_`: a new node named `groom_captured` collided with the copy of the loop's `captured` switch.
  - Numbers (Helen, hython, anim wired, limit 2 GB, t62 `undo*/`): live 520 MB (hair 124, coloured copies
    126, the display's and output 1's merges 270); a stroke over 5 locks of ordinary skin holds 26 MB (a
    limit of 2 GB: ~58 such strokes), a whorl stroke over 26-35 locks 55 MB (~28 strokes). 30 strokes then
    30 undos and 30 redos on ordinary skin: 0 locks cooked for the display and for GROOM_REST, undo + display
    cook 0.025-0.071 s, redo 0.028-0.083 s, peak 1.27 GB. Whorl: the first 28 undos 0.04-0.07 s with 0 locks,
    the last 2 regrow (the cache was full: 190 states dropped), still the right hair. Limit 0.3 GB (under the
    live set): every undo regrows its locks (1.0-1.2 s for 5), every state still equal to the stroke's.
  - `PREVIEW` no longer sums `region_keys` on every stroke (new wrangle `region_keys` on the split before
    `mask_read`): 20 of its 26 ms, paid by every stroke and every undo.
- Stroke speed (round 3, t62 `speed*/`; limit 0.2 s a lock recooked + 0.1 s, unchanged). Profile a stroke
  with `hou.perfMon.startProfile(name, hou.PerfMonRecordOptions(cook_stats=True, ...all else False))` and
  read the CSV's self times and the per-node min / max over the loop's passes:
  - `fit_to_lock` cost ~75 ms a lock WHATEVER the lock's size (min 74, max 82 over locks 5x apart in
    strands): its two `xyzdist` lookups search SURFACE_CLOUD, every lock's mesh in one geometry, and VEX
    builds that search structure again in each pass of the for-each (naming the cloud by `op:` path changed
    nothing). Now each lock gets only its own piece: `surface_pack` (Pack by `piece_name`, one packed
    fragment a piece, once per mesh) -> in the loop `piece_pick` (Blast on 61 packed prims) -> `piece_cloud`
    (Unpack: costs the piece's faces). A Blast of the whole cloud per lock is the 73 ms the notes above
    warn about; 61 Blast verbs up front took the cold cook from 11 to 15 s. Strokes 30-40 % faster, the
    cold cook 10.9 -> 7.6 s.
  - CONTRACT NOTE: the per-piece lookup does not give v0.1's hair bit for bit. Same roots, same strand
    count per lock, but the nearest-face search answers within its own noise (flattened mesh with folds,
    z = piece x 100 in float): Helen without layers, 45 % of strand points differ, half of them under
    0.008 mm, 1 % over 1 mm, at most 4 mm. grooming-check: 27/27 pass, 19 numbers equal t55's to the last
    digit, 8 move by 5e-5 to 1 % (kink p95 32.9566 -> 32.9534, uncovered 0.0699 -> 0.0701, lock uncovered
    worst 0.1314 -> 0.1327, tip width off 0.4412 -> 0.44 ...; t62 `qc/nolayer_piece`). The node's toggle
    "Fit lookup per lock" (`lookup_per_piece`, on by default, in every lock's key) switches back to the whole
    cloud (`fit_cloud`): then the groom is v0.1's within v0.1's own run-to-run difference. v0.1 is NOT
    byte-identical from run to run (t68, 10 runs each: on a groom v0.1 made and saved up to 0.0024 cm, 5 of 10
    identical; on Helen as v0.1 saved it up to 0.0123 cm, no two runs identical), and this build with the toggle
    off lies within that spread; the acceptance's tolerances are 0.003 / 0.015 cm, counts per lock equal. The default (on for a new node,
    off for an old scene) is the user's decision: "B4" below and the plan.
  - The lock's automatic roots (hairgen's scatter + `root_pick`, 8-16 % of a lock's cook; `root_pick` is a
    single-threaded detail wrangle) are kept per lock under its key without layers (`auto_key`,
    `auto_store` / `auto_load` / `auto_roots`, LockCache slot "auto:" + mode, one state a lock): a stroke
    lays out no automatic root again. Stored on every cook of a lock, so a first stroke finds them.
  - `fit_mid` is folded into `strand_smooth`, which now leaves its result as one array (`smooth_p`) for a
    point wrangle (`strand_smooth_apply`): a trivial point wrangle costs ~10 ms a lock in the loop, and a
    `setpointattrib` per point from a prim wrangle is applied one by one. `length_frizz` returns at once
    when there is nothing to cut or frizz (it wrote every point back unchanged, 4 %).
  - Helen, 8 places x 3 strokes on "= 120" (radius 0.8 cm): 3 locks 0.29-0.43 s (limit 0.7), 6 locks
    0.66-0.85 s (1.3), 19-20 locks 1.07-1.13 s (3.9-4.1), the whorl 24-35 locks 1.43-2.33 s (4.9-7.1).
    Before (same build, whole-cloud lookup, no root cache): 0.56-0.73 / 1.03-1.52 / 2.06-2.21 / 2.81-4.70 s.
  - Timings on this machine swing 10-15 % from run to run even when idle: grade speed on the worst of
    several runs, never on one.
- t65, the t64 check's bugs (sandbox `tests/t65_density_fix/`, `report.md`; the plan has the decisions):
  - Older files (B2): the 0..1 layers of schema 2 / 3 / 5 become `legacy` density layers ("Older build N",
    `MaskLayer.legacy`): their mask layers blend by that build's rule (`logic.legacy_mask` -> (keep, add); the
    layer gives keep x keep' and add x keep' + D x add' over what is below, `MaskData.parts_of` / `weights`).
    A plain density layer is the same thing with (1 - mask, mask). Do not turn them into plain layers again:
    that lost every thinning (a mask starting black makes Multiply and Min do nothing) and black = no hair.
    Compare an older file against the suite that wrote it (t64 `old_suites/`): t62's `layers.hiplc` gives
    114,377 strands with both, lock for lock. The t64 report's "116,844" was a run that did not read the
    file's paint; rerun with the same script and suite it gives 114,377.
  - Black over white (B3): the points the t64 check found left white lie OUTSIDE every black dab (0.36-0.39 cm
    from the nearest dab centre, radius 0.3): an offset disc of the same size does not cover the first one;
    the brush's reach is not at fault. What was wrong: `logic.mask_dab` moved a painted value by the weight
    alone, so a soft stroke painted again in black with the same brush left (1 - w) x w of the white along its
    rim. It now moves by weight / coverage (at most 1). A soft black stroke over a HARD white disc of the same
    size still leaves the rim (the soft part never reaches full weight): that is what soft means.
  - `thin_order` is lazy (B5): made on the layer path only (`auto_thin` switch, `thin_store`), the result
    replacing the lock's "auto:" cache entry (`auto_cached` 2 = kept with `thin_u`). VEX outside a detail
    wrangle runs array code ~30 x slower (a "run over numbers" wrangle with one chunk a number took 6 s for a
    lock a detail wrangle orders in 0.18 s): no chunked parallel version.
  - Shot deform on (B6): no output captures in the per-lock loop any more (`capture_flag` 0; the loop's
    `lock_capture` / `captured` nodes stay, unused). The display's deform: `disp_capture_*` (`_capture_loop`,
    slot `capture_slot(mode)`: the full hair shares output 1's captures) -> `deform` -> `deform_no_capture` ->
    `deform_store`, or `deform_load` when `deform_keys` finds the state (`DEFORMED_MODE`, a whole deformed
    groom, ~251-264 MB on Helen; held APART from "Undo cache, GB" (`LockCache.APART`, not in its count) in a
    limit of their own, the node's "Deformed undo, GB" (`undo_deform_gb`, default 4: the user's decision on B6,
    memory and not a packed display), `LockCache.keep_bytes` dropping the oldest; states of another frame are
    dropped; with the deform off `lock_keys` drops them and the display's merge). The mesh and guide parts are deformed apart (`deform_mesh_guide`), the hair is coloured
    after the deform (`hair_color_deformed`). Toggling Shot deform no longer regrows the groom.
  - KNOWN (075's W4 item 6, 2026-12-07): the first Anim of a session takes ~5 s and the viewport draws nothing
    meanwhile ("Cooking: Shot deform"): it is cook time, not a stall. hython on helen_v01 (61 locks, 3.32 M points,
    from Rest, warm): first Anim 5.21 s, of which `disp_capture_lock` 3.23 s (61 cooks, one capture a lock, kept),
    `piece_samples` 0.58, `piece_fit` 0.22, `disp_capture_all` 0.20, `hair_cache` 0.20, the shot USD unpack 0.16;
    Rest 0.03 s; Anim again at another frame 0.86-0.88 s; the next frame 0.37-0.54 s. Faster needs the capture
    made cheaper or ahead of time, not a display change.
  - grooming-check under layers (B7): a painted lock's count is held to max(0.15, 2 / sqrt(expected)), written
    on the 0.15 scale (`density_limit`; an unpainted lock: 0.15 as before, so the no-layer numbers do not
    move); the start share weighs each automatic strand by 1 / keep where it is rooted and leaves the layers'
    own strands out (`layer_strand_weights`), so it still asks whether the TOOL left a start bare. A start
    the artist painted bare (D 0 white over it) reads 0: there is no automatic strand left to weigh.
  - Paint (B8): `_others_selected` looks at every network (the node's own ancestors apart), `_not_ours` also
    ends Paint when no node is selected, `_came_back` turns Paint off when the viewer cannot take the brush,
    and `_EscFilter` takes Esc as ShortcutOverride too (where Houdini has Esc as a shortcut the KeyPress never
    comes; a GUI test must POST the key, `app.postEvent`, to see it: a sent event skips the shortcuts). `esc()`
    turns Paint off FIRST and stores the held stroke after: storing it cooks the node, a cook runs Qt's event
    loop, and Paint stayed on for as long as that cook took (0.45-0.67 s; t66 B8(b), which looked like it
    depended on the steps run before: it depended on how many points the stroke had painted).
  - The per-lock "= D" miss (B1) is one fixed draw of hairgen's scatter, not a bias: over 40 seeds the prim
    holds 35.1 where 33.66 are asked (sd 5.15, the t66 check; the shipped seed draws 45, the highest of the
    40); the seed is the lock's id, so the draw is the same at every D. The user's decision (2026-11-15): no
    new scatter in v0.2a; the acceptance grades each lock over the prims covered in full by the paint (36-44 % of the painted area on the three test places, t68); the rim is not graded, and lists a lock on
    one polygon without passing or failing it, for evenness too (round 4: `not_judged_one_polygon`; at 35
    roots one root is 0.029 of a rise limit of 0.05). `hairgen_layers.geometry()` has `skinprim`: count per skin prim without any
    assignment (isolate the lock, read `mask_skin` and `hairgen_layers`).
  - "Fit lookup per lock" (B4, decided by the user): a new node has it on; a scene saved before it existed gets
    it written OFF by OnLoaded, once (`keep_old_lookup`, user data `monofx_fit_lookup`), so a v0.1 scene
    reopens as v0.1's groom within v0.1's own run-to-run difference. Two things learnt in t66 / t67:
    - It must run BEFORE anything writes `groom_data` again. `mark_old_regions` rewrote the data of a scene
      whose regions carry no rule number (Helen as v0.1 saved it, `helen_v01.hiplc`) in today's schema
      first, so the toggle stayed on (N1: points moved up to 0.958 cm, silently).
    - "Before the parm" is decided by the saved hip itself: it holds each parm of a node as a record line,
      `lookup_per_piece\t[ ...`, in plain text, a .hiplc too, and `hip_holds` matches the RECORD, not the word
      (t68: a sticky note holding the name opened an old scene with the toggle on; a hip naming the word does
      not hold the parm). Known and contrived, not handled (t69): the record text after a real newline inside a
      note / comment / user data / string parm, or a spare parm of that name on another node, still fools it
      (the old scene opens with the toggle on). The parm came in the middle of the schema 4 test builds (245f480 has it, on;
      two schema 4 commits before it do not), so no schema number tells (N2). The file decides whenever it
      can be read, whatever the schema (t67: a scene opened while another checkout's library, without the
      parm, was installed had its data rewritten as schema 6 by that load's `mark_old_regions`, and OnUpdated
      then kept the toggle on). A node made now is marked by OnCreated (`on_created`) and never judged.
      Without a file to read, schema under 4 decides. The toggle set by hand rewrites the note
      (`on_lookup_changed`, the parm's callback). A node copied out of an old scene and pasted into another
      is a new node (the manager's rule, round 3): toggle on, no note.
    - hython on this machine may bind a scene to ANOTHER worktree's `mono_grooming.hdalc` at load (the
      installed package) before a test's `installFile(force_use_assets=True)` switches to its own: the rule
      then runs from OnUpdated. A test that reads the toggle must read it after the switch. A hip lists the
      library paths installed when it was saved and Houdini installs them at load: bound first to a stale
      checkout's library without the layer parms (`mask_layers` ...), the node LOSES its painted masks at load,
      whatever this suite does after (t68 section 5). Test on copies whose saved library list names no stale
      checkout.
    Test scripts that open the Helen scene "as saved" run with it off; `accept_lib.fresh` reverts every parm
    to its default, so the acceptance's fresh groom has it on (checks `s2`, `r5b`, `r6`, `r6c` cover off).
  - The thinning order is lazy with the toggle on AND off (the user, 2026-11-15). With it off the whole-cloud
    lookup leaves a first stroke no margin, so the first stroke on a lock never painted may go over the stroke
    limit by up to 0.10 s, once per lock (t68: 0.100 / 0.098 s at worst): a known, stated cost; `s2` reports first strokes apart
    (`Checks.add(passed=None)`: KNOWN, neither pass nor fail). Do not make it eager again: tried in t67
    (`thin_order_eager`), 2.48 s of the cold cook, the display's cold cook of Helen as v0.1 saved it 1.16 x.
  - Lock borders in the acceptance (t67 `stray_roots.py`, cause corrected by t68): the roots lie on their OWN
    lock's skin (within 1.7e-5 cm); the HDA cuts a lock's region by whole prims (`lock_owners`, `region_cut`),
    and a root on an edge shared with another lock's prim went to the neighbour (`Skin.assign`, nearest prim),
    so a lock read N = 0 with 1-2 roots and failed `d1` / `d2` / `b3`. Round 3: a prim the root's own lock owns
    within 1e-4 cm wins (`Skin.TIE_CM`). Round 4 (t69 3a): ownership and the surface gap are two checks, never
    one number: `z_roots_stand_on_their_own_locks_skin`, own lock's skin minus the nearest skin of any lock
    <= 2e-5 cm (`OWN_EXTRA_CM`; measured 1.04e-5), and `z_roots_on_the_skin`, nearest skin <= 0.0025 cm
    (`GAP_CM`; measured 0.0023: the scalp quads are not planar, up to 0.0038 cm, so the roots stand up to
    that far off any triangulation of them).
  - Known open (round 4, t67 `thin_r4/`, the checker's attribution-free method): under one soft dab on a layer
    of 0 the thinning keeps 14-21 % more roots than 1 - mask in the ring 0.3-0.6 cm and 2-4 % fewer in
    1.2-1.5 cm, at all four places tried (lock start, crown, top of the head, the top moved 0.7 cm): a bias, not
    a draw. `d4` top_of_head fails on it (17.7 %, limit 15 %); the limit stays. Checks failing by decision:
    d3 (4 crown rows), b1 crown (3 rows), d4 top_of_head ring 0.3-0.6 (the plan lists them with dates).
  - Evenness by the local measure misses +0.05 at the crown whorl under partial coverage for a few small fringe
    locks (hair_bang_04 / 16 / 19, hair_base_09: +0.054 to +0.119). Traced in t67 (`evenness/` there): the roots
    that read as bunched are PAIRS OF TWO KINDS of automatic root of the same lock that already stood that close
    before any layer: a whorl root (root_place's sunflower) on top of one of the lock's scattered roots (9-14
    of the 12-16 roots in pairs; two 0.0003 cm apart), and start roots whose grid places are far apart in the
    farthest-point order but land 0.012 cm apart. Each kind is thinned by its own order, so a keep of k keeps
    both roots of a cross-kind pair with a chance near k x k; at keep 1 the pair does not read as bunched (the
    spacing asked is small). That is also why ordering the whorl roots by place on their own (t65) only moved
    the misses. The fix would be ONE order for all of a lock's automatic roots by where they land; the user
    decides (the plan has the cost). hair_bang_05's +0.105 at the fringe start (t66) is one other pair: a
    layer root 0.065 cm from a kept automatic root where the measure calls under 0.068 cm close.
  - The acceptance counts a root to the prim nearest it on the surface (`Skin.assign`), follows strands within
    1e-5 cm, holds a lock asked under one root to at most floor(N + 2 sqrt(N)) roots (round 3; ceil before;
    a lock over it is listed as the B1 kind, `locks_outside_b1_kind`, still failing),
    and judges evenness by `lock_even_local` (each root against the spacing asked where it stands; the plan
    has the definition). Per lock it grades over the painted patch (`_patch`: prims covered in full by the paint (36-44 % of the painted area on the three test places, t68); the rim is not graded) in d1 / d2 / b1 / b3, and lists a lock whose skin there is one polygon
    (`locks_on_one_polygon`) without passing or failing it. A grade that also took the partly painted rim
    (each automatic root's own mask value, `Skin.sample`, tried in t67) read the crown whorl's rim 1.77 x at
    D 0: not used, as it cannot tell a measuring error from a tool's. New checks: `u6` (Shot deform on: every
    undo and redo inside the count "Deformed undo, GB" holds < 0.1 s), `r6c` / `r6d` (Helen as v0.1 saved
    it), GUI `s4b` (Esc posted, another network, nothing selected).
  - A patch script for a CRLF file must turn its own LF into CRLF before matching (qc_metrics.py is CRLF in
    the repo), and `\n` / `\r` typed in a shell heredoc arrive as real characters: write the script with the
    editor.
- Do not write `\n` inside a Python heredoc passed through the shell tool: it arrives as a real newline
  (two build_hda.py edits broke that way). Use a patch file, or the editor.
- grooming-check under density layers (round 3, t62 `qc/`; `qc_metrics.py`):
  - `lock_infos`' expected count for a lock under layers is exact once the lock was cooked: the mean keep
    where each of its cached automatic roots ends up (`grooming_masks.root_landings` on the cache's "auto:"
    entry, `keep_at`: Attribute Transfer as a verb, nearest scalp point) x its automatic count + the layers'
    own count. The prim-based estimate (`lock_layer_counts` without roots) was 22-24 % off on crown locks
    (their start roots land in a painted whorl); it is only the answer before the first cook.
  - `density_off_worst` is |strands / expected - 1| for every lock, painted or not, both ways (the one-sided
    check for painted locks is gone). A groom painted "= 5104" on the crown and "= 150" on thin skin (round 3's
    model; the final model's numbers are in t62 `report.md`): 0.005.
    `tests/houdini/grooming/qc_tamper.py` cuts 30 % of a painted lock's strands while the groom cooks:
    QC fails with 0.298.
  - Skin: a prim asks automatic x keep + the layers' density of each owner (`grooming_masks.layer_cover`: one lock's
    part on the whole prim; `qc_metrics.layer_cover_of` turns it into the lock's density on its own share); skin whose 0.5 cm disc asks for less than one root (painted black) is not thin skin (`skin_none_asked_cm2` reports it); skin under
    floating mesh that a layer covers in full is judged like any skin.
  - Roots bunched / spacing of a lock under layers: each root's nearest-root distance is held against the
    spacing asked where the root is (1 / sqrt(automatic x keep + the layers' density)); one spacing for the
    lock called every root of a densely painted part bunched (fringe locks reaching into a crown painted
    5,104: 0.5-0.65). Unpainted locks: unchanged, and so are all 27 numbers of a groom without layers.
  - Known and left: on the rim of a hard-edged patch the mask is grey for one ring of prims, where the
    automatic roots are kept by chance: not even. A "= 0" patch on the top of the head took `root_clumped`
    from 0.0426 to 0.0500 (limit 0.05).
- Paint belongs to the painted node (round 3, checks t60 / t61; `grooming_paint_state.py`):
  - A viewer state gets NO key event while a mouse button is down, and none when another pane has the
    keyboard: Esc with the mouse held left the brush on. An application event filter (`_EscFilter`, installed
    while Paint is on, a fast path for everything that is not a key press) turns Esc into `esc()`: the stroke
    in progress is stored (one undo step), then `paint_exit`. Houdini keeps the state until the button is up,
    so `_mouse` paints nothing once `PAINT["node"]` is None and asks to leave again. Esc typed in a text field
    is left to the field.
  - Another node selected: Houdini enters that node's state, and `_came_back` used to bring the brush back
    over it, so a drag painted the grooming node while a null was selected. Now `_others_selected(node)`
    (other selected nodes of the same network) ends Paint in `_came_back` and refuses a stroke's first click;
    the node selected again still brings the brush back. `enter()` makes the painted node the selection.
- Density layers and missing locks: a layer owned by a lock keeps the lock's id while the lock is missing;
  `GroomData.reassign_orphan` (the panel's reassign) gives the missing lock's settings AND its layers to the
  lock that takes its place (Detect gives a piece that comes back a new id; it does not re-match a missing lock).
- An edit of the groom's data (a layer's number, any setting) used to cost 0.10-0.12 s to undo: `region_keys`
  39 ms (a detail wrangle downstream of the spines, dirty on every data edit), `hair_packed` 31 ms (a tuple of
  3 floats a strand through Python for each coloured copy), `lock_keys` 27 ms. Now the region fingerprints are
  numpy, kept per split (`grooming_masks.region_keys`, input 3 of `lock_keys`), the display copies carry their
  colour as the attribute's DEFAULT (`addAttrib(Prim, "Cd", cd)`: no value written per strand), and `lock_keys`
  reads each prim attribute in one call: 0.057-0.069 s.
- Density layers, what t63 found (sandbox `tests/t63_density_layers/`, `report.md`):
  - hairgen's scatter gives a forced count to prims almost as a coin toss per root: on 400 equal quads asked 34
    roots each the count per quad has variance 26-31 (a coin toss: 34; `scripts/scatter_stats.py`). So a lock
    asked N roots on a small piece of skin holds N +- sqrt(~0.8 N), and the acceptance's per-lock limit
    max(0.15, 2 / sqrt(N)) is a 2.2-sigma limit: a few per cent of small lock cases miss it by chance (t62's
    hair_bang_20, 3 roots where 0.8 were asked; t63's hair_base_21 on the top of the head, 47 where 34). All
    locks together are far inside. A scatter with a fixed count per prim would remove it; not built.
  - The top of Helen's head has large skin prims (the core of a 1.3 cm disc is 11 prims of ~0.23 cm2): a root on
    a prim's edge is counted to either prim. `accept_lib.Skin.roots_in` gives a root to the nearest prim centre.
  - "Clumped share" (`accept_lib.lock_even`) compares each root's nearest neighbour with ONE spacing for the lock
    on the patch. Under partial coverage a lock keeps part of a start grid several times denser than the rest
    of it while its mean density changes, so the same grid reads as more or less "clumped": `hair_base_21` on ordinary skin read +0.14 because `mask_apart` took the lock's set Density (150) for the automatic density there, where under floating mesh 26 / cm2 are left; it now counts the 8 nearest kept automatic roots (rise 0.0; do not go back to the set density).
  - Black painted over white with other dabs left a few white points (r1's first version, the groom not
    byte-equal). Traced in t65: those points lie outside every black dab (the two discs do not cover the same
    skin), not at seams; the eraser, a black stroke with the same dabs, or a wider one leave none.
  - VEX: `setdetailattrib(0, "x", prim(...))` is ambiguous (the build cooks, the lock's loop fails at cook time):
    read into a typed variable first. The same family as "type every prim() read".
  - Patch scripts with triple quotes inside a shell heredoc break the shell tool's quoting: write the script
    with the editor into the scratchpad and run the file.
- Density-layer panel (t70, 2026-11-16, the user's pick "A" of three E2 reworks; the plan's "Panel, built" has the
  whole list): the lock tree holds each row's density layers and their mask layers (`ui_layers.add_layers`), the eye
  column moved to the left edge (`header.moveSection`), Automatic last in All locks with a padlock. The controller's
  part is the mixin `layers.LayersMixin` (selection kind `SEL_LAYER`), the view's part `ui_layers.py`; both are LF
  files, so `controller.py` / `ui.py` (CRLF) only got hooks. Every layer command is one adapter call (its own undo
  step) inside `_run`. `GroomingUI._fire` passes keyword arguments (`set_layer(lid, density=...)`,
  `set_brush(view=...)`): it did not, and the first offscreen test caught it.
  - Qt ignores `QTreeWidgetItem.setExpanded` before the item is in a view: layer rows are opened after the tree is
    built (`ui_layers.expand_layers`). An item's BackgroundRole is painted over by the window's sheet
    (`QTreeWidget::item { background }`), so layer rows are told apart by indentation and icons, not a tint.
  - "painting" in the status column is TEXT_PRIMARY: ACCENT on SELECTED is 3.95:1 (contrast_check).
  - Node values from the panel go through `grooming_adapter.node_settings` / `set_node_setting` (added outside the
    panel with the manager's yes, t70): only the three keys of `NODE_SETTING_PARMS` (else KeyError), one undo step
    each; a parm set from Python runs no callback, so the lookup toggle calls `on_lookup_changed(recorded=True)`,
    which writes the "on/off: set by hand" note INSIDE the step (the callback itself keeps undo off), and one undo
    puts back value and note.
  - Fix round t71 (the checker's defects): the poll checks the node is alive first (`controller.node_alive`;
    a deleted node raises on ANY call, `node.path()` included, so the old except handler raised too) and goes to
    `node_gone` once; the panel's `is_alive` (closed, or its C++ object deleted) stops a poll queued through
    hdefereval; the status delegate clips and elides to its own cell (a wider text was drawn over the name
    column); `ui_layers._RowBar` switches to two lines by the width its content needs.
- Workspace and Paint keys (v0.2a last task, t72, 2026-11-19; plan section "v0.2a, last task"; sandbox
  `tests/t72_workspace_paint/`, `report.md`):
  - Shipped at the suite root (the package `hpath`), each in the installer: `desktop/MONO_Grooming.desk`,
    `radialmenu/mono_grooming.radialmenu`, `python_panels/mono_grooming.pypanel` (moved from this folder:
    Houdini loads `python_panels/` at start, which the desk needs; `_dock` installs it from there). The radial
    file is MADE from `workspace.ENTRIES` (`workspace.radial_menu_text()`); a test fails when they differ:
    change the entries, then write the file again. Its scripts call `apps/houdini/grooming_workspace.radial`,
    and a check script is a body with `return` (as SideFX's own `.radialmenu` files write it).
  - A radial entry calls the controller function the panel's button fires (`workspace.run`): the open panel's
    controller (`controller.live_panels()`, every panel made, docked or floating), else one on the scene's
    node with a `StatusView` (messages to the status line), else the status line says there is no node.
  - The radial menu is switched by the PANEL (`controller.panel_shown` / `panel_hidden`, through the adapter's
    `radial_on` / `radial_off`): `hou.ui._setActiveRadialMenu` (private in H22; the panel asks once to pick it
    by hand when missing). A desk's `radial menu set` line was tried and not used: going back to the user's
    desktop left ours on. What was the user's is kept on `hou.session`, so a module reload keeps it.
  - Paint state like Attribute Paint: `brush_keys.py` is the pure part (HUD rows / values, bar, wheel x1.1 a
    notch, Ctrl+Shift drag x2 per 120 px, menu items), `grooming_paint_state.py` binds it. One source:
    `grooming_masks.set_brush(..., source=)`; "panel" (the default) tells only the state, anything else also
    calls `HOOKS["brush"]`, which marks the panel dirty and its poll (`flush_brush`) shows it: a drag changes the
    radius at the mouse's rate and rebuilding the Properties per move would slow it. The state writes HUD and
    bar deferred and coalesced (`_queue_show`): Houdini ignores a bar write made from `onMouseEvent`, and a
    write from code fires no `onParmChangeEvent` (so no loop; `field_change` also drops a value the brush
    has). The bar is written BOTH ways (t72 gui2 / gui3): the kept `state_parms` dict alone reached the bar on
    the next callback only (the bar one change late), `viewer._setCurrentStateParm` alone was put back by that
    dict on the next callback (the bar stuck at its first value). A radius / grey / softness / mode change recounts and recolours nothing (`view_shown`): only a view
    change does. F is a hotkey of the state's menu (`bindHotkeyDefinitions`), so Houdini's frame-on-F does not
    run; `onKeyEvent` must return False for it. The wheel is consumed while painting (no dolly).
  - What GUI tests can and cannot do here: the bar and HUD are Houdini's own UI, not Qt and not in a flipbook
    (grab the main window); `_evalCurrentStateParm` reads the bar, nothing reads the HUD back (the state keeps
    what it sent in `STATS["hud"]`); a change typed in the bar is simulated as `_setCurrentStateParm` + the
    state's `onParmChangeEvent` (Houdini's own call is not triggered by a script); a menu item is chosen by
    calling `onMenuAction` (RMB opening the menu is seen through `onMenuPreOpen`); a synthetic wheel reaches
    the state only when sent to the `RE_Window` widget (the GL widget's grandparent).
  - GUI tests of the workspace run Houdini on their own `HOUDINI_USER_PREF_DIR` with the suite on
    HOUDINI_PATH (`run_gui.sh` in t72), so the user's desktops and radial menus are never touched.
  - Paint ended by a deleted node or File > New: the state's exit hook (`_on_paint_exit`) reads nothing from
    the node (`node_alive` first); it raised `hou.ObjectWasDeleted` inside `_came_back` (t72 gui1).
  - Fix round t73 (the checker's findings): Paint and the radial Erase need ONE paint layer selected
    (`layers.paint_needs`, text `PAINT_NEEDS` + what is selected); without it they say so and change nothing
    (no state, no write, brush as it was). The panel never holds several layer rows (the one clicked last is
    the selection). A radial entry's message also goes to the status line (`grooming_workspace._said`). The
    HUD shows the wheel on the Radius row and the drag on its own row (a key spec "mousewheel / Ctrl + Shift +
    LMB" drew only the drag). `brush_keys` takes NaN / inf / huge / non-numbers: always a finite radius in the
    limits (steps capped at `STEPS_MAX`). Known, not changed: F reaches the state only while the viewport has
    the keyboard focus (Houdini's hotkeys), and a pane the user closed in the desktop stays closed when they
    switch back (Houdini keeps a desktop's changes for the session).
- Panel look from the MonoFX Loader (t74, 2026-11-19, the user's pick "C" of three; sandbox `tests/t74_loader_look/`:
  `lessons.md` = what was taken, adapted or left and why, `mockups/`, `report.md`; `ui.py`'s docstring has the layout):
  - The look helpers are the suite's shared ones, `tools/fx/look.py` (also the Loader's); `ui_look.py` keeps the
    panel's names and its differences as parameters or thin subclasses: `_crisp_icon` = Selected mode + a
    `DISABLED_ICON` pixmap + cached, `scale_css` without the border step (`round_borders` does it), `_Props` /
    `_Section` on `Sz` and role labels, `SELECTED_HOVER` #2c395b (the Loader keeps #2e3c5f). Panel-only colours
    (BUTTON..., DISABLED_ICON) stay in `ui_look.py`. Before 2026-11-19 these were copies (`anim_loader` was not on
    the branch).
  - The tree is painted by `_RowDelegate` for every column and by `_LayerTree.drawRow / drawBranches`; the sheet
    has no `QTreeWidget::item` / `::branch` rule any more. Measured before the change in the live t72 grab: the old
    `::item` rules did paint PANE / SELECTED in Houdini 22 (the Loader's grey came from palette colours), but they
    beat an item's own colour, so per-row lines, separators and a hover over the branch area needed the delegate.
    Check tree colours in the live window (`QWidget.grab` of the tree inside Houdini, t74 `t74_gui.py`
    `live_tree_*`), not only offscreen.
    t200 P4 (the lag audit t199): `_LayerTree._state` is a row's ROLE_ROW, selected, hovered and colour; `drawRow`
    reads it once and keeps it while it paints that row (`_painting`, by the index's `internalId`), so the branch area
    and the three cells take it from there (each ROLE_ROW read is a copy of the row's dict). A hover move repaints the
    row it leaves and the row it enters, a leave the row it leaves (`_update_row`, the viewport's width); both
    repainted every row. Offscreen, 150 locks, medians: a repaint of the 28 rows in view 8.5-9.3 ms instead of
    11-15.5, a hover move 0.7 ms (2 rows) instead of 11.5 (28 rows). `ST.show_guides` repaints the tree
    only when it changed a stack. `show_tree` still builds every item again when the rows change: the rebuild resets
    Qt's pressed row, Shift anchor and editor, which a click relies on (a press whose pick rebuilds gives no click on
    its release, t110 p05), and it gives every row the current context. Check: pytest
    `tests/test_grooming_t200_tree_paint.py` (each step's window against a repaint of every row).
  - One background for every row (the user's rule on the Loader): layer rows are not tinted; t70's "row tint: not
    built" is closed as decided. Separators (the user, 2026-11-19): a `LINE` hairline under each row, vertical lines
    eye | name | status, all covered by a hovered or selected row; so the status column takes ONE width for the whole
    tree (`_fit_status`: widest words, at most 40 %).
  - No "·" joins anywhere the artist reads (the user, 2026-11-19): Properties show `details` (label / value rows,
    from `controller.properties` / `layers.layer_properties`; `subtitle` is kept, comma-joined, for other readers),
    counts and lists by commas, clauses and message parts by "; ". The HDA's own status line still has dots (no HDA
    change in t74).
  - The eye: drawn = filled (pupil cut out), not drawn = outline with slash; who decided is the tone: TEXT_LABEL
    the row's own, `FAINT` (#6b6b73 since t74, 3.1:1 on a hovered row; #63636b was 2.75:1) a group / layer /
    isolate, `FAINT_ON_SELECTED` on a selected row (`ROLE_EYE`); the accent eye of isolate went.
  - The Loader's 40 % dim eye measures 2.2:1 on PANE and its selected + hover colour `#2e3c5f` 4.36:1 under
    TEXT_LABEL: here `FAINT` and `SELECTED_HOVER` #2c395b (4.56:1). Settings rows and stat cells go compact when
    Properties are narrower than `COMPACT_PX` (540 x scale), so the tree can have ~300 px at 760 px wide.
  - Live Houdini (t74 `gui_panel*`): the painter Houdini hands a delegate draws antialiased, so a 1 px `drawLine`
    landed on two pixels at half strength (#1f1f24 for LINE): separators are `fillRect`s of 1 px. A `QWidget.grab()`
    of the tree's VIEWPORT came back without the state just set (selection, hover); grab the panel (`ui.grab()`) and
    map the viewport's coordinates (`viewport().mapTo(ui, ...)`), with the panel's poll stopped while sampling (a
    rebuild deletes the items being sampled). Measured: row #17171b, selected #273352, hover #1f1f25, selected +
    hover #2c395b, branch area the same as its row, separators #26262d, covered on hover / selection.
  - Tests: `tests/test_grooming_look.py` (delegate states by pixels, separators, icon buttons' tooltips and
    accessible names, the eye, the status width, the two-line result line, the sections, no "·").
  - The user on the docked panel (t74, 2026-11-19): the row bar (a layer's D / opacity or blend / opacity) is UNDER
    the tree: above it, showing it on a click pushed every row down and picking a density layer jumped; the tree
    gets shorter at its bottom and the current row is scrolled into view. A layer's status cell shows the value
    alone ("75", "75, 50%"), the unit in the cell's tooltip ("75 /c…" was cut). Bordered buttons are FILLED
    (`ui_look.BUTTON` #25252c, hover / pressed / disabled), fields stay inset (BG_RAISED): quick picks read as
    fields. Icons carry their own Disabled pixmap (`DISABLED_ICON` #45454e, `_crisp_icon`): Houdini drew the
    Normal one, so disabled + / up / down / delete looked usable. The desk `MONO_Grooming` gives the panel its own
    pane on the left (30 %), alone: viewport, then parameter editor over network editor.
    Wide, the tree takes `TREE_SHARE` (40 %) of the window at least and follows it on resize, until the user drags
    the divider (`_tree_user`): after that it only widens when a name no longer fits. Docked at ~1150 px it had
    ~350 px and cut the head's count. The status column has slack over its words (`status_width`): in Houdini
    "per lock" was cut to "per lo…" at the exact width.
    The head's count is a `_FitLabel` (t75): it shows "61 locks, 3 groups", else "61 locks", else that elided
    with "…", and a shorter form carries the full count in its tooltip; it asks for its full width + 2 px and can
    shrink to an ellipsis, so the tree tools beside it never cut it (at 760 px it read "61 locks, 3 group").
    The head is a `_TreeHead` (t75 recheck): LOCKS, the count and the tools on one row while the whole count fits
    beside the tools, else the tools on a row of their own under it, decided by its width alone. A window opened
    at 700-800 px had read "6…" (the tree's room beat the head's need); the head no longer widens the tree.
  - The tree's width (`_tree_width`) is a function of the window's width and the rows only, so a window opened at
    a width and one resized to it match: Properties count as fixed numbers (the 40 % share yields to
    `COMPACT_PX`, whole rows; the names may push them down to 430 px, compact rows), not their minimum as laid
    out (it changed with the compact state); the status column counts its widest words (`_status_words`), not
    its section as left by the last layout; `_after_resize` fits the tree again once the body is laid out (a
    stacked -> side by side switch spread the splitter from its old size). Offscreen checks need
    `QT_QPA_FONTDIR` (Windows fonts): without it Qt falls back to a font about twice as wide.
  - In Houdini a `ui.grab()` right after a scroll can show the tree's rows below the first two from the older
    scroll position (seen in t74 `gui_panel8` and later; not on screen): sample the top rows only.
- v0.2b lock redraw, B1 model and logic (2026-11-20; plan `docs/plans/grooming_v0_2.md` "v0.2b", spike t76;
  tests `tests/test_grooming_spine.py` on three Helen spines in `tests/fixtures/grooming/t76_spines.json`). The field
  names are the contract for B2-B4:
  - `groom_data` schema 7. `Lock.spine`: K control points (handles) in the lock's ROOT FRAME (origin the measured
    spine's first point after Root to skin, rows tangent / width axis / thickness axis there, scene units), [] = the
    measured spine. `Lock.handles`: the artist's handle count (U1), None = by length. A drawn lock is a `Lock` with
    `source` "drawn" (`config.SOURCE_DRAWN`): `curve` its handles in REST SCENE SPACE (no measured spine, no root
    frame, no mesh: U2's animated scalp moves it in a shot), `width_cm`, `thick_cm` at the root, `taper` (share left
    at the tip); its `spine` stays []. `Orphan.spine` / `.handles` keep a missing lock's edit; `Orphan.from_lock`
    is what Detect should build orphans with (the adapter's `apply_detect` still lists fields by hand: B2), and
    `reassign_orphan` hands the edit on (not onto a drawn lock). `migrate()` 6 -> 7 sets the number only.
    `GroomData.add_drawn_lock` (new id via `next_lock_id`, marks regions out of date "<name> drawn") /
    `remove_drawn_lock` (drawn only; the id stays used) / `edited_locks`; `Lock.edited`, `.drawn`, `.reset_spine()`.
  - The rule (`logic.edited_spine`, the spike's VEX line for line; the test carries a scalar port of the VEX and
    matches it to 1e-13 cm): each handle's MOVE against the measured spine at k / (K - 1) of its length,
    Catmull-Rom (uniform, ends clamped) along the spine, added to its points; the frame turns with the tangent by
    the shortest turn; a root stored at the origin (`config.ROOT_MOVED_EPS`) is the measured root, a moved one goes
    through `snap_root` (the network's scalp lookup, U5). Also: `root_frame`, `frame_to_world` / `world_to_frame`,
    `direction_to_frame` / `_world`, `measured_handles` (the no-edit handles), `handle_count` (ceil(cm / 8) + 1 in
    4..12, or the override), `lock_handle_count`, `resample_spine` (another count: least-squares fit of the moves,
    root and tip kept; returns the gap in cm), `rotate_about_root` / `scale_about_root` (about the first point, any
    space), `stroke_handles` (drawn stroke -> fewest handles within `STROKE_TOL_CM`), `redraw_handles` (a lock
    redrawn: handles on the stroke so its EDITED spine lies within the tolerance), `curve_points` / `drawn_spine`
    (a drawn lock's curve and its n-point spine), `drawn_footprint_cm` (`REGION_FOOTPRINT` x width), `drawn_profile`,
    `flat_handles` / `unflat_handles` (the `edit_cp` prim array), `reset_locks`, `curve_gap`.
  - Constants in `config.py` "v0.2b": `HANDLE_SPACING_CM` 8, `HANDLES_MIN` 4, `HANDLES_MAX` 12, `STROKE_TOL_CM` 0.25,
    (`STROKE_HANDLES_MAX` 24 until 2026-11-21: now HANDLES_MAX), `RESAMPLE_TOL_CM` 0.25, `ATTR_EDIT_CP` / `ATTR_EDITED`, `POINTS_STATE`, `UNDO_SPINE`
    (the undo step names), `DRAWN_*` first values.
  - Measured on the fixture (sandbox `tests/t77_redraw_model/numbers.json`): re-sampling 5 -> 8 -> 5 moves the
    edited spine 0.017-0.058 cm, but 0.22 cm for the 89.6 cm lock turned 25 deg (its tip 34 cm away): near the
    0.25 cm tolerance; fewer handles than the edit was made with can miss a local bend (the caller says so).
- v0.3 W2B note 28, handles inserted / deleted in place (2026-12-06; design and numbers in the plan block "B2, note
  28"; pytest `tests/test_grooming_note28.py`, hython `tests/houdini/grooming/accept_note28.py`):
  - `Lock.shares` (also on `Orphan`, copy records, publish import): one share a handle, 0 root .. 1 tip, only when an
    insert / delete left them uneven; [] = even, k / (K - 1) (`logic.clean_shares` writes [] within
    `SHARES_EVEN_EPS`). Along the MEASURED spine on a lock of the mesh, along its curve on a drawn lock (where its
    tilts / sections sit; its curve stays a uniform Catmull-Rom through its handles). Prim array `edit_share`,
    written only while some lock has shares, read with `prim()` (a `f[]@` binding would add it to every spine) and,
    like `edit_tilt`, in a lock's cache key only when not empty: the first insert recooked every lock otherwise
    (0.0016 cm of run-to-run noise on locks nothing changed).
  - Empty shares take the old code path unchanged (`catmull_rom_at` -> `catmull_rom`, `tilt_at` without knots,
    VEX `tilt_at_s` -> `tilt_at`, `spine_edit`'s `uneven` branch off), so a groom without an insert is the same.
    Uneven: the Hermite on each segment's own length (moves: Catmull-Rom slopes; tilt / width / depth: the monotone
    slopes on deltas per share). Callers pass `knots=lk.shares`: `measured_handles`, `edited_spine`,
    `resample_spine` (old knots; the new handles are even), `resample_tilts` / `_sections`, the viewer state's
    `_preview_spine`.
  - `logic.insert_handle` / `insert_drawn_handle`: the new handle takes the curve's move, tilt, width and depth at
    that share (the guide passes the same point; `gap_cm` = how far the rest of the spine moved). Refused within
    `share_gap` (`SHARE_GAP` 0.03 of the length or `SHARE_GAP_CM` 0.5, the larger), at the ends, past HANDLES_MAX.
    `delete_handles`: never the root or tip, never below HANDLES_MIN; the neighbours keep their places. An unedited
    lock stays unedited (spine [], measured handles at the new shares). `lk.handles` becomes the new count.
  - Adapter: `insert_handle(node, lid, share | point)` (`handle_share_at`: the guide point nearest a click, its share
    along the measured spine), `remove_handles(node, {lid: [k]})`, one undo step each ("Insert handle" / "Remove
    handle"). `set_handle_count` (auto, + / -) and a count change through `set_points` space evenly again
    (`_recount`). Viewer state: Ctrl + click on a picked lock's guide in Edit inserts (`points_view.nearest_spine_point`),
    Del with handles picked removes them, Del with none keeps Remove lock. Not checked in the GUI.
- v0.3 W2B note 49 Influence Mode Overlap (2026-12-06; numbers in the plan block "Note 49", "Overlap built by 072"):
  - Setting `influence_mode` (0 Compete, >= 0.5 Overlap; a Compete / Overlap menu in the panel, `controller.SETTING_CHOICES`,
    which writes 0 / 1 and reads an old slider value as the split does, the user 2026-12-06). Compete runs with every
    lock, Overlap ones taking their own skin like any lock (pick 2, 2026-12-06: before, Compete ran without them and
    bang_03 fell 2,033 -> 1,267), then `logic.overlap_owners` adds them where their oval or their mesh (the
    mesh limit's test: within REGION_MESH_OVER_CM of the nearest in-reach mesh of the group) lies, within Max reach.
    Never "listed in region_mesh": every lock of the group is listed at every prim.
  - Density split by effective influence: frozen point array `owner_weight` -> prim `owner_w` (region_prims) -> per
    lock `share_w` (region_cut), read instead of `share` by every divisor; `[]` (even, as Compete) on a point whose
    owners are its Compete owners (`owner_weights(compete=)`), so an Overlap lock's own skin keeps full density.
    Written only while an Overlap lock was added somewhere;
    without one the groom and every key are as before. Add a new `share` reader with the same `share_w` check.
  - Local update starts from the last Compete owners (kept in memory, `_LAST_SPLIT[10]`), splits Compete locally,
    adds Overlap over the whole scalp; a change of the Overlap set, or none kept, splits in full. W2C carries `owner_weight` with the owners (`carry_owners(weights=)`).
  - `config.REGION_WEIGHT_OVALS` stays: with it off bang_02's skin thins (0.207 -> 0.285) and ~400 prims move among
    other locks, though bang_08 (the reason it was kept) is inside its mesh either way.
- v0.3 W2B note 49 Influence layers (2026-12-06; plan block "Influence layers built by 072"): layer kind
  `influence` (`config.MASK_PARENT_KINDS` with density), owner + paint / fill children over white; its result multiplies
  each lock's Influence per prim (`grooming_masks.influence_by_prim` -> `influence_mask`), never inside the lock's oval.
  Density code reads kind `density` only: a new density reader must not take `parent_layers()`. Every layer write
  re-splits the locks under an Influence layer locally (`_influence_update`). Dab centres for a test come from the
  regions geometry's points (24,320 on Helen), not the fine scalp's (24,501).
- v0.2b lock redraw, B2 network and adapter (2026-11-20; sandbox `tests/t79_redraw_network/`, `report.md` there;
  acceptance `tests/houdini/grooming/accept_v02b.py` + `_sub.py` / `_shot.py` / `_lib.py`, pytest
  `tests/test_grooming_adapter_spines.py`):
  - Nodes after `root_skin`: `SPINES_MEASURED` (the spine as Root to skin left it: a mesh lock's handles are in its
    root frame) -> `spine_edit` (prim wrangle `VEX_SPINE_EDIT`, the spike's rule = `logic.edited_spine` within
    0.001 cm; input 1 the rest scalp for a moved root) -> `drawn_locks` (Python SOP `cook_drawn_locks`: one spine a
    drawn lock, `drawn_spine_arrays`, resolved settings via `lock_display_attribs`, `piece` -1, `drawn` 1; detail
    `edited_count`, `drawn_count`, `drawn_group`) -> `SPINES`. `cook_assign` writes `edit_cp` (flat handles,
    `edit_cp_values`) and `drawn` 0 on every mesh spine, and matches pieces to the MESH locks only (`mesh_locks`).
  - `spine_edit` moves the prim `root` only when the root handle moved: the measured `root` is spine_build's, not
    the spine's first point after Root to skin, and rewriting it on an unmoved-root edit moved the footprint (an
    identity edit of hair_back_20 moved hair 0.04 cm). `length` is scaled by the spine's length change; `curveu`
    stays the measured one. Handles all within `SPINE_STILL` (1e-6 scene units) of the measured spine leave the
    spine untouched and `edited` 0: the per-lock loop is chaotic in the last bit (float noise of 1e-7 in P and
    2e-6 in the frame moved hair_back_20's strands 0.04 cm; a recook with no change is exact, 0.0).
  - The carried mesh: `mesh_carry` (point wrangle `VEX_MESH_CARRY` on `mesh_pu`, inputs SPINES_MEASURED and
    SPINES) puts each point of an EDITED lock's piece at its `pu` on the edited spine with the same offset in the
    square frame (tangent, width axis, thickness axis) -> switch `mesh_carry_any` (the mesh itself while no lock
    is edited: no edit = the network before v0.2b) -> `MESH_CARRIED`. Read by `region_join`, `root_place`,
    `region_mesh` and the mesh display (`mesh_show` / `mesh_show_any` before `mesh_color`). Not by the shot
    deform: U4 keeps v0.1's capture on the rest hair mesh for edited locks (the spike measured that one; a
    capture on the carried mesh would need the animated mesh carried too). `mesh_su` stays on the mesh.
  - `split_regions` takes roots from SPINES (a moved root's footprint) and widths from SPINES_LOCKS (measured, as
    before), a drawn lock's radius from `logic.drawn_footprint_cm`; `region_mesh` reads MESH_CARRIED and SPINES.
    `lock_infos` reads root and length after the edit, and the drawn locks from SPINES.
  - The per-lock loop for a drawn lock (piece -1): `piece_or_none` (an empty `no_piece` instead of the Unpack of
    nothing that warned "Input has no packed primitives") feeds `fit_cloud`; fit_to_lock's ellipse does the rest.
  - Input 4 "Animated scalp" (U2, `build_hda.INPUT_LABELS`, max inputs 4, hidden `scalp_wired`, in
    `_KEY_SKIP_PARMS`): unpacked as input 2 (`rest_scalp_names`, `anim_scalp_*`), `ANIM_SCALP` (detail
    `deform_ok`, `anim_points`, `rest_points`; never a warning). The capture loops (`_capture_loop`) pass a drawn
    lock's strands without a capture (switch `*_on_scalp` by its `drawn`); `_deform_drawn` (display
    `deform_drawn_*`, output 1 `groom_drawn_*`) deforms the mesh locks as v0.1 and the drawn ones by the animated
    scalp, each strand rigidly with the skin frame at its root (`VEX_FOLLICLE`: the hit polygon's normal and first
    edge, rest scalp -> animated scalp), or leaves them at rest when it is not wired or has another point count;
    while no lock is drawn the v0.1 Point Deform is used as it is. Point Deform captured on the scalp (the first
    build, and the spike's choice) stretched a fringe drawn lock 1.9-3.5 % on sh025 (limit 2 %): mesh-lock hair on
    the same skin captured that way stretched up to 46 %, the scalp's local stretch read far from the skin; a
    larger radius helped the fringe and made the back of the head worse (1.37 at 0.1 m); Point Deform's piece
    attribute moved nothing. The follicle frame: length 1.0000, roots 0.003 cm off the animated skin (t79 s3). `deform_keys` takes ANIM_SCALP as input 2 (its points in the key only
    with drawn locks).
  - Adapter (every change one undo step named from `config.UNDO_SPINE`, several locks at once; places in the
    node's space): `lock_handles(node, ids)` -> per lock `points`, `frame`, `origin`, `axes`, `count`, `edited`,
    `drawn`, `root_moved`, `spine`, `measured`, `length_cm`, `default_count`, `count_set`; `set_points(node,
    {id: points}, space="points"|"frame", step="move")` -> {locks, roots_moved, message} (a root given where it is
    keeps the stored root, `ROOT_SAME_CM`; a moved root marks regions out of date "<name>: a root moved");
    `reset_points`, `rotate_points(node, ids, axis, degrees)`, `scale_points(node, ids, factor)`;
    `set_handle_count(node, ids, count|None)` -> also `gap_cm` per lock, the message says how far past
    `RESAMPLE_TOL_CM`; `redraw_lock(node, id, stroke)` -> also `gap_cm`, `count`; `draw_lock(node, stroke, width_cm,
    thick_cm, taper, group, name)` -> {id, name, gave, gave_ids, gap_cm, count, message}, the footprint
    (`footprint_owners`) in the same undo step (U3); the group of the lock that gave it most skin
    (`most_skin_group`), named `drawn_NN` (the user, 2026-11-20); a stroke 12 handles cannot hold is taken and
    the message gives the gap (`_gap_text`, also for redraw); `set_drawn(node, ids, width_cm, thick_cm, taper)` (step
    "drawn"); `delete_drawn_locks(node, ids)` -> {locks, took, took_ids, message}: the skin it owned alone goes
    to its neighbours in the same undo step by the rule of Update regions on those prims only (`_split(only=)`,
    `logic.region_owners(every_lock=False)`: with every_lock the last rule gave EVERY lock one of the freed prims,
    all 61 recooked), shared skin keeps its other owners (`give_back`); `edited_ids`, `drawn_ids`, `scalp_wired`, `animated_scalp(node)` -> {wired, ok,
    anim_points, rest_points, drawn, message} (`scalp_text`, the panel's line); `import_spines(node, tool_dir)`
    (`spines_from_publish`: edits by lock name, drawn locks with their id when unused here, regions out of date).
  - Model after t80 (2026-11-21, B2 now owns model / logic / config): `Lock.drawn_curve` (the curve as drawn;
    absent on load = the curve), a drawn lock whose `curve` differs is `edited`, `reset_spine` puts it back; one
    clamp for a handle count (4..12, on load too); at most 12 handles for a stroke (`STROKE_HANDLES_MAX` gone);
    `logic.drawn_handle_count`; `reassign_orphan` hands an edit on only when the orphan has one; rotate / scale with
    a zero or non-finite axis / factor change nothing; a stroke with a non-finite point raises; `add_drawn_lock`
    refuses a curve without length; a stored `source` outside `LOCK_SOURCES` is mesh; `UNDO_SPINE["drawn"]`.
  - Shots as saved are not byte-reproducible on the build before v0.2b either (t79 s5): 7 runs of it on sh025
    differ up to 0.084 cm at frame 30 in 10 locks (hair_back_03 / 06 / 11 / 18, hair_bang_09 / 10 / 19,
    hair_base_02 / 04 / 13), the same locks and per-lock maxima as this build; at rest the same runs already differ
    up to 0.0065 cm (the per-lock loop with "Fit lookup per lock" off, an old scene), the deform amplifies it.
  - Detect: `match_locks` and `apply_detect` leave drawn locks alone (never missing, never new) and build orphans
    with `Orphan.from_lock` (a missing lock keeps its edit). Publish: grooming_data.json holds the edits (schema
    7), publish.json `spines` names the edited and drawn locks (`spine_record`).
- v0.2b lock redraw, B4 panel (2026-11-22; mockup B of t78 + `review_b.md`, the pick and the review's fixes in
  `ui_spine.py`'s docstring; sandbox `tests/t82_spine_panel/`, `report.md` there; pytest `tests/test_grooming_spine_panel.py`):
  - Files: `spine.py` (Qt-free: texts, the handle count over several locks, the `SpineMixin` of the controller, mixed in
    BEFORE `LayersMixin` so its `paint_on` / `paint_off` / `select_layer` / `_on_paint_exit` wrap v0.2a's) and
    `ui_spine.py` (the Tool bar, the tinted strip, the drawn lock's section, row icon and words, the trash / Del /
    right-click delete). Hooks only in `controller.py` / `ui.py` (CRLF, patched by script keeping CRLF); `ui_layers.py`
    lost the paint layer's Paint button (the Tool bar's Paint cell replaced it, the user 2026-11-20) and shows a
    density layer whose drawn lock was deleted under All locks with "no lock" (`spine.no_lock_layers`;
    `layers.owner_name` says "no lock").
  - The tool in hand: `controller.tool` (Edit points / Draw lock) or `paint_layer_id` (Paint): `tool_now()`. One tool at
    a time: entering one ends the other (`set_tool`); Esc ends the shape tool first (`escape` -> `tool_off`); another
    node / node gone / panel hidden end it (`tool_reset`, which also unhooks). Enter toggles Edit points, `-` / `+`
    step handles while it is on (panel shortcuts, a text field keeps its keys); the radial menu got Edit points
    (top_left) and Draw lock (right), Scalp X-ray moved into the Display submenu (`workspace.ENTRIES`).
  - B3's modules are imported lazily: `adapter.points_state` (tests), else `apps.houdini.grooming_points_state` only
    when the adapter is Houdini's own module; `tools.fx.grooming.points_keys.HOOKS["tool"]` is a LIST of callables
    (B3's interface; the panel appends `_on_tool_record`, shown on the next poll) and `HOOKS["write"](node, result)`
    cooks the state's write in the loading line and keeps a draw's `gave` for Properties' "Skin from", then asks the
    view for its poll at once (t199 P3, `ui.poll_soon`: the timer's own poll on Qt's next loop turn, through the idle
    loop). Never a refresh inside the hook: the state's handler goes on after it (`load`, its message, `show`).
    Without the state the tool is the panel's own view state and the strip's Reset / Handles / drawn values still work
    (the message says the state is not installed).
  - Edit points never refuses: no lock -> the strip says "Select a lock"; a group = its locks; locks not drawn
    (hidden, isolated out) get no handles and the line says why (`edit_targets`). Minus / plus act on each lock
    (`stepped_counts`: one `set_handle_count` per target count, all in one undo step through `adapter.undo_group`
    or `adapter.hou.undos.group`); "auto" puts the number by length back. Reset shape is in the strip while Edit
    points is on, beside Hidden / Flip root / Exclude otherwise, never both (review 2).
  - Rows: `shape_edited`, `drawn`, `at_rest`, `editing` (attached by `attach_spine`); `edited` / `drawn` are neutral
    TEXT_LABEL words (review 13), an amber triangle (`ui_spine.WARN_ICON` part, drawn by the delegate) while a drawn
    lock stays at rest in a shot (`adapter.animated_scalp`, cached per data shown); the own-settings dot is unchanged
    (badge "edited") and its filter word is `own`; filter words `edited` (shape) and `drawn`.
  - Strip layout (`ui_spine._Flow`): groups on one line, on two when they do not fit (a larger font size), never
    clipped; narrow (< NARROW_PX) the cells are icons, Reset a 28 px flat icon, spacing 6: one line at 400 px (39 px
    strip at scale 1, 50 px at 1.5); at 760 px Reset shape goes to a second line, as in the mockup. Minus / plus are
    `step_size` (28 px, 24 at least): at the default Medium font size 24 x 28 gave 22 px, under the floor.
  - Joined with B3's state (2026-11-22, t82 `gui4`): the panel registers on `points_keys.HOOKS` itself (the state
    module has no HOOKS of its own; a fake with one passed while the real joint did nothing). The record's `tool`
    "paint" (`yield_to_paint`) ends the panel's shape tool; its `lock_ids` (a click on hair) become the panel's
    selection (an empty list, a click on empty space, changes nothing); `held` lights the strip's cell; `message`
    goes to the message line. `spine_follow` never rebuilds the tree: it runs inside Qt's selection signal of a
    row click, and `show_tree` there deleted the item being selected, Houdini crashed in
    `QTreeWidgetItem::setSelected`; the rows' "editing" marks come on the next poll (`_rows_dirty`). Offscreen
    tests never caught it: only a tree rebuilt while Qt was still inside its own call does.
  - Properties fit their column (t87, after t86's 760 px clip): no text in the pane asks for a whole line. The SETTINGS heading's
    hint on one line asked for 401 px (pane 437) while `_tree_width` leaves Properties as little as 387 at Medium; the
    "edited drawn" words and the at-rest icon (288c9ca) widened the tree to 340 at 760 px, so a group was cut. The hint wraps, and whole rows with the
    levels-below column start at `COMPACT_BELOW_PX` (594; they ask for 591), not at `COMPACT_PX`: a group was also cut
    at 780-880 px. `test_properties_never_ask_for_more_than_their_column` holds it at every width.
    Text that comes from data wraps too (W8 F4: why regions are out of date, one line, a sideways scroll bar): every
    stat cell wraps, a value over `LONG_STAT` characters takes a row of its own, and names go through `_breakable`
    (zero-width spaces in an unbroken word). `test_long_texts_never_widen_properties`.
  - grooming-check on an edited groom (B5, t83, 2026-11-22): `qc_metrics.py` measures every lock against
    `MESH_CARRIED` (`--mesh modelled` for comparison only), the reference against `pieces`. A drawn lock (`drawn` on
    SPINES) is left out of every mesh number (VEX writes -1, `summary` masks it, its row's mesh fields are None) and
    gets a "Drawn locks" section (roots off the rest scalp, strands against `lock_infos`, hair width / thickness at
    0.3-0.9 against `logic.drawn_profile`) and two checks only when one exists (`drawn_root_skin_worst_cm` 0.0025,
    `drawn_width_off_worst` 0.20), so a groom without one keeps t55's 27 checks and numbers. Helen with hair_bang_11
    moved 2 cm, hair_bang_05 turned 25 deg, hair_bang_15 redrawn, drawn_01: carried passes (hair_bang_11 far p95
    0.46 cm, tip off centre 0.01); modelled fails tip_center_off 1.67 and lock_outside 1.0 (far p95 1.74 cm). drawn_01:
    274 / 274 strands, roots 1.5e-5 cm off the skin, width 0.83-0.84 of the set. `accept_v02b.py` q1 runs it.
    `qc_metrics.py` imports `hou` lazily so `tests/test_grooming_check_metrics.py` tests its pure parts.
  - `qc_capture.py` shot close-up (`QC_FRAMES` + `QC_LOCKS`): output 1 blasted by lock id at each frame, and its
    animated piece alone in a second picture (ANIM_HAIR + the rest `piece` by point number; drawn with the hair it
    lies under it, Alpha draws only inside packed geometry, a template's wire vanished on white), camera on the animated piece's box
    + 3 cm, framed shrunk to 0.55 about its centre, so one lock in several scenes gets the same camera at a frame. The
    `lock_*` close-ups blast output 1 by lock id (the eye never reached it). Compare shows the carried mesh, adds the
    modelled piece for an edited lock, frames a drawn lock on its hair.
- v0.2b, an EDITED lock in a shot (U4 changed by the user, 2026-11-22; sandbox `tests/t79_redraw_network/u4/`):
  - What v0.1's deform did (t79 u4 diag, sh020): hair_bang_11 moved 5 cm turns its tip 22 deg from the unedited lock at
    rest but 59-92 deg in the frames (the hook the user saw), its offset in the lock's moving frame changes by p95
    2.8-3.9 cm: the deform captures the moved points on the hair mesh far from where they now lie.
  - (REPLACED 2026-11-23 by the piece deform below: the `edit_ride_*` path is gone.) Built: `edit_ride_spines` (`VEX_SPINE_PACK`: per edited lock its unedited spine, two copies 1 cm out along the
    width / thickness axes, and its edited spine, prim `skey` = lock_id x 4 + kind) -> `edit_ride_capture` /
    `edit_ride_deform` (v0.1's Point Deform) -> `edit_ride_fk` (`VEX_EDIT_FK`: per spine point the unedited spine's
    rotation rest -> frame, `rot`; the edited spine rebuilt from its root, each rest segment turned by the rotation
    there and keeping its length) -> in `_deform_drawn`, `*_edited_ride` (`VEX_EDIT_RIDE`: each strand point around the
    rebuilt spine with its rest offset turned, blending into v0.1's own deform over the first 0.2 of the strand, so
    the roots move as the unedited lock's). Unedited locks keep v0.1's points; with no edited lock nothing changes.
  - Tried first and dropped: the same offset in the unedited spine's moving frame (offset change p95 0.28-1.6 cm on
    sh020 but strands 13 % longer: an offset curve changes length where its centreline bends); its frame from both
    offset copies took the hair mesh's local shear. Where the piece moves rigidly (sh025) every method is near exact.
  - Measured (t79 run7): length 0.998-1.004, roots as the unedited lock's, nothing left behind, tip turn within 3.7
    deg of rest (sh020) and 0.2 deg (sh025), for 2 cm, 5 cm and 25 deg. A shot frame with one edited lock ~1.4-1.6 s
    against ~1.0 s (the split of the 4 M points). Decided (the manager, 2026-11-22): no stretch wins over the same
    offset; `s1b` grades the offset change in the moving frame on sh025 only (p95 <= 0.25 cm; measured 0.02-0.10), and
    reports it on sh020 where the piece bends (p95 0.66-2.07 cm against the unedited lock's own 0.36-0.56).
  - An EMPTY Blast group deletes everything: `drawn_group([])` is `@lock_id==-1` (with an edited lock and no drawn
    one every strand had gone to the drawn branch and stayed at rest).
  - Deleting a drawn lock: 3.8 s -> 0.49 s (`_prim_centres`: the fine scalp's prim centres and groups read in bulk,
    summed in vertex order, bit-identical to the per-prim loop; mesh distances by `primFloatListAttribValues`).
    Update regions gains the same (2.2 s on Helen).
- v0.2b B2 after the independent check t84 (2026-11-22; FAIL on B-1 / B-2 / B-3; `t79_redraw_network/report.md`
  section 8 answers each item):
  - Every adapter write that takes numbers goes through ONE guard, `_finite` (with `_places` for handles and strokes,
    `_in_range` for a factor / width / thickness, `_reach`): a NaN / inf, a wrong shape, a count outside
    HANDLES_MIN..HANDLES_MAX (set_points took 2, 3 and 100) or a value past a limit raises ValueError naming it,
    BEFORE anything is written. A NaN handle had been stored, written as `NaN` into groom_data (not JSON) and lost on
    reload. `set_handle_count` takes a whole number only (7.5 and "7" went through int()); `draw_lock` refuses an
    unknown group.
  - Limits in config (B-2; scale 1e9 segfaulted the cook, width 1e6 cm and a stroke 1e6 cm off the skin ran for
    minutes): LOCK_REACH_MAX_CM 300 (every handle / stroke point from the lock's root; floor-length hair on a 2 m
    character is under 2 m; measured on Helen a 30 m stroke and an 8 x scale still cook in ~1 s, so the cost is far
    off: the hang was 1e6 cm), STROKE_SKIN_MAX_CM 5 (a stroke starts on the skin; a few cm allows one started over
    the hair; t84 minor 4's 80 cm redraw is refused), SCALE_RANGE 0.1-10 a call, DRAWN_WIDTH_RANGE_CM 0.05-10 (the
    footprint is 0.5 x the width round the root: 10 cm took skin from 5 locks, 20 cm from 42 of 61, 40 cm from all),
    DRAWN_THICK_RANGE_CM 0.02-5. Costs in `t79/limits.out`, `reach*.log`.
  - A result within `config.SPINE_STILL` of what is stored or measured writes nothing (no undo step, "nothing
    changed"): rotate with a zero axis or 0 deg, scale 1, the measured handles given back (minor 1). SPINE_STILL,
    ROOT_SAME_CM and DRAWN_ROOT_FADE (the drawn root's fade, 0.25 of the length) live in config (minor 6).
  - `lock_spines(node, ids)` (public, for the viewer state): per lock `spine` (SPINES) and `measured`
    (SPINES_MEASURED, None for a drawn lock), each P / tangent / axis as numpy, and `drawn`. The viewer state
    still reads `_spine_rows(_cooked(...))` (B3's to switch).
  - accept_v02b: e1's identity passes by construction now (nothing written), so e1 adds the case that can fail:
    every handle but the root 5 x SPINE_STILL off, the spine = logic.edited_spine within 0.001 cm (9e-6 / 1.3e-5 cm).
    Found there: that 0.0005 cm spine move regrows hair_back_20 with 2.4 % of its strand points moved past 0.01 cm,
    0.5 cm at most (hair_bang_11: 0.0005 cm everywhere): reported, not graded. v1 replays t84's bad inputs on the
    node. s1 adds hair_bang_05 moved 2 cm (B-3) on sh020 frames 10 / 25 / 75 / 105 / 135 (and the earlier ones).
    r1 and s5 grade against the old build's own spread over 7 of its runs, kept in `<base>_samples/<base key>/
    <scene>_<sha1>/` and reused (`against_base`): NO BUILD IS BYTE-STABLE FROM RUN TO RUN (old build: Helen 0.0022 cm,
    sh020 0.05 cm, sh025 0.084 cm); byte-equal pairs are reported, not required.
  - B-3, hair_bang_05 moved 2 cm in sh020 under U4's deform: length 1.005 at frame 10, then 1.02-1.05 (median; p95 to
    1.17) from frame 25 on, past s1's 2 %. Cause: v0.1's capture folds this lock's unedited spine BACK on itself there
    (its turn total 466-493 deg against 228 at rest, 86-90 deg at one point), so the rest -> frame rotation the
    edited lock rides spins ~180 deg over two spine points and strands 1 cm out are thrown (a 0.76 cm segment became
    2.1 cm). Tried and dropped: the rotations smoothed along the spine (quaternion Gaussian, 2 cm: frame 10 1.005 ->
    1.000, the fold-back frames 1.042, but the tip turn rose to 8.65 deg on hair_bang_11 and 14 deg on hair_bang_05
    against 5; 5 cm: 1.040); the place along the spine kept monotone along a strand and the previous axis carried
    where the width copy is weak (no effect). The deform is run11's. The unedited lock under v0.1 stretches there too
    (p95 1.08). Left to the manager: the line holds on hair_bang_11 and on sh025, not where the hair mesh folds a
    piece back.
- After t84's second round (2026-11-22; the plan's "After 037b's recheck"; accept_v02b v1 / v2, pytest
  `test_grooming_adapter_spines.py`):
  - `groom_data` is read RAW (`data_text(node)` = `parm.unexpandedString()`; also `grooming_masks`): `evalParm`
    expands a backslash, a backtick and `$`, so a lock or layer name `c\` broke the JSON (the node could not cook
    until Undo), `cost $5` read back `cost ` and ``a`b`c`` `abc`. `parm.set(text)` already stored the text as given.
  - Lock ids go through `_lock_id` / `_lock_ids` before anything is read: whole numbers (text of one is left), a bool
    or a fraction refused, a duplicate counted once (rotate [L, L] turned L twice); `set_points` refuses a lock
    given twice. A rotate axis is divided by its largest component first ((1e200, 1e200, 0) overflowed the norm).
  - `tol_cm` in `config.STROKE_TOL_RANGE_CM` (0.01-10); a stroke over `config.STROKE_POINTS_MAX` (2000, cost in
    config) is thinned evenly by index before the fit (`thin_stroke`: 100,000 points drew in 0.1 s; 400,000 took
    159 s); a zero-length stroke is refused by draw as by redraw. A drawn lock's name is text, not only spaces, and
    no other lock's (or missing lock's); `set_drawn` refuses a taper outside 0-1 as `draw_lock` does.
  - Roots under an edit (the manager's decision on part 2): an edit that leaves the root handle in place moves no
    strand root; per strand id the root is the unedited lock's (accept e6, within 2e-7 cm). The edited lock is
    regrown, and `region_join` / `root_place` (and their `groom_` copies) read the mesh as modelled (`mesh_pu`), not
    `MESH_CARRIED`: reading the carried mesh, a turned or bent lock's mesh lay elsewhere over the skin, other skin read
    as under floating mesh (`far_w`: roots sent to the start disc), the joins moved and `root_spread` dealt the ids out
    again (hair_base_07 turned 25 deg: 78 % of roots moved by id, p95 9.3 cm, 16 % off its own root set). Where roots
    sit is the regions' call; a moved root handle marks them out of date (U3 / U5). MESH_CARRIED is still read by
    the mesh display and `region_mesh`.
  - Known, left: the regrowth itself is chaotic in the last bit on a wide cap: hair_base_07's handles moved 1e-4 cm
    move its strands up to 0.272 cm (43 % of points over 0.01 cm) with every root exact (hair_back_05 0.021 cm,
    fringe 0.0002 cm). Carrying the unedited lock's cached strands onto the edited spine instead (the carry rule
    `mesh_carry` uses, per strand point) would make a tiny edit a tiny move; see t79 report 9.3 for the cost.
  - r1 / s5: 20 samples of the old build made from the COMMITTED ed7d0de (`t79/base7_suite` = git archive; t79's
    base6_suite had a rebuilt HDA), graded against the largest difference between any two + 2 float32 steps.
- The shot deform replaces v0.1's (B-3 decided by the user, 2026-11-22; plan "The cause, and the deform that replaces
  v0.1's in shots"; t79 report 9.4-9.6, acceptance s6 = `tests/houdini/grooming/accept_v02b_deform.py`):
  - Why: v0.1's Point Deform (radius `deform_radius` 2 cm, maxpt 100) gave a strand point the motion of every rest mesh
    point within 2 cm, whatever lock it belonged to (47 % of the weight on average from other locks' pieces), and inside
    a hooked fringe piece also the hook's other arm: 19 lock-frames folded on sh020, 10 on sh025, where the piece does
    not fold. Capturing on the own piece alone left the hooks; any deform that follows each lock's own piece moves
    every lock 0.15-1.5 cm p95 against v0.1, so "within 0.1 cm of v0.1" was dropped for shots (the manager).
  - What: each strand point stores `dfu`, its place along its OWN piece (`pu` of the nearest face of that piece, on
    MESH_CARRIED so an edited lock's strands find their place on its carried piece), and each strand its root's
    neighbours on the rest hair mesh (`rnb` / `rnw`, any piece, within `config.ROOT_ANCHOR_CM`), in the capture loop
    (`VEX_PIECE_U`; 4 bytes a point + 48 neighbours a strand where v0.1's capture was 800 B a point). `piece_samples`
    (rest only) puts `config.PIECE_SAMPLES` places along every piece, from 2 sigma to 1 - 2 sigma of `pu` (whole windows:
    a one-sided window at a piece's end sat inward by an amount that follows the point spacing, which a stretching piece
    changes, and kinked strands 80 deg), each listing its Gaussian window's points; `piece_fit` (per frame, parallel
    over the ~2,900 places) gives the window's mean in the frame and its best rotation (Kabsch by `svddecomp`; a local
    linear fit of the centre was tried and dropped: it extrapolated the animated mesh's local jitter at the ends);
    `piece_fk` rebuilds an EDITED lock's centreline from its root with those rotations (U4's rule, no stretch). A
    strand point: e1(u) + (P - e0(u)) * rot(u), past the first / last place carried rigidly by it; its root zone takes
    the translation of its root's neighbours with ONE rotation, the piece's at the strand's root (the root-zone rule,
    2026-11-23; each point's own bent the root half up to 58 deg, v0.1 76), and blends into that over
    `config.ROOT_BLEND` of the strand. One deform for edited and unedited locks; drawn locks pass it and keep the follicle (VEX_FOLLICLE);
    an animated mesh of another point count keeps v0.1's answer (rest pose, `deform_ok`), and so does one with a point
    that is not finite at that frame (`bad_points`, checked each frame in `ANIM_HAIR` / `ANIM_SCALP`; `deform_problem`
    and the drawn locks' line say how many): one inf point of hair_bang_11's piece gave 5,302 NaN strands across 20
    locks with no error (t84 round 3). Mesh / guide display parts are
    still Point Deformed (their own mesh), so `deform_radius` now only drives those.
  - A bad frame's message is of that frame: the panel keeps the scalp's line per data and frame (`adapter.current_frame`;
    kept per data only, a bad frame's line stayed on good frames), and the point-count sentence is not added to it. What
    is NOT covered: the panel does not re-read on a frame change (poll looks at the data), so scrubbing onto a bad frame
    shows the hair at rest with no line until something refreshes it, `deform_problem` is read when Shot deform is
    turned on and at publish, at the frame of that moment only, and the warnings inside the locked HDA reach no artist.
  - Known coupling (t84 round 3): the root zone takes the translation of its root's mesh neighbours from ANY piece
    within ROOT_ANCHOR_CM, so a piece moving on its own moves the root zones of the locks rooted near it: one piece
    moved 5 cm moved 20 neighbouring locks' roots up to 1.25 cm (22-25 %; 50 cm gave 12.5 cm), median 0. Roots off
    the animated scalp follow the lift of those neighbours (t79 9.15: root off vs the neighbours' centre's lift,
    correlation 0.92-0.95; hair_bang_20 at sh020 10 its worst tenth's neighbours lift 0.69 cm, hair_back_03 at sh025
    30 1.47 cm, own piece); turning the stand-off by the scalp's rotation instead of the piece's changes it by 0.25 cm
    at most.
  - An edited lock's root zone turns by the piece's rotation at its root's place on the piece AS MODELLED
    (`VEX_PIECE_U` `rdfu_shift` = that place minus the place on the carried piece, 0 for a lock not edited): read on the
    carried piece the place slid with the edit (hair_bang_19 turned 25 deg: up to 0.11 along a piece whose rotation
    changes fast at the crumple), and its roots sat up to 0.20 cm from the unedited lock's in sh020 frame 10 (t84 round
    3, by strand id). Now 0 by id. Unedited locks (control, 3 runs a build, every strand, sh020 10 / 25 and
    sh025 5 / 25): `rdfu_shift` 0 on all; before against after identical but hair_bang_20 on sh025 (0.0059 cm), which
    two runs of one build also differ by.
  - Frame to frame, every pair (t79 9.18): s6 grades all consecutive pairs of the playbars (sh020 0-120, sh025 0-45; a
    5-frame window had shown a worst of 1.09). As built 41 sh020 pairs are over 1.4 (worst 3.50, hair_base_20 52 -> 53),
    sh025 none. 40 are the root zone's neighbours from other pieces (own-piece neighbours or no anchor: 1 left, the tip of
    hair_bang_03 32 -> 33, not traced); own-piece neighbours move every lock and put more roots off the scalp, so not
    built. Roots carried by the animated scalp (trial, not built): 0 roots over 0.1 cm, but 150 sh020 pairs over 1.4
    (worst 18) and root-zone stretch to 2.3 x on hair_bang_20. A short window hid both: grade every pair.
  - On sh025 13 back locks gain ~52 deg (max 58.6) of joint turn over rest on most strands near the root, under the fold
    rule's 90 (t79 9.20). v0.1's deform (a3b2d08) has it, worse: 20 locks over 30, worst 76. Cause, by experiment: the
    root zone turns each point's offset from its root (up to 13 cm) by that point's OWN rotation along the piece; one
    rotation per strand (the root's) alone makes it 0 locks, 27 deg, and changes no other line: built (t79 9.21; s6
    grades the joint turn on sh025, 30 deg). It moves the hair's distance to its own piece on sh025 by up to 0.18 cm
    both ways (p95 0.230 -> 0.240, worst 0.36 -> 0.26) and costs 4-7 % a frame.
  - Root zone by experiment (t79 9.20; nothing built): the scalp trial's jump is the polygon frame's float32 noise (a 0.09 cm
    polygon turns 2.2 deg while the skin turns 0.03) times the 13 cm lever; the scalp's translation with the piece's rotation
    does not jump (1 pair over 1.4 against 150). A zone over 0.7 of the strand takes the hair off its own piece (0.9 cm):
    always read the hair-to-piece distance beside the joint and stretch lines. `scalp_patch` as first written fell back
    silently where the scalp is coarse (forehead): an experiment that can fall back must count how often it did.
  - A test that reads `groom_data` with `evalParm` makes Houdini evaluate a backtick in a lock name as an expression;
    the failed expression stays in the process's error state and the next SOP verb reports it (t84 round 3:
    ``a%(x)s${HIP}`b``, `grooming_masks._vertex_tables`' attribpromote raised). The tool reads it raw and is not
    affected; tests must read it with `unexpandedString()`.
  - VEX traps met: `vector(prim(...))` / `vector(point(...))` picks the float overload and copies one number into all
    three (roots landed at (x, x, x)): read into typed variables. A rotation fitted to a root's neighbours alone is
    ill-posed where they lie near one line (a ribbon's edge: 0.9 cm with no animation); fitted per root where they
    spread enough it fixed sh025's roots but stretched the root zone (p95 1.10 against v0.1's 1.07): not kept. A
    detail wrangle over every piece's points per frame cost 0.7-0.8 s; the rest-only sample lists + a parallel fit
    0.1 s. Prototype nodes outside the HDA must be force-cooked per frame (an Object Merge of an inner node did not
    pass time dependency on).
  - An edited lock's rebuilt centreline takes its piece's own length change segment by segment (`piece_fk`; the plan
    2026-11-23: the edit adds no stretch of its own): kept at rest length it was 2-4 % off the unedited lock where the
    pieces stretch. A strand's place never goes back along it (`VEX_PIECE_U`).
  - Lines (the plan, 2026-11-23, after the cause was traced: the animation stretches the pieces): unedited strand
    length within 5 % (p95) of its piece's length ratio over the strand's span; edited median within 2 % of the
    unedited lock's at that frame; roots within 0.1 cm (p95) of the animated scalp. s6 run19s6 (all 61 locks, sh020
    frames 10 / 25 / 45 / 60 / 75 / 105 / 135, sh025 5 / 20 / 25 / 40 / 50): 0 folds (v0.1 19 / 10); nothing left behind;
    every edited case (sh020's 20 fringe locks, sh025's 9) within 2 % of the unedited lock and 5 deg; output 1 0.29-0.43 s
    a frame (v0.1 0.94-1.13). Not met, causes in t79 report 9.7: length against the piece on 36 / 5 lock-frames (v0.1 64 /
    25; fringe bang_02/03/04/07/12/14/19/20, back_15); roots over 0.1 cm on 76 / 58 lock-frames (v0.1 78 / 30): the
    animated hair mesh by the roots lifts off the head in the shot (hair_back_03 on sh025: p95 0.45 cm at rest, 1.40 at
    frame 40), and roots that follow the mesh leave the scalp with it; with the animated scalp wired they could follow
    the skin as drawn locks do (not built). Frame to frame (no jump asked): a strand's tip past its piece's last sample
    rides that sample's rotation, which jitters with the end of the animated piece: hair_back_07 sh025 20 -> 21, tip
    0.99 cm against the piece's 0.56.
  - (b), the jump at a piece's end (the manager, 2026-11-23): the cause was 32-bit sums, not the end rotations. The
    shots sit ~330 m from the origin and VEX sums positions in 32-bit floats: a window of ~2,600 points' centre was
    0.34 cm off, by a different amount every frame, so an end place moved 0.95 cm where its points moved 0.53
    (hair_back_07, sh025 20 -> 21: the tip 1.75 x its piece). Every sum of positions (`piece_samples`, `piece_fit`,
    `VEX_PIECE_ROOT`) is now taken as offsets from the window's first point: the tip moves 0.57 cm, the frame-to-frame
    worst 1.09 x. Tried and dropped: replacing a loosely fitting place's rotation by its neighbours', a limit on the turn
    between places (45 deg), and freezing the rotation past the last well fitting place (fit residual over 0.25 of the
    window's size): each folded fringe locks that did not fold (sh020 14 lock-frames, edited tip turn to 66 deg) or sh025
    back locks. Left: hair_bang_20's tip crumples in sh020 frame 10 (fit residual 0.5-0.9 of the window), its places
    flip 45-133 deg and the last strands draw a flat block (look4 `sh020_hair_bang_20_*_f0010_b.png`). Traced
    (t79 9.13): the piece's last tenth folds back on itself and the hair follows it (on the piece within 0.2 cm, places
    right to 0.011); points past the last sample are not the cause. Tried and dropped (t79 9.14): where residual / size
    passed 0.5, points carried by their 8 nearest own-piece mesh points blended by the residual. The line is crossed
    all shot long by sh025's 20 back locks (2.14 on hair_back_15, mid-lock): in 2.6-6 % of their point pairs the
    distance changes over 20 % (p50 1.000), and back hair moved up to 16.4 cm. Why is NOT established (a part of the piece
    moving apart, its points the nearest ones, was assumed, never tested). A residual line does not tell a tip folding back from a piece made of
    parts; nearest points would have to be limited to the strand's own part and place.
  - accept_v02b after the change: s1 grades the edited lock against the unedited one at that frame (the plan's line);
    s5 (three-input scenes) grades the same strands and points a strand and no error, and reports the move from v0.1
    (3.1 / 7.6 cm at most on sh020 / sh025), since the deform that replaced v0.1's moves every lock; r1 (rest) still
    holds this build to the old build's own spread.
- v0.2b lock redraw, B3 viewer state (2026-11-22; sandbox `tests/t81_points_state/`, `report.md` there; GUI acceptance
  `tests/houdini/grooming/accept_v02b_gui.py`, pytest `tests/test_grooming_points_keys.py`):
  - `apps/houdini/grooming_points_state.py`: ONE Python state `config.POINTS_STATE` for Edit points and Draw lock,
    entered by name on the node as Paint is (selects the node, `_came_back` when Houdini drops it, ends on another
    node selected, the node deleted (BeingDeleted), File > New / Open (`hipFile` BeforeClear / BeforeLoad), Esc from
    anywhere (application filter)). It never writes the data: one adapter call a gesture on release (`set_points`,
    `rotate_points`, `scale_points`, `redraw_lock`, `set_handle_count`, `draw_lock`), then the node cooks, or
    `points_keys.HOOKS["write"](node, result)` does it for the panel. A move of handles of mesh locks goes as
    `space="frame"` with the handles that did not move kept exactly (a moved root's cooked place on the skin is not its
    stored place: given back in node space it read as moved again); drawn locks in node space; both in one
    `hou.undos.group` when mixed.
  - The panel's interface: `enter_points(node, ids)`, `enter_draw(node)`, `exit_tool()`, `set_mode(mode)`,
    `set_locks(ids)`, `set_new_lock(width_cm, thick_cm, taper)`, `current_tool()`; `points_keys.STATE` (`tool`, `mode`,
    `lock_ids`, `width_cm`, `thick_cm`, `taper`, plus `held`, `message`, `node`), `points_keys.HOOKS["tool"]` (a list
    of callables, or one) on every change. Paint: `grooming_paint_state.enter` calls `yield_to_paint` (the record says
    `paint`), its leave / end calls `paint_ended`; entering this tool calls `paint_exit` first.
  - Gestures: drag a handle on the view plane through it; the root handle on the ray's hit on the frozen IN_SCALP
    (`intersect`; a miss keeps it), other locks' roots `nearestPrim` onto it: 6e-6 cm off the skin at every event.
    R / E PRESSED arm the next drag (rotate / scale about each lock's root; held through the drag or tapped before
    it, the release is ignored, a second press disarms): Houdini's own R / E would take the viewport to its Edit /
    scale tool, so they are hotkeys of the state's menu (`HOTKEY_CONTEXT`), and the press is seen by the application
    filter. Rotate: the angle on the view plane through the root about the view direction; scale: x2 per 200 px
    right. Shift + drag redraws the lock nearest the press (from the root handle the root stays; from the skin the
    root moves there). minus / plus: one handle less / more on EACH lock (grouped by target count, one undo step).
    Several locks: the same handle of each (`points_keys.map_handle`: root to root, tip to tip, the rest by share).
  - Houdini sends a press and release without motion as ONE mouse event (`ui_event.reason()` Picked, the button
    down, no release after it): handled as a whole click; read as a press it left a gesture open and the next move
    closed it as a click elsewhere (t81 r11). A click on a handle keeps the selection; on hair (the spine nearest on
    screen within 30 px, points behind the camera or outside the view left out) it selects that lock, Shift adds,
    Ctrl toggles; on empty space it keeps the selection. A gesture whose button is no longer down when a key comes is
    closed (`_drop_stale`).
  - GUI tests of a state: map viewport pixels to the GL widget directly (x = widget x, y = height - widget y, read
    live), not by moves read back from the state: after a flipbook the state's events lag and the read-back
    calibration was garbage (r5); redraw the viewport after a flipbook before reading where a handle is (r4 / r7:
    presses 30 px off); find the GL widget once before any state (the HUD's widget sits at the viewport's centre);
    each step frames its own lock (run alone, a step used the default view: handles off screen, r15).
- v0.2b Edit points redesign, B1' model and logic (2026-11-30; mockup A, the user's pick; plan `docs/plans/grooming_v0_2.md`
  "Edit points redesign", spikes t91; tests `tests/test_grooming_tilt.py`, `tests/test_grooming_points_keys.py`; hand-over
  t92 in the session notes):
  - Tilt: `Lock.tilt` / `Orphan.tilt`, radians, one a handle (handle k at share k / (K - 1)); `[]` = none, and absent,
    garbage (bool, text, non-finite) or every value within `config.TILT_STILL` (0.01 deg) reads `[]`. Schema stays 7.
    Independent of `spine`: a mesh lock may be tilted with `spine == []`. `edited` counts a tilt; `reset_spine` clears
    it; `Orphan.from_lock` and `reassign_orphan` carry it (an orphan with only a tilt hands it on; never onto a drawn lock).
  - Along the lock the tilt is a MONOTONE cubic (`logic.tilt_at`, the rule the network's VEX must match): uniform knots
    x = u (K - 1), slopes `tilt_slopes` (interior 0 where the neighbouring deltas differ in sign or one is 0, else the
    harmonic mean 2ab / (a + b); ends delta / 2), Hermite on each span. Not Catmull-Rom (t91: 12 % overshoot); the moves
    keep their Catmull-Rom. No value leaves the range of its two handles (test over 40 seeds).
  - `resample_tilts(tilts, K)` on a handle-count change AND on a redraw (by share along the new curve); same K =
    unchanged. `set_tilts(tilts, K, {k: rad}, add=False)` (ValueError for a bad handle or value), `lock_tilts` (numpy,
    zeros when none), `flat_tilts` / `unflat_tilts` (prim array beside `edit_cp`, `[]` when no tilt), `clean_tilts`.
    Rotate / scale leave tilts alone.
  - Config: `UNDO_SPINE["tilt"]`, `UNDO_PICK` (pick locks / handles), `PICKS_PARM` "edit_picks" (name proposed for the
    hidden pick parm), `HANDLE_PX` 24 x the UI scale (hit radius `points_keys.handle_pick_px`: 12 at 1, 18 at 1.5),
    `HANDLE_CORE_PX` 11, `HANDLE_DRAW_RATIO` (corrected in B5', below: 15.5 x 1.25 / 24).
  - `points_keys`, the pick model: `ToolRecord.step` Select / Edit (Enter edits the picks, a double-click one lock, Esc
    Edit -> Select -> off; Edit never picks another lock, it says "Esc picks other locks"). `Picks(locks, handles)`
    with canonical JSON (`from_json` never raises). Houdini's modifiers (`pick_mode`): none replace, Shift add, Ctrl
    remove, Ctrl + Shift toggle; N all, Shift + N none (`key_pick`). A lock is in a box when its spine CROSSES it
    (`spine_in_box`, Liang-Barsky), not only when a point lies inside. In Select a plain click on empty space picks
    nothing (Houdini's rule; the first state kept the selection; not asked of the user). `drag_targets` says which
    handles a drag moves. T / R / E are Houdini's handle modes now: no held keys, the key filter takes Esc only
    (`filter_takes`), menu items carry no hotkey. Hover tooltips (`lock_tooltip`, `handle_tooltip`, after
    `HOVER_DELAY_S` 0.4), Ctrl snaps a tilt to 15 deg, HUD rows per step (`hud_template(tool, step)`).
  - B3' dropped the first state's leftovers (`HELD_KEYS`, `KEY_ROTATE`, `KEY_SCALE`, `PICK_PX`, `click_selection`,
    `HANDLE_CM`, the R / E hotkeys); B4' moves `held` to "redraw" only.
- v0.2b Edit points redesign, B2' network and adapter (2026-11-30; sandbox `tests/t93_b2_network/`; acceptance
  `accept_v02b.py` t1-t9 + `accept_v02b_tilt_shot.py`, pytest `test_grooming_adapter_spines.py`):
  - Tilt: `cook_assign` writes the prim float array `config.ATTR_EDIT_TILT` ("edit_tilt", `edit_tilt_values` =
    `logic.flat_tilts`, [] = none) beside `edit_cp`; `cook_drawn_locks` writes it on a drawn lock. `lock_keys` leaves it
    out of a lock's key while it is empty (`_KEY_SKIP_ATTRIBS`, appended only when not empty), so an untilted lock keeps
    its key and strands byte for byte (also with groom_data written without B1's `"tilt": []`). `spine_edit` sets
    `edited` 1 for a tilt alone (the spine itself is not changed), so `mesh_carry` turns the carried mesh by it and the
    shot deform's `piece_fk` rebuilds it (t91 S4: a translation, the turn kept within 0.07 deg on sh020 / sh025).
  - The turn is the LAST step of `strand_smooth` (`VEX_STRAND_TILT`, both ways out of it), the user's decision: each
    point's offset from the spine where the smoothing measured it turns about the spine's `tangentu` (root -> tip,
    right-handed: width axis towards thickness axis) by tilt(its arc-length share of the spine), faded in from the root
    by `smooth(0, fit_blend, v)` as fit_to_lock blends the root. `VEX_TILT_FN` is the port of `logic.tilt_at`
    (monotone Hermite, slopes computed in VEX) with `tilt_shares` / `tilt_share` (primuv's u on an open polyline is
    uniform BY VERTEX, measured: the share is the mix of the segment ends' arc shares); a VEX function returning an
    array needs the `function` keyword. t2: VEX = logic within float32 on 15 lists, no value outside its neighbours.
  - Measured (Helen, rest): a 90 deg tilt at the middle handle turns the cross-section 89.5 deg (hair_bang_11) and 85.9
    (hair_back_05); the back lock's 4 deg is `hairclump`, which runs after the turn (clump 0: 89.2). Shots: every
    frame within 0.07 deg of rest, roots by id 0.0 cm, length ratio 0.997-1.005.
  - The scalp (t6): nothing keeps a tilted strand off the skin. A cap lying on the head (hair_base_07, half width
    2.03 cm, spine 0.68 cm over the skin) turned 90 deg puts its edge 1.38 cm into the head (predicted 1.35): 10,618 more
    points under the scalp; the fringe and back locks none. The user's decision (2026-12-01): a tilt into the scalp
    is the artist's call, the angle is kept and nothing pushes strands out; t6 reports it as a KNOWN limit.
  - Adapter: `set_tilt(node, {id: {k: rad}}, add=False)` (one undo step `UNDO_SPINE["tilt"]`, K = the lock's handles
    now), `lock_handles` adds `tilt` (K values, zeros when none) and `tilted`; a tilt alone keeps `spine == []` (every
    `lk.edited` that meant "has control points" is now `lk.spine`: `_handles_now`, `edit_cp_values`,
    `set_handle_count`); `_store_points` and `set_handle_count` resample the tilt by share on another count (redraw
    too); rotate / scale leave it; reset clears it (model). `spines_from_publish` / `import_spines` carry it.
  - Picks: hidden string parm `config.PICKS_PARM` ("edit_picks", `points_keys.Picks` JSON), in `_KEY_SKIP_PARMS` and
    read by no inner node: a pick cooks nothing (t8: no inner node's cookCount moves). `set_picks(node, picks|json)`
    writes WITH undo, one step `UNDO_PICK["locks"]` when the picked locks change else `["handles"]`, nothing for the
    same picks; `picks(node)` reads it raw; OnLoaded clears it (`loaded_resets`).
- v0.2b Edit points redesign, B3' viewer state (2026-11-30; sandbox `tests/t94_b3_state/`, GUI smoke `gui/t94_gui.py`,
  run3 25 / 25; pytest `test_grooming_points_view.py`, `test_grooming_points_state_source.py`). It replaces the B3 notes
  above where they differ (R / E held keys, the octahedron handles, a nodeless state entered by name):
  - Edit points is the node's OWN state: `config.POINTS_STATE` == `config.HDA_TYPE`, entered with
    `enterCurrentNodeState()` (the panel, or Enter over the viewport), `onEnter` with the node. Registered by the HDA's
    OnLoaded / OnCreated (`grooming_adapter.register_points_state`, deferred, UI only), so Enter works before the panel
    is opened. Entered by Houdini while the record is not ours it starts Edit points on the parm's picks; while Paint is
    on it stays passive (Paint takes the viewport back). Leaving never goes to `enterCurrentNodeState` (that is us).
  - Houdini's `xform` handle is bound dynamically (`bindHandle("xform", HANDLE, cache_previous_parms=True)`), placed once
    the picks settle (one deferred `update`, identity values, pivot = picks' centre or the picked roots' centre). The
    drag's transform is built about OUR pivot (`_handle_matrix`), written once at Changed through `set_points` (no
    `beginStateUndo`): measured one undo step, "Transform Handle Change", no cook during the drag, 0.68 ms a move;
    a drag that changes nothing writes nothing. Houdini gives a press over any part of its handle to the handle
    before the state: its arrows cross the tilt rings, so the handle hides while the mouse is on a ring (t94 run2).
  - A ring is an ellipse at a slant: its near side crossed its own disc (run1, 14.5 px). The ring wins outside the
    disc's core (`_edit_hit`), and `RING_PX` is 2 x the disc.
  - Discs are `GeometryDrawable` SmoothCircle points with `fade_factor` 1.0 (AdvancedDrawable: occluded parts kept):
    drawn over the hair near and far without moving them toward the eye (t91 S3's open problem). Radius
    `pk.handle_draw_radius()` gives 30 px at UI scale 1.25 = HANDLE_PX x scale (GL grab, run3). Houdini DOES scale a
    point's radius by its UI scale (B5' below; run3's 30 px held only at 1.25).
  - A press on empty space in Edit returns False (Houdini's handle may take it; `onBeginHandleToState` then drops our
    gesture); a plain click within `GIZMO_PX` of the handle is left alone. Double-click is Houdini's own
    `onMouseDoubleClickEvent`. Esc: the filter and the state's transit both may see one press: `_esc_once` (0.15 s).
  - Double-click and the node's selection (t172, the user: "a double-click on a lock exits Edit points"; the record
    held five ends "the node is no longer selected", the last session entered by Enter after a run of Ctrl+Z, its
    double-click's first press ending it). Houdini enters a node's state on Enter for the CURRENT node, selected or
    not, and a press the state leaves to Houdini (in Edit, one on no handle) gets Houdini's own pick. Now: the
    double-click is always consumed (no selector is bound); a press within `DOUBLE_PRESS_S` / `_PX` of it, not on a
    handle, ring or grip, is taken as nothing (`_double_press`); and only ANOTHER selected node ends the tool
    (`_keep_selected`): with nothing selected the node is selected again, undo off (`STATS["reselected"]`), at a
    press, a draw and in `_came_back`. `STATS["mouse_trace"]` keeps each press / double-click with the selection.
    Which of these the user hit is not proven headless: GUI check `tests/houdini/grooming/accept_t172_dbl_gui.py`.
  - In Edit, a double-click on empty space (no lock, handle, ring or grip) leaves the lock as Esc does: Select, the
    lock still picked (from a lock edited alone, the earlier picks) (t172d, the user 2026-12-10). GUI check d6 in
    `accept_t172_dbl_gui.py`.
  - The tool's line (`pk.status_text`) is the viewer state's prompt, `scene_viewer.setPromptMessage` (`_prompt`), sent
    only when its text changes and cleared in `_close` (t172b, the user: the status line flickered while Edit points
    was on). Since 318a8f3 `show()` wrote it with `hou.ui.setStatusMessage` on every update, a line Houdini also
    writes the state's own prompt to. One-off messages still go through `_say` (status message).
  - Nothing may loop with the mouse still (t172c, the user: CPU high and the status line flickering with Edit points
    idle). The cause, measured in GUI Houdini on Helen: `_show_toolbar` wrote the hidden Tip taper field on every
    show, and Houdini echoed the write back as `onParmChangeEvent("taper", 0.0)`. `field_change` found no change and
    returned {}, which `onParmChangeEvent` took for a refused value, so it showed again.
    - Before: ~225 events and 19 shows a second, each a viewport + HUD redraw (and, before t172b, a status line
      write), 0.53 core idle (0.11 with the tool off).
    - Now (`points_keys.field_echo`: an echo shows nothing; `bar_put`: a toolbar parm is written only when its text
      changed): 0 events, 0 shows, 0 draws over 10 s, 0.16 core.
    - The docstring's "writing it calls no onParmChangeEvent" was wrong for that field.
    - The Tool menu's echo too (t199 OL23, as its token or index): with the record in Select and the viewer still in
      the node's state (`exit_tool(leave_viewer=False)`), it dropped `bar_put` and showed again, 16-18 times a second.
    Also guarded (not the cause measured; no loop was seen): the panel's poll draws
    lost overlays again at most `OVERLAY_RETRIES` (2) times in a row for one tool, setting and viewer state
    (`adapter.viewer_states`). Before, a viewer that disabled the new drawables at once got the scalp / source mesh
    copied and drawn every 400 ms. `onDraw` empties the rings and grips once outside Section, not on every draw.
    Probe in a GUI Houdini: `tests/houdini/grooming/probe_t172c_idle.py` (`mark()`, wait, `report()`).
  - The view is written by the state only (`_apply_view`: the focus parm directly, `set_strands`, X-ray Strong while
    Edit, the X-ray before restored on leaving Edit); `set_focus` and `setCurrentGeometrySelection` are never called.
  - X-ray off wins while editing (the user, 2026-12-11: "tắt xray không có tác dụng khi edit"; main d33973f):
    `view_rule("edit", ..., xray_on=False)` was `(locks, locks, True)`, Strong whatever the panel's X said, so the
    state wrote `xray_opacity` 0.25 and the off did nothing. Now off = the whole groom as it renders (focus none,
    strands all, no Strong, the X-ray before restored), as Select; on keeps Strong while Edit. The panel's X reaches
    the state through `set_xray_on` (`toggle_xray`, `enter_points`). Test: `test_grooming_points_view.py`. GUI Houdini check
    (state API, no real mouse, 2026-12-11): `tests/houdini/grooming/accept_xray_off_edit_gui.py`, 4/4 (Strong 0.25 on, 0.4 as before and
    whole groom off, Strong again on, restored on leaving Edit); sandbox `tests/t178_xray_off_edit/`.
- v0.2b Edit points redesign, B4' panel (2026-12-01; sandbox `tests/t95_b4_panel/`, `report.md` there; pytest
  `tests/test_grooming_spine_panel.py`). It replaces the B4 notes above where they differ (mode cells, key chips,
  R / E / Shift held for one drag):
  - ONE WRITER while Edit points is on (`spine.state_owns_view`: the panel's tool is Edit points, or the state's
    `current_tool()` says so after Enter over the viewport): `controller._sync_viewport`, `set_xray` and the poll's
    viewport-selection read return at once, so the panel writes no focus, strands, X-ray or Houdini selection. The
    panel's X goes to the state (`set_xray_on`, also before `enter_points`); the X-ray level chosen meanwhile is set
    when the tool ends (`_view_back`: one `_sync_viewport` and the level, when the panel or the state ends it).
    `test_the_panel_writes_no_focus_strands_or_xray_while_edit_points_is_on` fails if the guard in `_sync_viewport`
    goes.
  - The selection follows the picks parm (`adapter.picks`, read in `poll_spine` -> `_follow_picks`, compared by its
    JSON, never written back): empty picks = nothing selected (Houdini's rule). A tree click still picks
    (`spine_follow` -> `set_locks`, one undo step). An adapter without `picks` keeps following the record's
    `lock_ids` (`_follow_state_locks`).
  - Tool bar: icon cells (`ui_spine._Cell.show_as`); the cell that is on names itself from NARROW_PX; keys only in
    tooltips. Strip: who (with the picked handles: "2 locks, handle 3 of hair_base_15"), Redraw (`toggle_redraw`:
    `set_mode("redraw")`, off = `set_mode(<record's mode>)`; `held` is only "redraw"), Handles (icon, number, minus /
    plus, auto), Tilt (icon + field in degrees, `set_tilt_deg` -> `adapter.set_tilt` for every picked handle, one undo
    step; the same value writes nothing; "mixed" placeholder; disabled until a handle is picked), Reset shape.
    No Move / Rotate / Scale cells: Houdini's handle owns T / R / E (the HUD shows the mode).
  - Enter in the panel (`enter_key`): Edit points on, then Select -> Edit (`set_step`); never off. Esc in the panel
    goes through the state's `escape` (Edit -> Select -> off); the radial menu still toggles (`toggle_tool`).
  - Properties: a Tilt detail under Shape (`spine.tilt_detail`: "handle 3 12°, handle 4 30°"; several locks
    "2 tilted: ...").
- v0.2b Edit points redesign, B5' GUI checks with REAL input (2026-12-01; sandbox `tests/t96_b5_gui/`, `report.md`
  there; GUI acceptance `tests/houdini/grooming/accept_v02b_gui.py` + `real_input.py`, rewritten for the node state):
  - Real input is Win32 `SendInput` from inside the Houdini under test (`real_input.py`): keys go through Houdini's
    own hotkey paths (posted Qt keys skip them: t90 / t91). It takes the user's mouse and keyboard focus, so it runs
    only with the user's OK. Guards: a key or press only while Houdini is the foreground window and the window under
    the cursor is ours (a window over it on the secondary monitor: `raise_top` first, SetWindowPos without
    activation); the run stops when someone moves the cursor (it did once, safely). `hou.ui.paneTabOfType` /
    `posToScreen` (network editor: origin bottom left) map points; `__file__` is not defined in a `-foreground`
    script (Houdini exits silently on that NameError).
  - Found and fixed: (1) Edit points entered in the viewport (Enter over the node, a double-click) left the panel
    on Select all session, no strip / Tilt / Redraw: only `set_tool` hooked on the record. `poll_spine` now adopts
    the state's tool (`_adopt_state_tool`: same node, not over Paint). (2) Shift + = is Houdini's viewport
    "Turn On Viewport Subdivision" (`h.pane.gview.increase_subd`), run before the state saw "+": the state binds it
    as its `handles_more` item's hotkey (`pk.MORE_HOTKEY`, context `h.pane.gview.state.sop.<hou.text.encode(STATE)>`,
    the only binding; letters stay Houdini's). (3) The keypad comes as "PadPlus" / "PadMinus" (`MORE_KEYS` /
    `LESS_KEYS`). (4) Houdini multiplies a drawable's point radius by its UI scale: radius r draws ~1.24 x r x scale
    px (t91 S3 at 1.25 15.5 -> 24, t94 1.25 19.4 -> 30, t96 1.5 23.25 -> 43), so `handle_draw_radius` is one radius
    for every scale (`HANDLE_DRAW_RATIO` = 15.5 x 1.25 / 24): measured 24 px at UI 1, 36 at 1.5 (it drew 43 px over
    the 36 px hit area at 1.5 and ~19 under 24 at 1). (5) A deleted node: Houdini exits the state after the node is
    gone, `_on()` was False in `onExit`, `_came_back` never ran and the record stayed on Edit points; `onExit` now
    asks `_came_back` whenever the record has the tool on.
  - Measured with real keys (Helen, final run 35 / 35 at UI 1, 15 / 15 at 1 and 1.5): T / R / E switch Houdini's
    handle (mods tx / rx / sx), both picked handles move / turn / scale together, one "Transform Handle Change" step a
    drag, 0 cooks during it, Ctrl+Z back to 0.0 cm. Y and M after E left the handle in scale (their meaning in
    Houdini's xform handle was not looked up). D opens "Display Options" and changes nothing of ours. Enter, Esc (one
    step a press, over the viewport and the panel), N / Shift + N, - / = / + / keypad, X (no panel write). Hover outline
    0.03 s, tooltip 0.39-0.43 s. Ctrl on the ring: -60 deg. The Tilt field: Enter, Tab and a click into the viewport
    each set the value, one step (the click away also drops the picked handles, a "Pick handles" step after it).
    The undo walk of t90 section 3: every Ctrl+Z one step back (tilt, pick, move, pick ...), the state's picks and the
    panel's selection follow; Edit stays until no lock is picked. 38 view writes while the tool was on, all the
    state's, no flicker pair. A drawn lock from Draw lock entered while Edit points was on; Paint without a paint layer
    refused (Edit points stays); another node selected, File > New and a deleted node end the tool, no traceback.
  - The ring's dial reads a drag as an angle about the handle's centre on screen: a drag ALONG an edge-on ring (its
    ellipse) turns it a few degrees only (-7 for a fifth of it): drag round the centre.
  - At UI scale 1.5 the docked panel cannot go under ~570 px (its minimum; the desk gave 540): "docked at 400" holds
    at UI 1 only.
- v0.2b Edit points redesign, B6' fix round after the independent check t97 (2026-12-01; sandbox `tests/t98_b6_fixes/`,
  `report.md` there; probes `tests/houdini/grooming/t98/`):
  - The tilt turns each strand AFTER hairclump (`strand_tilt`, a prim wrangle between `clump` and `length_frizz`; it
    writes nothing for a lock with no tilt). hairclump builds each clump's curve from its strands point by point, so a
    turn made before it leaked along the lock: a flipped hair_bang_11 tilted 45 deg at 1/3 turned 8.3 / 11.1 deg at
    2/3 / 4/5 where the rule says 0 (with clump 0: 0.02 / 0.0). After: 0.01 / 0.0; hair_back_05's 90 deg reads 88.6
    (the 4 deg t3 used to lose was the clump). Near the root (share 0.2) a flipped lock's strands spread (IQR ~20 deg):
    the root fade is per strand (`fit_blend`), so a strand's angle there depends on where it joins.
  - grooming-check measures a tilted lock in its tilted frame (`qc_metrics.tilt_directions`, `tilted_frame`): the
    turned / fold measure compares each hair segment with the direction the asked tilt gives it (spine tangent +
    dangle/ds (t x offset), the turn per length ALONG the spine, the offset at the segment's middle), the drawn
    lock's width / thickness axes turn by the tilt there; root fade from `fit_blend` when the hair has it. No tilt =
    the numbers as before (control groom identical). Limits not moved. A 5 cm spike across hair_back_05 still fails
    (0.278 tilted, 0.29 untilted); gentler faults (2-3 cm over a tenth or more) stay under 30 deg on that long lock
    with 32 points a strand.
  - Esc is a pure rule (`points_keys.escape_action`): during our drag it drops it and the held button does nothing
    more until it is up (`GESTURE_CANCELLED`: the next event with it down started a box and wrote a "Pick handles"
    step); during Houdini's handle drag it marks the drag cancelled (no write; Houdini's own handle still follows the
    mouse until release); a second Esc does nothing; else the step. Esc while the right-click menu is open only
    closes it: `onMenuPreOpen` marks the menu open until the next action / mouse / key event in the viewer
    (`_menu_takes_esc`; Houdini's menu is its own window, Qt's popup check does not see it). A menu closed by a
    click in another pane leaves the mark: the next Esc there is lost once.
  - `onMenuPreOpen` relabels the items by step (`points_keys.menu_labels`): the template holds an id once, so Edit
    said "Pick all locks".
  - The HUD's handle mode follows T / R / E at once: after a key the state did not use, `_sync_handle_mode` reads
    the handle's settings (`settingValue("translate" / "rotate" / "scale")`, `points_view.mode_from_settings`),
    else the key (`points_keys.mode_key`).
  - Several roots picked: within `GIZMO_CENTRE_PX` (16 x scale) of the handle's centre no ring is hit (the pivot is
    the roots' mean, among their rings), and leaving a ring shows the handle at once (not deferred). Every picked
    root is snapped onto the skin in the preview of move, rotate AND scale (`points_view.snap_roots`), as the commit
    does.
  - A drag on an unpicked handle writes its pick with the move at release, inside the move's undo group: one step.
  - Panel: Enter in a strip field (Tilt, Draw lock's width / thickness / taper) lets go of the keyboard
    (`ui_spine._gives_focus_back`; the panel's own Enter shortcut takes Return before the field, so it clears the
    field's focus too and editingFinished sets the value on the way out). The narrow view bar puts its toggles under
    the combos when one line does not fit (`GroomingUI._fit_view_bar`; at UI 1.5 and 540 px Deform lay over Color
    by). `handle_draw_radius()` takes no argument.
  - pytest's offscreen Qt has no font folder here unless `QT_QPA_FONTDIR` is set: text is drawn as boxes, wider
    than real text, so widths that depend on words are measured with a script that sets it
    (`tests/houdini/grooming/t98/panel_fit.py`), not in pytest.
  - T / R / E never reach the state's `onKeyTransitEvent` (Houdini's handle takes them), and `hou.Handle.settingValue`
    returned None for the xform's translate / rotate / scale: the HUD's mode is read from T / R / E in the application
    key filter, over the viewer only (`_mode_key_seen`), never taking the key. Y is not followed.
  - The key filter runs Esc and T / R / E AT ONCE, never through hdefereval (t173, session 113, 2026-12-10): in a GUI
    Houdini a deferred call ran only at the NEXT input event, so an Esc during a drag ran after the release had
    written the drag's undo step and then stepped Edit back, each Esc acted one press late ("the first Esc is
    swallowed"), and the HUD named the mode of the key before. `escape()` already ran at once from
    `onKeyTransitEvent`; the filter does the same, and calls `state.show()` after a mode change. T / R / E name their
    own mode in `_sync_handle_mode`: Houdini's handle takes the key after the filter, so its settings still hold the
    mode before it. Other deferred work (isolate on I, status lines, the handle's placement) is unchanged.
    Pytest `tests/test_grooming_points_esc_now.py`.
  - The node's focus / strands / X-ray are written once per action (f1). An undo's refresh (`_parm_changed` ->
    hdefereval) waits for the next input, so whatever input comes first reads the pending picks without the view:
    a press (`refresh(view=False)`, `view_due`, 0327eea) and a step event, Esc / Enter / double-click
    (`_step_event`, t173 b7h: an Esc stepped on the old picks, the refresh wrote focus 31, the double-click 32 0.14 s
    later). `_apply_view` clears `view_due`. Pytest `tests/test_grooming_points_keys.py`.
  - A handle drag snaps only the roots it MOVED: snapping a root a rotate about it left in place moved it 0.40 cm
    (GUI h1).
  - GUI runs with real input: Monos's hung-DCC window (`MONOS_HUNG_DCC`) takes the foreground while the GUI Houdini
    is busy and stops the run; `real_input` now names the window that took it.
- v0.2b B7' after the user's second look (2026-12-03; sandbox `tests/t100_b7/`, plan block "B7'"; mockup C of t100, the
  user's pick):
  - Tips: fit_to_lock's `found_ratio` scales the offset of a face found BEHIND the asked place (towards the lock's
    root; a flipped lock's root is pu 1) by the mesh's width here over there (`mesh_w`, never wider). `mesh_w` is the
    mesh's width by place along the spine (node `mesh_width` on SPINES_RAW, from measure_samples; carried by
    spine_flip): lock_width is measured by bands of distance along the mesh and a cap's last bands took in its wide
    edge. strand_smooth smooths the offset as a share of lock_width (NOT mesh_w: that turned hair_base_03 and put
    back locks outside, t100 qc3 / qc4). grooming-check `tip_end_wide_worst` (last 4 %, mesh sampled on its faces).
  - Width / thickness per handle: `Lock.widths` / `thicks` (multipliers, `logic.section_*`, `set_section`), prim
    arrays edit_width / edit_thick -> node `edit_section` -> point factors edit_wf / edit_tf (only once a lock has
    one; `_KEY_SKIP_POINT_ATTRIBS` keeps them out of every lock's key, the prim arrays are in it when not empty).
    The made mesh's keys too (t200 OL5, also edit_share, which cook_assign adds once a lock has uneven handles):
    `made_shared_key` leaves their existence out and `made_lock_keys` a lock's values while they are the default the
    VEX reads as no attribute (1; []), so the scene's first Width / Depth handle or uneven handle builds one lock's
    made mesh, not every lock's (t199 P38: 150-330 ms). Making them always exist instead (t199 OL5) would add them to
    output 0 (Guides). Pytest `tests/test_grooming_first_edit_keys.py` reads the VEX's reads.
  - `thick_min` (setting, default 0.3, the user's pick): the strands' spread through the lock raised to thick_min x
    its width, an oval across (`logic.thick_floor`), after Lock thickness x. 0.4 failed lock_outside (0.386).
  - The MADE MESH (item 14, the user's call): `made_mesh` (VEX_DRAWN_CARDS) -> `MADE_MESH` builds EVERY lock (a drawn
    lock's proxy card among them) from its edited spine: section = the measured section about the spine joined with
    the mesh's own extents by place (`mesh_alo / _ahi / _mlo / _mhi` on `mesh_width`; either alone left hair out),
    times Lock width / thickness x and the per-handle factors, raised to the minimum thickness, twisted and tilted.
    Advanced: `mesh_sides` (Made mesh section: "8" oval, the default by the user's pick, "4" box, "2" flat ribbon;
    the VEX reads the menu's TOKEN, `atoi(chs())`), `mesh_modelled` (Show modelled mesh: the mesh display shows the
    modelled pieces, MESH_CARRIED, with the drawn locks' cards, for comparison; switch `mesh_view`). Prim
    `card_lock`, `card_drawn`, `name`, point `piece`, vertex `uv` (B8'). It never feeds the fit, the regions or the
    capture: output 1 is byte-equal whatever the section or view. Output 2 "Mesh" = MADE_MESH without the card
    attributes, vertex N from a Normal SOP (`mesh_out_normals`, B8'); Publish writes it to
    `<asset>_grooming_mesh.usd` (`PUBLISH_MESH_USD`, one Mesh prim per name under /groom_mesh, normals and st).
  - The mesh display's merges (B8', t106 should fix 1): Houdini's Merge warns "mis-match of attributes" when an
    attribute is on some inputs only. The modelled pieces get `card_lock` -1 / `card_drawn` 0 and lose uv
    (`mesh_card_attrs`, `mesh_no_uv`), the made mesh loses uv for the view (`made_mesh_view`), the coloured mesh
    loses piece and the card attributes (`mesh_display_attribs`) and, for `display` only, name (the merged strands
    have none; the packed hair of `display_fast` has one). An attribdelete of an attribute that is not there warns
    too ("no match"): delete only what the input always has.
  - Edit points picks where a lock is DRAWN: `adapter.lock_shapes` (MADE_MESH triangles, cached per cook) ->
    `points_view.ScreenMesh` (pick front-most by depth, `through` = nearest on screen; box by samples). Ctrl+A is a
    state hotkey (`ALL_HOTKEY`); Esc in Select with picks picks none. Esc while Houdini's Display Options is open
    closes it first (`_close_display_options` in the key filter, the user's call), the next Esc steps the tool
    back; other windows get their Esc (`_esc_elsewhere`, not Houdini's main window or the panel's,
    `points_keys.HOOKS["panel_window"]`). Orientation = the xform handle's pivot rotation (`pivot_rx / _ry / _rz`,
    `_handle_matrix` builds with pivot_rotate); View follows the camera on draw. Record fields `orient`, `through`
    (view state, not saved). Seen in the GUI (t100, t106): the handle takes the pivot rotation, Ctrl+A, Esc in
    Display Options.
  - The HUD's handle mode during a drag (B8', t106 should fix 2): Houdini's handle setting (translate / rotate /
    scale, read at the drag's start, `_settings_mode`) first, else the parms the drag changed (`points_view.
    drag_mode` / `handle_mode`: scale, then move, then rotate; in Local, Scalp normal and View Houdini lists rx / ry /
    rz beside the t* / s* of a move or scale drag).
  - HUD key column: Houdini's own key names only ("Ctrl+A", "LMB", "LMB drag", "esc"...); a word it does not know
    ("click empty", "drag the ring") is drawn with "+" between words over several lines (t106 nit 4): the gesture
    goes in the label.
  - Double-click in Edit with several locks edits that one alone (`points_keys.solo`, LIVE["solo_from"]); Esc gives
    Select with all the earlier picks. Where `_step_event` changes the step it sets that step's HUD template BEFORE
    writing the picks: values for rows the template lacks raise KeyError in Houdini's HUD handler, and the state's
    double-click and hotkeys after it did nothing (B7' GUI pass 2).
  - Lock operations, each ONE undo step, in the right-click menu, the HUD and as state hotkeys (`LOCK_OPS`):
    Duplicate Ctrl+D (`duplicate_lock`), Copy Ctrl+C (`lock_record`), Paste lock Ctrl+V at the skin under the mouse
    (`paste_lock`), Paste shape Ctrl+Shift+V on the picked (`paste_shape`: the edit in the root frame, roots kept),
    Remove Del (`remove_locks`: a mesh lock excluded, a drawn one deleted). A mesh lock's copy keeps its measured
    profile as `card_widths` / `card_thicks`; Paste shape gives only the source's own edit. A copy's message names
    three locks it took skin from, then "and N more" (`logic.names_text`, t106 nit 2); Draw's names them all.
  - Mesh-only drag (`_live_mesh`): while the view draws no hair, a drag writes the moved handles with undo off and
    cooks at most every `LIVE_MESH_S` (0.03 s), the data put back before the release's one undo step (and on Esc).
    The release event's own tick (`c["releasing"]`) writes nothing live once a tick wrote (t199 OL1): `_live_back` put
    it back at once, 54-132 ms after a still hand. A drag released on its first tick still writes as before.
    GUI tick ~0.05-0.06 s for 1 lock (61 locks 0.052 s); never in a view that draws hair (3.7 s for 61 locks).
- v0.3 effects stack, B1 model (2026-12-03; plan `docs/plans/grooming_v0_3.md`, block "B1 model": the contract for
  B2-B4; pytest `tests/test_grooming_effects.py`):
  - `groom_data` schema 8: `effects` (bottom = first applied), `effect_id_high`, `sections`, `section_id_high`. The
    record and the pure rules live in `effects.py` (no `hou`); `model.py` holds them in `GroomData`. Base effects
    (section, clump, tilt, length, frizz; fixed ids, never removed) are always there; Section shape is pinned at the
    bottom (Q12); Lock tilt is always on and carries no influence. Base params link the lock's settings by
    `"setting:<key>"` (Q3), so per-lock values keep resolving built-in -> defaults -> group -> lock.
  - Migration 7 -> 8 makes the base stack in today's order and moves the node's `clump_size` / `frizz_amp` /
    `frizz_freq` into it: `migrate(raw, legacy)` / `from_json(text, legacy=...)` take the scene's values, else the
    HDA's defaults. Those numbers stay in the parms' units (scene units; frizz frequency over the whole strand) so a
    migrated scene passes the same floats. New effects use cm.
  - The `section` setting is a dict inside `overrides` (Q10's typed exception). `resolve()` returns numbers only,
    `resolve_section()` the shape; `model.numeric(overrides)` for code that formats settings as numbers. Its built-in
    is `"auto"` = today's section (S4: today's drawn lock fills its box), not "ellipse": a migrated drawn lock stays
    unchanged (flagged to the lead for the user).
  - Effect masks are MaskLayer rows of kind `effect_paint` / `effect_fill` with `parent` = the effect's id, ids from
    the density layers' counter, kept at the end of `masks` by `_normalize`; `mask_layers` / `density_layers` never
    return them, `has_layers` does. `grooming_masks` still tests `kind == "paint"` in `_write` (keeps a layer's data),
    `PaintSession` and `publish_masks`: use `model.PAINT_KINDS` there before an effect is painted.
  - A stored schema 8 stack with an effect kind or field this build does not know raises `effects.NewerEffect` (a
    ValueError), as a newer schema does; an effect without a text kind, wrong types, NaN, a missing or doubled base
    effect, a mask of a lost effect, a bad outline or section setting are cleaned without raising.
  - Section tables: one shape model for `r_at`, `area`, `cum_area` and `area_map`: between two rays R^2 is linear in
    the angle (a linear R put the map's points up to ~1 % outside its own radius).
- v0.3 effects stack, B2 network (2026-12-03; plan `docs/plans/grooming_v0_3.md`, block "B2 HDA"; sandbox
  `tests/t109_v03_b2/`, `report.md` there; pytest `tests/test_grooming_effects_net.py`):
  - Files: `tools/fx/grooming/effects_net.py` (pure: a lock's resolved stack as flat arrays, `pack_lock`, `acts`,
    `stack_key`, `reaching_stack`, `KIND_CODES`, `STRIDE` 32 / `P0` 10 slot layout) and `apps/houdini/grooming_fx.py`
    (the HDA's two Python SOPs, `legacy_of`, `read_data`, `set_solo`). The adapter only imports it: `read_data`
    migrates with the node's own `clump_size` / `frizz_amp` / `frizz_freq` (hidden parms now, kept for that),
    `cook_lock_keys` appends `fx_key` after the automatic roots' key (an effect edit never lays roots out again),
    `_KEY_SKIP_ATTRIBS` takes every `fx_*` / `gfx_*` array, `fx_solo` is a skipped parm cleared by OnLoaded.
  - Network: `fx_read` (after mask_read, before SCALP_REGIONS: per masked effect the point layer `fx_w_<id>` =
    logic.mask_stack of its effect_paint / effect_fill rows, no opacity, and detail `fx_layers` = per lock a digest
    of it over the lock's region points, "" where it is 0; writes nothing while no effect has a mask) and `fx_stack`
    (between whorl_tag and lock_keys / groom_keys: per spine `fx_n`, `fx_kind[]`, `fx_p[]`, `fx_s[]` (hairclump's
    size / tightness as text: hscript `atof()` gives the double the v0.2b parm gave, a float32 attribute would not),
    `fx_r[]` (every ramp, (u, v) pairs, cm ramps in scene units), `fx_sec_u/_a/_R`, `fx_sec` (present, override,
    full), `fx_key`). While effects are soloed it also writes `gfx_*` (the whole stack): `cook_lock_keys(groom=True)`
    swaps them in, so output 1 and publish never see a view state; the made mesh reads `gfx_` when present.
  - In the per-lock loop, `clump -> strand_tilt -> length_frizz` became `_effects_stack` (S1): `fx_begin` (block
    begin, feedback) / `fx_meta` -> `fx_cur` (detail: the pass's record) -> `fx_switch` by kind (0 pass, 1 section,
    2 clump, 3 tilt, 4 length, 5 frizz, 6 curl, 7 kink, 8 bend = `effects_net.KIND_CODES`) -> `fx_end` (count =
    `fx_n`) -> `fx_any` (fx_n 0 skips the loop). Each effect reads its record from input 1 and its painted layer at
    the strand's root from input 2 (`region_cut`: xyzdist + primuv of `fx_w_<id>`, the lock's own prims). Clump =
    `fx_clump_blend` (per strand blend = blend x weight x variation) -> hairclump `clump` (level 1, v0.2b's) ->
    `fx_clump2` / `fx_clump3` (Clump Within Clumps on clumpid / clumpid2, out clumpid2 / clumpid3; switched by the
    effect's levels); `clump_id` stays level 1's, clumpid2 / 3 are dropped by lock_clean. Length and Frizz are
    v0.2b's length_frizz code in two wrangles (P is float32 between them: the same bytes). Curl = `fx_curl_rule`
    (16 points a turn, cap 400) -> Resample only `fx_res` strands (`fx_curl_res_any` skips it when none) -> helix in
    an RMF whose first axis and phase come from the strand's finest clump id (a clump curls together: S2's ringlet),
    `phase_random` scatters. Kink: noise on the frame's two axes x 2.18, frequency limited to 1 / (2.7 x segment).
    Bend: per segment, down mode with a soft approach (th -> to_down x (1 - exp(-th / to_down))). Curl and Kink fade
    in over the first `effects_net.ROOT_FADE_CM` 1.5 cm. Section = `fx_section_rank` (S4's polar re-rank, golden
    offset per root_spread strip, the strand weight `fx_sw`, its length) -> `fx_section` (area map, section box,
    root fan re-aimed) -> drop the helper attributes.
  - Weight (plan section 3): `fx_strand_w` = opacity x layer at the root x pick (`rand(lock_id x 7919 + primnum,
    seed, 1) < amount`), x the effect's ramp at the point (arc share, or cm). An effect with no influence gives
    exactly 1.0 and variation 1.0, and the VEX branches on `!= 1` before any multiply: a migrated scene runs the same
    float operations as v0.2b.
  - Effects whose numbers move nothing (`effects_net.acts`: Frizz value 0 or amplitude 0, Length x1 with no random
    factor or cull, Kink / Curl amplitude 0, Bend 0 deg) are neither run nor keyed: the base Frizz amplitude edited
    on Helen (frizz 0 on 60 locks) regrew all 61 locks for one that changed.
  - Made mesh: `made_mesh` takes `fx_stack` as input 2; a lock the Section shape reshapes (drawn, or Override mesh)
    gets a ring of SECTION_RAYS (128) points: the shape itself when every strand takes it whole (`fx_sec` full:
    opacity and amount 1, no ramp under 1, no mask), else per ray the larger of today's box and the shape (Q13 D).
    Every other lock keeps its `mesh_sides` ring, byte for byte.
  - Byte-equal (single-threaded, output 1, P + GROOM_ATTRIBS + topology): sh020 / sh025 at rest and at frame 30
    deformed: equal SHA-1 in every run of both builds. Helen fresh and Helen edited: the v0.2b build ITSELF is not
    run-stable single-threaded (3 hashes in 3 runs on Helen fresh, 3 in 5 on Helen edited, the same 9-10 crown /
    base locks: 13 15 17 20 44 47 51 52 53 and 59); every hash this build gave is one the v0.2b build gave.
  - grooming_masks: `MaskData.value` / `coverage` and `_write`'s kept layers use `model.PAINT_KINDS`, so an effect's
    paint is read and kept. `PaintSession` and `publish_masks`' "painted" still test `== "paint"` (the panel's).
  - Measured (t109, Helen; the plan's B2 block has every number): one effect on one lock 0.10-0.29 s (display), on a
    lock that also carries a Curl up to 0.49 s (over the 0.3 s stroke limit: ~3x points); Q16 B at 0.16 turns/cm
    1.77x cook, 2.87x points; mask leak 0; hair outside a Section shape's made mesh 0-0.024 %. sh025's shot measure
    fails with a Curl (+0.13 cm, limit 0.1), traced to the back locks the piece deform already moves off their mesh.
  - Not built: Show influence, reporting capped curls. (A clump level's `profile` was on this list: built 2026-12-13,
    next bullet.)
  - Clump's params all reach hairclump (t206, 2026-12-13; sandbox `tests/t206_clump_params/`, `measure.py` /
    `measure.json`): before, `stray_rate` had no row (always 0, so Stray did nothing: hairclump strays no strand at
    rate 0), the "Stray amount" tooltip described the rate, and `profile` / `preserve_length` had no row either. Now:
    Stray share (`stray_rate` = Stray Rate) and Stray amount (= Stray Amount, greyed while the share is 0; default 1,
    Hair Clump's), Preserve length (= Preserve Length Differences), and per level a Profile ramp (= Clump Profile: u
    along the clump, 1 = the strand stays, 0 = drawn to the centre; the `profile` row type, `ui_effects._profile_row`,
    Default = None). Hair Clump's ramp is a parm, not per lock, so the HDA drives a FIXED `CLUMP_PROFILE_KEYS` (8)
    keys of each level's `clumpprofile` by hscript from detail `fx_pf<level>` (VEX_FX_CUR pads each level's keys from
    `fx_r`, slots P0+9.. offset / count / basis; a key past the last repeats it, which Hair Clump reads as the same
    ramp: measured bit-equal). No profile = Hair Clump's default ramp (B-spline, `CLUMP_PROFILE_DEFAULT`), so a groom
    without a profile is what it was; a stored profile is linear, shares only (`effects.clean_profile`: cm reads None,
    more keys keep the first and the last). The `if(rate > 0, amount, 1)` on strayamount went: at rate 0 amount 0 and
    1 give the same bytes. Helen, one Clump (0.6 cm, tightness 1, blend 1) on hair_back_05, single-threaded: strands
    whose tip half sits over 0.3 cm off their clump's centre 31 (share 0) / 111 (0.5, amount 1) / 41 (0.5, 0.3) / 182
    (share 1); Preserve length off: median length 78.83 -> 80.37 cm (median change 2 %, max 8.9 %), tip spread 0.40 ->
    0.03 cm (the tips meet); Profile, mean distance to the clump's centre at u 0.2 / 0.4 / 0.6 / 0.8: default 0.14 /
    0.12 / 0.10 / 0.09 cm, flat 1 0.20 / 0.20 / 0.20 / 0.21 (no clumping), flat 0 0.10 / 0.10 / 0.10 / 0.10, 0 -> 1
    0.11 / 0.13 / 0.16 / 0.19. A lock's cook with the clump 0.26-0.34 s. Solo regrows every lock on the display (the base effects stop running).
  - The cache keeps prim `fit_blend`, `clumpid2`, `clumpid3` for grooming-check (`build_hda.CACHE_KEEP_ATTRIBS`, the
    lead's call): +0.5 MB on Helen, cook unchanged; output 1 still carries the contract only. Clump levels must get
    smaller: a level as large as the one under it gives fewer ids than it (hairclump's Clump Within Clumps).
- v0.3 effects stack, B3 panel (2026-12-03; plan `docs/plans/grooming_v0_3.md`, block "B3 panel"; sandbox
  `tests/t110_v03_b3/`: grabs, contrast, `gui_steps.md`; pytest `tests/test_grooming_effects_panel.py`):
  - Mockup A of t107 with C's selection across tabs. The controller's part is the mixin `effects_panel.EffectsMixin`
    (selection kinds `effect`, `effect_mask`), the view's `ui_effects.py`, the adapter's `apps/houdini/grooming_effects.py`
    (`effects_*`, one undo step each, `config.UNDO_EFFECT` labels; re-exported by `grooming_adapter`). All three are LF;
    `controller.py` / `ui.py` (CRLF) only got hooks.
  - The lock rows picked on the Locks tab stay the reach selection (`reach_from`) while an effect is picked:
    `lock_ids_of(effect)` returns them, so Edit points' strip, F and focus keep their locks; the Effects tab dims what
    does not reach them; Section shape edits THEIR `section` setting (nothing picked: All locks). Going back to the
    Locks tab with an effect selected fires the tree's selection again (a click on the same row fires nothing).
  - `ui.set_selection` with an effect kind leaves the tree alone; the controller calls it after `select_effect`, or the
    picked stack row was never highlighted (first grab).
  - Stack rows are widgets in a scroll area. `ui_effects.show_effects` skips the rebuild when rows, head, compact and
    scale are what it showed (`_fx_shown`): rebuilding on every refresh left thousands of deleteLater'd widgets, which a
    later `QTest.qWait` destroyed in one go (5,410 in 0.33 s) and starved the 150 ms busy timer of
    `test_ctrl_z_in_the_panel_and_the_loading_line` when look / spine / layers tests ran before it.
  - An effect's paint mask paints with the density brush: `grooming_masks` tests `model.PAINT_KINDS` (`_paint_layer`,
    `PaintSession`, `publish_masks` here; `MaskData.value / coverage` and `_write` are B2's lines); `layers.paint_needs` /
    `_selected_layer` take the `effect_mask` selection; Paint on an effect mask switches the scalp view to the layer.
    The mask row's Properties are `ui_layers.layer_props` with Blend / Opacity inserted under the head.
  - Solo is B2's `grooming_fx.set_solo` / `solo_ids` (parm `fx_solo`, space-separated ids, undo off); Color by
    influence is a stub parm `effect_view` (int, -1), not in the network yet. Without them `grooming_effects._VIEW`
    keeps the value and the result line says in amber that the node does not run / draw it yet (`effects_network`).
  - "Drawn" on a preset key is ONE step: `effects_section(..., outline=points)` makes the outline and names it in the
    spec as `"section:new"`. The editor refuses a non star-shaped outline before writing (drawn red with the reason).
  - The 400 px case: narrow with Edit points / Draw lock on, `ui_spine._fold_tool_bar` moves the Tool bar's cells into
    the strip's first line (slots in its `_Flow`s) and hides the Tool bar row and its line (`ui._tool_line`).
  - Qt clips a combo's text: Color by's minimum width is measured with the combo's own font + 84 px (z) when
    "Influence: <effect>" is added (z.font("body") measured short: "Influence: Cur").
  - Mask ids start at 0 (the base layer is -1) and Lock tilt's effect id is 0: test ids with `is not None`.
  - Edit points' Section mode (U; the user's pick A of t110, 2026-12-04; plan "B3 panel: Section handle mode, built"):
    `points_keys.MODES` has "section"; in it Houdini's xform handle hides and the rings / grips show and take presses,
    in T / R / E they neither draw nor hit. A drag anywhere is a section drag (`section_drag`: tilt 2 px a degree,
    Shift width, Ctrl + Shift thickness; `falloff_weights` with [ / ]), one undo step at release. U, [ and ] are the
    hotkeys of state menu items (`mode_section`, `falloff_*`): checked free in Houdini 22's default keymap where the
    state runs (t110 `section_mode/hotkeys.txt`); digits are NOT free (1-5, 7, 9 select modes run first), so typed values
    stay in the panel's strip fields. In Section, `_sync_handle_mode` changes the mode only on T / R / E: the hidden
    handle keeps its old setting, which any other key read back.
  - User look note 8 (plan "B2, user look round"): a section drag's tilt sign follows the view, per picked handle at the
    drag's start (`points_view.section_tilt_sign`: the side of the section the viewer watches, the side facing the
    eye or the top end-on, moves the way the mouse goes). A fixed + turned it the wrong way from the tip side and
    side-on. Proof without a GUI: sandbox t109 `t109_tiltsign.py` (set_tilt + the made mesh projected by a camera).
  - Note 7: a section drag is live like T / R / E (`_live_section` -> `_live_write`, shared with `_live_mesh`): undo
    off, at most every LIVE_MESH_S, in a view of meshes only, or anywhere with the state menu's "Live hair while
    dragging" (`pk.STATE.live_hair`, off). Tilt adds and width multiplies, so each tick starts from the data before
    the drag (`relative=True`), and the release puts it back before its one undo step. A tick costs the write
    (6.5 ms) plus the whole groom's cook, not the lock's: guide 34 ms, mesh 60 ms (`made_mesh` is ONE detail wrangle
    over all 61 locks, 25 ms), hair 57-125 ms on Helen (t109 `t109_livetick.py`, perfMon).
  - After B2's merge: solo is `grooming_fx.set_solo` (no stub); Show influence is still a stub. The Clump Properties
    warn when a level is not smaller than the one it nests in (`EffectsMixin.clump_size_warnings`, B2's t109 numbers),
    and "Effects on this lock" uses `effects_net.acts` for "its numbers move nothing here".
  - GUI pass (real input, 2026-12-04; plan "B3 panel: real-input GUI pass"): never leave Houdini's xform handle hidden
    while Edit points is on: Houdini's T / R / E then start its transform tool and end the state. Park it instead
    (`_park_handle`: shown, disabled, behind the camera); `disable()` alone drew a grey handle and `show(True)`
    enables it again, so `_handle_enabled` runs after every show. A stack row is never rebuilt by a selection change
    (a press would delete the pressed row); a row press focuses the pane (F2 / Del). UniKey's Telex rewrites W, [ and
    ] (to ư / ơ, by context) before Houdini sees them: do not map those letters back (tried: W raised the falloff).
  - After t113 (plan "B3 after t113"): Show influence is hidden until v0.3.1 (the user, 2026-12-04) behind
    `config.SHOW_INFLUENCE`; keep the code and `effect_view`. Solo text says the build's rule (other added effects stop,
    base effects run; `effects_panel._soloed_out`). Adapter setters return `effects.SetResult` / `NewId` with `cleaned`.
  - Round 2 (2026-12-04, the plan's "B2, round 2"): while a slider drags a curled lock (drag_seg), the Curl resamples at
    `effects_net.CURL_DRAG_POINTS_PER_TURN` 6 a turn (`fx_cur` writes `fx_drag`): ticks 0.53-0.65 -> 0.21-0.29 s on
    hair_back_05; the release grows it at 16. A committed edit on a curled lock is still 0.29-0.55 s (its full regrow;
    a prefix cache is not built). Do not write an effect's points as one array + a point wrangle on curled strands:
    each apply copies the strand's array per point (75-80 ms on hair_back_05), slower than setpointattrib.
  - Solo keeps the base effects running (`grooming_fx.solo_view`): it hides the other ADDED effects, so a lock whose only
    added effect is soloed regrows nothing (all 61 locks, 3.1 s, before).
  - Kink's gain follows the noise cycles a strand spans (round 3, the lead's call): `effects_net.kink_gain(c)` =
    1 / (1 - 0.75 exp(-sqrt(c / 0.8))) on top of x 2.18, c = length x mean limited frequency, held at >= 0.2. Fitted on
    Helen (0.1-1.5 per cm); the reached / asked amplitude is 0.99-1.02 at every cycle count (was 0.58 at 0.3 cycles).
  - The cache also keeps prim `fit_u0` (round 4): a cached point's u along the lock is lerp(fit_u0, 1, i / (n - 1)) while
    no later effect resamples or cuts its strand. Judge a section at the point's own u: a slab round a station on a
    lock that narrows fast near its tip reads the hair short of an outline it fills (B4's first Section reading).
  - Keep every strand ONE run of points in prim order (every reader of the cache assumes it): a SOP that rebuilds only
    some prims (Resample on a group) writes their points after the others. Curl's Resample is followed by a Sort by
    vertex order (`fx_curl_res_order`); without it t113 read 16 Helen locks as flung 20 cm (round 6). Check a new node
    that changes point counts with strands read through their own vertices.
  - Round 7: a reshaped lock's made mesh keeps only the rays its shape needs (`effects_net.section_rays`, ring points
    on the SHAPE's rays: a physical-angle ray set missed a box's corners); an added Length sets only `fx_lm` in its prim
    wrangle and `fx_length_points` places the points (v0.2b's per-strand loop was ~330 ns a point on curled strands);
    the base Length keeps v0.2b's code. In a prim wrangle over long strands, prefer per-point work in a point wrangle
    reading C++ helpers (primuvconvert, primintrinsic) to loops over the strand.
    At most `config.SECTION_RING_MAX` (24) of them (the user, 2026-12-17, "Giam luoi"): a measured lock's ~25 outlines
    asked for 89-126 together (Helen 343,808 faces, now 70,466; Goat 403,885 -> 78,832). Over the cap `_best_rays` takes
    the 24 with the least largest error over all keys, in the section's real proportions (`key_sizes`), and
    `fx_sec_lean` (read by the made mesh only) moves the corners out by `SECTION_RING_LEAN` 0.65 of what would hold
    every point left out, so as much hair is outside as before (Helen 11.9 %, Goat 9.4-9.5 %, most of it there with
    all 128 rays too). A corner's move is bounded by the cut beside it in cm: by the ratio alone a card's thin edge went
    out 0.31 cm. Old to new mesh at most 0.07 cm (Helen), 0.19 (Goat). Hand-made shapes over the cap: the ellipse (32)
    and the rounded box (25); star and diamond are as before. Hair and rig mesh never read either: byte-identical.
    The lean is evened along the lock: each ring's longest line keeps one share of its section's (the least any ring
    has). Uneven, hair_base_20's root ring came out 0.009 cm long over a narrow one, a waist of 0.0301 in
    `accept_mesh_root.py` (limit 0.03; 0.0276 on main and now). Never cap each ring at its section's own length: on a
    round section every line is the longest, so nothing leans. A node measured and saved before gets the light mesh on
    its first cook, no Measure again. Goat's hair differs by 6e-6 cm in some runs (3 of 16 on main too): compare
    hashes over several runs.
  - Round 8: a lock with 2 effects or more keeps its strands under its top effect and after it (LockCache `under:`,
    `fx_prefix_tap` / `fx_prefix_load` (since W3: the loop's emissions and `loop_feed`), `fx_pkey` -> lock_keys' `fx_prefix_key` / `fx_start`). An edit of the top effect,
    or an effect added on top, runs that effect alone on them (curled hair_back_05: 0.56 -> 0.17 s, added 0.65 -> 0.25 s;
    bit-identical to a full regrow). Edits lower in the stack still regrow the lock.
- v0.3 effects, B4 check (2026-12-03; plan block "B4 check"; skill grooming-check; pytest
  `tests/test_grooming_check_effects.py`): `qc_metrics.py` measures each effect against its own parameters by cooking
  output 1 with the stack up to the effect and up to the one under it (effects above off), strands paired by
  (lock_id, id); the v0.2b checks run on the base groom (added effects off) with their limits unchanged, and only when
  `stack_reasons` finds the stack doing more than today's. What the network must keep for it: every effect honours
  `on = False` (base ones too); output 1 keeps `lock_id`, `id`, `fit_blend` and `clump_id` / `clumpid2` / `clumpid3`;
  MADE_MESH keeps `card_lock` and is made ring by ring, one ring per spine point (the Section check reads its frame and
  size from the ring). Frizz's references are today's noise (FRIZZ_GAIN 0.216, FRIZZ_CROSS 0.794 a cycle, pooled):
  a change to `length_frizz` moves them.
- v0.3 acceptance, B5 (2026-12-04; plan block "B5 acceptance"): `tests/houdini/grooming/accept_v03.py` and its parts
  `accept_v03_{eq,persist,check,fx,opts}.py`, hython only. Byte compares need `HOUDINI_MAXTHREADS=1`, and on Helen the
  v0.2b build itself takes 2-3 hashes in 5 runs (locks 13 15 17 20 44 47 51 52 53): grade lock by lock against several
  v0.2b runs, never one. A recook step that brings a lock back to an earlier state takes it from the cache (changed, not
  grown). The publish needs the scene inside a `04_grooming` folder: copy it into the sandbox first. publish.json lists
  the effects (`effects_record`); the publish warning names a soloed effect.
- v0.3 fix round, W1 panel and HUD (2026-12-06; plan block "W1 Panel and HUD: result"):
  - The panel keeps labels and values; explanations are tooltips (notes 3, 21). A line that comes and goes must not
    move what is under it: the Effects tab's reach and solo share one status line of fixed height (`FxStatus`); an
    effect's On button reads On / Off with the eye's state, "not soloed" sits in the subtitle.
  - Resets live in right-click menus (notes 23, 25): a setting row has no source words or reset icon (bold / grey says
    it, the tooltip says where the value comes from, `_SettingRow.reset_actions`); a lock row's menu has Reset settings
    and Reset shape for every picked row.
  - A picked lock keeps its colour swatch while Edit points is on it (note 24), and nothing rebuilds the tree for an
    "editing" mark: a pick in Edit points refreshes the tools only (`poll_spine`), which was the flicker of note 10.
  - The Effects tab's reach follows the selection whenever it is lock rows (`_sync_reach`): picks made in the viewport
    or Edit points set the selection without `note_lock_selection`.
  - HUD keys: W1's grouped rows (note 15) in Houdini's own key names (B8'): a modifier or a gesture goes in the label
    ("Width x: hold Shift", key "LMB drag"); `test_hud_rows_per_step` holds every template to known names.
  - Parm help (note 59): `build_hda.PARM_HELP` is the one source of every template's help and of the Help section
    (`help_section`, F1). A new parm needs an entry (the build stops with KeyError otherwise): a shown one in the
    artist's words (what it does, unit, raise / lower, cost), a hidden one starting "Internal: ".
    `tests/test_grooming_parm_help.py` checks it without Houdini (a stub hou).
- v0.3 W2 phase B part 1 (2026-12-06; plan block "W2 phase B part 1", sandbox `tests/t119_w2b/`):
  - Root relax: Taubin (lambda 0.5 / mu -0.53) was tried and NOT kept. It halves the root's pull to the inside of a
    bend, but leaves a corner where the relax fades (0.06-0.19 of the strand) on the floating base caps: grooming-check
    kink p95 hair_base_01 33 -> 72 deg, at any pass count (1x-16x: 70-106). A first-joint-only check missed it: judge a
    smoothing change on grooming-check's per-lock kink, not on the first joints.
  - `root_spread` ranks stay `(r + 0.5) / m` (note 60's lengthwise slices stay; t202 since moves each strip's two outer ranks onto the edge, see "Lock edge fill"). Stratified ranks (`(r + rand) / m`,
    or half that jitter) take the slices away (lines share 0.22-0.91 -> 0.12-0.30, fill unchanged) but push
    `lock_outside_worst` past 0.30 on the back locks' tips (0.299-0.323 by seed against the lead's 0.294) and
    drawn_01's diamond `section_bare_over_even` to 0.052: the back locks sit at that limit whatever the root
    placement, so a rank change passes or fails by seed (end ranks held, or the width axis only: 0.300-0.328 over 3
    seeds each). Not kept; the user decides (plan block, item 2).
  - Thickness -> Depth: schema 9 (`depth_cm`, `depths`, settings `depth_mult` / `depth_min`, migration 8 -> 9 renames
    them everywhere they lived). The words read Depth (a strand's Thickness keeps its word). Still "thick" as code
    names: the adapter's `thick_cm=` kwargs and the panel / points_keys field `thick_cm` (`spine.LOCK_FIELD` maps
    it), and the network's `lock_thick` attribute. `CACHE_NET_VERSION` gets `-depth-1` (the network reads the new
    prim names).
  - Drawn locks: `width_ramp` / `depth_ramp` ([[u, value]], `logic.clean_ramp`; [] = the Tip taper, byte-equal);
    adapter `drawn_ramp` / `set_drawn_ramp`. No editor yet (W1).
  - Display D (P7): with focus, an unpicked lock draws as its made mesh's outline (`made_outline_*` -> input 2 of
    `hair_packed`, `_outline_fragments`); the Pack SOP needs `transfer_attributes="name"` and `packedfragments=0` to
    give PackedGeometry the Python SOP can embed.
  - Entering Paint recounts for the density / roots views (`reroot(cook=True)` in `onEnter`, note 34).
  - grooming-check: `mesh_fill` + five checks (`lock_inside_worst`, `lock_fill_w_low/high`, `lock_fill_d_low/high`).
- v0.3 W3 speed (2026-12-06; plan block "W3 result"; sandbox `tests/t118_w3/`): the per-lock loop is a COMPILED
  block (`_compile_loop`, For-Each `multithread` 1): locks cook side by side (Helen, cold 5.75 -> 1.41 s, ten locks 1.42 -> 0.38 s, an effect on all locks ~1.1 ->
  0.2 s; one lock gains nothing).
  - What a compiled block refuses, and how the loop meets it: no Python SOP inside (the cache's loads are packed
    before the loop by `loop_feed` / `cook_loop_feed` and taken per lock by `_feed_take`; what the loop keeps leaves
    it packed, tagged `emit` (`_emit`, `config.LOOP_EMIT`: strands, auto, thin, under, top) and `loop_store` /
    `cook_loop_store` puts it in the LockCache in the old order); every input from outside comes through a Compile
    Begin (`loop_compile_in_<src>`) and a Fetch Input block begin (`loop_in_<src>`, inner loops `fx_in_<src>`);
    geometry read by path in an expression (`prim("../x", ...)`) becomes a spare input (`_spare_refs`, `prim(-1, ...)`);
    hairgen's and hairclump's switches are baked to the branch the loop always takes (`HAIRGEN_SWITCHES`,
    `HAIRCLUMP_SWITCHES`, `_bake_switches`): the compile pass walks every input of a Switch and their unused branches
    hold Python SOPs. A compiled Switch still cooks only the input it takes. If an artist-facing parm ever feeds one of
    those switches, the table must follow it.
  - hou.Node wrappers: compare with `==`, never `is` (`_build_groom`'s rewire missed every input and output 1 cooked
    the display's locks: GROOM_REST after a display cook 2.4 s instead of 0.23).
  - The effects stack: a feedback loop over the passes UNDER the top effect, then the top effect's pass alone
    (`fx_top_*`, `VEX_FX_CUR_TOP` reads the pass from `fx_kind`'s length). Every lock with an effect (one effect too)
    keeps its strands under the top effect and after it (`under:` slot, `fx_pkey` = `FX_NO_EFFECT_KEY` for one
    effect), so adding an effect on top runs that effect alone. `lock_keys`' `fx_load` says the prefix is loaded
    (`fx_start` alone cannot for a one-effect lock). Cost: the live cache on Helen fresh 378 -> 669 MB (both prefix
    states of every lock).
  - `_splice_merge`: an attribute another lock brought into the merge is skipped for changed parts that lack it.
  - `lock_infos` reads spine points in bulk (`_spine_point_values`): the panel's release 0.39 -> 0.30 s.
  - Bytes: output 1 single-threaded (`HOUDINI_MAXTHREADS=1`) is byte-equal to the lead's 99915bc single-threaded
    (digest 10f8bf127f4df0e7); multithreaded the lead itself differs 2.2e-5 from single-threaded (hairclump), so
    compare multithreaded runs with a tolerance.
  - The HDA file is 2.4 x larger (184 -> 435 KB): hairgen / hairclump inside the loop are unlocked to bake them.
  - Q16 B's cost (`i4_cost_curl_kink_cook`) is graded against v0.2b's cold cook of output 1 (`fx_fullcook_base*`),
    as `config.CURL_TARGET_COOK_X` says (the user's call, 2026-12-06): against this build's own base it read 2.34,
    since the compiled loop made the base ~4 x faster while the two cache merges (`hou.Geometry.merge`,
    single-threaded, 0.71 s each at 12 M points) grow with the points. Curl + Kink: 3.58 s = 0.60 x v0.2b's 5.94 s.
- The scalp under the groom changing (v0.3 W2C, notes 33 / 36 / 37, 2026-12-06; sandbox `tests/t121_w2c/`; plan block
  "W2 phase B part 2c: scalp"). Rules in `scalp.py` (numpy), the node side in `apps/houdini/grooming_scalp.py`:
  - Masks (`mask_layers`, effect paint too) and the frozen split (`regions`) are stored per point of the fine scalp.
    On another grid (Region subdivisions, Region smoothing, a new scalp input) they are carried, never re-split:
    by uv when both grids share one (`scalp.uv_shared`: the uv matches fit a move / turn / uniform scale within
    max(1 cm, 3 x the grid's gap)), else by the closest position; one line says which and the share that is a guess.
    Before, a split read on a coarser grid lost locks (level 2 -> 1: 19 locks) and masks were read by position only.
  - Update regions records the input scalp on the frozen geometry (`scalp_sig`, `scalp_digest`, `fine_digest`, a
    `uv` per frozen point). A split without the record (a scene from before) on the same grid is read as before, byte
    for byte (old scene output 1 byte-equal); on another level it is carried by position.
  - The frozen points are prim CENTRES: match them against the new grid's prim centres and prim uvs. The same input
    scalp on another grid keeps the points where they are (exact); a changed scalp places them by
    `scalp.carried_places` (the fit of the matches, seams left out, when its median residual is within a cell
    (`cell_size`: sqrt(area / prims), never a median of prims: half of Helen's fine prims are ear slivers), else the
    matches). Matched to the grid's POINTS they fell half a cell off and the union carry (`carry_owners`) gave each
    lock its neighbours' prims: a scalp scaled 1.1 moved lock shares by 16 % (max 102 %); now 0.
  - `cook_frozen` carries once per (split, grid) and caches it (`_CARRIED`): the first cook after a change costs
    1-6 s on Helen, then nothing.
  - A new node's Display is Hair (the user, 2026-12-17): OnCreated writes it (`config.DISPLAY_NEW`, `new_node_display`), the
    parm's default stays Hair preview. A hip stores no value for a parm at its default, so moving the default would have
    switched every scene saved at it. Houdini's own Revert to Defaults on the parm therefore gives Hair preview.
  - Region smoothing (`region_subdiv_method`, Advanced; Display > Scalp grid): Flat (Bilinear) is the parm's default
    so a scene saved before opens unchanged; OnCreated sets Smooth (Catmull-Clark) on a node made now
    (`new_node_smoothing`, not on a pasted node holding locks). CC points are projected back onto the input scalp
    (`scalp_cc_project`, uv `scalp_cc_uv`); roots still sit on the grid's flat quads between them: up to 0.013 cm off
    the scalp at level 2 (bilinear 2e-5).
  - A changed scalp input (`scalp_change`, on load and as the File menu's Fit tooltip): topology / size / move against
    the record. Fit to the new scalp (`fit_to_new_scalp`, one undo step) moves drawn locks (curve, width, depth),
    edits (handles x s), detection roots, the masks' stored points and the split's points by the fit; the split keeps
    the old `fine_digest` so it is still carried until Update regions. Drawn lock roots re-snap to the skin in the
    network without it (`cook_drawn_locks`). Update regions on a scaled scalp before the hair mesh matches it loses
    locks (Helen x1.1: 17, x0.9: 20): the line says to wait for the hair mesh.
- Out-of-focus outlines (P7 D) go through `made_outline_keep` (W4, 2026-12-06): a Python SOP that keys the outline on
  what the made mesh and its colour read (`build_hda.outline_reads`: the quoted names in VEX_DRAWN_CARDS +
  VEX_OUTLINE_COLOR, "g" prefixed too, and their `ch("../")` parms) and reads `made_outline_pack` only for a new key.
  A frizz edit with a lock in focus recooked every lock's made mesh before (~55 ms a release). The pack must not be
  wired as an input: a Python SOP cooks every input first. A new attribute the made mesh reads only needs a quoted
  name in its VEX. Check: hython `tests/houdini/grooming/accept_outline_keep.py`.
- Other locks while editing (the user's pick of the t164 X-ray sheet, 2026-12-09; Settings > "Other locks while
  editing", panel prefs `others` / `edit_xray`, sent to the hidden parms `others_mode` / `edit_xray`, undo off, in
  `_KEY_SKIP_PARMS`, also while Edit points runs): **Ghost** (default; replaces the sheet's "Dim") = each lock's made
  mesh with point normals, in its own colour, Alpha `GHOST_SURFACE_ALPHA` 0.2, packed per lock (`made_ghost_*`, kept
  by `cook_outline_keep(..., source="made_ghost_pack")` with its own tag); **Outline** = P7 D's wire; **Nearby** =
  that wire only for locks with an outline point within `NEARBY_CM` 3 of a lock in focus (`made_near`, `pcfind`,
  read by `_near_locks`; 35 of 60 others round hair_bang_01, mostly the crown); **Hidden** = none (packed prims stay,
  empty). The switch `outline_in_use` picks none / outline / ghost. Ghost is lit and translucent only because the
  display embeds it inside packed prims: a SimpleDrawable or GeometryDrawable drew no alpha or flat (t164).
  "Edited locks in X-ray" = the points state's SimpleDrawable (`_xray_edited`, `setXray`) of the picked locks'
  `made_outline_lines`, white, redrawn on the parm's change. Grabs: sandbox `t164_tip/xray/modes/`.
  **As displayed** (t203, 2026-12-13, for the user to try; last in `config.OTHERS_MODES` so the four before keep
  their parm index, Ghost stays the default) = the locks out of focus keep their own display (hair, mesh, guide),
  dimmed (the user's "mờ đi"): their colour goes towards `GHOST_TINT` by `config.as_displayed_mix` = 1 - the X-ray
  level (Medium 0.85; a higher level shows more), see-through at that level. Colour does the dimming, not Alpha: a
  strand's Alpha adds up over a lock's thousands of strands, and Ghost's 0.5 mix read half dim (the user saw no dimming).
  `outline_in_use` embeds nothing (`>= 3`); `cook_hair_packed` gives each lock's hair its see-through copy at that mix
  (key `|ghost|alpha|mix`; the first pick ~20 ms, Ghost's ~240-510 ms of made meshes); `_vex_ghost` reads the mode and
  the level for mesh, guide and loose strands. The picked locks are unpacked (the panel sets `strand_ids` with
  `focus_ids`, controller show()), clear; the edited locks' X-ray draws on top. The viewport then draws every lock's
  hair (Helen 3.4 M points out of focus, Ghost 24 k): cooks are equal headless, tumbling is not measured.
  Headless look check: the OpenGL ROP renders in hython, one render a process (a second `render()` crashes); it
  ignores strand Alpha (0.06 / 0.15 / 0.6 pixel-identical) and, unlike the viewport, multiplies a packed prim's Cd into
  its embedded hair, so hair there reads a little darker than in the viewport. Grabs, sheets and the pixel check:
  sandbox `t203_as_displayed/grab/` (`grab.py`, `grab_all.sh`, `sheet.py`); timings `t203_as_displayed/out/`.
- L / B from Select (P5, the user 2026-12-06): suite `config/Hotkeys/` default bindings in `h.pane.gview` run the shelf
  tools `monofx_grooming_draw_lock` / `_paint` -> `grooming_workspace.hotkey`. Keys assigned at runtime with
  `hou.hotkeys.addAssignment` to a shelf tool never fire: ship bindings, never assign or save them. Check: GUI
  `tests/houdini/grooming/accept_lb_hotkeys_gui.py`.
- Hair rig export (v0.4 spike S-SKEL, t133, 2026-12-07; numbers in `docs/plans/grooming_v0_4.md` "S-SKEL result"):
  FBX by `kinefx::rop_fbxcharacteroutput` with `removejointscaling` on (off: the m -> cm scale sits in the joints and
  Blender puts child joints 100 x too close, 28 cm). UsdSkel by LOP `kinefx::sopcharacterimport` keeps dotted names
  in `jointNames` (paths use `_`), but authors the Skeleton `guide` + `invisible` (Blender skips it) and identity
  bind / rest for every unweighted joint (Blender's rest 172 cm off): fix both with pxr before writing. Blender's
  importers guess bone lengths: the import step puts each tail on the next joint. Roll: first joint's Z outward,
  later joints keep the previous side (a per-joint outward test flipped Z 24 times on Helen).
- v0.4 acceptance (W7, `tests/houdini/grooming/accept_v04.py`; plan section 7 "W7 scaffold"): a wave adds its step to
  `Run` and takes its rows out of `BY_HAND` (rows no step measures: never logged as PASS, listed in `verdict`
  beside `v04_accepted`, which counts script checks only); the limits there and in `qc_metrics.SHOT_LIMITS` are the plan's and are
  held equal by `tests/test_grooming_accept_v04.py`. The module must import without `hou`. Shot metrics (grooming-check
  section 1b) grade every pair of frames and every strand; "nothing measured" fails.
- **A crumb of the hair mesh is not a lock** (v0.3 patch, 2026-12-07, t139). Skin no root oval covers goes to the hair
  mesh lying nearest it, whatever that mesh's size: the Goat's 0.02 cm neck piece (nearest other mesh 3.2 cm away) held
  180 cm2 and grew 53,988 strands (26,994 by area + 26,994 start extras, its skin being all "floating"). Rule
  `logic.crumb_flags`: spine under `config.CRUMB_CM` 0.5 AND under `CRUMB_SHARE` 0.1 of the longest piece (wrong Units
  must not drop real locks). Shortest real lock: Goat 10.6 cm, Helen 13.2 cm. Detect makes no lock of it; a lock an
  older Detect stored grows nothing (`assign_pieces(crumbs=)`, so its skin is bare until Detect) and Detect removes it,
  not as missing. Preflight and the assign SOP warn; it is not counted as undetected. Crumbs still count in
  `unique_names` (a per-lock-named mesh holding a crumb loses its name, as before).
- Preflight also warns when a spine winds over its mesh (`logic.winds`: turns over 400 deg AND longer than 1.7 x the
  piece's bbox diagonal). The Goat's forehead tuft (two-tipped crescent): 48 cm, 478 deg, 1.94; real locks at most
  340 deg, 1.51. Warning only: such a mesh is a model error the user redraws (the user, 2026-12-07); no tool-side fix. A closed piece is no sign of trouble: all 61 Helen locks and 48 of the Goat's are closed.
  Check: `accept_v03.py --only crumb`, `tests/test_grooming_crumb.py`.
- A5 panel (note 63, the user's pick, built 2026-12-07; the plan's "Note 63: A5 built"): `cells.py` (controller mixin,
  first in GroomController's bases so its `show_effects` calls `super()`) and `ui_stack.py` (cells painted by the
  delegate, stack rows, toolbar switch, press / drag / menu / delete); `ui_effects.py` keeps only Properties' effect
  parts and `build_tools`. Stack items are keyed (kind, (owner, id)) by `ui_stack.stack_key`; `ui.show_guides`
  refreshes open Guide stacks in place, deduped by the state's repr (a rebuild under a pressed row ends the press);
  `show_target` resets that cache. Lock rows expand only when in `expanded` or the row just opened
  (`ui._open_key`, set by `open_row`). Row heights differ: `setUniformRowHeights(False)`.
- t247, a click on a lock row's name (All locks, a group, a lock; with Shift / Ctrl too) puts the picked cell down
  (`clear_cell`: `cell_row` None, as before any pick; the open stacks, folds and Properties tab stay). Fired
  synchronously from the press, before Qt selects, and it marks the items in place (`ui_stack.clear_marks`, the
  view's `_tree_rows` too): a rebuild there would take the row from under the double click that renames it.
  View state only.
- The window's sheet is scoped by a property (`ui.ROOT` = `QWidget[monofxPanel="grooming"]`), never by its
  objectName: GUI Houdini renames a docked Python panel's root widget `QT_Feel`, and `QWidget#GroomingWindow ...`
  rules matched nothing live (labels at 12 px whatever their role) while offscreen they did (t128 probe).
- A5 look B (the user's pick "B", built t128, 2026-12-09; the plan's "Note 63: A5 look B built"): Houdini's own colours
  come from its `pluto_<role>` app properties through `theme_tokens.py` (guards as A5, the module names rebound by
  `ui.apply_theme`; outside Houdini nothing changes): a new palette colour needs a line in `theme_tokens.palette` or it
  stays MonoFX's in Houdini. Properties are folder tabs (`_FolderTabs`, pref `props_tab`, every page built so in-place
  updates still find their rows); tight below `TIGHT_PX` 320 of layout width. A `_WrapRow` answers its height through
  its grid (`_WrapGrid.heightForWidth`): Qt asks a widget's layout, so the widget's own heightForWidth left it 0 high.
- v0.4 rig mesh to Blender (spikes S-UV / S-ORDER, t130 / t131, 2026-12-07; numbers in `docs/plans/grooming_v0_4.md`
  section 4): ROP FBX writes `groom_id` as a UV set only with type info `texturecoord` (else FBX user data, which
  Blender drops); it orders UV sets by name, so Blender makes `groom_id` render-active and the add-on's anim cache /
  `wm.usd_export` then write it as `st`: the import step makes the texturing map render-active. ROP FBX without Convert
  Units lands in Blender at scale 0.01. `lock_id` survives only a USD import (lost by FBX import, Blender's FBX export
  and the anim cache), so it is never the shot's fallback. A point-order table keyed by prim name matches a re-sorted
  mesh wrongly without a word: it needs a topology check.
- v0.4 W2, the RIG MESH (plan `grooming_v0_4.md` 5.2, block "W2"; 2026-12-07): output 3 "Rig mesh" (`config.OUTPUT_LABELS`),
  network `rig_slots` (Python SOP on SPINES: prim `rig_slot` / `rig_rings` / `rig_sides` from `logic.rig_layout` over
  W1a's `GroomData.rig`) -> `rig_mesh` (VEX_RIG_MESH, detail, input 2 fx_stack as made_mesh) -> `RIG_MESH` -> `output3`.
  Nothing reads it, so outputs 0-2 cook as before and it cooks only when read (Helen: 0.05-0.08 s on top of a cooked groom).
  Per lock R x S points (24 x 8, P9) + the two cap centres; the section is made_mesh's box (or its Section shape at the
  S ray angles, `r_at`, the outer envelope while partly applied) and the oval for an unshaped lock whatever `mesh_sides`;
  R rings at equal arc length along the edited spine (each the linear mix of the two spine rings around it). Order:
  lock_id, ring root -> tip, side 0 on the tilted width axis turning towards the depth axis tangentu x width axis (side
  S/4 on it: W1a's outline turn, made_mesh's, the section tables'; counter-clockwise seen from the tip; the plan's "seen
  from the root" wording was the other way round and is replaced so W5 reads depth from side S/4), then root centre,
  tip centre; quads (r,s)(r+1,s)(r+1,s+1)(r,s+1) and the cap fans face out (Houdini's winding). `groom_id` (vertex,
  `texturecoord`, which ROP FBX needs to write it as a UV set: S-UV item 1): `logic.groom_id_uv` / `groom_id_cell`
  mirror the VEX: 8 cells a row (`RIG_GRID_COLUMNS`), rows past v = 1 from slot 64 (no cell ever moves), 1 % gutter,
  u = side / S with the seam duplicated, v = `rig_ring_v` (0.05 .. 0.95, cap centres 0 / 1): S-UV's test mesh layout,
  so its numbers hold; every point's vertices agree (u 1 = 0), as the per-point `groom_id` of the anim cache (P5 after
  S-ORDER) needs. Texturing `uv` as made_mesh. cos / sin only through `det_cossin`. Excluded locks are left out.
  Slots: a lock in the record keeps its slot and R x S; others get provisional slots from `RigRecord.next_slot()` (0
  without a record) in lock id order, frozen by the publish that writes the record (W3 / W4). Publish writes it inside
  the rig USD / FBX (W4). Checks: `tests/test_grooming_rig_mesh.py`; hython sandbox `tests/t137_w2/` (`check4.py` the
  item-4 edits, `run2.sh` two processes, `compare2.py`, `final_probe.py` cells / facing / cost, `run_out12.sh` outputs
  1 / 2 against the eq-base).
- Hair rig logic (v0.4 W3, `rig.py`, no hou; plan block "W3 logic"): names, count, side, slot, R / S and the Z side are
  frozen at the first publish; the truth is the newest publish's `_grooming/rig_map.json`, the scene keeps a copy and
  its pending bone renames apart (`publish_refusal` compares the copy). `next_record` is pure: the pre-publish list is
  a dry run of it. Do not repair a `rig_map.json` that does not add up, and do not reuse a retired bone name.
- A scene without the last publish's record (W8 F1, 2026-12-14; plan block "W8 F1"; `rig.adoption`): one undo after
  Publish, or the scene reopened as last saved, leaves no copy (or an older one), and P2 refused every publish after
  with nothing in the UI to get out. Now Publish takes the folder's record back by itself when every chain still live
  in it finds its lock by lock id WITH the lock name it was published with (one undo step "Use v001's bone names",
  result line "took v001's bone names from its publish", `PublishResult.note`); else it refuses and the review strip
  says which chains have no lock / have their id under another name, its accent button "Use v001's bone names"
  (`adapter.adopt_rig`) in Publish's place; then a missing lock's chain is gone at the next publish (W3), a renamed
  one keeps its names. The record taken is the published one unchanged (P2 compares byte for byte); pending renames it
  already holds are dropped. A copy at the same version that differs, or one ahead of the folder, stays P2's refusal.
  The review strip counts against the published record ("61 frozen", never "61 new"). The record write after Publish
  stays its own undo step on purpose: the copy shares the groom's parm, so any undo past the publish brings an older
  copy back anyway; adoption is what keeps Publish open. Checks: `tests/test_grooming_rig_adopt.py`,
  `test_grooming_bones_panel.py`; hython sandbox `tests/t215_publish_lock/`.
- v0.4 W5 logic (`shot.py`, pure; plan block "W5 logic"): the shot matches only cells the rig record holds
  (`shot_layout`, never `logic.rig_layout`'s provisional slots); faces are checked against W2's winding (a Houdini
  SOP's order); the point-order table's topology hash is order sensitive; a ring's centre is its mean, so rest and
  animated frames both come from `frames_of`. S-UV's spike mesh is wound opposite to W2's.
- v0.4 W4b, Blender side of the hair rig (`monofx_pipeline_blender/hair_rig_import*.py`, `anim_usd_cache_groom_id.py`;
  plan block "W4b Blender import"): Import MONO hair rig reads the grooming publish's `*_grooming_rig.fbx` (or the
  fixed UsdSkel), `c_hair_root.x` follows the head by a Child Of constraint, re-import keeps keys and the rigger's
  bones, gone bones go only by "Remove Gone Chains". With the same topology (point count, faces) a re-import updates the
  mesh in place, so the rigger's weights, groups and attributes stay; the publish's weights are taken only while the
  digest in `monofx_hair_weights` (the publish's groups as imported) still matches. Painted (or an older import without
  the digest): kept, and moved to the new names after Rename bones (`rig_map.json` `locks[].renames`). A changed
  topology replaces the data and names what could not be kept. Blender 5.2's FBX import with `use_anim=False` leaves control
  bones turned: keep `use_anim` on. The anim cache writes a mesh's `groom_id` map as `primvars:groom_id` (vertex,
  default time), never `st`; points whose corners disagree get (-1, -1). Check: `blender -b`
  `tests/blender/accept_hair_rig_import.py`.
- Shot anim of the rig mesh (v0.4 spikes S-ANIM / S-ROOT, t134 / t135, 2026-12-07; numbers in
  `docs/plans/grooming_v0_4.md` "S-ANIM result" / "S-ROOT result"): the add-on's anim USD cache writes the
  render-active UV map as `st`, so a tube's `groom_id` arrives as `st` (read it from there or rename at publish);
  point counts per tube survive (192 at every sample). A transfer anim from `piece_fit` carries the cards' faults:
  tube roots up to 2 cm off the scalp, a root-half kink on sh025, hair_bang_20 crumpling on sh020. A strand root zone
  blended from scalp-carried to tube-carried keeps roots on the scalp (worst 0.0086 cm) but no zone size met stretch,
  joint and frame-to-frame on both shots: pin the tube's root ring to the scalp first. Rotate the scalp-carried part
  by the tube frame, not a Kabsch fit of nearby scalp points (worse everywhere).
- Pinning a rig-mesh tube's root ring to the scalp (S-ROOT re-run, 2026-12-07) does not help the strand root zone:
  roots are met by the zone anyway, and a pin faded over under 6 ring spacings adds its own bend (a translation-only
  pin leaves wide locks' roots ~2 cm off). If a tube must sit on the scalp: a rigid scalp-carried copy of the rest
  tube (ring-0 centre bound at rest, Kabsch scalp rotation), faded over 6 rings. Transfer anims from `piece_fit` hold
  faults of their own (sh020: folds in the tube alone; sh025: a fixed 35 deg pose bend against the groom rest):
  grade a root zone beside the tube-alone numbers.
- Hair rig network (v0.4 W3, plan block "W3 network"; `apps/houdini/grooming_rig.py`, region `_rig_bones_net` after
  RIG_MESH): one record, W1a's `model.RigRecord` (`rig.py`'s own classes are gone; the chain fields live on
  `RigLock`: `joints`, `rest` / `zaxes` as repr number strings, `depth_first`, `first_bone_cm`, `renames`, `points`;
  `RigRecord.unit_cm` / `root` / `groups`; pending renames in `GroomData.rig_pending`, never in the copy, else P2
  refuses). Schema 18 since the port onto main's 17 (2026-12-12): `motion`, `rig`, `rig_pending`; a 17 file reads with their defaults and writes none of them until set. `rig_skel` (Python SOP on rig_slots,
  RIG_MESH, IN_SCALP) runs `rig.next_record` as a dry run on version "next" and writes KineFX points (`name`, 3x3
  `transform` rows X, Y along the bone, Z; parent -> child lines) plus detail `rig_record` / `rig_summary` /
  `rig_error` -> `RIG_SKEL`. `c_hair_root.x` and the P8 centre plane: the rest scalp's bounding box centre. Depth axis:
  the rig mesh's side S/4 minus its ring centre (tilt counts), interpolated along the guide; outward: the nearest
  scalp prim's normal, turned away from the scalp centre. Weights (`rig_capture` jointcaptureproximity for valid
  capture paths -> unpack -> `rig_weights` rewrites -> pack -> `RIG_SKIN`): ring r at r/(R-1) x N joints, linear
  between the two deform bones around it, the last segment on the last bone, caps take their ring's. A gone chain
  stays at its last rest, grey. `RIG_BONES_SHOW` is joint balls for the overlay (`set_bones_overlay`, a
  `hou.SimpleDrawable`: view state, no undo). Rename bones is one undo step ("MONO Grooming: Rename bones").
  Nothing reads these from outputs 0-2. Build the HDA into a sandbox folder and copy it into `otls/`: building into
  the worktree's `otls` fails at `uninstallFile`. Checks: `tests/test_grooming_rig_net.py`; hython sandbox
  `tests/t141_w3/` (`probe.py`, `run2.sh` two processes, `check5.py` freeze / rename / gone).
- Bones in the panel (v0.4 W3, mockup A of t141, the user's pick 2026-12-07; `bones.py` + `ui_bones.py`): the toggle is a
  view state (`adapter.set_bones_overlay`, drawn again in `refresh` while on). Publish runs `bones_gate` AFTER its own
  risk warning: the strip's Publish fires the same `publish`, and the gate passes while the strip shows the same
  `review_key`; resetting `_publish_armed` before the gate made the risk warning come back on every strip click.
  Show uses the tree filter's word `bones` (`FILTER_WORDS`). Only locks whose bones would change arm Rename bones
  (`adapter.rename_check`, a dry run by `rig.rename_plan`: "rename" / "cancel" = named back, a waiting rename dropped /
  "same" = nothing to do): with none, one calm line; only "cancel" runs without a warning. The Side note keeps the
  published side ("at vNNN") apart from a pending one ("from the next publish"). Rename bones arms on the first call with the same lock
  ids, runs on the second; Esc cancels both the warning and the strip first.
- A lock's side (P8, the user's pick 2026-12-14 "Tip 6 cm + A"; `rig.auto_side`, `side.py`, sandbox
  `tests/t211_p8_side/`): Auto = the lock's TIP x against the rest scalp's centre plane (bounding-box centre), centre
  band `config.RIG_SIDE_BAND_CM` 6 cm (|x| <= 3 cm reads `.x`), +x = the character's left = `.l`. The root (P8 (a) as
  first built, 1 cm band) gave Helen 26 `.x`: her fringe and crown base locks all start within +-0.6 cm of one parting
  point and fan out (hair_base_08 starts +0.15 cm and ends -9.5 cm), so no band on the root can tell; the tip matches
  the hand list (`tests/houdini/grooming/helen_v01_sides_hand.json`) on 61 / 61 with its x locks ending <= 2.52 cm and
  sided ones >= 4.14 cm off centre. `Lock.side` (None = Auto, in the JSON only when set; an unknown value is
  `NewerRecord`) is the artist's override, read by `grooming_rig.lock_guides`. A side is frozen with the names at the
  first publish: a change on a published lock leaves the bones until Rename bones, which re-derives name and side.
  Properties: the Side menu under Motion (Auto (Right) | Left | Right | Centre, mockup A), its line under it says
  what the bones end in, amber with a warning sign when a frozen chain keeps another side; one undo step "MONO
  Grooming: Side Centre on 2 locks". `adapter.rig_auto_sides` reads only rig_slots' guides and the scalp.
  Checks: pytest `tests/test_grooming_p8_side.py`; accept_v04 `--only i5`.
- Clean test anim of the rig mesh (S-ROOT on a clean anim, t136, 2026-12-07): W2's rig mesh turned per ring by the
  transfer tube's rotation since the shot's rest frame (F(f) F(ref)^T S(ref)), centres as an FK chain with the rig
  mesh's rest lengths, ring 0 riding the scalp: no stretch or kink from the method, the cards' rest bend and root lift
  dropped; a card's bending motion stays. Sandbox `t136_clean_anim/out/<shot>/rig_mesh.$F4.bgeo.sc` for W5 / W7. W2's
  root ring sits up to 2.55 cm off the scalp at rest and turns with the hair: strand roots must come from the zone.
- Local region update speed (v0.3 patch, 2026-12-07; sandbox `tests/t144_regions_speed/`): a Width / Depth edit on
  char_Goat_Little (76 locks, 95 k skin prims) cost 6 s in the GUI and 10-15 s in hython; the answer is the same to the
  byte (both Goat scenes, 12 edits single-threaded, regions / data / outputs 0 and 1 against the build before; pytest's
  local = full trials). What it keeps, and why each is safe:
  - `_LAST_SPLIT[12]` `given`: per lock under 1 the skin it gave up, with its key; reused for a lock whose root, oval,
    group, Influence, mask and first-split territory are the same (`_shrink_given(reuse=)`).
  - `region_mesh` cooks only the locks whose inputs changed (hidden parm `region_mesh_ids`, set and reset with undo
    off around one cook; per lock key: its piece's prims, points and P, or a drawn lock's spine; the scalp's digest):
    their columns are spliced into the last `MeshNear` after checking the layout, else a full cook. Nothing changed: a
    NEW MeshNear on the same arrays (callers compare the mesh before and now by position, never by identity: the same
    object skipped region_candidates' mesh pass, 12 points off).
  - The fine scalp (`_scalp_info`: vertex tables, centres, groups, digest, a per-scalp cache dict) while SCALP_FINE has
    not cooked again and P is the same; centres and groups are `logic.ScalpList` (a list keeping its read-only numpy
    array and a `memo`: `_roots_on_skin`'s prim per root). Per-scalp caches in logic: each root's distance column,
    oval cover, past-reach column (`region_candidates`, `overlap_owners`).
  - `MeshNear.matrix` (`_mesh_matrix`, read-only, one per MeshNear) and `.uniform`; `_write_split` keeps the owners
    and weights it froze (`_LAST_SPLIT[13]` / `[14]`) and compares lists instead of reading 95 k points back.
  - `update_regions` pauses Python's cyclic GC (its full collections cost 0.05-0.2 s at random); everything else is
    the same arithmetic in numpy, broadcast in the same order (`_OvalRows`, `_nearest_cells`, mask arrays in
    `_shrink_again`): a min / argmin of the same values, never a sum in another order.
  - Not done (risky for byte-equality): caching `_settle` / `_shrink_again` across edits.
  - hython, `t144/py/timing.py`, medians of 5 (machine at ~20 % load from other sessions): v001 Width 0.90 s, Depth
    0.89 s; ctl_infl1 Width 0.74 s, Depth 0.80 s (before: ~12 s / ~7-8 s). The first edit of a session is still a full
    split (8.9-9.8 s): the last split's inputs live only in memory. Influence edits on v001 ran 1.2-1.4 s
    single-threaded (not the target; the shrink's settle on ~16 k given points dominates).
- t145, v0.3 patch for the Goat's GUI findings 6-20 (`docs/plans/grooming_v0_4.md` on the v0.4 lead branch):
  - Never change the viewer's state from inside the points state's own callback (`onMenuAction`, the menu-item keys
    L / B): `_defer` the `gw.toolbar("set_tool", ...)` call. Done inline, Houdini took the state change for the artist's
    pick, `_came_back` ended the tool ("Edit points / Draw lock ended, the select tool was picked"). Points <-> Draw
    keeps the viewer in the node's state: `_end_shape_tool(keep_viewer=True)` -> `exit_tool("switch", False)`.
  - The viewport menu shows only the step's own items (`points_keys.step_item_ids`, `onMenuPreOpen` sets "visible").
  - `pickable()` leaves out excluded locks unless already picked: a click, a box or Ctrl+A never takes a lock that
    grows no hair (Ctrl+A then Del deleted 8 excluded drawn locks unseen). A multi-delete says "Removed N locks".
  - Panel Del: a `QShortcut` on the tree never fires in Houdini (its own Delete wins). `_LayerTree` accepts the
    `ShortcutOverride` and handles Delete / Backspace in `keyPressEvent` -> `GroomingUI._delete_key`.
  - Missing locks act on the whole selection: `delete_orphans(ids)` one undo step with a result line, header "Select
    all missing" / "Delete all missing" (`delete_all_orphans`), several selected show one Properties. Give settings
    (decision for the Goat's 8a): the missing lock's settings are MERGED into the target's own overrides (a setting
    both have takes the missing lock's value) and the line names what was replaced. Offered first: new / unsure locks,
    same group, nearest by `Orphan.root` (kept at Detect, written to JSON only when known); every other lock under
    "Other locks...".
  - The isolate drops ids that are no longer locks on refresh (`_prune_isolate`); none left ends it, so the panel never
    reads "Isolated:" over an empty list.
  - Section guide (t164, 2026-12-09, the user via 077: "I don't need the numbers. What I want is that the shape of
    W x D and T reflects the handle's actual size and angle"): at each picked handle in Edit an ellipse of the
    section's real width x depth at its real angle, width axis solid in the picked colour, depth axis dashed neutral,
    no text (`_draw_guides`, drawable `section_guide`). The size and angle are the MADE MESH's own ring at the handle
    (t226 below; `section_shape`: its principal axis when clearly flat, else the tilted axis), so a measured record, width_mult, the handle's factor, twist and tilt are all
    in it as the cook has them. A grip drag's factor and a tilt drag size / turn it live; the ring is read again only
    after the made mesh cooks with no drag running. Helen, GUI: first draw 138 ms (the made mesh read once), a tick
    3.1-3.5 ms with 6 handles. Against the hair at that plane (p1-99 of the strands' cut), hair_back_11 measured /
    hair_back_05 not: width +14 to +18 % / +11 to +22 %, depth +14 to +17 % / +32 to +103 % (the guide is the card;
    the strands are fitted inside it). Pytest `tests/test_grooming_section_guide.py`.
  - Display > Scalp / Source mesh across a viewer state change (t164, 2026-12-09, the user's report: Scalp ticked, Esc
    out of Edit points, the scalp gone, entering again did not bring it back). Measured in GUI Houdini 22: a viewer
    state change disables (`enabled()` False) every `hou.SimpleDrawable` of the viewer made before it, ENTERING a
    state as well as leaving one; flags otherwise unchanged, nothing enables them again. The panel's poll draws the
    overlays again whenever one is disabled (`controller.poll_overlays`, `adapter.overlays_lost`), never while Paint
    is on (it draws its own scalp; its exit draws them, `_restore_display`). Scalp grid and Guides are parms, not
    drawables: unaffected. A GUI check must change the overlay and grab in SEPARATE calls: the viewport redraws on
    Houdini's idle loop, which a script pumping `processEvents` never reaches (grabs within one call all matched).
    Pytest `test_the_poll_draws_the_overlays_again_after_a_viewer_state_change`.
  - Paint: the scalp drawable is coloured before it is made (made white and coloured after, it drew a white / dark
    patchwork until the first stroke); Esc puts the viewer back in the network it showed before Paint
    (`_pwd_back`) and draws Display's scalp / source overlays again (`_restore_display`).
  - The KEYS list said I is panel only (over the viewport I is Houdini's: it dives into the HDA). Since t164 I over
    the viewport isolates too, while Edit points is on (below).
  - Viewport keys while Edit points / Draw lock is on (t164, 2026-12-09, the user's report: T after drawing a lock
    started Houdini's Move tool and left the state; I left it too). The state's application key filter
    (`_KeyFilter`, `_viewport_key`) takes T / R / E / Y / Q / I over the viewer before Houdini's hotkeys
    (ShortcutOverride accepted, KeyPress consumed), by `points_keys.viewport_key(letter, tool, step, handle_shown)`:
    T / R / E / Y pass to Houdini only in Edit with the handle shown AND enabled (a parked handle is disabled); else
    they are taken: T / R / E set the HUD's mode (and leave Section), the rest say why on the status line
    (`viewport_key_message`). Q (repeat the last tool) is always taken. I isolates the picked locks (again = every
    lock) through the menu's own action; in Draw it is taken. Ctrl / Alt / Meta combos and text fields are left
    alone. Why a filter: with the handle hidden or disabled, `enterTranslateToolState()` (what T runs) switched the
    viewer out of our state; Houdini's hotkeys never reach `onKeyEvent`. Posted QKeyEvents pass the filter but do
    not trigger Houdini's hotkeys, so a GUI test checks the filter's record (`STATS["viewport_keys"]`), with the
    cursor faked by `LIVE["test_cursor"]` (never `QCursor.setPos`: it moves the artist's mouse). Pytest
    `tests/test_grooming_viewport_keys.py`.
  - Not changed (the user's call): new menu items (viewport Isolate / Hide / Frame / Include, lock Duplicate / Copy /
    Move to group, group Rename / Delete / Exclude), "Keep the old name" on Give settings. A drawn lock joins group
    "main" even when that group is hidden, so it draws no hair: noted only.
  Check: GUI `tests/houdini/grooming/accept_t145_gui.py` (real input), pytest `tests/test_grooming_t145.py`.
- t147, v0.3.x the Goat's menus (the user's picks 2026-12-07, layout A: flat menus; plan block "t147"):
  - Controller part is the mixin `menus.MenusMixin` (first in GroomController's bases), the view's part `ui_menus.py`;
    both LF, `controller.py` / `ui.py` (CRLF) only got hooks. Every action is ONE undo step with a result line, no
    dialog: Duplicate (adapter `duplicate_lock` per lock inside `_one_step`, the copies become the selection, Ctrl+D in
    the panel), Copy / Paste settings (the panel's clip, not the scene's: the copy's overrides REPLACE the target's;
    onto locks or groups), Move to group (`_apply_move`, the drop's own write; "New group" makes `group_N` and starts
    its rename), group Rename (F2 or the menu: the group row is editable), Exclude / Include group (`_lock_flag` on
    its locks), Delete group.
  - Delete group (the user: its locks go with it): drawn locks are deleted (`delete_drawn_locks`, same undo step),
    mesh locks go to **Deleted locks** (`config.DELETED_GROUP` "_deleted"), a real group kept last in `groups`
    (`model._deleted_last`, `_group_order`), shown as a top-level row after Missing locks: archive icon, not
    renamable, not draggable, no Delete, only the View block in its menu, its locks excluded. Leaving it (Move to
    group, a drop, New group) sets `excluded` False ("back in the hair"); nothing can be dropped INTO it. Masks /
    effects scoped to the deleted group stay and are named ("reach no lock now"). All locks' counts leave it out.
  - Give settings › Keep the name (a tick first in the submenu, `_StayMenu` keeps the menu open on it; remembered in
    the panel prefs `keep_name`) and the same tick in the missing lock's Properties: the target takes the missing
    lock's name; `Lock.mesh_name` keeps the piece's own name so Detect (`logic.match_locks` by name) still matches
    it. A name another lock holds is not taken (the line says so).
  - t247, rename a lock (the user, 2026-12-17): double-click on the name (`_LayerTree.on_name`: right of the Skin / Guide
    cells, short of the +; the row neither folds nor opens), F2, or the lock menu's Rename; the row clicked only.
    `GroomData.rename_lock` keeps the piece's name in `mesh_name` ("" again when renamed back). Refused: empty, another
    lock's name or piece name, a missing lock's name; two names of one USD prim are not refused (`usd_paths` numbers
    one, the line says it). Whatever finds a lock by a piece's name reads `mesh_name or name` (`logic.match_locks`,
    `adapter.assign_pieces`, `spines_from_publish`; `apply_detect` numbers a new piece named like a renamed lock).
    `name` is NOT in a lock's cache key (`_KEY_SKIP_ATTRIBS`): kept strands say the old name, `_stamp_names` writes the
    current one on the merges (`hair_cache` / `groom_cache` and the captured groom). Anything new that reads kept
    strands directly and shows or writes their `name` must stamp it too. Check: pytest
    `tests/test_grooming_t247_rename_lock.py`, sandbox `t247_rename_lock/prove.py`.
  - A toggle item with an icon (Flip root, Exclude from hair, Keep the name) draws its icon in ACCENT while on: Qt draws
    no check mark beside an icon, so the state was invisible.
  - Viewport state menu (both points steps): the template holds each step's own items, then shared blocks with
    separators: View (Isolate, Hide, Frame, F its hotkey `view_frame`), the lock ops, Hair (Flip root / Exclude /
    Reset shape, `points_keys.HAIR_ITEMS`), Remove. `onMenuPreOpen` -> `_menu_lock_states` relabels (Include in hair,
    Root back at the scalp end) and turns them off with no lock (Reset shape: no edited lock). `menu_lock_action`
    acts on the picked locks, else the one under the mouse; Hide / Flip / Exclude / Reset shape one undo step each,
    Isolate / Frame view states.
  - The tree's lock actions in the viewport menu (lead 105, the user's pick 2026-12-12: lock actions only; group
    Rename / Color / Delete / Include stay in the tree), and the menu regrouped by what the artist does (the user: "de y
    sap xep"). Blocks, top to bottom: shape (Edit: Handle strip, Redraw, Handles and falloff ›, Orientation ›, Reset tilt,
    Reset width and depth; Select: Edit the picked locks) / pick (Pick all, Pick its group, Pick no lock or handle, Pick
    through) / view (Isolate, Hide, Frame, Display ›: the locks' own look, where the tree's row menu has it) / Lock › (the
    lock and its shape: Duplicate, Copy lock, Paste lock, Paste shape, Reset shape), Settings › (Copy, Paste of <lock>,
    Reset settings | Move to group ›, Whorl › | Confirm match), Hair › (Exclude / Include, Flip root, Measure from the
    mesh, Measure again from the mesh: locks of the mesh, fresh / measured, as the tree shows them) / Remove / Tools ›
    (Edit: Back). Include in hair was already there (`hair_labels`). Pick its group: one group is the tree's group click
    (`select("group", ...)`: its row lights, the state picks its locks, Edit keeps editing them); several groups are
    their locks, as the tree's Shift+click over group rows (those rows stay unlit: the tree keeps them in its own UI
    state). No hotkey: G is Houdini's in the viewer (next group, home selection), Shift+G grows the selection.
    `pk.lock_menu_states` decides labels / on / shown, `pk.lock_menu_calls` the controller calls, the same the tree
    fires (`copy_settings`, `paste_settings`, `select` + `reset_settings`, `move_to_group`, `new_group_for`,
    `confirm_matches`, `measure_locks`, `measure_again`, `edit_whorls`, `set_row_display`, `select`): one undo step and
    the tree's result line, also on the status line. The state defers them to `grooming_workspace.menu_calls`
    (allow-list `MENU_CALLS`): the controller syncs the panel and the viewport, never from inside the state's own
    callback. New group with a panel open runs `ui_menus.new_group` (its rename starts). A `ViewerStateMenu` is fixed
    when the state is bound: Move to group › holds `MOVE_SLOTS` (24) items and Whorl › Add to › `WHORL_SLOTS` (12),
    which `onMenuPreOpen` labels with the groups (the tree's order, Deleted locks left out) / whorls and hides past
    their count; past 24 groups the last slot says the rest are in the panel. Copy / Paste settings use the panel's
    clip: without a panel open the copy is not kept. Pytest `tests/test_grooming_viewport_lock_menu.py`; the GUI
    (nested submenus labelled at open) is not checked headless (hython has no `ViewerStateMenu`).
  - t186, the right-click segfault of this menu (2026-12-12, main 9a48e8a, the user's test Houdini): Houdini calls
    `onMenuPreOpen` once per menu and strip (12 here), each with ITS OWN items, but 22.0.466 also hands the TOP-LEVEL
    call a stray `display_hair` (the Display submenu's last toggle). Writing "value" to that stray entry is what kills
    it: Houdini skips the remaining submenus' calls and the next right-click segfaults (no crash log, a crash hip).
    Bisected in GUI Houdini on the Goat (sandbox `t186_menu_crash/`, posted Qt events only): a callback doing nothing
    passes; without the lock states passes; without labels still crashes; without "value" passes; "value" only in the
    Display call passes. Label / enable / visible on the stray entry did no harm, nesting 3 deep and hidden slots
    neither. Rule: each call writes only the items its own menu holds (`pk.menu_own_items(menu)`: a submenu's or a
    strip's direct children, any other id = the top level); a menu holding no lock item skips the data read. Pytest
    `test_a_menus_callback_writes_only_its_own_items` (a fake top-level call with the stray entry). A GUI test can open
    the state menu with posted Qt events (`qt_input.button(right=True)`): Houdini's menu is an `RE_Window` top-level
    widget, not a `QMenu`, so `activePopupWidget()` is None; a second right-click while it is open only closes it.
  - F2 in Houdini (the GUI check): the tree takes F2 itself (`_LayerTree._rename_key`, ShortcutOverride accepted, as
    Del in t145), and `set_selection` makes the first selected row the current one: a group picked from code or
    a refresh left the current row on All locks, so F2 opened no editor. Offscreen tests never saw either.
  - `real_input.button(down, right=True)` sends the right button (GUI tests open context menus for real).
  - Save path ported from 091's f9596e4 (`build_hda._usdexport_save_path` on both USD Exports): a Goat publish
    no longer warns "The layer imported from SOPs has no save path set"; both USDs byte-equal to 29d32c2's HDA
    (hython, `HOUDINI_MAXTHREADS=1`, sandbox `t147_ui_menus/pubcheck/`).
  Check: pytest `tests/test_grooming_t147_menus.py`, GUI `tests/houdini/grooming/accept_t147_gui.py` (real right
  clicks on rows and menu items, F2, Ctrl+Z, the viewport RMB and F).
- t147 UI fixes (the user's try of the Goat, relayed by 077, 2026-12-07):
  - A click on a group's or All locks' Skin / Guide cell keeps the row's fold (`cells.pick_cell` opens only a lock
    row): a group's fold also shows its locks, so the click opened the group by itself.
  - Refresh in place (the user's "the panel flickers on every edit"): `show_tree` keeps the items when the rows, the
    UI size and the narrow class are the ones shown and nothing changed an item since (`_tree_dirty`: a text typed in
    the tree, a Guide stack `show_guides` really rebuilt; `ST.show_guides` leaves a stack that already shows its rows
    alone, so a full build is not followed by a second one). `set_selection` leaves rows already selected as they are,
    with no scroll to them (an edit kept pulling the tree back to the lock). Properties: when only setting values
    changed (`_settings_in_place`: the same dict with settings / advanced as key lists, every row `can_update`), each
    `_SettingRow.update_from` sets value, mixed, bold / grey and tooltips on its own widgets: the slider under the
    mouse and the field with the focus stay. Anything else (other parts, a badge, a resize; the panel's own
    `show_properties(self._props)`, the same dict) rebuilds as before; `_in_place_miss` says why. Measured in
    Houdini (GUI f1): an edit's refresh repainted neither viewport, the scroll stayed; before, both were rebuilt.
  - P1 (t200, the lag audit t199: a Properties rebuild was 55-104 ms of each write's refresh): the head (title, the
    facts' values and colours), the Measured cells and Attributes line, the Effects tab's rows (icon and colour by
    `runs`, the why: `ui_effects.effect_flags`, shared with the build), the Settings tab's count and the More line are
    set in place too, while their parts stay the same (`IN_PLACE_PARTS`, `_in_place_shape`: the facts' names, the
    measured cells' names, the effect rows' id / kind / name and their head "On this lock"; the widgets in
    `_props_parts`). The checkboxes line is made again in its place when `state` changes (its boxes act on the ids and
    values they were made with), its boxes put in the Tab chain where the old ones were (a new widget is last in it);
    with the keyboard focus on one of its boxes Properties rebuild as before. So a lock-to-lock pick with the same
    parts, a tool switch, a cook's new numbers and the effects a first edit flips no longer rebuild; main left the
    Settings count and More's "(N set here)" as built after a first edit set in place. A fact more or less (Viewport:
    hidden, Match), a legend change, another kind, a resize still rebuild. After an in-place refresh `_settle_props`
    also lays out the shown widgets inner first and has the scroll area size the column (a pick set in place drew the
    checkboxes and folder tabs in their old columns and the page 1 px short; main's rebuild still does). Check: pytest
    `tests/test_grooming_t200_props_in_place.py` (each case against the panel's own rebuild: texts, visibility,
    tooltips, icons, places, Tab order).
  - t157 (the user, 2026-12-16: a pick of another lock stalls): a pick from lock to lock keeps the page also where the
    locks differ in rows. Made again alone in their place (`_swap_part`, only for parts without a Tab stop): the facts'
    box, the Measured box (a cell more or less, or a value that starts or stops taking a row of its own, `_stat_shape`),
    the marks' legend, the Motion / Side notes; set in place: the Motion and Side rows (a menu's words may differ, its
    values not: "Auto (Left)"), the Tilt row's word. "Auto (Left)" -> "Auto (Right)" alone rebuilt the page before. Still
    built again: other effect rows, another Section shape, a drawn lock's section, one lock -> several, another kind. A
    new row in Properties that differs from lock to lock needs its place in `IN_PLACE_PARTS` and `_parts_in_place`, else
    it is the rebuild again (`_in_place_miss` names it).
    A pick reads the groom once: `select`'s copy is handed on (`paint_needs(data=)`, `tool_cells(data)`,
    `bone_detail(id, data)`, `adapter.outside_oval(..., data)`, `rig_bone_info(..., data)`); a read is ~4 ms on Helen
    (3 MB of measured text, then the copy) and there were four. "Outside root area" is kept per lock by
    `adapter.outside_stamp` (a number the store gives each text it reads, the split's key, the spines' cook), not by
    `data.to_json()` (6 ms a pick). Helen, hython, the tree click alone, medians: 78-79 -> 17-19 ms for pairs that rebuilt
    the page, 38-40 -> 16-18 ms for the others, ~3 ms more the first time a lock is picked; 4 of 140 picks rebuild (84 of
    140 before). Not measured in the GUI. Check: `tests/test_grooming_t157_pick_in_place.py` (every ordered pair of
    seven selections, three tabs, 400 / 760 / 1100 px).
  - A drawn lock is named after its group (`logic.drawn_lock_prefix`: the group's name as shown, spaces to "_";
    drawn_NN only with no group or in Deleted locks), the next free number (`logic.lock_name`). Duplicate and Paste
    lock go through the same `_new_drawn` and are named so too.
  - GUI scripts walk the tree by `topLevelItem` / `child`, never `QTreeWidgetItemIterator`: Qt keeps an iterator
    registered on the model, and once the panel rebuilt the tree it pointed at deleted items, so the panel's next
    `takeChild` crashed Houdini (`faulthandler` in `accept_t147_gui.py` found it). `accept_t145_gui.py` still has one.
- Edit speed on the Goat (t148, v0.3 patch, 2026-12-07; sandbox `tests/t148_cook_speed/`). Where an edit's time goes
  (hython, the panel's own path: `GroomController` with a no-op view, medians of 5; GUI on the secondary monitor, single
  runs, from the call to the viewport drawn):
  - A parm edit that reaches no region (density, frizz, clump): 0.2 s hython, 0.35-0.5 s GUI. The node's cook is ~0.12 s
    (`drawn_locks` ~45 ms, `lock_keys` ~25 ms, PREVIEW 15 ms, the one lock's loop), the panel's refresh ~0.06 s
    (`lock_infos` 0.04 s). Nothing there grows with the skin.
  - Width / Depth / Influence / a handle: 0.9 / 0.9 / 1.1-1.3 / 1.3 s hython, 1.2 / 1.2 / 1.9 / 1.6-1.9 s GUI;
    `update_regions` (`_split_parts`, the local split, `_write_split`) is 0.6-0.95 s of it, the cook 0.2-0.3 s.
  - The skin's size: Region subdivisions 1 (23,864 prims) against 2 (95,456): Width 0.41 vs 0.93 s, a handle 0.55 vs
    1.41 s, density 0.20 vs 0.21 s, cold cook 3.3 vs 6.9 s. The region work scales with the skin, the hair does not.
    Fewer prims changes the split (not byte-equal): the artist's call, never set by the tool.
  - Display Mesh is not faster (Width 1.0 s, density 0.27 s): the region work and the panel are the same and the made
    mesh (`made_mesh/attribvop1`, ~50-60 ms) cooks instead of the hair.
  - What was slow, now fixed: (1) an edit after an undo or redo split the regions in full (only the last split's inputs
    were kept): `_SPLIT_HISTORY` keeps the last `config.SPLIT_HISTORY` (4) by token; nothing changes an entry once kept
    (a local update copies what it starts from, region_mesh copies what it splices). Two edits + an undo 7.2 -> 2.0 s
    hython, Depth after Ctrl+Z 5.2 -> 1.2 s GUI. (2) A drawn lock split in full whenever the Overlap set changed (the
    Goat's defaults are Overlap, so every draw): the Compete split reads no lock's mode, so the local split starts from
    the last Compete owners (`last[10]` if the last split had Overlap locks, else its owners) and Overlap is added in
    full as before. Draw 5.3 -> 1.85 s hython, 7.2 -> 3.8 s GUI (2.1 s after an undo). (3) `drawn_locks` remade every
    drawn lock's arrays on every data edit: `_DRAWN_MEMO` keeps them by curve, section, settings and the rest scalp's
    cook (45 -> 20 ms).
  - `owner_dist` in a local update: before, written only where a point's owners changed, so a handle move left the old
    distance where the owners stayed (the full split writes the new one). `_owner_dist_moved` rewrites it where an
    owner's mesh distance changed (another layout: where the value differs). It feeds only the SCALP_REGIONS prims
    (`lock_infos`' floating area); outputs 0 and 1 never read it.
  - Byte check (`verify.py`, 19 steps: edits, undo, redo, two draws, Influence Mode switches, single-threaded): outputs
    0 and 1 and groom_data equal 03b72cd at every step on both Goat scenes; the frozen regions equal too except
    `owner_dist` where 03b72cd's local update had left an old value; at every step the regions equal a full split made
    then (owners and owner_dist, 0 points off).
  - Still slow: the first region edit of a session (a full split: 7-8 s hython, 14-15 s GUI); kept inputs exist only in
    memory. Not done: precomputing them on load (a 7 s wait at open instead).
- v0.3.x patch t149, pointed lock tips (2026-12-07; sandbox `tests/t149_tips/`, the user's pick A + B of four):
  - Why tips read wide (Goat screenshot, a 4-handle drawn lock): a drawn lock's width is width x (1 - (1 - taper) u^2)
    and new locks took taper 0.3, so the asked tip was 30 % of the root (a 2 cm lock: hair 0.82 / 0.72 / 0.61 cm at
    0.9 / 0.95 / 1.0 of its length). The hair did what was asked. The Tip taper tooltip said "0 = blunt, 1 = pointed",
    the reverse (taper = the share LEFT at the tip), and a Width / Depth ramp replaces Tip taper with no word (every
    Goat drawn lock had one, ending at 0.2 / 0.143).
  - Now: new drawn locks take `config.DRAWN_TAPER_NEW` 0 (the panel's Next lock, `points_keys.ToolRecord`,
    `draw_lock`, `add_drawn_lock`); the same lock ends 0.35 / 0.20 / 0.10 cm. `DRAWN_TAPER_DEFAULT` 0.3 stays the
    value a stored lock without one reads and the `Lock` field's default, so saved scenes and fresh Detects keep
    their bytes. Tooltips read 0 = pointed (`spine.TAPER_TIP`, the toolbar's); Drawn shape's row reads
    "Tip taper (ramp)" with `TAPER_RAMP_TIP` when a selected lock has a Width or Depth ramp (`values["taper"]["ramp"]`).
  - Mesh locks were left as they are (the user's call): their hair ends as wide as their mesh (Goat hair / mesh_w at
    the end median 1.01, p90 1.48; Helen 1.29, p90 1.59); a blunt card gives a blunt tip (Goat hair_top_03 / 04 / 06
    / 12). Narrowing past the mesh (a Tip setting for every lock, strands onto the spine's tip) was offered and not
    picked; the last handle's Width x already does it (`place()` multiplies the offset by edit_wf).
  - Checks: pytest 2027 passed; accept_v03 `--only eq,persist` (`--eq-base det_base_ffeb23c`, `t149_tips/out_accept/`):
    41 checks, 40 PASS, 0 FAIL, i8 not here (GUI). grooming-check on a Goat copy with the 4-handle lock drawn
    by old and new code: every mesh-lock tip metric the same (tip_end_wide_worst 1.51, Helen 1.45); the new lock at
    0.9 of its length 0.38 cm of 0.38 asked (old default 0.83 of 0.87). Its root fan (3.9-4x the set width at 0.3,
    the skin it took from four forehead locks) is the same with either taper. qc_capture close-ups
    `t149_tips/pics/tip_before_after.png`. Not tested: real-input GUI of the panel row / tooltip (pytest's
    offscreen Qt only), Helen with a new drawn lock, shots, publish.
- v0.3.x patch t151, the hair mesh input is optional (2026-12-08; the user's report on the Goat, "it still needs input 1";
  sandbox `tests/t151_optional_hair_input/`): the HDA's `min_num_inputs` is 1 (was 2). Input index 1 "Hair mesh (rest)"
  goes through `hair_mesh_wired` (a Switch after `rest_frame_hair`, `build_hda.HAIR_PICK_EXPR`
  `if(strcmp(opinputpath("..", 1), ""), 0, 1)`) before `IN_HAIR`: wired, input 0 (the mesh as before); empty, the Add
  `no_hair_mesh`, so the Time Shift, which errors with no source ("Not enough sources specified" all the way down), is
  never cooked. Every other node takes the empty mesh without an error or a warning: no pieces, no mesh lock, the mesh
  limit and `region_mesh` find nothing, drawn locks, density, Update regions and Publish (USD + mesh USD) run as usual.
  - `grooming_adapter.hair_wired(node)`. `detect` raises (RuntimeError, `config.NO_HAIR_MESH_TEXT`) BEFORE reading
    anything: with nothing wired it would call every mesh lock missing. The panel (`controller.hair_wired`,
    `view.set_hair_mesh`) greys Detect locks, puts the text in its tooltip and as one line under the result line
    (`ui._no_hair_label`, no modal); `controller.detect` refuses with the same line. `deform_problem` says "no rest hair
    mesh wired" when an animated hair mesh is wired without a rest one.
  - The first drawn lock on a node with no split and no hair mesh makes the first split (`_new_drawn` calls
    `split_regions` in the same undo step), as Detect does on a mesh groom; without it the lock said "no regions yet"
    and grew from the whole scalp (Goat GUI: two drawn locks 952,181 strands). With a mesh wired nothing changed there.
  - A mesh groom with its mesh unwired: no error, its mesh locks grow nothing, its data is not touched (Detect is
    refused); wired again, output 1 is what it was.
  - With the mesh wired the groom is byte-equal to 6f4a63d (single-threaded, `bytecheck.py`: outputs 0 / 1 / 2,
    groom_data and the frozen regions as saved, after a drawn lock and after its Width edit) on both Goat scenes and
    Helen v01 / edited (numbers in the t151 notes). Checks: pytest `tests/test_grooming_optional_hair.py`; accept_v03
    `--only scalp_only` (`accept_v03_scalp_only.py`, Helen v01: a scalp-only node and the scene's groom unwired).
- v0.3.x patch t152, a new drawn lock grows as its neighbour (the user's pick C of the Influence review, 2026-12-08;
  `docs/plans/grooming_influence_review.md` sections 1, 4b; sandbox `tests/t152_new_drawn/`):
  - `_new_drawn` (draw, duplicate, paste) gives the new lock the resolved Influence Mode, Influence and Max reach of the
    nearest root of its group, else of any lock (`logic.drawn_neighbour`, `NEIGHBOUR_SETTINGS`, `new_drawn_overrides`:
    written only where it differs from what the lock inherits). It took All locks' before: Goat's say Overlap, 0, 6 cm
    while its forehead drawn locks say Compete, 0, 2.5, so a lock drawn on the forehead took skin up to 6.2 cm away
    (3,581 strands; now 1,226 within 2.6 cm). A first build forced Compete + Influence 1: on the crown, among locks at 0,
    every lock's given-up skin went to it (8,999 strands, 99 % outside its oval): do not force Influence 1 again.
  - Max reach shows on a lock / group's settings only when that level (or one of several selected locks) sets its own;
    All locks keeps it under Advanced. `adapter.outside_oval(node, ids)` (read only: spines, fine scalp, frozen split)
    is the share of a lock's frozen skin outside its root oval, weighted by `owner_weight`; the panel's "Outside root
    area" for one selected lock, kept per data text. An Influence layer over locks at Influence 0 says "No effect on"
    them (`layers.influence_zero_locks`): it only multiplies Influence.
  - Roots outside the oval at Influence below 1 (forehead_03 61 %) are the rule's step 3, unchanged here (review
    section 1); the Territory design for v0.4 (section 5) replaces it.
- v0.4 rename round (2026-12-11, the user's decisions in `docs/plans/grooming_v0_4.md` section 10, 2026-12-09 / 10;
  a session from lead 105). The notes after this one keep the old names; what holds now:
  - Names: Territory -> root area everywhere in the code (`grooming_root_area.py`, `logic.root_area_*`,
    `config.ROOT_AREA_*`, tests `test_grooming_root_area*.py`, `accept_root_area*.py`); Take -> Exclusive (setting
    `exclusive`, `logic.exclusive_on`), Share -> stack (`ROOT_AREA_STACKED`); `spread_cm` -> `root_spread_cm`;
    `REGION_RULE` / `region_rule` -> `ROOT_AREA_RULE` (4) / detail `root_area_rule`. Only the split RULE's names moved:
    the lock "regions" stay (`regions` parm, `split_regions` / `update_regions`, nodes `region_frame` / `region_join`
    / `region_mesh`, Update regions in the panel). The effects' "Show influence" is another thing and stays.
  - Removed: Influence, Influence mode (Compete / Overlap) and Influence layers; Max reach; the old split
    (`region_owners` and its helpers, `_shrink_given`, `_LAST_SPLIT`, the mesh limit; `region_mesh` stays for
    `owner_dist`, "thin under floating mesh"); the old-scene bake (`territory_bake`, `territory_baked*`, baked
    `owner_div`, Root spread -1 "no limit"). A scene split by an older rule opens with regions out of date
    (`mark_old_regions`) and Update regions splits it by today's rule. Stacked prims get `owner_div` [1, 1, ...] (each
    owner keeps its full density; `ROOT_AREA_STACKED_DIVIDE` divides by the count).
  - A drawn lock on such a scene still gets skin and hair at once (W8 F5, 2026-12-14). Before, `update_regions`
    left the split alone while the message named donors from the footprint: 0 faces, 0 strands. Now
    `_edit_old_split` writes it: the lock becomes a CO-OWNER of its footprint points (`footprint_owners`), nothing
    else is split. Why co-owner and not taking the skin: nobody loses a face; `owner_div` keeps each old owner's
    divisor and gives the new lock 1, so every other lock's strands are byte-equal; and Delete just removes the id
    (the split comes back as it was, with no record of who had what). Taking the skin would have left that
    footprint bare on Delete. The message says "shares skin with", not "skin from". The rest of the split stays by
    the old rule, regions stay out of date, and Update regions splits the lock by today's rule. A root moved
    meanwhile leaves its skin where it was, as for every lock of such a scene. Helen edited (t220): 4 faces, 122
    strands, donors 1,026 / 2,779 / 2,585 as before.
  - Migration (`model.migrate`, SCHEMA 14): one step for any older file: renames settings (`thick_*` -> `depth_*`,
    `spread_cm` -> `root_spread_cm`, `territory_take` -> `exclusive`) and lock fields (`thick_cm`, `thicks`), drops
    Influence / Max reach / Influence mode, a Root spread below 0, the bake flag and Influence / Territory layers.
    Nothing else is converted (not in production, the user 2026-12-09). The old names are spelled in pieces there so a
    rename of the words never rewrites them (the first pass of this round did: `"root_spread_cm": "root_spread_cm"`).
  - Whorls are tagged by hand (`GroomData.whorls`, `Whorl(id, name, locks)`, ids never reused, a lock in one whorl
    at most, an emptied whorl goes): lock row menu › Whorl › Make whorl of N locks / Add to › / Remove from whorl /
    Delete <name> (`menus.edit_whorls` -> `adapter.edit_whorls`, one undo step; `grooming_root_area.refresh_whorls`
    writes the split's `whorl_locks` / `whorl_centres` in the same step, nothing split again). Centre = the mean of
    the whorl's locks' roots on the skin (`whorl_centres`); a local split whose owners do not change still writes when
    the centres moved (`whorls_same`). Roots still go on the sunflower within `WHORL_DISK_CM` 0.7. `logic.whorls`
    (auto-detect) is gone. The row's tooltip says "In <whorl>", the tree filter knows "whorl". Color by **Whorl**
    (`config.COLOR_BY` item 3): prim `whorl_cd` (`logic.whorl_color`, untagged `NO_WHORL_COLOR` grey), picked by the
    display VEX (`cb == 3`) and `_cached_hair`'s colour.
  - Accept: `accept_root_area.py` now checks the scene split in full by the rule, every local edit = the full rule
    (`off_rule` 0), Root spread 0 trims to the root area, six undos back; the bake / frozen-skin / migration checks
    (`accept_v02a` p4) are gone.
  - Phase 2 (2026-12-11, the user's OK of the rule via lead 105): Exclusive is replaced by three sliders per lock, with a
    Preset row above them (mockup B, `ui._OverlapPresets`: Add | Blend | Split | Win, "Custom" when the values match
    none, "mixed" for a picked set that differs; a click is one undo step, `controller.set_overlap_preset`):
    `overlap_strength` 0-4 (default 1), `overlap_edge` 0-1 (0), `overlap_stack` 0-1 (1). Presets
    (`config.OVERLAP_PRESETS`): Add = Stack 1 (a click sets only Stack), Blend (1, 0, 0), Split (1, 1, 0), Win (4, 0, 0).
    Rule (`logic.overlap_shares`, per prim over the locks that grow there): claim c = Strength x mask / d (d =
    `oval_distance`), p = the largest 1 / (1 - Edge) of them, q = c^p, share f_k = q_k / (q_k + sum_j (1 - Stack_k x
    Stack_j) q_j); `owner_div` = 1 / f (the HDA divides density by it), owners under `OVERLAP_MIN_SHARE` dropped.
    Every lock Add gives f = 1, `owner_div` [1, 1, ...]: the split and the hair are byte-equal to Phase 1's Share
    (checked on the four t174 scenes). Win next to an Add lock shares ~80 / 20 by claim. `_stacked_takes` /
    `ROOT_AREA_STACKED*` / `exclusive_on` are gone: stacked locks now share by these sliders.
  - The root leak guard (`take_keep`, `oval_take`, detail `root_area_exclusive_*`, names kept) is on for Split and Win
    (`logic.keeps_roots_out`: Stack 0 and (Edge 1 or Strength > 1); Win keeps Edge 0 to share 80 / 20, so Strength
    stands for it). Migration (SCHEMA 15): `exclusive` On -> Strength 4, Edge 1, Stack 0 (nearest the old Take,
    shows "Custom"), Off -> nothing. With any Stack 0 lock the local split skips its oval-only shortcut (an oval moves
    the claims wherever the lock grows). The lock key (`lock_key`) carries (Strength, Edge, Stack).
  - Later (the user, 2026-12-11): a Strength mask layer (Strength x a painted layer per lock). This round Strength is a
    slider only; `root_area_owners` already takes `mask` per lock for it.
  - Phase 3 (panel v14, `E:/00 Project/.claude/mockups/grooming_redesign_v14.png`, states v02 / v03), in sub-steps.
    Sub-step 1, the Settings tab: sections (`controller.SETTING_SECTIONS`): shape rows (Density, Length, Lock width,
    Lock depth, Twist, Clump, Frizz), More folded (Root to skin, Latest join, Lock depth min, Root spread; open /
    closed is the pref `settings_more_open`), OVERLAP (Preset, Strength, Edge, Stack), LOOK (Cross-section, Viewport
    color); the Advanced tab is gone. Each row has a mark before its field (`mark`: solid bar set here, hollow bar
    set on its group, its tooltip names the group) and a Reset button while set here (the source column is gone;
    right click keeps Reset). A legend above the rows says the marks in words (`controller._legend`, hidden when
    narrow). A picked folder tab / segmented button has a 3 px `PICKED_BAR` under it (`theme_tokens.palette`, from
    checkedFg, 4.5:1). Checkbox "Hide this lock / group / these locks"; Section is "Cross-section", its default "Auto".
    A value past the slider's range says so in the name's tooltip.
    Sub-step 2a, the tree (v11 pick A, v12): no activation icon in the status column; an excluded lock shows "–"
    strands, a muted name, its cells at 0.35 and the word "excluded" underlined (a click on the status cell includes
    it again; its eye is its visibility again, no ban icon); a measured lock with 0 strands says "empty" + the warning
    icon in WARN (`_RowDelegate.empty`, `EMPTY_TIP`); the status tooltip explains ● (own settings).
    Sub-step 2b: a stack row's on (density layer, effect, mask) is a checkbox (`_check_icon`, ROLE_EYE "check" /
    "check-off"), faint while its layer / effect is off, which its status says ("its layer is off", an off row "off");
    the eye stays for what the viewport draws. NAME / STRANDS caps over the columns (the tree's own header stays off),
    LAYER / EFFECT before the stack tools, the line "Stack: <row> › Skin" with "not the selected lock" at its right
    while the selection is another row (`ui_stack.note_owner`, from `show_properties`).
    Sub-step 3a, the action bar: Detect locks / Update regions keep their words from 900 px (x scale,
    `FOOT_WORDS_PX`; narrower the icons alone, never "…"), "Regions out of date" beside the warning icon from 560 px,
    "Last published v003" (`logic.newest_version`, `set_last_published`) from 860 px; Publish names the version it
    writes ("Publish v004", "… anyway" while armed). The armed fill is the token `PUBLISH_ARMED` (a dark WARN under the
    primary's text, 4.5:1), the result line's error colour `TEXT_ERROR` from the theme's red.
    Sub-step 3b (states sheet v02): "editing" in the status column on the locks Edit points shows handles of;
    the soloed effect's box has an accent ring and the other ticked effects say "held by solo"; the row menu of
    a pick where every lock is excluded reads "Include in hair" (sprout), else "Exclude from hair". Rows outside
    isolate were already dimmed.
    Sub-step 3c (states sheets): a setting set on some of the picked locks has mark "some" (a dotted bar,
    `set_on` = (n, of), "set on 1 of 3" in the Reset slot, which keeps one width so every slider is the same
    length) and a "mixed" slider has no thumb; a node that can no longer be read takes the panel's body
    (`set_node_error`, Show the node again = `controller.show_node_again`; the result line keeps the code's
    message); "shot anim" beside the node while Anim runs (from 1000 px x scale, else the menus overflow); Paint
    says "Regions catching up before you paint…" while they do. A missing lock's page already lists its kept settings.
    The selected row follows Houdini (the user's "Theo Houdini", 2026-12-11): inside Houdini it is the theme's
    highlight (amber #755400 in the default theme); the panel's blue is only the fallback outside Houdini (offscreen
    grabs, tests). On a selected row a dimmed name or a status word under 4.5:1 is drawn in TEXT_PRIMARY
    (`_RowDelegate._readable`: a muted name measured 2.6:1 on the amber). The hollow mark is 8 px wide with
    a 2 px outline (`_mark_width`), in a slot as wide in every row; a group row says "check" for "check match".
    Cross-section and Viewport color are dropdowns (`ui_effects.dropdown`, a combo 200 px wide, its list as wide as
    its longest entry, `activated` only). Cross-section lists Auto / Ellipse / Box / Diamond / Star while the section has
    one key (`section_whole` sets key 1); several keys or a drawn outline show their words, and "Edit in Section
    shape…" opens the editor (the row's old click). Viewport color: Hair color (none, = Reset when set here), the
    presets with swatches, Custom / mixed as a label, Custom… (the modeless colour dialog).
    Live check (t174, Houdini 22, UI 1 and 1.5, sandbox `panel_p3/live`): under Houdini's default theme the
    selected row is its amber (`SELECTED` = the theme's highlight, #755400). A stack row's unticked box was a 1.5 px outline in fieldButton
    (1.6:1 on a row, 1.19:1 on the amber): it is now Houdini's fill with a `CHECK_EDGE` outline and a ticked box
    `CHECK_FILL`, both `ensure`d to 3:1 on every row background (`theme_tokens._ROWS`), 3.5:1 measured live.
    Names first (lead 105, after the live check read "hair…k_01" at 760 px): the status column takes its widest
    words only while the longest lock / group name (`_name_need`, unfolded rows, stack rows not counted) still fits
    beside them, else what the names leave, never under the widest count (`count_width`); a status word that does not
    fit is left out whole (its tooltip lists it). A lock / group name that must be cut keeps its end ("…back_01"),
    an effect or layer its start. `status_width` no longer counts the grows icon removed in sub-step 2a (~24 px).
- v0.4 root areas ("Territory" in the code) W2 (2026-12-08, plan `docs/plans/grooming_territory.md` "W2 kết quả"; sandbox `tests/t155_territory_w2/`):
  the split is the Territory rule, on the node in `apps/houdini/grooming_territory.py` (the adapter's `split_regions` /
  `update_regions` call it). The notes above on Influence, Max reach, the mesh limit, `_shrink_given`, Overlap,
  `_LAST_SPLIT` / `SPLIT_HISTORY` describe the rule before (`config.REGION_RULE_BAKED` 3); `logic.region_owners` and
  friends stay only for older tests.
  - Visible names (the user, 2026-12-08; code names stay so saved scenes open): `territory_take` = **Exclusive** (lock
    setting, Off / On, Off default; "Where this lock overlaps others, only this lock grows"), `spread_cm` = **Root
    spread (cm)** under Advanced (default 0 = the root oval only), Color by "territory" = **Root area** (item 2). In
    the code, Take = Exclusive on, Share = off. No visible text says Territory, Take or Share
    (`tests/test_grooming_territory_panel.py` checks the Properties strings and the panel's labels).
  - No Territory layers (the user, 2026-12-08): no layer rows, no Strength, no Paint territory (lock / group menus,
    New layer menu). Cutting an area is done with density paint; where roots grow comes from the root oval and Root
    spread. The adapter refuses any edit of a bake's frozen layers (`grooming_masks._not_frozen`: add under, remove,
    move, set, stroke); `layers.layers_of` never lists a "territory" layer, so a schema-10 migrated Influence layer
    (off) stays in the data and shows nowhere. Removed with them: `territory_layer`, `pick_layer`, `paint_layer_for`,
    `lock_signatures` / `mask_changes` / record `territory_masks`, `territory_update(mask_only=)`,
    `_influence_update`, `territory_props`, the TERRITORY section.
  - Rule (`logic.territory_*`): a lock reaches its root oval plus Root spread walked along the skin (`spread_cm`,
    default 0; -1 = its whole group piece); Share by default, Take wins by d / e (inside ovals too since W4's
    follow-up); a bake's frozen skin gives e = its mask (Strength stays 1). A mesh gives no territory (the user's
    call). `REGION_RULE` 4.
  - The frozen split carries what the next edit needs, never memory: point `territory_reach` (locks reaching the prim)
    and detail `territory_inputs` (per lock `lock_key`: root, oval, group, Spread, Take, Strength, mask digest). An edit
    re-decides the prims a changed lock reaches now or reached before; a lock whose key differs only in its oval and
    that Shares (`oval_changes` -> `territory_update(oval_only=)`) re-decides only where its reach or its oval's inside
    changed: on a baked lock (reach = its whole group) Width was 24,320 prims on Helen, now 3. A named lock whose key
    is the same (a handle along the lock) changes no owner and stays out of the rule (only its owner_dist is measured
    again).
  - Bake (`bake`): schema 10's `territory_bake` runs first on the first region edit. The stored owners are NOT rewritten
    (outputs 0 / 1 byte-equal: Goat, Helen edited, Helen v01 single-threaded; Helen v01 multithreaded differs run to run
    by hairclump, as known); each lock gets its frozen skin, a hidden Territory layer + paint layer (points: the mean
    of its prims' share), and Root spread -1 ("no limit"); the per-prim owners stay as `territory_baked` /
    `territory_baked_w` and stand in for that paint layer while its values match the digest recorded in
    `territory_baked_layers` (a scalp point cannot give the prims back; a layer a build before 2026-12-08 let a brush
    reach reads as any mask). What an edit does to a baked lock: its reach is its whole group and it grows where it
    reaches and (in its oval or its frozen skin > 0), so it keeps its old skin through any shape edit and gets its new
    root area too; setting Root spread trims the old skin to that far past the root area (0: the root area only);
    Reset of Root spread inherits 0. A rule-3
    split becomes rule 4 (`differ` = prims the rule would give otherwise: Goat 0, Helen edited 28); an older one (Helen
    v01, no `region_rule`) keeps its rule and stays out of date (613 would differ): Update regions.
  - Owner order: prims not decided again keep the saved split's order (Helen edited: 4,966 prims ordered otherwise than
    the rule); it only changes `lock_owner` (Color by Lock), not the owner sets.
  - `territory_owners` works per lock (`_oval_distance_rows`, `_dist_rows`) and keeps only pairs that grow: per prim and
    lock it was 3.5 s on Helen once every lock reached the whole group. `_components_cached` keeps a group's pieces on
    the adjacency.
  - View: Color by Root area is the node's Color by item 2 (`config.COLOR_BY` "territory", `config.TERRITORY_VIEW`,
    the lead's call): `set_display(node, mode, "territory")` turns on `set_view`, which draws the skin (grey bare / lock
    colour / white shared) and the root ovals (lifted `TERRITORY_OVAL_LIFT_CM`) with `hou.SimpleDrawable` per Scene
    Viewer; every split write redraws it while the node shows it (`refresh_view`). The hair keeps its lock colours (VEX
    takes the group colour only at 1). Outputs 0 / 1 are the same in every Color by. After reopening a scene saved in
    Root area the drawables come back on the first split write or set_display.
  - After W4 (the user's calls via lead 077, 2026-12-08; plan "Sau W4"): Share ADDS, Take beats Share everywhere.
    Every Share owner of a prim keeps its full density there (frozen point `owner_div`, 1 per adding owner, read by
    `region_prims` -> density = sum d_k / div_k and by `region_cut` -> `share_w`); where a Take lock grows the Take lock
    of least d / e owns the prim alone, inside another lock's root oval too. Baked owners (`divide`, from
    `baked_layer_values`: baked value > 0) still divide among themselves by e, so an old
    scene's frozen split has no `owner_div` and opens byte-equal (Goat, Helen edited, Helen v01 checked).
    `owner_div` is written only when a prim has a non-baked owner beside others.
  - Spread 0 locks (not baked) have their roots laid on the root oval itself (the user via lead 077, 2026-12-08). The
    split writes detail `territory_oval` (lock ids), `territory_oval_frames` (11 floats a lock: root, a, b, half
    axes) and `territory_take_locks` (the Exclusive locks); `whorl_tag` puts them on the spine (`oval_only`,
    `oval_*`, `oval_ctx` = a hash of the owners and Exclusive flags of the frozen points round the oval; in the cache
    key only when on). `region_frame` (inputs: region, spine, SCALP_REGIONS, frozen) lays a grid of samples over the
    oval on the skin (`OVAL_SAMPLES_PER_ROOT` 40 a root, 400-12000), keeps those where the lock may grow (a prim it
    owns, or a rim prim whose centre is outside the oval, in its group, that no Exclusive lock holds), writes
    `oval_pts` / `oval_pw` (skin area per sample) and sets the count to density x that area (`oval_cm2`); `region_start`
    gives no start extras. `root_pick` puts every own root on the samples: Mitchell's best candidate
    (`OVAL_FILL_TRIES`), then `OVAL_LLOYD_STEPS` (12) Lloyd steps, the place = its samples' weighted centre put back on
    the skin; skinprim = the nearest region prim. Seeded by the lock id. Before (per skin prim, roots outside pulled
    in): a rim prim with its centre outside the oval got no root, the oval had holes (Helen hair_base_22: largest empty
    circle 0.22 cm) and roots piled on the rim. After: 0.13 cm (Helen, at the oval's thin tip) / 0.07 cm (Goat),
    nearest neighbour min 0.053 / 0.061 cm (was 0.035 / 0.031), 143 / 142 roots for density x area 141.
    Use the split's oval, never the network's `fp_*` footprint (~3 mm and ~10 deg off `logic.root_oval`).
    A whorl lock's extra roots (`whorl_n`) are kept for the share of the whorl's disc (`WHORL_DISK_CM`) on the oval
    (the disc's density x the oval's skin within it) and laid out with the own roots; the rest are dropped, and
    `root_place` leaves them where root_pick put them (t154 fx1): left on the sunflower round the whorl and pushed onto
    the lock's region, they piled on its edge (Helen un-baked: hair_bang_08's 57 whorl roots, 27 outside its oval, 15
    pairs at one place; 2,097 root pairs < 0.02 cm over the 62 locks, every one from whorl roots; after: 0).
    A Share lock drops its samples inside an Exclusive lock's oval (`territory_oval_frames` of the frozen split's
    `territory_take_locks`, Spread 0 ones), also on prims the rule gave it by their centre: hair_bang_07 kept 9 roots
    in hair_bang_08's Exclusive oval (cells ~0.16 cm, oval 0.24 cm deep), now 0.
    A lock under an Exclusive lock keeps roots on the part of its oval no Exclusive oval covers, count = density x
    that skin (the user, via lead 077, 2026-12-08; t154 fx2 / gui7): region_frame takes samples on prims held only by
    Exclusive locks with an oval (the per-sample oval test drops what lies in theirs; rejected whole, a drawn pair 0.3
    cm apart gave A 78 roots for 95); a lock owning no prim at all (`oval_bare` from `whorl_tag`: every prim's centre
    lies in an Exclusive oval) gets the prims within 1.5 x its oval from `region_cut`, so hairgen has skin to scatter
    on (helen_v01 hair_base_07 under hair_base_10: 0 -> 38); with no sample left (`oval_empty`, the same stroke) root_pick
    removes every strand. Root pull (`root_pull` > 0) on a Spread 0 lock: fit_root does not pull the root (it would leave
    the oval: helen_v01 at 0.85 had 1,008 roots outside and 11,205 pairs < 0.02 cm); root_pick weights its layout
    towards the oval's middle by the pull instead (`lw` = sample area x (1 + 6 x pull x (1 - r))), still inside the
    oval with no near pairs. Not moved: density layer roots
    (`hairgen_layers` scatters over the region prims, whose centres are in the oval: a root on a rim prim can stand up
    to half a prim past it; read from the code, not measured). Baked locks (Root spread -1) and Spread > 0 keep the per-prim path; old scenes have no
    `territory_oval` and open byte-equal.
  - Check: `tests/houdini/grooming/accept_territory.py` (accept_v03 step `territory`), pytest
    `tests/test_grooming_territory*.py`.
  - W4 GUI check (plan "W4 kết quả", sandbox `tests/t154_territory_w4/`): every name the panel asks through `_call(name)`
    must be exported by the adapter (a name only in `grooming_masks` made the panel say "update the suite"; a test reads
    the names now).
- v0.3.x Measured (the user's split 2026-12-08: making / drawing locks is v0.3.x, sim / export / publish v0.4; plan
  `docs/plans/grooming_v0_3.md` "v0.3.x Measured"; ported by 083 from v0.4 W1, branch `claude/grooming-v03x-measured`):
  - A lock of the mesh may hold `measured` (`model.Measured`, schema 11; 10 is Territory): its card measured once
    (stations, width, depth, twist, 32-ray outline, centre, root gap), and it then grows from that record, never from
    its modelled piece (`inject_measured`, piece -1, its piece in `mesh_piece`). An unmeasured lock writes no key.
    The first Measure adds prim `measured`, point meas_cx / meas_cy and, with rails, `rail_d` / `rail_n` to every
    spine, 0 / empty off the measured locks; a lock's hair key and automatic roots' key hold them only when it has a
    record (t200 OL21, as `take_ex`), so the first Measure regrows the locks it measured, not all (t199: Helen 2.44 ->
    1.19 s, Goat 3.69 -> 0.53 s simulated). The loop reads a missing record as none: no step tests their existence,
    `rail_d` only under rail_n > 0, and the section box moves by meas_c* (0: the same float32 bits but for a box of
    size exactly 0). Pytest `tests/test_grooming_first_edit_keys.py`. The made mesh keeps its rule (all locks rebuilt on
    the first Measure): its VEX divides by the box, where a signed zero can matter.
  - Only the artist measures (the user's pick, "Chi khi bam"): the lock menu's Measure from the mesh / Measure again
    from the mesh, on the lock or the picked locks, one undo step (`measure_locks`, `measure_again`; Measure again asks
    once when it drops Section edits, the controller's `_measure_armed`). Detect never measures, so a scene stays byte
    for byte as it was until someone measures.
  - Pointed tips: the record runs on past the spine's end to the card's own vertex (`logic.measured_tip(vertices=)`,
    the piece's points from `dist_from_root`: nearest the last station, farthest past it along its tangent; never the
    farthest from the root, a side corner on hooked cards), and `fx_clump_tip` (`build_hda.VEX_CLUMP_TIP`, after the
    three clump levels, measured locks only) blends strands back to their pre-clump place over the last
    `config.MEASURED_TIP_UNCLUMP`: Hair Clump to the end spread the ends 1-2 cm.
  - Sliced tip (t164, 2026-12-09, the user via 077: "the original mesh is already pointed, but Measure does not see
    it"; `logic.measured_sliced`, `card_slices`, `cut_outline`, `adapter._piece_edges`): over the last
    `MEASURED_SLICE_SHARE` (0.4) of the record each station's width / depth / outline is the card's own cut by the
    station's plane (nearest-station cuts only), blended in over `MEASURED_SLICE_BLEND`. Cause: a station took every
    sample within half a spacing (~1.5 cm on Helen's 77 cm locks), so the last spine stations read the card's wide part
    (1.5-2.2 x; hair_back_11 3.10 cm where its card is 1.45). Stations are never added or moved (the HDA reads a spine
    by point index, the outline by arc: uneven stations put sections elsewhere; tail corners p95 39 -> 62-125 deg).
    KNOWN, the trade-off (sandbox `tests/t164_tip/`, sheets there): hair width at u 0.98 meets the card (hair_back_08
    1.74 -> 0.96 cm, card 1.01), but where a card narrows at a shoulder the strands follow it inward in one or two
    stations: tail corner p95 on Helen 38.7 -> 47.8 deg, strands over 60 deg 90 -> 2,159 (hair_back_08 35 -> 101,
    hair_back_11 40 -> 106). A cap on the width's change per station is the option left to decide. The Goat's tails are
    bad before this (p95 125 -> 152): run-on locks whose spine ends far from the card's point (hair_neck_19,
    hair_top_40 4.2 cm gap, hair_top_03); that is the spine's step, not the slicing.
  - The width axis without steps (2026-12-17, the user: hair_base_06's mesh had a step across it two thirds down; sandbox
    `tests/t157_section_axis/`, `numbers.txt`, pictures, `py/`). Two causes in `logic.loop_record`, both only there
    (Samples' axis goes through `spine_smooth`'s flatness-weighted blur):
    (1) A near round loop (`round_section`) kept the angle before it and the next flat one took its own at once. Now
    `carried_angle`: round loops turn evenly between their flat neighbours, then a turn faster than
    `MEASURED_AXIS_SHEAR` (0.5, the section edge's sideways run per unit of length) is spread by the mean of its two
    Lipschitz envelopes; a slower one (a card that really twists) is left to the bit. The axis is only the frame width,
    depth, outline and rails are read in, so a turned frame holds the same shape.
    (2) Station 1: loops modelled 0.01-0.04 cm apart at a root cap; the step from centre to centre points anywhere, and
    the section was read across it (hair_back_17's 2.1 cm root loop 0.26 cm wide, a flared root in Mesh). Now
    `chain_tangents`: a neighbour at least `MEASURED_CHAIN_REACH` of a station step away, by straight distance (by arc
    the zigzag itself counted). Leaving out loops that lean on that bad direction was tried: hair_back_03 33 -> 47 deg.
    Steps over 15 deg: Helen 12 locks -> 4, Goat 23 -> 6. hair_base_06 35 -> 14, hair_back_17 / 07 77 -> 3, hair_back_20 /
    04 54 -> 38 and 40 (the card's flat side really changes there: a smaller shear leaves the card), hair_base_08 30 and
    hair_base_09 16 unchanged (their 0.8 cm wide tips turn so). Distance to the card the same on Helen (mesh p95 0.284 cm both),
    Goat 0.552 -> 0.547; Goat strands over 60 deg 16,995 -> 9,660, thirteen locks to 0. More cards pass `rail_turn`:
    Helen 46 -> 47 on rails (hair_back_04: its hair now follows the card's edges, its mesh tip is as uneven as
    hair_back_08's; its mirror hair_back_20 stays at 56 deg, off rails), Goat 34 -> 40.
    A record already on a node is not changed: Measure again.
  - Measure by edge loops (t165, 2026-12-09, the user: "để 2 cách, mặc định đọc theo loop"; sandbox
    `tests/t165_loops/`): two methods, Settings > "Measure locks by" Edge loops (default) / Samples (panel prefs
    `measure_method`, no undo step; `controller.measure_method` passes it to `measure_locks` / `measure_again`).
    Loop (`logic.card_rings`, `loop_record`): a card of quads only, manifold, whose one family of closed loops runs
    along it as a chain (at least `MEASURED_LOOP_MIN` loops, across the lock, never turning back, covering
    `MEASURED_LOOP_COVER` of its faces; the family that travels farthest for its loops' size); each loop is a section
    (centre, width axis carried along, width / depth, 32-ray outline, box centre), the spine runs root cap's middle ->
    loop centres -> tip, and the stations are re-spaced evenly by arc (the HDA reads the spine by index, the outline by
    arc). Any other card falls back to Samples, per lock, with the reason in the record (`Measured.method` "loop" /
    "sample", `note`; Properties "Measured by", the result line "58 by edge loops, 3 by samples (hair_bang_18: it has
    triangles)"). Samples is the method before (bands, 4,000 samples, sliced tip), unchanged. Old records have no
    `method`: they read "Samples", write no key, keep their bytes and digest (`model._record_fields`); an unknown
    method is `NewerRecord`. Clean cards: Helen 60 / 61, the Goat 64 / 68.
    The tip (`logic.tip_keep`): the record runs on to as far as the tip cap reaches, its width narrowing at most
    `MEASURED_LOOP_TIP_SLOPE` (0.5 a side per unit of length), and leaves the axis toward the cap's far half as much
    as it narrows. A tip down to the vertex on blunt back cards (hair_back_11 5 cm wide, its rounded cap 0.9 cm long)
    bent their strands: 1,295 over 60 deg against Samples' 426; the far half's middle as the tip on a lopsided cap: 822.
    Numbers (ca15665 Samples -> Loop, Measure again on every mesh lock): Helen strands over 60 deg in their last 30 %
    2,159 -> 134, tail corner p95 47.8 -> 43.8 deg, max 172 -> 66; bang_05 34 -> 0, bang_04 21 -> 0, bang_07 7 -> 0.
    Round 2 (the user's drawing of hair_back_08, 2026-12-09: the lock's shape is its lengthwise edges, the rails):
    past the last loop the path runs through the middle of the card's cut by planes every half station (`CardCutter`:
    the rails not yet ended on the end edge), each node's section those rails, down to the last rail's end, the
    vertex; over the last `MEASURED_LOOP_CUT_SHARE` (0.4) a station whose loops lean `MEASURED_LOOP_CUT_LEAN` (15 deg)
    or more takes its section from the cut along the loops' own width axis (`_cut_sections`), unless it is
    `MEASURED_LOOP_CUT_WIDER` (1.15) wider than the loops. Rails of hair_back_08 / 11 run root to tip and end over
    9.5 / 4.8 cm (t165 `sheets_rails/`). Tried and dropped: the spine moved to the cuts' centres along the whole tip
    share (folded hooked locks, Goat neck_17-21), a tip node on the vertex after the loops' last centre (back_11 50 deg
    at the last station), a sideways reach factor (a heuristic, not the rails). after12: Helen over 60 deg 2,390
    (Samples 2,159, round 1 134), back_08 31 (reaches its vertex, 0.03-0.08 cm), back_11 842, fringe 0; Goat 87,367
    (Samples 257,912, round 1 27,608; hair_top_10 / 11, hair_neck_19 / 20 worse than round 1). OPEN for the user.
    The Goat 257,912 -> 27,608, p95 152 -> 65. Measure takes 8.3 s on Helen (Samples 7.5), 4.3 s on the Goat.
    KNOWN, the trade-off: a blunt card's hair ends short of the card's vertex (hair_back_08 / 11 ends 1-3.6 cm off,
    hair at u 0.98 wider than the card: back_08 5.25 cm against 2.87); fringe ends 0.03-0.06 cm off (Samples 0.01-0.02).
    hair_base_08 0 -> 134 over 60 deg: its card narrows 2.6 -> 0.8 cm between u 0.90 and 0.95, which Loop follows
    more closely. Checks: pytest `tests/test_grooming_measure_loops.py`; sandbox `t165_loops/` (`py/hair.py`,
    `py/compare.py`, `py/byteq.py`, sheets in `sheets_helen/`).
    Round 3, strands on the rails (lead 105 after the user's "Làm vào HDA", 2026-12-09; schema 12): a Loop record keeps
    the card's rails (`logic.card_rails`: one a first-loop point, on loop by loop, past the last loop straight on while
    `dist` grows and the run turns under `MEASURED_RAIL_TURN` 60 deg) as `Measured.rails` (`logic.rail_record`: 32
    places a rail, 24 over the loops and 8 along its run in the cap, each (u, a, b) = place on the spine and offsets
    along the width axis and cross(record tangent, axis), so Edit points, tilt and width / depth carry them; two
    chains, top and bottom, and each rail's share across the width). The adapter puts it on the spine as `rail_d` /
    `rail_n` only while some record has rails. In the HDA `fit_root` joins a rail lock's strand on its rails,
    `fit_to_lock` leaves it, `strand_smooth` lays it out (`VEX_RAIL_FN` `rail_place`: s spreads the strand evenly
    between the narrowest and widest rail offset, t between the bottom and the top chain there, so the card's volume
    is filled as a section fills it; the two rails of each chain it lies between are picked ONCE, at the middle of the
    loops, and kept along the strand; past the last loop its path is relaxed where rails that ended on the slanted
    end stand while their neighbours run on, its end kept on the end edge) re-spaced by its own length, and
    `fx_section` leaves it while every Section key is the measured card (`fx_sec`'s
    4th number). Rails read their frame no nearer the root than the end of Root to skin's bend (`rail_ready`: the
    bent tangent turned the minor axis, reversed on the Goat's first 6 stations). Each place's u follows the spine
    (`MEASURED_RAIL_TRACK`: the nearest of all jumped between two bends of a hooked lock). A card whose rail strands
    would turn over `MEASURED_RAIL_STRAND_TURN` 45 deg (`logic.rail_turn`, 9 x 5 strands on the rails as the HDA
    rebuilds them, laid by each chain's share as rails8 did: a proxy, not today's `rail_place`; the same model on
    today's placement let more Goat cards on rails and gave 38,070 against 35,226: hair_neck_16 0 -> 776, neck_17,
    top_18, top_21 +600 to +1,050) keeps no rails and takes round 1's path (`loop_record` without faces,
    `MEASURED_LOOP_TIP_SLOPE` back to round 1's 0.5: round 2's 0.84 turned the Goat's hair_neck_20 0 -> 433); round
    2's cut tip is used only under rails. Not on rails: flipped locks, Sample records, a lock with a Section key that
    is not the measured card. Tried and dropped, after 105's look at rails8 (strands on the shell, fingers at the
    tip): the share along each chain (rails crowd where the rim rounds: strands bunched there, the flat faces bare,
    and t pushed to the chains past the last loop made the fingers); a pick by width offset made again at each place
    (rails' offsets cross on the rim and the slanted end: the pick jumped, Helen 216 -> 439, hair_back_05 13 -> 254).
    A sheet drawing the card's wire over the hair shows hair INSIDE the card as hollow: judge fill without the wire
    (`NOMESH=1 sh sheets.sh`, `sheets_r8h/`). Numbers (`out/hair_*_rails10.json`, over 60 deg in the last 30 %):
    Helen 134 = round 1 (rails8 216, round 2 2,390), hair_back_08 / 05, bang_05 / 04 / 07 0; the Goat 35,226 (round 1
    27,608, round 2 87,367), every lock within a few strands of round 1 but two. OPEN: hair_top_12 1,679 -> 8,455 and
    hair_top_34 13 -> 836 on rails. What does NOT tell them apart from Helen's good cards (t165 `out/*_helen_edited.txt`
    / `*_goat_try.txt`): the gate's model turn (top_12 42.0 deg, back_08 42.5), rails crossing across the width,
    their spin round the spine, a rail's own corners, rails stopped at the last loop, u running back along a rail, the
    record's rebuild error (0.8 % of the length), rails leaving the spine's direction; Root to skin's frame
    (`rail_ready` off: the same 773 strands). top_12's bent strands turn 46-71 deg where they leave the root for the
    rails and 44-57 deg at ~0.8 of their length (`stage_dbg2.py`). neck_19's strays: no rails, round 1's path, as
    before. Sheets `t165_loops/sheets_r8/`, `sheets_r8h/` (hair only), `sheets_r8g/`. Byte-equal against 14e9248
    (`run_byteq4.sh`): Helen unmeasured, a round 2 Loop scene and a Sample scene keep their groom_data text, records,
    strand counts and ids; P equal, or off at 62-186 of ~3.5 M points by at most 2.5e-5 (the loop's run-to-run noise).
  - The Goat is out of the done criteria (the user, 2026-12-09): its hair cards are not clean, so its numbers above
    (top_12 / 34, neck_19) are not followed; Helen is the reference for rails.
  - OPEN (2026-12-09): Helen's mirrored twins hair_back_20 / back_12 and back_04 / back_02 swap which one gets rails
    from one Measure to the next (the rail_turn gate sits on its edge for them); Helen's count over 60 deg stays 134
    either way.
  - Density on rail locks (the user, 2026-12-09: "bh cứ tăng tạm bằng tay thôi"): a lock on rails fills its card's
    whole outline, so where the card widens it is sparser than round 1 (hair_back_20 at mid: 37 % of round 1's
    density). No automatic count: counting from the rails' widest spread changes nothing (on rail locks the rails'
    spread is the record's width x depth, ratio 0.97-1.11), and the pre-note-49 section floor on rail locks added
    +15 % strands on Helen, +73 % on the Goat, raised the wrong locks and reached ~75 % of the need. For now the
    artist raises the lock's Density by hand; the older sparseness of widening locks is for the planned Multiply
    "Fill" effect. Hand-raised Helen for 107's shading test: t165 `work/helen_density_hand.hiplc`,
    `out/helen_density_hand.json` (20 locks, Density 191-1846, each at ~the median strands per area at its widest
    section; `py/hand_density.py`).
  - Not ported (v0.4): a lock's `motion`, the rig record `rig`, `rig_pending`, the bone helpers, the rig mesh.
  - Checks: pytest `tests/test_grooming_measured_model.py`, `test_grooming_w1_measured.py`, the Measure items in
    `test_grooming_t147_menus.py`; sandbox `tests/t156_w1tips/` (tip numbers, `scripts/tipwidth.py`) and
    `tests/t157_measured_v03x/` (byte-equal without Measure).
- Speed round t160 (077's speed round, 2026-12-08, branch `claude/grooming-v03x-measured`; sandbox `tests/t160_speed2/`):
  - Point array attributes in bulk: hou has no bulk setter for array attributes. `grooming_adapter.set_point_arrays(geo,
    {name: lists}, points=)` writes every list of a call as flat detail arrays + offsets and one detail VEX snippet run
    by the `attribvop` verb (`setpointattrib` with a slice per row), then merges the result back (`geo.clear()` +
    `merge`: earlier `hou.Point` objects of that geometry are stale after it). `_write_full` / `_write_local` / `bake`
    / `_carry_bake` use it: Helen's Update regions write 0.80 -> 0.53 s, `update()` 1.25 -> 0.77 s.
    `logic.territory_reach_lists` is numpy (argsort by prim, bincount).
  - Root frame from the root segment (item 2): `spine_edit` writes prim `root_tan` / `root_axis`, the frame at the
    spine's first point after the edit (measured where the first two points did not move; else the tangent turned by
    the root segment's move, the axis by the same turn), and `VEX_ROOT_OVAL` / `_root_frame` read them. Before, the
    frame came from the whole cooked spine, so a middle or tip handle turned the root oval ~0.1 deg and re-split the lock
    (Goat lock 63). A non-root handle now leaves the lock's Root area key, its owners, reach, weights and divisors as
    they were; only its `owner_dist` (its carried mesh's distance to the skin) is measured again. Check:
    `accept_territory_handles.py` (accept_v03 step `territory`: `terr_handles_nonroot_keep_split`).
  - Local split of a lock that grows on a mask (item 4): `logic.territory_update(before=)` takes per changed lock its
    (root, oval, Take, Strength) before (`grooming_territory.inputs_before`, read back from the stored keys; a lock whose
    group or mask changed is left out and splits as any change). A prim's owners depend only on the locks that GROW
    there (`territory_owners` rule 1), so only the prims where such a lock grew before or grows now, or whose reach
    changed, are decided again. A baked lock (Spread no limit) reaches its whole group; its root handle or Exclusive
    decided all 24,320 Helen prims, now ~2,400. Equal to the full split in every point array (pytest
    `test_local_update_with_inputs_before_equals_full_on_baked_locks`, 60 random edits; hython `terr_handles_local_is_full`
    on Helen: root handle, Exclusive, Root spread 1 cm, 0 values differ). Goat Exclusive 4.14 -> 0.79 s, Helen root handle
    (overlap off) 1.08 -> 0.49 s.
  - Drag preview (item 1): nothing is written or cooked while a handle (viewer state) or a Width / Depth field (panel)
    is dragged. `tools/fx/grooming/carry.py` (pure) binds 48 of the lock's cached strands (`carry.PREVIEW_STRANDS`) and
    its made outline to its spine once (a share along it, an offset in its frame); each tick places them on the new
    spine (the frame turned by the tangent's shortest turn, as `spine_edit`) or scales them across (Width / Depth).
    `apps/houdini/grooming_carry.py` draws it: `DragPreview` (topology built once, a tick copies it and sets P from one
    buffer) for the state's `d_carry_lines` / `d_carry_faces`, `panel_preview` (SimpleDrawables, `adapter.drag_carry`)
    for the panel's `controller.CARRY_KEYS`. Strands come from the LockCache (`latest` of hair / hair_preview / drag),
    never cooked for it; a lock with none shows spine and outline. Headless: bind 70-100 ms once, a tick 1.2-1.4 ms; the
    carried spine is the real result's (0 cm). The old geometry of the lock stays drawn under the preview until release.
    `controller.SPLIT_ONLY_KEYS` (Root spread, Exclusive) write nothing while dragged: nothing shows until the split.
    Strands of an older shape (t172, the user's hair_bang_01 in Mesh display): a lock edited in Mesh / Guides display
    cooks no hair, so the cache's newest strands are from before the edit; bound to the new spine by their nearest
    place they came out as a kinked bundle off the carried outline (8 cm edit: 3.3 cm out of a 1.2 x 0.43 cm outline).
    `grooming_carry.bound_strands` takes the newest held state that `carry.fits` (75 % of its points within the
    outline's half-size across, `FIT_SHARE` / `FIT_ACROSS`), else none: spine and outline only. Measured on Helen's
    34 hair-cooked locks: own strands 0.40-0.79, never refused; hair_bang_01 before an edit of 0.5 / 1 / 2 / 3 / 8 cm
    0.59 / 0.74 / 1.23 / 1.70 / 2.77 (refused from 2 cm). The carry itself was right: a 6 cm bend in Hair display
    puts the carried strands within 0.21 cm (p90) of the real regrown ones.
    The preview draws what the lock's display shows (t175, the user moving hair_bang_01 in Mesh display: "the guide
    preview still shows, and it does not match the mesh preview"): strands only in Hair / Hair preview
    (`carry.shows_strands`, the lock's mode by `carry.lock_mode` = its Display, its group's, else the node's, through
    `adapter.display_modes`); Mesh and Guide display draw the spine and the carried outline. `fits` was not enough:
    it judges against the outline's widest half-size over the whole lock, so a lock's older strands a width off its
    thin tip still fit (live t175 scene: every lock passed, hair_bang_01's 8 held states at 0.79-0.91). Check: hython
    `sandbox/.../t176_mesh_drag_preview/check_mesh_drag_preview.py` (Helen, hair_bang_01: 24 strands in Hair and Hair
    preview, 0 in Mesh and Guide with the cache still holding them).
    The state's live ticks (mesh view, Live hair) run inside `adapter.live_writes()`: `write_data` stores the data and
    splits nothing (Helen root handle tick 0.26 -> 0.055 s, Goat 0.54 -> 0.14 s); the release writes once and splits.
    Found on the way: in 611a75d a live tick on an older scene baked the split, and the release put back the unbaked
    data over the baked regions, so the release's bake failed ("An attribute with this name already exists"). A tick
    no longer splits, so that cannot happen.
  - A drag carries the lock's OWN hair (t232, the user 2026-12-16 "thử A đi"; replaces the 48 yellow strands and the outline
    wherever hair is shown; Mesh / Guides display and a shot's deformed hair keep them):
    - `grooming_carry.shown_hair` takes the strands on screen from `hair_in_use` with their look (picked locks are real
      strands there, others inside packed prims); `carry.Affines` binds them (one 4x3 map a spine point, a point blended
      between its segment's two); a tick is one buffer of P. A held root (`hold=`) lets go over `ROOT_HOLD` 0.2.
    - The old hair is left out by the hidden view parm `carry_ids` (`adapter.set_carried`, undo off, in
      `_KEY_SKIP_PARMS`, reset on load): `cook_hair_packed` embeds an empty geometry, nothing is grown, output 1 is the
      same. Order, so nothing flashes: ours drawn, then theirs out; at the release the write cooks with the parm still
      set, `show_again`, then ours goes (`self.releasing` keeps it through the write's own redraws; the panel ends the
      carry after `_edit`).
    - Over `carry.hair_budget` points (250,000 up to 5 locks: one full Helen lock keeps every strand, no density jump;
      150,000 above): 1 in N of every dragged lock, only those bound; a strand standing for N is drawn sqrt(N) wider,
      2 x at most (`width_gain`). GUI (t234, second run; tick + draw + one readback, ms): hair_back_01 with every strand
      10.3 + 1.6 + 3.3, 1 in 2 5.7 + 1.3 + 3.1, hair_bang_02 2.8 + 1.1 + 3.3, 20 locks (1 in 27) 26 + 2.7 + 5.5. Press to
      the first picture 56-192. The bind runs on threads (`side_by_side`) and with Shade off takes each lock's strands
      from the cache (`coloured_hair`).
    - A hidden lock that was drawn as strands leaves one strand with all its points on its root (`_stand_in`): without
      any open curve output 0 lost `gl_shadeopencurves`, `width` and more, and the viewport drew the packed locks round it
      far fainter during the drag (t235, MONO Grooming workspace). Output 0 must keep the same attributes and prim types.
    - X on with Shade off hides the old hair too (left under the carried one it covered it, t234). The whole groom is one
      geometry there (a merge of 0.35 s), kept frozen whatever is picked (`_whole_strands`, 2026-12-16): a merge of one
      frozen geometry shares its data (1 ms), so a pick with X on takes ~30 ms instead of ~415. A drag folds its locks'
      range on one point and its release writes the new strands over it, both by VEX on that range (`_wrangle_range`,
      6 ms; through Python's P they took 85). An edit that gives the picked locks other points
      (width, density, a longer shape) keeps the other locks merged once without them while X is on (`_strands_apart`,
      ~0.5 s the first time, then 0.15); elsewhere the lock is cut out and added again at the end (2026-12-17, 0.15-0.3 s;
      cut by POINTS: blast by the same primitives took 0.5 s), so the strands' order in output 0 is not the locks' order:
      the record's own order is (`_MERGE_LAYOUT`).
      With X off the merge is kept too (the user, 2026-12-17: "Dùng thêm RAM"), so clearing a pick does not merge
      61 locks again; it is dropped when it could not be written over any more (`_whole_usable`), with Shade on, and when
      the node is deleted or the scene closed (`_watch_whole`: the cache alone looks for deleted nodes only when another
      node cooks). One state a node, ~0.35-0.4 GB on Helen.
      Check: `accept_pick.py` (the old and the new cook in one process, the same bytes per lock in 101 states).
    - What a pick must not do (159's measures): `auto_sides` reads the guides in bulk (81 -> 2 ms), a click on hair
      fills Properties once (`_follow_picks(show=)`). From the action's end to the picture is the viewport's, 220-490 ms
      in the GUI, not split yet.
    - One look through press, drag and release: in Edit a lock shown as hair has no yellow tint (`as_hair`; its
      handles and spine mark it). The tint covered the hair and the spine line at rest and was gone in the drag, so the
      lock turned from pale yellow to blue and back. Select, Mesh and Guides keep it. The "X-ray of the edited locks"
      wire (its own setting) is still left out during the drag.
    - Release: the parm is cleared between the write and its cook, so one cook brings the new hair; the time is main's
      (hair_back_01 1.35-1.9 s headless both, the lock's hair regrown).
    - A test's Qt timer fires in the middle of a cook: `shown_hair` then gives None and `node.cook()` raises "Error while
      cooking" (t234's first run). Step a GUI script from `hdefereval.executeDeferred`.
    - Tilt, width and depth read between the handles as the network does (`section_move`); a measured lock's tip opens by
      tip_profile's rule (`Affines.tip_open`).
    - Against the release: a tip moved 3 cm lies within 0.02 cm; a section's size within 0.1 cm; bending or moving the
      whole lock up to 1.6 cm off at the middle's centre (the strands are dealt again there); KNOWN LIMIT, accepted as a preview: a root
      moved 1 cm is 0.5-1.2 cm off at the root (the skin is split again there); a gathered tip opened x2 shows 0.8 of the 1.7 cm it gets (Clump lets go at the release).
    - Live hair on: no carried hair, the real one is regrown live. Check: hython
      `tests/houdini/grooming/accept_drag_hair.py <suite> <scene> <out>`; draw and look: `drag_hair_gui.py` (GUI).
  - Left (measured, not built): Goat pays ~0.33 s per update whatever it decides (`parts` 0.18 s of which `masks`
    0.15 s: 76 baked layers read and checked against their digest every update; `write` 0.08 s); caching the masks per
    split state is the next lever for P10 on Goat. Goat's Update regions (full) is 3.1 s, 2.1 s of it the write of
    95,456 points' reach lists (a baked scene lists every lock of a group at each prim).
  - Overlap on, a Spread 0 Share lock's edit (077's addition, the user: "even with full hair, overlap on needs no
    region at all"). Traced what such a lock's cook reads from the split: `whorl_tag` its oval frame
    (`territory_oval_frames`: root on the skin, a, b, sa, sb, Python float64 from `parts`), `oval_bare`, and `oval_ctx`
    (a hash of the owners round its oval, in its cache key); `region_cut` its prims (`lock_owners`) and `share_w`
    (`owner_div`); `region_frame` per oval sample whether it owns the prim, the rim prims' Exclusive owners and the
    Exclusive ovals; `whorl_tag` the whorls (`logic.whorls` over every root). Its own skin and frame come from the
    split, so the split still runs for its root handle: a live VEX frame would not be byte-equal (float32 against
    `parts`' float64), and the local split costs 0.05 s on Helen. What cost the time was the neighbours: `oval_ctx`
    hashed every owner round a lock's oval, so a Share lock moving over it changed its key and it cooked again,
    though Share adds and its hair is the same (`region_cut`'s `share_w` reads `owner_div`, 1 either way;
    `region_frame` reads only whether the lock owns a prim and its Exclusive owners). `oval_ctx` now hashes per prim
    only "this lock owns it" and its Exclusive owners. Measured, single thread, every lock Share Spread 0: Helen
    hair_back_01's root handle cooked 9 locks (4.6-4.9 s), now 1 (0.7 s); Goat hair_neck_05 4 locks (1.1 s), now 1
    (0.66 s); a lock in a whorl still cooks the whorl's locks (their centre moves with it). Every lock's strands after
    the moves are byte for byte a fresh cook and the 611a75d / d15254a build's (Helen 62, Goat 76 locks). Check:
    `accept_territory_share.py` (accept_v03 step `territory`: `terr_share_root_cooks_one`, `terr_share_cached_is_fresh`).
    Not skipped: `update_regions` itself (0.05 s Helen, 0.13 s Goat), the whorl's locks.
  - Parallel lock cooking (out of this round's scope; what was found): the per-lock loop is already a compiled block
    with For-Each `multithread` (W3), so locks that miss the cache cook side by side. A one-lock edit gains nothing from
    it: after this round Helen's mid handle is 0.24 s with 0.08 s of node cook (`lock_keys` 24 ms, `drawn_locks` 9,
    `fx_stack` 8, `assign_locks` 8, `region_mesh` 6) and 0.09 s of split (owner_dist), the rest Python and the panel; a
    root handle adds the loop (`loop_compile_end` 87 ms for the lock and the neighbours whose skin changed). What is left
    to parallelise is serial Python outside the loop (`lock_keys`, the split), not lock cooking.
- Mesh display cooks (t163, the user's test 2026-12-09 on 053988b: "with Mesh display on, it still cooks something", and
  a handle drag stutters there where Hair display is smooth; sandbox `tests/t163_mesh_cook/`, hython + perfMon, the
  panel's path):
  - The viewport's merge `display_fast` read the packed hair whatever the display, so every edit in Mesh display cooked
    `hair_packed`, `lock_keys` (20-90 ms on Helen), `PREVIEW`, `SCALP_REGIONS` and the per-lock loop with no hair to
    draw. `hair_in_use` (a switch on `display_modes`' `any_hair`: a shown lock drawn as hair or preview) takes the hair
    branch out, as `mesh_in_use` / `guide_in_use` do for theirs. The panel's Properties (`geo_stats`, after each edit)
    read `lock_keys` too: it answers nothing while `hair_in_use` is off. Check: accept_v03 step `mesh_display`
    (`accept_mesh_display.py`, Helen and Goat: a handle, Width, density, Exclusive, a lock picked cook no hair-branch
    node; the made mesh follows the shape edits; Hair display draws the hair again).
  - A handle drag in Mesh display wrote and cooked the groom every LIVE_MESH_S on top of the carried preview (B7' item
    14's live mesh, ~0.1-0.16 s a tick on Helen, the made mesh of every lock in it): it now draws the carried preview
    only (the made outline and spine follow the drag) and writes once at release, as in Hair display. Houdini's T / R /
    E handle binds the carried preview too. Live hair still asks for the live write; a Section drag (no carried
    preview) keeps it.
  - Still cooking on every edit in Mesh display: `made_mesh` (~65 ms on Helen), which makes every lock's mesh in one
    detail wrangle, density and other edits that change no mesh included. Not changed here.
- t168, hair_bang_07's roots (lead 105 after the user's report, 2026-12-09; sandbox `tests/t168_bang07/`):
  - Measure fan: a rail lock's strand (`rail_n` > 0, not flipped) kept hairgen's scatter point as its root.
    `fit_to_lock` returned before writing any point and `strand_smooth`'s rail branch took `R[0]` from point 0, so the
    root `fit_root` had moved (start roots, far roots, `root_at`) never reached the strand: roots under floating mesh
    fanned back across the skin. Now `fit_to_lock` writes `fit_root` on point 0 of a rail strand and `strand_smooth`
    starts the rail path from `root`. The user's scene: joins past 0.25 of the lock 1,783 -> 104, root corners over
    60 deg 8,182 -> 2,359, tips over 60 deg 106 -> 80, strand count the same; Helen (`t165_loops/py/hair.py`) over
    60 deg 134 -> 132; a groom without rails byte-equal. Check: `tests/test_grooming_rail_roots.py`.
  - Exclusive on stacked locks (`config.TERRITORY_STACKED`): Take gave each prim to the lock with least d / e, so two
    locks of one group whose root lies inside the other's oval (fringe layers) cut each other's oval in two, and a
    width edit moved that cut: the roots split. Now a Take lock also keeps the prims of its own oval (d <= 1) that a
    stacked partner won (`logic._stacked_takes`: same group, either root inside the other's oval); side-by-side locks
    are split as before. On such a prim `owner_div` is the owner count (`TERRITORY_STACKED_DIVIDE`; False adds, +5 %
    strands), and `region_frame` divides its oval samples by it. The live scene: locks owning under half of their
    oval 38 -> 1, oval roots with no skin 529 -> 4, strands 102,360 -> 102,563, bang_07 17 / 17 of its oval.
    Check: `tests/test_grooming_territory.py` (t168 tests), accept_v03 step `territory`.
  - Seen, not changed: `region_join`'s measured branch takes the card as a round tube of radius width / 2, so a wide
    flat card counts skin up to ~3 cm away as under it (bang_07, Spread no limit: 54 prims). A width x thickness box
    was tried: strands -6 %, hair_base_08 over 60 deg 132 -> 188; dropped.
  - The stacked rule above is its own commit (ca63f12), on hold (the lead, 2026-12-09: the user is redesigning overlap
    as per-lock modes): revert it to drop it.
  - Max reach (`max_reach_cm`) is hidden (`controller.HIDDEN_SETTINGS`): the Territory rule never reads it. Stored values
    stay. A new drawn lock copies its neighbour's Exclusive and Root spread (`logic.NEIGHBOUR_SETTINGS`), never a
    negative Root spread (a bake's mark).
  - Exclusive keeps every root of the other locks of its group out of its root oval, whatever their Root spread (the
    lead for the user, 2026-12-09). Before, a Share lock with Root spread > 0 put roots inside (helen_edited,
    hair_bang_07 Exclusive, the rest of its group Share at 1 cm: 2,363 roots of 18 locks): the split takes the Exclusive
    lock's skin prims by their centre, but such a lock is not laid on its oval samples (`oval_only`): hairgen scattered
    on its edge prims partly inside the oval and `root_pick` laid start / far roots on the whole skin. Now the split
    writes every Exclusive lock's root oval (detail `territory_take_frames`, with `territory_take_locks`; any Root
    spread), `whorl_tag` gives each lock that is not Exclusive those of its group (prim array `take_ex`, in the key
    only when not empty), and the loop's `take_keep` (after `roots_out`, before `root_spread`) drops every root whose
    `root_at` lies in one (the rule's oval test, depth through the skin included): scattered, start, far, whorl and
    layer roots alike, so the lock's count follows the skin it keeps. After: 0 roots. A groom without Exclusive locks
    is byte-equal (helen_edited, helen_density_hand, single thread). Check: `tests/test_grooming_take_keep.py` (the VEX
    oval = `logic.oval_distance`), sandbox `t168_bang07/scripts/intrude2.py`.
- Quick shade (t166, layout C, the user's picks 2026-12-09; sandbox `tests/t166_shading/`, `NOTES.md` there):
  XGen / Ornatrix style viewport hair, not Karma's look (the Karma look test is dropped for now).
  - What the Houdini 22 viewport does (measured in the GUI, t166): it is Vulkan only, with no GLSL. A MaterialX
    surface (`mtlxstandard_surface`) shades meshes in the SOP viewport but NOT curves. A classic
    `principledshader::2.0` does shade curves: base colour white x the point Cd (`basecolor_usePointColor`), and
    `rough` / `reflect` / `metallic` give a live highlight that follows the camera with no recook.
  - It reads no per-strand roughness: a prim `rough` attribute and a `material_override` on curves changed no pixel.
    So the random roughness is `config.SHADE_MATERIALS` (5) materials in the HDA's `hair_mats` matnet: stepped
    roughness (`build_hda.shade_rough_expr`), clamped at a floor, and a random `shop_materialpath` per strand.
  - Packed prims draw neither ribbons nor `width`. While Shade is on, `cook_hair_packed` draws every lock as strands
    (the user: "cho mọi lock"), except the locks out of focus, which keep what others_mode gives them. The detail
    `gl_shadeopencurves` 1 draws the strands as ribbons at their real `width` (x1, the user's pick).
  - Network (display regions only): `hair_shade` after `hair_packed_color`, and `hair_shade_deformed` after
    `hair_color_deformed` (`_shade_branch`). Each runs a point wrangle `VEX_SHADE_COLOR`: the hair colour, root
    darkness over the root length, tip lightness, random per strand id, and the lock colour mixed in by
    `shade_overlay`. Packed prims and see-through ghosts keep their colour. Then a prim wrangle `VEX_SHADE_MATERIAL`,
    an attribdelete of prim Cd, and a switch on `shade`. Off is the network before t166.
  - Parms are hidden, with `Internal:` help. `shade` and `shade_overlay` are view state: set with undo off, and
    OnLoaded clears `shade` (`loaded_resets`). The overlay is the artist's panel pref (`shade_overlay`), sent on
    attach. The look is the groom's (`config.SHADE_LOOK`, saved with the node): `adapter.set_shade_look` is one undo
    step a call, and it refuses a non-finite value or an unknown name before setting anything. The defaults are the
    user's: metallic 1, root 0.35, tip 1.35. Every shade parm is in `_KEY_SKIP_PARMS` (`_SHADE_PARMS`), so none
    regrows a lock.
  - Panel (`ui_shade.py` view, `shade.py` controller mixin). t177 (the user: "phần shading nên có mục riêng", pick A
    of three mockups, 2026-12-11; sandbox `tests/t177_shade_section/`): the t166 popover closed as soon as the artist
    orbited the viewport, so the look moved into a Properties folder tab of its own.
    - View bar: the Shade toggle only (`blend` icon); the arrow and the "Lock color N%" chip are gone. Display › Shade
      is the same toggle.
    - Properties › **Shading** (`PROPS_TABS` last, `ui_shade.ShadingPage`, from `props["shade"]` that
      `ShadeMixin.shade_props` makes) on a lock, a group or All locks. The tab reads "Shading  on" while Shade is on.
      Top, the groom's view state: Shade (checkbox, the same toggle), Lock color (%, the overlay: the panel pref, no
      undo step, the viewport follows the drag). Then HAIR (Hair color, Root darkness / length, Tip lightness,
      Random), MATERIAL (Roughness, Rough random, Rough min, Metallic, Reflect) and Reset look, all of the
      selection's level.
    - Look by level (the user: "đổi sang từng lọn ... quy tắc vẫn giống effect", then picks: Settings' rule, and
      "Yes, 8 sets" for material, 2026-12-11): All locks is the node's look (`set_shade_look`, as t166). A group or
      locks keep their own in groom_data, override `shade_look` {key: value} (`model.SHADE_LOOK_SETTING`, keys
      `SHADE_LOOK_KEYS`, cleaned and clamped by `clean_shade_look`; not a setting: `numeric()` leaves it out, so it is
      in no lock's key and never published). `resolve_shade_look` is key by key lock > group; a key in neither is
      the node's. Hair color below All locks is the schema 13 Viewport color (item "Inherited" = none). Rows are
      `_SettingRow`s with Settings' marks, legend, "set on N of M" and Reset (`set_shade_value` / `reset_shade_value`,
      one undo step; Reset look here = `reset_selection_look`, drops `shade_look` and Viewport color); All locks'
      rows are `_LookRow` (Reset to the tool's default).
    - Colour keys (`config.SHADE_COLOR_KEYS`) reach each strand as spine prim floats (-1 = the node's), copied by
      `hair_shade_material` and read first by `VEX_SHADE_COLOR`. Material keys cannot (the viewport reads no
      per-strand roughness): `config.SHADE_SETS` (8) sets of 5 Principled materials, set 0 the groom's (`hair_r<b>`),
      sets 1-7 `hair_s<n>_r<b>` whose values are the hidden parms `<key>_s<n>` (-1 = the node's,
      `build_hda.shade_value_expr`). `GroomData.shade_material_sets` gives every distinct own material a set in lock
      id order; past 7 the rest stay on set 0 and the result line / MATERIAL caption say so. The spine prim
      `shade_set` picks it. `grooming_store.store` writes the set parms with groom_data (`sync_shade_sets`), so one
      undo step takes both back. Every one of these parms / attribs is in `_KEY_SKIP_PARMS` / `_KEY_SKIP_ATTRIBS`.
    - Checked in hython on a copy of helen_density_shade (sandbox `t177_shade_section/py/per_lock.py`): a lock's own
      material draws with `hair_s1_r*`, the rest `hair_r*`; the edit cooks 0.41 s (no lock regrown); one undo puts
      the data and the parm back. No schema bump: an older tool drops the unknown override (view only).
    - A look slider writes on release or a keyboard step. After a write of the node's look the controller calls
      `view.refresh_shade_look(shade)`; any other change rebuilds Properties (props["shade"] differs).
    - Publish stays the only accent.
  - Helen in hython (helen_sample, 108,570 strands, 3.73 M points; `py/shade_cook.py`):
    - Shade on, hair full: 0.28 s the first time, 0.21 s again (shade off 11.2 s cold, the groom's own cook).
    - Shade on, preview: 0.035 s.
    - An overlay or look edit costs 0.02 s; a roughness edit costs 0 (material only). No lock regrown.
  - Thin locks: not this tool's round; 106 fixes them by hand.
  - GUI Houdini (2026-12-09): the HDA's `hair_mats` Principled materials shade the strands in the Vulkan viewport
    as ribbons with a live highlight, the lock colour over them.
  - Color ramp, root to tip (t191, the user's pick B of three mockups, 2026-12-12; sandbox `tests/shade_ramp/`):
    dyed, ombré, two-tone hair. View only, like the rest of the look: never in the hair, a key or the publish.
    - Data (`shade_ramp.py`, pure Python): {"blend": smooth | linear | hard, "keys": 2-8 of {"pos", "mul"} (a
      follow key: the lock's Hair color x mul, 0-3) or {"pos", "rgb"} (an own colour)}. `shade_ramp.clean` clamps,
      sorts by pos, drops past 8, gives None under 2 keys. It replaces Root darkness / length + Tip lightness in the
      panel only: with no ramp the network runs t166's two lines unchanged, so an untouched groom is byte-equal
      (hython `accept_shade_ramp.py` r1: preview 468,712 and full 4,686,233 points, max diff 0.0). Hair color and Random stay.
      `natural(rd, rl, tl)` is the classic profile as follow keys (within 0.12 of it), what the panel edits from
      when a level has no ramp of its own; the parms `shade_root_dark` / `_len` / `shade_tip_light` stay for old scenes.
    - Levels: lock > group > node, the WHOLE ramp (a lock's ramp replaces its group's, never key by key). A group /
      lock keeps it in `shade_look["shade_ramp"]` (`config.SHADE_RAMP_KEY`, cleaned by `model.clean_shade_look`;
      no schema bump, an older tool drops it). The node's is the hidden text parm `shade_ramp`
      (`config.SHADE_RAMP_PARM`, `shade_ramp.to_text`), set by `adapter.set_shade_look(shade_ramp=)` in the same
      undo group as the rest of the look; it refuses an unclean ramp before setting anything.
    - Network: per lock the flat array (`to_flat`: blend, n, then pos, mode, a, b, c a key) as spine prim float array
      `shade_ramp` ([] = the node's); `hair_shade_ramp_node` (detail wrangle) parses the parm once into
      `shade_ramp_node`; `hair_shade_material` copies the lock's array or the node's to each strand; `VEX_SHADE_COLOR`
      evaluates it at u when the strand has one (length >= 12), else t166's lines. Both names are deleted with prim
      Cd, and are in `_KEY_SKIP_PARMS` / `_KEY_SKIP_ATTRIBS`. `shade_ramp.evaluate` mirrors the VEX (accept r2-r5:
      within 1e-7 of Python on every point). u is still the vertex index share, as t166's look, not true arc length.
    - Cost (Helen, hython, `--display 3`, 4.69 M points): shade branch 0.033 s without a ramp, 0.060 s with the
      node's ramp on every strand; preview (469 k) 0.005 / 0.009 s. No lock regrown by any ramp edit (r7, P byte-equal).
    - Panel (`ui_shade.RampRow`, in LOOK_GROUPS Hair between Hair color and Random): preset chips (Natural, Ombré,
      Two-tone, Tips, Roots; the matching one is checked), a painted bar (`_RampBar`: a click adds a key, a handle
      drags and writes once on release, Del removes, Left / Right nudge 0.01; handles hollow when inherited, the
      picked one ACCENT, a BG_APP ring under each so it reads on a pale tip), one line a key (swatch menu: Follow Hair
      color / hair presets / Custom…, place, "Hair color x" mul or "Own color", x remove, disabled at 2), blend
      Smooth / Linear / Hard, the source ("set here", "from <group>", the classic words) and Reset. Narrow (compact)
      the name sits above, so bar and keys take the row's width. Every edit is one undo step (`set_shade_ramp` /
      `reset_shade_ramp`; All locks through `set_shade_look`); the same ramp writes nothing. The picked key is kept
      on the view (`ui._ramp_picked`) across rebuilds.
- Viewport color, `groom_data` schema 13 (the lead's OK, 2026-12-09; the v0.4 rig record moves to 14):
  - The override `viewport_color` [r, g, b] (0..1, clamped) is optional on a lock or a group, never on All locks.
  - It is inherited lock > group > none (`GroomData.resolve_viewport_color`). Absent means the groom's Hair color.
    Migration 12 -> 13 only changes the number.
  - It is not a setting: `numeric()` leaves it out, so it is in no lock's key and never in the hair or the publish.
  - The adapter writes it as the spine prim `shade_cd`, (-1, -1, -1) for none, listed in `_KEY_SKIP_ATTRIBS`.
  - `hair_shade_material` (input 1 = SPINES) copies `shade_cd` to each strand with `findattribval` on `lock_id`.
  - `hair_shade_color` uses it in place of the Hair color, before the root / tip / random / lock-colour overlay.
  - `shade_cd` is deleted with prim Cd.
  - An edit recooks only the shade branch: 0.5 s on 10 k strands, no lock regrown.
  - Panel: Shading › "Viewport color" row (`ui_shade.viewport_color_row`; on Settings › Look until t177):
    - A swatch button with a menu: the hair presets, Custom… (modeless QColorDialog), None (Reset).
    - Bold = set here; the tooltip says where an inherited value comes from.
    - One undo step a change (`ShadeMixin.set_viewport_color`); nothing to reset writes nothing.
- Edit speed t169 (2026-12-09, lead 105's brief after 107's t168 GUI report; sandbox `tests/t169_edit_speed/`, notes in
  the shared notes folder `t169_edit_speed.md`):
  - Cause of the 3-5x: not a regression of the network. Plain Helen at 3093be9 edits as at t160 (0.23-0.46 s). The
    dense Helen is slower because of its rail locks (schema 12 Loop records, bbdeb2f / d3de372): `lock_keys` repr'd
    each lock's `rail_d` (~2,000 floats) three times (0.18 s an edit), `strand_smooth` looked the rails up by
    `primuv` per strand point, and `fx_section_rank` ran its detail pass on rail locks it then left as they were.
  - Fixes, all byte-equal: numeric array prim attributes go into `lock_keys` as bytes, digested once a lock;
    `rail_spine` reads the spine's arrays once a strand and `rail_put` lerps them (`spine_v` / `spine_f`, the same
    bits as primuv on an open polyline; `lerp()` is not); `rail_choose` picks the rails once a strand;
    `fx_section_rank` returns at once where `fx_sec[3]` > 0. VEX trap met: a variable named `it` in `strand_smooth`
    took the smoothing count of the same name and moved 3.8 M points (now `rit` / `rib` / `rft` / `rfb`).
  - The split's tables (`grooming_masks.region_split_tables`, `region_divisors`) are numpy (pytest
    `tests/test_grooming_edit_speed.py` holds them to the loops they replace; a prim's weights are summed with
    Python's `sum()`, which compensates since 3.12: a left-to-right numpy sum was 1 ulp off); the cache keys hash the
    weight / divisor lists as bytes (`_hash_rows`), not their repr.
  - Territory local update (when, never the rule): `_write_local(skip_same=)` writes nothing (mode "same") when no
    key changed and every owner_dist measured again equals the stored one; the data parm is set only when its text
    changed (the same text recooked the spines); `write_data` clears the stale note before the first set
    (`_split_updates`); each lock's mask digest and each baked layer's paint digest are kept while their arrays hold
    the same values (`_digest_kept`); `_mesh_near` reads list lengths with `map(len)`.
  - What an edit regrows (dense Helen, hair_back_08): width, mid handle, twist, section, draw: that lock only; root
    handle: it and the 4 locks of its whorl (the whorl's membership reads roots within 1.5 cm). A Share edit already
    touches no neighbour, so the lead's "Share fast path" adds no regrowth saving there; the dense scene is a baked
    split (its old density divisors), outside that path's guard anyway.
  - Numbers (hython, dense Helen, medians of 3, quiet machine; before 3093be9 / after): width 1.31 / 0.68, mid 0.95 /
    0.57, root 1.13 / 0.74, twist 1.04 / 0.60, section 1.02 / 0.62, draw 0.87 / 0.69, measure 1.09 / 0.96, Update
    regions 1.30 / 0.85, live tick 0.74 / 0.36, first edit of a session 1.53 / 1.12. Over 0.7 s: root (5 locks regrow),
    measure (`measure_records` ~0.4 s of Python: `_piece_faces`, `card_rings`), Update regions (a full split), the
    first edit (the scalp's adjacency, 0.17 s once). Timings swing 1.5x when another Houdini cooks: alternate runs.
  - The sample and dense scenes are not byte-stable from run to run at 3093be9 either (single-threaded: 2-3 states,
    12-53 locks, points ~1e-7 apart); an eq check there passes when every run of the new build equals some run of the
    old one (`py/bisect_saved.py` in the sandbox).
- Edit speed t169 round 3 (2026-12-09, lead 105: "build all three"; sandbox `tests/t169_edit_speed/`, breakdown in the
  shared notes `t169b_edit_breakdown.md`):
  - Houdini copies a string parm's text into the undo step: setting Helen's 3 MB `groom_data` cost 0.15 s with undo,
    0.012 s without. The measured locks' records (3.0 of the 3.1 MB) now live in their own hidden parm
    `config.MEASURED_PARM` (`measured_data`: per lock id its record, `model.measured_text` / `measured_records`),
    `groom_data` keeps the rest (`to_json(measured=False)`). `apps/houdini/grooming_store.py` is the ONE reader and
    writer of the pair: `read(node)` keeps the parsed data per node keyed by both texts and hands out a clone (a
    deepcopy sharing the measured records, which are never changed in place, only replaced: ~2 ms), `store(node,
    data)` sets each parm only when its text changed (an edit's undo step holds ~80 KB). A node without the parm
    keeps the full JSON in `groom_data`; a scene saved before opens (the records stay in `groom_data` until the first
    write). `measured_data` is in `_KEY_SKIP_PARMS` and the viewer states' parm callbacks. Never `parm.set(data.to_json())`
    again: it puts the 3 MB back into `groom_data` and the undo step.
  - Territory guard (`grooming_territory.keys_hold`, a guard on WHEN, not the rule): a local update whose named locks
    keep their root, root oval, group, Influence, Take, strength and mask digest (the stored `ATTR_INPUTS` key, its
    cheap prefix first) splits nothing (mode "same", `guard`). Twist, a mid handle, a section past the root skip it;
    width / depth at the root and root moves still run it. Their `owner_dist` (no hair node reads it: `far_w` comes
    from `mesh_pu`) is measured with the next split that names them (`_DIST_BEHIND`, in memory). KNOWN: until then
    the panel's "Thin under floating mesh" cell of such a lock reads the split's last measure.
  - Automatic roots' key (`auto_key`): only what the root steps read (`AUTO_PRIM_ATTRIBS`, `AUTO_OVAL_ATTRIBS` with
    oval_only, `AUTO_POINT_ATTRIBS` P / lock_width / lock_thick, region, mesh piece keys, factor, capture, drag, the
    node's parms; `AUTO_KEY_VERSION`). It held every prim attribute, so a twist or a section laid the roots out again
    (root_pick ~0.3 s on a Spread 0 lock). `test_the_automatic_roots_key_lists_every_read_of_the_lock` reads the root
    steps' VEX and wiring and hairgen's expressions from `build_hda.py` and fails on a read of the lock not listed:
    add a new read there and to the lists together. hython `py/auto_eq.py` (sandbox): after twist / section / width /
    mid / clump the cached roots give the same strands as a regrow from an empty cache, bit for bit.
  - Drag ticks keep the automatic roots of the drag's first tick (`_DRAG_HOLD`, per node / lock / slot; cleared by
    `set_drag_preview` when a drag starts or ends): the release grows the lock in full with its roots laid out again,
    equal to the same edit made without a drag (hython `py/drag.py`). The viewer state's live handle / twist / section
    drags now go through `set_drag_preview` too (`_live_write` / `_live_back`), so they grow light like a slider drag.
  - Round 4 (made mesh, root_pick, fixed nodes):
    - `made_mesh` is a Python SOP (`cook_made_mesh`): it runs the VEX of the never-cooked wrangle `made_mesh_vex`
      (VEX_DRAWN_CARDS, channels replaced by their values, its spine loop turned into `foreach` over the detail array
      `mm_only`) as an attribvop verb on the locks whose key changed, and merges every lock's frozen tube in spine-prim
      order after a template that defines the attributes. A lock's key (`made_lock_keys`): its spine prim's attributes,
      its points' attributes (names from `build_hda.outline_reads()`), its fx_stack prim, plus the shared key (code,
      channel values, attribute lists, detail values). Output 2 and the publish mesh equal the wrangle's, per attribute
      and topology (`geo.data()` bytes differ between two runs of the same build, never compare those). Cache:
      `MADE_KEEP_LOCKS` per node.
      A deleted node's (or a closed scene's) store goes on the next made_mesh cook, and a node keeps at most
      `MADE_KEEP_BYTES` (256 MB, `memoryusage`) beyond what the cook merges: Helen's 62 locks are ~50 MB a state of
      the whole mesh, outside "Undo cache, GB".
  - t169e (the lead's review of 0b99e15): the automatic roots' key holds `oval_ctx` (AUTO_OVAL_ATTRIBS,
    `AUTO_KEY_VERSION` auto-3). Without it a Spread 0 Share lock beside an Exclusive one kept its old roots when the
    neighbour's Exclusive was turned off (Helen hair_base_13 by hair_base_12: 66 strands, regrown none). `oval_ctx`
    now also hashes the frames of the Exclusive ovals that can reach the lock's oval: region_frame drops samples by
    those frames, and a neighbour's root move or width changed no owner and kept the lock's hair key (66 strands
    cached, 99 regrown; 1,287 after a wider root). `test_the_automatic_roots_key_lists_every_read_of_the_lock` now also
    lists every read of the steps' other inputs (`_AUTO_OTHER_READS`: the split, the frozen split's detail, the mesh,
    the skin) with what puts it in the key. Sandbox `py/nb_eq.py` (PREP_A_SHARE=1): an edit of a neighbour, every
    lock's cached hair against a regrow from an empty cache.
    - Tried and dropped: root_pick's Spread 0 Lloyd steps split into a chain of wrangles (nearest root per sample in a
      point wrangle, the sums per root by `findattribval` in sample order, the grid in a detail wrangle). Bit-equal
      (single-thread runs), but slower: mid 471 -> 580-615 ms on hair_bang_07, since each wrangle in the per-lock loop
      costs ~2-30 ms on its own (the grid detail wrangle ~25 ms for 1,000 roots). The attempt is in the sandbox
      (`t169_edit_speed/out/r4/parallel_lloyd_attempt.diff`). Do not retry it as nodes inside the loop.
    - Cooks that only read the groom (`cook_assign`, `cook_drawn_locks`, fx_read, fx_stack) take
      `grooming_store.view` (the kept object, no deepcopy); never change what it returns. `read` still copies.
      t199 (OL2-OL4): `_split_inputs_changed`, `lock_handles` and `PointsTool.pickable` (its `self.data`, read by
      `_hud_locks` / `_tip_text`) only read too and take `view_data`.
    - Equality checks (sandbox `py/heq.py` per-lock strand hashes, `py/meq.py` mesh attributes): run strands with
      HOUDINI_MAXTHREADS=1; with threads some whorl locks already differ between two runs of the base build.
- Edit speed t169 round 4f (2026-12-10, lead 105; sandbox `tests/t169_edit_speed/`, note `t169f_round4.md` in the shared
  notes folder). Goal: a Mesh display release ~0.1 s.
  - The Territory split may wait (`_defer_split`): a write that grows no hair (Mesh / Guides display, no lock growing),
    with no Territory view and no Paint on the node, records the locks to split in the hidden `split_pending`
    (JSON base token, locks, a nonce "n" a deferred step) instead of splitting. Valid = the parm empty, or no locks
    and base = the stored split's token. Readers catch up first, undo off (`ensure_split` / `catch_up_split`):
    a view change to hair or preview (`after_view_change` in `cook_display`, `set_display`, `set_isolate`, `undo`,
    `set_shot_deform`), publish, OnLoaded, Paint, a save (BeforeSave hook), and the idle timer (`SPLIT_CATCH_UP_MS`).
    The cook guard in `cook_lock_keys` refuses to grow hair from a split that is behind (`STALE_SPLIT_TEXT`).
    The nonce: Houdini leaves a parm set to its own value out of an undo step, so an undo past a catch-up put back
    nothing. Splits are kept by token in memory (`_FROZEN_BY_TOKEN`) so an undo restores the one it stood on; a new
    session without it splits all. A node whose parm is empty never defers until a deferral happens (hython / farm
    as before). The panel greys the row strand counts and says "(updating)" after Strands / Thin under floating
    mesh while `split_behind`; the poll refreshes when it catches up.
  - Per-lock caches: `merge_parts` (made mesh, mesh colour) keeps the last merge and overwrites the changed parts'
    ranges when their topology and schema match (`part_signature`), else merges all; `mesh_color_parts` (Python SOP
    before `mesh_display_attribs`, switch on `mesh_modelled`) runs VEX_MESH_COLOR per lock; fx_stack keys per lock
    (`_stack_key`: shared digest, the lock's own digest, unit, every effect layer's digest of the lock, solo);
    `grooming_store.part_keys` = (digest of everything but `SHARED_SKIP`, one digest a lock); measured injection is
    cached by token. Byte caps: `STACK_KEEP_BYTES` 64 MB, `MESH_COLOR_KEEP_BYTES` 128 MB. A key takes everything
    minus a skip list, never an allow list (`tests/test_grooming_round4f.py` fails on a read in no key).
  - After the lead's review: the caches beside the hair cache (made mesh, mesh colour, effect rows, the whole merges,
    the splits kept for undo) are listed by `side_caches` in `undo_cache_usage` and shown in Settings next to the
    limit, each with its own cap, outside "Undo cache, GB" (Helen ~0.2 GB by `memoryusage`, shared data counted in
    each). A catch-up that raises keeps its error per node with the `split_pending` text it failed on
    (`split_error`): the status line and the panel's result line say it, the cook guard says it, and nothing
    retries until the next write changes that text. `_splice` refuses a geometry with any group (signatures hold
    attribute names, not group members).
  - Equal to ea2f752: eq.py on 4 scenes (base itself differs run to run on plain / loop; a second base run equals the
    new build byte for byte), meq, keq (keys and inputs per lock, 8 steps), nb_eq 30/30, defer_eq (undo / redo,
    reopen with a split behind).
  - hython medians (helen_live, ms, ea2f752 -> new), Mesh display: bang_07 root 322 -> 129, mid 213 -> 131, twist
    208 -> 128, width 276 -> 119; bang_01 288 -> 137, 208 -> 127, 218 -> 124, 285 -> 120. Drag tick 223 -> 100 /
    178 -> 128. The catch-up itself 90-94 ms (width, root), 14 ms (mid). Hair display unchanged within noise.

- `_splice` (2026-12-11, the user's Mesh display): the whole merge holds the union of every part's attributes, so a
  changed part can lack one (same signature, so its old part too): that attribute is skipped for it (its range keeps
  the merge's default, as a plain merge gives); one of new / old having it and the other not -> False (plain merge).
  Check: hython `tests/houdini/grooming/accept_splice_missing_attr.py <suite>` (red before: "Invalid attribute name").

- Stale lock selection (2026-12-11, the user's `IndexError` in `_value_and_source`, every poll tick): `poll` runs
  `poll_spine` BEFORE the data-changed `refresh`, and `_show_tool_change` built `properties` from `self.selection`
  while an undo (of a drawn lock, a merge) had already removed those locks. `_drop_gone_locks` now runs at the top of
  `properties` and in `_show_tool_change` (gone ids leave, none left = SEL_NONE); `_value_and_source` returns the
  builtin value on an empty list. `select`, `_follow_picks` and `_follow_state_locks` already filtered ids. Rule:
  anything that renders the selection before `refresh` must drop gone ids first. Check:
  `tests/test_grooming_controller.py::test_a_selection_naming_gone_locks_*` (red before).
- Tree selection and the flash on a pick (t176, 2026-12-11, the user's test on Helen):
  - Ctrl+A (or a Shift range) selects every row, layer and stack rows too, and `_on_tree_selection` let a layer row
    win: the panel fell to the Automatic layer alone. Locks now win whenever the current row (the one clicked last)
    is a lock, group or All locks row; a layer or stack row takes the selection only as the row clicked last.
  - The small window flashing up on every lock pick was the settings' More rows (Root to skin, Latest join, Lock
    depth min, Root spread): `show_properties` called `setVisible(self._more_open)` before `addWidget`, so with the
    More fold open each row was a window of its own for a moment (t48's Reset button, again). Found by a spy on
    window Show events in the user's Houdini (Python stack on each Show). Rule: add to a layout (or give a parent)
    BEFORE `setVisible` / `show`. Checks: `tests/test_grooming_tree_select_all.py`.
- Properties flashing on a tree pick (t180, the user 2026-12-12, "a lock picked in the tree flashes, the viewport's
  does not", Select and Edit points alike): not a parm write (both picks write the same `edit_picks` / `focus_ids` /
  `strand_ids`, no undo step, no node change; a spy on node events in the user's Houdini and a headless probe agree),
  and not Houdini's parm pane. A tree pick rebuilds Properties inside Qt's selection signal (`controller.select` ->
  `show_properties`), then calls Houdini (`spine_follow` -> the state's picks, a cook), which repaints the panel at
  once. Qt shows a widget added to a shown layout only later (a queued show) and lays the column out later too, so
  that paint had no title, facts or tabs and the setting rows stretched over the column; the next pass drew it whole
  (two frames 35-120 ms apart, measured; a viewport pick rebuilds in the poll after Houdini's writes: one frame).
  `show_properties` now ends with `_settle_props`: the new widgets shown and the column laid out before it returns
  (a grab inside the pick equals the final one). Rule: a view rebuilt inside a Qt signal that then calls hou must be
  shown and laid out before the call. Check: `test_a_tree_pick_draws_properties_whole_inside_the_pick`.
- Range selection in the locks tree (t178, 2026-12-11, the user's reports in session 120):
  - A drag that starts in the Strands column (`COL_STATUS`) selects the rows it passes over; one in the name column
    still moves rows. Qt starts a row drag from any row while drag is on, so `_LayerTree.mousePressEvent` turns drag
    off for a left press there (`_band`) and `mouseReleaseEvent` turns it back on; `_on_tree_selection` waits for
    the release and sends the rows once (no controller select per mouse move).
  - The controller holds one group (`ids[0]` everywhere), so several group rows, or groups with locks, are sent as
    the union of their locks (`_locks_with_groups`): Shift+click from a lower group up kept the last group alone. An
    open group with some of its locks picked was only passed over (a band from lock to lock through its row): its
    other locks are not added. The group rows stay picked while all their locks are (`_picked_groups`,
    `set_selection`). One group alone is still the group. Checks: `tests/test_grooming_tree_range_select.py`.
- The tree's "editing" word (t179, the user's pick 2026-12-12): only in Edit points' Edit step (Enter, a double-click,
  a handle dragged), read from the state's `current_step` (`SpineMixin.in_edit_step`); in its Select step a picked
  lock is only selected (it read "editing" from the first pick). The viewport's handles, outlines and X-ray already
  followed the step (`grooming_points_state`, `rec.step == STEP_EDIT`) and are unchanged. A step change reaches the
  tree through the record hook (`_on_tool_record` -> poll -> `_show_tool_change`). A state that cannot say its step
  marks nothing. Check: `test_a_lock_picked_in_select_reads_editing_only_once_edit_starts`.
- Hair shells, D1 (124, 2026-12-12; spec `docs/plans/grooming_hair_shell_draw.md`, pytest `tests/test_grooming_shells.py`):
  `groom_data` schema 16 adds `shells` (`model.Shell`, cap / sheet records, section 5 of the spec), `shell_id_high`
  (ids never reused) and `Lock.shell` ({id, coords}, in the JSON only when set). 15 -> 16 adds nothing (no shells);
  a record this build cannot read is dropped on load (a sheet whose `{"of": id}` names no sheet too). GroomData:
  `add_cap`, `add_sheet` (line = 3 points or another sheet's id), `delete_shell` (its locks unbound and kept; sheets
  made from its line take its points), `mirror_shell` (x -> -x, left / right swapped, a 3D handle's across part
  flipped), `bind_lock`, `shell_locks`. No `join_cap` (the user turned it down). `shells.py` is pure numpy (no
  scipy, no hou): a natural cubic spline, the curve through 3 points, `SheetMesh` (64 x 64 loft, bend along the flat
  sheet's normal away from the head centre, `coords` = Newton on (s, t, h), `hit` = Moller-Trumbore), `CapMesh`
  (scalp + profile by straight distance to the crown, part pinch fading by layer, `coords` = nearest vertex, its
  2-ring of triangles ranked flat, the best 3 refined by Newton on the interpolated normal), `bind` / `rebuild`,
  `step_layer`, `root_ramp`. Off a sheet = past a side or the tip AND mostly beside it (t184's rule, `OFF_SIDE`
  0.6): with "past the edge" alone the bangs read 2 mm worse than t184. Measured: loft 1.2 ms (target 5), cap
  coordinates 0.11 s for 2,012 points on Helen's 24 k-vertex scalp, sheet coordinates ~28 ms for 980 points
  (target 2 ms, KNOWN: they run once per stroke; the rebuild of bound handles is `point`, not `coords`). t184 from
  STORED shells (sandbox `t186_shells_d1/repro.py`, the shells through `GroomData` JSON): p95 on the same points
  back -0.32 mm, cap base +0.27, cap bangs +0.32, bangs sheet 0.0 against t184.
- Hair shells, D2 (124, 2026-12-12; the Cap tool; pytest `tests/test_grooming_cap_tool.py`,
  `tests/test_grooming_shells_panel.py`, hython `tests/houdini/grooming/accept_shells.py <suite> <scene> <out>`):
  - Writes: `apps/houdini/grooming_shells.py` (re-exported by the adapter): `add_cap` (crown snapped onto IN_SCALP,
    refused over `STROKE_SKIN_MAX_CM` off it; default keys `cap_tool.new_cap_keys` at 0, 1/4, 1/2, 3/4 of the crown
    to hairline distance), `set_cap` (crown / keys / part; nothing changed = no step), `set_part_stroke`,
    `rename_shell`, `duplicate_shell`, `mirror_shell`, `delete_shell`, each ONE undo step named from
    `config.UNDO_SHELL`. `mesh(node, sid)` builds a shell over the rest scalp (numpy of IN_SCALP, kept by its cook
    count). A shell write stores `groom_data` only: the groom cooks in ~0.1 s and grows no lock (the HDA reads no shell).
  - The gestures are `cap_tool.CapSession` (pure): no cap picked, a click = a new cap at the crown; a ring drag = that
    key's height (Houdini's mouse y goes UP), Shift + drag = its distance (the scalp point under the mouse), written
    once on release; a click off the rings = a key, Ctrl + click = the crown, Del on a hovered ring = that key off
    (3 at least), P = the next drag is the part, Enter / Esc done (Esc first drops a drag, then part mode).
  - The Cap tool is a MODE of the node's viewer state (`apps/houdini/grooming_cap_state.py`, `CAP["node"]`), not a
    fifth tool of `points_keys.TOOLS`: the operation toolbar's tool menu is an index into TOOLS. The record says
    Select while it is on; `_on`, `_mouse`, the key events, `escape`, `_end` / `exit_tool` check `_cap().on()` first.
    Entered by `grooming_points_state.enter_cap(node, sid)` (the panel's "+ Cap" / a cap row's Edit).
    NOT CHECKED IN THE HOUDINI GUI: hython drives the mode through a stand-in state (`--only state`).
  - Panel: SHELLS above LOCKS (`ui_shells.py` view, `shells_panel.ShellsMixin` controller, hooks in
    `controller.py` / `ui.py`); picked shell, hidden shells and the layer looked at are `cap_tool.VIEW` (view state,
    shared with the state, never written). Rename in place commits on Enter or clicking away, Esc puts it back
    (QLineEdit's editingFinished comes BEFORE returnPressed: keep / cancel cannot hang on those two). A picked cap's
    keys and part show as label / value rows only while wide (narrow: in the row's tooltip). "+ Cap" text is
    TEXT_PRIMARY with an accent "+": ACCENT text on the hover fill is under 4.5:1.
  - Helen from clicks (t187 in the sandbox, a copy of t183's scene, Detect + Measure locks first as t183 did): crown
    click + 5 ring drags reach t184's keys; base p95 31.45 mm (t184 31.19), bangs 10.02 (9.69), within 0.5 mm. Before
    the measured shapes (Detect alone) the same cap read 29.5 / 8.9: compare caps on the spines t184 measured.
- The scalp while a shell tool is on (lead 105, 2026-12-12; pytest `test_grooming_w1_panel.py`
  `test_the_scalp_shows_while_a_shell_tool_is_on_and_goes_back_after`): Draw lock and the Cap tool (and any
  shell-making mode after them) click on the skin, so Display > Scalp shows by itself while one is on
  (`shells_panel.sync_tool_scalp`, run from the poll, a tool change and the Cap tool's entry; the state says
  `grooming_points_state.shell_tool_on(node)`). When it ends the scalp goes back to what the artist had; a Scalp toggle
  meanwhile is the artist's and is what comes back (`tool_scalp_choice`). Kept per node path in
  `shells_panel.TOOL_SCALP`, so two panels on a node hold it once; a node change drops it. Scalp X-ray is not
  touched. View only: the overlays' drawing, no undo step, no node write.
- The Cap tool's four defects from lead 105's mouse test (2026-12-12; `t175_user_check/py/cap_mouse_demo.py`; pytest
  `test_grooming_cap_tool.py`, `test_grooming_shells.py`, `test_grooming_hud_send.py`, hython `accept_shells.py`
  state checks):
  - Shift + drag a ring follows the hand: `cap_tool.ring_slide` moves the ring by what the mouse moved along the
    ring's own way on screen, read in 3D by `ring_slope` (the ring's point nearest the mouse, moved 0.5 cm along the
    scalp away from the crown, lifted onto the cap, projected). The first build took the skin point under the mouse,
    which lies under the lifted ring: the ring jumped inward on the first move (12 -> 11.4 cm for 40 px out) and
    stopped off the scalp. Do not pair a ring with the nearest point of a ring further out on screen: at the head's
    side the rings crowd and that pairing read 0.6 px a cm, the drag stuck. D3's corner and bend-handle drags must
    move relative to the press in the same way, never to a surface point under the mouse.
  - A cap stays a dome at any height: Helen's IN_SCALP has ~1,100 sliver triangles (median edge 0.13 cm, p95 1.76),
    whose own vertex normals turned 72 faces over 0.001 cm2 inside out at 42 mm (644 of all). `CapMesh` now pushes
    along `shells.smooth_normals` (face normals within a Gaussian of `CAP_NORMAL_SIGMA_CM` 1.5, kept per scalp: ~70 ms
    once), the profile is a monotone cubic through the keys (`shells.profile_mm`, flat at the ends, no overshoot; the
    linear one kinked every ring) evaluated at each point's own distance (`_surf`), and the fill is drawn from
    `draw_mesh` (each scalp triangle cut to edges under `CAP_DRAW_EDGE_CM` 0.6, ~13 k triangles, 4 ms). Rings get a
    point every 0.4 cm inside a triangle (`RING_STEP_CM`), placed by `cap.point`. The cap's fit against t184 moved:
    base 31.19 -> 30.24 mm, bangs 9.69 -> 9.82; the accept now holds them to at most t184 + 0.5.
  - The part is drawn 2 mm over the cap at layer 1, in the accent, 4 px (`cap_tool.part_line`): at the skin it was
    under the cap's fill.
  - The hint box and the prompt line are the Cap tool's (`cap_tool.hud_template` / `hud_values` / `prompt_text`,
    `grooming_cap_state.hud`), sent by the points state's one `_hud_send` through `pk.hud_plan(..., want=)`; they read
    "Edit points: pick locks". NOT CHECKED IN THE GUI.
- Hair shells, D4 Draw on a shell (124, 2026-12-12; pure `shell_draw.py`, viewport `apps/houdini/grooming_shell_draw_state.py`;
  pytest `tests/test_grooming_shell_draw.py`, hython `accept_shells.py --only draw`, sandbox `t189_draw_d4/`). Built
  shell-type agnostic (lead 105, the user's decision 2026-12-12: the cap and the sheet become one loft shell; D3 waits
  on draft PR #126):
  - Everything works on a `shell_draw.Surface` (triangles at the layer, outward normals). `layer_surface(mesh, layer)`,
    `layer_step`, `layer_text` are the only code that knows what a layer is (cap: profile x layer; sheet: mm along its
    normal); a mesh with its own `layer_surface` / `step_layer` / `layer_text` methods is used through them (the loft).
  - Draw lock lands on the panel's picked shell (`cap_tool.VIEW.picked`, while Show shells is on and its eye open);
    no shell picked = Draw as before. - / + in Draw step that shell's layer with a readout. The live lock is a ribbon
    (width, taper) refitted every `RIBBON_MS` 50 with its handle dots; the status line says handles, length, the shell
    and its layer, "past the edge".
  - A shell is hit from OUTSIDE only (a face turned to the ray): from the front, a ray under Helen's hairline went
    through the face and landed on the inside of the cap at the back of the head.
  - Past the edge: the stroke goes on in the VIEW plane through its last point (dashed), Draw's own rule without a
    shell; a ray that meets another shown shell there hops onto it. The tangent plane at the last shell point was
    the first rule and ran away where it grazed the rays (lead 105's GUI test, 2026-12-12, a 3/4 view: hair_bang_11
    traced became a 62 cm lock); clamped (view plane under cos 0.4, steps at most 2.5 x the view plane's) it still
    carried a fringe stroke forward off the forehead while the hand went down. hair_bang_11 traced in 16 views
    (hython, `t190_draw_fix/`): max off the lock 8.2 cm (3/4) / 3.6 cm (front) with the tangent plane, 2.3 / 1.4 on
    the view plane, no view worse but two side-on views from below (+0.1 / +0.2 cm).
  - The root is where the stroke's FIRST RAY meets the scalp (the skin pressed on, seen through the shell; a ray just
    over the head's outline: the scalp point nearest it within 1 cm; else the scalp under the first point), within
    10 cm of the shell hit; the start of the stroke follows the root over the ramp. Under the shell's point an
    oblique view put the root 3-5 cm off, which also gave the lock another group (hair_back_21 for a bang stroke).
  - The HUD says "Draw a lock on <shell>" with a Layer row (- / +) while a shell is picked, else "from the skin". Then Smooth (Gaussian along the stroke, sigma Smooth x 2 cm, each point put
    back on its shell, so only the sideways jitter goes), the root on the scalp under the first point, the root ramp
    (Rise = max(2 cm, 1.5 x the height there), smoothstep along the skin's normal) and the guard: no point under the
    scalp + `GUARD_MM` 2 (the scalp is only the guard and the roots, the loft's rule too). A point whose closest scalp
    point is on the scalp's open rim is past the scalp and left alone.
  - The Draw strip has Smooth (0-1, default 0.3) and Handles (0 = Auto, 4-12): `ToolRecord.smooth` / `draw_handles`,
    `draw_lock(handles=)` (a count at equal lengths, refused outside 4-12).
  - Accept (Helen copy, t184's cap): strokes at layers 0.5 / 1 / 1.5 sit 7.9 / 16.0 / 24.0 mm over the scalp halfway,
    each one undo step, root on the scalp, ramp rising, no stroke or spine point under the scalp. Lead 105's target
    hair_bang_11 (lock 31, 18.3 cm, drop 11.6, forward 4.5) drawn in the front view on the cap (best at layer 1) and
    past its edge: 15.2 cm, drop 10.6, forward 8.1, 7 handles, 22 points past the edge, mean 1.1 cm / max 3.6 cm from
    the lock, tip 5.2 cm off, 0 points under the scalp. Past the hairline the tangent plane carries it forward where
    the lock turns down along the forehead: that part is a sheet's (or the loft's) job.
- Hair shells, L1 the loft (lead 105, 2026-12-12; spec `docs/plans/grooming_hair_shell_draw.md` sections 2, 3, 7, 15;
  pytest `tests/test_grooming_loft.py`, hython `accept_shells.py --only loft`, sandbox `t191_loft_l1/`):
  - `groom_data` schema 17: every shell is `kind = "loft"` (`model.Shell`: `start` cap / sheet, `closed`, `apex`,
    `sections` K x M points, `mirror`, `part`, `seed`). `shells.LoftMesh` builds every one: Catmull-Rom across
    (closed periodic; open with the phantom 3P0 - 3P1 + P2, a parabola stays one), natural cubic along, separable
    weights evaluated as one einsum on a 96 x 48 (closed) / 64 x 64 (open) grid, the apex welded. Normals: closed
    away from the centre, open the level part away from the head's vertical axis (D3's rule). ~8 ms a loft, ~40 ms
    with Helen's guard (nearest scalp vertex dominates).
  - Seeded lofts (a departure from spec section 7): 16 -> 17 keeps a cap's `{crown, keys}` and a sheet's `{line,
    bottom, bend}` as `seed`, and `shells.build` makes the points when the mesh is built (quick cap 4 rings x 10
    points + apex, columns from the back; a sheet sampled 6 x 5 on its SheetMesh). A sheet's bend sign needs the
    head's centre, which a JSON migrate cannot see. The D2 Cap tool goes on editing a seeded cap (it still draws its
    rings with `CapMesh`); L2's first point gesture stores the points and drops the seed. Lock bindings of 16 are
    dropped (no real file had one).
  - Layers are mm along the normal on every shell: 5 mm steps up to +50; the floor is the deepest guarded height
    rounded to 5 (sheets -30 with nothing guarded); readout "+2, 10 mm", "0, on the shell", "at the scalp here".
    The part pinches max(h, 0) x depth, fading to nothing at `fade_mm` (0 = no fade; it replaced the layer fade).
  - Guard (`GUARD_MM` 2, shared with D4's stroke): a point stays 2 mm over its nearest scalp vertex along that
    vertex's blurred normal, pushed again against the new nearest vertex (Helen at -40 mm read 0.55 mm without).
    Not guarded: a point whose nearest scalp vertex is on the scalp's border with |h| < 0.8 x the distance (past
    the hairline). Coordinates (s, t, h) are on the raw loft, before part and guard.
  - mm <-> scene units go through `shells.mm_per_unit(cm)` (10 x cm_per_unit) / `shells.unit_per_mm(cm)` in every
    shell path (CapMesh, SheetMesh, LoftMesh, Scalp, Draw's guard and ramp, the Cap tool's part line). Before L1 the
    cap and sheet wrote `mm / 1000 x cm / 100`, right only at 100 (Helen's metres): at 1 cm a unit a 20 mm cap sat
    0.002 mm off the scalp. pytest builds every shell at both scales (`test_grooming_loft.py`); Helen's accept
    numbers are the same to the digit.
  - Accept on Helen (t183 copy, a schema 16 record of D2's cap and t184's two back sheets): cap base p95 28.14
    (t184 31.19), bangs 8.03 (9.69), back 14.32 (section 12's 6 x 5: 15.1), the 6 x 5 lofts 0.12 / 1.38 mm p95 off
    t184's sheets, guard 2.0 mm at -40. t184 fitted the outer sheet's bend about its own centre (0, 1.62, 0); about
    the adapter's (0, 1.546, 0.024) its flat normal turns the other way, so the record carries the bend negated
    (as fitted: back p95 18.6).
  - D4 on the migrated cap (same run): strokes at -5 / 0 / +10 mm sit 12.2 / 17.2 / 26.9 mm over the scalp halfway;
    hair_bang_11 traced: 3/4 view max 2.19 cm off, front 1.42 (t190 on the old cap: 2.23 / 1.43), 0 under the scalp.
- Hair shells, L2 the Shell tool (lead 105, 2026-12-12; spec `docs/plans/grooming_hair_shell_draw.md` L2 row and
  mockup A, the user's picks "A, mirror relative, open points as proposed"; pytest `tests/test_grooming_loft_tool.py`,
  hython `accept_shells.py --only tool,draw`, sandbox `t192_loft_l2/`, panel grabs in `t192_loft_l2/grabs/`):
  - It replaces the Cap tool mode: `apps/houdini/grooming_loft_state.py` (the viewer state's side, drawables, `mouse`
    / `key`, `KEYS`) over `tools/fx/grooming/loft_tool.py` (no hou: `LoftSession`, the grid edits, texts). The old
    `grooming_cap_state.py` and `cap_tool.CapSession` are gone; `grooming_points_state.enter_shell(node, id, start)`
    enters it (`enter_cap` stays as start "cap"). Writes go out as `{"write": (adapter fn, kwargs), ...}`; the state
    calls the adapter, then `session.after_write` and `HOOKS["write"]`.
  - Gestures, one undo step each (`config.UNDO_SHELL`): crown click = quick cap (4 x 10 points, Mirror X on, stored
    as points, `add_cap`; `seeded=True` keeps D2's record for tests and migrated caps); a drag across the scalp =
    quick sheet line (5 points), then a drag down = its length (`set_sheet_length`, 6 rows, 4 under 15 cm); a drag on
    a point = along its normal, relative to the press (`NORMAL_MIN_PX_MM`; end on, it falls back to the view plane);
    Shift + drag = the view plane; a drag on a ring / column line moves the line; Ctrl + drag on a line = scale it
    about its centre; Ctrl + click on a line = a point (column) there, between lines = a ring; Del = the hovered point's
    column or the hovered ring (2 rings, 4 closed / 3 open columns at least); P then a drag = the part. Picking takes
    only what is not behind the shell under the mouse (a ray hit + `VISIBLE_MM` 3): back points share screen places
    with front ones. Ctrl + drag down for a new sheet from a section is NOT built (Ctrl + drag is the scale).
  - Mirror X is relative (`apply_moves`): a twin (closed `(M - j) % M`, column 0 at the back; open `M - 1 - j`) moves
    the mirrored way; a centre point keeps x. `set_mirror` (step "mirror_x"), `make_symmetric(side)` (step "symmetric",
    "left to right" / "right to left"), `loft_tool.uneven` counts the points off by over `SYM_TOL_MM`.
  - The guard re-pushes every point to scalp + `GUARD_MM` (3 passes) and the readout says "at the scalp, 2 mm".
    `set_loft` refuses NaN, a section with its points in one place (< 1 mm across), too few points or rings, and
    points past `LOCK_REACH_MAX_CM` from the scalp's centre; nothing changed = no step. Any write drops the seed.
  - Panel: "+ Sheet" works; `⇋` after a mirrored shell's name; a strip under the list (`ui_shells._Strip`: Mirror X
    with "N uneven", Make symmetric with a side menu, Part (P), the grid, a hint), 28 px buttons; Properties of a loft
    by `loft_tool.loft_properties` (Shell, Grid, Mirror X, Picked, Off the scalp, Twin, Part, Locks), no "·".
  - Accept on Helen (t183 copy): every gesture one step of its name (crown click 4 x 10, a drag 19 mm along the
    normal with the twin mirrored and nothing else moved, Shift 1.5 cm, guard 2.0 mm, scale x 1.15, add / remove ring
    and point, part 9.6 cm, mirror off / on, symmetric 2 -> 0 uneven, sheet 5 points then 22.0 cm); the gestures
    2.3 s in all. D4 Draw on the cap after `set_loft` stored its points: hair_bang_11 traced 3/4 view 2.19 cm max,
    front 1.42 (L1: 2.19 / 1.42), 0 under the scalp. Panel grabs at 400 / 760 / 1100 px, scale 1 / 1.5: no overflow,
    small targets only Qt's own (search icon, menu bar extension). Not checked in the GUI.
- The user's two changes after trying L2 (2026-12-12, lead 105; sandbox `t193_dome/`, `probe.py` there):
  - A plain drag follows the cursor ("sao drag ko theo vị trí chuột"): the pressed point goes EXACTLY under the cursor
    on the view plane through it (a point target: the move is `plane_point(anchor, mouse) - anchor`, so a press a few
    px off the point jumps it under the cursor on the first move; a line keeps the spot pressed under it), depth by
    orbiting as in Blender; Shift + drag is now the push along the normals (the old plain drag, `normal_mm`). The
    plain drag's readout is `free_text`: the height over the scalp first, then the move ("42 mm off the scalp; up
    1.5 cm, left 0.6 cm"); at the guard "at the scalp, 2 mm; ...". HUD row ids `drag` / `push`. Hints in the prompt,
    the HUD, the strip, `ADD_CAP_TIP` and `add_cap`'s message say the same. Accept `tool_drag_follows_the_cursor`
    (0.0 px off the cursor, depth unchanged), `tool_drag_held_by_the_guard` (a plain drag into the head from above),
    `tool_shift_drag_out_along_the_normal`, `tool_shift_drag_held_by_the_guard`.
  - The crown click's cap is a smooth dome ("cap vẫn theo form đầu à?"): `shells.dome_fit` (axis-aligned ellipsoid,
    linear least squares A x2 + B y2 + C z2 + E y + F z = 1, no x term for a scalp about x = 0, so twins stay exact;
    a sphere if the fit is not an ellipsoid) and `dome_cap_sections` (radii grown by bisection until `DOME_COVER` 0.95
    of the scalp is `DOME_HEIGHT_MM` 15 under it along the centre's rays; each grid point on the ray through the old
    quick cap's foot, `_cap_feet`, shared with `quick_cap_sections`). Tried and dropped: a fixed centre (the scalp's,
    a third down) gave radii 6.5 x 33 x 8 cm and points up to 20 cm off; scaling the radii instead of growing them, or
    clearing 100 % of the scalp, put the dome 40-60 mm up (a few hairline points drive it). Helen, t184's crown:
    points 3.6-42.6 mm over the scalp (median 22), none at the guard; base / bangs p95 34.4 / 10.17 against the lifted
    scalp's 34.93 / 9.36 (t184 31.19 / 9.69), reported by accept `cap_dome_fit_report`, not held. Seeded (migrated)
    caps keep the lifted scalp: the cap step's `cap_*_p95_as_t184` are unchanged (28.24 / 8.11). D4's draw step now
    draws on the dome cap: hair_bang_11 1.69 cm max, 0.77 mean, 0 under the scalp; layers stack 25.3 / 29.1 / 35.5 mm.
  - The dome cap's rings are round plane cuts (the user, 2026-12-12, after a screenshot of wavy, not round loft lines;
    sandbox `t194_round_rings/`, `probe.py`, `rings_before_after.png`): rings through the feet copied the hairline's
    wobble (Helen: out of plane sv3 / sv1 0.10-0.12, ring 3's radius 8.3-12.8 cm, gaps 4.05-8.27 cm). `_dome_ring`
    fits a plane to each ring's feet on the dome (least squares; normal kept in the y-z plane when the dome's centre is
    on x = 0), cuts the ellipsoid (an ellipse in the plane's axes, `(w - w0)^T M (w - w0) = s`), puts the ring's
    points evenly by arc length from the back (the azimuth nearest +-pi about the ring's centre), the same way round as
    the feet, then copies j to points - j mirrored so twins are bit-exact; a plane missing the dome keeps the feet.
    Helen: every ring flat (1e-15), gaps 6.06-6.19 cm on ring 3, twins 0.0; base / bangs p95 33.44 / 9.78 (dome through
    the feet 34.40 / 10.17, lifted scalp 34.93 / 9.36, t184 31.19 / 9.69). The last ring is no longer the hairline: its
    nape point is 19 mm past the scalp's edge (the guard does not hold past the hairline, by its rule); ring 4's front
    point sits just over the forehead's hairline with its normal nearly up, so a Shift push of 8 cm leaves the scalp
    sideways and ends in front of the forehead (accept `tool_shift_drag_past_the_hairline`, a report: the guard knows
    only the scalp; the guard check now pushes ring 3's side point). D4's hair_bang_11 on the new cap: 1.5 cm max,
    0.95 mean, 0 under the scalp; traced 2.0 / 1.44 cm.
  - `loft_tool.guard_path` (with `guarded_grid(start=)` in every drag): a move is cut where it first goes under the
    guard over the scalp (`GUARD_PATH_STEPS` 64, then bisection). The 3-pass lift alone let a point pushed through the
    head come out on the far side, past the hairline, unheld (the test dome: 25 cm in, 52 mm under).
- Hair rig export at Publish (v0.4 W4, plan block "W4 export"; `rig_usd.py`, `grooming_rig.export_files`, node
  `PUBLISH_RIG_FBX`): P2's refusal comes before anything is written; the three files ride the publish's StagedFiles.
  The rig USD is our own writer (Houdini's UsdSkel needs S-SKEL's fixes), faces reversed whole so the FBX and the USD
  give Blender the same loops. The point-order table hashes the faces a shot's SOP holds after the anim round trip
  (`faces_after_anim`: each face from its last corner), not the rig mesh's: check any change to face order with
  `accept_w4_table.py` on a real Blender anim cache. Each lock's mesh is named after its chain base (`cook_weights`),
  so only Rename bones renames it. ROP FBX Character Output needs `cliprangemode` off for a rest pose.
  `export_meshes` reads the rig mesh's vertices in bulk (t199 OL17 / OL18: one hou call a vertex was 3.4 s of each
  Publish on Helen): `_vertex_tables`, uv / groom_id read as Float64 (the floats `attribValue` gave), the vertices put
  lock by lock, then prim by prim. A polygon's own vertices keep their bulk order, which is its vertex order only
  because VEX_RIG_MESH adds them in order: a node before rig_weights that reorders a polygon's vertices (Reverse) needs
  a change there (`tests/test_grooming_rig_export.py` holds main's per-vertex read as the reference).
- Shot from the rig mesh (v0.4 W5 network, plan block "W5 network"; `apps/houdini/grooming_shot.py`, region
  `_shot_net` after `_rig_bones_net`): input 3 is a rig mesh when it carries `groom_id` (RIG_TOPO's detail
  `rig_input`; a packed USD input is unpacked with that primvar first). The rig branch sits behind the switches that
  took the rest groom where the piece deform refuses the input (`groom_deform_ok` / `deform_ok` input 0 =
  `groom_rig_ok` / `disp_rig_ok`, whose input 0 is that same rest geometry), so a v0.3 shot cooks byte for byte what it
  cooked: never wire the rig branch in front of the piece deform. `rig_rest_frames` (Python SOP on RIG_MESH) gives
  every lock of the frozen record its rest ring frames (`shot.frames_of`) as a polyline; `RIG_SHOT` (RIG_TOPO, rest
  frames, ANIM_SCALP) matches once per input change (cached per node session id by a signature of the faces and
  groom_id) and writes this frame's frames in the same layout. Strands bind once at rest (`VEX_SHOT_BIND`: station
  along the rest centres, offsets over width / depth, along the normal; the scalp prim and uv of the root) and are
  rebuilt per frame (`VEX_SHOT_DEFORM`); the root zone blends from the scalp-carried place to the tube's, sizes by
  lock kind (`shot.lock_kind` from the group's then the lock's name words; `shot.ROOT_ZONES`: back / base 10 % of the
  strand over 10 %, bang 3 / 9 cm provisional, said per lock in the node info). Roots come from the animated scalp,
  never the rig mesh. A lock that does not match stays at rest carried rigidly by the skin at its root (rest without a
  good scalp). Read input geometry in a Python SOP from `sop.inputs()[0].geometry()`: `geo.freeze()` then
  `geo.clear()` empties it. Panel: `adapter.shot_status` (the line, not an error; `deform_problem` refuses a rig input
  only when no lock moves). Checks: `tests/test_grooming_shot_net.py`; hython `tests/houdini/grooming/accept_v04_shot.py`
  (one shot a process; `accept_v04.py --anims <t136_clean_anim/out>` runs sh025 / sh020 for items 8-11 and 14).
  Ring frames (`shot.frames_of`): the normal is the tube's centre-line tangent, the width axis side 0 made square to
  it (S-ROOT's frame, t197). From the ring's own points the normal wobbled where the root ring deforms near the scalp,
  and the root zone turns with that frame: hair_bang_11 sh025 f45 stepped 1.69 x its tube's move (1.03 with the
  tangent). A root is the bound scalp quad's bilinear place (`primuv`); where that quad bends out of plane (the neck
  under the back hair, sh025 f29-32, 0.9-1.2 cm) Houdini's `xyzdist` reads it up to 0.16 cm away, and snapping with
  `minpos` (on the quad or a Divide copy) disagrees with `xyzdist` too (t197: 0.069 / 0.094 cm): a question of how
  item 8 measures. Decided (the user, 2026-12-13, "Đo theo mặt đang bám"): item 8 measures each root against the
  scalp face it is bound to (`accept_v04_shot.ROOTS_VEX`: the rest root's face and uv on the rest scalp `IN_SCALP`,
  as `VEX_SHOT_BIND` binds it, then `primuv` on the animated scalp), not `xyzdist` to the animated scalp; the
  nearest-surface reading is kept in the shot JSON as `roots_nearest_surface`. The shot code is unchanged.
- Sim fallback (v0.4 W6, P11 (a): the hook only, no Vellum built; plan 5.6). A lock's `motion` (schema 18) is Rig mesh
  (W5's follow) or Houdini sim, set lock by lock (never inherited) in Properties › Settings, section SHOT, a Motion menu
  row (`motion.MotionMixin`: `motion_props`, `set_motion`, one undo step "MONO Grooming: Motion Houdini sim on …";
  the row is a `_SettingRow` built outside `_setting_rows`, so a change rebuilds the page; Details says whether input 4
  is wired). Network, after RIG_SHOT in `_shot_net`: `sim_guides_rest` (Python, `cook_sim_rest`) + `sim_guides` (prim
  wrangle `VEX_SIM_GUIDES`) -> `SIM_GUIDES` -> **output 4 "Sim guides"**: one polyline a sim lock, its root point on the
  scalp (bound at rest by `xyzdist` on IN_SCALP, `primuv` on ANIM_SCALP while `deform_ok`) then its R ring centres
  (RIG_SHOT's this frame; a lock RIG_SHOT lacks: rest carried by the root's skin frame), point `rest`, `pin` (1 on the
  root), prim `lock_id` / `name`. **Input 4 "Sim guides"** (0-based 4, the 5th: a subnet has 4, so `build()` wires
  `IN_SIM` after `createDigitalAsset` and adds its `inputlabel` line to the DialogScript; `inputs()` of an inner node
  shows nothing for it, `inputConnections()` does): `RIG_SIM` (Python, `cook_sim`) rewrites each sim lock's frames in
  RIG_SHOT's layout from its simmed guide (`shot.sim_centres`: same point count read point for point, else resampled
  at the guide's arc shares; `shot.sim_frames`: centres from the sim, normal = the centre line's tangent, width axis =
  RIG_SHOT's (else rest's) turned by the smallest rotation, section = rest's), and switch `rig_sim_wired` (input 4
  wired?) feeds both shot deforms: nothing wired = RIG_SHOT itself, so W5 cooks as before. Roots stay the animated
  scalp's (W5's rule): only the tube's frames change. A sim lock with no usable guide follows the rig and the line says
  so (`shot.sim_lines`, appended to `rig_line` / `rig_info`; detail `sim_following`, `sim_locks`). Only with a rig
  mesh wired as W5 reads it (the sim replaces the rig follow, not the piece deform). FX recipe: Object Merge of
  `<node>/SIM_GUIDES` (no cycle) -> Vellum hair constraints, pin group `@pin==1`, Match Animation on -> Vellum solver
  -> into input 4. Checks: `tests/test_grooming_sim_hook.py`, `tests/test_grooming_motion.py`; hython accept item 12
  (`accept_v04.py --only i12 --sim-base <main build>`, `accept_v04_sim.py` modes base / nosim / pass / moved / vellum).
  No build is byte-stable from run to run here either: main's own sh025 cold cook gave lock 40 one of two ways in 1 of
  4 runs, so "unwired = main" is graded lock by lock against any of three base runs (`SIM_BASES`), and the frame cook
  in a run alone (five hythons at once read 2.5 s for a 0.6 s frame).
- Motion Modelled mesh per lock (the user's ask, 2026-12-14, "làm lựa chọn mesh gốc từng lọn"; plan 5.6b; t210): a third
  Motion value `config.MOTION_MODELLED_MESH` ("modelled_mesh"; menu order Rig mesh, Modelled mesh, Houdini sim, stored
  by name). Helen's hair back renders strands blended with the modelled card mesh, so those strands ride the card that
  renders: v0.2b's piece deform on the lock's own animated card piece, plus W5's root zone (P7 by kind) on the animated
  scalp; every other lock keeps its rig tube. The cards come in on input 2 BESIDE the tubes: a face with groom_id off
  (0, 0) is a tube, the rest are cards (`VEX_MM_CARDS_ONLY`), matched to the rest hair mesh per mesh name, point for
  point (`modelled.card_points`; unnamed on either side = one mesh by count). So the Blender add-on's anim USD carries
  both as long as the card meshes stay in the exported hair collection beside the rig mesh: no add-on change.
  Network (`_mm_cards`, `_mm_branch` in build_hda): `MM_LOCKS` (Python, `cook_mm_locks`: count, ids, blast group, zone
  arrays per lock id) gates everything by `MM_ON_EXPR`; `ANIM_CARDS` (Python, `cook_cards`: cards in rest point order,
  detail `mm_ok` per lock id and the status per lock) -> `mm_piece_fit` / `mm_piece_fk` (v0.2b's VEX on ANIM_CARDS);
  per output (`groom_mm` on GROOM_REST, `disp_mm` on hair_cache) the modelled strands are blasted, captured
  (VEX_PIECE_U), bound to the rest scalp with their zone weight (`VEX_MM_BIND`, rest only), deformed (VEX_PIECE_ROOT /
  _DEFORM), zoned (`VEX_MM_ZONE`: scalp-carried with the piece's rotation at the root, mixed by rs_w) and put back into
  the rig path's strands by prim (`VEX_MM_PUT`, only where mm_ok). RIG_SHOT (input 3 ANIM_CARDS) drops modelled locks
  from its tubes (skin-carried unless the put replaces them), adds `modelled.lines` to rig_line / rig_info and
  `mm_following` to rig_moving (RIG_SIM too). A packed USD holding tubes and cards passes ANIM_HAIR's count check: the
  deform switches read `MM_DEFORM_OK_EXPR` (ANIM_HAIR ok AND NOT `mm_topo`'s rig_input; `mm_topo` cooks RIG_TOPO only
  with a modelled lock), so such an input takes the rig path only when some lock is on Modelled mesh; without one it
  still goes v0.2b for every lock (main's rule, a known follow-up). A lock whose card mesh is missing, recounted or not
  a number stays at rest on the skin, one line in the node info. Checks: pytest `tests/test_grooming_modelled.py`,
  `tests/test_grooming_motion.py`; hython `tests/houdini/grooming/accept_v04_modelled.py` (run / compare; numbers in
  the plan block). Panel: the user's pick B of t210's mockups (2026-12-14): the Motion menu and one line under it
  (`MotionMixin._motion_note` -> props `motion_note` (text, warn), `ui._motion_note`, objectName `MotionNote`), read from
  the last shot cook: `shot_status`' "modelled" {id: (code, why)} reads ANIM_CARDS, which RIG_SHOT has just cooked, so
  nothing extra cooks. A following lock's why is its card mesh's name (`modelled.lock_status`); the line names it and
  the root zone by lock kind (`modelled.note`, `zone_words`); WARN with a triangle-alert icon when input 2 has no card
  (never colour alone); a Houdini sim lock gets a line too, Rig mesh none. The row's hairline moves under the line
  (row property `noted`). Grabs and the contrast pairs: t210 `grabs/`, pytest `tests/test_grooming_motion_note.py`.
  Frame cost (W8 F3, t220; the W8 check measured 1.66 s a frame on sh025 with 20 Modelled-mesh locks, item 11 allows
  1.1 s): a mixed input 2 is mostly cards (Helen: 196,202 card points, 780,000 of RIG_TOPO's 832,000 corners), so
  `rig_tubes_only` / `rig_tubes_points` drop the faces `_build_mesh` leaves out (every corner groom_id (0, 0), point
  attribute first) and, once one went, every point no face uses BEFORE RIG_TOPO: the kept mesh, its point order and
  P[keep] are what they were, only RIG_SHOT's signature differs. ANIM_CARDS made its 196,202 points with
  `createPoints([Vector3()] * n)` (0.41 s a frame): `_blank_points` merges a kept geometry of n points; its rest side
  (P, names, piece points) and the name match (`modelled.card_index`) are kept per node while inputs 1 / 2 have not
  cooked again (`cookCount`) and input 2's names are the same. `mm_piece_samples` (rest only) empties the windows of
  the locks not on Modelled mesh before `mm_piece_fit` (the back locks hold 1.5 M of 1.67 M window entries: the fit
  itself is v0.2b's cost and is left as it is). Output 1 byte-equal to main on sh025 / sh020 (10 / 6 frames), all rig
  mesh too (lock 40's known cold-cook variant aside). Timed by accept_v04 item 16's `i16_<shot>_frame_cook_modelled`
  (`mm_time_row`: `--back --no-ref`, frames 11-20, alone after the other runs). `cook(force=True)` on a wrangle reads
  0 s: time a frame through output 1 (`GROOM`), per node with `hou.perfMon` (sandbox t220 `prof.py`).
  Frame cost, second round (W8 re-check, t224, 2026-12-15: main read 1.07-1.37 s on sh025 at 22-42 % CPU load, the
  builder's 0.80 s on an idle machine; #166 changed no node): a prim wrangle that writes points with `setpointattrib`
  has them applied one by one. `groom_rig` (the shot deform, `VEX_SHOT_DEFORM`, 3.4 M points) took 0.40 s of the frame:
  now `<prefix>_prep` (prim: per strand `rs_mode` / tube / skin frame, `SHOT_FRAME_PRIM_ATTRIBS`, taken off by
  `_clean`) and `<prefix>` (point wrangle, the same operations in the same order, so the same bits), ~0.03 s; the prep
  also leaves out the strands of a Modelled-mesh lock whose card is there (spare input -1 = ANIM_CARDS' `mm_ok`), which
  `<prefix>_mm_put` replaces point for point anyway. `_mm_put` the same way (`_put_prep` names the source strand
  `mm_put_mp`, a point wrangle copies, `_put_clean`): 43 -> 13 ms. `rig_tubes_only` marks `rig_card` and a Blast
  (`rig_tubes_cut`) removes, `rig_tubes_clean` takes the attribute off: VEX `removeprim` was 68 ms, now ~9. Display
  path (`disp_rig`, `disp_mm`) the same nodes. Output 1's points (f11-20, both shots) bit-equal to
  one of main's own two run-to-run variants, which differ on lock 40 only; `disp_rig_ok` equal (sh025 f15 only). Left: `mm_piece_fit` ~0.12-0.17 s
  (its windows' arrays cost ~38 ms to bind even with a `return` first; shuffling its 960 working points over the
  chunks gave nothing); input 2's own nodes in the scene (USD unpack + hair, ~0.24 s). A Blast in place of `removeprim`
  is slower where few prims go (`mm_cards_only` removes the tubes only: 23 -> 40 ms): kept as VEX there. i16's frame,
  3 runs each, interleaved: sh025 main 1.37 / 1.14 / 1.07 s -> 0.51 / 0.62 / 0.64 s, sh020 1.08 / 1.08 / 1.10 ->
  0.61 / 0.60 / 0.64 s; first frame ~11 -> ~8 s.
- Pen lock (D8, P3; the user's pick A of three mockups, 2026-12-12; sandbox `t195_pen/`, mockups there): a MODE of
  Draw on a shell, not a tool of its own: `ToolRecord.pen`, O in Draw (`points_keys.pen_key`) or the toolbar's Pen toggle (`TOOLBAR` "pen", Houdini's own bar: no Qt panel changed). The pure
  part is `shell_draw.PenLock`: the first click is the root by D4's rule (`ShellStroke.root_at`; a click missing the
  shell but on the scalp roots there), each next one lands on the picked shell at its layer, then the other shown
  shells, past the edge on the view plane through the handle before it (`past_step`); `move` / `remove` (the root
  only last) / `set_surfaces` (- / + between clicks); `handles()` applies the guard to every handle but the root. The
  viewport side (`grooming_shell_draw_state.pen_*`): a press within `PEN_GRAB_PX` of a placed handle grabs it (drag
  moves, Ctrl + click removes), else places one (a drag right after moves the new one), a second press within
  `PEN_DOUBLE_S` where the first was finishes, and the state's own double-click event too; Enter finishes, Backspace
  takes the last, Esc (`escape`) cancels the lock in progress before it ends Draw. No right-click menu for the Pen.
- A pen lock keeps EXACTLY the clicked handles: `grooming_adapter.pen_lock` -> `draw_lock(exact=True)` (no
  `stroke_handles` refit; under `HANDLES_MIN` the same curve at 4 equal lengths, `drawn_handle_count`; at most
  `HANDLES_MAX` clicks), root snapped to the skin. Its Mirror X twin (picked shell Mirror X, or a twin shell by
  `mirror_of`; none for a root within one width of x = 0) is `PenLock.twin`: the handles mirrored, NOT put back onto a
  surface: a Mirror X shell and its twin are exact mirrors, and projecting onto the layer in hand moved the handles
  placed before a + by 5 mm (t195). Lock and twin are one undo step "Pen lock" (`hou.undos.group` around two
  `draw_lock` calls: the inner groups merge). `PenLock.dip_mm` reports a curve that dips into the skin between two
  handles (the guard holds handles, not the Catmull-Rom between them); the state says so on the line.
- Pen accept (`accept_shells.py --only pen`, Helen t195 copy, the crown click's dome, perspective stand-in camera):
  every gesture through the state's handlers (5 clicks, Ctrl + click, Backspace, drag, +, Enter: the clicked handles
  kept to 0.0 mm, twin mirrored to 0.0 mm, one undo step for both, one undo removes both; double-click; Esc writes
  nothing). hair_bang_11 by 6-8 clicks on its spine's pixels, best of layers 0-15 mm: front 1.29 cm max / 0.54 mean
  (worst of the 12 tries 1.97), 3/4 view 1.43 / 0.90 (layers 0-5 under 2.7; at 15 mm up to 3.75), 0 under the
  scalp in every try.
- Pen keys (lead 105 relaying the user's GUI try, 2026-12-12): P never reached the state: in the Scene Viewer it is
  Houdini's `h.pane.gview.operation_parameters` (the floating parameter pane). Enter (`h.pane.gview.accept`) and
  Backspace (`h.pane.gview.operator_menu`) are Houdini's there too. Read what a key does in
  `$HFS/houdini/config/Hotkeys/HotkeyDefaultBindings.json` (contexts h, h.pane, h.pane.gview and its children; hython has
  no `hou.hotkeys`); free plain letters there in Houdini 22: B I L M O U Z (B, I, L, U are the tool's). The Pen is O,
  and O / Enter / Backspace go through the points state's application filter (`VIEWPORT_QT_KEYS`,
  `points_keys.pen_viewport_key`; Enter / Backspace only while a pen lock is in progress) like I / T / R / E; the
  state's onKeyTransitEvent keeps them for tests. Not checked in the GUI. The Shell tool's keys had the
  same problem (lead 105, 2026-12-12): Houdini 22 binds P (parameter pane), Enter (accept), Backspace (operator menu)
  and Del (delete) in `h.pane.gview`, a state's onKeyEvent never saw them. While the Shell tool is on the filter takes
  all four (`points_keys.shell_viewport_key`, checked before the Pen's) and hands them to `grooming_loft_state.key`;
  the keys stay P / Del, so HUD and tooltips are unchanged. Not checked in the GUI.
- The Pen without a shell (the user, 2026-12-12, "Có, không cần khung"; replaced the "Pen needs a shell" hint the
  same day): `PenLock(picked=None)` (`free`): the root by the scalp alone (hit, else nearest to the ray within
  ROOT_RAY_NEAR_CM), each next click on the view plane through the handle before it (`past_step`, `where` "plane", not
  drawn dashed), never on a shell that is merely shown; `move` of a handle on the view plane through itself; the
  guard as with a shell. The points state routes Draw's mouse to the Pen whenever `pk.STATE.pen` is on
  (`_mouse_draw`); Show shells does not matter. `pen_blocker` says only "Pen needs the scalp" (no scalp wired; the
  HUD's `pen_need` template). - / + say `shell_draw.PEN_NO_LAYER`, the HUD's Layer row reads "needs a shell". Mirror X
  twin: `has_twin` without a shell = `shells.scalp_symmetric` (the dome's rule, mean x within MIRROR_ON_CM), the
  handles mirrored; not symmetric and the root off the middle: no twin, the message says so. `scalp_surface` is kept
  by the arrays `scalp_mesh` keeps (it is read on every hover now).
- Accept (`--only pen`, t195, perspective stand-in camera): `pen_without_a_shell` (Cap 1 hidden, then none picked):
  5 clicks on the view plane, Ctrl + click, Backspace, a drag from a side view moves a handle ~3 cm in depth, + says
  layers need a shell, Enter: one undo step with the twin (Helen's scalp is symmetric), root 0.11 mm off the skin (with
  a shell 0.003: the scalp's hit, not its closest point), one undo takes both. hair_bang_11 without a shell
  (`pen_bang_11_no_shell`, front clicks then drags onto the spine's pixels): front then one 3/4 pass 3.42 / 2.41 cm (a
  3/4 drag moves a handle in its own view plane, so only part of the front view's depth error goes); front, 3/4, front,
  3/4 0.63 / 0.44; front then side 1.4 / 0.85; 0 under the scalp in all 9 tries. Not checked in the GUI.
- Hair shells, L3 Helen from clicks (lead 105, 2026-12-12; spec L3 row and section 12; hython
  `accept_shells.py --only l3`, sandbox `t196_l3/`, numpy probes `p_cap*.py` / `p_back*.py` there): t184's cap and back
  sheets made again through the Shell tool's own handlers (`grooming_loft_state.mouse` / `key`), orthographic stand-in
  views (front, side, back, top, and "turned": a view orbited so a drag lies on the screen).
  - Cap, 6 gestures / 4 undo steps: the crown click (from the top view: from the front it lands on the forehead and
    the dome comes out 31.8 / 9.6 instead of 33.4 / 9.8), Shift + drag ring 4 and ring 3 out 10 mm each, click + Shift
    + click ring 4's front two points, drag them (Mirror X: three) down 8 cm. Base / bangs p95 33.44 / 9.78 (dome) ->
    29.81 / 7.24 -> 29.81 / 7.66 mm, t184 31.19 / 9.69: inside t184 + 0.5 mm. hair_bang_11 0 % past the shell, but
    9.4 / 3.4 / 2.3 mm off at 20 / 40 / 60 % (section 15 asks <= 2 mm): the lock starts under the dome near its root.
  - Back, two quick sheets (a line drag across the nape in the back view, a drag down to the length in the side view)
    and 20 / 22 gestures (inner / outer, 42 undo steps, 34 views turned): 17 point drags each onto t184's sheet (rows
    0-5, columns 0-2, Mirror X moves the twin; the bottom middle is where the drag down put it), then 4 Shift + drags
    (outer row 4 -10 mm, point (2, 0) -20 mm, row 5 +5 mm; inner row 5 +10 mm) found by a greedy in numpy. Back p95
    13.79 mm (p50 6.4, max 16.1), t184's sheets 13.8: under 14.5. The root row stays on the skin, 1.9 / 3.1 cm from
    t184's nape line (which lies under the guard): every point on t184's sheet leaves p95 at 17.6. Rows' middles, row
    scales or corners alone leave 25-42 mm: the quick sheet's rows are the nape line's shape moved down, and the back
    hair needs each row's own curve, so most points get a drag.
  - What was missing or awkward (follow-up candidates): no "Ctrl + drag down from a section -> new sheet" (spec section
    3), so the second sheet is its own nape line drag; no gesture bends a whole row (a row's curve takes three point
    drags); a point behind its own sheet's surface cannot be picked, the press takes the nearest line and moves the
    whole row (the harness orbits until the point is seen); a Shift + drag of 5 mm in a view the normal faces is under
    the 3 px drag start (done from the side); with Mirror X the twin of a point on a side view is one pixel (drags
    from above or behind).
  - Pen on hair_bang_11 with the L3 cap there too: two caps over one crown spoil each other's trace (the other one is
    hidden while each traces). Pen on the crown click's dome: front 1.29 / 0.54 cm, 3/4 1.43 / 0.90; on the finished
    L3 cap: front 1.86 / 0.52, 3/4 3.63 / 1.05 (over D4's 3 cm: the bang pulled down 8 cm leaves the 3/4 view's
    clicks a layer that is not where the lock is); no shell: front + 3/4 3.42 / 2.41, front, 3/4, front, 3/4 0.63 /
    0.44, front + side 1.4 / 0.85 (max / mean).
- Lock edge fill (t202, 2026-12-13, the user's report: hair_base_17's strands sit inside the made mesh's outline on both
  sides; sandbox `tests/t202_edge_fill/`). What cost the width, hair_base_17 measured, hair max-min across the width over
  lock_width in 4 mm slabs at 0.27-0.71, one hython a configuration (`py/b17.py`; the lock cache lives in the process,
  so toggling effects in one session read stale strands):
  - root_spread's ranks `(r + 0.5) / m`: the outer strand of each strip sits 1 / m of the half width inside (137
    strands, m 12): 0.915 before any effect. Now each strip's two outer ranks move onto the edge, eased in by the strip's
    size (`config.EDGE_RANK_M` (2, 6), smoothstep of m): every outer strand of a 3-strand strip on the edge read 1.45 x
    the mesh width by mass on the fringe (hair_bang_15, 10 strands); (3, 8) left hair_bang_01 / 11 (22-24 strands) at
    edge reach 0.87. The other ranks keep their places, so note 60's shared lines stay.
  - Clump (hairclump pulls a strand to its clump's centre, inside the lock at its edge): 0.915 -> 0.858 alone. Now
    `fx_clump_edge` (`VEX_CLUMP_EDGE`, after the clump levels, before `fx_clump_tip`) scales the clumped offsets per
    stretch (`CLUMP_EDGE_BANDS`) and direction about the section box's centre (`CLUMP_EDGE_SECTORS`, box units) along
    their own direction by the hair's farthest reach before Clump over after it, at least 1, at most `CLUMP_EDGE_MAX`,
    never past the section box (union of `sec_box` drawn / mesh): without the cap hair_base_03's tip read tip_end_wide
    1.51 and the fringe bulged. The root fan is left as Clump made it and the scale eases in over the next
    `CLUMP_EDGE_ROOT_FADE` of the strand: eased in over the fan, Goat measured hair_top_26 read 1.43 its mesh's width
    at tenth 1 (width_bulge, limit 1.4; 1.34 now). Scaled per side (width, depth apart) instead of per direction it
    read the same.
  - Both pushes (Section's ring scale, `sec_rho` over the new `sec_rho0`, and fx_clump_edge) ease out towards the tip
    over `config.EDGE_TIP_FADE` (0.7, 0.85) of u: the lock narrows there, and Helen measured hair_back_04 read 0.305
    outside its mesh at 0.8-0.9 (limit 0.30; Section's scale alone 0.298, Clump's alone 0.288, main 0.277; 0.280 now).
    (0.75, 0.9) gave the edge 0.001 and outside 0.289.
  - Section shape on a measured lock (polar ranks, rho = sqrt((r + g) / msub), 3-4 strands a sector): with the two above
    fixed, 1.00 -> 0.87. Now every ring of a sector is scaled so the outer one sits at `config.EDGE_RHO` 0.97 of the
    shape's radius (same easing). Moving the outer ring alone, onto the edge, failed accept: hair_bang_11's star bare
    cells 0.022 -> 0.065 (a bare band inside the ring) and the star's hair outside its made mesh 0 -> 0.017 (limits
    0.05, 0.01); scaled to 0.97 they read 0.044 and 0.009.
  - Main b9f2d7fa: all 0.812 (Section alone 0.907, Clump alone 0.858, neither 0.915). This branch: all 0.932, slabs
    0.89-0.96 (Clump off 0.939, Section off 1.002, neither 0.999 before the tip fade); depth 0.863 -> 1.01. Frizz,
    tilt, length: 0. With the outer ring ON the edge it read 0.965, but failed accept (above).
  - grooming-check `lock_edge_reach_low` (at least 0.90): hair p1-p99 across the width over the same of an even fill of
    the mesh section, body rings. Over the hull's own width it read a measured lens 0.77 whose hair reaches its edge
    (a lens is thin at its ends). fill_w (p5-p95) did not see the edge: hair_base_17 read 1.15.
  - grooming-check before -> after (lowest edge reach; locks >= 0.95): Helen fresh 0.746 -> 0.976 (35 -> 53 of 53);
    Helen measured 0.695 -> 0.807 (30 -> 41; its measured lenses have few strands at their pointed ends); Goat fresh
    0.647 -> 0.738 (45 -> 61 of 68); Goat measured 0.490 -> 0.588 (17 -> 30). Every check that passes on main passes
    (Helen measured lock_outside_worst 0.277 -> 0.280, Goat measured width_bulge 1.23 -> 1.34); uncovered (Helen fresh)
    and fill_w_low (Goat fresh) go from fail to pass. accept_v03 --only fx,check: the same two fails as main.
  - `CACHE_NET_VERSION` root-spread-7 and edge-3, edge-4 with the blue noise below.
- Blue noise in Section (t202, the user's ask 2026-12-13 "why is it not even"): with the strip ranks a measured lock's
  strands sat quasi-randomly in its section (hair_base_17 nearest-gap CV 0.61-0.69; a random fill 0.55-0.59, Lloyd 0.07),
  and Clump did not cause it (Clump off: 0.62-0.66; Clump never moves a root). Now `fx_section_rank` lays the lock's
  strands on a sunflower (Vogel) spiral, slot k at rho sqrt((k + 0.5) / n), th k x the golden angle
  (`config.SECTION_BLUE_NOISE`; off = the strip ranks above): CV 0.16-0.19. Strands keep their order: sorted by their own
  radius into rings of consecutive slots (sqrt(n) / 2 rings), each ring matched by angle with the rotation that moves
  them least. Outer slots at `BLUE_EDGE_RHO` 1.0 of the shape all along the lock; a spiral eased to 0.92 by the tip left
  hair_back_05's outer cells bare (section_bare_over_even 0.12, limit 0.05; now -0.02). By the root it starts at
  `BLUE_ROOT_RHO` 0.92 and grows over `BLUE_ROOT_FADE` (0.1, 0.2) of u: without it Goat measured hair_top_27 read 1.41
  its mesh's width at tenth 1 (width_bulge, limit 1.4; 1.36 with it). hair_base_17 edge reach 0.943 (max-min).
- Clump stays on by default (t202, 2026-12-13): the user asked to try it off. With blue noise, hair_base_17's spacing read
  gap CV 0.15-0.20 off against 0.30-0.31 on, but off Helen fresh hair_base_03's tip read 1.53 its mesh's width
  (tip_end_wide, limit 1.5; 1.42 on) and Goat fresh maxseg_p95 2.11 cm (limit 2); the user's call: Clump back on.
- Roots in order across the lock (t202, the user's ask 2026-12-13: strands cross on their way from the root):
  root_spread still works out each strip's (s, t) places, then (`config.ROOT_ORDER`) hands the strips' places out
  over the whole lock in the order of the roots' offset across it, each place's s with its own t; each strip keeps its
  two edge strands. Close pairs that swap sides from the root to 0.3 of the lock: Helen hair_base_03 45 % -> 20 %,
  hair_back_17 fresh 43 % -> 26 %, Goat hair_tail_06 42 % -> 33 %. Tried and dropped: a plain rank over the lock
  (2 strands on the edge instead of 2 a strip, s paired with a new t: Goat fresh hair_tail_06 fill_w 0.709, Helen fresh
  hair_back_17 fill_d 1.64); handing out the edge places too (a stretch's edge went to late joiners: 0.771); half way
  between strip and lock rank (45 % -> 42 %). `CACHE_NET_VERSION` root-spread-8.
- Tip gather (t202, with root order): strand_smooth eases a strand's offset from the spine to `TIP_GATHER` 0.85 of
  itself from u `TIP_GATHER_FROM` 0.94 to the tip. With root order alone tip_end_wide read Helen fresh 1.50, Goat fresh
  1.53 (limit 1.5; main 1.42 / 1.47); now 1.34 / 1.35. 0.8 from 0.9 was too strong: Helen fresh uncovered 0.100, Goat
  fresh tip_width_off 0.604 (limits 0.1, 0.6). Against main 925c79b4 the four scenes keep every passing check but one:
  Goat measured width_mid_off 0.441 -> 0.454 (limit 0.45; hair_top_12, main's lowest_inside lock too). Helen
  measured lock_fill_d_high 1.53 -> 1.46 goes to pass, lock_outside 0.247 -> 0.193.

## Number fields (the user's ask: type as in Houdini)

- Every number field of the panel reads and shows numbers through `tools/fx/grooming/numfield.py` (pure, no Qt):
  a new field must too, never `float(text.replace(",", "."))` or a `,`-grouped format. "1,500" is refused as in
  Houdini (the old panel showed 1500 as "1,500" and read it back as 1.5 on focus out). Constant math is evaluated,
  the field's own unit suffix is taken, a refused text puts the old value back with a red message line.
- Shown: no trailing zeros, no separator, 6 significant digits at most (4 decimals). A field whose text is still
  what it showed writes nothing, so a rounded display never rounds the stored value; a slider drag stores 3
  significant digits, what it shows.

## Node picker and Follow selection (t212, mockup B, the user's pick 2026-12-14: "B, bật sẵn")

- Before, the panel never changed node: `run()` (shelf) re-targeted a floating window only, a docked Python Panel
  stayed on its node for good. Now a node row of its own sits above the menus (`ui._build_node_row`): the node's icon
  and name (a click opens the node menu: every MONO Grooming node by name, its network on the right, the open one
  ticked, then Show in Network Editor), its network (meta), and the Follow selection toggle (accent while on).
  Docked and floating alike. Logic in `node_pick.py` (pure parts + `NodePickMixin`), view in `ui_nodepick.py`.
- A pick goes through `set_node`, which ends Paint / Edit points / Draw lock of the old node first (the message says
  so), then makes the node Houdini's selected and current node (`adapter.select_node`, undo off). Show in Network Editor = `adapter.show_in_network` (select alone, undo off, frame in a Network Editor showing
  the node's network, else the first one moved there).
- Follow selection (pref `follow_selection`, ON by default): the poll reads `adapter.selected_groom_nodes()` (Houdini's
  selection only, nothing cooks) BEFORE anything else, from the idle loop (`_when_idle`). The node selected last
  becomes the panel's; the current node among the selection keeps it; other node types change nothing. It waits
  silently while a mouse button is held anywhere in Houdini (`QApplication.mouseButtons`), a slider drags or a change
  cooks (`ui.change_running`, true from `set_busy`, before the loading line shows); it waits for a tool (Paint, Edit
  points, Draw lock) and says so ONCE ("end Edit points first (Esc)"), then follows at the next poll once the tool
  ends. A deleted panel node goes through `node_gone` before the switch. View state only: no undo step, no node write.
- Follow acts on a CHANGE of the selection only (t213, the user's report: a pick in the menu jumped straight back to
  the selected copy). `set_node` remembers the selection as it is (`remember_selection`), so a pick, the shelf tool and
  opening the panel stand against what was already selected; turning the toggle on forgets it. A panel with no live
  node takes the selection anyway. A blocked switch is not remembered, so it still happens when the tool ends.
- Selection IS undoable in Houdini (hython 22.0.466: `setSelected` adds "Change Selection" entries), so selecting is
  always inside `hou.undos.disabler()`; `clear_all_selected` clears the other networks too.
- The menu's network column is Qt's shortcut column: Qt places it from the base font, so the menu gets a minimum
  width from the sheet's px size (`fill_node_menu`), or the network was cut ("/obj/char_Merma"). No row tooltips:
  nothing is cut, and they covered the rows (t213). Its amber hover in GUI Houdini is every panel menu's (look B:
  `highlight` of Houdini's theme), not a missing style.
- Checks: `tests/test_grooming_node_pick.py` (30: which node, when a switch waits, the menu, the toggle's pref, the
  row). Grabs: sandbox `tests/t212_node_picker/grabs/` (400 / 760 / 1100 x 1 / 1.5, on / off / no node, the menu).
  Not yet checked in GUI Houdini (the user's go first).
- Number limits (W8 finding F2: Density 999999 hung Houdini, -20 was stored). `limits.py` holds every number's hard
  range and the reason, in the units the panel shows; past it the value is CLAMPED and the message line says so (never
  refused, never a dialog; text that is not a number is still refused). A new number field takes its `Limit`
  (`spec["limit"]`, or `limit=`) and says the note with `ui.commit_noted`; a new stored number is added to
  `GroomData.clamp_numbers` (run by every write, so a script or old scene cannot hold one past it). The cook also
  holds strand counts to `STRANDS_PER_LOCK_MAX` / `STRANDS_PER_GROOM_MAX` (`held_factors` in `cook_lock_keys`, via
  the lock's strand factor; `LockInfo.held`), because a valid density on a large area is still millions of strands.
  `cook_lock_keys` is not covered by pytest: check a change there in hython.
  A range in the panel follows what the number MEANS, which a choice beside it can change: Length's `value` is a factor
  (0-5) in Multiply and cm (0-500, `LENGTH_CM`) in Set / Add / Subtract (`limits.effect_limit`), and so is every lock's
  "Length x" setting, which the base Length reads (`limits.setting_limit` with `GroomData.length_mode`). #160 gave all
  four modes the factor's range and Set 10 cm cut to 5. Hython check: sandbox `tests/t223_length_clamp/check_length.py`.
- grooming-check after Measure (W8 finding F3, t218, 2026-12-14; plan block "W8 F3"; sandbox `tests/t218_measure_check/`):
  fresh Helen went 2 / 34 failing -> 10 / 49 after Measure all. Three causes in the tool, one in the check:
  - Non-rail measured locks (Loop without rails, `rail_turn` refused them; 15 on Helen) are laid out again by
    `fx_section`, which drops strand_smooth's root relax: where the card's root end lies behind the skin roots
    (hair_back_03 / 11, spine 1.7 cm up the card) 90 % of strands turned 100-140 deg at u 0.025. `fx_section_relax`
    (prim wrangle after `fx_section`) relaxes the first fifth again as strand_smooth does, ONLY at corners over 40 deg:
    relaxed everywhere it pulled the Goat's hair_top_10 / 11 off their cards (first tenth outside 0.08 -> 0.35).
  - Round 1's path (no rails) took no card cuts: leaning loops at a slanted end read the slant as width (hair_back_20 /
    back_04 11.4 cm at 0.86, their twins on rails 5.6): dmax 4.75, tip_end_wide 2.39, section outside. Now
    `loop_record(cut_tip=False)` keeps round 1's tip but takes the cut sections, and the tip station is never wider
    than the nearest cut (a cut to 2.8 cm then a tip of 5.9 bent 162 strands at 0.98). A tip gather in `fx_section`
    was tried and dropped: it changed nothing on Helen beyond the cuts and thinned the Goat's blunt tubes.
  - The check: Section's outline checks judged rail locks (Section leaves them while every key is the measured card,
    `pack_lock`'s 4th number) against the key at the spine's u by point index: 2.8 radii outside on hair_back_08.
    `_section_checks` leaves those locks out and says how many (the lead / the user to confirm; the mesh checks still
    hold them).
  - Left, with cause: hair_base_08 / 09 kink 64 / 63 deg and turned 0.217 at tenth 8: their card bends ~30 deg a
    station at u 0.85-0.92 while it narrows 2.9 -> 0.8 cm (the KNOWN "base_08 0 -> 134" of round 1); a light blur of
    the whole strand after Section brought it to 49.5 but broke Section's outline checks (0.95 / 0.78), dropped.
    hair_bang_13 edge reach 0.864 (non-rail fringe; main the same). density_off 13.0 fails before Measure too (11.9).
- Open tip (t225, 2026-12-15, the user: Helen hair_base_08's clumps tangled at the tip; sandbox `tests/t225_tip_open/`):
  - A measured lock's LAST handle sets its tip: `Lock.tip_width` / `.tip_depth` (schema 19, None = never set, no JSON
    key), each apart, a SHARE of the lock's own width / depth before its tip (0 a point, 1 as wide, `config.TIP_RANGE`
    0-2). Not a multiplier: the card ends ~0 wide, times anything is still a point. Not cm: a share follows Lock width,
    a copy on another lock and Measure again. "Before its tip" = the widest station past `TIP_BODY_FROM` 0.6.
  - The rule is `logic.tip_gain`, in VEX `tip_profile` (after `edit_section`): the card's own taper is mapped onto the
    new end, so the width eases with no pinch or bulge and the stations before are untouched; a share at or under a
    pointed card's own (0.1 at most) changes nothing, so tip 0 is today's hair; a card that does not narrow eases from
    0.6. It writes `tip_qw` / `tip_qd` + the station `tip_ref`; EVERY reader adds (offset at that station) x q to the
    offset here, per axis: `strand_tip`, `fx_section`, the clump's edge box, the made mesh, the rig mesh. A new reader
    of a measured lock's section must add it too (`VEX_TIP_LIB`). The axes are `tip_a` / `tip_b`, the frame blurred over
    `TIP_FRAME_SMOOTH` 3 stations: the raw frame turns 53 deg at u 0.88 on hair_base_08 and folded open strands (162).
  - Clump: `tip_hold` (full from `TIP_HOLD` 0.3) takes off `clump_tip`'s release toward the point, and turns Preserve
    length OFF on that lock: it dropped the sideways pull at the ends and drew them back up to 3.4 cm. Putting the ends
    back along the lock instead left 0.17-0.20 cm within a clump at 0.85. So there is a small jump between 0 and just
    above it in how tight a clump's last part is (0.048 -> 0.032 at 0.85).
  - The last multiplier of a measured lock (`widths[-1]`, `depths[-1]`) did nothing one could see and follows the handle
    before it (`GroomData.settle_tips`, on load and on every write, `logic.follow_tip`); it is NOT turned into a share.
    `set_section` leaves that handle out and says so; `set_tip(node, {id: share | None}, "width" | "thick", add=)`
    writes. Drawn locks (Tip taper) and mesh locks never measured keep their multipliers.
  - Kept by Detect, Measure again, a handle count change, orphans, publish import, paste shape (measured -> measured);
    a duplicate is a drawn lock, whose widths are baked from the opened profile. Reset shape and Reset width and depth
    clear it.
  - Edit points: the field reads "tip 0.5" when only tips are picked (a tip picked with other handles is left out, the
    tooltip says so); a drag ADDS `TIP_PER_X2` 0.5 for a doubling (`points_keys.tip_after`), falloff never reaches it.
  - Helen hair_base_08, Clump 1 / 0.3 cm / 0.8, between / within clumps in cm at 85, 95, 100 %, median length:
    never set .697/.048, .231/.095, .014/.011, 28.79; 0.25 .757/.032, .414/.026, .222/.022, 28.95; 0.5 .801/.032,
    .568/.025, .458/.020, 28.94; 1 .893/.032, .874/.026, .919/.020, 28.91. An edit recooks that lock only (~0.15 s).
  - Checks: `tests/test_grooming_tip_open.py`; hython in the sandbox's `py/`: `check.py` (numbers against main),
    `keep.py` (undo, reopen, Measure again, Detect, paste), `shots.py` + `draw.py` (pictures). Not in the GUI yet.
- Section guide at the ends, grips on the ellipse (t226, 2026-12-15, the user: "Fix both"; sandbox
  `tests/t226_section_guide/`, `report/end_section.png`):
  - The guide was wrong at the last AND the first handle: t164 cut the made mesh with the handle's plane, which at an end
    lies on the cap (a triangle in the plane gives no cut) and which an open tip's ring leans through (its axes are the
    blurred `tip_a` / `tip_b`: 0.54 cm out of the plane on hair_bang_05 at 1.09), so the cut held part of the section.
    Now `points_view.section_rings` takes the ring itself: the made mesh's points are its rings, one a spine point, in the
    order VEX_DRAWN_CARDS adds them (ring by ring: keep that). `section_cut` is gone.
  - Last handle, width in cm, before / now / strand ends p1-99: hair_bang_05 at 0.25 .37 / .65 / .83, 0.5 .71 / 1.29 /
    1.43, 1 1.36 / 2.58 / 2.66, 1.09 1.46 / 2.81 / 2.88, 2 2.45 / 5.16 / 5.10; closed .01. hair_base_08 at 1 2.98 / 3.62 /
    3.12, closed .07. First handle: hair_base_08 .58 / 1.03, a drawn copy .47 / .97. Between the ends within 3 % of before.
  - The section's "width" is the axis nearest the width axis (within 45 deg), not the longer one: a tip opened in depth
    only had the two swapped, and its width grips would have sat on the depth.
  - The width / depth grips stand at the ends of the ellipse's own axes (`grip_places` on `section_guide`'s centre /
    axes / half: its angle, its offset, a drag's size and tilt), at least GRIP_OUT (1.4) rings from the handle and from
    the ellipse's centre: a small section's or closed tip's stand where they all did before. The tilt ring keeps its
    fixed size. A grip past the viewport's edge slides in along its axis to GRIP_EDGE_PX (14) from it while the centre is
    in view. A drag is measured from the ellipse's centre (`_section_centre`), so a press reads x 1 wherever the grip is.
  - Live sizes are the release's (`_live_shape`): a multiplier; a tip's new share by `tip_size` (the size it has + the
    share added x the lock before the tip, so a closed tip opens too; the old factor was over 0.02: 0.16 cm for 1.29); a
    tip picked with other handles stays; Minimum depth
    raises the depth (`lock_handles`' `depth_min`). Width within 3 %, depth within 10 % of the written one. Known: opening a closed tip draws the angle the
    closed one has until the release (hair_base_08 turns 15 deg then), and narrowing keeps a depth Minimum depth had raised.
  - A drag tick, hython, 1 / 5 handles: guide 0.6 / 2.8 ms, grips 0.2 / 0.4 ms (main the same): `_section_guides` is
    kept until its key changes, a tick asks for it three times. Checks: `tests/test_grooming_section_guide.py`; sandbox
    `py/guide.py` (every handle against mesh and hair), `live.py` (live against written, grips, cost). Not in the GUI.
- Made mesh opens to the hair's root (t227, 2026-12-15, the user: the mesh follows the hair, the hair unchanged; sandbox
  `tests/t227_mesh_root/`):
  - The root oval (where roots grow) takes the widest station of the spine's first tenth x the root handle's factors, the
    made mesh took its first station, where a card tapers to almost nothing: mesh root / oval 0.60 median over Helen's 61
    measured locks (0.36-0.97), now 0.99 (0.88-1.01; a card whose own outline stops short of its box stays short of it).
    Cards not measured 0.80 -> 1.00. A drawn copy already agreed and is the same to the bit.
  - One rule, `build_hda.VEX_ROOT_WIDE_FN` (`root_wide`), read by `root_oval` and by the made mesh: over the first tenth a
    station is raised to the widest from it to the stretch's end. So [0] is the oval and the last one is the spine's own:
    no step. Minimum depth, a card's own extents and centre and a shape's own depth come in over that stretch (`rk`):
    the oval has none of them. Do not copy "the first tenth" anywhere else.
  - `root_fill` (made mesh only): with a root handle at x 1.3-3 the factor falls off while the card widens, which left a
    5-16 % waist the hair has not. Filled over three stretches; a valley of the lock's own (a pinched handle) keeps its
    depth. Past them the mesh is main's to the bit.
  - hair_bang_01, width in cm at 0 / 0.8 / 1.7 / 2.5 / 4.2 cm down: hair 1.25 / 1.28 / 1.32 / 1.40 / 1.59; mesh before .79 /
    1.01 / 1.19 / 1.33 / 1.53, now 1.30 / 1.32 / 1.32 / 1.33 / 1.53. Root x 5: hair 3.53, mesh 2.31 -> 3.81 (oval 3.93).
  - Edit points: the root handle's ellipse and grips read that ring, so they are the oval; a drag shows no Minimum depth
    there (`_live_shape`, k 0), as the oval has none.
  - Reads the made mesh: Mesh display, outlines / Ghost, picking, the drag preview, output 2 "Mesh" and the mesh USD
    Publish writes beside the groom (both open at the root too). NOT the rig mesh (output 3, `VEX_RIG_MESH`, its own copy
    of the section): it keeps the narrow root, left as it was until the user decides. Nothing that makes hair reads it.
  - The hair equals main's to the bit. Comparing by hash: this Helen gives one of three hashes from run to run on main as
    well (up to 1,700 of 6.5 M points, 2.4e-5 cm), so compare sets of runs or points, never one hash of each build.
  - An edit's made mesh cook is main's (70 ms). Checks: `tests/test_grooming_mesh_root.py`; hython
    `tests/houdini/grooming/accept_mesh_root.py <suite> <scene> <out>` (6 of 7 fail on main). Not in the GUI.
- The end of a measured lock whose card is cut on a slant (t245, 2026-12-17, the user comparing a lock's tip with its card;
  sandbox `tests/t245_mesh_tip/`):
  - Cause: the record kept only sections square to the spine. On a slanted end those rings are steps, they cross where the
    spine turns, and a spine that leaves the card (no rails: hair_back_20 / 03 / 11) ended the lock in a square stub.
  - `logic.tip_rings`: from station i0 on the rings are the card's rails cut at equal shares of what each has left; the
    last ring is the card's own end edge. Stored as `model.Measured.tip_rings` (written only when set, schema unchanged),
    on the spine as `tipr_d` / `tipr_n`. Places are offsets in the spine's frame at their own u, so handles, tilt, widths
    and an open tip carry them. Where the square section is off the card (its hull), that goes over the next rings
    ((1 - k / n) ^ 4), or the first ring jumped and turned the strands.
  - Only a lock whose end is wide: over `MEASURED_TIP_END` 0.4 of its widest and `MEASURED_TIP_SLANT` a station long.
    A pointed card keeps its sections (tip rings on 38 pointed Goat locks gave 12 new crossings). Helen 12 locks, Goat 6.
  - Made mesh: the same topology, the rays picked for sections and tip rings together, the ones that cross least
    (`effects_net.tip_ring`, `_strip_crossings`), the card's point always one of them. Hair: a lock on rails follows them
    (t248 below); one without goes by `fx_section` onto the tip rings, by its share through the lock.
  - A record made before has none: the lock keeps its old end until Measure again. NOT the rig mesh (output 3): its rings
    stay square, but it is built on the spine, so t248 moved its end to the middle of the end edge.
  - Where the lock bends tighter than it is wide, sections square to the spine go through each other inside the bend (Goat
    hair_neck_19 / 21, stations 30-32). i0 lay past it (35), so the tip rings start before the first station where a side of
    the sections runs on by less than `MEASURED_TIP_FOLD` 0.35 of the spine's step (`logic.section_advance`, under 0 =
    through each other): the rails go round the bend as the card does. Looked for from `MEASURED_TIP_FROM` on, only on a
    lock that gets tip rings. Four Goat locks move (neck_19 / 21, top_10 / 11; clean as measured), no Helen record.
  - Known: a lock with no tip rings can still cross at a bend (Goat hair_neck_18, hair_top_35 / 36), as before t245. An
    edit can bring crossings back, the rays being picked for the lock as measured: Lock thickness x 1.56 with width x 1.16
    on hair_neck_19 0.07 cm (main 0.15), x 1.8 and over 0.2-0.6; at a slanted end a handle's Width x 1.5, Tip width 0
    (hair_back_11 0.65) or the tip dragged 5 cm (hair_back_20 0.06). Hair outside the made mesh rose a
    little (Helen 12.2 -> 12.5 %), since the old mesh overshot the card; hair outside the CARD fell (18.7 -> 17.9 %).
  - Comparing a lock with its card: pair them by the piece Detect matched, never by the hair's nearest mesh: that paired
    hair_bang_16 with bang_17's card and hair_base_15 with base_06's, and read 1.9 / 2.9 cm where they are 0.1 / 0.2 off.
  - Check: `tests/test_grooming_tip_rings.py`.
- The guide and the strands of a card cut on a slant (t248, 2026-12-17, the user on Helen's hair_back_08: "có 1 lọn vắt
  ngang, có vẻ sai từ phần guide"; sandbox `tests/t248_slant_guide/`):
  - Causes: `loop_record`'s tip followed the middle of what a plane across the lock still meets, so it jumped to the long
    side where the short one had ended, then hooked to the point (40-69 deg); the narrow edge's rails ran on along the end
    edge to the point and took a bundle of strands across the others' ends.
  - `logic.slanted_record`: only for a lock that gets tip rings, the whole record is read again along `slant_rings` (every
    rail at equal shares of what it has left past the last full loop): the spine ends in the MIDDLE of the end edge, the
    rails end on the edge, and the tip rings are made on that spine. The long side lies past the spine's end, so a rail's
    place may have u over 1: `rail_at` (VEX) runs the last segment on straight, frame and scale the end's. No schema change.
  - Such a record's cap share is 1: past the cap share the HDA draws the strands inside out onto the two sides and smooths
    the path, which left the lock hollow (Goat neck) and cut the card's bend. The share 1 also marks the lock for
    `root_spread`, which ranks its strands edge to edge whatever `cross_spread` says (Helen's scene has 0.631:
    hair_back_03's strands reached 0.78 of one side, the corner of its end stayed bare). Other locks on rails still follow
    `cross_spread`, and have that bare edge when it is under 1.
  - `_rail_turn_between`: strands may swing BETWEEN two rail places (a tube curled tighter than it is thick: u runs back),
    which `rail_turn` does not see: Goat hair_neck_19 / 21 and hair_top_10 stay on sections by it. Asked only of slanted
    locks; an unslanted one has the same blind spot, left as it was.
  - Helen: 12 locks change (hair_back 01-05, 08, 11-13, 16, 19, 20), the Goat 6 (hair_neck_17 / 19 / 20 / 21, hair_top_10 /
    11). Largest guide turn near the end 42 -> 16 deg on hair_back_08, 60 -> 8 on 02, 69 -> 27 on 04; 04 and 20 (26) keep the
    card's own bend. No strand crosses the others; 03, 11 and 20 are on rails now. Old records need Measure again.
  - Known: the made mesh of hair_back_13 goes through itself by 0.14 cm in its last ring (its end is a jagged wafer 0.1-0.2
    cm thin), and Goat hair_neck_19's by 0.26 cm (was 0.07) at its Lock thickness 1.56, none at 1. hair_neck_19's strands
    still kink where the tube curls (they did before; turn p95 95 -> 136 deg near the end).
  - Comparing with main: one run in a few of the SAME build moves 11 Helen locks by up to 2.4e-5 cm (21 on the Goat, 1.2e-5):
    run it again before calling it a change; four more runs gave 0.0 on all 49 other locks.
  - Check: `tests/test_grooming_slant_guide.py`.
- The groom USD's layout (F2 / F3, 2026-12-15, `usd_paths.py`; the user's call): every lock is one BasisCurves
  prim at `/groom/<group>/<lock>`, `/groom` (`config.GROOM_USD_ROOT`) the default prim, for Publish and a shot's cache alike, so lookdev binds
  a material on the group and it reaches the hair in the shot. It was `/groom/<lock>` (no compatibility path: grooming
  was not in production). Names: plain ASCII (accents off, any other character `_`, a leading digit after `_`); a
  clash is settled by id, never by the tree's order: a name valid as it is keeps its prim, the others get `_2`;
  locks in no group sit in `no_group`; an excluded lock has no prim but holds its name. The SOP `publish_paths`
  (`cook_usd_paths`) writes the attribute `usd_path` the export reads.
  - publish.json `prims` records the paths by group / lock id; the next Publish compares (`changes_text`) and names the
    renamed and gone prims, before it writes (the panel's first click, `_publish_risks`) and in the result line. A
    note, never a refusal; a renamed group speaks for its locks.
  - Check: `tests/test_grooming_usd_paths.py`, hython `tests/houdini/grooming/accept_publish_paths.py <suite> <scene>
    <out>` (8 checks; hair equal to the node's, lock by lock).
- A published groom in a shot and Cache shot (v0.4 F5 / F6; `apps/houdini/grooming_shot_work.py`, pure part
  `tools/fx/grooming/shot_files.py`; the panel calls them, they hold no UI). Publish keeps in `_grooming/` what a shot
  needs (`stage_kit`, publish.json's `shot`): `rest_scalp.bgeo`, `rest_hair.bgeo`, `regions.bgeo` (the frozen split, or
  the shot would split again and could grow other hair) and the node's hair settings (the parms of a lock's cache key).
  A publish without them is refused with "publish the groom again".
  `bring_in(anim)` makes /obj/<instance>_groom: rest inputs from the publish, the tubes of the anim file by
  `primvars:groom_id` (with the modelled cards when a lock is on Modelled mesh, the cards alone when there is no
  tube), and the scalp: the rest scalp's points are found on the mesh of the asset's UV publishes it was cut from
  (`scalp_source`), that mesh is found in the anim by topology (`match_mesh`: Helen's is `Geo_Head_LOCDUP` there), and
  each scalp point takes its point. Again for the same instance: the same node updated; input 4 (sim) is not touched.
  `check_shot` cooks only the follow a frame (RIG_SHOT / RIG_SIM, ANIM_SCALP), no hair. `cache_shot` writes output 1
  through `CACHE_USD` (hidden parm `cache_path`), the same attributes and prims as Publish, one time sample a file, into
  `.<instance>.<token>.tmp` beside the versions; one folder rename makes `vNNN/<instance>`, so no version exists before
  it is whole. Every cache takes a new version (the loader reads the newest that holds its instance).
  Never cook frames with Houdini's updates on Manual (`solaris_adapter.manual_update`): `cook()` and `geometry()` give
  the last frame's hair again; `_cooking` forces Auto. hython has no scipy. Checks: `tests/test_grooming_shot_files.py`;
  hython `tests/houdini/grooming/accept_shot_work.py <suite> <scene> <project> <out>` (publish -> shot -> cache ->
  loader).
- The Shot page (v0.4; `shot_page.py` Qt-free: rows, states, plan and the controller's `ShotPageMixin`; `ui_shot.py` the
  view): the panel's second page, Groom | Shot. The project's files are read on a worker thread, the scene on the main
  one. A run builds or updates, checks every frame, then caches, character by character; one that fails does not stop
  the others. What a check finds holds the row for a second click; a line already seen at Build does not hold again,
  except hair away from its head, which always does.
  - Hair away from its head (`grooming_shot_work._Roots`, `shot_files.ROOT_OFF_SHARE` 0.25 of the rest scalp's largest
    extent, Helen 5.5 cm): each lock's root on the anim's tube or card against the scalp point it sits on at rest. Real
    anim measured: sh020 0.03 cm, sh025 1.64 cm (head at 37 cm a frame). A shift under the limit is not caught. Frames
    outside the anim do not count. Why: a fixture with world-space tubes under a moved /Geo put the hair 655 m away and
    the page said "Scalp found".
  - A shot's node never publishes (`grooming_adapter.publish_refusal`, by the user data `SHOT_USER_DATA`): its scene may
    lie in `04_grooming`, where Publish would write the shot's hair as the asset's next version. The panel shows "Open in
    Shot" in the place of Publish and its version (the user's pick, 2026-12-16; `show_primary`, from `adapter.shot_of`
    on `set_node` and on every poll); the refusal stays for the parameter pane's button and scripts.
  - A selected row is the tool's blue (the user's pick, 2026-12-16; `ui_shot.selected_back`), not Houdini's highlight as
    on the Groom page: that one is amber, as "have a look" is, and no state kept its colour on it.
  - `locks_box` (F, Show them in Groom) follows the animated scalp's best rigid move while Shot deform is on; the rest
    spines alone framed the origin, 340 m from the character. `bring_in` puts the playhead inside the anim's range.
  - Rest | Anim follows the node on every poll (`controller.poll_deform`): the Shot page, an undo and the node's own parm
    change `shot_deform` without the switch. Any new place that shows it goes through `show_deform`.
  - Offscreen grabs of every state: `dev/grab_shot_page.py <out>`. Checks: `tests/test_grooming_shot_page.py`; hython
    `tests/houdini/grooming/accept_shot_page.py <suite> <scene> <project> <out>`.
- The empty stack (t231, the user's pick D of four mockups, 2026-12-16; schema 20; the panel's layout is in `ui.py`'s
  docstring, how-tos `effects.md` and `effect_levels.md`):
  - A new groom has no effects. An effect lies on one row (`Effect.owner()`: all, a group, locks). One rule
    (`effects.running`): the same kind lower down takes the place of the one above on those locks, unless `on_top`. One
    that is off replaces nothing. Every reader of "what acts on this lock" goes through `running` / `lock_stack`.
  - Adding goes through `GroomData.put_effect` (never `add_effect` from the panel): one that replaces starts with the
    numbers of the one it replaces, so the hair does not jump; two or more of its kind above make it `on_top`.
    Else `default_params`: a Clump at `config.CLUMP_BLEND_NEW` 0.2 (the user's pick; at 1 Helen's `uncovered` is 0.14,
    0.10 at 0.2). A stored Clump without a blend still reads 1: two defaults on purpose, never make them one.
  - Section shape (id 4) and Lock tilt (id 0) stay in `effects` as base rows no stack shows (Properties, SHAPE); ids 1-4
    are never given again. Lock tilt runs after a Clump (t97 should-fix 9): `_seat_tilt` moves it there when a Clump is
    put, copied or moved over it, unless that would change a tilted lock the Clump does not reach.
  - `clump`, `frizz`, `length_mult` are no settings any more. `stack_migrate` turns schema 19's base effects and those
    settings into plain effects; `classic` on a Length keeps v0.2b's cut, byte for byte. Checked on a copy of the user's
    scene and one with many per-lock values, masks and solo: each lock within the old build's own recook spread (cook
    several times, hairclump is not stable from run to run).
  - grooming-check: `_plain` effects (Clump, Length, Frizz not on top) count as v0.2b's work in `base_groom`; measuring
    "without" an effect that replaces another sets its opacity to 0, since off would bring the one above back.
  - The count the panel says (`lock_infos`) for a lock held to its root oval is density x the oval's free skin (node
    `oval_count`, `_oval_areas`), by the code region_frame grows it with (`VEX_OVAL_SAMPLES`); it was density x the prims
    it owns (Helen: 110,195 said, 173,233 grown). Kept per split and groups, since the node reads the spines (0.7 s an
    edit otherwise). Check: `accept_lock_counts.py`. Left: `_held_factors` (the cook's cap of 100,000 a lock) still counts
    by prims.
  - Strand width (schema 21, 2026-12-16; it replaced Strand root / Strand tip, which could not make a strand thickest in its
    middle): `strand_thickness` (mm) x `strand_ramp` (root 0 to tip 1), each inherited All locks > group > lock by
    itself, the ramp whole (`GroomData.resolve_strand_ramp`, never in `resolve` / `numeric`). Pure part `strand_width.py`,
    controller `strand.py`, row `ui_strand.py`. The loop's last wrangle `strand_width` runs only on a lock that sets one, so
    any other keeps its bytes. No ramp = hairgen's own taper read back (width / Strand width); a ramp is read at the
    point's NUMBER / (count - 1), as hairgen tapers (by arc length it was off by up to 0.09). -1 (`config.STRAND_NODE`,
    never stored) = the node's parm, which the data cannot read: the panel puts the parm's value in (`node_strand_mm`, read
    on each poll). The spine carries `strand_ramp` / `strand_ramp_n`, in a lock's key only when it has a ramp. Schema 20
    files: `strand_width.migrate` (needs the node's width: `grooming_fx.legacy_of`'s `strand_mm`). Check:
    `accept_strand_width.py` (viewport, Quick shade, publish, shot cache, the old build's widths and edit time).
  - Ramps as Houdini's (the user, 2026-12-16, "làm giống hệt"; our own widget, not hou.qt.ParmDialog: that is one ramp a node,
    ours is one a lock). `ramp_curve.py`: a key is [u, v] (linear, as always stored) or [u, v, basis], the basis ruling the
    segment AFTER the point; `KEYS_MAX` 256. In Houdini the curve is hou.Ramp's own lookup (`use_houdini`, set by the
    adapter at import), elsewhere `python_curve`. The network reads straight pieces on the curve (`samples`, within 1e-4;
    all-linear ramps = their own keys, so the same numbers as before) by binary search. Measured on hou.Ramp: it
    keeps positions in float32 but compares them with the doubles given, so points of one position come out in another order
    unless they are rounded first (`f32`, in `_houdini_curve`; a real ramp parm keeps them in order); where a spline's points
    leave its position no cubic term its own result is jagged (up to 0.08 off in 4 of 200 ramps with coincident points, seen
    only there): `python_curve` does not copy that. Checks: `accept_ramp_curve.py` (hython, seconds; also writes the
    pytest fixture), `accept_strand_width.py` (a lock each basis).
  - `ui_ramp.py`: `RampEditor` (title and tools over the curve, remove / add / fold / taller at its left, the point's fields
    under it) and `RampField` (the curve, mouse, keys), laid out and worded as Houdini 22's float ramp. Folded fields and
    the taller curve are user prefs (`ramp_controls`, `ramp_tall`). A drag writes once, on release. Bezier handles are ordinary
    points (2nd and 3rd of each four, `tangents`), as in hou.Ramp. Presets only in the gear's menu, ours first, the one
    the ramp is marked; no button row for them, on any ramp (the user, 2026-12-16).
    A new panel event needs its `ui.on` line in `controller.bind`: `_fire` drops an event nobody listens to without a word
    (this ramp was drawn and never written until the user's look); `tests/test_grooming_events.py` scans them all.
  - The effects' ramps are the same (`RampEditor` with `keep`: the page is made again after every write, so the point in
    hand and the view stay under that name; `fx.clean_ramp` = `ramp_curve.clean`). `fx_r` holds `samples`' pairs, read by
    binary search in `fx_ramp`. A ramp in cm is evaluated scaled to 0..1: hou.Ramp clamps positions to 1. A Clump's
    Profile is Hair Clump's own ramp parm, a fixed `CLUMP_PROFILE_SLOTS` 22 points (with an expression on the parm's
    COUNT its points read 0), so `fx_r` holds 22 (u, v, basis) and fewer repeat the last (`ramp_curve.in_slots`). That
    changes no basis but Monotone Cubic, whose slopes weigh the number of points: its segments go as Bezier ones. The artist
    has at most `CLUMP_PROFILE_KEYS` 8.
    Clump's ramp along the strand (t238; before, its nodes never read it): Hair Clump has one blend a strand and no curve
    for it, so `fx_clump_ramp` puts each point back towards its place before Clump by 1 - the ramp, after the last level and
    before the edge and tip steps (one level: a flat 0.5 = Blend 0.5 to the bit). A check of a ramp compares with the same
    effect without it, never with no effect.
    Check: `accept_effect_ramps.py <suite> <scene> <out> <old suite>` (one thread a process).
  - SHELLS and the shelf are off by default (the user, 2026-12-16): Display > Shells / Effect shelf, prefs `show_shells` /
    `show_effect_shelf`, one place decides (`ui._fit_tree_top`, which lays each level out again: hidden widgets kept the
    old height). SHELLS still shows while the node has shells. So everything the shelf adds must be reachable without
    it: masks by `ui_shelf.mask_actions` from the row's own layers (opening a cell's menu picks the row, so a rule on the
    layer picked greyed them always). Texts name the + and the right click, never the shelf. GUI scripts that use the
    shelf's buttons turn it on first (`ui.set_shelf_shown(True)`, it writes the prefs).
  - View: `ui_shelf.py` (the buttons, the +'s menu, cell menus), `ui_stack.plan_effect_drop` (what a drop does, its tag).
    Not built: pinning kinds on the shelf, saved effects.
- Draw from a card and curve kinds (t250, 2026-12-21; branch `claude/groom-draw-card-pen`; the user's words: "user chọn
  1 lọn, convert lọn đó thành các guide có các handle, user bấm vào đo, tool sẽ áp các số đo đc cho width depth twist";
  decisions in the lead's notes `t250_draw_card_pen_decisions.md`):
  - Curve kinds (`lock_curve.py`, pure numpy): `through` (today's uniform Catmull-Rom, `logic.curve_points`, byte for
    byte), `smooth` (clamped uniform cubic B-spline, Greville places), `bezier` (arms: per handle 6 floats [in xyz, out
    xyz], offsets in the node's space). `Lock.curve_kind` / `arms` / `drawn_arms` / `card` are written only when not
    empty, so a scene saved before opens with the same JSON (Helen, Goat: `data_sha` and strands per lock equal to the
    base build's). `convert` changes kind keeping the shape (fit; `gap_cm` said). Every spine reader of a drawn lock
    goes through `lock_curve.spine` / `points` with `lk.curve_args()`: a new reader that calls `logic.drawn_spine`
    directly ignores Bezier and Smooth. Handle insert / delete / count / rotate / scale / mirror / fit_data carry arms
    (`transform_arms`, `mirror_arms`, `split_bezier`).
  - Cards: Helen's hair pieces all share one mesh name, so a card is keyed by `card_draw.card_key` (its unique name,
    else `"@x y z"` of its SPINES_RAW root) and matched by `card_hit` within `CARD_ROOT_CM` 0.05 cm. `apply_detect` and
    `cook_assign` skip a piece a drawn lock holds (`lk.card`): no mesh lock comes back for it, no "not in the groom data"
    warning. `cook_assign` takes the piece ids BEFORE `inject_measured` (which reorders them).
  - `convert_cards(node, ids, kind)`: middle line from `measure_records`, reversed with root_flip, root on the skin,
    `logic.stroke_handles` (12 at most; the gap past STROKE_TOL_CM is said), width / depth from the first three rows
    (median), clamped to DRAWN ranges, taper 0.5. `measure_from_card(node, ids)`: the lock's card, else the nearest
    unclaimed one within 2 cm (`nearest_card`); per handle the card's width / depth (multipliers clamped to
    SECTION_RANGE, so the base width is raised when the card widens past it) and the twist from the drawn spine's axis
    to the card's (`signed_turn`, reduced to (-90, 90] deg: a card's axis has no sign), unwrapped along the lock.
  - Measured (hython `t250_draw/py/card_check.py`, 4 cards each; past the root fade, u >= 0.25): Helen guide p95
    0.17-0.48 cm, width / depth median 0.997-1.001, axis p95 2.1-7.7 deg; hair_back_16 needs more than 12 handles:
    p95 1.02 cm, the convert gap 1.11 cm said on the result line (a known miss, the limit 0.5 kept). Goat 0.16-0.22 cm,
    0.98-1.0, 1.5-9.9 deg. The root moves onto the skin by design (0.3-3.3 cm on Goat's floating cards) and fades over
    the first quarter. A converted lock grows fewer strands than its mesh lock (Helen hair_back_01 3316 -> 2284): the
    drawn footprint rule (`REGION_FOOTPRINT` x width) is not the card's own region.
  - UI: viewport toolbar `Curve` (Draw lock, Edit points; `points_keys.CURVE_ITEMS`), Pen + Bezier pulls arms on a
    click-drag (`PenLock.pull`, Alt one arm), Edit points draws Bezier arm tips (`_arm_tips`, drag `_arm_drag`, one
    undo step on release through `set_points(arms=)`), right-click Hair > Draw from its card / Measure from its card
    (`card_ready`), Properties' Curve row and Measure button (`ui_spine._curve_row`). Not built: a Card mode in Draw
    lock that converts the card under the cursor.
  - GUI pass (2026-12-21, Helen copy in a GUI Houdini; grabs in the sandbox `t250_draw/grabs/`), three faults found
    and fixed: (1) the Pen drew no live lock while no shell was picked (`grooming_shell_draw_state.redraw` hid every
    drawable when `surfaces` was None, from 12/12); (2) a viewer state's toolbar MENU keeps its value as an item number
    in `state_parms` (Tool's reads 0): our token "smooth" there made the toolbar Houdini rebuilds a moment after
    entering show item 0, so the record holds `pk.curve_index` (`_show_toolbar`); (3) `bar_put` (t172c) is forgotten on
    every enter and for a field that turns visible: a value written while the field was hidden never reached it. Also
    the Properties Curve box asks for its longest label (`_Combo`'s 8 characters cut "Through points"). Driving it:
    Houdini redraws the viewport and the toolbar only between MCP calls (grab in a call of its own), a code write to a
    toolbar menu fires no `onParmChangeEvent` (call it, as the artist's pick does) but one to a toggle does, and a
    code write of a stale value comes back as a change (it turned a Bezier lock into Through points once).
- Length / Frizz per clump (t251, session 164, 2026-12-21; the user's stock SideFX lock: Guide Process with Frizz and Set
  Length on 14 child guides, then Hair Clump 2). Param `per` = `strand` (default) | `clump` (`effects.PER_CHOICES`), no
  schema bump: an older groom reads `strand`, an older build drops the key (per strand). Per clump, every strand of a clump
  (its finest level: clumpid3 > clumpid2 > clumpid, VEX `fx_clump_of`) draws with the clump's key (`fx_rkey`, Curl's
  `ckey`): Length's random factor, Frizz's random frequency and its noise row (`nk`, so phase and direction), at the
  strand's own u, across its own tangent. Tip bias, the ramp along the strand, Amount and Variation stay per strand.
  - Before any Clump every strand carries clumpid = lock_id (`VEX_STRAND_TAGS`): "per clump" there would make the whole
    lock one clump. So `effects_net.pack_lock` sets the slot (`PER_CLUMP_SLOT`, length P0 + 6, frizz P0 + 5) only after a
    Clump in the lock's packed stack, and the panel says where it falls back (`effects_net.per_clump`,
    `EffectsMixin._per_rows`: "No Clump acts before it: per strand." / "... on N of M locks: per strand there.").
  - `LockEffect.digest` leaves `per: strand` out, so every key an older build made is the same (no regrow on open).
  - Panel: the `segment` row type (`ui_effects._segmented`, joined Strand | Clump) under each effect's own numbers.
  - Measured (hython, single thread, t251 `out/`): goat_look's drawn lock forehead_01 (606 strands, a Clump of 0.9 cm,
    6 clumps): Length random 0.7-1.1, spread of the length factor within a clump per strand 0.112 / per clump 0.0024
    (arc length read back after resampling, not the factor itself), across clumps 0.010 / 0.053; Frizz, mean
    |member - clump mean| offset 0.080 cm per strand / 0.0088 cm per clump, against |offset| 0.08-0.09 cm (the rest is
    each strand's own tangent). Helen hair_back_01 (6,870 strands, 8 clumps): 0.113 / 0.00016, frizz 0.076 / 0.0036 cm.
    Per strand, and per clump above the Clump, give origin/main's bytes (whole groom, both scenes).
  - Not built: Guide Process's noise mask (a follow-up); a wave along the clump's centre (the strand's u is used).
