"""MONO Grooming v0.3 GUI acceptance, the API part (t173: split by lead 105, the user's "Tach di").

Qt events (`qt_input`) to Houdini's widgets: the user's mouse, keyboard focus and foreground are never touched,
so it needs no gui.lock and may run while the user works (Houdini's window still opens on the secondary monitor).
What only Houdini's own key table does (Enter entering the state, T leaving Section, the L / B shelf hotkeys) is done
by the call it makes (`viewer().enterCurrentNodeState()`, the state's Move, the shelf tool); the keys themselves are
the real part's.

    set ACCEPT_SUITE=<suite> ACCEPT_SCENE=<Helen scene.hiplc> ACCEPT_OUT=<out dir> [ACCEPT_RUN=full|scale]
    houdini.exe -foreground accept_v03_api.py

The steps' code is in accept_v03_gui.py (s0_open and z_done run in both parts); accept_v03_real.py runs the other
steps (accept_split.py says which). Every log ends with DONE: a step that raises counts as the failed check
`<step>_raised`, and an 11 min watchdog finishes the run.

Its 28 checks, by step:
    s0_open: s0_setup
    p01_tabs: p01_tabs
    p02_add_curl: p02_add_curl_one_step_on_top
    p03_eye_solo: p03_eye_one_step_each, p03_solo_view_state_no_step
    p04_opacity_scrub: p04_scrub_and_type_one_step_each
    p06_masks_and_paint: p06_fill_blend_one_step, p06_paint_mask_one_step, p06_paint_stroke_on_effect_mask
    p07_params: p07_seed_typed_one_step, p07_turns_drag_one_step_and_warns
    p08_influence: p08_color_by_influence_view_state, p08_ramp_click_adds_key_one_step, p08_scope_one_step
    p09_section: p09_plus_key_added, p09_section_one_step_each_and_refusal
    p10_lock_properties: p10_effects_on_this_lock_opens_the_effect
    p10b_look_b: p10b_folder_tabs_one_page_remembered, p10b_hidden_checkbox_one_step_each, p10b_row_strands_and_grows, p10b_theme_from_houdini, p10b_tight_under_320
    p11_narrow_edit_points: p11_tool_bar_folds_and_the_stack_has_room
    p12_keys_in_stack: p12_f2_and_del
    s15_drag_anywhere: s15_click_empty_no_tilt, s15_ctrl_snaps_15, s15_drag_tilts_35_one_step
    p13_save_reopen: p13_save_reopen_keeps_stack_not_solo
"""
import os
import sys

# Houdini runs this file without __file__: the folder comes from the suite
sys.path.insert(0, os.environ["ACCEPT_SUITE"].replace("\\", "/") + "/tests/houdini/grooming")
import accept_split  # noqa: E402

accept_split.run("accept_v03_gui.py", accept_split.REAL_V03, api=True)
