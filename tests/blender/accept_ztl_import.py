"""ZTL import (docs/architecture/ztl_import.md). Needs Blender; not collected by pytest.

blender -b --factory-startup --python-exit-code 1 --python tests/blender/accept_ztl_import.py -- <out_dir> [<file.ztl> [faces]]

Without a file: the operators, the drop handler, cancel and errors on small files made here. With one:
that file only, at most ``faces`` a subtool (0: highest level; ``preview``: the light previews): time,
memory, problems, a front picture.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import bpy

SUITE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SUITE / "tools/fx/monofx_pipeline_blender"))
sys.path.insert(0, str(SUITE / "tests"))

import monofx_pipeline_blender  # noqa: E402
import ztl_sample as sample  # noqa: E402
from monofx_pipeline_blender import ztl_import, ztl_pick  # noqa: E402

assert Path(monofx_pipeline_blender.__file__).resolve().is_relative_to(SUITE)

ARGS = sys.argv[sys.argv.index("--") + 1 :]
OUT = Path(ARGS[0])
FAILED: list[str] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + ("" if detail == "" else f": {detail}"))
    if not ok:
        FAILED.append(name)


def run(path, **kw) -> str:
    """The operator's result, or the error it reported."""
    try:
        return next(iter(bpy.ops.wm.mono_fx_ztl_import(filepath=str(path), **kw)))
    except RuntimeError as exc:
        return str(exc)


def leftovers() -> list[str]:
    return [p.name for p in Path(bpy.app.tempdir).glob("monofx_ztl_*")]


def rounded(values, digits: int = 3) -> tuple:
    return tuple(round(v, digits) for v in values)


def small_files() -> None:
    uvs = [[(0.0, 0.0), (0.5, 0.0), (0.5, 0.25), (0.0, 0.25)]] * 6
    tool = sample.write_ztl(OUT / "Nhân vật.ZTL", [
        sample.cube(r"E:\高模\耳朵", levels=3, uvs=uvs, groups=[1, 1, 2, 2, 3, 9], paint=(255, 0, 51)),
        sample.pyramid("temp_01", levels=2),
        sample.Sample("folder"),
        sample.pyramid("temp_01"),
    ])
    before = bpy.context.scene.objects[:]
    check("import finishes", run(tool, detail="0", scale=0.5) == "FINISHED")
    coll = bpy.data.collections.get("Nhân vật")
    names = [o.name for o in coll.objects] if coll else []
    check("collection named after the file, objects after the subtools",
          names == ["耳朵", "temp_01", "temp_01.001"], names)
    cube, pyramid = coll.objects[0], coll.objects[1]
    me = cube.data
    found = (len(me.polygons), len(pyramid.data.polygons), cube["zbrush_level"])
    check("the highest level", found == (96, 16, "3/3"), found)
    check("ZBrush's Y down is Blender's Z up", rounded(me.vertices[0].co) == (-0.5, -0.5, 0.5))
    check("faces turn outward", all(p.center.dot(p.normal) > 0 for p in me.polygons))
    check("UVs as stored", rounded(me.uv_layers["UVMap"].uv[1].vector) == (0.125, 0.0))
    sets = me.attributes[".sculpt_face_set"]
    check("polygroups are face sets", sorted({v.value for v in sets.data}) == [1, 2, 3, 9])
    color = me.color_attributes["Col"]
    check("polypaint", rounded(color.data[0].color_srgb) == (1.0, 0.0, 0.2, 1.0), color.data_type)
    check("polypaint in the material", len(me.materials) == 1 and not pyramid.data.materials)
    check("smooth", all(p.use_smooth for p in me.polygons))
    check("the imported ones are selected", set(bpy.context.selected_objects) == set(coll.objects)
          and bpy.context.view_layer.objects.active == cube)
    check("the scene's own objects stay", all(o.name in bpy.context.scene.objects for o in before))
    check("no temporary files left", not leftovers(), leftovers())

    check("again, lowest level, V flipped", run(tool, detail="1", flip_v=True) == "FINISHED")
    again = bpy.context.view_layer.objects.active
    check("a second import is beside the first", again != cube and len(again.data.polygons) == 6)
    check("V flipped", rounded(again.data.uv_layers["UVMap"].uv[0].vector) == (0.0, 1.0))
    check("one polypaint material", again.data.materials[0] == me.materials[0])

    two = sample.write_ztl(OUT / "b.ztl", [sample.cube("b")], kinds=(11, 84, 19))
    result = run(two, directory=str(OUT), files=[{"name": two.name}, {"name": tool.name}], detail="1")
    picked = [o.name for o in bpy.context.selected_objects]
    check("two files in one drop", result == "FINISHED" and "b" in bpy.data.collections and len(picked) == 4, picked)

    def counts() -> list[int]:
        return [len(x) for x in (bpy.data.objects, bpy.data.meshes, bpy.data.collections)]

    had = counts()
    bad = OUT / "bad.ztl"
    bad.write_bytes(b"not zbrush" * 50)
    said = run(bad)
    check("a file that is not ZBrush's", "Not a ZBrush file" in said, said.strip())
    check("no such file", "Pick a .ztl file" in run(OUT / "gone.ztl"))
    ztl_import.BUILD_SECONDS = 0.0  # one subtool a tick, to stop between two
    for stop_at in ("reading", "building"):
        job = ztl_import.ZtlJob([str(tool)], 0, 0.1)
        job.start()
        while stop_at == "building" and job.built < 2:
            job.tick(bpy.context)
            time.sleep(0.01)
        job.cancel()
        check(f"cancel while {stop_at}", all(p.poll() is not None for p in job.workers) and not leftovers())
    check("nothing left of failed or cancelled imports", counts() == had, (had, counts()))


def picking() -> None:
    """Previews, then the selected ones, then more of them, then Done."""
    dense = sample.at_level(sample.cube("dense"), 8)
    tool = sample.write_ztl(OUT / "pick.ztl", [
        sample.cube(r"E:\高模\尾巴", levels=3), sample.Sample("folder"), sample.pyramid("same", levels=2),
        sample.pyramid("same", levels=3), sample.Sample("dense", *dense, paint=(255, 0, 51))])
    counted = (bpy.data.objects, bpy.data.meshes, bpy.data.collections)
    had = [len(x) for x in counted]
    objects, how, layer = bpy.data.objects, bpy.context.scene.monofx_ztl, bpy.context.view_layer

    def shown() -> dict:
        return {ob[ztl_import.TAG_PREVIEW]["subtool"]: ob for ob in objects if ob.get(ztl_import.TAG_PREVIEW)}

    def preview(scale: float = 0.5) -> dict:
        how.scale = scale
        check("preview", bpy.ops.wm.mono_fx_ztl_preview(filepath=str(tool)) == {"FINISHED"})
        layer.update()
        return shown()

    def select(*obs) -> None:
        for ob in objects:
            ob.select_set(ob in obs)
        layer.update()

    def picked(*obs, detail="250000", reduce=False) -> str:
        select(*obs)
        how.detail, how.reduce = detail, reduce
        known = set(objects)
        try:
            result = next(iter(bpy.ops.wm.mono_fx_ztl_picked()))
        except RuntimeError as exc:
            return str(exc)
        fresh[:] = [ob for ob in objects if ob not in known]
        return result

    fresh: list = []

    def looks() -> dict:
        return {i: ob.material_slots[0].material.name for i, ob in shown().items()}

    def words() -> tuple:
        said = ztl_pick.bar_words(bpy.context)
        return said["text"], said["import"], said["can_import"], said["done"]

    obs = preview()
    faces = {i: len(ob.data.polygons) for i, ob in obs.items()}
    check("a preview of every subtool, the lowest level", {k: faces[k] for k in (0, 2, 3)} == {0: 6, 2: 5, 3: 5}, faces)
    check("one without lower levels is reduced", 98304 == len(dense[1]) and 15000 < faces[4] < 35000, faces[4])
    check("a reduced one keeps its colour", rounded(obs[4].data.color_attributes["Col"].data[9].color_srgb)
          == (1.0, 0.0, 0.2, 1.0))
    check("previews in a collection of their own", [c.name for c in ztl_import.preview_collections()]
          == ["pick (preview)"] and "pick" not in bpy.data.collections)
    ghost, orange = ztl_import.GHOST[0], ztl_import.PICKED[0]
    check("all see-through, none selected",
          set(looks().values()) == {ghost} and not bpy.context.selected_objects, looks())
    check("the bar", words() == ("Click the subtools you need", "Import All 4", True, "Cancel"), words())
    select(obs[0], obs[3])
    check("selected ones turn orange", looks() == {0: orange, 2: ghost, 3: orange, 4: ghost}, looks())
    how.detail = "0"
    check("the bar counts them", words() == ("2 subtools, 164 faces", "Import 2", True, "Cancel"), words())
    select(obs[2])
    check("and only them", looks() == {0: ghost, 2: orange, 3: ghost, 4: ghost}, looks())
    how.scale = 1.0
    layer.update()
    check("Scale shows on the previews", rounded(obs[0].matrix_world @ obs[0].data.vertices[0].co) == (-1, -1, 1))
    how.scale = 0.5

    result = picked(obs[0], obs[3], detail="0")
    names = [(o.name, o.data.name, len(o.data.polygons), o["zbrush_level"]) for o in fresh]
    check("only the selected ones, at the detail asked for", result == "FINISHED" and sorted(names)
          == [("same", "same", 64, "3/3"), ("尾巴", "尾巴", 96, "3/3")], names)
    check("at the previews' scale", rounded(objects["尾巴"].data.vertices[0].co) == (-0.5, -0.5, 0.5))
    check("selected means picked: not the imported ones", not bpy.context.selected_objects)
    check("the others stay to pick from", sorted(shown()) == [2, 4]
          and [len(x) for x in counted] == [had[0] + 4, had[1] + 4, had[2] + 2], [len(x) for x in counted])
    check("the bar after an import", words() == ("2 imported, 2 left", "Import", False, "Done"), words())
    select()
    check("nothing selected: no import of the rest by accident", not bpy.ops.wm.mono_fx_ztl_picked.poll())
    result = picked(shown()[2])
    into = bpy.data.collections["pick"].objects
    check("more of them go to the same collection", result == "FINISHED" and len(into) == 3
          and "pick.001" not in bpy.data.collections, [o.name for o in into])
    check("counted together", words()[0] == "3 imported, 1 left", words())
    bpy.ops.wm.mono_fx_ztl_done()
    check("Done leaves the imported ones only", not shown() and not ztl_import.preview_collections()
          and [len(x) for x in counted] == [had[0] + 3, had[1] + 3, had[2] + 1], [len(x) for x in counted])
    check("no preview material left", not any(m.get(ztl_import.TAG_LOOK) for m in bpy.data.materials))

    preview()
    result = picked(*shown().values(), detail="1")
    check("the last ones: nothing left to pick from, so they are selected", result == "FINISHED"
          and not ztl_import.preview_collections() and set(bpy.context.selected_objects) == set(fresh) != set())

    obs = preview()
    ztl_import.preview_collections()[0].objects.link(objects["Cube"])
    result = picked(obs[4], detail="1")
    whole = fresh[0]
    check("without lower levels: whole", result == "FINISHED" and len(whole.data.polygons) == 98304)
    select(objects["Cube"])
    check("own objects are not previews", not bpy.ops.wm.mono_fx_ztl_picked.poll())
    bpy.ops.wm.mono_fx_ztl_done()
    check("an object put among the previews stays", "Cube" in objects and "pick (preview)" in bpy.data.collections
          and not ztl_import.preview_collections())
    obs = preview()
    result = picked(obs[4], detail="1", reduce=True)
    ob = fresh[0]
    check("or reduced", result == "FINISHED" and len(ob.data.polygons) < 35000 and ob["zbrush_level"] == "reduced")
    bpy.ops.wm.mono_fx_ztl_done()

    obs = preview()
    obs[4].hide_set(True)
    result = picked(detail="1")
    check("nothing selected at first: all that show", result == "FINISHED" and sorted(shown()) == [4]
          and len(fresh) == 3, sorted(shown()))
    bpy.ops.wm.mono_fx_ztl_done()

    obs = preview()
    select()
    job = ztl_import.ZtlJob([str(tool)], 0, 0.5, only={0: [0, 3]})
    job.start()
    while job.built < 1:
        job.tick(bpy.context)
        time.sleep(0.01)
    check("one of the two is built", not job.done and job.built == 1)
    job.cancel()
    check("cancel keeps the previews", sorted(shown()) == [0, 2, 3, 4] and ztl_pick.imported() == 0)
    sample.write_ztl(tool, [sample.cube("other")])
    said = picked(obs[0])
    check("a file that changed since", "moved or changed since the preview" in said, said.strip())
    bpy.ops.wm.mono_fx_ztl_done()
    check("previews removed", not ztl_import.preview_collections() and not shown())
    how.scale = 0.1


def drop_handler() -> None:
    handler = getattr(bpy.types, "MONOFX_FH_ztl", None)
    check("drop handler registered", handler is not None)
    check("it takes .ztl", handler.bl_file_extensions == ".ztl")
    window = bpy.context.window_manager.windows[0]
    takes = {}
    for area in window.screen.areas:
        with bpy.context.temp_override(window=window, area=area):
            takes[area.type] = handler.poll_drop(bpy.context)
    check("over the 3D View, not over the other editors",
          takes.pop("VIEW_3D", None) is True and not takes.get("PROPERTIES"), takes)


def memory() -> tuple[float, float]:
    """(now, peak) of this process, GB."""
    import ctypes
    import ctypes.wintypes as wt

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("faults", wt.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("peak", "now", "a", "b", "c", "d", "page", "peak_page")]

    c = Counters(cb=ctypes.sizeof(Counters))
    get = ctypes.windll.psapi.GetProcessMemoryInfo
    get.argtypes = [wt.HANDLE, ctypes.POINTER(Counters), wt.DWORD]
    ctypes.windll.kernel32.GetCurrentProcess.restype = wt.HANDLE
    get(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.now / 1e9, c.peak / 1e9


def real_file(path: Path, cap: int, preview: bool) -> None:
    job = ztl_import.ZtlJob([str(path)], cap, 0.1, reduce=preview, preview=preview)
    start = time.time()
    job.start()
    read = slowest = 0.0
    while not job.done:
        tick = time.time()
        job.tick(bpy.context)
        if job.building:
            slowest = max(slowest, time.time() - tick)
        else:
            read = time.time() - start
            time.sleep(0.05)
    print("TIME read %.1f s, build %.1f s (slowest subtool %.2f s)" % (read, time.time() - start - read, slowest))
    print("MEMORY now %.2f GB, peak %.2f GB |" % memory(), *job.report())
    objects = job.objects
    check("subtools came in", len(objects) > 0, f"{len(objects)}, {job.faces:,} faces")
    check("no problems", not job.problems, job.problems[:5])
    boxes = [o.bound_box for o in objects]
    lo = [min(c[i] for b in boxes for c in b) for i in range(3)]
    hi = [max(c[i] for b in boxes for c in b) for i in range(3)]
    size = max(b - a for a, b in zip(lo, hi))
    scene = bpy.context.scene
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type, cam.data.ortho_scale, cam.data.clip_end = "ORTHO", size * 1.05, size * 10
    cam.location = ((lo[0] + hi[0]) / 2, lo[1] - size * 3, (lo[2] + hi[2]) / 2)
    cam.rotation_euler = (1.5707963, 0, 0)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.color_type = "VERTEX"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x = scene.render.resolution_y = 900
    scene.render.filepath = str(OUT / f"{path.stem[:5]}_front.png")
    bpy.ops.render.render(write_still=True)


OUT.mkdir(parents=True, exist_ok=True)
monofx_pipeline_blender.register()
if len(ARGS) > 1:
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    detail = ARGS[2] if len(ARGS) > 2 else "1000000"
    real_file(Path(ARGS[1]), 1 if detail == "preview" else int(detail), detail == "preview")
else:
    drop_handler()
    small_files()
    picking()
    monofx_pipeline_blender.unregister()
    check("drop handler gone with the add-on", not hasattr(bpy.types, "MONOFX_FH_ztl"))
print("ACCEPT", "FAILED: " + ", ".join(FAILED) if FAILED else "ALL PASS")
sys.exit(1 if FAILED else 0)
