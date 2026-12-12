"""Hair shells D4, a Draw stroke on a shell (`tools/fx/grooming/shell_draw.py`): landing, + / - and the readout,
past the edge, the hop onto another shell, the root ramp, the scalp guard, Smooth, the handles and the live ribbon.
Shell-type agnostic: a loft (`shells.LoftMesh`, schema 17) and a plain triangle surface go through the same code."""
import numpy as np
import pytest

from tools.fx.grooming import config, points_keys as pk, shell_draw as sd, shells

U = 100.0
R = 0.1                  # a 10 cm head


def dome(n=24, top=0.0, rad=R, bottom=0.1):
    """A sphere cap (the scalp) from the top down to `bottom` x pi of latitude below the equator, centre origin."""
    th = np.linspace(0.0, np.pi / 2 + bottom * np.pi, n)
    ph = np.linspace(0, 2 * np.pi, 2 * n, endpoint=False)
    P = [[0.0, rad, 0.0]]
    for t in th[1:]:
        for p in ph:
            P.append([rad * np.sin(t) * np.cos(p), rad * np.cos(t), rad * np.sin(t) * np.sin(p)])
    P = np.array(P) + [0.0, top, 0.0]
    m = 2 * n
    T = [[0, 1 + (j + 1) % m, 1 + j] for j in range(m)]
    for i in range(n - 2):
        a, b = 1 + i * m, 1 + (i + 1) * m
        for j in range(m):
            k = (j + 1) % m
            T += [[a + j, a + k, b + k], [a + j, b + k, b + j]]
    return P, np.array(T)


def scalp_surface():
    P, T = dome()
    return sd.Surface(P, T, P / np.linalg.norm(P, axis=1, keepdims=True), "scalp")


def cap_mesh(lift=0.02):
    """A closed loft 20 mm over the test head: an apex and 14 rings of 24 points on the sphere of radius R + lift."""
    P, T = dome()
    rr = R + lift
    rings = [[[rr * np.sin(t) * np.cos(p), rr * np.cos(t), rr * np.sin(t) * np.sin(p)]
              for p in np.linspace(0, 2 * np.pi, 24, endpoint=False)] for t in np.linspace(0.12, 1.75, 14)]
    return shells.LoftMesh(rings, True, [0.0, rr, 0.0], P, T, (0, 0, 0), None, U)


def heights_mm(P):
    """Signed height of each point over the (faceted) test scalp, mm."""
    foot, n, _inside = scalp_surface().closest(P)
    return np.einsum("ij,ij->i", np.asarray(P) - foot, n) * 1000.0


def ray_down_to(p, from_dir=(0.0, 0.0, 1.0)):
    """A ray from 1 m out along `from_dir` through p (an orthographic front view)."""
    d = -np.asarray(from_dir, float)
    return np.asarray(p, float) - d * 1.0, d


def test_layer_surface_takes_a_loft_and_anything_with_its_own():
    cap = cap_mesh()
    s = sd.layer_surface(cap, 0.0, "Cap")
    r = np.linalg.norm(s.P, axis=1)
    assert np.allclose(r, R + 0.02, atol=2e-4)              # 20 mm over the head everywhere
    assert np.allclose(np.linalg.norm(sd.layer_surface(cap, 10.0).P, axis=1), R + 0.03, atol=2e-4)
    sheet = shells.LoftMesh([[[-0.05, 0.1, -0.08], [0, 0.1, -0.1], [0.05, 0.1, -0.08]],
                             [[-0.08, -0.2, -0.1], [0, -0.2, -0.12], [0.08, -0.2, -0.1]]], False)
    a, b = sd.layer_surface(sheet, 0.0), sd.layer_surface(sheet, 10.0)
    assert np.allclose(np.linalg.norm(b.P - a.P, axis=1), 0.01)
    with pytest.raises(TypeError):
        sd.layer_surface(object(), 0.0)

    class Loft:                                              # the loft gives its own
        def layer_surface(self, layer):
            P, T = dome(rad=R + layer / 1000.0)
            return P, T, None

        def step_layer(self, layer, steps):
            return layer + 3.0 * steps

        def layer_text(self, layer, h):
            return f"{layer:g} mm"
    lo = Loft()
    assert np.allclose(np.linalg.norm(sd.layer_surface(lo, 5.0).P, axis=1), R + 0.005)
    assert sd.layer_step(lo, 5.0, 2) == 11.0 and sd.layer_text(lo, 5.0) == "5 mm"


def test_plus_minus_and_the_readout():
    cap = cap_mesh()                                         # 20 mm thick: - stops at -20 (the guard is 2 mm)
    assert sd.layer_step(cap, 0.0, 1) == 5.0 and sd.layer_step(cap, 45.0, 3) == 50.0
    assert sd.layer_step(cap, 0.0, -10) == -20.0
    assert sd.layer_text(cap, 10.0) == "+2, 10 mm" and sd.layer_text(cap, 0.0) == "0, on the shell"
    assert sd.layer_text(cap, -20.0, 2.1) == "at the scalp here" and sd.layer_text(cap, -5.0) == "-1, -5 mm"
    sheet = shells.LoftMesh([[[-0.05, 0.1, 0], [0, 0.1, 0], [0.05, 0.1, 0]], [[-0.05, 0, 0], [0, 0, 0], [0.05, 0, 0]]],
                            False)                          # nowhere over a scalp: down to -30 mm
    assert sd.layer_step(sheet, 0.0, 2) == 10.0 and sd.layer_step(sheet, -25.0, -3) == -30.0
    assert sd.layer_step(object(), 0.0, 2) == 10.0 and sd.layer_text(object(), 10.0) == "+2, 10 mm"
    assert "·" not in sd.status_text(7, 23.4, "Back", "+2, 10 mm", past=True)


def _stroke_over_cap(n=40, layer=0.0, smooth=0.0):
    cap = cap_mesh()
    surf = sd.layer_surface(cap, layer, "Cap")
    st = sd.ShellStroke(surf, scalp_surface(), cm_per_unit=U)
    # from the crown forward and down the front, seen from the front (+z)
    for a in np.linspace(0.05, 1.0, n):
        p = np.array([0.0, np.cos(a), np.sin(a)]) * (R + 0.02)
        assert st.add(*ray_down_to(p, from_dir=(0.0, np.cos(a), np.sin(a))))
    return st, st.finish(smooth)


def test_a_stroke_lands_on_the_cap_with_its_root_on_the_scalp_and_a_ramp():
    st, out = _stroke_over_cap()
    P = out["stroke"]
    h = heights_mm(P)
    assert abs(h[0]) < 1e-6                                  # the root on the skin
    assert out["height_mm"] == pytest.approx(20.0, abs=0.3)
    assert out["rise_cm"] == pytest.approx(3.0, abs=0.05)    # max(2, 1.5 x 2 cm)
    u = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]) * U
    assert np.all(np.diff(h[u < out["rise_cm"]]) > -0.05)    # the ramp rises
    assert np.allclose(h[u > out["rise_cm"] + 0.5], 20.0, atol=0.6)
    assert (h < -1e-9).sum() == 0                            # nothing inside the head


def test_past_the_edge_goes_on_in_the_view_plane_and_hops_onto_another_shell():
    P, T = dome(bottom=-0.2)                                 # the cap ends 0.94 rad from the top
    cap = sd.Surface(P * (R + 0.01) / R, T, P / R, "Cap")
    wall = sd.Surface(np.array([[-0.2, 0.2, -0.2], [0.2, 0.2, -0.2], [0.2, -0.3, -0.2], [-0.2, -0.3, -0.2]]),
                      np.array([[0, 2, 1], [0, 3, 2]]), np.tile([0, 0, -1.0], (4, 1)), "Back")   # out = back
    st = sd.ShellStroke(cap, scalp_surface(), shown=[wall], cm_per_unit=U)
    rays = []
    for a in np.linspace(0.1, 1.2, 30):                     # over the crown and back, each ray at the head
        d = np.array([0.0, np.cos(a), -np.sin(a)])
        st.add(d * 0.15, -d)                                # from inside the Back sheet
        rays.append(-d)
    assert st.on[-1] == -1 and st.past                       # off the cap
    Q = np.asarray(st.P)
    for i in range(st.on.index(-1), len(Q)):                 # each step on the view plane through the point before
        assert abs(float((Q[i] - Q[i - 1]) @ rays[i])) < 1e-9
    assert st.add(np.array([0.0, -0.1, -0.5]), np.array([0.0, 0.0, 1.0]))
    assert st.on[-1] == 1 and st.hops == [(len(st.P) - 1, 1)]   # onto the Back sheet
    assert st.finish()["hops"] == ["Back"]


def test_past_the_edge_never_runs_away_where_the_shell_grazes_the_view():
    """Lead 105's 3/4 test (2026-12-12): off a cap's rim seen side on, its tangent plane lies almost along the rays and
    a few px became 62 cm of lock. Past the edge a screen step is the same step at that depth."""
    P, T = dome(bottom=0.02)
    cap = sd.Surface(P * (R + 0.02) / R, T, P / R, "Cap")
    st = sd.ShellStroke(cap, scalp_surface(), cm_per_unit=U)
    view = np.array([1.0, 0.0, 0.0])                         # side on, orthographic
    screen = [np.array([-1.0, y, z]) for y, z in zip(np.linspace(0.11, -0.05, 80), np.linspace(0.0, 0.09, 80))]
    for o in screen:
        st.add(o, view)
    assert st.past
    drawn = st.length_cm()
    traced = float(np.linalg.norm(np.diff(np.asarray(screen), axis=0), axis=1).sum() * U)
    assert 0.7 * traced < drawn < 1.3 * traced


def test_the_root_is_where_the_first_ray_meets_the_scalp():
    """An oblique press: the ray meets the cap 2 cm up, then the skin further on. The root is that skin, not the
    skin under the cap's point (up to 5 cm off in lead 105's 3/4 test)."""
    P, T = dome()
    scalp = scalp_surface()
    cap = sd.Surface(P * (R + 0.02) / R, T, P / R, "Cap")
    st = sd.ShellStroke(cap, scalp, cm_per_unit=U)
    target = np.array([0.0, R * np.cos(0.3), R * np.sin(0.3)])
    eye = target + np.array([0.0, 0.08, 0.4])
    assert st.start(eye, target - eye)
    for k in range(1, 12):
        st.add(eye, target + np.array([0.0, -0.01 * k, 0.02 * k]) - eye)
    out = st.finish()
    on_skin = scalp.hit(eye, target - eye)[0]
    assert np.linalg.norm(out["root"] - on_skin) < 1e-9
    assert np.linalg.norm(st.P[0] - on_skin) * U > 2.0       # the cap's own point is far from it


def test_a_shell_is_hit_from_outside_only():
    """A ray past a cap's rim that meets its inside on the far side lands nowhere (Helen's bangs from the front hit
    the back of the cap through the face before this)."""
    P, T = dome(bottom=-0.2)
    cap = sd.Surface(P, T, P / R, "Cap")
    assert cap.hit(np.array([0.0, 0.2, 0.0]), np.array([0.0, -1.0, 0.0])) is not None      # from above: the top
    assert cap.hit(np.array([0.0, -0.02, 1.0]), np.array([0.0, 0.0, -1.0])) is None        # under the rim, through


def test_the_guard_keeps_every_point_off_the_scalp():
    scalp = scalp_surface()
    low = sd.Surface(*dome(rad=R - 0.005), name="low")          # a layer under the skin (a sheet pushed in)
    st = sd.ShellStroke(low, scalp, cm_per_unit=U)
    for a in np.linspace(0.05, 0.9, 25):
        d = np.array([0.0, np.cos(a), np.sin(a)])
        st.P.append(d * (R - 0.005))
        st.N.append(d)
        st.on.append(0)
    out = st.finish()
    h = heights_mm(out["stroke"])
    assert (h[1:] < 2.0 - 1e-4).sum() <= 2                   # only the first points of the ramp's fade-in
    assert (h < -1e-6).sum() == 0


def test_smooth_takes_sideways_jitter_and_keeps_the_depth():
    cap = cap_mesh()
    surf = sd.layer_surface(cap, 0.0, "Cap")
    rng = np.random.default_rng(1)
    st = sd.ShellStroke(surf, scalp_surface(), cm_per_unit=U)
    for a in np.linspace(0.05, 1.0, 60):
        p = np.array([0.004 * rng.standard_normal(), np.cos(a), np.sin(a)])
        p = p / np.linalg.norm(p) * (R + 0.02)
        st.add(*ray_down_to(p, from_dir=p / np.linalg.norm(p)))
    raw = st.landed().P
    sm = sd.smooth_on(st.landed(), 1.0, U)
    assert np.abs(sm[5:-5, 0]).std() < 0.5 * np.abs(raw[5:-5, 0]).std()
    assert np.allclose(np.linalg.norm(sm, axis=1), R + 0.02, atol=3e-4)
    assert np.allclose(sm[0], raw[0]) and np.allclose(sm[-1], raw[-1], atol=1e-6)


def test_handles_auto_or_a_count_and_the_live_ribbon():
    _st, out = _stroke_over_cap()
    H, gap = sd.handles_of(out["stroke"], U)
    assert config.HANDLES_MIN <= len(H) <= config.HANDLES_MAX
    H7, gap7 = sd.handles_of(out["stroke"], U, 7)
    assert len(H7) == 7 and gap7 >= 0
    P, T = sd.ribbon(H7, np.array([0.0, 1.0, 0.0]), 1.0, 0.2, U)
    k = len(P) // 2
    w = np.linalg.norm(P[:k] - P[k:], axis=1) * U
    assert w[0] == pytest.approx(1.0, rel=1e-6) and w[-1] == pytest.approx(0.2, rel=1e-6)
    assert T.max() < len(P)


def test_draw_strip_has_smooth_and_handles():
    rec = pk.ToolRecord()
    assert pk.field_change("smooth", 0.7, rec) == {"smooth": 0.7}
    assert pk.field_change("draw_handles", 6, rec) == {"draw_handles": 6}
    assert pk.field_change("draw_handles", 2, rec) == {}           # under 4: Auto, which it is
    assert "smooth" in pk.TOOLBAR_PARMS and "draw_handles" in pk.TOOLBAR_PARMS


def test_the_draw_hud_names_the_shell_it_lands_on():
    """Lead 105's GUI test: the HUD said "Draw a lock from the skin" while a shell was picked."""
    from tools.fx.grooming import points_keys as pk
    rows = lambda t: [r for g in t["rows"] for r in (g if isinstance(g, list) else [g]) if isinstance(r, dict)]
    on = pk.hud_template(pk.TOOL_DRAW, shell="Cap 1")
    off = pk.hud_template(pk.TOOL_DRAW)
    assert any(r.get("label") == "Draw a lock on Cap 1" for r in rows(on))
    assert any(r.get("id") == "layer" for r in rows(on))
    assert any(r.get("label") == "Draw a lock from the skin" for r in rows(off))
    assert not any(r.get("id") == "layer" for r in rows(off))
    rec = pk.ToolRecord()
    rec.tool = pk.TOOL_DRAW
    assert pk.hud_values(rec, layer="1, 16 mm here")["layer"] == "1, 16 mm here"
    assert "layer" not in pk.hud_values(rec)
