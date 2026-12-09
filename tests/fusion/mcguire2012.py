"""McGuire et al. 2012, "A Reconstruction Filter for Plausible Motion Blur", as published (CPU, numpy): the baseline
row of the MonoFX Motion Blur paper (docs/papers/).

TileMax over k x k tiles, NeighborMax over 3 x 3 tiles, then per pixel S samples along the neighbour max at
t = mix(-1, 1, (i + j + 1) / (S + 1)), j a per-pixel jitter in [-0.5, 0.5], weights from the soft depth compare
and the cone / cylinder functions. V is the half motion over the shutter in pixels, clamped to [0.5, k].
SOFT_Z is relative to depth (the paper's is an absolute distance in its scene units).

    reconstruct(image, vel, depth, k=20, samples=32, soft_z=0.02, seed=0) -> image
image: H x W x C, vel: H x W x 2 (the half-shutter motion in pixels, x right, y down), depth: H x W.
"""
import numpy as np


def _clamp_v(v, k):
    m = np.hypot(v[..., 0], v[..., 1])
    s = np.clip(m, 0.5, k) / np.maximum(m, 1e-6)
    out = v * s[..., None]
    out[m < 1e-6] = 0.0
    return out


def _tile_max(v, k):
    h, w = v.shape[:2]
    th, tw = -(-h // k), -(-w // k)
    pad = np.zeros((th * k, tw * k, 2), v.dtype)
    pad[:h, :w] = v
    t = pad.reshape(th, k, tw, k, 2).transpose(0, 2, 1, 3, 4).reshape(th, tw, k * k, 2)
    m = np.hypot(t[..., 0], t[..., 1])
    i = m.argmax(-1)
    return np.take_along_axis(t, i[..., None, None], 2)[:, :, 0]


def _neighbor_max(tiles):
    th, tw = tiles.shape[:2]
    best = tiles.copy()
    bm = np.hypot(best[..., 0], best[..., 1])
    pad = np.pad(tiles, ((1, 1), (1, 1), (0, 0)))
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            c = pad[1 + dy:1 + dy + th, 1 + dx:1 + dx + tw]
            m = np.hypot(c[..., 0], c[..., 1])
            take = m > bm
            best[take] = c[take]
            bm = np.where(take, m, bm)
    return best


def _cone(dist, vlen):
    return np.clip(1.0 - dist / np.maximum(vlen, 1e-6), 0.0, 1.0)


def _cylinder(dist, vlen):
    lo, hi = 0.95 * vlen, 1.05 * vlen
    x = np.clip((dist - lo) / np.maximum(hi - lo, 1e-6), 0.0, 1.0)
    return 1.0 - x * x * (3.0 - 2.0 * x)


def _soft_depth(za, zb, soft):
    return np.clip(1.0 - (za - zb) / soft, 0.0, 1.0)


def reconstruct(image, vel, depth, k=20, samples=32, soft_z=0.02, seed=0):
    h, w = depth.shape
    depth = np.where(np.isfinite(depth) & (depth > 0) & (depth < 1e5), depth, 1e5).astype(np.float32)
    v = _clamp_v(vel.astype(np.float32), k)
    vn = _neighbor_max(_tile_max(v, k))
    ty, tx = np.minimum(np.arange(h) // k, vn.shape[0] - 1), np.minimum(np.arange(w) // k, vn.shape[1] - 1)
    vN = vn[ty][:, tx]
    lenN = np.hypot(vN[..., 0], vN[..., 1])
    lenX = np.maximum(np.hypot(v[..., 0], v[..., 1]), 0.5)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rng = np.random.default_rng(seed)
    j = rng.uniform(-0.5, 0.5, (h, w)).astype(np.float32)
    wsum = 1.0 / lenX
    csum = image * wsum[..., None]
    soft = soft_z * depth
    for i in range(samples):
        if i == (samples - 1) // 2:
            continue
        t = -1.0 + 2.0 * (i + j + 1.0) / (samples + 1.0)
        sx = np.clip(np.floor(xx + vN[..., 0] * t + 0.5), 0, w - 1).astype(int)
        sy = np.clip(np.floor(yy + vN[..., 1] * t + 0.5), 0, h - 1).astype(int)
        zY, lenY, cY = depth[sy, sx], np.maximum(np.hypot(v[sy, sx, 0], v[sy, sx, 1]), 0.5), image[sy, sx]
        dist = np.hypot(sx - xx, sy - yy)
        # f: Y in front of X, b: X in front of Y (the paper's Z grows towards the camera; here depth is a distance)
        f = _soft_depth(zY, depth, soft)
        b = _soft_depth(depth, zY, soft)
        a = f * _cone(dist, lenY) + b * _cone(dist, lenX) + _cylinder(dist, lenY) * _cylinder(dist, lenX) * 2.0
        a = np.where((sx == xx) & (sy == yy), 0.0, a)
        wsum = wsum + a
        csum = csum + cY * a[..., None]
    out = csum / wsum[..., None]
    still = lenN <= 0.5 + 1e-3
    out[still] = image[still]
    return out
