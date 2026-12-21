"""lock_infos' region-area pass kept per node (t199 P2): the same numbers as reading SCALP_REGIONS every time, kept
while what makes those prims is the same (`_region_area_key`) before SCALP_REGIONS cooks, after it and after the
reads, read again when any part of it changes, never kept without a split. Fakes stand in for hou (the hython bench
checks lock_infos on the real scenes)."""

from __future__ import annotations

import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config, logic


class _Id:
    def __init__(self, n):
        self.n = n

    def vexAttribDataId(self):
        return [7, 8, 0, self.n]


class _Attrib:
    def __init__(self, ids, name):
        self.ids, self.name = ids, name

    def dataId(self):
        return _Id(self.ids[self.name])


class _Fine:
    """SCALP_FINE's geometry: only its P and topology data ids are read."""

    def __init__(self):
        self.ids = {"P": 100, "topology": 200}

    def findPointAttrib(self, name):
        return _Attrib(self.ids, name)

    def topologyDataId(self):
        return _Id(self.ids["topology"])


class _Points:
    def __init__(self, n):
        self.n = n

    def intrinsicValue(self, name):
        assert name == "pointcount"
        return self.n


class _Sop:
    def __init__(self, sid, geo):
        self.sid, self.geo, self.cooks = sid, geo, 1
        self.during_cook = None          # a parm written while it cooks (Houdini handles Qt events mid-cook)

    def sessionId(self):
        return self.sid

    def cookCount(self):
        return self.cooks

    def geometry(self):
        return self.geo

    def cook(self):
        if self.during_cook is not None:
            self.during_cook()


class _Split:
    """The regions parm's geometry: its token."""

    def __init__(self, token):
        self.token = token

    def findGlobalAttrib(self, name):
        return object() if name == ga.ATTR_REGION_TOKEN and self.token else None

    def attribValue(self, name):
        return self.token


class _Parm:
    def __init__(self, value):
        self.value = value

    def eval(self):
        return self.value

    def evalAsGeometry(self):
        return self.value


class _Node:
    def __init__(self, sid=1, points=3):
        self.sid = sid
        self.frozen = _Sop(500 + sid, _Points(points))
        self.fine = _Sop(700 + sid, _Fine())
        self.regions = _Sop(800 + sid, None)       # SCALP_REGIONS: its geometry is what the test says the network made
        self.parms = {"unit_cm": _Parm(100.0), "root_far_cm": _Parm(0.5), ga.PARM_REGIONS: _Parm(_Split("tok1"))}

    def sessionId(self):
        return self.sid

    def node(self, name):
        return {"frozen_regions": self.frozen, ga.NODE_SCALP_FINE: self.fine,
                ga.NODE_SCALP_REGIONS: self.regions}.get(name)

    def parm(self, name):
        return self.parms.get(name)

    def evalParm(self, name):
        return self.parms[name].eval()


class _Scalp:
    """SCALP_REGIONS' cooked prims (lock_owners, area_cm2, owner_dist), counting the bulk reads."""

    def __init__(self, owners, areas, dists=None):
        self.owners, self.areas, self.dists, self.reads = owners, areas, dists, 0
        self.during_read = None          # a parm written while the prims are read

    def findPrimAttrib(self, name):
        got = {ga.ATTR_LOCK_OWNERS: self.owners, "area_cm2": self.areas, ga.ATTR_OWNER_DIST: self.dists}.get(name)
        return object() if got is not None else None

    def primIntListAttribValues(self, name):
        self.reads += 1
        if self.during_read is not None:
            self.during_read()
        return self.owners

    def primFloatAttribValues(self, name):
        self.reads += 1
        return self.areas

    def primFloatListAttribValues(self, name):
        self.reads += 1
        return self.dists


def _scalp(scale=1.0):
    # two shared prims and a bare one; owner_dist in scene units (unit_cm 100): 0.2 cm under the fade (weight 0), 0.6,
    # unknown (-1), 1 cm (weight 1), 0.4, none for the third owner (a short list), 0.45
    return _Scalp([(3,), (3, 5), (), (5, 7, 3), (7,)], [0.5 * scale, 1.25 * scale, 2.0, 0.75 * scale, 0.3],
                  [(0.002,), (0.006, -1.0), (), (0.01, 0.004), (0.0045,)])


def _main_pass(scalp, unit, far):
    """The pass as lock_infos ran it before (041164f), read for read."""
    area, floating = {}, {}
    owners, areas, dists = scalp.owners, scalp.areas, scalp.dists
    for k, (own, a) in enumerate(zip(owners, areas)):
        for j, lid in enumerate(own):
            area[lid] = area.get(lid, 0.0) + a / len(own)
            if dists is not None and j < len(dists[k]) and dists[k][j] >= 0 and far > 0:
                w = logic.falloff(dists[k][j] * unit, far, config.ROOT_FAR_SOFT)
                if w > 0:
                    floating[lid] = floating.get(lid, 0.0) + w * a / len(own)
    return area, floating


def _areas(node, scalp):
    """lock_infos' call: SCALP_REGIONS cooks into *scalp*, which comes back with the areas."""
    node.regions.geo = scalp
    got, area, floating = ga._region_areas(node)
    assert got is scalp
    return area, floating


@pytest.fixture(autouse=True)
def _empty_memo():
    ga._REGION_AREAS.clear()
    yield
    ga._REGION_AREAS.clear()


def test_the_pass_is_lock_infos_own_and_kept_while_its_key_holds():
    node, scalp = _Node(), _scalp()
    area, floating = _areas(node, scalp)
    assert (area, floating) == _main_pass(scalp, 100.0, 0.5)
    assert set(area) == set(floating) == {3, 5, 7} and scalp.reads == 3
    w = logic.falloff(0.006 * 100.0, 0.5, config.ROOT_FAR_SOFT)                         # lock 3: prim 1 only
    assert floating[3] == w * 1.25 / 2 and area[3] == 0.5 + 1.25 / 2 + 0.75 / 3
    again = _areas(node, scalp)
    assert again[0] is area and again[1] is floating and scalp.reads == 3            # nothing read again


def _token(node):
    node.parms[ga.PARM_REGIONS] = _Parm(_Split("tok2"))


def _split_rewritten(node):          # Fit to the new scalp: the same token, frozen_regions cooks again
    node.frozen.cooks += 1


def _older_split_rewritten(node):    # an older rule's split has no token at all
    node.parms[ga.PARM_REGIONS] = _Parm(_Split(""))
    node.frozen.cooks += 1


def _frozen_node_made_again(node):   # the HDA's inner nodes made again: a new node, its cook count from 1
    node.frozen = _Sop(900, _Points(3))


def _fine_p(node):
    node.fine.geo.ids["P"] += 1


def _fine_topology(node):
    node.fine.geo.ids["topology"] += 1


def _fine_cooked(node):              # a scalp prim attribute changed (owner_dist goes through when the split has none)
    node.fine.cooks += 1


def _fine_node_made_again(node):     # the HDA's inner nodes made again: SCALP_FINE too
    node.fine = _Sop(950, _Fine())


def _unit(node):
    node.parms["unit_cm"] = _Parm(1.0)


def _far(node):
    node.parms["root_far_cm"] = _Parm(0.25)


def _far_parm_gone(node):            # an older build: config.ROOT_FAR_CM
    del node.parms["root_far_cm"]


@pytest.mark.parametrize("change", [_token, _split_rewritten, _older_split_rewritten, _frozen_node_made_again, _fine_p,
                                    _fine_topology, _fine_cooked, _fine_node_made_again, _unit, _far, _far_parm_gone])
def test_any_part_of_the_key_reads_the_prims_again(change):
    node = _Node()
    _areas(node, _scalp())
    if change is _far_parm_gone:
        node.parms["root_far_cm"] = _Parm(0.75)      # so that ROOT_FAR_CM (0.5) is another value
        _areas(node, _scalp())
    change(node)
    scalp = _scalp(scale=2.0)                         # what the network made of the new inputs
    got = _areas(node, scalp)
    far = float(node.parms["root_far_cm"].eval()) if "root_far_cm" in node.parms else config.ROOT_FAR_CM
    assert scalp.reads == 3 and got == _main_pass(scalp, float(node.parms["unit_cm"].eval()), far)
    again = _scalp(scale=2.0)
    assert _areas(node, again) == got and again.reads == 0                           # and kept from there


@pytest.mark.parametrize("change", [_token, _split_rewritten, _fine_p, _fine_cooked, _unit, _far])
def test_a_parm_written_while_scalp_regions_cooks_reads_the_prims_and_keeps_nothing(change):
    """Houdini handles Qt events mid-cook (the split's catch-up timer, an artist's edit): the key before the cook is the
    kept one, the key after it is not, so the prims are read as before and the pass keeps nothing until it holds."""
    node = _Node()
    first = _areas(node, _scalp())
    node.regions.during_cook = lambda: change(node)
    scalp = _scalp(scale=2.0)
    got = _areas(node, scalp)
    far = float(node.parms["root_far_cm"].eval())
    assert scalp.reads == 3 and got == _main_pass(scalp, float(node.parms["unit_cm"].eval()), far)
    assert ga._REGION_AREAS[node.sid][1] is first[0]                                  # still the first, unused
    node.regions.during_cook = None
    again = _scalp(scale=2.0)
    assert _areas(node, again) == got and again.reads == 3                           # read once more, kept from there
    assert ga._REGION_AREAS[node.sid][1] is not first[0]


def test_a_parm_written_while_the_prims_are_read_keeps_nothing():
    node = _Node()
    scalp = _scalp()
    scalp.during_read = lambda: _unit(node)           # read after the prims, as before: unit_cm 1
    assert _areas(node, scalp) == _main_pass(scalp, 1.0, 0.5) != _main_pass(scalp, 100.0, 0.5)
    assert ga._REGION_AREAS == {}


def test_the_falloff_and_its_softness_are_in_the_key(monkeypatch):
    node = _Node()
    _areas(node, _scalp())
    monkeypatch.setattr(config, "ROOT_FAR_SOFT", 0.25)
    scalp = _scalp()
    assert _areas(node, scalp) == _main_pass(scalp, 100.0, 0.5) and scalp.reads == 3
    monkeypatch.setattr(logic, "falloff", lambda h, f, s: 1.0)
    scalp = _scalp()
    assert _areas(node, scalp) == _main_pass(scalp, 100.0, 0.5) and scalp.reads == 3


def test_nothing_is_kept_without_a_split():
    """No frozen point: region_prims gives each prim the nearest root's lock (the spines), which no key here names."""
    node = _Node(points=0)
    for _ in range(2):
        scalp = _scalp()
        assert _areas(node, scalp) == _main_pass(scalp, 100.0, 0.5) and scalp.reads == 3
    assert ga._REGION_AREAS == {}


def test_nothing_is_kept_when_the_key_cannot_be_read():
    node = _Node()
    node.frozen = None                                # an older build without the node
    node2 = _Node(sid=2)
    del node2.fine.geo.ids["topology"]                # a Houdini without the id (KeyError here, AttributeError there)
    for n in (node, node, node2, node2):
        scalp = _scalp()
        assert _areas(n, scalp) == _main_pass(scalp, 100.0, 0.5) and scalp.reads == 3
    assert ga._REGION_AREAS == {}


def test_a_scalp_without_owners_gives_nothing_and_raises_nothing():
    node = _Node()
    node.parms.clear()                                # evalParm raises: the key is None, the pass reads no parm
    assert _areas(node, _Scalp(None, [1.0])) == ({}, {}) and ga._REGION_AREAS == {}


def test_each_node_keeps_its_own_and_only_the_last_few():
    a, b = _Node(sid=1), _Node(sid=2)
    got_a = _areas(a, _scalp())
    got_b = _areas(b, _scalp(scale=3.0))
    assert got_a != got_b
    assert _areas(a, _scalp(scale=3.0))[0] is got_a[0]
    for sid in range(3, 3 + ga._REGION_AREAS_KEEP):
        _areas(_Node(sid=sid), _scalp())
    assert len(ga._REGION_AREAS) == ga._REGION_AREAS_KEEP and 1 not in ga._REGION_AREAS and 2 not in ga._REGION_AREAS
