"""Hair shells, D2: the Cap tool's pure part (`cap_tool.py`)."""
import numpy as np
import pytest

from tools.fx.grooming import cap_tool as ct, model, shells
from tests.test_grooming_shells import dome

KEYS = [[0.0, 23.0], [6.0, 18.0], [12.0, 15.0], [18.0, 41.0]]


def test_new_cap_keys_follow_the_hairline():
    ks = ct.new_cap_keys(24.0)
    assert [k[0] for k in ks] == [0.0, 6.0, 12.0, 18.0]
    assert [k[1] for k in ks] == list(ct.DEFAULT_HEIGHTS_MM)
    assert ct.keys_problem(ks) == ""


def test_add_key_takes_the_profile_height_and_refuses_a_fifth_or_a_close_one():
    three = KEYS[:3]
    got = ct.add_key(three, 9.0)
    assert got is not None
    ks, i = got
    assert i == 2 and ks[2] == [9.0, ct.profile_at(three, 9.0)] and 15.0 < ks[2][1] < 18.0
    assert ct.add_key(KEYS, 9.0) is None
    assert ct.add_key(three, 6.5) is None


def test_remove_key_keeps_three():
    assert ct.remove_key(KEYS, 1) == [KEYS[0], KEYS[2], KEYS[3]]
    assert ct.remove_key(KEYS[:3], 0) is None


def test_move_key_stays_between_its_neighbours():
    assert ct.move_key(KEYS, 1, 100.0)[1][0] == 11.0
    assert ct.move_key(KEYS, 2, -5.0)[2][0] == 7.0
    assert ct.move_key(KEYS, 3, 30.0)[3][0] == 30.0


def test_drag_height_up_is_higher_and_clamped():
    assert ct.drag_height(18.0, -20.0) == 28.0
    assert ct.drag_height(18.0, 20.0, scale=2.0) == 13.0
    assert ct.drag_height(2.0, 1000.0) == 0.0
    assert ct.drag_height(100.0, -1e6) == ct.HEIGHT_MAX_MM


def test_keys_problem():
    assert ct.keys_problem(KEYS[:2])
    assert ct.keys_problem([[0, 1], [0.5, 1], [5, 1]])
    assert ct.keys_problem([[0, 1], [5, -1], [9, 1]])
    assert ct.keys_problem([[0, 1], [5, float("nan")], [9, 1]])
    assert ct.keys_problem("x")
    assert ct.keys_problem(KEYS) == ""


def test_ring_lines_lie_at_the_distance_on_the_cap():
    P, T = dome()
    cap = shells.CapMesh(P[0], KEYS, P, T)
    lines = ct.ring_lines(cap, 6.0, 1.0)
    assert lines and sum(len(l) for l in lines) > 20
    for line in lines:
        r = np.linalg.norm(line - P[0], axis=1) * 100
        assert np.all(r > 6.0) and np.all(r < 6.0 + 2.0)     # out at the cap's height (18 mm) over the 6 cm ring
    assert len(lines) == 1                                    # one closed ring on a dome


def test_ring_handle_faces_the_eye_and_ring_under_finds_the_nearest():
    line = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]])
    assert np.allclose(ct.ring_handle([line], (2.1, 0.0, 1.0)), [2, 0, 0])
    rings = [[np.array([[0, 0], [100, 0]])], [np.array([[0, 20], [100, 20]])]]
    assert ct.ring_under(rings, (50, 14), 10) == 1
    assert ct.ring_under(rings, (50, 4), 10) == 0
    assert ct.ring_under(rings, (50, 40), 10) is None


def test_part_from_stroke_thins_and_refuses_a_dab():
    pts = [(x / 1000.0, 0.0, 0.0) for x in range(0, 101)]   # 10 cm in 1 mm steps (metres)
    part = ct.part_from_stroke(pts, 100.0)
    assert 19 <= len(part["points"]) <= 21 and part["depth"] == ct.PART_DEPTH
    assert part["points"][0] == [0.0, 0.0, 0.0] and part["points"][-1] == [0.1, 0.0, 0.0]
    assert ct.part_length_cm(part, 100.0) == pytest.approx(10.0)
    assert ct.part_from_stroke(pts[:3], 100.0) is None


def test_layer_text():
    """Schema 17: a layer is mm along the loft's normal on every shell; a new shell starts at 0 (the loft itself)."""
    assert ct.layer_text(0.0) == "0, on the shell"
    assert ct.layer_text(10.0) == "+2, 10 mm" and ct.layer_text(-10.0) == "-2, -10 mm"
    assert ct.layer_text(-15.0, 2.0) == "at the scalp here"


def test_view_steps_and_forgets():
    d = model.GroomData()
    cap = d.add_cap([0, 1.7, 0], KEYS)
    v = ct.ShellView(picked=cap.id)
    assert v.layer(cap) == 0.0 and v.step(cap, 2) == 10.0 and v.step(cap, 9) == 50.0
    v.hidden.add(cap.id)
    v.forget([])
    assert v.picked is None and not v.layers and not v.hidden


def test_shell_rows_list_the_shells_and_count_locks():
    d = model.GroomData()
    cap = d.add_cap([0, 1.7, 0], KEYS, "Cap")
    a = d.add_sheet([[-1, 0, 0], [0, 0, 0], [1, 0, 0]], [[-1, -1, 0], [0, -1, 0], [1, -1, 0]], name="Back")
    d.add_cap([0, 1.7, 0], KEYS, "Cap 2")
    d.add_sheet(a.id, [[-1, -2, 0], [0, -2, 0], [1, -2, 0]], name="Back sides")
    d.locks.append(model.Lock(id=1, name="x", group="g"))
    d.bind_lock(1, cap.id, [[0, [0.1, 0.1], 1.0]])
    rows = ct.shell_rows(d, ct.ShellView(picked=a.id))
    assert [(r["name"], r["kind"], r["indent"]) for r in rows] == [("Cap", "cap", 0), ("Back", "sheet", 0),
                                                                    ("Cap 2", "cap", 0), ("Back sides", "sheet", 0)]
    assert rows[0]["locks_text"] == "1 lock" and rows[1]["picked"] and rows[3]["layer_text"] == "0, on the shell"


def test_cap_properties_have_no_dot_joins():
    d = model.GroomData()
    cap = d.add_cap([0, 1.7, 0.05], KEYS, "Cap", {"points": [[0, 1.7, 0], [0, 1.7, 0.1]], "width_cm": 1.5,
                                                  "depth": 0.7, "fade_mm": 0.0})
    rows = ct.cap_properties(cap, 100.0, d)
    text = " ".join(v for _l, v in rows)
    assert "·" not in text and ("Key 4", "18 cm, 41 mm") in rows and ("Part", "10.0 cm long") in rows
    assert ("Crown", "0.0, 170.0, 5.0 cm") in rows


def test_duplicate_shell():
    d = model.GroomData()
    cap = d.add_cap([0, 1.7, 0], KEYS, "Cap")
    copy = d.duplicate_shell(cap.id)
    assert copy.name == "Cap copy" and copy.keys == cap.keys and copy.id != cap.id


def test_the_part_line_is_drawn_over_the_cap_not_at_the_skin():
    """After P + a drag no part showed (lead 105, 2026-12-12): it was drawn at the skin, under the cap's fill."""
    P, T = dome()
    keys = [[0, 23], [3, 18], [6, 15], [9, 20]]
    stroke = [P[0] + np.array([0.0, 0.0, 0.01 * k]) for k in range(5)]
    part = ct.part_from_stroke(stroke, 100.0)
    for p in (None, part):                                   # while drawn (no part yet) and once stored (its groove)
        cap = shells.CapMesh(P[0], keys, P, T, part=p, centre=(0.0, 1.62, 0.0))
        L = ct.part_line(cap, stroke)
        tri, u, v, layer, off = cap.coords(L)
        _S, _N, prof = cap._surf(tri, u, v)
        over_mm = (layer - 1.0) * prof
        assert np.allclose(over_mm, ct.PART_LIFT_MM, atol=0.05) and not off.any()
