"""Synthetic plate, exact ground truth and a headless Fusion runner for the MonoFX Motion Blur Fuse.

The plate: a static checker background at depth 10 (NaN depth in its top 20 rows, 1e6 in the next 20, the
right quarter empty: alpha 0, depth 0), a square at depth 2 moving over it, a still bar at depth 1 in front of
the square's path, and a second square moving over the empty quarter. The truth is the mean of many
composites over the shutter interval: the exact blur, revealed background included.

Vectors (Generic XY): R, G = pixels per frame, +x right, +y UP (Fusion's and Nuke's convention), B = 0.
The arc plate writes Blender's 4 channels instead (see make_plate).
"""
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")
import cv2  # noqa: E402
import numpy as np  # noqa: E402

FUSION = os.environ.get("FUSION_EXE", r"C:\Program Files\Blackmagic Design\Fusion 21\Fusion.exe")

BG_DEPTH, SQ_DEPTH, BAR_DEPTH = 10.0, 2.0, 1.0
SQ_COLOUR = (1.5, 0.6, 0.2)
BAR_COLOUR = (0.1, 0.3, 0.9)
BAND = 15  # half-width of the edge bands, px


def write_exr(path, rgba):
    """rgba: H x W x 4 float32, row 0 = top of the image."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    assert cv2.imwrite(str(path), rgba[..., [2, 1, 0, 3]].astype(np.float32)), path


def read_exr(path):
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    assert img is not None, path
    if img.ndim == 2:
        img = img[..., None]
    if img.shape[2] == 3:
        return img[..., [2, 1, 0]]
    return img[..., [2, 1, 0, 3]]


def _cov(lo, hi, n):
    """Per pixel coverage of [lo, hi] on a row of n pixels (pixel j spans [j, j+1])."""
    j = np.arange(n, dtype=np.float64)
    return np.clip(np.minimum(j + 1, hi) - np.maximum(j, lo), 0, 1)


def _square_cov(cx, cy, size, w, h):
    """Coverage of a size x size square centred at (cx, cy) in row coordinates (y down)."""
    half = size / 2
    return np.outer(_cov(cy - half, cy + half, h), _cov(cx - half, cx + half, w))


def _over(dst, cov, colour):
    """Premultiplied over: a solid colour with coverage cov over dst (H x W x 4)."""
    src = np.zeros_like(dst)
    src[..., :3] = cov[..., None] * np.asarray(colour)
    src[..., 3] = cov
    return src + dst * (1 - cov[..., None])


def _path(kind, t, start, speed, w, h):
    """Centre (x, y down) of a moving square at time t frames. Line: start + speed*t (speed y up).
    Arc: on a circle of radius 200 px around start + (0, 200 down), 30 degrees per frame."""
    if kind == "line":
        return start[0] + speed[0] * t, start[1] - speed[1] * t
    ang = np.radians(-90 + 30 * t)
    return start[0] + 200 * np.cos(ang), start[1] + 200 + 200 * np.sin(ang)


def make_plate(out_dir, w=960, h=540, speed=(40.0, 0.0), shutter=(-0.25, 0.25), path="line", samples=256):
    out_dir = Path(out_dir)
    yy, xx = np.mgrid[0:h, 0:w]
    empty = xx >= w * 3 // 4
    checker = np.where(((xx // 8) + (yy // 8)) % 2 == 0, 0.2, 0.8)
    bg = np.zeros((h, w, 4))
    bg[..., :3] = np.where(empty, 0, checker)[..., None]
    bg[..., 3] = np.where(empty, 0, 1)
    bg_depth = np.where(empty, 0.0, BG_DEPTH)
    bg_depth[:20] = np.nan
    bg_depth[20:40] = 1e6
    bg_depth[:40][empty[:40]] = 0.0

    size = 120
    s1 = (460.0, 270.0)  # square over the checker; the bar crosses it
    s2 = (w * 7 / 8, 270.0)  # square over the empty quarter
    bar = np.outer(np.ones(h), _cov(440, 480, w))

    def frame(t):
        img = bg.copy()
        c1 = _path(path, t, s1, speed, w, h)
        c2 = _path(path, t, s2, speed, w, h)
        cov1 = _square_cov(c1[0], c1[1], size, w, h)
        cov2 = _square_cov(c2[0], c2[1], size, w, h)
        img = _over(img, cov1, SQ_COLOUR)
        img = _over(img, cov2, SQ_COLOUR)
        img = _over(img, bar, BAR_COLOUR)
        return img, cov1, cov2

    image, cov1, cov2 = frame(0.0)
    sq = np.maximum(cov1, cov2) >= 0.5
    under_bar = bar >= 0.5
    depth = np.where(under_bar, BAR_DEPTH, np.where(sq, SQ_DEPTH, bg_depth))

    vec = np.zeros((h, w, 4))
    if path == "line":
        vec[..., 0] = np.where(sq & ~under_bar, speed[0], 0)
        vec[..., 1] = np.where(sq & ~under_bar, speed[1], 0)
    else:
        # Blender's Vector pass (measured on Blender 5.2, 2026-12-03): R, G = the motion to the previous
        # frame, B, A = MINUS the motion to the next frame, pixels, y up.
        for k, t, sign in ((0, -1.0, 1.0), (2, 1.0, -1.0)):
            p0 = np.array(_path(path, 0.0, s1, speed, w, h))
            p1 = np.array(_path(path, t, s1, speed, w, h))
            d = (p1 - p0) * sign
            vec[..., k] = np.where(sq & ~under_bar, d[0], 0)
            vec[..., k + 1] = np.where(sq & ~under_bar, -d[1], 0)
    if path == "line":
        vec[..., 3] = 1.0

    o, c = shutter
    acc = np.zeros((h, w, 4))
    for i in range(samples):
        acc += frame(o + (c - o) * (i + 0.5) / samples)[0]
    truth = acc / samples

    write_exr(out_dir / "image.0000.exr", image)
    write_exr(out_dir / "vectors.0000.exr", vec)
    if path != "line":
        # the forward pair alone as a Generic XY vector (R, G), to compare one vector with two
        fwd = np.zeros_like(vec)
        fwd[..., 0], fwd[..., 1], fwd[..., 3] = -vec[..., 2], -vec[..., 3], 1.0
        write_exr(out_dir / "vectors_fwd.0000.exr", fwd)
    d4 = np.zeros((h, w, 4))
    d4[..., 0] = d4[..., 1] = d4[..., 2] = depth
    d4[..., 3] = 1
    write_exr(out_dir / "depth.0000.exr", d4)
    write_exr(out_dir / "truth.0000.exr", truth)

    def band_x(x0, cy):
        return (np.abs(xx - x0) <= BAND) & (np.abs(yy - cy) <= size / 2 - 2)

    reach = max(abs(speed[0]), abs(speed[1])) * (c - o) + 40
    if path == "arc":
        reach = 200 * np.radians(30) * (c - o) + 40
    moving = np.zeros((h, w), bool)
    for s in (s1, s2):
        moving |= (np.abs(xx - s[0]) <= size / 2 + reach) & (np.abs(yy - s[1]) <= size / 2 + reach)
    masks = {
        "still_bar": (xx >= 441) & (xx <= 478),
        "leading_edge": band_x(s1[0] + size / 2, s1[1]),
        "trailing_edge": band_x(s1[0] - size / 2, s1[1]),
        "far_background": ~moving & ~(bar > 0),
        "alpha_edge": band_x(s2[0] - size / 2, s2[1]) | band_x(s2[0] + size / 2, s2[1]),
    }
    np.savez_compressed(out_dir / "masks.npz", **masks)
    return masks



# --- Lens plate: a disc flying past the camera ---------------------------------------------------------
# A camera-facing disc (one vector for all its pixels, like a particle sprite) 0.35 units in front of a
# 600 px lens, closing 0.43 units a frame: at the next frame it is behind the camera, so its motion to the
# next frame is projected through the image centre (Fusion's Renderer3D, frame 24 of the S-camera test).
# Over the shutter it grows and speeds up. A second disc turns at this frame (its motion to the previous and
# to the next frame point the same way, as at the turns of the S), far from the lens: the parabola is right
# there. Blender's 4 channels; truth = the mean over the shutter.

LENS = dict(f=600.0, X=0.12, Y=0.06, z0=0.35, speed=0.43, r=0.05, colour=(1.4, 1.1, 0.4))
TURN = dict(c=(200.0, 400.0), vx=10.0, ay=30.0, r=30.0, depth=3.0, colour=(0.3, 0.6, 1.4))


def _lens_pose(t, w, h):
    z = LENS["z0"] - LENS["speed"] * t
    return (w / 2 + LENS["f"] * LENS["X"] / z, h / 2 - LENS["f"] * LENS["Y"] / z, LENS["f"] * LENS["r"] / z)


def _turn_pose(t):
    return TURN["c"][0] + TURN["vx"] * t, TURN["c"][1] - TURN["ay"] * t * t, TURN["r"]


def _disc_cov(cx, cy, r, w, h, ss=3):
    yy, xx = np.mgrid[0:h * ss, 0:w * ss]
    inside = (((xx + 0.5) / ss - cx) ** 2 + ((yy + 0.5) / ss - cy) ** 2) <= r * r
    return inside.reshape(h, ss, w, ss).mean((1, 3))


def make_lens_plate(out_dir, w=960, h=540, shutter=(-0.25, 0.25), samples=128):
    out_dir = Path(out_dir)

    def frame(t):
        img = np.zeros((h, w, 4))
        lens = _disc_cov(*_lens_pose(t, w, h), w, h) if LENS["z0"] - LENS["speed"] * t > 0.02 else 0 * img[..., 0]
        turn = _disc_cov(*_turn_pose(t), w, h)
        img = _over(img, turn, TURN["colour"])
        return _over(img, lens, LENS["colour"]), lens, turn

    image, lens0, turn0 = frame(0.0)
    on_lens, on_turn = lens0 >= 0.5, (turn0 >= 0.5) & (lens0 < 0.5)
    vec = np.zeros((h, w, 4))
    for on, pose in ((on_lens, lambda t: _lens_pose(t, w, h)), (on_turn, _turn_pose)):
        c0, cp, cn = np.array(pose(0.0)[:2]), np.array(pose(-1.0)[:2]), np.array(pose(1.0)[:2])
        prev, nxt = cp - c0, cn - c0  # y down
        for k, val in ((0, prev[0]), (1, -prev[1]), (2, -nxt[0]), (3, nxt[1])):
            vec[..., k] = np.where(on, val, vec[..., k])
    depth = np.where(on_lens, LENS["z0"], np.where(on_turn, TURN["depth"], 0.0))
    o, c = shutter
    acc = np.zeros((h, w, 4))
    for i in range(samples):
        acc += frame(o + (c - o) * (i + 0.5) / samples)[0]
    write_exr(out_dir / "image.0000.exr", image)
    write_exr(out_dir / "vectors.0000.exr", vec)
    write_exr(out_dir / "depth.0000.exr", np.stack([depth, depth, depth, np.ones_like(depth)], -1))
    write_exr(out_dir / "truth.0000.exr", acc / samples)
    yy, xx = np.mgrid[0:h, 0:w]
    masks = {}
    for name, pose in (("lens", lambda t: _lens_pose(t, w, h)), ("turn", _turn_pose)):
        m = np.zeros((h, w), bool)
        for t in np.linspace(o, c, 9):
            x, y, r = pose(t)
            m |= (np.abs(xx - x) <= r + 20) & (np.abs(yy - y) <= r + 20)
        masks[name] = m
    np.savez_compressed(out_dir / "masks.npz", **masks)
    return masks


# --- Spin / curve / occlusion scene ------------------------------------------------------------------
# A striped propeller spinning about its centre (30 degrees per frame) whose right tip passes behind a
# still pillar; a striped square moving on a circle (25 degrees per frame) with another square in front
# of it moving the other way on a line. Each object is a rigid body: a pixel's motion is that of the
# material point it shows at frame 0, so the vectors are exact (Blender's two, and one centred vector).

SPIN = dict(c=(300.0, 270.0), half=(120.0, 18.0), deg=30.0, depth=3.0, colour=(1.2, 0.5, 0.15))
PILLAR = dict(x0=360, x1=392, depth=1.0, colour=(0.1, 0.3, 0.9))
ARC = dict(c=(700.0, 270.0), r=140.0, deg=25.0, half=(40.0, 40.0), depth=5.0, colour=(0.3, 1.0, 0.4))
CROSS = dict(c=(720.0, 160.0), v=(-60.0, 0.0), half=(35.0, 35.0), depth=2.0, colour=(1.0, 0.2, 0.8))


def _rot(a, x, y):
    ca, sa = np.cos(a), np.sin(a)
    return ca * x - sa * y, sa * x + ca * y


def _objects():
    """name -> (pose(t) -> (centre x, centre y, angle rad), half extents, depth, colour). y down."""
    def spin(t):
        return SPIN["c"][0], SPIN["c"][1], np.radians(SPIN["deg"] * t)

    def arc(t):
        a = np.radians(-90 + ARC["deg"] * t)
        return ARC["c"][0] + ARC["r"] * np.cos(a), ARC["c"][1] + ARC["r"] * np.sin(a), 0.0

    def cross(t):
        return CROSS["c"][0] + CROSS["v"][0] * t, CROSS["c"][1] - CROSS["v"][1] * t, 0.0

    return {
        "spin": (spin, SPIN["half"], SPIN["depth"], SPIN["colour"]),
        "arc": (arc, ARC["half"], ARC["depth"], ARC["colour"]),
        "cross": (cross, CROSS["half"], CROSS["depth"], CROSS["colour"]),
    }


def _stripes(lx, ly):
    """Texture in the object's own frame, so a spin or a move shows inside the shape too."""
    return 0.55 + 0.45 * ((np.floor(lx / 12) + np.floor(ly / 12)) % 2)


def _layer(pose, half, colour, t, w, h, ss=3):
    """Premultiplied RGB and coverage of one textured rectangle at time t, ss x ss samples a pixel."""
    cx, cy, a = pose(t)
    rad = float(np.hypot(*half)) + 2
    x0, x1 = max(int(cx - rad), 0), min(int(cx + rad) + 1, w)
    y0, y1 = max(int(cy - rad), 0), min(int(cy + rad) + 1, h)
    rgb = np.zeros((h, w, 3))
    cov = np.zeros((h, w))
    if x1 <= x0 or y1 <= y0:
        return rgb, cov
    off = (np.arange(ss) + 0.5) / ss
    ys = (np.arange(y0, y1)[:, None] + off[None, :]).reshape(-1)
    xs = (np.arange(x0, x1)[:, None] + off[None, :]).reshape(-1)
    X, Y = np.meshgrid(xs, ys)
    lx, ly = _rot(-a, X - cx, Y - cy)
    inside = (np.abs(lx) <= half[0]) & (np.abs(ly) <= half[1])
    tex = np.where(inside, _stripes(lx, ly), 0.0)
    hh, ww = y1 - y0, x1 - x0
    cov[y0:y1, x0:x1] = inside.reshape(hh, ss, ww, ss).mean(axis=(1, 3))
    t_ = tex.reshape(hh, ss, ww, ss).mean(axis=(1, 3))
    rgb[y0:y1, x0:x1] = t_[..., None] * np.asarray(colour)
    return rgb, cov


def make_scene(out_dir, w=960, h=540, shutter=(-0.25, 0.25), samples=256):
    out_dir = Path(out_dir)
    yy, xx = np.mgrid[0:h, 0:w]
    bg = np.zeros((h, w, 4))
    bg[..., :3] = np.where(((xx // 8) + (yy // 8)) % 2 == 0, 0.2, 0.8)[..., None]
    bg[..., 3] = 1
    pillar = np.outer(np.ones(h), _cov(PILLAR["x0"], PILLAR["x1"], w))
    objs = _objects()
    order = sorted(objs, key=lambda k: -objs[k][2])  # back to front

    def frame(t):
        img = bg.copy()
        covs = {}
        for k in order:
            pose, half, depth, colour = objs[k]
            rgb, cov = _layer(pose, half, colour, t, w, h)
            covs[k] = cov
            img = np.concatenate([rgb, cov[..., None]], -1) + img * (1 - cov[..., None])
        img = _over(img, pillar, PILLAR["colour"])
        return img, covs

    image, covs = frame(0.0)
    # the front surface at frame 0: pillar, else the nearest object covering half the pixel, else background
    depth = np.full((h, w), BG_DEPTH)
    front = np.full((h, w), "", dtype=object)
    for k in order:
        m = covs[k] >= 0.5
        depth[m] = objs[k][2]
        front[m] = k
    on_pillar = pillar >= 0.5
    depth[on_pillar] = PILLAR["depth"]
    front[on_pillar] = ""

    # rigid motion of the material point each pixel shows: frame 0 -> t
    px, py = xx + 0.5, yy + 0.5

    def moved(k, t):
        pose = objs[k][0]
        cx0, cy0, a0 = pose(0.0)
        lx, ly = _rot(-a0, px - cx0, py - cy0)
        cx, cy, a = pose(t)
        rx, ry = _rot(a, lx, ly)
        return cx + rx - px, cy + ry - py  # y down

    prev = [np.zeros((h, w)), np.zeros((h, w))]
    nxt = [np.zeros((h, w)), np.zeros((h, w))]
    for k in objs:
        m = front == k
        for store, t in ((prev, -1.0), (nxt, 1.0)):
            dx, dy = moved(k, t)
            store[0][m], store[1][m] = dx[m], dy[m]
    blender = np.zeros((h, w, 4))  # R, G to the previous frame; B, A minus to the next; y up
    blender[..., 0], blender[..., 1] = prev[0], -prev[1]
    blender[..., 2], blender[..., 3] = -nxt[0], nxt[1]
    centred = np.zeros((h, w, 4))  # one vector a frame, y up: what a straight-line renderer writes
    centred[..., 0] = (nxt[0] - prev[0]) / 2
    centred[..., 1] = -(nxt[1] - prev[1]) / 2
    centred[..., 3] = 1

    o, c = shutter
    acc = np.zeros((h, w, 4))
    for i in range(samples):
        acc += frame(o + (c - o) * (i + 0.5) / samples)[0]
    truth = acc / samples

    write_exr(out_dir / "image.0000.exr", image)
    write_exr(out_dir / "vectors.0000.exr", centred)
    write_exr(out_dir / "vectors_blender.0000.exr", blender)
    d4 = np.zeros((h, w, 4))
    d4[..., :3] = depth[..., None]
    d4[..., 3] = 1
    write_exr(out_dir / "depth.0000.exr", d4)
    write_exr(out_dir / "truth.0000.exr", truth)

    spin_r = np.hypot(px - SPIN["c"][0], py - SPIN["c"][1])
    near_pillar = (xx >= PILLAR["x0"] - 24) & (xx < PILLAR["x0"]) & (spin_r <= 125)
    arc_box = np.zeros((h, w), bool)
    for t in np.linspace(o - 0.1, c + 0.1, 9):
        cx, cy, _ = objs["arc"][0](t)
        arc_box |= (np.abs(px - cx) <= 60) & (np.abs(py - cy) <= 60)
    cross_box = np.zeros((h, w), bool)
    for t in np.linspace(o - 0.1, c + 0.1, 9):
        cx, cy, _ = objs["cross"][0](t)
        cross_box |= (np.abs(px - cx) <= 55) & (np.abs(py - cy) <= 55)
    masks = {
        "pillar": (xx >= PILLAR["x0"] + 1) & (xx <= PILLAR["x1"] - 2),
        "spin": (spin_r <= 125) & ~(pillar > 0) & ~near_pillar,
        "spin_behind_pillar": near_pillar,
        "arc_only": arc_box & ~cross_box,
        "arc_cross_overlap": arc_box & cross_box,
        "cross_only": cross_box & ~arc_box,
    }
    masks["far_background"] = ~(spin_r <= 135) & ~arc_box & ~cross_box & ~(pillar > 0)
    np.savez_compressed(out_dir / "masks.npz", **masks)
    return masks


def load_masks(out_dir):
    with np.load(Path(out_dir) / "masks.npz") as m:
        return {k: m[k] for k in m.files}


def _loader(name, filename, pos, inputs="", around=False):
    # around: a three-frame sequence (.0000-.0002) laid over frames -1..1, so frame 0 has neighbours
    n, start = (3, -1) if around else (1, 0)
    return f'''		{name} = Loader {{
			Clips = {{ Clip {{ ID = "Clip1", Filename = "{Path(filename).as_posix()}", FormatID = "OpenEXRFormat",
				Length = {n}, LengthSetManually = true, TrimIn = 0, TrimOut = {n - 1}, ExtendFirst = 0, ExtendLast = 0,
				Loop = 0, AspectMode = 0, Depth = 0, TimeCode = 0, GlobalStart = {start}, GlobalEnd = {start + n - 1} }} }},
			Inputs = {{
{inputs}			}},
			ViewInfo = OperatorInfo {{ Pos = {{ {pos[0]}, {pos[1]} }} }},
		}},
'''


def _saver(name, source, filename, pos):
    return f'''		{name} = Saver {{
			Inputs = {{
				Clip = Input {{
					Value = Clip {{
						Filename = "{Path(filename).as_posix()}",
						FormatID = "OpenEXRFormat",
						Length = 0, Saving = true, TrimIn = 0, ExtendFirst = 0, ExtendLast = 0, Loop = 1,
						AspectMode = 0, Depth = 0, TimeCode = 0, GlobalStart = -2000000000, GlobalEnd = 0
					}},
				}},
				OutputFormat = Input {{ Value = FuID {{ "OpenEXRFormat" }}, }},
				["OpenEXRFormat.Depth"] = Input {{ Value = 2, }},
				["OpenEXRFormat.Compression"] = Input {{ Value = 3, }},
				Input = Input {{ SourceOp = "{source}", Source = "Output", }},
			}},
			ViewInfo = OperatorInfo {{ Pos = {{ {pos[0]}, {pos[1]} }} }},
		}},
'''


VEL_INPUTS = ('''				["Clip1.OpenEXRFormat.XVelName"] = Input { Value = FuID { "R" }, },
				["Clip1.OpenEXRFormat.YVelName"] = Input { Value = FuID { "G" }, },
''')


def write_comp(path, plate_dir, tool_block, savers, w=960, h=540):
    """tool_block: Lua text of the tools under test, reading Loaders IMG, VEC, DEP.
    savers: [(saver name, source tool, output file)]. Outputs are written as name.0000.exr."""
    plate_dir = long_path(plate_dir)
    tools = (_loader("IMG", plate_dir / "image.0000.exr", (0, 0))
             # R, G also feed Fusion's velocity channels, which its own VectorMotionBlur reads
             + _loader("VEC", plate_dir / "vectors.0000.exr", (0, 33), VEL_INPUTS)
             # depth_seq/: the depth of the frames before, at and after this one (a card's growth reads them)
             + (_loader("DEP", plate_dir / "depth_seq" / "depth.0000.exr", (0, 66), around=True)
                if (plate_dir / "depth_seq" / "depth.0002.exr").is_file()
                else _loader("DEP", plate_dir / "depth.0000.exr", (0, 66)))
             + (_loader("VECF", plate_dir / "vectors_fwd.0000.exr", (0, 99))
                if (plate_dir / "vectors_fwd.0000.exr").is_file() else "")
             + (_loader("VECK", plate_dir / "vectors_karma.0000.exr", (0, 132))
                if (plate_dir / "vectors_karma.0000.exr").is_file() else "")
             + (_loader("VECB", plate_dir / "vectors_blender.0000.exr", (0, 165))
                if (plate_dir / "vectors_blender.0000.exr").is_file() else "")
             + tool_block)
    for i, (name, source, out) in enumerate(savers):
        tools += _saver(name, source, out, (220 + 110 * i, 0))
    comp = f'''Composition {{
	CurrentTime = 0,
	RenderRange = {{ 0, 0 }},
	GlobalRange = {{ 0, 0 }},
	HiQ = true,
	Version = "Fusion Studio 21.2 build 3",
	Prefs = {{ Comp = {{ FrameFormat = {{ Width = {w}, Height = {h}, }}, }}, }},
	Tools = {{
{tools}	}},
}}
'''
    Path(path).write_text(comp, encoding="utf-8", newline="\n")


def long_path(p):
    """Fusion cannot open 8.3 short paths (C:/Users/DTAPC~1/...): a comp or file there loads empty."""
    return Path(os.path.realpath(p))


def render(comp_path, outputs, frame=0, extra=(), timeout=180):
    """Render one frame in a Fusion process of its own (never the artist's running one).

    Fusion 21 renders with -render but does not honour -quit, so this waits until every output file
    exists and has stopped growing, then ends the process it started (and only that one).
    """
    for o in outputs:  # an old file would be taken for this render's
        if Path(o).is_file():
            Path(o).unlink()
    cmd = [FUSION, str(long_path(comp_path)), "-render", "-start", str(frame), "-end", str(frame), *extra, "-quit"]
    # on a desktop of its own (Windows): Fusion Studio has no windowless mode and took the artist's focus
    if sys.platform == "win32":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from hidden_desktop import HiddenProcess
        proc = HiddenProcess(cmd)
    else:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    start, sizes = time.time(), None
    try:
        while time.time() - start < timeout:
            if all(Path(o).is_file() for o in outputs):
                now = [Path(o).stat().st_size for o in outputs]
                if now == sizes:
                    return
                sizes = now
            elif proc.poll() is not None:
                raise RuntimeError(f"Fusion exited ({proc.returncode}) without writing {outputs}")
            time.sleep(1)
        raise RuntimeError(f"Fusion did not write {outputs} within {timeout} s")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(30)


def metrics(result, truth, image, masks):
    rgb = result[..., :3]
    out = {
        "nan": int(np.count_nonzero(~np.isfinite(result))),
        "neg": int(np.count_nonzero(result[..., :4] < -1e-6)),
        "energy": float(np.nansum(rgb) / np.sum(image[..., :3])),
    }
    diff = np.abs(np.nan_to_num(result[..., :4]) - truth[..., :4])
    for name, m in masks.items():
        d = diff[m]
        out[name] = {"mae": float(d.mean()) if d.size else 0.0, "max_abs": float(d.max()) if d.size else 0.0}
    return out
