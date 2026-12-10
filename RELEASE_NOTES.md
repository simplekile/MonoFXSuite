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