# Start a groom from a hair mesh

*From a scalp and a modelled hair mesh to the first hair.*

Needs: a scalp with UVs and a hair mesh, one connected piece a lock, in Houdini as SOPs.

1. Shelf MonoFX > Grooming. It opens the selected MONO Grooming node, else the first one in the scene, else makes one.
2. Network Editor: wire the scalp into the node's first input, "Scalp (UV)", and the hair mesh into "Hair mesh (rest)".
3. Bottom bar: `Detect locks`. The first time it also gives each lock its area of the scalp.
4. The viewport draws Hair, every strand. Slow on this head: top bar, `Display` > Hair preview (a tenth of the strands).

Check: the line at the bottom says how many locks it found, and the LOCKS tree lists them.

- "No hair mesh wired": wire it, or draw the locks instead ([draw_a_lock.md](draw_a_lock.md)).
- A lock's root is at the wrong end: select it, Properties > `Flip root`.
- A piece is not hair (a hairband): select it, Properties > `Exclude from hair`.
