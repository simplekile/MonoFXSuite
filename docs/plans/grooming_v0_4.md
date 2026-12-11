# MONO Grooming v0.4: Anim mesh and hair rig (decisions so far, 2026-12-04)

Not planned in full yet: this file holds the user's decisions from the conversation with the lead (session 044)
so the plan can be written from them. Contract and process as in `grooming_v0_3.md` (spikes, design, build,
independent check, User look).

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

## Root area overlap (the user's OK, 2026-12-11)

- Exclusive became three sliders per lock with a Preset row (Add | Blend | Split | Win): Strength 0-4, Edge 0-1,
  Stack 0-1. Rule and notes: `tools/fx/grooming/CLAUDE.md`, "Phase 2".
- Later: a Strength mask layer (Strength x a painted layer per lock). This round Strength is a slider only.

## Order (the user, 2026-12-04)

1. PR #64 (v0.2b) merged to main, then a release.
2. v0.3 closed: its independent check (t113) and the user's look.
3. v0.4 (this file) planned in full and built.
4. A production pilot after v0.4: one real character, one artist, a few shots, groom -> publish -> rig / anim ->
   lighting. Before v0.4 the pilot would still meet the roots leaving the scalp in shots.
