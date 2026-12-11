# MonoFX Motion Blur (Fusion Fuse) - spec

Status: draft for the user's review, 2026-12-03. Nothing is built yet.

## Why

Monos shots are rendered without motion blur (the user's decision for Karma: `enablemblur=0` on beauty and
crypto_z, because blur smears depth, normals and crypto). Blur is then added in the comp, and Fusion's own
Vector Motion Blur only smears each pixel along its own vector: no front / back, so the background is
dragged with a moving object, the object's outside edge stays sharp (a still background pixel does not
know something moves across it), and rims get halos. Game engines (Unreal, Unity HDRP) get a believable
blur from the same data (colour, one screen-space vector, depth) with a reconstruction filter. The user
asked for that as a Fuse (2026-12-03).

Success: on a shot's frame, the Fuse's result reads like Karma's own 3D motion blur of that frame
(measured, see Checks), with no halos, no smeared background over a sharp foreground and no flicker,
fast enough to scrub in the GUI.

## Goals

- A Fusion Fuse **MonoFX Motion Blur** (`Fuse.MonoFX_MotionBlur`, category MonoFX), GPU (DCTL), beside
  MonoFX DOF in `apps/fusion/Fuses/`, shipped the same way.
- Inputs: **Image** (linear, unblurred), **Vectors**, **Depth**. Works with Karma (`motionvectors`,
  `hitPz`) and Blender (Vector pass, Z).
- Blur that knows front from back: a moving object blurs over what is behind it, a still or slower
  object in front stays sharp, the moving object's outside edge blurs outward.
- Energy kept (sum of light in = out, within 0.5 %), no NaN, no negatives, alpha blurred with colour.

## Non-goals

- No vectors from optical flow (Fusion's Optical Flow already does that); no vectors from the camera alone.
- No real revealed background: what was behind a moving object is guessed from nearby background pixels,
  as engines do. Shots that need it split layers in render.
- Hair, glass, volumes: one vector and one depth per pixel; those shots render 3D blur (the user knows,
  2026-12-03).
- No change to Houdini / Blender tools. The render setup to get vectors is documented, not automated.

## Anti-goals (a failure even if it runs)

- A sharp foreground (hand in front of a moving background) picks up blur or a halo.
- Dark or bright rims around moving objects, or a visible tile grid.
- Grain or flicker between frames that the input does not have.
- Touching the artist's running Fusion while testing (rule from MonoFX DOF: test on a clone in a separate
  headless Fusion).

## Approaches

1. **Reconstruction filter (McGuire et al. 2012 and its 2013 / UE follow-ups) - recommended.** Tile max
   vector (tile = a few px), neighbour max over the tiles a blur can reach, then per pixel a gather of
   N samples along the neighbour max vector (and along the pixel's own vector when they differ a lot),
   each sample classified front / back against this pixel by depth, weighted by whether its own blur
   reaches this pixel. This is what engines ship; it fixes the outside edge and the front / back cases.
   Same structure as MonoFX DOF (dilate, then gather), so its kernels, inputs and checks carry over.
2. Scatter / splat into depth layers, composited back to front. MonoFX DOF tried a 12-bin splat and it
   was no cleaner than its gather (edge pixels come from the data); heavier on the GPU. Dropped.
3. Per-pixel line blur along its own vector (what Fusion's Vector Motion Blur does). Already available
   and is the problem. Dropped.

Pick: 1 (Claude's call, the user asked for the engine method; to confirm with this spec).

## Design

### Inputs

- **Image**: RGBA, linear, before grade / glow / grain / DOF (DOF after blur, as a camera does).
  Premultiplied colour and alpha are blurred together.
- **Vectors**: an image whose channels hold the vector, mapped on the Loader (Part / channels, as for the
  DOF's Depth). Modes (**Vector Type**):
  - *Karma motionvectors*: R = x, G = y in pixels; B unused (always 0).
  - *Blender Vector*: R, G = one direction, B, A = the other (which is to the previous frame and which
    to the next is measured in spike S2). With two vectors each sample walks the two half-segments,
    so curved / accelerating motion bends at the pixel instead of going straight.
  - *Generic XY*: R, G, any scale, set by Vector Scale.
- **Depth**: red = distance along the camera (Karma `hitPz`, Blender Z). Only ratios are compared, so no
  unit setting. Empty depth (0 / NaN / far clip) is far. No depth: every sample is treated as same depth
  (still better than Fusion's: the outside edge blurs), and the info line says so.
- Different sizes, no image or no vectors: the image passes through unchanged.

### Controls

- **Shutter as in** (the user's ask, 2026-12-03: the shutter reads the way the DCC that rendered the shot
  shows it, so the artist types the camera's own numbers, no conversion by hand). A menu; the fields
  below it change with it, and all of them become one shutter interval `[open, close]` in frames
  around the current frame:
  - *Houdini / Karma*: **Shutter Open** / **Shutter Close** in frames, as the USD camera's
    `shutter:open` / `shutter:close` (Houdini Camera LOP). Default for Karma vectors.
  - *Blender*: **Position** (Start on Frame / Center on Frame / End on Frame) and **Shutter** in frames
    (default 0.5), as Render Properties > Motion Blur. Default for Blender vectors.
  - *Film*: **Shutter Angle** in degrees (180 = 0.5 frame) and **Position** (Centred / Opening / Closing).
  - *Unreal*: **Amount** (0-1, 0.5 = 180 degrees, centred) and **Max** in % of the frame width, as
    Post Process > Motion Blur; Max then replaces Max Blur (px).
  Switching the menu keeps the same interval (the other fields are rewritten from it), so a comp set
  in one way reads the same in another. The info line shows the result in every form once
  ("open -0.25 / close 0.25 frames = 180 deg centred").
  Spike S1 also checks whether Karma writes the camera's shutter into the EXR header; if so, a **From
  render** button fills the fields from the Vectors input's metadata.
- **Vector Scale** (default 1) and **Flip X / Flip Y**: defaults per Vector Type come from spike S1/S2,
  so a correct render needs no change.
- **Max Blur (px)**, default 64: longer vectors are capped (length, not direction).
- **Samples**, default 16 (Quality: 8-64). Static per-pixel jitter (no flicker, as MonoFX DOF's spiral).
- **Depth Softness**, default 0.25 % of depth (2 % until 2026-12-09, see the `--curl` notes in
  `docs/architecture/fusion_motion_blur.md`): how far apart two depths must be to count as front / back.
- **View**: Result / Vectors (hue = direction, brightness = length) / Tile max / Front-back (red front,
  green same, blue back).
- Proxy: vectors and Max Blur are pixels of the full frame, scaled by `Width / OriginalWidth`
  (a lesson from MonoFX DOF).

### Passes (DCTL kernels, one source, run like MonoFX DOF's `run()`)

1. **Prep**: read the vector(s), apply type, scale, flip and the shutter interval `[open, close]`, cap at
   Max Blur; write per pixel half-vector(s) and depth. Pixels whose vector is under 0.5 px are still.
2. **TileMax**: per tile (size = 20 px, the builder may change it), the longest half-vector.
3. **NeighbourMax**: per tile, the longest TileMax within reach (`ceil(MaxBlur / tile)` tiles); this
   is what lets a still pixel next to a moving object receive its blur.
4. **Gather**: per pixel, if NeighbourMax is under 0.5 px, copy. Else take `Samples` samples along
   NeighbourMax (half of them along the pixel's own vector when it points elsewhere by more than ~45
   degrees, the 2013 follow-up), symmetric about the pixel with jitter. Each sample's weight is the
   McGuire sum: front sample whose blur reaches here + back sample (this pixel's blur reaches it) + both
   blurred and overlapping. Normalised with the centre pixel's own weight, so a still pixel in front
   stays exact.
5. **Info**: the shutter in every form on the tool's info line (a count of pixels capped by Max Blur
   would need a read-back of the GPU image: left out, Claude's call).

### Render setup to get vectors (documented, not automated)

- Karma: vectors are all 0 with `enablemblur=0`. A separate pass (`mv`) with `enablemblur=1`, AOV
  `motionvectors` only, few samples; beauty and crypto_z stay unblurred. Depth comes from crypto_z
  (unblurred). Spike S1 decides whether the `mv` pass may use a tiny shutter (unblurred edges) and what
  its vector length means. The `karma-aov-passes-ocio` skill gets the result.
- Blender: View Layer > Passes > Vector, with Motion Blur off in the render.

## Spikes (before building the full Fuse)

- **S1 Karma vector meaning**: on a frame with a known move (a point's pixel position at frames N-1,
  N, N+1, read from the USD), compare to `motionvectors`: per frame or per shutter, which direction,
  y up or down, and whether a shorter shutter on the `mv` pass shortens the vectors. Gives Karma's
  defaults for Vector Scale / Flip / Shutter Position.
- **S2 Blender Vector order**: same test on a Blender render: which pair is previous / next, sign, y.
- **S3 Reference**: render the test frame with Karma 3D motion blur (`enablemblur=1` on beauty), same
  shutter, as the reference image for Checks.

## Checks

- Static: `tests/test_fusion_motion_blur_fuse.py` like `test_fusion_dof_fuse.py` (kernel params all set,
  kernel names and texture inputs match).
- Headless Fusion on a clone of a shot comp (never the running Fusion): energy 99.5-100.5 %, no NaN /
  negatives; no vectors / other size / Shutter 0 give the input unchanged (difference 0).
- Against S3's reference on the moving object's outline and the still foreground: the profile across
  the edge and the mean difference per region, Fuse vs Fusion's Vector Motion Blur vs reference.
- Flicker: second difference over 5 frames no higher than the unblurred input's.
- Shutter forms: the same interval typed in each "Shutter as in" form gives the same image (difference 0);
  switching the menu keeps the interval.
- Sweep: shutter 0 / 90 / 180 / 360 degrees and off-centre (open 0 / close 0.5), Max Blur 8 / 64 / 200, Samples 8 / 64, each View, each Vector Type.
- GUI check after a Fusion restart (a new Fuse needs one): scrub speed on a 1920x1080 frame.

## Left to the builder

- Tile size, sample pattern, the exact McGuire weight terms, how far the "own vector" second direction
  goes: chosen by the reference check, written in `docs/architecture/fusion_motion_blur.md` with the
  numbers, as MonoFX DOF did.
- Install: as MonoFX DOF (`%APPDATA%\Blackmagic Design\Fusion\Fuses`, then the installer).

## Depends on

- `apps/fusion/` and MonoFX DOF are on branch `claude/dev-plugin-dof-fusion-4b021a`, not merged to main
  yet. This Fuse shares nothing with it but the layout and the test pattern, so its branch starts from main
  and creates `apps/fusion/Fuses/` itself (Claude's call, 2026-12-03); the two meet when both merge.
  Neither is in the installer yet.
