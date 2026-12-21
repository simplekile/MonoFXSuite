"""Motion "Modelled mesh" per lock, the pure part (`tools/fx/grooming/modelled.py`): the animated cards matched to the
rest hair mesh by mesh name, per-lock status and the report's lines."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from tools.fx.grooming import config, model, modelled, shot


def _rest():
    # two card meshes: Geo_HairBack (points 0-5, pieces 0 and 1), Geo_HairBang (points 6-8, piece 2)
    names = ["Geo_HairBack"] * 6 + ["Geo_HairBang"] * 3
    P = np.arange(27, dtype=float).reshape(9, 3)
    pieces = {1: np.array([0, 1, 2]), 2: np.array([3, 4, 5]), 3: np.array([6, 7, 8])}
    return names, P, pieces


def test_modelled_ids_reads_the_lock_motion() -> None:
    locks = [SimpleNamespace(id=4, motion=config.MOTION_MODELLED_MESH), SimpleNamespace(id=2, motion="rig_mesh"),
             SimpleNamespace(id=1, motion=config.MOTION_MODELLED_MESH)]
    assert modelled.modelled_ids(locks) == [1, 4]


def test_cards_by_name_in_any_order_of_meshes() -> None:
    names, P, _ = _rest()
    # input 2 holds the bang first, then the back, each moved +100
    an = ["Geo_HairBang"] * 3 + ["Geo_HairBack"] * 6
    aP = np.concatenate([P[6:], P[:6]]) + 100.0
    got, cov, by = modelled.card_points(names, an, aP, P)
    assert cov.all() and np.allclose(got, P + 100.0)
    assert by == {"Geo_HairBack": (6, 6), "Geo_HairBang": (3, 3)}


def test_a_missing_or_recounted_mesh_covers_nothing_of_it() -> None:
    names, P, pieces = _rest()
    got, cov, by = modelled.card_points(names, ["Geo_HairBack"] * 6, P[:6] + 1.0, P)
    assert cov[:6].all() and not cov[6:].any()
    assert np.allclose(got[6:], P[6:])                     # rest where not covered
    st = modelled.lock_status([1, 3], pieces, set(), cov, got, names, by)
    assert st[1] == (modelled.FOLLOWS, "Geo_HairBack")      # its card, for the panel's line
    assert st[3][0] == modelled.NO_CARD and "Geo_HairBang is not in input 2" in st[3][1]
    got, cov, by = modelled.card_points(names, ["Geo_HairBack"] * 6 + ["Geo_HairBang"] * 2,
                                        np.zeros((8, 3)), P)
    st = modelled.lock_status([3], pieces, set(), cov, got, names, by)
    assert st[3][0] == modelled.COUNT and "2 points in input 2, 3 at rest" in st[3][1]


def test_unnamed_meshes_match_as_one_by_count() -> None:
    _names, P, _ = _rest()
    got, cov, _ = modelled.card_points([""] * 9, [""] * 9, P * 2, P)
    assert cov.all() and np.allclose(got, P * 2)
    got, cov, _ = modelled.card_points([""] * 9, [""] * 8, P[:8], P)
    assert not cov.any()


def test_drawn_no_piece_and_non_finite_locks_do_not_follow() -> None:
    names, P, pieces = _rest()
    got, cov, by = modelled.card_points(names, names, P.copy(), P)
    got[4] = np.nan
    st = modelled.lock_status([1, 2, 5, 9], pieces, {5}, cov, got, names, by)
    assert st[1][0] == modelled.FOLLOWS
    assert st[2][0] == modelled.NOT_FINITE
    assert st[5][0] == modelled.DRAWN
    assert st[9][0] == modelled.NO_PIECE


def test_zones_follow_the_lock_kind() -> None:
    kinds = {1: ("hair_back_01", shot.KIND_BACK), 2: ("hair_bang_02", shot.KIND_BANG)}
    z = modelled.zones([1, 2, 3], kinds)
    assert z[1] == shot.ROOT_ZONES[shot.KIND_BACK] and z[2] == shot.ROOT_ZONES[shot.KIND_BANG]
    assert z[3] == shot.ROOT_ZONES[shot.KIND_BASE]


def test_lines_count_the_locks_at_rest() -> None:
    assert modelled.lines({}, {}) == ("", [])
    names = {1: "hair_back_01", 2: "hair_back_02", 3: "hair_bang_03"}
    line, info = modelled.lines({1: (modelled.FOLLOWS, "")}, names)
    assert line == "" and info == ["1 lock on Modelled mesh follows their card in input 2"]
    st = {1: (modelled.FOLLOWS, ""), 2: (modelled.NO_CARD, "card mesh Geo_HairBack is not in input 2"),
          3: (modelled.NO_CARD, "card mesh Geo_HairBack is not in input 2")}
    line, info = modelled.lines(st, names)
    assert line == "2 Modelled-mesh locks at rest (card mesh Geo_HairBack is not in input 2)"
    assert "hair_bang_03: Modelled mesh, card mesh Geo_HairBack is not in input 2: at rest on the skin" in info
    st[3] = (modelled.DRAWN, "drawn on the skin, it has no card")
    line, _ = modelled.lines(st, names)
    assert line.endswith("(see the node info)")
    assert "·" not in line + "".join(info)


def test_the_value_survives_the_record() -> None:
    d = model.GroomData()
    d.locks.append(model.Lock(id=1, name="hair_back_01", group=0, motion=config.MOTION_MODELLED_MESH))
    back = model.GroomData.from_json(d.to_json())
    assert back.lock(1).motion == config.MOTION_MODELLED_MESH


# ---- the network half (build_hda.py `_mm_cards`, `_mm_branch`); checked in hython by accept_v04_modelled.py ----

def _build_src() -> str:
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return open(os.path.join(root, "tools", "fx", "grooming", "build_hda.py"), encoding="utf-8").read()


def _shot_src() -> str:
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return open(os.path.join(root, "apps", "houdini", "grooming_shot.py"), encoding="utf-8").read()


def _mm_net() -> str:
    src = _build_src()
    return src[src.index("def _mm_cards"):src.index("def _copy_loop")]


def test_every_modelled_mesh_node_sits_behind_mm_count():
    net = _mm_net()
    src = _build_src()
    assert "MM_ON_EXPR = 'if(detail(\"../MM_LOCKS\", \"mm_count\", 0) > 0, 1, 0)'" in src
    # the cards, the rest names and both outputs' branches; and the rig-topology gate of the deform switches
    for name in ('"mm_src", [empty, pick]', '"mm_rest_src", [empty, rest_named]', 'prefix + "_on", [rig_out, put]',
                 '"mm_topo", [sub.node("mm_empty"), topo]'):
        assert name in net, name
    assert net.count("setExpression(MM_ON_EXPR)") == 4


def test_both_outputs_put_the_modelled_locks_back_into_the_rig_path():
    net = _mm_net()
    assert '_mm_branch(sub, "groom_mm", sub.node("GROOM_REST"), groom, anim_cards, mm_fk)' in net
    assert '_mm_branch(sub, "disp_mm", sub.node("hair_cache"), disp, anim_cards, mm_fk)' in net
    assert 'rig_shot_in.setInput(3, anim_cards)' in net
    # the piece deform of v0.2b on the cards: the same VEX, ANIM_CARDS in ANIM_HAIR's place
    assert '"mm_piece_fit", VEX_PIECE_FIT' in net and '"mm_piece_fk", VEX_PIECE_FK' in net
    assert 'VEX_PIECE_ROOT, PRIM, [bind, sub.node("mesh_pu"), anim_cards]' in net


def test_a_packed_input_with_tubes_takes_the_rig_path_only_with_a_modelled_lock():
    src = _build_src()
    assert ("MM_DEFORM_OK_EXPR = 'detail(\"../ANIM_HAIR\", \"deform_ok\", 0) * "
            "(1 - detail(\"../mm_topo\", \"rig_input\", 0))'") in src
    net = _mm_net()
    assert 'for name in ("groom_deform_ok", "deform_ok"):' in net


def test_the_put_copies_only_locks_whose_card_is_there():
    src = _build_src()
    at = src.index("VEX_MM_PUT_PREP = ")
    prep = src[at:src.index('"""', src.index('"""', at) + 3)]
    assert 'detail(2, "mm_ok")' in prep and 'findattribval(1, "prim", "mm_src", @primnum)' in prep
    at = src.index("VEX_MM_PUT = ")
    put = src[at:src.index('"""', src.index('"""', at) + 3)]
    assert 'prim(0, "mm_put_mp", vertexprim(0, vt))' in put
    assert "vector x = point(1, \"P\", primpoint(1, mp, vertexprimindex(0, vt)))" in put   # typed read
    assert "setpointattrib(" not in prep + put                  # t224: a point wrangle writes the points
    assert 'primdel="mm_put_mp"' in src


# W8 F3 (t220): what makes a Modelled-mesh frame cheaper must not change it

def test_a_kept_name_match_gives_the_same_cards() -> None:
    names, P, _ = _rest()
    for an, aP in ((["Geo_HairBang"] * 3 + ["Geo_HairBack"] * 6, np.concatenate([P[6:], P[:6]]) + 100.0),
                   (["Geo_HairBack"] * 5, P[:5] + 1.0),                     # recounted: covers nothing of it
                   ([""] * 9, P * 2.0)):                                   # unnamed one side: one mesh by count
        index = modelled.card_index(names if an[0] else [""] * 9, an)
        want = modelled.card_points(names if an[0] else [""] * 9, an, aP, P)
        got = modelled.card_points(None, None, aP, P, index=index)
        assert np.array_equal(got[0], want[0]) and np.array_equal(got[1], want[1]) and got[2] == want[2]
    # the caller's kept arrays are not changed by a frame
    index = modelled.card_index(names, names)
    got = modelled.card_points(names, names, P + 5.0, P, index=index)
    got[1][:] = False
    got[2].clear()
    assert index[2].all() and index[3]


def test_the_cards_cook_keeps_its_rest_side_until_an_input_cooks_again() -> None:
    src = _shot_src()
    body = src[src.index("def cook_cards"):src.index("def _cards_rest")]
    assert "ins[1].sessionId(), ins[1].cookCount(), ins[2].sessionId(), ins[2].cookCount(), tuple(ids)" in body
    assert 'kept.get("anim_names") != anim_names' in body and "_blank_points(geo, len(P))" in body
    assert "createPoints([hou.Vector3()] * len(P))" not in body           # 0.41 s a frame on Helen's cards


def test_the_piece_fit_reads_only_the_modelled_locks_windows():
    net = _mm_net()
    assert '"mm_piece_samples", VEX_MM_PIECE_SAMPLES, POINT, [sub.node("piece_samples"), mm_locks]' in net
    assert '"mm_piece_fit", VEX_PIECE_FIT, POINT, [samples, anim_cards, sub.node("piece_rest")]' in net
    src = _build_src()
    at = src.index("VEX_MM_PIECE_SAMPLES = ")
    vex = src[at:src.index('"""', src.index('"""', at) + 3)]
    assert 'detail(1, "mm_ids")' in vex and "i[]@idx = {}; f[]@w = {};" in vex
    # VEX_PIECE_FIT keeps its defaults for an empty window
    fit = src[src.index("VEX_PIECE_FIT = "):src.index("VEX_PIECE_FK = ")]
    assert fit.index("3@rot = ident();") < fit.index("if (len(idx) < 3) return;")
