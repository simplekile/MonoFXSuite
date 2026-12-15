"""The MONO Grooming guide (`tools/fx/grooming/guide/`) must follow the panel.

- The control lists are made by `tests/grooming_guide_gen.py` from the panel itself: a control renamed, added or removed
  fails here until it is run again (`python tests/grooming_guide_gen.py`).
- A hand-written page names controls in `backticks`, and each must be in those lists; its links must open a page that
  exists. `panel.png` is not compared (fonts differ from PC to PC).
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "tools/fx/grooming/guide"
PAGES = [GUIDE / "index.md", *sorted((GUIDE / "howto").glob("*.md"))]
LINES_MAX = 22      # a how-to is one task, read in one look


def _text(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def test_control_lists_match_the_panel(tmp_path):
    # its own process: the generator sets the app's fonts, style and prefs file
    run = subprocess.run([sys.executable, str(ROOT / "tests/grooming_guide_gen.py"), str(tmp_path)], cwd=ROOT,
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert run.returncode == 0, run.stderr[-3000:]
    made = {p.name: _text(p) for p in tmp_path.glob("*.md")}
    kept = {p.name: _text(p) for p in (GUIDE / "controls").glob("*.md")}
    old = [n for n in sorted(made.keys() | kept.keys()) if made.get(n) != kept.get(n)]
    assert not old, f"{old} differ from the panel: run python tests/grooming_guide_gen.py, then check the how-tos"


def test_pages_name_only_controls_that_exist():
    lists = "\n".join(_text(p) for p in (GUIDE / "controls").glob("*.md"))
    known = set(re.findall(r"^\| \*\*(.+?)\*\*", lists, re.M))
    assert len(known) > 200
    bad = [(p.name, n) for p in PAGES for n in re.findall(r"`([^`]+)`", _text(p)) if n not in known]
    assert not bad


def test_links_open_and_the_index_lists_every_page():
    for p in PAGES:
        for link in re.findall(r"\]\(([^)#]+)\)", _text(p)):
            assert (p.parent / link).is_file(), f"{p.name}: {link}"
    index = _text(PAGES[0])
    rest = [f"howto/{p.name}" for p in PAGES[1:]] + [f"controls/{p.name}" for p in (GUIDE / "controls").glob("*.md")]
    assert not [r for r in rest if f"]({r})" not in index]


def test_each_how_to_has_the_same_parts_and_stays_short():
    for p in PAGES[1:]:
        t = _text(p)
        assert re.match(r"# .+\n\n\*.+", t), p.name
        assert "\nNeeds: " in t and "\nCheck: " in t, p.name
        assert len(t.splitlines()) <= LINES_MAX, f"{p.name}: {len(t.splitlines())} lines"
