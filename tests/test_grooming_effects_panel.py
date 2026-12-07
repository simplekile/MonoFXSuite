"""MONO Grooming panel, the effects stack (v0.3 B3): the controller's effect commands through the REAL adapter
functions of `apps/houdini/grooming_effects.py` on a fake node (its write patched to record the undo step), the
Effects tab in the Qt panel offscreen, and the 400 px Edit points case. No Houdini."""

from __future__ import annotations

import contextlib
import json

import pytest

from apps.houdini import grooming_effects as GE
from tools.fx.grooming import config
from tools.fx.grooming import controller as ctl
from tools.fx.grooming import effects as fx
from tools.fx.grooming import model
from tools.fx.grooming import spine as S
from tools.fx.grooming.effects_panel import SEL_EFFECT, SEL_EFFECT_MASK

from test_grooming_controller import RecordingView, app, prefs  # noqa: F401  (pytest fixtures)
from test_grooming_spine_panel import SpineAdapter, _keys_hooks, _state_module  # noqa: F401


class _Parm:
    def __init__(self, get, put):
        self._get, self._put = get, put

    def unexpandedString(self):  # noqa: N802
        return self._get()

    def eval(self):
        return self._get()

    def set(self, value):
        self._put(value)


class EffectsNode:
    """A node whose `groom_data` parm is the adapter's text; `view_parms`: the HDA has B2's view-state parms."""

    def __init__(self, adapter, view_parms: bool = False) -> None:
        self.adapter = adapter
        self.view_parms = view_parms
        self.values = {"fx_solo": "", GE.EFFECT_VIEW_PARM: -1}

    def path(self) -> str:
        return "/obj/char_Helen/mono_grooming1"

    def parm(self, name):
        if name == config.DATA_PARM:
            return _Parm(lambda: self.adapter.text, lambda v: setattr(self.adapter, "text", v))
        if self.view_parms and name in self.values:
            return _Parm(lambda: self.values[name], lambda v: self.values.__setitem__(name, v))
        return None


class _MaskData:
    def __init__(self):
        self.dropped = []

    def drop(self, i):
        self.dropped.append(i)


class EffectsAdapter(SpineAdapter):
    """SpineAdapter + the effects_* functions: the real ones, with grooming_masks' write recorded as one step."""

    def __init__(self, view_parms: bool = False) -> None:
        super().__init__()
        self.node = EffectsNode(self, view_parms)
        self.mask_data = _MaskData()
        GE._VIEW.clear()

    @contextlib.contextmanager
    def _real(self):
        saved = GE._write, GE._masks
        adapter = self

        def write(node, key, data, what="", md=None):
            adapter.text = data.to_json()
            label = config.UNDO_EFFECT[key] + (f": {what}" if what else "")
            adapter.calls.append(label)
            adapter.writes.append(label)
            if md is not None:
                adapter.mask_writes = getattr(adapter, "mask_writes", 0) + 1

        class _GM:
            UNDO_PREFIX = "MONO Grooming: "

            @staticmethod
            def read_masks(node):
                return adapter.mask_data
        GE._write, GE._masks = write, lambda: _GM
        try:
            yield
        finally:
            GE._write, GE._masks = saved

    def _fx(self, _fn, *args, **kwargs):
        with self._real():
            return getattr(GE, _fn)(*args, **kwargs)

    def __getattr__(self, attr):
        if attr.startswith("effects_") and attr in GE.__all__:
            return lambda *a, **k: self._fx(attr, *a, **k)
        raise AttributeError(attr)

    def paint_enter(self, node, layer_id) -> bool:
        if self.read_data(node).mask(layer_id).kind not in model.PAINT_KINDS:
            raise ValueError("not a paint layer")
        self.painting = layer_id if self.has_viewer else None
        return self.has_viewer


@pytest.fixture(autouse=True)
def _influence_shown(monkeypatch):
    """These tests were written for Show influence, hidden until v0.3.1 (config.SHOW_INFLUENCE, the user 2026-12-04):
    the code stays, so they run with it on; `test_show_influence_is_hidden_until_v031` checks it off."""
    monkeypatch.setattr(config, "SHOW_INFLUENCE", True)


@pytest.fixture
def env():
    adapter = EffectsAdapter()
    adapter.points_state = _state_module()
    view = RecordingView()
    view.show_tools = lambda cells, strip: setattr(view, "tools", (cells, strip))
    view.show_effects = lambda rows, head: setattr(view, "effects", (rows, head))
    c = ctl.GroomController(adapter, view, adapter.node)
    return adapter, view, c


def _ids(view) -> list:
    return [r["id"] for r in view.effects[0]]


def _row(view, eid) -> dict:
    return next(r for r in view.effects[0] if r["id"] == eid)


# ---------------------------------------------------------------------------
# The stack's rows
# ---------------------------------------------------------------------------
def test_a_new_stack_shows_the_base_rows_top_first_with_lock_tilt_as_a_divider(env) -> None:
    adapter, view, c = env
    rows, head = view.effects
    assert [r.get("effect") for r in rows] == ["frizz", "length", "tilt", "clump", "section"]
    assert rows[2]["kind"] == "divider"
    assert rows[-1]["pinned"] and all(r.get("chip") == "Settings" for r in rows if r["kind"] == SEL_EFFECT)
    assert head["count"] == 4 and head["addable"][0][0] == "clump"


def test_add_is_one_step_on_top_and_takes_the_lock_rows_selected(env) -> None:
    adapter, view, c = env
    c.select("group", ("back",))
    n = len(adapter.writes)
    eid = c.effects_add("curl")
    assert adapter.writes[n:] == ["MONO Grooming: Add effect: Curl"]
    assert _ids(view)[0] == eid and c.selection == (SEL_EFFECT, (eid,))
    e = c.data().effect(eid)
    assert (e.scope, e.group) == ("group", "back")
    assert "added on top" in view.messages[-1][0]


def test_the_effects_tab_dims_what_does_not_reach_the_selected_lock(env) -> None:
    adapter, view, c = env
    c.select("group", ("back",))
    eid = c.effects_add("kink")
    c.select("locks", (1,))           # fringe_01: Kink is scoped to Back
    assert _row(view, eid)["reach"] is False
    assert _row(view, config.EFFECT_BASE_IDS["clump"])["reach"] is True
    assert view.effects[1]["reach_name"] == "fringe_01"
    c.select(SEL_EFFECT, (eid,))     # picking an effect keeps the lock rows as the reach selection
    assert _row(view, eid)["reach"] is False and c.reach_from == ("locks", (1,))


def test_toggle_opacity_and_rename_are_one_step_each_and_unchanged_writes_nothing(env) -> None:
    adapter, view, c = env
    eid = c.effects_add("bend")
    n = len(adapter.writes)
    assert c.effects_toggle(eid)
    assert c.effects_set(eid, opacity=0.6)
    assert c.rename_effect(eid, "Droop")
    assert adapter.writes[n:] == ["MONO Grooming: Effect on / off: Bend", "MONO Grooming: Effect settings: Bend",
                                  "MONO Grooming: Rename effect: Droop"]
    assert not c.effects_set(eid, opacity=0.6)                 # the same value: no step
    assert not c.rename_effect(eid, "  ")                      # no name: refused, no step
    assert len(adapter.writes) == n + 3
    r = _row(view, eid)
    assert (r["on"], r["opacity"], r["name"]) == (False, 60, "Droop")


def test_parameters_spread_and_clump_levels_go_through_one_step(env) -> None:
    adapter, view, c = env
    eid = c.effects_add("curl")
    n = len(adapter.writes)
    c.effects_set_param(eid, "turns_per_cm", 0.25)
    c.effects_set_param(eid, "seed", 12.4)
    c.effects_set_param(eid, "direction", "axis")
    e = c.data().effect(eid)
    assert (e.params["turns_per_cm"], e.seed, e.params["direction"]) == (0.25, 12, "axis")
    assert len(adapter.writes) == n + 3
    cl = c.effects_add("clump")
    c.effects_set_param(cl, "levels", 2)
    c.effects_set_param(cl, "levels/1/tightness", 0.9)
    lv = c.data().effect(cl).params["levels"]
    assert len(lv) == 2 and lv[1]["tightness"] == 0.9 and abs(lv[1]["size"] - lv[0]["size"] / 2) < 1e-9


def test_dense_curl_warns_on_its_row_and_shows_the_cost_bar(env) -> None:
    adapter, view, c = env
    eid = c.effects_add("curl")
    assert not _row(view, eid)["warn"]
    c.effects_set_param(eid, "turns_per_cm", 0.6)
    assert "Dense curl" in _row(view, eid)["warn"]
    props = c.properties()
    cost = next(p for p in props["params"] if p["type"] == "cost")
    assert cost["over"] and cost["ratio"] > config.CURL_TARGET_POINTS_X and "not refused" in cost["text"]
    assert cost["estimated"]   # the fake has no geo_stats: points a strand estimated, and said so


def test_drag_order_section_pinned_and_lock_tilt_moves_like_any_row(env) -> None:
    adapter, view, c = env
    a = c.effects_add("curl")
    b = c.effects_add("kink")
    assert _ids(view)[:2] == [b, a]
    n = len(adapter.writes)
    assert c.effects_move(a, len(c.data().effects) - 1)       # to the top
    assert _ids(view)[:2] == [a, b] and adapter.writes[n:] == ["MONO Grooming: Move effect: Curl"]
    assert c.effects_move(a, 0)                                # asked under Section: lands just above it
    assert [e.kind for e in c.data().effects][:2] == ["section", "curl"]
    assert not c.effects_move(config.EFFECT_BASE_IDS["section"], 3)
    assert "stays at the bottom" in view.messages[-1][0]
    assert c.effects_move(config.EFFECT_BASE_IDS["tilt"], len(c.data().effects) - 1)   # the divider moves too
    assert view.effects[0][0]["kind"] == "divider"


def test_delete_refuses_a_base_effect_and_takes_an_effect_with_its_masks_in_one_step(env) -> None:
    adapter, view, c = env
    n = len(adapter.writes)
    c.select(SEL_EFFECT, (config.EFFECT_BASE_IDS["clump"],))
    assert not c.effects_remove()
    assert len(adapter.writes) == n and "base effect" in view.messages[-1][0]
    eid = c.effects_add("frizz")
    mid = c.effects_mask_add("paint", eid)
    assert c.selection == (SEL_EFFECT_MASK, (mid,)) and _row(view, eid)["masks"][0]["id"] == mid
    c.select(SEL_EFFECT, (eid,))
    n = len(adapter.writes)
    assert c.effects_remove()
    assert adapter.writes[n:] == ["MONO Grooming: Delete effect: Frizz 2"]
    assert adapter.mask_data.dropped == [mid] and c.data().mask(mid) is None


def test_mask_rows_blend_opacity_and_delete(env) -> None:
    adapter, view, c = env
    eid = c.effects_add("kink")
    paint = c.effects_mask_add("paint", eid)
    fill = c.effects_mask_add("fill", eid)
    masks = _row(view, eid)["masks"]
    assert [m["id"] for m in masks] == [fill, paint] and masks[0]["layer"] == "fill"
    c.effects_mask_set(fill, mode="multiply", opacity=0.5)
    m = c.data().mask(fill)
    assert (m.mode, m.opacity, m.kind) == ("multiply", 0.5, "effect_fill")
    props = c.properties()
    assert props["kind"] == SEL_EFFECT_MASK and props["layer"]["layer"] == "fill"
    assert c.effects_mask_remove(fill) and c.selection == (SEL_EFFECT, (eid,))


def test_paint_paints_an_effects_paint_mask_with_the_density_brush(env) -> None:
    adapter, view, c = env
    eid = c.effects_add("curl")
    fill = c.effects_mask_add("fill", eid)
    assert "fill mask" in c.paint_needs()
    paint = c.effects_mask_add("paint", eid)
    assert c.paint_needs() == ""
    assert c.paint_on() and adapter.painting == paint
    assert adapter.BRUSH["view"] == "layer"      # an effect's mask has no density result to show
    assert _row(view, eid)["masks"][0]["painting"]
    c.select(SEL_EFFECT, (eid,))                 # another row: Paint ends
    assert adapter.painting is None and fill is not None


def test_solo_and_color_by_influence_are_view_state_never_written(env) -> None:
    adapter, view, c = env
    eid = c.effects_add("curl")
    other = c.effects_add("kink")
    n = len(adapter.writes)
    assert c.effects_solo(eid)
    # as built (grooming_fx.solo_view, t113 should fix 2): the other ADDED effects stop, the base effects run
    assert c.solo_ids == (eid,) and _row(view, other)["soloed_out"]
    assert not _row(view, config.EFFECT_BASE_IDS["clump"])["soloed_out"]
    assert view.messages[-1][0].startswith("Solo: Curl; the other added effects stop, the base effects run.")
    c.select(SEL_EFFECT, (other,))
    # W1 (notes 3, 21): no note line above the On button; the subtitle says it, the sentence is its tooltip
    props = c.properties()
    assert props["notes"] == [] and props["subtitle"].endswith(", not soloed")
    assert props["subtitle_tip"].startswith("Not soloed: while an effect is soloed the other added effects stop; the"
                                            " base effects always run")
    c.select(SEL_EFFECT, (config.EFFECT_BASE_IDS["clump"],))
    assert "not soloed" not in c.properties()["subtitle"]
    assert "does not run solo yet" in view.messages[-1][0]       # no fx_solo parm here (B2's grooming_fx)
    c.select(SEL_EFFECT, (eid,))
    assert c.set_display(None, "influence") and c.influence_id == eid
    assert len(adapter.writes) == n and json.loads(adapter.text) == json.loads(adapter.text)
    assert c.properties()["influence_on"]
    assert c.set_display(None, "lock") and c.influence_id is None
    assert c.effects_solo_off() and c.solo_ids == ()
    assert len(adapter.writes) == n


def test_solo_reaches_the_node_when_its_hda_has_the_parm(monkeypatch) -> None:
    """Solo goes through B2's grooming_fx.set_solo / solo_ids (parm fx_solo, space-separated ids); faked here."""
    import sys
    import types
    fake = types.ModuleType("apps.houdini.grooming_fx")
    fake.SOLO_PARM = "fx_solo"
    fake.set_solo = lambda node, ids: node.parm("fx_solo").set(" ".join(str(i) for i in sorted(set(ids))))
    fake.solo_ids = lambda node: tuple(int(t) for t in node.parm("fx_solo").unexpandedString().split())
    monkeypatch.setitem(sys.modules, "apps.houdini.grooming_fx", fake)
    import apps.houdini as pkg
    monkeypatch.setattr(pkg, "grooming_fx", fake, raising=False)
    adapter = EffectsAdapter(view_parms=True)
    view = RecordingView()
    view.show_effects = lambda rows, head: None
    c = ctl.GroomController(adapter, view, adapter.node)
    eid = c.effects_add("kink")
    assert c.effects_solo(eid, only=True)
    assert adapter.node.values["fx_solo"] == f"{eid}"
    assert "does not run" not in view.messages[-1][0]
    c.set_influence(eid)
    assert adapter.node.values[GE.EFFECT_VIEW_PARM] == eid
    c.effects_view_state()
    assert c.solo_ids == (eid,) and c.influence_id == eid


# ---------------------------------------------------------------------------
# Section shape
# ---------------------------------------------------------------------------
def test_section_edits_the_lock_rows_selected_one_step_each(env) -> None:
    adapter, view, c = env
    c.select("group", ("back",))
    c.select(SEL_EFFECT, (config.EFFECT_BASE_IDS["section"],))
    s = c.properties()["section"]
    assert (s["target"], s["target_name"], s["source"]) == ("group", "Back", "tool default")
    n = len(adapter.writes)
    assert c.section_preset("star")
    assert adapter.writes[n:] == ["MONO Grooming: Section shape"]
    data = c.data()
    assert data.group("back").overrides[model.SECTION_SETTING]["keys"][0]["shape"] == "star"
    assert data.resolve_section(3)["keys"][0]["shape"] == "star"           # a lock of Back
    assert data.resolve_section(1)["keys"][0]["shape"] == "auto"           # Fringe untouched
    assert c.section_add_key() and len(c.properties()["section"]["keys"]) == 2
    assert c.section_set_key(1, aspect=0.3)
    assert c.section_override(True) and c.data().group("back").overrides["section"]["override_mesh"]
    assert c.properties()["section"]["own"]
    assert c.section_reset() and model.SECTION_SETTING not in c.data().group("back").overrides


def test_drawn_makes_the_outline_and_points_the_key_at_it_in_one_step(env) -> None:
    adapter, view, c = env
    c.select(SEL_EFFECT, (config.EFFECT_BASE_IDS["section"],))   # nothing selected on Locks: All locks
    c.section_preset("star")
    n = len(adapter.writes)
    assert c.section_preset("drawn")
    assert len(adapter.writes) == n + 1
    data = c.data()
    sid = data.sections[0].id
    assert data.defaults["section"]["keys"][0]["shape"] == f"section:{sid}"
    s = c.properties()["section"]
    assert s["drawn_id"] == sid and len(s["outline"]) == 16 and not s["problem"]
    pts = [list(p) for p in s["outline"]]
    pts[0] = [0.9, 0.2]
    assert c.section_set_points(pts, 0)
    assert c.data().sections[0].points[0] == [0.9, 0.2]
    n = len(adapter.writes)
    bad = [list(p) for p in pts]
    bad[4] = [-0.5, -0.9]      # past the centre: not star-shaped
    assert not c.section_set_points(bad, 4)
    assert len(adapter.writes) == n and "Not this outline" in view.messages[-1][0]
    assert not c.section_set_points(pts[:5], None)       # under 8 points
    assert len(adapter.writes) == n


def test_lock_properties_show_the_section_row_and_the_effects_on_the_lock(env) -> None:
    adapter, view, c = env
    c.select("group", ("back",))
    eid = c.effects_add("curl")
    c.effects_toggle(config.EFFECT_BASE_IDS["frizz"])
    c.select("locks", (1,))
    props = c.properties()
    assert props["section_row"]["text"] == "Today's" and props["section_row"]["source"] == "tool default"
    why = {r["name"]: r["why"] for r in props["effects_here"]}
    runs = {r["name"]: r["runs"] for r in props["effects_here"]}
    assert why["Curl"] == "not in its scope" and not runs["Curl"]
    assert why["Frizz"] == "off" and runs["Clump"]
    assert why["Lock tilt"] == "not tilted"
    assert why["Length"] == "its numbers move nothing here"      # Length x1: B2's network neither runs nor keys it
    # the count the Effects tab's dimming shows (W1, defect 4): Clump, Length and Section shape are in scope and on
    assert ("Effects", "3 reach it") in props["details"]
    c.section_open()
    assert c.selection == (SEL_EFFECT, (config.EFFECT_BASE_IDS["section"],))
    assert c.properties()["section"]["target_name"] == "fringe_01" and eid


def test_an_orphans_kept_settings_skip_its_section(env) -> None:
    adapter, view, c = env
    data = c.data()
    data.orphans.append(model.Orphan(id=9, name="gone", group="back",
                                     overrides={"frizz": 0.3, "section": fx.section_auto()}))
    adapter.text = data.to_json()
    c.refresh()
    c.select("orphan", (9,))
    kept = dict(c.properties()["measured"])["Kept settings"]
    assert kept == "Frizz 0.3, Section"


# ---------------------------------------------------------------------------
# The adapter functions on their own
# ---------------------------------------------------------------------------
def test_adapter_functions_one_step_each_and_refusals() -> None:
    adapter = EffectsAdapter()
    node = adapter.node
    eid = adapter.effects_add(node, "curl", None, "", scope="locks", locks=[3])
    assert adapter.writes == ["MONO Grooming: Add effect: Curl"]
    assert not adapter.effects_set(node, eid, opacity=1.0)
    assert not adapter.effects_move(node, eid, len(adapter.read_data(node).effects) - 1)   # already on top
    with pytest.raises(ValueError):
        adapter.effects_remove(node, config.EFFECT_BASE_IDS["clump"])
    with pytest.raises(ValueError):
        adapter.effects_section(node, "defaults", (), {"keys": "nonsense"})
    with pytest.raises(KeyError):
        adapter.effects_section(node, "defaults", (), {"keys": [{"u": 0, "shape": "section:77"}]})
    assert adapter.effects_section(node, "locks", [1, 2], {"keys": ["ellipse"]})
    assert not adapter.effects_section(node, "locks", [1, 2], {"keys": ["ellipse"]})
    assert len(adapter.writes) == 2
    assert not adapter.effects_solo(node, [eid]) and adapter.effects_solo_ids(node) == [eid]
    assert adapter.effects_network(node) == {"solo": False, "view": False}


# ---------------------------------------------------------------------------
# The Qt panel, offscreen
# ---------------------------------------------------------------------------
def _panel(app, width=1100, scale=None):
    from tools.fx.grooming import ui as U
    if scale is not None:
        U.houdini_scale = lambda: scale
    adapter = EffectsAdapter()
    adapter.points_state = _state_module()
    ui = U.GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(width, 900)
    ui.show()
    app.processEvents()
    return adapter, ui, c


def _guide_item(ui, kind, eid, owner=("defaults", "")):
    from tools.fx.grooming import ui_stack as ST
    return ui._rows.get(ST.stack_key(kind, eid, owner))


def test_panel_guide_stack_rows_properties_and_cells(app, prefs) -> None:
    """A5 (note 63): the stack is All locks' Guide stack in the tree; a new effect shows there selected."""
    adapter, ui, c = _panel(app)
    try:
        c.pick_cell("defaults", "", "guide")
        app.processEvents()
        assert ui._stack_cell == "guide" and ui._fx_tools["add"].isVisibleTo(ui)
        assert not ui._layer_tools["density"].isVisibleTo(ui)
        eid = c.effects_add("curl")
        app.processEvents()
        item = _guide_item(ui, SEL_EFFECT, eid)
        assert item is not None and item.isSelected()
        assert ui._props.get("kind") == SEL_EFFECT
        assert ui._color_combo.findData("influence") >= 0          # Color by offers "Influence: Curl"
        ui._fire("set_display", None, "influence")
        assert c.influence_id == eid and ui._color_combo.currentData() == "influence"
        ui._fire("select", SEL_EFFECT, (config.EFFECT_BASE_IDS["section"],))
        app.processEvents()
        assert ui._props["effect"] == "section"
        c.select("locks", (1,))
        app.processEvents()
        assert ui._props.get("kind") == "locks"
    finally:
        ui.close()


def test_panel_drop_index_maps_the_visual_slot_to_the_stack(app, prefs) -> None:
    from PySide6.QtCore import QPoint
    from tools.fx.grooming import ui_stack as ST
    adapter, ui, c = _panel(app)
    try:
        c.pick_cell("defaults", "", "guide")
        a = c.effects_add("curl")
        b = c.effects_add("kink")
        app.processEvents()
        tree = ui._tree
        ui._fire("select", SEL_EFFECT, (a,))
        app.processEvents()
        assert ST.dragged_effect(tree)["id"] == a
        top = tree.visualItemRect(_guide_item(ui, SEL_EFFECT, b)).top()
        n = len(c.data().effects)
        assert ST.plan_effect_drop(tree, QPoint(60, top + 1))[:2] == (a, n - 1)    # Curl dropped over Kink: to the top
        sec = tree.visualItemRect(_guide_item(ui, SEL_EFFECT, config.EFFECT_BASE_IDS["section"]))
        assert ST.plan_effect_drop(tree, QPoint(60, sec.bottom() - 1))[:2] == (a, 1)   # below Section: just above it
        order = [9, 8, 7, 6]   # top first
        assert ST.drop_index(order, 6, 9, True) == 3 and ST.drop_index(order, 9, 6, False) == 0
        assert ST.drop_index(order, 8, 8, True) is None
    finally:
        ui.close()


def test_panel_never_shows_the_tool_bar_or_the_strip(app, prefs) -> None:
    """W1 (P1 B): the tools run from the viewport's operation toolbar; the panel's Tool bar row and Edit points strip
    are gone at every width, the Tools menu says which tool is on."""
    from tools.fx.grooming import ui_menubar as MB
    for width in (400, 1100):
        adapter, ui, c = _panel(app, width=width)
        try:
            c.select_locks([1])
            ui.set_selection(c.selection)
            c.set_tool(S.TOOL_POINTS)
            for _ in range(3):
                app.processEvents()
            assert not ui._tool_bar.isVisible() and not ui._tool_line.isVisible() and not ui._tool_strip.isVisible()
            on = [a.text().split("\t")[0] for a in MB.fill(ui, "Tools").actions() if a.isChecked()]
            assert on == ["Edit points"]
            c.set_tool(S.TOOL_SELECT)
            for _ in range(3):
                app.processEvents()
            assert not ui._tool_bar.isVisible()
        finally:
            ui.close()


def test_clump_levels_that_do_not_get_smaller_are_said_not_refused(env) -> None:
    """B2 (t109): a level as large as the one it nests in gives fewer clump ids; the panel says so, the data keeps it."""
    adapter, view, c = env
    base = config.EFFECT_BASE_IDS["clump"]
    c.select(SEL_EFFECT, (base,))
    assert not any("not smaller" in p.get("text", "") for p in c.properties()["params"])
    c.effects_set_param(base, "levels", 2)                    # a new level: half the size, fine
    assert not any("not smaller" in p.get("text", "") for p in c.properties()["params"])
    big = c.data().effect(base).params["levels"][0]["size"] * 2
    c.effects_set_param(base, "levels/1/size", big)
    warns = [p["text"] for p in c.properties()["params"] if p["type"] == "warn"]
    assert any(t.startswith("Level 2") and "not smaller than level 1" in t for t in warns)
    assert c.data().effect(base).params["levels"][1]["size"] == big          # kept: said, never refused
    eid = c.effects_add("clump")                              # added on top: runs after the base Clump
    c.effects_set_param(eid, "levels/0/size", big * 4)
    warns = [p["text"] for p in c.properties()["params"] if p["type"] == "warn"]
    assert any("Clump's finest level" in t and "runs before it" in t for t in warns)


def test_a_clump_level_larger_than_its_locks_is_said(env) -> None:
    """t113 should fix 5: Clump levels of 90 cm on Helen (radius over every lock) made each lock one clump, unsaid."""
    adapter, view, c = env
    base = config.EFFECT_BASE_IDS["clump"]
    c.select(SEL_EFFECT, (base,))
    warns = [p["text"] for p in c.properties()["params"] if p["type"] == "warn"]
    assert not any("larger than" in t for t in warns)               # the default level fits the locks
    c.effects_set_param(base, "levels/0/size", 90.0 / max(c.unit_cm, 1e-9))
    warns = [p["text"] for p in c.properties()["params"] if p["type"] == "warn"]
    assert any(t.startswith("Level 1 (90.00 cm) is larger than 5 of its 5 locks") and "one clump" in t for t in warns)
    assert c.data().effect(base).params["levels"][0]["size"] * c.unit_cm == pytest.approx(90.0)   # said, not refused
    real = adapter.lock_infos(adapter.node)                        # larger than 2 of 5 locks: under half, not said
    for i in real:
        i.region_area_cm2 = 0.5 if i.id <= 2 else 30.0
    adapter.lock_infos = lambda node: real
    c.refresh()
    c.effects_set_param(base, "levels/0/size", 1.0 / max(c.unit_cm, 1e-9))
    assert not any("larger than" in p["text"] for p in c.properties()["params"] if p["type"] == "warn")
    c.effects_set_param(base, "levels/0/size", 5.0 / max(c.unit_cm, 1e-9))    # over all 5 (3.09 cm the largest)
    assert any("larger than 5 of its 5 locks (the largest is 3.09 cm" in p["text"] for p in c.properties()["params"]
               if p["type"] == "warn")


def test_the_setters_say_what_they_cleaned(env) -> None:
    """t113 nit 1: radius -2 became 0, NaN and "abc" the default 0.5, with no word. The adapter's answer and the result
    line say it now; a value kept as asked says nothing."""
    adapter, view, c = env
    node = adapter.node
    eid = adapter.effects_add(node, "curl", params={"radius_cm": -2.0})
    assert int(eid) == eid and eid.cleaned == ["params/radius_cm -2 -> 0"]
    got = adapter.effects_set(node, eid, params={"radius_cm": float("nan")})
    assert got and got == True and got.cleaned == ["params/radius_cm nan -> 0.5"]          # noqa: E712
    got = adapter.effects_set(node, eid, params={"radius_cm": "abc"})
    assert not got and got.cleaned == ["params/radius_cm 'abc' -> 0.5"]       # already the default: no step, but said
    got = adapter.effects_set(node, eid, opacity=0.4, params={"radius_cm": 0.7})
    assert got and got.cleaned == []
    m = adapter.effects_mask_add(node, eid, "fill", "", "normal", 1.5, 0.5)
    assert m.cleaned == ["opacity 1.5 -> 1"]
    n = len(adapter.writes)
    c.refresh()
    assert c.effects_set(eid, params={"radius_cm": -3.0})                # 0.7 -> 0: a step, and said
    assert "cleaned: radius cm -3 -> 0" in view.messages[-1][0] and "radius cm 0" in view.messages[-1][0]
    assert len(adapter.writes) == n + 1
    assert not c.effects_set(eid, params={"radius_cm": -1.0})            # stored 0 again: no step, still said
    assert view.messages[-1][0].endswith("nothing changed, cleaned: radius cm -1 -> 0")


def test_show_influence_is_hidden_until_v031(app, prefs, monkeypatch) -> None:
    """t113 should fix 1, the user's call (2026-12-04): the toggle, the row menu item and Color by's "Influence:" entry
    are hidden, and nothing can turn it on (so no amber "not drawn yet" line). The code and `effect_view` stay."""
    from pathlib import Path as _P
    from PySide6.QtWidgets import QToolButton as _TB
    from tools.fx.grooming import ui_effects as E
    monkeypatch.setattr(config, "SHOW_INFLUENCE", False)
    adapter, ui, c = _panel(app)
    try:
        eid = c.effects_add("curl")
        c.select(SEL_EFFECT, (eid,))
        app.processEvents()
        assert not [b for b in ui._props_widget.findChildren(_TB) if "influence" in b.text().lower()]
        assert ui._color_combo.findData("influence") < 0
        n = len(ui.messages) if hasattr(ui, "messages") else 0
        assert not c.set_influence(eid) and c.influence_id is None and not c.properties()["influence_on"]
        assert not c.set_display(None, "influence") and ui._color_combo.findData("influence") < 0
    finally:
        ui.close()
    from tools.fx.grooming import ui_stack as ST
    src = (_P(ST.__file__)).read_text(encoding="utf-8")
    menu = src[src.index("def menu("):]
    assert menu.index("if config.SHOW_INFLUENCE:") < menu.index('"Color by its influence"')


def test_selecting_a_row_keeps_its_item_so_a_drag_lands(app, prefs) -> None:
    """t110 GUI p05, kept for A5: a press selects the row; that changes only the tools, and the pressed item must not
    be rebuilt under the mouse, or a drag never starts."""
    adapter, ui, c = _panel(app)
    try:
        c.pick_cell("defaults", "", "guide")
        a = c.effects_add("curl")
        c.effects_add("kink")
        c.select(SEL_EFFECT, (config.EFFECT_BASE_IDS["frizz"],))
        app.processEvents()
        item = _guide_item(ui, SEL_EFFECT, a)
        ui._fire("select", SEL_EFFECT, (a,))          # what the press does
        app.processEvents()
        assert _guide_item(ui, SEL_EFFECT, a) is item and item.isSelected()
        assert ui._fx_tools["delete"].isEnabled()      # the tools still follow the selection
    finally:
        ui.close()


def test_back_from_influence_to_the_same_color_by_writes_no_display_step(env) -> None:
    """t110 GUI p08: Influence then "Color by lock" (what the node already had) wrote a "Display" undo step."""
    adapter, view, c = env
    eid = c.effects_add("curl")
    c.select(SEL_EFFECT, (eid,))
    view.set_display_state = lambda mode, color_by: setattr(view, "display_state", (mode, color_by))
    n = len(adapter.display)
    assert c.set_display(None, "influence") and c.influence_id == eid
    assert c.set_display(None, c.color_by) and c.influence_id is None
    assert len(adapter.display) == n                   # the adapter's set_display (an undo step) never ran
    assert c.set_display(None, "group") and len(adapter.display) == n + 1   # a real change still writes


def test_stack_rows_eye_rename_and_delete_in_the_tree(app, prefs) -> None:
    """A5: an effect's eye toggles it (Alt solos), F2 renames an added effect (a base one is not editable), Del
    deletes the selected effect."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from tools.fx.grooming import ui as U
    from tools.fx.grooming import ui_stack as ST
    adapter, ui, c = _panel(app)
    try:
        c.pick_cell("defaults", "", "guide")
        a = c.effects_add("curl")
        app.processEvents()
        tree = ui._tree
        item = _guide_item(ui, SEL_EFFECT, a)
        eye = tree.visualRect(tree.indexFromItem(item, U.COL_EYE)).center()
        ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(eye), QPointF(eye), Qt.MouseButton.LeftButton,
                         Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        assert ST.press(tree, ev)
        assert not c.data().effect(a).on
        item = _guide_item(ui, SEL_EFFECT, a)
        assert item.flags() & Qt.ItemFlag.ItemIsEditable
        base = _guide_item(ui, SEL_EFFECT, config.EFFECT_BASE_IDS["frizz"])
        assert not base.flags() & Qt.ItemFlag.ItemIsEditable
        item.setText(U.COL_NAME, "Tight curl")             # what F2 + Enter does
        app.processEvents()
        app.processEvents()
        assert c.data().effect(a).name == "Tight curl"
        c.select(SEL_EFFECT, (a,))
        assert ST.delete(ui)
        assert c.data().effect(a) is None
    finally:
        ui.close()
