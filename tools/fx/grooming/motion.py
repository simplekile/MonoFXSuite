"""v0.4 W6, a lock's Motion in a shot (docs/plans/grooming_v0_4.md 5.6, P11 (a)): Rig mesh (default, W5's follow of
its tube), Modelled mesh (its original animated card piece in input 2, v0.2b's piece deform with W5's root zone on the
scalp; the user's ask 2026-12-14, `modelled.py`) or Houdini sim (it follows the FX artist's simmed guide on input 4,
"Sim guides"). Controller mixin, no Qt, no hou: the Properties row's spec (`motion_props`) and its write (`set_motion`,
one undo step).

The value lives on the lock (`Lock.motion`, schema 18), never as a setting a group or All locks passes down: a sim is
picked lock by lock (long hair). The row is the Settings tab's menu row (`ui._SettingRow` with choices), shown only
for a lock selection; several locks with both values read "mixed".
"""
from __future__ import annotations

from tools.fx.grooming import config, model, modelled, shot

MOTION_KEY = "motion"
MOTION_LABEL = "Motion"
MOTION_WORDS = {config.MOTION_RIG_MESH: "Rig mesh", config.MOTION_MODELLED_MESH: "Modelled mesh",
                config.MOTION_HOUDINI_SIM: "Houdini sim"}
# the menu row's (stored value, word) pairs: the row is a float menu (`_SettingRow`) in config.MOTIONS' order, 0 rig
# mesh, 1 modelled mesh, 2 Houdini sim (the data stores the name, never the number)
MOTION_CHOICES: tuple[tuple[float, str], ...] = tuple((float(i), MOTION_WORDS[m]) for i, m in enumerate(config.MOTIONS))
MOTION_TIP = ("How this lock moves in a shot. Rig mesh: it follows its tube of the animated rig mesh (input 2). "
              "Modelled mesh: it follows its own modelled card, animated in input 2 beside the tubes, roots on the "
              "animated scalp (input 4); without its card in input 2 it stays at rest on the skin. "
              "Houdini sim: its guide goes out on output 4 (Sim guides) for a Vellum hair sim, and the simmed guide "
              "wired into input 4 carries it, roots on the scalp; with nothing wired it follows the rig mesh.")
UNDO_PREFIX = f"{config.HDA_LABEL}: "


def motion_value(motion: str) -> float:
    return float(config.MOTIONS.index(motion)) if motion in config.MOTIONS else 0.0


def motion_of(value: float) -> str:
    i = int(round(float(value)))
    return config.MOTIONS[i] if 0 <= i < len(config.MOTIONS) else config.MOTION_RIG_MESH


class MotionMixin:
    """For GroomController: the Motion row of a lock selection and its write."""

    def _sim_wired(self) -> bool:
        node = getattr(self, "node", None)
        try:
            ins = node.inputs() if node is not None else ()
        except Exception:
            return False
        return len(ins) > 4 and ins[4] is not None

    def _anim_wired(self) -> bool:
        node = getattr(self, "node", None)
        try:
            ins = node.inputs() if node is not None else ()
        except Exception:
            return False
        return len(ins) > 2 and ins[2] is not None

    def _motion_note(self, data: model.GroomData, locks: list, n_sim: int) -> tuple[str, bool] | None:
        """The line under the Motion row (the user's pick B of t210's mockups, 2026-12-14): what the pick does for these
        locks, read from the last shot cook (`shot_status`, which the panel's shot line reads too); amber when input 2
        has no card for a Modelled-mesh lock. None for locks on Rig mesh (the default says nothing)."""
        mod = [lk.id for lk in locks if lk.motion == config.MOTION_MODELLED_MESH]
        if mod:
            st: dict = {}
            read = getattr(getattr(self, "adapter", None), "shot_status", None)
            if read is not None and getattr(self, "node", None) is not None:
                try:
                    st = read(self.node) or {}
                except Exception:
                    st = {}
            shot_in = "none" if not self._anim_wired() else "rig" if st.get("rig") else "cards"
            groups = {g.id: g.name for g in data.groups}
            kinds = {lk.id: (lk.name, shot.lock_kind(lk.name, groups.get(lk.group, ""))) for lk in data.locks}
            text, warn = modelled.note(mod, st.get("modelled") or {}, {lk.id: lk.name for lk in data.locks}, kinds,
                                       shot_in)
            if len(mod) < len(locks):
                text = f"Modelled mesh on {len(mod)} of {len(locks)}: {text[0].lower()}{text[1:]}"
            return text, warn
        if n_sim:
            wired = self._sim_wired()
            return ("Its guide goes out on output 4; " + ("the simmed guide on input 4 carries it" if wired else
                                                          "input 4 not wired: it follows the rig mesh")), False
        return None

    def motion_props(self, data: model.GroomData, props: dict) -> dict:
        """props["motion_row"] (a `_SettingRow` spec) for a lock selection, and a Details line while a sim lock is
        shown ("Houdini sim, input 4 wired" / "..., input 4 not wired: follows the rig mesh")."""
        kind, ids = self.selection
        if kind != "locks":
            return props
        locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None]
        if not locks:
            return props
        values = [lk.motion for lk in locks]
        mixed = any(v != values[0] for v in values[1:])
        n_sim = sum(v == config.MOTION_HOUDINI_SIM for v in values)
        n_mod = sum(v == config.MOTION_MODELLED_MESH for v in values)
        n_own = n_sim + n_mod                   # locks not on the default
        props["motion_row"] = {
            "key": MOTION_KEY, "label": MOTION_LABEL, "unit": "", "value": motion_value(values[0]),
            "mixed": mixed, "resettable": n_own > 0, "range": (0.0, float(len(config.MOTIONS) - 1)),
            "choices": MOTION_CHOICES, "tip": MOTION_TIP, "below": None,
            "source": "mixed" if mixed else "lock" if n_own else "builtin", "source_name": "",
            "mark": "own" if n_own == len(locks) else "some" if n_own else "",
            "set_on": (n_own, len(locks)) if 0 < n_own < len(locks) else None, "scale": 1.0,
            "where": "Each lock has its own Motion: a group or All locks pass none down (Rig mesh unless set)."}
        props["motion_note"] = self._motion_note(data, locks, n_sim)
        if n_sim:
            wired = self._sim_wired()
            text = (f"Houdini sim{'' if n_sim == len(locks) else f' on {n_sim} of {len(locks)}'}, "
                    + ("input 4 wired" if wired else "input 4 not wired: follows the rig mesh"))
            props.setdefault("details", []).append((MOTION_LABEL, text))
        if n_mod:
            text = (f"Modelled mesh{'' if n_mod == len(locks) else f' on {n_mod} of {len(locks)}'}: "
                    "follows its card in input 2, roots on the scalp")
            props.setdefault("details", []).append((MOTION_LABEL, text))
        return props

    def set_motion(self, value: float) -> bool:
        """Every selected lock's Motion, one undo step ("MONO Grooming: Motion Houdini sim on hair_back_04")."""
        kind, ids = self.selection
        if kind != "locks" or not ids:
            return False
        motion = motion_of(value)
        holder: dict = {}

        def change(data: model.GroomData):
            locks = [lk for lk in (data.lock(i) for i in ids) if lk is not None]
            if not locks or all(lk.motion == motion for lk in locks):
                return False
            for lk in locks:
                lk.motion = motion
            holder["name"] = locks[0].name if len(locks) == 1 else f"{len(locks)} locks"

        name = self._label_target()
        ok = self._edit(f"{UNDO_PREFIX}{MOTION_LABEL} {MOTION_WORDS[motion]} on {name}", change)
        if ok:
            tail = ""
            if motion == config.MOTION_HOUDINI_SIM and not self._sim_wired():
                tail = "; wire the simmed guides into input 4 (output 4 holds the guides to sim)"
            elif motion == config.MOTION_MODELLED_MESH:
                tail = "; its animated card goes into input 2 beside the tubes"
            self.view.set_message(f"{MOTION_LABEL} = {MOTION_WORDS[motion]} on {holder['name']}{tail}")
        return ok


__all__ = ["MOTION_CHOICES", "MOTION_KEY", "MOTION_LABEL", "MOTION_TIP", "MOTION_WORDS", "MotionMixin", "motion_of",
           "motion_value"]
