"""The Loop Open Geometry Nodes group (docs/plans/loop_open_v0_1.md, "Node group").

Every loop vertex (point attribute ``T Attribute`` >= 0) moves by
``d = sample(Curve, t) - sample(Rest Curve, t)``: zero while the rig is at rest, whatever the
fit. ``t`` is a place on the curve's evaluated points (``k + u``: between evaluated points k and
k + 1), so a vertex keeps its place between the same two controls however the curve is
stretched; a length factor made every vertex slide along the loop when one control moved.
A loop vertex is ``e`` off the rest curve (the Bezier does not pass through every vertex). The
lid facing it sits at ``Pair Total - t``; as the two close, ``e`` fades with the distance between
them, so closed lids meet on the curve instead of keeping the upper and lower offsets apart. Other vertices take the ``d`` of the loop vertex at the end of their shortest path along the surface (not the nearest in space) times a smoothstep falloff of the
distance along the surface (Shortest Edge Paths, edge cost = length) up to Radius, measured from the loop
and the held loops (``Hold Attribute`` > 0.5: selected beside the loop, they move fully). With Slide on
Sphere every vertex keeps its rest distance to Pivot; a vertex on the Mirror plane keeps its
coordinate on the mirror axis.
"""

from __future__ import annotations

import bpy

GROUP_NAME = "MonoFX Loop Open"
NODES_VERSION = 4
END_ATTR = ".mfx_lo_end"  # internal: never leaves the node group
END_PASSES = 12  # pointer-jumping passes: paths up to 2**12 edges
CURVE_RESOLUTION = 32  # Bezier resolution of the rig's curves: evaluated points per segment

INPUTS = (
    ("Geometry", "NodeSocketGeometry"),
    ("Curve", "NodeSocketObject"),
    ("Rest Curve", "NodeSocketObject"),
    ("T Attribute", "NodeSocketString"),
    ("Radius", "NodeSocketFloat"),
    ("Slide on Sphere", "NodeSocketBool"),
    ("Pivot", "NodeSocketObject"),
    ("Mirror Axis", "NodeSocketInt"),
    ("Mirror Origin", "NodeSocketFloat"),
    ("Pair Total", "NodeSocketFloat"),
    ("Hold Attribute", "NodeSocketString"),
)


def ensure_node_group() -> bpy.types.GeometryNodeTree:
    ng = bpy.data.node_groups.get(GROUP_NAME)
    if ng is not None and ng.get("monofx_version") == NODES_VERSION:
        return ng
    if ng is None:
        ng = bpy.data.node_groups.new(GROUP_NAME, "GeometryNodeTree")
    _build(ng)
    ng["monofx_version"] = NODES_VERSION
    return ng


def socket_identifiers(ng: bpy.types.NodeTree) -> dict[str, str]:
    """Input name -> identifier, for ``modifier[identifier] = value``."""
    return {
        item.name: item.identifier
        for item in ng.interface.items_tree
        if getattr(item, "in_out", None) == "INPUT"
    }


def input_slot(mod: bpy.types.Modifier, name: str):
    ident = socket_identifiers(mod.node_group)[name]
    props = getattr(mod, "properties", None)
    if props is not None:  # Blender 5.2: mod.properties.inputs.<Socket_N>.value
        return getattr(props.inputs, ident), ident
    return None, ident


def set_input(mod: bpy.types.Modifier, name: str, value) -> None:
    slot, ident = input_slot(mod, name)
    if slot is not None:
        slot.value = value
    else:  # older Blender: id properties on the modifier
        mod[ident] = value
    mod.id_data.update_tag()  # a script's change does not re-evaluate the modifier by itself


def get_input(mod: bpy.types.Modifier, name: str):
    slot, ident = input_slot(mod, name)
    return slot.value if slot is not None else mod.get(ident)


class _G:
    def __init__(self, ng: bpy.types.NodeTree) -> None:
        self.ng = ng
        self.x = 0

    def node(self, kind: str, **props):
        n = self.ng.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        n.location = (self.x, 0)
        self.x += 180
        return n

    def link(self, out, inp) -> None:
        self.ng.links.new(out, inp)

    def math(self, op: str, a=None, b=None, *, value_b: float | None = None):
        n = self.node("ShaderNodeMath", operation=op)
        if a is not None:
            self.link(a, n.inputs[0])
        if b is not None:
            self.link(b, n.inputs[1])
        if value_b is not None:
            n.inputs[1].default_value = value_b
        return n.outputs[0]

    def vmath(self, op: str, a=None, b=None, *, scale=None, out: int = 0):
        n = self.node("ShaderNodeVectorMath", operation=op)
        if a is not None:
            self.link(a, n.inputs[0])
        if b is not None:
            self.link(b, n.inputs[1])
        if scale is not None:
            self.link(scale, n.inputs["Scale"])
        return n.outputs[out]


def _build(ng: bpy.types.NodeTree) -> None:
    ng.nodes.clear()
    ng.interface.clear()
    for name, kind in INPUTS:
        s = ng.interface.new_socket(name, in_out="INPUT", socket_type=kind)
        if name == "Radius":
            s.default_value = 0.1
            s.min_value = 0.0
        elif name == "Mirror Axis":
            s.default_value = -1
            s.min_value = -1
            s.max_value = 2
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    g = _G(ng)
    gi = g.node("NodeGroupInput")
    go = g.node("NodeGroupOutput")
    geo = gi.outputs["Geometry"]

    # t and the loop mask
    t_attr = g.node("GeometryNodeInputNamedAttribute", data_type="FLOAT")
    g.link(gi.outputs["T Attribute"], t_attr.inputs["Name"])
    t = t_attr.outputs["Attribute"]
    t_ok = g.node("FunctionNodeCompare", data_type="FLOAT", operation="GREATER_EQUAL")
    g.link(t, t_ok.inputs["A"])
    t_ok.inputs["B"].default_value = 0.0
    is_loop = g.node("FunctionNodeBooleanMath", operation="AND")
    g.link(t_attr.outputs["Exists"], is_loop.inputs[0])
    g.link(t_ok.outputs["Result"], is_loop.inputs[1])
    loop = is_loop.outputs[0]

    # d = live(t) - rest(t), both curves in the mesh object's space, t on their evaluated points
    def points(obj_socket):
        info = g.node("GeometryNodeObjectInfo", transform_space="RELATIVE")
        g.link(obj_socket, info.inputs["Object"])
        c2p = g.node("GeometryNodeCurveToPoints", mode="EVALUATED")
        g.link(info.outputs["Geometry"], c2p.inputs["Curve"])
        pts = c2p.outputs["Points"]
        size = g.node("GeometryNodeAttributeDomainSize", component="POINTCLOUD")
        g.link(pts, size.inputs["Geometry"])
        return pts, size.outputs["Point Count"]

    def at(curve, param):
        pts, count = curve
        i0 = g.math("FLOOR", param)
        frac = g.math("SUBTRACT", param, i0)
        found = []
        for idx in (i0, g.math("ADD", i0, value_b=1.0)):
            wrapped = g.math("FLOORED_MODULO", idx, count)
            si = g.node("GeometryNodeSampleIndex", data_type="FLOAT_VECTOR", domain="POINT")
            g.link(pts, si.inputs["Geometry"])
            g.link(g.node("GeometryNodeInputPosition").outputs["Position"], si.inputs["Value"])
            g.link(wrapped, si.inputs["Index"])
            found.append(si.outputs["Value"])
        step = g.vmath("SCALE", g.vmath("SUBTRACT", found[1], found[0]), scale=frac)
        return g.vmath("ADD", found[0], step)

    live_c = points(gi.outputs["Curve"])
    rest_c = points(gi.outputs["Rest Curve"])
    live_t, rest_t = at(live_c, t), at(rest_c, t)
    pair = g.math("SUBTRACT", gi.outputs["Pair Total"], t)
    live_gap = g.vmath("DISTANCE", live_t, at(live_c, pair), out=1)
    rest_gap = g.math("MAXIMUM", g.vmath("DISTANCE", rest_t, at(rest_c, pair), out=1), value_b=1e-9)
    openness = g.node("ShaderNodeMath", operation="DIVIDE", use_clamp=True)
    g.link(live_gap, openness.inputs[0])
    g.link(rest_gap, openness.inputs[1])
    has_pair = g.node("FunctionNodeCompare", data_type="FLOAT", operation="GREATER_THAN")
    g.link(gi.outputs["Pair Total"], has_pair.inputs["A"])
    has_pair.inputs["B"].default_value = 0.0
    closing = g.node("ShaderNodeMath", operation="SUBTRACT")
    closing.inputs[0].default_value = 1.0
    g.link(openness.outputs[0], closing.inputs[1])
    fade = g.math("MULTIPLY", closing.outputs[0], has_pair.outputs["Result"])
    pos0 = g.node("GeometryNodeInputPosition").outputs["Position"]
    offset = g.vmath("SUBTRACT", pos0, rest_t)
    d = g.vmath("SUBTRACT", g.vmath("SUBTRACT", live_t, rest_t), g.vmath("SCALE", offset, scale=fade))

    # the loop vertex each vertex follows: the end of its shortest path along the surface (not the
    # nearest in space: Helen's lower lip lies against the upper one and went up with it)
    sp = g.node("GeometryNodeInputShortestEdgePaths")
    g.link(loop, sp.inputs["End Vertex"])
    index = g.node("GeometryNodeInputIndex").outputs["Index"]
    no_next = g.node("FunctionNodeCompare", data_type="INT", operation="LESS_THAN")
    g.link(sp.outputs["Next Vertex Index"], no_next.inputs["A"])
    no_next.inputs["B"].default_value = 0
    stop = g.node("FunctionNodeBooleanMath", operation="OR")
    g.link(no_next.outputs["Result"], stop.inputs[0])
    g.link(loop, stop.inputs[1])
    first = g.node("GeometryNodeSwitch", input_type="INT")
    g.link(stop.outputs[0], first.inputs["Switch"])
    g.link(sp.outputs["Next Vertex Index"], first.inputs["False"])
    g.link(index, first.inputs["True"])
    store = g.node("GeometryNodeStoreNamedAttribute", data_type="INT", domain="POINT")
    g.link(geo, store.inputs["Geometry"])
    store.inputs["Name"].default_value = END_ATTR
    g.link(first.outputs["Output"], store.inputs["Value"])
    # pointer jumping: end = end[end], each pass doubles the path covered
    ri = g.node("GeometryNodeRepeatInput")
    ro = g.node("GeometryNodeRepeatOutput")
    ri.pair_with_output(ro)
    ri.inputs["Iterations"].default_value = END_PASSES
    g.link(store.outputs["Geometry"], ri.inputs["Geometry"])
    end_now = g.node("GeometryNodeInputNamedAttribute", data_type="INT")
    end_now.inputs["Name"].default_value = END_ATTR
    jump = g.node("GeometryNodeSampleIndex", data_type="INT", domain="POINT")
    g.link(ri.outputs["Geometry"], jump.inputs["Geometry"])
    g.link(end_now.outputs["Attribute"], jump.inputs["Value"])
    g.link(end_now.outputs["Attribute"], jump.inputs["Index"])
    step = g.node("GeometryNodeStoreNamedAttribute", data_type="INT", domain="POINT")
    g.link(ri.outputs["Geometry"], step.inputs["Geometry"])
    step.inputs["Name"].default_value = END_ATTR
    g.link(jump.outputs["Value"], step.inputs["Value"])
    g.link(step.outputs["Geometry"], ro.inputs["Geometry"])
    end_attr = g.node("GeometryNodeInputNamedAttribute", data_type="INT")
    end_attr.inputs["Name"].default_value = END_ATTR
    end = g.node("GeometryNodeSampleIndex", data_type="INT", domain="POINT")
    g.link(ro.outputs["Geometry"], end.inputs["Geometry"])
    g.link(end_attr.outputs["Attribute"], end.inputs["Value"])
    g.link(index, end.inputs["Index"])
    at = g.node("GeometryNodeSampleIndex", data_type="FLOAT_VECTOR", domain="POINT")
    g.link(geo, at.inputs["Geometry"])
    g.link(d, at.inputs["Value"])
    g.link(end.outputs["Value"], at.inputs["Index"])
    near_d = at.outputs["Value"]
    pos = g.node("GeometryNodeInputPosition").outputs["Position"]

    # falloff by distance along the surface
    ev = g.node("GeometryNodeInputMeshEdgeVertices")
    edge_len = g.vmath("DISTANCE", ev.outputs["Position 1"], ev.outputs["Position 2"], out=1)
    g.link(edge_len, sp.inputs["Edge Cost"])
    # held loops (selected beside the curve's loop) move fully: the falloff starts after them
    hold = g.node("GeometryNodeInputNamedAttribute", data_type="FLOAT")
    g.link(gi.outputs["Hold Attribute"], hold.inputs["Name"])
    hold_on = g.node("FunctionNodeCompare", data_type="FLOAT", operation="GREATER_THAN")
    g.link(hold.outputs["Attribute"], hold_on.inputs["A"])
    hold_on.inputs["B"].default_value = 0.5
    held = g.node("FunctionNodeBooleanMath", operation="AND")
    g.link(hold.outputs["Exists"], held.inputs[0])
    g.link(hold_on.outputs["Result"], held.inputs[1])
    band = g.node("FunctionNodeBooleanMath", operation="OR")
    g.link(loop, band.inputs[0])
    g.link(held.outputs[0], band.inputs[1])
    sp_fall = g.node("GeometryNodeInputShortestEdgePaths")
    g.link(band.outputs[0], sp_fall.inputs["End Vertex"])
    g.link(edge_len, sp_fall.inputs["Edge Cost"])
    mr = g.node("ShaderNodeMapRange", data_type="FLOAT", interpolation_type="SMOOTHSTEP", clamp=True)
    g.link(sp_fall.outputs["Total Cost"], mr.inputs["Value"])
    mr.inputs["From Min"].default_value = 0.0
    g.link(gi.outputs["Radius"], mr.inputs["From Max"])
    mr.inputs["To Min"].default_value = 1.0
    mr.inputs["To Max"].default_value = 0.0
    reach = g.node("FunctionNodeCompare", data_type="INT", operation="NOT_EQUAL")
    g.link(sp_fall.outputs["Next Vertex Index"], reach.inputs["A"])
    reach.inputs["B"].default_value = -1
    reach_or = g.node("FunctionNodeBooleanMath", operation="OR")
    g.link(reach.outputs["Result"], reach_or.inputs[0])
    g.link(band.outputs[0], reach_or.inputs[1])
    weight = g.math("MULTIPLY", mr.outputs["Result"], reach_or.outputs[0])
    disp = g.vmath("SCALE", near_d, scale=weight)
    moved = g.vmath("ADD", pos, disp)

    # slide on the sphere around Pivot: keep each vertex's rest distance
    piv = g.node("GeometryNodeObjectInfo", transform_space="RELATIVE")
    g.link(gi.outputs["Pivot"], piv.inputs["Object"])
    c = piv.outputs["Location"]
    rest_r = g.vmath("DISTANCE", pos, c, out=1)
    direction = g.vmath("NORMALIZE", g.vmath("SUBTRACT", moved, c))
    on_sphere = g.vmath("ADD", c, g.vmath("SCALE", direction, scale=rest_r))
    slide = g.node("GeometryNodeSwitch", input_type="VECTOR")
    g.link(gi.outputs["Slide on Sphere"], slide.inputs["Switch"])
    g.link(moved, slide.inputs["False"])
    g.link(on_sphere, slide.inputs["True"])
    new = slide.outputs["Output"]

    # mirror plane: a vertex on it keeps its coordinate on the axis
    def axis_is(i: int):
        cmp = g.node("FunctionNodeCompare", data_type="INT", operation="EQUAL")
        g.link(gi.outputs["Mirror Axis"], cmp.inputs["A"])
        cmp.inputs["B"].default_value = i
        return cmp.outputs["Result"]

    comb = g.node("ShaderNodeCombineXYZ")
    for i, name in enumerate("XYZ"):
        g.link(axis_is(i), comb.inputs[name])
    mask = comb.outputs["Vector"]
    coord = g.vmath("DOT_PRODUCT", pos, mask, out=1)
    off = g.math("ABSOLUTE", g.math("SUBTRACT", coord, gi.outputs["Mirror Origin"]))
    near_plane = g.node("FunctionNodeCompare", data_type="FLOAT", operation="LESS_THAN")
    g.link(off, near_plane.inputs["A"])
    near_plane.inputs["B"].default_value = 1e-4
    has_axis = g.node("FunctionNodeCompare", data_type="INT", operation="GREATER_EQUAL")
    g.link(gi.outputs["Mirror Axis"], has_axis.inputs["A"])
    has_axis.inputs["B"].default_value = 0
    on_plane = g.node("FunctionNodeBooleanMath", operation="AND")
    g.link(near_plane.outputs["Result"], on_plane.inputs[0])
    g.link(has_axis.outputs["Result"], on_plane.inputs[1])
    delta_axis = g.vmath("DOT_PRODUCT", g.vmath("SUBTRACT", new, pos), mask, out=1)
    kept = g.vmath("SUBTRACT", new, g.vmath("SCALE", mask, scale=delta_axis))
    plane_sw = g.node("GeometryNodeSwitch", input_type="VECTOR")
    g.link(on_plane.outputs[0], plane_sw.inputs["Switch"])
    g.link(new, plane_sw.inputs["False"])
    g.link(kept, plane_sw.inputs["True"])

    setp = g.node("GeometryNodeSetPosition")
    g.link(geo, setp.inputs["Geometry"])
    g.link(plane_sw.outputs["Output"], setp.inputs["Position"])
    g.link(setp.outputs["Geometry"], go.inputs[0])
    go.location = (g.x, 0)
