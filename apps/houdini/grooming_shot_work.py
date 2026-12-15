"""MONO Grooming in a shot: what Publish keeps for it, a published groom brought into a shot, and Cache shot.

Publish writes the groom's rest inputs beside its data (`stage_kit`). `bring_in` builds the node from them and wires
the shot's anim: the hair rig's tubes (found by `primvars:groom_id`) and the scalp, carried by the mesh it was cut
from. `cache_shot` writes output 1, a file a frame, each with its value as a time sample at that frame, so the MonoFX
Loader reads them as value clips and the hair has motion blur. Paths, versions and the checks' words are in
`tools/fx/grooming/shot_files.py` (no hou). No UI here: progress is a callback, results are returned.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import hou

from apps.houdini import grooming_adapter as ga
from apps.houdini import grooming_store
from tools.fx.anim_loader import logic as loader_logic
from tools.fx.grooming import config, model, modelled, shot_files

USER_DATA = ga.SHOT_USER_DATA               # on the MONO Grooming node `bring_in` made: what it was built from
PARM_CACHE_PATH = "cache_path"              # hidden, read by CACHE_USD
NODE_CACHE_USD = "CACHE_USD"
SCALP_FILE, HAIR_FILE, REGIONS_FILE = "rest_scalp.bgeo", "rest_hair.bgeo", "regions.bgeo"
SCALP_TOLERANCE = 1e-5                      # of the scalp's size: how near its own mesh's point a scalp point is
Progress = Callable[[int, int, str], bool]  # (done, total, what is done); False cancels


class Cancelled(Exception):
    pass


def _np():
    import numpy as np
    return np


@contextmanager
def _cooking():
    """Houdini's updates on Auto for the block, then put back. On Manual a changed frame cooks nothing: `cook()` and
    `geometry()` give the last frame's hair again, and a cache of one standing still would look like a good one."""
    old = hou.updateModeSetting()
    hou.setUpdateMode(hou.updateMode.AutoUpdate)
    try:
        yield
    finally:
        hou.setUpdateMode(old)


def _step(progress: Progress | None, done: int, total: int, text: str) -> None:
    if progress is not None and progress(done, total, text) is False:
        raise Cancelled


# ---------------------------------------------------------------------------
# Publish: what a shot needs

def _groom_parms(node) -> dict:
    """{parm: value} of the node's own settings that shape the hair: the ones in a lock's cache key, calculated ones
    left out (they read this node's wires)."""
    out = {}
    types = (hou.parmTemplateType.Float, hou.parmTemplateType.Int, hou.parmTemplateType.Toggle,
             hou.parmTemplateType.Menu, hou.parmTemplateType.String)
    for p in node.parms():
        t = p.parmTemplate().type()
        if t not in types or p.name() in ga._KEY_SKIP_PARMS or (p.parmTemplate().isHidden() and p.keyframes()):
            continue
        out[p.name()] = p.evalAsString() if t in (hou.parmTemplateType.String, hou.parmTemplateType.Menu) else p.eval()
    return out


def stage_kit(node, staged, tool_dir: str) -> dict:
    """Stage the rest scalp, the rest hair mesh and the frozen split beside grooming_data.json; publish.json's record
    of them (shot_files.KIT_KEY)."""
    kit = {"scalp": SCALP_FILE, "hair": "", "regions": "", "parms": _groom_parms(node)}
    ga._cooked(node, "IN_SCALP").saveToFile(staged.stage(f"{tool_dir}/{SCALP_FILE}".replace("\\", "/")))
    if ga.hair_wired(node):
        ga._cooked(node, "IN_HAIR").saveToFile(staged.stage(f"{tool_dir}/{HAIR_FILE}".replace("\\", "/")))
        kit["hair"] = HAIR_FILE
    parm = node.parm(ga.PARM_REGIONS)
    regions = parm.evalAsGeometry() if parm is not None else None
    if regions is not None:
        regions.saveToFile(staged.stage(f"{tool_dir}/{REGIONS_FILE}".replace("\\", "/")))
        kit["regions"] = REGIONS_FILE
    return kit


# ---------------------------------------------------------------------------
# reading USD files

@dataclass
class _Meshes:
    """The meshes of a USD file: {prim path: (points, topology digest)}, and which carry groom_id (the rig's tubes)."""
    sigs: dict = field(default_factory=dict)
    tubes: list = field(default_factory=list)


def _read_meshes(path: str) -> _Meshes:
    from pxr import Usd, UsdGeom
    np = _np()
    stage = Usd.Stage.Open(path)
    out = _Meshes()
    when = stage.GetStartTimeCode() if stage.HasAuthoredTimeCodeRange() else Usd.TimeCode.Default()
    for prim in stage.Traverse():
        if not prim.IsA(UsdGeom.Mesh):
            continue
        mesh = UsdGeom.Mesh(prim)
        counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get(when) or [], np.int32)
        faces = np.asarray(mesh.GetFaceVertexIndicesAttr().Get(when) or [], np.int32)
        n = len(mesh.GetPointsAttr().Get(when) or [])
        out.sigs[str(prim.GetPath())] = (n, hashlib.sha1(counts.tobytes() + faces.tobytes()).hexdigest())
        if UsdGeom.PrimvarsAPI(prim).HasPrimvar("groom_id"):
            out.tubes.append(str(prim.GetPath()))
    return out


def _floats(geo):
    np = _np()
    return np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(float)


def _same_points(want, have, tolerance: float):
    """For each point of `want` the index of the point of `have` at its place, None when one has none. Points of
    `have` at one place are taken in order (a cut mesh keeps its points' order)."""
    np = _np()
    if len(have) < len(want):
        return None
    order = np.argsort(have[:, 0], kind="stable")       # hython has no scipy: only points level in x are compared
    x = have[order, 0]
    lo = np.searchsorted(x, want[:, 0] - tolerance, "left")
    hi = np.searchsorted(x, want[:, 0] + tolerance, "right")
    out, used = [], set()
    for p, a, b in zip(want, lo, hi):
        level = order[a:b]
        near = level[np.linalg.norm(have[level] - p, axis=1) <= tolerance]
        free = sorted(int(i) for i in near if int(i) not in used)
        if not free:
            return None
        used.add(free[0])
        out.append(free[0])
    return np.asarray(out, np.int32)


def scalp_source(scalp_geo, asset_dir: Path):
    """The modelled mesh the rest scalp was cut from, looked for in the asset's UV publishes, newest first:
    (its name, (points, topology digest), the scalp's points as its point numbers), or None."""
    from pxr import Usd, UsdGeom
    np = _np()
    want = _floats(scalp_geo)
    if not len(want):
        return None
    tolerance = SCALP_TOLERANCE * float(np.ptp(want, axis=0).max() or 1.0)
    folder = loader_logic.model_publish_dir(asset_dir)
    for version in reversed(loader_logic.list_versions(folder)):
        for name in loader_logic.usd_files(folder / version):
            path = (folder / version / name).as_posix()
            stage = Usd.Stage.Open(path)
            xforms = UsdGeom.XformCache()
            for prim in stage.Traverse():
                if not prim.IsA(UsdGeom.Mesh):
                    continue
                P = np.asarray(UsdGeom.Mesh(prim).GetPointsAttr().Get() or [], float).reshape(-1, 3)
                if len(P) < len(want):
                    continue
                M = np.asarray(xforms.GetLocalToWorldTransform(prim))
                index = _same_points(want, P @ M[:3, :3] + M[3, :3], tolerance)
                if index is not None:
                    return prim.GetName(), _read_meshes(path).sigs[str(prim.GetPath())], index
    return None


# ---------------------------------------------------------------------------
# a published groom into a shot

@dataclass
class ShotResult:
    ok: bool
    message: str
    node: object = None
    notes: list = field(default_factory=list)


def shot_info(node) -> dict:
    """What `bring_in` built the node from ({} for a node made by hand)."""
    try:
        data = json.loads(node.userData(USER_DATA) or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def hair_digest(node) -> str:
    """What shapes the node's hair as one short text: its data and the settings in a lock's cache key. A setting that
    moves with the frame is left out. Two texts differ when the hair was changed between them."""
    still = {k: v for k, v in _groom_parms(node).items() if not node.parm(k).isTimeDependent()}
    return hashlib.sha1((ga.data_text(node) + json.dumps(still, sort_keys=True)).encode("utf-8")).hexdigest()[:16]


def node_state(node) -> dict:
    """What the Shot page shows of a node `bring_in` made."""
    info, anim, hair = shot_info(node), anim_of(node), hair_digest(node)
    return {"path": node.path(), "root": info.get("root", ""), "groom": info.get("groom_version", ""),
            "anim": anim.version if anim else "", "hair": hair,
            "edited": bool(info.get("hair")) and info["hair"] != hair,
            "locks": sum(not lk.excluded for lk in ga.view_data(node).locks)}


def scene_nodes() -> dict:
    """{(project, shot, instance), the first two lower case: node_state} of the nodes `bring_in` made."""
    out = {}
    for node in ga.find_nodes():
        info = shot_info(node)
        if info.get("instance"):
            out.setdefault((info["root"].lower(), info["shot"].lower(), info["instance"]), node_state(node))
    return out


def scene_mark() -> tuple:
    """Changes when the scene, or a shot's node in it, is another: cheap, the panel's poll reads it."""
    return hou.hipFile.path(), tuple(sorted((n.path(), n.userData(USER_DATA)) for n in ga.find_nodes()
                                            if n.userData(USER_DATA)))


def scene_file() -> str:
    """The scene's path, "" while it was never saved."""
    return "" if hou.hipFile.isNewFile() else hou.hipFile.path()


def undo_step(what: str):
    return hou.undos.group(f"{config.HDA_LABEL}: {what}")


STOPPED = (Cancelled, hou.OperationInterrupted)     # what a cancel raises out of bring_in and check_shot


def find_shot_node(anim: shot_files.ShotAnim):
    """The node already made for this instance of this shot, or None."""
    for node in ga.find_nodes():
        info = shot_info(node)
        if (info.get("root"), info.get("shot"), info.get("instance")) == (anim.root, anim.shot, anim.instance):
            return node
    return None


SCALP_VEX = """// the rest scalp's points on the animated mesh it was cut from (src_pt: the point there); another mesh there:
// no point at all, and the groom says the animated scalp has another point count
if (npoints(1) == detail(0, "src_points", 0)) v@P = point(1, "P", i@src_pt);
else removepoint(0, @ptnum);
"""


def _child(net, kind: str, name: str, at: tuple):
    """The container's node `name`, made when it is not there. Nodes already there are never moved."""
    node = net.node(name)
    if node is None:
        node = net.createNode(kind, name)
        node.setPosition(hou.Vector2(*at))
    return node


def _usd_import(net, name: str, at: tuple, path: str, prims: list[str]):
    node = _child(net, "usdimport", name, at)
    node.parm("filepath1").set(path)
    node.parm("primpattern").set(" ".join(prims))
    node.parm("input_unpack").set(1)
    node.parm("unpack_geomtype").set("polygons")
    return node


def bring_in(anim: shot_files.ShotAnim, groom_version: str = "", set_timeline: bool = True) -> ShotResult:
    """The published groom of `anim`'s asset (the newest version a shot can use by default) on that instance: one
    object /obj/<instance>_groom with the node, its rest inputs, the anim's tubes and the animated scalp. Done again
    for the same instance it updates that node's groom and anim in place; what is wired to its sim input stays, and
    with the same groom version so does hair changed in the shot. One undo step."""
    asset_dir = loader_logic.list_asset_dirs(Path(anim.root)).get(anim.asset) if anim.asset else None
    if asset_dir is None:
        return ShotResult(False, f"{anim.instance}: its asset is not known in {anim.root}")
    versions = shot_files.groom_versions(asset_dir)
    usable = [v for v, why in versions if not why]
    why = dict(versions)
    if groom_version and groom_version not in why:
        return ShotResult(False, f"{anim.asset} has no groom {groom_version}")
    version = groom_version or (usable[-1] if usable else (versions[-1][0] if versions else ""))
    if not version:
        return ShotResult(False, f"{anim.asset} has no published groom")
    if why[version]:
        return ShotResult(False, why[version])
    if not os.path.isfile(anim.path):
        return ShotResult(False, f"No anim file {anim.path}")
    if ga._node_type() is None:
        return ShotResult(False, f"{config.HDA_LABEL} is not installed")
    tool_dir = loader_logic.groom_publish_dir(asset_dir) / version / config.TOOL_DATA_DIR
    record = shot_files.read_record(tool_dir.parent)
    kit = record[shot_files.KIT_KEY]
    data = model.GroomData.from_json((tool_dir / "grooming_data.json").read_text(encoding="utf-8"))
    scalp = hou.Geometry()
    scalp.loadFromFile((tool_dir / kit["scalp"]).as_posix())

    # read everything before a node is made: a failure leaves the scene as it was
    notes: list[str] = []
    found = _read_meshes(anim.path)
    hair_names = set()
    if kit["hair"]:
        hair = hou.Geometry()
        hair.loadFromFile((tool_dir / kit["hair"]).as_posix())
        if hair.findPrimAttrib("name") is not None:
            hair_names = set(hair.primStringAttribValues("name"))
    cards = [p for p in found.sigs if p not in found.tubes and p.rsplit("/", 1)[-1] in hair_names]
    prims = list(found.tubes)
    if not prims or modelled.modelled_ids(data.locks):
        prims += cards                      # no tubes: the modelled hair mesh drives the hair, as before the rig
    if found.tubes and data.rig is None:
        notes.append(f"groom {version} was published without its hair rig: no lock can find its tube")
    if not prims:
        notes.append("the anim holds neither the hair rig nor the hair mesh: the hair stays at rest")
    source = scalp_source(scalp, asset_dir)
    head = shot_files.match_mesh(source[1], source[0], found.sigs) if source else None
    if source is None:
        notes.append("no mesh in the asset's UV publishes holds the scalp: the animated scalp is not wired")
    elif head is None:
        notes.append(f"the anim has no mesh like {source[0]}: the animated scalp is not wired")

    old = find_shot_node(anim)
    same_groom = old is not None and shot_info(old).get("groom_version") == version
    with hou.undos.group(f"{config.HDA_LABEL}: {anim.instance} groom {version} into {anim.shot}"):
        net = old.parent() if old is not None else hou.node("/obj").createNode("geo", f"{anim.instance}_groom")
        if old is None:
            ga._place_new(net)
        rest_scalp = _child(net, "file", "rest_scalp", (0, 4))
        rest_scalp.parm("file").set((tool_dir / kit["scalp"]).as_posix())
        rest_hair = None
        if kit["hair"]:
            rest_hair = _child(net, "file", "rest_hair", (3, 4))
            rest_hair.parm("file").set((tool_dir / kit["hair"]).as_posix())
        tubes = _usd_import(net, "anim_hair", (6, 4), anim.path, prims) if prims else None
        anim_scalp = None
        if head is not None:
            on_head = scalp.freeze(False, False)
            on_head.addAttrib(hou.attribType.Point, "src_pt", 0)
            on_head.setPointIntAttribValues("src_pt", [int(i) for i in source[2]])
            on_head.addAttrib(hou.attribType.Global, "src_points", 0)
            on_head.setGlobalAttribValue("src_points", int(source[1][0]))
            stash = _child(net, "stash", "scalp_points", (9, 6))
            stash.parm("stash").set(on_head)
            head_in = _usd_import(net, "anim_head", (12, 6), anim.path, [head])
            anim_scalp = _child(net, "attribwrangle", "anim_scalp", (9, 4))
            anim_scalp.setInput(0, stash)
            anim_scalp.setInput(1, head_in)
            anim_scalp.parm("class").set("point")
            anim_scalp.parm("snippet").set(SCALP_VEX)
        node = old if old is not None else _child(net, config.HDA_TYPE, "mono_grooming", (4, 1))
        for i, src in enumerate((rest_scalp, rest_hair, tubes, anim_scalp)):
            node.setInput(i, src)
        if not same_groom:
            _load_groom(node, data, kit, tool_dir)
        node.parm("shot_deform").set(1)
        node.setUserData(USER_DATA, json.dumps({
            "root": anim.root, "shot": anim.shot, "instance": anim.instance, "asset": anim.asset,
            "groom_version": version, "groom": (tool_dir.parent / os.path.basename(record["usd"])).as_posix(),
            "hair": shot_info(old).get("hair", "") if same_groom else hair_digest(node)}))
        node.setComment(f"{anim.shot} {anim.instance}: groom {version}, anim {anim.version}")
        node.setGenericFlag(hou.nodeFlag.DisplayComment, True)
        if old is None:
            node.setDisplayFlag(True)
            node.setRenderFlag(True)
        times = shot_files.timeline(anim)
        if set_timeline and times is not None:
            fps, first, last = times
            if hou.fps() != fps or tuple(hou.playbar.frameRange()) != (first, last):
                hou.setFps(fps)
                hou.playbar.setFrameRange(first, last)
                hou.playbar.setPlaybackRange(first, last)
                notes.append(f"timeline {first}-{last} at {fps:g} fps")
            if not first <= hou.frame() <= last:
                hou.setFrame(first)
    msg = f"{anim.instance}: groom {version} on {anim.shot} anim {anim.version}"
    return ShotResult(True, ". ".join([msg, *notes]), node, notes)


def _load_groom(node, data, kit: dict, tool_dir: Path) -> None:
    """The published groom into the node: its settings, frozen split, painted layers and data as they were."""
    for name, value in kit["parms"].items():
        parm = node.parm(name)
        if parm is not None:                # a setting this build no longer has
            parm.set(value)
    if node.parm(config.SPLIT_PENDING_PARM) is not None:
        node.parm(config.SPLIT_PENDING_PARM).set("")        # Publish caught the split up before it wrote it
    if kit["regions"] and node.parm(ga.PARM_REGIONS) is not None:
        regions = hou.Geometry()
        regions.loadFromFile((tool_dir / kit["regions"]).as_posix())
        node.parm(ga.PARM_REGIONS).set(regions)
    from apps.houdini import grooming_masks
    _layers, painted = grooming_masks.masks_from_publish(str(tool_dir))
    if node.parm(config.MASK_PARM) is not None:
        node.parm(config.MASK_PARM).set(painted if painted is not None else hou.Geometry())
    grooming_store.store(node, data)


# ---------------------------------------------------------------------------
# Cache shot

def anim_of(node) -> shot_files.ShotAnim | None:
    """The anim the node's inputs really read (tubes or hair mesh first, then the scalp), whoever wired it."""
    for i in (2, 3):
        start = node.inputs()[i] if len(node.inputs()) > i else None
        if start is None:
            continue
        for n in (start, *start.inputAncestors()):
            for p in n.parms():
                t = p.parmTemplate()
                if t.type() == hou.parmTemplateType.String and t.stringType() == hou.stringParmType.FileReference:
                    anim = shot_files.anim_of_path(p.evalAsString())
                    if anim is not None:
                        return anim
    return None


class _Roots:
    """How far the anim's hair is from its head: each lock's root at rest is tied to the nearest point of the rest
    scalp, and `off` gives the locks whose distance to that same point grew past the limit. The anim's hair and head
    are read apart, so a wrong transform on one of them shows (a rig published at (82, -31, -327) under a head at
    (82, 31, 327) cached in silence)."""

    def __init__(self, node):
        np = _np()
        from apps.houdini import grooming_shot
        self.node, self.unit = node, float(node.evalParm("unit_cm"))
        self.scalp = _floats(ga._cooked(node, "IN_SCALP"))
        self.limit = shot_files.ROOT_OFF_SHARE * float(np.ptp(self.scalp, axis=0).max()) if len(self.scalp) else 0.0
        self.tube = self._tie(self._firsts(ga._cooked(node, grooming_shot.NODE_REST_FRAMES))) if node.node(
            grooming_shot.NODE_REST_FRAMES) else {}
        self._mesh = None

    @staticmethod
    def _firsts(geo) -> dict:
        """{lock id: the first point of its line}."""
        if geo.findPrimAttrib("lock_id") is None:
            return {}
        P, at, out = _floats(geo), 0, {}
        for prim, lid in zip(geo.iterPrims(), geo.primIntAttribValues("lock_id")):
            out[int(lid)] = P[at]
            at += prim.numVertices()
        return out

    def _tie(self, places: dict) -> dict:
        """{lock id: (its scalp point, the distance at rest)}."""
        np = _np()
        out = {}
        for lid, p in places.items():
            d = np.linalg.norm(self.scalp - p, axis=1)
            out[lid] = int(d.argmin()), float(d.min())
        return out

    def mesh(self) -> tuple[dict, dict]:
        """The modelled hair mesh: ({lock id: its piece's point nearest the lock's root}, `_tie` of those points)."""
        if self._mesh is None:
            np = _np()
            rest, spines = ga._cooked(self.node, "mesh_pu"), ga._cooked(self.node, "SPINES")
            at, places = {}, {}
            pa = "mesh_piece" if spines.findPrimAttrib("mesh_piece") is not None else "piece"
            if rest.findPointAttrib("piece") is not None and spines.findPrimAttrib(pa) is not None:
                P, piece = _floats(rest), np.asarray(rest.pointIntAttribValues("piece"))
                roots = self._firsts(spines)
                for lid, pc in zip(spines.primIntAttribValues("lock_id"), spines.primIntAttribValues(pa)):
                    own = np.flatnonzero(piece == pc) if pc >= 0 else ()
                    if len(own):
                        at[lid] = int(own[np.linalg.norm(P[own] - roots[lid], axis=1).argmin()])
                        places[lid] = P[at[lid]]
            self._mesh = at, self._tie(places)
        return self._mesh

    def off(self, tubes=None, mesh=None, ids=()) -> dict:
        """{lock id: cm} at the current frame. `tubes`: the rig's lines; `mesh`: the animated hair mesh's geometry, read
        for the locks `ids`."""
        np = _np()
        S = _floats(ga._cooked(self.node, ga.NODE_ANIM_SCALP))
        if not self.limit or len(S) != len(self.scalp):
            return {}
        found = [(i, p, self.tube.get(i)) for i, p in self._firsts(tubes).items()] if tubes is not None else []
        if mesh is not None and ids:
            at, tied = self.mesh()
            P = _floats(mesh)
            found += [(i, P[at[i]], tied[i]) for i in ids if i in at and at[i] < len(P)]
        out = {}
        for i, p, tie in found:
            more = float(np.linalg.norm(p - S[tie[0]])) - tie[1] if tie else 0.0
            if more > self.limit:
                out[i] = more * self.unit
        return out


def _frame_state(node, frame: int, grows: set[int], roots: _Roots) -> shot_files.FrameState:
    """What the groom does at the current frame: only the follow's own nodes cook, no hair."""
    wired = len(node.inputs()) > 3 and node.inputs()[3] is not None
    scalp = ""
    if not wired:
        scalp = "No animated scalp is wired: the roots ride the tubes, not the skin"
    else:
        s = ga.animated_scalp(node)
        if not s["ok"]:
            scalp = (f"Animated scalp: {s['bad_points']} points not finite" if s["bad_points"] else
                     f"Animated scalp: {s['anim_points']} points, the rest scalp has {s['rest_points']}")
    moving: set[int] = set()
    off: dict = {}
    anim_wired = len(node.inputs()) > 2 and node.inputs()[2] is not None
    if anim_wired and ga._cooked(node, "RIG_TOPO").attribValue("rig_input"):
        from apps.houdini import grooming_shot
        name = grooming_shot.NODE_RIG_SIM if grooming_shot.sim_wired(node) and node.node(
            grooming_shot.NODE_RIG_SIM) else grooming_shot.NODE_RIG_SHOT
        geo = ga._cooked(node, name)
        if geo.findPrimAttrib("lock_id") is not None:
            moving.update(geo.primIntAttribValues("lock_id"))
        cards = node.node(grooming_shot.NODE_ANIM_CARDS)
        on_card = [i for i, (code, _why) in grooming_shot._card_status(cards.geometry()).items()
                   if code == modelled.FOLLOWS] if cards is not None else []
        moving.update(on_card)
        if not scalp:
            off = roots.off(geo, cards.geometry() if on_card else None, on_card)
    elif anim_wired:
        geo = ga._cooked(node, "ANIM_HAIR")     # the modelled hair mesh animated: all its locks or none
        if geo.findGlobalAttrib("deform_ok") is not None and geo.attribValue("deform_ok"):
            moving.update(grows - set(ga.drawn_ids(node)))
            if not scalp:
                off = roots.off(None, geo, moving)
        if not scalp:
            moving.update(ga.drawn_ids(node))
    return shot_files.FrameState(frame, frozenset(moving & grows), scalp, off)


def _range(anim, first, last) -> tuple[float, int, int]:
    times = shot_files.timeline(anim)
    fps, a, b = times if times else (hou.fps(), *(int(f) for f in hou.playbar.frameRange()))
    return fps, a if first is None else int(first), b if last is None else int(last)


def check_shot(node, first: int | None = None, last: int | None = None,
               progress: Progress | None = None) -> shot_files.ShotCheck:
    """What is wrong with the shot, before Cache shot writes a file: every frame's follow is cooked, not the hair.
    The frame and Houdini's update mode are put back. Raises Cancelled."""
    anim = anim_of(node)
    if anim is None:
        return shot_files.ShotCheck(blocked="No anim publish is wired: Cache shot cannot tell the shot and the "
                                            "character")
    if ga._inner(node, "GROOM") is None or node.parm(PARM_CACHE_PATH) is None:
        return shot_files.ShotCheck(blocked=f"This node is of an older {config.HDA_LABEL}: update the suite")
    _fps, a, b = _range(anim, first, last)
    data = ga.view_data(node)
    locks = {lk.id: lk.name for lk in data.locks if not lk.excluded}
    here, states = hou.frame(), []
    try:
        with _cooking():
            roots = _Roots(node)
            for f in range(a, b + 1):
                _step(progress, f - a, b - a + 1, f"Checking frame {f}")
                hou.setFrame(f)
                states.append(_frame_state(node, f, set(locks), roots))
    finally:
        hou.setFrame(here)
    times = shot_files.timeline(anim)
    out = shot_files.judge(states, locks, times[1:] if times else None)
    if not anim.asset:
        out.notes.append(f"{anim.instance}: its asset is not known, the loader will ask for it")
    return out


@dataclass
class CacheResult:
    ok: bool
    message: str
    version: str = ""
    folder: str = ""
    cancelled: bool = False


def cache_shot(node, first: int | None = None, last: int | None = None, progress: Progress | None = None,
               check: shot_files.ShotCheck | None = None) -> CacheResult:
    """Output 1 over the anim's range into a new version of the shot's groom, `<instance>`'s own folder. `check`: what
    `check_shot` said and the artist accepted (done here when not given); it is kept in publish_meta.json. Nothing is
    left in the publish folder by a cancel or an error."""
    staged = None
    here = hou.frame()
    try:
        check = check or check_shot(node, first, last, progress)
        if check.blocked:
            return CacheResult(False, check.blocked)
        anim = anim_of(node)
        fps, a, b = _range(anim, first, last)
        info = shot_info(node)
        exporter, path = ga._inner(node, NODE_CACHE_USD), node.parm(PARM_CACHE_PATH)
        staged = shot_files.StagedCache(anim.root, anim.shot, anim.instance)
        staged.open()
        frames, hair, started = list(range(a, b + 1)), hair_digest(node), time.perf_counter()
        with hou.undos.disabler(), _cooking():
            ga.ensure_split(node)
            strands = ga._cooked(node, ga.NODE_GROOM_REST).intrinsicValue("primitivecount")
            try:
                for i, f in enumerate(frames):
                    _step(progress, i, len(frames), f"Caching frame {f}")
                    hou.setFrame(f)
                    _check_hair(node, f, strands)
                    path.set(staged.frame_path(f))
                    exporter.parm("execute").pressButton()
                    if exporter.errors() or not os.path.isfile(staged.frame_path(f)):
                        raise RuntimeError(f"frame {f}: " + ("; ".join(exporter.errors()) or "no file was written"))
                    _stamp(staged.frame_path(f), fps)
                _step(progress, len(frames), len(frames), "Publishing")
            finally:
                path.set("")
        meta = dict(strands=strands, scene=hou.hipFile.path(), node=node.path(), hair=hair,
                    seconds_per_frame=round((time.perf_counter() - started) / len(frames), 3))
        version, folder = staged.commit(frames, lambda v: shot_files.cache_meta(
            anim, v, fps, a, b, info.get("groom_version", ""), info.get("groom", ""), check.lines(), **meta))
        return CacheResult(True, f"Cached {anim.instance} {version}: {anim.shot} frames {a}-{b}, {strands:,} strands",
                           version, folder)
    except (Cancelled, hou.OperationInterrupted):
        left = staged.abort() if staged else ""
        return CacheResult(False, "Cache shot cancelled, nothing was published" + _left(left), cancelled=True)
    except Exception as exc:  # noqa: BLE001 - told on the panel's line, never a dialog
        left = staged.abort() if staged else ""
        from tools.fx.grooming import logic
        return CacheResult(False, f"Cache shot failed, nothing was published: {logic.publish_error(exc)}" + _left(left))
    finally:
        hou.setFrame(here)


def _left(folder: str) -> str:
    return f" (could not remove {folder})" if folder else ""


def _check_hair(node, frame: int, strands: int) -> None:
    """The frame's hair is the groom's, strand for strand, every point a number: the loader's clips need one topology
    through the shot, and a NaN point breaks the render."""
    np = _np()
    geo = ga._cooked(node, "GROOM")
    n = geo.intrinsicValue("primitivecount")
    if n != strands:
        raise RuntimeError(f"frame {frame}: {n:,} strands, the groom has {strands:,}")
    if not np.isfinite(np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32)).all():
        raise RuntimeError(f"frame {frame}: hair points that are not numbers")


def _stamp(path: str, fps: float) -> None:
    """The anim's fps on the file when the scene's is another (USD Export writes the scene's)."""
    from pxr import Sdf
    layer = Sdf.Layer.FindOrOpen(path)
    if layer.timeCodesPerSecond != fps or layer.framesPerSecond != fps:
        layer.timeCodesPerSecond = layer.framesPerSecond = fps
        layer.Save()


__all__ = ["bring_in", "cache_shot", "check_shot", "anim_of", "shot_info", "find_shot_node", "stage_kit",
           "hair_digest", "node_state", "scene_nodes", "scene_mark", "scene_file", "undo_step", "STOPPED", "ShotResult",
           "CacheResult", "Cancelled"]
