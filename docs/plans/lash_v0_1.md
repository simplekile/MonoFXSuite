# MONO Lash v0.1 (spec)

A procedural eyelash SOP HDA, `mono::lash::0.1` in `otls/mono_lash.hdalc`, built like MONO Brow (`brow_v0_1.md`):
its own HDA, a numpy core, a Houdini adapter, presets measured from the five AOV XGen characters. It replaces
the lash branch Helen's groom still copies from her old groom file (`lash_back_to_world`), and the lash half of
the unshipped prototype `mono_proto::browlash::0.1`.

Status: draft, open decisions at the end (to settle with the user before building).

## Measured (2026-12-06)

Source: L:\Packages\3D\Tencent\AOV Characters, read with the skill `maya-ascii-reader` (no Maya). One eye (x > 0)
per character. Lash sources:

| Character | Upper lid | Lower lid | Notes |
|---|---|---|---|
| YN | XGen `jiemao_s` (59 guides) | XGen `jiemao_x` (43 guides) | also a lash card mesh, not used |
| LD | card mesh `Eyelash_mesh` + XGen `jiemao_hair_01` | the same | the card's quad columns read as strands |
| Su | XGen `jiemao_Des` + strand mesh `jiemao_mesh` (254 strands) | the same (90 strands) | guides and mesh agree within a few degrees |
| ShaJia | three card meshes (thick cards around a few lash profiles) | one card | no XGen lashes; read coarsely, low confidence |
| ALS | XGen `ALS_jiemao01_des` (51 guides) | XGen `ALS_jiemao02_des` (27) | its strand meshes curl less than its guides |

Every XGen lash description is clumped (`clump 1.0`, a `clumpScale` ramp that closes toward the tips) and has
stray masks; widths 0.015-0.023 cm upper, 0.008-0.015 lower.

Frame at a lash root (the one the HDA will use): `t` the lid's tangent (inner -> outer corner), `f` the eye's
forward (normal of the eye opening's plane, made normal to `t`), `a` away from the opening (up on the upper lid,
down on the lower). u runs along the lid from the inner corner (0) to the outer corner (1), by arc length.
Elevation = angle of the root's direction from `f` toward `a`; curl = how far the strand turns, toward `a`, root to
tip; fan = angle of the root -> tip chord toward the outer corner. Length is x the eye's width (corner to corner).

Upper / lower, values at the first lash, the middle and the last lash (ramps of 9 keys in
`tools/fx/lash/presets.json`):

| Char | Lid | Lashed u | Length (x width) | Elevation deg | Curl deg | Fan deg | Strands |
|---|---|---|---|---|---|---|---|
| YN | upper | 0.01-1.00 | 0.19 / 0.30 / 0.33 | -13 / -30 / -4 | 58 / 99 / 84 | 28 / 12 / 23 | 59 guides |
| YN | lower | 0.28-0.85 | 0.10 / 0.13 / 0.17 | 34 / 38 / 90 | 47 / 46 / 30 | 12 / 12 / 46 | 43 guides |
| LD | upper | 0.04-1.00 | 0.10 / 0.24 / 0.31 | -9 / -24 / -12 | 30 / 64 / 60 | 24 / 7 / 28 | 64 |
| LD | lower | 0.09-0.93 | 0.08 / 0.12 / 0.17 | 45 / 45 / 78 | 38 / 38 / 45 | -1 / -14 / 3 | 54 |
| Su | upper | 0.08-0.99 | 0.13 / 0.19 / 0.23 | -37 / -54 / -44 | 50 / 56 / 90 | 16 / 5 / 38 | 254 |
| Su | lower | 0.12-0.97 | 0.08 / 0.11 / 0.14 | 25 / 43 / 59 | 60 / 35 / 30 | 15 / 8 / 20 | 90 |
| ShaJia | upper | 0.00-1.00 | 0.06 / 0.24 / 0.17 | 14 / -9 / 35 | 11 / 22 / 38 | -23 / 1 / -5 | cards |
| ShaJia | lower | 0.56-0.82 | 0.06 / 0.07 / 0.05 | 42 / 39 / 48 | 11 / 10 / -27 | -5 / 0 / 3 | cards |
| ALS | upper | 0.13-0.88 | 0.19 / 0.44 / 0.32 | -12 / -2 / 13 | 74 / 96 / 96 | 24 / 17 / 10 | 185 (mesh) |
| ALS | lower | 0.35-0.99 | 0.06 / 0.15 / 0.17 | -5 / 15 / 44 | 35 / 64 / 61 | 15 / 10 / 12 | 26 (mesh) |

What every character shares: upper lashes leave the lid pointing forward or a little down (elevation -54 to +13)
and curl up 60-100 deg, longest in the outer half; lower lashes leave pointing down (elevation 25-90, rising toward
the outer corner) and curl 30-60 deg; length grows toward the outer corner on both lids; lashes fan toward the
outer corner at both ends of the lid (10-45 deg) and little in the middle; where along the strand it curls: 0.45-0.7
(about even, as on the brow). The lower lid has no lashes near the inner corner (first lash at u 0.1-0.35).

## Generator

Per lid, roots spread along the lid curve from Start to End by the Density ramp, a small random offset onto the lid
skin; each root's strand in its frame (t, f, a): leaves at Elevation (+ jitter), turned toward the outer corner by
Fan, curls by Curl toward `a` evenly (one bend, never a kink, as the brow), length = Length ramp x eye width x
Length; then clumps: the lid's roots are grouped into Clumps along u, and each strand's tip is pulled toward its
clump's centre strand by Clump Amount, growing from the root (0) to the tip (1), like XGen's clumpScale.
Roots are snapped onto the skin (input 1); strands stick out of it and are not laid on it.

## Inputs and output

1. Skin at rest (any scene unit; Centimetres per Unit: 100 for Helen's metre groom).
2. Lid curves: per eye an upper and a lower curve, inner -> outer corner (see open decision 1).
3. Animated skin (optional): same points as input 1; the lashes are point-deformed by it.

Output: open polylines with the groom's hair attributes: prim `name` (default `Eyelash`), `group`, `side` (L / R),
`id`, `clumpid` / `clump_id` (the lash clump), `skinprim`, `skinprimuv`, `restroot`, `Cd`; point `width`, `rest`,
`tightness`, `curveu`; detail `gl_shadeopencurves`. Extra: prim `lash_lid` (0 upper, 1 lower), `lash_u`.

## Parameters (about 32)

Lashes tab: Preset, Length (x every Length ramp), Jitter (deg), Centimetres per Unit, Seed, Points per Strand.
Upper and Lower tabs, each: Count (0 = none), Start, End, ramps Length (x eye width), Elevation, Curl, Fan, Density,
Clumps, Clump Amount, Width (cm). Hair tab: Name, Group, Width Profile, Color, Deform Radius.

## Open decisions

1. Lid curves: drawn by hand (like the brow's centre curve), or found from the face mesh and the eyeball (the edge
   where the lid leaves the ball; it worked on YN / LD / Su / ALS but gave bumps on YN and failed on ShaJia's
   low-resolution head), or drawn with a fallback that finds them.
2. Clumps in v0.1 (every AOV lash is clumped) or later.
3. One node for both lids (Upper / Lower tabs) or one node per lid.

## Handoff

- Branch `claude/mono-lash-2ff371` (worktree `grooming-v03-s1-stack-d1d840`), based on MONO Brow
  (`claude/eyebrow-procedural-houdini-07b83c`). Nothing pushed.
- 2026-12-06: measured the five AOV lashes (scripts and data in the session scratchpad
  `C:\Users\DTAPC~1\AppData\Local\Temp\claude\s\857669884056\scratchpad\m`: `strands.py`, `measure.py`,
  `make_presets.py`, `meas_<char>.json`, `lid_<char>.png`); this spec drafted.
