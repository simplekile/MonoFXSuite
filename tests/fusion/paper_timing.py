"""Cost of MonoFX Motion Blur per frame for the paper (docs/papers/): headless Fusion, a plate scaled to each
resolution and held over N frames, timed for N + 1 frames against 1 frame; the difference / N is the cost of
one frame without Fusion's start-up.

    python tests/fusion/paper_timing.py out.json
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accept_motion_blur as a  # noqa: E402
import motion_blur_plate as mbp  # noqa: E402

os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")
import cv2  # noqa: E402

SRC = a.WORK / "blender3d_particles_deep" / "f20"
RES = {"960x540": 0.5, "1920x1080": 1.0, "3840x2160": 2.0}


def scaled_plate(name, s):
    d = a.WORK / "paper_timing" / name
    if (d / "image.0000.exr").is_file():
        return d
    d.mkdir(parents=True, exist_ok=True)
    for f, interp, vec in (("image", cv2.INTER_LINEAR, False), ("vectors_blender", cv2.INTER_NEAREST, True),
                           ("vectors", cv2.INTER_NEAREST, True), ("depth", cv2.INTER_NEAREST, False)):
        img = mbp.read_exr(SRC / f"{f}.0000.exr")
        h, w = img.shape[:2]
        out = cv2.resize(img, (round(w * 2 * s), round(h * 2 * s)), interpolation=interp)
        if vec:
            out = out * (2 * s)
        if out.ndim == 2:
            out = out[..., None]
        if out.shape[-1] < 4:
            out = np.concatenate([out, np.zeros(out.shape[:2] + (4 - out.shape[-1],), out.dtype)], -1)
            if f == "image":
                out[..., 3] = 1
        mbp.write_exr(d / f"{f}.0000.exr", out.astype(np.float32))
    return d


def comp(plate, n, values, with_fuse, w, h):
    hold = f"ExtendLast = {n}"
    block = a.mb_block("MB", {"VectorType": 1, "Open": -0.5, "Close": 0.5, **values}, vec_src="VECB") if with_fuse else ""
    text = (mbp._loader("IMG", plate / "image.0000.exr", (0, 0)) + mbp._loader("VECB", plate / "vectors_blender.0000.exr", (0, 33))
            + mbp._loader("DEP", plate / "depth.0000.exr", (0, 66))).replace("ExtendLast = 0", hold) + block
    out = a.WORK / "paper_timing" / "out" / f"t.0000.exr"
    text += mbp._saver("S", "MB" if with_fuse else "IMG", out, (300, 0))
    path = a.WORK / "paper_timing" / "t.comp"
    path.write_text(f'''Composition {{
	CurrentTime = 0,
	RenderRange = {{ 0, {n} }},
	GlobalRange = {{ 0, {n} }},
	HiQ = true,
	Version = "Fusion Studio 21.2 build 3",
	Prefs = {{ Comp = {{ FrameFormat = {{ Width = {w}, Height = {h}, }}, }}, }},
	Tools = {{
{text}	}},
}}
''', encoding="utf-8", newline="\n")
    return path, out.parent


def timed(path, outdir, n):
    for p in outdir.glob("t.*.exr") if outdir.is_dir() else ():
        p.unlink()
    outdir.mkdir(parents=True, exist_ok=True)
    last = outdir / f"t.{n:04d}.exr"
    t0 = time.time()
    cmd_frames = ("-start", "0", "-end", str(n))
    # mbp.render renders one frame; this needs a range: same hidden-desktop launch, own wait
    from hidden_desktop import HiddenProcess
    proc = HiddenProcess([mbp.FUSION, str(mbp.long_path(path)), "-render", *cmd_frames, "-quit"])
    try:
        size = None
        while time.time() - t0 < 1800:
            if last.is_file():
                s = last.stat().st_size
                if s == size and s > 0:
                    return time.time() - t0
                size = s
            time.sleep(0.05)
        raise RuntimeError("timeout")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(30)


def main():
    out = Path(sys.argv[1])
    a.install_fuse()
    rows = []
    cases = [(r, {"Samples": 32, "MaxBlur": 200}) for r in RES]
    cases += [("1920x1080", {"Samples": s, "MaxBlur": 200}) for s in (16, 64)]
    cases += [("1920x1080", {"Samples": 32, "MaxBlur": m}) for m in (100, 400)]
    for res, values in cases:
        w, h = map(int, res.split("x"))
        plate = scaled_plate(res, RES[res])
        n = 40
        times = {}
        for with_fuse in (False, True):
            t = []
            for frames in (0, n):
                path, od = comp(plate, frames, values, with_fuse, w, h)
                t.append(min(timed(path, od, frames) for _ in range(2)))
            times[with_fuse] = (t[1] - t[0]) / n
        row = {"res": res, **values, "fuse_s": times[True] - times[False], "io_s": times[False]}
        rows.append(row)
        print(json.dumps(row), flush=True)
        out.write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
