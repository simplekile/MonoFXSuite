# Draw a lock from a card of the hair mesh

*Turns a lock of the hair mesh into a drawn lock that follows its card, then puts the card's width, depth and twist on
it.*

Needs: the hair mesh detected (its locks in the LOCKS tree).

1. Select the locks of the cards to turn (several at once is fine).
2. LOCKS tree, right-click > `Draw from its card` (or viewport right-click > Hair > `Draw from its card`). The curve is
   the Draw lock toolbar's `Curve`.
3. Each one is now a drawn lock with the card's name: its handles lie along the card's middle, its root on the skin.
4. Right-click > `Measure from its card` (or Properties > `Measure from its card`): each handle takes the card's width,
   depth and twist there.

Check: the result line names the locks; a lock whose card needs more than 12 handles says how far its curve is off.

- Measure again after moving handles: the card stays known to the lock (`Measure from its card`).
- A drawn lock that never had a card measures from the nearest card no lock holds (within 2 cm).
- One undo step each: Ctrl+Z puts the lock of the mesh back.
- Then shape it like any drawn lock: [edit_points.md](edit_points.md).
