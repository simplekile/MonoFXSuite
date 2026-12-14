# MONO Grooming v0.4, W8: independent check

Checker session 146, 2026-12-14. Code checked: `origin/main` e5964a98 (branch `claude/grooming-w8-check`, no code
changed). Houdini 22.0.466, Blender 5.2.2. Sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t214_w8/`.

**Verdict: `v04_accepted = False`.** `accept_v04.py` (no `--only`): 5 FAIL, 19 `not_here`, 0 KNOWN.
`accept_v03.py`: 4 FAIL, 2 KNOWN. Real gaps: items 9 and 10 on the sh020 bangs, item 10 on one sh025 back lock,
item 11 with Modelled mesh locks, and F1 / F2 below (no plan item covers them).

## 1. Full acceptance

Command: `t214_w8/run_all.sh`. eq and opts base `t119_w2b/det_base_fe09afe3`, clean anims `t136_clean_anim/out`,
sim base `t214_w8/base_f3e5e646`. Item 1 ran first with 2 jobs, the rest with 1.

`accept_v04`:

| FAIL | value | limit | cause |
|---|---|---|---|
| `i9_frame_step_every_frame_sh020` | 2.04 (lock 40, f12) | 1.4 | P7: the provisional 3 / 9 cm bang zone on the transfer anim's bang crumple. The plan records 2.02 (hair_bang_20) |
| `i9_folds_sh020` | 1 (lock 40, f9) | 0 | same; the plan records one fold, hair_bang_20 f9 |
| `i10_follows_its_tube_sh020` | up to 1.60 cm (hair_bang_20, f15); 7 bang locks, frames 15-120 | 0.1 | same; the plan records up to 1.63 cm |
| `i10_follows_its_tube_sh025` | hair_back_03 f30, 0.35 cm | 0.1 | the plan's lead reading: the back root ring swings ~3 cm off the scalp there and the 10 % zone keeps the hair on it (recorded 0.342) |
| `i12_other_locks` | locks 17, 40 "differ" | byte-equal | **the check's fault.** It holds the sim runs against the single `nosim` run. Every unmarked lock-frame of every sim run is byte-equal to one of the runs without a sim (0 exceptions). Lock 17: `nosim` alone differs from the base runs on 1 frame (0.0 cm). Lock 40: a known cold-cook variant |

P7 is not decided here.

`accept_v03`:

| FAIL | value | cause |
|---|---|---|
| `i5_base_groom_v02b_checks` | `uncovered` 0.1009 (0.1), `density_off_worst` 11.9 (0.15) | known on main |
| `i5_fault_length_0.88_for_0.8_fails` | the planted fault reads 0.0 | known on main |
| `i2_save_reopen` | `data_equal` false, groom equal | **the check is out of date.** The only key that differs is `rig`: v0.4's Publish writes the rig record into `groom_data`, and the script takes its "before" copy ahead of its own publishes. Same on fe09afe3 |
| `terr_first_draw_keeps_the_rule` | a drawn lock owns 0 faces, 0 strands | F5 below. Same on fe09afe3 |

KNOWN (both as recorded): `i3_option_ramp_share_0_until_half`, `i6_shot_sh025_curl_kink` (0.101 / 0.104 cm, band
0.082-0.122). Goat measured `width_mid_off` 0.454 (PR #151, accepted by the user) is in neither script and was not
measured again.

## 2. Findings, ranked

### F1 (High): one undo after Publish blocks every later publish, with no way back in the UI

- `apps/houdini/grooming_adapter.py:2758` writes the rig record into the scene as its own undo step
  ("Publish vNNN (hair rig record)"); `:2692` -> `tools/fx/grooming/rig.py:638` `publish_refusal` refuses when the
  scene has no record and the publish folder has a `rig_map.json`.
- Reproduced in hython: publish v001, one Ctrl+Z, publish v002 -> "Publish refused: v001 has a hair rig and this
  scene has no copy of it, so its bone names could change".
- Reproduced in the GUI without any undo: publish v001, close without saving (or reopen the scene as last saved),
  Publish -> the same refusal. The review strip before it says "Bones in the next publish, 61 new", which is wrong:
  v001 exists.
- Nothing in the UI adopts `rig_map.json`: `spines_from_publish` (`:6854`) does not copy the rig record and
  `import_spines` (`:6895`) has no caller in the panel. The artist's ways out are Redo (same session only) or
  publishing elsewhere.
- Suggested for the builder: adopt the published record on refusal (an explicit button), or keep the record write
  outside undo.

### F2 (Medium-High): number fields take any magnitude; Density can hang Houdini or go negative

- `tools/fx/grooming/ui.py:2127` `_on_field` parses and commits with no range.
- Density typed as 999999: the cook of one lock ran past 5.5 minutes, 21 GB private memory, only Esc offered;
  I stopped my own Houdini.
- Density typed as -20: accepted, stored as `density: -20.0`, message "Density = -20 on hair_back_04".
- Refused correctly: `1,5`, `12abc`, empty, `150*`. `2*110` gives 220.
- Taking any magnitude is older than #155 (the field did `float(text)` before); #155 adds `150*1000`.

### F3 (Medium-High): item 11 fails with Modelled mesh locks

sh025, output 1, the 20 back locks on Modelled mesh, frames 11-20: **median 1.66 s a frame** (limit 1.1 s; first
frame 7.7 s). The same run with every lock on the rig mesh: 0.95 s (first 6.0 s). `accept_v04` grades item 11 with
the rig mesh only (median 0.50 s), and item 16 has no time limit, so no script catches it. One single-threaded
hython was running beside these two timings.

### F4 (Medium): the panel's Measured conversion fails grooming-check (v0.3.x line, shipped in this build)

Plan items 2 and 3 moved to v0.3.x (2026-12-08), so this is not v0.4's gate. It is what the artist gets from
Measure before the W9 look. Fresh Helen (every parm at default, fresh Detect), at rest, Measure on all 61 locks
(60 by edge loops, `hair_bang_18` by samples):

| grooming-check | fresh, not measured | after Measure |
|---|---|---|
| checks failing | 2 of 34 | 10 of 49 |
| `kink_p95_deg` (limit 64.1) | passes | 84.6 |
| `lock_kink_p95_worst_deg` (50) | passes | 116.8 |
| `lock_dmax_p95_worst_cm` (3.0) | passes | 4.75 |
| `tip_end_wide_worst` (1.5) | passes | 2.39 |
| `lock_turned_worst` (0.1) | passes | 0.215 |
| `lock_edge_reach_low` (0.9) | passes | 0.864 |
| `section_outside_p95` (0.05) | not run | 2.82 |
| `section_bare_over_even` (0.05) | not run | 0.84 |
| `density_off_worst` (0.15) | 11.9 | 13.0 |

The two that fail before Measure: `uncovered` 0.1006 (limit 0.1) and `density_off_worst` 11.9 (`hair_base_09`: 129
strands where the check expects 10; small-skin locks). Not traced: whether the check's expectation or the groom is
wrong. I did not trace whether the user accepted any of the after-Measure numbers in v0.3.x.

Converted against unconverted, per lock centreline p95 (mean of each lock's strands at 24 stations): median
1.07 cm, worst 7.37 cm (`hair_back_02`, `hair_back_12` 7.35, `hair_back_05` 4.27), 55 of 61 locks over the plan's
proposed 0.2 cm.

### F5 (Medium): on a scene split by an older rule, a drawn lock gets no hair and the message says it got skin

`work/helen_edited.hiplc` (regions "split by an older rule"): Draw lock answers "Drew hair_base_22; skin from
hair_base_06, hair_base_14, hair_base_16", and the lock owns 0 scalp faces and grows 0 strands. After Update regions
it has 5 faces and 143 strands. Skipping the local update there is by design
(`apps/houdini/grooming_adapter.py:1332`); the message is what is wrong: it is built from the old owners
(`draw_lock`, `footprint_owners`) although nothing was given. The same on fe09afe3. The v0.3 check still expects the
hair at once, so either it or the behaviour has to change.

### F6 (Medium): Groom overview clips at the docked width, UI 1.0 and 1.5

With a measured lock and nothing selected, the Regions stat ("out of date: hair_back_04: measured from the mesh;
Regions were split by an older rule: Update regions") is one unwrapped line. Properties grow past the window: the
hint, the attribute line and the key list are cut and a horizontal scrollbar appears.

### Low

- L1: after Rename bones the Side note reads "Bones end in .r, frozen at v001." v001 has `.l`; `.r` starts at the
  next publish (`tools/fx/grooming/side.py:45`, `bones_side` gives the pending side with the old version). Undoing
  Rename bones restores the right note.
- L2: Rename bones on a lock whose name and side would not change still warns "Renaming bones breaks anim..." and
  the second click says "Rename bones failed: hair_back_04: its bones are already named hair_back_04, side l".
  The warning also reads "hair_back_04 take names".
- L3: Blender re-import of a rig replaces the mesh data when it has no shape keys and the vertex count is the same
  (`tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/hair_rig_import.py:350`), so weights painted by the
  rigger are lost. The import report does not say so. May be intended.
- L4: the action bar cuts result messages with "..." at 1145 px.

### Notes for the plan and `accept_v04.py`

- `accept_v04.py` prints its `not_here` rows as `PASS` in `accept_log.txt` (19 of its 109 `PASS` lines).
- `i12_other_locks` needs the same nearest-base-run rule as `i12_no_sim_wired_equals_main`.
- `accept_v03_persist.py` must take `stack_d` after its publishes (or leave `rig` out).
- `accept_v04.py` still lists items 2 and 3 as `not_here` rows although the plan moved them to v0.3.x, and it keeps
  other `not_here` rows with no step behind them, so `v04_accepted` cannot become true with today's script.
- Item 1's docstring and the plan name `det_base_ffeb23c`; this run used `det_base_fe09afe3` as tasked.

## 3. Items 1-15 (and 16)

| item | graded by | result |
|---|---|---|
| 1 v0.3 scenes open the same | `i1_*` | **PASS** (against det_base_fe09afe3; lock 59 on t97_p1_edited varies run to run, inside the base's spread) |
| 2 Measured conversion (moved to v0.3.x) | none; mine | Input 1 unwired: output 1 byte-equal at rest, **PASS**. grooming-check after Measure: **FAIL** (F4). Width / depth within 2 %, outside the made mesh: not graded |
| 3 Conversion keeps the look (moved to v0.3.x) | none; mine | **FAIL** against the proposed 0.2 cm: median 1.07, worst 7.37 cm |
| 4 Topology stays | none; mine (and t137 earlier) | **PASS** |
| 5 Bones frozen | `i5_*` (all PASS; sides 27 l / 25 r / 9 x, 0 differ) | **PASS**, but see F1 |
| 6 Export round trip | `i6_*` | **PASS** |
| 7 Matching | none; pytest `test_grooming_shot.py` | Unit cases pass; the S-ORDER cases in Houdini were **not graded** |
| 8 Roots on the animated scalp | `i8_*` | Transfer anim **PASS** (0 lock-frames, worst 0.0 cm, both shots). Blender anim: **not graded** |
| 9 No flare, no jumps | `i9_*` | sh025 **PASS** (stretch 1.06, joint 25.4 deg, step 1.06, 0 folds). sh020 **FAIL** (step 2.04, 1 fold) |
| 10 Hair follows its tube | `i10_follows_its_tube_*` | **FAIL** both shots. The sh025 Curl case: **not graded** |
| 11 Cost | `i11_*`; mine | Rig mesh **PASS** (median 0.50 s both shots; one sh020 frame 1.215 s; match 0.17 s). Modelled mesh **FAIL** (F3). Cache flow disk and time: not graded |
| 12 Per-lock sim | `i12_*` | **PASS** in substance (the one FAIL is the check's). Sim lock follows its guide, roots on the scalp, frame median 0.68 s (worst 1.20) |
| 13 Panel | none; my GUI pass | One undo step per edit at UI 1.0 / 1.5 **PASS** with F2, F6, L1, L2, L4; driven through the MCP, not real mouse / keyboard input; contrast pairs PASS. Grabs at 400 / 760 / 1100 px: not done |
| 14 grooming-check on the shot | `i14_control_*` | Control **PASS** (1.3e-5 cm). Fault runs in Houdini: not graded (synthetic cases in `test_grooming_check_shot.py` pass) |
| 15 Groom without a hair mesh | `i15_publish_groom_and_rig`; mine for the rest | **PASS**: new node no error or warning; Detect raises in the adapter with the "No hair mesh wired" line (the panel shows it instead of calling it) and writes nothing; outputs 0-3 hold the drawn locks; save / reopen and a second process give the same SHA-1; wiring the mesh and Detect keeps the drawn ids (65 locks). Bone names across that wiring: not checked (never published) |
| 16 Modelled mesh per lock | `i16_*` | **PASS** (all rows, both shots); its cost is F3 |

## 4. Other checks

- pytest `-k "groom or rig or hair"`: 2343 passed, 6 skipped, 644 deselected. `test_dcc_panel_design_scripts.py`
  (contrast pairs): 9 passed.
- Item 4 by my own script (Helen, output 3): topology and `groom_id` identical across handle move / insert /
  delete, width / depth / twist, length, section, effect add / edit / remove, influence overrides, density layer,
  rename, regroup, Update regions, save and reopen, and a second process (P max difference 0.0). A drawn lock
  appends; a deleted frozen lock leaves its slot empty. Before the first publish, deleting an earlier drawn lock
  moves later provisional slots (documented).
- Modelled mesh (#153) through the display (sh025, 20 back locks, shot deform, output 0 unpacked against output 1,
  frames 11 and 34): 61 of 61 locks, worst difference 0.0 cm, no errors.
- Blender anim publish (add-on's export session, 61 imported tubes and a plane standing in for the cards under
  `helen::Geo` of a local `..._publish` collection): cards and tubes both written, `groom_id` on the tubes only.
  Cards hidden for render are left out (the export follows visibility), so a rig that hides its cards publishes
  none. Not tried: a linked, overridden rig and real card meshes.
- GUI (own Houdini, port 8103, secondary monitor, UI 1.0 and 1.5): node menu, Follow selection, Bones, Publish
  review strip, Measure, Measure again, Side, Rename bones, Motion (Sim, Modelled mesh, Rig mesh), number fields.
  One undo step for each edit seen. The panel's prefs file was redirected to the sandbox.

## 5. Not checked

- Real mouse and keyboard input on the panel (the ground rules allowed the MCP only). Real keyboard Enter / Esc in the number fields (synthetic keys do not reach an unfocused window).
- Panel grabs at 400 / 760 / 1100 px; hover bone names.
- Code not read closely: the rig mesh and shot VEX in `build_hda.py`, the adapter's measure functions, the rig map
  and FBX export internals.
- Item 2's width / depth within 2 % of the card and "outside its made mesh".
- Item 7's S-ORDER cases in Houdini, item 8 on a Blender anim, item 10's Curl case, item 11's cache flow, item 14's
  fault runs in Houdini, Goat measured `width_mid_off`.
