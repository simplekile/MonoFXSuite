"""Tables, numbers and figures of the MonoFX Motion Blur paper, from the measurements in data/.

    python docs/papers/motion_blur/make_paper.py [--crops]

data/ablation.json   tests/fusion/paper_ablation.py   (final build and one change off at a time, VMB, input)
data/mcguire.json    tests/fusion/paper_mcguire.py    (McGuire et al. 2012 as published)
data/sh025.json      tests/fusion/paper_sh025.py      (numbers only)
data/timing.json     tests/fusion/paper_timing.py
data/flip.json       --crops also computes HDR-FLIP from the saved renders
data/static.json     numbers from the acceptance run of the same build
--crops reads the renders under %TEMP%/MonoFX/motion_blur_accept (left by the scripts above).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DATA, GEN = HERE / "data", HERE / "generated"
ROOT = HERE.parents[2]


def load(name):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


ABL, MCG, SH, TIM, ST, FLIP = (load(n) for n in ("ablation.json", "mcguire.json", "sh025.json", "timing.json",
                                                  "static.json", "flip.json"))

# (scene, region, label)
MAIN_ROWS = [
    ("blender3d", "torus (spin, shading) inside", "Torus inside"),
    ("blender3d", "cube (behind column) inside", "Cube behind column, inside"),
    ("blender3d", "sphere (curve, depth) edge", "Sphere in depth, edge"),
    ("fan", "fan 60 deg/frame (post in front) inside", "Fan 60$^\\circ$/f, inside"),
    ("fan", "fan 60 deg/frame (post in front) edge", "Fan 60$^\\circ$/f, edge"),
    ("particles", "sparks (emissive, fast) edge", "Fountain sparks, edge"),
    ("particles", "debris (tumbling) edge", "Fountain debris, edge"),
    ("curl", "curl particles inside", "Curl flow, inside"),
    ("curl", "curl particles edge", "Curl flow, edge"),
    ("deep", "sparks near (3-5 m) edge", "Deep sparks near, edge"),
    ("deep", "sparks mid (8-12 m) edge", "Deep sparks mid, edge"),
    ("deep", "sparks far (17-24 m) edge", "Deep sparks far, edge"),
    ("deep", "debris (3-24 m) inside", "Deep debris, inside"),
]
ABL_COLS = [
    ("blender3d", "cube (behind column) inside", "Cube in."),
    ("fan", "fan 60 deg/frame (post in front) inside", "Fan60 in."),
    ("fan", "fan 60 deg/frame (post in front) edge", "Fan60 edge"),
    ("particles", "sparks (emissive, fast) edge", "Spark edge"),
    ("curl", "curl particles inside", "Curl in."),
    ("curl", "curl particles edge", "Curl edge"),
    ("deep", "sparks near (3-5 m) inside", "Near in."),
    ("deep", "sparks near (3-5 m) edge", "Near edge"),
    ("deep", "debris (3-24 m) inside", "Debris in."),
    ("lens", "lens", "Lens"),
]


def _mean(src, scene, variant, region):
    rows = src.get(scene, {}).get(variant, {})
    vals = [r[region] for r in rows.values() if region in r and np.isfinite(r[region])]
    return float(np.mean(vals)) if vals else float("nan")


def mcg_runs(scene):
    # paper_mcguire.py writes one variant per (k, soft z): mcguire_k20_s0.02 ...
    return [v for v in MCG.get(scene, {}) if v.startswith("mcguire_")]


def mean_over_frames(scene, variant, region):
    if variant == "mcguire":
        # the best of the runs per region (Section 5.1)
        v = [_mean(MCG, scene, r, region) for r in mcg_runs(scene)]
        v = [x for x in v if np.isfinite(x)]
        if region.endswith(" light"):
            run = mcg_best_run(scene)
            return _mean(MCG, scene, run, region) if run else float("nan")
        return min(v) if v else float("nan")
    return _mean(ABL, scene, variant, region)


def mcg_best_run(scene):
    # the run with the lowest whole-frame error, for measures that are not errors (light)
    runs = [(_mean(MCG, scene, r, "frame"), r) for r in mcg_runs(scene)]
    runs = [x for x in runs if np.isfinite(x[0])]
    return min(runs)[1] if runs else None


def vmb(scene, region):
    v = [mean_over_frames(scene, k, region) for k in ("vmb1", "vmb2")]
    return float(np.nanmin(v)) if not all(np.isnan(v)) else float("nan")


TBD = r"\tbd"


def ok(v):
    return v is not None and np.isfinite(v)


def fmt(v, digits=4):
    # None: does not apply ("--"); NaN: not measured yet (TBD)
    return "--" if v is None else TBD if not np.isfinite(v) else f"{v:.{digits}f}"


def bold_min(vals, digits=4):
    # bold only once every cell that applies is measured: a lone measured cell is not "best"
    finite = [v for v in vals if ok(v)]
    best = min(finite) if finite and all(v is None or ok(v) for v in vals) else None
    return [("\\textbf{" + fmt(v, digits) + "}") if best is not None and ok(v) and abs(v - best) < 0.5 * 10 ** -digits
            else fmt(v, digits) for v in vals]


def lens_err(variant, region="lens"):
    if variant == "mcguire":
        v = [MCG["lens"][r]["f0"][region] for r in MCG.get("lens", {}) if r.startswith("mcguire_")]
        return min(v) if v else float("nan")
    return ABL.get("lens", {}).get(variant, {}).get("f0", {}).get(region, np.nan)


def method_err(method, scene, region):
    return vmb(scene, region) if method == "vmb" else mean_over_frames(scene, method, region)


def gap(method):
    """Fraction of the input's error a method removes, mean over the main table's regions; NaN until all measured."""
    g = []
    for scene, region, _ in MAIN_ROWS:
        e_in, e = mean_over_frames(scene, "input", region), method_err(method, scene, region)
        if not (ok(e_in) and ok(e)) or e_in <= 0:
            return float("nan")
        g.append((e_in - e) / e_in)
    return float(np.mean(g))


def best_count():
    n = 0
    for scene, region, _ in MAIN_ROWS:
        # against the baselines only: "one" is our own filter fed one vector
        vals = {m: method_err(m, scene, region) for m in ("vmb", "mcguire", "final")}
        if not all(ok(v) for v in vals.values()):
            return None
        n += vals["final"] < min(vals["vmb"], vals["mcguire"])
    return n


def table_main():
    lines = [r"\begin{table*}[t]", r"\caption{Mean $|$result $-$ truth$|$ per region (mean over the frames of each scene;"
             r" lower is better, best in bold). VMB: Fusion's VectorMotionBlur at the better of two scales. McGuire"
             r" 2012: the best of six runs ($k$ 20 / 100, depth softness 0.25 / 1 / 2\,\%) per region."
             r" One vector: ours fed one centred vector instead of Blender's two. Light: the light in the deep"
             r" sparks' area over the truth's (1 is right). Gap closed: $(e_\mathrm{input} - e)/e_\mathrm{input}$,"
             r" mean over the regions above it.}", r"\label{tab:main}", r"\small",
             r"\begin{tabular}{@{}lrrrrr@{}}", r"\toprule",
             r"Scene, region & Input & VMB & McGuire 2012 & Ours, one vector & Ours \\", r"\midrule"]
    for scene, region, label in MAIN_ROWS:
        vals = [mean_over_frames(scene, "input", region), vmb(scene, region), mean_over_frames(scene, "mcguire", region),
                mean_over_frames(scene, "one", region), mean_over_frames(scene, "final", region)]
        lines.append(f"{label} & " + " & ".join(bold_min(vals)) + r" \\")
    gaps = [gap(m) for m in ("input", "vmb", "mcguire", "one", "final")]
    lines.append("Gap closed, mean over these regions & " + " & ".join(
        f"{100 * g:.0f}\\,\\%" if ok(g) else TBD for g in gaps) + r" \\")
    lines.append(r"\midrule")
    lines.append(r"Held-out scenes (measured once) & \multicolumn{5}{c}{\tbd} \\")
    lines.append(r"\midrule")
    lens = [lens_err("input"), np.nan, lens_err("mcguire"), np.nan, lens_err("final")]
    lines.append("Lens plate (card past the lens) & " + " & ".join(bold_min(lens)) + r" \\")
    for key, label in (("spin", "Spin, two squares overlapping (180$^\\circ$)"),
                       ("spin_wide", "Spin, two squares overlapping (360$^\\circ$)")):
        s = ST[key]
        lines.append(f"{label} & " + " & ".join(bold_min([s['input'], s['vmb'], None, s['one'], s['ours']])) + r" \\")
    f3 = ST["fusion3d"]
    lines.append("Fusion 3D, 11 frames, whole frame & " + " & ".join(bold_min([f3['input'], f3['vmb'], None, f3['one'], f3['ours']])) + r" \\")
    if SH:
        v = [SH["input"]["fast"], min(SH["VMB5"]["fast"], SH["VMB10"]["fast"]), SH["mcguire"]["fast"], None, SH["MB"]["fast"]]
    else:
        v = [np.nan, np.nan, np.nan, None, np.nan]
    lines.append("sh025 f35 (Karma), fast region & " + " & ".join(bold_min(v)) + r" \\")
    lines.append(r"\midrule")
    lights = []
    for variant in ("input", "vmb1", "mcguire", "one", "final"):
        regs = ["sparks near (3-5 m) light", "sparks mid (8-12 m) light", "sparks far (17-24 m) light"]
        vals = [mean_over_frames("deep", variant, r) for r in regs]
        lights.append(f"{min(vals):.2f}--{max(vals):.2f}" if all(np.isfinite(vals)) else TBD)
    lines.append("Deep sparks, light / truth & " + " & ".join(lights) + r" \\")
    vals = [FLIP.get(k, np.nan) for k in ("input", "vmb", "mcguire", "one", "final")]
    lines.append("HDR-FLIP, mean over all scenes & " + " & ".join(bold_min(vals, 3)) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
    return "\n".join(lines)


def table_depth():
    rows = [("curl", "curl particles inside", "Curl flow inside"), ("curl", "curl particles edge", "Curl flow edge"),
            ("blender3d", "torus (spin, shading) inside", "Torus inside"),
            ("blender3d", "cube (behind column) inside", "Cube inside"),
            ("fan", "fan 20 deg/frame inside", "Fan 20$^\\circ$/f inside"),
            ("fan", "fan 60 deg/frame (post in front) inside", "Fan 60$^\\circ$/f inside"),
            ("deep", "debris (3-24 m) inside", "Deep debris inside"),
            ("deep", "sparks near (3-5 m) inside", "Deep sparks near inside")]
    lines = [r"\begin{table}[t]", r"\caption{The depth test (Section~\ref{sec:depth}), one build: a fixed 2\,\% softness,"
             r" 0.25\,\% alone, and 0.25\,\% with the gated slope and motion softness (final).}", r"\label{tab:depth}",
             r"\small", r"\begin{tabular}{@{}lrrr@{}}", r"\toprule", r"Region & 2\,\% & 0.25\,\% & Final \\", r"\midrule"]
    for scene, region, label in rows:
        vals = [mean_over_frames(scene, v, region) for v in ("soft2", "noSlope", "final")]
        lines.append(f"{label} & " + " & ".join(bold_min(vals)) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(lines)


ABL_ORDER = ["final", "noSlope", "soft2", "average", "mirror", "noPath", "noReach", "noDirs", "noOwn", "noBlend",
             "noEdge", "noVecMean", "noReveal", "noLens", "one"]
ABL_LABEL = {
    "final": "Final build", "noSlope": "$-$ slope in the depth test", "soft2": "$-$ slope, 2\\,\\% softness",
    "average": "front averaged, not composited", "mirror": "samples at $X$ + path", "noPath": "$-$ path test",
    "noReach": "$-$ reach test", "noDirs": "$-$ extra directions", "noOwn": "$-$ own-path samples",
    "noBlend": "$-$ Tile Blend", "noEdge": "$-$ edge-vector repair", "noVecMean": "$-$ vector clean-up",
    "noReveal": "$-$ revealed-background weight", "noLens": "$-$ lens-crossing path and cards",
    "one": "one centred vector",
}


def ablation_value(variant, scene, region):
    if scene == "lens":
        return ABL.get("lens", {}).get(variant, {}).get("f0", {}).get(region, np.nan)
    return mean_over_frames(scene, variant, region)


def table_ablation():
    lines = [r"\begin{table*}[t]", r"\caption{Ablation: the final build with one part switched off at a time (mean"
             r" $|$result $-$ truth$|$ over each scene's frames). Cells more than 3\,\% worse than the final build"
             r" are shaded; better ones are in italics.}", r"\label{tab:ablation}", r"\small",
             r"\setlength{\tabcolsep}{4pt}",
             r"\begin{tabular}{@{}l" + "r" * len(ABL_COLS) + r"@{}}", r"\toprule",
             "Variant & " + " & ".join(c[2] for c in ABL_COLS) + r" \\", r"\midrule"]
    base = [ablation_value("final", s, r) for s, r, _ in ABL_COLS]
    for v in ABL_ORDER:
        cells = []
        for (s, r, _), b in zip(ABL_COLS, base):
            x = ablation_value(v, s, r)
            c = fmt(x)
            if v != "final" and np.isfinite(x) and np.isfinite(b) and b > 0:
                if x > 1.03 * b:
                    c = r"\cellcolor{black!12}" + c
                elif x < 0.97 * b:
                    c = r"\textit{" + c + "}"
            cells.append(c)
        lines.append(ABL_LABEL[v] + " & " + " & ".join(cells) + r" \\")
        if v == "final":
            lines.append(r"\midrule")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
    return "\n".join(lines)


def table_sh025():
    lines = [r"\begin{table}[!htbp]", r"\caption{Development history on sh025 f35: error in the fast region against"
             r" Karma's 3D blur after each step, each from the build of its time (not comparable with the final"
             r" build's number, which is in Table~\ref{tab:main}).}", r"\label{tab:history}", r"\small",
             r"\begin{tabular}{@{}lr@{}}", r"\toprule", r"Step & Fast region \\", r"\midrule"]
    for label, v in ST["sh025_history"]:
        lines.append(f"{label} & {v:.4f}" + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(lines)


def table_timing():
    lines = [r"\begin{table}[!htbp]", r"\caption{Cost per frame of the filter alone (headless Fusion 21.2, RTX 4090)."
             r" Deep spark plate, 360$^\circ$ shutter.}", r"\label{tab:timing}", r"\small",
             r"\begin{tabular}{@{}lrrr@{}}", r"\toprule", r"Resolution & Samples & Max Blur & ms / frame \\", r"\midrule"]
    if not isinstance(TIM, list) or not TIM:
        lines.append(r"\multicolumn{4}{c}{\tbd{} \texttt{tests/fusion/paper\_timing.py}} \\")
    for r in TIM if isinstance(TIM, list) else []:
        lines.append(f"{r['res'].replace('x', '$\\times$')} & {r['Samples']} & {r['MaxBlur']} & {1000 * r['fuse_s']:.0f}" + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(lines)


NEGATIVE = [
    ("Cone + cylinder weights, $1/|V|$ centre, in our gather", "64 samples worse than 16 (0.071 vs 0.042), energy 100.6\\,\\%", "depends on the sample count"),
    ("Per-pixel jittered tile", "dotted rims, 0.82\\,\\% speckled pixels", "Tile Blend: 0.32\\,\\%"),
    ("More samples against speckle (256)", "0.73\\,\\% speckled", "not a sample-count problem"),
    ("Straight to Blender's full-frame vectors", "arc 0.0094 vs 0.0083 (one vector)", "parabola: 0.0059"),
    ("Exact segment test for the path", "worse (number not kept)", "samples follow the tile's path"),
    ("Second neighbour-max direction for still pixels", "fan edge 0.0154 $\\to$ 0.0151", "too small for its cost"),
    ("Vector median instead of mean", "blotches where two layers mix", "mean"),
    ("VecMean before the Edge pass", "sparks edge 0.0141 $\\to$ 0.0166", "after it: 0.0142"),
    ("Second gather for revealed background", "sparks counted twice (1.46$\\times$ light)", "adds light"),
    ("Layered gather (three passes)", "same error, moved; checker", "3$\\times$ the cost"),
    ("Vector Scale 1.2 on the curl flow", "0.0379 $\\to$ 0.0337", "a symptom of the softness"),
    ("Level neighbour only when it moves alike", "curl 0.0359 vs 0.0215", "a flow moves alike"),
    ("Level neighbour when the depth between is continuous", "curl edge 0.0203 $\\to$ 0.0232", "packed particles pass"),
    ("Softness growing with distance, or with motion alone", "debris better, near sparks worse", "a trade"),
    ("Bend over 3\\,px", "near sparks 0.3763, fan 60 0.0577", "reaches past creases"),
    ("Bend gate at 0.02--0.4$\\times$ softness", "sparks gain what fan 60 loses", "kept 0.1"),
    ("Card pixels by their own vector", "lens 0.0006 $\\to$ 0.0015", "loses the soft rim"),
]


SCENES = [
    # name, size, frames, shutter, renderer / truth, what moves, used in development
    ("2D plates", "960$\\times$540", "1", "0.5--1.0", "exact", "square, spin, arc, lens", "yes"),
    ("Blender 3D", "960$\\times$540", "\\bFrames", "0.5", "Cycles", "torus, sphere, cube", "yes"),
    ("Fans", "960$\\times$540", "\\fanFrames", "0.5", "Cycles", "20, 60$^\\circ$/frame", "yes"),
    ("Fountain", "960$\\times$540", "\\pFrames", "0.5", "Cycles", "sparks, debris", "yes"),
    ("Curl flow", "960$\\times$540", "\\curlFrames", "0.5", "Cycles", "10\\,000 particles", "yes"),
    ("Deep sparks", "960$\\times$540", "\\pFrames", "1.0", "Cycles", "sparks at 3--24\\,m", "yes"),
    ("Fusion 3D", "960$\\times$540", "11", "0.5", "Renderer3D", "particles, camera", "yes"),
    ("sh025 f35", "1920$\\times$1080", "1", "0.5", "Karma", "hair, cloth, props", "yes"),
    ("Held-out", "\\tbd", "\\tbd", "\\tbd", "Cycles, Karma", "\\tbd", "no"),
]


def table_scenes():
    lines = [r"\begin{table}[t]", r"\caption{Scenes. Speeds (99th percentile and maximum, px over the shutter) are"
             r" \tbd. ``Dev'': used while the filter was built.}", r"\label{tab:scenes}", r"\footnotesize",
             r"\setlength{\tabcolsep}{3pt}",
             r"\begin{tabular}{@{}llllll@{}}", r"\toprule", r"Scene & Frames & Shutter & Truth & Moving & Dev \\",
             r"\midrule"]
    for name, _size, frames, shutter, truth, moving, dev in SCENES:
        lines.append(f"{name} & {frames} & {shutter} & {truth} & {moving} & {dev}" + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(lines)


def table_negative():
    lines = [r"\begin{table*}[t]", r"\caption{Measured and dropped. Numbers are mean $|$result $-$ truth$|$ on the named"
             r" check, from the build of the time.}", r"\label{tab:neg}", r"\small",
             r"\begin{tabular}{@{}p{6cm}p{6.2cm}p{4.2cm}@{}}", r"\toprule", r"Tried & Result & Why dropped \\", r"\midrule"]
    for t, r, w in NEGATIVE:
        lines.append(f"{t} & {r} & {w}" + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
    return "\n".join(lines)


def numbers():
    m = {"shOurs": TBD, "shVmb": TBD, "shMcg": TBD}
    if SH:
        m["shOurs"] = f"{SH['MB']['fast']:.4f}"
        m["shVmb"] = f"{min(SH['VMB5']['fast'], SH['VMB10']['fast']):.4f}"
        m["shMcg"] = f"{SH['mcguire']['fast']:.4f}"
    regs = ["sparks near (3-5 m) light", "sparks mid (8-12 m) light", "sparks far (17-24 m) light"]
    ours = [mean_over_frames("deep", "final", r) for r in regs]
    vm = [mean_over_frames("deep", "vmb1", r) for r in regs]
    m["deepLightOurs"] = f"{min(ours):.2f}--{max(ours):.2f}" if all(np.isfinite(ours)) else TBD
    m["deepLightVmb"] = f"{min(vm):.2f}--{max(vm):.2f}" if all(np.isfinite(vm)) else TBD
    hd = [r for r in TIM if r["res"] == "1920x1080" and r["Samples"] == 32 and r["MaxBlur"] == 200] if isinstance(TIM, list) else []
    m["costHd"] = f"{1000 * hd[0]['fuse_s']:.0f}" if hd else TBD
    m["arcTwo"], m["arcOne"] = f"{ST['arc']['two']:.4f}", f"{ST['arc']['one']:.4f}"
    m["sixteen"], m["sixtyfour"] = f"{ST['plate_S16']['edge']:.4f}", f"{ST['plate_S64']['edge']:.4f}"
    m["energySixteen"] = f"{100 * ST['plate_S16']['energy']:.2f}\\,\\%"
    m["energySixtyfour"] = f"{100 * ST['plate_S64']['energy']:.2f}\\,\\%"
    m["lensOurs"] = fmt(lens_err("final"))
    m["lensInput"] = fmt(lens_err("input"))
    mc = [mean_over_frames("deep", "mcguire", r) for r in regs]
    m["deepLightMcg"] = f"{min(mc):.2f}--{max(mc):.2f}" if all(np.isfinite(mc)) else TBD
    pct = lambda g: f"{100 * g:.0f}\\,\\%" if ok(g) else TBD
    m["gapOurs"], m["gapMcg"], m["gapVmb"] = pct(gap("final")), pct(gap("mcguire")), pct(gap("vmb"))
    n = best_count()
    m["bestCount"] = f"{n} of {len(MAIN_ROWS)}" if n is not None else TBD
    lo, hi = ST["vmb_spark_light"]
    m["vmbSparkLight"] = f"{lo:.1f}--{hi:.1f}$\\times$"
    ps = MCG.get("plate", {})
    m["mcgSixteen"] = fmt(ps.get("S16", {}).get("edge", np.nan))
    m["mcgSixtyfour"] = fmt(ps.get("S64", {}).get("edge", np.nan))
    e = [ps.get(k, {}).get("energy", np.nan) for k in ("S16", "S64")]
    m["mcgEnergy"] = " and ".join(f"{100 * x:.2f}\\,\\%" for x in e) if all(np.isfinite(e)) else TBD
    d = ST["dof"]
    m["dofMbFirst"], m["dofDofFirst"], m["dofMbAlone"] = f"{d['mb_first']:.4f}", f"{d['dof_first']:.4f}", f"{d['mb_alone']:.4f}"
    sys.path.insert(0, str(ROOT / "tests" / "fusion"))
    import accept_motion_blur as a
    m["bFrames"] = ", ".join(map(str, a.B3D_FRAMES))
    m["fanFrames"] = ", ".join(map(str, a.FAN_FRAMES))
    m["pFrames"] = ", ".join(map(str, a.PARTICLE_FRAMES))
    m["curlFrames"] = ", ".join(map(str, a.CURL_FRAMES))
    m["buildCommit"] = ST.get("commit", "dede9ed")
    text = (HERE / "ablation_text.tex").read_text(encoding="utf-8") if (HERE / "ablation_text.tex").is_file() else ""
    out = "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in m.items())
    out += "\\newcommand{\\ablationText}{" + text.strip() + "}\n"
    return out


def crops_and_flip():
    os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")
    sys.path.insert(0, str(ROOT / "tests" / "fusion"))
    import cv2
    import accept_motion_blur as a
    import motion_blur_plate as mbp
    import flip_evaluator as flip
    from PIL import Image, ImageDraw, ImageFont
    import paper_ablation as pa

    def tm(im):
        im = np.clip(np.nan_to_num(im[..., :3]), 0, None)
        return (np.clip(im / (1 + im), 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)

    def heat(e, mx=0.15):
        t = np.clip(e / mx, 0, 1)
        return (np.stack([np.clip(t * 3, 0, 1), np.clip(t * 3 - 1, 0, 1), np.clip(t * 3 - 2, 0, 1)], -1) * 255).astype(np.uint8)

    def render(scene, f, v):
        if v == "mcguire":
            return np.load(DATA.parent / "cache" / f"mcguire_{scene}_f{f}.npy") if (DATA.parent / "cache" / f"mcguire_{scene}_f{f}.npy").is_file() \
                else np.load(Path(os.environ["TEMP"]) / "claude_curl" / "paper" / f"mcguire_{scene}_f{f}.npy")
        t = {"vmb": "VMB_a", "final": "V_final", "one": "V_one"}[v]
        return mbp.read_exr(a.WORK / "out" / f"paper_{scene}_f{f}" / t / f"{t}.0000.exr")[..., :3]

    # HDR-FLIP over every frame of every scene
    scores = {}
    for scene, (folder, frames, _, _) in pa.scenes().items():
        for f in frames:
            p = a.WORK / folder / f"f{f}"
            truth = np.clip(mbp.read_exr(p / "truth.0000.exr")[..., :3], 0, None).astype(np.float32)
            imgs = {"input": mbp.read_exr(p / "image.0000.exr")[..., :3]}
            for v in ("vmb", "mcguire", "one", "final"):
                imgs[v] = render(scene, f, v)
            for v, r in imgs.items():
                r = np.clip(np.nan_to_num(r), 0, None).astype(np.float32)
                _, mean, _ = flip.evaluate(truth, r, "HDR")
                scores.setdefault(v, []).append(float(mean))
    flipd = {v: float(np.mean(s)) for v, s in scores.items()}
    (DATA / "flip.json").write_text(json.dumps(flipd, indent=1))

    picks = [("deep", 20, 1, "Deep spark fountain, near sparks"), ("curl", 24, 1, "Curl flow of packed particles"),
             ("fan", 17, 2, "Fan at 60 deg/frame behind a post")]
    cols = [("input", "Input"), ("vmb", "VectorMotionBlur"), ("mcguire", "McGuire 2012"), ("final", "Ours"), ("truth", "Truth")]
    S, cell, gap = 170, 300, 8
    W = 150 + len(cols) * (cell + gap)
    H = 40 + len(picks) * (2 * cell + 3 * gap)
    sheet = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 22)
    for i, (_, lab) in enumerate(cols):
        d.text((150 + i * (cell + gap), 8), lab, font=font, fill="black")
    for j, (scene, f, obj, title) in enumerate(picks):
        folder = pa.scenes()[scene][0]
        p = a.WORK / folder / f"f{f}"
        truth = mbp.read_exr(p / "truth.0000.exr")[..., :3]
        idx = np.rint(mbp.read_exr(p / "index.0000.exr")[..., 0]).astype(int)
        imgs = {"input": mbp.read_exr(p / "image.0000.exr")[..., :3], "truth": truth}
        for v in ("vmb", "mcguire", "final"):
            imgs[v] = render(scene, f, v)
        err = {v: np.abs(np.nan_to_num(r) - truth).mean(-1) for v, r in imgs.items()}
        spread = np.max([err[v] for v in ("vmb", "mcguire")], 0) - err["final"]
        reach = a._dilate(idx == obj, 20)
        k2 = cv2.boxFilter(np.where(reach, spread, 0).astype(np.float32), -1, (S, S))
        cy, cx = np.unravel_index(np.argmax(k2), k2.shape)
        y0 = int(np.clip(cy - S // 2, 0, idx.shape[0] - S))
        x0 = int(np.clip(cx - S // 2, 0, idx.shape[1] - S))
        top = 40 + j * (2 * cell + 3 * gap)
        d.multiline_text((8, top + 10), "\n".join(title.split(", ")).replace(" ", "\n", 2), font=font, fill="black")
        for i, (v, _) in enumerate(cols):
            x = 150 + i * (cell + gap)
            sheet.paste(Image.fromarray(tm(imgs[v][y0:y0 + S, x0:x0 + S])).resize((cell, cell), Image.LANCZOS), (x, top))
            if v != "truth":
                sheet.paste(Image.fromarray(heat(err[v][y0:y0 + S, x0:x0 + S])).resize((cell, cell), Image.NEAREST),
                            (x, top + cell + gap))
                d.text((x + 6, top + 2 * cell + gap - 30), f"{err[v][y0:y0 + S, x0:x0 + S].mean():.4f}", font=font, fill="white")
    sheet.save(GEN / "crops.png")


def main():
    GEN.mkdir(exist_ok=True)
    global FLIP
    if "--crops" in sys.argv:
        crops_and_flip()
        FLIP = load("flip.json")
    for name, text in (("table_main", table_main()), ("table_depth", table_depth()), ("table_ablation", table_ablation()),
                       ("table_sh025", table_sh025()), ("table_timing", table_timing()), ("table_scenes", table_scenes()),
                       ("table_negative", table_negative()), ("numbers", numbers())):
        (GEN / f"{name}.tex").write_text(text + "\n", encoding="utf-8", newline="\n")
    if "--pdf" in sys.argv:
        tex = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "MiKTeX" / "miktex" / "bin" / "x64"
        for step in ("pdflatex", "bibtex", "pdflatex", "pdflatex"):
            args = [str(tex / f"{step}.exe")] + (["-interaction=nonstopmode", "paper.tex"] if step == "pdflatex" else ["paper"])
            subprocess.run(args, cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
