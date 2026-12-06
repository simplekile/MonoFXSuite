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
from monofx_pipeline_blender import loop_open_nodes  # noqa: E402

assert Path(monofx_pipeline_blender.__file__).resolve().is_relative_to(SUITE)

OUT = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else None
FAILED: list[str] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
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
    vals[fr.order] = fr.t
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


test_node_group()
test_speed()

if FAILED:
    print("FAILED:", ", ".join(FAILED))
    sys.exit(1)
print("ALL PASS")
