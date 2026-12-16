# More, less or no hair on a part of the scalp

*A density layer holds its own density and a mask that says where it applies.*

Needs: the LOCKS tree showing All locks, the group or the lock to change: the layer belongs to that row.

1. Right click the row's Skin cell > `Add density`. It changes nothing yet: its mask is black.
2. Select the layer. Type its `Density`, or press `0`, `75`, `150` or `300`. 0 = no hair.
3. Right click the Skin cell > `Add paint mask`, then paint where it applies ([paint.md](paint.md)).
   Everywhere instead: `Add fill mask`, and set its `Value` to 1.

Check: `Result` (while painting) shows the density the groom now has.

- Two layers on the same skin: the upper one wins. `Move up` and `Move down` change the order.
- White means "this layer applies here", not "more hair": white on a layer of 0 makes it bald.
