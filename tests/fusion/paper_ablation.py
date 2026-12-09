"""Ablation for the MonoFX Motion Blur paper (docs/papers/): the final Fuse with one change switched off at a time,
on the acceptance scenes, all variants rendered in one headless Fusion per frame.

    python tests/fusion/paper_ablation.py [out.json] [scene,scene...]

Each variant is installed as a Fuse of its own (class MonoFX_MotionBlur_<v>, kernels and params struct renamed:
Fusion caches compiled DCTL by name) and removed again by name at the end. Needs the plates the acceptance run
renders (tests/fusion/accept_motion_blur.py --blender3d --fan --particles --curl --deep --lens).
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accept_motion_blur as a  # noqa: E402
import motion_blur_plate as mbp  # noqa: E402

GATHER_SLOPE = "float wS = _clampf(2.0f - eS"
VARIANTS = {
    # name: (description, source replacements, input overrides)
    "final": ("final build", [], {}),
    "noSlope": ("depth test without the surface slope (plain 0.25 %)", [[GATHER_SLOPE, "float wS = 0.0f * _clampf(2.0f - eS"]], {}),
    "soft2": ("fixed 2 % depth softness, no slope", [[GATHER_SLOPE, "float wS = 0.0f * _clampf(2.0f - eS"]], {"DepthSoft": 2}),
    "noDirs": ("one gather direction per tile (neighbour max only)",
               [["if (mb_span(q, params) >= 1.0f) { P1 = q; K = 2; }", "if (0) { P1 = q; K = 2; }"]], {}),
    "noOwn": ("no samples on the pixel's own path", [["\t\tif (apart) {\n\t\t\tif (K == 1)", "\t\tif (0) {\n\t\t\tif (K == 1)"]], {}),
    "noReach": ("neighbour max without the reach test",
                [["if ((float)(cheb - 1) * (float)params->tile > reachT) continue;", "(void)reachT;", 2]], {}),
    "noPath": ("no path test", [["? mb_on_path(ox_, oy_, vY.z - vY.x, vY.w - vY.y) : 0.0f", "? 1.0f : 0.0f"],
                                ["? mb_on_path(ox_, oy_, vX.z - vX.x, vX.w - vX.y) : 0.0f", "? 1.0f : 0.0f"]], {}),
    "noReveal": ("revealed background at full weight", [["float reveal = _fminf(1.0f, (lX + 1.0f) / (lY + 1.0f));", "float reveal = 1.0f;"]], {}),
    "noEdge": ("no edge-vector repair", [["if ok and depth then\n\t\tlocal vec2", "if false then\n\t\tlocal vec2"]], {}),
    "noVecMean": ("no vector clean-up", [["if ok then\n\t\tlocal vec3", "if false then\n\t\tlocal vec3"]], {}),
    "noBlend": ("one tile per pixel (no Tile Blend)", [], {"TileJitter": 0}),
    "average": ("front layer averaged, not composited",
                [["float4 res = front + (total > 0.0f ? sum / total : to_float4_s(0.0f)) * (1.0f - cov);",
                  "float4 res = (sumF + sum) / (wF + total);"]], {}),
    "mirror": ("samples at X + path (mirror of the curve)",
               [["if (t < 0.0f) { sx = t * p.z; sy = t * p.w; seg = 2.0f * mb_len(p.z, p.w) / (float)S1; }\n\t\telse { sx = -t * p.x; sy = -t * p.y; seg = 2.0f * mb_len(p.x, p.y) / (float)S1; }",
                 "if (t < 0.0f) { sx = -t * p.x; sy = -t * p.y; seg = 2.0f * mb_len(p.x, p.y) / (float)S1; }\n\t\telse { sx = t * p.z; sy = t * p.w; seg = 2.0f * mb_len(p.z, p.w) / (float)S1; }"]], {}),
    "noLens": ("no lens-crossing path, card growth or card layer",
               [["if (params->vecType != 1 || px * nx + py * ny <= 0.0f) return 0;", "return 0;"]], {}),
}
# one centred vector instead of Blender's two: the final Fuse fed the plate's per-frame vector
ONE = "one"

def scenes():
    return {
        "blender3d": ("blender3d", a.B3D_FRAMES, a.B3D_OBJECTS, 0.5),
        "fan": ("blender3d_fan", a.FAN_FRAMES, a.FAN_OBJECTS, 0.5),
        "particles": ("blender3d_particles", a.PARTICLE_FRAMES, a.PARTICLE_OBJECTS, 0.5),
        "curl": ("blender3d_curl", a.CURL_FRAMES, a.CURL_OBJECTS, 0.5),
        "deep": ("blender3d_particles_deep", a.PARTICLE_FRAMES, a.DEEP_OBJECTS, 1.0),
    }


def variant_source(name):
    s = a.FUSE.read_text(encoding="utf-8")
    for old, new, *count in VARIANTS[name][1]:
        assert s.count(old) == (count[0] if count else 1), (name, old[:60])
        s = s.replace(old, new)
    tag = name
    s = s.replace('FuRegisterClass("MonoFX_MotionBlur"', f'FuRegisterClass("MonoFX_MotionBlur_{tag}"')
    s = s.replace('REGS_Name = "MonoFX Motion Blur"', f'REGS_Name = "MonoFX Motion Blur {tag}"')
    s = s.replace("MonoFXMB_", f"MonoFXMB{tag}_").replace("MbParams", f"MbParams{tag}")
    return s


def fuse_dir():
    return Path(os.environ["APPDATA"]) / "Blackmagic Design" / "Fusion" / "Fuses"


def install(names):
    a.install_fuse()
    for n in names:
        (fuse_dir() / f"MonoFX_MotionBlur_{n}.fuse").write_text(variant_source(n), encoding="utf-8", newline="\n")


def uninstall(names):
    for n in names:
        p = fuse_dir() / f"MonoFX_MotionBlur_{n}.fuse"
        if p.is_file():
            p.unlink()


def block(name, variant, values, vec_src):
    text = a.mb_block(name, values, vec_src=vec_src)
    return text.replace("Fuse.MonoFX_MotionBlur {", f"Fuse.MonoFX_MotionBlur_{variant} {{")


def regions(idx, vec, objects, shutter):
    speed = np.hypot(vec[..., 0], vec[..., 1])
    out = {}
    for k, name in objects.items():
        obj = idx == k
        if not obj.any():
            continue
        inner = obj & ~a._dilate(~obj, 3)
        reach = shutter / 2 * float(np.percentile(speed[obj], 99)) + 3
        if inner.any():
            out[name + " inside"] = inner
        out[name + " edge"] = a._dilate(obj, reach) & ~inner
        out[name + " area"] = a._dilate(obj, reach)
    return out


def run_scene(key, names, results):
    folder, frames, objects, shutter = scenes()[key]
    sh = {"Open": -shutter / 2, "Close": shutter / 2, "Samples": 32}
    tools = []
    text = ""
    for n in names:
        t = f"V_{n}"
        text += block(t, n, {"VectorType": 1, **sh, **VARIANTS[n][2]}, "VECB")
        tools.append((t, n))
    text += a.mb_block("V_one", {"VectorType": 2, **sh})
    tools.append(("V_one", ONE))
    vmb = ("VMB_a", "VMB_b")
    text += a.vmb_block(vmb[0], shutter) + a.vmb_block(vmb[1], 2 * shutter)
    tools += [(vmb[0], "vmb1"), (vmb[1], "vmb2")]
    for f in frames:
        p = a.WORK / folder / f"f{f}"
        res = a.run_tools(p, f"paper_{key}_f{f}", text, [t for t, _ in tools])
        truth = mbp.read_exr(p / "truth.0000.exr")
        image = mbp.read_exr(p / "image.0000.exr")
        idx = np.rint(mbp.read_exr(p / "index.0000.exr")[..., 0]).astype(int)
        masks = regions(idx, mbp.read_exr(p / "vectors.0000.exr"), objects, shutter)
        imgs = {**{n: res[t] for t, n in tools}, "input": image}
        for n, r in imgs.items():
            err = np.abs(np.nan_to_num(r[..., :3]) - truth[..., :3]).mean(-1)
            row = results.setdefault(key, {}).setdefault(n, {}).setdefault(f"f{f}", {})
            for m, mask in masks.items():
                if m.endswith(" area"):
                    row[m.replace(" area", " light")] = float(r[..., :3][mask].sum() / truth[..., :3][mask].sum())
                else:
                    row[m] = float(err[mask].mean())
            row["frame"] = float(err.mean())
        print(key, f, " ".join(f"{n}={results[key][n][f'f{f}']['frame']:.5f}" for n in imgs), flush=True)


def run_lens(names, results):
    d = a.WORK / "plate_lens"
    if not (d / "masks.npz").is_file():
        mbp.make_lens_plate(d)
    masks = mbp.load_masks(d)
    truth, image = mbp.read_exr(d / "truth.0000.exr"), mbp.read_exr(d / "image.0000.exr")
    text = "".join(block(f"V_{n}", n, {"VectorType": 1, "Open": -0.25, "Close": 0.25, **VARIANTS[n][2]}, "VEC")
                   for n in names)
    res = a.run_tools(d, "paper_lens", text, [f"V_{n}" for n in names])
    for n, r in {**{n: res[f"V_{n}"] for n in names}, "input": image}.items():
        row = results.setdefault("lens", {}).setdefault(n, {}).setdefault("f0", {})
        for m in ("lens", "turn"):
            row[m] = float(np.abs(np.nan_to_num(r[..., :4]) - truth[..., :4])[masks[m]].mean())
    print("lens", " ".join(f"{n}={results['lens'][n]['f0']['lens']:.4f}" for n in results["lens"]), flush=True)


def main():
    # 17 gathers in one comp take longer than one acceptance render
    d = list(mbp.render.__defaults__)
    d[-1] = 1800
    mbp.render.__defaults__ = tuple(d)
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else a.WORK / "paper_ablation.json"
    want = sys.argv[2].split(",") if len(sys.argv) > 2 else list(scenes()) + ["lens"]
    names = list(VARIANTS)
    results = json.loads(out.read_text()) if out.is_file() else {}
    install(names)
    try:
        for key in want:
            if key == "lens":
                run_lens(names, results)
            else:
                run_scene(key, names, results)
            out.write_text(json.dumps({"variants": {k: v[0] for k, v in VARIANTS.items()}, **results}, indent=1))
    finally:
        uninstall(names)


if __name__ == "__main__":
    main()
