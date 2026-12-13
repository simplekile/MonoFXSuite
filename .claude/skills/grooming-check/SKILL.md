---
name: grooming-check
description: Check the hair MONO Grooming makes before calling it good, with numbers and XGen-style shaded images, against an approved groom. Use it after any change to tools/fx/grooming (build_hda.py, the adapter, region or fit logic), before sending the user hair screenshots, before a commit or PR of the grooming tool, and whenever the user says the hair looks messy, tangled, sparse, spiky or "rối". Median distances and per-lock averages hid zigzag strands and half-bare meshes before; this check is what "the hair is fine" means.
---

# MONO Grooming hair check

Two scripts, both in `scripts/`. Run both: the numbers find problems a picture misses (a 150 deg
corner inside a dense lock) and the picture finds problems no number was written for yet (the
user's eye found the zigzags, the brush roots and the bare crown before any metric did).

Never open the real project. Use a scene in the sandbox (`E:/01 Dev/sandbox/claude/grooming/tests/`)
and write output only under `tests/<folder>/`. Reference groom for Helen (approved):
`E:/01 Dev/sandbox/claude/grooming/project_helen/01_assets/_characters/char_Helen/04_grooming/publish/v006/char_Helen_groom_publish.usd`.

## 1. Numbers (`qc_metrics.py`, hython, ~1 min)

```bash
hython .claude/skills/grooming-check/scripts/qc_metrics.py <suite> <scene.hiplc> <out_dir> --ref <groom.usd> [--fresh] [--mesh carried|modelled]
```

**Edited and drawn locks (v0.2b, 2026-11-22).** A lock whose shape the artist edited (control points, rotate,
redraw) is measured against its mesh piece CARRIED onto the edited spine (the node's `MESH_CARRIED`), not the
modelled piece it was bent away from on purpose; the mesh views and close-ups of step 2 show that carried mesh too.
`--mesh modelled` measures against the modelled mesh, for comparison only (Helen with three edited locks: carried
passes, modelled fails `tip_center_off_worst` 1.67 and `lock_outside_worst` 1.0; t83). The reference is always
graded on the modelled mesh. A lock drawn on the skin has no mesh: its strands are left out of every mesh number
(distance to the mesh, on another lock, coverage, width / start share / shape) and the report says so; it counts in
the shape checks, in density and in the skin, and its own section measures roots on the skin, strands against
density x max(its skin, its cross-section), and hair width / thickness at 0.3 / 0.5 / 0.7 / 0.9 against the set ones,
with two checks added only on a groom that has a drawn lock (`drawn_root_skin_worst_cm` 0.0025, `drawn_width_off_worst`
0.20, the plan's "Done when"). The report lists the edited locks with their mesh numbers. With no edit and no drawn
lock every number is the one before v0.2b (t55's 27, checked in t83 and by `accept_v02b.py` r2); q1 there checks an
edited groom.

**Latest join (v0.2b, 2026-11-23).** Skin owned by a lock whose Latest join (`join_limit`) is under 1 is left out of
`skin_thin_share` / `lock_skin_thin_worst`, as skin under floating mesh is: the artist set its late roots to start the
lock. It gets its own section (`latest_join_skin`: its bare share and its thin share were it judged, reported) and one
check added only then, `latest_skin_uncovered` (no hair point of any lock within 5 mm: bare at the skin's surface, not what
a camera sees; at most 0.05). With no lock
under 1 the checks and numbers are the ones before.

**Hair inside / filling its mesh (v0.3 W2B, 2026-12-06).** Five checks on every lock with a mesh (`mesh_fill`, W2 phase
A's rings): `lock_inside_worst` (share of the hair inside its mesh's cross-section, at least 0.45),
`lock_fill_w_low` / `_high` (hair p5-p95 across the width over an even fill of the section, body, 0.80 .. 1.35),
`lock_edge_reach_low` (t202: hair p1-p99 across the width over the same of an even fill of the section, body, at least 0.90: the outer
strands reach the mesh's edges; `mesh_fill.reach_w_lowest` lists the lowest) and
`lock_fill_d_low` / `_high` (the same in depth, 0.50 .. 1.50). Limits and their causes: `references/checks.md` and the
plan's "W2 phase B part 1". The report's `mesh_fill` lists the lowest and the farthest locks.

**Effects stack (v0.3, 2026-12-03; plan `docs/plans/grooming_v0_3.md` section 9 and block B4).** When the groom's
stack does more than the migrated v0.2b stack (`stack_reasons`: an added effect on, Clump with 2-3 levels, Length or
Frizz set away from neutral on some lock, a Section shape that runs), every check above runs on the BASE groom (v0.2b's
chain: added effects off, Section off, Clump at its first level; limits unchanged), and then each effect is measured against its own parameters: the groom is cooked with
the stack up to the effect and up to the one under it (effects above it off, so Section is measured with Clump off),
strands paired by (lock_id, id), each lock judged on its own and the worst lock reported (one lock done wrong must not
hide in a groom-wide p95). Read from `groom_cache`, which keeps `fit_blend` and `clumpid2` / `clumpid3` (output 1
carries the contract only). `--effects` forces this, `--no-effects` skips it. Per effect (`EFFECT_LIMITS`):
Curl radius and turns (helix fit, p95 rel. error 0.15), Kink amplitude (median within 0.10) and zero-crossing rate
(within 0.20 of 0.72 x f, only with 4+ points a noise period), Frizz the same against today's noise gain, Length
(p95 rel. error 0.02), Clump levels (root rms / size within 0.25 of 0.27, nested 0.99, no clump across locks), Bend
(tip turn p95 within 5 deg, against the network's soft approach to down), Section (outside the key's shape p95 0.05 of its radius, bare cells over an even scatter
0.05, the made mesh's ring the asked shape within 0.02; each point at its own u (`fit_u0`), frame from the spine there,
centre and size fitted to the rings either side; root fan left out), a leak (points with w = 0 that moved: 0), and today's
kink_p95 / maxseg on the whole stack. A metric that cannot be read says "not judged" and why (variation, a ramp under
Bend, a random range under Length, w under 1 for Section, too few strands). The report's "Effects" table lists them.
Probes that showed each one passes its control and fails a planted fault: sandbox `tests/t111_v03_b4/` (`report.md`).

`--fresh` empties the groom data and runs Detect and Split regions first: use it after a change to
root detection, spines or regions, since a scene keeps what was detected with the old code.
A scene also keeps the parm values it was saved with, so after changing an HDA default the old
value still applies there: for Helen, rebuild the check scene with
`tests/t17_check/t17_make.py <suite>` (reverts every parm, fresh Detect and Split).
It measures the HDA's output 1 "Groom" at rest (`GROOM_REST`: every lock not excluded, full, whatever
the view; `HAIR` on a node built before it) against its own hair mesh and
writes `qc_report.md` / `.json`:

- **checks**: each with ours, the reference, the limit and what it catches. A limit is an absolute
  value or 1.5x the reference, whichever is larger. `passed` is the verdict; hython's exit code is not
  reliable (Houdini 22 segfaults on exit), read the report.
- **worst locks**: the 8 locks most over the limits, with their numbers; start there.
- **along the strand**: root-to-tip tenths with distance to the mesh and corner angles. It says
  where a problem sits: the root (regions, root pull), the middle (surface fit) or the tip (length,
  frizz).

- **roots and shape per lock**: strands against density x area, root spacing against the even
  spacing (bunched roots), hair width / mesh width by tenth of the lock (does the end narrow like the
  mesh), centre offset at the tip, and folds against the mesh's direction. Numbers, so a lock that
  looks fine but grows from a 2 cm spot of a 7 cm region still fails.

What each check means and what usually causes a failure is in `references/checks.md`. Read it
before changing code for a failure.

## 1b. Shot metrics (v0.4, hair rebuilt from the animated rig mesh)

`qc_metrics.py` holds them as pure numpy functions, lengths in cm; limits in `SHOT_LIMITS`, from
`docs/plans/grooming_v0_4.md` section 7. Not wired to a scene yet (W5 feeds them from a shot).

| what | function | limit |
|---|---|---|
| roots off their bound scalp face (the face each root was bound to at rest, on the animated scalp; 2026-12-13) | `root_gap`, `shot_lock_frame`, `judge_shot` | no lock-frame p95 over 0.1; single worst root under 0.02 |
| stretch of the first 35 % | `stretch_first` | 1.45 x rest, every strand (lock p95 beside) |
| joint turn in the root half | `joint_turn` | 30 deg, graded on sh025 (`grade_joint`) |
| frame to frame step | `consecutive_pairs`, `shot_step` | 1.4 x the tube's, every pair of frames |
| folds | `is_fold` | 0 (a fold the tube also makes is not one) |
| strand points to the tube | `judge_tube` | p95 frame minus rest within 0.1, whole mesh and each own tube |

`triangulate` + `mesh_distance` do the distance without Houdini (a quad is fanned, not bilinear as `xyzdist`).
Control and fault cases: `tests/test_grooming_check_shot.py`. Run them after any change to a metric.

## 2. Look (`qc_capture.py`, Houdini GUI on the secondary monitor, ~3 min)

Images come from a viewport flipbook, never a screen grab (a grab took whatever window covered the
screen: a browser video once). "Ours" is the HDA's output 1 "Groom" (`GROOM`, the strands), not output 0 "Display", which
packs each lock with its colour inside, so the XGen look could not reach the strands and every "ours"
image before 2026-11-12 was flat colour per lock: they show lock shapes only, not strands.

```powershell
$env:QC_SUITE="<suite>"; $env:QC_HIP="<scene>"; $env:QC_OUT="<out dir>"
$env:QC_REPORT="<out_dir of step 1>/qc_report.json"; $env:QC_REF="<groom.usd>"
houdini.exe -foreground .claude/skills/grooming-check/scripts/qc_capture.py
```

Shots: front, back, left, right, top, three-quarter, crown (`QC_VIEWS=front,crown` for fewer); the
same of the hair mesh (`mesh_*`) and of the reference (`ref_*`);
the 4 worst locks of the report alone (`lock_<name>_a/b`). Shading is XGen-preview style, computed in
VEX per camera (Kajiya-Kay highlights, darker roots, value variation per strand), no shadows: a
strand that leaves its lock or turns the wrong way catches the highlight differently from its
neighbours. Shadows were tried and hid the inside of the groom in black.

**Per lock** (`QC_COMPARE=hair_base_01,hair_bang_10`, `group:hair_base` or `all`): one image per lock,
`cmp_<lock>.png`, with its mesh, our hair and the reference's strands of that lock (each reference
strand goes to the lock whose mesh is nearest most of it) side by side, front and side rows. About
40 s a lock; whole-groom shots are skipped. This is how a lock-shaped problem shows: Helen's crown
caps (wide, short) came out as narrow twisted ribbons while every other lock matched.

**Shot** (`QC_FRAMES=0,60,120`, a scene with the animated hair mesh wired): Shot deform on, one view a
frame (`QC_VIEWS` for more): `shot_<view>_f<frame>` (ours deformed) and `shot_mesh_<view>_f<frame>` (the
animated hair mesh, same camera). Nothing else is shot.

**One lock in a shot** (`QC_FRAMES` and `QC_LOCKS=hair_bang_11`): that lock alone of output 1 at each frame, deformed,
(`shot_lock_<name>_<view>_f<frame>`) and its animated mesh piece shaded alone (`shot_lock_mesh_...`), same camera: the
two overlay pixel for pixel (tint one over the other). The camera frames the animated piece grown by `QC_LOCK_MARGIN_CM` (3), shrunk to
`QC_LOCK_ZOOM` (0.55) about its centre (frameBoundingBox leaves a wide border), so the same lock
unedited, moved 2 cm and moved 5 cm (three scenes) gets the same camera at a frame: put them side by side. A drawn
lock is framed on its own hair. The whole-groom shot pictures are skipped. Before 2026-11-22 the only per-lock shot
was compare mode, which framed the rest mesh and the deformed lock together (~330 m apart in sh020 / sh025): empty
pictures. The rest-pose `lock_<name>` close-ups now blast output 1 by lock id too (they soloed by the eye, which
output 1 ignores, and showed the whole groom). Compare mode adds the modelled piece as a column for an edited lock
(`carried mesh | mesh as modelled | ours | reference`) and frames a drawn lock on its hair alone.

Wait for "done" in `capture_log.txt`, then kill the Houdini it started (it often hangs on exit):
only the process whose command line has `qc_capture`, never the fxhoudini MCP's.

Look at ours next to `mesh_*` and `ref_*` for the same view, then the worst-lock shots. Where ours
differs from the reference, the mesh tells whose it is: ours follows the mesh by design, so a
reference groomed past its mesh (Helen's v006 fringe) is a question for the user, not a bug. Say what you see in
words before judging: bare patches, strands crossing a lock, fans at the root, brush tips, zigzags.

## 3. Report

To the user, in Vietnamese: PASS/FAIL, the failing checks with ours vs reference, what the images
show, and what you changed or will change. Send the crown and three-quarter pairs (ours, ref) and the
worst-lock shots with SendUserFile. Do not call the hair good while a check fails or the images show
a problem the numbers missed; add a check for such a problem (see `references/checks.md`) so it is
caught next time.
