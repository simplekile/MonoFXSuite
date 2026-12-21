"""MONO Grooming v0.2b GUI acceptance, the API part (t173: split by lead 105, the user's "Tach di").

Qt events (`qt_input`) to Houdini's widgets: the user's mouse, keyboard focus and foreground are never touched,
so it needs no gui.lock and may run while the user works (Houdini's window still opens on the secondary monitor).
What only Houdini's own key table does (Enter entering the state, T leaving Section, the L / B shelf hotkeys) is done
by the call it makes (`viewer().enterCurrentNodeState()`, the state's Move, the shelf tool); the keys themselves are
the real part's.

    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<Helen scene.hiplc> ACCEPT_OUT=<out dir> [ACCEPT_RUN=full|scale]
    houdini.exe -foreground accept_v02b_api.py

The steps' code is in accept_v02b_gui.py (s0_open and z_done run in both parts); accept_v02b_real.py runs the other
steps (accept_split.py says which). Every log ends with DONE: a step that raises counts as the failed check
`<step>_raised`, and an 11 min watchdog finishes the run.

Its 52 checks, by step:
    s0_open: s0_setup
    m1_hover: m1_hover_outline_at_once, m1_tooltip_after_0_4s
    m2_click_picks: m2_click_modifiers, m2_panel_follows
    m3_box_select: m3_box_picks_locks
    m5_edit_never_picks_other: m5_edit_no_other_lock
    k2_keys_in_edit: k2_keys_ctrl_a_minus_plus
    m6_disc_picks_and_box: m6_box_picks_handles, m6_disc_modifiers
    k4_d_display_options: k4_esc_closes_display_options_first, k4_next_esc_steps_back
    h1_disc_drag_several_and_root: h1_disc_drag_moves_both, h1_root_pivot_rotate_keeps_root
    h2_tilt_ring_ctrl: h2_ring_ctrl_snaps_15
    h3_tilt_field: h3_toolbar_tilt_sets_the_handle
    h4_redraw_then_drag: h4_redraw_toggle_then_drag
    g1b_root_drag: g1b_root_drag_on_skin, g1b_undo_back
    b6a_keys_after_the_tilt_field: b6a_keys_after_a_toolbar_tilt
    b6e_two_roots_centre_and_preview: b6e_all_handles_of_two, b6e_centre_is_houdinis_handle, b6e_preview_roots_where_they_land
    b6f_unpicked_handle_drag_one_step: b6f_unpicked_drag_is_one_step
    k5_esc_over_viewport: k5_esc_edit_select_none_off
    u1_undo_walk: u1_panel_follows, u1_undo_keeps_step, u1_undo_walk_one_step_each
    b7a_front_only_then_through: b7a_click_front_only, b7a_click_through_walks_behind, b7a_found_an_overlap
    b7b_box_front_only_and_through: b7b_box_front_only_and_through
    b7c_ctrl_a_highlight: b7c_ctrl_a_picks_all, b7c_highlight_hover_and_picks
    b7d_orientations: b7d_local_drag_one_step, b7d_orientation_reaches_the_handle
    b7e_width_grip_drag: b7e_grip_found, b7e_grip_widens
    b7f_strip_width_field_and_reset_tilt: b7f_reset_tilt_one_click, b7f_width_field
    b7h_lock_operations: b7h_lock_operations
    b7i_live_mesh_drag: b7i_esc_puts_the_data_back, b7i_mesh_follows_the_drag
    b8a_hud_mode_in_rotated_frames: b8a_hud_mode_after_move_and_scale_drags
    f1_flicker: f1_one_writer_no_flicker
    i1_draw_and_paint_while_points: i1_draw_lock_from_points, i1_points_then_paint
    i2_other_node_then_file_new: i2_file_new_ends_tool, i2_other_node_ends_tool
    k1e_node_deleted: k1e_node_deleted_ends_tool
    d1_disc_size: d1_disc_px
    k4n_esc_display_options_tool_off: k4n_display_options_opened
"""
import os
import sys

# Houdini runs this file without __file__: the folder comes from the suite
sys.path.insert(0, os.environ["ACCEPT_SUITE"].replace("\\", "/") + "/tests/houdini/grooming")
import accept_split  # noqa: E402

accept_split.run("accept_v02b_gui.py", accept_split.REAL_V02B, api=True)
