"""Loop Open (docs/plans/loop_open_v0_1.md). Needs Blender; not collected by pytest.

blender -b --factory-startup --python-exit-code 1 --python tests/blender/accept_loop_open.py -- <out_dir>
"""

from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

SUITE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SUITE / "tools/fx/monofx_pipeline_blender"))

import monofx_pipeline_blender  # noqa: E402
from monofx_pipeline_blender import loop_open_logic as lo  # noqa: E402
from monofx_pipeline_blender import loop_open, loop_open_nodes  # noqa: E402

assert Path(monofx_pipeline_blender.__file__).resolve().is_relative_to(SUITE)

OUT = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else None
FAILED: list[str] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    shown = "" if isinstance(detail, str) and not detail else f": {detail}"
    print(("PASS " if ok else "FAIL ") + name + shown)
    if not ok:
        FAILED.append(name)


def fresh() -> None:
    bpy.ops.wm.read_homefile(use_empty=True)


def sphere(name: str = "Head", segments: int = 64, rings: int = 32) -> bpy.types.Object:
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings, radius=1.0)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    return ob


def base_positions(ob) -> np.ndarray:
    co = np.zeros(len(ob.data.vertices) * 3)
    ob.data.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def evaluated_positions(ob) -> np.ndarray:
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    co = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    ev.to_mesh_clear()
    return co.reshape(-1, 3)


def ring_near_top(ob, ring: int = 4) -> list[int]:
    """Vertices of the latitude ring ``ring`` steps below the top pole (an eye-sized loop)."""
    pos = base_positions(ob)
    zs = sorted({round(z, 5) for z in pos[:, 2]}, reverse=True)
    z = zs[ring]
    return [i for i, p in enumerate(pos) if abs(p[2] - z) < 1e-4]


def ring_edges(ob, verts: list[int]) -> list[tuple[int, int]]:
    vs = set(verts)
    return [tuple(e.vertices) for e in ob.data.edges if e.vertices[0] in vs and e.vertices[1] in vs]


def bezier(name: str, pts: np.ndarray, closed: bool, parent) -> bpy.types.Object:
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(pts) - 1)
    for bp, p in zip(sp.bezier_points, pts):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    sp.use_cyclic_u = closed
    sp.resolution_u = loop_open_nodes.CURVE_RESOLUTION
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    return ob


def hand_rig(ob, verts, radius):
    """A rig made by hand (no operators): attribute, two curves, modifier."""
    pos = base_positions(ob)
    order, closed = lo.order_loop(verts, ring_edges(ob, verts))
    fr = lo.loop_frame(order, pos, closed, None)
    ts = lo.control_ts(closed, 3)
    lp = pos[fr.order]
    pts = np.array([lp[int(np.argmin(np.abs(fr.t - tv)))] for tv in ts])
    live = bezier("live", pts, closed, ob)
    rest = bezier("rest", pts, closed, ob)
    attr = ob.data.attributes.new("mfx_lo_hand_t", "FLOAT", "POINT")
    vals = np.full(len(pos), -1.0)
    rest_pts = loop_open._evaluated_points(bpy.context, rest)
    vals[fr.order] = lo.polyline_params(pos[fr.order], rest_pts, closed)
    attr.data.foreach_set("value", vals)
    ng = loop_open_nodes.ensure_node_group()
    mod = ob.modifiers.new("MonoFX Loop Open hand", "NODES")
    mod.node_group = ng
    for name, value in (
        ("Curve", live), ("Rest Curve", rest), ("T Attribute", "mfx_lo_hand_t"), ("Radius", radius)
    ):
        loop_open_nodes.set_input(mod, name, value)
    return live, fr


def geodesic(ob, sources: list[int]) -> np.ndarray:
    import heapq

    pos = base_positions(ob)
    adj: dict[int, list[tuple[int, float]]] = {}
    for e in ob.data.edges:
        a, b = e.vertices
        w = float(np.linalg.norm(pos[a] - pos[b]))
        adj.setdefault(a, []).append((b, w))
        adj.setdefault(b, []).append((a, w))
    dist = np.full(len(pos), np.inf)
    heap = [(0.0, s) for s in sources]
    for s in sources:
        dist[s] = 0.0
    while heap:
        d, v = heapq.heappop(heap)
        if d > dist[v]:
            continue
        for n, w in adj.get(v, []):
            if d + w < dist[n]:
                dist[n] = d + w
                heapq.heappush(heap, (d + w, n))
    return dist


def test_node_group() -> None:
    fresh()
    ob = sphere()
    verts = ring_near_top(ob)
    radius = 0.3
    live, fr = hand_rig(ob, verts, radius)
    base = base_positions(ob)
    ev = evaluated_positions(ob)
    check("rest unchanged", np.abs(ev - base).max() < 1e-5, np.abs(ev - base).max())

    bp = live.data.splines[0].bezier_points[2]
    for attr in ("co", "handle_left", "handle_right"):
        setattr(bp, attr, getattr(bp, attr) + Vector((0.0, 0.0, 0.1)))
    ev = evaluated_positions(ob)
    moved = np.linalg.norm(ev - base, axis=1)
    loop_max = moved[fr.order].max()
    check("moves within radius: loop vertex", 0.08 < loop_max < 0.1001, loop_max)
    far = geodesic(ob, fr.order) > radius + 1e-4
    check("moves within radius: nothing past radius", moved[far].max() < 1e-6, moved[far].max())


def test_speed() -> None:
    fresh()
    ob = sphere("Dense", 512, 400)
    verts = ring_near_top(ob, 40)
    live, _fr = hand_rig(ob, verts, 0.3)
    bp = live.data.splines[0].bezier_points[2]
    bp.co = bp.co + Vector((0.0, 0.0, 0.05))
    evaluated_positions(ob)
    t0 = time.perf_counter()
    for _ in range(3):
        live.location.z += 1e-4
        evaluated_positions(ob)
    dt = (time.perf_counter() - t0) / 3
    print(f"INFO speed: {len(ob.data.vertices)} vertices, {dt:.3f} s per evaluation")


def ring_from_bottom(ob, ring: int = 4) -> list[int]:
    pos = base_positions(ob)
    zs = sorted({round(z, 5) for z in pos[:, 2]})
    return [i for i, p in enumerate(pos) if abs(p[2] - zs[ring]) < 1e-4]


def select_only(ob, verts) -> None:
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    vs = set(verts)
    me = ob.data
    for v in me.vertices:
        v.select = v.index in vs
    for e in me.edges:
        e.select = e.vertices[0] in vs and e.vertices[1] in vs
    for f in me.polygons:
        f.select = False
    for o in bpy.context.selected_objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")


def build(ob, verts, name: str = "", k: int = 3) -> set[str]:
    select_only(ob, verts)
    return bpy.ops.mesh.monofx_loop_open_build(rig_name=name, controls_per_side=k)


def key_co(key) -> np.ndarray:
    co = np.zeros(len(key.data) * 3)
    key.data.foreach_get("co", co)
    return co.reshape(-1, 3)


def rig_objects(rig: str) -> list:
    return [o for o in bpy.data.objects if o.name.startswith(f"LoopRig_{rig}_")]


def test_operators() -> None:
    fresh()
    ob = sphere()
    ob.rotation_euler = (math.radians(30), 0.0, 0.0)
    ob.scale = (2.0, 2.0, 2.0)
    ob.modifiers.new("Subd", "SUBSURF")
    base = base_positions(ob)
    ring = ring_near_top(ob, 4)
    res = build(ob, ring)
    rigs = loop_open.find_rigs(ob)
    check("build closed: finished", res == {"FINISHED"} and rigs == ["Loop_C"], (res, rigs))
    objs = rig_objects("Loop_C")
    ctrls = [o for o in objs if "_ctrl_" in o.name]
    pivots = [o for o in objs if o.name.endswith("_pivot")]
    check("build closed: 8 controls + pivot", len(ctrls) == 8 and len(pivots) == 1, len(ctrls))
    check("build closed: modifier on top", ob.modifiers[0].name == "MonoFX Loop Open Loop_C",
          [m.name for m in ob.modifiers])
    ob.modifiers["Subd"].show_viewport = False
    ev = evaluated_positions(ob)
    check("build closed: rest unchanged", np.abs(ev - base).max() < 1e-5, np.abs(ev - base).max())

    pivot = np.array(tuple(pivots[0].location))
    check("build closed: pivot from sphere fit", np.linalg.norm(pivot) < 0.05, pivot)
    bpy.ops.object.monofx_loop_open_close(rig="Loop_C")
    ev = evaluated_positions(ob)
    moved = np.linalg.norm(ev - base, axis=1)
    rest_r = np.linalg.norm(base[ring] - pivot, axis=1)
    now_r = np.linalg.norm(ev[ring] - pivot, axis=1)
    check("close moves the loop", moved[ring].max() > 0.05, moved[ring].max())
    check("close keeps on sphere", np.abs(now_r - rest_r).max() < 1e-4, np.abs(now_r - rest_r).max())

    basis = ob.shape_key_add(name="Basis", from_mix=False)
    other = ob.shape_key_add(name="Other", from_mix=False)
    oc = key_co(other) + np.array([0.5, 0.0, 0.0])
    other.data.foreach_set("co", oc.ravel())
    other.value = 1.0
    res = bpy.ops.object.monofx_loop_open_save_shape(rig="Loop_C")
    keys = ob.data.shape_keys.key_blocks
    saved = keys.get("Loop_C_close")
    check("save shape: key made", res == {"FINISHED"} and saved is not None, [k.name for k in keys])
    check("save shape: basis unchanged", np.abs(key_co(basis) - base).max() < 1e-6)
    diff = np.linalg.norm(key_co(saved) - base, axis=1)
    radius = loop_open_nodes.get_input(ob.modifiers[0], "Radius")
    far = geodesic(ob, ring) > radius + 1e-4
    check("save shape: only within radius", diff[far].max() < 1e-5, diff[far].max())
    check("save shape: holds the close", diff[ring].max() > 0.05, diff[ring].max())
    check("other keys muted", other.value == 1.0 and saved.value == 0.0, (other.value, saved.value))

    low = ring_from_bottom(ob, 4)
    res = build(ob, low, name="Low")
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.monofx_loop_open_remove(rig="Loop_C")
    check("two rigs: first removed", not rig_objects("Loop_C")
          and "mfx_lo_Loop_C_t" not in ob.data.attributes
          and loop_open.find_rigs(ob) == ["Low"], loop_open.find_rigs(ob))
    check("two rigs: keys stay", ob.data.shape_keys.key_blocks.get("Loop_C_close") is not None)
    other.value = 0.0
    before = evaluated_positions(ob)
    bpy.ops.object.monofx_loop_open_close(rig="Low")
    after = evaluated_positions(ob)
    check("two rigs: second still deforms", np.abs(after - before)[low].max() > 0.05)

    n_obj = len(bpy.data.objects)
    try:
        res = build(ob, ring + ring_near_top(ob, 8))
    except RuntimeError as e:
        res = {"CANCELLED", str(e)}
    check("refusal: two loops", "FINISHED" not in res and len(bpy.data.objects) == n_obj, res)


def test_half_mouth() -> None:
    fresh()
    ob = sphere("Half")
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.x < -1e-6], context="VERTS")
    bm.to_mesh(ob.data)
    bm.free()
    ob.modifiers.new("Mirror", "MIRROR")
    base = base_positions(ob)
    arc = ring_near_top(ob, 6)
    res = build(ob, arc, name="Mouth", k=2)
    check("half mouth: build", res == {"FINISHED"}, res)
    check("half mouth: modifier above Mirror", ob.modifiers[0].name == "MonoFX Loop Open Mouth")
    ctrls = sorted((o for o in rig_objects("Mouth") if "_ctrl_" in o.name),
                   key=lambda o: int(o.name.rsplit("_", 1)[1]))
    ends = [ctrls[0], ctrls[-1]]
    check("half mouth: ends locked", all(e.lock_location[0] for e in ends))
    bpy.ops.object.monofx_loop_open_close(rig="Mouth")
    check("half mouth: ends stay on plane", all(abs(e.location.x) < 1e-6 for e in ends),
          [e.location.x for e in ends])
    bpy.ops.object.monofx_loop_open_save_shape(rig="Mouth")
    key = ob.data.shape_keys.key_blocks.get("Mouth_close")
    co = key_co(key)
    on_plane = np.abs(base[:, 0]) < 1e-6
    check("half mouth: plane vertices keep x = 0", np.abs(co[on_plane, 0]).max() < 1e-6,
          np.abs(co[on_plane, 0]).max())
    check("half mouth: the lips moved", np.linalg.norm(co - base, axis=1)[arc].max() > 0.02)


def test_addon_wiring() -> None:
    from monofx_pipeline_blender import preferences

    items = preferences.MonoFXPipelinePreferences.bl_rna.properties["ui_model_tab"].enum_items
    check("tab: Model has Shape", "SHAPE" in [i.identifier for i in items])
    check("tab: build operator registered", hasattr(bpy.ops.mesh, "monofx_loop_open_build")
          and bpy.ops.mesh.monofx_loop_open_build.get_rna_type() is not None)

    fresh()
    ob = sphere("Pub")
    build(ob, ring_near_top(ob, 4))
    bpy.ops.object.mode_set(mode="OBJECT")
    try:
        res = bpy.ops.wm.mono_fx_usd_publish("EXEC_DEFAULT")
        msg = str(res)
    except RuntimeError as e:
        msg = str(e)
    check("publish refused with a rig", "Remove the Loop Open rig on Pub" in msg, msg)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.monofx_loop_open_remove()
    try:
        res = bpy.ops.wm.mono_fx_usd_publish("EXEC_DEFAULT")
        msg = str(res)
    except RuntimeError as e:
        msg = str(e)
    check("publish not refused after Remove", "Loop Open" not in msg, msg)


def test_review_fixes() -> None:
    fresh()
    ob = sphere("Rev")
    stray = bpy.data.objects.new("Stray", None)
    bpy.context.scene.collection.objects.link(stray)
    stray.location = (5.0, 5.0, 5.0)
    ring = ring_near_top(ob, 4)
    select_only(ob, ring)
    bpy.ops.object.mode_set(mode="OBJECT")
    stray.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.monofx_loop_open_build(rig_name="Stray")
    piv = bpy.data.objects.get("LoopRig_Stray_pivot")
    check("review: a selected empty is not the pivot", piv is not None and piv.location.length < 0.05,
          piv.location if piv else None)

    bpy.context.view_layer.objects.active = ob
    curve = bpy.data.objects.get("LoopRig_Stray_curve")
    bpy.data.objects.remove(curve, do_unlink=True)
    try:
        bpy.ops.object.monofx_loop_open_remove(rig="Stray")
    except RuntimeError as e:
        print("INFO", e)
    check("review: Remove works after the curve was deleted by hand",
          loop_open.find_rigs(ob) == [] and "mfx_lo_Stray_t" not in ob.data.attributes,
          loop_open.find_rigs(ob))


def eye_with_hole(elong: float = 1.6) -> bpy.types.Object:
    """A sphere with an eye opening at its +z pole, longer along x (on the sphere, so lids slide)."""
    me = bpy.data.meshes.new("Eye")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1.0)
    zs = sorted({round(v.co.z, 5) for v in bm.verts}, reverse=True)
    above = {v.index for v in bm.verts if v.co.z > zs[4] + 1e-4}
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if any(v.index in above for v in f.verts)], context="FACES")
    for v in bm.verts:
        v.co.x *= 1 + (elong - 1) * max(0.0, v.co.z)
        v.co.normalize()
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("Eye", me)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    return ob


def hole_ring(ob) -> list[int]:
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    ring = [v.index for v in bm.verts if v.is_boundary]
    bm.free()
    return ring


def loop_params(ob, rig: str) -> np.ndarray:
    """Each loop vertex's place as 0..1 around the loop (-1 off it)."""
    v = np.array([d.value for d in ob.data.attributes[loop_open.attr_name(rig)].data])
    sp = loop_open._curve(ob, rig).data.splines[0]
    nseg = len(sp.bezier_points) - (0 if sp.use_cyclic_u else 1)
    return np.where(v >= 0, v / (nseg * loop_open_nodes.CURVE_RESOLUTION), -1.0)


def test_user_test_fixes() -> None:
    """The five problems found trying the tool (2026-12-06)."""
    # 1. closed lids meet, and an upper control leaves the lower lid alone
    fresh()
    ob = eye_with_hole()
    ring = hole_ring(ob)
    base = base_positions(ob)
    build(ob, ring)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig = loop_open.find_rigs(ob)[0]
    t = loop_params(ob, rig)
    width = float(np.ptp(base[ring][:, 0]))
    lower = [i for i in ring if 0.55 < t[i] < 0.95]
    ctrl = loop_open._controls(loop_open._curve(ob, rig))[2]
    ctrl.location.z -= 0.2
    moved = np.linalg.norm(evaluated_positions(ob)[lower] - base[lower], axis=1).max()
    check("fix: an upper control leaves the lower lid", moved < 1e-4, moved)
    bpy.ops.object.monofx_loop_open_open(rig=rig)
    bpy.ops.object.monofx_loop_open_close(rig=rig)
    ev = evaluated_positions(ob)
    up = [i for i in ring if 0.02 < t[i] < 0.48]
    low = [i for i in ring if 0.52 < t[i] < 0.98]
    gap = max(float(np.linalg.norm(ev[i] - ev[min(low, key=lambda j: abs(t[j] - (1 - t[i])))]))
              for i in up)
    check("fix: closed lids meet (eye with an opening)", gap < 0.01 * width, gap / width)

    # 2. the buttons work while a control is active
    bpy.ops.object.monofx_loop_open_select_controls(rig=rig)
    check("fix: Close / Save with a control active",
          bpy.ops.object.monofx_loop_open_close.poll()
          and bpy.ops.object.monofx_loop_open_save_shape.poll(),
          bpy.context.active_object.name)
    bpy.context.view_layer.objects.active = ob

    # 5. controls and the curve are drawn in front of the mesh
    curve = loop_open._curve(ob, rig)
    check("fix: controls drawn in front",
          curve.show_in_front and all(c.show_in_front for c in loop_open._controls(curve)))

    # 3. a duplicated mesh shares the rig: removing it from the copy keeps the original's
    dup = ob.copy()
    dup.data = ob.data.copy()
    bpy.context.scene.collection.objects.link(dup)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = dup
    bpy.ops.object.monofx_loop_open_remove(rig=rig)
    bpy.context.view_layer.objects.active = ob
    check("fix: Remove on a duplicate keeps the original's rig",
          loop_open._curve(ob, rig) is not None and not loop_open.find_rigs(dup)
          and bpy.ops.object.monofx_loop_open_close(rig=rig) == {"FINISHED"})

    # 4. a round loop gets its corners along x
    fresh()
    ob = eye_with_hole(elong=1.0)
    ring = hole_ring(ob)
    build(ob, ring)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig = loop_open.find_rigs(ob)[0]
    t = loop_params(ob, rig)
    pos = base_positions(ob)
    loop = [i for i in ring]
    a = min(loop, key=lambda i: t[i])
    b = min(loop, key=lambda i: abs(t[i] - 0.5))
    d = pos[b] - pos[a]
    check("fix: round loop corners along x", abs(d[0]) / np.linalg.norm(d) > 0.97, d)


def test_lips_touching() -> None:
    """Helen (2026-12-09): a vertex of the lower lip lying against the upper lip follows the lower lip.

    Each vertex follows the loop vertex at the end of its path along the surface, not the nearest one in
    space: with spatial nearest, Helen's lower lip went up 2.8 mm with the upper lip and the mouth would
    not open.
    """
    fresh()
    ob = eye_with_hole()
    ring = hole_ring(ob)
    build(ob, ring)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig = loop_open.find_rigs(ob)[0]
    t = loop_params(ob, rig)
    pos = base_positions(ob)
    rs = set(ring)
    low = min((i for i in ring if t[i] >= 0), key=lambda i: abs(t[i] - 0.75))
    up = min((i for i in ring if t[i] >= 0), key=lambda i: abs(t[i] - 0.25))
    out = next(e.vertices[1] if e.vertices[0] == low else e.vertices[0] for e in ob.data.edges
               if low in e.vertices and (set(e.vertices) - {low}).pop() not in rs)
    lay = pos[up] + 0.25 * (pos[low] - pos[up])  # against the upper lid, one edge from the lower
    ob.data.vertices[out].co = Vector(lay)
    mod = ob.modifiers[loop_open.MOD_PREFIX + rig]
    loop_open_nodes.set_input(mod, "Radius", 2.0)
    base = base_positions(ob)
    ctrl = loop_open._controls(loop_open._curve(ob, rig))[2]
    ctrl.location += Vector(tuple(0.2 * (pos[up] - pos[low]) / np.linalg.norm(pos[up] - pos[low])))
    ev = evaluated_positions(ob)
    check("lips touching: the upper lid opens", np.linalg.norm(ev[up] - base[up]) > 0.05,
          np.linalg.norm(ev[up] - base[up]))
    moved = float(np.linalg.norm(ev[out] - base[out]))
    check("lips touching: lower lip vertex stays with the lower lid", moved < 1e-4, moved)


def test_open_wide() -> None:
    """Open Wide (the user's ask, 2026-12-09: Helen's mouth is modelled closed, Open cannot open it)."""
    fresh()
    ob = eye_with_hole()
    me = ob.data
    zs = sorted({round(v.co.z, 4) for v in me.vertices}, reverse=True)
    for v in me.vertices:  # squash the opening to a slit: the lids almost touch, as closed lips
        if v.co.z > zs[3] - 1e-3:
            v.co.y *= 0.02
    ring = hole_ring(ob)
    build(ob, ring)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig = loop_open.find_rigs(ob)[0]
    base = base_positions(ob)
    up = [i for i in ring if base[i, 1] > 1e-4]
    low = [i for i in ring if base[i, 1] < -1e-4]
    width = float(np.ptp(base[ring][:, 0]))
    res = bpy.ops.object.monofx_loop_open_wide(rig=rig, amount=0.4, upper_share=0.5)
    ev = evaluated_positions(ob)
    rise_up = float((ev[up, 1] - base[up, 1]).max())
    drop_low = float((ev[low, 1] - base[low, 1]).min())
    gap = rise_up - drop_low
    check("open wide: finished", res == {"FINISHED"}, res)
    check("open wide: the upper lid goes up, the lower down", rise_up > 0.05 and drop_low < -0.05,
          (rise_up, drop_low))
    check("open wide: opens about Amount x width", 0.6 * 0.4 * width < gap < 1.1 * 0.4 * width,
          (gap, 0.4 * width))
    check("open wide: state wide", loop_open._curve(ob, rig)["monofx_state"] == "wide")
    bpy.ops.object.monofx_loop_open_wide(rig=rig, amount=0.4, upper_share=0.2)
    ev = evaluated_positions(ob)
    r2 = float((ev[up, 1] - base[up, 1]).max())
    d2 = float((ev[low, 1] - base[low, 1]).min())
    check("open wide: upper share moves the split", r2 < 0.6 * rise_up and d2 < drop_low, (r2, d2))
    bpy.ops.object.monofx_loop_open_open(rig=rig)
    check("open wide: Open puts it back", np.abs(evaluated_positions(ob) - base).max() < 1e-5)


def test_band() -> None:
    """Several loops selected (the user's ask, 2026-12-09: keep the lip's volume): the curve goes on
    the smallest, the others move with it fully, the falloff starts after the band."""
    def ratio(ob, inner, outer):
        base = base_positions(ob)
        bpy.ops.object.monofx_loop_open_close(rig=loop_open.find_rigs(ob)[0])
        ev = evaluated_positions(ob)
        m = np.linalg.norm(ev - base, axis=1)
        return float(m[outer].mean() / max(m[inner].mean(), 1e-12))

    fresh()
    ob = sphere()
    r4, r5, r6 = (ring_near_top(ob, i) for i in (4, 5, 6))
    build(ob, r4)
    bpy.ops.object.mode_set(mode="OBJECT")
    single = ratio(ob, r4, r6)

    fresh()
    ob = sphere()
    res = build(ob, r4 + r5 + r6)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig = loop_open.find_rigs(ob)[0] if loop_open.find_rigs(ob) else ""
    check("band: build", res == {"FINISHED"} and rig != "", res)
    if not rig:
        return
    t = loop_params(ob, rig)
    check("band: the curve is on the smallest loop", sorted(np.where(t >= 0)[0].tolist()) == sorted(r4))
    held = loop_open.hold_name(rig)
    h = np.array([d.value for d in ob.data.attributes[held].data]) if held in ob.data.attributes else None
    check("band: the other loops are held", h is not None and set(np.where(h > 0.5)[0]) == set(r5 + r6))
    band = ratio(ob, r4, r6)
    check("band: the outer loop moves with the curve", band > 0.97, band)
    check("band: more than without the band", band > single + 0.05, (band, single))
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.monofx_loop_open_remove(rig=rig)
    check("band: Remove takes the hold attribute off", held not in ob.data.attributes)


def test_update_loops() -> None:
    """Update Loops (the user's ask, 2026-12-10): a built rig takes a new selection and keeps its
    name, settings, pivot and saved shape keys."""
    fresh()
    ob = sphere()
    r4, r5, r6 = (ring_near_top(ob, i) for i in (4, 5, 6))
    build(ob, r4, name="Eye")
    bpy.ops.object.mode_set(mode="OBJECT")
    mod = loop_open._modifier(ob, "Eye")
    loop_open_nodes.set_input(mod, "Radius", 0.33)
    loop_open_nodes.set_input(mod, "Slide on Sphere", False)
    loop_open._curve(ob, "Eye")["monofx_meet"] = 0.7
    piv = bpy.data.objects["LoopRig_Eye_pivot"]
    piv.location = (0.0, 0.0, 0.1)
    bpy.ops.object.monofx_loop_open_close(rig="Eye")
    bpy.ops.object.monofx_loop_open_save_shape(rig="Eye")
    n_obj = len(bpy.data.objects)

    select_only(ob, r4 + r5)
    has_op = hasattr(bpy.ops.mesh, "monofx_loop_open_update")
    res = bpy.ops.mesh.monofx_loop_open_update(rig="Eye") if has_op else {"MISSING"}
    bpy.ops.object.mode_set(mode="OBJECT")
    check("update: finished", res == {"FINISHED"}, res)
    if res != {"FINISHED"}:
        return
    mod = loop_open._modifier(ob, "Eye")
    curve = loop_open._curve(ob, "Eye")
    check("update: same rig, one only", loop_open.find_rigs(ob) == ["Eye"], loop_open.find_rigs(ob))
    check("update: modifier on top", ob.modifiers[0] == mod)
    check("update: Radius kept", abs(loop_open_nodes.get_input(mod, "Radius") - 0.33) < 1e-6)
    check("update: Slide kept", loop_open_nodes.get_input(mod, "Slide on Sphere") == False)  # noqa: E712
    check("update: Meet kept", abs(curve["monofx_meet"] - 0.7) < 1e-6)
    piv = bpy.data.objects.get("LoopRig_Eye_pivot")
    check("update: pivot kept", piv is not None and (piv.location - Vector((0, 0, 0.1))).length < 1e-6,
          piv.location if piv else None)
    check("update: controls per side kept", len(loop_open._controls(curve)) == 8)
    check("update: no objects left over", len(bpy.data.objects) == n_obj, (len(bpy.data.objects), n_obj))
    check("update: controls at rest", curve["monofx_state"] == ""
          and np.abs(evaluated_positions(ob) - base_positions(ob)).max() < 1e-5)
    held = loop_open.hold_name("Eye")
    h = np.array([d.value for d in ob.data.attributes[held].data]) if held in ob.data.attributes else None
    check("update: the new band is held", h is not None and set(np.where(h > 0.5)[0]) == set(r5))
    check("update: saved shape key stays", ob.data.shape_keys.key_blocks.get("Eye_close") is not None)

    select_only(ob, r6)
    bpy.ops.mesh.monofx_loop_open_update(rig="Eye")
    bpy.ops.object.mode_set(mode="OBJECT")
    t = loop_params(ob, "Eye")
    check("update: one loop moves the curve", sorted(np.where(t >= 0)[0].tolist()) == sorted(r6))
    check("update: one loop drops the hold", held not in ob.data.attributes)

    patch = [i for i, p in enumerate(base_positions(ob)) if p[2] > 0.95]
    select_only(ob, patch)
    try:
        res = bpy.ops.mesh.monofx_loop_open_update(rig="Eye")
    except RuntimeError as e:
        res = {"CANCELLED", str(e)}
    bpy.ops.object.mode_set(mode="OBJECT")
    t = loop_params(ob, "Eye")
    check("update: a bad selection leaves the rig", "FINISHED" not in res
          and sorted(np.where(t >= 0)[0].tolist()) == sorted(r6)
          and len(bpy.data.objects) == n_obj, res)


monofx_pipeline_blender.register()
test_addon_wiring()
test_review_fixes()

test_node_group()
test_speed()
test_operators()
test_half_mouth()
test_user_test_fixes()
test_lips_touching()
test_open_wide()
test_band()
test_update_loops()

if FAILED:
    print("FAILED:", ", ".join(FAILED))
    sys.exit(1)
print("ALL PASS")
