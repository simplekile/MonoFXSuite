# Effects

What shows when an effect is selected under a row's Guide cell. A control is listed under the first effect that has it. Section shape is opened from Properties, Shape.

On this page: [Right click a Guide cell](#right-click-a-guide-cell) · [Clump](#clump) · [Curl](#curl) · [Kink](#kink) · [Frizz](#frizz) · [Length](#length) · [Bend](#bend) · [An effect's mask](#an-effects-mask) · [Right click an effect](#right-click-an-effect) · [Right click an effect's mask](#right-click-an-effects-mask) · [The shelf on a Guide cell](#the-shelf-on-a-guide-cell) · [Effects tab of a lock](#effects-tab-of-a-lock) · [Right click an effect that replaces one above](#right-click-an-effect-that-replaces-one-above) · [Section shape](#section-shape)

## Right click a Guide cell

Also the + on the row.

| Control | What it does |
|---|---|
| **Clump** (Right click, gathers strands) | Gathers strands into clumps, up to 3 levels (Hair Clump per level, Clump Within Clumps) |
| **Length** (Right click, cuts or extends) | Cut or extend the strands |
| **Curl** (Right click, ringlets) | Ringlets: a helix around each clump's centre (or a fixed axis) |
| **Bend** (Right click, bends strands) | Bend the strands, toward world down (gravity at rest), a lock axis or at random |
| **Frizz** (Right click, random waves) | Random waves along each strand, growing to the tip |
| **Kink** (Right click, irregular kinks) | Irregular kinks: noise across the strand (C4D Kink) |

## Clump

| Control | What it does |
|---|---|
| **On** (button) | Click to turn it off |
| **Move or copy to...** (button) | Put this effect on another row: All locks, a group or a lock. A drag onto the row does the same (Ctrl: a copy) |
| **Blend** (field) | Hair Clump › Blend: 0 no clumping, 1 fully gathered. A new Clump starts at 0.2 |
| **1** (button) | 1 clump level |
| **2** (button) | 2 clump levels |
| **3** (button) | 3 clump levels |
| **Size** (field) | Clump radius (Hair Clump › Clump Size) |
| **Tightness** (field) | How close the strands come to the clump's centre (Hair Clump › Tightness) |
| **Default** (button, greyed until it can act) | Hair Clump's own Clump Profile (smooth, 1 at the root to 0 at the tip) |
| **Profile ramp: Interpolation for all points** (icon, no words on screen) | Interpolation for all points |
| **Profile ramp: Reverse domain** (icon, no words on screen) | Reverse domain: the curve mirrored, end to end |
| **Profile ramp: Complement ramp** (icon, no words on screen) | Complement ramp: every value becomes 1 minus it |
| **Profile ramp: Presets** (icon, no words on screen) | Presets |
| **Profile ramp: Grayscale view** (icon, no words on screen) | Grayscale view: the values as a gradient |
| **Profile ramp: Remove point** (icon, no words on screen) | Remove point (Del) |
| **Profile ramp: Add point** (icon, no words on screen) | Add point: after the selected one |
| **Profile ramp: Hide controls** (icon, no words on screen) | Hide controls |
| **Profile ramp: Maximize ramp** (icon, no words on screen) | Maximize ramp |
| **Profile ramp: Point No.** (field) | The point the fields below show |
| **Profile ramp: Position** (field) | The point's place along the ramp |
| **Profile ramp: Value** (field) | The point's height |
| **Stray share** (field) | Hair Clump › Stray Rate: the share of strands allowed to stray from their clump |
| **Stray amount** (field, greyed until it can act) | Hair Clump › Stray Amount: how far a straying strand leaves its clump (higher, the clump pulls it less). No strand strays while Stray share is 0 |
| **Crossover** (field) | Strands that cross to a neighbouring clump |
| **Preserve length** (on / off button) | Hair Clump › Preserve Length Differences: a clump's strands keep their own lengths; off, every strand is moved toward the clump and their tips meet. Always off on a lock whose tip you opened (Edit points, last handle) |
| **Opacity** (field) | How much of the effect: 0 none |
| **Amount** (field) | Share of strands it touches (a random draw per strand and seed) |
| **Variation** (field) | Random spread of its strength per strand |
| **Seed** (field) | The random draw of Amount and Variation |
| **Add mask** (button) | A paint or fill mask under this effect: white = it acts, black = it does not |
| **Along strand** (menu) | The ramp's position: share of the strand's length, or cm from the root |
| **Along strand** (on / off button, greyed until it can act) | No ramp: 1 all along the strand |
| **Ramp along the strand: Interpolation for all points** (icon, no words on screen) | Interpolation for all points |
| **Ramp along the strand: Reverse domain** (icon, no words on screen) | Reverse domain: the curve mirrored, end to end |
| **Ramp along the strand: Complement ramp** (icon, no words on screen) | Complement ramp: every value becomes 1 minus it |
| **Ramp along the strand: Presets** (icon, no words on screen) | Presets |
| **Ramp along the strand: Grayscale view** (icon, no words on screen) | Grayscale view: the values as a gradient |
| **Ramp along the strand: Remove point** (icon, no words on screen) | Remove point (Del) |
| **Ramp along the strand: Add point** (icon, no words on screen) | Add point: after the selected one |
| **Ramp along the strand: Hide controls** (icon, no words on screen) | Hide controls |
| **Ramp along the strand: Maximize ramp** (icon, no words on screen) | Maximize ramp |
| **Ramp along the strand: Point No.** (field) | The point the fields below show |
| **Ramp along the strand: Position** (field) | The point's place along the ramp |
| **Ramp along the strand: Value** (field) | The point's height |

## Curl

| Control | What it does |
|---|---|
| **Radius** (field) | Radius of the helix |
| **Turns** (field) | Turns per cm along the strand |
| **Phase random** (field) | 0: a clump's strands curl in step (ringlets), 1: each strand its own phase |
| **Around** (menu) | What the helix turns around |

## Kink

| Control | What it does |
|---|---|
| **Amplitude** (field) | The p95 offset across the strand |
| **Frequency X** (field) | Kinks per cm along the strand, across its width |
| **Frequency Y** (field) | Kinks per cm along the strand, across its thickness |
| **Limit to the strand's points** (on / off button) | As Guide Process › Frizz › Limit Frequency: today's 0.74 cm segments carry up to ~0.5 kinks per cm. Off: denser kinks need more points |

## Frizz

| Control | What it does |
|---|---|
| **Strength** (field) | 0 no frizz, 1 the whole Amplitude |
| **Amplitude** (field) | Size of the waves |
| **Frequency** (field) | Waves over the whole strand |
| **Random frequency** (field) |  |
| **Tip bias** (field) | 1: grows linearly to the tip (today's frizz) |
| **Strand** (button) | Each strand its own wave |
| **Clump** (button) | One wave a clump (its finest level): its strands as one body, as Guide Process on child guides. Needs a Clump before it |

## Length

| Control | What it does |
|---|---|
| **Mode** (menu) |  |
| **Method** (menu) |  |
| **Value** (field) |  |
| **Random min** (field) |  |
| **Random max** (field) |  |
| **Cull below** (field) | Strands shorter than this after the effect are removed |
| **Strand** (button) | Each strand its own length factor |
| **Clump** (button) | One length factor a clump (its finest level): its strands as one body, as Guide Process on child guides. Needs a Clump before it |

## Bend

| Control | What it does |
|---|---|
| **Toward** (menu) |  |
| **Angle** (field) |  |
| **Start** (field) | Share of the strand from the root where the bend starts |

## An effect's mask

| Control | What it does |
|---|---|
| **Blend** (menu) | How this row blends with the mask rows under it |
| **Opacity** (field) |  |

## Right click an effect

| Control | What it does |
|---|---|
| **Move to...** (Right click ›) | One choice each: All locks, a group or a lock |
| **Copy to...** (Right click ›) | One choice each: All locks, a group or a lock |
| **Duplicate** (Right click) |  |
| **Move up: acts later** (Right click) |  |
| **Move down: acts earlier** (Right click) |  |
| **Turn off** (Right click) |  |
| **Solo it alone** (Right click, Alt+click eye) |  |
| **Add paint mask** (Right click) |  |
| **Add fill mask** (Right click) |  |
| **Rename** (Right click, F2) |  |
| **Delete** (Right click, Del) |  |

## Right click an effect's mask

| Control | What it does |
|---|---|
| **Turn off** (Right click) |  |
| **Paint** (Right click) |  |
| **Fill white** (Right click) |  |
| **Invert** (Right click) |  |
| **Rename** (Right click, F2) |  |
| **Delete** (Right click, Del) |  |

## The shelf on a Guide cell

Hidden until Display > Effect shelf. Its buttons add to the cell picked.

| Control | What it does |
|---|---|
| **Clump** (button) | Gathers strands into clumps, up to 3 levels (Hair Clump per level, Clump Within Clumps). Click: add it to the row picked. Drag: onto any row |
| **Length** (button) | Cut or extend the strands. Click: add it to the row picked. Drag: onto any row |
| **Frizz** (button) | Random waves along each strand, growing to the tip. Click: add it to the row picked. Drag: onto any row |
| **Curl** (button) | Ringlets: a helix around each clump's centre (or a fixed axis). Click: add it to the row picked. Drag: onto any row |
| **Kink** (button) | Irregular kinks: noise across the strand (C4D Kink). Click: add it to the row picked. Drag: onto any row |
| **Bend** (button) | Bend the strands, toward world down (gravity at rest), a lock axis or at random. Click: add it to the row picked. Drag: onto any row |

## Effects tab of a lock

Its own effects, then the ones from its group and from All locks.

| Control | What it does |
|---|---|
| **Bend** (button) | Open it on Fringe |
| **Make own** (button) | A copy on fringe_01, in place of the one on Fringe. The other locks keep theirs |

## Right click an effect that replaces one above

Only what another effect does not have.

| Control | What it does |
|---|---|
| **Add on top instead** (Right click) | The one from the row above runs too, then this one |

## Section shape

Properties, Settings tab, SHAPE: Edit.

| Control | What it does |
|---|---|
| **fringe_01** (button) | Back to the Properties of what this edits |
| **Add a key in the widest gap** (icon, no words on screen) | Add a key in the widest gap (double-click the strip does too) |
| **Remove the picked key** (icon, no words on screen, greyed until it can act) | Remove the picked key (Del) |
| **Auto** (button) | Today's section: the card's own for a mesh lock, the box a drawn lock fills (no strand moves) |
| **Ellipse** (button) | The strands laid out in an oval across the lock |
| **Box** (button) | A rectangle with rounded corners (Roundness) |
| **Diamond** (button) | A square turned 45° |
| **Star** (button) | Points and their inner depth |
| **Drawn** (button) | An outline you edit below (8 to 64 points, star-shaped from the centre) |
| **Aspect** (field) | Depth over width at this key; unset: the lock's own |
| **Override mesh** (button) | Mesh locks: the shape replaces the card's own section; its width and depth stay the card's (Q14). Drawn locks always take the shape |
