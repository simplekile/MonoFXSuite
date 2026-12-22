"""ZTL drag and drop in a real Blender window (docs/architecture/ztl_import.md). Not collected by pytest.

blender --factory-startup --enable-event-simulate --no-window-focus --window-geometry <x> <y> <w> <h>
        --python tests/blender/accept_ztl_drop_gui.py -- <out_dir> [<big_file.ztl> [pick]]

Windows only. The drop goes to the window's own OLE drop target, the call Explorer makes at the end of a
drag, and keys go through ``Window.event_simulate``: the mouse, the keyboard and the focus stay with
whoever works on the PC. Without a file: the dialog, undo, two files, a broken one, File > Import, on small
files made here. With one of 100 subtools or so: Esc while reading and while building, undo, New File
meanwhile, and Blender quits in the middle of an import (``out_dir/temp`` must then hold no
``monofx_ztl_*``). With ``pick``: its previews, then three of them, the heaviest too. They can run at the same time.
Pictures of the window and ``result.txt`` go to ``out_dir``; Blender closes at the end.
"""

from __future__ import annotations

import ctypes
import os
import re
import sys
import time
import traceback
from ctypes import wintypes
from pathlib import Path

import bpy

SUITE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SUITE / "tools/fx/monofx_pipeline_blender"))
sys.path.insert(0, str(SUITE / "tests"))

import monofx_pipeline_blender  # noqa: E402
import ztl_sample as sample  # noqa: E402
from monofx_pipeline_blender import ztl_import  # noqa: E402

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
    empty = scene_names()
    spot = middle("VIEW_3D")

    drag = Drag([tool], *spot)
    yield 0.4
    effect = drag.over()
    yield 0.4
    picture("01_drag_over")
    check("the 3D View takes the drag", drag.over() == COPY, effect)
    drag.drop()
    yield 0.8
    picture("02_dialog")
    check("nothing is imported before the dialog is confirmed", scene_names() == empty and not importing())
    key("ESC")
    yield 0.5
    check("Esc closes the dialog, nothing comes in", scene_names() == empty and not leftovers(), leftovers())

    drag = Drag([tool], *spot)
    yield 0.4
    drag.over()
    yield 0.2
    drag.drop()
    yield 0.8
    key("RET")
    yield lambda: len(scene_names()) > len(empty)
    yield 0.6
    picture("03_imported")
    here = [o for o in scene_names() if o not in empty]
    check("Enter imports", here == ["temp_01", "耳朵"], here)
    check("the subtools are selected", sorted(o.name for o in window().view_layer.objects.selected) == here)
    check("the scene's own objects stay", set(empty) <= set(scene_names()))
    key("Z", ctrl=True)
    yield 0.6
    check("Ctrl+Z takes the whole import away", scene_names() == empty, scene_names())
    key("Z", ctrl=True, shift=True)
    yield 0.6
    check("Ctrl+Shift+Z brings it back", len(scene_names()) == len(empty) + 2, scene_names())
    key("Z", ctrl=True)
    yield 0.6

    drag = Drag([tool, other], *middle("OUTLINER"))
    yield 0.4
    drag.over()
    yield 0.2
    drag.drop()
    yield 0.8
    picture("04_dialog_two_files")
    key("RET")
    yield lambda: len(scene_names()) > len(empty)
    yield 0.6
    check("two files on the Outliner", sorted(c.name for c in bpy.data.collections if c.name != "Collection")
          == ["Nhân vật", "prop"], scene_names())
    key("Z", ctrl=True)
    yield 0.6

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
    yield 1.0
    picture("06_broken_file")
    check("a broken file leaves nothing", scene_names() == empty and not importing() and not leftovers(), leftovers())
    key("ESC")
    yield 0.4

    yield from pick(tool, spot, empty, [0])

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


def pick(path, spot, empty, wanted):
    """Previews first, then only the ``wanted`` subtools (numbers), from the menu of a right click."""
    drag = Drag([path], *spot)
    yield 0.4
    drag.over()
    yield 0.2
    drag.drop()
    yield 1.0
    was = area_view().view_location.copy()
    key("P")
    yield 0.5
    picture("20_dialog_pick")
    key("RET")
    began = time.time()
    yield lambda: ztl_import.preview_collections() and not importing()
    yield 1.0
    say(f"     previews after {time.time() - began - 1:.0f} s")
    picture("21_previews")
    previews = [o for o in bpy.context.scene.objects if o.get(ztl_import.TAG_PREVIEW)]
    location = area_view().view_location.copy()
    check("the view frames them", (location - was).length > 0.01)
    check("previews come in, none selected", len(previews) >= 2 and not window().view_layer.objects.selected[:])
    area = next(a for a in window().screen.areas if a.type == "VIEW_3D")
    side = next(r for r in area.regions if r.type == "UI")
    check("the sidebar opens on the MonoFX tab", side.width > 1 and side.active_panel_category == "MonoFX",
          (side.width, side.active_panel_category))
    names = []
    for ob in previews:
        tag = ob[ztl_import.TAG_PREVIEW]
        ob.select_set(tag["subtool"] in wanted)
        names += [tag["name"]] if tag["subtool"] in wanted else []
    with bpy.context.temp_override(window=window()):
        bpy.ops.ed.undo_push(message="Select")
    yield 0.5
    picture("22_selected")
    move(*spot)
    key("RIGHTMOUSE")
    yield 0.6
    picture("23_menu")
    key("I")
    yield 0.8
    picture("24_picked_dialog")
    key("RET")
    began = time.time()
    yield lambda: not ztl_import.preview_collections() and not importing()
    yield 0.6
    picture("25_picked")
    here = [o for o in scene_names() if o not in empty]
    check("only the picked ones come in, under their own names",
          sorted(re.sub(r"\.\d{3}$", "", o) for o in here) == sorted(names),
          f"{here} after {time.time() - began - 0.6:.0f} s")
    key("Z", ctrl=True)
    yield 0.6
    check("Ctrl+Z gives the previews back", len(scene_names()) == len(empty) + len(previews)
          and bool(ztl_import.preview_collections()))
    for _ in range(2):  # the selection, the previews
        key("Z", ctrl=True)
        yield 0.6
    check("and Ctrl+Z again takes them away", scene_names() == empty, scene_names())


def drop_big(spot):
    drag = Drag([BIG], *spot)
    yield 0.4
    drag.over()
    yield 0.2
    drag.drop()
    yield 2.0


def big_steps():
    empty = scene_names()
    spot = middle("VIEW_3D")

    yield from drop_big(spot)
    picture("10_big_dialog")
    key("RET")
    yield importing
    job = ztl_import._JOB
    before = orbit_view()
    key("NUMPAD_4")
    yield lambda: len(job.items) > 0
    picture("11_reading")
    check("the view still turns while reading", orbit_view() != before)
    drag = Drag([BIG], *spot)
    yield 0.2
    drag.over()
    drag.drop()
    yield 0.5
    picture("12_second_drop")
    check("a second drop meanwhile starts nothing", ztl_import._JOB is job and len(window().modal_operators) == 1,
          [op.bl_idname for op in window().modal_operators])
    check("still reading when Esc is pressed", job is not None and not job.building)
    key("ESC")
    yield lambda: not importing()
    yield 0.5
    picture("13_cancelled")
    check("Esc while reading leaves nothing", scene_names() == empty and not leftovers(), leftovers())
    check("Esc while reading stops the readers", all(p.poll() is not None for p in job.workers))

    yield from drop_big(spot)
    key("RET")
    yield lambda: ztl_import._JOB is not None and ztl_import._JOB.built >= 5
    picture("14_building")
    count = len(scene_names()) - len(empty)
    key("Z", ctrl=True)
    yield 0.3
    check("Ctrl+Z while building is held back", importing() and len(scene_names()) - len(empty) >= count)
    key("ESC")
    yield lambda: not importing()
    yield 0.5
    check("Esc while building takes the built ones away", scene_names() == empty and not leftovers(), leftovers())

    yield from drop_big(spot)
    key("RET")
    yield importing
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
    count = len(scene_names()) - len(empty)
    check("the big file comes in", count > 0, f"{count} objects")
    with bpy.context.temp_override(window=window(), area=next(a for a in window().screen.areas if a.type == "VIEW_3D"),
                                   region=next(r for a in window().screen.areas if a.type == "VIEW_3D"
                                               for r in a.regions if r.type == "WINDOW")):
        bpy.ops.view3d.view_axis(type="FRONT")
        bpy.ops.view3d.view_selected()
    yield 1.5
    picture("15_big_imported")
    began = time.time()
    key("Z", ctrl=True)
    yield 1.0
    check("Ctrl+Z takes the big import away", scene_names() == empty, f"{time.time() - began:.1f} s")
    began = time.time()
    key("Z", ctrl=True, shift=True)
    yield 1.0
    check("and Ctrl+Shift+Z brings it back", len(scene_names()) - len(empty) == count, f"{time.time() - began:.1f} s")
    key("Z", ctrl=True)
    yield 1.0

    yield from drop_big(spot)
    key("RET")
    yield lambda: ztl_import._JOB is not None and ztl_import._JOB.built >= 5
    job = ztl_import._JOB
    folder = job.folder
    with bpy.context.temp_override(window=window()):
        bpy.ops.wm.read_homefile(app_template="")
    yield 1.0
    check("New File while building ends the import", ztl_import._JOB is None and not importing()
          and not folder.exists() and scene_names() == empty and not leftovers(), leftovers())

    yield from drop_big(middle("VIEW_3D"))
    key("RET")
    yield lambda: ztl_import._JOB is not None and len(ztl_import._JOB.items) > 0
    say("     quitting while it reads")


def steps():
    yield 1.5
    if "pick" in ARGS[2:]:
        lowest = [s.faces_at(1) for s in ztl_import.reader.scan(BIG)]
        yield from pick(BIG, middle("VIEW_3D"), scene_names(), [0, 1, lowest.index(max(lowest))])
    else:
        yield from (big_steps() if BIG else small_steps())


# A running generator, not a timer's own loop: Blender draws and handles events between two steps.
STEPS = steps()
WAIT: list = [None, 0.0]


def tick():
    try:
        if callable(WAIT[0]):
            if not WAIT[0]():
                if time.time() - WAIT[1] > 180:
                    raise TimeoutError("waited 180 s")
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
monofx_pipeline_blender.register()
bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
