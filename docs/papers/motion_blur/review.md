# Review: "Plausible Is Not Enough" (MonoFX Motion Blur paper skeleton)

Reviewed 2026-12-10, at commit 687100b (`docs/papers/motion_blur/`, paper skeleton). Written as a SIGGRAPH / HPG
reviewer would. The PDF builds with MiKTeX (pdflatex, bibtex, pdflatex, pdflatex: 6 pages, one overfull box at
Eq. 3, 10 BibTeX warnings). Line numbers are those of `paper.tex` at that commit. Code references are
`apps/fusion/Fuses/MonoFX_MotionBlur.fuse` (the Fuse), `tests/fusion/mcguire2012.py` (the baseline) and
`tests/fusion/paper_*.py` (the measuring scripts). No Fusion or render was run for this review.

## Summary for the authors

The paper describes a compositing motion-blur filter that builds on the McGuire 2012 / Guertin 2014 structure.
It measures each design choice against the renderer's 3D blur, per object, and reports an ablation and a list of
negative results. The evaluation approach is the strongest part and is rare in this area: renderer truth, scenes
built to break vector blur, and per-object inside and edge errors. Most of the contribution list is a set of
targeted fixes, so the paper stands or falls on its evaluation. In its current state, that evaluation has four
problems a reviewer would reject on: the scenes it reports on are the ones the filter was tuned on; the McGuire
baseline is run with settings that cannot reach the scenes' blur lengths; the text contradicts the McGuire data
already measured; and the method text does not match the code in a few places (one sign error). All four can be
fixed with the data and scripts already in the repository, plus one new set of held-out scenes.

Venue: as written (development log, Fusion engineering notes, production framing), the paper fits JCGT, DigiPro
or a SIGGRAPH Talk better than a SIGGRAPH or HPG full paper. An HPG submission would need the Guertin 2014
baseline, an equal-cost comparison and a clear statement of novelty (see M3 and M5).

---

## Major

### M1. The main claim cannot be tested as stated (§1 l.59-60, abstract l.34-37, §5.3 l.306, conclusion l.381-385)

- **Problem.** The claim is: "a reconstruction filter can come close to the renderer's own blur *if each design
  choice is judged against that renderer, per object, rather than by eye*." This is a claim about a method of
  development. The paper has no control condition (a filter designed by eye), so it cannot support that claim.
  "Come close" is not defined. §5.3 says "\ours is the closest to the renderer on every object". That is not yet
  supported: every "Ours" cell is [TBD]. It is also risky: the limitations (l.371-374) name silhouettes the
  filter cannot follow (fan blade, 22-25 % of pixels), where another method could win.
- **Fix.** Split the claim in two.
  (a) A measurable result: "On N scenes with renderer truth, the filter lowers the mean per-object error by
  A % relative to McGuire 2012 and B % relative to VectorMotionBlur, and keeps C-D of the renderer's light, at
  E ms per 1080p frame."
  (b) The method of development, stated as an observation and supported by the cases where by-eye tuning and
  measurement disagreed: VecMean before Edge, the bend over 3 px, Max Blur 64 on sh025.
  Define "close" in one of two ways:
  - The fraction of the input-to-truth gap the filter closes, per region: (e_input − e_ours) / e_input.
  - The error relative to the truth's own noise floor (see M6).
  Replace "closest on every object" with the actual count once the table is filled ("best on 12 of 14 regions;
  McGuire 2012 wins on …").

### M2. The test scenes are the development scenes: no held-out data (§5.2 l.293-298, §6 l.345-353)

- **Problem.** §6 says every artist report became an acceptance scene, and a change was kept only if no check
  got worse. Many constants were tuned on exactly the scenes of Table 3:
  - path test 1 px + d/4;
  - 15° direction threshold;
  - Depth Softness 0.25 %;
  - bend gate 0.1 s and the factor 2;
  - motion softness 0.03 %/px;
  - z_S clamp ±2 %;
  - Edge thresholds α 0.1, colour 0.03.

  The Table 7 negatives show this was done with these scenes ("Bend gate at 0.02-0.4× softness … kept 0.1").
  sh025 f35 was itself a development target (Table 5 is its history). The reported errors are therefore
  training errors. A reviewer will ask for generalisation.
- **Fix.** Add a held-out set that was not looked at during development, measured once with the final build
  (commit dede9ed):
  - two or three new Blender/Cycles scenes of the same kinds (hair, particles, a rotating prop, a camera move);
  - other frames of sh025, or another Karma shot. Numbers only is fine.

  Report them in their own block of Table 3. State in §5.2 which scenes were used for tuning and which were not.
  If the held-out numbers are close to the training numbers, that becomes the paper's best evidence.

### M3. The McGuire 2012 baseline is configured so that it cannot succeed, and the text misstates its results (§5.1 l.283-286, §5.3 l.304-306, Table 3)

What is faithful in `mcguire2012.py`:
- TileMax over k×k tiles and NeighborMax over 3×3;
- the early-out when |V_N| ≤ 0.5;
- the centre weight 1/|V_X|;
- t = mix(−1, 1, (i + j + 1)/(S + 1)) with per-pixel jitter j, skipping the middle index;
- cone and cylinder weights, with the ×2 on the cylinder product;
- the soft depth compare in both directions;
- V as the half-shutter motion, clamped to [0.5, k].

The structure matches the 2012 pseudocode. The deviations and configuration problems are these:

1. **k = 20 caps the blur radius at 20 px (streaks of at most ~40 px)**, on scenes whose streaks run 100-300 px
   (notes l.261, l.694). In the 2012 paper k is the maximum blur radius, chosen to cover the scene's motion. With
   k = 20 the baseline cannot blur these scenes. Most of its error is then a parameter choice, not a weakness of
   the method. The text says "caps the blur at the tile size (20 px)": the cap is on the half-length, so the
   streak is up to 2k.
   **Fix.** Run k = 20 and a k that covers the scenes, for example k = 100, so that the radius matches our Max
   Blur 200 path length. Report the better one per region, as is already done for VMB.
2. **The soft depth extent is relative (2 % of depth).** The 2012 paper uses a fixed SOFT_Z_EXTENT in scene
   units, and §4.10 l.234 itself says "McGuire et al. use a fixed extent". The baseline is then not "as
   published". The 2 % is also the value our own development started from and later rejected. §5.3 l.305 blames
   McGuire for "its fixed 2 % depth softness". That is our choice, not theirs.
   **Fix.** Either use an absolute extent swept over a few values (for example 1 cm, 5 cm, 20 cm, since the
   scenes are in metres), or keep the relative form, call it "relative soft-z (our adaptation)", and sweep it
   (0.25 %, 1 %, 2 %). `paper_mcguire.py` already takes `soft_z` as an argument.
3. **An extra rule that is not in the 2012 paper.** `mcguire2012.py:90` zeroes any sample that lands on X itself
   (`np.where((sx == xx) & (sy == yy), 0.0, a)`). The 2012 pseudocode skips only the middle index. For short
   vectors this changes the centre's relative weight.
   **Fix.** Remove the rule, or state it.
4. **Tile jitter is misattributed.** §4.6 l.205 describes "McGuire's per-pixel random pick of a nearby tile". As
   far as I know, the 2012 paper jitters sample positions along V_N, not the NeighborMax lookup. Per-pixel tile
   jitter comes from Guertin et al. 2014 (and Jimenez 2014). The baseline implementation, correctly, has no tile
   jitter.
   **Fix.** Check the 2012 and 2014 papers and attribute it accordingly.
5. **The text contradicts measured data.** §5.3 l.304-305 says "McGuire 2012 keeps light". `data/mcguire.json`
   says otherwise:
   - deep sparks: 1.39-1.81 × the truth's light (Table 3 already prints 1.45-1.65);
   - fountain sparks: 1.27-1.33;
   - fan: 1.06-1.11.

   The intro's charge against VMB, "sparks come out 25-50 % too bright" (l.50), applies to McGuire just as much.
   Also check whether 1.4-1.8× is a property of the method or a bug in the reimplementation.
   **Fix.** Run `reconstruct` on the moving-square plate (exact truth). There, energy should be ~100 % for a
   blur that the method can represent. Report that sanity check in the supplement. Correct the sentence.
6. **The sample-count argument (§4.1 l.166-169) uses "our first build", not the published method.**
   **Fix.** Run `mcguire2012.reconstruct` with S = 16 and 64 on the same plate and report its edge error and
   energy. That is cheap (CPU) and turns an anecdote into evidence against the published weights.

Also needed:
- **Equal-cost comparison.** Ours walks up to K ≤ 5 paths × S1 samples, with S1 rising to 128 for long blurs
  (Fuse l.1100-1104), × up to 4 tiles (Tile Blend, l.1236-1253): up to ~2,500 lookups per pixel, against
  McGuire's 32. A fair comparison either gives McGuire a comparable sample budget (S = 128 or 256), or reports
  ours at a budget close to McGuire's (one tile, 32 samples, no extra directions). Without that, a reviewer will
  attribute the gain to samples.
- **Guertin et al. 2014 baseline.** The paper says it starts from that structure (l.84-86), and two of its fixes
  (the pixel's own direction, tile stability) overlap with Guertin's. An HPG reviewer will expect it as a
  baseline. It is a modest change to `mcguire2012.py`:
  - half the samples along the centre velocity;
  - jittered NeighborMax lookup;
  - their modified weights.

  If it is left out, say why.

### M4. Method text that does not match the Fuse (§4)

| Where | Paper | Code | Fix |
|---|---|---|---|
| §4.10 Eq. 5, l.244-245 | "Δ the screen offset from X to Y" | `ox_ = x - ix` (l.1129): the offset from **Y to X**. With Δ = Y − X, the sign of the slope term flips and the equation extrapolates the wrong way. The code is right: 1/z_S ≈ 1/z_X − g·(Y−X)/z_X², the first-order 1/z step. | Define Δ = X − Y, or write z_S = z_X / (1 − w_S g·(Y−X)/z_X). Also state the clamp of the denominator at 0.5 (l.1143). |
| §4.10 l.247-250 | e = ½ κ Δ², scalar κ; "the larger of the one- and two-pixel stencils" | Per axis: e = ½(κ_x Δx² + κ_y Δy²) (l.1141); κ = max(\|z₊₁+z₋₁−2z\|, ¼\|z₊₂+z₋₂−2z\|) (l.1045-1050). The ¼ is not stated. | Write the per-axis form and the ¼ normalisation. |
| §4.10 l.241 | g is "0 across an edge or at a peak" | g = 0 only where the two one-sided steps have opposite signs, i.e. at an extremum (l.1039-1040). Across a monotone depth edge g is the *smaller* step, not 0. | "…the smaller one-sided step each way, 0 at a depth extremum." |
| §4.1 Eq. 2, l.163-166 | w_Y = seg / (2L_Y) | The weight also carries McGuire's cylinder cyl(d, L_Y), the path test on_Y, and the depth factors f(1−b) or f·b (l.1163, l.1169). The sample count S is not fixed: it grows to ⌈L_N⌉, at most 128, rounded to even, per path (l.1100-1104). | Give the complete weights once: a_F = seg·f(1−b)·on_Y·cyl(d, L_Y)/(2L_Y); a_R = seg·[f b on_Y cyl(d, L_Y)/(2L_Y) + r b(1−f) on_X cyl(d, L_X)/(2L_X)]. State the adaptive S and the cylinder. "The sum does not depend on S" is then a statement about this weight. |
| §4.2 Eq. 3, l.176 | Three terms with indicator brackets | l.1185-1187 is equivalent to out = F / max(w_F, 1) + (R / w_R)(1 − min(w_F, 1)), with F, R premultiplied sums and R including X's own term c_X/(2L_X) (l.1079). | Use that form: it is shorter and fixes the overfull box. Say that R includes X. |
| §4.3 l.183-185 | "read Y at X − f\|t\| … X − b t", f, b "Y's path" | The lookup uses the **tile's** path P_k (l.1108, l.1114-1115), not Y's, which is unknown before the lookup. f and b also mean "in front / behind" in §4.10. | Write P_k = (b_k, f_k) for the walked path. Rename the depth-test weights (for example φ_front, φ_back). |
| §4.4 l.189-190 | "X lies on Y's path … within 1 px + d/4" | The test uses the infinite line through the chord (vY.z−vY.x, …), not the (possibly bent) path or a segment (l.643-648, l.1136). It fades to 0 over one more pixel, and passes any path shorter than 0.5 px. Extent along the line comes from cyl(d, L). | State that it is a line test on the chord with a 1 px fade. |
| §4.5 l.196-198 | More directions within reach, >15° apart | Also: a tile beyond the 3×3 counts only when its path passes within 1.5 tiles of this tile (l.602). | Add the sentence; it is what the dotted-rim fix depended on (comment l.575-577). |
| §4.0 l.152-153, abstract l.34 | "capped at Max Blur (200 px)"; scenes with "streaks up to 300 px" | Max Blur caps the whole path length \|b\|+\|f\| (l.361-363); `paper_ablation.py` does not raise it. So streaks over 200 px are cut short in every reported number (notes l.694: "Vectors reach 330 px at frame 36: Max Blur 200 caps it"). | Say so in §5.1 and in the limitations, or run the deep scene at Max Blur 400. |
| §5.1 l.283-284 | VMB at "the per-frame vector times half the shutter and times the shutter" | `paper_ablation.py:122` passes XScale = shutter and 2 × shutter. On sh025 (`paper_sh025.py`), 0.5 and 1.0 are applied to Karma's vector, which is already over the shutter. | State the XScale values and VMB's own definition of XScale. Check that Y follows X (if VMB has a separate YScale and it stays 1, the blur is anisotropic). |
| Fuse comment l.1009 | — | "its 2013 refinement" | The citation is Guertin et al. 2014 (HPG). Align the comment (not the paper's problem, but the paper's draft outline repeats "McGuire 2013"). |

The lens-crossing growth formula (§4.11 l.262) matches PrepVec (l.341-349), with td = ±t by crossing side and
the 1 + k t clamp at 0.05. The paper should give k = −(|d| + q)/(|d| − q), q = p·n/|d| (l.341), rather than "the
depth change per frame from the two vectors", and mention CardGrowth's depth-based k (l.254-271), which replaces
it where depth agrees.

### M5. Novelty against existing work is not positioned (§2, §4.1)

- **Coverage-density weights** (the first contribution) are close to the scatter-as-gather formulations used in
  real-time motion blur and depth of field. Jimenez 2014 derives gather weights from scatter coverage, and
  Guertin 2014 already changes McGuire's weights. The paper must say what is new: sample-count independence with
  adaptive S? The 1/(2L) density with a separate front layer?
- **The slope-carried depth test** (§4.10) is the receiver-plane / depth-slope idea used for shadow-map bias and
  plane-aware bilateral filtering.
- **Front-layer compositing** is close to the layered "foreground / background" split in Jimenez 2014 and in
  2.5D blur (Max and Lerner 1985).
- **Fix.** For each contribution, give one sentence on the closest prior method and what differs, and cite it
  (see the list in Minor m6).

### M6. Metric and regions: several gaps a reviewer will raise (§5.1 l.278-281)

1. **Absolute linear-HDR error is scale-dependent.** Spark "inside" errors in `mcguire.json` are 3-5 (emissive
   values far above 1). They dominate any mean and cannot be compared across scenes. Table 3 avoids those rows,
   but it still mixes regions whose scales differ by 10×. "HDR-FLIP, mean over all scenes" averages the same way.
   **Fix.** Add a scale-free measure per region:
   - the relative error Σ|r−t| / Σ|t|; or
   - the error after a fixed tone map x/(1+x), the one used for the crops.

   Report "fraction of the input's error removed" (M1).
2. **No noise floor.** Cycles' truth and its unblurred input each carry Monte Carlo noise. At errors of 0.01-0.02
   the floor may be a large part.
   **Fix.** Render the truth twice with different seeds (or at 2× samples) for one frame per scene and report
   |truth₁ − truth₂| per region in the table header.
3. **The edge region is an isotropic dilation** by the 99th-percentile speed × shutter/2 + 3 px (`regions()`,
   `paper_ablation.py`). For a fast object it covers mostly pixels the streak never reaches, where every method
   is near 0, which compresses differences. For the curl flow (10,000 particles) the union of dilations is close
   to the whole frame, so "edge" is not about any one object.
   **Fix.** Define edge as the swept area: pixels where the truth differs from the input by more than a small
   threshold (or an index pass rendered with motion blur), minus the eroded inside. Report region sizes in
   pixels.
4. **Statistics.** There are three frames per scene, with no spread. Bold marks differences in the 4th decimal
   (0.0162 against 0.0164). The ablation shades at ±3 % without knowing frame-to-frame variance.
   **Fix.** Report the min-max or standard deviation over frames. Bold only differences larger than that.
5. **Aggregation is unspecified.** The paper does not say whether a region's mean is per pixel (pooled over
   frames) or a mean of per-frame means. The code takes the latter.
   **Fix.** Say so.
6. **The light ratio** (Σ result / Σ truth over the dilated area) hides errors that cancel (a short, bright
   streak can score 1.0).
   **Fix.** Pair it with the along-streak profile the notes already use ("outline in the streak 2.51 → 0.56").
7. **The sh025 "fast region" is a different definition** (speed > 8 px, 31 px box dilation; `paper_sh025.py`)
   from the per-object regions, and it is undefined in the paper. It is one frame.
   **Fix.** Define it in §5.1 and add two or three more frames (numbers only, as decided).
8. **Temporal stability** is reported once (second difference 0.372 vs 0.423, §4.6 l.209). In the notes (l.50,
   l.696) that figure is the whole filter on the sh025 shot, not Tile Blend on against off.
   **Fix.** Either attribute it correctly, or measure it per variant (Tile Blend on/off, jitter) on a sequence.

### M7. "Every number comes from one build" is false as written (§5.1 l.289-290 vs §3, §4)

- **Problem.** The method sections quote numbers from earlier builds:
  - 0.071 vs 0.042 and 100.6 % (§4.1);
  - 33 % against 47.5 % (§4.2);
  - 12 px halo (§4.4);
  - 0.82 %, 0.73 %, 0.32 %, 0.372 (§4.6);
  - 2.51 → 0.56 (§4.7);
  - 0.0141 → 0.0166 and 3.16 → 1.34 % (§4.8);
  - 0.0189 → 0.0158 and 0.0262 → 0.0152 (§4.10);
  - 0.0944 (§4.11).

  Tables 7 and 5 are explicitly "builds of the time". §3 l.123-124 is the clearest case. It sets the current
  build's arc numbers (0.0042 parabola, 0.0066 one vector) beside an old build's 0.0094, whose matching baseline
  was 0.0083 (with the parabola at 0.0059, Table 7 row 4). The reader cannot compare them.
- **Fix.** Narrow the sentence to "Every number in Tables 1-4, 6 and the abstract comes from build dede9ed;
  Tables 5 and 7 and the motivating numbers in §4 are from the build of the time." Better: re-measure the
  motivating numbers that the ablation can produce (the arc straight-path variant, front averaged, path test
  off, Tile Blend off, VecMean before Edge) with the final build, and keep only the rest as history.

---

## Minor

**m1. The [TBD]-driven bolding is wrong in the current PDF (Table 3).** `bold_min` (make_paper.py) bolds the
smallest *finite* value, so with only McGuire measured, every McGuire cell is bold. Harmless once the table is
full, but a draft sent out now misreads. Fix (for the writing session): bold only when every applicable column of
the row is measured.

**m2. Intro numbers do not match the data or the outline.**
- "Sparks 25-50 % too bright" (l.50) against the outline's "VectorMotionBlur 1.5-3.3" on the deep fountain
  (`fusion_motion_blur_paper_draft.md` abstract).
- The outline's sh025 VMB 0.0979 (scale 0.5) against Table 5's 0.0690 ("best setting").

Fix: take every intro number from the final tables, and name the scene and the region.

**m3. Karma's vector (§3 l.101-103).** "0.483× the centred per-frame motion" at shutter 0.5 reads as a
convention of 0.483. The notes give a residual of 1.24 px, which makes this 0.5 within measurement. Say "0.5×
(measured 0.483, residual 1.24 px)", or explain the gap.

**m4. Front/revealed sets and energy.** "Energy is kept (99.9-100.1 % on every plate)" (l.63) is measured over
the frame on 2D plates. The deep-spark light ratio for ours is [TBD], and the min(w_F, 1) clamp and the reveal
weight are not energy-preserving by construction. Fix: say "energy over the frame on the 2D plates", and add the
3D scenes' frame energy to Table 3.

**m5. Scenes need a figure and a table.** §5.2 is one dense paragraph. Add thumbnails of each scene (input |
truth) and a table with these columns:
- resolution and frames;
- shutter;
- max and 99th-percentile speed in px;
- truth samples and renderer;
- object count;
- "used in development: yes/no" (M2).

**m6. Related work to add (§2).**
- Max and Lerner 1985, "A Two-and-a-Half-D Motion-Blur Algorithm" (SIGGRAPH '85): depth-layered post blur, the
  nearest ancestor of the front/back split.
- Brostow and Essa 2001, "Image-Based Motion Blur for Stop Motion Animation" (SIGGRAPH '01).
- Rosado 2007, "Motion Blur as a Post-Processing Effect" (GPU Gems 3, ch. 27).
- Korein and Badler 1983, "Temporal Anti-Aliasing in Computer Generated Animation" (SIGGRAPH '83); Sung, Pearce
  and Wang 2002, "Spatial-Temporal Antialiasing" (TVCG), as a survey next to Navarro 2011.
- Reconstruction from sparse samples, which also aims at the renderer's truth: Egan et al. 2009, "Frequency
  Analysis and Sheared Reconstruction for Rendering Motion Blur" (SIGGRAPH '09); Lehtinen et al. 2011, "Temporal
  Light Field Reconstruction for Rendering Distribution Effects" (SIGGRAPH '11).
- Deep compositing (Hillman 2013 and others), for the "one depth per pixel" limitation (l.377-378), which deep
  images address.
- Commercial: RE:Vision ReelSmart Motion Blur and Nuke VectorBlur. Name the versions; say whether depth-aware
  modes exist and why they were not measured (licences, l.90).
- The depth-slope test's ancestor: receiver-plane depth bias (for example Isidoro 2006) or plane-aware bilateral
  upsampling.
- Unreal Engine's motion blur (Jimenez' design), since the Inspector offers an "Unreal" shutter form (§3).

**m7. Wrong or incomplete citations (`refs.bib`).**
- `andersson2020flip` is FLIP for LDR. §5.1 uses **HDR**-FLIP, which is Andersson, Nilsson, Shirley and
  Akenine-Möller, "Visualizing Errors in Rendered High Dynamic Range Images", Eurographics 2021 Short Papers.
  Cite both, or the 2021 one.
- `mcguire2012`, `guertin2014`: add publisher/address (ACM; Eurographics Association) and DOIs (Guertin's is in
  the Eurographics Digital Library). BibTeX warns on both.
- `sousa2013`, `jimenez2014`: SIGGRAPH course notes with no URL, pages or publisher (BibTeX warnings). Use
  `@misc` with the course URL (advances.realtimerendering.com), or `@inproceedings` with ACM and the course
  number.
- `navarro2011`, `porterduff1984`, `cook1984`, `potmesil1983`, `kasa1976`: details look right; add DOIs.

**m8. Notation.**
- f and b mean both path segments (§4, l.152) and depth-test weights (§4.10 l.233). Rename one.
- L (half-length) and S (sample count) are introduced in prose. Collect the symbols in one place, or define
  each at first use in an equation.
- X and Y as pixels, then x(t) as a path: fine, but bold or not consistently.

**m9. No algorithm listing.** The gather's behaviour is spread over §§4.1-4.10, and only the code shows how the
pieces combine. Add one pseudocode box for `mb_gather_tile` (paths, sample loop, weights, front/rest composite).
That also makes the ablation rows readable ("− own-path samples" = which line).

**m10. Figure 1** omits CardGrowth, CardTile, CardClean and Behind, which run on the card path. Either show the
card branch as one box "card layer (4 passes)", or list the kernels in the caption. "Gather ×4 tiles" should
say "up to 4".

**m11. Table 5 (sh025) mixes builds.** Rows are the development history. That is a good story, but the reader
cannot tell which row is which part of the final filter. Better: show the final build on sh025 with the ablation
variants (the same rows as Table 4), and move the history to the supplement or one sentence.

**m12. Limitations should add:**
- the Max Blur cap (M4);
- the need for a depth pass (without one, depth is 1 everywhere, l.403: what happens then?);
- sprite growth assumes the image centre is the lens axis (stated in §4.11, repeat it here);
- one centred vector cannot represent curved paths (the "one vector" column);
- cost against Karma's 3D blur.

**m13. DOF order (§5.5).** This is a pipeline note with three numbers from one scene. It does not support the
paper's claim. Either move it to the supplement, or give the DOF settings and the measure ("on the sparks" =
which region).

**m14. Anonymity.** For a SIGGRAPH or HPG submission (double-blind), "MonoFX", "Monos pipeline", "our production
shot sh025" and the commit hash identify the authors. Use neutral names in the submitted version.

---

## Structure, clarity and English

- **Development-log voice in the method.** Many sentences give the history of a fix rather than the method:
  "in our first build…", "before it, sparks' edges lost 0.0141 → 0.0166", "a spark disc behind a slower
  tumbling cube otherwise showed…". Each method subsection should be: what the step does (one equation or rule),
  why (one sentence), and a pointer to its ablation row. Move the motivating anecdotes to Table 7 or the
  supplement.
- **Very dense sentences with numbers in parentheses.** Examples:
  - l.214-215: "A 4 px spark's rim read 4-12 px of its 22 px motion and drew a bright outline in the middle of
    its streak."
  - l.235-238: one sentence with three numbers and a semicolon chain.
  - l.249-250: "Over one pixel the bend reads about zero at scattered pixels of a sphere (depth steps of a few
    millimetres), and those pixels carried the slope along their whole path, so the bend is the larger…"

  Split them. Give the rule first and the evidence after.
- **§6 "Development process"** repeats the abstract (l.34-35) and the introduction's claim. The "Engineering
  notes" paragraph (l.355-359: hidden desktop, 8.3 paths, `-quit`, kernel name cache, seven-texture limit) is
  useful to Fusion developers but not to graphics reviewers. Move it to the supplement. Keep §6's first
  paragraph shortened to three sentences, or merge it into §5.1 as "Protocol".
- **§7 "What did not work"** is valuable and unusual; keep it. It needs three things:
  - each row's scene/region named;
  - the build or date;
  - numbers comparable to the final build where possible (M7).

  "Exact line test for the path: worse" needs a number.
- **Abstract.** It lists methods and venues of failure well. It ends on three [TBD] numbers and "fast regions" of
  an unnamed shot. Once filled, name the measure ("mean absolute error in the fast region, Karma truth").
- **Small English points.**
  - "the error in fast regions falls from … to" → "the mean absolute error in the fast region falls from … to".
  - "Real-time engines solved most of this a decade ago" → "Real-time engines addressed most of this a decade
    ago".
  - "a gather whose sample weights are coverage densities" is clear. "level neighbours" is jargon: define
    "level" (same surface within the soft depth test) at first use in §4.2, not §4.10.
  - l.47 "The extra 60 %": 6.3/4.0 is 57.5 %, so write "about 60 %".
  - "Kåsa least squares": "a Kåsa least-squares circle fit".
  - Table 1 "y up" appears for Blender only: say it for each, or in the caption.

---

## [TBD] items: essential vs nice to have

**Essential (the paper means nothing without them):**
1. Table 3, the "Input", "VMB", "Ours, one vector" and "Ours" columns for all 13 3D regions, and the lens row
   (`paper_ablation.py`, running now).
2. Table 4 (ablation) and Table 2 (depth test): they are the evidence for every method subsection.
3. sh025: final build and McGuire (Table 5, abstract `\shOurs`, `\shVmb`, `\shMcg`).
4. The deep-spark light ratios `\deepLightOurs`, `\deepLightVmb` (the abstract's second claim).
5. The cost of a 1080p frame (`\costHd`) and the timing table: the paper argues from cost in its first
   paragraph.
6. Figure 2 (crops). A graphics paper without images of the result will not pass review. The synthetic scenes
   are enough (sh025 stays numbers only).

Not [TBD] in the source, but just as essential (from the major points):
- McGuire at a k that covers the blur, and with a soft-z sweep (M3.1, M3.2).
- Held-out scenes (M2).
- Truth noise floor and frame spread (M6.2, M6.4).
- Equal-sample comparison (M3).
- A Guertin 2014 baseline, or a stated reason for leaving it out (M3).

**Nice to have:**
- HDR-FLIP over all scenes (useful as a second opinion, but per-region errors carry the paper; fix the citation,
  m7).
- More sh025 frames (two or three would turn a single number into a result; this sits between essential and
  nice).
- The timing breakdown per pass and the Samples / Max Blur sweep.
- The DOF-order numbers (§5.5) already exist; no new measurement needed.
- Supplementary video of a sequence (input / VMB / McGuire / ours / truth) for temporal behaviour.
