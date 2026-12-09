"""
Build the MONO Lash SOP HDA (`mono::lash::0.1`) from code into `otls/mono_lash.hdalc`.

    hython tools/fx/lash/build_hda.py [output.hdalc]

Inputs: 1 skin (rest), 2 lid curves (optional: per eye an upper and a lower curve, or one closed loop, drawn either
way; without them the Lid Edges parm picks the edges on the skin), 3 animated skin (optional: same points as input 1;
the lashes are point-deformed by it).
Network: Normal (smooth point N on the skin) -> Python SOP `generate` (apps.houdini.lash_adapter.cook) ->
Switch (Point Deform by input 3 when it is connected) -> output. Spec: docs/plans/lash_v0_1.md.
Only `hou`; no Houdini GUI needed. Indie licence -> .hdalc.
"""
import glob
import os
import sys

import hou

SUITE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DEFAULT_OUT = os.path.join(SUITE, "otls", "mono_lash.hdalc")
HDA_TYPE = "mono::lash::0.1"
HDA_LABEL = "MONO Lash"
INPUT_LABELS = ("Skin (rest)", "Lid Curves (optional: upper + lower per eye, or a closed loop)",
                "Animated Skin (optional)")
PRESET_NAMES = ("YN", "LD", "Su", "ShaJia", "ALS")   # menu tokens = keys of presets.json: saved nodes keep them
# what the menu shows: the look, not the AOV character it was measured from (the user's pick, 2026-12-09)
PRESET_LABELS = {"YN": "Long Winged", "LD": "Natural Short", "Su": "Dense Fine", "ShaJia": "Upright",
                 "ALS": "Doll Clumped"}


def _ramp(name, label, help_, flat=None):
    t = hou.RampParmTemplate(name, label, hou.rampParmType.Float, default_value=2, default_basis=hou.rampBasis.Linear)
    t.setHelp(help_)
    if flat is not None:   # a ramp added after nodes were saved: those nodes read it flat at this value
        t.setTags({"rampfloatdefault": f"1pos ( 0 ) 1value ( {flat} ) 1interp ( linear ) "
                                       f"2pos ( 1 ) 2value ( {flat} ) 2interp ( linear )"})
    return t


def _f(name, label, default, lo=None, hi=None, help_="", **kw):
    t = hou.FloatParmTemplate(name, label, 1, (default,), min=0 if lo is None else lo, max=1 if hi is None else hi, **kw)
    if help_:
        t.setHelp(help_)
    return t


def _parm_templates():
    G = hou.ParmTemplateGroup()
    # what the cook warns about (no skin under an eye's lids, lashes still through the skin), shown only then: a
    # warning inside the locked HDA never reaches this node
    st = hou.StringParmTemplate("status", "Status", 1, default_expression=('details("./generate", "lash_warnings")',),
                                default_expression_language=(hou.scriptLanguage.Hscript,),
                                help="Warnings of the last cook. Read only.")
    st.setConditional(hou.parmCondType.HideWhen, '{ status == "" }')
    st.setConditional(hou.parmCondType.DisableWhen, "{ npts >= 0 }")
    G.append(st)
    f = hou.FolderParmTemplate("lashes", "Lashes", folder_type=hou.folderType.Tabs)
    f.addParmTemplate(hou.MenuParmTemplate("preset", "Preset", PRESET_NAMES, tuple(PRESET_LABELS[p] for p in PRESET_NAMES),
                                           script_callback="hou.phm().cb_apply_preset(kwargs)",
                                           script_callback_language=hou.scriptLanguage.Python,
                                           help="Picking a preset sets both lids' ramps and values (one undo step)."))
    le = hou.StringParmTemplate(
        "lid_edges", "Lid Edges", 1, ("",),
        help="Without lid curves (input 2): the skin's edges where the lids meet the eye, an edge group or a "
             "pattern such as 'p12-13 p13-14'. Per eye one closed loop, or an upper and a lower chain. The arrow "
             "button picks them in the viewport, on input 1 (Enter to finish).")
    # the select button of Houdini's own group parms (Blast's tags), set to edges of input 1
    le.setTags({"script_action": "import soputils\nkwargs['geometrytype'] = (hou.geometryType.Edges,)\n"
                                 "kwargs['inputindex'] = 0\nsoputils.selectGroupParm(kwargs)",
                "script_action_help": "Select the lid edge loops in the viewport (input 1's edges).\n"
                                      "Shift-click to turn on Select Groups.",
                "script_action_icon": "BUTTONS_reselect"})
    f.addParmTemplate(le)
    f.addParmTemplate(_f("length_mult", "Length", 1.0, .2, 3, "x every lash's length (the lids' Length ramps)."))
    f.addParmTemplate(_f("jitter", "Jitter (deg)", 6.0, 0, 30, "Random turn of each lash (elevation, fan), with "
                         "+-10 % curl and +-8 % length when above 0."))
    f.addParmTemplate(hou.ToggleParmTemplate("keep_off_skin", "Keep off Skin", default_value=True,
                                             help="A lash that passes through the skin turns toward the eye about the "
                                                  "lid, 4 degrees at a time, up to 60."))
    f.addParmTemplate(_f("unit_cm", "Centimetres per Unit", 1.0, 0.01, 100,
                         "Scene scale: 1 for a centimetre scene, 100 for a metre scene (Helen's groom)."))
    f.addParmTemplate(hou.IntParmTemplate("seed", "Seed", 1, (1,)))
    f.addParmTemplate(hou.IntParmTemplate("npts", "Points per Strand", 1, (12,), min=3, max=40))
    G.append(f)
    for pre, lab in (("up", "Upper Lid"), ("dn", "Lower Lid")):
        fl = hou.FolderParmTemplate(pre, lab, folder_type=hou.folderType.Tabs)

        def tab(name, label, *parms):
            t = hou.FolderParmTemplate(f"{pre}_{name}_tab", label, folder_type=hou.folderType.Tabs)
            for q in parms:
                t.addParmTemplate(q)
            fl.addParmTemplate(t)

        along = " along the lid, from the first lash (left) to the last (right)"
        tab("place", "Placement",
            hou.IntParmTemplate(f"{pre}_count", "Count", 1, (150 if pre == "up" else 70,), min=0, max=600,
                                help="Lashes on this lid of each eye; 0: none."),
            _f(f"{pre}_start", "Start", 0.05, -.3, 1.3, "First lash along the lid (0 inner corner, 1 outer). Below 0 "
               "the lashes start before the inner corner, on the other lid's line (up to -0.5).", join_with_next=True),
            _f(f"{pre}_end", "End", 1.0, -.3, 1.3, "Last lash along the lid. Above 1 the lashes run on past the outer "
               "corner along the other lid's line (up to 1.5): for an eye whose corner is not its farthest point "
               "sideways."),
            _ramp(f"{pre}_density", "Density", "Lashes per lid length, relative to the lid's average" + along + "."),
            _f(f"{pre}_width_cm", "Width (cm)", .02, 0, .05, "Lash thickness at the widest point."),
            _ramp(f"{pre}_width", "Width Ramp", "x Width" + along + ": lower at the ends for finer lashes toward "
                  "the corners.", flat=1))
        tab("length", "Length",
            _f(f"{pre}_length_base", "Length", 1.0, 0, 1, "x the eye's width (corner to corner), times the ramp."),
            _ramp(f"{pre}_length", "Length Ramp", "x Length" + along + " (0..1)."))
        tab("elevation", "Elevation",
            _f(f"{pre}_elevation_min", "Min (deg)", 0.0, -60, 60, "Elevation where the ramp is 0. Degrees the root "
               "leaves the lid: 0 straight out of the eye, + away from the eye (up on the upper lid, down on the "
               "lower), - toward it.", join_with_next=True),
            _f(f"{pre}_elevation_max", "Max (deg)", 1.0, -60, 60, "Elevation where the ramp is 1."),
            _ramp(f"{pre}_elevation", "Elevation Ramp", "0 = Min, 1 = Max" + along + "."))
        tab("curl", "Curl",
            _f(f"{pre}_curl_base", "Curl (deg)", 1.0, 0, 180, "Degrees the lash turns away from the eye, root to "
               "tip, evenly; times the ramp."),
            _ramp(f"{pre}_curl", "Curl Ramp", "x Curl" + along + " (0..1)."))
        tab("fan", "Fan",
            _f(f"{pre}_fan_min", "Min (deg)", 0.0, -60, 60, "Fan where the ramp is 0: degrees the lash turns toward "
               "the outer corner.", join_with_next=True),
            _f(f"{pre}_fan_max", "Max (deg)", 1.0, -60, 60, "Fan where the ramp is 1."),
            _ramp(f"{pre}_fan", "Fan Ramp", "0 = Min, 1 = Max" + along + "."))
        tab("clumps", "Clumps",
            _f(f"{pre}_clumped", "Clumped", .7, 0, 1,
               "Share of the lashes in clumps; the rest stay single (AOV lashes: 0.3-1)."),
            _f(f"{pre}_clump_size", "Clump Size", 3.0, 2, 12, "Lashes per clump on average.", join_with_next=True),
            _f(f"{pre}_clump_size_var", "Variation", 1.0, 0, 2,
               "0: every clump the same size; 1: many small clumps and a few big ones between them."),
            _f(f"{pre}_clump_amount", "Clump Amount", .7, 0, 1,
               "How far tips are pulled to their clump's middle lash (nothing at the root).", join_with_next=True),
            _f(f"{pre}_clump_amount_var", "Variation", .3, 0, 1, "Clump Amount differs per clump by up to this share."),
            _f(f"{pre}_stray", "Strays", .05, 0, 1, "Share of the lashes turned off the others' line.",
               join_with_next=True),
            _f(f"{pre}_stray_angle", "Angle (deg)", 10.0, 0, 45, "Most a stray lash is turned."))
        G.append(fl)
    fr = hou.FolderParmTemplate("hair", "Hair", folder_type=hou.folderType.Tabs)
    fr.addParmTemplate(hou.StringParmTemplate("hair_name", "Name", 1, ("Eyelash",),
                                              help="Prim attribute name: the groom prim the lookdev binds its material to."))
    fr.addParmTemplate(hou.StringParmTemplate("group_name", "Group", 1, ("Lash",)))
    fr.addParmTemplate(_ramp("width_profile", "Width Profile", "Width along the lash, root (left) to tip, x Width."))
    fr.addParmTemplate(hou.FloatParmTemplate("color", "Color", 3, (.05, .04, .035), naming_scheme=hou.parmNamingScheme.RGBA,
                                             look=hou.parmLook.ColorSquare))
    fr.addParmTemplate(_f("deform_radius_cm", "Deform Radius (cm)", .5, 0, 5, "Point Deform radius when input 3 is connected."))
    G.append(fr)
    return G


def build_network(sub):
    ind = sub.indirectInputs()
    nrm = sub.createNode("normal", "skin_point_normals")
    nrm.setInput(0, ind[0])
    nrm.parm("type").set(0)
    nrm.parm("cuspangle").set(180)
    gen = sub.createNode("python", "generate")
    gen.setInput(0, nrm)
    gen.setInput(1, ind[1])
    gen.parm("python").set("from apps.houdini import lash_adapter\nlash_adapter.cook(hou.pwd())\n")
    pdf = sub.createNode("pointdeform", "deform_by_animated_skin")
    pdf.setInput(0, gen)
    pdf.setInput(1, ind[0])
    pdf.setInput(2, ind[2])
    if pdf.parm("radius"):
        pdf.parm("radius").setExpression('ch("../deform_radius_cm") / ch("../unit_cm")')
    sw = sub.createNode("switch", "animated_skin_connected")
    sw.setInput(0, gen)
    sw.setInput(1, pdf)
    sw.parm("input").setExpression('if(strcmp(opinputpath("..", 2), "") == 0, 0, 1)')
    # the cook's warnings travel as a detail attribute: the Status parm reads it off `generate` (a warning inside a
    # locked HDA never reaches the asset node, nor does an Error SOP's); the output drops it
    dl = sub.createNode("attribdelete", "drop_warning_attrib")
    dl.setInput(0, sw)
    dl.parm("dtldel").set("lash_warnings")
    out = sub.createNode("output", "output0")
    out.setInput(0, dl)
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
    geo = hou.node("/obj").createNode("geo", "mono_lash_build")
    sub = geo.createNode("subnet", "mono_lash")
    for i, label in enumerate(INPUT_LABELS):
        sub.parm(f"label{i + 1}").set(label)
    build_network(sub)
    hda = sub.createDigitalAsset(name=HDA_TYPE, hda_file_name=out_path, description=HDA_LABEL, min_num_inputs=1,
                                 max_num_inputs=len(INPUT_LABELS), version="0.1", ignore_external_references=True,
                                 change_node_type=True, create_backup=False)
    d = hda.type().definition()
    d.setParmTemplateGroup(_parm_templates())
    # the node icon is embedded (no icon folder to ship); outside the HDA it is opdef:/mono::Sop/lash::0.1?IconImage
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "mono_lash.png"), "rb") as fh:
        d.addSection("IconImage", fh.read())
    d.setIcon("opdef:.?IconImage")
    d.setComment("MONO Lash v0.1, built by tools/fx/lash/build_hda.py")
    d.addSection("PythonModule", "from apps.houdini.lash_adapter import *\n")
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
