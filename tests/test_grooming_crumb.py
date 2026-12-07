"""A crumb of the hair mesh (a few faces, far below a lock's size) is not a lock (v0.3 patch, t139)."""
from __future__ import annotations

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config, logic
from tools.fx.grooming.logic import DetectReport, Match, MeshPiece
from tools.fx.grooming.model import GroomData, Lock

# measured, cm: the Goat's crumb (7 points, 3 faces), the shortest real lock of the Goat and of Helen
CRUMB_CM, GOAT_MIN_CM, HELEN_MIN_CM = 0.0235, 10.6, 13.16


def test_the_goat_crumb_is_one_and_the_shortest_real_locks_are_not():
    lengths = [CRUMB_CM / 100, GOAT_MIN_CM / 100, HELEN_MIN_CM / 100, 0.48]   # metre scene
    assert logic.crumb_flags(lengths, 100.0) == [True, False, False, False]


def test_the_limit_stays_far_from_both_sides():
    assert CRUMB_CM * 10 < config.CRUMB_CM < GOAT_MIN_CM / 10


def test_wrong_units_never_turn_the_whole_mesh_into_crumbs():
    # a metre scene read as centimetres: every lock "measures" under 0.5 cm, none may be dropped
    lengths = [0.106, 0.15, 0.48, 0.000235]
    assert logic.crumb_flags(lengths, 1.0) == [False, False, False, True]


def test_a_mesh_of_one_small_piece_keeps_it():
    assert logic.crumb_flags([0.002], 100.0) == [False]
    assert logic.crumb_flags([], 100.0) == []


def test_assign_pieces_never_gives_a_crumb_a_lock():
    lock = Lock(id=3, name="hair_neck_02", group="hair_neck", root=(1.0, 0.0, 0.0), length=0.00023)
    real = Lock(id=1, name="hair_neck_01", group="hair_neck", root=(0.0, 0.0, 0.0), length=0.2)
    pieces = [("", (0.0, 0.0, 0.0), 0.2), ("", (1.0, 0.0, 0.0), 0.00023)]
    assert ga.assign_pieces(pieces, [real, lock]) == [1, 3]
    assert ga.assign_pieces(pieces, [real, lock], crumbs=[False, True]) == [1, -1]


def test_detect_drops_a_stored_crumb_lock_without_making_it_missing():
    data = GroomData()
    data.locks = [Lock(id=1, name="a", group="g", root=(0.0, 0.0, 0.0), length=0.2),
                  Lock(id=3, name="c", group="g", root=(1.0, 0.0, 0.0), length=0.00023)]
    data.note_ids()
    piece = MeshPiece(index=0, name="", root=(0.0, 0.0, 0.0), length=0.2, direction=(0.0, -1.0, 0.0))
    out = ga.apply_detect(data, [piece], ["g"], DetectReport(matches=[Match(0, 1, "ok")]), crumb_ids=[3])
    assert [lk.id for lk in out.locks] == [1]
    assert out.orphans == []
    assert out.regions_stale
    assert out.next_lock_id() == 4          # its id is never used again


def test_crumb_text_names_mesh_size_and_place():
    text = logic.crumb_text([("Geo_Hair_Neck", 0.0235, (0.086, 0.275, 0.189))], stored=0)
    assert "1 piece" in text and "Geo_Hair_Neck" in text and "0.02 cm" in text and "0.086, 0.275, 0.189" in text
    assert "no hair" in text and "Detect" not in text
    assert "Detect locks" in logic.crumb_text([("", 0.02, (0, 0, 0))], stored=1)
    assert logic.crumb_text([], stored=0) == ""


# measured: (spine turning deg, spine length / mesh bbox diagonal) of the Goat's forehead tuft (a two-tipped crescent,
# 48 cm spine zigzagging over it) and the largest of each among the real locks of the Goat and Helen
FOREHEAD, REAL_MAX = (478.5, 1.94), (339.7, 1.51)


def test_a_winding_spine_is_flagged_and_real_locks_are_not():
    assert logic.winds(*FOREHEAD)
    assert not logic.winds(*REAL_MAX)
    assert not logic.winds(FOREHEAD[0], REAL_MAX[1])      # both signs, not one
    assert not logic.winds(REAL_MAX[0], FOREHEAD[1])


def test_spine_turn_sums_the_corners():
    assert logic.spine_turn([(0, 0, 0), (1, 0, 0), (2, 0, 0)]) == 0.0
    assert round(logic.spine_turn([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)])) == 180
    assert logic.spine_turn([(0, 0, 0), (0, 0, 0), (1, 0, 0)]) == 0.0


def test_winding_text_names_the_lock_and_says_what_to_do():
    text = logic.winding_text([("Geo_Hair_Forehead", 48.3, 1.94)])
    assert "Geo_Hair_Forehead" in text and "48 cm" in text and "1.9" in text and "one lock" in text
    assert logic.winding_text([]) == ""
