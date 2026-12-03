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
- **Solo**, as in Guide Process: while any effect is soloed, only soloed effects run. This is a view state, like
  isolate: not saved, never published.
- **View.** "Show influence" colours the strands by `w` for the selected effect (Guide Process › Visualize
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
- **Orphans.** An effect scoped to locks keeps ids of locks that went missing, as density layers do. A lock that
  becomes an orphan keeps its own overrides, which the base effects read.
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
- The publish refuses to go ahead while an effect is soloed or turned off only for the view: the stack published
  is the one saved, never a view state. This is the same rule as hidden locks: the warning sits beside the
  button, and a second click goes on.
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
