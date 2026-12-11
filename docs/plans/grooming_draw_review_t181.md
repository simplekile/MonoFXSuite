# t181 · Draw lock review and directions (MONO Grooming)

Session t181, 2026-12-12, for lead 105. This is a review only: no code change, no Houdini GUI run, no hython run.
Read on origin/main a71fd0c: `apps/houdini/grooming_points_state.py` (`_mouse_draw`, `_redraw_start`, `_skin_hit`,
`_place_draw_ring`, `onMouseWheelEvent`), `grooming_adapter.py` (`draw_lock`, `_new_drawn`, `redraw_lock`,
`_stroke_on_skin`, `drawn_spine_arrays`, `most_skin_group`), `logic.py` (`stroke_handles`, `redraw_handles`,
`drawn_profile`, `drawn_neighbour`, `new_drawn_overrides`), `points_keys.py`, `ui_spine.py`, `tools/fx/grooming/CLAUDE.md`,
`docs/plans/grooming_v0_3.md` (notes 47, 48, 51) and `grooming_v0_4.md`. Timings come from the notes and from t168 / t169.

## 1. How Draw works today (artist's view)

1. **Enter**: press L over the viewport (a shelf hotkey from Select), the Tool bar's Draw cell, or the radial menu (right).
   Draw switches the viewport to Rest. Points and Draw run in one viewer state (`POINTS_STATE`, record `tool = "draw"`).
2. **Before the stroke**: a ring the size of the next lock's width follows the mouse on the scalp (`_place_draw_ring`).
   The mouse wheel changes the width (`wheel_width`). The strip shows "Next lock: Width / Thickness / Tip taper". These
   values follow whatever was set on the lock just drawn. Defaults: 2.0 x 0.6 cm, taper 0, which gives a pointed tip
   since t149.
3. **Stroke**: the press must hit the rest scalp (`IN_SCALP.intersect`). Otherwise the status line says "start the lock
   on the skin". Every 3 px of mouse travel adds one point (`STROKE_STEP_PX`). **Every point after the first lies on a
   plane through the root, facing the ray at the press** (`_on_plane(o, d, plane=hit, normal=d)`). The stroke has no
   depth and never touches the skin again. While dragging, the only preview is a blue polyline (`LINE_RGB`). There is
   no width, no section and no handles.
4. **Release**: a stroke shorter than 0.8 cm (`DRAW_MIN_CM`), or a click without a drag, draws nothing.
   Otherwise `adapter.draw_lock(node, stroke, width, thick, taper)` runs as one undo step "Draw lock":
   - The stroke is checked (`_stroke_on_skin`: starts within 5 cm of the skin, reaches at most 300 cm, thinned to
     2000 points) and its root is snapped onto the skin.
   - **Handles**: `stroke_handles` takes the fewest handles, 4 up to 12, at equal lengths whose Catmull-Rom curve lies
     within 0.25 cm (`STROKE_TOL_CM`) of the stroke. A stroke that 12 handles cannot follow is still taken, and the
     message gives the gap. Hand jitter larger than 0.25 cm therefore turns into extra handles and wobble.
   - **Skin**: the new lock's root oval takes skin by the split rule (note 30), and only the locks that gave skin recook.
   - **Group**: the group of the lock that gave the most skin (`most_skin_group`), else the group under the root.
     **Name**: `<group>_NN` (t147), or `drawn_NN` when the lock has no group.
   - **Settings from neighbours**: only Exclusive (overlap strength / edge / stack) and Root spread, taken from the
     nearest root in its group (`NEIGHBOUR_SETTINGS`, t152 / t168). Everything else comes from All locks plus its
     group. The width and depth are the strip's values, not the neighbour's.
   - **Section frame**: the width axis is the skin normal crossed with the root tangent, so the lock lies flat on
     the skin at the root and is carried along without twist. The root fades onto the skin over the first 25 %
     (`DRAWN_ROOT_FADE`).
5. **After**: the new lock becomes the selection and Draw stays on, ready for the next stroke. Cost: about 0.7 s
   hython on dense Helen (t169 "draw 0.69"), 0.94-1.2 s with the cook (t168), and 1.85 s hython / 3.8 s GUI on the
   Goat before t169's fixes. The first edit of a session is still a full split.
6. **Edit afterwards**: Drawn shape (Width, Thickness, Tip taper, and Width / Depth ramps since note 51), Edit points
   (handles, tilt, section), Reset shape (back to the drawn curve), and Del to delete (its skin goes back to its
   neighbours).
7. **Redraw** an existing lock: in Edit points, Shift + drag, or the strip's sticky Redraw toggle. A drag from the
   root handle keeps the root; a drag from the skin moves it there. The stroke uses the **same view-plane rule**
   (plane through the root, `_redraw_start`). A mesh lock is fitted by `redraw_handles` so that its EDITED spine lies
   within 0.25 cm; a drawn lock by `stroke_handles`.
8. **Undo**: one step per draw or redraw, including the skin it took.
9. **In a shot**: a drawn lock follows the animated scalp and moves rigidly with the head. A row shows an amber
   triangle while it stays at rest. v0.4 owns this (bones and the made mesh), not Draw.

## 2. Where it is weak

Ordered by how much each one costs the artist.

**W1. The stroke has no depth: a flat curve in the view plane through the root.** This is the biggest one, and it
follows from the geometry; I did not measure it.
- From the front, a lock from the crown drawn down to the cheek lies on a plane at the crown's depth. That plane
  passes behind the forehead, through the skull.
- From the side, the lock is a flat sagittal curve. It never wraps round the head, and a lock combed back sits on
  one plane.
- Nothing keeps points out of the skin. There is no "lift" either, so a lock cannot lie just over the scalp, which is
  where most locks spend their first third.
- The artist has to draw from a well-chosen angle and then fix the depth in Edit points, handle by handle.
- Redraw has the same rule, so redrawing a mesh lock from the front flattens it the same way.

**W2. Nothing of the lock shows while drawing.** The preview is a 1 px line. Width, taper, section and the handles the
fit will choose appear only after release and cook (0.7-1.2 s). The artist cannot judge how wide or how long the lock
will read until it exists, so Draw becomes draw, then look, then Ctrl+Z, then draw again.

**W3. Little control over the shape** (the user's note 47, still open):
- The handle count follows the hand's jitter: tolerance 0.25 cm, up to 12 handles. A shaky stroke gives a lumpy
  lock with many handles.
- There is no Smooth, no handle count for the stroke, and no Pen tool (click a handle at a time).
- There is no pressure. Taper is one number set before the stroke; the Width / Depth ramp only comes after.

**W4. No symmetry.** Bangs, sideburns and many back locks come in left / right pairs (Helen has mirrored twins,
hair_back_20 / 12 and 04 / 02). Each side is drawn by hand, and the two never match.

**W5. A new lock picks up little from its neighbours.**
- The width and depth come from the last drawn lock (2 cm the first time), not from the mesh locks around it.
  Helen's bangs are far narrower than the back.
- Curl, clump and frizz overrides of the nearest lock are not taken. Only the group's values and Exclusive / Root
  spread are.
- Tilt / twist is always "flat on the skin".
- The result is a lock that looks foreign next to the measured ones until the artist copies its settings across
  (Paste lock / Paste shape exist, but they are a separate gesture).

**W6. Drawing many locks fast.**
- Each stroke is a full write: the region split near the lock, then the cook (~1 s).
- The next stroke can start only after the cook; the state writes on release.
- Ten fill-in locks cost about 10-15 s of waiting plus the look-and-fix loop.
- Every lock takes a name and an undo step, which is good. There is no "keep drawing, update later" mode.

**W7. Smaller points:**
- **Extend**: no way to continue a lock past its tip. Redraw replaces the whole lock (Blender's Snake Hook or an
  Extend would cover it).
- **Partial redraw**: no redraw of only the part from where the stroke starts. Today a redraw always starts at the root.
- **Move lock** (note 48): nothing slides a whole lock over the skin while keeping its shape. Copy / Paste lock at the
  mouse comes close.
- **The press must hit the scalp.** With dense hair over it the ray still reaches the scalp, which is fine. But there
  is no way to start a lock at the root of an existing lock and branch off it, which would be the natural "add a lock
  here like that one".
- **Reading the result**: the result line says "Drew hair_top_07; skin from A, B". No warning when the new lock dives
  into the head (a check like grooming-check's `lock_outside` on one lock would catch W1's worst case).

## 3. How other groom tools draw guides (only what applies to a few dozen locks)

| Tool | Making a guide | Depth / skin | Shape control | Symmetry | Picks up from neighbours |
|---|---|---|---|---|---|
| Houdini Guide Groom (SOP state) | Plant, and a Draw brush that draws a guide from the skin | Brushes have a skin-collision option; draw strokes are projected (screen or planar) | Smooth, Length, Lift, Comb brushes after; tablet pressure on the brushes | Mirror option in the brushes | Plant interpolates the new guide's shape from nearby guides |
| Houdini Draw Curve SOP | Freehand or polyline | Projection onto geometry or a plane, with an offset | Resample / smooth parms | none | none |
| XGen interactive groom (Maya) | Place / Add brush | Brush collision with the mesh | Grab, Comb, Smooth, Length, Cut, Clump; pressure | X symmetry | New guides interpolate their shape from neighbours |
| Ornatrix (Edit Guides) | Plant guides, Guides From Curves | Surface collision option on brushes | Comb, Smooth, Length, Pull / Push, Twist | Symmetry plane | Planted guides take neighbours' shape |
| Yeti (groom) | Brushes, not hand-drawn guides | Collision | Comb, Sculpt, Clump, Length, Scale; pressure | Symmetry | Brushes act on many strands, nothing to inherit |
| Blender hair curves (Sculpt mode) | **Add** brush plants a curve; edit-mode **Draw** tool draws on the surface (4.1+) | Draw: "project onto surface" with an **offset**; sculpt brushes have "collision with surface" | **Snake Hook** (drag the tip, the curve follows), **Slide** (move roots over the surface, keeping shape), Comb, Smooth, Puff, Pinch, Grow / Shrink; pressure on radius / strength | X / Y / Z symmetry | **Add interpolates length, shape, radius and point count** from neighbours |

What carries over to locks:
- (a) Every tool keeps strokes and edits **outside the skin**, by projecting onto the surface with an offset, by
  collision, or both.
- (b) **Symmetry** is a toggle on the tool, not a separate command.
- (c) **New guides inherit shape and size from neighbours** by default.
- (d) **Snake Hook / Slide / Extend** are separate gestures from "draw a new one".
- (e) Pressure maps to radius or width.

The table comes from knowledge of these tools, not from a session with them. Option names may differ by version.

## 4. Proposals, best value first

Effort S = a day or less, M = a few days, L = a week or more. Every one is a v0.3.x item (drawing and shaping locks).
None needs v0.4.

### P1. Strokes over the skin, not through it (fixes W1, also for Redraw). Effort M, low-medium risk

Each stroke point is placed on the skin under the mouse, lifted by **Lift**. Where the ray misses the head (past the
silhouette, hanging hair), the stroke goes on in the plane of the last on-skin direction, and the old view-plane rule
is used only from there. After the fit, any curve point closer to the skin than its lift is pushed out along the skin
normal (`scalp.nearestPrim`, the same lookup `on_skin` already uses; about 1 ms for 12 handles).
- **Lift**: default about half the lock's thickness, so the lock lies on the skin. It can rise along the lock (0 at
  the root up to a "Lift at tip" value) so that bangs arch.
- **Mode**: Over skin (new default) / View plane (today's, for hanging locks drawn from the side). Hold Alt to switch
  for one stroke.
- **Risks**:
  - The scalp's normal sign: rays hitting the inner side.
  - Ears and neck are scalp too, so a stroke over the ear would hug it. The mode switch and "only within N cm of the
    root" may be needed.
  - Redraw of mesh locks then fits on a 3D stroke: same fit code, but redo the accept on Helen.
- **Check**: hython on Helen copies: draw a crown-to-cheek stroke from the front, side and 3/4 views. Measure the
  lock's points inside the scalp (today vs P1) and the drawn-vs-asked gap.

### P2. A live lock while drawing (fixes W2). Effort S-M, low risk

During the drag, draw the lock as it will be:
- a ribbon or tube of width x thickness with its taper, from `drawn_spine_arrays` (pure numpy, already used by the
  cook);
- a fit of the current stroke every ~50 ms (`stroke_handles` on ≤ 2000 points is a few ms);
- the handle dots and their count.

Show the same ribbon on hover before the press for a "ghost" of length 0, just the width ring as today. This is a
SimpleDrawable (the section guide and the X-ray already draw like this), so there is no cook during the drag.
The status line during the drag reads "7 handles · 23.4 cm · will take skin from hair_top_03, hair_top_04".

### P3. Smooth + handle count + Pen lock (fixes W3, the user's note 47). Smooth and count: effort S. Pen: effort M. Low risk

**Smooth** (0-1, in the strip and the HUD) filters the stroke before the fit: a Laplacian pass with the ends kept,
or a looser tolerance (0.25 to about 1.5 cm). **Handles**: Auto / 4-12. Ctrl + wheel during the drag steps it, and
P2's preview shows the result.

**Pen lock**: click the root on the skin, then click each handle. Each handle goes on P1's surface rule, or on the
view plane through the last one. Backspace removes the last handle; Enter, a double-click or a right-click ends.
Handles go exactly where clicked, with no fit. This answers note 47's "nothing easier to control".

### P4. Mirror while drawing (fixes W4). Effort M, medium risk

A Mirror X toggle on the Draw strip (and in Edit points: "Mirror lock", which makes or updates the twin):
- The stroke is reflected across the character's centre plane: x = 0 in rest scene space, or a centre the artist
  sets once.
- The root is snapped to the skin, and the twin is drawn in the same undo step.
- The twin is named after its group with the next number, and records its pair (`mirror_of`) so a later redraw or
  Edit can offer "also on the twin".
- **Risks**: an asymmetric scalp or a head not on x = 0 makes the mirrored root miss the skin. Then the line says how
  far, and nothing is drawn past `STROKE_SKIN_MAX_CM`. Pairs also need a rule for when one side is deleted.

### P5. A new lock takes after its neighbour (fixes W5). Effort S-M, low risk

A toggle "Like neighbours", default on:
- The width and depth come from the nearest lock's section at its root: a measured lock's width / thick there, a
  drawn lock's width_cm / depth_cm. Its tip shape comes from that neighbour's taper or ramp.
- Its per-lock overrides are copied (curl, clump, frizz, density... minus what P5 must not copy: name, Exclude),
  extending `NEIGHBOUR_SETTINGS` and `new_drawn_overrides`.
- The ring before the press shows that width, so the artist sees it.
- Off, the lock keeps today's "Next lock" values.
- A wheel or typed width turns the toggle off for width only.
- **Risk**: the user said the strip "follows what you set on the lock just drawn". This changes the default, so it
  must be the user's pick.

### P6. Draw many, update later (fixes W6). Effort M, medium risk

- While Draw is on, each stroke writes the lock (its undo step) but leaves the region split to an idle moment:
  `pending_split(take=True)` already exists, and the panel's "Regions are catching up" line (t169f) already says so.
- New locks show at once with their P2 ribbon. The hair regrows after a pause of about 1 s or on leaving Draw.
- **Risk**: undo of a lock whose split has not run yet, and the "skin from …" message coming later.
- Measure first: at 0.7 s a draw on Helen, this may not be worth it. Do it only if the user draws locks in batches.

### P7. Extend / Snake Hook, Move lock, partial Redraw (W7). Effort M each, low risk

- **Extend**: a drag starting at a picked lock's tip handle continues the lock, and the handles before stay.
- **Partial Redraw**: a Shift + drag that starts on the lock's spine replaces only the part after that point.
- **Move lock** (note 48): G in Edit points slides the picked locks' roots over the skin, each keeping its shape in
  its root frame (Paste shape's rule), live, one undo step. This is Blender's Slide.
- **Branch**: a press on a lock's root with Ctrl starts a new lock that copies that lock's settings (P5 for one lock).

### P8. Pressure to width (W3's taper). Effort S, low risk, low value

Use the tablet's pressure along the stroke (`ui_event.device().tabletPressure()`) to write the lock's Width ramp,
with keys at the fitted handles. A mouse gives 1, so it changes nothing. Only worth it if the user draws with a tablet.

### P9. A quick check after each draw. Effort S, low risk

After the cook, read the share of the new lock's strands inside the head (grooming-check's `lock_outside` rule on one
lock, ~tens of ms). If it is past 5 %, the result line says "drawn through the head: 18 % of its hair inside; try Over
skin or another view". This makes W1 visible today, before P1 lands.

### Suggested order

P1 + P2 together form one round, since the preview is what makes the over-skin rule trustworthy. Then P3, then P5
(the user's pick on the default), then P4. P9 is a cheap stopgap that could ship first. P6 only if timing shows the
need. P7 and P8 are on request.

## 5. Mockups (text)

### Draw strip with P1, P3, P4 and P5 (wide panel)

```
[✎ Draw lock]  Next lock  [◉ Like neighbours]  Width [1.4] cm  Depth [0.5] cm  Tip [0.0]
               Lay  [Over skin ▾]  Lift [0.3] cm → tip [1.0] cm   Smooth [■■□□]  Handles [Auto ▾]  [⇋ Mirror X]
```

Narrow (< 400 px): icons for Lay / Smooth / Handles / Mirror on line 2, with words in the tooltips (the `_Flow`
folding rule).

### Viewport during a stroke with P1 and P2 (front view, from the crown to the cheek)

```
            ___                       today: blue 1px line on the crown's plane,
         .-'   '-.  ●root             lock appears after release, inside the skull
        /    ●━━━━╲━━━●  ← handle dots (7)
       |   ╭──────────╮ ribbon 1.4 cm, tapering, lying 0.3 cm over the skin
       |   │  forehead │ ━━━●
        \  ╰──────────╯      ━━●  (off the silhouette: continues in its last plane)
         '-.______.-'           ●tip
  status: 7 handles · 23.4 cm · skin from hair_bang_03, hair_bang_04 · Mirror: twin on the right ✓
```

### Pen lock (P3)

```
click root on skin → ●            HUD:  Pen lock  ·  click: next handle  ·  Backspace: undo handle
click            →  ●──●                Enter / double-click / right-click: finish  ·  Esc: cancel
click            →  ●──●──●          (lock ribbon shown live through the clicked handles)
Enter            →  lock made (one undo step), handles exactly where clicked
```

## 6. Open questions for the user

1. P1's default: Over skin with a mode switch, or View plane kept as default with Over skin under Alt?
2. P5: should a new lock take the neighbour's size and settings by default, replacing "follows the lock just drawn"?
3. P4: is the character's centre always x = 0 at rest in our scenes (Helen, Goat)? If not, a centre has to be set
   once per groom.
4. Tablet: does the artist draw with a pen? This decides P8 and the value of pressure in P3.
