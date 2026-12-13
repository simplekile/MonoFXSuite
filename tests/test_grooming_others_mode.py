"""The locks out of focus drawn Ghost / Outline / Nearby / Hidden (the user's pick of the t164 sheet, 2026-12-09):
the HDA pieces as text (no Houdini) and the cook's choice per lock, with a fake hou."""
from __future__ import annotations

import importlib
import sys
import types

from tools.fx.grooming import config


def _build_hda():
    """build_hda without Houdini (it imports hou at the top), as test_grooming_outline_keep does."""
    if "hou" in sys.modules or "tools.fx.grooming.build_hda" in sys.modules:
        return importlib.import_module("tools.fx.grooming.build_hda")
    sys.modules["hou"] = types.ModuleType("hou")
    try:
        return importlib.import_module("tools.fx.grooming.build_hda")
    finally:
        del sys.modules["hou"]


build_hda = _build_hda()


def test_the_modes_and_their_default() -> None:
    assert config.OTHERS_MODES == ("Ghost", "Outline", "Nearby", "Hidden", "As displayed")
    assert config.OTHERS_MODES[-1] == config.OTHERS_AS_DISPLAYED      # last: the four before keep their index
    assert config.OTHERS_DEFAULT == "Ghost"
    assert 0 < config.GHOST_SURFACE_ALPHA <= 0.3


def test_ghost_is_the_locks_own_colour_see_through() -> None:
    code = build_hda.VEX_GHOST_SURFACE
    assert "lerp" not in code                         # no grey tint: the lock's own colour
    assert "f@Alpha = %s;" % config.GHOST_SURFACE_ALPHA in code
    assert '"lock_cd"' in code and '"group_cd"' in code


def test_the_ghost_is_kept_apart_from_the_outline() -> None:
    assert build_hda.ghost_vex_tag() != build_hda.outline_vex_tag()
    assert build_hda.ghost_vex_tag().startswith("ghost-")


def test_nearby_reads_the_distance_in_cm() -> None:
    assert "%s / max(chf(\"../unit_cm\")" % config.NEARBY_CM in build_hda.VEX_NEAR
    assert "focus_ids" in build_hda.VEX_NEAR_FOCUS


def test_the_view_parms_never_regrow_a_lock() -> None:
    import ast
    import pathlib

    src = pathlib.Path(__file__).resolve().parents[1] / "apps" / "houdini" / "grooming_adapter.py"
    text = src.read_text(encoding="utf-8")
    start = text.index("_KEY_SKIP_PARMS = {")
    block = text[start:text.index("}", start)]
    assert "config.OTHERS_PARM" in block and "config.EDIT_XRAY_PARM" in block
    ast.parse(text)


def test_as_displayed_keeps_each_display_dimmed() -> None:
    """t203: As displayed embeds no ghost / outline fragment, so the hair loop gives every lock out of focus the
    see-through copy of its strands, and the mesh / guide / hair wrangles keep their tint and Alpha (the user's "mờ")."""
    import pathlib

    asis = config.OTHERS_MODES.index(config.OTHERS_AS_DISPLAYED)
    assert asis >= 3
    ghost = build_hda._vex_ghost(2, "i@lock_id", "prim")
    assert 'chi("../others_mode") == %d' % asis in ghost and "1.0 - chf(\"../xray_opacity\")" in ghost
    assert config.as_displayed_mix(0.15) == 0.85 and config.as_displayed_mix(0.4) == 0.6   # higher level, more shown
    assert config.as_displayed_mix(0.15) > config.GHOST_MIX                                 # dimmer than the 0.5 mix
    src = pathlib.Path(build_hda.__file__).read_text(encoding="utf-8")
    assert 'if(ch("../%s") >= 3, 0, 1)' in src                       # Hidden and As displayed embed nothing
    adapter = (pathlib.Path(__file__).resolve().parents[1] / "apps" / "houdini" / "grooming_adapter.py")
    text = adapter.read_text(encoding="utf-8")
    body = text[text.index("def cook_hair_packed"):text.index("def _outline_store")]
    assert "focus = set()" not in body and 'others == "Hidden"' in body
    assert "config.as_displayed_mix(alpha)" in body and "|{gmix}" in body       # the copy is kept per mix


def test_every_mode_has_a_tip() -> None:
    from tools.fx.grooming import ui

    assert set(ui.OTHERS_TIPS) == set(config.OTHERS_MODES)
