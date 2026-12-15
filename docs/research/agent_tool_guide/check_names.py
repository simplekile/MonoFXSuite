"""Prototype (research, not shipped): every control a hand-written page names in `backticks` must be in the generated
reference. Run from the repo root after gen_controls.py: python docs/research/agent_tool_guide/check_names.py"""
import re
import sys
from pathlib import Path

root = Path(__file__).parent / "samples"
known = "\n".join(p.read_text(encoding="utf-8") for p in (root / "controls").glob("*.md"))
names = set(re.findall(r"\*\*(.+?)\*\* \(", known)) | set(re.findall(r"^\s*- ([^:\[\n]+?)(?= \[|:|$)", known, re.M))
bad = [(p.name, n) for p in [root / "index.md", *(root / "howto").glob("*.md")]
       for n in re.findall(r"`([^`]+)`", p.read_text(encoding="utf-8")) if "/" not in n and n not in names]
for page, name in bad:
    print(f"{page}: `{name}` is not a control of the tool")
print(f"{len(names)} known names, {len(bad)} unknown")
sys.exit(bool(bad))
