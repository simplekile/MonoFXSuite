# MONO Grooming

*Grows hair in Houdini from a modelled hair mesh.*

Each piece of that mesh is a **lock**: a guide curve (its spine) with a width, a depth and a twist, filled with
strands that grow from its own area of the scalp.

On this page: [Where things are](#where-things-are) · [How it behaves](#how-it-behaves) · [Read next](#read-next)

## Where things are
![The panel, its areas numbered](controls/panel.png)

The panel is a window or a Houdini pane tab. At its top, `Groom` is this page, the groom of one node; `Shot` lists the
characters of a shot.

| | Area | What is there |
|---|---|---|
| 1 | Node line | which grooming node the panel edits |
| 2 | Top bar | the menus, Display, Rest / Anim, the view buttons |
| 3 | SHELLS | the node's shells; hidden while there is none (Tools > Add cap, Add sheet) |
| 4 | LOCKS tree | All locks > groups > locks; the eye on a row shows or hides it |
| 5 | Properties column | the selected row: tabs Settings, Measured, Effects, Shading |
| 6 | Bottom bar | Detect locks, Update regions, Publish |

**The viewport** is Houdini's Scene Viewer. While a tool is on, the tool's own controls are in the toolbar above the
viewport, not in the panel.

## How it behaves
- **Select first.** Properties shows nothing to edit until a row is selected in the LOCKS tree (or a lock is clicked in
  the viewport).
- **Settings are inherited:** lock, else its group, else All locks, else the tool's default. Bold = set on this row,
  grey = inherited. A change on a group does not reach a lock that has its own value.
- **One tool at a time** has the viewport: Select, Edit points, Draw lock, Paint. Starting one of the last three
  switches Anim to Rest; click Anim again afterwards.
- **Edit points has two steps:** picking locks, then editing the handles of the picked locks. With a lock already
  selected it starts at the handles. Esc goes back one step, then ends the tool. A hidden lock shows no handles.
- **Handles have two kinds of drag:** Houdini's handle (T move, R rotate, E scale), or **Section mode** (U): tilt, width
  and depth. The tilt rings show only in Section mode, and U does nothing until handles show.
- **Effects start empty.** You add Clump, Length, Frizz, Curl, Kink or Bend to All locks, a group or a lock. The same
  kind lower down takes the place of the one above on those locks.
- `Lock width ×`, `Lock depth ×` in Properties act on the whole lock; `Width ×` above the viewport acts on the picked
  handles only.
- Each change is one undo step (Ctrl+Z).

## Read next
One file, when you need it.

How to:

| Start and the hair mesh | |
|---|---|
| [howto/start.md](howto/start.md) | open the tool, wire the node, Detect locks; a root at the wrong end; a piece that is not hair |
| [howto/new_hair_mesh.md](howto/new_hair_mesh.md) | the hair mesh or scalp changed; "to check", "new", "regions out of date" |
| [howto/missing_locks.md](howto/missing_locks.md) | give a lost lock's settings to another, or delete it |
| [howto/measure.md](howto/measure.md) | width, depth and tilt again from the mesh |

| Find and organise | |
|---|---|
| [howto/pick_a_lock.md](howto/pick_a_lock.md) | select a lock, several, a group |
| [howto/groups.md](howto/groups.md) | make a group, move locks, rename a lock or a group (changes the published names); delete a group |
| [howto/rename_lock.md](howto/rename_lock.md) | a lock's name: double-click, F2; what a new name changes |
| [howto/see_less.md](howto/see_less.md) | hide, isolate, X-ray, Display; a lock does not show |
| [howto/copy_settings.md](howto/copy_settings.md) | settings or shape from one lock to others; duplicate |

| Shape | |
|---|---|
| [howto/change_length.md](howto/change_length.md) | longer or shorter, one lock or a group |
| [howto/edit_points.md](howto/edit_points.md) | move or rotate a lock's handles by hand; no handles; hair stopped moving; take it back |
| [howto/section_mode.md](howto/section_mode.md) | tilt, width, depth at one handle; U does nothing |
| [howto/cross_section.md](howto/cross_section.md) | oval, box, star or a drawn outline |
| [howto/draw_a_lock.md](howto/draw_a_lock.md) | a new lock by hand, by drag or click by click; Bezier or smooth curve |
| [howto/draw_from_card.md](howto/draw_from_card.md) | a drawn lock that follows a card of the hair mesh; measure its width, depth, twist |
| [howto/shells.md](howto/shells.md) | cap and sheet: locks drawn at the right height; symmetry, parting |

| Hair | |
|---|---|
| [howto/density.md](howto/density.md) | more or fewer strands; a bald gap |
| [howto/strand_width.md](howto/strand_width.md) | thicker or thinner strands, and their thickness from root to tip |
| [howto/density_layer.md](howto/density_layer.md) | more, less or no hair on a part of the scalp |
| [howto/paint.md](howto/paint.md) | paint a mask, erase, fill, invert |
| [howto/overlap.md](howto/overlap.md) | two locks on the same skin: Add, Blend, Split, Win |
| [howto/clump_frizz.md](howto/clump_frizz.md) | the two everyday looks |
| [howto/effects.md](howto/effects.md) | add an effect; order and masks |
| [howto/effect_levels.md](howto/effect_levels.md) | one lock different from its group; move or copy an effect; run both |
| [howto/shading.md](howto/shading.md) | hair colour and highlight in the viewport |

| Shot and publish | |
|---|---|
| [howto/shot.md](howto/shot.md) | bring the published grooms into a shot and cache them; a newer anim or groom |
| [howto/shot_states.md](howto/shot_states.md) | what a character's State means and what to do: at rest, hair off head, publish again |
| [howto/anim.md](howto/anim.md) | see the hair follow the character; hair stays at rest |
| [howto/motion.md](howto/motion.md) | rig mesh, modelled mesh or sim, per lock; the bones |
| [howto/publish.md](howto/publish.md) | a new version; what it writes, where lookdev binds materials; warnings; the bones strip |
| [howto/rename_bones.md](howto/rename_bones.md) | new bone names for a published lock |

Every control, by place (made from the panel itself, never by hand):
- [controls/panel.md](controls/panel.md): top line, top bar, SHELLS, tree buttons, bottom bar
- [controls/shot.md](controls/shot.md): the Shot page
- [controls/properties.md](controls/properties.md): what a selected lock shows: settings, OVERLAP, LOOK, SHOT, the Effects and Shading tabs
- [controls/layers.md](controls/layers.md): density layers and their masks
- [controls/effects.md](controls/effects.md): the numbers of each effect
- [controls/shells.md](controls/shells.md): the SHELLS section
- [controls/menus.md](controls/menus.md): the menu bar, and each row's right click menu
- [controls/viewport.md](controls/viewport.md): by what you do: pick locks, move handles, Section mode, draw a lock
- [controls/keys.md](controls/keys.md): the panel's keys

A control that is in none of these files does not exist: say so, do not guess a place.
