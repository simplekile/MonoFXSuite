# What the checks catch, and what caused them on Helen

Per strand, over its polyline. `p95` = 95th percentile over strands. Reference = v006 (approved).

| check | meaning | v006 | causes found so far |
|---|---|---|---|
| kink_p95_deg | sharpest corner of a strand | 43 | lookup jumping between a lock's top side and underside (fixed: two sheets, `SHEET_GAP`); band centroids jumping (fixed: `spine_smooth`); single bad lookups on folded meshes (fixed: `strand_smooth`, median of 3); the spine frame swinging on round bands and a stale `tangentu` (fixed: angle-smoothed frame); a hard stop of the root relaxation (fixed: fading weight); too few segments on short curled locks (fixed: at least 32) |
| zigzag_p95 | bends that turn back the other way, per segment | 0.06 | same as kink |
| sharp_mean | share of joints bent over 30 deg | 0.012 | same as kink |
| maxseg_p95_cm | longest segment | 2.4 | 24 segments on a 90 cm lock (fixed: segments from `strand_segment_cm`) |
| dmax_p95_cm | farthest point from the strand's OWN lock mesh | 0.8 | roots scattered over a wide scalp region fanning in (fixed: `root_pull`) |
| dtip_p95_cm | tip distance from the mesh | 0.4 | length / frizz settings |
| other_mean | share of points sitting on another lock's mesh | 0 | fans at the root; stacked locks |
| uncovered | hair mesh with no strand curve within 6 mm | 0.035 | strands bunched mid-lock (fixed: `cross_spread`); hairclump's blend (fixed: the lock's clump drives `blend`, tightness alone never switches it off); `ps` narrower than the mesh (fixed: stretched to its edges); strand count from the root only (fixed: widest band); too coarse spines in curls (fixed: 48 points) |
| lock_uncovered_worst | the barest lock | | as above |
| lock_width_ratio_worst | hair's spread (points weighted by the strand length they stand for) / mesh's (points weighted by face area) across the lock (2nd principal axis), at least 0.7 | | low-res lock meshes: ~5 mesh points a cross-section band measured the width wrong and the hair twisted into a narrow ribbon (fixed: bands fitted to `measure_samples` points spread over the faces). Coverage misses it: a thin lock is within 6 mm of a ribbon in its middle. First thought was "caps are wider than long": the numbers said 13.8 cm long, 3.4 cm wide; measure before explaining |
| lock_start_share_worst | hair in the first 3/10 of a lock (by nearest spine point) / the mesh's share there by face area, at least 0.47 (v006's worst, hair_base_03) | | strands joining a lock where its mesh lies over them left caps and fringe 11-20 % of their mesh's share at the start; roots under floating mesh now start their lock and fill it (Helen 0.56 with no start extras); v0.1 (root_pull) 0.83 |
| width_start_off_worst | \|hair width / mesh width - 1\| in tenths 2-3, worst lock | | the fringe's start climbing from its skin to an arc 1.5-2.4 cm up (fixed: far roots become start roots) |
| width_bulge_worst | widest of tenths 2-9 over the mesh, worst lock, at most 1.4 | | fringe fin mid-arc: strands rooted under the arc climbing to it (hair_bang_09 2.0, 4-5x the lock's thickness); same fix |
| lock_dmax / lock_kink worst | the worst lock | | look at its close-up; a cap lying ~1 cm up on another whose roots all climbed to it from the skin (hair_base_08 61 deg: the far-root height is per lock) |
| density_off_worst | a lock's strand count against density x its area (`logic.lock_strands`, on its masked area since v0.2a), \|ratio - 1\|; a lock with painted skin only counts when it holds MORE than asked (roots laid out round a painted start or whorl are thinned on purpose; `density_short_painted_worst` in the JSON says by how much) | | Helen 2026-11-12: within 2 % on most locks, 16 % worst |
| root_clumped | share of roots closer than 0.3x the even spacing 1/sqrt(strands / region area) | | Helen 2026-11-12: 67 %: `root_pull` gathers every root under the mesh piece's root cross-section (hair_base_01: region 6.7 x 7.7 cm, roots in 1.1 x 1.9 cm), so the scalp between lock bases is bare at the root and the base is ~20-30x denser than the setting; small stacked locks get identical roots (hair_bang_15: 141 strands, 57 roots). Fixed 2026-11-12 (t47): roots stay where hairgen scatters them on regions that follow the meshes (`logic.region_owners`: footprint, else the mesh lying over the scalp), strands join their lock where its mesh is nearest the root and converge over `root_converge` x the offset: 3 % bunched (fringe roots pulled toward the lock's root) |
| root_spacing_low | median nearest-root distance / that even spacing (random ~0.5, even ~0.9-1.1), at least | | 0.14 on Helen, same cause; 1.0 after the fix (t47) |
| width_mid_off_worst, tip_width_off_worst | hair width / mesh width across the lock (perpendicular to the spine, sqrt(12 var) of both point clouds, binned by the nearest spine point's curveu), middle tenths and last tenth | | Helen: ~0.77-0.80 along every lock (strands do not reach the mesh's edges), 1.0 at the tip median; worst tips 1.32 (flare) and 0.61 (too tight) |
| tip_center_off_worst | hair centre off the mesh centre in the last tenth, in mesh widths | | 0.23 worst on Helen |
| fold_share, lock_fold_worst | strand points whose direction turns over 60 deg from the spine's there (folds, hooks) | | 0.02 % on Helen |
| lock_turned_worst | share of hair length turned over 30 deg from the spine, worst tenth 3-9 of any lock, at most 0.10 | | strands crossing their lock to join it, and the crown's footprint hairpins; 7e33860 0.36 (hair_base_01 / 03 / 08 / 11 / 17), v0.1 0.05. Tenths 1-2 left out: there hair leaves the skin and the crown caps' spine starts steeper than the hair (v0.1 0.6-0.9) |
| lock_inside_worst | share of a lock's hair inside its mesh's cross-section (the source section's convex hull + 0.02 cm, at every other spine point), mean over its rings, worst lock, at least 0.45 | | hair beside its mesh. Helen (t119, 61 locks): lead 0.514, W2B 0.54, worst hair_base_15 (its root ring holds 0 %: strands rise from the footprint to a cap floating over the skin); p5 0.57-0.61. 0.45 sits 0.06 under that: a lock half outside its mesh fails |
| lock_fill_w_low / lock_fill_w_high | hair p5-p95 across the width over the same of an even fill of the mesh section, mean over the body rings (0.15-0.9), lowest / highest lock, 0.80 .. 1.35 | | low: hair bunched narrower than its mesh (lock_width_ratio_worst is the same idea on the hair's mass); high: hair spread past it. Helen 0.90-1.20 (Clump 0 gives 1.18, phase A). The body already fills its mesh: note 57's thin look is not width (phase A) |
| lock_fill_d_low / lock_fill_d_high | the same in depth, 0.50 .. 1.50 | | low: a flat sheet in a thick mesh (Helen 0.62-0.64: thin caps hair_bang_08 / hair_base_19); high: hair thicker than its mesh (Helen 1.28-1.29: back ribbons thinner than Lock thickness min x width) |
| lock_edge_reach_low | the hair's edge across the width: hair p1-p99 over the same of an even fill of the mesh section (as fill_w, so a lens's thin ends are not asked for), mean over the body rings (0.15-0.9), lowest lock, at least 0.90 | | hair whose outer strands stop short of the mesh's edges (the user's hair_base_17, 2026-12-13: inside the made mesh's outline on both sides). fill_w (p5-p95 over an even fill) does not see it: hair_base_17 read fill_w 1.15. Causes found in t202: root_spread's ranks at (r + 0.5) / m (outer strand 1 / m inside), Clump pulling edge clumps in, Section's polar ranks on measured / drawn locks. Locks with under 16 strands crossing a ring are not judged |
| lock_outside_worst | share of hair beyond its lock's cross-section (mesh 1-99 % extent on its two axes across the spine) by 2 mm, worst tenth 3-9, at most 0.30 | | hair crossing the gap between the skin and a lock floating over it, in bundles: the spike on hair_base_11, fuzz on _17, standing strands on _08 (7e33860 0.30, even roots 0.53, now 0.27 at the back locks' tenth 8 as v0.1 0.25). v006 is not measurable per lock (a guide groom: its tips run past the cards, 0.97 by nearest piece); 0.30 sits under the defect caps (0.32-0.53) and over v0.1's back locks, whose shots show no crossing hair |
| skin_thin_share / lock_skin_thin_worst | scalp (and worst region) with under half the roots its regions ask for within 5 mm, whorl roots and start extras left out; at most 0.05 / 0.20 | | roots moved round lock roots leave the skin between thin: v0.1 0.84, 7e33860 0.23. Skin under floating mesh (every owner's mesh higher than the node's root_far_cm) is left out and reported apart: the tool moves those roots to the lock start on purpose, as v006 does. Stricter than v006 (0.75 there: its hand-placed roots bunch, spacing 0.51) because the user chose the set density where a lock lies within reach. Skin owned by a lock whose Latest join (`join_limit`, v0.2b) is under 1 is left out too (the artist moved its late roots to the lock start) and judged on its own line |
| latest_skin_uncovered | only on a groom with a lock whose Latest join is under 1: that lock's skin (any owner) with no hair point of any lock within 5 mm of the prim's centre, by area; at most 0.05. Read it as bare AT THE SURFACE, not as skin a camera sees: hair hanging further over the skin does not count (t84: with hair within 6 cm above and 0.5 cm sideways, no fringe skin is bare at unset, 0.5 or 0.3), points not segments, one centre a prim. Its bare share (no root within 5 mm) and its thin share were it judged are reported (`latest_join_skin`) | | Helen's fringe at 0.3: the skin under hair_bang_02 / 03 / 19 / 20 81 % without roots (v006 97 %) but covered by the hair lying over it. With no such lock no number changes |

Roots, width profile and folds are numpy over the full groom (output 1, `GROOM_REST`; 16 s on Helen). The per-lock table in
the report lists the locks that miss most, each with its width ratio by tenth, root -> tip: a lock
whose hair narrows before its mesh does reads as falling numbers at the end, a flare as a rise.


Edited and drawn locks (v0.2b, t83): every mesh check above reads the node's `MESH_CARRIED` (an edited lock's piece carried onto its edited spine), never the modelled piece: Helen's three edited locks against the modelled mesh read tip_center_off 1.67 and lock_outside 1.0, the edit itself, not a fault. A drawn lock has no mesh and is left out of them; `drawn_root_skin_worst_cm` (0.0025) and `drawn_width_off_worst` (0.20, hair width p2-p98 across the lock against the set width at 0.3 / 0.5 / 0.7 / 0.9) are its own, added only when a drawn lock exists. A drawn lock's hair reads ~0.83 of its set width (Helen drawn_01): strands fill an ellipse, the set width is its axis.

Diagnose by stage before changing code: measure the same numbers on the HDA's inner nodes
(`object_merge` of `<node>/SPINES`, `/foreach_end`, `/clump`, `/HAIR`) to find which node adds the
problem; `qc_metrics.measure`, `summary`, `profile` and `coverage` import and take any curves node.
On a copy, `node.allowEditingOfContents()` lets you try a parm on an inner node without a rebuild.

Whorls (t47): roots the tool packs at a whorl on purpose carry `whorl_root` and are left out of
density_off, root_clumped and root_spacing; the report's "Whorl" section gives their count and share and the
densest 1 cm disc of ours and of the reference (v006: 16,035 roots, 18.6 % of its roots, 5,104 / cm2 at
Helen's crown). Start roots (`start_root` without `whorl_root`) are the lock's own and are measured like
any root. The mesh is weighted by face area in the width ratio and the start share (`mesh_point_area`):
by point count a cap's densely tessellated end weighed 0.44 of it, by area 0.28. Never re-weight the hair
to pass a check: an earlier version matched the hair's mass along the lock to the mesh's and passed a
groom whose caps had 2 % of their hair at the start (review t48); that matched value is printed for
information only.
Check where the reference puts its roots (`t47_root_spread/probe_ref_roots.py`) before calling a dense
whorl a bug. Measure the hair share per tenth of a lock against its mesh's (`probe_mass.py`) and root to
own mesh vs any mesh (`probe_roots.py`) before blaming the fit: 59 % of roots over 1 cm from their own
mesh was the region rule, not the fit.

Effect checks (v0.3, `EFFECT_LIMITS`, plan section 9 and block B4). Each is the effect against its OWN parameters on
the strands it reaches, never a v0.2b limit loosened for it; the v0.2b checks keep running on the base groom.
- `curl_radius_relerr_p95` / `curl_turns_relerr_p95`: too few points a turn (16 is the rule; 8 reads small and fails
  kink_p95 on the stack), a radius or turns ramp not applied, the per-clump centre drifting from the strand.
- `kink_amp_off` / `kink_cross_off`: the x 2.18 noise gain missing (amplitude reads ~0.46), frequency not limited to the
  strand's points (crossings fall, only judged with 4+ points a period). Crossings are read on both axes (0.72 for x,
  0.85 for y), so the network's frame does not matter. A low frequency on short strands reads under 1 (0.864 at 0.25
  per cm on hair_base_03): the gain was measured at 0.6 per cm (see the plan's B4 block).
- `frizz_amp_off` / `frizz_cross_off`: today's `length_frizz` changed (B2 must keep it byte-equal); the gain and crossing
  rate are measured on Helen (FRIZZ_GAIN, FRIZZ_CROSS). A strand carries 3-6 cycles, so crossings are pooled over strands.
- `length_relerr_p95`: cut-or-extend not exact, a blend by w applied twice.
- `clump_radius_off` / `clump_nested` / `clump_cross_lock`: a level's size not passed (sizes are scene units), Clump
  Within Clumps off, a level's ids taken per groom instead of per lock (levels 2-3 repeat ids across locks: keyed by
  (lock, id)).
- `bend_err_p95_deg`: down mode reads the network's soft approach, a (1 - exp(-angle x w / a)) for a tip at a from
  down (S2's hard stop, min(angle, a), only for S2's prototype). Helen's locks hang near down, so a fault must be
  large to show: 40 for 30 reads 5.65.
- `section_outside_p95` / `section_bare_over_even` / `section_ring_off`: hair laid out in another shape than the key,
  the polar re-rank missing (bare cells +0.17), measured with Clump on (+0.145) or with the root fan in (outside 0.34 on
  hair_base_07): the check leaves out points before a strand's `fit_blend`, else keeps only strands rooted at the lock's
  start. Each point is judged at its own u (lerp(`fit_u0`, 1, i / (n - 1)), kept on `groom_cache`): the spine's frame
  there (turned by the lock's tilt) and the section fitted to the rings either side of it, blended by u. Judged at the
  station instead, a steeply tapering tip read bare (hair_back_05 +0.051, own u +0.009). The fit is to the ring's radii (a ring of another shape fails ring_off, 0.15+). Never lerp two rings: they do not start
  at the same ray. Never read the size from a ring's box alone: the ring's points sit at equal angles across the real
  lock and miss a star's tips (box map 0.052 on a right ring; fitted 0.0001).
- Measured locks on their card's rails (`Measured.rails`, not root-flipped, every Section key the measured card) are
  left out of `section_outside_p95` / `section_bare_over_even` (t218): Section does not lay them out (`fx_sec`'s 4th
  number), so judging their points by index against the key read 2.8 radii outside; the mesh checks hold them. The
  note says how many. The "why" names the worst lock and station.
- The checks above run on the base groom (Section off, Clump level 1): a Section on a mesh lock takes the hair off its
  card on purpose (width_mid 0.47 on hair_back_05 with a star).
- `effect_leak_share`: an effect moving strands outside its scope or where its ramp is 0.

Lessons that cost time:
- An average or a median over all strands passes a groom where every strand has one bad corner.
  Use the worst strand's value per strand, then a p95 over strands, and per lock.
- Distance to a strand's nearest POINT misreads coverage (points are 2 cm apart): use the curve
  (`xyzdist`).
- Attribute Blur pins every point of an open polyline with `pinborder` on: it did nothing.
- In VEX, a `prim()` / `point()` passed straight into another function or a comparison picks the
  wrong overload; read it into a typed variable first.
- A scene keeps the parm values it saved: after changing a default, check the scene's values
  (`--fresh` does not revert parms; the check scene is rebuilt with every parm reverted).
- A `%` in a VEX string that goes through Python `%` formatting breaks the build: write `%%`.
