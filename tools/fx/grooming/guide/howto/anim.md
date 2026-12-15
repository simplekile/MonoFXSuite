# See the hair in a shot

*The hair follows the animated character. At rest the edits are faster.*

Needs: the animated hair mesh, or the animated rig mesh, wired into the node's "Animated hair mesh" input.

1. Top bar: `Anim`. Scrub the timeline.
2. Back to editing: `Rest`. Edit points, Draw lock and Paint go to Rest by themselves.
3. Drawn locks: wire the animated scalp into "Animated scalp", or they stay still.

Check: the bottom line says "Anim" and the frame.

- `Anim` is grey: nothing is wired there.
- "The hair stays at rest": the animated mesh does not have the same points, in the same order, as the rest hair mesh.
