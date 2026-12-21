# Properties column

What can be set on the selected lock, group or All locks. Empty until a row is selected in the LOCKS tree.

On this page: [Properties](#properties) · [Properties › tabs](#properties--tabs) · [Properties › OVERLAP](#properties--overlap) · [Properties › SHAPE](#properties--shape) · [Properties › SHOT](#properties--shot) · [A row with its own value](#a-row-with-its-own-value) · [Several locks](#several-locks) · [A drawn lock](#a-drawn-lock) · [A group](#a-group) · [A missing lock](#a-missing-lock) · [Shading tab › Properties](#shading-tab--properties) · [Shading tab › Properties › HAIR](#shading-tab--properties--hair) · [Shading tab › Properties › MATERIAL](#shading-tab--properties--material)

## Properties

| Control | What it does |
|---|---|
| **Hide this lock** (checkbox) | Its eye is off: not drawn, not cooked for display (Publish still writes it) |
| **Flip root** (checkbox) | The root is the piece's other end (Detect took the wrong one) |
| **Exclude from hair** (checkbox) | No hair for this piece (an accessory, a floating strand); mesh and guide still show |
| **Reset shape** (button) | Back to the measured spine (a drawn lock: the curve as drawn); one undo step |
| **Density** (slider and field) | Strands per cm² of skin (Hair Generate › Density); where locks overlap, their densities add unless the overlap row (Strength / Edge / Stack) shares it |
| **Thickness** (slider and field) | How thick each strand is, in mm (Hair Generate › Thickness), times the Thickness ramp under it. Set nowhere: the node's Strand width. Drawn in the viewport, published and cached in shots |
| **Thickness ramp: Interpolation for all points** (icon, no words on screen) | Interpolation for all points |
| **Thickness ramp: Reverse domain** (icon, no words on screen) | Reverse domain: the curve mirrored, end to end |
| **Thickness ramp: Complement ramp** (icon, no words on screen) | Complement ramp: every value becomes 1 minus it |
| **Thickness ramp: Presets** (icon, no words on screen) | Presets |
| **Thickness ramp: Grayscale view** (icon, no words on screen) | Grayscale view: the values as a gradient |
| **Thickness ramp: Remove point** (icon, no words on screen) | Remove point (Del) |
| **Thickness ramp: Add point** (icon, no words on screen) | Add point: after the selected one |
| **Thickness ramp: Hide controls** (icon, no words on screen) | Hide controls |
| **Thickness ramp: Maximize ramp** (icon, no words on screen) | Maximize ramp |
| **Thickness ramp: Point No.** (field) | The point the fields below show |
| **Thickness ramp: Position** (field) | The point's place along the ramp |
| **Thickness ramp: Value** (field) | The point's height |
| **Interpolation** (menu) | How the curve goes from this point to the next |
| **Lock width ×** (slider and field) | Multiplies the lock's measured width (its hair mesh piece). Not the strand thickness |
| **Lock depth ×** (slider and field) | Multiplies the lock's measured depth (across the ribbon, square to its width). Not Hair Generate's strand Thickness |
| **Twist +** (slider and field) | Degrees added to the lock's measured twist along its length |
| **More** (button) | Show or hide: Root to skin, Latest join, Lock depth min, Root spread |
| **Root to skin** (slider and field) | Where the lock's root floats off the skin (a mesh lying on another lock), this length of it is bent down so its strands grow from the skin, as guides do. Locks whose root touches the skin are never changed. 0: off |
| **Latest join** (slider and field) | How far along the lock a strand may join it. A strand rooted past this share of the lock's length grows from the lock's root instead, so a lock hanging free past the skin it lies on gets no short strands joining it halfway. 1: off (strands join where their root is) |
| **Lock depth min** (slider and field) | The lock is at least this share of its width deep, after Lock depth ×: a flat ribbon gets depth, an oval across (full in the middle, none at the edges). 0: off |
| **Root spread** (slider and field) | How far past its root area (Width x Depth at the root) the lock may grow, in cm along the skin, to fill bald gaps between locks. 0: the root area only |

## Properties › tabs

| Control | What it does |
|---|---|
| **Settings** (tab) | The settings of the selection: bold = set here |
| **Measured** (tab) | Measured from the hair mesh in the last cook |
| **Effects** (tab) | The effects that reach the selection (top acts last) |
| **Shading** (tab) | The hair look of the whole groom and how much lock color shows (whatever is selected) |

## Properties › OVERLAP

| Control | What it does |
|---|---|
| **Add** (button) | Stack 1: where this lock overlaps another lock that adds too, both grow at full density |
| **Blend** (button) | Stack 0, Edge 0, Strength 1: the overlap is shared, more of it to the lock whose root is nearer |
| **Split** (button) | Stack 0, Edge 1, Strength 1: the overlap is cut by distance, each part to the nearer lock; the other locks' roots stay out of this lock's root area |
| **Win** (button) | Stack 0, Edge 0, Strength 4: this lock claims most of the overlap (about 80 / 20 next to a lock of Strength 1; it is relative); the other locks' roots stay out of its root area |
| **Strength** (slider and field) | How strongly this lock claims skin it overlaps with others (0-4): the share goes by Strength / distance from each root |
| **Edge** (slider and field) | 0: the overlap blends from one lock to the other; 1: it is cut by distance, each part to the stronger claim |
| **Stack** (slider and field) | 1: on another lock that stacks too, both grow at full density (they add); 0: the overlap is shared. Between a 1 and a 0 the overlap is shared |

## Properties › SHAPE

| Control | What it does |
|---|---|
| **Section shape** (menu) | The lock's cross-section shape: pick a shape, or Edit for keys along the strand. From tool default |
| **Edit points** (button) | Each handle's tilt is set in Edit points (Enter), in the viewport |

## Properties › SHOT

| Control | What it does |
|---|---|
| **Motion** (menu) | How this lock moves in a shot. Rig mesh: it follows its tube of the animated rig mesh (input 2). Modelled mesh: it follows its own modelled card, animated in input 2 beside the tubes, roots on the animated scalp (input 4); without its card in input 2 it stays at rest on the skin. Houdini sim: its guide goes out on output 4 (Sim guides) for a Vellum hair sim, and the simmed guide wired into input 4 carries it, roots on the scalp; with nothing wired it follows the rig mesh. |
| **Side** (menu) | The side its bones end in: .l, .r or .x (Auto-Rig Pro's names). Auto: from where the lock lies against the head's centre plane (left = the character's left, +X). The side is frozen with the bone names at the first publish; after that a change reaches the bones through Rename bones (the lock's menu). |

## A row with its own value

| Control | What it does |
|---|---|
| **Lock width ×** (field) | Set here. Each value comes from the lock, else its group, else All locks, else the tool's own default. Right click: Reset |
| **Reset** (button) | Take the value from the levels below again |

## Several locks

| Control | What it does |
|---|---|
| **Hide these locks** (checkbox) | Its eye is off: not drawn, not cooked for display (Publish still writes it) |
| **Lock width ×** (field) | The picked locks differ. Each value comes from the lock, else its group, else All locks, else the tool's own default. Right click: Reset |

## A drawn lock

| Control | What it does |
|---|---|
| **Width** (field) | Width at the root, cm (the footprint follows the width: Update regions) |
| **Depth** (field) | Depth at the root, cm (the footprint follows the width: Update regions) |
| **Tip taper** (field) | The share of the width and depth left at the tip; 0 = pointed, 1 = as wide as the root |
| **Curve** (menu) | Through points: the curve goes through every handle (Catmull-Rom); Smooth (B-spline): a cubic B-spline: the handles pull the curve towards them, it never kinks; Bezier: each handle has two arms: drag them to bend the curve (as Houdini's Curve SOP or a Pen tool). A change keeps the shape as closely as the new curve can; one undo step |
| **Measure from its card** (button) | The card's width, depth and twist onto each handle (the lock's own card, else the nearest card no lock holds); one undo step |
| **Delete lock** (button) | Delete lock (Del): its skin goes back to its neighbours; one undo step |

## A group

| Control | What it does |
|---|---|
| **Hide this group** (checkbox) | Its eye is off: not drawn, not cooked for display (Publish still writes it) |

## A missing lock

| Control | What it does |
|---|---|
| **Keep the name** (button) | The lock that takes the settings takes this name too (Detect still matches it by its piece) |
| **the lock to give them to** (menu) |  |
| **Give settings to** (button) | Give its settings to this lock (usually a new lock that is the same piece renamed or reshaped); the lock keeps its own settings the missing lock does not set |
| **Delete** (button) | Forget it and its settings (Del; Ctrl+Z brings it back) |

## Shading tab › Properties

| Control | What it does |
|---|---|
| **Shade** (on / off button) | Every lock drawn as strands at its real width, in one hair color with darker roots and lighter tips, under a hair material with a live highlight (view only, not saved). Properties › Shading sets the look |
| **Lock color** (field) | The tool's default. |

## Shading tab › Properties › HAIR

| Control | What it does |
|---|---|
| **Hair color** (menu) | The hair color this lock draws in while Shade is on (a group's reaches its locks; none = the groom's hair color). View only: never in the hair or the publish |
| **Natural** (button) | Today's look as a ramp: darker roots, lighter tips, all following Hair color (one undo step) |
| **Ombré** (button) | Hair color at the roots fading to a light dyed colour at the tip (one undo step) |
| **Two-tone** (button) | A hard change at the middle: Hair color, then a light dyed colour (one undo step) |
| **Tips** (button) | Frosted tips: the last 15 % lighten to a pale colour (one undo step) |
| **Roots** (button) | A dark regrowth band at the roots, then Hair color (one undo step) |
| **Smooth** (button) | Keys blend softly into each other |
| **Linear** (button) | Keys blend in straight lines |
| **Hard** (button) | No blend: each key's color holds until the next key (bands) |
| **Random** (slider and field) | A random brightness per strand |

## Shading tab › Properties › MATERIAL

| Control | What it does |
|---|---|
| **Roughness** (slider and field) | The material's roughness: low is a sharp highlight |
| **Rough random** (slider and field) | A random roughness per strand (five materials, stepped) |
| **Rough min** (slider and field) | The lowest roughness a strand gets from the random |
| **Metallic** (slider and field) | The highlight takes the hair color |
| **Reflect** (slider and field) | How strong the highlight is |
| **Reset look here** (button) | This level's own look and Hair color off: it follows its group / All locks again (one undo step) |
