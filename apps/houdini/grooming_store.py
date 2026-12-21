"""MONO Grooming: where the node keeps its `GroomData` (t169).

`config.DATA_PARM` holds the groom as JSON without the measured locks' records; `config.MEASURED_PARM` holds those
records (`model.measured_text`), so an edit's undo step copies only the small text (Houdini copies a string parm's
text into the step: 0.14 s for Helen's 3 MB). A node of an HDA without the second parm keeps everything in the
first, as before.

Reads are kept per node by the texts read (`read`): every Python SOP of the network and the adapter read the same
data several times an edit. The caller gets its own copy (measured records shared: they are never changed in
place, only replaced). Every reader and writer of the groom's data goes through here."""
from __future__ import annotations

import copy
import itertools

from tools.fx.grooming import config, model

_CACHE: dict = {}     # node session id -> (main text, measured text, legacy key, GroomData, its `stamp`)
_STAMPS = itertools.count(1)


def texts(node) -> tuple[str, str]:
    """The stored texts as written, never expanded (t84 recheck: `evalParm` expands `\\`, a backtick and `$`)."""
    main = node.parm(config.DATA_PARM).unexpandedString()
    p = node.parm(config.MEASURED_PARM)
    return main, (p.unexpandedString() if p is not None else "")


def clone(data: model.GroomData) -> model.GroomData:
    """A copy to change; the measured records are shared."""
    memo = {id(lk.measured): lk.measured for lk in data.locks if lk.measured is not None}
    return copy.deepcopy(data, memo)


def _key(node):
    try:
        return node.sessionId()
    except Exception:          # a stand-in node (tests)
        return id(node)


def view(node, legacy: dict | None = None, _texts: tuple | None = None) -> model.GroomData:
    """The node's groom as kept, NOT a copy: for a cook that only reads it (t169 round 4: the copy cost ~11 ms on the
    dense Helen, twice a cook). Never change what this returns; `read` gives a copy to change."""
    main, mtext = _texts if _texts is not None else texts(node)
    lkey = tuple(sorted(legacy.items())) if legacy else None
    key = _key(node)
    hit = _CACHE.get(key)
    if hit is not None and hit[2] == lkey and hit[0] == main and hit[1] == mtext:
        return hit[3]
    data = model.GroomData.from_json(main, legacy=legacy, measured=mtext)
    _CACHE[key] = (main, mtext, lkey, data, next(_STAMPS))
    return data


def stamp(node) -> int:
    """t157: a number for the texts `view` / `read` last read for the node: another one once they read other texts (0:
    never read). Reads no text (a 3 MB measured text costs ~2 ms), so ask right after a read."""
    hit = _CACHE.get(_key(node))
    return hit[4] if hit is not None else 0


# t169f: the groom's top-level fields no per-lock cook reads (the skip list of `part_keys`'s shared digest; every other
# field, a new one too, is in it). Why each: regions_stale / stale_why say what Update regions would redo (the panel);
# the *_high counters only keep ids from being reused; orphans are missing locks, which grow nothing; asset names the
# publish; schema is the text's format, the data read from it is digested.
SHARED_SKIP = frozenset({"regions_stale", "stale_why", "id_high", "mask_id_high", "effect_id_high", "section_id_high",
                         "orphans", "asset", "schema"})
_PARTS: dict = {}     # node session id -> (main text, measured text, legacy key, (shared, {lock id: digest}))


def part_keys(node, legacy: dict | None = None, _texts: tuple | None = None) -> tuple[str, dict]:
    """(shared, {lock id: digest}) of the stored texts: `shared` digests every top-level field but `SHARED_SKIP` and
    the measured records, a lock's digest its whole stored record. A per-lock cache keyed by both and the lock's other
    inputs is never stale; an edit of one lock changes that lock's digest alone."""
    import hashlib
    import json
    main, mtext = _texts if _texts is not None else texts(node)
    lkey = tuple(sorted(legacy.items())) if legacy else None
    key = _key(node)
    hit = _PARTS.get(key)
    if hit is not None and hit[2] == lkey and hit[0] == main and hit[1] == mtext:
        return hit[3]
    raw = json.loads(main) if main.strip() else {}
    locks = raw.pop("locks", []) if isinstance(raw, dict) else []
    shared = {k: v for k, v in raw.items() if k not in SHARED_SKIP} if isinstance(raw, dict) else raw
    h = hashlib.sha1(json.dumps(shared, sort_keys=True, ensure_ascii=False).encode())
    h.update(repr(lkey).encode())
    h.update(hashlib.sha1(mtext.encode()).digest())
    per = {}
    for lk in locks:
        per[int(lk.get("id", -1))] = hashlib.sha1(
            json.dumps(lk, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    out = (h.hexdigest(), per)
    _PARTS[key] = (main, mtext, lkey, out)
    return out


def measured_token(node):
    """A token of the measured text `view` last read for the node ((length, hash): Python keeps a string's hash, so
    after the first call it costs nothing), None when nothing was read yet."""
    hit = _CACHE.get(_key(node))
    if hit is None:
        return None
    return (len(hit[1]), hash(hit[1]))


def view_parts(node, legacy: dict | None = None) -> tuple[model.GroomData, tuple[str, dict]]:
    """`view` and `part_keys` from one read of the texts (a 3 MB measured text costs ~1 ms a read)."""
    got = texts(node)
    return view(node, legacy, _texts=got), part_keys(node, legacy, _texts=got)


def read(node, legacy: dict | None = None) -> model.GroomData:
    """The node's groom (`legacy`: as `GroomData.from_json`), a copy the caller may change."""
    return clone(view(node, legacy))


def store_texts(node, data: model.GroomData) -> tuple[str, str | None]:
    """The texts `store` writes: (groom_data, measured_data or None on a node without that parm)."""
    if node.parm(config.MEASURED_PARM) is None:
        return data.to_json(), None
    return data.to_json(measured=False), model.measured_text(data)


def store(node, data: model.GroomData) -> str:
    """Write the groom; a parm whose text is the same is not set (the same text set again recooks the spines and
    copies the text into the undo step). Returns the groom_data text."""
    main, mtext = store_texts(node, data)
    if mtext is not None:
        p = node.parm(config.MEASURED_PARM)
        if p.unexpandedString() != mtext:
            p.set(mtext)
    p = node.parm(config.DATA_PARM)
    if p.unexpandedString() != main:
        p.set(main)
    sync_shade_sets(node, data)
    return main


def shade_set_values(data: model.GroomData) -> dict[str, float]:
    """t177: {set parm: value} for every material set: the groups' / locks' own material, -1 = the groom's."""
    sets, _of, _over = data.shade_material_sets()
    out = {}
    for n in range(1, config.SHADE_SETS):
        own = sets[n - 1] if n <= len(sets) else {}
        for key in config.SHADE_MATERIAL_KEYS:
            out[config.shade_set_parm(key, n)] = float(own.get(key, -1.0))
    return out


def sync_shade_sets(node, data: model.GroomData) -> None:
    """The material sets' parms as groom_data says, in the caller's undo step; a parm already right is not set (an
    HDA from before t177 has none)."""
    for name, v in shade_set_values(data).items():
        p = node.parm(name)
        if p is not None and abs(p.eval() - v) > 1e-7:
            p.set(v)


__all__ = ["texts", "clone", "view", "read", "store", "store_texts", "shade_set_values", "sync_shade_sets", "part_keys", "view_parts", "measured_token", "SHARED_SKIP"]
