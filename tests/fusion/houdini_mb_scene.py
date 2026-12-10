"""A Karma test scene for the MonoFX Motion Blur Fuse: curling particles round a pig head (the classic
Houdini setup: an SDF of the mesh, a curl-noise velocity volume that slides along it, POP Advect by Volumes).

    hython tests/fusion/houdini_mb_scene.py <out_dir> <frame> [<frame> ...]

The POP sim runs in Houdini (all particles born on the first frame, none die, so every frame has the same
points). Its positions at whole frames go into a USD layer as time samples, with samples at f +- 0.25 of
each rendered frame made by straight lines between whole frames: the motion between frames is a straight
line, as in blender_mb_scene.py, and Karma's blur over a -0.25 / 0.25 shutter (3 geometry samples) reads
exactly that. Each frame is rendered twice with husk (Karma, legacy EXR, one part):
  sharp.<f>.exr  no motion blur: beauty, hitPz (depth), idx (1 particles, 4 pig head)
  mb.<f>.exr     Karma's 3D motion blur (the truth) and its motionvectors (the motion over the shutter)
and split into <out_dir>/f<f>/ as the Fusion harness reads them: image, truth, vectors (one centred vector a
frame: Karma's x 2), vectors_karma (as rendered, for Vector Type Karma with Render Shutter 0.5), depth, index.
"""
import os
import sys

import numpy as np
import hou
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt

OUT = os.path.abspath(sys.argv[1])
FRAMES = [int(f) for f in sys.argv[2:]]
LAST = max(FRAMES) + 1
COUNT = int(os.environ.get("MB_KARMA_COUNT", 30000))
SAMPLES = int(os.environ.get("MB_KARMA_SAMPLES", 256))
RES = (960, 540)
SHUTTER = (-0.25, 0.25)
MV_SHUTTER = (-0.005, 0.005)  # the vectors-only pass: nothing streaks, so no pixel mixes a vector with the background
os.makedirs(OUT, exist_ok=True)
hou.hipFile.clear(suppress_save_prompt=True)


def build_sim():
    geo = hou.node("/obj").createNode("geo", "curl_particles")
    pig = geo.createNode("testgeometry_pighead", "pig")
    # the skin the particles start on: the head pushed out a little
    skin = geo.createNode("peak", "skin")
    skin.setFirstInput(pig)
    skin.parm("dist").set(0.04)
    sdf = geo.createNode("vdbfrompolygons", "sdf")
    sdf.setFirstInput(pig)
    sdf.parm("voxelsize").set(0.03)
    sdf.parm("exteriorbandvoxels").set(60)
    sdf.parm("interiorbandvoxels").set(20)
    vol = geo.createNode("volume", "vel")
    vol.parm("name").set("vel")
    vol.parm("rank").set("vector")
    for a, v in zip("xyz", (5.0, 4.5, 5.0)):
        vol.parm("size" + a).set(v)
    vol.parmTuple("t").set((0.0, -0.38, 0.18))
    vol.parm("samplediv").set(90)
    # curl noise that slides along the skin near it (the SDF's gradient taken out) and pushes out of the head
    wr = geo.createNode("volumewrangle", "curl")
    wr.setInput(0, vol)
    wr.setInput(1, sdf)
    wr.parm("snippet").set("""
float d = volumesample(1, 0, @P);
vector g = normalize(volumegradient(1, 0, @P));
vector c = curlnoise(@P * 0.9 + {0.3, 1.7, 2.9});
float near = 1 - smooth(0.0, 0.5, abs(d));
c -= near * dot(c, g) * g;
c += g * 0.6 * (1 - smooth(-0.05, 0.3, d));
v@vel = c * 7.0;
""")
    velnull = geo.createNode("null", "VEL")
    velnull.setFirstInput(wr)
    dop = geo.createNode("dopnet", "pop")
    dop.parm("startframe").set(1)
    dop.parm("substep").set(4)
    obj = dop.createNode("popobject")
    src = dop.createNode("popsource")
    src.parm("emittype").set("surface")
    src.parm("usecontextgeo").set("none")
    src.parm("soppath").set(skin.path())
    src.parm("impulseactiveate").setExpression("$SF == 1")
    src.parm("impulserate").set(COUNT)
    src.parm("constantactivate").set(0)
    src.parm("life").set(10000)
    src.parm("seed").set(7)
    adv = dop.createNode("popadvectbyvolumes")
    adv.setFirstInput(src)
    adv.parm("velsource").set("sop")
    adv.parm("soppath").set(velnull.path())
    adv.parm("fieldname").set("vel")
    adv.parm("advecttype").set("vel")
    adv.parm("advectmethod").set("rk4")
    solver = dop.createNode("popsolver::2.0")
    solver.setInput(0, obj)
    solver.setInput(2, adv)
    out = dop.createNode("output")
    out.setFirstInput(solver)
    out.setDisplayFlag(True)
    imp = geo.createNode("dopimport", "particles")
    imp.parm("doppath").set(dop.path())
    imp.parm("importstyle").set("fetch")
    return pig, imp


def mesh_arrays(geo):
    pts = np.array(geo.pointFloatAttribValues("P"), np.float32).reshape(-1, 3)
    counts, idx = [], []
    for pr in geo.prims():
        vs = [v.point().number() for v in pr.vertices()]
        counts.append(len(vs))
        idx.extend(vs)
    return pts, counts, idx


def preview_material(stage, path, diffuse, rough, emissive=0.0, from_primvar=False):
    mat = UsdShade.Material.Define(stage, path)
    sh = UsdShade.Shader.Define(stage, path + "/surface")
    sh.CreateIdAttr("UsdPreviewSurface")
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(rough)
    if from_primvar:
        rd = UsdShade.Shader.Define(stage, path + "/colour")
        rd.CreateIdAttr("UsdPrimvarReader_float3")
        rd.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("displayColor")
        out = rd.CreateOutput("result", Sdf.ValueTypeNames.Float3)
        sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(out)
        if emissive:
            sc = UsdShade.Shader.Define(stage, path + "/glow")
            sc.CreateIdAttr("UsdPrimvarReader_float3")
            sc.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("glow")
            sh.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(
                sc.CreateOutput("result", Sdf.ValueTypeNames.Float3))
    else:
        sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*diffuse))
    mat.CreateSurfaceOutput().ConnectToSource(sh.CreateOutput("surface", Sdf.ValueTypeNames.Token))
    return mat


def write_scene(pig, imp, path):
    frames = {}
    ids = None
    for f in range(1, LAST + 1):
        hou.setFrame(f)
        g = imp.geometry()
        pid = np.array(g.pointIntAttribValues("id"))
        order = np.argsort(pid)
        if ids is None:
            ids = pid[order]
        assert np.array_equal(pid[order], ids), f"frame {f}: the particles changed"
        frames[f] = np.array(g.pointFloatAttribValues("P"), np.float32).reshape(-1, 3)[order]
    n = len(ids)
    speed = np.linalg.norm(frames[FRAMES[0] + 1] - frames[FRAMES[0]], axis=1)
    print(f"particles {n}, speed m/frame p50 {np.percentile(speed, 50):.3f} p99 {np.percentile(speed, 99):.3f}")

    stage = Usd.Stage.CreateNew(path)
    stage.SetStartTimeCode(1)
    stage.SetEndTimeCode(LAST)
    stage.SetTimeCodesPerSecond(24)
    stage.SetFramesPerSecond(24)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())

    hou.setFrame(1)
    pts, counts, idx = mesh_arrays(pig.geometry())
    head = UsdGeom.Mesh.Define(stage, "/World/pig")
    head.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(pts))
    head.CreateFaceVertexCountsAttr(counts)
    head.CreateFaceVertexIndicesAttr(idx)
    head.CreateSubdivisionSchemeAttr("catmullClark")
    head.CreateOrientationAttr("rightHanded")
    pv = UsdGeom.PrimvarsAPI(head)
    pv.CreatePrimvar("idx", Sdf.ValueTypeNames.Float, UsdGeom.Tokens.constant).Set(4.0)
    UsdShade.MaterialBindingAPI.Apply(head.GetPrim()).Bind(
        preview_material(stage, "/World/mat/pig", (0.18, 0.17, 0.2), 0.45))

    parts = UsdGeom.Points.Define(stage, "/World/particles")
    rng = np.random.default_rng(3)
    widths = rng.uniform(0.018, 0.04, n).astype(np.float32)
    parts.CreateWidthsAttr(Vt.FloatArray.FromNumpy(widths))
    parts.SetWidthsInterpolation(UsdGeom.Tokens.vertex)
    pa = parts.CreatePointsAttr()
    times = set(range(1, LAST + 1))
    for f in FRAMES:
        times |= {f + SHUTTER[0], f + SHUTTER[1], f + MV_SHUTTER[0], f + MV_SHUTTER[1]}
    for t in sorted(times):
        a = int(np.floor(t))
        b = min(a + 1, LAST)
        w = t - a
        p = frames[a] * (1 - w) + frames[b] * w
        pa.Set(Vt.Vec3fArray.FromNumpy(p.astype(np.float32)), Usd.TimeCode(t))
    # blue to pink by where each particle started (the tutorial's look), a glow of the same colour
    h = (frames[1][:, 1] - frames[1][:, 1].min()) / np.ptp(frames[1][:, 1])
    col = np.stack([0.15 + 0.85 * h, 0.25 + 0.15 * h, 1.0 - 0.45 * h], -1).astype(np.float32)
    ppv = UsdGeom.PrimvarsAPI(parts)
    ppv.CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set(
        Vt.Vec3fArray.FromNumpy(col))
    ppv.CreatePrimvar("glow", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex).Set(
        Vt.Vec3fArray.FromNumpy((col * 0.6).astype(np.float32)))
    ppv.CreatePrimvar("idx", Sdf.ValueTypeNames.Float, UsdGeom.Tokens.constant).Set(1.0)
    UsdShade.MaterialBindingAPI.Apply(parts.GetPrim()).Bind(
        preview_material(stage, "/World/mat/particles", None, 0.3, emissive=0.6, from_primvar=True))

    cam = UsdGeom.Camera.Define(stage, "/World/cam")
    target = Gf.Vec3d(0.0, -0.38, 0.18)
    eye = target + Gf.Vec3d(0.45, 0.22, 1.0).GetNormalized() * 5.0
    m = Gf.Matrix4d().SetLookAt(eye, target, Gf.Vec3d(0, 1, 0)).GetInverse()
    UsdGeom.Xformable(cam).AddTransformOp().Set(m)
    cam.CreateFocalLengthAttr(35.0)
    cam.CreateHorizontalApertureAttr(36.0)
    cam.CreateVerticalApertureAttr(36.0 * RES[1] / RES[0])
    cam.CreateClippingRangeAttr(Gf.Vec2f(0.1, 1000))
    cam.CreateShutterOpenAttr(SHUTTER[0])
    cam.CreateShutterCloseAttr(SHUTTER[1])
    mvcam = UsdGeom.Camera.Define(stage, "/World/cam_mv")
    for a in cam.GetPrim().GetAuthoredAttributes():
        if not a.GetName().startswith("shutter"):
            mvcam.GetPrim().CreateAttribute(a.GetName(), a.GetTypeName()).Set(a.Get())
    mvcam.GetPrim().GetAttribute("xformOpOrder").Set(cam.GetPrim().GetAttribute("xformOpOrder").Get())
    mvcam.CreateShutterOpenAttr(MV_SHUTTER[0])
    mvcam.CreateShutterCloseAttr(MV_SHUTTER[1])

    from pxr import UsdLux
    key = UsdLux.DistantLight.Define(stage, "/World/key")
    key.CreateIntensityAttr(4.0)
    key.CreateAngleAttr(2.0)
    UsdGeom.Xformable(key).AddRotateXYZOp().Set(Gf.Vec3f(-40, 35, 0))
    dome = UsdLux.DomeLight.Define(stage, "/World/dome")
    dome.CreateIntensityAttr(0.12)
    stage.GetRootLayer().Save()
    return n


def render(scene, frames):
    st = hou.node("/stage")
    sub = st.createNode("sublayer", "scene")
    sub.parm("filepath1").set(scene)
    passes = {}
    prev = sub
    for name, blur in (("sharp", 0), ("mb", 1), ("mv", 1)):
        k = st.createNode("karmarendersettings", "settings_" + name)
        k.setFirstInput(prev)
        prev = k
        k.parm("primpath").set("/Render/" + name)
        k.parm("camera").set("/World/cam_mv" if name == "mv" else "/World/cam")
        k.parm("resolutionx").set(RES[0])  # height follows the camera aperture (16:9)
        k.parm("engine").set("xpu")
        k.parm("pathtracedsamples").set(16 if name == "mv" else SAMPLES)
        k.parm("samplesperpixel").set(4 if name == "mv" else SAMPLES)
        k.parm("enablemblur").set(blur)
        k.parm("geosamples").set(3)
        k.parm("xformsamples").set(3)
        if name == "sharp":
            k.parm("hitPz").set(1)
            k.parm("extrarendervars").set(1)
            k.parm("name1").set("idx")
            k.parm("format1").set("float")
            k.parm("sourceName1").set("idx")
            k.parm("sourceType1").set("primvar")
        else:
            k.parm("motionvectors").set(1)
        k.parm("picture").set(f"{OUT}/{name}.$F4.exr")
        rop = st.createNode("usdrender_rop", "render_" + name)
        rop.setFirstInput(k)
        rop.parm("rendersettings").set("/Render/" + name)
        rop.parm("outputimage").set(f"{OUT}/{name}.$F4.exr")
        rop.parm("husk_legacyexr").set(1)
        rop.parm("husk_mplay").set(0)
        rop.parm("trange").set(1)
        passes[name] = (k, rop)
    for name, (_, rop) in passes.items():
        for f in frames:
            if os.path.isfile(f"{OUT}/{name}.{f:04d}.exr"):
                continue
            rop.render(frame_range=(f, f), verbose=False)
            print(name, f, "done")


def split(frames):
    import OpenImageIO as oiio

    def read(p):
        i = oiio.ImageInput.open(p)
        s = i.spec()
        px = i.read_image(0, 0, 0, s.nchannels, "float")
        i.close()
        return {n: px[..., k] for k, n in enumerate(s.channelnames)}

    def pick(ch, *names):
        for n in names:
            if n in ch:
                return ch[n]
        raise KeyError(f"none of {names} in {sorted(ch)}")

    def write(p, a):
        o = oiio.ImageOutput.create(p)
        spec = oiio.ImageSpec(a.shape[1], a.shape[0], a.shape[2], "float")
        spec.attribute("compression", "zips")
        o.open(p, spec)
        o.write_image(a.astype(np.float32))
        o.close()

    for f in frames:
        a, b = read(f"{OUT}/sharp.{f:04d}.exr"), read(f"{OUT}/mb.{f:04d}.exr")
        c = read(f"{OUT}/mv.{f:04d}.exr")
        if f == frames[0]:
            print("sharp", sorted(a), "mb", sorted(b))
        rgba = lambda ch: np.stack([pick(ch, c, "C." + c) for c in "RGBA"], -1)
        img, truth = rgba(a), rgba(b)
        # vectors_karma: as an artist gets them, from the blurred pass (Karma writes none without blur);
        # vectors: from the short-shutter pass, per frame
        mx, my = pick(b, "motionvectors.x", "motionvectors.r"), pick(b, "motionvectors.y", "motionvectors.g")
        mvs = MV_SHUTTER[1] - MV_SHUTTER[0]
        cx, cy = pick(c, "motionvectors.x") / mvs, pick(c, "motionvectors.y") / mvs
        one = np.ones_like(mx)
        z = pick(a, "depth", "hitPz", "hitPz.r", "Z")
        idx = pick(a, "idx", "idx.r", "idx.x")
        out = f"{OUT}/f{f}"
        os.makedirs(out, exist_ok=True)
        shutter = SHUTTER[1] - SHUTTER[0]
        for name, arr in (("image", img), ("truth", truth),
                          ("vectors", np.stack([cx, cy, 0 * mx, one], -1)),
                          ("vectors_karma", np.stack([mx, my, 0 * mx, one], -1)),
                          ("depth", np.stack([z, z, z, one], -1)),
                          ("index", np.stack([idx, idx, idx, one], -1))):
            write(f"{out}/{name}.0000.exr", arr)
        sp = np.hypot(cx, cy)
        moving = sp[np.rint(idx) == 1]
        print(f"frame {f}: particles px/frame p50 {np.percentile(moving, 50):.1f} p99 {np.percentile(moving, 99):.1f}")


if __name__ == "__main__":
    scene = f"{OUT}/scene.usdc"
    if not os.path.isfile(scene) or os.environ.get("MB_KARMA_RESIM"):
        pig, imp = build_sim()
        write_scene(pig, imp, scene)
        hou.hipFile.save(f"{OUT}/scene_build.hip")
    todo = [f for f in FRAMES if not all(os.path.isfile(f"{OUT}/{n}.{f:04d}.exr") for n in ("sharp", "mb", "mv"))]
    if todo:
        render(scene, todo)
    split(FRAMES)
