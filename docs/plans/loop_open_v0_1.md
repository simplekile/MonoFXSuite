# Loop Open v0.1 (spec)

A modelling tool in the Blender add-on (`tools/fx/monofx_pipeline_blender/`, MonoFX tab > Model): the modeller
selects an edge loop (an eye opening, the lips), the tool builds a curve rig on it, the modeller opens, closes or
reshapes the loop with the rig's controls or the Open / Close buttons, and saves the result as a shape key.

Status: design approved by the user, 2026-12-06; built (plan in `loop_open_v0_1_plan.md`), then changed after
the first try in Blender (see "After the first try").

## Why

Modellers need the eye and mouth in another state than the one modelled (a closed eye, an open mouth) to check
the lids and the inside of the mouth, and to hand the face rig blink / mouth shapes. Moving loop rings by hand is
slow and uneven. The result the user wants is a **shape key** (the user's answer, 2026-12-06); the rig is only a
tool during modelling.

## Goals

- Select one closed edge loop in Edit Mode, press Build: a curve with controls follows that loop.
- Moving a control moves the loop along the curve and the rings around it with a smooth falloff.
- Open / Close buttons: Close brings the upper and lower controls together, Open puts every control back.
- Save shape key: the current shape becomes a shape key on the mesh; the mesh's own vertices stay as they were.
- Remove: the rig, its modifier and its attributes go; saved shape keys stay.

## Non-goals (v0.1)

- A rig for animation or for the face rig department (MonoRig does face rigs). Nothing of the rig is published.
- Open loops other than a half loop on a Mirror plane (a crease, a nostril edge), mirrored rigs (one rig per eye on
  a full mesh), animating the controls, separate L / R shape keys on a half mesh (see Half meshes).

## Anti-goals

- The tool changes the base mesh (vertex positions of Basis) or its topology.
- A model publish carries the rig, or a deformed mesh because a rig is left on.
- Vertices far away along the surface (the other lip, the nose) move because they are near in space.

## Approaches (picked: A, the user's pick 2026-12-06)

- **A. Geometry Nodes reading a curve.** A Bezier curve follows the loop, empties hooked to its points are the
  controls; a Geometry Nodes modifier moves each loop vertex with the curve and the rings around it by falloff.
  Smooth shape, the falloff radius changes live, the shape key is the mesh evaluated with the rig. Cost: a
  node group built from Python; speed on dense meshes must be measured.
- B. Armature with generated weights: simpler, but the loop kinks between bones and a new radius means new weights.
- C. Lattice / hooks on vertices: a lattice does not follow a curved loop, hooks per vertex give no smooth shape.

## Design

### Build (Edit Mode, one mesh, one closed edge loop selected)

1. `loop_open_logic.order_loop` orders the selected vertices around the loop (refuses: nothing selected, not one
   closed loop, a vertex with more than two selected edges).
2. Corners: the two loop vertices farthest apart along the loop's main axis (PCA of the loop's points). The loop
   is split there into side 1 (the half with the higher average along the axis normal to the main one and to the
   loop plane's normal, the upper lid / upper lip) and side 2. Parameter `t` per loop vertex by arc length:
   0 = corner A, 0.5 = corner B, through side 1 first.
3. A closed Bezier curve object with `2 + 2 * K` points at even `t` (K = **Controls per side**, default 3, 1-7),
   handles Auto, fitted so its rest shape lies on the loop. One empty per point (sphere display, size from the loop
   width), each curve point hooked to its empty (Hook modifiers). Objects go into a collection
   `MonoFX_LoopRig/<rig>`, parented to the mesh object so they move with it.
4. On the mesh: point attributes `mfx_lo_<rig>_t` (float, -1 off the loop) and `mfx_lo_<rig>_rest` (vector,
   the rest curve's point at that `t`); a Geometry Nodes modifier `MonoFX Loop Open <rig>` (node group
   `MonoFX Loop Open`, made once, version in its name or a custom prop) moved to the **top of the stack** (before
   Mirror / Subdivision). Inputs: the curve object, the rig name (attribute names), Radius, Falloff shape.
5. Rig name: a field before Build, default from the loop's side (`L` / `R` / `C` by the sign of x) and an index
   (`Loop_L`, `Loop_L.001`); several rigs on one mesh work side by side.

### Pivot: sliding over the eyeball (the user's ask, 2026-12-06)

- A lid closes by turning around the eyeball, not on a straight line: a straight Close cuts the lid into the ball.
  Each rig has a **Pivot** (an empty in the rig's collection) and a **Slide on sphere** toggle: on by default for a
  closed loop (eye), off for a half loop (mouth; the modeller can turn it on and move the pivot to the jaw hinge).
- Pivot at Build: the origin of a second selected object if there is one (the eyeball), else the centre of a
  sphere fitted (least squares) to the loop and the two rings of vertices around it; the modeller can move it.
- In the node group, with Slide on sphere on, every moved vertex keeps its rest distance to the pivot:
  `p' = pivot + normalize(p + d - pivot) * |p - pivot|`. A control may be dragged anywhere; only its movement
  around the pivot counts, so the lid stays on the ball's surface (and its thickness stays).
- Close / Open with Slide on sphere on move controls on arcs around the pivot (slerp of the directions, lerp of the
  distances) instead of straight lines, so the controls themselves stay on the sphere too.

### Half meshes (Mirror modifier; the user's answer, 2026-12-06: models are half with Mirror)

- A loop crossing the mirror plane (the mouth) is half a loop on a half mesh: it is accepted when it is open and
  both its ends lie on the plane of a Mirror modifier on the object (the modifier's axis, its mirror object if set;
  tolerance its merge distance, at least 1e-4). Any other open loop is refused.
- Half loop: corner A = the loop vertex farthest from the plane; side 1 runs from the upper end to corner A, side 2
  from corner A to the lower end; `t` 0 at the upper end, 0.5 at corner A, 1 at the lower end. The curve is open,
  with `3 + 2 * K` points (both ends, corner A, K per side). The two end controls are locked on the mirror axis
  (`lock_location`) so they slide only in the plane.
- The modifier sits above Mirror, so Mirror copies the shape to the other side. A vertex on the plane keeps its
  mirror-axis coordinate (that component of its displacement is 0), so the seam never opens.
- The shape key is made on the half mesh (the mesh with only the rig on, before Mirror) and Mirror applies to it, so
  on a half mesh one key closes both eyes. L / R keys are made after Mirror is applied (outside this tool, v0.1).
- A closed loop on a half mesh (an eye) works as on a full mesh.

### Node group

- Displacement of a loop vertex: `d = sample(curve, t) - rest` (Sample Curve by factor on the live curve). At rest
  `d = 0`, so the mesh is unchanged until a control moves.
- Other vertices: displacement of the loop vertex at the end of their shortest path along the surface (see "On
  Helen" below; it was the nearest loop vertex in space), times a falloff
  weight from the **distance along the surface** to the loop (Shortest Edge Paths with the loop as end vertices,
  edge cost = length), smoothstep to 0 at Radius. Default Radius = 0.5 x the loop's width (corner to corner).
  Distance along the surface keeps the other lip and the nose still (anti-goal 3).
- Topology never changes (the key copies the evaluated vertices one to one).

### After the first try (2026-12-06, the user's "Fix all 5")

Trying the built tool on an eye with an opening and a half mouth found five problems; all five were fixed:

1. **Lids did not meet.** Closed, the lids stayed up to 7.8 % of the eye's width apart (the half mouth 15 %), and
   dragging an upper control moved the lower lid (up to ~4 % of the width). Three causes, three fixes:
   - Sample Curve by *factor* is a share of the curve's length, so a longer upper lid slid every vertex along the
     loop. A loop vertex now stores its place on the rest curve's evaluated points (`k + u`, between evaluated points
     k and k + 1: `loop_open_logic.polyline_params`), and the node group samples Curve to Points (Evaluated) at that
     place on both curves. Both curves use `loop_open_nodes.CURVE_RESOLUTION` (32) points per segment.
   - The corner controls had Auto handles: closed, the controls on both sides of a corner meet and leave that handle
     no direction, so the upper and lower curves left the corner in opposite directions (a leaf-shaped gap at each
     corner). Corners (`t` 0 and 0.5) get Vector handles.
   - A loop vertex is a little off the rest curve (the fit); the lid facing it sits at `Pair Total - t`, and that
     offset fades as the two close (their distance on the live curve over their distance at rest), so closed lids
     meet on the curve.
   Measured on the test eye: closed gap 0 (was 7.8 %), the lower lid stays put when an upper control moves.
2. **Buttons greyed out while a control was selected** (the panel showed the rig, the operators asked for an
   active mesh; Select Controls made a control active). Every rig operator acts on the mesh the panel shows: the
   active mesh, or the mesh a selected control or pivot belongs to.
3. **A mesh duplicated with its rig shares the curve and controls**; Remove on the copy deleted them, breaking the
   original. Remove now leaves them while another mesh's modifier reads the curve, and the panel says "Controls
   shared with ...".
4. **A round loop** (no long axis) put its corners on a random diagonal. When the loop's long axis is under 15 %
   longer than its short one, the corners go along x (projected into the loop's plane).
5. **Controls hidden by the mesh** (half inside the skin, fully once dragged in with Slide on sphere): controls and
   the curve are drawn In Front.

Also: `loop_open_nodes.set_input` tags the mesh for update; a script's change of a modifier input was not
re-evaluated by itself.

### On Helen (2026-12-09, the user's "test thử trên model helen", then "Sửa luôn")

Tried on a copy of `char_Helen_uv_v019_clean.blend` (`Geo_Head`, 5,839 vertices, Subdivision 2; eye and mouth
are not holes, they fold inward): her left eye's lid rim (28 vertices) and the mouth's lip-contact loop (60 vertices;
she is modelled with the lips closed).
- **Mouth did not open.** A vertex followed its nearest loop vertex *in space* (Sample Nearest): the lower lip's
  inner edge lies 0.36 mm from the upper lip's loop vertex and 1.9 mm from its own, so it went up 2.8 mm with the
  upper lip and the opening became a flat wall with creases at the corners. Now a vertex follows the loop vertex
  at the end of its shortest path along the surface: the Shortest Edge Paths already used for the falloff, its
  Next Vertex Index followed to the end by pointer jumping (a Repeat zone, `END_PASSES` 12 passes = paths up to
  4,096 edges, an internal attribute that never leaves the group). Helen: that lip edge goes down 4.8 mm with its
  lip, the mouth opens on the teeth; flipped faces 0 of 778 (were 8), and the eye's 11 of 875 went to 0 too (the
  wrinkle on the lower lid by the inner corner is gone). 204k-vertex head: 0.075 s an evaluation.
  Check: `test_lips_touching` (a lower-lid vertex laid against the upper lid; it moved 0.15 before, 0 now).
- Eye, measured: closed gap 0.7 mm at most (median 0.28 mm) on a 15.7 mm opening; no lid-rim vertex inside the
  sclera or cornea; nothing beyond Radius moves; 0.035 s an evaluation with Subdivision.
- Left as they are: the pivot fitted from the lid is 6 mm off the eyeball's centre (`Geo_Eyes_Sclera` holds both
  eyes, so selecting it as the eyeball gives its origin, not this eye's centre); a small kink in the closed upper
  lid by the outer corner; a shape key at 0.5 moves the lid in a straight line through the eyeball (a shape key
  interpolates linearly; an in-between key would fix it).

### Open Wide (the user's ask, 2026-12-09: "miệng helen đang đóng sẵn, vậy có nút mở rộng sẵn k")

Open only puts the controls back where they were built, so a mouth or eye modelled closed (Helen) could not be
opened but by dragging every control. **Open Wide** (beside Close / Open; Adjust Last Operation tunes it) opens from
the rest places: **Opening** = the gap in the middle as a share of the loop's width (default 0.4), a parabola to 0
at the corners (a half loop: largest at the Mirror seam); **Upper share** = how much the upper side takes (default
0.5; a jaw opens mostly below). With Slide on sphere each control keeps its rest distance to Pivot. State `wide`,
so Save Shape Key names the key `<rig>_wide`.
- Direction (`loop_open_logic.open_direction`): across the corner axis and the outward normal (Pivot to the
  controls' centre: closed lips lie almost on a line, their own plane says nothing), toward +z, +y for a loop facing
  straight up. Which half is upper (`side_a_up`): the controls' means, and when they tie (closed lips) the mesh
  three rings beside each half.
- Helen's mouth: Opening 0.4, Upper share 0.3 opens on the teeth (upper lip +2.8 mm, lower -4.9 mm), 0 of 778
  faces flipped. At 0.7 the lower lip flattens and 10 faces flip: Slide on sphere keeps the lips on a sphere 14 mm
  around the fitted pivot, which bends a large opening back.
  Checks: `test_open_wide` (a slit opened, the split follows Upper share, Open puts it back) and the logic tests.

### Several loops: hold the lip's volume (the user's ask, 2026-12-09: "chọn nhiều hơn 1 loop ... giữ volume môi")

With one loop, the rings beside it follow with the smoothstep falloff, so a lip opened wide gets thinner: on Helen
(Open Wide 0.5, Upper share 0.3) the lower lip, contact loop to three rings out, went from 5.07 to 6.44 mm (+27 %),
a thin sliver. Now Build takes loops side by side (the user's pick over a Hold slider):
- `loop_open_logic.band_loop`: the band's boundary is its edges with at most one fully selected face beside them
  (edges on the Mirror plane left out, so a half band gives two chains). One piece = one loop (as before); two =
  a band, the smaller (bounding box) is the opening's edge and gets the curve; a patch (one piece, faces inside)
  and loops with a gap are refused. Build tries the selected edges as one loop first, so a plain loop builds as
  before.
- The other selected vertices are stored as `mfx_lo_<rig>_hold` (1.0); the node group (input Hold Attribute)
  measures the falloff from the loop and the held vertices (a second Shortest Edge Paths), so they move fully with
  the loop vertex they reach along the surface. Remove takes the attribute off.
- Helen, contact loop + three lip loops (240 vertices): the lower lip 5.07 to 5.18 mm (+2 %), the lip stays round;
  0 of 898 faces flipped. Sphere test: the outer loop of a three-loop band moves 1.02x the curve's loop (0.48x
  without the band). Checks: `test_band`, the `test_band_*` logic tests.

### Update Loops (the user's ask, 2026-12-10: "ko sửa đc selection cho rig đã tạo à")

Changing a rig's loops meant Remove then Build, which lost the name, Radius, Slide, Meet and the pivot. The rig
row has **Update Loops** (refresh icon, Edit Mode on the rig's mesh): the selection is read first (a bad one is
refused and the rig stays as it was), then the rig is removed and built again on the new loop or band with the same
name, controls per side (`loop_open_logic.controls_per_side`), Radius, Slide on sphere, Meet, pivot location and
modifier position; saved shape keys are not touched. The controls go back to rest: a new loop has other vertices,
so a dragged pose cannot carry over (save it as a shape key first). A rig whose controls are shared with a
duplicated mesh is refused (Remove and Build). One undo step; it stays in Edit Mode. Check: `test_update_loops`.

### Panel (Model > new tab **Shape**, beside Prep / Bake / Publish)

```
Loop Open
  Name [Loop_L      ]  Controls per side [3]
  [ Build from selected loop ]                (Edit Mode, one loop)
  -- rigs on <mesh> --
  Loop_L      Radius [0.012]   [Close] [Open]   [select controls]  [x]
  Shape key [Loop_L_close]  [ Save shape key ]
```

- Close: for each pair (side 1 control i, side 2 control i, i from corner A) both move to
  `lerp(side2, side1, Meet)`; **Meet** default 0.3 (lids meet nearer the lower one; 0.5 for a mouth). Corners stay.
  Open: every control back to its rest place (stored on the empty as a custom prop at Build). One undo step each.
- Save shape key: name defaults to `<rig>_close` after Close, `<rig>_open` after Open, `<rig>_shape` otherwise.
  Adds Basis if the mesh has no shape keys; other shape keys' values are set to 0 for the save and put back, so
  the key holds only this rig's change. The key is the mesh evaluated with only this rig on (other modifiers and keys off for the read): Blender's Apply as Shape Key refuses a Geometry Nodes modifier ("Only deforming modifiers can be applied to shapes"). The new key's
  value is 0. A name already used asks to replace or adds `.001` (Blender's own rule: adds `.001`).
- Remove (x): deletes the curve, empties, collection, modifier and the two attributes; leaves shape keys.

### Publish safety

- A model publish never carries a loop rig: the publish refuses while a `MonoFX Loop Open` modifier is on a
  publish mesh, with the line "Remove the Loop Open rig on <mesh> (its shape keys stay)". (Where it hooks into the
  existing publish checks is left to the builder.)

## Code layout

- `loop_open_logic.py` (no bpy, pytest): order loop, corners, side split, `t`, control placement, Close positions,
  default names.
- `loop_open_nodes.py`: builds / finds the node group.
- `loop_open.py`: operators (`MONOFX_OT_loop_open_build`, `_close`, `_open`, `_save_shape`, `_remove`) and the tab.
- Tests: `tests/test_loop_open_logic.py`; Blender check `tests/blender/accept_loop_open.py` (a UV sphere with an
  eye-like loop: build, close, save shape key, remove; Basis unchanged, key differs only within Radius along the
  surface, rig objects and attributes gone; and a half sphere with Mirror and a half mouth loop: the end controls
  stay on the plane, plane vertices keep x = 0 in the key, the mirrored result has no gap at the seam).

## Left to the builder

- Fitting the Bezier to the loop (a least-squares fit or points on the loop with Auto handles, whichever keeps
  `d = 0` at rest within 1e-5).
- Node group details, speed on a ~200k-vertex head (measure; Shortest Edge Paths over the whole mesh may need a
  first cut to vertices within Radius in space).
- Control colours / size, wording of refusals.
