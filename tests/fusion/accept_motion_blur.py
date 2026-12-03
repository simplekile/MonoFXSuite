"""Acceptance checks of the MonoFX Motion Blur Fuse on a synthetic plate, in a headless Fusion.

Run by hand (renders take seconds, so pytest does not collect it):
    python tests/fusion/accept_motion_blur.py --baseline
    python tests/fusion/accept_motion_blur.py --passthrough --prep --gather --arc

Work files go to %TEMP%/MonoFX/motion_blur_accept (MB_ACCEPT_DIR overrides). The Fuse is copied into
Fusion's user Fuses folder when its content changed (a new Fuse registers only when Fusion starts; the
headless Fusion started here is a new start).
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import motion_blur_plate as mbp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FUSE = ROOT / "apps" / "fusion" / "Fuses" / "MonoFX_MotionBlur.fuse"
WORK = mbp.long_path(os.environ.get("MB_ACCEPT_DIR") or Path(tempfile.gettempdir()) / "MonoFX" / "motion_blur_accept")
FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILS.append(name)


def install_fuse():
    dst = Path(os.environ["APPDATA"]) / "Blackmagic Design" / "Fusion" / "Fuses" / FUSE.name
    if not dst.is_file() or dst.read_bytes() != FUSE.read_bytes():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FUSE, dst)
        print(f"installed {FUSE.name} into {dst.parent}")


def plate(name="line", **kw):
    d = WORK / ("plate_" + name)
    if not (d / "masks.npz").is_file():
        mbp.make_plate(d, path=kw.pop("path", "line"), **kw)
    return d


def run_tools(plate_dir, tag, tool_block, outputs, extra=()):
    """outputs: tool names to save. Returns {tool: image}."""
    out_dir = WORK / "out" / tag
    if out_dir.exists():
        shutil.rmtree(out_dir)
    savers = [(f"S_{t}", t, out_dir / t / f"{t}.0000.exr") for t in outputs]
    for _, _, f in savers:
        f.parent.mkdir(parents=True, exist_ok=True)  # a missing folder makes Fusion ask, and wait
    comp = WORK / f"{tag}.comp"
    mbp.write_comp(comp, plate_dir, tool_block, savers)
    mbp.render(comp, [f for _, _, f in savers], extra=extra)
    return {t: mbp.read_exr(out_dir / t / f"{t}.0000.exr") for t in outputs}


def inputs_lua(values):
    return "".join(f"				{k} = Input {{ Value = {v}, }},\n" for k, v in values.items())


def vmb_block(name, xscale):
    return f'''		{name} = VectorMotionBlur {{
			Inputs = {{
				Input = Input {{ SourceOp = "IMG", Source = "Output", }},
				Vectors = Input {{ SourceOp = "VEC", Source = "Output", }},
				XScale = Input {{ Value = {xscale}, }},
			}},
			ViewInfo = OperatorInfo {{ Pos = {{ 110, 0 }} }},
		}},
'''


def mb_block(name, values=None, vectors=True, depth=True, image="IMG", vec_src="VEC"):
    links = f'				Image = Input {{ SourceOp = "{image}", Source = "Output", }},\n'
    if vectors:
        links += f'				Vectors = Input {{ SourceOp = "{vec_src}", Source = "Output", }},\n'
    if depth:
        links += '				Depth = Input { SourceOp = "DEP", Source = "Output", },\n'
    return f'''		{name} = Fuse.MonoFX_MotionBlur {{
			Inputs = {{
{inputs_lua(values or {})}{links}			}},
			ViewInfo = OperatorInfo {{ Pos = {{ 110, 0 }} }},
		}},
'''


def baseline():
    d = plate()
    masks = mbp.load_masks(d)
    truth = mbp.read_exr(d / "truth.0000.exr")
    image = mbp.read_exr(d / "image.0000.exr")
    best = None
    for xs in (0.25, 0.5, 1.0):
        res = run_tools(d, f"vmb_{xs}", vmb_block("VMB", xs), ["VMB"])["VMB"]
        m = mbp.metrics(res, truth, image, masks)
        edge = m["leading_edge"]["mae"] + m["trailing_edge"]["mae"]
        print(f"VectorMotionBlur XScale {xs}: edges mae {edge:.5f}, far max {m['far_background']['max_abs']:.2e}")
        if best is None or edge < best[1]["leading_edge"]["mae"] + best[1]["trailing_edge"]["mae"]:
            best = (xs, m)
    xs, m = best
    check("baseline far background unchanged", m["far_background"]["max_abs"] < 1e-6,
          f"{m['far_background']['max_abs']:.2e}")
    check("baseline no NaN", m["nan"] == 0, str(m["nan"]))
    (WORK / "baseline.json").write_text(json.dumps({"xscale": xs, "metrics": m}, indent=1))
    print("baseline", json.dumps(m))


def _plate_images(d):
    return (mbp.load_masks(d), mbp.read_exr(d / "truth.0000.exr"), mbp.read_exr(d / "image.0000.exr"))


SMALL_VEC = '''		SMALLVEC = BetterResize {
			Inputs = {
				Width = Input { Value = 480, },
				Height = Input { Value = 270, },
				Input = Input { SourceOp = "VEC", Source = "Output", },
			},
			ViewInfo = OperatorInfo { Pos = { 0, 99 } },
		},
'''


def check_passthrough():
    d = plate()
    _, _, image = _plate_images(d)
    block = (mb_block("NOVEC", vectors=False)
             + SMALL_VEC + mb_block("SMALL", vec_src="SMALLVEC")
             + mb_block("ZERO", {"Open": 0, "Close": 0}))
    res = run_tools(d, "passthrough", block, ["NOVEC", "SMALL", "ZERO"])
    for name, img in res.items():
        diff = float(np.abs(img[..., :4] - image[..., :4]).max())
        check(f"pass-through {name}", diff == 0, f"max diff {diff:.2e}")


def check_prep():
    d = plate()
    res = run_tools(d, "prep", mb_block("VIEWVEC", {"View": 1}), ["VIEWVEC"])["VIEWVEC"]
    # a square pixel left of the bar (row 270 from the top, x 420): 40 px/frame x half of 0.5 frame
    r, g, b = res[270, 420, 0], res[270, 420, 1], res[270, 420, 2]
    check("prep half-vector x", abs(r - 10.0) < 1e-4, f"{r}")
    check("prep half-vector y", abs(g) < 1e-4, f"{g}")
    check("prep length in blue", abs(b - 10.0) < 1e-4, f"{b}")
    still = float(np.abs(res[500, 100, :2]).max())
    check("prep background still", still == 0, f"{still}")


def main():
    ap = argparse.ArgumentParser()
    for flag in ("baseline", "passthrough", "prep", "gather", "arc"):
        ap.add_argument("--" + flag, action="store_true")
    args = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if args.baseline:
        baseline()
    if args.passthrough or args.prep or args.gather or args.arc:
        install_fuse()
        if not (WORK / "baseline.json").is_file():
            baseline()
    for flag in ("passthrough", "prep", "gather", "arc"):
        if getattr(args, flag):
            globals()["check_" + flag]()
    print("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED: {', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
