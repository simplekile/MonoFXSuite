"""Hair shells D3, the Sheet tool's pure part (`tools/fx/grooming/sheet_tool.py`): the line from a stroke, the first
flat sheet, drags relative to the press (corners on the view plane, bend handles along the normal), another sheet from
one line, and the texts."""
import numpy as np

from tools.fx.grooming import model, sheet_tool as st, shells

U = 100.0                                    # cm a unit (metres)
LINE = [[-0.065, 1.61, 0.012], [0.0, 1.597, -0.006], [0.065, 1.61, 0.012]]
CENTRE = (0.0, 1.62, 0.0)


def front(X):
    """A front view: screen = x, y x 1000 px (y up)."""
    X = np.atleast_2d(X)
    return X[:, :2] * 1000.0, np.ones(len(X), bool)


def side(X):
    """A side view from +x: screen = (-z, y) x 1000."""
    X = np.atleast_2d(X)
    return np.stack([-X[:, 2], X[:, 1]], 1) * 1000.0, np.ones(len(X), bool)


def plane_at(view):
    """The view plane through P under the mouse, for the two orthographic views above."""
    def at(P):
        P = np.asarray(P, float)
        if view is front:
            return lambda m: np.array([m[0] / 1000.0, m[1] / 1000.0, P[2]])
        return lambda m: np.array([P[0], m[1] / 1000.0, -m[0] / 1000.0])
    return at


def test_line_from_stroke_goes_through_the_ends_and_halfway_and_refuses_a_dab():
    s = shells.curve_through(LINE, np.linspace(0, 1, 40))
    line = st.line_from_stroke(s, U)
    assert np.allclose(line[0], LINE[0]) and np.allclose(line[2], LINE[2])
    assert np.linalg.norm(np.subtract(line[1], LINE[1])) < 0.002
    assert st.line_from_stroke([[0, 1.6, 0], [0.01, 1.6, 0]], U) is None


def test_the_first_sheet_keeps_the_lines_width_at_its_length():
    b = st.first_bottom(LINE, [0.0, 1.03, -0.54])
    assert np.allclose(np.subtract(b[0], LINE[0]), np.subtract(b[1], LINE[1]))
    assert abs(st.length_cm(LINE, b, U) - np.linalg.norm(np.subtract([0.0, 1.03, -0.54], LINE[1])) * U) < 1e-9


def _sheet_session():
    s = st.SheetSession(U)
    stroke = shells.curve_through(LINE, np.linspace(0, 1, 30))
    assert s.press(None, (0, 0), stroke[0])["write"] is None
    for p in stroke[1:]:
        s.move(None, (0, 0), p)
    act = s.release(None)
    assert act["write"] is None and s.pending is not None
    return s


def test_a_drag_across_then_a_drag_down_makes_one_sheet():
    s = _sheet_session()
    at = plane_at(front)
    m0 = front(s.pending[1])[0][0]
    s.press(None, tuple(m0), None, plane_at=at)
    s.move(None, tuple(m0 + [0, -500.0]), None)                     # 50 cm down in the front view
    act = s.release(None)
    name, kw = act["write"]
    assert name == "add_sheet" and s.pending is None
    assert abs(st.length_cm(kw["line"], kw["bottom"], U) - 50.0) < 0.01
    assert [b[0] for b in kw["bend"]] == list(shells.BEND_T)


def test_esc_drops_a_drag_then_the_line_then_ends():
    s = _sheet_session()
    assert s.key(None, "esc")["message"] == "Line dropped" and s.pending is None
    assert s.key(None, "esc")["exit"]


def _picked():
    d = model.GroomData()
    sh = d.add_sheet(LINE, [[-0.30, 1.06, -0.46], [0.0, 1.03, -0.54], [0.30, 1.06, -0.46]],
                     shells.default_bend(50.0), "Back")
    return d, sh


def _screen(sh, view, bend=None):
    m = shells.SheetMesh(LINE, sh.bottom, bend if bend is not None else sh.bend, CENTRE)
    H = st.handles_3d(m, sh.bottom, bend if bend is not None else sh.bend)
    return [view(h["P"])[0][0] for h in H], view(shells.curve_through(LINE, np.linspace(0, 1, 33)))[0], m


def test_a_corner_moves_by_what_the_mouse_moved_on_the_view_plane_and_off_the_head():
    _d, sh = _picked()
    s = st.SheetSession(U)
    H, L, _m = _screen(sh, front)
    s.press(sh, tuple(H[0]), None, H, L, plane_at(front), LINE)
    assert s.drag["kind"] == "point" and s.drag["j"] == 0
    s.move(sh, tuple(H[0] + [-100.0, 30.0]), None)                  # 10 cm out, 3 cm up: no skin under the mouse
    name, kw = s.release(sh)["write"]
    assert name == "set_sheet" and kw["step"] == "corner"
    assert np.allclose(np.subtract(kw["bottom"][0], sh.bottom[0]), [-0.10, 0.03, 0.0])
    assert kw["bottom"][1] == sh.bottom[1] and kw["bottom"][2] == sh.bottom[2]


def test_a_bend_handle_follows_the_mouse_along_the_normal_seen_from_the_side():
    _d, sh = _picked()
    s = st.SheetSession(U)
    H, L, m = _screen(sh, side)
    s.press(sh, tuple(H[4]), None, H, L, plane_at(side), LINE)     # the second bend handle (40 %)
    assert s.drag["kind"] == "bend" and s.drag["i"] == 1

    def slope(i, bend):
        mm = shells.SheetMesh(LINE, sh.bottom, bend, CENTRE)
        return st.push_slope(mm, shells.bend_values(bend)[0][i], side)

    g = slope(1, sh.bend)[1]
    want = -6.0                                                       # cm, in: t184's outer sheet at 40 %
    end = H[4] + g * want
    for k in range(1, 9):
        s.move(sh, tuple(H[4] + (end - H[4]) * k / 8), None, slope)
    assert abs(st.push_of(s.preview["bend"], 1) - want) < 0.05
    H2, _L, _m2 = _screen(sh, side, s.preview["bend"])
    assert np.linalg.norm(H2[4] - end) < 1.0                           # the handle stays under the mouse
    name, kw = s.release(sh)["write"]
    assert name == "set_sheet" and kw["step"] == "bend" and abs(kw["bend"][1][1] - want) < 0.05


def test_a_normal_seen_end_on_does_not_move():
    _d, sh = _picked()
    m = shells.SheetMesh(LINE, sh.bottom, sh.bend, CENTRE)
    edge = lambda X: (np.zeros((len(np.atleast_2d(X)), 2)), np.ones(len(np.atleast_2d(X)), bool))   # noqa: E731
    assert st.push_slide(2.0, (0, 0), (50, 50), st.push_slope(m, 0.4, edge)) == 2.0


def test_ctrl_drag_from_the_line_makes_another_sheet_sharing_it():
    _d, sh = _picked()
    s = st.SheetSession(U)
    H, L, _m = _screen(sh, front)
    mid = L[len(L) // 2]
    s.press(sh, tuple(mid), None, H, L, plane_at(front), LINE, ctrl=True)
    assert s.drag["kind"] == "new"
    s.move(sh, tuple(mid + [0, -420.0]), None)
    name, kw = s.release(sh)["write"]
    assert name == "add_sheet" and kw["line"] == sh.id


def test_a_press_off_the_handles_on_the_scalp_starts_a_new_line():
    _d, sh = _picked()
    s = st.SheetSession(U)
    H, L, _m = _screen(sh, front)
    s.press(sh, (5000.0, 5000.0), np.array([0.05, 1.70, 0.05]), H, L, plane_at(front), LINE)
    assert s.drag["kind"] == "line"


def test_with_push_keeps_a_3d_handles_other_parts_and_clamps():
    b = st.with_push([[0.6, [1.0, 2.0, 3.0]], [0.2, 4.0]], 1, 99.0)
    assert b[0] == [0.2, 4.0] and b[1] == [0.6, [st.PUSH_MAX_CM, 2.0, 3.0]]


def test_place_names_and_texts_have_no_dot_joins():
    assert st.place_name(LINE, CENTRE) == "Back"
    assert st.place_name([[0, 1.65, 0.08], [0, 1.66, 0.10], [0, 1.65, 0.08]], CENTRE) == "Bangs"
    d, sh = _picked()
    rows = st.sheet_properties(sh, LINE, U, d)
    assert dict(rows)["Length"].endswith("cm") and not any("·" in v for _k, v in rows)
    t = st.hud_template(True)
    assert t["desc"] == "Sheet" and "pick locks" not in str(t).lower()
    assert "Ctrl" in st.prompt_text(True)
