# Crowd USD publish (Blender add-on, FX department)

Code: `tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/crowd_usd_cache.py` (pxr only: paths, names,
axes, the stage) and `crowd_usd_ops.py` (Blender side: operator `wm.mono_fx_publish_crowd_usd`, panel).
Tests: `tests/test_crowd_usd_cache.py` (stage tests need pxr: run with hython).

## Decision: a PointInstancer, not File > Export > USD (2026-11-25)

A crowd is Geometry Nodes schools (Instance on Points). Each instance swaps prototype (a pose
`p###`) per frame. `File > Export > USD` with animation writes a **new prim per frame**, each with one
time sample and no visibility, so the stage holds every frame's fish at once. sh011
(`sh011_crowd_v003.blend`): 34,022 prims, 22,305 meshes, 61 frames' fish showing together. Realizing
the instances first only makes more meshes; the Publish Asset tool refuses the file (it takes only
`01_assets`).

The publish is what a crowd is in USD:

```
/_protos            class prim; every pose exported once (mesh, material, UV), no transform
/_materials         the materials those poses use
/Geo/<School>       PointInstancer: ids, positions, orientations, scales, protoIndices per frame
/Geo/<School>/Prototypes/pNNN   internal references to /_protos/pNNN
```

sh011 result: 1,485 prims (1,428 meshes), 756 fish at frame 27, 55 MB, frames 0-60 at 30 fps.
Positions, ids and protoIndices at frames 0, 27 and 60 equal the first hand-run script's file
(orientations differ only in half-float noise).

## How it runs

1. Selected meshes with a Geo Nodes modifier are the schools (hidden ones are not selectable: select them
   first). Scene frame range and fps are the publish's.
2. Per frame, `depsgraph.object_instances`: persistent id, prototype object, world matrix.
3. The poses go through Blender's `wm.usd_export` once, from a temporary collection
   (`tmp_protos_export`, removed after; the pose collections are hidden and locked, so
   `selected_objects_only` cannot be used). Preview Surface, textures NEW, `merge_parent_xform`.
4. `crowd_usd_cache.compose`: poses copied under `/_protos` with their xformOps removed, Blender Z-up to
   USD Y-up `(x, y, z) -> (x, z, -y)`, one time sample per frame.
5. Written to a temp folder, then copied to `<dept>/publish/vNNN/<name>_publish.usd` + `textures/`.

Paths come from the work file: `<dept>/blender/work/<name>_vNNN.blend` ->
`<dept>/publish/vNNN/<name>_publish.usd`. Anything else gets a plain error (no version, not under
`blender/work`, unsaved). Overwrite is a checkbox in the confirm box, shown only when the file exists; the old file is
kept as `.usd.bak`. The panel is the FX department (`NN_fx` in the path, `department.py`).

## Rules kept

- The open file is never changed: no Realize Instances node, the temp collection goes, the frame is put back.
- A school with no instance in the range is left out (said in the result); two objects whose USD names
  collide are refused; mirrored matrices (det < 0) are reported.
- Not checked yet: the publish rendered in Karma, and loaded with the MonoFX Loader (it has no crowd part).
