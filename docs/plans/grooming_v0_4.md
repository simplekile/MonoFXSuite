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

## Drawing locks first (the user, 2026-12-21)

- "lọn tự động sửa mãi vẫn lỗi. tôi nghĩ nên tập trung vào khả năng vẽ lọn": the locks measured from the modelled mesh
  kept going wrong after each fix (slanted ends t245 / t248, the Goat's neck, regions on the Goat: hair_neck_01 413 -> 7
  strands after Update regions, on main too). Work now goes to drawing locks by hand; measured locks get no new fixes
  unless the user asks. What drawing needs first: the user's pick, asked 2026-12-21. #188 (slanted guides) and #189
  (rename a lock) merged 2026-12-21 with #190 and #191 (the user: "Gộp cả 4 nhánh"); main cfac4f42, no release yet.
- Drawing on cards with a Pen (Bezier, cubic): 163 (`claude/groom-draw-card-pen`), asked 2026-12-21.
- Length and Frizz per clump (the user's "Giao session", 2026-12-21): the user's stock SideFX lock (Guide Process
  Frizz + Set Length on 14 child guides, then Hair Clump onto them) waves and cuts each sub-clump as one body; ours
  draws per strand. A `per` choice (strand / clump) on both effects: 164 (`claude/groom-fx-per-clump`). A noise mask
  for effects is left for later.

| Việc | Trạng thái |
|---|---|
| Draw on card + Pen Bezier / cubic | ✅ #191 cfac4f42 |
| Length / Frizz per clump | ✅ #190 1179d66c |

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

**2026-12-08, the user's split ("V03 tôi muốn mọi thứ liên quan tới vẽ lọn là xong hết, v04 lo phần sim, export,
publish"):** everything about making / drawing locks ships in v0.3.x: item 1 below (Measured conversion, pointed
tips) and the Root area (Territory) work. v0.4 keeps items 2-7 and W5b: rig mesh, bones, export, publish, shot, sim.
W1a's schema is split accordingly: `Lock.measured` goes to v0.3.x; `motion`, the rig record and `rig_pending` stay v0.4.

In v0.4 (as first planned; item 1 moved to v0.3.x, see above):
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

**Result (t130, 2026-12-07, session `grooming-v04-s-uv-order`; sandbox `tests/t130_s_uv/`, `NOTES.md` there).**
Test rig mesh of Helen from output 2 of `helen_v01` (t121's copy) by `build_rig.py` (no HDA change): 61 locks x
(24 rings x 8 sides + 2 cap centres) = 11,834 points, 12,200 prims, vertex `uv` and `groom_id` (8 x 8 cells, 1 %
gutter, cap centres at v 0 / 1), point int `lock_id`; written as FBX (ROP FBX, one object per lock by `path`) and USD
(pxr: `primvars:st`, `primvars:groom_id` texCoord2f faceVarying, `primvars:lock_id` int vertex). 30 runs in
`blender -b` 5.2.2 (3 sources x 10: none, skin, join hair, join into a body mesh, separate loose, rename, clear parent +
apply transforms, Armature + Corrective Smooth, Sort Mesh Elements random, all of them chained), each exported as
FBX, `wm.usd_export` (the add-on's `transform.usd_export`, model settings), the add-on's anim cache with and without
Include UVs (its own `UsdAnimCacheExportSession`, frames 1-3) and the rig publish `.blend` (the add-on's own
`rig_publish._run_cleanup`). Read back in hython (USD by pxr, FBX by `hou.hipFile.importFBX` + a binary FBX reader
for the layer names, `.blend` by a `blender -b` dump); truth = nearest source point (all within 0.003 cm).

| path | `groom_id` right (lock, ring, side, UV within 1e-5) | `lock_id` right | point order |
|---|---|---|---|
| FBX import (P4 a), then any op above, the live mesh and the rig publish `.blend` | 100 % on all 20 runs | **lost** (Blender drops FBX user data) | kept by skin, rename, apply, modifiers, join of hair; moved by join into a body, separate, sort |
| USD import, any op, live / `.blend` / `wm.usd_export` | 100 % on all 10 | 100 % | as above (per mesh) |
| Blender FBX export (any source) | 100 % where the map came in | lost | as in Blender |
| anim cache + Include UVs | 100 % **when `groom_id` is not the render-active map**; else it is written as `st` and no `groom_id` is found (0 matched, nothing wrong) | lost (no custom attributes) | as in Blender |
| anim cache, points only | no map | lost | as in Blender |

No point had corners that disagree, no point of another mesh landed on the grid (the body joined in: its 482 points
get (0, 0), outside every cell), no point was lost. Found on the way, each a must for W2 / W4 / W4b:
1. ROP FBX writes a vertex attribute as a UV set only when its type info is `texturecoord`; otherwise as FBX user data
   floats (`groom_id_0/1/2`), which both Blender importers drop. `uv` is typed by its name only.
2. ROP FBX writes the UV sets by name (`groom_id` before `uv`), so Blender's import makes `groom_id` the render-active
   map: the anim cache and `wm.usd_export` then write it as `st` and keep `uv` as `uv`. The import step (W4b) must make
   the texturing map render-active (run "fbx_fix": then 100 % everywhere). A mesh whose only map is `groom_id` gets it
   written as `st` too.
3. ROP FBX without Convert Units gives Blender objects at scale 0.01 (the hair 1.6 cm tall); `convertunits` on gives
   scale 1 (`rig_cu.fbx`). Positions and maps are otherwise the same.
4. FBX import keeps the second map's name (`groom_id`) when written as a UV set. `lock_id` reaches Blender only through
   USD; with P4 (a) it never does, so in the shot `lock_id` is only in Houdini's own files (W4's rig USD).
5. Sizes (3 frames): anim cache 544 KB with UVs, 154 KB points only; `wm.usd_export` 0.83-1.10 MB; rig `.blend`
   0.32-0.59 MB; FBX 0.61-1.13 MB. Every export under 0.2 s, the rig publish cleanup ~2 s.

**What it decides.** `groom_id` is the match on every path the anim department uses (FBX import, skin, join / separate /
rename / apply / modifiers / re-sort, anim cache with UVs), provided the import step keeps `groom_id` off render-active
(item 2); no path is under 100 % where the map is carried. Reported breaks for section 5.5: a cache without
`groom_id` (points only, or `groom_id` written as `st`), plus S-ORDER's cases. `lock_id` cannot be the fallback in
the shot (lost by FBX import, Blender's FBX export and the anim cache): the fallback is the point-order table (P5).
**Not tested:** library overrides (ops ran on the imported file), a real ARP rig or automatic weights, a cloth sim,
Houdini's own USD writer for the rig mesh (pxr here; W4 writes it), UsdSkel (S-SKEL), shots longer than 3 frames
(S-ORDER has 48), any GUI.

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

**Result (t131, 2026-12-07, same session; sandbox `tests/t131_s_order/`, `NOTES.md` there).** S-UV's FBX (with
Convert Units, `uv` set render-active as W4b would) skinned to 3 bones, rig published by the add-on's cleanup, its
`wm.usd_export` read by hython for the table (61 meshes, 77 KB JSON, every point from `groom_id`; that USD holds no
`lock_id`, item 4 above). The rig publish opened in `blender -b`, 3 bones keyed over 48 frames (frame 1 at rest), one
case applied, then the add-on's anim cache: (a) Include UVs, (b) points only. Also measured: (a') a points-only cache
plus `groom_id` as one per-point (vertex) primvar, written by hython into the points-only file (what a writer change
could give), and (b') the table with a topology hash per mesh (faceVertexCounts / Indices) checked against the cache.
Truth: nearest rig point at frame 1.

| case | (a) UVs | (a') per-point `groom_id` | (b) table | (b') table + topology hash |
|---|---|---|---|---|
| nothing changed | right | right | right | right |
| mesh prims renamed | right | right | reported (61 meshes not in table) | reported |
| tubes joined into one mesh | right | right | reported | reported |
| a tube separated (tip half its own object) | reported (its cut ring is in both pieces: 8 points claimed twice) | reported | reported (count 105 / 194) | reported |
| points re-sorted (Sort Mesh Elements random) | right | right | **WRONG-silent, all 61 locks** | reported (topology differs) |
| a lock copied and mirrored with its UVs | reported (the original lock: two tubes on one cell) | reported | reported (copy not in table, original right) | reported |
| one tube's point count changed (2 dissolved) | reported (192 of 194) | reported | reported | reported |

Costs on 48 frames: points-only cache 6.84 MB; Include UVs **+5.70 %** (7.23 MB; +10-11 % after a join or a re-sort,
when the texturing map stops deduplicating between prims); groom_id alone as a UV map +5.61 %; per-point `groom_id`
**+1.41 %**. The UV cost is one block at default time, ~390 KB = about 2.7 frames of points, so it is ~2.7 / frames:
5.9 % on sh025 (46 frames), ~2.3 % on sh020 (121). Anim publish time with UVs against without: 0.91 against 0.90 s
(median of 7, another three spike sessions running; earlier runs 0.57 / 0.52), noise-level. Match in hython: once per
input change 0.02-0.05 s (a) / under 0.01 s (b) after reading the rest frame (0.01-0.04 s); per frame read 0.001-0.003 s
plus scatter into rig order under 0.002 s: inside the 0.05 s target with room.

**What it decides for P5.** (a) has no WRONG-silent case and (b) does (re-sort), so (b) as written is out as a primary
and also as a fallback unless it carries the topology hash (b'), which turns that case into "reported". **The disk
condition goes against P5 (a) as written:** Include UVs costs 5.7 % on 48 frames, over the 5 % limit (it passes only
from ~55 frames on; sh025 would be 5.9 %). The per-point `groom_id` (a') keeps (a)'s results on every case at 1.4 %,
but needs a change in the add-on's anim cache writer (write `groom_id` as a vertex primvar for a MONO rig mesh, not as
a face-varying UV map, and keep its name instead of `st`). For the lead to bring to the user: (1) P5 (a) with the writer
change (a') and (b') as the fallback; or (2) P5 (a) as written, accepting ~6 % on short shots; or (3) (b') only, which
reports instead of matching a renamed, joined or separated rig. W5's rule may also accept a cell point claimed twice
when the two coincide every frame (the separated tube then matches); not built here.
**Not tested:** library overrides (cases edited the opened rig publish directly, as a local override would), the
add-on's operator UI path (its session was driven directly), real ARP / Helen's rig, shots longer than 48 frames, a
`groom_id`-per-point writer inside the add-on (simulated by hython), cloth / Vellum, any GUI.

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

#### S-SHOT result (t132, 2026-12-07; sandbox `tests/t132_s_shot`, scripts and numbers in `data/`)

- **P6 stays (a).** Neither (b) nor (c) comes near the rule (p95 < 0.1 cm, max < 0.5 cm against (a); render
  < 1.3 x): their p95 is 17-53 cm and they render 2.4-6.5 x slower. The expectation held, and worse: (b) follows the
  head, not even the hair driver.
- **Set-up.** Sandbox copy of sh025 (`t113_v03_check/work/sh025_t79.hiplc`), the v0.3 groom + a Curl on
  `hair_back` (20 of 61 locks, radius 0.5, 0.16 turns / cm): 61 locks, 95,467 strands, 8,420,913 points. **Frames
  1-45, not 1-60**: the sandbox anim publish holds 0-45 (30 fps). (a) = output 1 (today's deform) through a
  usdexport SOP (`/groom/<lock>`, the publish attribute list), one file a frame in
  `02_fx/groom/publish/v001/char_Helen/sh025_groom.####.usd` + `publish_meta.json` in a sandbox project. (b) = stock
  Houdini Procedural: Hair LOP, Deform, Skin mode, on the rest groom (skinprim / skinprimuv to `Geo_Head`, rest
  primvar on the anim's head from the model), subframe samples 2. (c) = the same LOP, Deform with guides: Guide
  Reduce SOP guides (2000 and 8000), a per-frame guides-only cache as value clips, full rest hair grown from them.
  Each read by the MonoFX Loader (`load_shot`, the groom as clips under `/char_Helen/Groom`; for (b) / (c) the rest
  groom referenced at the same path), camera fixed on the head's path, dome + distant light, default material,
  1920 x 1080, Karma XPU, husk with `--allowed-procedurals basic`, one husk process a frame as the farm runs them.
- **Numbers** (medians; frames 10, 18, 26, 34, 42 for render, one warm-up frame first):

  | | (a) full cache | (b) Hair procedural, Skin | (c) guides 2000 | (c) guides 8000 |
  |---|---|---|---|---|
  | disk a frame | 126.9 MB (5.4 GB for 45 f) | 0 (128.8 MB rest once + 0.2 MB skin rest) | 4.24 MB (+ 5.7 MB rest once) | 13.2 MB (+ 17.8 MB rest once) |
  | write a frame | 0.58 s cook + 0.22 s write | none | 0.58 s cook (the HDA has no guides-only path) + 0.016 s | 0.58 s + 0.029 s |
  | render a frame (husk wall) | **15.2 s** | 36.0 s (2.4 x) | 72.3 s (4.7 x) | 98.4 s (6.5 x; f 42 took 567 s, an outlier) |
  | procedural expand a frame (in that wall time) | none | 9-14 s | 31-33 s | 42-52 s |
  | match p50 / p95 / max (cm) | reference | 15 / 50-53 / 81-93 | 1.1-1.4 / 17-18 / 124-130 | 0.5-0.8 / 17-18 / 123-129 |
  | locks with p95 over 0.1 cm (of 61) | 0 | 61 at f 5, 15, 35; 20-21 at f 25, 45 | 61 | 61 |
  | motion blur | time samples (clips), exact between frames | subframe samples, matches (a)'s blur size | same | same |

  Match: every 20th point of every strand by (`lock_id`, `id`) (id is unique only inside a lock), at frames 5, 15,
  25, 35, 45, the procedural run as husk runs it (`invokegraph.procedural`), its two subframe samples averaged.
  Roots stay on (p95 0.2-0.6 cm, the skin transfer), the error grows along the strand: (b) moves the rest hair
  rigidly with the head, so wherever (a) follows the animated hair driver the hair is off by up to 90 cm (render
  `renders/png/ab_0026.png`: (a) streams back, (b) hangs down). Worst locks (b): `hair_back_03` / 19 / 20 / 11 / 12;
  (c): `hair_back_17` / 07 / 16 / 08 / 09 (capture takes guides from a neighbouring lock with other motion). More
  guides lower p50 only. The Curl survives in (b) and (c) (it is in the rest), but placed wrong.
- **Blur.** (a): the loader's clips give time samples at whole frames, Karma interpolates (log: motion segments
  (-1, 0, 1) -> shutter -0.25 .. 0.25); interpolation between clip frames reads exact (0.0 cm). Move over the
  shutter, median lock p95 at f 5 / 15 / 25 / 35 / 45: 0.74 / 1.28 / 0.29 / 1.30 / 0.03 cm, (b) and (c) the same
  within 0.02 cm. Blur is present and right in all three.
- **Viewport: not measured** (no GUI, no headless GL draw). Proxy: (a) reads one frame file in 0.024 s; (b) and
  (c) show the rest groom at the model's place in /stage unless a Preview Procedurals LOP runs them, which costs the
  expand time above (9-52 s a frame).
- **Farm.** Farm PCs run Houdini 22.0.466 (HNTPC 22.0.368), RTX 3080-4090; Monos sends a work file's Solaris ROPs
  to husk. All three render there: (a) needs only the cache folder reachable; (b) / (c) run in husk's preframe
  (`runprocedurals.py`, allowed under `basic`, the default) and need the rest groom, skin rest and guide caches
  reachable. Not submitted to the farm in this spike.
- **Not tested.** Configure Guide Deform LOP (the other stock guide path); Generate mode (new hair, no ids to match);
  one procedural prim for all locks (one node per lock was needed: `deformedprims` takes one prim path); frames
  46-60; hair shader and lookdev binding; the made-mesh deform (not built). The machine was not quiet: other
  sessions' hython processes (up to 12, 0.5-5.7 GB each) ran through every timing; ratios between variants are
  what to read, not absolute seconds.

#### S-SHOT addendum: Configure Guide Deform, Point Deform per lock (t156, 2026-12-08; `docs/plans/grooming_guide_deform_spike.md`)

- **The path S-SHOT did not test.** Capture once at publish (guidedeform::2.0, Point Deform, mode Capture, Piece
  Attribute `piece`, capture kept as `pCaptPts` / `pCaptWeights`), rest groom one BasisCurves prim per hair-mesh prim,
  and in the shot a `rest` primvar on the anim publish's hair-mesh prims + Configure Guide Deform (Point Deform,
  deformer = that prim): Karma deforms at render, no per-frame hair file. It follows the hair driver, not the head,
  which is what sank (b) and (c).
- **Numbers** (Helen sh020, today's shot deform as reference, frames 10-120): SOP Point Deform with piece p95
  0.04-0.055 cm, p99 0.12-0.15, max 0.66-0.97, 0 locks over 1 cm; without piece max 3.3-4.9 cm. Karma render at frame
  60 against the cache: mean pixel difference 1.4 / 255, 0.6 % of pixels over 20. Against the lead's rule: p95 passes
  (< 0.1 cm), max does not (0.97 > 0.5 cm); render time not measured properly yet.
- **Open:** capture size (Maximum Points 100 made the rest layer 1.5 GB), motion blur, XPU, Goat, edited / drawn
  locks (today's FK path), and, once W2-W5 exist, the animated made mesh as the deformer instead of the hair driver.
  Wave W5b.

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

#### S-SKEL result (t133, 2026-12-07; branch `claude/grooming-v04-s-skel-b43b9a`)

Sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t133_s_skel/` (scripts, `test/` and `helen/` outputs with
`compare_final.json`). Houdini 22.0.466 hython, Blender 5.2.2 `-b --factory-startup`, headless only. Two rigs:
the 3-lock test rig (one lock per side, 6 bones each, groups `hair_bang` / `hair_back`, 42 joints, 8 x 24 tubes,
576 points) and Helen (`helen_v01.hiplc` copy, SPINES of the grooming node: 61 locks, joints from length 4-11,
**761 joints**, 8 x 24 tubes, **11,712 points**). The rig mesh is built by the spike from SPINES (frozen 8 x 24,
section 5.2), not from MADE_MESH (whose counts follow the Section). Every distance below is in cm (Helen's scene is
in metres); Blender's world is mapped back by a similarity fitted on the rest mesh (fitted scale 1.0000001).

**Nodes (what W3 / W4 reuse).** SOPs: a skeleton is points with `name` + 3x3 `transform` + `P` and parent->child
two-point polylines; `kinefx::jointcaptureproximity` (only to get a valid `boneCapture`: paths, capture
transforms), `captureattribunpack` -> the chain's own weights written into `boneCapture_index` / `_data` ->
`captureattribpack`; `kinefx::jointdeform` (rest skin, capture pose, animated pose) for the Houdini pose. FBX:
**`kinefx::rop_fbxcharacteroutput`** (inputs rest skin, capture pose, animated pose; `cliprangemode` "off" =
current frame; **`removejointscaling` on**). USD: LOP **`kinefx::sopcharacterimport`** (`restgeopath`,
`captureposepath`, `animposepath`), the stage flattened, then **fixed with pxr** (`usd_fix.fix`, below).
Joint Deform equals a numpy linear blend of the same weights to 4.5e-7 (units, i.e. 4.5e-5 cm).

**What Houdini writes, and the three traps.**
1. FBX keeps the dotted names. With Houdini's defaults (`outputunit` cm, `convertunits` on) the m -> cm conversion
   goes into the joints as a scale and Blender's FBX import puts every child joint 100 x too close to its parent:
   heads **28 cm** off, posed 8.6 cm. With **Remove Scaling from Joint Transforms** on: heads 4e-5 cm. (`outputunit`
   m gives the same file for Blender; `convertunits` off writes metres labelled cm, a 100 x small rig.)
2. UsdSkel: joint paths cannot hold a dot, so `joints` reads `c_hair_root_x/c_hair_bang_grp_x/...`, and Houdini
   writes **`jointNames` with the real names** (`c_hair_bang_05_01.l`). The Skeleton is authored with
   `purpose = "guide"` and `visibility = "invisible"`: Blender's USD import with its defaults makes **no armature**
   (it skips guide and invisible prims).
3. `bindTransforms` and `restTransforms` are **identity for every joint without skin weight** (root, groups,
   controls, end joints). Houdini reads it back fine (its importer uses the SkelAnimation), but Blender builds its
   rest from them: imported with guide / invisible allowed, heads **172 cm** off. Fix (`usd_fix.fix`, pxr, 6 lines):
   clear purpose and visibility, write `bindTransforms` = every joint's world rest and `restTransforms` = its local
   rest. W4 writes the rig USD this way (or authors the Skeleton with pxr itself).

**Numbers** (after the import prototype below; test rig / Helen; FBX = FBX and FBX with Ignore Leaf Bones, the same
numbers unless said):

| Check (limit) | FBX | FBX, Ignore Leaf Bones | USD (fixed) |
|---|---|---|---|
| Names exact (100 %) | 42/42, 761/761 at import | 39/39, 700/700 | path form at import (0 exact); **700/700 after renaming from `jointNames`** |
| End joints in the file / in Blender after import step | 3, 61 / 0 | importer drops them; last tail on the end joint within 5.0e-5 | 3, 61 / 0 |
| Parents right | 42/42, 761/761 | 39/39, 700/700 | 42/42, 761/761 |
| Heads (0.001) | 3.9e-5 | 3.9e-5 | 6.3e-6 |
| Tails on the next joint / end joint (0.001) | 635/635 within 4.8e-5 | same | within 6.3e-6 |
| Weights max diff (1e-4) | 2.9e-8 | 2.9e-8 | 2.9e-8 |
| Rest points (0.001) | 7.0e-5 | 7.0e-5 | 4.4e-5 |
| Posed, Houdini Joint Deform vs Blender (0.01) | 9.3e-5 | 8.4e-5 | 7.2e-5 |
| Posed, file as opened, no import step (0.01) | 9.1e-5 | 9.1e-5 | 7.4e-5 |
| Bone axes vs Houdini joint frame (X / Y / Z) | 0.028 / 0.0005 / 0.028 deg | same | 0.0006 / 0.0001 / 0.0006 deg |
| P15 on 696 chain bones (rule below) | 0 wrong | 0 wrong | 0 wrong |

Pose: `c_hair_root.x` and `c_hair_bang_05_03.l` (test) / `c_hair_back_01_03.l` (Helen) +30 deg about their own X in
both apps. Houdini reads its own files back: FBX 761 joints, positions 3.6e-5 cm, axes 1.4e-7 (its `transform` rows
carry the 0.01 unit scale), skin 1.2e-5 cm; USD 761 joints, 5.9e-6 cm, skin exact. Export time on Helen: FBX
1.2 s, USD 1.2 s (LOP + flatten + fix); files 6.4 MB FBX, 1.9 MB usda.

**Import step prototype for W4b** (`b_import.py`, what the numbers above went through): (1) FBX
`import_scene.fbx(automatic_bone_orientation=False)`, either Ignore Leaf Bones; USD `wm.usd_import(import_guide=True,
import_visible_only=False)` (needed only for a file Houdini wrote unfixed). (2) USD: rename every bone from the
Skeleton's `jointNames` (Blender bundles pxr; a bone rename through RNA renames its vertex groups). (3) Every
chain bone's tail on its chain's next joint, the last one on the end joint (or, for the last control after Ignore
Leaf Bones, its deform twin's tail), keeping Z (`align_roll`): **both importers guess bone lengths** (574 of 635
chain tails off on Helen, up to 4.1 cm FBX / 6.6 cm USD; heads and axes are exact). (4) Each deform bone takes its control's rest (head, tail, roll): FBX rounds each
bone's axes on its own (~0.017-0.028 deg), and Copy Transforms then showed 0.00085 cm at rest; after it 7e-5.
(5) End bones removed. (6) `use_deform` off on `c_*`, Copy Transforms on each deform bone from `c_` + its name
(world space; armature space gave the same). Blender keeps the rig mesh's Armature modifier from both formats.
No UV map came through either format here (the spike's rig mesh carries none: S-UV's question).

**What it means.**
- **P4 (a) holds**: Blender opens the FBX with every name exact, nothing encoded; Houdini / the shot read the USD.
  USD would also do for Blender (P4 (b)) only through the pxr fix and the jointNames rename, both ours to keep
  working; FBX needs neither. Remove Scaling from Joint Transforms is a must on the ROP.
- **USD names**: no encoding needed: `jointNames` carries them, and the path form is reversible anyway (every name
  ends `.l` / `.r` / `.x` and holds no other dot: `name[:-2] + "." + name[-1]`), as long as lock names hold no dot.
- **P15 (a) holds, with one rule made precise**: tested joint by joint against the lock's outward direction, Z
  flipped 180 deg between neighbouring bones **24 times** on Helen (the depth axis near the bone direction or the
  outward one). Rule that holds: **the chain's first joint takes Z on the outward side of the lock's depth axis;
  every later joint takes the side of the joint before it** (no flip). Then 0 / 696 wrong, 0 flips, and Blender's
  Y runs along the bone with Z where Houdini put it (0.028 deg). W3 should take "outward" from the scalp normal at
  the root (the spike used the lock root minus a point 8 cm under the roots' centre).
- **End joints**: present in both files (61 on Helen); both FBX ways land on the same rig after the import step.

**Not tested.** Caps on the tubes (spike tubes are open); a rig mesh made of one mesh per lock (one mesh here,
`hair_rig_mesh`); UV maps / `lock_id` through the export (S-UV's); animation in the files (rest only; the
pose was set in each app); re-import onto an existing rig keeping keys; bone shapes and parenting to `head.x`;
Blender 5.2's own USD export of the rig back to Houdini; locks longer than 11 joints (Helen's longest), 12 not hit;
dual-quaternion skinning; `usdchecker` on the fixed file; a GUI look at the rig.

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

#### S-ANIM result (t134, 2026-12-07; branch `claude/grooming-v04-s-anim-root-5ec895`)

Sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t134_s_anim/` (scripts, `out/`, `blender/`). Head `63278a8`
(lead branch merged), Houdini 22.0.466 hython, Blender 5.2.2 `-b`, the installed add-on (suite 0.1.47), headless
only. Helen's `helen_v01.hiplc` copy, fresh groom (no Curl / effects), 61 locks; sh025 frames 0-45 (30 fps), sh020
frames 0-120; rest frame 1. The rig-mesh tube is the lock's MADE_MESH (49 rings x 8 sides) resampled to **24 rings x 8,
11,712 points**; the scenes sit ~330 m from the origin, so all maths in float64.

**(1) Transfer** (`scripts/s_anim_transfer.py`; capture: each tube point's place on its MESH_CARRIED piece by
`xyzdist`, then per frame v0.2b's `piece_fk` / `piece_fit` deform, ported to numpy with slerp, 0.40-0.45 s a frame).
Two variants: **T-a** the plan's method (per-place piece fit), **T-b** with v0.2b's root-zone part one on.

| (limit) | sh025 T-a | sh025 T-b | sh020 T-a | sh020 T-b |
|---|---|---|---|---|
| Ring centres vs piece_fit centreline, p95 > 0.1 cm (lock-frames) | **0 / 2,806** (max 0.027) | 920 (all 20 back locks, max 1.97) | **1 / 7,381** (hair_bang_20 f13, 0.122) | 3 (max 0.124) |
| Tube centreline, joint turn in the root half, worst / over 30 deg | 35.5 / 92 | 28.3 / 0 | 6.8 / 0 | ~ T-a |
| Tube side lines, same | 48.5 / 276 | 31.8 / 46 | 8.0 / 0 | ~ T-a |

T-a passes the number that decides (sh020's one lock-frame is hair_bang_20's crumpling piece, 0.022 cm over). T-b
fails it on purpose (part one pulls the root zone off the piece) and differs from T-a by 0.19 cm on sh020 and 3.43 cm
on sh025. **But the T-a tube itself kinks near the root on sh025** (the piece fit follows the card, which bends hard at
the back): the made mesh inherits that, which S-ROOT then sees.

**(2) Blender-made anim** (`blender/scripts/`). **S-SKEL's rig was not ready, so the spike built its own minimal chain
rig**: armature `hair_rig` bone-parented to `head.x`, `c_hair_root.x` -> `c_hair_{back,bang,base}_grp.x` -> per lock a
chain `<lock>_NN.<side>` (4-12 bones by length, roll 0, 352 bones), linear skin between two bones, all in `HairRig_grp`
inside `CHAR_HELEN_RIG_PUBLISH`, saved as a sandbox rig publish v016 (from a copy of Helen's v015). Tubes are meshes
with UV maps `groom_id` (render-active, cell grid of 8 with 1 % gutter) and `lock_id`. The shot file links v016 with an
override hierarchy; the rig object is keyed so `head.x` matches sh025's (read from `sh025_anim_v003.blend`, armature
`rig.001`); `c_hair_bang_grp.x` swings 20 deg (30-frame period), `hair_back_05_01.l` 25 deg (20-frame period). Frames
**0-45** (sh025's range, not 1-60 as planned). Published with the add-on's own `UsdAnimCacheExportSession`, Include UVs
on (the Selection path: the hand-linked rig has no `<namespace>::Geo` collection), 61 tubes + `Geo_Head`:
`publish/v001/geo_sh025.usd`, 8.27 MB, 8 s.

- Read back (`scripts/check_blender_anim.py`, pxr): **61 / 61 tubes have 192 points at every time sample** (33-46
  samples each, the add-on's `PointSampleFilter` drops the still ones); `Geo_Head` 5,839 points.
- **`groom_id` arrives as `st`** (the add-on names the render-active map `st`), face-varying, **61 / 61 in the cell
  layout** written; `lock_id` keeps its name.
- Against the transfer T-a: unkeyed base locks within 0.013 cm (p95, median), max 0.03; keyed bangs up to 5.9 cm (the
  keys); back locks median 47 cm, because the minimal rig carries the back hair on the head only, while sh025's real
  hair follows the back and shoulders.

**What it means.**
- **P12 holds** with these anims: (1) T-a is the acceptance's transfer anim for W5 / W7 (sh020 and sh025), (2) the
  Blender anim exercises the publish path. Where they are: `t134_s_anim/out/<shot>/tube_anim.npz`, `tube.$F4.bgeo.sc`,
  `<shot>_rig_mesh_anim.usd` (T-a; `out/<shot>_p1/` T-b) and `blender/project/02_shots/sh025/01_anim/publish/v001/`.
- **W4 / W4b**: the shot must read `groom_id` from **`st`** when `groom_id` is missing (or W4 renames it at publish):
  that is the add-on's rule for the render-active map, not a loss. Point counts survive, so S-ORDER's UV route works
  for tubes at 24 x 8. The real rig (W3) must carry back locks on the spine / neck, not only `head.x`: on the head only
  they drift 47 cm in sh025.
- **P6**: the T-a kink on sh025 is the piece fit's, so a transfer anim is only as good as the card's motion; the pilot's
  real anim (no card) is what tells.

**Not tested.** The Blender anim on sh020; the add-on's own Link path (the `<namespace>::Geo` collection); a rig with
the S-SKEL import step; caps on published tubes; Curl / effects grooms; edited or drawn locks; dual-quaternion skin.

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

#### S-ROOT result (t135, 2026-12-07; branch `claude/grooming-v04-s-anim-root-5ec895`)

Sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t135_s_root/` (`scripts/s_root.py`, `table.py`, `matrix.py`;
`out/full_<run>.json`, `out/matrix.json`). Same head and versions as S-ANIM. **Every frame**, every strand: 99,927
strands, 3,449,394 points; sh025 frames 0-45 (2,806 lock-frames), sh020 0-120 (7,381); runs on S-ANIM's T-a
(`sh025`, `sh020`), T-b (`_p1`) and the Blender anim (`sh025_blender`, 0-45, scalp from the hip's sh025 body anim).

**Prototype.** Binding in VEX (each root's scalp prim and its uv at rest, on the coarse scalp of 1,566 points);
carrying and measures in numpy float64 (a VEX port not done). Each strand point is captured on its lock's tube (station
along the tube, offsets across in tube width / depth). Scalp-carried point = root on the animated scalp + (rest point -
rest root) rotated by R; tube-carried = the tube frame at its station. Blend = smoothstep(Z0, Z0 + Zb, s). R two ways:
**tube** (the tube frame's rotation at the root station) and **scalp** (Kabsch over the 16 nearest scalp points). Zones
1.5 / 1.5 cm, 1 / 2 cm, 10 % / 10 % as planned, plus 10 % / 30 %, 20 % / 20 % and 3 / 9 cm to find an edge.

**Statistics** (lead's grading, as `accept_v04` will): roots = the nearest-surface distance of 100 roots a lock to
the animated scalp, lock p95 over 0.1 cm counted, and **the single worst root** of any lock and frame; stretch of the
first 35 % = each strand's length / rest, **as lock p95 and as every strand's max (W7 gates on the max)**; joint turn
in the root half = lock p95, graded on sh025; frame-to-frame = hair move / tube move per lock, pairs whose tube moves
under 0.01 cm left out (a ratio of two float noises: 1,226 such pairs on sh020, 305 on sh025, 200 on Blender's);
folds = strands turning back on themselves; to_tube = how far the blend moves the hair off its tube beyond the tube
alone (cm, worst). t79 (v0.2b part one) used **the per-lock p95 of the first-35 % stretch, worst lock** for its 1.45
(its report: "first 35 % is 2.30 x its rest length at p95").

**Roots: met by every zone on every run.** 0 lock-frames over 0.1 cm; bound root vs animated scalp at most 0.00002 cm;
single worst root (nearest surface) **0.0078 cm sh025, 0.0086 cm sh020** (under 0.02). The tube alone (no zone) has 828
(sh025) / 1,131 (sh020) lock-frames over, worst p95 2.0 / 1.9 cm: the transfer tube's roots sit up to 2 cm off the scalp
(the card artefact v0.2b had too).

**The rest, tube rotation** (scalp rotation was worse everywhere: joint up to 87.8 deg, % zones failed stretch and
frame-to-frame, 20 % / 20 % gave 299 folds). Stretch p95 / strand max (1.45), joint worst p95 deg / lock-frames over 30,
frame-to-frame pairs over 1.4 (worst), folds, to_tube cm:

| Zone | sh025 (T-a) | sh020 (T-a; T-b the same) | sh025 Blender anim |
|---|---|---|---|
| none (tube only) | 1.230 / 1.236; 41.2 / 138; 0; 0; 0.018 | 1.306 / **2.385**; 116.8 / 10; 2 (1.47); **9**; 0.427 | roots fail (max 1.88); 1.000; 0.0 / 0; 0 |
| 1.5 / 1.5 cm | 1.252 / 1.263; **45.6 / 443**; 0; 0; 0.035 | 1.412 / **1.622**; 44.3 / 143; **4 (2.57)**; **9**; 0.441 | **1.546 / 1.771**; **92.0 / 67**; 0; 0; 0.232 |
| 1 / 2 cm | 1.252 / 1.263; **44.5 / 211**; 0; 0; 0.035 | **1.500 / 1.605**; 34.2 / 65; **2 (2.04)**; **9**; 0.427 | **1.550 / 1.727**; **70.1 / 33**; 0; 0; 0.183 |
| 10 % / 10 % | 1.273 / 1.279; **56.1 / 322**; 0; 0; 0.073 | **3.327 / 8.383**; 123.4 / 371; **2**; **9**; 0.427 | **2.972 / 5.559**; **102.6 / 133**; 0; 0; 0.032 |
| 10 % / 30 % | 1.262 / 1.270; 18.0 / 0; 0; 0; 0.344 | **2.976 / 6.784**; 96.8 / 113; **2**; **9**; 0.471 | **2.702 / 4.269**; **58.9 / 20**; 0; 0; 0.053 |
| 20 % / 20 % | 1.297 / 1.322; **34.2 / 46**; 0; 0; 0.372 | **2.786 / 6.408**; 105.8 / 193; **4**; **9**; 0.496 | **2.559 / 4.231**; **85.8 / 36**; 0; 0; 0.099 |
| 3 / 9 cm | 1.249 / 1.258; **42.0 / 184**; 0; 0; 0.047 | 1.044 / 1.059; 7.4 / 0; **54 (3.99)**; **10**; 0.660 | 1.051 / 1.073; 18.3 / 0; 0; 0; 0.686 |

sh025 on T-b: the same picture (10 % / 30 % passes, 18.2 deg, to_tube 0.321; 1.5 / 1.5 fails joint 64.1 / 138, 1 / 2
38.1 / 91, 3 / 9 39.5 / 92). sh020's joint is reported, not graded (the limit is sh025's).

**No zone size meets all the limits on both shots.** None of the three planned zones passes: 1.5 / 1.5, 1 / 2 and
10 % / 10 % fail the joint turn on sh025 (443 / 211 / 322 lock-frames over 30 deg), and 1 / 2 and 10 % / 10 % also fail
sh020's stretch (strand max 1.605 / 8.383). 1.5 / 1.5 fails sh020's strand-max stretch (1.622; its lock p95 1.412
passes) and frame-to-frame. The extra zones: **10 % / 30 % passes sh025 on both transfers** but fails sh020's stretch
(6.784) and the Blender anim; **3 / 9 cm passes the Blender anim and sh020's stretch and joint** but fails sh020's
frame-to-frame (54 pairs, 3.99) and sh025's joint (184), and moves hair 0.66 cm off its tube. sh020's 9 folds are in
every variant, the tube alone included (the transfer's, not the zone's).

**Causes.**
1. The transfer tube's roots sit up to 2 cm off the scalp (the card artefact): a short zone has to pull the root region
   that far within 1-3 cm of strand, which bends (sh025 joint) and stretches (Blender anim, whose back locks ride the
   head only and drift from the body-anim scalp, 1.88 cm).
2. The T-a tube's own root-half kink on sh025 (35.5 deg centreline, 48.5 side lines): the tube-carried half brings it
   in whatever the zone; only a zone long enough to hide it (10 % / 30 %) passes there.
3. Hair spreading wider than its tube in the root fan: a long zone keeps those points on the scalp-carried rotation
   far from the tube, which stretches them when the tube bends (sh020's % zones, strand max 6-8 x).
4. hair_bang_20's crumpling piece on sh020 (f9-f13; hair 2.80 cm against tube 1.09 cm at f12): the worst frame-to-frame
   pair on sh020 is that lock in every zone but 20 % / 20 % (hair_base_03 f100, 1.59).
5. The Blender anim's numbers mix the minimal rig's drift (cause 1) with the zone: its tube-only roots fail on back
   locks (1.88) and keyed bangs (1.64); base locks are at most 0.074.

**What it means.**
- **P7 has no zone to offer that meets every limit.** The root half of the limit is met by any zone; what fails is the
  zone fighting a tube whose root is not on the scalp. The lead brings this back before W5: the options the numbers
  support are (a) a tube whose root ring is pinned to the scalp at rig-mesh build and in the shot (W2 / W5: the rig
  mesh's first ring bound to the scalp like a strand root, so the zone has nothing to pull), then re-run S-ROOT;
  (b) 10 % / 30 % for sh025-like motion only, sh020 failing; (c) 3 / 9 cm, failing sh020's frame-to-frame on one lock
  and moving hair 0.66 cm off the tube. Recommended: (a), with **tube rotation** (scalp rotation failed everywhere).
- **P6**: the transfer anims carry the cards' faults (root lift, sh025 kink, hair_bang_20's crumple); W7's acceptance
  on them will fail for those reasons, not the zone's, unless the tube's root is pinned. A real animator's anim (no
  card) is needed to judge the zone itself.
- **W4 / W4b**: the shot binds strand roots to its own scalp (input 4) and must get a tube whose root moves with that
  scalp; the rig must carry back locks with the body (S-ANIM).
- **Cost**: numpy 2-2.6 s a frame for all strands (binding once 4 s); a VEX port's cost not measured.

**Not tested.** A VEX port and its cost; Curl / effects grooms (fresh groom only); edited or drawn locks; the Blender
anim on sh020; the Blender anim against its own `Geo_Head` scalp (the hip's sh025 body anim was used); item 10's t56
measure (a centreline proxy only); a tube with a pinned root (option (a)).

#### S-ROOT re-run (pinned tube root) (t135, 2026-12-07; branch `claude/grooming-v04-s-anim-root-5ec895`)

The user picked option (a) for P7 ("Pin tube root, re-run"). Same sandbox, new folder `t135_s_root/out_pin/`
(`<run>.json`, `matrix.json`, smoke runs in `smoke/`); `scripts/s_root.py` with env `S_ROOT_PIN=<fade rings>`,
`scripts/matrix_pin.py`. Head `9d413a5` (lead branch merged). Every frame of sh025 T-a / T-b, sh020 T-a / T-b and the
sh025 Blender anim, tube rotation only, same grading as above.

**The pin.** Each lock's root ring centre is bound at rest to the rest scalp like a strand root (nearest prim + its
parametric place). Per frame a rigid copy of the lock's rest tube rides the animated scalp there (bound place +
(rest point - rest bound place) x R, R the scalp rotation of the `scalp` variant: Kabsch of the 16 nearest scalp
points), and the tube = mix(rigid copy, animated tube, smoothstep(0, n, ring)): ring 0 is the scalp's, rings past n
the anim's. A **translation-only pin** was tried first (the ring centre moved onto the scalp, the ring keeping the
piece fit's rotation; fade 2, sh025 every 15th frame): back-lock roots of the tube alone stayed 1.92 cm off and the
tube's kink grew (37.0 deg, 24 lock-frames over 30, against 35.4 / 8), so the ring's rotation is pinned too.

Fade length (sh025 T-a, every 5th frame; tube root-half kink against rest, worst deg / lock-frames over 30, centreline
then side lines; unpinned 35.4 / 20, 48.5 / 70):

| Fade | Centreline | Side lines |
|---|---|---|
| 2 ring spacings | 46.3 / 98 | 50.9 / 160 |
| 4 | 38.4 / 151 | 53.3 / 159 |
| **6 (used for the full runs)** | 35.6 / 55 | 43.9 / 68 |

A short fade makes its own bend at the pin (2.5 cm of correction over 1-2 ring spacings); 6 is the least harm, not
a fix. Full runs, fade 6: how far the pin moves ring 0 (worst / p95, cm): sh025 T-a **2.57 / 2.06**, T-b 1.58,
Blender 1.51 / 0.35, sh020 **0.62 / 0.17** (sh020's tube root is already near the scalp). sh025's root-half kink is
**not gone**: centreline 35.5 -> 35.6 deg (lock-frames over 30: 92 -> 250), side lines 48.5 -> 43.9 (322 -> 313); T-b
28.3 -> 28.7, 43.9 -> 43.9. The tube alone's roots: sh025 828 -> 271 lock-frames over 0.1 cm (single worst 2.51 ->
1.58), Blender 956 -> 425 (2.36 -> 1.86), sh020 1,131 -> 1,109 (2.71 both): a pinned ring centre does not put a wide
lock's roots on a curved scalp; the strand root zone still does that.

**Why the kink stays: sh025's tube is bent the same at every frame.** hair_back_13's centreline is 35.4 deg off its
rest bend at frames 0, 1 (the rest frame), 2, 5, 10, 20, 30 and 45 (hair_back_06 27.7, _07 28.1, unchanged too): the
sh025 hair mesh's pose differs from the groom's rest shape before any motion, and the pin (a root treatment) cannot
change a bend 4-7 cm along the strand (where the strand joints over 30 deg sit, s p50 3.6-7.1 cm).

**Numbers, pinned, fade 6** (stretch lock p95 / strand max; joint worst p95 / lock-frames over 30; frame-to-frame
pairs over 1.4; folds; to_tube cm). Roots: every zone, every run, 0 lock-frames over 0.1, single worst 0.0078 (sh025)
/ 0.0086 cm (sh020).

| Zone | sh025 T-a | sh025 T-b | sh020 T-a (T-b identical) | sh025 Blender |
|---|---|---|---|---|
| 1.5 / 1.5 cm | 1.276 / 1.327; **59.0 / 281**; 0; 0; 0.018 | 1.276 / 1.314; **58.0 / 50**; 0; 0; 0.020 | 1.412 / **1.622**; 44.3 / 143; **4**; **9**; 0.441 | **1.546 / 1.771**; **89.0 / 65**; 0; 0; 0.232 |
| 1 / 2 cm | 1.275 / 1.326; **45.8 / 282** | 1.276 / 1.313; **36.2 / 46** | **1.500 / 1.605**; 34.2 / 65; **2**; **9** | **1.550 / 1.727**; **45.0 / 32** |
| 10 % / 10 % | 1.375 / 1.406; **53.6 / 908** | 1.368 / 1.402; **52.4 / 773** | **3.327 / 8.383**; **2**; **9** | **2.972 / 5.559**; **102.6 / 138** |
| 10 % / 30 % | 1.374 / 1.381; 22.1 / 0; 0; 0; 0.337 | 1.368 / 1.375; 20.2 / 0; 0.340 | **2.976 / 6.784**; **2**; **9** | **2.702 / 4.269**; **58.9 / 20** |
| 3 / 9 cm | 1.306 / 1.352; **56.7 / 545** | 1.302 / 1.342; **35.9 / 101** | 1.052 / 1.067; 8.0 / 0; **52 (3.99)**; **10**; 0.661 | 1.085 / 1.113; **31.1 / 1**; 0; 0; 1.020 |
| 1 / 1 cm | 1.275 / 1.326; **107.0 / 325** | **116.6 / 53** | **1.942 / 2.347**; **2**; **9** | **2.054 / 2.297**; **104.5 / 109** |
| 0.5 / 1 cm | 1.275 / 1.326; **109.0 / 325** | **118.7 / 53** | **2.466 / 3.242**; **2**; **9** | **2.467 / 2.831**; **105.8 / 103** |

(cells shortened where a run's other columns are 0 / clean; full rows in `out_pin/matrix.json`). sh020's numbers equal
the unpinned run's to the last digit for every zone (per lock-frame stretch moved at most 0.008): its pin is 0.17 cm at
p95 and its failures sit in hair_bang_20 / hair_bang_03 and the root fan, not at a lifted root.

**No zone size meets every limit on all runs, pinned or not.** The smallest zone that passes sh025 (T-a and T-b) is
still **10 % / 30 %**, failing sh020 (strand max 6.784, frame-to-frame, folds) and the Blender anim (stretch 4.269,
joint 58.9). Smaller zones than the planned ones (1 / 1, 0.5 / 1 cm) are worse everywhere: the shorter the zone, the
sharper the bend between scalp-carried and tube-carried (joint 105-119 deg). 3 / 9 cm comes closest on sh020 and the
Blender anim but fails sh025's joint and sh020's frame-to-frame, and moves hair up to 1.02 cm off its tube.

**Why none can, on these anims.** Two failures sit in the test anims themselves, before any root zone:
1. **sh020: 9 folds and hair_bang_20's crumple are in the tube alone** (tube-only: 9 folds, strand-max stretch 2.385,
   frame-to-frame 1.47 at hair_bang_20 f9). Every variant keeps them, so sh020 fails folds whatever the zone.
2. **sh025: the tube is bent up to 35.4 deg against the groom's rest at every frame** (above). The joint limit
   (frame minus rest) then grades that pose: the tube alone has 138 lock-frames over 30 (unpinned), and only a zone
   long enough to replace the bent part with the rigid scalp-carried shape (10 % / 30 %) passes, at 0.34 cm off the tube.
The Blender anim adds the minimal rig's own fault (back locks on the head only, S-ANIM).

**What it means.**
- **For W2 / W5: do not build the pin for the root zone's sake.** With any strand root zone the roots are met
  already (0.0086 cm worst); the pin does not reduce the joint, stretch or frame-to-frame failures, and a fade under
  6 ring spacings adds a bend. If W5 wants the tube itself on the scalp (drawing the rig mesh, collisions), the recipe
  that works is the one above: root ring centre bound at rest (prim + parametric place), a rigid scalp-carried copy
  of the rest tube with the Kabsch scalp rotation, faded over 6 ring spacings; a translation-only pin is not enough.
- **P7 is not decidable on these anims.** The limits are not loosened here; what fails them is the input: a
  transfer anim from cards (folds and crumple on sh020, a fixed 35 deg pose bend on sh025). The lead's options, for
  the user: (i) judge P7 on an anim without card faults (the pilot's real animator anim, or a cleaner Blender anim
  on a rig that carries back locks with the body), keeping every limit; (ii) take 10 % / 30 % for now (the only size
  passing sh025), knowing sh020's transfer anim fails it for its own folds; (iii) grade the joint against the shot's
  rest frame instead of the groom's rest, which changes what the limit measures and is the user's call, not a spike's.
  Recommended: (i), with 10 % / 30 % kept as the fallback in W5's code path until then.
- **W7 / accept_v04**: on these transfer anims W7 will fail sh020 (folds) and sh025 (joint) for the anim's reasons.
  The acceptance should report the tube-alone numbers beside each zone so an input fault is told from a zone fault.

**Not tested.** Fade lengths other than 2 / 4 / 6 on full runs (2 and 4 on sh025 every 5th frame only); the pin with
the `scalp` strand rotation; a pin bound to several scalp points (a ring wider than the scalp's curvature); the
Blender anim on sh020; joint graded against the shot's rest frame (option iii); a VEX port.

#### S-ROOT on a clean anim (t136 + t135, 2026-12-07; branch `claude/grooming-v04-s-anim-root-5ec895`)

The user picked option (i) ("Judge on a clean anim"); 10 % / 30 % is W5's default meanwhile, no pin. Head `29885f7`
(lead branch merged). Clean anim: sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t136_clean_anim/`
(`scripts/clean_anim.py`; `out/<shot>/rig_mesh.$F4.bgeo.sc` = W2's whole rig mesh per frame with its caps, UVs and
attributes, `tube_anim.npz` = the tubes for `s_root.py`, `tube_check.json`; `out/lock_names.json`). Grading:
`t135_s_root/out_clean/<shot>.json`, `matrix.json`. Every frame, sh025 0-45 and sh020 0-120, tube rotation, the
grading of the blocks above.

**The method, and why.** Source: **W2's rig mesh (output 3, `RIG_MESH`)** of Helen's fresh groom at the rest frame:
61 locks x (24 rings x 8 sides + 2 caps) = 11,834 points, rest = the groom's rest, same lock order as the transfer.
Motion: per ring, only the transfer tube's (T-a) **rotation since the shot's rest frame** is kept, laid on the rig
mesh: A_r(f) = F_r(f) F_r(ref)^T S(ref) (F_r the transfer's ring frame, ref = rest frame 1, S(ref) the scalp's
rotation rest -> ref at the lock's root, Kabsch of the 16 nearest scalp points). At the rest frame the rig mesh is
its rest carried rigidly by the head; after it each ring turns as the shot's tube turned since then (head, body and
hair motion of the shot's anim). Positions are an FK chain with the rig mesh's own rest lengths: ring 0's centre rides
the animated scalp (bound at rest like a strand root), each next centre = the one before + the polar mean of the two
rings' rotations x the rest segment; ring points and caps follow their ring. No translation comes from the transfer,
so its root lift (2 cm) and the card's rest shape (sh025's fixed 35 deg) drop out by construction, and the method
cannot stretch a tube; what it cannot drop is a card's **bending motion** (its rotations), which it carries. Chosen
over a keyed chain per lock (the other option) because a chain would need its own bone count and fitting, the
place where a method kink would come from; this keeps the rig mesh's 24 rings as the joints. 11 s (sh025) / 28 s
(sh020) for the whole anim.

**The tube alone first** (`tube_check.json`; joint turn frame minus rest, s6's fold rule on the centre line):

| | sh025 | sh020 |
|---|---|---|
| Segment length / rest | 1.000000 (min / max within 5e-12) | same |
| Root-half kink, worst deg / lock-frames over 30 | **0.16 / 0** | **13.2 / 0** |
| Whole-tube kink, worst / over 30 | 0.17 / 0 | 92.7 / 269 (all bangs) |
| The transfer's own kink against its rest frame (what is carried) | root half 0.63, whole 0.64 | root half 11.7, whole 147.0 |
| Folds (turning +90 deg, or a joint over 90) | **0** | **528** lock-frames: turning only, 2 joints over 90 (hair_bang_20 f10-11); hair_bang_20, _03, _01, _07, _12, _18 |
| Strand-roots of the tube alone off the scalp, single worst | 3.17 cm (hair_back_03 f31) | 2.66 cm |

So the method makes no kink or fold of its own: every bend it shows is below the transfer's own bend since the rest
frame (hair_bang_20 92.7 against 97.9 deg at f13). sh025's hair hardly bends after the rest frame (0.6 deg): its
clean anim is the head and body motion. sh020's bangs bend a lot: hair_bang_20's crumple (f8-13, up to 92.7 deg)
and a long swing of the bang group (f60-100). W2's rig mesh's root ring centre sits up to 2.55 cm off the scalp at
rest (the lock's section about its spine root), and the ring turns with the hair, not the head: at hair_back_03 f31
(the body turning the back hair against the head) its roots swing 3.17 cm off the scalp. Strand root zones bring them
back.

**Numbers** (stretch lock p95 / strand max; joint worst p95 / lock-frames over 30; frame-to-frame pairs over 1.4,
tube moving 0.01 cm or more; folds; to_tube cm). Roots: every zone, both shots, 0 lock-frames over 0.1 cm, single worst
0.0078 (sh025) / 0.0086 cm (sh020).

| Zone | sh025 clean | sh020 clean |
|---|---|---|
| none (tube only) | roots fail (3.17); 1.001 / 1.002; 0.5 / 0; 0; 0 | roots fail (2.66); 1.344 / **2.358**; (56.8 / 86); 0; 0 |
| 1.5 / 1.5 cm | 1.062 / 1.112; **76.7 / 12**; 0; 0; 0.015 | **1.553 / 1.660**; (75.2 / 156); **1 (1.49)**; 0; 0.560 |
| 1 / 2 cm | 1.058 / 1.097; **64.1 / 5**; 0; 0 | **1.603 / 1.766**; (61.2 / 129); 0; 0 |
| **10 % / 10 %** | **1.077 / 1.157; 25.7 / 0; 0; 0; 0.026: passes** | **3.083 / 8.010**; (114.9 / 365); 0; **54** |
| 10 % / 30 % | 1.063 / 1.139; 1.2 / 0; 0; 0; 0.122: passes | **2.643 / 6.669**; (87.9 / 149); 0; 0 |
| 3 / 9 cm | 1.049 / 1.054; 23.8 / 0; 0; 0; 0.018: passes | 1.026 / 1.044; (10.5 / 0); **32 (2.02)**; 0; 0.578 |
| 1 / 1 cm | 1.092 / 1.163; **81.2 / 14** | **2.148 / 2.735**; (84.0 / 358); 0; 0 |
| 0.5 / 1 cm | 1.095 / 1.165; **82.9 / 15** | **2.412 / 2.793**; (82.9 / 345); 0; 0 |

(sh020's joint in brackets: reported, graded on sh025 only.)

**Result.** On the clean anim the cards' faults are gone (no rest-pose bend, no root lift, no stretch or kink from
the method), and **sh025 is met: the smallest zone that meets every limit there is 10 % / 10 %** (3 / 9 cm and
10 % / 30 % pass too). sh025's short zones fail only the joint, only at hair_back_03 / _19 / _05 f29-32, where the
root ring swings 3.17 cm off the scalp and 1-3 cm of zone bend it back. **On sh020 no zone meets every limit:**
- stretch (W7's strand max) fails every zone but 3 / 9 cm: the bangs' own bending stretches the outer strands of a
  wide bang lock, already 2.358 in the tube alone (hair_bang_19 / _20 / _03); a % zone on a long bang strand is
  long and stiff and makes it worse (6.7-8.0), 1-1.5 cm zones add a little (1.66-1.77);
- **3 / 9 cm fails only frame-to-frame**: 32 of 7,381 pairs, all bangs (hair_bang_20 15, _19 9, _07 6, _08 1) and
  hair_base_03 1, worst 2.02 at hair_bang_20 f12 (hair 4.41 cm against its tube's 2.18): a 3 cm scalp-carried root
  and a 9 cm blend swing with the root's turn on a lever longer than the tube's own bend near the root;
- 10 % / 10 % adds 54 folds on hair_bang_20 (f67 on).
The limit sh020 fails is a bang one, and its cause is the bangs' bending in sh020's transfer (hair_bang_20's crumple
and the group's swing), which a clean anim made from the transfer still carries. Whether an animator would bend the
bangs that way is what this anim cannot tell.

**What it means.**
- **P7**: from the clean anim, 10 % / 10 % (smallest, sh025) or 3 / 9 cm (the only zone close on sh020, failing
  frame-to-frame on four bang locks). 10 % / 30 % (W5's default now) passes sh025 but fails sh020's stretch at 6.67,
  worse than 3 / 9 cm there. **By lock kind** (every limit, both shots): back locks pass with 10 % / 10 % and
  10 % / 30 % (3 / 9 cm too), never with 1-1.5 cm zones (sh025's joint); base locks pass with every zone, 0.5 / 1 cm
  included, but 3 / 9 cm (one sh020 frame-to-frame pair, hair_base_03); bangs pass every zone on sh025 and none on
  sh020. So the one open case is sh020's bangs. For the user: **3 / 9 cm** if one zone for every lock (closest on
  the bangs, failing 31 bang pairs), judged again on the first real bang anim; or a zone per lock kind (10 % / 10 % on
  back and base locks, the bangs' zone decided on a real bang anim) if W5 can carry it. No limit is loosened here.
- **W5**: strand roots must be bound to the scalp by the zone, never left on the rig mesh: W2's root ring is up to
  2.55 cm off the scalp at rest and turns with the hair. **W7 / accept_v04**: use these clean anims (`t136_clean_anim/
  out/sh025`, `/sh020`, input 2 = `rig_mesh.$F4.bgeo.sc`) and report the tube-alone numbers beside each zone.
- **W2**: none (the rig mesh read as specified: 24 x 8 + 2 caps per lock, same lock order, caps at their ring centres).

**Not tested.** The clean anim as a USD through the add-on (bgeo and npz only); `groom_id` matching in the shot (the
bgeo keeps W2's attributes but W5's reader was not run); a keyed chain per lock (the other method); a per-lock-kind
zone; the Blender anim made clean; Curl / effects grooms; a VEX port (numpy 1.8 s a frame).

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
- Point order: lock by `lock_id`, then ring root to tip, then side from the section's +width axis turning towards
  the depth axis (tangentu x width axis, side S/4 on it; counter-clockwise seen from the tip), as W1a's outline,
  made_mesh and the section tables turn (lead's call on W2, 2026-12-07: "seen from the root" was the other way round);
  caps by a fixed fan. Deterministic across processes (v0.3's lesson: VEX `sin()` and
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

Lead's calls for W3 logic (077, 2026-12-07, 085's ten questions in the notes folder `w3_logic_questions.md`; all
inside the user's picks): joint count follows the handle formula (`logic.handle_count`, ceil(cm / 8) + 1, 4-12); P8's
centre band is 1 cm wide (|x - centre| <= 0.5 cm), left = +X; a clashing chain base gets `b`, `c`...; group bones are
frozen by group id; a gone chain stays in the record and the export (removal is Blender's, P10); Rename bones
re-derives names from the lock's current name and side; **each chain's Z side is frozen at its first publish like its
names** (later publishes keep it for the first joint, the rest continuous; a depth axis turned past 90 deg keeps the
side with a warn line), since a flip between publishes would break anim on those controls; `c_hair_root.x`'s position
is an input to `rig.py`, chosen by W3's network half.

#### P8 side rule and override (2026-12-14; branch `claude/grooming-p8-lock-side`, sandbox `tests/t211_p8_side/`)

- **The user's pick (2026-12-14, "Tip 6 cm + A")**, replacing P8 (a)'s root: a lock's Auto side is its TIP's x against
  the rest scalp's centre plane, centre band 6 cm (|x| <= 3 cm reads `.x`), +X = `.l`; frozen with the names at the
  first publish. Why: Helen's units, centre (x = 0 within 0.05 cm), axis and root were all right, but her fringe and
  crown base locks (26) start within +-0.6 cm of one parting point and fan out (hair_base_08: root +0.15 cm, tip
  -9.5 cm), so no band on the root can tell. Against 091's hand list (which this session checked lock by lock): root
  1 cm 29 / 61 differ; guide mean x 4 cm 0 (0.28 cm to spare); tip x 6 cm 0 (x locks end <= 2.52 cm, sided >= 4.14).
- **Override** (mockup A): `Lock.side` (None = Auto, written only when set), the Side menu under Motion in Properties
  (Auto (Right) | Left | Right | Centre), one undo step for every selected lock, "mixed" when they differ; the line
  under it says what the bones end in, amber with a warning sign when a published chain keeps another side. A
  published lock's bones take a new side only through Rename bones (it re-derives name and side), as a rename does.
- **Measured:** accept_v04 `--only i5` 5 / 5 PASS, `i5_sides_of_helen` 27 l / 25 r / 9 x = the hand list, 0 differ.

#### W8 F1: Publish locked after an undo (fix, 2026-12-14; branch `claude/grooming-publish-lock-fix`, sandbox `tests/t215_publish_lock/`)

- **The bug (W8 check 146, F1, High; the user: fix it first).** Publish writes the scene's copy of the record as its
  own undo step; one Ctrl+Z, or the scene closed without saving and reopened, left no copy, P2 refused every publish
  after ("v001 has a hair rig and this scene has no copy of it") and nothing in the panel took the record back; the
  review strip said "61 new".
- **The fix (`rig.adoption`, pure; `grooming_rig.adoption_of` / `adopt` / `adopt_rig`).** A scene whose copy is
  missing or OLDER than the folder's newest `rig_map.json` takes that record, unchanged, when every chain still live
  in it finds its lock by lock id with the lock name it was published with: Publish does it by itself, one undo step
  "Use v001's bone names", and the result line ends "took v001's bone names from its publish". Else Publish refuses,
  and the review strip says which chains have no lock here or have their id under another name, its accent button
  "Use v001's bone names" in Publish's place (no dialog): taken by hand, a missing lock's chain is gone at the next
  publish (W3), a renamed one keeps its bones' names. Pending renames the record already holds are dropped. A copy
  at the same version that differs, or one ahead of the folder, is still P2's refusal (taking the folder's record
  would undo what the scene says was published). Why id AND name for the automatic case: a scene of another groom
  published into the same folder has lock ids from 0 too; the name makes a wrong match unlikely, and the button covers
  a lock renamed since.
- **Undo (decided here).** The record write after Publish stays its own undo step: the copy lives in the groom's own
  parm, so ANY undo past the publish (the edit before it too) brings an older copy back, whatever this step is; going
  outside undo would not stop that, and would hide what an undo takes away. What keeps Publish open is the adoption.
- **The review strip** counts against the published record when the scene has none or an older one ("61 frozen",
  never "61 new"), with the line "Bone names from v001's publish: this scene had no copy of them" when it shows.
- **accept_v04_rig_publish's P2 step** now refuses a copy of v003's version that differs from v003's record (the
  v002 copy it used is older, and is now taken: it records the review against v003 instead).
- **Measured** (hython, Helen `helen_v01`, `t215_repro.py`, `out2/` and `out/`): undo, and reopen as last saved:
  before the fix "Publish refused"; now the review reads 0 new / 61 frozen (auto), v002 publishes "took v001's bone
  names", then a second undo (of v002's record step, the copy back to v001) and v003 "took v002's bone names". v002 and
  v003 against v001: rig_map.json chains (names, sides, controls / deform / end, gone), group bones, the rig USD's 857
  joint names and the FBX's 857 all equal. Partial (one published lock's id under another name): refused with the
  line, "Use v001's bone names" takes them (review 61 frozen after), v002 equal the same way. A groom that never had a
  rig: v001 on this branch and on main e5964a9 byte-equal (rig_map.json, grooming_data.json; USD / FBX joints equal).
  accept_v04 `--only i5,i6` 12 / 12 PASS (the P2 row: refused on a differing v003 copy, v004 not written; the older
  copy reviewed as 60 frozen against v003). pytest `test_grooming_rig_adopt.py` (7), `test_grooming_bones_panel.py`
  (+3); grooming pytest 2269 passed. No GUI test.

#### W8 report F3: Modelled mesh frame cost (fix, 2026-12-14; branch `claude/grooming-modelled-mesh-speed`, sandbox `tests/t220_mm_speed/`)

- **The finding (W8 report F3, Medium-High; the user: "Fix all three").** sh025 with the 20 back locks on Modelled
  mesh cooked 1.66 s a frame (item 11 allows 1.1 s); item 11 timed the rig mesh alone and item 16 had no time row.
- **Where it went** (hython `hou.perfMon`, sh025 f15, main a19f1178, rig mesh + cards in input 2): ANIM_CARDS 548 ms
  (414 of them `createPoints([Vector3()] * 196,202)`), RIG_TOPO 360 ms and RIG_SHOT 144 ms listing and hashing the
  cards' 780,000 of 832,000 corners every frame (the rig mesh itself is ~12,000 points), mm_piece_fit 135 ms (v0.2b's
  own fit: the back locks hold 1.5 M of the 1.67 M window entries), groom_rig 320 ms (the rig path, unchanged).
- **The fix.** `rig_tubes_only` / `rig_tubes_points` before RIG_TOPO drop the faces `_build_mesh` leaves out (every
  corner groom_id (0, 0)) and then the points no face uses, so the kept mesh and P[keep] are what they were;
  ANIM_CARDS merges a kept geometry of n points and keeps its rest side and name match (`modelled.card_index`) while
  its inputs have not cooked again; `mm_piece_samples` empties the other locks' windows once at rest.
- **Measured** (prof.py, one hython at a time, median of frames 12-20): sh025 1.684 -> 0.863 s, sh020 1.590 -> 0.857 s;
  first frame 13.4 -> 11.7 / 12.6 -> 11.5 s. Output 1 byte-equal to main: sh025 frames 11-20, sh020 11-16 with the back
  locks on Modelled mesh; all rig mesh byte-equal too (one run hit lock 40's known cold-cook variant, 1 ulp at 326
  units on 61 points; the rerun was byte-equal). accept_v04 `--only i11,i16` (sim-base = main a19f1178): every row
  PASS; i11 sh025 0.449 s / match 0.209, sh020 0.536 / 0.143; the new `i16_<shot>_frame_cook_modelled` (timed alone,
  frames 11-20) sh025 0.796 s, sh020 0.860 s. pytest grooming 2372 passed. No GUI test.

#### W8 re-check: Modelled mesh frame cost on sh025 (fix, 2026-12-15; branch `claude/grooming-sh025-speed`, sandbox `tests/t224_sh025_speed/`)

- **The finding.** The independent W8 re-check (main dad6320b) read item 16's frame at 1.245 s on sh025 (limit 1.1 s)
  and 0.979 s on sh020, against F3's 0.80 / 0.86 s.
- **Load or cost.** Both: main measured the same way here gave 1.37 / 1.14 / 1.07 s on sh025 and 1.08 / 1.08 / 1.10 s
  on sh020 with the machine at 22-42 % CPU (another session's hython, a GUI Houdini), first frame ~8.5-11 s against
  F3's 7.3 s on an idle machine. #166 (Length range) changed no node of this path. So the code was under the limit
  only on a quiet machine.
- **Where it went** (perfMon, sh025 f15, main ec4dc27e, 1.20 s): `groom_rig` 418 ms (the shot deform writing 3.4 M
  points with `setpointattrib` from a prim wrangle, the 0.9 M of the Modelled-mesh locks included, which `groom_mm_put`
  overwrites after), `mm_piece_fit` 120-165, input 2's USD unpack + hair in the scene 213, `groom_mm_put` 43-79,
  `rig_tubes_only` 68-74 (VEX `removeprim`), RIG_SHOT 36-54, ANIM_CARDS 31-48.
- **The fix.** The shot deform is a prim pass (per strand: which way it moves and its frames; it leaves out the
  strands the mm branch puts back) and a point pass doing the same operations in the same order: 418 -> ~33 ms. The mm
  put the same way: 43 -> 13 ms. `rig_tubes_only` marks the faces and a Blast removes them: 68 -> ~9 ms. Display path
  alike.
- **Measured** (i16's run, `accept_v04_modelled.py run --mode mixed --back --no-ref`, frames 11-20, median after the
  first, main and this build interleaved, CPU 22-42 %): sh025 1.37 / 1.14 / 1.07 -> 0.51 / 0.62 / 0.64 s, sh020
  1.08 / 1.08 / 1.10 -> 0.61 / 0.60 / 0.64 s. Output 1's points, frames 11-20, 3 runs a build: main itself
  gives two variants on each shot, apart on lock 40 only (49-64 points, at most 0.0078 cm, 1-2 float steps at that
  distance from the origin), and every run of this build is bit-equal to one of them on every frame. sh025 f15 only:
  output 1's attribute names and the display path's `disp_rig_ok` points equal.
- **Accept** (`accept_v04.py --only`): i11 and i16 PASS on both shots, in two runs (the first run's i16 processes
  ended at once with no output, cause not found; i16 was run again alone). Frame median i16 0.659 / 0.452 s, i11
  0.261 / 0.316 s (sh025 / sh020, limit 1.1 s).

#### W8 F3: grooming-check after Measure (fix, 2026-12-14; branch `claude/grooming-measure-check-fix`, sandbox `tests/t218_measure_check/`)

- **The finding (W8 check 146, F3, Medium; the user: fix it).** Fresh Helen (defaults, fresh Detect), at rest, Measure
  all 61 locks: grooming-check 2 / 34 failing -> 10 / 49 (reproduced on main a19f1178 to the digit).
- **Causes and fixes** (notes in `tools/fx/grooming/CLAUDE.md`, "grooming-check after Measure"):
  1. Real defect: `fx_section` lays a non-rail measured lock's points again and lost strand_smooth's root relax:
     hair_back_03 / 11 turned 100-140 deg at u 0.025 on ~90 % of strands. New `fx_section_relax` (first fifth, at
     corners over 40 deg only).
  2. Real defect: round 1's path (no rails) read leaning end loops as width (hair_back_20 / 04 11.4 cm at 0.86, twins
     on rails 5.6). `loop_record(cut_tip=False)`: the card's cut sections, round 1's tip, the tip never wider than the
     nearest cut.
  3. Check that does not fit measured locks (changed, for the user to confirm): Section's outline checks judged rail
     locks, which Section does not lay out (`pack_lock`'s 4th number), by point index against the key: 2.8 radii
     "outside". `qc_metrics._section_checks` leaves them out and says how many; the mesh checks still judge them.
- **Fresh Helen, Measure all** (main a19f1178 -> this branch; unconverted groom byte-equal, sha e0e16c29):

  | check | limit | before Measure | main, measured | fixed, measured |
  |---|---|---|---|---|
  | kink_p95_deg (and stack) | 64.1 (ref) | pass | 84.59 FAIL | 43.10 pass |
  | lock_dmax_p95_worst_cm | 3.0 | pass | 4.75 FAIL | 1.51 pass |
  | lock_kink_p95_worst_deg | 50 | pass | 116.8 FAIL | 64.0 FAIL (hair_base_08) |
  | tip_end_wide_worst | 1.5 | pass | 2.39 FAIL | 1.08 pass |
  | lock_turned_worst | 0.1 | 0.043 | 0.215 FAIL | 0.217 FAIL (hair_base_08) |
  | lock_edge_reach_low | 0.9 | 0.985 | 0.864 FAIL | 0.864 FAIL (hair_bang_13) |
  | section_outside_p95 | 0.05 | - | 2.82 FAIL | 0.0 pass (46 rail locks left out) |
  | section_bare_over_even | 0.05 | - | 0.84 FAIL | 0.0 pass |
  | uncovered | 0.1 | 0.1006 FAIL | 0.050 | 0.044 pass |
  | density_off_worst | 0.15 | 11.9 FAIL | 13.0 FAIL | 13.0 FAIL |

  10 / 49 -> 4 / 49. Left, with cause: hair_base_08 / 09 (kink 64 / 63, turned 0.217 at tenth 8): the card bends
  ~30 deg a station at u 0.85-0.92 while it narrows 2.9 -> 0.8 cm, round 1's KNOWN "base_08 0 -> 134"; a blur of the
  whole strand after Section took it to 49.5 but broke Section's outline checks (0.95 / 0.78): dropped, for the user.
  hair_bang_13 edge reach 0.864 (non-rail fringe; the same on main). density_off fails before Measure too.
- **helen_edited** (B2's edited scene, Measure all): 12 failing on main -> 8; none new; the 8 are main's or the saved
  scene's (lock_outside 0.467 base_13, fill_d_high 1.93 bang_19: Measure on edited locks, equal on main).
- **Goat** (`goat_try`, out of the done criteria since 2026-12-09): 28 -> 28 failing; kink p95 134 -> 108, maxseg
  4.93 -> 3.89, section_outside 1.01 -> 0.023 (pass); one new fail, lock_uncovered_worst 0.34 -> 0.41 on hair_top_10 /
  11 (kinks 103-128 deg on main already; the corner relax moves their roots).
- **Centreline item 3** (converted against unconverted, p95 under 0.2 cm proposed): 55 / 61 over 0.2, median 0.99 cm,
  worst hair_back_02 / 12 7.4 cm: the rail locks follow their card, not the old spine; unchanged by this fix.
- **accept_v04 item 1 (eq)** is not touched: every change acts on measured locks only, and item 1's scenes hold none
  (definition 4). accept_v03 `--only check`: 64 rows equal to W8's run on main (the 2 fails are main's).
  Pytest grooming 2366 passed. No GUI test.

#### W3 logic (085, 2026-12-07; the pure part, built early)

`tools/fx/grooming/rig.py` (no `hou`, no UI; `logic` and `config` read, `model.py` not edited), pytest
`tests/test_grooming_rig.py` (66 tests). Merged: the lead branch up to 5ed305a (the lead's calls above). No sandbox
files, nothing published.

- **API for W3's network half / W4.** `LockGuide` in (id, name, group id and name, guide points root first, depth
  axis per point, scalp normal at the root, side override, excluded, slot / R / S); `next_record(previous, locks,
  version=, unit_cm=, centre_x=, root=, pending=, moved=)` -> (record, `Summary`), pure, so the panel calls it for the
  pre-publish list; `hierarchy(record)` -> bones, parents first (position, X / Y / Z rows, kind, gone, `weighted`);
  `rename_bones(record, pending, lock, ...)` -> pending list; `rename_pairs`; `to_json` / `from_json` /
  `last_rig_map(publish_dir)`; `publish_refusal(copy, published)` -> "" or the line (P2).
- **For W1a (083).** `rig.Chain` / `GroupBone` / `Rename` / `RigRecord` / `PendingRename` are local: no `RigRecord`
  commit existed. A chain holds, beyond 5.3's list: `joints`, `zaxes` (a gone chain is exported at its last rest),
  `depth_first` (for the roll warn line), `first_bone_cm` (P14), `lock_id`, `lock_name`, `group`, `points`
  (the point-order table's slot, None until W4). The scene keeps the copy AND the pending renames apart: a pending
  rename inside the copy would make P2 refuse. After a publish the scene's copy is the new record and pending is empty.
- **Rules as built** (beside the lead's calls). Joint i at i / N of the guide's arc length, i = 0..N, N the end joint.
  Z: the depth axis square to the bone; the first joint on the side it had in the publish before, carried with the
  bone by the shortest turn (first publish: the side of the scalp normal), later joints on the side of the one
  before (077, 2026-12-07). "<lock>: bone roll kept from vNNN" (vNNN the first publish) when the depth axis as given
  lies over 90 deg from the one then. P14 warns strictly over 2 x. A retired name (renamed away, or a gone
  chain's) goes to nobody else; its own chain may take it back. A missing or excluded lock's chain is gone and comes
  back with its names when the lock does. `rig_map.json` that does not add up is refused, never repaired; the newest
  publish holding one is the truth, an unreadable newest one raises. A scene whose `unit_cm` differs from the
  record's is refused.
- **For the lead to confirm** (built, none in the plan): (1) a group bone once published stays, at its last place,
  when no live chain is in the group (anim may have keyed it); (2) a chain renamed by "Rename bones" counts as
  "renamed", not also "frozen", and a lock renamed alone counts as "frozen"; (3) `Summary.gone` is what goes at this
  publish, `still_gone` what went earlier, and only the first opens the review strip.
- **Lead's answers (077, 2026-12-07):** (1), (2) and (3) confirmed as built. One record only: W3's network half
  makes `rig.py` read and write W1a's `model.RigRecord` (the one `GroomData.rig` holds and W2's `logic.rig_layout`
  reads), moving there the chain fields W1a lacks (`joints`, `zaxes`, `depth_first`, `first_bone_cm`, `points`) with
  a schema step if needed; `rig.py`'s local record classes go.
- **Not built here:** skin weights per ring, slots and R / S themselves (W2), where `c_hair_root.x` and the centre
  plane come from, the KineFX net, the viewport toggle, the review strip, Rename bones' warn line and undo step,
  writing `rig_map.json` through StagedFiles (W4).
- **Not tested:** anything in Houdini or Blender; Helen's real guides (item 5's hand-made side list for her 61 locks
  does not exist yet); item 5 end to end (end joints in USD / FBX files); a guide that doubles back on itself; bone
  names over Blender's length limit (no cap is applied).

#### W3 network + UI (088, 2026-12-07; branch `claude/grooming-v04-w3-bones-2e7229`, from the lead at 1fc2fe1)

- **One record (6b548be).** `rig.py` reads and writes W1a's `model.RigRecord`; its own Chain / GroupBone / Rename /
  RigRecord / PendingRename are gone. `RigLock` gains `lock_name`, `first_bone_cm`, `rest` and `zaxes` (repr number
  strings, joints + 1 points), `depth_first`, `points` (None until W4) and `renames` ([old, new, version]); `group` is
  the group id. `RigRecord` gains `unit_cm`, `root`, `groups` (`RigGroup`); pending renames are
  `GroomData.rig_pending` (`RigPending`). Schema stays 10: v0.4 is unreleased and every field has a default; unknown
  fields still raise. pytest `test_grooming_rig.py` 77.
- **Network (682b20e)**, region `_rig_bones_net` after RIG_MESH (W1's region untouched), code in
  `apps/houdini/grooming_rig.py`: `rig_skel` (Python SOP: rig_slots, RIG_MESH, IN_SCALP) runs `next_record` on
  version "next" and writes the KineFX skeleton + detail `rig_record` / `rig_summary` / `rig_error` -> `RIG_SKEL`;
  `rig_capture` (jointcaptureproximity, for valid capture paths) -> unpack -> `rig_weights` -> pack -> `RIG_SKIN`;
  joint balls -> `RIG_BONES_SHOW`. Inputs chosen here: `c_hair_root.x` and the P8 centre plane are the rest scalp's
  bounding box centre; the depth axis is the rig mesh's side S/4 minus its ring centre, interpolated along the guide;
  outward is the nearest scalp prim's normal, turned away from the scalp centre. Weights: ring r sits at r/(R-1) x N
  joints, linear between the two deform bones around it, the last segment on the last bone, caps as their ring.
  Adapter: `rename_bones` (one undo step "MONO Grooming: Rename bones"), `rig_review` (the dry run for the pre-publish
  list), `rig_bone_info`, `set_bones_overlay` / `bones_shown` (SimpleDrawable, no undo), `joint_near`.
- **Measured** (Houdini 22.0.466 hython, rest pose, no frames; sandbox `tests/t141_w3/`, head 682b20e):
  helen_edited RIG_SKEL 866 joints (400 control, 400 deform, 62 end, 3 group, 1 root) in 0.44 s on a cooked groom
  (first cold cook of the whole groom 5.5 s); RIG_SKIN 12,028 points, at most 2 influences, sums 1 +- 3e-8, none
  empty; joints off the guide at most 2.3e-14 cm; Joint Deform in rest pose moves the mesh at most 3.6e-5 cm. Sides
  18 l / 18 r / 26 x: Helen's bangs and base lie within P8's 1 cm band (centre x = 0), so x is right by the rule.
  Two processes: skeleton, weights and record SHA-1 the same on helen_edited and helen_v01 (61 locks).
  `check5.py`: v001 62 new; republish unchanged 62 frozen, same names and rest; after a lock rename, an exclude and a
  deleted drawn lock: 60 frozen, 2 gone at their last rest, 60 / 60 names kept, the renamed lock keeps
  `hair_bang_01_01.l`; Rename bones: 1 undo step, pending listed, summary renamed [21], the copy still v001's, undo
  clears it.
- **accept_v03 `--only eq`** against `det_base_ffeb23c` (`t141_w3/run_eq.sh`, head 682b20e, `--jobs 3`): 21 checks, 0 FAIL;
  output 1 SHA-1 equal on sh020 / sh025 rest and f30, every lock of the 7 Helen scenes an old state, no node error,
  publish curves and mesh USD byte equal on sh020 (95,467 strands, 61 locks). i8 (GUI) not run here.
- **UI half, mockup A** (the user's pick "Pick A", 2026-12-07, relayed by 077; `t141_w3/mockups/`): `bones.py`
  (controller mixin, no Qt) + `ui_bones.py` (view), hooks only in `controller.py` / `ui.py` (CRLF) and `ui_menubar.py`.
  Bones is a 28 px icon toggle after Isolate / X-ray and Display › Bones (view only, no undo step; the drawables are
  drawn again after each refresh while on). Publish whose `rig_review` says the chains change (after Publish's own
  risk warning, never instead of it) swaps the action bar's row for the strip: "Bones in v004", counts in words
  (2 new, 1 renamed, 1 gone, 57 frozen; zeros left out), warn lines, Show (tree filter word `bones`, a word on each row:
  new chain / renamed / chain gone; chains whose lock left the tree are named on the result line), Back, Publish v004
  (the one accent while shown). Esc or Back gives the bar back; a strip for other chains asks again. A dry run that
  fails shows its reason as a warn line and does not block. Rename bones on the lock row's menu: the first click warns
  on the action bar with its own Rename bones button (the second click; Esc cancels), one undo step; a lock with no
  published bones says so. Properties of one lock: "Bones 6, frozen at v003". pytest `test_grooming_bones_panel.py`
  12; offscreen grabs `t141_w3/grab/grabs/` (states on / strip / show / rename, 400 / 760 / 1100 x 1 / 1.5): 0
  overflow, small targets only the filter field's own clear icon (22 x 18, Qt's, there before); contrast 9 new pairs
  all pass (`grab/contrast.txt`, lowest "new chain" on a selected row 4.59). Seen in the grabs, not changed: at 760
  px the menu bar already put Help into its overflow button before W3 (it needs 331 px, it had 298; the toggle
  leaves 271, Effects still shows).
- **Not tested:** P8's per-lock side override (not built); `moved` from orphans; lengthening a lock by 50 % (P14) in
  Houdini; the HUD hover name (not built: `joint_near` is ready, the viewer state's HUD row is B3's file and needs a
  GUI check); the panel in GUI Houdini (toggle drawing in a real viewer, the strip on a real publish, a real undo of
  Rename bones from the panel): offscreen and fake-adapter only; export (W4); an asset other than Helen.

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

#### W4 export (091, 2026-12-07; branch `claude/grooming-v04-w4-export-361837`, from the lead at 9edde0a)

Files: `tools/fx/grooming/rig_usd.py` (new, the UsdSkel writer: arrays pure, pxr only in `write`), `rig.py`
(`rig_map_text`, `chains_view`, `point_table_of`; `from_json` reads them back), `config.py` / `logic.py` (file names,
`publish_rig_paths`), `apps/houdini/grooming_rig.py` (`export_meshes`, `export_files`, `has_export`; `cook_weights`
names each lock's mesh after its chain's base), `grooming_adapter.publish`, `build_hda.py` (`PUBLISH_RIG_FBX` in
`_rig_bones_net`, hidden parm `publish_rig_fbx_path`; W1's measure / per-lock regions not touched), HDA rebuilt.
Checks: `tests/test_grooming_rig_export.py` (16), `tests/houdini/grooming/accept_v04_rig_publish.py` /
`accept_v04_rig_fail.py` / `accept_w4_truth.py` / `accept_w4_table.py`, `tests/blender/accept_hair_rig_export.py`,
accept_v04 steps i5 / i6 (their NOT_HERE rows removed); sandbox `tests/t143_w4/`.

- **Publish** (nodes built before W4 publish as before, no rig): before anything is written, P2:
  `rig.publish_refusal(scene copy, rig.last_rig_map(publish folder))`; a refusal is the result line and writes
  nothing. Then, with the groom and mesh USDs, through the same `StagedFiles`: `<asset>_grooming_rig.usd`,
  `<asset>_grooming_rig.fbx` and `_grooming/rig_map.json` of `rig.next_record` at the real version (the dry run's record,
  checked against RIG_SKEL's joint names). `grooming_data.json` holds the scene as it is after the publish (the record
  frozen, `rig_pending` empty); after the commit the scene's copy is set to it in one undo step "MONO Grooming: Publish
  vNNN (hair rig record)". The result line adds "hair rig N new, N frozen, N gone, N renamed". A version folder holding
  any of the five files is refused and names the file.
- **Rig USD** (our own writer, S-SKEL's fixes built in): `/hair_rig` SkelRoot (default prim), `/hair_rig/skeleton`
  with joint paths (`.` -> `_`), `jointNames` = the real names, bind = world rest, rest = local rest, no guide purpose,
  not invisible; one Mesh a lock, `/hair_rig/<chain base>` (the name the FBX gives it too), right-handed, every face
  reversed (`usd_faces`: the loops the FBX gives Blender, so either file gives the same anim publish), `st` (the
  texturing `uv`) and `groom_id` texCoord2f faceVarying, `lock_id` int vertex, skel joint indices / weights (vertex,
  two influences, heaviest first), `geomBindTransform` identity, metersPerUnit = unit_cm / 100, Y up. A point with no
  weight, over two influences or weights off 1 refuses the publish. Gone chains are in both files at their last rest,
  unweighted (W4b lists them from `rig_map.json`).
- **FBX**: `kinefx::rop_fbxcharacteroutput` on RIG_SKIN / RIG_SKEL / RIG_SKEL, Remove Scaling from Joint Transforms
  and Convert Units on, `cliprangemode` off (any other value fails: "Missing clipinfo detail attribute").
- **rig_map.json** = `rig.to_json` + `chains` (W4b's form: per chain `lock_id`, `name`, `side`, `gone`, names as
  `controls` / `deform` / `end`; `from_json` refuses chains that disagree with the record) + `point_table`
  (`shot.point_table`, keyed by mesh name; `RigLock.points` stays None). **How the hash is made sure:** the table hashes
  the faces a shot's SOP will hold, not the rig mesh's: `rig_usd.faces_after_anim` (each face from its last corner).
  Measured chain: Houdini face [a, b, c, d] -> FBX -> Blender loops [d, c, b, a] -> the add-on's anim cache as they are
  -> Houdini's USD Import (reverses each face from its first vertex) -> [d, a, b, c]. Checked end to end on W4's own
  files (accept_w4_table.py on the Blender anim caches): Helen v001 61 / 61 meshes and v003 60 / 60 with the same
  count and topology hash, FBX and USD path alike, and `shot.match` gives every lock MATCHED both by `groom_id` and by
  the table alone. Before `usd_faces` reversed whole faces (Houdini's own USD export's [a, d, c, b]) the USD path gave
  0 / 61.
- **Numbers** (head 9edde0a + this work, Helen `helen_v01`, rest pose, no frames; cm):
  - item 5 (three publishes: v001; then rename hair_bang_01, lengthen hair_back_01 65.4 -> 98.0 cm, draw a lock,
    exclude hair_base_01 -> v002; Rename bones on the renamed lock, delete the drawn lock -> v003): names, counts and
    sides equal to v001's for 60 / 60 kept chains at v002 and 59 / 59 at v003 (the renamed chain changes only at v003,
    by Rename bones, listed as `["hair_bang_01.l", "hair_fringe_renamed.l", "v003"]`); the lengthened chain keeps 10
    joints; joints on the edited guide at equal arc length 2.3e-14 cm; end joints in USD and FBX 61 / 62 / 62 (one a
    chain, gone ones too), none in Blender; 3 group bones for 3 groups; P2 refuses a v002 copy at v004 and writes
    nothing. Publish 19.9 s (v001, a first cook) / 7.3 / 9.5 s; FBX 7.6 MB.
  - item 5 sides: **FAIL**, P8's rule gives 17 l / 18 r / 26 x, the hand-made list 27 l / 25 r / 9 x, 29 of 61 locks
    differ (`tests/houdini/grooming/helen_v01_sides_hand.json`; pictures and candidate rules in the shared note
    `w4_helen_sides.md`). Not changed: the lead or the user decides P8 before a real publish freezes the sides.
  - item 6 (Blender 5.2.2 `-b --factory-startup`, W4b's import; Houdini's Joint Deform for the pose,
    `c_hair_root.x` and `c_hair_back_01_03.l` at 30 deg): names 796 / 796 (v001) and 816 / 816 (v003, gone chains in),
    parents all, weights max diff 0 (both float32 of one source), heads 5.2e-5 (FBX) / 1.3e-5 (USD), rest points
    5.8e-5 / 3.8e-5, posed 9.8e-5 / 8.2e-5 (v003: 1.4e-4 / 1.1e-4); `usdchecker` clean on v001-v003; Joint Deform
    against a numpy LBS of the same pose 4.2e-5.
  - StagedFiles cases for the three new files (rig USD disk full, FBX ROP failing after part of its file, rig_map
    failing, disk full on the FBX's rename, the rig USD's final name appearing meanwhile, a rig FBX in the way): each
    refused, 0 files of the publish left, v001 byte-equal, the scene's copy and pending list unchanged; v002 then
    publishes clean.
  - accept_v04 `--only i5,i6`: 11 / 12 PASS, the one FAIL is the sides. accept_v03 eq against `det_base_ffeb23c`:
    21 / 0 FAIL. pytest 2266 passed / 13 skipped.
- **Item 15, the publish part** (accept_v04 step `i15`, row `i15_publish_groom_and_rig`;
  `tests/houdini/grooming/accept_v04_drawn_publish.py`): a new MONO Grooming node in place of Helen's
  (`helen_v01`), scalp wired, four locks drawn along four of Helen's guides, never Detected, Publish v001, then the same
  truth / Blender / point-table / usdchecker as item 6. The row judges the run with input 1 **never wired**; the run
  with the mesh wired and no mesh lock is shown beside it (the lead's ask until W1's `hair_wired` is in).
  Head 9edde0a + this work, rest pose, no frames, cm:
  - mesh wired, no mesh lock: Publish OK in 5.9 s, all 7 files (groom, mesh, rig USD, FBX, grooming_data, publish,
    rig_map); 4 chains, one a drawn lock (l 10 joints, r 11, x 4, x 5), 66 joints, 4 end joints, 4 meshes in the USD
    and the table; the scene's copy = the record; outputs 0-3 hold 4 / 3,360,123 / 1,568 / 776 points; Blender 62
    bones, weights 0, heads 3.0e-5 (FBX) / 1.3e-5 (USD), rest 4.0e-5 / 2.6e-5, posed 1.6e-4 / 2.1e-4; table 4 / 4 same
    topology on both paths, every lock MATCHED by `groom_id` and by the table; usdchecker clean. **Passes.**
  - input 1 never wired: **FAIL until W1's fix**: the node errors at `rest_frame_hair` ("Not enough sources
    specified", spreading to IN_HAIR, pieces...), Publish says "failed, nothing written" and leaves 0 files. Nothing
    in W4's export depends on the hair mesh; re-run `--only i15` once 083's `hair_wired` is in the lead.
  - For W1 (scene side, not W4's): the wired drawn-only groom publishes 95,417 strands for 4 drawn locks and
    warns "61 locks are not in the groom data yet: press Detect locks".
- **Not tested:** a GUI publish (panel strip, undo of the record step in the GUI); a scene in another unit than
  metres; a lock with a tube but no live chain (its points would have no weight: the publish refuses); W5's network
  reading these files (it is not built: the table is keyed by the mesh name, the last element of the anim cache's
  prim path); the anim publish of a rig re-imported after a rename (mesh names follow the chain base); the FBX
  imported by anything but Blender 5.2 and Houdini 22; disk cost on a real asset beyond Helen.

### 5.5 The shot reads the animated made mesh

- **Inputs** of the grooming node in a shot: input 2 the animated rig mesh (the hair's anim publish), input 4 the
  animated scalp (body anim), as today's slots. Which node runs this is pick P13 (recommended: the same node, shot
  mode, the decided "Cache shot" baseline).
- **Match** (rest, once per input change): every animated point to (lock, ring, side) through `groom_id` (in the anim
  publish one value per point, a `vertex` primvar, P5 as answered after S-ORDER); where no `groom_id` is present,
  through `rig_map.json`'s point-order table, used for a mesh only when its point count and topology hash
  (faceVertexCounts / Indices, stored per mesh in the table) equal the rig publish's, else that mesh is reported
  (pick P5). Per lock, reported and left at rest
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

#### W5 logic (090, 2026-12-07; the pure part, built early)

`tools/fx/grooming/shot.py` (no `hou`, no network; reads `logic` / `config` / the record of `model`), pytest
`tests/test_grooming_shot.py` (46 tests; whole suite 2150 passed, 12 skipped). No other code touched. Sandbox
`tests/t141_w5/` (`real_caches.py` + log, `winding.py`).

- **API for the network half.**
  - `shot_layout(lock_ids, record)` -> the cells the shot may match, from `GroomData.rig` alone. No provisional slot:
    a lock the record does not hold is "made after the rig publish" and stays at rest (the slot `logic.rig_layout`
    would give it next can hold another lock's tube in an anim of a newer rig publish). No record: nothing matches.
  - `is_rig_input(meshes, table)` -> input 2 is a rig mesh; False = animated modelled pieces, v0.2b's piece deform.
  - `AnimMesh(name, count, face_counts, face_indices, groom_id)`: faces in the order a Houdini SOP holds them (W2's
    winding), `groom_id` one UV a point (NaN = none). `per_point_gid(vertex_uv, face_indices, count)` folds a vertex
    map (output 3).
  - `match(meshes, layout, names, table)` once per input change -> `Match(locks, extra, refused, stray, points)`;
    a `LockMatch` has status (matched / missing / duplicate / wrong_grid / bad_topology / refused / not_published),
    `why`, and `index`: R x S + 2 point numbers (meshes concatenated in the order given) in W2's order. `counts()`.
  - `ring_frames(points, lock_match)` / `frames_of(rings)` -> per ring `centre` (the spine point), `width_axis`
    (side S/2 to side 0), `depth_axis` (side 3S/4 to S/4, squared), `normal` (width x depth, tip-wards), `width`,
    `depth` (extents), `ok`. Twist is in the axes. **The centre is the ring's mean, not the groom's spine point**
    where a section box sits off its spine: strand offsets are bound against these same frames of output 3 at rest.
  - `solve_frame(match, points, rest=None)` -> per lock `PATH_RIG` / `PATH_REST`, frames, this frame's lines
    (non-finite point, tube with no size, another point count than matched, units).
  - `report(match)` -> (panel line, node info list); ("", []) when clean. English, no "·".
  - `point_table(meshes, layout)` (for W4's rig_map.json: per mesh `count`, `topo`, per point `slot`, `local`;
    ~100 KB on Helen's 61 locks) and `topology_hash` (S-ORDER (b')'s).
  - `root_ring(frames)`, `root_on_scalp(tube, scalp, s_cm)`, `scalp_line(points, rest_count)`: 5.5's root rule.
    **Provisional**: S-ROOT / S-ANIM (080) are not in this plan yet; the blend is S-ROOT's method with P7 (a)'s
    1.5 / 1.5 cm.
- **Matching rules as built.** groom_id wins over the table; the table is read only for a mesh without groom_id, and
  only with its point count and topology hash. With groom_id the faces are checked too: every face of a lock inside
  one grid cell with W2's winding (triangulated is fine), a cap triangle of its fan; every point on a good face. A
  re-sorted, renamed, joined or reordered mesh with groom_id matches; two tubes on one cell, another R x S or point
  count, UVs off the grid (1e-3 of a cell), mirrored or swapped UVs and a face joining two locks refuse that lock only.
  A separated tube whose cut ring is claimed twice is reported (S-ORDER's "accept when they coincide" is not built).
- **Real data** (t141: S-ORDER's Blender caches, 61 locks): per-point groom_id: none / rename / join / re-sort 61/61;
  separated tube, copied lock, 2 points dissolved 60/61 with the one lock named. Table on points-only: re-sort,
  rename and join refused or not read (0 matched), others 60-61/61. Every matched lock 1.3e-7 off its rig place at
  rest: no silent wrong match. Match 0.10-0.13 s (item 11: 0.5 s), `solve_frame` 4-12 ms, rig mesh match with its
  vertex map 0.24 s.
- **For the lead to confirm** (built, none in the plan):
  (1) The task's "old path for a lock that does not match" is read as 5.5 / item 7: that lock at rest with its root
  zone (`PATH_REST`); v0.2b's piece deform is the choice for the whole input only.
  (2) Units: a median animated / rest spine length outside 1/10 .. 10 (`SCALE_LIMIT`) sends every lock to rest with
  one line. A 0.01 mesh matches by UV and would shrink the hair onto its spines.
- **Lead's answers (077, 2026-12-07):** (1) and (2) confirmed as built.
- **For W4 / W5's network half.**
  - **Winding must be checked on the first real round trip** (W2 mesh -> FBX -> Blender -> anim cache -> Houdini
    import). A flipped order refuses every lock (loud, never silent). S-UV's test mesh is wound opposite to W2's
    (0 of 61 tubes outward), so t141 fed raw USD face order; the real round trip was not run.
  - **The table's hash is order sensitive.** W4 must hash the faces as the anim publish will write them (S-ORDER made
    its table from Blender's export of the rig publish). A table hashed from Houdini's own geometry may refuse every
    points-only mesh; not tested.
- **Not detected** (probed): a groom_id turned by an exact grid symmetry, i.e. every side moved by whole steps (twist)
  or a cell turned 180 deg (root and tip swapped and sides mirrored). UVs and faces agree; only a comparison with the
  rest shape could tell.
- **Not built:** the SOP network, reading input 2 / 4, strand binding to the frames (resampling to the strand
  stations, offsets, rebuild), scalp barycentric binding, `Lock.motion` houdini_sim (W6), Cache shot, panel.

#### W5 network (t146, 2026-12-07; on hold with v0.4, the user: "v04 cứ hold đã, tập trung v03")

Branch `claude/fervent-tu-cb02f6` (from the lead 1d21113), not pushed. Sandbox `tests/t146_w5_network/`.

- **Built** (commit 9fddd32 + the WIP commit after it): `apps/houdini/grooming_shot.py` (hou side) and the region
  `_shot_net` in `build_hda.py` after `_rig_bones_net`. RIG_TOPO says input 3 is a rig mesh (`groom_id`; a packed
  USD input unpacked with that primvar). `rig_rest_frames` gives every lock of the frozen record its rest ring
  frames from output 3. RIG_SHOT matches once per input change (cached by a faces + groom_id signature) and solves
  each frame. Strands bind once at rest (`VEX_SHOT_BIND`) and are rebuilt per frame (`VEX_SHOT_DEFORM`). The roots
  come from the animated scalp, blended to the tube by the root zone of the lock's kind (P7: back / base 10 % over
  10 %, bang 3 / 9 cm, said provisional per lock in the node info; kind from the group's, then the lock's name
  words, `shot.lock_kind`). A lock that does not match stays at rest, carried rigidly by the skin at its root.
  The rig branch sits behind the switches that took the rest groom where the piece deform refuses the input, so a
  v0.3 shot cooks what it cooked. The panel line goes through `adapter.shot_status` (not an error); `deform_problem`
  refuses a rig input only when no lock moves. `accept_v04.py` runs items 8-11 and 14's control through
  `accept_v04_shot.py` (`--anims`, `--shot-work`); the rows it measures left NOT_HERE, and
  `i8_transfer_and_blender_anims` was added for what it cannot run.
- **Checks so far.** pytest 2253 passed, 12 skipped. accept_v03 `--only eq --eq-base det_base_ffeb23c`: 20 / 20,
  0 FAIL (the working tree equal to 9fddd32; `t146/eq1`). Item 14's control on sh025: output 1 = the rest groom
  within 1.3e-5 cm (frames 1 and 8).
- **The first sh025 run was on the wrong scene** (item 1's t79 copy, 95,467 strands). The clean anim t136 was made
  from t134's `sh025_s_anim.hiplc` (99,927 strands). Its rest frame is up to 11.6 cm off the t79 groom's output 3
  per lock (rigid-aligned; median 0.27 cm). The faults that run showed are this offset, carried from frame 0 on:
  - joint 66 deg on hair_base_02;
  - folds on hair_base_02 / 04;
  - stretch 1.996 on hair_base_03;
  - tube diff up to -0.41 cm.
  The offset is largest on ids 42-44 (5.1 / 4.4 / 5.2 cm) and 16. On the s_anim scene the anim's rest frame is
  output 3 within 0.0018 cm (`probe4.py`). Two faults of that run vary with the frame and still need the re-run:
  - root worst 0.084 cm on hair_back_05, frames 29-32 (limit 0.02);
  - frame step 1.67 on hair_bang_11, frame 45 (limit 1.4).
  Cook there: median 0.59 s a frame, worst 1.25 s, the first frame 1.96 s; other runs shared the machine. The match
  time was not caught (the setup's cooks had matched); `accept_v04_shot.py` now clears the cache first. The re-run
  on the s_anim scenes (`t146/shot1`) was stopped at the hold, before any frame.
- **Done on main:** see section 6's block "W5 network onto main" (2026-12-12). Was next: run `t146/run_shot_accept.sh` (sh025 + sh020 on the s_anim copies in `t146/work/`). Read the two
  frame-varying faults first if they stay. Then fill the per-kind table beside S-ROOT's (`scripts/compare_sroot.py`)
  and the handoff.
- **Not tested:**
  - the winding on a real round trip (W4);
  - the Blender anim and the transfer anim;
  - the point-order table route (waits for W4's table);
  - Cache shot (not built; S-SHOT kept today's layout, so the loader is untouched);
  - the panel in the GUI;
  - item 10's Curl case.
- **Choices made without the lead** (to confirm):
  - lock kind from group, then lock name words;
  - a PATH_REST lock carried rigidly by the skin at its root;
  - the display's mesh and guide parts stay at rest on the rig path;
  - a packed USD input unpacks every gprim that has `groom_id`.
- **Not tested:** anything cooked in Houdini; a W2 rig mesh of a real groom through Blender; library overrides, ARP
  rig, cloth / Vellum, a strongly deformed ring (the frames drop a ring's shear); R x S other than 24 x 8 on real
  data; `leftHanded` caches; accept_v04 items 7-10.

### 5.6 Per-lock fallback to Houdini hair sim

- A lock's Guide cell Properties: "Motion: Rig mesh | Houdini sim" (default Rig mesh). Marked locks write their rest
  guide (R points, root pinned to its scalp prim) to output 4 "Sim guides", animated at the root by the scalp, for a
  Vellum hair sim the FX artist builds (pick P11: only this hook in v0.4); the node's input 5 "Sim guides" reads the
  simmed curves back by `lock_id` and the lock's strands follow them like a tube's spine (section kept from rest).
- A marked lock's bones are still exported (the rig stays one shape for anim); the shot ignores its tube.

### 5.6b Per-lock Motion "Modelled mesh" (the user's ask, 2026-12-14; branch `claude/grooming-modelled-per-lock`, t210)

- Why: Helen's hair back renders real strands blended with the modelled card mesh along the lock, so its strands must
  ride the card that renders, not W2's rig tube. Bangs and base keep the rig tube.
- Motion menu: Rig mesh | Modelled mesh | Houdini sim (stored by name, one undo step, several locks at once). The
  panel row's look is the user's pick of t210's mockups A / B / C (pending); the third menu item works already.
- Input: the animated cards come on input 2 beside the tubes (tubes carry groom_id, cards do not), matched to the rest
  hair mesh by mesh name. v0.3 scenes and single-input shots cook what they cooked (every node behind `mm_count`).
  Blender add-on: no change while the card meshes stay in the exported hair collection beside the rig mesh (follow-up:
  check the anim USD publish keeps both).
- A modelled lock: v0.2b's piece deform on its own animated card piece, W5's root zone (P7 by kind) on the animated
  scalp; a missing or recounted card mesh sends it to rest on the skin with one line in the per-lock report.
- Known: a packed USD holding tubes and cards with NO lock on Modelled mesh still takes v0.2b for every lock (main's
  rule); with one it takes the rig path. Display path (Shot deform on) built the same way, not GUI-tested.
- Acceptance (`accept_v04_modelled.py`, sh025 / sh020 sandbox copies, back locks on Modelled mesh): numbers in section
  10's handoff entry of 2026-12-14.

## 6. Waves of work

Sizes are session-days (one builder session, one working day): S = 1, M = 2-3, L = 4-5. Sessions branch from the lead
branch `claude/grooming-v04-lead` (from origin/main when v0.4 starts) and merge back by the lead. Each session
leaves a plan block here and a handoff line, never pushes, and lists what it did not test. "Parallel" means files do
not overlap; where two touch `build_hda.py` or `model.py`, the lead names the regions and merges one first (v0.3's
lesson: "files do not overlap" was wrong once).

| Wave | Trạng thái | What | Files | Size | Needs | Parallel with |
|---| --- |---|---|---|---|---|
| **W0 Spikes** | ✅ 6 spike + anim sạch fadf38d; P7 chốt: zone theo loại lock | S-UV, S-ORDER, S-SHOT, S-SKEL, S-ANIM, S-ROOT (section 4) | sandbox only, plan blocks | 6 x S-M (S-SHOT M, S-SKEL M) | the picks they need: none | each other; S-ORDER after S-UV's test mesh (day 1) |
| **W1a Model contract** | ✅ 956bad0 | SCHEMA +1: `Lock.measured`, `Lock.motion`, rig record (`RigRecord`: slot, side, names, joints, R, S, first version, gone, renames), migration, pytest | `model.py`, `logic.py` (pure), tests | S | P1, P2 | W0 |
| **W1 Measured conversion** | → v0.3.x; ◐ 083 port (tips ✅ 9dfc5a9, Measure khi bấm); loops + rails ✅ a518c4e, on main via #89 (46160f8) | measuring at Detect, "Measured" section through S4's map, `fit_to_lock` skipped for measured locks, input 1 unwired check, Measure again | `build_hda.py` (measure + per-lock loop's fit region), `grooming_adapter.py` (Detect, measure op), `logic.py` | L (4) | W1a | W2 (other network region), W4b |
| **W2 Rig mesh** | ✅ baf0f1b | output 3 with frozen R / S, point order, `groom_id`, `lock_id`, slots; deterministic in two processes | `build_hda.py` (new `rig_mesh` net after MADE_MESH), `logic.py` (slots), `config.py` | M (3) | W1a, S-UV, P9 | W1 |
| **W3 Bones** | ✅ 3fad5e6 (088); còn HUD tên khớp, thử GUI | chains, names, sides, groups, end joints, weights, freeze / re-place, rename bones, gone chains; viewport chain toggle and pre-publish list on A5 | `build_hda.py` (KineFX net), new `tools/fx/grooming/rig.py` (names, record), `grooming_adapter.py`, A5 panel files (`kit/`, `ui.py`) | L (5) | W2, S-SKEL, P8, P10, P15; 076's A5 merged for the UI half | W1 (after W2 merged); W5 prep |
| **W4 Export** | ✅ 53866ee (#135) | rig USD + FBX + `rig_map.json` in Publish through StagedFiles | `grooming_adapter.py` (publish), `logic.py`, `build_hda.py` (export ROPs) | M (2) | W2, W3, S-SKEL, P4 | W4b |
| **W4b Blender import** | ✅ 69779ec (089) | "Import MONO hair rig" operator (makes the texturing map render-active, S-UV item 2), bpy-free logic, `blender -b` check, re-import keeps keys; the anim cache writes `groom_id` of a MONO rig mesh as one `vertex` primvar named `groom_id` (P5 after S-ORDER), never as `st` | `tools/fx/monofx_pipeline_blender/...` (new `hair_rig_import*.py`, Rig panel row; `anim_usd_cache_exporter.py` / `_mesh_writer.py`) | M (3) | S-SKEL, P3, P4 | W1, W2, W3 |
| **W5 Shot** | ✅ 15f63ce (#141), item 8 24bead7 (#142), Cache shot + trang Shot a9c9ce56 (#173); P7 bang zone còn tạm | match, spine + section per ring, roots on the scalp, per-lock report, old-path switch, Cache shot (per S-SHOT pick) and the loader reading it | `build_hda.py` (shot net), `grooming_adapter.py`, `logic.py`; loader only if S-SHOT picks a new layout | L (5) | W2, S-ORDER, S-SHOT, S-ROOT, S-ANIM, P5, P6, P7, P13 | W4b; after W3 merged for `build_hda.py` |
| **W5b Render-time deform** | ⏹ dừng (the user, 2026-12-13): giữ cache; spike (1) ✅ 8ce12a89; spike ✅ bc04075 (t156) | 1) finish the spike: Maximum Points 8-16 (capture size, match), motion blur, XPU, Goat, edited / drawn locks, render time and memory; 2) Publish writes the per-lock capture, the groom split per hair-mesh prim and the hair mesh rest; 3) MonoFX Loader: `rest` on the anim's hair mesh + Configure Guide Deform, a switch "Deform at render / Cache" (Cache by default until a real shot render is approved), falls back to the cache when the anim's point count changes or a lock cannot follow | sandbox (1); `grooming_adapter.py` (publish), `build_hda.py` (capture), `tools/fx/anim_loader/` + `anim_loader_adapter.py` (3) | S (1) + M (2) + M (2) | (1) none; (2)-(3) the user's go after (1); W5 if the made mesh is the deformer | W1-W4 |
| **W6 Sim fallback** | ✅ 041164f (#143) | Motion per lock, output 4 / input 5, follow sim guides | `build_hda.py`, `grooming_adapter.py`, A5 Properties | M (2) | W5, P11 | — |
| **W7 Acceptance** | ◐ khung ✅ 19b6b9e (086, item 1 42/42); lớn dần theo wave | `tests/houdini/grooming/accept_v04.py` (`--eq-base`, KNOWN list), grooming-check shot metrics (`qc_metrics.py`: tube follow, root on scalp, stretch, joint turn), control and fault runs | tests, skill `grooming-check` scripts | M (3), grown wave by wave | each wave's items | all |
| **W8 Check** | ◐ 146 | independent checker on another model; at most 2 fix rounds; GUI real-input pass at UI 1.0 / 1.5 on the secondary monitor (only with the user's yes) | — | check M (2), fixes M (3) | W1-W7 merged | — |
| **W9 User look, release** | ◐ v0.1.56 released; the look still to do | flipbooks of sh020 / sh025 (transfer anim and Blender anim), the rig in Blender, a short GUI try; `release.ps1` | — | S | W8 | — |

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

### W2 rig mesh (session 084, 2026-12-07; branch `claude/grooming-v04-w2-rigmesh`, W1a's 956bad0 merged)

Output 3 "Rig mesh" with a topology frozen per lock (plan 5.2). Files: `build_hda.py` (`VEX_RIG_MESH`, `PY_RIG_SLOTS`,
`_rig_mesh_net`, output label and help; nothing else of the network), `config.py` (`OUTPUT_LABELS`, `RIG_GRID_COLUMNS`,
`RIG_GUTTER`, `RIG_RING_V0`), `logic.py` (`RigSlot`, `rig_layout`, `groom_id_uv` / `groom_id_cell`, `rig_ring_v`,
`rig_points`), pytest `tests/test_grooming_rig_mesh.py` (10 tests) and two output-label literals; the HDA rebuilt.
Sandbox `tests/t137_w2/` (scripts, `out/`, `out12/`).

- **Network.** `rig_slots` (Python SOP on SPINES: prim `rig_slot`, `rig_rings`, `rig_sides` from `logic.rig_layout`
  over `GroomData.rig`; excluded locks get -1) -> `rig_mesh` (detail wrangle, input 2 `fx_stack` as made_mesh) ->
  `RIG_MESH` -> `output3`. Nothing reads it back: outputs 0-2 cook as before, output 3 cooks only when read.
- **Shape.** Per lock made_mesh's section about the same edited spine (box from width / thickness / mesh extents,
  Lock width / thickness x, per-handle factors, minimum thickness, tilt), on S rays whatever the Section shape or
  `mesh_sides`: an unshaped lock the oval through its box, a reshaped one the shape at the S ray angles (`r_at`), its
  outer envelope while partly applied. Rings at every spine point, then R rings at equal arc length along the spine,
  each ring point the linear mix of the two spine rings around it. cos / sin only through `det_cossin`.
- **Order and UVs.** Locks by `lock_id`; per lock ring 0 (root) .. R-1, side 0 .. S-1, then the root cap's centre and the
  tip cap's (fans of S triangles): R x S + 2 points (194 at 24 x 8). Side 0 is the tilted width axis and the sides turn
  towards the depth axis tangentu x width axis, side S/4 on it. **This replaces 5.2's "counter-clockwise seen from the
  root"**, which is the other way round: the turn is W1a's measured outline's, made_mesh's and the section tables', and
  W5 (5.5) reads the depth axis from side S/4 (seen from the tip it is counter-clockwise). Faces point out (Houdini's
  winding). Vertex `uv` as made_mesh's (u round, seam duplicated, v root to tip, caps a disc); vertex `groom_id`
  (`texturecoord`, S-UV item 1) laid out as S-UV's test mesh: 8 cells a row, row r at v r / 8 (slot 64 on continues above
  v = 1, so no cell ever moves), 1 % gutter, u = side / S (seam 0 and 1), v = 0.05 + 0.9 ring / (R - 1), cap centres at
  (0.5, 0) and (0.5, 1); every point's vertices name the same (slot, u mod 1, v), as the per-point `groom_id` of the anim
  cache (P5 after S-ORDER) needs. Point int `lock_id`, prim `name`.
- **Slots** (`logic.rig_layout`, W1a's `RigRecord`): a lock in the record keeps its slot and its R x S (a `gone` entry
  too, when its lock is back); any other lock gets a provisional slot from `record.next_slot()` (0 without a record) in
  lock id order, frozen by the publish that writes the record (W3 / W4 with `take_slot`). So before the first rig
  publish a deletion moves the provisional slots after it (nothing is frozen yet); with a record it never does.
- **Numbers** (hython 22.0.466, Helen `helen_edited`, 62 locks): 12,028 points, 12,400 prims (11,408 quads, 992
  triangles); 0 vertices off their cell, 0 points whose vertices disagree, 0 points whose `groom_id` ring / side differs
  from their place in the order; quads and caps facing out 11,408 / 11,408 and 992 / 992. Cost of output 3 on a cooked
  groom (`rig_slots` + `rig_mesh` forced, median of 5): 0.057-0.075 s; recook after each edit below: median 0.05 s,
  worst 0.44 s (output 1's cook: ~20 s cold).
- **Plan 7 item 4** (`check4.py`, the edits in order on one scene, `compare2.py`): the topology hash (lock_id per point,
  every prim's point list, `groom_id` bytes) is the same after handle move, handle delete, handle insert, Width and Depth
  per handle, tilt, Section shape star / keys / off, Kink / Curl / Bend added, Kink edited, Curl off / on, frizz,
  length, a second clump level, Bend and Kink removed, Influence 1.5, a density layer, rename, regroup, Update
  regions, save and reopen (33 steps, 0 errors), and equal step by step in a second process, the points' positions
  bit for bit too. Each spine or section edit moved the rig mesh (its point hash changed), so the
  steps acted. A drawn lock appends one tube (194 points at the end, every other lock's points and `groom_id` the same)
  and its deletion gives back the open state. With a frozen record (written by the check as W3 / W4 will): deleting a
  drawn lock left its slot empty and every other lock's points and cell the same; the next new lock took the slot after
  the record's (frozen 61 -> 60, 62 -> 61, 64 -> 62; 62 deleted, then the new 65 -> 63, slot 61 left empty), never the
  freed one. Output 1 differed between the two processes on 12 steps: they ran multithreaded, hairclump::2.0's known
  spread (v0.3, S1), not W2; output 2 was the same on every step.
- **Plan 7 item 1** (`run_out12.sh`, single-threaded, whole-output SHA-1 of every point / prim / vertex attribute and the
  vertex lists): outputs 1 and 2 of this build equal the v0.3 eq-base `t119_w2b/det_base_ffeb23c` on all 9 scenes (helen_v01, helen_edited, t97_p1_edited, t98_p1 / q1_edited, t98_h1_counts,
  sh020_t79, sh025_t79, t13_sh020), no node error.
- **Musts for later waves.** W4 writes the rig mesh (USD with `groom_id` and `st`, FBX with Convert Units on, S-UV items 1
  and 3) and freezes the provisional slots into the record; W4b makes `uv` render-active (S-UV item 2); W5 decodes with
  `logic.groom_id_cell`.
- **Not tested here:** an asset other than Helen's v0.3 scenes; a lock whose spine folds back on itself (its rings may
  cross, as the made mesh's); excluded locks (left out by `rig_slots`, not exercised by an edit); accept_v03's full
  `--only eq` (its publish byte check: Publish is untouched by W2 and does not write output 3); Houdini's GUI (nothing
  of the panel changed); W1's measured section (the rig mesh reads the spine and section W1 leaves on SPINES, so a
  measured lock needs no change here, but it was not run).

### W4b Blender import (session 089, 2026-12-07; branch `claude/grooming-v04-w4b-blender-40ce80`)

Files, all in `tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/`: `hair_rig_import.py` (operators
`wm.mono_fx_hair_rig_import` / `_remove_gone`, the Rig panel box), `hair_rig_import_logic.py` and
`anim_usd_cache_groom_id.py` (both bpy-free), `anim_usd_cache_exporter.py` / `_mesh_writer.py` (groom_id), `__init__.py`
(register, 4 scene props). Tests `tests/test_hair_rig_import_logic.py`, `tests/test_anim_usd_cache_groom_id.py` (28),
check `tests/blender/accept_hair_rig_import.py`; sandbox `tests/t142_w4b/`. `tools/fx/grooming/` untouched.

- **Import** (FBX per P4, the fixed UsdSkel too; the file picker opens on the asset's newest
  `04_grooming/publish/vNNN/*_grooming_rig.fbx`): armature and meshes at scale 1 with no rotation (the FBX unit scale
  and axis turn are baked into the data), tails on the next / end joint, deform bones on their control's rest, end bones
  removed, USD names from `jointNames`, `uv` (else `st`) render-active instead of `groom_id`, `c_*` not deforming,
  Copy Transforms deform <- control, a circle shape on controls, `c_hair_root.x` on the head by a **Child Of**
  constraint (the panel picks the head armature and bone, default `head.x`; the only armature with that bone is taken
  by itself). A file without Convert Units is scaled by 100 and says so; one without Remove Scaling from Joint
  Transforms and a UsdSkel with identity binds are refused, leaving nothing in the scene.
- **Trap found:** Blender 5.2's FBX import with `use_anim=False` leaves the control bones with a turned pose (up to
  2.9 rad; the hair stood 62 cm off). The import keeps `use_anim` on and drops what it brings.
- **Re-import** onto the rig in the file (found by `c_hair_root.x`, also after a join into the character rig): the same
  armature, rest updated bone by bone, keys and the rigger's constraints and own bones kept, new bones added. Gone
  bones (not in the file, or `gone` in `_grooming/rig_map.json`) are kept, listed, and deleted only by "Remove Gone
  Chains" (P10 (a)). A mesh is replaced only while it is as imported: another point count or shape keys leave it and
  say so; hair joined into another mesh stops every mesh update.
- **Anim USD cache:** a mesh with a `groom_id` UV map gets `primvars:groom_id` (texCoord2f, vertex, default time)
  whether Include UVs is on or not, never a face-varying `groom_id` and never `st`; the seam takes u 0. Points whose
  corners disagree otherwise (and points with no corner) get (-1, -1), outside every cell, with a warning line, so W5
  reports them instead of matching a wrong place. With Include UVs the texturing map is `st` even if `groom_id` was
  render-active. Every other mesh is written as before.
- **Numbers** (Blender 5.2.2 `-b --factory-startup`; cm, against Houdini's rig; limits of section 7 item 6), check
  103 / 103 PASS:

| input (S-SKEL) | bones | heads | tails | weights | rest points | posed |
|---|---|---|---|---|---|---|
| test FBX | 39 | 3.9e-5 | 3.9e-5 (36) | 2.9e-8 | 4.2e-5 | 6.3e-5 |
| test USD (fixed) | 39 | 1.3e-5 | 1.3e-5 (36) | 2.9e-8 | 3.6e-5 | 4.9e-5 |
| test FBX, no Convert Units | 39 | 3.0e-5 | 3.0e-5 (36) | 2.9e-8 | 2.8e-5 | 5.1e-5 |
| Helen FBX | 700 | 4.0e-5 | 5.0e-5 (696) | 2.9e-8 | 5.7e-5 | 9.9e-5 |

  Anim cache on S-UV's 61 hair meshes (`rig_cu.fbx`, `groom_id` render-active), Include UVs off and on: 11,834 /
  11,834 points with their own `groom_id`, 0 outside, 0 wrong. pytest 2132 passed / 12 skipped;
  `accept_anim_usd_subdiv.py` and `accept_rig_instances.py` still ALL PASS.
- **For W4:** one rig file holds one armature and its meshes; the file name ends `_grooming_rig.fbx`; `rig_map.json`
  schema 1 beside it (`_grooming/`) is where `gone` is read.
- **Not tested:** any file W4 itself writes (not built: the re-import "newer publish" was made by Blender's FBX
  exporter from S-SKEL's rig, with `groom_id` / `uv` added by the check); a Houdini FBX holding both a skeleton and UV
  maps; one mesh per lock together with an armature; a USD with `groom_id` and `st` imported; a Blender GUI (file
  picker, panel look: the panel was drawn into a recording stub only); a real ARP rig as head rig; linking the rigged
  hair into a shot with library overrides, and the rig publish of it; disk cost of `groom_id` on 48 frames (S-ORDER's
  +1.41 % not re-measured); changing the head bone on a rig that already has the constraint (it is left as it is).

### Port of the v0.4 lead onto main (2026-12-12; branch `claude/grooming-v04-onto-main`)

v0.4 resumed ("làm v4 đi", 2026-12-12). This merges `claude/grooming-v04-lead` (d7edb71a: W1a, W2, W3, W4b, W5 logic,
W7) into `origin/main` (1882510b, schema 17, ~327 commits since the lead branched), one merge commit (a merge, not
cherry-picks: the lead's 105 commits are mostly docs and the conflicts sat in few files). Main's behaviour wins where
both changed a thing; v0.4's additions sit on top. Sandbox `tests/t194_v04_port/`. Not in this port: W4 export (091's
branch), the W5 shot network (094's), W1's measured branch (main already has its own v0.3.x Measured).

**Conflicts and how they were resolved** (16 files):

| File | Conflict | Resolution |
|---|---|---|
| `model.py` (17 hunks) | both added `Measured` / `NewerRecord` / `clean_measured` / `Lock.measured`; main dropped the old migrations | main's file whole; added the lead's `_motion`, `RigLock`, `RigGroup`, `RigPending`, `RigRecord`, `clean_rig`, `clean_rig_pending`, `rig_numbers`, `Lock.motion`, `GroomData.rig` / `rig_pending`, their read and write. **SCHEMA 18**; migrate 17 -> 18 changes only the number. `to_json` writes `motion` only when not `rig_mesh`, `rig` only when set, `rig_pending` only when not empty: an untouched schema 17 groom writes the same JSON but the number |
| `model.py`, a bug found | the lead's `clean_rig` called `_number(v, what)`, a name the module defined again further down as `_number(raw, default)`: the later one won, so a bad `unit_cm` / `root` number read back as the field's name instead of being refused | the rig helpers renamed `_rig_number` / `_rig_triple` (strict, as written); test `test_rig_numbers_are_checked` |
| `config.py` (2) | both added the measured constants | main's; the lead's `OUTPUT_LABELS` (4th "Rig mesh"), `RIG_GRID_COLUMNS` / `RIG_GUTTER` / `RIG_RING_V0`, `MOTION_*`, `RIG_*` added |
| `logic.py` (6) | both added `measured_outline`, `outline_rays`, `spine_offsets` | main's kept; the lead's `RigSlot`, `rig_layout`, `rig_ring_v`, `groom_id_uv` / `groom_id_cell`, `rig_points`, `bone_base` / `bone_names` / `group_bone` / `joint_count` / `lock_side` appended |
| `controller.py` (3) | main's mixin list (Shells, Shade, Menus) and Properties' `shade_props` | `BonesMixin` after `CellsMixin`; `attach_bones` after main's rows; `bones_props` after `shade_props` |
| `ui.py`, `ui_menubar.py` (whole file: main moved them CRLF -> LF) | main's file | the lead's W3 hooks placed by hand: `ui_bones` import, filter word `bones`, `BN.status_parts` before main's tight filter, `BN.sheet`, Bones toggle after X-ray, the strip after the publish warning, `BN.relayout`, the four view methods, Display > Bones after X-ray. Rename bones now goes after main's layout-A lock menu (`ui_menus.lock_menu`), last; `test_grooming_t147_menus` lists it |
| `grooming_adapter.py` (whole file, line endings) | main's file | the `grooming_rig` imports, `rig_bone_info`, the `__all__` names |
| `palette_pairs.json` | both appended pairs | both kept |
| `tools/fx/grooming/CLAUDE.md` | both appended notes | both kept; "Schema stays 10" now says schema 18 |
| 6 test files | schema literals (17 vs 10) and the lead's tests of migrations main removed | main's tests, 17 -> 18; also `test_grooming_measured_model`, `test_grooming_shells`, `accept_shells` (`loft_migrate_16_to_17` reads the current SCHEMA). `test_grooming_w1a_model.py` rewritten: schema 9 -> 10 became 17 -> 18 (and "unset v0.4 fields are not written"); its measured-record tests dropped (main's `test_grooming_measured_model.py` covers main's record, whose fields differ, e.g. `centre`) |
| `otls/mono_grooming.hdalc` | binary | rebuilt from the merged `build_hda.py` (`_rig_mesh_net` / `_rig_bones_net` after main's network; built in the sandbox, copied in) |

`docs/plans/grooming_v0_4.md` merged by itself (the lead's full plan over main's decisions-only file; main's "Root
area overlap" section kept).

**Checks** (hython 22.0.466, Blender 5.2.2):

- pytest: 2636 passed, 12 skipped (the whole `tests/`, grooming and the Blender add-on's).
- Rig nets on main's network (`probe_rig.py`, t141's probe): helen_edited's RIG_MESH 12,028 points / 12,400 prims,
  RIG_SKEL 866 points (400 deform, 400 control, 62 end, 3 group, 1 root), sides l 18 / r 18 / x 26, weights 12,028
  points, none empty, sums 1 +- 3e-8: **the skeleton, weights and record hashes equal the lead's t141 run bit for bit**.
  On helen_t193 after Detect + main's Measure (61 locks, all measured): RIG_MESH 11,834 points (61 x 194), skeleton
  889 points, no error, weights sum 1.
- `accept_shells.py` on helen_t193: 67 checks, all pass (as main's t193 run; `draw_bang_11_how_close` reported only).
- `accept_shade_ramp.py`: 11 checks pass; r1 (every Cd of output 0 with Shade on) bit-equal to main's build.
- `tests/blender/accept_hair_rig_import.py`: 103 / 103 PASS (the lead's t142 run: 103 / 103), same lines.
- **accept_v04 item 1** (`--only i1`, eq-base = a `git archive` of origin/main 1882510b, `t194_v04_port/i1_vs_main/`):
  **42 checks, 42 pass, 0 FAIL, 0 KNOWN** (on the lead, against v0.3's `det_base_ffeb23c`: 42 / 42). Same scenes and
  definitions: shots' outputs 1 / 2 and publish equal SHA-1, Helen's 7 scenes every lock a base state (10 base runs of
  main's build, 2 of the port), nothing measured or rigged on open. `v04_accepted` false (an `--only` run).
- **Outputs 0-2 untouched, against main** (`probe012.py`, every attribute of every class + topology, single-threaded,
  2 runs a build): sh020_t79 and sh025_t79 outputs 0, 1, 2 equal SHA-1; helen_edited and t98_h1_counts outputs 0 and 2
  equal, output 1 differs between main's own two runs (hairclump::2.0's known spread) and each port run equals one of
  main's; helen_t193 (no locks stored) empty on both.

- **The lead's sandbox checks re-run on the port** (lead 105's ask, 2026-12-12; `t194_v04_port/w2w3/`, the lead's
  scripts and scenes copied unchanged):
  - Plan 7 item 4, `check4.py` (t137) in two processes side by side, judged by its `compare2.py`: **every row equals
    the lead's**. The topology hash was the same after all 33 steps, with 0 errors. Two processes gave the same
    topology and full hash. A drawn lock appended 194 points at the end and its deletion gave back the open state.
    With a frozen record the slots went 61 -> 60, 62 -> 61, 64 -> 62, then 65 -> 63 after a delete, as on the lead.
    The same steps moved the rig mesh. Output 3's cook: median 0.034 s, worst 0.062 s. One improvement: output 1 is
    now equal between the two processes on every step, where the lead differed on 12 (hairclump's multithreaded spread).
  - W3 two processes (t141 `run2.sh`, `probe.py`): on helen_edited and helen_v01, the skeleton, weights and record
    hashes are equal between the two processes, and **equal to the lead's**. RIG_MESH 12,028 / 11,834 points,
    RIG_SKEL 866 / 857, no error.
  - `check5.py` (t141: freeze, re-place, gone, Rename bones): **every field equals the lead's**. v001: 62 new.
    Republish: 62 frozen, same names and rest. v002: 60 frozen, 2 gone, names 60 / 60 equal to the first. Joints off
    the guide: 2.3e-14 cm. Rename bones is one undo step, pending, listed in the record; the copy still equals v001,
    and undo clears it. Joint Deform at rest: 3.6e-5 cm. Preview 4.2 s (lead 5.5 s).

**Not tested:** Houdini's GUI (the Bones toggle, the strip, and Rename bones' place in main's layout-A menu: only
pytest's recording stubs); accept_v04 item 1 against v0.3's eq-base `det_base_ffeb23c` (main's v0.3.x changes move
those grooms by design, so it is held against main's build instead); a rig on a groom with shells / lofts beyond
helen_t193's measured locks; W4 / W5 network / W1 branch work. accept_v04's items 2-14 are still `not_here` rows (no
wave has turned them into steps), so item 4 runs as check4 above.

### W4 export onto main (2026-12-12; branch `claude/grooming-v04-w4-export-main-b250e0`, from main 5b01f1d)

091's W4 (block "W4 export" in 5.4) brought onto main after the v0.4 port. Sandbox `tests/t195_w4_main/`.

- **How.** 663c841 (export) and 0d4bf8f (item 15 publish step) cherry-picked. Conflicts: `grooming_adapter.py`'s
  `_KEY_SKIP_PARMS` (main's set plus `publish_rig_fbx_path`), `tools/fx/grooming/CLAUDE.md` and this plan's section 10
  (both sides kept), the HDA (rebuilt). f9596e4 (no "no save path set" warning) not taken: main already has it
  (`_usdexport_save_path`, ported in t147). 091's merge plan with 083's item 15 rows (`w4_083_merge_i15.md`) does not
  apply: main has no `judge_i15` / `test_grooming_i15_no_mesh.py`; main's `hair_wired` (t151) is what 091's unwired
  run waited for, and it now passes.
- **One change.** Publish writes the rig only when a lock grows a chain or the scene holds a record
  (`rig.publish_has_rig`): a groom with no locks published an empty skeleton (0 chains) beside main's files.
- **A groom never rigged, against main** (`run_cmp.sh`, `pub_cmp.py`, single-threaded, main = `git archive` of
  5b01f1d): helen_edited (62 locks) publishes the same groom and mesh USDs byte for byte (file and flattened text), plus
  the rig's three files; grooming_data.json differs only by `rig`, publish.json by `rig_usd` / `rig_fbx` (and the date
  and sandbox paths). A new node with no locks: the same five files as main, every one byte-equal but publish.json
  (date, paths); no rig files.
- **Checks** (hython 22.0.466, Blender 5.2.2), next to 091's:
  - pytest: 2670 passed, 13 skipped (the whole `tests/`; 091: 2266 / 13 on the old base).
  - accept_v04 `--only i5,i6,i15` (`run_v04.sh`, out `out_v04/`): **12 / 13 PASS**; the FAIL is `i5_sides_of_helen`,
    the same as 091's (P8's rule 17 l / 18 r / 26 x, the hand list 27 / 25 / 9, 29 of 61 differ): P8 still to decide.
    Every other number equals 091's: v002 60 / 60 and v003 59 / 59 chains frozen, the lengthened lock keeps 10 joints
    (guide 65.4 -> 98.0 cm), joints on the guide 2.3e-14 cm, end joints USD / FBX 61 / 62 / 62, 3 group bones, Rename
    bones listed `["hair_bang_01.l", "hair_fringe_renamed.l", "v003"]`; names 796 / 816 (v001 / v003), weights 0, rest
    5.8e-5 (FBX) / 3.8e-5 (USD) cm, posed 9.8e-5 / 8.2e-5 (v003 1.4e-4 / 1.1e-4); usdchecker 0 on v001-v003; the five
    StagedFiles cases leave 0 files, the rig FBX in the way is refused, v002 then publishes; P2 refuses a v002 copy at
    v004; point-order table 61 / 61 (v001) and 60 / 60 (v003) meshes, FBX and USD path, every lock MATCHED by
    `groom_id` and by the table. Publish 24.1 / 8.1 / 8.2 s (091: 19.9 / 7.3 / 9.5).
  - Item 15 (`i15_publish_groom_and_rig`): **PASS on input 1 never wired** (091: FAIL, waiting for `hair_wired`).
    4 drawn locks, 568 strands, 7 files, chains l 10 / r 11 / x 4 / x 5 joints; Blender FBX heads 3.0e-5, rest 5.0e-5,
    posed 1.5e-4 cm; USD 1.3e-5 / 2.6e-5 / 2.1e-4; weights 0; table 4 / 4 both paths; usdchecker 0. The mesh-wired run
    gives the same rig numbers (95,417 strands).
  - Blender: every publish's FBX and USD through W4b's import (`accept_hair_rig_export.py`): ALL PASS, names exact;
    W4b's own `accept_hair_rig_import.py` on this branch: 103 / 103 PASS (as the port).
- **Not tested:** Houdini's GUI (a publish from the panel, the strip, undo of the record step); accept_v04 item 1 and
  accept_v03 eq on this build (the publish's groom / mesh USDs were compared against main on helen_edited and an empty
  node only, not sh020 / sh025); a scene in another unit than metres; W5's network reading these files (not built);
  the anim publish of a re-imported rig after a rename; any FBX reader but Blender 5.2 and Houdini 22; a groom whose
  locks are all excluded with no record (pytest only).

### W5 network onto main (2026-12-12; branch `claude/grooming-v04-w5-shot-main-7f7538`, from main 53866ee)

094's W5 network (block "W5 network (t146 ...)" in 5.5) brought onto main after W4. Sandbox `tests/t197_w5_main/`.

- **How.** 9fddd32 (network) and 8323d9a (runs on the s_anim scenes) cherry-picked. Conflicts: `grooming_adapter.py`
  (main's imports plus `shot_status`), `tools/fx/grooming/CLAUDE.md` (both notes kept), `accept_v04.py` (main's W4
  steps i1 / i5 / i6 / i15 and W5's shot steps i8-i11 / i14 side by side; `--anims`, `--shot-work`, `--blender`,
  `--sides`), `test_grooming_accept_v04.py` (the item check counts both), the HDA (rebuilt).
- **One fix** (486f0c4, `shot.frames_of`): a ring's normal is now the centre line's tangent (S-ROOT's frame), the
  width axis made square to it. The normal from the ring's own points wobbles from frame to frame on a tilted root
  ring and the root zone turned with it: hair_bang_11 sh025 f45 moved 0.117 cm at point 8 of 33 against its tube's
  0.069 (step 1.69); with the tangent 1.03. Test `test_the_normal_is_the_centre_lines_tangent_...`.
- **094's two faults** (run `shot3`, sh025 + sh020 on the s_anim copies, anims `t136_clean_anim/out`):
  - Frame step 1.67 on hair_bang_11 f45: **fixed** by the frame above (sh025 worst now 1.065, the same hair_bang_11 f45).
  - Root worst on sh025 (094: 0.084 cm hair_back_05 f29-32; here 0.160 cm hair_back_19 f31): **explained, not
    changed; the lead's call.** The root sits exactly where it is bound, on its scalp quad's bilinear place
    (rs_w = 0, the scalp matched, all 61 locks moving). That quad bends out of plane on those frames (prim 1107 by
    1.21 cm for hair_back_19, prim 1103 by 0.92 cm for hair_back_05), and item 8 measures with `xyzdist` to the
    animated scalp, which reads a folded quad as two triangles: 0.16 cm off, 0.18 cm to its own prim. Snapping the
    root to the nearest scalp point instead (minpos on the quad: 0.069; a triangulated scalp: 0.094 and a 0.0055 cm
    gap at rest) did not pass either and was taken out. Pick: measure item 8 against the bound prim's bilinear surface
    (what the hair rides on; then 0), or keep the limit and triangulate the shot's scalp (the root then slides on
    folded quads). p95 per lock-frame stays 0 over 0.1 cm on both shots.
  - Item 10 sh025 hair_back_03 f30 0.342 cm off its tube: the back root ring swings ~3 cm off the scalp there and the
    10 % zone keeps the hair on the scalp (S-ROOT's design; tube_only is 2.7 cm off the scalp at p95).
  - sh020 bangs (step 2.02 hair_bang_20 f12, item 10 up to 1.63 cm on bang_20 / 19 / 02 / 03): the provisional 3 / 9 cm
    bang zone on the transfer anim's bang crumple, the same as S-ROOT's z3_9 run (step 2.021). New against S-ROOT: one
    fold, hair_bang_20 f9 (S-ROOT 0). P7's bang zone is still provisional.
- **Item 9 / 10 per kind** (`shot3/per_kind_<shot>.md`, beside S-ROOT's runs):

  | shot | kind | roots worst cm | stretch | joint p95 deg | step | folds | tube diff cm |
  |---|---|---|---|---|---|---|---|
  | sh025 | back (10 % / 10 %) | 0.160 | 1.050 | 25.86 | 1.044 | 0 | 0.342 |
  | sh025 | base (10 % / 10 %) | 0.0016 | 1.061 | 2.27 | 1.045 | 0 | 0.0033 |
  | sh025 | bang (3 / 9 cm) | 0.0015 | 1.005 | 1.78 | 1.065 | 0 | 0.0033 |
  | sh020 | back | 0.0015 | 1.045 | 2.90 | 1.479 | 0 | 0.012 |
  | sh020 | base | 0.0016 | 1.002 | 1.80 | 1.476 | 0 | 0.0028 |
  | sh020 | bang | 0.0016 | 1.024 | 10.69 | 2.020 | 1 | 1.626 |

  S-ROOT's own runs on the same anims: back 1.047 / 1.483 step, base 1.042 / 1.233, bang 1.049 / 2.021, 0 folds.
  sh020 back / base steps (1.48) are over the 1.4 limit per kind but under the shot's worst (the bang); S-ROOT had them
  too.
- **Cook time** (item 11, hython, 99,927 strands, 61 locks, `--jobs 2` so two shots shared the machine): sh025 median
  0.672 s a frame, worst 1.318, first 2.644; sh020 0.686 / 1.296 / 2.686; the match 0.179 / 0.182 s.
- **Item 14's control:** output 1 = the rest groom within 1.34e-5 cm (frames 1 and 8), both shots.
- **Same as main** (`run_i1.sh`, accept_v04 item 1 with `--eq-base` = `git archive` of 53866ee, `t119_w2b/work_v03`):
  every i1 row PASS (sh020 / sh025 rest and f30 outputs 1 and 2 hash-equal, helen fresh / edited / v01 as saved,
  t97 / t98 scenes, publishes); i5 / i6 / i15 as W4's block (12 / 13, `i5_sides_of_helen` = P8).
- **Round trip** (W4's publish v001 of t195 -> Blender 5.2.2 anim -> the shot; `roundtrip/`): **runs**, FBX and USD paths alike. Blender
  (`blender_anim.py`) imports v001's rig through W4b, keys every hair control past the first joint (335) to 12 deg /
  -8 deg about X at f12 / f24 and exports the anim USD (frames 1-24, 61 meshes); `rt_shot.py` gives the work file the
  publish's `rig_map.json` (the work file is saved before the publish and holds none) and wires the anim into input 3.
  All 61 locks MATCHED by `groom_id`, all moving every frame, no line on the panel. f1 = rest within 6.1e-5 cm (tube
  5.4e-5). Roots 1.6e-5 cm off the animated scalp at worst. Cook median 0.33 s a frame (FBX) / 0.34 (USD), worst 0.49,
  the first 5.2 s (match included). Item 10's measure at f1 / 6 / 12 / 18 / 24: f1 and f18 pass; bang locks fail on
  the bent frames (f12: hair_bang_10 0.44, bang_06 0.41, bang_18 / 09 / 20 / 15 / 19 / 16 0.18-0.36 cm; f6 bang_07 0.10; f24: bang_06 0.15, bang_09
  0.12): this bend turns every joint, so the tube bends inside the 3 / 9 cm bang zone, where the hair keeps
  to the scalp. A posed body, not bent hair, is what the zone is for: one more point for P7's bang zone.
- **pytest:** 2686 passed, 13 skipped (the whole `tests/`); 2715 passed, 13 skipped after merging main 95857c3 (Pen lock, Shell keys; no HDA or shot change there, so no rebuild).
- **Not tested:**
  - the panel in the GUI (no GUI without the user's OK);
  - item 10's Curl case; item 14's fault runs; item 11's Cache flow (Cache shot not built);
  - a real Blender anim of a body (the round trip bends hair controls only), the transfer anim (item 8's
    `i8_transfer_and_blender_anims`);
  - the point-order table route (every lock here matched by `groom_id`);
  - library overrides, an ARP rig, cloth / Vellum; a scene in another unit than metres.
- **094's choices made without the lead** (still to confirm): lock kind from the group, then from words in the lock's
  name; a PATH_REST lock carried rigidly by the skin at its root; the display's mesh and guide parts stay at rest on
  the rig path; a packed USD input unpacks every gprim that has `groom_id`.

## 7. Acceptance (`accept_v04.py` items; numbers fixed now, never loosened to pass)

1. **v0.3 scenes open the same.** Every scene in v0.3's `--eq-base` list (and the eq-base snapshot taken on v0.3's
   merge 630486b) opens with output 1, output 2 and the publish byte for byte (SHA-1), before any v0.4 action.
   Nothing measures, freezes or writes a rig on open.
2. **Measured conversion** (moved to v0.3.x: section 1; not in v0.4's gate). After Measure on Helen: per lock, the stored width / depth at each station within 2 % of
   the card's measured section (same `measure_samples`); with input 1 unwired, output 1 byte-equal to wired; hair
   outside its made mesh by over 2 mm past the root fan no worse than today's oval (median 0.18 %, worst 3.3 %, 11
   locks over 1 %); grooming-check passes today's limits unchanged on the converted groom.
3. **Conversion keeps the look** (moved to v0.3.x with item 2). Converted against unconverted, per lock: strand root-to-tip centreline p95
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
15. **Groom without a hair mesh** (the user's ask, 2026-12-07). A new node with input 1 never wired, scalp only, every
    lock drawn (Draw lock): cooks with no node error and no warning but the one that says Detect needs a mesh; Detect
    makes nothing and says so on the result line, never raises; outputs 0-3 hold the drawn locks (hair, made mesh,
    rig mesh with one tube a lock, the skeleton); Publish writes the groom and the rig (W4's three files); save, reopen
    and a second process give the same SHA-1 on outputs 1-3. Then wiring a hair mesh in later and running Detect adds
    its locks without moving the drawn ones (their ids, slots and bone names unchanged).

Readings of items 8 and 9 (lead 077, 2026-12-07, asked by W7 / 086): item 8's "worst under 0.02 cm" is the single
worst root, any lock, any frame. Item 9's 1.45 x is graded on every strand's max, with the lock p95 reported beside it.
The reference (v0.2b t79, "up to 1.45") does not say which statistic it used. A run that fails only on the max is a
FAIL until t79's statistic is traced. The limit is not loosened.

### W7 scaffold (086, 2026-12-07)

Files: `tests/houdini/grooming/accept_v04.py` (judging + run, importable without Houdini), `accept_v04_eq.py` (one
scene in its own process), `tests/test_grooming_accept_v04.py`, `tests/test_grooming_check_shot.py`; shot metrics in
`.claude/skills/grooming-check/scripts/qc_metrics.py` (`SHOT_LIMITS`, skill section 1b). Sandbox
`tests/t138_w7/run_accept.sh <new out folder> [--only i1]` (eq-base `t119_w2b/det_base_ffeb23c`, scenes `work_v03`;
the reference is now `det_base_fe09afe3`).

**Verdict rule (the user's ask after W8, 2026-12-14; replaces the `not_here` rows below).** Item 4 has its own step
(`accept_v04_topology.py`). What no step measures is a BY_HAND row, never logged as PASS; `v04_accepted` is true for a
whole run with no script FAIL, and accept.json's `verdict` lists the BY_HAND rows beside it. Items 2 and 3 are v0.3.x's.

- Item 1: v0.3's `--eq-base` scene list (4 shot variants; 7 Helen scenes, 10 base runs and 2 of this build each).
  Held: output 1 (v0.3's digest), output 2 (every attribute and the topology), both publish USDs' content (every
  prim, authored attribute, relationship, stage unit / axis; the publish JSON records are left out: dates, schema),
  and `groom_data` as stored right after opening holds no `measured` lock and no `rig` record. Wider than v0.3's
  accept: output 2 and the publish on every scene but the two frame-30 variants, which only cook.
  Helen keeps v0.3's definition 1 (a known-varying lock may move no more than the base's own run-to-run spread).
- Items 2-14: named rows in `accept_v04.NOT_HERE`, each with its wave and its number from section 7;
  `v04_accepted` is false while any row is not_here, and for any `--only` run. A wave adds its step to `Run` and
  removes its rows. `KNOWN` is empty.
- Shot metrics (items 8, 9, 10, 14): pure numpy, tested on a synthetic scalp and two tubes: the rigid control passes,
  each fault fails (root zone off, one root 0.05 cm off, stretch, kink, fold, jump, tube moved 1 cm, wrong match,
  missing or reshaped strand, NaN, nothing measured). Item 10 is graded on the whole mesh (t56) and also on each
  lock's own tube (stricter than the words: one wrong tube of 61 cannot move a whole-groom p95).
- Item 1 again after the lead's A5 and PR #85 (the user's ask, 2026-12-07; `tests/t138_w7/item1_a5/accept.json`,
  commit 1c068e8): **42 checks, 42 pass, 0 FAIL, 0 KNOWN**, 18 min; no lock outside a base state. pytest 2039 passed,
  12 skipped. HDA, adapter, build, model, logic and config are unchanged from v0.3's merge 630486b there.
- W1: `opened_actions` reads W1a's contract as committed in 956bad0 (`locks[].measured`, top-level `rig`, null until
  set; an empty rig record counts as written). W1a's code was read, not merged or run here.
- Item 1 run (2026-12-07, `tests/t138_w7/item1/accept.json`, commit 8cb1206 = this branch with the lead's dac4c41
  merged; its grooming code equals v0.3's): **42 checks, 42 pass, 0 FAIL, 0 KNOWN**, 32 min with 3 jobs. Every Helen
  lock matched a base state exactly (the base's own spread over 10 runs was at most 1.2e-5 cm, locks 17 and 59). The
  base build binds its own HDA and adapter, checked apart on helen_edited. The run was `--only i1`, so
  `v04_accepted` is false. It has not been run against a build whose output differs: that it fails there is shown
  only by `test_grooming_accept_v04.py`'s cases.
- Not tested: the metrics on a real shot (nothing feeds them yet) and `mesh_distance`'s speed at Helen's size (it
  fans quads; `xyzdist` is bilinear); items 2-14; no GUI.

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
- The lead keeps the "Trạng thái" column of the waves table (section 6) current whenever a wave starts, merges or
  stops: `✅` done, `◐` running, `○` not started, the mark first, then the session or commit (`◐ 088`, `✅ baf0f1b`).
  The Plan tab of the plan-board pane reads that column.

## 10. Handoff between sessions and accounts (newest first; whichever account is lead keeps it)

- **2026-12-17, lead 105 -> lead 160** (the user: "Mở lead mới"). The plan lives on the lead's branch only (it conflicts with
  main's older copy of this file; nothing else on the branch differs but two docs): 160's branch is cut from
  claude/grooming-lead-105-b5a255, which nobody writes to any more. The newest state is the last blocks of section 10 (search
  "The ramps of Helen's hand groom"). main is acd47f5d (#180, #182-#187 merged).
  **v0.1.56 is tagged on 036c886f (#186)** (the user: "release trước đi", "Merge và phát hành", 2026-12-17), before W9's user look and with the made
  mesh's slanted tip not fixed (named under Known in the notes).
  - **Waits on the user, asked and not answered**: (a) 157's lighter made mesh, e28774a1 on claude/groom-mesh-lighter, no PR: open the PR and merge,
    or first have 157 fix the root of hair_base_20 (0.0301, limit 0.03). Before / after pictures were sent.
    Answered 2026-12-17: "Sửa gốc trước", sent to 157. (b) answered "Tỉa và nới", done 2026-12-17: Helen's back tips:
    feather them more like the hand groom, and widen hair_back_02 and hair_back_12 (last handle's Width; too narrow) or leave.
  - **Test window**: Houdini pid 47436, MCP port 8101, secondary screen, t241_axis/work/helen_axis.hiplc, UNSAVED, the user works in it:
    never save, reload or close it without their word. `mono_grooming` and `mono_grooming_new` hold the groom of
    t243_ramps/py/hand_stack.py (one undo step each); hair_bang_12's density 500 is the user's. gui.lock's line "lead 105:" stands for it.
  - **Sandbox** (E:/01 Dev/sandbox/claude/grooming/tests): t241_axis/h.sh <script> (hython on the suite under test), py/stack_run.py (measure +
    USD export), py/tipw.py (tip widths); t242_karma/py/karma_var2.py (Karma render of a groom USD), py/stack_sheet.py (sheet);
    t243_ramps/work (hand groom copy ref_v007.hiplc, hand_v006.usdc, groom_*.usdc); t157_mesh_rays (157's pictures).
  - **Open for v0.4**: root joints and hair_base_09's look; whether the rig mesh root follows the head; bang zone items 9 / 10 (a real
    bang anim); the tool's Publish, a real shot and a long range; two wrong tooltips (ring / tilt; Anim and Motion input numbers);
    four dead Shell buttons; W9 look and release. Known and left: 400 px at UI 1.5 scrolls sideways.
  - **Sessions**: 157 local_92a28652-74d6-4b5f-8e3e-cde4e6b8bfe9 idle (mesh lighter), 159 local_24e2a978-cdf6-4a29-bd22-afc6036fb167 idle
    (done). Archive only on the user's word; not 157 before (a) is settled. Next free session number: 161.
- **2026-12-11, the user's test of main e67b866 (t175, sandbox `t175_user_check`).** Mesh display + move: the
  `mesh_color_parts` cook failed in `_splice` ("Invalid attribute name": the whole merge holds every part's
  attributes, a changed part lacked one). 115 fixed it (PR #106 057ec5d: skip an attribute the changed part lacks,
  plain merge when old / new differ; hython `accept_splice_missing_attr.py` red before, green after; pytest 1533). The
  test Houdini's suite moved to 057ec5d and the adapter reloaded; the node cooks clean. Trạng thái: ◐ the user's
  test; ✅ PR #106 merged 6937dcc.
  Then (screenshot `t175_user_check/report/mesh_move_preview.png`): moving in Mesh display, the drag preview drew a
  lock's cached strands from the last hair cook (an older shape) off the carried outline; `carry.fits` compares with
  the outline's widest half-size, so they passed (hair_bang_01 0.79-0.91). 116 PR #107 69ae30c: the preview draws
  strands only where the lock's display draws hair (Hair / Hair preview, `carry.lock_mode` lock > group > node);
  Mesh / Guides show spine and outline. pytest 1534 (new test red before), hython on Helen 24 / 0 strands. Loaded into
  the test Houdini (suite at 69ae30c, modules reloaded); ✅ PR #107 merged (the user).
  Real-mouse run on main 707c953 (the user: "thử thao tác chuột đi"; t173 runner, scene helen_live_check_r4):
  v02b_real 13 / 15, v03_real 9 / 10. b6b (Esc in a drag, 3), p1, b7g now pass (red on 112's real1). Left: b6d row 4
  (UniKey Telex turned "t","e" into "tê": the E key never reached Houdini, as in 113's run), b6c (tool kept Edit,
  menu closed, Esc to the menu: the check's verdict looks wrong, red since real1), p05 (script error, None.actions).
  No step drives a move in Mesh display yet. 117 (PR #108, real mouse on 707c953 + branch, all touched steps green):
  b6c verdict fixed (the tool was right), p05 opens the Guide stack itself and drags from a thread, an IME guard
  (`ime_guard.py`, step s0) stops the run under UniKey Telex ("turn UniKey to E": Telex rewrites VK and scan-code
  keys, VK_PACKET misses Houdini's T/R/E), new `t175_mesh_display_drags` / `t175_guide_display_drags` (T/R/E drags:
  no node errors, no strands in the preview, outline on the carried surface p90 0.004-0.033 cm) 6/6; `hung()` lets
  go of held buttons. Then the rest (e4b06ff): v02b k1 / m4 / k3 / b6b / p1 / b7g 13 / 13, v03 s14 / s16 / s17 / s18
  green: every real-mouse step of both parts green on 707c953 + the branch. UniKey keeps E / V per window: the s0
  probe in its own Tool window passed while the viewport was in Telex, so the probe field is now a child of the main
  window (s17 green only with UniKey closed). Trạng thái: ✅ PR #108 merged d33973f.
  Then, still in the user's test: X-ray off had no effect in Edit points (`points_view.view_rule` forced Strong in
  the Edit step); 118 PR #109: X off in Edit shows the whole groom as Select does, X on stays Strong; pytest 1535.
  Trạng thái: ◐ PR #109 not merged. The panel's poll raised IndexError in `_value_and_source` (a lock selection
  whose ids are all gone), again and again: `poll_spine` ran before the refresh, so after an undo took a
  picked lock away properties read gone ids. 119 PR #110: `_drop_gone_locks` at the start of `properties` and in
  `_show_tool_change`, `_value_and_source` safe on none; pytest 1536 (2 new, red before). Trạng thái: ◐ PR #110 not
  merged. The shading part gets its own section (the user, with a screenshot of the view bar's Lock color chip):
  120 (t177, the user's pick A of three): a fourth Properties tab Settings | Measured | Effects | Shading for
  the whole groom (Shade checkbox, Lock color %, HAIR / MATERIAL rows with Reset, Reset look, the selection's Viewport
  color moved from Settings › Look); the view bar keeps only the Shade toggle; the tab reads "Shading  on" while on.
  pytest 1537, grabs 400 / 760 / 1100 at 1 / 1.5, contrast 167 / 172 (5 known); not in the GUI. Trạng thái: ◐ PR #111
  not merged. The user's blunt tips on the fresh node: none of its 61 locks is measured (Measure from the mesh).
  Test Houdini reopened on d33973f + #109 / #110 / #111 (suite 695b9d2, merged locally), Detect then Measure run for the
  user (61 measured: 60 by edge loops, 1 by samples, hair_bang_18 has triangles; 6.2 s; not saved). Then the user:
  Ctrl+A in the tree drops the selection to the Automatic layer row, and a small window flashes on a lock pick: 121.
  120 offers per-lock material from a pool of 8 sets, waiting on the user. 121 PR #112 (merged b3f0d21): Ctrl+A
  keeps the locks (a layer / stack row wins only as the row clicked last), and the flash was the More rows shown
  before `addWidget`. 118 added a GUI check of X-ray off in Edit (4 / 4, via `set_xray_on`, not the real X key).
  Merged on the user's word: ✅ #109 82717b2, ✅ #111 fad2fd7, ✅ #110 da662de (its CLAUDE.md conflict with main
  resolved by the lead, both notes kept, pytest 1544). Test suite at main da662de, test Houdini reopened, Detect +
  Measure 61. 120 per-lock hair look (lock > group > All locks, key `shade_look` in groom_data, colour keys as spine
  prim floats, material sets 0-7 `<key>_s<n>` written with groom_data in one undo step, HDA rebuilt, no schema bump):
  PR #113 519c02c (cherry-pick of 072b3d7, pushed to #111's branch after its merge); pytest 1554; hython on Helen 0.41 s
  a material edit, no lock regrown. 120's GUI check (own Houdini 8102, through the Shading tab's widgets): group
  hair_bang Blonde / rough 0.8 / metallic 0.2, hair_bang_01 also tip 2 / metallic 1 -> hair_s1 / hair_s2 / hair_r as
  meant, ~1 s an edit. Trạng thái: ✅ PR #113 merged (the user). The user's tree reports (via 120): drag-select from the
  right-hand column, Shift+click a group range upward selects only the last group -> 121 PR #114 2b39b83: a drag
  from the Strands column rubber-band selects (the name column still drags rows; the selection is sent once, on
  release); several groups (or groups with locks) become every lock of them, group rows lit; a group passed over by a
  lock-to-lock range counts as passed only. pytest 1549 (3 new red before). Not in the GUI. Trạng thái: ✅ PR #114
  merged (the user). The test scene is now
  `t175_user_check/work/helen_fresh.hiplc`, a NEW grooming node on the same three inputs (the user: no old node),
  made by `py/make_fresh.py`; the test Houdini opens in the MONO_Grooming workspace.
  Test Houdini reopened on main 4bdb9bb (#113 + #114), Detect + Measure 61 locks, no error. The user: a lock only
  picked in Edit points already reads "editing" in the tree (`spine.attach_spine` marks every edit target whenever the
  tool is Edit points, its Select step too). The user's pick: "editing" only once the lock is really edited (Enter,
  double-click, a handle drag), a pick in the Select step shows the selection colour only. Sent to 121 (new branch from
  main 4bdb9bb, new PR). 121 PR #115 3c542f2: `attach_spine` marks editing only when `in_edit_step()` (Edit points
  and its state step "edit"); viewport handles / outline / X-ray untouched (they read the step themselves). pytest
  1559 (new test red before). Not in the GUI: whether the tree redraws when the step changes from the viewport is
  still to see. Trạng thái: ✅ PR #115 merged 20ab21f (the user). Test Houdini reopened on 20ab21f (pid 49996),
  Detect + Measure 61 locks (60 edge loops, 1 samples), no error; the user checks the tree.
  Session 121 archived (the user; PRs #112, #114, #115 merged).
  The user: a pick in the viewport is fine, a pick in the panel's tree flashes the parm pane. Sent to 122
  (branch from origin/main). Trạng thái: ◐ 122.
  The user: the viewport right-click menu (Edit points) gets the tree's lock actions only (Measure / Measure again,
  Include, Move to group, Copy / Paste settings, Reset settings, Confirm match, Whorl, Display); group actions stay in
  the tree, plus Pick its group (every lock of the picked locks' groups); the menu laid out by task, not a flat list
  (the user: "để ý sắp xếp"). Sent to 123. Trạng thái: ◐ 123.
  123 PR #116 b649de2: blocks Shape | Pick (+ Pick its group, label names the group) | View + Display | Lock › /
  Settings › (copy / paste / reset, Move to group, Whorl, Confirm match) / Hair › (include-exclude, flip, measure) |
  Remove | Tools; same order in Select and Edit; no hotkey (G / Shift+G are Houdini's). pytest 1584. Not in the GUI.
  Trạng thái: ✅ PR #116 merged a71fd0c (the user); test Houdini reopened on it (pid 13648), Detect + Measure 61, no
  error. Session 123 archived (the user). 122 PR #118 (no Properties flash on a tree pick, t180; the user saw the flash gone in
  the test Houdini), session archived by the user; Trạng thái: ✅ PR #118 merged 9a48e8a (the user). The user: review Draw lock and find
  ways to improve it -> 124 (report only, `t181_draw_review.md`). 124's review: `docs/plans/grooming_draw_review_t181.md` (read from the code, nothing
  measured): top P1 strokes over the skin (today every point after the root is on a view plane through the root, so a
  front stroke crown -> cheek goes through the skull), P2 live lock while drawing, P3 smooth + handle count + Pen lock
  (note 47), P5 new lock takes after its neighbour, P4 mirror X; stopgap P9 warn when hair lands inside the head.
  Trạng thái: ✅ review; ○ the user picks directions (4 open questions in its section 6).
  The user's direction (2026-12-12), replacing P1: strokes land on a precomputed hair shell (the hairstyle's frame,
  with whorls, parts, rise / out / in); + / - offset the shell to pick the layer; the root stays on the scalp. Draw is
  mainly for grooming from scratch (no hair-card mesh), so the shell's form cannot come from a hair mesh. Lead's
  probe: a VDB shell of Helen's 196k-prim card mesh cooks < 0.1 s at 5 mm. Offset by SDF level; grooves fill in as it
  grows. Sent to 124: shell source without a mesh (procedural from scalp + whorls + parts + volume controls / an
  optional blockout mesh / grown from drawn locks), interaction, 2-3 mockups, optional hython spike; then held at
  once (the user: "đừng làm vội, chúng ta đang brainstorm"). Trạng thái: ○ brainstorming with the user, 124 paused.
  Brainstorm so far (the user, 2026-12-12): one click picks the crown; the shell is generated from it, draped down
  like a cap (flow out from the crown and down, edge at the hairline); a part stroke is added (a groove, hair splits
  either side); + / - offset the shell. Several kinds of shell; the ones made are kept in a list, the one picked
  is the one strokes land on; shells are saved per character (in the groom node, listed in the panel), not in a
  shared library. Sheet shell (long hair, also bangs): drag a line across (nape ear to ear / forehead), then drag down
  to the length; the sheet bends along the back and joins the cap smoothly. The user: test whether this rebuilds
  Helen's hair -> 124 spike t183 (hython, sandbox; spines of the 61 measured locks vs the shells, distances, images).
  t183 (`t183_helen_shell.md`, sandbox `t183_helen_shell/`): partly. Cap + bangs fit (mid-length p50 2-4 mm; base
  p95 14.5 mm, needs a cap height profile from the crown, ~4 keys); flicked ends miss (p50 26 mm). Back hair (floating,
  fans 14 -> 70 cm): one sheet p50 37 / p95 79 mm, two sheets (inner / outer rows) 21 / 45 mm; waves and end curls are
  not a shell's (lock settings / Edit points). Missing: cap height profile, sheets that widen and take a drawn side
  profile in any direction, several sheets from one line, rim flick. Helen has no part. ~15-17 gestures of shells +
  ~61 strokes. Trạng thái: ✅ t183; ○ the user decides. The user: gravity-draped hair is the main case, and Helen's hair in this pose is
  draped, not floating (t183's "underwater" was 124's wrong reading): so a gravity-draped back sheet still missed by
  p50 21-37 mm; it has to widen (14 -> 70 cm) and bend back along her (15-57 deg), in two rows. The user: the sheet's bend is
  set by hand, no body input and no automatic fit to the body: by dragging points on the sheet (3-4 along its length
  to bend it back / in; the two bottom corners spread the fan). The user: test again on Helen -> 124 t184 (cap profile, hand-bent
  fanned sheets, two rows; before / after vs t183). t184 (`t184_helen_shell_v2.md`): back p50 / p95 21.5 / 45.3 ->
  5.3 / 13.8 mm, card points within 5 / 10 / 20 mm 33 / 53 / 75 % (was 21 / 37 / 60); the bend does it (corners alone
  worse); handles within +-2 cm keep p95 19 mm; 24 gestures. Missing: sheets read centre / sides, not inner / outer, and
  a way to pick one where they meet; big side flicks (07/17, 08/16, ~5 cm) as lock settings; the base locks' ends lift
  4-7 cm at the nape (cap -> sheet step); bend only along the normal (3D handles); back roots 12-26 mm inside the head.
  Trạng thái: ✅ t184. The user: 124 writes the spec (`docs/plans/grooming_hair_shell_draw.md`, v0.3.x) and
  mockups (t185), with options for the open points. The user picked with 124: mockup A (Shells list above the lock
  tree), pick a shell in the list or J over it, no cap-sheet join at the nape, bend handles normal / Shift = 3D, Bend
  "outward" + preset Flick out, + / - with mm (no layer numbers), picked shell 20 % + outline / others 8 %, locks
  follow a shell edit (Detach to keep). Spec 5eef79a on `claude/t181-draw-review`, waves D1-D7.
  Trạng thái: ✅ D0 spec; spec PR #121 merged 574ee64 (the user); ◐ D1 Shell model -> 124: PR #122 (schema 16 `shells` / `Lock.shell`,
  pure-numpy `shells.py`; t184 reproduced from stored shells within 0.32 mm p95; pytest 1620; sheet coords 28 ms vs the
  2 ms target, once per stroke). Trạng thái: ✅ PR #122 merged b6ca0ce (the user). The spec's own D1 row on main
  still reads "◐ 124": it goes to "✅ b6ca0ce" with the next PR that touches the spec (D2).
  124 went on to D2 (Make a cap) without the lead or the user asking: PR #123 (`grooming_shells.py` writes, one undo
  step each; `cap_tool.CapSession`; Cap tool as a mode of the node's viewer state; panel SHELLS above LOCKS, mockup A;
  pytest 1664; hython accept_shells t187 27/27, cap from clicks base p95 31.45 / bangs 10.02 mm vs t184 31.19 / 9.69;
  offscreen grabs + contrast pass). Not in the GUI. Trạng thái: ✅ PR #123 merged e55d163 (the user); test Houdini
  reopened on it (pid 20436), Detect + Measure 61, no error; the user tries the Cap tool. Spec D1 / D2 rows on main
  still read ○ / ◐: set them (✅ b6ca0ce, ✅ e55d163) with the next spec PR.
  The user: the scalp shows by itself while Draw lock or Cap is on (back to the artist's own state after); sent to
  124: PR #124 (`shells_panel.sync_tool_scalp`, `shell_tool_on(node)`, state to restore per node path; pytest 1674;
  not in the GUI). The spec's D1 / D2 rows set ✅ by the lead on the PR's branch (cc37038; 124's own edit of the column
  was refused, as the user's rule says). Trạng thái: ✅ PR #124 merged 3230700 (the user); test Houdini reopened on
  it (pid 8548), Detect + Measure 61, no error. Lead's Cap demo in it (the user's "chạy thử"): add_cap at t184's crown + enter_cap +
  4 key writes; panel SHELLS lists Cap 1 with crown / keys, the viewport draws crown dot, 4 rings, faint fill
  (`t175_user_check/report/cap_demo_head.png`). Seen: the viewport's hint box and footer still read "Edit points: pick
  locks" in Cap mode; a key write whose radius passes the next key's is refused (keys stay ordered).
  Then the user's "dùng chuột vẽ thử" (lead's `t175_user_check/py/cap_mouse_demo.py`: mouse events built in Houdini and
  sent to `grooming_cap_state.mouse`, the user's cursor never moved; grabs `report/cap_mouse_*.png`):
  ring 2 dragged up 60 px -> 18 to 42 mm (works); P + a stroke from the crown -> part of 15 points written (works,
  but not to be seen in the viewport under the cap's fill); Shift + drag ring 3 OUT 40 px -> 12 to 11.4 cm (moved IN:
  the distance is the scalp point under the cursor, while the ring is drawn on the lifted cap, so the ring jumps
  to the skin point and the drag does not follow the hand; at the head's silhouette, off the scalp, nothing moves).
  At 42 mm the cap reads as flat angular planes (a wedge), ring 2 kinked. Hint box still "Edit points".
  The user: 124 fixes these 4 (Shift-drag follows the hand, smooth cap, part visible, Cap hints), then D3 (sheet)
  and D4 (draw on a shell); target lock hair_bang_11 (id 31: 17.6 cm, drop 11.6, forward 4.5, 9/28/30/61 mm off the
  scalp). Sent 2026-12-12. Trạng thái: ◐ 124 (fixes, D3, D4). The spec's D3 / D4 rows get "◐ 124" with its next PR.
  124: PR #125 the 4 Cap fixes (`ring_slope` / `ring_slide`: Shift-drag follows the hand, off the scalp too; normals
  blurred 1.5 cm + monotone cubic profile, 72 inside-out faces at 42 mm -> 0; part line 2 mm over the cap, accent,
  4 px; Cap hints). pytest 1682, accept_shells 34/34, cap fit base p95 30.24 mm / bangs 9.82. Not in the GUI.
  Trạng thái: ✅ PR #125 merged 51e640c (the user); test Houdini reopened on it (pid 48708, Detect + Measure 61).
  Lead's mouse demo again (cap remade at t184's keys): ring 2 up 60 px 18 -> 42 mm, a smooth dome; Shift + drag ring 3
  out at the silhouette 12 -> 12.7 cm (outward, off the scalp); part drawn in the accent over the cap; hint box
  "MONO Grooming Cap" with its keys (`report/cap_mouse_125.png`). All 4 confirmed. D3, D4: ◐ 124.
  The user (2026-12-12): the shell becomes a LOFT, not tied to the scalp (rings of free points lofted into a surface;
  a crown click still makes the first loft from the scalp; the scalp only guards and holds roots; cap and sheet one
  model) with an X-mirror toggle. D3 stopped (124 keeps any D3 branch unmerged). 124 does D4 first, shell-type
  agnostic (`grooming_shells.mesh()` + one layer function). Spec rewrite + 2-3 mockups: session 126
  (`126 · DCC · Sửa spec shell theo loft`, local_3203d220). Trạng thái: D3 ○ stopped; D4 ◐ 124; loft spec ◐ 126.
  124 had finished D3 before the stop reached it: PR #126 (two Helen back sheets from gestures, back p95 13.72 mm vs
  t184 13.77; corners relative on the view plane; sheet "out" level away from the head's axis, t184's outer bend
  sign flips; line snapped to the skin; accept 44/44, pytest 1693). Not merged (loft decision); passed to 126 as
  reference; the user: keep it open as reference (2026-12-12). Mirror on an uneven shell: 3 options sent to 126 as an
  open point (lead's pick: relative, + Make symmetric). Trạng thái: D3 ⏸ PR #126 open, held.
  124: D3 parked on `claude/grooming-shells-d3` 89dfc4b, PR #126 made a draft. D4 PR #127 (base main): shell-type
  agnostic (`shell_draw.layer_surface` / `layer_step` / `layer_text` the only layer code; a loft mesh brings its own),
  hits from the outside only, - / + with readout, past the edge in the tangent plane (dashed) and hop onto another
  shown shell, live ribbon 50 ms, Smooth / Handles in the Draw strip, root ramp, 2 mm scalp guard. accept_shells
  41/41, pytest 1691; cap strokes at layers 0.5 / 1 / 1.5 = 7.9 / 16.0 / 24.0 mm, 0 points under the scalp.
  hair_bang_11 from a front-view stroke: mean 1.1 cm off, max 3.6, tip 5.2 cm off (past the hairline it goes forward
  where the lock turns down: needs a loft section). Not in the GUI. Interface sent to 126. Trạng thái: D4 ◐ PR #127.
  126: loft spec PR #128 (5fa37c9, spec only): what carries over from D3 (relative view-plane / normal-slope drags,
  level "out" for open lofts, line snap, back p95 13.72 as reference, L3 asks <= 14.5); D4's interface kept (a LoftMesh
  brings layer_surface(layer_mm) / step_layer / layer_text; GUARD_MM 2 mm shared; layer in mm on every shell);
  hair_bang_11 needs a loft section at ring 4's front; mirror relative + Make symmetric as an action, never on enable,
  open point (i). Mockups M_a / M_b / M_c in t188_loft_shell/mock, sent to the user in 126. Waves L0-L3.
  Trạng thái: loft spec ◐ PR #128, waiting on the user's mockup pick and open points (a)-(i) in 126.
  PR #127 merged ede1d63 (the user); test Houdini reopened (pid 44072). Lead's draw try (`py/draw_shell_demo.py`:
  Cap 1 at t184's keys, layer 1, 3/4 view, a stroke tracing hair_bang_11's spine on screen through
  `grooming_shell_draw_state.mouse`): lock 62 "hair_back_21", 12 handles, 62.1 cm (target 17.6), up to 391 mm off the
  scalp, tip 34 cm to the side: past the cap's edge the tangent plane ran away (near parallel to the view rays). Root
  5 cm off; named back; hint says "from the skin". Sent to 124 (fix on a new PR, accept in 3/4 and front views).
  Trạng thái: D4 ✅ ede1d63, fix ◐ 124.
  124: PR #129. Past the edge = the view plane through the last point (tangent plane dropped; 16 views of hair_bang_11:
  3/4 max 8.2 -> 2.3 cm, front 3.6 -> 1.4); root = the first ray on the scalp (grazing: nearest within 1 cm), so the
  bang stroke is hair_bang_21 in hair_bang; HUD "Draw a lock on Cap 1" + Layer row. accept --only draw 9/9 (3/4 18.9
  cm vs 18.3 traced, max 2.2 cm off; front 15.9, 1.4), pytest 1694. Not in the GUI. Spec change sent to 126 (#128).
  Trạng thái: ✅ PR #129 merged e9c6025 (the user); test Houdini reopened (pid 15784, Detect + Measure 61).
  Lead's same draw try again (3/4 view, Cap 1 layer 1, hair_bang_11's spine traced): lock 62 "hair_bang_21" in
  hair_bang, 12 handles, 19.8 cm (target 17.6), drop 10.9 (11.6), forward 3.1 (4.5), mean 1.58 cm / max 3.02 cm off the
  target, tip 1.53 cm off, 0 to 53 mm off the scalp (was 62 cm, 391 mm). Grabs `report/draw_fix_129.png` (the lock is
  hard to see among the ribbons). The HUD line was not checked: the demo feeds D4's handler, not the state's mouse
  event that refreshes it.
  124 archived (the user, 2026-12-12). D3 stays on origin `claude/grooming-shells-d3` (draft PR #126, reference).
  The user's picks in 126: mockup A (cage), Mirror X relative, every recommendation for open points (a)-(i); recorded in
  PR #128 (7832b49). Lead set the spec's status cells on its branch (db886f2): D2 ✅ + fixes, D3 ⏸ #126, D4 ✅ ede1d63 +
  fix e9c6025, L0 ✅. PR #128 merged f87700a (the user); L1 (loft model, schema 17, migrate, LoftMesh +
  guard, D4 still lands) sent to 126. Trạng thái: L0 ✅ f87700a; L1 ◐ 126.
  The user: Quick shade gets a root-to-tip colour ramp (it had only root darkness / tip lightness), in a new session:
  127 (`127 · DCC · Thêm ramp màu cho Shading`, local_426417a9): mockups first, ramp per level (node / group / lock),
  it replaces Root darkness + Tip lightness (their values as the default keys, untouched grooms unchanged), view only.
  Trạng thái: shade ramp ◐ 127.
  107, 110, 111 archived (the user, 2026-12-12).
  126: L1 PR #130 (1e45bb7): loft kind, schema 17, migration (a sheet keeps a seed {line, bottom, bend} sampled 6x5;
  a D2 cap keeps {crown, keys} until L2), LoftMesh + guard. pytest 1686 + 16, accept_shells 6/6 steps: cap base p95
  28.14 (t184 31.19), bangs 8.03 (9.69), back 14.32, guard 2.0 mm; D4 on the migrated cap: hair_bang_11 max 2.19 cm
  (3/4) / 1.42 (front), 0 under the scalp. Found: older shell code converts mm as mm/1000*cm/100 (right only at 100
  cm a unit): fixed in #130 (566115c): one helper pair `shells.mm_per_unit` / `unit_per_mm` on every shell path, 4
  pytests at 1 cm a unit, 1690 pass, Helen's 52 accept checks unchanged to the digit. PR #130 merged ac686f7 (the
  user); L2 (Loft tool, mockup A cage) sent to 126. 127 sent 3 shade-ramp mockups (B recommended), waiting on the
  user's pick in 127. The user picked B; 127: PR #131 (64de8a5): preset chips (Natural, Ombré, Two-tone, Tips,
  Roots), a colour bar (click adds, drag moves, Del removes), a line per key (follows Hair color x n or its own
  colour), Smooth / Linear / Hard, Reset; one undo step an edit; lock > group > All locks, a ramp inherited whole;
  view only, no schema bump. pytest 1690 (16 new); hython: no ramp = byte-equal to main at preview and full hair
  (4.69 M points), ramps right within 1e-7, 0.03 -> 0.06 s at full hair; grabs 400 / 760 / 1100 at 1 / 1.5. Position
  along a strand = point index share (as before), not arc length. Not in the GUI.
  PR #131 merged 4c82722 (the user); test Houdini reopened on it (pid 3388), Detect + Measure 61, no error.
  Trạng thái: L1 ✅ ac686f7; L2 ◐ 126; shade ramp ✅ 4c82722 (not yet tried in the GUI).
  127 archived (the user, 2026-12-12).
  126: L2 Shell tool PR #132 (`claude/grooming-loft-l2`): every gesture one undo step in hython (crown click, normal
  drag, Shift drag, guard, Ctrl scale, add / remove ring and point, Del, part, Mirror X, Make symmetric, sheet line and
  length); D4 hair_bang_11 on the loft cap 2.19 / 1.42 cm max; grabs 400 / 760 / 1100 at 1 / 1.5; pytest 1705.
  Not built: Ctrl + drag down for a new sheet from a section (Ctrl + drag is the line scale). Not in the GUI.
  PR #132 merged c5ce77b (the user); test Houdini reopened (pid 38620), Detect + Measure 61, no error.
  Trạng thái: L2 ✅ c5ce77b; L3 (Helen from clicks) ○.
  The user tried the Shell tool (2026-12-12): "cap vẫn theo form đầu à? sao drag ko theo vị trí chuột". Picks:
  (1) a plain drag follows the cursor on the view plane through the pressed point (Shift + drag = out / in along the
  normals; the two swapped), (3) the quick cap starts as a smooth dome fitted to the scalp's bounds, not the offset
  scalp (the scalp only guards and holds roots). Sent to 126 before L3.
  126: PR #133: plain drag under the cursor (0.0 px off), Shift = along the normals, readout mm first; dome = ellipsoid
  fitted to the scalp, grown until 95 % of it is 15 mm under, 4 x 10 grid, 3.6-42.6 mm over Helen's scalp. Fit p95
  base / bangs: dome 34.40 / 10.17, lifted scalp 34.93 / 9.36, t184 31.19 / 9.69. pytest 1724 (one order-dependent
  panel test fails on main too), accept 68/68, D4 hair_bang_11 on the dome 1.69 cm max. PR #133 merged 1882510 (the
  user); test Houdini reopened (pid 39360), Detect + Measure 61. Trạng thái: ✅ 1882510; L3 ○.
- **2026-12-12, v0.4 resumes (the user: "làm v4 đi").** The v0.4 lead (`claude/grooming-v04-lead` d7edb71a, schema 10)
  is 327 commits behind main (schema 17) and holds ~10k lines main lacks: W1a, W2, W3, W4b, W5 logic, W7's frame.
  Step 1, session 128 (`local_45332f09-e7c3-48b4-b5cf-79832ab9978e`): a branch from origin/main with that work,
  v0.4's model additions as schema 18, HDA rebuilt, accept_v04 + the v0.3.x accepts, one PR to main. Then W4 export
  (091's branch) and the W5 shot network (094's) continue from main. Shells L3 waits.
  128: PR #134: one merge of the lead (d7edb71a) into main (1882510b), main wins on conflicts; schema 18 (number
  only, unset v0.4 fields not written). accept_v04 item 1 42/42 against main's build; untouched grooms outputs 0-2
  equal to main; rig nets on helen_edited bit for bit the lead's; accept_shells 67/67; shade ramp 11/11; Blender
  accept_hair_rig_import 103/103; pytest 2636 (12 skipped). Fixed: `clean_rig._number` shadowed by a later function.
  Not run: GUI, the lead's item 4, check5, two-process checks. Conflicts in section 6's "Port of the v0.4 lead onto
  main". The user: "Chạy nốt rồi merge". 128 re-ran the lead's sandbox checks on the port (3b1227ae): check4 (topology
  after 33 edit steps, two processes) equal to the lead, output 1 now equal across processes (the lead differed on
  12 steps); check5 (freezing across publishes) every field equal; W3 rig in two processes, hashes equal to the lead.
  PR #134 merged 5b01f1d. Next: W4 export (091's branch) and the W5 shot network (094's), from main.
  Trạng thái: v0.4 port ✅ 5b01f1d.
- **2026-12-12, dome rings (the user's screenshot: "các đường loft ko tròn, thẳng hàng mà vẫn bám theo khung à").**
  The dome is a smooth ellipsoid, but `dome_cap_sections` puts each ring's points where rays through the hairline
  feet meet it, so rings copy the hairline's wobble (test scene: 11-13 % out of plane, ring 3 radius 8.3-12.3 cm).
  The user's pick (1 of 3): each ring is a tilted plane fitted to its feet cutting the ellipsoid (a round ellipse,
  points evenly round it, mirror kept). Sent to 126.
  126: PR #136 (e761b69): `shells._dome_ring` (plane per ring, y-z normal with Mirror X, points by arc length). Helen:
  every ring flat (was 10-12 % out), ring 3 gaps 6.06-6.19 cm (were 4.05-8.27); fit p95 33.44 / 9.78 (dome before
  34.40 / 10.17, t184 31.19 / 9.69); D4 hair_bang_11 max 1.5 cm; pytest 1927; accept_shells 67 pass, 2 reports.
  Also: `guard_path` cuts a drag where it first goes under the guard. Reported, not fixed: the guard is scalp only,
  so a Shift push of the front ring slides past the hairline, maybe into the forehead (a head-mesh guard is a
  follow-up if the user wants). The last ring is no longer the hairline (nape point 19 mm past the scalp's edge).
  PR #136 merged 6098509 (the user); test Houdini reopened on it (pid 56532).
  Trạng thái: dome rings ✅ 6098509. Asked "có pen tool để vẽ lock chưa": not built; the spec has it (section 9, P3:
  Pen lock clicks handles one at a time, each on the shell), no task row yet.
  The user: "Giao 126 làm". 126: 2-3 mockups of the Pen first (the user picks in 126), then build on `shell_draw`
  (landing, root rule, guard, live ribbon), hython gestures, hair_bang_11 by 6-8 clicks on Cap 1 (under 3 cm), one PR.
  The user picked mockup A ("Chọn A"): Pen a mode of Draw (P or a Pen cell beside Stroke), click = handle (the
  first the root, D4's rule), drag a placed handle to move it, Backspace / Ctrl + click remove, Enter or double-click
  finishes, Esc cancels, right-click menu; the lock keeps exactly the clicked handles.
  126: PR #137 (bf5f9ca5), spec row D8: Pen a mode of Draw on a shell (P or the toolbar toggle); no right-click menu
  (the keys cover it); Mirror X twin in the same undo step "Pen lock". accept_shells --only pen 9/9; hair_bang_11 by
  6-8 clicks: front 1.29 / 0.54 cm max / mean (worst of 12 tries 1.97), 3/4 1.43 / 0.90, 0 under the scalp; --only
  draw passes; pytest 2690. No panel change, no GUI. The lead set D8's cell on the PR branch (370f79d3); PR #137
  merged 235adc3 (the user); test Houdini reopened (pid 58932), Detect + Measure 61. Trạng thái: Pen tool ✅ 235adc3.
  The user's GUI try: "P là mở parameter rồi" (P opens Houdini's floating parameter pane, the state never sees it);
  "click vào pen trên toolbar thì vẫn thấy draw như bt" (the Pen was on, `pk.STATE.pen` True, but no shell was
  picked: Cap 1 hidden, `VIEW.picked` None, so the plain scalp Draw ran, no hint); "cap hiện tại khá vô dụng".
  The user's call: the Pen works without a shell ("Có, không cần khung"): root on the scalp, each next handle on the
  view plane through the previous one (orbit for depth, as Blender's curve draw), the guard holds; a picked shell
  still takes the handles. Sent to 126 with the key fix, one PR.
  126: PR #138 (1180a8a5): Pen key O (P = Houdini's floating parameter pane; Enter / Backspace are Houdini's in the
  viewer too: O, Enter, Backspace go through the points state's key filter, Enter / Backspace only while a pen lock
  is in progress); Pen without a shell (root on the scalp, handles on the view plane through the previous one, guard
  holds, twin when `shells.scalp_symmetric`). --only pen 12/12; hair_bang_11 without a shell: 3/4-front-3/4 0.63 /
  0.44 cm, front-side 1.4 / 0.85, front + one 3/4 pass 3.42 / 2.41 (depth only partly fixed, reported); pytest 2697.
  Shell tool's P (part) likely hit by the same binding: sent to 126 as a new small PR. PR #138 merged 47008be (the
  user: "Merge + mở lại"); test Houdini reopened (pid 10304). Trạng thái: Pen fixes ✅ 47008be.
  126's Shell keys (26f6e077: while the Shell tool is on, the key filter takes P, Enter, Backspace and Del, which
  Houdini binds in the viewer, `points_keys.shell_viewport_key`; pytest 2700) landed on the merged #138 branch: sent
  back for a new PR from main: PR #139 (3aedf09b, from 47008be0), pytest 2700. PR #139 merged 95857c3 (the user);
  test Houdini reopened (pid 39208). Trạng thái: Shell keys ✅ 95857c3.
- **2026-12-12, L3 to 126 (the user: "Giao 126 làm L3").** t184's cap + back sheets as lofts from clicks / drags
  through the state's handlers: back p95 ≤ 14.5 mm, cap within t184 + 0.5 mm (the dome starts at 33.44 / 9.78 against
  31.19 / 9.69), hair_bang_11 0 % past the shell on a cap with its bang pulled; gesture counts per shell; the Pen's
  trace. 126 opened PR #140 (6eb47aec), pytest 2700, accept_shells pass (`--only l3`, sandbox t196_l3).
  Cap: 6 gestures (crown click from the top view, rings 4 and 3 Shift-dragged out 10 mm, the bang pulled 8 cm),
  base / bangs p95 29.81 / 7.66 (t184 31.19 / 9.69); hair_bang_11 0 % past, but 9.4 / 3.4 / 2.3 mm off at
  20 / 40 / 60 % of its length (section 15's ≤ 2 mm not met near the root). Back: 22 + 20 gestures, p95 13.79 mm
  (t184 13.8). Pen on the L3 cap: front 1.86 cm, 3/4 3.63 cm (over 3 cm). Gesture gaps, follow-up candidates: no
  Ctrl+drag for a new sheet, no row bend, a point behind its own sheet cannot be picked, a 5 mm Shift drag is under
  the 3 px drag start, the crown click needs the top view, the sheet's root row stays on the skin (1.9-3.1 cm off
  t184's nape line). PR #140 merged 896506e (the user; lead set the spec's L3 cell, 9076fdbc). Trạng thái: L3 ✅ 896506e.
- **2026-12-12, W5 PR #141 (130).** 094's network (9fddd32, 8323d9a) on main + `shot.frames_of` (a ring's normal is
  the tube's centre-line tangent). pytest 2715; item 1 rows equal to main, outputs 1 / 2 same hashes; item 14 within
  1.3e-5 cm. hair_bang_11 frame step 1.065 (fixed). Open for the user: sh025 hair_back_19 f31 root 0.160 cm by
  `xyzdist` on a face bent 0.9-1.2 cm (measure against the bound face, or triangulate the shot scalp); sh025 item 10
  hair_back_03 0.34 cm (S-ROOT's root zone); sh020 bang step 2.02, item 10 1.63 cm, 1 fold (P7 provisional); sh020
  back / base step 1.48 (as S-ROOT). Round trip v001 → Blender → anim USD → shot: 61 locks by `groom_id`, f1 equals
  rest within 6e-5 cm. PR #141 merged 15f63ce (the user); main pytest 2715; test Houdini reopened
  (pid 36164), Detect + Measure 61 locks. Still the user's: sh025 root measure, P7 bang zone, P8 sides.
  Trạng thái: W5 ✅ 15f63ce.
- **2026-12-13, root measure (the user: "Đo theo mặt đang bám").** Accept item 8 measures each root against the
  scalp face it is bound to, not `xyzdist`; shot code unchanged. To 130, new PR from main. 130 opened PR #142: the accept binds each root's face and place from
  the rest root as the shot does and measures there; the old reading stays as `roots_nearest_surface`. sh025 / sh020
  every kind 0.0 cm, hair_back_19 f31 passes (0.160 by nearest surface). Item 8 now catches only a root bound to the
  wrong face, not drift. pytest 2715. Frames ran ~30 s (machine busy: Steam, msiexec). PR #142 merged 24bead7 (the user). Trạng thái: item 8 ✅ 24bead7.
- **2026-12-13, Shells on hold (the user: "phần shells hold lại, tôi cảm thấy nó ko thực sự hữu dụng").** No more
  shell / loft work (L3's gesture gaps, the cap's root distance, the Pen on a shell) until the user brings it back.
  What is merged stays (Pen without a shell, Shell tool keys, L1-L3). Trạng thái: Shells ⏸ hold.
- **2026-12-13, 126 archived (the user).**
- **2026-12-13, 083, 094, 091, 082 archived (the user).** All on main: W1a #134, W1 Measured #89, W5 network #141,
  W4 #135 (its save-path fix already there), 082's branch in main (PR #84 closed).
- **2026-12-13, 130 archived (the user).** W5 on main (#141, #142). No child session left; open: P7, P8, W5b, W6, W8, W9.
- **2026-12-13, "làm tiếp" (the user).** Two waves with nothing left in their way go out in parallel: W5b step 1
  (finish the render-time deform spike, sandbox only) to 131; W6 sim fallback (P11 (a): Motion per lock, output 4
  guides out, input 5 simmed guides in) to 132. P7's bang zone and P8's side rule wait for the user.
  Trạng thái: W5b ◐ 131, W6 ◐ 132.
- **2026-12-13, lag audit (the user: "tôi muốn kiểm tra toàn bộ lỗi lag giựt ảnh hưởng trải nghiệm"; picked Opus at
  max effort and a GUI run on the secondary monitor).** Session 133 measures every artist action on Helen and the Goat
  against the 50 ms drag preview / 0.3 s result targets, names each cause, ranks fixes; no fixes until the user picks.
  Trạng thái: lag audit ◐ 133.
- **2026-12-13, W5b step 1 done (131, doc 8ce12a89 on `claude/grooming-w5b-spike`, no PR; sandbox t197_w5b).** Point
  Deform per lock on W2's rig mesh against W5's cache: Max Points 4 / 8 / 16 match alike; strand body p95 0.01-0.02 cm
  (sh025), 0.05-0.47 cm (sh020), but roots leave the scalp (item 8 fails 110 / 976 lock-frames on sh025, 160 / 976 on
  sh020, worst p95 3.4-3.9 cm; sh020 bangs up to 4.2 cm): Point Deform has no root-on-scalp or root zone; a scalp
  patch in the deformer made it worse. Blur and XPU work; CPU render 38 s vs 30 s, XPU 5.4 vs 6.2 s; memory +0.1-0.35
  GB; disk 103.5 MB once vs 41.4 MB / frame (sh025 1.9 GB, sh020 5.0 GB). 131 recommends not building steps 2-3; only if
  disk becomes the problem, W5's own deform as a render procedural (9-52 s / frame expand, S-SHOT). Waits for the user.
  131 checked: its runs' tree equals main 24bead7 but for the doc; item 8 measured by #142's bound-face rule.
  Trạng thái: W5b ⏹ stopped.
- **2026-12-13, W5b stopped, the cache stays (the user: "Dừng W5b, giữ cache").** Steps 2-3 are not built; the per-frame
  cache (W5's Cache shot) is the only shot path. The spike doc comes onto this lead branch from 8ce12a89.
- **2026-12-13, 131 archived (the user).**
- **2026-12-13, W6 PR #143 (132, 580a8b0e).** Lock Motion (Rig mesh | Houdini sim) in Properties › Settings › SHOT,
  one undo step; output 4 "Sim guides" (rest + follow of the sim locks), input 4 "Sim guides" read back. pytest 2729;
  accept_v04 i12 on sh025 7/7: unwired = main on outputs 1-3 over 46 frames, other locks byte-equal, hook pass-through
  ≤ 0.0091 cm, bent guide p95 0.0047 cm, tiny Vellum p95 0.0046 cm, roots 0.0 cm, frame cook median 0.76 s. Found:
  main's cold sh025 cook is not byte-stable (lock 40 two ways in 1 of 4 runs), so i12 grades lock by lock against 3 main
  runs. Grabs t198_w6/grabs/motion (400 / 760 px) shown to the user. PR #143 merged 041164f (the user); test Houdini
  reopened (pid 57872). Trạng thái: W6 ✅ 041164f.
- **2026-12-13, 132 archived (the user).** Left: 133 lag audit; P7, P8; W8, W9.
- **2026-12-13, 133 lag audit done (measure only, no code change).** Report
  `E:/01 Dev/sandbox/claude/grooming/tests/t199_lag/report.md`: 22 ranked rows, 58 proposals (P1-P61), 23 one-line
  changes (OL1-OL23), all re-checked by a second pass on a quiet machine. Headlines: release after an edit 0.45-0.9 s
  against 0.3 s, two thirds the panel rebuilding (P1-P4), then the cook floor of ~20 whole-groom nodes (P47, 42 ms
  Helen / 107-121 ms Goat) and per-lock whole-skin costs (P48, P61: Goat Clump 1.29 -> 0.47 s); drags cook every tick
  (group slider 150-560 ms, OL13); show all 0.17-0.44 s (P7); Overlap Win 1.3 s (P27); W5 frame step 0.57-0.63 s,
  bind 1.08 -> 0.11 s (P29); Measure all 8 s and first Measure 2.4-3.7 s without progress or Esc (OL21); publish
  5.5-11.6 s (OL17 + OL18 -3 to -4 s); open usable after 8-9 s (P57); shells last (on hold). Order of value: P1-P4,
  P47, OL17 + OL18, OL21, OL13, OL5, then P27 / P48 / P61 / P7, then P29 / P32 / P12 / P31.
  Trạng thái: ◐ 133 sửa đợt 1.
- **2026-12-13, lag fix batch 1 to 133 (the user's pick).** P1-P4 (panel rebuild) + the one-line changes (OL17 + OL18,
  OL21, OL13, OL5; other OLs only when results stay identical). Branch `claude/grooming-lag-fix-1` from origin/main
  041164f; groom output equal to main, before / after timings headless, pytest, accept --only. No PR until the user says.
  Trạng thái: ◐ 133.
- **2026-12-13, lag fix batch 1 pushed: 173ba7b7 on `claude/grooming-lag-fix-1` (133), no PR yet.** Output equal to
  main (Helen exact; Goat within main's own run-to-run spread). pytest 2810 passed (81 new); accept_v03_crumb and
  accept_w4_truth equal. Headless medians, Helen main -> fix: export_meshes 3571 -> 297 ms, Publish (no change) 6.4 ->
  2.1 s, release -> panel refresh 348 -> 133 ms, lock to lock 84 -> 26 ms, first field edit 308 -> 208 ms, tool echo
  537 -> 53 ms, _drag_strands 63 -> 0.9 ms, Measure again 1.66 -> 0.56 s; first Measure 793 -> 707 ms (OL21 small
  headless). P4 partial (paint only, no headless gain; needs a GUI check). P1 visible change: Settings count and
  "(N set here)" now update right after the first edit. Not done: OL14, OL6 (not identical), OL7-12 (shells), OL22.
  No GUI run (accept_t147_gui f1/f2 waits for the user), no HDA rebuild.
  Trạng thái: ◐ 173ba7b7, 133 kiểm GUI rồi mở PR.
- **2026-12-13, the user: GUI check, then PR (batch 1).** 133 runs accept_t147_gui f1/f2 and P4's paint in its own
  Houdini on the secondary monitor, then opens the PR; merge stays the user's.
- **2026-12-13, batch 1 GUI check passed, PR #144 (head 173ba7b7).** Goat, Houdini 22.0.466, Qt events only: f1 pass
  (clump edit with Properties and tree scrolled to the bottom, no jump, set_value 0.21 s); f2 pass as Qt mouse events
  (t147's script uses the real mouse, not run as written), clump 0.33 -> 0.548, slider kept. P4 live tree, 35 rows:
  hover 19 -> 3.2-4.5 ms (36 -> 2 rows painted), full repaint 18-19.5 -> 15.4-16.7 ms, lock-to-lock click unchanged
  (~110 ms; the tree rebuild is P4's remaining part). Not merged.
  Trạng thái: ✅ b9f2d7fa (#144).
- **2026-12-13, #144 merged b9f2d7fa (the user), test Houdini reopened on it (pid 47152, port 8101):** Detect +
  Measure 61 locks, no errors. Left from the audit: P4's tree rebuild, P47, P27 / P48 / P61 / P7, the W5 items
  (P29 / P32 / P12 / P31), OL14 / OL6 (not identical), OL22; shells on hold. Also left: P7, P8; W8, W9.
- **2026-12-13, lag fix batch 2 to 133 (the user's pick): P4's tree rebuild + P47 cook floor.** Branch
  `claude/grooming-lag-fix-2` from b9f2d7fa; output identical, headless before / after, pytest, accept --only, GUI check
  on the Goat (the user: "Send, with GUI"), then PR. Trạng thái: ◐ #145.
- **2026-12-13, batch 2 PR #145 (d246e3d, 133), not merged. HDA unchanged (main's .hdalc byte for byte).** Headless
  medians main -> fix: no-op write + cook Helen 45.0 -> 37.6 ms, Goat 80.1 -> 63.3; one-lock Clump Helen 89 -> 73, Goat
  116 -> 101; undo Helen 40 -> 34, Goat 75 -> 56. Tree rebuilds 1 -> 0 per step, show_tree 17-21 -> 4 ms (eye / hide).
  GUI on the Goat: f1 / f2 pass, tree rebuilds 8/13 -> 0/13, eye 197 -> 161-184 ms; density edit dominated by read_data
  deepcopy (~100 ms, both builds; batch 3 candidate). Output: identity to main up to S09, from S10 output 1 P differs by
  ~1e-14 as main does between runs. Stopped: PREVIEW Python sum and once-per-split region cook (need an HDA rebuild,
  which is not stable run to run even from main's build_hda.py). pytest reported 2092 passed against 2810 in batch 1:
  asked 133 for the full run. Full run on d246e3d: 2813 passed, 13 skipped, 0 failed (2092 was the `-k grooming` subset).
  Trạng thái: ✅ bb46218a (#145).
- **2026-12-13, #145 merged bb46218a (the user), test Houdini reopened on it (pid 54204, port 8101):** Detect + Measure
  61 locks, no errors. Lag left: read_data deepcopy (~100 ms an edit, batch 3 candidate), the PREVIEW sum and the
  once-per-split region cook (need a stable HDA rebuild), P27 / P48 / P61 / P7, the W5 items, OL14 / OL6 / OL22.
- **2026-12-13, hair stops short of its mesh (the user's report on hair_base_17).** Lead measured: hair spans ~0.67-0.81
  of the mesh width in the body (depth ~0.87); not the effects (clump / section +0.03 each), not density; grooming-check
  passes it (fill_w 1.15 reads p5-p95, width_profile 0.83-0.88 over the 0.80 limit). Started by the user as 134
  (local_eb332db3), branch from origin/main: find the stage, reach ~0.95 of the mesh width, add an edge check.
  Trạng thái: ◐ PR #148 chờ anh merge.
- **2026-12-13, edge fill PR #148 (134; rebased on bb46218a, 95ab6592 + d57621f7), not merged.** Both new fails cleared
  with no limit changed: Goat measured width_bulge 1.34 (fx_clump_edge leaves the root fan, eases in over 0.1, scales
  each strand radially), Helen measured lock_outside_worst 0.280 (Section ring scale and fx_clump_edge ease out over u
  0.7-0.85). hair_base_17 0.932 (main 0.812; slices 0.95 / 0.94 / 0.94). Edge reach lowest, main -> branch: Helen fresh
  0.746 -> 0.976 pass (53/53 >= 0.95), Helen measured 0.695 -> 0.807, Goat fresh 0.647 -> 0.738 (lock_fill_w_low now
  passes), Goat measured 0.490 -> 0.588; every check passing on main still passes; lock_fill_d_low on Goat measured
  (already failing) 0.481 -> 0.437. pytest 2814 / 13 skipped; accept_v03 --only fx,check: only main's 2 fails.
  #146 and #148 both rebuild `otls/mono_grooming.hdalc`: the second to merge needs a rebase and an HDA rebuild.
- **2026-12-13, 134 pushed af3db45b on `claude/grooming-lock-edge-fill` (base b9f2d7fa), no PR.** Three stages narrowed
  hair_base_17 (measured): root_spread alone 0.915, + Clump 0.858, + Section 0.907, all 0.812. Fix: the two outer strands
  of each root strip go to the edge (`EDGE_RANK_M`); new `fx_clump_edge` pulls clumped hair back to its pre-clump width
  (at most 1.5x, inside the section box); Section scales its rings so the outer one sits at 0.97 (`EDGE_RHO`). Result
  0.937 (slices 0.90-0.97, depth 0.863 -> 0.942); 0.965 broke two accept star checks, so backed off. New check
  `lock_edge_reach_low` (min 0.90, hair p1-p99 width over an even fill's): Helen fresh 0.746 -> 0.983 pass (53/53 >=
  0.95, `uncovered` now passes); Helen measured 0.695 -> 0.832 still fails, new fail lock_outside_worst 0.277 -> 0.305
  (limit 0.30); Goat fresh 0.647 -> 0.704 fails, no new fail; Goat measured 0.490 -> 0.604 fails, new fail width_bulge
  1.23 -> 1.43 (limit 1.4, hair_top_26 near the root); the measured scenes already failed 9-15 checks on main. pytest
  grooming 2090, accept_v03 --only fx,check: only the 2 fails main has.
- **2026-12-13, "As displayed" for Other locks while editing (the user: "test xem").** A fifth option beside Ghost /
  Outline / Nearby / Hidden: unpicked locks keep their own display while a lock is in focus; Ghost stays the default.
  To 135 (local_1b3e902d), branch `claude/grooming-others-as-displayed` from bb46218a; cost against Ghost measured
  headless; then the lead points the test Houdini at it for the user to try. Trạng thái: ◐ PR #146 chờ anh merge.
- **2026-12-13, As displayed pushed 8d655b68 (135), no PR.** Fifth option, appended (saved indices unchanged); the
  switch embeds nothing, hair_packed treats no lock as in focus; HDA rebuilt. pytest 2815 passed, accept_outline_keep
  passes. Headless: release / drag tick within noise of Ghost (Helen 103-135 vs 120-145 ms, Goat 177-191 vs 156-167);
  switching to it 4-8 ms against Ghost's first 390-919 ms. Not measured headless: the viewport draws every lock's hair
  (Helen 3.40 M points against 24 k with Ghost, Goat 574 k against 29 k) when the camera turns. Test Houdini reopened
  on 8d655b68 (pid 29500, port 8101): 61 locks, no errors.
- **2026-12-13, the user tried As displayed: keep it. PR #146 (8d655b68), not merged.**
- **2026-12-13, the user: the other locks should dim in As displayed.** Back to 135 on the same branch / PR #146: keep
  `_vex_ghost`'s tint and Alpha at the X-ray level for the locks out of focus (mesh, guide, hair), the edited lock clear;
  report the cost if the hair needs per-lock packing to dim. 135 (1b2043b8, doc only): the picked lock is already drawn
  unpacked and clear and the others stay packed at Alpha 0.15 (focus timings As displayed 6-23 ms, Ghost's first 430-543).
  But the user saw no dimming: the tint is skipped and 0.15 over a lock's strands reads opaque; sent back to make it
  visibly dim, proven by a grab. b1834be4: the others dim by colour towards grey by 1 - the X-ray level (hair, mesh,
  guide), alpha kept; OpenGL ROP grabs show them dimmed (neighbour saturation 51.5 -> 6.2 on Helen, Ghost 3.5), the
  picked lock clear; a picked lock behind opaque dimmed hair stays hidden (X-ray of edited locks shows it). pytest 2815,
  accept_outline_keep pass; timings equal to Ghost, first pick 13-20 ms against 235-364. Test Houdini reopened on
  b1834be4 (pid 37368) with Update regions after Measure. Trạng thái: ◐ PR #146, anh xem lại.
- **2026-12-13, 136 pushed 5148af92 (no PR): Measure marks the locks it measured for a local split in its own undo step.**
  Move 1 after Measure changes only the moved lock (Helen hair_base_10, Goat hair_top_07 on `goat_split4.hiplc`);
  regions after Measure equal a full Update regions (owners and hair). pytest 2816 (3 new), accept_shells --only
  loft,cap equal to main. Left: the "regions out of date ... Update regions" line still shows after a local update
  (main too). Trạng thái: ◐ PR #147 chờ anh merge.
- **2026-12-13, first root move changes every lock (the user's report in the test Houdini).** Lead's repro (hython,
  helen_fresh copy, sandbox `t204_first_move/`): Detect + Measure, then move hair_base_10's root 0.5 cm twice. Move 1:
  all 61 locks' hair changes, 44 lose 10-30 % of their points (hair_back_01 3564 -> 2484); move 2: only hair_base_10.
  The same on 041164f (before the lag fixes), b9f2d7fa and bb46218a: not from #144 / #145. With Update regions right
  after Measure, move 1 changes only hair_base_10. So Measure changes the split's inputs (root ovals, mesh distances)
  without updating the regions, and the first write re-splits every lock (`_changed_since` / `_split_inputs_changed`).
  The lead's test-Houdini reopen ran Detect + Measure without Update regions; from now on it runs split_regions after.
  The user: fix it. To 136 (local_cf718ef7), branch `claude/grooming-measure-regions` from bb46218a: Measure updates
  the regions of the locks it changes in the same undo step. Trạng thái: ◐ 136.
- **2026-12-12, W4 resumes (the user: "Giao W4 luôn").** Session 129 (`local_31a402d7-11ba-48b6-8719-e2992d14f438`)
  lands 091's W4 (`claude/grooming-v04-w4-export-361837`: 663c841c export, 0d4bf8f8 item 15, f9596e48) on main
  (5b01f1d+): rig USD + FBX + `rig_map.json` at Publish through StagedFiles; accept_w4_table / truth, item 15, the
  Blender import check on the new publish; one PR. W5's network follows after (same `build_hda.py` / adapter).
  Trạng thái: W4 ◐ 129.
  128 archived (the user, 2026-12-12).
  129: PR #135: 091's 663c841 + 0d4bf8f cherry-picked onto 5b01f1d (f9596e4 already on main), HDA rebuilt; Publish
  writes the rig only when a lock grows a chain or a record exists (`rig.publish_has_rig`). pytest 2670; accept_v04
  i5 / i6 / i15 12/13, the fail `i5_sides_of_helen` as 091's (P8 rule 17 l / 18 r / 26 x against the hand list
  27 / 25 / 9, 29 of 61 differ; P8 still open); i15 passes with input 1 never wired; Blender -b names exact, W4b
  import 103/103; helen_edited groom / mesh USDs byte-equal to main. Not run: GUI, item 1 on this build.
  PR #135 merged 53866ee (the user: "Merge + giao W5"). P8 (sides) is still the user's pick before the first real
  publish: the sides freeze with the bone names.
  Trạng thái: W4 ✅ 53866ee.
- **2026-12-12, W5 network to 130 (`local_…` in the sidebar, "130 · DCC · Làm W5 network shot").** 094's network is on
  `claude/fervent-tu-cb02f6` (9fddd323 network, 8323d9a6 WIP + its block in 5.5); 130 lands it on main (53866ee+),
  re-runs the shot accept on the s_anim scenes (sh025, sh020), explains the two frame-varying faults, fills the
  per-kind root-zone table, one PR. 094's four choices made without the lead go to the user with the report.
  Trạng thái: W5 ✅ 15f63ce (PR #141 below).
  Test Houdini reopened on main 9a48e8a (#115, #116, #118), Detect + Measure 61. The user: a right-click in the
  viewport crashed Houdini (Segmentation fault, crash.helen_fresh.DTA_PC_47612.hiplc; menu template hfs47612-12.tmp,
  submenus 3 deep). Suspect PR #116 (never run in the GUI). Sent to 125. The user: revert #116 -> PR #119 merged
  d3ecb70 (grooming pytest 1560 passed); 125 brings the menu back with the fix. 125 PR #120 (t186): Houdini
  22.0.466 hands the top-level onMenuPreOpen a stray `display_hair` entry (Display's last toggle); #116 wrote "value" on
  it, Houdini then skipped the 11 submenu callbacks and the next right-click segfaulted. Fix: each callback writes only
  its own menu's items (`pk.menu_own_items`); layout unchanged. pytest 1588 (guard red on #116); GUI (125's own Houdini,
  Goat scene, posted Qt events) 6 right-clicks in Select / Edit, no crash. Not checked: a real OS right-click, Helen.
  Trạng thái: ✅ PR #120 merged 186c428 (the user); test Houdini reopened on it (pid 45432), Detect + Measure 61, no
  error; the user does the real right-click on Helen. Session 125 archived (the user). 124's draft (t182, scalp-offset shell images) is reference only. 122 (stopped by the user mid-turn) waited on the user (tree click flashes: pane focus moving is the lead).
  Sessions 118, 119, 120 archived (the user; PRs #109, #110, #111, #113 merged).
- 2026-12-10 GUI interaction checks (t173, lead 105, the user's "tự test gui đi"): six real-input accept scripts
  on the check build 0791f4e and on the same build without round 4 (24da144 + main a63f5c9). Only one regression of
  round 4: t172 d1, the first double-click on a lock after Enter in Edit points arrives as two presses 0.45 s apart
  (the first press holds the main thread), so the lock is picked but Edit is not entered; 2/2 runs on the new build,
  passes on the old. Sent to 109. Fails on both builds (stale scripts or older bugs, not round 4): v02b 25/63
  (handles, R / Esc, tilt field: written for v0.2b), v03 s17 falloff, t147 f1 Properties jump, lb_hotkeys h1.
  t145 all pass. Results: sandbox `tests/t173_gui_round4/out/`.
  Correction (109's series, 4 runs a build): d1 fails at random on every build, 2/4 with 07108b2, 0/4 on 0791f4e,
  2/4 on the base without round 4, so it is not round 4's (the first comparison was one base run); the delay is not
  in the grooming Python code (notes in t169f_round4.md). Still a real flake for the artist.
  Trạng thái: ○ d1 flake, cause outside grooming code; ✅ 112 split the scripts (fa71eed, PR #97 merged 69916bb): API files (52 / 28
  checks, no mouse) and real-mouse files (11 / 7, ~2 min each). Real tool bugs found (also on the base, not round 4):
  Esc during a drag does not cancel it (b6b, b7i), focus_ids written twice (f1, ◐ 109 965b7f2), HUD handle mode
  one key behind (b6d), first Esc after a focus change dropped (p1, k5). Unconfirmed: b6a, b6c, b7g, v03 p05;
  v02b_api8 hung 6 min at b7e (tool or the new qt_input; cause unproven: main thread never came back in b7e_width_grip_drag, nothing recorded where; ✅ 112 PR #98 merged 7f1890c (6d5bccd, e63ba12) adds a hang guard: after 150 s a failed `<step>_hung` with the main thread's stack, hang_stack.txt, DONE, exit 4; api9 on main + #98: b7e passed, no hang (1 hang in 3 runs); but only 28 checks passed, ~2x slower, tool state gone (`st()` None) from k4 on, not seen before. 112 found: api9 ran on the t173 check build, not main (#95 / #96 not in it); machine load made qt_input's double-click two clicks (>500 ms), Edit never entered, extra Escs turned the tool off. Script fix e63ba12 on PR #98 (whole double-click at once, waits for Edit / each Esc); ✅ comparison with it, one run each: main (69916bb) 50 / 52 in 7 min 13 s, 0327eea 50 / 52 in 6 min 31 s, no hang, state kept. b6a / b7i fail only on 0327eea (fixed by #95). Main fails f1 (focus_ids 31→32 in 0.14 s during b7h, also seen before #95 in api6: intermittent, suspect lock operations writing picks twice; ✅ 112 PR #101 merged bbcf0ef (0ae8f37 + 752a53b k5's own Edit start): an undo's refresh is deferred to the next input; since #95 an Esc steps at once on the old picks, then the deferred refresh writes focus ("31"), the double-click writes "32". `_step_event` now reads pending picks first (`refresh(view=False)`) and writes the view once. pytest red on main, green; 1694 pass; Houdini --only: b7h, b7i, f1 3 / 3 runs, k5 pass) and m1 (tooltip at 0.365 s < 0.4 s, timing). No regression from #95). Notes: t173_v02b_script_fix.md.
  Fixes: f1 ✅ 109 0327eea (PR #96 merged 177086d, whole 109 branch: t169 speed, t166 shade) (state refresh after undo ran only at the next press; v02b API 51/52, pytest 1687);
  Esc during a drag, HUD one key behind, first Esc dropped ✅ 113 6eb5a38 (branch
  `claude/grooming-esc-hud-points-e8b7f3`, from main, PR #95 merged 1900ca8; cause: `_KeyFilter` handed Esc and T / R / E to
  hdefereval, which in a GUI Houdini runs only at the next input event; the filter now runs them at once.
  pytest 1652 + `test_grooming_points_esc_now.py` (6, red before); test merge with 109's 965b7f2 clean; API k5 /
  b7i_esc pass twice; real mouse 12 / 15: b6b, p1 pass, b6d 4 / 5 (row 4: UniKey Telex ate the E key, environment)).
  Still open: b6c red (also on 112's real1, not this fix); m4_double_click red ("double": null, passed on 112's
  real1; suite had 965b7f2): 109 read the logs, Houdini never sent the double-click event, not 965b7f2 (real-mouse
  rerun to confirm needs the user's OK); f1 flicker in b7h (focus_ids 31→32 within 5 ms after undo, with 965b7f2) is
  the bug 109's later 0327eea fixes (113 ran without it; merges clean); API h3 / h4 / b6a flaky (first toolbar change through bar_set not taken). Notes: t113_esc_hud_fix.md.


- **2026-12-10, design v13 and the states sheet.** v13 (`grooming_redesign_v13.png`) replaces v12 for 112: Skin stack
  sample without Influence; two marks per setting (solid bar set on this lock, hollow bar set on its group, tooltip
  names the group; the tab counts the lock's own); "Stack: <lock> › Skin"; overlap "Custom" when no preset matches;
  a 3 px light bar under picked tabs / segmented buttons (5.6-6.6:1); the Strength mask button's tooltip and painted
  state. To fix in v14: the LAYER head has no influence button (layers, plus, up, down, trash); a Fill layer is a mask
  of a density layer, so it reads "its layer is off" under one that is off. For the code: Density's tooltip "beyond the
  slider's range" when the value is past it; tooltips on "edited" and the own-settings dot. States sheet
  (`grooming_states_v01.png`) sent back: no tool row in the panel since W1 (tools run from the viewport toolbar and the
  Tools menu), the real Isolate and solo-publish sentences (the latter reworded), "armed" amber from the theme; its
  proposals (dim rows outside isolate, solo ring + "held by solo", "mixed" on several locks, "Include in hair" in the
  row menu, "editing") clash with no code. States v02 (`grooming_states_v02.png`) fixes those; for the code: the
  armed Publish fill is hard-coded #8a5a12 (`ui.py` ~416), give it a `theme_tokens.palette` line (WARN /
  hcs_ThemeAmber) and measure its text again; several publish warnings join with "; ". Not drawn yet: Paint, Draw
  lock / Measure, orphan page, new / check, cooking and node errors, shot deform / X-ray, narrow layout.
  v14 (`grooming_redesign_v14.png`) replaces v13 for 112: LAYER head layers / plus / up / down / trash, the last four
  dimmed with a lock picked; the Skin stack sample has an off density layer with its paint mask "its layer is off"
  and a second density layer with a Fill mask under it.
  States v03 (`grooming_states_v03.png`, the user: "Draw them first"): Paint (Layer | Result | Roots, "Painting
  <layer>"), Draw lock / Measure, missing locks (no eye, dimmed, Kept settings), new (#a78bfa) / check match after
  Detect, cooking and "can no longer be read" (today only on the result line; proposal: the panel body), shot anim,
  narrow layout (row tooltip joined with ", "). For the code: error text from `theme_tokens` "error"
  (hcs_ThemeRed), measured with contrast_check in Houdini.
  Trạng thái: ✅ v14 + states v02 + v03 (final; every design sheet for 112 done).

- **2026-12-10, lead review x3 (the user: "review kỹ 3 lần", both round 4 and design v12).** Round 4 (f56b5c0): no path
  grows hair from a stale split, keys cover `lock_arrays` and the mesh colour VEX; sent to 109: ~0.5 GB of caches
  outside the "Undo cache, GB" limit and not shown (frozen splits, fx rows, mesh colour, whole merges, made meshes), a
  failing catch-up that retries forever without its error, `_splice` blind to group membership. Design v12: sent back
  the Influence layer (gone in v0.4) in the sample Skin stack, the legend that knows only "this lock" and "tool
  default" (group-set values need their own mark), "Effects stack" on a Skin stack, a Custom state when the overlap
  sliders match no preset, the picked-tab bar not visible, the Strength mask button's tooltip and state.
  109 fixed all three in 08dc6fc (not pushed): Settings shows the side caches with their caps, a failed catch-up keeps
  its error on the status line and waits for the next write, `_splice` refuses geometry with groups; pytest 1669, meq.
  Trạng thái: ✅ 08dc6fc (109); ✅ design v14.

- **2026-12-10, panel design picked (the user, via the design session: "chọn A, làm cả hai đề xuất"; mockup v11,
  `E:/00 Project/.claude/mockups/grooming_redesign_v11.png`).** (1) A: no activation column, the eye column stays
  visibility; an excluded lock reads "excluded", muted name, "–" strands, Skin / Guide cells at ~0.35 opacity (still
  clickable). (4) A 2 px light bar under the picked tab / segmented button (Houdini's picked button is 1.19:1 against a
  plain one), its colour a `theme_tokens.palette` line from `checkedFg`. (5) Stack rows (layers, masks, effects) get a
  checkbox instead of an eye; Alt+click solos an effect as before; a "parent off" state; Automatic keeps its lock.
  Settings: shape rows, More (Root to skin, Latest join, Lock depth min, Root spread; Max reach where set), OVERLAP
  (Preset + Strength with mask / Edge / Stack), LOOK; Advanced tab gone. Lead's flags back: the eye's "include" click on
  an excluded lock needs a new home (row menu, a clickable "excluded", the Properties checkbox); Isolate's focus icon
  stays in the eye column; "(updating)" from round 4 is not WARN. v12 (`grooming_redesign_v12.png`) replaces v11:
  the "excluded" word is the include click (hover underline, tooltip "Click to include it again"; row menu Include
  and the Properties checkbox stay); stack checkboxes off / on / faint tick when the parent layer is off, on every
  stack row incl. effects. Still to draw: Isolate, Solo off, "(updating)", tool on, multi-select, group pages.
  Trạng thái: ✅ picked (v12); ✅ 114 phase 3, PR #105 merged e67b866 (the user: "Làm tiếp", 2026-12-11): sub-step 1 Settings tab ✅ 820aedd + c934dff on PR #105 (sections, own / group marks + legend, Reset per row, PICKED_BAR token, Advanced gone; pytest 1531, grabs 0 overflow, contrast 5 pairs 5.6-12:1, no GUI); sub-step 2 tree ✅ 0c6ee43 + c3db2c8 (no activation column, clickable "excluded", "⚠ empty", stack checkboxes, LAYER caption, Stack line; pytest 1533, contrast 3.4-9.6:1, no GUI; lead's notes open: hollow group mark, "check ..." cut, header); selection stays blue (the user, 2026-12-11: "Ok" to the lead's pick; amber put a dimmed name at 2.6:1); sub-step 3 ✅ up to e1f3f95 (action bar words / icons, Regions out of date, Last published / Publish vNNN, PUBLISH_ARMED + TEXT_ERROR tokens, editing, solo ring / held by solo, Include in hair, set on 1 of 3 + thumbless mixed slider, unreadable node takes the body, shot anim from 1000 px, Effects 4 of 5; pytest 1536, contrast 161 / 166 (5 known), no GUI). Cross-section / Viewport color dropdowns 7f35b41 (pytest 1537). GUI check (the user's OK in 114): accept root_area 22/22; live panel 13/13 at UI 1 and 1.5 (Qt events, PrintWindow); v03 API panel 12/13 (p12 F2 rename needs real keys, as before); fix 10eeffc stack checkbox 1.19:1 -> 3.4:1. Found: names cut in the side-by-side layout ("hair…k_01"; ✅ c0e3090: names first, status words left out whole, never cut; pytest 1540; live 15/15); in Houdini the selection is the theme's amber (#755400), the blue pick only shows outside Houdini; the user, 2026-12-11: "Theo Houdini" (amber in Houdini, blue the fallback outside); ✅ ca64ef0: text under 4.5:1 on the selected row drawn in TEXT_PRIMARY, test at #755400; pytest 1541; live recheck (the user's OK in 114) 15/15 at UI 1 and 1.5: names full (193 / 193 px, 293 / 293), dimmed name on amber 5.11:1. Lead's notes fixed e11545e (hollow group mark 8 px / 2 px outline, group rows "check", header present). Open: Strength mask button (later); top bar empty box (pre-existing).

- **2026-12-10, panel redesign mockup v07 reviewed (design session, at the user's ask).** Lead's notes sent back: the
  overlap rows stay per-lock settings (inherited like Density), not a summary pointing to All locks; the activation
  column goes, but exclusion is not drawn in the eye column (a lock can be hidden and excluded): "excluded" in the
  status column, dimmed name; selection and selected-tab looks follow Houdini's theme tokens (look B), text on the
  selection uses its highlight foreground; 0 strands says why; Advanced (Root spread, Max reach) could join "More".
  Answered: "reach it" counts effects whose scope reaches the lock, the tab lists the whole stack; the stack follows
  the picked Skin / Guide cell, not the selected lock. Trạng thái: ◐ design session merges into a final proposal;
  ? the user picks; ○ built in the rename round (112).

- **2026-12-10, 109 round 4 (the user: "làm đi").** Per-lock caches for lock_keys / fx_stack / assign_locks / mesh_color
  (keys take everything read minus a skip list, each with a test that fails on a read in no key; byte caps, not counts)
  and, in Mesh display, a release that writes and builds the lock's mesh and colour but defers the Territory split
  until a reader needs it (hair shown, outputs / publish read, Update regions, Color by Root area, idle); panel numbers
  from the split marked pending meanwhile. Targets: Mesh release ~0.1 s (today 0.22-0.28), hair edits minus ~75 ms.
  Done f56b5c0 (not pushed; note t169f_round4.md): Mesh release 208-322 -> 119-137 ms, drag tick 178-223 -> 100-128;
  the deferred split catches up in ~90 ms (root / width), 14 ms (mid). Hair display about where it was (bang_07 root
  664 -> 568, width 722 -> 658; bang_01 within noise): the split still runs at once there. eq / meq / keq / nb_eq
  30/30 / defer_eq equal to ea2f752 (eq's plain / loop differences are the base's own run-to-run noise); pytest
  1666. Panel while behind: counts in FAINT with a tooltip, "(updating)" in Properties. Not checked in the GUI.
  Trạng thái: ✅ f56b5c0 (109); ○ GUI check.

- **2026-12-10, panel design review (session "Tài liệu thiết kế UI", local_1bef8f62, at the user's request).** 7 findings
  on the panel (capture of b750b51, hair_back_02, Settings). Triage: into the rename round as mockups for the user:
  0-strand locks in WARN with reason, a unit on the count, one meaning for the dot (2); one word for excluded (3);
  Latest join / Lock depth min / Root to skin to Advanced and the source column only when set (4); "Today's" section
  label renamed (5; Exclusive is replaced by the decided preset row + sliders); the next version prefilled (6); filter
  keywords, the Skin line, "Automatic" explained (7). Needs the user: (1) amber selection and the activation icon on
  every row, which is the user's pick of the Scene Graph grammar (v0.3). "Hair color" goes to 107's Viewport color.
  Contrast addendum (screenshot pixels, to confirm with `contrast_check.py`): strand counts 3.69:1 (need 4.5);
  a dimmed name on the amber selection 2.59:1 (full-contrast text on the selection); the excluded icon's grey
  dot 1.6:1 (a glyph reaching 3:1 if (1)-after is picked). Mockup of (1): `E:/00 Project/.claude/mockups/
  grooming_activation_icon_before_after.png`. Trạng thái: ◐ 114 (phase 3); ? (1) the user.

- **2026-12-10, two bugs from the user's GUI check, to 111 (the user: "Cho kiểm luôn").** (1) Edit points drag
  preview: the 48 carried strands leave the carried outline on a big bend (hair_bang_01, a kinked S). (2) A double-click
  on a lock after Enter in the viewport ends the tool: its record says "the node is no longer selected" (x5), the node
  deselected after `STATS["double"]` (Select, hit 21). Both on main. 111 (`9c95107`, not pushed): (1) stale strands,
  not the carry: in Mesh display an edit grows no hair, so the cache's newest strands predate it; now only strands
  that fit the current outline are carried (`carry.fits`), else spine + outline alone. (2) Enter enters the state
  for the current node even unselected, and presses left to Houdini picked; now a double-click is always consumed,
  a press right after it is ignored, and the node is reselected unless another node is. pytest 1640; GUI script
  `accept_t172_dbl_gui.py` not run. In the user's check build (suite 24da144, scene `helen_live_check_r3`).
  Then the user's GUI check found the status line flickering and ~0.5 core used while Edit points sat idle: a loop
  (the toolbar's hidden Tip taper written back as a change event, which refreshed again, ~225 a second); fixed
  9c0ddd3, idle 0.53 -> 0.16 core. Pushed at the user's word, PR #92 against main (six t172 commits).
  Then PR #93 (t172d, a double-click on empty space in Edit leaves the lock), merged a63f5c9 by 111.
  Trạng thái: ✅ merged #92 (4c6abe2) + #93 (a63f5c9); ○ double-click GUI script not run.

- **2026-12-10, GUI check build: 108 + 107 + 109 (the user: "Merge, open GUI").** Sandbox `t170_user_check/suite`
  b750b51 (af13ec9 + 3093be9 + ea2f752, HDA rebuilt, not for push); the user's unsaved check edits kept as
  `work/helen_live_check_r2.hiplc`, which the new Houdini opens (MCP 8101, secondary screen). pytest 1669 passed; one
  failed: the auto-key listing test lacks 108's `owner_div` read in region_frame (covered by rk; add it when 108 and
  109 meet on main). Trạng thái: ◐ the user's GUI check.

- **2026-12-10, lead review of the caches; 109 fixed it (`ea2f752`, not pushed).** The automatic roots' key (1de6212)
  lacked `oval_ctx`: a Spread 0 Share lock kept old roots when an Exclusive neighbour changed (hair_base_13 beside
  hair_base_12, Exclusive off: 66 cached strands, none on a regrow). Pre-existing too: `oval_ctx` hashed owners
  only, not the Exclusive ovals' frames (B's root moved / widened: 66 vs 99, 99 vs 1,287 strands); it now hashes
  them. Neither shows on the user's scene as saved (its Spread 0 locks are all Exclusive). After: 30 neighbour cases
  equal to a regrow; the key test covers every input of the root steps. made_mesh's store drops gone nodes and keeps
  256 MB a node (it could reach ~3 GB), apart from "Undo cache, GB". pytest 1658, no GUI. Note `t169e_review.md`.
  Trạng thái: ✅ ea2f752 (109).

- **2026-12-10, 109 round 3 done (`0b99e15`, not pushed).** `made_mesh` is a Python SOP that runs the same VEX only on
  locks whose key changed (`grooming_adapter.cook_made_mesh`); output 2 equal at every step. Mesh display edits
  0.73-0.93 -> 0.22-0.28 s, drag ticks ~0.78 -> ~0.21 s. Hair display unchanged (twist / section ~0.24, mid ~0.46,
  width ~0.6 s). The cheaper root_pick (Lloyd in wrangles) was bit-equal but slower (mid 471 -> 600 ms) and dropped;
  left: Lloyd in numpy, or the oval layout cached per lock. Readers share the parsed groom (`grooming_store.view`).
  Noted: strands differ a little between two runs of the same build on a few locks, single-thread too (old as well).
  pytest 1658, accept mesh_display 3/3, no GUI. Note `t169d_round4.md`. Trạng thái: ✅ 0b99e15 (109); ○ GUI turn; ○ merge.

- **2026-12-10, 109 round 2 done (`claude/grooming-edit-speed-9a4a90` 1de6212, not pushed).** groom_data's records
  moved to `measured_data` with a cached store (`grooming_store`), a Territory guard (`keys_hold`), the automatic
  roots keyed on what they read, drag ticks reuse the first tick's roots. Hair display, dense Helen: twist / section
  0.66 -> 0.24 s, mid handle 0.67 -> 0.47, width 0.78 -> 0.63, drag tick 0.50 -> 0.23 s; byte-equal on 4 scenes,
  pytest 1657, accept territory / persist / scalp_only 56. Mesh display is not realtime: ~0.8-0.9 s an edit, 650 ms
  of it in `made_mesh` (`VEX_DRAWN_CARDS`, one detail wrangle rebuilding every lock). Left: made_mesh per lock,
  a cheaper root_pick (mid / width), the fixed nodes (assign_locks / fx_stack / lock_keys ~75 ms) for < 0.1 s ticks,
  and one GUI turn for the viewport draw. Note `t169c_round3.md`. Trạng thái: ✅ 1de6212 (109); ✅ 0b99e15 round 3 (see the 2026-12-10 entry above).

- **2026-12-09, overlap mockup B picked (the user, in 110).** A Preset row (Add | Blend | Split | Win) above the
  Strength / Edge / Stack sliders; mockups and note in sandbox `t171_overlap_mockup/`. Built in the rename round.
  108 closed with option C for hair_base_13's mid-lock joins: they happen only at the old Root spread -1 (0 at 1 cm on
  the whole user's scene); the round-tube gap test (far_w) and `t168_bang07/far_mesh_piece.patch` are in 108's
  hand-over note (a mesh-based gap doubled root / tip corners). Trạng thái: ✅ af13ec9 (108, final), main merged in, HDA rebuilt, PR #104 merged 46e248a (pytest 1706, accept territory 28/28); ✅ mockup B (110).

- **2026-12-09, build the overlap sliders in the rename round (the user: "Làm thanh trượt").** Strength / Edge / Stack
  replace Exclusive On/Off in the same session as the rename and the old-scene cleanup (after 108 / 109 land), so
  `territory_take` is renamed once. Mockups first (skill dcc-panel-design); default Stack 1 = today's Share. Exclusive
  On today = Stack 0 + a high Strength; 108's stacked rule (ca63f12) and the leak guard (af13ec9) are its base.
  2026-12-11, the user ("Đồng ý"): 114's rule (claim c = e / d; sharpness p from the largest 1 / (1 - Edge); share
  f_k = q_k / (q_k + sum (1 - Stack_k x Stack_j) q_j)), so Win next to Add shares by claim (~80 / 20); the root leak
  guard (take_keep / oval_take) applies to Stack 0 + Edge 1 locks (Split, Win); Strength mask later (slider only now).
  Built (114 2d02836 on PR #105): presets Add = Stack 1, Blend (1, 0, 0), Split (1, 1, 0), Win (4, 0, 0); the guard
  reads "Stack 0 and (Edge 1 or Strength > 1)" so it covers Win (Edge 0); an old Exclusive On becomes (4, 1, 0),
  "Custom"; schema 15; panel Preset row + sliders, "Custom" / "mixed", one undo step. Every lock Add = phase 1 byte for
  byte on the 4 sandbox scenes (one unreproduced difference on helen_density_hand under load). pytest 1522, accept
  root_area 22/22, contrast 4/4, no GUI. Trạng thái: ✅ 114 phase 2 (2d02836, PR #105 merged e67b866).

- **2026-12-09, 109 done (`claude/grooming-edit-speed-9a4a90` 0a022bc, not pushed).** Dense Helen (rail locks) edits
  0.95-1.31 -> 0.57-0.74 s (hython, median of 3): `lock_keys` stringified `rail_d` 3x per lock, `strand_smooth` looked
  up rails per point, `fx_section_rank` did discarded work on rail locks; Territory update writes nothing when the split
  is unchanged and stops rehashing masks / baked paint. Still over 0.7 s: root handle (whorl neighbours regrow), Measure
  0.96, Update regions 0.85, first edit 1.12. No separate Share fast path: edits already regrow only the edited lock.
  Byte-equal (plain, loop); on sample / dense the base build itself is not deterministic run to run (12-53 locks,
  ~1e-7), each new run matched a base run. pytest 1,656, accept territory 27/27 (+1 GUI-only). No GUI check.
  Also 2026-12-09: the user's check Houdini (sandbox t170, merge 108 af13ec9 + 107 3093be9 as c2bb7b7, local only);
  108 now fixes measured strands joining mid-lock when roots are off the card (hair_base_13, spread -1: 367 / 693).
  Trạng thái: ✅ 0a022bc (109); ◐ 108 late join.

- **2026-12-09, 108 done (`claude/grooming-bang07-roots`, not pushed).** 94f73c3 Measure fan (strands start at the
  placed root; user's scene: joins past 25 % 1,783 -> 104, root corners > 60 deg 8,182 -> 2,359; Helen over-60 134 ->
  132); ca63f12 stacked Exclusive (kept; under-half ovals 38 -> 1, bare oval skin 529 -> 4, bang_07 one root cap);
  23e1dbd Max reach hidden, a drawn lock copies Exclusive / Root spread; af13ec9 Exclusive keeps every root of its
  group's other locks out of its oval at any Root spread (`take_keep` before `root_spread`; 2,363 -> 0). Bake fix
  reverted (old-scene code goes in the rename). pytest 1,648, accept territory 28/28, no-Exclusive grooms byte-equal.
  No GUI check. Trạng thái: ✅ af13ec9 (108); rename waits for 109.

- **2026-12-09, whorls are tagged by hand, not detected (the user: "ko nên làm auto, có thể tag lọn nào là xoáy thì tốt
  hơn"; "Được, gộp đợt đổi tên").** `logic.whorls` (2+ other roots within `WHORL_RADIUS_CM` 1.5) goes. Select locks
  -> right-click **Make whorl** (named: Whorl 1, Crown...; several per groom), Add to / Remove from whorl, Delete
  whorl; centre = mean of its locks' roots on the skin (a handle later); the panel shows whorls as a set, Color by
  gets a whorl item; roots still on the sunflower within `WHORL_DISK_CM` 0.7 of the centre. An untagged lock is never
  a whorl. Goes into the rename session after 108 / 109. Trạng thái: ✅ 114 PR #105 (menu, Color by Whorl); ○ whorl set in the tree, centre handle.

- **2026-12-09, rename and drop old-scene code, after 108 / 109 land (the user: "Duyệt, làm sau 108/109"; the tool is
  not in production, old scenes need not open).** Names follow the panel: Territory / `territory_*` /
  `grooming_territory.py` -> root area / `root_area_*` / `grooming_root_area.py`; `territory_take` / Take ->
  `exclusive` (bool; becomes strength / edge / stack when the sliders are built); Share -> stack; `spread_cm` ->
  `root_spread_cm`; `REGION_RULE` / `region_*` (skin split) -> `ROOT_AREA_RULE` / `root_area_*`. Removed: Influence,
  Influence mode, the Influence layer, Max reach and the old split (`logic.region_owners`, `_shrink_given`,
  `_LAST_SPLIT`, mesh limit); old-scene bake (`territory_bake`, `territory_baked`, baked `owner_div`, Root spread -1);
  old schema migrations (one migration renames old keys). Sandbox test scenes (Helen v01 / edited, Goat,
  helen_density) are re-saved once with the new tool and become the new baselines. 108's bake() fix dropped.
  Trạng thái: ✅ 114 phase 1 PR #105 merged e67b866, 6c7a5b2 (pytest 1522 after removed tests, accept root_area 22/22, no GUI; baselines re-saved in `t174_rename_round/work`).

- **2026-12-09, overlap as sliders: direction kept, not built now (the user: "ok để vậy đi").** After the user's four
  modes (split / blend / win / add) left gaps, the lead proposed per-lock sliders instead of modes: Strength (claim,
  paintable as a mask), Edge (0 blend, 1 split by distance), Stack (0 share the overlap, 1 add); the four modes are
  points on them; default Stack 1 = today's Share. 108's Exclusive pile-up rule is on hold. Name of Exclusive: open.
  Then (the user): every lock Stacks by default, so editing one lock should not recompute others: a Share-only fast
  path sent to 109 (skip the Territory update / neighbour recook when no Exclusive lock, bake or whorl is involved).

- **2026-12-09, edit speed in the GUI (107, t168, 3093be9, hand-densified Helen; notes `t168_edit_speed.md`).** Lock
  edits take 1.5-2.2 s (t160: 0.2-0.7 s); live hair while dragging 0.6 fps; the carried preview 234 fps. Costs: the
  lock's regrow 0.6-0.86 s (2.7-4.7 s on the first edit after a load); the Territory local update in every write_data
  0.45-0.7 s, also for twist / section edits that move no root (`_owner_dists` -> `_measure` 0.32 s, `_mesh_near`
  0.12 s); lock_keys and region_mesh/attribvop1 0.17-0.37 s each on every edit; Measure 1.15 s; Shade on +0-0.6 s.
  Blocker found: `grooming_territory.bake()` adds `territory_baked` without checking it exists, so a scene with
  `territory_bake: true` and the attribute already there fails every edit: to 108 (same file). Speed work: the user's
  call. Trạng thái: ◐ 108 (bake bug); ◐ 109 speed (the user: "Mở session mới").

- **2026-12-09, root-area rules reviewed; cleanup to 108 (the user: "Giao 108 dọn luôn").** On main the Territory rule
  (REGION_RULE 4) reads only the root oval, Root spread, Exclusive (Take) and density paint; Influence and Influence
  mode (Compete / Overlap) are hidden and unused (old baked scenes only). Found: Max reach still shows under Advanced
  but nothing reads it (hide it); a new drawn lock copies the dead Influence / mode / Max reach from its neighbour
  instead of Exclusive and Root spread (fix); Exclusive's tooltip will be wrong after the pile-up rule (rewrite; name
  stays until the user picks, lead suggested "Keep root area"). Stacked locks get dense (by hand for now); old baked
  scenes divide density while new ones add (known). Trạng thái: ◐ 108.

- **2026-12-09, Exclusive = each lock keeps its whole oval (the user: "ko phải là exclusive là sẽ chồng hẳn lên nhau
  kể cả trùng gốc à").** 108 found bang_07's split: stacked fringe locks share one root prim and the d/e cut between
  Take locks gave its middle to small ovals rooted inside it (Helen: 2 locks in pieces, 20 lose their root prim, 38
  keep under half their oval). The user's rule replaces 108's V1a / V1b: no cut between Exclusive locks; overlapping
  Exclusive locks all grow in the overlap at full density, same root included; Share never grows in an Exclusive
  oval. To 108. Trạng thái: ◐ 108.

- **2026-12-09, hair_bang_07 root faults to 108 (the user: "Session mới").** The user's report: roots split under
  Exclusive when the width grows; a fan of hair from the scalp with Measure on, gone after Reset settings. 107's
  findings (note `t167_bang07_root_split_for_106.md`): stacked fringe neighbours own the middle of bang_07's root
  oval under Take (5 of 26 regions points its own). 108 proposes the Exclusive rule with numbers before building.
  107's quick shade (88f309d) and Viewport color schema 13 (3093be9) pushed, no PR yet. Trạng thái: ◐ 108.

- **2026-12-09, no release until v0.3 is complete (the user: "đợi hoàn thiện v03").** v0.1.52 is not tagged or
  published: main (46160f8) already holds #89, so v0.1.52's notes would miss most of what ships. The next release
  is one version with full notes (the #88 section plus #89's Measured / edge loops / rails / Territory / A5 panel and
  the v0.3 work still to come), prepared when v0.3 is done.

- **2026-12-09, #88 and #89 merged to main (the user: "Merge #88 và #89").** #88 (release v0.1.52, 15c6a7d), then
  #89 retargeted to main (v0.3.x Measured, edge loops, rails, Territory, A5 panel; 46160f8). Left: `release.ps1
  publish` for v0.1.52 at origin/main (the user's word); #89's changelog lacks the loops / rails notes (add before
  the next release); #84 (Detect fragments) conflicts with main, needs a rebase. 2026-12-11 lead: superseded by main's crumb rule 80ae003 (t139: a piece under CRUMB_CM 0.5 cm and under 10 % of the longest is no lock at all, and Detect drops locks made from crumbs before); #84 made such a piece an excluded lock at 0.3 cm. #84 closed (the user: "Đóng #84"). Archived 076, 083 goat, 088,
  100-103 (the user's yes).

- **2026-12-09, Goat out of the tests for now (the user: "tạm ko test trên goat nữa, lưới hair mesh ở đó ko chuẩn").**
  Its hair cards are not clean, so Goat top_12 / 34 and the Goat whole-groom criterion no longer hold the rails
  branch; Helen is the reference. Helen hand-densified (106, 20 locks, 106,639 -> 130,181 strands,
  `t165_loops/out/helen_density_hand.*`, notes 992b1fd) sent to 107. Trạng thái: ◐ 106 (wrap up for merge).

- **2026-12-09, quick shade build (107; the user's picks: layout C, ribbons for every lock while Shade is on,
  groom-wide look as HDA parms, a Principled hair material in the HDA with 5 roughness copies picked per strand, no
  baked highlight).** Schema numbers on the v0.3.x line (lead's call): 11 Measured, 12 rails (106), **13 an optional
  `viewport_color` on lock / group overrides (107, merged after 106)**; v0.4's rig record moves to **14**.
  Trạng thái: ◐ 107 (quick shade).

- **2026-12-09, sparse hair where a lock widens (107 found, 106 checked).** 15 Helen locks under 60 % of the median
  strands per area at u 0.5 (`t166_shading/NOTES.md`). Most is older than the rails (back_12 / 02, bang_01, base_09
  the same before): that is the planned Multiply "Fill" effect, left there. The rails made two worse (hair_back_20
  spreads 4.79 x its root area, was 2.17 x; mid density 37 % of round 1; back_04 61 %): the strand count reads the
  record's width x depth while rail hair fills the card's real outline. Lead sent that part to 106, then the user:
  "bh cứ tăng tạm bằng tay thôi": for now the artist raises density by hand, no automatic count change; 106 told to
  drop it. Trạng thái: ○ density on widening locks (by hand for now; Multiply Fill later).

- **2026-12-09, Shading becomes a quick shade (the user to 107 directly; sheets `t166_shading/out/sheet_quick_shade.png`,
  `sheet_gui_width.png`).** Not a Karma-matched melanin display: level 3 = one hair colour, darker roots, lighter tips,
  per-strand random, plus a Kajiya-Kay highlight from the camera (full Helen 0.40-0.49 s, so recomputed when the camera
  stops, not per frame). Lock colour becomes an overlay (~35 % opacity) over the shading, not a mode of its own.
  Strands drawn at their real width: detail `gl_shadeopencurves = 1` + `width` (packed bands still ignore width).
  The earlier mockups (A / B / C) are out of date. Karma Look test dropped for now (the user, same day). Quick
  shade mockups v2 (A Color tab per lock / B one look in the view bar / C B + a viewport colour per lock) on 107's
  page, the user picking in 107. Trạng thái: ◐ 107 (mockup pick).

- **2026-12-09, rails fill fixed (106, d3de372 on bbdeb2f, not pushed).** Strands sit across the width by the rails'
  width offset and between the chains by depth, rails picked once at mid-lock; back_08 filled to the card's outline,
  slanted end followed, a small notch / few fingers left at the vertex (`sheets_r8h/`). Helen 134 over 60 deg (= round
  1); Goat 35,226 (round 1 27,608), all from hair_top_12 (1,679 -> 8,455) and top_34 (13 -> 836); cause not found
  (bent strands turn 46-71 deg where they leave the root for the rails). Byte-equal, pytest 1636. Trạng thái: ◐ 106
  (Goat top_12 / 34: the user's pick).

- **2026-12-09, rails strands in the HDA, first build (106, bbdeb2f, schema 12, not pushed).** `Measured.rails` as
  offsets in the spine frame; a card whose rail strands would turn over 45 deg keeps no rails (round 1's path).
  Helen 216 over 60 deg (round 1 134), back_08 0 and reaches the end edge, back_11 no rails, bangs 0; Goat 31,514
  (round 1 27,608; top_12 1,679 -> 8,384, top_34 13 -> 930, neck_20 0 -> 433; neck_19 strays left). Byte-equal,
  pytest 1636. Lead's look (`sheets_r6/sheet_hair_back_08.png`): the strands lie on the card's shell, hollow inside,
  and split into fingers at the tip: sent back to 106 as a defect (fill the volume between the chains) with the Goat
  regressions. Trạng thái: ◐ 106 (rails fill + Goat).

- **2026-12-09, build Shading and Look test (the user: "Làm cả hai").** To 107 on
  `claude/grooming-hair-shading-spike-ad8718`, in order: (1) the Shading display, VEX point Cd calibrated to Karma Hair
  (note 62); (2) Look test, a Solaris stage + light presets rendered by husk XPU into the panel. Mockups first for the
  user's pick (A5 kit, dcc-panel-design). HDA regions: 107 the display colour, 106 the strand path. Trạng thái: ◐ 107.

- **2026-12-09, hair shading spike (107, sandbox `t166_shading/`, NOTES.md; no suite code).** Helen publish 4.19 M
  points, H22.0.466, RTX 4090. (1) VEX melanin -> Cd on the display: 0.017 s full, lights and shadows light the curves;
  needs a melanin lookup measured from Karma Hair. (2) A material on curves in the SOP viewport is not drawn (Cd only);
  in Solaris VK a standard / preview surface draws with a highlight, Karma Hair draws white; one GUI check left (steps
  in NOTES.md, the user's yes first). (3) Karma Hair CPU + XPU fine, MaterialX Chiang grey on XPU; 1280x1600 XPU 11 s
  at 64 spp, 32 s at 256; CPU 7.5-13.5 min. 107's recommendation: "Shading" display = (1) calibrated to Karma Hair,
  ~2 days; "Look test" = (3) a Solaris stage + light presets, husk XPU into the panel (~6 s preview), ~3-4 days.
  Trạng thái: ○ shading build (the user's pick).

- **2026-12-09, build strands on the rails into the HDA (the user: "Làm vào HDA").** To 106 on
  `claude/grooming-v03x-measure-loops-e752f6`. Schema (lead's call): the v0.3.x line takes 12 for the rail data, as it
  reaches main first; **v0.4's rig record moves from 12 to 13** (later 14, see above) when this lead takes main in. Also the Goat tube cards'
  inner strands ending inside the end face and neck_19's strays. Trạng thái: ◐ 106 (rails into HDA).

- **2026-12-09, strands on the rails: the try works, not built (106; sandbox `t165_loops/py/rails_try.py`, sheets
  `sheets_r5/`, `sheets_r5g/`; branch still 14e9248).** Offline on round 1's groom: each strand takes a place across
  the card once (a fractional rail index + depth at 0.55 of the lock) and runs on its two neighbouring rails to where
  they end. Strands over 60 deg: back_08 0, back_11 0, bang_05 / 04 / 07 0, Goat top_10 / 11 / neck_20 0, neck_19 24
  (round 1 6,907). Ends 0.004-0.10 cm (median) from the end edge; slanted ends come out as the mesh is. On the Goat's
  tube cards inner strands end inside the end face. Building it: rail data in the record as offsets in the spine frame
  (a schema bump: note v0.3.x is schema 11 and v0.4 already took 12), a rail path in `VEX_FIT` for Loop-measured
  locks, checks of root join / clump-at-tip / length / frizz with strands ending at different u, HDA rebuild, full
  runs. Whole-groom numbers and pytest not run. Trạng thái: ○ build rails strands (the user's pick).

- **2026-12-09, strands follow the card's rails (the user: "thử đi").** Instead of bending the spine at a slanted
  tip, a Loop-measured clean strip grows each strand between its neighbouring rails, so it ends where they end on the
  card's end edge; the spine + sections record stays for the handles and carries the strands when edited. Try on
  back_08 / 11, bang_05 / 04 / 07 and the Goat's worst first. To 106. Trạng thái: ◐ 106 (round 3, rails strands).

- **2026-12-09, rails tip round 2 (106, 14e9248, not pushed).** Past the last loop the spine runs through the card's
  plane cuts down to the last rail's end; each section is spanned by the rails still there. hair_back_08 matches the
  user's drawing (31 over 60 deg, ends 0.03-0.08 cm from the vertex, u 0.98 hair 2.24 / card 2.70). Worse:
  hair_back_11 842 over 60 (round 1: 0), a folded notch at its end, wider than the card (2.48 / 1.51); Helen whole
  2,390 (round 1: 134); Goat 87,367 (round 1: 27,608). bang_05 / 04 / 07 stay 0. pytest 1629 passed. Sheets
  `t165_loops/sheets_r3/`. Trạng thái: ◐ 106 (rails kept or round 1: the user's pick).

- **2026-12-09, a lock's shape comes from its lengthwise edges (the user, drawing on hair_back_08: "dựa theo các edge
  dọc lọn, thì đây mới là hình dáng của lọn"; `t165_loops/user_back_08_shape.png`).** The blunt back tips are not
  accepted. The card's end is a long slanted edge; each lengthwise rail ends on it at its own length, so the hair
  narrows along that edge to the point, never cut square at the last good loop. To 106 on its branch.
  Trạng thái: ◐ 106 (rails + slanted end).

- **2026-12-09, Measure by edge loops built (106, a432972 on `claude/grooming-v03x-measure-loops-e752f6` from
  ca15665, not pushed).** Clean strips: Helen 60 / 61, Goat 64 / 68; the rest fall back to Samples with the reason.
  Helen strands over 60 deg (last 30 %) 2,159 -> 134; bang_05 / 04 / 07 34 / 21 / 7 -> 0; Goat 257,912 -> 27,608.
  Byte-equal without Measure and for Sample records; pytest 1626 passed. Lead's look at the sheets
  (`t165_loops/sheets_helen/`): bang_05's hook gone; but hair_back_08 / back_11 end blunt 1-3.6 cm short of a card that
  is pointed (back_08 at u 0.98: hair 5.25 cm, card 2.87); 106 calls it a KNOWN trade-off, for the user. Not tested:
  GUI, accept_v03, Goat sheets. Trạng thái: ◐ 106 (back tips to pick).

- **2026-12-09, Measure by the card's edge loops (the user: "để 2 cách, mặc định đọc theo loop").** Measure gets two
  methods: Loop (default) takes each section from the card's own edge loops (the tip = the last loop / vertex), stations
  spaced evenly along the arc; Sample (today's: bands + 4,000 samples, sliced tip) stays, used where a card is not a
  clean loop strip and pickable. It answers the bang_05 / 04 / 07 hook (the slope cap did not). To session 106 on
  `claude/grooming-v03x-measured` from ca15665. Trạng thái: ◐ 106.

- **2026-12-09, slope cap tried, not committed (083).** A width / depth cap of 20 deg over the sliced span
  (`logic.slope_capped`, sandbox `t164_tip/capbase/slopecap_try.diff`): Helen's strands over 60 deg 2,159 -> 1,639,
  but bang_05 only 34 -> 24, bang_07 7 -> 7, and some locks get worse (back_11 426 -> 510, base_19 0 -> 138). bang_05's
  hook is a Z fold of the strands' last points (segments 0.48 / 0.21 / 0.75 cm, corners 95 / 78 deg) while the
  record's width is already smooth. Likely cause (not proven): the run-on stations past the spine's end are spaced
  unevenly (0.52, 0.52, then 0.20-0.38 cm) and the HDA reads the spine by point index but the outline by arc (the
  trap in CLAUDE.md "v0.3.x Measured"). Fix proposed: space the run-on stations evenly, or read the spine by arc
  there; it changes every run-on lock's measured tip, so it is the user's call. Trạng thái: ○ slope / tip fix (pick).

- **2026-12-09, X-ray modes built (083, ca15665 on `claude/grooming-v03x-measured`, not pushed).** Settings > Other
  locks while editing: Ghost (default, made mesh smooth in the lock's colour at 0.2, replaces Dim) / Outline / Nearby
  (wire of locks within 3 cm: 35 of 60 round hair_bang_01) / Hidden, plus "Edited locks in X-ray" (white wire over
  everything). Panel prefs, set with undo off, applies in Edit points. pytest grooming 1625 passed; hython cook per mode
  0.003-0.097 s; GUI grabs UI 1.0 `t164_tip/xray/modes/modes_sheet.png`. Accept suite not rerun. Trạng thái: ✅ ca15665
  (X-ray); ◐ 083 slope cap.

- **2026-12-09, slope cap picked (the user: "Làm slope cap").** 083's proposed cap for the hooks at the card's
  shoulder (hair_bang_05 / 04 / 07: 34, 21, 7 strands over 60 deg) goes to 083 on `claude/grooming-v03x-measured`,
  after the Ghost build (both touch `build_hda.py`). Trạng thái: ○ 083 (after Ghost).

- **2026-12-09, lead 105 takes over from 077** (branch `claude/grooming-lead-105-b5a255`, from 88055dc). 083 told to
  send its final report to 105. 076 is done: its last fixes (1ca7345, c53e5d2, 962eee8: tight panel at UI 1.5, s0 /
  p10b pass) are already in `claude/grooming-v03x-measured`; its "needs input" mark is only its closing box, nothing
  waits on it. Archive 076 only with the user's yes. Still on the user: slope cap pick; push + PR of
  `claude/grooming-v03x-measured` after PR #88.
- **2026-12-14, Motion Modelled mesh per lock built (t210, branch `claude/grooming-modelled-per-lock`; plan 5.6b).**
  Engine and the menu's third value done; the panel row's look waits for the user's pick of t210 `mockups/` (A third
  menu item / B + a line under the row, amber when the card is missing (recommended) / C three-way switch).
  pytest 2837 passed, 13 skipped. Accept item 16 (`accept_v04_modelled.py`, 5 frames each of sh025 / sh020 sandbox copies,
  main = f3e5e646 run twice per input; the 20 back locks on Modelled mesh, bangs and base on the rig mesh): roots 0
  lock-frames over 0.1 cm (worst 0.0000 cm); Modelled-mesh locks against v0.2b's piece deform of the same frame beyond
  the zone p95 0.0 cm (the same VEX on the same card points); 20 / 20 locks follow on every frame; rig-mesh locks, the
  all-rig-mesh run and the cards-only run with the back locks set all equal to main (0 cm). One sh020 run's lock 40
  differed by 0.0078 cm because its REST groom already differed (0.0018 cm, the cold cook's known variant, upstream of
  any shot node); a rerun matched main, and `compare` now lists such locks apart. Frame cook on sh025 with 20
  Modelled-mesh locks: 1.5-1.8 s on consecutive frames (all rig mesh 0.9 s); the first frame ~8 s (capture). Not
  tested: the display path (Shot deform on) and anything in the GUI; a packed USD holding tubes and cards with no
  lock on Modelled mesh still goes v0.2b for every lock (main's rule, follow-up); the Blender add-on's anim USD
  keeping the card meshes beside the rig mesh (follow-up check, no add-on change made).

- **2026-12-09, X-ray mode picked (the user: "Ok thay cho dim").** While editing, the other locks show by a switch
  Ghost (default) / Outline / Nearby / Hidden, plus an X-ray toggle for the edited lock. Ghost = smooth shaded, no
  wire, translucent, in each lock's own colour at 0.2 (it takes Dim's place, which kept lock colours; sheet
  `tests/t164_tip/xray/xray_modes_sheet.png` 08:21; grey 0.15 / 0.3 are the other tiles). 083 builds it after its
  s17 / s18 / p13 fixes. A viewer drawable draws no alpha (measured), so Ghost needs a display branch in the HDA
  (a SOP branch, ms) rather than the state's drawables. Fixes done first (3ab703e): the panel's key forwarding looped
  (~4,000 sends per key: p13's 22 min, s18's lost Esc), one tilt sign a lock per drag; accept_v03_gui UI 1.0 real
  input s1r5 35/35 in 9 min, pytest 1604 passed. Trạng thái: ◐ 083 (Ghost build).

- **2026-12-09, lead 077 hands over to a new lead (the user's ok; global skill `lead-coordination`).** 077 ran
  long (context summarised once). Where things stand:
  - Branch `claude/grooming-v03x-measured` (083, not pushed), head 17394c7 on 81fb794 (076's A5 rest merged: c19b633,
    81fb794): key leaks (412fc27, 627edc6), Scalp after Esc (bf2dae7), Measured tip (5bc545f), section guide (9f65fe7),
    node icons (31e9df8), menu A (fc0031a), panel keys to the tree (17394c7, `tests/test_grooming_panel_focus.py`).
    pytest grooming 1602 passed, 5 skipped. accept_v03_gui at UI 1.0, real input, run s1r3 (sandbox
    `t164_tip/a5rerun/gui_a5/s1r3`): s0, p01-p12, p10b, s14 (double-click pick), s15, s16 pass. Fail: s17 (falloff tilt
    turns neighbours the other way: per-handle view sign `_section_sign`), s18 (same sign; Esc mid Section-drag still
    writes). p13_save_reopen hung 30+ min, cause not found. UI 1.5 not rerun on this head.
  - 083's queue, in order: smooth Ghost tiles (`t164_tip/xray/xray_modes.py` SmoothGrey15 / SmoothGrey30 /
    SmoothColour20, with and without X-ray) as a sheet next to `xray_modes_sheet.png`; then Esc cancels a Section drag;
    one tilt sign per drag (the dragged handle's) for every moved handle; the p13 hang; tests, rerun s17 / s18 / p13.
    At 08:15 083 waited on a permission prompt the user answers in 083 itself.
  - Waiting for the user: X-ray mode (lead's pick: a switch Dim default / Outline / Nearby / Hidden + an X-ray toggle
    for the edited lock; Ghost smooth sheet pending); slope cap for hair_bang_05 / 04 / 07 (hooks at the card's
    shoulder: 34, 21, 7 strands over 60 deg).
  - Later, on the user's word: push `claude/grooming-v03x-measured` and a PR to main after PR #88; Multiply / Strand
    design wave; lock utility tools.
  - Sessions 077 started report to 077 (the app has no re-parenting): 083 and 076 were told to send their final
    reports to the new lead by SendMessage. New work goes to sessions the new lead starts. Not to archive without the
    user's yes: 076, 083, 100, 101, 102, 103, 104.
  Trạng thái: ◐ 083 (Ghost sheet, then s17 / s18 / p13); ○ X-ray pick; ○ slope cap pick; ○ push + PR.

- **2026-12-09, later: the rest of A5 to 076 (the user: "làm nốt A5").** Left from A5: pluto theme tokens,
  Properties / menu bar / view bar / action bar (still A4), strand count and grows-hair icon on lock rows, tight mode
  under 320 px. 076 on a new branch from `claude/grooming-v03x-measured`, mockups first for the user's pick, keeping
  off 083's state files. Also to 083 the same day: Scalp gone after Esc, T / I keys leaving the state, and mockups of
  the Edit points right-click menu (icons, grouped sections). Trạng thái: ◐ 076 (A5 rest), ◐ 083 (keys, menu).
  The user picked B (Folder tabs) of 076's three looks (sheets `tests/t128_a5_rest/sheet/sheet_a6_{default,polar}.png`;
  076 and the lead had recommended A). Node icons fixed by 083 (31e9df8: section `IconImage.png`, Brow and Lash too).
  083 since: key leaks T/R/E/Y/Q/I (412fc27; real OS keys not yet tried), Scalp / Source mesh back after a state
  change (bf2dae7), Measured tip sliced from the card (5bc545f: judged on hair_bang, the user's word: hair_back's cards
  really are blunt; Helen's strands over 60° 90 -> 2,159 to split by group; slope cap proposed, not built), section
  guide at picked handles (9f65fe7). Edit points menu: H22 draws no icons in a state menu; the user picked mockup A
  (grouped, no glyphs, `tests/t164_tip/menu/mockup_A_grouped.png`).

- **2026-12-09, later: Multiply effect and drawn Strand locks (the user's ok; design first, after 083's queue).**
  v0.3.x wave, not v0.4. Start: the user asked whether density could be made up automatically where a non-root
  handle widens a lock (strands thin out); a "Fill" effect alone was judged too small ("tách sợi như vậy mà chỉ
  fill thì phí"), then the user asked for flyaways and overlay strands too, from a reference drawing. So:
  - **Multiply**, a stack effect near the top (before Clump / Frizz / Kink), new strands made from each strand:
    Count (Auto = section area against the root's, the fill; or Fixed), a ramp along the lock for where the new
    strands appear, Spread with its own ramp along the lock, Length variation, scope and mask (paint) like the
    other effects. Presets: Fill (make up density where the lock widens), Thicken, Split ends, Flyaways (few,
    from the section's edge, spread out from the scalp growing to the tip, much shorter, a little kink; masked by
    area, e.g. crown, around the ears), Overlay (thin long strands lifted on top of the lock surface, drifting to
    one side so they cross into the next lock or the face, left out of Clump), Soft edge. New strands need stable
    ids; publish and shot deform treat them as any strand.
  - **Strand**, a drawn lock of 1-3 strands made with the same drawing tool, for the placed accents random
    strands cannot give (a strand across the eye, one curving over the ear).
  - Next: mockups of the effect panel and presets, tries on Helen and Goat for the user to pick; no build before.
    Trạng thái: ○ (after 083's queue).

- **2026-12-09, later: lock utility tools (the user: "note lại làm các tool utility, chưa cần").** Not now. Backlog,
  v0.3.x (making locks): Straighten (a lock's spine towards its root-to-tip line, keeping length, root, sections,
  tilt and the Measured record; an amount 0-1; on the picked locks; one undo step), and other one-click lock
  utilities found in use. Today it is done by dragging handles with Falloff.
- **2026-12-09, the user's test of 053988b (083, on `claude/grooming-v03x-measured`):** HUD KeyError 'locks' on Enter
  fixed (70e0809); Mesh display no longer cooks the hair branch and drags as light as Hair (7aa24c5). Queued in 083:
  double-click another lock switches the edit to it; Measure follows the card's own taper to its vertex (the tip was a
  forced pencil point); at each picked handle a true-size W x D section (measured outline when measured), width solid /
  depth dashed, turned by the real tilt, no numbers (the user's call: "tôi đâu cần quan tâm số"); then a mockup of how
  the other locks show while editing (outline / ghost / dim / nearby / hidden).

- **2026-12-08, v0.3.x / v0.4 split (the user).** v0.3.x = everything about drawing / making locks; v0.4 = sim,
  export, publish (section 1). So: Root area (103's `claude/territory-w4-check-63cd13`, v0.3.x-based) goes to main
  on the v0.3.x line, not through this lead; 103 was stopped from merging the lead into it. W1 Measured (083, built on
  v0.4's network and schema) has to be ported to the v0.3.x line without the rig record; 083 finishes the
  one-point tips first. This lead later takes main in.
  Then: tips to one point (083, 9dfc5a9: every strand ends on its lock's point, p90 < 0.05 cm on Helen's 61 locks);
  103 had already merged the lead (c3a756c), so the v0.3.x Root area is branch `claude/grooming-v03x-root-area` at
  b3f479e. The user: Measure only on the artist's click ("Chỉ khi bấm"), Detect never measures, scenes byte-equal.
  083 ports Measured onto `claude/grooming-v03x-measured` from that branch (schema 10 Territory, 11 Measured; v0.4 12).
  Port done and checked (611a75d: + 103's first-split b23f527 and first-draw 03ec81a fixes; pytest, accept 39/39,
  byte-equal without Measure, GUI pass). Speed against PR #88 (083, notes `speed_v03x_b9e3e8a_vs_pr88.md`): most edits
  faster (Goat handle 1.0 -> 0.5 s GUI), slower: Helen Update regions 0.54 -> 1.0 s (per-point Python writes), Exclusive
  3.9 s on Goat and Helen's root drag with overlap off (baked locks recompute the whole scalp); defect: a non-root
  handle turns the root frame and re-splits (Goat). The user wants 50 ms per action; agreed meaning ("1"): live preview
  under 50 ms while dragging (the split and full cook wait for release), full result under 0.3 s, plus the three fixes.
  083 builds it on the same branch. Parallel lock cooking is a later, separate job.

- **2026-12-08, Root area coverage left as it is (the user: "Để vậy đi").** 103's Helen pictures (sandbox
  `t154_territory_w4/gui6/`): on the new rule (every lock Root spread 0, no bake) Helen's ovals cover 12 % of the
  scalp, 22,930 strands against today's baked 99,929 (Root spread 1 cm: 78,353, 73 % bare). No coverage change: old
  scenes keep their bake, the rule stays. 103 fixes the edge pile-up found there (an oval past the scalp edge put
  roots in a line on the border, hair_bang_08: 15 coincident pairs) on its branch with a test. The user also said
  "Lọn vẫn chưa nhọn đầu": 097's fix (c525fcc) covers new drawn locks only; mesh locks still stop on a flat line
  (v0.3 note 19), whose fix the user chose as the lock's own measured sections (P6, v0.4 W1, on hold).
  Then the user picked that fix ("1"): W1 Measured resumes in 083 (lead merged in, measured sections to the
  mesh's tip, the 8 fails, t109's tip numbers on Helen); 083 says whether it lands in v0.3.x or v0.4, the user decides.
  103 fixed the pile-up (d7dc84c: whorl roots laid on a disc whose centre lay off the oval, not the scalp edge; 2,097
  near pairs -> 0; Exclusive leak 9 -> 0). Then the user said yes ("Ok làm đi") to two more: a Spread 0 lock's roots stay
  in its oval under Root pull > 0 (helen_v01 0.85: 1,008 outside, 11,205 near pairs), and a lock under an Exclusive
  one keeps roots on the part of its oval nobody takes (hair_base_07 under hair_base_10: 18 % free, 0 strands): to 103.
  Both built (103, b3f479e; pytest, accept territory 23/23, GUI on Helen edited and Goat): Territory W4 ✅ on
  `claude/territory-w4-check-63cd13`, not merged into the lead. 083 (0cc548f + docs 73b792a): measured locks end in a
  point (Helen edited rest, ends to the mesh's point 0.152 -> 0.032 mid widths, p90 0.364 -> 0.090); grooming-check
  still 8 fails (root zone; hair filling a thin curved card's section). 083 recommends W1 in v0.4; a v0.3.x port of the
  tip extension to unmeasured locks is possible without a data change (not built).

- **2026-12-07, S-ROOT on a clean anim done (t136 + t135 `out_clean/`):** branch
  `claude/grooming-v04-s-anim-root-5ec895`, block "S-ROOT on a clean anim" in section 4. Clean anim = W2's rig mesh
  turned per ring by the transfer tube's rotation since the rest frame, FK with rest lengths: no method kink, stretch
  or fold; the cards' rest bend and root lift gone. sh025: smallest passing zone **10 % / 10 %**. sh020: **none**;
  3 / 9 cm fails only frame-to-frame on four bang locks (32 pairs), every other zone fails the strand-max stretch, from
  the bangs' bending the anim carries. Clean anims for W5 / W7: sandbox `t136_clean_anim/out/<shot>/`
  (`rig_mesh.$F4.bgeo.sc`, `tube_anim.npz`). P7 back to the user (3 / 9 cm, or a zone per lock kind). No push.
- **2026-12-07, W4 item 15 publish step (091):** same branch, block "W4 export" (item 15). accept_v04 `--only i15`:
  mesh wired + drawn locks only publishes groom + rig and round-trips (all W4 limits); input 1 never wired fails at
  `rest_frame_hair` and writes nothing, so the row is FAIL until 083's `hair_wired` is in the lead: re-run then.
  083's own i15 rows are scene-side; mine is `i15_publish_groom_and_rig`.
- **2026-12-07, W4 export done (091):** branch `claude/grooming-v04-w4-export-361837` (one commit on 9edde0a), block
  "W4 export" in 5.4. Publish writes the rig USD, FBX and rig_map.json (with the point-order table) through StagedFiles,
  P2 refuses first. Items 5 / 6: 11 / 12 PASS; **item 5 sides FAIL** (P8's rule 26 x on Helen against 9 x by hand, 29
  of 61 differ): decide P8 before the first real publish. accept_v03 eq (`--eq-base det_base_ffeb23c`) 21 / 0 FAIL (sh020's publish now carries the rig, its USDs still equal); pytest 2266 / 13 skipped. No push.
- **2026-12-07, W3 network + UI done (088):** branch `claude/grooming-v04-w3-bones-2e7229`: 6b548be one record,
  682b20e hair rig network + `apps/houdini/grooming_rig.py`, e6a2764 docs, then the UI half (mockup A, the user's
  pick); block "W3 network + UI" in 5.3. pytest 2130 passed / 12 skipped; accept_v03 eq 21 / 0 FAIL. Not built: the
  HUD hover name. No push.
- **2026-12-07, S-ROOT re-run with a pinned tube root done (t135 `out_pin/`):** branch
  `claude/grooming-v04-s-anim-root-5ec895`, block "S-ROOT re-run (pinned tube root)" in section 4. The pin (rigid
  scalp-carried root, fade 6 rings; translation-only and fades 2 / 4 worse) moves sh025's ring up to 2.57 cm but leaves
  its kink (35.5 -> 35.6 deg) and changes nothing on sh020: **still no zone meets every limit on all runs**. Causes
  are in the transfer anims (sh020's 9 folds in the tube alone; sh025's tube bent 35 deg against the groom rest at
  every frame). P7 back to the user: judge on an anim without card faults (recommended), 10 % / 30 % as fallback.
  W2 / W5 need not build the pin. No suite code changed, no push.
- **2026-12-07, acceptance item 15 added (the user: "thêm vào acceptance đi"):** a groom with no hair mesh, drawn
  locks only, from a new node. W1 (083) owns `hair_wired` and builds the case; W4 (091) adds its publish; W7's
  `accept_v04.py` gets the item.
- **2026-12-07, W4 started (the user: "Start W4").** Session 091 (Opus) from the lead at 185b732: rig USD + FBX +
  rig_map.json through StagedFiles, P2 refusal, the point-order table, items 5 / 6, and Helen's hand-made side list
  against W3's 18 l / 18 r / 26 x before names freeze; sandbox `tests/t143_w4/`.
- **2026-12-07, W3 merged into the lead (the user: "gom W3 vào lead đi").** 088's 3fad5e6 (one RigRecord, KineFX
  network RIG_SKEL / RIG_SKIN / RIG_BONES_SHOW, UI mockup A). Left for later: the HUD joint name (`joint_near` ready),
  a GUI pass, P8's per-lock side override. To check at item 5: Helen gets 18 l / 18 r / 26 x, her bangs and base
  inside P8's 1 cm centre band; compare with the hand-made side list before W4 freezes names at the first publish.
- **2026-12-07, the user's try of 095's build (goat_try.hiplc), v0.3 asks:** (1) a click on a group row's cell
  expands its lock layers unasked; (2) the UI still flickers on an edit; (3) a new drawn lock should take its
  group's name (hair_top_NN, not drawn_NN): these three to 095. (4) Edits and parm changes still cook slowly, Mesh
  display no faster (is the skin too big?): session 096. (5) Locks have no pointed tip (the outline stays wide to
  the end): session 097, which proposes the fix before building it.
- **2026-12-08, one v0.3.x release via 095 (the user: "One release via 095").** 095 merges 096's
  `claude/grooming-cook-speed` (draw a lock 5.3 -> 1.85 s, edit after undo 7.2 -> 2.0 s, hython, byte-equal output)
  and 097's `claude/grooming-lock-tips` (new drawn locks taper 0, picks A + B), runs pytest and accept `--only` the
  touched steps, then prepares. Release only on the user's word in 095. Open: the first region edit after opening
  a scene is still 7-15 s; Region subdivisions 2 -> 1 is the user's / artists' call.
- **2026-12-08, influence / overlap review (the user: "phần influence, overlap hơi rối; chân tóc không bám theo
  shape nữa").** Session 098 (from `claude/grooming-v03x-goat-menus`) explains how a lock takes skin (Compete,
  Overlap, Max reach, mesh limit, influence layers, density split), proposes 2-3 simpler setups for the user to pick
  (no code before the pick), and traces roots leaving their lock's shape on the Goat. Open as a v0.3.x speed item:
  the Overlap step runs over the whole scalp on every region edit.
- **2026-12-08, influence direction (the user: "Ok" to two steps).** v0.3.x: option C in 098 (new drawn lock
  Compete + Influence 1 + its neighbour's Max reach, Max reach shown on the lock's row, clearer tooltip, "% roots
  outside the oval" line), released together with 099's scalp-only input (10c2d89). Later (v0.4): a Territory layer
  replaces the Influence layer: a per-skin-cell mask like density (white = this lock may grow, black = not, a
  neighbour may), with Influence (strength), spread cm (folds Max reach) and take / share (folds Overlap) as the
  layer's parms; the 3-meaning Influence slider and the below-1 give-up rule go. 098 makes 2-3 mockups first.
- **2026-12-08, render-time deform goes into v0.4 (the user: "Cho vào plan v4").** The lead's t156 spike (after the
  market survey, `docs/research/grooming_market_2026-12.md` on 104's branch): Point Deform captured per lock, run by
  Karma through Configure Guide Deform, matches today's shot cache (p95 0.05 cm) with no per-frame hair file. Wave
  W5b in section 6 (finish the spike, publish, loader); held with the rest of v0.4.
- **2026-12-08, Territory W2+W3 merged, W4 checked; two rule changes (the user: "Đồng ý 1 2").** W2 (4b4c586) +
  W3 (5ce6601) merged into `claude/territory-w4` (7b53cac, pytest 2149); W4 by 103 on `claude/territory-w4-check-63cd13`
  (2 fixes d96256a / 5fc46c6, accept --only territory 12/12, old scenes byte-equal). Decided: (1) a lock's roots are
  scattered inside its root oval, same strand count (17-27 % fell outside by up to 0.34 cm, the cell size);
  (2) Share adds: each lock keeps its full density in an overlap; Take beats Share, inside an oval overlap too
  (today Take never enters another lock's oval, so at Spread 0 it did nothing). 103 does both. Open: what a Territory
  layer does at Spread 0 (a lock reaches only its oval and always grows there, so painting changes nothing) and the
  group stroke speed (1.1 s Helen / 3.9 s Goat). Then the user dropped Territory layers ("Bỏ terr"): the oval decides
  where roots grow, density paint cuts, one per-lock overlap toggle decides who keeps an overlap; Spread goes to
  Advanced; the Color by view stays; old scenes keep the bake as hidden frozen data. Visible names (the user's pick of the lead's
  proposal): the toggle "Exclusive", "Root spread (cm)", view "Color by Root area"; internal names unchanged.
- **2026-12-08, Territory picked: mockup D (the user: "the best").** B's data model + C's painting: Spread (cm) and
  Take / Share are lock settings inheriting All locks -> group -> lock like Density; a Territory layer = mask +
  Strength under its lock or group row; view "Color by Territory" (each lock's skin and oval); paint follows the
  selection (a lock paints its own layer, made on first use; a group its group's). Design in
  `docs/plans/grooming_influence_review.md` section 5 (098's branch). v0.4 work, on hold with v0.4; no code yet.
  Option C (5781f6f, with 099's scalp-only input) ships as the next v0.3.x after PR #88.
- **2026-12-07, v0.4 on hold (the user: "v04 cứ hold đã, tập trung v03").** No new v0.4 work until the user
  resumes it. 094 (W5 network) and 091 (W4) commit what they have and stop; W1 round 4 (card 096) withdrawn, the
  next step is in 083's "Round 3" paragraph (section turn / centre clip on bang_16, bang_19, base_13; back_03 kink).
  Running v0.3 work: 093 (12 GUI fixes), then 095 (new menus, layout A).
- **2026-12-07, merge order (the user: "After W1 part 1", "Do them later").** W1 and W4 go into the lead together once
  083's grooming-check is clean (8 fails left): W1 first, HDA rebuilt, then W4 with 091's resolution
  (shared notes `w4_083_merge_i15.md`). 083's item 15 publish part is done (29751f4 + bafab54, pushed). 088's W3
  leftovers (HUD joint name, GUI pass, P8) wait until the v0.3 patches are out.
- **2026-12-07, v0.3 first (the user: "vậy ưu tiên v03, UI mới cũng v03.x").** v0.3 work goes before v0.4:
  bug fixes, speed and the new panel / menu items asked from the Goat (viewport Isolate / Hide / Frame / Include,
  lock Duplicate / Copy / Move to group, group Rename / Delete / Exclude, keep the old name on Give settings) ship
  as v0.3.x patches through main, not in v0.4. After each v0.3.x release the lead merges main into
  `claude/grooming-v04-lead`. v0.4 sessions keep running but yield the GUI lock and session slots to v0.3 work.
- **2026-12-07, P7 decided (the user's pick: "Zone per lock kind").** The root zone is set per lock kind: back and
  base locks 10 % of the strand blended over 10 % (they pass every limit on both clean anims); the bangs get their own
  zone, decided on the first real bang anim (sh020's bangs fail every zone on the transfer-made anim). Until then the
  bangs use 3 / 9 cm, the closest measured on sh020, and say so in the per-lock report. W5's network half carries a
  zone per lock kind (kind from the lock's group / side, as W3 reads it) instead of one 10 % / 30 % default.
- **2026-12-07, P7 after the pinned re-run (the user: "Judge on a clean anim").** P7's zone is judged on a test anim
  without the cards' faults (rest = the groom's rest, no rest-pose bend, no crumple); until then W5 uses 10 % / 30 %
  as its default (the only zone passing sh025). The pin is not built (roots already meet 0.0086 cm). 080 makes the
  clean anim from W2's rig mesh and re-grades the zones.
- **2026-12-07, W1 first round (083, f612d7b / 19d5143, not merged):** v0.3 scenes open byte for byte, input 1 can be
  unwired; the converted groom fails 12 grooming-check limits and recooks are over their limits; centreline p95
  converted vs unconverted median 0.78 cm (proposed limit 0.2 cm). Cause (083): the outline is polar radii about the
  spine point, so a curved card becomes its star-shaped envelope. Lead's call: a per-station centre offset in
  `Lock.measured` (rays from the card's centroid; schema step allowed), fewer stations for recook, then re-run; the
  centreline number goes to the user after that, no limit loosened.
- **2026-12-07, P7 re-picked after S-ROOT (the user: "Pin tube root, re-run").** The tube's root ring is pinned to
  the scalp (bound like a strand root, at rig-mesh build and in the shot: W2 / W5), the zone rotates by the tube frame,
  and S-ROOT runs again (080) to find the zone size that meets every limit on sh020, sh025 and the Blender anim.
  P7 (a)'s 1.5 / 1.5 cm stands only if that re-run passes it. W5's network half waits for it.
- **2026-12-07, Goat Detect findings on v0.3 (session "083 Goat groom", t137; origin/main 9f7252a, not v0.4 work):**
  scene `tests/t137_goat_groom/work/r1.hiplc`, `/obj/goat/mono_grooming_hairdriver`, pictures `t137_goat_groom/pics/`.
  (1) a mesh half sunk in the skin gets its root at the buried tip (hair_top_28: root_gap 2.63, strands crawl over the
  scalp); the root belongs where the mesh leaves the skin. (2) two leaves joined at a pinch become one lock from one
  tip (hair_neck_03, pinch 1.9 cm against 4-5 cm); Detect could split at an interior width minimum. (3) Compete +
  Influence 0 keeps its skin share among Overlap locks (forehead_01: 21.6 of 26.7 cm2 floating); only Max reach trims
  it: by design or not is the user's call. Not scheduled; workarounds: exclude + draw, two drawn locks, Max reach.
  (4) With Influence 0 on every lock, Overlap gives exactly the Compete groom (`work/v001_before_rules.hiplc` against
  `work/ctl_compete.hiplc`: same regions, 367,221 strands, same roots per 1 cm cell): either Influence 0 also turns
  off note 49's Overlap addition or the addition does not happen; one test with Influence 0 against 1 tells which.
  Crowded root cells under floating meshes (median 66 roots a cell where one lock roots, 311 where four or more) are
  the same in Compete, so not overlap doubling.
  (5) Speed: one lock's Width / Depth edit on the Goat (76 locks, 95k skin prims) takes ~6 s in the GUI, 10-15 s in
  hython, nearly all `update_regions` (the cook 0.2-0.3 s; density / clump 0.01 s). One local edit, 7.0 s: 
  `region_owners_local` 3.5 s (`_shrink_given` re-run for every lock under Influence 1), `_split_parts` 2.1 s rebuilt
  each edit, `_write_weights` 0.55 s (99k `setAttribValue`), `overlap_owners` 0.68 s, `region_candidates` 0.62 s.
  Repro `t137_goat_groom/scripts/time_edits.py`. Ideas: shrink only near the changed prims, cache the split parts,
  write weights from a string, no re-split when only the tip widened.
  (6) L inside Edit points ends the tool instead of starting Draw lock (GUI, Houdini 22.0.466, main 9f7252a, scene
  `t137_goat_groom/work/char_Goat_Little_grooming_v001.hiplc`): Houdini's Select comes back and the status reads "Edit
  points / Draw lock ended, the select tool was picked" (`grooming_points_state.py` ~3104); Tools › Draw lock works.
  Suspects: the state's `pk.TOOL_KEYS` binding (~2806) against the workspace L hotkey (`grooming_workspace.py` ~204) or
  Houdini's own. UX note: a drawn lock joins group "main" even when that group is hidden, so it draws no hair.
  More (same session): L works with no tool on and fails in both Edit points steps; B through the same `pk.TOOL_KEYS`
  works, so Houdini's own L in the viewer is the suspect (`points_keys.py` ~56 says L was checked free). (7) The radial
  menu (C) › Edit points does nothing (twice; panel Tools › Edit points and Enter work). (8) Ctrl+A in the Select step
  picks excluded mesh locks (52 picked, 3 drawn not excluded), and a click near a drawn lock picked an excluded one too:
  a bug unless excluded locks are meant to be pickable for Include. Once, Del in the Select step did nothing (not
  reproduced).
  Round 2 (same session and scene): (6) corrected: the viewport right-click item "Draw lock (L)" inside Edit points ends
  the tool the same way, so it is the state's own switch points -> draw (`tool_draw`), not Houdini taking L; radial (C)
  › Edit points and › Isolate selected locks do nothing either (radial › Draw lock from no tool works); likely one
  cause. (9) Panel tree: Del does nothing (1 or 2 drawn locks selected, focus in the tree); the trash button and the
  row menu's Delete drawn lock work, several locks in one undo step: the `QShortcut(Key_Delete, tree,
  WidgetShortcut)` (`ui.py` ~1800) never fires in Houdini. (10) Viewport Ctrl+A then Del in Edit points deleted 12
  drawn locks at once, forehead_01..08 among them (drawn but excluded, no hair): hidden replacement locks go unseen;
  no result line for a multi-delete (one delete says "Deleted X; its skin to Y"). Ctrl+Z restores all. (11) I over the
  viewport is Houdini's own (dives into the HDA's network); the KEYS list says "I Isolate the selection" without
  "panel only". (12) Once the panel showed "Isolated:" with an empty list, every lock hidden, without I (after Esc
  presses around Edit points / Draw lock; not reproduced). (13) drawn_02 (3.4 cm, 222 strands) drew nothing while
  selected, no strands, no tube, isolated too; its tube showed once another lock was selected (not dug into).
  (14) Missing locks: Delete only one at a time (row menu → `delete_orphan(one id)`); the Missing locks header menu
  has only "Give settings of X to"; panel Del (`SP.delete_selected`) skips orphans: no batch delete. (15) Menus: the
  viewport menu in the Select step lists every Edit-step item too; the viewport menu has no Isolate, Hide, Frame,
  Include / Exclude, Flip root, Reset shape; the lock-row menu has no Duplicate, Copy / Paste, Move to group; the
  group menu has no Rename, Delete, Exclude group. Worked: I / Esc in the panel, Alt+click an eye (solo and back), row
  Isolate, F in the panel, multi-delete from the menu and trash button, Ctrl+Z, radial › Draw lock.
  Lead: (6)(7)(8)(9)(10)(12)(13)(14) are bugs for card 093; (11) a KEYS-list wording fix there; (15) is feature asks
  for the user to pick (v0.4 panel work, not a v0.3 patch).
  Round 3, Paint / Erase (drawn_01 › New density layer D = 0 › New paint layer): (16) Esc out of Paint in the viewport
  left the scalp hidden (only strands, tool Houdini's View) with Display › X-ray ticked though X was never pressed;
  X-ray off did not bring the head back, Display › Scalp did. Expected: Esc restores the display from before Paint.
  (17) Entering Paint with Scalp shows: Layer drew a patchwork of white and dark faces on an all-black layer (legend
  "dark: not painted"), through the first stroke; after the first Ctrl+click erase it drew right (uninitialised
  colours or z-fighting). (18) Panel Del does nothing on a selected density layer either (same tree QShortcut as
  (9)); row menu Delete works. Worked: B starts Paint, LMB paints and the D = 0 layer removes strands under it, wheel
  radius (1 → 2.14 cm), Ctrl+click erase, F swaps Paint / Erase (HUD and bar follow), bar Eraser box, radial › Erase,
  right-click menu (Paint/Erase, Scalp shows, Radius, Grey 0.5), panel Scalp tabs Layer / Result / Roots, Fill white,
  Invert, Clear, Ctrl+Z / Ctrl+Shift+Z one step per stroke. Not tested: Ctrl+Shift+drag radius, Softness (the test
  tool cannot hold a modifier during a drag). Lead: (16)(17)(18) go into card 093.
  (19) Missing locks in batch, repro (hair mesh rewired to a 1-point Add SOP, Detect: Locks 11 drawn + Missing 68,
  "missing 68"): the Missing locks header shows only the groom info and its menu is 68 "Give settings of X to ›"
  submenus in two screen-high columns, no Delete all / Give all; with 5 missing selected the properties show only
  the first, Del does nothing, the trash is disabled (tooltip names layers and drawn locks only), the row menu's
  Delete missing lock and the properties' Delete remove one only (properties: the first, and the selection drops).
  68 locks take 68 deletes. Each delete is its own undo step and undo brought all 79 back with overrides
  (hair_neck_04 density 49.82, influence 0). Ask: every delete path acts on the selection (one undo step), Delete
  all missing on the header, one short header menu. Card 093 item 7 widened to this.
  (20) Give settings (missing → lock), repro: Transform SOPs before input 1 move hair_neck_04 and hair_top_03 by 1.5x
  their length, Detect: missing ids 5 / 31, new hair_neck_22 (127) / hair_top_41 (128). Works both ways (properties
  and row submenu), target goes ok, undo restores. Issues: (a) a target with its own settings loses them silently
  (`model.reassign_orphan`: `lk.overrides = dict(orphan.overrides)`; hair_top_03 → hair_neck_05 replaced {density
  34.71, influence 0, influence_mode 0} with {density 661.16, depth_mult 1.25}); (b) the drop-down and submenu list
  all 79 locks, excluded and drawn too, new ones first by name: hair_top_03 defaulted to hair_neck_22 (another group);
  wanted: new / unsure locks, nearest of the same group first, the rest under "Other locks…"; (c) the target keeps its
  new name (by design per the docstring); a "keep the old name" choice is a feature ask. Lead: (a)(b) into card 093,
  (c) for the user.
- **2026-12-07, S-ANIM and S-ROOT done (t134, t135):** branch `claude/grooming-v04-s-anim-root-5ec895`, blocks
  "S-ANIM result" and "S-ROOT result" in section 4. S-ANIM: transfer T-a meets its 0.1 cm (sh025 0 / 2,806, sh020
  1 / 7,381 lock-frames) but its tube kinks at the root on sh025; the Blender anim publishes 61 tubes x 192 points at
  every sample, `groom_id` arriving as `st`; built on a minimal chain rig (S-SKEL's not ready). S-ROOT: roots met by
  every zone (worst 0.0086 cm), but **no zone size meets all limits on both shots**; recommended for P7: pin the tube's
  root ring to the scalp, re-run S-ROOT, tube rotation. Test anims for W5 / W7 in sandbox `t134_s_anim/out/` and
  `t134_s_anim/blender/project/`. No suite code changed, no push.
- **2026-12-07, W4b Blender import done (089):** branch `claude/grooming-v04-w4b-blender-40ce80`, block "W4b Blender
  import" above section 7; `accept_hair_rig_import.py` 103 / 103, pytest 2132 / 12 skipped, sandbox `tests/t142_w4b/`.
  For the lead: the head link is a Child Of constraint, not a join (say if the user wants a join); the notes for
  `tools/fx/grooming/CLAUDE.md` were not written (that folder was out of bounds). Not pushed.
- **2026-12-07, W5 network on hold (t146):** branch `claude/fervent-tu-cb02f6`, block "W5 network" in 5.5 (built,
  numbers so far, next). pytest green, accept_v03 eq 0 FAIL. The shot runs need a re-run on the s_anim scenes. No push.
- **2026-12-07, W5 logic done (090):** branch `claude/grooming-v04-w5-logic-4f2d8f`: `tools/fx/grooming/shot.py` +
  `tests/test_grooming_shot.py`, block "W5 logic" at the end of 5.5 (API, two readings to confirm, the winding and
  table-hash musts for W4 / the network half, what is not tested), sandbox `tests/t141_w5/`. Root-on-scalp is
  provisional until 080's S-ROOT / S-ANIM. No push.
- **2026-12-07, W3 logic done (085):** `tools/fx/grooming/rig.py` + `tests/test_grooming_rig.py`, block "W3 logic" in
  section 5.3 (API, what W1a's `RigRecord` must hold, three readings to confirm, what is not tested). No push.
- **2026-12-07, W4b and W7 scaffold merged (the user: "gom W4b và W7 vào lead đi").** W4b 69779ec (089): Import
  MONO hair rig, per-point `groom_id` in the anim cache, `blender -b` 103 / 103; the head link stays a Child Of
  constraint, no join (the user: "Keep Child Of"); its note added to `tools/fx/grooming/CLAUDE.md` by the lead.
  W7 19b6b9e (086): `accept_v04.py` item 1 42 / 42 on 1c068e8 (outputs 1 / 2 and publish equal `det_base_ffeb23c`).
- **2026-12-07, W5 logic merged (the user: "gom W5 logic vào lead đi").** 090's b4ec13a (`shot.py`, 46 tests);
  its two readings confirmed. W5's network half waits for W3's `build_hda.py` region (088) and S-ROOT / S-ANIM (080).
- **2026-12-07, W3 UI: the user picked mockup A** (`tests/t141_w3/mockups/mockups.png`): bone icon toggle beside
  Isolate / X-ray (and Display > Bones); Publish with changed chains swaps the action bar for the strip (counts, warn
  lines, Show / Back / Publish vNNN). Sent to 088.
- **2026-12-07, next waves handed out (the user: "giao việc tiếp theo đi", "việc xong thì archive").** W3 logic
  (085, fae61ca) merged into the lead; pytest on the lead after W2 2038 passed / 12 skipped. Started from the lead:
  088 W3 network + UI (Opus), 089 W4b Blender import (Sonnet), 090 W5 pure match logic (Sonnet; S-ROOT / S-ANIM
  from 080 still to come). Archived as done: 078, 079, 081, 084, 085 (their branches are merged into the lead).
- **2026-12-07, W2 merged into the lead (077).** `claude/grooming-v04-w2-rigmesh` (baf0f1b, with W1a's 956bad0);
  the side order is confirmed and 5.2's wording fixed. W1 (083) goes on from W1a's contract in the lead.
- **2026-12-07, W2 rig mesh (session 084):** branch `claude/grooming-v04-w2-rigmesh` from the lead (W1a's 956bad0 merged),
  block "W2 rig mesh" above, sandbox `tests/t137_w2/`. Output 3 built, slots read from `RigRecord` (provisional before
  the first rig publish). Side order follows W1a's turn (block says why); for the lead to confirm. Not pushed.
- **2026-12-07, S-SHOT done (spike session t132):** branch `claude/grooming-v04-s-shot-3b3c0d`, result block under
  S-SHOT (section 4); sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t132_s_shot` (scripts, `data/*.json`,
  renders). P6 stays (a): (b) and (c) miss the match rule by two orders of magnitude and render 2.4-6.5 x slower.
  No suite code changed, no push.
- **2026-12-07, S-UV + S-ORDER (t130 / t131):** branch `claude/grooming-v04-s-uv-order-3a5d7c`, blocks under both
  spikes in section 4, sandbox `tests/t130_s_uv/` and `tests/t131_s_order/` (scripts, every case's outputs and
  `match.json`, `order_results.json`). `groom_id` 100 % on every path that carries it; `lock_id` lost through FBX and
  the anim cache. P5 (a)'s disk condition fails as written (+5.7 % on 48 frames); a per-point `groom_id` primvar gives
  +1.4 %: for the lead to bring to the user. W2 / W4 / W4b musts: `texturecoord` type on `groom_id`, Convert Units on,
  texturing map render-active on import. No code change, no push.
- **2026-12-07, W7 scaffold (086):** branch `claude/elastic-mestorf-29381e`, block "W7 scaffold" in section 7.
  `accept_v04.py` item 1 live, items 2-14 not_here; shot metrics in `qc_metrics.py`. Each wave adds its own step and
  removes its not_here rows. No push.
- **2026-12-07, S-SKEL done (t133):** branch `claude/grooming-v04-s-skel-b43b9a`, block "S-SKEL result" in section 4.
  P4 (a) and P15 (a) hold. For W3 / W4 / W4b: ROP FBX Character Output with Remove Scaling from Joint Transforms on;
  the UsdSkel from SOP Import UsdSkel Character must be fixed with pxr (purpose, visibility, bind / rest transforms);
  P15's sign rule is "first joint outward, later joints continuous"; the Blender import must set bone tails itself.
  Scripts to reuse: sandbox `t133_s_skel/` `skel_lib.py`, `h_export.py`, `usd_fix.py`, `b_import.py`, `compare.py`.
  No suite code changed, no push.
- **2026-12-07: A5 merged to main (the user: "Gộp A5 đi").** PR #83 (b7a94d3), branch `claude/grooming-a5-panel` =
  076's 9593861 + origin/main 9f7252a; pytest after the merge 2003 passed / 12 skipped. accept_v03 ran on the same
  files (every changed file was last written before the run started at 07:20; the commit came at 07:26). main merged
  into `claude/grooming-v04-lead`; W3's UI half and W1's panel parts build on A5 from here.
- **2026-12-07: A5 built (076, 9593861 on `claude/grooming-ui-redesign-061de8`, base 630486b), shown to the user.**
  pytest 2003 passed / 12 skipped; accept_v03 `--eq-base det_base_ffeb23c` 171 checks, 0 FAIL, 2 KNOWN (accept.json
  records commit 8159cd4, i.e. the run started before the A5 commit was made: to confirm on 9593861); contrast 116 / 121,
  5 known; GUI real input 19 / 19; grabs `t127_a5_build/grabs/{guide,skin,two}`. Merge to main waits for the user.
  Also: v0.3 patch for the Goat crumb lock (042, the user's ask) proposed as card 087, Hair Driver meshes only.
- **2026-12-07: early starts to speed up (the user: "đẩy nhanh tiến độ lên").** The app runs at most 5 sessions at
  once (4 spikes + 083), so three are proposed as cards for the user to start: 084 W2 rig mesh (merges W1a's contract
  when it lands), 085 W3 pure bone logic (`rig.py`, no network / UI), 086 W7 acceptance scaffold (`accept_v04.py`
  item 1 live, the rest "not_here"; shot metrics in `qc_metrics.py`). Next when a slot frees: W5's pure matching logic.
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
| P8 | Side of a lock (`.l` / `.r` / `.x`) | (a) By the root's x against the scalp's centre plane, centre band of 1 cm, frozen with the name; per-lock override in Properties. (b) Band 0.5 cm, no override. (c) From the lock's group name (left / right words). | (a); 2026-12-14: tip's x, band 6 cm (the user's "Tip 6 cm + A") |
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

**P5 after S-ORDER (the user, 2026-12-07: "Chọn phương án 1, groom_id theo điểm").** S-ORDER found Include UVs at
+5.7 % disk on 48 frames, over P5's 5 %. The user picked option 1: P5 (a) with a writer change. The add-on's anim
cache writes `groom_id` of a MONO rig mesh as ONE value per point (`primvars:groom_id`, texCoord2f, `vertex`
interpolation; u of side 0 written as 0, the seam's 1 dropped), under its own name and never as `st`, whatever map is
render-active (+1.41 % on 48 frames in S-ORDER, same results as (a) on every case). The fallback is the point-order
table with a topology hash per mesh ((b') in S-ORDER: 0 silent-wrong cases). Built in W4b (writer + import step),
read in W5.

The spikes started the same day, in four sessions grouped by shared inputs (S-UV with S-ORDER: one test rig mesh and
one Blender flow; S-ANIM with S-ROOT: S-ROOT runs on S-ANIM's transfer anim; S-SHOT; S-SKEL). Each writes its block
under section 4 on its own branch and a handoff line in section 10.
- **2026-12-13, Clump params (137, local_330ab374).** The user asked about Clump having one parm ("Yes, fix it"): the
  lock's Clump is the blend; the Clump effect holds levels / size / tightness / stray / crossover. Stray amount does
  nothing (hairclump's strayamount is gated on stray_rate, never shown, always 0); preserve_length and the level
  profile are stored but not in the panel (profile not wired to the HDA at all). 137 exposes them, wires profile if
  hairclump has a ramp for it, then opens a PR.
  Trạng thái: ✅ #149 925c79b4.
- **2026-12-13, merges (the user: "Merge all three").** #147 merged (e8d58462), #146 merged (69fe8c00). #148 conflicts
  with #146 (both rebuild the HDA): sent back to 134 to rebase onto 69fe8c00, rebuild the HDA, re-run pytest, accept
  and the edge-fill numbers; the lead merges it then and reopens the test Houdini on the new main.
  Trạng thái: ✅ #147 e8d58462, ✅ #146 69fe8c00; ◐ #148 134 rebase.
- **2026-12-13, Clump params PR #149 (137), not merged.** Stray share (Hair Clump Stray Rate) + Stray amount (greyed
  at share 0, default 1; the `if()` gate removed), Preserve length toggle, Clump Profile ramp per level (8 keys set
  per lock from data). Helen hair_back_05, strands > 0.3 cm off their clump centre: share 0 31, 0.5/0.3 41, 0.5/1
  111, 1/1 182. pytest 2822 / 13 skipped; accept fx,check only main's 2 fails. opts not run yet (sent back: add
  clump_stray_crossover to KNOWN_OPTS). Only the HDA binary conflicts with #148: #149 rebases after #148 lands.
- **2026-12-13, #149 opts.** accept_v03 --only opts on #149 and on main 69fe8c00: all 26 cases byte-identical between
  the two (lock and groom hashes), so #149 changes no opts case; nothing added to KNOWN_OPTS (the case sets rate and
  amount itself; only the panel lacked the share row). Both fail `i3_option_amount_half` and
  `option_cases_vs_eq_base`: the opts eq-base is stale (its clump_stray_crossover has 99,927 strands, main 18,378).
  Open: re-take the opts eq-base or trace the strand count change. Data t206_clump_params/out_accept_opts{,_main}.
- **2026-12-13, opts eq-base (138, local_3e09216d).** The user started the proposed card: bisect why opts cases
  dropped from 99,927 to 18,378 strands, re-take the eq-base or fix, then a PR.
  Trạng thái: ◐ 138 đang làm.
- **2026-12-13, opts eq-base PR #150 (138; 0c3d151b + b484978a, tests only), not merged.** The strand drop is
  intended: b23f5270 (#89, a fresh node gets its first split again: 95,465 -> 21,308) and 6c7a5b27 (#105, whorls
  tagged by hand: the 40 auto-detected whorl locks lose 2,930). New opts eq-base `tests/t119_w2b/det_base_69fe8c00`;
  `i3_option_amount_half` used a fixed 3040-strand count (now the lock's own, 667). opts 29 checks 0 FAIL; pytest
  2818. Open: `--only eq` against det_base_ffeb23c fails on old scenes (lock 20 moves 6.8 cm in helen_edited, t97_p1,
  t98_p1; lock 25 in t98_q1), untraced; eq must not be re-based on the new snapshot until traced.
- **2026-12-13, #148 grew (134, the user's asks in 134):** Clump off by default for new grooms and blue-noise strand
  placement in Section for measured locks (hair_base_17 gap CV 0.62-0.66 -> 0.16-0.19, edge reach 0.943), rebased on
  69fe8c00, HDA rebuilt, pytest 2820, not pushed. Measured scenes no new fail (Helen outside 0.247, Goat bulge 1.36).
  Two new fresh fails from Clump off: Helen hair_base_03 tip width 1.53 (limit 1.5; Clump on 1.42), Goat maxseg
  2.11 cm (limit 2). Waiting on the user's pick.
- **2026-12-13, #148 merged (a1e55dd6, head 11a9483c).** The user tried Clump off in 134 and chose on (11a9483c);
  blue noise for measured / drawn locks kept (bb690721, sunflower spiral, hair_base_17 gap CV 0.15-0.31). pytest 2819;
  accept fx,check only main's 2 fails; hair_base_17 0.943, Helen measured outside 0.247, Goat measured bulge 1.36.
  qc was compared with bb46218a, not 69fe8c00. 137 rebases #149 on a1e55dd6; 134 tries root ordering across the lock
  (the user's ask) on a new branch / PR. Test Houdini reopens after #149.
  Trạng thái: ✅ #148 a1e55dd6; ◐ #149 rebase (137); ◐ root ordering (134).
- **2026-12-13, #149 merged (925c79b4, head 2f94a4ef, rebased on a1e55dd6, HDA rebuilt).** pytest 2823; accept
  fx,check only main's 2 fails; Helen spot-check: strands off clump centre share 0 / 0.5 / 1 = 38 / 123 / 202, profile
  flat 0 / 0->1 / flat 1 = 41 / 158 / 227. Test Houdini reopened on 925c79b4 (pid 23440, port 8101), Detect + Measure +
  Update regions 8.5 s, no errors.
  Trạng thái: ✅ #149 925c79b4; ◐ root ordering (134); ○ #150 chờ anh.
- **2026-12-13, root ordering (134, branch claude/grooming-root-order, not committed).** Close-pair crossings near
  the root (0-0.3 of the lock): main 45 %, half blend 42 %, whole-lock order 19 %, but whole-lock order newly fails
  Helen fresh lock_fill_d_high 1.64 (limit 1.5) and Goat fresh lock_fill_w_low 0.709 (limit 0.8): strands joining
  one section crowd toward their roots' side. The user: "Keep fixing it": keep the whole-lock order and spread each
  section to full width; rebase on 925c79b4 before the PR.
  Trạng thái: ◐ 134 sửa xếp gốc.
- **2026-12-13, root ordering 04555bf7 (rebased on 925c79b4, pushed, no PR).** root_spread computes main's strip
  places, then hands them out over the whole lock in root order, each strip keeping its two edge strands. Crossings:
  Helen hair_base_03 45 -> 20 %, hair_back_17 43 -> 26 %, Goat hair_tail_06 42 -> 33 %. Earlier fails fixed (Helen
  fresh fill_d_high 1.28, Goat fresh fill_w_low 0.818, both = main). Helen measured fill_d_high 1.53 -> 1.46 (now pass),
  outside 0.247 -> 0.193. New borderline fails vs main 925c79b4: Helen fresh tip_end_wide 1.42 -> 1.504, Goat fresh
  tip_end_wide 1.47 -> 1.53 (limit 1.5), Goat measured width_mid_off 0.441 -> 0.454 (limit 0.45). pytest 2824; accept
  not run. Options: accept the 3, add a small tip gather (~1.5 h), or drop.
  The user: "Add tip gather" (134 already on it, measured scenes running).
  Trạng thái: ◐ 134 thêm gom ngọn cho xếp gốc.
- **2026-12-13, root order + tip gather 0fce483f (claude/grooming-root-order, on 925c79b4).** Tip gather: strand
  offsets ease to 0.85 from u 0.94 (TIP_GATHER / TIP_GATHER_FROM; 0.8 from 0.9 failed Helen uncovered and Goat
  tip_width_off). vs main 925c79b4: tip_end_wide Helen fresh 1.42 -> 1.34, Goat fresh 1.47 -> 1.35; Helen measured
  fill_d_high 1.53 -> 1.46 (fail -> pass), outside 0.247 -> 0.193; Goat measured width_mid_off 0.441 -> 0.454 (limit
  0.45, hair_top_12, also main's lowest_inside lock): the one new fail. pytest 2824; accept fx,check only main's 2.
  The user: "Open PR with it".
  Trạng thái: ✅ #151 fe09afe3.
- **2026-12-13, #150 merged (ad87845b; the user: "Merge #150").** It was based on 69fe8c00; main also has #148 and
  #149 since, so 138 re-runs opts on ad87845b against det_base_69fe8c00.
  Trạng thái: ✅ #150 ad87845b; ✅ opts lại trên main.
- **2026-12-13, root order PR #151 (134, head 0fce483f, base 925c79b4), not merged.** Mergeable; description holds
  the crossings, the four-scene table, the known Goat measured width_mid_off fail and the dropped variants.
- **2026-12-13, opts on main ad87845b (138).** Against det_base_69fe8c00 all 26 cases differ, all from #148's edge
  fill (base groom changes on all 61 locks; strand count 18,378 unchanged; every per-case rule passes); #149 changes
  none. Against a new sandbox snapshot `tests/t119_w2b/det_base_ad87845b`: 29 checks, 0 FAIL, 1 KNOWN (ramp_share).
  No code fix. Use det_base_ad87845b for `--only opts`; the comment in `accept_v03.py` naming det_base_69fe8c00 goes in
  the next grooming PR. Step eq against det_base_ffeb23c still fails on old scenes (lock 20 / 25), untraced: do not
  move eq to a new snapshot until it is.
- **2026-12-13, #151 merged (fe09afe3; the user: "Merge + reopen").** Test Houdini reopened on fe09afe3 (pid 74348,
  port 8101): Detect + Measure + Update regions 7.6 s, no errors. 139 (local_9344c343, started by the user) traces the
  eq failure on old scenes.
  Trạng thái: ✅ #151 fe09afe3; ◐ 139 tìm lỗi eq.
- **2026-12-13, eq on old scenes PR #152 (139), not merged.** Cause d15254a0 (t160 speed round, in #89): spine_edit
  takes the root frame from the root segment only (root_tan / root_axis), so an edited lock's root oval turns a little,
  splits again and strands land on other roots (lock 20 6.8 cm). Intended (tools/fx/grooming/CLAUDE.md "Speed round
  t160"); proof: with only that read off, helen_edited equals the ffeb23c reference on all 62 locks. #148 and #151
  change every lock on purpose, #149 none. New sandbox reference `tests/t119_w2b/det_base_fe09afe3` for eq and opts
  (det_base_ad87845b no longer matches after #151); accept --only eq,opts 49 checks 0 FAIL 1 KNOWN; pytest 2824.
  Left: `accept_v04.py` item 1 still names det_base_ffeb23c, probably stale the same way.
- **2026-12-14, #152 merged (f3e5e646; the user: "Merge #152").** Tests only, HDA unchanged: test Houdini stays on
  fe09afe3. eq / opts use `tests/t119_w2b/det_base_fe09afe3`. Still open: `accept_v04.py` item 1 reference.
  Trạng thái: ✅ #152 f3e5e646.
- **2026-12-14, archived 134, 137, 138, 139 (the user: "Archive all four").** Their PRs (#148, #149, #150, #151, #152)
  are all merged.
- **2026-12-14, P7 bang zone: Point Deform per lock on sh020 (the user: "thử point deform từng lọn trên sh020").** 140
  (local_6dc4b82b) makes the rig mesh follow the old card pieces with SideFX Point Deform (piece = lock) on sh020 and
  grades the root zones with S-ROOT's grader against T-a and the clean anim. Sandbox only.
  Trạng thái: P7 mái ◐ 140.
- **2026-12-14, P7 Point Deform spike done (140, d5428611 on `claude/grooming-pd-bang-sh020`, doc
  `docs/plans/grooming_pd_bang_spike.md`, no PR; sandbox t209_pd_bang_sh020).** SideFX Point Deform (piece = lock_id,
  Max Points 4 best) of W2's rig mesh on the sh020 cards grades within a few hundredths of T-a: roots and back locks pass
  every zone, base all but 10 % / 30 % and 3 / 9 cm (2 pairs each), bangs none. 3 / 9 cm stays closest: 57 frame-to-frame
  pairs (worst 4.14, hair_bang_20 f12), hair_bang_03 20 folds; clean anim 32 (2.02), T-a 54 (3.99). It carries the cards'
  crumple (hair_bang_20 134.9 deg f13), the bang swing (f46-120) and the cards' bend at frame 1, and does not keep tube
  length (0.18-1.46 x). P7 unchanged: bangs 3 / 9 cm provisional until a bang anim not made from the cards.
  Trạng thái: P7 mái ○ chờ anim mái thật; ✅ spike 140 d5428611.
- **2026-12-14, Lock Motion "Modelled mesh" per lock (the user: "làm lựa chọn mesh gốc từng lọn").** Helen's back hair
  renders strands blended with the modelled card mesh, so those locks must ride the card that renders. 141
  (local_a2329760) adds a third Lock Motion value: the lock follows its animated modelled piece (v0.2b piece deform)
  plus W5's root zone; other locks keep the rig mesh; the shot reads both meshes at once. Mockups go to the user before
  the UI is built. Trạng thái: Mesh gốc từng lọn ◐ 141.
- **2026-12-14, Modelled mesh per lock PR #153 (141), not merged.** Motion menu Rig mesh | Modelled mesh | Houdini sim;
  cards on input 2 beside the tubes (told apart by groom_id, matched to the rest hair mesh by gprim name), no add-on
  change; a Modelled-mesh lock follows its card (v0.2b) with W5's root zone per kind; a missing card -> rest on the skin,
  one info line. accept_v04 --only i16 on sh025 / sh020 (5 frames, 20 back locks): roots 0 over 0.1 cm, past the zone
  0.0 cm from v0.2b, rig-mesh locks / all-rig / cards-only equal to main (sh020 lock 40's known cold-cook jitter);
  pytest 2837. Frame 1.5-1.8 s with 20 modelled locks vs 0.9 s. Left: the panel row (mockup A / B / C, the user's pick;
  141 and the lead recommend B), viewport Shot deform path and GUI untested, Blender publish keeping the cards untested.
  Trạng thái: Mesh gốc từng lọn ◐ #153, chờ chọn mockup.
- **2026-12-14, #153 panel row: mockup B (the user: "Mockup B").** Motion menu + one line under it (what the pick does,
  amber when input 2 has no card), read from the last shot cook. 141 builds it on #153.
  Trạng thái: Mesh gốc từng lọn ◐ 141 làm UI B.
- **2026-12-14, #153 mockup B built (141, 5cfffb59).** The line under Motion reads the last shot cook: grey "Follows its
  card in input 2 (<gprim>); roots on the scalp, <kind> zone ..." / amber "Input 2 has no card for <lock>: it stays at
  rest on the skin", counts for several locks, a line for Houdini sim, none for Rig mesh. pytest 2845; hython sh025 f23
  both states; grabs t210_modelled_per_lock/grabs (400 / 760 / 1100, scale 1 / 1.5), contrast 7.55 / 10.13. GUI untested.
  Trạng thái: Mesh gốc từng lọn ◐ #153 chờ anh merge.
- **2026-12-14, #153 merged (dc081c61; the user: "Merge + reopen").** Test Houdini reopened on dc081c61 (pid 12404,
  port 8101): Detect + Measure + Update regions 7.5 s, no errors. Follow-ups from 141: viewport Shot deform path and the
  GUI untested; the Blender anim publish keeping the cards beside the tubes unchecked; a packed USD with both meshes and
  no Modelled-mesh lock still runs v0.2b for every lock (main's behaviour).
  Trạng thái: ✅ Mesh gốc từng lọn #153 dc081c61.
- **2026-12-14, archived 140 and 141 (the user: "Archive both").** 140's spike doc stays on `claude/grooming-pd-bang-sh020`
  (d5428611); 141's work is on main (#153).
- **2026-12-14, P8 lock side (the user: "làm P8 luật phía lọn").** 142 (local_8186fa28): find why the rule reads 26 of
  Helen's 61 locks as centre (units, root point, centre plane, axis; the hand list's origin), fix the rule within P8 (a),
  build the per-lock side override in Properties (mockups to the user first), i5 passing. Sides freeze with the bone
  names at the first publish. Trạng thái: P8 ◐ 142.
- **2026-12-14, P8 findings (142, engine 0fa7acb3 on `claude/grooming-p8-lock-side`, no PR).** Units, centre plane
  (scalp centre within 0.05 cm of x = 0), axis (+x = character's left) and root point are right; the rule is not: 26
  fringe / crown base locks root at one parting point (+-0.6 cm) and fan to both sides (hair_base_08 root +0.15, tip
  -9.5 cm), so no root band works. 091's hand list (from pictures) checked lock by lock. Misses: root 1 cm 29 / 61; guide
  mean x 4 cm 0 (margin 0.28 cm); tip x 6 cm 0 (x tips <= 2.52 cm, sided >= 4.14 cm). Engine built: Lock.side (unset =
  Auto), `rig.auto_side`, frozen side after publish (Rename bones changes it), `side.py`, one undo step; pytest 2855.
  Waiting for the user: the rule (tip 6 cm recommended) and mockup A / B / C (A recommended).
  Trạng thái: P8 ◐ 142, chờ anh chọn luật + mockup.
- **2026-12-14, P8 decided again (the user: "Tip 6 cm + A").** A lock's side comes from its TIP x against the scalp's
  centre plane, centre band 6 cm (|x| <= 3 cm -> x), frozen with the bone names at the first publish; per-lock override
  in Properties as mockup A (Side menu under Motion, note line, amber when a frozen lock's side differs). Replaces
  P8 (a)'s root x / 1 cm. 142 builds it and opens the PR. Trạng thái: P8 ◐ 142 làm luật ngọn 6 cm + UI A.
- **2026-12-14, P8 PR #154 (142, 0fa7acb3 + 61533c75), not merged.** Tip x, 6 cm band in `rig.auto_side` /
  `config.RIG_SIDE_BAND_CM`; Side menu under Motion (mockup A), amber line when a published chain keeps another side
  (Rename bones changes it), one undo step, "mixed". pytest 2858; accept_v04 --only i5 5 / 5 (Helen 27 l / 25 r / 9 x =
  hand list, 0 differ; the row's differ count fixed); --only eq against dc081c61 42 / 42 (rig files of those publishes
  not compared, sides new by design). Grabs t211_p8_side/grabs, contrast 7.55-10.13. GUI untested.
  Trạng thái: P8 ◐ #154 chờ anh merge.
- **2026-12-14, #154 merged (be79ff14; the user: "Merge + reopen").** Test Houdini reopened on be79ff14 (pid 78872,
  port 8101): Detect + Measure + Update regions 7.0 s, no errors. Auto sides on helen_fresh 28 l / 25 r / 8 x: against
  the hand list only hair_back_11 differs (l, hand x), the borderline lock 142 named; the Side override covers it.
  Trạng thái: ✅ P8 #154 be79ff14.
- **2026-12-14, 142 archived (the user: "Archive 142").** Left: P7 bang zone (waits for a real bang anim), W8, W9,
  #153's viewport / Blender-publish checks, accept_v04 item 1 reference.
- **2026-12-14, number fields like Houdini (the user: "1,500" became 1.5 in Density; "để cách gõ như houdini").** Every
  grooming numeric field turns "," into "." and shows fixed decimals ("1.500"). 143 (local_5bbccbfe, Sonnet) measures
  Houdini 22's own float parm parsing and display, then puts one shared parser / formatter under every field.
  Trạng thái: ô số như Houdini ◐ 143.
- **2026-12-14, number fields PR #155 (143), not merged.** Cause: fields showed values >= 1000 with a thousands
  separator ("1,500") and read "," as a decimal point, so leaving such a field wrote 1.5. One parser
  (`tools/fx/grooming/numfield.py`) as Houdini 22's float parm: "." only, simple math (2*3, 7/2, 1e3, 1_500), "1,500"
  refused (old value kept, message line; Houdini reads 0); shown with no separator, no trailing zeros, 6 significant
  digits; Density / value fields 64 -> 72 px. Houdini's parm display checked in the GUI by script (the user's go),
  matches. pytest 2950. Real typing in a Houdini field not checked. Trạng thái: ô số ◐ #155 chờ anh merge.
- **2026-12-14, #155 merged (bfc41441; the user: "Merge + reopen").** Test Houdini reopened on bfc41441 (pid 36744,
  port 8101): Detect + Measure + Update regions, no errors. Trạng thái: ✅ ô số như Houdini #155 bfc41441.
- **2026-12-14, 143 archived (the user: "Archive 143").**
- **2026-12-14, node picker + Follows selection (the user: "làm cả hai").** The panel stays on the node it opened on
  and cannot pick another. 144 (local_70c46ca7) adds a node menu in the panel's top (switch, Show in Network Editor)
  and a Follows selection toggle (never mid-tool), view state only; mockups to the user first.
  Trạng thái: chọn node ◐ 144.
- **2026-12-14, node picker: mockup B, Follow selection on by default (the user: "B, bật sẵn").** A node row above the
  menus (name menu, network, Follow selection toggle on the right); the docked panel can switch node too (today it
  never could). 144 builds it. Trạng thái: chọn node ◐ 144 làm UI B.
- **2026-12-14, node picker PR #156 (144, eacbe367), not merged.** Node row above the menus (name menu with every
  MONO Grooming node + Show in Network Editor, network, Follow selection toggle, on by default); docked and floating
  panels switch. Follow waits silently during a press, drag or cook, and once with a message while Paint / Edit points /
  Draw lock runs, then switches. View state only. pytest 2972 (22 new); grabs t212_node_picker/grabs; contrast 8 pairs.
  GUI untested (real hou.selectedNodes read, Network Editor framing). Trạng thái: chọn node ◐ #156 chờ anh merge.
- **2026-12-14, #156 merged (a2a9a9c2; the user: "Merge + reopen").** Test Houdini reopened on a2a9a9c2 (pid 66232,
  port 8101): Detect + Measure + Update regions, no errors; the scene holds one grooming node
  (/obj/Helen_grooming/mono_grooming), so the picker needs a second node to show a switch.
  Trạng thái: ✅ chọn node #156 a2a9a9c2.
- **2026-12-14, 144 archived (the user: "Archive 144").** Test scene got a second node
  /obj/Helen_grooming/mono_grooming_copy (the user: "Add a second node"; unsaved) for the picker check.
- **2026-12-14, node menu pulled back (the user's GUI report).** With the copy selected and Follow on, a menu pick of
  another node is undone at the next poll: `pick_node` leaves Houdini's selection alone and `follow_target` follows it.
  145 (local_55653c99, Sonnet): a pick selects the node too, Follow reacts only to a selection change, the menu takes
  the panel's own menu style (Houdini's amber hover showed). Trạng thái: sửa menu node ◐ 145.
- **2026-12-14, node menu fix PR #157 (145) merged (e5964a98; the user said "Merge + reopen" ahead of the PR).**
  Follow selection switches only on a selection change; a menu pick also selects the node (undo off: selection is
  undoable in Houdini); no row tooltips. The amber hover stays: every panel menu takes Houdini's theme there. grooming
  pytest 2259. Test Houdini reopened on e5964a98 (pid 49616), no errors, second node mono_grooming_copy added again
  (unsaved). Trạng thái: ✅ sửa menu node #157 e5964a98.
- **2026-12-14, 145 archived (the user: "Archive 145").**
- **2026-12-14, W8 check started (the user: "làm W8 bước kiểm").** 146 (local_c5093fc1, Sonnet: another model than
  the builders) runs the full accept_v04 (no --only), grades items 1-15 one by one, reviews W1-W7 and #141-#157 code,
  and plans the GUI pass (runs it only with the user's yes). Report on its branch, no fixes; at most 2 fix rounds after.
  Trạng thái: W8 ◐ 146.
- **2026-12-14, W8 GUI pass allowed (the user: "ok cho chạy GUI").** 146 starts its own Houdini on another port
  (secondary monitor, MCP + PrintWindow only, own gui.lock line), leaving the user's test Houdini on 8101 alone.
- **2026-12-14, W8 first findings (146, draft) and fix round 1 starts (the user: "sửa lỗi Publish bị khoá trước").**
  F1 High: one undo after Publish, or reopening an unsaved scene, leaves no rig record and `rig.publish_refusal` blocks
  every later publish; nothing in the UI adopts `rig_map.json`; the review strip says "61 new". F2 Medium-High: number
  fields have no range (Density 999999 hung Houdini, -20 stored). F3 Medium: Measure on Helen fails grooming-check 10 /
  49 (v0.3.x line). F4 Medium: Groom overview clipped at docked width. Full accept still running.
  147 (local_755b29ab) fixes F1: adopt the published record when every published lock matches, else a way out in the
  panel; the review strip reads the published record. Trạng thái: W8 ◐ 146 kiểm; sửa F1 ◐ 147.
- **2026-12-14, F2 number ranges (the user: "sửa luôn lỗi ô số không có giới hạn").** 148 (local_06a56b1e, Sonnet):
  one range table for every field (hard range + slider soft range, reasons written), refuse or clamp with a message,
  a guard below the UI so no value can hang the cook. Trạng thái: sửa F2 ◐ 148.
- **2026-12-14, F1 PR #158 (147), not merged.** With no (or an older) rig record in the scene, Publish takes the newest
  published record back by itself when every published chain finds its lock by id and name (one undo step, a result
  line); otherwise it refuses with the reasons and the review strip offers "Use v001's bone names" (missing lock ->
  gone chain, renamed lock keeps its bone names). The record write stays its own undo step (reason in the plan block
  "W8 F1"). Review strip counts against the published record ("61 frozen"). hython on helen_v01: undo and reopen both
  publish v002 / v003 with v001's 61 chains and 857 joint names in rig_map, USD and FBX; never-rigged groom byte-equal to
  main; accept_v04 i5,i6 12 / 12; grooming pytest 2269. GUI untested. Trạng thái: sửa F1 ◐ #158 chờ anh merge.
- **2026-12-14, F4 overview clipped (the user: "sửa luôn lỗi Groom overview bị cắt").** 149 (local_55ee9874,
  Sonnet): long status texts wrap / elide inside the panel, no horizontal scroll at 400 px. Trạng thái: sửa F4 ◐ 149.
- **2026-12-14, F4 PR #159 (149), not merged.** Cause: stat cells wrapped only in the narrowest layout, so the Regions
  reason forced Properties to 833 px in a 393 px pane (1247 in 589 at UI 1.5). Stat cells always wrap, a value over 24
  characters takes a full row, long names break after _ . -. New test fails 8 / 8 without the fix; grooming pytest
  2267; grabs t217_overview_clip, no horizontal scroll at 400 / 760 / 1100, UI 1 / 1.5. GUI untested. Touches `ui.py`
  as 148 does: check conflicts at the second merge. Trạng thái: sửa F4 ◐ #159 chờ anh merge; F2 ◐ 148 chạy lại test.
- **2026-12-14, #158 merged (0306f956; the user: "Merge #158 now").** F1 fixed on main; test Houdini not reopened
  (not asked). #159 and 148 wait. Trạng thái: ✅ sửa F1 #158 0306f956.
- **2026-12-14, F2 PR #160 (148), not merged.** `tools/fx/grooming/limits.py`: a hard range per field with its reason
  (Density 0-10000 /cm²; Helen's densest drawn ~5104); out of range is clamped to the end with a message (text still
  refused); stored data clamped on open and on every write; cook caps 100,000 strands a lock, 600,000 a groom. Helen
  sandbox density 999999: biggest lock 16.3 s / 3.4 GB, all locks 13.8 s / 4.4 GB (5.2 GB reading output 1). grooming
  pytest 2348. Changed: width / thickness / Width x / Depth x out of range now clamp instead of refuse; Clump size up to
  200 cm. Left: `effects_add` from scripts does not clamp Clump size / Frizz amplitude (no point growth). GUI untested.
  #159 and #160 merge together without conflict (git merge-tree). Trạng thái: sửa F2 ◐ #160 chờ anh merge.
- **2026-12-14, #159 and #160 merged (c6cfe91f, a19f1178; the user: "Merge both + reopen").** Test Houdini reopened on
  a19f1178 (pid 63576, port 8101): Detect + Measure + Update regions, no errors; second node mono_grooming_copy added
  again (unsaved). 146's full accept still running (two hython jobs, on the build before #158-#160).
  Trạng thái: ✅ sửa F4 #159 c6cfe91f; ✅ sửa F2 #160 a19f1178; W8 ◐ 146 accept đang chạy.
- **2026-12-14, archived 147, 148, 149 (the user: "Archive all three").** W8 (146) continues.
- **2026-12-14, F3 grooming-check after Measure (the user: "sửa luôn lỗi grooming-check sau Measure").** 150
  (local_d358015e): reproduce on main, trace each of the 10 failing checks (defect / check unfit for measured locks /
  limit the user accepted), fix the conversion's defects; no limit loosened without the user.
  Trạng thái: sửa F3 ◐ 150.
- **2026-12-14, W8 low findings L1-L4 (the user: "sửa luôn mấy lỗi nhỏ L1-L4").** 151 (local_6227d4ae, Sonnet):
  L1 Side note after Rename bones, L2 needless Rename bones warning and wording, L3 Blender re-import keeps the rigger's
  weights (or says what it drops), L4 action bar elides too early. Trạng thái: sửa L1-L4 ◐ 151.
- **2026-12-14, L1-L4 PR #161 (151), not merged.** L1 Side note "Bones end in .l at v003; .r from the next publish";
  L2 locks with nothing to rename left out up front, wording fixed; L3 Blender re-import with unchanged topology updates
  the mesh in place (painted weights, own groups and attributes stay, weights follow renamed bones; changed topology
  is named in the report; rigs imported before this always keep their weights); L4 result line takes the action bar's
  whole free width, two lines at most, full text in the tooltip. pytest 2412; blender -b 120 checks; hython rename on
  sandbox Helen; grabs t219_w8_low. GUI untested. Touches two lines of `grooming_adapter.py` that 150 may also edit.
  Trạng thái: sửa L1-L4 ◐ #161 chờ anh merge; F3 ◐ 150 chạy Goat / helen_edited / accept_v03 nền.
- **2026-12-14, W8 full accept done (146, on main before #158-#161): `v04_accepted` false.** Item 9 sh020 step 2.04
  (1.4), one fold; item 10 sh025 back 0.35 cm, sh020 bangs 1.60 cm (0.1): both as recorded, from the provisional bang
  zone (P7). Item 12: fault in the check (one reference run; unmarked locks match a run without sim byte for byte).
  v0.3: `uncovered` / density and planted length on main's known list; NEW: save + reopen changes the groom data and a
  lock drawn right after opening grows 0 strands, rerun on this build and the one before v0.4. Items 5, 6, 16 pass. 19
  `not_here` parts keep the flag false. Trạng thái: W8 ◐ 146 chạy lại 2 lỗi mới + mục 11, 15.
- **2026-12-14, W8 report done (146, 667d64ae on claude/grooming-w8-check, no PR): `v04_accepted` False.** accept_v04
  5 FAIL / 19 not_here; accept_v03 4 FAIL / 2 KNOWN. The final report renumbers: F1 Publish lock (✅ #158), F2 ranges
  (✅ #160), **F3 new: 20 locks on Modelled mesh, a shot frame 1.66 s (limit 1.1), no script catches it**, F4 Measure
  grooming-check (◐ 150), **F5 new: on a scene split by an older rule a drawn lock grows no hair while the message says
  it got skin; Update regions fixes it**, F6 overview (✅ #159). Check-script work for the lead: item 12 compares against
  one run only; v0.3 save/reopen check out of date (Publish writes the rig record); accept_v04 cannot reach True (rows
  with no step) and logs not_here rows as PASS. Not checked: S-ORDER matching in Houdini, item 8 on a Blender anim,
  sh025 Curl, cache flow cost, fault runs in Houdini, Goat width, real input, panel grabs. Items 9, 10 wait on P7.
  Trạng thái: ✅ W8 146 667d64ae; vòng sửa: F3-mới, F5, script accept chưa giao.
- **2026-12-14, W8 fix round 2 (the user: "Fix all three").** 152 (local_426b93c9, Opus): Modelled mesh shot frames
  under item 11's 1.1 s, results unchanged, a timing row in accept_v04. 153 (local_72deff3a, Sonnet): a drawn lock on
  an old-rule scene grows hair at once, or the message says the truth with Update regions; `terr_first_draw_keeps_the_rule`
  follows. 154 (local_8c5d75e6, Sonnet): accept scripts (not_here logged apart, items 2 / 3 out of v0.4's gate, verdict
  reports hand-graded items, i12 nearest base run, persist check after publishes, item 1 docstring).
  Trạng thái: F3 tốc độ ◐ 152; F5 ◐ 153; script accept ◐ 154.
- **2026-12-14, F5 PR #162 (153), not merged.** A lock drawn on an old-rule scene shares its footprint faces with the
  neighbours under it (not takes them): helen_edited hair_base_22 0 -> 4 faces / 122 strands, neighbours' strands
  unchanged (1026 / 2779 / 2585), Delete and undo restore the split; message "shares skin with ...", scene stays out of
  date until Update regions (reason in the grooming CLAUDE.md). accept_v03 root_area 22 / 22 (the check now also wants
  other locks unchanged). pytest 2364, 1 panel timing test fails only in the full run (passes alone). GUI untested.
- **2026-12-14, accept scripts PR #163 (154), not merged.** Unmeasured rows log `BY_HAND` (accept_v03 too);
  `v04_accepted` true for a full run with no script FAIL, by-hand rows listed apart; items 2 / 3 out of the gate; item 4
  gets a real step (`accept_v04_topology.py`); item 15 scene part by hand; i12 nearest-run rule (old sim folders not
  reusable); i2_save_reopen after the publishes; docstring det_base_fe09afe3. i4, i12, persist pass; pytest 2459. Dry
  verdict from W8's rows: 4 script FAIL (items 9, 10 = P7 / back ring), 12 by-hand rows. No full run yet.
  #161 -> #162 -> #163 merge without conflict (merge-tree). Trạng thái: F5 ◐ #162, script ◐ #163, L1-L4 ◐ #161 chờ anh
  merge; F3 tốc độ ◐ 152 chạy i11 / i16; F4 ◐ 150 fix7.
- **2026-12-14, F4 Measure PR #164 (150), not merged.** Fresh Helen measured: 10 / 49 failing on main -> 4 / 49. Fixes:
  root kinks of measured locks without rails (a smoothing step after Section on the first fifth, only bends > 40 deg);
  tip width from the card's own cross-sections near the tip (hair_back_20 / 04 11.4 cm -> as their twins); **check
  change for the user: Section's outline checks skip locks on their card's rails** (46 locks, the count is reported).
  Left: hair_base_08 / 09 (kink 64, turned 0.217: the card bends ~30 deg a station while it narrows 2.9 -> 0.8 cm;
  whole-strand smoothing took it to 49.5 but broke Section's checks), hair_bang_13 reach 0.864 (= main), density_off
  (fails before Measure). helen_edited 12 -> 8 (none new); Goat 28 -> 28 (one new: lock_uncovered_worst 0.34 -> 0.41
  on hair_top_10 / 11, which kink 103-128 deg on main). Groom before Measure byte-equal to main; pytest 2366; accept_v03
  check rows as W8. #161 -> #162 -> #163 -> #164 merge without conflict.
  Trạng thái: F4 ◐ #164 chờ anh duyệt đổi check + base_08; 152 ◐ chạy i11 sh020 / i16.
- **2026-12-14, #161 #162 #163 #164 merged (5b201f51, 5e04013d, b55222be, ed30ae3b; the user: "Merge cả bốn + reopen").**
  The user approves #164's check change ("Đồng ý": Section's outline checks skip rail locks). hair_base_08 / 09 (card
  bends ~30 deg a station): the user decides after looking in the GUI ("Để em xem rồi tính"). Test Houdini reopened on
  ed30ae3b (pid 44080, port 8101): Detect + Measure + Update regions 0.8 s, no errors; mono_grooming_copy added again
  (unsaved). Trạng thái: ✅ L1-L4 #161; ✅ F5 #162; ✅ script #163; ✅ F4 #164 (base_08 / 09 chờ anh xem GUI);
  F3 tốc độ ◐ 152.
- **2026-12-14, archived 150, 151, 153, 154 (the user: "Archive all four").** 152 continues; 146 (W8 done) still open.
- **2026-12-14, F3 speed PR #165 (152), not merged.** Profile on sh025: ANIM_CARDS 548 ms (414 making 196,202 points a
  frame), RIG_TOPO + RIG_SHOT ~500 ms (832,000 corners hashed a frame, 780,000 the cards' that the shot drops),
  mm_piece_fit ~135 ms (left). Card faces dropped before RIG_TOPO; ANIM_CARDS keeps its points in memory, rest data only
  on input cooks; `mm_piece_samples` empties fit windows of locks not on Modelled mesh. Median frame 12-20: sh025 1.68 ->
  0.86 s, sh020 1.59 -> 0.86 s (first frame 13.4 -> 11.7 / 12.6 -> 11.5 s). Output 1 byte-equal to main on both shots
  (lock 40's known cold-cook float step aside, on main too). New row `i16_'shot'_frame_cook_modelled` (limit 1.1 s): 0.80
  / 0.86. accept i11, i16 pass; pytest 2390; branch has main ed30ae3b merged, HDA rebuilt. GUI untested.
  Trạng thái: F3 tốc độ ◐ #165 chờ anh merge.
- **2026-12-14, #165 merged (dad6320b; the user: "Merge + reopen").** Test Houdini reopened on dad6320b (pid 36392,
  port 8101): Detect + Measure + Update regions 0.6 s, no errors; mono_grooming_copy added again (unsaved).
  W8 fixes all on main. Open: items 9 / 10 (P7 bang zone, waits for a real bang anim), hair_base_08 / 09 (the user
  looks in the GUI), W8 re-check on main, W9. Trạng thái: ✅ F3 tốc độ #165 dad6320b.
- **2026-12-14, W8 re-check on main dad6320b (the user: "Re-run accept").** 146 runs accept_v04 and accept_v03 in full,
  grooming-check on fresh measured Helen and pytest, grades each W8 finding on main; expected left: items 9 / 10 (P7),
  hair_base_08 / 09, hair_bang_13 reach, density_off. Trạng thái: W8 kiểm lại ◐ 146.
- **2026-12-14, archived 152 (the user: "Archive 152").**
- **2026-12-14, W8 re-check, first result (146).** Full accept_v04 / accept_v03 on main dad6320b: items 9 / 10 still
  fail with the same i9 numbers (P7); i12, the v0.3 save/reopen check and the drawn lock on an old-rule scene pass.
  New regression: Length in Set / Add / Subtract mode is clamped to 5 cm ("set 10 cm" gives 5 cm), likely #160
  applying the 0-5 multiplier range to centimetre values. Modelled mesh frames 1.13-1.20 s against the 1.1 s limit,
  being re-timed alone. grooming-check, repros, pytest and the report section still to come. Trạng thái: W8 kiểm lại ◐ 146.
- **2026-12-15, Length clamp fix to 155 (the user: "Fix it now").** Set / Add / Subtract get a centimetre range,
  Multiply keeps its multiplier range; field, stored-data clamp and cook agree. Trạng thái: ◐ 155.
- **2026-12-15, PR #166 Length range (155).** Multiply 0-5x, Set / Add / Subtract 0-500 cm (past floor length, ~5x
  Helen's longest lock 89.6 cm); the lock's "Length ×" follows the base mode; going back to Multiply brings values
  over 5 down with a message. New pytest 12 (11 failed on main), full pytest 3126 pass, hython Set 10 -> 10.00 cm.
  Left: the lock's label still reads "Length ×" in cm modes. Trạng thái: ◐ PR #166 chờ merge.
- **2026-12-15, #166 merged (the user: "Merge + reopen").** Merge commit ec4dc27e; test Houdini reopened on main
  ec4dc27e (pid 49604, port 8101, two grooming nodes, no errors). Trạng thái: ✅ Length range #166 ec4dc27e.
- **2026-12-15, archived 155 (the user: "Archive 155").**
- **2026-12-15, sh025 Modelled mesh speed to 156 (the user: "sửa luôn tốc độ sh025").** W8 re-timing: sh025 1.245 s,
  sh020 0.979 s per frame (limit 1.1 s; builder had 0.80-0.86 s). 156 first separates machine load from real cost,
  then aims at ~0.8 s on sh025, output byte-equal. Trạng thái: ◐ 156.
- **2026-12-15, W8 re-check done (146, 2bc0f6ef on claude/grooming-w8-recheck, no PR), on main dad6320b.**
  v04_accepted False: accept_v04 94 pass, 6 FAIL, 12 rows by hand; accept_v03 4 FAIL, 3 KNOWN. F1, F2, F5, F6, L1-L4
  hold; F4 4/49, all on the expected list. Left: items 9 / 10 (P7), sh025 speed (156), hair_base_08 / 09,
  hair_bang_13 reach, density_off. Length clamp fixed by #166, not re-run in full. Trạng thái: W8 kiểm lại ✅ 146.
- **2026-12-15, sh025 speed, first result (156, 63e717f3 pushed, no PR yet).** Same runs, main / fix: sh025
  1.07-1.37 / 0.51-0.64 s, sh020 1.08-1.10 / 0.60-0.64 s (CPU 22-42 %). Cause: shot deform wrote 3.4 M points one by
  one per strand. pytest 3127 pass; byte-equal but lock 40, which main itself cooks two ways (0.004-0.008 cm).
  accept i11 / i16 still running. Trạng thái: ◐ 156.
- **2026-12-15, archived 146 (the user: "Archive 146").** Its report stays on claude/grooming-w8-recheck (2bc0f6ef).
- **2026-12-15, sh025 speed: the user said "Merge + reopen" before 156's PR was open.** The lead merges 156's PR once
  accept i11 / i16 pass, then reopens the test Houdini; a fail goes back to the user. Trạng thái: ◐ 156, accept chạy.
- **2026-12-15, PR #167 sh025 speed merged (156; the user: "Merge + reopen").** Merge commit c7cc4a2b. Modelled mesh
  frame, main / fix: sh025 1.07-1.37 / 0.51-0.64 s, sh020 1.08-1.10 / 0.60-0.64 s. pytest 3127 pass; accept i11 pass,
  i16 14 checks pass (0.659 / 0.452 s) on a second run: the first one's processes exited with no output, main's too,
  cause not found. Output within main's own run-to-run move (lock 40). Test Houdini reopened on c7cc4a2b (pid 80216,
  port 8101). Left for v04_accepted: items 9 / 10 (P7). Trạng thái: ✅ sh025 speed #167 c7cc4a2b.
- **2026-12-15, archived 156 (the user: "Archive 156").**
- **2026-12-15, open tip on measured locks to 157 (the user: "Làm đi").** The user's idea: the last handle's width /
  depth gathers the tip (0 = a point, larger = open). Today the card's own tip is ~0 wide, a handle's width only
  multiplies it, and Clump is dropped over the last 10 % (`MEASURED_TIP_UNCLUMP`), so small clumps cross and look
  tangled (hair_base_08). Wanted: last handle sets the tip directly, Clump holds to the end when open, untouched locks
  byte-equal. Workaround then: Length x 0.85. Trạng thái: ✅ 157 (#168).
- **2026-12-15, PR #168 open tip (157).** Last handle of a measured lock sets the tip's width / depth as a share of the
  lock before the tip (0 = point, 1 = as wide as the body, max 2); open: Clump holds to the end, Preserve length off on
  that lock; its old multiplier is dropped. hair_base_08, between clumps at 100 %: 0.014 -> 0.919 cm (tip 1), length
  28.8 -> 28.9 cm. Untouched tips equal main. pytest 3143 pass, accept_v04 i4-i6 15/15; GUI and moving shots not
  checked. Trạng thái: ✅ merged 032a5186.

**15/12, 15:08: #168 merged (032a5186), the user: "Merge + reopen".** Test Houdini reopened on main 032a5186 with the
user's own edits: `work/helen_user_168.hiplc`, a copy of `work/backup/helen_fresh_bak3.hiplc` (groom and measured data the
same before and after; only isolate / pick view state was reset). Trạng thái: ✅ 157 merged; the open tip waits for the
user's look in the GUI.

- **2026-12-15, Section (U) guide wrong at the last handle (the user, hair_bang_05, tip open 1.09).** Measured in the test
  Houdini: the yellow ellipse is right at handles 2-4 (2.34-2.58 cm wide, hair 2.60-2.63) but at the last handle reads
  1.46 cm, centre 0.62 cm off, where the hair's ends spread 2.88 cm (p1-99) and the made mesh at u 0.98 is 2.73.
  Cause: `_guide_shapes` cuts the made mesh by the plane exactly at its end face, so `section_cut` gets only part of it;
  hidden while tips were closed (#168 shows it). Also: the ellipse is the mesh, its depth about twice the hair's (0.72-0.83
  against 0.32-0.45), and the pink ring with its width / depth grips is a fixed screen size, not the lock's. Trạng thái:
  ✅ 157, PR #169 merged f5794776 (the user: "Merge + reopen"): ellipse reads the mesh ring (hair_bang_05 tip 1.09: 1.46 -> 2.81 cm, hair 2.88),
  grips on the ellipse's axes; pytest 3158 pass; GUI not checked.
- **2026-12-15, PC restart.** The user's unsaved scene is in `t175_user_check/work/backup/helen_user_168_bak1.hiplc`
  (after the restart: copy it to a new work file, point run.sh at it, reopen, then message 157 to carry on).
  Restarted; test Houdini open again on main 032a5186 with `work/helen_user_169.hiplc` (a copy of that backup).
  Then reopened on f5794776 (#169), same file. Trạng thái: ✅; ellipse and grips wait for the user's look.

- **2026-12-15, made mesh narrower than the hair at the root (the user, hair_bang_01, root Width x 5).** Hair roots 3.51 cm
  wide, made mesh 2.31-2.39; they meet about 2.8 cm down the lock. Cause: `VEX_ROOT_OVAL` reads the WIDEST station of the
  spine's first tenth (0.79 cm at 1.48 cm in) x the root handle's factor = 3.93 cm oval, since cards taper to almost
  nothing at the root; the made mesh uses the first station itself (0.48 x 5). Every measured Helen lock has it: oval /
  mesh root median 1.60, max 2.76, 54 of 61 over 1.3. The root handle's guide follows the mesh, so it is narrow too.
  Options: A the mesh (and the guide) opens to the root oval at the root, hair unchanged (the lead's pick); B the root
  area narrows to the card's own root width, hair roots bunch up and cover less skin. The user: A ("ok làm đi").
  Rig mesh stays as on main until the user is asked. Trạng thái: ✅ PR #170 merged 531b2b1a (the user: "Merge đi"); test Houdini
  reopened on it with work/helen_user_170.hiplc, waits for the user's look.
  157's report: mesh root / oval median 0.60 -> 0.99 (61 measured locks), hair equal to main in 7 states, pytest 3160 pass; GUI, render
  and Publish not checked. Output 2 and the published mesh USD are the made mesh, so they open too; the rig mesh (output 3)
  has its own section and stays narrow (the user's call).

- **2026-12-15, a guide for agents (asked by the user through Machimi's lead, session 001).** One text that people read and
  Machimi's agent uses to lead them on the panel. The user doubted a list of specific tasks, then asked for a session to
  find the form an agent grasps fastest. 158's study: docs/research/agent_tool_guide.md on branch claude/agent-tool-guide (d9f9a287):
  a short index + small files, controls list generated from the panel. Trạng thái: ◐ not tested on agents (claude login
  expired, the 10-agent Workflow was blocked); waits for the user.

- **2026-12-15, the way from groom to lookdev and shot has three gaps (the user asked for the workflow).** Read from main
  531b2b1a; nothing run in Houdini. (1) No "Cache shot" in the tool, though P6 (a) / P13 (a) picked it and W5's row reads
  done: a shot's groom must be exported by hand to `02_shots/<shot>/02_fx/groom/publish/vNNN/<instance>/
  <shot>_groom.####.usd`. (2) MonoFX Loader on Source Asset finds no groom once Publish wrote the mesh and rig USD beside
  it: `logic.pick_file` wants `<asset>_groom_publish`, the tool writes `<asset>_grooming_publish`, so with three USD files
  it returns "" (run on the function). (3) Source Asset layers the publish as it is (`/groom/<lock>`), a shot cache is
  moved to `/Groom/<lock>` (`groom_targets`): hair materials bound in the lookdev scene would miss in the shot.
  Trạng thái: the next block replaces this list.

- **2026-12-15, groom -> lookdev -> shot reviewed by running it (the user: "Xem kỹ lại, cần sửa những gì cho đúng nhất").**
  hython on main 531b2b1a, sandbox `tests/t228_flow_review` (`flow.py`, `shot.py`, `shot2.py`, `nested.py`; W4's v003
  publish, S-SHOT's sh025 cache, frames 5-7, the Blender-cached tubes put into the body anim). No GUI, no render, no real
  project, no real rig with both body and tubes.
  - Works: the tubes of a Blender anim cache move the hair (60 of 61 locks, the 61st has no tube in that file), from a
    file of their own or among all the body's meshes; a shot cache loads as clips at `/char_Helen/Groom/<lock>`.
  - **F1 loader, asset source:** with groom, mesh and rig USD in a version no groom loads (0 curves) and the node says
    "up to date". The loader must know `<asset>_grooming_publish`, and say so when a version has files and none is picked.
  - **F2 prim path:** Source Asset puts hair at `/groom/<lock>`, a shot at `/Groom/<lock>`: a material bound in lookdev
    binds nothing in the shot (measured both ways). Publish must write under `/Groom`, as the loader's own rule says.
  - **F3 names:** materials hang on lock names, so a renamed or new lock has none. Proposed: `/Groom/<group>/<lock>`, bound on
    the group. Tested through the loader as it is: 20 of 20 hair_back curves take the group's material, points equal the
    cache at frames 5 and 6. A lock override stays possible.
  - **F4 rig tubes in lighting:** the 60 tubes come in visible, purpose default, no material, so they would render over
    the hair. The loader should hide meshes carrying `groom_id` (by the primvar, not a name), the eye shows them again.
  - **F5 Cache shot is missing** (P6 (a) / P13 (a)): frames with time samples, the loader's folder and name, the anim's
    range and fps, one instance a folder, never over a version, `publish_meta.json` with the groom and anim versions.
  - **F6 setting up a shot is by hand:** a publish holds neither the rest scalp nor the rest hair mesh, and reading it back
    is calls in code with no button, so a shot needs the node and its inputs copied from the grooming work scene. Proposed:
    one action that brings a groom version into a shot and wires the anim's tubes and scalp.
  - Not needed now: a scalp UV primvar on the strands (only for hair colour from a scalp map).
  Order: step 1 = F1-F4 (Publish + loader), step 2 = F5-F6. The user: "làm cả hai bước luôn". Trạng thái: ✅ #171, #174, #173.
- **2026-12-15, MONO Grooming guide written (158, the form picked by the user there).** Branch `claude/agent-tool-guide`
  (9ef25323), `tools/fx/grooming/guide/`: an index, 25 how-tos, 8 control lists made from the panel, tests that fail when
  they drift. Steps checked against code only; no agent and no artist has tried it. No PR. Its Publish / shot pages need a
  change after F1-F6 above. Found on the way: the shell's right-click menu asks for an icon `trash-2` the set lacks.
  Trạng thái: ✅ merged 669860b8 (#172), icon fixed.
- **2026-12-15, USD root prims in lower case (the user: "Geo cũng đổi thành geo, nên để groom đi").** MONO Grooming writes
  `/groom/<group>/<lock>` in the asset publish and the shot cache; this replaces `/Groom` in F2 / F3 above. What loads at
  `/Groom` today (Helen) stays there. `/Geo` -> `/geo` is wanted too, as work of its own. The project with Helen is
  finished (the user, 2026-12-15): new exports write `/geo`, old publishes stay as they are, the tools read both. Trạng thái:
  ✅ `/groom` f06abe61 (#171), `/geo` 54157594 (#174).
- **2026-12-15, 157's and 158's PRs open, none merged.** Step 1 (F1-F4) PR #171 into main; step 1b (`/geo`) PR #174 on top of it
  (Publish model / rig / anim stop when the root's case differs from the asset's newest UV publish); step 2 (F5 / F6) logic in
  draft PR #173 on top of #174, hair at rest and cached hair 0.000000 cm off on Helen, 7 frames. Guide PR #172 into main. All
  headless: no GUI, no render, no real shot. Merge order: #171, #174, then #172 (its changelog conflicts, its control
  lists and Publish / shot pages need an update). Panel mockups for step 2: A strip in the Grooming panel, B a Shot page
  listing every character (157's and the lead's pick), C in the MonoFX Loader. The user: "Merge + chọn B".
  #172 merged 669860b8; #171 then conflicts in the changelog. Trạng thái: ✅ #171 merged f06abe61, #174 merged 54157594
  (guide pages on Publish updated); ✅ the Shot page (mockup B), first working in draft #173 (5362bf74; headless on Helen,
  pytest 3230 passed); 157 fixes three points the lead saw in the grabs (a warning beside "up to date", an all-red result line,
  state colours lost on selected rows). GUI check (the user: "Cho mở test"; sandbox
  `t230_shot_gui`, 5362bf74): build, cache, progress, Cancel, Esc, a newer anim and the loader reading the caches all work. Found:
  157's test anim had the tubes 650 m from the head and the tool did not say so; nothing frames the hair after Show in Groom; Publish
  stays the primary on a shot's node; an old lookdev on /Groom leaves new hair without a material, unsaid. 157 fixed all
  of it (5f129e9d: hair further from the scalp than a quarter of its size is held, a shot's node never publishes the asset),
  rechecked in the GUI; left: the Rest | Anim switch is stale after a run. The user's picks
  ("Chốt cả hai"): selected rows in the tool's blue (A); on a shot's node the primary goes to the Shot page instead of Publish.
  Both, the guide and the changelog are in #173
  (7deda050, out of draft; pytest 3243 passed); the lead's last GUI look passes. ✅ merged a9c9ce56 (the user: "Merge đi").
  F1-F6 are all in main. Left to prove: a Karma render and a real shot. Not checked: a Karma render, a real shot, a long range.
- **2026-12-16, no effect is made in advance (the user: "tôi ko muốn nó tạo sẵn effect, như vậy artist ko rõ đc quá trình và
  dễ miss là effect này làm cái gì").** It replaces v0.3's Q3 (Clump, Length, Frizz always in the stack, linked to the lock's
  settings). Why: the stack opened from a group showed the five base rows, shared by every lock, without saying so: a Random min
  set from hair_bang changed the whole head (the user and the lead both took it for the group's).
  The lead's proposal, not yet picked: a new groom's stack is empty; the artist adds each effect on All locks, a group or a lock
  and its values live in it; a group's or lock's stack names what reaches it from above; Section shape and Lock tilt are the
  lock's shape, so they leave the stack for its Properties; an old scene keeps its hair (a base effect that does something
  becomes an ordinary one, the others go). Note 50 (strand width at root and tip, per lock) goes in the same round as an
  effect or a lock value. Trạng thái: ◐ picked, see the end; mockups and
  note done (sandbox `t231_empty_stack`), the user picks: A what comes from above is read only, "Make own" or "Edit in All locks"
  (157's and the lead's pick); B edited in place with a warning; C folded into one line. Strand width per lock: the user's
  yes or no. Measured by 157: a migrated Helen can be byte equal (6,483,117 points); without Clump 0.2 the strands line up in rows
  close up. The user then asked for
  Cinema 4D's / Substance Painter's way, and where an effect is taken from: mockup D (157's and the lead's pick now): an effect lies
  on the row it acts on and only there; a shelf of the six effects over the tree (click or drag) and a + on the row; drag moves,
  Ctrl + drag copies; a copy of the same kind replaces the one above on those locks. The lead's change to D: an effect added with
  + or the shelf over one of the same kind from above replaces it too (one rule), "Add on top instead" runs both.
  The user (2026-12-16): a right click on a row's cell adds what that cell holds, density on the Skin cell, an effect on the Guide
  cell. The + and the shelf follow the picked cell the same way; a right click on the name keeps the lock's own menu. For many
  effects (the user: "sau có 30 effect thì sao"): the add menu has a search field and groups by purpose (gather, length, strand
  shape, roughen), the shelf holds the pinned ones only, pinning built when there are more than about 8.
  `qc_metrics.py`'s crash is found and fixed (0e37188b, branch `claude/groom-empty-stack`): a slow loop cut by the timeout, and an
  exit that crashed after a whole report. It now shows a new Helen failing 8 checks with Clump 0.2 too (e.g. hair_base_06 112 strands,
  8 expected): hair or check at fault, not known yet.
  The user: "Làm cả hai". ◐ 157 on `claude/groom-empty-stack`: PR 1 the empty stack (D), then PR 2 strand width at root and
  tip per lock. The 8 failures are explained (157, `t231_empty_stack/note.md`): 2 the command lacked its reference, 2 old measures
  in the test scene, 1 the expected strand count in `lock_infos` (counts the lock's skin, the node grows on the root oval: ○ to
  fix), 2 hair_base_08's tight curl near its tip (known, open), 1 hair_bang_12 short of its mesh edge with Clump 0.2.
  PR 1 is draft #175 (86b7671f): pytest 3380 passed, old scenes keep their hair within the old build's own recook spread; part of
  the acceptance still runs. In the acceptance's `check` 14
  hair measures fail against 2 on the old build; 157 suspects the test (it adds Clump at Blend 1.0, an old groom had 0.2), rerun
  going: ◐ no merge before it. PR 2 is draft #176 (979cd582): Strand root / Strand tip in mm beside Density, right in the drawn
  strands, the publish and the shot cache on Helen. ✅ The lead's GUI check of both
  (2026-12-16, the user's "Cho mở test", a copy of Helen, t232_stack_gui): menus per cell, search, shelf, drop, replace, Add on
  top, copy, move, undo / redo and Strand root / tip are right, only the locks asked for change. ✅ 157 fixed the three findings
  (1ca49ef9 on #175, f56ffbbb on #176), seen again in Houdini by the lead. #175's `check`: 62 pass, 1 fails (uncovered 0.1007
  against 0.10, 0.1009 on the old build); the 12 new failures were the test's Clump at Blend 1.0. Not checked: a real mouse
  drag, a Karma render. ◐ A new Clump starts at Blend 0.2 (the user's pick, 2026-12-16: "0.2"; it was 1.0): built on #175 (65b657b1), #176 carries it (671b6d33); one stored without a blend still reads 1. `check` again 62 pass, 1 fails (uncovered 0.1007), no change. ✅ Merged on the user's "Merge cả hai" (2026-12-16): #175 c0e01903, #176 9501c30f; main = the tested head 671b6d33.

- **The user looks at Helen on main** (2026-12-16, "Mở bản mới"): Houdini with main 9501c30f on a copy, helen_user_176.hiplc
  (t233_user_main, port 8101); the old build's window stays open with the user's unsaved Random min 0.75 on All locks.
  Trạng thái: ✅ Karma test render done (below); ◐ the user's word on the look and on hair_base_08's Clump.
- **Karma test render of Helen** (the user, 2026-12-17: "Render thử"; headless, t242_karma): main 8c469161's code on a copy of
  the user's scene at rest, 60 locks measured again (hair_bang_01 kept: Measure again would drop its Section edits), 173,379
  strands at their own width (0.1 mm), written as USD curves by a test script, not by the tool's Publish; Karma Hair on
  Karma XPU, 1200 x 1500 at 256 spp: 58-100 s a picture. Six views and close-ups: the locks keep the card's shape,
  hair_base_06 is smooth, no bald patch but one. That one is hair_base_08: it alone holds its own Clump 1.0 (a lock override in
  the user's scene; every other lock reads 0.2), so it gathers in separate tufts, shows the scalp at the side and
  stands in tufts at the crown, white under the rim light; its tight tip (the open question above) is most likely the
  same. With every Clump at 0.2 the side gap is closed; the crown is closed at 0.2 too (seen 2026-12-17).
  Not a tool error. Not checked: the tool's Publish, a shot, motion, the lookdev's own material.
  Trạng thái: ✅ the user: "Đưa về 0.2" (2026-12-17). Set on mono_grooming in the open test window (t241, not saved): there the
  override had already moved into a Clump of its own on that lock; its Blend 1.0 -> 0.2, the only value changed.
- **A lighter made mesh on measured locks** (the user, 2026-12-17: "Giảm lưới", to the lead's about 24 sides a ring): the Mesh
  display and output gave Helen 343,808 faces (source 196,104). `section_rays` keeps the union of the rays every key needs
  (within 0.5 %), so a measured lock got 89-126 of 128 sides on each of its 49 rings; the hair and the rig mesh (12,200 faces)
  do not read it. Wanted: one set of about 24 rays a lock, sharp edges kept, hair unchanged.
  Trạng thái: ◐ 157 built it (e28774a1, claude/groom-mesh-lighter, no PR; merges cleanly): at most 24 sides a ring,
  Helen 343,808 -> 70,466 faces, Goat 403,885 -> 78,832; hair and rig mesh byte-identical, as much hair outside as before
  (11.9 %, 9.4-9.5 %). Open: `accept_mesh_root` `as_it_is` reads 0.0301 on hair_base_20 (limit 0.03; main 0.0276), root ring
  0.009 cm wider; a node measured and saved before was not tried.
  ◐ The user: "Sửa gốc trước" (2026-12-17, to lead 160): 157 fixes the root for every measured lock (limit and check unchanged) and tries
  a node saved with main's build, on the same branch. PR and merge wait for the user's word after its report.
  ✅ 157's be802db1 (2026-12-17): the corners' lean was uneven between rings; now even, lean 0.5 -> 0.65. hair_base_20 0.0277 as main, all
  61 locks pass, limit and check unchanged. Faces as before (70,466 / 78,832), hair outside 11.93 % / 9.38 % (main 11.92 / 9.43), Helen's
  hair and both rig meshes byte-identical (Goat's hair varies by 0.000006 cm between runs on main too). Helen saved with main's build opens
  light with no Measure again. A little worse: Goat's largest old-to-new distance 0.161 -> 0.191 cm (hair_top_13). ✅ #185 merged 56c76309 (the user: "Mở PR và merge", 2026-12-17); full pytest 3512 passed; not seen in Houdini.
- **The ramps of Helen's hand groom** (the user, 2026-12-17: "cho ramp và thickness ramp khớp với bản helen làm tóc thủ công";
  the lead took "ramp" as the Clump's Profile). Read from char_Helen_grooming_v007_ref (a copy, t243_ramps): every head hairgen is 0.1 mm
  with one Hair Profile = our preset Thick middle (within 0.002 mm of publish v006). Its 4.6 mm clump level has a Clump Profile a
  part, all B-spline: Hair_Back (0,1) (.161,1) (.607,1) (.863,1) (1,.181); Hair_Back_Upper (0,1) (.161,1) (.75,1) (.935,.703)
  (1,0); Hair_Bang, 7 of 8 locks, (0,.542) (.161,1) (.66,.828) (.789,.515) (1,0). Set in the open test window, not saved: Thickness on
  mono_grooming and mono_grooming_new; the profiles on mono_grooming only (hair_back, hair_bang, the rest as Back_Upper), the
  new node has no Clump. Rendered beside the hand groom: the ramps alone change little. What the hand groom has besides: clump
  at blend 1 in two or three levels (2.2 cm on the upper hair, 4.6 mm, 1.1 mm with stray rate 0.445 and curling), Frizz up to 4 mm, and random length
  0.9-1.02 on 12 of 33 back locks: its feathered tips against our blunt ones.
  Trạng thái: ✅ ramps set; ✅ clump levels, strays, frizz, random length and density (the user's "Làm tiếp",
  then "giảm density giống bản gốc", 2026-12-17), set on `mono_grooming` and `mono_grooming_new` in the test window, not saved.
  Density per group 724 (back) / 742 (base) / 809 (bang) hairs/cm2 instead of 1500: 85,111 strands against the hand
  groom's 85,145 (it was 173,379). One Clump effect a level, so each has its own stray and crossover: 2.2 cm on the
  bangs only, 4.6 mm, then 1.1 mm (stray 0.445). The hand groom's own blend of 1 is not copied: the tool's Hair Clump moved strands 4-10 times
  further at blend 1 (the hand groom blends its 4.6 mm level linearly) and opened gaps, so blends are 0.05-0.5, tuned on
  measured offsets, then lowered on hair_base where dark gaps showed; its 2.2 cm level was dropped there. Frizz is
  even along the strand: 0.9 mm measured on the back, 0.35 mm elsewhere (the 4 mm read before is a parameter, not the
  offset). 13 back locks have a second, loose layer in the hand groom: here a random length on that share of the strands.
  Still different: the back tips are less feathered than the hand groom's, a thin see-through strip at the side above the ear, and
  hair_bang_12 in `mono_grooming_new` keeps the user's own density of 500. Script: sandbox `t243_ramps/py/hand_stack.py`.
  Tip widths of the 20 back locks (the user: "đuôi hair back đang bị ép nhọn à?"; t241_axis/py/tipw.py): the source cards narrow
  there themselves (hair_back_06 4.5 -> 1.3 cm) and the made mesh, our hair and the hand groom follow them; Clump changes at most
  0.6 cm, no tip handle is set. Too narrow: hair_back_02 and hair_back_12, 2.9 cm at the tip against the card's 4.1 and the hand groom's 5.4 / 4.3.
  ✅ Back tips (the user: "Tỉa và nới", 2026-12-17, lead 160; t244_back_tips/py/back_tips.py), set on both nodes in the test window,
  not saved, one undo step for both. Cause: a lock's own Length replaces its group's, so in the 13 locks with a loose layer the other half
  of the strands had no random length. Now one random length a lock, fitted on where the hand groom's strands end (fit.py): back
  0.98-1, seven ranges by lock (hair_back_20 0.82-0.99, its median tip 8.3 cm short against the hand's 8.1; it was 0.4). The
  back's two clump levels rise to blend 0.35 / 0.3 at the ends by a ramp from 65 % of the strand (0.05 / 0.11 before it, as it was):
  0.8 opened gaps. Tip width 0.85 on hair_back_02 (2.9 -> 5.1 cm), 0.7 on hair_back_12 (2.9 -> 4.0). Strand count as before, no
  node errors. Known: both are 1.7-2.6 cm wider than the hand groom at 80 % of their length; the hand groom's tufts are still crisper.
  Seen in Karma stills on the rest pose (a headless copy) and in the window's viewport.
- **The made mesh's tip against the source's** (the user, 2026-12-17, two wireframes: "đuôi mesh gốc và đuôi mesh gen đang trông ntn", "xem
  lưới ấy"; t244_back_tips/py/meshtip.py, wire.py, work/wire_tips.png). The source's back cards end on a long slant running to a
  point at one side, their loops bending along it. Ours has straight rings across the spine, few of them there: the slant becomes steps, rings
  cross each other (hair_back_02 / 04 / 12), and hair_back_20, the user's picture, ends in a square stub. Over the last 18 % of the length,
  farthest source point from the made mesh 1.0-1.7 cm on the slanted locks (01 and 13 0.7-0.9), 0.5-0.8 on the pointed ones; bangs and base
  mostly under 0.4. Not looked into: hair_bang_16 1.9, hair_base_15 2.9 (the check's own pairing not ruled out). The lead's Tip width
  on 02 / 12 made it worse: the mesh stands 4.0 / 3.2 cm off the card (1.1 before) as a wide box, the hair 4.3 / 3.3 (3.1 / 2.1): a tip
  width opens both sides, the card has hair on one. Trạng thái: ✅ 161 (claude/groom-mesh-tip-slant, the user: "Mở session", 2026-12-17):
  rings that follow the slant, the hair with them. Built, 2e472f97, pushed, no PR; the lead read the diff and the wireframes
  (t245_mesh_tip/grabs/sheet1-3.png). 161's numbers: 12 Helen locks change, farthest source point 0.6-1.7 -> 0.3-0.6 cm,
  crossing rings 5 -> 0 locks, same faces and strands; a lock measured before needs Measure again. hair_bang_16 / hair_base_15 were
  the lead's wrong pairing (0.1 / 0.2 cm). Open: Goat hair_neck_19 / 21 fold through themselves above the tip, as before but
  deeper (0.15 -> 0.58, 0.07 -> 0.16 cm); hair outside the made mesh 12.15 -> 12.49 % Helen, 7.64 -> 7.81 % Goat (outside the
  CARD it fell); Tip width 0 on hair_back_11 0.06 -> 0.65 cm; the rig mesh keeps its square tip. Not seen in the GUI. The lead ran pytest on it: 3522 passed, 14
  skipped. ◐ 161 fixes the two neck locks before the merge (the user: "Sửa cổ Goat trước", 2026-12-17). Done in 0e6a99e0
  (pushed, no PR): the rings on the card start before a bend tighter than the lock is wide. Self-crossing, main / 2e472f97 / now: neck_19
  0.15 / 0.58 / 0.07 cm (clean at Lock thickness 1; the scene has 1.56), neck_21 0.07 / 0.16 / 0; Goat locks crossing 14 / 13 / 10;
  Helen's records unchanged. The lead saw fold_hair_neck_19 / 21.png: 21 smooth, 19 a thin crease inside. Left: thickness 1.8 on
  neck_21 is worse than main (0.45 against 0.26); 9 other Goat locks cross as on main. ✅ #187 merged acd47f5d (the user:
  "ok", 2026-12-17, to opening the PR and merging; pytest 3526 passed). ◐ The user's look in Houdini, before the
  next release ("Mở Houdini", "mở file helen đã chỉnh giống file gốc"): t246_tip_look, main acd47f5d, port 8102, a copy of the
  saved test scene with the 20 back locks measured again; the slanted ends of the made mesh show right there. ◐ 161 built
  2c658121 (claude/groom-slant-guide, t248_slant_guide; the lead saw the pictures; guide 42 -> 16 degrees on hair_back_08, no
  strand crosses; Measure again needed; left: hair_back_13's mesh crosses itself 0.14 cm at its last ring, Goat hair_neck_19 0.26
  at thickness 1.56; not looked at in Houdini yet, no PR): the guide and the strands at slanted ends (the user, 2026-12-17: "cuối lọn
  hair_back_08 sai, có 1 lọn vắt ngang, có vẻ sai từ phần guide"): the guide turns 42 and 38 degrees near its end and 51 strands
  cross; the same to 0.0 cm before #187, which changed only the mesh there; the 9 hair_back locks with rails and tip rings have
  a hooked guide. ◐ 162 built a5f523b4 (claude/groom-rename-lock; not tried in a real Houdini, no PR; with 161's branch: pytest 3579
  passed, no conflicts): rename a lock in the LOCKS tree (the user: "chưa có rename lock à",
  then "ok bắt đầu ss mới đi, với đổi tên lock thì thêm thao tác click double"): double-click on its name, F2, right click.
  Also there: a click on a row's name clears the picked Skin / Guide cell (the user: "click vào tên lọn thì deselect cell"). ✅ Those two widths taken back in the open
  test scene on both nodes, the feathering kept (the user: "Trả lại", 2026-12-17); the scene is saved
  ("Lưu scene"; the file before it is t241_axis/work/helen_axis_before_save_1217.hiplc).
- **SHELLS and the LOCKS shelf off** (the user, 2026-12-16: "tắt shell và lock shelf"): both off by default, two items in the
  Display menu bring them back (panel prefs); a node that holds shells shows the section anyway; Add cap / Add sheet go in the
  Tools menu. This changes mockup D's shelf: effects come from the + and the right click. Hidden by hand in the user's open
  window. Trạng thái: ◐ 157 (claude/groom-hide-shelf).
- **The lock's hair follows a handle drag** (the user, 2026-12-16): now a drag moves a yellow preview (the spine, some tens of
  strands, the lock's outline) and the hair stays until the release; "Live hair while dragging" sits in the right-click menu
  under Handles and falloff ("bất tiện"). Picked as a trial: "thử A đi. vậy thì ko cần preview Khối bao của lọn": the lock's own
  cached strands are carried along in their colour, no toggle, no cook; the outline goes where hair is shown (Mesh and Guide
  display keep it). If it does not run smoothly: B, Live hair as a button beside Shade. Trạng thái: ◐ 157 builds it
  (claude/groom-drag-hair). Measured headless (157's numbers): hair_back_01, 6,870 strands, 10 ms a tick; 5 locks 40 ms and 20
  locks 155 ms, so they are thinned to 1 in 3 / 1 in 10; hiding the old hair 4-7 ms. Carried against released hair: under 0.1 cm
  mean at the tip of hair_back_01, the root handle 0.5-1.2 cm off. The viewport's draw waits for a GUI test.
  Draft #178 (5c0dc6a2); the shelf is draft #177 (b4ed7afb). ◐ First GUI run of #178 (the user's "Được, mở đi", t234_drag_gui):
  one lock follows the hand, 15 ms a tick and 34 ms a draw (readback in it); it stopped at the second lock on a cook error.
  157 looks into that, the colour jump at press and release, the old hair left under with X on, and the release's time. ○ #177
  not yet seen in Houdini. ◐ Fixed in 2b7d1d11: a lock being edited whose hair is shown has no yellow hull any more (one colour
  through the drag), X on hides the old hair (~0.4 GB more RAM), 150k points a tick (back_01 1 in 2, 5 locks 1 in 7, 20 locks
  1 in 27); the stop was the script's timer inside a cook (157's finding). ✅ Second GUI run ("Cho mở test", t234 / t235):
  one lock 10 ms a frame in all, 5 locks 17, 20 locks 34; released hair in place. ✅ #177 seen: both off, the menus work;
  merged 354eefe3 ("Merge #177"). Houdini crashed in libFUSE.dll at the end of both measuring runs (numbers complete):
  157 finds the script's `os._exit` (the same crash on 12-11, before this code); changed in 11933447. ◐ #178 at 11933447: one
  strand of zero length stays so the others should not fade, 250k up to 5 locks. ✅ Seen in the GUI (third run, main + 11933447,
  t235): one bang lock, back_01 and 5 locks keep every other lock's look through the drag, released hair as dragged, a normal
  close after it without a crash. ✅ #178 merged 51f06d9d ("Merge #178", after a window
  opened for the user to try the drag).
  ◐ 157: the other locks fade while a lock is dragged; up to 5 locks get 250k points (one lock keeps every strand).
- 2026-12-16, strand thickness ramp. The user asked if the strands are as thick as old Helen's. Measured: old groom v006 0.05 mm root, 0.1 mm in the
  middle, 0.01 tip, 85,145 strands; new Helen 0.05 / 0.049 / 0, 173,233 strands. Root + tip cannot thicken the middle. The user: "ramp thickness giống
  hairgen đi": Thickness (mm) x a ramp replaces Strand root / Strand tip. Points a strand: node > Advanced > Strand segment (cm), whole head, never under
  33. ✅ Built, draft #179 (beb9bbfa): presets Taper to a point / Thick middle / Even; 157's report: within 0.0023 mm of old
  Helen's Hair_Back, no strand moves, pytest 3447. Not seen in Houdini.
  The user: "ramp ko làm giống hệ thống ramp của houdini đc à", then "Làm giống hệt": our own widget with all seven bases, the point
  fields and presets of Houdini's ramp, hou.Ramp's curve (not Houdini's widget embedded: one ramp a node against one a lock).
  Thickness in #179 first, then the effects' ramps in a stacked PR. #179 at 3a875511 has it (157's report: 930 ramps within
  9e-5 of a real ramp, coincident points up to 4.4e-4, pytest 3475; no gallery, value ladder or keyframes). The three preset
  buttons over the ramp go, presets only in the gear menu as Houdini's ("Bỏ ba nút"). ✅ Done in 0f81be6d. Trạng thái: ◐ 157 the effects' ramps; ◐ #179 seen in Houdini
  2026-12-16 ("Cho mở test", t237, 0f81be6d): the ramp draws, presets and a point drag work on the widget, but nothing reaches the hair:
  `set_strand_ramp` / `reset_strand_ramp` are never wired in controller.py's `ui.on` list (the tests call the controller directly).
  Sent to 157. Node side headless: five ramps x 4, widths as drawn (Thick middle 0.05 / 0.098 / 0.01 mm), 173,233 strands, none moved,
  no errors. The test Houdini then crashed: the lead's script read prims from a timer during a cook, not the tool. Left: the
  GUI run again on the fixed build (undo, reset, inheritance, pictures), on a new yes. 157 fixed the
  wiring in a1622f5e with a test that scans every event the panel fires (157's report: pytest 3477). The scan confirms four dead Shell
  controls, on main too: Add sheet, Mirror X, Make symmetric, Part (○ not fixed, the user's call). ✅ GUI again on a1622f5e ("Cho mở
  test", 8102, 173,233 strands): presets, a point drag, undo, redo, a typed value, interpolation, add / remove a point, reverse, the group's and a
  lock's own ramp and Reset at the three levels all reach the widths; no strand moves, no node errors, no crash. The window is left open
  for the user. ✅ "Merge #179": in main as 2126fdf3.
  Trạng thái: ◐ #180 (402ff1d5, draft, on main: the effects' ramps and Clump's Profile; stored ramps the same strands, 157's report):
  ✅ seen in Houdini (t238, 8103, left open): Frizz's ramp and Clump's Profile right, Off / Default back to the exact start, no
  errors. Clump's "Ramp along the strand" moves nothing, on main too. ✅ Fixed in #180 (ba4b989c): Clump's nodes never read the ramp; each point now goes back towards its
  place before Clump by 1 - the ramp. The lead's check headless: ramp 0 = opacity 0, ramp 1 = no ramp, half = half way, no errors.
  Seen in Houdini too (8104, #180 + #182): the ramp moves
  the locks, undo, Off back to the exact start. ✅ "Merge cả hai": #180 in main as a639aa4e.
- 2026-12-16, a pick stalls. The user: "khi chọn 1 lọn load bị hơi khựng, là do load UI à". Read in their window: `hair_packed` 515 ms at its last cook (the
  see-through look remakes the whole head's display), mouse handlers ~40 ms, the panel's part not measured. The user: "Sửa sau ramp": measure,
  then only the locks entering and leaving the focus. ✅ 159 measured ("cho 1 ss đo luôn"; headless, 52ae928d, note
  159_pick_stall.md): a pick costs the panel 130-145 ms and the node 6-35; 85 of it is the Side row reading 2,992 guide points one by one
  (`grooming_rig.py:125`; read in bulk 1.1 ms, same results); clearing a pick 350-435 ms, the whole head merged again. The 515 ms was not
  reproduced. ✅ In the GUI too (the user to 159: "chạy thử gui", 0cf7bc7f), click to still picture, medians: none -> lock 706 ms, A -> B 388,
  clearing 854, in the viewport 977 / 427; with the Side row fixed still 330-550: 220-490 ms pass after Python is done, not yet split.
  157 split it headless (157_pick_draw_split.md): every pick makes the
  viewport load all 61 locks again, ~150 ms on Helen, though two change; 55 (A -> B) to 150-300 ms (first pick, clearing) still unexplained, the GUI
  not proven the same. #181 (e39d9f6f, draft): the Side row in bulk (81 -> 2 ms), Properties filled once, X on keeps the merged groom (lock to lock
  415 -> 28 ms); the same picture by 157's check. ✅ GUI, #180 + #181 (the user's "Ok", t_157_pick_draw/run3, medians, press to the last
  picture): lock to lock 240 ms (87 written by script, 112 with the panel hidden), none -> lock 605 (334 hidden), clearing 834 (804). So lock to lock
  is the panel's own click, ~130-150 ms; the other locks in a display that stands still would save only ~45 ms of it: not worth building now. Clearing
  is the cook (422-527 ms: the whole head merged again), which +390 MB would keep. Trạng thái: ✅ "Merge #181": in main as 8f01121d; ◐ #182 (83867baa,
  draft; headless A -> B 78 -> 18 ms, the kept page the same as a rebuilt one by 157's test; ✅ in the GUI, run4, press to the last picture: lock to lock 240 -> 182 ms, its click
  110 -> 39; the frozen picture alone took 120 that run against 88 before, so the machine was slower; none -> lock 431, clearing 817, as before; eight kinds
  of lock show the same page kept, rebuilt and gone back to, no errors; ✅ in main as 92b35fa9 ("Merge cả hai"; main's tree = the tree tested in Houdini)), the panel's click (157_click_profile.md: the Properties page rebuilt ~45 ms on 36 of 61 picks, the groom data read four times 16 ms,
  'Outside root area' 10 ms; its estimate for lock to lock in the GUI after: 115-135 ms); none -> lock is 410-440 ms, not 605 (the script counted a later
  event); ◐ 157 keeps the merged groom with X off for
  clearing a pick (the user, 2026-12-17: "Dùng thêm RAM", about +390 MB on Helen). #183 (6d1f23f5, draft): headless
  371 -> 23 ms, 400 MB kept, the same bytes in 101 states (157's report); ✅ in the GUI (run5, and main right after it, run6): clearing
  771 -> 369 ms with the panel open, 716 -> 375 with its poll stopped; the pictures are the same; the strands the same
  as main's in 11 states of the lead's own (edits, hide, 25 picks), memory no higher there. ✅ in main as 9e8ffce1 ("Làm cả
  hai"). Seen on main too: opening one scene twice moves a few strand points by up to 0.03 mm
  (hair_base_05 the most; about ten others by 0.0002 mm), so two sessions are not byte-identical.
- **The user's check on a new node (2026-12-17):** ✅ 157: (1) hair_base_06's Mesh breaks two thirds down: Measured's
  width axis turns ~35 degrees in one step where the lock is near round (12 locks over 15; notes
  `105_section_axis_jump.md`); (2) a new node's display is Hair, not Hair preview ("nên để hair là mặc định đi"). #184 (4411eec6,
  draft): hair_base_06 35 -> 14 degrees a step, smooth in Mesh, Hair and the rig mesh; locks over 15 degrees Helen
  12 -> 4, the Goat 23 -> 6 (157; the lead measured Helen again: 4). hair_back_04's hair now follows the card's edge, its
  mesh tip is bumpier. A measured node needs Measure again. ✅ in the GUI with main (t241, 8101): Detect, Measure,
  hair_base_06 smooth in Mesh, Hair on a new node, Measure again on the saved node, no errors. ✅ in main as 8c469161
  ("Merge #184").
