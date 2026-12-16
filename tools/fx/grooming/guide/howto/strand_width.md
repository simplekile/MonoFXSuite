# Make strands thicker or thinner

*Sets how thick each strand is, and how that changes from root to tip, for a lock, a group or every lock.*

Needs: the lock, the group or All locks selected in the LOCKS tree.

1. Properties, Settings tab: `Thickness`, in mm.
2. Thickness ramp, under it: pick `Taper to a point`, `Thick middle` or `Even`, or draw your own. Root is left, tip is
   right; the top of the ramp is the full `Thickness`. Click adds a key, drag moves it, double-click or Del removes it.

Check: the hair in the viewport, `Display` > Hair. Publish and a shot's cache carry the same widths.

- A strand thick in its middle (Helen's hand groom): `Thickness` 0.1 with `Thick middle`.
- The ramp is passed down whole: a lock with its own ramp no longer follows its group's. The round arrow under the ramp
  takes it off. The number and the ramp are set apart: a lock can keep its own number under its group's ramp.
- Some locks of a group did not change: they have a value of their own (bold). Right click the row > Reset to inherited.
- `Thickness` grey: no row above sets it, it shows the node's Strand width (the node's parameters, Advanced). "Hair
  Generate's taper" under the ramp: no row sets a ramp, the strands thin to a point as Hair Generate does it.
- A scene made with Strand root and Strand tip opens with the same strands, as a Thickness and a ramp.
- The lock itself is too wide or too narrow: that is `Lock width ×`, not the strands.
- The hair looks thin: try `Density` first. Thicker strands cover the scalp but look coarse in a close-up.
