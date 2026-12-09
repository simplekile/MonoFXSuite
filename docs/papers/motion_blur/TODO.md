# Paper: what is left to measure

Review: `review.md` on branch `claude/motion-blur-paper-review-ee22dd` (session 113, 2026-12-10). Text fixes from
it are in `paper.tex`; every number still missing shows as a red [TBD] in the PDF. Measure with build dede9ed,
headless Fusion only, one Fusion render at a time.

| Item | Review | Trạng thái |
|---|---|---|
| Ablation, 14 variants, 5 scenes + lens (`tests/fusion/paper_ablation.py`) | essential | ✅ data/ablation.json |
| McGuire 2012: published (no X-skip rule), k 20/100 × soft 0.25/1/2 %, line plate S16/S64 (`paper_mcguire.py`) | M3 | ✅ 6f887de |
| Lens plate with one centred vector (ablation row "one" has no lens cell) | essential | ○ |
| Regions recomputed from saved renders: edge = swept area (truth vs input > 0.01), region sizes, spread over frames, bold rule | M6 | ○ |
| Gap closed per method, best count (make_paper.py does it once the cells are filled) | M1 | ○ |
| sh025 f35 + 2-3 more frames, numbers only (`paper_sh025.py`); McGuire best of runs there too | essential, M6.7 | ○ |
| Held-out scenes: 2 new Cycles scenes made after dede9ed, measured once | M2 | ○ |
| Truth noise floor: second Cycles render with another seed, one frame per scene | M6.2 | ○ |
| Equal-budget variant of ours (one tile, 32 samples, one path) | M3 | ○ |
| Guertin 2014 baseline, or the reason it is left out | M3 | ○ |
| Deep scene at Max Blur 400 | M4 | ○ |
| Tile Blend on/off flicker over a sequence | M6.8 | ○ |
| Timing table (`paper_timing.py`) | essential | ○ |
| Crops figure + HDR-FLIP (`make_paper.py --crops`) | essential | ○ |
| Ablation paragraph (`ablation_text.tex`) from the numbers | essential | ✅ |
| VMB: check Y scale follows XScale (Lock X/Y) in the comps | M4 | ○ |
| Scene table speeds (99th percentile, max) | m5 | ○ |
| DOIs for Guertin 2014 and the 1983-1985 SIGGRAPH papers, checked at the source | m7 | ○ |
| Anonymised version (no MonoFX / Monos / sh025 / commit) if it goes to a double-blind venue | m14 | ○ |
