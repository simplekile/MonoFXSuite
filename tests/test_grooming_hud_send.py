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
    show = _body(src, "show")
    assert "pk.hud_send(" in show
    assert show.index("pk.hud_send(") < show.index("hudInfo(values=")
    assert "hudInfo(template=" in show          # the template the record needs goes first
    tpl = _body(src, "_hud_template")
    assert "self._hud_sent" in tpl
    opened = _body(src, "_open")                # entering: another state (Paint) may have put its own rows up
    assert opened.index("self._hud_sent = None") < opened.index("self._hud_template()")
    assert "self._hud_sent = None" in _body(src, "__init__")
