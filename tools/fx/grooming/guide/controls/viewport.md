# Viewport

What each tool does in Houdini's Scene Viewer: the toolbar above it, the keys (also in the HUD) and the right-click menu.

On this page: [Choose a tool](#choose-a-tool) · [Pick locks](#pick-locks) · [Move, rotate, scale handles](#move-rotate-scale-handles) · [Tilt, width and depth at a handle](#tilt-width-and-depth-at-a-handle) · [Act on the picked locks](#act-on-the-picked-locks) · [Draw a lock](#draw-a-lock)

## Choose a tool

The toolbar shows while a tool is on. In the panel: the Tools menu.

| What | Where, and what it does |
|---|---|
| **Tool** | Toolbar. The tool that has the viewport: Select, Edit points (Enter), Draw lock (L), Paint (B; needs one paint layer selected in the panel) |

## Pick locks

Edit points, first step.

| What | Where, and what it does |
|---|---|
| **Pick through** | Toolbar. On: a click or box picks the locks behind the front ones too. Off: only what you see (Houdini's Select Visible Only) |
| **Pick through** | Key: right-click |
| **Edit the picked** | Key: enter |
| **Edit one lock** | Key: double-click |
| **Duplicate** | Key: Ctrl+D |
| **Copy / paste lock** | Key: Ctrl+C / Ctrl+V |
| **Remove** | Key: Del |
| **Pick a lock** | Key: left mouse |
| **Add (Shift) / remove (Ctrl)** | Key: left mouse |
| **Box** | Key: left mouse drag |
| **All locks** | Key: Ctrl+A |
| **None: click empty space** | Key: left mouse |
| **Draw lock** | Key: L |
| **Paint** | Key: B |
| **Done** | Key: esc |
| **Edit the picked locks** | Right click, Enter |
| **Pick all locks** | Right click, Ctrl+A |
| **Pick no lock** | Right click, Esc |

## Move, rotate, scale handles

Edit points, second step: the handles of the picked locks show.

| What | Where, and what it does |
|---|---|
| **Redraw** | Toolbar. The next drag on a handle redraws the lock from there (once, then back to the handle's mode) |
| **Handles** | Toolbar. Handles on each edited lock (- / + in the viewport). Auto: one every 8 cm, 4 to 12 |
| **Auto** | Toolbar. Handles by the lock's length (one every 8 cm, 4 to 12). Off keeps the number above |
| **Reset shape** | Toolbar. The edited locks back to their measured spine (a drawn lock: the curve as drawn), one undo step |
| **Curve** | Toolbar. The lock's curve: Through points (the curve runs through every handle), Smooth (a cubic B-spline the handles pull on, never a kink) or Bezier (each handle has two arms; with the Pen a click-drag pulls them out). In Draw lock: the next lock's; in Edit points: the edited drawn locks' (their shape kept as closely as it can) |
| **Handle** | Key: T / R / E / U |
| **Orientation** | Key: right-click |
| **Handles** | Key: - / + |
| **Move the picked: drag a handle** | Key: left mouse drag |
| **Paste shape on the picked** | Key: Ctrl+Shift+V |
| **Edit another lock** | Key: double-click |
| **Tilt, width, depth: Section mode** | Key: U |
| **Insert a handle: Ctrl + click the guide** | Key: left mouse |
| **Remove the picked handles** | Key: Del |
| **Pick a handle** | Key: left mouse |
| **Add (Shift) / remove (Ctrl)** | Key: left mouse |
| **All handles** | Key: Ctrl+A |
| **None: click empty space** | Key: left mouse |
| **Box** | Key: left mouse drag |
| **Back to picking locks** | Key: esc |
| **Move** | Right click, T |
| **Rotate** | Right click, R |
| **Scale** | Right click, E |
| **Redraw, next drag** | Right click |
| **One handle fewer** | Right click › Handles and falloff, - |
| **One handle more** | Right click › Handles and falloff, Shift+= |
| **Live hair while dragging** | Right click › Handles and falloff |
| **World** | Right click › Orientation |
| **Local** | Right click › Orientation |
| **Scalp normal** | Right click › Orientation |
| **View** | Right click › Orientation |
| **Pick all handles** | Right click, Ctrl+A |
| **Pick no handle** | Right click |
| **Back to picking locks** | Right click, Esc |

## Tilt, width and depth at a handle

Section mode, inside Edit points' second step.

| What | Where, and what it does |
|---|---|
| **Section** | Toolbar. Section mode (U): drag anywhere to tilt the picked handles, Shift + drag width, Ctrl + Shift + drag depth. Off: Houdini's handle moves, rotates or scales them (T / R / E) |
| **Tilt deg** | Toolbar. The picked handles' tilt in degrees (type a value; "mixed" when they differ). In Section mode a drag does the same |
| **Reset tilt** | Toolbar. The picked handles back to no tilt, one undo step |
| **Width ×** | Toolbar. The picked handles' width, times the measured one (1 = as measured). On a measured lock's last handle the tip: 0 gathered to a point, 1 as wide as the lock before it |
| **Depth ×** | Toolbar. The picked handles' depth, times the measured one (1 = as measured). On a measured lock's last handle the tip: 0 gathered to a point, 1 as deep as the lock before it |
| **Falloff** | Key: [ / ] |
| **Tilt** | Key: left mouse drag |
| **Tilt in 15 deg steps: hold Ctrl** | Key: left mouse drag |
| **Width ×: hold Shift** | Key: left mouse drag |
| **Depth ×: hold Ctrl+Shift** | Key: left mouse drag |
| **Section (width, depth, tilt)** | Right click, U |
| **Falloff: one handle fewer** | Right click › Handles and falloff, [ |
| **Falloff: one handle more** | Right click › Handles and falloff, ] |
| **Reset tilt** | Right click |
| **Reset width and depth** | Right click |

## Act on the picked locks

The right-click menu in both steps of Edit points.

| What | Where, and what it does |
|---|---|
| **Pick its group** | Right click |
| **Pick through** | Right click |
| **Isolate the picked locks** | Right click, I |
| **Hide the picked locks** | Right click |
| **Frame the picked locks** | Right click, F |
| **Node display** | Right click › Display |
| **Mesh** | Right click › Display |
| **Guides** | Right click › Display |
| **Hair preview** | Right click › Display |
| **Hair** | Right click › Display |
| **Duplicate lock** | Right click › Lock, Ctrl+D |
| **Copy lock** | Right click › Lock, Ctrl+C |
| **Paste lock at the mouse** | Right click › Lock, Ctrl+V |
| **Paste shape on the picked locks** | Right click › Lock, Ctrl+Shift+V |
| **Reset shape** | Right click › Lock |
| **Copy settings** | Right click › Settings |
| **Paste settings** | Right click › Settings |
| **Reset settings** | Right click › Settings |
| **Make whorl** | Right click › Settings › Whorl |
| **Remove from whorl** | Right click › Settings › Whorl |
| **Delete whorl** | Right click › Settings › Whorl |
| **Confirm match** | Right click › Settings |
| **Exclude from hair** | Right click › Hair |
| **Flip root** | Right click › Hair |
| **Measure from the mesh** | Right click › Hair |
| **Measure again from the mesh** | Right click › Hair |
| **Draw from its card** | Right click › Hair |
| **Measure from its card** | Right click › Hair |
| **Remove** | Right click, Del |
| **Draw lock** | Right click › Tools, L |
| **Paint** | Right click › Tools, B |

## Draw a lock

| What | Where, and what it does |
|---|---|
| **Width** | Toolbar. The next lock's width, cm (the mouse wheel too) |
| **Depth** | Toolbar. The next lock's depth, cm |
| **Tip taper** | Toolbar. The next lock's tip: the share of its width left there, 0 pointed, 1 as wide as the root |
| **Smooth** | Toolbar. On a shell: how much of the hand's sideways jitter a stroke loses, 0 none, 1 most (the shell keeps its depth) |
| **Handles** | Toolbar. The next lock's handles, 4 to 12; 0 = Auto (the fewest that keep the stroke within 2.5 mm) |
| **Curve** | Toolbar. The lock's curve: Through points (the curve runs through every handle), Smooth (a cubic B-spline the handles pull on, never a kink) or Bezier (each handle has two arms; with the Pen a click-drag pulls them out). In Draw lock: the next lock's; in Edit points: the edited drawn locks' (their shape kept as closely as it can) |
| **Pen** | Toolbar. O; on the picked shell, else on the view plane: each click places a handle, the first the root; drag a placed one to move it, Backspace removes the last, Enter or a double-click finishes, Esc cancels. Off: a drag draws the lock |
| **Width** | Key: mousewheel |
| **Draw a lock from the skin** | Key: left mouse drag |
| **Paint** | Key: B |
| **Done** | Key: esc |
