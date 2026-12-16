"""Thickness ramp in Properties › Settings (2026-12-16, the user: a ramp along the strand, as Hair Generate's Thickness):
the row's spec (`strand_props`) and its writes, under the Thickness number. The ramp is one value, inherited whole:
lock > group > All locks, else Hair Generate's own taper (`strand_width`). Controller mixin, no Qt, no hou."""
from __future__ import annotations

from tools.fx.grooming import config, model, strand_width

TAPER_SOURCE = "Hair Generate's taper"      # where a ramp no level sets comes from
UNDO_PREFIX = f"{config.HDA_LABEL}: "


class StrandMixin:
    """For GroomController: the Thickness ramp of the selection's level."""

    def strand_ramp_spec(self, data: model.GroomData) -> dict:
        """props["strand_ramp"]: `value` (None: Hair Generate's taper) and the marks of a Settings row."""
        key = model.STRAND_RAMP_SETTING
        _own, levels = self._own_level(data)
        kind, ids = self.selection
        n_set = sum(key in lv for lv in levels)
        if kind == "locks":
            locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None]
            found = [(data.resolve_strand_ramp(lk.id), data.source_of(lk.id, key)) for lk in locks]
        else:
            g = data.group(ids[0]) if kind == "group" else None
            found = [next(((lv[key], name) for lv, name in ((g.overrides if g is not None else {}, "group"),
                                                          (data.defaults, "defaults")) if key in lv), (None, "builtin"))]
        value, source = found[0] if found else (None, "builtin")
        if any(s != source for _v, s in found[1:]):
            source = "mixed"
        mark = ("own" if levels and n_set == len(levels) else "some" if n_set else
                "group" if kind == "locks" and source == "group" else "")
        return {"value": value, "mixed": any(not strand_width.same(v, value) for v, _s in found[1:]),
                "source": source, "own": n_set > 0, "mark": mark, "set_on": (n_set, len(levels)) if mark == "some" else None,
                "source_name": TAPER_SOURCE if source == "builtin" else self._source_name(data, source),
                "below": self._below(data, key), "level": {"locks": "lock", "group": "group"}.get(kind, "defaults")}

    def set_strand_ramp(self, ramp) -> bool:
        """The whole ramp at the selection's level, one undo step; None takes the level's own off."""
        clean = strand_width.clean(ramp) if ramp is not None else None
        if ramp is not None and clean is None:
            raise ValueError(f"not a ramp along the strand: {ramp!r}")
        self._end_drag()
        key, label = model.STRAND_RAMP_SETTING, strand_width.RAMP_LABEL

        def change(data: model.GroomData):
            hit = False
            for lv in self._own_level(data)[1]:
                if clean is None:
                    hit = lv.pop(key, None) is not None or hit
                elif not strand_width.same(lv.get(key), clean):
                    lv[key] = {"unit": clean["unit"], "keys": [list(k) for k in clean["keys"]]}
                    hit = True
            return None if hit else False

        target = self._label_target()
        ok = self._edit(f"{UNDO_PREFIX}{'reset ' if clean is None else ''}{label} on {target}", change)
        if ok:
            below = self._below(self._data or self.data(), key)
            keep = (below["groups"] + below["locks"]) if below and clean is not None else []
            name = strand_width.preset_of(clean)
            said = f"{label} reset on {target}" if clean is None else \
                f"{label} = {name} on {target}" if name else f"{label} set on {target}"
            self.view.set_message(said + (f"; {len(keep)} below keep their own (Reset there to follow)" if keep else ""))
        return bool(ok)

    def set_strand_preset(self, name: str) -> bool:
        return self.set_strand_ramp(strand_width.preset(name))

    def reset_strand_ramp(self) -> bool:
        return self.set_strand_ramp(None)
