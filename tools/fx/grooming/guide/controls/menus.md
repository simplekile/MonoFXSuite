# Menus

The menu bar, then the right-click menus of the LOCKS tree.

On this page: [File](#file) · [Tools](#tools) · [Display](#display) · [Locks](#locks) · [Effects](#effects) · [Help](#help) · [Right click a group](#right-click-a-group) · [Right click a drawn lock](#right-click-a-drawn-lock) · [Right click a missing lock](#right-click-a-missing-lock) · [Right click Missing locks](#right-click-missing-locks)

## File

| What | Where, and what it does |
|---|---|
| **Detect locks** | File. Find the locks in the hair mesh again; each keeps its id and settings |
| **Update regions** | File. Give each lock its growth region on the skin again |
| **Fit to the new scalp** | File. The scalp is the one Update regions saw: nothing to fit |
| **Publish** | File. 04_grooming/publish/vNNN: every lock, hidden or not; never overwrites |
| **Font size** | File ›. One choice each: Small, Medium, Large, Larger, Largest, Huge |
| **Light** | File › X-ray (locks not being edited) |
| **Medium** | File › X-ray (locks not being edited) |
| **Strong** | File › X-ray (locks not being edited) |
| **Solid** | File › X-ray (locks not being edited) |
| **Ghost** | File › Other locks while editing. Each lock's shape, smooth and see-through in its own colour |
| **Outline** | File › Other locks while editing. Each lock's outline as a thin wire |
| **Nearby** | File › Other locks while editing. Only the outlines of locks within 3 cm of the ones you edit |
| **Hidden** | File › Other locks while editing. Draw only the locks you edit |
| **As displayed** | File › Other locks while editing. Keep their own display (hair, mesh or guide), dimmed at the X-ray level |
| **Edited locks in X-ray** | File › Other locks while editing. Draw the locks you edit as a wire over everything, so they read inside the groom |
| **Edge loops** | File › Measure locks by. Read each card by its own edge loops across it, its tip at the card's point (a card that is not a clean quad strip is measured by samples, and Properties say why) |
| **Samples** | File › Measure locks by. Read each card from points spread over its faces (the method before; for any mesh) |
| **Node settings and undo cache…** | File. Node settings and undo cache |
| **Dock** | File. Put the panel in a Houdini pane tab |

## Tools

| What | Where, and what it does |
|---|---|
| **Select** | Tools. Select (Esc): pick locks in the viewport; Esc ends the tool that is on |
| **Edit points** | Tools, Enter. Edit points (Enter): pick locks in the viewport (Shift adds, Ctrl removes), Enter edits their handles with Houdini's handle (T move, R rotate, E scale), the ring tilts; Esc steps back |
| **Draw lock** | Tools, L. Drag from the skin; the new lock takes its skin at once (Esc ends) |
| **Paint** | Tools, B. The brush paints only into a paint layer: select one in the tree, or add one to a density layer (or a paint mask to an effect, Effects tab) |
| **Add cap** | Tools. Add a cap: click its crown on the scalp, then drag its points and rings where they go (the Shell tool) |
| **Add sheet** | Tools. Add a sheet: drag across the scalp for its line, then down to where it ends (the Shell tool) |

## Display

| What | Where, and what it does |
|---|---|
| **Mesh** | Display |
| **Guides** | Display |
| **Hair preview (10%)** | Display |
| **Hair** | Display |
| **Lock** | Display › Color by |
| **Root area** | Display › Color by |
| **Group** | Display › Color by |
| **Whorl** | Display › Color by |
| **Isolate** | Display, I |
| **X-ray** | Display, X |
| **Bones** | Display. Draw the chains the next publish would export (joints as small spheres, bones in the lock's colour, gone chains grey). View only; Display › Bones too |
| **Shade** | Display. Every lock as strands in the hair look (view only) |
| **Scalp** | Display. The scalp, light grey and shaded, under the groom (view only) |
| **Off** | Display › Source mesh. No source mesh |
| **As wired** | Display › Source mesh. The hair mesh wired into input 2, as modelled (view only) |
| **Carried by edits** | Display › Source mesh. The hair mesh with each edited lock's piece carried on its edited spine (view only) |
| **Shells** | Display. The SHELLS section over the LOCKS tree. Off, it still shows while the node has shells |
| **Effect shelf** | Display. Buttons over the LOCKS tree that add to the picked cell: density and masks, or effects. Off: the + of a row, a right click on its Skin or Guide cell, or the Effects menu |

## Locks

With a lock selected. A right click on its row shows the same.

| What | Where, and what it does |
|---|---|
| **Hide** | Locks |
| **Isolate** | Locks, I |
| **Frame** | Locks, F |
| **Node display (auto)** | Locks › Display |
| **Mesh** | Locks › Display |
| **Guides** | Locks › Display |
| **Hair preview** | Locks › Display |
| **Hair** | Locks › Display |
| **Rename** | Locks, F2 |
| **Duplicate** | Locks, Ctrl+D |
| **Copy settings** | Locks |
| **Paste settings** | Locks. Copy a lock's settings first |
| **Move to group** | Locks ›. One choice each: the groom's groups, New group |
| **Confirm match** | Locks |
| **Flip root** | Locks |
| **Exclude from hair** | Locks |
| **Make whorl** | Locks › Whorl |
| **Remove from whorl** | Locks › Whorl |
| **Reset settings** | Locks |
| **Reset shape** | Locks |
| **Measure from the mesh** | Locks |
| **Draw from its card** | Locks |
| **Edit points** | Locks, Enter |
| **Rename bones** | Locks. Bone names from the lock's name and side now, at the next publish. Breaks anim keyed on the old names: the first click warns, the second renames |

## Effects

| What | Where, and what it does |
|---|---|
| **Show the picked row's effects** | Effects |
| **Clump** | Effects › Add effect |
| **Length** | Effects › Add effect |
| **Frizz** | Effects › Add effect |
| **Curl** | Effects › Add effect |
| **Kink** | Effects › Add effect |
| **Bend** | Effects › Add effect |
| **New density layer** | Effects |
| **New paint mask** | Effects, needs a density layer |
| **New fill mask** | Effects, needs a density layer |

## Help

| What | Where, and what it does |
|---|---|
| **MONO Grooming help** | Help, F1. The node's help page: every parameter and the panel |
| **Viewport keys** | Help ›. One choice each: the same list as in keys.md |

## Right click a group

| What | Where, and what it does |
|---|---|
| **Hide** | Right click |
| **Isolate** | Right click, I |
| **Frame** | Right click, F |
| **Node display (auto)** | Right click › Display |
| **Mesh** | Right click › Display |
| **Guides** | Right click › Display |
| **Hair preview** | Right click › Display |
| **Hair** | Right click › Display |
| **Rename** | Right click, F2 |
| **Paste settings** | Right click. Copy a lock's settings first |
| **Exclude group from hair** | Right click |
| **Reset settings** | Right click |
| **Delete group** | Right click. Deletes its drawn locks; its locks of the mesh go to Deleted locks, without hair (Ctrl+Z brings it all back) |

## Right click a drawn lock

Only what a modelled lock does not have.

| What | Where, and what it does |
|---|---|
| **Measure from its card** | Right click |
| **Delete drawn lock** | Right click, Del |

## Right click a missing lock

| What | Where, and what it does |
|---|---|
| **Keep the name** | Right click › Give settings of back_old to. The lock that takes the settings takes this name too (Detect still matches it by its piece) |
| **Other locks...** | Right click › Give settings of back_old to ›. One choice each: every other lock |
| **Delete missing lock** | Right click, Del |

## Right click Missing locks

| What | Where, and what it does |
|---|---|
| **Select all missing** | Right click |
| **Delete all missing** | Right click |
