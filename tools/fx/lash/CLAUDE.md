# MONO Lash notes

- Spec, measurements and decisions: `docs/plans/lash_v0_1.md`. Core `tools/fx/lash/core.py` (numpy, no hou), Houdini
  side `apps/houdini/lash_adapter.py`, HDA built by `tools/fx/lash/build_hda.py` into `otls/mono_lash.hdalc`
  (PythonModule `from apps.houdini.lash_adapter import *`: every callback the HDA names is in `__all__`). Icon
  `icons/mono_lash.png`, embedded as an `IconImage` section.
- One node, both lids (Upper / Lower tabs, parms `up_*` / `dn_*`). Ramps have no defaults in a parm template: a new
  node gets the YN preset and the width profile from `on_created`.
- Lids: input 2 curves (per eye an upper and a lower line, or one closed loop, drawn either way), else Lid Edges (an
  edge group or pattern on the skin; its arrow button is Blast's group select, tags `script_action*` with
  `geometrytype` Edges), chained by `core.chains`. Per eye one closed loop or two open chains (paired by their
  nearest ends, need not meet at the corners); three chains on one eye pair wrongly. `core.eyes_from_lines` sorts them: the side from
  the sign of x (a face looking down +z, left eye at +x), corners at the extremes in x, upper = the higher line.
- Start / End past the corners (-0.5..1.5, slider -0.3..1.3; the user's ask, 2026-12-07): `core.lid_pair` gives each
  Lid a run-on past both corners, along the other lid's line where the two meet (within `CORNER_MEET` x the width:
  a loop, or chains sharing the corner), else straight along the end's tangent, up to `LID_REACH` x its length.
  `Lid.P`, `u`, `T` and `length` stay the lid's own (eye axes, width, the 0..1 part read exactly as before: the
  run-on adds samples outside it only). For eyes whose corner is not their farthest point in x: ShaJia's upper
  lashes run on past its outer corner, down the eye's outer edge (End about 1.1). Corners are still the extremes in
  x: the opening's long axis and its diameter put ShaJia's outer corner further in, the wrong way.
- The frame's forward is `f0`, the normal of the eye opening's best-fit plane (both lids), on the skin normal's
  side. It tilts ~25 deg below +z on real heads: measure and set elevations against it, never against +z.
- `core.frame`'s a (away from the opening) is t x f with one sign per lid, read at the lid's middle. A sign tested
  per root flipped near the corners, where a root lies beside the opening's centre: Su's lower lashes at u 0.1-0.2
  curled up into the eye.
- Length and Curl are `<lid>_<k>_base` x a 0..1 ramp, Elevation and Fan `<lid>_<k>_min` + ramp x (max - min)
  (`core.value`, `core.SCALED` / `RANGED`); defaults 1 / 0 / 1 read the ramp as the values, which keeps nodes saved
  before. Presets store the extremes and normalised ramps; a test checks the ramps stay 0..1.
- Width Ramp `<lid>_width` (Placement) x Width (cm) per strand (`thick` from `generate_lid`). Its template carries
  `rampfloatdefault` flat 1, so nodes saved before it read one width; a ramp added later needs the same tag.
- Preset menu: tokens are the AOV characters (presets.json keys, what saved nodes hold), labels the look
  (`build_hda.PRESET_LABELS`: Long Winged YN, Natural Short LD, Dense Fine Su, Upright ShaJia, Doll Clumped ALS).
- Each lid tab has sub-tabs Placement, Length, Elevation, Curl, Fan, Clumps (folder names `<lid>_<name>_tab`).
- Ramps read u' 0..1 from the first lash (Start) to the last (End). Length is x the eye's width (corner to corner),
  so presets carry over to any head size and unit; widths are in cm, divided by Centimetres per Unit.
- Keep off Skin: a strand that crosses the skin (`hou.Geometry.intersect` per segment, past its first hundredth)
  turns about the lid tangent toward the eye, 4 deg steps up to 60; prim `lash_turned` records the degrees and the
  node warns about strands still crossing. Strands are never bent or cut by it.
- Clumps (v0.2, spec section "Clumps v0.2"): Clumped share, uneven sizes (gamma around Clump Size, Variation),
  clumps and single lashes shuffled along the lid, strays only on single lashes. Order in `generate_lid`: groups,
  strays, Keep off Skin, pull, Keep off Skin again for pulled strands that cross (Keep off after the pull broke LD's
  clumps apart). Clump draws come after the strands: roots and shapes never change with clump settings.
- Lid input is the lash-line edge loop of the head (the anterior lid margin), not the wet line or a ring inside it:
  lashes rooted on those go into the lid skin and Keep off Skin turns them forward (short, crooked from the front).
  Presets are measured on those loops (spec section "Measured on the lid edge loops"); test on the same loops,
  never on a line fitted through reference roots (they float off the skin).
- Curl presets are measured x 15/14: a 16-point resample reads ~7 % less turn; default Points per Strand 12.
- An eye whose lid lines lie farther than `SKIN_GAP` (0.1 x its width, median) from the skin gets no lashes and a
  warning: with the skin blasted down to one eye and both eyes' curves in, every root of the other eye landed on the
  one nearest skin point left, a tuft at that eye's inner corner (the user's Su test, 2026-12-06).
- Warnings: a warning inside the locked HDA never reaches the MONO Lash node (`node.warnings()` stays empty; an Error
  SOP inside does not pass it up either, checked in Houdini 22.0.466). `cook` writes them to the detail attribute
  `lash_warnings`; the top parm Status (`details("./generate", ...)`, hidden while empty, greyed) shows them, and
  `drop_warning_attrib` takes the attribute off the output.
- Nearest skin point: `hou.Geometry.nearestPrim` tests every prim (5.1 ms a call on a 16,000-face head). A root lies
  on its lid line (ROOT_BAND onto the lid), so `lash_adapter.lid_skin` builds, per lid line, the skin's prims 3 rings
  around the skin points the line runs through (Lid Edges are those points, curves from the edge loops lie on them;
  prim attrib `orig`); a root searches the rings of its nearest line, the whole skin when the hit is farther than
  half NEAR_REACH. 2 rings moved one of LD's roots, 3 none. Rings, not a distance: keeping prims whose points all lie
  within a distance cut the one holding roots' nearest point on the acceptance test's coarse face. Each root is
  looked up once (a root never moves: keep_off, strays and the pull turn about it). `hou.Geometry.intersect` is
  accelerated (~4 us), keep using it.
- Strands are written in one call per attribute (`write_strands`): a call per point was ~0.1 s of a cook.
- Cook (2026-12-06, best of 5, GUI): Su 0.37 s (688 lashes), YN 0.34, ALS 0.27, LD 0.27; output identical to before.
- A Python SOP starts with its input's geometry: `geo.clear()` first (the acceptance test's curve SOP too).
- Checks: `python -m pytest tests/test_lash_core.py`; hython `tests/houdini/lash/accept_lash.py` (suite on
  PYTHONPATH; 20 checks on a synthetic face).
