"""MONO Grooming v0.2b GUI acceptance, the real-input part (t173: split by lead 105, the user's "Tach di").

REAL input through Windows (`real_input`): it takes the user's mouse and keyboard, so only with the user's OK, on
the secondary monitor, holding gui.lock, one GUI Houdini at a time.

    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<Helen scene.hiplc> ACCEPT_OUT=<out dir> [ACCEPT_STEPS=a subset]
    houdini.exe -foreground accept_v02b_real.py

The steps' code is in accept_v02b_gui.py (s0_open and z_done run in both parts); accept_v02b_api.py runs the other
steps (accept_split.py says which). Every log ends with DONE: a step that raises counts as the failed check
`<step>_raised`, and an 11 min watchdog finishes the run.

Its 18 checks, by step (s0_keys_reach_houdini first, t175):
    k1_enter_over_viewport: k1_enter_enters_edit_points
    m4_double_click: m4_double_click_edits_one
    k3_handle_modes: k3_undo_each_back
    b6b_esc_during_drags: b6b_esc_drops_a_disc_drag, b6b_esc_drops_a_handle_drag, b6b_esc_drops_a_ring_drag
    b6c_menu_esc_and_labels: b6c_edit_menu_says_handles, b6c_esc_closes_the_menu_only
    b6d_hud_mode_before_a_drag: b6d_hud_mode_follows_t_r_e
    p1_keys_over_panel: p1_keys_over_panel
    b7g_double_click_one_of_several: b7g_double_click_edits_one_esc_gives_both
    t175_mesh_display_drags / t175_guide_display_drags (t175, #106 / #107): t175_<display>_drags_leave_no_node_errors,
        t175_<display>_preview_draws_no_strands, t175_<display>_release_matches_the_carried_outline
"""
import os
import sys

# Houdini runs this file without __file__: the folder comes from the suite
sys.path.insert(0, os.environ["ACCEPT_SUITE"].replace("\\", "/") + "/tests/houdini/grooming")
import accept_split  # noqa: E402

accept_split.run("accept_v02b_gui.py", accept_split.REAL_V02B, api=False)
