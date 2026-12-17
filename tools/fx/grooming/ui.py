"""
MONO Grooming panel — one window, floating or docked in a Houdini pane.

Look and layout C of t74 (the user's pick, 2026-11-19: "giao diện học hỏi từ tool monofx loader"; mockups in the
sandbox, tests/t74_loader_look/mockups/index.html; lessons.md there): the MonoFX Loader manager's lessons.
  - fewer words: the bars' buttons are 28 px flat icons with a tooltip and an accessible name (Settings, Dock,
    Deform, Isolate, X-ray, Detect locks, Update regions, the tree's tools, Fold, Back); only Publish keeps words;
    Display and Color by keep theirs (they show a value);
  - wide (>= NARROW_PX): the view controls sit in the top bar and Properties run from the top bar to the action
    bar, beside the tree (the Scalp strip spans the window while painting); narrow: the view controls have their
    own bar, Properties under the tree;
  - the tree is painted by `_RowDelegate` (+ `_LayerTree.drawRow / drawBranches`): one background for every row,
    hover / selected / selected + hover, the branch area and chevron in the row's colour, a hairline under each
    row and vertical ones eye | name | status, covered by a hovered or selected row's fill; the eye filled when
    drawn; the status column one width (its widest words, at most 40 %); names cut in the middle;
  - Properties as an inspector: Details (label / value rows, never joined by dots) first, then Values / Brush,
    foldable sections kept per viewer; one-off layer commands on the tree's tools and the right-click menu;
  - every button has hover, pressed, checked, checked + hover; rounded borders 2 px at least (`_border_px`),
    dividers 1 px; thin scroll bars at the pane's edge; the result line two lines at most (whole text in its
    tooltip); a refresh keeps scroll, folds, selection and the current row.
t212 (the user's pick B, 2026-12-14): a node row above the menus: the node's name (its menu: every MONO Grooming node,
Show in Network Editor), its network and the Follow selection toggle (on by default; `ui_nodepick.py`).
Before t74 the zones were:
  top bar      the node, its asset, Settings (font size, X-ray strength), Dock; under it the view bar: what the viewport draws
               (Display, Color by, Deform, Isolate). Viewing never sits next to an action that writes.
  left         the lock tree (All locks › group › lock, Missing locks), each row with its density layers and
               their mask layers (v0.2a, ui_layers.py); eye at the left edge, swatch, name, status;
               a filter, Confirm all while locks are new or to check; drag to reorder or regroup
  right (main) the selection: title, what the viewport does with it, its actions (Hidden, Flip root,
               Exclude), measured shape (cm), then one compact row per setting; with
               nothing selected, the whole groom and the keys
  action bar   loading, the result line (fades); Detect locks, Update regions; version, Publish (the one
               accent button) with its warning when locks are hidden or isolated
Below NARROW_PX wide (a docked panel) the tree sits above the settings and the bars wrap.

Names follow Houdini: Hair Generate's Thickness (and `width`) is one strand's, so the lock's measured
cross-section is "Lock width" / "Lock depth" (W2B: depth, never a second "thickness"); Color (US spelling, as Houdini writes it).

Colour: one accent (Publish, the selection, a drop target, a toggle that is on); status colours only for status (unsure, new,
regions out of date, errors); everything else neutral. Size: every px goes through `Sz`, which is
Houdini's UI scale x the panel's own UI size (saved per user), so fonts and icons follow both.

The panel shows what the controller gives it and fires events back (`on(event, callback)`); it keeps no
data of its own. Palette and icons are Auto Material's (tools/fx/auto_material/ui.py).
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from typing import Any, Callable

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetrics, QIcon, QKeySequence, QPainter, QPainterPath, QPen,
                           QPixmap, QShortcut)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QBoxLayout,
    QCheckBox,
    QLabel,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionSlider,
    QStyleOptionViewItem,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tools.fx.auto_material.logic import STATUS_NEW, STATUS_PINNED
from tools.fx.auto_material.ui import (
    ACCENT,
    ACCENT_FILL,
    ACCENT_LINE,
    BG_APP,
    BG_HOVER,
    BG_RAISED,
    LINE,
    LUCIDE,
    STATUS_COLORS,
    TEXT_ERROR,
    TEXT_LABEL,
    TEXT_META,
    TEXT_PRIMARY,
    _lucide_icon,
    _lucide_pixmap,
    _rgba,
)
from tools.fx.grooming import config
from tools.fx.grooming import limits
from tools.fx.grooming import numfield
from tools.fx.grooming import ui_look as K
from tools.fx.grooming import ui_layers as L
from tools.fx.grooming import ui_spine as SP
from tools.fx.grooming import ui_bones as BN
from tools.fx.grooming import ui_effects as E
from tools.fx.grooming import ui_shelf as SF
from tools.fx.grooming import ui_stack as ST
from tools.fx.grooming import ui_menubar as MB
from tools.fx.grooming import ui_menus as MN
from tools.fx.grooming import ui_shade as SH
from tools.fx.grooming import ui_shells as SHL
from tools.fx.grooming import ui_nodepick as NP
from tools.fx.grooming import ui_shot as SHT
from tools.fx.grooming import ui_strand as STR
from tools.fx.grooming import spine as S
from tools.fx.grooming import theme_tokens as TT
from tools.fx.grooming.effects_panel import SEL_EFFECT, SEL_EFFECT_MASK
from tools.fx.grooming.layers import SEL_LAYER
from tools.fx.grooming.controller import (
    OVERLAP_PRESET_LABELS,
    OVERLAP_PRESET_TIPS,
    SECTION_CAPTIONS,
    PENDING_HELP,
    COLOR_BY_LABELS,
    DISPLAY_LABELS,
    DROP_ABOVE,
    DROP_BELOW,
    DROP_ON,
    ORPHANS_ROW,
    ALL_LOCKS,
    SEL_DEFAULTS,
    SEL_GROUP,
    SEL_LOCKS,
    SEL_NONE,
    SEL_ORPHAN,
    choice_index,
)

LUCIDE.update({
    "eye-off": '<path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/>',
    "scan-search": '<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><circle cx="12" cy="12" r="3"/><path d="m16 16-1.9-1.9"/>',
    "layout-grid": '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/><rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
    "panel-right": '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M15 3v18"/>',
    "rotate-ccw": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
    "git-merge": '<circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M6 21V9a9 9 0 0 0 9 9"/>',
    "list-checks": '<path d="m3 17 2 2 4-4"/><path d="m3 7 2 2 4-4"/><path d="M13 6h8"/><path d="M13 12h8"/><path d="M13 18h8"/>',
    "monitor": '<rect width="20" height="14" x="2" y="3" rx="2"/><line x1="8" x2="16" y1="21" y2="21"/><line x1="12" x2="12" y1="17" y2="21"/>',
    "waves": '<path d="M2 6c.6.5 1.2 1 2.5 1C7 7 7 5 9.5 5c2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/><path d="M2 12c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/><path d="M2 18c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/>',
    "ban": '<circle cx="12" cy="12" r="10"/><path d="m4.9 4.9 14.2 14.2"/>',   # W1: an excluded lock's eye
    "focus": '<circle cx="12" cy="12" r="3"/><path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/>',
    "type": '<polyline points="4 7 4 4 20 4 20 7"/><line x1="9" x2="15" y1="20" y2="20"/><line x1="12" x2="12" y1="4" y2="20"/>',
    "badge-check": '<path d="M3.85 8.62a4 4 0 0 1 4.78-4.77 4 4 0 0 1 6.74 0 4 4 0 0 1 4.78 4.78 4 4 0 0 1 0 6.74 4 4 0 0 1-4.77 4.78 4 4 0 0 1-6.75 0 4 4 0 0 1-4.78-4.77 4 4 0 0 1 0-6.76Z"/><path d="m9 12 2 2 4-4"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "play": '<polygon points="6 3 20 12 6 21 6 3"/>',
    "contrast": '<circle cx="12" cy="12" r="10"/><path d="M12 18a6 6 0 0 0 0-12v12z"/>',
    "settings": '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0'
                ' 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0'
                ' 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2'
                ' 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2'
                ' 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2'
                ' 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/>'
                '<circle cx="12" cy="12" r="3"/>',
    "move-3d": '<path d="M5 3v16h16"/><path d="m5 19 6-6"/><path d="m2 6 3-3 3 3"/><path d="m18 16 3 3-3 3"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "flip-vertical": '<path d="M21 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v3"/><path d="M21 16v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-3"/>'
                     '<path d="M4 12H2"/><path d="M10 12H8"/><path d="M16 12h-2"/><path d="M22 12h-2"/>',
    "circle-slash": '<circle cx="12" cy="12" r="10"/><line x1="9" x2="15" y1="15" y2="9"/>',
    "package": '<path d="M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0'
               ' 3 8v8a2 2 0 0 0 1 1.73z"/><path d="M12 22V12"/><polyline points="3.29 7 12 12 20.71 7"/>'
               '<path d="m7.5 4.27 9 5.15"/>',
    "triangle-alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
})
LUCIDE.setdefault("chevron-right", '<path d="m9 18 6-6-6-6"/>')
LUCIDE.setdefault("chevron-down", '<path d="m6 9 6 6 6-6"/>')
LUCIDE.setdefault("check", '<path d="M20 6 9 17l-5-5"/>')

# Surfaces: the settings (main work) on the window colour, tree and bars one step up, a clear line between
PANE = "#17171b"
# selected text in a field (note 6): ACCENT at 0.4 over BG_RAISED, made opaque so the pair is measurable; with
# TEXT_PRIMARY as the selected text (Houdini's palette gave dark digits on the blue). palette_pairs.json lists it.
FIELD_SELECTION = "#334677"
SEPARATOR = "#2e2e36"
ROW_LINE = "#1d1d22"
SELECTED = "#273352"      # the accent at 24 % over PANE, opaque: Houdini paints the tree's own background
DIM = "#62626c"           # names of hidden rows: still readable, clearly off
FAINT = "#6b6b73"         # an eye decided by something else (a hidden group, isolate): 3.4:1 on PANE, 3.1:1 on a
                          # hovered row (t74: #63636b was 2.75:1 there), under TEXT_LABEL
WARN = STATUS_COLORS[STATUS_PINNED]
STATUS_TEXT = {"unsure": WARN, "new": STATUS_COLORS[STATUS_NEW]}
STATUS_HELP = {
    "edited": "● has its own settings",
    "unsure": "check match: Detect locks matched it by position or shape only (Confirm all, or right click ›"
              " Confirm match)",
    "new": "new: Detect locks found this piece of the hair mesh for the first time",
}
STATUS_WORD = {"unsure": "check match", "new": "new"}   # the data says "unsure"
SOURCE_LABELS = {"group": "group", "defaults": "All locks", "builtin": "tool default", "mixed": "mixed"}
SHORT_DISPLAY = {"mesh": "Mesh", "guide": "Guides", "hair_preview": "Preview", "hair": "Hair"}

# Group colours offered in the swatch menu (no colour dialog: it would be modal)
SWATCHES: tuple[tuple[float, float, float], ...] = (
    (0.91, 0.45, 0.42), (0.95, 0.66, 0.30), (0.93, 0.83, 0.38), (0.55, 0.80, 0.45), (0.33, 0.78, 0.70),
    (0.38, 0.62, 0.95), (0.62, 0.52, 0.95), (0.88, 0.50, 0.80), (0.70, 0.70, 0.72), (0.55, 0.45, 0.38),
)

COL_NAME, COL_STATUS, COL_EYE = range(3)

# The window's own rules are scoped by a property, not by its objectName: Houdini renames a Python panel's root
# widget "QT_Feel" once it is docked, so `QWidget#GroomingWindow ...` matched nothing in GUI Houdini (t128 probe:
# every label at Houdini's 12 px, role sizes, the window background and the theme fonts never applied; offscreen
# the name stays and they did)
ROOT_PROP = "monofxPanel"
ROOT = f'QWidget[{ROOT_PROP}="grooming"]'
ROLE_ROW = Qt.ItemDataRole.UserRole + 1
ROLE_ICON = Qt.ItemDataRole.UserRole + 2    # the eye icon, painted by _IconDelegate
ROLE_QUIET = Qt.ItemDataRole.UserRole + 3   # True: the default state, drawn only on hover or selection
ROLE_EYE = Qt.ItemDataRole.UserRole + 4     # (icon name, colour) of the eye cell: a FAINT one is lighter on a selected row
FAINT_ON_SELECTED = "#868694"   # FAINT on SELECTED / selected + hover is 2.1-2.4:1; this is 3.2:1 on selected + hover
# A5 look B (t128): Houdini's folder tabs and checkboxes in the MonoFX palette; under Houdini's theme
# `theme_tokens.palette` sets them from its tokens (open tab = button, checkbox = checkedBase / checkedFg)
FTAB_ON = "#3a3a44"
FTAB_ON_FG = "#ededf0"
FTAB_OFF = "#1d1d22"
CHECK_OFF = "#18181d"
CHECK_ON = "#1f2a45"
CHECK_MARK = "#5b8cff"
CHECK_BORDER = "#7c7c88"   # 3:1 on the window (t125's checkbox border)
# v14 live check (t174, 2026-12-11): a stack row's checkbox on every row background, the selection too. Under Houdini's
# theme CHECK_BORDER is its fieldButton (Houdini fills its checkboxes with it): as a 1.5 px outline it read 1.6:1 on
# a row and 1.19:1 on the amber selection. `theme_tokens.palette` sets both from the theme with `ensure`
CHECK_EDGE = "#83838e"    # an unticked box's outline, 3:1 on PANE, hover, STACK_BG, SELECTED, selected + hover
CHECK_FILL = "#a3a3ae"    # a ticked box, the same
# v13 / v14 (the user's pick, 2026-12-10): a 3 px light bar under a picked folder tab or segmented button (Houdini's
# picked button alone is 1.19:1 against a plain one); `theme_tokens.palette` sets it from checkedFg
PICKED_BAR = "#9db4ff"
PUBLISH_ARMED = "#8a5a12"   # v14: Publish while a warning stands (hidden / isolated locks): a dark WARN, white text 5.9:1
NARROW_PX = 760      # below this width (at size 1) the tree sits above the settings
TREE_SHARE = 0.4     # wide: the tree's part of the window at least (docked ~1150 px, the tree had ~350, the user)
MESSAGE_MS = 6000    # the result line fades after this; errors stay twice as long
LONG_STAT = 24       # characters: a longer stat value takes a whole row of its box, a longer word may break
FILTER_WORDS = {      # words the tree's filter knows besides names
    "new": lambda r: "new" in r.get("badges", []),
    "check": lambda r: "unsure" in r.get("badges", []),
    "edited": lambda r: bool(r.get("shape_edited")),          # v0.2b: the lock's SHAPE was edited
    "own": lambda r: "edited" in r.get("badges", []),         # its own settings (the grey dot)
    "drawn": lambda r: bool(r.get("drawn")),
    "hidden": lambda r: not r.get("visible", True) or bool(r.get("hidden_by_group")),
    "excluded": lambda r: bool(r.get("excluded")),
    "flipped": lambda r: bool(r.get("root_flip")),
    "whorl": lambda r: bool(r.get("whorl")),               # tagged in a whorl (right click › Whorl)
    "bones": lambda r: bool(r.get("bones")),                # v0.4 W3: Show of the review strip
}
SLIDER_STEPS = 1000

# ---------------------------------------------------------------------------
# Size: Houdini's UI scale x the panel's own size
# ---------------------------------------------------------------------------
# Font size of the panel on top of Houdini's own scale. Medium (the default) is what was called Small:
# the user found Normal too big; prefs saved under the old names move by value (_UI_SIZE_RENAMED).
# Settings > Other locks while editing: what each choice draws (the t164 sheet, the user's pick 2026-12-09)
OTHERS_TIPS: dict[str, str] = {
    "Ghost": "Each lock's shape, smooth and see-through in its own colour",
    "Outline": "Each lock's outline as a thin wire",
    "Nearby": "Only the outlines of locks within %g cm of the ones you edit" % config.NEARBY_CM,
    "Hidden": "Draw only the locks you edit",
    "As displayed": "Keep their own display (hair, mesh or guide), dimmed at the X-ray level",
}
# File > Measure locks by (t165, the user 2026-12-09: "để 2 cách, mặc định đọc theo loop"): what each method reads
MEASURE_TIPS: dict[str, str] = {
    config.MEASURE_LOOP: "Read each card by its own edge loops across it, its tip at the card's point (a card that is "
                         "not a clean quad strip is measured by samples, and Properties say why)",
    config.MEASURE_SAMPLE: "Read each card from points spread over its faces (the method before; for any mesh)",
}
UI_SIZES: dict[str, float] = {"Small": 0.8, "Medium": 0.9, "Large": 1.0, "Larger": 1.15, "Largest": 1.3,
                              "Huge": 1.5}
DEFAULT_UI_SIZE = "Medium"
_UI_SIZE_RENAMED = {"Small": "Medium", "Normal": "Large", "Large": "Larger", "Larger": "Largest",
                    "Largest": "Huge"}
PREF_SHELLS, PREF_SHELF = "show_shells", "show_effect_shelf"   # Display menu; both off until picked (the user)
PREF_UI_SIZE = "font_size"   # the old "ui_size" held the old names
PREFS_PATH = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "MonoFXSuite",
                          "grooming_prefs.json")

# Type roles, px at size 1. Bigger than Auto Material's (an artist sits in this panel for hours):
#   title  22/600 primary   the selection's name
#   name   16/600 primary   group rows, values set here, the node
#   body   16/400 primary   lock rows, setting names, buttons
#   meta   15/400 label     subtitle, the result line
#   small  14/400 label     units, where an inherited value comes from, measured labels
#   caps   13/600 label     section headers (+1px spacing)
TYPE: dict[str, tuple[int, int, str]] = {
    "title": (22, 600, TEXT_PRIMARY),
    "name": (16, 600, TEXT_PRIMARY),
    "body": (16, 400, TEXT_PRIMARY),
    "meta": (15, 400, TEXT_LABEL),
    "small": (14, 400, TEXT_LABEL),
    "caps": (13, 600, TEXT_LABEL),
}


def load_prefs() -> dict:
    try:
        with open(PREFS_PATH, encoding="utf-8") as f:
            prefs = json.load(f)
        return prefs if isinstance(prefs, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(prefs: dict) -> None:
    try:
        os.makedirs(os.path.dirname(PREFS_PATH), exist_ok=True)
        with open(PREFS_PATH, "w", encoding="utf-8") as f:
            json.dump(prefs, f, indent=1)
    except OSError:
        pass  # a read-only profile: the size just is not remembered


def _theme_modules() -> list:
    """The panel's modules whose colour names `theme_tokens.apply` rebinds (they paint with module globals)."""
    return [sys.modules[__name__], K, L, SP, E, ST, MB, MN]


def _retype() -> None:
    """The type roles' colours from the colour names as they are now (after a theme change)."""
    for role, (size, weight, _c) in list(TYPE.items()):
        TYPE[role] = (size, weight, TEXT_PRIMARY if role in ("title", "name", "body") else TEXT_LABEL)


def apply_theme() -> bool:
    """Houdini's theme onto the panel's colour names (`theme_tokens`): True when anything changed. Outside
    Houdini, or without its pluto_* properties, the MonoFX palette (restored if a theme was applied before)."""
    roles = TT.read_pluto()
    changed = TT.apply(_theme_modules(), TT.derive(roles) if roles else None)
    _retype()
    return changed


def houdini_scale() -> float:
    """Houdini's UI scale (Edit › Preferences › General › Scale), 1 outside Houdini. Fonts are set in
    pixels (Houdini would scale point sizes itself and overflow painted text), so the panel scales them."""
    try:
        import hou
        return max(0.5, min(3.0, hou.ui.scaledSize(1000) / 1000.0))
    except Exception:
        return 1.0


class Sz:
    """Every size of the panel: px at size 1 times Houdini's scale and the panel's UI size."""

    def __init__(self, scale: float = 1.0) -> None:
        self.scale = scale

    def px(self, n: float) -> int:
        return max(1, int(round(n * self.scale)))

    def font(self, role: str) -> QFont:
        size, weight, _color = TYPE[role]
        font = QFont(TT.fonts(TT.current())[0])
        font.setPixelSize(self.px(size))
        font.setWeight(QFont.Weight.DemiBold if weight >= 600 else QFont.Weight.Normal)
        return font

    def text(self, role: str, color: str | None = None) -> str:
        size, weight, default = TYPE[role]
        spacing = " letter-spacing: 1px;" if role == "caps" else ""
        return (f"color: {color or default}; font-size: {self.px(size)}px; font-weight: {weight};{spacing}"
                f" background: transparent;")


def _image(name: str, size: int, color: str) -> str:
    """A Lucide icon as a PNG file (Qt style sheets take images by path), written once per size and colour."""
    import tempfile

    folder = os.path.join(tempfile.gettempdir(), "monofx_grooming_ui")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{name}_{size}_{color.strip('#')}.png").replace("\\", "/")
    if not os.path.isfile(path):
        _lucide_pixmap(name, size, color, 2.0).save(path)
    return path


def _sheet(z: Sz) -> str:
    """The one style sheet of the window: changing the UI size sets it again."""
    p = z.px
    t = {role: z.text(role) for role in TYPE}
    chevron = _image("chevron-down", p(14), TEXT_LABEL)
    check = _image("check", p(14), TEXT_PRIMARY)
    mark = _image("check", p(12), CHECK_MARK)
    mono = TT.fonts(TT.current())[1]
    b = K._border_px(z.scale)   # a rounded control's border (the Loader's rule); dividers stay 1 px
    return f"""
    {ROOT} {{ background: {BG_APP}; color: {TEXT_PRIMARY}; }}
    {ROOT} QWidget {{ font-size: {p(16)}px; }}
    QWidget#TopBar, QWidget#ViewBar, QWidget#TreePane, QWidget#ActionBar {{ background: {PANE}; }}
    QWidget#PropsPane {{ background: {BG_APP}; }}
    QWidget#PaintStrip {{ background: #151a28; border-bottom: 1px solid {SEPARATOR}; }}
    QFrame[line="true"] {{ background: {SEPARATOR}; border: none; }}
    QLabel {{ color: {TEXT_PRIMARY}; background: transparent; }}
    {ROOT} QLabel[role="title"] {{ {t["title"]} }}
    {ROOT} QLabel[role="name"] {{ {t["name"]} }}
    {ROOT} QLabel[role="body"] {{ {t["body"]} }}
    {ROOT} QLabel[role="meta"] {{ {t["meta"]} }}
    {ROOT} QLabel[role="small"] {{ {t["small"]} }}
    {ROOT} QLabel[role="caps"] {{ {t["caps"]} }}
    QToolTip {{ background: {BG_RAISED}; color: {TEXT_PRIMARY}; border: 1px solid {LINE}; padding: {p(6)}px;
                font-size: {p(14)}px; }}
    {ROOT} QLabel[role="small"][value="true"] {{ color: {TEXT_PRIMARY}; }}
    QSplitter::handle {{ background: {SEPARATOR}; }}
    QSplitter::handle:hover {{ background: {TEXT_META}; }}

    QPushButton, QToolButton {{
        background: {K.BUTTON}; color: {TEXT_PRIMARY}; border: {b}px solid #393942; border-radius: {p(7)}px;
        padding: {p(6)}px {p(12)}px; font-size: {p(16)}px;
    }}
    QPushButton:hover, QToolButton:hover {{ background: {K.BUTTON_HOVER}; border-color: #4a4a55; }}
    QPushButton:pressed, QToolButton:pressed {{ background: {K.BUTTON_PRESSED}; }}
    QPushButton:disabled, QToolButton:disabled {{ background: {K.BUTTON_DISABLED}; color: {TEXT_META}; border-color: {LINE}; }}
    QToolButton::menu-indicator {{ image: none; width: 0; }}
    QToolButton[flat="true"] {{ background: transparent; border: none; padding: {p(4)}px; border-radius: {p(6)}px; }}
    QToolButton[flat="true"]:hover {{ background: {K.FLAT_HOVER}; }}
    QToolButton[flat="true"]:pressed {{ background: {K.FLAT_PRESSED}; }}
    QToolButton[flat="true"]:checked {{ background: {K.CHECKED}; }}
    QToolButton[flat="true"]:checked:hover {{ background: {K.CHECKED_HOVER}; }}
    QToolButton[flat="true"]:checked:pressed {{ background: {K.CHECKED_PRESSED}; }}
    QToolButton[iconflat="true"] {{ padding: 0px; }}
    QWidget#NodeRow {{ background: {PANE}; }}
    QToolButton#NodeChip {{ background: transparent; border: none; border-radius: {p(6)}px; color: {TEXT_PRIMARY};
                            padding: {p(3)}px {p(24)}px {p(3)}px {p(6)}px; font-size: {p(16)}px; font-weight: 600; }}
    QToolButton#NodeChip:hover {{ background: {K.FLAT_HOVER}; }}
    QToolButton#NodeChip:pressed {{ background: {K.FLAT_PRESSED}; }}
    QToolButton#NodeChip::menu-indicator {{ image: url("{chevron}"); subcontrol-origin: padding;
                                            subcontrol-position: right center; right: {p(6)}px;
                                            width: {p(14)}px; height: {p(14)}px; }}
    QPushButton#Publish {{
        background: {ACCENT_FILL}; color: #ffffff; border: none; font-weight: 600;
        padding: {p(8)}px {p(20)}px;
    }}
    QPushButton#Publish:hover {{ background: #4b78f5; }}
    QPushButton#Publish:pressed {{ background: {K.PRIMARY_PRESSED}; }}
    QPushButton#Publish[armed="true"] {{ background: {PUBLISH_ARMED}; }}
    QToolButton#FootButton[words="true"] {{ padding: {p(3)}px {p(10)}px; }}
    QToolButton#FootButton[words="false"] {{ padding: 0px; background: transparent; border: none; }}
    QToolButton#FootButton[words="false"]:hover {{ background: {K.FLAT_HOVER}; }}
    QToolButton#FootButton[words="false"][warn="true"] {{ border: {b}px solid {WARN}; }}
    QPushButton[warn="true"], QToolButton[warn="true"] {{ border-color: {WARN}; color: {WARN}; }}
    QToolButton[toggle="true"] {{ padding: {p(5)}px {p(10)}px; font-size: {p(15)}px; }}
    QToolButton[toggle="true"]:checked {{ background: {K.CHECKED}; border-color: {ACCENT_LINE}; color: {TEXT_PRIMARY}; }}
    QToolButton[toggle="true"]:checked:hover {{ background: {K.CHECKED_HOVER}; border-color: {ACCENT}; }}
    QToolButton[toggle="true"]:checked:pressed {{ background: {K.CHECKED_PRESSED}; }}
    QToolButton[seg="left"] {{ border-top-right-radius: 0px; border-bottom-right-radius: 0px; border-right-width: 1px; }}
    QToolButton[seg="mid"] {{ border-radius: 0px; border-left-width: 0px; border-right-width: 1px; }}
    QToolButton[seg="right"] {{ border-top-left-radius: 0px; border-bottom-left-radius: 0px; border-left-width: 0px; }}
    QPushButton#Section {{ background: transparent; border: none; border-bottom: 1px solid {LINE}; border-radius: 0px;
                           color: {TEXT_LABEL}; text-align: left; padding: {p(3)}px 0px; font-size: {p(13)}px;
                           font-weight: 600; letter-spacing: 1px; }}
    QPushButton#Section:hover {{ color: {TEXT_PRIMARY}; background: transparent; }}

    QLineEdit {{
        padding: {p(4)}px {p(7)}px; border: {b}px solid #2e2e36; border-radius: {p(6)}px; background: {BG_RAISED};
        color: {TEXT_PRIMARY}; font-size: {p(16)}px; selection-background-color: {FIELD_SELECTION};
        selection-color: {TEXT_PRIMARY};
    }}
    QLineEdit:focus {{ border: {b}px solid {ACCENT}; }}
    QLineEdit[inherited="true"] {{ color: {TEXT_LABEL}; }}
    QLineEdit[inherited="false"] {{ font-weight: 600; }}
    QComboBox[inherited="true"] {{ color: {TEXT_LABEL}; }}
    QComboBox[inherited="false"] {{ font-weight: 600; }}

    QComboBox {{
        padding: {p(5)}px {p(28)}px {p(5)}px {p(10)}px; border: {b}px solid #34343c; border-radius: {p(7)}px;
        background: transparent; color: {TEXT_PRIMARY}; font-size: {p(16)}px;
    }}
    QComboBox:hover {{ background: {BG_HOVER}; border-color: #44444e; }}
    QComboBox::drop-down {{ border: none; width: {p(24)}px; subcontrol-position: center right; }}
    QComboBox::down-arrow {{ image: url("{chevron}"); width: {p(14)}px; height: {p(14)}px; }}
    QComboBox QAbstractItemView {{
        background: {BG_RAISED}; color: {TEXT_PRIMARY}; border: 1px solid {LINE}; outline: none;
        selection-background-color: {_rgba(ACCENT, 0.22)}; padding: {p(4)}px; font-size: {p(16)}px;
    }}

    QMenuBar#MenuBar {{ background: transparent; color: {TEXT_PRIMARY}; font-size: {p(15)}px; border: none; }}
    QMenuBar#MenuBar::item {{ background: transparent; color: {TEXT_PRIMARY}; padding: {p(4)}px {p(8)}px;
                              border-radius: {p(5)}px; }}
    QMenuBar#MenuBar::item:selected {{ background: {BG_HOVER}; }}
    QMenuBar#MenuBar::item:pressed {{ background: {_rgba(ACCENT, 0.22)}; }}
    QMenu {{ background: {BG_RAISED}; color: {TEXT_PRIMARY}; border: 1px solid #34343c; padding: {p(4)}px; }}
    QMenu::item {{ padding: {p(7)}px {p(18)}px {p(7)}px {p(30)}px; font-size: {p(16)}px; }}
    QMenu::item:selected {{ background: {_rgba(ACCENT, 0.22)}; }}
    QMenu::item:disabled {{ color: {TEXT_META}; }}
    QMenu::icon {{ padding-left: {p(8)}px; }}
    QMenu::indicator {{ width: {p(14)}px; height: {p(14)}px; left: {p(9)}px; }}
    QMenu::indicator:checked {{ image: url("{check}"); }}
    QMenu::indicator:unchecked {{ image: none; }}
    QMenu::separator {{ height: 1px; background: {LINE}; margin: {p(4)}px {p(8)}px; }}

    QSlider {{ min-height: {max(24, p(27))}px; }}
    QSlider::groove:horizontal {{ height: {p(4)}px; background: #2c2c34; border-radius: {p(2)}px; }}
    QSlider::sub-page:horizontal {{ background: #6e6e7a; border-radius: {p(2)}px; }}
    QSlider::handle:horizontal {{ background: {TEXT_PRIMARY}; width: {p(14)}px; height: {p(14)}px;
                                  margin: -{p(5)}px 0; border-radius: {p(6)}px; }}
    QSlider::handle:horizontal:hover {{ background: #ffffff; }}
    QSlider[mixed="true"]::handle:horizontal {{ background: transparent; border: none; }}
    QSlider[mixed="true"]::sub-page:horizontal {{ background: #2c2c34; }}

    QWidget[setting="true"] {{ border-bottom: 1px solid {ROW_LINE}; }}
    QWidget[setting="true"]:hover {{ background: #15151a; }}
    QWidget[setting="true"][noted="true"] {{ border-bottom: none; }}
    QWidget#MotionNote, QWidget#SideNote {{ border-bottom: 1px solid {ROW_LINE}; }}
    QWidget#Measured {{ background: {PANE}; border: {b}px solid {LINE}; border-radius: {p(8)}px; }}
    QWidget#Banner {{ background: {BG_RAISED}; border: {b}px solid #34343c; border-radius: {p(7)}px; }}

    {ROOT} QTreeWidget {{ background: {PANE}; border: none; outline: none; color: {TEXT_PRIMARY};
                   font-size: {p(16)}px; }}
    {ROOT} QTreeWidget {{ alternate-background-color: {PANE}; }}

    QScrollArea {{ background: {BG_APP}; border: none; }}
    QScrollBar:vertical, QScrollBar:horizontal {{ background: transparent; border: none; margin: 2px; }}
    QScrollBar:vertical {{ width: {p(8)}px; }}
    QScrollBar:horizontal {{ height: {p(8)}px; }}
    QScrollBar::handle {{ background: {LINE}; border-radius: {p(2)}px; min-height: 24px; min-width: 24px; }}
    QScrollBar::handle:hover {{ background: {TEXT_META}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

    {ROOT} QLabel[parmlabel="true"] {{ color: {TEXT_LABEL}; font-weight: 400; }}
    {ROOT} QLabel[parmlabel="true"][own="true"] {{ color: {TEXT_PRIMARY}; font-weight: 600; }}
    QLineEdit[value="true"] {{ font-family: "{mono}"; font-size: {p(15)}px; }}
    QWidget#FolderTabs {{ border-bottom: {p(2)}px solid {FTAB_ON}; background: transparent; }}
    QToolButton#FolderTab {{ background: {FTAB_OFF}; color: {TEXT_PRIMARY}; border: none; border-radius: 0px;
                            border-top-left-radius: {p(3)}px; border-top-right-radius: {p(3)}px;
                            padding: {p(4)}px {p(9)}px; font-size: {p(14)}px; }}
    QToolButton#FolderTab:hover {{ background: {BG_HOVER}; }}
    QToolButton#FolderTab:checked {{ background: {FTAB_ON}; color: {FTAB_ON_FG}; font-weight: 600;
                                    border-bottom: {p(3)}px solid {PICKED_BAR}; }}
    {ROOT} QLabel#SetMark {{ background: transparent; border: none; }}
    {ROOT} QLabel#SetMark[mark="own"] {{ background: {ACCENT}; }}
    {ROOT} QLabel#SetMark[mark="group"] {{ border: {max(2, b)}px solid {ACCENT}; }}
    {ROOT} QLabel#SetMark[mark="some"] {{ border: none; border-left: {max(2, p(3))}px dotted {ACCENT}; }}
    {ROOT} QToolButton#SetReset {{ background: transparent; border: none; color: {TEXT_LABEL};
                                   padding: 0px {p(4)}px; font-size: {p(13)}px; }}
    {ROOT} QToolButton#SetReset:hover {{ color: {TEXT_PRIMARY}; background: {BG_HOVER}; }}
    {ROOT} QToolButton#MoreFold {{ background: transparent; border: none; color: {TEXT_PRIMARY};
                                   font-size: {p(14)}px; font-weight: 600; padding: {p(2)}px {p(4)}px; }}
    {ROOT} QToolButton#MoreFold:hover {{ background: {BG_HOVER}; }}
    QCheckBox {{ color: {TEXT_PRIMARY}; spacing: {p(7)}px; font-size: {p(15)}px; background: transparent;
                min-height: {max(24, p(28))}px; }}
    QCheckBox::indicator {{ width: {p(14)}px; height: {p(14)}px; border: {b}px solid {CHECK_BORDER};
                           border-radius: {p(3)}px; background: {CHECK_OFF}; }}
    QCheckBox::indicator:checked {{ background: {CHECK_ON}; border-color: {CHECK_ON}; image: url("{mark}"); }}
    QCheckBox::indicator:hover {{ border-color: {TEXT_PRIMARY}; }}
""" + _theme_sheet(z)


def _theme_sheet(z: Sz) -> str:
    """Under Houdini's theme (A5 look B, t128): the controls the MonoFX sheet draws in fixed greys take Houdini's
    tokens: buttons, fields, menus' fields, sliders (a thin line in primary, a round knob), Publish, menus, the
    fonts (Source Sans Pro, values in Source Code Pro). Outside Houdini nothing: the MonoFX look stays as it was."""
    t = TT.current()
    if not t:
        return ""
    p = z.px
    b = K._border_px(z.scale)
    body, _mono = TT.fonts(t)
    chevron = _image("chevron-down", p(14), t["chev"])
    return f"""
    {ROOT}, {ROOT} QWidget {{ font-family: "{body}"; }}
    QPushButton, QToolButton {{ background: {t["button"]}; color: {t["buttonFg"]}; border: {b}px solid {t["button"]};
                               border-radius: {p(3)}px; }}
    QPushButton:hover, QToolButton:hover {{ background: {t["buttonHigh"]}; border-color: {t["buttonHigh"]}; }}
    QPushButton:pressed, QToolButton:pressed {{ background: {t["pressed"]}; }}
    QPushButton:disabled, QToolButton:disabled {{ background: {TT.mix(t["button"], t["bg"], 0.6)}; color: {t["dim"]};
                                                 border-color: {TT.mix(t["button"], t["bg"], 0.6)}; }}
    QToolButton[flat="true"] {{ background: transparent; border: none; }}
    QToolButton[flat="true"]:hover {{ background: {t["hover"]}; }}
    QToolButton[flat="true"]:checked {{ background: {t["checkedSurface"]}; }}
    QToolButton[toggle="true"]:checked {{ background: {t["checkedSurface"]}; color: {t["checkedSurfaceFg"]};
                                         border-color: {t["checkedSurface"]}; }}
    QPushButton#Publish {{ background: {t["primarySurface"]}; color: {t["primarySurfaceFg"]}; border: none; }}
    QPushButton#Publish:hover {{ background: {TT.mix(t["primarySurface"], t["fg"], 0.12)}; }}
    QLineEdit {{ background: {t["field"]}; color: {t["fieldFg"]}; border: {b}px solid {t["field"]};
                border-radius: {p(3)}px; selection-background-color: {t["highlight"]};
                selection-color: {t["highlightFg"]}; }}
    QLineEdit:focus {{ border: {b}px solid {t["primary"]}; }}
    QLineEdit[inherited="true"] {{ color: {t["fieldFg"]}; }}
    QComboBox {{ background: {t["field"]}; color: {t["fieldFg"]}; border: {b}px solid {t["field"]};
                border-radius: {p(3)}px; }}
    QComboBox:hover {{ background: {TT.mix(t["field"], t["fg"], 0.06)}; border-color: {t["field"]}; }}
    QComboBox::down-arrow {{ image: url("{chevron}"); }}
    QComboBox QAbstractItemView {{ background: {t["surfaceHighest"]}; color: {t["fg"]};
                                  selection-background-color: {t["highlight"]}; selection-color: {t["highlightFg"]}; }}
    QMenuBar#MenuBar::item:selected {{ background: {t["hover"]}; }}
    QMenuBar#MenuBar::item:pressed {{ background: {t["highlight"]}; color: {t["highlightFg"]}; }}
    QMenu {{ background: {t["surfaceHighest"]}; color: {t["fg"]}; border: 1px solid {t["divider"]}; }}
    QMenu::item:selected {{ background: {t["highlight"]}; color: {t["highlightFg"]}; }}
    QMenu::item:disabled {{ color: {t["dim"]}; }}
    QToolTip {{ background: {t["tooltip"]}; color: {t["tooltipFg"]}; border: 1px solid {t["divider"]}; }}
    QSlider::groove:horizontal {{ height: {max(1, p(2))}px; background: {t["field"]}; }}
    QSlider::sub-page:horizontal {{ background: {t["primary"]}; }}
    QSlider::handle:horizontal {{ background: {t["primary"]}; width: {p(12)}px; height: {p(12)}px;
                                  margin: -{p(5)}px 0; border-radius: {p(6)}px; }}
    QSlider::handle:horizontal:hover {{ background: {TT.mix(t["primary"], t["fg"], 0.3)}; }}
    QSlider[mixed="true"]::handle:horizontal {{ background: transparent; border: none; }}
    QSlider[mixed="true"]::sub-page:horizontal {{ background: {t["field"]}; }}
    QWidget[setting="true"] {{ border-bottom: none; }}
    QWidget[setting="true"]:hover {{ background: {t["hover"]}; }}
    QWidget#Measured {{ background: {t["surface"]}; border: {b}px solid {t["divider"]}; border-radius: {p(3)}px; }}
    QWidget#Banner {{ background: {t["surfaceHigh"]}; border: {b}px solid {t["divider"]}; border-radius: {p(3)}px; }}
"""


def _mark_width(z, mark: str) -> int:
    """v14 (lead's review): the hollow mark is wider than the solid one, so its 2 px outline leaves a hole you see."""
    return max(7, z.px(8)) if mark == "group" else max(3, z.px(4))


def _label(text: str, role: str, color: str | None = None) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", role)
    if color:
        label.setStyleSheet(f"color: {color};")
    return label


def _breakable(text: str) -> str:
    """`text` with zero-width spaces in any word longer than LONG_STAT (a lock or group renamed without spaces), after
    its _ . - and else every LONG_STAT characters: a wrapped label then stays in its column instead of widening it.
    What is read is the same."""
    def word(match: "re.Match[str]") -> str:
        return "\u200b".join(part[i:i + LONG_STAT] for part in re.split(r"(?<=[_.\-])", match.group(0))
                             for i in range(0, len(part), LONG_STAT))
    return re.sub(rf"\S{{{LONG_STAT + 1},}}", word, text)


class _ResultLabel(QLabel):
    """The action bar's result line: it says when its width changed, so the text is fitted to the width it really has
    (the buttons beside it come and go without a resize of the panel)."""

    on_width = None

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.on_width is not None and event.size().width() != event.oldSize().width():
            self.on_width()


class _FitLabel(QLabel):
    """One line that never shows cut words (t75: the tree head read "61 locks, 3 group"): the first of its forms
    that fits ("61 locks, 3 groups", then "61 locks"), else the last one elided with "…"; a shorter form carries the
    full text in its tooltip. It asks for the full text (plus SLACK px: Houdini's metrics ran one px wide) and can
    shrink to an ellipsis, so the tools beside it never squeeze it into a cut."""

    SLACK = 2

    def __init__(self, role: str) -> None:
        super().__init__()
        self.setProperty("role", role)
        self._forms = [""]

    def set_forms(self, *forms: str) -> None:
        self._forms = [f for f in forms if f] or [""]
        self.updateGeometry()
        self._fit()

    def full_text(self) -> str:
        return self._forms[0]

    def sizeHint(self) -> QSize:  # noqa: N802
        m = self.contentsMargins()
        return QSize(self.fontMetrics().horizontalAdvance(self._forms[0]) + self.SLACK + m.left() + m.right(),
                     super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.fontMetrics().horizontalAdvance("…") * 3, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit()

    def _fit(self) -> None:
        metrics = self.fontMetrics()
        room = self.contentsRect().width() - self.SLACK
        shown = next((f for f in self._forms if metrics.horizontalAdvance(f) <= room), None)
        if shown is None:
            shown = metrics.elidedText(self._forms[-1], Qt.TextElideMode.ElideRight, max(room, 0))
        if shown != self.text():
            QLabel.setText(self, shown)
        tip = self._forms[0] if shown != self._forms[0] else ""
        if tip != self.toolTip():
            self.setToolTip(tip)


class _TreeHead(QWidget):
    """The tree's head: LOCKS, the count, the tree tools on one row while the whole count fits beside them, else
    the tools on a row of their own under it (t75 recheck: a window opened at 700-800 px gave the count 39 px and
    it read "6…"). Decided by its width alone, so a window opened at a width and one resized to it look the same;
    the count then has the row and reads "61 locks, 3 groups" or "61 locks", never elided."""

    def __init__(self, caps: QLabel, count: "_FitLabel") -> None:
        super().__init__()
        self._caps, self._count = caps, count
        self._wrapped = False
        col = QVBoxLayout(self)
        col.setContentsMargins(6, 0, 0, 0)
        col.setSpacing(4)
        self._row1 = QHBoxLayout()
        self._row1.setContentsMargins(0, 0, 0, 0)
        self._row1.addWidget(caps)
        self._row1.addWidget(count)
        self.tools = QWidget()
        self.tools_row = QHBoxLayout(self.tools)
        self.tools_row.setContentsMargins(0, 0, 0, 0)
        self._row1.addWidget(self.tools, 1)     # "adds to hair_bang, Guide", at its right end
        col.addLayout(self._row1)
        self._row2 = QWidget()
        row2 = QHBoxLayout(self._row2)
        row2.setContentsMargins(0, 0, 0, 0)
        self._row2.setVisible(False)
        col.addWidget(self._row2)

    def one_row(self) -> int:
        """The width that holds LOCKS, the whole count and the tools on one row."""
        gap = self._row1.spacing()
        m = self.contentsMargins()
        return (m.left() + m.right() + self._caps.sizeHint().width() + self._count.sizeHint().width()
                + self.tools.sizeHint().width() + 2 * gap)   # caps, count, the tools

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.one_row(), super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        m = self.contentsMargins()
        short = self._caps.sizeHint().width() + self._row1.spacing() + self._count.minimumSizeHint().width()
        return QSize(m.left() + m.right() + max(short, self.tools.sizeHint().width()),
                     super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.fit()

    def fit(self) -> None:
        wrap = self.width() < self.one_row()
        if wrap == self._wrapped:
            return
        self._wrapped = wrap
        if wrap:
            self._row1.removeWidget(self.tools)
            self._row2.layout().addWidget(self.tools, 1)
        else:
            self._row2.layout().removeWidget(self.tools)
            self._row1.addWidget(self.tools, 1)
        self._row2.setVisible(wrap)
        self.tools.show()        # a new parent hides it until Qt's next event: the head's height was read without it


def _line(vertical: bool = False) -> QFrame:
    line = QFrame()
    line.setProperty("line", True)
    if vertical:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    return line


def _fixed_icon(name: str, size: int, color: str) -> QIcon:
    """A Lucide icon that keeps its colour on a selected row (Qt would tint the Selected mode)."""
    icon = QIcon()
    for scale in (1.0, 2.0):
        pm = _lucide_pixmap(name, size, color, scale)
        icon.addPixmap(pm, QIcon.Mode.Normal)
        icon.addPixmap(pm, QIcon.Mode.Selected)
    return icon


def _eye_icon(drawn: bool, size: int, color: str) -> QIcon:
    """The eye cell (the Loader's toggles): drawn = the eye filled, its pupil cut out; not drawn = the outline with
    its slash. Its tone says who decided (TEXT_LABEL: the row's own eye; FAINT: a group, a density layer or
    isolate), one look per state: the accent eye of isolate went (the banner and the Isolate toggle say it)."""
    icon = QIcon()
    for ratio in (1.0, 1.5, 2.0, 3.0):
        pm = K.eye_pixmap(drawn, size, color, ratio)
        icon.addPixmap(pm, QIcon.Mode.Normal)
        icon.addPixmap(pm, QIcon.Mode.Selected)
    return icon


def _check_icon(on: bool, size: int, faint: bool = False, ring: bool = False, selected: bool = False) -> QIcon:
    """v14: a stack row's on / off (a density layer, an effect, a mask) is a checkbox, not an eye: the eye is for
    what the viewport draws. Checked: a light box with a dark tick; faint: on, but its layer / effect is off."""
    icon = QIcon()
    for ratio in (1.0, 1.5, 2.0, 3.0):
        px = max(1, round(size * ratio))
        pm = QPixmap(px, px)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = max(1.0, 1.5 * ratio)
        box = QRectF(px * 0.14, px * 0.14, px * 0.72, px * 0.72) if not ring else \
            QRectF(px * 0.2, px * 0.2, px * 0.6, px * 0.6)
        if on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor((FAINT_ON_SELECTED if selected else FAINT) if faint else CHECK_FILL))
            p.drawRoundedRect(box, px * 0.12, px * 0.12)
            pen = QPen(QColor(PANE), max(1.0, 1.8 * ratio))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath(QPointF(px * 0.30, px * 0.50))
            path.lineTo(px * 0.44, px * 0.64)
            path.lineTo(px * 0.70, px * 0.36)
            p.drawPath(path)
            if ring:   # states v02 (2): the soloed effect's box
                p.setPen(QPen(QColor(ACCENT), max(1.0, 1.5 * ratio)))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(px * 0.03, px * 0.03, px * 0.94, px * 0.94), px * 0.2, px * 0.2)
        else:
            p.setPen(QPen(QColor(CHECK_EDGE), w))
            p.setBrush(QColor(CHECK_OFF))   # Houdini's own box fill, the edge 3:1 on every row background
            p.drawRoundedRect(box.adjusted(w / 2, w / 2, -w / 2, -w / 2), px * 0.12, px * 0.12)
        p.end()
        pm.setDevicePixelRatio(ratio)
        icon.addPixmap(pm, QIcon.Mode.Normal)
        icon.addPixmap(pm, QIcon.Mode.Selected)
    return icon


def _swatch(color: tuple[float, float, float] | None, size: int, alpha: float = 1.0) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    if color is not None:
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        c = QColor.fromRgbF(*color)
        c.setAlphaF(alpha)
        p.setBrush(c)
        p.drawRoundedRect(QRect(3, 3, size * 2 - 6, size * 2 - 6), size * 0.45, size * 0.45)
        p.end()
    pm.setDevicePixelRatio(2.0)
    icon = QIcon(pm)
    icon.addPixmap(pm, QIcon.Mode.Selected)
    return icon


_hda_icon_cache: dict[int, QPixmap] = {}
_active_cache: dict[tuple, QPixmap] = {}
LUCIDE.setdefault("power", '<path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.77.04"/>')
LUCIDE.setdefault("power-off", '<path d="M18.36 6.64A9 9 0 0 1 20.77 15"/><path d="M6.16 6.16a9 9 0 1 0 12.68'
                               ' 12.68"/><path d="M12 2v4"/><path d="m2 2 20 20"/>')
EXCLUDED_WORD = "excluded"   # v12: the status word of a lock left out of the hair; a click on it includes it again
EMPTY_TIP = ("0 strands: its root area holds no skin it may grow on (another lock's root area takes it, or the skin is"
             " thin under a floating mesh)")
LUCIDE.setdefault("circle-alert", '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/>'
                  '<line x1="12" x2="12.01" y1="16" y2="16"/>')   # states v03 (5): the node error
TIGHT_PX = 320    # A5 look B: under this layout width (x scale) the tree's counts and words go to the tooltip
TIGHT_INDENT = 8  # ... and each level indents this much


def _active_icon(size: int, on: bool) -> QPixmap:
    """Grows hair or not (A5 look B): Houdini's Scene Graph activation icon (SCENEGRAPH_active_on, and
    active_overridden_off for a lock left out of the hair), Lucide's power icon outside Houdini."""
    key = (size, on, TEXT_LABEL, DIM)
    if key not in _active_cache:
        pm = None
        try:
            import hou
            name = "SCENEGRAPH_active_on" if on else "SCENEGRAPH_active_overridden_off"
            pm = hou.qt.Icon(name, size * 2, size * 2).pixmap(size * 2, size * 2)
            pm.setDevicePixelRatio(2.0)
            if pm.isNull():
                pm = None
        except Exception:
            pm = None
        _active_cache[key] = pm or _lucide_pixmap("power" if on else "power-off", size, TEXT_LABEL if on else DIM)
    return _active_cache[key]


def _hda_icon(size: int) -> QPixmap:
    """The MONO Grooming node's own icon in Houdini (hair generate when the HDA has none); Lucide outside."""
    if size not in _hda_icon_cache:
        pm = None
        try:
            import hou
            node_type = hou.nodeType(hou.sopNodeTypeCategory(), config.HDA_TYPE)
            name = node_type.icon() if node_type is not None else "SOP_hairgen"
            pm = hou.qt.Icon(name, size * 2, size * 2).pixmap(size * 2, size * 2)
            pm.setDevicePixelRatio(2.0)
            if pm.isNull():
                pm = None
        except Exception:
            pm = None
        _hda_icon_cache[size] = pm or _lucide_pixmap("layers", size, TEXT_LABEL)
    return _hda_icon_cache[size]


def refuse_typed(widget: QWidget, typed: str, label: str, kept: str) -> None:
    """A field's text is not a number: the panel's message line says so (never a dialog)."""
    w = widget
    while w is not None and not hasattr(w, "set_message"):
        w = w.parentWidget()
    if w is not None:
        w.set_message(numfield.refusal(typed, label, kept), error=True)


def commit_noted(widget: QWidget, note: str, commit: Callable[[], None]) -> None:
    """Run `commit` and let the message line say `note` (a value clamped to its hard range) along with what the
    commit says, or alone when it says nothing."""
    w = widget
    while w is not None and not hasattr(w, "hold_note"):
        w = getattr(w, "parentWidget", lambda: None)()
    if not note or w is None:
        commit()
        return
    w.hold_note(note)
    commit()
    w.flush_note()


# ---------------------------------------------------------------------------
# Widgets that never take the wheel: it scrolls the panel instead
# ---------------------------------------------------------------------------
def _left_button_down() -> bool:
    """The left mouse button as the system sees it, not as Qt last heard it: any window that pops up
    takes Qt's mouse grab, and Qt then never tells the slider about the moves or the release."""
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            vk = 0x02 if user32.GetSystemMetrics(23) else 0x01  # SM_SWAPBUTTON: left-handed mouse
            return bool(user32.GetAsyncKeyState(vk) & 0x8000)
        except Exception:
            pass
    return bool(QApplication.mouseButtons() & Qt.MouseButton.LeftButton)


class _Slider(QSlider):
    """A slider that follows the mouse itself while dragged (a timer reads the cursor and the button), so
    a window popping up mid-drag does not end the drag. A press on the groove jumps there and drags."""

    FOLLOW_MS = 15

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # no focus from the wheel either
        self._grab = 0
        self._follow = QTimer(self)
        self._follow.timeout.connect(self._poll)
        self.button_down = _left_button_down  # tests swap these two
        self.cursor_x = lambda: self.mapFromGlobal(QCursor.pos()).x()

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()  # goes up to the scroll area

    def _rects(self):
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        style = self.style()
        groove = style.subControlRect(QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderGroove, self)
        handle = style.subControlRect(QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderHandle, self)
        return groove, handle

    def _move_to(self, x: int) -> None:
        groove, handle = self._rects()
        span = max(groove.width() - handle.width(), 1)
        pos = min(max(x - self._grab - groove.x(), 0), span)
        self.setValue(QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), pos, span))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        x = int(event.position().x())
        handle = self._rects()[1]
        self._grab = x - handle.x() if handle.contains(event.position().toPoint()) else handle.width() // 2
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.setSliderDown(True)
        self._move_to(x)
        self._follow.start(self.FOLLOW_MS)
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.isSliderDown():
            self._move_to(int(event.position().x()))
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self.isSliderDown():
            self._move_to(int(event.position().x()))
            self._finish()
        event.accept()

    def _poll(self) -> None:
        if not self.isSliderDown():
            self._follow.stop()
        elif not self.button_down():
            self._finish()
        else:
            self._move_to(self.cursor_x())

    def _finish(self) -> None:
        self._follow.stop()
        if self.isSliderDown():
            self.setSliderDown(False)  # sliderReleased: the row writes the value once


class _Combo(QComboBox):
    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # shrinks with a narrow panel instead of holding it at its longest item's width
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()


# ---------------------------------------------------------------------------
# Tree
# ---------------------------------------------------------------------------
class _RowDelegate(QStyledItemDelegate):
    """Every cell of the lock tree, painted here (the MonoFX Loader's `_MeshDelegate`, t74): the row's colour (one
    background for every row; hover, selected, selected + hover), the separators (a hairline under each row, a
    vertical one after the eye and before the status: the user's ask, 2026-11-19; a hovered or selected row's fill
    covers them), then the cell: the eye (filled when drawn), the icon and the name cut in the middle, the status.
    A style sheet `::item` rule beat an item's own colour and Houdini 22's style paints rows grey under a
    transparent one, so no `::item` rule is left for either to act on; check colours in the live window."""

    def __init__(self, tree: "_LayerTree") -> None:
        super().__init__(tree)
        self._tree = tree

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        row = index.siblingAtColumn(COL_NAME).data(ROLE_ROW)   # A5: lock rows 36, stack rows 30, masks 24
        return QSize(super().sizeHint(option, index).width(), self._tree.z.px(ST.row_px(row)))

    def updateEditorGeometry(self, editor, option: QStyleOptionViewItem, index) -> None:  # noqa: N802
        """t247: a lock's name is typed where it is painted, beside its cells, not over them."""
        item = self._tree._item_of(index)
        if (self._tree._state(index)[0] or {}).get("kind") != SEL_LOCKS or item is None:
            super().updateEditorGeometry(editor, option, index)
            return
        r = QRect(option.rect)
        r.setLeft(ST.name_left(self._tree, item) - self._tree.z.px(4))
        editor.setGeometry(r)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        tree = self._tree
        r = option.rect
        color = tree.row_color(index)
        painter.save()
        painter.setClipRect(r)   # never over another cell (t71 defect 4)
        painter.fillRect(r, QColor(color))
        col = index.column()
        if color in (PANE, ST.STACK_BG):   # hover / selection cover the separators
            # filled, not drawn: Houdini's painter comes antialiased and a 1 px line then lands on two pixels,
            # half strength each (#1f1f24 measured in the live window instead of LINE)
            line = QColor(LINE)
            painter.fillRect(QRect(r.left(), r.bottom(), r.width(), 1), line)
            if col == COL_EYE:
                painter.fillRect(QRect(r.right(), r.top(), 1, r.height()), line)
            elif col == COL_STATUS:
                painter.fillRect(QRect(r.left(), r.top(), 1, r.height()), line)
        if col == COL_EYE:
            self._eye(painter, r, index)
        elif col == COL_STATUS:
            self._status(painter, r, index)
        else:
            self._name(painter, option, index)
        painter.restore()

    def _eye(self, painter: QPainter, r: QRect, index) -> None:
        icon = index.data(ROLE_ICON)
        if icon is None:
            return
        eye = index.data(ROLE_EYE)
        if eye and eye[1] == FAINT and self._tree.is_selected(index) and eye[0] in ("eye", "eye-off", "lock"):
            name, _c, px = eye   # 3:1 on the selection too
            icon = _eye_icon(name == "eye", px, FAINT_ON_SELECTED) if name != "lock" else                 _fixed_icon("lock", px, FAINT_ON_SELECTED)
        if eye and eye[0] == "check" and eye[1] == FAINT and self._tree.is_selected(index):
            icon = _check_icon(True, eye[2], faint=True, selected=True)   # 3:1 on the selection too
        if index.data(ROLE_QUIET) and not (self._tree.is_hovered(index) or self._tree.is_selected(index)):
            return
        size = self._tree.z.px(16)
        icon.paint(painter, QRect(r.center().x() - size // 2 + 1, r.center().y() - size // 2, size, size))

    def _name(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        z = self._tree.z
        r = option.rect.adjusted(z.px(4), 0, -z.px(6), 0)
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        size = self._tree.iconSize().width()
        row = self._tree._state(index)[0] or {}   # t200 P4: the ROLE_ROW drawRow read
        if row.get("kind") in ST.CELL_ROW_KINDS:   # A5: the row's Skin and Guide cells instead of its icon
            r.setLeft(ST.paint_cells(self._tree, painter, option.rect, index, row))
            icon = None
            if ST.has_plus(self._tree, index, row):
                ST.paint_plus(self._tree, painter, option.rect)
                r.setRight(ST.plus_rect(z, option.rect).left() - z.px(4))
        if isinstance(icon, QIcon) and not icon.isNull():
            icon.paint(painter, QRect(r.left(), r.center().y() - size // 2, size, size))
            r.setLeft(r.left() + size + z.px(7))
        font = index.data(Qt.ItemDataRole.FontRole)
        painter.setFont(font if isinstance(font, QFont) else option.font)
        fg = index.data(Qt.ItemDataRole.ForegroundRole)
        pen = fg.color() if fg is not None and hasattr(fg, "color") else QColor(TEXT_PRIMARY)
        painter.setPen(self._readable(pen, index))
        # t174 (lead 105): a lock / group name keeps its distinctive end ("…back_01"); an effect, a layer: its start
        mode = Qt.TextElideMode.ElideLeft if row.get("kind") in (SEL_LOCKS, SEL_GROUP) else Qt.TextElideMode.ElideRight
        text = painter.fontMetrics().elidedText(str(index.data() or ""), mode, max(0, r.width()))
        painter.drawText(r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        if row.get("after"):     # t231: "replaces All locks", quiet, after an effect's name
            r.setLeft(r.left() + painter.fontMetrics().horizontalAdvance(text) + z.px(8))
            if r.width() >= z.px(48):
                painter.setFont(z.font("small"))
                painter.setPen(self._readable(QColor(TEXT_LABEL), index))
                painter.drawText(r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                                 painter.fontMetrics().elidedText(row["after"], Qt.TextElideMode.ElideRight, r.width()))

    def _readable(self, color: QColor, index) -> QColor:
        """t174 (the user's "Theo Houdini": the selection is the theme's amber in Houdini): on a selected row a dimmed
        name or a status word under 4.5:1 is drawn in TEXT_PRIMARY (a muted name measured 2.6:1 on #755400)."""
        if not self._tree.is_selected(index):
            return color
        from tools.fx.grooming import theme_tokens as TT
        bg = self._tree.row_color(index)
        if TT.ratio(color.name(), bg) < 4.5:
            return QColor(TEXT_PRIMARY)
        return color

    @staticmethod
    def grows(row: dict) -> bool | None:
        """A5 look B: the grows-hair icon's state on a lock / group / All locks row (None: no icon)."""
        if row.get("kind") not in (SEL_LOCKS, SEL_GROUP, SEL_DEFAULTS) or row.get("deleted"):
            return None
        return not row.get("excluded")

    @staticmethod
    def empty(row: dict) -> bool:
        """v14: a lock that grows no strand (measured, not excluded, not waiting on the regions)."""
        return (row.get("kind") == SEL_LOCKS and row.get("strands") == 0 and not row.get("excluded")
                and not row.get("pending") and not row.get("deleted"))

    @staticmethod
    def parts(row: dict, tight: bool = False) -> list[tuple[str, str]]:
        parts: list[tuple[str, str]] = list(row.get("parts", []))   # a layer row: its numbers
        if row.get("kind") == SEL_LOCKS and row.get("excluded"):
            parts.insert(0, ("–", TEXT_LABEL))   # v12: no strands, it grows none
        elif row.get("strands") is not None:       # A5 look B: the strands it grows (the lock count: its tooltip)
            # t169f: greyed while the regions catch up with the last edit (the count is from before it)
            if _RowDelegate.empty(row):
                parts.insert(0, ("empty", WARN))
                parts.insert(1, (SP.WARN_ICON, WARN))
            else:
                parts.insert(0, (f"{row['strands']:,}", FAINT if row.get("pending") else TEXT_LABEL))
        elif row.get("count") is not None:       # All locks / a group: how many locks, so a group reads as one
            n = row["count"]
            parts.insert(0, (f"{n} lock{'s' if n != 1 else ''}", TEXT_LABEL))
        group = row.get("kind") in (SEL_GROUP, SEL_DEFAULTS)
        for badge in ("new", "unsure"):
            if badge in row.get("badges", []):   # a group row: the short word (its tooltip has the sentence)
                parts.append((("check" if group and badge == "unsure" else STATUS_WORD[badge]), STATUS_TEXT[badge]))
        if row.get("display"):
            parts.append((SHORT_DISPLAY.get(row["display"], row["display"]), TEXT_LABEL))
        if row.get("root_flip"):                 # per-lock choices: neutral words, not status colours
            parts.append(("root flipped", TEXT_LABEL))
        if row.get("excluded"):
            parts.append((EXCLUDED_WORD, TEXT_PRIMARY))   # drawn underlined: the click that includes it again
        parts = parts + SP.status_parts(row) + BN.status_parts(row)   # v0.2b: edited, drawn, at rest; v0.4 bones
        if tight:   # under TIGHT_PX: counts and words go to the tooltip, the warning icon stays
            parts = [p for p in parts if p[0] == SP.WARN_ICON]
        return parts

    def _status(self, painter: QPainter, r: QRect, index) -> None:
        """Status: ● edited (neutral), "check match" / "new" in their status colours, the row's own display mode
        in grey, a layer's numbers. Plain text, no chips: they looked like buttons."""
        row = self._tree._state(index)[0] or {}   # t200 P4: the ROLE_ROW drawRow read
        z = self._tree.z
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setFont(z.font("small"))
        metrics = painter.fontMetrics()
        x = r.right() - z.px(8)
        cy = r.center().y()
        dim = row.get("dimmed")
        left = r.left() + z.px(6)
        # v11 pick A (the user, 2026-12-10): no activation column; an excluded lock says "excluded" (a click on it
        # includes it again), a lock that grows nothing says "empty" in WARN
        tight = bool(getattr(self._tree._ui, "_tight", False))
        for text, color in self.parts(row, tight):
            room = x - left
            if text == SP.WARN_ICON:   # a drawn lock at rest in a shot (review 10), an empty lock: the icon, its tooltip
                size = z.px(13)
                if room < size:
                    break
                pm = SP.warn_pixmap(size)
                painter.drawPixmap(QRect(x - size, cy - size // 2, size, size), pm)
                x -= size + z.px(6)
                continue
            if room < metrics.horizontalAdvance("…") + z.px(2):
                break
            if x < r.right() - z.px(8) and metrics.horizontalAdvance(text) > room:
                break   # t174: a status word that does not fit is left out whole (the tooltip lists it)
            text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, room)
            w = metrics.horizontalAdvance(text)
            c = QColor(color)
            word = text == EXCLUDED_WORD
            selected = self._tree.is_selected(index)
            if selected:
                c = self._readable(c, index)   # full contrast on the selection, no fading
            elif dim and not word:
                c.setAlphaF(0.5)
            painter.setPen(c)
            if word:
                f = painter.font()
                f.setUnderline(True)
                painter.setFont(f)
            painter.drawText(QRect(x - w, r.top(), w, r.height()),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, text)
            if word:
                f.setUnderline(False)
                painter.setFont(f)
            x -= w + z.px(8)
        if "edited" in row.get("badges", []) and x - z.px(6) > left and not tight:
            rad = z.px(3)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(DIM if dim else TEXT_LABEL))
            painter.drawEllipse(QPoint(x - rad, cy), rad, rad)

    def count_width(self, row: dict) -> int:
        """What the status cell needs for the row's first part alone (its strands, "–", "empty", a layer's first
        number): the column never gets narrower, so a count is never cut (t174, lead 105)."""
        z = self._tree.z
        parts = self.parts(row, bool(getattr(self._tree._ui, "_tight", False)))
        if not parts:
            return 0
        t = parts[0][0]
        w = z.px(13) if t == SP.WARN_ICON else QFontMetrics(z.font("small")).horizontalAdvance(t)
        if len(parts) > 1 and parts[1][0] == SP.WARN_ICON:   # "empty" and its icon go together
            w += z.px(13) + z.px(8)
        return w + z.px(14) + z.px(10) + 2

    def status_width(self, row: dict) -> int:
        """What the status cell needs for this row's words (the column takes the widest, `_fit_status`)."""
        z = self._tree.z
        metrics = QFontMetrics(z.font("small"))
        tight = bool(getattr(self._tree._ui, "_tight", False))
        parts = self.parts(row, tight)
        w = sum(z.px(13) if t == SP.WARN_ICON else metrics.horizontalAdvance(t) for t, _c in parts)
        w += z.px(8) * max(0, len(parts) - 1)
        if "edited" in row.get("badges", []) and not tight:
            w += z.px(14)
        # 8 right + 6 left of padding is what _status uses, plus slack: in Houdini the painter's metrics came out
        # wider than QFontMetrics' and "per lock" was cut to "per lo…" (the user, docked)
        return w + z.px(14) + z.px(10) + 2 if w else 0


_StatusDelegate = _RowDelegate   # the t70 / t71 name, kept for the tests and the grabs that use it


class _WrapGrid(QGridLayout):
    """The grid of a `_WrapRow`, answering its height for a width: Qt asks a widget's LAYOUT for that, never the
    widget once it has one, so a heightForWidth on the widget left the row 0 high."""

    def __init__(self, row: "_WrapRow") -> None:
        super().__init__(row)
        self._row = row

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._row._lines_height(self._row._fit(width))


class _WrapRow(QWidget):
    """Buttons on as many lines as the width needs (the selection's actions): it never makes the settings
    column wider than the panel, whatever the UI size."""

    def __init__(self, buttons: list[QWidget], spacing: int) -> None:
        super().__init__()
        self._buttons = buttons
        self._spacing = spacing
        self._grid = _WrapGrid(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(spacing)
        self._grid.setVerticalSpacing(spacing)
        self._cols = 0
        self._place(len(buttons))

    def _fit(self, width: int) -> int:
        """The most columns whose widest button per column still fit (A5 look B: checkboxes and tabs of different
        widths; the first row alone let a longer second row cut "Exclude from hair")."""
        hints = [b.sizeHint().width() for b in self._buttons]
        for cols in range(len(hints), 1, -1):
            widths = [max(hints[i::cols]) for i in range(cols)]
            if sum(widths) + self._spacing * (cols - 1) <= width:
                return cols
        return 1

    def _place(self, cols: int) -> None:
        if cols == self._cols:
            return
        for b in self._buttons:
            self._grid.removeWidget(b)
        for c in range(len(self._buttons) + 1):
            self._grid.setColumnStretch(c, 0)
        for n, b in enumerate(self._buttons):
            self._grid.addWidget(b, n // cols, n % cols)
        self._grid.setColumnStretch(cols, 1)
        self._cols = cols
        self.updateGeometry()

    def resizeEvent(self, event) -> None:  # noqa: N802
        cols = self._fit(event.size().width())
        self._place(cols)
        super().resizeEvent(event)

    def refit(self) -> None:
        """P1 (t200): placed again for the width it has, after a button's text changed in place (a folder tab's
        count), as a row made with that text would be."""
        self._place(self._fit(self.width()))

    def _lines_height(self, cols: int) -> int:
        """The height of the lines it takes at `cols` columns (A5 look B: the checkboxes' row was laid out one line
        high while its buttons went to two, and the folder tabs under it covered the second)."""
        heights = [b.sizeHint().height() for b in self._buttons]
        lines = [max(heights[i:i + cols]) for i in range(0, len(heights), max(1, cols))]
        return sum(lines) + self._spacing * max(0, len(lines) - 1)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        widest = max((b.sizeHint().width() for b in self._buttons), default=0)
        return QSize(widest, super().minimumSizeHint().height())

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSizeHint()


class _LayerTree(QTreeWidget):
    """The layer tree with drag and drop like Cinema 4D / Substance Painter: drag one or several locks
    between locks (reorder) or onto a group (move into it), drag a group between groups. The controller
    decides (`can_drop`) on every move, so a refused place shows a stop cursor and why; Qt never moves
    items itself: the drop goes to the controller (one undo step) and the tree is shown again."""

    def __init__(self, ui: "GroomingUI") -> None:
        super().__init__()
        self._ui = ui
        self.z = ui.z
        self._drop_rect: QRect | None = None
        self._drop_line = False
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)  # painted here, in the accent
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setMouseTracking(True)
        self._hover = None   # the row under the mouse (its item: a (parent row, row) key was the same for two rows)
        self._painting = None   # t200 P4: (the row's item id, `_state`) while drawRow paints that row
        self.setAlternatingRowColors(False)

    def _item_of(self, index):
        return self.itemFromIndex(index.siblingAtColumn(COL_NAME)) if index.isValid() else None

    def _state(self, index) -> tuple:
        """(the row's ROLE_ROW, selected, hovered, its colour) for the index's row. t200 P4: drawRow reads it once for
        the row it paints; the row's fill, branch area and three cells took it from there instead of reading it about
        eight times a row (each ROLE_ROW read is a copy of the row's dict)."""
        memo = self._painting
        if memo is not None and memo[0] == index.internalId():
            return memo[1]
        name = index.siblingAtColumn(COL_NAME)
        sel = self.selectionModel().isSelected(name)
        hov = self._hover is not None and self._item_of(index) is self._hover
        row = name.data(ROLE_ROW)
        if sel:
            color = K.SELECTED_HOVER if hov else SELECTED
        else:
            color = BG_HOVER if hov else ST.base_color(self, index, row)
        return row, sel, hov, color

    def is_hovered(self, index) -> bool:
        return self._state(index)[2]

    def is_selected(self, index) -> bool:
        return self._state(index)[1]

    def row_color(self, index) -> str:
        """One background for every row (the Loader's rule): the pane, hover, the selection, selected + hover."""
        return self._state(index)[3]

    # t145 (the Goat's items 9 / 18): a QShortcut for Del on the tree never fired in Houdini (most likely ambiguous
    # with Houdini's own Delete); the tree takes the key itself: ShortcutOverride accepted, so Qt sends it the
    # KeyPress and no shortcut runs. A name being typed (F2) keeps its Del.
    def _delete_key(self, event) -> bool:
        return event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and not event.modifiers() \
            and self.state() != QAbstractItemView.State.EditingState

    def _rename_key(self, event) -> bool:
        """t147: F2 renames the current row (a lock, a group, a layer): in Houdini a shortcut took it before the tree's own
        EditKeyPressed (the GUI check's F2 opened no editor)."""
        return event.key() == Qt.Key.Key_F2 and not event.modifiers()             and self.state() != QAbstractItemView.State.EditingState

    def event(self, event) -> bool:  # noqa: D401
        if event.type() == QEvent.Type.ShortcutOverride and (self._delete_key(event) or self._rename_key(event)):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._delete_key(event):
            event.accept()
            self._ui._delete_key()
            return
        item = self.currentItem()
        if self._rename_key(event) and item is not None and item.flags() & Qt.ItemFlag.ItemIsEditable:
            event.accept()      # t247: the name, whichever column is current (the eye's or the strands')
            self.editItem(item, COL_NAME)
            return
        super().keyPressEvent(event)

    def forget_hover(self) -> None:
        self._hover = None

    def _update_row(self, item) -> None:
        """t200 P4: repaint one row, across the tree (a hover change colours only the row it leaves and the row it
        enters; it repainted every row)."""
        if item is None:
            return
        try:
            r = self.visualItemRect(item)
        except RuntimeError:   # the item is gone (a stack row taken out): every row, as before
            self.viewport().update()
            return
        if not r.isEmpty():
            self.viewport().update(QRect(0, r.top(), self.viewport().width(), r.height()))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        item = self._item_of(self.indexAt(event.position().toPoint()))
        if item is not self._hover:
            old, self._hover = self._hover, item
            self._update_row(old)
            self._update_row(item)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        old, self._hover = self._hover, None
        self._update_row(old)
        super().leaveEvent(event)

    def drawBranches(self, painter, rect, index) -> None:  # noqa: N802
        """The branch area takes the row's colour and its line, and a chevron drawn to the indentation (the
        Loader's `_MeshTree.drawBranches`): the sheet's branch images neither followed the row nor the scale."""
        row, _sel, _hov, color = self._state(index)
        painter.fillRect(rect, QColor(color))
        if color in (PANE, ST.STACK_BG):
            painter.fillRect(QRect(rect.left(), rect.bottom(), rect.width(), 1), QColor(LINE))   # pixel exact
        ST.paint_guide_line(self, painter, rect, index, row or {})
        if not self.model().hasChildren(index):
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(TEXT_LABEL), max(1.4, self.z.px(18) / 10)))   # the chevron keeps its size
        c = rect.center()
        cx = rect.right() - self.indentation() / 2 + 1
        s = self.z.px(18) / 5
        path = QPainterPath()
        if self.isExpanded(index):   # v
            path.moveTo(cx - s, c.y() - s / 2)
            path.lineTo(cx, c.y() + s / 2)
            path.lineTo(cx + s, c.y() - s / 2)
        else:                        # >
            path.moveTo(cx - s / 2, c.y() - s)
            path.lineTo(cx + s / 2, c.y())
            path.lineTo(cx - s / 2, c.y() + s)
        painter.drawPath(path)
        painter.restore()

    def _dragged(self) -> list[tuple]:
        return [(r["kind"], r["id"]) for r in (it.data(COL_NAME, ROLE_ROW) for it in self.selectedItems())
                if r["kind"] in (SEL_LOCKS, SEL_GROUP)]

    def _place(self, pos: QPoint) -> tuple[Any, str, QRect | None]:
        """(target (kind, id) | None, above / below / on, the target row's rect)."""
        item = self.itemAt(pos)
        if item is None:
            return None, DROP_BELOW, None
        row = item.data(COL_NAME, ROLE_ROW)
        rect = self.visualItemRect(item)
        rect = QRect(0, rect.top(), self.viewport().width(), rect.height())
        y = (pos.y() - rect.top()) / max(rect.height(), 1)
        if row["kind"] == SEL_GROUP:
            dragging_group = any(k == SEL_GROUP for k, _i in self._dragged())
            if dragging_group:
                where = DROP_ABOVE if y < 0.5 else DROP_BELOW
            else:
                where = DROP_ABOVE if y < 0.2 else (DROP_BELOW if y > 0.8 and item.isExpanded() else DROP_ON)
        else:
            where = DROP_ABOVE if y < 0.5 else DROP_BELOW
        return (row["kind"], row["id"]), where, rect

    def _plan(self, event) -> tuple[Any, Any, str]:
        target, where, rect = self._place(event.position().toPoint())
        plan = self._ui._ask("can_drop", self._dragged(), target, where)
        self._drop_rect, self._drop_line = (rect, where != DROP_ON) if isinstance(plan, dict) else (None, False)
        if isinstance(plan, dict) and rect is not None and where == DROP_BELOW:
            self._drop_rect = QRect(rect.left(), rect.bottom() + 1, rect.width(), 0)
        elif isinstance(plan, dict) and rect is not None and where == DROP_ABOVE:
            self._drop_rect = QRect(rect.left(), rect.top(), rect.width(), 0)
        self.viewport().update()
        return plan, target, where

    def mousePressEvent(self, event) -> None:  # noqa: N802
        """An eye click acts on the selection it is part of: handled here, before Qt's press replaces a
        multi-selection with the clicked row alone."""
        if ST.press(self, event):   # A5: a Skin / Guide cell, an effect's or a mask's eye
            return
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        if item is not None and event.button() == Qt.MouseButton.LeftButton \
                and self.columnAt(pos.x()) == COL_STATUS and not event.modifiers():
            row = item.data(COL_NAME, ROLE_ROW)
            if row and row["kind"] == SEL_LOCKS and row.get("excluded"):   # v12: "excluded" is the include click
                kind, ids = self._ui._targets(row)
                self._ui._fire("set_excluded", [i for i in ids if i is not None], False)
                event.accept()
                return
        if item is not None and event.button() == Qt.MouseButton.LeftButton \
                and self.columnAt(pos.x()) == COL_EYE:
            row = item.data(COL_NAME, ROLE_ROW)
            if row and row["kind"] == SEL_LAYER:   # a layer's own eye (Automatic has none)
                if row["layer"] != "base":
                    self._ui._fire("set_layer_on", row["id"], not row.get("on", True))
                event.accept()
                return
            if row and row["kind"] in (SEL_GROUP, SEL_LOCKS):
                kind, ids = self._ui._targets(row)
                does = row.get("eye_does", "eye")
                if does == "include":              # W1 (note 40): one undo step for the rows picked with it
                    self._ui._fire("set_excluded", [i for i in ids if i is not None], False)
                elif does == "end_isolate":         # W1 (note 43)
                    self._ui._fire("isolate_off")
                elif does == "refuse":
                    self._ui.set_message("Isolate is on: end it (I, or click an isolated row's focus icon) to"
                                         " change eyes")
                elif event.modifiers() & Qt.KeyboardModifier.AltModifier:   # only these shown (again: all)
                    self._ui._fire("solo_visible", kind, ids)
                else:
                    self._ui._fire("set_visible", kind, ids, not row.get("visible", True))
                event.accept()
                return
        if event.button() == Qt.MouseButton.LeftButton and self.columnAt(pos.x()) == COL_STATUS:
            # t178 (the user): a drag in the Strands column selects the rows it passes over; in the name column it
            # moves rows. Qt starts a row drag from any row while drag is on, so it is off until the release, and
            # the selection goes to the controller once, on the release (`_band`)
            self._band = True
            self.setDragEnabled(False)
        if item is not None and event.button() == Qt.MouseButton.LeftButton and self.on_name(item, pos) \
                and (item.data(COL_NAME, ROLE_ROW) or {}).get("kind") in ST.CELL_ROW_KINDS:
            self._ui._fire("clear_cell")    # before Qt selects the row, so what follows sees no cell
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        if getattr(self, "_band", False):
            self._band = False
            self.setDragEnabled(True)
            self._ui._on_tree_selection()

    def on_name(self, item, pos: QPoint) -> bool:
        """`pos` is on a lock row's name: right of its two cells, short of the + (the fold arrow and the eye are
        outside the name's column or left of it)."""
        if self.columnAt(pos.x()) != COL_NAME or ST.plus_at(self, item, pos):
            return False
        return pos.x() >= ST.name_left(self, item)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        """On the eye a double-click is two clicks: the eye toggles back."""
        if self.columnAt(event.position().toPoint().x()) == COL_EYE:
            self.mousePressEvent(event)
            return
        item = self.itemAt(event.position().toPoint())
        row = item.data(COL_NAME, ROLE_ROW) if item is not None else None
        if row and ST.cell_at(self, item, event.position().toPoint()) is not None:   # two clicks on a cell: one pick
            event.accept()
            return
        if row and row["kind"] == SEL_LOCKS and event.button() == Qt.MouseButton.LeftButton \
                and self.on_name(item, event.position().toPoint()):   # t247: rename; the row neither folds nor opens
            self.editItem(item, COL_NAME)
            event.accept()
            return
        if row and (row["kind"] == SEL_LAYER and row["layer"] != "base"
                    or item.flags() & Qt.ItemFlag.ItemIsEditable and ST.is_stack(row)):   # rename in place
            self.editItem(item, COL_NAME)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def startDrag(self, actions) -> None:  # noqa: N802
        """The dragged rows fade in the tree, and the image under the cursor is see-through."""
        if not self._dragged() and ST.dragged_effect(self) is None:   # A5: an effect moves inside its stack
            return
        from PySide6.QtGui import QDrag
        items = self.selectedItems()
        rects = [self.visualItemRect(it) for it in items]
        rects = [r for r in rects if r.isValid() and self.viewport().rect().intersects(r)]
        drag = QDrag(self)
        drag.setMimeData(self.model().mimeData(self.selectedIndexes()))
        if rects:
            box = rects[0]
            for r in rects[1:]:
                box = box.united(r)
            box = QRect(0, box.top(), self.viewport().width(), min(box.height(), self.z.px(36) * 6))
            shot = self.viewport().grab(box)
            faded = QPixmap(shot.size())
            faded.fill(Qt.GlobalColor.transparent)
            p = QPainter(faded)
            p.setOpacity(0.55)
            p.drawPixmap(0, 0, shot)
            p.end()
            drag.setPixmap(faded)
            drag.setHotSpot(self.viewport().mapFromGlobal(QCursor.pos()) - box.topLeft())
        self._dragging = True
        self.viewport().update()
        try:
            drag.exec(Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, Qt.DropAction.MoveAction)
        finally:
            self._dragging = False
            SF.show_tag(self, QPoint(), "")
            self.viewport().update()

    def drawRow(self, painter, option, index) -> None:  # noqa: N802
        self._painting = None
        state = self._state(index)
        self._painting = (index.internalId(), state)   # t200 P4: the branch area and the cells read it from here
        try:
            painter.fillRect(option.rect, QColor(state[3]))   # under Houdini's own row panel
            if getattr(self, "_dragging", False) and state[1]:
                painter.save()
                painter.setOpacity(0.4)
                super().drawRow(painter, option, index)
                painter.restore()
            else:
                super().drawRow(painter, option, index)
        finally:
            self._painting = None

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.source() is self or ST.dragged_kind(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def _effect_plan(self, event) -> dict | None:
        """The plan of an effect's drag (or a shelf button's) at the mouse; Ctrl copies."""
        copy = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        return ST.plan_effect_drop(self, event.position().toPoint(), copy, ST.dragged_kind(event))

    def _scroll_at_edge(self, y: int) -> None:
        """Keep the tree scrolling near its edges while dragging."""
        bar, edge = self.verticalScrollBar(), self.z.px(24)
        if y < edge:
            bar.setValue(bar.value() - bar.singleStep())
        elif y > self.viewport().height() - edge:
            bar.setValue(bar.value() + bar.singleStep())

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if ST.dragged_kind(event) or ST.dragged_effect(self) is not None:   # t231: an effect, onto any row
            pos = event.position().toPoint()
            plan = self._effect_plan(event)
            if plan is None or not plan["ok"]:
                self._drop_rect = None
                event.ignore()
            else:
                self._drop_rect, self._drop_line = plan["rect"], plan["line"]
                moves = plan["fire"][0] in ("effects_move", "effects_move_to")
                event.setDropAction(Qt.DropAction.MoveAction if moves else Qt.DropAction.CopyAction)
                event.accept()
            SF.show_tag(self, pos, plan["text"] if plan else "")     # a refusal says why too
            self._scroll_at_edge(pos.y())
            self.viewport().update()
            return
        plan, _t, _w = self._plan(event)
        if isinstance(plan, dict):
            event.acceptProposedAction()
            self._ui._drop_hint("")
        else:
            event.ignore()
            self._ui._drop_hint("" if plan in (None, "Already there") else plan)
        self._scroll_at_edge(event.position().toPoint().y())

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._drop_rect = None
        self._ui._drop_hint("")
        SF.show_tag(self, QPoint(), "")
        self.viewport().update()

    def dropEvent(self, event) -> None:  # noqa: N802
        if ST.dragged_kind(event) or ST.dragged_effect(self) is not None:
            plan = self._effect_plan(event)
            self._drop_rect = None
            SF.show_tag(self, QPoint(), "")
            self.viewport().update()
            event.setDropAction(Qt.DropAction.IgnoreAction)
            event.accept()
            if plan is not None and plan["ok"]:
                QTimer.singleShot(0, lambda: self._ui._fire(*plan["fire"]))
            return
        plan, target, where = self._plan(event)
        dragged = self._dragged()
        self._drop_rect = None
        self._ui._drop_hint("")
        self.viewport().update()
        event.setDropAction(Qt.DropAction.IgnoreAction)  # Qt removes nothing; the controller moves
        event.accept()
        # After the drag returns: the drop rebuilds the tree, which must not happen inside Qt's drag
        QTimer.singleShot(0, lambda: self._ui._fire("drop", dragged, target, where))

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._drop_rect is None:
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(ACCENT), self.z.px(2))
        p.setPen(pen)
        r = self._drop_rect
        if self._drop_line:
            left = r.left() + self.indentation()
            p.drawLine(left, r.top(), r.right() - self.z.px(4), r.top())
            p.setBrush(QColor(ACCENT))
            p.drawEllipse(QPoint(left, r.top()), self.z.px(3), self.z.px(3))
        else:
            p.setBrush(QColor(_rgba(ACCENT, 0.0)))
            fill = QColor(ACCENT)
            fill.setAlphaF(0.14)
            p.setBrush(fill)
            p.drawRoundedRect(r.adjusted(2, 1, -2, -1), self.z.px(5), self.z.px(5))
        p.end()


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
# Properties keys whose setting rows a value refresh sets in place (t147)
IN_PLACE_KEYS = ("settings", "advanced")
# P1 (t200, the lag audit t199): keys whose widgets a refresh also sets in place while their parts stay the same (the
# same effect rows: `GroomingUI._in_place_shape`; t157: a fact or cell more or less makes its box alone again): the head, the checkboxes line, the
# Measured and Effects tabs
IN_PLACE_PARTS = ("title", "subtitle", "details", "state", "measured", "attribs", "effects_here",
                  "effects_name", "effects_words", "effects_none_at_all", "strand_ramp", "legend", "tilt_row",
                  "motion_row", "motion_note", "side_row", "side_note")
# t157: the rows with a setting of the lock itself: (the row's key, its note's, the note's object name)
OWN_ROWS = (("motion_row", "motion_note", "MotionNote"), ("side_row", "side_note", "SideNote"))


def label_width(z: Sz, compact: bool) -> int:
    """The parm label column (A5 look B): setting names, the facts' keys and the checkboxes line up on it.
    Compact holds the longest of them in bold with its unit (a value set here): "Lock depth min", 120 px."""
    return z.px(124 if compact else 150)


def _motion_note(note: tuple, z: Sz, compact: bool, tight: bool, name: str = "MotionNote") -> QWidget:
    """The line under the Motion row (the user's pick B of t210's mockups, 2026-12-14): `note` = (text, warn) from
    `motion.MotionMixin._motion_note`. Under the field (the label column left empty; in a tight row, where the name sits
    above the field, from the left edge), wrapped, TEXT_LABEL; warn: WARN with a warning sign before it (never colour
    alone), when input 2 has no card for a Modelled-mesh lock."""
    text, warn = note
    w = QWidget()
    w.setObjectName(name)            # "SideNote" for the Side row's line (P8, the user's pick A, 2026-12-14)
    lay = QHBoxLayout(w)
    lay.setContentsMargins(z.px(4) + (0 if tight else label_width(z, compact) + z.px(6 if compact else 10)), 0,
                           z.px(2), z.px(4))
    lay.setSpacing(z.px(6))
    color = WARN if warn else TEXT_LABEL
    if warn:
        icon = QLabel()
        icon.setPixmap(_lucide_pixmap("triangle-alert", z.px(14), WARN))
        icon.setAccessibleName("Warning")
        lay.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
    label = _label(text, "meta", color)
    label.setWordWrap(True)
    label.setObjectName(name + "Text")
    lay.addWidget(label, 1)
    return w


def _stat_shape(cell: tuple) -> tuple[str, bool]:
    """What places a measured cell (`_measured_box`): its name, and whether its value takes a row of its own."""
    return str(cell[0]), len(cell[1]) > LONG_STAT


def _fact_color(row: tuple) -> str:
    """A fact's value colour: its own (a warning), else the primary text."""
    return row[2] if len(row) > 2 and row[2] else TEXT_PRIMARY


# Properties' folder tabs (A5 look B, the user's pick "B", 2026-12-08): one shown at a time, the last one picked is
# view state (`GroomingUI._props_tab`, kept in the panel prefs), never in groom_data
# t177 (the user's pick A, 2026-12-11): Shading, the groom's hair look, whatever is selected (`ui_shade.ShadingPage`)
PROPS_TABS = (("settings", "Settings"), ("measured", "Measured"), ("effects", "Effects"), ("advanced", "Advanced"),
              ("shading", "Shading"))
PREF_PROPS_TAB = "props_tab"
PREF_MORE_OPEN = "settings_more_open"      # v14: the Settings tab's More fold (view state)


class _OverlapPresets(QWidget):
    """The overlap row's presets (mockup B, the user's pick 2026-12-09): "Preset" in the label column, then Add | Blend |
    Split | Win; the one the values are lights (checked fill), "Custom" when the values match none, "mixed" when the
    picked locks differ. A click calls `on_pick(name)` (one undo step)."""

    def __init__(self, z: Sz, preset: str, label_w: int, on_pick: Callable[[str], None], compact: bool = False):
        super().__init__()
        self.setObjectName("OverlapPresets")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, z.px(4), 0, z.px(4))
        lay.setSpacing(z.px(6 if compact else 10))
        name = _label("Preset", "meta")
        name.setFixedWidth(label_w)
        name.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)   # as the setting rows
        name.setToolTip("Where this lock's root area overlaps others: a starting point for Strength, Edge and Stack")
        lay.addWidget(name)
        seg = QHBoxLayout()
        seg.setSpacing(z.px(2))
        self.buttons: dict[str, QToolButton] = {}
        for key, text in OVERLAP_PRESET_LABELS.items():
            b = QToolButton()
            b.setObjectName("OverlapPreset")
            b.setCheckable(True)
            b.setText(text)
            b.setToolTip(OVERLAP_PRESET_TIPS[key])
            b.setAccessibleName(f"Overlap preset {text}")
            b.setMinimumHeight(z.px(28))   # 24 px hit target at the panel's smaller sizes too
            b.setStyleSheet(
                f"QToolButton#OverlapPreset {{ background: {BG_RAISED}; color: {TEXT_LABEL}; border: none;"
                f" padding: {z.px(2)}px {z.px(8 if compact else 10)}px; font-size: {z.px(13)}px; }}"
                f" QToolButton#OverlapPreset:hover {{ background: {BG_HOVER}; color: {TEXT_PRIMARY}; }}"
                f" QToolButton#OverlapPreset:checked {{ background: {CHECK_ON}; color: {TEXT_PRIMARY};"
                f" border-bottom: {z.px(3)}px solid {PICKED_BAR}; }}")
            b.clicked.connect(lambda _c=False, k=key: (self.set_preset(self._preset), on_pick(k)))
            self.buttons[key] = b
            seg.addWidget(b)
        lay.addLayout(seg)
        self.state = _label("", "small")
        lay.addWidget(self.state)
        lay.addStretch(1)
        self._preset = ""
        self.set_preset(preset)

    def set_preset(self, preset: str) -> None:
        self._preset = preset or ""
        for k, b in self.buttons.items():
            b.setChecked(k == preset)
        self.state.setText({"custom": "Custom", "mixed": "mixed"}.get(preset, ""))
        self.state.setToolTip({"custom": "Strength, Edge and Stack match no preset",
                               "mixed": "The picked locks have different values"}.get(preset, ""))


class _FolderTabs(QWidget):
    """Houdini's parameter folder tabs: a row of tabs over a line in the button colour, the open one filled with it.
    Each tab may carry a count in the meta colour ("Settings  2 set", "Effects  4"). Clicking one calls
    `on_pick(key)`; it wraps to a second line when the column is narrower than the tabs."""

    def __init__(self, z: Sz, tabs: list[tuple[str, str, str]], current: str, on_pick: Callable[[str], None]):
        super().__init__()
        self.setObjectName("FolderTabs")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.buttons: dict[str, QToolButton] = {}
        self._titles = {key: title for key, title, _count in tabs}
        made = []
        for key, title, count in tabs:
            b = QToolButton()
            b.setObjectName("FolderTab")
            b.setCheckable(True)
            b.setChecked(key == current)
            b.setText(self.tab_text(title, count))
            b.setAccessibleName(f"{title} tab")
            b.setToolTip({"settings": "The settings of the selection: bold = set here",
                          "measured": "Measured from the hair mesh in the last cook",
                          "effects": "The effects that reach the selection (top acts last)",
                          "advanced": "Settings most grooms never change",
                          "shading": SH.TAB_TIP}.get(key, ""))
            b.clicked.connect(lambda _c=False, k=key: on_pick(k))
            self.buttons[key] = b
            made.append(b)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(z.px(6), z.px(4), z.px(6), 0)
        lay.setSpacing(0)
        self._wrap = _WrapRow(made, z.px(2))
        lay.addWidget(self._wrap)

    @staticmethod
    def tab_text(title: str, count: str) -> str:
        return f"{title}  {count}" if count else title

    def set_current(self, key: str) -> None:
        for k, b in self.buttons.items():
            b.setChecked(k == key)

    def set_count(self, key: str, count: str) -> None:
        """P1 (t200): a tab's count set in place ("Settings  2 set"), the tabs placed again as new ones would be."""
        b = self.buttons.get(key)
        if b is not None and b.text() != self.tab_text(self._titles[key], count):
            b.setText(self.tab_text(self._titles[key], count))
            self._wrap.refit()


class _SettingRow(QWidget):
    """One setting on one line: name, slider, value; bold when set at this level, grey when inherited (W1, note 23:
    where it comes from is the tooltip, Reset is the row's right-click menu, no words or icon per row). Fires *on_set(key, value)* once per change: a drag writes
    on release, so it is one undo step; while dragging, *on_preview(key, value)* at most every
    PREVIEW_MS so the viewport follows the slider (no undo step); *on_reset(key)*."""

    PREVIEW_MS = 120

    def __init__(self, s: dict, z: Sz, on_set: Callable[[str, float], None], on_reset: Callable[[str], None],
                 on_preview: Callable[[str, float], None] | None = None, compact: bool = False, level: str = "",
                 tight: bool = False):
        super().__init__()
        self._level = level   # "lock" / "group" / "defaults": what "set here" is called in the source column
        self._on_preview = on_preview
        self._pending: float | None = None
        self._tick = QTimer(self)
        self._tick.setSingleShot(True)
        self._tick.timeout.connect(self._send_preview)
        self.setProperty("setting", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.key = s["key"]
        self._spec = s
        self._compact = compact
        self._on_set = on_set
        # shown = stored x scale (twist: stored in radians, shown in degrees); the callbacks get stored units
        self._scale = float(s.get("scale", 1.0)) or 1.0
        self._lo, self._hi = (v * self._scale for v in s["range"])
        self._value = float(s["value"]) * self._scale
        self._mixed = bool(s.get("mixed"))
        own = bool(s["resettable"])
        # tight (under TIGHT_PX of layout width): the name on a line of its own above the field and slider, as the
        # effect editor's rows; beside them a 398 px pane at UI 1.5 (265 layout px) scrolled Properties sideways (t128)
        outer = QVBoxLayout(self) if tight else None
        lay = QHBoxLayout() if tight else QHBoxLayout(self)
        if outer is not None:
            outer.setContentsMargins(z.px(4), z.px(2), z.px(2), z.px(4))
            outer.setSpacing(z.px(2))
            lay.setContentsMargins(0, 0, 0, 0)
        else:
            lay.setContentsMargins(z.px(4), z.px(2), z.px(2), z.px(2))   # Houdini's parm rows: ~30 px
        lay.setSpacing(z.px(6 if compact else 10))

        # A5 look B (t128): Houdini's parm row: the name right-aligned in a label column, bold when set here; the value
        # field (mono) then the slider; where an inherited value comes from in a column on the right when wide
        unit = f'&nbsp;<span style="color:{TEXT_META}; font-size:{z.px(13)}px; font-weight:400;">{s["unit"]}</span>' \
            if s["unit"] else ""
        name = _label(f'{s["label"]}{unit}', "body")
        name.setTextFormat(Qt.TextFormat.RichText)
        name.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        name.setProperty("parmlabel", True)
        name.setProperty("own", own)
        width = label_width(z, compact)                    # compact: a narrow docked panel
        if s.get("choices"):    # a menu row has no slider to line up: a longer name ("Where others are") takes room
            # the body font as the stylesheet sets it (sizeHint is not polished yet), + a few px: Houdini runs wide
            width = max(width, QFontMetrics(z.font("body")).horizontalAdvance(s["label"]) + z.px(8))
        if s.get("tip"):
            name.setToolTip(s["tip"])
        if outer is not None:
            name.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            outer.addWidget(name)
            outer.addLayout(lay)
        else:
            name.setFixedWidth(width)
            lay.addWidget(name)
        self._name = name
        # v13 / v14: where the value is set, as a mark before the field: a solid bar set on this level, a hollow bar
        # set on its group (the tooltip names it); no mark: from All locks or the tool default (the legend says so)
        self._mark = QLabel()
        self._mark.setObjectName("SetMark")
        self._mark.setFixedSize(max(3, z.px(4)), max(16, z.px(18)))
        hold = QWidget()   # one width for every mark: the fields line up whether the bar is solid or hollow
        hold.setFixedWidth(_mark_width(z, "group"))
        self._mark_z = z
        hl = QHBoxLayout(hold)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self._mark, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(hold, 0, Qt.AlignmentFlag.AlignVCenter)

        self.slider = self.field = self.combo = None
        if s.get("choices"):
            # a menu (Exclusive: Off / On): one pick writes the item's value
            self.combo = _Combo()
            self.combo.setMinimumContentsLength(6)
            self.combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if self._mixed:
                self.combo.addItem("mixed", None)
            for value, word in s["choices"]:
                self.combo.addItem(word, float(value))
            self.combo.setCurrentIndex(0 if self._mixed else choice_index(self.key, float(s["value"])))
            self.combo.setProperty("inherited", not own or self._mixed)   # "mixed" grey, as the field's placeholder
            self.combo.setAccessibleName(s["label"])
            self.combo.currentIndexChanged.connect(self._on_choice)
            lay.addWidget(self.combo, stretch=1)
        else:
            self.field = QLineEdit()
            self.field.setFixedWidth(z.px(72 if compact else 84))   # 64 elided the "mixed" placeholder (t171)
            self.field.setFixedHeight(max(24, z.px(27)))
            self.field.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.field.setProperty("inherited", not own)
            self.field.setProperty("value", True)      # the sheet's mono font (Houdini: Source Code Pro)
            self.field.setPlaceholderText("mixed")
            self.field.setText("" if self._mixed else self._text())
            self.field.editingFinished.connect(self._on_field)
            lay.addWidget(self.field)

            self.slider = _Slider()
            self.slider.setRange(0, SLIDER_STEPS)
            self.slider.setProperty("mixed", self._mixed)
            self.slider.setValue(self._to_steps(self._value))
            self.slider.setMinimumWidth(z.px(40 if compact else 80))
            self.slider.valueChanged.connect(self._on_slider)
            self.slider.sliderReleased.connect(self._commit_slider)
            lay.addWidget(self.slider, stretch=1)

        # v14: Reset on the row while the value is set here (the source column is gone: the mark and the tooltip say
        # where an inherited value comes from); compact: the icon only. The right-click menu keeps it too
        self.source = None
        self._reset = QToolButton()
        self._reset.setObjectName("SetReset")
        self._reset.setIcon(_lucide_icon("rotate-ccw", z.px(14)))
        if not compact:
            self._reset.setText("Reset")
            self._reset.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._reset.setMinimumSize(max(24, z.px(28)), max(24, z.px(28)))
        self._reset.setAccessibleName(f"Reset {s['label']}")
        self._reset.clicked.connect(lambda: self._on_reset(self.key))
        self._some = _label("", "small")   # states v02 (4): "set on 1 of 3" when some of the picked locks set it
        self._some.setVisible(False)
        self._some.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._compact_some = compact
        slot = QWidget()   # one slot for Reset and "set on N of M": every row's slider keeps one length
        sl = QHBoxLayout(slot)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        sl.addWidget(self._reset)
        sl.addWidget(self._some, 1)
        fm = QFontMetrics(self._some.font())
        slot.setFixedWidth(max(self._reset.sizeHint().width(), max(24, z.px(28)),
                               fm.horizontalAdvance("9/9" if compact else "set on 99 of 99") + z.px(4)))
        lay.addWidget(slot)

        self._on_reset = on_reset
        self._show_source(s)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

        # All locks / a group: do the levels below follow this value, or set their own?
        self._below_view = self.below_view(s.get("below"), compact)
        self.below = None
        if self._below_view is not None:
            text, tip, color = self._below_view
            self.below = _label(text, "small", color)
            self.below.setFixedWidth(z.px(26 if compact else 74))
            self.below.setToolTip(tip)
            lay.addWidget(self.below)

        self._z = z

    @staticmethod
    def below_view(below: dict | None, compact: bool) -> tuple[str, str, str] | None:
        """The "N set own" / "all follow" cell of All locks or a group: (text, tooltip, colour), None without one."""
        if below is None:
            return None
        own_below = below["groups"] + below["locks"]
        if own_below:
            text = f"↓{len(own_below)}" if compact else f"{len(own_below)} set own"
            parts = ([f"groups: {', '.join(below['groups'])}"] if below["groups"] else []) + \
                    ([f"locks: {', '.join(below['locks'][:12])}" + (" …" if len(below["locks"]) > 12 else "")]
                     if below["locks"] else [])
            tip = (f"{len(own_below)} below set their own value, so a change here does not reach them"
                   f" ({'; '.join(parts)}). Select them and Reset to follow again")
            return text, tip, WARN
        return ("" if compact else "all follow",
                f"Every one of the {below['total']} below takes this value (none sets its own)", TEXT_LABEL)

    def _show_source(self, s: dict) -> None:
        """Where the value comes from: bold / grey is the field's, the words are the tooltips (note 23)."""
        own = bool(s["resettable"])
        source = s["source"]
        name_of = s.get("source_name") or SOURCE_LABELS.get(source, source)
        self.own, self.source_name = own, name_of
        where = ("The picked locks differ. " if source == "mixed" else "Set here. " if own
                 else f"Inherited from {name_of}. ")
        self.where = (where + (s.get("where") or "Each value comes from the lock, else its group, else All locks, else"
                               " the tool's own default.") + (" Right click: Reset" if own else ""))
        (self.combo or self.field).setToolTip(self.where)
        self._name.setToolTip((s["tip"] + "\n\n" if s.get("tip") else "") + self.where
                              + self.past_range(s))
        mark = s.get("mark", "own" if own else "")
        if self._mark.property("mark") != mark:
            self._mark.setFixedWidth(_mark_width(self._mark_z, mark))
            self._mark.setProperty("mark", mark)
            self._mark.style().unpolish(self._mark)
            self._mark.style().polish(self._mark)
        some = s.get("set_on") if mark == "some" else None
        self._mark.setToolTip({"own": "Set here", "group": f"Set on its group, {name_of}",
                               "some": f"Set on {some[0]} of the {some[1]} picked locks" if some else ""}.get(mark, ""))
        self._some.setText(("" if not some else f"{some[0]}/{some[1]}" if self._compact_some
                            else f"set on {some[0]} of {some[1]}"))
        self._some.setVisible(bool(some))
        self._reset.setVisible(own and not some)
        self._reset.setToolTip(f"Reset: take the value from {'the levels below' if own else name_of} again")
        if self._name.property("own") != own:
            self._name.setProperty("own", own)
            self._name.style().unpolish(self._name)
            self._name.style().polish(self._name)
        if getattr(self, "source", None) is not None:
            word = "mixed" if source == "mixed" else "this level" if own else name_of
            text = {"lock": "this lock", "group": "this group", "defaults": "All locks"}.get(
                self._level, word) if own else word
            self.source.setText(QFontMetrics(self.source.font()).elidedText(
                text, Qt.TextElideMode.ElideRight, self.source.width()))
            self.source.setToolTip(self.where)

    @staticmethod
    def past_range(s: dict) -> str:
        """v13: a value past the slider's end says so (the field keeps it; the slider stops at its end)."""
        lo, hi = s["range"]
        v = float(s.get("value", lo))
        if s.get("mixed") or lo <= v <= hi:
            return ""
        return "\n\nThis value is beyond the slider's range; type in the field to change it"

    def can_update(self, s: dict) -> bool:
        """The same row with other values: same setting, label, range and menu (its words may differ: "Auto (Left)"),
        the same "below" cell."""
        same = ("key", "label", "unit", "range", "scale", "tip")
        return all(s.get(k) == self._spec.get(k) for k in same) \
            and [v for v, _w in s.get("choices") or ()] == [v for v, _w in self._spec.get("choices") or ()] \
            and self.below_view(s.get("below"), self._compact) == self._below_view

    def update_from(self, s: dict) -> None:
        """t147 (the user's "the panel flickers on every edit"): a new value, its source, mixed, set in place. No
        widget is made again, so the slider under the mouse and the field with the keyboard focus stay."""
        self._spec = s
        self._value = float(s["value"]) * self._scale
        self._mixed = bool(s.get("mixed"))
        own = bool(s["resettable"])

        def restyle(w, name: str, on: bool) -> None:
            if w.property(name) != on:
                w.setProperty(name, on)
                w.style().unpolish(w)
                w.style().polish(w)
        if self.combo is not None:
            self.combo.blockSignals(True)
            if self.combo.count() and self.combo.itemData(0) is None and not self._mixed:
                self.combo.removeItem(0)
            elif self._mixed and (not self.combo.count() or self.combo.itemData(0) is not None):
                self.combo.insertItem(0, "mixed", None)
            for n, (_value, word) in enumerate(s["choices"], self.combo.count() - len(s["choices"])):
                if self.combo.itemText(n) != word:
                    self.combo.setItemText(n, word)
            self.combo.setCurrentIndex(0 if self._mixed else
                                       choice_index(self.key, float(s["value"])) + (1 if self._mixed else 0))
            self.combo.blockSignals(False)
            restyle(self.combo, "inherited", not own or self._mixed)
        else:
            self.slider.blockSignals(True)
            self.slider.setValue(self._to_steps(self._value))
            self.slider.blockSignals(False)
            restyle(self.slider, "mixed", self._mixed)
            text = "" if self._mixed else self._text()
            if self.field.text() != text:
                self.field.setText(text)
            restyle(self.field, "inherited", not own)
        self._show_source(s)

    def reset_actions(self) -> list[tuple[str, Callable[[], None]]]:
        """The row's right-click resets (note 23): only a value set at this level has one."""
        if not self.own:
            return []
        return [("Reset to inherited", lambda: self._on_reset(self.key))]

    def _menu(self, pos) -> None:
        menu = QMenu(self)
        for text, fn in self.reset_actions():
            menu.addAction(_lucide_icon("rotate-ccw", self._z.px(15)), text).triggered.connect(fn)
        if menu.isEmpty():
            menu.addAction(f"Inherited from {self.source_name}").setEnabled(False)
        menu.exec(self.mapToGlobal(pos))

    def _text(self) -> str:
        return numfield.text(self._value)

    def _to_steps(self, value: float) -> int:
        t = (value - self._lo) / (self._hi - self._lo) if self._hi > self._lo else 0.0
        return int(round(min(max(t, 0.0), 1.0) * SLIDER_STEPS))

    def _from_steps(self, steps: int) -> float:
        return numfield.dragged(self._lo + (self._hi - self._lo) * steps / SLIDER_STEPS)

    def _on_slider(self, steps: int) -> None:
        self.field.setText(numfield.text(self._from_steps(steps)))
        if not self.slider.isSliderDown():  # a click on the groove or a key: one change
            self._commit(self._from_steps(steps))
        elif self._on_preview is not None:  # dragging: the viewport follows, throttled
            self._pending = self._from_steps(steps)
            if not self._tick.isActive():
                self._tick.start(self.PREVIEW_MS)

    def _send_preview(self) -> None:
        if self._pending is not None and self.slider.isSliderDown() and self._on_preview is not None:
            value, self._pending = self._pending, None
            self._on_preview(self.key, round(value, 4) / self._scale)

    def _commit_slider(self) -> None:
        self._tick.stop()
        self._pending = None
        self._commit(self._from_steps(self.slider.value()))

    def _on_field(self) -> None:
        typed = self.field.text().strip()
        shown = "" if self._mixed else self._text()
        if typed == shown:          # untouched: a click in and out never writes the rounded number back
            return
        value = numfield.parse(typed, numfield.units_of(self._spec.get("unit")))
        if value is None:
            self.field.setText(shown)
            refuse_typed(self, typed, self._spec["label"], shown)
            return
        value, note = limits.clamped(self._spec.get("limit"), self._spec["label"], value)
        self.field.setText(numfield.text(value))
        commit_noted(self, note, lambda: self._commit(value))

    def _on_choice(self, _index: int) -> None:
        value = self.combo.currentData()
        if value is None:            # "mixed": nothing picked yet
            return
        if self._mixed:                  # the pick made them one value: "mixed" goes, without a second signal
            self.combo.blockSignals(True)
            self.combo.removeItem(0)
            self.combo.blockSignals(False)
            self.combo.setProperty("inherited", False)
            self.combo.style().unpolish(self.combo)
            self.combo.style().polish(self.combo)
        self._commit(float(value) * self._scale)

    def _commit(self, value: float) -> None:
        value = round(float(value), 4)
        if abs(value - self._value) < 1e-9 and not self._mixed:
            return
        self._value = value
        self._mixed = False
        self._on_set(self.key, value / self._scale)


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------
class GroomingUI(QWidget):
    _held_note = ""      # a clamp said with the next message (`hold_note`)

    def __init__(self, parent: QWidget | None = None, docked: bool = False):
        super().__init__(parent)
        self.setObjectName("GroomingWindow")
        self.setProperty(ROOT_PROP, "grooming")   # the sheet's scope (ROOT): Houdini renames the object
        self.setWindowTitle(config.WINDOW_TITLE)
        self._docked = docked
        self._callbacks: dict[str, Callable[..., Any]] = {}
        self._filling = False
        self._rows: dict[tuple, QTreeWidgetItem] = {}
        self._tree_rows: list[dict] = []
        self._collapsed: set = set()     # rows the user closed (All locks opens unless closed)
        self._props: dict = {}
        self._props_folded = False     # Properties folded while painting (view)
        self._settings_open = False    # the settings page holds the Properties column
        self._timer: QTimer | None = None
        self._icons: list[tuple[Any, str, str, int]] = []  # (button, icon, colour, px at size 1)
        self._icon_buttons: list[QToolButton] = []   # 28 px icon buttons, sized again with the UI size
        self._message_full = ""   # the result line's whole text (the label may show it cut to two lines)
        self._child_focus: tuple[QWidget | None, float] = (None, 0.0)   # `event`
        QApplication.instance().focusChanged.connect(self._note_focus)
        prefs = load_prefs()
        self._props_tab = prefs.get(PREF_PROPS_TAB) or "settings"   # Properties' open folder tab (view state)
        self._more_open = bool(prefs.get(PREF_MORE_OPEN, False))
        self._shells_on = prefs.get(PREF_SHELLS) is True
        self._shelf_on = prefs.get(PREF_SHELF) is True
        apply_theme()   # A5 look B: Houdini's theme colours before anything is built (MonoFX palette outside it)
        self._theme_off = TT.on_theme_change(lambda: QTimer.singleShot(0, self._on_theme_changed))
        self._props_pages, self._props_tabs = {}, None
        self._props_parts: dict[str, Any] = {}   # P1 (t200): the widgets a refresh sets in place (`_parts_in_place`)
        self._ui_size = prefs.get(PREF_UI_SIZE) or _UI_SIZE_RENAMED.get(prefs.get("ui_size", ""), DEFAULT_UI_SIZE)
        if self._ui_size not in UI_SIZES:
            self._ui_size = DEFAULT_UI_SIZE
        self.z = Sz(houdini_scale() * UI_SIZES[self._ui_size])

        pages = QVBoxLayout(self)     # v0.4 F5 / F6 (the user's pick B): pages Groom | Shot, the switch over both
        pages.setContentsMargins(0, 0, 0, 0)
        pages.setSpacing(0)
        pages.addWidget(SHT.build_page_bar(self))
        pages.addWidget(_line())
        self._groom_page = QWidget()
        pages.addWidget(self._groom_page, 1)
        self._shot_page = SHT.ShotPage(self)
        self._shot_page.setVisible(False)
        pages.addWidget(self._shot_page, 1)
        root = QVBoxLayout(self._groom_page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._narrow = False
        self._tight = False
        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(lambda: (self._message_label.setText(""),
                                                     self._message_label.setToolTip("")))
        root.addWidget(self._build_node_row())   # t212, mockup B (the user's pick): the node, its menu, Follow
        root.addWidget(_line())
        root.addWidget(self._build_top_bar())
        root.addWidget(_line())
        root.addWidget(self._build_view_bar())   # narrow only: wide, its controls sit in the top bar (t74 "C")
        self._view_line = _line()
        root.addWidget(self._view_line)
        # while painting, what the scalp shows and the legend, across the window: in the left column (the mockup)
        # the legend's numbers and its caption collided at 760 px
        # v0.2b: the Tool bar (Select / Edit points / Draw lock / Paint) and the strip of the tool in hand (ui_spine)
        # W1 (P1 B): the tools run from the viewport's operation toolbar now; the Tool bar and the Edit points strip
        # are kept built (their state feeds the Tools menu) but never shown
        root.addWidget(SP.build_tool_bar(self))
        self._tool_line = _line()
        root.addWidget(self._tool_line)
        root.addWidget(SP.build_tool_strip(self))
        for hidden in (self._tool_bar, self._tool_line, self._tool_strip):
            hidden.setVisible(False)
        root.addWidget(L.build_paint_strip(self))
        # the left column: the Scalp strip (while painting) over the tree; Properties beside it run from the top
        # bar to the action bar (the Loader's full-height inspector), under it when narrow
        left = QWidget()
        left.setObjectName("LeftColumn")
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(0)
        # v0.3 (mockup A of t107): the Locks / Effects tabs over the left column
        self._influence_on, self._color_by = False, "lock"
        left_lay.addWidget(E.build_left(self, self._build_tree()), stretch=1)
        self._left_col = left
        body = QSplitter(Qt.Orientation.Horizontal)
        body.setHandleWidth(1)
        body.setChildrenCollapsible(False)
        body.addWidget(left)
        body.addWidget(self._build_properties())
        body.setStretchFactor(1, 1)
        self._body = body
        self._node_error = self._build_node_error()   # states v03 (5): a node that can no longer be read
        root.addWidget(self._node_error, stretch=1)
        # once the user drags the divider the tree keeps their width; until then it follows the window (TREE_SHARE)
        self._tree_user = False
        body.splitterMoved.connect(lambda *_a: setattr(self, "_tree_user", True))
        root.addWidget(body, stretch=1)
        root.addWidget(_line())
        root.addWidget(self._build_action_bar())

        frame = QShortcut(QKeySequence("F"), self)
        frame.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        frame.activated.connect(lambda: self._fire("frame"))
        xray = QShortcut(QKeySequence("X"), self)
        xray.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        xray.activated.connect(lambda: self._fire("xray"))
        isolate = QShortcut(QKeySequence("I"), self)
        isolate.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        isolate.activated.connect(lambda: self._fire("isolate"))
        for seq, tool in (("L", S.TOOL_DRAW), ("B", S.TOOL_PAINT)):   # W1: the viewport's keys in the panel too
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(lambda t=tool: self._fire("toggle_tool", t))
        helpkey = QShortcut(QKeySequence("F1"), self)
        helpkey.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        helpkey.activated.connect(lambda: self._fire("help"))
        leave = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        leave.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        leave.activated.connect(lambda: self._fire("escape"))
        # with the panel focused Houdini's own Ctrl+Z never runs: the panel asks Houdini to undo
        # (a focused text field keeps its own undo)
        for seq, event in (("Ctrl+Z", "undo"), ("Ctrl+Shift+Z", "redo"), ("Ctrl+Y", "redo")):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(lambda e=event: self._fire(e))
        again = QShortcut(QKeySequence("F5"), self)     # the Shot page: read the shot again
        again.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        again.activated.connect(lambda: SHT.page(self) == "shot" and self._fire("shot_reread"))
        SP.install_keys(self)
        MN.install_keys(self)   # t147: Ctrl+D
        self._apply_size(refresh=False)

    # =====================================================================
    # Size
    # =====================================================================

    def _apply_size(self, refresh: bool = True) -> None:
        z = self.z
        self.setStyleSheet(_sheet(z) + SP.sheet(z) + E.sheet(z) + SF.sheet(z) + BN.sheet(z) + SHT.sheet(z))
        self.setMinimumSize(z.px(260), z.px(480))   # A5 look B: a docked pane may go tight (TIGHT_PX)
        if not self._docked and not self.isVisible():
            self.resize(z.px(1100), z.px(800))
        for widget, name, color, size in self._icons:
            widget.setIcon(K._crisp_icon(name, z.px(size), color))
            widget.setIconSize(QSize(z.px(size), z.px(size)))
        for b in self._icon_buttons:
            b.setFixedSize(z.px(28), z.px(28))
        for b in getattr(self, "_icon_buttons_small", []):
            b.setFixedSize(*SP.step_size(z))
        self._footer_words()
        self._hda_label.setPixmap(_hda_icon(z.px(20)))
        self._node_chip.setIcon(QIcon(_hda_icon(z.px(20))))
        self._node_chip.setIconSize(QSize(z.px(20), z.px(20)))
        self._node_row_lay.setContentsMargins(z.px(10), z.px(4), z.px(10), z.px(4))
        self._tree.z = z
        self._tree.setIndentation(z.px(TIGHT_INDENT if getattr(self, "_tight", False) else 14))   # A5: 12 + 12
        self._tree.setIconSize(QSize(z.px(14), z.px(14)))
        # Houdini's own style sheet paints item views in its grey: the tree's surface is set on the widget
        self._tree.setStyleSheet(f"QTreeWidget {{ background-color: {PANE}; }}"
                                 f" QTreeWidget QScrollBar:vertical {{ width: {z.px(8)}px; margin: 2px 2px 2px 0px; }}")
        for widget in (self._tree, self._tree.viewport()):
            palette = widget.palette()
            for role in (palette.ColorRole.Base, palette.ColorRole.AlternateBase, palette.ColorRole.Window):
                palette.setColor(role, QColor(PANE))
            widget.setPalette(palette)
            widget.setAutoFillBackground(True)
        self._tree.setAlternatingRowColors(False)
        self._tree.viewport().setStyleSheet(f"background-color: {PANE};")
        header = self._tree.header()
        for col, width in ((COL_STATUS, 110), (COL_EYE, 30)):
            header.resizeSection(col, z.px(width))
        if getattr(self, "_tree_names", None) is not None:   # NAME over the names, STRANDS over the counts' right edge
            sb = self._tree.verticalScrollBar().sizeHint().width()
            self._tree_names.layout().setContentsMargins(z.px(30) + z.px(6), z.px(2), sb + z.px(8), z.px(2))
        self._fit_status()
        self._version_edit.setFixedWidth(z.px(84))
        # Color by keeps its words whole (Qt clips a combo's text, it does not elide it); Display gives way first
        fm = QFontMetrics(z.font("body"))
        words = max(fm.horizontalAdvance(self._color_combo.itemText(i)) for i in range(self._color_combo.count()))
        self._color_combo.setMinimumWidth(words + z.px(60))
        self._display_combo.setMinimumWidth(fm.horizontalAdvance("Hair preview") + z.px(46))
        self._filter.setMinimumWidth(z.px(120))
        self._narrow = None   # lay out again for this size
        self._tight = None
        self._apply_layout()
        self._shot_page.relayout()
        if refresh:
            self._fire("refresh")

    def _on_theme_changed(self) -> None:
        """Houdini's theme changed (Edit > Color Theme): colours again, the sheet, icons, tree and Properties."""
        if not self.is_alive():
            if self._theme_off:
                try:
                    self._theme_off()
                except Exception:
                    pass
                self._theme_off = None
            return
        mod = sys.modules[__name__]

        def snap() -> dict:
            return {n: getattr(mod, n, getattr(K, n, None)) for n in TT.PALETTE_NAMES}
        prev = snap()
        if not apply_theme():
            return
        now = snap()
        remap = {prev[n]: now[n] for n in prev if prev[n] and now[n] and prev[n] != now[n]}
        self._icons = [(w, name, remap.get(c, c), size) for w, name, c, size in self._icons]
        self._apply_size(refresh=False)
        self._tree.viewport().update()
        if self._props and not self._settings_open:
            self.show_properties(self._props)

    def xray_level(self) -> str:
        return self._xray_level

    def set_xray_level(self, name: str) -> None:
        """X-ray strength, saved for this user and sent to the node."""
        if name not in config.XRAY_LEVELS:
            return
        self._xray_level = name
        prefs = load_prefs()
        prefs["xray"] = name
        save_prefs(prefs)
        self._fire("set_xray", name)

    def others_mode(self) -> str:
        return self._others_mode

    def edit_xray_on(self) -> bool:
        return self._edit_xray

    def set_others_mode(self, name: str) -> None:
        """How the locks out of focus are drawn (Ghost / Outline / Nearby / Hidden), saved for this user and sent to
        the node: a view setting, no undo step."""
        if name not in config.OTHERS_MODES:
            return
        self._others_mode = name
        prefs = load_prefs()
        prefs["others"] = name
        save_prefs(prefs)
        self._fire("set_others_mode", name)

    def measure_method(self) -> str:
        """t165: how Measure reads a card ("loop" / "sample"), the artist's pick saved for this user."""
        return self._measure_method

    def set_measure_method(self, name: str) -> None:
        """How the next Measure reads a card, saved for this user: changes nothing in the groom (no undo step) until
        a Measure."""
        if name not in config.MEASURE_METHODS:
            return
        self._measure_method = name
        prefs = load_prefs()
        prefs["measure_method"] = name
        save_prefs(prefs)

    def set_edit_xray(self, on: bool) -> None:
        """The edited locks drawn as a wire over everything while Edit points runs, saved for this user."""
        self._edit_xray = bool(on)
        prefs = load_prefs()
        prefs["edit_xray"] = self._edit_xray
        save_prefs(prefs)
        self._fire("set_edit_xray", self._edit_xray)

    def set_shells_shown(self, on: bool) -> None:
        """Display > Shells, saved for this user (view only)."""
        self._shells_on = bool(on)
        self._save_shown(PREF_SHELLS, self._shells_on)
        if not on and self._shell_rows.rows:
            self.set_message("SHELLS stays while this node has shells; it hides once the last one is deleted")

    def set_shelf_shown(self, on: bool) -> None:
        """Display > Effect shelf, saved for this user (view only)."""
        self._shelf_on = bool(on)
        self._save_shown(PREF_SHELF, self._shelf_on)

    def _save_shown(self, key: str, on: bool) -> None:
        prefs = load_prefs()
        prefs[key] = on
        save_prefs(prefs)
        self._fit_tree_top()

    def set_ui_size(self, name: str) -> None:
        """The panel's own UI size (on top of Houdini's scale), saved for this user."""
        if name not in UI_SIZES:
            return
        self._ui_size = name
        prefs = load_prefs()
        prefs[PREF_UI_SIZE] = name
        save_prefs(prefs)
        self.z = Sz(houdini_scale() * UI_SIZES[name])
        self._apply_size()


    def _icon_button(self, icon: str, tip: str, checkable: bool = False, color: str = TEXT_LABEL) -> QToolButton:
        """A button that says it with an icon (the Loader's fewer words): 28 px, flat, its hover / pressed /
        checked looks from the sheet; the tooltip names it and so does its accessible name (the part before ":")."""
        b = QToolButton()
        b.setProperty("flat", True)
        b.setProperty("iconflat", True)
        b.setCheckable(checkable)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        b.setToolTip(tip)
        b.setAccessibleName(tip.split(":")[0].strip())
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        self._icon(b, icon, color, 16)
        b.setFixedSize(self.z.px(28), self.z.px(28))
        self._icon_buttons.append(b)
        return b

    def _icon(self, widget, name: str, color: str = TEXT_LABEL, size: int = 16):
        self._icons.append((widget, name, color, size))
        widget.setIcon(K._crisp_icon(name, self.z.px(size), color))
        widget.setIconSize(QSize(self.z.px(size), self.z.px(size)))
        return widget

    def _recolor_icon(self, widget, color: str) -> None:
        """A registered icon in another colour, kept when the UI size changes."""
        for i, (w, name, _c, size) in enumerate(self._icons):
            if w is widget:
                self._icons[i] = (w, name, color, size)
                widget.setIcon(K._crisp_icon(name, self.z.px(size), color))

    # =====================================================================
    # Build
    # =====================================================================

    def _build_top_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("TopBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 6, 10, 6)
        lay.setSpacing(8)
        self._top_lay = lay
        self._hda_label = QLabel()
        self._hda_label.setVisible(False)    # t212: the node row above carries the node's icon
        lay.addWidget(self._hda_label)
        self._overlays = {"scalp": False, "source": "off"}
        self._menu_bar = MB.build_menu_bar(self)
        lay.addWidget(self._menu_bar)
        self._node_label = _label("No node", "name")
        self._node_label.setMinimumWidth(1)
        self._node_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(self._node_label, stretch=1)
        self._asset_label = _label("", "meta")
        self._asset_label.setToolTip("Asset mode: the groom of the asset, published to 04_grooming")
        lay.addWidget(self._asset_label)
        self._shot_anim = _label("shot anim", "meta")   # states v03 (6): while Anim runs, beside the asset
        self._shot_anim.setToolTip("Anim: the hair follows the animated hair mesh wired into input 3 (Point Deform),"
                                   " as in the shot")
        self._shot_anim.setVisible(False)   # `_show_shot_anim`: Rest | Anim may be set before this exists
        lay.addWidget(self._shot_anim)
        # Settings: the artist's own choices, saved per user (font size, X-ray strength)
        self._xray_level = load_prefs().get("xray", config.XRAY_DEFAULT)
        if self._xray_level not in config.XRAY_LEVELS:
            self._xray_level = config.XRAY_DEFAULT
        self._others_mode = load_prefs().get("others", config.OTHERS_DEFAULT)
        if self._others_mode not in config.OTHERS_MODES:
            self._others_mode = config.OTHERS_DEFAULT
        self._edit_xray = bool(load_prefs().get("edit_xray", False))
        self._measure_method = load_prefs().get("measure_method", config.MEASURE_DEFAULT)
        if self._measure_method not in config.MEASURE_METHODS:
            self._measure_method = config.MEASURE_DEFAULT
        self._top_view = QWidget()   # wide: the view controls (Display, Color by, Deform, Isolate, X-ray) go here
        tv = QHBoxLayout(self._top_view)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(0)
        self._top_view_lay = tv
        lay.addWidget(self._top_view)
        self._settings_btn = self._icon_button("settings", "Settings: font size, X-ray strength (saved for you),"
                                                           " node settings and undo cache")
        self._settings_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self._settings_btn)
        fonts = menu.addMenu("Font size")
        for name in UI_SIZES:
            act = fonts.addAction(name)
            act.setCheckable(True)
            act.triggered.connect(lambda _c=False, n=name: self.set_ui_size(n))
        fonts.aboutToShow.connect(lambda: [a.setChecked(a.text() == self._ui_size) for a in fonts.actions()])
        xray = menu.addMenu("X-ray (locks not being edited)")
        for name, alpha in config.XRAY_LEVELS.items():
            act = xray.addAction(name)
            act.setCheckable(True)
            act.triggered.connect(lambda _c=False, n=name: self.set_xray_level(n))
        xray.aboutToShow.connect(lambda: [a.setChecked(a.text() == self._xray_level) for a in xray.actions()])
        # the user's pick of the t164 sheet (2026-12-09): how the other locks are drawn while some are edited, and the
        # edited ones in X-ray
        others = menu.addMenu("Other locks while editing")
        for name in config.OTHERS_MODES:
            act = others.addAction(name)
            act.setCheckable(True)
            act.setToolTip(OTHERS_TIPS[name])
            act.triggered.connect(lambda _c=False, n=name: self.set_others_mode(n))
        others.addSeparator()
        exr = others.addAction("Edited locks in X-ray")
        exr.setCheckable(True)
        exr.setToolTip("Draw the locks you edit as a wire over everything, so they read inside the groom")
        exr.triggered.connect(lambda on: self.set_edit_xray(on))
        others.aboutToShow.connect(lambda: [a.setChecked(a.text() == self._others_mode or
                                                         (a is exr and self._edit_xray)) for a in others.actions()])
        # t165: how Measure reads a card (saved for this user; nothing changes until a Measure)
        measure = menu.addMenu("Measure locks by")
        measure.setToolTipsVisible(True)
        for key in config.MEASURE_METHODS:
            act = measure.addAction(config.MEASURE_LABELS[key])
            act.setCheckable(True)
            act.setData(key)
            act.setToolTip(MEASURE_TIPS[key])
            act.triggered.connect(lambda _c=False, k=key: self.set_measure_method(k))
        measure.aboutToShow.connect(lambda: [a.setChecked(a.data() == self._measure_method)
                                             for a in measure.actions()])
        menu.addSeparator()
        menu.addAction(_lucide_icon("sliders", self.z.px(15)), "Node settings and undo cache…").triggered.connect(
            lambda: self.show_settings(self._ask("settings_info") or {}))
        self._settings_btn.setMenu(menu)
        self._settings_menus = {"font": fonts, "xray": xray, "others": others, "measure": measure}
        self._settings_btn.setVisible(False)    # W1: File holds the settings now
        lay.addWidget(self._settings_btn)
        self._dock_btn = self._icon_button("panel-right", "Dock: put the panel in a Houdini pane tab (drag the tab out"
                                                          " to float it again)")
        self._dock_btn.clicked.connect(lambda: self._fire("dock"))
        self._dock_btn.setVisible(False)         # W1: File > Dock
        lay.addWidget(self._dock_btn)
        self._node_path = ""
        return bar

    def _build_node_row(self) -> QWidget:
        """t212 mockup B (the user's pick, 2026-12-14): the node the panel edits, as a row of its own above the
        menus: its icon and name (a click opens the node menu: every MONO Grooming node, Follow selection, Show in
        Network Editor), its network, and the Follow selection toggle at the right. Docked or floating alike."""
        row = QWidget()
        row.setObjectName("NodeRow")
        row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(8)
        self._node_row_lay = lay
        chip = QToolButton()
        chip.setObjectName("NodeChip")
        chip.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        chip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setText("No node")
        chip.setAccessibleName("Node")
        chip.setToolTip("The MONO Grooming node this panel edits: click for the others in the scene")
        chip.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        menu = self._menu(chip)     # no row tooltips: nothing is cut, and they covered the rows
        menu.aboutToShow.connect(lambda m=menu: NP.fill_node_menu(self, m, with_follow=False))
        chip.setMenu(menu)
        self._node_chip, self._node_menu = chip, menu
        lay.addWidget(chip)
        self._node_net = _label("", "meta")
        self._node_net.setMinimumWidth(1)
        self._node_net.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(self._node_net, 1)
        self._follow_btn = self._icon_button("mouse-pointer-click", NP.FOLLOW_TIP, checkable=True)
        self._follow_btn.setAccessibleName("Follow selection")
        self._follow_btn.setChecked(self.follow_selection())
        self._follow_btn.toggled.connect(lambda on: on != self.follow_selection() and self.set_follow_selection(on))
        lay.addWidget(self._follow_btn)
        self._show_follow()
        return row

    def _build_view_bar(self) -> QWidget:
        """What the viewport draws: changes nothing in the groom, so it sits apart from Detect / Publish."""
        bar = QWidget()
        bar.setObjectName("ViewBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._view_lay = QBoxLayout(QBoxLayout.Direction.LeftToRight, bar)
        self._view_lay.setContentsMargins(16, 6, 10, 6)   # W1 (defect 4): the top bar's left edge
        self._view_lay.setSpacing(6)
        self._view_box = QWidget()
        box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self._view_box)
        self._view_box_lay = box     # toggles under the combos when one line does not fit (`_fit_view_bar`)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        shown = QHBoxLayout()
        shown.setSpacing(6)
        self._display_combo = _Combo()
        for mode in config.DISPLAY_MODES:
            text = DISPLAY_LABELS[mode]
            if mode == "hair_preview":
                text = f"{text} ({int(config.PREVIEW_FRACTION * 100)}%)"
            self._display_combo.addItem(text, mode)
        self._display_combo.setToolTip(
            f"Display of every lock without its own (right click a row › Display). Hair preview:"
            f" {int(config.PREVIEW_FRACTION * 100)}% of the strands, at most {config.PREVIEW_MAX_STRANDS:,}."
            " A new node starts at Hair")
        self._display_combo.currentIndexChanged.connect(
            lambda _i: None if self._filling else self._fire("set_display", self._display_combo.currentData(), None))
        shown.addWidget(self._display_combo)
        self._color_combo = _Combo()
        for key, text in COLOR_BY_LABELS.items():
            self._color_combo.addItem(f"Color by {text.lower()}", key)
        self._color_combo.setToolTip("Viewport color of each lock: its own, or its group's")
        self._color_combo.currentIndexChanged.connect(
            lambda _i: None if self._filling else self._fire("set_display", None, self._color_combo.currentData()))
        shown.addWidget(self._color_combo)
        self._color_combo.setVisible(False)      # W1: Display > Color by (the combo stays the menu's model)
        for combo in (self._display_combo, self._color_combo):   # they give way first when narrow
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(7)
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        toggles = QHBoxLayout()
        toggles.setSpacing(2)
        self._deform_btn = MB.build_rest_anim(self)   # W1 (note 52, mockup A): Rest | Anim
        toggles.addWidget(self._deform_btn)
        toggles.addSpacing(6)
        self._isolate_btn = self._icon_button(
            "focus", "Isolate: show the selected locks or group alone (I). I on other locks isolates them instead;"
            " Esc or I again shows everything. Eyes stay as they are", checkable=True)
        self._isolate_btn.clicked.connect(lambda: self._fire("isolate"))
        toggles.addWidget(self._isolate_btn)
        self._xray_toggle = self._icon_button(
            "contrast", "X-ray (X): while you edit, the other locks are see-through bands so the selection stands out"
            " and edits stay quick. Off: every lock as real strands, to judge the selection inside the groom (edits"
            " slower). How see-through: Settings › X-ray", checkable=True, color=ACCENT)
        self._xray_toggle.setChecked(True)
        self._xray_toggle.clicked.connect(lambda _on: self._fire("xray"))
        toggles.addWidget(self._xray_toggle)
        BN.build_toggle(self, toggles)   # v0.4 W3 (mockup A): Bones beside Isolate / X-ray
        toggles.addSpacing(6)
        toggles.addWidget(SH.build_shade(self))   # t166 Quick shade: toggle, look popover, overlay chip
        self._view_groups = (shown, toggles)
        box.addLayout(shown, stretch=1)
        box.addSpacing(6)
        box.addLayout(toggles)
        self._view_lay.addWidget(self._view_box, stretch=1)
        self._view_bar = bar
        return bar

    def _build_tree(self) -> QWidget:
        side = QWidget()
        side.setObjectName("TreePane")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._tree_pane = side
        outer = QVBoxLayout(side)
        outer.setContentsMargins(8, 10, 0, 0)   # right 0: the tree's scroll bar sits at the pane's edge (the user's ask)
        outer.setSpacing(6)
        top = QWidget()
        lay = QVBoxLayout(top)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(6)
        outer.addWidget(top)
        lay.addWidget(SHL.build_shells(self))   # D2: hair shells, above LOCKS (mockup A of t185)
        self._count_label = _FitLabel("small")
        head = _TreeHead(_label("LOCKS", "caps"), self._count_label)
        head.tools_row.addWidget(ST.build_on_line(self))   # "adds to hair_bang, Guide", Solo off
        lay.addWidget(head)
        self._tree_head = head
        lay.addWidget(SF.build_shelf(self))     # t231 (mockup D): what can be added to the picked cell
        L.update_tree_tools(self, {})
        self._tree_top = top
        self._fit_tree_top()

        self._filter = QLineEdit()
        self._filter.setPlaceholderText("Filter: name, or new, check, hidden, edited, drawn, own, excluded")
        self._filter.setClearButtonEnabled(True)
        self._filter.addAction(_lucide_icon("search", 16, TEXT_META), QLineEdit.ActionPosition.LeadingPosition)
        self._filter.setToolTip("Shows the locks whose name holds the text. Words: new, check (match to check),"
                                " hidden, edited (shape edited), drawn, own (own settings), excluded, flipped")
        self._filter.textChanged.connect(lambda _t: self._apply_filter())
        find = QHBoxLayout()
        find.setContentsMargins(0, 0, 0, 0)
        find.setSpacing(4)
        find.addWidget(self._filter, 1)
        fold = self._icon_button("chevrons-down-up", "Collapse all: the groups and every open stack")
        fold.clicked.connect(lambda: ST.collapse_all(self))
        find.addWidget(fold)
        self._collapse_all = fold
        lay.addLayout(find)

        # New / to-check locks: one line with Confirm all, instead of a word on every row
        self._review = QWidget()
        self._review.setObjectName("Banner")
        self._review.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        r = QHBoxLayout(self._review)
        r.setContentsMargins(10, 4, 4, 4)
        self._review_label = _label("", "meta", TEXT_PRIMARY)
        self._review_label.setWordWrap(True)
        r.addWidget(self._review_label, stretch=1)
        confirm = QToolButton()
        confirm.setText("  Confirm all")
        confirm.setProperty("flat", True)
        confirm.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        confirm.setIcon(_lucide_icon("badge-check", 16, TEXT_PRIMARY))
        confirm.setToolTip("Accept every new and to-check lock as Detect locks matched it (one undo step)")
        confirm.clicked.connect(lambda: self._fire("confirm_all"))
        r.addWidget(confirm)
        self._review_btn = confirm
        self._review.setVisible(False)
        lay.addWidget(self._review)

        self._banner = QWidget()
        self._banner.setObjectName("Banner")
        self._banner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        b = QHBoxLayout(self._banner)
        b.setContentsMargins(10, 4, 4, 4)
        self._banner_label = _label("", "meta", TEXT_PRIMARY)
        self._banner_label.setWordWrap(True)
        b.addWidget(self._banner_label, stretch=1)
        show_all = QToolButton()
        show_all.setText("Show all  Esc")
        show_all.setProperty("flat", True)
        show_all.clicked.connect(lambda: self._fire("escape"))
        b.addWidget(show_all)
        self._banner_btn = show_all
        self._banner_texts = {"isolate": ""}
        self._banner.setVisible(False)
        lay.addWidget(self._banner)

        lay = outer
        names = QWidget()                     # v14: NAME / STRANDS over the columns (the tree's own header is off:
        names.setObjectName("TreeNames")      # Houdini's style paints it)
        nh = QHBoxLayout(names)
        nh.setContentsMargins(36, 2, 16, 2)
        nh.addWidget(_label("NAME", "caps"))
        nh.addStretch(1)
        self._strands_caps = _label("STRANDS", "caps")
        self._strands_caps.setToolTip("The strands each row grows, as last measured")
        nh.addWidget(self._strands_caps)
        self._tree_names = names
        lay.addWidget(names)
        tree = _LayerTree(self)
        tree.setColumnCount(COL_EYE + 1)
        tree.setHeaderHidden(True)
        tree.setUniformRowHeights(False)   # A5: lock rows 36, stack rows 30, masks 24
        # Lock names share their group's prefix (hair_back_01, hair_back_02 ...): cut them in the middle so
        # the number that tells them apart stays visible.
        tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        cells = _RowDelegate(tree)        # every cell, painted (the Loader's lesson, t74)
        tree.setItemDelegate(cells)
        for col in (COL_NAME, COL_STATUS, COL_EYE):
            tree.setItemDelegateForColumn(col, cells)
        tree.setAlternatingRowColors(False)
        tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tree.customContextMenuRequested.connect(self._row_menu)
        tree.itemSelectionChanged.connect(self._on_tree_selection)
        tree.itemClicked.connect(self._on_item_clicked)
        tree.setExpandsOnDoubleClick(True)
        # t174: the names' need follows what is unfolded (a deeper row needs more room)
        tree.itemExpanded.connect(self._refit_names)
        tree.itemCollapsed.connect(self._refit_names)
        header = tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COL_NAME, header.ResizeMode.Stretch)
        for col in (COL_STATUS, COL_EYE):
            header.setSectionResizeMode(col, header.ResizeMode.Fixed)
        header.moveSection(header.visualIndex(COL_EYE), 0)   # the eye at the left edge: every eye lines up
        tree.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed)   # F2 renames a layer
        tree.itemChanged.connect(self._on_item_renamed)
        self._tree = tree   # Del: `_LayerTree.keyPressEvent` -> `_delete_key` (t145)
        lay.addWidget(tree, stretch=1)
        # The selected layer's blend / opacity or D / opacity, UNDER the tree: above it, showing it on a click
        # pushed every row down and the row under the mouse moved (picking a density layer jumped, t74)
        self._row_bar_line = _line()   # the selected layer's values are not a row of the tree
        self._row_bar_line.setVisible(False)
        lay.addWidget(self._row_bar_line)
        bar = L.build_row_bar(self)
        bar.setContentsMargins(6, 4, 8, 4)
        lay.addWidget(bar)
        self._drop_label = _label("", "small", WARN)
        self._drop_label.setVisible(False)
        self._drop_label.setContentsMargins(0, 0, 8, 6)
        lay.addWidget(self._drop_label)
        return side

    def _fit_tree_top(self) -> None:
        """What shows over the tree: SHELLS while picked in Display or while the node holds a shell (never out of reach),
        the shelf with its "adds to ..." line while picked. The block takes its new height at once."""
        self._shells_box.setVisible(self._shells_on or bool(self._shell_rows.rows))
        self._shelf.setVisible(self._shelf_on)
        self._stack_on.setVisible(self._shelf_on)
        self._tree_head.fit()
        if not self._tree_pane.isVisible():
            return                   # not laid out yet: the first layout reads what shows
        for w in (self._stack_on.parentWidget(), self._tree_head.tools, self._tree_head, self._tree_top, self._tree_pane):
            lay = w.layout()
            if lay is not None:      # hidden widgets leave their old height until each level is laid out again
                lay.invalidate()
                lay.activate()

    def _build_properties(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll = scroll
        self._props_widget = QWidget()
        self._props_widget.setObjectName("PropsPane")
        self._props_widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._props_lay = QVBoxLayout(self._props_widget)
        self._props_lay.setContentsMargins(22, 16, 18, 16)
        self._props_lay.setSpacing(0)
        scroll.setWidget(self._props_widget)
        return scroll

    def _build_action_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("ActionBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(14, 8, 14, 10)
        outer.setSpacing(8)
        # Loading: what is being cooked and a moving bar, shown only when the cook outlasts BUSY_DELAY_MS
        # (Houdini handles Qt events mid-cook, so the timer fires and the bar moves during the cook)
        self._busy = QWidget()
        busy_lay = QHBoxLayout(self._busy)
        busy_lay.setContentsMargins(0, 0, 0, 0)
        busy_lay.setSpacing(10)
        self._busy_label = _label("", "meta", TEXT_PRIMARY)
        busy_lay.addWidget(self._busy_label)
        self._busy_bar = QProgressBar()
        self._busy_bar.setRange(0, 0)
        self._busy_bar.setTextVisible(False)
        self._busy_bar.setFixedHeight(4)
        self._busy_bar.setStyleSheet(f"QProgressBar {{ background: {BG_RAISED}; border: none; border-radius: 1px; }}"
                                     f" QProgressBar::chunk {{ background: {ACCENT}; border-radius: 1px; }}")
        busy_lay.addWidget(self._busy_bar, stretch=1)
        self._busy.setVisible(False)
        self._busy_text = ""
        self._busy_timer = QTimer(self)
        self._busy_timer.setSingleShot(True)
        self._busy_timer.timeout.connect(self._show_busy)
        outer.addWidget(self._busy)
        self._message_label = _ResultLabel()
        self._message_label.setProperty("role", "meta")
        self._message_label.on_width = self._fit_message
        self._message_label.setWordWrap(True)
        self._message_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._message_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._action_outer = outer
        outer.addWidget(self._message_label)
        # t151: no hair mesh wired, one line why Detect locks is off (it stays until a mesh is wired)
        self._no_hair_label = _label("", "meta")
        self._no_hair_label.setWordWrap(True)
        self._no_hair_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._no_hair_label.setVisible(False)
        outer.addWidget(self._no_hair_label)

        # Two groups that sit on one line, or one above the other when the panel is narrow
        self._action_lay = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._action_lay.setSpacing(8)
        groom = QHBoxLayout()
        groom.setSpacing(8)
        self._detect_btn = self._icon_button("scan-search", "Detect locks: find the locks in the hair mesh again; each"
                                             " keeps its id and settings by name, then root position, then shape")
        self._detect_btn.clicked.connect(lambda: self._fire("detect"))
        groom.addWidget(self._detect_btn)
        self._detect_btn.setText("Detect locks")   # v14: words beside the icon (icon only when tight)
        self._split_btn = self._icon_button("layout-grid", "Update regions: give each lock its growth region on the skin"
                                            " again. Regions stay as they are until you update them, so an edit never"
                                            " moves another lock's hair")
        self._split_btn.clicked.connect(lambda: self._fire("split_regions"))
        groom.addWidget(self._split_btn)
        self._split_btn.setText("Update regions")
        for b in (self._detect_btn, self._split_btn):
            self._icon_buttons.remove(b)       # sized by `_footer_words`, not as a 28 px icon
            b.setObjectName("FootButton")
            b.setProperty("flat", False)
            b.setProperty("iconflat", False)
        self._stale = QLabel()
        self._stale.setToolTip("Regions out of date: locks were added, moved, flipped or excluded since the last"
                               " update. Update regions to grow each from its own skin area")
        self._stale.setVisible(False)
        groom.addWidget(self._stale)
        self._stale_text = _label("Regions out of date", "small", WARN)
        self._stale_text.setVisible(False)
        groom.addWidget(self._stale_text)
        self._groom_lay = groom
        groom.addStretch(1)     # holds the buttons left while the result line is not on their row
        publish = QHBoxLayout()
        publish.setSpacing(8)
        self._last_pub = _label("", "small")    # v14: "Last published v003"
        self._last_pub.setVisible(False)
        publish.addWidget(self._last_pub)
        self._version_edit = QLineEdit()
        self._version_edit.setPlaceholderText("Version")
        self._version_edit.setToolTip("Publish version (vNNN)")
        publish.addWidget(self._version_edit)
        self._publish_btn = QPushButton("  Publish")
        self._publish_btn.setObjectName("Publish")
        self._icon(self._publish_btn, "upload", "#ffffff")
        self._publish_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._publish_btn.setToolTip("04_grooming/publish/vNNN/char_<name>_grooming_publish.usd: every lock,"
                                     " hidden or not; never overwrites")
        self._publish_btn.clicked.connect(lambda: self._fire("publish", self._version_edit.text()))
        self._in_shot_btn = QPushButton("  Open in Shot")      # in Publish's place on a shot's node
        self._in_shot_btn.setObjectName("Publish")
        self._icon(self._in_shot_btn, "film", "#ffffff")
        self._in_shot_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._in_shot_btn.clicked.connect(lambda: self._fire("open_in_shot"))
        self._in_shot_btn.setVisible(False)
        self._version_edit.textChanged.connect(lambda _t: self._publish_words())
        publish.addWidget(self._publish_btn)
        publish.addWidget(self._in_shot_btn)
        self._action_lay.addLayout(groom, stretch=1)
        self._action_lay.addLayout(publish)
        outer.addLayout(self._action_lay)

        self._warning = QWidget()
        w = QHBoxLayout(self._warning)
        w.setContentsMargins(0, 0, 0, 0)
        w.setSpacing(8)
        w.addStretch(1)
        self._warning_icon = QLabel()
        w.addWidget(self._warning_icon, alignment=Qt.AlignmentFlag.AlignTop)
        self._warning_label = _label("", "meta", WARN)
        self._warning_label.setWordWrap(True)
        self._warning_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        w.addWidget(self._warning_label, stretch=3)
        self._warning.setVisible(False)
        outer.addWidget(self._warning)
        BN.build_strip(self, outer)   # v0.4 W3: Rename bones' warning, the review strip before Publish
        return bar

    # =====================================================================
    # Narrow (docked) or wide
    # =====================================================================

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if SHT.page(self) == "shot":
            self._shot_page.relayout()
        self._apply_layout()
        self._fit_view_bar()
        self._fit_tree()
        QTimer.singleShot(0, self._after_resize)

    def _fit_view_bar(self) -> None:
        """The narrow view bar on one line while Display, Color by and the toggles fit at their minimum; else the
        toggles go under the combos (t97 nit 8: docked at 540 px at UI 1.5, under the panel's 566 px minimum, Qt
        laid the Deform toggle over Color by)."""
        box = getattr(self, "_view_box_lay", None)
        if box is None:
            return
        shown, toggles = self._view_groups
        margins = self._view_lay.contentsMargins()
        need = (shown.minimumSize().width() + toggles.minimumSize().width() + box.spacing() * 2 + 6
                + margins.left() + margins.right())
        wrap = bool(self._narrow) and self.width() < need
        want = QBoxLayout.Direction.TopToBottom if wrap else QBoxLayout.Direction.LeftToRight
        if box.direction() != want:
            box.setDirection(want)
            box.setAlignment(toggles, Qt.AlignmentFlag.AlignLeft if wrap else Qt.AlignmentFlag(0))

    COMPACT_PX = 540   # Properties narrower than this (x scale): setting rows and stat cells go compact
    COMPACT_BELOW_PX = 594   # the same for All locks / a group: whole rows with the levels-below column ask for 591

    def _compact(self) -> bool:
        below = any(s.get("below") is not None for s in self._props.get("settings") or [])
        need = self.COMPACT_BELOW_PX if below else self.COMPACT_PX
        return bool(self._narrow) or self._scroll.viewport().width() < self.z.px(need)

    def _after_resize(self) -> None:
        if not self.is_alive():
            return
        # again once the body is laid out: right after a stacked -> side by side switch the splitter still had
        # its old size and spread the tree to another width than a window opened at this size (t75 recheck)
        self._fit_tree()
        self._fit_status()
        self._fit_message()
        compact = self._compact()
        if compact != getattr(self, "_was_compact", None):
            self._was_compact = compact
            if self._props and not self._settings_open:
                self.show_properties(self._props)

    def _status_words(self) -> int:
        """The status column's width for its widest words (no cap): from the rows, not from the column as it is
        now, so the tree's width rule does not depend on what the last layout left (t75 recheck)."""
        cells = self._tree.itemDelegateForColumn(COL_STATUS)
        if not isinstance(cells, _RowDelegate):
            return self._tree.header().sectionSize(COL_STATUS)
        return max((cells.status_width(item.data(COL_NAME, ROLE_ROW) or {}) for item in self._rows.values()),
                   default=0)

    def _name_need(self) -> int:
        """The name column's width for the longest lock / group name as painted (indentation, cells, text). Stack
        rows (effects, layers) do not count: their names elide at the end when they must (t174, lead 105)."""
        z, tree = self.z, self._tree
        best, todo = 0, [(tree.topLevelItem(i), 1) for i in range(tree.topLevelItemCount())]
        while todo:
            item, depth = todo.pop()
            row = item.data(COL_NAME, ROLE_ROW) or {}
            if not item.isHidden() and row.get("kind") in (SEL_LOCKS, SEL_GROUP, SEL_DEFAULTS):
                text = QFontMetrics(item.font(COL_NAME)).horizontalAdvance(item.text(COL_NAME))
                icon = ST.cells_width(z, row) if row.get("kind") in ST.CELL_ROW_KINDS else z.px(16 + 12)
                best = max(best, depth * tree.indentation() + icon + text + z.px(10))
                if item.isExpanded():
                    todo += [(item.child(k), depth + 1) for k in range(item.childCount())]
        return best

    def _refit_names(self, _item=None) -> None:
        """A row folded or opened: the names' need may change; once, after Qt has laid the rows out."""
        if not getattr(self, "_refit_due", False):
            self._refit_due = True
            QTimer.singleShot(0, self, self._refit_now)   # tied to the panel: dropped with it

    def _refit_now(self) -> None:
        self._refit_due = False
        if self.is_alive():
            self._fit_status()

    def _fit_status(self) -> None:
        """The status column: one width for the whole tree (so the vertical separators stand straight, the user's
        ask 2026-11-19). t174 (lead 105): the names first. The column takes its widest words when the longest name
        still fits beside them, else what the names leave, never under the widest count; a word that does not fit
        is left out whole (the row's tooltip lists it)."""
        tree, z = self._tree, self.z
        cells = tree.itemDelegateForColumn(COL_STATUS)
        if not isinstance(cells, _RowDelegate):
            return
        widest = self._status_words()
        floor = max((cells.count_width(row) for row in (item.data(COL_NAME, ROLE_ROW) or {} for item in
                                                       self._rows.values())
                     if row.get("kind") in (SEL_LOCKS, SEL_GROUP, SEL_DEFAULTS)), default=0)
        room = max(tree.viewport().width(), 1) - tree.header().sectionSize(COL_EYE)
        width = min(widest, max(floor, room - self._name_need()))
        tree.header().resizeSection(COL_STATUS, max(z.px(24), width))

    def _fit_message(self) -> None:
        """Two lines at most (the Loader's result line): longer text ends in "…", the whole of it in the tooltip."""
        label, text = self._message_label, self._message_full
        width = label.width()
        metrics = label.fontMetrics()
        if not text or width < 20:
            label.setText(text)
            return
        two = metrics.lineSpacing() * 2

        def fits(t: str) -> bool:
            return metrics.boundingRect(QRect(0, 0, width, 10000), int(Qt.TextFlag.TextWordWrap), t).height() <= two

        shown, room = text, int(width * 1.9)
        while not fits(shown) and room > 20:   # wrapping breaks lines early: shrink until two lines hold it
            shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, room)
            room = int(room * 0.92)
        label.setText(shown)
        label.setToolTip(text if shown != text else "")
        label.setMaximumHeight(metrics.lineSpacing() * 2 + 4)

    def _apply_layout(self) -> None:
        """Below NARROW_PX the tree sits above the settings, and the view and action bars wrap. Below TIGHT_PX
        (A5 look B) the tree's counts and words go to the tooltip, levels indent TIGHT_INDENT px, the last menus sit
        behind "…" and the asset name hides."""
        z = self.z
        # layout width = px / Houdini's scale (not the panel's font size): 320 at 1, 480 px at UI 1.5
        tight = self.width() < TIGHT_PX * z.scale / UI_SIZES.get(self._ui_size, 1.0)
        if tight != getattr(self, "_tight", None):
            self._tight = tight
            self._tree.setIndentation(z.px(TIGHT_INDENT if tight else 14))
            MB.set_tight(self, tight)
            if self._tree_rows:
                self.show_tree(self._tree_rows)
            if self._props and not self._settings_open:   # the effect editor's rows put their name above
                self.show_properties(self._props)
            # the version field and Publish under the icons: on one line they asked 399 px at UI 1.5 (t128)
            self._action_lay.setDirection(QBoxLayout.Direction.TopToBottom if tight else
                                          QBoxLayout.Direction.LeftToRight)
        self._footer_words()
        narrow = self.width() < z.px(NARROW_PX)
        if narrow == self._narrow:
            self._asset_label.setVisible(self.width() >= z.px(1000) and not tight)
            self._show_shot_anim()
            return
        self._narrow = narrow
        self._body.setOrientation(Qt.Orientation.Vertical if narrow else Qt.Orientation.Horizontal)
        self._left_col.setMinimumWidth(0 if narrow else z.px(300))
        # the view controls: their own bar when narrow, the top bar when wide (t74 "C": Properties then run from
        # the top bar to the action bar)
        (self._view_lay if narrow else self._top_view_lay).addWidget(self._view_box, 1 if narrow else 0)
        self._view_bar.setVisible(narrow)
        self._view_line.setVisible(narrow)
        # the result line: above the buttons when narrow, beside the icons when wide
        if narrow:
            self._action_outer.insertWidget(1, self._message_label)
        else:
            self._groom_lay.insertWidget(self._groom_lay.indexOf(self._stale_text) + 1, self._message_label, 1)
        # W8 L4: beside the icons the line takes all the free width; the stretch after it would take half
        self._groom_lay.setStretch(self._groom_lay.count() - 1, 1 if narrow else 0)
        w, h = max(self.width(), 1), max(self.height(), 1)    # the body's own size is not laid out yet
        tree_w = self._tree_width(w)
        self._body.setSizes([int(h * 0.45), int(h * 0.55)] if narrow else [tree_w, max(w - tree_w, 1)])
        self._view_lay.setDirection(QBoxLayout.Direction.LeftToRight)
        self._action_lay.setDirection(QBoxLayout.Direction.TopToBottom if self._tight else   # tight: Publish under
                                      QBoxLayout.Direction.LeftToRight)
        self._props_lay.setContentsMargins(z.px(14 if narrow else 22), z.px(14), z.px(12 if narrow else 18), z.px(14))
        self._asset_label.setVisible(self.width() >= z.px(1000) and not tight)   # the view controls get the room first
        self._show_shot_anim()
        self._show_node_label()
        SP.relayout(self)   # the Tool bar's words, the strip
        BN.relayout(self)   # v0.4 W3: the review strip's buttons
        SHL.relayout(self)  # D2: a picked cap's properties only while wide
        if getattr(self, "_fx_data", None) and self._fx_data[1]:
            E.show_effects(self, *self._fx_data)   # rows compact when narrow
        if self._props:
            self.show_properties(self._props)   # stat cells and setting rows in their narrow / wide sizes

    def _build_node_error(self) -> QWidget:
        """states v03 (5): the panel's body when the node can no longer be read: what happened, what stays, the one
        way on (Show the node again). The tree and the settings come back once it reads."""
        z = self.z
        card = QWidget()
        card.setObjectName("NodeError")
        v = QVBoxLayout(card)
        v.setContentsMargins(z.px(22), z.px(22), z.px(22), z.px(22))
        v.setSpacing(z.px(10))
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(_lucide_pixmap("circle-alert", z.px(18), TEXT_ERROR))
        head.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        self._node_error_title = _label("", "title", TEXT_ERROR)
        self._node_error_title.setWordWrap(True)
        head.addWidget(self._node_error_title, 1)
        v.addLayout(head)
        self._node_error_text = _label("", "body", TEXT_LABEL)
        self._node_error_text.setWordWrap(True)
        v.addWidget(self._node_error_text)
        again = QToolButton()
        again.setText("Show the node again")
        again.setIcon(_lucide_icon("refresh", z.px(16), TEXT_PRIMARY))
        again.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        again.setMinimumHeight(max(24, z.px(30)))
        again.setToolTip("Read the node again (after fixing its inputs)")
        again.clicked.connect(lambda: self._fire("show_node_again"))
        v.addWidget(again, 0, Qt.AlignmentFlag.AlignLeft)
        v.addStretch(1)
        card.setVisible(False)
        return card

    SHOT_ANIM_PX = 1000  # states v03 (6): "shot anim" from this panel width (x scale); narrower the menus keep the room

    def _show_shot_anim(self) -> None:
        on = bool(getattr(self, "_deform", (False, False))[1])
        self._shot_anim.setVisible(on and self.width() >= self.z.px(self.SHOT_ANIM_PX))

    def set_node_error(self, title: str, text: str = "") -> None:
        """states v03 (5): the error takes the body ("" gives the body back)."""
        self._node_error_title.setText(title)
        self._node_error_text.setText(text)
        self._node_error.setVisible(bool(title))
        self._body.setVisible(not title)

    def _tree_width(self, width: int, share: bool = True) -> int:
        """The tree pane's width beside the settings: TREE_SHARE of the window, wider for the longest name (a
        300 px pane cut hair_back_01 to "ha…01" while the settings had 400 px to spare), at most half the window,
        and never so wide that the settings scroll sideways. The head does not widen it: its tools go to a row
        of their own when the count would not fit beside them (`_TreeHead`)."""
        z, tree = self.z, self._tree
        best, todo = 0, [(tree.topLevelItem(i), 1) for i in range(tree.topLevelItemCount())]
        while todo:
            item, depth = todo.pop()
            text = QFontMetrics(item.font(COL_NAME)).horizontalAdvance(item.text(COL_NAME))
            row = item.data(COL_NAME, ROLE_ROW) or {}
            icon = ST.cells_width(z, row) if row.get("kind") in ST.CELL_ROW_KINDS else z.px(16 + 12)   # A5: two cells
            if row.get("kind") in ST.CELL_ROW_KINDS:
                icon += max(24, z.px(ST.PLUS_PX)) + z.px(6)      # its + (t231) never cuts the name
            best = max(best, depth * tree.indentation() + icon + text)
            todo += [(item.child(k), depth + 1) for k in range(item.childCount())]
        header = tree.header()
        best += max(z.px(24), self._status_words()) + header.sectionSize(COL_EYE)
        best += tree.verticalScrollBar().sizeHint().width() + 16 + z.px(8)   # the pane's margins
        # Fixed numbers for Properties, not their minimum as laid out now (it changed with their compact state, so a
        # window opened at a width and one resized to it got other trees, t75 recheck): the TREE_SHARE only takes
        # what Properties do not need for whole rows (COMPACT_PX); the names may take more, down to 430 px of
        # Properties (compact rows). The head never widens the tree: its tools wrap (`_TreeHead`).
        bar, gap = self._scroll.verticalScrollBar().sizeHint().width(), self._body.handleWidth() + 4
        room_whole = width - z.px(self.COMPACT_PX) - bar - gap
        room = width - z.px(430) - bar - gap
        tree_w = min(best, width // 2, room)
        if share:
            tree_w = max(tree_w, min(int(width * TREE_SHARE), width // 2, room_whole))
        return max(tree_w, min(z.px(260), room), 1)

    def _fit_tree(self) -> None:
        """Rows changed or the window resized: the tree takes its width (`_tree_width`) while the user has not
        dragged the divider; after that it only widens when a name no longer fits (never narrows what they set)."""
        if self._narrow is not False:
            return
        sizes = self._body.sizes()
        want = self._tree_width(max(self.width(), 1), share=not self._tree_user)
        if len(sizes) == 2 and (sizes[0] < want or (not self._tree_user and sizes[0] != want)):
            self._body.setSizes([want, max(sum(sizes) - want, 1)])

    def _button(self, text: str, icon: str, tip: str) -> QPushButton:
        btn = QPushButton(text)
        self._icon(btn, icon)
        btn.setToolTip(tip)
        return btn

    # =====================================================================
    # Callbacks (controller)
    # =====================================================================

    def on(self, event: str, callback: Callable[..., Any]) -> None:
        """
        select(kind, ids), set_value(key, value), reset_value(key), set_visible(kind, ids, on),
        set_row_display(kind, ids, mode), set_group_color(gid, rgb), confirm(ids),
        reassign_orphan(orphan_id, lock_id), delete_orphan(orphan_id), detect(), split_regions(),
        set_display(mode, color_by), publish(version), isolate(), isolate_off(), escape(), xray(),
        set_xray(level), confirm_all(), set_root_flip(ids, on), set_excluded(ids, on), undo(), redo(),
        can_drop(dragged, target, where) -> plan | reason, drop(dragged, target, where),
        poll(), refresh(), dock()
        """
        self._callbacks[event] = callback

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if getattr(self, "_closed", False):   # closed, then shown again by the shelf tool
            self._closed = False
            if self._timer is not None and getattr(self, "_poll_ms", None):
                self._timer.start(self._poll_ms)
        self._fire("shown")

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._fire("hidden")   # the viewport draws every lock in its colour again

    # Docked in Houdini, a press anywhere in the panel ends with Houdini's own setFocus on the panel's root widget
    # (its "QT_Feel"), a few ms after Qt gave the clicked widget the focus. The root takes no key itself, so Qt
    # passed F2, typed names and Del on to its parent, Houdini's viewer pane, and its hotkeys ran ("Set Keys on All
    # Channels", t128 A5 GUI p12). The root hands its keys to the widget that had the focus last (the tree after a
    # row click). It never moves the focus back itself: done on the press, that left a real drag of a stack row
    # hanging (the same GUI run, p05). The child's own `event` is called, not `sendEvent`: Qt passes a key the child
    # does not take on to its parents, back to this root, which forwarded it again (083's rerun: an Alt looped
    # 4,000 times in a millisecond, and the Esc of a Section drag never reached the tool).
    _KEY_EVENTS = (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress, QEvent.Type.KeyRelease)

    def _note_focus(self, _old, new) -> None:
        try:
            if new is not None and new is not self and self.isAncestorOf(new):
                self._child_focus = (new, time.perf_counter())
        except RuntimeError:     # this panel's C++ object is gone
            pass

    def _key_target(self) -> QWidget | None:
        w = self._child_focus[0]
        try:
            if w is not None and QApplication.focusWidget() is self and w.isVisible() and self.isAncestorOf(w):
                return w
        except RuntimeError:     # the widget was deleted meanwhile
            pass
        return None

    def event(self, event) -> bool:  # noqa: D401
        if event.type() in self._KEY_EVENTS:
            w = self._key_target()
            if w is not None:
                w.event(event)                   # no propagation: see the note above
                if event.type() == QEvent.Type.ShortcutOverride:
                    return event.isAccepted()    # not taken: the panel's own shortcuts (Ctrl+Z ...) still run
                return True                      # never on to Houdini's pane
        return super().event(event)

    # v0.4 F5 / F6: the Shot page (ui_shot); shot_page.ShotPageMixin calls these
    def set_page(self, key: str) -> None:
        SHT.set_page(self, key)

    def show_shot(self, data: dict) -> None:
        SHT.show_shot(self, data)

    def show_shot_selection(self, data: dict) -> None:
        self._shot_page.show_selection(data)

    def shot_message(self, text: str, kind: str = "") -> None:
        self._shot_page.say(text, kind)

    def shot_results(self, lines: list[dict]) -> None:
        self._shot_page.show_results(lines)

    def shot_running(self, on: bool) -> None:
        self._shot_page.running(on)

    def shot_progress(self, share: float, text: str, side: str = "") -> bool:
        return self._shot_page.progress(share, text, side)

    def background(self, work: Callable[[], Any], done: Callable[[Any, Any], None]) -> None:
        SHT.background(self, work, done)

    def _fire(self, event: str, *args, **kwargs) -> None:
        if not SHT.lets_through(self, event):
            return
        cb = self._callbacks.get(event)
        if cb is not None:
            cb(*args, **kwargs)

    def _ask(self, event: str, *args) -> Any:
        cb = self._callbacks.get(event)
        return cb(*args) if cb is not None else None

    def is_alive(self) -> bool:
        """False once the window was closed or its C++ object deleted: a poll queued before that (hdefereval)
        must not touch its widgets (t71 defect 7)."""
        if getattr(self, "_closed", False):
            return False
        try:
            import shiboken6
            return bool(shiboken6.isValid(self))
        except Exception:
            return True

    def closeEvent(self, event) -> None:  # noqa: N802
        self._closed = True
        if self._timer is not None:
            self._timer.stop()
        super().closeEvent(event)

    def start_polling(self, ms: int) -> None:
        """Read the viewport selection and the node's data while the panel is up (no Houdini callback)."""
        self._poll_ms = ms
        if self._timer is None:
            self._timer = QTimer(self)
            self._timer.timeout.connect(lambda: self._fire("poll") if self.isVisible() else None)
        self._timer.start(ms)

    def poll_soon(self) -> None:
        """t199 P3: the timer's poll once more, as soon as Qt is back in its event loop (a viewer state's write: its
        handler still reads the node and its record after the write), not at the timer's next tick. The same call
        and the same check as the timer's; nothing while the panel does not poll."""
        if self._timer is None or not self._timer.isActive():
            return
        QTimer.singleShot(0, self, lambda: self._fire("poll") if self.isVisible() else None)

    # =====================================================================
    # What the controller shows
    # =====================================================================

    def show_node(self, path: str, asset: str) -> None:
        self._node_path = path
        self._show_node_label()
        self._node_label.setToolTip(path)
        name, network = NP.split_path(path) if path else ("No node", "")
        self._node_chip.setText(name)
        self._node_chip.setToolTip((f"{path}: " if path else "") + "click for the MONO Grooming nodes in the scene")
        self._node_net.setText(network)
        self._node_net.setToolTip(path)
        self._asset_label.setText(asset or "")
        self.setWindowTitle(f"{config.WINDOW_TITLE}: {path}" if path else config.WINDOW_TITLE)

    def _show_node_label(self) -> None:
        """No path on the bar (the user, note 63): "No node" only when none is open. The label keeps its stretch,
        so the view controls stay right; the path is in its tooltip and the window title."""
        self._node_label.setText("")    # t212: the node row says the node, or "No node"

    def show_shells(self, rows: list[dict], props=None, strip=None) -> None:
        SHL.show_shells(self, rows, props, strip)

    def show_tree(self, rows: list[dict]) -> None:
        # t147 (the user's "the panel flickers on every edit"): rows the tree already shows are left as they are, so
        # an edit that changes no row (a setting's value) clears nothing, loses no hover and sets no scroll again.
        # _tree_dirty: the items were changed in place since (a rename typed in the tree, show_guides)
        built = (self.z.scale, self._narrow)
        if (self._rows and rows == self._tree_rows and built == getattr(self, "_tree_built", None)
                and getattr(self, "_open_key", None) is None and not getattr(self, "_tree_dirty", False)):
            return
        if (self._rows and built == getattr(self, "_tree_built", None) and not getattr(self, "_tree_dirty", False)
                and self._update_in_place(rows)):
            return
        self._tree_built, self._tree_dirty = built, False
        self._filling = True
        self._tree_rows = rows
        expanded = {key for key, item in self._rows.items() if item.isExpanded()}
        self._collapsed = {key for key, item in self._rows.items() if not item.isExpanded()}
        first = not self._rows
        scroll = self._tree.verticalScrollBar().value()
        current = self._tree.currentItem()
        current_key = next((k for k, it in self._rows.items() if it is current), None) if current is not None else None
        self._tree.forget_hover()
        self._tree.clear()
        self._rows = {}
        locks = 0
        root = None   # All locks: the defaults, and the level every group inherits from, so it holds them
        for row in rows:
            item = self._make_item(row)
            ST.add_stack(self, item, row, self._collapsed)   # A5: the picked cell's stack (Skin layers / Guide effects)
            if row["kind"] == SEL_DEFAULTS:
                root = item
                self._tree.addTopLevelItem(item)
            elif row["kind"] == SEL_GROUP and root is not None and not row.get("deleted"):
                root.addChild(item)
            else:
                self._tree.addTopLevelItem(item)
            for child in row.get("children", []):
                child_item = self._make_item(child, parent=row)
                item.addChild(child_item)
                ST.add_stack(self, child_item, child, self._collapsed)
                locks += child["kind"] == SEL_LOCKS and not row.get("deleted")   # t147: Deleted locks apart
            key = (row["kind"], row["id"])
            item.setExpanded(first or key in expanded or row["kind"] == SEL_DEFAULTS and key not in self._collapsed)
        L.expand_layers(self, self._collapsed)
        opened = getattr(self, "_open_key", None)
        self._open_key = None
        for key, it in self._rows.items():   # A5: a lock's stack opens by its chevron or a pick, not by itself
            if key[0] == SEL_LOCKS and it.childCount():
                it.setExpanded(key in expanded or key == opened)
        ST.expand_stacks(self, self._collapsed, opened)
        ST.show_target(self, rows)
        groups = sum(r["kind"] == SEL_GROUP and not r.get("deleted") for r in rows)
        self._count_label.set_forms(f"{locks} locks, {groups} groups", f"{locks} locks")
        E.set_counts(self, locks=locks)
        self._tree_head.fit()   # the count changed: one row or two
        self._apply_filter()
        if current_key in self._rows:   # the Loader's _restore_tree_state: the current row too
            from PySide6.QtCore import QItemSelectionModel
            self._tree.setCurrentItem(self._rows[current_key], COL_NAME, QItemSelectionModel.SelectionFlag.NoUpdate)
        self._tree.verticalScrollBar().setValue(scroll)
        self._filling = False
        self._fit_tree()
        self._fit_status()

        def again() -> None:   # once the rows are laid out: a rebuild that changes the rows lands a few off
            if self.is_alive() and not self._filling:
                self._tree.verticalScrollBar().setValue(scroll)
        QTimer.singleShot(0, again)

    # what a row's stack (its children under it: Skin layers / Guide effects, ui_stack.add_stack) is made from
    _STACK_FIELDS = ("layers", "guide", "cell", "cell_cur")
    _DERIVED = ("eye_does", "dimmed")                       # written into a row by `_fill_item`
    _NOT_COMPARED = ("children",) + _DERIVED

    @staticmethod
    def _tree_shape(rows: list[dict]) -> list:
        """The rows' keys in order with where each sits (top level, under All locks, under its row): what a rebuild
        would make of them, apart from what each row shows."""
        out, root = [], False
        for row in rows:
            kind = row["kind"]
            nested = kind == SEL_GROUP and root and not row.get("deleted")
            root = root or kind == SEL_DEFAULTS
            out.append((kind, row["id"], nested, tuple((c["kind"], c["id"]) for c in row.get("children", []))))
        return out

    def _holds_rows(self, item) -> bool:
        """Whether a row's item holds other rows of the tree (not only its stack)."""
        for k in range(item.childCount()):
            r = item.child(k).data(COL_NAME, ROLE_ROW) or {}
            if r.get("kind") in (SEL_GROUP, SEL_LOCKS, SEL_ORPHAN, SEL_DEFAULTS, ORPHANS_ROW):
                return True
        return False

    def _update_in_place(self, rows: list[dict]) -> bool:
        """t201 P4: the same rows in the same places (an eye, a setting's counts, a cell picked): the rows that changed
        are filled again on their own items, and a lock row whose stack changed gets that stack again; every other
        item stays, so Qt's pressed row, Shift anchor, hover and editor stay too (a rebuild reset them: a press whose
        pick rebuilt gave no click on its release, t110 p05). The tree ends as a rebuild would leave it. False: the
        rows moved, came or went, or a row holding other rows changed its stack; the caller builds again."""
        old_rows = self._tree_rows
        if self._tree_shape(rows) != self._tree_shape(old_rows):
            return False
        pairs = []      # (key, new row, restack) of every row that changed
        stale = []      # (key, new row) of a row whose own fields stayed and a row under it changed
        for row, old in zip(rows, old_rows):
            for r, o in [(row, old)] + list(zip(row.get("children", []), old.get("children", []))):
                key = (r["kind"], r["id"])
                if key not in self._rows:
                    return False
                a = {k: v for k, v in r.items() if k not in self._NOT_COMPARED}
                b = {k: v for k, v in o.items() if k not in self._NOT_COMPARED}
                if a != b:
                    restack = any(a.get(f) != b.get(f) for f in self._STACK_FIELDS)
                    if restack and (r.get("children") or self._holds_rows(self._rows[key])):
                        return False    # its stack sits before the rows under it (All locks' groups): built again
                    pairs.append((key, r, restack))
                elif r is row:
                    stale.append((key, r))  # its own fields stayed: its ROLE_ROW takes the new dict (children too)
        self._filling = True
        self._tree_rows = rows
        expanded = {key for key, item in self._rows.items() if item.isExpanded()}
        self._collapsed = {key for key, item in self._rows.items() if not item.isExpanded()}
        scroll = self._tree.verticalScrollBar().value()
        current = self._tree.currentItem()
        current_key = next((k for k, it in self._rows.items() if it is current), None) if current is not None else None
        cells = self._tree.itemDelegateForColumn(COL_STATUS)
        refit = not isinstance(cells, _RowDelegate) or bool(self._filter.text().strip()) \
            or getattr(self, "_open_key", None) is not None
        for key, row in stale:
            kept = self._rows[key].data(COL_NAME, ROLE_ROW) or {}
            for k in self._DERIVED:         # what `_fill_item` wrote from the same fields
                if k in kept:
                    row[k] = kept[k]
            self._rows[key].setData(COL_NAME, ROLE_ROW, row)
        for key, row, restack in pairs:
            item = self._rows[key]
            before = None if refit else self._row_widths(cells, item)
            self._fill_item(item, row)
            refit = refit or restack or before != self._row_widths(cells, item)
            if restack:
                gone: set[int] = set()

                def walk(it) -> None:
                    for k in range(it.childCount()):
                        gone.add(id(it.child(k)))
                        walk(it.child(k))
                walk(item)
                if self._tree._hover is not None and id(self._tree._hover) in gone:
                    self._tree.forget_hover()
                self._rows = {k: v for k, v in self._rows.items() if id(v) not in gone}
                item.takeChildren()
                item.setExpanded(False)     # as a new item: a stack left empty stays closed
                ST.add_stack(self, item, row, self._collapsed)
        for row in rows:   # the folds as a rebuild sets them (an unchanged item keeps its own)
            key = (row["kind"], row["id"])
            self._rows[key].setExpanded(key in expanded or row["kind"] == SEL_DEFAULTS and key not in self._collapsed)
        L.expand_layers(self, self._collapsed)
        opened = getattr(self, "_open_key", None)
        self._open_key = None
        for key, it in self._rows.items():
            if key[0] == SEL_LOCKS and it.childCount():
                it.setExpanded(key in expanded or key == opened)
        ST.expand_stacks(self, self._collapsed, opened)
        ST.show_target(self, rows)
        locks = sum(c["kind"] == SEL_LOCKS for r in rows if not r.get("deleted") for c in r.get("children", []))
        groups = sum(r["kind"] == SEL_GROUP and not r.get("deleted") for r in rows)
        self._count_label.set_forms(f"{locks} locks, {groups} groups", f"{locks} locks")
        E.set_counts(self, locks=locks)
        self._tree_head.fit()
        self._apply_filter()
        if current_key in self._rows and self._tree.currentItem() is not self._rows[current_key]:
            from PySide6.QtCore import QItemSelectionModel
            self._tree.setCurrentItem(self._rows[current_key], COL_NAME, QItemSelectionModel.SelectionFlag.NoUpdate)
        self._tree.verticalScrollBar().setValue(scroll)
        self._filling = False
        if refit:    # else no width the tree is fitted to changed: both would give what they gave last time
            self._fit_tree()
            self._fit_status()
        return True

    def _row_widths(self, cells, item) -> tuple:
        """What `_fit_status` / `_fit_tree` read of one row: its status words, count, name, font and cells."""
        row = item.data(COL_NAME, ROLE_ROW) or {}
        return (cells.status_width(row), cells.count_width(row), item.text(COL_NAME), item.font(COL_NAME).key(),
                ST.cells_width(self.z, row) if row.get("kind") in ST.CELL_ROW_KINDS else None, item.isHidden())

    def _apply_filter(self) -> None:
        """Hide the rows the filter does not match: a lock by its name or a filter word; a group shows when
        its name or any of its locks matches."""
        text = self._filter.text().strip().lower()
        word = FILTER_WORDS.get(text)

        def match(row: dict) -> bool:
            return bool(word(row)) if word else text in row.get("name", "").lower()

        def walk(item) -> bool:
            """Show or hide the item's children; whether any shows."""
            row = item.data(COL_NAME, ROLE_ROW) or {}
            if row.get("kind") in (SEL_LOCKS, SEL_ORPHAN):
                return match(row)
            own = row.get("kind") == SEL_GROUP and not word and match(row)
            shown = False
            for k in range(item.childCount()):
                child = item.child(k)
                hit = True if not text else (own or walk(child))
                if not text:
                    walk(child)
                child.setHidden(not hit)
                shown = shown or hit
            if text and shown:
                item.setExpanded(True)
            return shown or own

        for i in range(self._tree.topLevelItemCount()):
            top = self._tree.topLevelItem(i)
            top.setHidden(bool(text) and not walk(top))
            if not text:
                walk(top)

    def set_review(self, new: int, to_check: int) -> None:
        """New and to-check locks: one line with Confirm all (none: hidden)."""
        parts = ([f"{new} new"] if new else []) + ([f"{to_check} to check"] if to_check else [])
        self._review_label.setText(", ".join(parts))
        self._review_label.setToolTip("Filter the tree with new or check to see them")
        self._review.setVisible(bool(parts))

    _FRESH_FLAGS = None     # a new item's flags (what _fill_item starts from on an item it fills again)

    def _make_item(self, row: dict, parent: dict | None = None) -> QTreeWidgetItem:
        item = QTreeWidgetItem()
        self._fill_item(item, row, fresh=True)
        return item

    def _fill_item(self, item: QTreeWidgetItem, row: dict, fresh: bool = False) -> None:
        """What a row shows, on a new item or (t201 P4) on its own item again: then everything a new item lacks is
        taken off first, so the item ends as a new one would."""
        z = self.z
        if GroomingUI._FRESH_FLAGS is None:
            GroomingUI._FRESH_FLAGS = QTreeWidgetItem().flags()
        if not fresh:
            item.setFlags(GroomingUI._FRESH_FLAGS)
            for col in (COL_EYE, COL_NAME, COL_STATUS):
                for role in (Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.ForegroundRole,
                             Qt.ItemDataRole.DecorationRole, ROLE_ICON, ROLE_EYE, ROLE_QUIET):
                    item.setData(col, role, None)
        kind = row["kind"]
        group_hidden = kind == SEL_GROUP and not row.get("visible", True)
        by_group = bool(row.get("hidden_by_group"))
        hidden = (kind in (SEL_GROUP, SEL_LOCKS) and not row.get("visible", True)) or by_group
        row = dict(row, dimmed=hidden or group_hidden or bool(row.get("isolated_out")))
        item.setData(COL_NAME, ROLE_ROW, row)
        name = row["name"]
        if kind in (SEL_DEFAULTS, ORPHANS_ROW, SEL_GROUP) and row.get("meta"):
            item.setToolTip(COL_NAME, row["meta"])
        if kind == SEL_LOCKS:                      # the per-lock choices: words in the status column
            notes = (["excluded from hair"] if row.get("excluded") else []) + (["root flipped"] if row.get("root_flip") else [])                 + ([f"in {row['whorl']['name']}"] if row.get("whorl") else [])
            if notes:
                item.setToolTip(COL_NAME, ", ".join(notes).capitalize() + ". Right click to change")
            if row.get("excluded"):
                row["dimmed"] = True
                item.setData(COL_NAME, ROLE_ROW, row)
                item.setForeground(COL_NAME, QColor(TEXT_META))      # v12: a muted name
        item.setText(COL_NAME, name)
        flags = item.flags()
        if kind not in (SEL_GROUP, SEL_LOCKS) or row.get("deleted"):
            flags &= ~Qt.ItemFlag.ItemIsDragEnabled
        if kind == SEL_LOCKS or kind == SEL_GROUP and not row.get("deleted"):   # t147, t247: F2 / Rename
            flags |= Qt.ItemFlag.ItemIsEditable
        item.setFlags(flags & ~Qt.ItemFlag.ItemIsDropEnabled)
        if kind in (SEL_GROUP, SEL_DEFAULTS, ORPHANS_ROW):
            item.setFont(COL_NAME, z.font("name"))
        else:
            item.setFont(COL_NAME, z.font("body"))
        if kind == SEL_GROUP and row.get("deleted"):   # t147: Deleted locks, as Missing locks
            item.setIcon(COL_NAME, _lucide_icon("archive", z.px(14), TEXT_LABEL))
        elif kind == SEL_GROUP:     # a group reads as a folder, in its colour (dim when hidden)
            rgb = row.get("color", (0.6, 0.6, 0.6))
            hexc = DIM if row["dimmed"] else "#%02x%02x%02x" % tuple(int(max(0.0, min(1.0, c)) * 255) for c in rgb)
            item.setIcon(COL_NAME, _lucide_icon("folder", z.px(16), hexc))
        elif "color" in row:
            item.setIcon(COL_NAME, SP.row_icon(self, row) or
                         _swatch(row["color"], z.px(14), 0.35 if row["dimmed"] else 1.0))
        elif kind == SEL_DEFAULTS:
            item.setIcon(COL_NAME, QIcon(_hda_icon(z.px(14))))
        elif kind == ORPHANS_ROW:
            item.setIcon(COL_NAME, _lucide_icon("unlink", z.px(14), WARN))
        if kind == SEL_ORPHAN or row["dimmed"]:
            item.setForeground(COL_NAME, QColor(DIM if row["dimmed"] else TEXT_LABEL))
        help_lines = [STATUS_HELP[b] for b in row.get("badges", []) if b in STATUS_HELP] + SP.status_help(row)
        if row.get("display"):
            help_lines.append(f"Shows {DISPLAY_LABELS[row['display']]} (its own display; right click › Display)")
        counts = []   # A5 look B: the strands on the row, the lock count here; tight: the words too
        if row.get("strands") is not None:
            counts.append(f"{row['strands']:,} strands" + (" (left out of the hair)" if row.get("excluded") else ""))
        if row.get("count") is not None and row.get("strands") is not None:
            counts.append(f"{row['count']} lock{'s' if row['count'] != 1 else ''}")
        if row.get("pending"):
            counts.append(PENDING_HELP)
        if self._tight:
            counts += [t for t, _c in _RowDelegate.parts(row) if t != SP.WARN_ICON and t not in
                       {f"{row.get('strands') or 0:,}"}]
        grows = _RowDelegate.grows(row)
        if grows is not None:
            help_lines.append("Grows hair" if grows else "Left out of the hair. Click \"excluded\" to include it again")
        if _RowDelegate.empty(row):
            help_lines.append(EMPTY_TIP)
        if kind == SEL_LOCKS and "edited" in row.get("badges", []):
            help_lines.append("●: sets some settings of its own (the Settings tab marks them)")
        if counts:
            help_lines.insert(0, ", ".join(counts))
        item.setToolTip(COL_STATUS, "\n".join(help_lines))
        if self._tight and counts and kind in (SEL_GROUP, SEL_LOCKS, SEL_DEFAULTS):
            item.setToolTip(COL_NAME, "\n".join(filter(None, [item.toolTip(COL_NAME), ", ".join(counts)])))
        if kind in (SEL_GROUP, SEL_LOCKS):
            # The eye's shape says what the viewport draws (open = drawn, crossed = not drawn); its tone says
            # why: normal = this row's own eye, faint = its group or isolate decided, accent = drawn because
            # it is isolated. A click always changes the row's own eye; the tooltip says what that is.
            # W1 (notes 40, 43): an excluded lock shows a ban (a click includes it again); under isolate the
            # isolated rows show the focus icon (a click ends isolate) and the other eyes are dimmed and refuse
            # clicks. Every tooltip says what a click does.
            visible = row.get("visible", True)
            own = "its own eye: shown" if visible else "its own eye: hidden"
            isolating = bool(row.get("isolated_in") or row.get("isolated_out"))
            row["eye_does"] = "eye"
            if row.get("isolated_in"):
                icon, color = "focus", TEXT_LABEL
                tip = "Isolated. Click to end isolate (I)"
                row["eye_does"] = "end_isolate"
            elif row.get("isolated_out"):
                icon, color = ("eye" if visible else "eye-off"), FAINT
                tip = f"Not drawn while isolating ({own}). End isolate (I) to change eyes"
                row["eye_does"] = "refuse"
            elif by_group:
                icon, color = "eye-off", FAINT
                tip = f"Hidden by its group ({own}). Click to change its own eye"
            else:
                icon, color = ("eye", TEXT_LABEL) if visible else ("eye-off", TEXT_LABEL)
                tip = "Shown: click to hide" if visible else "Hidden: click to show"
            if row["eye_does"] == "eye":
                tip += ". Alt+click: show only this (again: the others back as they were)"
            item.setData(COL_NAME, ROLE_ROW, row)
            item.setData(COL_EYE, ROLE_ICON, _lucide_icon(icon, z.px(16), color) if icon in ("ban", "focus")
                         else _eye_icon(icon == "eye", z.px(16), color))
            item.setData(COL_EYE, ROLE_EYE, (icon, color, z.px(16)))
            item.setData(COL_EYE, ROLE_QUIET, False)   # always drawn: the most used control in the tree
            item.setToolTip(COL_EYE, tip)
            if by_group:
                item.setToolTip(COL_NAME, "Hidden by its group")
        self._rows[(kind, row["id"])] = item

    def set_selection(self, selection: tuple[str, tuple]) -> None:
        kind, ids = selection
        self._last_selection = (kind, tuple(ids))
        E.set_selection(self, selection)
        if ST.set_selection(self, selection):   # A5: the effect's row in the picked row's Guide stack
            return
        want = [self._rows[(kind, i)] for i in ids if (kind, i) in self._rows]
        if kind == SEL_DEFAULTS and (SEL_DEFAULTS, "") in self._rows:
            want = [self._rows[(SEL_DEFAULTS, "")]]
        # t178: group rows picked with a range stay picked while every lock of theirs is
        picked = getattr(self, "_picked_groups", []) if kind == SEL_LOCKS else []
        picked = [g for g in picked if (SEL_GROUP, g) in self._rows
                  and set(self._group_rows_locks(g)) <= set(ids)]
        self._picked_groups = picked
        want += [self._rows[(SEL_GROUP, g)] for g in picked]
        if want and set(map(id, self._tree.selectedItems())) == set(map(id, want))                 and self._tree.currentItem() in want:
            # t147: the rows shown selected already (an edit's refresh): no reselect, no scroll to them; the artist
            # may have scrolled the tree away from the lock they edit
            return
        self._filling = True
        self._tree.clearSelection()
        first = None
        for i in ids:
            item = self._rows.get((kind, i))
            if item is not None:
                item.setSelected(True)
                first = first or item
        for g in picked:
            self._rows[(SEL_GROUP, g)].setSelected(True)
        if kind == SEL_DEFAULTS and (SEL_DEFAULTS, "") in self._rows:
            first = self._rows[(SEL_DEFAULTS, "")]
            first.setSelected(True)
        if first is not None:
            # t147: the selected row is the current one too, so F2 renames what is selected (the GUI check: a group
            # picked, F2 went to All locks, the current row left from before)
            from PySide6.QtCore import QItemSelectionModel
            if self._tree.currentItem() not in [self._rows.get((kind, i)) for i in ids] + [first]:
                self._tree.setCurrentItem(first, COL_NAME, QItemSelectionModel.SelectionFlag.NoUpdate)
            self._tree.scrollToItem(first)
        self._filling = False

    def _clear_props(self) -> None:
        self._setting_rows: dict[str, _SettingRow] = {}
        self._props_pages, self._props_tabs = {}, None
        self._props_parts = {}
        self._shading_page = None
        self._props_shown = None
        while self._props_lay.count():
            entry = self._props_lay.takeAt(0)
            if entry.widget() is not None:  # hidden now: deleteLater waits for the event loop
                entry.widget().hide()
                entry.widget().deleteLater()
            elif entry.layout() is not None:
                entry.layout().setParent(None)

    def show_properties(self, props: dict) -> None:
        self._show_properties(props)
        self._settle_props()

    def _settle_props(self) -> None:
        """t180 (the user, 2026-12-12: a lock picked in the tree flashed Properties, a viewport pick did not): Qt shows
        a widget added to a shown layout later (a queued show) and lays the column out later too. A tree pick rebuilds
        Properties inside Qt's selection signal, then calls Houdini (Edit points' picks, a cook), which repaints the
        panel at once: a frame without title, facts and tabs, the setting rows stretched over the column. The new
        widgets are shown and the column laid out here, so any paint from now on is the finished one."""
        lay = self._props_lay
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if w is not None and w.isHidden() and not w.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide):
                w.show()
        in_place = bool(getattr(self, "_in_place", False))
        if in_place:
            # P1 (t200): what was set in place (a row's Reset shown, a line made again) lays out on Qt's next passes,
            # one level a pass (a pick set in place drew the checkboxes and tabs in the old columns); the shown widgets
            # now, inner layouts first
            for i in range(lay.count()):
                top = lay.itemAt(i).widget()
                if top is None or not top.isVisible():
                    continue
                for w in reversed(top.findChildren(QWidget)):
                    if w.layout() is not None and w.isVisible():
                        w.layout().activate()
                if top.layout() is not None:
                    top.layout().activate()
        host = lay.parentWidget()
        while host is not None and host is not self._scroll:
            if host.layout() is not None:
                host.layout().activate()
            host = host.parentWidget()
        if in_place:   # the column's new height too (the scroll area sizes it on its next pass: the page 1 px short)
            QApplication.sendEvent(self._scroll, QEvent(QEvent.Type.LayoutRequest))

    def _show_properties(self, props: dict) -> None:
        z = self.z
        self._props = props
        st = props.get("state") or {}
        if props.get("kind") in (SEL_LOCKS, SEL_GROUP, SEL_DEFAULTS):   # v14: the Stack line's note follows it
            ids = ("",) if props["kind"] == SEL_DEFAULTS else tuple(st.get("ids") or ())
            self._last_selection = (props["kind"], ids)
        elif props.get("kind"):
            self._last_selection = None
        L.show_row_bar(self, props)
        L.update_tree_tools(self, props)
        if self._settings_open:   # the settings page stays until Back or another selection
            self._in_place = False   # nothing was set in place: _settle_props leaves the page alone
            return
        self._in_place = self._settings_in_place(props)   # the GUI check reads it
        if self._in_place:
            SH.refresh_page(self, props.get("shade"))   # t177: the Shading tab's values too
            return
        scroll = self._scroll.verticalScrollBar().value()
        self._clear_props()
        self._was_compact = self._compact()   # of this selection: the next resize compares with what is shown
        kind = props.get("kind", SEL_NONE)
        lay = self._props_lay
        if kind == SEL_LAYER:
            L.layer_props(self, props)
            QTimer.singleShot(0, lambda: self._scroll.verticalScrollBar().setValue(scroll))
            return
        if kind in (SEL_EFFECT, SEL_EFFECT_MASK):   # v0.3: a row of the Effects tab
            (E.effect_props if kind == SEL_EFFECT else E.mask_props)(self, props)
            if kind == SEL_EFFECT and props.get("effect") != "tilt":
                E.set_influence_choice(self, props["title"], bool(props.get("influence_on")))
            QTimer.singleShot(0, lambda: self._scroll.verticalScrollBar().setValue(scroll))
            return
        if not self._influence_on:
            E.set_influence_choice(self, "", False)
        if kind == SEL_NONE:
            self._overview(props)
            return
        # A5 look B (t128): head, facts, checkboxes, then Houdini folder tabs (Settings / Measured / Effects /
        # Advanced), one shown at a time. Every tab's page is built (hidden but the open one), so a value edit still
        # sets its row in place (`_settings_in_place` needs every setting row) and a tab click rebuilds nothing.
        compact = self._compact()
        lw = label_width(z, compact)
        parts = self._props_parts   # P1 (t200): what a refresh sets in place (`_parts_in_place`)
        title = _label(_breakable(props["title"]), "title")
        title.setWordWrap(True)
        lay.addWidget(title)
        parts["title"] = title
        if props.get("details"):
            lay.addSpacing(z.px(4))
            parts["facts"] = []
            parts["facts_box"] = self._facts(props["details"], lw, parts["facts"])
            lay.addWidget(parts["facts_box"])
        elif props.get("subtitle"):
            lay.addSpacing(z.px(2))
            sub = _label(_breakable(props["subtitle"]), "meta")
            sub.setWordWrap(True)
            lay.addWidget(sub)
            parts["subtitle"] = sub
        lay.addSpacing(z.px(8))
        if props.get("state"):
            parts["state"] = self._action_row(props["state"], lw)
            lay.addWidget(parts["state"])
            lay.addSpacing(z.px(10))
        SP.drawn_section(self, props)   # a drawn lock: Width, Depth, Tip taper, Delete lock
        if kind == SEL_ORPHAN:
            self._orphan_actions(props)
        level = props.get("own", "")
        pages: dict[str, QWidget] = {}
        counts: dict[str, str] = {}

        def page() -> tuple[QWidget, QVBoxLayout]:
            w = QWidget()
            pl = QVBoxLayout(w)
            pl.setContentsMargins(0, z.px(4), 0, 0)
            pl.setSpacing(0)
            return w, pl

        def setting_row(s: dict) -> "_SettingRow":
            row = _SettingRow(
                s, z, lambda key, value: self._fire("set_value", key, value),
                lambda key: self._fire("reset_value", key),
                lambda key, value: self._fire("preview_value", key, value), compact=compact, level=level,
                tight=bool(getattr(self, "_tight", False)))
            self._setting_rows[s["key"]] = row
            return row

        if props.get("settings") or props.get("section_row"):
            w, pl = page()
            if props.get("legend") and not self._narrow:   # narrow: each mark's tooltip says it
                parts["legend"] = self._marks_legend(props["legend"], lw)
                pl.addWidget(parts["legend"])
            self._overlap_row = None
            self._more_rows = []
            rows = props.get("settings") or []
            more = [s for s in rows if s.get("section") == "more"]
            for s in rows:
                sec = s.get("section", "shape")
                if sec == "more":
                    if s is more[0]:
                        pl.addWidget(self._more_fold(more, lw))
                    r = setting_row(s)
                    self._more_rows.append(r)
                    pl.addWidget(r)   # t176: into the layout first; shown without a parent it flashed up as a window
                    r.setVisible(self._more_open)
                    continue
                if s["key"] == "overlap_strength":
                    pl.addWidget(self._section_head("Overlap", SECTION_CAPTIONS["overlap"], lw))
                    if s.get("preset") is not None:
                        self._overlap_row = _OverlapPresets(z, s["preset"], lw,
                                                            lambda k: self._fire("set_overlap_preset", k), compact)
                        pl.addWidget(self._overlap_row)
                pl.addWidget(setting_row(s))
                if s["key"] == "strand_thickness" and props.get("strand_ramp"):    # its ramp along the strand, under it
                    self._props_parts["strand_ramp"] = STR.StrandRampRow(self, props["strand_ramp"], compact,
                                                                         bool(getattr(self, "_tight", False)))
                    pl.addWidget(self._props_parts["strand_ramp"])
            if props.get("section_row"):
                pl.addWidget(self._section_head("Shape", SECTION_CAPTIONS["look"], lw))
            E.lock_extras(self, props, lay=pl, parts=("section",))   # Section shape, Tilt
            if props.get("motion_row"):   # v0.4 W6: a lock's Motion; not in `_setting_rows` (a change rebuilds)
                pl.addWidget(self._section_head("Shot", SECTION_CAPTIONS.get("shot", ""), lw))
                motion_row = _SettingRow(
                    props["motion_row"], z, lambda key, value: self._fire("set_motion", value),
                    lambda key: self._fire("set_motion", 0.0), None, compact=compact, level=level,
                    tight=bool(getattr(self, "_tight", False)))
                pl.addWidget(motion_row)
                parts["motion_row"] = motion_row
                if props.get("motion_note"):   # the user's pick B (t210, 2026-12-14): what the pick does, under it
                    motion_row.setProperty("noted", True)   # the row's line goes under its note
                    parts["motion_note"] = _motion_note(props["motion_note"], z, compact,
                                                        bool(getattr(self, "_tight", False)))
                    pl.addWidget(parts["motion_note"])
            if props.get("side_row"):     # v0.4 P8 (the user's pick A, 2026-12-14): the lock's Side under its Motion
                side_row = _SettingRow(
                    props["side_row"], z, lambda key, value: self._fire("set_side", value),
                    lambda key: self._fire("set_side", 0.0), None, compact=compact, level=level,
                    tight=bool(getattr(self, "_tight", False)))
                pl.addWidget(side_row)
                parts["side_row"] = side_row
                if props.get("side_note"):   # what the bones end in; amber when a frozen chain keeps another side
                    side_row.setProperty("noted", True)
                    parts["side_note"] = _motion_note(props["side_note"], z, compact,
                                                      bool(getattr(self, "_tight", False)), name="SideNote")
                    pl.addWidget(parts["side_note"])
            counts["settings"] = self._settings_count(props)
            pages["settings"] = w
        if props.get("measured"):
            w, pl = page()
            parts["measured"] = []
            parts["measured_box"] = self._measured_box(props["measured"], parts["measured"])
            pl.addWidget(parts["measured_box"])
            parts["attribs"] = self._attribs_line(props, pl)
            pages["measured"] = w
        if "effects_here" in props:
            w, pl = page()
            parts["effects"] = E.lock_extras(self, props, lay=pl, parts=("effects",))   # Effects on this lock
            counts["effects"] = str(len(props["effects_here"]) or "")
            pages["effects"] = w
        if props.get("advanced"):   # Root spread, Max reach where a level sets its own
            w, pl = page()
            for s in props["advanced"]:
                pl.addWidget(setting_row(s))
            pages["advanced"] = w
        if pages:   # t177: Shading, the groom's look and the selection's Viewport color, beside any selection's tabs
            pages["shading"] = SH.shading_page(self, props, compact)
            counts["shading"] = "on" if self._shade["button"].isChecked() else ""
        if pages:
            shown = [k for k, _t in PROPS_TABS if k in pages]
            current = self._props_tab if self._props_tab in pages else shown[0]
            tabs = _FolderTabs(z, [(k, t, counts.get(k, "")) for k, t in PROPS_TABS if k in pages], current,
                               self.set_props_tab)
            lay.addWidget(tabs)
            for k in shown:   # into the layout first: a widget shown without a parent is a window that flashes up
                lay.addWidget(pages[k])
                pages[k].setVisible(k == current)
            self._props_pages, self._props_tabs = pages, tabs
        lay.addStretch(1)
        self._props_shown = props
        QTimer.singleShot(0, lambda: self._scroll.verticalScrollBar().setValue(scroll))

    def _settings_in_place(self, props: dict) -> bool:
        """t147 (the user's "the panel flickers on every edit"): when the new Properties differ from the shown ones only
        in setting values (a slider or field edit, an undo of one), those rows are set in place; True then. P1 (t200,
        the lag audit t199: a rebuild took 55-104 ms of each edit's refresh): the head (title, facts), the checkboxes
        line, the Measured and Effects tabs and the tabs' counts too, while their parts stay the same
        (`_in_place_shape`: the same effect rows), as a rebuild would show them. t157: a fact or a measured cell more or
        less, the marks' legend, the Motion / Side rows' words and their notes, the Tilt row too, so a pick of another
        lock keeps the page. Anything else (another setting row, another effect, another Section shape, the panel's width
        class) rebuilds as before, and `_in_place_miss` says why. The panel's own callers pass the shown dict itself to
        rebuild it (a resize, Back): that never goes in place."""
        old = getattr(self, "_props_shown", None)
        rows = getattr(self, "_setting_rows", None) or {}
        self._in_place_miss = ""
        if not old or not rows or props is old or not props.get("settings") or self._compact() != self._was_compact:
            self._in_place_miss = "not a settings refresh"
            return False

        def shape(p: dict) -> dict:
            return {k: ([s["key"] for s in v] if k in IN_PLACE_KEYS else
                        self._in_place_shape(k, p) if k in IN_PLACE_PARTS else v) for k, v in p.items()}
        a, b = shape(props), shape(old)
        if a != b:
            self._in_place_miss = "changed: " + ", ".join(sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k)))
            return False
        new = {s["key"]: s for k in IN_PLACE_KEYS for s in props.get(k) or []}
        try:
            if set(new) != set(rows) or not all(row.can_update(new[key]) for key, row in rows.items()):
                self._in_place_miss = "a setting row changed"
                return False
            miss = self._parts_miss(props, old)
            if miss:
                self._in_place_miss = miss
                return False
            for key, row in rows.items():
                row.update_from(new[key])
            orow = getattr(self, "_overlap_row", None)
            if orow is not None and "overlap_strength" in new:
                orow.set_preset(new["overlap_strength"].get("preset") or "")
            self._parts_in_place(props, old)
        except RuntimeError:   # a row Qt deleted under its wrapper: build again
            self._in_place_miss = "a row was deleted"
            return False
        self._props_shown = props
        return True

    @staticmethod
    def _in_place_shape(key: str, p: dict) -> Any:
        """P1 (t200): what must stay the same of an `IN_PLACE_PARTS` key for its widgets to be set in place: the
        widgets made for it (the effect rows and their head), never the texts a refresh sets on them, nor the boxes
        and lines it makes again in their place (`_parts_in_place`)."""
        v = p.get(key)
        if key in ("details", "measured", "tilt_row", "motion_row", "side_row"):
            return bool(v)
        if key == "subtitle":       # shown only without facts
            return bool(v) and not p.get("details")
        if key == "attribs":        # its line is on the Measured tab
            return bool(v) and bool(p.get("measured"))
        if key == "effects_here":
            return E.effects_shape(p)
        if key == "strand_ramp":
            return bool(v)
        if key == "state":          # the checkboxes line: made again when it changes (`_parts_in_place`)
            return bool(v)
        return None                 # the title: one label

    def _parts_miss(self, props: dict, old: dict) -> str:
        """P1 (t200): why the parts shown cannot be set in place ("" when they can): one not kept at the last build, or
        the checkboxes line to make again while one of its boxes has the keyboard focus (rebuilt then, as before)."""
        parts = self._props_parts
        settings = props.get("settings") or []
        kept = {"title": True, "subtitle": bool(props.get("subtitle")) and not props.get("details"),
                "state": bool(props.get("state")),
                "attribs": bool(props.get("attribs")) and bool(props.get("measured")),
                "strand_ramp": bool(props.get("strand_ramp")), "facts_box": bool(props.get("details")),
                "measured_box": bool(props.get("measured")), "tilt": bool(props.get("tilt_row")),
                "motion_row": bool(props.get("motion_row")), "side_row": bool(props.get("side_row")),
                "more": any(s.get("section") == "more" for s in settings)}
        sized = {"facts": "details", "measured": "measured", "effects": "effects_here"}
        if (any((parts.get(k) is not None) != on for k, on in kept.items())
                or any(len(parts.get(k) or ()) != len(old.get(key) or ()) for k, key in sized.items())
                or self._props_tabs is None or "settings" not in self._props_tabs.buttons):
            return "a part was not kept"
        for key, _note, _name in OWN_ROWS:
            if parts.get(key) is not None and not parts[key].can_update(props[key]):
                return f"changed: {key}"
        line = parts.get("state")
        focus = QApplication.focusWidget()
        if line is not None and props.get("state") != old.get("state") and focus is not None \
                and (focus is line or line.isAncestorOf(focus)):
            return "changed: state, with the focus on its line"
        return ""

    def _parts_in_place(self, props: dict, old: dict) -> None:
        """P1 (t200): the head, the checkboxes line, the Measured and Effects tabs and the tabs' counts as a rebuild
        would show them, on the widgets shown (`_settings_in_place` checked their parts are the same). The checkboxes
        line is made again when its state changed (its boxes act on the selection and values it was made for)."""
        parts = self._props_parts

        def put(label: QLabel, text: str) -> None:
            if label.text() != text:
                label.setText(text)

        put(parts["title"], _breakable(props["title"]))
        if parts.get("subtitle") is not None:
            put(parts["subtitle"], _breakable(props["subtitle"]))
        compact, tight = self._compact(), bool(getattr(self, "_tight", False))
        lw = label_width(self.z, compact)
        if [r[0] for r in props.get("details") or ()] != [r[0] for r in old.get("details") or ()]:
            parts["facts"] = []
            self._swap_part("facts_box", self._facts(props["details"], lw, parts["facts"]))
        if [_stat_shape(c) for c in props.get("measured") or ()] != [_stat_shape(c) for c in old.get("measured") or ()]:
            parts["measured"] = []
            self._swap_part("measured_box", self._measured_box(props["measured"], parts["measured"]))
        if props.get("legend") != old.get("legend"):
            new = self._marks_legend(props["legend"], lw) if props.get("legend") and not self._narrow else None
            self._swap_part("legend", new, (self._props_pages["settings"].layout(), 0))
        if parts.get("tilt") is not None:
            put(parts["tilt"], props["tilt_row"]["text"])
        for key, note, name in OWN_ROWS:
            row = parts.get(key)
            if row is None:
                continue
            row.update_from(props[key])
            if props.get(note) != old.get(note):
                new = _motion_note(props[note], self.z, compact, tight, name=name) if props.get(note) else None
                lay = row.parentWidget().layout()
                self._swap_part(note, new, (lay, lay.indexOf(row) + 1))
                if bool(row.property("noted")) != bool(new):   # its line goes under the note
                    row.setProperty("noted", True if new else None)
                    row.style().unpolish(row)
                    row.style().polish(row)
        for label, row in zip(parts.get("facts") or (), props.get("details") or ()):
            put(label, _breakable(str(row[1])))
            sheet = f"color: {_fact_color(row)};"
            if label.styleSheet() != sheet:
                label.setStyleSheet(sheet)
        for label, (_name, value) in zip(parts.get("measured") or (), props.get("measured") or ()):
            put(label, _breakable(value))
        if parts.get("attribs") is not None:
            put(parts["attribs"], self._attribs_text(props))
        for (button, why, value), r in zip(parts.get("effects") or (), props.get("effects_here") or ()):
            E.effect_flags(self, button, why, value, r)
        if props.get("effects_name") != old.get("effects_name") and not props.get("effects_empty"):
            E.name_effects(self, props.get("effects_name", ""))
        if parts.get("strand_ramp") is not None:
            parts["strand_ramp"].update_from(props["strand_ramp"])
        if parts.get("more") is not None:
            put(parts["more"], self._more_words([s for s in props["settings"] if s.get("section") == "more"]))
        self._props_tabs.set_count("settings", self._settings_count(props))
        line = parts.get("state")
        if line is not None and props["state"] != old.get("state"):
            lay = self._props_lay
            at = lay.indexOf(line)
            if at < 0:
                raise RuntimeError("the checkboxes line is not in Properties")   # build again
            new = self._action_row(props["state"], label_width(self.z, self._compact()))
            lay.insertWidget(at, new)   # into the layout first; `_settle_props` shows it before any paint
            # Tab goes through its boxes where it went through the old ones (a new widget is last in the chain)
            last = line.layout().itemAt(0).widget()._buttons[-1]
            for b in new.layout().itemAt(0).widget()._buttons:
                QWidget.setTabOrder(last, b)
                last = b
            lay.removeWidget(line)
            line.hide()
            line.deleteLater()
            parts["state"] = new

    def _swap_part(self, key: str, new: QWidget | None, at: tuple[QVBoxLayout, int] | None = None) -> None:
        """t157: the part `key` of Properties made again in its place, gone (`new` None) or added (`at`: layout, index).
        Only for parts Tab does not stop on (words, no field): a new widget is last in the Tab chain."""
        parts = self._props_parts
        old = parts.pop(key, None)
        lay, n = (old.parentWidget().layout(), -1) if old is not None else at or (None, -1)
        if old is not None:
            n = lay.indexOf(old)
            if n < 0:
                raise RuntimeError(f"{key} is not in Properties")   # build again
        if new is not None:
            lay.insertWidget(n, new)   # into the layout first: shown without a parent it would flash up as a window
            new.show()
            parts[key] = new
        if old is not None:
            lay.removeWidget(old)
            old.hide()
            old.deleteLater()

    @staticmethod
    def _settings_count(props: dict) -> str:
        """The Settings tab's count: the settings set on this level ("2 set")."""
        n_own = sum(1 for s in props.get("settings") or [] if s.get("resettable") and not s.get("mixed"))
        ramp = props.get("strand_ramp") or {}
        n_own += bool(ramp.get("own") and not ramp.get("mixed"))
        return f"{n_own} set" if n_own and props.get("own", "") else ""

    def _overview(self, props: dict) -> None:
        """Nothing selected: the whole groom, the keys, how to start."""
        z, lay = self.z, self._props_lay
        lay.addWidget(_label("Groom", "title"))
        lay.addSpacing(z.px(2))
        hint = _label("Select a lock or a group to edit it. Shift / Ctrl click selects several; a pick in the"
                      " viewport selects here too. Drag rows to reorder or to move locks into another group.", "meta")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addSpacing(z.px(14))
        if props.get("overview"):
            box = self._measured_box(props["overview"])
            box.setToolTip("The whole groom as the node shows it now")
            lay.addWidget(box)
            self._attribs_line(props)
            lay.addSpacing(z.px(18))
        if props.get("shortcuts"):
            lay.addWidget(_label("KEYS", "caps"))
            lay.addSpacing(z.px(6))
            grid = QGridLayout()
            grid.setHorizontalSpacing(z.px(16))
            grid.setVerticalSpacing(z.px(6))
            for n, (keys, what) in enumerate(props["shortcuts"]):
                grid.addWidget(_label(keys, "name"), n, 0)
                desc = _label(what, "meta")
                desc.setWordWrap(True)
                grid.addWidget(desc, n, 1)
            grid.setColumnStretch(1, 1)
            holder = QWidget()
            holder.setLayout(grid)
            lay.addWidget(holder)
        lay.addStretch(1)

    def _attribs_line(self, props: dict, lay: QVBoxLayout | None = None) -> QLabel | None:
        """The hair's attribute names by class, under the measured cells (selectable, to copy one); the line made, if
        any."""
        if not props.get("attribs"):
            return None
        lay = lay if lay is not None else self._props_lay
        lay.addSpacing(self.z.px(8))
        line = _label(self._attribs_text(props), "small")
        line.setWordWrap(True)
        line.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        line.setToolTip("Attributes on the strands as cooked now (Geometry Spreadsheet names)")
        lay.addWidget(line)
        return line

    @staticmethod
    def _attribs_text(props: dict) -> str:
        return f"Attributes: {props['attribs']}"

    def _facts(self, rows: list, lw: int, values: list | None = None) -> QWidget:
        """The selection's facts (Kind, Group, Shape, Section, Effects) as Houdini's parm rows: the key right-aligned
        in the label column, the value beside it (never joined by dots). `values` (P1, t200) gets the value labels."""
        z = self.z
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(z.px(4), 0, 0, 0)
        grid.setHorizontalSpacing(z.px(10))
        grid.setVerticalSpacing(z.px(2))
        for n, row in enumerate(rows):
            key, value = row[0], row[1]
            color = _fact_color(row)
            k = _label(str(key), "small")
            k.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            k.setFixedWidth(lw)
            v = _label(_breakable(str(value)), "small", color)
            v.setWordWrap(True)
            grid.addWidget(k, n, 0)
            grid.addWidget(v, n, 1)
            if values is not None:
                values.append(v)
        grid.setColumnStretch(1, 1)
        return box

    def _marks_legend(self, legend: list[tuple[str, str]], lw: int) -> QWidget:
        """v13 / v14: the marks the rows use, in words, on the field column: a solid bar, a hollow bar."""
        z = self.z
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(lw + z.px(14) if not self._compact() else 0, 0, 0, z.px(6))
        h.setSpacing(z.px(6))
        for mark, words in legend:
            if mark:
                m = QLabel()
                m.setObjectName("SetMark")
                m.setProperty("mark", mark)
                m.setFixedSize(_mark_width(z, mark), max(12, z.px(14)))
                h.addWidget(m, 0, Qt.AlignmentFlag.AlignVCenter)
            t = _label(words, "small")
            t.setWordWrap(True)
            h.addWidget(t, 1 if words.startswith("set on its group") or not mark else 0)
            h.addSpacing(z.px(8))
        w.setToolTip("Right click a set row, or its Reset, to take the value from the level below again")
        return w

    def _section_head(self, title: str, caption: str, lw: int) -> QWidget:
        """v14: OVERLAP / LOOK: the caps title right-aligned on the label column, a caption on the field column."""
        z = self.z
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(z.px(4), z.px(14), z.px(2), z.px(4))
        h.setSpacing(z.px(6 if self._compact() else 10))
        cap = _label(title.upper(), "caps")
        if not getattr(self, "_tight", False):
            cap.setFixedWidth(lw)
            cap.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(cap)
        if caption:
            c = _label(caption, "small")
            c.setWordWrap(True)
            h.addWidget(c, 1)
        else:
            h.addStretch(1)
        return w

    def _more_fold(self, rows: list[dict], lw: int) -> QWidget:
        """v14: "More" folds the settings most grooms never change (Root to skin, Latest join, Lock depth min, Root
        spread); its line names them, and how many are set here. Open / closed is view state (panel prefs)."""
        z = self.z
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(lw + z.px(14) if not self._compact() else z.px(4), z.px(6), 0, z.px(2))
        h.setSpacing(z.px(6))
        b = QToolButton()
        b.setObjectName("MoreFold")
        b.setCheckable(True)
        b.setChecked(self._more_open)
        b.setIcon(_lucide_icon("chevron-down" if self._more_open else "chevron-right", z.px(14)))
        b.setText("More")
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setMinimumHeight(max(24, z.px(28)))
        b.setAccessibleName("More settings")
        names = ", ".join(s["label"] for s in rows)
        b.setToolTip(f"Show or hide: {names}")
        h.addWidget(b)
        t = _label(self._more_words(rows), "small")
        t.setWordWrap(True)
        h.addWidget(t, 1)
        self._props_parts["more"] = t   # P1 (t200): its count set in place

        def flip(on: bool) -> None:
            self._more_open = on
            prefs = load_prefs()
            if prefs.get(PREF_MORE_OPEN) != on:
                prefs[PREF_MORE_OPEN] = on
                save_prefs(prefs)
            b.setIcon(_lucide_icon("chevron-down" if on else "chevron-right", z.px(14)))
            for r in getattr(self, "_more_rows", []):
                try:
                    r.setVisible(on)
                except RuntimeError:
                    pass
        b.toggled.connect(flip)
        self._more_button = b
        return w

    @staticmethod
    def _more_words(rows: list[dict]) -> str:
        """The More line: the settings it folds, and how many are set here."""
        n_set = sum(1 for s in rows if s.get("resettable") and not s.get("mixed"))
        return ", ".join(s["label"] for s in rows) + (f"  ({n_set} set here)" if n_set else "")

    def cell_tab(self, cell: str) -> None:
        """A Guide cell picked: Properties open on its effects; a Skin cell: back to the settings (its density)."""
        if cell == "guide":
            self.set_props_tab("effects")
        elif self._props_tab == "effects":
            self.set_props_tab("settings")

    def set_props_tab(self, key: str) -> None:
        """Open one of Properties' folder tabs (view state, saved in the panel prefs; nothing is rebuilt)."""
        self._props_tab = key
        prefs = load_prefs()
        if prefs.get(PREF_PROPS_TAB) != key:
            prefs[PREF_PROPS_TAB] = key
            save_prefs(prefs)
        pages = getattr(self, "_props_pages", {}) or {}
        try:
            for k, w in pages.items():
                w.setVisible(k == key)
            if getattr(self, "_props_tabs", None) is not None:
                self._props_tabs.set_current(key)
        except RuntimeError:   # a page Qt deleted with the last rebuild
            pass

    def _action_row(self, state: dict, lw: int = 0) -> QWidget:
        """What the viewport does with the selection, as Houdini's checkboxes (A5 look B) lined up on the parm
        column, then Reset shape. Flip root and Exclude only for locks; a box whose locks differ shows off with
        "mixed" in its tooltip."""
        z = self.z
        kind, ids, lock_ids = state["kind"], state["ids"], state["lock_ids"]
        hidden = state.get("visible") is False
        buttons = [
            ("Hide this group" if kind == SEL_GROUP else "Hide these locks" if len(ids) > 1 else "Hide this lock",
             "eye-off", hidden, "Its eye is off: not drawn, not cooked for display (Publish still writes it)",
             lambda _on: self._fire("set_visible", kind, list(ids), hidden)),
        ]
        if kind == SEL_LOCKS:
            buttons += [
                ("Flip root", "flip-vertical", bool(state.get("root_flip")),
                 "The root is the piece's other end (Detect took the wrong one)",
                 lambda on: self._fire("set_root_flip", list(lock_ids), on)),
                ("Exclude from hair", "circle-slash", bool(state.get("excluded")),
                 "No hair for this piece (an accessory, a floating strand); mesh and guide still show",
                 lambda on: self._fire("set_excluded", list(lock_ids), on)),
            ]
        made = []
        for text, _icon, on, tip, act in buttons:
            b = QCheckBox(text)
            b.setChecked(on)
            mixed = {"Flip root": "root_flip", "Exclude from hair": "excluded"}.get(
                text, "visible" if text.startswith("Hide ") else None)
            b.setToolTip(tip + (". The selected locks differ" if mixed and state.get(mixed) is None else ""))
            b.clicked.connect(act)
            made.append(b)
        made += SP.action_buttons(self, state)   # Reset shape while no tool is on
        holder = QWidget()
        hl = QHBoxLayout(holder)
        hl.setContentsMargins(lw + z.px(14) if lw and not self._compact() else 0, 0, 0, 0)
        hl.setSpacing(0)
        hl.addWidget(_WrapRow(made, z.px(14)), 1)
        return holder

    def _measured_box(self, measured: list[tuple[str, str]], values: list | None = None) -> QWidget:
        """Measured shape as small stat cells, three per row: value over its name. `values` (P1, t200) gets the value
        labels."""
        z = self.z
        box = QWidget()
        box.setObjectName("Measured")
        box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        grid = QGridLayout(box)
        grid.setContentsMargins(z.px(14), z.px(10), z.px(14), z.px(10))
        grid.setHorizontalSpacing(z.px(18))
        grid.setVerticalSpacing(z.px(10))
        # tight: one column, the words wrapped (t128 GUI: at 398 px, UI 1.5, two columns of the real names scrolled
        # Properties 119 px sideways and moved the folder tabs under the mouse)
        tight = bool(getattr(self, "_tight", False))
        cols = 1 if tight else 2 if self._compact() else 3
        row = col = 0
        for name, value in measured:
            cell = QVBoxLayout()
            cell.setSpacing(z.px(1))
            for text, role in ((_breakable(value), "name"), (name, "small")):
                lab = _label(text, role)
                lab.setWordWrap(True)   # never wider than its column (W8 F4: the Regions reasons widened the pane)
                cell.addWidget(lab)
                if values is not None and role == "name":
                    values.append(lab)
            # a sentence (why regions are out of date) takes a row of its own, not a third of one
            span = cols if len(value) > LONG_STAT else 1
            if col + span > cols:
                row, col = row + 1, 0
            grid.addLayout(cell, row, col, 1, span)
            col += span
        for c in range(cols):
            grid.setColumnStretch(c, 1)
        box.setToolTip("Measured from the hair mesh in the last cook (scene units shown in cm)")
        return box

    def _orphan_actions(self, props: dict) -> None:
        ids = list(props.get("orphan_ids") or [self._props_selection_id()])
        orphan_id = ids[0]
        row = QHBoxLayout()
        row.setSpacing(8)
        # t145: the locks Detect marked new or to check, its own group's nearest first; then "Other locks"
        targets = list(props.get("targets", [])) if len(ids) == 1 else []
        if targets:
            combo = _Combo()
            other = False
            for lock_id, name, match, tier in targets:
                if tier == "other" and not other:
                    other = True
                    if combo.count():
                        combo.insertSeparator(combo.count())
                    combo.addItem("Other locks...", None)
                    combo.model().item(combo.count() - 1).setEnabled(False)
                combo.addItem(f"{name}  ({match})" if match != "ok" else name, lock_id)
            reassign = self._button("  Give settings to", "git-merge", "Give its settings to this lock (usually a new"
                                    " lock that is the same piece renamed or reshaped); the lock keeps its own"
                                    " settings the missing lock does not set")
            keep = MN.keep_name_box(self, next((r["name"] for r in self._selected_rows()
                                                if r.get("id") == orphan_id), str(orphan_id)))
            self._props_lay.addWidget(keep)
            reassign.clicked.connect(lambda: combo.currentData() is not None
                                     and self._fire("reassign_orphan", orphan_id, combo.currentData(),
                                                    keep_name=keep.isChecked()))
            row.addWidget(combo, stretch=1)
            row.addWidget(reassign)
        many = len(ids) > 1
        delete = self._button(f"  Delete {len(ids)}" if many else "  Delete", "trash",
                              ("Forget them and their settings" if many else "Forget it and its settings")
                              + " (Del; Ctrl+Z brings " + ("them" if many else "it") + " back)")
        delete.clicked.connect(lambda: self._fire("delete_orphans", ids))
        if not targets:
            row.addStretch(1)
        row.addWidget(delete)
        holder = QWidget()
        holder.setLayout(row)
        self._props_lay.addWidget(holder)
        self._props_lay.addSpacing(self.z.px(14))

    def _delete_key(self) -> None:
        """Del in the tree: an effect / mask, a layer, the selected drawn locks or missing locks."""
        ST.delete(self) or SP.delete_selected(self)

    def _props_selection_id(self) -> Any:
        items = self._tree.selectedItems()
        return items[0].data(COL_NAME, ROLE_ROW)["id"] if items else None

    def hold_note(self, note: str) -> None:
        """`note` goes in front of the next message (a value clamped on its way to the node)."""
        self._held_note = note

    def flush_note(self) -> None:
        """The held note on its own, when the commit said nothing."""
        if self._held_note:
            self.set_message("", warn=True)

    def set_message(self, text: str, error: bool = False, warn: bool = False) -> None:
        """The result line; it fades after MESSAGE_MS (errors stay twice as long). A state that lasts
        (isolate, strands, hidden locks at Publish) is told by the banner or the warning, not here."""
        if self._held_note:
            note, self._held_note = self._held_note, ""
            text, warn = (f"{note}; {text}" if text else note), True
        self._message_full = text or ""
        self._message_label.setToolTip("")
        self._fit_message()
        self._message_label.setStyleSheet(f"color: {TEXT_ERROR if error else (WARN if warn else TEXT_LABEL)};")
        if text:
            self._message_timer.start(MESSAGE_MS * (2 if error else 1))
        else:
            self._message_timer.stop()

    def message(self) -> str:
        return self._message_full if self._message_label.text() else ""

    BUSY_DELAY_MS = 150

    def set_busy(self, what: str | None) -> None:
        """A change is being made and cooked (None: done). The line shows only past BUSY_DELAY_MS, so a
        quick change draws nothing."""
        self._busy_on = bool(what)     # t212: Follow selection waits while a change cooks (shown or not yet)
        if what:
            self._busy_text = f"Cooking: {what}…"
            self._busy_timer.start(self.BUSY_DELAY_MS)
        else:
            self._busy_timer.stop()
            self._busy.setVisible(False)

    def _show_busy(self) -> None:
        self._busy_label.setText(self._busy_text)
        self._busy.setVisible(True)
        self._busy.repaint()

    def is_busy(self) -> bool:
        return self._busy.isVisible()

    def change_running(self) -> bool:
        """t212: a change is being made and cooked, from `set_busy`'s start (the line shows only after a moment)."""
        return bool(getattr(self, "_busy_on", False))

    # t212: the node menu and Follow selection (ui_nodepick)
    def follow_selection(self) -> bool:
        if not hasattr(self, "_follow"):
            self._follow = NP.follow_pref()
        return self._follow

    def set_follow_selection(self, on: bool) -> None:
        """The toggle: saved for this user (view state), the controller told; nothing is written to a node."""
        self._follow = bool(on)
        NP.save_follow(self._follow)
        self._fire("set_follow", self._follow)
        self._show_follow()
        self.set_message("Follow selection on: selecting a MONO Grooming node opens it here" if on else
                         "Follow selection off: the panel stays on this node")

    def _show_follow(self) -> None:
        """The toggle's look: checked and an accent icon while on (the panel's rule for a toggle that is on)."""
        btn = getattr(self, "_follow_btn", None)
        if btn is None:
            return
        on = self.follow_selection()
        if btn.isChecked() != on:
            btn.blockSignals(True)
            btn.setChecked(on)
            btn.blockSignals(False)
        self._recolor_icon(btn, ACCENT if on else TEXT_LABEL)
        btn.setToolTip(NP.FOLLOW_TIP + (" (on)" if on else " (off)"))

    def pointer_held(self) -> bool:
        return NP.pointer_held()

    FOOT_WORDS_PX = 900   # v14: Detect locks / Update regions keep their words from this panel width (x scale)
    FOOT_LAST_PX = 860    # ... "Last published v003" from this one (narrower: the result line keeps the room)
    FOOT_STALE_PX = 560   # ... "Regions out of date" beside its icon from this one

    def _footer_words(self) -> None:
        """v14: Detect locks / Update regions with their words, "Regions out of date" and "Last published" beside,
        each while the panel has the room (narrower: the icons alone, the tooltips say the rest; the words never
        squeeze to "…")."""
        z, w = self.z, self.width()
        words = w >= z.px(self.FOOT_WORDS_PX)
        for b in (self._detect_btn, self._split_btn):
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if words
                                 else Qt.ToolButtonStyle.ToolButtonIconOnly)
            if b.property("words") != words:
                b.setProperty("words", words)
                b.style().unpolish(b)
                b.style().polish(b)
            side = max(24, z.px(28))
            if words:
                b.setMinimumSize(b.sizeHint().width(), side)
                b.setMaximumSize(16777215, side)
            else:
                b.setFixedSize(side, side)
        self._stale_text.setVisible(self._stale.isVisibleTo(self) and w >= z.px(self.FOOT_STALE_PX))
        self._last_pub.setVisible(bool(self._last_pub.text()) and w >= z.px(self.FOOT_LAST_PX)
                                  and not self._in_shot_btn.isVisibleTo(self))

    def _publish_words(self) -> None:
        """v14: the button names the version it writes ("Publish v004"); "Publish anyway" while armed."""
        v = self._version_edit.text().strip()
        ok = bool(re.fullmatch(r"v\d{3,}", v))
        armed = bool(self._publish_btn.property("armed"))
        self._publish_btn.setText("  Publish" + (f" {v}" if ok else "") + (" anyway" if armed else ""))

    def set_last_published(self, version: str) -> None:
        """v14: "Last published v003" before the version field (nothing before the first publish)."""
        self._last_pub.setText(f"Last published {version}" if version else "")
        self._last_pub.setToolTip("The newest version in 04_grooming/publish" if version else "")
        self._footer_words()

    def set_regions_stale(self, stale: bool, why: list[str] | None = None) -> None:
        """Out of date: a warning icon next to Update regions, the button in the warning colour, and the
        tooltip saying what changed since the last update."""
        self._stale.setPixmap(_lucide_pixmap("triangle-alert", self.z.px(16), WARN))
        since = ("Since the last update: " + "; ".join(why) + ". ") if why else ""
        tip = (f"Regions out of date. {since}Update regions gives each lock its growth area on the skin again"
               " (until then the hair grows from the old split)")
        self._stale.setToolTip(tip)
        self._split_btn.setToolTip("Update regions: " + (tip if stale else "give each lock its growth region on the"
                                   " skin again. Regions stay as they are until you update them, so an edit never"
                                   " moves another lock's hair"))
        self._stale.setVisible(stale)
        self._stale_text.setToolTip(tip)
        self._split_btn.setProperty("warn", bool(stale))
        self._split_btn.style().unpolish(self._split_btn)
        self._split_btn.style().polish(self._split_btn)
        self._footer_words()

    def set_display_state(self, mode: str, color_by: str) -> None:
        self._filling = True
        self._color_by = color_by
        self._display_combo.setCurrentIndex(max(0, self._display_combo.findData(mode)))
        shown = "influence" if self._influence_on and self._color_combo.findData("influence") >= 0 else color_by
        self._color_combo.setCurrentIndex(max(0, self._color_combo.findData(shown)))
        self._filling = False

    # v0.3 effects stack (ui_effects.py)
    def show_effects(self, rows: list[dict], head: dict) -> None:
        """The Effects tab's rows (top first) and its head's state."""
        E.show_effects(self, rows, head)

    def show_effects_tab(self) -> None:
        E.show_effects_tab(self)

    def open_row(self, key) -> None:
        """A5: the row whose cell was just picked opens its stack on the next show_tree."""
        self._open_key = tuple(key)

    def show_guides(self, state: dict) -> None:
        """A5: the open Guide stacks, refreshed in place when the effects change."""
        if ST.show_guides(self, state):
            self._tree_dirty = True   # items changed in place: the next show_tree builds again

    def clear_cell_marks(self) -> None:
        """A click on a row's name: no cell is picked any more, shown in place."""
        ST.clear_marks(self)

    def set_influence_state(self, name: str, on: bool) -> None:
        """Color by "Influence: <name>" (view state)."""
        E.set_influence_choice(self, name, on)

    def set_deform_state(self, wired: bool, on: bool) -> None:
        """Rest | Anim (W1, note 52): Anim greyed while no animated hair mesh is wired in."""
        MB.set_rest_anim(self, wired, on)

    def set_overlays(self, overlays: dict) -> None:
        """Display > Scalp and Source mesh as the controller has them (W1, note 56)."""
        self._overlays = {"scalp": bool(overlays.get("scalp")), "source": overlays.get("source", "off")}

    def set_shot_node(self, name: str, shot: str) -> None:
        """A shot's node (`name` its character): the primary goes to the Shot page, the version field goes with
        Publish. "": an asset's node, Publish again."""
        here = bool(name)
        if here:
            self.show_bones_review(None)        # what Publish was asking, for the node before
            self.set_publish_warning("")
        self._in_shot_btn.setToolTip(f"This node is {name} in shot {shot}: its hair is cached on the Shot page. The asset's groom is "
                                     "published from the asset's own node" if here else "")
        self._in_shot_btn.setVisible(here)
        self._publish_btn.setVisible(not here)
        self._version_edit.setVisible(not here)
        self._footer_words()

    def set_publish_version(self, version: str, note: str) -> None:
        """The proposed version; when there is none the field says to type one and why (tooltip)."""
        self._version_edit.setText(version)
        self._version_edit.setPlaceholderText("Version" if version else "vNNN?")
        self._version_edit.setToolTip(f"Publish version (vNNN). {note}" if note else "Publish version (vNNN)")

    def _show_banner(self) -> None:
        text = self._banner_texts["isolate"]
        self._banner_label.setText(text)
        self._banner.setVisible(bool(text))
        self._banner_btn.setToolTip("Show every lock again")

    def set_hair_mesh(self, wired: bool, why: str = "") -> None:
        """t151: without a hair mesh Detect locks is greyed out and one line under the message says why."""
        self._no_hair_label.setText("" if wired else why)
        self._no_hair_label.setToolTip("" if wired else why)
        self._no_hair_label.setVisible(not wired)
        self._detect_btn.setEnabled(bool(wired))
        self._detect_btn.setToolTip("Detect locks: find the locks in the hair mesh again; each keeps its id and settings"
                                    " by name, then root position, then shape" if wired else why)

    def set_isolate(self, text: str) -> None:
        """'' = every lock shown; else what the viewport shows alone."""
        self._banner_texts["isolate"] = text
        self._show_banner()
        self._isolate_btn.setChecked(bool(text))
        # on: the icon takes the accent too, not only the background (the tint alone was easy to miss)
        self._recolor_icon(self._isolate_btn, ACCENT if text else TEXT_LABEL)

    def set_shade_state(self, on: bool) -> None:
        """Quick shade as the node has it (t166): the toggle, and the overlay chip while it is on."""
        SH.set_shade_state(self, on, self._shade_overlay)

    def shade_overlay(self) -> float:
        return self._shade_overlay

    def refresh_shade_look(self, shade: dict | None = None) -> None:
        """t177: the Shading tab's rows after a write of the node's look (All locks), set in place."""
        SH.refresh_page(self, shade)
        shown = getattr(self, "_props_shown", None)
        if shade is not None and isinstance(shown, dict) and "shade" in shown:
            self._props_shown = dict(shown, shade=shade)   # the next refresh compares with what is on screen

    def set_shade_overlay(self, amount: float) -> None:
        """The lock colour over the hair colour, saved for this user and sent to the node (no undo step)."""
        self._shade_overlay = min(max(float(amount), 0.0), 1.0)
        prefs = load_prefs()
        prefs["shade_overlay"] = self._shade_overlay
        save_prefs(prefs)
        SH.set_shade_state(self, self._shade["button"].isChecked(), self._shade_overlay)
        self._fire("set_shade_overlay", self._shade_overlay)

    def set_xray_on(self, on: bool) -> None:
        """X-ray on: the locks not being edited are see-through bands; off: every lock as real strands."""
        self._xray_toggle.setChecked(bool(on))
        self._recolor_icon(self._xray_toggle, ACCENT if on else TEXT_LABEL)

    def set_publish_warning(self, text: str) -> None:
        """Next to Publish: hidden or isolated locks. The button turns amber and says the next click goes on."""
        self._warning_label.setText(text)
        self._warning.setVisible(bool(text))
        if text:
            self._warning_icon.setPixmap(_lucide_pixmap("triangle-alert", self.z.px(16), WARN))
        self._publish_btn.setProperty("armed", bool(text))
        self._publish_words()
        self._publish_btn.style().unpolish(self._publish_btn)
        self._publish_btn.style().polish(self._publish_btn)

    # v0.4 W3, the hair rig's bones (`ui_bones`, mockup A)
    def set_bones_on(self, on: bool) -> None:
        BN.set_bones_on(self, on)

    def show_bones_review(self, view: dict | None) -> None:
        BN.show_review(self, view)

    def set_bones_warning(self, text: str) -> None:
        BN.set_bones_warning(self, text)

    def filter_bones(self, on: bool) -> None:
        BN.filter_bones(self, on)

    def publish_warning(self) -> str:
        return self._warning_label.text() if self._warning.isVisibleTo(self) else ""

    def show_tools(self, cells: list[dict], strip: dict) -> None:
        """The Tool bar (one tool on, Paint dimmed with its reason) and the strip of the tool in hand (v0.2b)."""
        SP.show_tools(self, cells, strip)

    def set_paint_state(self, on: bool, brush: dict, reference: float | None = None) -> None:
        """Paint on / off and the brush: the strip of what the scalp shows, the legend."""
        L.set_paint_state(self, on, brush, reference)

    def show_settings(self, info: dict) -> None:
        """The settings page in the Properties column (the node's values, the undo cache)."""
        L.show_settings(self, info)

    def _on_item_renamed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._filling or column != COL_NAME:
            return
        self._tree_dirty = True   # the item's text is the typed one: the next show_tree builds again
        row = item.data(COL_NAME, ROLE_ROW) or {}
        if ST.renamed(self, row, item.text(COL_NAME).strip()):   # A5: an effect or its mask
            return
        if MN.renamed(self, row, item.text(COL_NAME).strip()):   # t147: a group, t247: a lock
            return
        if row.get("kind") == SEL_LAYER and item.text(COL_NAME).strip() != row.get("name"):
            name = item.text(COL_NAME).strip()
            QTimer.singleShot(0, lambda: self._fire("rename_layer", row["id"], name))

    def _drop_hint(self, text: str) -> None:
        self._drop_label.setText(f"Not here: {text}" if text else "")
        self._drop_label.setVisible(bool(text))

    # =====================================================================
    # Tree events
    # =====================================================================

    def _selected_rows(self) -> list[dict]:
        return [item.data(COL_NAME, ROLE_ROW) for item in self._tree.selectedItems()]

    def _on_tree_selection(self) -> None:
        if self._filling or getattr(self._tree, "_band", False):   # t178: a band drag sends its rows on the release
            return
        rows = [r for r in self._selected_rows() if r["kind"] != ORPHANS_ROW]
        self._settings_open = False
        orphans = [r["id"] for r in rows if r["kind"] == SEL_ORPHAN]
        if orphans and len(orphans) == len(rows):   # t145: several missing locks are one selection
            self._fire("select", SEL_ORPHAN, tuple(orphans))
            return
        current = self._tree.currentItem()
        current = current.data(COL_NAME, ROLE_ROW) if current is not None else None
        # t176: Ctrl+A (or a Shift range) also selects the layer and stack rows; they took the selection, and the
        # panel fell back to the Automatic layer alone. A layer or stack row wins only as the row clicked last
        locks = [r["id"] for r in rows if r["kind"] == SEL_LOCKS]
        groups = [r["id"] for r in rows if r["kind"] == SEL_GROUP]
        self._picked_groups = []
        if len(groups) > 1 or (groups and locks):
            # t178 (the user): Shift+click from one group to another kept the last group alone. The controller holds
            # one group, so several groups (or groups and locks) are their locks, and the group rows stay picked
            self._picked_groups = groups
            locks = self._locks_with_groups(locks, groups)
        if locks and (current is None or current.get("kind") in (SEL_LOCKS, SEL_GROUP, SEL_DEFAULTS)):
            self._fire("select", SEL_LOCKS, tuple(locks))
            return
        self._picked_groups = []
        if ST.selected(self, rows, current):   # A5: a stack row, through the row that owns it
            return
        layers = [r for r in rows if r["kind"] == SEL_LAYER]
        if layers:   # one layer at a time: the one clicked last
            pick = current if current in layers else layers[0]
            self._fire("select", SEL_LAYER, (pick["id"],))
            return
        if not rows:
            self._fire("select", SEL_NONE, ())
            return
        locks = [r["id"] for r in rows if r["kind"] == SEL_LOCKS]
        if locks:  # locks win over a group picked with them
            self._fire("select", SEL_LOCKS, tuple(locks))
        else:
            self._fire("select", rows[0]["kind"], (rows[0]["id"],) if rows[0]["kind"] != SEL_DEFAULTS else ())

    def _group_rows_locks(self, gid) -> list:
        """The lock ids under a group's row, in the tree's order."""
        out = []
        for (kind, lid), item in self._rows.items():
            parent = item.parent() if kind == SEL_LOCKS else None
            prow = parent.data(COL_NAME, ROLE_ROW) if parent is not None else None
            if prow and prow.get("kind") == SEL_GROUP and prow.get("id") == gid:
                out.append(lid)
        return out

    def _locks_with_groups(self, locks: list, groups: list) -> list:
        """`locks` and every lock of `groups`, each once, in the tree's order. An open group with some of its locks
        picked was only passed over (a band or a range through it): its other locks are not added."""
        want = set(locks)
        for gid in groups:
            own = self._group_rows_locks(gid)
            if not self._rows[(SEL_GROUP, gid)].isExpanded() or not want.intersection(own):
                want.update(own)
        return [lid for (kind, lid) in self._rows if kind == SEL_LOCKS and lid in want]

    def _targets(self, row: dict) -> tuple[str, list]:
        """The rows an eye / display click acts on: the selection when the clicked row is in it."""
        same = [r["id"] for r in self._selected_rows() if r["kind"] == row["kind"]]
        return row["kind"], same if row["id"] in same else [row["id"]]

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        row = item.data(COL_NAME, ROLE_ROW)
        if row["kind"] not in (SEL_GROUP, SEL_LOCKS):
            return
        if column == COL_STATUS and row.get("display"):   # the eye is the tree's own (mousePressEvent)
            menu = self._display_menu(row)
            menu.exec(self._tree.viewport().mapToGlobal(self._tree.visualItemRect(item).bottomRight()))

    def _menu(self, parent: QWidget | None = None) -> QMenu:
        return QMenu(parent or self)

    def _display_menu(self, row: dict, menu: QMenu | None = None) -> QMenu:
        menu = menu or self._menu()
        kind, ids = self._targets(row)
        for mode in (None,) + config.DISPLAY_MODES:
            action = menu.addAction(DISPLAY_LABELS[mode] if mode else "Node display (auto)")
            action.setCheckable(True)
            action.setChecked(row.get("display") == mode)
            action.triggered.connect(lambda _c=False, m=mode: self._fire("set_row_display", kind, ids, m))
        return menu

    def _row_menu(self, pos) -> None:
        item = self._tree.itemAt(pos)
        if item is None:
            return
        cell = ST.cell_at(self._tree, item, pos)
        if cell is not None:      # t231 (the user): a cell's right click is what can be added there
            SF.open_cell_menu(self, item.data(COL_NAME, ROLE_ROW), cell, self._tree.viewport().mapToGlobal(pos))
            return
        menu = self._menu()
        self._fill_row_menu(item, menu)
        if not menu.isEmpty():
            menu.exec(self._tree.viewport().mapToGlobal(pos))

    def _fill_row_menu(self, item, menu) -> None:
        """A row's menu: its right click, and the menu bar's Locks menu for the current row."""
        z = self.z
        row = item.data(COL_NAME, ROLE_ROW)
        if ST.menu(self, row, menu):   # A5: an effect, its mask
            return
        if row["kind"] == SEL_LAYER:
            L.layer_menu(self, row, menu)
            return
        if row["kind"] == SEL_LOCKS:     # t147: layout A (`ui_menus`)
            MN.lock_menu(self, item, row, menu)
            BN.row_menu(self, row, menu, self._targets(row)[1])   # v0.4 W3: Rename bones
        if row["kind"] == SEL_GROUP:
            MN.group_menu(self, item, row, menu)
        if row["kind"] == ORPHANS_ROW:   # t145: one short menu (it held a submenu per missing lock)
            n = item.childCount()
            every = [item.child(i).data(COL_NAME, ROLE_ROW)["id"] for i in range(n)]
            menu.addAction(_lucide_icon("list-checks", z.px(15)), f"Select all missing ({n})").triggered.connect(
                lambda: self._fire("select", SEL_ORPHAN, tuple(every)))
            menu.addAction(_lucide_icon("trash", z.px(15), TEXT_ERROR), f"Delete all missing ({n})").triggered.connect(
                lambda: self._fire("delete_all_orphans"))
        if row["kind"] == SEL_ORPHAN:
            _kind, ids = self._targets(row)
            if len(ids) == 1:
                targets = (self._props or {}).get("targets") if self._props_selection_id() == row["id"] else None
                if targets is None:
                    targets = self._ask("give_targets", row["id"]) or []
                MN.give_menu(self, row, menu, targets)   # t147: Keep the name first
            many = len(ids) > 1
            menu.addAction(_lucide_icon("trash", z.px(15)),
                           f"Delete {len(ids)} missing locks    Del" if many else "Delete missing lock    Del"
                           ).triggered.connect(lambda: self._fire("delete_orphans", list(ids)))


__all__ = ["GroomingUI", "Sz", "UI_SIZES", "houdini_scale", "load_prefs", "save_prefs"]
