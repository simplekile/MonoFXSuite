## [0.1.50] - 2026-12-07

### Houdini
- **MONO Grooming, small mesh pieces**: a stray scrap of the hair mesh (a spine under 0.5 cm, far shorter than the real locks) no longer becomes a lock and no longer takes a patch of scalp and grows long hair there (on the Goat a 0.02 cm piece grew 54,000 strands). Detect leaves it out and says so. In a scene detected before, it grows nothing and its patch stays bare until you run **Detect locks** again.
- **MONO Grooming, winding mesh warning**: a hair mesh piece whose spine zigzags over it is named in a warning, so it can be redrawn.
- **MONO Grooming, speed**: changing a lock's root Width or Depth updates the regions in under 1 s on a dense character (the Goat: about 12 s before). The first such edit after opening a scene still splits every region (about 9-10 s there).
- **MONO Grooming, panel**: All locks, every group and every lock is a row with a **Skin** and a **Guide** cell; the picked cell's layers or effects open under the row and one toolbar acts on it. The Effects tab is gone: effects are added, reordered, hidden, soloed and masked in the Guide stacks. Group rows show a folder icon and how many locks they hold.