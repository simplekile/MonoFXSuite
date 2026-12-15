# Rename the bones of a lock

*Gives a lock's bones a new name at the next publish. Animation made on the old names breaks.*

Needs: the lock selected, and the rigger's and animator's yes when the groom was published before.

1. Change what the bones are named after: the lock's `Side`, or its name (it comes from the hair mesh's piece).
2. Right click its row > Rename bones. The first click only warns.
3. Right click its row > Rename bones again: the new names are taken at the next publish.

Check: the bones strip of the next Publish counts them as renamed.

- "No published bones yet": nothing to do, the next publish names them after the lock.
- Without this a published lock keeps its old bone names, even when the lock is renamed. Its hair prim in
  the USD (/groom/\<group>/\<lock>) does take the new name: a material bound on that lock needs binding again.
