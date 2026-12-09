"""McGuire 2012 (tests/fusion/mcguire2012.py) on the paper's scenes, measured like paper_ablation.py.

    python tests/fusion/paper_mcguire.py out.json [soft_z]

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


def main():
    out = Path(sys.argv[1])
    soft = float(sys.argv[2]) if len(sys.argv) > 2 else 0.02
    results = {}
    for key, (folder, frames, objects, shutter) in pa.scenes().items():
        for f in frames:
            p = a.WORK / folder / f"f{f}"
            image, truth = mbp.read_exr(p / "image.0000.exr"), mbp.read_exr(p / "truth.0000.exr")
            vec = mbp.read_exr(p / "vectors.0000.exr")
            depth = mbp.read_exr(p / "depth.0000.exr")[..., 0]
            vel = np.stack([vec[..., 0], -vec[..., 1]], -1) * (shutter / 2)
            r = mcguire2012.reconstruct(image, vel, depth, samples=32, soft_z=soft)
            idx = np.rint(mbp.read_exr(p / "index.0000.exr")[..., 0]).astype(int)
            masks = pa.regions(idx, vec, objects, shutter)
            err = np.abs(r[..., :3] - truth[..., :3]).mean(-1)
            row = results.setdefault(key, {}).setdefault("mcguire", {}).setdefault(f"f{f}", {})
            for m, mask in masks.items():
                if m.endswith(" area"):
                    row[m.replace(" area", " light")] = float(r[..., :3][mask].sum() / truth[..., :3][mask].sum())
                else:
                    row[m] = float(err[mask].mean())
            row["frame"] = float(err.mean())
            np.save(out.parent / f"mcguire_{key}_f{f}.npy", r[..., :3].astype(np.float32))
            print(key, f, f"{row['frame']:.5f}", flush=True)
    d = a.WORK / "plate_lens"
    masks = mbp.load_masks(d)
    image, truth = mbp.read_exr(d / "image.0000.exr"), mbp.read_exr(d / "truth.0000.exr")
    vec = mbp.read_exr(d / "vectors.0000.exr")
    depth = mbp.read_exr(d / "depth.0000.exr")[..., 0]
    # Blender's two vectors: R, G to the previous frame, B, A minus the motion to the next one
    c = 0.5 * (-vec[..., 2:4] - vec[..., 0:2])
    vel = np.stack([c[..., 0], -c[..., 1]], -1) * 0.25
    r = mcguire2012.reconstruct(image, vel, depth, samples=32, soft_z=soft)
    results["lens"] = {"mcguire": {"f0": {m: float(np.abs(r[..., :4] - truth[..., :4])[masks[m]].mean())
                                          for m in ("lens", "turn")}}}
    out.write_text(json.dumps(results, indent=1))
    print("lens", results["lens"])


if __name__ == "__main__":
    main()
