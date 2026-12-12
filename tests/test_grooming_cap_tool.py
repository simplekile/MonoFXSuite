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


# ------------------------------------------------------------------------------------------------ CapSession
def _cap():
    d = model.GroomData()
    return d.add_cap([0.0, 1.7, 0.0], KEYS, "Cap")


RINGS = [[np.array([[0, 100 + 20 * i], [200, 100 + 20 * i]])] for i in range(4)]   # ring i at y = 100 + 20 i


def test_session_click_with_no_cap_makes_one_at_the_crown():
    s = ct.CapSession(100.0)
    act = s.press(None, (0, 0), np.array([0.0, 1.7, 0.01]), [])
    assert act["write"] == ("add_cap", {"crown": [0.0, 1.7, 0.01]})
    assert s.press(None, (0, 0), None, [])["write"] is None


def test_session_ring_drag_up_raises_its_key_and_writes_once_on_release():
    s, cap = ct.CapSession(100.0), _cap()
    assert s.press(cap, (50, 120), None, RINGS)["write"] is None          # ring 1 (6 cm, 18 mm)
    s.move(cap, (50, 130), None)                                          # 10 px up: +5 mm
    assert s.keys_now(cap)[1] == [6.0, 23.0] and cap.keys[1] == [6.0, 18.0]
    act = s.release(cap)
    assert act["write"][0] == "set_cap" and act["write"][1]["keys"][1] == [6.0, 23.0]
    assert act["write"][1]["what"] == "key 2 23 mm" and s.preview is None


def flat_rings(r):
    """Screen rings for the session tests: the ring at r cm is the line y = 100 + 10 r (px)."""
    return [np.array([[0.0, 100 + 10 * r], [200.0, 100 + 10 * r]])]


def flat_slope(r, mouse):
    """Those rings' slope: at the mouse's x, 10 px a cm up."""
    return np.array([float(mouse[0]), 100 + 10 * r]), np.array([0.0, 10.0])


def test_session_shift_drag_moves_the_key_by_what_the_mouse_moved_along_the_ring():
    s, cap = ct.CapSession(100.0), _cap()
    s.press(cap, (50, 220), None, [flat_rings(r) for r, _h in KEYS], shift=True)   # ring 3 (12 cm)
    s.move(cap, (51, 219), None, flat_slope)                             # 1 px in: 0.1 cm, no jump
    assert s.keys_now(cap)[2][0] == pytest.approx(11.9)
    s.move(cap, (60, 200), np.array([0.0, 1.7, 0.03]), flat_slope)       # the skin under the mouse is not read
    assert s.release(cap)["write"][1]["keys"][2] == [10.0, 15.0]


def test_session_shift_drag_is_held_between_the_neighbours_and_off_the_scalp_still_moves():
    s, cap = ct.CapSession(100.0), _cap()
    s.press(cap, (50, 220), None, [flat_rings(r) for r, _h in KEYS], shift=True)
    for y in range(220, 320, 5):                                         # far out, the mouse past the head
        s.move(cap, (50, y), None, flat_slope)
    assert s.keys_now(cap)[2][0] == 17.0                                 # a cm short of key 4
    for y in range(320, 300, -5):
        s.move(cap, (50, y), None, flat_slope)
    assert s.keys_now(cap)[2][0] < 17.0                                  # coming back moves it at once


def test_a_ring_dragged_on_a_dome_stays_under_the_mouse():
    """Lead 105's case (2026-12-12): ring 3 dragged OUT 40 px went IN. On a dome seen from the front, the ring's
    rightmost point is grabbed and dragged out and down the dome's side; the ring ends within 3 px of the mouse, and
    goes on moving when the mouse leaves the dome."""
    P, T = dome()
    keys = [[0, 23], [3, 18], [6, 15], [9, 20]]
    s = ct.CapSession(100.0)
    sh = model.GroomData().add_cap(list(P[0]), keys, "Cap")

    def project(X):
        X = np.atleast_2d(X)
        return X[:, :2] * 2000.0, np.ones(len(X), bool)                  # front view, 20 px a cm, y up

    def cap_now():
        return shells.CapMesh(P[0], s.keys_now(sh), P, T, centre=(0.0, 1.62, 0.0))

    def slope(r, m):
        return ct.ring_slope(cap_now(), r, m, project)

    def ring_2d(r):
        return [project(line)[0] for line in ct.ring_lines(cap_now(), r, 1.0)]

    grab = max((p for line in ring_2d(6.0) for p in line), key=lambda p: p[0])
    s.press(sh, tuple(grab), None, [ring_2d(r) for r, _h in keys], shift=True)
    out = grab + np.array([23.4, -18.9])                                  # 30 px out and down the dome's side
    for k in range(1, 9):
        s.move(sh, tuple(grab + (out - grab) * k / 8), None, slope)
    assert s.keys_now(sh)[2][0] > 6.8
    assert ct._nearest_on(ring_2d(s.drag["r"]), out)[0] < 3.0
    r1 = s.drag["r"]
    for k in range(1, 6):                                                 # on, off the dome's side
        s.move(sh, tuple(out + np.array([6.0 * k, -4.0 * k])), None, slope)
    assert s.drag["r"] > r1 + 0.3


def test_session_a_drag_that_changes_nothing_writes_nothing():
    s, cap = ct.CapSession(100.0), _cap()
    s.press(cap, (50, 120), None, RINGS)
    assert s.release(cap)["write"] is None


def test_session_click_off_the_rings_adds_a_key_or_says_why_not():
    s, cap = ct.CapSession(100.0), _cap()
    act = s.press(cap, (50, 400), np.array([0.0, 1.7, 0.09]), RINGS)
    assert act["write"] is None and "4 keys at most" in act["message"]
    cap.keys = KEYS[:3]
    act = s.press(cap, (50, 400), np.array([0.0, 1.7, 0.09]), RINGS)
    assert act["write"][1]["keys"][2][0] == 9.0 and act["write"][1]["what"] == "key 3 added"


def test_session_ctrl_click_moves_the_crown_and_del_removes_the_hovered_key():
    s, cap = ct.CapSession(100.0), _cap()
    act = s.press(cap, (5, 5), np.array([0.0, 1.71, 0.0]), RINGS, ctrl=True)
    assert act["write"] == ("set_cap", {"shell_id": cap.id, "crown": [0.0, 1.71, 0.0], "step": "crown"})
    assert s.hover_at(cap, RINGS, (50, 141)) == "12 cm from the crown, 15 mm"
    act = s.key(cap, "delete")
    assert act["write"][1]["keys"] == [KEYS[0], KEYS[1], KEYS[3]]
    cap.keys = KEYS[:3]
    s.hover_at(cap, RINGS, (50, 100))
    assert "3 keys at least" in s.key(cap, "delete")["message"]


def test_session_part_mode_turns_a_drag_into_the_part():
    s, cap = ct.CapSession(100.0), _cap()
    assert "Part" in s.key(cap, "p")["message"] and s.part_mode
    s.press(cap, (0, 0), np.array([0.0, 1.7, 0.0]), RINGS)
    for k in range(1, 6):
        s.move(cap, (0, k), np.array([0.0, 1.7, 0.01 * k]))
    act = s.release(cap)
    assert act["write"][0] == "set_part_stroke" and len(act["write"][1]["stroke"]) == 6 and not s.part_mode


def test_session_esc_cancels_a_drag_then_part_mode_then_leaves():
    s, cap = ct.CapSession(100.0), _cap()
    s.press(cap, (50, 120), None, RINGS)
    s.move(cap, (50, 140), None)
    assert s.key(cap, "esc")["message"] == "Drag cancelled" and s.preview is None and s.drag is None
    s.key(cap, "p")
    assert not s.key(cap, "esc")["exit"] and not s.part_mode
    assert s.key(cap, "esc")["exit"]
    assert s.key(cap, "x") is None


# ------------------------------------------------------------------------------------------------ lead 105's four
def test_the_hint_box_is_the_cap_tools_own():
    """It read "Edit points: pick locks" while the Cap tool was on (lead 105, 2026-12-12)."""
    s, cap = ct.CapSession(100.0), _cap()
    t = ct.hud_template(True)
    labels = " ".join(r.get("label", "") for r in t["rows"])
    assert t["desc"] == "Cap" and "Shift + drag a ring" in labels and "pick locks" not in labels.lower()
    v = ct.hud_values(s, cap)
    assert v["cap"] == "Cap" and v["part"] == "none" and v["key"] == "hover a ring"
    s.hover_at(cap, RINGS, (50, 141))
    assert ct.hud_values(s, cap)["key"] == "12 cm from the crown, 15 mm"
    assert set(v) <= {r["id"] for r in t["rows"] if "id" in r}
    s.key(cap, "p")
    tp = ct.hud_template(True, True)
    assert tp["desc"] == "Cap: part" and set(ct.hud_values(s, cap)) <= {r["id"] for r in tp["rows"] if "id" in r}
    assert ct.hud_template(False)["desc"] == "Cap: new cap" and ct.hud_values(s, None) == {}
    assert "crown of the new cap" in ct.prompt_text(False) and "Shift + drag" in ct.prompt_text(True)
    assert "part" in ct.prompt_text(True, True)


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
