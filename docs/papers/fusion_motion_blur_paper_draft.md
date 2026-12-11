# Plausible Is Not Enough: Measuring a Vector Motion Blur Against 3D Motion Blur in Production

*Draft, 2026-12-10. Target: a production talk or short paper (DigiPro, SIGGRAPH Talks, or JCGT). Every number
comes from `docs/architecture/fusion_motion_blur.md` and the acceptance harness
`tests/fusion/accept_motion_blur.py`. `TODO` marks what must be measured or decided before submission.*

## Abstract

Rendering motion blur in 3D is expensive and fixes the shutter at render time. Compositors therefore blur an
unblurred render with its motion vectors. The tools they use smear across depth, add light and break on small
fast objects. Real-time reconstruction filters (McGuire et al. 2012) handle depth, but they were made to look
plausible in a game, not to match a renderer.

We describe MonoFX Motion Blur, a reconstruction filter for a compositor (a DCTL Fuse for Blackmagic
Fusion). It takes an unblurred image, its motion vectors and its depth. We measured it against the renderer's
own 3D motion blur (Cycles, Karma, Fusion's 3D renderer) on synthetic plates and 3D scenes built to break
vector blur: spinning tilted geometry, packed particles in a curl flow, and spark fountains at six depths with
streaks up to 300 px. We also measured it on a production shot.

Each change we made to the filter is kept only if it lowered the per-object error against that truth. The
changes are:
- coverage-density weights;
- compositing the front layer instead of averaging it;
- the path test;
- several gather directions per tile;
- bilinear tile blending;
- edge-vector repair;
- a depth test that follows the surface's slope.

On the production shot the error against Karma's 3D blur in fast regions falls from 0.0979 (Fusion's
VectorMotionBlur, scale 0.5) to 0.0548. On deep spark fountains the streaks keep 0.92-1.03 of Cycles' light,
where the stock tool gives 1.5-3.3. A 46-frame 1080p shot runs in 12 s headless.

## 1. Introduction

- The production case. A Karma shot (sh025) took 6.3 min a frame with 3D motion blur against 4.0 without. The
  shutter cannot be changed in comp. Hair, particles and fast props are what artists blur.
- What artists saw with the stock tool:
  - still foreground smeared by the moving background;
  - sparks 25-50 % too bright and short;
  - torn edges where noisy vectors alternate between layers.
- The claim: a reconstruction filter can come close to the renderer's own blur, if each design choice is
  judged against that renderer and not by eye.
- Contributions:
  1. a filter whose sample weights do not depend on the sample count, and that keeps energy (99.9-100.1 %);
  2. a set of fixes for production inputs, each measured on its own: filtered edge vectors, noisy vectors
     from low-sample renders, crossing particles, revealed background, and depth tests for packed particles
     against tilted solids;
  3. a test method and scenes with exact or renderer truth and per-object inside / edge errors, and the
     ideas that did not survive it, with their numbers (section 7);
  4. vector conventions of Blender, Karma and Fusion 3D as measured, and the shutter mapping between them.

## 2. Related work

- Reconstruction filters: McGuire et al. 2012 (tile max, neighbour max, depth classification); McGuire 2013
  (half of the samples on the pixel's own path); Guertin et al. 2014; Jimenez 2014 (CoD: AW); Unreal Engine's
  motion blur.
- Compositing tools: Fusion VectorMotionBlur, Nuke VectorBlur, RE:Vision RSMB. TODO: measure Nuke and RSMB on
  the same scenes, or state why not.
- Stochastic 3D motion blur (the truth here) and its cost.

## 3. Inputs and conventions

- Inputs: linear unblurred image, vectors, depth (0, NaN, inf or >= 1e5 = far).
- The shutter is one interval [open, close], entered as Houdini, Blender, Film or Unreal. All four give the
  same image (difference 0).
- Measured vector conventions (a table in the paper):
  - Blender: X, Y = motion to the previous frame; Z, W = minus the motion to the next frame; y up.
  - Karma: the vector is the motion over the render's shutter, not per frame (0.483 x the centred per-frame
    motion at shutter 0.5). The EXR header does not carry the shutter, so the filter asks for it.
  - Fusion 3D: velX / velY = to the next frame; rvelX / rvelY = to the previous frame; Z negative.
- With two vectors the path is a parabola through the previous, current and next positions:
  `pos(t) = t (next - prev) / 2 + t^2 (next + prev) / 2`. On an arc plate the error is 0.0059, against 0.0083
  with one vector and 0.0094 walking straight to the full-frame vectors.

## 4. Method

Passes: PrepVec, PrepDepth, Edge, VecMean, TileMax (20 px), NeighbourMax, NeighbourDir (up to 3), Gather. A
figure shows the pipeline.

### 4.1 Coverage-density weights
A pixel blurred over half-length L spreads its colour as 1 / (2L) per pixel of its path. Each sample stands
for its segment's length / (S / 2). With McGuire's cone and cylinder weights, 64 samples did worse than 16
(edge error 0.071 vs 0.042, energy 100.6 %).

### 4.2 Front layer composited, not averaged
`front + (1 - coverage) x rest`. Averaging gave a still background pixel 33 % of a square that covers it
47.5 % of the shutter.

### 4.3 Looking up at X minus the path
Y covers X when X = Y + a point on Y's path. On a bent path, walking X + b / X + f follows the mirror of the
curve: on the spin plate at 360 degrees, 0.0154 before and 0.0135 after.

### 4.4 Path test
A sample counts only when X lies on Y's path, or Y on X's path (within 1 px + a quarter of the distance).
Without it, an object moving along its own outline smeared 12 px across it (sh025).

### 4.5 Reach-tested neighbour max and several directions
- Neighbour max counts only tiles whose blur reaches this tile. A cube walked a torus's direction, 42 degrees
  off its own path: inside error 0.0156 -> 0.0041.
- Up to three more directions are taken from the tiles around. A source pixel counts only on the path nearest
  its own direction. Deep sparks kept 0.79-0.93 of their light before and 0.92-1.03 after; the near edge error
  went 0.0495 -> 0.0229.

### 4.6 Tile Blend instead of jitter
Each pixel is gathered with the paths of the four tiles around it and the results are blended bilinearly.
Speckled pixels 0.82 % -> 0.32 % (Cycles 0.23 %; 256 samples gave 0.73 %, so it is not a sample count). No
added flicker: frame-to-frame second difference in the moving region 0.372, against the input's 0.423.

### 4.7 Edge vectors
Renderers filter vectors: a rim pixel's vector is alpha x the object's + (1 - alpha) x the background's. A
4 px spark's rim read 4-12 px of a 22 px motion. The repair works by geometry (the path lies between a near
and a far neighbour's) and by colour (for rims whose vector is the background's). Sparks edge
0.0285 -> 0.0220, and the bright outline left in the middle of a streak is gone (2.51 -> 0.56; Cycles 0.57).

### 4.8 Vector clean-up
The mean of the 3 x 3 vectors at the same depth, after the Edge pass. On sh025 f14 (hair over a sleeve, a
4-sample vector render), pixels off their median: 3.16 % -> 1.34 %.

### 4.9 Revealed background
A pixel behind X counts `min(1, (lX + 1) / (lY + 1))`: a faster object behind is there only part of the
shutter. Outline gradient 1.62 -> 1.03 (Cycles 0.96).

### 4.10 The depth test: packed particles against tilted solids
- A fixed softness of 2 % of depth is 18 cm at 9 m, many times a 3-7 cm particle, so touching particles
  counted as one surface. At 0.25 %, curl inside goes 0.0189 -> 0.0158 and edge 0.0262 -> 0.0152.
- At 0.25 % a tilted solid's own pixels drop out of "level". The fix compares Y with X's surface carried to Y
  in 1 / z. The slope is the smaller one-sided step, it fades out by the depth's bend
  (`|zl + zr|` against 0.1 x softness), and it is clamped to ±2 %.
- A flat X gets 0.03 % more softness per pixel of motion difference, for tumbling chunks.
- Table: the four columns from the architecture doc (2 %, 0.25 %, + slope, + bend gate and motion softness).

### 4.11 Sprites flying past the lens (Fusion 3D)
- A point behind the camera at the next frame projects through the image centre. Its centred vector, and the
  parabola, then point the wrong way. When exactly one of the two vectors lands across the centre, the path is
  the perspective line `pos(t) = t (1 + k) / (1 + k t) d`. Frame 24 0.0838 -> 0.0711.
- A sprite has one vector for all its pixels, so its growth is in no channel. The same k gives its size,
  `1 / (1 + k t)`. The card's centre is fitted from 16 rays (Kasa least squares).
- The largest one or two cards per tile are drawn exactly as a layer of their own, not gathered. Their soft
  edge is cleaned of what shows through it.
- Lens plate 0.0944 -> 0.0006.
- Fusion 3D:
  - seven frames 0.0334 -> 0.0297 with the path, growth and outline fixes;
  - eleven frames, the card fixes after that: 0.0298 -> 0.0225.
  - TODO: one frame set for both.
- This only works for flat sprites, and only where the image centre is the lens axis.

## 5. Evaluation

### 5.1 Method
- Truth:
  - exact composites over the shutter (256 samples) for the 2D plates;
  - Cycles' 3D motion blur for the Blender scenes;
  - Fusion Renderer3D motion blur (Quality 128);
  - Karma 3D motion blur for sh025.
- Metric: mean |RGB - truth| per object from an index pass. "Inside" is the object eroded 3 px; "edge" runs
  out to its blur's reach. We also report the light per region against the truth, the share of speckled
  pixels, |Laplacian| for sharpness, and the frame-to-frame second difference for flicker.
- Harness: headless Fusion on a hidden desktop; the GPU still renders. TODO: publish the scene scripts.

### 5.2 Scenes
2D plates (moving square, spin, arc) · Blender 3D (torus, sphere, cube behind a column) · fans at 20 and 60
degrees a frame · particle fountain · deep fountains at six depths, 360 degree shutter · 10 000-particle curl
flow · particles through an f/0.8 lens · Fusion 3D with the camera on an S · sh025 (Karma).

### 5.3 Results (tables from the architecture doc, with VectorMotionBlur as the baseline)

| scene / region | input | VectorMotionBlur (best) | ours |
|---|---|---|---|
| sh025 fast | 0.1378 | 0.0690 | **0.0548** |
| spin, two squares overlapping (180 degrees) | 0.0917 | 0.0539 | **0.0162** |
| Blender 3D cube inside | 0.0350 | 0.0104 | **0.0041** |
| fan 60 deg/frame inside | 0.1441 | 0.0555 | **0.0464** |
| deep sparks near edge | 0.1173 | 0.1406 | **0.0229** |
| curl inside | 0.0815 | 0.0258 | **0.0158** |
| Fusion 3D lit area | 0.1208 | 0.0573 | **0.0325** |

TODO: refresh every row with the final build in one run. Some rows predate later fixes.

### 5.4 Ablation
One row per change in section 4, showing that change off against the final build, on the same scenes. Most
before / after pairs exist in the architecture doc, but from different builds. TODO: one run, switching each
change off in the final build, including a "McGuire 2012 as published" row.

### 5.5 With depth of field
Motion blur first, then depth of field (MonoFX DOF). On sparks this order gives 0.0222 against 0.0295 for DOF
first, and comes close to motion blur alone (0.0173). On large soft motion the order barely matters.

### 5.6 Cost
- Whole sh025 shot (46 frames, 1920 x 1080), headless: 12 s including loading.
- Fusion VectorMotionBlur in the GUI: 0.141 s a frame.
- TODO: time per frame against resolution, Max Blur and Samples, on a named GPU.

## 6. Development process

### 6.1 The loop
Every change went through the same five steps:
1. **A report, mostly from the artist looking at a frame.** Examples: torn edges on hair ("vết rách"), a bulge
   in the middle of a spark's streak, dotted streak rims, round dots where a streak should be.
2. **A scene that shows it, with a truth.** It is made once, then kept as an acceptance check (`--deep`,
   `--curl`, `--lens`, Fusion 3D...).
3. **A measurement per object, inside and edge.** Where the error is a look and not a mean, a second measure
   is added: the light along a streak, the share of speckled pixels, |Laplacian|, or the second difference
   across frames.
4. **A change, kept only if no other check gets worse.** Where a check does get worse, the trade-off is written
   down with its numbers.
5. **A note** in the architecture doc with the numbers, including what was tried and dropped (section 7).

The checks run in a headless Fusion, so a change is judged on every scene, not only the one it was made for.
Several fixes lowered their own scene's error and raised another's. Examples: VecMean before the Edge pass;
softness that grows with motion difference without the flatness gate.

### 6.2 Timeline

| date | step | what drove it |
|---|---|---|
| 2026-12-03 | first filter, Karma vector convention, sh025 against Karma's 3D blur | the spec |
| 2026-12-03 | Max Blur 200, fixed sample positions, path test, reach-tested neighbour max | sh025 seams, grain, halo |
| 2026-12-04 | Blender 3D, fan and particle scenes; Edge pass; VecMean | "torn" hair, short bright sparks |
| 2026-12-04 | colour rim test; extra gather directions; revealed background; Tile Blend | "bulge", crossing sparks, dotted rims |
| 2026-12-04 | order with MonoFX DOF; kernel names apart (a crash) | the comp order artists use |
| 2026-12-06 | Fusion 3D camera on an S; lens-crossing path, sprite growth, cards drawn apart | worst frame 24 |
| 2026-12-09 | curl flow of packed particles; Depth Softness 2 % -> 0.25 % | streaks short and bright |
| 2026-12-10 | depth slope with bend gate, motion softness | solids lost 1-3 % at 0.25 % |

### 6.3 The production shot, step by step
Error in the fast region of sh025 f35 against Karma's 3D blur:

| step | fast region |
|---|---|
| Fusion VectorMotionBlur, scale 1.0 (best stock setting) | 0.0690 |
| first version (Max Blur 64, tile seams, grain) | 0.0728 |
| Max Blur 200, samples growing with the blur | 0.0663 |
| no per-pixel sample jitter (grain 0.031 -> 0.019) | 0.0660 |
| path test | 0.0610 |
| reach-tested neighbour max | 0.0573 |
| extra gather directions | 0.0548 |

The first version was worse than the stock tool. Every later step was needed to beat it. TODO: show this as a
figure (a bar per step, with crops).

### 6.4 Engineering notes worth a paragraph
- Fusion Studio has no windowless mode. The harness starts it on a hidden Windows desktop (CreateDesktop), and
  the GPU still renders. It cannot open 8.3 short paths, and it ignores `-quit` after `-render`, so the harness
  waits for the files and ends the process.
- Fusion caches compiled DCTL kernels by name. Two Fuses with a kernel called `GatherKernel` crashed Fusion
  (SIGABRT). Kernel names now carry a prefix, and a test checks it.
- A changed Fuse needs a Fusion restart. Neither the Reload button nor reopening the comp reloads it.
- A gather kernel reads at most 7 textures reliably. With 3 more, the last one read 0, so the card layer got a
  kernel of its own.

## 7. What did not work

Every row was measured and dropped. Numbers are mean |result - truth| on the named check.

| tried | result | why dropped |
|---|---|---|
| McGuire's cone + cylinder weights with a 1 / \|V\| centre | 64 samples worse than 16 (0.071 vs 0.042), energy 100.6 % | depends on the sample count |
| per-pixel jittered tile (McGuire) | dotted rims, 0.82 % speckled pixels | Tile Blend: 0.32 % |
| more samples against speckle (256) | 0.73 % speckled | not a sample-count problem |
| walking straight to Blender's full-frame vectors | arc plate 0.0094 vs 0.0083 for one vector | the path tilts by half a frame's turn; parabola 0.0059 |
| sampling half the path forward (X + b / X + f) | beside the pillar 0.0107 at 360 degrees (better) | lost on every region the input holds |
| an exact line test for the path | worse | samples follow the tile's path, not each pixel's |
| a second neighbour-max direction for still pixels | fast fan edge 0.0154 -> 0.0151 | too small for its cost |
| vector median instead of mean | blotches where two layers mix half and half | mean |
| VecMean before the Edge pass | sparks edge 0.0141 -> 0.0166 | after it: 0.0142 |
| second gather taking revealed background from the first | sparks counted twice (1.46 x light), f18 0.0374 -> 0.0424-0.0501 | adds light |
| layered gather (three passes) | f18 the same, error moved (near sparks 0.267 -> 0.286) | a checker artefact, 3 x the cost |
| Vector Scale 1.2 on the curl flow | 0.0379 -> 0.0337 | a symptom; the cause was Depth Softness (0.0215) |
| a level neighbour only when it moves alike | curl f24 0.0359 against 0.0215 | in a flow, neighbours do move alike |
| a level neighbour when the depth between is continuous | curl edge 0.0203 -> 0.0232 | packed particles pass it |
| softness growing with distance, or with motion difference alone | debris better, near sparks worse | traded one for the other |
| bend gate at 0.02 x softness | near sparks a little better | fan 60 deg/frame worse |
| slope only where motion is alike | no change | not needed |
| card pixels found by their own vector instead of depth's K | lens plate 0.0006 -> 0.0015 | loses the card's soft rim |
| filling a card's missing pixels from the point opposite its centre; drawing the disc's inside over the card | no gain | not needed |

For a production paper this table may be the most useful part. It tells the next person which obvious ideas
do not survive a measurement.

## 8. Limitations
- What no single-frame vector blur can do:
  - shadows moving over still ground (vector 0);
  - highlights that stay put on a turning surface;
  - silhouettes that change shape inside the shutter (the pitched fan blade: 22-25 % of its pixels);
  - objects that grow or cross the camera plane (Fusion 3D f24).
- Revealed background comes from the unblurred image, so a streak behind a tumbling cube is missing. Two
  layered variants that we tried and left out: one counted sparks twice (1.46 x their light), the other cost
  three gathers and drew a checker.
- Near sparks stay 1-2 % behind the plain 0.25 % depth test.
- Silhouettes of fast objects are a little crisper and stepped where Karma's are soft.
- One vector and one depth per pixel: hair, glass and volumes are not handled.

## 9. Conclusion
- Judging every change against the renderer, per object, inside and edge, found problems that looking at the
  image did not. Examples: the sample-count dependence, the 2 % softness, and the tile jitter's dots.
- Future work:
  - a layered gather that keeps light;
  - depth-aware growth for objects coming at the camera;
  - Karma vectors on the 3D scenes;
  - more shots.

## Before submission (TODO)
- Measure the baselines: McGuire 2012 as published, Nuke VectorBlur, RSMB.
- Rerun every table with one build. Add a perceptual metric (FLIP).
- Ask the studio whether sh025 frames may be shown. Otherwise use only the Blender and Fusion scenes.
- Make the figures: the pipeline; per-object crops with error maps (the PDF made on 2026-12-10 is the
  starting point); streak light profiles; the Tile Blend before / after.
- Decide what is released (Fuse, scene scripts, harness) and the license.
