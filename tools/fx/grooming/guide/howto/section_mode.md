# Tilt, widen or deepen a lock at a handle (Section mode)

*Turns, widens or thickens the lock at the picked handles only.*

Needs: Edit points on and the lock's handles showing. U does nothing before that.

1. Viewport: click the handle (Shift + click for more).
2. U, or `Section` in the toolbar above the viewport. Houdini's handle goes, rings show.
3. Drag sideways anywhere: tilt. Ctrl + drag: 15 degree steps. Shift + drag: width. Ctrl + Shift + drag: depth.
4. An exact value: `Tilt deg`, `Width ×`, `Depth ×` in the toolbar above the viewport (they need a picked handle, not
   Section mode).
5. T, R or E: back to Houdini's handle on the same lock. Esc leaves the handles instead (back to picking locks).

Check: the HUD reads "Edit points: Section".

- A drag does nothing: no handle is picked.
