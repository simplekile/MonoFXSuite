"""
Drop a ZBrush ``.ztl`` on the 3D View (or File > Import): its subtools become meshes, no ZBrush needed.

``ztl_reader`` decodes in Python processes of its own, so Blender stays usable meanwhile; then the
meshes are built here, a few a timer tick. Esc stops either part and leaves nothing behind.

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
from typing import Dict, List, Optional

import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, StringProperty
from bpy.types import Context, FileHandler, Operator, OperatorFileListElement
from bpy_extras.io_utils import ImportHelper, poll_file_object_drop

from . import ztl_reader as reader

COLOR = "Col"
MATERIAL = "ZTL_Polypaint"
TAG_MATERIAL = "monofx_ztl_polypaint"
TAG_LEVEL = "zbrush_level"
MAX_WORKERS = 4
HEAVY_FACES = 20_000_000
BUILD_SECONDS = 0.1  # of each timer tick: the window redraws, and takes Esc, between two
GB_PER_MILLION_FACES = 0.25  # measured in open files: 8 M faces 1.7 GB, 16 M 4.3 GB
_ONLINE_ONLY = 0x1000 | 0x400000  # FILE_ATTRIBUTE_OFFLINE, RECALL_ON_DATA_ACCESS (Dropbox, OneDrive)

DETAIL_ITEMS = [
    ("1", "Lowest Level", "The lowest subdivision level of every subtool"),
    ("250000", "250 K Faces", "The highest level with at most 250 thousand faces, for each subtool"),
    ("1000000", "1 M Faces", "The highest level with at most 1 million faces, for each subtool"),
    ("4000000", "4 M Faces", "The highest level with at most 4 million faces, for each subtool"),
    (str(reader.FULL), "Highest Level", "Everything the file has. Can take many GB of memory"),
]


def is_online_only(path: str) -> bool:
    try:
        return bool(getattr(os.stat(path), "st_file_attributes", 0) & _ONLINE_ONLY)
    except OSError:
        return False


def millions(faces: int) -> str:
    return f"{faces / 1e6:.1f} M" if faces >= 100_000 else f"{faces:,}"


def subtools(count: int) -> str:
    return "1 subtool" if count == 1 else f"{count} subtools"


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


def build_mesh(folder: Path, item: dict) -> tuple[bpy.types.Mesh, bool]:
    """The mesh of one decoded subtool, and whether Blender had to repair it."""
    stem, has = item["stem"], set(item["arrays"])
    co = _load(folder, stem, "co", "f")
    loops = _load(folder, stem, "loops", "i")
    starts = _load(folder, stem, "starts", "i")
    me = bpy.data.meshes.new(item["name"])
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
        me.materials.append(polypaint_material())
    me.shade_smooth()
    return me, me.validate()


# ---------------------------------------------------------------------------
# The job: decode in the background, then build


class ZtlJob:
    def __init__(self, files: List[str], cap: int, scale: float, flip_v: bool = False) -> None:
        self.files = list(files)
        self.cap = cap
        self.scale = scale
        self.flip_v = flip_v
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
        self.collections: Dict[int, bpy.types.Collection] = {}
        self.started = time.time()

    # -- decoding

    def start(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="monofx_ztl_", dir=bpy.app.tempdir or None))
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
                 *(["--flip-v"] if self.flip_v else [])],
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

    def _build(self, context: Context, item: dict) -> None:
        coll = self.collections.get(item["file"])
        if coll is None:
            coll = bpy.data.collections.new(Path(self.files[item["file"]]).stem)
            self.collections[item["file"]] = coll
            parent = context.collection
            if parent is None or not parent.is_editable:
                parent = context.scene.collection
            parent.children.link(coll)
        me, repaired = build_mesh(self.folder, item)
        if repaired:  # a doubled or folded face in the sculpt: worth a line, not a warning
            print(f"MonoFX ZTL: {item['name']}: Blender repaired its mesh")
        ob = bpy.data.objects.new(me.name, me)
        ob[TAG_LEVEL] = f"{item['level']}/{item['levels']}"
        coll.objects.link(ob)
        self.objects.append(ob)
        self.faces += len(me.polygons)

    def _finish(self, context: Context) -> None:
        self.done = True
        self._clean()
        if self.objects and context.mode == "OBJECT":
            layer = context.view_layer
            for ob in list(context.selected_objects):
                ob.select_set(False)
            here = [ob for ob in self.objects if ob.name in layer.objects]
            for ob in here:
                ob.select_set(True)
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
        for coll in self.collections.values():
            bpy.data.collections.remove(coll)
        self.objects, self.collections = [], {}

    def _clean(self) -> None:
        for thread in self.readers:
            thread.join(2)
        for proc in self.workers:
            proc.stdout.close()
            proc.stderr.close()
        if self.folder is not None:
            shutil.rmtree(self.folder, ignore_errors=True)

    # -- words

    def status(self) -> str:
        name = self._file_name(0) if len(self.files) == 1 else f"{len(self.files)} files"
        if self.building:
            return f"{name}: building {self.built} of {subtools(len(self.items))}   |   Esc: cancel"
        if not self.total:
            return f"{name}: opening   |   Esc: cancel"
        return f"{name}: reading {len(self.items)} of {subtools(sum(self.total.values()))}   |   Esc: cancel"

    def report(self) -> tuple[str, str]:
        """(report type, one line); every problem goes to the console."""
        for line in self.problems:
            print("MonoFX ZTL:", line)
        if not self.objects:
            return "ERROR", self.problems[0] if self.problems else "Nothing to import"
        line = f"{subtools(len(self.objects))}, {millions(self.faces)} faces in {time.time() - self.started:.0f} s"
        if not self.problems:
            return "INFO", line
        more = f" (+{len(self.problems) - 1} more in the console)" if len(self.problems) > 1 else ""
        return "WARNING", f"{line}. {self.problems[0]}{more}"


_JOB: Optional[ZtlJob] = None


# ---------------------------------------------------------------------------
# Operators


class MONOFX_OT_ztl_import(Operator, ImportHelper):
    """Import the subtools of a ZBrush tool (.ztl) as meshes, with polypaint, UVs and polygroups"""

    bl_idname = "wm.mono_fx_ztl_import"
    bl_label = "Import ZTL"
    # No REGISTER / UNDO: this only starts the import, the progress operator is the undo step.
    bl_options = set()

    filename_ext = ".ztl"
    filter_glob: StringProperty(default="*.ztl", options={"HIDDEN"})
    files: CollectionProperty(type=OperatorFileListElement, options={"HIDDEN", "SKIP_SAVE"})
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN", "SKIP_SAVE"})

    detail: EnumProperty(
        name="Detail",
        description="Which subdivision level to take from each subtool",
        items=DETAIL_ITEMS,
        default="250000",  # client tools have 100 to 200 subtools: 4 to 13 M faces in all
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

    def paths(self) -> List[str]:
        names = [f.name for f in self.files if f.name]
        if names and self.directory:
            return [os.path.join(self.directory, n) for n in names]
        return [self.filepath] if self.filepath else []

    def invoke(self, context: Context, event) -> set[str]:
        if _JOB is not None:
            self.report({"WARNING"}, "A ZTL is already being imported")
            return {"CANCELLED"}
        self._scans, broken = [], []
        if self.properties.is_property_set("filepath"):
            for path in self.paths():
                if is_online_only(path):
                    self._scans.append((path, None, "Online only: it is downloaded first"))
                    continue
                try:
                    self._scans.append((path, reader.scan(path), ""))
                except (reader.ZtlError, OSError) as exc:
                    self._scans.append((path, None, str(exc)))
                    broken.append(f"{Path(path).name}: {exc}")
        if broken and len(broken) == len(self._scans):  # nothing to ask about
            self.report({"ERROR"}, broken[0])
            return {"CANCELLED"}
        return self.invoke_popup(context, confirm_text="Import")

    def draw(self, _context: Context) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(self, "detail")
        layout.prop(self, "scale")
        layout.prop(self, "flip_v")
        scans = getattr(self, "_scans", [])
        if not scans:
            return
        cap, faces = int(self.detail), 0
        col = layout.column(align=True)
        for path, subs, problem in scans:
            if subs is None:
                col.label(text=f"{Path(path).name}: {problem}", icon="INFO")
                continue
            top = sum(s.top_faces for s in subs)
            here = sum(s.faces_at(cap) for s in subs)
            faces += here
            line = f"{subtools(len(subs))}, about {millions(here)} of {millions(top)} faces"
            col.label(text=f"{Path(path).name}: {line}" if len(scans) > 1 else line, icon="MESH_DATA")
        if faces > HEAVY_FACES:
            row = col.row()
            row.alert = True
            row.label(text=f"Needs about {faces / 1e6 * GB_PER_MILLION_FACES:.0f} GB of memory", icon="ERROR")

    def execute(self, context: Context) -> set[str]:
        global _JOB
        if _JOB is not None:
            self.report({"WARNING"}, "A ZTL is already being imported")
            return {"CANCELLED"}
        paths = [p for p in self.paths() if os.path.isfile(p)]
        if not paths:
            self.report({"ERROR"}, "Pick a .ztl file")
            return {"CANCELLED"}
        job = ZtlJob(paths, int(self.detail), self.scale, self.flip_v)
        try:
            job.start()
        except OSError as exc:
            job.cancel()
            self.report({"ERROR"}, f"Could not start reading: {exc}")
            return {"CANCELLED"}
        if not bpy.app.background:
            _JOB = job
            if "RUNNING_MODAL" in bpy.ops.wm.mono_fx_ztl_progress("INVOKE_DEFAULT"):
                return {"FINISHED"}
            _JOB = None
            job.cancel()
            self.report({"ERROR"}, "The import could not start")
            return {"CANCELLED"}
        try:
            while not job.done:
                job.tick(context)
                if not job.building:
                    time.sleep(0.05)
        except Exception as exc:
            job.cancel()
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        kind, line = job.report()
        self.report({kind}, line)
        return {"FINISHED"} if job.objects else {"CANCELLED"}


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
            return {"RUNNING_MODAL"}
        self._end(context)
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


class MONOFX_FH_ztl(FileHandler):
    bl_idname = "MONOFX_FH_ztl"
    bl_label = "ZBrush Tool"
    bl_import_operator = MONOFX_OT_ztl_import.bl_idname
    bl_file_extensions = ".ztl"

    @classmethod
    def poll_drop(cls, context: Context) -> bool:
        return poll_file_object_drop(context)


def draw_import_menu(self, _context: Context) -> None:
    self.layout.operator(MONOFX_OT_ztl_import.bl_idname, text="ZBrush Tool (.ztl)")


CLASSES = (MONOFX_OT_ztl_import, MONOFX_OT_ztl_progress, MONOFX_FH_ztl)


def register() -> None:
    bpy.types.TOPBAR_MT_file_import.append(draw_import_menu)


def unregister() -> None:
    global _JOB
    if _JOB is not None:
        _JOB.cancel()
        _JOB = None
    bpy.types.TOPBAR_MT_file_import.remove(draw_import_menu)
