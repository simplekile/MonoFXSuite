# Changelog

## [Unreleased]

### Houdini
- **MonoFX Loader, cloth after a Merge**: with a cloth cache on, the garment went back to the Blender anim after a Merge or a Graft Stages below the loader (as the shot layout wires it), and in the USD written from there for the render, with no error. It now follows the cache everywhere. A cloth cache without time samples never showed at all, not even at the loader; it does now. Saved scenes need nothing but the new version; a loader baked to plain nodes before must be upgraded and baked again.
- **MonoFX Loader, assets made with Component Builder**: a lookdev whose meshes sit behind a payload or a reference is now seen as the complete asset, so Source Asset no longer loads the UV publish beside it (every mesh was there twice). Its meshes show in the Manager and get subdivision `none` like every other asset's.
- **Auto Material**: a base colour map named `_Color_ACEScg`, as Monos Painter names it, was loaded from a texture folder as sRGB, so it rendered far too dark. The colour space in a name now counts for every naming. A material built before is put right by the next Create or Update that reaches it, and a colour space set by hand stays. For a library already at the latest publish ("Nothing to change"), select it and drag its textures folder into the Network Editor again.
- **MONO Grooming, rename a lock**: double-click a lock's name in the panel, press F2 on its row, or right click > Rename. The hair is not grown again and Ctrl+Z takes it back; Detect and a new hair mesh still find the lock. In the published USD the lock takes the new name, so a material bound on the old one needs binding again (the panel and Publish say so); bones keep their names until Rename bones.
- **MONO Grooming**: a click on a lock's, a group's or All locks' name in the panel now deselects the picked Skin / Guide cell, so the buttons and menus go by the rows selected. The open stack stays open.
- **MONO Grooming, locks cut on a slant**: where a card of the hair mesh ends on a slant, the lock's mesh (Mesh display, output 2 and the published mesh) now follows that edge down to the card's own point, instead of ending in steps or a square stub, and the hair fills the same shape. Where such a lock also bends sharply near its end, its mesh no longer folds through itself there. Locks that end in a point are as before. A lock measured before keeps its shape: right click it, Measure again from the mesh.
- **MONO Grooming, draw from a card**: right click a lock of the hair mesh > Draw from its card turns it into a drawn lock along its card, root on the skin, with as few handles as hold the card's middle. Measure from its card then puts the card's width, depth and twist on each handle. Several locks at once; one undo step each.
- **MONO Grooming, curves for drawn locks**: Curve on the Draw lock toolbar, in Edit points and in Properties picks Through points (as before), Smooth (a B-spline the handles pull on) or Bezier (two arms a handle). With the Pen, click and drag pulls a Bezier point's arms out; in Edit points drag an arm's tip (Alt: one arm alone). Changing the curve keeps the shape as closely as it can. Scenes saved before open the same. The Pen now shows the lock as it is drawn when no shell is picked, and the Curve box in the toolbar shows the lock's own curve each time Edit points is entered.
- **MONO Grooming, guides of locks cut on a slant**: the guide of such a lock now runs down its middle to the middle of the end edge, instead of hooking out to the card's point, and the strands flow with it: each one ends at the edge and none runs across the others. The hair fills the card's end from corner to corner. The published rig mesh and bones of these locks end there too. Measure again from the mesh to get it on locks measured before.

### Blender
- **Drop a ZBrush file**: drag a `.ztl` onto the 3D View and every subtool shows see-through in a few seconds, without ZBrush. Click the ones you need on the model (they turn orange), then Import on the bar at the bottom of the view: only those are read, with their names, polypaint, UVs, and polygroups as Face Sets. Pick more, or Done to clear the rest. The bar says how many faces to expect; its Faces button sets how much of the sculpt comes in, the scale and Flip V (for a texture that lands upside down). Blender stays usable while a file is read, Esc cancels, Ctrl+Z goes back a step.
- **Import a whole ZBrush file**: File > Import > ZBrush Tool. A heavy subtool saved without lower levels can be reduced (it loses UVs and polygroups). Hidden subtools come in too.


## [0.1.56] - 2026-12-17

### Houdini
- **MONO Grooming, measure from the mesh**: right click a lock > Measure from the mesh reads its width, depth, tilt and outline along its card of the hair mesh, down to the card's tip, so the hair fills the modelled shape. Properties has a Measured tab.
- **MONO Grooming, hair rig**: Publish also writes a rig of the groom: a light rig mesh and its bone chains. The panel's Bones button draws the chains, a strip before Publish says which would change, and published bones keep their names until Rename bones. Side says left, right or middle in the names.
- **MONO Grooming, motion per lock**: in a shot a lock follows the animated rig mesh, its own modelled card (Modelled mesh), or guides simulated in Houdini (Houdini sim, out by the Sim guides output and back into the Sim guides input).
- **MONO Grooming, draw locks on a shell**: Tools > Add cap or Add sheet makes a surface over the head, with rings and points to drag, Mirror X and a parting; locks drawn on it lie at that height. Pen (O) draws a lock handle by handle.
- **MONO Grooming, node picker**: the line at the top of the panel lists the scene's grooming nodes and switches between them. Follow selection, on by default, opens the one you select in Houdini.
- **MONO Grooming, Properties in tabs**: Settings, Measured, Effects and Shading, with a mark on each value set on this row and a Reset beside it. Text fields take numbers as Houdini's do, and every number has a hard limit.
- **MONO Grooming, hair look per lock**: hair colour, its ramp from root to tip and the highlight can differ by lock or group (Shading tab). Viewport only, never published.
- **MONO Grooming, overlap**: where two locks' roots share skin, Add, Blend, Split or Win, with Strength, Edge and Stack, replaces Exclusive.
- **MONO Grooming, speed**: picking, editing and playing a shot wait less.
- **MONO Grooming, effects start empty**: a new groom has no effects. Add Clump, Length, Frizz, Curl, Kink or Bend to All locks, a group or a lock: from the + on a row or a right click on its Guide cell (with a search), or the buttons of Display > Effect shelf. A right click on a Skin cell adds a density layer or its masks. A new Clump starts at Blend 0.2, the light clumping every groom had; it was 1, fully gathered.
- **MONO Grooming, a quieter panel**: the SHELLS section and the effect buttons over the LOCKS tree are hidden by default. Display > Shells and Display > Effect shelf bring them back, remembered for you. A node that has shells still shows them; Tools > Add cap and Add sheet make the first one.
- **MONO Grooming, masks from a Skin cell**: Add paint mask and Add fill mask in a Skin cell's menu were always greyed; they now add to the row's density layer, and ask which one when there are several. The Effects menu has both too, and its Add effect list, which added nothing, works.
- **MONO Grooming, one rule for effects**: the same kind on a lock takes the place of the one on its group, and that one of All locks'. It starts with the same numbers. "Add on top instead" runs both; deleting the lower one brings the one above back. Properties, Effects says what reaches a lock, with Make own.
- **MONO Grooming, move and copy effects**: drag an effect onto another row to move it, Ctrl + drag to copy it; a tag says what the drop will do. Move to and Copy to are in its right-click menu. Each is one undo step.
- **MONO Grooming, settings**: Clump, Frizz and Length are no longer settings, they are effects. Copy settings therefore no longer carries them: use Copy to. Section shape and Tilt moved to Properties, Shape. Scenes and publishes made before keep their hair: their values become effects when they open. Solo now hides those effects too.
- **MONO Grooming, strand thickness**: Thickness (mm), beside Density in Properties, sets how thick the strands are on a lock, a group or All locks, and the Thickness ramp under it how that changes from root to tip: Taper to a point, Thick middle (half at the root, full through the middle, as Helen's hand groom) and Even, in the gear's menu with Houdini's own presets, or your own points. The ramp works as Houdini's ramp parameter: an interpolation for every point (Constant, Linear, Catmull-Rom, Monotone Cubic, Bezier, B-Spline, Hermite), Point No. / Position / Value, reverse, complement, Houdini's presets, the same mouse and keys, and the same curve on the strands. The number and the ramp are inherited apart. The viewport, Quick shade, Publish and a shot's cache use them. Set nowhere, the hair is as before: the node's Strand width, thinner to a point at the tip. Scenes that used Strand root and Strand tip open with the same strands.
- **MONO Grooming, effect ramps**: an effect's ramps (Along strand, and Clump's Profile) work as Thickness's, with Houdini's interpolations, fields, presets and mouse. Clump's Profile holds up to 8 points. Grooms made before keep their strands.
- **MONO Grooming, drags show the hair**: while you move, rotate or scale a handle, turn or size a section, or drag Width or Depth, the lock's own hair follows the hand in its own colour instead of a few yellow strands; the old hair and the outline are out of the way until you let go. Many or very full locks draw part of their strands while dragged. In Edit, a lock shown as hair no longer has the yellow tint over it, so its colour stays the same from press to release. Esc puts it all back. Mesh and Guides display are as before.
- **MONO Grooming, picking a lock**: less wait on every pick, most with X-ray's whole groom as strands (X on), and on clearing a pick: the node now keeps the whole groom's strands ready while locks are picked, about 0.4 GB more memory on a groom of 6.5 million points. What is drawn is unchanged.
- **MONO Grooming, measured locks without a step**: a lock measured from its card no longer has a step across it where it is near round (hair, Mesh display, output 2 and the rig mesh), nor a flared root where the card's first edge loops lie close together. A node measured before keeps its shape: right click the locks, Measure again from the mesh.
- **MONO Grooming, Display**: a new node draws Hair, every strand, instead of Hair preview. Saved scenes keep the display they had.
- **MONO Grooming, lighter mesh**: the mesh made for a measured lock (Mesh display, output 2 and the published mesh) has at most 24 sides instead of about 120, about a fifth of the faces, with the same shape. Grooms already made change by themselves; the hair does not change.
- **MONO Grooming, strand count**: the Strands number in Properties now counts the strands that grow on a lock's root oval. With Root spread 0 it was too low, by a third over Helen's whole groom. The hair is unchanged.
- **MONO Grooming, open tip**: on a measured lock the last handle's Width and Depth now set the tip itself: 0 is gathered to a point, 1 as wide as the lock before its tip, up to 2. Open, the lock keeps its full length and Clump's small clumps stay apart to the strands' ends; the made mesh and the rig mesh open with it. A lock whose tip was never set is unchanged. A width or depth multiplier that was on a measured lock's last handle is dropped (it follows the handle before it).
- **MONO Grooming, section ellipse in Edit points**: at a lock's first and last handle the ellipse now shows the real section (an open tip's was drawn about half as wide and off to one side). The width and depth grips sit on the ellipse's own edge and follow it while you drag; on a small section they keep clear of the handle, and zoomed in close they stay inside the viewport. The hair is unchanged.
- **MONO Grooming, mesh at the root**: each lock's mesh now opens to the width and depth its hair has at the root, instead of narrowing to the card's tapered end, and the root handle's section ellipse and grips show that size. Mesh display, output 2 and the published mesh change at the root; the hair and the rig mesh do not.
- **MONO Grooming, result line**: a long message beside the action bar's buttons now takes all the free width instead of half of it, so it is cut only when two lines really do not hold it.
- **MONO Grooming, Publish**: each lock is now at `/groom/<group>/<lock>` in the groom USD, so a lookdev material on a group reaches all its locks, in the asset and in shots. Before writing, Publish says which groups and locks of the last publish were renamed or are gone.
- **MONO Grooming, Shot page**: a second page of the panel (Groom | Shot) lists every character of a shot. One button brings each one's published groom onto its anim and caches it as a new version in `02_fx/groom/publish`, with progress, time left and Cancel. The list says when a newer groom or anim is out, when hair was changed after its cache, and which caches are current. Grooms published before this version must be published once more to be used in a shot.
- **MONO Grooming, checks before a shot's cache**: a character waits for a second click when locks stay at rest, the animated scalp is not found, or the anim's hair is away from its head (a wrong anim publish; the line gives the distance). Show them in Groom selects the locks and frames them where the character stands.
- **MONO Grooming, Publish**: refuses a node that belongs to a shot, so a shot's hair cannot become a new version of the asset. On such a node the panel shows Open in Shot instead, which opens the Shot page on that character.
- **MonoFX Loader, hair without a material**: the node now says "the lookdev gives no hair a material" when the lookdev binds no prim of the groom it loads.
- **MonoFX Loader, groom of an asset**: loads MONO Grooming's publish (`<asset>_grooming_publish`); a groom version with files but none to load is now said on the node and in the manager instead of "up to date".
- **MonoFX Loader, hair rig tubes**: the hair rig's tubes that come in with an anim are hidden (they would render over the hair) and do not count as heavy polygons; the eye in the manager shows them.
- **MONO Grooming, shells**: a right click on a shell opens its menu again (Edit, Rename, Duplicate, Mirror in X, Select its locks, Delete).
- **MONO Grooming, user guide**: `tools/fx/grooming/guide/index.md`, with 29 short how-tos and a list of every control made from the panel.
- **MonoFX Loader**: reads publishes with the geometry at `/geo` as well as `/Geo`; the hair driver is hidden in both. Saved scenes are unchanged.
- Known: where a hair card ends on a long slant, a measured lock's Mesh display does not follow the slant at its tip yet.

### Blender
- **Import MONO Hair Rig** (Rig panel): brings in the rig a groom publish wrote, adds animation controls and puts it on the head bone. Importing a newer publish updates the same rig: keys and painted weights stay, and chains that are gone are listed until Remove Gone Chains.
- **Publish Anim**: the hair rig mesh keeps the ids the shot's groom matches on, with no UV maps needed.
- **Geometry root `/geo`**: a new asset hierarchy and a crowd publish now write `/geo` in lower case. Assets that already have `Geo` keep it, nothing is renamed.
- **One spelling per asset**: publishing a model, a rig or an anim stops with a message when its root is `geo` and the asset's UV publish says `Geo` (or the other way round), since the lookdev would not bind.
- **Prepare hierarchy**: the character preset found no hierarchy after making one (it made `geo` and looked for `Geo`); fixed.


## [0.1.55] - 2026-12-11

### Houdini
- **MONO Grooming, Edit points**: Esc, Enter or a double-click right after an undo (Ctrl+Z after a paste) no longer steps on the picks from before the undo, so the focus no longer jumps to the undone lock and back.

### Fusion
- **MonoFX DOF**: each press of Auto Units, Auto Range, Auto Max Radius or Set Focus from Picker is one undo step; Ctrl+Z right after one undid the change made before it.

### Shared / tests
- Grooming GUI checks: a step whose Houdini main thread hangs fails after 150 s with the stack saved, and double-click / Esc checks hold on a loaded machine.


## [0.1.54] - 2026-12-11

### Houdini
- **MONO Grooming, Quick shade**: a **Shade** toggle in the view bar draws every lock as hair strands at their real width in one hair colour, with darker roots, lighter tips and a live highlight, like XGen's viewport. The look (colour presets, sliders, Reset look) is saved with the node; turning Shade on or off is view only and never regrows hair.
- **MONO Grooming, Viewport color**: a lock or group can have its own viewport colour (Settings), inherited from the group; it only changes how Quick shade draws it and is never published. Older grooms open unchanged.
- **MONO Grooming, faster edits**: on the dense Helen, twist and section edits take about 0.24 s instead of 0.66 s, width 0.63 s instead of 0.79 s, a drag tick 0.23 s instead of 0.5 s, and an edit with Mesh display on about 0.25 s instead of 0.8 s. The hair is the same.
- **MONO Grooming, Edit points keys**: **Esc** and **T / R / E** act at once. Esc during a drag no longer lands after the release (stepping Edit back to Select), the first Esc after clicking elsewhere is no longer swallowed, and the HUD names the mode of the key just pressed.
- **MONO Grooming, picking**: a double-click on a spot clicked before no longer flickers to the lock behind first, and a click right after Undo no longer flashes the undone pick.
- **MONO Grooming, automatic roots**: a lock sharing its roots follows an Exclusive neighbour's root move or width change (Helen hair_base_13 kept stale roots).
- **MONO Grooming, Settings**: lists the caches kept beside the hair cache with their size limits; a background update that fails says so on the status and result lines.

### Fusion
- **MonoFX Motion Blur, particles from Karma**: hovering **Render Shutter** now says what to do for particles: Karma's motion vectors from the blurred render are too short on small particles (0.35-0.43 of the motion instead of 0.5), so render the vectors in a pass of their own through a camera with a 0.01 frame shutter and set Render Shutter to 0.01. Measured on 30000 particles curling round a pig head against Karma's own motion blur: edges 0.0293 with those vectors against 0.0451 with the blurred pass's.

### Shared / tests
- MONO Grooming: GUI acceptance split into a part driven by Qt events (the artist's mouse untouched) and a part needing real input.


## [0.1.53] - 2026-12-10

### Houdini
- **MonoFX Loader, camera**: the loaded camera is no longer scaled by 100. In the viewport that scale multiplied the camera's clipping by 100 (near 0.05 cut objects 1-3 m away), and in Karma it made depth of field far too strong. The view through the camera is unchanged (sh025: same position, direction and framing); clipping now means what the node says in the viewport as in Karma.
- **MONO Grooming, hair mesh optional**: the node now needs only the **Scalp (UV)** input. With no **Hair mesh (rest)** wired it grooms locks drawn on the skin: Draw lock, Width and the other settings, Update regions, density layers and Publish work as usual, with no error on the node. **Detect locks** is greyed out and one line under the result line says why (it would otherwise mark every mesh lock missing); the HDA's Detect button says the same on the status bar. A groom with its hair mesh wired is unchanged.
- **MONO Grooming, new drawn locks**: a lock you draw (or duplicate, or paste) now grows the way the lock beside it does: it takes the **Influence mode**, **Influence** and **Max reach** of the nearest lock of its group (else the nearest lock), instead of All locks' values. On the Goat, whose forehead locks reach 2.5 cm while All locks says 6 cm, a lock drawn on the forehead no longer covers it (3,581 strands reaching 6.2 cm from its root before, 1,226 reaching 2.6 cm now). Locks already in the scene keep their settings.
- **MONO Grooming, Max reach**: a lock or group that sets its own Max reach now shows it on its settings (All locks still has it under Advanced).
- **MONO Grooming, Influence**: a selected lock's properties show **Outside root area**, the share of its skin outside its root oval (about the share of its roots). The Influence tooltip says that 0 keeps only the root oval only where the neighbours can take the rest. An Influence layer over locks at Influence 0 says it has no effect on them (a layer only lowers Influence).
- **MONO Grooming, viewport menu**: right click in Edit points (Select or Edit step) now has **Isolate**, **Hide** and **Frame** (also **F**) for the picked locks, and **Flip root**, **Exclude from hair** / **Include in hair** and **Reset shape**. Each change is one undo step.
- **MONO Grooming, lock menu**: a lock's right-click menu adds **Duplicate** (also Ctrl+D in the panel), **Copy settings** / **Paste settings** (onto other locks or a group) and **Move to group** (any group, or a new one).
- **MONO Grooming, group menu**: **Rename** (also F2), **Exclude group from hair** / **Include group in hair** and **Delete group**. Deleting a group deletes its drawn locks and moves its mesh locks into **Deleted locks**, a group at the end of the tree that grows no hair; Move to group brings one back, Ctrl+Z brings it all back.
- **MONO Grooming, Give settings**: a **Keep the name** tick (first in the Give settings menu, and in a missing lock's properties) gives the lock that takes the settings the missing lock's name too; Detect still finds it by its piece. The tick is remembered.
- **MONO Grooming, Publish**: no longer warns "The layer imported from SOPs has no save path set"; the published files are the same.
- **MONO Grooming, panel**: changing a setting no longer rebuilds the panel: the tree stays where you scrolled it, and the slider or field you used stays under the mouse and keeps the keyboard focus. Clicking a group's Skin or Guide cell no longer opens the group.
- **MONO Grooming, drawn locks**: a new drawn lock (and a duplicated or pasted one) is named after its group, for example **hair_top_05**, instead of drawn_05.
- **MONO Grooming, drawn locks**: a new drawn lock now ends in a point (its **Tip taper** starts at 0; it was 0.3, which left the tip 30 % as wide as the root). Locks already drawn keep their taper. The **Tip taper** tooltip had 0 and 1 the wrong way round: 0 is pointed, 1 keeps the root's width. When a lock has its own Width or Depth ramp, the Drawn shape row reads **Tip taper (ramp)**, since the ramp sets that profile instead.
- **MONO Grooming, edit speed**: drawing a lock no longer recomputes every region of the skin (Goat: 5.3 s to 1.85 s), and an edit right after Undo or Redo stays local too (7.2 s to 2.0 s); drawn locks are not rebuilt on every edit. The hair and the published files are the same.

### Blender
- **Loop Open** (Model > new **Shape** tab): select an eye or mouth edge loop in Edit Mode and press **Build from Selected Loop** (select a few loops side by side to keep the lip's volume: the curve goes on the smallest, the others move with it fully): a curve with controls follows the loop. Drag the controls, or press **Close** / **Open** / **Open Wide** (opens a mouth or eye modelled closed; Opening and Upper share in Adjust Last Operation), and the loop moves with the rings around it fading out within **Radius** (measured along the surface, so the other lip and the nose stay still). **Slide on sphere** keeps the lid on the eyeball while it closes (the pivot is the eyeball if it is selected too, else fitted from the lid). Works on half meshes with a Mirror modifier: a half mouth loop ending on the mirror plane keeps its seam shut. **Save Shape Key** stores the shape as a shape key (value 0) without touching the mesh; **Remove** takes the rig off and keeps the keys. **Update Loops** (refresh icon on a rig) builds the rig again on a new selection and keeps its name, settings, pivot and keys. A model publish refuses while a rig is left on.

### Fusion
- **MonoFX Motion Blur** (new Fuse, `apps/fusion/Fuses/MonoFX_MotionBlur.fuse`): motion blur in the comp, on the GPU, from an unblurred render with its motion vectors and depth, close to the renderer's own 3D blur. The shutter is set the way the artist knows it: Houdini / Karma (open / close), Blender (position + shutter), Film (angle + position) or Unreal (amount + max % of width), and switching the form keeps the same shutter. Vectors from Karma (`motionvectors`, with the render's shutter), Blender (both vectors, so a curved or spinning motion follows its arc instead of a straight line) or any X/Y pass, with scale, flip and Max Blur. Depth sorts what is in front: a moving object blurs over a still background, and the background it uncovers shows through its streak. Particles crossing in different directions each keep their streak, a spark's edge no longer leaves its sharp outline in the middle of the blur, noisy vectors from a low-sample render no longer tear the edges, and streak edges come out smooth without dots (Tile Blend). A particle or object that flies past the lens (behind the camera by the next frame) blurs along its real path with Blender's vectors, instead of the opposite way, and a particle card grows as it closes in, its whole length, without streaks, even past Max Blur and cut by the frame's edge; with the depth of the frames before and after (a Loader sequence), a card grows as fast as it really does, even while the camera turns, and a card half hidden behind a nearer one keeps its place and its colour where the nearer one uncovers it, and particles seen through a card's soft edge blur behind it as streaks along their own motion. Particles packed close at one depth keep their full streaks (Depth Softness defaults to 0.25 %, was 2 %). Views: Vectors, Tile max, Front-back. Checked on sh025 (frames 0-45) against Karma's own motion blur; about 6 s a frame at 1920 x 1080. It cannot show a streak passing behind a turning object or blur hair, glass and volumes the right way: render those shots with the renderer's motion blur.

### Shared / tests
- MonoFX Motion Blur: shutter conversion and Fuse tests (`tests/test_fusion_motion_blur_*.py`), an acceptance run in a Fusion of its own against plates rendered with 3D motion blur (`tests/fusion/accept_motion_blur.py`, on a hidden desktop so no Fusion window takes the artist's focus); notes and measurements in `docs/architecture/fusion_motion_blur.md`.


## [0.1.51] - 2026-12-07

### Houdini
- **MONO Grooming, Edit points**: **L** and the viewport menu's **Draw lock** inside Edit points now start Draw lock instead of ending the tool, in both the Select and Edit steps. The radial menu's **Edit points** and **Isolate selected locks** work. The viewport menu lists only the current step's items.
- **MONO Grooming, picking**: a lock left out of the hair (excluded) is no longer picked by a click, a box or Ctrl+A, so Ctrl+A then Del no longer deletes locks you cannot see. Deleting several locks says how many went.
- **MONO Grooming, panel**: **Del** in the panel's tree deletes the selected drawn locks, layer or missing locks (it did nothing in Houdini). Missing locks: delete every selected one in one undo step, **Delete all missing** from the Missing locks header, one short header menu. **Give settings** offers new or unsure locks nearest first (others under "Other locks..."), keeps the target's own settings and says which ones it replaced. An isolate whose locks are gone ends instead of hiding every lock. The keys list says **I** works in the panel only.
- **MONO Grooming, Paint**: the scalp no longer shows a white and dark patchwork when Paint starts, and Esc puts the viewport's network and Display's scalp back as they were.


## [0.1.50] - 2026-12-07

### Houdini
- **MONO Grooming, small mesh pieces**: a stray scrap of the hair mesh (a spine under 0.5 cm, far shorter than the real locks) no longer becomes a lock and no longer takes a patch of scalp and grows long hair there (on the Goat a 0.02 cm piece grew 54,000 strands). Detect leaves it out and says so. In a scene detected before, it grows nothing and its patch stays bare until you run **Detect locks** again.
- **MONO Grooming, winding mesh warning**: a hair mesh piece whose spine zigzags over it is named in a warning, so it can be redrawn.
- **MONO Grooming, speed**: changing a lock's root Width or Depth updates the regions in under 1 s on a dense character (the Goat: about 12 s before). The first such edit after opening a scene still splits every region (about 9-10 s there).
- **MONO Grooming, panel**: All locks, every group and every lock is a row with a **Skin** and a **Guide** cell; the picked cell's layers or effects open under the row and one toolbar acts on it. The Effects tab is gone: effects are added, reordered, hidden, soloed and masked in the Guide stacks. Group rows show a folder icon and how many locks they hold.


## [0.1.49] - 2026-12-07

### Houdini
- **MONO Grooming, edit points (v0.2b)**: each lock's spine shows as handles in the viewport (4-12 per lock): move them with Houdini's own handle (World, Local, scalp Normal, View), tilt each one, rotate or scale a lock about its root, redraw or reset it; the root stays on the skin and every drag is one undo step. Select and Edit use Houdini's pick keys (box pick, Ctrl+A, Esc, double-click to edit one lock). Lock operations: Duplicate (Ctrl+D), copy / paste a shape or a lock, Del. **Draw lock** makes a new lock on bare skin.
- **MONO Grooming, shots (v0.2b)**: a fourth input, **Animated scalp**, and a new shot deform: each lock follows its own animated piece and an edited lock keeps its shape in a shot (shots made with v0.1 look different; the rest pose is unchanged). Drawn locks follow the animated scalp. **Latest join** keeps a free-hanging tuft from joining its neighbours.
- **MONO Grooming, made mesh (v0.2b)**: the mesh preview is now a mesh made from each lock as its hair grows; output 2 **Mesh** and the publish's `<asset>_grooming_mesh.usd` carry it, with normals and UVs.
- **MONO Grooming** has its own node icon, also on its shelf tool.
- **MONO Brow** (new, `mono::brow::0.1`): procedural eyebrows from a drawn centre curve, with top and bottom layers, optional outlines and five presets measured from the AOV characters' brows. Its output plugs into the groom chain and its shading.
- **MONO Lash** (new, `mono::lash::0.1`): procedural eyelashes from lid curves or the skin's lid edges, with clumps, **Keep off Skin** (a lash that crosses the skin turns toward the eye) and five presets measured from the AOV characters.
- **MONO Grooming, effects stack**: each lock, group or All locks carries a list of effects applied after the strands take the lock's shape: **Clump** (1-3 levels), **Curl**, **Kink**, **Frizz**, **Length** (cut / extend), **Bend** and **Section shape** (ellipse, box, diamond, star or a drawn shape, keyed along the strand). Each effect can be added, removed, reordered, hidden and soloed, and has amount, variation, seed, opacity and an influence (scope, mask layer, ramp along the strand); every change is one undo step. Scenes saved by v0.2b open with the same groom and publish, byte for byte.
- **MONO Grooming, regions**: open skin between locks is split by each lock's root oval (Width x Depth at the root, turned by tilt) and only goes to locks whose own mesh lies over it, so strands no longer cross to another lock's mesh. **Influence** moves that line: below 1 a lock gives up the outer part of its skin (0.5 keeps the inner half, 0 only its root oval); above 1 it reaches past its mesh, growing over the skin from its own region so it never takes a patch apart from it. **Influence mode Overlap** lets a lock also grow over its neighbours' skin, sharing density there. **Influence layers** paint where a lock pulls. **Max reach** (All locks, under Advanced) is a safety limit for skin no mesh covers.
- **MONO Grooming, handles**: Ctrl+click on a picked lock's guide inserts a handle and Del removes the picked ones, in place. Regions update locally after handle, root and Influence edits, with no full Update regions.
- **MONO Grooming, viewport**: a menu bar, an operation toolbar and a radial menu with the four tools. **L** starts Draw lock and **B** starts Paint, also from Select. A HUD lists each tool's keys and says when the strands are narrowed to the picked locks. Paint opens on its layer view. Eye icons mark excluded and isolated locks. Rest | Anim and display overlays (scalp, source mesh), and F1 opens help for every parm.
- **MONO Grooming, strands**: smoothing no longer shrinks a lock, cross-spread no longer leaves shared lines, and drawn locks have a Width / Depth ramp along the lock. A lock whose mesh twists keeps its strands inside its mesh (hair_back_04 / 20 on Helen). "Thickness" is now **Depth**; old scenes are migrated.
- **MONO Grooming, scalp**: swapping the scalp carries the painted masks over, and a Catmull-Clark fine scalp is available.
- **MONO Grooming, speed**: editing one lock with the panel open takes about 0.3 s. A local region update takes about 0.5 s, or 0.73-1.0 s when a lock's Influence is above 1.
- **MONO Grooming, same bytes every run**: the groom and its publish come out identical run to run. VEX `sin()` / `cos()` varied in the last bit, so the spine frame, Curl and Bend now use + and * only. Three warnings that showed on every cook are gone.
- **MONO Lash** clumps look like the reference lashes: some lashes stay single, clumps vary in size (many of 2-3 with an occasional big one between them), and a few single lashes stray off the line. New controls per lid: Clumped, Clump Size and its Variation, Clump Amount and its Variation, Strays and their Angle; the five presets carry values measured from the AOV characters' lashes. Before, every lash was in a clump of about six and the tips only half gathered. The presets' angles and lengths were measured again on each head's lash-line edge loop, the line you feed the node: on a real lid edge loop the YN, LD, Su and ALS lashes no longer go into the skin and get turned into short, crooked lashes.

### Fusion
- **MonoFX DOF** (new Fuse, `apps/fusion/Fuses/MonoFX_DOF.fuse`): lens depth of field on the GPU from the render's depth, to replace Frischluft Depth of Field. Blur From **Physical Lens** (focus in metres or picked on the image, f-stop, focal length and sensor give each pixel's blur, with no depth curve to tune by eye) or **Manual Range** (a focal plane and blur radius on the depth as a 0-1 range, linear with black / white point, curve and invert, or disparity: a Frischluft node's numbers copy over as they are); energy is kept in linear light, and a blurred background no longer softens a sharp edge in front of it. Iris blades, rotation, roundness, aspect and a brighter border like Frischluft's (its iris values copy over as they are), or any bokeh shape from an Iris Image (in colour too, so Greyscalegorilla's CA bokeh give coloured rims); a hard-edged bokeh like a real lens, with the depth anti-aliased inside the node (no blurred depth chain needed); lens character: cat-eye bokeh toward the corners, swirly bokeh like a Helios 44 (Swirl), spherical aberration (bubble-like in front of focus, soft behind), purple / green chromatic fringes, the front bokeh upside down; an optional Highlight Boost that brightens blurred highlights only (as Frischluft's highlight intensity, for linear light); an eyedropper (Set Focus from Picker writes the focus distance, keyed when animated), Auto Units / Auto Range / Auto Max Radius buttons; CoC (log scale, shows what Max Radius clips), focus-check and Depth views (Depth shows red when Depth to Metres looks wrong), and a Bokeh Map view (behind / in front of focus) that draws the iris and how it changes toward the corners with every lens setting. The Setup installs it into Fusion Studio's Fuses folder (Fusion component, listed when Fusion is on the PC); restart Fusion to load it.

### Setup
- **Pick what to install**: the Setup has a component page with Houdini, Blender and Fusion, all ticked by default. The Houdini version page shows only when Houdini is ticked, and the Blender box replaces the old "Install the MonoFX Blender add-on" task. Fusion (listed only when Fusion Studio is on the PC) puts the MonoFX Fuses into Fusion Studio's Fuses folder (`%APPDATA%\Blackmagic Design\Fusion\Fuses`); uninstall removes them.

## [0.1.48] - 2026-11-29

### Blender
- **Publish Crowd USD**: a new **FX** department in the MonoFX tab (picked from the `NN_fx` folder, or with the switch) publishes crowds made of Geometry Nodes schools. Select the schools, press **PUBLISH CROWD USD**: the poses are exported once and each school becomes a USD PointInstancer with its instances per frame, in `<dept>/publish/vNNN/<name>_publish.usd` with its textures. sh011's crowd comes out at 1,485 prims and 55 MB, with 756 fish at any frame; File > Export > USD made 34,022 prims with every frame's fish showing at once. The confirm box shows the schools, frame range and file, and asks before overwriting (the old file is kept as `.bak`). The open scene is left as it was.

### Shared / tests
- Crowd USD publish: tests for paths, names, axes and the composed stage (`tests/test_crowd_usd_cache.py`, hython); notes in `docs/architecture/crowd_usd_publish.md`.


## [0.1.47] - 2026-11-23

### Blender
- **Publish Anim**: prims of a linked rig carry the names in the rig file. Blender adds `.001` to an override whose name is taken in the shot, and the anim USD came out as `/Geo_Whale_001` (sh014, sh015, sh017), which the lookdev does not bind to. A copy of a rig mesh keeps its own name.
- **Link Rig**: a second link of the same rig in another collection gets its own namespace (`helenwhalerig2::`); it took the first one's and every object got `.001`.
- **Remove Rig Link**: removes the rig's objects and child collections too. They stayed in the file, and the next link of the rig got `.001`. Other instances and the artist's own objects stay, and the library stays while they use its data.


## [0.1.46] - 2026-11-22

### Blender
- **Publish Anim**: the camera USD holds the camera again. Blender 5.2.2 wrote the camera as an empty transform (sh012a v007 had no camera in Houdini); the camera keeps its usual prim path, and a camera export without a camera now fails the publish instead of passing silently.

### Houdini
- **Mono Solaris desktop**: Houdini's Solaris layout with the MonoFX Loaders manager docked on the left (Desktop menu > Mono_Solaris); the floating manager window still opens as before.
- **MonoFX Loader manager**: the inspector's Details section moved to the bottom, under the prim tree, so the prims start right under the loader's name.
- **MonoFX Loader manager**: groom curves get per-shot render settings. In the inspector, a curves row's **Scheme** says the strands' shape (Linear, B-spline, Catmull-Rom) and a new **Width** column shows its width scale; both show the shot's own values in blue. Right-click curves rows (or Groom, or a selection) for **Curve shape** (B-spline and Catmull-Rom keep the roots pinned to the scalp; viewport and render alike), **Width (Karma)** (x0.5 to x3) and **Render as (Karma CPU)** (rounded, flat or oriented ribbons). Each pick is one undo step, leaves the groom cache as it is, is kept by Bake and copied by "Same overrides on the other loaders", and **Remove the shot's overrides** takes it off. Loaders from before this need the new HDA (run the Setup).
- **MonoFX Loader**: a shot's groom now renders with the lookdev's curve shape (type, basis and pinned roots). The shot's groom cache used to hide it, so char_Helen rendered as straight segments in sh025 although her lookdev makes her hair a smooth B-spline pinned to the scalp. A cache with curves under 4 control points keeps its own shape.
- **MonoFX Loader**: a groom cache's bounds now follow the hair. The lookdev's rest-pose bounds were kept (char_Helen's sat at the origin while her hair moved with her body), so framing the groom or a camera on it pointed at empty space.
- **MonoFX Loader manager**: drawn at Houdini's own text size by default (it read about 1.2x bigger); right-click the list's header for the panel size (Like Houdini, Medium, Large), remembered.
- **MonoFX Loader manager, Add assets**: picks stay when a type chip or the search hides them (the line under the cards says how many are hidden), and are cleared after Add or a drop, so a second Add no longer makes them again. Shift+click picks a range, **Clear** unpicks all, double-click adds that asset at once. Dragging a card that is not picked carries that card alone; dragging a picked card carries every pick. The cards say "in the scene" as soon as an asset is added.
- **MonoFX Loader manager**: **+** opens Add assets at once; loading a shot's anim version moved to the shot's menu (sh025 ▾). The row's right-click menu is shorter (what changes the loader, where to find it, then Bake), with an icon on every item; the version menu is compact. The top bar's icons stay together when the window is narrow.
- **MonoFX Loader manager**: click the dropdown arrow in a version cell (Anim / Model, Lookdev, Groom, Cloth) to pick another version from what is on disk, newest first, with its date and who saved its work file; the pick is one undo step, and with several loaders selected it sets them all. The first column is now called **Anim / Model** (it said Geo).
- **MonoFX Loader manager**: drag assets from **Add assets** onto a Network Editor (a loader lands under the cursor), a Scene Viewer showing /stage, or the loaders list.
- **MonoFX Loader manager**: the list stays a table at any width and scrolls sideways; right-click its header to show or hide columns. The column menus stay open while you tick columns. In the inspector, a narrower PRIM column gives its room to the last column.
- **MonoFX Loader manager**: a camera's **Aperture** is a menu (the publish's, a set width, a set width and ratio); on the publish's aperture it shows the camera's real aperture and focal length instead of empty fields.
- **MonoFX Loader manager**: the viewport selection is read from Houdini's idle loop, never in the middle of a cook (a read there can fail the cook with "Infinite recursion in evaluation"), and selecting prims from the tree adds no undo step.
- **MonoFX Loader manager**: what is selected in the viewport and in the inspector's prim tree now follow each other. A prim picked in the viewport selects its row in the tree, and its loader in the list when another one was selected. Rows picked in the tree select their prims in the viewport. It follows what the viewport draws (the node with the display flag, not the selected node) and finds loaders the shot layout moved, e.g. /World/anim/actors/char_Helen.
- **MonoFX Loader manager**: Shift+click a group's arrow in the inspector tree folds or opens it and everything under it; Ctrl+click folds or opens the whole tree.
- **MonoFX Loader manager**: the hover in the inspector tree covers the whole row; it stopped short of the name, leaving the indentation and arrow dark. A hovered or selected row is one even band over its separators, and the show / viewport / render icons are centred in their row.


## [0.1.45] - 2026-11-22

### Houdini
- **MonoFX Loader**: a camera keeps the aperture of its publish, so a 16:9 camera stays 16:9. Before, the loader set only the width to 36 mm and left the height, and sh011's camera came out 3.05:1. A new **Aperture** menu on the Camera section can set a width in mm and take the height from the publish's own ratio, or set a width and an aspect ratio. Only the loader's own cameras are changed.


## [0.1.44] - 2026-11-20

### Houdini
- **MonoFX Loader**: an anim loaded with a lookdev keeps its frames. The lookdev decided the anim's timing: a lookdev that says no fps (veh_Spaceship V001) squeezed sh002's 30 fps anim into frames 0-24 while the camera ran to 30, and one at another fps stretched it.
- **MONO Grooming** panel, density layers: the lock tree shows each owner's density layers (All locks, a group, a lock) with their paint and fill mask layers under them; **New density layer**, **New paint layer**, Move up / down and Delete sit at the tree's head (right click for a fill layer, rename, move). A density layer's row shows its value ("75", the unit in the tooltip); the bar under the tree sets D and opacity, or a mask layer's blend and opacity. Properties show the selected layer's details, values with quick picks (0, 75, 150, 300) and its owner. Every change is one undo step.
- **MONO Grooming** Paint: **Paint** on a paint layer turns the viewport's tool into a brush like Attribute Paint: LMB paints, Ctrl+LMB the other way, F swaps, the wheel or Ctrl+Shift+drag sizes, Esc ends; each stroke is one undo step. The viewport shows the brush's values in a HUD, a bar above the viewport and the panel's Brush section show the same values (Grey 0 / 0.5 / 1, Radius, Softness, Painting / Eraser). The Scalp view shows Result, the painted Layer alone, or Roots, with a density ramp in roots per cm².
- **MONO Grooming desktop**: Houdini's desktop **MONO_Grooming** puts the panel alone in its own pane on the left, the viewport beside it, the parameter editor over the network editor. While the panel shows, the viewport's radial menu (C) is the grooming one (Paint, Erase, Detect locks, Update regions, Isolate, X-ray and more), the user's own radial comes back after.
- **MONO Grooming** panel looks like the MonoFX Loader: rows with an eye, the name and the value between thin column lines, hover and selection over the whole row, filled buttons (fields stay inset), icon buttons with their name in the tooltip, disabled buttons clearly dimmed, an inspector with folding Details / Values / Brush / Layer sections. Docked wide, the tree takes 40 % of the panel; its count reads whole at any width (the tree tools move under it when short).

### Shared / tests
- The MonoFX Loader and the MONO Grooming panel draw from one shared look module (`tools/fx/look.py`); new hython check for the Loader's timing with a lookdev (`accept_branch_fps.py`).


## [0.1.43] - 2026-11-20

### Houdini
- **MonoFX Loaders**: Add puts the new loaders beside the selected node, or in the middle of the Network Editor's view when nothing is selected, and selects them. They landed under every node of the network, out of sight.


## [0.1.42] - 2026-11-20

### Houdini
- **Test in Houdini** (anim): a lookdev that gives the anim no material or brings meshes of its own (made on another geometry than the UV publish) is now reported, instead of "reads clean".
- **MonoFX Loaders**: right-click a Geo / Lookdev / Groom / Cloth cell to open that part's publish folder; Open folder is a submenu with every part.
- **MonoFX Loader**: an Open Folder strip on the node (Geo, Lookdev, Groom, Cloth).
- **MonoFX Loaders**: in an asset's scene (a lookdev file) the shot crumb asks for a shot instead of showing the project's first one.
- **MonoFX Loaders**: a Refresh button (also F5); the window reads the scene again when you come back to it.
- **MonoFX Loaders**: the headline counts loaders with a missing file instead of saying "All up to date".
- **MonoFX Loaders**: Upgrade no longer turns a texturing (or other non-UV) Sublayer into a loader that cannot find its file.
- **MonoFX Loader**: Prim Name has a checkbox. Off keeps the publish's own prims (/Geo); new Source Asset loaders start off, shot loaders on.


## [0.1.41] - 2026-11-19

### Blender
- **Test in Houdini / Blender**: the row reads `Test in | Houdini | Blender`, so the buttons are no longer cut off in a narrow sidebar.


## [0.1.40] - 2026-11-19

### Blender
- **Test in Houdini** on the Model and Anim publish panels: opens what you just published, or any version on disk, in a new Houdini loaded by the MonoFX Loader as lighting reads it. One check line on Houdini's status bar (broken material bindings, meshes without subdivisionScheme, fps, kind component on a model, time samples on anim), the full list in a note in /stage. The scene is never saved in the project.
- **Test in Blender** beside it: the same publish in a new Blender file (its own process; the open file is left as it is), imported with Blender's USD importer, with the same checks plus whether every mesh came in. The line is on the status bar, the full list in the text block "MonoFX test".
- **USD publish**: a model publish from a 24 fps scene now carries its fps (`timeCodesPerSecond` / `framesPerSecond` = 24). Before, Blender wrote none at 24 and the stamp took USD's default 24 for a written value, so a Houdini Sublayer LOP had no fps to read.


## [0.1.39] - 2026-11-19

### Houdini
- **MonoFX Loader**: opening a scene whose loaders have newer publishes shows a small prompt listing them (which part, from which version to which), with **Open manager** and **Update**. It stacks above the heavy-shot prompt. **Don't show again for these versions** keeps it quiet for that scene until something newer is published.
- **MonoFX Loader**: an Update made outside the manager (from that prompt) refreshes the open manager; before, it still said "2 behind".


## [0.1.38] - 2026-11-19

### Blender
- **Check for Updates** (add-on preferences) compares the installed MonoFX Suite with the latest release and offers **Download MonoFX Setup**, which downloads and starts the installer (close Blender, then finish it). Before, it compared the add-on's own version, which releases never changed, and always said up to date.

### Installer
- A release carries only `MonoFXSuite_Setup.exe`; it installs the Blender add-on too. The separate add-on ZIP is no longer published.


## [0.1.37] - 2026-11-19

### Houdini
- **MonoFX Loader**: a groom whose lookdev publish holds its own values on the groom (Helen's) keeps moving after a Merge or a Graft Stages downstream; before, from the shot layout's merge_actors on, the groom stood still at the lookdev's values, with the lookdev's point count over the cache's topology (sh025_lighting_v004).
- **MonoFX Loader**: the **Reload** button works; in v0.1.36 every click raised "module object has no attribute 'cb_reload'" (the manager's Reload from disk was fine).
- **MonoFX Loader**: **Hide Prims** is gone from the node's parameters: show and hide prims with the eye in the manager's inspector. The hair driver mesh stays hidden by default, as before; its eye shows it.

### Blender
- **MonoFX tab by department**: the tab shows the tools of the department the .blend is saved in (`01_modelling` Model, `02_rigging` Rig, `NN_anim` Anim); Scene has an Auto / Model / Rig / Anim switch to pick another. A file outside a project shows Model and Anim as before.
- **Rig publish** (new Rig panel): Publish Rig writes `02_rigging/<task>/publish/vNNN/<asset>_rig_publish.blend` holding only the rig's publish collection (other collections and scenes left out, orphans purged); the open file is not changed. Anim > Link finds it as before.
- **UV maps and normals in publish**: Publish Asset and Publish Anim ask in their confirm dialog (Include: UV Maps, Normals). Model publish keeps both on by default, anim publish leaves both off (points only, as before); with them on, anim UVs are written once (the render UV as `st`) and normals on every frame.
- **Anim > Link** also takes a publish collection named with a dash (`CHAR_HELEN_RIG-PUBLISH`), which it refused before.


## [0.1.36] - 2026-11-19

### Houdini
- **MonoFX Loader**: a groom cache keeps moving after a Graft Stages downstream (the shot layout's graft_anim); before, the groom stood still at its first frame there, in any shot.
- **MonoFX Loader**: **Reload** (on the node beside Refresh, and Reload from disk on the manager's right-click menu) reads every file the loader uses again from disk, for a publish written again into the same version; Houdini kept showing the old content. Versions do not change.


## [0.1.35] - 2026-11-19

### Blender
- **Anim USD export**: a rig whose meshes are named with a digit first (veh_Spaceship v003: `01_Pipe_Rubber`) exports again; its prims are named `_01_Pipe_Rubber`, as in the asset's lookdev and UV publish. Before, the export stopped with "Path must be an absolute path" and a headless export hung. An export that cannot start now ends with its error instead of waiting forever.


## [0.1.34] - 2026-11-17

### Houdini
- **MonoFX Loaders** manager, inspector: each prim has three toggles, as in Blender's outliner: show / hide, drawn in the viewport, rendered. Hiding a group hides what is under it and each child keeps its own setting for when the group shows again; viewport and render follow the parent unless a child has its own. A dot marks what this shot overrides, which **Remove the shot's overrides** takes off (who set a value is in the tooltip). A click takes ~0.2 s and reads only that loader again (it used to rescan the project, ~1 s). The right-click menu's **Display** says the same toggles in words.
- **MonoFX Loaders** manager, inspector: the prims show every level of the hierarchy as the scene graph does (Geo, Base_grp, Body_grp, Geo_Body), with Houdini's Xform / Mesh / Curves icons, the groom's curves under Groom; with several loaders selected their prims share one tree, a branch each (the loader's own row hides or shows the whole asset). A filter field narrows the tree by prim name; right-click the column titles to choose the columns (Faces and From are off by default).
- **MonoFX Loaders** manager, inspector: the right-click menu says what each item does ("Use the publish's subdivision", "Turn subdivision off", "Subdivide (Catmull-Clark)", "Remove the shot's overrides", "Same overrides on the other N char_Helen loaders"), each item with an icon; dicing is picked from a submenu of steps.
- **MonoFX Loaders** manager, inspector: a camera shows its lens (focal length in mm, aperture and ratio, clipping in m, f-stop and focus distance or "Depth of field: off") and edits the loader's clipping, aperture, ratio and guide scale; a shot's loader shows its frame range and fps. Details are a list of labels and values in sections that fold; picking another loader no longer draws its details over the last one's.
- **MonoFX Loader**: a prop whose lookdev holds the whole asset (env_Envi's cliffs) lists its meshes in the inspector and gets their subdivision from the loader; before, Cliff01 and Cliff06 listed none and their meshes got no scheme from the loader.
- **MonoFX Loaders** manager: one **Upgrade** turns old loaders (Anim Loader 2.2 and 2.1, Character Loader) and Sublayer / Reference nodes reading a publish into MonoFX Loaders, keeping the node's place and wires (env_Envi lookdev: 10 sublayers, the same meshes and bounds). The manager reads 2.2 nodes like MonoFX Loaders and lists publish sublayers with their versions.
- **MonoFX Loaders** manager: **Bake to plain nodes** (hand-off menu, right-click) turns loaders into plain Houdini subnets that open without MonoFX, for someone with Houdini only; **Upgrade** turns them back.
- **MonoFX Loaders** manager: fewer words and lighter type: the top bar is flat icon buttons, Hand off / Undo / Upgrade are icons with tooltips, the inspector runs the full height and slides in and out, the list scrolls sideways instead of dropping columns, double-click selects the node and shows it in the Network Editor, the result line keeps to two lines.
- **MonoFX Loader**: Draw Hulls Only and Frame find the Scene Viewer inside Houdini 22's Context Viewer pane; before, they said "No viewer shows /stage" while one did.
- **MonoFX Loaders** manager: a part with nothing published when the loader was made and a version now shows as newer ("+V001") with Update, not as missing; a prop whose lookdev holds the whole asset shows "–" for its model; Textures has its own column.


## [0.1.33] - 2026-11-17

### Houdini
- **MonoFX Loaders** manager (layout A, picked from mockups): **+ Add** holds Load shot and **Assets...**, a drawer of the project's assets (type chips, search, thumbnails; pick several, Add N). A **view bar**: Solo selected (Houdini's Solo Geometry, not saved), Lookdev / Groom in the viewport for every loader, Filter. The status line says what the shot has that the scene lacks (**Add it**) and how many GB of textures the lookdevs pull. The selected loader shows **what is new** in a newer version (date, who saved its work file in Monos, outputs, frame range, meshes, size), Source Shot / Asset, and Open folder, Open in Monos, Frame. **Hand off...** writes a self-contained USD per loader with its textures, for people without MonoFX.
- **MonoFX Loader**: in a lighting scene laid out with merge_actors / merge_cameras / merge_environments, Load shot and Add put the new loaders there (characters with the actors, props and sets with the environments). Adding an asset already placed makes another instance (`prop_Cliff01_inst02`) for set dressing.
- **MonoFX Loader**, Source Asset: props and environments whose lookdev publish holds the whole asset load that alone; before, the UV mesh was loaded under it as well (double geometry).

### Houdini
- **MonoFX Loader** is its own node now (Tab > MonoFX > MonoFX Loader, named `monofx_loader`), no longer an "anim loader" in name, file or type. Scenes with the 2.2 node still open; the manager's **Upgrade** moves those nodes over, keeping every setting.
- **MonoFX Loader** manager (shelf **MonoFX Loaders**) finds loaders in every LOP network, also inside /obj (grooming scenes), not only /stage; opened from a node, Load shot builds next to it.
- **MonoFX Loader**, Source Asset: an **Asset Type** menu (Characters, Props...) shortens the Asset list, which shows only assets that have a UV publish; Advanced shows the **Model Path**; a part with nothing published says "none published".


## [0.1.32] - 2026-11-17

### Houdini
- **MonoFX Loader** (the Mono Anim Loader, renamed): a **Source** menu. Shot loads a shot's anim as before; **Asset** loads the asset's own UV model, groom and lookdev, for grooming and lookdev scenes. Both put the character at the same prim paths (`/char_Helen/Geo/...`), so one node replaces the Character Loader + Anim Loader pair and switching Source needs no rewiring; each side keeps its settings. A node put down in an asset's folder starts on Asset with the newest versions. A model version with several files offers a Model File menu, the standard `<asset>_uv_publish.usd` first.
- **MonoFX Loader**: groom sits outside Geo, at `/char_Helen/Groom/...`, where lookdev binds the hair materials, for the asset's groom and for shot groom caches (motion blur kept).
- **MonoFX Loader** manager: **Upgrade** also turns Character Loader 3.2 nodes into MonoFX Loader nodes on Source Asset, in place (same name and wires; model, groom, lookdev, scale and hidden prims kept; its SOP Modify is not carried). Their prims move from `/Geo` to `/<asset>/Geo`.


## [0.1.31] - 2026-11-17

### Houdini
- **Mono Anim Loader** node put down by hand: **Shot** is a menu of the project's shots (shots with no anim say so), and changing the shot moves the same character to the newest anim there, or picks that shot's newest version with no file yet, instead of keeping the old shot's version ("anim v001 missing on disk"). While nothing is picked, Status says just the next step: outside a project, where to set one (Project Root under Advanced, or the manager's Project box); then pick a shot, "sh030 has no anim publish yet", pick an anim file.


## [0.1.30] - 2026-11-17

### Houdini
- **Mono Anim Loader**: the camera's Clipping Range defaults to 0.0001 - 1e6 (near clip was 0.001).


## [0.1.29] - 2026-11-17

### Houdini
- **Mono Anim Loader 2.2** (`mono_anim_loader::2.2`, built from code into `otls/`): one node per character, clone or camera of a shot, grafted under `/<asset>` (clones `/<asset>_instNN`) so several characters and clones load together; lookdev, groom and cloth found for that instance only; groom / cloth caches with time samples load as value clips (motion blur); versions never change by themselves. Manager window and shelf tool **Anim Loaders**: every loader in the scene as a list or a grid with Monos thumbnails, what is behind, Update (one undo step), Load shot, Upgrade 2.1 nodes.
- **Mono Anim Loader**: subdivision per mesh comes from a shot rule on the loader, else the lookdev publish, else the anim publish, else none. USD reads a missing scheme as Catmull-Clark, so the viewport subdivided whole shots (sh025: over 45 GB, then a crash). Rules can also set Karma dicing quality.
- **Mono Anim Loader** manager: a **Subdivision** column beside the list shows the selected character's meshes by group, where each scheme comes from and its dicing; set Publish / Off / Catmull-Clark and dicing on a selection, clear overrides, or apply them to every instance of the asset. Rows show "subd N · ~X M".
- **Mono Anim Loader**: a heavy shot (lots of subdivision) shows a small non-modal prompt offering **Draw Hulls Only** for the viewport (lighter to draw and less memory: Helen 12.8 GB -> 7.2 GB), with Don't ask again.
- **Mono Anim Loader**: Lookdev and Groom get **Show in Viewport** (on). Off loads them for render only (Karma).
- **Mono Anim Loader** manager polish: one primary button, the thing worth doing now (Retarget, else Update, else Upgrade 2.1 nodes), hidden when there is nothing to do. The heavy-shot warning lives only in the Subdivision column, with Draw Hulls Only beside it. The scheme is a menu on each Subdivision row (on a selected row it sets the whole selection); dicing has its own field and keeps the scheme. From shows only where a mesh differs from its group, Dice only when there is dicing. Grid cards fill the width, camera cards are shorter, the splitter handle shows, and every size follows Houdini's UI scale.
- **Mono Anim Loader** manager: **Retarget** moves loaders copied from another shot to this one: the newest anim there with the same character (the camera: that shot's camera), groom and cloth from that shot, lookdev and node settings kept, one undo step. In a scene saved in a shot it is offered for every loader from another shot; otherwise for the selected ones (also on the right-click menu). Characters the shot does not have are named and left as they were.
- **Mono Anim Loader** manager: a **Project** box beside the shot: the scene's project, recent ones, or Browse for a folder (anywhere inside a project; inside a shot it picks that shot). Its shots are listed from the project, so Load shot works in a scene that is not saved yet. Also: list rows no longer overlap when the Subdivision column is dragged wider.
- **Mono Anim Loader** manager redesigned on the Monos UI rules: project and shot as crumbs with menus and **Load shot** as a menu (no combo boxes); a slim status line instead of the big headline, with the heavy-shot note and Draw Hulls Only on it; the list is a table (one row per loader, a column per part, "–" where nothing is published, colour only where there is something to do); the details and subdivision show only for a selected loader, and scheme / dicing are set from the meshes' right-click menu.
- **Mono Anim Loader**: cleaner parameters. Each version menu says its status ("v002  (v003 available)", "v004  latest") and the node shows it under its name in the network editor; the Status line appears only when something needs you (a missing file, an unknown asset). Source, Parts, Geometry or Camera as groups, a checkbox beside each part, **Show in Viewport** as one Lookdev / Groom strip, file paths under Advanced. Show in Viewport is a new parm: a loader saved with it off shows both parts in the viewport again.
- **Mono Anim Loader**: the camera's **Clipping Range** works again (its parms were named `clippingRangex/y`; the camera read `clippingRange1/2`, as in 2.1), and defaults to 0.001 - 1e6.

### Blender
- **Anim USD**: a second rig of the same asset is named `geo_<asset>_inst02.usd` (then `_inst03`...), not `_2`, which clashed with assets whose names end in a number (`char_Robot_2`, `prop_CoralSet_001`). `publish_meta.json` now gives each geo output its `asset` and `instance` when the name is an asset folder of the project. Read by Mono Anim Loader 2.2.
- **Anim USD**: every mesh writes its `subdivisionScheme`. Without one, USD reads a mesh as Catmull-Clark, so Houdini's viewport subdivided every character and set (sh025: over 45 GB, then a crash). A mesh is `catmullClark` only when a Subdivision Surface enabled for render ends its modifier stack, like a model publish; it is then exported as its cage (the Subdivision is switched off in the viewport during the export and back on after), so the file is also lighter. Anything else is `none`, Multires too.

### Maya — removed
- MonoFX no longer supports Maya. Taken out: `apps/maya` and the Maya tools Reference Manager, USD Export, Render Preview, Position / Scale and Scale from Last, with their tests. None of them was in the installer or the Houdini shelf.

### Shared / tests
- The shared rig library scan (`monofx_pipeline_common.rig_library`) defaults to Blender rigs (`.blend`, `02_build_rig/blender/work`); the Maya defaults are gone. The Blender add-on passed these itself, so it works as before. The shared scan tests moved to `tests/test_rig_library.py`.


## [0.1.28] - 2026-11-17

### Blender
- **Model publish**: materials stay where Blender writes them (`/_materials`, beside the asset root), as before v0.1.26: the move into `/<root>/material` is taken out.
- **Model publish**: the asset root is marked `kind = component` (USD asset structure). A kind already there, or a component / group / assembly below the root, is left alone.
- **USD fps**: every publish (model, UV, camera) carries the scene fps. A static export used to keep 24, and a Houdini Sublayer copied that over the hip's fps (30 fps scenes rendered at 24). Anim USD also writes `framesPerSecond`.


## [0.1.27] - 2026-11-17

### Installer
- The installer also installs the Blender add-on: a task (on by default) copies it into every Blender 5.0 or newer on the PC and turns it on, so the ZIP no longer has to be installed by hand. Close Blender first; a Blender it cannot turn the add-on on in is named at the end.
- Monos (Settings › Add-ons › Studio tools) shows the installed MonoFX version: the installer writes it to `%LOCALAPPDATA%\Monos\tools\MonoFXSuite\VERSION`, and uninstalling removes it.

### Blender
- The add-on registers in background Blender (`blender -b`): it imports `bpy.utils.previews` itself.


## [0.1.26] - 2026-11-17

### Houdini
- **Auto Material**: Fix colorspace button. Select a Material Library LOP and click it: every MaterialX image with an empty colour space gets the one in its file name (`_ACEScg`, `_Raw`, `_sRGB`, `_Linear`). Materials Houdini converts from a USD leave it empty, which made base colours look washed out; images that already have a value are not changed. One undo step.
- **MONO Grooming** (v0.2a): density layers. Paint a density mask on the scalp in the viewport; each layer sets its own strands per cm² under its own mask stack, stacked over the base density. Scenes saved by v0.1 open with their groom unchanged.

### Blender
- **Model publish**: materials go under the asset root (`/<defaultPrim>/material`) instead of `/_materials` at the top of the file, with every binding moved with them, so a reference to the asset brings its materials.
- **Model publish**: file names by collection. One collection publishes `char_Helen_uv_publish.usd`; several collections add the collection name after `publish`, words joined with a capital (`char_Helen_uv_publish_GeoHelen.usd`).
- **Model publish**: the Publish dialog no longer fails with "Writing to ID classes in this context is not allowed" (Blender 5.2).
- **Publish version**: new mode File (the default for new scenes): the publish version is the `_vNNN` of the open work file. Geo and anim USD.
- **Anim USD**: the file declares a `defaultPrim`, so Solaris Reference / Sublayer attach it without a prim path.
- **Anim USD**: faster export: meshes that do not move keep only their first and last sample, points are read in one call (shot sh025 ~57 s).
- **Anim USD**: object transforms are written every frame (rigs animated only by transforms), and translated / rotated rig roots come out at the right place (the matrix was written transposed).
- **Anim USD**: a warning when a mesh exports with all points at the origin, empty or NaN, naming its active modifiers (e.g. a wrap modifier with no source object).
- The add-on version shows in the Scene, Model and Anim panel headers.

### Shared / tests
- Tests for the material scope move (needs pxr, run with hython), collection file names, point sampling, degenerate points and the colour space fix.


## [0.1.25] - 2026-11-13

### Houdini
- **MONO Grooming** (new, v0.1): a SOP node that turns a hair card mesh into strands. Detect finds the locks and their roots on the scalp, Split regions gives each lock its patch of skin; each lock grows strands evenly at the set density that gather into the lock's shape (Helen: 61 locks, ~119,000 strands, full cook ~11 s).
- **MONO Grooming**: a panel (MonoFX shelf) with the locks in a tree (groups, hide, isolate, exclude), per-lock and global settings with sliders, Guides / Hair views, Color by lock or group; hidden locks do not cook, so working on a few locks stays fast.
- **MONO Grooming**: skin under hair mesh that floats over the scalp is left thin on purpose, as in a hand groom, and the panel says so; a lock whose mesh root floats off the skin is listed by Detect and Root to skin bends its start down.
- **MONO Grooming**: output 1 "Groom" is the full groom whatever the view; Publish writes it as USD with the groom data in `vNNN/_grooming/`, never overwrites a version, and never leaves a half-written file (a failure says why in the panel).

### Installer
- Ships `otls/` (the MONO Grooming HDA).

### Shared / tests
- Grooming logic, controller and publish tests; `grooming-check` skill (hair QC numbers and shaded shots against an approved groom).


## [0.1.24] - 2026-11-09

### Houdini
- **Auto Material**: new window, scene first. A sidebar lists every Material Library in the scene with how many materials are behind their latest publish; the main area says what the button does ("5 materials behind v010"), shows the versions on a timeline (click one to move the materials there), the materials as tiles with a texture thumbnail and their maps beside them.
- **Auto Material**: update from the scene. "Update all" or "Update N selected" moves libraries to their latest publish without opening them, also libraries built from texture folders; only materials whose version changes are touched, edits by hand stay. One undo step, and an Undo button after each run.
- **Auto Material**: right-click a Material Library in `/stage` › MonoFX › Update materials to latest / Open in Auto Material.
- **Auto Material**: Follows selection: selecting Material Library nodes in `/stage` picks them in the window; for a texture folder the target library is chosen for you (the selected one, else the one holding the materials, else a new `{asset}_materials`) and shown, with Change.
- **Auto Material**: reads materials made by other tools from a Painter export (SideFX Painter-to-Karma) and pasted materials: versions come from the texture files, and an update changes the existing image nodes in place.
- **Auto Material**: Create, Update and Auto assign are each one undo step.
- **Auto Material**: reading exports, folders and thumbnails no longer holds the window; progress shows on the action bar instead of a dark overlay.

### Installer
- Ships `OPmenu.xml` (the MonoFX node menu).


## [0.1.23] - 2026-11-04

### Houdini
- **Drag & drop**: files dragged from the file browser onto a Network Editor make nodes for that network. OBJ: geo node with File / Alembic / USD Import, FBX import. SOP: File / Alembic / USD Import. LOP: Reference LOPs or one Sublayer LOP (menu at the cursor). COP: File. Frame sequences become one node with `$F4`; each drop is one undo step.
- **Drag & drop**: textures or a texture folder dropped in LOP or inside a Material Library build materials with Auto Material (into the selected Material Library, else `materiallibrary1`; an existing material is updated). Inside a material builder they become MaterialX Image nodes with the colour space set. Images whose name Auto Material cannot read (renders, photos) make a material each with the image as base colour.
- **Drag & drop**: a drop of 3 or more nodes or materials shows a progress bar that can be cancelled. A drop that makes nothing shows a warning in the status bar instead of Houdini trying to open the file as a scene; `.hip` and `.hda` files still open as before.
- **Drag & Drop** shelf tool: settings for the above (on/off, Reference / Sublayer / ask in LOP, Auto Material for textures, base-colour materials, frame-sequence collapse).
- **Auto Material**: loads Substance Painter USD exports (geometry Sublayer, Material Library, Assign Material, prims from Painter's bindings), and finds the Painter USD in a Monos publish.
- **Auto Material**: new window with a Start page (latest publish, texture folder, Painter USD, recent paths, assets in this scene) and a version manager for Painter exports (per-material version, pin, update several at once).
- **Auto Material**: coat maps from Painter's OpenPBR channels (`CoatWeight`, `CoatColor`, `CoatRoughness`, `CoatNormal`...).
- **Auto Material**: UDIM paths are written as `<UDIM>` instead of Houdini's `%(UDIM)d`, which other USD readers do not resolve; materials made before move to `<UDIM>` on the next update.
- **Auto Material**: building many materials is much faster (Houdini updates are paused while building: 16 materials ~1 s instead of ~110 s).
- **Auto Material**: new nodes no longer move the nodes already in the network.

### Installer
- Ships `scripts/` (Houdini's drag & drop hook) and the Drag & Drop shelf icon.

### Shared / tests
- Add drag & drop and Drag & Drop settings tests.


## [0.1.22] - 2026-11-02

### Houdini
- **Auto Material**: read the colour space from Monos Painter texture names (`{set}_{name}_{colorspace}.{UDIM}.{ext}`: sRGB, Linear, ACEScg, Raw); `Linear` maps to `lin_rec709`, so float BaseColor maps in ACEScg or Linear no longer load as sRGB. `vNNN/publish.json` `cleaned.maps` fills the space for names without one.
- **Auto Material**: scan only the highest `vNNN/textures` folder of a Monos publish.
- **Auto Material**: Subsurface slots (weight, colour, radius) accept `SubsurfaceWeight`/`Subsurface`/`SSS` names and wire to `mtlxstandard_surface`; a colour or radius map without a weight is reported.
- **Auto Material**: Create on an existing material updates it and keeps edits made by hand (files and colour spaces changed by the user stay; new maps go only into free inputs; nothing is deleted, re-wired or moved). Auto assign adds to `assign_material_auto` instead of creating another node.

### Shared / tests
- Add Auto Material publish and update tests.


## [0.1.21] - 2026-07-21

### Installer / Houdini
- Copy shelf/icons only into **selected** Houdini versions that received a full install (avoid orphan shelf buttons).
- Point `monofx.json` `hpath` / `MONOFX_SUITE` at `$HOUDINI_USER_PREF_DIR/monofx`.
- Shelf `_find_suite_root` resolves installer `Documents/houdini*/monofx` layouts more reliably.

### Blender
- Multi-axis **sine chain** drivers (per-axis slots, wave modes, chain phase).
- Anim USD Cache: custom mesh export list (add/remove selected), richer asset list UI.
- Resolve anim publish under any `NN_anim` task folder (shot or asset). Bump add-on to **0.9.132**.

### Shared / tests
- Extend `anim_sine_chain` multi-axis helpers and USD cache path tests.


## [0.1.20] - 2026-07-18

### Houdini
- **Node Preset Library**: insert dragged presets at the mouse network position; find open windows via `objectName` (avoids shiboken property errors).
- Adapter: resolve network insert point from screen mouse via `screenToNetwork`.


## [0.1.19] - 2026-07-18

### Houdini
- **Node Preset Library**: persist window size/position, reopen as a single instance after reload, and polish scrollbars.


## [0.1.18] - 2026-07-18

### Houdini
- **Node Preset Library**: category colors, richer UI, and drop Houdini network nodes into the library via MIME.
- Adapter helpers for Houdini node-path drag MIME (parse/select).

### Installer
- Exclude Blender add-on sources from the Houdini `monofx` install payload (shipped as separate ZIP only).

### Tests
- Add MIME payload and Node Preset Library logic coverage.


## [0.1.17] - 2026-07-18

### Blender
- Extract shared logic via **monofx_pipeline_common** (vendored in ZIP); fix Rig Scene list crash when a linked rig is outdated.
- Add **Manual / Current / Next** publish version modes for Geo USD and Anim USD Cache.
- Improve anim transform / sine chain tools and USD cache export/list UI. Bump add-on to **0.9.122**.

### Houdini
- Expand **Node Preset Library** (prefs, preview, favorites/recent roots, larger UI).
- Adapter: network-editor insert position helpers for tool placement.

### Shared / tests
- Broaden `anim_chains` numbering patterns and multi-chain seed helpers.
- Add/extend tests for anim chains, USD cache paths, and node preset library.


## [0.1.16] - 2026-07-05

### Installer
- Fix **Inno Setup AppId** collision with MonoStudio26 — updating Mono Studio no longer installs into `Documents\houdiniXX.X\monofx` after MonoFX Suite was installed first.

### Blender
- Bump add-on to **0.9.88**.


## [0.1.15] - 2026-07-05

### Blender
- Add **GitHub Releases updater** in add-on preferences (check/install from `monofx_pipeline_blender_v*.zip`); bump add-on to **0.9.86**.


## [0.1.14] - 2026-07-04

### Houdini
- Refactor **USD Batch Load** into `tools/fx/usd_batch_loader` (logic/ui/config) with shared `lop_usd_helpers`; independent horizontal LOP layout.
- Add **Node Preset Library** and **Restart Houdini** shelf tools (`library`, `restart` icons).
- Slim `anim_publish_loader` by moving shared LOP setup into `lop_usd_helpers`.

### Blender
- Fix material bake session `config` import; bump add-on to **0.9.84**.

### Tests
- Add logic tests for USD batch loader and node preset library.


## [0.1.13] - 2026-07-04

### Houdini
- Add **USD Batch Load** shelf tool and `file_usd` icon.

### Release
- GitHub releases attach Blender add-on ZIP (`monofx_pipeline_blender_v*.zip`) alongside `MonoFXSuite_Setup.exe`.


## [0.1.12] - 2026-07-04

### Maya tools
- Add Reference Manager, Position/Scale, Scale From Last, Render Preview, and USD Export updates.
- Shared Maya adapter improvements.

### Houdini
- Add USD Batch Loader (`apps/houdini/usd_batch_loader.py`, `tools/fx/usd_batch_loader`).
- Update anim loader HDA script.

### Blender
- Add `monofx_pipeline_blender` addon (pipeline tools, anim USD cache, rig linking).

### Shared / tests
- Add `apps/common` shared pipeline modules; `apps/blender` adapter.
- Add pytest suite for pipeline naming, paths, and tool logic.


## [0.1.11] - 2026-03-11

### Changes
- (describe changes)


## [0.1.10] - 2026-03-09

### Node Preset Library
- Improve UI layout and interactions (category/preset list, thumbnail handling) for better usability in Houdini.


## [0.1.9] - 2026-03-09

### Installer
- Switch to Modeler-style install: default to `Documents\houdiniXX.X\monofx` instead of Program Files / MonoStudio tools.
- Add Houdini version selection page with checkboxes; allow installing to multiple `houdiniXX.X` folders in one run.
- Install `packages/monofx.json` into each selected `Documents\houdiniXX.X\packages` so SideFX Launcher picks it up without env vars.
- Drop docs payload from installer (keep empty `docs` folder in install root for future usage guide only).


## [0.1.8] - 2026-03-09

### Docs
- Rules: add 13_icons.md; plans: node_preset_library updates.


## [0.1.7] - 2026-03-09

### Installer
- Set install path in NextButtonClick when leaving Install location page so Option A path persists on Select Destination Location.


## [0.1.6] - 2026-03-09

### Installer
- [Dirs]: explicitly create `{app}` so Option A path (`...\tools\MonoFXSuite`) and parent `tools` folder are created before copying files.


## [0.1.5] - 2026-03-09

### Installer
- Option A: if path from install_path.txt ends with `\_internal`, strip it so target is `{MonoStudio root}\tools\MonoFXSuite`.


## [0.1.4] - 2026-03-09

### Installer
- Option A (Under MonoStudio): read `%LOCALAPPDATA%\MonoStudio\install_path.txt`; if valid, pre-fill `{path}\tools\MonoFXSuite`, else `{pf}\MonoStudio26\tools\MonoFXSuite`.


## [0.1.3] - 2026-03-09

### Installer & MonoStudio integration
- Installer: add **Install location** page — Option A (under MonoStudio), Option B (user folder), Option C (standalone). Enables MonoStudio Settings → Updates to detect version and offer Download.
- Installer: include **VERSION** file in app root so MonoStudio can read installed version.
- Docs: `docs/plans/monostudio_extra_tool_feasibility.md` — checklist and implementation notes.


## [0.1.2] - 2026-03-07

### Changes
- (describe changes)


## [0.1.1] - 2026-03-07

### Changes
- (describe changes)


## [0.1.0] — 2025-03-07

### Installer & setup
- Installer tạo folder riêng `monofx` trong user Houdini (giống modeler): `Documents\houdiniXX.X\monofx\` với `config\Icons\`, `toolbar\MonoFX.shelf`; ghi `packages\monofx_shelf.json` (hpath = `$HOUDINI_USER_PREF_DIR/monofx`).
- Thêm script build: `build/build.ps1`, `build/build.bat` — chạy từ thư mục gốc: `.\build\build.ps1` hoặc `build\build.bat`.
- Output installer: `build/output/MonoFXSuite_Setup.exe` (không version trong tên file).

### Shelf icons
- Icon shelf có nền bo tròn, màu nền khác nhau từng tool (info: xanh dương, layers: xanh lá, replace: cam, palette: tím).
- Icon màu trắng, scale 0.65, nền full 24×24 — nền to hơn icon.
- Cập nhật cả `config/Icons/` và `toolbar/icons/` (Lucide-based SVG).

### Docs
- `docs/setup/inno_build.md`: hướng dẫn build bằng script.
- `docs/setup/modeler_structure_reference.md`: tham khảo cấu trúc plugin modeler.
- `docs/setup/monofx_user_prefs_example.json`: mẫu package cài kiểu user prefs.
- `docs/setup/houdini_setup.md`: cập nhật mô tả folder monofx và monofx_shelf.json.