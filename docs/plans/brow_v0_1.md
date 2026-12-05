# MONO Brow v0.1 (spec)

A procedural eyebrow SOP HDA, `mono::brow::0.1` in `otls/mono_brow.hdalc`, apart from MONO Grooming (the user's
decision, 2026-12-04: its own HDA, not inside `mono::grooming`; the two generators share nothing but their output).
It makes many beauty-brow styles from a few parameters, where the brows before copied the reference strands of one
character (YN) onto Helen.

## Why it is built this way

Measured on the five XGen brows of L:\Packages\3D\Tencent\AOV Characters (YN, LD, Su, ShaJia, ALS): their shapes
differ a lot, but the hair's direction measured against the brow's own middle line is nearly the same in all five.
So the brow is one centre curve with the brow's shape plus ramps along it (the user's design, 2026-12-03):

- Strands flow along a centre curve that has the brow's shape; toward the tail they hug it more, which makes the
  brow taper and the two layers meet in a herringbone.
- Every strand bends once, toward the tail (clockwise), never kinks.
- Two layers, bottom and top of the curve; per layer a ramp along the brow (head 0 -> last root 1) for follow,
  length and bend (the user), then follow at the edge and density (from the measurements).
- With follow 1 a strand's tip lands on the curve (the user).
- One tail: from Tail Converge every strand's follow is pulled to 1 (two tails came from the top layer's edge).
- Optional top / bottom outlines draw the band (the user); a soft limit keeps tips inside them (the user picked the
  soft limit of three: strands keep their length and lie flatter, a set overshoot is allowed).
- The tail keeps drooping past the drawn curve's end (its last quarter's curvature, at most 60 degrees), and the
  curve may be drawn on to the tail's tip with roots only up to Roots End.

Rejected on the way (2D prototypes, 2026-12-03): one shared direction field with two knobs (each style's field
differs more than that), noise per strand (neighbouring real strands deviate together, r 0.7 within 3 % of the
brow), building strands in the curve's own space (a curve rising at the head took half of every strand's bend).

## Inputs and output

1. Skin at rest (any scene unit; set Centimetres per Unit: 100 for Helen's metre groom).
2. Centre curves, one per brow, drawn head -> tail.
3. Outlines (optional): per brow a top and / or a bottom curve, any order: a prim above its centre curve is the top.
   A subnet has four inputs, so top and bottom share one.
4. Animated skin (optional): the same points as input 1; the brow is point-deformed by it (radius in cm).

Output: open polylines, the groom's hair attributes, so the brow joins the groom chain and its shading:
prim `name` (Hair tab, default `Eyebrow`: the groom prim the lookdev binds), `group`, `side` (L / R), `id`,
`clumpid`, `clump_id`, `skinprim`, `skinprimuv`, `restroot`, `Cd`; point `width` (Width cm x Width Profile, in
scene units), `rest`, `tightness`, `curveu`; detail `gl_shadeopencurves`. Extra: prim `brow_layer` (0 bottom,
1 top), `brow_u`, `brow` (curve index). These are the attributes Helen's hairgen Eyebrow (`name4`) carried.

## Laying strands on the skin

Strands are generated in the brow plane, then each one is laid in the skin's tangent plane at its root (smooth
point normals from a Normal SOP inside the HDA) and follows the skin's curvature by a quadratic fitted to the skin
height under it, plus Lift. Reading a faceted skin point by point put a kink at every face edge (the user's
"wrinkled strands" on LD's 6,435-point head, 2026-12-04): corner-to-corner change went from 4-5 to 0.3-0.4 degrees.
Rays start one brow length off the skin with a tolerance relative to it, so a metre scene works.

## Parameters (30, of which 12 ramps; trimmed by the user, 2026-12-04)

Brow tab: Preset (picking one applies it), Strands per Brow, Length (x every Length ramp), Lift, Band Height ramp
(x brow length; outlines replace it), Roots End, Tail Converge, Limit Tips / Tip Overshoot, Centimetres per Unit,
Seed, Points per Strand. Per layer: Follow, Follow at Edge, Length, Bend, Density (ramps holding real values). Head:
the two head angles. Hair: Name, Group, Width (cm), Width Profile, Color, Deform Radius.

Taken out as redundant (43 -> 30): the bend-position ramps (all five AOV brows measure ~0.5, sd 0.06: fixed even
bend), the band height from a curve attribute (the outlines do it), Curve in Band and Head Length (0.5 and 0.15 in
every preset: fixed in core), the head strand length factor (folded into each preset's Length ramp at the head),
the Apply Preset button, and one scale parm per ramp (the ramps hold their values; Length x is the one multiplier).

## Presets

`tools/fx/brow/presets.json`: the five AOV brows, every ramp measured from their guides (band, follow, follow at the
edge, length, bend, density, head angles). A preset sets ramps and head parms, not the shape: the shape
is the drawn curve (and outlines).

## Checks

- `tests/test_brow_core.py` (pytest, numpy): one clockwise bend, counts and layers, follow 1 on the curve, one tail,
  tail droop past the end, Roots End, outlines, the soft limit.
- hython `tests/houdini/brow/accept_brow.py`: a faceted sphere with two brows: roots on the skin, nothing under it,
  smooth strands, attributes, sides, outlines, a metre scene gives the same brow, the animated skin input.
- Rebuilt on the AOV faces themselves (curve and outlines from their real roots): YN matches its guides from head to
  tail (head 59 / 62 deg, tail -12 / -12 deg); LD within 1-10 deg per region on its full head mesh.

## Not in v0.1

Replacing the YN-copy brow branch in Helen's shot groom files (and a Karma render against it); eyelashes the same
way (the earlier `browlash_proto` had lashes); a VEX port (the Python SOP cooks Helen in ~0.6 s at rest, and a shot
only point-deforms); a panel; publish of the brow alone (it goes out with the groom).

The eyelash HDA (MONO Lash, built 2026-12-06, `docs/plans/lash_v0_1.md`) uses the icon the user picked 2026-12-04:
`tools/fx/lash/icons/mono_lash.png`, embedded like the brow's (an `IconImage` section, `setIcon("opdef:.?IconImage")`;
outside the HDA it is `opdef:/<namespace>::Sop/<name>::<version>?IconImage`).
