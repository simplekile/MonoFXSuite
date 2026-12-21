"""MONO Grooming panel controller with a fake adapter (no Houdini): what each action writes, and shows."""

from __future__ import annotations

import os

import pytest

from tools.fx.grooming import controller as ctl
from tools.fx.grooming.logic import DetectReport, LockInfo, Match, PublishResult
from tools.fx.grooming.model import GroomData, Group, Lock, Orphan


class FakeNode:
    def path(self) -> str:
        return "/obj/char_Helen/mono_grooming1"


def _data() -> GroomData:
    return GroomData(
        asset="char_Helen",
        groups=[Group(id="fringe", name="Fringe", color=(0.9, 0.4, 0.4)), Group(id="back", name="Back")],
        locks=[
            Lock(id=1, name="fringe_01", group="fringe"),
            Lock(id=2, name="fringe_02", group="fringe", overrides={"width_mult": 0.8}),
            Lock(id=3, name="back_01", group="back", match="unsure"),
            Lock(id=4, name="back_02", group="back", match="new"),
        ],
        orphans=[Orphan(id=9, name="back_old", group="back", overrides={"depth_mult": 0.3})],
    )


class FakeAdapter:
    """The spec's Adapter API, storing groom_data as JSON like the parm does."""

    def __init__(self) -> None:
        self.node = FakeNode()
        self.text = _data().to_json()
        self.writes: list[str] = []
        self.viewport: list[int] = []
        self.selected: list[list[int]] = []
        self.display: list[tuple] = []
        self.report = DetectReport()
        self.publish_result = PublishResult(True, "", "v008", "")

    def find_nodes(self):
        return [self.node]

    def create_node(self, parent=None):
        return self.node

    def read_data(self, node) -> GroomData:
        return GroomData.from_json(self.text)

    def write_data(self, node, data: GroomData, label: str) -> None:
        self.text = data.to_json()
        self.writes.append(label)

    deform = (True, True)

    def deform_state(self, node):
        return self.deform

    def set_shot_deform(self, node, on) -> None:
        self.deform = (self.deform[0], bool(on))

    def set_drag_preview(self, node, ids, factor=1.0) -> None:
        self.light = sorted(ids) if ids else None
        self.drag_factor = factor

    # Houdini's undo, from the panel's Ctrl+Z
    undo_labels: list = []

    def undo(self, node, redo=False) -> str:
        if not self.undo_labels:
            return ""
        self.undone = ("redo" if redo else "undo", self.undo_labels[0])
        return self.undo_labels.pop(0)

    def write_data_live(self, node, data: GroomData) -> None:   # no undo step
        self.text = data.to_json()
        self.live = getattr(self, "live", 0) + 1

    def lock_infos(self, node):
        return [LockInfo(i, f"l{i}", "g", (0, 0, 0), 10.0, 1.5, 0.4, 0.2, 1000, 3.0) for i in (1, 2, 3, 4)]

    def detect(self, node) -> DetectReport:
        data = self.read_data(node)
        data.regions_stale = True
        self.text = data.to_json()
        self.writes.append("detect")   # the real adapter writes groom_data once (one undo step)
        return self.report

    def split_regions(self, node) -> None:
        data = self.read_data(node)
        data.regions_stale = False
        self.text = data.to_json()
        self.writes.append("split")

    def set_display(self, node, mode, color_by, preview) -> None:
        self.display.append((mode, color_by, preview))

    def selected_lock_ids(self, node):
        return list(self.viewport)

    def select_locks(self, node, ids) -> None:
        self.selected.append(list(ids))

    def publish(self, node, version):
        self.published_version = version
        return self.publish_result

    # session 009's isolate: a view state, not in groom_data
    isolated = None

    def set_isolate(self, node, ids) -> None:
        self.isolated = sorted(ids) if ids else None

    def isolate_ids(self, node):
        return self.isolated

    # locks drawn as strands: a view state like isolate
    strands = None

    def set_strands(self, node, ids) -> None:
        self.strands = ids if ids == "all" else (sorted(ids) if ids else None)

    def strand_ids(self, node):
        return self.strands or []

    # session 009's per-lock flags: one write, regions out of date
    def _flag(self, ids, field, value):
        data = self.read_data(self.node)
        changed = 0
        for lk in data.locks:
            if lk.id in ids and getattr(lk, field) != value:
                setattr(lk, field, value)
                changed += 1
        data.regions_stale = True
        self.write_data(self.node, data, field)
        return changed

    def set_root_flip(self, node, ids, flip):
        return self._flag(ids, "root_flip", flip)

    def set_excluded(self, node, ids, excluded):
        return self._flag(ids, "excluded", excluded)


class RecordingView:
    def __init__(self) -> None:
        self.messages: list[tuple[str, bool]] = []
        self.tree: list[dict] = []
        self.props: dict = {}
        self.selection = None
        self.stale = None
        self.version = None

    def show_node(self, path, asset):
        self.node = (path, asset)

    def show_tree(self, rows):
        self.tree = rows

    def set_selection(self, selection):
        self.selection = selection

    def show_properties(self, props):
        self.props = props

    def set_message(self, text, error=False):
        self.messages.append((text, error))

    def set_regions_stale(self, stale):
        self.stale = stale

    def set_display_state(self, mode, color_by):
        self.display_state = (mode, color_by)

    def set_publish_version(self, version, note):
        self.version = (version, note)

    isolate = ""
    publish_warning = ""
    deform_state = None

    def set_deform_state(self, wired, on):
        self.deform_state = (wired, on)

    def set_isolate(self, text):
        self.isolate = text

    strands = ""

    def set_strands(self, text):
        self.strands = text

    def set_publish_warning(self, text):
        self.publish_warning = text


@pytest.fixture
def env():
    adapter = FakeAdapter()
    view = RecordingView()
    c = ctl.GroomController(adapter, view, adapter.node)
    return adapter, view, c


def _setting(view: RecordingView, key: str) -> dict:
    return next(s for s in view.props["settings"] if s["key"] == key)


def test_lock_edit_is_one_write_with_the_lock_override(env) -> None:
    adapter, view, c = env
    c.select_locks([1])
    assert adapter.selected == [[1]]  # the viewport follows the panel
    c.set_value("density", 220.0)
    assert len(adapter.writes) == 1
    data = adapter.read_data(None)
    assert data.lock(1).overrides == {"density": 220.0}
    assert data.lock(2).overrides == {"width_mult": 0.8}  # other locks untouched
    s = _setting(view, "density")
    assert (s["value"], s["source"], s["resettable"]) == (220.0, "lock", True)


def test_edit_on_several_locks_is_one_write(env) -> None:
    adapter, _view, c = env
    c.select_locks([1, 3])
    c.set_value("depth_mult", 0.5)
    data = adapter.read_data(None)
    assert len(adapter.writes) == 1
    assert data.lock(1).overrides["depth_mult"] == data.lock(3).overrides["depth_mult"] == 0.5


def test_reset_removes_the_override(env) -> None:
    adapter, view, c = env
    c.select_locks([2])
    assert _setting(view, "width_mult")["source"] == "lock"
    c.reset_value("width_mult")
    assert adapter.read_data(None).lock(2).overrides == {}
    s = _setting(view, "width_mult")
    assert s["source"] == "builtin" and not s["resettable"]
    assert len(adapter.writes) == 1
    c.reset_value("width_mult")  # nothing to reset: no write
    assert len(adapter.writes) == 1


def test_group_edit_applies_to_its_locks(env) -> None:
    adapter, view, c = env
    c.select_group("fringe")
    assert sorted(adapter.selected[-1]) == [1, 2]
    c.set_value("width_mult", 0.2)
    data = adapter.read_data(None)
    assert len(adapter.writes) == 1
    assert data.group("fringe").overrides == {"width_mult": 0.2}
    assert data.resolve(1)["width_mult"] == 0.2 and data.source_of(1, "width_mult") == "group"
    assert data.resolve(2)["width_mult"] == 0.8  # its own override still wins
    assert data.resolve(3)["width_mult"] == 1.0  # other group: built-in
    assert _setting(view, "width_mult")["source"] == "group"


def test_defaults_edit_and_mixed_source(env) -> None:
    adapter, view, c = env
    c.select(ctl.SEL_DEFAULTS)
    c.set_value("twist_add", 1.3)
    assert adapter.read_data(None).defaults == {"twist_add": 1.3}
    c.select_locks([1, 2])
    assert _setting(view, "width_mult")["source"] == "mixed"
    assert _setting(view, "twist_add")["source"] == "defaults"


def test_tree_rows_badges_and_orphans(env) -> None:
    _adapter, view, _c = env
    kinds = [r["kind"] for r in view.tree]
    assert kinds == [ctl.SEL_DEFAULTS, ctl.SEL_GROUP, ctl.SEL_GROUP, ctl.ORPHANS_ROW]
    back = view.tree[2]
    assert {c["id"]: c["badges"] for c in back["children"]} == {3: ["unsure"], 4: ["new"]}
    assert set(back["badges"]) == {"unsure", "new"}
    assert view.tree[1]["children"][1]["badges"] == ["edited"]
    assert [o["id"] for o in view.tree[3]["children"]] == [9]


def test_visibility_display_and_colour_are_one_write_each(env) -> None:
    adapter, _view, c = env
    c.set_visible(ctl.SEL_LOCKS, [1, 2], False)
    c.set_row_display(ctl.SEL_GROUP, ["back"], "hair")
    c.set_group_color("back", (0.1, 0.2, 0.3))
    assert len(adapter.writes) == 3
    data = adapter.read_data(None)
    assert not data.lock(1).visible and not data.lock(2).visible and data.lock(3).visible
    assert data.group("back").display == "hair" and data.group("back").color == (0.1, 0.2, 0.3)
    c.set_row_display(ctl.SEL_GROUP, ["back"], None)
    assert adapter.read_data(None).group("back").display is None


def test_confirm_and_reassign_orphan(env) -> None:
    adapter, view, c = env
    c.confirm_matches([3])
    assert adapter.read_data(None).lock(3).match == "ok"
    c.reassign_orphan(9, 4)
    data = adapter.read_data(None)
    assert data.orphans == []
    # the lock keeps its own (hair-mesh) name, so the next Detect still matches it by name
    old_name = env[0].read_data(None).lock(4).name
    assert (data.lock(4).overrides, data.lock(4).match) == ({"depth_mult": 0.3}, "ok")
    assert data.lock(4).name != "back_old" and data.lock(4).name == old_name
    assert len(adapter.writes) == 2
    assert view.selection == (ctl.SEL_LOCKS, (4,))
    assert ctl.ORPHANS_ROW not in [r["kind"] for r in view.tree]


def test_reassigning_an_orphan_carries_the_density_layers_it_owned(env) -> None:
    # v0.2a: a layer owned by a lock follows it. The lock went missing (a hair mesh version dropped it) and
    # came back as a new lock: giving the missing lock's settings to it moves the layer's ownership too
    adapter, view, c = env
    data = adapter.read_data(None)
    mine = data.add_mask("Bare patch", kind="density", density=0.0, scope="locks", locks=[9])
    both = data.add_mask("Two locks", kind="density", density=80.0, scope="locks", locks=[9, 3])
    everyone = data.add_mask("All", kind="density", density=40.0)
    adapter.write_data(None, data, "layers")
    assert c.reassign_orphan(9, 4)
    data = adapter.read_data(None)
    assert data.mask(mine.id).locks == [4] and data.mask(both.id).locks == [3, 4]
    assert data.mask(everyone.id).locks == [] and data.mask(everyone.id).scope == "all"
    assert data.mask(mine.id).applies(4, data.lock(4).group) and not data.mask(mine.id).applies(9, "")
    assert data.lock(4).overrides == {"depth_mult": 0.3} and data.orphans == []
    assert "with its 2 density layers" in view.messages[-1][0]


def test_detect_report_is_shown(env) -> None:
    adapter, view, c = env
    adapter.report = DetectReport(
        matches=[Match(0, 1, "ok"), Match(1, 2, "ok"), Match(2, 3, "unsure"), Match(3, 10, "new")],
        orphaned=[9])
    c.detect()
    text, error = view.messages[-1]
    assert not error
    assert "4 locks" in text and "2 ok" in text and "1 to check" in text and "1 new" in text and "1 missing" in text
    assert "regions out of date" in text
    assert view.stale is True
    c.split_regions()
    assert view.stale is False


def test_detect_warns_about_roots_off_the_skin(env) -> None:
    adapter, view, c = env
    adapter.report = DetectReport(matches=[Match(0, 1, "ok")], floating=[("hair_base_08", 0.86), ("hair_base_11", 0.96)])
    c.detect()
    text, error = view.messages[-1]
    assert not error
    assert "2 lock roots off the skin" in text and "hair_base_11 1.0 cm, hair_base_08 0.9 cm" in text
    assert "Root to skin" in text


def test_publish_refusal_message_is_shown(env) -> None:
    adapter, view, c = env
    c.confirm_all()                                 # nothing at risk: Publish goes on at once
    adapter.publish_result = PublishResult(False, "", "v007", "v007 already exists; next free is v008")
    c.publish(" v007 ")
    assert adapter.published_version == "v007"
    text, error = view.messages[-1]
    assert error and "Not published" in text and "v008" in text
    c.publish("")
    assert adapter.published_version is None  # empty field: the adapter's default


def test_a_shots_node_never_publishes_the_asset(env) -> None:
    adapter, view, c = env
    adapter.publish_refusal = lambda node: "this node is char_Helen in shot sh025"
    assert c.publish("v007") is None and c.publish("v007") is None        # a second click does not go on either
    assert not hasattr(adapter, "published_version") or adapter.published_version != "v007"
    text, error = view.messages[-1]
    assert error and "sh025" in text


def test_failed_publish_proposes_the_next_free_version(env) -> None:
    adapter, view, c = env
    c.confirm_all()
    adapter.publish_context = lambda node: ("char_Helen_grooming_v007", ["v007"])
    adapter.publish_result = PublishResult(False, "", "v007", "Publish v007 failed, nothing written: the disk is full")
    c.publish("v007")
    text, error = view.messages[-1]
    assert error and "disk is full" in text
    assert view.version[0] == "v008"


def test_publish_version_prefilled_from_logic(env, monkeypatch) -> None:
    adapter, view, c = env
    adapter.publish_context = lambda node: ("char_Helen_grooming_v007", ["v007"])
    monkeypatch.setattr(ctl.logic, "publish_version", lambda scene, existing: ("v008", "v007 exists"))
    assert c.refresh_publish_version() == "v008"
    assert view.version == ("v008", "v007 exists")


def test_adapter_error_goes_to_the_message_line(env) -> None:
    adapter, view, c = env

    def broken(node):
        raise RuntimeError("hair mesh input is empty")

    adapter.detect = broken
    assert c.detect() is None
    assert view.messages[-1] == ("Detect locks failed: hair mesh input is empty", True)


def test_viewport_selection_and_outside_changes_are_polled(env) -> None:
    adapter, view, c = env
    adapter.viewport = [3, 4]
    c.poll()
    assert view.selection == (ctl.SEL_LOCKS, (3, 4))
    assert view.props["title"] == "2 locks"
    # Undo in Houdini changes the parm: the panel shows it on the next tick, without writing
    data = adapter.read_data(None)
    data.lock(1).name = "renamed"
    adapter.text = data.to_json()
    c.poll()
    assert view.tree[1]["children"][0]["name"] == "renamed"
    assert adapter.writes == []
    # The panel's own selection is not echoed back as a viewport change
    c.select_locks([1])
    adapter.viewport = [1]
    view.selection = None
    c.poll()
    assert view.selection is None


def test_display_mode_and_colour_by(env) -> None:
    adapter, view, c = env
    c.set_display("hair_preview", None)
    c.set_display(None, "group")
    assert adapter.display == [("hair_preview", "lock", 0.1), ("hair_preview", "group", 0.1)]
    assert view.display_state == ("hair_preview", "group")
    assert view.tree[1]["children"][0]["color"] == (0.9, 0.4, 0.4)  # coloured by its group now


def test_shelf_node_prefers_found_then_creates() -> None:
    adapter = FakeAdapter()
    assert ctl._shelf_node(adapter) is adapter.node
    created = FakeNode()
    adapter.find_nodes = lambda: []
    adapter.create_node = lambda parent=None: created
    assert ctl._shelf_node(adapter) is created


def test_several_locks_with_different_values_show_mixed(env) -> None:
    _adapter, view, c = env
    c.select_locks([1, 2])
    clump = _setting(view, "width_mult")
    assert clump["mixed"] and clump["source"] == "mixed"
    assert not _setting(view, "density")["mixed"]
    c.set_value("width_mult", 0.4)  # an edit sets all of them
    assert not _setting(view, "width_mult")["mixed"]


def test_measured_values_are_in_cm(env) -> None:
    _adapter, view, c = env
    c.unit_cm = 100.0  # scene in metres; FakeAdapter widths are 1.5 units
    c.select_locks([1])
    measured = dict(view.props["measured"])
    assert measured["Lock width"] == "150.0 cm" and measured["Length"] == "1000.0 cm"
    assert measured["Twist"].endswith("°")


def test_hidden_group_dims_its_locks_and_keeps_their_state(env) -> None:
    adapter, view, c = env
    c.set_visible(ctl.SEL_GROUP, ["fringe"], False)
    fringe = view.tree[1]
    assert fringe["visible"] is False
    assert all(ch["hidden_by_group"] and ch["visible"] for ch in fringe["children"])
    assert not any(ch["hidden_by_group"] for ch in view.tree[2]["children"])
    c.set_visible(ctl.SEL_GROUP, ["fringe"], True)
    assert adapter.read_data(None).lock(1).visible  # own state untouched


def test_isolate_selection_and_back(env) -> None:
    adapter, view, c = env
    c.toggle_isolate()  # nothing selected
    assert adapter.isolated is None and "select" in view.messages[-1][0]
    c.select_group("fringe")
    c.toggle_isolate()
    assert adapter.isolated == [1, 2]
    assert view.isolate.startswith("Isolated: Fringe")
    assert [ch["isolated_out"] for ch in view.tree[2]["children"]] == [True, True]
    assert adapter.writes == []  # a view state: no groom_data write, no undo step
    c.isolate_off()
    assert adapter.isolated is None and view.isolate == ""
    c.isolate_off()  # Esc when not isolated: nothing


def _with_focus(adapter, monkeypatch) -> list:
    calls: list = []
    monkeypatch.setattr(adapter, "set_focus", lambda node, ids: calls.append(sorted(ids) if ids else None),
                        raising=False)
    return calls


def test_the_view_follows_the_selection(env, monkeypatch) -> None:
    """Nothing to switch or remember: the locks being edited show their real strands, the others are
    see-through bands, nothing selected (or all of it) is the whole groom as strands."""
    adapter, view, c = env
    focus = _with_focus(adapter, monkeypatch)
    c.select_locks([1])
    assert adapter.strands == [1] and focus[-1] == [1]
    c.select_locks([3])                                 # the next lock: the first one is a band again
    assert adapter.strands == [3] and focus[-1] == [3]
    c.select_group("fringe")
    assert adapter.strands == [1, 2] and focus[-1] == [1, 2]
    c.select("none")
    assert adapter.strands == "all" and focus[-1] is None
    c.select(ctl.SEL_DEFAULTS)                          # All locks: the whole groom
    assert adapter.strands == "all" and focus[-1] is None
    assert adapter.writes == []                          # a view: no groom_data write, no undo step


def test_x_turns_the_xray_off_to_see_the_selection_in_the_real_groom(env, monkeypatch) -> None:
    adapter, view, c = env
    focus = _with_focus(adapter, monkeypatch)
    c.select_locks([1])
    assert c.toggle_xray() and not c.xray
    assert adapter.strands == "all" and focus[-1] is None and c.selection == (ctl.SEL_LOCKS, (1,))
    assert "X-ray off" in view.messages[-1][0]
    c.select_locks([2])                                 # stays off while you go on
    assert adapter.strands == "all"
    c.toggle_xray()
    assert adapter.strands == [2] and focus[-1] == [2]


def test_the_viewport_says_the_strands_are_narrowed_and_how_to_see_all(env, monkeypatch) -> None:
    """The user's pick 4 after the L1-L5 repro (2026-12-06): a picked lock shrinking read as hair vanishing, since the
    panel draws only the picked locks as strands. The Scene Viewer's prompt line says so, with the keys to show all,
    and is cleared when every lock is drawn again; the Anim line shares it."""
    adapter, view, c = env
    _with_focus(adapter, monkeypatch)
    prompts: list = []
    adapter.viewport_prompt = prompts.append
    c.select_locks([1])
    name = c.data().lock(1).name
    assert prompts[-1].startswith(f"Strands of {name} only, the other ") and "Esc or X in the panel" in prompts[-1]
    c.toggle_xray()                                     # X: the whole groom
    assert prompts[-1] == ""
    c.toggle_xray()
    assert "only" in prompts[-1]
    c.select("none")                                    # Esc in the panel deselects: the whole groom
    assert prompts[-1] == ""
    n = len(prompts)
    c.select("none")
    assert len(prompts) == n                            # nothing new to say: the line is not sent again


def test_any_number_of_selected_locks_shows_strands(env, monkeypatch) -> None:
    """A group of 21 and a group of 20 behave the same (there is no cap)."""
    adapter, view, c = env
    _with_focus(adapter, monkeypatch)
    c.select_locks([1, 2, 3])
    assert adapter.strands == [1, 2, 3]


def test_escape_leaves_isolate_then_the_selection(env, monkeypatch) -> None:
    adapter, view, c = env
    _with_focus(adapter, monkeypatch)
    c.select_locks([1, 2])
    c.toggle_isolate()
    assert c.escape() and adapter.isolated is None and c.selection == (ctl.SEL_LOCKS, (1, 2))
    assert c.escape() and c.selection == (ctl.SEL_NONE, ()) and adapter.strands == "all"
    assert not c.escape()                               # nothing left to leave


def test_a_change_and_its_cook_show_the_loading_line(env) -> None:
    adapter, view, c = env
    seen = []
    view.set_busy = lambda what: seen.append(what)
    adapter.cook_display = lambda node: seen.append("cook")
    c.select_locks([1])
    c.set_value("width_mult", 0.4)
    assert seen[-3:] == ["Lock width × on fringe_01", "cook", None]         # cooked inside, the line cleared after
    c.toggle_isolate()
    assert seen[seen.index("Isolate") + 1] == "cook" and seen[-1] is None


def test_publish_shows_the_loading_line_from_the_click(env) -> None:
    """t199 OL20: Publish arms the loading line before its checks (preflight, the warnings, the bones strip: 0.3-0.6 s
    before the export); a click that stops at a check clears it, and so does a check that raises."""
    adapter, view, c = env
    c.confirm_all()
    seen = []
    view.set_busy = lambda what: seen.append(what)
    adapter.cook_display = lambda node: seen.append("cook")
    adapter.preflight = lambda node: seen.append("preflight") or {}
    assert c.publish("v008") is not None
    assert seen == ["Publish", "preflight", "Publish", "cook", None]
    adapter.rig_review = lambda node: {"changed": True, "new": [(3, "back_01")]}
    del seen[:]
    assert c.publish("v009") is None                           # the bones strip first
    assert seen == ["Publish", "preflight", None]
    assert c.publish("v009") is not None and seen[-5:] == ["Publish", "preflight", "Publish", "cook", None]
    del adapter.rig_review
    c.set_visible(ctl.SEL_LOCKS, [3], False)
    del seen[:]
    assert c.publish("v010") is None and "hidden" in view.publish_warning   # the first click only warns
    assert seen == ["Publish", "preflight", None]
    adapter.preflight = lambda node: seen.append("preflight") or {"undetected": 2}
    del seen[:]
    assert c.publish("v010") is None and "2 pieces" in view.messages[-1][0]
    assert seen == ["Publish", "preflight", None]
    adapter.preflight = lambda node: seen.append("preflight") or {}

    def broken(data):
        raise RuntimeError("a check failed")

    c.publish_warning = broken
    del seen[:]
    with pytest.raises(RuntimeError):
        c.publish("v010")
    assert seen == ["Publish", "preflight", None]


def test_detect_keeps_the_loading_line_over_its_checks(env) -> None:
    """t199 OL20: Detect's checks after the cook (preflight, 0.2-0.4 s) run under the loading line too."""
    adapter, view, c = env
    seen = []
    view.set_busy = lambda what: seen.append(what)
    adapter.cook_display = lambda node: seen.append("cook")
    adapter.preflight = lambda node: seen.append("preflight") or {"warnings": ["the scalp is 3 cm across"]}
    adapter.report = DetectReport(matches=[Match(0, 1, "ok")])
    assert c.detect() is not None
    assert seen == ["Detect locks", "cook", None, "Detect locks", "preflight", None]
    assert view.messages[-1][1] and "Check: the scalp is 3 cm across" in view.messages[-1][0]


def test_isolate_selects_the_same_locks_again(env) -> None:
    """Isolating changes the output's prim numbers: the viewport selection follows the locks."""
    adapter, view, c = env
    c.select_locks([3])
    before = len(adapter.selected)
    c.toggle_isolate()
    assert len(adapter.selected) == before + 1 and adapter.selected[-1] == [3]
    c.isolate_off()
    assert len(adapter.selected) == before + 2 and adapter.selected[-1] == [3]


def test_poll_outside_houdini_runs_at_once() -> None:
    calls = []
    assert ctl._when_idle(lambda: calls.append(1))() is None and calls == [1]


def test_root_flip_and_exclude_reach_the_adapter_and_show_on_rows(env) -> None:
    adapter, view, c = env
    assert c.set_root_flip([1], True)
    assert c.set_excluded([1, 2], True)
    data = adapter.read_data(adapter.node)
    assert data.lock(1).root_flip and data.lock(1).excluded and data.lock(2).excluded
    rows = {ch["id"]: ch for g in view.tree if "children" in g for ch in g["children"]}
    assert rows[1]["root_flip"] and rows[1]["excluded"] and not rows[3]["excluded"]
    assert "Update regions" in view.messages[-1][0]
    assert not c.set_excluded([], True)          # nothing selected: nothing written


def test_exclude_says_whether_the_regions_were_updated(env) -> None:
    """075's check: Exclude always read "Regions are out of date" although the regions near the lock were split
    again; on a split made by an older rule the reason is that rule, not the lock's."""
    adapter, view, c = env
    real = adapter._flag

    def updated(ids, field, value, why=None):
        n = real(ids, field, value)
        data = adapter.read_data(adapter.node)
        data.regions_stale, data.stale_why = (why is not None), ([why] if why else [])
        adapter.write_data(adapter.node, data, field)
        return n
    adapter._flag = updated
    assert c.set_excluded([1], True)
    assert view.messages[-1][0].endswith("Regions updated")
    adapter._flag = lambda ids, f, v: updated(ids, f, v, "Regions were split by an older rule: Update regions")
    assert c.set_excluded([1], False)
    assert view.messages[-1][0].endswith("Regions were split by an older rule: Update regions")


def test_slider_drag_follows_live_and_is_one_undo_step(env) -> None:
    adapter, view, c = env
    adapter.deform = (True, False)             # Anim off: the drag is live
    c.select_locks([1])
    before = adapter.read_data(adapter.node).resolve(1)["density"]
    writes = len(adapter.writes)
    assert c.preview_value("density", 200.0) and c.preview_value("density", 260.0)
    assert adapter.read_data(adapter.node).lock(1).overrides["density"] == 260.0   # the viewport follows
    assert adapter.light == [1]                                                    # light while dragging
    assert len(adapter.writes) == writes and adapter.live == 2                     # no undo step yet
    c.set_value("density", 300.0)                                                  # the release
    assert len(adapter.writes) == writes + 1 and adapter.live == 3                 # origin back, then one step
    assert adapter.read_data(adapter.node).lock(1).overrides["density"] == 300.0
    assert before != 300.0
    assert adapter.light is None                                                   # full again after


def test_width_drag_is_drawn_light_and_writes_once_on_release(env) -> None:
    # t160: a Width / Depth drag writes and cooks nothing per tick; the adapter draws the locks scaled across
    adapter, view, c = env
    adapter.deform = (True, False)
    drawn = []
    adapter.drag_carry = lambda node, scale: drawn.append(None if scale is None else dict(scale)) or True
    c.select_locks([1])
    writes, live = len(adapter.writes), getattr(adapter, "live", 0)
    assert c.preview_value("width_mult", 1.5) and c.preview_value("width_mult", 2.0)
    assert drawn == [{1: (1.5, 1.0)}, {1: (2.0, 1.0)}]
    assert getattr(adapter, "live", 0) == live and len(adapter.writes) == writes     # nothing written
    assert getattr(adapter, "light", None) is None                                   # no lock regrown light
    c.set_value("width_mult", 2.0)                                                   # the release: one step
    assert drawn[-1] is None and len(adapter.writes) == writes + 1
    assert adapter.read_data(adapter.node).lock(1).overrides["width_mult"] == 2.0
    # without a viewer the adapter says no: the live write runs as before
    adapter.drag_carry = lambda node, scale: False
    assert c.preview_value("depth_mult", 1.2)
    assert adapter.read_data(adapter.node).lock(1).overrides["depth_mult"] == 1.2


def test_root_spread_drag_writes_nothing_until_release(env) -> None:
    adapter, view, c = env
    adapter.deform = (True, False)
    c.select_locks([1])
    text, writes = adapter.text, len(adapter.writes)
    assert c.preview_value("root_spread_cm", 0.5)
    assert adapter.text == text and len(adapter.writes) == writes
    c.set_value("root_spread_cm", 0.5)
    assert len(adapter.writes) == writes + 1


def test_slider_drag_with_anim_on_applies_on_release_and_poll_keeps_the_slider(env) -> None:
    adapter, view, c = env
    adapter.deform = (True, True)              # Anim on: a tick would deform the whole groom
    c.select_locks([1])
    assert not c.preview_value("density", 200.0)
    assert "applies when you let go" in view.messages[-1][0]
    adapter.deform = (True, False)
    c.preview_value("density", 210.0)          # a drag in progress...
    rebuilt = len(view.messages)
    tree_before = view.tree
    c.poll()                                   # ...the poll must not rebuild the panel under the mouse
    assert view.tree is tree_before
    c.set_value("density", 220.0)
    assert adapter.read_data(adapter.node).lock(1).overrides["density"] == 220.0


def test_shot_deform_toggle_turns_the_anim_off_for_fast_edits(env) -> None:
    adapter, view, c = env
    assert c.deform_state() == (True, True)
    assert c.set_shot_deform(False)
    assert adapter.deform == (True, False) and view.deform_state == (True, False)
    assert "edits are fast" in view.messages[-1][0]


def test_shot_deform_on_with_a_mismatched_anim_says_why_it_stays_at_rest(env) -> None:
    """t56: the HDA refused the deform (another point count) but only an inner node held the warning."""
    adapter, view, c = env
    c.set_shot_deform(False)
    adapter.deform_problem = lambda node: "Anim hair mesh: 196102 points, rest hair mesh 196202: no deform"
    assert c.set_shot_deform(True)
    text, error = view.messages[-1]
    assert "196102 points" in text and "stays at rest" in text and error is True
    adapter.deform_problem = lambda node: ""
    c.set_shot_deform(True)
    assert "follows the animated hair mesh" in view.messages[-1][0]


def test_shot_deform_on_with_a_point_that_is_not_finite_does_not_blame_the_point_order(env) -> None:
    """6f3f176 refuses a frame with an inf / NaN point: its own sentence, not the one about another point count."""
    adapter, view, c = env
    c.set_shot_deform(False)
    adapter.deform_problem = lambda node: "Anim hair mesh: 3 points not finite at this frame: no deform"
    assert c.set_shot_deform(True)
    text, error = view.messages[-1]
    assert "3 points not finite at this frame" in text and "stays at rest" in text and error is True
    assert "same order" not in text


def test_isolate_another_lock_while_isolated_switches_to_it(env) -> None:
    adapter, view, c = env
    c.select_locks([1, 2])
    c.toggle_isolate()
    assert adapter.isolated == [1, 2]
    c.select_locks([3])
    assert c.toggle_isolate()                     # no need to show everything first
    assert adapter.isolated == [3] and view.isolate.startswith("Isolated: back_01")
    assert c.toggle_isolate()                     # the same lock again: everything shown
    assert adapter.isolated is None


def test_focus_replaces_the_viewport_highlight(env, monkeypatch) -> None:
    """With focus the panel's selection keeps its colour in the viewport and the other locks go
    see-through; Houdini's selection highlight (which painted the lock over) is never set, and a pick
    in the viewport becomes the panel's selection and the focus."""
    adapter, view, c = env
    calls = []

    def set_focus(node, ids):
        calls.append(sorted(ids) if ids else None)
        adapter.viewport = []                      # the real one clears Houdini's highlight

    monkeypatch.setattr(adapter, "set_focus", set_focus, raising=False)
    c.select_locks([2])
    assert calls[-1] == [2] and adapter.selected == []
    c.select_group("back")
    assert calls[-1] == [3, 4]
    c.select("none")
    assert calls[-1] is None                       # nothing selected: every lock in its colour
    adapter.viewport = [1]                         # a pick in the viewport
    c.poll()
    assert c.selection == ("locks", (1,)) and calls[-1] == [1] and adapter.viewport == []
    c.poll()                                       # the cleared highlight is no new pick
    assert c.selection == ("locks", (1,))
    c.focus_off()
    assert calls[-1] is None


def test_focus_only_on_drawn_locks(env, monkeypatch) -> None:
    """A selected lock the viewport does not draw (its eye off, outside the isolate) takes no focus:
    focusing it would leave every drawn lock see-through and nothing solid on screen."""
    adapter, view, c = env
    calls = []
    monkeypatch.setattr(adapter, "set_focus", lambda node, ids: calls.append(sorted(ids) if ids else None),
                        raising=False)
    c.select_locks([1])
    c.toggle_isolate()
    c.select_locks([3])                            # outside the isolate
    assert calls[-1] is None and "outside the isolate" in view.messages[-1][0]
    c.toggle_isolate()                             # I on it: alone, so it is all there is to see
    assert adapter.isolated == [3] and calls[-1] is None and adapter.strands == "all"
    c.toggle_isolate()
    c.select_locks([2, 3])
    c.set_visible(ctl.SEL_LOCKS, [3], False)       # its eye off: focus keeps only what is drawn
    assert calls[-1] == [2]
    c.set_visible(ctl.SEL_LOCKS, [3], True)
    assert calls[-1] == [2, 3]
    c.set_visible(ctl.SEL_LOCKS, [2, 3], False)
    assert calls[-1] is None


def test_undo_from_the_panel_runs_houdinis_undo_and_shows_it(env) -> None:
    adapter, view, c = env
    adapter.undo_labels = ["MONO Grooming: Density on fringe_01"]
    assert c.undo()
    assert adapter.undone == ("undo", "MONO Grooming: Density on fringe_01")
    assert view.messages[-1][0] == "Undone: MONO Grooming: Density on fringe_01"
    assert not c.undo(redo=True) and view.messages[-1][0] == "Nothing to redo"


def test_a_drag_shows_the_real_strand_count_up_to_the_budget(env, monkeypatch) -> None:
    adapter, view, c = env
    adapter.deform = (True, False)
    c.select_locks([1])                            # 1000 strands (FakeAdapter.lock_infos)
    c.preview_value("width_mult", 0.5)
    assert adapter.light == [1] and adapter.drag_factor == 1.0
    c.set_value("width_mult", 0.5)
    monkeypatch.setattr(ctl.config, "DRAG_STRAND_BUDGET", 1500)
    monkeypatch.setattr(ctl.logic.config, "DRAG_STRAND_BUDGET", 1500)
    c.select_group("back")                         # 2 x 1000 strands, over the budget
    c.preview_value("width_mult", 0.6)
    assert adapter.drag_factor < 1.0 and "showing 1 in" in view.messages[-1][0]
    c.set_value("width_mult", 0.6)
    c.select_locks([1])
    c.preview_value("density", 300.0)              # density 150 -> 300 doubles its strands: 2000
    assert adapter.drag_factor < 1.0


def test_a_density_drag_parses_its_origin_once_a_tick(env, monkeypatch) -> None:
    """t199 OL13: a density tick's strands scale each lock by its density before the drag; that data is parsed once a
    tick, not once a lock (20 locks: 19.6 -> 1.4 ms), and not at all for another setting."""
    adapter, view, c = env
    data = c.data()                                # the tick's data: every lock at the slider's 300
    for lk in data.locks:
        lk.overrides["density"] = 300.0
    origin = c.data()                              # before the drag: back_01 100, back_02 200
    origin.lock(3).overrides["density"] = 100.0
    origin.lock(4).overrides["density"] = 200.0
    c._drag_origin = origin.to_json()
    parsed = []
    real = GroomData.from_json.__func__
    monkeypatch.setattr(GroomData, "from_json", classmethod(lambda cls, *a, **k: parsed.append(1) or real(cls, *a, **k)))
    assert c._drag_strands(data, [3, 4], "density", 300.0) == 1000 * 300 / 100 + 1000 * 300 / 200
    assert len(parsed) == 1
    assert c._drag_strands(data, [1, 2, 3, 4], "width_mult", 0.5) == 4000 and len(parsed) == 1
    c._drag_origin = None                          # no drag origin: the data's own density
    assert c._drag_strands(data, [3, 4], "density", 300.0) == 2000 and len(parsed) == 1


def test_drag_factor_snaps_to_steps() -> None:
    from tools.fx.grooming import logic
    assert logic.drag_factor(5000, 10000) == 1.0
    f = logic.drag_factor(30000, 10000)
    assert f <= 1 / 3 and abs(f - 0.8 ** 5) < 1e-9
    assert logic.drag_factor(30500, 10000) == f    # a nearby count reuses the same factor (cache key)


def test_isolate_without_adapter_support_says_so(env) -> None:
    adapter, view, c = env
    del FakeAdapter.set_isolate
    try:
        c.select_locks([1])
        assert not c.toggle_isolate()
        assert view.messages[-1][1]
    finally:
        FakeAdapter.set_isolate = lambda self, node, ids: setattr(self, "isolated", sorted(ids) if ids else None)


def test_publish_warns_about_hidden_and_isolated_then_second_click_goes(env) -> None:
    adapter, view, c = env
    adapter.published_version = "untouched"
    c.set_visible(ctl.SEL_LOCKS, [3], False)
    c.set_visible(ctl.SEL_GROUP, ["fringe"], False)
    assert c.publish("v008") is None
    assert adapter.published_version == "untouched"
    assert "3 hidden locks" in view.publish_warning and "back_01" in view.publish_warning
    assert c.publish("v008") is not None  # second click with the same hidden locks
    assert adapter.published_version == "v008" and view.publish_warning == ""
    # A change in what is hidden asks again
    c.set_visible(ctl.SEL_LOCKS, [4], False)
    adapter.published_version = "untouched"
    c.publish("v009")
    assert adapter.published_version == "untouched"
    c.set_visible(ctl.SEL_LOCKS, [3, 4], True)  # the warning goes when what it named changes
    assert view.publish_warning == ""
    c.set_visible(ctl.SEL_GROUP, ["fringe"], True)
    c.select_locks([1])
    c.toggle_isolate()
    c.publish("v009")
    assert adapter.published_version == "untouched" and "isolated" in view.publish_warning


def test_nothing_hidden_publishes_at_once(env) -> None:
    adapter, view, c = env
    c.confirm_all()
    c.publish("v008")
    assert adapter.published_version == "v008" and view.publish_warning == ""


def test_publish_warns_about_locks_to_check_new_and_stale_regions_and_refuses_undetected(env) -> None:
    """Review t48 P1-1: what would publish wrong without a word."""
    adapter, view, c = env
    c.publish("v008")                               # back_01 to check, back_02 new while back_old is missing
    assert getattr(adapter, "published_version", None) is None
    assert "to check (back_01)" in view.publish_warning and "new while 1 missing" in view.publish_warning
    c.publish("v008")                               # the same risks: the second click goes on
    assert adapter.published_version == "v008"
    adapter.preflight = lambda node: {"undetected": 2, "warnings": []}
    adapter.published_version = None
    c.publish("v009")
    assert adapter.published_version is None and "2 pieces of the hair mesh are not detected" in view.messages[-1][0]


def test_drop_reorders_and_moves_locks_between_groups(env) -> None:
    adapter, view, c = env
    L, G = ctl.SEL_LOCKS, ctl.SEL_GROUP
    # reorder inside a group: fringe_02 above fringe_01
    assert c.drop([(L, 2)], (L, 1), ctl.DROP_ABOVE)
    data = adapter.read_data(None)
    assert [lk.id for lk in data.locks if lk.group == "fringe"] == [2, 1]
    assert not data.regions_stale and "Reordered" in view.messages[-1][0]
    # two locks into Back, which sets Lock width × 0.5: fringe_01 takes it, fringe_02 keeps its own 0.8
    c.select_group("back")
    c.set_value("width_mult", 0.5)
    c.select_locks([1, 2])
    writes = len(adapter.writes)
    assert c.drop([(L, 1), (L, 2)], (G, "back"), ctl.DROP_ON)
    assert len(adapter.writes) == writes + 1  # one undo step
    data = adapter.read_data(None)
    assert [lk.id for lk in data.locks if lk.group == "back"] == [3, 4, 2, 1]
    assert data.resolve(2)["width_mult"] == 0.8 and data.resolve(1)["width_mult"] == 0.5
    assert data.regions_stale
    text = view.messages[-1][0]
    assert "Moved 2 locks to Back" in text and "Lock width" in text and "regions out of date" in text
    assert view.selection == (L, (1, 2))
    # just below a group row: first in it
    assert c.drop([(L, 4)], (G, "fringe"), ctl.DROP_BELOW)
    assert adapter.read_data(None).lock(4).group == "fringe"


def test_drop_moves_groups_and_refuses_what_makes_no_sense(env) -> None:
    adapter, view, c = env
    L, G, D = ctl.SEL_LOCKS, ctl.SEL_GROUP, ctl.SEL_DEFAULTS
    assert c.drop([(G, "back")], (G, "fringe"), ctl.DROP_ABOVE)
    assert [g.id for g in adapter.read_data(None).groups] == ["back", "fringe"]
    writes = len(adapter.writes)
    refused = {
        "defaults": c.plan_drop([(L, 1)], (D, ""), ctl.DROP_ON),
        "itself": c.plan_drop([(L, 1)], (L, 1), ctl.DROP_ON),
        "group into group": c.plan_drop([(G, "back")], (G, "fringe"), ctl.DROP_ON),
        "group onto a lock": c.plan_drop([(G, "back")], (L, 1), ctl.DROP_BELOW),
        "group onto itself": c.plan_drop([(G, "back")], (G, "back"), ctl.DROP_BELOW),
        "mixed drag": c.plan_drop([(G, "back"), (L, 1)], (G, "fringe"), ctl.DROP_ON),
        "orphan": c.plan_drop([(ctl.SEL_ORPHAN, 9)], (G, "fringe"), ctl.DROP_ON),
        "into orphans": c.plan_drop([(L, 1)], (ctl.ORPHANS_ROW, ctl.ORPHANS_ROW), ctl.DROP_ON),
        "above defaults": c.plan_drop([(G, "back")], (D, ""), ctl.DROP_ABOVE),
    }
    assert all(isinstance(r, str) for r in refused.values()), refused
    assert not c.drop([(L, 1)], (D, ""), ctl.DROP_ON)
    assert "Not moved" in view.messages[-1][0]
    assert len(adapter.writes) == writes  # never half applied


# ---------------------------------------------------------------------------
# The Qt panel, offscreen
# ---------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    from tools.fx.grooming import ui as ui_mod
    monkeypatch.setattr(ui_mod, "PREFS_PATH", str(tmp_path / "grooming_prefs.json"))
    return ui_mod


def _panel(app):
    from tools.fx.grooming.ui import GroomingUI

    adapter = FakeAdapter()
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.show()
    app.processEvents()
    return adapter, ui, c


def test_wheel_over_a_slider_scrolls_the_panel_not_the_value(app, prefs) -> None:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    from tools.fx.grooming.ui import _SettingRow

    adapter, ui, c = _panel(app)
    c.select_locks([1])
    app.processEvents()
    row = ui._props_widget.findChildren(_SettingRow)[0]
    before = row.slider.value()
    event = QWheelEvent(QPointF(5, 5), QPointF(row.slider.mapToGlobal(QPoint(5, 5))), QPoint(0, 0), QPoint(0, -120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(row.slider, event)
    assert row.slider.value() == before and adapter.writes == []
    assert not event.isAccepted()  # handed up to the scroll area
    combo_event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.MouseButton.NoButton,
                              Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    index = ui._display_combo.currentIndex()
    QApplication.sendEvent(ui._display_combo, combo_event)
    assert ui._display_combo.currentIndex() == index
    ui.close()


def test_rows_show_mixed_reset_only_when_set_here_and_drag_is_one_write(app, prefs) -> None:
    from tools.fx.grooming.ui import _SettingRow

    adapter, ui, c = _panel(app)
    c.select_locks([1, 2])
    app.processEvents()
    rows = {r.key: r for r in ui._props_widget.findChildren(_SettingRow)}
    assert rows["width_mult"].field.text() == "" and rows["width_mult"].field.placeholderText() == "mixed"
    assert rows["density"].field.text() == "150"
    assert rows["density"].reset_actions() == []  # inherited: no reset
    c.select_locks([2])
    app.processEvents()
    rows = {r.key: r for r in ui._props_widget.findChildren(_SettingRow)}
    # W1 (note 23): no source words or reset icon on the row; Reset is the row's right-click menu, the source a tooltip
    assert [t for t, _fn in rows["width_mult"].reset_actions()] == ["Reset to inherited"]
    assert "Inherited from tool default" in rows["density"].field.toolTip()
    # A drag: many value changes while the handle is down, one write on release
    slider = rows["depth_mult"].slider
    slider.setSliderDown(True)
    for v in (100, 200, 300, 400):
        slider.setValue(v)
    assert adapter.writes == []
    slider.setSliderDown(False)
    slider.sliderReleased.emit()
    assert len(adapter.writes) == 1
    app.processEvents()
    rows = {r.key: r for r in ui._props_widget.findChildren(_SettingRow)}
    rows["width_mult"].reset_actions()[0][1]()       # the right-click's Reset: one write
    assert len(adapter.writes) == 2 and "reset Lock width ×" in adapter.writes[-1]
    ui.close()


def test_slider_drag_survives_a_window_popping_up_and_taking_the_mouse(app, prefs) -> None:
    """Houdini's cook-interrupt button pops up mid-drag and takes Qt's mouse grab: the slider keeps
    following the cursor and writes once when the button really comes up."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget

    from tools.fx.grooming.ui import _SettingRow

    adapter, ui, c = _panel(app)
    c.select_locks([1])
    app.processEvents()
    row = {r.key: r for r in ui._props_widget.findChildren(_SettingRow)}["density"]
    slider = row.slider
    slider.resize(400, slider.height())
    down = {"v": True}
    slider.button_down = lambda: down["v"]
    groove, handle = slider._rects()
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, handle.center())
    assert slider.isSliderDown()
    popup = QWidget(None, Qt.WindowType.Popup)  # takes the grab; the slider hears nothing more
    popup.show()
    app.processEvents()
    slider.cursor_x = lambda: slider._rects()[0].right() + 5   # the layout may have resized it meanwhile
    slider._poll()
    assert slider.isSliderDown() and slider.value() == slider.maximum()
    assert adapter.writes == []
    down["v"] = False
    slider._poll()
    popup.close()
    assert not slider.isSliderDown()
    assert len(adapter.writes) == 1
    assert adapter.read_data(None).lock(1).overrides["density"] == row._hi
    ui.close()


def test_rebuilding_the_settings_shows_no_window_of_its_own(app, prefs) -> None:
    """Reset was shown before it had a parent: a little window flashed up on every edit and took the
    mouse from the slider being dragged."""
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QWidget

    adapter, ui, c = _panel(app)
    shown = []

    class Spy(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow() and obj is not ui:
                shown.append(type(obj).__name__)
            return False

    spy = Spy()
    app.installEventFilter(spy)
    try:
        c.select_locks([2])  # a lock with its own values: rows with Reset
        c.set_value("density", 180.0)
        app.processEvents()
    finally:
        app.removeEventFilter(spy)
    assert shown == []
    ui.close()


def test_eye_click_on_a_selected_row_hides_the_whole_selection(app, prefs) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from tools.fx.grooming.ui import COL_EYE

    adapter, ui, c = _panel(app)
    ui.show()
    c.select_locks([1, 2])
    ui.set_selection(c.selection)
    app.processEvents()
    tree = ui._tree
    item = ui._rows[(ctl.SEL_LOCKS, 1)]
    tree.scrollToItem(item)
    app.processEvents()
    rect = tree.visualItemRect(item)
    x = tree.header().sectionViewportPosition(COL_EYE) + tree.header().sectionSize(COL_EYE) // 2
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     rect.center().__class__(x, rect.center().y()))
    app.processEvents()
    data = adapter.read_data(adapter.node)
    assert not data.lock(1).visible and not data.lock(2).visible   # both, not just the clicked one
    assert data.lock(3).visible
    ui.close()


def test_eye_shape_says_drawn_tone_says_why(app, prefs) -> None:
    """Open eye = drawn, crossed = not drawn; the tooltip says the row's own eye and who decided."""
    adapter, ui, c = _panel(app)
    eye = lambda lid: ui._rows[(ctl.SEL_LOCKS, lid)].toolTip(2)  # noqa: E731
    assert eye(1).startswith("Shown")
    c.set_visible(ctl.SEL_LOCKS, [3], False)
    app.processEvents()
    assert eye(3).startswith("Hidden: click")
    c.set_visible(ctl.SEL_GROUP, ["fringe"], False)
    app.processEvents()
    assert eye(1).startswith("Hidden by its group (its own eye: shown). Click to change its own eye")
    assert "Alt+click: show only this" in eye(1)
    assert not ui._rows[(ctl.SEL_LOCKS, 4)].data(2, __import__('tools.fx.grooming.ui', fromlist=['ROLE_QUIET']).ROLE_QUIET)   # the eye always shows
    c.set_visible(ctl.SEL_GROUP, ["fringe"], True)
    c.select_locks([3])
    c.toggle_isolate()                     # isolate a lock whose own eye is off: it is drawn
    app.processEvents()
    assert eye(3).startswith("Isolated. Click to end isolate")   # W1 (note 43): the focus icon
    assert eye(1).startswith("Not drawn while isolating (its own eye: shown)")
    assert ui._isolate_btn.isChecked()
    ui.close()


def test_hidden_group_dims_its_rows_and_publish_warns_in_the_panel(app, prefs) -> None:
    from tools.fx.grooming.ui import DIM, ROLE_ROW, COL_NAME

    adapter, ui, c = _panel(app)
    c.set_visible(ctl.SEL_GROUP, ["fringe"], False)
    app.processEvents()
    lock = ui._rows[(ctl.SEL_LOCKS, 1)]
    assert lock.data(COL_NAME, ROLE_ROW)["dimmed"]
    assert lock.foreground(COL_NAME).color().name() == DIM
    assert "group" in lock.toolTip(2)  # the eye column
    assert not ui._rows[(ctl.SEL_LOCKS, 3)].data(COL_NAME, ROLE_ROW)["dimmed"]
    ui._publish_btn.click()
    assert "2 hidden locks" in ui.publish_warning() and "anyway" in ui._publish_btn.text()
    assert not hasattr(adapter, "published_version")
    ui._publish_btn.click()
    assert adapter.published_version == "v008" or adapter.published_version is None
    assert ui.publish_warning() == ""
    ui.close()


def test_isolate_shortcut_and_banner(app, prefs) -> None:
    adapter, ui, c = _panel(app)
    c.select_group("back")
    ui._isolate_btn.click()
    app.processEvents()
    assert adapter.isolated == [3, 4]
    assert not ui._banner.isHidden() and "Back" in ui._banner_label.text()
    assert ui._isolate_btn.isChecked()
    ui._fire("isolate_off")
    assert adapter.isolated is None and ui._banner.isHidden()
    ui.close()


def test_x_key_and_a_double_click_on_the_eye_is_two_clicks(app, prefs) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from tools.fx.grooming.ui import COL_EYE

    adapter, ui, c = _panel(app)
    ui.show()
    c.select_locks([3])
    ui.set_selection(c.selection)
    app.processEvents()
    tree = ui._tree
    tree.setFocus()
    QTest.keyClick(tree, Qt.Key.Key_X)
    assert not c.xray and not ui._xray_toggle.isChecked()
    QTest.keyClick(tree, Qt.Key.Key_X)
    assert c.xray and ui._xray_toggle.isChecked()
    item = ui._rows[(ctl.SEL_LOCKS, 1)]
    rect = tree.visualItemRect(item)
    x = tree.header().sectionViewportPosition(COL_EYE) + tree.header().sectionSize(COL_EYE) // 2
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(x, rect.center().y()))
    QTest.mouseDClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                      QPoint(x, rect.center().y()))
    app.processEvents()
    assert adapter.read_data(adapter.node).lock(1).visible               # hidden, then shown again
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.AltModifier,
                     QPoint(x, tree.visualItemRect(ui._rows[(ctl.SEL_LOCKS, 1)]).center().y()))
    app.processEvents()
    data = adapter.read_data(adapter.node)
    assert [lk.id for lk in data.locks if data.shown(lk.id)] == [1]      # Alt+click: only that lock
    ui.close()


def test_ctrl_z_in_the_panel_and_the_loading_line(app, prefs) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    adapter, ui, c = _panel(app)
    adapter.undo_labels = ["MONO Grooming: Clump on back_01"]
    ui._tree.setFocus()
    QTest.keyClick(ui._tree, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert adapter.undone == ("undo", "MONO Grooming: Clump on back_01")
    ui.set_busy("Clump")                                  # the loading line waits a moment
    assert not ui.is_busy()
    QTest.qWait(ui.BUSY_DELAY_MS + 100)
    assert ui.is_busy() and "Clump" in ui._busy_label.text()
    ui.set_busy(None)
    assert not ui.is_busy()
    ui.close()


def test_labels_name_the_lock_not_the_strand_and_twist_is_in_degrees(env) -> None:
    """Houdini's Thickness / width are one strand's: the lock's are called Lock width / Lock thickness.
    Twist is shown in degrees like the measured twist, stored in radians."""
    import math

    adapter, view, c = env
    c.select_locks([1])
    rows = {s["key"]: s for s in view.props["settings"]}
    assert rows["width_mult"]["label"] == "Lock width ×" and rows["depth_mult"]["label"] == "Lock depth ×"
    assert rows["twist_add"]["unit"] == "°" and abs(rows["twist_add"]["scale"] - 180 / math.pi) < 1e-9
    assert "measured width" in rows["width_mult"]["tip"]
    c.set_value("twist_add", math.radians(30))
    assert view.messages[-1][0].startswith("Twist + = 30°")
    assert ctl.DISPLAY_LABELS["hair"] == "Hair" and ctl.DISPLAY_LABELS["guide"] == "Guides"


def test_properties_say_what_the_viewport_does_with_the_selection(env) -> None:
    adapter, view, c = env
    adapter.deform = (True, False)
    c.select_locks([1])
    state = view.props["state"]
    assert state["visible"] is True and not state["isolated"]
    c.set_visible(ctl.SEL_LOCKS, [1], False)
    assert view.props["state"]["visible"] is False and view.props["subtitle"].endswith("hidden")
    c.select_locks([1, 2])
    assert view.props["state"]["visible"] is None          # they differ
    c.select("none")
    overview = dict(view.props["overview"])
    assert overview["Locks"] == "4" and overview["To check"] == "2" and overview["Missing locks"] == "1"
    assert view.props["shortcuts"]


def test_source_names_the_level_it_inherits_from(env) -> None:
    adapter, view, c = env
    c.select_group("fringe")
    c.set_value("width_mult", 0.5)
    c.select_locks([1])
    rows = {r["key"]: r for r in view.props["settings"]}
    assert rows["width_mult"]["source_name"] == "Fringe"           # the group's name
    assert rows["density"]["source_name"] == "tool default"
    c.select(ctl.SEL_DEFAULTS)
    c.set_value("depth_mult", 0.1)
    c.select_locks([1])
    assert {r["key"]: r for r in view.props["settings"]}["depth_mult"]["source_name"] == "All locks"
    assert view.tree[0]["name"] == "All locks" and "edited" in view.tree[0]["badges"]


def test_parent_levels_say_whether_the_levels_below_follow(env) -> None:
    """On All locks or a group each setting says which levels below set their own value: an edit there
    does not reach them, and the message says so."""
    adapter, view, c = env
    c.select(ctl.SEL_DEFAULTS)
    rows = {r["key"]: r for r in view.props["settings"]}
    assert rows["width_mult"]["below"]["locks"] == ["fringe_02"]          # fringe_02 sets its own clump
    assert rows["density"]["below"] == {"groups": [], "locks": [], "total": 6}
    c.set_value("width_mult", 0.4)
    assert "fringe_02 keep their own" in view.messages[-1][0]
    c.select_group("back")
    assert {r["key"]: r for r in view.props["settings"]}["width_mult"]["below"]["locks"] == []
    c.select_locks([1])
    assert view.props["settings"][0]["below"] is None                 # nothing below a lock


def test_a_parent_edit_names_the_levels_below_from_the_data_just_shown(env, monkeypatch) -> None:
    """t199 OL15: the edit's message reads the levels below from the data its refresh just read (no other copy)."""
    adapter, view, c = env
    seen = []
    real = c._below
    monkeypatch.setattr(c, "_below", lambda data, key: seen.append(data) or real(data, key))
    c.select(ctl.SEL_DEFAULTS)
    c.set_value("width_mult", 0.4)
    assert seen[-1] is c._data and "fringe_02 keep their own" in view.messages[-1][0]
    c.select_group("fringe")
    c.set_value("width_mult", 0.5)
    assert seen[-1] is c._data and "fringe_02 keep their own" in view.messages[-1][0]


def test_alt_click_on_an_eye_shows_only_that_and_again_puts_the_eyes_back(env) -> None:
    adapter, view, c = env
    c.set_visible(ctl.SEL_LOCKS, [2], False)             # hidden before: it stays hidden after
    writes = len(adapter.writes)
    assert c.solo_visible(ctl.SEL_LOCKS, [3])
    data = c.data()
    assert [lk.id for lk in data.locks if data.shown(lk.id)] == [3]
    assert len(adapter.writes) == writes + 1 and "Showing only lock 3" in view.messages[-1][0]   # one step
    assert c.solo_visible(ctl.SEL_LOCKS, [3])            # again: the eyes as they were
    data = c.data()
    assert sorted(lk.id for lk in data.locks if data.shown(lk.id)) == [1, 3, 4]
    assert "as they were" in view.messages[-1][0]
    assert c.solo_visible(ctl.SEL_GROUP, ["fringe"])      # a group whose lock 2 has its eye off
    data = c.data()
    assert sorted(lk.id for lk in data.locks if data.shown(lk.id)) == [1]
    assert c.solo_visible(ctl.SEL_GROUP, ["fringe"])
    data = c.data()
    assert sorted(lk.id for lk in data.locks if data.shown(lk.id)) == [1, 3, 4]
    c.set_visible(ctl.SEL_LOCKS, [2], True)
    assert c.solo_visible(ctl.SEL_GROUP, ["fringe"])
    data = c.data()
    assert sorted(lk.id for lk in data.locks if data.shown(lk.id)) == [1, 2]


def test_the_measured_cells_say_what_the_geometry_holds(env, monkeypatch) -> None:
    adapter, view, c = env
    asked = []

    def geo_stats(node, ids):
        asked.append(ids)
        return {"locks": 1, "prims": 2586, "points": 118956, "mode": "hair",
                "attribs": {"point": ["P", "pCaptPts", "width"], "prim": ["lock_id", "name"], "vertex": [],
                            "detail": ["gl_shadeopencurves"]}}

    monkeypatch.setattr(adapter, "geo_stats", geo_stats, raising=False)
    c.select_locks([1])
    cells = dict(view.props["measured"])
    assert cells["Strands"] == "2,586" and cells["Points"] == "118,956" and cells["Points / strand"] == "46"
    assert view.props["attribs"] == "point: P, width; prim: lock_id, name" and asked[-1] == [1]   # no dots (t74)
    c.select("none")
    assert dict(view.props["overview"])["Points"] == "118,956" and asked[-1] is None


def test_new_only_while_there_are_missing_locks_and_stale_says_why(env) -> None:
    adapter, view, c = env
    rows = {r["id"]: r for g in c.tree_rows(c.data()) for r in [g] + g.get("children", [])}
    assert "new" in rows[4]["badges"]                    # back_old is missing: its settings could go here
    c.delete_orphan(9)
    rows = {r["id"]: r for g in c.tree_rows(c.data()) for r in [g] + g.get("children", [])}
    assert "new" not in rows[4]["badges"] and c.review_counts(c.data()) == (0, 1)
    c.drop([(ctl.SEL_LOCKS, 1)], (ctl.SEL_GROUP, "back"), ctl.DROP_ON)
    assert c.data().stale_why == ["lock 1 moved to Back"]


def test_all_locks_and_group_rows_carry_their_lock_count(env) -> None:
    adapter, view, c = env
    data = c.data()
    rows = c.tree_rows(data)
    assert rows[0]["kind"] == ctl.SEL_DEFAULTS and rows[0]["count"] == len(data.locks)
    for g in (r for r in rows if r["kind"] == ctl.SEL_GROUP):
        assert g["count"] == len(g["children"])
    assert all("count" not in ch for r in rows for ch in r.get("children", []))   # a lock row has no count


def test_f_frames_the_locks_being_edited(env, monkeypatch) -> None:
    adapter, view, c = env
    framed = []
    monkeypatch.setattr(adapter, "frame_locks", lambda node, ids: framed.append(ids), raising=False)
    c.select_locks([1, 2])
    assert c.frame() and framed[-1] == [1, 2]
    c.select("none")
    assert c.frame() and framed[-1] is None                    # nothing selected: the whole groom
    assert any(k == "F" for k, _ in ctl.SHORTCUTS) and any("Alt+click" in k for k, _ in ctl.SHORTCUTS)


def test_confirm_all_clears_new_and_to_check(env) -> None:
    adapter, view, c = env
    assert c.review_counts(c.data()) == (1, 1)
    assert c.confirm_all()
    assert c.review_counts(c.data()) == (0, 0) and len(adapter.writes) == 1     # one undo step
    assert not c.confirm_all()


def test_panel_filter_review_line_narrow_layout_and_fading_message(app, prefs) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from tools.fx.grooming import ui as ui_mod

    adapter, ui, c = _panel(app)
    rows = ui._rows
    # filter by name, then by a word
    ui._filter.setText("02")
    assert not rows[(ctl.SEL_LOCKS, 2)].isHidden() and rows[(ctl.SEL_LOCKS, 1)].isHidden()
    ui._filter.setText("check")
    assert not rows[(ctl.SEL_LOCKS, 3)].isHidden() and rows[(ctl.SEL_LOCKS, 4)].isHidden()
    ui._filter.setText("")
    assert not rows[(ctl.SEL_LOCKS, 1)].isHidden()
    # one Confirm all line instead of a word on every row
    assert not ui._review.isHidden() and "1 new" in ui._review_label.text()
    ui._review_btn.click()
    app.processEvents()
    assert ui._review.isHidden()
    # docked narrow: the tree above the settings, the view controls in their own bar, the result line above the
    # icons, version and Publish (one line: t74 "C")
    ui.resize(420, 900)
    app.processEvents()
    assert ui._narrow and ui._body.orientation() == Qt.Orientation.Vertical
    assert ui._action_lay.direction() == ui_mod.QBoxLayout.Direction.LeftToRight
    assert not ui._view_bar.isHidden() and ui._view_box.parentWidget() is ui._view_bar
    assert ui._message_label.parentWidget() is not None and ui._action_outer.indexOf(ui._message_label) == 1
    ui.resize(1200, 800)
    app.processEvents()
    assert not ui._narrow and ui._body.orientation() == Qt.Orientation.Horizontal
    # wide: the view controls in the top bar, Properties from the top bar to the action bar
    assert ui._view_bar.isHidden() and ui._view_box.parentWidget() is ui._top_view
    assert ui._groom_lay.indexOf(ui._message_label) >= 0
    # wide: the tree pane fits the longest name (300 px cut hair_back_01 to "ha…01")
    from PySide6.QtGui import QFontMetrics
    tree = ui._tree
    for (kind, _), item in ui._rows.items():
        depth, up = 1, item.parent()
        while up is not None:
            depth, up = depth + 1, up.parent()
        need = depth * tree.indentation() + QFontMetrics(item.font(0)).horizontalAdvance(item.text(0))
        assert tree.header().sectionSize(0) >= need, (item.text(0), tree.header().sectionSize(0), need)
    # the selection's actions: a toggle fires the controller
    adapter.deform = (True, False)
    c.select_locks([1])
    ui.set_selection(c.selection)
    app.processEvents()
    from PySide6.QtWidgets import QAbstractButton   # A5 look B: a checkbox; v14 words it "Hide this lock"
    hide = next(b for b in ui._props_widget.findChildren(QAbstractButton) if b.text().strip() == "Hide this lock")
    hide.click()
    app.processEvents()
    assert not adapter.read_data(adapter.node).lock(1).visible
    # the result line fades
    old = ui_mod.MESSAGE_MS
    ui_mod.MESSAGE_MS = 50
    try:
        ui.set_message("Done")
        QTest.qWait(150)
        assert ui._message_label.text() == ""
    finally:
        ui_mod.MESSAGE_MS = old
    ui.close()


def test_ui_size_scales_fonts_and_is_saved(app, prefs) -> None:
    adapter, ui, c = _panel(app)
    assert ui._ui_size == "Medium" and abs(ui.z.scale - 0.9) < 1e-9     # the old Small is the default
    medium = ui.z.px(15)
    ui.set_ui_size("Largest")
    assert ui.z.px(15) == round(15 * 1.3) > medium
    assert prefs.load_prefs()["font_size"] == "Largest"
    assert f"font-size: {ui.z.px(15)}px" in ui.styleSheet()
    ui.close()
    from tools.fx.grooming.ui import GroomingUI
    again = GroomingUI()
    assert again._ui_size == "Largest"
    again.close()
    prefs.save_prefs({"ui_size": "Small"})                            # saved under the old names
    old = GroomingUI()
    assert old._ui_size == "Medium"
    old.close()


def test_settings_menu_holds_font_size_and_xray(app, prefs) -> None:
    adapter, ui, c = _panel(app)
    sent = []
    adapter.set_xray_opacity = lambda node, alpha: sent.append(alpha)
    xray = ui._settings_menus["xray"]
    next(a for a in xray.actions() if a.text() == "Strong").trigger()
    assert sent[-1] == ctl.config.XRAY_LEVELS["Strong"] and prefs.load_prefs()["xray"] == "Strong"
    next(a for a in ui._settings_menus["font"].actions() if a.text() == "Large").trigger()
    assert ui._ui_size == "Large"
    ui.close()


def test_other_locks_menu_saves_the_mode_and_the_edit_xray(app, prefs) -> None:
    from tools.fx.grooming.ui import GroomingUI

    adapter, ui, c = _panel(app)
    modes, xr = [], []
    adapter.set_others_mode = lambda node, mode: modes.append(mode)
    adapter.set_edit_xray = lambda node, on: xr.append(on)
    assert ui.others_mode() == ctl.config.OTHERS_DEFAULT == "Ghost" and ui.edit_xray_on() is False
    menu = ui._settings_menus["others"]
    n = len(ctl.config.OTHERS_MODES)
    assert [a.text() for a in menu.actions() if a.text()][:n] == list(ctl.config.OTHERS_MODES)
    next(a for a in menu.actions() if a.text() == "Nearby").trigger()
    assert modes[-1] == "Nearby" and prefs.load_prefs()["others"] == "Nearby"
    next(a for a in menu.actions() if a.text() == "Edited locks in X-ray").trigger()
    assert xr[-1] is True and prefs.load_prefs()["edit_xray"] is True
    ui.close()
    again = GroomingUI()                                             # kept for this user
    assert again.others_mode() == "Nearby" and again.edit_xray_on() is True
    again.close()
    prefs.save_prefs({"others": "Dim"})                              # an unknown name: the default
    old = GroomingUI()
    assert old.others_mode() == "Ghost"
    old.close()


def test_a_node_takes_the_panels_other_locks_choice_on_load(app, prefs) -> None:
    prefs.save_prefs({"others": "Hidden", "edit_xray": True})
    adapter, ui, c = _panel(app)
    modes, xr = [], []
    adapter.set_others_mode = lambda node, mode: modes.append(mode)
    adapter.set_edit_xray = lambda node, on: xr.append(on)
    c.set_node(adapter.node)
    assert modes[-1:] == ["Hidden"] and xr[-1:] == [True]
    assert c.set_others_mode("Dim") is False                         # not a mode: nothing sent
    assert modes[-1] == "Hidden"
    ui.close()


def test_tree_drop_places_map_to_the_controller(app, prefs) -> None:
    from PySide6.QtCore import QPoint

    adapter, ui, c = _panel(app)
    tree = ui._tree
    ui.set_selection((ctl.SEL_LOCKS, (1, 2)))
    rect = tree.visualItemRect(ui._rows[(ctl.SEL_GROUP, "back")])
    target, where, _r = tree._place(QPoint(rect.left() + 20, rect.center().y()))
    assert target == (ctl.SEL_GROUP, "back") and where == ctl.DROP_ON
    assert isinstance(ui._ask("can_drop", tree._dragged(), target, where), dict)
    rect = tree.visualItemRect(ui._rows[(ctl.SEL_LOCKS, 3)])
    target, where, _r = tree._place(QPoint(20, rect.top() + 2))
    assert (target, where) == ((ctl.SEL_LOCKS, 3), ctl.DROP_ABOVE)
    ui._fire("drop", tree._dragged(), target, where)
    assert [lk.id for lk in adapter.read_data(None).locks if lk.group == "back"] == [1, 2, 3, 4]
    ui.close()


def test_measured_cells_say_why_skin_is_thin_under_floating_mesh() -> None:
    info = LockInfo(1, "l1", "g", (0, 0, 0), 10.0, 1.5, 0.4, 0.2, 1000, 3.0, floating_cm2=2.4)
    rows = dict(ctl._floating_row(info.floating_cm2))
    assert rows == {"Thin under floating mesh": "2.4 cm² (roots start the lock instead)"}
    assert ctl._floating_row(0.01) == []


def test_publish_warns_while_an_effect_is_soloed_then_second_click_goes(env) -> None:
    """v0.3 (plan section 8, B5): solo is a view state and the publish writes the whole stack: the first click says so."""
    adapter, view, c = env
    adapter.published_version = "untouched"
    data = c.data()
    kink = data.add_effect("kink")
    adapter.write_data(None, data, "add kink")
    c.solo_ids = (kink.id,)
    assert c.publish("v009") is None and adapter.published_version == "untouched"
    assert "1 effect soloed (Kink)" in view.publish_warning and "whole stack is published" in view.publish_warning
    assert c.publish("v009") is not None and adapter.published_version == "v009"


def _mode_row(ui):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from tools.fx.grooming.ui import _SettingRow

    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)   # the rows of the selection before go first
    return next(r for r in ui._props_widget.findChildren(_SettingRow) if r.key == "influence_mode")


def _presets(ui):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return ui._overlap_row


def test_overlap_preset_row_on_a_lock_a_group_and_all_locks(app, prefs) -> None:
    """mockup B (the user's pick, 2026-12-09): Add | Blend | Split | Win above Strength / Edge / Stack; a click is one
    undo step; values that match no preset read Custom"""
    adapter, ui, c = _panel(app)
    for select, read in ((lambda: c.select_locks([1]), lambda d: d.lock(1).overrides),
                         (lambda: c.select(ctl.SEL_GROUP, ["back"]), lambda d: d.group("back").overrides),
                         (lambda: c.select(ctl.SEL_DEFAULTS), lambda d: d.defaults)):
        select()
        app.processEvents()
        row = _presets(ui)
        assert list(row.buttons) == ["add", "blend", "split", "win"]
        assert row.buttons["add"].isChecked() and row.state.text() == ""
        n = len(adapter.writes)
        row.buttons["split"].click()
        assert len(adapter.writes) == n + 1
        got = read(adapter.read_data(None))
        assert (got["overlap_strength"], got["overlap_edge"], got["overlap_stack"]) == (1.0, 1.0, 0.0)
        app.processEvents()
        row = _presets(ui)
        assert row.buttons["split"].isChecked() and not row.buttons["add"].isChecked()
        c.set_value("overlap_edge", 0.5)
        app.processEvents()
        row = _presets(ui)
        assert not any(b.isChecked() for b in row.buttons.values()) and row.state.text() == "Custom"
    ui.close()


def test_split_based_numbers_read_as_pending_while_the_split_catches_up(env) -> None:
    """t169f: a Mesh display edit leaves the Root area split to catch up; the strand counts on the rows and the measured
    Strands / Thin under floating mesh read as pending meanwhile, and come back once it has caught up (the poll sees it)."""
    adapter, view, c = env
    adapter.behind = True
    adapter.split_behind = lambda node: adapter.behind
    c.refresh()
    c.select(ctl.SEL_LOCKS, [1])
    rows = [r for r in view.tree if r.get("strands") is not None]
    assert rows and all(r.get("pending") for r in rows)
    cells = dict(view.props["measured"])
    assert cells["Strands"] == "1,000 " + ctl.PENDING_WORD
    assert dict(ctl._floating_row(2.4, True)) == {"Thin under floating mesh": "2.4 cm² " + ctl.PENDING_WORD}
    adapter.behind = False
    c.poll()
    assert not any(r.get("pending") for r in view.tree)
    assert dict(view.props["measured"])["Strands"] == "1,000"


def test_a_selection_naming_gone_locks_never_raises_in_properties_or_the_tool_change(env) -> None:
    """An undo removed the picked lock before the poll's refresh: poll_spine -> _show_tool_change built the
    properties from ids that no longer exist (IndexError in _value_and_source, repeated every tick)."""
    adapter, view, c = env
    c.select_locks([1, 2])
    data = _data()
    data.locks = [lk for lk in data.locks if lk.id not in (1, 2)]
    adapter.text = data.to_json()                       # undone away; the panel has not refreshed yet
    props = c.properties()                              # a poll can never raise
    assert props["kind"] == ctl.SEL_NONE
    assert c.selection == (ctl.SEL_NONE, ())            # the stale ids fell back to nothing
    c.select_locks([1])                                 # select() filters too
    c._show_tool_change()
    assert c.selection == (ctl.SEL_NONE, ())


def test_a_selection_partly_gone_keeps_the_locks_that_remain(env) -> None:
    adapter, view, c = env
    c.select_locks([1, 2])
    data = _data()
    data.locks = [lk for lk in data.locks if lk.id != 1]
    adapter.text = data.to_json()
    c._show_tool_change()
    assert c.selection == (ctl.SEL_LOCKS, (2,))
