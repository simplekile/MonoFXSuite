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

from tools.fx.grooming import config, model

_CACHE: dict = {}     # node session id -> (main text, measured text, legacy key, GroomData)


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


def view(node, legacy: dict | None = None) -> model.GroomData:
    """The node's groom as kept, NOT a copy: for a cook that only reads it (t169 round 4: the copy cost ~11 ms on the
    dense Helen, twice a cook). Never change what this returns; `read` gives a copy to change."""
    main, mtext = texts(node)
    lkey = tuple(sorted(legacy.items())) if legacy else None
    key = _key(node)
    hit = _CACHE.get(key)
    if hit is not None and hit[2] == lkey and hit[0] == main and hit[1] == mtext:
        return hit[3]
    data = model.GroomData.from_json(main, legacy=legacy, measured=mtext)
    _CACHE[key] = (main, mtext, lkey, data)
    return data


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
    return main


__all__ = ["texts", "clone", "view", "read", "store", "store_texts"]
