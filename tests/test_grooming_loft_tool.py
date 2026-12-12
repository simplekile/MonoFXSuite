"""Hair shells L2, the Shell tool (docs/plans/grooming_hair_shell_draw.md sections 3-6): `loft_tool`'s grid edits,
Mirror X, the guard, the quick sheet, the texts and `LoftSession`'s gestures under an orthographic view."""
import math

import numpy as np
import pytest

from tools.fx.grooming import loft_tool as lt
from tools.fx.grooming import model, shells
from tests.test_grooming_loft import C, R, U, dome

# front view, 1000 px a scene unit, depth = -z (the eye at +z), mouse y up as Houdini's
M_FRONT = np.array([[1000.0, 0, 0, 0], [0, 1000.0, 0, 0], [0, 0, -1.0, 0], [500.0, -1000.0, 0, 1.0]])
# side view from +x: screen x = -z, depth = -x
M_SIDE = np.array([[0, 0, -1.0, 0], [0, 1000.0, 0, 0], [-1000.0, 0, 0, 0], [500.0, -1000.0, 0, 1.0]])


def px(M, X):
    return lt.project(M, X)[0][0]


def ring_cap(lift=0.02, rings=4, pts=10, scalp=True, centre_col=True):
    """A cap like the quick cap: column 0 at the back (x = 0, -z), so column j and M - j mirror across x."""
    rr = R + lift
    secs = [[C + rr * np.array([math.sin(t) * math.sin(p), math.cos(t), -math.sin(t) * math.cos(p)])
             for p in np.linspace(0, 2 * math.pi, pts, endpoint=False)] for t in np.linspace(0.35, 1.05, rings)]
    kw = {}
    if scalp:
        P, T = dome()
        kw = {"scalp_P": P, "scalp_T": T}
    return shells.LoftMesh(secs, True, C + [0, rr, 0], centre=C, cm_per_unit=U, **kw)


def sheet(scalp=False):
    line = [[-0.06 + 0.03 * k, 1.70, 0.07] for k in range(5)]
    S = lt.sheet_sections(line, [0.0, 1.55, 0.12], U)
    kw = {}
    if scalp:
        P, T = dome()
        kw = {"scalp_P": P, "scalp_T": T}
    return shells.LoftMesh(S, False, centre=C, cm_per_unit=U, **kw)


def shell_of(mesh, mirror=True, sid=7):
    return model.Shell(id=sid, name="cap_01" if mesh.closed else "sheet_01", start="cap" if mesh.closed else "sheet",
                       closed=mesh.closed, apex=None if mesh.apex is None else mesh.apex.tolist(),
                       sections=mesh.sections.tolist(), mirror=mirror)


# ------------------------------------------------------------------------------------------------ the grid
def test_twins_pair_across_x_on_a_ring_and_on_a_row():
    m = ring_cap(scalp=False)
    S = m.sections
    for j in range(m.M):
        tj = lt.twin_col(j, m.M, True)
        assert np.allclose(S[:, j] * [-1, 1, 1], S[:, tj], atol=1e-12)
    assert lt.twin((2, 0), 10, True) == (2, 0) and lt.twin((2, 5), 10, True) == (2, 5)
    assert lt.twin(lt.APEX, 10, True) == lt.APEX
    assert [lt.twin_col(j, 5, False) for j in range(5)] == [4, 3, 2, 1, 0]


def test_mirror_x_is_relative_and_keeps_the_centre_on_x_0():
    m = ring_cap(scalp=False)
    apex, S = lt.grid_of(m)
    v = np.array([0.004, -0.002, 0.003])
    a, T = lt.apply_moves(apex, S, True, {(1, 2): v, (1, 0): v, lt.APEX: v}, mirror=True)
    assert np.allclose(T[1, 2] - S[1, 2], v)
    assert np.allclose(T[1, 8] - S[1, 8], v * [-1, 1, 1])                 # the twin, mirrored
    assert T[1, 0, 0] == pytest.approx(S[1, 0, 0]) and a[0] == pytest.approx(apex[0])   # centre points keep x
    assert lt.uneven(a, T, True) == 0
    # an uneven loft stays uneven by the same amount (relative), never snapped
    S2 = S.copy()
    S2[2, 3] += [0.003, 0, 0]
    _a, T2 = lt.apply_moves(apex, S2, True, {(2, 3): v}, mirror=True)
    assert np.allclose(T2[2, 7] - S2[2, 7], v * [-1, 1, 1])
    assert lt.uneven(_a, T2, True) == 2


def test_make_symmetric_lets_one_side_win():
    m = ring_cap(scalp=False)
    apex, S = lt.grid_of(m)
    S[1, 2] += [0.01, 0, 0]
    S[1, 0] += [0.005, 0, 0]
    for side in lt.SIDES:
        a, T = lt.make_symmetric(apex, S, True, side)
        assert lt.uneven(a, T, True) == 0
    a, T = lt.make_symmetric(apex, S, True, "left to right")
    assert np.allclose(T[1, 2], S[1, 2]) and T[1, 0, 0] == 0.0             # +x kept, the centre on x = 0
    a, T = lt.make_symmetric(apex, S, True, "right to left")
    assert np.allclose(T[1, 8], S[1, 8])
    with pytest.raises(ValueError):
        lt.make_symmetric(apex, S, True, "up")


def test_a_ring_is_added_on_the_surface_and_removed_down_to_two_sections():
    m = ring_cap(scalp=False)
    ts = lt.section_ts(m)
    got = lt.add_section(m, (ts[1] + ts[2]) / 2)
    assert got is not None
    apex, S, pos = got
    assert S.shape == (5, 10, 3) and pos == 2
    _s, _t, h, _off = m.coords(S[pos])
    assert np.abs(h).max() < 0.1                                           # on the shell as it was
    assert lt.add_section(m, ts[-1] + 0.01) is None and lt.add_section(m, ts[1]) is None
    one = S[:1]
    assert lt.remove_section(apex, one, 0) is None                         # the apex + 1 ring is the least
    assert lt.remove_section(None, S[:2], 0) is None
    assert lt.remove_section(apex, S, 2).shape == (4, 10, 3)


def test_a_point_is_added_with_its_twin_and_the_cap_stays_even():
    m = ring_cap(scalp=False)
    got = lt.add_column(m, 0.15, mirror=True)
    apex, S, cols = got
    assert S.shape == (4, 12, 3) and cols == [2, 10]
    assert lt.twin_col(2, 12, True) == 10 and lt.uneven(apex, S, True) == 0
    _s, _t, h, _off = m.coords(S[:, 2])
    assert np.abs(h).max() < 0.1
    _a, S1, cols1 = lt.add_column(m, 0.15, mirror=False)
    assert S1.shape[1] == 11 and cols1 == [2]
    assert lt.add_column(m, 0.2, mirror=True) is None                      # a column is there
    row = sheet()
    _a, S2, cols2 = lt.add_column(row, 0.3, mirror=True)
    assert S2.shape[1] == 7 and cols2 == [2, 4]
    assert lt.add_column(row, 1.2, mirror=False) is None


def test_columns_keep_a_minimum():
    S = ring_cap(scalp=False).sections
    assert lt.remove_column(S[:, :5], 1, True, mirror=False).shape[1] == 4
    assert lt.remove_column(S[:, :4], 1, True, mirror=False) is None
    assert lt.remove_column(S[:, :5], 1, True, mirror=True) is None       # with its twin: 3 left
    assert lt.remove_column(sheet().sections[:, :3], 1, False, mirror=False) is None
    assert lt.remove_column(S, 3, True, mirror=True).shape[1] == 8


def test_the_guard_holds_points_at_the_scalp_plus_2_mm():
    m = ring_cap()
    apex, S = lt.grid_of(m)
    low = C + (R + 0.0005) * np.array([0.0, math.cos(0.6), math.sin(0.6)])   # 0.5 mm over the dome
    X, held = lt.guard(m.scalp, [low, C + [0, R + 0.03, 0]])
    assert held.tolist() == [True, False]
    assert m.scalp.height_mm(X[:1])[0] >= shells.GUARD_MM - 0.05


def test_the_quick_sheet_line_and_its_sections():
    stroke = [[x, 1.70, 0.07] for x in np.linspace(-0.06, 0.06, 40)]
    L = lt.line_points(stroke, U)
    assert L.shape == (5, 3) and np.allclose(L[[0, -1]], [stroke[0], stroke[-1]])
    assert lt.line_points(stroke[:3], U) is None                           # a dab
    assert lt.sheet_sections(L, L[2] + [0, -0.20, 0], U).shape == (6, 5, 3)
    assert lt.sheet_sections(L, L[2] + [0, -0.10, 0], U).shape == (4, 5, 3)
    assert lt.first_length_point(L, U)[1] == pytest.approx(L[2][1] - 0.10)


def test_texts_read_without_dots():
    m = ring_cap()
    sh = shell_of(m)
    texts = [lt.normal_text(12, 31, False), lt.normal_text(-3, 2, True), lt.axes_text([0.007, -0.093, 0], U),
             lt.grid_text(4, 10, True, True), lt.point_name(m, (2, 0)), lt.mirror_text(sh, *lt.grid_of(m), U)]
    texts += [f"{a}: {b}" for a, b in lt.loft_properties(sh, m, [(2, 3)], U)]
    texts += [r.get("label", "") for r in lt.hud_template("edit")["rows"]] + [lt.prompt_text("edit")]
    assert texts[0] == "+12 mm, 31 mm off the scalp"
    assert texts[1] == "-3 mm, at the scalp, 2 mm"
    assert texts[2] == "down 9.3 cm, left 0.7 cm"
    assert texts[3] == "4 rings, 10 points and the apex"
    assert texts[4] == "ring 3, back"
    assert not any("·" in t for t in texts)
    rows = dict(lt.loft_properties(sh, m, [(2, 3)], U))
    assert rows["Twin"] == "ring 3, right" and rows["Mirror X"] == "on"


# ------------------------------------------------------------------------------------------------ the session
def _drag(ses, sh, m, M, a, b, steps=6, **mods):
    ses.press(sh, m, M, a, None, **mods)
    for k in range(1, steps + 1):
        ses.move(sh, m, M, np.asarray(a) + (np.asarray(b) - np.asarray(a)) * k / steps, None)
    return ses.release(sh, m, M)


def test_a_click_picks_a_point_shift_adds_and_empty_space_drops():
    m = ring_cap()
    sh = shell_of(m)
    ses = lt.LoftSession(U)
    p = px(M_SIDE, m.sections[2, 5])                                        # +x side, seen from +x
    ses.press(sh, m, M_SIDE, p, None)
    r = ses.release(sh, m, M_SIDE)
    assert r["write"] is None and ses.picks == [(2, 5)]
    ses.press(sh, m, M_SIDE, px(M_SIDE, m.sections[1, 5]), None, shift=True)
    ses.release(sh, m, M_SIDE)
    assert ses.picks == [(2, 5), (1, 5)]
    ses.press(sh, m, M_SIDE, (5.0, 5.0), None)
    ses.release(sh, m, M_SIDE)
    assert ses.picks == []


def test_shift_drag_moves_out_along_the_normal_relative_to_the_press_one_write():
    m = ring_cap()
    sh = shell_of(m)
    ses = lt.LoftSession(U)
    k = (2, 3)                                                              # on the +x side: its normal is seen
    p0 = px(M_FRONT, m.sections[k])
    n = lt.normals_at(m, [k])[0]
    g = px(M_FRONT, m.sections[k] + n * 0.01) - p0                         # 10 mm out on screen
    r = _drag(ses, sh, m, M_FRONT, p0 + [0, 3.0], p0 + [0, 3.0] + g * 0.8, shift=True)   # pressed 3 px off
    assert r["write"][0] == "set_loft" and r["write"][1]["step"] == "move"
    S = np.array(r["write"][1]["sections"])
    d = (S[k] - m.sections[k]) * 1000
    assert d @ n == pytest.approx(8.0, abs=0.6)
    tw = lt.twin(k, m.M, True)
    assert np.allclose(S[tw] - m.sections[tw], (S[k] - m.sections[k]) * [-1, 1, 1], atol=1e-9)
    assert r["message"].startswith("+8 mm") or r["message"].startswith("+7 mm") or r["message"].startswith("+9 mm")
    assert ses.preview is None and ses.drag is None


def test_a_shift_drag_with_the_normal_seen_end_on_follows_the_mouse_up():
    m = ring_cap()
    sh = shell_of(m)
    ses = lt.LoftSession(U)
    k = (3, 5)                                                              # front
    n = lt.normals_at(m, [k])[0]
    u = np.cross(n, [1.0, 0, 0])
    u /= np.linalg.norm(u)
    M = np.zeros((4, 4))                                                    # looking straight down the normal
    M[:3, 0], M[:3, 1], M[:3, 2], M[3] = [1000.0, 0, 0], 1000.0 * u, -n, [500.0, -1000.0, 0, 1.0]
    p0 = px(M, m.sections[k])
    r = _drag(ses, sh, m, M, p0, p0 + [0, 10 * lt.PX_PER_MM], shift=True)
    S = np.array(r["write"][1]["sections"])
    assert (S[k] - m.sections[k]) @ n * 1000 == pytest.approx(10.0, abs=0.6)


def test_a_drag_moves_on_the_view_plane():
    m = ring_cap()
    sh = shell_of(m, mirror=False)
    ses = lt.LoftSession(U)
    k = (1, 3)
    p0 = px(M_FRONT, m.sections[k])
    r = _drag(ses, sh, m, M_FRONT, p0, p0 + [0, 20.0])
    S = np.array(r["write"][1]["sections"])
    assert np.allclose(S[k] - m.sections[k], [0, 0.02, 0], atol=1e-9)
    others = np.delete(S.reshape(-1, 3), k[0] * m.M + k[1], 0)
    assert np.allclose(others, np.delete(m.sections.reshape(-1, 3), k[0] * m.M + k[1], 0))
    h = m.scalp.height_mm(S[k][None])[0]
    assert r["message"] == f"{h:.0f} mm off the scalp; up 2.0 cm"


def test_a_drag_puts_the_pressed_point_exactly_under_the_cursor():
    """The user, 2026-12-12: "sao drag ko theo vị trí chuột". Pressed 6 px off the point, the point ends under the
    cursor, not 6 px from it; its depth along the view stays."""
    m = ring_cap()
    sh = shell_of(m, mirror=False)
    ses = lt.LoftSession(U)
    k = (2, 3)
    p0 = px(M_FRONT, m.sections[k])
    end = p0 + [37.0, -23.0]
    r = _drag(ses, sh, m, M_FRONT, p0 + [4.0, 4.5], end)
    S = np.array(r["write"][1]["sections"])
    assert np.allclose(px(M_FRONT, S[k]), end, atol=1e-6)
    assert S[k][2] == pytest.approx(m.sections[k][2], abs=1e-12)          # the front view's depth is z


def test_a_drag_down_into_the_scalp_is_held_by_the_guard():
    m = ring_cap()
    sh = shell_of(m)
    ses = lt.LoftSession(U)
    k = (2, 3)
    p0 = px(M_FRONT, m.sections[k])
    n = lt.normals_at(m, [k])[0]
    g = px(M_FRONT, m.sections[k] + n * 0.01) - p0
    r = _drag(ses, sh, m, M_FRONT, p0, p0 - g * 4)                         # 40 mm in, the cap is 20 mm up
    S = np.array(r["write"][1]["sections"])
    assert m.scalp.height_mm(S[k][None])[0] >= shells.GUARD_MM - 0.05
    assert "at the scalp, 2 mm" in r["message"]


def test_a_point_pushed_through_the_scalp_stops_at_the_guard_not_past_it():
    """The user's tryout, 2026-12-12 (lead 105): a point pushed deep in came out where the guard holds nothing (past
    the hairline, inside the head). The move is cut where it first goes under the guard."""
    m = ring_cap()
    k = (2, 3)
    A = m.sections[k]
    n = lt.normals_at(m, [k])[0]
    deep = A - n * 0.25                                                   # 25 cm in: through the head and out
    X, cut = lt.guard_path(m.scalp, [A], [deep])
    assert cut.tolist() == [True]
    assert m.scalp.height_mm(X)[0] == pytest.approx(shells.GUARD_MM, abs=0.05)
    assert np.linalg.norm(X[0] - A) < np.linalg.norm(deep - A)
    up = A + n * 0.01
    Y, cut = lt.guard_path(m.scalp, [A], [up])                          # a move that never goes under: kept
    assert cut.tolist() == [False] and np.allclose(Y[0], up)


def test_ctrl_drag_on_a_ring_scales_it_about_its_centre():
    m = ring_cap()
    sh = shell_of(m)
    ses = lt.LoftSession(U)
    S0 = m.sections
    top = np.array([[1000.0, 0, 0, 0], [0, 0, -1.0, 0], [0, -1000.0, 0, 0], [500.0, 500.0, 0, 1.0]])  # from above
    p0 = px(top, m._eval([0.55], [lt.section_ts(m)[3]])[0])          # on the ring, between two points
    c = px(top, S0[3].mean(0))
    r = _drag(ses, sh, m, top, p0, c + (p0 - c) * 1.2, ctrl=True)
    assert r["write"][1]["step"] == "scale"
    S = np.array(r["write"][1]["sections"])
    ratio = np.linalg.norm(S[3] - S[3].mean(0), axis=1) / np.linalg.norm(S0[3] - S0[3].mean(0), axis=1)
    assert np.allclose(ratio, ratio.mean(), atol=0.02) and ratio.mean() == pytest.approx(1.2, abs=0.05)


def test_ctrl_click_adds_a_ring_between_rings_and_a_point_on_a_ring():
    m = ring_cap()
    sh = shell_of(m)
    ses = lt.LoftSession(U)
    mid = m._eval([0.25], [0.5 * (lt.section_ts(m)[1] + lt.section_ts(m)[2])])[0]
    ses.press(sh, m, M_SIDE, px(M_SIDE, mid), None, ctrl=True)
    r = ses.release(sh, m, M_SIDE)
    assert r["write"][1]["step"] == "add_ring" and np.array(r["write"][1]["sections"]).shape == (5, 10, 3)
    on_ring = m._eval([0.27], [lt.section_ts(m)[2]])[0]
    ses.press(sh, m, M_SIDE, px(M_SIDE, on_ring), None, ctrl=True)
    r = ses.release(sh, m, M_SIDE)
    assert r["write"][1]["step"] == "add_point" and np.array(r["write"][1]["sections"]).shape == (4, 12, 3)


def test_del_removes_the_hovered_point_column_or_ring():
    m = ring_cap()
    sh = shell_of(m)
    ses = lt.LoftSession(U)
    ses.hover_at(sh, m, M_SIDE, px(M_SIDE, m.sections[2, 3]))
    r = ses.key(sh, m, "delete")
    assert r["write"][1]["step"] == "remove_point" and np.array(r["write"][1]["sections"]).shape == (4, 8, 3)
    on_ring = m._eval([0.27], [lt.section_ts(m)[1]])[0]
    ses.hover_at(sh, m, M_SIDE, px(M_SIDE, on_ring))
    assert ses.hover == ("line", ("section", 1))
    r = ses.key(sh, m, "delete")
    assert r["write"][1]["step"] == "remove_ring" and np.array(r["write"][1]["sections"]).shape == (3, 10, 3)
    assert ses.key(sh, m, "x") is None


def test_part_mode_writes_the_part_stroke():
    m = ring_cap()
    sh = shell_of(m)
    ses = lt.LoftSession(U)
    assert ses.key(sh, m, "p")["message"].startswith("Part: drag")
    pts = [C + R * np.array([0.02, math.cos(a), math.sin(a)]) for a in np.linspace(-0.4, 0.6, 30)]
    ses.press(sh, m, M_FRONT, (0, 0), pts[0])
    for p in pts[1:]:
        ses.move(sh, m, M_FRONT, (0, 0), p)
    r = ses.release(sh, m, M_FRONT)
    assert r["write"][0] == "set_part_stroke" and len(r["write"][1]["stroke"]) >= 5 and not ses.part_mode


def test_a_new_cap_and_a_new_sheet():
    ses = lt.LoftSession(U, start="cap")
    r = ses.press(None, None, M_FRONT, (0, 0), [0.0, 1.71, 0.0])
    assert r["write"] == ("add_cap", {"crown": [0.0, 1.71, 0.0]})
    ses.after_write("add_cap", {"id": 3})
    assert ses.start == ""
    ses = lt.LoftSession(U, start="sheet")
    stroke = [[x, 1.70, 0.07] for x in np.linspace(-0.06, 0.06, 30)]
    ses.press(None, None, M_FRONT, (0, 0), stroke[0])
    for p in stroke[1:]:
        ses.move(None, None, M_FRONT, (0, 0), p)
    r = ses.release(None, None, M_FRONT)
    assert r["write"][0] == "add_sheet" and np.array(r["write"][1]["line"]).shape == (5, 3)
    ses.after_write("add_sheet", {"id": 9})
    assert ses.length_for == 9 and ses.mode(None) == "length"
    m = sheet()
    sh = shell_of(m, sid=9)
    mid = px(M_FRONT, m.sections[0, 2])
    r = _drag(ses, sh, m, M_FRONT, mid, mid + [0, -150.0])
    assert r["write"][0] == "set_sheet_length" and r["write"][1]["shell_id"] == 9
    assert r["write"][1]["length_point"][1] == pytest.approx(m.sections[0, 2][1] - 0.15)
    assert ses.length_for is None


def test_esc_cancels_a_drag_then_part_then_ends():
    m = ring_cap()
    sh = shell_of(m)
    ses = lt.LoftSession(U)
    p0 = px(M_FRONT, m.sections[2, 3])
    ses.press(sh, m, M_FRONT, p0, None)
    ses.move(sh, m, M_FRONT, p0 + [0, 20], None)
    assert ses.key(sh, m, "esc")["message"] == "Drag cancelled" and ses.preview is None
    ses.key(sh, m, "p")
    assert ses.key(sh, m, "esc")["message"] == "Part: off"
    assert ses.key(sh, m, "enter")["exit"]
