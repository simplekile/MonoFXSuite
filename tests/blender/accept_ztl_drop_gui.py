"""ZTL drag and drop in a real Blender window (docs/architecture/ztl_import.md). Not collected by pytest.

blender --factory-startup --enable-event-simulate --no-window-focus --window-geometry <x> <y> <w> <h>
        --python tests/blender/accept_ztl_drop_gui.py -- <out_dir> [<big_file.ztl> [pick]]

Windows only. The drop goes to the window's own OLE drop target, the call Explorer makes at the end of a
drag, and clicks and keys go through ``Window.event_simulate``: the mouse, the keyboard and the focus stay
with whoever works on the PC. Without a file: drop, click a subtool, the bar's buttons, undo, two files, a
broken one, File > Import, on small files made here. With one of 100 subtools or so: Esc while reading and
while building, undo, New File meanwhile, and Blender quits in the middle of an import (``out_dir/temp`` must
then hold no ``monofx_ztl_*``). With ``pick``: three of its subtools. They can run at the same time.
Pictures of the window and ``result.txt`` go to ``out_dir``; Blender closes at the end.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
import traceback
from ctypes import wintypes
from itertools import islice
from pathlib import Path

import bpy

SUITE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SUITE / "tools/fx/monofx_pipeline_blender"))
sys.path.insert(0, str(SUITE / "tests"))

import monofx_pipeline_blender  # noqa: E402
import ztl_sample as sample  # noqa: E402
from bpy_extras.view3d_utils import location_3d_to_region_2d  # noqa: E402
from monofx_pipeline_blender import ztl_import, ztl_pick  # noqa: E402

assert Path(monofx_pipeline_blender.__file__).resolve().is_relative_to(SUITE)

ARGS = sys.argv[sys.argv.index("--") + 1 :]
OUT = Path(ARGS[0])
BIG = ARGS[1] if len(ARGS) > 1 else ""
LINES: list[str] = []
FAILED: list[str] = []


def say(line: str) -> None:
    print(line, flush=True)
    LINES.append(line)
    (OUT / "result.txt").write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")


def check(name: str, ok: bool, detail: object = "") -> None:
    say(("PASS " if ok else "FAIL ") + name + ("" if detail == "" else f": {detail}"))
    if not ok:
        FAILED.append(name)


# ---------------------------------------------------------------------------
# A drop, as Explorer hands it over


class POINTL(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


ole32, shell32, user32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("shell32"), ctypes.WinDLL("user32")
ENTER = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, POINTL,
                           ctypes.POINTER(wintypes.DWORD))  # DragEnter and Drop
OVER = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.DWORD, POINTL, ctypes.POINTER(wintypes.DWORD))
LEAVE = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
MK_LBUTTON, COPY = 1, 1


def method(obj: int, index: int, kind):
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0]
    return kind(ctypes.cast(table, ctypes.POINTER(ctypes.c_void_p))[index])


def window_handle() -> int:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        pid, name = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        user32.GetClassNameW(hwnd, name, 64)
        if pid.value == os.getpid() and name.value == "GHOST_WindowClass" and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    return found[0]


def data_object(paths: list[str]) -> int:
    """An IDataObject with the files (all of one folder), made by the shell."""
    def pidl(path: str) -> int:
        out = ctypes.c_void_p()
        hr = shell32.SHParseDisplayName(ctypes.c_wchar_p(path), None, ctypes.byref(out), 0, None)
        assert hr == 0, (path, hex(hr & 0xFFFFFFFF))
        return out.value

    shell32.ILFindLastID.restype = ctypes.c_void_p
    shell32.ILFindLastID.argtypes = [ctypes.c_void_p]
    items = [pidl(os.path.normpath(p)) for p in paths]
    children = (ctypes.c_void_p * len(items))(*[shell32.ILFindLastID(i) for i in items])
    iid = (ctypes.c_ubyte * 16)()
    ole32.CLSIDFromString(ctypes.c_wchar_p("{0000010E-0000-0000-C000-000000000046}"), iid)
    out = ctypes.c_void_p()
    hr = shell32.SHCreateDataObject(ctypes.c_void_p(pidl(os.path.dirname(os.path.normpath(paths[0])))),
                                    len(items), children, None, iid, ctypes.byref(out))
    assert hr == 0, hex(hr & 0xFFFFFFFF)
    return out.value


class Drag:
    """Files held over the window at (x, y), in Blender's window coordinates."""

    def __init__(self, paths, x: int, y: int) -> None:
        self.hwnd = window_handle()
        user32.GetPropW.restype = ctypes.c_void_p
        user32.GetPropW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
        self.target = user32.GetPropW(self.hwnd, "OleDropTargetInterface")
        assert self.target, "the window has no drop target"
        self.data = data_object([str(p) for p in paths])
        rect = wintypes.RECT()
        user32.GetClientRect(self.hwnd, ctypes.byref(rect))
        self.point = POINTL(x, rect.bottom - 1 - y)
        user32.ClientToScreen(self.hwnd, ctypes.byref(self.point))
        self.effect = wintypes.DWORD(COPY)
        move(x, y)
        method(self.target, 3, ENTER)(self.target, self.data, MK_LBUTTON, self.point, ctypes.byref(self.effect))

    def over(self) -> int:
        self.effect.value = COPY
        method(self.target, 4, OVER)(self.target, MK_LBUTTON, self.point, ctypes.byref(self.effect))
        return self.effect.value

    def drop(self) -> None:
        self.effect.value = COPY
        method(self.target, 6, ENTER)(self.target, self.data, 0, self.point, ctypes.byref(self.effect))
        method(self.data, 2, LEAVE)(self.data)  # Release

    def leave(self) -> None:
        method(self.target, 5, LEAVE)(self.target)
        method(self.data, 2, LEAVE)(self.data)


# ---------------------------------------------------------------------------
# The window


MOUSE = [0, 0]


def window() -> bpy.types.Window:
    return bpy.context.window_manager.windows[0]


def move(x: int, y: int) -> None:
    MOUSE[:] = [x, y]
    window().event_simulate("MOUSEMOVE", "NOTHING", x=x, y=y)


def key(kind: str, ctrl: bool = False, shift: bool = False) -> None:
    x, y = MOUSE
    for value in ("PRESS", "RELEASE"):
        window().event_simulate(kind, value, x=x, y=y, ctrl=ctrl, shift=shift)


def click(x: int, y: int) -> None:
    move(x, y)
    key("LEFTMOUSE")


def middle(area_type: str) -> tuple[int, int]:
    area = next(a for a in window().screen.areas if a.type == area_type)
    region = next(r for r in area.regions if r.type == "WINDOW")
    return region.x + region.width // 2, region.y + region.height // 2


def picture(name: str) -> None:
    with bpy.context.temp_override(window=window()):
        bpy.ops.screen.screenshot(filepath=str(OUT / f"{name}.png"), check_existing=False)


def importing() -> bool:
    return any("ztl" in op.bl_idname.lower() for op in window().modal_operators)


def scene_names() -> list[str]:
    return sorted(o.name for o in bpy.context.scene.objects)


def leftovers() -> list[str]:
    """What an import that ended without a result must not leave."""
    found = [p.name for p in Path(bpy.app.tempdir).glob("monofx_ztl_*")]
    found += [m.name for m in bpy.data.meshes if m.name not in ("Cube",)]
    found += [c.name for c in bpy.data.collections if c.name != "Collection"]
    return found + (["job"] if ztl_import._JOB else [])


def area_view() -> bpy.types.RegionView3D:
    return next(a for a in window().screen.areas if a.type == "VIEW_3D").spaces.active.region_3d


def orbit_view():
    return tuple(round(v, 4) for v in area_view().view_rotation)


# ---------------------------------------------------------------------------
# The steps: a yield waits that long, or until it is true


def small_steps():
    uvs = [[(0.0, 0.0), (0.5, 0.0), (0.5, 0.25), (0.0, 0.25)]] * 6
    tool = sample.write_ztl(OUT / "Nhân vật.ztl", [
        sample.cube(r"E:\高模\耳朵", levels=3, uvs=uvs, groups=[1, 1, 2, 2, 3, 9], paint=(255, 0, 51)),
        sample.pyramid("temp_01", levels=2)])
    other = sample.write_ztl(OUT / "prop.ztl", [sample.pyramid("spike", levels=2)])
    bpy.data.objects.remove(bpy.data.objects["Cube"])  # it stands where the subtools come in
    with bpy.context.temp_override(window=window()):
        bpy.ops.ed.undo_push(message="Start")
    empty = scene_names()
    spot = middle("VIEW_3D")

    drag = Drag([tool], *spot)
    yield 0.4
    effect = drag.over()
    yield 0.4
    picture("01_drag_over")
    check("the 3D View takes the drag", drag.over() == COPY, effect)
    drag.leave()
    yield 0.3

    view = next(a for a in window().screen.areas if a.type == "VIEW_3D").spaces.active
    view.shading.color_type = "VERTEX"
    yield from drop([tool], spot)
    picture("02_previews")
    check("a drop shows the previews, no dialog", len(shown()) == 2 and not window().view_layer.objects.selected[:])
    check("in a shading that tells picked ones", view.shading.color_type == "MATERIAL")
    check("the bar is there", bar_part("IMPORT") is not None and bar_part("DONE") is not None)

    yield from pick([0], spot)
    click(*bar_part("DONE"))
    yield 0.6
    picture("08_done")
    check("Done takes the rest away, the imported one stays", not shown() and len(scene_names()) == len(empty) + 1,
          scene_names())
    check("the view has its shading back", view.shading.color_type == "VERTEX")
    seen = []
    for _ in range(6):  # Done, the import, the click, the previews
        key("Z", ctrl=True)
        yield 0.6
        seen.append((len(shown()), len(window().view_layer.objects.selected)))
        if scene_names() == empty:
            break
    check("undo goes back a step at a time", scene_names() == empty and seen == [(1, 0), (2, 1), (2, 0), (0, 0)], seen)

    yield from drop([tool, other], middle("OUTLINER"))
    check("two files on the Outliner", sorted(c.name for c in ztl_import.preview_collections())
          == ["Nhân vật (preview)", "prop (preview)"], scene_names())
    yield 0.3
    move(*bar_part("IMPORT"))
    yield 0.8
    picture("09_import_all_hover")
    click(*bar_part("IMPORT"))
    yield lambda: not shown() and not importing()
    yield 0.6
    check("Import All brings in both files", sorted(c.name for c in bpy.data.collections if c.name != "Collection")
          == ["Nhân vật", "prop"], scene_names())
    key("Z", ctrl=True)
    yield 0.6
    check("Ctrl+Z gives the previews back", sum(n.endswith("(preview)") for n in scene_names()) == 3, scene_names())
    move(*spot)
    yield 0.2
    click(*bar_part("DONE"))
    yield 0.6
    check("Cancel leaves the scene as it was", scene_names() == empty and not leftovers(), leftovers())

    drag = Drag([tool], *middle("PROPERTIES"))
    yield 0.4
    drag.over()
    yield 0.3
    drag.drop()
    yield 0.8
    picture("05_dropped_on_properties")
    key("ESC")
    yield 0.4
    check("a drop on the Properties editor does nothing", scene_names() == empty and not importing())

    bad = OUT / "broken.ztl"
    bad.write_bytes(b"not a tool" * 50)
    drag = Drag([bad], *spot)
    yield 0.4
    drag.over()
    yield 0.2
    drag.drop()
    yield 0.2
    yield lambda: not importing()
    yield 0.6
    picture("06_broken_file")
    check("a broken file leaves nothing", scene_names() == empty and not importing() and not leftovers(), leftovers())
    key("ESC")
    yield 0.4

    # File > Import, with the file browser inside this window and not in one of its own.
    bpy.context.preferences.view.filebrowser_display_type = "SCREEN"
    with bpy.context.temp_override(window=window()):
        bpy.ops.wm.mono_fx_ztl_import("INVOKE_DEFAULT")
    yield 1.0
    area = next(a for a in window().screen.areas if a.type == "FILE_BROWSER")
    params = area.spaces.active.params
    params.directory = str(OUT).encode()
    params.filename = other.name
    yield 1.0
    picture("07_file_import")
    with bpy.context.temp_override(window=window(), area=area,
                                   region=next(r for r in area.regions if r.type == "WINDOW")):
        bpy.ops.file.execute()
    yield lambda: len(scene_names()) > len(empty)
    yield 0.6
    check("File > Import", scene_names() == sorted([*empty, "spike"]), scene_names())
    key("Z", ctrl=True)
    yield 0.6


def drop(paths, spot):
    """Let the files go there and wait for their previews."""
    drag = Drag(paths, *spot)
    yield 0.4
    drag.over()
    yield 0.2
    drag.drop()
    began = time.time()
    yield lambda: shown() and not importing()
    say(f"     previews after {time.time() - began:.1f} s")
    yield 0.8


def shown() -> dict:
    return {ob[ztl_import.TAG_PREVIEW]["subtool"]: ob for ob in bpy.context.scene.objects
            if ob.get(ztl_import.TAG_PREVIEW)}


def view_area():
    area = next(a for a in window().screen.areas if a.type == "VIEW_3D")
    return area, next(r for r in area.regions if r.type == "WINDOW")


def bar_part(name: str):
    """The middle of a button of the bar in the window, None when it is not drawn or is off."""
    rect = BAR.get(getattr(ztl_pick, name))
    region = view_area()[1]
    return rect and (round(region.x + rect[0] + rect[2] / 2), round(region.y + rect[1] + rect[3] / 2))


BAR: dict = {}


def spot_of(ob) -> tuple[int, int] | None:
    """A place in the window where this preview is in front, and round it too: Blender's click takes what is near."""
    near = [(0, 0), (8, 0), (-8, 0), (0, 8), (0, -8)]
    area, region = view_area()
    with bpy.context.temp_override(window=window(), area=area, region=region):
        for poly in list(ob.data.polygons)[:: max(1, len(ob.data.polygons) // 400)]:
            at = location_3d_to_region_2d(region, area.spaces.active.region_3d, ob.matrix_world @ poly.center)
            if at and 60 < at.x < region.width - 60 and 110 < at.y < region.height - 60 \
                    and all(ztl_pick.preview_under(bpy.context, (at.x + x, at.y + y)) == ob for x, y in near):
                return round(region.x + at.x), round(region.y + at.y)
    return None


def pick(wanted, spot):
    """Click the ``wanted`` subtools on the model, then Import on the bar."""
    names = []
    for n, i in enumerate(wanted):
        ob = shown()[i]
        names.append(ob[ztl_import.TAG_PREVIEW]["name"])
        at = spot_of(ob)
        check(f"subtool {i} can be clicked", at is not None, at)
        if at is None:
            return
        move(*at)
        yield 0.5
        picture(f"03_hover_{n}")
        check("the label at the cursor", "faces" in ztl_pick._HOVER["text"], ztl_pick._HOVER["text"])
        key("LEFTMOUSE", shift=n > 0)
        yield 0.5
    picture("04_picked")
    chosen = {o[ztl_import.TAG_PREVIEW]["subtool"] for o in window().view_layer.objects.selected}
    check("the clicked ones are selected", chosen == set(wanted), chosen)
    orange = {i for i, o in shown().items() if o.material_slots[0].material.name == ztl_import.PICKED[0]}
    check("and orange", orange == set(wanted), orange)
    count = len(shown())
    click(*bar_part("OPTIONS"))
    yield 0.8
    picture("04_options")
    key("ESC")
    yield 0.4
    move(*bar_part("BAR"))
    yield 0.2
    text_side = BAR[ztl_pick.BAR]
    region = view_area()[1]
    words = round(region.x + text_side[0] + 12), round(region.y + text_side[1] + text_side[3] / 2)
    for at in (words, bar_part("IMPORT")):  # Blender looks for a tooltip; on the words there is none
        move(*at)
        yield 1.5
    picture("04_tooltip")
    click(*words)
    yield 0.4
    check("a click on the bar itself leaves the selection", len(window().view_layer.objects.selected) == len(wanted))
    began = time.time()
    click(*bar_part("IMPORT"))
    yield importing
    yield 0.2
    picture("04_reading")
    yield lambda: not importing()
    say(f"     imported after {time.time() - began:.1f} s")
    yield 0.8
    move(*spot)
    yield 0.4
    picture("04_imported")
    here = [o.name for o in bpy.context.scene.objects if o.get(ztl_import.TAG_LEVEL)]
    check("only those come in, under their own names", sorted(here) == sorted(names), here)
    check("the rest is still there", len(shown()) == count - len(wanted), len(shown()))
    check("Import is off until more is picked", bar_part("IMPORT") is None and bar_part("DONE") is not None)


def drop_big(spot):
    """The drop only: its previews are being read."""
    drag = Drag([BIG], *spot)
    yield 0.4
    drag.over()
    yield 0.2
    drag.drop()
    yield importing


def import_all():
    click(*bar_part("IMPORT"))
    yield importing


def big_steps():
    empty = scene_names()
    spot = middle("VIEW_3D")

    yield from drop_big(spot)
    job = ztl_import._JOB
    yield lambda: len(job.items) > 0
    check("still reading when Esc is pressed", not job.building)
    key("ESC")
    yield lambda: not importing()
    yield 0.5
    picture("13_cancelled")
    check("Esc while reading leaves nothing", scene_names() == empty and not leftovers(), leftovers())
    check("Esc while reading stops the readers", all(p.poll() is not None for p in job.workers))

    yield from drop([BIG], spot)
    count = len(shown())
    with_previews = scene_names()
    yield from import_all()
    job = ztl_import._JOB
    move(*spot)
    before = orbit_view()
    key("NUMPAD_4")
    yield 0.4
    picture("11_reading")
    check("the view still turns while reading", orbit_view() != before)
    drag = Drag([BIG], *spot)
    yield 0.2
    drag.over()
    drag.drop()
    yield 0.4
    picture("12_second_drop")
    check("a second drop meanwhile starts nothing", ztl_import._JOB is job and len(window().modal_operators) == 1,
          [op.bl_idname for op in window().modal_operators])
    yield lambda: ztl_import._JOB is not None and ztl_import._JOB.built >= 5
    picture("14_building")
    built = len(scene_names())
    key("Z", ctrl=True)
    yield 0.3
    check("Ctrl+Z while building is held back", importing() and len(scene_names()) >= built)
    key("ESC")
    yield lambda: not importing()
    yield 0.5
    check("Esc while building takes the built ones away, not the previews", scene_names() == with_previews
          and not list(Path(bpy.app.tempdir).glob("monofx_ztl_*")))

    yield from import_all()
    yield 0.3
    with bpy.context.temp_override(window=window()):
        bpy.ops.ed.undo_push(message="Before")  # a script's change is no undo step of its own
        bpy.ops.mesh.primitive_uv_sphere_add("EXEC_DEFAULT", True)
    yield 0.3
    added = "Sphere" in scene_names()
    key("Z", ctrl=True)
    yield 0.4
    check("undo works while reading, the import goes on",
          added and "Sphere" not in scene_names() and importing() and not ztl_import._JOB.building)
    job, building = ztl_import._JOB, 0.0
    worst, last = 0.0, time.time()
    while importing():
        yield 0.0
        now = time.time()
        worst, last = max(worst, now - last), now
        building = building or (now if job.building else 0.0)
    say(f"     building took {time.time() - building:.1f} s, longest wait between two ticks {worst:.1f} s")
    yield 1.0
    check("the big file comes in whole", not shown() and len(scene_names()) - len(empty) == count, f"{count} objects")
    picture("15_big_imported")
    began = time.time()
    key("Z", ctrl=True)
    yield 1.0
    check("Ctrl+Z gives the previews back", scene_names() == with_previews, f"{time.time() - began:.1f} s")
    began = time.time()
    key("Z", ctrl=True, shift=True)
    yield 1.0
    check("and Ctrl+Shift+Z the import", not shown() and len(scene_names()) - len(empty) == count,
          f"{time.time() - began:.1f} s")
    key("Z", ctrl=True)
    yield 1.0

    yield from import_all()
    yield lambda: ztl_import._JOB is not None and ztl_import._JOB.built >= 5
    folder = ztl_import._JOB.folder
    with bpy.context.temp_override(window=window()):
        bpy.ops.wm.read_homefile(app_template="")
    yield 1.0
    check("New File while building ends the import", ztl_import._JOB is None and not importing()
          and not folder.exists() and scene_names() == empty and not leftovers(), leftovers())

    yield from drop_big(middle("VIEW_3D"))
    yield lambda: ztl_import._JOB is not None and len(ztl_import._JOB.items) > 0
    say("     quitting while it reads")


def steps():
    yield 1.5
    if "pick" in ARGS[2:]:
        spot = middle("VIEW_3D")
        yield from drop([BIG], spot)
        picture("02_previews")
        began = time.time()
        for n in range(20):
            area, region = view_area()
            with bpy.context.temp_override(window=window(), area=area, region=region):
                ztl_pick.preview_under(bpy.context, (region.width * n / 20, region.height / 2))
        say(f"     looking under the cursor: {(time.time() - began) * 50:.1f} ms")
        order = sorted(shown().items(), key=lambda kv: -kv[1].dimensions.length)
        clickable = list(islice((i for i, ob in order if spot_of(ob)), 12))[::4]
        yield from pick(clickable, spot)
    else:
        yield from (big_steps() if BIG else small_steps())


# A running generator, not a timer's own loop: Blender draws and handles events between two steps.
STEPS = steps()
WAIT: list = [None, 0.0]


def job_state() -> str:
    """Once in some hundred runs an import never ended; this is to see why."""
    job = ztl_import._JOB
    if job is None:
        return "no job"
    return (f"workers {[p.poll() for p in job.workers]}, readers {[r.is_alive() for r in job.readers]}, "
            f"subtools {job.total}, read {len(job.items)}, waiting {list(job.events)[:3]}, errors {job.stderr[-3:]}")


def tick():
    try:
        if callable(WAIT[0]):
            if not WAIT[0]():
                if time.time() - WAIT[1] > 90:
                    raise TimeoutError(f"waited 90 s: {job_state()}")
                return 0.02
        WAIT[:] = [None, time.time()]
        value = next(STEPS)
        if callable(value):
            WAIT[:] = [value, time.time()]
            return 0.02
        return value
    except StopIteration:
        say("DROP ALL PASS" if not FAILED else f"DROP FAILED: {FAILED}")
    except Exception:
        say(traceback.format_exc())
        say("DROP FAILED: stopped")
        try:
            picture("99_stopped")
        except Exception:
            pass
    with bpy.context.temp_override(window=window()):
        bpy.ops.wm.quit_blender()
    return None


OUT.mkdir(parents=True, exist_ok=True)
bpy.context.preferences.view.show_splash = False
# Its own temp folder: on quitting, Blender writes quit.blend (Recover Last Session) over the artist's.
(OUT / "temp").mkdir(exist_ok=True)
bpy.context.preferences.filepaths.temporary_directory = str(OUT / "temp")
assert Path(bpy.app.tempdir).is_relative_to(OUT), bpy.app.tempdir
_draw = ztl_pick.MONOFX_GT_ztl_bar.draw


def draw_and_tell(self, context) -> None:
    """Blender gives no way to a gizmo from outside: the test takes the buttons' places as they are drawn."""
    _draw(self, context)
    BAR.clear()
    BAR.update(self.rects)


ztl_pick.MONOFX_GT_ztl_bar.draw = draw_and_tell
monofx_pipeline_blender.register()
bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
