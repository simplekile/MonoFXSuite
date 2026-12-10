# MonoFX Motion Blur (Fusion Fuse)

`apps/fusion/Fuses/MonoFX_MotionBlur.fuse`, tool **MonoFX Motion Blur** (`Fuse.MonoFX_MotionBlur`, category
MonoFX). Engine-style motion blur in the comp from an unblurred render, its motion vectors and its depth
(spec `docs/plans/fusion_motion_blur.md`, plan `docs/plans/fusion_motion_blur_plan.md`, the user's ask
2026-12-03).

## What it does

- Inputs: **Image** (linear, unblurred, before grade / DOF), **Vectors**, **Depth** (red = distance; 0, NaN,
  inf or >= 1e5 is far). No Vectors, Vectors or a zero shutter of another size: the image passes through
  unchanged. Depth of another size or none: every pixel counts as the same depth.
- **Shutter as in** (the user's ask): Houdini / Karma (open / close in frames), Blender (Position + Shutter
  in frames), Film (angle + position), Unreal (Amount + Max % of width). All become one interval [open, close];
  switching the menu rewrites the new form's fields from the old interval (not on comp load, so saved values
  stay). The interval in every form is printed to the console.
- **Vector Type**: Karma motionvectors (with **Render Shutter**, frames, default 0.5: the vectors are divided
  by it), Blender Vector, Generic XY (R, G pixels per frame, +y up), with Vector Scale and Flip X / Y. Max Blur
  (px, default 200) caps the length of a pixel's whole path.
- Every pixel's path is two segments from where it is at the frame: to shutter open (b) and shutter close
  (f). One vector: b = v x open, f = v x close (straight). Blender's two: the ends lie on the parabola through
  the previous, current and next positions, `pos(t) = t (next - prev) / 2 + t^2 (next + prev) / 2`. Walking
  straight to the full-frame vectors instead tilted the path by half a frame's turn and lost to one vector on
  the arc plate (0.0094 vs 0.0083); the parabola wins (0.0059 vs 0.0083).
- Edge vectors (with a Depth input; 2026-12-04): Cycles (and any renderer that filters its AOVs) writes a
  rim pixel's vector as a mix, alpha x the object's + (1 - alpha) x the background's, while the pixel holds
  alpha of the object's light; depth is not mixed (one sample). On a 4 px spark moving 22 px a frame the rim
  pixels read 4-12 px, so a third of the spark's light blurred short: streaks came out bright in the middle
  and short at the ends (peak 1.3 x Cycles'). The Edge pass looks at the 3 x 3: where it holds a depth edge
  (the farthest neighbour clearly behind the longest nearer one) and the pixel's path lies on the line between
  the two paths (alpha 0.1-1, off it by under a quarter), the pixel takes the nearer one's path and depth. The
  rim's background share is then blurred with the object, on its own background: invisible on sparks, a
  little more on the torus edge (0.0032 -> 0.0035). Sparks edge 0.0285 -> 0.0220, slow fan edge 0.0086 ->
  0.0075, sh025 f35 0.0495 / 0.0573 -> 0.0494 / 0.0572. Run twice (path, then depth) since a kernel writes
  one image. A rim pixel covered less than that, whose vector reads as the background's (or a renderer that
  does not filter vectors), is found by its colour instead: 0.03-1 of the way from the background
  neighbour's colour (of those behind, the one least like the nearer one) to the nearer one's, little off
  that line. A spark is 20-50 x brighter than the ground, so 5 % of one was a visible ring: the unblurred
  spark's outline stayed in the middle of its streak (the user's "bulge", 2026-12-04; isolated 2.5 px discs:
  2.51 beside the source against Cycles' 0.57, 0.56 after; `--deep` near sparks edge 0.0253 -> 0.0229, the
  torus edge 0.0027 -> 0.0029, sh025 unchanged). The streaks' outlines stay a little grainy where Cycles' are
  soft.
- Vector clean-up (VecMean, after Edge, 2026-12-04): each path becomes the mean of the 3 x 3 neighbours at its
  depth. A vector pass rendered with motion blur and few samples (the sandbox's lean pass: 4) gives each pixel
  the motion of whichever layer its samples hit: on sh025 f14 hair moving 120 px over a sleeve moving 89 px
  alternated pixel by pixel, each pixel blurred along its own path and the edges came out torn and dotted
  (the user's "vết rách"). Pixels off their 3 x 3 median by > 0.05 on f14: 3.16 % -> 1.34 %. A vector median
  left blotches where the two were mixed half and half; the mean before the Edge pass pulled a spark's path
  towards its rim's mix (sparks edge 0.0141 -> 0.0166), after it 0.0142. sh025 f35 0.0474 / 0.0548 ->
  0.0473 / 0.0547; whole shot second difference 0.372 (input 0.423). More samples in the vector render are
  the better fix where the render can afford them.
- Passes (DCTL): PrepVec (paths, capped), PrepDepth (clean depth, half blur length), Edge, VecMean, TileMax (20 px tiles,
  longest path), NeighbourMax (the longest path among the tiles within Max Blur whose blur reaches this tile),
  Gather. Without the reach test a fast object 200 px away set every tile around it to its direction: on the
  Blender 3D scene (frame 23) a cube beside a column walked a spinning torus's diagonal, 42 degrees off its
  own path, every sample failed the path test and its face stayed sharp (inside 0.0156, 0.0041 after;
  sh025 f35 moving / fast 0.0528 / 0.0610 -> 0.0495 / 0.0573).
- Gather, after McGuire et al. 2012 (*A Reconstruction Filter for Plausible Motion Blur*). Samples walk
  each path at fixed positions: at least Samples (default 32) a path, about one per 2 px of path for long
  blurs, at most 128. The paths (2026-12-04): the neighbour max, up to three more directions from the tiles
  around (NeighbourDir, one pass each: the longest tile path within reach more than 15 degrees from the ones
  already picked) and the pixel's own path when it points elsewhere. A source pixel counts only on the path
  nearest its own direction, so nothing is gathered twice. McGuire's one direction (and its 2013 half of the
  samples along the pixel's own path) lost the light of particles crossing at other angles: on `--deep` the
  sparks kept 0.79-0.93 of Cycles' light and their streaks were short; with the extra paths 0.92-1.03, edge
  error halved (table there). Time on sh025 f35 the same (6 s a frame for the comp, 1920 x 1080). A tile
  beyond the 3 x 3 gives a direction only when its path passes this tile (within 1.5 tiles): within reach
  alone, long streaks pointing elsewhere took the slots and a short streak here got none.
- Revealed background (2026-12-04): a pixel behind X seen through X's blur counts min(1, (lX + 1) / (lY + 1)):
  a background object moving faster than X is there only part of the shutter. Deep particles f18: a spark
  disc behind a tumbling cube showed at full brightness inside the cube's edge; outline gradient 1.62 -> 1.03
  (Cycles 0.96), every check the same or better (deep debris edge 0.0448 -> 0.0440). Not fixed: in Cycles a
  spark streak shows through the cube's top-right corner. Depth motion, read from frames 17 / 19 warped by the
  vectors (rows run down: previous = (x + R, y - G), next = (x - B, y + A)): the cube comes closer (2.96 ->
  2.83 -> 2.70 m), that spark stays behind it (2.97 -> 3.08 -> 3.19 m); only the disc at the cube's left
  edge passes in front, in the first half of the shutter. So the corner shows the streak BEHIND the tumbling
  cube, and the gather takes what X reveals from the unblurred image, where there is no streak. A second
  gather taking the revealed background from the first one's result softened the corner (outline 0.84-0.89)
  but counted sparks twice (1.46 x their light, f18 error 0.0374 -> 0.0424-0.0501): not kept.
  A layered version (three gathers: the first pass also writes the layer behind each pixel's front layer and
  that front layer's nearest depth; the second takes Y's blurred image only where Y's front layer lies behind
  X, else that rest) kept the light (f18 whole 0.0374 -> 0.0375, outline 0.88) but moved the error around
  (near sparks 0.267 -> 0.286, mid 0.235 -> 0.224, cube 0.090 -> 0.087), drew a checker at the cube's lower
  right and costs three gathers: not kept either.
- Tile Blend (2026-12-04, input id `TileJitter`, default 1): each pixel is gathered with the paths of the
  (up to) four tiles around it and the results blended bilinearly by its place between their centres; tiles
  holding the same paths are gathered once. Tiles differ in their paths and sample count, so one tile's
  result stops at its border: a plain lookup printed seams (sh025 f35), and McGuire's per-pixel jittered tile
  (up to half a tile, what this Fuse did before) turned them into dots wherever two tiles disagreed. Deep
  particles f18 (the artist's report of dotted streak rims): speckled pixels 0.82 % -> 0.32 % (Cycles 0.23 %;
  Samples 256 gave 0.73 %, so not a sample count), error in that area 0.0997 -> 0.0851. Every check better
  or the same (deep particles edges near / mid / far / debris 0.0233 / 0.0360 / 0.0491 / 0.0492 -> 0.0217 /
  0.0334 / 0.0454 / 0.0448; sh025 f35 moving / fast 0.0473 / 0.0547 -> 0.0470 / 0.0543); the extra gathers
  did not show in the comp's time on sh025. Tile Blend 0 is the nearest tile (seams), below 1 the blend
  narrows to that share of a tile around borders. Changes from the paper, measured on the synthetic plate
  and on sh025:
  - Weights are coverage densities: a pixel blurred over half-length L spreads its colour as 1 / (2L) per
    pixel of its path, and each sample stands for its segment's length / (S / 2). McGuire's cone + 2 x
    cylinder with a centre weight 1 / |V| depended on the sample count: 64 samples were worse than 16
    (edge mae 0.071 vs 0.042, energy 100.6 %).
  - Samples in front of the pixel are a layer composited over the rest (`front + (1 - coverage) x rest`),
    not averaged in: the average gave a still background pixel beside the moving square 33 % of it where
    the square covers it 47.5 % of the shutter.
  - Samples look for the pixels that cover X at X minus the path (X - f, X - b): Y covers X when X = Y +
    a point of Y's path. On a straight centred path that is the same as walking the path; on a bent one
    (Blender's two vectors) walking X + b / X + f followed the mirror of the curve (the spin plate, 360
    degree shutter: 0.0154 against one vector's 0.0138; 0.0135 after).
  - A sample counts only along a path: Y covers X when X lies on Y's path, and Y is seen through X when Y lies
    on X's path (within 1 px + a quarter of the distance, about 14 degrees). Distance alone (McGuire assumes
    every pixel of a tile moves along the tile's vector) spread an object that moves along its own outline
    12 px across it on sh025 f35, where Karma shows nothing. An exact line test was worse: samples follow the
    tile's path, not each pixel's.
- View: Result, Vectors (half the displacement in R, G pixels and the half blur length in B: numbers, not a
  hue picture), Tile max, Front-back (share of samples in front / level / behind).

## Vector conventions (measured)

- **Blender 5.2** (Cycles, a cube accelerating right and up, 320 x 180, 2026-12-03): Vector X, Y = the motion
  to the previous frame, pixels, y up (-9.36, -4.68 against -8.89, -4.44 projected); Z, W = **minus** the
  motion to the next frame (-18.71, -14.04 against +17.78, +13.33). Both ~5 % above the projection of the
  cube's centre because its front face is nearer the camera.

- **Karma XPU** (Houdini 22.0.466, sh025 f35, a sandbox copy of `sh025_lighting_v008`, 2026-12-03):
  `motionvectors` is non-zero only with `enablemblur = 1` (in its own pass: depth and N then blur too). Over 228
  visible moving points of Helen's mesh, the vector is 0.483 x the centred per-frame motion (residual 1.24 px,
  mean length 16.9 px; next-frame fit 3.9 px, previous 2.5 px), y up. The camera's shutter is -0.25 / 0.25:
  **the vector is the motion over the render's shutter**, not per frame. The EXR header has no shutter
  (`worldToCamera` only), so the Fuse asks for it (Render Shutter). Channels with `husk_legacyexr`:
  `motionvectors.x / .y / .z` (z always 0), depth `depth`.

## On a shot (sh025 f35, against Karma's own 3D motion blur)

Sandbox copy of `sh025_lighting_v008` rendered with hython (the light textures in `$HIP/link` were missing in
the copy, the same in every render): beauty without blur, crypto_z depth, an `mv` pass (`enablemblur` +
`motionvectors`), and beauty with `enablemblur = 1` (6.3 min against 4.0 without) as the reference.
Mean |RGB - reference| (Vector Type Karma, Render Shutter 0.5, defaults):

| | moving (vector > 1 px, +30 px) | fast (> 8 px, +15 px) |
|---|---|---|
| no blur | 0.1163 | 0.1378 |
| Fusion VectorMotionBlur, XScale 0.5 | 0.0828 | 0.0979 |
| Fusion VectorMotionBlur, XScale 1.0 | 0.0589 | 0.0690 |
| MonoFX Motion Blur | **0.0474** | **0.0548** |

Steps that got there (fast band): first version 0.0728 (Max Blur 64 cut a 150 px blur short, tile seams,
grain); Max Blur 200 + samples growing with the blur 0.0663; no per-pixel sample jitter 0.0660 (grain
0.031 -> 0.019, excess |Laplacian| against the reference); the path test 0.0610; the neighbour max reach test 0.0573; the extra gather directions 0.0548. Twice the length (Render
Shutter 0.25) or Flip Y were worse (0.091, 0.103): the scale and sign from S1 hold. Left over: silhouettes of
fast objects are a little crisper and stepped where Karma's are soft; Fusion's VectorMotionBlur is smoother
there (grain -0.007 against our 0.020) but smears across depth.

Flicker (frames 33-37 rendered the same way, `|f-1 - 2 f + f+1|` per pixel): in the moving region the Fuse's
output 0.559 / 0.593 / 0.562 (frames 34 / 35 / 36) against the unblurred input's 0.628 / 0.644 / 0.613; in the
still region the same as the input within 1 % (0.147 / 0.159 / 0.361 against 0.165 / 0.157 / 0.370). No
flicker added: the positions of the samples are fixed (no per-pixel jitter) and the tile blend is static.

## Checks

- `tests/test_fusion_motion_blur_shutter.py`: the shutter forms, run by Fusion's `fuscript.exe -l lua`.
- `tests/test_fusion_motion_blur_fuse.py`: static (kernel params all set, kernel / texture names, DCTL names,
  input ids and order).
- `tests/fusion/accept_motion_blur.py` (by hand, a Fusion of its own): a synthetic plate with an exact truth
  (mean of 256 composites over the shutter, revealed background included). Fusion 21.2 notes: it cannot open
  8.3 short paths (`C:/Users/DTAPC~1/...` loads an empty comp), and `-render ... -quit` renders but never
  quits, so the harness waits for the Saver files and ends only the process it started. Fusion Studio has no
  windowless mode: each render opened its window and took the artist's focus, and a minimised start
  (SW_SHOWMINNOACTIVE) is ignored by Qt. On Windows the harness starts it on a desktop of its own
  (`tests/fusion/hidden_desktop.py`, CreateDesktop + CreateProcess with `lpDesktop`): no window reaches the
  screen, the GPU still renders (deep particles f18 gave the same result). Fusion's own
  VectorMotionBlur reads the velocity channels (`XVelName` / `YVelName` on the Loader), not RGB.
  Results (2026-12-03, Samples 16 / 64):
  - Still bar in front of the moving square: exact (max diff 0). Far background: unchanged. Energy
    99.98-99.99 %. No NaN or negatives. Two renders identical.
  - Edge bands where the input shows the answer: mae 0.0031-0.0051 against VectorMotionBlur's 0.042.
    Background the square hides at the frame (only guessed, an 8 px checker): 0.065-0.070 against
    0.059-0.064 (allowed 1.2 x, the user's pick).
  - Over alpha 0: mae 0.005 against 0.082.
- `--sweep`: the same 180 degree centred shutter typed as Houdini, Blender, Film and Unreal gives the same
  image (difference 0); 90 / 360 degrees, opening shutter (0 / 0.5), Max Blur 8, Samples 8 / 128, Tile Blend
  0, the Tile max and Front-back views: no NaN, inf or negatives, energy 99.5-100.5 %.
- `--spin` (`make_scene`): a striped propeller spinning 30 degrees a frame whose tip passes behind a still
  pillar, a striped square on a circle (25 degrees a frame) with another square crossing in front of it
  the other way; exact rigid-body vectors (Blender's two, and one centred vector). Mean |result - truth|
  (2026-12-03), 180 / 360 degree centred shutter:

  | region | input | Fuse, Blender's two | Fuse, one centred | VectorMotionBlur (best) |
  |---|---|---|---|---|
  | propeller | 0.0196 / 0.0291 | 0.0070 / 0.0116 | 0.0082 / 0.0138 | 0.0145 / 0.0303 |
  | propeller beside the pillar | 0.0158 / 0.0266 | 0.0052 / 0.0107 | 0.0061 / 0.0119 | 0.0087 / 0.0196 |
  | square on the circle | 0.0204 / 0.0208 | 0.0050 / 0.0096 | 0.0054 / 0.0098 | 0.0162 / 0.0264 |
  | the two squares overlapping | 0.0917 / 0.0854 | 0.0162 / 0.0235 | 0.0168 / 0.0238 | 0.0539 / 0.0732 |

  The still pillar stays exact (VectorMotionBlur smears onto it: 0.0005 / 0.0011), energy 100.00 %, no NaN
  or negatives. VectorMotionBlur blurs a propeller tip sideways where it moves up and down. At 7.5 degrees
  each side the path is nearly straight and a centred vector (the exact tangent) does as well as two; two
  win at 360 degrees. Beside the pillar the propeller comes out from behind it: the input does not hold
  that part, every reading guesses it. Sampling half the path forward (X + b / X + f) guessed it better
  there (0.0107 at 360 degrees) but lost on every region the input holds, so it was not kept.
- `--blender3d` (`blender_mb_scene.py` in a Blender of its own, `blender_mb_convert.py` in hython): the 2D
  plates are flat layers seen straight on; this is a 3D scene seen from above at an angle, 960 x 540, Cycles,
  checker ground: a glossy striped torus spinning 30 degrees a frame on a tilted axis (the highlight stays
  with the light), a checkered sphere on a circle that comes towards the camera and goes away while turning,
  a cube crossing behind a still column. Truth: Cycles' own motion blur, 180 degree centred shutter; input:
  the same render without it, its Depth and Vector passes. Mean |result - truth|, frames 10 / 23 / 37
  (2026-12-04; "inside" = the object eroded 3 px, "edge" = out to its blur's reach):

  | region | input | Fuse, two vectors | Fuse, one centred | VectorMotionBlur (best) |
  |---|---|---|---|---|
  | torus inside | 0.0564 | 0.0107 | 0.0099 | 0.0126 |
  | torus edge | 0.0031 | 0.0029 | 0.0025 | 0.0057 |
  | sphere inside | 0.0421 | 0.0070 | 0.0069 | 0.0112 |
  | sphere edge | 0.0119 | 0.0042 | 0.0041 | 0.0062 |
  | cube inside | 0.0350 | 0.0041 | 0.0041 | 0.0104 |
  | cube edge | 0.0146 | 0.0041 | 0.0041 | 0.0107 |
  | column (still, in front) | 0.0001 | 0.0001 | 0.0001 | 0.0003 |
  | moving shadows on the still ground | 0.0080 | 0.0080 | 0.0080 | 0.0080 |

  What no vector blur does: a shadow moving over still ground (vector 0 there, Cycles blurs it) and a
  highlight that stays put on a turning surface (the vectors carry the stripes, so the highlight is smeared
  along: the torus inside is where every method is weakest). Render those with 3D blur. Depth Softness 2-25 %
  changed nothing here; Samples 64 lowered the torus inside 0.0141 -> 0.0132 (before the reach fix).
- `--fan` (`blender_mb_scene.py fan`, same camera and ground): two four-blade fans, blades pitched 18
  degrees, axes tilted 50 degrees from the view, one at 20 degrees a frame, one at 60 with a still post in
  front of it. Mean |result - truth|, frames 10 / 17 / 24 (2026-12-04):

  | region | input | Fuse, two vectors | Fuse, one centred | VectorMotionBlur 0.5 / 1.0 |
  |---|---|---|---|---|
  | slow fan inside | 0.0269 | 0.0152 | 0.0141 | 0.0290 / 0.0449 |
  | slow fan edge | 0.0268 | 0.0063 | 0.0064 | 0.0126 / 0.0169 |
  | fast fan inside | 0.1441 | 0.0482 | 0.0473 | 0.0660 / 0.0555 |
  | fast fan edge | 0.0358 | 0.0130 | 0.0139 | 0.0193 / 0.0274 |
  | post (still, in front) | 0.0005 | 0.0005 | 0.0005 | 0.0037 / 0.0119 |

  VectorMotionBlur smears the whole fan and the post; the Fuse keeps the post sharp and the blades as
  arcs. What stays wrong on the fast fan is a hard side on each blade near the hub: a pitched blade on a
  tilted disk changes its projected shape while it turns, and at shutter open the real blade covers rows
  (5-7 px at 60 degrees a frame) that no pixel of the unblurred frame reaches by its vectors (subframe
  renders: 22-25 % of the fan's pixels differ between the true and the vector-moved silhouette). Nothing
  there to gather from, so no reconstruction from one frame fixes it; render such props with 3D blur. A
  second neighbour-max direction for still pixels (tried 2026-12-04) moved the fast edge 0.0154 -> 0.0151
  and was not kept. (Table with the Edge pass.)
- `--particles` (`blender_mb_scene.py particles`): a fountain of 400 emissive sparks (2-6 px, 25-75 px a
  frame, strength 15) and 80 tumbling checkered chunks, thrown up from one point and falling under gravity,
  many overlapping at different depths, in front of and behind a still post. A spark is too small to have
  an "inside" that is not its rim, so the edge region (the area its streak covers) is the one to read; the
  light in each region against Cycles' is printed too. Frames 12 / 20 / 28 (2026-12-04, with the Edge pass):

  | region | input | Fuse, two vectors | Fuse, one centred | VectorMotionBlur 0.5 / 1.0 |
  |---|---|---|---|---|
  | sparks edge | 0.0766 | 0.0141 | 0.0141 | 0.0499 / 0.0943 |
  | debris inside | 0.0442 | 0.0217 | 0.0212 | 0.0316 / 0.0627 |
  | debris edge | 0.1480 | 0.0536 | 0.0533 | 0.0967 / 0.1443 |
  | post (still, in front) | 0.0028 | 0.0012 | 0.0012 | 0.0023 / 0.0057 |

  Light in the sparks' area: the Fuse 0.997-1.001 of Cycles', VectorMotionBlur 1.13 / 1.5 (it adds light).
  Along a streak (46 sparks of frame 20, averaged, Cycles flat at 2.0 over the shutter): VectorMotionBlur
  is a peak of 3.9 and 0.76 of the length, the Fuse was 2.46 in the middle and short ends before the Edge
  pass, 2.13-2.16 after. (Tables from here on with the extra gather directions.)
- `--deep` (`blender_mb_scene.py particles_deep`): a longer blur, 360 degree centred shutter, the camera
  looking down a 5 x 5 scaled ground at six spark fountains 3, 5, 8, 12, 17 and 24 m away (120 sparks and 15
  chunks each), so streaks of the near ones run 100-300 px while the far ones stay short, at every angle on
  screen and crossing in front of each other. Truth: Cycles with that shutter. Mean |result - truth|,
  frames 12 / 20 / 28 (2026-12-04):

  | region | input | Fuse, two vectors | Fuse, one centred | VectorMotionBlur 1.0 / 2.0 |
  |---|---|---|---|---|
  | sparks near (3-5 m) edge | 0.1173 | 0.0229 | 0.0248 | 0.1406 / 0.3151 |
  | sparks mid (8-12 m) edge | 0.1723 | 0.0357 | 0.0380 | 0.1847 / 0.4099 |
  | sparks far (17-24 m) edge | 0.2114 | 0.0490 | 0.0519 | 0.2188 / 0.4660 |
  | debris (3-24 m) inside | 0.0966 | 0.0375 | 0.0367 | 0.1115 / 0.2237 |
  | debris (3-24 m) edge | 0.2072 | 0.0482 | 0.0502 | 0.2104 / 0.4142 |

  Light in each region / Cycles': the Fuse 0.92-1.03 (far sparks at frame 28 0.92, as the unblurred input:
  some leave the frame during the shutter), VectorMotionBlur 1.5-3.3. Max Blur 400 instead of 200 changes
  nothing here (no streak is longer). Before the extra gather directions: near edge 0.0495, mid 0.0776, far
  0.0991, debris edge 0.0935, light 0.79-0.93. Shadows of sparks on the ground stay as rendered (vector 0).
- `--curl` (`blender_mb_scene.py curl`, 2026-12-09): about 10000 small shaded spheres sliding on the ground in
  a 2D curl-noise flow. The particles are packed so close that most touch, swirling past one another at up to
  ~25 px a frame, with a still post in front. The flow is integrated in numpy, and each frame's centres are a
  shape key driven linearly in `frame`, so Cycles' subframes and Vector pass follow the same path. Geometry
  Nodes realise a sphere on each centre. 180 degree centred shutter. Mean |result - truth|, frames 12 / 24 / 36:

  | region | input | Fuse, two vectors | Fuse, one centred | VectorMotionBlur 0.5 / 1.0 |
  |---|---|---|---|---|
  | curl particles inside | 0.0815 | 0.0189 | 0.0190 | 0.0258 / 0.0650 |
  | curl particles edge | 0.0608 | 0.0262 | 0.0262 | 0.0299 / 0.0421 |

  That was with Depth Softness 2 %. Light in the particles' area was 1.013-1.015 of Cycles' for the Fuse and
  0.994-0.999 for VectorMotionBlur 0.5.

  Sharpness, the mean |Laplacian| over particle pixels at frame 24: Cycles 0.095, the Fuse 0.117 (sharper
  at every speed), VectorMotionBlur 0.5 about 0.06 (softer). The Fuse's streaks came out short and bright.
  Vector Scale 1.2 helped a little (0.0379 -> 0.0337) and Samples 128 not at all.

  The cause was Depth Softness. 2 % of the depth is 18 cm at 9 m, many times a particle (3-7 cm across), so
  touching particles counted as one surface in three places:
  - the Edge pass, which hands a neighbour's path to a pixel (alone at 0.05 x: 0.0379 -> 0.0272);
  - the gather's front / level test (0.0322);
  - VecMean's depth test (0.0337).

  All three at 0.1 % give 0.0215, with sharpness 0.095 and light 0.998, as Cycles. Allowing a level
  neighbour only when it also moves alike barely helped (0.0359): in a curl flow, neighbours do move alike.
  **The default is now 0.25 %** (was 2 %).

  At 0.25 % the inside of a solid surface lost 1-3 %: its own pixels, seen at an angle, differ in depth along
  the path by more than 0.25 % and were taken as in front / behind instead of level. Fixed in the gather
  (measured: Edge and VecMean at 2 % changed nothing for these, the gather's test did): Y is compared not with
  X's depth but with X's surface carried on to Y, from X's depth slope (the smaller one-sided step each way,
  0 across an edge or at a peak), moved no more than 2 %. Particles packed close are still apart: each is
  its own surface. Every acceptance check, frames as above (Fuse, two vectors):

  | region | 2 % | 0.25 % | 0.25 % + slope | + bend gate, motion softness | bend over 2 px |
  |---|---|---|---|---|---|
  | curl particles inside | 0.0189 | 0.0158 | 0.0158 | 0.0158 | 0.0158 |
  | curl particles edge | 0.0262 | 0.0152 | 0.0154 | 0.0152 | 0.0152 |
  | `--blender3d` torus inside | 0.0099 | 0.0102 | 0.0100 | 0.0101 | 0.0101 |
  | `--blender3d` cube inside | 0.0041 | 0.0041 | 0.0040 | 0.0041 | 0.0041 |
  | `--fan` 20 deg/frame inside | 0.0140 | 0.0142 | 0.0140 | 0.0140 | 0.0140 |
  | `--fan` 60 deg/frame inside | 0.0470 | 0.0486 | 0.0465 | 0.0464 | 0.0465 |
  | `--deep` debris inside | 0.0355 | 0.0363 | 0.0358 | 0.0357 | 0.0358 |
  | `--deep` sparks near inside | 0.2910 | 0.2552 | 0.2647 | 0.2595 | 0.2570 |
  | `--dof` MB alone vs Cycles MB | 0.0170 | 0.0163 | 0.0165 | 0.0164 | 0.0164 |

  Two refinements (2026-12-10), last column. The slope is carried only while X's depth stays flat: its bend
  (|zl + zr|, ~0 on a plane, large on a sphere) predicts the error of a straight extrapolation, and once that
  passes 0.1 x the softness the slope fades out. Carried over a spark's round edge it made the next spark level
  with it. The surface is carried in 1 / z, straight on screen for a plane. And a flat X gets 0.03 % more
  softness per pixel of motion difference to Y: a tumbling chunk's faces change depth over the shutter, and at
  0.25 % alone its inside showed streaks along the motion where Cycles is smooth. Particles in one flow move
  alike and sparks are not flat, so neither is widened. Measured and left out: the bend gate at 0.02 x (sparks
  a little better, fan 60 worse), softness growing with distance alone or with motion difference alone (both
  cost the near sparks what they gave the debris), a level neighbour when the depth between is continuous (curl
  edges 0.0203 -> 0.0232: packed particles pass it).
  The bend over 2 px too (2026-12-10, last column): over 1 px alone it read ~0 at scattered pixels of a near
  spark (depth steps of a few mm), which then carried the slope all along their path: speckles up to 0.4
  (deep f20 sparks near inside 0.3791; the larger of the 1 px and 2 px bends: 0.3767; 0.25 % without the slope
  0.3754). Measured and left out: 3 px (sparks 0.3763, fan 60 0.0577: it reaches past creases near a blade's
  edge, also when limited to neighbours within 2 % depth), the bend in 1 / z (no change), the slope over 2 px
  (0.3765, not worth the code), the gate at 0.05 / 0.2 / 0.4 x (sparks gain only what fan 60 loses). The near
  sparks stay ~0.3 % behind 0.25 % without the slope, the price of the fan's gain.
  Fusion 3D's 11 frames stay at 0.0225. Tried and left out: a level neighbour only when it moves alike
  (0.0359 on curl f24 against 0.0215: in a curl flow neighbours do move alike), the slope only where the
  motion is alike (no change).
  Shadows of the particles on the ground stay sharp (vector 0), as in `--deep`.
- `--karma`: Karma vectors (the per-frame ones x 0.5) with Render Shutter 0.5 give exactly what Generic XY
  gives with the per-frame vectors.
- `--karma3d` (`houdini_mb_scene.py`, hython, 2026-12-11): the classic Houdini curling particles (CG Knight's
  "Curling Particles Firefly", after Steven Knipping's Applied Houdini): 30000 particles born on the pig head's skin,
  moved by POP Advect by Volumes through a curl-noise velocity volume that slides along the head's SDF, the still
  head among them; 2-6.5 m from a 35 mm camera, 3-14 px wide, 26-30 px a frame (p99 67-104). Positions at whole
  frames from the POP sim, straight lines between them as USD time samples; Karma XPU, 256 samples, -0.25 / 0.25,
  3 geometry samples. Mean |result - truth| over f14, 20, 26:

  | region | input | Karma vectors (default) | short-shutter vectors | VMB x0.5 | VMB x1 |
  |---|---|---|---|---|---|
  | particles inside | 0.0542 | 0.0359 | 0.0293 | 0.0310 | 0.0361 |
  | particles edge | 0.0767 | 0.0451 | 0.0293 | 0.0389 | 0.0551 |
  | pig head (still) | 0.0100 | 0.0084 | 0.0047 | 0.0062 | 0.0149 |

  Light in the particles' area / truth: Fuse 0.995-0.999 (short-shutter vectors), VMB x0.5 1.03-1.05.
  **Karma's motionvectors on small particles are too short**: Karma writes them only with motion blur on, and a
  pixel a particle streaks across sees the background (vector 0) for the rest of the shutter, so the average
  shrinks: 0.35-0.43 of the centred per-frame motion over a 0.5 frame shutter (0.5 is right; Helen on sh025 gave
  0.483), at every particle size (3-40 px), measured on 1387 visible particles against their projected motion.
  A vectors-only pass through a camera with a 0.01 frame shutter (-0.005 / 0.005, 16 samples) gives 0.0100 x,
  exact at every size, and nothing streaks. For particles: render that pass and set Render Shutter 0.01 (Vector
  Type Karma), or divide by 0.01 for Generic XY.
- Proxy is not checked headless: `-proxy` is ignored, as `comp:Render{Proxy = 2}` was for MonoFX DOF.

## With MonoFX DOF (2026-12-04, `--dof`)

**Order: Motion Blur first, then DOF**, both reading the same unblurred depth. The particle fountain through
an 85 mm f/0.8 lens focused on the post (`blender_mb_scene.py particles_dof`), against Cycles rendering depth
of field and motion blur in one pass; MonoFX DOF on Physical Lens with the camera's numbers (focus 7.926 m,
f/0.8, 85 mm, sensor 36 mm, Depth to Metres 1). Mean |result - truth|, frames 12 / 20 / 28:

| | sparks | debris | post (in focus) | ground (defocused) | whole frame |
|---|---|---|---|---|---|
| input | 0.1309 | 0.1846 | 0.0018 | 0.0072 | 0.0789 |
| MonoFX DOF alone vs Cycles DOF alone | 0.0130 | 0.0168 | 0.0015 | 0.0007 | 0.0079 |
| Motion Blur alone vs Cycles motion blur alone | 0.0173 | 0.0403 | 0.0009 | 0.0011 | 0.0108 |
| **Motion Blur -> DOF** | **0.0222** | **0.0377** | 0.0018 | 0.0014 | **0.0138** |
| DOF -> Motion Blur | 0.0295 | 0.0493 | 0.0018 | 0.0014 | 0.0180 |
| VectorMotionBlur 0.5 -> MonoFX DOF | 0.0546 | 0.0797 | 0.0034 | 0.0014 | 0.0325 |

Motion Blur then DOF is as close to Cycles as the motion blur alone: the DOF adds almost nothing. The other
way round strings each spark into beads: the defocused disc keeps the background's vectors outside the
spark's own pixels, so only its core streaks. VectorMotionBlur first adds 13 % light to the sparks and
smears the post.

Both Fuses in one comp crashed Fusion (SIGABRT) whenever MonoFX DOF ran upstream of Motion Blur, even through
another tool: both had a DCTL kernel named `GatherKernel`, Fusion keeps compiled kernels by name, and the
Motion Blur's gather ran DOF's. Its kernels are now `MonoFXMB_*`; `tests/test_fusion_motion_blur_fuse.py`
fails if a kernel name is shared with another Fuse in `apps/fusion/Fuses`. A new Fuse needs its own prefix.

### On sh025 (2026-12-06)

sh025's camera is 35 mm on a 36 mm aperture with no depth of field authored; its transform is scaled x 100, so
hitPz x 100 is metres (MonoFX DOF Depth to Metres 100). Lens for the test: focus 0.70 m (Helen's face), f/5.6.
No renderer truth with both: the reference is MonoFX DOF on Karma's 3D motion blur render of f35 (same lens).
Mean |result - reference| (sandbox `mbdof_shot/f35.py`):

| | moving | fast | in focus (+-5 %) | whole |
|---|---|---|---|---|
| input (no blur) | 0.1208 | 0.1425 | 0.1083 | 0.0777 |
| MonoFX DOF alone | 0.0875 | 0.1037 | 0.0960 | 0.0561 |
| VectorMotionBlur 0.5 -> MonoFX DOF | 0.0695 | 0.0821 | 0.0735 | 0.0445 |
| **Motion Blur -> DOF** | **0.0421** | **0.0487** | **0.0517** | **0.0270** |
| DOF -> Motion Blur | 0.0418 | 0.0484 | 0.0502 | 0.0268 |

On large, soft-edged motion (a fist, hair) the order hardly matters; on small bright particles it does (above),
so Motion Blur first stays the rule. At f/2.8 focused on the fist (0.673 m) the same order (MB -> DOF 0.0238,
DOF -> MB 0.0242 whole). Whole shot 0-45, Motion Blur -> DOF in one headless Fusion: 46 frames in 34 s (with a
second DOF alone), no NaN or negatives, energy 99.92-100.75 % of the input; second difference in the moving
region 0.347 against the input's 0.423 (DOF alone 0.382, Motion Blur alone 0.372), still region 0.0161 against
0.0149. Not checked: the GUI with both on a playing sequence beyond frame 35.

## Fusion's own 3D: particles, camera on an S through them (2026-12-06)

A Fusion comp (sandbox `fusion3d/particles_s_cam.comp`): 1500 round particles (pEmitter NGon, static) in a 10 x 6 x
26 box, a camera flying through it on an S (X = 2.5 sin(2 pi t / 47), Z 10 -> -10 over 48 frames, yawing along its
path), Renderer3D (software, 960 x 540) with Z, Vector and Back Vector. Truth: the same Renderer3D with Motion Blur
on (Quality 128, 180 degrees, Center Bias 0).
- Fusion's conventions (measured): `velX / velY` = the motion to the next frame, pixels, y up; `rvelX / rvelY` = the
  motion to the previous frame (opposite sign); Z = minus the distance, -1e30 where nothing was hit. Its motion
  blur is centred on the frame: Houdini open / close -0.25 / 0.25 fits (frames 12, 30: 0.0187), 0 / 0.5 and
  -0.5 / 0 do not (0.082, 0.085). Frame 0 has no previous frame: its back vectors are garbage, leave it out.
- In a comp: Copy Aux (Vector), Copy Aux (Back Vector) -> Custom Tool `(r1-r2)/2`, `(g1-g2)/2` = the centred vector
  for Generic XY; Copy Aux (Z) -> Custom Tool `-r1` = depth. Both Copy Aux at float32.
- Frames 6 / 12 / 18 / 24 / 30 / 36 / 42, mean |result - truth| where something is drawn:

| | lit area | whole frame | energy |
|---|---|---|---|
| input (no blur) | 0.1208 | 0.0462 | 93.1-101.3 % |
| Fusion VectorMotionBlur 0.5 | 0.0573 | 0.0235 | 98.7-125.1 % |
| **MonoFX, Generic XY (centred)** | **0.0325** | **0.0133** | 93.2-101.1 % |
| MonoFX, Blender type (back, -forward) | 0.0334 | 0.0137 | 92.4-99.8 % |

  The streaks keep their length and light where VectorMotionBlur's come out short and up to 25 % too bright. The
  curve of the S is too slow within a frame for the two-vector parabola to help. Worst frame 24 (0.0725): a
  particle 0.23 units from the lens grows and leaves the frame during the shutter; a 2D vector moves it but cannot
  scale it, so its blur is a smear where the truth is a large faint disc. No NaN or negatives.
- Frame 24 looked into (2026-12-06): the two near particles (0.23 and 0.35 units from the lens, the camera closing
  0.43 a frame) are BEHIND the camera at the next frame. Their motion to the next frame is that point projected
  through the image centre: it lands on the far side of the centre and points the same way as the motion to the
  previous frame. The centred vector `(fwd - back) / 2` and Blender's parabola then walk the wrong way (the
  particle at the lower right went up-left, where it really flies out to the lower right). Each sprite also has
  one vector for all its pixels and a flat depth: its growth is in no channel.
- Fix (Blender type only, the Fuse's PrepVec): when the two vectors point the same way and exactly one of them lands
  across the image centre, the path is the perspective line `pos(t) = t (1 + k) / (1 + k t) d` (d the vector to
  the frame across the centre, k = -(|d| + q) / (|d| - q), q the other vector along d): a straight line, run faster
  towards the lens. A turn (both vectors the same way, landing on the pixel's own side: the S turns, frames 13,
  15, 37...; a bounce) keeps the parabola. A centre is the image's: an off-centre crop or lens shift breaks it.
  Measured: frame 24 0.0838 -> 0.0711 (0.0631 with Max Blur 400: the path is long), the seven frames 0.0334 ->
  0.0316. Synthetic check `accept_motion_blur.py --lens`: 0.0944 -> 0.0750, where the same disc on its exact path
  at its frame-0 size scores 0.0676: what is left is its growth. For Fusion's own 3D, feed Blender type, a Custom
  Tool giving R, G = rvelX, rvelY and B, A = -velX, -velY; the one centred vector cannot be mended.
- Growth (2026-12-06): the same k gives the size over the shutter, 1 / (1 + k t) of the size at the frame. A
  sprite has one vector for all its pixels, so on that path each pixel also moves away from the card's centre by
  (1 / (1 + k t) - 1) x its offset. The centre: 16 rays from the pixel walk while the vector stays the same, and a
  circle (Kasa least squares) is fitted to where they stop, then again without the points more than 15 % off it
  (another particle drawn over the card stops a ray short). A ray leaving the frame gives no point, so a card cut
  by the frame edge (frame 24's top-left particle) still finds its centre. Real geometry has its own vector at
  each pixel: the rays stop at once and the offset is about 0, so its growth (already in its vectors) is not
  added twice. Measured: `--lens` 0.0750 -> 0.0472 (under the 0.0676 of a path without growth); frame 24 0.0711
  -> 0.0608, 0.0512 with Max Blur 600 (at 200 the long paths of the particles at the lens are cut short, the
  corner one most); seven frames 0.0316 -> 0.0299. Only where a point is behind the camera at the next or
  previous frame: a card closing on the lens without crossing it is not grown.
- The ring at the card's frame-0 outline (2026-12-06): inside it the gather mixed the card's pixels as level
  neighbours (a normalised mean), outside it laid them over the background as a front layer (a coverage sum):
  two estimates that met with a step (lens plate, the side it flies to: 10 % too bright just inside, 15 % too
  dark just outside). The depth texture now carries the card in B (its growth rate K, 0 elsewhere) and how far
  inside its card the pixel lies in A (1 - offset / radius, from the same circle fit), kept through the Edge and
  mean passes. A card pixel is covered by itself and its card's pixels as a front layer over what is revealed
  behind, like the pixels outside, and every card sample counts 1 / (1 + K tau)^2 pixels (a card's pixel grows
  with it; without it the card came out 20 % too dark). Deep inside the card that front estimate falls short
  (the tile's sample line is not the pixel's own path), and the old level mix is right there: the two are blended
  by A (smoothstep over 0-0.5), the front one alone at the outline. Lens plate 0.0472 -> 0.0385, profile across
  the outline smooth; frame 24 0.0608 (the same), 0.055 with Max Blur 600 (0.0512 before: the overlapping small
  particles); seven frames 0.0297.
- The dark band along the motion (2026-12-06): Max Blur capped each pixel's path apart, so on a growing card
  (paths fanning out from its centre) the longer ones were cut and the shorter ones left; the line where the cut
  began showed as a dark band ahead of it and a bright one behind (lens plate at Max Blur 200; gone at 600). A
  card is now scaled alike, by its longest path (|g_open| + |g_close|) |d| + (|e_open| + |e_close|) radius. Also
  a card pixel always walks its own path (the 15 degree test switched along a line of the fan). Lens plate
  0.0385 -> 0.0312; frame 24 0.0643 at Max Blur 200 (0.0608 before: the whole card is now cut short alike, a
  shorter but clean blur), 0.053 at 600 (0.055); seven frames 0.0302. Left: short faint streaks at the card's
  back and top edges (tile sampling), and a 1-2 px band just outside its sides.
- The card drawn apart (2026-12-06): the streaks and side band came from the gather itself. A card's paths fan
  out at every angle, and a tile walks a few directions, so pixels between them got too few samples. Now the
  largest card reaching each tile is drawn exactly, as its own layer (`MonoFXMB_CardLayerKernel`). For each
  shutter time, the card pixel that lies over X is found backwards, Y = C + (X - C - g d) / (1 + e), where C is
  the card's centre and d, g, e are as in PrepVec, all scaled alike by Max Blur. The layer takes the bilinear mean
  over 32-256 times (one per ~1.5 px of the card's sweep; 64 left rings at the far edge). The layer goes over the
  gather, which leaves out that card's pixels. Lens plate 0.0312 -> 0.0100, with no streaks or band; frame 24
  0.0643 -> 0.0543 (energy 0.919 -> 0.958); frames with no card unchanged.
  Three traps found along the way:
  - Each card's centre fit (`MonoFXMB_CardKernel`) uses the pixel's own vector, not depth's B. The edge pass
    gives a card's K to the rim pixels around it, and the background vectors of those rim pixels gave a bogus
    centre with the largest radius, so the layer drew nothing.
  - The gather leaves out only the drawn card. The layer image is twice the frame's width, with the drawn card's
    K on the right. Leaving out every card's pixels lost the smaller cards in the same tile (f18 and f24, 6-9 %
    dark).
  - The layer and the gather decide which pixels belong to the card the same way: the pixel's K (`mb_same_card`).
    A card cut by the frame's edge has its centre fit off by more than 2 px per pixel, so it drew nothing and
    vanished.
  The layer got a kernel of its own: the gather already takes 7 textures, and with 3 more the last one read 0.
  Only the largest card per tile is drawn apart; smaller cards beside it keep the gather.
- The card layer is not held to Max Blur (2026-12-06). Drawn exactly, a card costs the same at any length, and
  Max Blur 200 cut a card at the lens short. Max Blur still holds every other blur, and cards left to the gather.
  To match this, `MonoFXMB_CardTileKernel` looks at every tile holding a card, not just those within Max Blur.
  It keeps a card for a tile when the card's sweep reaches it: the centre runs along d between its open and
  close places, and the card is at most (1 + e) x 1.5 x its radius on the way. The 1.5 is there because a card
  cut by the frame's edge has its radius fitted to what is left of it. The layer takes one time sample per
  ~1.5 px of sweep, 32-512.
  A card cut by the frame's edge has no image outside the frame, so grown, it showed the frame's edge as a
  straight cut. A point that maps outside the frame now reads the point opposite the card's centre instead (a
  sprite is round).
  Results:

  | Test | Before | After |
  |---|---|---|
  | Lens plate | 0.0100 | 0.0006 |
  | Fusion 3D f23 | 0.0437 (energy 1.03) | 0.0289 (0.99) |
  | Fusion 3D f24 | 0.0543 | 0.038 |
  | f18 | 0.0405 | 0.0396 |

- Cards drawn apart, three more fixes (2026-12-06):
  - **Card pixels gathered as far background.** A pixel of a card drawn apart is gathered as a still, far
    pixel, with its own colour left out. With the card's depth and path, the gather "revealed" the particles
    behind the card along the card's whole motion. It took them sharp from the unblurred image (f23: a sharp
    yellow shard and pink marks inside the big card).
  - **Two cards per tile.** Up to two cards are drawn apart per tile (`MonoFXMB_CardTileKernel` dirPass 2:
    the largest card after the first), the nearer over the other. With one card drawn apart, the other went to
    the gather, and their seam showed as square tiles (f24) and a ring (f18).
  - **The lens test at the card's centre.** The test for a point that flies past the lens (`mb_crossing`)
    checks a pixel's position. A sprite's pixels share its vectors but not its position, so near the line where
    the test turns, a card was one in part and not in the rest (f18: the pink card's K -1.326 on some pixels, 0
    on others). A pixel whose position lies within 256 px of that line, where a card could straddle it, is now
    tested at its card's centre (`mb_sprite_offset`). Pixels farther from the line skip the sprite fit.

  | Frame | Before | After |
  |---|---|---|
  | f18 | 0.0396 | 0.0279 |
  | f23 | 0.0289 | 0.0273 |
  | f24 | 0.038 | 0.0364 |
  | Eleven frames, mean | 0.0298 | 0.0238 |

  Frames without a card are unchanged.

  Tried and dropped (no gain):
  - Filling a card's missing pixels inside its disc from the point opposite its centre.
  - Drawing what lies inside the card's disc over the card, as a front layer.
  - Recognising card pixels by their own vector instead of depth's K: the lens plate went from 0.0006 to 0.0015,
    because it loses the card's soft rim.

- **A card's soft edge without what shows through it** (`MonoFXMB_CardCleanKernel`, 2026-12-06). f18's pink
  card has a soft edge about 20 px wide (alpha 0.67 to 0.45 from radius 118 to 132). What lies behind shows
  through it: black, particles, the orange card. Those pixels carry the card's depth and vectors, so the card
  layer grew each of them with the card, and they became orange, yellow and dark rays. At one radius the colour
  varied with a standard deviation of 0.15 to 0.29.
  A sprite's soft edge is the same all round, so of the card's pixels at the same distance from its centre (32
  angles), the one with the lowest alpha holds the least of what is behind it. The card is drawn with that
  pixel. The swap happens only where the colour (unpremultiplied) differs by more than 10 %, not where only the
  coverage does. Without that limit, the pixel grid's uneven coverage of a hard edge darkened the lens plate's
  rim (0.0006 to 0.0031).
  What showed through goes into a second half, `(own - card) / (1 - card alpha)`. Inside another drawn card's
  outline it is that card, seen through this one's edge: the orange card under the pink one is drawn from it.
  Left out, that area went dark (f18 0.036). Given to the gather instead, the orange card and the particles
  there came out sharp, because no motion of their own is known at those pixels.

  | Frame | Before | After |
  |---|---|---|
  | f18 | 0.0279 | 0.0277 |
  | f23 | 0.0273 | 0.0272 |
  | f24 | 0.0364 | 0.036 |
  | lens plate | 0.0006 | 0.0006 |

  The rays are gone. The particles seen through the pink card's edge are left out of the result; in Fusion's
  3D blur they show faintly through it.
- **Faint rays and dotted lines left at the card's rim** (2026-12-06), from three causes:
  - **Two cards with one growth rate.** The pink and orange cards fly past the lens side by side, and their K
    (-1.3257 and -1.3234) differ by less than the 1e-3 tolerance. Recognised by K alone, each card's pixels
    counted as the other's in the layer, in the clean pass and when the gather left them out. A card is now its
    K and its depth (within 2 %): `mb_same_card_z`. The depth of a card sits in the card texture's alpha and in the
    B, A of the layer's right half.
  - **Particles of nearly the card's colour.** The clean pass's 10 % colour limit let a pale pink particle over the
    card's edge through (0.18 against 0.183). It is now 3 %.
  - **The rim past the soft edge.** The edge pass hands the card's depth and K to a ring of pixels round it
    (r 134-135 on f18). The card has faded out there, and what shows is what lies behind: the orange card and
    particles, alpha up to 1. Grown, each of those pixels drew a dotted ray. A rim pixel (past the card's radius
    minus 2 px) whose colour is not the card's 3 px further in is now left out. A hard edge's rim is the card's
    colour, so it stays (lens plate 0.0006).

  f18 0.0277 -> 0.0275, f24 0.036 -> 0.0356, eleven frames 0.0239 -> 0.0237.

- **A card's growth from the depth of the frames around it** (`MonoFXMB_CardGrowthKernel`, 2026-12-06). f18's
  halo was narrower and dimmer than in Fusion's 3D blur (up to 0.045 darker over its left side). The growth came
  from the vectors (k -1.33), but the card's depth from frame to frame (1.23, 0.766, 0.283) says k -1.71. The S
  camera turns, so a point's screen motion is not the straight line in camera space the perspective path assumes,
  and a sprite carries one vector for all its pixels.
  The Fuse now reads the Depth input at the frames before and after (`GetSource(req.Time -/+ 1,
  REQF_SecondaryTime, ...)`, as Fusion's own Frame Average does). For a card, it reads the depth of the card's
  centre at the frame on its own side of the lens, which is the centre plus the vector to that frame. That gives
  `k = 1 - z_other / z`. Only the growth `e` takes it. The path `g` keeps the vectors' k, which fits both
  vectors. The depth is used only when the card is there:
  - its depth agrees within 3 % at 2 px round the point;
  - its k is 0.67-1.5 x the vectors'.

  Otherwise the vectors' k stays. That covers another thing in front, the centre off the frame, and a single
  frame or the first frame of a sequence. Checked per card with numpy:

  | Card | Vectors' k | Depth's k |
  |---|---|---|
  | f24 | -1.544 | -1.544 |
  | f23 | -0.717 | -0.699 |
  | f18 pink | -1.326 | -1.706 |
  | f18 orange | -1.323 | -1.346 |

  Scaling every card's growth by 1.29 instead made f23 and f24 worse (0.0301 and 0.0476).
  Measured with the test comps' depth as three-frame sequences (`depth_seq/`, `motion_blur_plate.write_comp`):

  | Test | Before | After |
  |---|---|---|
  | f18 | 0.0275 (energy 0.944) | 0.0242 (0.970) |
  | f23, f24 | 0.0274, 0.0356 | unchanged |
  | Eleven frames, mean | 0.0237 | 0.0234 |

  Without a neighbouring frame's depth the Fuse acts as before.
- **A card half hidden behind a nearer card** (2026-12-06). On f18 the pink card's core hides half the orange
  card, and the orange card came out wrong in two ways:
  - **Its centre was off.** The sprite fit's rays also stopped at the pink card's edge, so the orange card's
    centre came out ~30 px off and its radius 64-82 for ~100 (different at each pixel). Grown about that centre,
    it was drawn too far out. `MonoFXMB_CardKernel` now fits over 32 rays (`mb_card_offset`) and leaves out a ray
    that stops at something nearer than the card. Every pixel of the orange card now gives (387, 391) and radius
    ~103. The other kernels keep `mb_sprite_offset`.
  - **What the pink card uncovered was dark.** The pink card is smaller at shutter open and uncovers that half,
    but the image has no colour for it (0.48 for 0.58 there). A sprite's colour depends on the distance from its
    centre alone, so where the card is hidden behind something nearer, the layer takes the mean of its pixels
    that show at the same distance (`mb_card_radial`, CardClean's own colour, 32 fixed angles). Where nothing
    shows at that distance, which is the orange card's centre behind the pink core, it takes the nearest distance
    farther out that does, since a sprite's core is flat. Behind a soft edge it blends with what shows through,
    by the front card's alpha (0.5 to 0.98).

  Three traps along the way, each drawing straight seams along the motion:
  - The nearest pixel that shows: its colour jumped from angle to angle.
  - A hard switch at the front card's alpha 0.98.
  - A hidden core left at 0: a hole swept into a dark finger.

  Check the card layer alone (the orange card's own layer, colour and alpha) when seams show.

  | Frame | Before | After |
  |---|---|---|
  | f18 | 0.0242 (energy 0.970) | 0.0230 (0.992) |
  | f24 | 0.0356 | 0.0342 |
  | f23 | 0.0275 | 0.0273 |
  | Eleven frames, mean | 0.0234 | 0.0231 |

- **Particles seen through a card's soft edge** (`MonoFXMB_BehindKernel`, 2026-12-06). CardClean splits what
  shows through the edge into its right half. At those pixels the vectors and depth are the card's, so it was left
  out: f18's pink card hid the small particles behind its edge, which the 3D blur shows through it as faint
  streaks. The ring 110-135 px from the card's centre held 18 % of f18's error, 0.067 a pixel.
  A small particle seen through the edge usually reaches past it. Before the gather, a ray walks out from the
  card's centre, straight and at 15 and 30 degrees to either side, up to 48 px. The first pixel it meets that
  passes all of these lends its path and depth:
  - past the card;
  - farther than the card;
  - no card itself;
  - covered (alpha 0.3 or more);
  - of the same colour as what shows through, within 50 %.

  The pixel is then that particle, at the colour seen through the edge, and the card's layer goes over it. When
  the ray meets nothing (behind another card, which that card's layer draws, or only empty background), the pixel
  is left out as before. One ray tore particles into pieces. RGBA images only.

  | Frame | Before | After |
  |---|---|---|
  | f18 | 0.0230 | 0.0208 (ring 0.067 -> 0.039) |
  | f23 | 0.0273 | 0.0255 |
  | f24 | 0.0342 | 0.0309 |
  | Eleven frames, mean | 0.0231 | 0.0225 |

  These particles still came out as round dots with a faint streak. The gather left out the drawn card's pixels
  as samples, so a particle there had nothing behind it to fade into over its own blur. It kept its full colour
  where it sits, and only its streak over the card was faint. With what shows through the edge handed out, the
  gather now takes the card's pixels as what lies behind the card: far, still and empty (colour 0). Each
  particle fades along its own path, as in the 3D blur. Only when BehindKernel ran (`params.behind`); without it
  they are left out as before.
  - Recomputing the tiles from the borrowed paths changed nothing: the neighbour max already reaches them.
  - Handing out the colour behind the card (CardClean's right half) through BehindKernel would need it to read
    the card layer's output. That hung headless Fusion, so the colour is taken as 0.

  | Frame | Before | After |
  |---|---|---|
  | f18 | 0.0208 | 0.0206 |
  | f23 | 0.0255 | 0.0254 |
  | f24 | 0.0309 | 0.0312 |
  | Eleven frames, mean | 0.0225 | 0.0225 |

  The numbers barely move, but the look does: streaks instead of dots, as in the 3D blur.

## Whole shot (sh025 0-45, 2026-12-03)

The `sh025_lighting_v008` beauty and crypto_z (copies, unblurred) with a motion-vector pass rendered alone:
- Lean vector pass: the crypto_z settings with the `crypto` node bypassed, `husk_disable_lights`, every ray
  limit 0, 4 samples, and a Python LOP keeping only the `motion*` var on the render product. Lights, AOVs,
  hair, displacement and subdivision barely change the time (46-52 s for one frame). What does: the ROP's
  `allframesatonce`. Without it each frame starts its own `husk`, and Karma XPU's start-up (shaders, textures)
  is 45-90 s every time; with it the first frame takes ~97 s and the next ~13 s or less. 0-45 took 6 min (an
  earlier run, one husk a frame, needed ~53 s a frame). With `allframesatonce` the output path keeps its frame
  variable escaped (`mv.\$F4.exr`), else husk refuses to overwrite one file.
- The Fuse (Vector Type Karma, Render Shutter 0.5, defaults) over 46 frames in a headless Fusion: 24 s. No NaN
  or negatives on any frame, energy 99.9-100.25 %. Frame-to-frame second difference in the moving region
  0.374 against the input's 0.423 (no frame above the input's); in the still region 0.0163 against 0.0149
  (blur from the moving areas onto their neighbours). Vectors reach 330 px at frame 36: Max Blur 200 caps it.
- Again with the extra gather directions and the colour rim test (2026-12-04): 46 frames in 12 s, no NaN or
  negatives, energy 100.00-100.12 %; second difference in the moving region 0.372 against the input's 0.423
  (no frame above the input's), still region 0.0164 against 0.0149, as before.

## In the Fusion 21.2 GUI (2026-12-03, sh025 f35 test comp in the sandbox)

- Fusion calls `NotifyChanged` only for inputs created with `INP_DoNotifyChanged = true` (without it a click on
  "Shutter as in" changed nothing): for a change in the Inspector and for the values a comp loads (the MonoFX DOF
  session checked it on a fresh Fusion), never for a script's `SetInput`. It runs in a
  Lua state of its own, where a global set there is gone at the next call. So the form last seen is kept on
  the tool (`self:SetData("MonoFX.ShutterForm")`, saved with the comp). `OnAddToFlow` shows the fields of the
  saved form and vector type again at load, a safety net (checked: a comp saved with Film shows Angle and
  Position). Clicked
  by the user in the Inspector: Houdini 0 / 0.5 -> Blender gave Start on Frame, 0.5; -> Film gave 180, Opening;
  -> Unreal 0.5 (centred: Unreal has no off-centre shutter).
- Proxy: the viewer shows the half-size image with every blur the same length as at full size.
- Speed: 0.016 s a frame at 1920 x 1080 (Fusion's timer, one 1/64 s step), Fusion's VectorMotionBlur 0.141 s;
  the three EXR Loaders take 0.6 s. Fusion must be restarted to load a changed Fuse; the tool's Reload button
  and reopening the comp kept the old code.

## Not checked yet
- Other shots; hair, glass and volumes (one vector and one depth per pixel: render those with 3D blur).
- Motion Blur with MonoFX DOF on a shot with a lens of its own (sh025 has none: a lens was picked for the test).
