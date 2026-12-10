"""t169f (round 4): the per-lock caches' keys hold everything the cached step reads, and the groom's per-lock digests
change with the lock they digest and nothing else."""
from __future__ import annotations

import inspect
import json
import re
from dataclasses import fields
from pathlib import Path

from apps.houdini import grooming_adapter as ga
from apps.houdini import grooming_fx as gfx
from apps.houdini import grooming_store as gs
from tools.fx.grooming import model

ROOT = Path(__file__).resolve().parents[1]


def _build_src():
    return (ROOT / "tools" / "fx" / "grooming" / "build_hda.py").read_text("utf-8")


def _vex(src, name):
    i = src.index("\n" + name + " = ") + 1
    m = re.search(r"\n(?=[A-Z_][A-Z0-9_]* = )", src[i + 5:])
    return src[i:i + 5 + m.start()]


# ---- part_keys: the shared digest and one digest a lock --------------------------------------------------------

class _Parm:
    def __init__(self, text=""):
        self.text = text

    def unexpandedString(self):
        return self.text


class _Node:
    _n = 0

    def __init__(self, main, mtext=""):
        _Node._n += 1
        self.sid = 900000 + _Node._n
        self.p = {"groom_data": _Parm(main), "measured_data": _Parm(mtext)}

    def sessionId(self):
        return self.sid

    def parm(self, name):
        from tools.fx.grooming import config
        return {config.DATA_PARM: self.p["groom_data"], config.MEASURED_PARM: self.p["measured_data"]}.get(name)


def _groom():
    d = model.GroomData()
    d.groups.append(model.Group(id="g1", name="bang"))
    for i in range(3):
        d.locks.append(model.Lock(id=i + 1, name=f"hair_{i}", group="g1"))
    d.id_high = 3
    return d


def test_part_keys_change_with_the_lock_they_digest_only():
    d = _groom()
    node = _Node(d.to_json(measured=False))
    shared, per = gs.part_keys(node)
    assert set(per) == {1, 2, 3}
    d.lock(2).overrides["width_mult"] = 1.3
    node.p["groom_data"].text = d.to_json(measured=False)
    s2, per2 = gs.part_keys(node)
    assert s2 == shared and per2[1] == per[1] and per2[3] == per[3] and per2[2] != per[2]
    # what the skip list leaves out: stale reasons, counters, orphans
    d.mark_stale("hair_1: a root moved", [2])
    d.id_high = 40
    node.p["groom_data"].text = d.to_json(measured=False)
    s3, per3 = gs.part_keys(node)
    assert s3 == shared and per3 == per2
    # a group setting, the defaults, an effect: every lock's key
    for change in (lambda g: g.groups[0].overrides.__setitem__("clump", 0.4),
                   lambda g: g.defaults.__setitem__("density", 90.0)):
        change(d)
        node.p["groom_data"].text = d.to_json(measured=False)
        s4, _ = gs.part_keys(node)
        assert s4 != shared
        shared = s4
    # the measured records (stored apart) are in the shared digest
    node.p["measured_data"].text = "{}"
    assert gs.part_keys(node)[0] != shared


def test_the_skip_list_names_fields_and_no_per_lock_read_uses_them():
    names = {f.name for f in fields(model.GroomData)}
    assert gs.SHARED_SKIP <= names, sorted(gs.SHARED_SKIP - names)
    # what the per-lock steps call on the groom never reads a skipped field
    readers = [model.GroomData.lock_stack, model.GroomData.resolve, model.GroomData.resolve_section,
               model.GroomData.section_outlines, model.GroomData.lock, model.GroomData.group]
    for fn in readers:
        src = inspect.getsource(fn)
        used = set(re.findall(r"\bself\.(\w+)", src))
        assert not (used & gs.SHARED_SKIP), (fn.__name__, sorted(used & gs.SHARED_SKIP))
    for fn in (gfx.lock_arrays,):
        src = inspect.getsource(fn)
        used = set(re.findall(r"\bdata\.(\w+)", src))
        assert not (used & gs.SHARED_SKIP), (fn.__name__, sorted(used & gs.SHARED_SKIP))


# ---- fx_stack: lock_arrays reads its arguments only, and the key holds each -------------------------------------

def test_the_fx_stack_key_holds_every_argument_of_lock_arrays():
    params = list(inspect.signature(gfx.lock_arrays).parameters)
    # argument -> what the key holds for it
    held = {"data": "parts", "lock_id": "lid", "unit_cm": "unit", "layers": "layers", "solo": "solo",
            "outlines": "parts"}       # data.section_outlines(): the groom's sections, in the shared digest
    assert set(params) == set(held), sorted(set(params) ^ set(held))
    key_params = set(inspect.signature(gfx._stack_key).parameters)
    assert set(held.values()) <= key_params
    body = inspect.getsource(gfx.lock_arrays)
    body = body.split('"""', 2)[2] if body.count('"""') >= 2 else body           # the code, not the docstring
    code = "\n".join(line.split("#", 1)[0] for line in body.splitlines())
    assert not re.search(r"\bhou\.|\btop\b|\bnode\b|\bsop\b", code)       # nothing but its arguments
    # every effect layer's digest of the lock is in the key, not only the ones the stack names
    src = inspect.getsource(gfx._stack_key)
    assert "layers.items()" in src and "per_lock.get(lid" in src


def test_the_fx_stack_key_changes_with_each_input():
    parts = ("s", {1: "a", 2: "b"})
    base = gfx._stack_key(parts, 1, 1.0, {}, ())
    assert gfx._stack_key(parts, 1, 1.0, {}, ()) == base
    assert gfx._stack_key(("s2", parts[1]), 1, 1.0, {}, ()) != base
    assert gfx._stack_key(("s", {1: "a2", 2: "b"}), 1, 1.0, {}, ()) != base
    assert gfx._stack_key(("s", {1: "a", 2: "b2"}), 1, 1.0, {}, ()) == base       # another lock's record
    assert gfx._stack_key(parts, 2, 1.0, {}, ()) != base
    assert gfx._stack_key(parts, 1, 2.54, {}, ()) != base
    assert gfx._stack_key(parts, 1, 1.0, {7: {1: "x"}}, ()) != base
    assert gfx._stack_key(parts, 1, 1.0, {7: {2: "x"}}, ()) == gfx._stack_key(parts, 1, 1.0, {7: {}}, ())
    assert gfx._stack_key(parts, 1, 1.0, {}, (3,)) != base


# ---- mesh colour per lock: what its VEX reads -----------------------------------------------------------------

def test_the_mesh_colour_key_holds_every_read_of_its_vex():
    src = _build_src()
    body = _vex(src, "VEX_MESH_COLOR") + ga.__dict__.get("_GHOST_PROBE", "")
    ghost = re.search(r"def _vex_ghost\(.*?\n(?=\n\n)", src, re.S).group(0)
    vex = body + ghost
    # input 1 (the spines): prim attributes only, every one of which `_prim_rows` digests, found by findattribval
    assert not re.search(r"\b(?:point|vertex|detail|npoints|primuv|xyzdist)\(\s*1\s*,", vex)
    assert set(re.findall(r'findattribval\(\s*1\s*,\s*"(\w+)"', vex)) <= {"prim"}
    # input 2 (focus): its detail `focus` alone, held as whether the lock is drawn see-through
    reads2 = set(re.findall(r'\b(?:prim|point|vertex|detail)\(\s*%\(i\)d\s*,\s*"(\w+)"', ghost))
    assert reads2 <= set(ga.MESH_COLOR_KEY_NOTE), sorted(reads2 - set(ga.MESH_COLOR_KEY_NOTE))
    assert not re.search(r"\b(?:prim|point|vertex|detail)\(\s*2\s*,", body)
    # input 0 (the part): its own values, in the part's key; channels are made values in the code (`_made_code_plain`)
    chans = set(re.findall(r'\bch[sfi]?\("\.\./(\w+)"\)', vex))
    assert chans, "the VEX reads channels"

    class _P:
        def __init__(self, v):
            self.v = v

        def eval(self):
            return self.v

        def evalAsString(self):
            return str(self.v)

    class _Top:
        def parm(self, name):
            return _P(3)
    code = ga._made_code_plain(_Top(), vex)
    assert not re.search(r'\bch[sfi]?\("\.\./', code)
    # the per-lock node reads the made mesh, the spines and focus, and the wrangle still runs for the modelled mesh
    assert '_node(sub, "python", "mesh_color_parts", [made, shown, focus])' in src
    assert "col_pick.parm(\"input\").setExpression('ch(\"../mesh_modelled\")')" in src


def test_the_split_pending_parm_is_left_out_of_every_lock_key():
    from tools.fx.grooming import config
    assert config.SPLIT_PENDING_PARM in ga._KEY_SKIP_PARMS
    src = _build_src()
    assert "config.SPLIT_PENDING_PARM" in src and "pend.hide(True)" in src


def test_every_reader_of_the_split_catches_it_up_first():
    """t169f B: the Territory split a Mesh display edit leaves to catch up is caught up (or refused) before anything
    grows from it: the views that read it, undo / redo, publish, a scene opened, Paint's views, a save, the cooks."""
    src = (ROOT / "apps" / "houdini" / "grooming_adapter.py").read_text("utf-8")

    def body(name):
        i = src.index("\ndef %s(" % name)
        j = src.index("\ndef ", i + 5)
        return src[i:j]
    for fn in ("cook_display", "undo", "set_isolate", "set_display"):
        assert "after_view_change(node)" in body(fn), fn
    assert "ensure_split(node)" in body("publish")
    assert "ensure_split(node)" in body("on_loaded")
    assert "_refuse_stale_split(top, geo, groom)" in body("cook_lock_keys")
    masks = (ROOT / "apps" / "houdini" / "grooming_masks.py").read_text("utf-8")
    assert "grooming_adapter.ensure_split(node)" in masks
    assert "hou.hipFile.addEventCallback" in body("_hook_save")
    # deferring needs: nothing grows, no Territory view, no Paint, the split's own rule
    d = body("_defer_split")
    for need in ("_grows_any", "view_wanted", "PAINT", "territory_bake"):
        assert need in d, need


# ---- the lead's review of f56b5c0 ---------------------------------------------------------------------------

def test_the_caches_beside_the_undo_limit_are_shown_with_their_caps():
    from tools.fx.grooming.layers import LayersMixin
    use = {"bytes": 2 ** 30, "limit_bytes": 2 * 2 ** 30, "live_bytes": 2 ** 29, "undo_states": 3, "undo_bytes": 2 ** 29,
           "side": [{"name": "Made mesh", "bytes": 50 * 2 ** 20, "cap": ga.MADE_KEEP_BYTES},
                    {"name": "Splits for undo", "bytes": 78 * 2 ** 20, "cap": None, "count": "12 splits, all nodes"}],
           "side_bytes": 128 * 2 ** 20, "side_cap_bytes": ga.MADE_KEEP_BYTES}
    rows = dict(LayersMixin.usage_rows(use))
    assert "outside the limit" in rows["Made mesh"] and "at most" in rows["Made mesh"]
    assert "12 splits" in rows["Splits for undo"]
    assert "Other caches" in LayersMixin.usage_text(use)
    # every cache with a cap of its own is listed by the adapter
    src = inspect.getsource(ga.side_caches)
    for cap in ("MADE_KEEP_BYTES", "MESH_COLOR_KEEP_BYTES", "STACK_KEEP_BYTES", "_wholes()", "_frozen_by_token()"):
        assert cap in src, cap


def test_a_failed_catch_up_keeps_its_error_and_waits_for_the_next_write():
    src = inspect.getsource(ga.catch_up_split)
    assert "except Exception" in src and "_CATCH_UP_FAILED[" in src and "split_error(node)" in src
    guard = inspect.getsource(ga._refuse_stale_split)
    assert guard.index("split_error(top)") < guard.index("executeDeferred")     # no retry on every cook once it failed
    # the panel says it once on the result line
    from tools.fx.grooming import controller as ctl

    class _View:
        def __init__(self):
            self.said = []

        def set_message(self, text, error=False):
            self.said.append((text, error))

    class _Ad:
        err = "ValueError: bad"

        def split_error(self, node):
            return self.err
    c = ctl.GroomController.__new__(ctl.GroomController)
    c.adapter, c.view, c.node = _Ad(), _View(), object()
    c._say_split_error()
    c._say_split_error()
    assert c.view.said == [(ctl.SPLIT_FAILED_TEXT.format(err="ValueError: bad"), True)]


def test_a_splice_refuses_geometry_with_groups():
    src = inspect.getsource(ga._splice)
    body = src.split('"""', 2)[2]
    assert "pointGroups()" in body and "primGroups()" in body and "vertexGroups()" in body
    assert body.index("return False") < body.index("plan = []")
