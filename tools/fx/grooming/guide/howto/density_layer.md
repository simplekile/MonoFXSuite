# More, less or no hair on a part of the scalp

*A density layer holds its own density and a mask that says where it applies.*

Needs: All locks, a group or one lock selected: the layer belongs to that row.

1. Click the row's Skin cell, then `Density` over the tree. It changes nothing yet: its mask is black.
2. Select the layer. Type its `Density`, or press `0`, `75`, `150` or `300`. 0 = no hair.
3. `Paint mask` over the tree, then paint where it applies ([paint.md](paint.md)).
   Everywhere instead: `Fill mask`, and set its `Value` to 1.

Check: `Result` (while painting) shows the density the groom now has.

- Two layers on the same skin: the upper one wins. `Move up` and `Move down` change the order.
- White means "this layer applies here", not "more hair": white on a layer of 0 makes it bald.
