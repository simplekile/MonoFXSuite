# MONO Grooming v0.4: Anim mesh and hair rig (decisions 2026-12-04 / 05; full plan 2026-12-07)

The first part of this file ("Why", "Decided", "Order") holds the user's decisions from the conversation with the lead
(session 044). They are the contract and are not re-decided below. The full plan follows from section 0 on, written
2026-12-07 from origin/main 630486b (v0.3 merged, PR #81). Its open questions are gathered in "Picks for the user" at
the end; nothing that depends on them is built before they are answered. This file is documentation only: no feature
code and no HDA build. Process as in `grooming_v0_3.md` (spikes, design, build, independent check, User look).

## Why (the user, 2026-12-04)

Using the modelled hair-card mesh both to grow the hair and to animate it is not workable: the groom is edited
after Detect, and the modelled mesh's topology is often poor and gets remade anyway. v0.2b's shot deform follows
each lock's animated modelled piece, and its mesh locks' roots leave the animated scalp (74 / 69 lock-frames over
0.1 cm on sh020 / sh025, worst 1.40 cm, unsigned distance; `grooming_v0_2.md`, known limits). Converting every
lock to a drawn lock was ruled out: the hair would ride the head rigidly and lose the anim department's motion.

## Decided

- **Direction C.** The made mesh (B7' item 14: one tube per lock, made from the lock as its hair grows) becomes
  the mesh rigging / anim / sim work on, replacing the modelled cards downstream. The root zone of every lock
  follows the animated scalp (the idea of "root-zone part two"); the rest follows the animated made mesh. Locks
  that need a real simulation can go to Houdini's own hair sim instead (B), per lock.
- The made mesh's topology must stay stable when a lock is edited after the rig is made (same points, same order),
  so anim already done does not break.
- **Bones.** Each lock gets a joint chain along its guide, and its made mesh is skinned to it.
  - Export **both USD (UsdSkel) and FBX**.
  - **A separate hair rig**: one root bone the rigger parents to the character's head bone; the tool needs no
    knowledge of the character rig.
  - **Two layers, Auto-Rig Pro style** (checked against Helen's rig publish v015, ARP: controls `c_*`, deform
    bones without prefix, side suffix `.l` / `.r` / `.x` last, numbers before the side, e.g. `c_subneck_1.x`):
    controls `c_hair_bang_05_01.l` ..., deform bones `hair_bang_05_01.l` ...; root `c_hair_root.x`. The side comes
    from the lock root's position on the head (left / right / centre). Helen's hand-made hair bones
    (`Ctrl_HairBangA.l`, `CtrlHairBackH.r`, Blender's `.002` numbering, parented to `head.x`) do not follow ARP.
  - **Bone count per lock**: from the lock's length (as handles: one per ~8 cm, 4-12), frozen at the first export
    and independent of the handles afterwards.
  - **Bone names frozen at the first export**: renaming a lock keeps its bones' names; renaming bones is a
    separate command with a warning.
  - **An end joint per deform chain in USD / FBX** (`hair_bang_05_end.l`): joints there are points with no tail,
    so without it the last segment's length and direction are lost (Blender's FBX "Add Leaf Bones" does the same).
    No skin weight, no `c_` control. Opened in Blender it is dropped and the last bone's tail takes its place.
- **Every lock becomes self-contained after Detect** (the user, 2026-12-04): a conversion step measures each mesh
  lock's card once (width, thickness, twist and the section's outline along the lock) and stores it in the lock, which
  then no longer depends on the modelled card (a drawn-lock-like lock with its own guide and section). The Section
  default is "Measured" (that stored section, editable like any shape); strands spread in it as S4's map does. The
  modelled cards are not needed downstream (the made mesh serves rig / anim, decided above); the earlier objection to
  converting locks (losing the hair's shot motion) no longer holds because the shot reads the animated made mesh.
- **When bones are made** (the user, 2026-12-04): no separate "generate bones" button. **Publish** makes the
  hair rig (USD + FBX) with the groom and the made mesh, every version. The first publish builds each lock's chain
  from its guide at rest and freezes names and counts; later publishes re-place the bones on the edited guides at
  rest with the same names, counts and order. New locks get chains at the next publish; a deleted lock's chain is
  reported as gone. A **viewport toggle shows the chains** that would be exported (beside Guides / Mesh, bone names
  on hover; display only), and the panel lists before a publish which chains are new, frozen or gone.
- **Group bones** (the user, 2026-12-04): one control bone per lock group, `c_<group>_grp.x` (e.g.
  `c_hair_bang_grp.x`), between `c_hair_root.x` and that group's chains, at the group's roots, at rest with no
  rotation; control only, no deform. Anim moves a whole group with it, then single locks.
- **The shot reads the animated made mesh** (the user, 2026-12-04): each lock's tube per frame gives its spine (ring
  centres) and its section (width, thickness, twist from the rings). It takes any motion (bones, bone-chain sims,
  cloth / Vellum on the mesh, hand sculpts) and matches how Monos anim publishes geometry today. The topology must
  be the one the tool exported. Reading animated joints instead is a later option (lighter files, crowds). Roots
  follow the animated scalp as decided above.

- **Matching the animated made mesh to the locks: by a UV map of its own** (the user, 2026-12-04). Each made mesh
  carries a UV map `groom_id` that only matching uses (apart from the texturing UVs), each lock in its own cell of a
  grid, cells never overlapping; inside a cell u runs around the tube and v along it, so a point's UV says its lock,
  its ring and its place on the ring. The shot matches point by point through it, so a rig or anim that renames,
  regroups, joins tubes into one mesh or reorders points still matches. A `lock_id` attribute rides along as a
  fallback. What still breaks, and is reported per lock (that lock stays at rest): a changed point count of a tube,
  a re-unwrapped `groom_id`, two locks on the same cell (a lock copied or mirrored in Blender with its UVs). Anim USD
  caches points only by default, so either the hair mesh's anim publish writes UV maps (the Include row) or the
  match is made once on the rig publish and stored as a point-order table; to decide with a test. To check first:
  Blender 5.2 keeps a second UV map and a custom attribute through rigging and the USD export.

- **Spike before the shot flow: cache or Houdini Procedural: Hair** (the user, 2026-12-05). Today there is no shot cache
  step: a stock File Cache on output 1 (bgeo.sc ~20 MB, ~1.1 s a frame), while the MonoFX Loader already reads per-frame
  USD caches at `02_fx/groom/publish/vNNN/<instance>/<shot>_groom.####.usd` as value clips. Lead's baseline: a "Cache
  shot" button in the Output tab writing exactly there (with `publish_meta.json`, the anim publish's frame range,
  background or farm). Compare on Helen sh025: (a) that full cache; (b) Houdini Procedural: Hair (LOP) deforming the
  rest groom by the animated skin at render time; (c) a per-frame cache of the guides only, the full hair grown at
  render. Measure disk per frame, render time, match against (a) (our locks follow the made mesh / bones, not the
  skin; our effects and sections are not stock hairgen), motion blur, viewport, the farm. Then pick the shot flow.

## Order (the user, 2026-12-04)

1. PR #64 (v0.2b) merged to main, then a release. **Done** (2026-12-07): release v0.1.49 ships v0.2b and v0.3
   (https://github.com/simplekile/MonoFXSuite/releases/tag/v0.1.49).
2. v0.3 closed: its independent check (t113) and the user's look.
3. v0.4 (this file) planned in full and built.
4. A production pilot after v0.4: one real character, one artist, a few shots, groom -> publish -> rig / anim ->
   lighting. Before v0.4 the pilot would still meet the roots leaving the scalp in shots.

---

# Full plan (2026-12-07)

Sources read for this plan:
- the decisions above (the contract);
- `grooming_v0_3.md`: the process (spikes, waves, independent check, the user's look, `accept_v03.py` with
  `--eq-base`, KNOWN entries), "Not in v0.3", the fix round's "Not in this round", the handoff block, the user's call
  on t113 blocker 2 (waived for v0.3, v0.4 must meet it), and 076's "Note 63: A5" blocks on branch
  `claude/grooming-ui-redesign-061de8`;
- `grooming_v0_2.md`: the shot deform (B-3), root-zone parts one and two, the known limits of v0.2b, B7' item 14;
- `grooming_v0_1.md` and `tools/fx/grooming/CLAUDE.md` (outputs, publish, partial cook, shot deform, made mesh);
- the root `CLAUDE.md`: the Blender add-on's anim USD publish, rig publish, and the MonoFX Loader's groom clips;
- `build_hda.py` (`made_mesh`, VEX_DRAWN_CARDS) and the add-on's `anim_usd_cache_paths.uv_primvar_names`.

## 0. Where we start

- **Made mesh (B7' item 14, v0.3 section shapes).** `made_mesh` -> `MADE_MESH` builds a closed tube for every lock
  from its edited spine: one ring per spine point (48), `mesh_sides` points a ring (8 oval by default, 4 box, 2 ribbon),
  or, for a reshaped Section, the rays its outline needs (`fx_sec_rays`, up to 128). Prims carry `card_lock`,
  `card_drawn`, `name`; points `piece`; vertices `uv`. Output 2 "Mesh" is that mesh with `N`; Publish writes it to
  `<asset>_grooming_mesh.usd` (`/groom_mesh/<lock name>`). **Its topology is not stable today:** the number of points a
  ring follows the Section shape and the `mesh_sides` menu, so a Section edit changes the point count. Nothing
  downstream uses it for anim yet.
- **Shot deform (v0.2b, B-3).** Output 1 follows each lock's ANIMATED MODELLED piece (input 2) through `piece_fit`
  (Kabsch per place along the piece) with root-zone part one (one rotation per strand). Its known limits, not moved:
  mesh locks' roots over 0.1 cm (p95) off the animated scalp on **74 / 69 lock-frames of sh020 / sh025**, worst
  **1.40 cm** (unsigned); t113 blocker 2 (sh025 frame 30 with a Curl: +0.1316 cm against 0.1 on the t56 measure),
  waived for v0.3 only. Root-zone part two (roots from the animated scalp, input 4) was tried and set aside
  (2026-11-24): the fringe flared (first 35 % of a strand up to 2.25 x rest against 1.45), +12-19 % a frame.
- **Shot output.** No shot cache step: a stock File Cache on output 1 (bgeo.sc ~20 MB, ~1.1 s a frame on Helen). The
  MonoFX Loader already reads per-frame USD caches at `02_fx/groom/publish/vNNN/<instance>/<shot>_groom.####.usd` as
  value clips after the graft (`groom_topology`, `groom_unanimate`, spike S3 of the loader), with motion blur.
- **Blender side.** The add-on's anim USD cache is its own writer (`anim_usd_cache_mesh_writer`), not `wm.usd_export`:
  points per frame by default; the Include row adds UV maps (face-varying, default time; the render-active map named
  `st`, every other map keeps its name, `uv_primvar_names`) and normals. It writes no custom attribute, so a `lock_id`
  point attribute would not reach the shot through it. Rig publish writes a cleaned `.blend`
  (`02_rigging/<task>/publish/vNNN/<asset>_rig_publish.blend`, one publish collection with an armature).
- **Panel.** Session 076 is rebuilding the panel to design A5 (the user's pick, 2026-12-07): one Layers panel, a lock
  is a layer row (eye, chevron, [Skin] [Guide] cells, name, strands, grows-hair icon), a picked cell's stack opens as
  sub-rows, Properties to the right (under the stack below 400 px), menu bar, view bar, action bar with Publish
  (`kit/tree.py`, `kit/marks.py`, `kit/bars.py`, `kit/tokens.py`). Every v0.4 UI piece below is written against A5
  and waits for 076's rebuild to merge.

## 1. Scope

In v0.4:
1. **Measured conversion** (note 42): each mesh lock's card measured once into the lock; Section "Measured".
2. **Rig mesh with stable topology**: the made mesh exported for rig / anim, ring and side counts frozen per lock,
   UV map `groom_id`, point attribute `lock_id`.
3. **Bones**: a chain per lock, two ARP layers, group bones, end joints, names and counts frozen at the first publish,
   rename-bones command, the viewport chain toggle, the pre-publish list.
4. **Export at Publish**: hair rig as UsdSkel and FBX, rig mesh skinned, `rig_map.json`; a Blender add-on step that
   sets the two layers up on import.
5. **Shot reads the animated made mesh**: matching by `groom_id`, spine and section per ring per frame, roots on the
   animated scalp, per-lock report; the shot cache flow picked by spike S-SHOT.
6. **Per-lock fallback to Houdini hair sim** (decision B): a lock marked for sim takes its motion from a sim of its
   guide instead of the made mesh.
7. `accept_v04.py`, grooming-check metrics for the shot, an independent check, the user's look, a release.

## 2. Not in v0.4

- Reading animated joints instead of the mesh (lighter files, crowds): a later option, as decided.
- ARP features past the two layers: IK, stretch, spline IK, bone shapes beyond one default, squash. The rigger adds
  them on the published rig if wanted.
- Automatic skin weights other than the chain's own (section 5.3); weight painting in Houdini.
- Editing the rig mesh's topology by hand, or re-unwrapping `groom_id`: both break matching by design (reported).
- Clumps across locks, animated effects, shot-time gravity / wind (v0.3's list).
- Unreal export, Maya (dropped from the suite), several characters in one grooming node (instances stay the loader's).
- A built-in Vellum hair sim setup (only the hook, unless the user picks otherwise: pick P11).
- v0.3.1's design items not done by 076 (Show influence, Pen lock, Move lock, shading preview...).
- Body collision for the made-mesh path (the anim department's mesh already carries what anim did).

## 3. The flow end to end

```
Houdini, grooming scene                         Blender                          Houdini, shot
Detect -> locks measured (W1)                   Import MONO hair rig (W4)        loader: anim of the rig mesh,
Publish vNNN (W4):                                FBX (or USD, pick P4)          animated scalp (body anim)
  groom USD (as today)                            c_hair_root.x -> head bone     grooming node, shot mode (W5):
  rig mesh USD + FBX (W2): groom_id, lock_id      controls drive deform bones      match by groom_id (or table)
  hair rig: UsdSkel + FBX (W3), end joints      rig publish (.blend, as today)     spine + section per ring
  _grooming/rig_map.json: names, counts,        anim -> anim USD publish of        roots from the scalp
    rings, sides, point-order table, cells        the rig mesh (Include UVs?)      locks marked sim: sim guides
                                                                                 cache per S-SHOT -> loader clips
```

The groom stays static at rest in the asset publish. Only the rig mesh moves in anim; the hair is rebuilt from it in
the shot.

## 4. Spikes (phase 1; all can run side by side)

Each spike is headless (hython / `blender -b`) unless it says otherwise, on copies in its sandbox folder; the sandbox
`project_helen` is read-only and nothing is written under `D:/Dropbox/...`. Each ends with a block in this file: the
numbers, what they decide, what was not tested.

### S-UV: does Blender 5.2 keep `groom_id` and `lock_id` through rigging and export? (t130)

- **Question.** A rig mesh with two UV maps (`uv` for texturing, `groom_id`) and an int point attribute `lock_id`:
  do they survive Blender 5.2's FBX import, skinning to an armature, the operations a rigger does (join with another
  mesh, separate by loose parts, rename objects, apply transforms, add an Armature and a Corrective Smooth modifier,
  Sort Mesh Elements random), and each export: FBX, `wm.usd_export` (model / rig), the add-on's anim USD cache with
  and without Include UVs, and the rig publish `.blend`?
- **Method.** Houdini writes a test rig mesh of Helen (61 locks, 8 sides, 24 rings; written by a spike script from
  output 2, not the HDA) as FBX and USD. A `blender -b` script runs each operation alone and in sequence, then each
  export; a hython script reads every result back and matches its points to the source through `groom_id`
  (cell -> lock, v -> ring, u -> side) and through `lock_id`.
- **Number that decides.** Per path: share of points whose `groom_id` lands in the right lock, ring and side
  (UV within 1e-5), share with the right `lock_id`, and whether point order is kept. `groom_id` is the match if it is
  100 % on every path the anim department uses (FBX import, skin, join / separate / rename, anim cache with UVs);
  any path under 100 % is named, and the plan's matching rule (section 5.5) lists it as a reported break.
  Expected from the code: the anim cache writes no `lock_id` (no custom attributes), so `lock_id` survives only in
  the rig publish `.blend` and `wm.usd_export`; the spike says so with numbers either way.
- **Also measured.** Whether FBX import keeps the second UV map's name; whether `groom_id` stays non-render-active
  (the render-active map becomes `st` in the anim cache); file size of the anim cache with UVs against without.

### S-ORDER: anim USD with UVs, or a point-order table stored at rig publish (t131)

- **Question.** The shot needs to know which animated point is which rig-mesh point. Two ways: (a) the hair mesh's
  anim publish writes UV maps (Include UVs) and the shot matches through `groom_id` every time; (b) the match is made
  once on the rig publish (where `groom_id` and `lock_id` are present) and stored as a point-order table
  (per mesh prim: source point index for each point), and the anim cache stays points only.
- **Method.** On S-UV's rigged test mesh, keyed on 3 bones for 48 frames: anim cache (a) with UVs, (b) points only.
  For (b), a table from the rig publish `.blend` (read by hython from a `wm.usd_export` of it, or by `blender -b`).
  Then the cases the anim department makes: nothing changed; mesh prims renamed; tubes joined into one mesh; a tube
  separated; points re-sorted after rig publish (Sort Mesh Elements in the anim file on a local override); a lock
  copied / mirrored with its UVs; one tube's point count changed.
- **Number that decides.** Per case: (a) and (b) each give right / reported / WRONG-silent. A way with any
  WRONG-silent case is out. Cost: disk per frame and the anim publish's time with UVs against without on Helen's rig
  mesh (UVs are written once, at default time, so expected under 2 %); match time in hython per frame (target under
  0.05 s for 61 locks). Recommendation rule: (a) when its silent-wrong count is 0 and its disk cost under 5 %; (b) as
  the fallback when a publish has no `groom_id` (pick P5).

### S-SHOT: the shot flow, full cache against Houdini Procedural: Hair against guides only (t132; the user's spike, 2026-12-05)

- **Question.** As decided above: (a) a full per-frame USD cache written by a "Cache shot" button in the Output tab
  to `02_fx/groom/publish/vNNN/<instance>/<shot>_groom.####.usd` with `publish_meta.json` (the anim publish's frame
  range; background or farm); (b) Houdini Procedural: Hair (LOP) deforming the rest groom by the animated skin at
  render time; (c) a per-frame cache of the guides only, the full hair grown at render.
- **Method.** Helen sh025 (the sandbox copy), frames 1-60, the v0.3 groom with a Curl on the back locks. (a) through
  today's output 1 deform written as USD (the made-mesh deform is not built yet; the cost and size are of the same
  order); (b) and (c) with SideFX's stock nodes as documented for Houdini 22 (the spike reads the help pages first).
  Each read by the MonoFX Loader into a lighting scene and rendered with Karma XPU at the project's format.
- **Numbers that decide.** Disk a frame; write time a frame; render time a frame (median of 5 frames, same machine,
  quiet); match against (a): p95 and max distance of strand points (same strand ids, every 20th point), and how many
  locks differ in shape (Curl turns, Section); motion blur present and right (velocity or time samples); viewport
  draw time in /stage; whether it runs on the farm as Monos sends jobs today. The pick goes to the user (P6) with
  these numbers; lead's rule for the recommendation: a lighter way is recommended only if its match is p95 under
  0.1 cm and max under 0.5 cm against (a), effects included, and its render time under 1.3 x (a). Expected: (b)
  follows the skin, not the made mesh, and does not reproduce our effects; (c) needs our own procedural at render.
  The spike says whether that expectation holds.

### S-SKEL: UsdSkel and FBX out of Houdini 22, into Blender 5.2, with ARP names (t133)

- **Question.** Which Houdini 22 nodes write the hair rig as UsdSkel and FBX (KineFX: skeleton from points, Joint
  Capture / capture by chain, ROP FBX Character Output; the LOP side for UsdSkel), and does Blender 5.2 read back:
  bone names with dots (`c_hair_bang_05_01.l`), the end joints, parent order, rest pose, skin weights, bone roll?
  USD prim names cannot hold a dot: UsdSkel joint paths must be valid identifiers, so the names go either into the
  Skeleton's `jointNames` (display names) or are encoded; the spike finds which Blender reads.
- **Method.** A 3-lock test rig (one per side, 6 bones each, group bones, root), then Helen's 61 locks. Export both
  formats; import in `blender -b` (FBX: with and without "Ignore Leaf Bones"; USD: Blender's UsdSkel import); read
  names, parents, heads / tails, weights; pose `c_hair_root.x` and one control 30 deg in both apps after setting the
  controls up (S-SKEL's own small Blender script, the prototype of W4's import step), compare the deformed points.
- **Numbers that decide.** 100 % of names exact after import (or a written, reversible encoding for USD); end joints
  present in both files and dropped on Blender's import (the last bone's tail at the end joint within 0.001 cm);
  weights max difference 1e-4; rest points within 0.001 cm; posed points Houdini against Blender within 0.01 cm.
  Also: Houdini's FBX bone axis against Blender's (Y along the bone), so the roll rule in 5.3 holds in both.
  Which file the rigger opens is the user's pick (P4) on these numbers.

### S-ANIM: test anims for the shot, since no animator has animated a made mesh yet (t134)

- **Question.** v0.4 is checked on sh020 / sh025 before any real anim of a rig mesh exists. Can we make anims of the
  rig mesh that carry the shots' real motion?
- **Method.** (1) Transfer: each lock's rig-mesh tube moved per frame by v0.2b's own `piece_fit` of its modelled piece
  (the motion the anim department gave the cards), the scalp from the body anim (input 4). (2) A Blender-made anim: the
  S-SKEL rig parented to Helen's head bone in a copy of her rig publish, the head anim of sh025 copied onto it, a few
  hair controls keyed by hand (a swing of the bang group, a single back lock), published with the add-on's anim USD
  cache (frames 1-60).
- **Number that decides.** (1) is usable if each tube's ring centres are within 0.1 cm (p95) of the piece's own
  `piece_fit` centreline per frame; (2) if it publishes and reads back with the same point count per tube.
  These anims are the acceptance's inputs (pick P12); a real anim from an animator is the pilot's.

### S-ROOT: the root zone on the animated scalp, with the made mesh carrying the rest (t135)

- **Question.** Part two failed in v0.2b because the scalp-carried root zone fought a piece-carried strand (fringe flare
  2.25 x). With the made mesh carrying the strand, does a root zone taken from the animated scalp, blended into the
  tube-carried rest, keep roots on the scalp and the fringe from flaring?
- **Method.** On S-ANIM's transfer anim, a VEX prototype: each strand root bound to its scalp prim and its
  barycentric place at rest; the strand point at `s` (cm along the strand) = mix(scalp-carried, tube-carried,
  smoothstep(Z0, Z0 + Zb, s)) with Z0 / Zb at 1.5 / 1.5 cm, 1 / 2 cm and 10 % / 10 % of strand length.
- **Numbers that decide.** Roots over 0.1 cm off the animated scalp: 0 lock-frames; strand stretch in the first
  35 % at most 1.45 x rest (part one's value); joint turn in the root half at most 30 deg on sh025 (s6's limit);
  frame-to-frame 1.4 x (s6). The zone sizes that meet all four go to the user as pick P7; if none meets them, the
  spike says which fails and the lead brings it back before W5 starts.

## 5. Design of each part

### 5.1 Measured conversion (note 42)

- After Detect, each mesh lock's card is measured once at K stations along its spine (K = the lock's spine points,
  48): width, depth, twist, and the section's outline as polar radii at 32 angles about the spine (the S4 map's
  input), scaled to width / depth. Stored in the lock (`Lock.measured`: stations, width, depth, twist, outline),
  SCHEMA +1 with migration.
- Section default for a mesh lock becomes "Measured": that stored section, editable like any shape (keys along the
  lock, per-handle factors, Width / Depth ramps); strands spread in it by S4's area map, as drawn locks do. The fit to
  the modelled card (`fit_to_lock`) is no longer used for a measured lock: the lock reads only its guide and section.
- The modelled mesh stays an input for Detect, Update regions and the "Source mesh" overlay; a measured lock grows
  the same with input 1 unwired (a check).
- **Old scenes** (v0.3) open byte for byte: nothing measures on open. How they get measured is pick P1.
- **The groom moves on conversion, by design** (grooming is not in production): the numbers to keep are hair inside
  its made mesh and grooming-check's limits, not the bytes (section 7, items 2-3).
- Panel (A5): the Guide cell's stack has the Section effect at the bottom (A4 / A5's "Base shape" folder > Shape);
  its Properties' shape chooser gets "Measured" first, with "Measured on <date> from <piece>" as meta text. A lock row
  context menu has "Measure again from the mesh" (one undo step; it drops the lock's Section edits only after a
  warn line in the action bar and a second click, the publish-risk pattern).

### 5.2 Rig mesh with stable topology

- The exported made mesh (the "rig mesh") is built by its own node from the same spine and section as `MADE_MESH`,
  but with **frozen counts per lock**: R rings and S sides, set at the first publish and stored (with the bones,
  section 5.4); the section is resampled onto S rays, the spine onto R rings, whatever the shape or `mesh_sides`.
  Defaults are pick P9 (recommended 8 sides, 24 rings). The display's made mesh keeps today's look and counts.
- Point order: lock by `lock_id`, then ring root to tip, then side from the section's +width axis counter-clockwise
  seen from the root; caps by a fixed fan. Deterministic across processes (v0.3's lesson: VEX `sin()` and
  `spine_smooth` once gave run-to-run differences; the check runs the build twice in two processes).
- `groom_id` UV: a grid of square cells, cell index = a frozen slot per lock (not the lock id: ids are never reused
  and would leave the grid sparse), 1 % gutter; u around the tube (0..1 in the cell, the seam duplicated as UV
  vertices), v root to tip. The texturing `uv` is today's vertex `uv`. Point int `lock_id`, prim string `name`.
- A new lock takes the next free slot; a deleted lock's slot is never given to another (like lock ids). Rename,
  regroup, effects, Influence, density, handle edits change positions only.
- Output 2 stays the display's made mesh for the Mesh view and old publishes; the rig mesh is output 3
  ("Rig mesh") so output 2's bytes do not move (pick P1 covers old scenes).

### 5.3 Bones

- **Chain per lock** along its guide at rest: N joints from the lock's length (one per ~8 cm, 4-12) at the first
  publish, frozen after (pick P14 for a lock that grows much longer); later publishes place the same N joints at
  equal arc length on the edited guide. The end
  joint `hair_<lock>_end.<side>` at the tip (USD / FBX only).
- **Names (decided):** deform `<lock name>_NN.<side>`, controls `c_` + the same, e.g. `hair_bang_05_01.l` /
  `c_hair_bang_05_01.l` (Helen's lock names start with `hair_`; a lock name without it gets `hair_` in front); group bones `c_<group>_grp.x`; root `c_hair_root.x`. Side from the
  root's position on the head: left / right / centre. The centre band and the axis are pick P8; the side is frozen
  with the name.
- **Hierarchy:** `c_hair_root.x` > `c_<group>_grp.x` (at the group's roots' centre, no rotation) > each lock's control
  chain; each deform bone mirrors its control (in Blender by Copy Transforms, set up by W4's import step; in the
  exported files both chains carry the same rest pose, and deform bones are parented to their controls so a file
  opened without the import step still moves).
- **Roll:** Y along the bone (Blender's), Z toward the lock's depth axis outward from the scalp (pick P15),
  so a control rotated about X bends the lock across its width as an animator expects.
- **Skin weights:** each rig-mesh ring weighted to the two deform joints around its arc length, linearly; caps to the
  ring they close. No other influence. Deterministic.
- **Frozen record** (`rig_map`): per lock: slot, side, names, joint count, R, S, the first version, and gone flag.
  Where its truth lives is pick P2 (recommended: the last publish's `_grooming/rig_map.json`; the scene keeps a copy
  and Publish refuses with a line when they disagree).
- **Renaming:** renaming a lock keeps its bones' names. "Rename bones..." (lock row context menu) is its own command:
  a warn line with icon and word ("Renaming bones breaks anim that keyed them"), a second click does it, one undo step,
  recorded in `rig_map` (old -> new) so the next publish's notes list it.
- **Gone chains:** a deleted or excluded lock's chain is reported as gone at the next publish; what the export does
  with it is pick P10.
- **Viewport chain toggle (A5):** a "Bones" toggle in the view bar beside Guides / Mesh: draws every chain that would
  be exported (frozen ones from the record, new ones from the guide), joints as small spheres, the bone in the lock's
  colour; hovering a joint shows its name in the HUD's info row. Display only: no undo step, output 1 / 2 / 3 untouched
  (a check).
- **Pre-publish list (A5):** clicking Publish while the chains changed opens, in the action bar's place, a review
  strip (no modal): counts "12 new, 47 frozen, 2 gone, 1 renamed", a "Show" button that filters the Layers panel to
  those locks (lock rows get a small chip New / Gone / Renamed after the name, meta colour, icon + word for Gone as the
  warn rule says), then Publish again to go on. Lock row Properties (Guide cell, Section folder) show "Bones: 6,
  frozen at v003" as meta text.

### 5.4 Export at Publish

- Publish writes, beside today's files, in `04_grooming/publish/vNNN/`:
  `<asset>_grooming_rig.usd` (UsdSkel: Skeleton with the two layers, the end joints, `jointNames` if S-SKEL keeps
  them; the rig mesh bound with `primvars:skel:jointIndices / jointWeights`, its `groom_id` and `st`, point `lock_id`),
  `<asset>_grooming_rig.fbx` (the same skeleton and skinned rig mesh), and `_grooming/rig_map.json`
  (names, counts, slots, R / S, the rig mesh's point-order table per lock, schema version).
- All through `logic.StagedFiles` (temp names, renamed last, nothing half done; the USD of the groom renamed last as
  today). The first publish freezes the record; a later one re-places and checks it.
- **Blender add-on (W4b):** "Import MONO hair rig" in the Rig panel: picks the FBX or USD (pick P4), imports,
  sets `use_deform` off on `c_*`, Copy Transforms deform <- control, a default bone shape on controls, the rig mesh's
  Armature modifier, and asks for the head bone to parent `c_hair_root.x` to (a bone picker, default `head.x`). It
  re-imports onto an existing rig: same names keep their keys; new chains are added; gone chains handled per P10.
  bpy-free logic in a module with pytest; checked with `blender -b`.

### 5.5 The shot reads the animated made mesh

- **Inputs** of the grooming node in a shot: input 2 the animated rig mesh (the hair's anim publish), input 4 the
  animated scalp (body anim), as today's slots. Which node runs this is pick P13 (recommended: the same node, shot
  mode, the decided "Cache shot" baseline).
- **Match** (rest, once per input change): every animated point to (lock, ring, side) through `groom_id`; where no
  `groom_id` is present, through `rig_map.json`'s point-order table (pick P5). Per lock, reported and left at rest
  (moving with its root zone only), the rest of the groom unaffected: a changed point count of its tube, a
  re-unwrapped `groom_id` (a cell's points not on its R x S grid), two tubes on one cell, a point outside every cell.
  One line in the panel and a list in the node's info ("3 locks at rest: hair_back_04 point count 384 -> 352 ...").
- **Per frame, per lock:** ring centres -> spine (R points, resampled to the strand frame's stations); per ring a frame
  from the ring's points (width axis by the side-0 point, depth by the side-S/4 point, twist from their angle against
  the rest), width and depth from the ring's extents. Each strand point stored at rest as (station, offset in the
  ring's frame scaled by width / depth) and rebuilt from the animated frame. So a sculpted or Vellum'd tube (no
  bones) moves the hair the same way.
- **Roots:** each strand's root bound to its scalp prim at rest (barycentric); the root zone blended into the
  tube-carried strand as S-ROOT found (pick P7). A frame where input 4 has another point count or a non-finite point
  falls back to the tube-carried root for that frame and says so (the v0.2b known limit "a bad frame is found when it
  is reached" stays for the panel; the cache step reads every frame and lists bad ones).
- **Locks marked for sim** (5.6) take their spine from the sim's guide instead of the tube.
- **Output:** output 1 deformed as today (same attributes, same `/groom/<lock>` layout in USD), and the shot cache per
  S-SHOT's pick.
- The v0.2b piece deform stays for scenes that wire an animated MODELLED mesh (old shots), chosen by what input 2 holds
  (a rig mesh has `groom_id`); its known limits stay recorded for that path.

### 5.6 Per-lock fallback to Houdini hair sim

- A lock's Guide cell Properties: "Motion: Rig mesh | Houdini sim" (default Rig mesh). Marked locks write their rest
  guide (R points, root pinned to its scalp prim) to output 4 "Sim guides", animated at the root by the scalp, for a
  Vellum hair sim the FX artist builds (pick P11: only this hook in v0.4); the node's input 5 "Sim guides" reads the
  simmed curves back by `lock_id` and the lock's strands follow them like a tube's spine (section kept from rest).
- A marked lock's bones are still exported (the rig stays one shape for anim); the shot ignores its tube.

## 6. Waves of work

Sizes are session-days (one builder session, one working day): S = 1, M = 2-3, L = 4-5. Sessions branch from the lead
branch `claude/grooming-v04-lead` (from origin/main when v0.4 starts) and merge back by the lead. Each session
leaves a plan block here and a handoff line, never pushes, and lists what it did not test. "Parallel" means files do
not overlap; where two touch `build_hda.py` or `model.py`, the lead names the regions and merges one first (v0.3's
lesson: "files do not overlap" was wrong once).

| Wave | What | Files | Size | Needs | Parallel with |
|---|---|---|---|---|---|
| **W0 Spikes** | S-UV, S-ORDER, S-SHOT, S-SKEL, S-ANIM, S-ROOT (section 4) | sandbox only, plan blocks | 6 x S-M (S-SHOT M, S-SKEL M) | the picks they need: none | each other; S-ORDER after S-UV's test mesh (day 1) |
| **W1a Model contract** | SCHEMA +1: `Lock.measured`, `Lock.motion`, rig record (`RigRecord`: slot, side, names, joints, R, S, first version, gone, renames), migration, pytest | `model.py`, `logic.py` (pure), tests | S | P1, P2 | W0 |
| **W1 Measured conversion** | measuring at Detect, "Measured" section through S4's map, `fit_to_lock` skipped for measured locks, input 1 unwired check, Measure again | `build_hda.py` (measure + per-lock loop's fit region), `grooming_adapter.py` (Detect, measure op), `logic.py` | L (4) | W1a | W2 (other network region), W4b |
| **W2 Rig mesh** | output 3 with frozen R / S, point order, `groom_id`, `lock_id`, slots; deterministic in two processes | `build_hda.py` (new `rig_mesh` net after MADE_MESH), `logic.py` (slots), `config.py` | M (3) | W1a, S-UV, P9 | W1 |
| **W3 Bones** | chains, names, sides, groups, end joints, weights, freeze / re-place, rename bones, gone chains; viewport chain toggle and pre-publish list on A5 | `build_hda.py` (KineFX net), new `tools/fx/grooming/rig.py` (names, record), `grooming_adapter.py`, A5 panel files (`kit/`, `ui.py`) | L (5) | W2, S-SKEL, P8, P10, P15; 076's A5 merged for the UI half | W1 (after W2 merged); W5 prep |
| **W4 Export** | rig USD + FBX + `rig_map.json` in Publish through StagedFiles | `grooming_adapter.py` (publish), `logic.py`, `build_hda.py` (export ROPs) | M (2) | W2, W3, S-SKEL, P4 | W4b |
| **W4b Blender import** | "Import MONO hair rig" operator, bpy-free logic, `blender -b` check, re-import keeps keys | `tools/fx/monofx_pipeline_blender/...` (new `hair_rig_import*.py`, Rig panel row) | M (3) | S-SKEL, P3, P4 | W1, W2, W3 |
| **W5 Shot** | match, spine + section per ring, roots on the scalp, per-lock report, old-path switch, Cache shot (per S-SHOT pick) and the loader reading it | `build_hda.py` (shot net), `grooming_adapter.py`, `logic.py`; loader only if S-SHOT picks a new layout | L (5) | W2, S-ORDER, S-SHOT, S-ROOT, S-ANIM, P5, P6, P7, P13 | W4b; after W3 merged for `build_hda.py` |
| **W6 Sim fallback** | Motion per lock, output 4 / input 5, follow sim guides | `build_hda.py`, `grooming_adapter.py`, A5 Properties | M (2) | W5, P11 | — |
| **W7 Acceptance** | `tests/houdini/grooming/accept_v04.py` (`--eq-base`, KNOWN list), grooming-check shot metrics (`qc_metrics.py`: tube follow, root on scalp, stretch, joint turn), control and fault runs | tests, skill `grooming-check` scripts | M (3), grown wave by wave | each wave's items | all |
| **W8 Check** | independent checker on another model; at most 2 fix rounds; GUI real-input pass at UI 1.0 / 1.5 on the secondary monitor (only with the user's yes) | — | check M (2), fixes M (3) | W1-W7 merged | — |
| **W9 User look, release** | flipbooks of sh020 / sh025 (transfer anim and Blender anim), the rig in Blender, a short GUI try; `release.ps1` | — | S | W8 | — |

### W1a model contract (session 083, 2026-12-07; branch `claude/grooming-v04-w1-measured-8f3878`)

The contract W1, W2 and W3 build on. Files: `model.py` (records, SCHEMA 10, migration), `config.py` (constants), `logic.py`
(pure helpers); pytest `tests/test_grooming_w1a_model.py` (24 tests) and the schema literals of five older test files.

- **SCHEMA 10.** Migration 9 -> 10 changes only the number: a schema 9 file has no `measured`, no `motion`, no `rig`, so
  every lock follows its card as before (v0.3 opens byte for byte, P1 (a)); the JSON on the node is rewritten only by the
  next edit. A file of schema 11 or later is refused (as before).
- **`Lock.measured: Measured | None`** (default None = not measured, the v0.3 lock). Only a lock of the mesh
  (`source` "mesh") keeps one; a drawn lock's is dropped on read. `Lock.is_measured`. Fields (all required except the
  last two, which default to no gap):

  | field | kind | meaning |
  |---|---|---|
  | `date`, `piece` | str | ISO date of the measure; the mesh piece's name it was measured from ("Measured on <date> from <piece>") |
  | `samples` | int | `measure_samples` used (the 2 % check re-measures with the same) |
  | `unit_cm` | float > 0 | cm a scene unit when measured |
  | `k` | int >= 2 | stations = the spine points as SPINES_RAW holds them (49 with `spine_points` 48) |
  | `u` | K numbers, non-decreasing | curveu 0..1 |
  | `points`, `tangent`, `axis` | K x 3 | spine point (rest scene space), unit tangent, unit width axis; the root end Detect took first, before `root_flip`, Root to skin, settings and edits (they apply after, as to any mesh lock) |
  | `width`, `depth` | K | full width / depth (scene units, the network's `lock_width` / `lock_thick`) |
  | `twist` | K | radians (`lock_twist`) |
  | `outline` | K x 32 (`config.MEASURED_ANGLES`) | polar radii in the station's half box (x = a / (width / 2), y = b / (depth / 2)), ray j at angle 2 pi j / 32 from the width axis towards tangent x axis; 1 = the box's edge on an axis; kept in 0.05..4 |
  | `root_gap` | 2 | the root end's / the other end's mesh edge off the skin (scene units) |
  | `root_gap_v` | 2 x 3 | the move putting each on the skin |

  Arrays are stored as number strings (`"%.9g"`, float32-exact; `outline` `"%.6g"`), read by `Measured.values(name)`
  (flat) / `rows(name)`; `Measured.make(...)` builds one from lists or numpy arrays. Reason: K x 46 numbers a lock as JSON
  lists with `indent=1` put one number a line (several MB for Helen, parsed on every cook); as strings the record is
  ~20 KB a lock and decoded once (`functools.lru_cache`).
- **`Lock.motion: str`**, `config.MOTIONS` = ("rig_mesh", "houdini_sim"), default "rig_mesh" (plan 5.6). Absent reads
  "rig_mesh".
- **`GroomData.rig: RigRecord | None`** (P2 (a): a copy of the last publish's `_grooming/rig_map.json`; None until the
  first rig publish). `RigRecord(version, slot_high, locks: [RigLock])`, `entry(lock_id)`, `next_slot()` /
  `take_slot()` (a slot is never given twice: past `slot_high` and every entry's). `RigLock(lock_id, slot, side
  "l"|"r"|"x", name (bone base), group (group bone base), joints, rings = 24, sides = 8 (P9 (a)), first_version, gone,
  renames [[old, new, version]])`, `bones()` = `logic.bone_names`.
- **Refused, never dropped:** a field `Measured`, `RigRecord` or `RigLock` does not know, and a `motion` value not in
  `config.MOTIONS`, raise `model.NewerRecord` (a ValueError, as a newer schema). A rig entry with a wrong type (side not
  l / r / x, a count not a whole number, no name) raises ValueError: a frozen bone name is never guessed. A `measured`
  record that is not usable (wrong counts, NaN, u going back, wrong types) reads as None: that lock follows its card and
  the offer to measure shows (W1).
- **Pure helpers (`logic`):** `measured_outline(a, b, station, widths, depths)` (samples -> K x 32 radii: largest radius
  of the samples nearest each ray; empty rays from their neighbours, R^2 linear; a station with no sample from the
  nearest one; none at all: the box), `outline_rays(radii, 128)` (to the section tables' 128 rays, `effects.r_at`'s
  model), `spine_offsets(points, tangents, axes, samples)` (nearest station and (a, b) offsets), `bone_base(name)`
  (anything but `[A-Za-z0-9_]` -> `_`, `hair_` in front when missing), `bone_names(base, joints, side)` (deform
  `<base>_NN.<side>`, `c_` controls, `<base>_end.<side>`), `group_bone(group)` (`c_<base>_grp.x`), `joint_count(cm)`
  (one per 8 cm + 1, 4-12, the handles' rule), `lock_side(root_x, centre_x, unit_cm)` (P8 (a): within 0.5 cm of the
  centre plane "x", +x "l", -x "r").
- **Constants (`config`):** `SECTION_MEASURED` "measured", `MEASURED_ANGLES` 32, `MEASURED_R_MIN / MAX` 0.05 / 4,
  `UNDO_MEASURE`, `UNDO_MEASURE_AGAIN`, `MOTION_*`, `RIG_JOINT_SPACING_CM` 8, `RIG_JOINTS_MIN / MAX` 4 / 12, `RIG_RINGS`
  24, `RIG_SIDES` 8, `RIG_SIDE_BAND_CM` 1, `RIG_SIDES_NAMES`, `RIG_BONE_PREFIX` "hair_", `RIG_ROOT_BONE` "c_hair_root.x".
- Not in W1a (later waves): who writes `rig` and when (W3 / W4), slots on the rig mesh (W2), the side's per-lock override
  (P8's "override in Properties", W3), Orphan keeping `measured` (a measured lock never goes missing at Detect: W1 keeps
  it, see W1's block).

### W1 Measured conversion (session 083, 2026-12-07; branch `claude/grooming-v04-w1-measured-8f3878`)

**Built.** A mesh lock with `Lock.measured` grows from its record, never its modelled piece:
- `cook_assign` -> `grooming_adapter.inject_measured`: the spine the mesh gave a measured lock is deleted and one is
  added from the record (SPINES_RAW's values as measured, float32 exact) with piece -1, prim `measured` 1 and
  `mesh_piece` (its piece, read only by the modelled-mesh readers: mesh display, mesh_carry, region_mesh, the shot
  deform's piece_u / piece_samples; left out of the lock's key). Flip, settings, Root to skin and edits run on it as
  before. In the loop it takes the drawn path: no lookup cloud (`fit_to_lock`'s ellipse), fx_section and made_mesh
  treat it as drawn (centred box, the section's ring). Root steps: region_join's root_far is the distance to the spine
  less half its width (as region_mesh reads a drawn lock), root_pick's Latest join is on the spine.
- Section "auto" on a measured lock reads "measured" (`model.measured_section`, the record's digest and the root end
  in the key); `effects_net.section_keys(spec, outlines, measured, flip)` gives one key per station
  (`logic.outline_rays`), mixed keys blended at the stations as `keys_at` blends them; flipped: reversed and mirrored
  across the width axis. On a lock with no record "measured" reads as the box.
- Input 1 may be unwired (`hair_wired`: an empty mesh; a Time Shift of nothing errored and took the network down).
- Measuring (`measure_records`): SPINES_RAW + the piece's `measure_samples` points -> `logic.spine_offsets` /
  `measured_outline`. Detect measures every unmeasured mesh lock in its own undo step (P1 (a)); `apply_detect` keeps a
  measured lock whose piece is gone. Ops: `measure_locks(node, ids=None)` (`config.UNDO_MEASURE`), `measure_again(node,
  ids, drop_edits=False)` (`UNDO_MEASURE_AGAIN`; a lock with Section edits returns `needs_confirm` + the warn line,
  the second call drops them), `measure_offer(node)`. Controller: `measure_offer`, `measure_locks`, `measure_again`.
- grooming-check (`qc_metrics.py`) reads a measured lock's modelled piece from `mesh_piece` and its section keys from
  the record (it read piece -1 and the box before).
- Panel parts for A5 (not built): the offer line ("N locks still follow the modelled mesh: Measure locks"), "Measured"
  first in the shape chooser with "Measured on <date> from <piece>", the lock row menu's "Measure again from the mesh"
  (warn line, second click).

**Numbers** (sandbox `tests/t136_w1/`, `scripts/w1_check.py`, helen_edited copy, HOUDINI_MAXTHREADS=1, two processes:
every SHA-1 the same in both):
- Stored width / depth against SPINES_RAW (same measure_samples): worst 4.9e-9 relative (limit 0.02). The outline's
  reach along the width axis is 1.03 of the half width (median; p05 0.74, p95 1.57): the card reaches past the
  measured width on some stations.
- Input 1 unwired: output 1 byte-equal to wired (61bae62f...), both processes.
- Hair outside its made mesh past 0.2 (3-ray vote, 0.2 cm): converted median 0.041 %, worst 2.82 % (hair_bang_07),
  9 locks over 1 %; the plan's oval 0.18 % / 3.3 % / 11: met. The same scene unconverted: 0.186 % / 2.15 % / 9.
  Without the root_far fix the fringe had 41 % of its points past 0.2 outside (1 cm off).
- Strands 99,929 -> 108,239 (+8.3 %): more skin starts the lock under the card than under the modelled piece.
- Centreline p95 converted vs unconverted: median 0.78 cm, max 6.74 cm (hair_base_13), 54 of 62 locks over 0.2 cm.
  The 0.2 cm proposal is not met: the lead's to bring to the user (not written as a limit).
- **grooming-check on the converted groom FAILS** (limits unchanged; unconverted fails only root_spacing_low 0.40, which
  the converted passes at 0.85): uncovered 0.114 (0.1), lock_kink_p95_worst 50.3 deg (50), tip_end_wide_worst 1.72
  (1.5), lock_turned_worst 0.127 (0.1), lock_outside_worst 0.548 (0.3), lock_inside_worst 0.345 (0.45 at least),
  lock_fill_w_low 0.798 (0.8), lock_fill_d_high 1.99 (1.5), section_outside_p95 0.115 (0.05), section_bare_over_even
  0.148 (0.05), section_ring_off 0.031 (0.02), stack kink_p95 103 deg (64). Traced cause (likely, not proved): the
  outline is polar radii about the spine point, the largest radius per ray, in a box centred on the spine. A curved cap
  (a crescent about the smoothed spine) becomes its star-shaped envelope, filled evenly: hair fills the concave side
  (fill depth 1.99 x the card), the lock's hair moves off its modelled card (outside / inside / turned / uncovered), and
  the fan re-aim into a new shape adds corners (kink). A card off the spine is centred on it. Next step proposed: store
  a per-station centre offset (the card's section centroid in the spine frame) and measure the outline about it, or
  rays from that centre; a W1a contract change (a `centre` array), the lead's call.
- accept_v03 (`t136_w1/run_accept.sh`, `--eq-base det_base_ffeb23c`, 173 checks): **every v0.3 scene opens byte for
  byte** (all i1 items but `i1_byte_equal_helen_fresh`, sh020 / sh025 publish USD and mesh equal). 29 FAIL, all on
  "Helen fresh", whose Detect now measures (intended moves): `i1_byte_equal_helen_fresh` (every lock moved), the
  section / stack-kink and fault-probe control checks (the grooming-check misses above), `i3_curl_all_locks_*` (curl
  turns relerr 0.38 against 0.15: curl rides a reshaped section), `option_cases_vs_eq_base` (cases differ as the groom
  does), `i5_base_groom_v02b_checks`, and 14-15 `i4_recook_*` timings. Recook cause found and partly fixed: a measured
  lock has a key a station, 1,525 tables a groom, which thrashed `_RAYS` (512) and rebuilt every cook (2.7 s on a
  frizz change); a whole-lock rays cache, the expanded keys cached by record digest and a memoised digest bring the
  Python to 14 ms a groom, the display recook to 0.25-0.38 s (limits 0.1 / 0.3 / 0.7: still over). Left: Houdini's own
  cost of 25 x 128-float section arrays a lock (writing them, the lock keys' hash); fewer stations (merge near-equal
  outlines) is the next step. 3 KNOWN as before.

**Not tested.** The shot deform of measured locks (capture by `mesh_piece`, needs the mesh wired); a groom with input 1
unwired from the start (Detect needs the mesh; only "measure, then unwire" was run); Measure again on a scene in the GUI;
the controller hooks (no panel calls them yet); sh020 / sh025 / helen_v01 converted (only helen_edited); grooming-check
images (qc_capture) of the converted groom.

## 7. Acceptance (`accept_v04.py` items; numbers fixed now, never loosened to pass)

1. **v0.3 scenes open the same.** Every scene in v0.3's `--eq-base` list (and the eq-base snapshot taken on v0.3's
   merge 630486b) opens with output 1, output 2 and the publish byte for byte (SHA-1), before any v0.4 action.
   Nothing measures, freezes or writes a rig on open.
2. **Measured conversion.** After Measure on Helen: per lock, the stored width / depth at each station within 2 % of
   the card's measured section (same `measure_samples`); with input 1 unwired, output 1 byte-equal to wired; hair
   outside its made mesh by over 2 mm past the root fan no worse than today's oval (median 0.18 %, worst 3.3 %, 11
   locks over 1 %); grooming-check passes today's limits unchanged on the converted groom.
3. **Conversion keeps the look.** Converted against unconverted, per lock: strand root-to-tip centreline p95
   distance under 0.2 cm (proposed; W1 measures it before the limit is written, the lead brings it to the user if
   the converted groom cannot meet it).
4. **Topology stays.** The rig mesh's point count, point order (hash of (lock_id, ring, side) per point) and `groom_id`
   UVs are identical after each of: handle move, insert / delete handle, Width / Depth ramp, Section shape edit, every
   v0.3 effect add / edit / remove, Influence, density layer, rename, regroup, Update regions, save and reopen, a
   second process. A new lock appends a tube and a slot; a deleted lock leaves its slot empty.
5. **Bones frozen.** Three publishes with edits between (rename a lock, lengthen one 50 %, add one, delete one):
   names and joint counts equal to the first publish's for every kept lock; joints on the edited guide within
   0.01 cm at equal arc length; end joints in USD and FBX, none in Blender after import; group bones one per group;
   sides on Helen's 61 locks equal a hand-made list (left / right / centre); "Rename bones" changes only through its
   command and the record lists it.
6. **Export round trip** (S-SKEL's numbers as limits): names 100 %, weights max difference 1e-4, rest points within
   0.001 cm, posed (`c_hair_root.x` and one control at 30 deg) Houdini against Blender within 0.01 cm; `usdchecker`
   clean on the rig USD; a failed publish leaves no file (StagedFiles' t54 cases repeated for the three new files).
7. **Matching.** On S-ORDER's cases: 100 % of points matched where the case keeps `groom_id` (rename, join, separate,
   re-sort); each breaking case (point count, re-unwrap, copied cell) reported for that lock only, that lock at rest,
   every other lock byte-equal to the clean run; no silent wrong match.
8. **Roots on the animated scalp** (today 74 / 69 lock-frames over 0.1 cm on sh020 / sh025, worst 1.40 cm): **0
   lock-frames over 0.1 cm** (p95 per lock) and **worst under 0.02 cm** on both shots, every frame where input 4 is
   good, with the transfer anim and the Blender anim.
9. **No flare, no jumps** (v0.2b part two's failure): stretch of the first 35 % of a strand at most 1.45 x rest;
   joint turn in the root half at most 30 deg on sh025 (s6); frame-to-frame step at most 1.4 x (s6's rule, every
   frame, not five-frame windows); folds 0.
10. **The hair follows its tube.** The t56 measure against the animated rig mesh (strand points to the tube, every
    20th point, p95) within 0.1 cm of the rest groom's own value on sh020 / sh025, **including the sh025 Curl case**
    (t113 blocker 2, waived for v0.3 only).
11. **Cost.** A shot frame of output 1 on Helen at most 1.1 s (today's piece deform), target 1.0 s; the match at most
    0.5 s once per input change; the cache flow's disk and time as S-SHOT measured them, within 10 %.
12. **Per-lock sim.** A lock marked Houdini sim follows a simmed guide (strand root-to-tip centreline within 0.1 cm
    of the guide, p95); every other lock byte-equal to the run without the mark.
13. **Panel (A5).** Bones toggle, hover names, pre-publish strip, Measured in the shape chooser, Measure again, Rename
    bones, Motion: each one undo step where it edits, none where it only shows, real input at UI 1.0 and 1.5 on the
    secondary monitor; grabs at 400 / 760 / 1100 px and the contrast pairs pass (076's kit guards).
14. **grooming-check** on the shot: control (the transfer anim of a still head gives the rest groom within 0.001 cm)
    and fault runs (a tube moved 1 cm, a root zone off, a wrong match) each fail.

## 8. Order and time

1. Picks P1-P15 answered (one sitting, the lead brings the list). Spikes that need none start at once.
2. W0 spikes, side by side: ~2-3 calendar days (S-SHOT and S-SKEL the longest). Their blocks come back; picks P4-P7
   and P9 are re-asked with their numbers if a spike moves them.
3. W1a (1 day), then W1 and W2 side by side (W2 ends first), W4b side by side from S-SKEL's end.
4. W3 after W2 merges, its UI half after 076's A5 merges; W4 after W3.
5. W5 after W2, S-ORDER, S-SHOT, S-ROOT (it can start its match code while W3 runs; its `build_hda.py` region merges
   after W3's).
6. W6 after W5. W7 grows with every wave.
7. W8 check (2 days) and at most two fix rounds (~3 days), W9 the user's look and the release.

Effort: spikes ~7 session-days, build ~30 (W1a 1, W1 4, W2 3, W3 5, W4 2, W4b 3, W5 5, W6 2, W7 3, plus ~2 for
merges and re-runs of accept), check and fixes ~5: about **42 session-days**. With two to three builders side by side
as above: about **15-18 working days** from the picks to the user's look, i.e. **3-4 weeks** of calendar time. Not
counted: the production pilot after the release, and any spike that sends a decision back to the user.

## 9. HARD RULES for every v0.4 session

- The decisions at the top of this file are the contract; a spike may move a parameter or a limit's proposal, never a
  decision, without the user.
- Never loosen a limit to pass. A miss is traced; it becomes KNOWN only when the user accepts it, written here with
  the date and the reason.
- v0.3 scenes open byte for byte (`--eq-base`); any byte that moves is either by an intended v0.4 action or a fault.
- Nothing is written under `D:/Dropbox/...`. The sandbox `project_helen` is read-only: work on copies under
  `E:/01 Dev/sandbox/claude/grooming/tests/<tNN>/`.
- Headless hython / `blender -b` by default. A Houdini or Blender GUI only after asking the user, on the secondary
  monitor; grabs of the app's own window (PrintWindow), never the screen.
- Every edit the artist makes is one undo step; view toggles make none. No modal dialogs: lines in the panel.
- `.ps1` stays ASCII; Python files written from scripts use `newline="\n"`; no `rm` with a glob, even in the sandbox.
- Each session: a plan block here (numbers, files, sandbox, what was not tested), a handoff line below, notes in
  `tools/fx/grooming/CLAUDE.md`, pytest green, no push; merging is the lead's, PR and merge to main the user's.
- UI pieces are built on 076's A5 kit only (lock row with [Skin][Guide] cells, Properties to the right), never on the
  old panel; through the `dcc-panel-design` skill for anything not already drawn in A5.

## 10. Handoff between sessions and accounts (newest first; whichever account is lead keeps it)

- **2026-12-07: W1a + W1 built (session 083, branch `claude/grooming-v04-w1-measured-8f3878`, not pushed).** W1a commit
  956bad0 (schema 10); W1 on top (block "W1"). Converted Helen: unwired == wired, deterministic, outside-made-mesh met,
  but grooming-check fails 12 checks, recooks are 0.25-0.38 s (limit 0.1-0.3), v0.3 scenes open byte-equal (accept_v03), centreline p95 0.78 / 6.7 cm: the outline model (polar about the spine) needs a
  centre offset; lead to decide before W1 merges. Sandbox `tests/t136_w1/`.
- **2026-12-07: W1a + W1 handed out (the user: "Giao W1a và W1 luôn đi").** Session 083 on a branch from
  `claude/grooming-v04-lead`, W1a first (model contract block), then W1; sandbox `tests/t136_w1/`. W1's panel parts wait
  for A5. W2 starts after W1a's contract is committed.
- **2026-12-07: 077 also takes session 076 (the A5 panel rebuild; 044, the user's yes).** 076 on
  `claude/grooming-ui-redesign-061de8` (head 9593861, origin/main merged at 8159cd4) reports to 077. 077 checks its
  report (pytest, accept_v03 `--eq-base det_base_ffeb23c` 0 FAIL, offscreen grabs 400 / 760 / 1100 px at UI 1 / 1.5),
  sends the grabs to the user (who has seen only the A5 sheets), merges to main only on the user's word. A5 goes
  before W3's UI half.
- **2026-12-07: 077 is lead for v0.4 (handed over by 044 with the user's yes).** 077 owns: collecting the spikes
  (081 S-UV + S-ORDER, renamed from a second "077"; 078 S-SHOT; 079 S-SKEL; 080 S-ANIM + S-ROOT), the lead branch
  `claude/grooming-v04-lead` (from origin/main, this plan merged in), waves W1a-W9, accept, the independent check, the
  user's look and the PR (push, PR, merge and release only on the user's word). 044 keeps the v0.3 leftovers and the A5
  panel (076, `claude/grooming-ui-redesign-061de8`), merges A5 to main with the user's yes and tells 077; W3's UI half
  waits for that. v0.3 eq-base reference: `tests/t119_w2b/det_base_ffeb23c`; accept_v03 on main's merge: 171 checks,
  0 FAIL, 2 KNOWN (`tests/t126_v03_pr/run_accept.sh`). Deterministic VEX: `VEX_DET_COSSIN`.
- **2026-12-07, spikes started (plan session):** the user took every pick (block at the end); four spike sessions
  started, names and branches in their own handoff lines.
- **2026-12-07, plan session (from the lead 044):** branch `claude/grooming-v04-plan-974cfc` from origin/main 630486b:
  this plan (sections 0-11). No code, no push. Next: the lead brings "Picks for the user" to the user; spikes start.

## 11. Picks for the user

Each pick: options, the recommendation first. The recommendation is the lead's default if the user takes all.

| # | Question | Options | Recommended |
|---|---|---|---|
| P1 | How do v0.3 scenes get the Measured conversion and the rig mesh? | (a) Nothing on open (bytes stay); a line in the panel offers "Measure locks" (one undo step); a new Detect measures by itself. (b) Measured on open (old scenes change). (c) Only when the artist runs Detect again. | (a): keeps item 1's byte-equal open and lets the artist choose the moment |
| P2 | Where do the frozen bone names and counts live? | (a) The last publish's `_grooming/rig_map.json` is the truth; the scene keeps a copy; Publish refuses with a line when they disagree. (b) The scene only. (c) A file per asset outside the versions (`04_grooming/rig_map.json`). | (a): survives a lost or second scene and is versioned with the rig the anim used |
| P3 | How does the rigger bring the hair rig into Blender? | (a) The add-on's "Import MONO hair rig": sets controls / deform, bone shapes, parents to the head bone picked. (b) Plain FBX import, the rigger sets it up by hand. (c) Publish also writes a ready `.blend` (Houdini runs `blender -b`). | (a): one step, the same every time, re-import keeps keys; (c) can come later |
| P4 | Which file does Blender open? | (a) FBX for Blender, USD for Houdini / the shot. (b) USD for both (Blender 5.2's UsdSkel import). (c) Both offered, the rigger picks. | (a), confirmed or changed by S-SKEL's numbers (dots in names are the risk for USD) |
| P5 | How does the shot match animated points to locks? | (a) `groom_id` UVs in the hair's anim publish (the add-on turns Include UVs on for a MONO rig mesh), the point-order table as fallback. (b) The point-order table only, anim stays points only. (c) UVs only. | (a), if S-ORDER shows no silent wrong match and under 5 % disk |
| P6 | The shot flow (spike S-SHOT) | (a) Full per-frame USD cache by "Cache shot" (loader reads clips). (b) Houdini Procedural: Hair at render. (c) Guides-only cache, hair grown at render. | (a) unless S-SHOT shows (b) or (c) within 0.1 cm p95 of (a) with effects and under 1.3 x render time |
| P7 | Root zone on the animated scalp | (a) First 1.5 cm from the scalp, blended to the tube over the next 1.5 cm. (b) 10 % of the strand, blended over 10 %. (c) A per-lock setting with (a) as default. | (a), the one S-ROOT finds meeting all four limits; (c) only if one size cannot |
| P8 | Side of a lock (`.l` / `.r` / `.x`) | (a) By the root's x against the scalp's centre plane, centre band of 1 cm, frozen with the name; per-lock override in Properties. (b) Band 0.5 cm, no override. (c) From the lock's group name (left / right words). | (a) |
| P9 | Rig mesh resolution (frozen per lock) | (a) 8 sides x 24 rings. (b) 8 x 48 (one ring per spine point). (c) Rings from length, one per 1 cm, 8-48. | (a): ~12 k points for Helen's 61 locks, smooth enough for 4-12 bones; animators may cloth-sim it |
| P10 | A deleted lock's chain in the export | (a) Kept in the files at its last rest, unweighted, marked gone, until the rigger runs "Remove gone chains" in the import step. (b) Dropped at the next publish. (c) Publish refuses until the artist confirms each. | (a): anim keyed on it does not break on re-import |
| P11 | Houdini hair sim fallback in v0.4 | (a) The hook only: Motion per lock, sim guides out, simmed guides in; the FX artist builds the Vellum sim. (b) A built-in Vellum guide sim in the node. (c) Move it to v0.5. | (a) |
| P12 | What anim checks v0.4 before a real one exists | (a) S-ANIM's transfer anim of sh020 / sh025 plus one Blender-keyed anim; a real anim is the pilot's. (b) Wait for an animator's anim of the rig mesh (blocks acceptance). | (a) |
| P13 | Which node rebuilds the hair in a shot | (a) The grooming node itself in shot mode, with "Cache shot" in the Output tab (the lead's baseline). (b) A separate light SOP reading the groom publish and `rig_map.json`, no groom editing. | (a) for v0.4; (b) can wrap it later for lighting |
| P14 | Bone count when a lock grows much longer after the freeze | (a) Count stays; a warn line at publish when a bone is over 2 x its first length. (b) Count stays, no warning. (c) Extra joints appended at the tip (names `_NN` continue). | (a): frozen as decided, the artist hears about it |
| P15 | Bone roll | (a) Z toward the lock's depth axis outward from the scalp (X bends across the width). (b) X along the width axis. (c) ARP's default roll for chains. | (a), checked in both apps by S-SKEL |

### The user's answers: every recommendation taken (2026-12-07)

The user (in this session: "Lấy hết đề xuất, chạy spike đi", take every recommendation, run the spikes) took the
recommended option of every pick: P1 (a), P2 (a), P3 (a), P4 (a), P5 (a), P6 (a), P7 (a), P8 (a), P9 (a), P10 (a),
P11 (a), P12 (a), P13 (a), P14 (a), P15 (a). Reason: the user's call, without changes. Three of them carry their
spike's condition as written in the table: P4 stands unless S-SKEL finds Blender cannot keep the names through FBX;
P5 unless S-ORDER finds a silent wrong match or over 5 % disk; P6 moves to (b) or (c) only if S-SHOT shows one within
0.1 cm p95 of (a), effects included, and under 1.3 x its render time. P7's sizes are the ones S-ROOT finds meeting all
four limits. A spike that would change any pick comes back to the user through the lead before a wave builds on it.

The spikes started the same day, in four sessions grouped by shared inputs (S-UV with S-ORDER: one test rig mesh and
one Blender flow; S-ANIM with S-ROOT: S-ROOT runs on S-ANIM's transfer anim; S-SHOT; S-SKEL). Each writes its block
under section 4 on its own branch and a handoff line in section 10.
