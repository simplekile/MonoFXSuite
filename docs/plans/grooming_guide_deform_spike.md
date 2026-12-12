# Spike: Houdini 22 Guide Deform for MONO Grooming shots (t156, 2026-12-08)

Question (the user, after the market survey): could Houdini 22's Guide Deform 2.0 / Configure Guide Deform LOP replace
the per-frame hair cache of a shot, and how close is it to MONO's own shot deform?

Setup: Houdini 22.0.466, hython, sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t156_guide_deform/` (scripts in `py/`,
numbers in `out/run1/spike.json`, renders in `out/lop1/`, picture in `pics/`). Scene `sh020_t79.hiplc` (Helen, 61
locks, 95,467 strands, 3,280,793 points), anim publish sh020 v001 (hair mesh `Geo_HairBack/Bang/Base`, 196,202
points, 30 fps, frames 0-120). Reference = MONO's GROOM output with Shot deform on (each strand follows its own piece).

## 1. SOP: guidedeform::2.0 against MONO's GROOM (frames 10, 30, 50, 70, 90, 110, 120)

Distances in cm, point by point against MONO's GROOM at the same frame.

| variant | p50 | p95 | p99 | max | locks with p95 > 1 cm | cook / frame |
|---|---:|---:|---:|---:|---:|---:|
| Point Deform, deformer = hair mesh, Piece Attribute = piece, radius 2 cm | 0.006 | 0.04-0.055 | 0.12-0.15 | 0.66-0.97 | 0 | 0.7-0.8 s |
| Point Deform, no piece | 0.007 | 0.28-0.52 | 0.6-1.2 | 3.3-4.9 | 6-12 | 1.0-1.1 s |
| Guide Shape Interpolation, guides = piece centrelines (16 pts) | 1.1-1.7 | 4.0-5.7 | 6-9 | 10-15 | 54-61 | 0.2-0.4 s |
| Surface Deform (skin) | 0.01 | 4.7-6.2 | 17-20 | 72-75 | 23-26 | 0.03 s |

MONO's own deform: 0.35-0.45 s a frame after the capture. New kinks (> 60 deg over rest) of Point Deform with piece
follow MONO's (both 2-4 after frame 70; at frame 10 MONO 4,303, Point Deform 3,256: the anim's own).

Point Deform captured on each strand's own piece is MONO's deform to within half a millimetre p95. Without the piece
(what a whole-prim capture does) whole locks move up to 5 cm. Guide-based and skin-based methods do not hold
stylized lock shapes.

## 2. Render-time: Configure Guide Deform LOP in Karma (frame 60)

Setup: the rest groom split into one BasisCurves prim per hair-mesh prim, capture computed once on the SOP side
(guidedeform Point Deform, mode Capture, Piece Attribute piece, Delete Capture Attributes off: `pCaptPts` /
`pCaptWeights`), the anim publish sublayered as it is, a `rest` primvar authored on the three hair-mesh prims (rest hair
mesh, static), one Configure Guide Deform per prim (Point Deform, deformer = that anim prim, Use Orient Attribute
off: a Mesh deformer). husk, Karma CPU, 1920x1080, 16 spp, shot camera.

- Karma deforms the hair at render from the anim publish alone: no per-frame hair file. Against MONO's cache at
  frame 60: mean pixel difference 1.4 / 255, 0.6 % of pixels over 20 (`pics/sh020_f60_mono_vs_render_deform.png`).
- Disk, one frame: MONO's GROOM 16.6 MB (bgeo.sc), 39 MB as USD; sh020's 121 frames are 2-4.7 GB. Render-time: 0 a
  frame (the hair mesh is already in the anim publish). But the capture written once with Maximum Points 100 made the
  rest groom layer 1.5 GB (100 indices + 100 weights a point); a smaller Maximum Points was not tried.
- Pitfall found: a root layer with `framesPerSecond` 24 and `timeCodesPerSecond` 30 makes husk -f 60 read time code
  75: the first comparison looked wrong because of that, not the deform.

## Not tested

Motion blur (the procedural's samples), Karma XPU, Maximum Points 8-16 (capture size and quality), several frames
rendered in a row, render time and memory measured properly, another character (Goat), edited / drawn locks
(MONO's FK path for edited locks has no Point Deform equivalent), Preserve Shape / Clumps.

## What it means

Worth it: shots would carry no hair cache, only the rest groom + capture once per publish, and Karma follows the anim
publish. To do it for real: Maximum Points / capture size, motion blur, edited locks, and where `rest` comes from (the
UV publish's hair mesh, authored by the Loader).

## W5b step 1: render-time deform from the rig mesh, against W5's cache (t197_w5b, 2026-12-13)

Setup: Houdini 22.0.466, hython + husk, sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t197_w5b/` (scripts `py/`,
numbers `out/<shot>/sop_match.json`, `out/sh025_scalp/`, renders and `husk.json` / `img_cmp.json` in `out/r25/`).
Reference = W5 on main wired as `accept_v04_shot.py` wires it (frozen rig record, input 2 the clean anim's rig mesh
`t136_clean_anim/out/<shot>`, input 3 the shot's animated scalp) on `t134_s_anim`'s sh020 / sh025 scenes (Helen, 61
locks, 99,927 strands, 3,449,394 points). Variant = guidedeform::2.0 Point Deform, **deformer = W2's rig mesh** (not
the hair driver as in sections 1-2), Piece Attribute `lock_id`, radius 5 cm, captured once at rest (mode Capture), then
mode Deform per frame. Goat: no anim exists, so a synthetic one (`py/goat_anim.py`: head yaw 20 deg / pitch 10 deg, each
tube sheared up to 8 cm towards its tip, 2 locks edited first, 11 drawn locks already there; 79 locks, 399,302 strands,
13.2 M points). The machine was shared (another Houdini at 25-36 GB, session 132's hython): read ratios.

### Match (cm, point by point against W5 at the same frame; sh025 every 3rd frame 0-45, sh020 every 8th 0-120, Goat every 4th 0-48)

| | Max Points | p95 | p99 | max | strand body (last 90 %) p95 | roots: lock-frames > 0.1 cm off the scalp (item 8) | worst lock p95 off the scalp |
|---|---:|---:|---:|---:|---:|---:|---:|
| sh025 | 4 / 8 / 16 | 0.024-0.038 | 0.06-0.26 | 1.0-5.8 | 0.009-0.017 | 110 of 976 (W5: 0) | 3.9 (hair_back_03, f30) |
| sh020 | 4 / 8 / 16 | 0.057-0.46 | 0.15-2.3 | 1.1-5.5 | 0.05-0.47 | 160 of 976 (W5: 0) | 3.4 |
| Goat (synthetic) | 4 | 0.51-3.4 | 0.9-6.8 | 2.1-14 | 0.54-3.6 | 311 of 988 (W5: 0) | 2.6 |
| Goat | 16 | 0.47-3.2 | 0.8-6.0 | 2.1-14 | 0.50-3.4 | 325 of 988 | 2.1 |
| sh025, deformer + a scalp patch per lock | 4 | 0.34-0.37 | 0.7-0.9 | 2.8-5.8 | 0.30-0.32 | 312 of 366 | 1.4 |

- **Maximum Points does not matter**: 4, 8 and 16 differ by under 0.003 cm p95 on Helen (a hair point sits inside its
  own tube; every point used all its slots). On the Goat 16 is 5-10 % closer than 4.
- **The roots are the problem, not the strand.** Point Deform carries a strand rigidly with its tube; W5 takes the root
  from the animated scalp and blends into the tube over the root zone (`shot.ROOT_ZONES`). So 6-8 Helen locks have roots
  0.6-0.9 cm off the scalp already at frames 0-3 (near rest), up to 3.9 cm at sh025 f30; sh020's bangs (hair_bang_20 /
  03 / 19 / 02) differ by 1.6-4.2 cm p95 where W5's bang zone (3 / 9 cm) bends them. Item 8 (roots p95 <= 0.1 cm) fails
  on 11-16 % of Helen's lock-frames. Adding the scalp under each lock's roots to the deformer (same `lock_id`, 1.5 cm)
  pulls the worst root in (3.9 -> 1.4 cm) but leaves 52 of 61 locks' roots over 0.1 cm and spoils the strand body 20x
  (0.015 -> 0.30 cm p95): no fix with stock nodes.
- **Edited and drawn locks**: they deform no worse than mesh locks (Goat p95 by kind: mesh <= 3.3, edited <= 2.4,
  drawn <= 2.5 cm), because W2's rig mesh carries a tube for every lock, its edited or drawn shape included (unlike the
  hair-driver deformer of sections 1-2, where a drawn lock has no piece). The Goat's anim is a shear no rig makes: W5
  itself stretched strands there (length p95 up to 67 %), so its absolute numbers grade the method under a harsh motion.
- Cook (SOP, after the capture): Point Deform 0.28-0.36 s a Helen frame against W5's 0.64-0.66 s; Goat 0.8 / 1.5 s.

### Disk, render time, memory (sh025 frames 28-32, 960x540, 16 spp, motion blur on, Max Points 4)

| | W5 cache | render-time deform |
|---|---:|---:|
| disk | 41.4 MB a frame (USD; sh025's 46 frames 1.9 GB, sh020's 121 frames 5.0 GB) | 103.5 MB once (rest groom 41.4 + capture 62); rig mesh anim 0.16 MB a frame (in the anim publish) |
| capture size by Max Points (bgeo.sc, Helen / Goat) | - | 4: 96 / 395 MB, 8: 159 / 651 MB, 16: 274 / 1,109 MB (rest groom alone 32 / 126 MB) |
| Karma CPU, a frame | 30 s | 38 s (+25 %) |
| Karma XPU, a frame | 6.2 s | 5.4 s (same within noise) |
| husk peak memory CPU / XPU | 1.50 / 0.98 GB | 1.86 / 1.11 GB |
| process peak RSS (psutil, with the procedural's python) CPU / XPU | 2.45 / 3.32 GB | 2.57 / 3.50 GB |

- **Motion blur works**: husk samples the deformer at the shutter ((-1, 0, 0.25) -> -0.25 .. 0.25) and the hair blurs as
  much as the cache's (hair coverage 0.445 -> 0.495 cache, 0.445 -> 0.498 deform; blur on against off 10-12 / 255 mean
  for both).
- **XPU works** with the Configure Guide Deform procedural (husk's preframe runs it, engine-independent).
- Image against the cache, frame 30 without blur: mean 2.7 / 255 (CPU), 2.2 (XPU), 1.1 % / 0.5 % of pixels over 20,
  all at the roots by the head (`img/cmp_scene_cache_noblur_cpu_scene_deform_4_noblur_cpu_0030.png`); with blur on CPU
  the difference (7-8 / 255) is within CPU noise at 16 spp (CPU against XPU of the same cache: 6.6), XPU 3.5-4.3.

### Recommendation

Do **not** build steps 2-3 as planned (Publish writes the per-lock capture, the Loader deforms with Configure Guide
Deform). Everything around the deform holds (blur, XPU, render time, memory, ~18x less disk on sh025, edited and drawn
locks), but stock Point Deform cannot do W5's root zone: roots leave the scalp on 11-16 % of Helen's lock-frames (up to
3.9 cm), which item 8 forbids and a close-up shows at the hairline. Keep the cache (W5) as the shot path. If disk becomes
the real constraint, the next spike is W5's own deform (`VEX_SHOT_BIND` / `VEX_SHOT_DEFORM`, inputs rig mesh + animated
scalp) run at render as a Houdini procedural (invokegraph, as S-SHOT's (b) / (c)): exact by construction, but S-SHOT
measured 9-52 s a frame of procedural expand for its graphs, so that cost would be the question.
