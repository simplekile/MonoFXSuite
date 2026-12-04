# MONO Grooming v0.3, independent check t113 (2026-12-04)

Checker: a fresh session, built none of v0.3. Head checked: `ce1e7df` (lead B1-B5 merged; branch `claude/grooming-v03-check`
made from it, no code changed). Docs-only commits after it on the lead branch (round 5, v0.4 notes) are not in this head.
hython 22.0.466, Helen sandbox copies (`tests/t113_v03_check/work`, copied from t112, never the project), frame 0 unless
said. Sandbox: `E:/01 Dev/sandbox/claude/grooming/tests/t113_v03_check/` (scripts `probe_*.py`, `run_*.sh`, results in
`out/`, `out_fx/`, `eq/`, `pa/`..`pg/`, `qc/`, `qcv/`, `grabs/`).

**Timings are noisy except where said**: 4-6 other hython runs (my own parallel probes, other sessions) overlapped most runs. The
three timed items were re-run alone on a quiet machine (`out_fx/`), and those numbers are the ones below.

**Result: 2 blockers, 5 should fix, 6 nits.** (Blocker 1 was sent to the lead the same day for B2 to trace.) The GUI pass (done-when 8) was run after the lead's "run" (the user's OK): 32 of 32 at UI 1.0 and at UI 1.5, see item 8.

## Results by done-when item (section 10)

| # | item | result | evidence |
|---|---|---|---|
| 1 | migrated scenes byte-equal, publish same | **pass**, two cautions (should fix 4) | below |
| 2 | add / remove / reorder / toggle / solo: one undo step, survive undo, save, Detect, Update regions, Publish | **pass**; solo does not do what the panel says (should fix 2) | `out/accept.json` persist 16 / 16; probe A |
| 3 | each effect on its scope, layer, ramp; leak 0 | **fail for Curl** (blocker 1); the other effects pass | probe F / G / E, `qcv/`, `qc/stack_out` |
| 4 | recook only what an edit reaches, 0.2 s a lock + 0.1 s; cost targets | **pass**, one known miss (should fix 3); cost targets measured on a groom that has blocker 1 | `out_fx/accept.json`, probe C |
| 5 | grooming-check: base passes unchanged, each effect its own metric, faults fail | **pass** for Helen fresh; the check crashes on one stack and fails Curl on another (blocker 1, should fix 5) | `qc/fresh_out`, `qc/stack_out`, `qcv/` |
| 6 | shot deform on sh020 / sh025, t56 | sh020 pass; **sh025 fails** with a curl (blocker 2) | `out_fx/accept.json` |
| 7 | publish holds effects baked, stack recorded, no view state | **pass**; downgrade refused cleanly | accept i7 (4 pass), `pb/down.json` |
| 8 | panel GUI steps, real input, UI 1.0 / 1.5 | **pass** | below; B3's steps (`accept_v03_gui.py`) re-run by the checker |
| 9 | Section shape: presets, drawn, keys, made mesh, mesh locks unchanged | **pass** | accept 25 pass; probes A, D |

Full runs on this head: pytest **1656 passed, 4 skipped** (52.6 s). `accept_v03.py` in full (`out/`, other hython running):
165 checks, 157 pass, 3 fail, 4 known, 1 not here. The 3 fails: `i1_byte_equal_helen_fresh` and `i1_byte_equal_t98_q1_edited` (both lock 59,
see item 1) and `i4_migrated_full_cook` x1.047 (noise: re-run alone `out_fx/`, **x1.005**, 4.31 / 4.33 s, medians of 10).
The fx step alone on a quiet machine: 40 checks, 38 pass, 2 known (`length_set_1lock`, `sh025`), 0 fail.

## Blockers

### 1. The default Curl flings strands on 16 of Helen's 61 locks

- **Head** ce1e7df, **scene** Helen fresh (`helen_v01`, every parm default), frame 0, single thread.
- **What**: Curl radius 0.5 cm, 0.16 turns/cm (`effects.default_params("curl")`), scope All. On `hair_base_16` at 0.12 turns/cm
  2331 of 2585 strands (90 %) end a median **19 cm** from where the base strand is (same strand id, arc share paired; the
  roots too, up to 21 cm; the curled strands are 1.8x as long as the base). `hair_base_07`: 4223 of 5177 (82 %), median 18.6 cm.
  The radius is 0.5 cm: the points should move by about 0.5 cm (the lock's median strand 0.58-0.69 cm).
- **How many locks**: Curl r 0.5 on every lock, per lock p95 of the strand's largest displacement over 4x the radius (2 cm)
  (`pf/probe_f.json`):

  | turns/cm | locks over 4x radius | worst (cm) |
  |---|---|---|
  | 0.05 | 0 | |
  | 0.08 | 14 | base_16 20.7, base_10 20.4, base_07 20.1 |
  | 0.10 | 12 | base_16 20.7, base_07 20.0 |
  | 0.12 | 16 | base_16 20.6, base_07 20.2 |
  | **0.16 (default)** | **16** | bang_03 18.8, bang_02 18.7, base_20 18.6, base_21 18.5, base_08 18.2 |
  | 0.25 | 6 | base_21 18.0, bang_07 12.1 |
  | 0.40 | 2 | bang_20 11.6, bang_19 11.5 |

- **Pattern** (`pg/probe_g.json`): the flung strands belong to clumps of 181-226 strands while the lock's median clump has 3-14. The
  same locks at another density can be fine (`hair_base_16` at 0.16: 0 bad; `hair_base_07` at 0.16: 0 bad, at 0.12 82 % bad), so it is
  not only the radius. `hair_back_03 / 05 / 12`, the only locks B4 and B5 curled, are clean. Order of prims is the same in both
  groom states, strands paired by `id`. The Curl VEX adds only `rad x ...` to a point, so the move is not in that wrangle's formula;
  likely the Curl's per-clump frame or its Resample on those clumps. Cause not traced (checker does not fix).
- **grooming-check sees it**: scene `qc/stack.hiplc` (Curl 0.8 cm / 0.12 on hair_base_07 and hair_back_12): `curl_radius_relerr_p95`
  **8.14** (limit 0.15), `curl_turns_relerr_p95` 0.63 (0.15), `effect_leak_share` 0.0011 (0; the root fade's w = 0 points moved). Variants
  (`qcv/`): the same Curl on hair_back_12 alone, or 0.5 / 0.16 on both locks: pass. So the metric is right and the groom is wrong.
- **Why nobody saw it**: B4's driver and B5's `i3` / `i4` ran Curl on hair_back_03 / 05 / 12 and judged moved points per lock
  only there; the Q16 B cost run (Curl 0.16 + Kink on every lock, **1.84x** cook, **2.865x** points, quiet machine) measures this
  groom, so its numbers do not say what a good curled groom costs. Done-when 3 ("each effect works on the scope ... given to it")
  and 5 ("each effect passes its own metric") fail for Curl on a whole-groom scope.

### 2. Done-when 6 fails on sh025 (known, still open)

sh025 frame 30 with a Curl: Curl + Kink **+0.1316 cm** (Curl alone +0.1338), limit 0.1; sh020 passes (+0.0002 cm). Same as B2 round 2
recorded (+0.132). Base alone +0.067. The plan lists the item as a done-when, so the item is not met; B2 traced it to the base groom's
piece deform (hair_back_13 +0.65, 14 +0.51, 01 +0.38, 16 +0.33), not to the effects, and did not move the limit (right). It needs
the user's waiver or a deform fix. Note the Curl in this measure includes the flung strands of blocker 1 on sh025's own locks only if
they are scoped there; B2's run used Curl on its test locks, so a re-run after blocker 1 is fixed is advisable.

## Should fix

1. **"Color by influence" / Show influence is a dead control** (`effect_view` is not a parm of the HDA; probe A:
   `effects_network` -> `{"solo": true, "view": false}`, `effects_view()` returns False). The Effects panel shows the toggle on
   every effect and the Properties line says in amber "This node's HDA does not draw it yet". The design (section 3, Design A) lists
   Show influence; B3 and B2 both record it as not built. Either build it or take the toggle out until it works.
2. **Solo is not what the panel says.** B2 round 2 (`grooming_fx.solo_view`) keeps every base effect running while an added effect is
   soloed; plan section 3 and the panel say "only soloed effects run". Panel strings: `ui_effects.py:568`, `:744`,
   `effects_panel.py:546`; docstring `grooming_effects.effects_solo`. Soloing a Kink on a lock that also has a Curl still shows
   the Curl gone (per B2), but Clump / Length / Frizz / Section stay. The user's solo wording needs to match the build (or the
   build the wording); the plan's section 3 still says the old rule.
3. **Done-when 4: a committed Length edit on a curled lock** takes **0.418 s** display cook (limit 0.3; quiet machine, `out_fx`,
   `i4_recook_length_set_1lock`, known). Kink add on the same lock 0.272 s passes with 0.03 s margin. The drag tick is under 0.3 s
   (B2 round 2), the release is not.
4. **The v0.2b fixture is not v0.2b.** accept's `--base` (`t109_v03_b2/base_suite`, labelled "the v0.2b release 0.1.43") has the v0.3 B1
   `model.py` (SCHEMA 8; same bytes as 76e850c) with the v0.2b HDA (same as 303d161); the tag v0.1.43 has a different HDA
   (sha1 02fd7de... against 14520e0...). A pure v0.2b (`git archive d3cd8e3`, SCHEMA 7, `v02b_suite/`) gives the same answer in my
   runs (below), so item 1 stands, but the label is wrong and "byte-equal to v0.2b" was never tested against v0.2b's own Python. Also
   definition 1 ("every lock of 2 runs equal to that lock in one of 5 base runs") is not stable: in my run it failed on Helen fresh and
   t98_q1 for lock 59 only (the builders' run passed). Lock 59 differs run to run in v0.2b too (helen_edited: old runs 4 and 5 of
   B5's own hybrid), so it is hairclump's spread, but a green acceptance should not depend on which 5 old runs were drawn.
5. **`qc_metrics.py` crashes on a Clump level larger than its lock** (`_clump_checks`, line 1883: `rms_over_size_p50` is None, the
   guard on line 1882 exists, the f-string does not). Scene: Clump levels 90 cm and 30 cm (sizes 0.9 / 0.3 in scene units, the unit is
   1 m) on every lock: `TypeError: unsupported format string passed to NoneType` after the whole cook. B4's rule is "not judged with a
   reason, never silent"; a crash is neither. The panel gives no warning for a 90 cm clump either (it warns for sizes under 4 strand
   spacings and levels that do not get smaller).

## Nits

1. Set effect parameters through the adapter are cleaned silently (`pa/probe_a.json`, a4): `radius_cm` -2 becomes 0.0, NaN and "abc"
   become the default 0.5 with no message, radius 100 cm and 50 turns/cm are accepted (cook 0.9 s, points x1.02). The panel's fields
   clamp; the adapter's return value does not say it changed the number.
2. `grooming_effects.effects_solo`'s docstring ("only they run") and `effects_network`'s ("view": bool (stub)) are stale (should fix 1, 2).
3. A reshaped lock's made mesh has 6,146 prims against 386 (128-ray rings, 16x); 61 reshaped locks would be ~375,000 prims in output 2
   and in the mesh publish. Only reshaped locks pay it; not measured on disk.
4. `a5` (an effect scoped to a drawn lock, then the drawn lock deleted): the effect's `locks` became `[]`; section 5 says an effect keeps
   ids of locks that went missing, as density layers do. Not verified: the drawn lock grew no strands in this probe (118,705 before and
   after), so the case is not proven either way.
5. The plan's solo / Show influence wording (sections 3, 8, Design) and the base-fixture sentence in the B5 block are the places that
   still say the old thing.
6. Offscreen grabs of the panel (`grabs/`, 5 states x 400 / 760 / 1100 px x UI 1 / 1.5, 30 PNGs, Segoe UI as Inter is missing): 0 overflow,
   1 small target (the Locks filter's own clear icon, as in B3). Two read by eye (Effects curl 400 px at 1.5, Section 400 px at 1): nothing cut.

## Evidence per item

### 1. Byte-equal (my own pure v0.2b baseline)

`eq/`: output 1 of `v02b_suite` (d3cd8e3, SCHEMA 7) against this head, `HOUDINI_MAXTHREADS=1`, 2 runs each, per lock digests
(`accept_v03_eq.py`). Strand and point counts equal on all 10 scenes (118,705 / 4,184,699 Helen; 116,542 / 4,065,470 shots; 118,622 schema 1).

| scene | whole-groom SHA-1 | note |
|---|---|---|
| sh020 rest, sh020 frame 30, sh025 rest | v0.2b equals v0.3, run to run | exact |
| Helen as v0.1 saved it (schema 1) | exact | |
| Helen fresh | v0.3 run 2 = v0.2b run 2; v0.2b runs differ from each other | 0 locks not in an old run |
| t97 p1 | v0.3 run 1 = v0.2b run 1 | |
| helen_edited, t98 p1 | new run 2 differs in lock 59 only | lock 59 also varies between old builds |
| t98 q1, t98 h1 (density layers) | old and new differ run to run | every lock equals one of the old runs, except lock 59 |

So v0.2b itself is not run-stable on Helen (hairclump), and v0.3 stays inside that spread, as S1 / B5 say. Shots are exact.
Not run: publish USD of sh020 (accept i1 did: same SHA-1, passes in my run).

### 2. Adapter calls, edge cases (`pa/probe_a.json`)

- Base effects: removing Clump -> `ValueError("the base effect 'Clump' cannot be deleted")`; moving Section up -> refused ("stays at the bottom");
  adding a Section -> refused; a missing id -> `KeyError`; move to index 99 -> False, order unchanged. Good.
- Section star + Override mesh on a lock tilted 0.6 rad at all 12 handles: cooks clean, no NaN, only that lock changes (3.2 s). Section with a Fill mask
  0.5 on it: clean.
- Everything on at once (Curl, Kink, Bend 30, a 3-level Clump on every lock): 11,990,067 points (x2.87), no NaN, no error (27 s, noisy).
- Downgrade (`pb/`): a v0.3 scene (a Curl and a star Section) in the pure v0.2b tool: `read_data` raises
  "groom_data schema 8 is newer than this tool (7); update MonoFX Suite"; the stored data is unchanged; the node errors on cook. As planned.
- Determinism (`pc/`): the three Curl option cases that B2 round 5 calls 1-ulp batch differences (phase_random 1, axis, default): 6 cooks each in one
  process (cold, warm, after an unrelated edit and back, cold): 1 distinct hash each. No difference seen.

### 4. Recook and cost (quiet machine, `out_fx/`, and probe C)

- 19 recook steps: every edit grows exactly the locks it reaches; the 3-lock Curl 0.38 s (limit 0.7); Kink add 1 lock 0.272 s, Bend 0.114, Clump 3 levels 0.192,
  Frizz 0.080; Kink / Length alone on a curled-free lock 0.197 / 0.179; removing and turning back on: 0 locks grown. Solo: 0 locks. Mine
  (probe C, single thread): a Kink on one lock changed only that lock; a Bend scoped to the group `hair_back` changed exactly its 20 locks; both back byte-equal after removal.
- Cost Q16 B: Curl 0.16 + Kink on every lock **1.84x** cook (medians of 5: 4.387 s -> 8.074 s), **2.865x** points. Migrated scene: 0.91x in the builders' run, **1.005x** here.
  (These are measured on the groom of blocker 1.)
- Curl cost per density (probe C, r 0.5 on every lock, cold cook, 1 thread, noisy): points x1.22 / 1.90 / 2.87 / 4.42 / 6.18 at 0.05 / 0.10 / 0.16 / 0.25 / 0.40 turns/cm;
  cook x1.17 / 1.22 / 1.21 / 1.52 / 1.65. Plan: 2.87x at 0.16 (limit 3), 4.65x at 0.25 (S2): matches.

### 5. grooming-check

- `qc/fresh_out`: Helen fresh, v006 reference: **PASS**, all 28 v0.2b checks, no effect reason (the stack does today's work).
- `qc/stack_out` (added Curl on 2 locks, a Kink on group `hair_bang`, a Bend on hair_back_08, a 2-level Clump of 0.9 / 0.3 cm, Section diamond + Override mesh on hair_bang_03):
  the 28 base checks pass; section (outside 0, bare 0.006, ring 0), clump (L1 0.278, L2 0.268, nested 1.0, across 0), length, kink (amplitude 0.042, crossings 0.024),
  bend (0.0 deg) and the stack's kink / maxseg pass; **Curl fails** (blocker 1). Frizz not judged (frizz 0).

### 9. Section and the made mesh (my own measure, `pd/probe_d.json`)

Hair outside output 2's made mesh: signed distance from every 6th point of every 8th strand to the nearest card prim of the same lock (`card_lock`), outside =
more than 0.2 cm out (the inside side is the one holding the median point). hair_back_05 / hair_bang_11 / hair_base_07, star (5 points, inner 0.45) with Override mesh:

| case | outside share |
|---|---|
| today's made box | 0.75 % / 0 / 0.15 % |
| star, w = 1 | 0.31 % / 0 / 0 |
| star, amount 0.5 | 0 / 0 / 0 |
| star, amount 0.2 | 0.04 % / 0 / 0 |
| star, ramp 0 -> 1 -> 0.3 | 0 / 0 / 0 |

The outer envelope (Q13 D) holds. Accept's own 25 Section checks pass in my run too.

### 8. Real-input GUI (`gui/ui100b`, `gui/ui150`)

B3's script `accept_v03_gui.py` (steps 1-18: Effects tab, rows, masks and paint, parameters, Section editors, Section handle mode, F2 / Del, save and reopen)
run by me at head ce1e7df on a copy of the GUI scene, secondary monitor (DELL U2720Q), `gui.lock` held, own prefs and PID, Win32 SendInput.
UI 1.0 (panel 398 px): **32 / 32**. UI 1.5 (panel 540 px): **32 / 32**. No foreign window took the foreground (`reclaims` empty). A first UI 1.0
attempt stopped itself at step p02 ("the cursor moved by someone else"), a person moved the mouse; the rerun was clean. Not covered by these steps: the
Curl blocker (the script's Curl is on one lock), a slider drag with preview, Show influence.

### The 1-ulp claim of B2 round 5 (checked, true)

Cross-process, single thread, Helen fresh, hair_back_05 only (`pu/`, 6 processes each). Curl with `phase_random` 1: 62 of 630,155 points differ in 3 of 6 runs,
by at most 1.5e-8 m (under 1 ulp); Bend random 40 deg: 96 points differ, 1.2e-7 m (1 ulp), in 1 of 6. Same counts of strands and points. So the claim holds:
a curled groom is not byte-reproducible run to run (a published curled USD neither), by 1 ulp in about 1 point in 10,000 or fewer. Cause not found by me either.
It matters only to a byte compare (which must allow 1 ulp), not to a key (keys are made from inputs; recook counts held in every run) or to the look.

## Not tested

- Beyond B3's 32 GUI steps: slider drags with preview, preview display (strand factor under 1), paint stroke undo, Show influence (does not exist), UI 1.25.
- A Detect that changes the lock list with a stack on; Section on a flipped lock; Section with a Curl above it (the `fit_u0` rule holds only while no later effect resamples).
- Multithreaded byte-equal; shot frames other than 30; an animated scalp; a publish into a real Monos project; UI 1.25.
- The cause of blocker 1 (not traced). Blocker 1's effect on sh025 (blocker 2's Curl) was not re-measured.
- qc_capture flipbooks (the per-effect influence views are not built).
- A pure v0.2b `qc_metrics` against v0.3 Helen fresh beyond the 28 checks listed.

---

## Round 2 (2026-12-04, head dc835da, headless only)

Verdict: **blocker 1 is fixed, every should fix and nit is fixed or answered, no regression found.** Two small items
remain (below). Evidence is in the sandbox `t113_v03_check/` (`out_r2`, `out_r2fx`, `pf_r2`, `pg2_r2`, `pd_r2`,
`qc_r2`, `qcv_r2`, `qce`, `qcg`, `ab`, `rc3`, `solo`, `pa_r2`, `plant_r2.py`, `plant_ring_r2.py`). My pure v0.2b fixture
(`v02b_suite`, `git archive d3cd8e3`) was used as `--base`, so the baseline is mine, not the lead's.

Counts: pytest 1665 passed, 4 skipped. `accept_v03` in full (172 checks): 164 pass, 3 false, 4 null, 1 not_here (GUI).
The 3 false: `known_option_cases_vs_fe9cc04` (item 1) and two recook timings (item 2). Nulls: 4 known recorded misses
(recook kink_add / length_set on a curled lock, ramp_share option, sh025 Curl 0.13 cm).

| Item | Result | My evidence |
|---|---|---|
| Blocker 1, Curl | **fixed** | Probe F (Curl on every lock of Helen fresh, 9 densities 0.05-0.4 turns/cm): locks over 4x radius **0 at every density** (round 1: 12-16 at 0.08-0.4, up to 20.7 cm). Probe G2 on hair_base_16 / 07: 0 strands over 2 cm (round 1: flung). `qcv` a/b/c/d and my `qc/stack.hiplc` through qc_metrics: all Curl checks pass (variant a radius 8.14 -> 0.010, turns 0.63 -> 0.028). accept's new `i3_curl_all_locks_*`: 6 of 6 pass (radius 0.010-0.021, turns 0.005-0.105, roots move 0). |
| Byte-equal vs pure v0.2b | holds | All 20 `i1_*` pass (Helen fresh / edited / as saved, t97 / t98 hips, sh020 / sh025 rest and f30, both publish USDs). The Sort after Resample changes nothing a v0.2b scene reaches. |
| Blocker 2, sh025 | waived (user), unchanged | 0.1316 / 0.1338 cm against 0.1; still the same, v0.4 must meet it. |
| Should fix 1, Show influence | fixed | Row menu, Properties toggle and Color by entry are behind `config.SHOW_INFLUENCE = False`; `set_influence` returns False; pytest covers it. Not seen in a GUI (no real input this round). |
| Should fix 2, solo wording | fixed, matches the build | Probe `solo/`: Curl + Kink on hair_back_05, a base Length x0.5 on every lock; solo Curl regrows only lock 5 (the other 60 keep their key, so base effects run) and its strands are the same state as Kink off (a cache hit, so nothing regrew). Wording in panel, tooltip, row notes and docstrings all say the same. |
| Should fix 3, Length on a curled lock | improved, **0.29 s not reproduced** | Interleaved A/B on one machine state (3 runs each, `ab/`): committed Length on hair_back_05 (Curl, Kink on it) **old 0.54-0.61 s, new 0.39-0.44 s** (-28 %). Other steps equal (clump3 0.28 / 0.27, frizz 0.11 / 0.11, bend 0.15 / 0.15). That day's machine was ~1.3x slower than round 1, so the quiet-machine equivalent is ~0.30-0.33 s: at the limit, not clearly under it. Length results unchanged (accept `length_*` option cases pass their own measure). |
| Should fix 4, fixture, definition 1 | fixed | Fixture is pure d3cd8e3; the Helen compare is lock by lock with v0.2b's measured spread (10 runs a scene); passes for all five Helen scenes on both runs. |
| Should fix 5, Clump | fixed | Oversized level 90 cm + 0.3 cm (`qce`): no crash, level 1 judged and fails (0.96), level 2 judged. Two oversized levels (`qcg`): "L2 (50 cm) has no clump of 2+ strands: not judged", the other level still judged and failing. A broken Clump (no clumps formed) is not hidden: it reads as a radius error, not "not judged". Panel warning pytest passes (90 cm warns, the default level does not). |
| Nits 1-5 | fixed / answered | Probe A (edge cases) same as round 1 except timing. Nit 3 (rings): below. Nit 4 kept by the lead's call. |

### Regressions looked for

- **Lighter made-mesh rings.** `pd_r2` (star w=1, amount 0.5 / 0.2, ramp; hair_back_05 / bang_11 / base_07): outside share 0-0.04 % (today's v0.2b-style mesh 0.75 %), worst 0.2 cm at amount 0.2. Round 1's star on hair_back_05 (0.31 %) is now 0 %. Output 2 prims 6,146 -> 818 (star w=1) and 1,010 (partly applied).
- **Section ring judged as a polygon, planted wrong shapes.** `plant_ring_r2.py`, rings built with the net's own rays (diamond 4, ellipse 32, box 25, star 17 / 20) against each asked shape: right pair **0.0002-0.0023** (limit 0.02); every wrong pair **0.074-0.39**, the closest being ellipse made for a box (0.074) and star inner 0.45 made for 0.6 (0.096): 3.7x the limit at least. A 4-vertex diamond is judged by its sides, not fitted by anything.
- **Curl turns as a signed angle, planted faults.** `plant_r2.py` (synthetic helix on a straight, a bent and a wavy base): correct reads radius -0.03..-0.05, turns 0.000; **radius 2x reads +0.90..0.94; turns 1.2x +0.20, 0.8x -0.20; no curl -1.0**. All fail 0.15. On the bent strand the correct curl now reads 0.000 (the old unsigned sum counted the bend). **Not caught: the wrong handedness** (turns the other way reads 0.000). It was not caught before either (the sum was unsigned); the plan sets no handedness, so a note, not a defect.
- **Cost of the fix.** The Sort adds ~0.04 s to a Curl edit (curl_add_3locks 0.52 -> 0.57 s, limit 0.7). Kink added on a curled lock 0.39-0.44 s against old 0.36-0.42 (same noise band).
- Edge cases (NaN, negative, huge values, orphan, all effects on, tilted lock + Section): same points and same errors as round 1.

### Still open (small)

1. `known_option_cases_vs_fe9cc04` is red: 4 Length option cases (`length_add_2cm`, `length_random_0.5_1`, `length_set_10cm_cut`, `length_subtract_2cm`) differ in bytes from B2's first build, as does `bend_random` / `curl_radius_ramp_turns_ramp` (recorded). The Length change moved every added Length's points, so these are expected; the accept script's list of recorded differences needs the 4 Length cases (their own measures pass).
2. Recook timings that miss 0.3 s on this machine in the quiet single-job run (`rc3`, 3 runs): kink_move_below_tilt 0.31-0.36, clump3_add 0.27-0.32, kink_alone 0.28-0.35, length_alone 0.27-0.34. The old build reads the same (A/B), so this is machine load, not a regression; the same cases passed on the quiet machine of round 1.

### Not tested in round 2

- GUI (no real input, the lead said headless): Show influence is gone by code and pytest only; the solo wording by code, pytest and the probe, not on screen.
- Multithreaded byte-equal; the panel's warning for an oversized Clump level on screen; a Curl with a ramp on turns on every lock; sh025 Curl after the Sort (still 0.13 cm; waived).
