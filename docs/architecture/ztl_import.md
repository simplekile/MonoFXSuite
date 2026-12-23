# ZTL import (Blender add-on)

Drop a ZBrush `.ztl` on the 3D View or the Outliner and pick subtools on the model, or File > Import > ZBrush
Tool for all of them: they become meshes, without ZBrush. Code in
`tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/`:

- `ztl_reader.py`: the format and the decoder, no bpy. The add-on imports it for the headers (`scan`, no
  numpy); it also runs as a script in processes of its own to decode.
- `ztl_import.py`: file handler, File > Import, job, mesh building, previews.
- `ztl_pick.py`: picking on the model: settings, the bar in the view, the label at the cursor, the panel.

Checks: `tests/test_ztl_reader.py` (files written by `tests/ztl_sample.py`, no client data);
`tests/blender/accept_ztl_import.py <out> [<file.ztl> [faces | preview]]` in Blender `-b`;
`tests/blender/accept_ztl_drop_gui.py <out> [<file.ztl> [pick]]` in a window: a real OLE drop on it,
clicks on the model and the bar, Esc, undo, without the mouse or the focus
(`--enable-event-simulate --no-window-focus`).

## What comes in

| ZBrush | Blender |
|---|---|
| Subtool | object, named after the subtool, in a collection named after the file |
| Subdivision level | the highest with at most Detail faces; `zbrush_level` on the object says `5/6` |
| Polypaint | colour attribute `Col` + one material `ZTL_Polypaint`; unpainted (exact black) is grey 200 |
| UVs | `UVMap`, as stored (Flip V in the options), straight between corners on higher levels |
| Polygroups | Face Sets, when the subtool has more than one |

Not read: textures, masks, layers, morph targets, creases, ZBrush materials, and whether a subtool is
hidden (all of them come in, reference planes too). A lower level is the first vertices of the highest
one, not the shape ZBrush kept for that level. There is no real-world size in the file: Scale is 0.1.

## Picking subtools on the model

A drop asks nothing (the user's pick of two mockups, 2026-12-23: a dialog first, then a panel and a second
dialog, was confusing). Every subtool comes in as a light preview, see-through, and the 3D View frames them. A
selected one turns orange. The bar at the bottom of the view says what is selected and imports it; an imported
subtool stands there solid in its preview's place, and the rest stays to pick from until **Done**.

| Bar | Nothing selected | Selected | After an import |
|---|---|---|---|
| Says | Click the subtools you need | 3 subtools, 0.1 M faces | 3 imported, 117 left |
| Import | Import All 120 | **Import 3** | off until more is selected |
| Last button | Cancel | Cancel, or Done after an import | **Done** |

- The first button shows Detail and opens the options (Detail, Reduce, Scale, Flip V), the same panel as in
  the sidebar (MonoFX > ZBrush Subtools). Scale moves the previews at once and is fixed after the first import.
- The label at the cursor says what the subtool under it would weigh.
- Selecting is Blender's own: click, Shift+click, box, Outliner; H hides what is in the way, and Import All takes
  only what shows. After an import nothing is selected, so an Import cannot take the rest by accident.
- **By eye, not by a list of names**: names are often `temp_01`, `a2_12`, `10` (98 of 120 in 50615), while
  every part is easy to know at its lowest level.
- A preview is the lowest level. A subtool without lower levels can still have millions of faces: over 1.5
  times `PREVIEW_FACES` (25 K) it is `reduced` (vertices clustered on a grid), to look at only. There are few
  such ones (5 of 202 subtools held 3.8 of 4.0 M faces). Measured in background Blenders: 202 subtools
  298 K faces, 120 / 274 K, 89 / 210 K, each 0.28 GB. In a window 120 subtools (0.6 GB file) show after 4 to 7 s,
  and three of them import in 1 s.
- The same subtool imported for real comes in whole, since the file has nothing lighter. **Reduce** (shown only
  when it applies) reduces it to about Detail faces, without UVs and polygroups.
- A preview holds its place in the file (`monofx_ztl_preview`: file, subtool number and name, scale, faces of
  its highest and lowest level), so it survives saving and undo. A file moved or changed since is refused.

How it is made (`ztl_pick.py`):

- See-through and orange are the viewport colours of two materials: a preview's mesh has the one, its object's
  own slot the other, and a `depsgraph_update_post` handler turns the slot with the selection, whatever changed
  it (undo too). The view goes to Solid / Material colour for that, and gets its shading back at the end.
- The bar is one 2D gizmo with a part for each button, so Blender does the hover, the click and the tooltip.
  **Parts with an operator come first and without a gap**: Blender 5.2.2 crashes (`WM_operatortype_description`,
  read of 0x78) when the cursor rests on a part without one that has a lower number than one with.
- A box of the bar is one triangle cut to shape by a small shader: Blender smooths gizmo polygons, and a box made of
  several triangles showed streaks along their shared edges. The view's target encodes to sRGB, so that shader is
  given linear colours (`_linear`). Same picture with OpenGL and Vulkan.
- In a view too narrow for one row the words go over the buttons.
- The label casts its ray at the previews only (0.7 ms for 120): the scene's own meshes can be millions of faces.

## Decisions

- **Decoding runs outside Blender** (Blender's own `python.exe -I`, up to 4 processes sharing the
  subtools): Blender stays usable, Esc kills it, and `foreach_set` never sees a numpy array. Blender 5.2.2
  crashed at random on those (5 of about 68 runs, `EXCEPTION_ACCESS_VIOLATION` in `_multiarray_umath`);
  with `array.array` 20 of 20 real imports ran clean. Do not `import numpy` in `ztl_import.py`.
- **An operator that starts, one that follows.** `wm.mono_fx_ztl_preview` (a drop), `_picked` and `_import` start
  the job; `wm.mono_fx_ztl_progress` is modal and is the undo step. While reading, events pass through; while
  meshes are being added they do not, since an undo would remove them from under the job.
- **Default detail 250 K faces a subtool**: client tools have 27 to 202 subtools, so that is 4 to 13 M
  faces; 1 M a subtool would give 13 to 32 M. The bar shows the estimate before an import.
- **UV V is left as stored.** ZBrush keeps V the way the mesh came in, and files differ. Measured by the
  turning of UV islands seen from outside (right way up: positive): 51112 has 27 meshes one way and 1 (an
  image plane made in ZBrush) the other; in 18410 V runs down on 97 of 115 meshes. No rule fits both.
- A drop reads nothing in Blender itself, so an online-only Dropbox / OneDrive file is downloaded by the decoder
  while Blender stays usable.
- Seen once, not explained: under full load a reader process of a small file never ended (stopped after 80 s, no
  message); 564 runs of the reader alone and about 100 imports after it were fine. Esc ends such an import.

## Format (found from data, nothing official)

Little-endian. Chunk: `03 80 01 00`, `u16 type`, `u32 size` (from the `03`), nested.

```
1004 tool
  12 name, 10 parameters, mesh block of the first subtool
    vertex chunk:  arrays 12 (positions), 8 (paint), maybe more; maybe a texture (12, 1, 10)
    face chunk:    arrays 16 (faces), 32 (UVs), 4 (polygroups)
    12 name, 10 parameters, mesh block     the second subtool, and so on
```

- **Type numbers move with the version.** Mesh block 11 (2021.7), 13 (2022, 2023); vertex chunk 74, 84, 85,
  91; face chunk 17, 19. Only 4, 6, 10, 12 and 1004 were the same everywhere, so the reader goes by
  place and by what a chunk holds. A reader that looks for 91 finds nothing in a 2022 file.
- The name is a UTF-8 path; ZBrush shows its last part.
- The face chunk can start with a second mesh (its own 12, 16, 32, 4, 8 arrays); the subtool's own faces
  are the last `stride 16` array and what follows. Its positions are the first `stride 12` of the vertex chunk.
- Array (type 4): `+14 u32 stride`, `+19 u32 count`, then a type 6 chunk: from `+10` `u32 raw size, u16 stride,
  u16 stride, u32, u32 block size, u32 blocks`, `u32[blocks]` packed sizes (the last 0), the blocks.
  Block: `u32 mode` (1 = RLE), data. RLE: `n < 128` repeats the next byte n times, else copies `256 - n` bytes.
  Unpacked, a block is byte planes: `reshape(stride, -1).T`.

| stride | per | content |
|---|---|---|
| 12 | vertex | `float32 x, y, z` of the highest level; Y down |
| 8 | vertex | flags, level the vertex appeared at, mask (2 bytes, likely), B, G, R, unknown |
| 16 | face | `int32 x 4` of the lowest level; a triangle's 4th is -1 |
| 32 | face | `float32 u, v` x 4 corners |
| 4 | face | `u16` polygroup, `u16` edge flags (2 bits an edge, likely creases) |

UV proof: in 18410 the polypaint of the hair equals the embedded texture read at row = v (correlation 1.0,
difference under 2 of 255).

**Subdivision order.** Only the lowest level's faces are stored. Old vertices keep their index; then face by face
its edges `ab, bc, cd, da` not met before, then its centre. Face `f` gives `[a,e0,c,e3] [e0,b,e1,c] [c,e1,C,e2]
[e3,c,e2,d]` (`c` centre, `C` third corner). A triangle gives three: `[a,e0,c,e2] [e0,b,e1,c] [e2,c,e1,C]`, its last
corner fourth, as a quad's `d`. With that third child turned any other way the next level is still numbered right
and the surface tears two levels up, in a patch the size of the child: 196 of 309 subtools of four client files
had such patches until 2026-12-23 (43,287 vertices out of place around triangles in 18410, 2 after). The checks
below missed it (few faces, right vertex count, right median edge); a close look at the surface did not. The
vertex count must match the file exactly. Matching count with a wrong order shows in the edge lengths, which must
about halve each level.

Seen: ZBrush 2021.7.1, 2022.0.6 and three files without a readable version (copyright up to 2023), one tool each,
564 subtools. Not seen: `.zpr`, several tools in a file, arrays that are not packed.
