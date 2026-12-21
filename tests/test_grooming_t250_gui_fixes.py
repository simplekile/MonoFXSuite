"""t250 GUI pass (2026-12-21, Helen in a GUI Houdini): two faults found there, checked here without Houdini.

1. The Pen drew no live lock while no shell was picked (root on the scalp, handles on the view plane): the draw tool's
   `redraw` hid every drawable whenever `surfaces` found no shell, so the Bezier pull could not be seen until Enter.
2. Entering Edit points again showed a Smooth lock's Curve as "Through points": Houdini gives each enter a new toolbar
   at its defaults, and `bar_put` (t172c, what the state last wrote) still said "smooth", so the write was skipped.
Both states need Houdini, so the functions are taken from the source and run on stand-ins."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def _function(path: str, name: str, ns: dict, cls: str | None = None):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    body = tree.body
    if cls is not None:
        body = next(n for n in body if isinstance(n, ast.ClassDef) and n.name == cls).body
    fn = next(n for n in body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), path, "exec"), ns)
    return ns[name]


class _Drawable:
    def __init__(self):
        self.geo, self.shown = None, None

    def setGeometry(self, geo):  # noqa: N802
        self.geo = geo

    def show(self, on):
        self.shown = on


def _redraw(surfaces):
    ds = {k: _Drawable() for k in ("picked", "others", "ribbon", "dots", "past")}
    ns = {"_drawables": lambda state: ds, "surfaces": surfaces, "_np": lambda: __import__("numpy"),
          "hou": SimpleNamespace(Geometry=lambda: "empty"),
          "_tri_geo": lambda P, T=None: ("tri", len(P)), "_point_geo": lambda P: ("dots", len(P)),
          "_line_geo": lambda P: ("line", len(P))}
    ns["hide"] = lambda state: [d.show(False) for d in ds.values()]
    return _function("apps/houdini/grooming_shell_draw_state.py", "redraw", ns), ds


def test_the_pen_draws_its_lock_with_no_shell_picked():
    redraw, ds = _redraw(lambda node: None)
    state = SimpleNamespace(node="n", shell_live={"ribbon": ([[0, 0, 0], [1, 0, 0], [1, 1, 0]], [[0, 1, 2]]),
                                                   "handles": [[0, 0, 0], [1, 1, 0]]})
    redraw(state)
    assert ds["ribbon"].geo == ("tri", 3) and ds["ribbon"].shown is True
    assert ds["dots"].geo == ("dots", 2) and ds["dots"].shown is True
    assert ds["picked"].geo == "empty"


def test_no_shell_and_no_live_lock_still_hides_everything():
    redraw, ds = _redraw(lambda node: None)
    redraw(SimpleNamespace(node="n", shell_live={}))
    assert all(d.shown is False for d in ds.values())


def test_each_enter_of_edit_points_writes_the_toolbar_again():
    src = ast.parse((ROOT / "apps/houdini/grooming_points_state.py").read_text(encoding="utf-8"))
    fn = next(f for c in src.body if isinstance(c, ast.ClassDef) for f in c.body
              if isinstance(f, ast.FunctionDef) and f.name == "_enter_node")
    resets = [i for i, st in enumerate(fn.body)
              if isinstance(st, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == "bar_put"
                                                    for t in st.targets)]
    assert resets, "_enter_node must forget what it wrote to the last toolbar"
    # run the function up to the reset: what comes after needs Houdini
    head = ast.FunctionDef(name="head", args=fn.args, body=fn.body[:resets[0] + 1], decorator_list=[], returns=None,
                           type_params=[])
    ns = {"LIVE": {}, "STATS": {"enters": 0}}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[head], type_ignores=[])), "enter_head", "exec"), ns)
    state = SimpleNamespace(bar_put={"curve": "smooth", "handles": "7"})
    ns["head"](state, None)
    assert state.bar_put == {} and ns["LIVE"]["state"] is state


def test_the_curve_menu_record_holds_an_item_number():
    """3. Houdini keeps a toolbar menu's value as its item number (Tool's record reads 0): the token "smooth" written
    there made the toolbar Houdini rebuilds a moment after Edit points is entered show item 0, Through points."""
    from tools.fx.grooming import lock_curve
    from tools.fx.grooming import points_keys as pk
    assert [pk.curve_index(k) for k in lock_curve.KINDS] == list(range(len(lock_curve.KINDS)))
    assert pk.curve_index("2") == 2 and pk.curve_index(None) == 0 and pk.curve_index("nonsense") == 0
    src = (ROOT / "apps/houdini/grooming_points_state.py").read_text(encoding="utf-8")
    assert "pk.curve_index(value)" in src
