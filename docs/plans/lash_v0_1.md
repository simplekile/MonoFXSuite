# MONO Lash v0.1 (spec)

A procedural eyelash SOP HDA, `mono::lash::0.1` in `otls/mono_lash.hdalc`, built like MONO Brow (`brow_v0_1.md`):
its own HDA, a numpy core, a Houdini adapter, presets measured from the five AOV XGen characters. It replaces
the lash branch Helen's groom still copies from her old groom file (`lash_back_to_world`), and the lash half of
the unshipped prototype `mono_proto::browlash::0.1`.

Status: built 2026-12-06 (v0.1); clumps remade the same day (v0.2 clumps, section below, type name unchanged). Decisions at the end; notes for working on it in `tools/fx/lash/CLAUDE.md`.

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

Frame at a lash root (the one the HDA uses): `t` the lid's tangent (inner -> outer corner), `f` the eye's
forward (`f0`, the normal of the eye opening's best-fit plane through both lid lines, on the skin normal's side,
made normal to `t`), `a` away from the opening (up on the upper lid, down on the lower). `f0` tilts about 25 deg
down from the face's +z on these heads, so elevations read against +z are ~25 deg off: everything is measured in
the `f0` frame. u is the nearest point of the lid line to the root, by arc length, 0 inner corner, 1 outer.
Elevation = angle of the root's direction from `f` toward `a`; curl = how far the strand turns, toward `a`, root to
tip; fan = angle of the root -> tip chord toward the outer corner. Length is x the eye's width (corner to corner).

Presets (`tools/fx/lash/presets.json`, 9-key ramps over u' from the first lash to the last): values at the first,
middle and last lash. Counts are per lid of one eye, set to the lashes the character shows (XGen guide counts are
lower); curl is the measured value x 15/14 (a 16-point resample reads ~7 % low).

| Char | Lid | Lashed u | Length (x width) | Elevation deg | Curl deg | Fan deg | Count | Clumps (v0.1) | Width cm |
|---|---|---|---|---|---|---|---|---|---|
| YN | upper | 0.08-0.95 | 0.26 / 0.41 / 0.39 | 15 / -1 / 30 | 68 / 104 / 79 | 26 / 17 / 32 | 160 | 26 | 0.02 |
| YN | lower | 0.34-0.99 | 0.13 / 0.17 / 0.21 | 10 / 5 / 65 | 51 / 52 / 34 | 12 / 20 / 31 | 80 | 14 | 0.015 |
| LD | upper | 0.04-0.99 | 0.11 / 0.24 / 0.32 | 14 / -12 / -1 | 33 / 65 / 62 | 15 / 8 / 33 | 140 | 24 | 0.0215 |
| LD | lower | 0.07-0.93 | 0.07 / 0.12 / 0.17 | 46 / 31 / 54 | 42 / 41 / 49 | 4 / -14 / 3 | 70 | 12 | 0.0215 |
| Su | upper | 0.04-0.95 | 0.13 / 0.19 / 0.23 | -5 / -28 / -21 | 54 / 53 / 97 | 16 / 11 / 38 | 254 | 40 | 0.0175 |
| Su | lower | 0.09-0.97 | 0.08 / 0.11 / 0.14 | -4 / 16 / 26 | 68 / 38 / 33 | 19 / 9 / 21 | 90 | 16 | 0.0175 |
| ShaJia | upper | 0.01-1.00 | 0.07 / 0.19 / 0.17 | 6 / 29 / 33 | -32 / 65 / 36 | 13 / -25 / 0 | 120 | 20 | 0.02 |
| ShaJia | lower | 0.56-0.82 | 0.06 / 0.07 / 0.05 | 12 / 8 / 16 | 12 / 11 / -30 | -5 / 0 / 3 | 40 | 8 | 0.015 |
| ALS | upper | 0.11-0.94 | 0.17 / 0.44 / 0.30 | -2 / 2 / 12 | 78 / 103 / 101 | 28 / 16 / 8 | 185 | 30 | 0.018 |
| ALS | lower | 0.35-1.00 | 0.06 / 0.15 / 0.17 | -8 / 6 / 28 | 38 / 68 / 69 | 15 / 10 / 16 | 60 | 10 | 0.008 |

v0.1's clumps (the Clumps column, clump amount 0.55 upper, 0.4 lower) were a fixed ~6 lashes a clump, not measured;
v0.2 replaces them (section "Clumps v0.2"); ALS's lower count is now 26, its strand mesh's. ShaJia's lashes are
cards, read coarsely: low confidence.

What every character shares: upper lashes leave the lid about straight out of the eye (elevation -28 to +30)
and curl up 55-105 deg, longest in the outer half; lower lashes leave about straight out or a little down (elevation -8 to
65, most at the outer corner) and curl 30-70 deg; length grows toward the outer corner on both lids; lashes fan toward the
outer corner at both ends of the lid (10-45 deg) and little in the middle; where along the strand it curls: 0.45-0.7
(about even, as on the brow). The lower lid has no lashes near the inner corner (first lash at u 0.07-0.56).

## Generator

Per lid, roots spread along the lid curve from Start to End by the Density ramp, a small random offset onto the lid
skin; each root's strand in its frame (t, f, a): leaves at Elevation (+ jitter), turned toward the outer corner by
Fan, curls by Curl toward `a` evenly (one bend, never a kink, as the brow), length = Length ramp x eye width x
Length; then clumps (v0.2, section below): groups of uneven sizes and single lashes shuffled along the lid, strays
among the single lashes, Keep off Skin, then each clump's strands pulled toward its middle strand by its Clump Amount,
growing from the root (0) to the tip (1), like XGen's clumpScale, and Keep off Skin again for a pulled strand that
crosses.
Roots are snapped onto the skin (input 1); strands stick out of it and are not laid on it. Keep off Skin (on by
default): a strand that passes through the skin (a segment hits it, past the first hundredth of the strand) turns
about the lid's tangent at its root toward the eye, 4 deg at a time, up to 60; prim `lash_turned` holds the degrees,
and the node warns about strands still crossing. Lower lashes curling into the cheek were the case that needed it.

## Inputs and output

1. Skin at rest (any scene unit; Centimetres per Unit: 100 for Helen's metre groom).
2. Lid curves (optional): per eye an upper and a lower curve, or one closed loop, drawn either way. Without them,
   Lid Edges (Lashes tab): an edge group or a pattern (`p12-13 p13-14`) on the skin, the edges where the lid meets
   the eye; chained, then split into lids at the corners like a loop. Sides from the sign of x (left eye at +x).
3. Animated skin (optional): same points as input 1; the lashes are point-deformed by it.

Output: open polylines with the groom's hair attributes: prim `name` (default `Eyelash`), `group`, `side` (L / R),
`id`, `clumpid` / `clump_id` (the lash clump), `skinprim`, `skinprimuv`, `restroot`, `Cd`; point `width`, `rest`,
`tightness`, `curveu`; detail `gl_shadeopencurves`. Extra: prim `lash_lid` (0 upper, 1 lower), `lash_u`, `lash_turned`.

## Parameters (about 32)

Lashes tab: Preset (YN, LD, Su, ShaJia, ALS), Lid Edges, Length (x every Length ramp), Jitter (deg, 6), Keep off
Skin, Centimetres per Unit, Seed, Points per Strand (12).
Upper and Lower tabs, each: Count (0 = none), Start, End, ramps Length (x eye width), Elevation, Curl, Fan, Density,
Clumped, Clump Size + Variation, Clump Amount + Variation, Strays + Angle, Width (cm). Hair tab: Name, Group, Width Profile, Color, Deform Radius.

## Clumps v0.2 (2026-12-06)

The user's question after v0.1: lash count, how tight a clump is, how many clumps, big and small clumps between each
other. v0.1 split the lid into equal clumps of ~6 lashes (count / clumps, the same ratio in every preset), put every
lash in one and closed the tips 0.55 / 0.4: none of it was measured.

Measured. XGen (`.xgen` text): the Clumping module's mask is the share of lashes in clumps (YN upper `rand() < 80 %`,
lower 50 %, LD 85 % by `hash`, ALS a painted mask, Su no clumping module); `clumpScale` closes to 0 at the tip on
every description (tips gather fully); noise strays: YN 10 % (magnitude 0.5 upper, 0.2 lower), LD 50 % (0.2). Clump
counts and sizes are in XGen's clump maps, not the text, so they come from the strand meshes (Su `jiemao_mesh`, ALS
`Eyelash_up/down_Mesh`): two strands share a clump when their tips are closer than the median distance between
neighbouring roots (single linkage).

| Ref | Strands | Single | Clump sizes | Clump tips / roots span |
|---|---|---|---|---|
| ALS upper | 185 | 31 % | mostly 2-3, a 9, 10 and 11 between them (outer half) | 0.36 |
| ALS lower | 26 | 4 % | 4-5 clumps of 5-7 (spikes) | 0.32 |
| Su upper | 182 | 69 % | 2-4, one of 6 | 0.29 |
| Su lower | 162 | 62 % | 2-3, a few of 9-11 at the inner end | 0.34 |

(Su's lids split by root height here, not by the lid lines: 182 / 162 against the presets' 254 / 90, the same 344.)

Model (`core.clump_groups`, `clump_sizes`, `pull`, `strays`): Clumped of the lashes go into clumps, the rest stay
single; a clump's size is 2 + a gamma draw of mean Clump Size - 2 and shape 1 / Variation^2 (0: all the same, 1:
exponential, 1.5: a heavier tail, as ALS's), at most 4 x Clump Size; clumps and single lashes are shuffled along the lid,
so big and small alternate. Clump Amount is drawn per clump (x 1 +- its Variation). Strays turn only single lashes (a
lash in a clump is gathered by it), up to Angle about the root. Keep off Skin runs before the pull and again after it
for a pulled strand that crosses: run after the pull it turned clump members apart (LD, whose skin turns 46 % of the
upper lashes, kept 16 % of its lashes in clumps against the 85 % asked). All clump draws come after the strands, so
roots and shapes stay v0.1's (shape check unchanged: upper 0.02 / 9.1 / 7.4 / 8.1, lower 0.01 / 5.6 / 6.7 / 4.5).

Presets (Clumped, Clump Size, Variation; Clump Amount 1.0 upper, 0.8 lower, Variation 0.25; Strays, Angle): YN upper
0.8, 3, 1, strays 0.1 at 15 deg, lower 0.5, 3, 1, 0.1 at 8; LD both 0.85, 3, 1, 0.5 at 6; Su upper 0.35, 2.8, 1, lower
0.45, 3.8, 1.5; ALS upper 0.9, 3.2, 1.5, lower 1.0, 6, 0.2 (count 26); ShaJia (not measured) 0.6, 3, 1, 0.05 at 10.
ALS upper asks 0.9 to read 0.36 single (some clumps of the measured kind do not gather within a root spacing).

Checked: the same measure on each face, MONO Lash with its preset (hython, the HDA) against the strand mesh:

| | Single | Clumps | Mean size | Max | Tips / roots |
|---|---|---|---|---|---|
| ALS upper ref / v0.1 / v0.2 | 31 / 99 / 36 % | 41 / 1 / 37 | 3.1 / 2.0 / 3.2 | 11 / 2 / 8 | 0.36 / - / 0.17 |
| ALS lower | 4 / 70 / 0 % | 4 / 9 / 5 | 6.2 / 2.0 / 5.2 | 7 / 2 / 7 | 0.32 / - / 0.15 |
| Su upper | 69 / 94 / 73 % | 20 / 8 / 26 | 2.8 / 2.0 / 2.6 | 6 / 2 / 4 | 0.29 / - / 0.36 |
| Su lower | 62 / 66 / 54 % | 16 / 14 / 15 | 3.8 / 2.2 / 2.7 | 11 / 3 / 6 | 0.34 / 0.40 / 0.43 |

YN / LD have no strand mesh; their v0.2 reads 41 / 52 % single upper / lower (YN), 35 / 19 % (LD). Left over: ALS's
clumps gather tighter at the tips than its own (0.15-0.17 against 0.32-0.36), and Su's lower lid has no clump as big as
its 9-11 at the inner end. Pictures `clumps_ALS.png`, `clumps_Su.png` (ref mesh | v0.1 | v0.2, front).

## Decisions (the user, 2026-12-06)

1. Lids: drawn curves or edges picked on the skin (input 2, or Lid Edges); not found from the face mesh.
2. Clumps in v0.1 (every AOV lash is clumped); v0.2: uneven clump sizes, single lashes and strays (the user's ask).
3. One node for both lids, Upper / Lower tabs.

## Checked against the AOV lashes (2026-12-06)

Each character's own head and lid lines, its preset, left eye; the real strands measured the same way
(`cmp_<char>.png`: real | MONO Lash, front and side). Mean |MONO Lash - real| over four u bins per lid, all five:

| Lid | Length (x eye width) | Elevation | Curl | Fan |
|---|---|---|---|---|
| Upper | 0.02 | 9.2 deg | 6.7 deg | 8.5 deg |
| Lower | 0.01 | 5.3 deg | 8.7 deg | 4.8 deg |

Left over: LD's upper lashes stand up from the lid; on LD's head Keep off Skin turns 46 % of them (other lids
0-15 %), so they lie lower than LD's own (outer elevation -31 against -2). ShaJia's are cards, read coarsely.
MONO Lash makes more strands than the guides (the counts are the rendered lashes, not guides).

## Checked on Helen (sh025, 2026-12-06)

A sandbox copy of `sh025_groom_v008.hiplc` (`E:/01 Dev/sandbox/claude/lash/sh025_groom_v008_lash_test.hiplc`), in
`/obj/char_Helen_grooming1/Groom_Process` beside `lash_back_to_world`, not merged into `merge81`: MONO Lash with the
rest skin `subdivide2` (21,952 points), lid curves along her eye opening (two per eye), the animated skin
`object_merge34` (`OUT_LASH_LOCAL`, the same points) and Centimetres per Unit 100, then the same move to world
(81, 31, 327). Nodes `mono_lash_YN` and `mono_lash_LD` cook without warnings; at frame 25 the lashes follow the lid.

Her lashes (left eye, 475 strands from four hairgen branches) against MONO Lash, mean |diff| over u bins:

| Preset | Upper L/W | elev | curl | fan | Lower L/W | elev | curl | fan |
|---|---|---|---|---|---|---|---|---|
| YN | 0.19 | 26 | 15 | 8 | 0.04 | 11 | 5 | 12 |
| LD | 0.05 | 16 | 29 | 10 | 0.02 | 44 | 18 | 8 |

Her lashes are short (0.06-0.28 x eye width on the upper lid; YN's are 0.26-0.41), so LD is the closer start for
her; a Helen look would take LD's lengths with less elevation on the lower lid. No Helen preset in v0.1.

## Handoff

- Branch `claude/mono-lash-2ff371` (worktree `grooming-v03-s1-stack-d1d840`), based on MONO Brow
  (`claude/eyebrow-procedural-houdini-07b83c`). Nothing pushed.
- 2026-12-06: measured the five AOV lashes (scripts and data in the session scratchpad
  `C:\Users\DTAPC~1\AppData\Local\Temp\claude\s\857669884056\scratchpad\m`: `strands.py`, `measure.py`,
  `make_presets.py`, `to_presets.py`, `gen_aov.py`, `compare.py`, `helen_gen.py`, `helen_cmp.py`; a reboot may
  clear it); this spec drafted.
- 2026-12-06, same branch: built v0.1. Added `tools/fx/lash/` (core, build_hda, presets.json, CLAUDE.md,
  icons/mono_lash.png moved from `tools/fx/brow/icons/`), `apps/houdini/lash_adapter.py`, `otls/mono_lash.hdalc`,
  `tests/test_lash_core.py` (18 pass), `tests/houdini/lash/accept_lash.py` (18 checks, ALL OK), a MONO Lash
  section in the root `CLAUDE.md`, the icon path in `brow_v0_1.md`. Compared on the five AOV faces and on Helen in
  the sandbox copy above (no project file changed). Nothing pushed.
- 2026-12-06, branch `claude/xenodochial-noyce-7b235d` (from main after PR #76): clumps v0.2 (core, HDA parms,
  presets, tests: 22 pass, hython acceptance ALL OK). Measure scripts `clumps.py`, `clump_cmp.py`, `clump_pic.py`,
  `set_clumps.py` and the pictures copied to the side-session notes folder (`lash_clumps_v02/`); they read the
  first session's scratchpad `m` folder above.
- Next (not done): a Helen look (from LD); drawing lid curves or picking Lid Edges in the GUI; a shelf tool.
