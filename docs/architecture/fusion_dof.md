# MonoFX DOF (Fusion Fuse)

`apps/fusion/Fuses/MonoFX_DOF.fuse`, tool **MonoFX DOF** (`Fuse.MonoFX_DOF`, category MonoFX). Replaces
Frischluft Depth of Field (`ofx.com.frischluft.openFX.DepthOfField`) and the `Z_meters -> DOF_disp ->
DOF_depth_AA` chain in Monos comps (2026-12-02, the user's ask).

## Controls (2026-12-03, the user's naming)

**Blur From** has two modes, both read the same Depth input; they differ in how depth becomes blur:
- **Physical Lens**: depth in metres (x Depth to Metres) through the lens formula below: Focus Distance (m), or
  **Pick Focus on Image** (crosshair, median of a 5 x 5 block), F-Stop, Focal Length, Sensor Width.
- **Manual Range**: the depth as a 0-1 range set by hand, in focus where it equals **Focal Plane** / 255, blur
  **Blur Radius** x |range - focal| (px). **Depth Type** Linear: `d = clamp((Z - Black Point) / (White Point -
  Black Point))`, inverted if **Invert**, then ^ **Curve**; white is near. Disparity: `min(Near / Z, 1)`, Z in metres.
  Its blur is never clipped below its own largest one (Max Radius rises).
- **Pick Focus on Image** is an eyedropper in two steps: put the crosshair on the image, then **Set Focus from
  Picker** writes the depth under it (median of 5 x 5, in metres) into Focus Distance, a key at this frame when Focus
  Distance is animated; the crosshair does not drive the focus. **Auto Units** (Depth to Metres to the power of 10
  that puts the depth's median between 0.5 and 5 m), **Auto Range** (Black / White Point at the depth's 1st / 99th
  percentile, or Disparity Near at the 1st) and **Auto Max Radius** (the largest CoC the settings give, at most 200)
  write into their fields once.
  How (2026-12-03): Process and NotifyChanged run in different Lua states (a global set in Process is nil in
  NotifyChanged), and `InDepth:GetSource(time)` from NotifyChanged hung Fusion 21.2. So Process measures 64 x 64
  depth samples (empty and 1e5+ left out), the largest CoC and the depth under the crosshair, and keeps them in the
  tool's data (`MonoFX_DOF_last`, via `self:SetData`); the buttons read it, so the node has to have been viewed or
  rendered once (else the Console says so). Checked in the GUI on sh025 f25 by setting the buttons by script: Auto
  Units 1 -> 100 (median 0.0058), Set Focus from Picker 0.539 m (the face sharp), Auto Max Radius 49 (largest CoC
  47.2), Auto Range black 0.0035 / white 0.094, Disparity Near 0.35 m. A scripted SetInput of 1 on a button that
  already reads 1 does not notify: set 0 first (a click in the GUI always notifies).
  Undo (2026-12-11, the user's report): each press is one undo step (`comp:StartUndo` / `EndUndo(true)` around
  the button in NotifyChanged). Without it Fusion recorded the values a button set only later: Ctrl+Z right after
  Auto undid the change made before it, and Auto Range's two points were two steps. Checked in the Fusion 21.2 GUI
  (a real click on Auto Units, then Ctrl+Z): one step, in the redo list. The step's name is picked by `==`, not by a
  table keyed by the inputs: NotifyChanged gets another proxy object for the same input, so the lookup missed and
  the step read "MonoFX DOF Auto". With `==` a click on Auto Units shows "MonoFX DOF Auto Units" (checked after a
  Fusion restart).
- **View**: CoC on a log scale (`log2(1 + |CoC|) / log2(201)`, red in front, green behind, blue in focus, a blue
  tint where Max Radius clips), Focus check, and **Depth**: Manual Range's 0-1 range (white near, as Frischluft's
  "show"), Disparity near / Z, Physical Lens the depth in metres on a log scale around the focus distance (4x nearer
  white, 4x farther black) and red where it is nearer than the focal length (Depth to Metres likely wrong: sh025
  at 1 shows the character red); a green band marks the plane in focus. Views 1 and 3 come straight from the depth
  (`ViewKernel`), no blur pass. Checked headless on sh025 f25 (views as described, no NaN).

Replacing a Frischluft node: Manual Range with its numbers. FL "focal distance" -> Focal Plane, "radius" -> Blur
Radius; on a `DOF_disp` chain (sh030) Depth Type Disparity with Near = `DOF_disp.NumberIn2` and the Depth input on
`Z_noFog`; on raw depth with FL's depth buffer (sh025) Depth Type Linear with its black point, white point, depth
curve and depth invert. Its iris (facets, angle, rounded, border thickness / brightness, aspect) copies as it is.
The sections below were written with the first names: "Frischluft focal distance" is Manual Range / Disparity,
"Frischluft depth range" Manual Range / Linear, "FL Radius" Blur Radius, "FL Focal Distance" Focal Plane, "Point on
image" Pick Focus on Image. Before the rename, Linear with Invert off took white as far, the opposite of FL; now
white is near either way (a `DOF_disp` image in Linear gives the same CoC as Disparity on `Z_noFog`, checked).

## What it does

- Inputs: **Image** (linear ACEScg, before grade / glow / grain) and **Depth** (an image whose red is the
  render's depth, e.g. the `Z_noFog` Loader of `crypto_z`). Different sizes or no depth: the image passes through.
- Circle of confusion per pixel from the lens, no hand-tuned depth curve:
  `radius_px = 0.5 * f^2 / (N * (s - f)) * (width_px / sensor) * (1 - s / Z) * Blur Scale`
  (f focal length, N f-stop, s focus, Z = depth x **Depth to Metres**; Karma in grn_vp97: 100).
  Proxy is handled by `width_px`. Empty depth (0 / NaN) is far (Empty Depth Is Far).
- Focus: a distance in metres (key it, or link `DOF_disp.NumberIn1`), **Point on image** (median of
  the valid depth in a 5x5 block under the crosshair), or **Frischluft focal distance**: FL's own value
  (0-255) and the comp's `DOF_disp` near (`NumberIn2`, 0.28). FL reads `min(near / Z, 1)` and is sharp
  where that equals value / 255, so focus = near x 255 / value (sh030: 0.28 x 255 / 219 = 0.326 m). With
  Depth to Metres equal to `Z_meters`' factor (100) it focuses where the replaced FL node did; checked on
  sh030 f12 / f25: same CoC as a typed 0.326 m (121 pixels differ by rounding, mean 5e-6).
- Blur in that mode is FL's too: **FL Radius** takes FL's `radius` (link the same expression, sh030:
  `0.5*(f)^2/N*(1920/0.036)/near*s_key/(s_key-f)` from `DOF_disp`, i.e. the keyed focus), and
  `k = (1 + 0.12 x Bokeh Softness) x radius x near / focus` (see Iris below), since FL blurs `radius x |near/Z - near/s|` (near/Z capped at 1, so depth
  under `near` is clamped there too). F-stop, focal length and sensor hide in this mode. `FL_MATCH` was 1.25 with a hard disc, fitted on sh030 f0 / f12 / f25 against FL (smoothed log difference lowest at 1.25 on all three, mid-band
  detail on the hand 0.0127 vs FL 0.0128 at f0, 0.0818 vs 0.0848 at f12, 0.2199 vs 0.2189 at f25); energy
  99.98-100.01 %, no NaN or negatives. Left over: bokeh shape and edges differ (FL softens a sharp edge in front
  of a blur, MonoFX keeps it), and above ~18 px radius MonoFX's sample spiral leaves fine grain on flat areas.
- Bokeh Softness (Quality, default 1, 2026-12-03): the bokeh disc's rim fades over `softness x radius`
  pixels centred on its radius (reach 1 + softness / 2; each sample's weight divides by
  `pi x af x (r^2 + w^2 / 12)`, the faded disc's area, so light is kept). Why: with the hard disc (0), the
  back of the hand's rim on sh030 f16 (CoC 10, a highlight line along its top) in front of water blurred 22 px
  read as a cut-out edge (the user's report): across it (x 1200) the value went 0.40 -> 0.92 over 9 px, FL
  0.40 -> 0.77 over 15 px. With 1: 0.38 -> 0.93 starting 3 px further out, like FL on the outer side; the rim's
  highlight stays brighter inside than FL's. Softness spreads the blur ~10 % further, so `FL_MATCH` went from
  1.25 to 1.12: hand mid-band 0.0118 / 0.0789 / 0.2145 / 0.3062 / 0.2194 at f0 / f12 / f16 / f19 / f25 against
  FL 0.0128 / 0.0848 / 0.2184 / 0.3084 / 0.2189; energy 99.89-100.02 %, no NaN or negatives. Tried and dropped:
  letting a nearer, sharper sample reach this pixel's own blur ("edge softness"): it threw a bright halo
  onto the background (1.06 past the edge).
- Quality: Max Radius (px, default 48) caps the CoC. The gather reads every pixel within 8 px, then a
  Vogel spiral over the ring out to the search radius, Max Samples at most; above that the
  spiral is rotated per pixel (static, no flicker).
- Fixes of 2026-12-03 (the user's sh030 f16 reports, FL focal distance 219 and 159):
  - Groups ramp, not cut: a sample is back by `clamp(diff / tol - 0.5, 0, 1)`, front the same with -diff,
    mid the rest.
  - Back is weighted by its own coverage (plus a faint distance-only weight, sigma = max(|CoC|, 2)), not
    evenly over the search radius: that radius changes in rectangles (separable dilation), and the even fill
    printed them.
  - A pixel is as see-through to the back as its own blur makes it (the 0.7 px Sharp Pixel Weight floor let
    ~28 % of the background into in-focus pixels: light rectangles in the dark gap under the rim at 159).
  - What front covers here hides this surface as much as the background, so the mid alpha is divided by
    the part front leaves (`aM = wM / (1 - min(wFr, 0.95))`): the arm behind the rim no longer darkens
    toward dark water at the rim (step 0.56 -> 0.60 at x 1360, now 0.603 / FL 0.605). A first version added
    a separate occlusion weight (front samples at this pixel's own, larger blur) to the mid alpha; at FL
    focal distance 200 with Blur Scale 4 it counted the hand twice (rim pixel ~60 % hand against 41 % one
    pixel out): hard steps 0.95 -> 1.22 on the rim and 0.42 -> 0.53 under the index finger. Now 0.99 -> 1.06
    and 0.42 -> 0.45, both even.
  - Spiral only (no exact inner disc): a pixel near focus got a few random hits among its neighbours:
    grain at 159.
  Checked after all of them: f0 / f12 / f16 / f19 / f25 hand mid-band 0.0118 / 0.0787 / 0.2148 / 0.3067 /
  0.2194 vs FL 0.0128 / 0.0848 / 0.2184 / 0.3084 / 0.2189, energy 100.01-100.02 %, no NaN or negatives;
  f16 at 159: no grain or rectangles, energy 100.01 %.
  Sharp Pixel Weight sets how much a sharp pixel holds against a blurred foreground over it.
- View: Result, CoC (red near, green far, blue in focus), Focus check (in-focus pixels tinted green).

## Install

The Setup's **Fusion** component (2026-12-06, listed when Fusion Studio is installed or has run:
`IsFusionPresent`) copies every `apps/fusion/Fuses/*.fuse` into `UserData:Fuses`
(`%APPDATA%\Blackmagic Design\Fusion\Fuses`); uninstall removes them. DaVinci Resolve's Fusion page reads
its own folder (`%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Fuses`) and gets nothing: the
Fuse is not checked in Resolve. By hand: copy the `.fuse` there and restart Fusion: a running Fusion does not register a new Fuse (checked 2026-12-02, `fu:GetRegAttrs` stays nil);
after that, the tool's Reload button picks up edits.

## Checked (sh030 comp v003, 2026-12-02)

Tested on a clone of the open comp in a separate headless Fusion 21.2
(`Fusion.exe <comp> -render -start N -end N -quit`; the running Fusion was not touched), EXRs read with
OpenCV, view through OCIO ACES 2.0 sRGB:
- Energy kept: 100.01 % of the input at f0 / f12 / f25 (Frischluft 99.99-100.01 %). No NaN, no negatives.
- At Frischluft's focus (0.326 m), the look matches: hand detail kept 5.7 % (FL) vs 9.3 % (MonoFX) at
  f12; MonoFX blurs ~10 % less because FL's radius expression uses the keyed focus, not FL's own.
  Flat background noise 0.025 % vs 0.024 %. A sharp edge in front of a blurred background stays sharp
  (FL softens it).
- The sh030 Frischluft node has `focal distance` 219 fixed (= 0.326 m), while `DOF_disp.NumberIn1`
  keys the focus 0.91 -> 0.35 m and only drives FL's radius: the shot is focused in front of the hand
  except near f25. MonoFX linked to `NumberIn1` follows the key (arm sharp at f12).
- In the Fusion 21.2 GUI after a restart (same clone, f12): registered from the user Fuses folder; Focus
  check shows the in-focus band on the arm at the keyed 0.695 m; Point on image on the palm puts the hand
  in focus and blurs the arm; Aspect 0.5 + Blur Scale 3 keeps energy (+0.05 %). Render time is under
  Fusion's per-tool timer step (1/64 s) for both MonoFX DOF and Frischluft, so they are not compared yet.
- Edge fix (three groups), sh030 f12 with Depth to Metres 68.5: the profile across the finger's top edge
  (x 1140, y 276-310) goes smoothly 0.21 -> 0.11 (green), where the first version stepped between y 289
  and 291; energy 100.00 % (f0, f12), 100.01 % (f25), no NaN or negatives.
- Not checked yet: other shots, bokeh shape on real highlights (sh030 has none), a full-range render in
  the GUI.

- Silhouette pixels (2026-12-03, the user's report at FL focal distance 65, sh030 f16): a pixel on an
  object's outline holds its colour (anti-aliased; here the thumb's rim light, up to 3.3) but the depth of
  what is behind (0.91 m, CoC -1.9 against the thumb's -14.5), so the rim light stayed sharp as a thin bright
  outline on a blurred finger. The same pixels at FL focal distance 157 (thumb sharp, CoC -1.3, water
  behind 11.2) spread the rim light with the water's blur: a white smear ~15 px wide beside the thumb.
  A rule that gave every pixel within 2 px of something nearer that CoC (blurred or sharp) fixed both,
  but at FL focal distance 154.5 a 2 px band of the blurred arm behind the sharp rim was taken sharp and
  read as a jagged edge. Rule now (CocHKernel): within 2 px of something nearer by more than 1 px of CoC,
  the pixel moves toward the closest such neighbour's CoC by `like x wd`: `like` = 0.5 + (dF - dN) /
  (dF + dN), dN / dF the log-RGB distances of its colour to that neighbour and to the pixel mirrored on
  the far side, all three averaged over 3 x 3 (a yes / no per pixel flipped on render grain and left
  speckles in dark creases at 170 / 219); `wd` 1 at 1 px, 0.6 at 2 px, 0.4 diagonal. Rim light (the
  finger's colour) follows the finger; the arm's own colour keeps the arm's blur. The dilation's reach
  gets +3 px for it.
- Stress sweep (2026-12-03): FL mode at focal distance 50 / 65 / 80 / 100 / 120 / 140 / 154.5 / 157 / 170 /
  185 / 200 / 219 / 235 / 250 x Blur Scale 1 / 4, f16 and f25, each with a CoC-view twin; a detector flags
  adjacent pixels, both with |CoC| >= 3, whose log-luminance step is over 3 x that of a Gaussian blur of
  the source at that blur + 0.06; the worst of each set is looked at. Most flags are real bokeh edges
  (highlights through a 7-blade iris). Left after the fixes above: a sharp 1 px highlight in a crease that
  is in focus but behind a blurred thumb shows through the thumb's see-through edge (focal 80, Blur Scale
  4: physically possible, reads as a dot), and a small notch at a crease at focal 219, f25.
- Parameter sweep (2026-12-03, sh030 f16 and f25, 24 sets, headless): FL focal distance 100 / 159 / 219 /
  250, distance 0.3 m f/2, 0.45 m, 5 m, Point on image, round / 5 blades / 7 blades, aspect 0.5 and 2, Bokeh
  Softness 0 / 0.5 / 1, Blur Scale 0 and 3, Max Radius 8 and 150, Max Samples 64, Sharp Pixel Weight 2, Empty
  Depth Is Far off, Depth to Metres 1, the CoC and Focus check views. None gave NaN, inf or negatives; energy
  99.99-100.18 % (the highest with Max Radius 150 and Blur Scale 3; the frame's border rows stay within
  99.3-100.3 %). Only Max Samples 64 shows grain (expected: the spiral is sparse). Frames 13-17 flicker no
  more than FL (second difference over time 0.073-0.101, FL 0.077-0.104). No depth, a depth of another size,
  and Blur Scale 0 pass the image through unchanged (difference 0).
- Proxy: FL Radius and Max Radius are pixels of the full frame, so they are scaled by
  `Width / OriginalWidth` (Fusion's proxy image reports 960 against 1920); the lens formula already used the
  image's width. Not checked in pixels: `comp:Render{Proxy = 2}` from a script rendered at full size.

Static checks: `tests/test_fusion_dof_fuse.py` (kernel parameters all set, kernel names and texture
inputs match, DCTL function names).

## How FL avoids the edge outlines (measured 2026-12-03)

- The comp feeds Frischluft a pre-processed depth: `DOF_disp` (near / Z, capped at 1) then `DOF_depth_AA`,
  a 1.5 px Fast Gaussian blur. MonoFX was fed raw `Z_noFog`. FL itself does nothing special at edges:
  with `DOF_disp` unblurred it shows the same sharp white streak at focal 65 and 157 that MonoFX showed.
  With `DOF_depth_AA` FL and MonoFX (fed the same depth turned back into Z) give the same soft edge.
- CoC is linear in near / Z, so blurring that disparity is the same as blurring the CoC map before the clamp.
- A scatter (splat) prototype, 12 depth bins composited back to front, was no cleaner than the gather: the
  edge pixels with the front object's colour and the far depth come from the data, not from gather.
- The earlier FL crops at focal 65 / 157 / 200 (`sh030_f*.comp`) were rendered with FL at focal 219: not a
  valid comparison. At Blur Scale 4 (FL radius x4) FL blurs much less than MonoFX (explained under Iris below).
- Comp: `make_flcmp.py` in the session scratchpad (FL and MonoFX, blurred and raw depth, frame 16).

## Iris like Frischluft (measured 2026-12-03)

Single bright pixels (1000) on black at a constant depth through FL and MonoFX (`make_iris.py`,
`iris_an.py` in the session scratchpad; a Fusion Background is 8-bit unless its Depth is set to float,
which clamped the first test's depth to 1):
- FL's bokeh is hard-edged (about 1 px of anti-aliasing) with a flat inside. Its radius is exactly
  `radius x |near/Z - near/s|` (disc area at radius 50 and 100: 20.6 and 40.7 px for 20 and 40), so
  `FL_MATCH` is 1 at Bokeh Softness 0; the 1.12 fitted before only made up for the soft rim, and
  `k = (1 + 0.12 x Bokeh Softness) x ...` keeps Softness 1 as it was. The polygon's circumradius is that
  radius, as in MonoFX.
- **Aspect** is FL's: width x (1 + aspect), height x (1 - aspect) (Monos comps: -0.33 gives 53 x 107 px where
  0 gives 80 x 80). The old ratio slider (1 = round) is gone; the kernel's area includes `(1 + a)(1 - a)`.
- **Border Thickness / Border Brightness**: the outer `thickness x radius` band weighs 1, the inside
  `1 - brightness` (fitted: inside 0.177 against 0.236 without a border at 0.102 / 0.63, 0.126 at 0.3 / 0.63,
  the band 0.48; brightness 1 = a ring, where FL itself divides by zero and streaks, so MonoFX stops at 0.95).
  The border fades out while the band is under a pixel (`mfx_border`), and the kernel area
  (`mfx_kernel_area`) counts it, so light is kept: 999.97 of 1000.
- Iris angle 12 turns MonoFX's polygon the same way as FL's.
- A lone highlight came out speckled beyond the first 8 px: the spiral misses pixels. Every pixel of the
  search square is now read while it fits in **Max Samples** (default 20000, a search radius up to 70 px).
  Six nodes at CoC 40-53 over a whole 1920 x 1080 frame rendered in the same time with 4096 and 16384
  (14 s, mostly Fusion starting).
- sh030 f16 against FL with the comp's blurred depth (mean difference / mean, FL focal 65, 157, 154.5, 200 at
  Blur 4): before 0.86 / 0.31 / 0.32 / 1.53 %; with FL's iris and Bokeh Softness 0 0.20 / 0.31 / 0.29 /
  0.58 %, energy 99.92-100.01 %, no NaN or negatives. The weaker FL blur at Blur 4 noted above was the
  soft rim and the missing aspect. With Softness 0 the depth must be anti-aliased like FL's (`DOF_depth_AA`
  or `0.0028 / DOF_depth_AA`): on raw `Z_noFog` a finger edge in focus at 157 came out jagged and a highlight
  showed the ring's outline. (Now built in: Depth Anti-alias below.)

## Lens look (2026-12-03, the user's "bokeh as crisp as a real lens")

- **Depth Anti-alias (px)**, default 1.72: the CoC map is blurred by a Gaussian of that sigma before anything
  else (`CocRawKernel`, `CocAAHKernel`, `CocAAVKernel`). CoC is linear in 1 / Z, so this is the comps'
  `DOF_disp -> DOF_depth_AA` (Fusion's Fast Gaussian 1.5 is a Gaussian of sigma 1.72 px, measured on one
  bright pixel). Fed the raw `Z_noFog`, MonoFX now gives what it gave on `0.0028 / DOF_depth_AA` (sh030 f16,
  four cases, the same differences to FL to 0.01 %), so **Bokeh Softness defaults to 0** (FL's hard bokeh,
  `FL_MATCH` 1). A depth already blurred in the comp is blurred again: set 0 there.
- **Cat Eye**: the bokeh is the iris shifted by -o/2 intersected with a round pupil shifted by +o/2,
  o = Cat Eye x (position from the centre / half the diagonal) x radius: lemons along the tangent toward the
  corners, centred on their point; the area is the two-circle lens (`mfx_cat_share`).
- **Spherical Aberration**: a profile `1 + a (2 rho^2 - 1)` over the bokeh (mean 1, so light is kept), a > 0 in
  front of focus and < 0 behind for a positive value (an under-corrected lens: bubble-like front, soft back).
- **Chromatic Aberration (px)**: red and blue bokeh `ca` pixels larger than green on one side of focus,
  smaller on the other (an achromat's secondary spectrum: magenta rims one side, green the other; it also
  softens red / blue by `ca` pixels in focus, as real longitudinal CA does). Every channel is normalised and
  composited with its own weights (`mfx_comp`): normalising by green's left red / blue +-9 % of the light on
  sh030, and a dark line where green had a front sample and red none.
- **Flip Front Bokeh** (on): in front of focus the iris shape is turned 180 degrees, as a lens shows it. Off
  to match FL (no difference on sh030 f16, whose front bokeh are small).
- **Iris Image** (third input, optional): the bokeh's shape, white where open, the image spanning the
  diameter; its mean (R, G, B) sets the area (Lua reads a <= 128 x 128 grid). Replaces Blades / Roundness /
  Border; Rotation, Aspect, Cat Eye and the aberrations apply. Its ID is `IrisImage`: an input with the
  control nest's ID ("Iris") is never connected (the node got nil, the tool rendered the polygon).
- Checked: single bright pixels: each effect as drawn above, light 994-1014 of 1000 with cat-eye / aberrations
  on (the cat-eye area is the circles', not the polygon's), 1000 without. sh030 f16 (raw `Z_noFog`), mean
  difference to FL and light kept: defaults 0.20 / 0.31 / 0.29 / 0.58 %; Cat Eye 0.6 + Spherical Aberration 0.5
  + Chromatic Aberration 1.5: 0.59 / 0.41 / 0.45 / 1.05 %, light 99.6-100.1 % per channel, no NaN or negatives.

## Swirl (2026-12-03, the user's pick among other lens kinds)

- The swirly bokeh of a Helios 44 or a Petzval: each bokeh is squeezed toward the frame's centre by e and
  stretched along the circle around it by e, e = 1 + Swirl x (distance from the centre / half the
  diagonal)^2, so the background seems to turn around the subject. The squeeze has determinant 1: the area,
  hence the light, is the same, and the kernel's normalisation needs nothing new. It is applied to the
  vector from the sample to the pixel, before the cat-eye and the iris shape, so both still apply.
- The search reach (`reach`, `searchR`) grows by 1 + Swirl, since a corner bokeh is that much longer: up to
  (1 + Swirl)^2 times the samples where the blur is large.
- Checked (2026-12-03, Fusion 21.2 GUI): a plate of point lights at 10 m, focus 1 m, round iris: Swirl 0 round
  discs everywhere, Swirl 1 ellipses along circles around the centre (round in the middle); mean light
  0.02420 / 0.02418 (-0.08 %). sh025 f25 (Manual Range disparity): the background at the left edge streaks
  vertically, the sharp face unchanged. Not compared with a real Helios photo.

## Bokeh Map view (2026-12-03, the user's ask)

- View > Bokeh Map (behind focus) / (in front): a 12-column grid of bokeh over the frame (`BokehMapKernel`),
  drawn with the gather's own geometry: Swirl, Cat Eye, Flip Front, polygon or Iris Image, border, spherical
  and chromatic aberration (red / blue `ca` larger behind focus, smaller in front). The middle cell is the
  plain iris. No render of the scene: it reads neither the image nor the depth (a Depth input is still
  needed, as for every view).
- It shows shapes, not light: each bokeh at half a whole round one's brightness, cut ones too. Drawn as light
  (a cat-eye bokeh keeps its light on less area) the corners blew out and their border could not be seen.
  The radius fits the cell: 0.42 x the cell / (aspect x (1 + Swirl)) - CA, at least 2 px.
- The geometry is a copy of GatherKernel's (swirl, cat-eye offsets, flip, polygon): a change to one goes into
  the other. Checked in Fusion 21.2: plain 7 blades, Cat Eye 0.7, Swirl 1, everything on behind / in front
  (magenta rims behind, green in front, the bubble profile in front); the shapes match the Swirl plate's.
  With an Iris Image (2026-12-03): GSG sim05 alone and with Cat Eye 0.6 + Swirl 0.7, fres03ca with Iris Image
  Colour behind and in front of focus: the image's own shape, its bright crescent in the same direction and its
  colour rings stay; a real render of the point-light plate with the same settings gives the same shape,
  orientation and crescent at each point as the map.

## Focal sweep 125 -> 255 (sh030, frames 0-25, 2026-12-03)

The user keyed FL focal distance 125 -> 255 over the shot and looked at the fingertips. Frame 20 (focal 229):
a dark stripe down the index fingertip (CoC ~1.1 px) and the tip's highlight spread as a light block; FL
clean. Cause: the mid alpha was the mid weight against 1, but on the pixel grid a 1 px kernel through the
squeezed iris (aspect -0.33) sums to ~0.8, so a sharp surface let ~20 % of what is behind it through, only
inside the rectangles of the dilated search radius (where back samples exist). Now the mid alpha is the mid
weight against `selfSum`, what the pixel's own kernel sums to on the grid (neighbours at |CoC|, the pixel itself
at its `wc`). A first version took the neighbours at the 0.7 px floor of `wc`: in-focus pixels summed 1.38
against a real 0.79 and were 43 % see-through (light patches on the tips at frames 21-22). After the fix every
frame's largest difference to FL is blur detail (MonoFX keeps a little more fine detail), no patches;
sh030 f16 cases 0.20 / 0.30 / 0.28 / 0.59 %, light 99.7-100 %, single bright pixel 1000.2 of 1000.

## Dotted outline on a blurred finger (sh030 f16, FL focal 169, Blur Scale 4, 2026-12-03)

The user saw a dotted dark outline along the index finger's lower edge in the GUI. FL shows the same dots on
the comp's blurred depth: the finger (CoC -7 to -10, in front) sits on a background at +45, and the plain
Gaussian gave the finger's own edge pixels CoC between the two (+4.7, +40), each spread at its own size. Off
(Depth Anti-alias 0) the dots went, but raw edges come back elsewhere. Blurring toward the near side only
(`min(blur, raw)`) removed the dots but left a sharp finger's staircase on the blurred water at focal 157, at
every width tried (0.7, 1, 1.72 px). Kept: `min(blur, raw + 1 + 0.15 |raw|)`: toward the nearer surface
freely, toward the farther by at most the gather's tolerance. Both cases are clean; f16 cases 0.20 / 0.33 /
0.30 / 0.60 %, light 99.7-100 %; the 26-frame focal sweep has no stripes or dots (where it differs from FL
most, MonoFX keeps a nearly sharp finger's rim sharp in front of blurred water, frame 24, which FL softens).

## Frischluft depth range (sh025 comp v011, 2026-12-03)

sh025 feeds FL the raw `Z_noFog` (no `DOF_disp` chain) with its own Depth Buffer settings: depth invert on,
depth curve 1.276, black point 1.23e-5, white point 0.01, radius 24, focal distance keyed (`DOFfocaldistance`),
highlight intensity 0.6, gamma correction on. FL's "show" 2 output is its normalised depth; against `Z_noFog` it
is `d = (1 - clamp((Z - black) / (white - black)))^curve` to 3 decimals (curve after invert). Focus From
**Frischluft depth range** (mode 3) takes those four values (FL Black Point, FL White Point, FL Depth Curve, FL
Depth Invert) with FL Focal Distance and FL Radius: CoC = radius x (d - focal / 255), negative toward the camera.
Checked on sh025 f25 (focal linked to the same spline): the look matches FL on the hair, face, arm and fins with no
edge artifacts; mean difference 3.9 %, MonoFX keeps 99.9 % of the light where FL adds ~3 % (its highlight
intensity and gamma correction, which MonoFX does not do: it blurs linear light as it is). No NaN or negatives.

## Highlight Boost and a bokeh test plate (2026-12-03)

- **Highlights** nest: Highlight Boost (default 0 = off), Highlight Threshold (ACEScg luminance, default 1),
  Highlight Softness (stops, default 1). A sample brighter than the threshold is multiplied by 1 + boost before it
  is spread, by as much as it is blurred (CoC 1 -> 5 px), so in-focus highlights stay as rendered (`mfx_boost`).
  It adds light on purpose (Frischluft's highlight intensity, for linear light): +3 to +13 % on the plate below
  at boost 2.
- Test plate (session scripts `make_bokeh_plate.py`, `make_bokeh_comp.py`): sh030 f16 beauty and depth with 250
  bright dots (15-60, 1-2 px) at 0.3, 0.6 and 1.0 m, hidden where the scene is nearer; FL and MonoFX at FL focal
  120 (focus 0.595 m; at 219 the FL mode's near cap of 0.28 m puts a dot at 0.2 m almost in focus, as FL does).
  MonoFX: dots in focus stay sharp, the others become 7-blade discs with the bright border, sized by their depth
  (equivalent radius 11.6 px at 0.3 m, 7.5 at 1.0 m; light 99-100 %). FL gives every dot a disc of ~17.5 px,
  in focus or not: the comp's blurred disparity gives a 1-2 px dot mostly the background's depth (0.93 -> 0.35,
  0.47 -> 0.29, 0.28 -> 0.21), and FL enlarges them further. MonoFX's near-biased anti-alias keeps a small dot's
  depth (a front dot loses at most the 1 + 0.15 |CoC| push: -15 -> -11.8).
- With Chromatic Aberration 1.5 a white dot in focus turns into a small magenta point (green sharp, red / blue
  1.5 px out): longitudinal CA does that, but values above ~0.5 px read as a colour cast on in-focus highlights.

## GSG bokeh images as Iris Image (2026-12-03)

The studio library has Greyscalegorilla's bokeh set at `L:\Packages\Textures\Greyscalegorilla\GSG collection\bokeh`:
Basic (circle, 5-10 blades), Fresnel (bright rims) and Simulated (20 real-lens bokeh with onion rings, dust and
cut-off sides), 1024 x 1024 sRGB JPGs, each also as `_CA1`-`_CA3` with colour fringes. Loaded as they are (no
linearising: the image is a shape, not light). On the dot plate at Blur Scale 3 they read as intended; their inner
detail shows from a disc of ~40 px. **Iris Image Colour** (on by default): each channel's bokeh takes that
channel's shape (`mfx_iris` ch 1-3, each scaled by mean / channel mean so a channel keeps its light), so the
`_CA` images give coloured rims; off, the mean of R, G, B shapes all three. Light per channel 99.7-100.3 % with
`Circle_CA3`, `Simulated_01_CA3`, `Fresnel_Circle_Fresnel_03_CA2`; no NaN or negatives.

## Max Radius in the Frischluft modes (sh025 f25, FL radius 100, 2026-12-03)

The user raised both nodes' radius to 100 and saw a hard-edged light strip by the neck at 667 %. Found at
row 780, x 627 -> 628: output 0.69 -> 0.54 where the hair turns bright (source 0.14 -> 1.85), CoC smooth (44.4 ->
44.2). Not the depth anti-alias (narrower made it worse), not the silhouette rule, chromatic aberration, border or
aspect: the far wall's CoC (51.9) was clipped by Max Radius 48, next to hair at 45, and the two blurred as one
surface. With Max Radius 100 the step is gone. FL has no cap, so the Frischluft modes now never clip below FL's
own largest blur (mode 2: k x max(s / near - 1, 1); mode 3: k x max(F, 1 - F); at most 200 px). sh030 cases: 0.20 /
0.33 / 0.30 / 0.39 % (focal 200, Blur 4 went from 0.60 %, its Max Radius now 111), focal 169 Blur 4 0.48 % with no
dots, light 99.4-100 %. One node at sh025's radius 100 renders in 12.5 s with Fusion's start.

Highlight Boost on the same frame: sh025 has 14 % of pixels above luminance 1 (hair, armour), so boost 1 at threshold
1 added 25-35 % light and washed the frame; boost 2 at threshold 3 (0.8 % of pixels, the real highlights) adds 4-11 %,
close to FL's +10 % with highlight intensity 0.6.
