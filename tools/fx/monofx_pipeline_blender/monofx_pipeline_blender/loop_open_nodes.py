"""The Loop Open Geometry Nodes group (docs/plans/loop_open_v0_1.md, "Node group").

Every loop vertex (point attribute ``T Attribute`` >= 0) moves by
``d = sample(Curve, t) - sample(Rest Curve, t)``: zero while the rig is at rest, whatever the
fit. Other vertices take their nearest loop vertex's ``d`` times a smoothstep falloff of the
distance along the surface (Shortest Edge Paths, edge cost = length) up to Radius. With Slide on
Sphere every vertex keeps its rest distance to Pivot; a vertex on the Mirror plane keeps its
coordinate on the mirror axis.
"""

from __future__ import annotations

import bpy

GROUP_NAME = "MonoFX Loop Open"
NODES_VERSION = 1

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


def _input_slot(mod: bpy.types.Modifier, name: str):
    ident = socket_identifiers(mod.node_group)[name]
    props = getattr(mod, "properties", None)
    if props is not None:  # Blender 5.2: mod.properties.inputs.<Socket_N>.value
        return getattr(props.inputs, ident), ident
    return None, ident


def set_input(mod: bpy.types.Modifier, name: str, value) -> None:
    slot, ident = _input_slot(mod, name)
    if slot is not None:
        slot.value = value
    else:  # older Blender: id properties on the modifier
        mod[ident] = value


def get_input(mod: bpy.types.Modifier, name: str):
    slot, ident = _input_slot(mod, name)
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

    # d = live(t) - rest(t), both curves in the mesh object's space
    def sample(obj_socket):
        info = g.node("GeometryNodeObjectInfo", transform_space="RELATIVE")
        g.link(obj_socket, info.inputs["Object"])
        s = g.node("GeometryNodeSampleCurve", mode="FACTOR", use_all_curves=True)
        g.link(info.outputs["Geometry"], s.inputs["Curves"])
        g.link(t, s.inputs["Factor"])
        return s.outputs["Position"]

    d = g.vmath("SUBTRACT", sample(gi.outputs["Curve"]), sample(gi.outputs["Rest Curve"]))

    # nearest loop vertex's d
    sep = g.node("GeometryNodeSeparateGeometry", domain="POINT")
    g.link(geo, sep.inputs["Geometry"])
    g.link(loop, sep.inputs["Selection"])
    loop_geo = sep.outputs["Selection"]
    near = g.node("GeometryNodeSampleNearest", domain="POINT")
    g.link(loop_geo, near.inputs["Geometry"])
    pos = g.node("GeometryNodeInputPosition").outputs["Position"]
    g.link(pos, near.inputs["Sample Position"])
    at = g.node("GeometryNodeSampleIndex", data_type="FLOAT_VECTOR", domain="POINT")
    g.link(loop_geo, at.inputs["Geometry"])
    g.link(d, at.inputs["Value"])
    g.link(near.outputs["Index"], at.inputs["Index"])
    near_d = at.outputs["Value"]

    # falloff by distance along the surface
    ev = g.node("GeometryNodeInputMeshEdgeVertices")
    edge_len = g.vmath("DISTANCE", ev.outputs["Position 1"], ev.outputs["Position 2"], out=1)
    sp = g.node("GeometryNodeInputShortestEdgePaths")
    g.link(loop, sp.inputs["End Vertex"])
    g.link(edge_len, sp.inputs["Edge Cost"])
    mr = g.node("ShaderNodeMapRange", data_type="FLOAT", interpolation_type="SMOOTHSTEP", clamp=True)
    g.link(sp.outputs["Total Cost"], mr.inputs["Value"])
    mr.inputs["From Min"].default_value = 0.0
    g.link(gi.outputs["Radius"], mr.inputs["From Max"])
    mr.inputs["To Min"].default_value = 1.0
    mr.inputs["To Max"].default_value = 0.0
    reach = g.node("FunctionNodeCompare", data_type="INT", operation="NOT_EQUAL")
    g.link(sp.outputs["Next Vertex Index"], reach.inputs["A"])
    reach.inputs["B"].default_value = -1
    reach_or = g.node("FunctionNodeBooleanMath", operation="OR")
    g.link(reach.outputs["Result"], reach_or.inputs[0])
    g.link(loop, reach_or.inputs[1])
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
