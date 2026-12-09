# Loop Open v0.1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Model-department tool in the Blender add-on that builds a curve rig on a selected edge loop (eye, mouth),
opens / closes / reshapes it, and saves the shape as a shape key.

**Architecture:** bpy-free geometry in `loop_open_logic.py` (pytest), a Geometry Nodes group built from Python in
`loop_open_nodes.py`, operators + the Model > Shape tab in `loop_open.py`. The rig = a Bezier curve hooked to empties
+ a pivot empty + a GN modifier at the top of the mesh's stack; the shape key comes from
`object.modifier_apply_as_shapekey(keep_modifier=True)`.

**Tech Stack:** Blender 5.2 Python (bpy, bmesh, mathutils), numpy in the logic module, pytest, Blender `-b` acceptance
scripts.

**Spec:** `docs/plans/loop_open_v0_1.md`

## Global Constraints

- Add-on: `tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/` (A below). Blender 5.2 (`bl_info` 5.0+).
- `loop_open_logic.py` imports no bpy / mathutils (tests load it by file path like
  `tests/test_monofx_blender_publish_paths.py`).
- `draw()` never writes scene or object properties.
- Names: node group `MonoFX Loop Open`; modifier `MonoFX Loop Open <rig>`; attributes `mfx_lo_<rig>_t`,
  `mfx_lo_<rig>_rest`; collection `MonoFX_LoopRig` with a child `<rig>` per rig.
- Defaults: Controls per side 3 (1-7); Meet 0.3 for a closed loop, 0.5 for a half loop; Radius 0.5 x loop width;
  Slide on sphere on for a closed loop, off for a half loop; mirror tolerance max(merge distance, 1e-4).
- The base mesh's vertex positions and topology never change; each button is one undo step.
- Python writes use `newline="\n"`; files stay LF.

## Review Focus

- A mesh that already has shape keys with non-zero values: the saved key must hold only this rig's change (Task 3
  test `other keys muted`).
- An object with a non-identity transform (rotated, scaled head): controls, pivot and the mirror plane are in the
  mesh's local space (Task 3 builds the test sphere rotated 30 deg and scaled 2).
- Selection that is not one loop (two loops, an open loop off the mirror plane, a single edge): a clear refusal,
  nothing created (Task 1 refusal tests; Task 3 checks no object was added).
- A second rig on the same mesh, and Remove of one of them: the other keeps working (Task 3 builds two).
- A model publish with a rig left on is refused (Task 4 test).

---

### Task 1: Loop geometry (`loop_open_logic.py`)

**Files:**
- Create: `A/loop_open_logic.py`
- Test: `tests/test_loop_open_logic.py`

**Interfaces:**
- Produces (all positions are `np.ndarray` (N, 3) float64, mesh local space):
  - `class LoopError(ValueError)`
  - `order_loop(sel_verts: list[int], sel_edges: list[tuple[int, int]]) -> tuple[list[int], bool]` — vertex indices
    in loop order and `closed`. Refuses (LoopError) with no verts, a vertex with > 2 selected edges, or several pieces.
  - `@dataclass(frozen=True) class Mirror: axis: int; origin: float; tol: float`
  - `check_open_ends(pos: np.ndarray, closed: bool, mirror: Mirror | None) -> None` — raises LoopError
    "Select one closed loop, or a half loop ending on the Mirror plane" when open and not both ends on the plane.
  - `@dataclass(frozen=True) class LoopFrame: order: list[int]; closed: bool; t: np.ndarray; corner_a: int;
    corner_b: int | None; width: float`
  - `loop_frame(order: list[int], pos: np.ndarray, closed: bool, mirror: Mirror | None) -> LoopFrame` — corners,
    side split, `t` by arc length (spec "Build" step 2 and "Half meshes"); open loops are re-ordered to start at the
    upper end. `width` = corner A to corner B, or 2 x corner A's distance to the plane for a half loop.
  - `control_ts(closed: bool, k: int) -> np.ndarray` — closed: `2 + 2k` even values in [0, 1) starting at 0;
    open: `3 + 2k` values from 0 to 1 with 0.5 included.
  - `control_pairs(closed: bool, k: int) -> list[tuple[int, int]]` — (side 1 index, side 2 index) into
    `control_ts`, ordered from corner A; corners and open ends are in no pair.
  - `fit_sphere(points: np.ndarray) -> tuple[np.ndarray, float]` — least-squares centre and radius.
  - `close_positions(ctrl: np.ndarray, pairs, meet: float, pivot: np.ndarray | None) -> np.ndarray` — each pair
    moves to `lerp(side2, side1, meet)`; with a pivot, slerp of directions from the pivot and lerp of distances.
  - `default_rig_name(center_x: float, existing: set[str]) -> str` — `Loop_L` (x > 1e-4), `Loop_R`, `Loop_C`,
    then Blender-style `.001`.
  - `shape_key_name(rig: str, state: str, existing: set[str]) -> str` — `<rig>_close` / `_open` / `_shape`.

- [ ] **Step 1: Write the failing tests**

```python
def test_order_closed_loop():            # 8-gon given shuffled edges -> cyclic order, closed True
def test_order_refuses_branch():         # a vertex with 3 selected edges -> LoopError
def test_order_refuses_two_loops():      # two separate squares -> LoopError
def test_half_loop_needs_mirror_plane(): # open arc with ends at x=0 passes with Mirror(0, 0.0, 1e-4); ends at x=0.01 raise
def test_open_without_mirror_refused():  # open arc, mirror None -> LoopError
def test_frame_eye():                    # ellipse 2 x 1 in XZ: corners at x=+-1, side 1 has z>0, t[corner_a]==0, t[corner_b]==0.5, width==2
def test_frame_half_mouth():             # half ellipse x in [0,1]: t starts 0 at upper end (z>0), corner_a at x=1 has t==0.5, width==2
def test_control_ts_counts():            # closed k=3 -> 8 values, open k=3 -> 9 values incl. 0, 0.5, 1
def test_pairs_mirror_across_corners():  # closed k=3: 3 pairs, each pair's t's sum to 1.0 (mod 1)
def test_fit_sphere():                   # 200 noisy points on r=1.5 at (1,2,3) -> centre within 1e-2, r within 1e-2
def test_close_meet_linear():            # pair (0,0,1),(0,0,-1), meet 0.3 -> both at z=-0.4
def test_close_on_sphere_keeps_radius(): # same pair on a unit sphere around origin with pivot -> results have |p|==1
def test_default_names():                # x=0.5 -> Loop_L; existing {Loop_L} -> Loop_L.001; x=0 -> Loop_C
```

- [ ] **Step 2: Run** `python -m pytest tests/test_loop_open_logic.py -q` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement** the interfaces above. Main axis = first PCA component of the loop points; "up" = the
  component normal to it and to the loop's plane normal, sign chosen so that +z of the object is up when it is not
  nearly parallel to the main axis.
- [ ] **Step 4: Run** the tests — Expected: all pass.
- [ ] **Step 5: Commit** `feat(blender): loop open geometry`.

### Task 2: Node group (`loop_open_nodes.py`)

**Files:**
- Create: `A/loop_open_nodes.py`
- Test: `tests/blender/accept_loop_open.py` (started here, grown in Task 3)

**Interfaces:**
- Produces: `ensure_node_group() -> bpy.types.GeometryNodeTree` (finds `MonoFX Loop Open` with custom prop
  `monofx_version == NODES_VERSION`, else builds / rebuilds it). Group inputs, in this order:
  Geometry, Curve (Object), T Attribute (String), Rest Attribute (String), Radius (Float), Slide on Sphere (Bool),
  Pivot (Object), Mirror Axis (Int, -1 none), Mirror Origin (Float).
- Behaviour (spec "Node group", "Pivot", "Half meshes"): loop vertices are those with `t >= 0`;
  `d = sample_curve(curve, t, factor mode) - rest` (curve transformed into the mesh's space with Object Info
  Relative); others take the nearest loop vertex's `d` times `smoothstep(1 - dist / Radius)`, `dist` from Shortest
  Edge Paths (end vertices = loop, cost = edge length), only for vertices within Radius in space (a cut first);
  with Slide on Sphere, `p' = pivot + normalize(p + d - pivot) * |p - pivot|`; a vertex with
  `|p[axis] - origin| < 1e-4` keeps `p[axis]`.

- [ ] **Step 1: Write the acceptance part** in `tests/blender/accept_loop_open.py` (same shape as
  `tests/blender/accept_rig_instances.py`: `check(name, ok, detail)`, exit 1 on any FAIL): a UV sphere (64 x 32),
  attributes and the modifier set by hand with a straight curve copy of the loop; checks `rest unchanged`
  (evaluated positions == base within 1e-5 with the curve at rest) and `moves within radius` (move one curve point
  0.1: loop vertex moves ~0.1, a vertex past Radius along the surface moves < 1e-6).
- [ ] **Step 2: Run** `"C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" -b --factory-startup
  --python-exit-code 1 --python tests/blender/accept_loop_open.py -- <scratch dir>` — Expected: FAIL (no module).
- [ ] **Step 3: Implement** `ensure_node_group`.
- [ ] **Step 4: Run** again — Expected: the two checks PASS. Also time one evaluation on a 200k-vertex subdivided
  sphere and print it (expect < 0.2 s; if not, report before going on).
- [ ] **Step 5: Commit** `feat(blender): loop open node group`.

### Task 3: Operators (`loop_open.py`)

**Files:**
- Create: `A/loop_open.py`
- Test: `tests/blender/accept_loop_open.py`

**Interfaces:**
- Consumes: Task 1 functions, `loop_open_nodes.ensure_node_group()`.
- Produces: operators (`bl_options = {"REGISTER", "UNDO"}`), `classes: tuple`, `draw_loop_open_tab(layout, context)`
  (used by Task 4), `find_rigs(obj) -> list[str]`, `has_any_rig(scene) -> list[str]` (mesh names with a rig):
  - `mesh.monofx_loop_open_build` (props `rig_name: str`, `controls_per_side: int` 1-7 default 3) — Edit Mode,
    active mesh; a second selected object = eyeball, its origin is the pivot, else `fit_sphere` of the loop and
    the two rings of vertices around it (bmesh neighbours, two steps). Reads selection with bmesh, finds a
    Mirror modifier (`use_axis` first true axis, `mirror_object`, `merge_threshold`), builds the curve + empties
    (each storing its rest local position in custom prop `monofx_rest`), pivot, attributes, modifier moved to index 0,
    stores rig settings on the modifier's custom props (`monofx_closed`, `monofx_meet`, `monofx_pairs`).
    End controls of a half loop get `lock_location[axis] = True`.
  - `object.monofx_loop_open_close` / `_open` (prop `rig: str`) — moves empties with `close_positions` / back to
    `monofx_rest`; records `monofx_state` = "close" / "open" on the modifier.
  - `object.monofx_loop_open_save_shape` (props `rig`, `key_name`) — adds Basis if none, sets other keys' values to
    0 and back after, `modifier_apply_as_shapekey(keep_modifier=True, modifier=<name>)`, renames the new key, value 0.
  - `object.monofx_loop_open_remove` (prop `rig`) — deletes the rig's collection objects, collection, modifier and
    both attributes.

- [ ] **Step 1: Grow the acceptance script** with checks: `build closed` (sphere rotated 30 deg, scale 2, an eye-like
  ring selected: 8 empties + pivot made, modifier at index 0, evaluated == base); `close keeps on sphere` (after
  Close, every moved loop vertex's distance to the pivot equals its rest distance within 1e-4); `save shape`
  (key `Loop_L_close` exists, Basis == original positions, the key differs only within Radius along the surface);
  `other keys muted` (a pre-existing key at value 1 is back at 1 and the new key does not contain its offset);
  `two rigs` (a second ring, Remove the first: second still deforms, first's objects, modifier and attributes gone,
  keys stay); `refusal` (two rings selected: CANCELLED and no new object); `half mouth` (half sphere with Mirror X,
  open arc ending at x=0: build succeeds, after Close the end empties have x == 0, every vertex with x == 0 in the
  key keeps x == 0).
- [ ] **Step 2: Run** the script — Expected: new checks FAIL.
- [ ] **Step 3: Implement** the operators.
- [ ] **Step 4: Run** — Expected: every check PASS.
- [ ] **Step 5: Commit** `feat(blender): loop open operators`.

### Task 4: Tab, registration, publish guard, docs

**Files:**
- Modify: `A/preferences.py` (`ui_model_tab` items: add `("SHAPE", "Shape", "Loop Open: open / close loops, save shape keys")` after `"PREP"`)
- Modify: `A/__init__.py` (`MONOFX_PT_model.draw`: `elif prefs.ui_model_tab == "SHAPE": loop_open.draw_loop_open_tab(...)`;
  add `loop_open.classes` to registration; `MONOFX_OT_publish_usd.invoke` and `_execute_publish_usd` refuse when
  `loop_open.has_any_rig(scene)` with "Remove the Loop Open rig on <mesh> (its shape keys stay)")
- Modify: `CLAUDE.md` (one section pointing at the spec), `docs/changelog.md` (`## [Unreleased]`)
- Test: `tests/blender/accept_loop_open.py`, `tests/test_loop_open_logic.py`

**Interfaces:**
- Consumes: `loop_open.classes`, `draw_loop_open_tab`, `has_any_rig`.

- [ ] **Step 1: Add check** `publish refused` to the acceptance script: with a rig on, `bpy.ops.wm.mono_fx_usd_publish('EXEC_DEFAULT')`
  returns CANCELLED and writes no file; after Remove the refusal is gone (the publish may then fail for other
  reasons in the test scene: only the loop-rig message is checked).
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** the tab (layout as in the spec's panel sketch; the rig list per active mesh; Meet,
  Radius and Slide on sphere drawn from the modifier's inputs / custom props), registration and the guard; the
  CLAUDE.md section and changelog line.
- [ ] **Step 4: Run** the acceptance script and `python -m pytest tests -q` — Expected: all pass. Open Blender 5.2
  with the add-on from this checkout, take a screenshot of the Shape tab with one rig, check it at the sidebar's
  narrow width.
- [ ] **Step 5: Commit** `feat(blender): Model > Shape tab for Loop Open`.
