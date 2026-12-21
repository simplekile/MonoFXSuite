# Publish the groom

*Writes every lock to 04_grooming/publish/vNNN, hidden or not. It never overwrites a version.*

Needs: every piece detected, and the Houdini scene saved inside the asset's 04_grooming folder.

1. Bottom bar: the version field shows the next version. Type another if needed (v012).
2. `Publish`.
3. A warning shows beside the button (hidden locks, locks to check, regions out of date, groups or locks renamed or
   gone since the last version): fix it, or click `Publish` again to go on.
4. The bones strip shows: the bone chains change. `Show` lists the locks, `Back` stops, `Publish` in the strip goes on.

Check: the bottom line says "Published", the version and the path.

- In the USD each lock is one prim, /groom/\<group>/\<lock>. Lookdev binds a material on the group: it reaches all its
  locks, in the asset and in shots.
- "... renamed" or "... gone ... materials bound there need binding again": lookdev binds the new prim. Names back as
  they were, the note goes.
- No `Publish`, but `Open in Shot`: the panel is on a shot's node. Pick the asset's node in the node line.
- "Not published: ... not detected": `Detect locks` first.
- "Not published" with another reason: nothing was written. The line says what to fix.
