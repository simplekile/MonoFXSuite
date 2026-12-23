"""
Read the subtools of a ZBrush ``.ztl`` into meshes, no ZBrush needed.

``ztl_reader`` decodes in Python processes of its own, so Blender stays usable meanwhile; then the
meshes are built here, a few a timer tick. Esc stops either part and leaves nothing behind.

A drop on the 3D View shows a light preview of every subtool, objects that know their place in the file
(``TAG_PREVIEW``), to pick from by eye (``ztl_pick``): the picked ones are then read at the detail asked
for and take their previews' place. File > Import reads the whole file at once.

The built arrays go to ``foreach_set`` as ``array.array``, never numpy: Blender 5.2.2 crashes at random
on numpy arrays there (docs/architecture/ztl_import.md).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from array import array
from collections import deque
from pathlib import Path
from typing import Collection, Dict, List, Optional

import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, StringProperty
from bpy.types import Context, FileHandler, Operator, OperatorFileListElement
from bpy_extras.io_utils import ImportHelper, poll_file_object_drop
from bpy_extras.view3d_utils import region_2d_to_location_3d

from . import ztl_reader as reader

COLOR = "Col"
MATERIAL = "ZTL_Polypaint"
TAG_MATERIAL = "monofx_ztl_polypaint"
TAG_LEVEL = "zbrush_level"
TAG_PREVIEW = "monofx_ztl_preview"  # on a preview: its place in the file; on its collection: the file
TAG_INTO = "monofx_ztl_into"  # on a preview collection: the collection its picked subtools go to
TAG_COUNT = "monofx_ztl_count"  # and how many did
TAG_LOOK = "monofx_ztl_look"  # on the two preview materials
GHOST = ("ZTL_Preview", (0.30, 0.38, 0.52, 0.30))
PICKED = ("ZTL_Preview_Picked", (0.90, 0.36, 0.04, 1.0))
PREVIEW_FACES = 25_000  # a preview of a subtool without lower levels is reduced to this
MAX_WORKERS = 4
HEAVY_FACES = 20_000_000
BUILD_SECONDS = 0.1  # of each timer tick: the window redraws, and takes Esc, between two
GB_PER_MILLION_FACES = 0.25  # measured in open files: 8 M faces 1.7 GB, 16 M 4.3 GB

DETAIL_ITEMS = [
    ("1", "Lowest Level", "The lowest subdivision level of every subtool"),
    ("250000", "250 K Faces", "The highest level with at most 250 thousand faces, for each subtool"),
    ("1000000", "1 M Faces", "The highest level with at most 1 million faces, for each subtool"),
    ("4000000", "4 M Faces", "The highest level with at most 4 million faces, for each subtool"),
    (str(reader.FULL), "Highest Level", "Everything the file has. Can take many GB of memory"),
]


def millions(faces: int) -> str:
    return f"{faces / 1e6:.1f} M" if faces >= 100_000 else f"{faces:,}"


def subtools(count: int) -> str:
    return "1 subtool" if count == 1 else f"{count} subtools"


def light_enough(cap: int) -> int:
    """What "Reduce" brings a subtool without lower levels down to."""
    return max(cap, PREVIEW_FACES)


# ---------------------------------------------------------------------------
# Previews in the scene


def preview_collections() -> List[bpy.types.Collection]:
    return [c for c in bpy.data.collections if c.get(TAG_PREVIEW)]


def previews(context: Context) -> List[bpy.types.Object]:
    """Those in the scene that are not hidden."""
    return [ob for coll in preview_collections() for ob in coll.objects
            if ob.get(TAG_PREVIEW) and ob.visible_get(view_layer=context.view_layer)]


def selected_previews(context: Context) -> List[bpy.types.Object]:
    return [ob for ob in context.selected_objects or [] if ob.get(TAG_PREVIEW)]


def look_material(look: tuple) -> bpy.types.Material:
    """See-through for a preview, orange for a picked one: a viewport colour, for Solid view."""
    name, color = look
    for mat in bpy.data.materials:
        if mat.get(TAG_LOOK) == name and mat.library is None:
            return mat
    mat = bpy.data.materials.new(name)
    mat[TAG_LOOK] = name
    mat.diffuse_color = color
    return mat


def remove_previews(gone: Optional[Collection[tuple]] = None) -> None:
    """The previews of ``gone`` ((file, subtool), None: all), their meshes, and the collections left empty."""
    going = [ob for ob in bpy.data.objects if ob.get(TAG_PREVIEW)
             and (gone is None or (ob[TAG_PREVIEW]["file"], ob[TAG_PREVIEW]["subtool"]) in gone)]
    meshes = {ob.data for ob in going if ob.data is not None}
    for ob in going:
        bpy.data.objects.remove(ob)
    for me in meshes:
        if not me.users:
            bpy.data.meshes.remove(me)
    for coll in preview_collections():
        if not coll.all_objects:
            bpy.data.collections.remove(coll)
        elif not any(ob.get(TAG_PREVIEW) for ob in coll.all_objects):
            for tag in (TAG_PREVIEW, TAG_INTO, TAG_COUNT):  # someone put their own objects in it
                if tag in coll:
                    del coll[tag]
    remove_looks()
    if not preview_collections():
        restore_view()


def remove_looks() -> None:
    for mat in [m for m in bpy.data.materials if m.get(TAG_LOOK) and not m.users]:
        bpy.data.materials.remove(mat)


# ---------------------------------------------------------------------------
# Building one mesh


def _load(folder: Path, stem: str, key: str, code: str) -> array:
    path = folder / f"{stem}_{key}.bin"
    values = array(code)
    with open(path, "rb") as f:
        values.fromfile(f, path.stat().st_size // values.itemsize)
    path.unlink()
    return values


def polypaint_material() -> bpy.types.Material:
    for mat in bpy.data.materials:
        if mat.get(TAG_MATERIAL) and mat.library is None:
            return mat
    mat = bpy.data.materials.new(MATERIAL)
    mat[TAG_MATERIAL] = True
    mat.use_nodes = True
    tree = mat.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    color = tree.nodes.new("ShaderNodeVertexColor")
    color.layer_name = COLOR
    color.location = (shader.location.x - 220, shader.location.y)
    tree.links.new(color.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.6
    return mat


def build_mesh(folder: Path, item: dict, look: Optional[tuple] = None) -> tuple[bpy.types.Mesh, bool]:
    """The mesh of one decoded subtool, and whether Blender had to repair it. ``look``: a preview's material."""
    stem, has = item["stem"], set(item["arrays"])
    co = _load(folder, stem, "co", "f")
    loops = _load(folder, stem, "loops", "i")
    starts = _load(folder, stem, "starts", "i")
    # A preview has a name of its own: what is imported beside it gets the subtool's.
    me = bpy.data.meshes.new(item["name"] if look is None else f"{item['name']} (preview)")
    me.vertices.add(len(co) // 3)
    me.vertices.foreach_set("co", co)
    me.loops.add(len(loops))
    me.loops.foreach_set("vertex_index", loops)
    me.polygons.add(len(starts))
    me.polygons.foreach_set("loop_start", starts)
    me.update(calc_edges=True)
    if "uv" in has:
        me.uv_layers.new(name="UVMap", do_init=False).uv.foreach_set("vector", _load(folder, stem, "uv", "f"))
    if "groups" in has:
        sets = me.attributes.new(".sculpt_face_set", "INT", "FACE")
        sets.data.foreach_set("value", _load(folder, stem, "groups", "i"))
    if "rgba" in has:
        color = me.color_attributes.new(COLOR, "BYTE_COLOR", "POINT")
        color.data.foreach_set("color_srgb", _load(folder, stem, "rgba", "f"))
        me.color_attributes.active_color = color
        if look is None:
            me.materials.append(polypaint_material())
    if look is not None:
        me.materials.append(look_material(look))
    me.shade_smooth()
    return me, me.validate()


# ---------------------------------------------------------------------------
# The job: decode in the background, then build


class ZtlJob:
    def __init__(self, files: List[str], cap: int, scale: float, flip_v: bool = False, reduce: bool = False,
                 only: Optional[Dict[int, List[int]]] = None, preview: bool = False) -> None:
        """``only``: file -> its subtools to read, picked from the previews: they take their previews' place."""
        self.files = list(files)
        self.cap = cap
        self.scale = scale
        self.flip_v = flip_v
        self.reduce = light_enough(cap) if reduce and cap != reader.FULL else 0
        self.only = only or {}
        self.preview = preview
        self.folder: Optional[Path] = None
        self.workers: List[subprocess.Popen] = []
        self.readers: List[threading.Thread] = []
        self.events: deque = deque()
        self.stderr: List[str] = []
        self.total: Dict[int, int] = {}  # file -> its subtools
        self.items: List[dict] = []
        self.problems: List[str] = []
        self.building = False
        self.done = False
        self.built = 0
        self.faces = 0
        self.objects: List[bpy.types.Object] = []
        self.collections: Dict[int, bpy.types.Collection] = {}  # file -> where its objects go
        self.made: List[bpy.types.Collection] = []
        self.started = time.time()

    # -- decoding

    def start(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="monofx_ztl_", dir=bpy.app.tempdir or None))
        options = ["--flip-v"] if self.flip_v else []
        for index, picked in self.only.items():
            options += ["--only", f"{index}:{','.join(map(str, picked))}"]
        python = Path(sys.prefix) / "bin" / ("python.exe" if os.name == "nt" else "python3")
        if not python.is_file():
            python = Path(sys.executable)
        count = min(MAX_WORKERS, max(1, (os.cpu_count() or 1) // 2))
        if self.cap == reader.FULL:
            count = min(count, 2)  # the highest level takes GBs in each
        for part in range(count):
            proc = subprocess.Popen(
                [str(python), "-I", reader.__file__, *self.files, "--out", str(self.folder),
                 "--cap", str(self.cap), "--scale", repr(self.scale), "--part", f"{part}/{count}",
                 "--reduce", str(self.reduce), *options],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.workers.append(proc)
            for target in (self._read_events, self._read_errors):
                thread = threading.Thread(target=target, args=(proc,), daemon=True)
                thread.start()
                self.readers.append(thread)

    def _read_events(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:
            self.events.append(line)

    def _read_errors(self, proc: subprocess.Popen) -> None:
        for line in proc.stderr:
            self.stderr.append(line.decode("utf-8", "replace").rstrip())

    def _file_name(self, index: int) -> str:
        return Path(self.files[index]).name

    def _take_events(self) -> None:
        while self.events:
            event = json.loads(self.events.popleft())
            kind = event["event"]
            if kind == "file":
                self.total.setdefault(event["file"], event["subtools"])  # every worker says it
            elif kind == "file_error":
                self._problem(f"{self._file_name(event['file'])}: {event['error']}")
            elif kind == "subtool":
                if "error" in event:
                    self._problem(f"{event['name']} left out: {event['error']}")
                    self.total[event["file"]] -= 1
                    continue
                if event["note"]:
                    self._problem(f"{event['name']}: {event['note']}")
                self.items.append(event)

    def _problem(self, line: str) -> None:
        if line not in self.problems:  # every worker reports a file it cannot open
            self.problems.append(line)

    # -- one step

    def tick(self, context: Context) -> None:
        if not self.building:
            running = any(p.poll() is None for p in self.workers) or any(t.is_alive() for t in self.readers)
            self._take_events()
            if running:
                return
            self._take_events()
            if any(p.returncode for p in self.workers):
                tail = "\n".join(self.stderr[-6:]) or "no message"
                print("MonoFX ZTL:", tail)
                raise RuntimeError(f"Reading the file failed: {tail.splitlines()[-1]}")
            self.items.sort(key=lambda e: (e["file"], e["index"]))
            self.building = True
            return
        until = time.perf_counter() + BUILD_SECONDS
        while self.built < len(self.items):
            self._build(context, self.items[self.built])
            self.built += 1
            if time.perf_counter() > until:
                break
        if self.built >= len(self.items):
            self._finish(context)

    def _source(self, index: int) -> Optional[bpy.types.Collection]:
        """The previews this job picks from."""
        if not self.only:
            return None
        return next((c for c in preview_collections() if c[TAG_PREVIEW] == self.files[index]), None)

    def _collection(self, context: Context, index: int) -> bpy.types.Collection:
        everywhere = [context.scene.collection, *context.scene.collection.children_recursive]
        source = self._source(index)
        into = source.get(TAG_INTO) if source else None
        if into is not None and into in everywhere:  # picked from the same previews before
            return into
        name = Path(self.files[index]).stem
        coll = bpy.data.collections.new(f"{name} (preview)" if self.preview else name)
        if self.preview:
            coll[TAG_PREVIEW] = self.files[index]
        self.made.append(coll)
        parent = context.collection
        if source is not None:
            parent = next((c for c in everywhere if source.name in c.children), None)
        if parent is None or not parent.is_editable:
            parent = context.scene.collection
        parent.children.link(coll)
        return coll

    def _build(self, context: Context, item: dict) -> None:
        coll = self.collections.get(item["file"])
        if coll is None:
            coll = self.collections[item["file"]] = self._collection(context, item["file"])
        me, repaired = build_mesh(self.folder, item, GHOST if self.preview else None)
        if repaired:  # a doubled or folded face in the sculpt: worth a line, not a warning
            print(f"MonoFX ZTL: {item['name']}: Blender repaired its mesh")
        ob = bpy.data.objects.new(me.name, me)
        if self.preview:
            ob[TAG_PREVIEW] = {"file": self.files[item["file"]], "subtool": item["index"], "name": item["name"],
                               "scale": self.scale, "size": item["size"]}
            # The orange waits in the object's own slot: picking only turns the slot to it.
            slot = ob.material_slots[0]
            slot.link = "OBJECT"
            slot.material = look_material(PICKED)
            slot.link = "DATA"
        else:
            ob[TAG_LEVEL] = "reduced" if item["reduced"] else f"{item['level']}/{item['levels']}"
        coll.objects.link(ob)
        self.objects.append(ob)
        self.faces += len(me.polygons)

    def _finish(self, context: Context) -> None:
        self.done = True
        self._clean()
        if self.only and self.objects:
            for index, coll in self.collections.items():
                source = self._source(index)
                if source is not None:
                    source[TAG_INTO] = coll
                    source[TAG_COUNT] = source.get(TAG_COUNT, 0) + sum(i["file"] == index for i in self.items)
            remove_previews({(self.files[i["file"]], i["index"]) for i in self.items})
        if self.objects and context.mode == "OBJECT":
            layer = context.view_layer
            for ob in list(context.selected_objects):
                ob.select_set(False)
            here = [] if self.preview else [ob for ob in self.objects if ob.name in layer.objects]
            for ob in here:  # while there are previews to pick from, selected means picked
                ob.select_set(not preview_collections())
            if here:
                layer.objects.active = here[0]

    # -- ending

    def cancel(self) -> None:
        """Stop, and take away what was built."""
        self.done = True
        for proc in self.workers:
            if proc.poll() is None:
                proc.kill()
        for proc in self.workers:
            proc.wait()
        self._clean()
        meshes = [ob.data for ob in self.objects]
        for ob in self.objects:
            bpy.data.objects.remove(ob)
        for me in meshes:
            bpy.data.meshes.remove(me)
        for coll in self.made:
            bpy.data.collections.remove(coll)
        self.objects, self.collections, self.made = [], {}, []
        remove_looks()

    def _clean(self) -> None:
        for thread in self.readers:
            thread.join(2)
        for proc in self.workers:
            proc.stdout.close()
            proc.stderr.close()
        if self.folder is not None:
            shutil.rmtree(self.folder, ignore_errors=True)

    # -- words

    def progress(self) -> tuple[str, float]:
        """What it is doing, and how much of the subtools is through that (0 to 1)."""
        if self.building:
            return f"Building {self.built} of {subtools(len(self.items))}", self.built / max(1, len(self.items))
        total = sum(self.total.values())
        if not total:
            return "Opening the file", 0.0
        return f"Reading {len(self.items)} of {subtools(total)}", len(self.items) / total

    def status(self) -> str:
        name = self._file_name(0) if len(self.files) == 1 else f"{len(self.files)} files"
        return f"{name}: {self.progress()[0]}   |   Esc: cancel"

    def report(self) -> tuple[str, str]:
        """(report type, one line); every problem goes to the console."""
        for line in self.problems:
            print("MonoFX ZTL:", line)
        if not self.objects:
            return "ERROR", self.problems[0] if self.problems else "Nothing to import"
        if self.preview:
            return "INFO", f"{subtools(len(self.objects))} to pick from"
        line = f"{subtools(len(self.objects))}, {millions(self.faces)} faces in {time.time() - self.started:.0f} s"
        if not self.problems:
            return "INFO", line
        more = f" (+{len(self.problems) - 1} more in the console)" if len(self.problems) > 1 else ""
        return "WARNING", f"{line}. {self.problems[0]}{more}"


_JOB: Optional[ZtlJob] = None


# ---------------------------------------------------------------------------
# Operators


def run_job(op: Operator, context: Context, job: ZtlJob) -> set[str]:
    """Start ``job`` and follow it: with the progress operator, or here when there is no window."""
    global _JOB
    try:
        job.start()
    except OSError as exc:
        job.cancel()
        op.report({"ERROR"}, f"Could not start reading: {exc}")
        return {"CANCELLED"}
    if not bpy.app.background:
        _JOB = job
        if "RUNNING_MODAL" in bpy.ops.wm.mono_fx_ztl_progress("INVOKE_DEFAULT"):
            return {"FINISHED"}
        _JOB = None
        job.cancel()
        op.report({"ERROR"}, "The import could not start")
        return {"CANCELLED"}
    try:
        while not job.done:
            job.tick(context)
            if not job.building:
                time.sleep(0.05)
    except Exception as exc:
        job.cancel()
        op.report({"ERROR"}, str(exc))
        return {"CANCELLED"}
    kind, line = job.report()
    op.report({kind}, line)
    return {"FINISHED"} if job.objects else {"CANCELLED"}


def _redraw(_self, context: Context) -> None:
    """The bar in the view counts with these; a panel's edit redraws the panel only."""
    redraw_views(context)


class Detail:
    """How much of each subtool: the whole import and the picking ask the same."""

    detail: EnumProperty(
        name="Detail",
        description="Which subdivision level to take from each subtool",
        items=DETAIL_ITEMS,
        update=_redraw,
        default="250000",  # client tools have 100 to 200 subtools: 4 to 13 M faces in all
    )
    reduce: BoolProperty(
        name="Reduce Heavy Subtools",
        description="A subtool without a level as low as Detail comes in whole. Tick to reduce it to about "
        "Detail faces: it loses its UVs, its polygroups and small detail",
        default=False,
        update=_redraw,
    )
    scale: FloatProperty(
        name="Scale",
        description="Blender metres for one ZBrush unit. ZBrush files have no real-world size",
        default=0.1, min=1e-6, soft_min=0.001, soft_max=10.0, precision=3,
    )
    flip_v: BoolProperty(
        name="Flip V",
        description="Turn the UVs upside down. A .ztl keeps V the way the mesh came into ZBrush, so some "
        "files need it: tick it when a texture lands upside down",
        default=False,
    )

    def heavy(self, sizes: List[reader.Size]) -> List[reader.Size]:
        cap = int(self.detail)
        return [] if cap == reader.FULL else [s for s in sizes if s.too_heavy(cap, light_enough(cap))]

    def faces_of(self, sizes: List[reader.Size]) -> int:
        """Estimated faces these subtools come in with."""
        cap = int(self.detail)
        saved = sum(s.faces_at(cap) - light_enough(cap) for s in self.heavy(sizes)) if self.reduce else 0
        return sum(s.faces_at(cap) for s in sizes) - saved


def memory_warning(faces: int) -> str:
    return f"about {faces / 1e6 * GB_PER_MILLION_FACES:.0f} GB RAM" if faces > HEAVY_FACES else ""


def dropped_paths(op) -> List[str]:
    """The files of an operator that has ``filepath``, ``directory`` and ``files``."""
    names = [f.name for f in op.files if f.name]
    if names and op.directory:
        paths = [os.path.join(op.directory, n) for n in names]
    else:
        paths = [op.filepath] if op.filepath else []
    return [p for p in paths if os.path.isfile(p)]


def busy(op: Operator) -> bool:
    if _JOB is not None:
        op.report({"WARNING"}, "A ZTL is already being imported")
    return _JOB is not None


class MONOFX_OT_ztl_import(Detail, Operator, ImportHelper):
    """Import every subtool of a ZBrush tool (.ztl) as a mesh, with polypaint, UVs and polygroups.
To pick some of them by eye, drop the file on the 3D View instead"""

    bl_idname = "wm.mono_fx_ztl_import"
    bl_label = "Import ZTL"
    # No REGISTER / UNDO: this only starts the import, the progress operator is the undo step.
    bl_options = set()

    filename_ext = ".ztl"
    filter_glob: StringProperty(default="*.ztl", options={"HIDDEN"})
    files: CollectionProperty(type=OperatorFileListElement, options={"HIDDEN", "SKIP_SAVE"})
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN", "SKIP_SAVE"})

    def draw(self, _context: Context) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        for name in ("detail", "reduce", "scale", "flip_v"):
            layout.prop(self, name)

    def execute(self, context: Context) -> set[str]:
        if busy(self):
            return {"CANCELLED"}
        paths = dropped_paths(self)
        if not paths:
            self.report({"ERROR"}, "Pick a .ztl file")
            return {"CANCELLED"}
        return run_job(self, context, ZtlJob(paths, int(self.detail), self.scale, self.flip_v, self.reduce))


class MONOFX_OT_ztl_preview(Operator):
    """Show every subtool of a ZBrush tool (.ztl) as a light preview, to pick the ones to import"""

    bl_idname = "wm.mono_fx_ztl_preview"
    bl_label = "Pick from ZTL"
    bl_options = set()  # as above

    filepath: StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    files: CollectionProperty(type=OperatorFileListElement, options={"HIDDEN", "SKIP_SAVE"})
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context: Context) -> set[str]:
        if busy(self):
            return {"CANCELLED"}
        paths = dropped_paths(self)
        if not paths:
            self.report({"ERROR"}, "Drop a .ztl file")
            return {"CANCELLED"}
        scale = context.scene.monofx_ztl.scale
        return run_job(self, context, ZtlJob(paths, 1, scale, reduce=True, preview=True))


class MONOFX_OT_ztl_progress(Operator):
    """Follows the ZTL import that is running"""

    bl_idname = "wm.mono_fx_ztl_progress"
    bl_label = "Import ZTL"
    bl_options = {"INTERNAL", "UNDO"}

    _timer = None

    def invoke(self, context: Context, _event) -> set[str]:
        if _JOB is None:
            return {"CANCELLED"}
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.05, window=context.window)
        wm.modal_handler_add(self)
        context.workspace.status_text_set(_JOB.status())
        redraw_views(context)
        return {"RUNNING_MODAL"}

    def modal(self, context: Context, event) -> set[str]:
        job = _JOB
        if job is None:
            self._end(context)
            return {"CANCELLED"}
        if event.type == "ESC" and event.value == "PRESS":
            job.cancel()
            self._end(context)
            self.report({"INFO"}, "ZTL import cancelled")
            return {"CANCELLED"}
        if event.type != "TIMER":
            # Reading needs nothing of the scene, so work goes on. While meshes are being added an
            # undo would pull them from under the job.
            return {"RUNNING_MODAL"} if job.building else {"PASS_THROUGH"}
        try:
            job.tick(context)
        except Exception as exc:
            job.cancel()
            self._end(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if not job.done:
            context.workspace.status_text_set(job.status())
            redraw_views(context)
            return {"RUNNING_MODAL"}
        self._end(context)
        if job.preview and job.objects:
            show_previews(context, job.objects)
        kind, line = job.report()
        self.report({kind}, line)
        return {"FINISHED"} if job.objects else {"CANCELLED"}

    def cancel(self, context: Context) -> None:
        """Blender ends the operator itself: another file is opened, the window closes."""
        if _JOB is not None:
            _JOB.cancel()
        self._end(context)

    def _end(self, context: Context) -> None:
        global _JOB
        _JOB = None
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        if context.workspace is not None:
            context.workspace.status_text_set(None)
        redraw_views(context)


class MONOFX_FH_ztl(FileHandler):
    bl_idname = "MONOFX_FH_ztl"
    bl_label = "ZBrush Tool"
    bl_import_operator = MONOFX_OT_ztl_preview.bl_idname
    bl_file_extensions = ".ztl"

    @classmethod
    def poll_drop(cls, context: Context) -> bool:
        return poll_file_object_drop(context)


def redraw_views(context: Context) -> None:
    """The bar of ``ztl_pick`` says how far the job is."""
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _room_for_bar(region, view: bpy.types.RegionView3D, scale: float) -> None:
    """Higher in the view, and a little smaller: the bar of ``ztl_pick`` stands on its lower 68 pixels."""
    if view.view_perspective == "CAMERA" or view.lock_rotation:
        return
    bar = 72 * scale
    view.view_distance *= region.height / max(region.height - 1.3 * bar, region.height / 2)
    view.update()
    x, y = region.width / 2, region.height / 2
    at = [region_2d_to_location_3d(region, view, (x, h), view.view_location) for h in (y, y - bar / 2)]
    view.view_location += at[1] - at[0]


_VIEW: Optional[tuple] = None  # (its space, shading type, colour type) of the view the previews changed


def show_previews(context: Context, objects: List[bpy.types.Object]) -> None:
    """Every preview in the 3D View, in a shading that tells picked from not picked."""
    areas = [a for a in context.screen.areas if a.type == "VIEW_3D"]
    area = context.area if context.area in areas else max(areas, key=lambda a: a.width * a.height, default=None)
    if area is None:
        return
    global _VIEW
    space = area.spaces.active
    if _VIEW is None and (space.shading.type, space.shading.color_type) != ("SOLID", "MATERIAL"):
        _VIEW = (space.as_pointer(), space.shading.type, space.shading.color_type)
    space.shading.type = "SOLID"
    space.shading.color_type = "MATERIAL"
    here = [ob for ob in objects if ob.name in context.view_layer.objects]
    for ob in here:
        ob.select_set(True)
    region = next(r for r in area.regions if r.type == "WINDOW")
    with context.temp_override(area=area, region=region):
        if bpy.ops.view3d.view_selected.poll():
            bpy.ops.view3d.view_selected()
            _room_for_bar(region, space.region_3d, context.preferences.system.ui_scale)
    for ob in here:
        ob.select_set(False)


def restore_view() -> None:
    """The shading the 3D View had before the previews, unless it was changed meanwhile."""
    global _VIEW
    was, _VIEW = _VIEW, None
    for window in bpy.context.window_manager.windows if was else ():
        for area in window.screen.areas:
            space = area.spaces.active
            if area.type == "VIEW_3D" and space.as_pointer() == was[0] and space.shading.type == "SOLID" \
                    and space.shading.color_type == "MATERIAL":
                space.shading.color_type = was[2]
                space.shading.type = was[1]


def draw_import_menu(self, _context: Context) -> None:
    self.layout.operator(MONOFX_OT_ztl_import.bl_idname, text="ZBrush Tool (.ztl)")


CLASSES = (MONOFX_OT_ztl_import, MONOFX_OT_ztl_preview, MONOFX_OT_ztl_progress, MONOFX_FH_ztl)


def register() -> None:
    bpy.types.TOPBAR_MT_file_import.append(draw_import_menu)


def unregister() -> None:
    global _JOB
    if _JOB is not None:
        _JOB.cancel()
        _JOB = None
    bpy.types.TOPBAR_MT_file_import.remove(draw_import_menu)
