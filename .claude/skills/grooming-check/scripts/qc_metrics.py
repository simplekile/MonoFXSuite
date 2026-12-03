"""MONO Grooming hair quality check: per-strand shape and fit numbers, per lock and overall, against the
approved reference groom. Headless, never saves the scene.

    hython qc_metrics.py <suite> <hip> <out_dir> [--ref <groom.usd>] [--fresh] [--mesh carried|modelled]

<suite>  the MonoFXSuite checkout whose otls/ and code to use
<hip>    a scene with one MONO Grooming node (its input 0 scalp, 1 hair mesh)
--ref    an approved groom USD (curves) to compare with; without it only the absolute limits apply
--fresh  empty the groom data, Detect and Split regions before measuring (after a root/region change)
--mesh   what a lock is measured against: `carried` (default) the node's MESH_CARRIED, each EDITED lock's mesh piece
         carried onto its edited spine (v0.2b), the mesh as it is for every other lock; `modelled` the hair mesh as
         modelled (`pieces`), for comparison only: an edited lock is bent away from it on purpose

Writes <out_dir>/qc_report.json and qc_report.md; exit code 1 when a check fails.
Everything is measured at rest (input 2, the shot deform, is ignored): the hair mesh is the target.

v0.2b: a lock drawn on the skin (`drawn` on SPINES, piece -1) has no mesh, so the mesh checks (distance to the mesh,
on another lock, coverage, width / start share / shape against the mesh) leave it out; its strands still count in the
shape checks (kink, zigzag, sharp, segments), in density (density x max(its skin, its cross-section), `lock_infos`)
and in the skin checks, and the "Drawn locks" section measures what can be: roots on the skin, strand count against
what is asked, hair width / thickness at four stations against the set width / thickness. The reference is always
measured against the modelled mesh (the approved groom was made on it). With no edit and no drawn lock every number
is the one this script gave before v0.2b.
"""

import json
import os
import sys
import time

import numpy as np

try:
    import hou
except ImportError:     # pytest imports the pure parts (tests/test_grooming_check_metrics.py)
    hou = None

SUITE = HIP = OUT = REF = None
FRESH = False
MESH_MODE = "carried"

# Per strand, over its polyline (prim wrangle). Input 1 = the hair mesh with `piece`, input 2 = the
# spines (lock_id -> piece). Angles in degrees, lengths in scene units (metres).
VEX_STRAND = r"""
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 3) { i@qc_short = 1; return; }
int own = -1, drawn = 0;
if (haspointattrib(0, "P") && hasprimattrib(0, "lock_id") && npoints(2) > 0) {
    int sp = findattribval(2, "prim", "lock_id", i@lock_id);
    if (sp >= 0) {
        own = prim(2, "piece", sp);
        if (hasprimattrib(2, "drawn")) drawn = prim(2, "drawn", sp);   // v0.2b: a lock drawn on the skin, no mesh
    }
}
i@qc_drawn = drawn;
vector P[];
foreach (int p; pts) { vector q = point(0, "P", p); append(P, q); }
float total = 0, maxseg = 0, maxang = 0;
int sharp = 0, rev = 0, bends = 0;
vector pc = {0, 0, 0};
for (int i = 1; i < n; i++) {
    float sl = distance(P[i], P[i - 1]);
    total += sl;
    maxseg = max(maxseg, sl);
    if (i < n - 1) {
        vector d0 = normalize(P[i] - P[i - 1]), d1 = normalize(P[i + 1] - P[i]);
        float ang = degrees(acos(clamp(dot(d0, d1), -1, 1)));
        maxang = max(maxang, ang);
        if (ang > 30) sharp++;
        if (ang > 4) {                      // a real bend: does it turn back the other way?
            vector c = normalize(cross(d0, d1));
            if (bends > 0 && dot(c, pc) < -0.5) rev++;
            pc = c;
            bends++;
        }
    }
}
float dmax = 0, dsum = 0, dtip = 0;
int other = 0;
for (int i = 0; i < n && !drawn; i++) {
    int hp; vector uv;
    float d = xyzdist(1, P[i], hp, uv);
    if (own >= 0 && prim(1, "piece", hp) != own) {
        float dself = xyzdist(1, "@piece=" + itoa(own), P[i], hp, uv);
        if (dself > d + 0.005) other++;      // nearer another lock's mesh by more than 5 mm
        d = dself;
    }
    dmax = max(dmax, d);
    dsum += d;
    if (i == n - 1) dtip = d;
}
f@qc_len = total;
f@qc_maxseg = maxseg;
f@qc_seg_ratio = maxseg / max(total / (n - 1), 1e-6);   // 1 = even segments
f@qc_maxang = maxang;
f@qc_sharp = float(sharp) / (n - 2);
f@qc_rev = float(rev) / max(n - 2, 1);                    // zigzag: turn reversals per segment
f@qc_dmax = drawn ? -1 : dmax;          // a drawn lock has no mesh: its mesh numbers do not apply
f@qc_dmean = drawn ? -1 : dsum / n;
f@qc_dtip = drawn ? -1 : dtip;
f@qc_other = drawn ? -1 : float(other) / n;
i@qc_npts = n;
"""

# Per strand point: where along the strand (0 root .. 1 tip), distance to its own lock's mesh, corner angle.
VEX_POINT = r"""
int pr = pointprims(0, @ptnum)[0];
int pts[] = primpoints(0, pr);
int n = len(pts), i = vertexprimindex(0, pointvertex(0, @ptnum));
f@qc_u = n > 1 ? float(i) / (n - 1) : 0.0;
int own = -1;
int lid = prim(0, "lock_id", pr);        // typed: an untyped prim() picks the wrong overload
int sp = findattribval(2, "prim", "lock_id", lid);
int drawn = 0;
if (sp >= 0) {
    own = prim(2, "piece", sp);
    if (hasprimattrib(2, "drawn")) drawn = prim(2, "drawn", sp);
}
i@qc_drawn = drawn;
int hp; vector uv;
float d = -1;
if (!drawn) d = xyzdist(1, @P, hp, uv);
if (!drawn && own >= 0 && prim(1, "piece", hp) != own) d = xyzdist(1, "@piece=" + itoa(own), @P, hp, uv);
f@qc_d = d;
f@qc_ang = 0;
if (i > 0 && i < n - 1) {
    vector a = normalize(@P - point(0, "P", pts[i - 1])), b = normalize(point(0, "P", pts[i + 1]) - @P);
    f@qc_ang = degrees(acos(clamp(dot(a, b), -1, 1)));
}
"""

# Per hair-mesh point: is there a strand within COVER_MM? Bald or see-through patches show as uncovered.
COVER_MM = 6.0
OUT_MARGIN_CM = 0.2   # hair this far beyond its lock's cross-section counts as outside the lock
# B7' (t100, item 9): the end of a lock, its last TIP_END_SHARE of the spine. The last tenth (tip_width_off) averaged
# the narrowing away: Helen's strands followed the mesh to 90 % of the length and then stayed 2-3.7x its width at
# the tip (hair_bang_09 0.35 vs 0.15 cm, hair_back_05 4.83 vs 1.29 cm; the user's "locks don't come to a point")
TIP_END_SHARE = 0.04
VEX_COVER = r"""
int hp; vector huv;
xyzdist(1, @P, hp, huv, %(r)s);          // the strand curves, not their points (2 cm apart)
i@qc_cov = hp >= 0;
""" % {"r": COVER_MM / 1000.0}

ATTRS = ("qc_len", "qc_maxseg", "qc_seg_ratio", "qc_maxang", "qc_sharp", "qc_rev", "qc_dmax", "qc_dmean",
         "qc_dtip", "qc_other")

TIP_END_MAX = 1.5      # set from t100's numbers (B7'), see the plan's B7' block
# Limits. Absolute ones always apply; `ref_x` = at most x times the reference groom's value when a
# reference is given (the approved groom is what "not messy" means for this asset).
LIMITS = {
    "kink_p95_deg": {"abs": 35.0, "ref_x": 1.5, "why": "sharp corners along a strand (zigzag, lightning)"},
    "zigzag_p95": {"abs": 0.15, "ref_x": 1.5, "why": "bends that turn back the other way, per segment"},
    "sharp_mean": {"abs": 0.02, "ref_x": 2.0, "why": "share of strand joints bent over 30 deg"},
    "maxseg_p95_cm": {"abs": 2.0, "ref_x": 1.5, "why": "long straight segments that cut across curves"},
    "dmax_p95_cm": {"abs": 2.0, "ref_x": 1.5, "why": "strand points far from their own lock's mesh"},
    "dtip_p95_cm": {"abs": 2.0, "ref_x": 1.5, "why": "tips flaring off the mesh (brush ends)"},
    "other_mean": {"abs": 0.02, "ref_x": None, "why": "strand points sitting on another lock's mesh"},
    "uncovered": {"abs": 0.10, "ref_x": 1.5, "why": "hair mesh with no strand within 6 mm: bald, see-through"},
    "lock_uncovered_worst": {"abs": 0.35, "ref_x": None, "why": "the barest lock"},
    "lock_width_ratio_worst": {"abs": None, "min": 0.7, "ref_x": None,
                               "why": "a lock's hair much narrower than its mesh (collapsed, twisted), the hair's own mass"},
    "lock_start_share_worst": {"abs": None, "min": 0.47, "ref_x": None, "v006": 0.47,
                               "why": "hair in the first 3/10 of a lock over the mesh's share there: a bare, thin start"},
    "lock_dmax_p95_worst_cm": {"abs": 3.0, "ref_x": None, "why": "the worst lock's far points"},
    "lock_kink_p95_worst_deg": {"abs": 50.0, "ref_x": None, "why": "the worst lock's corners"},
    # roots and density (ours only: the reference has no lock ids)
    "density_off_worst": {"abs": 0.15, "ref_x": None,
                          "why": "a lock's strand count off what density x its area asks (|actual/expected - 1|; "
                                 "a lock under density layers: x 0.15 / max(0.15, 2 / sqrt(expected)))"},
    "root_clumped": {"abs": 0.05, "ref_x": None, "v006": 0.32,
                     "stricter": "the user chose roots at the set density (2026-11-12): v006's hand-placed guides bunch "
                                 "its roots; v0.1's gathered roots (0.75) were the bald scalp between locks",
                     "why": "roots closer than 0.3x the even spacing 1/sqrt(density): brush-like root bunches"},
    "root_spacing_low": {"abs": None, "min": 0.45, "ref_x": None, "v006": 0.51,
                         "why": "median nearest-root distance over the even spacing (random ~0.5, even ~0.9-1.1)"},
    # the lock's shape against its mesh, along its length
    "width_start_off_worst": {"abs": 0.5, "ref_x": None,
                              "why": "hair width over mesh width in tenths 2-3 of the lock, worst (|ratio - 1|): a fan at the start"},
    "width_bulge_worst": {"abs": None, "max": 1.4, "ref_x": None, "v006": None,
                          "stricter": "v006 cannot be measured per lock: a guide groom, its strands do not follow the "
                                      "cards (11.7 when assigned to the nearest piece); 1.4 keeps the fringe fin out (2.0)",
                          "why": "widest tenth 2-9 of a lock over its mesh: a fin or fan along the lock"},
    "width_mid_off_worst": {"abs": 0.45, "ref_x": None,
                            "why": "hair width over mesh width, middle of the lock, worst lock (|ratio - 1|)"},
    "tip_width_off_worst": {"abs": 0.6, "ref_x": None,
                            "why": "hair width over mesh width in the last tenth: the end narrows (or flares) unlike its mesh"},
    "tip_end_wide_worst": {"abs": None, "max": TIP_END_MAX, "ref_x": None, "v006": None,
                           "why": "hair width over mesh width in the last 4 % of the lock, worst lock: the tip does not "
                                  "come to a point like its mesh (brush ends)"},
    "tip_center_off_worst": {"abs": 0.5, "ref_x": None,
                             "why": "hair centre off the mesh centre in the last tenth, in mesh widths"},
    "fold_share": {"abs": 0.01, "ref_x": None,
                   "why": "strand points turned over 60 deg from the mesh's direction there (folds, hooks)"},
    "lock_fold_worst": {"abs": 0.05, "ref_x": None, "why": "the worst lock's folded share"},
    "lock_turned_worst": {"abs": 0.10, "ref_x": None, "v006": None,
                          "stricter": "v006 cannot be measured per lock (guide groom, 0.78 by nearest piece); v0.1 0.05",
                          "why": "hair turned over 30 deg from its lock in one tenth (3-9) of it: strands crossing the lock "
                                 "to join it (a spike, a fuzzy patch, strands standing up from the skin, fuzz at a start)"},
    "lock_outside_worst": {"abs": 0.30, "ref_x": None, "v006": None,
                           "stricter": "v006 cannot be measured per lock (guide groom: its tips run past the cards, 0.97 by "
                                       "nearest piece; its shots show no hair crossing a gap). 0.30 sits under the spike / "
                                       "fuzz caps of 7e33860-9593a15 (0.32-0.53) and over v0.1's back locks (0.25), whose "
                                       "shots show no crossing hair",
                           "why": "hair beyond its lock's cross-section by 2 mm in one tenth (3-9): strands crossing the gap "
                                  "between the skin and a lock floating over it, in bundles (spike, fuzzy patch, standing strands)"},
    # the skin between locks (whorl roots and start extras, packed on purpose, left out)
    "skin_thin_share": {"abs": 0.05, "ref_x": None, "v006": 0.75,
                        "stricter": "the user: keep the skin at the set density where a lock lies within reach "
                                    "(2026-11-13); v006's roots bunch (spacing 0.51), so its skin reads thin between them",
                        "why": "scalp with under half the roots its regions ask for within 5 mm (skin left thin); skin "
                               "under floating mesh (its lock's mesh higher than the node's root_far_cm) left out"},
    "lock_skin_thin_worst": {"abs": 0.20, "ref_x": None, "stricter": "as skin_thin_share",
                             "why": "the thinnest lock region's thin share"},
}


def log(*a):
    print(*a, flush=True)


def measure(geo_node, mesh_node, spines_node, label):
    """Run VEX_STRAND on geo_node's curves; returns {attr: np.array} plus lock ids."""
    parent = geo_node.parent()
    w = parent.createNode("attribwrangle", f"qc_{label}")
    w.setInput(0, geo_node)
    w.setInput(1, mesh_node)
    if spines_node is not None:
        w.setInput(2, spines_node)
    w.parm("class").set(1)
    w.parm("snippet").set(VEX_STRAND)
    t = time.time()
    w.cook(force=True)
    if w.errors():
        raise RuntimeError(f"{label}: {w.errors()}")
    g = w.geometry()
    out = {a: np.array(g.primFloatAttribValues(a)) for a in ATTRS}
    out["lock_id"] = (np.array(g.primIntAttribValues("lock_id")) if g.findPrimAttrib("lock_id")
                      else np.full(len(out["qc_len"]), -1))
    names = g.findPrimAttrib("name")
    out["name"] = list(g.primStringAttribValues("name")) if names else [""] * len(out["qc_len"])
    out["drawn"] = np.array(g.primIntAttribValues("qc_drawn")) > 0      # v0.2b: no mesh, mesh numbers do not apply
    log(f"{label}: {len(out['qc_len'])} strands measured in {time.time() - t:.1f}s")
    w.destroy()
    return out


def profile(hair, mesh, spines, bins=10):
    """Root-to-tip profile: per tenth of the strand, own-mesh distance and corner angle."""
    w = hair.parent().createNode("attribwrangle", "qc_points")
    for k, n in enumerate((hair, mesh, spines)):
        w.setInput(k, n)
    w.parm("class").set(2)
    w.parm("snippet").set(VEX_POINT)
    g = w.geometry()
    if g is None:
        raise RuntimeError(f"qc_points: {w.errors()}")
    keep = np.array(g.pointIntAttribValues("qc_drawn")) == 0      # a drawn lock's points: no mesh to be near
    u = np.array(g.pointFloatAttribValues("qc_u"))[keep]
    d = np.array(g.pointFloatAttribValues("qc_d"))[keep] * 100
    a = np.array(g.pointFloatAttribValues("qc_ang"))[keep]
    rows = []
    for b in range(bins):
        sel = (u >= b / bins) & ((u < (b + 1) / bins) if b < bins - 1 else (u <= 1))
        if sel.any():
            rows.append({"u": f"{b / bins:.1f}-{(b + 1) / bins:.1f}", "dist_p50_cm": float(np.median(d[sel])),
                         "dist_p95_cm": float(np.percentile(d[sel], 95)),
                         "far_over_2cm": float(np.mean(d[sel] > 2)),
                         "angle_p95_deg": float(np.percentile(a[sel], 95)), "bent_over_60": float(np.mean(a[sel] > 60))})
    w.destroy()
    return rows


def coverage(mesh, hair_node):
    """Share of the hair mesh's points with a strand point within COVER_MM, overall and per piece."""
    w = mesh.parent().createNode("attribwrangle", "qc_cover")
    w.setInput(0, mesh)
    w.setInput(1, hair_node)
    w.parm("class").set(2)
    w.parm("snippet").set(VEX_COVER)
    g = w.geometry()
    if g is None:
        raise RuntimeError(f"qc_cover: {w.errors()}")
    cov = np.array(g.pointIntAttribValues("qc_cov"))
    if g.findPointAttrib("piece"):
        piece = np.array(g.pointIntAttribValues("piece"))
    else:
        piece = np.zeros(len(cov), int)
        log("qc_cover: the mesh has no point attribute `piece`, coverage per lock unknown")
    per = {int(p): float(cov[piece == p].mean()) for p in np.unique(piece)}
    w.destroy()
    return float(cov.mean()), per


def mesh_point_area(mesh_geo):
    """Per mesh point: the face area it stands for (each face's area shared by its points). Meshes are
    tessellated unevenly (Helen's caps: 23 % of a cap's points in its first tenth, 5 % of its area), so
    shares and spreads of the mesh weigh its points by this, not by count."""
    w = np.zeros(len(mesh_geo.iterPoints()))
    for pr in mesh_geo.prims():
        pts = [v.point().number() for v in pr.vertices()]
        if pts:
            w[pts] += pr.intrinsicValue("measuredarea") / len(pts)
    return w


def layer_strand_weights(node, hair_geo, unit_cm):
    """Per strand of the groom, what it counts for in the start-share check under density layers, or None
    without layers: 1 for a lock no layer covers; for a lock under layers 0 for a layer's own root (the
    second scatter) and 1 / keep for an automatic root, keep being the layers' keep where it stands (at least
    START_KEEP_MIN). A root stays with the chance keep, so the weighted strands stand for the lock's
    automatic groom: the check then says what it always said (did the TOOL leave the lock's start bare?), and a
    start the artist thinned or a lock painted denser along its length is not called a thin start (t64 B7:
    hair_base_20's whorl under a grey layer read 0.4185 against 0.576 without the layer).
    Also returns the ids of the locks under layers."""
    try:
        from apps.houdini import grooming_masks as gm
    except ImportError:
        return None, set()
    regions = node.node("SCALP_REGIONS").geometry()
    if not hasattr(gm, "keep_at") or regions.findGlobalAttrib(gm.ATTR_SET_OF) is None:
        return None, set()
    set_of = regions.intListAttribValue(gm.ATTR_SET_OF)
    lock = np.array(hair_geo.primIntAttribValues("lock_id"))
    w = np.ones(len(lock))
    counts = np.array([p.numVertices() for p in hair_geo.prims()])
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    roots = np.frombuffer(hair_geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)[starts]
    sid = np.array(hair_geo.primIntAttribValues("id")) if hair_geo.findPrimAttrib("id") is not None else np.zeros(len(lock), int)
    layered = set()
    for lid in np.unique(lock):
        k = set_of[lid] if 0 <= lid < len(set_of) else -1
        if k < 0:
            continue
        layered.add(int(lid))
        sel = np.nonzero(lock == lid)[0]
        keep = gm.keep_at(regions, k, roots[sel]).astype(float)
        w[sel] = np.where(sid[sel] >= MASK_ROOT_ID, 0.0, 1.0 / np.maximum(keep, START_KEEP_MIN))
    return w, layered


MASK_ROOT_ID = 10000000      # a layer's own root is numbered from here (build_hda VEX_MASK_TAG)
START_KEEP_MIN = 0.05        # an automatic root standing where the layers keep less than this weighs 1 / this


def width_ratios(hair_geo, mesh_geo, spine_geo, strand_weight=None):
    """Per lock: the hair's spread over the mesh's along its 2nd principal axis (its width). Strands
    fill a lock while mesh points sit on its surface, so a good lock is ~0.85-1.0; a lock whose hair
    collapsed or twisted inside its mesh (Helen's crown caps) is far below.
    `strand_weight` (per strand, `layer_strand_weights`): what each strand counts for in the start share only;
    a lock none of whose strands counts (every automatic root painted away) has no start share."""
    mp = np.array(mesh_geo.pointFloatAttribValues("P")).reshape(-1, 3)
    mpc = np.array(mesh_geo.pointIntAttribValues("piece"))
    mwt = mesh_point_area(mesh_geo)
    hp = np.array(hair_geo.pointFloatAttribValues("P")).reshape(-1, 3)
    counts = np.array([p.numVertices() for p in hair_geo.prims()])
    hl = np.repeat(np.array(hair_geo.primIntAttribValues("lock_id")), counts)
    # each hair point weighs the length of strand it stands for: every strand has the same point count,
    # so strands that join their lock part way along (root spread) packed their points toward the tip
    # and the unweighted spread of a curved cap read 0.43 while every tenth of it read 0.65-1.0
    seg = np.linalg.norm(np.diff(hp, axis=0), axis=1)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    wgt = np.zeros(len(hp))
    wgt[:-1] += 0.5 * seg
    wgt[1:] += 0.5 * seg
    wgt[starts[1:] - 1] -= 0.5 * seg[starts[1:] - 1]   # no segment from one strand's tip to the next root
    wgt[starts[1:]] -= 0.5 * seg[starts[1:] - 1]
    sw = None if strand_weight is None else np.repeat(np.asarray(strand_weight, float), counts)

    def spread(x, w=None):
        w = np.ones(len(x)) if w is None else np.maximum(w, 0)
        x = x - np.average(x, axis=0, weights=w)
        cov = (x * w[:, None]).T @ x / max(w.sum(), 1e-12)
        return np.sqrt(np.maximum(np.sort(np.linalg.eigvalsh(cov))[::-1], 0))
    out, raw, start = {}, {}, {}
    for p in spine_geo.prims():
        sel = hl == p.attribValue("lock_id")
        msel = mpc == p.attribValue("piece")
        m, mw, h = mp[msel], mwt[msel], hp[sel]
        if len(m) > 10 and len(h) > 10:
            lid = int(p.attribValue("lock_id"))
            raw[lid] = float(spread(h, wgt[sel])[1] / max(spread(m, mw)[1], 1e-9))
            # the hair's mass along the lock is matched to the mesh's (tenths of the spine, nearest spine
            # point): strands that join a lock part way along leave less hair at its start, which the
            # coverage checks measure; this one is about width (Helen's crown caps: every tenth 0.7-1.0,
            # the whole lock 0.6 before matching, with 2 % of the hair on a start holding 18 % of the mesh)
            sp = np.array([v.point().position() for v in p.vertices()])
            if len(sp) > 1:
                hb = np.minimum((nearest(h, sp) / (len(sp) - 1) * 10).astype(int), 9)
                mb = np.minimum((nearest(m, sp) / (len(sp) - 1) * 10).astype(int), 9)
                hw = wgt[sel]
                hmass = np.bincount(hb, weights=hw, minlength=10)
                mshare = np.bincount(mb, weights=mw, minlength=10) / max(mw.sum(), 1e-12)
                scale = np.where(hmass > 0, mshare / np.maximum(hmass, 1e-12), 0.0)
                out[lid] = float(spread(h, hw * scale[hb])[1] / max(spread(m, mw)[1], 1e-9))
                smass = hmass if sw is None else np.bincount(hb, weights=hw * sw[sel], minlength=10)
                if smass.sum() > 0:
                    start[lid] = float(smass[:3].sum() / max(smass.sum(), 1e-12) / max(mshare[:3].sum(), 1e-12))
            else:
                out[lid] = raw[lid]
    # the check is the hair's own mass (raw); the mass-matched one is printed beside it only
    width_ratios.matched = out
    width_ratios.start_share = start
    return raw


def hair_arrays(geo):
    """Points (n, 3), per point: strand index, lock id, u along the strand (0 root, 1 tip). The cached
    strands are contiguous (each strand's points in order), checked on the first ones."""
    pos = np.array(geo.pointFloatAttribValues("P")).reshape(-1, 3)
    counts = np.array([p.numVertices() for p in geo.prims()])
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    if len(pos) != counts.sum():
        raise RuntimeError("strands share points: cannot read them as contiguous runs")
    strand = np.repeat(np.arange(len(counts)), counts)
    lock = np.repeat(np.array(geo.primIntAttribValues("lock_id")), counts)
    u = (np.arange(len(pos)) - np.repeat(starts, counts)) / np.maximum(np.repeat(counts, counts) - 1, 1)
    return pos, strand, lock, u, starts, counts


def spine_arrays(sg):
    """lock id -> (points (k, 3), curveu (k,), tangents (k, 3), piece)."""
    out = {}
    for p in sg.prims():
        pts = p.points()
        P = np.array([q.position() for q in pts])
        cu = np.array([q.attribValue("curveu") for q in pts])
        t = np.gradient(P, axis=0)
        t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)
        out[int(p.attribValue("lock_id"))] = (P, cu, t, int(p.attribValue("piece")))
    return out


def nearest(a, b, chunk=20000):
    """Index in b of the nearest point to each of a (brute force in chunks; b is a spine, ~50 points)."""
    idx = np.empty(len(a), int)
    for i in range(0, len(a), chunk):
        d = ((a[i:i + chunk, None, :] - b[None, :, :]) ** 2).sum(-1)
        idx[i:i + chunk] = d.argmin(1)
    return idx


def nn_dist(x):
    """Each point's distance to its nearest other point (x: (n, 3), n up to a few thousand)."""
    out = np.empty(len(x))
    for i in range(0, len(x), 2000):
        d = ((x[i:i + 2000, None, :] - x[None, :, :]) ** 2).sum(-1)
        rows = np.arange(i, min(i + 2000, len(x)))
        d[rows - i, rows] = np.inf
        out[i:i + 2000] = np.sqrt(d.min(1))
    return out


def densest_spot(roots_cm, radius=1.0, sample=1500):
    """The densest spot of a groom's roots (a whorl): the root with the most roots within `radius` cm.
    Returns (centre, count there, roots / cm2 on that disc)."""
    if not len(roots_cm):
        return None, 0, 0.0
    cand = roots_cm[np.linspace(0, len(roots_cm) - 1, min(sample, len(roots_cm))).astype(int)]
    best, best_n = cand[0], -1
    for i in range(0, len(cand), 50):
        d = ((cand[i:i + 50, None, :] - roots_cm[None, :, :]) ** 2).sum(-1)
        n = (d <= radius * radius).sum(1)
        j = int(n.argmax())
        if n[j] > best_n:
            best, best_n = cand[i + j], int(n[j])
    return best, best_n, best_n / (np.pi * radius * radius)


def density_limit(expected: float) -> float:
    """|strands / expected - 1| allowed for a lock under density layers asked `expected` strands:
    max(0.15, 2 / sqrt(N)), the acceptance's limit."""
    return max(LIMITS["density_off_worst"]["abs"], 2.0 / np.sqrt(max(float(expected), 1e-9)))


def layer_cover_of(node):
    """(grooming_masks.layer_cover of the node, centroid of every SCALP_REGIONS prim in scene units), or
    (None, None) without density layers (or a suite from before them)."""
    try:
        from apps.houdini import grooming_masks as gm
    except ImportError:
        return None, None
    if not hasattr(gm, "layer_cover"):
        return None, None
    geo = node.node("SCALP_REGIONS").geometry()
    cover = gm.layer_cover(node, geo)
    if not cover:
        return None, None
    tables = gm._region_tables(node, geo)
    # layer_cover gives the density the layers ask of ONE lock on the whole prim; the checks below count a
    # lock's density on its own share of a prim (strands / (area / owners)), as its automatic density is
    share = np.maximum(tables["owners"], 1.0)
    cover = {lock_id: (prims, keep, add * share[prims]) for lock_id, (prims, keep, add) in cover.items()}
    P = np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(float)
    n = len(tables["owners"])
    cen = np.stack([np.bincount(tables["vertex_prim"], weights=P[tables["vertex_point"], k], minlength=n)
                    for k in range(3)], 1) / tables["corners"][:, None]
    return cover, cen


def roots_and_density(pos, starts, counts, lock_of_strand, infos, unit_cm, whorl=None, cover=None, cen=None):
    """Per lock: strands against density x area (`logic.lock_strands`, what the tool means to grow), and
    how the roots spread: median nearest-root distance over the even spacing 1/sqrt(actual density on the
    lock's area), and the share of roots closer than 0.3x that spacing (bunched roots). Whorl roots
    (`whorl_root`) and start extras (`start_extra`), strands the tool packs on purpose on top of a lock's
    count, are left out of all three and counted apart. A lock's start roots (`start_root` without `whorl_root`: its own strands, laid out
    round its root) are counted and measured like any other.

    A lock under density layers (v0.2a; `cover`, `cen` from layer_cover_of) is asked different densities on
    different skin (150 here, 5,104 on the painted crown), so one even spacing for the whole lock would
    call every root of its dense part bunched: each root's distance to its nearest root is held against the
    spacing asked WHERE THE ROOT IS, 1 / sqrt(automatic x keep + the layers' density there). Without a
    layer that is the lock's one density, as before."""
    roots = pos[starts]
    whorl = np.zeros(len(roots), dtype=bool) if whorl is None else whorl
    out = {}
    for info in infos:
        own = lock_of_strand == info.id
        sel = own & ~whorl
        n = int(sel.sum())
        if n < 3:
            continue
        area = max(info.region_area_cm2, 1e-6)
        spacing = 1.0 / np.sqrt(n / area)                    # cm, if the roots sat evenly on the area
        d = nn_dist(roots[sel]) * unit_cm
        spacing_ratio, clumped = float(np.median(d) / spacing), float(np.mean(d < 0.3 * spacing))
        if cover is not None and info.id in cover:
            prims, keep, add = cover[info.id]
            auto = (getattr(info, "auto_strands", 0) or info.strands) / area
            r = roots[sel]
            near = np.empty(len(r), dtype=int)
            for i in range(0, len(r), 500):
                near[i:i + 500] = ((r[i:i + 500, None, :] - cen[prims][None, :, :]) ** 2).sum(-1).argmin(1)
            asked = auto * keep[near] + add[near]              # roots / cm2 asked at each root
            ok = asked > 1e-6
            if ok.sum() >= 3:
                local = 1.0 / np.sqrt(asked[ok])
                spacing_ratio = float(np.median(d[ok] / local))
                clumped = float(np.mean(d[ok] < 0.3 * local))
        out[info.id] = {"strands": n, "expected": int(info.strands), "density_ratio": n / max(info.strands, 1),
                        "spacing_ratio": spacing_ratio, "clumped": clumped,
                        "area_cm2": area, "mask_share": float(getattr(info, "mask_share", 1.0)),
                        "layered": bool(getattr(info, "layered", False)),
                        "auto_strands": int(getattr(info, "auto_strands", 0) or info.strands),
                        "layer_strands": int(getattr(info, "layer_strands", 0))}
    return out


ROOT_GAP_CM = 0.3   # config.ROOT_GAP_CM: a root edge this far off the skin floats
ROOT_FAR_CM = 0.5   # config.ROOT_FAR_CM; the node's root_far_cm wins: the skin it thins on purpose
VEX_ARCH = r"""
// skin under floating mesh: every owner's mesh lies over ROOT_FAR_CM above it (the tool moves those roots to
// the lock's start on purpose, as the hand groom does)
int own[] = i[]@lock_owners;
i@qc_arch = len(own) > 0;
float uc = %(unit)s;
vector c = primuv(0, "P", @primnum, {0.5, 0.5, 0});
foreach (int o; own) {
    int sp = findattribval(2, "prim", "lock_id", o);
    if (sp < 0) { i@qc_arch = 0; break; }
    int hp; vector uv;
    float d = xyzdist(1, "@piece=" + itoa(prim(2, "piece", sp)), c, hp, uv) * uc;
    if (d <= %(far)s) { i@qc_arch = 0; break; }
}
"""


VEX_ROOT_PRIM = r"""
int rp; vector ruv;
xyzdist(1, point(0, "P", primpoint(0, @primnum, 0)), rp, ruv);
i@qc_rprim = rp;
int w = prim(0, "whorl_root", @primnum), e = prim(0, "start_extra", @primnum);
i@qc_extra = w || e;
"""


def skin_density(hair, regions, mesh, spines, infos, unit_cm, radius_cm=0.5, far_cm=ROOT_FAR_CM, cover=None):
    """The skin between locks: per scalp prim of the frozen split (SCALP_REGIONS), the roots within
    `radius_cm` of it against what its regions ask for there (each owner's strands / its region area; a
    shared prim the mean of its owners'), both summed over the prims in that disc, so prim size and region
    borders cancel out. Whorl roots and start extras (`whorl_root`, `start_extra`: strands packed on purpose
    on top of the lock's count) are left out: what is left must cover the skin evenly.

    Density layers (v0.2a, `cover`: grooming_masks.layer_cover, per lock its prims with the layers' keep and
    density there): a prim asks each owner's automatic density x keep + the layers' density, over its
    owners. Returns per prim (owners, area cm2, ratio, under floating mesh, asked, centre cm): `asked` is False where
    the skin within `radius_cm` asks for less than one root in all (painted "= 0"): there is nothing to be
    thin against. Skin under floating mesh a layer covers in full is judged like any other (the artist
    painted its density); elsewhere it stays the tool's own thin skin."""
    w = hair.parent().createNode("attribwrangle", "qc_root_prim")
    w.setInput(0, hair)
    w.setInput(1, regions)
    w.parm("class").set(1)
    w.parm("snippet").set(VEX_ROOT_PRIM)
    g = w.geometry()
    if g is None:
        raise RuntimeError(f"qc_root_prim: {w.errors()}")
    rprim = np.array(g.primIntAttribValues("qc_rprim"))
    extra = np.array(g.primIntAttribValues("qc_extra")) > 0
    w.destroy()
    # skin under floating mesh (every owner's mesh over ROOT_FAR_CM above it): the tool moves those roots to
    # the lock's start on purpose, as the hand groom does, so that skin is left out and reported apart
    wa = regions.parent().createNode("attribwrangle", "qc_arch")
    wa.setInput(0, regions)
    wa.setInput(1, mesh)
    wa.setInput(2, spines)
    wa.parm("class").set(1)
    wa.parm("snippet").set(VEX_ARCH % {"far": far_cm, "unit": unit_cm})
    rg = wa.geometry()
    if rg is None:
        raise RuntimeError(f"qc_arch: {wa.errors()}")
    arch = np.array(rg.primIntAttribValues("qc_arch")) > 0
    owners = rg.primIntListAttribValues("lock_owners")
    area = np.array(rg.primFloatAttribValues("area_cm2"))
    P = np.array(rg.pointFloatAttribValues("P")).reshape(-1, 3)
    cen = np.array([P[[v.point().number() for v in pr.vertices()]].mean(0) for pr in rg.prims()]) * unit_cm
    # each owner's automatic density (its count without layers over its skin); under layers a prim asks
    # automatic x keep + the layers' density of each owner (logic.layer_density), without layers the automatic
    dens = {i.id: (getattr(i, "auto_strands", 0) or i.strands) / max(i.region_area_cm2, 1e-6) for i in infos}
    keep_of, add_of = {}, {}
    for lock_id, (prims, keep, add) in (cover or {}).items():
        k = np.ones(len(area))
        k[prims] = keep
        a = np.zeros(len(area))
        a[prims] = add
        keep_of[lock_id], add_of[lock_id] = k, a
    want = np.zeros(len(area))
    full = np.zeros(len(area), dtype=bool)        # a layer covers the prim for every owner
    for pr, own in enumerate(owners):
        if not own:
            continue
        tot, least = 0.0, 0.0
        for o in own:
            k = keep_of[o][pr] if o in keep_of else 1.0
            tot += dens.get(o, 0.0) * k + (add_of[o][pr] if o in add_of else 0.0)
            least = max(least, k)
        want[pr] = tot / len(own) * area[pr]
        full[pr] = least <= 0.01
    arch = arch & ~full          # painted in full: the density there is the artist's, judged like any skin
    have = np.bincount(rprim[(rprim >= 0) & ~extra], minlength=len(area)).astype(float)
    ratio = np.ones(len(area))
    asked = np.ones(len(area), dtype=bool)
    r2 = radius_cm * radius_cm
    for i in range(0, len(cen), 1000):
        near = ((cen[i:i + 1000, None, :] - cen[None, :, :]) ** 2).sum(-1) <= r2
        wanted = near @ want
        ratio[i:i + 1000] = (near @ have) / np.maximum(wanted, 1e-9)
        asked[i:i + 1000] = wanted >= 1.0
    return owners, area, ratio, arch, asked, cen


LATEST_SKIN_UNCOVERED_MAX = 0.05   # skin under a lock with Latest join under 1: share with no hair within 0.5 cm


def latest_join_locks(data) -> set:
    """Lock ids whose Latest join (setting `join_limit`, v0.2b) resolves under 1: their late roots start the lock on
    purpose (the artist's setting), so the skin they own is left out of the thin-skin numbers."""
    out = set()
    for lk in getattr(data, "locks", []):
        try:
            if float(data.resolve(lk.id).get("join_limit", 1.0)) < 1.0:
                out.add(lk.id)
        except KeyError:
            continue
    return out


def skin_thin_numbers(owners, area, ratio, arch, asked, latest_ids=frozenset()):
    """The thin-skin numbers over the skin that asks for roots: skin under floating mesh (`arch`) and skin owned by a
    lock with Latest join under 1 (`latest_ids`, any owner) left out. Returns (skin_thin_share, {lock id: its thin
    share}, has, thin, latest): `has` the prims judged, `thin` those with under half the roots asked within 5 mm,
    `latest` the prims left out for Latest join. With no such lock every number is the one before it existed."""
    area = np.asarray(area, dtype=float)
    owned = np.array([len(o) > 0 for o in owners], dtype=bool)
    lat = set(latest_ids)
    latest = np.array([bool(set(o) & lat) for o in owners], dtype=bool) if lat else np.zeros(len(area), dtype=bool)
    has = owned & ~np.asarray(arch, dtype=bool) & np.asarray(asked, dtype=bool) & ~latest
    thin = has & (np.asarray(ratio) < 0.5)
    share = float(area[thin].sum() / max(area[has].sum(), 1e-9))
    per = {}
    for own, a, h, th in zip(owners, area, has, thin):
        for o in own:
            tot = per.setdefault(o, [0.0, 0.0])
            tot[0] += a
            tot[1] += a if th else 0.0
    return share, {o: v[1] / max(v[0], 1e-9) for o, v in per.items()}, has, thin, latest


def near_any(query, pts, radius):
    """For each query point, whether any of `pts` lies within `radius` (same unit), by a grid of `radius` cells."""
    query = np.asarray(query, dtype=float).reshape(-1, 3)
    pts = np.asarray(pts, dtype=float).reshape(-1, 3)
    out = np.zeros(len(query), dtype=bool)
    if not len(query) or not len(pts):
        return out
    lo = np.minimum(pts.min(0), query.min(0)) - 2 * radius
    kp = np.floor((pts - lo) / radius).astype(np.int64)
    kq = np.floor((query - lo) / radius).astype(np.int64)
    dim = np.maximum(kp.max(0), kq.max(0)) + 3

    def key(k):
        return k[:, 0] + dim[0] * (k[:, 1] + dim[1] * k[:, 2])

    order = np.argsort(key(kp), kind="stable")
    sk, sp = key(kp)[order], pts[order]
    r2 = radius * radius
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                todo = np.nonzero(~out)[0]
                if not len(todo):
                    return out
                kk = key(kq[todo] + np.array([dx, dy, dz]))
                a, b = np.searchsorted(sk, kk, "left"), np.searchsorted(sk, kk, "right")
                for i, j0, j1 in zip(todo, a, b):
                    if j1 > j0 and (((sp[j0:j1] - query[i]) ** 2).sum(1) <= r2).any():
                        out[i] = True
    return out


def latest_skin_lines(area, roots_near, hair_near):
    """Skin under Latest join (one entry per prim of it): its area, the share with no root of any lock within 0.5 cm
    (bare, reported) and the share with no hair point of any lock within 0.5 cm of it (uncovered: bare at the skin's
    surface, graded), by area. Not what a camera sees: hair hanging 0.6-6 cm over the skin does not count. Points, not
    segments, against one centre a prim."""
    area = np.asarray(area, dtype=float)
    tot = float(area.sum())
    if tot <= 0:
        return {"area_cm2": 0.0, "bare_share": 0.0, "uncovered_share": 0.0}
    return {"area_cm2": tot,
            "bare_share": float(area[~np.asarray(roots_near, bool)].sum() / tot),
            "uncovered_share": float(area[~np.asarray(hair_near, bool)].sum() / tot)}


def arc_share(P):
    """Each point's share of a polyline's arc length (0 first .. 1 last)."""
    P = np.asarray(P, dtype=float)
    S = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return S / S[-1] if S[-1] > 0 else np.linspace(0.0, 1.0, len(P))


def smooth01(x, width):
    """Houdini's smooth(0, width, x): 0 at 0, 1 from `width` on, a cubic between (the root fade of the tilt)."""
    f = np.clip(np.asarray(x, dtype=float) / np.maximum(np.asarray(width, dtype=float), 1e-9), 0.0, 1.0)
    return f * f * (3.0 - 2.0 * f)


def tilt_angles(tilt, share, v=None, blend=None):
    """The angle (radians) the network turned each hair point by about its spine (`VEX_STRAND_TILT`): the lock's
    tilt at its spine share (`logic.tilt_at`), faded in from the strand's root over its `fit_blend` (`v` the point's
    place along its strand, 0 root .. 1 tip). No tilt: zeros."""
    share = np.asarray(share, dtype=float)
    if not tilt:
        return np.zeros_like(share)
    from tools.fx.grooming import logic
    ang = np.asarray(logic.tilt_at(tilt, share), dtype=float)
    if v is not None and blend is not None:
        ang = ang * smooth01(v, blend)
    return ang


def tilt_directions(hp, centre, t, ang, first, seglen):
    """The direction each hair point would run if the lock's asked tilt were its only turn: the spine's `t` plus the
    sideways speed of an offset turned by an angle that changes along the strand, `dang/ds (t x o)` (o the point's
    offset across the spine; a turn about t moves o by dang (t x o)). The same segment convention as the hair's
    tangents (each point the segment before it, a strand's first point the one after). No tilt (ang 0): `t`, so an
    untilted groom reads as it always did."""
    ang = np.asarray(ang, dtype=float)
    if not np.any(ang):
        return t
    d = np.zeros_like(ang)
    d[1:] = ang[1:] - ang[:-1]
    nxt = np.zeros_like(ang)
    nxt[:-1] = ang[1:] - ang[:-1]
    d[first] = nxt[first]
    other = hp.copy()                            # the segment's other end: the offset is taken at its middle
    other[1:] = hp[:-1]
    lead = np.nonzero(first)[0]
    lead = lead[lead + 1 < len(hp)]
    other[lead] = hp[lead + 1]
    along = np.abs(np.sum((hp - other) * t, axis=1))     # the turn is per length ALONG the spine, not of the segment
    rate = d / np.where(along > 1e-12, along, np.maximum(seglen, 1e-12))
    o = 0.5 * (hp + other) - centre
    o = o - t * np.sum(o * t, axis=1, keepdims=True)
    return _unit_rows(t + rate[:, None] * np.cross(t, o))


def face_samples(geo, per_piece=4000, seed=7):
    """(points, piece) spread over the mesh's FACES by area, `per_piece` a piece (B7' tip end: a card has one or two
    vertex rows in its last 4 %, so its vertices gave its end a width of their own; hair_bang_07 read 1.59 while its
    strands and its faces both measure 0.42 cm there). Polygons as fans of triangles; the piece of a face is its first
    point's."""
    from apps.houdini import grooming_masks as gm
    P = np.array(geo.pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
    piece = np.array(geo.pointIntAttribValues("piece"))
    vprim, vpoint = gm._vertex_tables(geo)
    order = np.argsort(vprim, kind="stable")
    vprim, vpoint = vprim[order], vpoint[order]
    counts = np.bincount(vprim, minlength=int(vprim.max()) + 1 if len(vprim) else 0)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    n_tri = np.maximum(counts - 2, 0)
    poly = np.repeat(np.arange(len(counts)), n_tri)
    j = np.arange(int(n_tri.sum())) - np.repeat(np.cumsum(n_tri) - n_tri, n_tri)
    st = starts[poly]
    T = np.stack([vpoint[st], vpoint[st + j + 1], vpoint[st + j + 2]], 1)
    A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(B - A, C - A), axis=1)
    tp = piece[T[:, 0]]
    rng = np.random.default_rng(seed)
    pts, pcs = [], []
    for pc in np.unique(tp):
        sel = np.nonzero(tp == pc)[0]
        w = area[sel]
        if not len(sel) or w.sum() <= 0:
            continue
        k = rng.choice(sel, size=per_piece, p=w / w.sum())
        r1, r2 = np.sqrt(rng.random(per_piece)), rng.random(per_piece)
        pts.append(A[k] * (1 - r1)[:, None] + B[k] * (r1 * (1 - r2))[:, None] + C[k] * (r1 * r2)[:, None])
        pcs.append(np.full(per_piece, pc))
    if not pts:
        return np.zeros((0, 3)), np.zeros(0, dtype=int)
    return np.concatenate(pts), np.concatenate(pcs)


def shape_along(pos, lock, u, mesh_pos, mesh_piece, spines, bins=10, unit_cm=100.0, tilts=None, blend=None,
                faces=None):
    """Per lock and tenth of its spine: hair width / mesh width (spread across the lock, perpendicular
    to the spine), hair centre off the mesh centre (in mesh widths), and the share of strand points whose
    direction turns over 60 deg from the spine's there. Hair and mesh points take the curveu of their
    nearest spine point, so both are binned the same way, independent of the tool's own measurement.
    A tilted lock (`tilts`: lock id -> its handles' tilts, radians; `blend`: each point's strand fit_blend) is
    measured against the direction its asked tilt gives each strand (`tilt_directions`), not the spine's alone
    (t97 should-fix 8: a 90 deg tilt of hair_back_05 read 0.224 turned); an untilted lock as before."""
    tang = np.zeros_like(pos)
    tang[1:] = pos[1:] - pos[:-1]
    first = np.concatenate([[True], (lock[1:] != lock[:-1]) | (u[1:] == 0)])
    tang[first] = 0
    nxt = np.zeros_like(pos)
    nxt[:-1] = pos[1:] - pos[:-1]
    tang[first] = nxt[first]
    seglen = np.linalg.norm(tang, axis=1)          # each point stands for the segment before it (root: after)
    tang /= np.maximum(seglen[:, None], 1e-12)

    def width(x, t):
        """Width of a point cloud across direction t: sqrt(12 var) of its widest perpendicular axis
        (a uniform spread of width w has var w^2 / 12), and its centre."""
        if len(x) < 6:
            return None, None
        c = x.mean(0)
        y = x - c
        y = y - np.outer(y @ t, t)
        ev = np.linalg.eigvalsh(np.cov(y.T))
        return float(np.sqrt(12 * max(ev[-1], 0))), c

    def outside(h, m, t, w):
        """Share of the hair (weighted by w) beyond the mesh's cross-section here by over OUT_MARGIN_CM:
        on the mesh's two principal axes across t, outside its 1-99 % extent."""
        if len(m) < 8 or len(h) == 0:
            return 0.0
        c = m.mean(0)
        y = m - c
        y = y - np.outer(y @ t, t)
        ax = np.linalg.eigh(np.cov(y.T))[1][:, 1:]                # the two widest axes (across t)
        mm, hh = y @ ax, (h - c) @ ax
        lo, hi = np.percentile(mm, 1, axis=0), np.percentile(mm, 99, axis=0)
        e = OUT_MARGIN_CM / unit_cm
        out = ((hh < lo - e) | (hh > hi + e)).any(1)
        return float(w[out].sum() / max(w.sum(), 1e-12))

    out = {}
    tilts = tilts or {}
    for lid, (sp, cu, st, piece) in spines.items():
        hs = lock == lid
        ms = mesh_piece == piece
        if hs.sum() < 50 or ms.sum() < 20:
            continue
        hp, mp = pos[hs], mesh_pos[ms]
        hi, mi = nearest(hp, sp), nearest(mp, sp)
        hb, mb = np.minimum((cu[hi] * bins).astype(int), bins - 1), np.minimum((cu[mi] * bins).astype(int), bins - 1)
        want = st[hi]
        if tilts.get(lid):
            ang = tilt_angles(tilts[lid], arc_share(sp)[hi], u[hs], None if blend is None else blend[hs])
            want = tilt_directions(hp, sp[hi], st[hi], ang, first[hs], seglen[hs])
        cosang = np.abs(np.einsum("ij,ij->i", tang[hs], want))
        fold = float(np.mean(cosang < np.cos(np.radians(60))))
        sl = seglen[hs]
        rows = []
        for b in range(bins):
            t = st[min(int((b + 0.5) / bins * (len(sp) - 1)), len(sp) - 1)]
            hw, hc = width(hp[hb == b], t)
            mw, mc = width(mp[mb == b], t)
            if hw is None or mw is None or mw <= 1e-6:
                rows.append(None)
                continue
            off = hc - mc
            off = off - (off @ t) * t
            sb = sl[hb == b]
            turned = float(sb[cosang[hb == b] < np.cos(np.radians(30))].sum() / max(sb.sum(), 1e-12))
            rows.append({"ratio": hw / mw, "center_off": float(np.linalg.norm(off) / mw), "turned": turned,
                         "outside": outside(hp[hb == b], mp[mb == b], t, sb)})
        # B7': the end of the lock, the same width measure over its last TIP_END_SHARE (by nearest spine point)
        te = 1.0 - TIP_END_SHARE
        tw, _c = width(hp[cu[hi] >= te], st[-1])
        if faces is not None and (faces[1] == piece).sum() >= 20:
            fp = faces[0][faces[1] == piece]
            mw, _c = width(fp[cu[nearest(fp, sp)] >= te], st[-1])
        else:
            mw, _c = width(mp[cu[mi] >= te], st[-1])
        tip_end = tw / mw if tw is not None and mw is not None and mw > 1e-6 else None
        out[lid] = {"bins": rows, "fold": fold, "tip_end": tip_end}
    return out


def summary(m):
    ok = m["qc_len"] > 0
    pc = lambda a, q: float(np.percentile(a[ok], q)) if ok.any() else 0.0  # noqa: E731
    # the distances to the mesh leave a drawn lock's strands out (it has none); with no drawn lock `okm` is `ok`
    okm = ok & ~m.get("drawn", np.zeros(len(ok), dtype=bool))
    pm = lambda a, q: float(np.percentile(a[okm], q)) if okm.any() else 0.0  # noqa: E731
    return {
        "strands": int(ok.sum()),
        "kink_p95_deg": pc(m["qc_maxang"], 95),
        "kink_p50_deg": pc(m["qc_maxang"], 50),
        "zigzag_p95": pc(m["qc_rev"], 95),
        "sharp_mean": float(m["qc_sharp"][ok].mean()) if ok.any() else 0.0,
        "maxseg_p95_cm": pc(m["qc_maxseg"], 95) * 100,
        "dmax_p95_cm": pm(m["qc_dmax"], 95) * 100,
        "dmean_p50_cm": pm(m["qc_dmean"], 50) * 100,
        "dtip_p95_cm": pm(m["qc_dtip"], 95) * 100,
        "other_mean": float(m["qc_other"][okm].mean()) if okm.any() else 0.0,
    }


def per_lock(m, lock_names):
    rows = []
    for lid in sorted(set(m["lock_id"].tolist())):
        sel = (m["lock_id"] == lid) & (m["qc_len"] > 0)
        if not sel.any():
            continue
        drawn = bool(m["drawn"][sel].any()) if "drawn" in m else False
        mesh = (lambda v: None) if drawn else (lambda v: v)     # noqa: E731  a drawn lock: no mesh
        rows.append({
            "lock_id": int(lid), "name": lock_names.get(int(lid), str(lid)), "strands": int(sel.sum()),
            "kink_p95_deg": float(np.percentile(m["qc_maxang"][sel], 95)),
            "zigzag_p95": float(np.percentile(m["qc_rev"][sel], 95)),
            "maxseg_p95_cm": float(np.percentile(m["qc_maxseg"][sel], 95)) * 100,
            "dmax_p95_cm": mesh(float(np.percentile(m["qc_dmax"][sel], 95)) * 100),
            "dtip_p95_cm": mesh(float(np.percentile(m["qc_dtip"][sel], 95)) * 100),
            "other_mean": mesh(float(m["qc_other"][sel].mean())),
            **({"drawn": True} if drawn else {}),
        })
    return rows


def badness(r):
    """One number to rank locks for close-ups: each measure over its limit, summed (a drawn lock: its shape only)."""
    v = lambda k, d=0.0: d if r.get(k) is None else r[k]  # noqa: E731
    return (r["kink_p95_deg"] / LIMITS["kink_p95_deg"]["abs"] + r["zigzag_p95"] / LIMITS["zigzag_p95"]["abs"]
            + v("dmax_p95_cm") / LIMITS["dmax_p95_cm"]["abs"] + v("dtip_p95_cm") / LIMITS["dtip_p95_cm"]["abs"]
            + r["maxseg_p95_cm"] / LIMITS["maxseg_p95_cm"]["abs"] + v("other_mean") / LIMITS["other_mean"]["abs"]
            + 4 * max(0.0, 0.9 - v("coverage", 1.0)) / 0.1
            + 4 * max(0.0, 0.8 - v("width_ratio", 1.0)) / 0.1)


DRAWN_STATIONS = (0.3, 0.5, 0.7, 0.9)
DRAWN_ROOT_SKIN_CM = 0.0025   # a drawn lock's roots on the rest scalp (accept_v02b GAP_CM: the scalp quads are not planar)
DRAWN_WIDTH_SHARE = 0.20      # hair width within 20 % of the set width at four stations (the plan's "Done when")


def _unit_rows(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def spine_frames(P, T, A, u):
    """(centre, tangent, width axis, thickness axis) of a spine polyline at parameters u (by point index, as VEX
    primuv on an open polyline), the width axis made square to the tangent."""
    n = len(P)
    x = np.clip(np.asarray(u, dtype=float), 0, 1) * (n - 1)
    j = np.minimum(np.floor(x).astype(int), n - 2)
    f = (x - j)[:, None]
    c = P[j] * (1 - f) + P[j + 1] * f
    t = _unit_rows(T[j] * (1 - f) + T[j + 1] * f)
    a = A[j] * (1 - f) + A[j + 1] * f
    a = _unit_rows(a - t * np.sum(a * t, axis=1, keepdims=True))
    return c, t, a, np.cross(t, a)


def nearest_u(X, P):
    """Each point's parameter (by point index) at its nearest place on polyline P."""
    a, b = P[:-1], P[1:]
    ab = b - a
    l2 = np.maximum((ab ** 2).sum(1), 1e-18)
    out = np.empty(len(X))
    for i in range(0, len(X), 4000):
        x = X[i:i + 4000]
        t = np.clip(((x[:, None, :] - a[None]) * ab[None]).sum(-1) / l2[None], 0, 1)
        d = np.linalg.norm(x[:, None, :] - (a[None] + t[..., None] * ab[None]), axis=-1)
        k = d.argmin(1)
        out[i:i + 4000] = (k + t[np.arange(len(k)), k]) / (len(P) - 1)
    return out


def tilted_frame(a, m, ang):
    """The width / thickness axes turned by the tilt the network gave (about the tangent, width towards thickness:
    `VEX_STRAND_TILT`'s qrotate), so a tilted drawn lock is measured across its own section (t97 should-fix 8)."""
    c, s = np.cos(ang)[:, None], np.sin(ang)[:, None]
    return a * c + m * s, m * c - a * s


def drawn_report(node, ga, hgeo, pos, starts, counts, lock_of_strand, drawn_ids, dens, locks, unit_cm):
    """What can be measured on a lock drawn on the skin (it has no mesh): its roots against the rest scalp, its
    strand count against what is asked (density x max(its skin, its cross-section), `lock_infos`), its hair width
    and thickness (2nd to 98th percentile of the offsets across, at DRAWN_STATIONS of its spine) against the set
    width / thickness there (`logic.drawn_profile`), and its corners."""
    from tools.fx.grooming import logic
    data = ga.read_data(node)
    spines = ga._spine_rows(node.node("SPINES").geometry())
    scalp = node.node("IN_SCALP").geometry()
    by_id = {r["lock_id"]: r for r in locks}
    out = []
    for lid in sorted(drawn_ids):
        lk = data.lock(lid)
        sel = np.nonzero(lock_of_strand == lid)[0]
        row = {"lock_id": int(lid), "name": by_id.get(lid, {}).get("name", lk.name if lk else str(lid)),
               "strands": int(len(sel)), "mesh_checks": "do not apply: a drawn lock has no mesh"}
        d = dens.get(lid)
        if d:
            row.update({"expected": d["expected"], "density_ratio": round(d["density_ratio"], 4)})
        if lid in by_id:
            row["kink_p95_deg"] = round(by_id[lid]["kink_p95_deg"], 2)
        if len(sel):
            roots = pos[starts[sel]]
            off = []
            for x in roots:
                pr, u, v, _ = scalp.nearestPrim(hou.Vector3(*[float(c) for c in x]))
                off.append((hou.Vector3(*[float(c) for c in x]) - pr.positionAtInterior(u, v)).length() * unit_cm)
            off = np.array(off)
            row["roots_off_skin_max_cm"] = float("%.3g" % off.max())
            row["roots_off_skin_p95_cm"] = float("%.3g" % np.percentile(off, 95))
        sp = spines.get(lid)
        if sp is not None and len(sel) and lk is not None and hasattr(logic, "drawn_profile"):
            X = np.concatenate([pos[starts[k]:starts[k] + counts[k]] for k in sel])
            u = nearest_u(X, sp["P"])
            n_sp = len(sp["P"])
            share = np.interp(u * (n_sp - 1), np.arange(n_sp), arc_share(sp["P"]))
            v = np.concatenate([np.arange(counts[k]) / max(counts[k] - 1, 1) for k in sel])
            fb = None
            if hgeo.findPrimAttrib("fit_blend") is not None:
                fbs = np.array(hgeo.primFloatAttribValues("fit_blend"))
                fb = np.concatenate([np.full(counts[k], fbs[k]) for k in sel])
            ang = tilt_angles(list(lk.tilt or []), share, v, fb)
            if lk.tilt:
                row["tilt_deg"] = [round(float(np.degrees(x)), 2) for x in lk.tilt]
            st = {}
            for station in DRAWN_STATIONS:
                band = np.abs(u - station) <= 0.025
                wset, tset = logic.drawn_profile([station], lk.width_cm, lk.thick_cm, lk.taper)
                if band.sum() < 10:
                    st[str(station)] = None
                    continue
                c, _t, a, m = spine_frames(sp["P"], sp["tangent"], sp["axis"], u[band])
                a, m = tilted_frame(a, m, ang[band])
                dd = X[band] - c
                w, th = np.sum(dd * a, 1), np.sum(dd * m, 1)
                hw = float((np.percentile(w, 98) - np.percentile(w, 2)) * unit_cm)
                ht = float((np.percentile(th, 98) - np.percentile(th, 2)) * unit_cm)
                st[str(station)] = {"hair_width_cm": round(hw, 3), "set_width_cm": round(float(wset[0]), 3),
                                    "width_ratio": round(hw / max(float(wset[0]), 1e-9), 3),
                                    "hair_thick_cm": round(ht, 3), "set_thick_cm": round(float(tset[0]), 3),
                                    "thick_ratio": round(ht / max(float(tset[0]), 1e-9), 3)}
            row["stations"] = st
            ratios = [v["width_ratio"] for v in st.values() if v]
            row["width_off_worst"] = round(max(abs(r - 1) for r in ratios), 4) if len(ratios) == len(st) else 1.0
        out.append(row)
    return out


def ref_txt(c):
    return "" if c["ref"] is None else f"{c['ref']:.3g}"


def main():
    global SUITE, HIP, OUT, REF, FRESH
    SUITE, HIP, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
    REF = sys.argv[sys.argv.index("--ref") + 1] if "--ref" in sys.argv else None
    FRESH = "--fresh" in sys.argv
    global MESH_MODE
    MESH_MODE = sys.argv[sys.argv.index("--mesh") + 1] if "--mesh" in sys.argv else "carried"
    if MESH_MODE not in ("carried", "modelled"):
        raise SystemExit("--mesh carried|modelled")
    sys.path.insert(0, SUITE)
    os.makedirs(OUT, exist_ok=True)
    hou.hda.installFile(SUITE + "/otls/mono_grooming.hdalc")
    hou.hipFile.load(HIP, suppress_save_prompt=True, ignore_load_warnings=True)
    # the scene may name another checkout's library, newer on disk: this suite's is the one checked
    hou.hda.installFile(SUITE + "/otls/mono_grooming.hdalc", force_use_assets=True)
    from apps.houdini import grooming_adapter as ga
    node = ga.find_nodes()[0]
    # the groom itself: output 1 "Groom" (GROOM_REST, every lock, full, rest pose, whatever the view); a
    # node built before it has only HAIR, which needs cook_all for hidden and isolated-out locks
    # read before its contract strip (groom_cache): the same strands, with the tool's own flags (whorl_root,
    # start_extra) that the root and skin checks leave out
    groom_path = node.path() + ("/groom_cache" if node.node("groom_cache") is not None else "/GROOM_REST")
    if node.node("GROOM_REST") is None:
        groom_path = node.path() + "/HAIR"
        if node.parm("cook_all") is not None:
            with hou.undos.disabler():
                node.parm("cook_all").set(1)
    geo = node.parent()
    if FRESH:
        node.parm("groom_data").set("")
        node.parm("regions").set(None)
        ga.write_data(node, ga.model.GroomData(asset=ga.read_data(node).asset or "asset"), "qc fresh")
        ga.detect(node)
        ga.split_regions(node)

    def merge(path, name):
        om = geo.createNode("object_merge", name)
        om.parm("objpath1").set(path)
        return om

    hair = merge(groom_path, "qc_hair")          # the full groom, rest pose, hidden locks too
    # v0.2b: a lock's mesh is MESH_CARRIED, each edited lock's piece carried onto its edited spine (with no edit it
    # is the mesh itself: the same points, so the same numbers); the reference is graded on the mesh as modelled
    carried = MESH_MODE == "carried" and node.node("MESH_CARRIED") is not None
    mesh_inner = node.node("MESH_CARRIED" if carried else "pieces")

    def promoted(path, name):
        m = geo.createNode("attribpromote", name)      # the hair mesh, `piece` on its prims
        m.setInput(0, merge(path, name + "_in"))
        m.parm("inname").set("piece")
        m.parm("inclass").set(2)       # point
        m.parm("outclass").set(1)      # primitive
        m.parm("method").set(1)        # minimum: a prim's points are all one piece
        m.parm("deletein").set(0)       # coverage reads `piece` per point
        return m
    mesh = promoted(mesh_inner.path(), "qc_mesh")
    ref_mesh = promoted(node.path() + "/pieces", "qc_mesh_modelled") if carried else mesh
    spines = merge(node.path() + "/SPINES", "qc_spines")    # lock_id -> piece
    t = time.time()
    hair.cook(force=True)
    cook_s = time.time() - t
    sg = spines.geometry()
    lock_names = {int(p.attribValue("lock_id")): p.attribValue("name") for p in sg.prims()
                  if sg.findPrimAttrib("name")}

    ours = measure(hair, mesh, spines, "ours")
    report = {"hip": HIP, "suite": SUITE, "cook_full_s": round(cook_s, 2), "ours": summary(ours),
              "mesh": "carried (MESH_CARRIED)" if carried else "modelled (pieces)"}
    drawn_ids = {int(p.attribValue("lock_id")) for p in sg.prims()
                 if sg.findPrimAttrib("drawn") is not None and p.attribValue("drawn")}
    edited_ids = {int(p.attribValue("lock_id")) for p in sg.prims()
                  if sg.findPrimAttrib("edited") is not None and p.attribValue("edited")}
    ref = None
    if REF:
        imp = geo.createNode("usdimport", "qc_ref")
        imp.parm("filepath1").set(REF)
        for k, v in (("input_unpack", 1), ("unpack_geomtype", 1)):
            if imp.parm(k):
                imp.parm(k).set(v)
        ref = measure(imp, ref_mesh, None, "ref")
        report["ref"] = summary(ref)
        report["ref"]["coverage"] = coverage(ref_mesh, imp)[0]
        report["ref_file"] = REF

    report["profile"] = profile(hair, mesh, spines)
    cov_all, cov_piece = coverage(mesh, hair)
    report["ours"]["coverage"] = cov_all
    piece_of = {int(p.attribValue("lock_id")): int(p.attribValue("piece")) for p in sg.prims()}
    locks = per_lock(ours, lock_names)
    unit0 = float(node.evalParm("unit_cm")) if node.parm("unit_cm") else 100.0
    strand_w, layered_locks = layer_strand_weights(node, hair.geometry(), unit0)
    wr = width_ratios(hair.geometry(), mesh_inner.geometry(), sg, strand_w)
    report["start_share_under_layers"] = {
        "locks_under_layers": len(layered_locks),
        "no_automatic_strand_left": sorted(lock_names.get(i, str(i)) for i in layered_locks
                                           if i not in width_ratios.start_share)}
    for r in locks:
        if r["lock_id"] in drawn_ids:        # no mesh: width, start share and coverage against it do not apply
            r.update({"drawn": True, "width_ratio": None, "width_ratio_matched": None, "start_share": None,
                      "coverage": None})
        else:
            r["width_ratio"] = wr.get(r["lock_id"], 1.0)
            r["width_ratio_matched"] = width_ratios.matched.get(r["lock_id"], 1.0)
            r["start_share"] = width_ratios.start_share.get(r["lock_id"], 1.0)
            r["coverage"] = cov_piece.get(piece_of.get(r["lock_id"], -1), 0.0)
        if r["lock_id"] in edited_ids:
            r["edited"] = True
        r["badness"] = round(badness(r), 2)
    locks.sort(key=lambda r: -r["badness"])
    mlocks = [r for r in locks if not r.get("drawn")]      # the locks with a mesh (every lock with no drawn one)
    s = dict(report["ours"])
    s["lock_dmax_p95_worst_cm"] = max((r["dmax_p95_cm"] for r in mlocks), default=0.0)
    s["uncovered"] = 1 - report["ours"]["coverage"]
    s["lock_width_ratio_worst"] = min((r["width_ratio"] for r in mlocks), default=1.0)
    report["lock_width_ratio_matched_worst"] = min((r["width_ratio_matched"] for r in mlocks), default=1.0)
    s["lock_start_share_worst"] = min((r["start_share"] for r in mlocks), default=1.0)
    s["lock_uncovered_worst"] = max((1 - r["coverage"] for r in mlocks), default=0.0)
    if ref is not None:
        report["ref"]["uncovered"] = 1 - report["ref"]["coverage"]
    s["lock_kink_p95_worst_deg"] = max((r["kink_p95_deg"] for r in locks), default=0.0)

    # roots / density, width profile, folds (numpy over the full hair; ~1 min on Helen)
    t = time.time()
    hgeo = hair.geometry()
    pos, strand, lock, u, starts, counts = hair_arrays(hgeo)
    lock_of_strand = np.array(hgeo.primIntAttribValues("lock_id"))
    unit_cm = float(node.evalParm("unit_cm")) if node.parm("unit_cm") else 100.0
    whorl = (np.array(hgeo.primIntAttribValues("whorl_root")) > 0) if hgeo.findPrimAttrib("whorl_root")         else np.zeros(len(starts), dtype=bool)
    startr = (np.array(hgeo.primIntAttribValues("start_root")) > 0) if hgeo.findPrimAttrib("start_root")         else np.zeros(len(starts), dtype=bool)
    sx = np.array(hgeo.primIntAttribValues("start_extra")) > 0 if hgeo.findPrimAttrib("start_extra") else np.zeros(len(starts), dtype=bool)
    report["start_roots"] = int((startr & ~whorl).sum())
    report["start_extras"] = int(sx.sum())
    cover, cover_cen = layer_cover_of(node)
    dens = roots_and_density(pos, starts, counts, lock_of_strand, ga.lock_infos(node), unit_cm, whorl | sx,
                             cover, cover_cen)
    # the whorl: ours (roots the tool packed there) and the densest 1 cm disc of ours and the reference
    _c, n_ours, d_ours = densest_spot(pos[starts] * unit_cm)
    report["whorl"] = {"ours_whorl_roots": int(whorl.sum()), "ours_whorl_share": float(whorl.mean()) if len(whorl) else 0.0,
                       "ours_densest_1cm": n_ours, "ours_densest_1cm_share": n_ours / max(len(starts), 1),
                       "ours_densest_per_cm2": d_ours}
    if REF:
        rg = imp.geometry()
        rroots = np.array([pr.vertices()[0].point().position() for pr in rg.prims()]) * unit_cm
        _c, n_ref, d_ref = densest_spot(rroots)
        report["whorl"].update({"ref_densest_1cm": n_ref, "ref_densest_1cm_share": n_ref / max(len(rroots), 1),
                                "ref_densest_per_cm2": d_ref})
    pg = mesh_inner.geometry()
    mesh_pos = np.array(pg.pointFloatAttribValues("P")).reshape(-1, 3)
    mesh_piece = np.array(pg.pointIntAttribValues("piece"))
    tilts = {lk.id: list(lk.tilt) for lk in ga.read_data(node).locks if getattr(lk, "tilt", None)}
    blend = None
    if hgeo.findPrimAttrib("fit_blend") is not None:
        blend = np.repeat(np.array(hgeo.primFloatAttribValues("fit_blend")), counts)
    report["tilted_locks"] = {"names": sorted(lock_names.get(i, str(i)) for i in tilts),
                              "root_fade": "fit_blend" if blend is not None else "none (no fit_blend on the hair)"}
    shape = shape_along(pos, lock, u, mesh_pos, mesh_piece, spine_arrays(sg), unit_cm=unit_cm, tilts=tilts,
                        blend=blend, faces=face_samples(pg))
    log(f"roots, width profile, folds: {time.time() - t:.1f}s")
    for r in locks:
        d, sh = dens.get(r["lock_id"]), shape.get(r["lock_id"])
        if d:
            r.update({"density_ratio": d["density_ratio"], "expected": d["expected"],
                      "spacing_ratio": d["spacing_ratio"], "clumped": d["clumped"],
                      "mask_share": d.get("mask_share", 1.0), "layered": d.get("layered", False),
                      "auto_strands": d.get("auto_strands"), "layer_strands": d.get("layer_strands", 0)})
        if sh:
            mids = [b["ratio"] for b in sh["bins"][3:7] if b]
            tip = sh["bins"][-1]
            r.update({"width_mid": float(np.median(mids)) if mids else 1.0,
                      "width_tip": tip["ratio"] if tip else 1.0, "tip_center_off": tip["center_off"] if tip else 0.0,
                      "fold": sh["fold"], "width_profile": [round(b["ratio"], 2) if b else None for b in sh["bins"]],
                      "width_tip_end": sh.get("tip_end")})
    have = [r for r in locks if "density_ratio" in r]
    # too few AND too many, for every lock. Under density layers (v0.2a) a lock's expected count is what
    # the network grows (`lock_infos`: its automatic count x the share of its roots the layers keep where
    # they end up + the layers' own roots), so a painted lock is held to the same limit both ways
    # A lock no layer covers grows a forced count: held to 0.15 as it is. Under layers the count is a draw
    # (each automatic root stays or goes by its threshold, the layers' roots are a scatter on a few prims), so
    # a painted lock asked N strands is held to the acceptance's own limit max(0.15, 2 / sqrt(N)), its miss
    # written on the 0.15 scale (t64 B7: hair_bang_04, 21 strands where 17 are asked, read 0.294; its limit
    # is 0.485). Over ~178 strands asked the limit is 0.15 for every lock.
    for r in have:
        lim = density_limit(r["expected"]) if r.get("layered") else LIMITS["density_off_worst"]["abs"]
        r["density_limit"] = round(lim, 4)
        r["density_off"] = abs(r["density_ratio"] - 1) * LIMITS["density_off_worst"]["abs"] / lim
    s["density_off_worst"] = max((r["density_off"] for r in have), default=0.0)
    s["density_off_painted_worst"] = max((r["density_off"] for r in have if r.get("layered")), default=0.0)
    report["painted_locks"] = [{"name": r["name"], "strands": r["strands"], "expected": r["expected"],
                                "ratio": round(r["density_ratio"], 3), "limit": r["density_limit"],
                                "auto": r.get("auto_strands"),
                                "layers": r.get("layer_strands")} for r in have if r.get("layered")]
    s["root_clumped"] = float(np.mean([r["clumped"] for r in have])) if have else 0.0
    s["root_spacing_low"] = float(np.median([r["spacing_ratio"] for r in have])) if have else 1.0
    shp = [r for r in locks if "width_mid" in r]
    s["width_mid_off_worst"] = max((abs(r["width_mid"] - 1) for r in shp), default=0.0)
    prof = [r["width_profile"] for r in shp]
    s["width_start_off_worst"] = max((abs(v - 1) for p in prof for v in p[1:3] if v is not None), default=0.0)
    s["width_bulge_worst"] = max((v for p in prof for v in p[1:9] if v is not None), default=1.0)
    s["tip_width_off_worst"] = max((abs(r["width_tip"] - 1) for r in shp), default=0.0)
    s["tip_center_off_worst"] = max((r["tip_center_off"] for r in shp), default=0.0)
    s["tip_end_wide_worst"] = max((r["width_tip_end"] for r in shp if r.get("width_tip_end") is not None), default=1.0)
    report["tip_end_by_lock"] = {r["name"]: round(r["width_tip_end"], 3) for r in shp
                                 if r.get("width_tip_end") is not None}
    total_pts = sum(r["strands"] for r in shp) or 1
    s["fold_share"] = float(sum(r["fold"] * r["strands"] for r in shp) / total_pts)
    s["lock_fold_worst"] = max((r["fold"] for r in shp), default=0.0)
    for r in locks:
        sh = shape.get(r["lock_id"])
        if sh:
            r["turned_profile"] = [round(b["turned"], 3) if b else None for b in sh["bins"]]
            r["turned_worst"] = max((v for v in r["turned_profile"][2:9] if v is not None), default=0.0)
            r["outside_profile"] = [round(b["outside"], 3) if b else None for b in sh["bins"]]
            r["outside_worst"] = max((v for v in r["outside_profile"][2:9] if v is not None), default=0.0)
    s["lock_turned_worst"] = float(max((r.get("turned_worst", 0.0) for r in locks), default=0.0))
    s["lock_outside_worst"] = float(max((r.get("outside_worst", 0.0) for r in locks), default=0.0))
    report["outside_locks"] = [{"name": r["name"], "outside": r["outside_profile"]} for r in
                               sorted(locks, key=lambda r: -r.get("outside_worst", 0.0))[:8] if "outside_profile" in r]
    report["turned_locks"] = [{"name": r["name"], "turned": r["turned_profile"]} for r in
                              sorted(locks, key=lambda r: -r.get("turned_worst", 0.0))[:8] if "turned_profile" in r]
    t = time.time()
    owners, area, ratio, arch, asked, skin_cen = skin_density(
        hair, merge(node.path() + "/SCALP_REGIONS", "qc_regions"), mesh, spines, ga.lock_infos(node), unit_cm,
        far_cm=float(node.evalParm("root_far_cm")) if node.parm("root_far_cm") else ROOT_FAR_CM, cover=cover)
    report["skin_arch_cm2"] = float(area[arch].sum())
    report["skin_arch_thin_cm2"] = float(area[arch & (ratio < 0.5)].sum())
    # skin that asks for no root (painted "= 0") is not thin skin: nothing was to grow there
    owned = np.array([len(o) > 0 for o in owners])
    report["skin_none_asked_cm2"] = float(area[owned & ~arch & ~asked].sum())
    # skin owned by a lock with Latest join under 1 (v0.2b): its late roots start the lock on purpose, so it is left
    # out of the thin-skin numbers like skin under floating mesh, and judged on its own lines (latest_join_skin)
    latest_ids = latest_join_locks(ga.read_data(node))
    s["skin_thin_share"], per, has, thin, latest = skin_thin_numbers(owners, area, ratio, arch, asked, latest_ids)
    for r in locks:
        if r["lock_id"] in per:
            r["skin_thin"] = per[r["lock_id"]]
    s["lock_skin_thin_worst"] = max((r.get("skin_thin", 0.0) for r in locks), default=0.0)
    if latest_ids:
        # the skin the thin-skin numbers would have judged (skin under floating mesh stays reported apart, as before)
        judged = latest & owned & asked & ~arch
        lcen = skin_cen[judged]
        lines_l = latest_skin_lines(area[judged], near_any(lcen, pos[starts] * unit_cm, 0.5),
                                    near_any(lcen, pos * unit_cm, 0.5))
        report["latest_join_skin"] = dict(
            lines_l, locks=sorted(r["name"] for r in locks if r["lock_id"] in latest_ids),
            under_floating_mesh_cm2=float(area[latest & arch].sum()),
            thin_share_were_it_judged=float(area[judged & (ratio < 0.5)].sum() / max(area[judged].sum(), 1e-9)))
        s["latest_skin_uncovered"] = lines_l["uncovered_share"]
    report["skin_ratio_p"] = [round(float(v), 3) for v in np.percentile(ratio[has], [5, 25, 50, 75, 95])] if has.any() else []
    log(f"skin density: {time.time() - t:.1f}s")
    report["along_lock"] = {
        "width_ratio_p50_by_tenth": [round(float(np.median([r["width_profile"][b] for r in shp
                                                             if r["width_profile"][b] is not None])), 2)
                                     for b in range(10)] if shp else [],
    }

    if drawn_ids:
        report["drawn_locks"] = drawn_report(node, ga, hgeo, pos, starts, counts, lock_of_strand, drawn_ids, dens,
                                             locks, unit_cm)
        s["drawn_root_skin_worst_cm"] = max((r.get("roots_off_skin_max_cm", 0.0) for r in report["drawn_locks"]),
                                            default=0.0)
        s["drawn_width_off_worst"] = max((r.get("width_off_worst", 1.0) for r in report["drawn_locks"]), default=0.0)
    report["edited_locks"] = [{k: r.get(k) for k in ("name", "strands", "dmax_p95_cm", "dtip_p95_cm", "other_mean",
                                                       "coverage", "width_ratio", "start_share", "width_mid",
                                                       "width_tip", "tip_center_off", "turned_worst", "outside_worst",
                                                       "kink_p95_deg", "drawn")}
                              for r in sorted(locks, key=lambda r: r["name"]) if r.get("edited")]

    checks = []
    limits = dict(LIMITS)
    if drawn_ids:                # only on a groom with drawn locks: a groom without one has the checks it always had
        limits["drawn_root_skin_worst_cm"] = {
            "abs": DRAWN_ROOT_SKIN_CM, "ref_x": None,
            "why": "a drawn lock's roots off the rest scalp (it has no mesh: its mesh checks do not apply)"}
        limits["drawn_width_off_worst"] = {
            "abs": DRAWN_WIDTH_SHARE, "ref_x": None,
            "why": "a drawn lock's hair width against its set width at 0.3 / 0.5 / 0.7 / 0.9 of it, |ratio - 1|, worst"}
    if "latest_skin_uncovered" in s:   # only with a lock whose Latest join is under 1: otherwise the checks as before
        limits["latest_skin_uncovered"] = {
            "max": LATEST_SKIN_UNCOVERED_MAX, "ref_x": None,
            "why": "skin owned by a lock with Latest join under 1 (left out of skin_thin_*: its late roots start the "
                   "lock on purpose) with no hair point of any lock within 5 mm of its prim's centre: bare at the skin's "
                   "surface (not what a camera sees: hair hanging over it further than that does not count)"}
    for key, lim in limits.items():
        why = lim["why"] + (f". Stricter than v006: {lim['stricter']}" if lim.get("stricter") else "")
        v006 = lim.get("v006")                   # the approved groom, measured on Helen (t52) where it can be
        if lim.get("max") is not None:           # a plain ceiling with no reference
            val = s.get(key, 0.0)
            checks.append({"check": key, "value": round(val, 4), "limit": lim["max"], "ref": v006,
                           "pass": bool(val <= lim["max"]), "why": why})
            continue
        if lim.get("min") is not None:           # a floor, not a ceiling
            val = s.get(key, 1.0)
            checks.append({"check": key, "value": round(val, 4), "limit": lim["min"], "ref": v006,
                           "pass": bool(val >= lim["min"]), "why": why + " (at least)"})
            continue
        limit = lim["abs"]
        if ref is not None and lim["ref_x"] and key in report["ref"]:
            limit = max(limit, report["ref"][key] * lim["ref_x"]) if key != "other_mean" else limit
            limit = min(limit, max(report["ref"][key] * lim["ref_x"], lim["abs"]))
        val = s.get(key, 0.0)
        checks.append({"check": key, "value": round(val, 4), "limit": round(limit, 4),
                       "ref": round(report["ref"][key], 4) if ref is not None and key in report["ref"] else v006,
                       "pass": bool(val <= limit), "why": why})
    report["checks"] = checks
    report["passed"] = all(c["pass"] for c in checks)
    report["worst_locks"] = locks[:8]
    report["locks"] = locks

    with open(os.path.join(OUT, "qc_report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    lines = [f"# Hair QC: {'PASS' if report['passed'] else 'FAIL'}", "",
             f"Scene `{HIP}`, {s['strands']} strands, full cook {cook_s:.2f}s, measured against the {report['mesh']} mesh"
             + (f", reference `{os.path.basename(REF)}` ({report['ref']['strands']} strands)" if REF else ""),
             "", "| check | ours | reference | limit | | what it catches |", "|---|---|---|---|---|---|"]
    for c in checks:
        lines.append(f"| {c['check']} | {c['value']:.3g} | {ref_txt(c)} "
                     f"| {c['limit']:.3g} | {'ok' if c['pass'] else '**FAIL**'} | {c['why']} |")
    if "lock_width_ratio_matched_worst" in report:
        lines += ["", f"For information only (not a check): lock_width_ratio_worst with the hair's mass along the lock "
                      f"matched to the mesh's: {report['lock_width_ratio_matched_worst']:.3g}"]
    w = report.get("whorl", {})
    if w:
        lines += ["", "## Whorl (roots packed on purpose; not in the root checks above)", "",
                  f"Ours: {w['ours_whorl_roots']} whorl roots ({w['ours_whorl_share']:.1%} of all); densest 1 cm disc "
                  f"{w['ours_densest_1cm']} roots ({w['ours_densest_1cm_share']:.1%}), {w['ours_densest_per_cm2']:.0f} / cm2."
                  + (f" Reference: densest 1 cm disc {w['ref_densest_1cm']} roots ({w['ref_densest_1cm_share']:.1%}), "
                     f"{w['ref_densest_per_cm2']:.0f} / cm2." if "ref_densest_1cm" in w else "")]
    if report.get("turned_locks"):
        lines += ["", "## Hair turned off its lock (share of hair length over 30 deg, by tenth, root -> tip)", ""]
        lines += [f"- {t['name']}: " + " ".join("-" if v is None else f"{v:.2f}" for v in t["turned"]) for t in report["turned_locks"]]
    if report.get("outside_locks"):
        lines += ["", "## Hair outside its lock (share beyond the mesh's cross-section by 2 mm, by tenth, root -> tip)", ""]
        lines += [f"- {t['name']}: " + " ".join("-" if v is None else f"{v:.2f}" for v in t["outside"]) for t in report["outside_locks"]]
    if report.get("latest_join_skin"):
        lj = report["latest_join_skin"]
        lines += ["", "## Skin under Latest join (left out of skin_thin_*: late roots start the lock on purpose)", "",
                  f"{lj['area_cm2']:.1f} cm2 owned by {', '.join(lj['locks'])}: no root within 5 mm {lj['bare_share']:.0%} "
                  f"(reported), no hair passing within 5 mm {lj['uncovered_share']:.1%} (graded, latest_skin_uncovered); "
                  f"judged as thin skin it would read {lj['thin_share_were_it_judged']:.0%}"]
    if report.get("skin_ratio_p"):
        lines += ["", "Skin: roots within 5 mm over what the regions ask (p5 p25 p50 p75 p95): "
                  + " ".join(f"{v:.2f}" for v in report["skin_ratio_p"])
                  + f"; thin under floating mesh (left out, roots moved to the lock start on purpose): {report['skin_arch_cm2']:.0f} cm2, "
                  + f"{report['skin_arch_thin_cm2']:.0f} cm2 of it thin; thinnest regions: " + ", ".join(f"{r['name']} {r['skin_thin']:.0%}" for r in
                                                       sorted(locks, key=lambda r: -r.get("skin_thin", 0))[:6] if "skin_thin" in r)]
    na = lambda v, f: "n/a" if v is None else format(v, f)  # noqa: E731  a drawn lock's mesh numbers
    lines += ["", "## Worst locks", "", "| lock | strands | kink p95 | zigzag p95 | seg p95 cm | far p95 cm "
              "| tip p95 cm | on other lock | covered | width / mesh |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in locks[:8]:
        lines.append(f"| {r['name']}{' (drawn)' if r.get('drawn') else ''} | {r['strands']} | {r['kink_p95_deg']:.1f} "
                     f"| {r['zigzag_p95']:.3f} | {r['maxseg_p95_cm']:.2f} | {na(r['dmax_p95_cm'], '.2f')} "
                     f"| {na(r['dtip_p95_cm'], '.2f')} | {na(r['other_mean'], '.1%')} | {na(r['coverage'], '.0%')} "
                     f"| {na(r['width_ratio'], '.2f')} |")
    if report["edited_locks"]:
        lines += ["", f"## Edited locks (shape edited, v0.2b), measured against the {report['mesh']} mesh", "",
                  "| lock | far p95 cm | tip p95 cm | on other lock | covered | width / mesh | start share | outside |",
                  "|---|---|---|---|---|---|---|---|"]
        for r in report["edited_locks"]:
            lines.append(f"| {r['name']}{' (drawn)' if r.get('drawn') else ''} | {na(r['dmax_p95_cm'], '.2f')} "
                         f"| {na(r['dtip_p95_cm'], '.2f')} | {na(r['other_mean'], '.1%')} | {na(r['coverage'], '.0%')} "
                         f"| {na(r['width_ratio'], '.2f')} | {na(r['start_share'], '.2f')} "
                         f"| {na(r.get('outside_worst'), '.2f')} |")
    if report.get("drawn_locks"):
        lines += ["", "## Drawn locks (no mesh: the mesh checks do not apply to them)", "",
                  "| lock | strands / expected | roots off the skin max cm | kink p95 | hair width / set width at "
                  + " / ".join(str(x) for x in DRAWN_STATIONS) + " | thickness / set |", "|---|---|---|---|---|---|"]
        for r in report["drawn_locks"]:
            st = r.get("stations", {})
            lines.append(f"| {r['name']} | {r['strands']} / {r.get('expected', '?')} ({na(r.get('density_ratio'), '.2f')}) "
                         f"| {na(r.get('roots_off_skin_max_cm'), '.3g')} | {na(r.get('kink_p95_deg'), '.1f')} "
                         f"| {' '.join(na((st.get(str(x)) or {}).get('width_ratio'), '.2f') for x in DRAWN_STATIONS)} "
                         f"| {' '.join(na((st.get(str(x)) or {}).get('thick_ratio'), '.2f') for x in DRAWN_STATIONS)} |")
    lines += ["", "## Roots and shape per lock (sorted by the biggest miss)", "",
              "| lock | strands / expected | root spacing | roots bunched | width mid | width tip | tip end | tip off centre"
              " | folded | width along the lock (root -> tip) |", "|---|---|---|---|---|---|---|---|---|---|"]
    miss = lambda r: max(abs(r.get("density_ratio", 1) - 1) / 0.15, abs(r.get("width_tip", 1) - 1) / 0.6,  # noqa: E731
                         abs(r.get("width_mid", 1) - 1) / 0.45, r.get("tip_center_off", 0) / 0.5, r.get("fold", 0) / 0.05,
                         r.get("clumped", 0) / 0.05)
    for r in sorted(locks, key=lambda r: -miss(r))[:12]:
        if "density_ratio" not in r or "width_mid" not in r:
            continue
        lines.append(f"| {r['name']} | {r['strands']} / {r['expected']} ({r['density_ratio']:.2f}) | {r['spacing_ratio']:.2f} "
                     f"| {r['clumped']:.1%} | {r['width_mid']:.2f} | {r['width_tip']:.2f} "
                     f"| {'-' if r.get('width_tip_end') is None else format(r['width_tip_end'], '.2f')} "
                     f"| {r['tip_center_off']:.2f} "
                     f"| {r['fold']:.2%} | {' '.join('-' if v is None else f'{v:.2f}' for v in r['width_profile'])} |")
    if report.get("along_lock", {}).get("width_ratio_p50_by_tenth"):
        lines += ["", "Hair width / mesh width by tenth of the lock, median over locks: "
                  + " ".join(f"{v:.2f}" for v in report["along_lock"]["width_ratio_p50_by_tenth"])]
    lines += ["", "## Along the strand (root -> tip)", "", "| u | dist p50 cm | dist p95 cm | over 2 cm "
              "| angle p95 | bent > 60 |", "|---|---|---|---|---|---|"]
    for r in report["profile"]:
        lines.append(f"| {r['u']} | {r['dist_p50_cm']:.2f} | {r['dist_p95_cm']:.2f} | {r['far_over_2cm']:.1%} "
                     f"| {r['angle_p95_deg']:.0f} | {r['bent_over_60']:.1%} |")
    with open(os.path.join(OUT, "qc_report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    log("\n".join(lines))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)   # hython's normal exit can hang with Qt modules loaded
