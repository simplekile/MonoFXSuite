# MonoFX Motion Blur Fuse Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Fusion Fuse that adds engine-style (reconstruction filter) motion blur to an unblurred render
from its motion vectors and depth.

**Architecture:** One file `apps/fusion/Fuses/MonoFX_MotionBlur.fuse`: Lua controls + DCTL kernels run with
`DVIPComputeNode`, structured like MonoFX DOF (`MonoFX_DOF.fuse` on branch
`claude/dev-plugin-dof-fusion-4b021a`: its `run()` helper, `params` table, static tests). Checks: static
Python tests, Lua unit tests run by Fusion's own `fuscript.exe`, and a synthetic acceptance test that renders
generated EXRs in a separate headless Fusion and compares with an exact ground truth.

**Tech Stack:** Fusion Studio 21.2 Fuse (Lua 5.1, DCTL), Python 3 + numpy + OpenCV (EXR) for tests.

**Spec:** `docs/plans/fusion_motion_blur.md` (approved 2026-12-03).

## Global Constraints

- Tool: `Fuse.MonoFX_MotionBlur`, `REGS_Name = "MonoFX Motion Blur"`, `REGS_Category = "MonoFX"`.
- Inputs in this order: Image (`LINK_Main = 1`), Vectors (2, optional), Depth (3, optional).
- Different sizes, no Vectors, or a zero-length shutter: output = input image, unchanged.
- Energy 99.5-100.5 % of the input, no NaN, no negatives, alpha blurred with colour (premultiplied).
- Vectors and Max Blur are full-frame pixels: scale by `Width / OriginalWidth` (proxy).
- Static per-pixel jitter (no change between frames); defaults: Samples 16, Max Blur 64 px, Depth Softness
  2 %, tile 20 px, Shutter as in Houdini / Karma with open -0.25 / close 0.25.
- Never test in the artist's running Fusion: headless `Fusion.exe <comp> -render -start N -end N -quit`.
  A new Fuse registers only on Fusion start; the acceptance test copies it into
  `%APPDATA%\Blackmagic Design\Fusion\Fuses` (only when its content changed) and says so.
- Kernel-safe DCTL names only (`_floorf`, `_ceilf`, not `_floor` / `_ceil`); no input ID equals a control
  nest ID.
- This branch starts from main, without `apps/fusion/`: create the folder; do not merge the DOF branch.

## Review Focus

1. A still, sharp foreground over a moving background must stay exactly sharp (the most visible failure):
   Task 4's `still_bar` region check.
2. A moving object over a still background must blur outward past its own outline: Task 4's
   `leading_edge` check.
3. Empty depth (0, NaN, far clip 1e6) is far, not near: Task 3's synthetic plate puts NaN and 1e6 in the
   background; Task 4 checks no NaN reaches the output.
4. Image with alpha 0 regions (a render over black): no dark fringe where the blurred object meets alpha 0:
   Task 4's `alpha_edge` check (alpha stays in 0-1, colour <= alpha x max colour).
5. Proxy render: blur length halves at half resolution: Task 4's proxy run (`Proxy = 2`, the same comp)
   compares a down-sampled full-size result.

---

### Task 1: Shutter forms (pure Lua)

**Files:**
- Create: `apps/fusion/Fuses/MonoFX_MotionBlur.fuse` (only the marked Lua block and the class registration)
- Create: `tests/fusion/shutter_cases.lua`
- Test: `tests/test_fusion_motion_blur_shutter.py`

**Interfaces:**
- Produces, inside `-- BEGIN shutter` / `-- END shutter` in the Fuse (plain Lua, no Fusion calls):
  - `FORM_HOUDINI, FORM_BLENDER, FORM_FILM, FORM_UNREAL = 0, 1, 2, 3`
  - `shutter_interval(form, f) -> open, close` (frames, relative to the current frame). `f` fields:
    Houdini `{open, close}`; Blender `{position = 0 start | 1 center | 2 end, shutter}`; Film
    `{angle, position = 0 centred | 1 opening | 2 closing}`; Unreal `{amount}`.
  - `shutter_fields(form, open, close) -> f` (the inverse; for Unreal `f.exact = false` when the
    interval is not centred, `amount = close - open`).
  - `unreal_max_px(percent, width) -> px` (`percent / 100 * width`).
  - `shutter_text(open, close) -> string`.

- [ ] **Step 1: Write the failing Lua cases** in `tests/fusion/shutter_cases.lua`: it `dofile`s the
  extracted block (path in `arg[1]`) and asserts, printing `OK` at the end:
  - Houdini `{open=-0.25, close=0.25}`, Blender `{position=1, shutter=0.5}`, Film `{angle=180, position=0}`,
    Unreal `{amount=0.5}` all give `-0.25, 0.25`.
  - Blender start 0.5 -> `0, 0.5`; Blender end 0.5 -> `-0.5, 0`; Film opening 90 -> `0, 0.25`;
    Film closing 360 -> `-1, 0`; Unreal 1 -> `-0.5, 0.5`.
  - Round trip: for each form and each interval above that the form can express,
    `shutter_interval(form, shutter_fields(form, o, c))` returns `o, c` within 1e-9.
  - `shutter_fields(FORM_UNREAL, 0, 0.5)` -> `amount == 0.5`, `exact == false`.
  - `unreal_max_px(5, 1920) == 96`.
  - `shutter_text(-0.25, 0.25) == "open -0.25 / close 0.25 frames = 180 deg centred"`,
    `shutter_text(0, 0.5) == "open 0 / close 0.5 frames = 180 deg opening"`.
- [ ] **Step 2: Write the Python test** `test_shutter_forms`: extract the block between the markers into a
  temp `.lua`, run `"C:/Program Files/Blackmagic Design/Fusion 21/fuscript.exe" -l lua shutter_cases.lua
  <block>` (path from env `FUSCRIPT` first), assert exit 0 and `OK` in stdout; `pytest.skip` when fuscript
  is missing. Run `pytest tests/test_fusion_motion_blur_shutter.py -v`: FAIL (no block).
- [ ] **Step 3: Implement the block and `FuRegisterClass`** (fields as in Global Constraints,
  `REG_SupportsDoD = false`, `REG_Version = 100`). Numbers in `shutter_text` use `%g`.
- [ ] **Step 4: Run** `pytest tests/test_fusion_motion_blur_shutter.py -v`: PASS.
- [ ] **Step 5: Commit** `feat(fusion): MonoFX Motion Blur shutter forms`.

### Task 2: Synthetic plate and acceptance harness

**Files:**
- Create: `tests/fusion/motion_blur_plate.py` (plate + ground truth + comp writer + headless runner + metrics)
- Test: `tests/fusion/accept_motion_blur.py` (run by hand, not by pytest: renders take seconds)

**Interfaces:**
- Produces in `motion_blur_plate.py`:
  - `make_plate(out_dir, w=960, h=540, speed=(40.0, 0.0), shutter=(-0.25, 0.25)) -> dict` writing
    `image.0000.exr` (RGBA), `vectors.0000.exr` (R, G = pixels per frame, +x right, +y down, B = 0),
    `depth.0000.exr` (R), `truth.0000.exr`, and returning the region masks (numpy bool arrays):
    `still_bar`, `leading_edge`, `trailing_edge`, `far_background`, `alpha_edge`.
    Scene: a static checker background at depth 10 (8 px cells, 0.2 / 0.8), with NaN depth in its top 20 rows
    and 1e6 in the next 20; a 120 px square at depth 2, colour (1.5, 0.6, 0.2), moving by `speed`; a still
    40 px wide vertical bar at depth 1, colour (0.1, 0.3, 0.9), crossing the square's path; a second
    copy of the square over alpha 0 (right quarter of the frame has no background). Truth = mean of 256
    composites over the shutter interval (the exact blur, revealed background included).
  - `write_comp(path, plate_dir, tool_block, savers) -> None`: Loaders for the three EXRs, the tool,
    Savers (32-bit float, `OpenEXRFormat.Depth = 2`), as the DOF session's `make_test_comp.py` wrote them.
  - `render(comp_path, frame=0, proxy=1) -> None` (headless Fusion; raises on non-zero exit).
  - `metrics(result, truth, plate, masks) -> dict` with `energy`, `nan`, `neg`, and per region
    `mae` and `max_abs`.
- [ ] **Step 1: Write `accept_motion_blur.py`** with one check this task can already pass: render Fusion's
  own `VectorMotionBlur` (inputs found with the fusion MCP `get_tool(all_inputs=True)` on a scratch tool,
  set to Vectors R/G, Scale for 0.5 frame) and print its `metrics`; assert `far_background.max_abs < 1e-6`
  and `nan == 0`. Store its outline-band MAE in `baseline.json` next to the plate (used by Task 4).
- [ ] **Step 2: Implement `motion_blur_plate.py`**; run `python tests/fusion/accept_motion_blur.py --baseline`.
  Expected: prints metrics, exits 0. Look at `truth.0000.exr` once (snapshot / cv2): square smeared 20 px.
- [ ] **Step 3: Commit** `test(fusion): synthetic motion blur plate and headless harness`.

### Task 3: Fuse controls, pass-through, Prep and Vectors view

**Files:**
- Modify: `apps/fusion/Fuses/MonoFX_MotionBlur.fuse`
- Test: `tests/test_fusion_motion_blur_fuse.py` (static, the five checks of `test_fusion_dof_fuse.py`
  adapted: block names `MbParams` / `MbKernels`, the `run(req, "...")` pattern)
- Test: `tests/fusion/accept_motion_blur.py` (add `--passthrough` and `--prep` checks)

**Interfaces:**
- Consumes: Task 1's shutter functions; Task 2's harness.
- Produces: inputs `InShutterForm` (menu, the four forms; `NotifyChanged` shows that form's fields and
  rewrites them from the current interval with `shutter_fields`), `InOpen`, `InClose`, `InBlPosition`,
  `InBlShutter`, `InAngle`, `InFilmPosition`, `InUeAmount`, `InUeMax`, `InVectorType` (Karma
  motionvectors / Blender Vector / Generic XY), `InVectorScale`, `InFlipX`, `InFlipY`, `InMaxBlur`,
  `InSamples`, `InDepthSoft`, `InView` (Result / Vectors / Tile max / Front-back), inputs `InImage`,
  `InVectors`, `InDepth`. Kernel `PrepKernel(params, vectors, depth -> dst)`: dst = (vx, vy, depth, 1) of the
  **half** shutter displacement in pixels for centred intervals; for an off-centre interval it writes the
  centre offset too (see Step 3). `run(req, kernel, inputs, out, params)` as in MonoFX DOF.
- [ ] **Step 1: Write the static tests** (copy-adapt the five DOF checks). Run: FAIL (no kernels).
- [ ] **Step 2: Add acceptance checks**: `--passthrough`: no Vectors, Vectors of another size, and Houdini
  open = close = 0 each give `max_abs == 0` against the input image. `--prep`: View = Vectors renders without
  error and its R / G at a square pixel equal `speed x 0.25` (half of 0.5 frame) within 1e-4.
- [ ] **Step 3: Implement.** Prep: `v = vec x VectorScale x flips x proxy`; Generic XY and Karma use
  `(R, G)`; displacement covers `[open x v, close x v]`, stored as centre `c = (open + close) / 2 x v` and
  half-length `h = (close - open) / 2 x v`, length of `h` capped at Max Blur / 2 (Unreal: Max from
  `unreal_max_px`). Depth: 0, NaN, inf or >= 1e5 -> 1e9 (far). No Depth input -> 1 everywhere. The info
  line (`OutImage` metadata / `print` once per change) shows `shutter_text`. Karma / Blender defaults for
  Vector Scale and flips stay 1 / off until Task 6.
- [ ] **Step 4: Run** `pytest tests/test_fusion_motion_blur_fuse.py -v` and
  `python tests/fusion/accept_motion_blur.py --passthrough --prep`: PASS.
- [ ] **Step 5: Commit** `feat(fusion): MonoFX Motion Blur controls, pass-through, vector prep`.

### Task 4: Tile max, neighbour max, gather

**Files:**
- Modify: `apps/fusion/Fuses/MonoFX_MotionBlur.fuse`
- Test: `tests/fusion/accept_motion_blur.py` (add `--gather`)

**Interfaces:**
- Consumes: `PrepKernel` output (c, h, depth).
- Produces kernels `TileMaxKernel(prep -> tiles)` (one pixel per 20 x 20 tile: longest `h`),
  `NeighbourMaxKernel(tiles -> nmax)` (longest within `ceil(MaxBlur / 2 / 20)` tiles), `GatherKernel(src,
  prep, nmax -> dst)`; the views Tile max and Front-back read `nmax` and the classification.
- [ ] **Step 1: Write `--gather` checks** (shutter -0.25 / 0.25, speed 40, Samples 16, then 64):
  - `nan == 0`, `neg == 0`, energy 99.5-100.5 %.
  - `still_bar.max_abs < 1e-3` (exact sharp foreground).
  - `far_background.max_abs < 1e-6`.
  - On each edge band's visible part (`_visible`, the answer is in the input) mae <= 0.5 x the
    VectorMotionBlur baseline's; on its hidden part (`_hidden`, background the square covers at frame 0,
    only guessed) mae <= 1.2 x the baseline's (the user's pick, 2026-12-03: an 8 px checker makes any guess of
    the revealed colour wrong, so the whole band could not be held to 0.5 x).
  - `alpha_edge`: alpha within 0-1, colour <= alpha x 1.5 + 1e-4.
  - Proxy 2: the result, upscaled 2x (nearest), against the full-size result on the square's band: mae < 0.05.
  - Two renders of frame 0 are identical (static jitter).
  Run: FAIL (Result view is still pass-through).
- [ ] **Step 2: Implement the three kernels.** Gather follows McGuire et al. 2012 with the 2013 / UE
  refinements; the parts the tests do not pin:

```
// per pixel X: N = nmax of X's tile; if |N| < 0.5 -> dst = src(X)
// J = static hash(X) in [-0.5, 0.5]
// w = |h_X| > 0.5 && angle(h_X, N) > 45 deg ? h_X : N   (half the samples along each, alternating)
// weight_X = 1 / max(|h_X|, 0.5); sum = weight_X * src(X); total = weight_X
// for i in 0..S-1: t = lerp(-1, 1, (i + J + 0.5) / S); Y = X + c_X + t * dir_i
//   f = soft_depth_compare(zX, zY) (Y in front), b = soft_depth_compare(zY, zX)
//   a = f * cone(|t*dir_i|, |h_Y|) + b * cone(|t*dir_i|, |h_X|) + cylinder(.., h_Y) * cylinder(.., h_X) * 2
//   sum += a * src(Y); total += a
// dst = sum / total
// soft_depth_compare(za, zb) = clamp(1 - (za - zb) / (DepthSoft * min(za, zb)), 0, 1)
// cone(d, r) = clamp(1 - d / r, 0, 1); cylinder(d, r) = 1 - smoothstep(0.95 r, 1.05 r, d)
```

  Sample positions read with bilinear `_tex2DVecN` at the clamped integer neighbours (as DOF reads).
- [ ] **Step 3: Run** `python tests/fusion/accept_motion_blur.py --gather` and the static tests: PASS. If a
  threshold cannot be met, stop and report the numbers (do not loosen a threshold without the user).
- [ ] **Step 4: Commit** `feat(fusion): MonoFX Motion Blur reconstruction filter`.

### Task 5: Blender two-vector mode

**Files:**
- Modify: `apps/fusion/Fuses/MonoFX_MotionBlur.fuse`, `tests/fusion/motion_blur_plate.py`
- Test: `tests/fusion/accept_motion_blur.py` (add `--arc`)

**Interfaces:**
- Consumes: `make_plate`; add `make_plate(..., path="line" | "arc")`, writing for `arc` a 4-channel
  `vectors` (R, G = to the previous frame, B, A = to the next frame, as Task 6's S2 measures Blender; until
  then this convention) for a square moving on a circle of radius 200 px, 30 degrees per frame.
- Produces: Prep for Vector Type Blender writes two half-vectors (back, forward) and the gather walks the
  back one for `t < 0` and the forward one for `t > 0`.
- [ ] **Step 1: Write `--arc`**: with Vector Type Blender, `leading_edge.mae` is lower than the same plate
  run as Generic XY using only the forward pair (`(B, A)`), and all Task 4 invariants hold. Run: FAIL.
- [ ] **Step 2: Implement** (Prep stores the second half-vector in an extra image; Tile max takes the
  longer of the two).
- [ ] **Step 3: Run** all `accept_motion_blur.py` checks and pytest: PASS.
- [ ] **Step 4: Commit** `feat(fusion): MonoFX Motion Blur two-vector (Blender) mode`.

### Task 6: Spikes S1 / S2 on real renders, defaults per Vector Type

**Files:**
- Create: `docs/architecture/fusion_motion_blur.md` (numbers, as `fusion_dof.md` does)
- Modify: `apps/fusion/Fuses/MonoFX_MotionBlur.fuse` (defaults per Vector Type; From render button if S1
  finds the shutter in the EXR header)

**Interfaces:**
- Consumes: the fxhoudini MCP (render) and blender MCP; skill `karma-aov-passes-ocio` (pass setup) and
  `exr-aov-verify` (reading EXRs).
- [ ] **Step 1 (S1, Karma):** in a sandbox copy of sh025 lighting (never the artist's file), add an `mv`
  pass (`enablemblur=1`, AOV `motionvectors`), render frame 35 and 34 / 36 positions of one tracked point
  (a vertex of Helen's mesh projected with the camera), and write: units, per frame or per shutter, sign of
  x and y, the camera shutter (`shutter:open/close`), whether a shorter `mv` shutter shortens the vectors,
  and whether the EXR header carries the shutter. Ask the user before touching any render or file outside
  the sandbox.
- [ ] **Step 2 (S2, Blender):** the same with a two-frame Blender test scene (Vector pass, Motion Blur off):
  which pair is previous / next, signs.
- [ ] **Step 3 (S3):** render sh025 f35 beauty with Karma 3D blur (same shutter) as the reference.
- [ ] **Step 4:** set each Vector Type's default Vector Scale / Flip X / Flip Y from S1 / S2 (a
  `VECTOR_DEFAULTS` table, applied in `NotifyChanged` when Vector Type changes); add From render only if
  S1 found the header. Re-run every acceptance check and pytest: PASS.
- [ ] **Step 5: Commit** `feat(fusion): MonoFX Motion Blur Karma / Blender vector defaults`.

### Task 7: Shot check and notes

**Files:**
- Modify: `docs/architecture/fusion_motion_blur.md`, `CLAUDE.md` (one section pointing to it, like MonoFX
  DOF's), the user skill `karma-aov-passes-ocio` (the `mv` pass recipe from S1)
- [ ] **Step 1:** headless on a clone of a sh025 comp: Fuse vs Fusion's VectorMotionBlur vs S3's reference on
  Helen's outline and a still region: profile across the edge and per-region mean difference; flicker
  (second difference over frames 33-37 no higher than the unblurred input's); the spec's sweep (shutter 0 /
  90 / 180 / 360 degrees and open 0 / close 0.5, Max Blur 8 / 64 / 200, Samples 8 / 64, every View, every
  Vector Type, every Shutter-as-in form giving the same image). Write the numbers in the doc.
- [ ] **Step 2:** GUI check after a Fusion restart (ask the user first: it restarts their Fusion): scrub
  speed at 1920x1080, the form menu rewriting its fields. Screenshots to the user.
- [ ] **Step 3: Commit** `docs(fusion): MonoFX Motion Blur checks and notes`.
