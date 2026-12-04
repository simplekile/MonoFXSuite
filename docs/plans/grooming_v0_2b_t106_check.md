# t106: independent check of B7' (user look t99 round)

Head: `d645b87` (merge of B7' into `claude/grooming-v02b-lead-e66126`), Houdini 22.0.466, Helen sandbox copies.
Checker session; no feature code changed. Evidence paths are relative to
`E:/01 Dev/sandbox/claude/grooming/tests/t106_b7_check/` (`probe*.py`, `p*/`, `qc*/`, `accept_*/`, `gui/gui*/`).
**Timing numbers are noisy:** the lead's v0.3 spike sessions ran hython at the same time (4 to 5 hython processes
were alive during every run), and so did my own probes at times.

**Result: 0 blockers, 4 should fix, 9 nits.** The defects to send: should fix 1 (warning / `n1`), 2 (HUD mode), 3 (red
references), 4 (stale notes).

## Results by item

| # | What | Result |
|---|---|---|
| 1 | Pick where drawn, front only default, Pick through, Ctrl+A, click empty / Esc none | **pass** (GUI, UI 1.0 and 1.5) |
| 2 | Four orientations, rotate / scale / move drags in Local, Scalp normal, View | **pass** for the maths; **should fix 2** (HUD mode) |
| 3 | Hover / pick highlight, guide and faint mesh | **pass** (seen; counts 780 / 1560 prims) |
| 4 | Esc closes Display Options first, then steps back | **pass** (with the tool on) |
| 5 | Reset tilt | **pass** |
| 6 | Per-handle width / thickness: field, undo, resample, redraw, orphan | **pass**, nits 1-2 |
| 7 | Minimum thickness 0.3, per lock / group, grooming-check Helen fresh, limits | **pass**, nit 5 |
| 8 | Tapered tips, `tip_end_wide_worst`, hair_base_03 | **pass** (1.43 of 1.5; thin) |
| 9 | Drawn-lock proxy cards, output 2, mesh publish file, `mesh_usd` | **pass**, nit 6 |
| 10 | Double-click focus, Ctrl+D, Copy / Paste shape, Paste lock, Del | **pass** |
| 11 | Made mesh: hair outside, output 1 byte-equal, live tick, one undo step | **pass**, nit 3; **should fix 1** (warning) |
| 12 | r1 / r2 changed references: cause recorded and true? | cause **true**; **should fix 3** (still red) |
| 13 | Regressions | pytest pass; `accept_v02b` 5 fail (see should fix 1, 3, and a transient I/O one); see below |

### 13. Regressions

- pytest, whole repo, head: **1558 passed, 3 skipped** (52.6 s).
- `accept_v02b.py` in full, head (`accept_final/`, 3952 s): 51 checks, **40 pass**, `t6` and `s2` known, 5 not here
  (GUI items), **5 fail: `n1` (should fix 1), `r1` and `r2` (should fix 3), `s6` (as recorded), `p1`**. `p1` died on
  `np.save` -> `OSError: [Errno 22]` on a file in the output folder, and `s6` once on a truncated `.npz` ("Truncated file
  header"), both while other hython sessions and my probes wrote to the disk. Rerun of `p1` and `s6` alone
  (`accept_rerun/`): **`p1` passes**, `s6` fails the recorded way (427 lock-frames on sh020, 19 v0.1 folds, the same as
  t98 / t100). So `p1` was a transient I/O error under load (E: has 3.2 TB free, not space); the `s6` traceback was the
  same kind, the recorded `s6` fail is the old known one.
- v0.2a acceptance (`accept_v02a.py`, head, `accept_v02a/`, 3459 s): 80 checks, 73 pass, `s2` known, **6 fail**:
  `d3`, `d4`, `b1` are the user-accepted open items of v0.2a (plan, "NOT MET ... Decided by the user 2026-11-15";
  same rows, e.g. `d4` top_of_head ring 0.3-0.6 cm), `r3b` is the changed reference of should fix 3 (the same
  27-number comparison with t55 as `r2`: `dtip_p95` 0.2173 vs 0.7106, tip fix), and `r5`, `r6` are "not run: no v0.1
  suite given" (I had no v0.1 checkout). pytest was rerun at the end: 1558 passed, 3 skipped (65 s).
- v0.1 acceptance: none left in `tests/houdini/grooming/` other than `accept_lib`; not run.
- Old scenes: Helen v01, sh020 and sh025 copies open and cook with no node error in `accept_v02b` and in my probes
  (`p1`-`p8`); `probe7_shot.py` on sh020 frames 10 / 60 / 105: no error.

## Should fix

1. **A node warning with a drawn lock in the mesh display; `n1` fails at head.** hython, head, Helen fresh, one drawn
   lock (`probe4b.py`, `p4b/`): with display Mesh the node warns `mesh_with_cards` and `display_fast`:
   "A mis-match of attributes on the inputs was detected ... card_drawn, card_lock, uv (piece)". It appears with Show
   modelled mesh off too once the display is Mesh (`modelled off again`). `accept_v02b` `n1_drawn_lock_grows_on_bare_skin`
   fails on exactly this line ("no new warning on the node"); its numbers are the builder's (274 strands, ratio 0.9995,
   width 0.83). The builder's full run (`accept_final/` at 9426092) had `new_warnings: []`; `303d161` / `62971b9`
   came after it and `accept_v02b` was not run in full again.
2. **The HUD's handle mode reads "rotate" after a move or scale drag in Local, Scalp normal and View.** GUI, UI 1.0
   (`gui/gui4_t1/accept_gui.json`, `t1_rows`): after the T key and a real drag the HUD mode (`pk.STATE.mode`) is
   `rotate` in all 12 T / E drags of the three orientations; in World it is `move` / `scale` (6 of 6 right). Cause seen
   in the rows: Houdini's `mod_parms` of a drag in a rotated frame list rx / ry / rz too (Local T centre drag:
   `['ry','rz','tx','ty','tz']`, Local E centre `['rx','ry','rz','sx','sy','sz']`) and `points_view.handle_mode` returns
   "rotate" first; in Scalp normal and View T drags the list was `None` and the mode stayed at the last one. The points
   are right (below), so only the mode shown and the `mode` the commit is given are wrong. t97 should-fix 7 was this
   field for World.
3. **`accept_v02b.py` is red on r1 and r2 after the builder's "changed references".** The causes are true (below) but
   the reference is still the build before v0.2b / t55's numbers, so every run at head fails `r1` and `r2`; the
   reference was not re-baselined and the checks not marked known.
   Cause check, Helen fresh, frame 0, grooming-check (`qc2` = default 0.3, `qc3` = minimum thickness off, `probe`
   `make_off.py`): `dtip_p95` t55 0.7106 -> 0.213 with the floor off and 0.217 with 0.3, so the tip fix, not the floor,
   moved it; `kink_p95` 33.4 off / 33.5 on (tip fix); the floor moves `lock_outside_worst` 0.241 -> 0.287 and `uncovered`
   0.067 -> 0.061 and nothing else. Strand counts per lock equal (accept r1).
4. **The tool's own notes and the v0.1 contract are stale after item 14.** `tools/fx/grooming/CLAUDE.md` still says
   output 2 is "MESH_CARRIED + cards", that `_esc_elsewhere` leaves Esc to any window, and "Not yet seen in the GUI"; it
   has no line for the made mesh (`mesh_sides`, `mesh_modelled`), the live mesh drag, double-click focus, the lock
   operations or Esc closing Display Options (grep found none). `docs/plans/grooming_v0_1.md` line 88 says output 2 is
   "the hair mesh as the groom has it (`MESH_CARRIED`)"; output 2 is the made mesh since 0843c08 (`MESH_OUT` reads
   `MADE_MESH`).

## Evidence by item

### 1, 3, 4, 5, 10 (real input, `gui/gui1`, `gui5`, `gui6`, `gui7`, `gui9_150`)
Real input on the secondary monitor, own prefs and `gui.lock`, one Houdini at a time, my own PID killed. Fusion Studio
took the foreground twice (pids 32024, 43868): `gui1` aborted at `b7g` and `gui8_150` at `t1`; both resumed by steps.

- Front only / through: two locks overlap at (1376, 975) (hair_bang_11 in front of _12): a click picks [31]; with Pick
  through on, the next two clicks give [32] then [31] (`gui1`, again at UI 1.5 `gui8_150`).
- Ctrl+A picks all shown ([30, 31, 32]), click on empty space picks none, Esc in Select with picks -> none (tool stays
  on), Esc with none -> tool off, Enter -> Edit, click empty in Edit keeps the locks, Esc in Edit -> Select with all
  three picks, Esc again -> none (`gui5` `t2_pick_keys`, 8 / 8; `gui9_150` too).
- Highlight: hover lights 780 prims of lock 31, the two picked locks 1560 (`gui1` `b7c`); the picture
  (`gui/gui1/shots/b7c_highlight_gl.png`) shows a faint olive / yellow halo around the picked locks.
- Display Options (`gui6`, tool on in Select): D opens it, **Esc closes it with the tool still on**, the next Esc gives
  Select -> tool off (no picks, the decided rule). With the tool not on (`gui1`, first step) Houdini leaves it open on
  Esc, as the builder recorded.
- Reset tilt: a 20 deg tilt, one click, 0.0 deg, one undo step (`gui1` `b7f`); the Width x field set 1.4 on handle 2, one
  step.
- Operations (`gui7` `b7h`, `gui5` `t3_op_chain`): Ctrl+D (62 locks, picked, Edit), Ctrl+C then Ctrl+Shift+V, Ctrl+V
  (root 0.013 cm off the point; the builder's own ceiling 1 cm), Del (excluded): each one undo step. Chain: Ctrl+D,
  Ctrl+D, Ctrl+C, Del (63 -> 62 locks), Ctrl+Shift+V, then Ctrl+Z for every step: the data text equals the start's.
  Double-click in Edit with two locks edits one ([31]), Esc gives [31, 32] (`gui7` `b7g`).

### 2. Rotate / scale / move in the non-World orientations (`gui/gui4_t1`, `gui9_150`)
Hair_bang_12, handles 2 and 3 picked, real drags from the handle's centre and from an axis arrow, key T / R / E each, in
World (control), Local, Scalp normal, View (28 rows). Each drag's handle parms were read and fed to Houdini's own
Transform SOP (a temporary node, undo disabled); its answer for the two handles equals the committed points to
**0.00002 cm at most** in all 24 centre and axis drags. Every drag was one undo step and Ctrl+Z returned the handles
exactly (0.0 cm). The axes the state asks (pivot rotation Houdini holds) against what each orientation means: World,
Local (tangent, across, normal of the lock at the last picked handle; all three |dot| 1.0), Scalp normal (the skin's
normal, 1.0), View (camera right / up / back, 1.0). Axis-arrow drags: T moved along the grabbed axis (off-axis share
below 1e-6), E scaled along it (off-axis change 1e-13 cm). UI 1.5 repeated the same: 28 rows, no failure except rings.
**Not obtained:** rotate by a ring of one axis: my ring targeting did not grab the intended ring (distance to the
pivot kept, but the rotation was not about the asked axis), so rotation about a chosen axis in a rotated frame is only
covered by the trackball (centre) drag against the Transform SOP.

### 6. Width / thickness per handle (`probe1_data.py`, `p1/`)
Hair_bang_11, frame 0, hython. Width x2 at the middle handle: hair width at 0.5 of the lock 1.92 -> 2.83 cm; thickness
x0.2 at it: one undo step each, undo returns the data text, redo gives it back, no node error. Values 0, -1, 50, 0.01,
NaN, inf, True and a handle 99 raise `ValueError` and write nothing (range 0.05 to 5). Handle count 4 -> 7 -> 4 -> 12 ->
4 -> default: width and thickness lists follow the count each time (7: [1, 1, 1, 1.5, 2.0, 1.56, 1]), one step, no
error, `gap_cm` 0 for every change. Redraw with 2x fewer stroke points: 4 -> 8 handles, lists resampled, one step. A drawn
lock: width at handle 1 x1.7, 8 then 5 handles keep it. Orphan carry: an orphan with widths and thicks gives them to
the lock that takes its place; an orphan with none leaves the target's widths. Save and reopen: widths and
thicknesses equal. Shot deform (`probe7_shot.py`, sh020 frames 10 / 60 / 105, hair_bang_05 and hair_base_11, width x1.8
at the middle handle): 347 / 484 strands unchanged, ids equal, roots moved 0.0 cm at every frame, hair width ratio
1.75-1.76 at rest and at all three frames. (The thickness ratio of that probe is not valid: my PCA axes.)

### 7, 8. Minimum thickness, grooming-check
- `qc_metrics.py` limits, `40d170e` -> `d645b87` (git diff): **only `tip_end_wide_worst` was added** (max 1.5, new); no
  existing limit changed; `len(LIMITS)` 27 -> 28 in the test.
- Helen fresh at head, frame 0 (`fresh/helen_fresh.hiplc`, `qc2/`): **PASS, 28 / 28** (the t99 scene as saved fails
  `root_clumped`, `root_spacing_low`, `lock_outside_worst`, `skin_thin_*`: it carries pre-v0.2 parm values, as the skill
  warns; `qc1/`). Numbers: `dtip_p95` 0.217 (limit 2), `tip_end_wide_worst` 1.43 (1.5; hair_base_03, next hair_back_15
  1.167), `lock_outside_worst` 0.287 (0.30), `lock_turned_worst` 0.08 (0.10), `kink_p95` 33.5, `uncovered` 0.0613. The
  builder's numbers (qc5) are the same to the digit.
- Setting per lock / group (`probe3b.py`): hair_back_17 (flattest, hair thickness / width 0.21 at 0.3): a group override
  0.8 on `hair_back` raises the six locks read from 0.22-0.29 to 0.55-0.76; a lock override 0.8 on hair_back_17 alone
  changes only that lock.
- hair_base_03 tip 1.431 of mesh width (t100 recorded 2.82 cm against 1.4 cm before the fix; I did not rerun the old build).

### 9. Output 2 and the publish (`probe6_pub.py`, `p6/`)
Helen fresh with a drawn lock, hair_bang_11 with a width and a tilt, Publish v007 into a sandbox project copy:
`char_Helen_grooming_mesh.usd` (300 KB) beside the groom USD, publish.json `mesh_usd` = its path, no temp file left.
Opened with pxr: `/groom_mesh` default prim, 62 Mesh prims named by lock (drawn_01 among them), 24,304 points and 23,932
faces = output 2's, metersPerUnit 1.0 and up Y like the groom USD, bbox within 0.8 cm of the groom's. A second Publish of
v007 is refused ("already published, not overwritten"). No normals, no UVs in the file (nit 6).

### 11. Made mesh (`probe5_made.py`, `p5/`)
Output 1 point positions (SHA-1 of P, GROOM_REST): **identical** for flat / box / oval and with Show modelled mesh on.
Hair outside the made mesh by over 2 mm, strand points past 0.2 of each strand, 700 sampled a lock, nearest face and its
side (my method, not the builder's): oval median 0.29 %, worst 4.3 % (hair_base_20), 16 of 62 locks over 1 %; box median
0 %, worst 0.43 %, none over 1 %. The builder's numbers (oval 0.18 % / 3.3 % / 11 locks) are the same order. Live tick
(GUI, `b7i`) not rerun by me: not tested. The chain `Ctrl+D ... Ctrl+Z` and `b7h` ran with the mesh view off.

## Nits

1. Width / thickness do not round-trip a handle-count change: 4 -> 12 -> 4 handles gave [1, 1.011, 1.97, 1] from
   [1, 1, 2.0, 1] (thickness 0.2 -> 0.224); a redraw 4 -> 8 raised a 1.8 peak to 1.953 (`p1/probe1.json`). The tilt has
   the same rule (t97 nit 5, accepted).
2. A duplicate of a duplicate reports "skin from" 28 locks (the first duplicate 8); the strand count is right (517 /
   497, `p2/`), the message is just long.
3. The oval default leaves 16 locks with over 1 % of the hair outside the made mesh and a worst of 4.3 %; the box, the
   other option, none. The user picked the oval on the builder's numbers; mine are slightly worse (method differs).
4. In the Select HUD the "Ctrl + A / click empty, Esc" key text wraps over three lines and the label "All locks / none"
   sits on the third (`gui1/shots/b7c_highlight_gl.png`).
5. Thin margins: `lock_outside_worst` 0.287 / 0.30 (the floor raised it from 0.241; 0.4 fails per the builder),
   `tip_end_wide_worst` 1.43 / 1.5 with a limit set from the builder's own run on a new metric. Not a change of any old
   limit. At the hair level the floor does not reach 0.3: thickness / width (2nd-98th percentile) at mid-length is
   median 0.28, lowest 0.21 with 0.3 (off: 0.26 and 0.16).
6. The mesh USD carries no normals and no UVs ("so it can go back to modelling"); `uv` is dropped from output 2.
7. `mesh_usd` in publish.json is an absolute path, like `usd`, `scene`.
8. `accept_v02b` `n1` and `e5` depend on view state (`mesh_modelled`, display Mesh) that other checks leave behind.
9. The GUI's `k4_next_esc_steps_back` check (builder's script) fails when the tool is in Select with nothing picked: the
   Esc then ends the tool by the decided rule; the check reads that as "did not step back". My setup, not the product.

## Not tested

- Rotate about a chosen ring in a rotated frame (my ring targeting failed); drags at UI 1.25.
- The live mesh-only drag (`b7i`: 0.1 s tick, one undo step) and the grips (`b7e`) were not rerun by me; the width
  grips and the Reset width and thickness menu entry in the GUI.
- Drawn-lock cards and the made mesh through a shot's deform (output 2 stays at rest by contract); a save and reopen
  with the tool on; Esc during a drag in a rotated frame; two Houdinis at once.
- A box select where hidden locks lie inside the box: in my view front-only and through gave the same three locks
  (`gui1` `b7b`), so that check did not discriminate.
- Any scene but the Helen sandbox copies; the real project; the user's hands on it.

## Harness notes

- `t106_gui.py` = `accept_v02b_gui.py` + `t106_steps.py` (steps `t1_orient_drags`, `t2_pick_keys`, `t3_op_chain`, built by
  `make_gui.py`). The first version of `t1` made its Transform SOP reference with undo on, so Ctrl+Z undid my own node
  edits (a false "undo failed" in `gui3_t1`); fixed with `hou.undos.disabler()`.
- Foreign windows: Fusion Studio held the foreground at the start of `gui1` (pid 32024) and `gui8_150` (pid 43868);
  both runs resumed by steps (`gui2`...`gui9_150`).
