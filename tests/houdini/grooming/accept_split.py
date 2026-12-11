"""Where each step of the MONO Grooming GUI acceptance runs (t173, lead 105, the user's "Tach di"): the real-input
entries own the steps only real OS input checks (Houdini's own hotkeys and handle, double-click, drags with Esc or
modifiers, the right-click menu); the API entries run every other step with Qt events (`qt_input`), the user's mouse
untouched. A step is in exactly one entry; the step libraries (accept_v02b_gui.py, accept_v03_gui.py) hold the code.

    accept_v02b_real.py / accept_v03_real.py   REAL_V02B / REAL_V03 (ACCEPT_STEPS), real input, gui.lock
    accept_v02b_api.py / accept_v03_api.py     every other step (ACCEPT_SKIP), ACCEPT_INPUT=api, no gui.lock
"""

import os
import runpy

REAL_V02B = (
    "k1_enter_over_viewport",       # Enter over the viewport enters Edit points
    "m4_double_click",              # a real double-click edits one lock
    "k3_handle_modes",              # T / R / E / Y / M: Houdini's handle, its drags, Ctrl+Z
    "b6b_esc_during_drags",         # Esc while a disc, a ring and Houdini's handle are dragged
    "b6c_menu_esc_and_labels",      # the right-click menu once: Esc closes it only, its labels
    "b6d_hud_mode_before_a_drag",   # R / E / T reach the HUD before any drag (Houdini takes them first)
    "p1_keys_over_panel",           # Enter / + / - with the panel holding the keyboard (Qt events: no focus there)
    "b7g_double_click_one_of_several",  # a real double-click on one of two edited locks
    "t175_mesh_display_drags",      # T / R / E handle drags in Mesh display: no node error, no strands in the preview,
    "t175_guide_display_drags",     # the made outline where the carried one was (#106, #107); the same in Guides
)
REAL_V03 = (
    "p05_drag_reorder",             # an effect row dragged: QDrag.exec, Windows' drag loop reads the real mouse (a
                                    # Qt event never ends it: the API run hung there, t173 v03_api2)
    "s14_u_mode",                   # U: Section mode, T back
    "s16_width_thickness",          # Shift / Ctrl+Shift held during a section drag
    "s17_falloff",                  # [ / ] over the viewport
    "s18_unpicked_and_esc",         # a drag from an unpicked handle, Esc mid-drag
)


def run(library: str, real_steps, api: bool) -> None:
    """Run `library` (a file beside this one) inside this Houdini with the steps of one entry."""
    here = os.environ["ACCEPT_SUITE"].replace("\\", "/") + "/tests/houdini/grooming"
    if api:
        os.environ["ACCEPT_INPUT"] = "api"
        os.environ["ACCEPT_SKIP"] = ",".join(real_steps)
    else:
        os.environ.pop("ACCEPT_INPUT", None)
        only = [s for s in os.environ.get("ACCEPT_STEPS", "").split(",") if s]
        os.environ["ACCEPT_STEPS"] = ",".join(s for s in real_steps if not only or s in only)
    runpy.run_path(os.path.join(here, library), run_name="__main__")
