"""t227: the made mesh opens to the hair's root width and depth. The numbers against the network are hython
tests/houdini/grooming/accept_mesh_root.py; here: one rule for the root oval and the made mesh, the rig mesh left out."""
from tools.fx.grooming import build_hda

READ = 'root_wide(%d, pts, "%s")'


def test_the_root_oval_and_the_made_mesh_read_the_root_by_one_rule():
    for vex, inp in ((build_hda.VEX_ROOT_OVAL, 0), (build_hda.VEX_DRAWN_CARDS, 1)):
        assert vex.count(build_hda.VEX_ROOT_WIDE_FN) == 1
        for name in ("lock_width", "lock_thick"):
            assert vex.count(READ % (inp, name)) == 1
    assert "f@fp_w = w0[0] * wf;" in build_hda.VEX_ROOT_OVAL and "f@fp_d = d0[0] * tf;" in build_hda.VEX_ROOT_OVAL
    # the root stretch is read in that rule only: no second copy of "the first tenth"
    for vex in (build_hda.VEX_ROOT_OVAL, build_hda.VEX_DRAWN_CARDS):
        assert "/ 10" not in vex.replace(build_hda.VEX_ROOT_WIDE_FN, "")


def test_the_rig_mesh_and_the_hairs_section_box_keep_the_spines_own_stations():
    """The rig mesh at its root is main's until the user decides; nothing the hair reads opens either."""
    for vex in (build_hda.VEX_RIG_MESH, build_hda.VEX_FX_SECTION_LIB, build_hda.VEX_FIT, build_hda.VEX_STRAND_SMOOTH):
        assert "root_wide" not in vex and "root_fill" not in vex
