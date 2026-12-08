"""Territory W2 (docs/plans/grooming_territory.md): the pure parts of the node side (`grooming_territory`), no Houdini."""
import numpy as np

from apps.houdini import grooming_masks, grooming_territory as gt
from tools.fx.grooming import config, logic, model


def data_with_locks(n=3):
    d = model.GroomData()
    d.groups = [model.Group(id="g", name="g"), model.Group(id="h", name="h")]
    d.locks = [model.Lock(id=i, name=f"l{i}", group="g") for i in range(1, n + 1)]
    d.note_ids()
    return d


def test_a_lock_is_split_again_when_named_new_gone_or_its_inputs_changed():
    old = {"1": "a", "2": "b", "3": "c"}
    new = {"1": "a", "2": "B", "4": "d"}
    assert gt.changed_locks([7], old, new) == {2, 3, 4, 7}
    assert gt.changed_locks([], old, dict(old)) == set()


def test_lock_key_follows_every_input():
    base = ((0.0, 1.0, 2.0), 0.5, "g", 0.0, False, 1.0, "m")
    k = gt.lock_key(*base)
    assert k == gt.lock_key(*base)
    for i, other in enumerate(((0.0, 1.0, 2.1), 0.6, "h", None, True, 2.0, "n")):
        changed = list(base)
        changed[i] = other
        assert gt.lock_key(*changed) != k, i


def test_bake_tables_keep_owners_and_weights_over_the_largest():
    ids, ws, uneven = gt.baked_tables([[3, 1], [2], []], [[2.0, 1.0], [], []])
    assert ids == [[3, 1], [2], []]
    assert ws == [[1.0, 0.5], [1.0], []]
    assert uneven
    ids, ws, uneven = gt.baked_tables([[3, 1], [2]])
    assert ws == [[1.0, 1.0], [1.0]] and not uneven


def test_baked_point_values_are_the_mean_of_the_prims_round_the_point():
    # two quads sharing points 1 and 2
    vprim = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    vpoint = np.array([0, 1, 2, 3, 1, 4, 5, 2])
    v = gt.baked_point_values(np, [1.0, 0.0], vprim, vpoint, 7)
    assert list(v) == [1.0, 0.5, 0.5, 1.0, 0.0, 0.0, 0.0]   # point 6 is on no prim


def test_colour_by_territory_key():
    cols = {1: (1.0, 0.0, 0.0)}
    out = gt.overlay_colours([[], [1], [1, 2], [9]], cols)
    assert out == [config.TERRITORY_BARE_CD, (1.0, 0.0, 0.0), config.TERRITORY_SHARED_CD, config.TERRITORY_BARE_CD]


def test_oval_ring_is_closed_and_round():
    pts = np.array(gt.oval_ring((1.0, 2.0, 3.0), 0.5, (0.0, 1.0, 0.0), n=16, lift=0.1))
    assert len(pts) == 17 and np.allclose(pts[0], pts[-1])
    d = pts - np.array([1.0, 2.1, 3.0])
    assert np.allclose(np.linalg.norm(d, axis=1), 0.5)


def test_paint_by_selection_finds_the_layer_of_exactly_that_selection():
    d = data_with_locks()
    assert gt.pick_layer(d, [1]) == (None, None)
    one = d.add_mask(kind="territory", scope="locks", locks=[1])
    two = d.add_mask(kind="territory", scope="locks", locks=[1, 2])
    grp = d.add_mask(kind="territory", scope="group", group="g")
    paint = d.add_mask(kind="paint", parent=two.id)
    assert gt.pick_layer(d, [1]) == (one, None)
    assert gt.pick_layer(d, [2, 1]) == (two, paint)
    assert gt.pick_layer(d, [], group="g") == (grp, None)
    assert gt.pick_layer(d, [], group="h") == (None, None)
    assert gt.pick_layer(d, [3]) == (None, None)


def test_territory_by_prim_multiplies_the_layers_a_lock_is_under():
    d = data_with_locks()
    a = d.add_mask(kind="territory", scope="locks", locks=[1])
    b = d.add_mask(kind="territory", scope="group", group="g")
    off = d.add_mask(kind="territory", scope="locks", locks=[2])
    off.on = False
    baked = {a.id: [1.0, 0.5], b.id: [0.5, 0.5], off.id: [0.0, 0.0]}
    out = grooming_masks.territory_by_prim(d, None, np.array([0]), np.array([0]), 2, {1: "g", 2: "g", 3: "h"},
                                           baked=baked)
    assert set(out) == {1, 2}
    assert list(out[1]) == [0.5, 0.25]
    assert list(out[2]) == [0.5, 0.5]
    assert grooming_masks.territory_by_prim(data_with_locks(), None, np.array([0]), np.array([0]), 2, {1: "g"}) == {}


def test_an_oval_alone_changed_is_read_back_from_the_keys():
    ov1 = logic.Oval((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), 0.5, 0.25)
    ov2 = logic.Oval((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), 0.75, 0.25)
    old = {1: gt.lock_key((0, 0, 0), ov1, "g", None, False, 1.0, ""),
           2: gt.lock_key((0, 0, 0), 0.5, "g", 0.0, False, 1.0, ""),
           3: gt.lock_key((0, 0, 0), ov1, "g", None, True, 1.0, ""),
           4: gt.lock_key((0, 0, 0), ov1, "g", None, False, 1.0, "")}
    new = {1: gt.lock_key((0, 0, 0), ov2, "g", None, False, 1.0, ""),
           2: gt.lock_key((0, 0, 0), 0.5, "g", 1.0, False, 1.0, ""),      # Spread changed too
           3: gt.lock_key((0, 0, 0), ov2, "g", None, True, 1.0, ""),       # Take
           4: gt.lock_key((0, 0, 1), ov2, "g", None, False, 1.0, "")}      # root moved
    got = gt.oval_changes({1, 2, 3, 4, 5}, old, new)
    assert got == {1: ov1}
    assert gt.oval_changes({2}, {2: old[2]}, {2: old[2]}) == {2: 0.5}       # named, nothing changed


def test_a_stroke_on_baked_layers_names_only_the_prims_touched_now_or_at_the_last_split():
    key = lambda m: gt.lock_key((0.0, 0.0, 0.0), 0.5, "g", None, False, 1.0, m)
    old_keys, new_keys = {1: key("a"), 2: key("a"), 3: key("a")}, {1: key("b"), 2: key("b"), 3: key("a")}
    sig = gt.mask_signature([7], [7])
    assert sig == "7b" and gt.mask_signature([7, 8], [7]) == "7b,8"
    old = {"locks": {"1": sig, "2": "8"}, "touched": {"7": [4, 5]}}
    got = gt.mask_changes({1, 2}, old_keys, new_keys, old, {1: sig, 2: "8"}, {7: np.array([5, 6])})
    assert got == {1: [4, 5, 6]}          # 2 is under a layer that is not baked: split as any change
    # a layer added, turned off or not baked any more, or another input changed: not a stroke
    assert gt.mask_changes({1}, old_keys, new_keys, old, {1: "7b,9b"}, {}) == {}
    assert gt.mask_changes({1}, old_keys, new_keys, {}, {1: sig}, {}) == {}
    moved = {1: gt.lock_key((0.0, 0.0, 1.0), 0.5, "g", None, False, 1.0, "b")}
    assert gt.mask_changes({1}, old_keys, moved, old, {1: sig}, {}) == {}
    rec = __import__("json").loads(gt.masks_record({1: sig, 2: ""}, {7: np.array([3]), 8: np.zeros(0)}))
    assert rec == {"locks": {"1": "7b"}, "touched": {"7": [3]}}



def test_a_group_layer_is_in_the_signature_of_its_locks_even_on_a_scalp_without_groups():
    """t154 W4 (Helen: the scalp has no `group` attribute, so the rule sees one group ""): the masks apply a group's
    Territory layer by each lock's own group, so the signature must too. Without it a stroke on a new group layer over
    baked locks read as "a stroke on baked layers only" and decided again only the baked layer's touched prims: 9 prims
    under the stroke kept a lock whose mask there was 0."""
    d = data_with_locks(3)
    d.locks[2].group = "h"
    baked = d.add_mask(name="Territory l1", kind="territory", scope="locks", locks=[1])
    grp = d.add_mask(name="Territory g", kind="territory", scope="group", group="g")
    sigs = gt.lock_signatures(d, [baked, grp], [1, 2, 3], {baked.id})
    assert sigs == {1: f"{baked.id}b,{grp.id}", 2: f"{grp.id}", 3: ""}
    assert gt.lock_signatures(d, [], [1, 2], ()) == {}


def test_oval_locks_are_the_locks_of_spread_zero_with_the_oval_the_rule_split_them_by():
    """the user's call (2026-12-08): a Spread 0 lock's roots stay inside its root oval. The split lists those locks
    and their ovals (root on the skin, a, b, sa, sb) for the network: its own footprint lies up to 3 mm and 10 degrees
    off (t154 W4, Helen hair_base_22: 41 of 152 roots outside the rule's oval)."""
    assert gt.oval_locks({1: 0.0, 2: None, 3: 0.5, 4: 0.0}) == [1, 4]
    ov = logic.Oval((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), 0.5, 0.2)
    got = gt.oval_frames([4, 1], {1: (1.0, 2.0, 3.0), 4: (0.0, 0.0, 0.0)}, {1: ov, 4: 0.3})
    assert len(got) == 22
    assert got[11:] == [1.0, 2.0, 3.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.5, 0.2]
    assert got[9:11] == [0.3, 0.3]                        # a radius: a circle


def test_the_network_reads_the_names_the_split_writes():
    """grooming_territory writes, the HDA's VEX reads: the oval list and frames (whorl_tag), the owners' divisors
    (region_prims, region_cut: Share adds)"""
    import pathlib
    import re
    from apps.houdini import grooming_adapter as ga
    build = (pathlib.Path(__file__).resolve().parents[1] / "tools/fx/grooming/build_hda.py").read_text("utf-8")

    def vex(name):
        return re.search(name + r' = r?"""(.*?)"""', build, re.S).group(1)
    assert f'"{gt.ATTR_OVAL}"' in vex("VEX_WHORL_TAG") and f'"{gt.ATTR_OVAL_FRAMES}"' in vex("VEX_WHORL_TAG")
    assert f'"{ga.ATTR_OWNER_DIV}"' in vex("VEX_REGION_PRIMS") and '"owner_div"' in vex("VEX_REGION_CUT")
    assert '"oval_only"' in vex("VEX_ROOT_PICK") and '"oval_sa"' in vex("VEX_ROOT_PICK")
    assert {"oval_only", "oval_c", "oval_a", "oval_b", "oval_sa", "oval_sb"} <= ga._KEY_SKIP_ATTRIBS
