# Properties column: one or more locks selected
Shown only while a lock, a group or All locks is selected in the LOCKS tree.

### Properties column (a lock selected)
- **Hide this lock** (checkbox): Its eye is off: not drawn, not cooked for display (Publish still writes it)
- **Flip root** (checkbox): The root is the piece's other end (Detect took the wrong one)
- **Exclude from hair** (checkbox): No hair for this piece (an accessory, a floating strand); mesh and guide still show
- **Reset shape** (button): back to the measured spine (a drawn lock: the curve as drawn); one undo step

### Properties column: tabs (a lock selected)
- **Settings** (button): The settings of the selection: bold = set here
- **Measured** (button): Measured from the hair mesh in the last cook
- **Effects 5** (button): The effects that reach the selection (top acts last)
- **Shading** (button): the hair look of the whole groom and how much lock color shows (whatever is selected)

### Properties column (a lock selected)
- **Density** (setting: slider + field): Strands per cm² of skin (Hair Generate › Density); where locks overlap, their densities add unless the overlap row (Strength / Edge / Stack) shares it
- **Length ×** (setting: slider + field): Multiplies the strands' length
- **Lock width ×** (setting: slider + field): Multiplies the lock's measured width (its hair mesh piece). Not the strand thickness
- **Lock depth ×** (setting: slider + field): Multiplies the lock's measured depth (across the ribbon, square to its width). Not Hair Generate's strand Thickness
- **Twist +** (setting: slider + field): Degrees added to the lock's measured twist along its length
- **Clump** (setting: slider + field): Hair Clump › Blend: 0 no clumping, 1 strands fully gathered into clumps
- **Frizz** (setting: slider + field): Frizz amount (as Guide Process › Frizz): random waves along each strand
- **More** (button): Show or hide: Root to skin, Latest join, Lock depth min, Root spread
- **Root to skin** (setting: slider + field): Where the lock's root floats off the skin (a mesh lying on another lock), this length of it is bent down so its strands grow from the skin, as guides do. Locks whose root touches the skin are never changed. 0: off
- **Latest join** (setting: slider + field): How far along the lock a strand may join it. A strand rooted past this share of the lock's length grows from the lock's root instead, so a lock hanging free past the skin it lies on gets no short strands joining it halfway. 1: off (strands join where their root is)
- **Lock depth min** (setting: slider + field): The lock is at least this share of its width deep, after Lock depth ×: a flat ribbon gets depth, an oval across (full in the middle, none at the edges). 0: off
- **Root spread** (setting: slider + field): How far past its root area (Width x Depth at the root) the lock may grow, in cm along the skin, to fill bald gaps between locks. 0: the root area only

### Properties column › OVERLAP (a lock selected)
- **Add** (button): Stack 1: where this lock overlaps another lock that adds too, both grow at full density
- **Blend** (button): Stack 0, Edge 0, Strength 1: the overlap is shared, more of it to the lock whose root is nearer
- **Split** (button): Stack 0, Edge 1, Strength 1: the overlap is cut by distance, each part to the nearer lock; the other locks' roots stay out of this lock's root area
- **Win** (button): Stack 0, Edge 0, Strength 4: this lock claims most of the overlap (about 80 / 20 next to a lock of Strength 1; it is relative); the other locks' roots stay out of its root area
- **Strength** (setting: slider + field): How strongly this lock claims skin it overlaps with others (0-4): the share goes by Strength / distance from each root
- **Edge** (setting: slider + field): 0: the overlap blends from one lock to the other; 1: it is cut by distance, each part to the stronger claim
- **Stack** (setting: slider + field): 1: on another lock that stacks too, both grow at full density (they add); 0: the overlap is shared. Between a 1 and a 0 the overlap is shared

### Properties column › LOOK (a lock selected)
- **Section shape** (menu): The lock's cross-section shape (Section shape effect): pick a shape, or Edit for keys along the strand. From tool default

### Properties column › SHOT (a lock selected)
- **Motion** (menu): How this lock moves in a shot. Rig mesh: it follows its tube of the animated rig mesh (input 2). Modelled mesh: it follows its own modelled card, animated in input 2 beside the tubes, roots on the animated scalp (input 4); without its card in input 2 it stays at rest on the skin. Houdini sim: its guide goes out on output 4 (Sim guides) for a Vellum hair sim, and the simmed guide wired into input 4 carries it, roots on the scalp; with nothing wired it follows the rig mesh.
- **Side** (menu): The side its bones end in: .l, .r or .x (Auto-Rig Pro's names). Auto: from where the lock lies against the head's centre plane (left = the character's left, +X). The side is frozen with the bone names at the first publish; after that a change reaches the bones through Rename bones (the lock's menu).

### Properties column: tabs (a setting has its own value)
- **Settings 1 set** (button): The settings of the selection: bold = set here

### Properties column (a setting has its own value)
- **Reset** (button): take the value from the levels below again

## After a click on the Effects tab

### Properties column
- **Frizz** (button): Open it in the lock row's Guide stack
- **Length** (button): Open it in the lock row's Guide stack
- **Lock tilt** (button): Open it in the lock row's Guide stack
- **Clump** (button): Open it in the lock row's Guide stack
- **Section shape** (button): Open it in the lock row's Guide stack

## After a click on the Shading tab

### Properties column
- **On** (checkbox): Shade: every lock drawn as strands at its real width, in one hair color with darker roots and lighter tips, under a hair material with a live highlight (view only, not saved). Properties › Shading sets the look

### Properties column › HAIR
- **Hair color** (menu): The hair color this lock draws in while Shade is on (a group's reaches its locks; none = the groom's hair color). View only: never in the hair or the publish
- **Natural** (button): Today's look as a ramp: darker roots, lighter tips, all following Hair color (one undo step)
- **Ombré** (button): Hair color at the roots fading to a light dyed colour at the tip (one undo step)
- **Two-tone** (button): A hard change at the middle: Hair color, then a light dyed colour (one undo step)
- **Tips** (button): Frosted tips: the last 15 % lighten to a pale colour (one undo step)
- **Roots** (button): A dark regrowth band at the roots, then Hair color (one undo step)
- **Smooth** (button): Keys blend softly into each other
- **Linear** (button): Keys blend in straight lines
- **Hard** (button): No blend: each key's color holds until the next key (bands)
- **Random** (setting: slider + field): A random brightness per strand

### Properties column › MATERIAL
- **Roughness** (setting: slider + field): The material's roughness: low is a sharp highlight
- **Rough random** (setting: slider + field): A random roughness per strand (five materials, stepped)
- **Rough min** (setting: slider + field): The lowest roughness a strand gets from the random
- **Metallic** (setting: slider + field): the highlight takes the hair color
- **Reflect** (setting: slider + field): How strong the highlight is
- **Reset look here** (button): This level's own look and Hair color off: it follows its group / All locks again (one undo step)
