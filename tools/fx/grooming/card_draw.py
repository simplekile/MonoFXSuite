"""Drawing a lock on a card of the hair mesh (t250; the user, 2026-12-21: "user chọn 1 lọn, convert lọn đó thành các
guide có các handle, user bấm vào đo, tool sẽ áp các số đo đc cho width depth twist").

Two steps, both the artist's:
  Convert  a card (a piece of the hair mesh, as Detect split and named it) becomes a DRAWN lock: its guide is the card's
           middle line (what Measure reads of a card: `logic.card_rings` / `loop_record`, else the face samples) put
           through as few handles as hold it within config.STROKE_TOL_CM (`logic.stroke_handles`), the root on the skin;
           Width / Depth = the card's at the root. From then on it is an ordinary drawn lock; it remembers its card by
           name (`Lock.card`) and nothing else of the mesh.
  Measure  the card read again at each handle of the lock as it is now (a guide edited by hand is measured where its
           handles now lie): the card's width and depth there as the handle's Width x / Depth x (over the root's),
           and its twist as the handle's tilt (the card's width axis against the lock's own frame about its guide).

Pure (numpy). Arrays in scene units unless named _cm."""
from __future__ import annotations

import math

from tools.fx.grooming import config, logic


def _np():
    import numpy as np
    return np


CARD_ROOT_CM = 0.05      # a card named by its root (an unnamed piece) is the piece whose root lies this close


def card_key(name: str, root) -> str:
    """How a drawn lock remembers its card (`Lock.card`): the piece's name when the mesh names it once (Goat), else its
    root as Detect read it, "@x y z" in scene units (Helen: every card of one mesh, one name)."""
    if name:
        return str(name)
    return "@" + " ".join(f"{float(c):.6g}" for c in root)


def card_root(key: str):
    """The root of an "@x y z" key, else None."""
    if not key.startswith("@"):
        return None
    try:
        v = tuple(float(c) for c in key[1:].split())
    except ValueError:
        return None
    return v if len(v) == 3 and all(math.isfinite(c) for c in v) else None


def card_hit(keys, name: str, root, unit_cm: float) -> str:
    """The key in `keys` that names this piece (its unique name, or a root within CARD_ROOT_CM), else ""."""
    if name and name in keys:
        return name
    tol = CARD_ROOT_CM / max(float(unit_cm), 1e-9)
    for key in keys:
        r = card_root(key)
        if r is not None and math.dist(r, tuple(float(c) for c in root)) <= tol:
            return key
    return ""


class CardShape:
    """A card as measured: its middle line P (n, 3) root first, full width W and depth D (n, scene units), width axis
    A (n, 3)."""

    def __init__(self, P, W, D, A):
        np = _np()
        self.P = np.asarray(P, dtype=float).reshape(-1, 3)
        self.W = np.asarray(W, dtype=float).reshape(-1)
        self.D = np.asarray(D, dtype=float).reshape(-1)
        self.A = np.asarray(A, dtype=float).reshape(-1, 3)

    def reversed(self) -> "CardShape":
        return CardShape(self.P[::-1], self.W[::-1], self.D[::-1], self.A[::-1])

    def rooted_at(self, root) -> "CardShape":
        """The card with the end nearer `root` first."""
        np = _np()
        r = np.asarray(root, dtype=float)
        if np.linalg.norm(self.P[-1] - r) < np.linalg.norm(self.P[0] - r):
            return self.reversed()
        return self

    def length(self) -> float:
        return float(logic.arc_lengths(self.P)[-1])

    def at(self, points):
        """(W, D, A, along) of the card at its places nearest `points` (k, 3): interpolated along its middle line;
        `along` the share of the card's length there."""
        np = _np()
        X = np.asarray(points, dtype=float).reshape(-1, 3)
        P = self.P
        S = logic.arc_lengths(P)
        a, b = P[:-1], P[1:]
        d = b - a
        dd = np.maximum((d * d).sum(1), 1e-30)
        out_s = np.empty(len(X))
        for i, x in enumerate(X):
            t = np.clip(((x - a) * d).sum(1) / dd, 0.0, 1.0)
            q = a + d * t[:, None]
            j = int(np.argmin(((q - x) ** 2).sum(1)))
            out_s[i] = S[j] + t[j] * (S[j + 1] - S[j])
        W = np.interp(out_s, S, self.W)
        D = np.interp(out_s, S, self.D)
        A = np.stack([np.interp(out_s, S, self.A[:, c]) for c in range(3)], axis=1)
        return W, D, A, out_s / max(S[-1], 1e-12)


def root_size(values, n: int = 3) -> float:
    """A card's width (or depth) at its root: the median of its first `n` stations (a card cut at its root may read
    narrow on its very first one)."""
    np = _np()
    v = np.asarray(values, dtype=float).reshape(-1)
    return float(np.median(v[:max(1, min(n, len(v)))])) if len(v) else 0.0


def guide_handles(card: CardShape, root_on_skin, unit_cm: float, tol_cm: float = config.STROKE_TOL_CM):
    """Convert: the handles of a drawn lock along the card's middle line: the fewest that hold it within tol_cm
    (`logic.stroke_handles`, fitted to the card as it is), then the root handle put on the skin (the network fades that
    move along the lock's first quarter, as for any drawn lock). Returns (handles (K, 3), gap cm of the fit)."""
    np = _np()
    H, gap = logic.stroke_handles(card.P, unit_cm, tol_cm)
    H = np.asarray(H, dtype=float)
    H[0] = np.asarray(root_on_skin, dtype=float)
    return H, float(gap)


def signed_turn(a_from, a_to, tangent) -> float:
    """The turn (radians) about `tangent`, right-handed, from width axis `a_from` to `a_to`, both made square to the
    tangent; an axis has no sign, so the result lies in (-pi / 2, pi / 2]."""
    np = _np()
    t = np.asarray(tangent, dtype=float)
    t = t / max(np.linalg.norm(t), 1e-12)
    a = np.asarray(a_from, dtype=float) - t * np.dot(a_from, t)
    b = np.asarray(a_to, dtype=float) - t * np.dot(a_to, t)
    if np.linalg.norm(a) < 1e-12 or np.linalg.norm(b) < 1e-12:
        return 0.0
    ang = math.atan2(float(np.dot(np.cross(a, b), t)), float(np.dot(a, b)))
    while ang > math.pi / 2:
        ang -= math.pi
    while ang <= -math.pi / 2:
        ang += math.pi
    return ang


def unwrap_axis_turns(turns) -> list[float]:
    """Turns of a sign-less axis along a lock, each moved by a whole half turn to lie nearest the one before."""
    out: list[float] = []
    for t in turns:
        t = float(t)
        if out:
            while t - out[-1] > math.pi / 2:
                t -= math.pi
            while t - out[-1] < -math.pi / 2:
                t += math.pi
        out.append(t)
    return out


class Measure:
    """What Measure writes on a drawn lock: width_cm / depth_cm at the root, per handle `widths` / `depths`
    (multipliers over the root, `logic.clean_sections`), `tilt` (radians, `logic.clean_tilts`), and `off_cm`: how far
    each handle lies from the card's middle line (a handle far off reads the card where it is nearest)."""

    def __init__(self, width_cm, depth_cm, widths, depths, tilt, off_cm):
        self.width_cm, self.depth_cm = width_cm, depth_cm
        self.widths, self.depths, self.tilt, self.off_cm = widths, depths, tilt, off_cm


def measure(card: CardShape, spine_P, spine_T, spine_A, shares, unit_cm: float) -> Measure:
    """Measure: the card at each handle of a drawn lock. `spine_*` the lock's spine as the network builds it with no
    tilt (`drawn_spine_arrays`), `shares` its handles' shares along it (`logic.lock_shares`). The card's width / depth
    at the handle nearest place over its root's, and the turn from the lock's width axis to the card's there."""
    np = _np()
    P = np.asarray(spine_P, dtype=float)
    T = np.asarray(spine_T, dtype=float)
    A = np.asarray(spine_A, dtype=float)
    S = logic.arc_lengths(P)
    u = np.asarray(shares, dtype=float) * S[-1]
    X = logic.at_lengths(P, u)
    Tk = np.stack([np.interp(u, S, T[:, c]) for c in range(3)], axis=1)
    Ak = np.stack([np.interp(u, S, A[:, c]) for c in range(3)], axis=1)
    W, D, CA, _along = card.at(X)
    unit = float(unit_cm)
    lo_w, hi_w = config.DRAWN_WIDTH_RANGE_CM
    lo_d, hi_d = config.DRAWN_THICK_RANGE_CM
    lo, hi = config.SECTION_RANGE
    # the root's value, raised where the card widens past the multipliers' range (a narrow root under a wide cap)
    w0 = min(max(float(W[0]) * unit, float(W.max()) * unit / hi, lo_w), hi_w)
    d0 = min(max(float(D[0]) * unit, float(D.max()) * unit / hi, lo_d), hi_d)
    widths = [min(max(float(w) * unit / w0, lo), hi) for w in W]
    depths = [min(max(float(d) * unit / d0, lo), hi) for d in D]
    turns = unwrap_axis_turns([signed_turn(Ak[k], CA[k], Tk[k]) for k in range(len(X))])
    near = card.P
    off = [float(np.min(np.linalg.norm(near - x, axis=1))) * unit for x in X]
    return Measure(w0, d0, logic.clean_sections(widths), logic.clean_sections(depths), logic.clean_tilts(turns), off)


def nearest_card(curve_points, cards: dict, unit_cm: float, limit_cm: float = 2.0) -> str:
    """The card (name -> CardShape) whose middle line lies nearest a drawn lock's curve on average, "" when none lies
    within `limit_cm` (a lock drawn away from every card)."""
    np = _np()
    C = np.asarray(curve_points, dtype=float).reshape(-1, 3)
    best, name = math.inf, ""
    for key, card in cards.items():
        d = np.mean([np.min(np.linalg.norm(card.P - c, axis=1)) for c in C]) * float(unit_cm)
        if d < best:
            best, name = d, key
    return name if best <= limit_cm else ""


__all__ = ["CARD_ROOT_CM", "card_key", "card_root", "card_hit", "CardShape", "root_size", "guide_handles", "signed_turn", "unwrap_axis_turns", "Measure", "measure",
           "nearest_card"]
