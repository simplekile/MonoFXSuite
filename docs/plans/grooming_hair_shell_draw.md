# MONO Grooming v0.3.x: Draw on hair shells (spec, 2026-12-12)

This file is the design only: no feature code, no HDA build. It belongs to v0.3.x, which covers drawing and shaping
locks.

The design is the user's decisions of 2026-12-12, given through lead 105 (t183 / t184):
- **Cap shell**: a crown click plus a height profile of 3-4 keys from the crown. Its layers are scaled by the
  profile. It can also take a part stroke.
- **Sheet shell**, for long hair and bangs: drag across, then drag down. The artist bends it by hand with 3-4
  draggable points and spreads the fan with the bottom corners. Several sheets can come from one line.
- **No body input.**
- **+ / -** offset the picked shell.
- **Shells are saved per character** and listed in the panel. Strokes land on the picked shell; roots stay on the
  scalp.
- **Waves, curls and flicks are lock settings**, not part of the shell.

The evidence is the t183 / t184 hython spikes on a Helen copy. The reports and pictures are in the sandbox:
`tests/t183_helen_shell/`, `tests/t184_helen_shell_v2/`, and the notes `t183_helen_shell.md` and
`t184_helen_shell_v2.md`. The mockups are in `tests/t185_shell_mockups/`.

This design replaces P1 ("strokes over the skin") of the Draw review `t181_draw_review.md`. That review's P2 (live
lock) and P3 (Smooth, handle count, Pen lock) fold in here (section 7).

## Tasks

| Việc | Nội dung | Xong khi | Trạng thái |
|---|---|---|---|
| D0 Spec + mockups | This file, open points (section 10), 3 mockups | the user picks a mockup and answers section 10 | ✅ 5eef79a |
| D1 Shell model | `model.Shell` (cap / sheet), schema 16, migrate, pure-numpy `shells.py` (cap mesh, sheet loft, bend curve, coordinates, hit), pytest | pytest pass; t184 numbers reproduced from stored shells | ◐ 124 |
| D2 Make a cap | Shell tool: crown click, profile keys (drag on the skin), part stroke; panel list row; one undo step each | Helen cap rebuilt in hython from clicks: t184 cap numbers; panel grabs | ○ |
| D3 Make a sheet | Line across, drag down, corners, 4 bend handles, more sheets from one line | Helen back sheets from clicks: back p95 within 1 mm of t184 | ○ |
| D4 Draw on a shell | Stroke lands on the picked shell, + / -, root ramp, past the edge, live ribbon (P2), Smooth / Handles (P3) | accept: strokes on cap and sheet, points inside the head 0, drawn vs asked gap | ○ |
| D5 Locks follow | Shell binding per handle, edit a shell -> bound locks follow, Detach, Redraw rebinds | accept: move a corner, bound locks move by the same, unbound ones do not | ○ |
| D6 Open points | Shift + drag bend handles in 3D, Bend axis "outward" + preset "Flick out" (section 10) | per item | ○ |
| D7 GUI check | Secondary monitor, the user's OK: keys, drag, list, look | report with grabs | ○ |

## 1. The artist's tasks

1. **Block the hair's volume** before drawing: a cap over the scalp, a sheet for the bangs, and one or two sheets for
   long hair. This takes about 25 gestures on Helen (t184), fewer with presets.
2. **Draw locks onto a shell**, layer by layer: under-layer first, then + to go up and draw the top layer.
3. **Fix a shell after drawing**, for example "the back is too flat". The locks drawn on it follow.
4. **Find out which shell a lock lies on**, and move it to another or off any shell.

## 2. Making a cap

The steps:
1. Shell tool › **Cap** (a Tool bar cell in Draw's group; the radial menu has the same entry).
2. **Click the crown** on the scalp. This is the point the hair radiates from, Helen (0, 1.722, 0.055).
3. **Profile keys.** Three or four rings show on the skin around the crown, at 0 / 6 / 12 / 18 cm by default (the
   distances follow the scalp's size: 1/4, 1/2 and 3/4 of the crown-to-hairline distance). Each ring is drawn with
   the cap's surface at that height. A **vertical drag on a ring** sets its height. The HUD reads "12 cm from the
   crown · 15 mm". Shift + drag on a ring moves its distance. Click on the skin between rings to add a key (4 at
   most); Del on a hovered ring removes it (3 at least).
4. **Part (optional).** Press P, then drag along the scalp. The part pinches every layer toward the skin along the
   stroke, with **Width** and **Depth** (the default is 70 %, the t183 `part` rule). **Fade by layer** reaches 0 at
   a layer the artist sets: the t182 spike showed that a groove does not fill in on its own.
5. **Enter** or a click on the strip's Done ends the cap. Each step (the crown, each key drag, the part) is one undo
   step.

What the viewport shows:
- the cap at its current layer, 20 % fill with a brighter rim at the hairline cut;
- the crown as a star;
- the key rings, with a dot where the drag handle is;
- the part as a line on the skin.

Helen's keys by eye were 23 / 18 / 15 / 41 mm. Four keys give the same fit as t183's five (base p95 31.2 against
31.3, bangs 9.7 against 9.1).

The layer coordinate on a cap is the **fraction of the profile**: layer = height over the skin / profile height
there. "Layer 1" is the profile itself. A + / - step is 1/4 of the profile (section 6).

## 3. Making a sheet

The steps:
1. Shell tool › **Sheet**.
2. **Drag across** on the scalp: the nape for long hair, the front hairline for bangs. The stroke is fitted with
   three points (left, middle, right) **on** the curve: what the artist clicked is where the curve goes. t183's
   Bezier controls missed it.
3. **Drag down** from the line's middle to the length. This places the bottom middle. A flat sheet appears, with
   its two bottom corners set to the line's width at that length.
4. **Corners**: drag each bottom corner out to spread the fan, toward where the outer locks end. On Helen they went
   to the tips of hair_back_05 / 19 (outer) and 08 / 16 (inner).
5. **Bend handles**: 4 dots down the sheet's middle at 20 / 40 / 60 / 80 % of its length (3 for a sheet under
   15 cm, such as bangs). A drag pushes the sheet along its own normal at that point. A smooth curve (a natural cubic
   spline) runs through the handles, 0 at the root line and 0 at the tips, so the line and the bottom stay where they
   were put. The HUD reads "40 % · in 6.0 cm". The pick between normal-only and 3D handles is open point (c).
6. **Another sheet from the same line**: with the sheet picked, Ctrl + drag down from its line makes a second sheet
   that shares the line. Its own length, corners and bend follow. Helen needs two: one at the back centre, one
   wrapping the sides (open point (a)).
7. Each drag is one undo step. A sheet is done when the artist leaves the Shell tool or picks another.

What the viewport shows:
- the sheet at its current layer, 20 % fill with a rim on its sides and tip;
- the line as a solid curve on the scalp;
- the corners and length point as diamonds, the bend handles as dots;
- a thin "spine" curve down the middle through the handles, so the bend reads from the side.

Evidence (t184, Helen, two back sheets, handles placed by a fit rounded to 5 mm):

| | t183 (one bulge slider) | t184 (corners + 4 handles) |
|---|---|---|
| Back locks p50 / p95 / max, mm | 21.5 / 45.3 / 52.3 | 5.3 / 13.8 / 18.0 |
| Back, 40-80 % of length | 24.7 / 46.1 | 4.4 / 18.9 |
| Card points within 5 / 10 / 20 mm | 21 / 37 / 60 % | 33 / 53 / 75 % |

The corners alone give 32.6 / 52.9: the bend handles do the work. Handles off by ±2 cm give p95 19 mm; off by
±3 cm, 27 mm. So the bend must read clearly from a side view, which is why the spine curve and a live side readout
are drawn.

## 4. The panel

**Shells** is a section of the panel under the Tool bar, above the lock tree. It is one row per shell:
- the eye (show in the viewport: view state);
- the kind icon (cap / sheet);
- the name;
- a count of the locks bound to it ("14 locks");
- the current layer for that shell ("+2 · 18 mm").

A click picks the shell; strokes land on the picked shell. The row menu has Rename (F2), Duplicate, Mirror X,
Delete, Select its locks, Edit. Delete asks once beside the row and keeps the locks where they are, unbound. A
sheet made from another's line is indented under it.

The Draw strip gains:
- **On**: Shell (default) / Skin / View plane;
- **− Layer +**, with the readout "+2 · 18 mm here";
- **Show shells** (view state).

It keeps Width / Depth / Tip, Smooth and Handles (P3). At 400 px the strip takes two lines, the `_Flow` rule.

The **Properties** of a picked shell:
- cap: crown, keys (distance and height), part (width, depth, fade by layer);
- sheet: points as numbers, bend handles in cm, Join to cap (open point (b));
- both: the Mirror X twin.

Typed values are one undo step each. The three mockups in `t185_shell_mockups/` show this section, the strip and the
viewport while making a cap, making a sheet and drawing (section 11).

## 5. Data

- **Where shells live**: `groom_data.shells` (schema 16), a list of `model.Shell`. They are saved with the hip,
  undoable like every `groom_data` write, and per character (per groom node). `shell_id_high` hands out ids.
- **Cap**: `{id, name, kind: "cap", crown: [x, y, z] (rest), keys: [[r_cm, h_mm], ...] (3-4), part: null | {points:
  [[x, y, z], ...], width_cm, depth, fade_layer}, mirror_of: null}`.
- **Sheet**: `{id, name, kind: "sheet", line: [[x, y, z] x3] | {"of": <shell id>}, bottom: [[x, y, z] x3] (left
  corner, middle, right corner), bend: [[t, push_cm] or [t, [n, a, l]] x3-4], join_cap: null | <cap id>, mirror_of:
  null}`. Points are in rest space.
- **Not saved** (view and tool state, kept in the Draw state's record and the viewer prefs, never undoable):
  - the picked shell;
  - each shell's current layer;
  - Show shells and the eyes.
- **The meshes** are never stored. `shells.py` builds them from the record when needed: the cap is the rest scalp
  pushed out by the profile; the sheet is a loft of about 64 × 64. They are cached by the record's hash.
- **The HDA does not read shells.** Hair grows from the locks' spines as today, so shells cost nothing at cook and a
  scene without the tool's Python still cooks.
- **A lock's binding** (on drawn locks, and mesh locks redrawn on a shell): `lock.shell = {id, coords: [[a, b, h]
  per handle]}`.
  - On a cap: a = scalp prim, b = its uv, h = the layer fraction.
  - On a sheet: a = s across, b = t down, h = push in mm along its normal.
  - The handles stay stored in the root frame as today (`Lock.spine`). The binding is how to rebuild them when the
    shell changes.
- **Undo**: one step per gesture ("Add cap", "Move crown", "Profile key 12 cm", "Sheet corner", "Bend 40 %",
  "Draw lock"). An edit of a shell that moves bound locks is the same one step, and the locks recook as an Edit
  points move does today.
- **Migrate**: schema 15 -> 16 adds `shells: []` and changes nothing else. A file written with 16 and opened by a
  build without it is refused, as the schema rule says today.

## 6. How a stroke lands

- **On the picked shell**, at its current layer:
  - **Cap**: the ray hits the cap mesh at that layer. The layer is the profile × the fraction, plus the part's
    pinch.
  - **Sheet**: the ray hits the sheet pushed along its normal by the layer.
  - Ray hits go through `hou.Geometry.intersect` on the cached mesh, as Draw does on the scalp today.
- **+ / -** (the state's `=`, `Shift+=` and `-`, which do nothing in Draw today: t181) step the picked shell's layer.
  - Cap: 1/4 of the profile a step, from 0 (the skin) to 6/4.
  - Sheet: 5 mm a step, from −3 cm to +5 cm.
  - The readout says both the step and what it means here: "+2 · 18 mm" on a sheet, "¾ · 14 mm here" on a cap, from
    the profile under the cursor.
- **The root** goes on the scalp inside its root oval, as today. On a cap it is the scalp under the stroke's first
  point. On a sheet it is the nearest scalp point to the stroke's first point, which lies near the sheet's line.
- **The root ramp** rises from the skin to the shell over **Rise** = max(2 cm, 1.5 × the shell's height there), as
  a smoothstep along the skin normal. This is the reverse of today's `DRAWN_ROOT_FADE`. After the rise the stroke is
  used as drawn. Rise is a strip value under Advanced; the default is the rule above.
- **Past the edge** (the cap's hairline cut, or a sheet's side or tip): the stroke goes on in the plane through its
  last point on the shell and its last direction. That part is drawn dashed, and the HUD says "past the sheet". If
  the ray hits another shown shell further on, the stroke goes onto it. This is how a base lock can run from the cap
  onto the back sheet; open point (b) decides whether that hop is the whole answer.
- **On: Skin** is layer 0 of the cap with no part. **On: View plane** is today's rule.
- **J** over a lock takes its shell and layer (an eyedropper); **J** over a shell picks it (section 10 (a)). No
  click: Alt is Houdini's camera.

## 7. Folding in t181's P2 and P3

- **P2, the live lock**, is part of D4, not after it.
  - While dragging, the lock is drawn as a ribbon of its width, depth and taper.
  - It is refit every 50 ms by `stroke_handles` on the shell points (a few ms), with its handle dots.
  - Without it, the artist sees a line hug something they cannot read.
  - The status line reads "7 handles · 23.4 cm · on Back centre +2 · skin from hair_back_03".
- **P3**:
  - **Smooth** (0-1) and **Handles** (Auto / 4-12) stay in the strip. The shell removes jitter in depth; Smooth
    takes the hand's sideways jitter.
  - **Pen lock**: click handles one at a time, each on the shell.
- **P4 (Mirror X)** works on shells as they are: a Mirror X twin of a shell (`mirror_of`) and a drawn twin land the
  same.
- **P5-P9** are unchanged by this design.

## 8. Editing a shell after locks were drawn on it

**The locks follow by default** (decided by the user, 2026-12-12). On every shell edit:
1. Each bound lock's handles are rebuilt from its binding (section 5) on the new shell.
2. The handles are written into `Lock.spine` in the same undo step.
3. The locks recook.

The root stays where it is on the scalp, and the root ramp is recomputed.

| Option | Effect | Pick |
|---|---|---|
| **Follow** | Shell edits move their locks. **Detach from shell** (lock row menu) keeps a lock where it is. | **Recommended**: the point of fixing "the back is too flat" is that the hair moves |
| Ask | A line beside the edit: "14 locks lie on Back centre · Move them / Leave them" | slower; every edit asks |
| Never | Shells only guide new strokes | simplest, but a shell fix means redrawing |

- **Edit points on a bound lock** keeps it bound. The moved handle's coordinates are read again from its new place,
  so a later shell edit keeps the artist's offset.
- **Redraw** binds the lock to the shell it is redrawn on.
- **Paste shape** and **Duplicate** copy the binding.
- **A lock bound to a deleted shell** is unbound, and stays where it is.

## 9. Performance (numpy probes, t184 sandbox; Houdini adds the intersect)

| Step | Measured | Target |
|---|---|---|
| Sheet loft + bend at 64 × 64 (what is drawn and hit) | 1.1 ms | ≤ 5 ms, so a corner or handle drag redraws live |
| Sheet at 160 × 160 | 8.2 ms | only for fitting or tests |
| A point's coordinates on a sheet (980 points, KD tree) | 0.9 ms | ≤ 2 ms per mouse move |
| Cap heights over the scalp's 1,566 points | 0.7 ms | a layer step or key drag ≤ 20 ms, mesh rebuild included |
| The t182 SDF form (not used now) | 600 ms | — |
| `stroke_handles` on ≤ 2,000 points | a few ms (t181) | the live ribbon refits every 50 ms |
| Locks follow a shell edit | not measured | ≤ 0.2 s for 20 locks before the cook. The cook is the usual Edit points recook of those locks |
| Draw a lock (write + split + cook) | 0.7 s hython on Helen (t169) | unchanged |

- Nothing loops with the mouse still (the t172c rule).
- Shell meshes build on the main thread: they are small, and hou is main-thread only.

## 10. Open points: options, recommendation first

**Decided (the user, 2026-12-12, in session 124):**
- Mockup **A**: a shell list above the lock tree, and − Layer + in the Draw strip.
- (b) **No join between the cap and a sheet.** A stroke past the cap's edge goes on in its last direction (section
  6); the base locks' ends that lift 4-7 cm at the nape are drawn, not carried by a shell. "Join to cap" (option 1
  below) is turned down; the hop of option 2 stays only as section 6 has it.
- Layer: **+ / − and a height readout**, no layer numbers.
- Look: **the picked shell at 20 % with a rim, the others at 8 %**.
- (a) **Not Alt + click**: Alt drives Houdini's camera. Number keys are taken too (Houdini 22's
  `HotkeyDefaultBindings.json`: 1 objects, 2-5 point / edge / prim / vertex selection, 9 groups, 6-9 saved views,
  Ctrl+1-4 viewport layouts). Decided (the user, 2026-12-12): the panel's Shells list is the main way; in the viewport
  **J** with the cursor over a shell picks it, J again at the same spot picks the next shell under the cursor, J over
  a lock picks that lock's shell and layer. J is bound only in Houdini's first-person view state, so it is free while
  the grooming state runs, as L / B / U are today. A press, not a
  held key + click: a click in Draw starts a stroke. To be checked in the GUI (D7).
- + / − changes only the layer new strokes go on; drawn locks never move with it. Whether drawn locks follow a
  **shell edit** (corner, bend handle, profile key): **they follow**, Detach on the lock's row menu (section 8).
- (c) **Bend handles: a plain drag along the sheet's normal, Shift + drag free in 3D.**
- (d) **The Bend effect gets an axis "outward" and a preset "Flick out"** (start 0.8, about 30°).
- So every open point is decided; D6 builds (c) and (d).


**(a) Naming and picking sheets where two meet.** On Helen the "inner" sheet carried 14 of 20 locks, the centre ones
included, as a U around the sides; the "outer" one was a flat band at the back centre. Both start at the same nape
line.
1. **Names by place, picked in the list; the picked one wins under the cursor** (recommended).
   - New sheets are named from where their middle lies in the head frame and how they wrap: "Back centre", "Back
     sides", "Bangs", "Left side". The artist can rename.
   - Strokes land on the picked sheet even where the other is in front of it. The other is drawn at 8 % so the
     artist sees the crossing.
   - J with the cursor over a shell picks it; J again at the same spot cycles through the shells under the cursor
     (see "Decided" above).
2. Whatever sheet the ray hits first: no picking, but the stroke jumps between sheets where they cross near the nape.
3. Names "Inner / Outer" by order: matches the user's words, but t184 shows they are not what the sheets turn out to
   be.

**(b) The cap-to-sheet step at the nape.** The base locks' ends come down to the nape and lift 4-7 cm off the scalp
there (y ≈ 1.56, z ≈ −0.08). Their last 20 % is 26 / 45 mm off any layer.
1. **Join to cap** on a sheet (was recommended; turned down by the user).
   - The sheet's line sits on the cap's outer layer, not on the scalp.
   - The cap's profile blends into the sheet over a **Join** band, 4 cm above the line by default.
   - A stroke crosses from the cap onto the sheet with no edge.
   - It needs one probe on Helen: base locks' last 20 % within 15 mm of the joined surface.
2. The hop of section 6 only: the stroke leaves the cap at its edge and lands on the sheet if the ray hits it. No new
   data, but the step stays in the shells, so a lock drawn across has a kink there.
3. A fifth profile key "at the nape" that lifts the cap there. Simple, but it lifts the whole ring at that distance,
   the sides too.

**(c) Bend handles: normal only, or dragged in 3D.**
1. **Normal by default, Shift + drag free** (recommended).
   - A plain drag moves along the sheet's normal: one axis, which reads in any view, and t184's result came from it.
   - Shift + drag moves in the view plane, stored as (normal, across, along) in the sheet's frame. This covers the
     inner locks that widen at mid length and come back in (09 / 10).
2. Normal only. Simplest; the sideways bulge comes only from the corners.
3. Always 3D. A drag from the front then pushes sideways when the artist meant out, which is easy to get wrong from
   one view.

**(d) The large side flick** (hair_back_07 / 17, 08 / 16: tips 5 cm off the sheet over the last 20 %).
1. **The existing Bend effect with a new axis "outward"** (away from the character's centre plane), plus a preset
   "Flick out" (recommended).
   - The preset is start 0.8, angle 30°. Over a 10 cm end it gives about 5 cm.
   - The Bend axes today are `down`, `lock_width`, `lock_thick` and `random`. `lock_width` flips sign on a mirrored
     twin, which "outward" does not. Effort S.
2. Bend with `lock_width` as it is. No code; the artist sets the sign per side.
3. A new "Flick" effect (a direction, a start and a curve). More control, but it overlaps Bend.

**Per-lock layer number, or + / − height only.**
1. **+ / − and a height readout; no layer numbers stored or shown** (recommended).
   - The lock stores its h in the binding.
   - The strip shows "+2 · 18 mm"; the lock's Properties show "On Back centre · 18 mm".
   - On a cap the readout is the fraction and its mm under the cursor, since mm changes across the head.
2. Named layers ("Layer 3") stored per lock: easy to say, but on a scaled cap a layer is not a height, and on a sheet
   it is just mm / 5.

**How the shell shows while drawing.**
1. **The picked shell at its layer, 20 % fill with a rim; the others at 8 %; the layer under at 8 %, dashed**
   (recommended). The live ribbon sits on it.
2. The picked shell as a wire grid only: reads the shape best from the side, but is busy over the hair.
3. Only a patch around the cursor (a disc of about 6 cm): the least clutter, but the bend of a sheet cannot be read.

## 11. Mockups (`E:/01 Dev/sandbox/claude/grooming/tests/t185_shell_mockups/`)

The files:
- `index.html`, readable on a phone;
- `out/mockups.png`, all 9 frames on one sheet;
- `out/frames/<A|B|C>_<cap|sheet|draw|narrow>.png`.

Each frame is the panel docked at 400 px plus the viewport, for making a cap, making a sheet and drawing on a shell,
and the panel alone at 400 px. The viewport pictures use Helen's real geometry from t184:
- the cap: a section at x = 0, with t184's profile keys;
- the two back sheets: a 3/4 back view, with t184's corners and bend handles;
- a drawn lock: hair_back_05's spine.

The three options:
- **A · Shells list above the tree, Draw strip with − Layer +** (recommended).
  - The list is always visible: the eye, the kind, the name, the lock count and the layer.
  - The layer lives in the strip.
  - Viewport: the picked shell at 20 % with a rim, the others at 8 %.
- **B · Shell picker in the strip.**
  - There is no list section: the shell is a dropdown in the Draw strip, and its values are edited in Properties.
  - It takes the least panel space, but shells are only seen while Draw or Shell is on, and which locks lie on which
    shell is not shown.
  - Viewport: the picked shell as a wire grid.
- **C · Shells as parent rows in the lock tree.**
  - Each shell is a parent row with its bound locks under it, the group as a second column, and "No shell" as the
    last bucket.
  - It shows the binding at once, but replaces the group tree the artist sets settings on.
  - Viewport: only a patch of the shell around the cursor.

The viewport looks (fill / wire / patch) can be picked apart from the panel layout (section 10, "How the shell shows
while drawing").

## 12. Tests and accept checks

- **pytest** (`tests/test_grooming_shells.py`):
  - `shells.py` cap and sheet maths: the bend curve is 0 at both ends; the points are on the curve; coordinates
    round-trip, hit, then coordinates again, within 0.1 mm;
  - schema 15 -> 16;
  - a binding rebuilds the same handles when nothing changed;
  - Mirror X.
- **hython accept** (`tests/houdini/grooming/accept_shells.py`, `--only` steps, Helen copy):
  - `cap`: clicks from t184 give its cap numbers ±0.5 mm;
  - `sheet`: two back sheets from clicks, back p95 ≤ 15 mm;
  - `draw_cap` / `draw_sheet`: scripted strokes, no points inside the head, root on the scalp, root ramp monotonic;
  - `follow`: move a corner 3 cm, bound locks move 3 cm at the tip and 0 at the root, unbound ones do not move;
  - `undo`: each gesture is one step;
  - `byteq`: a scene without shells keeps its output byte for byte.
- **GUI** (secondary monitor, only with the user's OK):
  - the keys (`=`, `Shift+=`, `-` in Draw), the drags, J to pick a shell;
  - the list;
  - the look at 400 / 760 / 1100 px;
  - grabs from `grab_offscreen.py` and the contrast check (dcc-panel-design).

## 13. Waves

| Wave | Content | Effort |
|---|---|---|
| W1 | D1 model + `shells.py` + pytest | M |
| W2 | D2 cap tool + list section + Properties | M |
| W3 | D3 sheet tool (line, length, corners, handles, more from one line) | M-L |
| W4 | D4 draw on shells + P2 ribbon + P3 Smooth / Handles | M |
| W5 | D5 locks follow, Detach, Redraw binds | M |
| W6 | D6: Join to cap (probe first), Shift-drag 3D handles, Bend "outward" + Flick preset | S each |
| W7 | D7 GUI check, notes in `tools/fx/grooming/CLAUDE.md` | S |

W1 to W4 are the first usable round: making shells and drawing on them. W5 follows at once, since without it a shell
fix means redrawing.
