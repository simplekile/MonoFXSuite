"""v0.4 P8, a lock's side for its bones (`<lock>_NN.l` / `.r` / `.x`, docs/plans/grooming_v0_4.md 5.3 and pick P8 (a)):
Auto follows the rule (`rig.auto_side`), Left / Right / Centre is the artist's override, stored on the lock
(`Lock.side`, None = Auto). Controller mixin, no Qt, no hou: the Properties row's spec (`side_props`) and its write
(`set_side`, one undo step, several locks at once).

Frozen sides: a chain's side is frozen with its names at its first publish (W3). A side changed on a lock whose chain
is published leaves the bones as they are; "Rename bones" (the lock row's menu) re-derives names and side from the lock
as it is now, so that is how a published chain takes the new side, the way a renamed lock takes its new name. The note
under the row says which locks keep their frozen side.
"""
from __future__ import annotations

from tools.fx.grooming import config, model

SIDE_KEY = "side"
SIDE_LABEL = "Side"
AUTO = "auto"
# the menu row's (stored value, word) pairs: 0 Auto, then config.RIG_SIDES_NAMES' order would read l, r, x
SIDE_ORDER: tuple[str, ...] = (AUTO, "l", "r", "x")
SIDE_WORDS = {AUTO: "Auto", "l": "Left", "r": "Right", "x": "Centre"}
SIDE_CHOICES: tuple[tuple[float, str], ...] = tuple((float(i), SIDE_WORDS[s]) for i, s in enumerate(SIDE_ORDER))
SIDE_TIP = ("The side its bones end in: .l, .r or .x (Auto-Rig Pro's names). Auto: from where the lock lies against "
            "the head's centre plane (left = the character's left, +X). The side is frozen with the bone names at "
            "the first publish; after that a change reaches the bones through Rename bones (the lock's menu).")
UNDO_PREFIX = f"{config.HDA_LABEL}: "


def side_value(side: str | None) -> float:
    return float(SIDE_ORDER.index(side)) if side in SIDE_ORDER else 0.0


def side_of_value(value: float) -> str | None:
    """The stored side for a menu value: None for Auto."""
    i = int(round(float(value)))
    s = SIDE_ORDER[i] if 0 <= i < len(SIDE_ORDER) else AUTO
    return None if s == AUTO else s


def bones_side(record: model.RigRecord | None, pending, lock_id: int) -> tuple[str, str, str] | None:
    """(published side, since which version, side from the next publish) of the lock's chain; the last is "" when no
    pending Rename bones changes the side. None when no chain of it is published (or it is gone: it comes back with
    the side it had)."""
    entry = None if record is None else record.entry(lock_id)
    if entry is None or entry.gone:
        return None
    since = entry.first_version
    for old, new, version in entry.renames:     # oldest first; old / new are "base.side"
        if old.rpartition(".")[2] != new.rpartition(".")[2]:
            since = version
    after = next((p.side for p in pending if p.lock_id == lock_id), entry.side)
    return entry.side, since, "" if after == entry.side else after


def side_note(locks: list[model.Lock], auto: dict[int, str], record: model.RigRecord | None,
              pending) -> tuple[str, bool]:
    """The line under the Side row: (text, warn). Warn when a lock wants a side its chain does not have and will not
    have at the next publish."""
    stale, frozen = [], []
    for lk in locks:
        want = lk.side or auto.get(lk.id)
        have = bones_side(record, pending, lk.id)
        if have is None:
            continue
        frozen.append(lk)
        if want is not None and want != (have[2] or have[0]):
            stale.append((lk, have, want))
    if len(locks) == 1 and frozen:
        side, since, after = bones_side(record, pending, locks[0].id)
        coming = f"Bones end in .{side} at {record.version}; .{after} from the next publish (Rename bones)."
        if stale:
            want = stale[0][2]
            if after:
                return f"{coming} Rename bones again gives them .{want} (anim keyed on them breaks).", True
            return (f"Bones stay .{side}, frozen at {since}. Rename bones gives them .{want} "
                    "(anim keyed on them breaks)."), True
        return (coming if after else f"Bones end in .{side}, frozen at {since}."), False
    if stale:
        return (f"{len(stale)} of {len(locks)} locks keep their frozen side until Rename bones "
                "(anim keyed on them breaks)."), True
    if len(locks) == 1:
        lk = locks[0]
        a = auto.get(lk.id)
        if lk.side is None:
            return (f"Bones end in .{a}: by where the lock lies." if a else "Bones take the side the rule gives at "
                    "the publish."), False
        return f"Bones end in .{lk.side}" + (f" (Auto would give .{a})." if a and a != lk.side else "."), False
    if frozen:
        return f"{len(frozen)} of {len(locks)} locks have bones published: their side is frozen.", False
    return "", False


class SideMixin:
    """For GroomController: the Side row of a lock selection and its write."""

    def _auto_sides(self) -> dict[int, str]:
        read = getattr(getattr(self, "adapter", None), "rig_auto_sides", None)
        node = getattr(self, "node", None)
        if read is None or node is None:
            return {}
        try:
            return dict(read(node) or {})
        except Exception:
            return {}

    def side_props(self, data: model.GroomData, props: dict) -> dict:
        """props["side_row"] (a `_SettingRow` spec) and props["side_note"] for a lock selection."""
        kind, ids = self.selection
        if kind != "locks":
            return props
        locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None]
        if not locks:
            return props
        auto = self._auto_sides()
        values = [lk.side for lk in locks]
        mixed = any(v != values[0] for v in values[1:])
        n_own = sum(v is not None for v in values)
        autos = {auto.get(lk.id) for lk in locks if lk.side is None}
        choices = list(SIDE_CHOICES)
        if len(autos) == 1 and None not in autos:
            choices[0] = (0.0, f"Auto ({SIDE_WORDS[autos.pop()]})")
        props["side_row"] = {
            "key": SIDE_KEY, "label": SIDE_LABEL, "unit": "", "value": side_value(values[0] or AUTO),
            "mixed": mixed, "resettable": n_own > 0, "range": (0.0, float(len(SIDE_ORDER) - 1)),
            "choices": tuple(choices), "tip": SIDE_TIP, "below": None,
            "source": "mixed" if mixed else "lock" if n_own else "builtin", "source_name": "",
            "mark": "own" if n_own == len(locks) else "some" if n_own else "",
            "set_on": (n_own, len(locks)) if 0 < n_own < len(locks) else None, "scale": 1.0,
            "where": "Each lock has its own Side: a group or All locks pass none down (Auto unless set)."}
        text, warn = side_note(locks, auto, data.rig, data.rig_pending)
        props["side_note"] = (text, warn) if text else None
        return props

    def set_side(self, value: float) -> bool:
        """Every selected lock's Side, one undo step ("MONO Grooming: Side Right on hair_bang_05")."""
        kind, ids = self.selection
        if kind != "locks" or not ids:
            return False
        side = side_of_value(value)
        holder: dict = {}

        def change(data: model.GroomData):
            locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None]
            if not locks or all(lk.side == side for lk in locks):
                return False
            for lk in locks:
                lk.side = side
            holder["name"] = locks[0].name if len(locks) == 1 else f"{len(locks)} locks"
            holder["frozen"] = sum(bones_side(data.rig, data.rig_pending, lk.id) is not None for lk in locks)

        word = SIDE_WORDS[side or AUTO]
        ok = self._edit(f"{UNDO_PREFIX}{SIDE_LABEL} {word} on {self._label_target()}", change)
        if ok:
            tail = "; bones published already keep theirs until Rename bones" if holder.get("frozen") else ""
            self.view.set_message(f"{SIDE_LABEL} = {word} on {holder['name']}{tail}")
        return ok


__all__ = ["AUTO", "SIDE_CHOICES", "SIDE_KEY", "SIDE_LABEL", "SIDE_ORDER", "SIDE_TIP", "SIDE_WORDS", "SideMixin",
           "bones_side", "side_note", "side_of_value", "side_value"]
