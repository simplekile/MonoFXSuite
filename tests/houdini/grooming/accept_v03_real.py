"""MONO Grooming v0.3 GUI acceptance, the real-input part (t173: split by lead 105, the user's "Tach di").

REAL input through Windows (`real_input`): it takes the user's mouse and keyboard, so only with the user's OK, on
the secondary monitor, holding gui.lock, one GUI Houdini at a time.

    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<Helen scene.hiplc> ACCEPT_OUT=<out dir> [ACCEPT_STEPS=a subset]
    houdini.exe -foreground accept_v03_real.py

The steps' code is in accept_v03_gui.py (s0_open and z_done run in both parts); accept_v03_api.py runs the other
steps (accept_split.py says which). Every log ends with DONE: a step that raises counts as the failed check
`<step>_raised`, and an 11 min watchdog finishes the run.

Its 8 checks, by step (s0_keys_reach_houdini first, t175):
    p05_drag_reorder: p05_drag_moves_under_length_one_step
    s14_u_mode: s14_t_with_no_picks_stays_in_edit_points, s14_u_section_hides_handle_t_back
    s16_width_thickness: s16_shift_width_x2_ctrl_shift_thick_half
    s17_falloff: s17_falloff_neighbours_one_step
    s18_unpicked_and_esc: s18_drag_from_unpicked_picks_and_tilts_one_step, s18_esc_mid_drag_writes_nothing
"""
import os
import sys

# Houdini runs this file without __file__: the folder comes from the suite
sys.path.insert(0, os.environ["ACCEPT_SUITE"].replace("\\", "/") + "/tests/houdini/grooming")
import accept_split  # noqa: E402

accept_split.run("accept_v03_gui.py", accept_split.REAL_V03, api=False)
