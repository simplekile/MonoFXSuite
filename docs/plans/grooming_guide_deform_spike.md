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
