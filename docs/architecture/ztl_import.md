# ZTL import (Blender add-on)

Drop a ZBrush `.ztl` on the 3D View or the Outliner, or File > Import > ZBrush Tool: every subtool becomes
a mesh, without ZBrush. Code in `tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/`:

- `ztl_reader.py`: the format and the decoder, no bpy. The add-on imports it for the headers (`scan`, no
  numpy); it also runs as a script in processes of its own to decode.
- `ztl_import.py`: file handler, dialogs, job, mesh building, previews and their panel.

Checks: `tests/test_ztl_reader.py` (files written by `tests/ztl_sample.py`, no client data);
`tests/blender/accept_ztl_import.py <out> [<file.ztl> [faces | preview]]` in Blender `-b`;
`tests/blender/accept_ztl_drop_gui.py <out> [<file.ztl> [pick]]` in a window: a real OLE drop on it, the dialog, Esc, undo,
without the mouse or the focus (`--enable-event-simulate --no-window-focus`).

## What comes in

| ZBrush | Blender |
|---|---|
| Subtool | object, named after the subtool, in a collection named after the file |
| Subdivision level | the highest with at most Detail faces; `zbrush_level` on the object says `5/6` |
| Polypaint | colour attribute `Col` + one material `ZTL_Polypaint`; unpainted (exact black) is grey 200 |
| UVs | `UVMap`, as stored (Flip V in the dialog), straight between corners on higher levels |
| Polygroups | Face Sets, when the subtool has more than one |

Not read: textures, masks, layers, morph targets, creases, ZBrush materials, and whether a subtool is
hidden (all of them come in, reference planes too). A lower level is the first vertices of the highest
one, not the shape ZBrush kept for that level. There is no real-world size in the file: Scale is 0.1.

## Picking subtools (Pick in View)

Drop > Pick in View: every subtool comes in as a light preview, the 3D View frames them and its sidebar
opens on MonoFX > ZBrush Preview. Select some, Import (there or on the right-click menu), choose Detail:
only those are read from the file, and the previews go. One undo step each way.

- **By eye, not by a list of names**: names are often `temp_01`, `a2_12`, `10` (98 of 120 in 50615), while
  every part is easy to know at its lowest level.
- A preview is the lowest level. A subtool without lower levels can still have millions of faces: over 1.5
  times `PREVIEW_FACES` (25 K) it is `reduced` (vertices clustered on a grid), to look at only. There are few
  such ones (5 of 202 subtools held 3.8 of 4.0 M faces). Measured in background Blenders: 202 subtools
  298 K faces, 120 / 274 K, 89 / 210 K, each 0.28 GB in 12 to 24 s: the file is still read once.
- The same subtool imported for real comes in whole, since the file has nothing lighter. **Reduce** in the
  dialog (shown only when it applies) reduces it to about Detail faces, without UVs and polygroups.
- A preview holds its place in the file (`monofx_ztl_preview`: file, subtool number and name, scale,
  flip_v), so it survives saving and undo. A file moved or changed since is refused, never guessed.

## Decisions

- **Decoding runs outside Blender** (Blender's own `python.exe -I`, up to 4 processes sharing the
  subtools): Blender stays usable, Esc kills it, and `foreach_set` never sees a numpy array. Blender 5.2.2
  crashed at random on those (5 of about 68 runs, `EXCEPTION_ACCESS_VIOLATION` in `_multiarray_umath`);
  with `array.array` 20 of 20 real imports ran clean. Do not `import numpy` in `ztl_import.py`.
- **Two operators.** `wm.mono_fx_ztl_import` holds the dialog and starts the job;
  `wm.mono_fx_ztl_progress` is modal and is the undo step. While reading, events pass through; while
  meshes are being added they do not, since an undo would remove them from under the job.
- **No dialog when there is nothing to ask**: a file that cannot be read, or a drop while another import
  runs, is said at once.
- **Default detail 250 K faces a subtool**: client tools have 27 to 202 subtools, so that is 4 to 13 M
  faces; 1 M a subtool would give 13 to 32 M. The dialog shows the estimate before anything is read.
- **UV V is left as stored.** ZBrush keeps V the way the mesh came in, and files differ. Measured by the
  turning of UV islands seen from outside (right way up: positive): 51112 has 27 meshes one way and 1 (an
  image plane made in ZBrush) the other; in 18410 V runs down on 97 of 115 meshes. No rule fits both.
- Online-only Dropbox / OneDrive files are not scanned for the dialog: that would download them while
  Blender waits. The decoder downloads them.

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
below missed it (few faces, right vertex count, right median edge); a close look at the surface did not. The vertex count
must match the file exactly. Matching count with a wrong order shows in the edge lengths, which must about
halve each level.

Seen: ZBrush 2021.7.1, 2022.0.6 and three files without a readable version (copyright up to 2023), one tool each,
564 subtools. Not seen: `.zpr`, several tools in a file, arrays that are not packed.
