"""Typed numbers as Houdini's own parameter fields take them, for every number field of the panel. Pure: no Qt.

Measured on Houdini 22.0.466 (hython, a float parm set from text):
- "." is the only decimal mark and there is no thousands separator: "1,500", "1,5" and "1,000.5" are errors.
- Constant math is evaluated: + - * / % ^ and parentheses. A sign binds tighter than "^" ("-2^2" is 4), "^" reads
  left to right ("2^3^2" is 64), "/0" and "%0" give 0, "_" between digits is skipped ("1_500").
- A number is shown without trailing zeros and without a separator.
Where this is stricter than the parm: Houdini takes the leading number of junk ("12abc" is 12, "1 500" is 1), returns
odd values for "(-8)^0.5" (-8) and infinity for "1e999"; a field here refuses all of these and keeps its value.
Variables and functions ($F, sqrt) are not read: a field stores one number, it cannot hold an expression.
"""

from __future__ import annotations

import math
import re
from typing import Any

PER_CM2 = ("/cm²", "/cm2")
DEGREES = ("degrees", "degree", "deg", "°")
TIMES = ("×", "x")
TIP = "tip"           # a measured lock's tip share, shown "tip 0.5" (t225)

DECIMALS = 4          # what the panel stores (every typed value is rounded to 4)
SHOWN_DIGITS = 6      # ...of which a field shows this many significant digits, so a long one is not clipped
DRAG_DIGITS = 3       # a slider drag lands on this many significant digits

_TOKEN = re.compile(r"\s*(?:((?:[0-9][0-9_]*(?:\.[0-9_]*)?|\.[0-9][0-9_]*)(?:[eE][+-]?[0-9]+)?)|([-+*/%^()]))")


class _Bad(ValueError):
    pass


def _tokens(s: str) -> list:
    out, at, end = [], 0, len(s.rstrip())
    while at < end:
        m = _TOKEN.match(s, at)
        if m is None:
            raise _Bad(s)
        out.append(float(m[1].replace("_", "")) if m[1] else m[2])
        at = m.end()
    return out


def _evaluate(tokens: list) -> float:
    at = 0

    def peek():
        return tokens[at] if at < len(tokens) else None

    def take():
        nonlocal at
        at += 1
        return tokens[at - 1]

    def unary() -> float:
        t = peek()
        if t is None:
            raise _Bad("end")
        take()
        if isinstance(t, float):
            return t
        if t in ("+", "-"):
            v = unary()
            return -v if t == "-" else v
        if t == "(":
            v = total()
            if peek() != ")":
                raise _Bad("(")
            take()
            return v
        raise _Bad(t)

    def power() -> float:
        v = unary()
        while peek() == "^":
            take()
            e = unary()
            if v == 0.0 and e < 0.0:
                v = 0.0
                continue
            v = v ** e
            if isinstance(v, complex):
                raise _Bad("^")
        return v

    def product() -> float:
        v = power()
        while peek() in ("*", "/", "%"):
            op = take()
            other = power()
            if op == "*":
                v *= other
            elif other == 0.0:
                v = 0.0
            else:
                v = v / other if op == "/" else math.fmod(v, other)
        return v

    def total() -> float:
        v = product()
        while peek() in ("+", "-"):
            v = v + product() if take() == "+" else v - product()
        return v

    value = total()
    if at != len(tokens):
        raise _Bad("extra")
    return value


def _without_unit(s: str, units: tuple[str, ...]) -> str:
    """`s` with one of the field's units taken off its end ("×", "x" and "tip" also off its start)."""
    low = s.lower()
    for unit in sorted(units, key=len, reverse=True):
        if low.endswith(unit.lower()):
            return s[:-len(unit)].rstrip()
    for unit in units:
        if unit in (*TIMES, TIP) and low.startswith(unit):
            return s[len(unit):].lstrip()
    return s


def units_of(unit: str | None) -> tuple[str, ...]:
    """The suffixes a field whose unit is `unit` takes after its number."""
    for group in (PER_CM2, DEGREES, TIMES):
        if unit in group:
            return group
    return (unit,) if unit else ()


def parse(value: Any, units: tuple[str, ...] = ()) -> float | None:
    """The number `value` (a field's text, or already a number) stands for; None when it is not one."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        v = float(value)
    else:
        try:
            v = float(_evaluate(_tokens(_without_unit(str(value).strip(), units))))
        except (ValueError, OverflowError, RecursionError):
            return None
    return v if math.isfinite(v) else None


def text(value: float, decimals: int = DECIMALS) -> str:
    """A number as a field shows it: no thousands separator, no trailing zeros, "0" never "-0"."""
    v = float(value)
    if 1.0 <= abs(v) < math.inf:
        decimals = min(decimals, max(0, SHOWN_DIGITS - 1 - math.floor(math.log10(abs(v)))))
    s = f"{v:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def whole(value: float) -> int:
    """A whole-number field's value, rounded half away from zero as a Houdini int parm does (2.5 -> 3)."""
    return int(math.copysign(math.floor(abs(value) + 0.5), value))


def dragged(value: float) -> float:
    """A slider's position as a short number, so what is stored is what the field shows."""
    v = float(value)
    if not v or not math.isfinite(v):
        return 0.0
    return float(round(v, max(0, DRAG_DIGITS - 1 - math.floor(math.log10(abs(v))))))


def refusal(typed: str, label: str, kept: str = "") -> str:
    """The message line when a field's text is not a number; `kept` is what the field still holds."""
    stays = f"{label} stays {kept}" if kept else f"{label} is unchanged"
    hint = ' (decimals take ".", no thousands separator)' if "," in str(typed) else ""
    return f'"{str(typed).strip()}" is not a number: {stays}{hint}'
