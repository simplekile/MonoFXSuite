"""MONO Grooming's colours from Houdini 22's theme (note 63, look B of A5's rest, t128).

Houdini 22 sets a QApplication dynamic property ``pluto_<role>`` (a QColor) for every role of its new-UI theme
(``hutil.qt.pluto.colors.setApplicationTheme``) and fires ``themes.globalThemeManager().appThemeChanged`` on every
change. `read_pluto` reads them, `derive` maps them onto the panel's tokens (A2's map) and guards every colour that
carries meaning, as A5's mockup did (`ensure` / `best`):

- text on the checked surface (a strip's on button): its own, black or white, whichever reads best when under 4.5:1;
- an excluded / hidden name (`inactive`) 4.5:1 on view, viewAlt and bg;
- the picked cell's outline (`pick`) 3:1 on sel, view and viewAlt;
- chevrons and every icon in `iconTint` 3:1 on the row colours (Houdini's iconTint is white on the light themes);
- placeholder 4.5:1 on a field; meta (status words, sources) 4.5:1 on bg, view, viewAlt, surface;
  label 4.5:1 on bg and surface; header text 4.5:1 on the header.

`palette` turns the tokens into the names the panel's modules paint with (BG_APP, PANE, TEXT_PRIMARY, ...), and
`apply` rebinds those module globals (`restore` puts the originals back). Outside Houdini, or in a Houdini without
the properties, nothing is read and nothing changes: the MonoFX palette stays as it was, pixel for pixel.

No Qt at import: `derive` / `palette` are plain functions on hex strings (tests run without a QApplication).
"""
from __future__ import annotations

from typing import Callable, Iterable

# The pluto roles read (without the "pluto_" prefix): what `derive` uses, nothing else
ROLES = ("bg", "fg", "label", "field", "fieldFg", "uncheckedBase", "button", "buttonFg", "buttonHigh", "pressed",
         "primary", "checkedBase", "checkedFg", "checkedSurface", "checkedSurfaceFg", "viewSurface", "viewSurfaceAlt",
         "header", "secondarySurfaceFg", "divider", "paneDivider", "surface", "surfaceLow", "surfaceHigh",
         "surfaceHigher", "surfaceHighest", "highlightSurface", "highlightSurfaceFg", "highlight", "highlightFg",
         "primarySurface", "primarySurfaceFg", "tooltipSurface", "tooltipFg", "iconTint", "hcs_UsdLocationIsInactive",
         "hcs_ThemeEmerald", "hcs_ThemeBlue", "hcs_ThemeViolet", "hcs_ThemeAmber", "hcs_ThemeRed")
NEEDED = ("bg", "fg", "label", "field", "viewSurface", "highlightSurface", "primary", "button")

INK, PAPER = "#000000", "#ffffff"


# ---------------------------------------------------------------------------
# Colour arithmetic (WCAG 2 relative luminance)
# ---------------------------------------------------------------------------
def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(c: Iterable[float]) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def mix(a: str, b: str, t: float) -> str:
    """a moved t of the way to b."""
    ra, rb = _rgb(a), _rgb(b)
    return _hex(x + (y - x) * t for x, y in zip(ra, rb))


def lum(h: str) -> float:
    def ch(v: int) -> float:
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def ensure(fg: str, bgs: Iterable[str], need: float, toward: str) -> str:
    """fg moved toward `toward` in 2 % steps until it reads `need`:1 on every colour of bgs (the hue stays where it
    can); `toward` itself when no step does."""
    bgs = list(bgs)
    for i in range(51):
        c = mix(fg, toward, i * 0.02)
        if all(ratio(c, b) >= need for b in bgs):
            return c
    return toward


def best(bg: str, *candidates: str) -> str:
    """The candidate that reads best on bg."""
    return max(candidates, key=lambda c: ratio(c, bg))


# ---------------------------------------------------------------------------
# Houdini's tokens -> the panel's
# ---------------------------------------------------------------------------
def derive(P: dict[str, str]) -> dict[str, str]:
    """pluto roles (hex, without the prefix) -> the panel's tokens, guarded (module docstring). Missing optional
    roles fall back to a neighbour, so an older or custom theme still gives a whole set."""
    g = lambda k, alt=None: P.get(k) or (P.get(alt) if alt else None)   # noqa: E731
    bg, fg = P["bg"], P["fg"]
    light = lum(bg) > 0.3
    far = INK if light else PAPER
    view = P["viewSurface"]
    t = {"bg": bg, "fg": fg, "label": P["label"], "field": P["field"], "fieldFg": g("fieldFg", "fg"),
         "fieldButton": g("uncheckedBase", "button"), "button": P["button"], "buttonFg": g("buttonFg", "fg"),
         "buttonHigh": g("buttonHigh") or mix(P["button"], fg, 0.2), "pressed": g("pressed") or mix(P["button"], INK, 0.2),
         "primary": P["primary"], "checkedBase": g("checkedBase") or mix(view, P["primary"], 0.3),
         "checkedFg": g("checkedFg", "primary"), "checkedSurface": g("checkedSurface") or P["button"],
         "checkedSurfaceFg": g("checkedSurfaceFg", "fg"), "view": view, "viewAlt": g("viewSurfaceAlt") or view,
         "header": g("header", "field"), "headerFg": g("secondarySurfaceFg", "label"),
         "divider": g("divider") or mix(bg, INK, 0.3), "paneDivider": g("paneDivider") or mix(bg, INK, 0.25),
         "surface": g("surface") or view, "surfaceLow": g("surfaceLow") or mix(bg, INK, 0.1),
         "surfaceHigh": g("surfaceHigh") or mix(view, fg, 0.03), "surfaceHigher": g("surfaceHigher") or mix(view, fg, 0.05),
         "surfaceHighest": g("surfaceHighest") or mix(view, fg, 0.07), "sel": P["highlightSurface"],
         "highlight": g("highlight", "primary"), "highlightFg": g("highlightFg") or best(g("highlight", "primary"), INK, PAPER),
         "primarySurface": g("primarySurface") or P["button"], "primarySurfaceFg": g("primarySurfaceFg", "fg"),
         "tooltip": g("tooltipSurface", "field"), "tooltipFg": g("tooltipFg", "fg"), "iconTint": g("iconTint", "fg"),
         "inactive": g("hcs_UsdLocationIsInactive") or mix(fg, bg, 0.35)}
    t["hover"] = mix(t["view"], fg, 0.08)
    t["light"] = "1" if light else ""
    rows = [t["view"], t["viewAlt"], t["bg"]]
    # A5's guards
    t["selFg"] = best(t["sel"], fg, INK, PAPER)
    if ratio(t["checkedSurfaceFg"], t["checkedSurface"]) < 4.5:
        t["checkedSurfaceFg"] = best(t["checkedSurface"], t["checkedSurfaceFg"], INK, PAPER)
    t["inactive"] = ensure(t["inactive"], rows, 4.5, far)
    t["pick"] = ensure(t["highlight"], [t["sel"], t["view"], t["viewAlt"]], 3.0, far)
    t["chev"] = ensure(t["iconTint"], [t["view"], t["viewAlt"], t["sel"]], 3.0, far)
    t["placeholder"] = ensure(mix(fg, bg, 0.35), [t["field"]], 4.5, far)
    t["meta"] = ensure(mix(fg, bg, 0.35), [bg, t["view"], t["viewAlt"], t["surface"]], 4.5, far)
    t["label"] = ensure(t["label"], [bg, t["surface"]], 4.5, far)
    t["headerFg"] = ensure(t["headerFg"], [t["header"]], 4.5, fg)
    t["checkedFg"] = ensure(t["checkedFg"], [t["checkedBase"]], 3.0, far)
    t["dim"] = mix(fg, bg, 0.6)
    t["mark"] = ensure(t["primary"], [bg, t["view"], t["sel"]], 3.0, far)   # an accent as a mark / icon / line
    st = {"ok": g("hcs_ThemeEmerald"), "update": g("hcs_ThemeBlue"), "new": g("hcs_ThemeViolet"),
          "warn": g("hcs_ThemeAmber"), "error": g("hcs_ThemeRed")}
    for k, v in st.items():
        if v:
            t["st_" + k] = ensure(v, [bg, t["view"], t["viewAlt"], t["sel"]], 3.0, far)
    return t


def _ROWS(t: dict[str, str]) -> list[str]:   # noqa: N802
    """Every background a tree row is drawn on: the pane, hover, a stack row, the selection, selected + hover."""
    return [t["view"], t["hover"], t["viewAlt"], t["sel"], mix(t["sel"], t["fg"], 0.08)]


def palette(t: dict[str, str]) -> dict[str, str]:
    """The tokens under the names the panel's modules paint with (module globals of ui, ui_look, ui_stack, ...)."""
    pal = {
        "BG_APP": t["bg"], "PANE": t["view"], "BG_RAISED": t["field"], "BG_HOVER": t["hover"],
        "LINE": t["divider"], "SEPARATOR": t["paneDivider"], "ROW_LINE": mix(t["view"], t["divider"], 0.5),
        "SELECTED": t["sel"], "SELECTED_HOVER": mix(t["sel"], t["fg"], 0.08),
        "TEXT_PRIMARY": t["fg"], "TEXT_LABEL": t["label"], "TEXT_META": t["meta"],
        "ACCENT": t["mark"], "ACCENT_FILL": t["primarySurface"], "ACCENT_LINE": mix(t["bg"], t["primary"], 0.45),
        "FIELD_SELECTION": mix(t["field"], t["primary"], 0.4),
        "BUTTON": t["button"], "BUTTON_HOVER": t["buttonHigh"], "BUTTON_PRESSED": t["pressed"],
        "BUTTON_DISABLED": mix(t["button"], t["bg"], 0.6),
        "DIM": t["inactive"], "FAINT": ensure(mix(t["fg"], t["bg"], 0.55), [t["view"], t["hover"]], 3.0, t["fg"]),
        "FAINT_ON_SELECTED": ensure(mix(t["fg"], t["bg"], 0.45), [t["sel"]], 3.0, t["selFg"]),
        "DISABLED_ICON": t["dim"], "STACK_BG": t["viewAlt"],
        "CHECKED": t["checkedSurface"], "CHECKED_HOVER": mix(t["checkedSurface"], t["fg"], 0.1),
        "CHECKED_PRESSED": mix(t["checkedSurface"], INK, 0.15), "PRESSED": t["pressed"],
        "FLAT_HOVER": t["hover"], "FLAT_PRESSED": t["pressed"],
        "FTAB_ON": t["button"], "FTAB_ON_FG": t["buttonFg"], "FTAB_OFF": t["surfaceHigh"],
        "CHECK_OFF": t["fieldButton"], "CHECK_ON": t["checkedBase"], "CHECK_MARK": t["checkedFg"],
        "CHECK_BORDER": t["fieldButton"],
        # t174 live check: a stack row's checkbox, 3:1 on every row background (fieldButton alone: 1.6:1, amber 1.19:1)
        "CHECK_EDGE": ensure(t["fieldButton"], _ROWS(t), 3.0, t["fg"]),
        "CHECK_FILL": ensure(t["label"], _ROWS(t), 3.0, t["fg"]),
        # v13 / v14: the light bar under a picked folder tab / segmented button
        "PICKED_BAR": ensure(t["checkedFg"], [t["button"], t["view"]], 4.5, t["fg"]),
    }
    # v14: Publish armed = a dark WARN surface under the primary's text colour
    pal["PUBLISH_ARMED"] = ensure(mix(t.get("st_warn") or "#f5b14c", t["bg"], 0.45), [t["primarySurfaceFg"]], 4.5, INK)
    if t.get("st_warn"):
        pal["WARN"] = t["st_warn"]
    if t.get("st_error"):   # v14: the error text from the theme's red, 4.5:1 on the window and the panes
        pal["TEXT_ERROR"] = ensure(t["st_error"], [t["bg"], t["view"]], 4.5, t["fg"])
    return pal


PALETTE_NAMES = tuple(palette(derive({k: "#808080" for k in NEEDED}))) + ("WARN", "TEXT_ERROR")


# ---------------------------------------------------------------------------
# Qt side: read the properties, rebind the module globals, follow a theme change
# ---------------------------------------------------------------------------
def read_pluto(app=None) -> dict[str, str] | None:
    """Houdini's pluto_* roles as hex, None when they are not there (outside Houdini, an older Houdini)."""
    try:
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QApplication
        app = app or QApplication.instance()
        if app is None:
            return None
        out = {}
        for role in ROLES:
            v = app.property("pluto_" + role)
            if isinstance(v, QColor) and v.isValid():
                out[role] = v.name()
            elif isinstance(v, str) and v.startswith("#") and len(v) in (7, 9):
                out[role] = v[:7]
        return out if all(k in out for k in NEEDED) else None
    except Exception:
        return None


_ORIGINALS: dict[tuple[str, str], str] = {}
_CURRENT: dict[str, str] | None = None


def current() -> dict[str, str] | None:
    """The tokens applied now, None while the MonoFX palette is in use."""
    return _CURRENT


def apply(modules: Iterable, tokens: dict[str, str] | None) -> bool:
    """Rebind the palette names in each module to `tokens` (None: back to the originals). True when anything
    changed. Only names a module already has are set, so a module keeps its own constants otherwise."""
    global _CURRENT
    modules = list(modules)
    pal = palette(tokens) if tokens else {}
    changed = False
    for mod in modules:
        for name in set(pal) | {n for (m, n) in _ORIGINALS if m == mod.__name__}:
            if not hasattr(mod, name):
                continue
            key = (mod.__name__, name)
            if key not in _ORIGINALS:
                _ORIGINALS[key] = getattr(mod, name)
            want = pal.get(name, _ORIGINALS[key])
            if getattr(mod, name) != want:
                setattr(mod, name, want)
                changed = True
    _CURRENT = dict(tokens) if tokens else None
    return changed


def restore(modules: Iterable) -> bool:
    return apply(modules, None)


def on_theme_change(callback: Callable[[], None]) -> Callable[[], None] | None:
    """Call `callback` after every Houdini theme change; returns the disconnect, None outside Houdini."""
    try:
        from hutil.qt.pluto import themes   # type: ignore[import-not-found]
        signal = themes.globalThemeManager().appThemeChanged
        signal.connect(callback)
        return lambda: signal.disconnect(callback)
    except Exception:
        return None


def fonts(tokens: dict[str, str] | None) -> tuple[str, str]:
    """(body, values) font families: Houdini's own in its theme (Source Sans Pro, Source Code Pro), else ours."""
    return ("Source Sans Pro", "Source Code Pro") if tokens else ("Inter", "Consolas")
