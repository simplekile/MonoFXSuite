# P7 bang zone: Point Deform per lock on sh020 (t209, 2026-12-14)

The user's ask: "thử point deform từng lọn trên sh020": does a test anim where W2's rig mesh follows the old card
mesh with SideFX Point Deform, one lock at a time, change P7's answer for the bangs? Context: `grooming_v0_4.md`
section 4, S-ANIM (t134), S-ROOT and its clean-anim re-grade (t135 / t136), P7's provisional bang zone 3 / 9 cm.

Sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t209_pd_bang_sh020/`: `scripts/pd_anim.py` (the anim),
`scripts/s_root.py` (t135's grader, copied unchanged), `scripts/compare.py` (the tables below), `out/pd{4,8,16}/`
(`rig_mesh.$F4.bgeo.sc`, `tube_anim.npz`, `tube_check.json`), `out/sroot_sh020_pd4.json`, `out/compare_pd4.json`.
Suite = `git archive 29885f7` (the clean anim's head), Houdini 22.0.466 hython, headless only, no suite code changed.

## Method

- Inputs as S-ANIM's transfer used them: t134's `sh020_s_anim.hiplc` (Helen, fresh groom, 61 locks, rest frame 1,
  sh020 frames 0-120), lock order from t134's `tube_anim.npz`.
- Deformed geometry: W2's `RIG_MESH` (output 3) at the rest frame, 61 x (24 rings x 8 + 2 caps) = 11,834 points, the
  same source as `t136_clean_anim/scripts/clean_anim.py`.
- Point Deform (SOP `pointdeform`): input 1 = the rest cards `MESH_CARRIED`, input 2 = the shot's animated cards
  `ANIM_HAIR` at the frame. Both carry `i@lock_id` from their piece: `MESH_CARRIED`'s `piece`, then `SPINES`' piece ->
  lock_id. There are 61 pieces, one per lock, and none is shared. Piece Attribute `lock_id`, so a tube takes only its own
  card piece. Radius 10 cm, Min Points 1, Rigid Projection on.
  - **The rest side is `MESH_CARRIED`, not `ANIM_HAIR` at frame 1.** `ANIM_HAIR` is in the shot's world, 342 m from the
    groom space the rig mesh is in. A first run captured against it and gave garbage (segments up to 237 x rest).
  - The two have the same point order: a rigid fit per piece from `MESH_CARRIED` to `ANIM_HAIR` at frame 1 leaves
    0.008 cm at the median.
  - The bang pieces are already bent at frame 1, up to 4.1 cm (below).
- Max Points 4 / 8 / 16 were tried. **4 is kept**: it has the fewest folds and kinks; 8 and 16 bend the tubes more (table 1).
  Point Deform cooks in 0.16 s a frame, and the whole anim takes 30 s.
- Tube check: t136's measures, plus ring 0's distance to the animated scalp. Grading: `s_root.py` unchanged,
  `S_ROOT_ZONES=1.5:1.5,1:2,10%:10%,10%:30%,3:9,1:1,0.5:1`, tube rotation, every frame, 99,927 strands, with t135's
  limits:
  - roots: 0.1 cm at lock p95, and 0.02 cm for the single worst root;
  - stretch of the first 35 %: 1.45, as lock p95 and as every strand's max;
  - joint turn: 30 deg, reported on sh020 but not graded;
  - frame to frame: 1.4, leaving out pairs whose tube moves under 0.01 cm;
  - folds.

  `compare.py` re-grades t135's own JSON files and reproduces S-ROOT's published sh020 rows for T-a and the clean anim
  exactly. T-a's 1 / 1 and 0.5 / 1 cm rows come from the pinned run, which on sh020 equals the unpinned one.

## 1. The tube alone (`out/pd*/tube_check.json`)

| Measure | PD Max Points 4 | 8 | 16 | clean anim (t136) |
|---|---|---|---|---|
| Segment length / rest, min - max | 0.18 - 1.46 | 0.14 - 1.41 | 0.12 - 1.43 | 1.000000 |
| Root-half kink, worst deg / lock-frames over 30 | 12.8 / 0 | 13.0 / 0 | 13.2 / 0 | 13.2 / 0 |
| Whole-tube kink, worst / over 30 | 134.9 / 596 | 138.3 / 607 | 158.6 / 615 | 92.7 / 269 |
| Folds (t136's rule: turning +90 deg, or a joint over 90) | 619 | 617 | 611 | 528 |
| Ring 0 off the animated scalp, worst cm (back / base / bang) | 2.44 / 0.38 / 0.46 | same | same | (t136: 2.55 at rest) |

By lock kind (Max Points 4):

- **Back locks** are carried almost rigidly: segments 0.998-1.002, kink 0.2 deg, no folds.
- **Base locks**: segments 0.994-1.006, kink 0.5 deg.
- **Every kink, fold and stretch is in the bangs.** Their segments go from 0.18 to 1.46: Point Deform does not keep a
  tube's length.

The bangs one by one (Max Points 4; worst whole-tube kink, the frames over 30 deg, folds; the clean anim's worst kink
and folds beside it):

| Lock | Kink at f1 (the rest frame) | Worst kink | Frames over 30 | Folds | Segments | Clean: kink / folds |
|---|---|---|---|---|---|---|
| hair_bang_20 | 15.8 | **134.9 at f13** | 35 (f6-45) | 92 | 0.18-1.28 | 92.7 / 96 |
| hair_bang_12 | 20.3 | **120.6 at f65** | 68 (f53-120) | 73 | 0.52-1.29 | 58.0 / 70 |
| hair_bang_16 | 31.6 | 90.2 at f8 | 37 (f1-56) | 40 | 0.59-1.36 | 35.7 / 0 |
| hair_bang_17 | 36.7 | 88.1 at f48 | 43 (f0-66) | 37 | 0.64-1.25 | 28.7 / 0 |
| hair_bang_03 | **71.1** | 74.2 at f7 | 52 (f0-64) | 112 | 0.25-1.20 | 38.1 / 85 |
| hair_bang_09 | 3.7 | 70.5 at f14 | 3 (f13-15) | 5 | 0.35-1.19 | 36.3 / 3 |
| hair_bang_14 | 12.2 | 67.6 at f32 | 94 (f19-120) | 32 | 0.49-1.28 | 31.5 / 12 |
| hair_bang_07 | 3.4 | 59.3 at f60 | 75 (f46-120) | 84 | 0.53-1.46 | 40.7 / 70 |
| hair_bang_02 | 32.5 | 55.4 at f54 | 86 (f0-120) | 78 | 0.44-1.16 | 32.6 / 0 |
| hair_bang_18 | 6.2 | 43.7 at f59 | 74 (f47-120) | 66 | 0.80-1.18 | 31.7 / 69 |
| hair_bang_04 | 6.9 | 43.4 at f13 | 25 (f13-63) | 0 | 0.85-1.18 | 37.8 / 5 |
| hair_bang_19 | 15.4 | 34.8 at f6 | 4 (f4-7) | 0 | 0.67-1.15 | 14.4 / 0 |
| hair_bang_08 | 4.8 | 7.2 at f6 | 0 | 0 | 0.95-1.07 | 8.2 / 0 |
| others (_01, _05, _06, _10, _11, _13, _15) | 2.6-15.6 | 9.4-22.5 | 0 | 0 | 0.89-1.11 | - |

At the rest frame the PD tubes are not the rest tubes. A rigid fit of each tube at f1 onto its rest leaves 1.1-4.2 cm
on 14 bangs (hair_bang_03 4.17, _20 2.86, _04 2.35, _16 2.23) and about 0 on back and base locks. The shot's bang cards
at frame 1 are bent away from the groom's rest cards, and Point Deform passes that on; the clean anim, by construction,
starts from the rest shape. Against the clean anim the bang tubes are 2.05 cm apart at the median and 6.2 cm at worst
(hair_bang_03).

## 2. Root zones, S-ROOT's grader (sh020, every frame)

Each cell gives:

- roots;
- stretch (lock p95 / strand max);
- joint turn in brackets (worst p95 deg / lock-frames over 30), not graded on sh020;
- frame-to-frame pairs over 1.4 (worst);
- folds (s_root's rule on the tube centre line);
- to_tube in cm.

A row passes when every graded limit passes.

| Zone | sh020 T-a | sh020 clean | sh020 Point Deform (Max Points 4) |
|---|---|---|---|
| none (tube only) | roots fail (2.71); 1.306 / 2.385; (116.8 / 10); 2 (1.47); 9; 0.427 | roots fail (2.66); 1.344 / 2.358; (56.8 / 86); 0; 0; 0.560 | roots fail (2.77); 1.295 / 1.991; (93.9 / 16); 0; **18**; 0.457 |
| 1.5 / 1.5 cm | 1.412 / 1.622; (44.3 / 143); 4 (2.57); 9; 0.441 | 1.553 / 1.660; (75.2 / 156); 1 (1.49); 0; 0.560 | 1.422 / **1.625**; (45.2 / 141); **4 (2.67)**; **18**; 0.482 |
| 1 / 2 cm | 1.500 / 1.605; (34.2 / 65); 2 (2.04); 9; 0.427 | 1.603 / 1.766; (61.2 / 129); 0; 0; 0.560 | **1.522 / 1.638**; (34.1 / 60); **2 (2.17)**; **18**; 0.465 |
| 10 % / 10 % | 3.327 / 8.383; (123.4 / 371); 2 (1.47); 9; 0.427 | 3.083 / 8.010; (114.9 / 365); 0; 54; 0.560 | **3.309 / 8.383**; (112.9 / 375); 0; **18**; 0.457 |
| 10 % / 30 % | 2.976 / 6.784; (96.8 / 113); 2 (1.47); 9; 0.471 | 2.643 / 6.669; (87.9 / 149); 0; 0; 0.560 | **2.999 / 6.799**; (80.0 / 111); **3 (1.49)**; **18**; 0.462 |
| 3 / 9 cm | 1.044 / 1.059; (7.4 / 0); 54 (3.99); 10; 0.660 | 1.026 / 1.044; (10.5 / 0); 32 (2.02); 0; 0.578 | 1.044 / 1.059; (6.9 / 0); **57 (4.14)**; **20**; 0.646 |
| 1 / 1 cm | 1.942 / 2.347; (76.7 / 315); 2 (1.76); 9; 0.427 | 2.148 / 2.735; (84.0 / 358); 0; 0; 0.560 | **1.993 / 2.362**; (76.1 / 310); **2 (1.98)**; **18**; 0.457 |
| 0.5 / 1 cm | 2.466 / 3.242; (77.6 / 316); 2 (1.47); 9; 0.427 | 2.412 / 2.793; (82.9 / 345); 0; 0; 0.560 | **2.494 / 3.168**; (77.9 / 313); **2 (1.45)**; **18**; 0.457 |

Roots pass in every zone for every anim (the zone brings them to the scalp). Bold marks a PD failure.

**By lock kind** (PD; `compare.py` prints every row):

- **Back locks** pass every zone: 3 / 9 cm and 10 % / 10 % at 1.045-1.061, as in T-a.
- **Base locks** pass every zone but 10 % / 30 % and 3 / 9 cm, each failing on 2 frame-to-frame pairs (1.48 / 1.55).
- **Bangs pass no zone.**

**The bangs at 3 / 9 cm, one by one** (stretch max; frame-to-frame pairs over 1.4 (worst); folds; T-a / clean / PD):

| Lock | T-a | clean | PD |
|---|---|---|---|
| hair_bang_20 | 1.013; 31 (3.99 f12); 1 | 1.016; 15 (2.02 f12); 0 | 1.013; **32 (4.14 f12)**; 0 |
| hair_bang_19 | 1.005; 8 (1.71 f33); 0 | 1.003; 9 (1.63 f58); 0 | 1.005; 8 (1.71 f33); 0 |
| hair_bang_07 | 1.016; 7 (1.61 f42); 0 | 1.015; 6 (1.54 f40); 0 | 1.017; 6 (1.57 f42); 0 |
| hair_bang_03 | 1.024; 2 (1.63 f39); 9 | 1.024; 0; 0 | 1.028; 2 (1.77 f39); **20** |
| hair_bang_08 | 1.006; 2 (1.53 f100); 0 | 1.007; 1 (1.49 f1); 0 | 1.006; 1 (1.48 f1); 0 |
| hair_bang_16 | 1.003; 0; 0 | 1.004; 0; 0 | 1.005; **2 (3.09 f100)**; 0 |
| hair_bang_17 | 1.001; 0; 0 | 1.002; 0; 0 | 1.002; **3 (1.79 f96)**; 0 |
| hair_bang_18 | 1.001; 0; 0 | 1.001; 0; 0 | 1.002; **1 (1.76 f100)**; 0 |
| the other 12 | pass | pass | pass |

With the tube alone, hair_bang_20's first-35 % stretch is 1.991 for PD, 2.385 for T-a and 2.358 for the clean anim:
Point Deform shrinks that lock's tube, with segments down to 0.18.

## 3. Conclusion

**Point Deform does not change P7's bang answer.**

- No zone passes on sh020's bangs. 3 / 9 cm is still the closest: it fails only frame-to-frame, plus 20 folds on
  hair_bang_03.
- With PD, 3 / 9 cm is worse than on the clean anim: 57 pairs, worst 4.14 at hair_bang_20 f12, against the clean
  anim's 32 pairs and 2.02. That matches T-a (54 pairs, 3.99).
- Back and base locks are unchanged: 10 % / 10 % passes them.

Why:

1. **Point Deform reproduces the transfer, not the clean anim.** It takes each card piece's full motion: translation,
   rotation and change of shape. That is what S-ANIM's `piece_fit` transfer (T-a) took too. Every PD row in section 2
   is within a few hundredths of T-a's, and section 1 shows the cards' bending carried over:
   - **hair_bang_20's crumple, f8-13, carries over.** The worst kink is 134.9 deg at f13, against 92.7 in the clean
     anim and 147.0 on the card. It makes the worst frame-to-frame pair (4.14 at f12, with 3 / 9 cm).
   - **The bang swing, f60-100, carries over.** hair_bang_12, _07, _18, _14 and _02 are over 30 deg on f46-120,
     hair_bang_12 up to 120.6 deg. It adds frame-to-frame pairs on hair_bang_16 / _17 / _18 at f96-100.
   - These are measured, not assumed.
2. **It brings back what the clean anim had removed:**
   - the cards' shape at the shot's rest frame: bangs bent 1.1-4.2 cm against the groom's rest at f1 (hair_bang_03 71
     deg at f1, and its 18-20 folds in every zone);
   - the cards' translations, which give the larger frame-to-frame jumps;
   - a stretch and shrink of its own, with tube segments 0.18-1.46 x rest. The clean anim keeps 1.000 by construction.

   Higher Max Points make each of these slightly worse.
3. As in S-ROOT, **the input decides the bang result, not the zone or the method of following the cards.** Any anim
   driven by these sh020 cards (piece_fit, Point Deform, or rotations only) carries the bangs' crumple and swing. The
   clean anim carries the least of it.

**What it means for P7:** keep 3 / 9 cm as the provisional bang zone. Back and base stay at 10 % / 10 %. The bang zone is
decided on a bang anim that does not come from these cards: the pilot's animator anim, or a hand-keyed bang swing.
Point Deform is not a better test-anim source than the clean anim. For W5b it repeats 131's finding (t197): Point Deform
keeps neither root nor length, so it is no shot path.

**Not tested:** sh025 (the ask was sh020); Max Points over 16; a radius other than 10 cm; Rigid Projection off; Point
Deform from the rest frame's own cards (`ANIM_HAIR` at f1 moved into groom space), which would drop the f1 bend but keep
the crumple and swing; a VEX port.
