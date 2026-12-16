"""t163 (the user's test, 2026-12-09, Helen on 053988b): "with Mesh display on, it still cooks something", and a handle
drag stutters in Mesh display where Hair display is smooth.

1. The viewport's merge (`display_fast`) read the packed hair whatever the display, so lock_keys, PREVIEW,
   SCALP_REGIONS and the hair loop cooked on every edit with no hair to show. `hair_in_use` switches it off unless a
   shown lock is drawn as hair or preview (`display_modes`' any_hair), as `mesh_in_use` / `guide_in_use` do.
2. A drag holding the carried preview (disc drag, and now Houdini's T / R / E handle too) writes nothing until the
   release in Mesh display as in Hair: the live write cooked the groom each tick (~0.1 s on Helen). Live hair still
   asks for the live write; a drag without a carried preview (Section) keeps it.
The hython side (no strand node cooks in Mesh display) is accept_v03.py step `mesh_display`."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tools.fx.grooming import points_keys as pk

ROOT = Path(__file__).resolve().parents[1]
STATE_SRC = (ROOT / "apps" / "houdini" / "grooming_points_state.py").read_text(encoding="utf-8")
BUILD_SRC = (ROOT / "tools" / "fx" / "grooming" / "build_hda.py").read_text(encoding="utf-8")


def _method(cls: str, name: str) -> ast.FunctionDef:
    for node in ast.walk(ast.parse(STATE_SRC)):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for f in node.body:
                if isinstance(f, ast.FunctionDef) and f.name == name:
                    return f
    raise KeyError(name)


def _source(cls: str, name: str) -> str:
    return ast.get_source_segment(STATE_SRC, _method(cls, name))


def _live_mesh():
    """The state's `_live_mesh` as a plain function (the module imports hou): pk is the real points_keys."""
    f = _method("PointsTool", "_live_mesh")
    f.decorator_list = []
    mod = ast.Module(body=[f], type_ignores=[])
    ns: dict = {"pk": pk}
    exec(compile(ast.fix_missing_locations(mod), "<_live_mesh>", "exec"), ns)
    return ns["_live_mesh"]


class FakeTool:
    def __init__(self):
        self.writes = []

    def _live_write(self, rec, ids, write, relative=False):
        self.writes.append(sorted(ids))

    def _set_points(self, *a):
        pass


@pytest.fixture(autouse=True)
def _record():
    saved = pk.STATE.as_dict()
    yield
    for k, v in saved.items():
        setattr(pk.STATE, k, v)


def test_a_drag_with_the_carried_preview_writes_nothing_until_the_release() -> None:
    live = _live_mesh()
    pk.update(live_hair=False)
    tool = FakeTool()
    live(tool, {"carry": object()}, {7: [0.0]})
    assert tool.writes == []                         # the user's case: Mesh display, a handle dragged
    live(tool, {}, {7: [0.0]})                       # no carried preview (it failed to bind): live as before
    assert tool.writes == [[7]]


def test_live_hair_still_writes_with_the_carried_preview() -> None:
    live = _live_mesh()
    pk.update(live_hair=True)
    tool = FakeTool()
    live(tool, {"carry": object()}, {3: [0.0], 4: [0.0]})
    assert tool.writes == [[3, 4]]


def test_houdinis_handle_drag_binds_and_ticks_the_carried_preview() -> None:
    begin = _source("PointsTool", "onBeginHandleToState")
    assert "self._carry_start(self.hdrag," in begin
    tick = _source("PointsTool", "onHandleToState")
    assert tick.index("self._carry_tick(h)") < tick.index("self.redraw()")
    # redraw keeps the preview while either drag (a disc's or the handle's), or the one being written, holds one
    assert "(self.cur, self.hdrag, self.releasing)" in _source("PointsTool", "redraw")


def test_the_viewport_reads_the_hair_only_while_a_shown_lock_draws_hair() -> None:
    assert "i@any_hair = m[2] || m[3];" in BUILD_SRC          # disp 2 preview, 3 hair
    # t166: the hair goes through the Quick shade switch (packed_col itself while Shade is off)
    assert '_shade_branch(sub, "hair_shade", packed_col, shade_mats, spines)' in BUILD_SRC
    assert '_node(sub, "switch", "hair_in_use", [nothing_shown, packed_shade])' in BUILD_SRC
    assert """packed_in.parm("input").setExpression('detail("../display_modes", "any_hair", 0)')""" in BUILD_SRC
    assert '_node(sub, "merge", "display_fast", [mesh_col, guide_col, packed_in])' in BUILD_SRC



def test_the_panels_strand_count_reads_no_keys_while_no_lock_draws_hair() -> None:
    """The panel's Properties after every edit (`geo_stats`) read lock_keys, which cooked it (and PREVIEW,
    SCALP_REGIONS) in Mesh display: with `hair_in_use` off it answers nothing before reading them."""
    src = (ROOT / "apps" / "houdini" / "grooming_adapter.py").read_text(encoding="utf-8")
    body = src[src.index("def geo_stats("):src.index("_HAIR_PACKED_PATHS: dict[int, str] = {}")]
    assert body.index('node.node("hair_in_use")') < body.index("keyed = sop.inputs()[1].geometry()")
    assert 'if shown is not None and not shown.evalParm("input"):\n        ' in body
