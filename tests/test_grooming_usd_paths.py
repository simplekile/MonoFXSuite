"""F2 / F3: a groom USD holds each lock at <root>/<group>/<lock> (usd_paths.py), and Publish says which prims of the
last publish are renamed or gone. The export itself: hython tests/houdini/grooming/accept_publish_paths.py."""
import json

from tools.fx.grooming import config, model, usd_paths as up


def groom(locks, groups):
    """locks: (id, name, group id[, excluded])."""
    d = model.GroomData()
    d.groups = [model.Group(i, n) for i, n in groups]
    d.locks = [model.Lock(x[0], x[1], x[2], excluded=len(x) > 3) for x in locks]
    return d


def test_prim_names_are_plain_and_valid():
    for name, prim in (("hair_back_01", "hair_back_01"), ("Tóc mái", "Toc_mai"), ("Đuôi", "Duoi"), ("a-b.c d", "a_b_c_d"),
                       ("01 left", "_01_left"), ("", "_"), ("髪", "_")):
        assert up.prim_name(name) == prim


def test_a_lock_sits_under_its_groups_shown_name():
    d = groom([(1, "a", "g1"), (2, "b", "g1"), (3, "c", ""), (4, "d", "lost")], [("g1", "Hair back")])
    p = up.prims_of(d)
    assert p.locks == {1: "Hair_back/a", 2: "Hair_back/b", 3: "no_group/c", 4: "no_group/d"}
    assert p.groups == {"g1": "Hair_back", "": "no_group"}


def test_two_names_never_share_a_prim():
    d = groom([(1, "a b", "g1"), (2, "a_b", "g1"), (3, "a.b", "g1"), (4, "a_b", "g1"), (5, "a", "g2"), (6, "x", "")],
              [("g2", "top 1"), ("g1", "top_1"), ("g3", "no_group")])
    p = up.prims_of(d)
    assert p.locks[2] == "top_1/a_b" and p.groups["g1"] == "top_1" and p.groups["g2"] == "top_1_2"  # valid as is: kept
    assert len(set(p.locks.values())) == 6 and p.locks[6] == "no_group_2/x"     # a real group has the name
    # the tree's order does not decide: dragging rows moves no prim
    d.locks.reverse()
    d.groups.reverse()
    assert up.prims_of(d) == p


def test_a_lock_left_out_is_no_prim_but_holds_its_name():
    d = groom([(1, "a b", "g"), (2, "a.b", "g")], [("g", "g")])
    before = up.prims_of(d).locks[2]
    d.locks[0].excluded = True
    assert up.prims_of(d).locks == {2: before}
    d.locks[1].excluded = True
    assert up.prims_of(d) == up.Prims({}, {})


def test_what_changed_since_the_last_publish():
    groups = [("g1", "back"), ("g2", "bang"), ("g3", "side")]
    locks = [(1, "a", "g1"), (2, "b", "g1"), (3, "c", "g2"), (4, "d", "g3"), (5, "e", "g2")]
    old = up.from_record(json.loads(json.dumps({"prims": up.prims_of(groom(locks, groups)).record()})))
    assert old == up.prims_of(groom(locks, groups))
    assert up.changes_text("v003", old, old) == "" and up.changes_text("", None, old) == ""

    def now(locks, groups):
        return up.changes_text("v003", old, up.prims_of(groom(locks, groups)))

    assert now([*locks, (9, "new", "g1")], groups) == ""
    renamed = now(locks, [("g1", "rear"), *groups[1:]])             # its locks are told by the group
    assert "1 group renamed (back -> rear)" in renamed and "lock" not in renamed
    gone = now(locks[:3] + locks[4:], groups[:2])
    assert "1 group gone (side)" in gone and "lock" not in gone     # its lock went with it
    many = now([(1, "a2", "g1"), (2, "b", "g2"), (3, "c", "g2"), (4, "d", "g3")], groups)
    assert "2 locks renamed (a -> a2, b -> bang/b)" in many and "1 lock gone (e)" in many
    assert now([(11, "a", "g1"), *locks[1:]], groups) == ""         # drawn again under the name: the prim is there
    assert now([(x[0], x[1], "n" if x[2] == "g3" else x[2]) for x in locks], [*groups[:2], ("n", "side")]) == ""


def test_the_last_publish_is_read_from_its_record(tmp_path):
    assert up.last_published(str(tmp_path), []) == ("", None)
    p = up.prims_of(groom([(1, "a", "g")], [("g", "g")]))
    for v, rec in (("v002", {"prims": p.record()}), ("v010", {"asset": "x"})):
        (tmp_path / v / config.TOOL_DATA_DIR).mkdir(parents=True)
        (tmp_path / v / config.TOOL_DATA_DIR / "publish.json").write_text(json.dumps(rec), encoding="utf-8")
    (tmp_path / "v011").mkdir()
    assert up.last_published(str(tmp_path), ["v002"]) == ("v002", p)
    assert up.last_published(str(tmp_path), ["v002", "v010", "v011", "x"]) == ("v010", None)   # the older layout


def test_the_loader_looks_where_publish_writes():
    from tools.fx.anim_loader import config as loader
    from tools.fx.anim_loader.logic import groom_targets

    assert up.ROOT == config.GROOM_USD_ROOT == loader.GROOM_ROOT != loader.GROOM_ROOT_OLD
    p = up.prims_of(groom([(1, "a", "g1"), (2, "a", "g2"), (3, "c", "")], [("g1", "bang"), ("g2", "back")]))
    written = [f"{up.ROOT}/{x}" for x in p.locks.values()]
    assert groom_targets(written) == [(w, w) for w in written]
