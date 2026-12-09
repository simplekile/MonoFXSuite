"""Split blender_mb_scene.py's multilayer EXRs into the 4-channel files the Fusion harness loads.

    hython tests/fusion/blender_mb_convert.py <dir> <frame> [<frame> ...]   (OpenImageIO ships with Houdini)

<dir>/f<frame>/: image (no blur), truth (Cycles' motion blur), vectors_blender (Blender's four channels),
truth_dof / truth_dofmb (particles_dof), vectors (one centred vector a frame, R G, for Generic XY and Fusion's VectorMotionBlur), depth, index.
"""
import sys, os, json
import numpy as np
import OpenImageIO as oiio
D, frames = sys.argv[1], [int(f) for f in sys.argv[2:]]
def read(path):
    i = oiio.ImageInput.open(path); out = {}; sub = 0
    while i.seek_subimage(sub, 0):
        s = i.spec(); px = i.read_image(sub, 0, 0, s.nchannels, "float")
        for k, n in enumerate(s.channelnames):
            out[n] = px[..., k]
        sub += 1
    i.close(); return out
def find(ch, suffix):
    m = [n for n in ch if n.endswith(suffix)]
    assert len(m) == 1, (suffix, m, sorted(ch)[:40]); return ch[m[0]]
def write(name, a):
    o = oiio.ImageOutput.create(name); spec = oiio.ImageSpec(a.shape[1], a.shape[0], a.shape[2], "float")
    spec.attribute("compression", "zips"); o.open(name, spec); o.write_image(a.astype(np.float32)); o.close()
for f in frames:
    a, b = read(f"{D}/nomb.{f:04d}.exr"), read(f"{D}/mb.{f:04d}.exr")
    if f == frames[0]:
        print(sorted(a))
    out = f"{D}/f{f}"; os.makedirs(out, exist_ok=True)
    rgba = lambda ch: np.stack([find(ch, "Combined." + c) for c in "RGBA"], -1)
    img, truth = rgba(a), rgba(b)
    vx, vy, vz, vw = (find(a, "Vector." + c) for c in "XYZW")
    blender = np.stack([vx, vy, vz, vw], -1)
    centred = np.stack([(-vz - vx) / 2, (-vw - vy) / 2, np.zeros_like(vx), np.ones_like(vx)], -1)
    z = find(a, "Depth.Z"); idx = find(a, "Object Index.X")
    dep = np.stack([z, z, z, np.ones_like(z)], -1)
    ind = np.stack([idx, idx, idx, np.ones_like(idx)], -1)
    for n, arr in (("image", img), ("truth", truth), ("vectors", centred), ("vectors_blender", blender),
                   ("depth", dep), ("index", ind)):
        write(f"{out}/{n}.0000.exr", arr)
    for extra in ("dof", "dofmb"):  # particles_dof: Cycles' depth of field alone and with motion blur
        if os.path.isfile(f"{D}/{extra}.{f:04d}.exr"):
            write(f"{out}/truth_{extra}.0000.exr", rgba(read(f"{D}/{extra}.{f:04d}.exr")))
    sp = np.hypot(centred[..., 0], centred[..., 1])
    print(f, "max centred vector px", float(sp.max()), {int(k): float(sp[idx == k].max()) for k in np.unique(idx)})
