# MONO Grooming v0.3: Effects stack (plan, 2026-12-03; Q1-Q9 decided by the user the same day)

The user took every recommendation of the questions at the end (2026-12-03); the decisions are written there and
in the sections they change. The spikes (phase 1) may still bring numbers that move a parameter or a limit, never a
decision without asking. This file is documentation only: no feature code and no HDA build.

v0.1 (`grooming_v0_1.md`) builds the groom automatically from the hair mesh. v0.2 (`grooming_v0_2.md`) lets the
artist correct that result with density layers, lock redraw, control points and tilt, and later a brush.

v0.3 adds what the user asked for on 2026-12-03, in their words: something like Cinema 4D's hair effectors. That
means a stack of hair effects the artist adds, switches on and off, and reorders. Examples are curl, kink,
noise / frizz, multi-level clump, cut and bend, and possibly shaping like gravity or wind. Each effect has its own
area of influence:
- a lock or a group;
- a layer painted on the scalp, like the density layers;
- a ramp along the strand, from root to tip;
- possibly a spatial field with a falloff, as in C4D.

The rule from v0.1 and v0.2 stays: the automatic groom is the base, and every edit is a layer over it, never a
second system beside it. In v0.3, today's fixed per-lock settings `clump`, `length_mult` and `frizz` become the
first effects of the stack, so there is one way to shape strands, not two.

Sources read for this draft:
- `tools/fx/grooming/CLAUDE.md`;
- `grooming_v0_1.md` (contract, fixed order, partial cook);
- `grooming_v0_2.md` (process, gates, test ladder, "Not in v0.2", v0.2c brush);
- `tools/fx/grooming/build_hda.py` (the per-lock loop);
- `tools/fx/grooming/model.py` (SCHEMA 7, `BUILTIN_DEFAULTS`, `MaskLayer`).

The Houdini and C4D references below were read on 2026-12-03 from the Houdini 22.0 docs (sidefx.com/docs/houdini)
and the Cinema 4D help (help.maxon.net). Section 1 says what each one does; nothing there is guessed.

## 0. Where we start (today's per-lock loop)

In `build_hda.py`, inside the For-Each over `lock_id` (only locks that grow and miss the cache), the order is:

```
region_cut / region_frame / region_join / region_start / region_density
-> hairgen (roots, straight unguided strands) -> root_pick / density layers (mask_*) -> root_place / root_spread
-> fit_root -> fit_to_lock (strands take the lock's mesh shape) -> strand_smooth -> strand_tags
-> clump (hairclump::2.0 on the lock's own region; blend = the lock's `clump` via `clumpblend`)
-> strand_tilt (B6': after hairclump, so the clump curves do not carry the turn)
-> length_frizz (one wrangle: `length_mult` cut / extend, then `frizz` noise growing to the tip,
   amplitude `frizz_amp` x frizz, frequency `frizz_freq`)
-> hair_attribs -> lock_clean -> (capture) -> cache_store
```

The per-lock settings live in `model.BUILTIN_DEFAULTS` and resolve built-in -> defaults -> group -> lock:
`density`, `width_mult`, `thick_mult`, `twist_add`, `clump` (0..1), `length_mult`, `frizz` (0..1), `root_skin`,
`join_limit`. The node's Advanced parms `clump_size` (0.006), `frizz_amp` (0.004) and `frizz_freq` (8) apply to
every lock.

Density layers (`MaskLayer`, SCHEMA 6-7) are the model for painted influence:
- an owner scope: all, a group, or locks;
- a stack of paint / fill mask layers with blend modes `normal, multiply, add, subtract, min, max` and an opacity;
- per-point values on the node's `mask_layers` geometry parm, keyed by scalp UV.

## 1. The artist's tasks and their equivalents

| Artist task | Cinema 4D (Hair Material channels, Hair tools) | Houdini 22 (SOPs) | MONO today |
|---|---|---|---|
| Curl the hair (ringlets, coils) | **Curl** channel: degrees per segment, Variation, Amount (% of hairs), Direction (World / Local / Random / Hair) and Axis, a Curve along the hair, a Texture over the surface. Hair tool Curl | **Hair Clump** › Curling: Amplitude (radius), Frequency (full turns per length unit), each with a ramp along the curve; it curls the clump curves before clumping | none |
| Kink: chaos that keeps the overall shape | **Kink** channel: Kink %, Variation, Scale X / Y (noise frequency, keep them unequal) | **Guide Process** › Frizz (noise offset, Frequency, Random Frequency, Amplitude) with a Curve Mask; Wave (Displace) | `frizz` (one noise, the same amplitude growing to the tip) |
| Frizz: chaos that can change the shape | **Frizz** channel: Frizz %, Variation, Scale X / Y, Amount | **Guide Process** › Frizz | `frizz` |
| Wave (regular) | **Wave** channel: sine, X / Y Scale, Phase X / Y, Amount | **Guide Process** › Displace › Make Wavy (Frequency / Amplitude X tangent, Y normal) | none |
| Clump, including several levels | **Clump** channel: Count (% of hairs as centres), Clump %, Radius, Twist around the centre hair, Twist and Fall-Off graphs. One level | **Hair Clump 2.0**: Clump Size, Tightness, Clump Profile ramp along the clump, Stray Amount / Rate / Falloff, Crossover Rate, Preserve Length Differences, **Fractal Clumping** (Iterations, Goal Feedback, Size Reduction, Tightness Reduction: multi-level) | one hairclump per lock (`clump` blend 0..1, tightness 0.5, size `clump_size`); clumps never cross locks |
| Cut / lengthen | **Length** channel (cut at %, Variation, Amount, Texture); **Scale** channel (scales with the shape); hair tool Cut | **Guide Process** › Set Length: Mode Set / Add / Subtract / Multiply, Method Scale or Cut Or Extend, Randomize Min / Max, Cull Threshold | `length_mult` (cut or extend along the strand, every strand of the lock alike) |
| Bend / droop (gravity-like at rest) | **Bend** channel: Bend %, Variation, Amount, Direction World / Local / Random / Object, Axis | **Guide Process** › Bend; Set Direction / Set Lift (Rigidly Rotate or Rotate Each Segment) | tilt per handle (v0.2b, the lock's turn, not a droop) |
| Twist | **Twist** channel: axis Normal / Root / Guide, Keep Length | none as an operation (Hair Clump's clump twist is C4D's) | `twist_add` on the lock's measured twist |
| Straighten / relax | **Straighten** (towards Root / Normal / Guide, Strength); **Tighten** (amplifies or relaxes curves, Curve along the hair) | **Guide Process** › Straighten (Tangent / Normal Straightness); Smooth (Object / Skin Space, neighbours) | `strand_smooth` (fixed) |
| Displace by curves | **Displace**: X / Y / Z curves along the hair, World / Local, Relative to length | **Guide Process** › Displace (along the skin normal) | none |
| Limit an effect to an area | Each channel: a **Curve** (function graph along the hair) and a **Texture** over the surface; Amount = share of hairs. **Hair Material tags**: Use All / Percent / Clumps / **Selection** (point, edge or polygon selection) / Texture, Use Available / Remove Available between tags in tag order | **Guide Process** masks: Group; Input Mask (Blend from an attribute or texture); **Curve Mask** (ramp along the curve, Effect Position, Falloff, Influence Width, Range in absolute length); **Noise Mask**. **Guide Mask** SOP makes mask attributes from Noise, Length, Skin Curvature, Geometry, Random and Curve masks, each multiplied into the Input Mask | lock / group scope for settings; density layers (painted, blend modes) for density only |
| A spatial falloff (sphere, box, linear) | **Fields** (MoGraph): field objects with Remapping (Inner Offset, Min / Max, Clamp, Contour) in a **Field list** whose layers have opacity and blending Normal / Add / Subtract / Multiply / Min / Max... The Hair Material channel pages list a Curve and a Texture, not Fields: in C4D a field is the effectors' influence, not the hair's | **Guide Mask** › Geometry mask; any SOP falloff baked into a mask attribute | none |
| Animated shaping (wind, gravity in the shot) | Hair dynamics, Hair Force / Spline Dynamics tags | Vellum hair, Guide Deform (Houdini 22: deforms groom curves by an animated skin and optionally guides) | Point Deform of the rest groom by the animated hair mesh |

How the reference tools are built, and what v0.3 takes from them:
- **C4D** has one fixed list of channels in a Hair Material. Each channel has a strength, a Variation, an Amount
  (a share of hairs), a Curve along the hair and a Texture over the surface. Areas come from Hair Material tags
  restricted to selections, applied in tag order. The channels cannot be reordered.
- **Houdini Guide Process** holds several operations in one node, applied in list order, each with Active and
  Solo. Its masks multiply: input mask (attribute or texture) x curve mask x noise mask.
- **v0.3 takes from both.** It is an ordered, reorderable list like Guide Process. Each effect has its own
  influence, made of a scope, a painted layer, a ramp along the strand and optionally a field. Effects get C4D's
  Amount / Variation and Houdini's Solo.

## 2. Effects: v0.3 and later

Every effect has these common fields:
- `on`, `solo`, `name`;
- `opacity` (0..1);
- `amount`: the share of strands it touches, chosen by a random draw per strand;
- `variation`: random spread of its strength per strand;
- `seed`;
- its `influence` (section 3).

The parameters below are proposals. Spike S2 measures them against the Houdini nodes that do the same.

**Proposed for v0.3** (question Q2 lets the user change the list):

| Effect | Parameters | Built on |
|---|---|---|
| **Clump** (multi-level) | `levels` (1-3); per level `size_cm`, `tightness`, `profile` (ramp along the clump); `stray_amount`, `stray_rate`; `preserve_length` (on); `crossover` | **S2: one hairclump::2.0 per level** after level 1, each with Clump Within Clumps on (`clumpidinputattrib` = the level above's id, output `clumpid2` / `clumpid3`), so per-level size, tightness, profile and ids exist. Fractal Clumping moves strands as much but keeps only level 1's ids and one profile. Level 1 = today's clump. A level under ~4x the strand spacing is mostly single strands (Helen, 0.15 cm: 48 %): the panel warns. Clumps never cross locks (Q6) |
| **Curl** | `radius_cm`, `turns_per_cm`, `direction` (around the strand's own tangent, or a fixed axis), `phase_random` 0..1 (0: a clump's strands curl in step, 1: each strand its own phase), radius and frequency ramps along the strand | Own wrangle after the points rule (section 6): a helix offset in a rotation-minimising frame, root fade. **S2: per strand with random phase reads as fuzz, not curls; Hair Clump's Curling (blend 1) gives ringlets because a clump's strands follow one curled centre.** So Curl acts per clump (the clump's centre curve gives frame and phase, B2 computes it: hairclump outputs only `clumpid`), `phase_random` scatters it. hairclump Curling is the fallback |
| **Kink** | `amplitude_cm` (= the p95 offset across the strand: S2 scales `noise()` by 2.18), `frequency_x` / `frequency_y` (per cm, C4D's Scale X / Y); the shape keeps its direction | Own wrangle (C4D Kink), noise on the strand's two frame axes. **S2: frequency limited to the strand's points by default** (as Guide Process Frizz's Limit Frequency: today's 0.74 cm segments carry up to ~0.5 per cm); resampling at 4 points a noise period is an option that costs points (4.2x at 0.6 / 0.9 per cm) |
| **Frizz** | `amplitude_cm`, `frequency`, `random_frequency`, `tip_bias` (today: grows linearly to the tip) | Today's `length_frizz` noise. The migrated effect reproduces it byte for byte |
| **Length** (cut / extend) | `mode` (multiply / set / add / subtract, as Set Length), `method` (cut-or-extend along the strand, as today, or scale), `value`, `random_min` / `random_max`, `cull_below_cm` | Today's `length_mult` code for multiply + cut-or-extend; Guide Process › Set Length for the rest |
| **Bend** | `angle_deg`, `axis` (world down = gravity-like at rest, a lock-relative axis, or random), `start` along the strand, `stiffness` profile | Own wrangle, rotate each segment, angle accumulated along the strand, lengths kept. **S2: "down" must turn each segment about its own axis** (one axis per strand turned only 35-58 % of Helen's tips down) and needs a soft approach to down: a hard stop at straight down hung the lock as a flat curtain. The lock-relative axis is Guide Process Bend's "Rotate Each Segment" about one axis |
| **Section shape** (the user's call, 2026-12-03; section 2b; Q10-Q15 decided) | `shape` keys along the strand (ellipse, box, diamond, star, or a drawn shape; per preset: box `roundness`, star `points` / `inner`), `aspect`, `override_mesh` (mesh locks only) | Own wrangle on each strand's place across the lock (the spine's frame `lock_axis` / `lock_minor`, the lock's width and thickness); the made mesh (B7') reads the same section |

**Later (v0.3.x or v0.4), listed so the model leaves room:**
- **Wave**: a regular sine.
- **Twist**: around the strand or the clump. Today's `twist_add` stays a lock setting.
- **Straighten / Relax**: C4D Tighten with a negative value.
- **Displace by curves**.
- **Scale**: length with the shape.
- **Smooth across neighbours**: Guide Process Smooth, which crosses strands and so breaks per-lock independence (section 6).
- **Stray**: strands pulled out of their clump at random.
- **Braid**.
- **Wind / gravity in the shot**: time-dependent, after deform (section 7).

**Not effects (they stay where they are):**
- Detect, the spine and its measurements, Root to skin.
- Regions, density and density layers. They decide where roots are, not how strands are shaped.
- hairgen, root placement and `fit_to_lock`.
- `strand_smooth`, which keeps the strands as close to the mesh as v0.1 checked.
- Control points and tilt (v0.2b), which are edits of the lock.
- `width_mult` / `thick_mult` / `twist_add`, which are lock shape.

The stack starts after the strands have their lock's shape. That is what makes an effect mean the same thing on
every lock, whether the lock came from the mesh or was drawn.

## 2b. Section shape (the user's call, 2026-12-03)

**What the artist gets.** A lock's or a group's hair is laid out in a chosen cross-section shape, so its strands
spread across the lock by that shape. The shapes are ellipse (today's), box, diamond, star, and a shape drawn by
hand in a small editor on the panel. The shape may change along the lock: keys along the strand, e.g. round at
the root and flat at the tip.

- **Drawn locks** use the chosen shape directly. Today they use the ellipse in `fit_to_lock`
  (`c + a * ss * 0.5 * w + m * tt * 0.5 * th`).
- **Mesh locks** follow their modelled card, as today, unless the artist turns on **Override mesh**. Then the
  card's measured width and thickness along the spine stay, and the shape replaces the card's own section.
- **The made mesh** (B7', in `grooming_v0_2.md`: the preview and export mesh built from the lock's section, an
  oval by default; output 2 and the mesh publish) is extruded from the same resolved section, so it still
  matches the hair. The lead's check for it stays: hair outside the made mesh near 0 on every lock.

**It is an effect in the stack**, kind `section`, with scope, a painted layer, a ramp and `amount` like the others.
- **How it works.** The effect moves each strand point across the lock. In the spine's frame at that point's
  `u` (axis `lock_axis`, minor `lock_minor`, half sizes from the lock's width and thickness), the point's place
  `(x, y)` is taken as a place in today's section (the ellipse, or the card's measured box for an overridden mesh
  lock). It is mapped to the same place in the shape, the shape being the section key at `u`. The weight `w`
  blends between today's place and the shape's: `P = lerp(P, P_shape, w)`.
- **The mapping keeps the hair even** (spike S4): a plain radial stretch (radius x R(angle)) would make a star's
  points as dense as its middle. The proposal maps by area: the angle is re-spaced by the shape's cumulative area,
  then the radius by the square root of the area share. S4 measures the spread against an even scatter inside
  the shape.
- **Its place in the stack.** It sits at the bottom, under Clump, because clumps should gather strands already
  laid out in the shape. Migrated scenes have no Section shape effect, so they stay byte-equal. It is pinned there
  (Q12).
- **Per lock / group.** The panel's lock settings get a Section row (a shape chooser and the shape keys) that
  edits the effect for that row, the way Q3 links Clump / Length / Frizz to their base effects. It is one
  base Section effect with a per-lock `section` setting resolved built-in (ellipse) -> defaults -> group -> lock (Q10).
- **Drawn shapes.** A closed outline of 8-64 points in a unit box, drawn and edited in a small 2D editor on the
  panel: add, move and delete points, mirror, smooth corners, and presets as a starting point. Stored once in
  `groom_data.sections` by id and name, and used by any number of effects. Only outlines star-shaped from
  their centre (Q11): the editor refuses others.
- **Along the lock.** Shape keys `[{u, shape, aspect}]`, blended between keys by resampling every key's outline
  to one count of points and interpolating. The ramp of the effect's influence is separate: it scales `w`, not
  which shape.
- **The made mesh with a partial weight.** A painted layer, a ramp or an `amount` under 1 leaves some strands in
  the old section, but the mesh has one section. The mesh takes the OUTER ENVELOPE: per ray from the section's
  centre, the larger of today's section radius and the shape's radius, so it always contains the hair (Q13 D, the
  user's change after S4, 2026-12-03).

## 3. Influence: what an effect touches and how much

An effect's weight `w` is worked out for each strand point. The effect then moves the point by `w`:
- for shape effects: `P = lerp(P_before, P_effect, w)`;
- for value effects: the strength scales by `w` (Length: `factor = 1 + (value - 1) * w`; Clump: tightness x `w`).

```
w = opacity
  x scope(lock)              1 when the strand's lock is in the effect's scope (all / groups / locks), else 0
  x layer(root on the scalp) the effect's painted layer at the strand's root, 0..1 (1 when it has none)
  x ramp(u)                  the ramp along the strand, u = arc length / strand length (or cm: absolute range)
  x field(P_rest)            the spatial field at the point's rest position (1 when it has none)
  x pick(strand)             1 for the `amount` share of strands (random per strand id and seed), else 0
```

- **Scope** is the density layer's owner model (`MASK_SCOPES`: all, group, locks), so one rule covers both
  lists. Excluded locks grow no strands, so no effect reaches them. Drawn locks are locks like any other.
- **Painted layer.** It reuses the density layer machinery: an effect owns a stack of paint / fill mask layers
  with the same blend modes and opacity. The values live on the same `mask_layers` geometry parm under the mask
  layer's id, keyed by scalp UV, so they survive Detect, Update regions and a new mesh version, like density.
  The strand reads it at its root, through the skin UV hairgen gives it inside the loop (`skinprim` /
  `skinprimuv` on the lock's region cut), as `mask_skin` does today.
- **Ramp along the strand.** This is Houdini's Curve Mask: Effect Position, Falloff, Influence Width, and a range
  in absolute length (C4D's Curve). Stored as ramp keys in the effect.
- **Field** (not in v0.3, Q4 decided A; the model keeps the `field` slot for v0.3.x):
  - sphere, box or linear, placed in the rest pose (on the skin, or by a handle in the viewport);
  - falloff with inner offset and remap min / max, as C4D's Remapping;
  - evaluated at the point's rest position, so the groom does not move when the head does (section 7).
- **How the influences combine.** Inside one effect they multiply, as Guide Process and Guide Mask do: each one
  narrows the others. Between effects they compose in stack order, each acting on the result of the one above,
  like Guide Process's list and C4D's tag order. Blend modes between influences (C4D's Field list) stay inside
  the painted layer's own mask stack, which already has them. Whether the field also gets a list with blend
  modes is question Q5.
- **Solo**, as in Guide Process: while any effect is soloed, the other ADDED effects stop; the base effects (Clump,
  Length, Frizz, Section shape, Lock tilt) always run, so a lock whose only added effect is the soloed one regrows
  nothing (as built, B2 round 2 `grooming_fx.solo_view`; the first wording "only soloed effects run" regrew every lock,
  t113 should fix 2). This is a view state, like isolate: not saved, never published.
- **View.** (Deferred to v0.3.1 by the user, 2026-12-04: hidden in v0.3, `config.SHOW_INFLUENCE`.) "Show influence" colours the strands by `w` for the selected effect (Guide Process › Visualize
  Masks) in the display output only; it is in no cache key.

### Panel direction (the user's call, 2026-12-03)

The effects stack looks and works like Substance Painter's layer stack with filters, as v0.2a's density layers
already do. Design varies the details within this direction, not the direction itself:

- **One list of effect rows.** Each row has an eye, a name, an opacity and a drag handle. Order in the list is
  stack order. The newest effect goes on top, as in Painter: the row on top acts last.
- **Mask rows sit under their effect**, like a Painter layer's black mask. Each effect has its own paint / fill
  mask rows with a blend mode and an opacity. These are the density layers' mask rows and code, reused.
- **An add menu** on the list, like Painter's "add filter" (Curl, Kink, Frizz, Clump, Length, Bend), plus "add
  mask" on an effect.
- **Base effects** (Q3) are the bottom rows. The fixed **Lock tilt** row is drawn as a divider that effects can be
  dragged past but which cannot be removed.
- **Selecting a row** shows its parameters below the list, in the same place as Painter's properties. An
  effect's influence (scope, ramp along the strand, field from v0.3.x) shows there under its parameters. A selected
  mask row shows the brush.
- **Unlike Painter:**
  - **No blend mode between effects.** Effects deform strands one after another, so opacity is the only control
    between them. Blend modes exist only between mask rows.
  - **Solo** (Houdini's) sits beside the eye.

Whether this list shares a panel with the density layers (one tree, two kinds of rows) or sits in its own tab is
left to the mockups.

## 4. Where the stack sits, and migration to the same bytes

**Place in the network.** The stack runs inside the per-lock loop, replacing `clump -> strand_tilt -> length_frizz`
between `strand_tags` and `hair_attribs`:

```
... fit_to_lock -> strand_smooth -> strand_tags -> [ EFFECTS STACK ] -> hair_attribs -> lock_clean -> cache
```

Tilt (v0.2b) is a lock edit, but since B6' it runs after the clump, so the clump does not carry the turn along
the lock. In the stack it becomes a fixed row, **Lock tilt**, which the artist can neither remove nor turn off,
but can move effects above or below. A migrated scene has Clump above it, and Length then Frizz below it: today's
order.

**How a data stack becomes nodes.** The stack is JSON, so the HDA cannot have a node for each effect the user
adds. Spike S1 decides between these:
1. **Feedback loop.** A For-Each in feedback mode over the lock's resolved stack (a detail array of effect
   records), with a Switch by effect type inside it (hairclump, curl wrangle, length / frizz wrangle...). The
   Switch cooks only the input it picks. Cost: one pass per effect.
2. **Fixed slots.** N slots in a row, each a Switch by type (N = the maximum stack length, e.g. 12), with an
   empty slot passing the input through. Simpler to cache inside; caps the stack.
3. **One VEX pass per kind.** Kinds in a fixed order, with Clump as the only node effect. This is C4D's fixed
   channel order, so the user's "reorder" is lost; listed only to say why not.

**Migration to the same bytes.** A scene saved by v0.2b (SCHEMA 7) opens in v0.3 (SCHEMA 8) with the same groom:
- In `model.migrate()`, each lock's resolved `clump`, `length_mult` and `frizz` become three effects at the top of
  `effects` in the old order: Clump, Lock tilt, then Length and Frizz.
- These are "base effects" (Q3 decides how they show). Their values are the old settings: per-lock values stay
  per-lock through the same resolution chain (built-in -> defaults -> group -> lock).
- `clump_size`, `frizz_amp` and `frizz_freq` move from the node's Advanced parms into the base effects'
  parameters, with the same values.
- The base effects call the same nodes with the same parameters, in the same order:
  - hairclump::2.0 with tightness 0.5, blend from `clumpblend` and size `clump_size`;
  - the `length_frizz` VEX unchanged, in one wrangle when Length is directly followed by Frizz, with the same
    early return when there is nothing to do.
- An effect at its neutral value (clump 0, length 1, frizz 0) still runs and writes nothing, exactly as today.

Checks:
- **Byte-equal.** `accept_v03.py` opens each saved scene twice: with the v0.2b HDA (the last released HDA, kept
  as a test fixture) and with the v0.3 HDA. It compares output 1 (Groom) and the publish USD point by point and
  attribute by attribute: P, width, lock_id, name, group, clump_id, id, and the strand count. Zero difference,
  not a tolerance.
- **Scenes to check.** Helen sandbox scenes v004-v007 (sandbox copies, read-only), the t97 / t98 test hips
  (tilted, drawn locks, density layers), and a v0.1 scene (SCHEMA 1, through every migration).
- **Partial cook stays.** A key that changed only its encoding, not its inputs, must not recook a lock. The
  migrated key hashes the same inputs in a new form, so a scene's first cook after opening is a full cook: the
  cache is memory only, so this costs nothing new.
- **Downgrade.** A v0.3 scene opened by the v0.2b tool is refused by `migrate()`'s "newer schema" error, as
  today. Nothing is guessed.

## 5. `groom_data` and its schema

SCHEMA 8 adds one list, `effects`, bottom (first applied) to top, and `sections`, the drawn section shapes
(`[{"id", "name", "points": [[x, y], ...]}]`, a closed outline in a unit box). Everything else is unchanged.
A Section shape effect stores `params: {"keys": [{"u": 0.0, "shape": "ellipse"}, {"u": 1.0, "shape": "box", "aspect": 0.3}],
"override_mesh": false}`, where a shape is a preset name with its parameters or `"section:<id>"`.

```json
"effects": [
  {"id": 1, "kind": "clump", "name": "Clump", "on": true, "base": true,
   "opacity": 1.0, "amount": 1.0, "variation": 0.0, "seed": 0,
   "scope": "all", "group": "", "locks": [],
   "ramp": null, "field": null, "mask": [],               // mask: ids of its paint / fill layers in `masks`
   "params": {"levels": 1, "size_cm": 0.6, "tightness": 0.5, "blend": "setting:clump"}},
  {"id": 0, "kind": "tilt", "base": true, "on": true},    // the fixed Lock tilt row
  {"id": 2, "kind": "length", "base": true, "params": {"mode": "multiply", "method": "cut", "value": "setting:length_mult"}},
  {"id": 3, "kind": "frizz",  "base": true, "params": {"amplitude": 0.004, "frequency": 8.0, "value": "setting:frizz"}}
]
```

- `"setting:<key>"` means "the lock's resolved setting". Q3 decides whether that link stays visible to the
  artist or is folded into the effect.
- **Painted layers.** An effect's paint layers are `MaskLayer` rows in `masks` with `parent` = the effect's id,
  and a new `kind` value, `effect_paint` / `effect_fill`, so the density code never reads them. Their per-point
  data sits on `mask_layers` like density's. The density lists' normalisation (`_normalize`) leaves them out.
- **Orphans.** An effect scoped to locks keeps ids of locks that went missing (a mesh lock Detect no longer finds), as
  density layers do; reassigning the orphan hands them to the lock that takes its place. A lock that becomes an orphan
  keeps its own overrides, which the base effects read. A drawn lock that is DELETED is not missing: its id leaves the
  effects and the density layers that named it (v0.2b's rule for density layers; the lead, 2026-12-04), and undo puts
  it back (B2 round 7, t113 nit 4).
- **Ids** are unique within `effects`, never reused. Order in the list is the stack order.
- **Unknown kinds and fields** from a newer build are refused by `migrate()`. They are never dropped quietly.
- **One undo step for each:** add, remove, reorder (a drag), toggle, rename, and a slider drag. Each is one
  `write_data`.

## 6. Cook cost and per-lock caching

- **The stack is in the lock's key.** `lock_keys` digests, per lock, the effects that reach it: scope matches,
  and the layer is not all zero over the lock's region (a digest of the layer over the region, as density's
  `region_keys` / `mask_set` do). The digest holds their parameters, order, ramp and field. An effect that
  reaches no part of a lock is not in its key.
  - So an effect edit recooks the locks it touches. A scope-"all" effect recooks every lock, as a default edit does today.
  - A painted stroke recooks the locks under it.
  - Show influence, solo views and the effect's name are not in the key.
- **Clumps stay per lock**, as v0.1 decided: `clump_id` = lock_id x `CLUMP_ID_STRIDE` + clump. A clump level
  larger than a lock (two locks gathering into one clump) would break per-lock caching. That is question Q6.
- **Segments.** hairgen grows `max(32, ceil(length_cm ...))` segments. A curl of k turns needs about 8-12 points a
  turn to stay round, which grooming-check's `qc_maxang` / `qc_maxseg` measure. So Curl, Kink and Wave raise the
  strand's point count where they reach, by resampling only those strands before the effect. This is the main new
  cost: points scale with turns. S2 measures it on Helen and sets the rule (e.g. points per turn, with a cap).
  - **S2's rule: 16 points a turn** (`num_segments = ceil(length x turns x 16)` on strands that have fewer, Resample with
    per-primitive `num_segments`; strands the curl does not reach keep their points). 12 failed today's `sharp_mean` on
    a wide curl (r 1 cm, 0.25 turns/cm: 0.058 > 0.024) because Resample keeps the base's corners and a wide curl swings
    at each; 16 passed every curl tried. A cap per strand (400) only stops a runaway: under the rule it makes the curl
    angular and fails the segment checks, so a capped strand is reported, never silent.
  - Points then follow turns x length: on Helen 4.65x at 0.25 turns/cm, 9.3x at 0.5; 3x holds only under ~0.16 turns/cm.
- **Targets**, from the v0.2 ladder, measured on Helen in hython with medians of 5 cold cooks:
  - a migrated scene with no new effect: full cook within +3 % of v0.2b, and the same strand and point counts;
  - an edit of one effect: at most 0.2 s per lock it recooks, plus 0.1 s, as v0.2's stroke target;
  - a full groom with Curl + Kink on every lock, stated per turn density (Q16 B, the user, 2026-12-03): at Curl 0.16
    turns/cm (r 0.5 cm, 16 points a turn) on Helen, at most 2x v0.2b's cook and at most 3x the points. Beyond that the
    cost grows with turns x length and is recorded, not limited: measured by S2 at 0.25 turns/cm 4.65x points and
    ~2x cook (1.93-2.08x), at 0.5 turns/cm 9.3x points. The 0.16 point is S2's estimate from those measures (points
    scale with turns): the acceptance measures it there;
  - preview display (strand factor < 1): every effect runs, so the preview shows the look. Clump centres come
    from fewer strands in preview, as today; this difference is stated, not fixed.
- **Memory.** The per-lock cache holds the strands after the stack; a curled groom holds more points. The node's
  "Undo cache, GB" (round 3) bounds it as now.

## 7. Shot deform

- Effects are at rest. They run inside the loop, before the cache. The shot's Point Deform (input 2, captured once
  at rest) moves the shaped strands, as it moves the clumped and frizzed ones today. Nothing is time dependent,
  so a frame still costs the deform only (t56: about 1.1 s for output 1 on Helen).
- **Check.** Curls are farther from the hair mesh than straight strands, so the deform quality setting may need
  more neighbours. The check is v0.1's t56 measure (strand points against the animated mesh, every 20th point,
  sh020 / sh025): p95 must stay within 0.1 cm of the rest groom's own distance at rest. If it does not, the cause
  is traced; the limit is not loosened.
- **Gravity or wind in the shot** need a world direction after the deform and run every frame: an after-deform
  stage, time dependent, with a frame cost. Not v0.3 (Q8). Bend with axis "world down" is gravity-like at rest
  only: in the shot it turns with the head.
- **Animated scalp (input 4) and root-zone part two** are not touched.

## 8. Publish

- The publish writes full strands with every effect baked in, as it does today. The asset groom stays static.
  Karma's hair procedural is not used (v0.1, t02: Generate mode does not reproduce clump and frizz).
- `_grooming/grooming_data.json` records `effects` and the effect mask layers. `publish.json` lists the effects in
  stack order with their scope, so a later version or a review can read what shaped the hair.
- The publish always writes the whole saved stack (every effect that is on, whatever is soloed): solo is a view
  state and never reaches it. While an effect is soloed the publish says so beside the button (the same rule as
  hidden locks: a warning, and a second click goes on), since the viewport then shows less than what is published.
  (As built: `controller._publish_risks`; t113 nit 5.)
- Nothing changes in the USD layout (`/groom/<lock name>`) or in the attributes (`config.GROOM_ATTRIBS`).

## 9. grooming-check metrics

Several of today's metrics assume straight-ish strands that follow their lock. Curl and kink are meant to break
that: `kink_p95_deg`, `lock_kink_p95_worst_deg`, `lock_turned_worst`, `fold_share`, `lock_outside_worst`,
`dmax_p95_cm`, `tip_center_off_worst`.

The fix follows the tilt precedent (B6' should-fix 8): **measure what was asked, never loosen a limit.**
- **The base still meets today's limits.** The check cooks the groom twice, with the stack and with only the
  base effects. Every v0.2b metric runs on the base groom with today's limits unchanged. This keeps the lock fit
  checked whatever the stack does.
- **Each effect is measured against its own parameters**, per lock and inside its influence:

  | Effect | Metric | Limit proposed (S2 confirms on Helen) |
  |---|---|---|
  | Curl | radius and turns per cm fitted per strand (helix fit on the curled minus base strand, radius from vertices and segment midpoints, past 2x the root fade), against the set values x `w` | p95 of the relative error under 0.15 (S2: control 0.010 / 0.003; 2x radius 0.97, 1.2x turns 0.20 fail) |
  | Kink / Frizz | amplitude across the strand (per-strand p95 offset from the base, perpendicular to the tangent) and the zero-crossing rate of the offset on the frame's N axis (noise has no spectral peak) | S2: median of the per-strand amplitude ratio within 0.10 of 1 (control 0.998; 1.25x fails at 1.247); crossings per cm within 0.2 of 0.72 x frequency where a noise period has 4+ points, else not judged and said. The first proposal (p95 within 0.2; peak within one bin) failed the control: per-strand p95 spreads 0.77-1.22 |
  | Length | strand length / base length against the set factor (or set length) | p95 relative error under 0.02 |
  | Clump | strands per clump and root rms radius per level, against the set size; each level nested in the one above; clump ids unique in the groom | S2: root rms radius / size within 0.25 of 0.27 (hairclump's size is a spacing, ~a diameter: 0.28 / 0.27 / 0.26 on three levels); nesting at least 0.99 (measured 0.997-0.998) |
  | Bend | the tip's turn against `angle_deg` x `w`: down mode, its angle to down falls by min(angle, that angle); axis mode, measured in the plane across the axis | p95 error under 5 deg (S2: control 0.001; 70 for 60 reads 10) |
  | Section shape | at sampled `u`, strand points in the lock's frame against the key's shape scaled to the lock: share outside the shape, and share of the shape's area left without hair (grid cells) | outside p95 under 0.05 of the half size; bare cells under the even scatter's own share + 0.05 (S4 measures both) |
| Influence | share of moved points outside the influence (w = 0 and moved over 0.01 cm) | 0 (a leak is a fault) |
  | Influence | step at an influence edge: largest point move between neighbouring strands with near-equal `w` | traced when over 2x the effect's amplitude |
  | Segments | `qc_maxang` / `qc_maxseg` on the stacked groom (curls keep enough points) | today's limits |

- **Control and fault runs**, as t98 did for tilt:
  - **control:** the stack off gives today's numbers exactly;
  - **fault:** a curl at 2x radius, a length factor off by 10 %, an effect leaking outside its mask. Each must fail.
  - A fault too gentle to fail even with the stack off tests nothing and is not counted.
- The new metrics live in `qc_metrics.py` (the skill's script, CRLF kept). The look (`qc_capture.py` flipbooks) adds
  one view per effect: the influence colours and the hair.

## 10. Phases and what done means

These are the v0.2 gates ("How the work runs"): manager, executor, checker, the test ladder, one acceptance script
(`tests/houdini/grooming/accept_v03.py`), the GUI lock and real input only with the user's yes.

| Phase | Who / model (v0.2 table) | Does | Done when |
|---|---|---|---|
| **0 Decide** | lead + user | The open questions below, answered and written here | every Q answered in this file |
| **1 Spikes** (can run side by side) | Fable 5.2, high | **S1 stack mechanism:** feedback loop vs fixed slots on Helen; a migrated scene byte-equal; one added effect recooks only its locks. **S2 effects:** Curl / Kink / Clump levels / Bend prototypes, points per turn, cost per effect, QC limits measured. **S3 influence:** painted effect layer through the density mask code, ramp, key digests (no field: Q4). **S4 section shape:** the area-keeping map (even hair in a star, a box), mesh override, keys along the lock, the made mesh extruded from the same section on drawn and mesh locks | S1: byte-equal on 4 scenes, mechanism and cost written here. S2: each effect's parameters, cost and limits written here. S3: key rule written, one stroke recooks only the locks under it. S4: the map's spread measured against an even scatter in each preset shape; hair outside the made mesh near 0 on drawn and overridden mesh locks |
| **2 Design** | Opus 5.5 (skill `dcc-panel-design`) | Stack panel in the main direction below (the user's call, 2026-12-03): 2-3 mockups of that direction at 400 / 760 / 1100 px, UI 1.0 / 1.5. Covers the effect list (eye, solo, drag order, scope chip), the effect's parameters, the influence section (scope, layer, ramp editor), Show influence, base effects as the bottom rows (Q3). The user picks one | the user's pick written here |
| **3 Build** (parallel where files do not overlap) | Opus 5.5, high | **B1 model:** SCHEMA 8, `effects`, migration, effect mask layers, pytest. **B2 HDA:** stack in the loop (S1's mechanism), base effects byte-equal, new effects, keys, build_hda. **B3 panel:** the picked mockup, controller, adapter functions (`effects_*`), one undo step each. **B4 check:** qc_metrics effect metrics, control / fault probes. **B5 acceptance:** `accept_v03.py`. The section shape is in B2 (the effect and the made mesh) and B3 (the shape chooser and the 2D shape editor in the design's mockups) | each task: pytest green, its rungs of the ladder with files, notes in `tools/fx/grooming/CLAUDE.md` |
| **4 Self-check** | each executor | the whole ladder (unit, node, regression = byte-equal, quality, speed, persistence, interaction with real input, look) | evidence report with files; not green = not handed over |
| **5 Independent check** | a fresh checker on another model | tries to break every "done when" item below | pass / fail per item with evidence; at most 2 fix rounds |
| **6 Merge** | lead | reads diffs, runs pytest and `accept_v03.py` on the merged branch | push / PR / merge on the user's yes |
| **7 User look** | user | flipbooks of each effect on Helen, a short GUI try | the user's yes, then the release |

**v0.3 done when** (the acceptance script's items):
1. Every saved scene in section 4's list opens with the same Groom output and publish, byte for byte.
2. The artist adds, removes, reorders, toggles and solos effects. Each action is one undo step and survives
   undo / redo, save and reopen, Detect, Update regions and Publish.
3. Each v0.3 effect works on the scope, layer, ramp given to it, and does nothing outside its
   influence (leak metric 0).
4. An effect edit recooks only the locks it reaches, at most 0.2 s per lock plus 0.1 s. Full cook targets as in
   section 6.
5. grooming-check: the base groom passes today's limits unchanged, each effect passes its own metric, and the
   fault runs fail.
6. Shot deform on sh020 / sh025 meets the t56 measure with a curled groom.
7. The publish holds the effects baked in and the stack recorded. A soloed or view-only state is never published.
8. The panel's GUI steps pass with real input at UI 1.0 and 1.5 on the secondary monitor.
9. Section shape: each preset and a drawn shape lay a drawn lock's strands out in that shape, and an overridden
   mesh lock's too. The spread inside the shape is even (S4's measure). Keys along the lock blend. The made mesh
   matches the hair (hair outside it near 0). Mesh locks without the override are unchanged byte for byte.

### S1 result: stack mechanism (t102, 2026-12-03)

Run at head 8fc6797 (HDA built at 237a896, v0.2b B6') in hython. The prototypes were made on the node unlocked in
memory; the shipped HDA was not touched. Report and files: sandbox `tests/t102_s1_stack/report.md`.

**Mechanism: the feedback loop (1).** Inside the per-lock loop, a For-Each (Fetch Feedback, By Count = the lock's
`fx_n`) runs over the lock's resolved stack, with a Switch by kind inside. It replaces `clump -> strand_tilt ->
length_frizz`. Fixed slots (2) gave the same bytes at the same cost, but cap the stack (Section shape, Clump, Lock tilt,
Length + Frizz already take 4 of 12) and need a copy of every effect node per slot (~110 nodes a loop, twice with
output 1's copy), each compiling its VEX on first use.

- **How the stack reaches the loop and the key.** A node before `lock_keys` / `groom_keys` writes each lock's resolved
  stack on the keyed spines as prim attributes: `fx_n`, `fx_kind[]`, and `fx_p[]` (parameters, a fixed stride). The
  loop reads them from its `foreach_begin`.
- `cook_lock_keys` already digests every spine prim attribute. So an effect that does not reach a lock is not in that
  lock's key, with no change to the key code; S3's layer digest joins the same attributes.
- The node parm that holds the stack goes in `_KEY_SKIP_PARMS`, as `groom_data` does.
- Inside the loop, a detail wrangle reads the iteration's record, and effect nodes read their parameters from it.
- **Byte-equal: output 1, P + `GROOM_ATTRIBS` + topology, on 4 scenes.** The scenes are Helen fresh, Helen edited (t98
  `p1_edited`: moved, turned, redrawn, tilted, drawn lock), sh020 and sh025 (t79 copies, rest and frame 30 deformed).
  - Every SHA-1 equals the locked HDA's when run with `HOUDINI_MAXTHREADS=1`.
  - Same input in the same pass: 0 strands differ (118,705 / 116,542).
  - Control: without the Clump row, 110,924-118,212 strands differ.
- **Multithreaded, the old shots are not byte-stable, and the cause is hairclump::2.0's threads.**
  - Two cooks of the locked HDA differ in 10-11 locks on sh020 / sh025, by up to 0.011 cm.
  - The stack stays inside that spread.
  - Today's chain against an exact copy of itself, on the same input, differs in exactly the strands where hairclump
    alone differs.
  - Single-threaded, the whole build is byte-stable on those shots.
  - Helen fresh and edited were equal multithreaded too, except one lock (40, 2 strands, 0.0016 cm) once.
  - So `accept_v03.py`'s "zero difference" needs `HOUDINI_MAXTHREADS=1` (cold cook ~17-28 s instead of 6-13 s). Run
    multithreaded, it has to grade against the old build's own spread.
- **Recook.** A bend scoped to 3 locks (hair_back_05, hair_bang_11, hair_base_07; Helen fresh, 3 rounds):
  - each step grows exactly those 3 locks, and only their strands change;
  - add on top: 0.56-0.59 s; edit: 0.48-0.59 s; move below Lock tilt: 0.56-0.65 s;
  - remove: 0 locks, 0.23-0.28 s;
  - within the 0.7 s limit for 3 locks (slots: 0.93 s on first use).
- **Cost** (Helen fresh, output 1 cold, medians of 5, other sessions running, ±0.6 s between runs):

  | stack | cold cook, s |
  |---|---|
  | locked HDA | 5.48 |
  | today's chain unlocked | 5.53 |
  | feedback, base stack | 5.43 |
  | slots, base stack | 6.19 |
  | + bend on every lock | 5.90 (slots 5.79) |
  | + 9 no-op effects | 5.50 (slots 6.18) |

  A recook of 3 locks takes 0.25 s with any of them. A pass of the loop costs nothing measurable.
- **Not tested:** the publish USD and output 0; an empty stack (`fx_n` 0); effects other than the base three and a test
  bend; influences (S3); Section shape (S4); the stack in `groom_data` and `migrate()`; undo, save and reopen; preview
  and drag; the plan's other scenes (v004-v007, t97, a schema-1 scene).

### S2 effects: results (spike t103, 2026-12-03)

Throwaway prototypes in hython (Houdini 22.0.466, frame 0) on a sandbox copy of Helen (`helen_v01`: 61 locks, 118,622
strands, 4.21 M points, strands 12-93 cm, p50 24 cm, 0.74 cm segments), this branch's HDA, effects inside the Groom
output's per-lock loop (unlocked copy) and on the base groom outside it. Report, scripts, numbers and flipbooks:
sandbox `tests/t103_s2_effects/` (`report.md`). The machine was shared with S1, S3, S4 and session 055 (CPU 13-100 %):
timings are ratios to a base cooked in the same stretch, with the load written beside them.

- **Parameters as they should be** (section 2's table is updated): Clump = one hairclump per level (Clump Within
  Clumps), not Fractal Clumping; Curl acts per clump, not per strand, with `phase_random`; Kink's amplitude is the
  offset the artist gets (noise x 2.18) and its frequency is limited to the strand's points by default; Bend "down"
  turns each segment toward down about its own axis, with a soft approach (a hard stop hangs the lock flat).
- **The look decides Curl's design.** A helix per strand with a random phase passes its metric and reads as fuzz at
  every frequency (flipbooks `look/sheets/backclose_curl.png`). Hair Clump's Curling at blend 1 gives ringlets: a
  clump's strands follow one curled centre. A phase shared per clump at the lock's blend 0.2 shows only loose waves.
- **Points per turn: 16** (section 6). 4-8 are polygonal to the eye and fail `sharp_mean`; 12 fails it on a wide curl.
- **Cost per effect** (cold full cook of the Groom output, x base in the same stretch): Kink 1.06-1.18 on today's
  points; Bend 1.10 (quiet; 3-7 ms in a profile); Clump chain 2 / 3 levels 1.02 / 1.13-1.28; Fractal 3 iterations
  1.12-1.56; Curl 0.25 turns/cm 1.55-1.71 at 12 points a turn. Guide Process Frizz and Bend cost what base does.
  Points, not VEX, are the cost: Curl's Resample is the one heavy new node (1.35 s self in a profile).
- **The plan's limit test, Curl 0.25 turns/cm (r 0.5 cm) + Kink on every lock, at 16 points a turn:** Curl + Kink took
  18.3 s in all three rounds, against bases of 8.8 / 9.5 s cooked between them (CPU 25-49 %): **1.93x and 2.08x, at
  the 2x limit, not clearly under it** (the round whose base caught a load spike, 14.6 s, is not counted); **points
  4.65x, over the 3x limit.** At 12 points a turn: 1.51-1.69x and 3.50x points. The user then stated the limits per
  turn density (Q16 B): 2x cook and 3x points hold at 0.16 turns/cm; 0.25 turns/cm is recorded as measured.
- **QC metrics on Helen** (section 9's table is updated): Curl and Bend confirmed as proposed; Kink and Clump re-based
  on what the control measures, at the same or a tighter tolerance; each fault fails (Curl 2x radius, 1.2x turns;
  Kink 1.25x and 1.5x amplitude; Bend 70 for 60). Kink's 2x frequency moved the crossing rate 0.52 -> 0.87 at today's
  points, where the proposed metric does not judge it; it was not run on resampled strands, where it does. Leak: `amount` 0.5 leaves 49.5 % of
  strands untouched to the byte (not resampled). No effect moved a root. Today's `sharp_mean` and `zigzag` cannot
  judge a kinked groom (0.055 and 0.19-0.59 against 0.024 and 0.15): they stay on the base groom only, as section 9
  says; `kink_p95` and `maxseg` held on every stacked groom at 16 points a turn.
- **Not tested** (the report lists all): effects in S1's stack with S3's layers and ramps (all runs scope "all", the
  1.5 cm root fade as ramp), the per-clump Curl itself (only its phase per clump), the soft gravity, shot deform
  (t56), `qc_metrics.py` itself on effect grooms (the spike used a numpy copy of its strand formulas), preview,
  drawn / tilted / edited locks, medians of 5 on a quiet machine.

**Q16 (from S2): the Curl limits. Decided: B (the user, 2026-12-03).** Points follow turns x length, so the "3x
points" limit fails for any real curl on Helen's long hair, and the "2x cook" limit is met only just. Options:
- A. Keep both limits as they are; Curl over 3x points warns in the panel and grooming-check reports it.
- B. State the limits per turn density: at most 2x cook and 3x points at 0.16 turns/cm on Helen, cost growing with
  turns x length beyond (measured: 0.25 -> 4.65x points, ~2x cook; 0.5 -> 9.3x points).
- C. Lower the points rule to 12 a turn, smoothing the base before resampling to keep corners in limit (not measured).

*Decided: B.* Section 6's target and the acceptance's item 4 read the limits at 0.16 turns/cm; denser curls are
measured and recorded with their cost, not failed. The 0.16 point is estimated from S2's measures at 0.25 and 0.5:
the acceptance measures it.

### S3 influence: result (2026-12-03, sandbox `tests/t104_s3_influence/`, `report.md` there)

Done: the key rule below, and one stroke recooks only the locks under it. A hython prototype on Helen (HEAD
`8fc6797`, 61 locks, 118,705 strands, at rest, frame 0, no shot frame) put into the node in memory only: the effect's
painted layer stored and painted by the density code as it is (`mask_stroke`, `read_masks`, `MaskData.mask_of` =
`logic.mask_stack`; a density layer kept off stood in for `effect_paint`), a Python SOP `fx_read` after `mask_read`
(layer per scalp point and each lock's key part), `cook_lock_keys` wrapped, and in both per-lock loops a Switch on the
lock's `fx_on` then two wrangles (the layer at the strand's root by `xyzdist` + `primuv` on the lock's region; w =
root weight x ramp(u along the strand), a noise offset as a stand-in shape effect).

**Key rule.**
1. A lock no effect reaches keeps today's key byte for byte (a scene whose effects reach nothing recooks nothing).
2. An effect reaches a lock when it is on, its opacity is over 0, its scope takes the lock, and its layer is not 0
   on every point of the lock's region prims (no painted layer = 1 everywhere: every lock in scope).
3. For each effect that reaches the lock, in stack order, the key gets a digest of its parameters (kind, params,
   opacity, ramp, amount / variation / seed, field slot; not name, solo, Show influence or scope: scope only decides
   whether the lock has a part) and a digest of its layer (mask stack x opacity, float32) over the points of the
   lock's region prims, the point table density's digest uses (`_region_tables()["points"]`).
4. Order is the relative order of the effects that reach the lock: moving an effect past others that do not reach
   it must not change its key (not measured: one effect only).

**Numbers** (41 steps, each judged against the locks owning skin whose value changed, counted by the acceptance's own
owner table): every step recooked exactly those locks, output 1 grew nothing, every other lock kept its output-1
bytes, a key going back (undo, redo, scope narrowed, effect off) got that state's bytes from the cache, and strands with
root weight 0 moved 0.0 cm (leak limit 0.01 cm).
- 24 strokes on 8 places: 3-35 locks, 0.23-1.84 s, all within 0.2 s a lock + 0.1 s (3 locks 0.23-0.29 s, 6 locks
  0.38-0.63 s, the crown whorl's 35 locks 1.84 s). Erase where nothing is painted, rename, a stroke outside the scope:
  0 locks, under 0.03 s. Undo / redo of a stroke: 0 locks, 0.02-0.04 s. A ramp or amplitude edit: the 50 reached
  locks, 3.3 s (limit 10.1). Scope all -> one lock: 0 grown, 49 keys back to their cached state, 0.04 s. Effect off:
  all 61 keys and bytes as before the prototype.
- Key work: `fx_read` 3-6 ms an edit, the wrapped keys under 1 ms.
- A recooked lock costs what a density stroke's lock costs: it regrows whole (automatic roots from the cache). The two
  effect wrangles 25 ms on 6 locks (16,425 strands); plain regrow vs with the effect, medians of 3: 6 locks 0.63 /
  0.54 s, 35 locks 2.37 / 1.75 s, 61 locks 4.34 / 3.99 s (noise of a loaded machine).
- For B2: never `primarclen` per point for u (O(n) a call): 1.8 s of 2.3 s on those 6 locks, and with it 6 of 24
  strokes missed the limit. Take u from a running length kept per strand (or `curveu`).

Not tested: several effects (stack order, reorder, solo), group scope, fill layers and other blend modes, `amount` /
`variation`, an effect over density layers on the same lock, the `effect_paint` kind, save / reopen, Detect, Update
regions, publish, output 1's loop actually cooking an effect (its keys always found the display's strands), preview,
drag, Fit lookup off, Shot deform, GUI. Timings ran beside other spikes' hython (CPU 23-47 % before runs).

### S4 result: section shape (spike t105, 2026-12-03)

Report and files: sandbox `tests/t105_s4_section/report.md`. The prototype ran in hython 22.0.466 on Helen at
frame 0, in a sandbox copy of the B7' node (branch `claude/grooming-v02b-b7-4cff45`, 9d93187, made mesh item 14).
The effect sat between `strand_tags` and `clump`, and its made mesh beside MADE_MESH. Test locks:
- two drawn locks (283 / 486 strands, 20 cm, 2.0 x 1.2 cm);
- hair_back_05, hair_base_07 (a wide cap) and hair_bang_11, with Override mesh.

Clump was 0 for the shape measures.

**How the map works (proposed for B2):**
- A shape is its polar radius R(theta) at K rays (128 in VEX). Keys blend by lerping the K-ray tables.
- Each strand's (fit_s, fit_t) is first re-ranked in polar form, inside root_spread's own u0 strips: theta is the
  angle rank, rho is the square root of the distance rank inside sqrt(m) angle sectors, with a golden offset per
  strip.
- The point then goes to the shape by area: theta re-spaced by the cumulative int R^2, the radius rho x R. This is
  exact: area shares are within 1.7 % on a 400^2 grid.
- The re-rank is needed. root_spread ranks one axis at a time, so a footprint leaves the square's corners empty.
  Without the re-rank, bare cells run 0.17 over an even scatter on hair_base_07.
- The plain radial stretch the plan rejected: cv 0.77-0.88 on a star / drawn shape, against 0.33-0.41.
- P_target is the shape's place in the spine's frame at the point's u along the lock, sized by the made mesh's
  section box (Q14). The root fan is re-aimed at the new join point: `(root - P_shape(u0)) x (1 - smooth(0,
  fit_blend, u))`.

**Spread on Helen** (bare cells minus an even scatter of the same count, worst of stations 0.3 / 0.5 / 0.7 / 0.9,
cells of 4 strands; drawn_1, drawn_2, back_05, base_07, bang_11):

| case | bare minus even, the five locks |
|---|---|
| ellipse | -0.003, -0.011, +0.006, +0.036, -0.015 |
| box (roundness 0.2) | -0.003, -0.002, +0.009, +0.029, -0.019 |
| diamond | +0.021, +0.035, +0.009, +0.041, -0.020 |
| star 5 / 0.45 | +0.008, -0.002, +0.017, +0.033, +0.013 |
| drawn outline | -0.005, +0.007, +0.013, +0.042, -0.003 |
| keys: ellipse -> flat box, aspect 0.3 | -0.007, +0.005, +0.014, +0.047, +0.012 |

- All are within the proposed limit (even + 0.05).
- Outside the shape, p95: 0.000 except hair_base_07's root fan (below).
- Today's drawn locks already fill their box evenly (-0.006 / +0.031). So "ellipse" is a new look for drawn locks;
  today's matches the made mesh's box.

**Made mesh** (3D inside test, 2 mm margin, points past 0.2 of the lock):
- With w = 1, every shape and the keys give hair outside **0.0** on both drawn locks and on hair_back_05 /
  hair_bang_11.
- hair_base_07 gives 0.05-2.5 %, all of it its **root fan**: strands join the cap late, and when the join point moves
  to a star tip, the fan crosses the gaps between tips. Past the fan it is 0.0 too. Today's made box with today's
  hair: at most 0.13 %.

**Controls.** Byte-equal: an empty table, a mesh lock without Override mesh, and amount 0.

**Cost.** +0.61 s on 332 k points (1.8 us a point); the five locks' loop doubles. That is the prototype's per-point
table rebuild. Per strand it should be far cheaper; **not measured**.

**Q13: decided D after S4, outer envelope (the user, 2026-12-03).**

The lock's mean weight (A) does not hold the hair when w varies across strands:
- amount 0.5: 4.1 % outside on hair_back_05, 17.7 % in a tenth of hair_base_07;
- a ramp: up to 1.3 % outside, 29 % in a tenth.

So the user changed Q13 to D (the outer envelope). Measured with it, the star at amount 0.5 / with a ramp 0 -> 1,
3D inside test, 2 mm margin (`out/env/s4_env.json`):

| made mesh | hair_back_05, past 0.2 | hair_base_07, past 0.2 / past its root fan | drawn locks, hair_bang_11 |
|---|---|---|---|
| lock's mean weight (A), amount 0.5 | 4.19 % | 1.29 % / 1.05 % | 0-1.06 % |
| outer envelope (D), amount 0.5 | **0.07 %** | **0.04 % / 0.15 %** | 0 |
| outer envelope (D), ramp | **0.00 %** | **0.04 % / 0.24 %** | 0 |
| today (no effect, the made box) | 0.13 % | 0.04 % / 0.31 % | 0 |

**How much bigger than the hair the envelope gets.** Every preset is sized to the same section box (Q14), and all of
them lie inside today's box. So with a partial weight the envelope IS today's made box (measured 0.998-1.000 x its
area on the five locks), and the mesh shows no sign of the shape. Its area over the shape's:
- ellipse 1.27x;
- box (roundness 0.2) 1.01x;
- diamond 2.0x;
- the drawn outline 2.21x;
- star 5 / 0.45 3.02x.

Where the strands with w = 1 lie, a share of the mesh holds no hair: for the star, up to two thirds of the section,
between its points. Only an aspect key larger than the lock's thickness makes the envelope bigger than today's box.

**For B4 (section 9's Section metric):**
- Skip the root fan. A station cannot tell fan points after the cache (fit_u0 / fit_blend are dropped): keep the
  strand's join u for the check, or measure only strands joined before the station.
- Measure the stack up to Section (Clump at weight 0). Clump 0.2 on its own gives +0.145 bare cells and outside
  p95 0.23.
- With both, the proposed limits hold with margin.

**Flipbooks** (OpenGL ROP from hython, one render per process: a second render in one session segfaults):
`out/flip/sections.png` (section cuts of the 5 locks x 10 cases) and `out/flip/side.png`.

**Not tested:**
- output 1's loop, the publish, the shot deform;
- painted layers;
- tilt and flipped locks;
- partial-cook keys;
- the remaining Helen locks;
- strand corners after the effect;
- GUI.

### Design: three mockups for the user's pick (t107, 2026-12-03)

Throwaway Qt in the sandbox (`tests/t107_v03_design/`, `report.md` there), on the shared palette, the grooming sheet
and roles, offscreen at 400 / 760 / 1100 px and UI 1.0 / 1.5 in three states (Curl selected, Section shape selected,
a lock selected). Every mockup has the same rows and parameters; they differ in where the stack sits beside the lock
list and Settings.

**Shared by all three:**
- **Stack rows:** eye, S (solo), kind icon, name, scope chip, opacity, grip. Base effects are at the bottom: Section
  shape (padlock), Clump, then the Lock tilt divider, Length and Frizz. Mask rows sit under their effect, with blend
  and opacity.
- **Add menu:** Clump levels, Curl, Kink, Frizz, Length, Bend, then paint or fill mask. Section shape is greyed in it:
  it is always at the bottom.
- **Parameters:** every effect's own, then Opacity / Amount / Variation / Seed, then Influence (Scope, Masks, the ramp
  along the strand).
- **Curl cost (Q16 B):** a points bar with a 3x tick and an amber sentence that names the 0.16 turns/cm target. A curl
  denser than that is never refused.
- **Section shape:** keys along the lock, a preset strip and the star-shaped outline editor (Q11 check shown). Also
  Aspect, Override mesh, and a line each for per lock (Q10) and the made mesh (Q13 D). Lock settings gain a Section
  row.
- **Influence view:** Color by "Influence: <effect>" in the top bar (view state).
- **Today's frame:** the mockups sit in today's panel at d645b87 (v0.2b B7'). It has the Tool bar, and the Edit points
  strip with Reset tilt and Width × / Thickness ×. Settings include Lock thickness min, and the Section row goes under
  them. Paint paints an effect's mask too.
- **Narrow strip:** at 400 px with Edit points on, the strip takes three lines above the stack, in every mockup.

**The three:**
- **A, Effects tab.** Locks and Effects are two tabs over the left pane, and the properties show the selection. The
  layout is the same at every width. A lock's properties list the effects on it.
- **B, One tree.** Effects is the first branch of the lock tree, as density layers are. Its cost: the stack pushes the
  locks down, and one set of add / delete buttons serves two kinds of rows.
- **C, Two lists.** Locks, Effects and properties side by side at 1100 px, Locks over Effects at 760, A's tabs at 400.
  Each list marks what the other's selection reaches. Its cost: compact properties when docked, and three layouts by
  width.

Designer's recommendation: **A**, carrying the selection across tabs so the Effects tab dims effects that do not reach
the selected lock (from C).

Checks:
- Grabs: 54 PNGs with 0 targets under 24 px and 0 overflow.
- Contrast: 25 of 26 pass. The one failing pair is the known DIM off row.

*The user's pick: A (2026-12-03), with C's idea.* The selection carries across the Locks and Effects tabs: with a lock
selected, the Effects tab dims the effects that do not reach it ("not here").

For B3, the build: at 400 px with Edit points on, the Edit points strip takes three lines above the stack. The panel
has to handle that case so that the stack keeps usable room.

**Added to B3 by the user (2026-12-03): Edit points' fourth handle mode, "Section".** Beside T / R / E it holds the
section edits: tilt and the per-handle width / thickness. In Section mode Houdini's xform handle hides and the section
controls show; in T / R / E they hide, so nothing overlaps (B6' / B7' special-cased it: the 16 px gizmo-centre rule,
grips moved off the ring, grips hidden end-on). The HUD names the mode as it does for T / R / E. The user also asked
for tilt to be EASIER to control.
- **Why it is hard now** (read from `grooming_points_state.py` / `points_view.py`): the ring is ~24 px in radius
  (`RING_PX` 2 x half the 24 px disc) with a 6 px hit band, shares those pixels with Houdini's handle (no ring within
  16 px of its centre) and four grips (5 px hit); seen edge-on it is a thin ellipse and the dial reads the angle about
  the centre, so a drag along it turns a few degrees (B5'); several picks each have their own ring to aim at.
- **Key: U** (proposed). Checked against Houdini 22.0.466's own defaults (`config/Hotkeys/HotkeyDefaultBindings.json`)
  in the contexts that apply while the state and its xform handle are on (h, h.pane, gview, gview.state(.sop),
  gview.handle(.xform), gview.model(.sel), selmode): free and not used by MONO Grooming are B, I, L, O, U, Z; U sits
  with T / R / E / Y on the top row. Y is Houdini's handle cycle and W its wireframe toggle (kept). The user's
  `hotkeys.pref` keeps the default "Houdini" keymap with no overrides. `[` / `]` are free too (proposed for falloff).
- **Control schemes, mockups for the user's pick** (sandbox `tests/t110_v03_b3/section_mode/`, `boards/`, UI 1 / 1.5):
  - **A, drag anywhere** (recommended): a click picks, a drag ANYWHERE turns the picked handles (a virtual slider, 2 px
    a degree, the angle at the cursor), Ctrl 15 deg steps, Shift width x, Ctrl+Shift thickness x, digits + Enter type a
    value, `[` / `]` falloff to neighbouring handles. No target to aim at; works the same edge-on. Cost: in Section mode
    an LMB drag no longer boxes handles (T / R / E keep it).
  - **B, screen dial**: each picked handle gets a ~58 px dial drawn face-on with its real section inside; drag the rim,
    squares width, dots thickness. Direct, never edge-on, but one target per handle and dials overlap on close handles.
  - **C, ladder**: an MMB press opens Houdini's ladder at the cursor (Tilt 1 / 5 / 15 deg, Width x, Thickness x,
    Falloff), drag sideways on a row. Precise and familiar from parms, but a gesture to learn, and MMB in the viewport
    is otherwise Houdini's.
  The pick is the user's; the control is built after it (B3), then real-input GUI steps with the lead's yes.

  *The user's pick: A (2026-12-04).* Built in B3 (see "B3 panel: Section handle mode, built" below). One change from the
  mockup: a typed value goes to the panel's Tilt field (Edit points strip), not digits in the viewport: Houdini's
  default keymap binds 1-5, 7 and 9 to selection modes in the viewer, and those run before a state sees the key (t96).

### B1 model: result and contract for B2-B4 (2026-12-03, branch `claude/grooming-v03-b1-model-e131c0`)

Files: `tools/fx/grooming/effects.py` (new, pure, numpy only where tables are made), `model.py` (SCHEMA 8),
`config.py` (block "v0.3 effects stack"); pytest `tests/test_grooming_effects.py` (22 tests); full pytest 1580 passed,
3 skipped. No HDA, adapter, panel or `qc_metrics` change.

**Two choices B1 made that the lead should confirm with the user** (both keep a migrated scene byte-equal):
- **The `section` setting's built-in is `"auto"` (today's section), not "ellipse".** Q10 says built-in (ellipse), but
  S4 measured that today's drawn locks fill their section BOX, not an ellipse. An ellipse built-in would reshape every
  drawn lock of a migrated scene (t97 / t98 hips). "ellipse" is a preset the artist picks. To follow Q10's letter,
  change `effects.section_auto()`; drawn locks then change on migration.
- **Numbers the v0.2b node parms held stay in their units:** `clump.levels[].size` and `frizz.amplitude` in scene
  units, `frizz.frequency` in cycles over the whole strand (`length_frizz` uses `u * frizz_freq`), so B2 passes the
  network the same floats. New effects use cm (`_cm`, `turns_per_cm`, `frequency_x` / `_y` per cm).
  The plan's JSON sketch (`size_cm`) is not what is stored.

**Contract (field names and functions B2-B4 build on):**
- `groom_data` schema 8: `effects` (list, bottom = first applied), `effect_id_high`, `sections`, `section_id_high`. A
  scene of schema < 8 migrates (`model.migrate(raw, legacy)`); a newer one is refused as before.
- An effect (`effects.Effect`, stored by `asdict`): `id`, `kind`, `name`, `on`, `base`, `opacity`, `amount`,
  `variation`, `seed`, `scope` / `group` / `locks` (config.MASK_SCOPES, as a density layer's owner), `ramp`, `field`
  (always None in v0.3, Q4), and `params`. `solo` and the sketch's `mask` are read and ignored. A mask is not stored
  on the effect: it is the MaskLayer rows that name the effect as `parent`.
- Kinds `config.EFFECT_KINDS`: section, clump, tilt, length, frizz, curl, kink, bend. Base effects
  (`EFFECT_BASE_KINDS`, fixed ids `EFFECT_BASE_IDS`: tilt 0, clump 1, length 2, frizz 3, section 4; added effects from
  5, ids never reused) are always there, one each, never removed. A new or migrated stack is `section, clump, tilt,
  length, frizz` (`EFFECT_BASE_ORDER`). Section shape is pinned at index 0 (Q12). Lock tilt is always on, carries no
  influence, and moves like any row. The Add menu kinds are `EFFECT_ADDABLE`.
- Params per kind: `effects.default_params(kind, base)`. The stored keys are `effects.PARAM_KEYS[kind]`.
  - clump: `levels` [{size (scene units), tightness, profile ramp}] 1-3, `blend`, `stray_amount`, `stray_rate`,
    `preserve_length`, `crossover`.
  - length: `mode` (multiply / set / add / subtract), `method` (cut / scale), `value`, `random_min` / `random_max`,
    `cull_below_cm`.
  - frizz: `amplitude` (scene units), `frequency` (over the strand), `random_frequency`, `tip_bias` (1 = today's
    linear growth), `value`.
  - curl: `radius_cm`, `turns_per_cm`, `direction` (strand / axis), `axis`, `phase_random`, `radius_ramp`,
    `turns_ramp`.
  - kink: `amplitude_cm` (the p95 offset), `frequency_x` / `frequency_y` (per cm), `limit_frequency`.
  - bend: `angle_deg`, `axis` (down / lock_width / lock_thick / random), `start`, `stiffness` ramp.
  - section: `value`.
- Links: a base effect's `params` hold `"setting:<key>"` (Q3): clump `blend` -> `clump`, length `value` ->
  `length_mult`, frizz `value` -> `frizz`, section `value` -> `section`. Only base effects link. An added effect holds
  numbers.
- Ramps (influence `ramp`, param ramps): `{"unit": "share" | "cm", "keys": [[u, v], ...]}`, 2-32 keys, v 0..1, or
  None (1 all along). `effects.ramp_at(ramp, u_share, length_cm)` is linear and held past the ends, as S3's VEX.
  `effects.influence(...)` is the product of section 3 (Q5 A).
- Effect masks: MaskLayer kinds `config.EFFECT_MASK_KINDS` (`effect_paint`, `effect_fill`), `parent` = effect id, ids
  from the same counter as density's (`mask_id_high`), per-point data under the same `mask_<id>_v / _a` names.
  `GroomData.effect_masks(eid)`, `add_effect_mask`, `move_effect_mask`, `remove_mask`. `mask_layers` /
  `density_layers` never return them. `has_layers()` does, so `grooming_masks.publish_masks` carries their paint.
  A mask with rows blends from black (`logic.mask_stack`, reading effect_paint as paint). An effect with no rows is 1.
  `model.PAINT_KINDS` / `FILL_KINDS` list both families.
- Edits (each one `write_data` = one undo step, `config.UNDO_EFFECT` names):
  - `add_effect(kind, index=None, name="", **fields)`: None = top; never under Section.
  - `remove_effect(id)`: returns its mask ids; a base raises ValueError.
  - `move_effect(id, index)`.
  - `set_effect(id, **fields)`: `params` merged; cleaned as stored data.
  - `base_effect(kind)`, `effect(id)`.
- Per lock:
  - `GroomData.lock_stack(lock_id, solo=())`: `effects.LockEffect` rows with the links resolved. They are what runs
    from the data alone (`effects.runs_on`): on, opacity and amount > 0, in scope, soloed when any is. Lock tilt runs
    only on a tilted lock and always, solo or not. Section runs where it moves strands: a drawn lock, or a mesh lock
    with `override_mesh`, and a shape other than auto.
  - `effects_on(lock_id)`: scope and eye only, for "not here" in the Effects tab.
- Keys (S3): `effects.reaching(stack, layer_digests)` and `effects.lock_key(parts)`.
  - `layer_digests` maps each masked effect id to the digest of its layer over the lock's region points (the float32
    mask x opacity, as S3), or `""` when that layer is 0 there. It raises KeyError for a masked effect left out.
  - `lock_key` returns `""` when nothing reaches the lock, so the key stays today's.
  - The effect digest (`LockEffect.digest`) holds kind, resolved params, opacity, amount, variation, seed, ramp and
    field. It does not hold name, scope or solo.
  - The base stack reaches every lock. So a migrated scene's keys change once (section 4: one full cook after
    opening), unless B2 leaves base-only parts out.
- Section shape (Q10):
  - The setting `section` lives in `overrides` / `defaults` as a dict, Q10's typed exception: `{"keys": [{"u",
    "shape", ...}], "override_mesh": bool}`.
  - A shape is `"auto"`, a preset with its parameters (ellipse; box `roundness`; diamond; star `points`, `inner`), or
    `"section:<id>"`. A key may carry `aspect` (thickness / width).
  - `GroomData.resolve(lid)` gives numbers only. `resolve_section(lid)` follows the chain. `source_of(lid,
    "section")` works as for numbers. A key naming a missing outline reads as auto.
  - `model.numeric(overrides)` gives the numbers alone. **B3: `controller.py` ~473 lists `o.overrides.items()` with
    `_fmt` and `SETTING_LABELS[k]`: it must skip `section`.**
- Drawn outlines: `GroomData.sections` [`Section(id, name, points)`], `add_section`, `set_section_points`,
  `remove_section` (refused while named: `section_users`), `section_outlines()`. `effects.outline_problem(points)`
  says why the editor refuses one: 8-64 points, inside the unit box, not through the centre, star-shaped (Q11).
- Shape tables (S4): `effects.key_table` / `section_tables` / `table_at` (keys lerped, aspect lerped, None takes the
  other side), `box_table` (today's section), `r_at`, `area`, `cum_area`, `polar_rank`, `area_map` (exact: between
  rays R^2 is linear, one model for all of them), `scaled_table`, and `outer_envelope(R_shape, R_base=box, sy)` for
  Q13 D. SECTION_RAYS 128 = S4's VEX.
- Curl / Kink / Clump (S2, Q16 B):
  - `curl_segments(length_cm, turns_per_cm, segments)` -> (segments, capped): 16 a turn, at most 400 points, and
    capped is reported.
  - `curl_turns_max(params)`, `curl_points_ratio(lengths, segments, turns)` (the panel's bar), `curl_over_target`
    (0.16 turns / cm).
  - `kink_frequency(f, segment_cm, limit)`: 1 / (2.7 x segment), "~0.5 per cm at 0.74 cm".
  - `kink_frequency_judged` (4 points a period), `kink_noise_scale` (x 2.18).
  - `clump_level_warns(size_cm, density)` (4 strand spacings).
- Migration 7 -> 8 (`migrate(raw, legacy)`, `GroomData.from_json(text, legacy=None)`): the base stack with the node's
  `clump_size` / `frizz_amp` / `frizz_freq` (`model.legacy_parms`, defaults when not given), every lock's settings
  untouched. **B2: keep those three parms (hidden) on the HDA so an old hip's values exist to pass, and pass them
  wherever an unmigrated `groom_data` is read for the network.** Unknown effect kinds or fields of a stored schema 8
  stack raise `effects.NewerEffect` (a ValueError). Garbage (wrong types, NaN, missing base effects, duplicates,
  masks of lost effects, bad outlines, bad section settings) is cleaned without raising (400 random stacks in pytest).
- For B2 / B3, outside B1's files (found while reading, not changed):
  - `grooming_masks._write` keeps only `kind == "paint"` layers' data when it writes `mask_layers`, so an effect's
    paint would be dropped on the next layer write.
  - `PaintSession` and `publish_masks`'s "painted" also test `== "paint"`.
  - Use `model.PAINT_KINDS`.

**Not tested by B1:** anything in Houdini (no hython run; byte-equal of a migrated scene is B2's; no network reads these
fields yet); the S3 digests against the network's own key (only the rule is ported); the `amount` pick per strand
(a VEX `rand`, left to B2: S2 used `rand(set(lock_id * 7919 + primnum, seed, 1)) < amount`); `area_map` against S4's
VEX output (ported from `s4lib.py` and tested on its own: wedge shares within 0.004, half the points inside 1/sqrt(2));
`polar_rank`'s golden offset per root_spread strip (B2's); the outer envelope on a real lock (S4 measured it); a panel
reading any of this; undo of an effect edit.

### B2 HDA: result (2026-12-03, branch `claude/grooming-v03-b2-hda-c512be`, sandbox `tests/t109_v03_b2/`)

Files: `tools/fx/grooming/effects_net.py` (new, pure: a lock's stack as arrays), `apps/houdini/grooming_fx.py` (new: the
HDA's `fx_read` / `fx_stack` Python SOPs, `set_solo`), `build_hda.py` (the stack in the per-lock loop, the effect VEX,
the made mesh's section ring, hidden `fx_solo`, the v0.2b clump / frizz parms hidden), adapter (keys, `read_data`
with the legacy parms, OnLoaded clears solo), `grooming_masks` (effect paint read and kept), `otls/mono_grooming.hdalc`
rebuilt. pytest `tests/test_grooming_effects_net.py` (14 + 1 needing hou); full suite 1594 passed, 4 skipped. The
notes are in `tools/fx/grooming/CLAUDE.md` ("v0.3 effects stack, B2 network"). No panel, controller or `qc_metrics`
change.

**How it is built** (S1's mechanism): `fx_stack` writes each lock's stack on its keyed spine (`fx_n`, `fx_kind`,
`fx_p` 32 floats an effect, `fx_s` hairclump's numbers as text, `fx_r` ramps, `fx_sec_*` section tables, `fx_key`);
the loop runs a feedback For-Each of `fx_n` passes with a Switch by kind (`effects_net.KIND_CODES`). Its key part
(`fx_key`, B1's `lock_key` over what reaches the lock) is added after the automatic roots' key. `fx_read` writes each
masked effect's layer per scalp point and its digest per lock (S3). Effects whose numbers move nothing
(`effects_net.acts`: Frizz 0, Length x1, amplitude 0, 0 deg) are neither run nor keyed. Solo: the display runs the
soloed stack, output 1 and publish the whole one (`gfx_*`). Base Section with "auto" never runs. New effects follow
S2 / S4: Curl per clump (frame and phase from the finest clump id, 16 points a turn, cap 400), Kink (x 2.18, frequency
limited to the strand's points), Bend (soft approach to down; lock axes; random), Clump 1-3 levels (hairclump per
level, Clump Within Clumps), Length modes / methods / random / cull, Frizz `random_frequency` / `tip_bias`, Section
shape (polar re-rank, area map, keys, Override mesh). The made mesh takes a 128-ray ring on a reshaped lock: the
shape where every strand takes it whole, else the outer envelope (Q13 D).

**Numbers** (hython 22.0.466 at HEAD of this branch, `report.md` and `out/` in the sandbox):
- **Byte-equal, output 1** (P + GROOM_ATTRIBS + topology, SHA-1, `HOUDINI_MAXTHREADS=1`): sh020 and sh025 at rest and
  at frame 30 deformed: the v0.2b build's hash in every run of both builds (2 runs of v0.2b, 3 of this one). Helen fresh and Helen
  edited: **the v0.2b build itself is not run-stable single-threaded**: Helen fresh gave 3 hashes in 3 runs, Helen
  edited 3 in 5, in the same locks where compared (13 15 17 20 44 47 51 52 53, and 59). This build gave 2 hashes on
  Helen fresh (5 runs) and 1 on Helen edited (6 runs), each one the v0.2b build also gave; every other lock is equal in
  every run. So "zero difference" holds on the shots; on Helen it holds against the old build's own spread, not run
  for run.
- **Recook** (Helen fresh, display at full hair, the v0.2 stroke measure; output 1 then shares the strands): each
  edit grew exactly the locks it reaches, and those were the locks whose output-1 bytes changed. Kink alone on
  hair_back_05 0.29 s, Length alone 0.24 s (limit 0.3; a plain setting edit of that lock: 0.21 s v0.2b, 0.21-0.27 s
  now); Bend 0.16, Clump 3 levels 0.24, Frizz 0.10 s on one lock; Curl on 3 locks 0.49 s, its radius edit 0.39 s
  (limit 0.7). **Over the limit:** an effect edit on a lock that also carries a Curl (Kink 0.35 s, Length 0.49 s on
  hair_back_05, limit 0.3): the curled lock has ~3x the points. Back to the base stack: every lock's bytes as before.
  A base Frizz amplitude edit on Helen (frizz 0): 0 locks. Solo of one effect: output 1 unchanged, the display
  regrows every lock (3.1 s: the base effects stop running while another is soloed). fx_stack costs ~11 ms an edit.
- **Painted mask** (a Curl, a hard disc of 1.5 cm on the crown): 34 locks grown, display 2.38 s (limit 6.9). Leak 0:
  no strand whose root reads layer 0 (xyzdist + primuv on its lock's region prims, as the loop reads it) moved over
  0.01 cm (118,678 strands judged); none with a layer over 1e-3 stayed.
- **Cost, Q16 B** (Helen fresh, cold output 1, medians of 5, quiet machine): Curl 0.16 turns/cm r 0.5 cm + Kink on
  every lock: **1.77x** the cook (6.50 -> 11.53 s; limit 2x) and **2.87x** the points (4.18 M -> 11.99 M; limit 3x).
- **Section shape and the made mesh** (Helen edited: drawn_01 and hair_back_05 / hair_bang_11 with Override mesh;
  points past 0.2 of a strand, 3-ray vote, 0.2 cm margin): hair outside the made mesh 0-0.024 % per lock for star,
  ellipse, box, diamond and keys ellipse -> flat box (w = 1: the shape ring), 0-0.003 % for the star at amount 0.5
  (the envelope). Today's made box with today's hair: 0-0.81 %. Back to auto: every lock byte-equal.
- **Shot deform** (t56 measure: every 20th strand point's distance to the animated hair mesh, p95, frame 30 against
  the same groom at rest): sh020 base -0.0004, Curl + Kink +0.0002 cm (pass). **sh025 fails with a curl**: base +0.067,
  Kink +0.072, Curl +0.134, Curl + Kink +0.132 cm (limit 0.1). Traced: the change comes from sh025's back locks, which
  already move off their mesh in the base groom (hair_back_13 / 14 / 01 / 16 / 04: +0.32 to +0.57 cm p95 per lock); with
  the curl the same locks move by about as much (+0.21 to +0.65) and, their curled points being the groom's farthest,
  they set the groom's p95 (hair_back_20 is the exception: +0.13 against +0.01). The deform is v0.2b's piece deform,
  not changed here; the limit is not moved.

**Cache attributes for grooming-check** (the lead's call for B4, 2026-12-03): the per-lock cache keeps prim
`fit_blend` and, with a Clump of 2-3 levels, prim `clumpid2` / `clumpid3` (`build_hda.CACHE_KEEP_ATTRIBS`;
`lock_clean` no longer drops them). Output 1 (`groom_attribs`) and the deforms' capture loads keep the contract only.
Measured against fe9cc04 (sandbox `out/eq_*_k_*.json`, `eq_helencost_*`):
- output 1: the same attribute names (point P, width; prim clump_id, group, id, lock_id, name) on all four scenes;
  sh020 / sh025 rest and frame 30 byte-equal (single-threaded); Helen within the old build's own run-to-run hashes.
- cache (Helen fresh, frame 0, `groom_cache` memoryusage): 252.8 -> 253.3 MB (+0.5 MB, one float a strand); the
  node's undo cache 754.9 -> 756.5 MB.
- cold cook of output 1 (Helen fresh, frame 0, multithreaded, 5 cooks a run, the builds alternated twice): medians
  6.13 / 5.99 s before, 5.99 / 5.98 s after: no change past the run-to-run noise.
- a 3-level Clump on hair_base_07 (sizes 1.2 / 0.3 / 0.15 cm): clump_id 131, clumpid2 467, clumpid3 1500 distinct on
  the lock; level 2 inside one level-1 clump 0.998, level 3 inside one level-2 clump 0.999. **Levels must get smaller:**
  an added Clump nests in the clumps already there (Clump Within Clumps on `clumpid`), and a level as large as or
  larger than the one under it gives fewer ids (sizes 2.4 / 1.2 / 0.6 cm: 131, then 25, nesting 0.96). The panel
  should say so; the network does not refuse it.

**Options and influences** (sandbox `t109_opts.py`, `out/opts.json`; Helen fresh, output 1, one effect on hair_back_05
unless said, each from the base stack): every case cooks without an error and changes only the locks it reaches.
- Ramps: share ramp 0 up to 0.5 then 1: points before 0.5 of the strand by index move at most 0.03 cm (the ramp is by
  arc share), past 0.6 up to 0.44 cm; a cm ramp 0 over the first 5 cm: those points move 0.0 cm.
- Kink 0.25 cm: the median per-strand p95 move is 0.250 cm; opacity 0.5 and a fill mask of 0.5 both give 0.125 cm;
  variation 1: 0.245 cm; amount 0.5: 52 % of the lock's strands move.
- Scope group: exactly the group's 20 locks change. Fill mask 0, and a Multiply fill of 0 over a fill of 1: no lock.
- Length: set 10 cm -> 9.999-10.000 cm; add / subtract 2 cm -> +1.96 / -2.04 cm (median, a cut re-spaces the points
  along the curve); scale 0.5 -> 0.500x; random 0.5-1 -> 0.50-1.00x (median 0.75); cull below the median length ->
  1,520 of 3,040 strands kept, the shortest at the asked length.
- Frizz tip_bias 2 with random_frequency 0.5: at most 0.03 cm in the first 0.3 of the strand, 0.35 cm past 0.4.
- Bend lock_width / lock_thick / random at 40 deg: tips move 24.7-25.9 cm; start 0.5 with a stiffness ramp: 0.0 cm
  before 0.45; a negative angle cooks. Curl direction axis, phase_random 1, radius and turns ramps; Clump stray,
  crossover, preserve length off: each cooks and moves only the lock (look not judged).

**Not tested:** the publish USD and output 2 written to disk (output 1 and MADE_MESH only); undo / redo, save and
reopen of a stack; Detect and Update regions with effects; preview display (strand factor < 1) and slider drags;
the look of Curl's options and of Clump's stray / crossover (no flipbook); a tilted or flipped lock with a section;
a v0.1 scene and the t97 / t98 hips (the plan's other scenes); multithreaded byte-equal; GUI. Not built: a clump
level's `profile` ramp (hairclump's profile is a ramp parm, not per lock), Show influence, reporting capped curls.

### B3 panel: result (2026-12-03, branch `claude/grooming-v03-b3-panel-77dc41`; sandbox `tests/t110_v03_b3/`)

Mockup A built for real, with C's selection across the tabs. Files: `tools/fx/grooming/effects_panel.py` (the
controller's mixin `EffectsMixin`, no Qt), `ui_effects.py` (the view), `apps/houdini/grooming_effects.py` (the adapter's
`effects_*` functions, re-exported by `grooming_adapter`); hooks only in `controller.py`, `ui.py`, `layers.py`,
`ui_spine.py`, `grooming_masks.py`. pytest `tests/test_grooming_effects_panel.py` (20 tests: the controller through the
REAL adapter functions on a fake node, the Qt panel offscreen, the 400 px case); full pytest 1600 passed, 3 skipped.

**What the artist gets:**
- Locks / Effects tabs over the left column. Properties show the selection of either. The lock rows picked on Locks stay
  the **reach selection** (`reach_from`) while effects are picked: the Effects tab dims what does not reach them ("not
  here": scope or off, `GroomData.effects_on`; a mask that is 0 there is not known to the data and is not dimmed), Edit
  points keeps them, and Section shape edits their `section` setting.
- Stack rows (widgets in a scroll area, top acts last): eye (Alt+click solos it alone), S (solo), kind icon, name (cut
  with "…"), dense-curl triangle, "not here", scope chip ("per lock" on a linked base effect), padlock on Section shape,
  opacity (drag sideways = one write on release, double-click types), grip (drag reorder with an accent drop line; never
  under Section shape). Lock tilt is the divider row and moves like any row. Mask rows under their effect (eye,
  black / white or grey swatch, name, blend, opacity). Head: Add (menu, Section shape greyed), Add mask (paint / fill),
  Duplicate, Up, Down, Delete; Del and F2 in the stack; right-click menu. Below 380 px (x scale) of stack the rows drop
  the chip and the blend.
- An effect's Properties: On and Color by influence toggles (Color by influence hidden until v0.3.1, see "B3 after t113"), its own parameters (Clump levels 1-3 with per level size /
  tightness and the 4x-spacing warning, Curl with the cost bar and the amber sentence of Q16 B, Kink with its frequency
  limit, Frizz / Length / Bend; links to the lock settings said in words), Strength and spread (Opacity / Amount /
  Variation / Seed), Influence (Scope, Masks + Add mask, Along strand ramp in share or cm, Off).
- Section shape: which lock rows it edits and where their shape comes from, Reset, the keys along the lock (click
  picks, drag moves, + / − or double-click / Del), presets (Today's, Ellipse, Box with Roundness, Diamond, Star with
  Points / Inner, Drawn), the outline editor (Drawn: drag a point, Mirror, Smooth, double-click adds, Del removes; a
  non star-shaped outline is drawn red with the reason and not written, Q11), Aspect (or the lock's own), Override
  mesh, and the lines for per lock (Q10), the made mesh (Q13 D) and what sizes it (Q14).
- A mask row's Properties: Blend and Opacity, then the density layers' own mask properties (`ui_layers.layer_props`:
  brush, Fill white / Invert / Clear, or a fill's Value). Paint (the Tool bar's) paints the selected paint mask with the
  density brush; the scalp shows the painted layer (an effect's mask has no density result).
- A lock's Properties: the Section row under the settings (shape in words, source; a click opens Section shape) and
  "Effects on this lock" (each row with why it does or does not act: off, not in its scope, not soloed, opacity or
  amount 0, today's section, a mesh lock with Override mesh off, its mask decides; a click opens it).
- Color by gains "Influence: <effect>" while an effect is selected or shown.

**Contract for B2 (names agreed by message, not yet answered when this was written):**
- One adapter call = one undo step, `config.UNDO_EFFECT` labels: `effects_add(node, kind, index=None, name="",
  **fields)`, `effects_remove`, `effects_move(node, id, index)` (False when unchanged), `effects_set(node, id, **fields)`
  (False when unchanged), `effects_mask_add(node, id, "paint"|"fill", ...)`, `effects_mask_move`, `effects_section(node,
  "defaults"|"group"|"locks", ids, spec | None, outline=None)` (an outline made in the same step is named
  `"section:new"` in the spec), `effects_outline_add / _set / _remove`. Mask rows use `mask_set` / `mask_remove` /
  `mask_fill` / `paint_enter`, which now take `model.PAINT_KINDS` (see the grooming_masks line below).
- **View state:** solo goes through B2's `grooming_fx.set_solo` / `solo_ids` (hidden parm `fx_solo`, space-separated
  ids, undo off, cleared by OnLoaded; agreed with B2, 2026-12-03). Color by influence is a stub: hidden int parm
  `effect_view` (-1 none), not in the network yet (a B2 follow-up for the lead to assign). Without the parm (or in a
  build without `grooming_fx`) the value is kept in `grooming_effects._VIEW` for the session and the panel says, in
  amber, that this node does not run solo / draw the influence yet (`effects_network(node)`).
- `grooming_masks`: B2 changed `MaskData.value` / `coverage` and `_write`'s kept paint to `model.PAINT_KINDS`; B3 changed
  `_paint_layer`, `PaintSession` and `publish_masks`' "painted" (no line changed by both).

**The 400 px case:** narrow with Edit points (or Draw lock) on, the Tool bar's cells move into the strip's first line
(`ui_spine._fold_tool_bar`) and the Tool bar's row and line hide: Edit points takes two lines above the tabs, not three
rows. Measured offscreen at 400 x 900, UI 1: the stack shows 9 rows over Curl's Properties; the hint line hides when
narrow.

**Checks:** offscreen grabs `t110_v03_b3/grabs/` (5 states: curl, section, lock with Edit points, mask, effects with
Edit points; 400 / 760 / 1100 x UI 1 / 1.5, 30 PNGs with inventories): 0 overflow; small targets 0 from B3, 6 the
Locks filter's own clear icon (Qt's `QLineEditIconButton` 22 x 18, there before v0.3). The setting row's Reset got a
24 px floor at every scale (it was 33 px at UI 1.5 against 36). Contrast: t107's 26 pairs and 9 of B3 added to the
skill's `palette_pairs.json`: 102 of 106 pass, 4 known (DIM on an off row, as t107 said).

**Not tested:** anything in Houdini (no GUI, no hython: B2's network is not merged); real input (steps written in
`t110_v03_b3/gui_steps.md`, for after B2 with the lead's yes); undo through Houdini (the fake records one write per
call); the influence colours and solo in the viewport (B2); recook counts per edit (B2's keys); fonts (Inter is not
installed: grabs use Segoe UI); a live slider preview of an effect parameter (a drag writes once on release, no preview
while dragging); dragging mask rows (Up / Down move them); the outline editor's Mirror on a point without a mirror image.

**After B2's merge (2026-12-04, 49707de merged into the B3 branch):**
- Solo goes to B2's `grooming_fx.set_solo` / `solo_ids` (`fx_solo`, in the HDA); `effects_network` reports it. Show
  influence stays a stub (`effect_view`): not in B2's network.
- Clump levels that do not get smaller are said in the effect's Properties (`clump_size_warnings`, B2's t109 finding:
  sizes 2.4 / 1.2 / 0.6 cm gave 131 ids then 25): within the effect, and an added Clump against the finest level of
  the Clump that runs before it. Never refused.
- "Effects on this lock" says "its numbers move nothing here" where B2's `effects_net.acts` neither runs nor keys an
  effect (Frizz 0, Length x1 ...).
- Rechecked on the merge: pytest 1626 passed, 4 skipped; the 30 grabs again on the REAL Helen's `groom_data` and
  measured locks (62 locks, read with hython from B2's sandbox `helen_edited.hiplc`, never saved; the node had not
  cooked, so the curl bar's points a strand are estimated and it says so): 0 overflow, the only small target Qt's
  filter clear icon; contrast 102 of 106 pass, 4 known.

### B3 panel: Section handle mode, built (2026-12-04, the user's pick A)

- **Mode.** `points_keys.MODES` gains "section" (`SECTION_MODE`). U (`SECTION_HOTKEY`) and the menu's "Handle: Section
  (U)" toggle it; T / R / E leave it (`_sync_handle_mode`: in Section only a T / R / E key changes the mode, so W, D or
  any other key no longer reads Houdini's hidden handle's old setting). The panel's Edit points strip has a Section
  cell beside Redraw (`toggle_section` -> the state's `set_mode`). U, `[` and `]` are hotkeys of the state's menu items
  (`mode_section`, `falloff_less`, `falloff_more`), as + and Ctrl + A are.
- **What shows.** Section: Houdini's xform handle hidden (`_place_handle`), the tilt rings and width / thickness grips
  drawn and hit (`onDraw`, `_edit_hit`). T / R / E: rings and grips neither drawn nor hit, only the discs and Houdini's
  handle. The HUD has its own rows in Section (`hud_template(tool, step, mode)`) and names the mode in every Edit HUD
  ("Handle (T move, R rotate, E scale, U section)"); values are filtered to the template's rows.
- **The drag (A).** In Section a press on empty space or a handle that moves is a section drag (`_section_start`,
  `points_keys.section_drag`): sideways 2 px a degree of tilt (x the UI scale), Ctrl 15 deg steps (live), Shift width
  x, Ctrl + Shift thickness x (x2 every 200 px, within `config.SECTION_RANGE`); the value at the cursor
  (`section_tag`, a tooltip) and in the HUD. Release: ONE undo step (`_section_release`): `set_tilt(add=True)` or
  `set_section(mul=True)` on the picked handles, x `falloff_weights` on neighbours (`[` / `]`, 0-4 handles each side,
  weight 1 - d / (n + 1)); a drag started on an unpicked handle picks it in the same step. Rings and grips still drag
  as before.
- **Typing a value:** the panel's Tilt / Width x / Thickness x fields (B7''s strip), see the Design block.
- **Checks:** pytest `tests/test_grooming_section_mode.py` (11: the drag rule, falloff, HUD, menu, the state's source
  guards, the strip's cell); full pytest 1610 passed, 3 skipped. `test_the_two_hotkeys_are_plus_and_ctrl_a` now allows
  exactly U, `[`, `]` besides them. Grabs (t110 `grabs/lock_*`, `effects_points_*`): the strip still two lines at 400.
- **Not tested:** anything in Houdini: whether Houdini's handle really hides and comes back on T / R / E, the hotkeys
  in the state's context, the cursor tooltip during a drag, `hudInfo` with the Section template, real input. Steps in
  t110 `gui_steps.md` (14-18), for after B2 with the lead's yes.
### B3 panel: real-input GUI pass (2026-12-04, the user's "Chạy đi" through the lead; sandbox t110 `gui/`)

Steps 1-18 of t110 `gui_steps.md` in GUI Houdini 22.0.466 with real input (Win32 SendInput), on the secondary monitor,
holding `gui.lock`, its own pref dir, the B2 Helen scene copy (`work/helen_gui.hiplc`), branch at a93dacc + the fixes
below. Script `tests/houdini/grooming/accept_v03_gui.py` (made from `accept_v03_gui_steps.py` + v0.2b's framework).

- **UI 1.0** (`pass_ui1_4` + `p12_ui1_1`): 32 of 32 checks (p12 again on its own after Telex, below).
- **UI 1.5** (`pass_ui15_1`, then the touched steps in `pass_ui15_2` / `pass_ui15_3`): panel 540 px; every panel step
  passes; p09 passes once its clicks scroll the Section cell into view (a test fix: at 1.5 "+ key" sat below the
  visible part of the pane). s14-s18 12 of 12 in `pass_ui15_3` (Telex off); in the runs with Telex on, s17
  failed for the reason under Telex.

Defects found and fixed (each with a pytest guard):
- **A grip drag in the stack never landed** (p05): a press selected the row, the head changed and every row was
  rebuilt, deleting the pressed row. `show_effects` now rebuilds the rows only when the rows change
  (`repr(rows)`, compact, scale); otherwise it updates the selection and the head (`_head_state`).
- **F2 / Del did nothing after a row click** (p12): the click left the keyboard focus elsewhere. A row press gives
  the pane the focus.
- **Back from "Influence: <effect>" to the same Color by wrote a Display undo step** (p08): `set_display` returns
  early when nothing changes after the influence is cleared.
- **T in Section (and in Edit points with nothing picked, a v0.2b bug too) left Edit points** (s14): with Houdini's
  xform handle hidden, Houdini's T / R / E start its own transform tool. `hou.Handle.disable()` alone still drew a
  grey handle, and `show(True)` enabled it again. The handle is now parked (`_park_handle`): shown, disabled, placed
  behind the camera, in Section and wherever Edit would hide it (no picks, during our drag, ring hover);
  `_handle_enabled` after each show.

Found, not product defects:
- **UniKey (Telex) on this PC** rewrites keys before Houdini sees them: W -> "ư", `]` -> "ư", `[` -> "ơ" or "ư"
  depending on what came before, plus a backspace. So with Telex on, `[` / `]` never reach the state's menu hotkeys
  (Houdini's own bracket and W hotkeys break the same way), and a section drag right after them did nothing in two
  runs. Mapping the letters back was tried and taken out: Telex's output depends on context (W became falloff + 1,
  `[` raised it). An artist turns UniKey to English (its toggle) in Houdini, or uses the menu items "Falloff: one
  handle fewer / more". p12's rename types "kinkb2" for the same reason ("wavy" became "ưavy").
- **Another session's Fusion renders took the foreground** many times (pids 31148, 45212, 46020, 4892, 31564,
  21316, 18988, ...): `real_input.RECLAIM` takes it back (raise, activate, wait up to 1.5 s, two tries; only for a
  title starting "Fusion" and no button held) and logs each time (`reclaims` in the json).
- p06's stroke at the hairline missed the scalp (0 dabs): the test now paints where the ray hits the scalp.

**Not tested:** Telex on with a section drag right after the keys (why that drag did nothing was not traced);
Show influence (still a stub, B2 did not build it); a second monitor at another DPI; tablets / pens.

### B3 after t113 (2026-12-04, from ab7046f)

- **Should fix 2, Solo wording = the build:** while an effect is soloed the other ADDED effects stop; the base effects
  always run (`grooming_fx.solo_view`). Rows, the "Not soloed" note and "Effects on this lock" use
  `effects_panel._soloed_out` (base never soloed out); the S tooltip, the solo bar, `grooming_effects.effects_solo`'s
  docstring and section 3 say so.
- **Should fix 5, panel half:** a Clump level whose radius is larger than at least half the measured locks in its
  scope is said (`_clump_over_lock`; a lock's radius = max(skin region's disc, half its width)). Half, not any: the
  real Helen's smallest locks are 0.36-0.59 cm, so the default 0.6 cm level would warn on a fresh groom. 90 cm warns.
- **Nit 1:** `effects_set` returns `effects.SetResult` (truthy as the old bool) and `effects_add` / `effects_mask_add`
  `effects.NewId` (an int), each with `cleaned` (`effects.cleaned_fields`: asked values stored as something else). The
  result line says it ("cleaned: radius cm -3 -> 0", amber), also when nothing changed; it shows stored values.
- **Should fix 1, Show influence: deferred to v0.3.1 by the user (2026-12-04).** Hidden behind
  `config.SHOW_INFLUENCE = False`: the Properties toggle "Color by influence", the row menu's "Color by its influence"
  and Color by's "Influence: <effect>" entry are not shown, `set_influence` refuses to turn it on (so the amber "does
  not draw it yet" line never shows) and a node's stored view id is ignored. The code and the `effect_view` stub stay;
  True brings it back (the panel's tests run with it on, `test_show_influence_is_hidden_until_v031` with it off).
- The solo result line also said the old rule ("only Curls runs (and Lock tilt)"): now "Solo: Curls; the other added
  effects stop, the base effects run".
- pytest 1659 passed, 4 skipped. Offscreen grabs (t110 `grabs_t113/`, 7 states incl. `solo` and `bigclump` x 400 /
  760 / 1100 x UI 1 / 1.5, 42 PNGs): 0 overflow, the one small target Qt's Locks filter clear icon (known); solo at
  400 px / 1.5 and the 90 cm Clump warning read by eye. Contrast 102 of 106, 4 known (no colour changed).
- **Not done:** `effects_section` / `effects_outline_set` / the mask setter do not report cleaning yet; nit 2's
  `effects_network` "view (stub)" docstring stays (the stub stays for v0.3.1).

### B2, round 2: curled-lock drag, Solo, sh025 (2026-12-04, branch `claude/grooming-v03-b2c-curl-solo` from 49707de)

The lead's three items after the B2 merge (sandbox `tests/t109_v03_b2/`, `t109_drag.py`, `t109_prof2.py`, `out/drag_*`,
`out/prof2*`, `out/fx_recook_r5*`, `out/eq_*_n_new.json`).

**(1) An edit on a curled lock.** Traced on hair_back_05 carrying a Curl (perfMon, display cook):
- Where the time goes: the lock's plain regrow is 0.21-0.25 s. The rest is the effects' VEX on the curled strands
  (~3x the points): fx_length 288-376 ms, fx_kink 67-167 ms, fx_curl 54-134 ms, plus the Curl's Resample.
- So a committed edit on that lock cannot get under 0.3 s by trimming the wrangles. Tried: each effect writing its
  strand as one array applied by a point wrangle (as strand_smooth does). That was SLOWER (each apply 75-80 ms: a
  curled strand's ~150 points each copy its strand's array) and was taken out.
- Built: the slider drag preview. While the panel drags a value of a curled lock (v0.2b's drag:
  `adapter.set_drag_preview`, DRAG_SEGMENTS points a strand, its own cache mode), the Curl resamples at
  `effects_net.CURL_DRAG_POINTS_PER_TURN` (6) points a turn instead of 16. The release grows the lock in full.

| Drag ticks on hair_back_05 (Curl + Kink + Length on it), 8 ticks, 2 runs | before (fe9cc04) | now |
|---|---|---|
| Kink amplitude | 0.53-0.63 s | **0.21-0.29 s** |
| Curl radius | 0.53-0.64 s | **0.21-0.29 s** |
| Length value | 0.53-0.65 s | **0.21-0.27 s** |
| Bend angle on hair_bang_11 (no curl), for reference | 0.05-0.07 s | 0.05-0.06 s |
| the release (one full cook, as v0.2b's release) | 0.61-0.69 s | 0.60-0.70 s |

Every tick is under the 0.3 s limit. **Still over it:** a single committed edit (one undo step, no drag) on a curled
lock: Kink added 0.29-0.39 s, Length added 0.44-0.55 s on hair_back_05. That is the full regrow of a lock with ~3x
points; caching the strands after the effects under the edited one (a prefix cache) would avoid it and is not built.

**(3) Solo regrows nothing it does not have to.** `grooming_fx.solo_view(ids)`: while effects are soloed, the display
runs them AND every base effect (the lock's own settings), so solo hides the other ADDED effects only. A lock whose
only added effect is the soloed one keeps its key. This is a change from the plan's section 3 ("only soloed effects
run"): with the base effects off, soloing one Kink regrew all 61 Helen locks (3.1 s). Measured: solo Kink, solo Curl,
solo off: 0 locks, 0.02-0.04 s each, output 1 unchanged. A lock that carries another added effect still regrows
without it while the solo lasts.

**(2) sh025 frame 30 with a Curl: a known fail.** The t56 measure (every 20th strand point's distance to the animated
hair mesh, p95, frame 30 against the same groom at rest; limit 0.1 cm) gives +0.132 cm with Curl + Kink (Curl alone
+0.134, Kink alone +0.072, base +0.067). It is traced to the base groom's piece deform, as s6's fails are (v0.2b, t79
report 9.7 / 9.13): sh025's back locks move off their own mesh with no effect at all (hair_back_13 / 14 / 01 / 16 / 04:
+0.32 to +0.57 cm p95 per lock); a curl puts their points among the groom's farthest, so they set the groom's p95.
The deform is not changed here and the limit is not moved. sh020 passes (+0.0002 cm).

**Checks:**
- Byte-equal, output 1, single-threaded: sh020 / sh025 at rest and frame 30: the v0.2b hashes again. Helen fresh and
  edited: hashes the v0.2b build gives. Output 1's attributes: the contract only.
- The effects' output at rest is unchanged by the drag change. In a separate run per case, lock hair_back_05 under
  Curl (axis, default) and Bend random is byte-identical to fe9cc04 (630,155 and 127,680 points, max 0.0 cm). The
  26-case option run agrees with fe9cc04 on 22 cases; Curl axis / phase / ramps and Bend random differ there between
  the builds while each build repeats its own bytes. Not traced: isolated, the same cases are identical.
- Recook (Helen fresh, display): every edit grows exactly the locks it reaches; back to the base stack every lock's
  bytes as before.
- pytest: 1597 passed, 4 skipped (`tests/test_grooming_effects_net.py`: solo view, drag points).

**Not tested this round:** drag ticks from the panel itself (GUI); the drag of a group of curled locks past
DRAG_STRAND_BUDGET; Solo with masks.

### B2, round 3: Kink's gain follows the cycles a strand spans (2026-12-04, branch `claude/grooming-v03-b2d-kink-gain` from 33ba7f5)

B4 found Kink short of its amplitude at a low frequency (hair_base_03, 0.25 / 0.3 per cm: 0.864). The lead's call: the
amplitude keeps its meaning and the limit stays; the gain follows how many noise cycles a strand spans. Sandbox
`tests/t109_v03_b2/t109_kinkgain.py`, `out/kinkgain_*.npz` / `.out`.

**Measured** (Helen fresh, output 1 at rest, Kink 0.25 cm on every lock, frequency_x = f, frequency_y = 1.5 f for f
0.1-1.5 per cm, limit_frequency on; per strand B4's measure: the p95 over its points of the offset from the strand
without the Kink, across its tangent, over 0.25 cm; c = the strand's length x the mean of its two limited frequencies):
the median ratio follows c, not the frequency: 0.58 at 0.3 cycles, 0.72 at 0.9, 0.86 at 2-3, 0.94 at 5, 0.98 at 10,
1.00 past 12. S2's x 2.18 is right for long strands only. Fitted: ratio(c) = 1 - 0.75 exp(-sqrt(c / 0.8)), within 2.2 %
of the medians from 0.3 to 17 cycles.

**Built:** VEX_FX_KINK multiplies the noise by `effects_net.kink_gain(c)` = 1 / ratio(c) on top of x 2.18, c per strand,
held at 0.2 cycles or more (x 1.83 there: no runaway gain on a strand spanning almost no cycle). x 1.33 at 1 cycle,
x 1.12 at 3, x 1.03 at 8, x 1.005 at 20. The curve's constants travel in fx_p (`KINK_GAIN_A / _B / _CYCLES_MIN`).

**After** (the same runs on this build):
- by cycles (all frequencies pooled): median ratio 0.99-1.02 in every bin from 0.2 to 25 cycles (was 0.58-1.00);
- by frequency, whole groom: 1.001-1.012 (was 0.924-0.987);
- B4's case, hair_base_03 (frequency_y 1.2 x frequency_x): 0.25 / 0.3 per cm 0.905 -> 1.006; 0.6 / 0.72 per cm 0.952
  -> 0.985 (in this scene; B4 read 0.864 in its own check scene). The fault 1.25 x amplitude reads 1.23-1.27: caught;
- per lock (locks of 30 strands or more), at 0.1 per cm 26 locks were over 0.10 off, now 1; at 0.25 and 0.6 none.
  **The one left:** lock 26 (54 strands, all 15-16 cm) at 0.1 and 0.2 per cm: 1.100 (0.1004 off, limit 0.10). It is that
  lock's own scatter, not the curve: at 0.6-1.5 per cm, where the gain is 1.02, it already reads 1.03-1.04. Its 54
  strands share one length, so one gain, and the median of 54 per-strand p95s spreads about +-0.04. Not changed.
- Output 1 of scenes without Kink: byte-equal to 33ba7f5 (sh020 / sh025 rest and frame 30, Helen fresh and edited,
  single-threaded). pytest 1629 passed, 4 skipped.

**Not tested:** Kink with variation (the gain is per strand, after variation's factor), a Kink ramp (the gain is per
strand, the ramp per point: both multiply), frequency_y far from frequency_x (c takes their mean), Kink on a
curled strand (the Curl's points change the segment, so the frequency limit).

### B2, round 4: Section's hair against its own u; fit_u0 in the cache (2026-12-04, branch `claude/grooming-v03-b2e-fit-u0` from a93dacc)

B4 read Section's hair short of the outline (star 5 / 0.45, Override mesh, hair_back_05, Clump off: outermost band
35-43 % bare at u 0.5 / 0.9 against 7 % for an even scatter). Traced (sandbox `t109_secfill.py`, `t109_secfill2.py`,
`out/secfill*.json`): measured against each point's OWN u (recorded inside the loop on an unlocked copy in memory),
the hair is where the area map puts it: q = (r / R)^2 against the made-mesh ring interpolated at that u is 0.995 of
the point's disc rank squared in every u band, and the share past q 0.9 is 9.6-9.9 % at every u, 0.9-1.0 included (an
even fill: 10 %); points lie within 0.012 cm of their own section plane. A station slab reads it short because the
lock narrows fast near its tip (8.0 cm wide at u 0.8, 5.9 at 0.9, 1.3 at 1.0): the slab takes in points from just past
the station, whose sections are smaller (my own slab gives B4's numbers: r / R p95 0.944 at u 0.9). No network change.

**Built (the lead's call):** the per-lock cache keeps prim `fit_u0` as it keeps `fit_blend` (`CACHE_KEEP_ATTRIBS`).
A cached point's u along the lock is `lerp(fit_u0, 1, i / (n - 1))`, i its index in its strand of n points: Section
places it there (max difference from the loop's own u 1.1e-7 on hair_back_05). It holds while no later effect in the
stack resamples or cuts the strand (a Curl's points, Length): the check measures Section with the stack up to it.
Against a93dacc (single-threaded, sandbox `out/eq_*_u_*`, `eq_helencostu_*`): output 1 the same attribute names on all
four scenes, sh020 / sh025 rest and frame 30 byte-equal, Helen within the old build's own hashes; `groom_cache` 253.3 ->
253.8 MB on Helen fresh (undo cache 756.5 -> 757.9 MB); cold cook of output 1 (multithreaded, 5 cooks, builds
alternated twice) medians 5.40 / 5.06 s before, 5.11 / 5.27 s after: no change. pytest 1629 passed, 4 skipped.
### B4 check: grooming-check metrics for the effects (2026-12-03, branch `claude/grooming-v03-b4-check-cf8b0d`)

Files: `.claude/skills/grooming-check/scripts/qc_metrics.py` (CRLF kept), the skill's `SKILL.md` and
`references/checks.md`; pytest `tests/test_grooming_check_effects.py` (21 tests). No HDA, adapter or panel change.
Sandbox: `tests/t111_v03_b4/` (`report.md`, probe scripts and their JSON). hython 22.0.466 only.

**What the check does now.**
- `stack_reasons(data)` decides whether the stack needs the effect checks: an added effect on, Clump with 2-3 levels,
  Length or Frizz set away from neutral on some lock, a Section shape that runs. A migrated stack doing today's work
  gives none, and the check is the v0.2b one, byte for byte in its numbers. `--effects` / `--no-effects` force it.
- With reasons, every v0.2b check runs on the BASE groom, v0.2b's chain (added effects off, Section off, Clump at its
  first level; written into `groom_data` in memory, never saved), limits unchanged.
- `effect_report` then cooks output 1 once with the stack up to each effect and once up to the one under it (effects
  above off: Section is measured with Clump off, S4's rule), pairs strands by (lock_id, id), and measures the effect
  on the strands it reaches. Weight per point = opacity x the influence ramp (`effects.ramp_at`). With `amount` under 1
  or a mask, a strand that did not move at all is "not picked" and left out. A lock outside the effect's reach is
  held to the leak check. Lock tilt is left to the v0.2b tilt checks.
- At the end, today's `kink_p95_deg` / `maxseg_p95_cm` on the whole stack (with the reference's 1.5x, as v0.2b).
- A metric that cannot be read is "not judged" with its reason, never silently passed: `variation` over 0, a ramp or
  a random axis under Bend, a random range under Length, w under 1 anywhere for Section, Curl direction `axis`, too
  few strands, Kink / Frizz crossings with under 4 points a noise period.

**Limits (`EFFECT_LIMITS`), as section 9's table, with what B4 changed and why:**

| check | limit | note |
|---|---|---|
| curl radius / turns, p95 rel. error | 0.15 / 0.15 | as proposed |
| kink amplitude: median per-strand p95 / (A x w) | within 0.10 of 1 | as S2 |
| kink crossings: median rate / (0.72 x f) | within 0.20 of 1 | **read as relative** (0.144 of f), the tighter of the two readings of "within 0.2 of 0.72 x f"; on both axes against 0.72 / 0.85 weighted by fx / fy (below) |
| frizz amplitude / crossings | 0.10 / 0.20 of FRIZZ_GAIN 0.216 / FRIZZ_CROSS 0.794 a cycle | **new references**, below |
| length, p95 rel. error | 0.02 | as proposed |
| clump: median root rms / size per level | within 0.25 of 0.27 (relative) | as S2 |
| clump nesting | at least 0.99 | as S2 |
| clump across locks | 0 | **changed reference**, below |
| bend tip turn, p95 | 5 deg | as proposed |
| section outside p95 | 0.05 of the shape's radius on the point's ray | S4's measure (the table said "of the half size") |
| section bare cells over an even scatter | 0.05 | as proposed |
| section: made mesh ring off the asked shape | 0.02 (rms of its radius off, as a share) | **new**, B4's; measured on B2's rings after the trace below: right shape at most 0.0001, wrong shape at least 0.152 |
| leak | 0 (w = 0, moved over 0.01 cm) | as proposed |

Changed references, with their cause:
- **Clump ids.** "Clump ids unique in the groom" fails S2's own control: levels 2-3 number their clumps per lock (582
  of 1,212 level-2 ids and 2,111 of 3,506 level-3 ids recur in other locks). Level-1 ids are unique to one lock (0 of
  888 cross), so the check is: level-1 clumps hold one lock's strands (0), levels 2-3 keyed by (lock, id) and nested in
  the level above. Nesting then reads 1.000 on S2's chain (S2 read 0.997-0.998 with its own keys); limit unchanged.
- **Frizz.** Today's `length_frizz` is not scaled to its p95 (it migrates byte for byte), so its amplitude ratio is a
  noise gain, measured on Helen (frizz 1, amplitude 0.004, frequency 4: **0.216**) and held on three other settings
  (0.025-0.050 off). A strand carries 3-6 noise cycles, so its own crossing count is a small integer and the
  per-strand median failed its controls (0.24-0.31 off); the crossings are pooled (all crossings over all cycles):
  **0.794 a cycle**, the other settings 0.018-0.040 off.
- **Section frame and size.** Read from the made mesh's ring at the station (S4's own measure). That is why a ring of
  another shape is a check of its own. The root fan is left out by the strand's `fit_blend`; without it only strands
  rooted at the lock's start (u <= 0.05) are judged and the report says so.

**Probes: control passes, each planted fault fails** (`tests/t111_v03_b4/out/probe_*.json`; worktree at 385c34a + this
work):

| source | cases | as expected |
|---|---|---|
| S2's prototypes (t103 `scripts/effects.py`) rebuilt on S2's base groom, every 8th strand (14,828) | curl control (r 0.5, 0.25 turns/cm, 16 a turn): radius 0.010, turns 0.009; 2x radius 0.98, 1.2x turns 0.21, 8 points a turn (stack kink_p95 59.0) fail. Kink control 0.001 (crossings not judged at today's points), 1.25x 0.248 fails; resampled 6 a period: crossings 0.006, 2x frequency 0.98 fails. Read on both axes (as on B2's HDA): control 0.002 (its reference solved from it), 2x frequency 0.96 fails. Bend down (hard stop, S2's) / axis 60 from 0.3: 0.0004 / 0.0007 deg; 70 for 60: 10.0 fails. Leak: a kink on every lock judged with a scope of the even locks 0.94 fails; the out-of-scope strands copied back (in numpy, not by a network) 0 | 15 / 15 |
| S2's clump chain of 3 (t103 `out/inloop_clump_chain3`) | control: off 0.043, nested 1.0, across 0; sizes asked 2x: 0.52; level 3 shuffled: nested 0.60; two locks in one clump: across 0.001 | 4 / 4 |
| S4's saved outputs (t105 `out/run3/geo`, five locks, w = 1, Clump 0) | ellipse, box, diamond, star, drawn outline, keys: outside p95 <= 0.027, bare over even <= 0.046, ring off <= 0.0001. Faults: star hair asked ellipse (0.36 / 0.17 / ring 0.27), star hair 1.15x out (0.18), ellipse hair in a star mesh (0.96). Rules shown: the root fan kept (0.34) and Clump on (0.23 / 0.15) fail | 11 / 11 |
| today's network on Helen (this worktree's HDA, v0.2b + B1; t103's `helen_v01` copy, every 4th strand) | Length 0.8 cut 0.0012, 1.3 extend 0.0032, 0.88 made for 0.8 asked 0.0996 fails. Frizz (pooled): five settings 0.0006-0.050 / 0.0006-0.040; 1.25x amplitude 0.25, 2x and 1.5x frequency 0.94 / 0.45 fail | 10 / 10 |

**The v0.2b checks on Helen fresh, unchanged.** The check scene was made the skill's way (`t17_make.py` copied into
t111: t13's sh020 scene, every parm reverted, fresh Detect and Split; 61 locks, 118,705 strands, v006 as reference).
`qc_metrics.py` at HEAD 385c34a and B4's both **PASS**, all 28 checks with the same values (no row differs); the stack
reads no reason, so B4 adds no check there. On t103's `helen_v01` copy (parms as saved, Fit lookup off), not the
check scene, both scripts fail the same 5 checks (root_clumped, root_spacing_low, lock_outside_worst, skin_thin_share,
lock_skin_thin_worst) with the same values, except `width_mid_off_worst` 0.2991 / 0.2992 (hairclump's multithreaded
spread, S1).

**Driver smoke run on today's network** (the check scene with an added Curl scoped to hair_back_05, root fade 0 -> 1
over 1.5 cm, and Frizz 0.5 on hair_bang_11; `out/qc2_stack`): the stack's reasons are found, the 28 v0.2b checks run
on the base groom and pass; Clump (L1 rms / size 0.276, off 0.023, nested 1.0, across 0) and Length (0.0) pass; the
leak is 0 for every effect (4,060,059 points with w = 0 under the Curl). **Curl (radius 1.0) and Frizz (amplitude
1.0) fail, as they must**: today's network has no Curl and does not read Frizz's `on`, so before and after are the
same groom. The first smoke run found a bug, fixed: `main()` writes the base groom into the node before cooking, and
`effect_report` re-read that data and saw the Curl off; it now gets the whole stack read before (`data=data_full`).

**For B2** (sent to session 063): every effect, base ones too, honours `on = False`; output 1 keeps `lock_id`, `id`,
`fit_blend` and the clump ids per level (`clump_id` or `clumpid`, `clumpid2`, `clumpid3`); MADE_MESH keeps `card_lock`
and is made ring by ring, one ring per spine point (S4's layout); Kink's amplitude is the p95 offset (x 2.18).

B2's answer (fe9cc04), and what B4 changed for it:
- `on = False` holds for every effect but Lock tilt. An effect whose numbers move nothing (Frizz 0, Length x1,
  amplitude 0, Bend 0) never runs: the same bytes, and the check reads it as before = after.
- MADE_MESH as asked: K = 128 points a ring on a reshaped lock (`mesh_sides`, 8, elsewhere), its frame turned by the
  lock's tilt (the check takes the spine's frame turned by the lock's tilt, below), and the outer envelope
  where the shape is partly applied (spine `fx_sec[2]` 0), which the check does not judge (w under 1).
- Curl and Kink fade in over the first 1.5 cm, `smooth(0, 1.5 cm, s)` (`effects_net.ROOT_FADE_CM`), on top of the
  ramp: the driver's weight now includes it (`FX_ROOT_FADE_CM`). Kink's frequency is limited per strand (segment =
  length / (points - 1)): the driver now takes each strand's own frequency, and its crossings only where that strand
  has 4+ points a period.
- `fit_blend`, `clumpid2`, `clumpid3`: the lead's call (2026-12-03), B2 keeps them on `groom_cache` (9827cb2; output 1
  carries the contract only, byte-equal). Level 2-3 ids are hairclump's raw ids, paired with `lock_id` as the check
  does.

**The driver on B2's HDA** (Helen check scene, frame 0; suite = B2's worktree: run 1 at 9827cb2, run 2 at the merge
49707de, run 3 at 33ba7f5 "v0.3 B2 round 2" with the fitted ring map, run 4 at fc7c1ee (Kink gain by cycles), **run 5
at 74dd232** ("B2 round 4": `fit_u0` kept on `groom_cache`) with Section judged at each point's own u;
`tests/t111_v03_b4/out/b2_run1` ... `b2_run4`, and run 5 in `out/b2_clean`, `out/b2_faults.json`, its control with the
v006 reference in `out/b2_control_ref.json`). **Run 5: the full check PASSES on the clean groom, and every planted fault
fails (11 of 11 as expected).** The table is run 5 unless it says otherwise. The stack: a star Section with
Override mesh on hair_back_05, Clump 2 levels, Length 0.8 on hair_bang_10, Frizz 0.5 on hair_bang_11, and added Curl
(r 0.5 cm, 0.16 turns/cm) on hair_back_03, Kink 0.25 cm on hair_base_03, Bend 30 deg down from 0.3 on hair_back_07. A
fault changes the data on its way into the node (`probe_b2_faults.py`), so the network does other than the data the
check reads.

| | clean | planted fault (must fail) |
|---|---|---|
| v0.2b, on the base groom | 28 of 28 pass | |
| Section | outside 0.000, bare over even 0.009 (run 3, judged by stations: 0.0509, below), ring 0.000 | ellipse made for a star: 0.105 / 0.277 / 0.20 |
| Clump levels | L1 0.276, L2 0.272 (off 0.023), nested 1.0, across 0 | level 2 at half size: 0.50 |
| Length | 0.0008 (worst lock hair_bang_10) | 0.88 for 0.8: 0.099 |
| Frizz | amplitude 0.023, crossings 0.117 | 1.25x amplitude: 0.22 |
| Curl | radius 0.010, turns 0.001 | 2x radius 0.98; 1.25x turns 0.25; scope leaking to hair_back_07: leak 0.073 |
| Kink at 0.6 / 0.9 per cm (run 1) | amplitude 0.042; crossings not judged (under 4 points a period) | 1.25x amplitude: 0.197 |
| Kink at 0.25 / 0.3 per cm, runs 2-3 (gain x 2.18) | **amplitude 0.136, FAILS** (finding below); crossings 0.043 | 2x frequency: 1.02; 1.25x amplitude: run 2 0.080, does not fail (run 3's 0.198 came from B2's rebuild landing in the shared worktree mid-run) |
| Kink at 0.25 / 0.3 per cm, runs 4-5 (B2 fc7c1ee on, gain by cycles) | amplitude 0.042 (median 0.958), crossings 0.043 | 1.25x amplitude: 0.198; 2x frequency: 1.02 |
| stack kink_p95 / maxseg (run 5) | 33.3 deg / 2.18 cm against v006's 1.5x (64.1 / 3.66); the fault probe's first control read maxseg against the bare 2.0 because it ran without the reference, and passes with it | |
| Bend | 0.0001 deg | 40 for 30: 5.65 deg |
| leak, every effect | 0 | |
| stack kink_p95 / maxseg | 33.3 deg / 2.18 cm (limits 64.1 / 3.66 with v006) | |

**Finding for B2 (sent): Kink's amplitude at a low frequency.** At 0.25 / 0.3 per cm on hair_base_03 the per-strand
p95 offset is 0.864 x the amplitude asked (at 0.6 / 0.9: 0.958). The x 2.18 gain was measured by S2 at 0.6 per cm on
the whole groom; a strand spanning few noise periods reaches a lower p95. Likely cause, not measured: hair_base_03's
strands are short. So the clean groom fails Kink's own check there, and that same shortfall hides the 1.25x fault
(1.25 x 0.864 = 1.08). The limit stays; either the gain follows the periods a strand spans, or the amplitude is
restated (for instance the p95 over a lock's points). **The lead's call (2026-12-04): scale by cycles.** B2's fc7c1ee
(`effects_net.kink_gain`, branch `claude/grooming-v03-b2d-kink-gain`) multiplies the x 2.18 by a gain of the noise
cycles a strand spans; run 4 on it (`out/b2_clean`, `out/b2_faults.json`; earlier runs kept in `out/b2_run1-3`):
clean 0.042, the 1.25x fault 0.198, 2x frequency 1.02. The check needed no change: it measures against the amplitude
asked. Run 4 re-ran the full check and the control: the 28 v0.2b checks and every effect pass except Section's bare
cells (+0.051, below), unchanged.

**Section's hair "short of the outline": the metric, resolved in run 5.** First read as a finding for B2 (below); B2
traced it (sandbox t109 `out/secfill2.json`): judged at each point's own u, the hair fills the star evenly (the outer
10 % of the area holds 9.6-9.9 % of the points at every u). hair_back_05 tapers steeply (width 8.0 cm at u 0.8, 5.9 at
0.9, 1.3 at 1.0), and a station took points within 0.03 of it and judged them all against the section AT the station:
points just past it are in much smaller sections. Now each point is judged at its own u, the network's (lerp(fit_u0, 1,
i / (n - 1)), `fit_u0` kept on `groom_cache` by B2's 74dd232 with the lead's yes; without it, the nearest place on the
spine, said in the report), in the spine's frame there, against the section map fitted to the rings either side of it
and blended by u. Run 5: bare over even 0.009 (was 0.0509). The first reading, kept for the record: Run 3 measures the section at its true size (the
fitted ring map; the box map had stretched the hair by a share of a star's tip, and read 0.044). Star with Override mesh
on hair_back_05, stack up to Section, Clump off (`out/debug_bare.txt`), bare cells minus an even scatter's, per station:
u 0.29 +0.008, u 0.50 +0.048, u 0.71 +0.013, u 0.90 **+0.051** (limit 0.05; S4's prototype on this lock and shape read
+0.017). The bare cells sit at the outline: within 0.95-1.0 of the star's radius 35 % (u 0.5) and 43 % (u 0.9) of the
cells are bare, against 7 % for an even scatter; 0.8-0.95, 8 % against 2 %. The hair's radius / the star's, p95: 0.989
at u 0.5, 0.945 at u 0.9 (even 0.973). The made mesh has no margin (ring 0.000 off the star), so the hair is laid a
little inside the shape. The even scatter's own bare share is stable (one draw's sd 0.004, the check averages 5). The
limit stays; B2 to look at its map near the outline (S4's polar re-rank and the radius sqrt of the rank).

What the run on B2's HDA changed in the check (each with its cause):
- **The base groom** is v0.2b's chain: added effects off, **Section off and Clump at its first level** (both are v0.3).
  With the star Section on hair_back_05 in it, the v0.2b width checks failed on that lock (width_mid 0.47) because
  the hair took the star shape and no longer followed the card, which is that lock's purpose. Measured that way, the
  28 pass.
- **Per lock, the worst lock.** A base Length reaches every lock, and a p95 over the groom (118,705 strands) read
  Length 0.88 for 0.8 on one lock as 0.0. Curl, Kink, Frizz, Length and Bend are now judged lock by lock, and the
  report names the worst (`worst_by_lock`).
- **Bend down is the network's soft approach:** the tip's angle to down a falls by a (1 - exp(-angle x w / a)) (B2's
  VEX), not min(angle, a) (S2's hard stop, still used for S2's prototype). With the old formula, the clean groom read
  8.9 deg.
- **Kink crossings on both axes**, so the frame the network used does not matter. B2's frame differs from S2's when a
  root runs near vertical: on one axis, the clean groom read 0.914 x f. The two noises cross at different rates (S2's
  slices, which B2 keeps): x 0.72, y **0.85** (KINK_CROSS_PER_F_Y, solved from S2's control read on both axes: 0.814 at
  0.6 / 0.9; that control passes by construction, B2's clean 0.043 and its 2x fault 1.02 are the test).
- **Section frame and size:** the frame is the spine's at the station, turned by the lock's tilt. Centre and half sizes
  are the ring's box put on the shape's box, then fitted by least squares on the ring's radii (`section_map`; why: the
  trace below), so a ring that starts at another ray, runs the other way or spaces its points unevenly reads the same. B2's rings do not start at the same ray from one ring to the next: a point-by-point lerp of two rings
  misfit 0.032 where the ring alone read 0.008. Each station therefore snaps to the nearest ring. Fitting each half of
  the section separately was worse (0.05-0.33): the ring is one affine copy of the shape.
- **Section at each point's own u** (run 5, above): the frame and the fitted ring map where the point is, not at the
  station; the station still picks one point a strand within 0.03.
- **`section_ring_off`: the trace (the lead's call, 2026-12-04: no limit change before it is traced).** The limit
  stays 0.02; the cause was the metric. Run on B2's HDA at 33ba7f5 (merge "v0.3 B2 round 2"), the Helen check scene,
  frame 0 (`scripts/trace_ring.py`, `out/trace_ring.json`): Section with Override mesh on hair_back_05, hair_base_07
  and hair_bang_11, each of star, box (roundness 0.2), diamond and ellipse, every ring of each lock (49 a lock) in the
  spine's frame at the ring's u (lock axis; the three locks are untilted).
  - **Which rings, by the box map:** star only: 65 of 147 star rings over 0.02 (hair_back_05 15, worst 0.038;
    hair_base_07 28, worst 0.052; hair_bang_11 22, worst 0.050), anywhere along the lock (u 0.02-1.00), on rings of
    thickness / width 0.30-0.75. Box, diamond and ellipse: at most 0.0007. Worst: star, hair_base_07, ring 21 (u 0.438),
    half sizes 1.71 x 0.71 cm, frame a (0.474, 0.015, -0.880), m (0.838, -0.315, 0.446): box 0.0519; its worst point
    sits 5 deg from a star tip (p50 over the rings over 0.02: 4-6 deg from a tip).
  - **Why:** B2's made mesh puts a ring's 128 points at equal angles across the lock's real width and thickness, each
    at the radius of the shape's model (`r_at`, the one B1 and the check use) on its ray in the unit frame. On a flat
    lock those angles bunch away from the width's ends, so the points miss the star's sharp tips, and the shape's own
    table misses them too, at other angles. The box map read the centre and half sizes from those two boxes, so its
    scale was short by a share of a tip, and the whole ring read off. The ring is the asked shape: fitted, it is exact.
    Not the root fan (rings, not hair), not the section's edge, not the frame (best turn 0-0.5 deg).
  - **Fix (the metric):** `section_map` starts from the box map and fits centre and half sizes by least squares on the
    ring's radii. Measured: clean rings (588: 4 shapes x 3 locks x 49) at most **0.0001** (p95 0.0000); a ring of
    another shape (441: ellipse made / star asked, star made / ellipse asked, box made / diamond asked) at least
    **0.152** (p50 0.166-0.227). The hair goes through the same fitted map.
  - B4's 0.05 of the earlier draft is withdrawn.

**Not done / not tested:**
- Kink's crossings are judged only where a noise period has 4+ points: at Helen's 0.74 cm segments, a frequency
  under ~0.34 per cm. At the default 0.6 / 0.9 they are "not judged" on every lock.
- Curl per clump: B2's Curl follows the clump's centre. The check reads the offset across each strand's own tangent,
  which passed (0.010 / 0.001), but a curl whose strands leave their clump was not planted.
- The "step at an influence edge" trace (section 9) is not written. Painted effect masks and `amount` are judged only
  through "a strand that did not move was not picked"; the check does not read the mask.
- Section with a partial weight (amount, ramp, mask) is not judged (S4 measured the spread at w = 1 only); tilted and
  drawn locks with a Section were not run on B2's HDA (hair_back_05 is untilted).
- `qc_capture.py`'s per-effect views (influence colours) are not added.
- Shot deform with effects, the publish, GUI.
- Variation over 0 is "not judged" for Curl, Kink, Frizz, Length and Bend.

### B5 acceptance: `accept_v03.py` (2026-12-04, branch `claude/grooming-v03-b5-accept` from e91c1d9; sandbox `tests/t112_v03_b5/`)

**Script.** `tests/houdini/grooming/accept_v03.py` runs each part in a hython process of its own and grades the done-when
items into `accept.json` (`pass` true / false, null = a KNOWN miss recorded in this plan, "not_here" = another task's
line). Byte compares run single-threaded (`HOUDINI_MAXTHREADS=1`); the timed steps run one at a time, nothing else of the
script cooking (other sessions' Houdini may have run: the machine is shared). Its parts:
- `accept_v03_eq.py` (B2's t109_eq, + `--publish`): output 1 digested per lock; B2's `base_suite` against this build.
  That fixture is B1's SCHEMA 8 Python on the v0.2b HDA, not the v0.2b release 0.1.43 (t113 should fix 4 / nit 5); t113's
  own pure v0.2b (`git archive d3cd8e3`, SCHEMA 7) gave the same answer.
- `accept_v03_persist.py` (new): the adapter's `effects_*` calls (the panel's), undo / redo, save and reopen, solo,
  Detect, Update regions, Publish with output 2.
- `accept_v03_check.py` (new): grooming-check (B4) on a stack of every effect, the planted faults, Section with every
  shape on a drawn lock and two Override-mesh locks.
- `accept_v03_fx.py` (B2's t109_fx, + `fullcook`): recook, painted mask, cost, made mesh, shot deform.
- `accept_v03_opts.py` (B2's t109_opts, + `--cases` / `--save`): every effect option and influence.
Usage and its definitions are in its docstring.

**Run** (hython 22.0.466, suite at e91c1d9 + this branch's changes, frame 0, Helen copies and the t79 shots in the
sandbox): **166 checks: 159 pass, 0 fail, 5 known, 1 not here** (`out/accept.json`; the first run's in `out/run1/`).

| item (section 10) | checks | result |
|---|---|---|
| 1 migrated scenes byte-equal, opened clean | sh020 / sh025 rest and f30: the v0.2b hash (4). Helen fresh, Helen edited, Helen as v0.1 saved it (schema 1), t97 p1, t98 p1 / q1 / h1 (density layers): every lock of 2 runs of this build equal to that lock in one of 5 v0.2b runs (v0.2b itself took 2-3 hashes in 5 runs, in locks 13 15 17 20 44 47 51 52 53 (59)); no node error. The publish of sh020 by both builds: groom USD and mesh USD the same SHA-1 | 4 + 12 + 2 pass |
| 2 add / remove / reorder / toggle / solo, one undo step each; survive undo / redo, save and reopen, Detect, Update regions, Publish | 11 adapter calls: 1 undo step each (solo 0, no data or groom change), undo and redo back to the same data and output-1 bytes; save soloed and reopen: same data and bytes, solo cleared; Detect and Update regions: stack kept and still acting; Publish (item 7) | 16 pass |
| 3 each effect on its scope, layer, ramp; nothing outside (leak 0) | painted disc under a Curl: 34 locks grown, leak 0 over 118,678 strands; 25 option cases each doing what it asks (definition 2); ramps: a cm ramp 0 over 5 cm moves 0.0 cm, the ramped Curl's leak 0 (B4) | 27 pass, 1 reported (share ramp: B2's index-based measure) |
| 4 recook only what an edit reaches, 0.2 s a lock + 0.1 s; cost targets | 19 recook steps (grown = changed, or back to a cached state); back to the base stack byte-equal; Curl 0.16 + Kink on every lock **1.85x** cook, **2.87x** points; a migrated scene's full cook 0.91x v0.2b's (4.44 / 4.88 s, medians of 10) | 21 pass, 1 known |
| 5 base groom passes today's limits; each effect its own metric; faults fail | qc_metrics in full on the stack scene: the 28 v0.2b checks on the base groom pass; 26 effect checks pass; 11 planted faults each fail; the probe's control passes | 39 pass |
| 6 shot deform, t56 | sh020 Curl + Kink +0.0002 cm, base -0.0004; sh025 base +0.067 | 3 pass, 1 known |
| 7 publish | the USD = output 1's 4,188,150 points; soloed or not the same; grooming_data.json = the scene's; publish.json lists the effects; output 2's mesh on disk (61 prims, 23,912 points = output 2) | 4 pass |
| 8 GUI real input | B3's GUI pass, 32 / 32 | not here |
| 9 Section | each preset, a drawn outline (S4's) and keys on drawn_01, hair_back_05, hair_bang_11 (Override mesh): outside, bare cells, ring within B4's limits (18 lock x shape checks); hair outside the made mesh 0-0.024 % (today's box: 0.81 % on hair_back_05); back to auto byte-equal | 25 pass |

**Known misses, still as recorded:**
- sh025 f30 with a Curl: Curl + Kink **+0.1316 cm**, Curl alone +0.1338 (recorded +0.132 / +0.134; limit 0.1). The same back
  locks lead (hair_back_13 +0.65, 14 +0.51, 01 +0.38, 16 +0.33).
- A single committed edit on a curled lock: Length added to hair_back_05 under its Curl **0.387 s** (limit 0.3; recorded
  0.44-0.55). **Kink added there now passes, 0.26 s** (recorded 0.29-0.39).
- The 4 option cases (Curl axis, phase_random, radius / turns ramps, Bend random): **traced further, not a difference
  between builds.** In 4 of 5 single-threaded runs (2 full option runs of this build, fe9cc04, 2 runs of those cases
  alone) they give the same bytes, which fe9cc04 gives too. In one full run they took another state, while every other
  case of that run matched. Run alone, each repeats exactly. So they sometimes take another state run to run, after
  the other cases in the process. Still untraced; for the lead (`trace/`, `out/opts_*.json`).
- fe9cc04 against this build: those 4, and the 8 cases whose effect is a Kink (B2 round 3's gain by cycles, by intent).
- Option `ramp_share_0_until_half`: reported, not graded. B2's measure reads points by index while the ramp acts by arc
  share (0.03 cm before 0.5); the ramp's leak is graded exactly by B4's metric on the ramped Curl.

**Fixed in B5** (small defects, pytest guards):
- publish.json now lists the effects in stack order with their scope (plan section 8), `adapter.effects_record`
  (`test_publish_record_lists_the_effects_in_stack_order`).
- Publish's warning beside the button says while an effect is soloed ("the whole stack is published"); a second click
  goes on (plan section 8). `controller._publish_risks` (`test_publish_warns_while_an_effect_is_soloed_...`).

**Not tested:**
- Helen v004-v007: no such grooming scene is in the sandbox (the project's v007_ref holds no MONO Grooming node).
- Multithreaded byte-equal: it holds only within hairclump's spread (S1).
- The GUI (B3's pass covers item 8): preview display (strand factor under 1), slider drags from the panel, Show
  influence (not built).
- Section on a tilted or flipped lock, and Section with a painted mask.
- Shot frames other than 30, and an animated scalp.
- Detect re-matched without regrowing (0.01 s): a Detect that changes the lock list with a stack on was not run.
- A publish into a real Monos project.
- Undo of a paint stroke on an effect mask.
- Downgrade (a v0.3 scene in the v0.2b tool).

### B2, round 5: the 4 option cases that differed in a batch (2026-12-04, branch `claude/grooming-v03-b2f-batch-trace` from ce1e7df)

Round 2 found Curl axis / phase / ramps and Bend random giving other bytes than fe9cc04 inside the 26-case option run,
and the same bytes when run one at a time. Traced (sandbox `t109_opts.py` with a case filter, `t109_clumpid.py`;
`out/bis*`, `out/sv_*`, `out/sw*`; hython single-threaded, Helen fresh, hair_back_05):
- **Not state between cases.** The same command gives different bytes from run to run: curl_axis alone gave
  `a1a272…` in five runs and `a6bf13…` in one; "length_scale_half, curl_axis" gave three different hashes in three
  runs; the full 26-case batch on ce1e7df now gives the one-at-a-time bytes. No case leaves anything that the next one
  reads: the strands entering the effect are bit-stable (positions and clump ids of hair_back_05 identical over 8 cold
  cooks in 2 processes).
- **What differs:** 1 ulp of float32 in 1 to 47 of the lock's 630,155 points (at most 1.2e-7 m, 0.000012 cm), only on
  curled strands (~200 points each, after the Curl's resample), with the same point counts. Kink, Length, Frizz, Bend's
  lock axes and a Curl too sparse to resample repeated their bytes in every run tried; Bend random differed once in
  round 2 and repeated in the 4 runs of this round.
- **Cause:** a last-bit difference in the evaluation of the Curl's (and once Bend's) own VEX from one cook to the next,
  not data. Where exactly (the Resample of the curled strands, or the wrangles' trig on SIMD batches) is not
  established: it shows in about one run in three and could not be pinned in the runs made.
- **Not a defect for v0.3:** a migrated scene runs no Curl or Bend (output 1 byte-equal, rounds 1-4); a lock's cache
  key is made from its inputs, never from its hair, so a 1-ulp difference reaches no key; v0.2b's own build differs
  run to run on Helen far more (hairclump, up to 0.011 cm). B5's acceptance does not compare a curled groom's bytes
  across runs (accept_v03_opts records its hashes only); a check that does must allow 1 ulp. No code change.
### t113: independent check of v0.3 (2026-12-04, head ce1e7df, branch `claude/grooming-v03-check`)

Report: `grooming_v0_3_t113_check.md`. **2 blockers, 5 should fix, 6 nits**; the real-input GUI pass 32 / 32 at UI 1.0 and 1.5; B2 round 5's 1-ulp claim confirmed (62-96 of 630k points, 3 of 6 runs).
- pytest 1656 passed, 4 skipped. `accept_v03.py` in full on a busy machine: 157 pass, 3 fail, 4 known (the 3: lock 59 twice, a timing that passes alone at x1.005).
  The fx step alone, quiet: 38 pass, 2 known, 0 fail. Helen fresh grooming-check 28 / 28.
- Migration against a pure v0.2b (`git archive d3cd8e3`, SCHEMA 7): counts equal on 10 scenes, shots and the schema-1 scene byte-equal, Helen inside v0.2b's own spread. The accept fixture
  `base_suite` is B1's SCHEMA 8 Python on the v0.2b HDA, not v0.2b.
- **Blocker 1: the default Curl (0.5 cm, 0.16 turns/cm, scope All) flings strands ~19 cm on 16 of 61 Helen locks** (clumps of ~200 strands; grooming-check fails it, 8.14 against 0.15);
  B4 / B5 only curled hair_back_03 / 05 / 12. **Blocker 2: sh025 +0.1316 cm against 0.1** (known; needs a waiver or a fix).
- Should fix: Show influence is a dead toggle; solo keeps the base effects running against the panel's and plan's words; Length edit on a curled lock 0.418 s; the fixture and definition 1; `qc_metrics` crash on a clump bigger than its lock.

### B2, round 6: t113 blocker 1, the Curl "fling" (2026-12-04, branch `claude/grooming-v03-b2g-curl-fling`)

t113 (`grooming_v0_3_t113_check.md`) read the default Curl (r 0.5 cm, scope All) as flinging strands on 16 of 61 Helen locks
(hair_base_16 at 0.12 turns/cm: 90 % of strands moved a median 19 cm, roots included; curl_radius_relerr 8.14).

**Cause: point order, not geometry.** Curl's points rule resamples only the strands that need more points, and the
Resample SOP writes the points of the strands it rebuilds after all the others. On a lock where some strands were
resampled and some were not (short ones), a strand's points were no longer one run in prim order. Every reader that
takes a strand's points as a run (grooming-check's `hair_arrays`, "the cached strands are contiguous"; t113's probes; the
acceptance) then paired the wrong points. Read through each strand's own vertices, nothing moved: hair_base_16 at 0.12
turns/cm, 0 of 2,585 roots off by more than 1e-4 cm (sandbox `t109_fling2.py`). The Resample alone on the same strands
moves no root either (`t109_resample.py`). Hence no fling at 0.05 turns/cm (no strand resampled) and few at 0.4 (nearly all).

**Fix** (commit 348d65e): `fx_curl_res_order`, a Sort by vertex order right after the Resample, cooked only when the
Resample is. Each strand is one run of points again.

**Proof** (Helen fresh, the default Curl on EVERY lock, sandbox `t109_curlall.py`, `out/curlall/`):

| turns / cm | points x | points strand by strand | roots moved | locks with a strand > 4 x r | curl radius relerr p95 | curl turns relerr p95 | grooming-check (with --ref) |
|---|---|---|---|---|---|---|---|
| 0.05 | 1.22 | yes | 0 | 0 | 0.0098 | **0.39** | FAIL on turns only |
| 0.08 | 1.60 | yes | 0 | 0 | 0.0126 | **0.155** | FAIL on turns only |
| 0.12 | 2.21 | yes | 0 | 0 | 0.011 | 0.079 | PASS |
| 0.16 | 2.87 | yes | 0 | 0 | 0.0105 | 0.049 | PASS |
| 0.25 | 4.42 | yes | 0 | 0 | 0.0101 | 0.022 | PASS |
| 0.4 | 6.18 | yes | 0 | 0 | 0.0212 | 0.010 | PASS |

- **The turns metric at a low density is grooming-check's, not the Curl's** (`t109_turns.py`, `out/turns_*.json`): it
  sums the 3D angle between consecutive offset directions, which also counts the offset turning where the strand
  bends, always upward; few asked turns make that a large share. On the same 5,935 strands, the offset's signed angle in
  a frame transported along the base strand (qc_metrics' own `transport_frame`) gives median errors of -0.00002
  (0.05), -0.00001 (0.08), -0.000005 (0.16), p95 0.042 / 0.028 / 0.009. Sent to B4 (065) with the evidence; the limit
  stays.
- The stack's corners and segments pass at every density (kink p95 31-39 deg against 64.1, maxseg p95 0.38-1.33 cm
  against 3.66). Without `--ref` grooming-check falls back to 35 deg / 2 cm, which the base groom alone nearly meets
  (33.4 deg, 2.19 cm): my first runs failed there for that reason only.
- qc_metrics' hython segfaults at exit (shiboken) after writing its report: the reports are complete.

**Cost, Q16 B** (Curl 0.16 turns/cm r 0.5 + Kink on every lock, cold output 1, medians of 5, quiet machine): **1.91x** the cook
(4.68 -> 8.95 s; limit 2x), **2.865x** the points (limit 3x). The earlier 1.77x / 1.89x and 2.87x were the same groom with its
points out of order; the Sort costs part of the difference.

**Shot measure after the fix** (t56, frame 30): sh020 base -0.0004, Curl + Kink +0.0002 cm (pass); sh025 base +0.067, Kink
+0.072, Curl +0.134, Curl + Kink +0.132 cm, the same as before the fix (the measure does not depend on point order).
sh025 with a Curl stays t113 blocker 2, for the user's call; untouched.

pytest 1657 passed, 4 skipped.

### B2, round 7: t113 nits 3 and 4, should fix 3 (2026-12-04, branch `claude/grooming-v03-b2g-curl-fling`)

**Nit 3, the made mesh's rings** (commit 4dc2501). A reshaped lock's ring keeps only the rays its shape needs:
`effects_net.section_rays` simplifies each key's outline (and, partly applied, the outer envelope) as a closed polyline
within `SECTION_RING_TOL` 0.005 of the unit box, one ray set for the lock (`fx_sec_rays` on the spine). The ring
points sit on the shape's own rays, stretched to the section box. The first build placed them on physical angles: on a
lock wider than thick the rays missed the corners, 29 % of a box's hair outside on hair_back_05; corrected before the
commit. Rays a ring: ellipse 32, rounded box 25, star 5 / 0.45 17, diamond 4 (+ the envelope's few when partial).
Measured (sandbox `t109_meshsize.py`, `out/meshsize/`; Helen edited, star with Override mesh):

| | 3 locks reshaped | every lock reshaped |
|---|---|---|
| output 2 prims, before (128 rays) | 41,212 | 381,052 |
| output 2 prims, after | 25,228 | 50,716 |
| mesh publish USD, before | 512,001 B | 4,675,308 B |
| mesh publish USD, after | 316,073 B | 628,403 B |

Without a reshaped lock: 23,932 prims and 300,024 B both ways. Hair outside the made mesh (drawn_01, hair_back_05,
hair_bang_11; star, ellipse, box, diamond, keys, star at amount 0.5): 0-0.021 %, as with 128 rays (0-0.024 %).
grooming-check (B4) told: a ring has NL points, on the shape's rays.

**Nit 4, a deleted drawn lock** (commit ad7a5c7, the lead's call: keep it). `remove_drawn_lock` drops a deleted
drawn lock's id from effects and density layers alike (v0.2b's rule); a lock that goes MISSING keeps its id
(orphans, B1's pytest `test_a_missing_lock_hands_its_effects_on_and_a_deleted_drawn_lock_leaves_them`). Proven in
hython (sandbox `t109_drawn_delete.py`, Helen edited): a Kink and a density layer on drawn_01 (274 strands): only lock
62 changes; delete: both drop id 62, its skin goes to lock 39; undo: id 62 in both, 274 strands, lock 39 as before.
Section 5's wording now says so.

**Should fix 3, a committed edit on a curled lock** (commit 0f28e85). Profiled (sandbox `t109_lenprof.py`): the
added Length's own VEX, v0.2b's cut-or-extend loop, took 0.21-0.30 s on hair_back_05's curled strands (~200 points
each), with or without its point reads and writes; an empty snippet 0.1 ms. So an added Length's prim wrangle now sets
only the strand's factor (`fx_lm`) and `fx_length_points` places each point by arc length (`primuvconvert`), in
parallel; the base Length keeps v0.2b's code (output 1 byte-equal: sh020 / sh025 rest and frame 30, Helen within
v0.2b's hashes). Length's results as before (set 10 cm 9.999-10.000; add / subtract 2 cm +1.96 / -2.04; scale 0.500x;
random 0.50-1.00x; cull the same 1,520 of 3,040). A committed Length edit on curled hair_back_05 (Curl, Kink on it):
**0.291 / 0.294 s** display (limit 0.3; t113 0.418, two quiet runs); Kink added there 0.271-0.274 s. The margin is
small. A prefix cache (reusing the strands under the edited effect) was not needed for this and is not built.

pytest 1659 passed, 4 skipped.
### B5b: t113's items for B5 (2026-12-04, branch `claude/grooming-v03-b5b-t113` from ab7046f; sandbox t112 `out2/`)

- **Should fix 5:** `qc_metrics.judge_clump`. A Clump level with no clump of 2+ strands (e.g. 90 cm on Helen) is now "not
  judged" with its reason, never a crash (`test_clump_level_without_a_clump_is_not_judged_never_a_crash`).
- **Should fix 4:**
  - accept's `--base` is now pure v0.2b: `git archive d3cd8e3` (SCHEMA 7), t112 `v02b_suite/`.
  - Definition 1 no longer depends on which old runs were drawn. A lock passes on an old state's bytes, or (for the
    locks v0.2b itself varies on) within v0.2b's largest run-to-run move of that lock.
  - That spread was measured over 10 v0.2b runs of each of 7 Helen scenes (70 runs): at most 1.8e-05 cm.
  - Result: every Helen / t97 / t98 / v0.1 scene passes, shots exact, publish USD and mesh the same SHA-1.
- **Blocker 1 guard:** `accept_v03_check.py curl_all`, Curl r 0.5 cm on every lock, 0.05-0.4 turns/cm. It **fails as
  expected** until B2 fixes it:

| turns/cm | locks over 4x radius | roots moved (cm) | radius rel. error p95 | turns rel. error p95 | leak |
|---|---|---|---|---|---|
| 0.05 | 0 | 0.0 | 0.010 | **0.43** | 0 |
| 0.08 | 14 | 21.2 | 14.0 | 0.95 | 0.29 |
| 0.12 | 16 | 21.2 | 14.4 | 2.35 | 0.38 |
| 0.16 | 16 | 18.9 | 14.6 | 0.87 | 0.40 |
| 0.25 | 6 | 18.9 | 11.7 | 0.88 | 0.16 |
| 0.4 | 2 | 12.1 | 10.6 | 0.91 | 0.07 |

  Even 0.05 fails on its turns (0.43), with no strand flung.
- **Run** (ab7046f + this branch, frame 0, quiet hours not guaranteed): 172 checks, **159 pass, 7 fail, 5 known, 1 not here**.
  - **Fails:** the 6 curl_all cases (blocker 1), and `i4_recook_kink_move_below_tilt` at **0.316 s** (limit 0.3). That
    step is an edit on hair_back_05 while it carries the Curl: the known curled-lock class, not re-run.
  - **Known:** `kink_add_1lock` 0.362 s and `length_set_1lock` 0.458 s, the option cases, and sh025 +0.1316 cm, as before.
- **Not done:** the timing steps were not re-run on a quiet machine; the curled-lock known list should name every edit on a
  curled lock (the lead's call).
- **Curl's turns measure (B2's finding, 2026-12-04; the limit stays 0.15).**
  - **The cause was the measure.** `curl_strand` summed the unsigned angle between consecutive offset directions. That
    also counts the offset frame turning where the base strand bends in 3D, and it always reads high. On a short curl
    the bend term is a large share: 0.39 at 0.05 turns/cm in the curl_all run, with no strand wrong.
  - **New measure:** the offset's signed angle about the strand in the base strand's transported frame
    (`transport_frame`), unwrapped, then the end-to-end turns.
  - **Checked:**
    - pytest `test_curl_turns_on_a_bent_strand_count_only_the_curl`: a base winding round a 2 cm helix. The old
      measure read +0.31 there, the new one 0.000; 1.25x turns still fails.
    - S2 probe (t112 `curl_metric/probe_s2.*`), 15 / 15: control turns 0.000 (was 0.009); 1.2x turns 0.200, fails
      (was 0.207); 2x radius 0.98, fails.
    - Whole-groom Curl (curl_all) on B2's fix 348d65e (worktree at feb6381, `curl_metric/curl_all_b2fix.*`): passes
      at every density. 0 locks flung, roots moved 0.0 cm, radius at most 0.021, turns 0.105 / 0.095 / 0.046 / 0.026 /
      0.011 / 0.005 (worst lock) at 0.05 / 0.08 / 0.12 / 0.16 / 0.25 / 0.4 turns/cm, leak 0.
  - `accept_v03_check.py` takes `B5_QC` (which qc_metrics.py to load), to check another build of the network with this
    checkout's grooming-check.
- **Section ring with outline vertices only (B2's 4dc2501, t113 nit 3).**
  - **What changed in the network:** a reshaped lock's ring now holds only the shape's outline vertices on its own rays
    (diamond 4, star 17, ellipse 32). Four vertices can be fitted by any shape (4 unknowns), so the ring check could no
    longer tell a wrong shape.
  - **Fix (the metric):** `section_map` now judges the ring as the polygon the mesh is, sampled 8 times along each side
    (`densify_ring`) before the fit. The limit stays 0.02.
  - **Checked:**
    - pytest `test_a_ring_of_outline_vertices_reads_its_shape_and_not_another`, on synthetic vertex rings: right shape
      0.0002 / 0.0015 / 0.0124 / 0.0167 (diamond / ellipse / box / star, rays rounded to the table's); wrong shapes
      0.089-0.246.
    - The 128-point ring test now reads 0.006 (sides against the shape's model between rays); its bound is now half
      the limit.
    - On B2's HDA (worktree at 5677526, contains 4dc2501; `ring_nl/section_b2.*`), Helen edited, each preset, the drawn
      outline and keys on drawn_01 / hair_back_05 / hair_bang_11: all 18 pass. Ring at most 0.0023 (star), outside
      0.000, bare cells over even at most +0.016 (each point at its own u).

### B2, round 8: an edit of the top effect without regrowing the lock (2026-12-04, branch `claude/grooming-v03-b2h-len-speed` from 87a734b, commit 7f73bde)

t113 round 2 read round 7's Length change at 0.39-0.44 s on its machine (-28 %), so not clearly under 0.3 s. Measured
here first (sandbox `t109_lenab.py`, `out/lenab*`; no other Houdini running; Helen fresh, frame 0, display Hair; Curl
on hair_back_05 / hair_bang_11 / hair_base_07 and a Kink on hair_back_05, then a Length on hair_back_05 added and
edited 9 times, each a committed edit; median of 10): A (8d90d3b, before round 7) 0.727 / 0.750 s, B (87a734b) 0.544 /
0.550 s. The same -27 % and far over the limit: the Kink above the Curl runs on the curled strands too, and a committed
edit regrew the whole lock.

**Built:** a lock with 2 effects or more keeps its strands as they stand under its top effect and after it (LockCache
slot `under:` + the hair's mode, `fx_prefix_tap` in the effects loop, put_derived, two states a lock). `fx_stack`
gives each lock the digest of its stack without the top effect (`fx_pkey`), `lock_keys` its key (`fx_prefix_key`) and,
when the lock's full key misses but that key is held, `fx_start` = fx_n - 1. The loop then takes the strands from
`fx_prefix_load` instead of `strand_tags` (a Switch: nothing upstream cooks) and runs the top effect alone. An effect
ADDED on top finds the state after the old top (it is its prefix). A lock with only base effects stores nothing extra.

| median of 10 (two runs) | B (87a734b) | now |
|---|---|---|
| edits of the top Length | 0.560 / 0.585 s | **0.167 / 0.171 s** |
| the Length added on top (the first of the 10) | 0.63-0.66 s | **0.249 / 0.253 s** |

- The hair from a hit equals the lock grown in full (the cache dropped, cooked cold): 630,155 points, 0 ulp apart.
- Output 1 byte-equal against 87a734b on sh020 / sh025 (rest, frame 30) and Helen fresh / edited; the undo cache
  grows 0-1.4 MB there (Helen edited's tilted locks store their states).
- Recook (Helen fresh): each edit grows the locks it reaches; Length added on the curled lock 0.16 s, Kink added 0.185 s.
- The tap costs 2 ms a full regrow (perfMon).
- **Not covered:** an edit LOWER in a curled lock's stack (the Curl's radius under a Kink) regrows it in full:
  0.46-0.55 s on hair_back_05 in both builds, over 0.3 s. Moving an effect is the same (Kink below Lock tilt 0.27-0.39 s
  across runs). Keeping a state per effect would cover it at more memory; not built.

pytest 1666 passed, 4 skipped.

### B5d: accept_v03 on b605588, Length changed references (2026-12-04, branch `claude/grooming-v03-b5d-length` from b605588; sandbox t112 `out4/`)

- **Changed references (the lead's call):** four Length option cases differ in bytes from fe9cc04 and are now expected
  (`LENGTH_CASES`): length_add_2cm, length_random_0.5_1, length_set_10cm_cut and length_subtract_2cm. Their own numbers
  pass.
  - Cause: B2 round 7. An added Length now sets its strand factor (`fx_lm`) and places each point with `primuvconvert`,
    instead of v0.2b's cut-or-extend loop.
  - Every other case is still held to fe9cc04's bytes, Length's scale and cull cases included.
- **Run** (b605588 + this change, pure v0.2b fixture d3cd8e3, frame 0; `ALLDONE exit 0`): **170 checks, 164 pass, 1 fail,
  4 known, 1 not here.** (The earlier run3 on 87a734b stopped at 08:03 with no error and no end line, killed from outside.)
  - All 20 byte-equal items pass (definition 1 over 10 v0.2b runs a scene).
  - The 6 whole-groom Curl cases now pass (B2's 348d65e + B4's signed turns): 0 locks flung, roots 0.0 cm, turns at
    most 0.105, radius at most 0.021, leak 0.
  - Committed edits on the curled lock now pass with the prefix cache: Kink added 0.192 s, Length 0.171 s.
  - Q16 B cost 1.947x cook (base median 6.29 s this run, 5.6 s in B5's), 2.87x points; a migrated scene 1.008x.
  - **Fail:** `i4_recook_kink_move_below_tilt`, **0.340 s** (limit 0.3). It moves the Kink on hair_back_05 under Lock
    tilt while that lock carries a Curl. A move is not a top-effect edit, so round 8's prefix cache does not apply and
    the curled lock regrows in full. For B2 / the lead: limit not moved.
  - **Known:** the 4 option cases that vary run to run; the fe9cc04 comparison (Kink + Length by intent, plus those 4);
    the share ramp (reported, not graded); sh025 f30 Curl + Kink +0.1316 cm.

### B5e: the lower-in-stack edit on a curled lock is known (2026-12-04, branch `claude/grooming-v03-b5e-known` from 0af156c)

- `i4_recook_kink_move_below_tilt` (0.340 s against 0.3, B5d's one fail) moves the Kink under Lock tilt on curled
  hair_back_05: a change lower in a curled lock's stack, which regrows the lock. That is the class "Lead's call after B2
  round 8" (d9cdb34) records as a known limit of v0.3.
- accept_v03 now lists it as KNOWN (`KNOWN_CURLED_LOWER`). The limit stays 0.3 s and the step is still measured: over
  the recorded band (0.55 s) it fails again, so a regression shows. Its locks half (grown = changed) is graded as before.
- Re-graded on 0af156c from B5d's sub-results (between b605588 and 0af156c only the plan and accept_v03's grading
  changed): **171 checks, 165 pass, 0 fail, 5 known, 1 not here** (t112 `out4/accept.json`; B5d's grading kept as
  `accept_b5d.json`). Known: the share ramp, the 4 option cases' run-to-run states, the fe9cc04 comparison (Kink and
  Length by intent), this edit, sh025 f30 Curl + Kink +0.1316 cm.

### Speed round, profile (phase 1, 2026-12-04; notes 20 and 22; branch `claude/grooming-v03-speed-profile` from 80496a1; sandbox `tests/t115_v03_speed/`)

**How it was measured.** Profile only: no code changed (B2 and B3 are editing in parallel).
- **Setup:** hython 22.0.466, head 80496a1, Helen fresh (`helen_v01` + `alib.fresh`), frame 0, display "hair" (full
  density), Houdini's default threads (32 on this PC).
- **Network:** `hou.perfMon` (cook and thread stats, CSV per scenario: `out/*.csv`, read by `t115_read.py` into
  `out/read.json`). Wall time of the display cook (what the artist waits for) and of output 1. Average cores in use =
  process CPU time / wall time. Locks regrown counted from the cache's puts.
- **Python:** cProfile of Update regions and of a panel release (`t115_py.py`, `out/py.json`).
- **Panel:** `GroomController` headless (`t115_prof.py`, scenario `panel`), with a counting adapter and a counting view:
  adapter calls (reads, cooks) and view calls (rebuilds) per action.
- One run each on a shared machine: read the numbers as +-15 %.

**What it costs now:**

| scenario | display (s) | output 1 (s) | cores in use | locks regrown | where the time goes |
|---|---|---|---|---|---|
| cold cook (two runs) | 5.7-6.1 (all) | | **4.0-4.2 of 32** | 61 | per-lock loop 4.4-4.7 s (hairgen / fit 3.4-3.7, effects 0.9-1.1); cache assemble 0.46-0.54; regions 0.23-0.32 |
| one-lock edit, hair_back_05 (3,040 strands) | 0.264 | 0.264 | 2.7 | 1 | loop 0.2; output 1's `groom_cache` 0.249 |
| one-lock edit, hair_bang_11 (small) | 0.064 | 0.276 | 1.4 | 1 | output 1's `groom_cache` 0.256 of 0.34 |
| ten-lock edit (hair_back_01-10) | **1.331** | 0.300 | 3.7 | 10 | 0.13 s a lock, one after another |
| Kink added on all locks | **3.754** | 0.272 | 4.0 | 61 | the whole loop again: hairgen / fit 1.99, effects 1.42 |
| that Kink edited (prefix cache) | 1.133 | 0.288 | 4.2 | 61 | fx_kink 0.50; region_cut 0.40 though the strands come from the prefix cache |
| Update regions | 3.198 (Python) | | ~2 | 0 | `logic.region_owners`: 1.49 M `_dist` calls (4.2 of 5.0 s under cProfile); region_mesh VOP 0.18 |
| panel: pick a lock | 0.02-0.06 headless | | | | 2 data reads, 3 isolate reads, 1 display cook; 3 view calls (properties, effects, tools) |
| panel: slider tick | 0.002-0.004 | | | | 1 read, 1 live write, no rebuild (good) |
| panel: slider release | **0.39-0.43** headless | | | | 5 data reads, **2 display cooks**, `lock_infos` 0.17 s (6,039 per-point Python reads), a full rebuild (tree, node, properties) |
| panel: idle poll | 0.0 | | | | nothing read (good) |

The display's own assemble (`hair_packed`) is cheap (6-17 ms). Output 1's `groom_cache` re-assembles the whole groom
(~250 ms) every time output 1 cooks, whatever changed.

**Top 5 hotspots, each with a fix, its gain and its risk to output 1's bytes:**
1. **The per-lock loop runs one lock after another:** about 4 of 32 cores on a cold cook (5.7-6.1 s); 0.13 s a lock on a
   ten-lock edit (1.33 s); 3.75 s for an effect on all locks. Each VOP is multithreaded, but on one lock's few thousand
   strands at a time.
   - *Fix:* cook the locks side by side. Either a compiled For-Each block (the Python SOPs inside the loop,
     `cache_store` and `fx_prefix_tap` / `_load`, must move out or become VEX first), or a Python batch that cooks K
     locks at once on worker copies.
   - *Gain:* cold ~6 s -> ~2-2.5 s (the largest lock, hair_base_07, bounds it); ten locks 1.33 -> ~0.4 s; effect on all
     locks 3.75 -> ~1.2 s.
   - *Risk to bytes:* medium. Each lock's strands are independent, so the result is byte-equal if the gather keeps lock
     order. hairclump::2.0 is already not byte-stable multithreaded (S1), so verify single-threaded byte-equal plus
     multithreaded within v0.2b's spread (accept_v03 i1).
2. **Update regions is 3.2 s of pure Python** (`logic.region_owners`: 1.49 M distance calls through `_dist`, plus sorted /
   sum generators).
   - *Fix:* vectorise with numpy: the prim centres against the spines in blocks, then argmin / argsort.
   - *Gain:* 3.2 -> ~0.3 s.
   - *Risk:* low. A pure function, testable in pytest against today's output on Helen's data; the same float64 sums and
     tie order give the same owners and the same bytes.
3. **Output 1 re-assembles the whole groom on every cook** (`groom_cache`, ~250 ms; t101 measured 1.4-2.5 s on the older
   build). In hair view it costs nothing unless something reads output 1 (publish, a shot, an object merge), but every
   such read pays it.
   - *Fix:* keep the merged output-1 geometry and replace only the changed locks' prims in place.
   - *Gain:* ~0.2 s per read after an edit.
   - *Risk:* medium. Prim and point order must stay exactly today's; check with accept_v03 i1 and the publish SHA.
4. **Effect edits redo work below the effect.**
   - A Kink edit on all locks loads the prefix from the cache, but `region_cut` still runs (0.40 of 1.13 s, 61 passes)
     although only hairgen reads it.
   - Adding an effect on top regrows the whole lock (hairgen / fit 1.99 s of 3.75 s), where an edit of that effect would
     use the prefix cache.
   - *Fix:* skip `region_cut` when the prefix is loaded; serve "add on top" from the same prefix cache as "edit the top".
   - *Gain:* edit 1.13 -> ~0.7 s; add 3.75 -> ~1.2 s (with 1, lower).
   - *Risk:* low. The prefix is the cached result itself, so the bytes are identical by construction; check with
     accept_v03 i4 / i1.
5. **The panel's slider release is 0.39-0.43 s on top of the cook.** It cooks the display twice, reads `lock_infos` point
   by point in Python (0.17 s), reads the data 5 times, and rebuilds the tree and node rows although only a value
   changed. A pick also cooks the display once (cheap when nothing changed).
   - *Fix:* one display cook per action; `lock_infos` read in bulk (`...AttribValuesAsString`, as `_spine_rows` does);
     after a value change, refresh properties only, without a tree rebuild.
   - *Gain:* ~0.3 s per release.
   - *Risk:* none to output 1 (panel only). B3's area: the note 10 flicker may share the cause.

**Targets to propose to the user** (Helen, frame 0, hair view, this PC; output 1 byte-equal kept):
- cold cook <= 3 s (now 5.7-6.1);
- a one-lock edit in hair view <= 0.3 s, including the panel's release (now 0.06-0.26 s of cook + 0.39 s of panel);
- a ten-lock edit <= 0.5 s (now 1.33);
- an effect on all locks: add <= 1.5 s, edit <= 0.8 s (now 3.75 / 1.13);
- Update regions <= 0.5 s (now 3.2);
- the panel: one display cook per action, no tree rebuild for a value change.

**Not measured:** the GUI viewport's draw of the hair (hython has no viewport); a cold cook in the GUI with the panel open;
the shot deform per frame (t56 measured ~1.1 s); Edit points drags (B7' measured them); memory; a second machine.

## Decisions (the user, 2026-12-03: every recommendation taken)

**Q1. One stack for the whole groom, or one per group / lock?**
- A. One ordered stack per node; each effect has a scope (all / groups / locks).
- B. A stack per group and per lock, inherited like settings (defaults -> group -> lock), as in C4D where each
  object has its own tags.
- C. Both: the node's stack plus per-lock overrides of an effect's values.

*Decided: A (recommended).* It is one list to read and order, and it uses the same scope model as density layers. Today's
per-lock values for clump / length / frizz keep working through the base effects (Q3). B multiplies the places an
effect can hide. C can come later if A is not enough.

**Q2. Which effects are in v0.3?**
- A. Clump (multi-level), Curl, Kink, Frizz, Length, Bend.
- B. A plus Wave and Twist.
- C. A smaller start: Clump levels, Curl, Frizz, Length; Kink and Bend in v0.3.1.

*Decided: A (recommended).* It covers the user's examples. Wave is Kink with a sine and can follow. Twist overlaps the lock's
`twist_add`.

**Q3. How do today's clump / length / frizz settings show?**
- A. As "base effects" at the top of the stack, with their per-lock values kept. The lock settings panel still
  shows Clump, Length, Frizz, and edits there edit the base effect for that lock.
- B. Only as effects. The settings rows go; per-lock values become effects scoped to those locks (migration makes
  one effect per distinct value).
- C. Leave them as settings beside the stack (two systems).

*Decided: A (recommended).* Migration is byte-equal, artists keep their sliders, and there is one system underneath. B
turns Helen's per-lock values into dozens of effects. C is against the "never a second system" rule.

**Q4. Is a spatial field (sphere / box / linear falloff) in v0.3?**
- A. Not in v0.3: scope, painted layer and ramp only; the field in v0.3.x.
- B. In v0.3: one field per effect (sphere / box / linear, remap, inner offset), placed in the rest pose with a
  viewport handle.

*Decided: A (recommended).* A painted layer covers what a field does on a scalp, and the viewport handle is new GUI work and
risk. The model keeps a `field` slot, so B can come without another schema change.

**Q5. How do influences combine?**
- A. Multiply inside an effect (scope x layer x ramp x field x amount), as Guide Process / Guide Mask. Blend modes
  only inside the painted layer's own mask stack (as density).
- B. A C4D-style influence list per effect with blend modes (Normal / Add / Subtract / Multiply / Min / Max)
  between the layer, ramp and fields.

*Decided: A (recommended).* It is predictable, matches Houdini, and the painted layer already has blend modes. B is for
when there are several fields (with Q4 B).

**Q6. May a clump level span several locks?**
- A. No: clumps stay inside a lock, as v0.1 decided, and per-lock caching stays.
- B. Yes, for an upper level only, scoped to a group: a group-wide clump pass after the cache, which every edit in
  the group pays for again.

*Decided: A (recommended).* A level bigger than a lock is what the lock itself already is (strands follow the lock's mesh).

**Q7. What happens to v0.2c (brush)?**
- A. v0.2c's lift / cut / length / clump brushes become painting an effect's layer (one system). Comb stays
  v0.2c's own direction field.
- B. v0.2c as planned, separate.
- C. v0.2c after v0.3, redesigned on the stack.

*Decided: A within C (recommended).* v0.2c comes after v0.3 and is built on the stack: its lift / cut / length / clump brushes paint an effect's layer, and comb stays v0.2c's own direction field. `grooming_v0_2.md`'s v0.2c section is to get a line pointing here (the lead's file). v0.2c's plan already says "brushes paint fields, not strands": an effect's painted layer is
that field. Building both would give two ways to cut hair.

**Q8. Gravity / wind in the shot?**
- A. Not in v0.3: Bend "world down" is gravity at rest only, and the shot deform carries it.
- B. A shot-time Bend after the deform (world direction, every frame, its cost on every frame).

*Decided: A (recommended).* It needs its own stage after the deform and a per-frame cost check. List it for v0.4 with sim
and collision.

**Q9. Is Amount / Variation (C4D's share of hairs and random spread) on every effect?**
- A. Yes, on every effect, with its seed.
- B. Only where it means something (Clump stray, Length random).

*Decided: A (recommended).* One rule for the panel, and both reference tools have it.

## Decisions: Section shape (added 2026-12-03; the user took every recommendation the same day, then changed Q13 to D after S4)

**Q10. How is a lock's or a group's shape stored?**
- A. One base Section effect, with a per-lock `section` setting resolved built-in (ellipse) -> defaults -> group ->
  lock, as Q3 does for Clump / Length / Frizz. The lock row's Section control edits it.
- B. One Section effect per scope, made when the artist picks a shape on a lock or group row.

*Decided: A (recommended).* The chain artists already use gives group defaults and lock exceptions without one effect per
lock (Helen has 61 locks). A painted layer or a ramp on that one effect still narrows it. The resolved setting is a
shape reference, not a number, so `_clean_overrides` gets a typed exception for `section`.

**Q11. Which drawn outlines are allowed?**
- A. Star-shaped from the centre (every ray from the centre crosses the outline once), which the editor checks
  and refuses otherwise.
- B. Any simple closed outline, a C or a crescent too, mapped by a general method (mean-value coordinates or a
  harmonic map), slower and harder to keep even.

*Decided: A (recommended).* It covers ellipse, box, diamond, star and most hand shapes. The area-keeping map is cheap and
exact for it. B can follow if a real lock needs it.

**Q12. Can Section shape move above other effects?**
- A. No: it is pinned at the bottom of the stack, under Clump.
- B. Yes, like any effect. Above Clump it reshapes clumps that were already made.

*Decided: A (recommended).* A section is where the strands lie before anything shapes them. Above Clump it would undo the
clumps' look.

**Q13. What does the made mesh take when the shape is only partly applied (a painted layer, a ramp, `amount` under 1)?**
- A. The section at the lock's mean weight: today's section and the shape blended by the mean `w` of its strands.
- B. The full shape wherever the effect reaches the lock at all.
- C. Today's section unless every strand has `w = 1`.

- D. The outer envelope: per ray from the section's centre, the larger of today's section radius and the shape's radius.

*Decided: D (the user, 2026-12-03, after S4; it replaces A).* S4 measured A leaving hair outside the made mesh:
- amount 0.5: 4.2 % on hair_back_05, 17.7 % in a tenth of hair_base_07;
- a ramp: up to 1.3 %, 29 % in a tenth.

D keeps it at today's level (0.07 % / 0.15 % past the root fan at amount 0.5; 0.00 % / 0.24 % with a ramp; today 0.13 %
/ 0.31 %): the mesh always contains the hair. The cost is that the mesh does not show the shape while it is partly
applied. Every preset lies inside today's box, so the envelope is today's box: the ellipse 1.27x, diamond 2.0x, star
3.0x the shape's area. With w = 1 on every strand the mesh is the shape itself.

**Q14. With Override mesh on, what sets the lock's size?**
- A. The card's measured width and thickness along the spine (`lock_width` / `lock_thick`, with Lock width x /
  thickness x and the per-handle width / thickness), as the made mesh uses now. Only the section's form changes.
- B. The shape's own size, set in cm on the effect.

*Decided: A (recommended).* It keeps the lock the size the modeller made it, and the made mesh and the hair already read
those values.

**Q15. Is the Section shape in v0.3 or after the other effects?**
- A. In v0.3, built with the stack (spike S4 next to S1-S3).
- B. In v0.3.1, after the stack ships with the six effects.

*Decided: A (recommended).* The user asked for it with the stack, and drawn locks need it most. Its cost is small: one
remap per point. The shape editor is new GUI work for the Design phase to size.

## Not in v0.3

- Spatial fields (Q4: v0.3.x; the `field` slot stays in the model).
- Effects listed as later in section 2.
- Animated effects and shot-time gravity / wind.
- Clumps across locks.
- Effect presets shared between assets ("custom team effects" stays on the v0.2 later list).
- Colour layers and melanin.
- Karma live preview.
- Several characters in one shot.
- Unreal export.
- Sim and body collision.
- Section outlines that are not star-shaped from their centre (Q11).

### The user's calls on t113 (2026-12-04)

- Should fix 1 (Show influence / Color by influence is a dead control): hidden until v0.3.1; the stub stays.
- Blocker 2 (done-when 6 on sh025 frame 30, Curl +0.13 cm, limit 0.1, traced to the base groom's piece deform):
  waived for v0.3 by the user. The limit is not moved; v0.4 replaces the shot deform (the shot reads the animated
  made mesh, roots follow the animated scalp, `grooming_v0_4.md`) and must meet it.
- Fix round assigned by the lead: B2 (063) blocker 1, should fix 3, nits 3 / 4; B3 (064) should fix 2, the panel half
  of 5, nits 1 / 2 / 5, the hidden toggle; B4/B5 (065) should fix 4, the qc half of 5, a whole-groom Curl acceptance case.

### Lead's call after B2 round 8 (2026-12-04)

- A committed edit of an effect LOWER in a curled lock's stack (e.g. Curl radius under a Kink) still regrows the lock:
  0.46-0.55 s (limit 0.3; the build before is the same). The drag stays under 0.3 s (Curl's 6-points-a-turn preview);
  only the release regrows. Recorded as a known limit of v0.3; a cache per effect (more memory) is the way, not built.
  The user was asked and said to go on ("tiep"); the lead took the recommended option.

### User look of v0.3 (t114, 2026-12-04; GUI Houdini on 0af156c, Helen copy, sandbox `tests/t114_v03_user_look/`)

The user's notes, recorded only: nothing is built until the user says so (the user's words: note the feedback, do
not rush, act only when told).

1. The Edit points strip ("20 locks", handles auto (10 to 12), - / +, tilt, width x, thickness x, Reset shape) must
   keep a fixed height, so the layout does not jump.
2. The Tool bar (Select / Edit points / Draw lock / Paint): icon-only buttons with a tooltip; the active tool does
   not expand to show its label. 2 px between the buttons.
3. Many parts of the panel push the main content down when they appear (e.g. an effect turned off shows the amber
   line "Off: the groom grows as if it were not there" above the On button, and everything under it moves). Lines
   that come and go must not reflow the panel (reserved space, or shown where nothing moves). Lead's reading, to
   confirm when this is worked on: in the same picture the button reads "On" next to a crossed-out eye while the
   effect is off, which reads as a contradiction.
4. The panel's spacing is inconsistent (the user's screenshot: Effects tab, Edit points in Section mode, hair_bang_01
   picked, about 1060 px wide). Lead's reading of the same picture, to confirm when this is worked on:
   - margins and gaps differ between the header, the Tool bar, the strip, the Locks / Effects tabs, the effect list
     (rows flush to the left edge) and the properties column (padded);
   - the strip is cut at the right edge ("Rese..." for Reset shape) at this width;
   - the stack's note says "Dimmed: what does not reach hair_bang_11" while the lock shown is hair_bang_01 (a stale
     name, a defect to check);
   - the properties say "Effects 1 reach it" while the list shows Length, Clump and Section shape undimmed.
5. Do not use Houdini's background: the effect stack's list shows Houdini's own grey behind its rows and below
   them, not the panel's palette (the user's screenshot, Effects tab). Houdini's style paints item views grey
   whatever their palette says (seen before on the loader's mesh tree, `tools/fx/grooming/CLAUDE.md` / root notes):
   the fix there was an objectName on the view's style rule and a delegate that paints every cell. Check in the live
   window, not offscreen (offscreen grabs do not show Houdini's grey).
6. Selected text in a number field is darker than the field's text, so it is hard to read (the Density field "150",
   selected: dark digits on the blue selection). The field's selection colours (selection-background-color /
   selection-color) need a pair that reads; add it to the contrast check's pairs.
7. The user asks for an option to update live while dragging (screenshot: Mesh display, Section mode with its grips).
   Today (read in the v0.3 build): a T / R / E handle drag in a mesh-only view updates the made mesh live
   (`grooming_points_state._live_mesh`, every `LIVE_MESH_S` 0.03 s, one undo step on release); a Section-mode drag
   (tilt, width, thickness) shows only the value at the cursor and applies on release; a view that draws hair never
   updates during a drag. To decide when worked on: Section mode live in mesh view, and an option for hair (e.g. at
   preview density).
8. Section mode: a drag to the right turns the section to the left on screen (screenshot: "Tilt +70 deg" after a
   drag right). A defect: the drag's direction must match the turn the viewer sees. Lead's reading, to check: the
   sign is fixed (+ for right) while the turn's look depends on whether the camera looks along the lock from root
   to tip or the other way; the sign should follow the view (the spine's tangent against the view direction).
9. The solo button of each effect row has no icon: an empty square beside the eye (the mockup showed "S").
   It needs an icon (and its tooltip), checked in the live window.
10. Picking one lock makes the panel flicker, repeatedly (screenshot: Locks tab, hair_bang_11 picked, Edit points
    in Section mode). Very unpleasant. To trace when worked on: which redraws run on a pick (the poll, the
    properties rebuild with "Effects on this lock", the Section strip, the state's pick write and its parm
    callback) and whether they loop; measure the number of rebuilds per pick in the live window.
11. The Effects tab is hard to read (the user did not see how it works): what "per lock" means on the base effects,
    and that every effect of every lock sits in one list (Q1: one stack per node, each effect with a scope). The
    "Dimmed: what does not reach <lock>" line reads as having no effect when nothing is dimmed. Ideas to weigh when
    worked on: filter the list to the picked lock / group, group rows by scope, a clearer word than "per lock" (all
    locks, numbers from Settings), and pointing to the lock's own "Effects on this lock".
12. Decided by the user (2026-12-04), to build only when the user says so; it changes Design A: the Effects tab moves
    next to the Parameters (the properties column on the right), not next to Locks. The left side keeps the lock
    tree. Click a lock or group in the tree: the right side shows its Parameters or its Effects, whichever tab is
    open. A lock (or group) that has effects gets an icon in the tree. Lead's reading, to confirm then: the Effects
    tab lists the effects that reach the picked lock / group, and an effect added there is scoped to it; the base
    effects (per-lock numbers) stay in Parameters / Settings.
13. "per lock" on the Automatic density row of the lock tree (v0.2a: the base density layer, each lock's own Density
    under every painted layer, locked) does not say anything to the user; the sentence is only in the tooltip
    (`ui_layers.py:79`, cut from "each lock's D..." earlier). The same word on the base effects (note 11). Find a
    clearer form (e.g. "from Density", or nothing but the tooltip) when worked on.
14. Decided by the user (2026-12-04), to build only when told: the top row (node path, asset, Hair / Mesh display,
    Color by, the icon buttons for deform, isolate, X-ray, settings) becomes a menu bar like an application's
    (File, Display, ...), and the buttons scattered over the panel, the footer's included, are gathered into its
    menus. Lead's note for then: list every button the panel has today and where it would go, as a mockup for the
    user (dcc-panel-design), before building.
15. The viewport HUD of Edit points (Section mode) needs a clearer layout (the user's screenshot). Lead's reading of it,
    to confirm when worked on: state rows (Editing, Picked handles, the handle mode with all four keys crammed in
    one label, Falloff, Handles) and key rows are mixed in one list; one action spans two rows ("Ctrl + A" alone,
    then "click + empty  All handles / none"); the panel-only action ("panel: + Tilt + field") sits among viewport
    keys. A grouped layout (what you edit and its state first, then the gestures of this mode, then picking, then
    Esc), one action a row, within what Houdini's HUD templates allow.
16. The user asks to move the Edit points strip (lock and handle, Section, handle count / auto / - +, tilt, width x,
    thickness x, Reset shape) into the viewport. Lead's proposal: Houdini's operation toolbar at the top of the
    viewport, where Houdini's own tools keep their tool parameters (a Python viewer state can show parameters
    there); the panel loses the strip, which also ends note 1's jumping. HUD sliders are the other way, for a few
    values only. Before building: a spike on what the operation toolbar can show (number fields, buttons, menus;
    "x1" / degree formatting not sure), then a mockup for the user.
17. "Why are some locks dense and some thin, and locks sliced lengthwise?" (the user's screenshot, Hair display).
    Lead's reading: the t114 copy's regions are out of date (t99 measured hair_bang_09 6,402 strands against
    hair_bang_11 210; 1,430 after Update regions); the locks not picked are drawn as packed see-through bands of one
    width (Houdini ignores curve width in packed prims), so they read as solid flat sheets; only the picked lock is
    real strands (X shows all as strands). The user to retry with Update regions and X. The band look that reads
    as the groom itself is a display issue to resolve (say it is a light preview, or draw it differently).
18. After Update regions and X the user still sees dense and thin locks. Measured (hython, the t114 suite 0af156c, Helen
    copy, frame 0, after `split_regions`; `tests/t114_v03_user_look/probe/density.json`): strands per cm2 of the
    lock's own mid section (width x thickness x 0.785) run from 156 (hair_back_06 / _18, 842 strands on 4.56 x
    1.51 cm) and ~181 (hair_bang_01 / _11 / _14 / _18) to 4,595-4,960 (hair_bang_09 / _10, 1,430-1,561 strands on
    1.09 x 0.36 cm); p5 / p50 / p95 181 / 367 / 3,664, a 30x spread. Cause: a lock's strand count is density x the
    skin its region gets (the split gives skin to the mesh lying nearest over it), not its own size, so stacked
    outer locks get little skin and narrow inner locks a lot. Design question for the user when worked on: grow a
    lock's strands from its section (as drawn locks already do: density x cross-section), or blend skin and section.
19. The locks still do not come to a point (the user's screenshot, Hair display: the strands' tips spread wide where the
    mesh ends in a point). B7' fixed the tip lookup (dtip p95 0.71 -> 0.22 cm) and added `tip_end_wide_worst`, but its
    limit 1.5 (set from the builder's own run; Helen 1.43) still lets a tip be ~1.4x the mesh's width there, which
    reads as blunt. Lead's reading, to trace when worked on: the tip's spread against the mesh's own point per lock,
    strand lengths ending at different places, and a target the user judges by eye (flipbooks of a few tips).
20. "Are many things slow because of too many loops?" (the user). What is known, not yet profiled: the per-lock
    For-Each runs the locks one after another and a cook used 20-36 % of 32 threads (t101); a one-lock edit at full
    density pays 1.4-2.5 s for merging the whole groom, not for the lock (t101); the panel's poll and rebuilds
    (note 10's flicker) may run more often than needed. To do when told: a profile with Houdini's Performance
    Monitor (cook time per node, per lock iteration) and of the panel (rebuilds per pick), then fix the largest.
21. Too many words: the effect properties read like a scientific report (the user's screenshot, Section shape: the
    kind line, the Off note, "Editing / Comes from", the preset's sentence, "Sized by the lock: ...", the per-lock
    and made-mesh sentences under LOCKS, the scope's sentence, "none: everywhere in its scope"). Explanations go
    into tooltips or a help button; the panel keeps labels and values. Applies to the whole panel (note 3's lines
    too). In the same picture the effect shows "Off: the groom grows as if it were not there" next to an "On"
    button with a crossed eye (note 3's contradiction again).
22. Lead's proposal after notes 18-20 (the user: "it sounds like nothing is optimised"): a speed round before v0.4.
    Profile first (Houdini's Performance Monitor on Helen: cold cook, a one-lock edit, ten locks, a pick in the
    panel), fix the three largest (e.g. locks cooked side by side in the For-Each instead of one after another, no
    whole-groom merge when one lock changes, the panel redrawing only what changed), with targets the user agrees
    first (e.g. a one-lock edit in hair view under 0.3 s, a cold cook under 8 s) and output 1 byte-equal kept.
23. Settings rows: the header already says "bold: set here, grey: inherited", yet every row repeats "tool default"
    (the source column). Drop the source words (the value's weight says it; where it comes from goes to the tooltip),
    and the per-row reset icon goes into the row's right-click menu (Reset to inherited / tool default).
24. A picked lock's row swaps its colour swatch for the Edit points curve icon (the lock being edited). The user sees
    no reason for it: the row's highlight already shows the pick, and the swatch (the lock's colour in the viewport)
    is lost exactly when it is needed. Keep the swatch; show "being edited" some other way if at all.
25. The lock rows' right-click menu has no reset (read in the t114 build, `ui._row_menu`: Hide / Show, Isolate, Frame,
    Confirm match, Flip root, Exclude from hair, colour, Delete missing lock). For locks with their own settings (the
    dot on the right) or an edited shape, the menu needs Reset settings (back to the group / tool default) and
    Reset shape, acting on every picked row, one undo step. Goes with note 23 (resets move into context menus).
26. Defect seen in the user's live Houdini (0af156c): Houdini's HUD raises KeyError 'locks' again and again
    (hudinfohandler.onHudUpdate -> panels.set, `_rowbyid[key]`): HUD values with a 'locks' key sent while the
    template on screen has no such row; the same class as B7''s KeyError 'through' (62971b9). Sent to B3 (064).
27. Decided by the user (2026-12-04): the base effects (Section shape, Clump, Length, Frizz) are hidden from the
    Effects tab by default; their numbers stay in Parameters / Settings per lock. The Effects tab shows only the
    effects the artist added (shared, by scope). Lead's note for the build: a view option (e.g. in the Display or
    Effects menu) can show them again for their on / off, masks and ramps; Lock tilt stays where it acts in the order.
28. Decided by the user (2026-12-04): handles can be inserted and deleted in place. Today + / - re-space every handle
    evenly (handle k at share k / (K - 1); the shape, tilt and width / thickness are resampled), so tuned handles move
    and no control point can be added at a bend. Build: Ctrl + click on the guide inserts a handle there; Del on a
    picked handle removes it; the other handles stay where they are (non-uniform shares stored per lock); one undo
    step each. "auto" and + / - keep re-spacing from scratch. The model (shares per handle), the network's
    interpolation (tilt's monotone rule and the moves' Catmull-Rom on non-uniform knots), the state and the panel
    all change; migration keeps today's even shares byte-equal.
29. The user asks to put the tool buttons (Select / Edit points / Draw lock / Paint) in the viewport too. Lead's
    proposal: an icon strip at the start of Houdini's operation toolbar (B3's spike: icon strips are possible), then the
    picked tool's parameters (note 16, option T); the radial menu gets all four tools; hotkeys for Draw lock and Paint
    from Houdini's free keys. The viewer's left tool bar is Houdini's own and takes no added buttons. The panel then
    loses its tool row (note 2 falls away). Depends on the toolbar refreshing after a viewport pick (B3's GUI spike);
    if not, radial menu + hotkeys, and a small icon row in the panel.

### B2, user look round: notes 8, 7, 19, 18, 17 (2026-12-04, branch `claude/grooming-v03-b2i-user-look` from 80496a1; sandbox t109)

**Note 8, built (0907651).** A section drag's tilt sign follows the view: per picked handle, at the drag's start,
`points_view.section_tilt_sign(tangent, look, up, right)`: the side of the section the viewer watches (the side facing
the eye, or the top when the lock is seen end-on) moves the way the mouse goes. Proven through `set_tilt` and the made
mesh projected by a camera (`t109_tiltsign.py`, hair_bang_11, 20 deg drag right):

| view | now | fixed + (before) |
|---|---|---|
| from the root side | ring turns clockwise (-20 deg) | the same |
| from the tip side | clockwise (-20 deg) | counter-clockwise: the defect |
| side-on | the near side moves right | moves left |

One view stays ambiguous (end-on from below, about 8.5 deg off the axis): the rule picks a side there.

**Note 7, built (36afc3a).** Section drags (tilt, width, thickness) are live in a mesh view like T / R / E
(`_live_section` -> `_live_write`, which `_live_mesh` now uses too); each tick starts from the data before the drag
(tilt adds, width multiplies). The state menu's "Live hair while dragging" (off by default) makes ticks cook in a hair
view too. Checked through the state's own methods on a stand-in state (`t109_livesec.py`): each tick equals one write
of its value (0 apart), the release is one undo step equal to one write, an undo gives the data before; Live hair off
in a hair view writes nothing while dragging. Tick cost, Helen, all threads (`t109_livetick.py`, median of 10):

| display | hair_bang_11 | hair_back_01 |
|---|---|---|
| write alone | 6.5 ms | 6.5 ms |
| guide | 34 ms | 34 ms |
| mesh | 61 ms | 60 ms |
| hair preview | 50 ms | 65 ms |
| hair | 57 ms | 116-128 ms |

The cook is the whole groom's, not the lock's (perfMon, mesh view): `made_mesh` is one detail wrangle over all 61 locks
(25 ms a tick), `lock_keys` 8 ms, `fx_stack` 6 ms. Making `made_mesh` per lock would take the mesh tick to ~35 ms; not
built (a speed-round item, note 22).

**Note 19, measured; the user's pick needed (limit unchanged).** `t109_tips.py` (Helen fresh, 61 locks). Every strand
runs the lock's full length (where strands end, p10 of u = 1.00 on every lock), and the spine stops 0.4-1.6 cm short of
the mesh's own point, where the mesh is still wide (hair_back_08: 3.9 cm). So the hair follows the mesh and stops on a
flat line: a blunt cut. Candidates made as post-processes of today's strands (to judge before any network change),
flipbooks `out/tips/look/sheet_<lock>.png` (mesh, A, B, C, D; flat and turned 50 deg) for hair_back_08 / _05,
hair_base_03, hair_bang_04 / _11:

| median over locks (p90) | A today | B point | C stagger | D mild |
|---|---|---|---|---|
| strand ends to the mesh's point / mid width | 0.14 (0.35) | 0.02 (0.05) | 1.05 (1.57) | 0.36 (0.49) |
| spread of the ends / mid width | 0.20 (0.45) | 0.03 (0.07) | 0.92 (1.63) | 0.28 (0.43) |
| where strands end, p10 of u | 1.00 | 1.00 | 0.80 | 0.96 |
| tip_end (worst) | 0.82 (1.45) | 0.41 (0.69) | 0.39 (0.85) | 0.69 (1.21) |

B: the last 20 % of each strand gathers to the mesh's point (85 % of the way at the end); C: each strand cut to
1 - 0.25 r^2 of its length (r its end's distance from the lock's centre line, + 0..4 % random), the edges end first;
D: B at 55 % with C at 0.15. In the pictures A ends flat where the mesh comes to a point, B follows the point, C
frays at the edges, D tapers part-way. To build the pick: B in `fit_to_lock` (the place at u -> 1 pulled to the mesh's
point), C as a per-strand length in the Length step; output 1 changes for every lock either way.

**Note 18, prototyped; the user's pick needed.** `t109_density.py` edits the two count lines of `region_frame` and
`groom_region_frame` (the Groom output's own loop) in this session only:

| rule (density x) | strands | per cm2 of mid section p5 / p50 / p95 | p95 / p5 | per cm2 of skin, p5 | locks under 100 / cm2 of skin | cold cook |
|---|---|---|---|---|---|---|
| c today: max(skin, section) | 118,705 | 181 / 367 / 3,664 | 20.3 | 150 | 0 | 12.8 s |
| a section (as drawn locks) | 52,820 | 170 / 227 / 367 | 2.2 | 10 | 27 | 11.4 s |
| b max(section, sqrt(skin x section)) | 70,693 | 181 / 320 / 888 | 4.9 | 37 | 25 | 11.7 s |

The densest today (per cm2 of mid section): hair_bang_10 4,960 (1,561 strands on 10.4 cm2 of skin, 0.32 cm2 of section)
-> b 922 (290) -> a 188 (59); hair_base_21 3,240 (7,397) -> b 817 (1,866) -> a 227 (518). The thinnest (hair_back_06 / _18,
156) stay. The cost: a takes roots off the skin under big regions, and the scalp shows through on the crown and the
back in `out/dens/look/sheet_density_1.png` / `_2.png` (scalp drawn as lines); b looks close to today with a third
fewer strands. Cook time barely moves (Detect + regions dominate a cold cook).

**Note 17, cost measured; the look needs a GUI flipbook.** The unpicked locks are packed copies (grey, Alpha 0.15) that
keep each strand's `width`, which the viewport draws inside a packed prim as a flat band of one width: hundreds of strands
make a sheet. `t109_ghost.py` (hair_bang_11 picked, the other 60 locks):

| look of the unpicked locks | points sent | prims | making the copies |
|---|---|---|---|
| A today (width kept) | 4,176,746 | 118,464 | 0.80 s (once a colour, then cached) |
| B 1 px lines (width dropped) | 4,176,746 | 118,464 | 0.83 s |
| C one strand in four, lines, Alpha 0.25 | 1,044,838 | 29,635 | 0.40 s |
| D the made mesh's outline only | 93,120 | 23,160 | 2.1 s in Python (a SOP would be ms) |

The headless GL ROP does not draw the viewport's see-through pass (B came out opaque), so its pictures
(`out/ghost/look/sheet_ghost_fringe.png`) cannot judge A-C; D reads lightest even there, the picked lock standing out.
A viewport flipbook in a GUI Houdini (no input) is needed before the pick. Proposal: C (a quarter of the points, so the
viewport draws 4x less), or D for the lightest.

pytest 1669 passed, 4 skipped (on 36afc3a). Not tested: the live drag in the GUI (`_view_dirs` from a real viewport,
the tick felt by hand), any of notes 17-19 inside the network.

### B2, note 28: insert and delete a handle in place, design (2026-12-04, not built; waits for notes 17-19)

The user's call (t114 note 28, through the lead): Ctrl + click on the guide inserts a handle there, Del on picked handles
removes them; every other handle stays where it is; one undo step each; "auto" and + / - still space every handle
evenly. Today a handle k always sits at share k / (K - 1) of the lock's length (moves, tilt, width, thickness), so
uneven handles need their shares stored.

**Model.** `Lock.shares` / `Edit.shares`: one share a handle along the lock (0 root .. 1 tip, strictly increasing),
[] = even, k / (K - 1). Only a lock with an insert or delete stores them; `clean_shares` writes [] again when the
shares are within 1e-6 of even. Old data has no `shares` and reads []: nothing changes, byte-equal. On a mesh lock a
share is along the MEASURED spine (where handle k's move is measured from, `at_lengths(P, L * s_k)`), so moving
handles never changes the shares. On a drawn lock it is along its curve, like today's k / (K - 1).
`spine`, `tilt`, `widths`, `thicks` keep one entry a handle. Stored as the prim array `f[]@edit_share` beside
`edit_cp` (empty = even).

**Interpolation on uneven shares** (`logic`, the VEX the same rule, each checked against the other as now). Empty
shares take today's code path unchanged, not a general formula that would equal it only to the last bit, so every
lock without an insert stays byte-equal (the hair loop moves on a 1e-6 change).
- Moves (mesh lock), Catmull-Rom on uneven knots: per segment the cubic Hermite with h_k = s_(k+1) - s_k and
  slopes m_k = (D_(k+1) - D_(k-1)) / (s_(k+1) - s_(k-1)), ends clamped (m_0 = (D_1 - D_0) / (2 h_0), the same at the
  tip). With even shares this is exactly today's uniform Catmull-Rom, so the general rule meets the old one.
  `catmull_rom`, `handle_weights`, `edited_spine`, `resample_spine`, `measured_handles`, the viewer state's
  `_preview_spine` and `VEX_SPINE_EDIT` (its marks `sk = L * share_k`, its x) take the shares.
- Tilt, width, thickness: the monotone rule on uneven knots (Fritsch-Carlson): deltas per share
  d_k = (t_(k+1) - t_k) / h_k, an interior slope 2 d_a d_b / (d_a + d_b) when both have the same sign, else 0,
  ends d / 2, then the Hermite with h_k. Every value between two handles still lies between theirs (the slope is
  at most 2 x either delta). `tilt_at` / `section_at` / `resample_*` and `VEX_TILT_FN` get a shares argument
  (`tilt_at_s(tl, sh, u)`; its 10 callers pass `edit_share`).
- A drawn lock's curve stays a uniform Catmull-Rom through its handles (`curve_points`); an insert adds a point
  on the curve, which moves the curve slightly, measured and said like a count change's gap.

**Insert at share s\*** (Ctrl + click on the picked lock's guide in Edit, the point nearest the click; s\* = the
measured share of that point of the edited spine, so it lands where the click is even on a bent lock):
- move: the new handle takes the move the curve has at s\* now (the stored place = where the guide is). The others
  keep their stored places. The curve passes through the same point there; its neighbours' slopes change a little,
  and the largest gap is measured (`insert_gap_cm`; expected well under `RESAMPLE_TOL_CM`, said when not);
- tilt, width, thickness: the value the lock has at s\* now (`tilt_at` / `section_at` with its shares), so the hair
  does not change there; between the new handle and its neighbours the monotone curve is redrawn through it (stays
  between their values);
- refused: a click within `SHARE_GAP` (0.03 of the length, or 0.5 cm, the larger) of a handle, past `HANDLES_MAX`
  (12) handles, or on a lock not picked. The new handle is picked, the others dropped;
- a lock with no edit gets its measured handles at the new shares (moves 0: the spine stays the measured one).
`lk.handles` becomes the new count.

**Delete** (Del in Edit with handles picked): the picked handles go, with their moves, tilts, widths and
thicknesses; the curve then runs through the neighbours (a bend made only by that handle goes). The root and the
tip are never removed (their handles are refused, said on the line); not below `HANDLES_MIN` (4). With no handle
picked, Del keeps today's Remove (exclude / delete a drawn lock). `lk.handles` becomes the new count.

**auto / + / -** (`set_handle_count`): even shares again. The moves are refitted from the uneven handles
(`resample_spine` with the old shares), tilt / width / thickness resampled by share; `shares` = [].

**Undo, gestures:** one `write_data` each, undo names "Insert handle" / "Remove handle" (`config.UNDO_SPINE`). In
Edit, Ctrl + click on a picked lock's hair does nothing today, so the guide (within the handle pick radius of the
drawn guide line, before the hair) takes it; Ctrl while dragging still snaps the tilt. 064 adds the HUD rows
("Ctrl + click guide: insert handle", "Del: remove handles").

**Checks:** pytest: [] shares give the same numbers as now (byte-equal arrays); even shares through the general rule
within 1e-12; insert keeps the curve within the measured gap and the tilt / width at s\*; monotone on uneven knots;
delete of root / tip refused; one undo step each. hython: the VEX against `logic` on uneven shares (accept_v02b t2
style), Helen's groom byte-equal with no insert, an insert on hair_bang_11 and hair_back_01 (gap, hair unchanged
away from the new handle). GUI (Ctrl + click, Del) only with the lead's OK.

Lead (2026-12-04): the design matches the user's ask; delete drops the handle's bend and leaves the neighbours (as
deleting a curve point in other DCCs). Built after notes 17-19; 064 adds the HUD rows.

Built by 072 (2026-12-06, branch `claude/grooming-v03-w2b-note49-wip`; sandbox `tests/t119_w2b/`, headless):
- As designed: `Lock.shares` / prim array `edit_share`; [] takes the old code path (logic and VEX), so a groom with no
  insert is the same. Insert / delete in `logic`, `insert_handle` / `remove_handles` / `handle_share_at` in the
  adapter, one undo step each; auto, + / - and a count change space the handles evenly again. Viewer state: Ctrl +
  click on a picked lock's guide in Edit, Del with handles picked (Del with none keeps Remove lock).
- Found while checking: `edit_share` exists on every spine once one lock has shares, and as a key attribute it
  recooked every lock on the first insert (other locks moved 0.0016 cm, the loop's run-to-run noise). It is now in a
  lock's cache key only when not empty, like `edit_tilt`: the other locks byte-equal.
- Helen (`accept_note28.py`, the note 49 split): no insert, output 1 against three runs of the build before (dab1173):
  0.0062 cm, equal to that build's own spread between its runs (0.0062 cm), so no change of ours shows. hair_bang_11
  bent (tip 2 cm), a handle halfway between handles 1 and 2: spine = logic within 2e-5 cm, the guide moved 0.016 cm
  at most, other locks byte-equal, one undo step, undo restores it; removing it again gives the hair byte-equal to
  before. hair_back_01 tilted with a handle width, a handle between 2 and 3: the network's width factor = logic within
  2e-7; VEX `tilt_at_s` = logic within 5e-6 on 4-12 uneven handles. Refusals (root, tip, near a handle, under 4
  handles) write nothing. pytest `tests/test_grooming_note28.py` (38).
- Not tested: Ctrl + click and Del in the GUI (needs the lead's OK); 064 adds the HUD rows. Not done: insert on the
  drawn lock was checked in pytest only.

### B2, note 18 option d: shared skin split by section (2026-12-04, prototype only, nothing in the HDA)

The user's call: drop a / b; prototype d. The density stays on the skin, and only the division of shared skin changes:
each owner gets its section's part of a shared skin prim, where today each gets 1 / share. Section here is the
floor's own measure, widest band x max(thickness, 0.3 width). Single-owner skin stays as today. The prototype edits
region_prims, region_frame, region_join and region_density (and the Groom output's copies) in this hython session
only. Sandbox `t109_density_d.py`, `t109_dens_patch.py`; sheet `out/dens/look/sheet_density_d.png` (c | d | ds,
the five views of the density sheets).

Two more variants show what d is made of: ds is d with skin counted as stacked when a lock's mesh lies within
1.0 cm of the nearest (today 0.1 cm), and dn is d without the section floor.

| | c today | d | ds | dn |
|---|---|---|---|---|
| strands | 118,705 | 117,887 | 111,925 | 99,926 |
| shared skin prims (of 24,320) | 9,626 | 9,626 | 21,114 | 9,626 |
| per cm² of mid section p5 / 50 / 95 | 181 / 367 / 3,664 | 181 / 378 / 3,597 | 211 / 651 / 1,705 | 27 / 369 / 3,597 |
| spread p95 / p5 | 20.3 | 19.9 | 8.1 | 133 |
| per cm² of each lock's skin min / p5 | 149.9 / 150 | 150 / 150 | 150 / 150 | 149.9 / 150 |
| 1 cm patches thinner than today by 5 % (of 576) | - | 138 | 359 | 197 |
| ... of the 150 patches today at 150/cm² or more | - | 37 (12 now under 150, lowest 133) | 93 (58 under, lowest 0) | 89 (30 under) |
| roots off their lock's skin (of 6,000 sampled) | 78 | 99 | 84 | 79 |
| own mesh over 1 cm farther than the nearest lock's | 232 | 264 | 313 | 228 |
| cold cook | 13.0 s | 12.8 s | 12.6 s | 12.3 s |

- Density x the whole scalp is 150 x 636.4 cm² = 95,462 strands. Today's 118,705 is that plus 23,243 from the
  section floor: 48 of 61 locks are on the floor. So the floor, not the skin split, sets most counts.
- d hardly moves the spread (19.9 against 20.3). Today's shared skin is mostly overlapping footprints, and the
  spread comes from locks whose widest band is much larger than their middle. The floor measures the widest band,
  the spread the mid section.
- d keeps every lock's skin at 150/cm² or more. In the 1 cm patches it still thins some skin against today. A
  shared prim's density is the owners' weighted sum, and d weights it toward the large-section locks, whose density
  is the floor's lowest. 12 patches that had 150 or more go under, the lowest to 133.
- Roots stay on their own lock's skin about as today (99 against 78 of 6,000 off it, at the prim borders).
- ds is the one that evens the spread (8.1), but it takes skin far from roots under floating mesh. Those roots move
  to the lock's start (root_far), so 359 patches get thinner and some go bare.
- The sheet shows no difference between c and d. The patch densities are measured on the final roots, which today
  are already under 150 in 294 patches (roots moved to the starts, thin under floating mesh on purpose).

Not tested: density layers (mask_read's `share` in VEX_MASK_* still divides by count), drawn locks, the GUI.

### B2, note 18: the section floor on the mid or mean section (2026-12-04, prototype only, nothing in the HDA)

The lead dropped d and ds and asked for two floors. Skin is divided as today; only region_frame's `section` changes
(and its Groom-output copy): (1) the spine's middle point, (2) the mean along the length, each band weighted by its
length. Sandbox `t109_density_d.py` (variants f1 / f2), sheet `out/dens/look/sheet_density_floor.png` (c | (1) | (2)),
flare close-ups `out/dens/flare/look/sheet_hair_back_{16,08,20}.png` (mesh | c | f1 | f2).

| | c today (widest band) | (1) mid | (2) mean |
|---|---|---|---|
| strands | 118,705 | 112,014 | 107,252 |
| per cm² of mid section p5 / 50 / 95, spread | 181 / 367 / 3,664, 20.3 | 171 / 307 / 3,664, 21.4 | 112 / 296 / 3,664, 32.7 |
| per cm² of mean section p5 / 50 / 95, spread | 240 / 356 / 4,446, 18.6 | 205 / 330 / 4,446, 21.7 | 150 / 276 / 4,446, 29.6 |
| per cm² of the widest band min / p5 / p50 | 163 / 175 / 328 | 127 / 145 / 282 | 82 / 106 / 213 |
| per cm² of each lock's skin min / p5 | 149.9 / 150 | 149.9 / 150 | 149.9 / 150 |
| 1 cm patches thinner than today by 5 % (of 576), lowest ratio | - | 45, 0.51 | 63, 0.49 |
| roots off their lock's skin (of 6,000) | 78 | 96 | 122 |
| cold cook | 13.0-16.3 s | 14.1 s | 14.7 s |

- The spread's high end is not the floor. The p95 locks (hair_bang_09 / 10 / 19 / 20, hair_base_20 / 21) own
  10-56 cm² of skin under a thin lock, and their counts are density x skin (hair_bang_10: 10.4 cm² of skin, 0.33 cm²
  of section, 1,561 strands, 4,960 per cm² of mid section). A floor only lifts the low end, so neither floor moves p95,
  and both lower p5: the spread gets worse (21.4, 32.7).
- hair_bang_09 / 10 and hair_back_05 do not taper (widest band 1.0-1.2 x the middle); every floor leaves them as
  today. The locks that flare are hair_back_16 / 08 (8.8 cm at 0.85 of the length, 1.76 x the middle) and
  hair_back_20 / 04 (1.24 x). Their strands halve with (1): back_16 2,992 -> 1,500, back_20 3,224 -> 1,533. The flat
  close-ups show the flare going from solid to streaked in both (1) and (2).
- Lower floors give back thin skin only where today's floor put extra roots: the lock's skin returns to 150 / cm², so
  45 / 63 patches are thinner than today but none under the set density by count.
- Density layers: VEX_MASK_* (`share` in the apart test) and `grooming_masks` divide a shared prim by its owner count,
  the same split as today's region_frame, so they stay right as long as the skin division stays as today. The floor
  reaches them through `apart_ld` (the lock's density), so any floor change carries over. Under d (split by section) they
  would have needed the same weights.

Not tested: density layers on (none in the Helen test), drawn locks, the GUI.
26. Houdini's HUD raised KeyError 'locks' again and again in the user's live session (v0.3 build 0af156c:
    `hudinfohandler.onHudUpdate` -> `panels.set`, `self._rowbyid[key]`). The state sent values for rows the
    template on screen did not have: the record's tool / step / mode (`points_keys.STATE`) can change without the
    state switching its template (the panel, Draw lock ending, an undo, Paint's rows left up), and `show()` filtered
    the values by the template the RECORD asked for, not the one on screen (B7''s 'through' at Esc, fixed one call
    site at a time in 62971b9). Which action the user took is not known. Fixed for every path in B3 (064,
    2026-12-04): the state remembers the template it put up (`_hud_sent`; None on entering, since Paint may have
    put its own rows up), and `show()`, the only sender of values, goes through `points_keys.hud_send`: the
    record's template goes up first when it is not the one on screen, then only the values that template has
    rows for. `tests/test_grooming_hud_send.py` holds every record (tool x step x mode) against every template
    that can be on screen (each of this state's, Paint's, none), every row with a value against the record's
    values, and the state's source to that one path. Not checked in a GUI Houdini.
30. Decided by the user (2026-12-04): the skin split (regions) updates by itself, only when a lock is added (drawn,
    duplicated, pasted, Detect) or deleted, or a root moves; never on other edits. No Update regions button to
    remember. Lead's notes for the build: update only the skin near the changed roots (the locks whose footprints
    touch it), so a change stays local and fast; Update regions stays in the File menu for a full re-split. Goes with
    the speed round's item 2 (`logic.region_owners` vectorised, 3.2 -> ~0.3 s). One undo step together with the
    edit that caused it.
31. Asked by the user (2026-12-04), to prototype: "each lock grows on its own", as a node option beside today's shared
    skin. Each lock's roots come from its own footprint on the scalp (its root area under its mesh, as drawn locks
    already do); strands = density x that footprint; stacked locks each grow their share (denser where layers
    stack); editing one lock never changes another's count. A fill step gives skin no lock covers to the nearest
    lock. Measure on Helen against today: density per cm2 of section (spread), bare skin, total strands, cook; sheets
    in the usual views, then the user picks.
32. "Can't density be removed completely?" (the user). Lead's reading, to confirm: the Automatic layer is locked (each
    lock's Density, not deletable), and painting a layer to D = 0 still leaves hair because the section floor lifts a
    lock with too few strands back to its floor (48 of 61 locks sit on it, note 18). A density painted down on
    purpose should win: the floor should apply only to skin the split gave a lock by accident, never against a
    painted / filled layer or a Density set low. Exclude from hair stays the way to drop a lock's hair entirely.
33. "How do I raise the scalp's resolution to paint, and swap in another scalp?" (the user). Today: Advanced ›
    Region subdivisions (`region_subdiv`, 0-4, x4 polygons a level; the brush paints on SCALP_FINE), then Update
    regions; another scalp goes into input 0 "Scalp (UV)", then Update regions (Detect if the hair mesh moved too).
    Not verified: whether painted density / effect masks survive a resolution change or a new scalp (the regions are
    read back by position; the masks' storage is not confirmed). To do: masks carried to the new grid by position
    (or UV) with a line saying so; the resolution reachable from the panel (Parameters or the Display menu), not
    only Advanced.

## Fix round after the User look (t114): plan (lead, 2026-12-04; work starts Sunday 2026-12-06, the user's call)

Notes 1-33 above are the input. Built already on the lead branch (c97003a, not yet checked in a GUI): note 8 (tilt drag
follows the view), note 7 (Section drags live in mesh view; "Live hair while dragging" menu item), note 26 (HUD
KeyError 'locks'). Decided, not built: notes 12, 14, 16, 27, 28, 29, 30. Decided to keep: note 18 option c (today's
strand count; the prototypes d / floors / own measured, none narrows the spread).

### Picks still open (the user answers before Sunday's start; lead's recommendation first)

| # | Question | Options | Lead |
|---|---|---|---|
| P1 | Panel layout (notes 12, 14) | A all in menus / B menus + Hair combo and view toggles kept | B |
| P2 | Effects tab (notes 11, 27) | A grouped by scope / B flat with scope chips + "Reaching it / All" | B |
| P3 | Edit points strip (notes 1, 16, 29) | T operation toolbar with the 4 tools first / F fixed 36 px strip | T (synthetic-event spike passed; real click not yet) |
| P4 | HUD (note 15) | the grouped layout on the board | yes |
| P5 | Hotkeys | L = Draw lock, B = Paint | yes |
| P6 | Tips (note 19) | A today / B last 20 % gathers to the mesh point / C staggered / D mix | B |
| P7 | Unpicked locks (note 17) | D made-mesh outline / C one strand in four | D |
| P8 | Thin locks over large skin (note 18) | keep c + a "denser than its section" warning and fix hints / build "own" (note 31) | keep c + warning |
| P9 | Density painted to 0 (note 32) | the section floor never lifts a lock against a painted / set low density | yes |
| P10 | Speed targets (note 22) | cold <= 3 s; one-lock edit incl. panel <= 0.3 s; ten locks <= 0.5 s; effect on all: add <= 1.5 s, edit <= 0.8 s; Update regions <= 0.5 s | approve |
| P11 | GUI runs on the secondary monitor during the round | allowed / ask each time | ask each time (the user: "GUI thì từ từ") |

### Work packages (one session each; files do not overlap; order inside a package as listed)

- **W1 Panel and HUD (064, Opus)** - after P1-P5:
  1. Layout: lock tree left, Parameters | Effects tabs right (12); menu bar with every button placed (14); tools and
     Edit points parameters in the operation toolbar, or the fixed strip (16, 29, 1); Effects tab without base
     effects, "Show base effects" in the menu (27).
  2. Few words (21, 23, 3, 11, 13): explanations to tooltips / a help button; no "tool default" column; resets in
     context menus (23, 25: Reset settings / Reset shape on picked rows); no line that pushes content; On/Off without
     contradiction.
  3. Defects: stale names and counts (4), Houdini grey behind the stack (5, checked in the live window), selected-text
     colours (6), solo icon (9), swatch kept on a picked row (24), flicker on pick (10, rebuilds counted), HUD layout
     (15) incl. note 28's rows.
  4. Grabs at 400 / 760 / 1100 x UI 1 / 1.5, contrast pairs, pytest; real-input GUI pass when the user allows.
- **W2 Network and Edit points (063, Opus)** - after P6, P7, P9:
  1. Tips B in fit_to_lock (19); unpicked-lock display D (17); density floor never against painted / set-low density
     (32); the "denser than its section" warning data for W1 / W3 (18).
  2. Handles inserted / deleted in place (28, design block "B2, note 28").
  3. Regions update by themselves on added / deleted locks and moved roots, locally (30), with the vectorised
     region_owners from W4.
  4. Masks carried by position when the scalp's resolution changes or the scalp is swapped; resolution in the panel's
     reach (33; check first how masks are stored).
  5. Output 1 byte-equal wherever behaviour is not meant to change; accept_v03 kept green; notes and plan blocks.
- **W3 Speed (065, Opus)** - after P10: the profile's top 5 (block "Speed round, profile"): locks cooked side by side,
  region_owners in numpy (shared with W2.3: W3 writes the function, W2 calls it), output 1 replaces only changed
  locks, effect edits skip unneeded work, the panel's release (one cook, bulk reads; with W1's flicker fix).
  Byte-equal single-threaded; numbers against the targets.
- **W4 Check (060, Sonnet, independent)** - after W1-W3 merge: every note 1-33 pass / fail with evidence, the targets,
  regressions (accept_v03, pytest, old scenes); the GUI pass when the user allows.
- **Then** the user's second look at v0.3, then PR and the merge to main on the user's word.

Not in this round: Show influence (v0.3.1, note S1 of t113), a cache per effect for lower-stack edits (known limit),
"own" growth (note 31, unless P8 picks it), effect presets across grooms.

- Note 34 (2026-12-04, added after the plan): the user isolated a lock, made a density layer and painted, and the
  scalp showed no mask (screenshot: scalp green with its wireframe, the lock's strands). To check first: painting
  on the density layer instead of a paint layer under it; the Paint strip's view on Result / Roots instead of
  Layer; a stroke outside the isolated lock's skin. If none, a defect (Paint's display under isolate is not covered
  by any test). Either way the panel must make it obvious which layer is painted and what the scalp shows: W1 / W2.
  Follow-up (the user): the mask showed only after clicking Result again on the Paint strip. A defect: entering Paint
  (here under isolate) does not apply the strip's selected view to the scalp until it is clicked. On entering Paint the
  scalp must show the selected view at once. W2 (the paint state) with W1 (the strip).
- Note 35 (2026-12-04): painting 0-1 shows a many-coloured scalp (the user's screenshot, Paint on Result): Result is
  the final density in strands per cm2 over all layers (dark blue to green, yellow, white), not the 0-1 mask; the
  blocky stroke is the coarse fine scalp (one value a prim; note 33). Reads as wrong. To do (W1 / W2): Paint opens on
  Layer (the mask being painted, grey 0-1); Result is the second view; the colour legend and unit sit in the viewport
  while Result is shown.
- Note 36, decided by the user (2026-12-04): the fine scalp's subdivision gets a choice, Catmull-Clark (default) or
  Bilinear (today). Catmull-Clark points are projected back onto the input scalp's surface (closest point, with its
  normal / UV), so roots stay on the real skin and the animated scalp still carries them; only the grid gets
  smoother for painting and regions. Measure roots-to-skin (must stay ~0), masks and regions carried across the change
  (note 33), cook / Update regions cost at 1-2 levels, and an old scene's result (bilinear kept for scenes saved
  before, so they open unchanged, unless the user says otherwise). W2.
- Note 37, decided by the user (2026-12-04): a "swap scalp" workflow. Today (read, not tested): regions read back by
  position, roots re-snapped to the new skin, masks' storage unconfirmed (note 33), the animated scalp must keep the
  rest scalp's point count, drawn locks stay in scene space; a scaled scalp leaves the hair mesh, drawn locks and masks
  off. To build (W2):
  1. Detect a changed scalp input and say so in one line (topology / size changed).
  2. Carry regions and masks to the new scalp, by UV when both share one, else by closest position; report where the
     transfer is poor.
  3. A "Fit to the new scalp" action: the transform (move / rotate / scale) from the old scalp to the new one, applied to
     drawn locks, lock edits and masks; a line asks modelling for the hair mesh at the same scale.
  4. One undo step. Tests: a remeshed Helen scalp (same shape), a scaled one (0.9 / 1.1), an animated scalp of the new
     count; roots-to-skin, mask match, regions match.
- Note 38 (2026-12-04): masks live in two places (density layers in the lock tree, effect masks in the Effects tab)
  and Lock width / thickness / Twist have none. Superseded in direction by note 39.
- Note 39, the user's design direction (2026-12-04), like Substance Painter's material / mask slots:
  - Each row (all locks, a group, a lock) carries two slots, Density and Effect. Picking a slot opens its own layer
    stack.
  - Density slot: density layers; each layer has masks, and filters on a mask (blur, levels, ...).
  - Effect slot: effect layers (Curl, Frizz, Length, thickness, ...); each with masks whose sources are hand paint,
    by id (lock / group / clump), random, an attribute, ...; a mask is bound to the parameter of the effect it drives
    (e.g. Curl's radius), not only to the effect's overall amount.
  Lead's reading, to confirm with the user before design: it changes Design A / notes 11, 12, 27 and 38 (slots per row
  instead of one Effects tab), adds mask sources and filters (the network) and per-parameter bindings (model and
  network). Size: a design round with mockups, then model + network + panel; likely its own part (v0.3.1 or folded
  into v0.4's planning), not Sunday's fix round. Lock width / thickness / Twist become effects in the Effect slot so
  they can be masked.
  - The user's alternative (2026-12-04): the two slots are Scalp and Guide. Scalp = where and how much hair grows
    (density layers with masks and filters, the regions, roots); Guide = how it looks (the lock's shape from Edit
    points, and every effect incl. length / thickness / width / twist with their masks: paint, id, random, attribute,
    ramp, bound to parameters). Lead: mock up both splits (Density | Effect and Scalp | Guide) side by side in the
    v0.3.1 design round; make clear a slot says what is changed, not where a mask is painted.
  - Decided by the user (2026-12-04): the two slots are **Skin | Guide** ("Skin", not "Scalp"). The Skin slot holds
    density layers and **colour layers**: hand-painted colour or a texture on the skin, carried to each strand from its
    root (and along it where a layer says so) as the hair's colour attribute for lookdev / render. Colour layers and
    melanin were on the "later" list since v0.2; they come in with the slots. To settle in the design round: the
    attribute names and space (Cd, melanin / pheomelanin for Karma's hair shader), root-to-tip gradients, texture UVs
    from the scalp's UV, publish of the attribute.
- Note 40 (2026-12-04, defect): while a lock is isolated the eyes still take clicks; the icon does not change and the
  viewport does not change, yet the rows go dim (screenshot: hair_bang group under isolate, Density 2 / Fill 1 /
  Paint 2 and the locks). Three states disagree. Fix (W1): under isolate an eye click either does what it shows
  (icon, dim and viewport after isolate ends, said in its tooltip) or is refused with a tooltip; rows dim only for
  what the viewport really hides. Check density / mask layer eyes too.
  Decided by the user (2026-12-04): under isolate the eyes take no click (refused, tooltip says isolate is on). The
  isolated row's eye becomes a focus icon; every other row's eye goes dim. Ending isolate puts every eye back as it
  was.
- Note 41, the user's idea (2026-12-04): a display of every lock's root area on the skin, so the artist tunes locks
  that do not fight over density: while editing roots, avoid other locks, rearrange root places, or resize a root.
  Lead's reading for the design: a Display view "Root areas" colouring the skin by owning lock, overlaps (shared
  skin) marked, bare skin marked, the picked lock's area outlined; it stays on during Edit points and updates live
  as a root moves (with note 30's local update). Resizing a root is new: a per-lock root-area size (today the
  footprint is fixed at 0.5 x the widest band of the lock's first tenth), set by a viewport gesture on the root (a
  ring to drag) and a field, one undo step, regions updated locally. Goes with the Skin slot of note 39.
- Note 42 (2026-12-04): the Section setting's value "Today's" (the section as before Section shape: strands on the
  mesh card's surface, a drawn lock's ellipse) means nothing to the user. Rename it "From mesh" ("Ellipse" on a drawn
  lock) wherever it shows (Settings, the presets strip, tooltips, the made-mesh line). W1.
  Changed by the user (2026-12-04): the name is "Measured" (the section measured from the card when the lock is
  converted, stored in the lock; see grooming_v0_4.md), not "From mesh".
- Note 43, decided by the user (2026-12-04): the eye column shows the row's state and is its switch.
  - An excluded lock shows a "ban" icon instead of the eye; a click on it includes the lock again (back to the eye),
    one undo step, regions updated as for any exclude (note 30).
  - Under isolate (note 40) the isolated row shows the focus icon; a click on it ends isolate (every eye back as it
    was); the other rows' eyes stay dim and take no click.
  - Tooltips say what a click does. W1.
- Note 44, decided by the user (2026-12-04), replaces note 31 ("each lock grows on its own" is dropped): a Territory
  layer in the Skin slot (note 39). The automatic split stays the base; on top, painting with a lock picked gives that
  skin to the lock (taken from its owner), erasing gives it back to the automatic split; on shared skin a painted
  weight sets each lock's part instead of an even split; a lock's territory can be locked against others. Shown with
  the Root areas view (note 41), strand counts update as you paint. Note 30's automatic update keeps painted
  territory and re-splits only the automatic part. Part of v0.3.1 (Skin | Guide).
- Note 45, decided by the user (2026-12-04): a new Territory or Density layer starts with two mask layers inside it
  that hold its automatic masks, so the automatic part is visible and editable like any layer: the artist can turn one
  off, lower its opacity, or paint a layer over it. Purpose: clarity (nothing hidden behind "Automatic"). Lead's
  reading of the two, to confirm in the v0.3.1 design round: Territory = "Auto: split" (the automatic ownership)
  and "Auto: root areas" (each lock's footprint); Density = "Auto: lock density" (each lock's Density setting over its
  skin) and "Auto: coverage" (where the layer's scope has skin at all).
  Corrected by the user: ONE automatic mask per layer, not two. A Territory layer starts with "Auto: split" (the
  automatic ownership); a Density layer starts with "Auto: density" (each lock's Density over its skin). The lead's
  two-per-layer reading above is withdrawn.
- Note 46, decided by the user (2026-12-04, the user's own tree sketch): every row has the two layers from the start,
  not added by the artist: `Territory (auto) > Base (auto)` and `Density (auto) > Base (auto)`. Painted / fill layers go
  above Base; Base can be turned off or lowered. Lead's proposal, to confirm: present on All locks, groups and locks;
  folded by default (61 locks x 4 rows would flood the tree); a small marker on rows whose layers were changed by hand.
  Changed by the user (2026-12-04): like Substance Painter, each row shows its slots as small cells on the row (e.g.
  Territory, Density, and Guide per note 39); a click on a cell opens that slot's layers under the row (only that slot's),
  a second click closes it. Nothing is folded / unfolded by a chevron for these layers; a cell whose layers were changed
  by hand shows it on the cell. Replaces the lead's "folded by default" proposal above.
  Corrected by the user: a row has exactly TWO cells, Skin and Guide. Clicking Skin opens the Skin layers under the
  row (Territory (auto) > Base (auto), Density (auto) > Base (auto), colour layers, the artist's layers); clicking Guide
  opens the Guide layers (the shape and the effects). Not a cell per layer type.

- Note 47 (the user, 2026-12-04): the only way to make a lock by hand is Draw lock (a freehand drag from the skin,
  fitted to at most 12 handles within 0.25 cm); there is no pen tool or other tool that is easier to control.
  Recorded only, not decided. Lead's proposal for the v0.3.1 design round (mockups first, the user picks):
  - Pen lock (new tool beside Draw lock): the first click on the skin is the root, each next click places one handle
    (on the view plane through the last handle; Shift: along the skin normal), Backspace removes the last handle,
    Enter / double-click / right-click ends, Esc cancels. The lock shows live with its width; handles are exactly
    where clicked, no fitting.
  - Draw lock keeps the freehand drag and gains a Smooth amount and a handle count (fewer handles = a calmer lock)
    in the tool's HUD.
  - Maybe later, ask first: Extend (click past a lock's tip to add handles), Mirror a lock to the other side.
  Not tested: anything, nothing is built.
- Note 48 (the user, 2026-12-04): move a whole lock so it slides across the skin. Today Edit points has Duplicate
  (Ctrl+D), Copy / Paste lock (Ctrl+C / Ctrl+V at the mouse), Paste shape (Ctrl+Shift+V) and Del, but no command
  that moves a whole lock over the skin (the lead found none in the code). Recorded only, not decided. Lead's
  proposal for the v0.3.1 design round: in Edit points, a Move lock gesture (e.g. G, or a drag on the root ring) that
  slides the picked locks' roots over the skin under the mouse, each lock keeping its shape in its root frame
  (as Paste shape does), live, one undo step; several picked locks move together and keep their spacing; regions
  update locally when it ends (note 30). Goes with the Root areas view (note 41).
  Not tested: anything, nothing is built.
- Note 49, decided by the user (2026-12-04), adds to notes 30 and 41: a change of a lock's root size also updates the
  skin split. Today the footprint is 0.5 x the widest band of the lock's first tenth, so a width change resizes it,
  but the regions stay as they were until the next add / delete / root move or File > Update regions (note 30's
  triggers). New triggers: a width change that changes the footprint (the first tenth's widest band) and the root
  resize of note 41. Each updates only the skin near that lock (note 30's local update), one undo step together with
  the edit. Other edits still never re-split. Not tested: anything, nothing is built.
- Note 50, decided by the user (2026-12-04): strand thickness goes in the Guide cell. Today it is one value for the
  whole node (Advanced > Strand width, default 0.0001 units = 0.1 mm on Helen at 100 cm a unit, fed to hairgen's
  thickness), no per-lock value, no root-to-tip taper, no mask. To design in v0.3.1: a strand width at the root and
  at the tip with a taper ramp; the node value stays the default and a lock may set its own; maskable like every
  other parm (painted, id, random, attr), e.g. finer baby hairs at the hairline. It touches neither the skin split
  nor density, so it is not in the Skin cell.
  The name "Thickness" goes to the strands (the user): the lock's section Thickness (`Lock.thicks`, per handle,
  the oval's second axis beside Width) gets a new name. The user offered "Scale"; the lead's note: "Scale" already
  names E + drag (the lock scaled about its root) and reads as a uniform size, so the lead recommends "Depth"
  (Width x Depth of the section). Open: the user picks. A rename keeps old scenes (the stored field and parm names
  migrate). Not tested: anything, nothing is built.
  Decided by the user (2026-12-04): the lock's section Thickness is renamed **Depth** (Width x Depth). Depth does not
  touch the skin split: the footprint is REGION_FOOTPRINT x the widest Width of the first tenth
  (`grooming_adapter`, `logic.drawn_footprint_cm`), Width only. Depth does change the strand count through the
  section floor (`logic.section_cm2`: the widest Width x the widest Depth, Depth at least 30 % of Width, in
  `lock_strands`), so a Depth change updates the lock's strand count, not the regions (note 49 stays Width / root
  resize only).
- Note 49 replaced, decided by the user (2026-12-04): the root area IS the lock's section at its root. The footprint
  on the skin is the oval Width x Depth at the root handle, turned by the lock's tilt (today: a circle of
  REGION_FOOTPRINT x the widest Width of the first tenth, Depth unused). Resize root (note 41) = Width / Depth at the
  root; the viewport ring edits those two numbers. Width / Depth at the other handles change only the shape. Strand
  count = density x the root area; the section floor (`logic.section_cm2` in `lock_strands`) goes, a lock with few
  strands for its size gets a warning instead (P8). A change of Width / Depth at the root re-splits the skin near
  that lock (note 30's local update), one undo step with the edit; other edits never do. Strand counts of today's
  locks change (grooming is not in production). The table: root Width / Depth -> regions and count; Width / Depth
  higher up -> neither; Density -> count only.
- Note 51 (the user, 2026-12-04): Width and Depth take masks like every other effect parm, and a ramp along the lock
  (root to tip, e.g. a curve 1 -> 0) multiplies the per-handle Width / Depth to give pointed tips. Lead's reading for
  the design: two kinds of mask on a Section parm, (a) along the lock: a ramp over u, multiplying the handles'
  values (today's Draw lock "Tip taper" becomes the default of that ramp), and (b) across locks / strands: painted,
  id, random, attr. The root area follows the final value at the root (ramp at u = 0 included), so a ramp that does
  not start at 1 resizes the root area too (said on the ramp). Goes with the pointed-tips note (P6). Not tested:
  anything, nothing is built.
- Note 52 (the user, 2026-12-04): make the anim / rest button clear. Today (`ui.py` `_deform_btn`): one icon-only
  checkable button ("move-3d") in the display row, hidden unless an animated hair mesh is wired in, its meaning only
  in a long tooltip; the state shows as a pressed icon and a line on the message bar. Lead's proposal, for W1 (panel /
  HUD), to confirm with a mockup:
  - A two-part switch with words, `Rest | Anim`, the state that is on filled (an exception to icons-only: the state
    must read at a glance).
  - Always shown on a node with Shot inputs: with no animated hair mesh wired, Anim is greyed, its tooltip says what
    to wire (input 3, and input 4 for drawn locks); when the anim cannot drive the groom (`deform_problem`), Anim is
    greyed with the reason.
  - While Anim is on, the viewport HUD says so ("Anim, frame N: each edit deforms again") so nobody grooms in Anim
    by mistake; Rest says nothing.
  - One undo step as today; the panel's message line stays for the result.
  Not tested: anything, nothing is built.
- Note 53 (the user, 2026-12-04): copy and reorder masks, effects and layers freely. Today (code at 42366a9+):
  effects have Duplicate (masks NOT copied), Up / Down and drag in the stack; masks have move and remove, no copy;
  paint layers have reorder (`layers.move_layer`), no copy; nothing copies between rows, scopes or nodes. Lead's
  proposal, the same rules for all three (effect, mask, layer) in both cells (Skin, Guide):
  - Duplicate (Ctrl+D) copies everything under it: an effect with its masks, a layer with its painted values.
  - Copy / Paste (Ctrl+C / Ctrl+V, and the right-click menu) to another place in the same row, another row (lock,
    group, All locks) or another MONO Grooming node; Paste goes above the selected item. A mask pastes onto any
    parm that takes one; a painted mask keeps its values on the skin (same scalp), and on another scalp goes
    through the transfer of note 33.
  - Reorder by drag anywhere, Ctrl+drag copies; Up / Down stay for keys.
  - Several selected move or copy together; each action is one undo step; auto items (Territory / Density Base)
    copy as plain layers, never as a second auto one.
  Not tested: anything, nothing is built.
  Note 53, drop targets (the user asked 2026-12-04; lead's proposal, to confirm with the mockup): a drag moves, Ctrl
  + drag copies, the same everywhere. Dropped on another row (lock, group, All locks): the item goes into that
  row's cell of the same kind (a Guide effect into its Guide, a Skin layer into its Skin), at the top, and that row's
  cell opens to show it. Dropped between items of an open cell: at that place. A mask dropped on an effect: onto
  that effect (a small menu at the drop picks the parm when it has several maskable ones). A layer dropped on a
  folder layer: inside it. A drop that cannot be (a Guide effect into a Skin cell, a base effect a second time, an
  auto layer as auto) shows the no-drop cursor and does nothing. A move out of a group's scope into a lock is said on
  the line ("now only on hair_bang_09"). One undo step per drop.
  Note 53, auto masks, decided by the user (2026-12-04; replaces "auto items copy as plain layers" above): "auto" is a
  mask source that reads the row it sits in, not a fixed copy. A layer copied from hair_bang_01 to hair_bang_02 keeps
  its auto mask live and it becomes hair_bang_02's own auto (its split / its density); on a group it is the group's
  (its locks' union). Copied within the same row it is that row's auto again (two layers may read it, e.g. with
  different blends). The row's own Territory (auto) / Density (auto) > Base (auto) stay one each and cannot be
  deleted; copies are ordinary layers whose mask happens to be "auto". No bake is needed; a frozen copy, if wanted,
  is a separate "Bake to paint" command on the layer.
  Note 53, Flatten, decided by the user (2026-12-04; renames "Bake to paint" above): Flatten turns the selected
  live mask (auto, random, id, attr...) into painted values, exactly as it looks at that moment; it no longer
  updates and can be painted on. With several masks or layers selected, Flatten merges them into one painted mask,
  their order and blends applied. One undo step.
- Note 54, decided by the user (2026-12-04), with note 52: Anim mode is for looking and checking, not grooming:
  play / scrub, check penetration and roots on the skin, grooming-check, Publish. Edit points, Draw lock and Paint
  switch to Rest when started (said on the HUD); panel values still apply on release as today. Both modes (Rest
  too) get the output controls, to tune each shot:
  - Which parts go out: per lock / group / All locks, an export toggle apart from the eye (hidden in the viewport is
    not the same as left out of the export).
  - Which attributes go out: a list of the groom's attributes, each ticked or not, the contract's required ones
    locked on (said why).
  - Prune: keep a fraction of the strands (by a stable per-strand id, the same strands every frame), and
    optionally widen the kept ones to keep the coverage (strand thickness x sqrt(1 / kept), note 50); shown live
    with the strand / point count and the file size estimate.
  Lead's notes for the design: these are output settings, not groom edits, so they sit in their own Output section
  and never change the groom itself; per shot they are stored with the shot's publish settings (where, decided with
  v0.4's shot flow); the publish record lists what was left out, pruned and widened. Not tested: anything, nothing
  is built.
- Note 55 (the user, 2026-12-04): lay out the parm panel like Houdini 22's node Info panel, which reads easily
  (picture: sandbox `tests/t114_v03_user_look/ref/houdini_node_info.png`, the Info of /obj/Helen_grooming/
  mono_grooming). What to take from it, lead's reading for W1 / the v0.3.1 mockups:
  - A header: node icon, path in small text, the name large, the type line under it; a few icon buttons on the right.
  - Section tabs as a strip (Display / Groom / Mesh), the one on filled.
  - Numbers in a grid: a right-aligned label column, then values in aligned columns (Center / Size / Min / Max x
    X Y Z), no boxes around the values.
  - Folding sections whose title carries the count and a category colour ("7 Primitive Attributes"), body in two
    columns of chips: a small toggle, the name, a dot, the type word, a badge for the kind (Pos, Color).
  - Facts as label over value pairs in three columns (Last Cook Time / Total Cooks / Memory), the small grey second
    line for a detail ("24 days ago").
  - Switches drawn as small sliders, not checkboxes.
  Keep MonoFX's own rules (px fonts through the roles, one accent, contrast check, skill dcc-panel-design): the
  reference gives the layout, not the colours one by one. Not tested: anything, nothing is built.
- Note 56, decided by the user (2026-12-04): show the scalp and the source hair mesh to compare, outside Paint.
  Today the scalp shows only while painting, and Advanced > "Show modelled mesh" (`mesh_modelled`) swaps the Mesh
  display to the modelled mesh carried by each lock's edits, in place of the made mesh, never beside it and never
  as wired. To do (W1, Display Options; view only, no undo step, never in an output):
  - Scalp: an overlay on / off, light grey shaded, at any time.
  - Source mesh (the user's name; "modelled mesh" is renamed "source mesh" everywhere it is shown): an overlay of
    input 2's hair mesh as wired, as a ghost (wireframe or see-through, with an opacity), over today's display, to
    see how far a lock moved; with locks selected, only theirs. A second choice of the same row keeps today's
    "carried by edits" view (Source mesh: Off / As wired / Carried by edits); `mesh_modelled` moves there from
    Advanced, old scenes keep their value. Not tested: anything, nothing is built.
- Note 57 (the user, 2026-12-04; picture of a long bang lock with 4 handles, hair thinner than its mesh and pulled to
  the inside of the bend, widest miss at the bend near the root): the user found the cause is Strand smoothing
  (Advanced > `strand_smooth`, default 8 blur passes on each strand's offset from its lock's spine, after a spike
  filter). A plain blur shrinks: the strands lose spread and move to the inside of a bend. Lead's proposal for W2
  (network), to check with numbers first (mesh section against hair section along the lock, Helen, with and without
  smoothing): keep the spike filter; replace the blur by a smoothing that does not shrink (Taubin's two-step
  lambda / mu, or the blur followed by putting each ring's spread back to its section); lower the default if the
  numbers allow; grooming-check gains a "hair inside its mesh" measure so this shows as a number. Not tested:
  anything, nothing is built.
- Note 58 (the user, 2026-12-04; second picture, Strand smoothing off): the hair is now centred in its mesh but its
  volume still does not fill it, thinnest at the bend near the root. To MEASURE first (W2, before any fix; hython on
  the t114 Helen copy, headless, the lock of the picture: a long bang lock with 4 handles, its name to be read from
  the t114 scene), per ring along the lock: the source mesh's width and depth against the hair's (p5-p95 spread of
  the strands on the ring's frame), with: (a) as today; (b) the lock's Clump 0; (c) the lock unedited against edited
  (section only at the 4 handles, interpolated); (d) Strand smoothing 0 against 8; and the spread of the roots /
  strands across the section (does it reach the edge or fall off toward it). Report which factor takes how much of
  the gap, with the head and frame. Candidate fixes after the numbers: a mesh lock keeps its measured section per
  ring (handles edit it as offsets) instead of only at its handles; the strands fill the section to its edge; Clump
  keeps the bundle's outer spread. grooming-check's "hair inside its mesh" measure (note 57) gains "hair fills its
  mesh". Not tested: anything, nothing is built.
- Note 59 (the user, 2026-12-04; picture: Preview fraction's tooltip "Could not find help for MONO Grooming"): a plan
  for help. Today (rough count in `build_hda.py` at this head): of ~55 parm templates, ~32 have no `help=`; about half
  are hidden state parms (ids, flags), the rest are shown (Preview fraction, Preview max strands, Spine segments,
  Root blend, Centimetres per unit, Strand width, Detect, Split regions, Publish, Display, Color by...). The HDA has
  no Help section, so F1 finds nothing. Lead's plan (one block, in W1 with the panel words; text only, no behaviour
  change):
  1. Every shown parm gets a `help=`: what it does in the artist's words, its unit, what raising / lowering it does,
     its cost when it has one (e.g. "Preview fraction: share of each lock's strands drawn while editing; 1 draws all,
     slower"). Hidden state parms say "internal" only.
  2. A Help section (Houdini wiki markup) built by `build_hda.py` from the same strings, so F1 opens a page: what the
     node is, its inputs and outputs, the workflow (Detect, edit, effects, Publish), then every folder's parms with
     their help; one source, never two texts to keep in step.
  3. A test that fails when a shown parm has no help or the Help section lacks one (like
     `test_anim_loader_hda_callbacks.py`).
  4. Advanced gets sub-groups (Preview, Roots, Strands, Spine, Regions) so it is not one long list.
  Not tested: anything, nothing is built.
  Note 54, the panel in Anim, decided by the user (2026-12-04): no page of its own. One panel with an Output tab
  beside the others (the tab strip of note 55): export toggles, attributes, prune and widening, grooming-check,
  Publish; it opens in Rest too. Switching to Anim brings the Output tab to the front; back to Rest returns to the tab
  used before. In Anim the editing parts (Groom, effects, layers) stay readable but dimmed; starting an editing tool
  switches to Rest (above). The lock tree stays as it is in both modes (export toggles are per lock).
- Note 60 (the user, 2026-12-04): lowering Advanced > Cross-section spread (`cross_spread`, default 1) removes the
  lengthwise slices (note 17). Lead's reading of the code (`build_hda.py`, the VEX before `cross_spread` is read):
  the strands are sorted by u0 into sqrt(n) strips; inside a strip each strand's place across the width is its
  x rank and across the thickness its y rank, written as (r + 0.5) / m. Every strip gives the same m values, so all
  along the lock the strands sit on the same m lines across the width: the slices. At 0 the place is the raw root
  offset, no lines, but strands bunch in the middle, so the hair fills less of its mesh (ties with note 58). To
  MEASURE first in W2 (with note 58): the slices (count of distinct s values along the lock, a cross-section picture)
  and the fill at 0 / 0.5 / 1. Candidate fix: keep the rank's even spread but break the shared lines, a jitter
  inside each rank's cell plus a golden-ratio offset per strip (stratified), or the polar re-rank of B2's section
  map for every lock; then 1 stays the default. Not tested: anything, nothing is built.
- Note 61, decided by the user (2026-12-04): Advanced parms go into the tree with today's inheritance, All locks >
  group > lock (All locks holds the node's value as the default, a group or a lock overrides it, the source shown as
  today: tool default / All locks / group / mixed). Today every Advanced parm is node-wide; only the base and added
  effects are per lock. Per lock, in the Guide cell, maskable like the effects: Strand smoothing, Cross-section
  spread, Root pull to mesh, Root reach, Floating mesh, Start fill, Whorl fill, Root convergence (and at start),
  Surface along weight, Round section, Root blend, Strand segment, Made mesh section, Strand width (note 50). Lead's
  note: the ones that cannot differ per lock stay node-wide in Advanced, each saying why in its help (note 59):
  Centimetres per unit and Rest frame (one scene), Region subdivisions and Root tolerance (one shared skin split),
  Measure samples / Spine segments / Spine smoothing (Detect's measure, to check: may be per lock too), Preview
  fraction / max strands (one viewport budget). Old scenes: the node value becomes All locks' value, nothing
  changes. Each per-lock value is in the lock's cache key, so changing one lock regrows that lock only. Not tested:
  anything, nothing is built.
- Note 62, decided by the user (2026-12-04): shading as a viewport preview first. Today there is no shading: the
  viewport colour is an identification colour per lock or group (`VEX_HAIR_COLOR`, prim Cd), never exported; the
  material is lookdev's in Solaris (Helen binds `M_Grm_Hair_Back` on `/Groom/Hair_Back`). To do: a Display colour
  choice "Shading" beside By lock / By group, read from the same data later exports will use: colour / melanin
  layers in the Skin cell (painted or a texture on the scalp) and along-lock ramps and per-strand random in the Guide
  cell, inherited All locks > group > lock; not exported yet (turning on primvar export later is a switch, nothing
  rebuilt). Colour stays out of the strands' cache (as today), so a colour change regrows nothing; the cost of
  lighting / a soft highlight on Helen's 4 M points to measure. Its help says it only approximates Karma. Rendering
  from these values (primvars for Karma's hair shader) is a later step, asked first. Not tested: anything, nothing
  is built.

## Fix round: picks answered and packages rescoped (the user, 2026-12-05; lead moved to the user's other account)

The user answered P1-P11 on 2026-12-05 and asked to start the round now instead of Sunday. Notes 34-62 came after
the work packages above were written; the packages below replace W1-W3 above (W4 stays as written, plus the GUI
check of notes 7, 8, 26 built on c97003a). Sessions are new ones in the user's other Claude account: they cannot reach
sessions 060-066, so each brief says everything. The "files do not overlap" above was wrong: W2 and W3 both change
`build_hda.py` (the per-lock loop) and `logic.py` (`region_owners`), and W3's panel release changes `ui.py` like W1.

### Picks

| # | Answer |
|---|---|
| P1 | B: a menu bar like an application's; the Hair / Mesh combo and the view toggles (isolate, X-ray, deform) stay on the bar |
| P2 | Dropped: effects go in the Guide cell of each row (notes 39, 46), not in an Effects tab; that is the v0.3.1 design round (notes 12, 27 with it) |
| P3 | T: Houdini's operation toolbar, the four tools first (Select / Edit points / Draw lock / Paint), then the tool's parameters |
| P4 | Yes: the grouped HUD layout on the board, note 28's rows included |
| P5 | Yes: L = Draw lock, B = Paint |
| P6 | Not B. The user's ask: take the width from the lock's own cross-sections. That is v0.4's conversion (each mesh lock's card measured once and stored, Section "Measured"), done once there. This round: measure what makes the hair miss its mesh (notes 57, 58, 60) and fix that (smoothing that does not shrink, cross_spread without shared lines), and a root-to-tip ramp on Width / Depth for drawn locks (note 51, today's Tip taper its default). |
| P7 | D: an unpicked lock is drawn as its made mesh's outline; the picked lock as real strands |
| P8 | Settled by note 49 (replaced): the section floor goes; a lock with few strands for its root area gets a warning |
| P9 | Settled by note 49 (replaced): no floor, so nothing lifts a painted or set-low density |
| P10 | Approved: cold <= 3 s; one-lock edit incl. panel <= 0.3 s; ten locks <= 0.5 s; effect on all: add <= 1.5 s, edit <= 0.8 s; Update regions <= 0.5 s |
| P11 | Ask the user each time before opening a Houdini GUI (secondary monitor); headless hython otherwise |
| Renames | Thickness -> Depth now (note 50: W2 renames the stored field and parm with migration, W1 the panel words after W2 merges). "Today's" -> "Measured" (note 42) waits for v0.4's conversion, which gives the word its meaning. |

### Order (the user, 2026-12-05)

Now, side by side: W1, W3 (without its panel-release step), W2 phase A (measure only, no code change). After W3
merges: W2 phase B. After W1 merges: W3's panel-release step, W1's Depth words (after W2 B). Then W4.

### Work packages (replace W1-W3 above; each branches from `claude/grooming-v03-lead` at its head when started)

- **W1 Panel and HUD** (`ui.py`, `ui_look.py`, the viewer state's HUD and toolbar code; in `build_hda.py` only the
  `help=` strings and the Help section). Only what survives the Skin | Guide redesign: no change to the lock tree's
  rows or the Effects tab.
  1. Menu bar (P1, note 14): list every button the panel has and where it goes, as a mockup (dcc-panel-design), the user
     picks, then build.
  2. Operation toolbar (P3, notes 1, 2, 16, 29): the four tools, then the picked tool's parameters; the panel loses the
     Edit points strip and its tool row; radial menu with the four tools; hotkeys L / B (P5).
  3. HUD (P4, note 15, note 28's rows).
  4. Eyes (notes 40, 43): ban icon for an excluded lock, focus icon under isolate, other eyes dim and refuse clicks.
  5. Paint display (notes 34, 35, with W2's paint state): Paint opens on Layer (grey 0-1), Result second with legend
     and unit in the viewport.
  6. Rest | Anim switch (note 52, mockup first); Edit points, Draw lock and Paint switch to Rest when started, said on the
     HUD (note 54's first part; its Output controls are v0.3.1).
  7. Display overlays (note 56): Scalp on / off; Source mesh Off / As wired / Carried by edits ("modelled mesh" renamed
     "source mesh"; `mesh_modelled` moves there, old scenes keep their value).
  8. Few words (notes 3, 11, 13, 21, 23), resets in context menus (23, 25), defects 4, 5, 6, 9, 10, 24.
  9. Help (note 59): every shown parm's `help=`, the Help section from the same strings, the test.
  10. Grabs at 400 / 760 / 1100 x UI 1 / 1.5, contrast pairs, pytest; a real-input GUI pass only when the user allows (P11).
- **W2 Strands and skin** (`build_hda.py` network VEX / Python, `logic.py`, `model.py`, `grooming_adapter.py`).
  - Phase A, now, measure only (headless hython on the t114 Helen copy, sandbox; no change to the suite): notes 57, 58,
    60 per ring of the long bang lock with 4 handles: mesh width / depth against the hair's p5-p95 spread, with
    smoothing 0 / 8, Clump 0, cross_spread 0 / 0.5 / 1, edited against unedited; the count of slices; tips against the
    mesh's point (note 19). Report which factor takes how much of the gap, a plan block with the numbers.
  - Phase B, after W3 merges:
    1. The fixes phase A points to: smoothing that does not shrink (57), cross_spread without shared lines (60), the
       Width / Depth ramp along drawn locks (51, ramp only, not the mask system); grooming-check gains "hair inside
       its mesh" and "hair fills its mesh".
    2. P7 display D; note 49 (replaced): root area = Width x Depth at the root, turned by tilt; section floor removed;
       the warning data for W1; Thickness -> Depth rename with migration (note 50).
    3. Handles inserted / deleted in place (note 28); regions update locally on add / delete / root move / root Width or
       Depth change (notes 30, 49) with W3's vectorised `region_owners`.
    4. Paint state (note 34): entering Paint applies the strip's view at once.
    5. Masks carried when the scalp changes (note 33), Catmull-Clark fine scalp (note 36), swap scalp (note 37): last;
       if W2 runs long these go to a session of their own after W2 merges.
    6. Output 1 byte-equal wherever behaviour is not meant to change (strand counts change by note 49: grooming is not
       in production); accept_v03 green; a plan block.
- **W3 Speed** (as written above, P10's targets): steps 1-4 now; step 5 (the panel's release) after W1 merges. W3 writes
  the numpy `region_owners`, W2 calls it.
- **W4 Check**: as written above, after W1-W3 merge; adds the GUI check of notes 7, 8, 26 (built on c97003a).

### Not in this round

- v0.3.1 design round: Skin | Guide cells (notes 39, 44, 45, 46, with 12 and 27), Root areas view (41), Pen lock (47),
  Move lock (48), strand width per lock (50), masks on Width / Depth across locks (51 b), copy / reorder / Flatten
  (53), Output controls (54), Info-panel layout (55), Advanced per lock (61), shading preview (62).
- v0.4: the conversion that measures each card into its lock ("Measured", note 42), bones, the shot reading the made mesh.
- Still open from v0.4's order: a release after PR #64 (the last tag is v0.1.48, 2026-11-29, before #64 merged).

### W2 phase A: measurements (2026-12-05, branch `claude/grooming-v03-w2a-measure-23c640`, sandbox `tests/t116_w2a_measure/`)

Measure only, no change to the suite. Headless hython on a copy of t114's Helen scene (`work/helen_v01.hiplc`), the HDA
of 2e1bdd1. Scripts: `measure.py` (variants, prototypes as patches on the inner wrangles), `plot_rings.py`,
`table.py`; results `out2/measure_<mode>_<variant>.json`, the full table `out2/table.md`, pictures `out2/look/`
(`out/` is a first run with a wrong ring cut: do not use). Re-measured on the lead's 68964fb (origin/main's
B8' made mesh, HDA rebuilt), merged into this branch: `out3/`, every value within 0.02 of `out2/` (the numbers
below; 14 of 84 rows identical), so the conclusions hold on the code phase B changes.

- **Which lock.** t114's saved scene holds no edits, pick or user data, so note 57's lock could not be read from it.
  Taken: the long 4-handle bangs with a bend near the root, `hair_bang_02` (23.9 cm, 68 deg at u 0.04, primary) and
  `hair_bang_12` (22.8 cm, 78 deg at u 0.08); then `hair_bang_11` (17.6 cm, short), `hair_base_08` (24.6 cm, curled
  cap), `hair_back_08` (77.5 cm, long) and a drawn lock `drawn_test` (drawn along bang_12's spine, defaults 2.0 x
  0.6 cm, taper 0.3; measured in its own run: drawing it took skin from 22 locks). The saved scene is old
  (root_pull 0.85, lookup_per_piece 0); values as saved.
- **Method.** Rings at spine points 2..46 step 2. Each strand is cut with the ring's plane (one point per strand,
  within 1.5 x the width); the source mesh's faces within 0.08 cm of the plane and +-3 spine points. A card mesh is a
  shell, so the hair's p5-p95 width / depth is compared with an even fill of the section's convex hull (`fill_w`,
  `fill_d`: 1.0 = as wide as an even fill; `reach_w` = p0-p100 against the hull). `edge` = density in the outer
  fifth against the middle; `inside` = share of strand points inside the made mesh; `off_in` = hair centroid's offset
  from the section's centre toward the inside of the bend, cm; `lines` = share of strands on a shared x line
  (clusters by local spacing; an even random scatter reads ~0.11); tips = end spread / mid width and the ends' p90
  distance to the mesh's own tip point. Root u < 0.15, body 0.15-0.85, tip > 0.85.

Factors (fill_w body; off_in root mean cm; lines body; tip end spread / mid width):

| variant | bang_02 | bang_12 | bang_11 | base_08 | back_08 | drawn |
|---|---|---|---|---|---|---|
| A today | 1.10; 0.71; 0.22; 0.20 | 1.06; 0.67; 0.43; 0.26 | 1.17; 0.16; 0.91; 0.12 | 1.05; 0.35; 0.40; 0.28 | 1.12; 0.68; 0.23; 0.73 | 1.13; 0.26; 0.32; 0.36 |
| B clump 0 | 1.18; 0.72; 0.44 | 1.14; 0.68; 0.82 | = A | 1.13; 0.36; 0.63 | 1.16; 0.68; 0.44 | 1.12; 0.26; 0.98 |
| C edited / L lookup per lock | = A (<= 0.01) | = A | = A | = A | = A | = A |
| D smoothing 0 | 1.11; 0.36; 0.22 | 1.07; 0.27; 0.41 | 1.18; 0.06; 0.91 | 1.06; 0.10; 0.53 | 1.15; 0.28; 0.24 | 1.14; 0.02; 0.34 |
| R0 root relax off | 1.10; 0.41 | 1.06; 0.34 | 1.17; 0.04 | 1.06; 0.12 | 1.12; 0.33 | - |
| RT Taubin root relax | 1.10; 0.41 | 1.06; 0.35 | 1.17; 0.05 | 1.06; 0.12 | 1.12; 0.32 | - |
| O0 offset blur off | 1.11; 0.69 | 1.07; 0.64 | 1.18; 0.15 | 1.06; 0.34 | 1.14; 0.65 | - |
| E0 cross 0 | 0.72; -; 0.14 | 1.03; -; 0.12 | 1.10; -; 0.15 | 0.96; -; 0.13 | 0.75; -; 0.15 | 0.87; -; 0.12 |
| E5 cross 0.5 | 0.89; -; 0.13 | 0.99; -; 0.10 | 1.11; -; 0.14 | 1.01; -; 0.12 | 0.87; -; 0.14 | 0.95; -; 0.12 |
| S stratified ranks | 1.10; -; 0.13 | 1.14; -; 0.14 | 1.12; -; 0.12 | 1.06; -; 0.13 | 1.12; -; 0.14 | - |
| SR = S + RT | 1.10; 0.42; 0.12 | 1.14; 0.35; 0.13 | 1.12; 0.05; 0.13 | 1.06; 0.13; 0.13 | 1.12; 0.33; 0.14 | - |
| SRB = SR + clump 0 | 1.17; 0.42; 0.12 | 1.18; 0.35; 0.12 | 1.12; 0.05; 0.13 | 1.14; 0.14; 0.12 | 1.17; 0.33; 0.15 | - |

What the numbers say:

1. **The body is not thinner than the mesh.** Today p5-p95 is 1.05-1.17 of an even fill, the full reach ~1.0
   (0.97-1.04), the outer fifth over-full (edge 1.3-1.6: ranks spread evenly in x over a lens-shaped section). Strands
   do reach the section's edge. The thin look of note 57 is not width.
2. **The root is where the hair leaves the mesh**, on locks bent near the root: the hair sits toward the inside of the
   bend, 0.67-0.71 cm on bang_02 / bang_12 / back_08 (bang_12's root depth fill 0.60). Smoothing takes about half
   (D: 0.36 / 0.27 / 0.28), and of smoothing's part the root relax takes 80-90 % (R0 0.41 / 0.34 / 0.33; the offset
   blur alone, O0, 0.02-0.03). Taubin's shrink-free step (lambda 0.5, mu -0.53) is as good as turning the relax off
   (RT = R0 within 0.01). The other ~0.35 cm on bang_02 / bang_12 / back_08 stays with every smoothing variant:
   another cause (root convergence / fit blend near the root), not found here.
3. **Edits and lookup per lock change nothing** (C, L within 0.01): edits are multipliers on the measured per-ring
   section. Note 58's hypothesis (c) is out.
4. **Clump** narrows the body 3-8 % (B raises fill_w: bang_02 1.10 -> 1.18) and hides half the slices (lines rise
   with clump 0: bang_02 0.22 -> 0.44, bang_12 0.43 -> 0.82, drawn 0.32 -> 0.98). No effect on bang_11.
5. **Slices (note 60) are the shared rank lines.** Today's lines share is 0.22-0.91 (bang_11 0.91: 20 clusters for
   sqrt n 15.5). Cross-section spread 0 / 0.5 removes them (0.10-0.15) but loses width (bang_02 0.72 / 0.89,
   back_08 0.75 / 0.87, drawn 0.87 / 0.95). Stratified ranks (each strip's ranks jittered within their cell,
   `rk = (r + rand) / m * 2 - 1`, x and y apart) remove them (0.12-0.14) at full width, and still do with clump 0
   (SRB 0.12-0.15).
6. **Tips (note 19).** End spread / mid width: bangs 0.12-0.26, base_08 0.28, back_08 0.73, drawn 0.36 (its taper 0.3).
   Ends to the mesh's point, p90: bangs 0.31-0.85 cm, base_08 1.5 cm, back_08 4.1 cm. The mesh's point lies
   0.24-1.6 cm past the spine's end, and at the last ring (u 0.96) the hair is as wide as the mesh (back_08 5.7 vs
   5.8 cm): the strands stop where the card is still wide. No variant here changes that; the fix is v0.4's measured
   sections (P6). A drawn lock's tip is its taper.
7. **back_08** is pulled inward up to 1.9 cm at u 0.88 in every variant: another cause, not found here.

Candidate fixes the numbers support (phase B):

- **Root relax without shrinking**: Taubin (lambda 0.5 / mu -0.53) in `strand_smooth`'s root relax; halves the root
  offset, keeps the offset blur and the median as they are.
- **Stratified ranks, cross_spread kept at 1**: jitter within each rank cell in `root_spread`; removes the slices at
  full width. Cross-section spread below 1 is not the fix (it loses 3-35 % of width).
- **Clump stays**: it narrows little and blurs the lines; with stratified ranks it is no longer needed for that.
- **A Width / Depth ramp for drawn locks** (to 0 at the tip): today's taper 0.3 leaves the tip at 0.36 of the width.
- Not supported by the numbers: a wider section or edits (the body already fills the mesh).

Not tested here: whether the Taubin relax still removes the first-joint corner the relax was written for (phase B
checks it first); the look in the GUI; the remaining ~0.35 cm root offset; back_08's pull near the tip.

Pictures (rows = variants, columns = rings; grey = the source mesh at the ring, dashed = its hull, blue = the made
mesh, red = one dot per strand): `out2/look/sections_mesh_hair_bang_02.png` (A, D, RT, S, SR),
`sections_mesh_hair_bang_12.png`, `sections_mesh_hair_bang_11.png` (A, B, E0, E5, S, SR),
`sections_mesh_hair_base_08.png`, `sections_mesh_hair_back_08.png`, `sections_drawn_drawn_test.png`.

### W1 Panel and HUD: result (2026-12-06, branch `claude/grooming-v03-w1-panel-b-a4cba3` from 4586fd0; sandbox `tests/t117_w1/`)

Resumed from the other account's branch `claude/grooming-v03-w1-panel-00cd7c` (ce734d7, 0624a43, 4586fd0: items 1-7).
Commits: 213058a merge of the lead (99915bc), aee1fe1 item 8, dd014ba item 9, then item 10 (grabs fixes, this block).

- **Merge of the lead** (213058a): the conflict in `points_keys.hud_template` kept W1's grouped rows (note 15) with
  B8''s Houdini key names: modifiers and gestures moved into the labels ("Width x: hold Shift", key `LMB drag`;
  "None: click empty space", key `LMB`; `right-click`, `Ctrl+A`, `Ctrl+D`, `Ctrl+C / Ctrl+V`, `Del`), and the v0.3 row
  "Tilt, width, thickness: Section mode" on key U stays in Edit points. `test_hud_rows_per_step` now holds every
  template (Select, Edit, Section, Draw, note 28's two rows) to the known key names.
- **Item 8** (aee1fe1):
  - notes 3, 21: an effect's properties lose the Off / Not soloed lines above the On button (the button reads Off with
    the crossed eye; "not soloed" is in the subtitle); Lock tilt's paragraph, the Scope sentence of a base effect,
    Masks' "none: everywhere in its scope", Section shape's "Editing / Comes from" rows and its three sentences under
    LOCKS are tooltips now. The Effects tab's reach line and solo bar are one status line of fixed height.
  - notes 11, 13: "per lock" is gone (the base effects' chip reads "Settings"; the Automatic density row has no words);
    "Dimmed: not on <lock>" shows only while a row is dimmed; the list's hint is its tooltip.
  - note 23: setting rows have no source column and no reset icon; Reset is the row's right-click menu ("Reset to
    inherited", only on a value set at that level); the SETTINGS hint is "bold: set here, grey: inherited". The Section
    row lost its source column too. Note 25 was already built in 0624a43 (Reset settings, Reset shape in the row menu).
  - defect 4: the reach follows the selection (`_sync_reach`): a pick in the viewport or Edit points set the selection
    without telling the reach, so the line named the lock picked before. "Effects N reach it" counts what the list
    leaves undimmed (it counted only effects that run: 1 against 3 undimmed rows). Locks / Effects panes 8, 10 px and
    the top / view bars 16 px on the left. The strip cut at the right ("Rese...") went with the strip (P3).
  - defect 5: the effect list's scroll viewport has an objectName (`FxViewport`), a styled PANE background and the
    palette's colour.
  - defect 6: selected text in a field is TEXT_PRIMARY on an opaque `FIELD_SELECTION` #334677 (ACCENT 0.4 over
    BG_RAISED): 7.87:1, in `palette_pairs.json`.
  - defect 9: Solo is an icon (Lucide headphones), ACCENT when on.
  - defect 10: per pick in Edit points the panel rebuilt the tree on the next poll (for the "editing" icon) and again
    with the properties when the state's picks came back. Now a pick refreshes the tools only. Offscreen, fake adapter,
    one pick + 10 polls: before show_tree 1, set_selection 1, show_properties 1; after show_tree 0, set_selection 0,
    show_properties 1 (the pick itself). The second rebuild (the state's picks coming back) is not simulated by the
    fake adapter.
  - note 24: a picked lock keeps its colour swatch while Edit points is on it.
  - `tests/test_grooming_controller.py` back to CRLF (4586fd0 had made it LF).
- **Item 9** (dd014ba): `build_hda.PARM_HELP` is the one source of every parm template's help (the 25 inline `help=`
  moved into it) and of the node's Help section (`help_section`, Houdini wiki: overview, inputs, outputs, the shown
  parms in pane order, Advanced as a heading). Shown parms: what it does, unit, raise / lower, cost; hidden: "Internal:".
  A parm without an entry stops the build (KeyError); a shown parm with "Internal" words, or a hidden one without,
  raises ValueError. `tests/test_grooming_parm_help.py` (4 tests, a stub hou) checks both and the Help text. hython
  22.0.466: 60 templates, 37 shown, 0 without help, Help section 10,150 characters, a node's `cross_spread` help reads
  the new words. No network change.
- **Item 10**:
  - Grabs (`grab_offscreen.py`, factory `tests/t117_w1/t117_factory.py` on t110's Helen dump and v0.3 stack) at 400 /
    760 / 1100 px x scale 1 / 1.5, six states: `grabs/lock`, `curl`, `off` (an effect off: no line above Off),
    `section`, `solo` (the status line), `points` (Edit points on a lock). 36 grabs, 0 overflow. One small target:
    Qt's own clear button in the Locks filter field (22 x 18, `QLineEditIconButton`) in `lock` and `points`.
  - The grabs found two misses, fixed in the item 10 commit: the menu bar had no style rule (Qt's light default bar
    behind File ... Help), now `QMenuBar#MenuBar` on PANE with hover / pressed fills; Solo off was 35 px high at scale
    1.5 (36 needed), now 28 px x scale in a 30 px x scale line.
  - The menu bar and Rest | Anim for the user's look (built without a recorded pick from mockups):
    `grabs/menus/top_bar_s1.png`, `top_bar_s1.5.png`, `rest_anim_s1*.png`, and each menu `menu_<name>_s1*.png` with
    its items in `menu_<name>_s1*.txt`.
  - Contrast: `contrast_check.py` 105 of 109 pass, the 4 known; new pairs FIELD_SELECTION (7.87), Solo icon on PANE
    (7.16), Solo on on CHECKED (4.50).
  - pytest, full suite on the item 10 code: 1763 passed, 12 skipped (66.8 s).
  - `otls/mono_grooming.hdalc` rebuilt with hython from dd014ba (the build only adds help; item 10 changed no
    build_hda code).
- **Not tested**: no Houdini GUI was opened (P11: not asked). So not checked in the live window: Houdini's grey
  behind the effect list (defect 5), the HUD's key column as drawn, the flicker (defect 10) with the real state
  writing its picks back, the menu bar as Houdini's style draws it, F1 opening the Help page, and items 1-7 of
  ce734d7 / 0624a43 / 4586fd0 (operation toolbar, radial menu, eyes, Rest | Anim, overlays). accept_v03 was not run.
  The help words were written from the code and these notes; the user has not read them.
- **Not done here**: Thickness -> Depth words (wait for W2 phase B); the Effects tab's place and filtering (notes 11,
  12, 27: v0.3.1's Skin | Guide round).

### W2 phase B part 1: strands, ramps, Depth, display D, Paint view, two checks (2026-12-06, branch `claude/grooming-v03-w2b-strands-88e4c8` from the lead's 99915bc, commits 5105b23, merge of the lead's c4c551f 6009942, 07e5f99, 1fc960d (ranks back), merges of the lead's 8706761 ca3088f and 45f592b a82e755; sandbox `tests/t119_w2b/`)

Headless hython on t119's copy of t114's Helen scene (`work/helen_v01.hiplc`, the scene as saved: root_pull 0.85,
Fit lookup per lock off), frame 0, Shot deform off. Lead = `base_suite/` (`git archive 99915bc`). Scripts in the
sandbox: `corner.py`, `kink.py` (variants patched in memory), `measure.py` (phase A's, rings), `eq.py` (output 1 as
npz), `probe_d*.py`; results under `out/`.

1. **Taubin root relax: NOT built** (the brief's own condition failed). Taubin (lambda 0.5 / mu -0.53) halves the root
   offset (off_in root mean, cm, lead -> Taubin x4: bang_02 0.72 -> 0.41, bang_12 0.67 -> 0.34, back_08 0.68 -> 0.33,
   bang_11 0.16 -> 0.05, base_08 0.35 -> 0.13; `out/m1`, variants LEAD / RK). The first joint stays smooth (first-joint
   p95 3 deg plain, 18 at the plain passes, 9 at 4x; points of the first 5 % over 30 deg 0 %: `out/corner_before*.json`),
   but grooming-check's kink found the corner moved out to where the relax fades, 0.06-0.19 of the strand, on the
   floating base caps (strands rising to a cap: root_skin): kink p95 hair_base_01 33.5 -> 72.5 deg, hair_base_03
   18.9 -> 60.1, hair_base_05 30 -> 54, worst lock past the 50 deg limit; all strands 28.2 -> 33.9, sharp share 0.0018
   -> 0.0039, fold share 0 -> 0.004. Passes 1x / 2x / 4x / 8x / 16x of the plain blur's: base_01 106 / 82 / 72 / 80 / 70
   deg, never the plain blur's 33.5 (`out/kink*.json`; ranks plain or stratified make no difference, RK = A). The
   relax stays the lead's plain blur, a comment in `VEX_STRAND_SMOOTH` says why. Still open: the root offset (an idea
   not tried: Taubin only on locks whose root does not float, or a relax along the lock's own section instead of the
   strand).
2. **Stratified ranks: built, measured, then NOT kept** (5105b23 / 07e5f99 had them; the commit after puts the
   lead's `(r + 0.5) / m` back, a comment in `VEX_ROOT_SPREAD` says why; `CACHE_NET_VERSION` root-spread-6 again).
   Lines share body (`measure.py`), lead -> full jitter `(r + rand) / m` -> half jitter `(r + 0.25 + 0.5 rand) / m`:
   bang_02 0.22 / 0.13 / 0.15, bang_12 0.43 / 0.14 / 0.18, bang_11 0.91 / 0.12 / 0.30, base_08 0.40 / 0.13 / 0.21,
   back_08 0.23 / 0.14 / 0.15 (an even scatter ~0.11); fill_w body unchanged within 0.08; kink unchanged. But both
   trip limits the lead passes:
   - grooming-check `lock_outside_worst` (limit 0.30; tenth 9 of the back locks' tips, hair_back_20 / _04): lead
     0.294; full jitter 0.323; half jitter 0.304 / 0.299 / 0.313 with three seeds (`out_J05`, `out_S2`, `out_S3`).
   - accept `i9_section_diamond_drawn_01` `section_bare_over_even` (limit 0.05): lead 0.0048; full jitter 0.0524;
     half jitter 0.0405 / -0.0071 / 0.0286. The same build with the lead's ranks patched in gives the lead's numbers
     to the digit (`out_lr`), so the ranks are the whole cause.
   Then, asked by the lead, 3 seeds each (`rankvar.sh`, `out_C*` / `out_B*`): (c) the strip's two end ranks at
   the lead's place, the inner ones jittered: outside 0.317 / 0.314 / 0.315, diamond 0.0405 / 0.0048 / 0.0048,
   lines 0.12-0.22; (b) jitter across the width only: outside 0.300 / 0.316 / 0.328, diamond 0.0405 / 0.0167 /
   0.0167, lines 0.11-0.15. fill_w within 0.1 and kink unchanged for all. The diamond passes every seed of c and b;
   lock_outside fails on hair_back_20's tip (tenth 9) whatever the variant. The back tips sit at the outside limit
   whatever the root placement, so a rank change passes or fails by seed; picking the seed that passes would loosen
   the limit by another name. The user's call (lead): (d) the back-tip reference re-set with its cause, or outside
   measured on tenths 3-7 only; or (e) the back tips pulled in first, then the ranks again.
   Re-measured on a82e755 with the re-split scene (lead's 0.322 on hair_back_04; `rank82_all.sh`, worktree
   `wt_ranks82`, `out82_*`): (c) 0.323 / 0.338 / 0.312, (b) 0.324 / 0.341 / 0.312, diamond <= 0.0484 on every
   seed, section fails 0. Same finding: the spread over seeds (0.03) is larger than any variant's effect, and
   back_04 / back_20's tips decide it. The lead's ranks stay (lead, 2026-12-06); no reference re-set.
3. **Width / Depth ramp for drawn locks: built** (note 51; ramp only, not the mask system). `Lock.width_ramp` /
   `depth_ramp` ([[u, value]], u 0 root .. 1 tip, value x the width / depth set at the root, `config.RAMP_VALUE_RANGE`
   0-2, 2-32 keys; `logic.clean_ramp`, `ramp_at` linear, ends held; `taper_keys` = today's taper as 9 keys, what an
   editor starts from). [] = the Tip taper's curve, byte-equal to before (pytest). `drawn_profile` and
   `drawn_spine_arrays` / `cook_drawn_locks` take them; adapter `drawn_ramp(node, id, which)` / `set_drawn_ramp(node,
   ids, which, keys)` (one undo step, mesh locks skipped). No panel editor: W1's. The footprint still uses `width_cm`
   (note 49, part 2).
4. **Thickness -> Depth in the data: built.** Schema 9: `depth_cm`, `depths`, settings `depth_mult` / `depth_min`;
   migration 8 -> 9 renames them in defaults, groups, locks, orphans and their overrides (a key present under both
   names keeps the new one). Copied lock records (copy / paste shape) read the old names too (`_rec_get`). After W1's merge
   (lead c4c551f, merged as 6009942) the words read Depth too (07e5f99): "Lock depth x" / "Lock depth min" in the
   panel, the drawn-shape rows, Section mode's Depth x, the HUD and the result lines; a strand's Thickness (the
   effects' width) keeps its word. Kept as code names: the adapter's kwargs `thick_cm=` (`draw_lock`, `set_drawn`),
   `points_keys` / the panel's `thick_cm` field (spine.py maps it to `depth_cm`: `LOCK_FIELD`), the network's point
   attribute `lock_thick`.
5. **P7 display D: built.** With focus on, an unpicked lock is drawn as its made mesh's outline (Ends `closeu` 5 on
   `made_view`, coloured with the ghost tint and `xray_opacity`, packed by name: `made_outline_*`, input 2 of
   `hair_packed`), the picked locks as their strands. Helen, one lock picked: 60 locks as outlines, 23,520 points in
   the display (strands: 4,198,367); first focus cook 0.12-0.16 s, then 0.003 s. Output 1 untouched (not on its path).
6. **Paint view (note 34): built, not GUI-checked.** Entering Paint counts as choosing the view: `onEnter` calls
   `reroot(cook=True)` for the density / roots views (was cook=False: the last count showed until the view was clicked
   again). Cost: the locks the cache misses are grown once. In `grooming_paint_state.py`, not `ui.py`.
7. **grooming-check: hair inside / filling its mesh: built** (`mesh_fill`, phase A's rings as `measure.py` computes
   them: inside = share of the strands' crossings inside the source section's hull grown 0.02 cm, mean over the
   lock's rings; fill_w / fill_d = hair p5-p95 over an even fill's, mean over the body rings 0.15-0.9; face samples
   60,000 a piece). Five checks, limits from the 61 locks on Helen, the lead / A-build (Taubin + ranks; the final
   build's run is below): inside worst 0.514 / 0.540 (hair_base_15: its root ring holds 0 %: strands rise from the
   footprint to a floating cap) -> `lock_inside_worst` >= 0.45; fill_w 0.90-1.20 / 0.93-1.20 -> 0.80 .. 1.35 (Clump 0
   gave 1.18); fill_d 0.64-1.29 / 0.62-1.28 -> 0.50 .. 1.50 (low: thin caps hair_bang_08 / hair_base_19; high: back
   ribbons). Phase A's text calls `inside` "inside the made mesh"; its script measured the source section's hull: the
   script's definition is the one ported. ~20 s more per run.

Checks:
- Output 1 against the lead (`eq.py`, Helen, single run each): the lead against itself 0.0066 cm max (the scene is
  old: lookup off, not run-stable); W2B with the lead's ranks against the lead 0.0066 cm.
- accept_v03 on 1fc960d (sandbox `out_accept2/`, before the W3 merge): 164 PASS, 5 KNOWN, 1 FAIL. Every i1 byte-equal
  passes (rename, migration, ramps, outline, Paint view change no strand of output 1); KNOWN as on the lead, plus
  `known_option_cases_vs_fe9cc04` (KNOWN). FAIL `i4_migrated_full_cook`, a timing: new1 5.63 s against v0.2b 5.66 /
  5.32 s, new2 rose 5.5 -> 7.0 s across its own 5 cooks (the machine busy); the run before (`out_accept/`, 07e5f99)
  passed it. Not rerun on a82e755 (after W3).
  On 07e5f99 (stratified ranks): 152 PASS, 14 FAIL: every i1 byte compare (the ranks move output 1 by design),
  `i9_section_diamond_drawn_01` 0.0524 and `known_option_cases_vs_fe9cc04` (every case differs, fill_mask_0 too: the
  base groom moved); both traced to the ranks (`out_lr`: the same build with the lead's ranks gives the lead's
  numbers to the digit).
- grooming-check on a82e755 (W2B part 1 + W3, lead's ranks; `out/qc_HEAD`): every check of the lead the same to the
  digit (strands 118,622, kink p95 28.2, lock kink worst 43.4, outside 0.294; the lead's own fails on this old scene
  stay: maxseg, root_clumped / spacing, tip_end_wide, skin_thin); the five new checks: inside worst 0.514, fill_w
  0.897-1.199, fill_d 0.638-1.287, all inside their limits.
- pytest 1775 passed (1fc960d), 1837 after the W3 merge (ca3088f).
- HDA rebuilt with hython at each step, last after the W3 merge.
- Not tested: the GUI (display D's look, the Paint view on entering, the ramp in the viewport, the Depth words in
  the panel); a shot with W2B's changes beyond accept's; drawn locks with a ramp in the network beyond
  `drawn_spine_arrays` (pytest); W2B after the W3 merge beyond pytest and grooming-check (accept_v03 not run on a82e755).

Part 2, started: note 49 (root oval footprint, no section floor) is built on its own branch
`claude/grooming-v03-w2b-note49-wip` (ccb6c72) and NOT merged: on Helen after Update regions grooming-check fails
where the lead does not (bang_12 / _13 strands 10.8 cm off their mesh, base_06 outside 1.0, the stacked fringe locks
bang_14-18 at 2-7 strands; read at the root point itself start_share 0.21 and outside 0.69). Waiting for the lead /
the user: debug the split, or take the counts to the user first. Notes 28 / 30 / 33 / 36 / 37 not started.

### W2 phase B part 2c: scalp, notes 33 / 36 / 37 (2026-12-06, branch `claude/grooming-v03-w2c-scalp-0a5efb` from e6d4ad4, commits 76a7286, ae69b05, 2727259; sandbox `tests/t121_w2c/`)

Helen (`work/helen_v01.hiplc`, a copy of t114's scene), frame 0, hython only, Houdini 22.0.466. `region_owners`,
`lock_strands` and the note 49 root-area code are not touched: carrying reads the stored owners onto the new grid.

- **Note 33, masks and regions carried (76a7286).** Where they live: masks (density and effect paint) on the geometry
  parm `mask_layers`, one point per fine scalp point (P, uv, `mask_<id>_v` / `_a`); the frozen split on `regions`, one
  point per fine prim centre (`lock_owners`, `owner_dist`, whorls). Measured before: a split read on another level
  went by the nearest point; level 2 -> 1 lost 19 locks (no prim of theirs left), masks read by position only. Now:
  carried by uv when both grids share one (the uv matches fit a move / turn / uniform scale within max(1 cm, 3 x the
  grid's gap)), else by the closest position, never split again; one line says which and the share that is a guess.
  Update regions records the input scalp (`scalp_sig`, digests, a uv per frozen point). Scalp grid (level 0-4 and
  smoothing) is in the panel's Display menu, one undo step a pick. Recorded split, level 2 -> 3: lock areas exact (rel
  max 0.001, centres 0.006 cm), first cook 1.9 s, then cached; 2 -> 1: no lock lost (area rel mean 0.28: the coarse
  grid cannot hold the shapes; Update regions there gives 0.42 against level 2). Update regions 0.38 s at level 1,
  0.75 s at 2, 3.0 s at 3. Masks to level 3: smooth error mean 0.0104 (each fine point takes its nearest painted one), read 0.74 s (0.32 before).
- **Note 36, Catmull-Clark (ae69b05).** Advanced "Region smoothing": Flat (Bilinear) is the parm's default, so a scene
  saved before opens unchanged; OnCreated sets Smooth (Catmull-Clark) on a node made now (not on a pasted node holding
  locks). CC points projected back onto the input scalp (closest point, N, uv). Measured (`m36.json`):

  | | fine grid to skin, max | roots to skin p99 / max | masks from bilinear 2 | Update regions | groom cook |
  |---|---|---|---|---|---|
  | Bilinear L1 | 1.9e-5 cm | 9e-6 / 1.8e-5 cm | uv, exact | 0.38 s | 9.0 s |
  | Bilinear L2 | 6.4e-4 cm | 1.1e-5 / 2.0e-5 cm | (painted here) | 0.77 s | 5.8 s |
  | CC L1 | 1.7e-5 cm | 0.0060 / 0.0106 cm | uv, err mean 0.0019 | 0.35 s | 5.6 s |
  | CC L2 | 2.4e-5 cm | 0.0065 / 0.0132 cm | uv, err mean 0.0017 | 0.75 s | 5.8 s |

  Roots on CC sit up to 0.013 cm off the scalp: the grid's points are on it, its flat quads between them are not
  (a sag of the chord); no lock lost carrying a bilinear L2 split to CC. Groom cooks are single cold cooks (noisy).
  Old scene (Bilinear, as saved): output 1 byte-equal to e6d4ad4's (`eq_n36` against `eq_base`).
- **Note 37, a new scalp (2727259).** The panel says, on load and as the tooltip of File > Fit to the new scalp
  (greyed while nothing changed), "Scalp changed since Update regions: topology changed (1,566 -> 1,581 points)" /
  "size x1.10", how regions and masks were carried and the share far from the old scalp; when the size or place
  changed it adds "Update regions once the hair mesh matches the new scalp". Fit to the new scalp (one undo step) moves
  drawn locks, edits, detection roots, the masks' stored points and the frozen split by the fit of the old scalp onto
  the new (uv, else the box); the split stays carried until Update regions. Drawn lock roots re-snap to the skin in the
  network without it. A fix to note 33 came out of it: the frozen prim centres were matched to the new grid's POINTS,
  half a cell off, and a scalp scaled 1.1 moved lock shares by 16 % (max 102 %); now matched to prim centres and placed
  by the fit (the same scalp on another grid: left in place). `tests/houdini/grooming/accept_w2c_scalp.py`, 25/25:

  | case | carried by | lock shares (p90 / max rel) | masks | roots to new skin, max | Fit |
  |---|---|---|---|---|---|
  | remeshed (remesh SOP, 1,566 -> 1,581 pts) | position | 0.026 / 0.085, none lost | disc 0 wrong, smooth err 0.031 | 3.6e-5 cm | box, x1.000 |
  | scaled 1.1 about its centre | uv | 0 / 0 | exact | 2.2e-5 cm | uv, x1.100, rms 0 |
  | scaled 0.9 | uv | 0 / 0 | exact | 1.7e-5 cm | uv, x0.900, rms 0 |

  First cook of the regions after the swap 3.7-4.6 s (the carry, once), output 1 5.8-7.1 s; Fit 0.03 s; one undo puts
  data, masks and split back. Animated scalp in input 4: with the new count the drawn lock follows; with the old count
  the line says "Animated scalp: 1566 points, rest scalp 1581: the drawn lock stays at rest".
- **Found, not changed (region_owners / note 49's area):** Update regions on a scalp scaled 1.1 / 0.9 while the hair
  mesh is still the old size loses 17 / 20 locks (their mesh roots inside or off the skin), hence the line's "once the
  hair mesh matches"; on the remeshed scalp it loses lock 44, which the carried split keeps.
- **Not tested:** the menus and lines in GUI Houdini (offscreen pytest only), an artist's real scalp swap (a sculpted
  scalp with a shared uv but reshaped by more than a cell takes the matches, not the fit: covered by pytest only), a
  scalp with another uv layout AND another shape, Fit with mesh-lock edits on Helen (pytest for `fit_data` only), the
  hair mesh rescaled to match, shots (sh020 / sh025) on a swapped scalp, grooming-check after a swap.

### Handoff between the user's two Claude accounts (kept up to date by whichever account is lead)

Sessions of one account cannot see or message the other's. This block is where each says what it did, on which
branch, so the other can carry on. Newest first.

- **2026-12-06, W2C session (from the lead 044):** branch `claude/grooming-v03-w2c-scalp-0a5efb` (from e6d4ad4): notes 33,
  36, 37 done (76a7286, ae69b05, 2727259), block "W2 phase B part 2c: scalp" above. No push. Touches `grooming_masks.py`,
  `grooming_adapter.py` (split_regions records the scalp, on_created), `build_hda.py` (scalp_smoothing), the File and
  Display menus; not `region_owners` / `lock_strands` / note 49's code.
- **2026-12-06, W2B session (072):** branch `claude/grooming-v03-w2b-strands-88e4c8` at the commit after a82e755
  (part 1 done, the lead's 45f592b merged, block "W2 phase B part 1" above); note 49 on its own branch
  `claude/grooming-v03-w2b-note49-wip` (ccb6c72, QC regressions, not for merge). Ranks and note 49 wait for the user's
  call through the lead. No push.
  Later the same day: note 49 merge-ready on that branch (code 6a3ce12, notes 28 / 30, Overlap, Influence layers, W2C
  carried; block "Note 49 made merge-ready" in the note 49 section); merging is the lead's. No push.
- **2026-12-06, 072 for W4's findings:** branch `claude/grooming-v03-w4-fixes` (from fb93776): the outline kept by
  what the made mesh reads (`made_outline_keep`), back_18 and L / B traced; block "W4 findings answered by 072" at
  the end. No push.
- **2026-12-06, 072 for P5 L / B from Select:** branch `claude/grooming-v03-lb-hotkeys` (from 39131c5): suite
  `config/Hotkeys` default bindings of two shelf tools; block "P5 L / B from Select too" at the end. No push.
- **2026-12-06, 072, Influence mode menu:** branch `claude/grooming-v03-influence-menu` (from 859792b): Compete /
  Overlap menu; block "Influence mode as a menu" at the end. No push.
- **2026-12-06, 072, back_04 / back_20 traced:** same branch, docs only: `spine_smooth` spreads a sharp real mesh
  twist; block "back_04 / back_20 leave their Section" at the end, proposed fix for v0.3.1. No push.
- **2026-12-06, 072, back_04 / back_20 twist fixed:** branch `claude/grooming-v03-twist-flat` (from 983a657):
  `spine_smooth` blurs the frame's angle by band flatness (`lock_flat`). helen_v01 lock_outside 0.405 -> 0.208, so the
  KNOWN is gone. The eq-base byte-equal checks move by design. Block "back_04 / back_20 twist fixed" at the end. No push.
- **2026-12-06, this account (lead 044 again).** Picked up from the handoff above. 99915bc: W2A merged. 09f049b: v0.4
  spike (cache against Houdini Procedural: Hair). 2654816: 063's note 31 prototype block merged (the last commit of
  `claude/grooming-v03-b2i-user-look`). The fx step of accept_v03 rerun alone on the lead's HDA of 38d6c1e
  (sandbox `tests/t112_v03_b5/out5c/`, `run5c.sh --only fx`): 38 PASS, 1 KNOWN (`i6_shot_sh025_curl_kink`, as
  before), 0 FAIL; `i4_recook_kink_alone_1lock` display 0.218 s against 0.3 s, grown = changed. So out5's 0.328 s was
  the busy machine, not B8'. Sessions of this account: `070 · UI · Tiếp W1 panel và HUD Grooming` (W1 items 8-10,
  branch `claude/grooming-v03-w1-panel-b*`), `071 · DCC · Tiếp W3 tăng tốc Grooming` (W3 steps 1-4, branch
  `claude/grooming-v03-w3-speed-b*`), `072 · DCC · W2B sửa sợi tóc Grooming` (W2 phase B part 1: items that do not
  touch the per-lock loop or `region_owners`, branch `claude/grooming-v03-w2b-strands*`; part 2, notes 49 / 28 / 30
  / 33 / 36 / 37, after W3 merges). 060, 063, 064, 065 archived (the user's yes).

- **2026-12-06, first account, W1 resumed (session from the lead 044):** branch `claude/grooming-v03-w1-panel-b-a4cba3`
  (from 4586fd0): the lead's 99915bc merged (213058a), items 8-10 done (aee1fe1, dd014ba, then the item 10 commit);
  block "W1 Panel and HUD: result" above. No push. The menu bar and Rest | Anim wait for the user's look of the grabs.
- **2026-12-05 ~07:30, second account, stopping (the user: "write the handoff, then stop everything").** All its
  sessions and hython runs are stopped; nothing pushed. State to pick up from:
  - Lead `claude/grooming-v03-lead` at 68964fb (origin/main merged in 38d6c1e). pytest 1749 passed. accept_v03 on
    38d6c1e (sandbox `tests/t112_v03_b5/out5/`, `run5.sh`): 170 of 171, one FAIL `i4_recook_kink_alone_1lock`, a
    timing: display 0.328 s against 0.3 s (0.271 s on b605588's run out4), grown = changed, so the result is right.
    Unknown whether B8' slowed it or the machine was busy (W2A ran hython at the same time). A rerun of the fx step
    alone on an idle machine (`run5b.sh --only fx`, out5b) was stopped by the user before it finished: rerun it first.
  - W1 (`067`, branch `claude/grooming-v03-w1-panel-00cd7c`, worktree `.claude/worktrees/grooming-v03-s4-section-9068af`,
    clean): stopped by the account's usage limit. Done: ce734d7 operation toolbar, grouped HUD, Paint opens on Layer;
    0624a43 menu bar, Rest | Anim, tools go to Rest, Display overlays, Reset settings; 4586fd0 radial Select entry,
    eyes (ban, focus under isolate, refused dim eyes). Not done: few words / defects (item 8), Help (item 9), grabs,
    contrast, pytest, its plan block; it has NOT merged the lead's 68964fb yet (the HUD key words of B8' conflict with
    its HUD work in `points_keys.hud_template`). The mockup-first items (menu bar, Rest | Anim) were built without a
    recorded user pick: check with the user before merging.
  - W3 (`068`, branch `claude/grooming-v03-w3-speed-dde0d4`, worktree `.claude/worktrees/grooming-v03-w3-speed-dde0d4`,
    clean): stopped by the usage limit after 7433bc1 (`region_owners` in numpy, output 1 splices changed locks). Not
    done: locks cooked side by side, effect edits skipping work, the numbers against P10, its plan block; has NOT
    merged 68964fb. Step 5 waits for W1.
  - W2A (`069`, branch `claude/grooming-v03-w2a-measure-23c640`): done. c92576a measurements, 3739917 merge of
    68964fb, 5f73c64 re-measured within 0.02 and its handoff line. Ready to merge into the lead; its block in this
    file holds the numbers W2 phase B starts from.
  - Next for the lead: rerun the fx step; merge W2A; resume W1 and W3 (each merges 68964fb first); W2 phase B after W3.

- **2026-12-05, W2A session (069):** branch `claude/grooming-v03-w2a-measure-23c640`: c92576a (block "W2 phase A:
  measurements"), 3739917 (68964fb merged), the commit after it (re-measured on 68964fb, `out3/`). No push.
- **2026-12-05, second account (lead: session "Kiểm tra session đang có", worktree
  `.claude/worktrees/grooming-v03-s2-effects-451738`, branch `claude/check-co-ss-nao-4527c7`, used only to run things).**
  Everything below was committed in the lead worktree `C:/Users/DTA PC/AppData/Local/Temp/claude/f1bb0e721b230d2d/
  1ad0ae4b-64b4-45a2-a3fb-a14fe1b023e3/scratchpad/v03lead2` (branch `claude/grooming-v03-lead`); nothing pushed.
  - 506a319, 2e1bdd1: the block "Fix round: picks answered and packages rescoped" above (P1-P11, order, packages).
  - 38d6c1e: `origin/main` (0a7e08f, v0.2b's B8' and t106 fixes, the Fusion DOF and loader work) merged into the lead
    branch. The local `main` ref is stale (1801025): merge or compare against `origin/main`. Conflicts resolved:
    `points_keys.hud_template` (main's Houdini key words; v0.3's tilt row became "Tilt, width, thickness: Section
    mode" on key U, and `test_grooming_points_keys` lists U as known); `build_hda.py` made-mesh VEX (main's vertex uv
    with v0.3's `NL` ring count, caps too); `tools/fx/grooming/CLAUDE.md` (main's B8' notes replace the two older
    bullets, then v0.3's); `otls/mono_grooming.hdalc` rebuilt with hython from the merged code. pytest 1749 passed.
    accept_v03 on 38d6c1e: sandbox `tests/t112_v03_b5/out5/` (`run5.sh`), result in the next entry.
  - Sessions started from this account (2026-12-05), each in its own worktree, branched from the lead at 2e1bdd1
    (before the merge; each merges the lead's head before it hands back), no push, a plan block each when done:
    - `067 · UI · Sửa panel và HUD Grooming W1`: package W1, branch `claude/grooming-v03-w1-panel*`.
    - `068 · DCC · Tăng tốc Grooming W3`: package W3 steps 1-4, branch `claude/grooming-v03-w3-speed*`.
    - `069 · DCC · Đo tóc hụt mesh Grooming W2A`: W2 phase A (measure only), branch `claude/grooming-v03-w2a-measure*`,
      sandbox `tests/t116_w2a_measure/`.
    The app adds a suffix to each branch name: `git branch --list "claude/grooming-v03-w*"` finds them.
  - Still to do by the lead: merge W1 / W3 / W2A when they report; start W2 phase B after W3 merges; W3 step 5 after
    W1; W4 after all; a release after PR #64 (v0.4's order).

### B2, note 31: "own", each lock grows on its own skin (2026-12-04, prototype only, nothing in the HDA)

The user wants an option beside today's shared skin, which stays: each lock grows like a hand groom with one Hair
Generate per lock. Prototype `t109_density_d.py own`, sheet `out/dens/look/sheet_density_own.png` (c | own).
- Footprint: today's `REGION_FOOTPRINT` disc (0.5 x the widest band of the lock's first tenth, round its root on the
  skin). It is the rule drawn locks and Update regions already use and freeze, so no new projection is needed.
  The mesh's projected root band would fit flat locks better (the disc is too large across the thickness), but it
  would be a new step. Every lock covering a skin prim grows it at the full density (share 1: region_frame, join,
  density and the layers' VEX).
- Fill: skin no footprint covers goes to one lock only, the one whose mesh lies nearest over it (today's rule
  without the 0.1 cm stacking share, `REGION_MESH_SHARE_CM` 0). The section floor stays (note 18: keep c).

| | c today | own |
|---|---|---|
| strands | 118,705 | 130,466 (+9.9 %) |
| shared skin prims (of 24,320) | 9,626 | 2,410 (footprints overlapping) |
| per cm² of mid section p5 / 50 / 95, spread | 181 / 367 / 3,664, 20.3 | 181 / 430 / 3,822, 21.1 |
| per cm² of mean section p5 / 50 / 95, spread | 240 / 356 / 4,446, 18.6 | 264 / 422 / 4,638, 17.6 |
| 1 cm patches with no roots (of 576) | 132 | 141 |
| patches at 150/cm² or more | 150 | 148 |
| patches thinner / thicker than today by 5 % | - | 147 / 175 (ratio p5 0.50, p95 1.58) |
| roots off their lock's skin (of 6,000) | 78 | 103 |
| own mesh over 1 cm farther than the nearest lock's | 232 | 264 |
| cold cook | 13.0 s | 14.8 s |

- Correction to note 18 d's notes: most of today's 9,626 shared prims come from the 0.1 cm stacking share past
  the footprints, not from footprints overlapping (2,410 are footprints).
- The gain goes to locks whose footprints overlap: hair_back_05 3,040 -> 3,998, back_01 2,514 -> 3,603, back_13
  2,298 -> 3,486, back_06 / 18 842 -> ~1,420. No lock loses more than 1 %.
- The 132 bare patches of today are skin whose roots start their lock elsewhere (under floating mesh, root_far)
  and skin at the scalp's edges. own adds 9, where the fill now has one owner whose mesh floats. The fill covers every
  prim (no prim without an owner), but its roots can still move to the lock's start.
- Editing one lock never changes another's count through a footprint. Fill skin can still move between two locks on
  Update regions when a mesh moves (it goes to the nearest mesh).
- On the sheet, today and own look the same from these views.
- To build: `grooming_masks` divides layers by the owner count in Python (the region keys, the layers' add): own
  needs share 1 there too. Not tested: layers on, drawn locks, the GUI.

- Note 63 (the user, 2026-12-06, on W1's grabs of the menu bar and Rest | Anim): drop the node path from the top bar.
  The interface components in general look ugly, "AI-made", tacky. The user's idea: list which kinds of components the
  interface has, make each a module, then redesign them. Lead's reading: an inventory of the grooming panel's
  component kinds (bars and menus, icon / text / segmented buttons, combos, fields and sliders, ramps, tree rows and
  cells, chips and badges, sections and tabs, HUD rows, tooltips, the message line), one module per kind on top of
  `tools/fx/look.py` (shared with the MonoFX Loader: a change there is pixel-checked on both), 2-3 design directions as
  mockups through the skill dcc-panel-design (Houdini 22's own look and the Info panel of note 55 as references), the
  user picks, then the panel is rebuilt on the modules. Not decided: whether W1 merges first for its functions.
  Decided by the user (2026-12-06): W1 merged first for its functions (35de500), the path dropped (89ece91); the
  component inventory, modules and redesign are put off until after the product ships (not in this round).

## W3 result (partial, 2026-12-05, branch claude/grooming-v03-w3-speed-dde0d4)

Done (headless hython, Helen t114 copy, sandbox t116_w3_speed):
- Step 2: `logic.region_owners` in numpy (`_region_owners_numpy`, `MeshNear`; the Python one kept as reference,
  equal on 60 random seeds and Helen). Python 3.12 `sum` is Neumaier and MSVC `pow(x, 2)` is not `x*x`: `_dist_rows`
  matches both. Update regions 3.0-3.2 s -> 0.74-0.87 s (target 0.5 s; left: region_mesh recook 0.18 s, `_mesh_near`
  0.14 s, per-point writes 0.15 s). Frozen split sha1 equal to before.
- Step 3: `cook_hair_cache` splices: up to `SPLICE_MAX_LOCKS` (6) changed locks with the same schema and topology
  are written over a copy of the last merge (`_splice_merge`, `_MERGE_LAYOUT`). Output 1 after a one-lock edit
  0.25 s -> 0.07-0.09 s, digest equal to a fresh merge (1, 1 and 10 locks).
Not done: step 4 (skip `region_cut` when no effect on the lock reads a painted layer: every read of input 2 goes
through `fx_strand_w`, only when `p[SLOT_MASK] >= 0`; a per-lock flag from `cook_fx_stack` + a switch on the fx
wrangles' input 2), step 1 (parallel loop: a compiled For-Each is blocked by hairgen's Python SOPs; separate chains
do not cook in parallel), the byte-equal eq runs, the bench against P10, accept_v03.

## W3 result (2026-12-06, branch claude/grooming-v03-w3-speed-b-d680bc, head 985358f)

Steps 1-5 done (steps 2-3 were the partial block above, 7433bc1). Headless hython 22.0.466, Helen (`helen_v01` +
`alib.fresh`), frame 0, display Hair (full), Houdini's default threads (32), sandbox `tests/t118_w3/`.

**What changed**
- Step 1, locks side by side: the per-lock For-Each is a compiled block (`build_hda._compile_loop`, `multithread` 1).
  Python cannot run inside one, so the cache's loads go before the loop (`loop_feed`, packed per lock and kind,
  `config.LOOP_FEED`) and what the loop keeps leaves it packed and tagged (`config.LOOP_EMIT`) for `loop_store`, which
  stores in the old order (`put` stays the one store of a lock's hair: `store_lock_hair`, which qc_tamper / qc_fault
  wrap now). Outside inputs come through Compile Begin + Fetch Input; geometry read by path in an expression becomes a
  spare input; hairgen's and hairclump's switches are baked to the branch the loop always takes (their other branches
  hold Python SOPs). Output 1's copy of the loop is compiled the same way.
- Step 4, effect edits skip work: the effects stack is a feedback loop under the top effect, then the top effect's pass
  alone (`fx_top_*`). A lock of ONE effect now keeps its strands before it too (`fx_pkey` = `config.FX_NO_EFFECT_KEY`;
  `lock_keys` writes `fx_load`, since `fx_start` alone cannot tell for one effect), so an effect added on top of the base
  stack runs alone on every lock. Not done: skipping `region_cut` while the prefix is loaded (the whole compiled loop
  is 0.17-0.20 s on an all-lock effect edit; little left to gain).
- Step 5, the panel's release: `lock_infos` reads each spine's points in bulk (0.12-0.19 -> 0.036 s; the same values,
  checked on Helen's 61 locks). The release cooks the display once; its second `cook_display` (Focus) costs 0.0 s.
- Fix found by accept: `_splice_merge` (7433bc1) failed output 1 when a changed lock lacked an attribute another lock
  brought into the merge (an added Length on one lock, after a Length on another). Such an attribute is skipped for
  those parts; the splice equals a fresh merge at every step of accept's recook sequence (`probe/w3_lenerr.py`).
- `region_owners`' signature is unchanged.

**Numbers against P10** (`probe/w3_bench.py`, `bench/w3.json` and `bench/base.json`; 5 repeats, min / median / max;
no other hython running, checked by tasklist before and inside each run; base = the lead's 99915bc, `base_suite`)

| P10 target | W3 985358f | lead 99915bc | |
|---|---|---|---|
| cold <= 3 s (second cold cook in the process) | 1.39 / 1.41 / 1.65 s | 5.70 / 5.75 / 6.38 s | met |
| cold, first cook after opening the scene | 4.37 s | 6.62 s | over 3 s: includes Houdini's first VEX compile of the HDA |
| one-lock edit incl. panel <= 0.3 s (headless release, hair_back_05) | 0.247 / 0.300 / 0.315 s | 0.361 / 0.393 / 0.429 s | at the line: median 0.300, 2 of 5 over |
| one-lock edit, display cook only (hair_back_05 / hair_bang_11) | 0.237 / 0.064 s (median) | 0.253 / 0.068 s | one lock: no gain from side by side |
| ten locks <= 0.5 s | 0.349 / 0.381 / 0.399 s | 1.31 / 1.42 / 1.48 s | met |
| effect on all locks, add <= 1.5 s (Kink) | 0.182 / 0.204 / 0.428 s | 0.98 / 1.04 / 3.92 s | met |
| effect on all locks, edit <= 0.8 s | 0.184 / 0.197 / 0.235 s | 1.02 / 1.18 / 1.21 s | met |
| Update regions <= 0.5 s | 0.77 / 0.80 / 0.85 s | 2.31 / 2.34 / 2.47 s | NOT met |

- "Cold" is the bench's (and t115's) cold: the node's LockCache dropped and every `*keys` Python SOP forced, which
  cooks the display loop through `disp_capture_keys`. Output 1 read after each edit: 0.1-0.33 s.
- One lock: hair_back_05's own regrow is ~0.18 s of the 0.24 s cook (its frizz is a lock setting, so the lock grows
  again from hairgen); compiling does nothing for a single lock. The release is that cook + `lock_infos` 0.036 s +
  ~0.02 s of panel work.
- Update regions: unchanged since the partial block (region_mesh recook ~0.18 s, `_mesh_near` ~0.14 s, per-point writes
  ~0.15 s are what is left). A follow-up if the target holds.
- Memory: the live cache is larger, since every lock with an effect keeps its strands under and after its top effect
  (two prefix states a lock): after the bench's cold cooks 1.08 GB live (lead 0.92 GB), and on Helen fresh 669 MB
  (lead 378 MB). All inside the default "Undo cache, GB" of 2; fewer undo states fit.

**Bytes**: output 1 single-threaded (`HOUDINI_MAXTHREADS=1`) is byte-equal to the lead's 99915bc single-threaded on
Helen fresh (digest 10f8bf127f4df0e7, P 309015fa1bee61ea; also after the W1 merge). The lead itself is not byte-stable:
two single-threaded runs differ up to 1.8e-7, multithreaded runs differ 2.2e-5 from single-threaded (hairclump).
accept_v03's i1 byte-equal checks (Helen fresh, edited, v0.1 as saved, sh020 / sh025) pass.

**accept_v03** on 985358f (`acc3/`): 167 PASS, 4 KNOWN, 1 FAIL.
- FAIL `i4_cost_curl_kink_cook`: cook_x 2.34 against 2.0 (Curl 0.16 turns/cm + Kink on every lock, cold output 1,
  median of 5: base 1.53 s, curl+kink 3.58 s; the lead's out5c: 5.50 / 10.96 s, 1.99). The limit was NOT moved.
  Cause, traced (`probe/w3_curlcost.py`): side by side made the base 4 x faster, but the two merges of the per-lock
  cache (`hair_cache` and `groom_cache`, Python `hou.Geometry.merge`, single-threaded, 0.71 s each for 12 M points;
  Houdini's Merge verb is the same speed) grow with the points (x 2.87) while the loop grows x 1.7. The test's cold
  forces `disp_capture_keys`, so the display's merge is in both of its numbers. Against v0.2b's cook, which the config
  comment names as the reference (`CURL_TARGET_COOK_X`: "x v0.2b's cook"), curl+kink is 0.65 x the lead's base cook.
  For the lead: keep the test's definition (then the merges must go multithreaded or away), or grade it against
  v0.2b's cook as the comment says.
- Decided (the user, 2026-12-06): graded against v0.2b's cook. `accept_v03.py` now divides curl+kink's median by
  v0.2b's cold cook of output 1 on the same scene (`fx_fullcook_base*`, already run by the same step); points against
  v0.2b's points too; limits unchanged (2.0 / 3.0), this build's own ratio kept in the evidence. Re-graded from acc3's
  timings (`acc4/`, `--only fx`, no job re-run, since 072's accept was timing): cook_x 0.603 (3.58 / 5.94 s), points_x
  2.865, both PASS; the fx step 40 checks, 0 FAIL, 2 KNOWN. So accept_v03 on 985358f: 168 PASS, 4 KNOWN, 0 FAIL.
- The 4 KNOWN are the lead's own (i3 ramp, i3 repeat bytes, option cases vs fe9cc04, i6 sh025 curl+kink).

**Not tested**: the GUI (headless only: no Houdini GUI without the user's yes), so the panel's release is the
headless controller's, not a frame drawn; output 1 multithreaded byte-equality (only within accept's spread); drawn
locks' `lock_infos` (same code path, not run on a drawn lock); a shot with Shot deform on; scenes with density layers
beyond accept's; memory under a long undo chain.


### W3 merged (lead, 2026-12-06; the user: "Gộp W3")

- 963dfe4: W3 (session 071, branch `claude/grooming-v03-w3-speed-b-d680bc` at b7ed8c3) merged; its block "W3 result"
  holds the numbers. P10 met except Update regions (0.80 s against 0.5) and the one-lock edit with the panel (median
  0.300 s, 2 of 5 over). Update regions goes to W2 phase B part 2: the local re-split of notes 30 / 49 recomputes only
  the skin near the changed lock, so the full re-split stops being on the artist's path (File > Update regions only).
  The one-lock edit is to re-measure after part 2.
- Reference of `i4_cost_curl_kink_cook` corrected (the user's yes with the merge): `config.CURL_TARGET_COOK_X` says
  "at most 2 x v0.2b's cook", but the check divided by the same build's no-effect cook. W3 made that base 4x faster
  (the per-lock loop side by side) while the two Python cache merges stay single-threaded, so the ratio rose to 2.34
  although the curl cook itself fell 10.96 -> 3.58 s. The check now divides by the v0.2b suite's cold cook of output 1
  (`fx_fullcook_base*`, the same Helen fresh scene); points against v0.2b's points too (071's 2f7ff31, taken in the merge). On W3's
  own run (`tests/t118_w3/acc3`): 3.582 / 5.94 = 0.603, limit 2.0 unchanged.
- Cache memory rose 378 -> 669 MB on Helen fresh (two prefix states per lock with effects): under the 2 GB default,
  fewer undo steps kept. Not tested by W3: GUI, multi-threaded byte equality, drawn locks in `lock_infos`, a shot with
  Deform on.

### Note 49: skin between the root ovals (the user, 2026-12-06)

- Measured by 072 (side branch `claude/grooming-v03-w2b-note49-wip` 8a39a33, re-split Helen, frame 0, headless): with
  ovals of Width x Depth at the root (0.06-3 cm2) and the open skin given to the nearest root, the lock at a cluster's
  edge takes all of it and the inner / stacked locks keep their oval alone: bang_01 239 -> 4560 strands, bang_09
  1430 -> 13, base_19 2606 -> 359, base_20 8661 -> 281; 9 of 20 fringe and 12 of 21 base locks under the few-strands
  warning; total 118,705 -> 99,924. Every new grooming-check fail sat on base_19 / base_20.
- Decided: the open skin is shared by root size + Territory. A point no oval covers goes to the lock with the least
  distance-to-root / reach, reach = the root oval's size x Territory (weighted split), so a bigger root claims more
  skin and resizing the root scales it. Territory: new parm, default 1, min 0, inherited All locks > group > lock.
  0 = the oval only; 0 on All locks leaves the open skin bare (the "bare" option is that setting); some locks at 0
  leave their open skin to the neighbours.
- Same day: the 0.294 the ranks were judged against belonged to Helen's old saved split; the lead's code after
  Update regions reads lock_outside 0.322 (fail) and skin_thin 0.235 (fail). Ranks are re-judged against the lead on
  the re-split scene; the outside reference is set on note 49's split once it works.
- Notes 33 / 36 / 37 moved to session 074 (branch from W2B a82e755), 072 keeps note 49 and notes 28 / 30.
- Refined the same day (the user): the parm is **Influence** (default 1, min 0, inherited All locks > group > lock);
  **territory** stays the word for the skin a lock ends up owning. Reach follows the oval: the distance is measured in
  the root oval's frame (Width and Depth axes, turned by tilt), each axis divided by its half-axis, so d <= 1 is the
  oval; score = d / Influence, the least score owns the point. Influence is a pull against the neighbours, not a
  radius: a lock alone takes all open skin around it. A far cutoff (advanced, default wide enough to leave Helen
  unchanged) leaves skin bare where every lock's d is past it.
- Influence is parm x mask, like density (the user, same day): effective influence at a skin point = Influence x the
  lock's Influence mask there (painted, 0-1, unpainted 1). 1 = neutral (the geometric split); 0 = the lock takes no
  open skin there, its oval stays its own (the mask never acts inside the oval), that skin goes to the next-best lock
  and is bare only where every lock is 0; 0.5 / 2 move the boundary toward / away from the lock (equal ovals 6 radii
  apart: 3 / 3, A = 0.5 -> 2 from A, A = 2 -> 4 from A). Density 0 = bare; Influence 0 = handed to the neighbour.
  Order: the parm with note 49, then notes 28 / 30 (local update), then the mask (painting it re-splits regions).
- Measured (072, side branch 884301d, re-split Helen, frame 0, headless): oval-shaped Influence alone lets the back
  caps (ovals 3-4 cm) take most open skin: back 40,310 -> 82,770 strands, fringe 18,948 -> 6,697, base 59,447 ->
  10,463; every new grooming-check fail is a lock owning skin away from its mesh (bang_12 10.2 cm2 on a 1.25 cm2 oval),
  whose roots then cross 8-9 cm to join the mesh. Ranks c and b, re-judged on the re-split scene against the lead
  (0.322), fail at some seeds: the lead's ranks stay.
- Decided (the user, same day): a mesh limit on top of Influence. A lock takes open skin only where its own mesh lies
  over it (the lead's mesh_near test); among those, the least d / influence wins. Skin no mesh covers falls back to
  the lead's rule. Region groups for Helen: not now.
- Influence Mode (the user, same day): Compete (default) or Overlap, inherited All locks > group > lock. An Overlap
  lock does not compete: it also grows on skin others own, wherever its mesh lies over the skin, d / influence is
  within the Influence limit (the far cutoff is its reach here) and its Influence mask is not 0. A shared point's
  density is split by effective influence (1 + 1 = half each; 1 + 0.5 = 2/3 and 1/3), so the total stays the
  density. Groups get overlap through inheritance (e.g. the fringe group over base at the forehead). Order in W2B:
  mesh limit, notes 28 / 30, Influence mask, Overlap.
- Far cutoff in cm (the user, same day): "Max reach (cm)", inherited All locks > group > lock; skin farther than it
  from a lock's root is never that lock's (Compete, Overlap or fallback); not scaled by Influence. Default above
  Helen's farthest owned skin, so Helen is unchanged; it also bounds the local region update. Replaces the
  oval-sizes limit.
- Built by 072 (c98ef4a, merged with the lead's 75a77bd in defc9d6; sandbox `tests/t119_w2b/`, headless):
  - Root join (the lead's call 1): the join was not the cause (control J, the old disc as fp_out: base_16 / 17
    unchanged). root_pick lays a lock's start roots (its own roots under floating mesh, the start extras) round its
    root, and could only place them on the lock's own region within its sunflower disc. With the oval as footprint
    the region round a cap's root held a third of the old disc (base_16 oval 0.84 x 0.27 cm), so base_16 / 17
    placed 280 / 301 of ~2,400 far roots and their first tenths were empty. Now root_pick places them on the whole
    skin round the root (`pick_skin`: the region, then SCALP_FINE without its detail attributes; a first try with
    SCALP_REGIONS' detail attributes overwrote region_frame's and broke other locks). Helen, re-split, against the
    lead split: width_ratio 0.828 / 0.834, start_share 0.491 / 0.534 (base_01, from the split: 0.491 before the fix
    too), fill_d 1.36 / 1.30, outside 0.331 / 0.322; start roots 49,844 / 51,038. Still worse than the lead split,
    and failing as before: root_clumped 0.608 / 0.512, root_spacing_low 0.222 / 0.335, skin_thin_share 0.193 /
    0.170.
  - Max reach: `max_reach_cm`, default 25 (Helen's farthest owned skin 18.0 cm on the lead split, 20.3 cm on the
    mesh-limited split): 0 bare, 0 owners changed against the mesh-limited split. Straight line from the root on
    the skin; it caps the oval, the weighted pick, the mesh limit's nearest mesh, the fallback and every_lock.
  - `config.REGION_WEIGHT_OVALS` = 10, internal (the lead's call): the weighted pick takes a lock only within 10
    sizes of its root oval, past that the fallback decides. Without it 610 of Helen's 24,320 prims left the fallback
    and hair_bang_08 went outside its mesh (outside 0.99, inside 0.31). Cause: the fallback shares a point among the
    stacked layers whose meshes lie within the share distance, the weighted pick gives it to one lock. bang_08 lost
    the 24 prims (2.6-8.1 cm from its root) it shared with hair_bang_20, the layer under it; its far roots then come
    from other skin and its strands sit 0.9 cm lower at 3/10 of their length (mean y 171.79 -> 170.92 cm), under its
    thin mesh. Not a root-place problem like base_16 / 17; the stacked layer is Overlap's case, so the cap goes when
    Overlap shares those points. Max reach still caps every rule.
  - Local update (notes 30, calls 3 / 4): each changed lock's candidate points are kept within its Max reach now and
    before (on top of its oval and the mesh rows); write_data also marks every lock whose split inputs differ from
    the stored data (Influence, Max reach, any shape edit along the lock). Helen, 16 edits: every one equal to the
    full split, 45-6,149 of 24,320 points, 0.64-0.86 s on the merged head (full split 1.04-1.21 s on the same run;
    the floor is the cooks and reading the mesh distances, ~0.6 s). W2C's scalp accept passes on the merged head.
  - Proposed for the lead to record: the lock_outside reference on note 49's split is 0.331 (limit 0.30 kept). The
    lead split reads 0.322 after Update regions (hair_back_04). On note 49's split the worst is hair_base_17 in its
    ninth tenth (0.331; its first two tenths read 1.0 / 0.99 but the check judges tenths 3-9). Not traced; a guess:
    strands rooted under the far end of its floating mesh crossing the gap there.
- Overlap built by 072 (2026-12-06, branch `claude/grooming-v03-w2b-note49-wip`; pytest
  `tests/test_grooming_overlap.py`; sandbox `tests/t119_w2b/` ov.py / ovqc.sh / w2c_w.py, headless):
  - Setting `influence_mode` (0 Compete, 1 Overlap, read as Overlap from 0.5; inherited All locks > group > lock like
    every setting; panel slider 0-1 for now, a proper toggle is panel work). In `_SPLIT_SETTINGS`, so a change re-splits.
  - Split: Compete (`region_owners` / `region_owners_local`) runs without the Overlap locks (`_compete_parts`: their
    roots, ovals, Influence, reach and mesh distances left out), then `logic.overlap_owners` adds each Overlap lock
    inside its root oval and wherever its mesh lies over the skin by the mesh limit's own test (within
    REGION_MESH_OVER_CM of the nearest mesh of the point's group among the locks within their reach), within its
    Max reach, effective influence > 0. `region_mesh` lists every lock of the group at every prim, so "listed" is
    not "over": the first build took that and gave each Overlap lock all 24,320 prims.
  - Density: `logic.owner_weights` (effective influence per owner) frozen as the point array `owner_weight` only
    while some lock is in Overlap; region_prims carries it as prim `owner_w` and a weighted mean density; region_cut
    writes `share_w` = all weights / the lock's own, which region_frame / region_join / region_density / mask_apart
    divide by instead of `share` when it exists. Without an Overlap lock nothing is written and every reader takes
    the old path (pytest unchanged, full split owners identical to ae18526's on Helen). mask_read's tables and
    region keys take the weights (digest and each lock's area / divisor). W2C: `carry_owners(weights=)` carries each
    owner's weight with it ([] when one came without), owner_weight skipped from the copy-nearest attributes.
  - Local update: the old owners stripped of the Overlap ids, Compete local on the rest, Overlap added over the
    whole scalp again; a change of which locks are in Overlap splits in full (`_LAST_SPLIT` keeps the set). Points
    outside the local set whose owners change get their owner_dist too.
  - Helen (n49F2 copy re-split on this code as the baseline; its stored split was 918 prims off the current rule
    before this change, the same with ae18526's code), hair_bang_04 / 05 / 12 / 13 / 08 in Overlap: one undo step,
    full split 1.24 s; Overlap prims 7 / 5 / 10 / 10 / 134, all shared; 151 prims weighted; strands 99,926 ->
    99,924. Changed locks: bang_08 1,113 -> 750 (its skin now shared half and half with bang_20, 3,650 -> 3,804),
    bang_10 1,566 -> 1,772, bang_12 149 -> 138, bang_13 146 -> 140, bang_02 / 03, back_05 / 19, base_20 a few.
    Local after 4 edits (bang_01 Influence, bang_04 Influence, bang_08 Max reach, base_10 Influence): 44-127 points,
    0.71-0.83 s, owners and weights equal to the full split each time; undo back to the Overlap split, undo of the
    mode back to the Compete split with no owner_weight. W2C accept 25/25 on the Overlap scene; remesh / scale 1.1:
    owner_weight carried on every prim with its owners (0 mismatched).
  - grooming-check, Compete -> Overlap (same build): tip_center_off_worst 1.16 -> 0.80, lock_fold_worst 0.094 ->
    0.053, width_bulge_worst 2.14 -> 1.70, tip_end_wide 15.3 -> 12.8, lock_turned 0.067 -> 0.033 (bang_12 / 13),
    lock_skin_thin_worst 0.226 -> 0.207 (bang_02); bang_08 inside 0.922 -> 0.938, outside 0.003. Nothing worse.
    Fails before and after: maxseg, lock_dmax, root_clumped / spacing, width_bulge, tip_*, lock_fold, skin_thin.
  - `REGION_WEIGHT_OVALS` stays (proposed). Its reason no longer shows: with the cap off bang_08 reads inside 0.933,
    outside 0.003 (Compete) and 0.938 (Overlap). But the cap off moves 431 (Compete) / 398 (Overlap) prims among
    other bang and base locks (base_13 1,065 -> 622, base_16 2,459 -> 2,022, bang_02 1,276 -> 944) and thins
    bang_02's skin: lock_skin_thin_worst 0.207 -> 0.285 with Overlap (0.226 -> 0.329 without), uncovered worst
    0.125 -> 0.143. The comment in config says why.
  - Not tested: the panel row and its look (GUI), an Influence mask with Overlap (the mask has no source yet), a
    group-level Overlap, Overlap on a drawn lock's delete path (`_split(only=...)`: pytest-free, hython not run).
- lock_outside (lead, same day, from 072's dab1173): KNOWN, limit unchanged at 0.30. The lead's own split reads 0.322
  after Update regions (the 0.294 every rank variant was held to belonged to Helen's old saved split); note 49 with
  the start-root fix (root_pick on the whole skin round the root, c98ef4a) reads 0.331. Held to "not worse than
  0.331" until the Overlap mode, which gives stacked fringe layers back their shared skin (bang_08 lost 24 prims
  shared with bang_20). config.REGION_WEIGHT_OVALS = 10 stays internal until then (without it 610 prims change
  owner and bang_08 reads outside 0.99).
- Influence mask placement (the user, same day): option (a), a row of a new kind "Influence" in the density layers
  list, with an owner (All locks / group / locks), the same brush and paint / fill child layers, stored per scalp
  point; its 0-1 result multiplies Influence for every lock under the owner (unpainted 1, never inside a lock's own
  oval); not counted in density; "Add influence layer" in the panel; painting it runs the local region update.
- Influence layers built by 072 (note 49 mask, the user's pick (a), 2026-12-06; commit 83b583d; pytest
  `tests/test_grooming_influence_layer.py`; sandbox `tests/t119_w2b/infl.py`, headless):
  - A row of the density layers list of its own kind `influence` (`config.MASK_PARENT_KINDS`): an owner (All locks /
    group / locks) like a density layer, paint / fill child layers stored per scalp point, one order shared with the
    density layers. Panel: "New influence layer" (menus, tree tool), a target icon, "x Influence" on the row,
    Properties show Opacity and a note. Density code reads kind `density` only (`density_order`, `layers_for_view`,
    `density_layers`), so Paint's Result view and every count stay density.
  - Result (`MaskData.influence_of`): the child layers over white (`logic.mask_stack` from 1), then 1 - opacity x
    (1 - mask). Per prim the mean of its corners; per lock the product of the layers on and reaching it
    (`grooming_masks.influence_by_prim`), fed to the split as `influence_mask` (parm x mask). Ovals are decided before
    it is read, so it never acts inside a lock's own oval. `_LAST_SPLIT[9]` keeps it; `_changed_since` adds locks
    whose mask changed.
  - Every layer write (`grooming_masks._write`: stroke, fill, add, delete, move, on / off, opacity, owner) runs the
    local region update for the locks under any Influence layer, in the same undo step.
  - Helen (`work/helen_v01_ov.hiplc`, Compete): a group layer on hair_bang, unpainted: 0 owners change (local 0.65 s,
    1,654 points, the 20 bang locks). A layer of hair_bang_08 alone, 2 cm black dab at its owned point farthest from its
    root: bang_08 127 -> 108 points (1,113 -> 996 strands), bang_10 and bang_20 take them; local = full split. Black
    over the whole bang_08 region: 127 -> 3 points, its oval. A black fill on the group layer: every bang lock keeps its
    oval, none goes empty; local = full. Undo (5 steps) back to the split before, byte-equal owners and strands.
    Black on a group layer moves nothing where only that group's locks compete: every one is multiplied by the same
    factor.
  - The local update covers all locks under any Influence layer, not only the layer that changed (0.64 s on Helen).
  - Not tested: the panel (GUI), painting it in the viewer state, an Influence layer with a lock in Overlap.
- Local region update re-timed by 072 (2026-12-06, 6a297d2, `tests/t119_w2b/n30_phase.py` on `work/helen_v01_n30.hiplc`,
  no other hython running; 5 edits x 2: Influence on bang_01 / base_10 / back_05 / bang_10, Max reach on base_17):
  - write_data 0.50-0.54 s (local, 45-731 points). P10's 0.5 s is met on 2 of 10, missed by up to 0.04 s. The
    0.64-0.86 s before were taken while accept runs shared the machine.
  - Per call, inclusive: `_split_parts` 0.34-0.37 s, of it the `region_mesh` recook 0.17-0.18 s and `_mesh_near`
    0.12-0.13 s; the rest of `_split_parts` 0.04-0.06 s (`_prim_centres` 0.025, `_roots_on_skin` 0.02, frames).
    `region_owners_local` 0.13-0.16 s (grows little with the points: 45 -> 731 gives 0.125 -> 0.137). `_write_split`
    0.013-0.05 s, everything else < 0.02 s (`_changed_since`, `_same_scalp`, whorls, parm sets).
  - So besides the recook and the mesh distances, `region_owners_local` is the one part worth a speed round (it builds
    the in-reach mesh matrix for the whole group, not only for the local points). The groom's own recook after it
    (strands regrown, not the split) is 1.0-1.7 s, outside P10.
- accept_v03 on ae1c795 (merged head, sandbox `out_accept3/`): 145 PASS, 22 FAIL. The same FAILs, numbers equal, on
  dab1173 (`out_accept_dab/`, opts and fx steps only), so they come from note 49's own split / root area before note 28
  and Overlap: output 1 has 3,485,692 points against v0.2b's 4,184,699 (i1 byte-equal x 11, the publish SHA, i4's
  points), i9 made mesh lock 62 outside 0.16 (limit 0.01), i9 mesh lock without override, i3 bend_start_half_stiffness
  moves 0.085 cm before 0.45, known_option_cases, i5 v0.2b checks, i6 curl_kink 0.103 (limit 0.1). Not loosened, not
  re-referenced: note 49 is not for merge until these are decided (the lead's call). The eq / persist / check steps
  were not run on dab1173.
- Note 49 made merge-ready by 072 (2026-12-06, head 6a3ce12, the lead's triage of accept_v03's 22 FAILs):
  - **Bug, fixed (82c1b58): a root oval was a cylinder through the head.** The oval test measured only the two axes
    in the root's tangent plane (Width, Depth turned by tilt), not the normal, so a lock owned every skin point whose
    projection fell in its oval, also on the far side of the scalp. Lock 62 (drawn_01) owned skin beside hair_back_18,
    14 cm away (i9 made-mesh lock outside 0.16, limit 0.01). Now the normal part counts as a third axis
    (`logic._oval_z`: dot(d, a x b) / the larger half-axis; VEX `fp_out` the same): outside 0.0 in every case, no
    mesh lock without its override (i9 passes), i3 bend_start moves 0.0 cm before 0.45 (it read 0.085: the stray
    skin's roots bent the start). pytest `test_an_oval_does_not_cover_skin_behind_it_along_its_normal`; the old test
    that held the normal part not to count was the bug and was changed with it.
  - **Bug, fixed (82c1b58): drawn locks' cards for the mesh limit.** `region_mesh` measured a drawn lock against its
    spine point alone; now the distance to the spine minus half the lock's width there (lock_width x edit_wf), as a
    made lock's card. The accept fixture scenes hold splits from before note 49 (10,010-20,598 of 24,320 points
    differ): the first write re-splits everything, so accept_v03_fx splits before its cold cook.
  - **Re-referenced (the lead's call): i1 byte-equal x 11, the publish SHA and the option cases' lock bytes.** Cause: note 49 changes every lock's
    territory by design (root oval + Influence + mesh limit), so output 1 is no longer v0.2b's: Helen fresh 4,184,699
    -> 3,449,564 points (3,485,692 on ae1c795, before the oval fix). New reference: this head's own output, a
    snapshot of 6a3ce12 (`accept_v03.py --eq-base`, sandbox `tests/t119_w2b/n49_base_6a3ce12`); any later change must be
    byte-equal to it. The option cases (`option_cases_vs_eq_base`, was `known_option_cases_vs_fe9cc04`) differed
    from fe9cc04 in all 26 for the same cause (99,928 strands against 118,705); against the snapshot only the recorded
    run-to-run `curl_phase_random_1` differs (KNOWN). `--base` (v0.2b) stays for the cook-time checks; i4 grades only the time (x 0.247, points
    reported beside it).
  - **KNOWN, graded (6a3ce12), limits unchanged:** (i5's lock_outside KNOWN gone with 6975190, the v0.3 twist fix: it
    passes 0.30 itself; `KNOWN_LOCK_OUTSIDE` removed) i5 v0.2b checks fail only on lock_outside_worst, 0.319 on the stack
    scene (hair_back_04; back_20 0.317), held to the lead's "not worse than 0.331" (`KNOWN_LOCK_OUTSIDE`). i6 sh025
    Curl + Kink +0.102 (Curl +0.104, limit 0.1): the same cause and locks as the recorded +0.132 (hair_back_13 / 14);
    band re-recorded about it, (0.082, 0.122) (`KNOWN_SH025`).
  - Found, not changed: on `work/helen_v01_ov.hiplc` (the Overlap scene) lock_outside reads 0.405, hair_back_04,
    whose strands halved (1,087 -> 558) when the oval fix took its far-side skin; skin_thin 0.287 there. Not the
    scene accept grades; told to the lead with the numbers.
  - **Overlap on Helen (sandbox `out/ov2`):** bang_04 / 05 / 12 / 13 and bang_08 (over bang_20) in Overlap; points
    they share 7 / 5 / 7 / 7 / 134; strands bang_08 1,113 -> 750, bang_20 3,788 -> 3,943, bang_10 1,566 -> 1,772,
    total 99,928. The local update equals the full split (44-127 points), undo exact. REGION_WEIGHT_OVALS stays:
    with it off 473 / 440 points change owner and kink and width_mid get worse; tip_center 1.16 -> 0.23 cm,
    tip_width 5.5 -> 0.52, dmax 1.16 -> 1.06 with Overlap.
  - **W2C carry (074's, now 072's):** `accept_w2c_scalp.py` 25/25 on this head on `work_v03/helen_v01.hiplc` and on
    the Overlap scene; `owner_weight` goes with `lock_owners` onto a remeshed scalp (36,624 points, 668 with weights,
    0 lists of another length) and a scaled one (145 with weights), regions keep `owner_w`.
  - **xdist-only failure, fixed (088d219):** `test_the_strand_turn_runs_after_the_smoothing_and_the_clump` imported
    `build_hda` with whatever `hou` an earlier test of the same worker left in `sys.modules`; a module-level
    `_build_hda()` now sets the fake `hou` itself. 1,919 passed, 12 skipped, serial and `-n auto`.
  - **Speed (7135290):** `region_owners_local` 0.200 -> 0.095 s a call: the reach tests use a numpy distance and the
    exact `_dist_rows` only within 1e-9 of the limit (`_past_reach`, pytest equal on every point), and the pass over
    the meshes before is skipped when its inputs did not change (`_same_split_inputs`). Local update ~0.50-0.55 s
    with other work on the machine (P10's 0.5 s met at idle, not under load).
  - accept_v03 on 6a3ce12 (`out_accept5/`): 170 checks, 167 PASS, KNOWN i3 ramp_share (reported, as before), i5 and i6 above, and one FAIL,
    the option cases against fe9cc04, re-referenced as said (re-run `--only opts`, `out_accept5_opts/`: 0 FAIL, KNOWN
    `curl_phase_random_1`). i1 x 11 and both publish SHAs equal to the snapshot; i4 x 0.247 (4.50 -> 1.11 s).
  - Not tested: the panel (GUI), painting in the viewer state, Influence and Overlap on one lock, Overlap set on a
    group, Overlap on a drawn lock's delete path (`_split(only=...)`).
- back_04's lock_outside 0.405 traced by 072 (2026-12-06, branch `claude/grooming-v03-w2b-back04` from 6b78e3b; sandbox
  `tests/t119_w2b/b04.sh`, `b04_lost.py`, `out/b04/`, headless, qc `--no-effects`): plain `helen_v01` re-split by
  the head reads 0.405 (hair_back_04) / 0.383 (back_20), by dab1173 (before the oval fix) 0.236 / 0.271; the Overlap
  scene reads the same 0.405 as its Compete copy, so Overlap does not move it. The oval fix does, and rightly: back_04
  lost 45 of its 121 scalp points (back_20 44 of 143), every one 14.8-15.8 cm from its root on the far side of the head
  (normal part of the oval distance -9.1 to -9.6, inside the old cylinder: in-plane distance 0.34-1.0), its own mesh
  13.8-15.0 cm away (the points it kept: 0.03-0.67 cm); hair_base_20 / base_21 took 43 each. Not a bug, and the mesh
  limit does not apply (its mesh is not over that skin). The share rose because the far-side strands were mostly
  inside the section at tenths 7-8 and diluted it: strands outside at tenth 8 went down, 257 -> 226 (back_04) and
  350 -> 295 (back_20), while the strands went 1,087 -> 558 and 1,302 -> 769. The 0.331 KNOWN was measured on a split
  that held that skin; the honest reading of these locks' own hair is 0.405 (the stack scene accept grades: 0.319).
  Limit 0.30 kept; whether to re-record the KNOWN is the lead's call. No code changed.
- lock_outside on plain helen_v01 (lead, after 072's a0cf27a): **gone with 6975190** (v0.3 twist fix: 0.208, under 0.30; the
  follow-up below was traced and fixed). Was: KNOWN re-recorded at <= 0.405 for that scene (back_04;
  back_20 0.383), limit 0.30 unchanged; accept's stack scene still reads 0.319 under the 0.331 KNOWN. Cause: the oval
  fix (82c1b58) took back_04's far-side skin (45 of 121 points, 14.8-15.8 cm from its root, its mesh 13.8-15 cm
  away), whose strands lay inside the section and diluted the share; the strands outside at tenth 8 fell
  (257 -> 226), the lock's strands halved (1,087 -> 558). Follow-up (v0.3.1): why back_04 / back_20's own strands
  leave the section at tenths 7-8, already so before note 49 with the same counts.

### W4 independent check (2026-12-06, session W4 on branch `claude/grooming-v03-w4-check-3c3940`, head cc4d80d; sandbox `tests/t122_w4/`)

Built nothing, changed no code. Helen = `work/helen_v01.hiplc` (t119's copy), frame 0, Houdini 22.0.466. The machine was NOT idle: the user's own Houdini
(`lash_edge_loop`), a Blender and other sessions' processes ran throughout; W3's own head (985358f) re-run beside this one gives
the control (below). One GUI run was aborted twice by the real-input safety rule because another window took the foreground
(a Fusion / Houdini of someone else): retried, never forced.

**3. Regressions**
- pytest, full, serial: **1920 passed, 12 skipped** (59.8 s). PASS.
- `accept_v03.py --eq-base n49_base_6a3ce12` (`out_accept/`): **171 checks, 164 PASS, 6 KNOWN, 0 FAIL**, i8 not here (GUI). KNOWN, each against its recorded cause:
  `i5` lock_outside_worst 0.319 (limit 0.30, held to <= 0.331; cause recorded: the oval fix took back_04 / back_20's far-side skin, share diluted; but why their own
  strands leave the section at tenths 7-8 is still untraced, v0.3.1 follow-up); `i3 ramp_share_0_until_half` (B2's measure reads by index, ramp acts by arc: reported
  not graded); `i3 options_repeat_their_bytes` + `option_cases_vs_eq_base`, only `curl_phase_random_1` (1 ulp VEX run-to-run, B2 round 5); `i4_recook_kink_move_below_tilt`
  0.349 s (limit 0.3, band 0.55; a lower-in-stack edit regrows a curled lock, "known limit of v0.3"); `i6_shot_sh025_curl_kink` +0.1025 cm (limit 0.1, band 0.082-0.122,
  hair_back_13 / 14). All have a cause; none is a FAIL by the "no cause" rule. i1 byte-equal x 11 PASS (to the 6a3ce12 snapshot, re-referenced by the lead).
- `accept_w2c_scalp.py` on `helen_v01`: **25 / 25 PASS** (Overlap scene not rerun).
- Old scenes open and cook, 0 errors, 0 warnings (`out/old_*.json`): helen_v01, helen_edited, sh020_t79, sh025_t79, t13_sh020, t97_p1_edited, t98_p1_edited,
  t98_q1_edited, t98_h1_counts: 61-62 locks, schema 9, 3.28-3.44 M points; first cook 6.6-15.3 s. PASS. (They hold splits from before note 49, so points differ from v0.2b by design.)
- grooming-check (`qc_metrics.py --fresh --no-effects`, helen_v01 re-split by the head, `out/qc_head/`): 28 of 33 pass. FAIL root_clumped 0.571 (limit 0.05), root_spacing_low 0.289,
  lock_outside_worst 0.405 (KNOWN, traced by 072), skin_thin_share 0.158 (limit 0.05), lock_skin_thin_worst 0.287 (0.2). The five new mesh_fill checks pass (inside 0.508, fill
  within limits); maxseg and tip_end_wide, failing on the lead, pass. The root / skin_thin fails are the lead's own on this old scene (W2B block) with no cause recorded
  beyond "old scene"; the clean accept scene (i5) fails only lock_outside. Reported, not graded as FAIL.

**2. P10 speed** (`bench/w4.json`, 5 repeats, min / median / max; Houdini default 32 threads). Control on the same machine, W3's head 985358f (`bench/w3head.json`).

| P10 target | head cc4d80d | W3 head, same run | verdict |
|---|---|---|---|
| cold <= 3 s | 1.74 / 1.86 / 1.87 s (first cook after open 5.73 s) | 1.82 / 1.86 / 1.94 (5.61) | pass (second cold); first-after-open FAIL as W3 recorded |
| ten locks <= 0.5 s | write+display 0.45 s (0.42-0.47); with output 1 read 0.74 | 0.48 | pass at display |
| effect add <= 1.5 s | 0.24 s (+0.31 out 1) | 0.25 | pass |
| effect edit <= 0.8 s | 0.25 s (+0.31) | 0.27 | pass |
| one lock incl. panel <= 0.3 s | headless release 0.52 / 0.58 / 0.60 s (profile runs 0.49-0.54) | 0.39 / 0.41 / 0.44 | **FAIL**; head is ~40 % over W3's head under the same load; not shown on an idle machine |
| Update regions / local update <= 0.5 s | local `write_data` 0.64-0.79 s (10 edits, 45-666 points, `bench/n30.json`); full Update regions 1.58 / 1.70 / 1.78 s | full 1.22 / 1.30 / 1.32 | **FAIL** here (072 recorded 0.50-0.55 idle; machine factor ~1.3-1.4 makes that consistent, not proven) |

Release profile (`bench/release_prof.txt`): of 0.67 s profiled, the display cook is 0.47 s, `controller.refresh` 0.17 (`lock_infos` 0.04-0.07 s, equal on W3's head). Equal-load deltas
vs W3's head: one-lock display cook +12 %, `write_data` 0.012 vs 0.007 s, full Update regions +31 % (note 49's split). Not measured on an idle machine: none of these.

**4. GUI pass** (real input, secondary monitor DELL U2720Q, own pref dir, gui.lock held and removed, own PIDs killed; script `w4_gui.py`, runs `gui/ui1_b`, `ui1_e`, `ui15_a`; UI 1.0 and 1.5; pictures are
viewport flipbooks / GL grabs / widget grabs under `gui/*/shots/`):
- note 63, top bar without a path: PASS at 1.0 and 1.5 (label empty, no `/obj` or node name in any bar text; the path is the tooltip and window title).
- note 26, HUD KeyError 'locks': PASS at 1.0 and 1.5 (edit, U / T / R / E, Esc, L, B, Esc: 0 `KeyError` in stderr, 0 state errors).
- note 7, live Section drag: PASS at 1.0 and 1.5. Mesh view: tilt -26.5 deg mid-drag, 0 new undo steps, one on release (-40); hair view: 0 until release; with "Live hair while dragging" (set through `pk.update`, not a click): -23.5 mid-drag, one undo step.
- note 8, tilt follows the view: near side of the section moves with the drag in both camera positions (+13 / +14 px for a right drag at 1.0, +19.5 at 1.5): PASS. "Tilt sign flips between opposite views": **not established** (check shows -40 in both; the second camera was
  turned 180 deg in script but the picture does not prove it is opposite, the lock is curved): not tested.
- Depth words: the panel's lock rows read "Lock depth", "Lock depth x", "Lock depth min"; tooltips keep "Not Hair Generate's strand Thickness"; the Section HUD reads "Depth x: hold Ctrl+Shift". PASS for the panel and HUD seen.
- Influence, Max reach and Influence mode rows exist on a lock (PASS, both scales, `w02_props_texts.json`). Influence mode is a 0-1 slider (builder's "for now"), a tooltip explains 0 / 1: UX nit.
- Observed, not proven a defect: after real L then B presses over the viewport the viewer state was `select` then `sopview`, not Draw lock / Paint (P5's hotkeys). Sent to 072.
- **Not tested**: Influence layers added and painted in the viewer state, Overlap set and its owners in the panel, Paint view on entering (note 34, 35), eyes (40, 43), Rest | Anim (52), menu bar and menus as Houdini draws them, operation toolbar and radial menu (1, 2, 16, 29), Display overlays (56), F1 help page (59), HUD key column (15), effect-list grey (5), flicker (10), a real drag from Add drawer. Their only evidence is the builders' offscreen grabs and pytest.

**1. Notes 1-63** (what v0.3 claims done):
- PASS with evidence from this check: 7, 8 (partly, above), 26, 63; 49, 28, 30 (pytest 1920 + accept i1 / i9 + local update equal to full split recorded by 072, timing above not met under load); 33, 36, 37 (`accept_w2c_scalp` 25/25, pytest); 59 (`test_grooming_parm_help.py` in the 1920); 22 and 20 (speed, partly: table above); 57 / 58 / 60 measured and the five mesh_fill checks pass; 50 (Depth words seen in the GUI, migration by pytest).
- Not tested here (GUI or visual, builder evidence only): 1-6, 9, 10, 11, 13-17, 21, 23-25, 34, 35, 40, 43, 52, 54 (first part), 56, display D (17: not looked at).
- Not claimed done in v0.3 (so not graded): 12, 27, 38, 39, 41, 42, 44-48, 51(b), 53, 54 (output), 55, 61, 62, and fixes of 57 / 60 (declined in W2B part 1), 19 (P6: not B), 31 (dropped), 32 / 18 (settled by 49).

**Defects / findings** (sent to 072): 1. one-lock panel release 0.52-0.60 s vs 0.3 and ~40 % over W3's head on the same load; 2. Update regions full 1.7 s, local 0.64-0.79 s vs 0.5 under load; 3. first cook after open 5.7 s (known); 4. P5 hotkeys L / B did not start their tools after real presses (verify); 5. helen_v01's re-split reads 5 grooming-check fails with no cause for root_clumped / spacing / skin_thin; 6. this plan file is CRLF (the rule says LF except controller.py, ui.py, test_grooming_controller.py): left as is, a block appended in CRLF.

### W4 findings answered by 072 (2026-12-06, branch `claude/grooming-v03-w4-fixes` from fb93776, the commit after fb93776; sandbox `tests/t119_w2b/`)

- **Item 1, one-lock edit through the panel: cause found and fixed.**
  - Cause: P7 D's outlines (5105b23, W2B part 1, not note 49). While a lock is in focus, `outline_in_use` reads
    `made_outline_pack`, and every `groom_data` write dirtied SPINES and fx_stack. So each release recooked every
    lock's made mesh (made_mesh/attribvop1 38 ms), `made_outline_pack` (12 ms) and `made_outline_lines` (4 ms), also
    for a frizz edit, which changes no mesh.
  - Fix: a Python SOP `made_outline_keep` (inputs SPINES, fx_stack) sits between the pack and the switch. It keys
    the outline on what the made mesh and its colour read: every quoted attribute name in VEX_DRAWN_CARDS +
    VEX_OUTLINE_COLOR, each also with the group keys' "g" prefix, and their `ch*("../")` parms (`build_hda.outline_reads`,
    read from the code, so no second list to keep in step), the spines' topology and a tag of the code.
    `made_outline_pack` is read (and cooked) only for a key not kept; 8 keys a node are kept, so an undo takes one
    back. The pack is not an input because a Python SOP cooks every input first (hython, measured). Key cost 3.6 ms.
  - Measured: alternating hython rounds on helen_v01 fresh, hair_back_05 frizz through the headless controller
    (`set_value`, panel focus), 5 edits a round, the first dropped, medians. The user's Houdini GUI was open; no other
    hython. Probe `probe_w4/panel.py`, outputs `out/w4n/`, `out/w4fix/t/`:
    - 985358f (W3 head) 0.316 s, cc4d80d 0.390 s (4 rounds each).
    - 985358f 0.319 s, this branch 0.337 s (3 rounds each).
    - What is left over W3, +18 ms: the lock's own loop (`loop_compile_end` 140 -> 162 ms). hair_back_05 has 3,551
      -> 3,639 strands on note 49's re-split (+2.5 %), so the strand count does not explain all of it. Not traced.
  - Headless display cook without the panel (no focus): 0.226 -> 0.247 s, cc4d80d against 985358f.
  - P10's 0.3 s is not met by W3's head either on this machine with the GUI open.
  - Checks: hython `tests/houdini/grooming/accept_outline_keep.py <suite> <scene> <out>`, 5/5 (`out/w4fix/k/`):
    - k1: a frizz edit cooks no MADE_MESH, and the outlines equal a fresh pack.
    - k2: a width edit cooks it and changes that lock's outline only, equal to a fresh pack.
    - k3: Ctrl + Z of it gives the kept outline back without a cook.
    - k4: with nothing in focus the keep is not cooked.
  - pytest `tests/test_grooming_outline_keep.py`: the key holds every attribute the made mesh reads, and none of
    frizz / clump / density / fx_key.
- **Item 2, Update regions:** not changed. It is note 49's split as recorded (local 0.50-0.55 s idle). Not re-measured:
  the machine was not idle.
- **Item 3, L / B (P5), from the code (headless, no GUI):** the keys are default bindings of the points state's
  hotkey context (`h.pane.gview.state.sop.<state>`, `grooming_points_state` template: `tool_draw` / `tool_paint`
  menu items, `onMenuAction` -> `grooming_workspace.toolbar("set_tool")`).
  - They exist only while that state is current, that is during Edit points or Draw lock. In Houdini's Select
    (`select` / `sopview`) and in Paint's own state (which binds only F) L and B are Houdini's keys or nothing.
    W4's sequence pressed B in `sopview`, after Esc, where nothing of ours can see it.
  - From Edit points, L runs `set_tool("draw")`: `_end_shape_tool` -> `exit_tool` -> `_leave_viewer` sets the viewer
    to `select`, then `enter_draw` -> `_enter` calls `enterCurrentNodeState`, both inside the state's own menu
    callback. W4 read `select` right after the press: either Houdini did not re-enter the state from inside that
    callback, or it re-entered after the read. Only a GUI run can tell which.
  - P5 ("L = Draw lock, B = Paint") does not say whether the keys must work outside the tool. As built they do not.
    Making them work from Select needs a hotkey outside the state (a shelf tool with a default viewer key), the
    lead's or the user's call.
  - Not tested: any real key press (GUI).
- **Item 4, grooming-check on helen_v01 re-split:** root_clumped, root_spacing_low and skin_thin_share already
  failed before note 49 (dab1173: 0.628, 0.225, 0.187; head 0.571, 0.289, 0.158; recorded failing in the W2 phase B
  blocks above).
  - lock_skin_thin_worst 0.226 (bang_02) -> 0.287 (back_18) traced, no fix. back_18's thin skin did not change:
    judged area 4.39 cm2 both, thin 1.59 -> 1.68 cm2.
  - The oval fix took 63 prims (3.93 cm2) of its skin 13.5-13.7 cm from the rest of its skin, all under floating
    mesh, now base_21 (3.27) / base_19 (0.92). Owned skin went 9.78 -> 5.85 cm2.
  - qc's per-lock share divides the thin area by ALL the lock's skin, also the skin under floating mesh it leaves
    out of the judging (`skin_thin_numbers`, `per`), while skin_thin_share divides by the judged skin only. So
    losing skin that was never judged raised it (0.163 -> 0.287). On the judged skin alone it reads 0.363 -> 0.382,
    over 0.20 both before and after.
  - This is the back_04 dilution again, in the metric this time. Not in the split, so not fixed here. Follow-up for
    v0.3.1, the lead's call: divide `per` by the judged skin, as skin_thin_share does. That re-records
    lock_skin_thin_worst on every scene; on helen_v01 it would read 0.382 and still fail. The thin skin itself
    (median ratio 0 on it) predates note 49.
  - Data: `probe_w4/b18_dump.py`, `out/w4fix/b18_{head,dab}/`.
- **Item 5, first cook 5.7 s:** known from W3, not touched.
- accept_v03 `--eq-base` (n49_base_6a3ce12) on this branch (`out_accept6/`): 171 checks, 165 PASS, 5 KNOWN (the same as W4's run on cc4d80d: i5 v0.2b checks, i3 ramp share, i3 option bytes, i4 kink below tilt, i6 sh025 curl + kink), 0 FAIL; option_cases_vs_eq_base passes. pytest 1923 passed, 12 skipped (`-n auto`).
- Not tested: the panel GUI with the keep (viewer drawing of the kept outlines), real L / B presses.

### P5 L / B from Select too (072, 2026-12-06, branch `claude/grooming-v03-lb-hotkeys` from 39131c5; sandbox `tests/t119_w2b/`)

- **Decision (the user, 2026-12-06, "Ok tiếp" to "Yes, add a hotkey", through the lead):** L starts Draw lock and B
  starts Paint also from Houdini's Select / sopview, while a MONO Grooming node is selected or displayed in the Scene
  Viewer's network; bound with Houdini's own hotkeys, shipped with the suite, no change to the user's prefs, no L / B
  taken from other contexts.
- **Built:**
  - `config/Hotkeys/HotkeyActions.json` + `HotkeyDefaultBindings.json` at the suite root (package hpath; the installer
    already ships `config\*`). They declare `h.pane.gview.tool:monofx_grooming_draw_lock` (L) and
    `...:monofx_grooming_paint` (B) in the Scene Viewer's context only. Houdini merges them with SideFX's defaults
    (F3 still changes the pick style, h6). A user's own binding wins over a default. A key bound deeper still wins
    there: the Edit SOP's L slide / B brush, the view state's B, the points state's own L / B (`tool_draw` /
    `tool_paint`; so in Draw lock a second L stays on Draw lock).
  - Two shelf tools in `toolbar/MonoFX.shelf`, not on the shelf tab, in the viewer's SOP Tab menu (MONO Grooming
    submenu), each calling `grooming_workspace.hotkey("draw" | "paint")`.
  - `hotkey()`: the selected MONO Grooming node in the viewer's network, else the displayed one. It moves the open
    panel to that node, or makes a controller without a panel (`StatusView`, messages to the status line), then
    runs the radial menu's entry (`workspace.run`). No node in a SOP network: the status line says how to use the
    keys; outside a SOP network nothing. Never raises.
  - B needs a paint layer selected in the panel, as the radial menu's Paint does; without one it says so on the
    status line and changes nothing.
- **Found:** a key assigned at runtime with `hou.hotkeys.addAssignment` to a shelf tool's `h.pane.gview.tool:` command
  is listed and reported as a conflict, but pressing it never runs the tool. The same happened for SideFX's
  sop_box on J (GUI runs lb1-lb11). Only the shipped default bindings fire (lb12). So nothing is assigned at runtime
  and nothing is saved.
- **Checks:**
  - pytest `tests/test_grooming_hotkeys.py` (9): bindings in h.pane.gview only with keys L / B, each action
    declared, the installer ships config, the shelf tools are off the tab and in the viewer's SOP context, and
    hotkey()'s no-node and failure paths. Full pytest 1932 passed, 12 skipped.
  - GUI, real key presses (SendInput) on the secondary monitor with gui.lock, own pref dir, helen_v01 read-only,
    `tests/houdini/grooming/accept_lb_hotkeys_gui.py`, run lb14: 7/7.
    - h0: bound from the suite, no keymap overrides file written.
    - h1: L from Select draws.
    - h2: B without a paint layer says why.
    - h3: the panel with a paint layer selected, B -> Paint, B again -> off.
    - h4: L with the node only displayed.
    - h5: another SOP network, no change and the hint.
    - h6: F3 still works.
- **Not tested:** the Edit SOP's own L / B and the view state's B with these bindings present (they are deeper
  contexts, so by Houdini's rule they win, not pressed); a user keymap that binds L / B in the Scene Viewer itself;
  UI scale 150; Houdini versions other than 22.0.466.

### Influence mode as a menu (072, 2026-12-06, branch `claude/grooming-v03-influence-menu` from 859792b)

- **Decision (the user, 2026-12-06, "Ok", through the lead):** Influence mode is a Compete / Overlap menu, not a 0-1
  slider, on a lock, a group and All locks. Old scenes read the same.
- **Built:**
  - `controller.SETTING_CHOICES` (`influence_mode`: 0 Compete, 1 Overlap) with `choice_index`. A stored value reads
    as the nearest item, a tie as the later one, so 0.5 and up is Overlap, the same rule as the split
    (`grooming_adapter`, `influence_mode >= 0.5`). A scene saved with the slider (0.3, 0.7) shows and splits as before.
    A pick writes 0 or 1, one undo step.
  - `ui._SettingRow` draws a menu (`_Combo`) in place of slider + field for a setting with choices. It is bold when
    set at that level and grey when inherited, Reset is still the right-click menu, and the "N set own" note stays.
  - Several locks show "mixed" (grey) only when they read as different items: 0.7 and 1 are both Overlap. Picking an
    item sets them all and removes "mixed".
  - Messages say the word: "Influence mode = Overlap on ...", a move to another group ("Compete → Overlap"), and a
    missing lock's kept settings. A side effect: the move message now shows Twist + in degrees, as the panel does
    (it showed radians).
  - The data, the HDA and the split are unchanged. No reference changes.
- **Checks:**
  - pytest 1935 passed, 12 skipped. New: old values read as the split reads them; the menu on a lock, a group and
    All locks (one write, stored 1, then Reset offered); an old 0.7 shows Overlap; 0.7 with 1 is not mixed;
    "mixed", then a pick writes 0 to both.
  - `test_compact_rows_follow_the_selection_shown` now measures the last row that has a slider.
  - Offscreen grabs (`.claude/skills/dcc-panel-design/scripts/grab_offscreen.py`, factory
    `tests/t119_w2b/panel_mode/mode_factory.py`, Helen-sized fake data): lock (Overlap set here), group (Compete
    inherited, "↓1"), mixed, All locks; 400 / 760 / 1100 px at scale 1 and 1.5, plus 400 px at 1900 px tall to see
    the row. Output in `panel_mode/out/`.
    - 0 overflow.
    - One small hit target in every grab: the filter field's clear icon (`QLineEditIconButton` 22 x 18), not this
      change.
- **Seen, not changed:** at 400 px the compact setting label is 1-2 px short of "Influence mode", and at 400 px,
  scale 1.5, of "Lock depth min". This was already so with the slider.
- **Not tested:** the menu in GUI Houdini (only offscreen, and with fake data).

### back_04 / back_20 leave their Section at tenths 7-8: traced (072, 2026-12-06, branch `claude/grooming-v03-influence-menu`; sandbox `tests/t119_w2b/probe_b0420/`)

The v0.3.1 KNOWN (gone: fixed in v0.3 by 6975190, block "back_04 / back_20 twist fixed"), lock_outside on plain
helen_v01: 0.405 (hair_back_04) and 0.383 (hair_back_20). Headless, the
scene re-split by the head (`out/b04/helen_v01_head.hiplc`), this branch's HDA. No code changed.

- **What "outside" is here:** all of it is along the mesh's thin axis, none along the wide one (`outside.py`).
  - At tenth 7 the hair is 5.65 x 5.44 cm across (p1-p99) against the mesh's 8.81 x 3.21. At tenth 8 it is
    8.3 x 3.58 against 12.0 x 1.7.
  - The hair's ribbon is turned 52.7 deg (tenth 7) and 19.1 deg (tenth 8) from the mesh's. So its width lands on the
    mesh's thickness.
  - hair_back_05 (fine) is turned 0.5-8 deg in every tenth.
  - The probe reproduces qc to the digit (0.313 / 0.405).
- **Why it is turned:** the lock's frame (`lock_axis` on SPINES) is not the mesh's there, and the hair follows the frame.
  - In one transported frame, spine point by spine point (`frame.py`): the raw band axis (`spine_resample`, before
    `spine_smooth`) matches the mesh's own cross-section within 1-3 deg everywhere, also through the turn.
  - The mesh itself really twists about 110 deg over four spine points at u 0.69-0.76 (back_04 j32-36: -35, -50,
    -112, -142, -147 deg). It is flat on both sides (anisotropy 0.89-0.99). Round only at j33-34 (0.71, 0.47), where it
    turns. The bands are not slanted (`bands.py`: each spans 0.02-0.04 of the spine).
  - `spine_smooth` (VEX_SPINE_SMOOTH, 18 passes, so 72 of [1 2 1] on the doubled angle, about +-6 spine points,
    ~11 cm) spreads that turn over about 20 spine points. The final axis runs ahead of the mesh by 8 -> 32 deg over j24-32
    and lags it by 50 -> 0 deg over j35-45 (u 0.74-0.94): tenths 6-8.
  - back_20 is back_04's mirror (the same numbers with the sign flipped). back_05 has no sharp turn: final within
    6.6 deg of the mesh.
- **Shown by a test, not a fix:** only `spine_smooth` lowered (`PROBE_PARMS`, `smooth_*.json`):

  | `spine_smooth` | back_04 | back_20 |
  |---|---|---|
  | 18 (default) | 0.405 | 0.383 |
  | 8 | 0.261 | 0.306 |
  | 4 | 0.171 | 0.180 |

  - At 4, the worst lock on Helen is 0.180, under the 0.30 limit.
  - Not a fix: the same parm blurs the spine's centroids, which it exists for (band centroids and frames jumped
    from band to band, "median corner 34 deg every 2.8 cm"). The angle blur exists for round sections, where a band's
    axis is random (Helen's crown caps turned 40-145 deg between neighbours).
  - Kink / zigzag at 8 and 4 were not measured.
- **Proposed fix (v0.3.1, the lead's call; not in the strands / split code, so not done here):** blur the axis angle
  by how flat the band is, not evenly.
  - `spine_build` writes each band's anisotropy (it computes it already for `round_section`) as a spine point
    attribute.
  - `spine_smooth` blurs the doubled angle with weights from it: a round band (anisotropy under ~0.6) takes its
    neighbours' angle; a flat band keeps its own, blurred only lightly (a few passes against band noise).
  - The centroid blur stays as it is.
  - It changes the frame of every lock whose mesh twists. So every Helen reference that reads the frame moves (lock
    shape, kink, outside, fill), and it needs a full accept_v03 and grooming-check re-record with the cause.
  - Expected on back_04 / back_20: about the `spine_smooth` 4 numbers or lower, since their turn is flat on both sides.
- Data: `probe_b0420/outside.py`, `twist.py`, `bands.py`, `frame.py`; outputs `base.json`, `twist.json`,
  `bands.json`, `frame.json`, `smooth_{18,8,4}.json`.
- Not tested: the proposed fix itself; any scene but helen_v01.
### W4 P10 idle re-measure (2026-12-06, 16:35-16:46)

Head 859792b (`claude/grooming-v03-lead`, git archive, no code changed) against W3's head 985358f as the control. Scene
`helen_v01.hiplc` (Helen fresh, 61 locks, frame 0, display hair), `w4_bench.py` 5 repeats per round; the local update is
`n30_phase.py` on `helen_v01_n30.hiplc` (10 edits per round). 4 rounds, order flipped each round (W3, lead / lead, W3 ...),
Houdini 22.0.466 hython with default threads. Files: `E:/01 Dev/sandbox/claude/grooming/tests/t122_w4/idle/`
(`log.txt` = CPU check before and after every run, `r<N>_<w3|lead>_*.json`).

**Idle**: no hython of anyone else was running before any run; the only Houdini was the user's own (pid 9268), not cooking.
Machine load over 8 s before each run: 46-272 % of 3200 % (32 cores), i.e. 1.4-8.5 %. What was running: one busy core now and
then (Fusion, or a python of another session, 90-130 %), Unreal editor 5-15 %, a few % of Monos / asus_framework /
claude. Not perfectly idle but no contention for Houdini's threads. One caveat: round 4 (W3) has a foreign hython at 258 %
in its post-run check (16:45:27, after the bench; it may have started during the run). Its numbers are inside the other
rounds' range (panel release 0.250 s, full update 0.747 s), so it is kept.

Min / median / max over all samples (20 per row: 4 rounds x 5 repeats), seconds:

| Measure (target) | W3 985358f | Lead 859792b | Verdict (lead) |
|---|---|---|---|
| One lock, panel release (<= 0.3) | 0.241 / 0.248 / 0.276 | 0.267 / 0.280 / 0.300 | PASS, max exactly 0.300, 0.03 s over W3 |
| Update regions local, `update_regions` (<= 0.5), 40 edits | not run: W3 has no local update (`grooming_scalp` missing) | 0.436 / 0.473 / 0.572 | PASS at the median; 1 of 40 over 0.5 (0.572, round 4) |
| Update regions local, `write_data` incl. its parm write | - | 0.443 / 0.480 / 0.578 | 5 of 40 over 0.5 (all at 0.50-0.58) |
| Update regions full (no target) | 0.718 / 0.756 / 0.801 | 0.824 / 0.877 / 0.984 | lead ~16 % slower than W3 |
| Cold open, first cook | 3.607 / 3.740 / 4.404 | 3.962 / 4.144 / 4.607 | over 3 s (4 samples each) |
| Cold, repeat | 1.149 / 1.260 / 1.328 | 1.117 / 1.230 / 1.293 | PASS |
| Ten locks, display (<= 0.5) | 0.317 / 0.346 / 0.388 | 0.286 / 0.305 / 0.321 | PASS |
| Effect add, display (<= 1.5) | 0.160 / 0.183 / 0.615 | 0.151 / 0.164 / 0.472 | PASS (first call of a round is the max) |
| Effect edit, display (<= 0.8) | 0.163 / 0.182 / 0.226 | 0.154 / 0.160 / 0.196 | PASS |
| One lock, display only | 0.172 / 0.185 / 0.251 | 0.194 / 0.212 / 0.259 | n.a. |

Reading: the two misses of the first pass were load. On an idle machine the one-lock panel release is 0.28 s (median) and
the local update 0.47 s (median), both inside the targets, but with little room: 0.300 s is the target to the digit, and
about one local update in eight is over 0.5 s. The first cook after opening a scene is 4.1 s here against W3's 3.7 s
(the earlier 5.7 s was load); it is still over the 3 s cold target, as W3 already recorded. The lead's one-lock path costs
about 0.03 s more than W3's and the full Update regions about 0.12 s more. Not tested here: the GUI path (real panel,
viewer redraw), where the panel adds Qt time to the release; these are headless controller calls.

### back_04 / back_20 twist fixed: the frame's angle blurred by how flat each band is (072, 2026-12-06, branch `claude/grooming-v03-twist-flat` from 983a657; sandbox `tests/t119_w2b/`)

The user picked "Sửa luôn" (fix it in v0.3) for the fix proposed in the block "back_04 / back_20 leave their Section"
above.

- **Code** (`build_hda.py`, HDA rebuilt):
  - `spine_build` writes each band's anisotropy as the spine point attribute `lock_flat`. It already computed it for
    `round_section`; the value is written before that check, so a round band records its own low value.
  - `spine_smooth` blurs the doubled angle two ways:
    - a long blur weighted by flatness squared (72 passes of [1 2 1], as before), so a round band takes its flat
      neighbours' angle;
    - a light plain blur (18 passes, a quarter).
  - It then mixes them by `smooth(0.6, 0.85, lock_flat)`: from anisotropy 0.85 a band keeps the light blur alone.
    back_04's turn reads 0.47 / 0.71 at its round bands and 0.89-0.99 on the flat bands around them.
  - A lock without `lock_flat` (a SPINES written before) takes the long blur alone, as before.
  - The centroid blur and the width / thickness blur are unchanged in value. The spines' centres are identical:
    max |dP| 0.0 over 61 locks.
  - Speed: every blur in the node now runs in place, with no array copy a pass.
    - `spine_smooth` cook on helen_v01: base 983a657 3.55 ms, this branch 3.83-3.88 ms (median of 42 cooks each,
      3 rounds alternated; perfMon, `probe_twistfix/spine.py`). That is ~0.3 ms more, not equal; the first version
      cost 4.74 ms.
    - `spine_smooth` does not cook on a one-lock panel edit: frizz, width_mult and edit_tilt edits of hair_back_05 in
      focus cook `spine_edit` / `spine_flip` only (`probe_twistfix/release.py`). So P10's one-lock panel release
      (0.280 s median / 0.300 s max idle) does not see it. It cooks on a split, Update regions and the first cook.
- **Proof on helen_v01:** re-split by each checkout, then grooming-check (`twist_qc.sh`; `out/twist/qc_base`,
  `qc_fix`).

  | measure | 983a657 | this branch | limit |
  |---|---|---|---|
  | hair_back_04 lock_outside (worst tenth) | 0.405 (t8) | 0.176 (t7) | 0.30 |
  | hair_back_20 lock_outside | 0.383 (t8) | 0.208 (t7) | 0.30 |
  | lock_outside_worst (Helen) | 0.405 back_04, FAIL | 0.208 back_20, PASS | 0.30 |
  | back_04 kink_p95 / zigzag_p95 | 10.57 deg / 0.0227 | 11.70 / 0.0227 | |
  | back_20 kink_p95 / zigzag_p95 | 10.57 / 0.0227 | 12.00 / 0.0227 | |
  | back_04 / back_20 tip_center_off | 0.060 / 0.055 | 0.068 / 0.059 | 0.5 |
  | kink_p95_deg (all) | 33.50 | 33.72 | 35 |
  | lock_kink_p95_worst_deg | 45.64 | 45.73 | 50 |

  - **The KNOWN is gone.** lock_outside on plain helen_v01 (KNOWN <= 0.405, v0.3.1) now passes the 0.30 limit
    itself.
  - Centre wobble: none. The spine centre is the same to the bit, so its second difference is too (back_04 0.00231).
  - The frame turns faster where the mesh does: back_04's largest axis step between spine points goes from 8.3 to
    19.3 deg (back_20 8.3 -> 19.7). The mesh turns ~110 deg over four points there, so this is the frame following it.
    The hair's kink on those locks rises 1.1-1.4 deg, zigzag not at all.
  - Every other lock's frame moved less: 26 of 61 locks by over 5 deg somewhere, median 4.2 deg. The largest are
    back_04 / back_20 / base_11 (~21 deg), then back_13 12, back_01 12, base_09 10.
- **References that moved (grooming-check on helen_v01's re-split), all inside their limits but one KNOWN gone:**
  - lock_outside_worst 0.405 -> 0.208 (FAIL -> PASS): the fix.
  - lock_fill_d_high 1.307 -> 1.426 (limit 1.5), hair_bang_17. Its frame moved 5.6 deg; the hair's depth over the
    mesh's grows where the ribbon now follows flat bands' own angles. Not traced further.
  - lock_dmax_p95_worst_cm 2.60 -> 2.23; per lock, base_11's kink 38.0 -> 41.5 (its frame moved 21 deg).
  - Others within 0.02: maxseg, uncovered, width ratios, start share, tip widths, inside, fill_w.
  - The fails before the fix are unchanged in kind: maxseg_p95 2.12 (2.0), root_clumped 0.571 -> 0.555,
    root_spacing_low 0.289 -> 0.307, skin_thin_share 0.158, lock_skin_thin_worst 0.287 -> 0.284.
- accept_v03 `--eq-base` (`n49_base_6a3ce12`) on this branch (`out_accept7/`): 170 checks: 153 PASS, 2 KNOWN, 14 FAIL, i8
  not here (GUI).
  - The 14 FAILs are all byte-equality checks against the n49 snapshot. They are the fix itself, not loosened:
    - the i1 byte-equal scenes (sh020 / sh025 rest and f30, helen fresh / edited / v01 as saved, t97 / t98);
    - the two sh020 publishes, hair and made mesh;
    - `option_cases_vs_eq_base`.
  - The frame changes every lock's hair and made mesh a little, and the made mesh reads `lock_axis`. The counts are
    the same: 95,467 strands, 3,280,793 publish points, 12,200 mesh points.
  - The only code between the snapshot's equal run (W4 on cc4d80d, `out_accept6/` on fb93776: 0 FAIL) and this
    branch is this diff to spine_build / spine_smooth.
  - The n49 eq-base snapshot has to be taken again on this code when it merges; that is the lead's call, not done here.
  - KNOWN that are gone:
    - `i5_base_groom_v02b_checks`: lock_outside 0.319 on accept's stack scene, KNOWN <= 0.331. It now passes, with no
      v0.2b check failing.
    - `i4_recook_kink_move_below_tilt`: display 0.280 s against 0.3 (0.309 before). That is load, not this fix:
      spine_smooth does not cook there.
    - `i3_options_repeat_their_bytes`: it passed this run. It is known to flip from run to run (untraced), so this
      proves nothing.
  - KNOWN that stay, with the same causes: `i3_option_ramp_share_0_until_half`, and `i6_shot_sh025_curl_kink`
    (frame p95 0.8357 -> 0.8345 cm).
  - i6 sh025 base frame p95 0.5388 -> 0.5360 cm. Every other check is within its earlier spread; the full diff is in
    `out_accept7/accept.json` against `out_accept6/`.
- pytest 1935 passed, 12 skipped.
- Not tested: the GUI (a viewer drawing of the frames); scenes other than helen_v01 and accept_v03's set; the bang_17
  fill_d rise per tenth.

### Eq-base snapshot re-taken on 6975190 (072, 2026-12-06, the lead's ask; sandbox `tests/t119_w2b/`)

- **New snapshot:** `tests/t119_w2b/twist_base_6975190` (`git archive 6975190`; same file list as the old one plus
  `config/Hotkeys`, same HDA bytes as the commit). **Old snapshot:** `tests/t119_w2b/n49_base_6a3ce12` (note 49's
  merge-ready head), kept.
  - Cause of the change: spine_smooth weighted by band flatness (6975190) moves the frames of twisting locks. So the
    i1 bytes, the sh020 publishes and the option cases change, while strand and point counts stay the same (95,467
    strands, 3,280,793 publish points, 12,200 mesh points).
- **KNOWNs removed:**
  - v0.3.1 lock_outside on helen_v01 (back_04 0.405): now 0.208.
  - i5's lock_outside (0.319 under `KNOWN_LOCK_OUTSIDE` 0.331): `KNOWN_LOCK_OUTSIDE` is taken out of `accept_v03.py`,
    and i5 is now plain pass / fail.
  - i4 `kink_move_below_tilt` stays KNOWN (0.55 s band). It passed in out_accept7 because of machine load, not the fix.
- **accept_v03 `--eq-base twist_base_6975190` on 6975190 + this commit's test change (`out_accept8/`):** 170 checks:
  164 PASS, 2 KNOWN, 3 FAIL. i8 not here (GUI).
  - KNOWN: i3 ramp_share, i6 sh025 curl + kink (+0.102). i5 now PASSes as a plain check.
  - **The 3 FAILs are new: run-to-run output on locks 1 and 59.** `i1_byte_equal_sh025_f30` and the two sh020
    publishes (hair and made mesh).
    - In each, the snapshot's single run differs from this checkout on locks 1 and 59 only.
    - Re-run by hand (`out_accept8/rerun/`, single-threaded, the same scene):
      - sh025 f30: snapshot 2 / 2 and this checkout 2 / 2 give the same SHA-1.
      - sh020: the snapshot gives 2fd56e8f in 4 of 5 runs and 21b2a728 in 1. The odd run differs on locks 1 and 59,
        and its publish is exactly out_accept8's failing base (876c0396 / 02a61681).
      - The pre-fix code (983a657) gave 6a412230 in 4 of 4 runs.
    - Reading, not proven: the old 72-pass blur hid an ulp-level difference upstream of the frame. A flat band now
      keeps its own angle, so it can show. The Helen scenes pass because their check compares against 10 base runs.
      The shots and the publish compare against one.
    - Not traced: which node varies, and why only locks 1 / 59. Not a KNOWN yet (the lead's call). It is a determinism
      regression of 6975190 until traced.

### Run-to-run difference of 6975190: bisected to spine_smooth, not fixed (072, 2026-12-06 18:37, stopped at the lead's 18:45 limit)

- Probe `tests/t119_w2b/probe_det/nodes.py`: sh020_t79, 6975190's HDA installed, single-threaded. It hashes every
  inner SOP's point, prim and detail attributes.
- 7 runs: the first node whose hash differs is `spine_smooth`, in 1 run of 7. Its input `spine_resample` and every
  node before it are equal in all 7. So the node itself gives a different output from the same input. 170 nodes
  after it follow, down to `fx_curl` and the hair on locks 1 / 59.
- An earlier probe that hashed point attributes only, without installing the HDA, saw only `fx_curl` vary. That
  reading was wrong, and is superseded by this one.
- Why it shows only now: `spine_smooth` changed in 6975190. It got the flatness weights, and its blurs run in place,
  with no array copy a pass. 983a657 gave the same sh020 hash in 4 of 4 runs.
- In this session's earlier timing runs, the in-place version and the array-copy version of the fix differed by up to
  1.2e-7 in `lock_axis`. That is likely the same variance, then read as float noise.
- Not traced: which line, whether it is the in-place loops or the weighting, and why only locks 1 / 59 change
  downstream. Not fixed. Next step:
  - Go back to the array-copy loops (the first version, 4.74 ms) and compare against the in-place one.
  - Repeat >= 10 runs of each, with `probe_det/nodes.py` read at `spine_smooth` only, which is cheap.
  - Then check that sh020 publishes 10 / 10 and sh025 f30 5 / 5 give the same hash, and re-take the eq-base.

### Run-to-run difference of 6975190: traced and fixed, VEX sin() (072, 2026-12-06, d6a4948; sandbox `tests/t119_w2b/probe_det/`)

- **Where:** the line in `spine_smooth` that rebuilds the frame,
  `normalize(R[i] * cos(h) + cross(T[i], R[i]) * sin(h))`.
  - Measured with an instrumented copy of the HDA (`probe_det/dbg_suite`, `full.py`): 40 single-threaded full cooks
    of sh020. Every intermediate was the same in all 40 runs: the raw axis, the transported frame, atan2's angle, the
    unwrapped angle, both blurs, the flatness keep and the final angle.
  - `sin(th * 0.5)` alone differed by 1 ulp (5.96e-8) at two spine points (indices 10 and 1472), in 6 of the 40 runs.
    So it is the same argument giving a different result.
  - Before the instrumented copy: 4 of 36 cooks of 6975190 differed in `lock_axis` / `lock_minor` at those points.
    `spine_build` and `spine_resample` were equal in all of them.
  - That ulp is what moved locks 1 / 59's hair and the sh020 publish bytes, then `fx_curl` and 170 nodes downstream.
- **Why it shows only now:** 983a657 has the same cos / sin, and gave the same hash 4 of 4 times. Which arguments
  land on the unstable path is a matter of the values: 6975190 changed the angles, and two of them now do.
  - Not proven for 983a657 beyond those 4 runs.
  - The recorded KNOWN of Curl axis / phase / ramps and Bend random taking "another state run to run" (B2) fits the
    same cause. Curl and Bend use cos / sin as well. Not traced here.
- **Fix (d6a4948):** `det_cossin` in VEX_SPINE_SMOOTH, using + and * only: the quadrant by rint, then Taylor to
  r^12 on |r| <= pi/4. In every run measured, arithmetic was byte-stable and only the transcendental call was not.
  atan2 stays: its output was the same in all 76 runs.
  - lock_axis is within 1.8e-7 of 6975190's.
  - spine_smooth costs 3.91 ms against 6975190's 3.92 (median of 42 cooks each, 3 alternated rounds).
- **Proof:**
  - spine_smooth's hash: 40 / 40 full cooks equal (`probe_det/fix/`).
  - sh020 publish 10 / 10 the same: groom e47c91ac, mesh 283a615f, output 1 0bcc4da6.
  - sh025 f30 5 / 5 the same, 6c362195 (`probe_det/rep/`).
  - back_04 / back_20 lock_outside 0.176 / 0.208, as 6975190 (`out/twist/qc_fix`). Other checks within 1e-4.
  - pytest 1935 passed, 12 skipped.
- **Eq-base re-taken:** `tests/t119_w2b/det_base_d6a4948` (git archive d6a4948, the HDA bytes the same).
  `twist_base_6975190` is kept, and `n49_base_6a3ce12` before it.
- **accept_v03 `--eq-base det_base_d6a4948` (`out_accept9/`):** 171 checks: 168 PASS, 2 KNOWN, **0 FAIL**. i8 not
  here (GUI).
  - KNOWN: `i3_option_ramp_share_0_until_half` (B2's measure), and `i4_recook_kink_move_below_tilt` at 0.359 s, inside
    its 0.55 s band.
  - `i3_options_repeat_their_bytes` and `option_cases_vs_eq_base` pass.
  - `i6_shot_sh025_curl_kink` PASSes at +0.0996 cm against 0.1 (was +0.102). It is just under the limit and has the
    same cause, so it is not counted as gone. Its rest p95 moved 0.7325 -> 0.7342, not traced.

### W4 GUI repro of the user's 19:00 look, L1-L5 (2026-12-06, lead a015496)

Scene: fresh copy of `t119_w2b/work/helen_v01.hiplc`, then Update regions (61 locks, 99,927 strands). Houdini 22.0.466 GUI on the
secondary monitor (DELL U2720Q, UI 1.0), own pref dir, own PID, `gui.lock` taken and removed. Driver `t122_w4/w4_l.py` (made from
`w4_gui.py`): real mouse and keyboard through SendInput on the panel's own widgets (a real click on the tree row, a real drag on
the `_SettingRow` slider closed on the slider's own value, a real pick in the Influence mode menu, a real Enter), so the
path is panel -> `preview_value` ticks -> `set_value` -> `write_data` -> local update -> cook. After every step: strands and points per
lock from GROOM_REST (every lock, whatever the panel shows) and from the display, region prims per lock (`lock_owners`, shared and
exclusive), `node.errors()` / `warnings()` of the HDA and every inner node (polled at every 160 ms of a drag), the level each key
sits at in `groom_data`, the last undo label, a flipbook frame. Runs `lcase/r2` (state off) and `lcase/r4` (Enter first, the viewer
state live all through); `r1` read the display and was wrong (see below), `r3` hung Houdini because of my own QTimer (below).

| Case | Reproduced | First step that goes wrong | Error text |
|---|---|---|---|
| L1 Enter on the node, then a panel edit | NO (6 cycles: 3 in r2, 3 in r4) | - | none: `stderr` 0 `KeyError`, one `PointsTool` instance, the HUD template sent has the `locks` row after Enter, after the pick and after the edit |
| L2 bang_11 Influence 0 / 0.3 / 1 / 2 | YES, no difference | 0.3 | 0.3, 1, 2 and 3 give the same 188 strands (GROOM_REST) and 26 region prims as the default 1; only 0 acts (188 -> 49 strands, 26 -> 3 prims) |
| L3 bang_03 Influence 1 -> 0, 4 rounds of 6 steps | NO for "all hair vanished" or a red badge | 0 (the end of the slider) | no error or warning change in 24 steps; 0.7 / 0.4 / 0.15 change nothing, 0 takes the lock from 2,033 to 93 strands |
| L4 base_20 Max reach 25 -> 1 | the edited lock shrinks (by design); "other locks disappear" NO | 5 cm | other locks grow, none disappears |
| L5 bang_03 Overlap | YES, the lock loses hair | the mode pick itself | bang_03 2,033 -> 1,267 strands (-38 %) |

What the panel wrote: every drag wrote the lock level only (`levels`: `locks {hair_base_20: 9.91}`, groups {}, defaults None;
undo label "Change Selection" last); never a group or All locks. So an inherited value is not what emptied anything.

**L4** (hair_base_20 alone, Max reach 9.9 / 5.2 / 2 / 1): its own hair falls 8,829 -> 6,999 -> 2,692 -> 432 -> 269 strands (region 2,792
-> 416 -> 121 -> 9 prims). The skin it gives up goes to neighbours: at 1 cm hair_bang_14 26 -> 1,551, hair_bang_03 2,033 -> 3,918,
hair_base_08 1,739 -> 4,878, hair_bang_20 3,788 -> 4,761, hair_back_18 820 -> 1,471 (those two from the first step, 10 cm).
No lock other than base_20 loses strands; total strands 99,927 -> 99,926; a full Update regions afterwards changes nothing. Reset
brings every count back to the base. The user's "other locks disappeared" is not what the data does. What the user sees in the
viewport after a pick is different: the panel narrows the strands to the picked lock (`strand_ids`) and draws the others as cages
(r4 `L4_reach_1_flipbook.png`), so the picked lock shrinking to 3 % shows as a near-empty viewport. Not proven that this is
what the user saw. The lock never loses all strands: at 1 cm it keeps its oval (9 prims, 269 strands).

**L5**: bang_03 goes into Overlap and keeps 294 prims (277 before) but all of them shared (exclusive 171 -> 0): Compete runs without
it, its own skin goes to the neighbours (bang_05 103 -> 449, base_20 +261, bang_20 +183), then it is added over the top and every
shared prim carries `owner_w` weights, so the lock's density halves on skin that was its alone. Net: its strands fall by a third while the
neighbours gain. By the plan's text ("a shared point's density is split by effective influence ... the total stays the density")
this is the built behaviour; it is not what "Overlap: it also grows on skin others own" says to an artist. Design question for the user.

**L2 / L3**: with the mesh limit a lock claims open skin only where its own mesh lies over it, and among those the least
d / influence wins (`logic.region_owners`, docstring lines 417-421): around a fringe lock that is one lock, so Influence has no
second candidate and cannot change the owner; at 0 the lock takes only its footprint. The slider has a cliff at its left end:
from 3 down to 0.15 nothing moves, at 0 the lock falls to 4-26 % of its strands (bang_03 93 of 2,033, bang_11 49 of 188). With the
panel's strand narrowing that reads as all the hair gone in the viewport (`L3_r0_0_flipbook.png`), and Ctrl+Z brings it back, as the
user reports. Not reproduced: the red badge, or hair that vanishes without the slider at 0. The poll saw no error text in any step; the
only text on the node is a standing warning that is there as saved, before any edit: `pick_skin_bare/attribute1: Invalid attribute
specification: "no match for *"` (and `attribute1 ... no match for * ^width ^lock_id ...` in the HDA), 1-2 warnings on every cook. If
that warning turns red while a cook is compiling, it could be the flash the user saw; not caught.

**L1**: not reproduced in 6 cycles of: select node, viewer state `select`, mouse over the viewport, real Enter, real pick of
hair_bang_09 in the panel, Influence dragged to 2 (667 steps), reset. State report after every step: one live state, `PointsTool`,
its `_hud_sent` rows start with `locks`. So the template on screen is the one `_hud_sent` records in this path. The user's trace
needs a HUD whose rows have no `locks`: something that replaces the HUD template without going through `_hud_template` (Houdini's
own on Enter in another state, or the panel's focus change). Not traced further; the user's exact order (which state the viewer was in
before Enter, whether the HUD overlay was on) is the missing fact.

Harness notes: r1 counted the display, which the panel narrows to the picked lock, and called every case a lock lost; r3 hung Houdini
(not responding) because a QTimer called `node.errors()` and `allSubChildren()` during a cook: polled from the driver now. That hang
is the harness's, not the product's. Not tested: the Influence layers and group-level Overlap in the panel, Update regions on the
user's own scene (`t123_user_look`, not opened), UI scale 1.5 for these cases, spine_smooth's run-to-run difference (072's task).
Files: `E:/01 Dev/sandbox/claude/grooming/tests/t122_w4/lcase/` (`r2`, `r4`: `rows.json` per step, `accept_gui_log.jsonl`, `shots/`).

### The user's picks after the L1-L5 repro (2026-12-06, 20:xx; lead 044)

Asked with 075's repro numbers (block above); every recommendation taken:
1. **Influence past the mesh limit.** At Influence 1 the mesh limit stays as built (a lock takes open skin only under
   its own mesh). Above 1 the lock may also take skin under a neighbour's mesh, by the same least d / Influence,
   within its Max reach. Below 1 it shrinks as now. This fixes the slider doing nothing from 0.15 to 3 around a
   fringe lock.
2. **Overlap keeps its own footprint at full density.** An Overlap lock keeps the skin it owns in Compete at its
   full density; only skin it adds over neighbours is shared and split by influence. Before: its own skin was
   halved too, so bang_03 went 2,033 -> 1,267 strands.
3. **Max reach floor = the lock's oval.** Max reach never cuts the lock's own root oval; a slider value below the
   oval's radius keeps the oval.
4. **Narrowed view is said.** While the panel narrows the strands to the picked locks, the viewport (HUD) says
   so, with the key to show all.
L1 (HUD KeyError 'locks') stays open: not reproduced in 6 real cycles; needs the user's exact steps.
### Standing warning "pick_skin_bare: no match for *" removed (072, 2026-12-06, the lead's ask after 075's L1-L5 repro)

- Cause: `pick_skin_bare` was an Attribute Delete with Detail `*` on SCALP_FINE, inside the compiled per-lock loop.
  The skin has no detail attributes, and in a compiled block a pattern that matches nothing warns. So every cook
  carried the warning on `loop_compile_end`, as saved: "Invalid attribute specification: no match for *", once a lock.
  A plain cook outside a compiled block does not warn.
- Fix: a detail wrangle (`VEX_DETAIL_BARE`) removes every detail attribute it finds. Having none is no warning.
- Checks:
  - helen_v01 cooks with no warning from it.
  - Byte-equal against `det_base_d6a4948` (single-threaded, `probe_det/bare_eq/`): helen_v01, helen_edited, sh020 rest
    and sh025 f30. Cold cook times are the same within 0.3 s.
  - pytest passes.
- Left: `deform_capture/attribpromote1` warns "Output attribute name not legal." on helen_v01. Not looked at.

### The user's pick: Influence above 1 grows by distance (2026-12-06; lead 044)

072's first build of pick 1 (3ca20be) jumps at 1.05: bang_03 2,033 -> 10,628 strands and bang_19 4,049 -> 1,107, because
above 1 a lock competes evenly under every neighbour's mesh. The user picked a ramp instead: above 1, a lock may
take skin past its own mesh only within a band of (Influence - 1) x 10 cm from the edge of its mesh-limited territory
(1.1 -> 1 cm, 1.5 -> 5 cm, 2 -> 10 cm), scored by the same d / Influence, always within Max reach. Influence <= 1 is
unchanged. The count must grow without a step from 1 upward.
### The user's picks 1-4 built (072, 2026-12-06; branch `claude/grooming-v03-l-picks` from 88de8d7; sandbox `tests/t119_w2b/probe_picks/`)

Commits: eca20e2 pick 1, 4bc005b pick 3, 98a4811 pick 2, b8c3245 pick 4, then this block. Headless numbers are on a copy of
`work_v03/helen_v01.hiplc` through `write_data` (the panel's local update), `probe_picks/sweep.py`. Local == full at every step, no
lock empties, no node errors. 075 re-ran its L2-L5 GUI driver on b8c3245's tree (real panel input, UI 1.0 and 1.5,
`t122_w4/lcase/{n100,n150,off100,off150}`): the same counts, 0 errors, 0 KeyError.

1. **Influence past the mesh limit** (`logic.region_owners`, numpy and reference; `region_candidates` marks the changed lock's group
   above 1). Above effective Influence 1 a lock passes the mesh limit, scored by the same d / Influence, within reach and
   REGION_WEIGHT_OVALS; at 1 and below nothing changes.

   | Influence | 0 | 0.15 | 0.3 | 0.5 | 1 | 1.05 | 1.5 | 2 | 3 |
   |---|---|---|---|---|---|---|---|---|---|
   | hair_bang_11 strands, 64b480c | 49 | 188 | 188 | 188 | 188 | | 188 | 188 | 188 |
   | hair_bang_11 strands, pick 1 | 49 | 188 | 188 | 188 | 188 | 891 | 1,123 | 1,337 | 1,670 |
   | hair_bang_03 strands, 64b480c | 93 | 2,033 | 2,033 | 2,033 | 2,033 | | 2,084 | 2,084 | 2,084 |
   | hair_bang_03 strands, pick 1 | 93 | 2,033 | 2,033 | 2,033 | 2,033 | 10,628 | 12,198 | 12,942 | 13,314 |

   Never decreasing as Influence grows, but **a step at 1**: just above it the lock competes on even terms under every neighbour's
   mesh (bang_03 at 1.05: bang_19 4,049 -> 1,107). 075 hit it by hand at UI 1.5 (a drag meant for 1 landed above: 10,364). Tried in
   the sandbox only, not built: off its own mesh a lock scored d / (Influence - 1). It still steps at 1.05 (bang_11 473, bang_03
   8,725: it then takes the fallback skin no lock passed) and grows slower after. **Open: design call for the user.**
2. **Overlap keeps its own skin** (`_owners_full` / local update: Compete with every lock; `owner_weights(compete=)`; Compete owners kept
   in `_LAST_SPLIT[10]`). bang_03 to Overlap: 2,033 -> **2,149** strands (294 prims; it was 1,267). Local updates with it in Overlap
   (Influence 0.5 / 2 / 1 on bang_03 and bang_05) equal the full split.
3. **Max reach floor = root oval** (`logic.reach_floor` in `_split_parts`). hair_base_20 at 25 / 10 / 5 / 2 / 1 cm: 8,829 / 7,094 /
   2,597 / 347 / **284** strands (64b480c: 269 at 1 cm; prims 9 -> 12). No lock empties, before or after.
4. **Narrowed view is said** (`points_keys.narrowed_text`, `Controller._say_in_viewport`). The Scene Viewer's prompt line says
   "Strands of hair_base_20 only, the other 60 locks as outlines. Show all: Esc or X in the panel" while the panel narrows the
   strands. It is cleared when every lock is drawn, and it shares the line with the Anim prompt. Edit points' pick step has a HUD
   row "Strands: picked only: click empty space for all" / "every lock". Seen by 075 at UI 1.0 and 1.5. No panel pixel changed, so
   there are no offscreen grabs and no contrast pairs.

- **Proof:**
  - pytest: 1941 passed, 12 skipped.
  - accept_v03 `--eq-base det_base_d6a4948` on the rebased head (`out_accept10/`): 170 checks, 0 FAIL, 2 KNOWN (the two i3 option
    KNOWNs as before). **No reference moved.** Every scene in the set has Influence <= 1, no Overlap and a 25 cm reach.
  - grooming-check on helen_v01 re-split (`out/twist/qc_lead88` against `qc_picks`): all 111 values equal but the cook time. The 5
    standing FAILs are unchanged: maxseg_p95 2.12, root_clumped 0.555, root_spacing_low 0.307, skin_thin_share 0.158,
    lock_skin_thin_worst 0.284.
- **Not tested:**
  - pressing Esc / X to clear the prompt in the GUI (pytest covers it);
  - Influence layers with Influence > 1;
  - group-level Overlap;
  - scenes other than helen_v01 and accept's set with these settings changed.
- **deform_capture/attribpromote1** ("Output attribute name not legal"):
  - The cause is SideFX's Point Deform itself. Its switchif `pre_scatter_pieces1` cooks its input 0, `attribpromote1` (which
    promotes `chs("../pieceattrib")`), to test its conditions, so every Point Deform whose Piece Attribute is empty warns there. A
    fresh pointdeform on a sphere + grid does too, and turning Pre-Separate Pieces off does not change it.
  - Neither `deform_capture` nor the grooming node carries it; only inner-node scans see it.
  - Not fixed here: the only way out (a constant piece attribute) turns on the capture wrangle's per-piece code path. That is
    the lead's call. (Fixed after: see the next block.)

### Pick 1 grows by distance; attribpromote1 fixed (072, 2026-12-06; on 9cc2411)

Commits: 9f88fd2 band, 0f335d9 attribpromote1, c116697 narrow local update, 18dfa22 faster distances, then this block.

- **The user's pick "grow by distance"** (recorded on the lead). Above Influence 1, past its own mesh, a lock is a candidate
  only within (Influence - 1) x `config.INFLUENCE_BAND_CM` (10 cm, straight line) of its territory. Its territory is the skin
  it holds by the mesh limit or its root oval, within its reach (`logic.band_territory`). Inside the band the score is the same
  d / Influence, within Max reach and REGION_WEIGHT_OVALS. Influence <= 1 is byte-equal (no band is measured).
  - `region_owners_local` and the adapter's partial split (`_split(only=)`) pass the whole scalp's territory.
  - `region_candidates(territory=)`: for every lock above 1 that changed or shares a changed lock's group (its territory
    moves with any mesh or oval there), the points it owned plus those within (Influence - 1) x band of its territory now
    (a hair wider) or inside its root oval, clipped to its reach. Past its mesh it is a candidate nowhere else now. Where it
    was one before and is not now, it did not own the point, and a candidate that lost leaves the winner as it was. No case
    found that this misses: pytest's random local == full test with a band, and 3000 + 2000 random trials with Influence
    up to 4 (`probe_picks/local_many.py`), 0 mismatches. It assumes an Influence mask of at most 1 (none feeds one yet): a
    mask over 1 would widen the band past what is marked.
  - Distances to a territory are one matrix product a block (`_min_dist_fast`); within 1e-6 of the scene's extent of a
    limit the exact `_dist_rows` decides, so the split is unchanged to the bit. No scipy in Houdini 22's Python.
  - Local update time on helen_v01 (`write_data`, median of 5, idle machine; `probe_picks/out/u*.json`):

    | bang_03 Influence | points split again | its own edit | a neighbour's edit (bang_19) |
    |---|---|---|---|
    | all <= 1 (base) | 455 | | 0.44 s |
    | 1.5 | 10,578 | 0.74 s | 0.73 s |
    | 2 | 13,270 | 0.79 s | 0.89 s |
    | 3 | 24,320 | 1.01 s | 0.88 s |

    Before the narrowing it was 3-4 s on all 24,320 points. P10's 0.5 s holds only at <= 1: at 1.5 and up bang_03's territory
    plus its band covers 10-24 k of the 24,320 prims, so that much is split again. Of 0.88 s, `_split_parts` (every update
    pays it) is ~0.44 s, the band's territory ~0.09 s, the split ~0.12 s. 075 felt one freeze of 0.9-1.4 s per edit on
    0f335d9 (before the narrowing), with no Not Responding.
  - Headless sweep on helen_v01 (`probe_picks/out/band.json`). Local == full at every value, no lock empties, 0 errors.

    | Influence | 1 | 1.05 | 1.1 | 1.25 | 1.5 | 2 | 3 |
    |---|---|---|---|---|---|---|---|
    | hair_bang_11 strands | 188 | 213 | 397 | 845 | 1,123 | 1,337 | 1,670 |
    | hair_bang_03 strands | 2,033 | 2,120 | 2,523 | 4,213 | 9,218 | 12,942 | 13,314 |

    No step from 1: 1 -> 1.05 is +25 / +87. The largest jump between neighbouring values is bang_03 1.25 -> 1.5, +5,005 (the
    band grows 2.5 cm there); for bang_11 it is 1.1 -> 1.25, +448. Neighbours only shrink as the value grows (bang_03 at 3:
    bang_19 4,049 -> 916, base_20 8,829 -> 6,698).
- **deform_capture/attribpromote1**: deform_capture's input 1 is now `deform_capture_piece`, a constant prim attribute
  `mx_deform_piece` on the rest hair, set as its Piece Attribute with Pre-Separate off. The name is legal, so the warning is
  gone (helen_v01: no warning on any node inside the grooming node; 075 saw none in the GUI). With a Piece Attribute the
  capture runs `pcfind_relax_piece`, but with one piece it gives the same points and weights:
  - test lattice: pCaptPts / pCaptWeights equal, no attribute reaches the output (`probe_promote/pd11.py`);
  - sh025 f30 with every lock drawn as mesh (12,200 points) and as guide (1,525): deform_capture and deform_mesh_guide
    hash the same as `det_base_d6a4948`'s (`probe_promote/caphash.py`).
  The attribute is only on input 1; on input 0 too it also left a prim attribute on the output.
- **Proof:**
  - pytest: 1942 passed, 12 skipped.
  - accept_v03 `--eq-base det_base_d6a4948` (`out_accept11/`, on 0f335d9's otls): 171 checks, 0 FAIL, 2 KNOWN (the i3 / i4
    KNOWNs as before). No reference moved. The two commits after it change only splits with a lock above Influence 1,
    which no scene in the set has.
  - Byte-equal to `det_base_d6a4948` on 18dfa22, single-threaded (`probe_det/eq_head/`): helen_v01, helen_edited, sh020
    rest, sh025 f30.
  - 075's L2-L5 GUI driver on 0f335d9, UI 1.0 and 1.5 (`t122_w4/lcase/p100`, `p150`): the counts above exactly, 0 errors.
    Overlap bang_03 2,149, base_20 at 1 cm 284, no empty lock. The tooltip reads the band.
- **Not tested:** a lock above 1 with an Influence mask; 075's update-time feel on 18dfa22 (asked); scenes other than
  helen_v01 with a lock above 1.
- **Left:** `attribute1` warns "Invalid attribute specification: no match for * ^width ^lock_id ..." on every cook (075,
  as saved). Not looked at.

### KNOWN: local update above Influence 1 is 0.74-1.0 s (the user accepted, 2026-12-06; lead 044)

P10's 0.5 s local update holds while every lock's Influence is <= 1 (0.44 s, Helen helen_v01, write_data, median of 5,
idle machine, lead 9934c00 = 072's 7e454b1). With a lock above 1 the update must re-split that lock's territory plus its
band ((Influence - 1) x INFLUENCE_BAND_CM) plus its oval, clipped to reach: bang_03 at 1.5 / 2 / 3 covers 10,578 /
13,270 / 24,320 of Helen's 24,320 prims, measured 0.74 / 0.79 / 1.01 s (a neighbour's edit 0.73 / 0.89 / 0.88 s).
About 0.44 s of it is `_split_parts`, paid by every update. Before 072's narrowing (c116697) it was 3-4 s. The user
accepted this as a recorded limit ("Accept, record it"); the target is not loosened for Influence <= 1.

### The user's pick: Max reach only on All locks, under Advanced (2026-12-06; lead 044)

Max reach leaves the lock and group rows of the panel; it stays as one All locks setting under Advanced, default 25 cm,
as a safety net for skin no mesh covers (the fallback rule), where crown skin once went to fringe locks 21 cm away.
Shrinking one lock is Influence's job. Values already saved on a lock or group are still read by the split (no scene
changes), but are no longer shown or edited in the panel. The floor at the lock's oval (pick 3) stays.

### The user's pick: Influence below 1 shrinks by the same band (2026-12-06; lead 044)

Measured on 2026-12-06 (075's GUI repro): from 0.15 to 1 nothing moves (bang_11 188, bang_03 2,033 strands). At 0 the
lock falls to its oval (bang_03 93). The cause is the mesh limit, which leaves a single candidate around a fringe lock.
Picked, mirroring above 1: below 1 a lock gives up the outer band of its Compete territory, (1 - Influence) x
INFLUENCE_BAND_CM wide measured from the territory's edge inwards (0.9 -> 1 cm, 0.5 -> 5 cm, 0 -> 10 cm). It never
gives up its own root oval. The skin it gives up goes to the neighbours by the usual rule. The strand count must
change without a step from 0 to 3 (about 1 cm of territory per 0.1). Influence 1 and every scene with all locks at 1
stay byte-equal. In Overlap, Influence keeps weighting the density on shared skin, as built.

### Note 63 component redesign: design round started now (the user, 2026-12-06; lead 044)

The user changed the earlier "after the product ships" ("hay sửa UI luôn"). The design round runs now, in parallel, in
session 076 (inventory, one module per component kind on `tools/fx/look.py`, 2-3 directions as mockups, the user
picks), with no change to product code. The rebuild of the panel on the modules waits until v0.3 merges, so it does
not collide with 072's panel edits.
- The user's pick (2026-12-07, "vậy tham khảo giao diện houdini 22 đi"): the panel follows Houdini 22's own UI.
  Direction A (parameter pane: right-aligned labels, field then slider, checkboxes, folding section bars, joined
  button strips) is the base. 076 refines it against real Houdini 22 grabs (parameter pane, Scene Graph Tree / data
  tree, menus, toolbars, HUD) in the Default and Polar Bear themes before the rebuild. Directions B and C are dropped.
  The warn colour against Houdini's amber accent (the user's pick, 2026-12-07, "theo khuyên"): (a), warn keeps its
  colour and always shows its triangle icon and word, so a warning never reads as a selected row.
  The lock tree follows Solaris' Scene Graph Tree too (the user, 2026-12-07: "tham khảo cả scene graph tree bên
  solaris"): rows, indentation, prim icons, visibility / activation columns and their inherited look, header, filter.
  The user's pick (2026-12-07): structure stays Substance Painter's, the look is Houdini 22's. The tree (All locks >
  group > lock, drag to reorder), each row's two cells Skin | Guide (notes 39 / 46: a click opens that cell's layers
  under the row), the layer stack (masks under their effect, an add menu like "add filter", newest on top) keep
  Painter's layout; rows, toggles, cells, icons and colours are drawn in Houdini 22's grammar. Display lives in the
  viewport's menu bar / view bar as Houdini does (checked items, Rest | Anim as a joined strip). 076 mocks the Skin |
  Guide cells and their layer stacks in A2's look; they are built in the v0.3.1 design round.
- The user's pick of layout (2026-12-07, "A5"; sheets `t125_ui_design/sheet/sheet_a5_{default,polar}.png`, 076's
  7dfb791): one Layers panel, no separate Locks list. A4 copied Painter's Texture Set list above its Layers; the user
  asked why locks were a table of their own and proposed instead that a lock IS a layer row and Skin | Guide are its two
  cells, as a Painter layer's content and mask thumbnails. So: All locks and groups are folders, each lock a row (eye,
  chevron, [Skin][Guide], name, strand count, exclude; no blend / opacity on a lock row). The picked cell is outlined and
  Properties shows it; a lock's chevron opens the picked cell's stack as indented sub-rows (effects with A4's filter /
  mask tags, blend and opacity; masks under their effect), and picking the other cell swaps them. Groups and All locks
  carry the same two cells. The stack toolbar acts on the picked cell and names it; a filter field and Collapse all sit
  on top (62 locks with two open run past the panel at 1100 px). Under 320 px the strand count goes to the tooltip.
  Properties, menu bar, view bar and action bar stay as A4. Contrast 24 / 25 in all six themes (the known row
  hairline). Built after v0.3 merges.


### Note 63 design round (2026-12-06, session 076, branch `claude/grooming-ui-redesign-061de8`)

Inventory and mockups only, no product code changed. Sandbox `tests/t125_ui_design/`: grabs of the panel as it is on
the lead's 691ed4d (`grabs/<lock|curl|section|points>/`, 400 / 760 / 1100 px at UI 1 and 1.5, t117's fake Helen states,
0 overflow, the known 1 small target), mockups `mockups/index.html` (all pictures side by side), `mockups/mock.html`
(`?d=A|B|C&tab=locks|effects&s=1|1.5&w=`), `mockups/hud.html`, pictures `mockups/png/<A|B|C>_<locks|effects>_w<400|760|1100>_s<1|1.5>.png`
and `<A|B|C>_hud.png`, made by `mockups/render.py` (headless Chrome, cropped). Contrast of the mockups' new pairs:
`pairs_t125.json`, `contrast_t125.txt`: 29 of 33 pass, 4 known (decorative tab edge, B's scrub fill and switch track,
DIM); the suite's palette_pairs.json unchanged (105 of 109, 4 known).

What reads as "AI-made" in the grabs, measured in the code: a 16 px body (Houdini's own text is 12-13 px) in 30-34 px
rows, so the panel looks zoomed; every control a rounded box with a 2 px border (radii 2, 4, 5, 6, 7, 8 and 13 all in
use), five border greys outside the palette (#2e2e36, #34343c, #393942, #44444e, #4a4a55); chips with a border round
plain words ("Settings", "hair_back", "All"); caps headers with letter spacing on every section; a bordered card round
the measured numbers; three explanatory hints in grey ("top acts last", "bold: set here, grey: inherited", "Dimmed: not
on hair_back_05"); the units drawn in `TEXT_META` (rich-text `#8e8e98` in `_SettingRow`), which the palette keeps for
icons and placeholders only.

**Inventory** (instances = on the Locks + Effects grabs at 1100 px; "differs for no reason" = two looks for one job):

| Kind | Where | Instances | Differs for no reason |
| --- | --- | --- | --- |
| Menu bar, menus | `ui_menubar.build_menu_bar`, `ui._sheet` QMenuBar / QMenu | 1 bar, 6 menus | menu and combo popups select with `_rgba(ACCENT, 0.22)`, rows with opaque `SELECTED`; bar 15 px, items 16 px |
| Bars | `TopBar`, `ViewBar`, `ui_spine` `ToolBar` / `ToolStrip`, `ui_layers` `PaintStrip` / `RowBar`, `ActionBar`, `Banner` x2 | 7-8 | two strips tinted `#151a28` (a hex of their own); banners bordered and rounded, bars not |
| Icon buttons (flat) | `GroomingUI._icon_button`, `[flat]` / `[iconflat]` in 4 files, `FxSolo` | 24-25 (+7 solo) | hover `FLAT_HOVER` here, `FLAT_PRESSED` on FxSolo and FxScrub; solo checked = accent text, others accent icon |
| Text buttons | default QPushButton / QToolButton rule, `GroomingUI._button`, `ui_layers._buttons_row` | 6-9 | 2 px border + fill + radius 7 (reads as a web button); a red delete set by `setStyleSheet` |
| Primary | `QPushButton#Publish` | 1 | armed state `#8a5a12`, outside the palette |
| Toggles | `[toggle]` in 5 files (On, Mirror, Smooth, Hidden, Flip root, Exclude, Redraw ...) | 4-16 | the on state is a bordered box; Hidden / Flip root / Exclude are toggles, the effect's On a toggle, Houdini uses checkboxes for both |
| Segmented | `ui_menubar.build_rest_anim`, `ui_effects._segmented`, `ui_spine._seg`, `ui_layers` blend | 4 builders | four builders of one control; ends 2 px, joins 1 px; text 15 px, buttons 16 |
| Combos | `ui._Combo` | 2-4 | transparent with a `#34343c` border, radius 7; fields are filled `BG_RAISED`, `#2e2e36`, radius 6 |
| Fields | QLineEdit in 4 files (`ui_layers._field`, `ui_spine` strip fields, filter, version), `QLabel#HandlesValue` | 8-14 | strip fields padding 2/5, others 4/7; HandlesValue is a label dressed as a field |
| Number + slider | `ui._SettingRow` (+ `_Slider`), `ui_effects._ParamRow`, `ui_layers._ValueRow` | 12 / 7 / layer rows | three classes for one setting row; units in TEXT_META |
| Scrub number | `ui_effects._Scrub` (effect opacity) | 10 | a third numeric control, hover fill only |
| Painted editors | `_Ramp`, `_KeyStrip`, `_Outline`, `_CostBar` (ui_effects) | 1 each | own paint code, colours by hand (`#6e6e7a`, `#2c2c34`) |
| Tree rows | `ui._LayerTree` + `_RowDelegate` (painted); `ui_effects._Row` (QFrame widgets) | 20+ / 10 | two implementations: lines `LINE` vs `ROW_LINE`, vertical separators in one only, row heights differ |
| Chips, status words, badges | `FxChip`, status column words, own-settings dot, warn triangle | 7 chips | scope in a bordered chip on the stack, status as plain words on the tree |
| Swatches | `ui._swatch` (lock colour), mask swatch (ui_effects 647), `SWATCHES` menu | 16+ | |
| Sections | `ui_look._Section` (`SectionBase`), `FxDivider` "LOCK TILT", SETTINGS head + hint | 3-5 | caps + 1 px spacing everywhere; the divider has lines both sides, sections a line under |
| Tabs | `FxTab` (Locks / Effects) | 2 | the only tabs; note 55's strip would be a second look unless one module |
| Facts | `_Props` (`PropsBase`), `QWidget#Measured` cells | 4 rows / 6 cells | facts bare, measured in a bordered card |
| Message line | `_message_label`, `QProgressBar` busy line | 1 | colour by `setStyleSheet`, amber wraps two lines |
| Tooltips | one `QToolTip` rule, 124 `setToolTip` sites | | consistent |
| HUD rows | `points_keys.hud_template` / `hud_values`, `brush_keys.hud_template` (Houdini's `hudInfo`) | 3 templates | content only (Houdini draws it): rows, words, groups and keys are ours |
| Labels | `ui._label` (71 calls) with roles, `_FitLabel`, `ui_effects._Name` | | roles kept; units are rich text |

**Modules** (proposal; on `tools/fx/look.py`, shared with the MonoFX Loader: the Loader keeps its pixels, its own
defaults stay as they are, and any change to `look.py` is pixel-checked on both tools' grabs). A package
`tools/fx/kit/`, each module one kind, Qt widgets with `Sz` and the palette, no hex in a widget:

| Module | API | States | Replaces |
| --- | --- | --- | --- |
| `kit/tokens.py` | `Tokens(scale, size)`: palette (imported), one border grey `EDGE`, radii `R_CTRL` / `R_MENU`, heights `H_CTRL` / `H_ROW`, type roles per tool | | the five border greys, radii 2-13, `#151a28`, `#8a5a12`, units in TEXT_META |
| `kit/bars.py` | `MenuBar(menus)`, `Bar(kind="tool"|"view"|"action")`, `MessageLine.say(text, level)`, `BusyLine` | hover, pressed, disabled | TopBar / ViewBar / ToolBar / ActionBar / strips, `_message_label` |
| `kit/buttons.py` | `IconButton(icon, tip, checkable)`, `Button(text, icon)`, `PrimaryButton`, `Check(text)` (or `Switch`), `Segmented(items, value)` | normal, hover, pressed, checked, checked+hover, disabled, focus, armed (primary) | `_icon_button`, `[flat]`, FxSolo, `_button`, `_buttons_row`, `[toggle]`, the 4 segmented builders |
| `kit/inputs.py` | `Combo(items)`, `Field(kind="text"|"number")`, `NumberRow(label, unit, value, range, source)` = one of slider + field (A), scrub field (B), labelled field (C) | normal, hover, focus, inherited, own (set here), mixed, disabled, dragging | `_Combo`, the QLineEdits, `HandlesValue`, `_SettingRow`, `_ParamRow`, `_ValueRow`, `_Scrub` |
| `kit/tree.py` | `RowPainter` (one delegate: eye, indent, icon / swatch, name, status, value cell), `Tree(model)` | normal, hover, selected, selected+hover, dimmed (off / not here), drop target | `_RowDelegate` and the stack's `_Row` frames (the stack becomes a tree of the same painter) |
| `kit/marks.py` | `StatusText(word, level)`, `Badge(icon)`, `Swatch(color)` | ok, warn, error, new, neutral | `FxChip`, status words, dot, warn triangle, swatches |
| `kit/sections.py` | `Section(title, count)` (fold, on `SectionBase`), `Tabs(items)`, `Facts(rows, columns)` (on `PropsBase`) | open, folded, hover; tab on / off / hover | `_Section`, FxDivider, SETTINGS head, `FxTab`, `_Props`, `Measured` |
| `kit/editors.py` | `Ramp`, `KeyStrip`, `Outline`, `CostBar` on tokens | normal, hover, dragging, disabled | the four painted editors' hand colours |
| `kit/hud.py` | `hud(groups)` from rows `row(label, key, value)`, `divider`, `choice(items)`; one word list shared with the panel | | the three `hud_template`s' layout code (content stays theirs) |

**Directions** (`mockups/index.html`): A, Houdini parameter pane (13 px, right-aligned labels, field then slider,
checkboxes, folding bars, joined button strips, scope as text); B, Info panel of note 55, quiet (14 px, label left, one
scrub field per number, switches, facts as value over label, almost no borders; the HUD shows what you edit and five keys,
the rest in the right-click menu); C, toolbox with one control height (13 px, 22 px controls, label inside the number
field, two columns of fields when wide, a tab strip Settings / Measured / Effects). Not decided: the user picks one (or
parts of several); then the modules are built and the panel rebuilt on them after v0.3 merges (072's panel edits).

### Note 63: colours follow Houdini's theme (the user, 2026-12-06, via 042; session 076)

A requirement for every direction, not an option: the panel's base colours and accent come from Houdini's own UI at
run time, so a user's theme (dark, light, a custom one) carries through. Status colours stay ours. Sandbox
`tests/t125_ui_design/theme/` (GUI probes on their own pref dir, under gui.lock, secondary monitor, `save=False`, the
user's Houdini and prefs untouched) and `mockups/theme_tokens.py` (the derivation, a prototype of `kit/tokens.py`).

**What Houdini 22.0.466 gives** (measured):

| Call | Where | Returns |
| --- | --- | --- |
| `hou.qt.styleSheet()`, `hou.ui.qtStyleSheet()` | GUI | "" (length 0). Nothing to read. |
| `hou.ui.colorFromName(n)`, `hou.qt.getColor(n)` | GUI only (`hou.ui` / `hou.qt` absent in hython) | the OLD .hcs scheme: 792 of UIDark.hcs's 793 names resolve (BackColor #2d2d2d, TextColor #dddddd, ListEntrySelected #b98620 ...). Under another new-UI theme only `SelectedTextBG` follows (Blue: #4e78fd); the rest stay. The new UI's `pluto_*` tokens (`config/Themes/PlutoThemeDefaults.json`, 51) resolve 0 of 51, with or without the prefix. Not usable as the theme. |
| `hou.ui.currentColorScheme()` | GUI | deprecated (old UI), "Houdini Dark" whatever the theme. |
| `hou.ui.setApplicationTheme(name, save=True)` | GUI | switches the new-UI theme; `name` is a theme's id or name in `config/Themes/default.theme.json` ("Default", "Blue", "Polar Bear", "Rams", "AV-98 Ingram"), NOT the menu's "Polar Bear Light (Experimental)" ("Light (Experimental)" is its category): ValueError "No theme named ...". `save=False` previews without the preference. Lookup in `hutil.qt.pluto.themes.globalThemeManager()` (`appThemeChanged` signal: a panel can follow a theme change live). |
| `QApplication.palette()` | GUI | **follows the theme** (Window, WindowText, Base, AlternateBase, Text, Button, ButtonText, Highlight, HighlightedText, Mid, Dark, Light, PlaceholderText, ToolTipBase); a widget parented under the main window has the same. This is the source. |

Palettes read (role: Default / Blue / Polar Bear / Rams / AV-98 Ingram): Window #2d2d2d / #2d2d2d / #c8c7c3 / #c3c8c7 /
#e3e3e3; WindowText #dddddd / #dddddd / #1c1c1b / #1b1c1c / #313131; Base #434343 / #434343 / #acaca8 / #a8adab /
#c7c7c7; Dark #282828 / #282828 / #b7b7b2 / #b3b8b6 / #d2d2d2; Button #474e62 / #4a4f57 / #959eb6 / #9d9f9f / #afbaca;
Highlight #fdba00 / #4e78fd / #5581b9 / #acb9d7 / #fccd00; HighlightedText #271900 / #ffffff / #ffffff / #081024 /
#2e2300. PlaceholderText is #ffffff in every light theme (unusable); light themes are "Experimental" in H22.

**Token rule** (`theme_tokens.tokens`, one function from the palette to every token; nothing else knows a hex):
app = Window, pane = Dark, field = Base, button = Button, accent fill = Highlight, text on it = HighlightedText (black or
white when that is under 4.5:1: Blue's white on #4e78fd is 3.87), text = WindowText; the rest are mixes (labels
WindowText 28 % toward Window, meta 42 %, disabled 60 %, selection = pane 24 % toward Highlight, hover = pane 7 % toward
the text, lines = Dark 22 % toward black ...). Then every colour that carries meaning is GUARDED: moved in 2 % steps
toward the text colour (or black / white) until it has 4.5:1 (text) or 3:1 (marks) on each surface it sits on
(`ensure`). Light themes need it: Rams' Highlight #acb9d7 is 1.02:1 on its pane, so the accent as a mark (icon on,
underline, ramp line) becomes #596070 while the Publish fill keeps Houdini's #acb9d7; AV-98 Ingram's #fccd00 -> #886f00.
Status colours: ours (ok #3ecf8e, update #5b8cff, new #a78bfa, warn #f5b14c, error #f87171) on a dark theme, a dark
set of the same hues on a light one (#0b7a4b, #2453c9, #6a3fd0, #9a5800, #b8322f), each guarded on app / pane /
selection the same way (Polar Bear: ok #09643e, warn #814a00). Contrast: 40 pairs a theme, 40 of 40 pass on all six
(fallback, Default, Blue, Polar Bear, Rams, AV-98 Ingram; `contrast_themes.txt`); before the guard Default failed 6,
Polar Bear 21.

**Fallback**: outside Houdini (tests, offscreen grabs, the Loader's standalone use) the tokens are today's palette
(BG_APP #111113, PANE #17171b, ACCENT #5b8cff ...), unchanged, so offscreen grabs and the existing tests keep their
pixels. In Houdini the panel reads the palette once when built and again on `appThemeChanged`.

**Open, for the user**: Houdini's default accent is amber (#fdba00), the hue of our warn / pinned status (#f5b14c,
both 40-45 deg). "Status colours mean status only" then clashes in the Default theme: a selected row and a warning
read alike. Options: (a) warn keeps its colour and always carries its triangle icon and word (shape, not colour,
says warn); (b) under an accent within 30 deg of warn, warn turns orange-red (#ff8a3d); (c) the panel keeps our blue
accent and follows only Houdini's neutrals. The mockups show (a).

**Mockups**: `mockups/index.html?theme=default` and `?theme=polar` (`png/default/`, `png/polar/`, the same 33 shots a
theme), Houdini's own window in each `theme/out_probe3/window_t0.png`, `theme/out_probe4/window_Polar_Bear.png`. The
HUD is Houdini's drawing and follows its theme by itself.

**What `tools/fx/look.py` hard-codes that the Loader also uses** (a token object must replace these, pixel-checked on
both tools): PRESSED #26262d, FLAT_HOVER #1f1f25, FLAT_PRESSED #2c2c34, CHECKED #1f2a45, CHECKED_HOVER #22305a,
CHECKED_PRESSED #1c2850, PRIMARY_PRESSED #2f5bd8, SELECTED_HOVER_LOADER #2e3c5f (Loader `ui.py` 322-333, 532, 3805),
SELECTED_HOVER #2c395b (grooming), and TEXT_LABEL / TEXT_PRIMARY for `PropsBase`, `SectionBase`, `crisp_icon`. The
palette itself is imported BY VALUE (`from tools.fx.auto_material.ui import ...`) in 8 files (anim_loader/ui.py,
auto_material/controller.py, grooming ui.py, ui_effects.py, ui_layers.py, ui_look.py, ui_spine.py, look.py), and the
style sheets are built from those names at import time. So a theme cannot be swapped by changing module constants:
`kit/tokens.py` returns a `Tokens` object read when a panel builds its sheet (and rebuilt on a theme change); the
constants stay as the fallback values. The Loader keeps the fallback until it moves to the kit (its pixels unchanged).

### Note 63: A2, direction A on Houdini 22's own grammar (the user's pick, 2026-12-06, via 042; session 076)

The user picked following Houdini 22's own UI ("vậy tham khảo giao diện houdini 22 đi"; lead plan 6e42067), and the
lock tree follows the Solaris Scene Graph Tree. **A is the base; B and C are dropped.** Product code untouched until
v0.3 merges. Sandbox `tests/t125_ui_design/`: grabs `theme/out_probe8/` (probe `theme/gui_probe8.py`), tokens
`theme/out_probe9/pluto_tokens.json` (`theme/gui_probe9.py`), mockup `mockups/a2.html` (`render_a2.py` ->
`png_a2/<theme>/`, panels at 400 / 760 / 1100 px, s1 / s1.5, and parts), sheet `sheet/sheet_a2_default.png`,
`sheet/sheet_a2_polar.png` (`sheet/make_sheet.py`).

**The theme source, better than the palette**: `hutil.qt.pluto.colors.setApplicationTheme` sets a QApplication dynamic
property `pluto_<role>` for every role (161 under each theme, `pluto_hcs_*` included): read
`QApplication.instance().property("pluto_primary")` (a QColor). `themes.globalThemeManager().appThemeChanged` fires on
every change, so a panel rebuilds its sheet live. The palette (block above) stays the fallback when a property is
missing; the MonoFX palette outside Houdini. Token map (`theme_tokens.pluto_tokens`): bg, fg, label = `pluto_label`
(Default #d2dcfb), field / fieldFg, button / buttonFg, primary (slider line and knob, #7082b9), checkedBase /
checkedFg (checkbox fill and mark), checkedSurface (a button strip's on button), view / viewAlt (tree zebra,
#2f2f2f / #353535), header / headerFg (#434343, text guarded to 4.5: Houdini's #a6a6a6 is 4.06), sel =
highlightSurface (#755400; Polar Bear #6794cd), selFg (the best of fg / black / white), highlight (menu hover),
surfaceHighest (menu), primarySurface (Publish), inactive = `hcs_UsdLocationIsInactive` (#919191). Status colours:
the theme's named `hcs_ThemeEmerald / Blue / Violet / Amber / Red`, guarded to 3:1 on bg / view / sel. Contrast
(`contrast_a2.txt`, 36 pairs a theme): fallback, Blue, AV-98 Ingram 36/36; Default, Polar Bear, Rams 35/36, the one
known fail being Houdini's own slider line on its field (kept as Houdini draws it).

**Measured Houdini 22 look, now A2's**: Source Sans Pro 14 px, values in Source Code Pro; parm rows 30 px, fields
25 px, labels right-aligned in the label colour; a float is field then slider (thin line in primary, round knob);
a checkbox is a filled box with the mark in checkedFg; a menu is a field with an up/down box; a simple folder is a
title bar over a body, a collapsible one a chevron and label; the open folder tab is filled with the button colour;
a ramp has its x / + buttons on the left. A Qt `QMenu` parented under the main window is styled by Houdini itself:
no menu stylesheet of ours. The viewport HUD is Houdini's drawing of our hudInfo template in every theme.

**Lock tree = Scene Graph Tree grammar where the meaning is the same**: 18 px zebra rows, chevrons, a type icon
(the lock's colour swatch; groups use `SCENEGRAPH_kind_group`, Automatic a lock icon), toggle columns at the right
edge with icon headers. Mapping: lock in the hair (Exclude off) = activation (`SCENEGRAPH_active_*`), Hidden =
visibility (`visible_*`), Isolate = solo (`solo_enabled`). Set on this row = the overridden icon, inherited = the plain
icon, off by inheritance = a dot; a hidden or excluded row is italic in the inactive colour. Selection =
highlightSurface; a filter shows as "(Filter: x)" in italics in the header, with the Filter checkbox and field at
the bottom. Icons come from Houdini (`hou.qt.Icon("SCENEGRAPH_...")`) and keep their colours on light themes, as
Houdini's do. Status words stay in their own column.

**Not grabbable / derived**: the Scene Graph Tree is drawn natively (no QAbstractItemView), so its hover row and
right-click menu could not be grabbed (A2's hover is the theme's hover token); a StringToggle menu parm drew as a
menu, so A2's Pose strip is derived (button + checkedSurface); the Settings / Curl collapsibles were grabbed closed.
Grabs use Win32 `PrintWindow(hwnd, PW_RENDERFULLCONTENT)` of Houdini's own window only: a screen grab captured other
windows on the monitor. Warn vs amber accent: still open, A2 shows (a), triangle and word.

### Note 63: A3, Painter's structure in Houdini 22's look (the user's pick, lead 9d9449b; session 076, 2026-12-07)

Mockup only, no product code. Sandbox `tests/t125_ui_design/`: `mockups/a3.html` (`render_a3.py` ->
`png_a3/{default,polar}/`: panel at 400 / 760 / 1100 px s1, 400 / 1100 s1.5; parts `part_tree`, `part_add`,
`part_display`), sheets `sheet/sheet_a3_default.png`, `sheet/sheet_a3_polar.png` (`sheet/sheet_a3.html`,
`make_sheet_a3.py`: a Painter-structure schematic drawn for the sheet, numbered against A3), contrast
`contrast_a3.txt` (`mockups/pairs_a3.py`).

- **Cells** (notes 39 / 46): every row (All locks, a group, a lock) carries `Skin | Guide` in a Layers column before
  Strands. A cell is a small field (field / fieldFg); the open one is filled with checkedSurface; a cell changed by
  hand is bold with a dot (`--mark`: Houdini's primary guarded to 3:1 on the field and the open cell). Bold = set
  here, the parm pane's own rule. A click opens that cell's stack under the row, only that cell's; a second click
  closes it. No chevron for the stacks; folders inside a stack keep the tree's chevrons.
- **Stack** (Painter's grammar in A2's rows): a bar first (Skin: Add paint / fill / colour, mask, filter, folder,
  delete; Guide: Effect, mask, filter, delete; Houdini's own icons, the add button with a menu arrow), then the
  layers, newest on top, the bottom acting first, a 3 px rule in checkedSurface down the left edge. Skin: Root tint
  (colour), Density (auto) > Thinner at the parting (painted, Multiply 60) > Base (auto), Territory (auto) > Base
  (auto). Guide: Frizz, Curl > mask Paint (-> Radius), Shape (12 points). The Layers column of a layer row says blend
  and amount, of a mask row the parameter it drives. Eye and Isolate per layer in the Scene Graph Tree columns, the
  same icon rules as the locks. Layer icons are Houdini SOP icons (guidegroup Territory, scatter Density, color,
  attribpaint, guidefill Base, drawhair Shape, guideadvect Curl, attribnoise Frizz, texturemaskpaint / guidemask
  masks, attribblur filter): in the product `hou.qt.Icon("SOP_...")`.
- **Add menus** (Painter's add mask / add filter): Houdini's QMenu with section titles: Add effect; Add mask to
  <effect> (Paint, By lock / group / clump, Random, Attribute, Ramp along the strand ›), Add filter to the mask (Blur,
  Levels, Invert), Drives (the bound parameter, checked).
- **Display**: the panel's menu bar Display menu, Houdini's way: a dot for one-of items (Guides / Hair preview /
  Hair, Rest / Animated pose), a check for on / off (Root areas, Skin colour layers, Masks on the skin, Selected lock
  only, X-ray), number keys on the right. The view bar keeps joined strips Guides | Preview | Hair and Rest | Anim,
  and checked icon buttons for on / off views. The Locks / Effects tabs are gone: effects live in each row's Guide.
- **Contrast** (16 A3 pairs a theme, six themes): no new fail. Known: a cell's field on the zebra row (1.3:1, the
  cell is told by its word, as Houdini's fields on its panes), the stack's rule (repeats the open cell), and Houdini's
  own QMenu hover where its highlightFg is white (fallback, Blue, Polar Bear; the panel sets no menu style). Text on
  checkedSurface takes the best of Houdini's own, black and white: Polar Bear's white on #6794cd is 3.14:1, so the
  open cell, the on strip and the on toggle use black there (the same guard applies to A2's strips).
- Open: at 760 px long layer names cut (Thinner at t…), tooltip only; warn vs amber still (a).

### Note 63: A4, Painter's own layout, Houdini's colours, fonts and icons only (the user, via 042, 2026-12-07; session 076)

The user on sheet_a3: "Ko làm như painter đc sao". A3's stacks inline in a Houdini tree did not read as Painter, so A4
takes Painter's panels themselves; from Houdini only the theme's colours (pluto tokens), the fonts (Source Sans /
Code Pro) and the icons. Mockup only, no product code. Sandbox `tests/t125_ui_design/`: `mockups/a4.html`
(`render_a4.py` -> `png_a4/{default,polar}/`: Guide and Skin panels at 400 / 760 / 1100 px s1, 400 / 1100 s1.5; parts
`part_layers_guide`, `part_layers_skin`, `part_sets`), sheets `sheet/sheet_a4_default.png`, `sheet/sheet_a4_polar.png`
(`sheet/sheet_a4.html`, `make_sheet_a4.py`, numbered against the same Painter schematic), contrast `contrast_a4.txt`
(`mockups/pairs_a4.py`).

- **Locks list** (Painter's Texture Set list), at the top: All locks > groups > locks, each with eye, colour, name,
  strands and exclude (Houdini's activation icon); no stacks in it. The picked row is the stack's owner.
- **Layers panel** below it for the picked row: a Skin | Guide switch at the top (Painter's channel tabs; a joined
  strip), then Painter's toolbar (paint layer, fill layer, mask, effect / filter, folder | delete), then the stack.
  A layer row is Painter's: eye, (chevron), content thumbnail, mask thumbnail on the same row, name, blend and opacity
  at the right ("Normal 100", "Multiply 60"). Folders have a chevron and a folder thumbnail. Opening a layer shows
  indented sub-rows tagged "filter" (the effect itself, e.g. Curl, Radius 0.5) and "mask" (Paint, Blur, Levels), each
  with its own eye. Newest on top. Thumbnails: Skin layers a small skin swatch (colour tint, density dots, territory
  patches), Guide layers a tiny strand (straight, curl, frizz, twist), masks black and white. The thumbnail being
  edited is outlined (Houdini's highlight, guarded 3:1 on the selected row): content -> Properties shows the effect,
  mask -> the mask.
- **Properties** beside the stack (below it at 400 px) in A2's parameter-pane look: Layer (Blend, Opacity), the effect
  or the mask source (Paint: brush size, hardness, flow), its filters (Blur radius), the mask's Drives.
- Guide sample (hair_back_05): Frizz (Normal 40), Curl (mask, open: filter Curl, mask Paint / Blur / Levels), folder
  Base shape (Twist, Shape). Skin sample (hair_back): Root tint (gradient mask), Thinner at the parting (Multiply 60,
  mask Paint / Blur), folder Density (auto) > Base (auto), folder Territory (auto) > Base (auto).
- **Contrast** (17 pairs a theme, six themes): all pass but one known, the hairline between rows (decoration). Fixed
  on the way: an excluded lock's italic name in Houdini's inactive colour was 3.3-3.9:1, now guarded to 4.5:1 on both
  zebra rows; text on the switch's on side takes the best of Houdini's own, black and white (Polar Bear: black).
- **Warn vs amber accent, decided** (the user, lead ea490df, 2026-12-07): option (a). Warn keeps its colour and always
  shows its triangle icon and its word, so shape says "warn" where Houdini's amber accent looks alike. A4 already does
  (the Curl note); the kit's warn line / chip must render icon + word, never colour alone. Closes the open item in the
  A2 and A3 blocks above.

### Note 63: A5, each lock a layer row, Skin | Guide its two cells (the user, via 042, 2026-12-07; session 076)

The user's direction after A4: no separate Locks list. A lock is a Painter layer row and Skin / Guide are that row's two
cells, as Painter's content and mask thumbnails. Drawn only, no product code. Sandbox `tests/t125_ui_design/`:
`mockups/a5.html` (`render_a5.py` -> `png_a5/{default,polar}/`: states guide / skin / two at 400 / 760 / 1100 px s1,
guide at 400 / 1100 s1.5; parts `part_layers_{guide,skin,two}`), sheets `sheet/sheet_a5_default.png`,
`sheet/sheet_a5_polar.png` (`sheet/sheet_a5.html`, `make_sheet_a5.py`: each A5 view beside the matching A4 view),
contrast `contrast_a5.txt` (`mockups/pairs_a5.py`).

- **One Layers panel**: All locks is the outer folder, groups are folders, a lock is a row: eye, chevron, [Skin cell]
  [Guide cell], name, strand count, grows hair (Houdini's activation icon, A4's exclude). No blend or opacity on a
  lock row. Skin cell = the lock's skin swatch (tint, density dots, a territory patch in the lock's colour); Guide
  cell = its strand icon. Groups and All locks carry the same cells and their own stacks.
- **Picked cell**: a click picks a cell, outlined (A4's rule, Houdini's highlight, now guarded 3:1 on view, viewAlt and
  the selection since the cell sits on any row); Properties shows it. A lock's chevron opens the picked cell's stack
  only, as indented sub-rows with a 2 px guide line in the pick colour at the left; switching cells swaps the
  sub-rows. Sub-rows are A4's: content / mask thumbnails (22 px), filter / mask tags, blend and opacity, masks under
  their effect, folders.
- **Groups** (drawn this way, open to the user's view): the chevron folds the group's locks; its stack opens from a
  click on a cell and sits above its locks (state 2, hair_back on Skin).
- **Several open**: each lock keeps its own open cell; only one is picked. Another lock's open cell keeps a 1 px outline
  and guide line in the meta colour (state 3: hair_back_02 Skin open, hair_back_05 Guide picked).
- **Top**: a Filter locks field and Collapse all, then Painter's toolbar acting on the picked cell's stack, with its
  target written after it ("on hair_back_05 › Guide"). Properties, menu bar, view bar, action bar and Publish as A4.
- **Narrow**: under 320 px of layout width (400 px at UI 1.5) the strand count goes to the tooltip and levels indent
  8 px, else names were cut to "hai…".
- **Contrast** (25 pairs a theme, six themes): all pass but the known row hairline. Found on the way: Houdini's
  `iconTint` is white on the light themes (1.3-1.7:1 on the rows), so A2-A4's chevrons and the search icon nearly
  vanished in Polar Bear, Rams and Ingram; A5 guards chevrons 3:1 on every row colour (`--chev`) and draws the search
  icon in the placeholder colour (meta guarded 4.5:1 on the field). The kit needs the same guard for every icon that
  takes `iconTint` on a view.

### Note 63: A5 is the reference (the user's pick "A5", 2026-12-07; lead 00be561; session 076)

A5 replaces A2-A4 as the drawing the rebuild follows: one Layers panel, a lock is a layer row, Skin | Guide are its two
cells; A4's separate Locks list is dropped. From A2 it keeps the parameter-pane look of Properties, from A4 the stack
rows, toolbar and Properties, and the warn decision (icon + word) stands. Nothing is built until v0.3 merges.

What changes in the inventory and the modules above:

- **Tree rows**: the two implementations (`ui._LayerTree` + `_RowDelegate`, `ui_effects._Row` frames) become one
  `kit/tree.py` tree with three row kinds on one `RowPainter`: lock row (36 px: eye, chevron, Skin cell, Guide cell,
  name, strands, grows-hair icon), stack row (30 px: eye, guide line, chevron, content / mask thumbnails 22 px, name,
  blend and opacity) and mask / filter row (24 px: eye, guide line, tag, Houdini icon, name, value). States add
  picked cell (outline in the guarded pick colour), shown cell of another open lock (1 px meta outline), open lock
  (viewAlt). The delegate paints every cell itself: Houdini 22's style paints item views grey whatever their palette
  (the Loader's `_MeshDelegate` lesson).
- **Swatches**: `ui._swatch` and the mask swatch become `kit/marks.py` cells: `SkinCell(tint, density, colour)`,
  `GuideCell(strand)`, `MaskThumb(image)`; the lock colour moves into the Skin cell's territory patch.
- **Tabs**: `FxTab` (Locks / Effects) goes; A4's Skin | Guide strip is not used either (the cells replace it).
- **Bars**: the Layers toolbar (paint, fill, mask, effect, folder | delete, then "on <owner> › <cell>") and a top row
  with the Filter field and Collapse all join `kit/bars.py`; menu bar, view bar and action bar as A4.
- **Tokens**: `kit/tokens.py` reads Houdini's `pluto_*` QApplication properties (note 63 colours block) and holds the
  guards A5 needed: pick 3:1 on view / viewAlt / sel, chevrons and every `iconTint` icon 3:1 on the row colours
  (white on the light themes otherwise), placeholder and excluded names 4.5:1, text on checkedSurface best of three.

Built on `tools/fx/look.py` as drawn: nothing in A5 needs more than it gives (`scale_css`, `border_px`, `crisp_icon`
for Houdini's icons, `filled_pixmap` / `eye_pixmap`, `PropsBase`, `SectionBase`); the row painter, cells and token
guards are new code in `kit/`, not changes to `look.py`, so the Loader's pixels are not touched.

### Note 63: A5 built (042b, 2026-12-07; branch `claude/grooming-ui-redesign-061de8`)

Built on the existing tree and delegate, not a new `kit/`: the controller part is `cells.py` (`CellsMixin`, no Qt), the
view part `ui_stack.py`; `controller.py` / `ui.py` (CRLF) got hooks only. Properties, menu bar, view bar and action bar
are A4's, unchanged.

- Every lock row (All locks, a group, a lock) has a Skin and a Guide cell. Each row keeps its own cell (default Skin);
  the row whose cell was picked last (`cell_row`) is what the one toolbar acts on ("on <row> › <cell>"): density /
  influence / paint / fill tools on Skin, add effect / mask / copy / up / down / delete on Guide. View state only:
  never in groom_data, no undo step.
- A lock's Guide stack is the effects whose scope takes the lock (All locks', its group's, its own; Lock tilt's divider
  kept); a group's every effect taking any of its locks; All locks' the whole stack. An effect added there takes that
  row as its scope (`reach_from`, as the Effects tab did). One effect can show under several open rows: stack items are
  keyed (kind, (owner, id)).
- The Effects tab went: effects add / remove / reorder (drag in the tree, Move up / down, the toolbar), eye, Alt+eye
  solo, rename, masks and Section all live in the Guide stacks; Properties' "Effects on this lock" and Section open the
  row's Guide stack (`open_effect`, `section_open`). Effects refresh their open stacks in place (`show_guides`,
  deduped) so a pressed row is not rebuilt under the mouse.
- Rows 36 / 30 / 24 px (lock / stack / mask); stack rows and an open row on `STACK_BG` #1c1c21; a guide line in the
  branch area (accent under the current row, TEXT_META under another open row). A lock opens only by its chevron or a
  pick. Collapse all beside the filter.
- Not built: pluto theme tokens (the tool's palette is kept; Properties and bars stay A4), the folder button (the data
  has no layer folders), lock rows' strand count and grows-hair icon (the status words stay), tight mode under 320 px.
  Opacity is in Properties (Strength and spread).
- Checks: pytest `tests/test_grooming_cells.py` and the rewritten panel tests; offscreen grabs in
  `sandbox/claude/grooming/tests/t127_a5_build/grabs/{guide,skin,two}/` (400 / 760 / 1100 px, scale 1 / 1.5; one small
  target, the filter's Qt clear button, as before A5); contrast pairs "MONO Grooming A5" in `palette_pairs.json`
  (DIM off effect on STACK_BG 2.81:1 known, as on PANE).

### The user's pick: Influence below 1 gives up a share of the lock's own depth (2026-12-06; lead 044)

Replaces the band below 1 in the pick above. 072's build of the 10 cm band (6a814e3) emptied the Helen fringe locks by
about 0.88: their Compete territories are thin (bang_03's deepest prim is 1.2 cm from its edge, bang_11's 0.64 cm), so
0 to 0.88 did nothing (bang_03 93 strands from 0 to 0.75, 262 at 0.9, 2,033 at 1). Lead's error in the spec. Picked
(option a): below 1 a lock gives up, from its edge inwards, the skin whose depth (distance to the nearest prim it does
not own) is less than (1 - Influence) x its deepest prim's depth, never its root oval. So 0.5 gives up the outer half
of its depth and keeps the inner half, and 0 keeps only its root oval.
Above 1 the 10 cm band (INFLUENCE_BAND_CM) stays as built.

### The user's pick: Influence growth stays connected, measured along the skin (2026-12-06; lead 044)

075's owner maps (`t122_w4/lcase/vis/infl_03.png`, 18dfa22) show bang_03 at Influence 1.25-3 taking a patch of forehead
skin on the far side of the part, 10-15 cm from its own root strip and NOT connected to it (other locks' skin between).
Strands root over the whole territory and are then fitted to the lock, so roots there would run across other locks'
skin. Picked: above 1 the skin a lock may take past its mesh limit is grown from its own territory over the scalp's
prim neighbours (connected), and the band (Influence - 1) x INFLUENCE_BAND_CM is a distance along the skin (geodesic over
the scalp's prim adjacency), not a straight line. A prim is taken only if a chain of prims the lock takes links it to
the lock's own territory. Below 1 (giving up a share of depth from the edge) is unchanged. Proof: 075's owner maps show
no detached patch at any value, and a root close-up shows no strand crossing another lock's skin near its root.
- Lead's call on 072's question (2026-12-07), within the user's pick: option (a). At Influence 1, bang_03 already owns 2
  connected pieces: its root oval (8 prims) and the skin under its own mesh 4.8-12.7 cm from the root (269 prims, the
  mesh limit). Above 1 the lock grows only from the piece that holds its root oval. The far mesh-limit piece stays
  exactly as at 1 and does not grow, so Influence 1 stays byte-equal. Whether a lock should keep a mesh-limit piece
  that does not touch its root at all is a separate question for the user, to be shown on 075's maps at Influence 1.
- The user's pick (2026-12-07, "theo khuyên", the lead's recommendation): option (1), keep it. A mesh-limit piece that
  does not touch the root oval stays the lock's at Influence 1 and does not grow above 1 (rule (a)). 075's map
  (`t122_w4/lcase/vis2/pieces.png`): bang_02, 03, 07, 08, 11, 19, 20 have such pieces; bang_19 (411 prims) and bang_20
  (377) have no piece touching the root. Influence 1 stays byte-equal; no new eq-base.

### Curl and Bend made deterministic across processes (072, 2026-12-07; branch `claude/grooming-v03-curl-det` from ea490df)

- **Cause:** `i3_options_repeat_their_bytes` was KNOWN in some accept runs (10, 12, 14) and passed in others (11, 13). It
  compares two runs of one build. curl_axis / curl_phase_random_1 (accept10: all four listed cases) took one of two or
  three byte states per hython process: 1-3 of 753,989 points of hair_back_05 one float32 ulp apart, the same topology.
  It flipped with `HOUDINI_MAXTHREADS=1` and with `PYTHONHASHSEED` fixed (`tests/t119_w2b/rep_opts/r1-r16`). Same
  cause as spine_smooth (d6a4948): VEX's sin / cos are 1 ulp off in some processes.
- **Fix (ffeb23c):** `det_cossin` moved to `VEX_DET_COSSIN` (spine_smooth's VEX text unchanged, checked). Curl's helix
  (`cos(th)` / `sin(th)`) and Bend's rotation (`rotate()`, as Rodrigues) use it; both effects' random axis
  (`sample_direction_uniform`) is its own mapping on it, with VEX's convention (z = 1 - 2 u.y, phase 2 pi u.x, checked
  in hython). Bend "down" keeps `acos` / `exp`: it never flipped.
- **Bytes moved (eq-base changes):** curl cases by at most 1.3e-7 scene units, bend cases at most 1.8e-6 (a few chained
  ulps), against ea490df (`rep_opts/r1`, `r30`, `b_old` / `b_new`). New eq-base: `tests/t119_w2b/det_base_ffeb23c`
  (git archive ffeb23c, HDA bytes the same). `det_base_d6a4948` is kept.
- **Proof:** 8 hython processes (`rep_opts/r41-r48`): one hash each for curl_axis, curl_phase_random_1,
  curl_radius_ramp_turns_ramp, bend_lock_width, bend_lock_thick, bend_random, bend_start_half_stiffness, bend_negative.
  pytest 1951 passed. `KNOWN_OPTS` in accept_v03 is left as it was (the lead's call).

### v0.3 patch: the crumb lock (t139, 2026-12-07; branch `claude/great-boyd-235471` from 9f7252a; sandbox `tests/t139_crumb_lock/`)

- **Cause:** the region split gives skin to the nearest hair mesh with no regard to its size. Goat `hair_neck_02`:
  7 points, 3 faces, 0.00014 cm2, spine 0.023 cm; 180 cm2 of skin (all floating, 1.1-4.6 cm from it), root box
  7.5 x 8.2 x 5.2 cm, 53,988 strands (half start extras; `start_target` 0 gives 26,994), median 5.98 cm (they run from
  their root to the crumb).
- **Fix:** a crumb is no lock (rule and numbers in `tools/fx/grooming/CLAUDE.md`). No HDA change. Goat: the saved scene
  grows nothing on it at once (941,494 strands); after Detect 68 locks, 968,282, its skin going to neck_14 / 21 / 06 /
  07 / 04 / 22 (+26,788). Under the limit: Goat one piece (this one), Helen none (v01, edited, sh020, sh025, t97, t13).
- **Forehead (not fixed, warned):** a closed crescent with two tips. Detect puts the root on one side edge, the bands
  sweep across it and the spine zigzags (48 cm on a 25 cm piece); 52,364 strands follow it. One spine cannot describe
  two tips. **The user's call (2026-12-07):** it is a mesh error; for a mesh of this shape the user redraws it. No
  tool-side split; the preflight warning stays.
- **Roots off the skin (Goat, Hair Driver only): 38 of 68** (the 39th was the crumb), worst 5.29 cm. Measured on the
  mesh's root edge: it is the model's geometry. 34 of them do touch the skin further along (first at 0.03-0.67 of the
  lock); only 6 have the other end within 0.3 cm, the cases where the end the tool chose could matter (neck_18 / 19:
  root end 0.31 / 0.42 cm, other end 0.01 / 0.04).
- **Checks (head 80ae003):** accept_v03 in full with `--eq-base det_base_ffeb23c`: 178 checks, 0 FAIL, 2 KNOWN
  (i3_option_ramp_share_0_until_half, i4_recook_kink_move_below_tilt), 1 not_here; 7 new `crumb_*` checks. pytest
  2005 passed, 12 skipped.
- Not tested: GUI (panel text, viewport), a Karma render or flipbook (pictures are point projections), publish, shots
  and anim on the Goat.

### v0.3.x the Goat's menus (t147, 2026-12-07; branch `claude/grooming-v03x-goat-menus` from 29d32c2; sandbox `tests/t147_ui_menus/`)

| Item | Trạng thái |
|---|---|
| 1 Viewport menu: Isolate, Hide, Frame (F), Include / Exclude, Flip root, Reset shape on the picked locks | ✅ t147 |
| 2 Lock row: Duplicate (Ctrl+D), Copy / Paste settings, Move to group › | ✅ t147 |
| 3 Group row: Rename (F2), Exclude group, Delete group (drawn deleted, mesh locks to Deleted locks) | ✅ t147 |
| 4 Give settings › Keep the name (tick in the submenu and in the missing lock's Properties) | ✅ t147 |
| Port 091's save path (f9596e4) and rebuild the HDA | ✅ t147 |
| UI fix 1: a group's cell click keeps its fold | ✅ t147 |
| UI fix 2: an edit refreshes the panel in place (no flicker) | ✅ t147 |
| UI fix 3: a drawn lock is named after its group (`<group>_NN`) | ✅ t147 |

- **The user's picks (2026-12-07):** layout A (flat menus with separators, no nested "Lock ›" submenu); Delete group
  deletes its locks, the mesh ones going to a special "Deleted locks" group last in the tree, like Missing locks; Keep
  the name is a tick first in Give settings › (remembered) and in the missing lock's Properties.
- **Built:** rules in `tools/fx/grooming/CLAUDE.md` ("t147"). Every action is one undo step with a result line, no
  dialog. No HDA change for the menus (the state and panel are Python outside the HDA); the HDA is rebuilt for the save
  path only.
- **Checks:** pytest `tests/test_grooming_t147_menus.py` (48) and the full suite green; GUI
  `tests/houdini/grooming/accept_t147_gui.py` on the Goat, secondary monitor, real input: 9 / 9 (`gui/r5`; the first
  run failed m4, F2 opened no editor in Houdini: fixed, see the notes); Goat publish with the new HDA: no "no save path
  set" warning, both USDs byte-equal to 29d32c2's; accept_v03 `--eq-base det_base_ffeb23c`: 178 checks, 0 FAIL, 2 KNOWN (i3_option_ramp_share_0_until_half,
  i4_recook_kink_move_below_tilt, as t139), 1 not_here (i8 GUI); run on a snapshot before the F2 fix in `ui.py`,
  which hython never loads.
- **Not tested:** the viewport menu's items clicked with the mouse (the menu opened by a real right click; its items
  run through `onMenuAction`, as Houdini calls it), Reset shape from the viewport on an edited lock, Copy / Paste onto a
  group in the GUI, publish of a groom with Deleted locks, shots / anim.
- **UI fixes from the user's try (077, 2026-12-07):** (1) a group's Skin / Guide cell click no longer opens the group;
  (2) an edit refreshes in place: the tree keeps its items when its rows did not change, the selection is not set
  again (no scroll back to the lock), and setting rows take their new value on the same widgets; (3) drawn locks
  (and Duplicate / Paste lock) are named `<group>_NN`. Checks: pytest full grooming suite (1428 + new
  `test_grooming_t147_in_place.py`); GUI `accept_t147_gui.py` 13 / 13 (`gui/r17`, new c1, f1 = paints and scroll
  during an edit, f2 = a real slider drag keeps its widget, d1); hython on a Helen copy (`accept_n1/name_check.py`):
  a drawn lock hair_back_21, its duplicate hair_back_22. accept_v02b's `n` step no longer runs (it reads `thick_cm`,
  renamed `depth_cm` before t147): its name check is updated, the script is not. The
  earlier "Houdini exits in f1" was the GUI script's own QTreeWidgetItemIterator (notes). Not tested: the user's own
  flicker as they saw it (the measured refresh repaints nothing now, but their exact action is not known), undo of a
  setting in the GUI, accept_v03 (hython never loads the panel; the adapter changed only the drawn name).

### v0.3.x Measured (083, 2026-12-08; branch `claude/grooming-v03x-measured` from `claude/grooming-v03x-root-area` b3f479e; sandbox `tests/t157_measured_v03x/`, `tests/t156_w1tips/`)

The user split the versions (2026-12-08): making and drawing locks is v0.3.x, sim / export / publish v0.4, so v0.4 W1
Measured (with its pointed tips) ships in v0.3.x. Ported from `claude/grooming-v04-w1-measured-8f3878` (956bad0 split by
hand, then f612d7b 19d5143 63d6ece 89cfd08 ddd5901 00a6dab fd345a0 0cc548f 9dfc5a9); the HDA rebuilt from
`build_hda.py`, `CACHE_NET_VERSION` + `measured-1`.
- **Schema 11** (10 is Territory): a mesh lock's `measured` (`model.Measured`, with its per-station `centre`); 10 -> 11
  changes only the number and an unmeasured lock writes no key. A lock's `motion`, the rig record `rig`, `rig_pending`,
  the bone helpers and the rig mesh stay in v0.4 (its schema moves to 12).
- **Only the artist measures** (the user's pick, "Chi khi bam"): Detect never measures. The lock row menu has Measure
  from the mesh (unmeasured locks of the mesh) and Measure again from the mesh (measured ones), on the lock or the picked
  locks, one undo step; Measure again asks once when it would drop Section edits, a second click on the same locks goes
  on. No offer line yet.
- **Network**: the measured / `mesh_piece` reads, `inject_measured`, `fx_clump_tip` after the clump levels; W1's own
  `hair_wired` switch dropped for t151's `hair_mesh_wired`.

Checks:
- pytest grooming 1544 passed.
- Without Measure, output 1 single-threaded, b3f479e against the port: goat_try, helen_edited, helen_v01 the same
  SHA-1 (`t157_measured_v03x/out/eq_*`).
- accept_v03 `--only territory,scalp_only,crumb`: 37 of 38. `scalp_only_first_draw_splits` (the first drawn lock on a
  scalp alone makes no split: regions_points 0) fails on b3f479e too (`accept_ref`), so it comes with the Root area
  branch, not the port.
- After merging the Root area fix b23f527 (`scalp_only_first_draw_splits`): accept_v03 `--only
  territory,scalp_only,crumb` 38 of 38 (`t157_measured_v03x/accept2`). Against b23f527 without Measure, goat_try and
  helen_v01 give the same SHA-1. helen_edited takes one of two states, 3744df... or 57ccbd..., with both b23f527 and
  the port (each seen giving both). They differ only on lock 59: 22 points move 1.2e-5 cm, hairclump's known rare
  variance on that lock (accept_v03 definition 1).
- Measured Helen edited (`t156_w1tips/out_p1`, the same numbers as v0.4 W1's t6, file for file):
  - The ends meet one point: their spread around their centre is 0.006 cm at the median and 0.035 at worst.
  - Ends to the record's point, p90: 0.007 cm at the median and 0.040 at worst. All 61 locks are under 0.05. back_20
    (flipped) and bang_11 (moved by an edit) are read at their spine's end.
  - Against `tipwidth.py`'s mesh point, 12 hooked or slanted cards are over 0.05 (back_12 0.73), because their point is
    not one vertex.
  - grooming-check gives the same 8 fails and values as on v0.4 W1, with limits unchanged: lock_kink 96.1,
    width_start_off 0.51, width_mid_off 0.465, lock_turned 0.231, lock_outside 0.452, fill_w 0.681, fill_d 2.14,
    section_bare_over_even 0.137. Their causes (the root zone, the filled section against a
    card) are traced in `docs/plans/grooming_v0_4.md` W1 "Round 3" / "Pointed tips" on `claude/grooming-v04-w1-measured-8f3878`.

#### Measure by edge loops (106, t165, 2026-12-09; branch `claude/grooming-v03x-measure-loops-e752f6` from ca15665; sandbox `tests/t165_loops/`)

The user (2026-12-09): "để 2 cách, mặc định đọc theo loop". Two methods, the artist's pick in Settings > "Measure locks
by" (Edge loops default, Samples); each record says which it used (`method`, and `note` when a card fell back).

| Việc | Trạng thái |
|---|---|
| Count clean loop strips (Helen 60 / 61, Goat 64 / 68) | ✅ 106 |
| Loop method, fallback to Samples with the reason, menu + pref | ✅ 106 |
| Tip of blunt cards (`tip_keep`, `MEASURED_LOOP_TIP_SLOPE`) | ✅ 106 |
| Numbers, sheets, byte-equal | ✅ 106 |
| Round 2: tip from the rails (the user's drawing of hair_back_08) | ✅ 106, 14e9248 |
| Round 3: strands on the rails in the HDA (schema 12) | ◐ 106 fill fix committed; Goat hair_top_12 / 34, neck_19 open |
| GUI check of the menu and Properties "Measured by" | ○ |

- **Loop**: a card of quads only whose loops run along it as a chain (`logic.card_rings`): each loop a section, the
  stations re-spaced evenly by arc (`logic.loop_record`). Fallback reasons seen: triangles (hair_bang_18, hair_top_25),
  loops not across the lock (hair_top_09 / 13), loops covering too little (hair_neck_03).
- **Numbers** (ca15665 Samples -> Loop, Measure again on every mesh lock, `t165_loops/out/hair_*_before|after4.json`):
  Helen strands over 60 deg in the last 30 % 2,159 -> 134 (p95 47.8 -> 43.8, max 172 -> 66); hair_bang_05 34 -> 0,
  hair_bang_04 21 -> 0, hair_bang_07 7 -> 0 (p95 94.5 / 74.5 / 46.4 -> 24.4 / 24.2 / 6.8 deg); the Goat 257,912 ->
  27,608 (p95 152 -> 65). Measure: Helen 8.3 s (Samples 7.5), Goat 4.3 s.
- **Hair width near the tip** (u 0.98, width cm, card / hair): bang_05 0.67 / 0.48 -> 0.71 / 0.60, bang_04 0.69 / 0.53 ->
  0.71 / 0.55, bang_07 0.26 / 0.24 -> 0.36 / 0.30. KNOWN trade-off on blunt back cards: the tip keeps width (taper at
  most 0.5 a side per unit), so the hair ends 1-3.6 cm short of the card's vertex (hair_back_08 / 11) and back_08's
  hair at 0.98 is 5.25 cm against its card's 2.87. Tips down to the vertex gave 1,440 over 60 (hair_back_11 1,295).
  hair_base_08 0 -> 134: its card pinches 2.6 -> 0.8 cm between u 0.90 and 0.95.
- **Byte-equal**: helen_edited without Measure and a copy measured by ca15665 (Samples, `work/helen_sample.hiplc`):
  groom_data text identical, record digests identical, output 1 takes the same two states (SHA-1 of P + lock_id)
  with either build, each seen from both (the known hairclump variance, 1 float step on 50 / 5,613 points).
- **Round 2, rails** (the user, 2026-12-09, `t165_loops/user_back_08_shape.png`: the outline is the lengthwise edges,
  the end edge slants to the vertex): past the last loop the path runs through the middle of the plane cuts of the
  card (the rails not yet ended) to the vertex; near the tip, sections from the cuts where the loops lean. after12
  (`out/hair_*_after12.json`, `sheets_r3/`, `sheets_rails/`): Helen over 60 deg 2,390 (Samples 2,159, round 1 134);
  hair_back_08 31 (Samples 564), tip 0.03-0.08 cm from the vertex, width at u 0.98 2.24 / card 2.70;
  hair_back_11 842 (Samples 426, round 1 0), a notch at its end, width 2.48 / card 1.51; fringe 0; the Goat 87,367
  (Samples 257,912, round 1 27,608). Open: back_11's end and the Goat's hair_top_10 / 11, hair_neck_19 / 20.
- Checks: pytest grooming 1626 passed, 5 skipped (`tests/test_grooming_measure_loops.py` new). Not run: GUI (the menu,
  Properties), accept_v03.
- **Round 3, strands on the rails** (lead 105 after the user's "Làm vào HDA", 2026-12-09): a Loop record keeps its
  card's rails as offsets in the spine's frame (`Measured.rails`, schema 12), the HDA lays a strand on them from its
  join to the end edge (`fit_root`, `strand_smooth`, `fx_section` leaves it); a card whose rail strands would bend
  (`logic.rail_turn` over 45 deg) keeps no rails and takes round 1's path. Notes in `tools/fx/grooming/CLAUDE.md`.
  After 105's look at rails8 (hollow, fingers at the tip): a strand lies across the width by the rails' OFFSET, between
  the two chains by its depth, its rails picked once at the middle of the loops; round 1's tip slope back for cards
  without rails. rails10: Helen 134 = round 1, back_08 / 05 and the fringe 0, filled to the card's outline; the Goat
  35,226 (round 1 27,608): every lock within a few strands of round 1 but hair_top_12 1,679 -> 8,455 and top_34
  13 -> 836, which no rail measure tried tells apart from Helen's good cards (list in the notes), neck_19's strays
  (round 1's path) as before, neck_20 back to 0.
  The Goat is out of the done criteria (the user, 2026-12-09: "tạm ko test trên goat nữa, lưới hair mesh ở đó ko
  chuẩn"): its hair cards are not clean, so top_12 / 34 and neck_19 are not followed; Helen is the reference. Density
  on widening rail locks is raised by hand for now (notes).
- **Schema numbers (for the v0.4 lead)**: the v0.3.x line takes `groom_data` schema 12 for the rails (it reaches main
  first). v0.4's rig record (`motion`, `rig`, `rig_pending`), written as schema 12 on the v0.4 branch, MUST move to 13
  when v0.4 takes main in: migration 11 -> 12 (rails, number only) then 12 -> 13 (rig), and its tests' schema asserts.
  Records without rails, Sample records and unmeasured scenes keep their bytes (no `rails` field, no `rail_d` /
  `rail_n` on the spines).

### Note 63: A5 look B built (t128, 2026-12-09; branch `claude/grooming-v03x-a5-rest`; sandbox `tests/t128_a5_rest/`)

The user's pick "B" of the A5 rest boards (via 077): the Properties rows as A, Houdini's folder tabs, the menus and view
tools on one row when wide, tight under 320 px, Houdini's theme with A5's guards.
- Colours: `theme_tokens.py` reads Houdini 22's `pluto_<role>` QApplication properties (`read_pluto`), derives the
  panel's tokens with A5's guards (`derive`: checkedSurfaceFg the best of its own / black / white under 4.5:1; inactive,
  placeholder, meta, label, headerFg 4.5:1; pick, chev, checkedFg, mark and the status colours 3:1) and rebinds the
  palette names in every panel module (`apply`; `ui.apply_theme`). Outside Houdini, or in a Houdini without the
  properties, the MonoFX palette stays as it was. A theme change (`appThemeChanged`) recolours the open panel. In
  Houdini's theme the fonts are Houdini's own (Source Sans Pro, values in Source Code Pro).
- Properties: the head (title, Kind / Group / Shape / Effects as right-aligned keys), Hidden / Flip root / Exclude from
  hair as checkboxes with Reset shape, then four folder tabs, Settings / Measured / Effects / Advanced. One page shows at
  a time; the last one picked is view state (panel prefs `props_tab`), never in `groom_data`. Every page is built, so a
  value edit still updates in place (t147). Setting rows: name right-aligned on the label column (150 px, 108 compact),
  the value field before the slider, the source in a column of its own when not compact.
- Lock rows: the strands count first (a group: the sum of its locks that grow hair), the lock count in the tooltip, a
  grows-hair icon at the right edge (Houdini's SCENEGRAPH active icons, Lucide power / power-off outside Houdini).
- Tight (under 320 px of layout width: 320 at UI 1, 480 px at 1.5): counts and words go to the tooltips, levels indent
  8 px, Locks / Effects / Help sit behind "…", the asset name hides, the effect editor's rows put their name above.
  The panel's minimum width is 260 px (it was 400).
- Checks: pytest `-k grooming` 1,573 passed (new `tests/test_grooming_a5_look_b.py`); offscreen grabs 300 / 400 / 760 /
  1100 at 1 and 1.5, lock / group / guide, MonoFX palette and Houdini's Default and Polar Bear (`grabs_b/`, no overflow);
  contrast 25 new pairs ("MONO Grooming A5 B"), all pass. No hython accept step reads the panel.
- GUI, real input (the user's go via 077, 2026-12-09; sandbox `t128_a5_rest/a5b_gui.py`, `gui_b/s1`, `gui_b/s15`):
  7 of 7 at UI 1.0 and 1.5 on the secondary monitor. The panel's background sampled live is the theme's (#2d2d2d,
  Default), the four tabs show one page each and the pick is remembered (not in groom_data), Hidden clicked twice is
  one undo step each, 0.35 typed into Clump's field (left of its slider) is one step, the row reads its 534 strands and
  grows, and the docked panel at 278 / 418 px goes tight (indent 7 / 11, "…" opens Locks / Effects / Help) and back.
- `accept_v03_gui.py`'s p-steps drive the B3 panel (`_fx_stack`, `_fx_tab_buttons`), which A5 replaced: they raise
  AttributeError on this branch (seen in t128 `gui/full`), so its p10b was not the check. Ported to A5 (t128): the
  Locks / Effects tabs are each row's Skin / Guide cells, effect rows are tree items (`stack_key`; eye column,
  name), solo is Alt+click on the eye, opacity is Properties' Opacity row, Paint and Edit points come from the Tools
  menu. Its helpers checked offscreen with real mouse events on the tree; the GUI run waits for the user's go.
  GUI run (t128 `gui_a5/s1`, `s15`, the user's go 2026-12-09): p01-p11 pass at UI 1.0 (22 checks) and at 1.5 but
  for p10b's folder tab Advanced (a click landed on Measured) and its tight check (the 398 px pane stays tight at
  1.5: the check now expects that); s0_setup at 1.5 still wants 401 px of a 398 px pane; p13 passes. Open: p12
  (F2 / Del after Edit points went to Houdini: "Set Keys on All Channels") and s14-s18 (Edit points ran but a
  double-click on the hair picked no lock, then R left the state): Edit points' picking is 083's area.
  Sliders are grabbed on their handle's style rect (`slider_point`): at 100% x = width missed it.
  UI 1.5 fixed (t128, 1ca7345 + c53e5d2): the panel asked 401 px (version field and Publish beside the icons,
  399 px) and Properties scrolled sideways (setting rows 353-381 px; the Measured page's two columns of real
  names by 119 px, which moved the folder tabs: the click on Advanced landed on Measured). Tight now stacks
  Publish under the icons and each setting's name above its field, Measured is one wrapped column, an effect's
  reason wraps. Rerun at 1.5: s0_setup (minimum 351 px) and p10b all pass, no sideways scroll on any page.
  Font fix checked live: a5b_gui s7, the panel named `QT_Feel`, every role at its size (title 20, body 14, small 13,
  caps 12 at UI 1.0), 8 of 8 with the look B steps.
- Seen live, not from look B (t127's live grab has it too): in GUI Houdini the role sizes of labels did not show (the
  Properties title "hair_back_04" drew at body size); offscreen they did. Cause (t128 probe, `gui_b/probe`): Houdini
  renames a docked Python panel's root widget `QT_Feel`, so every `QWidget#GroomingWindow ...` rule matched nothing
  live (every label at Houdini's 12 px; the window background and theme fonts never applied either). The sheet is now
  scoped by a property (`ui.ROOT`, `QWidget[monofxPanel="grooming"]`). Offscreen grabs before / after differ only in
  the folder tabs, now at their own 14 px (the generic 16 px rule, more specific with an id, had hidden it offscreen).
