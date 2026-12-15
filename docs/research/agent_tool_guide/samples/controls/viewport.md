# Viewport (Houdini's Scene Viewer, not the panel)

## Toolbar above the viewport

### Shown: always, with a tool on
- **Tool** (tools): The tool that has the viewport: Select, Edit points (Enter), Draw lock (L), Paint (B; needs one paint layer selected in the panel)

### Shown: Edit points while picking locks
- **Pick through** (toggle): On: a click or box picks the locks behind the front ones too. Off: only what you see (Houdini's Select Visible Only)

### Shown: Edit points while editing handles
- **Section** (toggle): Section mode (U): drag anywhere to tilt the picked handles, Shift + drag width, Ctrl + Shift + drag depth. Off: Houdini's handle moves, rotates or scales them (T / R / E)
- **Redraw** (toggle): The next drag on a handle redraws the lock from there (once, then back to the handle's mode)
- **Handles** (int): Handles on each edited lock (- / + in the viewport). Auto: one every 8 cm, 4 to 12
- **Auto** (toggle): Handles by the lock's length (one every 8 cm, 4 to 12). Off keeps the number above
- **Tilt deg** (text): The picked handles' tilt in degrees (type a value; "mixed" when they differ). In Section mode a drag does the same
- **Reset tilt** (button): The picked handles back to no tilt, one undo step
- **Width ×** (text): The picked handles' width, times the measured one (1 = as measured). On a measured lock's last handle the tip: 0 gathered to a point, 1 as wide as the lock before it
- **Depth ×** (text): The picked handles' depth, times the measured one (1 = as measured). On a measured lock's last handle the tip: 0 gathered to a point, 1 as deep as the lock before it
- **Reset shape** (button): The edited locks back to their measured spine (a drawn lock: the curve as drawn), one undo step

### Shown: Draw lock
- **Width** (float): The next lock's width, cm (the mouse wheel too)
- **Depth** (float): The next lock's depth, cm
- **Tip taper** (float): The next lock's tip: the share of its width left there, 0 pointed, 1 as wide as the root
- **Smooth** (float): On a shell: how much of the hand's sideways jitter a stroke loses, 0 none, 1 most (the shell keeps its depth)
- **Handles** (int): The next lock's handles, 4 to 12; 0 = Auto (the fewest that keep the stroke within 2.5 mm)
- **Pen** (toggle): O; on the picked shell, else on the view plane: each click places a handle, the first the root; drag a placed one to move it, Backspace removes the last, Enter or a double-click finishes, Esc cancels. Off: a drag draws the lock

## Right-click menu, Edit points, picking locks
- Edit the picked locks [Enter]
- Pick all locks [Ctrl+A]
- Pick its group
- Pick no lock [Esc]
- Pick through
- Isolate the picked locks [I]
- Hide the picked locks
- Frame the picked locks [F]
- Display ›
  - Node display
  - Mesh
  - Guides
  - Hair preview
  - Hair
- Lock ›
  - Duplicate lock [Ctrl+D]
  - Copy lock [Ctrl+C]
  - Paste lock at the mouse [Ctrl+V]
  - Paste shape on the picked locks [Ctrl+Shift+V]
  - Reset shape
- Settings ›
  - Copy settings
  - Paste settings
  - Reset settings
  - Move to group ›
  - Whorl ›
    - Make whorl
    - Add to ›
    - Remove from whorl
    - Delete whorl
  - Confirm match
- Hair ›
  - Exclude from hair
  - Flip root
  - Measure from the mesh
  - Measure again from the mesh
- Remove [Del]
- Tools ›
  - Draw lock [L]
  - Paint [B]

## Right-click menu, Edit points, editing handles
- Handle: Move [T], Rotate [R], Scale [E], Section (width, depth, tilt) [U]
- Redraw, next drag
- Handles and falloff ›
  - One handle fewer [-]
  - One handle more [Shift+=]
  - Falloff: one handle fewer [[]
  - Falloff: one handle more []]
  - Live hair while dragging
- Orientation ›
  - Orientation: World, Local, Scalp normal, View
- Reset tilt
- Reset width and depth
- Pick all handles [Ctrl+A]
- Pick its group
- Pick no handle
- Pick through
- Isolate the picked locks [I]
- Hide the picked locks
- Frame the picked locks [F]
- Display ›
  - Node display
  - Mesh
  - Guides
  - Hair preview
  - Hair
- Lock ›
  - Duplicate lock [Ctrl+D]
  - Copy lock [Ctrl+C]
  - Paste lock at the mouse [Ctrl+V]
  - Paste shape on the picked locks [Ctrl+Shift+V]
  - Reset shape
- Settings ›
  - Copy settings
  - Paste settings
  - Reset settings
  - Move to group ›
  - Whorl ›
    - Make whorl
    - Add to ›
    - Remove from whorl
    - Delete whorl
  - Confirm match
- Hair ›
  - Exclude from hair
  - Flip root
  - Measure from the mesh
  - Measure again from the mesh
- Remove [Del]
- Tools ›
  - Draw lock [L]
  - Paint [B]
- Back to picking locks [Esc]

## Keys: Edit points, picking locks
- Pick through: right-click
- Edit the picked: enter
- Edit one lock: double-click
- Duplicate: Ctrl+D
- Copy / paste lock: Ctrl+C / Ctrl+V
- Remove: Del
- Pick a lock: LMB
- Add (Shift) / remove (Ctrl): LMB
- Box: LMB drag
- All locks: Ctrl+A
- None: click empty space: LMB
- Draw lock: L
- Paint: B
- Done: esc

## Keys: Edit points, editing handles (Move / Rotate / Scale)
- Handle: T / R / E / U
- Orientation: right-click
- Handles: - / +
- Move the picked: drag a handle: LMB drag
- Paste shape on the picked: Ctrl+Shift+V
- Edit another lock: double-click
- Tilt, width, depth: Section mode: U
- Insert a handle: Ctrl + click the guide: LMB
- Remove the picked handles: Del
- Pick a handle: LMB
- Add (Shift) / remove (Ctrl): LMB
- All handles: Ctrl+A
- None: click empty space: LMB
- Box: LMB drag
- Back to picking locks: esc

## Keys: Edit points, editing handles (Section mode)
- Handle: T / R / E / U
- Handles: - / +
- Falloff: [ / ]
- Tilt: LMB drag
- Tilt in 15 deg steps: hold Ctrl: LMB drag
- Width ×: hold Shift: LMB drag
- Depth ×: hold Ctrl+Shift: LMB drag
- Insert a handle: Ctrl + click the guide: LMB
- Remove the picked handles: Del
- Pick a handle: LMB
- Add (Shift) / remove (Ctrl): LMB
- All handles: Ctrl+A
- None: click empty space: LMB
- Back to picking locks: esc

## Keys: Draw lock
- Width: mousewheel
- Draw a lock from the skin: LMB drag
- Paint: B
- Done: esc
