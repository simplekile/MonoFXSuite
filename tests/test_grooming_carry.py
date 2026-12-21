"""The drag preview's carry (`tools.fx.grooming.carry`, t160): points bound to a spine follow it."""
import math
import time

import numpy as np

from tools.fx.grooming import carry


def _spine(n=48, bend=0.0):
    t = np.linspace(0.0, 1.0, n)
    return np.stack([t * 10.0, bend * np.sin(t * math.pi), np.zeros(n)], axis=1)


def test_place_on_the_same_spine_gives_the_points_back():
    S = _spine(bend=2.0)
    rng = np.random.default_rng(1)
    X = S[rng.integers(5, 43, 300)] + rng.normal(0, 0.2, (300, 3))
    b = carry.bind(X, S)
    assert np.abs(carry.place(b, S, S) - X).max() < 1e-9


def test_a_moved_spine_carries_the_points_rigidly_where_it_moves_rigidly():
    S = _spine()
    X = S[10:40] + np.array([0.0, 0.3, 0.1])
    b = carry.bind(X, S)
    S2 = S + np.array([0.0, 0.0, 5.0])
    assert np.abs(carry.place(b, S2, S) - (X + [0.0, 0.0, 5.0])).max() < 1e-9
    # turned 90 deg about z through the root: offsets turn with it
    R = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    assert np.abs(carry.place(b, S @ R.T, S) - X @ R.T).max() < 1e-9


def test_width_and_depth_scale_the_offset_across():
    S = _spine()
    X = S[10:40] + np.array([0.0, 0.4, 0.2])
    b = carry.bind(X, S, spine_axis=np.tile([0.0, 1.0, 0.0], (48, 1)))
    got = carry.place(b, S, S, np.tile([0.0, 1.0, 0.0], (48, 1)), width=2.0, depth=0.5)
    assert np.abs(got[:, 1] - 0.8).max() < 1e-9          # W = y
    assert np.abs(got[:, 2] - 0.1).max() < 1e-9          # B = T x W = z


def test_a_tick_is_far_under_the_live_budget():
    S = _spine(bend=1.0)
    X = np.repeat(S, 60, axis=0) + np.random.default_rng(2).normal(0, 0.3, (48 * 60, 3))
    b = carry.bind(X, S)
    S2 = _spine(bend=3.0)
    t = time.perf_counter()
    for _ in range(10):
        carry.place(b, S2, S)
    assert (time.perf_counter() - t) / 10 < 0.01


def test_pick_strands_spreads_evenly():
    assert list(carry.pick_strands([3] * 5, 10)) == [0, 1, 2, 3, 4]
    got = carry.pick_strands([3] * 1000, 48)
    assert len(got) == 48 and got[0] == 0 and got[-1] == 999


def _lock(S, n_strands=48, per=40, half_w=0.6, half_b=0.2, seed=3):
    """Strands and an outline round spine S: offsets across inside a half_w x half_b ellipse, the outline its rim."""
    rng = np.random.default_rng(seed)
    T, W, B = carry.frames(S)
    su = carry.shares(S)
    u = np.linspace(0.0, 1.0, per)
    P = np.stack([np.interp(u, su, S[:, j]) for j in range(3)], axis=1)
    Wu = np.stack([np.interp(u, su, W[:, j]) for j in range(3)], axis=1)
    Bu = np.stack([np.interp(u, su, B[:, j]) for j in range(3)], axis=1)
    strands = []
    for _ in range(n_strands):
        a, r = rng.uniform(0, 2 * math.pi), math.sqrt(rng.uniform(0, 1)) * 0.9
        strands.append(P + Wu * (half_w * r * math.cos(a)) + Bu * (half_b * r * math.sin(a)))
    ring = np.linspace(0, 2 * math.pi, 24, endpoint=False)
    rim = np.concatenate([P + Wu * (half_w * math.cos(a)) + Bu * (half_b * math.sin(a)) for a in ring])
    return np.concatenate(strands), [per] * n_strands, rim


def _arc(n=49, length=20.0, turn=0.0):
    """A spine of `length` bent into an arc turning `turn` radians in the xy plane (0: straight along x)."""
    s = np.linspace(0.0, length, n)
    if abs(turn) < 1e-9:
        return np.stack([s, np.zeros(n), np.zeros(n)], axis=1)
    R = length / turn
    return np.stack([R * np.sin(s / R), R * (1 - np.cos(s / R)), np.zeros(n)], axis=1)


def _near(X, Y):
    return np.min(np.linalg.norm(X[:, None, :] - Y[None], axis=2), axis=1)


def test_a_large_bend_keeps_the_strands_inside_the_carried_outline():
    """t172: a lock bent into a 200 deg hook: each carried strand point stays as close to the carried spine as it was
    to the bound one (offsets across kept), so inside the carried outline."""
    S0 = _arc(turn=0.3)
    X, counts, rim = _lock(S0)
    hair, outline = carry.bind(X, S0, lines=counts), carry.bind(rim, S0)
    S1 = _arc(turn=math.radians(200))
    H1, O1 = carry.place(hair, S1, S0), carry.place(outline, S1, S0)
    # across distance kept: distance to the new spine equals the bound offset's across size
    across = np.linalg.norm(hair.off[:, 1:], axis=1)
    fine = np.stack([np.interp(np.linspace(0, 1, 2000), carry.shares(S1), S1[:, j]) for j in range(3)], axis=1)
    assert np.abs(_near(H1, fine) - across).max() < 0.02
    # every carried strand point lies within the carried outline's reach across (0.6 cm half width)
    assert _near(H1, fine).max() <= 0.6 + 1e-6
    assert carry.fits(carry.bind(H1, S1, lines=counts), carry.bind(O1, S1))


def test_strands_of_another_shape_do_not_fit_the_lock():
    """t172: the cache's newest strands of a lock edited in Mesh display are its older shape: they do not fit the
    spine now and are not carried (hair_bang_01: kinked strands far off the carried outline)."""
    old = _arc(turn=0.2)
    X, counts, _rim = _lock(old)
    now = old.copy()
    now[:, 1] += 3.0 * np.sin(np.linspace(0, math.pi, len(now)))      # the middle moved 3 cm across
    _x, _c, rim_now = _lock(now)
    outline = carry.bind(rim_now, now)
    assert not carry.fits(carry.bind(X, now, lines=counts), outline)
    # its own strands fit, and so do strands moved by less than the lock's size
    own, own_c, _r = _lock(now, seed=4)
    assert carry.fits(carry.bind(own, now, lines=own_c), outline)
    assert carry.fits(carry.bind(X, old, lines=counts), carry.bind(_lock(old)[2], old))
    # nothing to judge by: they fit
    assert carry.fits(carry.bind(X, now, lines=counts), carry.bind(np.zeros((0, 3)), now))


def test_strands_show_only_where_the_display_draws_hair():
    """t175 (the user, Mesh display: "the guide preview still shows while moving, and it does not match the mesh
    preview"): a drag draws a lock's strands only in Hair / Hair preview display; Mesh and Guide display draw what
    they show (spine and outline), never the cache's strands of an older shape."""
    assert carry.shows_strands("hair") and carry.shows_strands("hair_preview")
    assert not carry.shows_strands("mesh") and not carry.shows_strands("guide")
    # the lock's own Display, else its group's, else the node's (the network's rule)
    assert carry.lock_mode(None, None, "mesh") == "mesh"
    assert carry.lock_mode(None, "hair", "mesh") == "hair"
    assert carry.lock_mode("mesh", "hair", "hair") == "mesh"


# ---- the lock's own hair (t232): `Affines` ----

def _strands(n=40, seg=9):
    rng = np.random.default_rng(3)
    S = _spine(bend=2.0)
    u = np.linspace(2, 45, seg).astype(int)
    X = np.concatenate([S[u] + rng.normal(0, 0.2, 3) for _ in range(n)])
    return S, X, np.full(n, seg)


AXIS = np.tile([0.0, 0.0, 1.0], (48, 1))


def test_affines_give_the_points_back_on_the_same_spine():
    S, X, n = _strands()
    assert np.abs(carry.Affines(X, S, AXIS, n, 0.2).place(S) - X).max() < 1e-5


def test_affines_carry_rigidly():
    S, X, n = _strands()
    b = carry.Affines(X, S, AXIS, n, 0.2)
    assert np.abs(b.place(S + [0.0, 0.0, 5.0]) - (X + [0.0, 0.0, 5.0])).max() < 1e-5
    R = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    assert np.abs(b.place(S @ R.T) - X @ R.T).max() < 1e-4


def test_affines_hold_the_roots_and_let_go_along_the_strand():
    S, X, n = _strands()
    b = carry.Affines(X, S, AXIS, n, 0.2)
    moved = b.place(S + [0.0, 0.0, 5.0], hold=True).reshape(len(n), -1, 3) - X.reshape(len(n), -1, 3)
    assert np.abs(moved[:, 0]).max() < 1e-5
    assert np.abs(moved[:, -1] - [0.0, 0.0, 5.0]).max() < 1e-5


def test_affines_scale_and_turn_about_the_spine():
    S = _spine()
    X = S[10:40] + np.array([0.0, 0.3, 0.2])
    b = carry.Affines(X, S, AXIS, np.array([30]))                  # width z; depth y
    got = b.place(S, width=2.0, depth=0.5)
    assert np.allclose(got[:, 2], 0.4, atol=1e-5) and np.allclose(got[:, 1], 0.15, atol=1e-5)
    turned = b.place(S, tilt=np.full(48, math.pi / 2))
    assert np.allclose(np.linalg.norm(turned[:, 1:], axis=1), math.hypot(0.3, 0.2), atol=1e-5)
    assert np.abs((turned[:, 1:] * X[:, 1:]).sum(1)).max() < 1e-5  # a right angle from where it was


def test_a_big_drag_draws_one_in_n_strands():
    assert [carry.one_in(p, 400) for p in (1, 400, 401, 1200, 1201)] == [1, 1, 2, 3, 4]


def test_section_profile_is_one_where_nothing_changed():
    u = np.linspace(0, 1, 48)
    f = carry.section_profile(u, [1.0] * 5, [1.0, 1.0, 1.0, 1.0, 2.0])
    assert np.allclose(f[:30], 1.0) and abs(f[-1] - 2.0) < 1e-9


def test_the_carried_locks_are_a_view_only():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    src = (root / "apps/houdini/grooming_adapter.py").read_text(encoding="utf-8")
    skip = src[src.index("_KEY_SKIP_PARMS = "):]
    assert "PARM_CARRIED" in skip[:skip.index("\n\n")]             # in a lock's key it would regrow the hair
    state = (root / "apps/houdini/grooming_points_state.py").read_text(encoding="utf-8")
    body = state[state.index("    def _carry_hair("):state.index("    def _picked_by(")]
    assert body.index("d.show(True)") < body.index("set_carried")  # ours is there before theirs goes
    end = state[state.index("    def _carry_clear("):]
    assert end.index("show_again") < end.index("self.d_carry_hair.show(False)")


def test_up_to_five_dragged_locks_get_the_larger_budget():
    assert carry.one_in(247_320, carry.hair_budget(1)) == 1        # one full Helen lock keeps every strand
    assert carry.hair_budget(5) == 250_000 and carry.hair_budget(6) == 150_000


def test_a_thinned_lock_is_drawn_a_little_wider_never_more_than_twice():
    assert carry.width_gain(1) == 1.0 and 1.4 < carry.width_gain(2) < 1.5 and carry.width_gain(16) == 2.0
