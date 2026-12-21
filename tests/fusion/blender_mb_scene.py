"""A 3D test scene for the MonoFX Motion Blur Fuse, rendered by Blender (Cycles) in a process of its own.

    blender -b --python tests/fusion/blender_mb_scene.py -- [objects | fan | particles] <out_dir> <frame> [<frame> ...]

"particles": a fountain of 400 small emissive sparks (fast, 25-75 px a frame) and 80 tumbling debris
chunks, thrown up from one point and falling back under gravity, flying in front of and behind a still post.
"particles_deep": 6 fountains in the air along the view, 3 to 24 m from a low camera (35 mm), 120 sparks
and 15 chunks each, a 360 degree shutter (a whole frame, centred): near sparks blur 80-190 px, far ones a
few px, and near streaks cross far ones.
"particles_dof": the same fountain through an 85 mm lens at f/0.8 focused on the post (sparks in front of it
and the emitter behind it out of focus); also rendered with Cycles' depth of field alone (dof.<frame>.exr)
and with depth of field and motion blur (dofmb.<frame>.exr).
"curl": about 20000 small spheres sliding on the ground in a curl-noise flow (divergence free, so they swirl and
never bunch up), 0.1-0.5 m a frame (about 10-45 px), dense enough to touch, a still post in front.
"fan": two four-blade fans whose axes are tilted 50 degrees from the view, 20 and 60 degrees a frame, a
still post in front of the fast one. Default "objects":

A camera looking down at an angle over a checker ground, a key area light, and:
  1 torus   glossy, striped, spinning 30 degrees a frame about a tilted axis (shading: the highlight
            stays with the light while the stripes turn)
  2 sphere  checkered, on a circle around the scene centre, so it comes towards the camera and goes
            away (perspective, depth along the path), turning on itself 15 degrees a frame
  3 cube    moving fast across the view behind a still column (occlusion)
  4 column  still, in front of the cube's path
Each frame is rendered twice: without motion blur with Depth, Vector and IndexOB passes (the Fuse's
inputs), and with Cycles' own 3D motion blur, 180 degree shutter centred on the frame (the truth).
Both are multilayer EXR: <out_dir>/nomb.<frame>.exr and <out_dir>/mb.<frame>.exr.
Motion is driven by simple driver expressions of `frame`, so Cycles evaluates it exactly at subframes.
"""
import math
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
SCENE = argv.pop(0) if argv[0] in ("objects", "fan", "particles", "particles_dof", "particles_deep", "curl") else "objects"
OUT, FRAMES = argv[0], [int(f) for f in argv[1:]]

bpy.ops.wm.read_homefile(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 540, 100
sc.render.fps = 24
sc.frame_start, sc.frame_end = 1, 48
sc.cycles.samples = 256
sc.cycles.use_denoising = True
sc.cycles.seed = 1
sc.view_settings.view_transform = "Standard"
ims = sc.render.image_settings
try:
    ims.media_type = "MULTI_LAYER_IMAGE"
except Exception:
    pass
ims.file_format = "OPEN_EXR_MULTILAYER"
ims.color_depth = "32"
ims.exr_codec = "ZIP"

prefs = bpy.context.preferences.addons["cycles"].preferences
for kind in ("OPTIX", "CUDA"):
    try:
        prefs.compute_device_type = kind
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == kind]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == kind
            sc.cycles.device = "GPU"
            break
    except Exception:
        continue
print("device", sc.cycles.device, prefs.compute_device_type)

world = bpy.data.worlds.new("world")
sc.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.35, 0.45, 0.6, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.4


def material(name, colour_a, colour_b, pattern, scale, roughness):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = roughness
    coord = nt.nodes.new("ShaderNodeTexCoord")
    if pattern == "checker":
        tex = nt.nodes.new("ShaderNodeTexChecker")
        tex.inputs["Scale"].default_value = scale
        tex.inputs["Color1"].default_value = colour_a
        tex.inputs["Color2"].default_value = colour_b
        nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    else:  # stripes along the object's x
        wave = nt.nodes.new("ShaderNodeTexWave")
        wave.inputs["Scale"].default_value = scale
        wave.inputs["Distortion"].default_value = 0
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.interpolation = "CONSTANT"
        ramp.color_ramp.elements[0].color = colour_a
        ramp.color_ramp.elements[1].position = 0.5
        ramp.color_ramp.elements[1].color = colour_b
        nt.links.new(coord.outputs["Object"], wave.inputs["Vector"])
        nt.links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def drive(obj, path, index, expr):
    fc = obj.driver_add(path, index)
    fc.driver.type = "SCRIPTED"
    fc.driver.expression = expr  # simple expression: no Python auto-run needed
    return fc


def add(obj, mat, index):
    obj.data.materials.append(mat)
    obj.pass_index = index
    for attr in ("motion_steps",):
        if hasattr(obj, "cycles") and hasattr(obj.cycles, attr):
            setattr(obj.cycles, attr, 7)
    return obj


# camera: looking down at the scene centre at an angle
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.lens = 35
cam.location = (6.5, -7.5, 4.6)
cam.rotation_euler = (Vector((0, 0, 0.6)) - cam.location).to_track_quat("-Z", "Y").to_euler()

light = bpy.data.objects.new("key", bpy.data.lights.new("key", "AREA"))
sc.collection.objects.link(light)
light.data.energy = 700
light.data.size = 2.5
light.location = (3.0, -5.0, 7.0)
light.rotation_euler = (Vector((0, 0, 0)) - light.location).to_track_quat("-Z", "Y").to_euler()

bpy.ops.mesh.primitive_plane_add(size=40)
add(bpy.context.active_object, material("ground", (0.08, 0.08, 0.08, 1), (0.35, 0.35, 0.35, 1), "checker", 1, 0.7), 5)



def blade_mesh(name, length, width, pitch_deg):
    """A flat blade along +x from the hub, pitched about its own length (a fan's twist)."""
    bpy.ops.mesh.primitive_cube_add(size=1)
    b = bpy.context.active_object
    b.name = name
    b.scale = (length, width, 0.03)
    b.location = (0.18 + length / 2, 0, 0)
    b.rotation_euler = (math.radians(pitch_deg), 0, 0)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return b


def fan(name, index, where, radius, deg_per_frame, tilt_deg, colours):
    """Four blades and a hub spinning about an axis tilted tilt_deg away from the camera's direction."""
    pos = Vector(where)
    pivot = bpy.data.objects.new(name + "_axis", None)
    sc.collection.objects.link(pivot)
    pivot.location = pos
    to_cam = (cam.location - pos).normalized()
    side_axis = to_cam.cross(Vector((0, 0, 1))).normalized()
    from mathutils import Matrix
    normal = Matrix.Rotation(math.radians(tilt_deg), 3, side_axis) @ to_cam
    pivot.rotation_euler = normal.to_track_quat("Z", "Y").to_euler()
    spin = bpy.data.objects.new(name + "_spin", None)
    sc.collection.objects.link(spin)
    spin.parent = pivot
    drive(spin, "rotation_euler", 2, f"frame * {math.radians(deg_per_frame):.7f}")
    mat = material(name, colours[0], colours[1], "stripes", 4, 0.3)
    for i in range(4):
        b = blade_mesh(f"{name}_blade{i}", radius - 0.18, 0.32, 18)
        b.rotation_euler = (0, 0, math.radians(90 * i))
        add(b, mat, index)
        b.parent = spin
    bpy.ops.mesh.primitive_cylinder_add(radius=0.2, depth=0.2)
    hub = add(bpy.context.active_object, material(name + "_hub", (0.2, 0.2, 0.22, 1), (0.8, 0.8, 0.8, 1), "checker", 6, 0.3), index)
    hub.parent = spin
    return pivot


def particles(emitters=((Vector((0.4, 1.4, 0.05)), 400, 80, 1, 2),), post=True):
    """Each particle is born at te from near its emitter with velocity v and falls under gravity g:
    p(t) = o + v (t - te) - g/2 (t - te)^2 z. Before te and after landing it is under the opaque ground
    (or, for an emitter in the air, below it). emitters: (position, sparks, chunks, spark index, chunk index)."""
    import random
    rnd = random.Random(7)
    glow = bpy.data.materials.new("spark")
    glow.use_nodes = True
    nt = glow.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.45, 0.1, 1)
    em.inputs["Strength"].default_value = 15
    nt.links.new(em.outputs["Emission"], nt.nodes["Material Output"].inputs["Surface"])
    bpy.ops.mesh.primitive_ico_sphere_add(radius=1, subdivisions=2)
    spark_mesh = bpy.context.active_object.data
    spark_mesh.materials.append(glow)
    bpy.data.objects.remove(bpy.context.active_object)
    bpy.ops.mesh.primitive_cube_add(size=1)
    chunk_mesh = bpy.context.active_object.data
    chunk_mesh.materials.append(material("debris", (0.25, 0.2, 0.15, 1), (0.7, 0.6, 0.45, 1), "checker", 3, 0.6))
    bpy.data.objects.remove(bpy.context.active_object)
    kinds = []
    for e, (emitter, sparks, chunks, si, ci) in enumerate(emitters):
        kinds += [("spark", emitter, spark_mesh, si, sparks, (0.25, 0.6), 0.03, (0.018, 0.03)),
                  ("chunk", emitter, chunk_mesh, ci, chunks, (0.07, 0.2), 0.012, (0.06, 0.16))]
    for name, emitter, mesh, index, count, speeds, g, sizes in kinds:
        for i in range(count):
            ob = bpy.data.objects.new(f"{name}{i:03d}", mesh)
            sc.collection.objects.link(ob)
            ob.pass_index = index
            s = rnd.uniform(*sizes)
            ob.scale = (s, s, s)
            te = rnd.uniform(-15, 30)
            a = rnd.uniform(0, 2 * math.pi)
            up = rnd.uniform(0.35, 0.9)
            d = Vector((math.cos(a) * math.sqrt(1 - up * up), math.sin(a) * math.sqrt(1 - up * up), up))
            v = d * rnd.uniform(*speeds)
            o = emitter + Vector((rnd.uniform(-0.1, 0.1), rnd.uniform(-0.1, 0.1), 0))
            dt = f"(frame - {te:.4f})"
            for k in range(3):
                expr = f"{o[k]:.5f} + {v[k]:.5f} * {dt}"
                if k == 2:
                    expr += f" - {g / 2:.5f} * {dt} * {dt}"
                drive(ob, "location", k, expr)
            if name == "chunk":
                for k in range(3):
                    drive(ob, "rotation_euler", k, f"{rnd.uniform(-0.7, 0.7):.4f} * frame + {rnd.uniform(0, 6):.3f}")
                if hasattr(ob, "cycles") and hasattr(ob.cycles, "motion_steps"):
                    ob.cycles.motion_steps = 7
    if not post:
        return
    emitter = emitters[0][0]
    post = emitter + (cam.location - emitter) * 0.3
    bpy.ops.mesh.primitive_cylinder_add(radius=0.2, depth=3.5, location=(post.x + 0.6, post.y, 1.75))
    add(bpy.context.active_object, material("post", (0.7, 0.7, 0.72, 1), (0.5, 0.5, 0.55, 1), "checker", 2, 0.5), 4)
    bpy.ops.object.shade_smooth()


def curl(count=48000, half=4.0, radius=(0.018, 0.035), first=-1, last=50):
    """Particles on the ground moved by a 2D curl-noise flow v = (d psi / dy, -d psi / dx), psi a sum of
    travelling sine waves, integrated in numpy (RK2, 8 steps a frame) from frame -15. One mesh holds every
    particle's centre; a shape key per frame `first`..`last` holds the centres at that frame, driven by
    max(0, 1 - |frame - k|), so between frames they move in straight lines and Cycles evaluates the motion
    exactly at subframes. Geometry Nodes put a small sphere on each centre and realise them (one mesh, the
    same topology every frame: Cycles' deformation blur and Vector pass)."""
    import numpy as np
    rng = np.random.default_rng(11)
    waves = []
    for _ in range(9):
        a = rng.uniform(0, 2 * np.pi)
        k = rng.uniform(0.35, 1.3)
        waves.append((k * np.cos(a), k * np.sin(a), rng.uniform(-0.08, 0.08), rng.uniform(0, 2 * np.pi),
                      rng.uniform(0.06, 0.14) / k))

    def vel(p, t):
        vx = np.zeros(len(p)); vy = np.zeros(len(p))
        for kx, ky, w, ph, amp in waves:
            c = amp * np.cos(kx * p[:, 0] + ky * p[:, 1] + w * t + ph)
            vx += c * ky
            vy -= c * kx
        return np.stack([vx, vy], -1)

    p = rng.uniform(-half * 2.0, half * 2.0, (count, 2))
    t, steps = -15.0, 8
    frames = {}
    while t < last + 1e-6:
        if t >= first - 1e-6 and abs(t - round(t)) < 1e-6:
            frames[int(round(t))] = p.copy()
        h = 1.0 / steps
        mid = p + 0.5 * h * vel(p, t)
        p = p + h * vel(mid, t + 0.5 * h)
        t += h
    keep = np.all(np.abs(frames[24]) < half * 1.4, axis=1)
    sizes = rng.uniform(*radius, count)[keep]
    hues = rng.uniform(0, 1, count)[keep]
    n = int(keep.sum())
    mesh = bpy.data.meshes.new("curl_points")
    z = lambda k: np.concatenate([frames[k][keep], sizes[:, None]], 1)
    mesh.vertices.add(n)
    mesh.vertices.foreach_set("co", z(first).ravel())
    for name, data in (("size", sizes), ("hue", hues)):
        at = mesh.attributes.new(name, "FLOAT", "POINT")
        at.data.foreach_set("value", data)
    ob = bpy.data.objects.new("curl", mesh)
    sc.collection.objects.link(ob)
    ob.pass_index = 1
    ob.shape_key_add(name="basis")
    for k in range(first, last + 1):
        key = ob.shape_key_add(name=f"f{k}", from_mix=False)
        key.data.foreach_set("co", (z(k) - z(first)).ravel() + z(first).ravel())
        key.slider_min, key.slider_max = 0, 1
        fc = key.driver_add("value")
        fc.driver.type = "SCRIPTED"
        fc.driver.expression = f"max(0, 1 - abs(frame - {k}))"
    # spheres on the points, realised
    gn = ob.modifiers.new("spheres", "NODES")
    tree = bpy.data.node_groups.new("curl_spheres", "GeometryNodeTree")
    gn.node_group = tree
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N = tree.nodes
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    m2p = N.new("GeometryNodeMeshToPoints")
    ico = N.new("GeometryNodeMeshIcoSphere")
    ico.inputs["Radius"].default_value = 1.0
    ico.inputs["Subdivisions"].default_value = 2
    inst = N.new("GeometryNodeInstanceOnPoints")
    size = N.new("GeometryNodeInputNamedAttribute"); size.data_type = "FLOAT"; size.inputs["Name"].default_value = "size"
    real = N.new("GeometryNodeRealizeInstances")
    smat = N.new("GeometryNodeSetMaterial")
    L = tree.links
    L.new(gi.outputs[0], m2p.inputs["Mesh"])
    L.new(m2p.outputs["Points"], inst.inputs["Points"])
    L.new(ico.outputs["Mesh"], inst.inputs["Instance"])
    L.new(size.outputs["Attribute"], inst.inputs["Scale"])
    L.new(inst.outputs["Instances"], real.inputs["Geometry"])
    L.new(real.outputs["Geometry"], smat.inputs["Geometry"])
    L.new(smat.outputs["Geometry"], go.inputs[0])
    mat = bpy.data.materials.new("curl")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.35
    hue = nt.nodes.new("ShaderNodeAttribute"); hue.attribute_name = "hue"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.95, 0.25, 0.05, 1)
    ramp.color_ramp.elements[1].color = (0.15, 0.55, 1.0, 1)
    mid = ramp.color_ramp.elements.new(0.5); mid.color = (1.0, 0.85, 0.2, 1)
    nt.links.new(hue.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 0.4
    smat.inputs["Material"].default_value = mat
    sp = np.hypot(*(frames[25][keep] - frames[24][keep]).T)
    print("curl particles", n, "speed m/frame p50 %.3f p99 %.3f" % (np.percentile(sp, 50), np.percentile(sp, 99)))


DOF = SCENE == "particles_dof"
SHUTTER = 1.0 if SCENE == "particles_deep" else 0.5
if SCENE == "particles_deep":
    cam.location = (6.5, -7.5, 2.2)
    target = Vector((-8.0, 10.0, 1.2))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    view = (target - cam.location).normalized()
    side = view.cross(Vector((0, 0, 1))).normalized()
    ems = []
    for k, (dist, lat) in enumerate(((3, -0.25), (5, 0.3), (8, -0.2), (12, 0.25), (17, -0.15), (24, 0.2))):
        pos = cam.location + view * dist + side * (lat * dist) - Vector((0, 0, 0.12 * dist))
        band = 1 if dist <= 5 else (2 if dist <= 12 else 3)  # sparks near / mid / far; chunks 6
        ems.append((pos, 120, 15, band, 6))
    particles(ems, post=False)
    bpy.data.objects["Plane"].scale = (5, 5, 1)  # ground to the horizon
elif SCENE in ("particles", "particles_dof"):
    particles()
    if DOF:
        cam.data.lens = 85
        cam.rotation_euler = (Vector((0.4, 1.4, 0.9)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        emitter = Vector((0.4, 1.4, 0.05))
        post = emitter + (cam.location - emitter) * 0.3
        post = Vector((post.x + 0.6, post.y, 1.2))
        view = (Vector((0.4, 1.4, 0.9)) - cam.location).normalized()
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = (post - cam.location).dot(view)  # planar, like the Depth pass
        cam.data.dof.aperture_fstop = 0.8
        cam.data.dof.aperture_blades = 0
        print("focus distance", cam.data.dof.focus_distance)
elif SCENE == "curl":
    curl()
    cam.location = (5.2, -6.0, 3.6)
    cam.rotation_euler = (Vector((0, 0, 0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.mesh.primitive_cylinder_add(radius=0.15, depth=2.5, location=(1.6, -2.4, 1.25))
    add(bpy.context.active_object, material("post", (0.7, 0.7, 0.72, 1), (0.5, 0.5, 0.55, 1), "checker", 2, 0.5), 4)
    bpy.ops.object.shade_smooth()
elif SCENE == "fan":
    # 1 a slow fan (20 degrees a frame), 2 a fast one (60 degrees a frame, its blades' paths clearly
    # curved), 4 a still post in front of the fast one's lower half
    fan("fan_slow", 1, (-2.2, 1.0, 1.7), 1.3, 20, 50, ((0.9, 0.3, 0.05, 1), (0.95, 0.85, 0.6, 1)))
    fan("fan_fast", 2, (2.0, 1.8, 1.9), 1.3, 60, 50, ((0.1, 0.4, 0.9, 1), (0.9, 0.95, 1.0, 1)))
    fast = Vector((2.0, 1.8, 1.9))
    post = fast + (cam.location - fast) * 0.25
    bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=3, location=(post.x + 0.3, post.y, 1.5))
    add(bpy.context.active_object, material("post", (0.7, 0.7, 0.72, 1), (0.5, 0.5, 0.55, 1), "checker", 2, 0.5), 4)
    bpy.ops.object.shade_smooth()
else:
    # 1 torus: spins about its own z, which is tilted 35 degrees by its parent
    pivot = bpy.data.objects.new("torus_axis", None)
    sc.collection.objects.link(pivot)
    pivot.location = (-2.6, 1.6, 1.5)
    pivot.rotation_euler = (math.radians(35), math.radians(-20), 0)
    bpy.ops.mesh.primitive_torus_add(major_radius=1.0, minor_radius=0.32, major_segments=96, minor_segments=32)
    torus = add(bpy.context.active_object, material("torus", (0.9, 0.25, 0.05, 1), (0.95, 0.8, 0.5, 1), "stripes", 3, 0.2), 1)
    bpy.ops.object.shade_smooth()
    torus.parent = pivot
    drive(torus, "rotation_euler", 2, "frame * 0.5235988")  # 30 degrees a frame

    # 2 sphere: on a circle of radius 3.2 about the centre (towards and away from the camera), turning
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.7, segments=64, ring_count=32)
    sphere = add(bpy.context.active_object, material("sphere", (0.1, 0.35, 0.9, 1), (0.9, 0.95, 1.0, 1), "checker", 4, 0.35), 2)
    bpy.ops.object.shade_smooth()
    drive(sphere, "location", 0, "3.2 * cos(frame * 0.1745)")  # 10 degrees a frame on the circle
    drive(sphere, "location", 1, "3.2 * sin(frame * 0.1745)")
    drive(sphere, "location", 2, "0.7")
    drive(sphere, "rotation_euler", 2, "frame * 0.2618")  # 15 degrees a frame on itself

    # 3 cube behind 4 a still column: the cube crosses the view at 0.5 m a frame, behind the column at frame 24
    view = (Vector((0, 0, 0.6)) - cam.location).normalized()
    side = view.cross(Vector((0, 0, 1))).normalized()
    centre = Vector((1.5, 2.5, 0.5))
    bpy.ops.mesh.primitive_cube_add(size=0.9)
    cube = add(bpy.context.active_object, material("cube", (0.2, 0.8, 0.25, 1), (0.9, 0.9, 0.2, 1), "checker", 3, 0.4), 3)
    for i, axis in enumerate("xyz"):
        drive(cube, "location", i, f"{centre[i]:.5f} + {0.5 * side[i]:.5f} * (frame - 24)")
    drive(cube, "rotation_euler", 2, "frame * 0.1")
    col_pos = centre + (cam.location - centre) * 0.3
    bpy.ops.mesh.primitive_cylinder_add(radius=0.3, depth=4, location=(col_pos.x, col_pos.y, 2.0))
    add(bpy.context.active_object, material("column", (0.7, 0.7, 0.72, 1), (0.5, 0.5, 0.55, 1), "checker", 2, 0.5), 4)
    bpy.ops.object.shade_smooth()


vl = sc.view_layers[0]
for f in FRAMES:
    sc.frame_set(f)
    sc.render.use_motion_blur = False
    cam.data.dof.use_dof = False
    vl.use_pass_z = vl.use_pass_vector = vl.use_pass_object_index = True
    sc.render.filepath = f"{OUT}/nomb.{f:04d}.exr"
    bpy.ops.render.render(write_still=True)
    sc.render.use_motion_blur = True
    sc.render.motion_blur_shutter = SHUTTER
    sc.render.motion_blur_position = "CENTER"
    vl.use_pass_vector = False  # Cycles has no Vector pass with motion blur
    variants = (("mb", False), ("dof", True), ("dofmb", True)) if DOF else (("mb", False),)
    for name, dof in variants:
        sc.render.use_motion_blur = name != "dof"
        cam.data.dof.use_dof = dof
        sc.render.filepath = f"{OUT}/{name}.{f:04d}.exr"
        bpy.ops.render.render(write_still=True)
    cam.data.dof.use_dof = False  # the passes' render (next frame) is a pinhole
    print("rendered frame", f)
