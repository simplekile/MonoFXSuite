"""Note 26 (v0.3 t114): Houdini's HUD raised KeyError 'locks' again and again in the user's live session. The state
sent values for rows the template on screen did not have: the record's tool / step / mode had moved (the panel, Draw
lock ending, an undo) without a template switch. `points_keys.hud_send` makes the template follow the record before
any value goes out; these tests hold every template against every values dict, from any template on screen."""
import itertools
import re
from pathlib import Path

from tools.fx.grooming import brush_keys as bk
from tools.fx.grooming import points_keys as pk

ROOT = Path(__file__).resolve().parents[1]
STATE_SRC = ROOT / "apps" / "houdini" / "grooming_points_state.py"

TOOLS = (pk.TOOL_SELECT, pk.TOOL_POINTS, pk.TOOL_DRAW)
STEPS = (pk.STEP_SELECT, pk.STEP_EDIT)


def _records():
    for tool, step, mode in itertools.product(TOOLS, STEPS, pk.MODES):
        rec = pk.ToolRecord()
        rec.tool, rec.step, rec.mode = tool, step, mode
        rec.lock_ids = [1, 2]
        yield rec


def _locks():
    return {1: {"name": "hair_bang_01", "edited": True, "count": 6, "count_set": None, "tilt": [0.0] * 6},
            2: {"name": "hair_bang_02", "edited": False, "count": 5, "count_set": None, "tilt": [0.0] * 5}}


def _picks():
    return pk.Picks(locks=[1, 2], handles={1: [0, 2]})


def _on_screen():
    """Every template the viewer can be showing: each of this state's, Paint's, and none."""
    shown = [None, bk.hud_template()]
    for rec in _records():
        t = pk.hud_template(rec.tool, rec.step, rec.mode)
        if t not in shown:
            shown.append(t)
    return shown


def test_every_value_sent_has_a_row_on_screen_whatever_was_shown_before():
    for screen in _on_screen():
        for rec in _records():
            values = pk.hud_values(rec, _locks(), _picks())
            values.update({"width": "x1.20", "thick": "x0.80", "tilt": "+35 deg"})   # show()'s drag previews
            send, kept = pk.hud_send(screen, rec, values)
            now = send if send is not None else screen
            assert now == pk.hud_template(rec.tool, rec.step, rec.mode)
            extra = set(kept) - pk.hud_ids(now)
            assert not extra, (rec.as_dict(), sorted(extra))


def test_the_template_is_sent_again_only_when_it_changed():
    for rec in _records():
        want = pk.hud_template(rec.tool, rec.step, rec.mode)
        assert pk.hud_send(want, rec, {})[0] is None
        assert pk.hud_send(bk.hud_template(), rec, {})[0] == want
        assert pk.hud_send(None, rec, {})[0] == want


def test_the_locks_case_the_user_hit():
    """Draw lock's rows on screen (no 'locks' row) while the record is back on Edit points: the old show() sent
    'locks' and Houdini raised in panels.set."""
    rec = pk.ToolRecord()
    rec.tool, rec.step = pk.TOOL_POINTS, pk.STEP_SELECT
    draw = pk.hud_template(pk.TOOL_DRAW)
    assert "locks" not in pk.hud_ids(draw)
    send, kept = pk.hud_send(draw, rec, pk.hud_values(rec, _locks(), _picks()))
    assert send is not None and "locks" in pk.hud_ids(send) and "locks" in kept


def test_every_row_with_a_value_gets_one():
    """Filtering must not hide a value: each row of a template that shows a value is in the record's values."""
    for rec in _records():
        rows = pk.hud_template(rec.tool, rec.step, rec.mode)["rows"]
        want = {r["id"] for r in rows if "id" in r and "value" in r}
        values = pk.hud_values(rec, _locks(), _picks())
        assert want <= set(values), (rec.as_dict(), sorted(want - set(values)))


def _body(src: str, name: str) -> str:
    m = re.search(rf"\n    def {name}\(self[^\n]*\n(.*?)(?=\n    def |\nclass |\Z)", src, re.S)
    assert m, name
    return m.group(1)


def test_the_state_sends_values_only_through_hud_send():
    src = STATE_SRC.read_text(encoding="utf-8")
    assert src.count("hudInfo(values=") == 1
    send = _body(src, "_hud_send")              # show() and the Cap tool's rows (D2) both go through it
    assert "self._hud_send(" in _body(src, "show") and "self._hud_send(" in _body(src, "_show_cap")
    assert "pk.hud_plan(" in send
    assert send.index("pk.hud_plan(") < send.index("hudInfo(values=")
    assert send.index("hudInfo(template=") < send.index("hudInfo(values=")   # the template the record needs first
    tpl = _body(src, "_hud_template")
    assert "self._hud_sent" in tpl
    assert tpl.index("self._viewer_state() != STATE") < tpl.index("hudInfo(template=")
    opened = _body(src, "_open")                # entering: another state (Paint) may have put its own rows up
    assert opened.index("self._hud_sent = None") < opened.index("self._hud_template()")
    assert "self._hud_sent = None" in _body(src, "__init__")


class FakeViewer:
    """Houdini's viewer HUD as the user's traceback shows it (hutil panels.set): the rows are the last template sent
    while the viewer ran a state, another state's rows replace them, and a value for an id not on screen raises."""

    def __init__(self):
        self.state = "sopview"
        self.rows: set = set()
        self.sent = []

    def currentState(self):
        return self.state

    def switch(self, state, rows=()):
        self.state, self.rows = state, set(rows)

    def hudInfo(self, template=None, values=None):
        if template is not None:
            self.rows = pk.hud_ids(template)
        if values is not None:
            for k in values:
                if k not in self.rows:
                    raise KeyError(k)
            self.sent.append(dict(values))


def _show(viewer, on_screen, rec):
    """`show`'s HUD part: pk.hud_plan, then the template, then the values."""
    values = pk.hud_values(rec, _locks(), _picks())
    template, values, on_screen = pk.hud_plan(viewer.currentState(), OURS, on_screen, rec, values)
    if template is not None:
        viewer.hudInfo(template=template)
    if values is not None:
        viewer.hudInfo(values=values)
    return on_screen


OURS = "mono::grooming::0.1"


def test_the_viewer_back_in_sopview_gets_no_values_the_user_case():
    """The user's test (2026-12-09): Edit points on hair_bang_01, the viewer back in sopview (its own empty HUD)
    while the module still held the state; each show sent 'locks' there and Houdini raised KeyError 'locks'."""
    rec = pk.ToolRecord()
    rec.tool, rec.step, rec.mode = pk.TOOL_POINTS, pk.STEP_EDIT, "move"
    rec.lock_ids = [1]
    v = FakeViewer()
    v.switch(OURS)
    shown = _show(v, None, rec)                 # entered: the Edit rows, then their values
    assert "locks" in v.rows and v.sent
    v.switch("sopview", rows=())                # Houdini left the state without onExit
    n = len(v.sent)
    for _ in range(3):
        shown = _show(v, shown, rec)            # no KeyError, nothing sent to sopview's HUD
    assert len(v.sent) == n and shown is None
    v.switch(OURS)                              # back (Enter): the template goes up again before the values
    shown = _show(v, shown, rec)
    assert len(v.sent) == n + 1 and shown == pk.hud_template(rec.tool, rec.step, rec.mode)


def test_any_state_switch_never_raises():
    """From every template on screen, through other states and back, for every record: no value without its row."""
    others = [("sopview", ()), ("select", ()), ("paint", pk.hud_ids(bk.hud_template()))]
    for rec in _records():
        v = FakeViewer()
        shown = None
        for state, rows in [(OURS, ())] + others + [(OURS, ())]:
            v.switch(state, rows)
            shown = _show(v, shown, rec)
            shown = _show(v, shown, rec)


def test_the_shell_tools_rows_go_up_through_hud_plan():
    """D2 rule, L2's Shell tool (lead 105, 2026-12-12): its hint box replaces Edit points' and its values keep to its
    own ids."""
    from tools.fx.grooming import loft_tool as lt
    rec = pk.ToolRecord()
    rec.tool, rec.step = pk.TOOL_SELECT, pk.STEP_SELECT
    cap = lt.hud_template("edit")
    values = {"shell": "Cap 1", "pick": "none", "locks": "x"}
    template, kept, on_screen = pk.hud_plan("mono_grooming_points", "mono_grooming_points",
                                            pk.hud_template(rec.tool, rec.step), rec, values, cap)
    assert template == cap and on_screen == cap and "locks" not in kept and kept["shell"] == "Cap 1"
    assert pk.hud_plan("mono_grooming_points", "mono_grooming_points", cap, rec, values, cap)[0] is None
