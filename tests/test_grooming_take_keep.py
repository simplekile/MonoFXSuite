"""t168 (the lead, for the user, 2026-12-09): every root of a lock that is not Exclusive stays out of the root ovals of
its group's Exclusive locks, whatever its Root spread. Root spread > 0 let 2,363 roots of 18 Share locks into
hair_bang_07's oval on helen_edited: the split takes skin prims by their centre, and such a lock scatters on edge prims
partly inside the oval and lays start / far roots on the whole skin. The loop's `take_keep` drops them by root.
No Houdini: the VEX's oval test against the rule's, the wiring, the cache key."""

from __future__ import annotations

import importlib
import sys
import types

import numpy as np

from tools.fx.grooming import logic


def _mod(name):
    """Import a module that imports hou at the top (nothing of hou is used here)."""
    if "hou" in sys.modules:
        return importlib.import_module(name)
    sys.modules["hou"] = types.ModuleType("hou")
    try:
        return importlib.import_module(name)
    finally:
        del sys.modules["hou"]


build_hda = _mod("tools.fx.grooming.build_hda")


def _src(path):
    return open(path, encoding="utf-8").read().replace("\r\n", "\n")


def _frame(root, fp):
    """grooming_root_area.oval_frames for one lock (that module needs Houdini): root, a, b, sa, sb."""
    if isinstance(fp, logic.Oval):
        return [*root, *fp.a, *fp.b, fp.sa, fp.sb]
    return [*root, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, float(fp), float(fp)]


def _vex_inside(P, frame):
    """VEX_TAKE_KEEP's test, line for line, in numpy."""
    c, a, o = np.array(frame[0:3]), np.array(frame[3:6]), np.array(frame[6:9])
    sa, sb = max(frame[9], 1e-9), max(frame[10], 1e-9)
    n = np.cross(a, o)
    n = n / np.linalg.norm(n)
    d = P - c
    x, y, z = d @ a / sa, d @ o / sb, d @ n / max(sa, sb)
    return x * x + y * y + z * z <= 1


def test_the_vex_oval_is_the_rules_oval():
    rng = np.random.default_rng(168)
    root = (1.0, 2.0, 0.5)
    t = 0.4
    oval = logic.Oval((np.cos(t), np.sin(t), 0.0), (-np.sin(t), np.cos(t), 0.0), 0.9, 0.3)
    for fp in (oval, 0.6):                      # an oval, and a lock with a radius (a circle)
        frame = _frame(root, fp)
        P = np.asarray(root) + rng.uniform(-1.2, 1.2, (4000, 3)) * np.array([1.0, 1.0, 0.4])
        d = logic._oval_distance_rows(P, root, fp)
        keep = np.abs(d - 1.0) > 1e-9           # not on the rim itself
        assert np.array_equal(_vex_inside(P, frame)[keep], (d <= 1.0)[keep])


def test_take_keep_sits_between_the_roots_and_root_spread():
    src = open(build_hda.__file__, encoding="utf-8").read()
    assert 'take_keep = _wrangle(sub, "take_keep", VEX_TAKE_KEEP, PRIM, [roots_out, begin])' in src
    assert 'spread = _wrangle(sub, "root_spread", VEX_ROOT_SPREAD, DETAIL, [take_keep, begin])' in src
    assert 'if (!hasprimattrib(1, "take_ex")) return;' in build_hda.VEX_TAKE_KEEP
    assert "v@root_at" in build_hda.VEX_TAKE_KEEP and "removeprim(0, @primnum, 1)" in build_hda.VEX_TAKE_KEEP


def test_whorl_tag_lists_only_the_groups_exclusive_ovals_for_other_locks():
    v = build_hda.VEX_WHORL_TAG
    assert 'hasdetailattrib(1, "root_area_exclusive_frames")' in v
    assert "find(tk, i@lock_id) < 0" in v           # an Exclusive lock gets none
    assert "if (gq != g) continue;" in v            # only its own group's
    assert 'ATTR_TAKE_FRAMES = "root_area_exclusive_frames"' in _src("apps/houdini/grooming_root_area.py")


def test_take_ex_is_in_a_locks_key_only_when_not_empty():
    src = _src("apps/houdini/grooming_adapter.py")
    skip = src[src.index("_KEY_SKIP_ATTRIBS = {"):src.index("_KEY_SKIP_POINT_ATTRIBS")]
    assert '"take_ex"' in skip
    assert 'if take_ex[row]:\n            parts.append(("take_ex", take_ex[row]))' in src


def test_root_spread_hands_strip_places_out_in_root_order():
    """t202 root order: root_spread works out the strips' (s, t) places as before, keeps each strip's two edge
    strands, and hands the others out over the whole lock in the order of the roots across it."""
    from tools.fx.grooming import build_hda, config
    v = build_hda.VEX_ROOT_SPREAD
    assert config.ROOT_ORDER is True
    assert "if (1) {" in v and "@ORDER@" not in v
    assert "if (m > 1 && (r == 0 || r == m - 1)) keep[px] = 1;" in v
    assert "ps[ids[ox[r]]] = qs[ids[op[r]]]; pt[ids[ox[r]]] = qt[ids[op[r]]];" in v
    assert 'setprimattrib(0, "fit_s", pr, lerp(clamp(x[pr], -1, 1), ps[pr], spread));' in v
