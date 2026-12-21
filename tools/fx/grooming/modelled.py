"""MONO Grooming v0.4, Motion "Modelled mesh" per lock (the user's ask, 2026-12-14: "làm lựa chọn mesh gốc từng lọn";
docs/plans/grooming_v0_4.md, block "Modelled mesh per lock"). The pure part: no `hou`, no network; numpy over what the
network half (`apps/houdini/grooming_shot.py` `cook_cards` / `cook_shot`) reads.

A lock whose Motion is Modelled mesh follows its ORIGINAL modelled card piece in the shot (v0.2b's piece deform), with
W5's root zone on the animated scalp (P7, by lock kind), while the other locks follow their rig-mesh tube. Helen's hair
back renders strands blended with the card mesh along the lock, so those strands must ride the very card that renders.

Where the animated cards come from: input 2 itself, next to the tubes. A tube carries `groom_id`; a face whose every
corner reads groom_id (0, 0) (a mesh without the primvar: the cards, the body of a USD input) is not a tube and is
what this reads. The cards are matched to the rest hair mesh (input 1) by their mesh's name (`name`, a USD gprim:
Geo_HairBack ...), point for point inside a name, so an anim USD that holds only some of the card meshes still drives
the locks whose card is there. A card mesh missing, or with another point count than at rest, sends its Modelled-mesh
locks to rest on the skin (W5's rule for a lock that does not match), one line each in the per-lock report.

- `card_index` / `card_points`: the animated cards in the rest hair mesh's point order, and which rest points they cover.
- `lock_status`: per Modelled-mesh lock, whether its card piece is there this frame, else why not.
- `lines`: the panel's part and the node info's lines.
"""
from __future__ import annotations

import numpy as np

from tools.fx.grooming import config, shot

FOLLOWS = "follows"
DRAWN = "drawn"                       # drawn on the skin: it has no card piece
NO_PIECE = "no_piece"                 # a mesh lock whose piece the rest hair mesh does not hold
NO_CARD = "no_card"                   # its card mesh is not in input 2
COUNT = "count"                       # its card mesh has another point count in input 2
NOT_FINITE = "not_finite"             # a point of its piece is inf / NaN at this frame
NO_INPUT = "no_input"                 # input 2 is not wired or holds no rig mesh (then v0.2b's piece deform runs)


def modelled_ids(locks) -> list[int]:
    """The ids of the locks whose Motion is Modelled mesh, sorted. `locks`: model.Lock-like (`id`, `motion`)."""
    return sorted(int(lk.id) for lk in locks if getattr(lk, "motion", "") == config.MOTION_MODELLED_MESH)


def card_index(rest_names, anim_names):
    """(ri, ai, covered, by_name): which card point of input 2 goes to which rest hair mesh point, as `card_points`
    takes them (rest point ri[k] <- anim point ai[k]). It depends on the names only, so the network keeps it while
    input 2's names stay the same (`grooming_shot.cook_cards`, W8 F3)."""
    rn = np.asarray(rest_names, dtype=object)
    an = np.asarray(anim_names, dtype=object)
    covered = np.zeros(len(rn), bool)
    by_name = {}
    none = np.zeros(0, np.int64)
    if len(rn) == 0:
        return none, none, covered, by_name
    if not any(rn) or not any(an):
        # unnamed on either side: one mesh each, matched by count
        by_name[""] = (len(rn), len(an))
        if len(an) == len(rn):
            covered[:] = True
            return np.arange(len(rn)), np.arange(len(an)), covered, by_name
        return none, none, covered, by_name
    ris, ais = [none], [none]
    for name in dict.fromkeys(rn.tolist()):
        ri = np.flatnonzero(rn == name)
        ai = np.flatnonzero(an == name)
        by_name[name] = (len(ri), len(ai))
        if len(ai) == len(ri) and len(ri):
            ris.append(ri)
            ais.append(ai)
            covered[ri] = True
    return np.concatenate(ris), np.concatenate(ais), covered, by_name


def card_points(rest_names, anim_names, anim_P, rest_P, index=None):
    """(P, covered, by_name): the animated cards in the rest hair mesh's point order.

    `rest_names` (N,) the name of each rest point's mesh; `anim_names` (M,) / `anim_P` (M, 3) the card points of input 2
    and their mesh's name. Inside one name the points are taken in order when the counts agree (a USD export keeps a
    mesh's point order). When neither side names its meshes (every name ""), the whole card part is one mesh.
    `rest_P` (N, 3) fills the points not covered. `by_name` {name: (rest count, anim count)} for the report. `index`:
    `card_index` of these names, when the caller kept it."""
    ri, ai, covered, by_name = index if index is not None else card_index(rest_names, anim_names)
    AP = np.asarray(anim_P, dtype=float).reshape(-1, 3)
    P = np.array(rest_P, dtype=float).reshape(-1, 3).copy()
    P[ri] = AP[ai]
    return P, covered.copy(), dict(by_name)


def lock_status(ids, piece_points, drawn, covered, P, rest_names=None, by_name=None) -> dict:
    """{lock id: (status, why)} for the Modelled-mesh locks `ids`.

    `piece_points` {lock id: rest point indices of its card piece} (empty or missing: no piece); `drawn` the ids drawn
    on the skin; a lock that follows gets its card mesh's name as `why` (the panel's line names it); `covered` / `P` from `card_points`; `rest_names` and `by_name` to name the card mesh in a line."""
    out = {}
    covered = np.asarray(covered, bool)
    P = np.asarray(P, dtype=float).reshape(-1, 3)
    names = np.asarray(rest_names, dtype=object) if rest_names is not None else None
    for i in ids:
        if i in drawn:
            out[i] = (DRAWN, "drawn on the skin, it has no card")
            continue
        pts = np.asarray(piece_points.get(i, ()), dtype=np.int64)
        if len(pts) == 0:
            out[i] = (NO_PIECE, "the rest hair mesh holds no card piece for it")
            continue
        if not covered[pts].all():
            miss = pts[~covered[pts]]
            mesh = str(names[miss[0]]) if names is not None and len(miss) else ""
            rest_n, anim_n = (by_name or {}).get(mesh, (0, 0))
            label = f"card mesh {mesh}" if mesh else "the card mesh"
            if anim_n == 0:
                out[i] = (NO_CARD, f"{label} is not in input 2")
            else:
                out[i] = (COUNT, f"{label} has {anim_n} points in input 2, {rest_n} at rest")
            continue
        bad = int((~np.isfinite(P[pts])).any(axis=1).sum())
        if bad:
            out[i] = (NOT_FINITE, f"{bad} points of its card are not a number at this frame")
            continue
        out[i] = (FOLLOWS, str(names[pts[0]]) if names is not None else "")    # why = its card mesh's name
    return out


def zones(ids, kinds: dict) -> dict:
    """{lock id: (z0, zb, share)} of W5's root zone by the lock's kind (P7); `kinds` {id: (name, kind)}."""
    return {i: shot.ROOT_ZONES[kinds.get(i, ("", shot.KIND_BASE))[1]] for i in ids}


def lines(status: dict, names: dict) -> tuple[str, list]:
    """(the panel's part, the node info's lines). Following locks are counted in the info; one line a lock that stays
    at rest, and the panel's part counts them ("2 Modelled-mesh locks at rest: no card in input 2")."""
    if not status:
        return "", []
    nm = lambda i: names.get(i, f"lock {i}")                     # noqa: E731
    on = [i for i, (s, _w) in sorted(status.items()) if s == FOLLOWS]
    off = [(i, w) for i, (s, w) in sorted(status.items()) if s != FOLLOWS]
    info = []
    if on:
        verb = "follows" if len(on) == 1 else "follow"
        info.append(f"{shot._count(len(on), 'lock')} on Modelled mesh {verb} their card in input 2")
    info += [f"{nm(i)}: Modelled mesh, {w}: at rest on the skin" for i, w in off]
    line = ""
    if off:
        whys = {w for _i, w in off}
        tail = off[0][1] if len(whys) == 1 else "see the node info"
        line = f"{shot._count(len(off), 'Modelled-mesh lock')} at rest ({tail})"
    return line, info


def zone_words(kind: str) -> str:
    """W5's root zone of a lock kind as the panel says it: "back zone 10 % / 10 %", "bang zone 3 / 9 cm"."""
    z0, zb, share = shot.ROOT_ZONES.get(kind, shot.ROOT_ZONES[shot.KIND_BASE])
    word = kind if kind in shot.ROOT_ZONES else shot.KIND_BASE
    if share:
        return f"{word} zone {z0 * 100:g} % / {zb * 100:g} %"
    return f"{word} zone {z0:g} / {zb:g} cm"


def note(ids, status: dict | None, names: dict, kinds: dict, shot_in: str = "rig") -> tuple[str, bool]:
    """(the line under the Motion row, warn) for the Modelled-mesh locks `ids` of a selection (the user's pick B of
    t210's mockups, 2026-12-14). `status` {id: (code, why)} from the last shot cook (`shot_status`' "modelled"; None or
    missing ids: no shot read yet); `kinds` {id: (name, kind)}. Warn (amber, with a warning sign) when one of them has
    no card this frame: it stays at rest on the skin. `shot_in`: "rig" (input 2 holds a rig mesh), "cards" (input 2
    without one: v0.2b, every lock follows its card), "none" (input 2 not wired)."""
    ids = sorted(ids)
    if not ids:
        return "", False
    if shot_in == "none":
        return "Follows its card once the shot's rig mesh and cards are in input 2", False
    if shot_in == "cards":
        return "Input 2 holds no rig mesh: every lock follows its card (as v0.2b)", False
    nm = lambda i: names.get(i, f"lock {i}")                     # noqa: E731
    kset = sorted({kinds.get(i, ("", shot.KIND_BASE))[1] for i in ids})
    zone = zone_words(kset[0]) if len(kset) == 1 else "root zone by lock kind"
    st = {i: status[i] for i in ids if status and i in status}
    off = [(i, st[i]) for i in ids if i in st and st[i][0] != FOLLOWS]
    if off:
        if len(ids) == 1:
            i, (code, why) = off[0]
            if code == NO_CARD:
                return f"Input 2 has no card for {nm(i)}: it stays at rest on the skin", True
            return f"{nm(i)}: {why}; it stays at rest on the skin", True
        shown = ", ".join(nm(i) for i, _s in off[:3]) + (", ..." if len(off) > 3 else "")
        which = f"these {len(ids)} locks" if len(off) == len(ids) else f"{len(off)} of {len(ids)} ({shown})"
        they = "it stays" if len(off) == 1 else "they stay"
        if all(s[0] == NO_CARD for _i, s in off):
            return f"Input 2 has no card for {which}: {they} at rest on the skin", True
        return f"Input 2 has no matching card for {which}: {they} at rest on the skin (node info says why)", True
    if len(ids) == 1:
        i = ids[0]
        card = f" ({st[i][1]})" if i in st and st[i][1] else ""
        head = f"Follows its card in input 2{card}" if i in st else "Follows its card in input 2 (no shot read yet)"
        return f"{head}; roots on the scalp, {zone}", False
    head = (f"{shot._count(len(ids), 'lock')} follow their cards in input 2" if len(st) == len(ids)
            else f"{shot._count(len(ids), 'lock')} follow their cards in input 2 (no shot read yet)")
    return f"{head}; roots on the scalp, {zone}", False


__all__ = ["COUNT", "DRAWN", "FOLLOWS", "NO_CARD", "NO_INPUT", "NO_PIECE", "NOT_FINITE", "card_index", "card_points",
           "lines", "lock_status", "modelled_ids", "note", "zone_words", "zones"]
