# Menu bar

### File
- Detect locks: Find the locks in the hair mesh again; each keeps its id and settings
- Update regions: Give each lock its growth region on the skin again
- Fit to the new scalp: The scalp is the one Update regions saw: nothing to fit
- Publish: 04_grooming/publish/vNNN: every lock, hidden or not; never overwrites
- Font size
  - Small
  - Medium
  - Large
  - Larger
  - Largest
  - Huge
- X-ray (locks not being edited)
  - Light
  - Medium
  - Strong
  - Solid
- Other locks while editing
  - Ghost: Each lock's shape, smooth and see-through in its own colour
  - Outline: Each lock's outline as a thin wire
  - Nearby: Only the outlines of locks within 3 cm of the ones you edit
  - Hidden: Draw only the locks you edit
  - As displayed: Keep their own display (hair, mesh or guide), dimmed at the X-ray level
  - Edited locks in X-ray: Draw the locks you edit as a wire over everything, so they read inside the groom
- Measure locks by
  - Edge loops: Read each card by its own edge loops across it, its tip at the card's point (a card that is not a clean quad strip is measured by samples, and Properties say why)
  - Samples: Read each card from points spread over its faces (the method before; for any mesh)
- Node settings and undo cache…
- Dock: Put the panel in a Houdini pane tab

### Tools
- Select: Select (Esc): pick locks in the viewport; Esc ends the tool that is on
- Edit points [Enter]: Edit points (Enter): pick locks in the viewport (Shift adds, Ctrl removes), Enter edits their handles with Houdini's handle (T move, R rotate, E scale), the ring tilts; Esc steps back
- Draw lock [L]: Draw lock: drag from the skin; the new lock takes its skin at once (Esc ends)
- Paint [B]: Paint: the brush paints only into a paint layer: select one in the tree, or add one to a density layer (or a paint mask to an effect, Effects tab)

### Display
- Mesh
- Guides
- Hair preview (10%)
- Hair
- Color by
  - Lock
  - Root area
  - Group
  - Whorl
- Isolate [I]
- X-ray [X]
- Bones: draw the chains the next publish would export (joints as small spheres, bones in the lock's colour, gone chains grey). View only; Display › Bones too
- Shade: Every lock as strands in the hair look (view only)
- Scalp: The scalp, light grey and shaded, under the groom (view only)
- Source mesh
  - Off: No source mesh
  - As wired: The hair mesh wired into input 2, as modelled (view only)
  - Carried by edits: The hair mesh with each edited lock's piece carried on its edited spine (view only)

### Locks (a lock selected; a right click on its row shows the same)
- Hide
- Isolate [I]
- Frame [F]
- Display
  - Node display (auto)
  - Mesh
  - Guides
  - Hair preview
  - Hair
- Duplicate [Ctrl+D]
- Copy settings
- Paste settings: Copy a lock's settings first
- Move to group
  - Move 1 lock to
  - Fringe: Already in it
  - Back
  - New group
- Confirm match
- Flip root: Off
- Exclude from hair
- Whorl
  - Make whorl of 1 lock
  - Remove from whorl
- Reset settings
- Reset shape
- Measure from the mesh
- Edit points [Enter]
- Rename bones: Bone names from the lock's name and side now, at the next publish. Breaks anim keyed on the old names: the first click warns, the second renames

### Effects
- Effects tab
- New density layer
- New mask layer
