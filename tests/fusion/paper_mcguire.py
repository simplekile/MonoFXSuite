"""McGuire 2012 (tests/fusion/mcguire2012.py) on the paper's scenes, measured like paper_ablation.py.

    python tests/fusion/paper_mcguire.py out.json

Six runs per scene: tile size k 20 and 100 (the largest blur radius it can draw), relative depth softness 0.25, 1
and 2 % (the published extent is absolute; the paper reports the best run per region). Also the line plate with
16 and 64 samples (edge error and energy), for the sample-count argument of Section 4.1.
Vectors: the plates' per-frame motion (y up in the file, so y is flipped), times half the shutter.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accept_motion_blur as a  # noqa: E402
import mcguire2012  # noqa: E402
import motion_blur_plate as mbp  # noqa: E402
import paper_ablation as pa  # noqa: E402

RUNS = {f"mcguire_k{k}_s{s}": (k, s) for k in (20, 100) for s in (0.0025, 0.01, 0.02)}


def scenes(results, out):
    for key, (folder, frames, objects, shutter) in pa.scenes().items():
        for f in frames:
            p = a.WORK / folder / f"f{f}"
            image, truth = mbp.read_exr(p / "image.0000.exr"), mbp.read_exr(p / "truth.0000.exr")
            vec = mbp.read_exr(p / "vectors.0000.exr")
            depth = mbp.read_exr(p / "depth.0000.exr")[..., 0]
            idx = np.rint(mbp.read_exr(p / "index.0000.exr")[..., 0]).astype(int)
            masks = pa.regions(idx, vec, objects, shutter)
            vel = np.stack([vec[..., 0], -vec[..., 1]], -1) * (shutter / 2)
            for run, (k, soft) in RUNS.items():
                r = mcguire2012.reconstruct(image, vel, depth, k=k, samples=32, soft_z=soft)
                err = np.abs(r[..., :3] - truth[..., :3]).mean(-1)
                row = results.setdefault(key, {}).setdefault(run, {}).setdefault(f"f{f}", {})
                for m, mask in masks.items():
                    if m.endswith(" area"):
                        row[m.replace(" area", " light")] = float(r[..., :3][mask].sum() / truth[..., :3][mask].sum())
                    else:
                        row[m] = float(err[mask].mean())
                row["frame"] = float(err.mean())
                np.save(out.parent / f"{run}_{key}_f{f}.npy", r[..., :3].astype(np.float32))
                print(key, f, run, f"{row['frame']:.5f}", flush=True)
            out.write_text(json.dumps(results, indent=1))


def lens(results):
    d = a.WORK / "plate_lens"
    masks = mbp.load_masks(d)
    image, truth = mbp.read_exr(d / "image.0000.exr"), mbp.read_exr(d / "truth.0000.exr")
    vec = mbp.read_exr(d / "vectors.0000.exr")
    depth = mbp.read_exr(d / "depth.0000.exr")[..., 0]
    # Blender's two vectors: R, G to the previous frame, B, A minus the motion to the next one
    c = 0.5 * (-vec[..., 2:4] - vec[..., 0:2])
    vel = np.stack([c[..., 0], -c[..., 1]], -1) * 0.25
    for run, (k, soft) in RUNS.items():
        r = mcguire2012.reconstruct(image, vel, depth, k=k, samples=32, soft_z=soft)
        results.setdefault("lens", {})[run] = {"f0": {m: float(np.abs(r[..., :4] - truth[..., :4])[masks[m]].mean())
                                                      for m in ("lens", "turn")}}


def plate(results):
    # the moving square of accept_motion_blur.check_gather: 40 px/frame, shutter -0.25..0.25
    d = a.plate()
    masks = mbp.load_masks(d)
    image, truth = mbp.read_exr(d / "image.0000.exr"), mbp.read_exr(d / "truth.0000.exr")
    vec = mbp.read_exr(d / "vectors.0000.exr")
    depth = mbp.read_exr(d / "depth.0000.exr")[..., 0]
    vel = np.stack([vec[..., 0], -vec[..., 1]], -1) * 0.25
    for s in (16, 64):
        r = mcguire2012.reconstruct(image, vel, depth, k=20, samples=s, soft_z=0.02)
        results.setdefault("plate", {})[f"S{s}"] = {
            "edge": float(np.abs(r[..., :4] - truth[..., :4])[masks["leading_edge"]].mean()),
            "energy": float(r[..., :3].sum() / truth[..., :3].sum())}


def main():
    out = Path(sys.argv[1])
    results = {}
    plate(results)
    print("plate", results["plate"], flush=True)
    lens(results)
    print("lens", results["lens"], flush=True)
    scenes(results, out)
    out.write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
