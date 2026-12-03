# t97: independent check of the Edit points redesign (B1'-B5')

Head: `386be3c` (`claude/grooming-v02b-lead-e66126`), Houdini 22.0.466, Helen sandbox scene (copies).
Checker session; no feature code changed. Evidence paths are relative to
`E:/01 Dev/sandbox/claude/grooming/tests/t97_independent_check/`.

**Result: 0 blockers, 10 should fix, 8 nits.**

## What was promised (plan v0.2b blocks, grooming CLAUDE.md, t90 / t91)

- Mockup A: Houdini's xform handle on the picks (T / R / E sticky), disc handles whose picture is the hit area, a tilt
  ring and a Tilt field, a Redraw toggle, an icon tool bar.
- Select and Edit as two steps; Shift adds, Ctrl removes, Ctrl+Shift toggles, N / Shift+N; box; double-click;
  Esc: Edit -> Select -> off; Edit never picks another lock.
- A pick change is one undo step; one writer of focus / strands / X-ray; hover outline and tooltip.
- A dragged root stays on the skin; several handles move together.
- Tilt: stored per handle, monotone between handles, within 5 deg of the asked angle at the handle, applied after
  `strand_smooth`, kept in shots; no tilt = the groom as before; the scalp case is a known limit (t6).

## Results

| What | Result |
|---|---|
| pytest, whole repo | 1511 passed, 3 skipped (98.72 s) |
| `accept_v02b.py`, full (`accept_all/`, 3767 s) | 51 checks: 42 pass, 5 not_here, 2 not graded (t6 known, s2 flipbooks), 2 fail (t3 time, s6) |
| s6 | fails; all 50 count entries equal t93's (B2') |
| t6 (known limit) | hair_base_07 52 -> 10670 strand points under the scalp (+10618), 1.3811 cm; hair_bang_11, hair_back_05 +0 |
| t9, shots | sh020 frames 10,25,45,60,75,105,135; sh025 frames 5,20,25,30,40,50: worst 0.067 deg from rest, roots 0.0 |
| r1 / x1 | r1 old-build spread 0.00216 cm, passes; x1 ratio 1.032 (B2' 0.998) |
| `accept_v02b_gui.py` full, UI 1.0 (`gui/acc_full/`) | **incomplete**: 26 of 26 checks run passed, then stopped at `u1_undo_walk`: "the cursor moved by someone else". Not rerun |
| checker's GUI steps (`gui/t97_*`, `gui/disc125`, `gui/panel150`) | findings below |

### t3 display time, traced (lead's request; limit 0.30 s unchanged)

`hair_back_05` display cook in seconds. The angles are identical in every run (bang_11 off 0.4902 deg, back_05 off
4.0577 deg), so only the time moved.

| Run | back_05 | bang_11 |
|---|---|---|
| full run 02:31 (`accept_all`) | **0.350 FAIL** | 0.061 |
| alone 03:35 (`t3_again`) | 0.145 | 0.023 |
| quiet x5, CPU 6-13 % before each (`t3_q1..q5`) | 0.167, 0.157, 0.146, 0.152, 0.150 | 0.022-0.024 |
| 32 busy processes on 32 logical cores x3 (`t3_load1..3`) | **0.416, 0.508, 0.493 FAIL** | 0.070-0.094 |
| B2' (`t93_b2_network/accept_all`) | 0.148 | 0.023 |

Cause: CPU contention. Load alone reproduces the failure; quiet runs sit at about half the limit. In the full run the
other timings were slow too (e2 0.22 / 0.24 / 0.317 s against B2' 0.144 / 0.158 / 0.21). Another session's GUI
Houdini was open then and pytest overlapped the start; **which process took the CPU during t3 was not measured.**

## Should fix

1. **The Tilt field keeps keyboard focus after Enter.** `tools/fx/grooming/ui_spine.py:386-394`.
   GUI, UI 1.0 (`gui/t97_keys/`): pick a handle, type 25 + Enter in the field, move the mouse over the viewport, press
   `=`, `N`, `Esc`. Focus stayed on `TiltField`; the field read `25°=` then `25°=n`; the handle count stayed 4, picks
   unchanged, Esc did nothing. In `gui/t97_s100b` the same made - / + / N dead until a viewport drag.
2. **A published drawn lock's tilt is silently dropped on import** when the scene has the same drawn lock untilted.
   `apps/houdini/grooming_adapter.py:3366-3368` (dedup by name and curve only). Pure Python: scene tilt [] and
   published [0, 0.8, 0, 0] give result tilt [], and the report lists nothing edited. Mesh locks do take the published
   tilt. (Width / taper hit the same dedup before this change.) Not run in Houdini.
3. **Rotate / Scale with several roots picked previews the roots where they will not land.**
   `grooming_points_state.py:1675-1678` snaps a root to the skin only in mode "move".
   GUI, real handle drag, hair_bang_11 + _12, all 8 handles (`gui/t97_roots2/`):

   | Mode | Preview root off skin, cm | Committed, cm | Preview to commit, cm |
   |---|---|---|---|
   | move | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
   | rotate | 0.341 / 0.390 | <1e-5 | 0.341 / 0.390 |
   | scale | 0.353 / 0.432 | 0.0 | 0.353 / 0.432 |

   hython replica of the same path (30 deg rotate): 0.385 / 0.334 cm (`probe/probe.json`).
4. **With several roots picked, a press at the gizmo's centre turns the tilt.** The pivot (mean of the roots) lies
   among the root rings and the ring is tested first (`grooming_points_state.py:609-622`, `1266-1275`). GUI
   (`gui/t97_roots2`: hover at offset (0,0) is "ring" in move, rotate and scale; `gui/t97_roots`: three presses at the
   centre each wrote "MONO Grooming: Tilt handle", none moved a root; HUD -32.3 deg mid-drag,
   `shots/t10_mid_t_gl.png`). In two of the three modes, presses 45 px above / below the centre started a box instead.
5. **Esc during a disc or ring drag turns the same held button into a box select.** `escape()`
   (`grooming_points_state.py:2009-2016`) clears `cur`; the next mouse event with the button down runs `_press` again
   (`1231-1244`). GUI (`gui/t97_s100b`): the move / tilt is dropped (0.0 cm), then a box gesture runs. After the ring
   case, release wrote a "Pick handles" step and emptied the pick (`{32: [2]}` -> `{}`).
6. **Esc with the right-click menu open leaves the menu and steps the tool back** (Edit -> Select). The key filter
   takes the Esc (`grooming_points_state.py:161-184`; STATS esc +1). GUI `gui/t97_menu`. The menu is Houdini's own
   window, so Qt's popup check does not see it. The old filter at f4074d6 was similar.
7. **The HUD's handle mode is stale until a handle drag.** `grooming_points_state.py:1668-1670` mirrors only the last
   drag's mods. GUI (`gui/t97_s100`): after R and after E with no drag the HUD said "Move";
   `shots/t2_hud_edit_E_gl.png` shows the scale gizmo and "Scale Tool" with "Move" in the HUD. t91 asked for the
   current mode.
8. **`grooming-check` fails on a tilted groom; the same groom untilted passes.** hython, v006 as `--ref`: a drawn lock
   (width 2.0, thick 0.6, taper 0.3), tilts bang_11 90 deg mid, back_05 90 deg mid, bang_05 -60 deg tip, drawn 45 deg
   mid. 2 of 29 fail: `lock_turned_worst` 0.224 > 0.10 (hair_back_05 only; `qc_metrics.py:1148-1151`) and
   `drawn_width_off_worst` 0.321 > 0.20 (station width ratios 0.819 / 0.792 / 0.679 / 0.825, thickness 0.816 / 1.129 /
   1.763 / 0.926). Control without tilt: no fails (drawn width_off 0.181) (`probe_qc_ctrl/`). The drawn check
   (`qc_metrics.py` about 900-945) measures along the untilted axes, so at least that one is likely the check, not the
   hair. B2' never ran this. Limits were not changed.
9. **Flipped lock: tilt turns where the rule says 0. Needs a builder look, not traced.** hython, hair_bang_11 with
   `root_flip`, regions updated, 45 deg at handle 1 (share 0.333), per-strand turn measured (expected) at share
   0.2: 41.2 (31.3), IQR 13.3; 0.333: 49.7 (45), IQR 7.1; 0.5: 27.5 (22.5), IQR 9.0; 0.667: 8.3 (0), IQR 9.5;
   0.8: 11.1 (0), IQR 12.0. Unflipped: 33.5 / 45.9 / 21.6 / 0.08 / -0.06, IQR <= 2.3 (`probe_flip_trace2/`).
10. **GUI checks that cannot fail on what they name** (`accept_v02b_gui.py`):
    - `u1_panel_follows` (1127-1130) drops any row whose panel selection is not a list, so a panel stuck on
      ("none", ()) passes;
    - `u1_undo_walk_one_step_each` (1121-1124) passes every undo depth that has no mark;
    - `i1_points_then_paint` (1177) accepts tool "paint" or "points";
    - the `s0_setup` width test is trivially true when the panel is at its minimum width.
    `test_grooming_points_state_source.py` only reads strings.

## Nits

1. Edit's right-click menu says "Pick all locks (N)" / "Pick no lock (Shift + N)" although the entries act on handles:
   `grooming_points_state.py:1837-1843` keeps the first (Select) label of a repeated id. Seen in the GUI
   (`gui/t97_s100b/shots/t1_new_1.png`).
2. Esc during a drag of Houdini's handle does not cancel it: the move was written (2.17 cm, "Transform Handle
   Change"). `escape()` returns while `hdrag` is set (2017-2018).
3. Esc in Display Options steps the tool Edit -> Select and the window stays open. The filter's docstring says "from
   anywhere in Houdini's window", so this is as written; an artist may not expect it.
4. Tilt on a carried floating mesh has no root fade (strands have one): 90 deg on all handles of bang_11 moves 398
   mesh points up to 1.65 cm; strand turn at share 0.03 is 57.4 deg, strand roots move 0.0.
5. + after a tilt re-samples it and lowers the peak: drawn lock [0, 0, 54.2, 0] -> [0, 0, 27.1, 47.0, 0] deg
   (GUI). Expected from re-sampling; the artist's 54 deg is not kept.
6. Dragging an unpicked handle writes two undo steps (pick, then move) (`grooming_points_state.py:1294-1297`; read in
   code, not counted in the GUI).
7. `points_keys.handle_draw_radius` (`points_keys.py:594-597`) now ignores its `ui_scale` argument.
8. Panel minimum width: 383 px at UI 1.0, 477 at 1.25, 569 at 1.5. At UI 1.5 and 540 px the axis icon overlaps the
   colour menu (`gui/panel150/shots/p9_edit_handle_panel.png`). `p9_panel_fits` also flagged one 30 px icon button
   against a 63 px size hint, which looks like a false alarm. Not compared with the old build.

## The two loosenings in B5'

- **Source test (one hotkey binding allowed): justified.** Real Shift+= ran Houdini's viewport subdivision. The
  forbidden strings were replaced by a test that allows exactly one `addDefaultBinding`, for "Shift+=".
- **`HANDLE_DRAW_RATIO` 15.5/24 -> 15.5 x 1.25/24: justified.** Three earlier measurements give drawn px = 1.233 to
  1.239 x radius x UI scale. Measured here after the fix at UI 1.25: all four discs 30 px (wanted 30); click 13 px from
  the centre picks, 18 px does not (radius 15), both sides (`gui/disc125/`).

## B5's untested list, now checked (GUI, real input, UI 1.0)

- **Y / M after E** (`gui/t97_s100`, t3): each drag committed what Houdini's handle did, undo exact (0.0 cm). From T,
  the drag was still a move after one and two Y presses and a scale after three; after E, Y it stayed scale; R, Y gave
  move; T, M move; R, M rotate. The drag always starts at the gizmo's centre, so this does not map Houdini's Y cycle.
- **Drawn lock in Edit:** disc drag, T + handle drag, ring, +, N + R about the root, root drag (root 0.0 cm off skin)
  and Redraw each acted, one undo step each. - did nothing at 4 handles (`HANDLES_MIN`; the script wrongly expected 3).
- **Two locks in Edit:** unpicked disc drag moves both the same; one ring and the Tilt field set both; N + T / R and a
  box work. The - / + / N rows of `gui/t97_s100b` t7 are void (finding 1 had the keys).
- **Right-click menu:** opens; Pick all, Pick no, One handle more / fewer and Back act. "Redraw, next drag" was
  clicked, but **whether it armed Redraw was not verified** (the script read the wrong field).
- **HUD:** read in Edit, Select and Draw lock (finding 7).
- Tilt-ring Esc and disc Esc (finding 5).

## Harness notes

- `gui/t97_s100` t4a pressed on the gizmo, not a disc (that became nit 2); its t6 / t7 died on a `log()` argument clash,
  fixed and rerun in `gui/t97_s100b`. Its `t1_menu_opens_in_edit` False is wrong (it looked for a QMenu).
- `gui/t97_s100b` `t6_drawn_gestures` False is only the - row above.
- `gui/t97_roots` `t10_preview_roots...` True is **void** (no drag took the handle); use `gui/t97_roots2`.
- `probe_flip/` first flipped result (35.2 deg) is void (stale regions); its "clump0" variants changed no parm and
  are not a control.
- GUI runs used `gui.lock`, own pref dir, the secondary monitor, and killed only their own PID. By the time they ran
  the other session's Houdini was closed. The timing load used 32 short-lived processes of this session.

## Not tested

- The full GUI acceptance after k5 / p1: `u1_undo_walk`, `f1_flicker`, `i1`, `i2`, `k1e` (stopped by a cursor move).
  B5' reports them passing; not confirmed here.
- Full GUI acceptance and the `scale` run at UI 1.5; disc and hit size at UI 1.0 / 1.5 by the checker's step.
- The user look (flipbooks of a tilted groom judged by eye); real hand feel.
- Findings 2, 8, 9 in the GUI. Keypad keys, Shift+Y / Shift+M, handle pivot mode.
- Other text fields keeping focus (Handles, Draw lock width / thickness / taper).
- Tilted shot frames beyond the acceptance's own list; any scene but Helen.
