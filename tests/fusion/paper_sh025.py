"""sh025 f35 (Karma) for the paper: the final Fuse, Fusion's VectorMotionBlur and McGuire 2012 against Karma's 3D
motion blur. Numbers only: the shot's frames stay out of the paper.

    python tests/fusion/paper_sh025.py <shot35 folder> out.json
The folder holds image / vectors (Karma motionvectors) / depth / truth .0000.exr.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accept_motion_blur as a  # noqa: E402
import mcguire2012  # noqa: E402
import motion_blur_plate as mbp  # noqa: E402
import os  # noqa: E402

os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")
import cv2  # noqa: E402


def main():
    plate, out = mbp.long_path(sys.argv[1]), Path(sys.argv[2])
    a.install_fuse()
    img, truth = mbp.read_exr(plate / "image.0000.exr"), mbp.read_exr(plate / "truth.0000.exr")
    vec = mbp.read_exr(plate / "vectors.0000.exr")
    depth = mbp.read_exr(plate / "depth.0000.exr")[..., 0]
    speed = np.nan_to_num(np.hypot(vec[..., 0], vec[..., 1]))
    regions = {"moving": cv2.dilate((speed > 1).astype(np.uint8), np.ones((61, 61), np.uint8)) > 0,
               "fast": cv2.dilate((speed > 8).astype(np.uint8), np.ones((31, 31), np.uint8)) > 0}
    regions["still"] = ~regions["moving"]
    block = a.mb_block("MB", {"VectorType": 0, "RenderShutter": 0.5})
    block += a.vmb_block("VMB5", 0.5) + a.vmb_block("VMB10", 1.0)
    names = ["MB", "VMB5", "VMB10"]
    od = a.WORK / "out" / "paper_sh025"
    savers = [(f"S_{t}", t, od / t / f"{t}.0000.exr") for t in names]
    for _, _, f in savers:
        f.parent.mkdir(parents=True, exist_ok=True)
    comp = a.WORK / "paper_sh025.comp"
    mbp.write_comp(comp, plate, block, savers, w=1920, h=1080)
    mbp.render(comp, [f for _, _, f in savers], timeout=900)
    res = {t: mbp.read_exr(f) for _, t, f in savers}
    # Karma's vector is the motion over the render's 0.5-frame shutter: half of it is the half-shutter motion; y up
    vel = np.stack([np.nan_to_num(vec[..., 0]), -np.nan_to_num(vec[..., 1])], -1) * 0.5
    res["mcguire"] = mcguire2012.reconstruct(img, vel, depth, samples=32, soft_z=0.02)
    res["input"] = img
    report = {}
    for name, r in res.items():
        d = np.abs(np.nan_to_num(r[..., :3]) - truth[..., :3]).mean(-1)
        report[name] = {k: float(d[m].mean()) for k, m in regions.items()}
        report[name]["energy"] = float(np.nansum(r[..., :3]) / truth[..., :3].sum())
        np.save(out.parent / f"sh025_{name}.npy", np.nan_to_num(r[..., :3]).astype(np.float32))
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
