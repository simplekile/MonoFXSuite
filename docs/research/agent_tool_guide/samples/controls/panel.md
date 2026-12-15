# Panel: always there

### Top line (node)
- **mono_grooming1** (button): /obj/char_Helen/mono_grooming1: click for the MONO Grooming nodes in the scene
- **Follow selection** (icon button): selecting another MONO Grooming node in the Network Editor opens it here. Other nodes change nothing; it waits while you drag, paint, edit points or draw a lock (on)

### Top bar
- **Guides** (menu): Display of every lock without its own (right click a row › Display). Hair preview: 10% of the strands, at most 20,000
- **Rest** (button): the groom as modelled, edits are fast
- **Anim** (button): the hair follows the animated hair mesh wired into input 3 (Point Deform), as in the shot; each edit deforms it again. Edit points, Draw lock and Paint go back to Rest when they start
- **Isolate** (icon button): show the selected locks or group alone (I). I on other locks isolates them instead; Esc or I again shows everything. Eyes stay as they are
- **X-ray (X)** (icon button): while you edit, the other locks are see-through bands so the selection stands out and edits stay quick. Off: every lock as real strands, to judge the selection inside the groom (edits slower). How see-through: Settings › X-ray
- **Bones** (icon button): draw the chains the next publish would export (joints as small spheres, bones in the lock's colour, gone chains grey). View only; Display › Bones too
- **Shade** (icon button): every lock drawn as strands at its real width, in one hair color with darker roots and lighter tips, under a hair material with a live highlight (view only, not saved). Properties › Shading sets the look

### SHELLS section (above the tree)
- **Cap** (button): Add a cap: click its crown on the scalp, then drag its points and rings where they go (the Shell tool)
- **Sheet** (button): Add a sheet: drag across the scalp for its line, then down to where it ends (the Shell tool)

### LOCKS tree
- **New density layer** (icon button): on the selected row (All locks, a group, one lock)
- **New paint layer** (icon button, greyed in this state): in the selected density layer's mask (a fill layer: right click)
- **Move up** (icon button, greyed in this state): the layer (the upper layer wins)
- **Move down** (icon button, greyed in this state): the layer
- **Delete** (icon button, greyed in this state): the layer (Del); a density layer goes with its mask; a drawn lock; missing locks. Ctrl+Z brings it back
- **Collapse all** (icon button): the groups and every open stack

### Bottom bar
- **Detect locks** (button): find the locks in the hair mesh again; each keeps its id and settings by name, then root position, then shape
- **Update regions** (button): give each lock its growth region on the skin again. Regions stay as they are until you update them, so an edit never moves another lock's hair
- **Publish** (button): 04_grooming/publish/vNNN/char_<name>_grooming_publish.usd: every lock, hidden or not; never overwrites
