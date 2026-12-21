"""Quick shade's colour ramp (t191, mockup B the user's pick, 2026-12-12): a strand's colour from root (0) to tip (1).

A ramp is {"blend": "smooth" | "linear" | "hard", "keys": [key, ...]}, keys sorted by place:
  {"pos": 0.3, "mul": 1.0}            follows Hair color: Hair color x mul (a new Hair color recolours it)
  {"pos": 1.0, "rgb": [r, g, b]}      its own colour (dyed tips, a two-tone band)
It replaces Root darkness / length and Tip lightness where it is set. None anywhere (no level set one) is the
classic profile (`classic`), which the network draws by t166's formula to the bit, so an untouched groom keeps its
look. Levels: the node's (parm `config.SHADE_RAMP_PARM`, `to_text`), a group's or a lock's (groom_data
`shade_look["shade_ramp"]`, `clean`); lock > group > node, the whole ramp, never key by key.

The network reads a ramp as floats (`to_flat`): [blend, n, then per key pos, mode (0 follows, 1 own), a, b, c]; a
follow key's a is its mul. Pure Python: the panel paints its bar with `evaluate` / `classic`, tests check the VEX
against it.
"""
from __future__ import annotations

import math
from typing import Any

BLENDS = ("smooth", "linear", "hard")
BLEND_LABELS = {"smooth": "Smooth", "linear": "Linear", "hard": "Hard"}
KEYS_MIN = 2
KEYS_MAX = 8
MUL_RANGE = (0.0, 3.0)
KEY_FIELDS = 5            # pos, mode, a, b, c
FLAT_HEAD = 2             # blend, n

Rgb = tuple[float, float, float]


def _num(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def _clamp(x: float, lo: float, hi: float) -> float:
    return min(max(x, lo), hi)


def clean_key(k: Any) -> dict | None:
    """One key with a finite place in 0..1 and either a mul (0..3) or an rgb (0..1 each); anything else None."""
    if not isinstance(k, dict):
        return None
    pos = _num(k.get("pos"))
    if pos is None:
        return None
    pos = _clamp(pos, 0.0, 1.0)
    rgb = k.get("rgb")
    if isinstance(rgb, (list, tuple)) and len(rgb) == 3:
        vals = [_num(c) for c in rgb]
        if all(v is not None for v in vals):
            return {"pos": pos, "rgb": [_clamp(v, 0.0, 1.0) for v in vals]}
        return None
    mul = _num(k.get("mul"))
    if mul is None:
        return None
    return {"pos": pos, "mul": _clamp(mul, *MUL_RANGE)}


def clean(v: Any) -> dict | None:
    """A ramp with KEYS_MIN..KEYS_MAX clean keys sorted by place (a stable sort: keys at one place keep their order;
    past KEYS_MAX the last ones are dropped) and a known blend (else smooth); anything else None."""
    if not isinstance(v, dict):
        return None
    raw = v.get("keys")
    if not isinstance(raw, (list, tuple)):
        return None
    keys = [k for k in (clean_key(x) for x in raw) if k is not None][:KEYS_MAX]
    if len(keys) < KEYS_MIN:
        return None
    keys.sort(key=lambda k: k["pos"])
    blend = v.get("blend") if v.get("blend") in BLENDS else "smooth"
    return {"blend": blend, "keys": keys}


def to_flat(ramp: dict | None) -> list[float]:
    """The floats the network reads; [] for none."""
    r = clean(ramp)
    if r is None:
        return []
    out = [float(BLENDS.index(r["blend"])), float(len(r["keys"]))]
    for k in r["keys"]:
        if "rgb" in k:
            out += [k["pos"], 1.0, *k["rgb"]]
        else:
            out += [k["pos"], 0.0, k["mul"], 0.0, 0.0]
    return out


def from_flat(vals) -> dict | None:
    vals = [float(x) for x in vals]
    if len(vals) < FLAT_HEAD:
        return None
    b, n = int(round(vals[0])), int(round(vals[1]))
    if not 0 <= b < len(BLENDS) or len(vals) != FLAT_HEAD + n * KEY_FIELDS:
        return None
    keys = []
    for i in range(n):
        pos, mode, a, bb, c = vals[FLAT_HEAD + i * KEY_FIELDS: FLAT_HEAD + (i + 1) * KEY_FIELDS]
        keys.append({"pos": pos, "rgb": [a, bb, c]} if mode >= 0.5 else {"pos": pos, "mul": a})
    return clean({"blend": BLENDS[b], "keys": keys})


def to_text(ramp: dict | None) -> str:
    """The node parm's text: the flat floats by spaces ("" = none), which the network splits."""
    return " ".join(repr(round(x, 6)) for x in to_flat(ramp))


def from_text(text: str) -> dict | None:
    try:
        return from_flat(text.split())
    except (ValueError, AttributeError):
        return None


def key_color(key: dict, hair: Rgb) -> Rgb:
    if "rgb" in key:
        return tuple(key["rgb"])
    return tuple(c * key["mul"] for c in hair)


def _smooth(t: float) -> float:
    """VEX smooth(0, 1, t)."""
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def evaluate(ramp: dict, hair: Rgb, u: float) -> Rgb:
    """The ramp's colour at u (0 root .. 1 tip) for this hair colour, before Random: as VEX_SHADE_COLOR does."""
    keys = ramp["keys"]
    if u <= keys[0]["pos"]:
        return key_color(keys[0], hair)
    if u >= keys[-1]["pos"]:
        return key_color(keys[-1], hair)
    i = 0
    while i < len(keys) - 2 and u >= keys[i + 1]["pos"]:
        i += 1
    a, b = keys[i], keys[i + 1]
    t = (u - a["pos"]) / max(b["pos"] - a["pos"], 1e-6)
    t = _smooth(t) if ramp["blend"] == "smooth" else 0.0 if ramp["blend"] == "hard" else t
    ca, cb = key_color(a, hair), key_color(b, hair)
    return tuple(x + (y - x) * t for x, y in zip(ca, cb))


def classic_factor(root_dark: float, root_len: float, tip_light: float, u: float) -> float:
    """t166's profile: darker roots over the root length, lighter tips (VEX_SHADE_COLOR's lines)."""
    s = _smooth(u / max(root_len, 1e-3))
    return (root_dark + (1.0 - root_dark) * s) * (1.0 + (tip_light - 1.0) * u)


def classic(root_dark: float, root_len: float, tip_light: float, hair: Rgb, u: float) -> Rgb:
    f = classic_factor(root_dark, root_len, tip_light, u)
    return tuple(c * f for c in hair)


def natural(root_dark: float, root_len: float, tip_light: float) -> dict:
    """The classic profile as follow keys (the ramp an edit starts from, preset Natural): its brightness at the
    root, half the root length, the root length and the tip, smooth."""
    places = [0.0, 1.0]
    rl = _clamp(root_len, 0.0, 1.0)
    if rl < 0.98:
        places[1:1] = [rl * 0.5, rl]
    else:
        places[1:1] = [0.5]
    return {"blend": "smooth",
            "keys": [{"pos": round(p, 4), "mul": round(classic_factor(root_dark, root_len, tip_light, p), 4)}
                     for p in places]}


# what the presets lay over any hair colour: follow keys keep Hair color, own colours are the dye
_LIGHT = (0.86, 0.72, 0.5)
_FROST = (0.93, 0.87, 0.74)
_DARK = (0.03, 0.025, 0.02)
PRESETS = ("Natural", "Ombré", "Two-tone", "Tips", "Roots")
PRESET_TIPS = {
    "Natural": "Today's look as a ramp: darker roots, lighter tips, all following Hair color",
    "Ombré": "Hair color at the roots fading to a light dyed colour at the tip",
    "Two-tone": "A hard change at the middle: Hair color, then a light dyed colour",
    "Tips": "Frosted tips: the last 15 % lighten to a pale colour",
    "Roots": "A dark regrowth band at the roots, then Hair color",
}


def preset(name: str, root_dark: float = 0.35, root_len: float = 1.0, tip_light: float = 1.35) -> dict:
    """A preset ramp; Natural from the classic values of the level it starts on."""
    if name == "Natural":
        return natural(root_dark, root_len, tip_light)
    if name == "Ombré":
        keys = [{"pos": 0.0, "mul": 0.35}, {"pos": 0.3, "mul": 1.0}, {"pos": 1.0, "rgb": list(_LIGHT)}]
        return {"blend": "smooth", "keys": keys}
    if name == "Two-tone":
        return {"blend": "hard", "keys": [{"pos": 0.0, "mul": 0.8}, {"pos": 0.5, "rgb": list(_LIGHT)}]}
    if name == "Tips":
        keys = [{"pos": 0.0, "mul": 0.35}, {"pos": 0.3, "mul": 1.0}, {"pos": 0.85, "mul": 1.1},
                {"pos": 1.0, "rgb": list(_FROST)}]
        return {"blend": "smooth", "keys": keys}
    if name == "Roots":
        keys = [{"pos": 0.0, "rgb": list(_DARK)}, {"pos": 0.12, "rgb": list(_DARK)}, {"pos": 0.22, "mul": 1.1},
                {"pos": 1.0, "mul": 1.3}]
        return {"blend": "smooth", "keys": keys}
    raise ValueError(f"no ramp preset {name!r}: one of {', '.join(PRESETS)}")


def preset_of(ramp: dict | None) -> str | None:
    """The preset a ramp is (Natural only from the default classic values), else None."""
    r = clean(ramp)
    if r is None:
        return None
    for name in PRESETS:
        if same(r, preset(name)):
            return name
    return None


def same(a: dict | None, b: dict | None, eps: float = 1e-4) -> bool:
    a, b = clean(a), clean(b)
    if a is None or b is None:
        return a is b
    fa, fb = to_flat(a), to_flat(b)
    return len(fa) == len(fb) and all(abs(x - y) <= eps for x, y in zip(fa, fb))


# ---- edits the panel makes (each returns a new clean ramp, or None when it cannot) ----
def with_key(ramp: dict, i: int, **change) -> dict:
    keys = [dict(k) for k in ramp["keys"]]
    k = keys[i]
    if "rgb" in change:
        k.pop("mul", None)
        k["rgb"] = list(change["rgb"])
    if "mul" in change:
        k.pop("rgb", None)
        k["mul"] = change["mul"]
    if "pos" in change:
        k["pos"] = change["pos"]
    return clean({"blend": ramp["blend"], "keys": keys})


def add_key(ramp: dict, pos: float, hair: Rgb) -> tuple[dict, int] | None:
    """A key at `pos` with the ramp's colour there: a follow key between two follow keys (their mul blended), else
    its own colour. Returns (ramp, its index), None at KEYS_MAX."""
    if len(ramp["keys"]) >= KEYS_MAX:
        return None
    pos = _clamp(float(pos), 0.0, 1.0)
    keys = ramp["keys"]
    j = sum(1 for k in keys if k["pos"] <= pos)
    lo, hi = keys[max(j - 1, 0)], keys[min(j, len(keys) - 1)]
    if "mul" in lo and "mul" in hi:
        flat = {"blend": ramp["blend"], "keys": [{"pos": k["pos"], "rgb": [k["mul"]] * 3} for k in keys]}
        new = {"pos": pos, "mul": evaluate(flat, (1.0, 1.0, 1.0), pos)[0]}
    else:
        new = {"pos": pos, "rgb": list(evaluate(ramp, hair, pos))}
    out = clean({"blend": ramp["blend"], "keys": keys[:j] + [new] + keys[j:]})
    return out, j


def remove_key(ramp: dict, i: int) -> dict | None:
    if len(ramp["keys"]) <= KEYS_MIN:
        return None
    return clean({"blend": ramp["blend"], "keys": [k for n, k in enumerate(ramp["keys"]) if n != i]})


def brightness(rgb, hair: Rgb) -> float:
    """The mul that keeps an own colour's brightness when it is turned into a follow key."""
    h = sum(hair) / 3.0
    return _clamp((sum(rgb) / 3.0) / h if h > 1e-6 else 1.0, *MUL_RANGE)
