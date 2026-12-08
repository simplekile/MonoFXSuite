"""MONO Grooming v0.3 note 49: Influence layers (the user's pick (a), 2026-12-06). A row of the density layers list of
its own kind: an owner like a density layer, paint / fill layers over white, a 0..1 result that multiplies Influence of
the locks under its owner. It never counts toward density."""

from __future__ import annotations

import pytest

from tools.fx.grooming import config, logic
from tools.fx.grooming.layers import SEL_LAYER
from tools.fx.grooming.model import GroomData

from test_grooming_layers import _env


def test_model_adds_moves_and_removes_an_influence_layer() -> None:
    data = GroomData()
    dens = data.add_mask(kind="density")
    infl = data.add_mask(kind="influence", scope="group", group="fringe")
    assert (infl.kind, infl.name, infl.parent, infl.scope, infl.group) == ("influence", "Influence 1", None,
                                                                           "group", "fringe")
    paint = data.add_mask(kind="paint", parent=infl.id)
    fill = data.add_mask(kind="fill", parent=infl.id, value=0.5)
    assert [m.id for m in data.mask_layers(infl.id)] == [paint.id, fill.id]
    assert paint.scope == "all" and paint.parent == infl.id
    assert [m.id for m in data.density_layers()] == [dens.id]                 # not a density layer
    assert [m.id for m in data.influence_layers()] == [infl.id]
    assert [m.id for m in data.parent_layers()] == [dens.id, infl.id]
    data.move_mask(infl.id, 0)                                                # one order with the density layers
    assert [m.id for m in data.parent_layers()] == [infl.id, dens.id]
    data.move_mask(paint.id, 0, parent=dens.id)                               # a mask layer may change owner
    assert data.mask(paint.id).parent == dens.id
    with pytest.raises(ValueError):
        data.move_mask(infl.id, 0, parent=dens.id)
    back = GroomData.from_json(data.to_json())                                # survives the node's JSON
    assert [m.kind for m in back.parent_layers()] == ["influence", "density"]
    assert sorted(data.remove_mask(infl.id)) == sorted([infl.id, fill.id])    # its mask layers go with it
    assert data.influence_layers() == [] and data.mask(paint.id) is not None


def test_density_order_leaves_influence_layers_out() -> None:
    data = GroomData()
    dens = data.add_mask(kind="density")
    data.add_mask(kind="influence")
    assert [m.id for m in logic.density_order(data.masks, 1, "fringe")] == [dens.id]


def _scalp():
    from apps.houdini import grooming_masks as gm
    np = pytest.importorskip("numpy")
    P = np.zeros((4, 3), np.float32)
    P[:, 0] = [0.0, 1.0, 2.0, 3.0]
    # two prims: (0, 1) and (2, 3)
    vertex_prim = np.array([0, 0, 1, 1])
    vertex_point = np.array([0, 1, 2, 3])
    return gm, np, P, vertex_prim, vertex_point


def test_influence_by_prim_unpainted_paint_opacity_and_product() -> None:
    gm, np, P, vp, vpt = _scalp()
    data = GroomData()
    groups = {1: "fringe", 2: "back"}
    assert gm.influence_by_prim(data, gm.MaskData(P), vp, vpt, 2, groups) is None   # no Influence layer: None
    allk = data.add_mask(kind="influence")
    paint = data.add_mask(kind="paint", parent=allk.id)
    md = gm.MaskData(P)
    out = gm.influence_by_prim(data, md, vp, vpt, 2, groups)
    assert out[1] == pytest.approx([1.0, 1.0]) and out[2] == pytest.approx([1.0, 1.0])   # unpainted = 1
    md.dab(paint.id, np.array([2, 3]), np.ones(2, np.float32), 0.0)                       # black on prim 1
    out = gm.influence_by_prim(data, md, vp, vpt, 2, groups)
    assert out[1] == pytest.approx([1.0, 0.0])
    md.dab(paint.id, np.array([3]), np.ones(1, np.float32), 1.0)                          # a corner white again
    assert gm.influence_by_prim(data, md, vp, vpt, 2, groups)[1] == pytest.approx([1.0, 0.5])   # corners' mean
    allk.opacity = 0.5
    assert gm.influence_by_prim(data, md, vp, vpt, 2, groups)[1] == pytest.approx([1.0, 0.75])
    allk.opacity = 1.0
    fr = data.add_mask(kind="influence", scope="group", group="fringe")
    data.add_mask(kind="fill", parent=fr.id, value=0.5)
    out = gm.influence_by_prim(data, md, vp, vpt, 2, groups)
    assert out[1] == pytest.approx([0.5, 0.25])                                           # the layers multiply
    assert out[2] == pytest.approx([1.0, 0.5])                                            # not the fringe's layer
    allk.on = False
    out = gm.influence_by_prim(data, md, vp, vpt, 2, groups)
    assert set(out) == {1} and out[1] == pytest.approx([0.5, 0.5])                        # only locks a layer reaches


def test_influence_layer_does_not_change_density() -> None:
    gm, np, P, _vp, _vpt = _scalp()
    data = GroomData()
    dens = data.add_mask(kind="density", density=300.0)
    dpaint = data.add_mask(kind="paint", parent=dens.id)
    md = gm.MaskData(P)
    md.dab(dpaint.id, np.array([0, 1]), np.ones(2, np.float32), 1.0)
    before = [a.copy() for a in md.compose(data, logic.density_order(data.masks, 1, "fringe"))]
    infl = data.add_mask(kind="influence")
    ipaint = data.add_mask(kind="paint", parent=infl.id)
    md.dab(ipaint.id, np.array([0, 1, 2, 3]), np.ones(4, np.float32), 0.0)
    after = md.compose(data, logic.density_order(data.masks, 1, "fringe"))
    assert all(np.array_equal(a, b) for a, b in zip(before, after))


def test_controller_adds_an_influence_layer_on_the_selected_row() -> None:
    adapter, view, c = _env()
    c.select_group("fringe")
    lid = c.add_influence_layer()
    layer = adapter.read_data(None).mask(lid)
    assert (layer.kind, layer.scope, layer.group) == ("influence", "group", "fringe")
    assert adapter.calls == [("add", "influence", lid)]                   # one adapter call: one undo step
    assert c.selection == (SEL_LAYER, (lid,))
    assert "Influence layer" in view.messages[-1][0]
    pid = c.add_mask_layer("paint")                                       # its mask layers go under it
    assert adapter.read_data(None).mask(pid).parent == lid
    c.select_locks([1, 2])
    assert c.add_influence_layer() is None
    assert "Influence layer" in view.messages[-1][0] and view.messages[-1][1]


def test_mask_kinds_name_influence_as_a_parent_kind() -> None:
    assert "influence" in config.MASK_KINDS and config.MASK_PARENT_KINDS == ("density", "influence", "territory")
