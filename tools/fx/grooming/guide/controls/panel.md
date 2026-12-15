# Panel: what is always there

The bars, the SHELLS section and the buttons of the LOCKS tree.

On this page: [Page bar](#page-bar) · [Node line](#node-line) · [Top bar](#top-bar) · [SHELLS](#shells) · [LOCKS tree](#locks-tree) · [Bottom bar](#bottom-bar) · [After Detect locks](#after-detect-locks) · [While isolated](#while-isolated) · [Bones strip](#bones-strip) · [Node settings](#node-settings)

## Page bar

| Control | What it does |
|---|---|
| **Groom** (button) | The groom of one node: its locks, skin, effects and Publish |
| **Shot** (button) | The grooms of a shot: bring each character's published groom onto its anim and cache it |

## Node line

| Control | What it does |
|---|---|
| **the node's name** (button) | /obj/char_Helen/mono_grooming1: click for the MONO Grooming nodes in the scene |
| **Follow selection** (icon, no words on screen) | Selecting another MONO Grooming node in the Network Editor opens it here. Other nodes change nothing; it waits while you drag, paint, edit points or draw a lock (on) |

## Top bar

| Control | What it does |
|---|---|
| **Display** (menu) | Display of every lock without its own (right click a row › Display). Hair preview: 10% of the strands, at most 20,000 |
| **Rest** (button) | The groom as modelled, edits are fast |
| **Anim** (button) | The hair follows the animated hair mesh wired into input 3 (Point Deform), as in the shot; each edit deforms it again. Edit points, Draw lock and Paint go back to Rest when they start |
| **Isolate** (icon, no words on screen) | Show the selected locks or group alone (I). I on other locks isolates them instead; Esc or I again shows everything. Eyes stay as they are |
| **X-ray** (icon, no words on screen) | While you edit, the other locks are see-through bands so the selection stands out and edits stay quick. Off: every lock as real strands, to judge the selection inside the groom (edits slower). How see-through: Settings › X-ray |
| **Bones** (icon, no words on screen) | Draw the chains the next publish would export (joints as small spheres, bones in the lock's colour, gone chains grey). View only; Display › Bones too |
| **Shade** (icon, no words on screen) | Every lock drawn as strands at its real width, in one hair color with darker roots and lighter tips, under a hair material with a live highlight (view only, not saved). Properties › Shading sets the look |

## SHELLS

| Control | What it does |
|---|---|
| **Cap** (button) | Click its crown on the scalp, then drag its points and rings where they go (the Shell tool) |
| **Sheet** (button) | Drag across the scalp for its line, then down to where it ends (the Shell tool) |

## LOCKS tree

| Control | What it does |
|---|---|
| **New density layer** (icon, no words on screen) | On the selected row (All locks, a group, one lock) |
| **New paint layer** (icon, no words on screen, greyed until it can act) | In the selected density layer's mask (a fill layer: right click) |
| **Move up** (icon, no words on screen, greyed until it can act) | The layer (the upper layer wins) |
| **Move down** (icon, no words on screen, greyed until it can act) | The layer |
| **Delete** (icon, no words on screen, greyed until it can act) | The layer (Del); a density layer goes with its mask; a drawn lock; missing locks. Ctrl+Z brings it back |
| **Filter: name, or new, check, hidden, edited, drawn, own, excluded** (field) | Shows the locks whose name holds the text. Words: new, check (match to check), hidden, edited (shape edited), drawn, own (own settings), excluded, flipped |
| **Collapse all** (icon, no words on screen) | The groups and every open stack |

## Bottom bar

| Control | What it does |
|---|---|
| **Detect locks** (button) | Find the locks in the hair mesh again; each keeps its id and settings by name, then root position, then shape |
| **Update regions** (button) | Give each lock its growth region on the skin again. Regions stay as they are until you update them, so an edit never moves another lock's hair |
| **vNNN?** (field) | Publish version (vNNN). Empty: the adapter picks the scene's version |
| **Publish** (button) | 04_grooming/publish/vNNN/char_<name>_grooming_publish.usd: every lock, hidden or not; never overwrites |

## After Detect locks

A line over the tree, while locks are new or to check.

| Control | What it does |
|---|---|
| **Confirm all** (button) | Accept every new and to-check lock as Detect locks matched it (one undo step) |

## While isolated

A line over the tree.

| Control | What it does |
|---|---|
| **Show all Esc** (button) | Show every lock again |

## Bones strip

In place of the bottom bar when Publish would change the bone chains.

| Control | What it does |
|---|---|
| **Show** (button) | Show these locks alone in the tree, each with what happens to its chain |
| **Back** (button) | Back to the groom without publishing (Esc) |
| **Publish** (button) | Publish with these chains: new ones get their names now, frozen ones keep theirs |

## Node settings

File > Node settings and undo cache…

| Control | What it does |
|---|---|
| **Back** (icon, no words on screen) | To the selection's Properties |
| **Fit lookup per lock** (on / off button) | Each lock looks its strands up on its own mesh piece: a third less to cook per lock. Off: the whole hair mesh, as v0.1 did |
| **Undo cache, GB** (field) | 0.01 to 16 GB; a typed value outside is brought inside |
| **Deformed undo, GB** (field) | 0.01 to 16 GB; a typed value outside is brought inside |
