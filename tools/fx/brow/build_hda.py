"""
Build the MONO Brow SOP HDA (`mono::brow::0.1`) from code into `otls/mono_brow.hdalc`.

    hython tools/fx/brow/build_hda.py [output.hdalc]

Inputs (a subnet has four): 1 skin (rest), 2 centre curves (one per brow, head -> tail), 3 outlines (optional,
top and / or bottom per brow, any order: a prim above its curve is the top one), 4 animated skin (optional: same
points as input 1; the brow is point-deformed by it).
Network: Normal (smooth point N on the skin) -> Python SOP `generate` (apps.houdini.brow_adapter.cook) ->
Switch (Point Deform by input 4 when it is connected) -> output. Spec: docs/plans/brow_v0_1.md.
Only `hou`; no Houdini GUI needed. Indie licence -> .hdalc.
"""
import glob
import os
import sys

import hou

SUITE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DEFAULT_OUT = os.path.join(SUITE, "otls", "mono_brow.hdalc")
HDA_TYPE = "mono::brow::0.1"
HDA_LABEL = "MONO Brow"
INPUT_LABELS = ("Skin (rest)", "Centre Curves (head -> tail)", "Outlines (optional: top / bottom)",
                "Animated Skin (optional)")
PRESET_NAMES = ("YN", "LD", "Su", "ShaJia", "ALS")


def _ramp(name, label, help_):
    t = hou.RampParmTemplate(name, label, hou.rampParmType.Float, default_value=2, default_basis=hou.rampBasis.Linear)
    t.setHelp(help_)
    return t


def _f(name, label, default, lo=None, hi=None, help_="", **kw):
    t = hou.FloatParmTemplate(name, label, 1, (default,), min=0 if lo is None else lo, max=1 if hi is None else hi, **kw)
    if help_:
        t.setHelp(help_)
    return t


def _parm_templates():
    G = hou.ParmTemplateGroup()
    f = hou.FolderParmTemplate("brow", "Brow", folder_type=hou.folderType.Tabs)
    f.addParmTemplate(hou.MenuParmTemplate("preset", "Preset", PRESET_NAMES, tuple(f"{p} (AOV)" for p in PRESET_NAMES),
                                           script_callback="hou.phm().cb_apply_preset(kwargs)",
                                           script_callback_language=hou.scriptLanguage.Python,
                                           help="Picking a preset sets every ramp and the head angles (one undo step)."))
    f.addParmTemplate(hou.IntParmTemplate("count", "Strands per Brow", 1, (180,), min=10, max=1000))
    f.addParmTemplate(_f("length_mult", "Length", 1.0, .2, 3, "x every strand's length (the layers' Length ramps)."))
    f.addParmTemplate(_f("lift", "Lift off Skin (deg)", 15.0, 0, 60))
    f.addParmTemplate(_ramp("band", "Band Height",
                            "Root band height along the brow (head left, tail right), x brow length. Outlines (input 3) replace it."))
    f.addParmTemplate(_f("roots_end", "Roots End", 1.0, .2, 1,
                         "Roots grow along this fraction of the centre curve; draw it on to the tail's tip and the tail strands follow the rest."))
    f.addParmTemplate(_f("tail_converge", "Tail Converge From (u)", .75, 0, 1,
                         "From here to the tail every strand is pulled onto the centre curve: one tail, not two."))
    f.addParmTemplate(hou.ToggleParmTemplate("limit_tips", "Limit Tips to Outline", default_value=False, join_with_next=True,
                                             help="A strand that passes a band edge by more than Tip Overshoot keeps its length and lies flatter."))
    f.addParmTemplate(_f("tip_overshoot", "Tip Overshoot", .15, 0, 1, "How far past the edge a strand may reach, x band height there.",
                         disable_when="{ limit_tips == 0 }"))
    f.addParmTemplate(_f("unit_cm", "Centimetres per Unit", 1.0, 0.01, 100,
                         "Scene scale: 1 for a centimetre scene, 100 for a metre scene (Helen's groom)."))
    f.addParmTemplate(hou.IntParmTemplate("seed", "Seed", 1, (1,)))
    f.addParmTemplate(hou.IntParmTemplate("npts", "Points per Strand", 1, (12,), min=3, max=40))
    G.append(f)
    for L_, lab in (("bottom", "Bottom Layer"), ("top", "Top Layer")):
        fl = hou.FolderParmTemplate(L_, lab, folder_type=hou.folderType.Tabs)
        fl.addParmTemplate(_ramp(f"{L_}_follow", "Follow Curve",
                                 "0: grows across (bottom) / lies parallel (top); 1: the tip lands on the curve; below 0 (top): rises."))
        fl.addParmTemplate(_ramp(f"{L_}_follow_edge", "Follow Curve at Edge",
                                 "Follow for strands at the band's edge, blended with Follow by distance from the curve."))
        fl.addParmTemplate(_ramp(f"{L_}_length", "Length", "x brow length (and x Length on the Brow tab)."))
        fl.addParmTemplate(_ramp(f"{L_}_bend", "Bend", "Degrees the strand turns, toward the tail, once."))
        fl.addParmTemplate(_ramp(f"{L_}_density", "Density", "Roots per area, relative to the brow's average."))
        G.append(fl)
    fh = hou.FolderParmTemplate("head", "Head", folder_type=hou.folderType.Tabs)
    fh.addParmTemplate(_f("head_bottom", "Head Angle Bottom (deg)", 85.0, 0, 140,
                          "How upright the first strands of the bottom layer stand, against the centre curve."))
    fh.addParmTemplate(_f("head_top", "Head Angle Top (deg)", 70.0, 0, 140))
    G.append(fh)
    fr = hou.FolderParmTemplate("hair", "Hair", folder_type=hou.folderType.Tabs)
    fr.addParmTemplate(hou.StringParmTemplate("hair_name", "Name", 1, ("Eyebrow",),
                                              help="Prim attribute name: the groom prim the lookdev binds its material to."))
    fr.addParmTemplate(hou.StringParmTemplate("group_name", "Group", 1, ("Brow",)))
    fr.addParmTemplate(_f("width_cm", "Width (cm)", .012, 0, .05, "Strand thickness at the widest point of the profile."))
    fr.addParmTemplate(_ramp("width_profile", "Width Profile", "Width along the strand, root (left) to tip, x Width."))
    fr.addParmTemplate(hou.FloatParmTemplate("color", "Color", 3, (.648, .423, .217), naming_scheme=hou.parmNamingScheme.RGBA,
                                             look=hou.parmLook.ColorSquare))
    fr.addParmTemplate(_f("deform_radius_cm", "Deform Radius (cm)", 1.0, 0, 5, "Point Deform radius when input 4 is connected."))
    G.append(fr)
    return G


def build_network(sub):
    ind = sub.indirectInputs()
    nrm = sub.createNode("normal", "skin_point_normals")
    nrm.setInput(0, ind[0])
    nrm.parm("type").set(0)
    nrm.parm("cuspangle").set(180)              # smooth point normals: strands lie on a smooth skin
    gen = sub.createNode("python", "generate")
    gen.setInput(0, nrm)
    for i in (1, 2):
        gen.setInput(i, ind[i])
    gen.parm("python").set("from apps.houdini import brow_adapter\nbrow_adapter.cook(hou.pwd())\n")
    pdf = sub.createNode("pointdeform", "deform_by_animated_skin")
    pdf.setInput(0, gen)
    pdf.setInput(1, ind[0])
    pdf.setInput(2, ind[3])
    if pdf.parm("radius"):
        pdf.parm("radius").setExpression('ch("../deform_radius_cm") / ch("../unit_cm")')
    sw = sub.createNode("switch", "animated_skin_connected")
    sw.setInput(0, gen)
    sw.setInput(1, pdf)
    sw.parm("input").setExpression('if(strcmp(opinputpath("..", 3), "") == 0, 0, 1)')
    out = sub.createNode("output", "output0")
    out.setInput(0, sw)
    out.setDisplayFlag(True)
    out.setRenderFlag(True)
    sub.layoutChildren()


def build(out_path=DEFAULT_OUT):
    out_path = os.path.abspath(out_path).replace("\\", "/")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    backup_dir = os.path.join(os.path.dirname(out_path), "backup")
    had = set(glob.glob(os.path.join(backup_dir, "*")))
    if os.path.exists(out_path):
        hou.hda.uninstallFile(out_path)
        os.remove(out_path)
    geo = hou.node("/obj").createNode("geo", "mono_brow_build")
    sub = geo.createNode("subnet", "mono_brow")
    for i, label in enumerate(INPUT_LABELS):
        sub.parm(f"label{i + 1}").set(label)
    build_network(sub)
    hda = sub.createDigitalAsset(name=HDA_TYPE, hda_file_name=out_path, description=HDA_LABEL, min_num_inputs=2,
                                 max_num_inputs=len(INPUT_LABELS), version="0.1", ignore_external_references=True,
                                 change_node_type=True, create_backup=False)
    d = hda.type().definition()
    d.setParmTemplateGroup(_parm_templates())
    # the node icon is embedded (no icon folder to ship); outside the HDA it is opdef:/mono::Sop/brow::0.1?IconImage.png
    # the section's name ends in .png: Houdini reads an icon section by its extension, and one without (IconImage)
    # is read as a .pic, so a PNG there drew no icon (hou.qt.Icon: 'does not exist'; SideFX's IconImage are PIC)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "mono_brow.png"), "rb") as fh:
        d.addSection("IconImage.png", fh.read())
    # spelled out (opdef:/<namespace>::Sop/<name>::<version>?...): hou.qt.Icon and the shelf cannot resolve 'opdef:.'
    d.setIcon("opdef:/mono::Sop/brow::0.1?IconImage.png")
    d.setComment("MONO Brow v0.1, built by tools/fx/brow/build_hda.py")
    d.addSection("PythonModule", "from apps.houdini.brow_adapter import *\n")
    d.setExtraFileOption("PythonModule/IsPython", True)
    d.addSection("OnCreated", 'kwargs["node"].hdaModule().on_created(kwargs["node"])\n')
    d.setExtraFileOption("OnCreated/IsPython", True)
    d.save(out_path, hda, create_backup=False)
    geo.destroy()
    for f in set(glob.glob(os.path.join(backup_dir, "*"))) - had:
        os.remove(f)
    if os.path.isdir(backup_dir) and not os.listdir(backup_dir):
        os.rmdir(backup_dir)
    return out_path


if __name__ == "__main__":
    print("saved", build(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT))
