"""Hair shells P3, the Pen (`shell_draw.PenLock`, the user's pick A of three mockups, 2026-12-12): a lock clicked
handle by handle on a shell. The root by D4's root rule, each handle where its click meets the picked shell, past the
edge on the view plane, the guard, move / remove, a layer change between clicks, the Mirror X twin, and the keys and
HUD of `points_keys`."""
import numpy as np
import pytest

from tools.fx.grooming import config, points_keys as pk, shell_draw as sd
from tests.test_grooming_shell_draw import R, U, cap_mesh, heights_mm, ray_down_to, scalp_surface


def pen(layer=0.0):
    cap = cap_mesh()
    return sd.PenLock(sd.layer_surface(cap, layer, "Cap"), scalp_surface(), (), U), cap


def top_ray(x, z):
    """A ray straight down onto the head at (x, z)."""
    return ray_down_to((x, 0.0, z), (0.0, 1.0, 0.0))


def test_the_first_click_is_the_root_on_the_scalp_the_next_ones_land_on_the_shell():
    p, _cap = pen()
    assert p.click(*top_ray(0.02, 0.0))
    assert p.click(*top_ray(0.04, 0.0))
    assert p.click(*top_ray(0.06, 0.01))
    assert p.where == ["root", "Cap", "Cap"]
    h = heights_mm(np.array(p.P))
    assert abs(h[0]) < 0.5                                   # the root on the skin
    assert np.allclose(np.linalg.norm(p.P[1:], axis=1), R + 0.02, atol=3e-4)   # handles on the shell (20 mm up)


def test_a_click_that_misses_the_shell_but_meets_the_head_roots_there():
    p = sd.PenLock(sd.layer_surface(cap_mesh(), 0.0, "Cap"), scalp_surface(), (), U)
    p.surfaces[0].P = p.surfaces[0].P + [0.0, 1.0, 0.0]     # the shell far away: the click meets only the head
    assert p.click(*top_ray(0.0, 0.03))
    assert abs(heights_mm(np.array(p.P[:1]))[0]) < 0.5


def test_a_click_on_nothing_places_nothing():
    p, _cap = pen()
    assert not p.click(np.array([1.0, 1.0, 1.0]), np.array([0.0, 0.0, 1.0]))
    assert len(p) == 0


def test_past_the_edge_a_handle_lies_on_the_view_plane_through_the_one_before():
    p, _cap = pen()
    p.click(*ray_down_to((0.0, 0.05, 0.0)))
    p.click(*ray_down_to((0.0, 0.08, 0.0)))
    o, d = np.array([0.5, 0.05, 1.0]), np.array([0.0, 0.0, -1.0])   # a ray beside the head
    assert p.click(o, d)
    assert p.where[-1] == "past"
    assert np.isclose(p.P[-1][2], p.P[-2][2])               # the depth of the handle before it (front view)
    assert np.allclose(p.N[-1], p.N[-2])


def test_move_lands_a_handle_again_and_the_root_by_the_root_rule():
    p, _cap = pen()
    for x in (0.02, 0.04, 0.06):
        p.click(*top_ray(x, 0.0))
    assert p.move(2, *top_ray(0.06, 0.03))
    assert np.isclose(np.linalg.norm(p.P[2]), R + 0.02, atol=3e-4) and p.P[2][2] > 0.02
    assert p.move(0, *top_ray(0.0, 0.02))
    assert p.where[0] == "root" and abs(heights_mm(np.array(p.P[:1]))[0]) < 0.5
    assert not p.move(7, *top_ray(0.0, 0.0))


def test_remove_keeps_the_root_until_it_is_the_last():
    p, _cap = pen()
    for x in (0.02, 0.04, 0.06):
        p.click(*top_ray(x, 0.0))
    assert not p.remove(0)
    assert p.remove(1) and len(p) == 2 and p.where == ["root", "Cap"]
    assert p.remove_last() and p.remove_last() and len(p) == 0
    assert not p.remove_last()


def test_no_more_than_the_most_handles_a_lock_has():
    p, _cap = pen()
    for k in range(config.HANDLES_MAX + 3):
        p.click(*top_ray(-0.05 + 0.008 * k, 0.0))
    assert len(p) == config.HANDLES_MAX


def test_the_guard_lifts_a_handle_under_the_scalp_never_the_root():
    p, _cap = pen()
    p.click(*top_ray(0.02, 0.0))
    p.click(*top_ray(0.04, 0.0))
    p.P[1] = p.P[1] * (R - 0.01) / np.linalg.norm(p.P[1])   # pushed 1 cm into the head
    H = p.handles()
    assert heights_mm(H[1:2])[0] >= sd.GUARD_MM - 0.05
    assert np.allclose(H[0], p.P[0])


def test_a_layer_change_between_clicks_lands_the_next_handles_on_the_new_layer():
    p, cap = pen()
    p.click(*top_ray(0.02, 0.0))
    p.click(*top_ray(0.04, 0.0))
    p.set_surfaces(sd.layer_surface(cap, 10.0, "Cap"))
    p.click(*top_ray(0.06, 0.0))
    r = np.linalg.norm(np.array(p.P), axis=1)
    assert np.isclose(r[1], R + 0.02, atol=3e-4) and np.isclose(r[2], R + 0.03, atol=3e-4)


def test_finish_keeps_exactly_the_clicked_handles():
    p, _cap = pen()
    with pytest.raises(ValueError):
        p.finish()
    pts = [(0.0, 0.03), (0.02, 0.03), (0.04, 0.02), (0.06, 0.0), (0.07, -0.02)]
    for x, z in pts:
        p.click(*top_ray(x, z))
    out = p.finish()
    assert out["handles"].shape == (5, 3)
    assert np.allclose(out["handles"], np.array(p.P))       # on the shell already: the guard moved nothing
    assert out["past"] == 0 and out["dip_mm"] == 0.0
    assert 5.0 < out["length_cm"] < 15.0


def test_the_curve_dipping_into_the_skin_is_measured():
    p, _cap = pen()
    p.click(*top_ray(-0.06, 0.0))
    p.click(*top_ray(0.06, 0.0))
    p.P[1] = np.array([0.06, 0.08, 0.0]) * (R + 0.003) / np.linalg.norm([0.06, 0.08, 0.0])
    assert p.dip_mm() > 5.0                                  # a chord across the head passes through it


def test_the_twin_is_the_handles_mirrored_in_x_each_at_its_own_layer():
    p, cap = pen()
    for x, z in ((0.03, 0.03), (0.05, 0.02)):
        p.click(*top_ray(x, z))
    p.set_surfaces(sd.layer_surface(cap, 10.0, "Cap"))        # + between clicks: the twin keeps both layers
    p.click(*top_ray(0.07, 0.0))
    H = p.handles()
    T = p.twin(H)
    assert np.allclose(T, H * [-1, 1, 1])
    r = np.linalg.norm(T, axis=1)
    assert np.isclose(r[1], R + 0.02, atol=3e-4) and np.isclose(r[2], R + 0.03, atol=3e-4)


def test_the_nearest_handle_on_screen_within_the_grab_distance():
    p, _cap = pen()
    assert p.nearest([(10, 10), (50, 50)], (52, 47)) == 1
    assert p.nearest([(10, 10), (50, 50)], (30, 30)) is None
    assert p.nearest([(np.inf, np.inf)], (0, 0)) is None


def test_pen_text():
    assert sd.pen_text(0, 0.0, "Cap 1", "+1, 5 mm") == "Pen on Cap 1 +1, 5 mm: click the root"
    assert sd.pen_text(5, 18.44, "Cap 1", "0, on the shell", 1) == \
        "Pen: 5 handles, 18.4 cm, on Cap 1 0, on the shell, 1 past the edge"
    assert "\u00b7" not in sd.pen_text(1, 0.0, "a", "b")


def test_the_pen_keys_and_the_record():
    assert pk.PEN_KEY == "O"                    # not P: Houdini's floating parameter pane (lead 105's GUI find)
    assert pk.pen_key("O") == "toggle" and pk.pen_key("o") == "toggle" and pk.pen_key("P") is None
    assert pk.pen_key("Enter") == "finish" and pk.pen_key("Return") == "finish"
    assert pk.pen_key("BackSpace") == "back"
    assert pk.pen_key("L") is None and pk.pen_key("") is None
    rec = pk.ToolRecord()
    assert rec.pen is False
    assert pk.normal_fields({"pen": "1"}, rec) == {"pen": True}
    assert pk.normal_fields({"pen": "off"}, rec) == {"pen": False}
    assert pk.field_change("pen", 1, rec) == {"pen": True}
    assert pk.field_change("pen", 0, rec) == {}
    assert pk.toolbar_values(rec)["pen"] is False
    assert pk.toolbar_visible(pk.TOOL_DRAW)["pen"] and not pk.toolbar_visible(pk.TOOL_POINTS)["pen"]


def test_the_hud_of_the_pen():
    t = pk.hud_template(pk.TOOL_DRAW, shell="Cap 1", pen=True)
    assert t["desc"] == "Draw lock: Pen on Cap 1"
    ids = [r.get("id") for r in t["rows"]]
    for want in ("place", "move", "remove", "back", "layer", "finish", "pen", "esc"):
        assert want in ids
    keys = {r["id"]: r.get("key") for r in t["rows"] if r.get("id")}
    assert keys["finish"] == "Enter / double-click" and keys["pen"] == "O"
    stroke = pk.hud_template(pk.TOOL_DRAW, shell="Cap 1")
    assert any(r.get("id") == "pen" for r in stroke["rows"])                          # O is listed in stroke Draw too
    assert pk.hud_template(pk.TOOL_DRAW)["desc"] == "Draw lock"                       # no shell, no Pen: from the skin


def test_without_a_shell_the_root_is_on_the_scalp_and_handles_on_the_view_plane():
    """The user (2026-12-12, "Có, không cần khung"): no shell picked, the Pen still draws; each handle on the view plane
    through the one before (Blender's curve draw: orbit for depth); shown shells are not landed on."""
    cap = sd.layer_surface(cap_mesh(), 0.0, "Cap")
    p = sd.PenLock(None, scalp_surface(), (cap,), U)
    assert p.free and p.surfaces == []
    assert p.click(*top_ray(0.0, 0.05))
    assert p.where == ["root"] and abs(heights_mm(np.array(p.P[:1]))[0]) < 0.5
    o, d = np.array([0.0, 0.2, 2.0]), np.array([0.0, 0.0, -1.0])      # front view, a pixel above the head
    assert p.click(o, d)
    assert p.where[-1] == "plane"
    assert np.isclose(p.P[1][2], p.P[0][2])                           # the root's depth: never onto the shown cap
    assert p.click(np.array([0.0, 0.25, 2.0]), d) and np.isclose(p.P[2][2], p.P[1][2])
    assert sd.pen_text(len(p), p.length_cm(), "", "").endswith("on the view plane")
    assert sd.pen_text(0, 0.0, "", "") == "Pen on the view plane: click the root"


def test_without_a_shell_a_moved_handle_stays_on_the_view_plane_through_itself():
    """Front view places, a side view moves a handle in depth: the handle keeps its height, takes the new depth."""
    p = sd.PenLock(None, scalp_surface(), (), U)
    p.click(*top_ray(0.0, 0.05))
    p.click(np.array([0.0, 0.2, 2.0]), np.array([0.0, 0.0, -1.0]))
    before = np.array(p.P[1])
    side = np.array([2.0, 0.2, 0.08]), np.array([-1.0, 0.0, 0.0])      # seen from +x, aimed 8 cm forward
    assert p.move(1, *side)
    assert np.isclose(p.P[1][0], before[0]) and np.isclose(p.P[1][1], 0.2) and np.isclose(p.P[1][2], 0.08)
    assert not p.move(1, np.array([2.0, 0.2, 0.08]), np.array([1.0, 0.0, 0.0]))   # behind the eye: stays
    assert np.isclose(p.P[1][2], 0.08)


def test_without_a_shell_the_guard_holds():
    p = sd.PenLock(None, scalp_surface(), (), U)
    p.click(*top_ray(0.0, 0.0))
    p.click(np.array([0.0, 0.11, 2.0]), np.array([0.0, 0.0, -1.0]))       # the root's plane
    p.P.append(np.array([0.03, 0.05, 0.0]))                               # a handle inside the head
    p.N.append(p.N[-1])
    p.where.append("plane")
    h = heights_mm(p.handles())
    assert h[0] == pytest.approx(0.0, abs=0.5) and (h[1:] >= sd.GUARD_MM - 1e-6).all()


def test_without_a_shell_the_twin_rule_is_the_domes():
    from tools.fx.grooming import shells
    V = scalp_surface().P
    assert shells.scalp_symmetric(V, U)                                   # the test head lies about x = 0
    assert not shells.scalp_symmetric(V + [0.05, 0.0, 0.0], U)            # 5 cm off: no twin
    p = sd.PenLock(None, scalp_surface(), (), U)
    p.click(*top_ray(0.03, 0.03))
    p.click(np.array([0.03, 0.15, 2.0]), np.array([0.0, 0.0, -1.0]))
    H = p.handles()
    assert np.allclose(p.twin(H), H * [-1, 1, 1])


def test_the_hud_of_the_pen_without_a_shell():
    t = pk.hud_template(pk.TOOL_DRAW, pen=True)
    assert t["desc"] == "Draw lock: Pen on the view plane"
    rows = {r["id"]: r for r in t["rows"] if r.get("id")}
    for want in ("place", "move", "remove", "back", "finish", "pen", "esc"):
        assert want in rows
    assert rows["layer"]["label"] == "Layer: needs a shell" and "value" not in rows["layer"]
    assert "orbit" in rows["move"]["label"] and rows["pen"]["key"] == "O"
    need = pk.hud_template(pk.TOOL_DRAW, pen=True, pen_need=sd.PEN_NEEDS_SCALP)     # no scalp wired
    assert need["rows"][0]["label"] == sd.PEN_NEEDS_SCALP and "place" not in [r.get("id") for r in need["rows"]]
    for text in (sd.PEN_NEEDS_SCALP, sd.PEN_NO_LAYER):
        assert "\u00b7" not in text


def test_the_filter_takes_the_pen_keys_over_the_viewer_in_draw_only():
    """O, Enter and Backspace are Houdini's hotkeys in the Scene Viewer (Enter accept, Backspace the operator menu):
    the points state's application filter takes them in Draw. Enter / Backspace only while a lock is in progress."""
    v = pk.pen_viewport_key
    assert v("o", pk.TOOL_DRAW, False) == "toggle" and v("O", pk.TOOL_DRAW, True) == "toggle"
    assert v("enter", pk.TOOL_DRAW, True) == "finish" and v("backspace", pk.TOOL_DRAW, True) == "back"
    assert v("enter", pk.TOOL_DRAW, False) is None and v("backspace", pk.TOOL_DRAW, False) is None
    for tool in (pk.TOOL_POINTS, pk.TOOL_SELECT, pk.TOOL_PAINT):
        assert v("o", tool, True) is None and v("enter", tool, True) is None
    assert v("p", pk.TOOL_DRAW, True) is None                                           # P stays Houdini's


def test_o_is_free_in_houdinis_scene_viewer():
    """O is bound in no Scene Viewer context of Houdini 22's default hotkeys (where Houdini is installed)."""
    import glob
    import json
    files = glob.glob("C:/Program Files/Side Effects Software/Houdini 22*/houdini/config/Hotkeys/"
                      "HotkeyDefaultBindings.json")
    if not files:
        pytest.skip("Houdini 22 not installed")
    ctx = json.load(open(files[-1], encoding="utf-8"))["contexts"]
    viewer = [c for c in ctx if c["symbol"] in ("h", "h.pane", "h.pane.gview")
              or (c["symbol"].startswith("h.pane.gview.") and c["symbol"].count(".") == 3)]
    keys = {k for c in viewer for b in c["bindings"] for k in b["keys"]}
    assert pk.PEN_KEY not in keys
    assert "P" in keys and "Enter" in keys and "Backspace" in keys          # why P moved, why the filter takes these


def test_a_bezier_pen_pulls_arms_from_a_click_and_drag_and_a_plain_click_is_a_corner():
    """t250 (the user, 2026-12-21: "vẽ bằng pen tool, vẽ kiểu bezier"): with Curve Bezier a drag right after a click pulls
    the handle's out arm to the cursor's place on the view plane through it and its in arm the opposite way (Alt: the
    out arm alone); a click without a drag keeps a corner (arms 0). The arms reach the adapter; any other kind gives
    none, and the length follows the curve."""
    from tools.fx.grooming import lock_curve
    p, _cap = pen()
    p.kind = lock_curve.BEZIER
    for x in (0.02, 0.04, 0.06):
        p.click(*top_ray(x, 0.0))
    assert p.arms() == [[0.0] * 6] * 3
    flat = p.length_cm()
    o, d = np.array([0.05, 1.0, 0.0]), np.array([0.0, -1.0, 0.0])          # straight down, 1 cm past handle 1 in x
    assert p.pull(1, o, d)
    out = np.array(p.A[1][3:])
    assert np.allclose(p.A[1][:3], -out) and np.linalg.norm(out) > 0.0
    assert np.isclose(out[0], 0.05 - p.P[1][0]) and np.isclose(out[1], 0.0, atol=1e-9)   # on the view plane
    assert p.length_cm() != pytest.approx(flat)
    p.pull(2, np.array([0.07, 1.0, 0.01]), d, both=False)                     # Alt: the out arm alone
    assert p.A[2][:3] == [0.0, 0.0, 0.0] and np.linalg.norm(p.A[2][3:]) > 0.0
    assert len(p.arms()) == 3
    p.remove(2)
    assert len(p.A) == 2
    p.kind = lock_curve.THROUGH
    assert p.arms() is None
