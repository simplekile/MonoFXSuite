"""The user, 2026-12-09: "while editing one lock, double-clicking another lock should edit that lock straight away".
The pick rule is `points_keys.edit_switch` (tests in test_grooming_points_keys.py); this checks the state uses it."""
from __future__ import annotations

import ast
from pathlib import Path

STATE_SRC = (Path(__file__).resolve().parents[1] / "apps" / "houdini" / "grooming_points_state.py").read_text(
    encoding="utf-8")


def _source(cls: str, name: str) -> str:
    for node in ast.walk(ast.parse(STATE_SRC)):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for f in node.body:
                if isinstance(f, ast.FunctionDef) and f.name == name:
                    return ast.get_source_segment(STATE_SRC, f)
    raise KeyError(name)



def test_the_states_double_click_in_edit_switches_lock() -> None:
    """The user, 2026-12-09: a double-click in Edit on a lock not edited edits it (`pk.edit_switch`, Shift adds), the
    earlier solo is forgotten (Esc then goes to Select with the new lock); on an edited lock the solo stays."""
    dbl = _source("PointsTool", "onMouseDoubleClickEvent")
    assert "pk.edit_switch(self.picks, lid, add=shift)" in dbl and "shift = bool(dev.isShiftKey())" in dbl
    assert dbl.index('LIVE.pop("solo_from", None)') < dbl.index("pk.solo(")
    assert "self._write_picks(new, why)" in dbl
