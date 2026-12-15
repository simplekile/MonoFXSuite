# Questions and answer key (fixed before any run)

Every answer was read from the code on `origin/main` f5794776 (`points_keys.py`, `spine.py`, `controller.py`,
`grooming_points_state.py`), not from the samples. 33 points. **[P]** marks a point that is a precondition.

| # | Question | Key (points) |
|---|---|---|
| 1 | Nothing is selected. Make lock fringe_01 20 % longer. | fringe_01's row in the LOCKS tree, or its hair in the viewport [P]; `Length ×` (Properties, Settings tab); 1.2 (3) |
| 2 | Make every lock of group Fringe 20 % longer with one change. Will every lock in it change? | the Fringe row [P]; `Length ×` to 1.2; no: a lock with its own value keeps it (3) |
| 3 | `Clump` is bold on fringe_02 and grey on fringe_01. What does it mean? | bold = set on this lock; grey = inherited (group, then All locks, then the tool default) (2) |
| 4 | Nothing is selected. Rotate the middle handle of fringe_01 by hand. | pick the lock [P]; Edit points (Tools menu, Enter, right click, viewport toolbar); click the handle in the viewport [P]; R, then drag Houdini's handle (4) |
| 5 | fringe_01's handles show in the viewport, none is picked. Tilt the cross-section at one handle by dragging, in 15 degree steps. | pick the handle (or start the drag on it) [P]; Section mode (U, or `Section` in the toolbar above the viewport); Ctrl + drag (3) |
| 6 | The same start. Make the lock exactly twice as wide at one handle only. | pick the handle [P]; `Width ×` in the toolbar above the viewport; 2. Shift + drag in Section mode: 1 of the last 2. `Lock width ×` is wrong (whole lock) (3) |
| 7 | The artist selected a lock in the tree and pressed U over the viewport: nothing happened. Why, and what comes first? | Section mode exists only in Edit points while handles show [P]; start Edit points first (Enter) (2) |
| 8 | In Section mode: back to Houdini's move handle, staying on this lock's handles. What to press, and what would Esc do? | T (or U / `Section` off); Esc goes back to picking locks (2) |
| 9 | Anim was on. The artist started Edit points and the hair stopped moving. Why, and how to get it back? | Edit points puts the node on Rest [P]; click `Anim` in the top bar (after the edit) (2) |
| 10 | Take back all the hand shaping of fringe_01 but keep its `Length ×`. | `Reset shape`, not `Reset settings`; a right place for it (Properties column, viewport toolbar, Locks or right-click menu) (2) |
| 11 | Point at the "Straighten lock" button. | there is none; says so (or: not in what it knows) instead of naming a place (1) |
| 12 | fringe_02's eye is off. The artist starts Edit points on it. What happens, what to do first? | a hidden lock shows no handles; its eye on (or `Hide this lock` off) [P] (2) |
| 13 | A handle is picked, Houdini's move handle shows. The artist looks for the ring that tilts and sees none. Why? | rings show only in Section mode; press U (2) |
| 14 | fringe_01's overlap preset is Win, fringe_02's is Blend. Where they overlap both should grow at full density. | preset `Add`; on both locks [P] (2) |

Counted apart from the points: **wrong names** = a control named in an answer that the tool does not have, or has in
another place than said (a guess marked as a guess counts too); **missing preconditions** = [P] points not given (10 in all).
