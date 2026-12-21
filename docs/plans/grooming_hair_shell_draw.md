# MONO Grooming v0.3.x: Draw on hair shells, one loft shell (spec, rewritten 2026-12-12)

This file is the design only: no feature code, no HDA build. It belongs to v0.3.x, which covers drawing and shaping
locks.

**What changed on 2026-12-12 (the user, after trying the D2 cap):** the cap and the sheet become ONE kind of shell, a
**loft**: sections (rings or rows) of points, lofted into a smooth surface. Every point moves freely, so the hair can be
fuller at the front, flat at the nape, uneven left and right, a bun or a quiff. The D2 cap was an offset of the scalp
(keys = distance from the crown and a height), so it had one height all round a ring and carried the scalp mesh's
faults: Helen's IN_SCALP has ~1,100 sliver triangles, and PR #125 had to blur its normals over 1.5 cm. The loft does
not read the scalp for its shape.

The user's decisions, all still in force:
- **One loft shell** for the cap, the sheets and the bangs. One data model and one set of gestures (sections 2-5).
- **Quick start stays.** A crown click makes a first loft from the scalp: an apex and 4 rings of 10 points, as the D2
  cap gave. After that the shape is the artist's (section 3).
- **The scalp is a guard and the place for roots**: the surface never goes under the scalp + a few mm, and lock roots
  stay on the scalp (section 2).
- **Mirror X on / off** per shell: moving a point moves its twin. On by default for a crown-made cap, off for a side
  part or an uneven style (section 5).
- **Gestures for a 2D mouse**: a point drags under the cursor on the view plane; Shift + drag pushes it along its
  surface normal (section 4; swapped by the user, 2026-12-12).
- **No body input.** Shells are saved per character (per groom node) and listed in the panel. Strokes land on the
  picked shell; roots stay on the scalp. **+ / −** step the layer of the picked shell.
- **Waves, curls and flicks are lock settings**, not part of the shell.
- From the first round (2026-12-12, session 124 and lead 105), still in force: the Shells list above the lock tree
  (mockup A of t185), + / − with a height readout and no layer numbers, the picked shell at 20 % with a rim and the
  others at 8 %, no join between shells (a stroke past an edge goes on in its last direction), **J** picks a shell,
  locks follow a shell edit with Detach on the lock's menu, the Bend effect gets an axis "outward" and a preset
  "Flick out".

The evidence:
- t183 / t184 (hython spikes on a Helen copy): `tests/t183_helen_shell/`, `tests/t184_helen_shell_v2/`, notes
  `t183_helen_shell.md`, `t184_helen_shell_v2.md`.
- **t188** (numpy probe, the loft on the same Helen data): `tests/t188_loft_shell/` (`loft.py`, `probe.py`,
  `fit_back.py`, `bang_by_eye.py`; numbers in `out/*.json`), mockups in `tests/t188_loft_shell/mock/`. Section 12.
- All paths are under `E:/01 Dev/sandbox/claude/grooming/`.

This design replaces P1 ("strokes over the skin") of the Draw review `t181_draw_review.md`. That review's P2 (live
lock) and P3 (Smooth, handle count, Pen lock) fold in here (section 9).

## Tasks

The D rows are the first round; their status cells are the lead's. The L rows are the loft rounds.

| Việc | Nội dung | Xong khi | Trạng thái |
|---|---|---|---|
| D0 Spec + mockups | First spec: cap + sheet, 3 mockups (t185) | the user picks a mockup and answers section 10 | ✅ 5eef79a |
| D1 Shell model | `model.Shell` (cap / sheet), schema 16, migrate, pure-numpy `shells.py`, pytest | pytest pass; t184 numbers reproduced from stored shells | ✅ b6ca0ce |
| D2 Make a cap | Cap tool: crown click, profile keys, part stroke; panel list row (+ fixes 51e640c). Its crown click, part stroke and panel row carry into L2 | Helen cap rebuilt in hython from clicks: t184 cap numbers; panel grabs | ✅ e55d163, fixes 51e640c |
| D3 Make a sheet | **Stopped 2026-12-12**: a sheet is now a loft (L2). Done before the stop as draft PR #126 (back p95 13.72 from gestures); its drags, out direction and skin snap carry over (section 3) | — | ⏸ PR #126 draft (reference; L2 replaces it) |
| D4 Draw on a shell | Stroke lands on the picked shell, + / −, root ramp, past the edge, live ribbon (P2), Smooth / Handles (P3). PR #127 (124), shell-kind agnostic; the loft keeps its interface (section 7) | accept: strokes on a shell, points inside the head 0, drawn vs asked gap | ✅ ede1d63, fix e9c6025 |
| D8 Pen lock | P3's Pen, the user's pick A of three mockups (2026-12-12): O (P until the GUI check: Houdini's parameter pane) or the toolbar's Pen in Draw, on the picked shell or, with none, on the view plane (the user, 2026-12-12); a click a handle (the first the root, D4's root rule), drag one to move it, Ctrl + click / Backspace remove, - / + between clicks, Enter / double-click finish, Esc cancels; the lock keeps exactly the clicked handles; Mirror X twin in the same undo step | hython drives every gesture, one undo step a lock; hair_bang_11 by 6-8 clicks on Cap 1 under 3 cm, 0 under the scalp | ✅ bf5f9ca5 (PR #137) |
| D5 Locks follow | Shell binding per handle, edit a shell -> bound locks follow, Detach, Redraw rebinds; on a loft: section 10 | accept: move a point 3 cm, bound locks near it move, unbound ones do not | ○ |
| D6 Open points | Bend axis "outward" + preset "Flick out". (Shift + drag in 3D is part of L2 now) | per item | ○ |
| D7 GUI check | Secondary monitor, the user's OK: keys, drags, list, look | report with grabs | ○ |
| L0 Loft spec + mockups | This rewrite, t188 probe, 3 mockups (t188); the user picked A and every recommendation (section 13) | the user picks a mockup and answers section 13 | ✅ 7832b49 (PR #128) |
| L1 Loft model | `model.Shell` kind `loft`, schema 17, migrate 16 caps / sheets, `shells.LoftMesh` (loft, guard, coordinates, hit), `mesh()` returns it, pytest | pytest pass; t184's sheets and D2's cap rebuilt as lofts within section 12's numbers | ○ |
| L2 Loft tool | Quick cap (crown click; a smooth dome with round plane-cut rings since 2026-12-12), quick sheet (line + drag down), point / line drags (follow the cursor; Shift pushes along the normal, 2026-12-12), add / remove ring / point, Mirror X, part stroke, guard, readouts; panel row + Properties; replaces the Cap tool mode | hython drives every gesture; one undo step each; panel grabs at 400 / 760 / 1100 | ○ |
| L3 Helen from clicks | Accept: t184's cap + back sheets as lofts from clicks; hair_bang_11 on a cap with its bang pulled (section 12) | back p95 ≤ 14.5 mm, cap within t184 + 0.5 mm, hair_bang_11 0 % past the shell | ✅ 6eb47aec (PR #140) |

## 1. The artist's tasks

1. **Block the hair's volume** before drawing: one shell over the head (with the bangs pulled out of its front ring),
   one or two shells for long hair. About 15-25 gestures on Helen (section 12).
2. **Shape it freely**: fuller at the front, flat at the nape, a side bigger than the other, a bun, a quiff.
3. **Draw locks onto a shell**, layer by layer: under-layer first, then + to go up and draw the top layer.
4. **Fix a shell after drawing**, for example "the back is too flat". The locks drawn on it follow.
5. **Find out which shell a lock lies on**, and move it to another or off any shell.

## 2. The loft shell

A shell is a grid of points: **K sections of M points each**. Every section has the same number of points, so the
points also form M **columns** across the sections. This is the usual loft / NURBS control grid; it keeps add and
remove simple (section 4).
- **Closed** loft: each section is a ring (a cap, a bun). It may start at an **apex**, one point the first ring closes
  on (the crown).
- **Open** loft: each section is a row across (a sheet, a fringe).

The surface **passes through every point** (an interpolating loft): what the artist placed is where the surface goes.
t183's Bezier controls, which the surface misses, were the reason for t184's "points ON the curve" rule.
- Across a section: a Catmull-Rom curve, periodic on a ring. The end tangents of an open row are taken so that a row
  of points on a parabola stays on it.
- Along the sections: a natural cubic spline through them, by section index (uniform). Chord length and plain end
  tangents were tried first: about 1 mm worse p95 on t184's back.
- Normals point away from the head's centre (as today).
- Built at 96 around × 48 along for a closed loft, 64 × 64 for an open one: about 1.2 ms in numpy (t188).

**The scalp is a guard, not the shape.** The loft reads the scalp in only two places:
1. the quick start (section 3) places the first points on the scalp and lifts them;
2. the **guard**: no point of the surface lies under the scalp + `shells.GUARD_MM` (2 mm). It is ONE constant shared
   with D4's stroke guard (`shell_draw.GUARD_MM` today, 2 mm; it moves to `shells` and D4 imports it). A dragged point
   stops at the guard, and the readout says "at the scalp". After each gesture, grid points under the guard are pushed out
   along the scalp's blurred normal. The guard acts only where the surface lies over the scalp (its nearest scalp
   point is not on the scalp's border); bangs over the forehead and sheets down the back are not guarded.

Lock roots stay on the scalp, as today (section 8).

**What is left of the cap / sheet split:** a label, `start` (`cap` or `sheet`), set by the quick start. It gives the
list icon, the default name and the default point counts. It changes nothing in the maths, the gestures or the
binding: a "cap" may get an open bang pulled out of its front ring, and a "sheet" may be closed into a tube. The real
difference is `closed`, which the artist never sets by hand; it comes from the quick start. There are no presets
beyond the two quick starts (open point (d)).

**The part** (D2) stays, on any shell: a stroke on the scalp that pinches the surface toward the scalp along it, with
Width, Depth and Fade. Fade is now a height in mm: the pinch is gone at that layer. The pinch is applied after the
loft and after Mirror X, so a side part on a symmetric cap is fine.

## 3. Quick starts

**Cap (closed).** Shell tool, then **click the crown** on the scalp. In one undo step ("Add cap"):
- the apex goes over the crown;
- 4 rings of 10 points, in the directions of the scalp at 1/4, 1/2, 3/4 and 4/4 of each direction's crown-to-hairline
  distance, so the last ring is the hairline;
- **a smooth dome** (the user, 2026-12-12: "cap vẫn theo form đầu à?"; until then each point was the scalp lifted by
  D2's default profile, 22 / 18 / 15 / 20 mm): an ellipsoid with its axes along x / y / z fitted to the scalp's points
  (`shells.dome_fit`, its centre on x = 0 for a scalp about x = 0), every radius grown by the least amount that leaves
  95 % of the scalp at least 15 mm under it (`DOME_COVER`, `DOME_HEIGHT_MM`); each point is where the ray from the
  ellipsoid's centre through its spot on the scalp meets the dome (`shells.dome_cap_sections`). The scalp is only the
  guard and the roots after that. On Helen (t193, t184's crown): every point 3.6-42.6 mm over the scalp (median 22),
  none at the guard; t184's measure base / bangs p95 34.4 / 10.2 mm against 34.9 / 9.4 for the lifted scalp (base
  0.5 mm better, bangs 0.8 mm worse); a starting shape, which the user picked knowing it. Seeded D2 caps (migrated)
  keep their lifted-scalp shape;
- **each ring a round, tilted plane cut of the dome** (the user, 2026-12-12, after a screenshot of wavy loft lines:
  rings through those points copied the hairline's wobble, 11-13 % out of plane on Helen, gaps 4-8 cm): the plane
  fitted to the ring's points on the dome (least squares; its normal in the y-z plane when the dome lies about x = 0)
  cuts the ellipsoid in an ellipse and the ring's 10 points go evenly round it by arc length, column 0 at the back
  (`shells._dome_ring`). The tilt stays: low at the nape, high at the forehead. On Helen (t194): every ring flat
  (1e-15), gaps within 2-3 %, twins exact; base / bangs p95 33.4 / 9.8 mm (t184 31.2 / 9.7). The last ring is no longer
  the hairline itself: its nape point lies past the hairline (19 mm from the scalp's edge, no guard there by its rule);
- the columns are spread evenly around the crown, starting at the back, so they pair across x = 0;
- Mirror X is on when the crown is within 1 cm of x = 0, off otherwise.

From there the points are the artist's. Nothing remembers the profile.

**Sheet (open).** Shell tool, then **drag across** on the scalp (the nape, the front hairline), then **drag down** to
the length. In two undo steps: the line becomes the first section (5 points ON the stroke), the drag down sets the
last section (the line's shape moved to the length point), and 4 sections between them are spread evenly, flat: 6
sections × 5 points. Mirror X is on when the line's middle is within 1 cm of x = 0. For a short sheet (under 15 cm, a
fringe) the default is 4 sections.

**New sheet from a section**: with a shell picked, Ctrl + drag down from one of its sections makes a new open shell
whose first section copies that one. Helen's two back sheets start from one nape line this way. The two shells are
apart from then on (no shared line, unlike D1's `{"of": id}`).

**What carries over from D3** (PR #126, draft, parked on `claude/grooming-shells-d3` 89dfc4b; session 124 finished it
before the stop; not to be merged as it stands):
- **The drags.** Its corner and bend-handle drags move relative to the press, on the view plane, and its handle drag
  reads the mouse along the normal's slope on screen (`sheet_tool.py`). That fixed the D2 Cap's Shift + drag going
  against the hand. L2's point and line drags (section 4) reuse that maths, not D2's ring drag.
- **The out direction.** A sheet's "out" points level, away from the head's vertical axis; the old rule (away from a
  centre point) flipped with the centre's height, so t184's outer bend (+2, −6, −11, −3.5 cm) reads (−2, +6, +11, +3.5)
  under the new one. Open lofts take #126's rule for their normal; closed lofts keep "away from the head's centre"
  (a dome's top has no level direction).
- **The line snaps onto the skin.** t184's nape middle was 3.3 cm off it. The quick sheet's first section snaps the
  same way.
- **The numbers.** #126 rebuilt Helen's two back sheets in hython from gestures only (nape stroke, drag down, corners,
  Ctrl + drag for the second sheet, bend handles): back p95 13.72 mm (t184 13.77). That is the sheet gestures' reference;
  the loft's 6 × 5 grid costs up to 1.3 mm of it when sampled (section 12), so L3 asks for ≤ 14.5 mm.

**Bangs** need no tool of their own: pull the cap's front points out and down (section 12's hair_bang_11), or start a
sheet at the front hairline. The quick cap is recommended: one surface, no edge between the bangs and the cap.

## 4. Gestures

Picking, in this order under the cursor: a **point** within `RING_PICK_PX` (10 px × UI scale), else a **line** (a
section or a column) within 8 px, else the **surface**. What will be picked is drawn bright before the press.

| Gesture | What it does | Undo step |
|---|---|---|
| Click a point / a line | Picks it (a line picks its points) | none (view state) |
| Shift + click (no drag) | Adds to / takes from the picked points | none |
| Click empty space | Drops the pick | none |
| **Drag** a point, a line or the picked points | **Follows the cursor** (the user, 2026-12-12: "sao drag ko theo vị trí chuột"; until then this was the normal push): the pressed point goes exactly under the cursor on the view plane through it (a pressed line keeps the spot pressed under the cursor), never to a surface point under the mouse; all picked points move by the same vector. Depth changes by orbiting, as in Blender. Mirror X: twins move too | "Move N points" |
| **Shift + drag** | Each point moves **along its own surface normal** (up = out), relative to the press: a ring drag makes it fuller or flatter, a column drag the front of every ring. `PX_PER_MM` 2 px a mm × UI scale where the normal is seen end on | "Move N points" |
| Ctrl + drag a line | Scales that ring or row about its own centre (a narrower bun top, a wider fringe). Open point (e) | "Scale ring" |
| Ctrl + click on the surface between two sections | Adds a section there, ON the current surface: nothing moves | "Add ring" |
| Ctrl + click on a section between two points | Adds a column there (a point in every section, on the surface): nothing moves. Mirror X adds its twin column | "Add point" |
| Del over a point / a section | Removes its column / that section; the surface changes. At least 3 columns on an open loft, 4 on a closed one; at least 2 sections (an apex counts as one) | "Remove point" / "Remove ring" |
| P, then drag on the scalp | The part stroke (D2) | "Part" |
| Ctrl + drag down from a section | A new sheet from that section (section 3) | "Add sheet" |
| `=`, `Shift+=`, `-` | The layer of the picked shell, 5 mm a step (section 8) | none (view state) |
| Enter / Esc | Done. Esc first drops a drag in progress | — |

- A drag writes once, on release (the panel rule); the viewport redraws the loft live (≤ 5 ms, section 11).
- Alt stays Houdini's camera; number keys stay Houdini's.
- P, Enter, Backspace and Del are Houdini 22's in the Scene Viewer (floating parameter pane, accept, operator menu,
  delete): while the Shell tool is on the tool's key filter takes them over the viewer (lead 105, 2026-12-12, after
  the Pen's P opened the parameter pane in the user's GUI try). The keys themselves are unchanged.
- **Readouts** (the HUD, the panel's Properties and the result line):
  - during a plain drag: "14 mm off the scalp; down 9.3 cm, forward 0.7 cm" (where it is now, then the move in the
    head's axes);
  - during a Shift + drag: "+12 mm, 31 mm off the scalp" (how far it moved, and where it is now);
  - hovering a point: "ring 3, front, 15 mm off the scalp";
  - no "·" joins in the text (the panel's rule, as D4's readouts); the mockups still show "·" and change with L2;
  - "off the scalp" is the distance along the scalp normal from the nearest scalp point, shown within 5 cm of the
    scalp; further away (a sheet's tip) the HUD gives the move only;
  - at the guard: "at the scalp, 2 mm".

## 5. Mirror X

`mirror` is a per-shell toggle: the strip's "⇋ Mirror X" chip, and a ⇋ mark on the shell's row.
- **Twins.** Column j pairs with column M − 1 − j on an open loft; on a closed one with (M − j) mod M, column 0 being
  the back. The quick starts place columns so they pair. Points of a centre column (its own twin, and the apex) keep
  x = 0: a drag moves them in y and z only.
- **Moving a point with Mirror X on** moves its twin, in the same undo step. How the twin moves on a shell that is
  already uneven was open point (i); the user picked **relative** (2026-12-12):
  - the twin moves by the mirrored move (x flipped); differences already there stay, and nothing jumps;
  - turning Mirror X on for an uneven shell never changes it by itself: the HUD and the strip say "uneven, 6 points
    differ" with a **Make symmetric** action beside the chip;
  - Make symmetric picks a side, "left to right" or "right to left" (the character's left is +x; with points picked,
    their side is offered first and Enter takes it). The losing side becomes the mirror of the winning side; if the
    columns do not pair (a column was added on one side while Mirror X was off), the losing side's columns are rebuilt
    from the winning side's. One undo step ("Make symmetric, left to right"); locks bound on the losing side follow (D5).
- **Turning it off** changes nothing; points move alone from then on.
- **The part stroke is never mirrored.** A centre part is symmetric anyway; a side part pinches one side of a
  symmetric cap.
- **Sheets.** A centred sheet (the back) mirrors within itself like a cap. A side shell (a left-side panel) cannot:
  its twin is another shell, made by the row menu's "Mirror X twin" (D1's `mirror_of`). Whether that twin stays linked
  (an edit of one moves the other) is open point (f).

## 6. The panel and the viewport

The panel keeps the first round's layout (Shells list above the lock tree, t185 A):
- **Shells**: one row per shell: the eye, the start icon (cap / sheet), the name, ⇋ when Mirror X is on, the bound
  lock count, the layer ("+2, 10 mm"). "+ Cap" and "+ Sheet" start the quick starts. Row menu: Rename (F2), Duplicate,
  Mirror X twin, Delete, Select its locks, Edit.
- **The Shell strip** (while the Shell tool is on): the shell's name, the "⇋ Mirror X" chip, "Part (P)", the grid
  ("4 rings · 10 points"), and one hint line of the gestures.
- **Properties** of the pick: which point / ring / column, "off the scalp" in mm, its twin, and for a typed move the
  values in cm (each typed value is one undo step).
- **The Draw strip** gains On (Shell / Skin / View plane), − Layer + with its readout, Show shells, and keeps W / D /
  Tip, Smooth and Handles (P3).

The viewport while the Shell tool is on: the loft at 20 % with a rim, the others at 8 %, the crown star, and what the
picked mockup draws for the points and lines (section 14).

## 7. Data

- **Where shells live**: `groom_data.shells`, a list of `model.Shell`, saved with the hip, undoable like every
  `groom_data` write, per groom node. `shell_id_high` hands out ids (never reused).
- **The record (schema 17)**:

  ```
  {id, name, kind: "loft", start: "cap" | "sheet", closed: bool,
   apex: [x, y, z] | null,                      # closed only
   sections: [[[x, y, z] × M] × K],             # rest space; every section M points
   mirror: bool,
   part: null | {points: [[x, y, z], ...], width_cm, depth, fade_mm},
   mirror_of: null | <shell id>}
  ```

  `crown`, `keys`, `line`, `bottom` and `bend` go. A cap is 1 + 4 × 10 = 41 points, a sheet 6 × 5 = 30: a few kB of
  JSON a character.
- **Clean on load** (`model._clean_shell`): K ≥ 2 (an apex counts), M ≥ 3 open / 4 closed, every section the same M,
  every value finite. A record that fails is dropped, as today.
- **Migrate 16 -> 17**:
  - **sheet**: sampled on its bent sheet (`shells.SheetMesh`, numpy only) at 6 sections × 5 points; a sheet made from
    another's line (`{"of": id}`) gets that line's points. t188: this keeps t184's back within 1.3 mm p95 (section 12).
  - **cap**: a pure-JSON migrate cannot see the scalp. The record becomes `{kind: "loft", start: "cap", closed: true,
    sections: [], seed: {crown, keys, part}}`. The first `grooming_shells.mesh()` builds its points by the quick start
    with the cap's own keys as the profile, and the next shell write stores them. A seed is never shown to the artist.
  - **lock bindings** (`Lock.shell`): none exist in a real file yet (D4 is not merged). A 16 binding is dropped (the lock
    stays where it is, unbound) rather than guessed.
  - A file written with 17 and opened by a build without it is refused, as the schema rule says today.
  - **As built in L1** (2026-12-12): a migrated sheet is seeded too, `seed: {line, bottom, bend}` (the bend's sign
    needs the head's centre, which a JSON migrate cannot see), and sampled 6 × 5 when its mesh is built. A cap made by
    the D2 Cap tool keeps its seed (`{crown, keys}`; the part is the record's `part`, with `fade_mm`) and the Cap tool
    goes on editing it until L2 replaces that tool; L2's first point gesture stores the points and drops the seed. A
    seed is never shown to the artist.
- **Not saved** (view and tool state, never undoable): the picked shell, the picked points, each shell's layer, Show
  shells and the eyes (`cap_tool.VIEW` today, renamed with the tool).
- **The meshes are never stored.** `shells.LoftMesh` is built from the record (and the rest scalp, for the guard and a
  seed) when needed, cached by the record's hash and the scalp's cook count, as `grooming_shells.mesh()` does today.
- **The HDA does not read shells.** A shell write stores `groom_data` and grows no hair.

**The D4 contract** (D4 is PR #127, session 124; it stays as it is). D4 turns a shell and a layer into triangles in
ONE place, `shell_draw.layer_surface(mesh, layer)`, and hits those itself, from the outside only. `layer_step` and
`layer_text` are the only other code that knows a layer. Each of the three first calls the mesh's own method when it has
one, so `shells.LoftMesh` brings:
- `layer_surface(layer_mm)` -> `(points, triangles, normals)` (or a `shell_draw.Surface`): the loft pushed `layer_mm`
  along its normal, at the guard where that goes under it;
- `step_layer(layer_mm, steps)` -> mm: 5 mm a step, from the guard to +50;
- `layer_text(layer_mm, height_mm)` -> "+2, 10 mm", "0, on the shell", "at the scalp here".

What D4 already does and the loft keeps: it hits a shell from outside only; past the edge (the ray misses the shell) it
goes on in the view plane through its last landed point (D4's fix, PR #129); a ray that meets another shown shell hops
onto it; its root is where the first ray meets the scalp; it keeps the scalp + `GUARD_MM`; it uses `root_ramp` / `rise_cm`. D4 reads no cap keys, sheet line or kind,
and does not touch bind / rebuild (D5). Its layer lives in `cap_tool.VIEW.layers`; with the loft the value is mm on
every shell. With L1, `grooming_shells.mesh()` returns a `LoftMesh` and D4's `CapMesh` / `SheetMesh` branches in
`layer_surface` / `layer_step` / `layer_text` become dead code, removed with L1. Nothing else in D4 changes.

## 8. How a stroke lands

- **On the picked shell, at its layer.** The layer is a height in mm along the loft's normal, the same on every shell:
  - + / − step 5 mm, from "at the guard" (−) to +50 mm. The readout is "+2, 10 mm". A new cap starts at 0 mm (the
    loft itself), not D2's layer 1.0.
  - Going down stops at the guard point by point, so "−3" on a cap lands on the scalp + 2 mm where the cap is 15 mm
    thick and the readout says "at the scalp here". The D2 rule "layer = a share of the profile" is gone: the loft
    has no profile.
  - The ray hits the loft pushed by the layer, **from its outside only** (D4: a front-view ray under Helen's
    hairline went through the face and hit the inside of the cap at the back of the head; faces turned away from the
    ray are skipped).
- **The root** (D4's fix, PR #129) goes where the stroke's first ray meets the scalp. If that ray only grazes the head's
  outline, it is the scalp point nearest the ray, within 1 cm. Otherwise the old rule: the scalp under the shell's first
  point. It stays inside its root oval, as today.
- **The root ramp** rises from the scalp to the shell over Rise = max(2 cm, 1.5 × the shell's height there), a
  smoothstep along the skin normal. After the rise the stroke is used as drawn.
- **Past the edge** (a closed loft's last ring, an open loft's sides and tip): the stroke goes on in the **view plane**
  through its last landed point (Draw's own rule without a shell), drawn dashed, and the HUD says "past the shell". If
  the ray hits another shown shell further on, the stroke goes onto it.
  - D4's first build went on in the tangent plane. In the lead's 3/4-view try it ran away: a 62 cm lock, 39 cm off the
    scalp. Even with a clamp it carried the fringe forward while the hand went down.
  - With the view plane (PR #129), hair_bang_11 traced in 16 views lies at most 2.3 cm from the real lock in a 3/4 view
    (was 8.2) and 1.4 cm from the front (was 3.6).
- **On: Skin** is the scalp itself; **On: View plane** is today's rule.
- **J** over a lock takes its shell and layer; **J** over a shell picks it, again at the same spot the next one.

## 9. Folding in t181's P2 and P3 (unchanged)

- **P2, the live lock**, is part of D4: while dragging, the lock is drawn as a ribbon of its width, depth and taper,
  refit every 50 ms by `stroke_handles` on the shell points, with its handle dots. The status line reads "7 handles ·
  23.4 cm · on Cap +2 · skin from hair_bang_03".
- **P3**: Smooth (0-1) and Handles (Auto / 4-12) stay in the strip; Pen lock clicks handles one at a time, each on the
  shell.
  Built as D8 (the user's pick A, 2026-12-12): Pen is a mode of Draw (O, or the toolbar's Pen), not a tool of its
  own and without tangents: the lock's curve runs through exactly the clicked handles (under 4 clicks, the same
  curve at 4 equal lengths). No right-click menu for the Pen: Enter, double-click, Backspace and Esc do it.
  After the user's GUI try (2026-12-12): the key is O, not P (P is Houdini's floating parameter pane in the Scene
  Viewer and never reached the tool; O is bound in no Scene Viewer context of Houdini 22's defaults nor by the tool,
  and sits beside P); O, Enter and Backspace are taken by the tool's key filter over the viewer in Draw (Enter and
  Backspace are Houdini's accept and operator menu there). With no shell to land on (none picked, its eye closed, Show
  shells off) the Pen still works (the user, 2026-12-12: "Có, không cần khung"): the root on the scalp,
  each next click on the view plane through the handle before it (as Blender's curve draw: orbit for depth), a placed
  handle dragged on the view plane through itself, the guard as with a shell; - / + do nothing and say layers need a
  shell; the Mirror X twin when the scalp lies about x = 0 (`shells.scalp_symmetric`, the dome's rule), else none and
  the line says so. Only a node without a scalp stops the Pen ("Pen needs the scalp"). hair_bang_11 by 6-8 front clicks:
  one 3/4 pass of drags leaves 3.4 cm max (a 3/4 drag fixes part of the depth); front, 3/4, front, 3/4: 0.63 / 0.44 cm;
  front then side: 1.4 / 0.85 cm; 0 under the scalp in every try.
- **P4 (Mirror X of locks)** works as it is; a drawn twin lands on the shell's mirror side (Mirror X on) or on the twin
  shell.
- **P5-P9** are unchanged.

## 10. Locks follow a shell edit (D5)

**The locks follow by default** (decided 2026-12-12). A lock drawn on a loft stores `lock.shell = {id, coords: [[s, t,
h_mm] per handle]}`: s across the sections (0-1, periodic on a closed loft), t along them (0-1), h in mm along the
normal. On every gesture that changes the surface, in the same undo step:
1. each bound lock's handles are rebuilt from its binding on the new surface (`shells.rebuild`);
2. they are written into `Lock.spine`;
3. the locks recook. The root stays on the scalp; the root ramp is recomputed.

**The binding stays valid on a loft:**
- A point drag changes only the surface near it: Catmull-Rom across reaches two points either side, and the spline
  along decays fast. Locks far away do not move.
- **Add a section or a column** changes how (s, t) maps onto the grid but not the surface. Before writing, each bound
  lock's handles are rebuilt on the old mesh and bound again on the new one (`coords`), so nothing moves.
- **Remove a section or a column** changes the surface. The bound locks are bound again from where their handles are
  now: they stay where they are, and follow later edits.
- **Make symmetric** is a surface change like any drag.
- A lock bound to a deleted shell is unbound and stays where it is. Edit points keeps a lock bound (the moved handle is
  bound again from its new place). Redraw binds to the shell it is redrawn on. Paste shape and Duplicate copy the
  binding. Detach (the lock's row menu) unbinds it.

## 11. Performance (numpy, t188; Houdini adds the intersect)

| Step | Measured | Target |
|---|---|---|
| Loft build, closed 96 × 48 (a drag redraws it) | 1.2 ms | ≤ 5 ms, so a drag redraws live |
| Guard on the whole grid, brute force against the scalp | 150 ms (Helen's 1,566-point t184 scalp; IN_SCALP has more) | ≤ 5 ms on release: a voxel lookup of the scalp built once per scalp cook (as `smooth_normals` is), and only the dragged points live |
| Quick cap (40 points placed and lifted) | not measured | ≤ 0.2 s, once per click |
| A point's coordinates on a loft | as `SheetMesh.coords` today (~28 ms for 980 points) | once per stroke |
| Locks follow an edit | not measured | ≤ 0.2 s for 20 locks before the cook |
| Draw a lock (write + split + cook) | 0.7 s hython on Helen (t169) | unchanged |

Nothing loops with the mouse still (the t172c rule). Shell meshes build on the main thread: they are small, and hou is
main-thread only.

## 12. Helen (t188, numpy probe on t184's data)

Per-lock spread about its own best layer, in mm: the median over locks of the per-lock p50 / p95 / max (t184's
measure).

**A sheet is the same loft.** t184's two back sheets, sampled as lofts:

| Back (20 locks) | p50 / p95 / max |
|---|---|
| t184 sheets (corners + 4 bend handles) | 5.3 / 13.8 / 18.0 |
| Loft, 6 sections × 7 points | 5.6 / 14.4 / 18.4 |
| Loft, 6 sections × 5 points (the quick sheet's grid) | 5.7 / 15.1 / 19.2 |
| Loft, 4 sections × 5 points | 6.8 / 20.8 / 23.8 |
| Loft 6 × 5, middle points moved along the normal (a fit for the drags, ±5 cm, rounded to 5 mm) | **5.4 / 12.2 / 16.5** |

- 6 × 5 sampled from t184's surface lies within 1.1 mm (p50) / 1.7 mm (p95) of it; the p95 loss is 1.3 mm.
- 4 sections are too few for long hair: the S of the drape needs 6.
- Free points do better than the bend handles (12.2 against 13.8), but the fit moved 35 of 40 points; an artist would
  move fewer. L3's target is therefore back p95 ≤ 14.5 mm from clicks.

**The quick cap.** An apex and 4 rings × 10 points lifted by t184's keys (23 / 18 / 15 / 41 mm):

| Cap locks | bangs p50 / p95 | base p50 / p95 |
|---|---|---|
| t184 cap (scalp + profile) | 2.9 / 9.7 | 3.7 / 31.2 |
| Loft 4 rings × 8 | 2.2 / 8.8 | 3.7 / 31.8 |
| **Loft 4 rings × 10** | **2.3 / 9.7** | **3.5 / 29.6** |
| Loft 4 rings × 12 | 2.7 / 9.8 | 3.1 / 28.7 |
| Loft 5 rings × 12 | 2.5 / 10.2 | 4.0 / 31.3 |

- 4 × 10 matches t184's cap (bangs equal, base 1.6 mm better), and lies 2.4 mm (p50) / 5.8 mm (p95) from it inside
  17 cm of the crown. More points do not help.
- The quick cap is symmetric: each point is 0.1 mm (median, 0.4 max) from its twin's mirror.

**hair_bang_11** (lock id 31: 17.6 cm, drops 11.6 cm, 4.5 cm forward; its handles are 9 / 28 / 30 / 61 mm off the
scalp). On the quick cap, 47 % of its length is past the cap's last ring, and at 40 / 60 % of its length it is 11 / 6
mm off the cap (p50 / p95 6.6 / 21.3). By eye, as t184 placed its clicks (no fit):
1. pick ring 3's front point and one beside it (Mirror X brings the third), drag them out 10 mm;
2. pick ring 4's front 3 points the same way, drag them down to the bangs' tips (a plain drag since 2026-12-12): the middle one down 4.3 cm and
   forward 3.3 cm, the two beside it down 9.3 cm.

Two picks and two drags. After them:
- hair_bang_11 lies 1 / 1 / 1 mm from the shell at 20 / 40 / 60 % of its length, 0 % past it (p50 / p95 4.6 / 17.9);
- its last 20 % curls 9 mm in under the shell: that is drawn, not carried by the shell (as decided in the first round);
- all 20 bangs: p95 9.6 -> 10.3 mm, while the share of their length past the shell goes from 37 % to 0 %;
- the base locks do not change (29.6).

D4 drew hair_bang_11 on the D2 cap alone. With the first rule past the edge (the tangent plane, PR #127) it lay on
average 1.1 cm off the real lock, at most 3.6 cm, and the tip 5.2 cm off: past the hairline the plane carried it
forward, where the real lock turns down along the forehead. With the view plane (PR #129) it stays within 2.3 cm in a
3/4 view and 1.4 cm from the front, but its last 40 % is then wherever the hand puts it in that plane, at no depth
from the shell. So the bang still wants loft surface there: the pulled front of ring 4 above is that section, and the
stroke stays on the shell to 80 % of its length instead of leaving it at the hairline.

So the bangs come out of the cap's own front ring; the D1 bangs sheet is not needed. The mockups' bangs frames show
this loft (section 14).

## 13. Open points: options, recommendation first

**Decided (the user, 2026-12-12): every recommendation below.**
- (a) Mockup **A, the cage**.
- (b) The layer is mm along the normal on every shell, clamped at the guard.
- (c) Add a point adds a whole column.
- (d) No presets beyond the two quick starts for now.
- (e) Ctrl + drag a line scales the ring about its centre.
- (f) A side shell's Mirror X twin stays linked until Unlink.
- (g) The guard is the scalp only.
- (h) A Shift + drag reads in the head's axes.
- (i) Mirror X on an uneven shell is **relative**, with Make symmetric as a separate action.

The options are kept below as the record of what was weighed.


**(a) Which mockup** (section 14): A cage, B rings first, C section editor. **A** is recommended (picked).

**(b) The layer on a closed loft.**
1. **mm along the normal everywhere, clamped at the guard** (recommended). One rule for every shell; "−" toward the
   scalp stops at the scalp + 2 mm point by point.
2. A share of the height over the scalp on closed lofts (D2's rule). An under-layer then follows the cap's thickness,
   but the loft would read the scalp again, and the rule differs between shells.

**(c) Add a point: a whole column, or one point in one ring.**
1. **A whole column** (recommended): the grid stays rectangular, so the loft, the twins and the binding stay simple,
   and nothing moves when it is added.
2. One point in one ring only: closer to "add a point here", but rings of different counts need resampling to loft,
   which moves the surface and breaks Mirror X pairing.

**(d) Presets beyond the two quick starts.**
1. **None for now** (recommended): the cap and the sheet quick starts, then free points. Bun, quiff and bangs are a few
   point moves (hair_bang_11 took two picks and two drags).
2. A preset menu (Bun, Quiff, Ponytail) that moves the quick cap's points: faster for a known style, but each needs
   its numbers on two or three characters first.

**(e) Ctrl + drag a line: scale the ring.**
1. **Yes, about the ring's centre** (recommended): a bun's top and a wider fringe are one gesture.
2. No: the artist drags the points out or in; one modifier less to learn.

**(f) A side shell's Mirror X twin: linked or a copy.**
1. **Linked** (recommended): an edit of either moves the other mirrored, until "Unlink" in the row menu. This matches
   "moving a point moves its mirror".
2. A copy (D1 today): independent after it is made.

**(g) The guard: the scalp only, or the head too.** IN_SCALP is the hair region, so bangs over the forehead and
sideburns over the cheeks are not guarded.
1. **The scalp only** (recommended for v0.3.x): what the user asked for; the bangs sit 1 cm in front of the forehead
   in t188.
2. Add an optional head input later as a second guard.

**(i) Mirror X on an uneven shell: does the other side correct itself when a point is dragged?** (the user's
question, 2026-12-12; mockup frames `M_a`, `M_b`, `M_c`)
1. **Relative** (recommended): the twin moves by the mirrored move; differences already there stay, nothing jumps.
   "Make symmetric" (left to right / right to left) is a separate action, one undo step; turning Mirror X on never
   changes the shell by itself, the HUD says "uneven, 6 points differ".
2. **Snap per pair**: a drag puts the twin exactly at the mirror of the dragged point, so that pair corrects itself and
   the rest stays uneven. The twin can jump several cm on the first touch.
3. **Symmetrize on enable**: turning Mirror X on asks which side wins and makes the whole shell symmetric at once. Simple
   to explain, but an uneven style (a side-swept fringe) cannot keep Mirror X on.

**(h) Readout of a Shift + drag**: in the head's axes ("down 9.3 cm · forward 0.7 cm", recommended) or along / across
the surface. The head's axes read the same from any view.

## 14. Mockups (`E:/01 Dev/sandbox/claude/grooming/tests/t188_loft_shell/mock/`)

- `index.html`, readable on a phone; `frames/<A|B|C>_<cap|bang|sheet|narrow>.png`; `frames/M_<a|b|c>.png` for open
  point (i) (Mirror X on an uneven shell, drawn in option A).
- Each frame is the panel docked at 400 px plus the viewport, on Helen's real head and scalp (t184 data):
  - **cap**: right after the crown click: the quick cap, 4 rings × 10 points, Mirror X on;
  - **bang**: ring 4's front 3 points Shift-dragged down to the bangs' tips, hair_bang_11 drawn on it, the ring before
    the drag dashed;
  - **sheet**: t184's back sheets as lofts (6 × 5), section 4 of Back centre dragged in;
  - **narrow**: the panel alone at 400 px.

The three options:
- **A · Cage** (picked by the user, 2026-12-12). Every point, every ring (section) and every column is drawn; a drag on a point moves it,
  on a line moves that ring or column. Twins show as hollow amber rings. The fastest for "fuller at the front" (drag the
  front column) and for a bang (pick, Shift + drag). The busiest picture: 41 dots on a cap.
- **B · Rings first.** Each ring has one diamond handle; a drag on it moves the whole ring out or in; a click shows that
  ring's points only. The quietest picture, but a point is two steps away, and the front of every ring at once (a
  column) has no handle.
- **C · Section editor in the panel.** The picked ring is drawn unrolled in the panel (around the head; a sheet's
  section across), and its points are dragged up / down there in 2D. No depth guessing for heights, but down / forward
  moves (a bang, a bun) still need Shift + drag in the viewport, and the editor takes about 180 px of the panel.

## 15. Tests and accept checks

- **pytest** (`tests/test_grooming_shells.py`, `tests/test_grooming_loft_tool.py`):
  - `LoftMesh`: the surface passes through every point (≤ 0.1 mm); a parabola row stays on its parabola; closed lofts
    have no seam; normals point out; coordinates round-trip (hit, then coordinates again) within 0.1 mm;
  - the guard: no grid point under the scalp + guard; a dragged point stops there;
  - add a section / a column: the surface does not move (≤ 0.1 mm), bound handles do not move;
  - Mirror X: a move moves the twin mirrored; centre points keep x = 0; an uneven shell stays uneven on a drag and "Make symmetric" fixes it;
  - schema 16 -> 17: a cap becomes a seeded loft, a sheet 6 × 5 points within 2 mm p95 of its surface, a 16 binding is
    dropped; a 17 file refused by a 16 build;
  - every gesture of section 4 as a pure session (as `cap_tool.CapSession`), one write each.
- **hython accept** (`tests/houdini/grooming/accept_shells.py`, `--only` steps, Helen copy):
  - `loft_cap`: a crown click gives section 12's quick cap numbers ±0.5 mm;
  - `loft_back`: two back sheets from clicks, back p95 ≤ 14.5 mm;
  - `bang11`: the 4 gestures of section 12, hair_bang_11 0 % past the shell, ≤ 2 mm off at 20-60 %;
  - `migrate`: a schema 16 scene with D2's cap and a sheet opens as lofts;
  - `follow`: move a point 3 cm, bound locks near it move, unbound ones do not; add a section, nothing moves;
  - `undo`: each gesture is one step;
  - `byteq`: a scene without shells keeps its output byte for byte.
- **GUI** (secondary monitor, only with the user's OK): the drags with a real mouse (plain, Shift, Ctrl), J, Mirror X,
  the list; the look at 400 / 760 / 1100 px; grabs from `grab_offscreen.py` and the contrast check (dcc-panel-design).

## 16. Waves

| Wave | Content | Effort |
|---|---|---|
| L1 | Loft model, schema 17, migrate, `LoftMesh` + guard, `mesh()` returns it, pytest | M |
| L2 | Loft tool: quick starts, drags, add / remove, Mirror X, part, readouts, panel row + Properties | M-L |
| L3 | Helen accept from clicks (cap, back, hair_bang_11) | S |
| D4 | Draw on shells + P2 ribbon + P3 (124, against section 7's contract) | M |
| D5 | Locks follow, Detach, Redraw binds; rebind on add / remove (section 10) | M |
| D6 | Bend "outward" + Flick preset | S |
| D7 | GUI check, notes in `tools/fx/grooming/CLAUDE.md` | S |

L1 can start at once and runs beside D4: D4 touches only the contract of section 7. L2 follows L1; D5 follows D4 and
L1. L1 to L3 with D4 are the first usable round: making shells and drawing on them.
