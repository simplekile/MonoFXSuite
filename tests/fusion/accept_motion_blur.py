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
    # the plate's vectors are per frame: Generic XY unless a check picks another type
    values = {"VectorType": 2, **(values or {})}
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
    masks, truth, image = _plate_images(d)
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
    """Masks, truth and input. Each edge band is also split (the user's pick, 2026-12-03): `_visible`
    where the answer is in the input, `_hidden` where the square covers the background at frame 0 and
    the revealed colour can only be guessed."""
    masks = mbp.load_masks(d)
    covered = mbp.read_exr(d / "depth.0000.exr")[..., 0] == mbp.SQ_DEPTH
    for edge in ("leading_edge", "trailing_edge"):
        masks[edge + "_hidden"] = masks[edge] & covered
        masks[edge + "_visible"] = masks[edge] & ~covered
    return masks, mbp.read_exr(d / "truth.0000.exr"), mbp.read_exr(d / "image.0000.exr")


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


def invariants(tag, res, image, m, masks):
    check(f"{tag} no NaN", m["nan"] == 0, str(m["nan"]))
    check(f"{tag} no negatives", m["neg"] == 0, str(m["neg"]))
    check(f"{tag} energy 99.5-100.5 %", 0.995 <= m["energy"] <= 1.005, f"{100 * m['energy']:.3f} %")
    check(f"{tag} still bar sharp", m["still_bar"]["max_abs"] < 1e-3, f"{m['still_bar']['max_abs']:.2e}")
    check(f"{tag} far background unchanged", m["far_background"]["max_abs"] < 1e-6,
          f"{m['far_background']['max_abs']:.2e}")
    a = res[..., 3][masks["alpha_edge"]]
    rgb = res[..., :3][masks["alpha_edge"]]
    ok = a.min() >= -1e-6 and a.max() <= 1 + 1e-4 and (rgb <= a[:, None] * 1.5 + 1e-4).all()
    check(f"{tag} alpha edge premultiplied", bool(ok), f"alpha {a.min():.3f}..{a.max():.3f}")


def check_gather():
    d = plate()
    masks, truth, image = _plate_images(d)
    base = json.loads((WORK / "baseline.json").read_text())["metrics"]
    for samples in (16, 64):
        tag = f"S{samples}"
        res = run_tools(d, f"gather_{tag}", mb_block("MB", {"Samples": samples}), ["MB"])["MB"]
        m = mbp.metrics(res, truth, image, masks)
        print(tag, json.dumps({k: m[k] for k in ("energy", "leading_edge", "trailing_edge", "alpha_edge")}))
        invariants(tag, res, image, m, masks)
        for edge in ("leading_edge", "trailing_edge"):
            v, h = edge + "_visible", edge + "_hidden"
            check(f"{tag} {v} mae <= 0.5 x VectorMotionBlur", m[v]["mae"] <= 0.5 * base[v]["mae"],
                  f"{m[v]['mae']:.4f} vs {base[v]['mae']:.4f}")
            check(f"{tag} {h} mae <= 1.2 x VectorMotionBlur", m[h]["mae"] <= 1.2 * base[h]["mae"],
                  f"{m[h]['mae']:.4f} vs {base[h]['mae']:.4f}")
        if samples == 16:
            again = run_tools(d, "gather_again", mb_block("MB", {"Samples": samples}), ["MB"])["MB"]
            check("deterministic: two renders identical", float(np.abs(again - res).max()) == 0)
    # Proxy is not checked here: a headless render ignores -proxy, and comp:Render{Proxy = 2} rendered
    # full size for MonoFX DOF too. Checked by hand in the GUI (Task 7).


def check_arc():
    """A square on a circle (30 degrees per frame). Blender's two vectors (to the previous and to the next
    frame) bend the blur at the pixel; the forward vector alone, used both ways, is off by the chord."""
    d = plate("arc", path="arc")
    masks, truth, image = _plate_images(d)
    block = (mb_block("TWO", {"VectorType": 1, "Samples": 32})
             + mb_block("ONE", {"VectorType": 2, "Samples": 32}, vec_src="VECF"))
    res = run_tools(d, "arc", block, ["TWO", "ONE"])
    m2 = mbp.metrics(res["TWO"], truth, image, masks)
    m1 = mbp.metrics(res["ONE"], truth, image, masks)
    invariants("arc two vectors", res["TWO"], image, m2, masks)
    for edge in ("leading_edge_visible", "trailing_edge_visible"):
        check(f"arc {edge}: two vectors beat one", m2[edge]["mae"] < m1[edge]["mae"],
              f"{m2[edge]['mae']:.4f} vs {m1[edge]['mae']:.4f}")


def check_karma():
    """Karma's motionvectors are the motion over the render's shutter, not per frame (S1, sh025 f35:
    0.483 x the centred per-frame motion with a 0.5 frame shutter). With Render Shutter set to that
    length, Karma vectors must give exactly what Generic XY gives with per-frame vectors."""
    d = plate()
    kfile = d / "vectors_karma.0000.exr"
    if not kfile.is_file():
        v = mbp.read_exr(d / "vectors.0000.exr")
        v[..., :2] *= 0.5
        mbp.write_exr(kfile, v)
    block = (mb_block("GEN", {"VectorType": 2})
             + mb_block("KAR", {"VectorType": 0, "RenderShutter": 0.5}, vec_src="VECK"))
    res = run_tools(d, "karma", block, ["GEN", "KAR"])
    diff = float(np.abs(res["KAR"] - res["GEN"]).max())
    check("Karma vectors / Render Shutter == per-frame vectors", diff < 1e-5, f"max diff {diff:.2e}")


def check_spin():
    for tag, shutter in (("spin", (-0.25, 0.25)), ("spin_wide", (-0.5, 0.5))):
        _check_spin(tag, shutter)


def _check_spin(tag, shutter):
    """Curved motion, a spin and occlusion (make_scene): a striped propeller spinning behind a still
    pillar, a square on a circle with another square crossing in front of it. The Fuse with Blender's
    two vectors and with one centred vector against Fusion's VectorMotionBlur (best of XScale 0.5 / 1)."""
    d = WORK / ("plate_" + tag)
    if not (d / "masks.npz").is_file():
        mbp.make_scene(d, shutter=shutter)
    sh = {"Open": shutter[0], "Close": shutter[1]}
    masks = mbp.load_masks(d)
    truth, image = mbp.read_exr(d / "truth.0000.exr"), mbp.read_exr(d / "image.0000.exr")
    s = shutter[1] - shutter[0]
    block = (mb_block("TWO", {"VectorType": 1, "Samples": 32, **sh}, vec_src="VECB")
             + mb_block("ONE", {"VectorType": 2, "Samples": 32, **sh})
             + vmb_block("VMB05", s) + vmb_block("VMB10", 2 * s))
    res = run_tools(d, tag, block, ["TWO", "ONE", "VMB05", "VMB10"])
    m = {k: mbp.metrics(v, truth, image, masks) for k, v in res.items()}
    regions = [k for k in masks if k != "far_background" and masks[k].any()]
    print(f"{tag}, shutter {shutter}: mean |result - truth|")
    print("region".ljust(20) + "".join(k.rjust(10) for k in ("input", "TWO", "ONE", "VMB05", "VMB10")))
    inp = mbp.metrics(image, truth, image, masks)
    for r in regions:
        print(r.ljust(20) + f"{inp[r]['mae']:10.4f}" + "".join(f"{m[k][r]['mae']:10.4f}" for k in ("TWO", "ONE", "VMB05", "VMB10")))
    t_energy = float(truth[..., :3].sum())
    for k in ("TWO", "ONE"):
        mk = m[k]
        check(f"{tag} {k} no NaN", mk["nan"] == 0, str(mk["nan"]))
        check(f"{tag} {k} no negatives", mk["neg"] == 0, str(mk["neg"]))
        e = float(np.nansum(res[k][..., :3])) / t_energy
        check(f"{tag} {k} energy within 1 % of the truth", 0.99 <= e <= 1.01, f"{100 * e:.2f} %")
        check(f"{tag} {k} still pillar stays sharp", mk["pillar"]["max_abs"] < 1e-3, f"{mk['pillar']['max_abs']:.2e}")
        check(f"{tag} {k} far background unchanged", mk["far_background"]["max_abs"] < 1e-6,
              f"{mk['far_background']['max_abs']:.2e}")
    for r in regions:
        if r == "pillar" or inp[r]["mae"] < 1e-4:  # nothing moves there (spin_wide's cross_only)
            continue
        best_vmb = min(m["VMB05"][r]["mae"], m["VMB10"][r]["mae"])
        check(f"{tag} {r}: Fuse (two vectors) beats VectorMotionBlur", m["TWO"][r]["mae"] < best_vmb,
              f"{m['TWO'][r]['mae']:.4f} vs {best_vmb:.4f}")
        check(f"{tag} {r}: Fuse closer than the unblurred input", m["TWO"][r]["mae"] < inp[r]["mae"],
              f"{m['TWO'][r]['mae']:.4f} vs {inp[r]['mae']:.4f}")
    # A centred vector is the exact tangent: over a 180 degree shutter (7.5 degrees each side) the path is
    # almost straight and both read alike; Blender's two vectors must never be worse.
    for r in ("spin", "arc_only"):
        check(f"{tag} {r}: two vectors no worse than one", m["TWO"][r]["mae"] <= 1.05 * m["ONE"][r]["mae"],
              f"{m['TWO'][r]['mae']:.4f} vs {m['ONE'][r]['mae']:.4f}")
    (WORK / f"{tag}.json").write_text(json.dumps({k: m[k] for k in m} | {"input": inp}, indent=1))


BLENDER = os.environ.get("BLENDER_EXE", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
HYTHON = os.environ.get("HYTHON_EXE", r"C:\Program Files\Side Effects Software\Houdini 22.0.466\bin\hython.exe")
B3D_FRAMES = (10, 23, 37)  # the torus turns 30 degrees a frame: 12 frames apart it looks the same
B3D_OBJECTS = {1: "torus (spin, shading)", 2: "sphere (curve, depth)", 3: "cube (behind column)"}
FAN_FRAMES = (10, 17, 24)  # the fast fan turns 60 degrees a frame and looks the same every 90
FAN_OBJECTS = {1: "fan 20 deg/frame", 2: "fan 60 deg/frame (post in front)"}
PARTICLE_FRAMES = (12, 20, 28)
PARTICLE_OBJECTS = {1: "sparks (emissive, fast)", 2: "debris (tumbling)"}
CURL_FRAMES = (12, 24, 36)
CURL_OBJECTS = {1: "curl particles"}
KARMA_FRAMES = (14, 20, 26)
KARMA_OBJECTS = {1: "curl particles (Karma)"}
DEEP_OBJECTS = {1: "sparks near (3-5 m)", 2: "sparks mid (8-12 m)", 3: "sparks far (17-24 m)", 6: "debris (3-24 m)"}


def _dilate(mask, r):
    import cv2
    r = max(int(np.ceil(r)), 1)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    return cv2.dilate(mask.astype(np.uint8), k).astype(bool)


def check_blender3d():
    """A 3D scene seen at an angle (tests/fusion/blender_mb_scene.py): perspective, depth along a path,
    shading that does not move with the surface, occlusion. The truth is Cycles' own motion blur (180
    degree centred shutter); the input is the same render without it, plus its Depth and Vector passes."""
    _check_b3d("objects", "blender3d", B3D_FRAMES, B3D_OBJECTS)


def check_fan():
    """Two four-blade fans seen at an angle (axes tilted 50 degrees from the view), 20 and 60 degrees a
    frame, a still post in front of the fast one: each blade point runs on an ellipse on screen."""
    _check_b3d("fan", "blender3d_fan", FAN_FRAMES, FAN_OBJECTS)


def check_particles():
    """A fountain of small emissive sparks (25-75 px a frame) and tumbling debris falling under gravity,
    many overlapping at different depths, in front of and behind a still post. Sparks are a few pixels
    wide: no "inside", only the area their streaks cover; the light in that area must stay."""
    _check_b3d("particles", "blender3d_particles", PARTICLE_FRAMES, PARTICLE_OBJECTS)


def _render_b3d(scene, folder, frames, last="truth"):
    import subprocess
    d = WORK / folder
    todo = [f for f in frames if not (d / f"f{f}" / f"{last}.0000.exr").is_file()]
    if todo:
        d.mkdir(parents=True, exist_ok=True)
        here = Path(__file__).resolve().parent
        run = dict(cwd=str(d), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # cwd: no stray .py
        if scene == "karma_curl":
            subprocess.run([HYTHON, str(here / "houdini_mb_scene.py"), str(d), *map(str, todo)], check=True, **run)
            return d
        subprocess.run([BLENDER, "-b", "--python", str(here / "blender_mb_scene.py"), "--", scene, str(d),
                        *map(str, todo)], **run)
        subprocess.run([HYTHON, str(here / "blender_mb_convert.py"), str(d), *map(str, todo)], check=True, **run)
    return d


DOF_FOCUS = 7.926479  # blender_mb_scene.py particles_dof: the post's planar distance (printed by the scene)
DOF_LENS = {"BlurFrom": 0, "FocusDistance": DOF_FOCUS, "FStop": 0.8, "FocalLength": 85, "SensorWidth": 36,
            "DepthScale": 1}


def dof_block(name, image, values=None):
    return f'''		{name} = Fuse.MonoFX_DOF {{
			Inputs = {{
{inputs_lua({**DOF_LENS, **(values or {})})}				Image = Input {{ SourceOp = "{image}", Source = "Output", }},
				Depth = Input {{ SourceOp = "DEP", Source = "Output", }},
			}},
			ViewInfo = OperatorInfo {{ Pos = {{ 220, 0 }} }},
		}},
'''


def check_dof():
    """MonoFX Motion Blur with MonoFX DOF (both Fuses installed) on the particle fountain through an 85 mm
    f/0.8 lens focused on the post. Truth: Cycles' depth of field with its motion blur in one render. Both
    orders of the two Fuses, against Cycles; DOF alone against Cycles' DOF alone as the floor."""
    d = _render_b3d("particles_dof", "blender3d_particles_dof", PARTICLE_FRAMES, last="truth_dofmb")
    sh = {"Open": -0.25, "Close": 0.25, "Samples": 32, "VectorType": 1}
    block = (dof_block("DOF", "IMG")
             + mb_block("MB", sh, vec_src="VECB")
             + dof_block("MB_DOF", "MB")
             + mb_block("DOF_MB", sh, image="DOF", vec_src="VECB")
             + vmb_block("VMB", 0.5) + dof_block("VMB_DOF", "VMB"))
    tools = ("DOF", "MB", "MB_DOF", "DOF_MB", "VMB_DOF")
    total = {}
    for f in PARTICLE_FRAMES:
        p = d / f"f{f}"
        image = mbp.read_exr(p / "image.0000.exr")
        truth = {k: mbp.read_exr(p / f"{k}.0000.exr") for k in ("truth", "truth_dof", "truth_dofmb")}
        idx = np.rint(mbp.read_exr(p / "index.0000.exr")[..., 0]).astype(int)
        vec = mbp.read_exr(p / "vectors.0000.exr")
        speed = np.hypot(vec[..., 0], vec[..., 1])
        masks = {}
        for k, name in PARTICLE_OBJECTS.items():
            obj = idx == k
            masks[name] = _dilate(obj, 0.25 * float(np.percentile(speed[obj], 99)) + 18)  # + the largest CoC
        post = idx == 4
        masks["post (in focus)"] = post & ~_dilate(~post, 2)
        masks["rest (ground, defocused)"] = ~_dilate(np.logical_or.reduce(list(masks.values())), 2)
        masks["whole frame"] = np.ones(idx.shape, bool)
        res = run_tools(p, f"dof_f{f}", block, list(tools))
        pairs = [("input vs DOF+MB", image, "truth_dofmb"), ("DOF alone vs Cycles DOF", res["DOF"], "truth_dof"),
                 ("MB alone vs Cycles MB", res["MB"], "truth"), ("MB -> DOF", res["MB_DOF"], "truth_dofmb"),
                 ("DOF -> MB", res["DOF_MB"], "truth_dofmb"), ("VMB 0.5 -> DOF", res["VMB_DOF"], "truth_dofmb")]
        for label, r, t in pairs:
            m = mbp.metrics(r, truth[t], image, masks)
            for reg in masks:
                total.setdefault(label, {}).setdefault(reg, []).append(m[reg]["mae"])
            e = float(np.nansum(r[..., :3])) / float(truth[t][..., :3].sum())
            total[label].setdefault("light / truth", []).append(e)
            if label in ("MB -> DOF", "DOF -> MB"):
                check(f"dof f{f} {label} no NaN or negatives", m["nan"] == 0 and m["neg"] == 0,
                      f"nan {m['nan']}, neg {m['neg']}")
    print("mean |result - truth| over frames " + ", ".join(map(str, PARTICLE_FRAMES)))
    regs = list(next(iter(total.values())))
    print("".ljust(26) + "".join(r[:16].rjust(17) for r in regs))
    for label, row in total.items():
        print(label.ljust(26) + "".join(f"{np.mean(row[r]):17.4f}" for r in regs))
    best = min(np.mean(total[k]["whole frame"]) for k in ("MB -> DOF", "DOF -> MB"))
    check("dof: the Fuses together beat VectorMotionBlur -> DOF", best < np.mean(total["VMB 0.5 -> DOF"]["whole frame"]),
          f"{best:.4f} vs {np.mean(total['VMB 0.5 -> DOF']['whole frame']):.4f}")
    (WORK / "dof.json").write_text(json.dumps(total, indent=1))


def check_curl():
    """About 10000 small spheres sliding on the ground in a curl-noise flow, 0.1-0.4 m a frame (up to ~25 px),
    packed so close that most touch, swirling past one another, a still post in front."""
    _check_b3d("curl", "blender3d_curl", CURL_FRAMES, CURL_OBJECTS)


def check_karma3d():
    """Karma (houdini_mb_scene.py): 30000 particles advected round a pig head by a curl-noise velocity volume
    that slides along its SDF, a still head among them; the truth is Karma's own 3D motion blur (-0.25 / 0.25,
    3 geometry samples) and the input its sharp render with Karma's motionvectors and hitPz."""
    _check_b3d("karma_curl", "karma3d_curl", KARMA_FRAMES, KARMA_OBJECTS, karma=True)


def check_deep():
    """Six fountains in the air 3 to 24 m from a low camera, a 360 degree shutter: near sparks blur 80-190 px
    (past the default Max Blur 200 with both segments), far ones a few px, near streaks across far ones."""
    _check_b3d("particles_deep", "blender3d_particles_deep", PARTICLE_FRAMES, DEEP_OBJECTS, shutter=1.0,
               extra=(("TWO400", {"VectorType": 1, "MaxBlur": 400}),))


def _check_b3d(scene, folder, frames, objects, shutter=0.5, extra=(), karma=False):
    d = _render_b3d(scene, folder, frames)
    B3D_FRAMES, B3D_OBJECTS = frames, objects
    sh = {"Open": -shutter / 2, "Close": shutter / 2, "Samples": 32}
    vmb = (f"VMB{round(10 * shutter):02d}", f"VMB{round(20 * shutter):02d}")
    # "TWO": the renderer's own vectors (Blender's two, or Karma's over its shutter); "ONE": one centred vector
    first = (mb_block("TWO", {"VectorType": 0, "RenderShutter": shutter, **sh}, vec_src="VECK") if karma
             else mb_block("TWO", {"VectorType": 1, **sh}, vec_src="VECB"))
    block = (first + mb_block("ONE", {"VectorType": 2, **sh})
             + "".join(mb_block(n, {**sh, **v}, vec_src="VECB") for n, v in extra)
             + vmb_block(vmb[0], shutter) + vmb_block(vmb[1], 2 * shutter))
    tools = ("TWO", "ONE", *(n for n, _ in extra), *vmb)
    total = {}
    for f in B3D_FRAMES:
        p = d / f"f{f}"
        image, truth = mbp.read_exr(p / "image.0000.exr"), mbp.read_exr(p / "truth.0000.exr")
        idx = np.rint(mbp.read_exr(p / "index.0000.exr")[..., 0]).astype(int)
        vec = mbp.read_exr(p / "vectors.0000.exr")
        speed = np.hypot(vec[..., 0], vec[..., 1])
        masks, moving = {}, np.zeros(idx.shape, bool)
        for k, name in B3D_OBJECTS.items():
            obj = idx == k
            if not obj.any():
                continue
            reach = shutter / 2 * float(np.percentile(speed[obj], 99)) + 3
            inner = obj & ~_dilate(~obj, 3)
            masks[name + " inside"] = inner
            masks[name + " edge"] = _dilate(obj, reach) & ~inner
            moving |= _dilate(obj, reach)
        moving |= _dilate(speed > 0.5, shutter / 2 * float(speed.max()) + 3)  # stray blended vectors (frame edges)
        column = idx == 4
        masks["column / post (still, in front)"] = column & ~_dilate(~column, 2)
        rest = ~_dilate(moving | column, 4)
        # shadows of moving objects on the still ground: Cycles blurs them, their vectors are 0
        shadow = rest & (np.abs(truth - image)[..., :3].max(-1) > 0.01)
        masks["moving shadows on still ground"] = shadow
        masks["still"] = rest & ~_dilate(shadow, 2)
        masks = {k: v for k, v in masks.items() if v.any() or k == "still"}
        res = run_tools(p, f"{folder}_f{f}", block, list(tools))
        inp = mbp.metrics(image, truth, image, masks)
        m = {k: mbp.metrics(v, truth, image, masks) for k, v in res.items()}
        print(f"frame {f}: mean |result - truth|")
        print("region".ljust(28) + "".join(k.rjust(9) for k in ("input",) + tools))
        for r in masks:
            print(r.ljust(28) + f"{inp[r]['mae']:9.4f}" + "".join(f"{m[k][r]['mae']:9.4f}" for k in tools))
            for k in ("input",) + tools:
                total.setdefault(r, {}).setdefault(k, []).append(inp[r]["mae"] if k == "input" else m[k][r]["mae"])
        for name in B3D_OBJECTS.values():
            area = masks.get(name + " edge")
            if area is None:
                continue
            if name + " inside" in masks:
                area = area | masks[name + " inside"]
            t = float(truth[..., :3][area].sum())
            print(f"  light in {name}'s area / truth: " + "  ".join(
                f"{k} {float(v[..., :3][area].sum()) / t:.3f}" for k, v in (("input", image), *res.items())))
        for k in ("TWO", "ONE"):
            check(f"{scene} f{f} {k} no NaN or negatives", m[k]["nan"] == 0 and m[k]["neg"] == 0,
                  f"nan {m[k]['nan']}, neg {m[k]['neg']}")
            calm = masks["still"] | masks.get("moving shadows on still ground", np.zeros_like(masks["still"]))
            moved = float(np.abs(res[k] - image)[calm].max())
            check(f"{scene} f{f} {k} still areas untouched", moved < 1e-5, f"{moved:.2e}")
    print("mean over frames " + ", ".join(map(str, B3D_FRAMES)))
    print("region".ljust(28) + "".join(k.rjust(9) for k in ("input",) + tools))
    for r, row in total.items():
        print(r.ljust(28) + "".join(f"{np.mean(row[k]):9.4f}" for k in ("input",) + tools))
    # VectorMotionBlur reads VEC: with Karma that is the short-shutter pass, so the Fuse is compared on the same
    # vectors (ONE); TWO there is Karma's default vectors from the blurred pass, too short on small particles
    fair = "ONE" if karma else "TWO"
    for r in total:
        if r.endswith(" edge"):
            best = min(np.mean(total[r][vmb[0]]), np.mean(total[r][vmb[1]]))
            check(f"{scene} {r}: Fuse beats VectorMotionBlur", np.mean(total[r][fair]) < best,
                  f"{np.mean(total[r][fair]):.4f} vs {best:.4f}")
    (WORK / f"{folder}.json").write_text(json.dumps(total, indent=1))


SWEEP = {
    # the same 180 degree centred shutter in every form: the same image
    "form_houdini": {"ShutterForm": 0, "Open": -0.25, "Close": 0.25},
    "form_blender": {"ShutterForm": 1, "BlPosition": 1, "BlShutter": 0.5},
    "form_film": {"ShutterForm": 2, "Angle": 180, "FilmPosition": 0},
    "form_unreal": {"ShutterForm": 3, "UeAmount": 0.5, "UeMax": 20},
    # edge values
    "angle_90": {"ShutterForm": 2, "Angle": 90},
    "angle_360": {"ShutterForm": 2, "Angle": 360},
    "opening_half": {"Open": 0, "Close": 0.5},
    "maxblur_8": {"MaxBlur": 8},
    "samples_8": {"Samples": 8},
    "samples_128": {"Samples": 128},
    "tilejitter_0": {"TileJitter": 0},
    "view_tiles": {"View": 2},
    "view_frontback": {"View": 3},
}


def check_lens():
    """A disc that is behind the camera at the next frame (motion_blur_plate.make_lens_plate): its motion to
    the next frame is projected through the image centre, so the parabola through the two vectors walks the
    wrong way (Fusion 3D S-camera test, frame 24: 0.0838 against 0.1307 unblurred). Under perspective the
    path is a straight line run unevenly; the two vectors give its depth ratio, and so its growth: the disc
    has one vector for all its pixels (a sprite), so each pixel moves away from its centre found from its
    outline. A turn far from the lens (both vectors the same way, not through the centre) keeps the parabola."""
    d = WORK / "plate_lens"
    if not (d / "masks.npz").is_file():
        mbp.make_lens_plate(d)
    masks = mbp.load_masks(d)
    truth, image = mbp.read_exr(d / "truth.0000.exr"), mbp.read_exr(d / "image.0000.exr")
    res = run_tools(d, "lens", mb_block("TWO", {"VectorType": 1, "Open": -0.25, "Close": 0.25}), ["TWO"])["TWO"]
    for name, limit in (("lens", LENS_LIMIT), ("turn", TURN_LIMIT)):
        m = masks[name]
        err = float(np.abs(np.nan_to_num(res[..., :4]) - truth[..., :4])[m].mean())
        base = float(np.abs(image[..., :4] - truth[..., :4])[m].mean())
        check(f"lens {name}: error under {limit}", err < limit, f"{err:.4f}, unblurred {base:.4f}")
    check("lens no NaN or negatives", bool(np.isfinite(res).all() and (res[..., :4] >= -1e-6).all()))


# measured 2026-12-06: lens 0.0944 before the perspective path, 0.0750 with it, 0.0472 with the card's growth
# (the disc on its exact path at its frame-0 size scores 0.0676), 0.0385 with the card as one front layer
# (no ring at its frame-0 outline), 0.0312 with Max Blur scaling the whole card alike (no dark band), 0.0100 with
# the card drawn apart, backwards over the shutter (no streaks at its back and top), 0.0006 with the card layer
# not held to Max Blur
LENS_LIMIT, TURN_LIMIT = 0.004, 0.0035


def check_sweep():
    d = plate()
    masks, truth, image = _plate_images(d)
    block = "".join(mb_block(f"SW_{k}", v) for k, v in SWEEP.items())
    res = run_tools(d, "sweep", block, [f"SW_{k}" for k in SWEEP])
    base = res["SW_form_houdini"]
    for form in ("blender", "film", "unreal"):
        diff = float(np.abs(res[f"SW_form_{form}"] - base).max())
        check(f"sweep: {form} form gives the Houdini form's image", diff == 0, f"max diff {diff:.2e}")
    for k in SWEEP:
        r = res[f"SW_{k}"]
        bad = int((~np.isfinite(r)).sum())
        check(f"sweep {k}: no NaN or inf", bad == 0, str(bad))
        if not k.startswith("view"):
            m = mbp.metrics(r, truth, image, masks)
            check(f"sweep {k}: no negatives, energy 99.5-100.5 %", m["neg"] == 0 and 0.995 <= m["energy"] <= 1.005,
                  f"neg {m['neg']}, energy {100 * m['energy']:.3f} %")


def main():
    ap = argparse.ArgumentParser()
    for flag in ("baseline", "passthrough", "prep", "gather", "arc", "karma", "sweep", "spin", "blender3d", "fan", "particles", "dof", "deep", "lens", "curl", "karma3d"):
        ap.add_argument("--" + flag, action="store_true")
    args = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if args.baseline:
        baseline()
    if args.passthrough or args.prep or args.gather or args.arc or args.karma or args.sweep or args.spin or args.blender3d or args.fan or args.particles or args.dof or args.deep or args.lens or args.curl or args.karma3d:
        install_fuse()
        if not (WORK / "baseline.json").is_file():
            baseline()
    for flag in ("passthrough", "prep", "gather", "arc", "karma", "sweep", "spin", "blender3d", "fan", "particles", "dof", "deep", "lens", "curl", "karma3d"):
        if getattr(args, flag):
            globals()["check_" + flag]()
    print("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED: {', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
