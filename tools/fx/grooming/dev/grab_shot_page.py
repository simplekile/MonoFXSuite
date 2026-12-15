"""Offscreen grabs of the Shot page in every state worth judging, with Houdini's theme and fonts. No Houdini.

    python tools/fx/grooming/dev/grab_shot_page.py <out folder>

Writes <state>_w<width>_s<scale>.png and prints what is too small, cut or wider than the panel.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / ".claude/skills/dcc-panel-design/scripts")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtWidgets import QApplication  # noqa: E402

import grab_offscreen  # noqa: E402
import test_grooming_shot_page as T  # noqa: E402
from grooming_guide_gen import houdini_look  # noqa: E402
from test_grooming_effects_panel import EffectsAdapter, _state_module  # noqa: E402
from tools.fx.grooming import controller as ctl, ui as U  # noqa: E402


def project(root: Path) -> Path:
    for asset in ("char_Helen", "char_Robot", "char_Ata", "char_Crow"):
        (root / "01_assets/_characters" / asset).mkdir(parents=True)
    T._groom(root, "char_Helen", "v003")
    T._groom(root, "char_Robot", "v005")
    T._groom(root, "char_Ata", "v002", usable=False)
    names = ("char_Helen", "char_Helen_inst02", "char_Robot", "char_Ata", "char_Crow")
    T._anim(root, "v001", names, "sh025")
    T._anim(root, "v002", names, "sh025")
    (root / "02_shots/sh030/01_anim/publish/v001").mkdir(parents=True)
    for v in ("v001", "v002"):
        path = root / f"02_shots/sh025/01_anim/publish/{v}/publish_meta.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "playback_range": [1, 120]}))
    return root


def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    houdini_look(app)
    U.PREFS_PATH = os.path.join(tempfile.mkdtemp(), "prefs.json")
    bad = 0
    for scale in (1.0, 1.5):
        U.houdini_scale = lambda scale=scale: scale
        for width in (400, 760, 1100):
            root = project(Path(tempfile.mkdtemp()))
            adapter = EffectsAdapter()
            adapter.points_state, adapter.shot_work = _state_module(), T.Work(root, "sh025")
            own = adapter.node
            adapter.find_nodes = lambda a=adapter, own=own: [own] + [s["node"] for s in a.shot_work.nodes.values()]
            ui = U.GroomingUI()
            ui.background = lambda work, done: done(work(), None)
            c = ctl.GroomController(adapter, ui)
            ctl.bind(ui, c)
            c.set_node(adapter.node)
            ui.resize(int(width * scale), int(760 * scale))
            ui.show()
            app.processEvents()

            def shot(name: str) -> None:
                nonlocal bad
                for _ in range(6):
                    app.processEvents()
                ui.grab().save(str(out / f"{name}_w{width}_s{scale}.png"))
                _lines, small, wide = grab_offscreen.inventory(ui, int(24 * scale))
                for line in small + wide:
                    bad += 1
                    print(f"{name} w{width} s{scale}: {line}")

            work, page = adapter.shot_work, ui._shot_page
            shot("groom")
            ui.set_shot_node("char_Helen", "sh025")
            shot("0_groom_of_a_shot")
            ui.set_shot_node("", "")
            ui._page_cells["shot"].click()
            shot("1_first")
            # the mockup's mix: Helen's anim is newer, her clone waits, Robot done
            work.rest["char_Helen"] = ["hair_front_02", "hair_nape_07"]
            c.shot_select(["char_Helen"], "char_Helen")
            c.shot_run(only_build=True)
            c.shot_select(["char_Helen", "char_Robot"], "char_Robot")
            c.shot_run()
            work.nodes["/obj/char_Helen_groom/mono_grooming"]["anim"] = "v001"
            c._shot_names = ("char_Helen", "char_Helen_inst02")
            c._shot_current = "char_Helen"
            c.shot_refresh()
            ui.shot_message("")
            shot("2_mixed")
            real = page._pump

            def pump() -> None:
                if page.run_text.toolTip() == "Caching char_Helen_inst02, frame 46 of 120":
                    shot("3_running")
                real()
            page._pump = pump
            c._shot_memory()["pace"].update({"char_Helen": 1.6, "char_Helen_inst02": 1.6})
            work.rest["char_Helen_inst02"] = []
            page.primary.click()
            page._pump = real
            work.rest["char_Helen_inst02"] = ["hair_front_02"]
            work.fail["char_Robot"] = "cache"
            T._anim(root, "v003", ("char_Helen", "char_Helen_inst02", "char_Robot", "char_Ata"), "sh025")
            c.shot_refresh(fresh=True)
            page.primary.click()
            shot("4_failed_and_held")
            work.fail.clear()
            work.off = {"char_Robot": "the anim's hair is 658 m from the animated scalp: check the anim publish"}
            c.shot_select(["char_Robot"], "char_Robot")
            page.primary.click()
            shot("6_hair_off_head")
            work.file = f"{root.as_posix()}/01_assets/_characters/char_Helen/04_grooming/x.hip"
            c.shot_refresh(fresh=True)
            ui.shot_message("")
            shot("5_no_shot")
            ui.close()
    return bad


if __name__ == "__main__":
    print("problems:", main(Path(sys.argv[1])))
