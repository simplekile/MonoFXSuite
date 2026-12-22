"""
Drop a ZBrush ``.ztl`` on the 3D View (or File > Import): its subtools become meshes, no ZBrush needed.

``ztl_reader`` decodes in Python processes of its own, so Blender stays usable meanwhile; then the
meshes are built here, a few a timer tick. Esc stops either part and leaves nothing behind.

Everything at once, or picked by eye: a light preview of every subtool first, objects that know their
place in the file (``TAG_PREVIEW``); the selected ones are then read at the detail asked for, and the
previews go.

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
from bpy.types import Context, FileHandler, Operator, OperatorFileListElement, Panel
from bpy_extras.io_utils import ImportHelper, poll_file_object_drop

from . import ztl_reader as reader

COLOR = "Col"
MATERIAL = "ZTL_Polypaint"
TAG_MATERIAL = "monofx_ztl_polypaint"
TAG_LEVEL = "zbrush_level"
TAG_PREVIEW = "monofx_ztl_preview"  # on a preview: its file, subtool, scale, flip_v; on its collection: True
PREVIEW_FACES = 25_000  # a preview of a subtool without lower levels is reduced to this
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


def light_enough(cap: int) -> int:
    """What "Reduce" brings a subtool without lower levels down to."""
    return max(cap, PREVIEW_FACES)


# ---------------------------------------------------------------------------
# Previews in the scene


def preview_collections() -> List[bpy.types.Collection]:
    return [c for c in bpy.data.collections if c.get(TAG_PREVIEW)]


def selected_previews(context: Context) -> List[bpy.types.Object]:
    return [ob for ob in context.selected_objects or [] if ob.get(TAG_PREVIEW)]


def remove_previews(files: Optional[List[str]] = None) -> None:
    """The previews of ``files`` (None: all), their meshes, and the collections they leave empty."""
    gone = [ob for ob in bpy.data.objects if ob.get(TAG_PREVIEW)
            and (files is None or ob[TAG_PREVIEW]["file"] in files)]
    meshes = {ob.data for ob in gone if ob.data is not None}
    for ob in gone:
        bpy.data.objects.remove(ob)
    for me in meshes:
        if not me.users:
            bpy.data.meshes.remove(me)
    for coll in preview_collections():
        if not coll.all_objects:
            bpy.data.collections.remove(coll)
        elif not any(ob.get(TAG_PREVIEW) for ob in coll.all_objects):
            del coll[TAG_PREVIEW]  # someone put their own objects in it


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
    def __init__(self, files: List[str], cap: int, scale: float, flip_v: bool = False, reduce: bool = False,
                 only: Optional[Dict[int, List[int]]] = None, preview: bool = False) -> None:
        """``only``: file -> its subtools to read, picked from the previews, which go when it is done."""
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
        self.collections: Dict[int, bpy.types.Collection] = {}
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

    def _build(self, context: Context, item: dict) -> None:
        coll = self.collections.get(item["file"])
        if coll is None:
            name = Path(self.files[item["file"]]).stem
            coll = bpy.data.collections.new(f"{name} (preview)" if self.preview else name)
            if self.preview:
                coll[TAG_PREVIEW] = True
            self.collections[item["file"]] = coll
            parent = context.collection
            if parent is None or not parent.is_editable:
                parent = context.scene.collection
            parent.children.link(coll)
        me, repaired = build_mesh(self.folder, item)
        if repaired:  # a doubled or folded face in the sculpt: worth a line, not a warning
            print(f"MonoFX ZTL: {item['name']}: Blender repaired its mesh")
        ob = bpy.data.objects.new(me.name, me)
        if self.preview:
            ob[TAG_PREVIEW] = {"file": self.files[item["file"]], "subtool": item["index"], "name": item["name"],
                               "scale": self.scale, "flip_v": self.flip_v}
        else:
            ob[TAG_LEVEL] = "reduced" if item["reduced"] else f"{item['level']}/{item['levels']}"
        coll.objects.link(ob)
        self.objects.append(ob)
        self.faces += len(me.polygons)

    def _finish(self, context: Context) -> None:
        self.done = True
        self._clean()
        if self.only and self.objects:
            remove_previews(self.files)
            for ob, item in zip(self.objects, self.items):  # the previews had the names
                ob.name = ob.data.name = item["name"]
        if self.objects and context.mode == "OBJECT":
            layer = context.view_layer
            for ob in list(context.selected_objects):
                ob.select_set(False)
            # Previews are there to pick from: nothing is picked yet.
            here = [] if self.preview else [ob for ob in self.objects if ob.name in layer.objects]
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
        if self.preview:
            return "INFO", f"Preview of {subtools(len(self.objects))}: select the ones you need, right-click, Import"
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


class Detail:
    """How much of each subtool: the two import operators ask the same."""

    detail: EnumProperty(
        name="Detail",
        description="Which subdivision level to take from each subtool",
        items=DETAIL_ITEMS,
        default="250000",  # client tools have 100 to 200 subtools: 4 to 13 M faces in all
    )
    reduce: BoolProperty(
        name="Reduce Heavy Subtools",
        description="A subtool without a level as low as Detail comes in whole. Tick to reduce it to about "
        "Detail faces: it loses its UVs, its polygroups and small detail",
        default=False,
    )

    def heavy(self, found: List[reader.Subtool]) -> List[reader.Subtool]:
        cap = int(self.detail)
        return [] if cap == reader.FULL else [s for s in found if s.too_heavy(cap, light_enough(cap))]

    def faces_of(self, found: List[reader.Subtool]) -> int:
        cap = int(self.detail)
        saved = sum(s.faces_at(cap) - light_enough(cap) for s in self.heavy(found)) if self.reduce else 0
        return sum(s.faces_at(cap) for s in found) - saved

    def draw_detail(self, layout, found: Optional[List[reader.Subtool]]) -> None:
        """``found``: the subtools it is about, None when the file is not known yet."""
        layout.prop(self, "detail")
        if found is None:
            layout.prop(self, "reduce")
        elif heavy := self.heavy(found):
            layout.prop(self, "reduce", text=f"Reduce {len(heavy)} Heavy {'Subtool' if len(heavy) == 1 else 'Subtools'}")


def draw_memory(layout, faces: int) -> None:
    if faces > HEAVY_FACES:
        row = layout.row()
        row.alert = True
        row.label(text=f"Needs about {faces / 1e6 * GB_PER_MILLION_FACES:.0f} GB of memory", icon="ERROR")


class MONOFX_OT_ztl_import(Detail, Operator, ImportHelper):
    """Import the subtools of a ZBrush tool (.ztl) as meshes, with polypaint, UVs and polygroups"""

    bl_idname = "wm.mono_fx_ztl_import"
    bl_label = "Import ZTL"
    # No REGISTER / UNDO: this only starts the import, the progress operator is the undo step.
    bl_options = set()

    filename_ext = ".ztl"
    filter_glob: StringProperty(default="*.ztl", options={"HIDDEN"})
    files: CollectionProperty(type=OperatorFileListElement, options={"HIDDEN", "SKIP_SAVE"})
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN", "SKIP_SAVE"})

    choose: EnumProperty(
        name="Import",
        description="Which subtools come in",
        items=[
            ("ALL", "All Subtools", "Everything in the file"),
            ("PICK", "Pick in View", "A light preview of every subtool first: select the ones you need, then "
             "only those are imported"),
        ],
        default="ALL",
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
        scans = getattr(self, "_scans", [])
        layout.row().prop(self, "choose", expand=True)
        pick, faces = self.choose == "PICK", 0
        if not pick:
            self.draw_detail(layout, [s for _, subs, _ in scans for s in subs or []] if scans else None)
        layout.prop(self, "scale")
        layout.prop(self, "flip_v")
        col = layout.column(align=True)
        for path, subs, problem in scans:
            if subs is None:
                col.label(text=f"{Path(path).name}: {problem}", icon="INFO")
                continue
            top = sum(s.top_faces for s in subs)
            line = f"{subtools(len(subs))} as light previews, {millions(top)} faces in the file"
            if not pick:
                here = self.faces_of(subs)
                faces += here
                line = f"{subtools(len(subs))}, about {millions(here)} of {millions(top)} faces"
            col.label(text=f"{Path(path).name}: {line}" if len(scans) > 1 else line, icon="MESH_DATA")
        draw_memory(col, faces)

    def execute(self, context: Context) -> set[str]:
        if _JOB is not None:
            self.report({"WARNING"}, "A ZTL is already being imported")
            return {"CANCELLED"}
        paths = [p for p in self.paths() if os.path.isfile(p)]
        if not paths:
            self.report({"ERROR"}, "Pick a .ztl file")
            return {"CANCELLED"}
        if self.choose == "PICK":
            job = ZtlJob(paths, 1, self.scale, self.flip_v, reduce=True, preview=True)
        else:
            job = ZtlJob(paths, int(self.detail), self.scale, self.flip_v, self.reduce)
        return run_job(self, context, job)


class MONOFX_OT_ztl_picked(Detail, Operator):
    """Read the selected subtools from their ZBrush file and take the previews away"""

    bl_idname = "wm.mono_fx_ztl_picked"
    bl_label = "Import Selected Subtools"
    bl_options = set()  # as above: the progress operator is the undo step

    @classmethod
    def poll(cls, context: Context) -> bool:
        if _JOB is not None:
            cls.poll_message_set("A ZTL is already being imported")
            return False
        if not selected_previews(context):
            cls.poll_message_set("Select the previews of the subtools you need")
            return False
        return True

    def _find(self, context: Context) -> str:
        """The files and subtools of the selected previews; what is wrong with them, or nothing."""
        tags = [ob[TAG_PREVIEW].to_dict() for ob in selected_previews(context)]
        self._tag = tags[0]
        if any((t["scale"], t["flip_v"]) != (tags[0]["scale"], tags[0]["flip_v"]) for t in tags):
            return "These previews were made with different Scale or Flip V: import them one preview at a time"
        self._files, self._only, self._found = [], {}, []
        for path in dict.fromkeys(t["file"] for t in tags):
            picked = {t["subtool"]: t["name"] for t in tags if t["file"] == path}
            try:
                found = reader.scan(path)
            except (reader.ZtlError, OSError):
                found = []
            if any(i >= len(found) or found[i].name != name for i, name in picked.items()):
                return f"{Path(path).name} was moved or changed since the preview: drop it again"
            self._only[len(self._files)] = sorted(picked)
            self._files.append(path)
            self._found += [found[i] for i in sorted(picked)]
        return ""

    def invoke(self, context: Context, _event) -> set[str]:
        problem = self._find(context)
        if problem:
            self.report({"ERROR"}, problem)
            return {"CANCELLED"}
        return context.window_manager.invoke_props_dialog(
            self, title=f"Import {subtools(len(self._found)).title()}", confirm_text="Import")

    def draw(self, _context: Context) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        self.draw_detail(layout, self._found)
        col = layout.column(align=True)
        faces, top = self.faces_of(self._found), sum(s.top_faces for s in self._found)
        col.label(text=f"About {millions(faces)} of {millions(top)} faces", icon="MESH_DATA")
        draw_memory(col, faces)

    def execute(self, context: Context) -> set[str]:
        problem = self._find(context)
        if problem:
            self.report({"ERROR"}, problem)
            return {"CANCELLED"}
        return run_job(self, context, ZtlJob(self._files, int(self.detail), self._tag["scale"],
                                             bool(self._tag["flip_v"]), self.reduce, only=self._only))


class MONOFX_OT_ztl_discard(Operator):
    """Take the ZBrush previews out of the scene without importing anything"""

    bl_idname = "wm.mono_fx_ztl_discard"
    bl_label = "Remove Previews"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, _context: Context) -> bool:
        return _JOB is None

    def execute(self, _context: Context) -> set[str]:
        remove_previews()
        return {"FINISHED"}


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


class MONOFX_FH_ztl(FileHandler):
    bl_idname = "MONOFX_FH_ztl"
    bl_label = "ZBrush Tool"
    bl_import_operator = MONOFX_OT_ztl_import.bl_idname
    bl_file_extensions = ".ztl"

    @classmethod
    def poll_drop(cls, context: Context) -> bool:
        return poll_file_object_drop(context)


def show_previews(context: Context, objects: List[bpy.types.Object]) -> None:
    """Every preview in the 3D View, and its sidebar on the MonoFX tab: the next step is to pick by eye."""
    areas = [a for a in context.screen.areas if a.type == "VIEW_3D"]
    area = context.area if context.area in areas else max(areas, key=lambda a: a.width * a.height, default=None)
    if area is None:
        return
    area.spaces.active.show_region_ui = True
    here = [ob for ob in objects if ob.name in context.view_layer.objects]
    for ob in here:
        ob.select_set(True)
    region = next(r for r in area.regions if r.type == "WINDOW")
    with context.temp_override(area=area, region=region):
        if bpy.ops.view3d.view_selected.poll():
            bpy.ops.view3d.view_selected()
    for ob in here:
        ob.select_set(False)
    key = area.as_pointer()

    def pick_tab() -> None:
        # After a redraw: a sidebar that was closed has no tabs before it. The area may be gone by then.
        for window in bpy.context.window_manager.windows:
            for a in window.screen.areas:
                if a.as_pointer() == key and a.type == "VIEW_3D":
                    region = next(r for r in a.regions if r.type == "UI")
                    try:
                        region.active_panel_category = MONOFX_PT_ztl.bl_category
                    except (AttributeError, TypeError):
                        return
                    a.tag_redraw()

    bpy.app.timers.register(pick_tab, first_interval=0.1)


class MONOFX_PT_ztl(Panel):
    bl_label = "ZBrush Preview"
    bl_idname = "MONOFX_PT_ztl"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MonoFX"
    bl_parent_id = "MONOFX_PT_scene"
    bl_order = -1

    @classmethod
    def poll(cls, _context: Context) -> bool:
        return bool(preview_collections())

    def draw(self, context: Context) -> None:
        count = len(selected_previews(context))
        col = self.layout.column()
        if not count:
            col.label(text="Select the subtools you need", icon="RESTRICT_SELECT_OFF")
        row = col.row()
        row.scale_y = 1.4
        row.operator(MONOFX_OT_ztl_picked.bl_idname, text=f"Import {subtools(count).title()}..." if count else "Import...",
                     icon="IMPORT")
        col.operator(MONOFX_OT_ztl_discard.bl_idname, icon="TRASH")


def draw_object_menu(self, context: Context) -> None:
    count = len(selected_previews(context))
    if count:
        self.layout.operator_context = "INVOKE_DEFAULT"
        self.layout.operator(MONOFX_OT_ztl_picked.bl_idname, text=f"Import {subtools(count).title()}...", icon="IMPORT")
        self.layout.separator()


def draw_import_menu(self, _context: Context) -> None:
    self.layout.operator(MONOFX_OT_ztl_import.bl_idname, text="ZBrush Tool (.ztl)")


CLASSES = (MONOFX_OT_ztl_import, MONOFX_OT_ztl_picked, MONOFX_OT_ztl_discard, MONOFX_OT_ztl_progress,
           MONOFX_FH_ztl, MONOFX_PT_ztl)
OBJECT_MENUS = ("VIEW3D_MT_object_context_menu", "OUTLINER_MT_object")


def register() -> None:
    bpy.types.TOPBAR_MT_file_import.append(draw_import_menu)
    for name in OBJECT_MENUS:
        getattr(bpy.types, name).prepend(draw_object_menu)


def unregister() -> None:
    global _JOB
    if _JOB is not None:
        _JOB.cancel()
        _JOB = None
    bpy.types.TOPBAR_MT_file_import.remove(draw_import_menu)
    for name in OBJECT_MENUS:
        getattr(bpy.types, name).remove(draw_object_menu)
