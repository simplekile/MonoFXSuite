"""v0.3 B2: the effects stack as the network reads it (tools/fx/grooming/effects_net.py, apps/houdini/grooming_fx.py's
pure parts) and how build_hda wires it. No Houdini."""

from __future__ import annotations

import inspect
import math

import pytest

from apps.houdini import grooming_fx
from tools.fx.grooming import config, effects_net as net, model
from tools.fx.grooming import effects as fx


def _data():
    d = model.GroomData(asset="t")
    d.groups = [model.Group(id="g", name="G", color=(1.0, 0.0, 0.0))]
    d.locks = [model.Lock(id=1, name="a", group="g", root=(0, 0, 0), length=0.2),
               model.Lock(id=2, name="b", group="g", root=(0, 0, 0), length=0.2)]
    return d


def _clumped():
    """Every lock has a Clump."""
    d = _data()
    d.put_effect("clump", ("all",), params={"blend": 0.2})
    return d


def test_units_go_to_scene_units():
    d = _data()
    d.add_effect("curl", params={"radius_cm": 0.5, "turns_per_cm": 0.2})
    d.add_effect("kink", params={"amplitude_cm": 0.3, "frequency_x": 0.6, "frequency_y": 0.9})
    d.add_effect("length", params={"mode": "add", "value": 2.0, "cull_below_cm": 1.0})
    row = net.pack_lock(d.lock_stack(1), 100.0)
    p = row["fx_p"]
    at = {k: i for i, k in enumerate(row["fx_kind"])}
    curl = p[at[net.KIND_CODES["curl"]] * net.STRIDE:][:net.STRIDE]
    assert curl[net.P0] == pytest.approx(0.005) and curl[net.P0 + 1] == pytest.approx(20.0)
    assert curl[net.P0 + 13] == config.CURL_POINTS_PER_TURN and curl[net.P0 + 14] == config.CURL_POINTS_CAP
    kink = p[at[net.KIND_CODES["kink"]] * net.STRIDE:][:net.STRIDE]
    assert kink[net.P0] == pytest.approx(0.3 * config.KINK_NOISE_GAIN / 100) and kink[net.P0 + 1] == pytest.approx(60)
    ln = p[at[net.KIND_CODES["length"]] * net.STRIDE:][:net.STRIDE]
    assert ln[net.P0] == 2 and ln[net.P0 + 2] == pytest.approx(0.02) and ln[net.P0 + 5] == pytest.approx(0.01)


def test_ramps_and_masks_are_packed():
    d = _data()
    e = d.add_effect("bend", ramp={"unit": "cm", "keys": [[0, 0], [5, 1]]},
                     params={"stiffness": {"unit": "share", "keys": [[0, 1], [1, 0.5]]}})
    d.add_effect_mask(e.id, kind="fill", value=0.5)
    stack = d.lock_stack(1)
    row = net.pack_lock(stack, 100.0)
    p = row["fx_p"][-net.STRIDE:]
    assert p[net.SLOT_MASK] == e.id                                  # read per strand root as fx_w_<id>
    off, n, unit = int(p[net.SLOT_RAMP]), int(p[net.SLOT_RAMP_N]), p[net.SLOT_RAMP_UNIT]
    assert unit == 1.0 and row["fx_r"][off:off + 2 * n] == [0.0, 0.0, 0.05, 1.0]   # cm -> scene units
    soff = int(p[net.P0 + 3])
    assert row["fx_r"][soff:soff + 4] == [0.0, 1.0, 1.0, 0.5]


def test_a_masked_effect_that_is_zero_over_a_lock_does_not_run_or_key_there():
    d = _clumped()
    e = d.add_effect("kink")
    d.add_effect_mask(e.id, kind="paint")
    stack = d.lock_stack(1)
    base_key = net.stack_key(stack, {e.id: ""})
    assert [x.kind for x in net.reaching_stack(stack, {e.id: ""})] == ["clump"]
    assert net.stack_key(stack, {e.id: "abc"}) != base_key
    assert base_key == net.stack_key(d.lock_stack(1)[:1], {})       # as if the kink did not exist
    with pytest.raises(KeyError):
        net.stack_key(stack, {})                                     # the caller has to look


def test_scope_and_order_in_the_key():
    d = _data()
    e = d.add_effect("bend", scope="locks", locks=[2])
    k1 = net.stack_key(d.lock_stack(1))
    k2 = net.stack_key(d.lock_stack(2))
    d.set_effect(e.id, params={"angle_deg": 10.0})
    assert net.stack_key(d.lock_stack(1)) == k1                     # an edit of an effect off the lock: same key
    assert net.stack_key(d.lock_stack(2)) != k2
    d.set_effect(e.id, name="renamed")
    k2b = net.stack_key(d.lock_stack(2))
    d.set_effect(e.id, name="other")
    assert net.stack_key(d.lock_stack(2)) == k2b                     # the name is not in the key


def test_solo_is_a_view_of_the_stack():
    d = _data()
    e = d.add_effect("kink")
    soloed = net.pack_lock(d.lock_stack(1, solo=(e.id,)), 100.0)
    assert soloed["fx_kind"] == [net.KIND_CODES["kink"]]


def test_solo_keeps_the_locks_shape_so_a_lock_with_only_the_soloed_effect_keeps_its_key():
    """Solo hides the other effects; the lock's own shape (Section shape, Lock tilt) keeps running, so soloing the one
    effect of a lock changes nothing there (it regrew all 61 Helen locks before, t109)."""
    d = _data()
    d.locks[0].tilt = d.locks[1].tilt = [0.0, 0.5]
    kink = d.add_effect("kink", scope="locks", locks=[1])
    bend = d.add_effect("bend", scope="locks", locks=[2])
    view = grooming_fx.solo_view([kink.id])
    assert set(config.EFFECT_BASE_IDS.values()) <= set(view) and kink.id in view and bend.id not in view
    assert grooming_fx.solo_view([]) == ()
    for lid in (1, 2):
        whole = grooming_fx.lock_arrays(d, lid, 100.0, {})
        soloed = grooming_fx.lock_arrays(d, lid, 100.0, {}, view)
        if lid == 1:
            assert soloed == whole                       # its only added effect is the soloed one: same key
        else:
            assert soloed[1] != whole[1]                 # the bend is hidden
            assert soloed[0]["fx_kind"] == [net.KIND_CODES[k] for k in ("tilt",)]


def test_a_drag_preview_curls_with_fewer_points():
    """While a slider drags a curled lock its preview resamples at CURL_DRAG_POINTS_PER_TURN; the release at 16."""
    d = _data()
    d.add_effect("curl")
    p = net.pack_lock(d.lock_stack(1), 100.0)["fx_p"][-net.STRIDE:]
    assert p[net.P0 + 13] == config.CURL_POINTS_PER_TURN and p[net.P0 + 17] == net.CURL_DRAG_POINTS_PER_TURN
    assert net.CURL_DRAG_POINTS_PER_TURN < config.CURL_POINTS_PER_TURN
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    assert 'i@fx_drag = prim(1, "drag_seg", 0);' in src
    assert 'float ppt = detail(1, "fx_drag", 0) > 0 ? p[FX_P0 + 17] : p[FX_P0 + 13];' in src


def test_section_tables_and_flags():
    d = _data()
    d.locks[0].overrides["section"] = {"keys": [{"u": 0, "shape": "star"}, {"u": 1, "shape": "box", "aspect": 0.3}],
                                      "override_mesh": True}
    row = net.pack_lock(d.lock_stack(1), 100.0)
    assert row["fx_kind"][0] == net.KIND_CODES["section"]
    assert row["fx_sec"] == [1.0, 1.0, 1.0]
    assert row["fx_sec_u"] == [0.0, 1.0] and row["fx_sec_a"] == [-1.0, 0.3]
    assert len(row["fx_sec_R"]) == 2 * config.SECTION_RAYS
    d.set_effect(d.base_effect("section").id, amount=0.5)
    assert net.pack_lock(d.lock_stack(1), 100.0)["fx_sec"][2] == 0.0          # partial: the made mesh's envelope
    # a key naming a drawn outline that is gone reads as today's section
    keys = net.section_keys({"keys": [{"u": 0.0, "shape": "section:99"}]}, {})
    assert keys[0][1] == pytest.approx(list(fx.box_table()))


def test_effects_that_move_nothing_do_not_run_or_key():
    """Frizz 0, Length x1: the network writes nothing for them, so they are left out: a Frizz of 0 edited recooks
    nothing (t109: it regrew all 61 Helen locks, 1 changed)."""
    d = _clumped()
    fr, = d.put_effect("frizz", ("all",), params={"value": 0.0})
    le, = d.put_effect("length", ("all",))
    row, key = grooming_fx.lock_arrays(d, 1, 100.0, {})
    assert [net.KIND_CODES["clump"]] == row["fx_kind"]
    d.set_effect(fr.id, params={"amplitude": 0.009})
    assert grooming_fx.lock_arrays(d, 1, 100.0, {})[1] == key
    d.set_effect(fr.id, params={"value": 0.3})
    assert grooming_fx.lock_arrays(d, 1, 100.0, {})[0]["fx_kind"] == [net.KIND_CODES[k] for k in ("clump", "frizz")]
    for lm, runs in ((1.0, False), (1.00004, False), (0.0, False), (0.9, True)):
        d.set_effect(le.id, params={"value": lm})
        kinds = grooming_fx.lock_arrays(d, 1, 100.0, {})[0]["fx_kind"]
        assert (net.KIND_CODES["length"] in kinds) == runs, lm
    d.remove_effect(le.id)
    e = d.add_effect("kink", params={"amplitude_cm": 0.0})
    assert not net.acts(next(x for x in d.lock_stack(1) if x.id == e.id))
    b = d.add_effect("bend", params={"angle_deg": 0.0})
    assert not net.acts(next(x for x in d.lock_stack(1) if x.id == b.id))
    ln = d.add_effect("length", params={"value": 1.0, "cull_below_cm": 2.0})
    assert net.acts(next(x for x in d.lock_stack(1) if x.id == ln.id))   # it culls


def test_a_lock_not_in_the_data_runs_nothing():
    d = _data()
    row, key = grooming_fx.lock_arrays(d, 99, 100.0, {})
    assert row["fx_n"] == 0 and key == ""
    row, key = grooming_fx.lock_arrays(d, -1, 100.0, {})
    assert row["fx_n"] == 0 and key == ""


def test_seed_fits_a_float32():
    d = _data()
    d.add_effect("kink", seed=config.EFFECT_SEED_MAX)
    p = net.pack_lock(d.lock_stack(1), 1.0)["fx_p"][-net.STRIDE:]
    assert 0 <= p[net.SLOT_SEED] < 2 ** 24 and float(int(p[net.SLOT_SEED])) == p[net.SLOT_SEED]


def test_layer_digest():
    assert grooming_fx.layer_digest([0.0, 0.0]) == ""
    assert grooming_fx.layer_digest([]) == ""
    a = grooming_fx.layer_digest([0.0, 0.5])
    assert a and a != grooming_fx.layer_digest([0.0, 0.25])


def test_key_skip_and_solo_parm():
    from apps.houdini import grooming_adapter as ga
    for name in ("fx_kind", "fx_p", "fx_key", "gfx_n", "gfx_sec_R"):
        assert name in ga._KEY_SKIP_ATTRIBS                          # the key takes fx_key itself, after the roots'
    assert grooming_fx.SOLO_PARM in ga._KEY_SKIP_PARMS
    assert dict(ga.loaded_resets(True))[grooming_fx.SOLO_PARM] == ""


def test_the_loop_runs_the_stack():
    pytest.importorskip("hou")         # build_hda needs hou
    from tools.fx.grooming import build_hda
    body = inspect.getsource(build_hda._effects_stack) + inspect.getsource(build_hda._fx_pass)
    for name in ("fx_begin", "fx_meta", "fx_cur", "fx_switch", "fx_end", "fx_any", "strand_tilt", "fx_length",
                 "fx_frizz", "fx_curl", "fx_kink", "fx_bend", "fx_section"):
        assert '"%s"' % name in body, name


def test_switch_order_is_the_kind_codes():
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    line = next(x for x in src.splitlines() if '"fx_switch", [' in x)
    order = line.split("[", 1)[1].split("]", 1)[0].split(", ")
    want = {1: "sec_out", 2: "l3", 3: "tilt", 4: "length", 5: "frizz", 6: "curl", 7: "kink", 8: "bend"}
    assert order[0] == "fb"
    for code, name in want.items():
        assert order[code] == name
    assert net.KIND_CODES == {"section": 1, "clump": 2, "tilt": 3, "length": 4, "frizz": 5, "curl": 6, "kink": 7,
                              "bend": 8}


def test_the_cache_keeps_what_grooming_check_reads_and_output_1_does_not():
    """The lead's call for B4: fit_blend and the clump levels' ids stay on the cached strands; output 1 (groom_attribs)
    keeps the contract only, so they never reach it."""
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    assert 'CACHE_KEEP_ATTRIBS = ("fit_blend", "fit_u0")' in src
    clean = src[src.index('lock_clean = _node(sub, "attribdelete", "lock_clean"'):]
    clean = clean[:clean.index("\n    nothing = ")]
    assert "clumpid2" not in clean and "clumpid3" not in clean
    assert "a not in CACHE_KEEP_ATTRIBS" in clean
    assert {"fit_blend", "fit_u0"} <= set(config.LOOP_ONLY_ATTRIBS)    # so only CACHE_KEEP_ATTRIBS keeps them
    strip = src[src.index('strip = _node(sub, "attribdelete", "groom_attribs"'):]
    strip = strip[:strip.index('rest = _node(sub, "null", "GROOM_REST"')]
    assert 'keep = " ".join("^" + a for a in config.GROOM_ATTRIBS' in src and '"* {keep}"' in strip
    # every class gets the pattern while it carries an attribute to delete (no "no match" warning when none)
    assert all(p in strip for p in ('"ptdel"', '"primdel"', '"vtxdel"', '"dtldel"'))
    assert 'kept = tuple(config.GROOM_ATTRIBS) + ("pCaptPts", "pCaptWeights", "P")' in strip


def test_root_fade_is_short():
    assert 0 < net.ROOT_FADE_CM <= 2.0 and not math.isnan(net.ROOT_FADE_CM)


def test_kink_gain_follows_the_cycles_a_strand_spans():
    """t109 round 3 (the lead's call): the measured ratio of the reached to the asked amplitude, ratio(c) = 1 - 0.75
    exp(-sqrt(c / 0.8)), is undone per strand; many cycles keep v0.3's x 2.18 alone, few get more."""
    assert net.kink_gain(100.0) == pytest.approx(1.0, abs=1e-4)
    assert net.kink_gain(12.0) == pytest.approx(1.0 / (1.0 - 0.75 * math.exp(-math.sqrt(15.0))))
    assert net.kink_gain(0.3) > net.kink_gain(2.5) > net.kink_gain(12.0) > 1.0
    assert net.kink_gain(0.0) == net.kink_gain(net.KINK_GAIN_CYCLES_MIN) < 2.0       # held: no runaway gain
    d = _data()
    d.add_effect("kink")
    p = net.pack_lock(d.lock_stack(1), 100.0)["fx_p"][-net.STRIDE:]
    assert (p[net.P0 + 6], p[net.P0 + 7], p[net.P0 + 8]) == (net.KINK_GAIN_A, net.KINK_GAIN_B, net.KINK_GAIN_CYCLES_MIN)
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    assert "float cyc = max(0.5 * (fx + fy) * L, p[FX_P0 + 8]);" in src
    assert "A /= 1.0 - p[FX_P0 + 6] * exp(-sqrt(cyc / p[FX_P0 + 7]));" in src


def test_a_partial_curl_resample_keeps_each_strand_one_run_of_points():
    """t113's blocker: Resample appends the strands it rebuilds, so with some strands of a lock resampled and others
    not, points were out of strand order and every contiguous reader saw strands flung 20 cm. Sorted by vertex order."""
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    assert 'nd("sort", "fx_curl_res_order", [res], ptsort="vtxord")' in src       # W3: _fx_pass's node maker
    assert 'nd("switch", "fx_curl_res_any", [rule, res_sorted])' in src


def test_a_reshaped_locks_made_mesh_keeps_only_the_rays_its_shape_needs():
    """t113 nit 3: 128 rays a ring (6,146 prims a lock) -> the rays a simplification of each key's outline keeps."""
    def rays(shape, envelope=False):
        return net.section_rays([fx.key_table(shape)], envelope=envelope)
    # 32 and 25 of them until 2026-12-17: over the cap now (test_grooming_mesh_rays.py)
    assert len(rays({"u": 0, "shape": "ellipse"})) == len(rays({"u": 0, "shape": "box", "roundness": 0.2})) == 24
    assert 4 <= len(rays({"u": 0, "shape": "diamond"})) <= 8
    star = {"u": 0, "shape": "star", "points": 5, "inner": 0.45}
    assert 10 <= len(rays(star)) <= 24 and set(rays(star)) <= set(rays(star, envelope=True))
    # a key per u: the union, the same rays on every ring
    diamond = {"u": 0, "shape": "diamond"}
    both = net.section_rays([fx.key_table(diamond), fx.key_table(star)])
    assert set(rays(diamond)) | set(rays(star)) == set(both)
    d = _data()
    d.locks[0].overrides["section"] = {"keys": [star], "override_mesh": True}
    row = net.pack_lock(d.lock_stack(1), 100.0)
    assert row["fx_sec_rays"] == rays(star) and "fx_sec_rays" in net.ARRAY_ATTRIBS
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    assert 'rays = prim(2, pre + "fx_sec_rays", fp);' in src
    assert "float qs = 2 * M_PI * rays[j] / KR;" in src and "float rr = R[rays[j]] * length(dir);" in src   # shape rays


def test_a_length_places_its_points_in_parallel_and_a_classic_one_keeps_v02b_code():
    """t113 should fix 3: v0.2b's cut-or-extend loop cost ~330 ns a point on a curled lock. A Length only sets
    the strand's factor (fx_lm) and fx_length_points places each point; a classic one (SLOT_BASE 1, converted from
    schema 19's base Length) keeps the loop."""
    d = _data()
    d.put_effect("length", ("all",), params={"value": 0.8}, classic=True)
    d.put_effect("length", ("all",), params={"value": 0.7})
    st = d.lock_stack(1)
    rows = [net.pack_effect(e, 100.0, [])[0] for e in st if e.kind == "length"]
    assert [r[net.SLOT_BASE] for r in rows] == [1.0, 0.0]
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    assert "if (p[9] < 0.5) {" in src and "f@fx_lm = lm;" in src and "PRIMUV_UNITLEN_TO_UNIT" in src
    assert 'w("fx_length_points", VEX_FX_LENGTH_POINTS, POINT, [length_f])' in src
    assert net.SLOT_BASE == 9 < net.P0


def test_the_strands_under_the_top_effect_are_keyed_and_reused():
    """B2 round 8 (t113 should fix 3): a lock with 2 effects or more gets the digest of its stack without the top effect;
    lock_keys turns it into the prefix key, fx_start and fx_load; the loop loads the prefix and runs the top effect
    alone. W3: a lock of one effect too (its strands before any effect), so adding a second effect
    loads them; the loads and stores are outside the compiled loop (loop_feed, the emissions, loop_store)."""
    d = _clumped()
    row, key = grooming_fx.lock_arrays(d, 1, 100.0, {})
    assert row["fx_pkey"] == config.FX_NO_EFFECT_KEY            # one effect (the Clump): its strands before it
    d.add_effect("curl")
    row1, _ = grooming_fx.lock_arrays(d, 1, 100.0, {})
    assert row1["fx_pkey"] == net.stack_key(d.lock_stack(1)[:1])   # the stack under the Curl: the Clump
    e = d.add_effect("length", params={"value": 0.7})
    row2, k2 = grooming_fx.lock_arrays(d, 1, 100.0, {})
    d.set_effect(e.id, params={"value": 0.6})
    row3, k3 = grooming_fx.lock_arrays(d, 1, 100.0, {})
    assert k3 != k2 and row3["fx_pkey"] == row2["fx_pkey"] != ""  # an edit of the top effect keeps the prefix
    assert {"fx_pkey", "fx_prefix_key", "fx_start", "fx_load"} <= grooming_fx.KEY_SKIP_ATTRIBS
    from apps.houdini import grooming_adapter as ga
    assert ga.PREFIX_MODE == "under:" and callable(ga.cook_loop_feed) and callable(ga.cook_loop_store)
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    for frag in ('_feed_take(sub, "fx_prefix_load", feed_in, begin, config.LOOP_FEED["under"])',
                 '"fx_src", [tags, load]', 'prim("../foreach_begin", 0, "fx_load", 0)',
                 'max(prim("../foreach_begin", 0, "fx_n", 0) - 1 - ',
                 'tap("emit_under", tap_under, config.LOOP_EMIT["under"]',
                 'tap("emit_top", tap_top, config.LOOP_EMIT["top"], has_stack)',
                 '_compile_loop(sub, body, begin, end, inner)'):
        assert frag in src, frag


def test_loop_feed_and_emissions_name_the_same_kinds():
    """W3: what loop_feed packs and loop_store keeps is told apart by small numbers shared through config."""
    assert set(config.LOOP_FEED.values()) == {1, 2}
    assert sorted(config.LOOP_EMIT.values()) == [0, 1, 2, 3, 4] and config.LOOP_EMIT["strands"] == 0
    assert config.FX_NO_EFFECT_KEY


def test_clump_profiles_reach_hair_clumps_ramp():
    """A clump level's Profile is Hair Clump's Clump Profile ramp: CLUMP_PROFILE_SLOTS points (u, v, basis) in fx_r, the
    last one repeated, or Hair Clump's own default (B-spline) when it has none; each level's hairclump reads every point
    (`fx_pf<level>`). Stray share / amount and Preserve length go to hairclump as they are."""
    d = _data()
    prof = {"unit": "share", "keys": [[0, 0.2], [0.5, 0.9], [1, 0.0]]}
    d.add_effect("clump", params={"levels": [{"size": 0.004, "tightness": 0.5},
                                             {"size": 0.002, "tightness": 0.7, "profile": prof}],
                                  "stray_rate": 0.4, "stray_amount": 0.6, "preserve_length": False})
    row = net.pack_lock(d.lock_stack(1), 100.0)
    p, r = row["fx_p"][-net.STRIDE:], row["fx_r"]
    assert (p[net.P0 + 2], p[net.P0 + 3], p[net.P0 + 4]) == (pytest.approx(0.6), pytest.approx(0.4), 0.0)
    n = config.CLUMP_PROFILE_SLOTS
    off0, off1 = int(p[net.P0 + 9]), int(p[net.P0 + 10])
    assert (p[net.P0 + 12], p[net.P0 + 13], p[net.P0 + 14]) == (n, n, 0.0)         # no third level: no points
    want = [x for u, v, _b in config.CLUMP_PROFILE_DEFAULT for x in (u, v, 5.0)]
    assert r[off0:off0 + 3 * n] == want + want[-3:] * (n - 4)
    assert r[off1:off1 + 3 * n] == [0.0, 0.2, 1.0, 0.5, 0.9, 1.0] + [1.0, 0.0, 1.0] * (n - 2)
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    assert 'setdetailattrib(0, "fx_pf" + itoa(L), pf);' in src
    assert 'c.parm("clumpprofile").set(config.CLUMP_PROFILE_SLOTS)' in src
    assert '\'detail("%s", "fx_pf%d", %d)\' % (cur, level, 3 * i + k)' in src
    assert 'c.parm("strayamount").setExpression(\'detail("%s", "fx_stray_amount", 0)\' % cur)' in src
    assert 'if(detail("%s", "fx_stray_rate"' not in src


def test_a_clump_profile_is_cleaned_to_what_hair_clump_takes():
    many = {"unit": "share", "keys": [[i / 11, 1 - i / 11] for i in range(12)]}
    got = fx.clean_profile(many)
    assert len(got["keys"]) == config.CLUMP_PROFILE_KEYS and got["keys"][-1] == [1.0, 0.0]
    assert fx.clean_profile({"unit": "cm", "keys": [[0, 1], [5, 0]]}) is None     # Hair Clump's ramp has no cm
    assert fx.clean_profile(None) is None
    params = fx.clean_params("clump", {"levels": [{"size": 0.01, "profile": many}]})
    assert len(params["levels"][0]["profile"]["keys"]) == config.CLUMP_PROFILE_KEYS
    assert fx.default_params("clump")["stray_amount"] == 1.0                     # Hair Clump's Stray Amount default


@pytest.mark.parametrize("basis", ["constant", "catmull-rom", "monotonecubic", "bezier", "bspline", "hermite"])
def test_every_ramp_of_every_effect_packs_with_an_interpolation(basis):
    from tools.fx.grooming import ramp_curve
    r = {"unit": "share", "keys": [[0.0, 0.1, basis], [0.3, 0.9, basis], [0.5, 0.8], [1.0, 0.2, basis]]}
    flat = {"unit": "share", "keys": [[0.0, 1.0, basis], [1.0, 1.0, basis]]}
    d = _data()
    for kind in ("clump", "length", "frizz", "curl", "kink", "bend"):
        d.add_effect(kind, ramp=r)
    d.add_effect("curl", params={"radius_ramp": r, "turns_ramp": r}, ramp=flat)
    d.add_effect("bend", params={"stiffness": r})
    row = net.pack_lock(d.lock_stack(1), 100.0)
    assert row["fx_n"] >= 6 and all(isinstance(x, float) for x in row["fx_r"])
    curl = next(e for e in d.lock_stack(1) if e.kind == "curl" and e.params["turns_ramp"])
    top = max(ramp_curve.curve(r["keys"])(i / 500) for i in range(501))
    assert fx.curl_turns_max(curl.params) == pytest.approx(curl.params["turns_per_cm"] * top, abs=1e-3)


# ---------------------------------------------------------------------------------------------------------------------
# t251: Length / Frizz per clump
# ---------------------------------------------------------------------------------------------------------------------
def _slot(row, kind):
    at = row["fx_kind"].index(net.KIND_CODES[kind])
    return row["fx_p"][at * net.STRIDE + net.PER_CLUMP_SLOT[kind]]


def test_per_is_strand_by_default_and_cleaned():
    assert fx.default_params("length")["per"] == "strand" and fx.default_params("frizz")["per"] == "strand"
    assert fx.clean_params("length", {"per": "clump"})["per"] == "clump"
    assert fx.clean_params("frizz", {"per": "lock"})["per"] == "strand"            # garbage: the default
    assert fx.clean_params("frizz", {})["per"] == "strand"                         # an older groom: per strand


def test_per_strand_keeps_the_keys_older_builds_made():
    d = _clumped()
    d.add_effect("frizz", params={"value": 0.5})
    e = d.lock_stack(1)[-1]
    old = fx.LockEffect(**{**e.__dict__, "params": {k: v for k, v in e.params.items() if k != "per"}})
    assert e.digest() == old.digest()
    clump = fx.LockEffect(**{**e.__dict__, "params": {**e.params, "per": "clump"}})
    assert clump.digest() != e.digest()


def test_per_clump_is_packed_only_after_a_clump():
    d = _clumped()
    d.add_effect("length", params={"random_min": 0.8, "per": "clump"})
    d.add_effect("frizz", params={"value": 0.5, "per": "clump"})
    stack = d.lock_stack(1)
    row = net.pack_lock(stack, 100.0)
    assert _slot(row, "length") == 1.0 and _slot(row, "frizz") == 1.0
    assert all(net.per_clump(stack, e.id) for e in stack if e.kind in ("length", "frizz"))
    strand = _clumped()
    strand.add_effect("length", params={"random_min": 0.8})
    assert _slot(net.pack_lock(strand.lock_stack(1), 100.0), "length") == 0.0


def test_per_clump_falls_back_to_per_strand_above_any_clump():
    d = _data()
    ln = d.add_effect("length", params={"random_min": 0.8, "per": "clump"})
    stack = d.lock_stack(1)
    assert _slot(net.pack_lock(stack, 100.0), "length") == 0.0
    assert net.per_clump(stack, ln.id) is False and net.per_clump(stack, 999) is None
