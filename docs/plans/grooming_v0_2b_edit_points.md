# MONO Grooming v0.2b: Edit points design (t90, gate 2)

The design round after the user's first try of Edit points, 2026-11-30, for the v0.2b plan (`grooming_v0_2.md`).
**Decided: mockup A, and the proposals for the open questions (section 10).** Traces were read from the code and
Houdini 22.0.466's own help files; Houdini was not started. The mockups, pictures and scripts stay in the sandbox,
`E:/01 Dev/sandbox/claude/grooming/tests/t90_edit_points_design/` (`index.html` shows everything, pictures in `shots/`);
file names below are in that folder.

## 1. The artist's tasks, and what Houdini already teaches

Tasks, in the order the artist does them:

1. Pick one lock that looks wrong (click its hair; see which lock is under the cursor before clicking).
2. Pick several (Shift-click, a box over the fringe).
3. Edit them (Enter), and know which locks are being edited.
4. Pick handles: one, several, a box of them, all.
5. Move the picked handles together; rotate or scale a lock about its root; redraw a lock.
6. Tilt a handle (the flat cross-section turned about the spine there).
7. Change the handle count; reset a lock's shape.
8. Go back to picking (Esc) and take any of it back (Ctrl+Z, picks included).

Houdini's patterns (help `basics/select.txt`, `hom/python_states.txt`, `state_events.txt`, `state_handles.txt`, `state_undo.txt`;
the skill's `host-patterns.md`):

| Houdini does | Kept here | Note |
| --- | --- | --- |
| Pre-selection highlight of what is under the mouse | yes: hovered lock / handle | t81 had none |
| Shift + LMB add, Ctrl + LMB remove, Ctrl + Shift + LMB toggle, N all, Shift + N none | yes, in the viewport | the current state uses Ctrl = toggle (review 9); the panel's tree keeps Qt's |
| Drag on empty space = box | yes, locks in Select, handles in Edit | |
| Enter shows the node's handles; Esc leaves the tool | yes: Enter edits the picks, Esc back to Select, Esc again ends | |
| Picked components drawn yellow | yes, picked handles | |
| A selection change is an undo step ("Change selection") | yes, the user's decision | reverses the v0.1 rule "selection with undo off" |
| Transform handle (T / R / E modes) on picked components (Edit SOP) | mockup A uses Houdini's own handle | needs spike S2 |
| Keys of a Python state: `onKeyEvent` first, then `onMenuAction` by symbolic hotkey, then the selector; `onKeyTransitEvent` for key down / up | the fix for R / E | section 2 |

## 2. Traces (read only)

### R + drag / E + drag do nothing with a real keyboard

**Best-supported cause (read in code + Houdini's help; one link a guess):** with a real key the state never arms. The arm
lives in two places and a real key reaches neither:

1. The application event filter (`grooming_points_state._KeyFilter`) arms on `QEvent.KeyPress` only; it returns False for
   `ShortcutOverride` of R / E (read in code, lines 129-143). For a key Houdini has as a shortcut a real `KeyPress` never
   comes, only `ShortcutOverride` (found for Esc in t65 B8 and recorded in `tools/fx/grooming/CLAUDE.md`). R / E are
   shortcuts twice over: Houdini's own R / E and the state's own bindings (`register()`, `addDefaultBinding`). So the filter
   most likely never sees the press. **(guess, strongly supported by the Esc precedent)**
2. Houdini then hands the key to the state: "The keyboard event consumer chain for python states is `onKeyEvent`,
   `onMenuAction` via a symbolic hotkey, the active selector; `onKeyEvent` should return True if the event is consumed,
   otherwise the key could be consumed a second time by `onMenuAction`" (`state_events.txt`). Our `onKeyEvent` returns
   **True for r / e without arming anything** (lines 545-548, comment "armed by the application filter (it sees the press
   first)"). So `onMenuAction("hold_rotate")`, which would arm (`menu_fields` -> `{"held": "rotate"}`), is never called.
   **(read in code + Houdini's doc)**

Why t81 passed: its GUI checks POSTED `QKeyEvent`s to the viewport widget. A posted event skips the shortcut path, so the
filter saw a `KeyPress` and armed; the menu path then fell under the 0.5 s guard. t81's report lists "real key holds and
Houdini's own hotkey dispatch for a real key" as not tested.

Two more defects on the same path, read in code, that would show once the first is fixed:
- The filter TOGGLES `held` on every `KeyPress`. Qt calls application event filters once per receiver while an unaccepted
  key event propagates up the widget chain, so one keystroke can reach the filter several times and arm / disarm by parity.
  **(guess about Houdini's widget chain; Qt behaviour)**
- `onMenuAction` sets `held` on every auto-repeat of a held key; after a drag clears `held`, the still-held key re-arms it,
  so the next drag rotates too. **(read in code)**

**What proves it (a GUI test, not run here):** Houdini on the secondary monitor, Edit points on a lock, a REAL key: the user
presses R over the viewport, or Win32 `SendInput` (an OS key, not a Qt post; only with the user's OK since it is real input).
Log every call for R with a timestamp: the filter (event type, receiver class, `isAutoRepeat`), `onKeyEvent` (keyString),
`onKeyTransitEvent` (to add, down / up), `onMenuAction` (item), then `pk.STATE.held` and `viewer.currentState()`.
Expected if the cause is right: filter sees `ShortcutOverride` only, `onKeyEvent("r")` once, no menu action, `held` "".
The fix to check the same way: `onKeyTransitEvent` down sets `held`, up clears it (never a toggle), `onKeyEvent` returns
True for r / e so Houdini's R / E do not run; the filter keeps only Esc.

### The display flickers between the highlighted and the full view

The viewport's highlight has two writers that disagree for a moment (read in code):

- **F1 (read in code):** the state and the panel each own a part. A click on hair in Edit points changes the state's
  `lock_ids` and its handles at once (`_click` -> `load` -> `show`); the panel's focus / strands (`focus_ids`,
  `strand_ids`) follow only on its next poll (`SELECTION_POLL_MS` 400, `poll_spine` -> `_follow_state_locks`), which sets
  the tree selection and Properties but does not call `_sync_viewport` itself (it relies on the tree's selection signal).
  For up to 0.4 s the handles are on lock B while lock A is the one drawn as strands and B a see-through band.
- **F2 (read in code):** every write by the state goes through `HOOKS["write"]` (the panel cooks in `_busy`), then the
  panel's poll sees new `groom_data` and runs `refresh`, which rebuilds the tree and calls `_sync_viewport(quiet=True)`;
  the state's own `ParmTupleChanged` callback reloads and redraws its drawables. Two redraws of different things per edit.
- **F3 (guess):** `adapter.set_focus` calls `viewer.setCurrentGeometrySelection(...)` whenever the node has a geometry
  selection. Called while our Python state is current it may take the viewer out of our state; `_came_back` then enters it
  again, which `_close()`s and re-makes the handle drawables (handles off, then on) and resets the HUD. t81 counts
  `STATS["came_back"]`; no test read it during focus changes.
- **F4 (guess):** "whole groom as strands" vs "selection as strands, others as bands" (`set_strands`) swaps packed and
  unpacked geometry; with a selection that is briefly empty (a pick in progress) the look rule
  (`look = not drawn or ...`) shows the whole groom for one cook.

**What proves it:** in the GUI test above, a `ParmTupleChanged` logger on `focus_ids` / `strand_ids` / `groom_data` with
time and caller (`traceback.format_stack()[-4]`), the state's `STATS["came_back"]`, `["enters"]`, `["exits"]` and a
viewport redraw counter (`onDraw` calls) through a click on another lock, a drag and an undo. Two focus values within 0.5 s,
or `came_back` rising on a click, names the cause. The design below removes F1-F3 by having ONE writer while a tool is
on: the state sets focus and strands in the same call as its picks (the panel only follows), and never calls
`setCurrentGeometrySelection` while it is current.

## 3. The model shared by every mockup

- **Select and Edit, two steps** (`index.html`, "Shared"). Select: click hair picks a lock, Shift adds, Ctrl removes,
  Ctrl + Shift toggles, N all, Shift + N none, a drag from empty space is a box (a lock is in it when its spine crosses the
  box). Enter edits the picks; double-click a lock edits it alone. Esc: Edit -> Select (picks kept) -> tool off.
- **Edit never picks another lock.** A click on another lock's hair does nothing and the cursor's tooltip says "Esc picks
  other locks". Handles: the same modifiers; N = every handle of the edited locks; a box picks handles. Dragging a picked
  handle moves every picked handle by the same move (roots onto the skin); dragging an unpicked handle picks it alone and
  moves it, and with several locks and nothing picked it keeps today's rule (the same handle of each, `map_handle`).
- **Highlight.** Select: hover = white outline at once, tooltip after 0.4 s without moving (name, edited or not, handles,
  length, what a click does). Edit: the edited locks draw a white spine line over their hair (2.5 px, a dark 5 px line
  under it), the others go to X-ray level Strong and grey while editing. Hovered handle: white ring + tooltip
  (`hair_base_15, handle 3 of 5`, tilt, how far it moved). Picked handle: yellow ring and core.
- **Handle = a screen-size disc, picture = hit area.** 24 px at UI scale 1 (core 11 px), 36 px at 1.5, drawn on top
  (no depth), nearest centre wins on overlap. Today: an octahedron 0.4 cm half size in the world, so 3.5 px (whole body) to
  64 px (fringe close) on screen, against a fixed 14 px pick radius (`PICK_PX`): the user's "hit area smaller than its
  picture" is the close-up case. `shots/handle_size.png`.
  A handle is a dark disc (65 %) with a cyan ring and core, the root's core red, picked yellow, hover white.
- **Undo walks picks and edits.** A change of picked locks or handles is one undo step ("MONO Grooming: Pick locks" /
  "Pick handles"), stored in one hidden parm the state and panel read (out of every lock's key, so a pick cooks nothing);
  Enter / Esc are not steps. The table in `index.html` walks the sample session: pick A, Enter, move A's handle, Esc,
  pick B, Enter, pick handles 2 and 3 (two steps), move them, pick 3 alone, tilt it, Ctrl+Z x4 -> tilt undone, the pick of
  2 + 3 back, the move undone, handle 2 alone picked; further Ctrl+Z reaches A's pick (the shown handles move to A) and A's
  move. Undo never changes Select / Edit.
- **Tool bar: icons.** Select, Edit points, Draw lock, Paint as icon cells; the cell that is on shows its name from 760 px;
  no "Tool" label, no key chips (keys in tooltips and the HUD).

## 4. The mockups

Pictures (`shots/`): panel top `{A,B,C}_{select,edit}_w{400,760,1100}_s1.png` and `_w400_s1.5.png`; viewport sketches
`vp_hover.png`, `vp_box.png`, `vp_handle.png` (+ `_B`, `_C`: same scene, their HUD), `vp_boxh.png`, `vp_gizmo_{A,B,C}.png`;
`handle_size.png`.

### A: Houdini's way (Enter, Houdini's own transform handle, a tilt ring) — recommended

- The picked handles get **Houdini's transform handle** at their centre: a dynamic `xform` handle bound to the state
  (`ViewerStateTemplate.bindHandle`, `onHandleToState` live while dragged, `onBegin/EndHandleToState` for one undo step).
  Pivot: the picks' centre; the lock's root when the root is among the picks, so N then rotate = rotate about the root.
  Move / rotate / scale are the handle's modes: Houdini's own handle keys, our code takes no letter key.
- **Tilt:** a ring around the spine at each picked handle (pink), drag = turn; the strip's field types an exact value.
- **Redraw:** a strip toggle that makes the next drag a stroke (one drag, as the held key did).
- Strip (Edit on): count (from 760 px), mode icons Move / Rotate / Scale / Tilt (reflect the handle), Redraw, Handles
  (dots icon + number, minus / plus), tilt field when one handle is picked, Reset (icon; "Reset shape (2)" at 1100 px).
- Sizes: Tool bar 42 px, strip 42 px (scale 1), 63 + 63 at 1.5; one line at 400 px; no overflow.
- **Trade-offs:** + the keys problem disappears into Houdini's own handle; artists already know it; rotate / scale of a
  few handles about their centre comes free. - Depends on spike S2 (Houdini's handle inside our Python state, its keys,
  live values); one big gizmo over the hair; tilt is still our own ring.

### B: Mockup B kept (sticky mode, keys held for one drag)

- Strip modes Move / Rotate / Scale / Tilt / Redraw (sticky); R, E, D held = that mode for one drag, read with
  `onKeyTransitEvent` (down sets, up clears). Tilt: the wheel over a handle (5° a notch, the dolly elsewhere) or the Tilt
  mode, drag left / right. Rotate / scale act about each lock's root as now. Key chips on the mode cells only at 1100 px.
- Sizes: as A; at 1100 px the three key chips (16 px high) are the only things under 24 px, not targets.
- **Trade-offs:** + least build (B3 keeps its gestures, keys change source); + nothing new in the viewport. - Still our own
  letter keys: lives or dies with S1; D is Houdini's display options key, R / E its tools: if a real key cannot be taken
  reliably, B has no answer but the strip; the wheel over a handle steals the dolly there.

### C: Gizmo on the handle (no modes)

- No modes, no keys. Drag a handle = move. Each picked handle has a tilt ring; the lock's root a rotate arc, its tip a
  scale square. Redraw is a strip toggle. The Tool bar and the strip share one row (Handles, tilt field, Reset): at 400 px
  Edit points costs 42 px of tree height instead of 84.
- **Trade-offs:** + nothing to learn, nothing depends on keys, the shortest panel. - Our own gizmo for every part (draw,
  hit tests, hover for each); clutter with five locks picked (a root arc and a tip square each); rotate / scale of a few
  handles (not the whole lock) is not there.

## 5. Recommendation: A (picked by the user, 2026-11-30)

The user asked for "like Houdini", and A is the only one where the transform part is Houdini's own: the R / E defect is
not fixed but removed, and the selection model, colours and keys are Houdini's (Shift / Ctrl / Ctrl + Shift / N, Enter,
Esc, yellow picks, pre-highlight). A keeps mockup B's decided pieces (one tool at a time, Reset shape in the strip,
Handles with auto and minus / plus on each lock, the lock just drawn selected, neutral words). If spike S2 says Houdini's
handle cannot be driven from our state well enough, fall back to C's gizmo (not B: B still needs letter keys inside
Houdini's own key space). Whatever is picked, the shared model (section 3) and the R / E key fix
(`onKeyTransitEvent`) are needed.

## 6. Tilt

**What (decided by the user):** at a handle the lock's flat cross-section turns about the spine; the spine is unchanged;
one stored value per handle, interpolated like the moves; no tilt = the groom byte-equal to now.

- **Stored:** `Lock.tilt`: K floats, one a handle, **radians** (as the Twist setting and `lock_twist`; shown in degrees,
  `SETTING_SCALE`), `[]` = none; also on `Orphan` (a missing lock keeps it) and on a drawn lock (its curve's handles).
  Absent on load = `[]`, so schema 7 stays (v0.2b is not released; if the lead prefers, schema 8 with a no-op migrate).
- **Along the lock:** the handles' tilts at u = k / (K - 1) of the spine's length, Catmull-Rom with clamped ends
  (`logic.catmull_rom`, the moves' rule), tilt(u) added to the frame's angle about the tangent: `lock_axis` and
  `lock_minor` turned by tilt(u) about the tangent, `lock_twist += tilt(u)`. Rotate / scale about the root leave tilts as
  they are (they live in the frame); a handle count change resamples them at the new stations (`resample_spine` gets the
  tilts too); redraw keeps them by share; Reset shape sets them to 0.
- **Shown:** a ring in the plane normal to the spine at the handle, with a tick on the width axis (the cross-section's flat
  direction); while a handle is tilted the edited lock's two ribbon edges (± half the width along `lock_axis`) are drawn
  so the twist along the lock is visible. Tooltip and HUD give degrees; the strip field types one.
- **Dragged:** grab the ring, the angle is the mouse's angle about the handle's screen position (a dial), Ctrl for 15°
  steps; release writes once, one undo step "MONO Grooming: Tilt handle". With several handles picked, each turns by the
  same angle.
- **What it touches:** regions and roots: nothing (the root and the footprint do not move). The carried mesh
  (`mesh_carry`) uses the frame on SPINES, so it turns with the tilt and `fit_to_lock` places strands on the turned
  surface. grooming-check measures against `MESH_CARRIED`, so it follows; an acceptance check that the cross-section turned
  by the asked angle is new.

## 7. Build tasks, split by files (as the plan's B1-B5)

- **B1' Model and logic** (`tools/fx/grooming/model.py`, `logic.py`, `config.py`, `points_keys.py`, pytest): `Lock.tilt` /
  `Orphan.tilt` / `reassign_orphan` / `reset_spine` / `edited` (a tilt over `TILT_STILL` counts); `logic.tilt_at`,
  resample and redraw carrying tilts, `flat_tilts`; `config.TILT_STILL`, `UNDO_SPINE["tilt"]`, pick undo labels,
  `HANDLE_PX` 24 (x UI scale) replacing `HANDLE_CM` / `PICK_PX`; `points_keys`: the pick model (select / edit, picked locks
  and handles, Houdini's modifiers, box contains, N / Shift + N), the pick record's JSON, hover text, HUD rows per step.
- **B2' Network and adapter** (`build_hda.py`, `otls/mono_grooming.hdalc`, `apps/houdini/grooming_adapter.py`,
  `tests/houdini/grooming/accept_v02b.py`): `edit_tilt` prim array beside `edit_cp` (`cook_assign`), `VEX_SPINE_EDIT`
  turns the frame (skipped when empty: byte-equal), in `lock_keys`; `set_tilt(node, {id: {k: rad}})`, `lock_handles`
  returns `tilt`; the pick parm (hidden, listed in `_KEY_SKIP_PARMS` so no lock recooks, set WITH undo, cleared by OnLoaded),
  `set_picks` / `picks`; publish JSON and `import_spines` carry tilts; acceptance: no tilt = r1, a 90° tilt at the middle
  handle turns the measured cross-section there within 5°, one undo step, the shot carry (spike S4).
- **B3' Viewer state** (`apps/houdini/grooming_points_state.py`): the Select / Edit steps, hover (pre-highlight,
  tooltip after 0.4 s), handles as screen discs (picture = hit), box select of locks and handles, several handles moved
  together, the tilt ring, A's `xform` handle (or C's gizmo), keys from `onKeyTransitEvent` (filter keeps Esc only),
  picks through the undoable parm, focus / strands set by the state itself while it is on (one writer), no
  `setCurrentGeometrySelection` while current, screen positions in numpy from the viewport's matrices (not one
  `mapToScreen` a point per mouse move).
- **B4' Panel** (`ui_spine.py`, `spine.py`, hooks in `ui.py` / `controller.py`): Tool bar as icons, strip per mockup, tilt
  field, the pick parm as the selection's source while a tool is on (the poll only follows), tests, grabs at 400 / 760 /
  1100 x 1 / 1.5, contrast.
- **B5' Checks** (`tests/houdini/grooming/accept_v02b_gui.py`, `qc_metrics.py` only if a number moves): GUI steps with
  REAL input for keys (the S1 method), hover, box, multi-handle move, tilt, the undo walk of section 3, the flicker
  logger of section 2 (no second focus value within 0.5 s of a click).

## 8. Spikes (unknowns to measure before building)

- **S1 keys:** which callbacks a real R / E / D / Esc reach in our state, with and without `onKeyTransitEvent`; whether
  `onKeyTransitEvent` fires while the mouse button is down (if not, a key released mid-drag clears on release).
- **S2 Houdini's xform handle in our Python state (A):** bound dynamically, moved to the picks' centre each pick
  (`hou.Handle`), live `onHandleToState` without a cook, T / R / E switching its modes inside our state, pivot at the
  root, one undo step a drag. If any fails, C's gizmo.
- **S3 drawing and hover cost:** screen-size discs on top of the hair (`hou.Drawable2D` circles placed in `onDraw`, or a
  `GeometryDrawable` point style with a radius in px; t76 found GeometryDrawable without X-ray), and the hover hit test on
  every mouse move over 61 locks (numpy projection; limit ~3 ms a move).
- **S4 tilt in a shot:** the piece deform carries an edited lock's strand by its place on the carried piece and the
  piece's rotation there; whether a tilt survives it is not known. Measure on sh020 / sh025 the cross-section angle about
  the spine at 0.3 / 0.5 / 0.7 of a lock tilted 45° at its middle handle, against the same lock untilted, at the s6
  frames (limit to set, e.g. within 5° of 45°).

## 9. Checks run on the mockups

- Overflow probe (`grab.sh`, `shots/overflow.txt`): 24 boards (3 mockups x 2 states x 400 / 760 / 1100 at scale 1 and
  400 at 1.5): **0 overflow**. Heights at scale 1: Tool bar 42 px everywhere, strip 42 px (A, B), none in C (one shared
  row); at 1.5: 63 + 63. Before (t82's build): Tool bar 39 + strip 39-44 at 400 px.
- Targets under 24 px: 0, except B at 1100 px where the counter caught its 3 key chips (labels, not targets).
- Contrast (`pairs_t90.json`, `contrast.txt`, the skill's script): **20 of 21 pass, 1 known** (the disabled Paint icon,
  as on main). Fixed on the way: the root's ring was red #ff5a5a (1.81:1 on the viewport's top grey): every ring is cyan
  now, only the core is red (5.80:1 on its disc); the tilt ring #ff9cf2 (2.97) -> #ffa6f4 (3.16); the discs went from
  35 % to 65 % dark so a core reads on a light hair (2.46 -> 5.98). Viewport colours are measured against Houdini's default
  background gradient ends as sketched (#5d6a78 / #2c3138): check them in Houdini.
- Not checked: Houdini's real drawing, any key by hand, timings (no code).

## 10. Open questions only the user can answer

**Decided (the user, 2026-11-30): A**, and the proposals for 2-6 kept as written ("Keep all five"). Build A on spike S2
first; C's gizmo is the fallback if S2 fails. So: viewport Ctrl + click removes, Ctrl + Shift toggles, the tree keeps
Ctrl = toggle; a box picks a lock its spine crosses; while editing the other locks recede to X-ray Strong and grey;
redraw keeps tilts by share; N for the shot tilt limit is set from spike S4's measure (5° proposed).

1. ~~Which mockup: A (Houdini's handle, recommended), B (strip modes + held keys) or C (gizmo on the handle)?~~ A.
2. Ctrl + click: Houdini's "remove" (Ctrl + Shift toggles) in the viewport, as proposed, while the panel's tree keeps
   Ctrl = toggle? Or the same in both?
3. A box over hair in Select: a lock is picked when its spine crosses the box (proposed), or only when its root is inside?
4. While editing, the other locks recede to X-ray Strong and grey whatever the panel's X-ray says (proposed), or follow
   the panel's X-ray level?
5. Tilt in a shot: if spike S4 shows the deform loses part of it, is "tilt holds at rest, shots within N°" acceptable,
   and what N?
6. Redraw keeps the tilts by share along the new curve (proposed), or resets them to 0?

## Files (in the sandbox folder above, not in the repo)

`index.html` (everything, self-contained), `board.html` + `t90.js` (one board per URL, for the grabs), `t90_body.js` +
`icons.part` (sources; `icons.part` is t78's Lucide set), `build.py`, `grab.sh`, `mock.css` (t78's, copied), `shots/`,
`pairs_t90.json`, `contrast.txt`.
