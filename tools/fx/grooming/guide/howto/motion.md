# Choose how a lock moves in a shot

*Follow the rig, follow its own modelled card, or be simulated.*

Needs: a lock selected. Motion belongs to each lock; a group does not pass it on.

1. Properties, Settings tab, SHOT: `Motion`.
   - Rig mesh: follows its tube of the animated rig mesh (the default).
   - Modelled mesh: follows its own card, animated.
   - Houdini sim: its guide leaves by the node's Sim guides output; the simmed guides come back into "Sim guides".
2. `Side`: left, right or middle in the bone names. Auto reads it from where the lock lies.
3. Top bar: `Bones` draws the chains the next publish would write.

Check: `Anim` on, the lock moves as chosen.

- Modelled mesh does not move: a drawn lock has no card, or the lock's card is not in the animated mesh. Pick Rig mesh.
