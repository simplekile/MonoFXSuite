# MONO Grooming

*Grows hair in Houdini from a modelled hair mesh.*

Each piece of that mesh is a **lock**: a guide curve (its spine) with a width, a depth and a twist, filled with
strands that grow from its own area of the scalp.

On this page: [Where things are](#where-things-are) · [How it behaves](#how-it-behaves) · [Read next](#read-next)

## Where things are
![The panel, its areas numbered](controls/panel.png)

The panel is a window or a Houdini pane tab.

| | Area | What is there |
|---|---|---|
| 1 | Node line | which grooming node the panel edits |
| 2 | Top bar | the menus, Display, Rest / Anim, the view buttons |
| 3 | SHELLS | draw a cap or a sheet |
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
- `Length ×`, `Lock width ×` ... in Properties act on the whole lock; `Width ×` above the viewport acts on the picked
  handles only.
- Each change is one undo step (Ctrl+Z).

## Read next
One file, when you need it.

How to:
- `howto/pick_a_lock.md`: select a lock, several, a group
- `howto/change_length.md`: longer or shorter, one lock or a group
- `howto/edit_points.md`: move or rotate a lock's handles by hand; no handles; hair stopped moving; take it back
- `howto/section_mode.md`: tilt, width, depth at one handle; U does nothing

Every control, by place:
- `controls/panel.md`: top line, top bar, SHELLS, tree buttons, bottom bar
- `controls/properties.md`: what a selected lock shows: settings, OVERLAP, LOOK, SHOT, the Effects and Shading tabs
- `controls/menus.md`: File, Tools, Display, Locks, Effects menus
- `controls/viewport.md`: by what you do: pick locks, move handles, Section mode, draw a lock
- `controls/keys.md`: the panel's keys

A control that is in none of these files does not exist: say so, do not guess a place.
