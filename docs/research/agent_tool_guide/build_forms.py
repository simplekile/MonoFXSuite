"""Lays the guide forms out for the agent test. Run: python docs/research/agent_tool_guide/build_forms.py <out folder>
t/ the how-tos only; c/ the generated controls only; p/ one page with everything; i/ the index and its small files."""
import shutil
import sys
from pathlib import Path

src, out = Path(__file__).parent / "samples", Path(sys.argv[1])
read = lambda p: p.read_text(encoding="utf-8")  # noqa: E731
howto = "\n".join(read(p) for p in sorted((src / "howto").glob("*.md")))
controls = "\n".join(read(src / "controls" / f"{n}.md") for n in ("panel", "properties", "menus", "viewport", "keys"))
overview = read(src / "index.md").split("## Read next")[0]
rule = "A control that is not on this page does not exist: say so, do not guess a place.\n\n"
for form, text in (("t", howto), ("c", controls), ("p", overview + rule + howto + "\n" + controls)):
    (out / form).mkdir(parents=True, exist_ok=True)
    (out / form / "guide.md").write_text(text, encoding="utf-8", newline="\n")
    print(form, len(text), "characters")
shutil.copytree(src, out / "i", dirs_exist_ok=True)
