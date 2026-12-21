# Draw a new lock

*Makes a lock by hand, with no hair mesh.*

Needs: the scalp wired into the node.

1. Menu bar: Tools > Draw lock (or L).
2. Viewport, toolbar: `Curve`, `Width`, `Depth` and `Tip taper` of the next lock. Mouse wheel = width.
3. Drag from the skin to where the tip should be.
4. Click by click instead: `Pen` (or O). First click = root, each click a handle, Enter finishes.
5. Esc ends it.

Check: a new row in the LOCKS tree, already growing hair.

- `Curve`: Through points (through every handle), Smooth (handles pull the curve), Bezier (two arms a handle). With
  the Pen and Bezier: click = a sharp point, click and drag = pull its arms (Alt: one arm).
- Change it later: select it, Properties shows its `Width`, `Depth`, `Tip taper`, `Curve` and `Delete lock`. A new
  `Curve` keeps the shape as closely as it can.
- Shape it: [edit_points.md](edit_points.md). On a Bezier lock, Edit points shows each arm's tip: drag it (Alt: that
  arm alone).
- It stays still in a shot: wire the animated scalp into the node's "Animated scalp" input.
- From a card of the hair mesh instead: [draw_from_card.md](draw_from_card.md).
