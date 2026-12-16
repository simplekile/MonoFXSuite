# Make strands thicker or thinner

*Sets how thick each strand is, and how that changes from root to tip, for a lock, a group or every lock.*

Needs: the lock, the group or All locks selected in the LOCKS tree.

1. Properties, Settings tab: `Thickness`, in mm.
2. Thickness ramp, under it: the gear over the ramp has Taper to a point, Thick middle, Even and Houdini's own presets.
   Or draw your own, as on Houdini's ramps:
   click adds a point, drag moves it, Del removes it. Root is left, tip is right; the top is the full `Thickness`.
3. The fields under the ramp: the number, position and value of the point picked, and its `Interpolation` to the next one.

Check: the hair in the viewport, `Display` > Hair. Publish and a shot's cache carry the same widths.

- A strand thick in its middle (Helen's hand groom): `Thickness` 0.1 with Thick middle.
- One interpolation for all points, reverse, complement: the buttons over the ramp.
- The ramp is passed down whole: a lock with its own no longer follows its group's. The round arrow under it takes it off.
- Some locks of a group did not change: they have a value of their own (bold). Right click the row > Reset to inherited.
- `Thickness` grey, or "Hair Generate's taper": no row sets it; the node's Strand width, thinner to a point.
- The lock itself is too wide or too narrow: that is `Lock width ×`, not the strands.
- The hair looks thin: try `Density` first. Thicker strands cover the scalp but look coarse in a close-up.
