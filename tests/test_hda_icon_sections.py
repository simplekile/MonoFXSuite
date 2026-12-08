"""The embedded node icons of MONO Grooming / Brow / Lash load in Houdini (t164, 2026-12-09): Houdini reads an icon
section by its name's extension and takes a name without one (`IconImage`) for a .pic, so a PNG stored as `IconImage`
drew no icon (`hou.qt.Icon` said it does not exist; SideFX's own `IconImage` sections are PIC). The PNG is stored under
a name ending in `.png`, the icon spec names that section, and the shelf names the same."""
from __future__ import annotations

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILDS = {"grooming": "tools/fx/grooming/build_hda.py", "brow": "tools/fx/brow/build_hda.py",
          "lash": "tools/fx/lash/build_hda.py"}


def _text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def _icon_section(text):
    consts = dict(re.findall(r'^([A-Z_]+) = "([^"]+)"', text, re.M))
    add = re.search(r'addSection\(("[^"]+"|[A-Z_]+), f[h]?\.read\(\)\)', text).group(1)
    add = add.strip('"') if add.startswith('"') else consts[add]
    if "setIcon(icon_spec(" in text:                       # grooming: built from the type, with ICON_SECTION
        spec = consts["ICON_SECTION"]
    else:
        spec = re.search(r'setIcon\("opdef:/mono::Sop/[a-z]+::0\.1\?([^"]+)"\)', text).group(1)
    assert 'setIcon("opdef:.' not in text                  # never relative: hou.qt.Icon cannot resolve it
    return add, spec


def test_every_embedded_png_icon_section_ends_in_png():
    for tool, rel in BUILDS.items():
        text = _text(rel)
        assert f"icons\", \"mono_{tool}.png\"" in text
        add, spec = _icon_section(text)
        assert add.lower().endswith(".png"), (tool, add)
        assert spec == add, (tool, spec, add)


def test_the_shelf_names_the_same_section():
    shelf = _text("toolbar/MonoFX.shelf")
    for tool, rel in BUILDS.items():
        add, _spec = _icon_section(_text(rel))
        for m in re.finditer(rf'icon="opdef:/mono::Sop/{tool}::0\.1\?([^"]+)"', shelf):
            assert m.group(1) == add, (tool, m.group(1))
