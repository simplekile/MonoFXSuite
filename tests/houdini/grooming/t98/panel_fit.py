"""t98 nit 8: the panel at UI scale 1.5 and 540 px (the docked width t97 saw), offscreen: does any control of the view
bar overlap another, and what is the panel's minimum width? Writes a grab and a JSON next to it.
    python panel_fit.py <out_dir> [scale] [width]"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
OUT = Path(sys.argv[1])
SCALE = float(sys.argv[2]) if len(sys.argv) > 2 else 1.5
WIDTH = int(sys.argv[3]) if len(sys.argv) > 3 else 540
OUT.mkdir(parents=True, exist_ok=True)

from tools.fx.grooming import ui as U  # noqa: E402
U.houdini_scale = lambda: SCALE
from tools.fx.grooming import controller as ctl  # noqa: E402
from tools.fx.grooming import spine as S  # noqa: E402
from test_grooming_spine_panel import SpineAdapter, _state_module  # noqa: E402

adapter = SpineAdapter()
adapter.points_state = _state_module()
ui = U.GroomingUI()
c = ctl.GroomController(adapter, ui)
ctl.bind(ui, c)
c.set_node(adapter.node)
ui.resize(WIDTH, 1100)
ui.show()
app.processEvents()
c.select_locks([1])
ui.set_selection(c.selection)
c.set_tool(S.TOOL_POINTS)
for _ in range(5):
    app.processEvents()
ui._deform_btn.setVisible(True)        # an animated mesh wired: the Deform toggle shows (t97's shot)
for _ in range(5):
    app.processEvents()


def rect(w):
    p = w.mapTo(ui, w.rect().topLeft())
    return [p.x(), p.y(), w.width(), w.height()]


items = {"display": ui._display_combo, "color": ui._color_combo, "deform": ui._deform_btn,
         "isolate": ui._isolate_btn, "xray": ui._xray_toggle}
rects = {k: rect(w) for k, w in items.items() if w.isVisible()}
overlaps = []
keys = list(rects)
for i, a in enumerate(keys):
    for b in keys[i + 1:]:
        ax, ay, aw, ah = rects[a]
        bx, by, bw, bh = rects[b]
        if ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah:
            overlaps.append([a, b])
res = {"scale": SCALE, "width": ui.width(), "min_width": max(ui.minimumWidth(), ui.minimumSizeHint().width()),
       "rects": rects, "overlaps": overlaps, "color_min": ui._color_combo.minimumWidth(),
       "display_min": ui._display_combo.minimumWidth()}
ui.grab().save(str(OUT / f"panel_s{SCALE:g}_w{WIDTH}.png"))
(OUT / f"panel_s{SCALE:g}_w{WIDTH}.json").write_text(json.dumps(res, indent=1), "utf-8")
print(json.dumps(res))
