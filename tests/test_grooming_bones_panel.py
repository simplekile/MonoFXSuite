"""MONO Grooming v0.4 W3 panel half (mockup A): the Bones toggle, the review strip before Publish, Rename bones' two
clicks, the Bones detail. Offscreen Qt with a fake adapter (no Houdini)."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_grooming_controller import FakeAdapter  # noqa: E402
from tools.fx.grooming import bones as B  # noqa: E402
from tools.fx.grooming import controller as ctl  # noqa: E402
from tools.fx.grooming.logic import PublishResult  # noqa: E402


def _rig():
    """Locks 1 and 2 published (v003), lock 5 gone (its lock deleted)."""
    from tools.fx.grooming import model

    def lock(lid, slot, name, **kw):
        return model.RigLock(lock_id=lid, slot=slot, side="l", name=f"hair_{name}", group="fringe", joints=4, rings=24,
                             sides=8, first_version="v003", lock_name=name, **kw)

    return model.RigRecord(version="v003", slot_high=2, locks=[lock(1, 0, "fringe_01"), lock(2, 1, "fringe_02"),
                                                               lock(5, 2, "drawn_01", gone=True)])


CHANGED = {"counts": {"new": 2, "frozen": 1, "gone": 1, "renamed": 0}, "changed": True,
           "new": [(3, "back_01"), (4, "back_02")], "frozen": [(1, "fringe_01")], "gone": [(5, "drawn_01")],
           "renamed": [], "still_gone": [], "warnings": ["fringe_02: its bones are 17.0 cm, over 2 x the first 8.0 cm;"
                                                         " the count stays"]}
SAME = {"counts": {"new": 0, "frozen": 4, "gone": 0, "renamed": 0}, "changed": False, "new": [], "gone": [],
        "frozen": [(1, "a"), (2, "b"), (3, "c"), (4, "d")], "renamed": [], "still_gone": [], "warnings": []}


class BonesAdapter(FakeAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.summary = dict(CHANGED)
        self.overlay: list[bool] = []
        self.renamed: list[list[int]] = []
        self.publish_result = PublishResult(True, "/p/v004.usd", "v004", "")
        self.published = 0
        data = self.read_data(None)
        data.rig = _rig()
        self.text = data.to_json()

    def rig_review(self, node):
        return dict(self.summary)

    def set_bones_overlay(self, node, on) -> None:
        self.overlay.append(bool(on))

    def bones_shown(self, node) -> bool:
        return bool(self.overlay and self.overlay[-1])

    unchanged: tuple = ()      # locks whose bones already match them
    cancels: tuple = ()        # locks named back: a waiting rename is dropped

    def rename_check(self, node, ids) -> dict:
        have = {e.lock_id for e in self.read_data(None).rig.locks}
        same = [i for i in ids if i in self.unchanged or i not in have]
        cancel = [i for i in ids if i in self.cancels and i not in same]
        return {"same": same, "cancel": cancel, "rename": [i for i in ids if i not in same + cancel]}

    def rename_bones(self, node, ids) -> str:
        self.renamed.append(list(ids))
        return "Bones of fringe_01 take their new names at the next publish"

    def rig_bone_info(self, node, lock_id, data=None) -> str:
        return {1: "4, frozen at v003"}.get(lock_id, "")

    def publish(self, node, version):
        self.published += 1
        return super().publish(node, version)


@pytest.fixture(scope="module")
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def panel(app, tmp_path, monkeypatch):
    from tools.fx.grooming import ui as ui_mod

    monkeypatch.setattr(ui_mod, "PREFS_PATH", str(tmp_path / "grooming_prefs.json"))
    adapter = BonesAdapter()
    ui = ui_mod.GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(1100, 820)
    ui.show()
    app.processEvents()
    yield adapter, ui, c
    ui.close()


def _clear_risks(adapter: BonesAdapter) -> None:
    """No hidden / new / to-check locks, so Publish's own warning does not come first."""
    data = adapter.read_data(None)
    for lk in data.locks:
        lk.match = "ok"
    data.orphans = []
    data.regions_stale = False
    adapter.text = data.to_json()


# ---------------------------------------------------------------------------
# Pure part

def test_review_view_words_and_states() -> None:
    v = B.review_view(CHANGED, "v004")
    assert v["title"] == "Bones in v004"
    assert v["counts"] == [("2 new", "new"), ("1 gone", "gone"), ("1 frozen", "frozen")]   # zeros left out, frozen last
    assert v["states"] == {3: "new", 4: "new", 5: "gone"}
    assert v["warnings"] and "over 2 x" in v["warnings"][0]
    assert B.review_view(CHANGED, "")["title"] == "Bones in the next publish"
    err = B.review_view({"error": "unit differs"}, "v004")
    assert err["counts"] == [] and "cannot be made: unit differs" in err["warnings"][0]
    assert B.review_key(CHANGED) == B.review_key(dict(CHANGED)) != B.review_key(SAME)


# ---------------------------------------------------------------------------
# The toggle: view only

def test_bones_toggle_draws_and_writes_nothing(panel) -> None:
    adapter, ui, c = panel
    btn = ui._bones_toggle
    assert btn.isCheckable() and not btn.isChecked() and btn.accessibleName() == "Bones"
    btn.click()
    assert adapter.overlay == [True] and btn.isChecked() and c.bones_on
    assert adapter.writes == []                                 # no undo step
    assert "view only" in ui.message()
    c.refresh()                                                 # an edit: the drawn chains follow
    assert adapter.overlay[-1] is True and len(adapter.overlay) >= 2
    c.toggle_bones(False)
    assert adapter.overlay[-1] is False and not btn.isChecked()
    assert adapter.writes == []


def test_display_menu_has_bones(panel) -> None:
    from tools.fx.grooming import ui_menubar as MB

    adapter, ui, c = panel
    c.toggle_bones(True)
    act = next(a for a in MB.fill(ui, "Display").actions() if a.text() == "Bones")
    assert act.isCheckable() and act.isChecked()
    act.trigger()
    assert adapter.overlay[-1] is False and not ui._bones_toggle.isChecked()


# ---------------------------------------------------------------------------
# The review strip

def test_publish_with_changed_chains_shows_the_strip_then_goes_on(panel, app) -> None:
    adapter, ui, c = panel
    _clear_risks(adapter)
    c.refresh()
    ui._version_edit.setText("v004")
    ui._publish_btn.click()
    app.processEvents()
    assert adapter.published == 0
    assert ui._bones_strip.isVisibleTo(ui) and not ui._publish_btn.isVisibleTo(ui)
    parts = ui._bones_parts
    assert parts["title"].text() == "Bones in v004"
    assert parts["publish"].text().strip() == "Publish v004"
    counts = [parts["counts"].itemAt(i).widget().text() for i in range(parts["counts"].count())]
    assert counts == ["2 new", "1 gone", "1 frozen"]
    # one accent: the strip's Publish is the only filled button shown
    from PySide6.QtWidgets import QPushButton
    shown = [b for b in ui.findChildren(QPushButton) if b.objectName() == "Publish" and b.isVisibleTo(ui)]
    assert shown == [parts["publish"]]
    parts["publish"].click()
    app.processEvents()
    assert adapter.published == 1 and adapter.published_version == "v004"
    assert not ui._bones_strip.isVisibleTo(ui) and ui._publish_btn.isVisibleTo(ui)


def test_back_and_esc_give_the_bar_back(panel, app) -> None:
    adapter, ui, c = panel
    _clear_risks(adapter)
    c.refresh()
    ui._publish_btn.click()
    assert ui._bones_strip.isVisibleTo(ui)
    ui._bones_parts["back"].click()
    assert not ui._bones_strip.isVisibleTo(ui) and ui._publish_btn.isVisibleTo(ui) and adapter.published == 0
    ui._publish_btn.click()
    assert ui._bones_strip.isVisibleTo(ui)
    assert c.escape() and not ui._bones_strip.isVisibleTo(ui)
    # a strip shown again after Back asks again: the first Publish of the new strip does not go on
    ui._publish_btn.click()
    assert adapter.published == 0


def test_unchanged_chains_publish_at_once(panel) -> None:
    adapter, ui, c = panel
    _clear_risks(adapter)
    adapter.summary = dict(SAME)
    c.refresh()
    ui._publish_btn.click()
    assert adapter.published == 1 and not ui._bones_strip.isVisibleTo(ui)


def test_publish_risks_come_first_then_the_strip(panel) -> None:
    adapter, ui, c = panel
    ui._publish_btn.click()                       # locks to check, new: Publish's own warning
    assert "Click again" in ui.publish_warning() and not ui._bones_strip.isVisibleTo(ui)
    ui._publish_btn.click()                       # the second click: now the chains
    assert ui._bones_strip.isVisibleTo(ui) and adapter.published == 0
    ui._bones_parts["publish"].click()            # through both, without looping back to the first warning
    assert adapter.published == 1


def test_renamed_prims_are_said_before_publish_writes(panel) -> None:
    adapter, ui, c = panel
    _clear_risks(adapter)
    adapter.summary = dict(SAME)
    adapter.publish_changes = lambda node: "since v003: 1 group renamed (back -> rear)"
    c.refresh()
    ui._publish_btn.click()
    assert adapter.published == 0 and "1 group renamed (back -> rear)" in ui.publish_warning()
    ui._publish_btn.click()                       # a note, not a refusal
    assert adapter.published == 1


def test_show_filters_the_tree_with_a_word_per_row(panel, app) -> None:
    adapter, ui, c = panel
    _clear_risks(adapter)
    c.refresh()
    ui._publish_btn.click()
    ui._bones_parts["show"].click()
    app.processEvents()
    assert ui._filter.text() == "bones"
    shown = [k for k, it in ui._rows.items() if k[0] == ctl.SEL_LOCKS and not it.isHidden()]
    assert sorted(shown) == [(ctl.SEL_LOCKS, 3), (ctl.SEL_LOCKS, 4)]
    row = ui._rows[(ctl.SEL_LOCKS, 3)].data(0, ui_role()) or {}
    assert row.get("bones") == "new"
    from tools.fx.grooming.ui import _RowDelegate
    assert ("new chain", ui_status_new()) in _RowDelegate.parts(row)
    assert "drawn_01" in ui.message()             # its lock is gone from the tree: named on the line
    ui._bones_parts["back"].click()
    app.processEvents()
    assert ui._filter.text() == ""
    assert all(not it.isHidden() for k, it in ui._rows.items() if k[0] == ctl.SEL_LOCKS)


def ui_role():
    from tools.fx.grooming.ui import ROLE_ROW
    return ROLE_ROW


def ui_status_new():
    from tools.fx.grooming.ui import STATUS_TEXT
    return STATUS_TEXT["new"]


# ---------------------------------------------------------------------------
# Rename bones

def test_rename_bones_warns_first_then_renames(panel) -> None:
    adapter, ui, c = panel
    ui._fire("rename_bones", [1])
    assert adapter.renamed == [] and "breaks anim" in ui._bones_warn_label.text() and ui._bones_warn.isVisibleTo(ui)
    ui._fire("rename_bones", [1])                 # the second click, the same locks
    assert adapter.renamed == [[1]] and not ui._bones_warn.isVisibleTo(ui)
    assert "next publish" in ui.message()
    ui._fire("rename_bones", [1, 2])
    ui._fire("rename_bones", [2])                 # other locks: warns again, renames nothing
    assert adapter.renamed == [[1]] and "fringe_02" in ui._bones_warn_label.text()
    c.escape()                                    # Esc takes the warning away
    assert not ui._bones_warn.isVisibleTo(ui)
    ui._fire("rename_bones", [1])
    ui._bones_warn.findChildren(__import__("PySide6.QtWidgets", fromlist=["QToolButton"]).QToolButton)[0].click()
    assert adapter.renamed == [[1], [1]]


def test_rename_bones_on_a_lock_without_bones_says_so(panel) -> None:
    adapter, ui, c = panel
    ui._fire("rename_bones", [3])
    assert adapter.renamed == [] and not ui._bones_warn.isVisibleTo(ui)
    assert "no published bones" in ui.message()


def test_rename_bones_with_nothing_to_rename_says_so_calmly(panel) -> None:
    """W8 L2: no warning, no second click that fails."""
    adapter, ui, c = panel
    adapter.unchanged = (1,)
    ui._fire("rename_bones", [1])
    assert adapter.renamed == [] and not ui._bones_warn.isVisibleTo(ui)
    assert ui.message() == ("Rename bones: nothing to rename, the bones of fringe_01 already match its lock's name "
                            "and side")
    ui._fire("rename_bones", [1])
    assert adapter.renamed == [] and not ui._bones_warn.isVisibleTo(ui)


def test_rename_bones_leaves_out_the_locks_with_nothing_to_rename(panel) -> None:
    adapter, ui, c = panel
    adapter.unchanged = (1,)
    ui._fire("rename_bones", [1, 2, 3])           # 3 has no published bones
    warn = ui._bones_warn_label.text()
    assert "fringe_02 follow its lock's name and side" in warn and "fringe_01" not in warn and "back_01" not in warn
    ui._fire("rename_bones", [1, 2, 3])
    assert adapter.renamed == [[2]]


def test_rename_bones_named_back_runs_without_a_warning(panel) -> None:
    adapter, ui, c = panel
    adapter.cancels = (1,)
    ui._fire("rename_bones", [1])
    assert adapter.renamed == [[1]] and not ui._bones_warn.isVisibleTo(ui)


def test_row_menu_has_rename_bones(panel) -> None:
    from PySide6.QtWidgets import QMenu

    adapter, ui, c = panel
    m = QMenu()
    ui._fill_row_menu(ui._rows[(ctl.SEL_LOCKS, 1)], m)
    assert "Rename bones" in [a.text() for a in m.actions()]


def test_properties_say_the_bones(panel) -> None:
    adapter, ui, c = panel
    c.select_locks([1])
    assert ("Bones", "4, frozen at v003") in ui._props["details"]
    c.select_locks([3])
    assert all(k != "Bones" for k, _v in ui._props["details"])


# ---------------------------------------------------------------------------
# W8 F1: a scene without the published record's copy

ASK = dict(CHANGED, adopt={"version": "v003", "auto": False, "missing": ["drawn_09"], "renamed": [],
                           "text": "v003 has a hair rig and this scene has no copy of it: 1 of its chains have no lock "
                                   "here (drawn_09). Use v003's bone names to go on"})
AUTO = dict(SAME, adopt={"version": "v003", "auto": True, "missing": [], "renamed": [],
                         "text": "took v003's bone names from its publish"})


def test_review_view_says_where_the_names_come_from() -> None:
    v = B.review_view(ASK, "v004")
    assert v["adopt"] == "v003" and "drawn_09" in v["warnings"][0]
    a = B.review_view(dict(CHANGED, adopt=AUTO["adopt"]), "v004")
    assert a["adopt"] == "" and a["warnings"][0] == B.ADOPT_AUTO.format(version="v003")
    assert B.review_key(ASK) != B.review_key(CHANGED)


def test_names_taken_by_themselves_publish_at_once(panel) -> None:
    adapter, ui, c = panel
    _clear_risks(adapter)
    adapter.summary = dict(AUTO)
    c.refresh()
    ui._publish_btn.click()
    assert adapter.published == 1 and not ui._bones_strip.isVisibleTo(ui)


def test_names_publish_cannot_take_offer_use_names_in_publishs_place(panel, app) -> None:
    from PySide6.QtWidgets import QPushButton

    adapter, ui, c = panel
    _clear_risks(adapter)
    adapter.summary = dict(ASK)
    took = []

    def adopt_rig(node):
        took.append(node)
        adapter.summary = dict(CHANGED)          # what the next publish does once the names are in
        return "Took v003's bone names from its publish; 1 of its chains have no lock here and go at the next publish"

    adapter.adopt_rig = adopt_rig
    c.refresh()
    ui._version_edit.setText("v004")
    ui._publish_btn.click()
    app.processEvents()
    parts = ui._bones_parts
    assert adapter.published == 0 and ui._bones_strip.isVisibleTo(ui)
    assert parts["adopt"].isVisibleTo(ui) and not parts["publish"].isVisibleTo(ui)
    assert parts["adopt"].text().strip() == "Use v003's bone names"
    shown = [b for b in ui.findChildren(QPushButton) if b.objectName() == "Publish" and b.isVisibleTo(ui)]
    assert shown == [parts["adopt"]]                                  # one accent
    parts["publish"].click()                                          # hidden: nothing; Publish again asks again
    ui._publish_btn.click() if ui._publish_btn.isVisibleTo(ui) else None
    assert adapter.published == 0
    parts["adopt"].click()
    app.processEvents()
    assert took and adapter.published == 0                            # taking the names publishes nothing
    assert ui._bones_strip.isVisibleTo(ui) and parts["publish"].isVisibleTo(ui) and not parts["adopt"].isVisibleTo(ui)
    assert "Took v003's bone names" in ui.message()
    parts["publish"].click()
    app.processEvents()
    assert adapter.published == 1
