"""MONO Grooming hair quality check: per-strand shape and fit numbers, per lock and overall, against the
approved reference groom. Headless, never saves the scene.

    hython qc_metrics.py <suite> <hip> <out_dir> [--ref <groom.usd>] [--fresh] [--mesh carried|modelled]
                         [--effects | --no-effects]

<suite>  the MonoFXSuite checkout whose otls/ and code to use
<hip>    a scene with one MONO Grooming node (its input 0 scalp, 1 hair mesh)
--ref    an approved groom USD (curves) to compare with; without it only the absolute limits apply
--fresh  empty the groom data, Detect and Split regions before measuring (after a root/region change)
--mesh   what a lock is measured against: `carried` (default) the node's MESH_CARRIED, each EDITED lock's mesh piece
         carried onto its edited spine (v0.2b), the mesh as it is for every other lock; `modelled` the hair mesh as
         modelled (`pieces`), for comparison only: an edited lock is bent away from it on purpose
--effects / --no-effects  the v0.3 effect checks (`effect_report`) always / never; by default they run when the stack
         does more than the migrated v0.2b stack (`stack_reasons`): then every v0.2b check runs on the BASE groom (added
         effects off, limits unchanged) and each effect is measured against its own parameters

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
import math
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
EFFECTS = None          # None: when the stack asks (stack_reasons); True / False: --effects / --no-effects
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
        own = hasprimattrib(2, "mesh_piece") && prim(2, "measured", sp) ? prim(2, "mesh_piece", sp) : prim(2, "piece", sp);   // v0.4 W1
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
    own = hasprimattrib(2, "mesh_piece") && prim(2, "measured", sp) ? prim(2, "mesh_piece", sp) : prim(2, "piece", sp);   // v0.4 W1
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
    # v0.3 W2B: hair inside and filling its mesh (`mesh_fill`, phase A's rings). Measured on Helen (t119, the scene as
    # saved, 61 locks), the lead 99915bc / W2B: inside worst 0.514 / 0.540 (hair_base_15: its first ring, u 0.05, holds
    # 0 % - the strands rise from the footprint to a cap floating over the skin), p5 0.57 / 0.61; fill_w 0.90-1.20 /
    # 0.93-1.20; fill_d 0.64-1.29 / 0.62-1.28 (low: thin caps, hair_bang_08 / hair_base_19; high: back ribbons)
    "lock_inside_worst": {"abs": None, "min": 0.45, "ref_x": None, "v006": None,
                          "why": "share of a lock's hair inside its mesh's cross-section (convex hull + 0.02 cm), mean over "
                                 "its rings, worst lock: hair beside its mesh. 0.45 sits 0.06 under Helen's worst (the root "
                                 "rings of floating caps hold no hair by design); a lock half outside its mesh fails"},
    "lock_fill_w_low": {"abs": None, "min": 0.80, "ref_x": None, "v006": None,
                        "why": "hair p5-p95 across the width over an even fill of the mesh section, body (0.15-0.9), "
                               "lowest lock: hair bunched narrower than its mesh (Helen 0.90; lock_width_ratio_worst 0.7 "
                               "is the same idea on the hair's mass)"},
    "lock_fill_w_high": {"abs": None, "max": 1.35, "ref_x": None, "v006": None,
                         "why": "the same, highest lock: hair spread wider than its mesh (Helen 1.20; phase A's Clump 0 "
                                "1.18: clumping is not what keeps it in)"},
    "lock_fill_d_low": {"abs": None, "min": 0.50, "ref_x": None, "v006": None,
                        "why": "the same in depth, lowest lock: a flat sheet of hair in a thick mesh (Helen 0.62: thin "
                               "caps whose mesh is thicker than Lock thickness min lets the hair be)"},
    # t202 (2026-12-13, the user's report: hair_base_17's strands sit inside the made mesh's outline on both sides): the
    # hair's outer edge against its mesh's, which fill_w (p5-p95 over an even fill) does not see. Helen before the fix:
    # hair_base_17 0.82 (fill_w 1.15)
    "lock_edge_reach_low": {"abs": None, "min": 0.90, "ref_x": None, "v006": None,
                            "why": "hair p1-p99 across the width over the same of an even fill of its mesh section, body "
                                   "(0.15-0.9), lowest lock: the outer strands stop short of the mesh's edges, the "
                                   "lock reads narrower than its card (fill_w reads the spread, not the edge)"},
    "lock_fill_d_high": {"abs": None, "max": 1.50, "ref_x": None, "v006": None,
                         "why": "the same in depth, highest lock: hair thicker than its mesh (Helen 1.29, back ribbons "
                                "whose mesh is thinner than depth_min x width)"},
    # the skin between locks (whorl roots and start extras, packed on purpose, left out)
    "skin_thin_share": {"abs": 0.05, "ref_x": None, "v006": 0.75,
                        "stricter": "the user: keep the skin at the set density where a lock lies within reach "
                                    "(2026-11-13); v006's roots bunch (spacing 0.51), so its skin reads thin between them",
                        "why": "scalp with under half the roots its regions ask for within 5 mm (skin left thin); skin "
                               "under floating mesh (its lock's mesh higher than the node's root_far_cm) left out"},
    "lock_skin_thin_worst": {"abs": 0.20, "ref_x": None, "stricter": "as skin_thin_share",
                             "why": "the thinnest lock region's thin share"},
}



def _mesh_piece(pr) -> int:
    """v0.4 W1: the modelled piece of a spine: a measured lock's spine has piece -1 and keeps it as `mesh_piece`."""
    g = pr.geometry()
    if g.findPrimAttrib("mesh_piece") is not None and g.findPrimAttrib("measured") is not None             and pr.attribValue("measured"):
        return int(pr.attribValue("mesh_piece"))
    return int(pr.attribValue("piece"))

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
        out[int(p.attribValue("lock_id"))] = (P, cu, t, _mesh_piece(p))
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
        area = grow_area(info)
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
    int mpc = hasprimattrib(2, "mesh_piece") && prim(2, "measured", sp) ? prim(2, "mesh_piece", sp) : prim(2, "piece", sp);
    float d = xyzdist(1, "@piece=" + itoa(mpc), c, hp, uv) * uc;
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


def grow_area(info) -> float:
    """The skin a lock's count is for, cm2: what `lock_infos` counted it on (a lock held to its root oval: the oval's
    skin), so count / area is its set density; the prims it owns for a suite that does not say."""
    return max(getattr(info, "grow_cm2", 0.0) or info.region_area_cm2, 1e-6)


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
    dens = {i.id: (getattr(i, "auto_strands", 0) or i.strands) / grow_area(i) for i in infos}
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
                wset, tset = logic.drawn_profile([station], lk.width_cm, lk.depth_cm, lk.taper,
                                                  lk.width_ramp, lk.depth_ramp)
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


# ---------------------------------------------------------------------------------------------------------------------
# v0.3 W2B: hair inside its mesh and hair filling its mesh (phase A's ring measure, t116 `measure.py`, ported as it was:
# plan `docs/plans/grooming_v0_3.md` "W2 phase A" for the method, "W2 phase B part 1" for the limits and their causes).
# At every other spine point of a mesh lock (rings 2, 4 ... of its 48), the plane across the spine's tangent; frame:
# lock_axis across the width, tangent x axis the depth. Every strand crossing the plane within 1.5 ring widths of the
# spine gives one point (the crossing nearest the spine, on its segment); the mesh gives its face samples within
# 0.08 cm of the plane whose nearest spine point is within 3 of the ring's. Per ring:
#   inside   share of the hair inside the mesh section's convex hull grown by 0.02 cm
#   fill_w   hair p5-p95 across the width over the same of an even fill of that hull (1 = spreads like an even fill)
#   fill_d   the same in depth
# Per lock: inside = mean over its rings; fill_w / fill_d = mean over the body rings (0.15 <= u <= 0.9).
# ---------------------------------------------------------------------------------------------------------------------

FILL_RING_STEP = 2            # every other spine point, from the second (phase A: rings 2..46 of 48)
FILL_PLANE_CM = 0.08          # mesh samples this near the ring's plane
FILL_GROW_CM = 0.02           # the hull grown by this before a hair point counts as outside
FILL_RING_REACH = 1.5         # strand crossings within this many ring widths of the spine
FILL_MESH_MIN = 40            # fewer mesh samples on a ring: the ring is not judged
FILL_HAIR_MIN = 16            # fewer strands crossing a ring: the ring is not judged
FILL_EVEN_N = 6000            # points of the even fill a ring
FILL_BODY = (0.15, 0.9)       # the body rings (root and tip zones apart, as phase A)
EDGE_REACH_PCT = (1, 99)      # the hair's edge across the width: these percentiles of its ring crossings, over the same of
                              # an even fill of the section (a lens is thin at its ends: an even fill reaches ~0.85 of it)
FILL_FACE_SAMPLES = 60000     # face samples a piece (phase A's density: 4000 left rings under FILL_MESH_MIN)


def hull2d(pts):
    """Convex hull (monotone chain) of 2D points (n, 2), counter-clockwise, as an (k, 2) array."""
    p = sorted(map(tuple, np.asarray(pts, dtype=float)))
    if len(p) < 3:
        return np.array(p, dtype=float).reshape(-1, 2)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for q in p:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
            lower.pop()
        lower.append(q)
    for q in reversed(p):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
            upper.pop()
        upper.append(q)
    return np.array(lower[:-1] + upper[:-1], dtype=float)


def in_hull(H, x, y, grow=0.0):
    """Points (x, y) inside the convex polygon H (ccw), grown by `grow` (the same units)."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    ok = np.ones(len(x), bool)
    for k in range(len(H)):
        a, b = H[k], H[(k + 1) % len(H)]
        e = b - a
        nrm = np.array([e[1], -e[0]]) / max(float(np.hypot(*e)), 1e-12)     # outward for ccw
        ok &= (x - a[0]) * nrm[0] + (y - a[1]) * nrm[1] <= grow
    return ok


def even_fill(H, n=FILL_EVEN_N, seed=116):
    """n points uniform inside the convex polygon H (rejection from its box)."""
    rng = np.random.default_rng(seed)
    lo, hi = H.min(0), H.max(0)
    got, have = [], 0
    while have < n:
        q = rng.uniform(lo, hi, (4 * n, 2))
        q = q[in_hull(H, q[:, 0], q[:, 1])]
        got.append(q)
        have += len(q)
    q = np.concatenate(got)[:n]
    return q[:, 0], q[:, 1]


def ring_fill(hx, hy, mx, my, grow):
    """One ring: hair points (hx, hy) against the mesh section's samples (mx, my), all in the ring's frame and one
    unit. Returns inside, fill_w, fill_d (see the block's head), or None when the mesh gives no section."""
    H = hull2d(np.stack([mx, my], 1))
    if len(H) < 3:
        return None
    ex, ey = even_fill(H)
    pc = np.percentile
    ew, ed = pc(ex, 95) - pc(ex, 5), pc(ey, 95) - pc(ey, 5)
    return {"inside": float(np.mean(in_hull(H, hx, hy, grow))),
            "fill_w": float((pc(hx, 95) - pc(hx, 5)) / max(ew, 1e-9)),
            "fill_d": float((pc(hy, 95) - pc(hy, 5)) / max(ed, 1e-9)),
            "reach_w": float((pc(hx, EDGE_REACH_PCT[1]) - pc(hx, EDGE_REACH_PCT[0]))
                             / max(float(pc(ex, EDGE_REACH_PCT[1]) - pc(ex, EDGE_REACH_PCT[0])), 1e-9))}


def plane_crossings(hp, starts_l, counts_l, c, t_, reach):
    """One point a strand where it crosses the plane (c, t_), the crossing nearest c within `reach`; hp holds the
    lock's strands one after another (starts_l / counts_l into it)."""
    d = (hp - c) @ t_
    a, b = d[:-1], d[1:]
    same = np.ones(len(hp) - 1, bool)
    ends = starts_l + counts_l - 1
    same[ends[:-1]] = False          # no segment from a strand's last point to the next strand's root
    cand = np.nonzero(same & (a * b <= 0) & (a != b))[0]
    f = a[cand] / (a[cand] - b[cand])
    X = hp[cand] + (hp[cand + 1] - hp[cand]) * f[:, None]
    r = np.linalg.norm(X - c, axis=1)
    keep = r <= reach
    cand, X, r = cand[keep], X[keep], r[keep]
    sid = np.searchsorted(starts_l, cand, side="right") - 1
    order = np.lexsort((r, sid))
    sid, X = sid[order], X[order]
    first = np.concatenate([[True], sid[1:] != sid[:-1]]) if len(sid) else np.zeros(0, bool)
    return X[first]


def lock_fill(hp, starts_l, counts_l, P, A, W, TH, mesh, unit_cm):
    """Rings of one lock: hp its strands' points (one after another), P / A / W / TH its spine's points, lock_axis,
    lock_width, lock_thick, mesh its face samples (scene units). Returns {inside, fill_w, fill_d, rings, worst_inside}
    or None when no ring could be judged."""
    if len(mesh) < FILL_MESH_MIN or len(P) < 4:
        return None
    T = np.gradient(P, axis=0)
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    cu = np.concatenate([[0.0], np.cumsum(seg)]) / max(float(seg.sum()), 1e-12)
    mid = nearest(mesh, P)
    rows = []
    for i in range(FILL_RING_STEP, len(P) - 1, FILL_RING_STEP):
        c, t_ = P[i], T[i]
        a = A[i] - (A[i] @ t_) * t_
        a /= max(float(np.linalg.norm(a)), 1e-12)
        m = np.cross(t_, a)
        wref = max(float(W[i]), float(TH[i]), 1e-6)
        X = plane_crossings(hp, starts_l, counts_l, c, t_, FILL_RING_REACH * wref)
        if len(X) < FILL_HAIR_MIN:
            continue
        near = (np.abs((mesh - c) @ t_) <= FILL_PLANE_CM / unit_cm) & (np.abs(mid - i) <= 3)
        mm = mesh[near]
        if len(mm) < FILL_MESH_MIN:
            continue
        r = ring_fill((X - c) @ a, (X - c) @ m, (mm - c) @ a, (mm - c) @ m, FILL_GROW_CM / unit_cm)
        if r is not None:
            rows.append(dict(r, u=float(cu[i])))
    if not rows:
        return None
    body = [r for r in rows if FILL_BODY[0] <= r["u"] <= FILL_BODY[1]] or rows
    worst = min(rows, key=lambda r: r["inside"])
    return {"inside": float(np.mean([r["inside"] for r in rows])),
            "fill_w": float(np.mean([r["fill_w"] for r in body])),
            "fill_d": float(np.mean([r["fill_d"] for r in body])),
            "reach_w": float(np.mean([r["reach_w"] for r in body])),
            "rings": len(rows), "worst_inside": [round(worst["inside"], 3), round(worst["u"], 3)]}


def mesh_fill(pos, starts, counts, lock_of_strand, sg, faces, unit_cm, skip=frozenset()):
    """lock id -> lock_fill(...) for every lock of SPINES `sg` with a mesh piece (drawn locks and `skip` left out).
    `faces` = face_samples(mesh, per_piece=FILL_FACE_SAMPLES)."""
    fpos, fpiece = faces
    out = {}
    for pr in sg.prims():
        lid = int(pr.attribValue("lock_id"))
        piece = _mesh_piece(pr)
        if lid in skip or piece < 0:
            continue
        sel = np.nonzero(lock_of_strand == lid)[0]
        if not len(sel):
            continue
        pts = pr.points()
        P = np.array([q.position() for q in pts])
        A = np.array([q.attribValue("lock_axis") for q in pts])
        W = np.array([q.attribValue("lock_width") for q in pts])
        TH = np.array([q.attribValue("lock_thick") for q in pts])
        idx = np.concatenate([np.arange(starts[s], starts[s] + counts[s]) for s in sel])
        cl = counts[sel]
        sl = np.concatenate([[0], np.cumsum(cl)[:-1]])
        r = lock_fill(pos[idx], sl, cl, P, A, W, TH, fpos[fpiece == piece], unit_cm)
        if r is not None:
            out[lid] = r
    return out


# ---------------------------------------------------------------------------------------------------------------------
# v0.3 effects stack (plan `docs/plans/grooming_v0_3.md` section 9 and its B4 block). Each effect is measured against its
# own parameters, on the strands it reaches, by cooking the groom with the stack up to the effect and up to the one under
# it and pairing the strands by (lock_id, id). The v0.2b checks above run on the BASE groom (added effects off) with their
# limits unchanged. Limits are S2's / S4's measures on Helen; none is looser than the plan's proposal.
# ---------------------------------------------------------------------------------------------------------------------

DOWN = np.array([0.0, -1.0, 0.0])      # Houdini is Y-up: Bend's "down"
MOVED_CM = 0.01                        # a point moved further than this moved (the leak metric's tolerance)
KINK_CROSS_PER_F = 0.72                # zero crossings per cm of a kink's offset (frame's N axis) over its frequency, once
                                       # a noise period has 4+ points (S2: 0.71 / 0.72 / 0.72 at 4 / 6 / 8 points)
KINK_CROSS_PER_F_Y = 0.85              # the same for Kink's second noise (its slice z 5.11, S2's and B2's): solved from
                                       # S2's control read on both axes, 0.814 at fx 0.6 / fy 0.9 (B4 block)
FRIZZ_JUDGED_U = 0.2                   # frizz grows from 0 at the root: its amplitude is read past this share of the strand
FRIZZ_GAIN = 0.216                     # today's frizz: per-strand p95 offset / (2 amp value u), median (B4,
                                       # Helen frizz 1, amp 0.004, freq 4; held on 3 other settings within 0.05)
FRIZZ_CROSS = 0.794                    # its zero crossings per noise cycle, pooled (same run; others within 0.04)
CLUMP_RMS_OVER_SIZE = 0.27             # hairclump's size is a spacing (~a diameter): roots sit at rms radius 0.27 x size
SECTION_STATIONS = (0.3, 0.5, 0.7, 0.9)
FX_ROOT_FADE_CM = 1.5                  # Curl and Kink fade in over this from the root, smooth(0, 1.5 cm, s) (B2's
                                       # effects_net.ROOT_FADE_CM, S2's), on top of the influence ramp
SECTION_STATION_BAND = 0.03            # one point a strand, the one nearest the station within this share of the lock
SECTION_PER_CELL = 4.0                 # bare-cell grid: 4 strands a cell on average (S4)
SECTION_RING_FIT_MAX = 0.02            # the made mesh's ring off the asked shape (rms of its radius off, as a share): it
                                       # is not that shape. B4's proposal; a change waits on the lead (trace in the B4 block)
EFFECT_MIN_STRANDS = 10                # fewer judged strands: the effect is "not judged", and the report says why

# every limit: "max" a ceiling, "min" a floor; `src` where it was measured
EFFECT_LIMITS = {
    "curl_radius_relerr_p95": {"max": 0.15, "src": "S2: control 0.010, 2x radius 0.966",
                               "why": "curl radius fitted per strand (helix on curled minus base, vertices and segment "
                                      "midpoints, past 2x the root fade) against radius x w, |relative error| p95"},
    "curl_turns_relerr_p95": {"max": 0.15, "src": "S2: control 0.003, 1.2x turns 0.202",
                              "why": "turns per cm swept by the curl's offset against turns x its ramp, |relative error| p95"},
    "kink_amp_off": {"max": 0.10, "src": "S2: control 0.998 (0.002 off), 1.25x reads 1.247",
                     "why": "median over strands of the per-strand p95 offset across the strand / (amplitude x w), |m - 1|"},
    "kink_cross_off": {"max": 0.20, "src": "S2: 0.71-0.72 x f with 4+ points a period; 2x frequency moved 0.52 -> 0.87",
                       "why": "zero crossings per cm of the offset on the frame's N axis over 0.72 x the frequency used, "
                              "median, |m - 1|; judged only where a noise period has 4+ points"},
    "frizz_amp_off": {"max": 0.10, "src": "B4 on today's frizz (length_frizz): the gain FRIZZ_GAIN, see the plan",
                      "why": "median over strands of the per-strand p95 offset / (2 x amplitude x value x u^tip_bias), "
                             "over FRIZZ_GAIN, |m - 1| (frizz is today's noise, not scaled to its p95)"},
    "frizz_cross_off": {"max": 0.20, "src": "B4 on today's frizz: FRIZZ_CROSS, see the plan",
                        "why": "zero crossings over the strand of the offset on the frame's N axis per noise cycle (the "
                               "frequency is cycles over the strand), over FRIZZ_CROSS, median, |m - 1|; judged only "
                               "where a cycle has 4+ points"},
    "length_relerr_p95": {"max": 0.02, "src": "plan section 9 (today's cut-or-extend is exact)",
                          "why": "strand length after / before against the set factor (or set length), |relative error| p95"},
    "clump_radius_off": {"max": 0.25, "src": "S2: 0.28 / 0.27 / 0.26 on three levels",
                         "why": "per level: median root rms radius of a clump / its set size, over 0.27, |m - 1|, worst level"},
    "clump_nested": {"min": 0.99, "src": "S2: 0.997-0.998",
                     "why": "share of a level's clumps lying inside one clump of the level above, worst level"},
    "clump_cross_lock": {"max": 0.0, "src": "Q6: clumps never cross locks (S2 control 0)",
                         "why": "share of level-1 clumps holding strands of more than one lock"},
    "bend_err_p95_deg": {"max": 5.0, "src": "S2: control 0.001, 70 for 60 reads 10",
                         "why": "the tip's turn against angle x w (down: its angle to down falls by min(angle, that "
                                "angle); an axis: measured in the plane across it), |error| p95"},
    "section_outside_p95": {"max": 0.05, "src": "S4: 0.000 past the root fan",
                            "why": "hair at 0.3 / 0.5 / 0.7 / 0.9 of the lock outside the key's shape, as a share of the "
                                   "shape's radius on its ray, p95, worst station (root fan left out, stack up to Section)"},
    "section_bare_over_even": {"max": 0.05, "src": "S4: worst +0.047 (hair_base_07, keys)",
                               "why": "share of the shape's cells (4 strands a cell) with no hair, minus an even scatter's "
                                      "of the same count, worst station"},
    "section_ring_off": {"max": SECTION_RING_FIT_MAX, "src": "B4's proposal (not measured); B2's rings: see the plan",
                         "why": "the made mesh's ring at the station against the key's shape (rms off / half size)"},
    "effect_leak_share": {"max": 0.0, "src": "plan section 9: a leak is a fault",
                          "why": "share of the points with w = 0 (out of scope, ramp 0) that moved over 0.01 cm"},
}


def strand_list(P, counts):
    """Points (n, 3) of strands stored one after another -> a list of (k, 3) arrays."""
    o = np.concatenate([[0], np.cumsum(counts)])
    return [P[o[i]:o[i + 1]] for i in range(len(counts))]


def arc(B):
    """Arc length at each point of a polyline (same unit as B)."""
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(B, axis=0), axis=1))])


def point_tangents(B):
    """Central-difference tangents (the end points one-sided), unit."""
    n = len(B)
    i0, i1 = np.maximum(np.arange(n) - 1, 0), np.minimum(np.arange(n) + 1, n - 1)
    return _unit_rows(B[i1] - B[i0])


def across(d, T):
    """The part of each offset `d` across the tangent `T`."""
    return d - T * np.sum(d * T, axis=1, keepdims=True)


def transport_frame(T):
    """Normal N along a strand by projection transport from a fixed reference (S2's frame, rotation minimising)."""
    a0 = np.array([0.0, 1.0, 0.0]) if abs(T[0, 1]) <= 0.9 else np.array([1.0, 0.0, 0.0])
    N = np.zeros_like(T)
    m = a0 - T[0] * (a0 @ T[0])
    N[0] = m / np.linalg.norm(m)
    for i in range(1, len(T)):
        m = N[i - 1] - T[i] * (N[i - 1] @ T[i])
        ln = np.linalg.norm(m)
        N[i] = m / ln if ln > 1e-9 else N[i - 1]
    return N


def resample_polyline(B, n):
    """B resampled to n points evenly by arc length, on its own polyline (what a Resample SOP before Curl does)."""
    if len(B) == n:
        return B
    s = arc(B)
    if s[-1] <= 0:
        return np.repeat(B[:1], n, axis=0)
    t = np.linspace(0.0, s[-1], n)
    return np.stack([np.interp(t, s, B[:, k]) for k in range(3)], 1)


def pair_strands(key_b, key_q):
    """Index pairs (ib, iq) of the strands present before and after, by key (lock_id, id); strands lost or added
    are counted apart by the caller."""
    where = {k: i for i, k in enumerate(key_b)}
    ib, iq = [], []
    for j, k in enumerate(key_q):
        i = where.get(k)
        if i is not None:
            ib.append(i)
            iq.append(j)
    return np.array(ib, dtype=int), np.array(iq, dtype=int)


def _full_from(s, w):
    """Arc length where the weight first reaches its largest value (the end of the root fade)."""
    if not len(w) or w.max() <= 0:
        return None
    k = np.nonzero(w >= 0.99 * w.max())[0]
    return float(s[k[0]]) if len(k) else None


def curl_strand(B, Q, unit_cm, radius_cm, turns_per_cm, w=None, radius_ramp=None, turns_ramp=None):
    """(radius relative error, turns relative error) of one curled strand Q against its base B (resampled to Q's count
    when Curl added points), or None when it has too little past its root fade. The helix fit of S2: the offset Q - B
    across B's tangent, at the vertices and at the segment midpoints (a coarse polygon then reads small), past 2x
    the arc length where the weight `w` (per point of Q, 0..1: opacity x ramp) reaches its full value, against
    radius x w x radius_ramp; turns from the offset's signed angle about the strand in B's transported frame, unwrapped,
    against the integral of turns x turns_ramp."""
    from tools.fx.grooming import effects as fx
    B = resample_polyline(B, len(Q))
    s = arc(B) * unit_cm
    L = s[-1]
    if len(B) < 6 or L <= 0:
        return None
    w = np.ones(len(B)) if w is None else np.asarray(w, dtype=float)
    s_full = _full_from(s, w)
    if s_full is None:
        return None
    T = point_tangents(B)
    dv = across(Q - B, T)
    seg = _unit_rows(np.diff(B, axis=0))
    dm = across(0.5 * (Q[1:] + Q[:-1]) - 0.5 * (B[1:] + B[:-1]), seg)
    sm = 0.5 * (s[1:] + s[:-1])
    wm = 0.5 * (w[1:] + w[:-1])
    sv, smm = s > 2 * s_full, sm > 2 * s_full
    if sv.sum() < 4:
        return None
    rr = ((lambda x: np.ones(len(x))) if radius_ramp is None      # noqa: E731
          else (lambda x: np.array([fx.ramp_at(radius_ramp, v / L, L) for v in x])))
    want = np.concatenate([radius_cm * w[sv] * rr(s[sv]), radius_cm * wm[smm] * rr(sm[smm])])
    got = np.concatenate([np.linalg.norm(dv[sv], axis=1), np.linalg.norm(dm[smm], axis=1)]) * unit_cm
    if want.mean() <= 0:
        return None
    er_r = got.mean() / want.mean() - 1
    # the turns: the offset's angle about the strand, signed, in the base strand's transported frame, unwrapped. A sum of
    # unsigned angles between consecutive offset directions also counted the frame turning where the strand bends, and
    # always read high: on a short curl (1 turn a strand at 0.05 turns/cm) that bend term made the error (B2's finding)
    N = transport_frame(T)
    ph = np.unwrap(np.arctan2(np.sum(dv * np.cross(T, N), axis=1), np.sum(dv * N, axis=1))[sv])
    swept = abs(float(ph[-1] - ph[0])) / (2 * np.pi)
    ss = s[sv]
    tr = (np.ones(len(ss) - 1) if turns_ramp is None
          else np.array([fx.ramp_at(turns_ramp, x / L, L) for x in 0.5 * (ss[1:] + ss[:-1])]))
    asked = float(np.sum(turns_per_cm * tr * np.diff(ss)))
    er_t = swept / asked - 1 if asked > 0 else 0.0
    return float(er_r), float(er_t)


def kink_strand(B, Q, unit_cm, amplitude_cm, frequency_cm, w=None, frequency_y=None):
    """(amplitude ratio, crossing ratio or None) of one kinked strand: the per-strand p95 of the offset across the
    strand over amplitude x w, past 2x the root fade; the zero crossings per cm of the offset over the frequency the
    effect used (limited to the strand's points by default), over spans of 5 cm or more. None when too little is past
    the fade. With `frequency_y` the rate does not depend on the frame the network used: Kink is two noises on two
    axes across the strand, and the rms of the rates on any two square axes over the rms of the two frequencies is
    the noises' own constants weighted by the frequencies; returned as the ratio to that (1 when right). On one axis:
    the N axis over `frequency_cm`, S2's measure, to compare with KINK_CROSS_PER_F."""
    B = resample_polyline(B, len(Q))
    s = arc(B) * unit_cm
    w = np.ones(len(B)) if w is None else np.asarray(w, dtype=float)
    s_full = _full_from(s, w)
    if s_full is None or len(B) < 6:
        return None
    T = point_tangents(B)
    dv = across(Q - B, T)
    sv = (s > 2 * s_full) & (w > 0)
    if sv.sum() < 6:
        return None
    amp = float(np.percentile(np.linalg.norm(dv[sv], axis=1) * unit_cm / (amplitude_cm * w[sv]), 95))
    cross = None
    span = s[sv][-1] - s[sv][0]
    if span > 5 and frequency_cm > 0:
        N = transport_frame(T)
        zc = lambda x: float(np.sum(np.signbit(x[1:]) != np.signbit(x[:-1]))) / span  # noqa: E731
        rn = zc(np.sum(dv * N, axis=1)[sv])
        if frequency_y is None:
            cross = rn / frequency_cm
        else:
            rb = zc(np.sum(dv * np.cross(T, N), axis=1)[sv])
            fx2, fy2 = frequency_cm ** 2, frequency_y ** 2
            want = np.sqrt((KINK_CROSS_PER_F ** 2 * fx2 + KINK_CROSS_PER_F_Y ** 2 * fy2) / (fx2 + fy2))
            cross = float(np.sqrt((rn ** 2 + rb ** 2) / (fx2 + fy2)) / want)     # 1 when right
    return amp, cross


def frizz_strand(B, Q, amplitude, value, tip_bias=1.0, frequency=0.0):
    """(amplitude ratio, crossings per noise cycle or None, crossings, cycles) of one frizzed strand: today's
    `length_frizz` moves point i by noise x 2 x amplitude x value x u^tip_bias (u = i / (n - 1), amplitude in scene
    units). The per-strand p95 of the offset across the strand over that scale, past FRIZZ_JUDGED_U; the zero crossings
    of the offset on the frame's N axis over the noise cycles it spans (`frequency` is cycles over the whole strand),
    when a cycle has 4+ points. A strand spans 3-6 cycles, so its own rate is a small count: judge_kink pools them."""
    n = len(Q)
    if n < 6 or len(B) != n:
        return None
    u = np.arange(n) / (n - 1)
    scale = 2.0 * amplitude * value * u ** tip_bias
    sel = (u >= FRIZZ_JUDGED_U) & (scale > 0)
    if sel.sum() < 4:
        return None
    T = point_tangents(B)
    dv = across(Q - B, T)
    amp = float(np.percentile(np.linalg.norm(dv[sel], axis=1) / scale[sel], 95))
    cross, zc, cyc = None, 0, 0.0
    if frequency > 0 and (n - 1) / frequency >= 4:
        x = np.sum(dv * transport_frame(T), axis=1)[sel]
        zc = int(np.sum(np.signbit(x[1:]) != np.signbit(x[:-1])))
        cyc = float(frequency * (u[sel][-1] - u[sel][0]))
        cross = zc / cyc
    return amp, cross, zc, cyc


def length_expected(len_b_cm, mode, value, w=1.0):
    """The length a strand of `len_b_cm` should get from Length (`mode` multiply / set / add / subtract, `value` a
    factor or cm), its weight w blending from the strand's own length."""
    if mode == "multiply":
        want = len_b_cm * value
    elif mode == "set":
        want = value
    elif mode == "add":
        want = len_b_cm + value
    elif mode == "subtract":
        want = len_b_cm - value
    else:
        raise ValueError(mode)
    return len_b_cm + (want - len_b_cm) * w


def bend_strand(B, Q, angle_deg, axis="down", start=0.0, w=1.0, axis_vec=None, approach="soft"):
    """The error (deg) of one bent strand's tip turn against angle x w. `down`: the tip segment's angle to down a falls
    by a (1 - exp(-angle x w / a)) (`approach` "soft", the network's: it nears down and never passes it, B2) or by
    min(angle x w, a) ("hard", S2's prototype and the plan's first metric). An axis (`axis_vec`, unit, e.g. the lock's
    width axis): the turn in the plane across it. None when it cannot be read (an axis along the strand, a tip along
    the axis)."""
    if len(B) < 3 or len(Q) != len(B):
        return None
    tb, tq = _unit_rows(B[-1] - B[-2]), _unit_rows(Q[-1] - Q[-2])
    want = angle_deg * w
    if axis == "down":
        a_b = float(np.degrees(np.arccos(np.clip(tb @ DOWN, -1, 1))))
        a_q = float(np.degrees(np.arccos(np.clip(tq @ DOWN, -1, 1))))
        if approach == "hard":
            return (a_b - a_q) - min(want, a_b)
        return (a_b - a_q) - (a_b * (1 - np.exp(-want / a_b)) if a_b > 1e-9 else 0.0)
    if axis_vec is None:
        return None
    ax = np.asarray(axis_vec, dtype=float)
    pb, pq = tb - ax * (tb @ ax), tq - ax * (tq @ ax)
    if np.linalg.norm(pb) < 1e-3 or np.linalg.norm(pq) < 1e-3:
        return None
    pb, pq = pb / np.linalg.norm(pb), pq / np.linalg.norm(pq)
    return float(np.degrees(np.arccos(np.clip(pb @ pq, -1, 1)))) - want


def _rms_groups(X, key):
    """Per group of `key`: rms distance of its points from their centre (groups of one: none) and the counts."""
    order = np.argsort(key, kind="stable")
    k, X = key[order], X[order]
    cuts = np.flatnonzero(np.diff(k)) + 1
    rms, cnt = [], []
    for a, b in zip(np.concatenate([[0], cuts]), np.concatenate([cuts, [len(k)]])):
        cnt.append(b - a)
        if b - a >= 2:
            c = X[a:b].mean(0)
            rms.append(np.sqrt(np.mean(np.sum((X[a:b] - c) ** 2, axis=1))))
    return np.array(rms), np.array(cnt)


def clump_levels(roots_cm, lock, ids, sizes_cm):
    """Per clump level (`ids`: one id array a level, level 1 first, -1 = in no clump of that level; `sizes_cm`: the
    level's set size): clumps, strands a clump, single-strand share, median root rms radius / size, nesting in the
    level above (a level's clump keyed by (lock, id): levels 2-3 number their clumps per lock). Level 1 also: the
    share of its clumps holding more than one lock's strands (Q6)."""
    lock = np.asarray(lock, dtype=np.int64)
    rows, prev = [], None
    for k, (cid, size) in enumerate(zip(ids, sizes_cm)):
        cid = np.asarray(cid, dtype=np.int64)
        ok = cid >= 0
        key = lock * 1_000_000_007 + cid
        rms, cnt = _rms_groups(roots_cm[ok], key[ok])
        row = {"level": k + 1, "size_cm": float(size), "clumps": int(len(cnt)), "in_no_clump": float(np.mean(~ok)),
               "strands_per_clump_p50": float(np.median(cnt)) if len(cnt) else 0.0,
               "single_strand_clumps": float(np.mean(cnt == 1)) if len(cnt) else 0.0,
               "rms_over_size_p50": float(np.median(rms) / size) if len(rms) and size > 0 else None}
        if k == 0:
            by = {}
            for c, l in zip(cid[ok], lock[ok]):
                by.setdefault(int(c), set()).add(int(l))
            row["cross_lock"] = float(np.mean([len(v) > 1 for v in by.values()])) if by else 0.0
        if prev is not None:
            both = ok & (prev >= 0)
            above = {}
            for x, y in zip(key[both], prev[both]):
                above.setdefault(int(x), set()).add(int(y))
            row["nested"] = float(np.mean([len(v) == 1 for v in above.values()])) if above else 1.0
        rows.append(row)
        prev = np.where(ok, key, -1)
    return rows


def moved_cm(B, Q, unit_cm):
    """Per point of Q: how far it moved from B (cm); a strand whose point count changed moved everywhere (inf)."""
    if len(B) != len(Q):
        return np.full(len(Q), np.inf)
    return np.linalg.norm(Q - B, axis=1) * unit_cm


def leak_share(pairs, unit_cm):
    """Share of the points whose weight is 0 that moved over MOVED_CM; `pairs` [(B, Q, w per point of Q)]."""
    tot = bad = 0
    for B, Q, w in pairs:
        z = np.asarray(w) <= 0
        if not z.any():
            continue
        tot += int(z.sum())
        bad += int((moved_cm(B, Q, unit_cm)[z] > MOVED_CM).sum())
    return bad / tot if tot else 0.0, tot


def even_in(R, n, seed=1):
    """n points uniform at random inside the shape R (rays from the centre, `effects.r_at`): the even scatter."""
    from tools.fx.grooming import effects as fx
    rng = np.random.default_rng(seed)
    got, need = [], n
    while need > 0:
        p = rng.uniform(-1, 1, (4 * n + 16, 2))
        keep = p[np.hypot(p[:, 0], p[:, 1]) <= fx.r_at(R, np.arctan2(p[:, 1], p[:, 0]))]
        got.append(keep[:need])
        need -= len(keep[:need])
    p = np.concatenate(got)
    return p[:, 0], p[:, 1]


def section_spread(x, y, R, per_cell=SECTION_PER_CELL):
    """The hair at one station in the section's unit frame (x across the width, y the thickness, each over its half
    size) against the shape R: outside share and p95 (how far out, as a share of the shape's radius on the point's ray)
    and bare cells (share of the cells inside the shape with no point, on a grid of `per_cell` points a cell)."""
    from tools.fx.grooming import effects as fx
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    n = len(x)
    rho, th = np.hypot(x, y), np.arctan2(y, x)
    rr = fx.r_at(R, th)
    out = np.maximum(rho - rr, 0) / np.maximum(rr, 1e-9)
    g = max(4, int(round(np.sqrt(n / per_cell * 4.0 / fx.area(R)))))
    c = (np.arange(g) + 0.5) / g * 2 - 1
    cx, cy = np.meshgrid(c, c, indexing="ij")
    inside = np.hypot(cx, cy) <= fx.r_at(R, np.arctan2(cy, cx))
    ix = np.clip(((x + 1) / 2 * g).astype(int), 0, g - 1)
    iy = np.clip(((y + 1) / 2 * g).astype(int), 0, g - 1)
    cnt = np.zeros((g, g))
    np.add.at(cnt, (ix, iy), 1)
    return {"n": int(n), "outside_share": float(np.mean(out > 0)), "outside_p95": float(np.percentile(out, 95)),
            "bare": float(np.mean(cnt[inside] == 0))}


def section_station(x, y, R, evens=5):
    """section_spread plus the even scatter's own bare share (mean of `evens` draws of the same count)."""
    sp = section_spread(x, y, R)
    sp["even_bare"] = float(np.mean([section_spread(*even_in(R, len(x), seed=k), R)["bare"] for k in range(evens)]))
    sp["bare_over_even"] = sp["bare"] - sp["even_bare"]
    return sp


def ring_frame(ring, R):
    """A frame for a made mesh ring (K, 3) when no spine is at hand (S4's saved outputs): ring_j = c + R(q_j) (cos q_j
    X + sin q_j Y) by least squares. Returns c and the unit axes (a, m) of X and Y. Only the frame is used: the size
    and the misfit come from `section_map`, which does not care where a ring starts or which way it runs."""
    from tools.fx.grooming import effects as fx
    K = len(ring)
    q = 2 * np.pi * np.arange(K) / K
    r = fx.r_at(R, q)
    M = np.stack([np.ones(K), r * np.cos(q), r * np.sin(q)], 1)
    (c, X, Y), *_ = np.linalg.lstsq(M, ring, rcond=None)
    a = X / np.linalg.norm(X)
    m = Y - a * (Y @ a)
    return c, a, m / np.linalg.norm(m)


def to_section(X3, c, a, m):
    """3D points -> (x, y) across the section's frame at c (a the width axis, m the thickness axis, unit)."""
    d = np.asarray(X3, dtype=float) - c
    return d @ a, d @ m


def shape_box(R):
    """(xmin, xmax, ymin, ymax) of the shape's outline (its table's rays)."""
    q = 2 * np.pi * np.arange(len(R)) / len(R)
    x, y = R * np.cos(q), R * np.sin(q)
    return x.min(), x.max(), y.min(), y.max()


def _ring_misfit(ux, uy, R):
    """Per ring point: its radius off the shape's on its ray, as a share of the shape's."""
    from tools.fx.grooming import effects as fx
    rr = fx.r_at(R, np.arctan2(uy, ux))
    return (np.hypot(ux, uy) - rr) / np.maximum(rr, 1e-9)


RING_EDGE_SAMPLES = 8


def densify_ring(x, y, k=RING_EDGE_SAMPLES):
    """A closed polygon's points with k - 1 more on each side (the mesh between its vertices is straight)."""
    if len(x) < 2:
        return x, y
    f = np.arange(k) / k
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    return ((x[:, None] * (1 - f) + x1[:, None] * f).ravel(), (y[:, None] * (1 - f) + y1[:, None] * f).ravel())


def section_map(ring_x, ring_y, R, fit=True):
    """The made mesh's ring at a station, in the section's frame (x, y), against the shape R: the per-axis map onto the
    shape's unit frame (centre and half sizes: x' = (x - ox) kx, y' = (y - oy) ky) and the ring's misfit after it (rms
    of its radius off the shape's on each ray, as a share). Independent of where the ring starts, which way it runs and
    how its points are spaced. The map starts from the ring's box on the shape's box and is then fitted by least
    squares on the radii (`fit`): the network puts a ring's points at equal angles across the lock's real width and
    thickness, so on a flat lock they fall between the table's rays and miss a star's tips, and a box read from them is
    short (B2's right rings read 0.008-0.027 by box, ~0 fitted). The ring is the closed polygon the mesh is: it is
    sampled along its edges (`RING_EDGE_SAMPLES` a side) before the fit, so a ring of a few vertices (since B2's
    1b1f1d2 a ring holds only the shape's outline vertices: a diamond 4, a star 17) is judged by its sides too: four
    vertices alone can be fitted by any shape. Returns (map (x, y) -> unit (x, y), misfit)."""
    rx, ry = densify_ring(np.asarray(ring_x, dtype=float), np.asarray(ring_y, dtype=float))
    sx0, sx1, sy0, sy1 = shape_box(R)
    kx = (sx1 - sx0) / max(rx.max() - rx.min(), 1e-12)
    ky = (sy1 - sy0) / max(ry.max() - ry.min(), 1e-12)
    p = np.array([rx.min() - sx0 / kx, ry.min() - sy0 / ky, kx, ky])     # ox, oy, kx, ky

    def resid(q):
        return _ring_misfit((rx - q[0]) * q[2], (ry - q[1]) * q[3], R)
    if fit:
        for _ in range(30):            # Gauss-Newton, numerical Jacobian (4 unknowns)
            r0 = resid(p)
            J = np.empty((len(r0), 4))
            for k in range(4):
                h = 1e-6 * max(abs(p[k]), 1e-6)
                q = p.copy()
                q[k] += h
                J[:, k] = (resid(q) - r0) / h
            step, *_ = np.linalg.lstsq(J, -r0, rcond=None)
            p = p + step
            if np.all(np.abs(step) <= 1e-10 * np.maximum(np.abs(p), 1e-9)):
                break
    ox, oy, kx, ky = p

    def to_unit(x, y):
        return (np.asarray(x) - ox) * kx, (np.asarray(y) - oy) * ky
    off = float(np.sqrt(np.mean(resid(p) ** 2)))
    to_unit.params = p
    return to_unit, off


def station_points(u_point, strand_of_point, station, band=SECTION_STATION_BAND):
    """Index of one point a strand, the one nearest `station` (u along the lock) within `band`."""
    d = np.abs(u_point - station)
    cand = np.nonzero(d <= band)[0]
    if not len(cand):
        return cand
    order = cand[np.argsort(d[cand], kind="stable")]
    _, first = np.unique(strand_of_point[order], return_index=True)
    return order[first]


def segment_numbers(strands, unit_cm):
    """Today's kink_p95_deg / maxseg_p95_cm (VEX_STRAND's per-strand largest corner and longest segment) on a stacked
    groom: a curl must keep enough points."""
    mx, ms = [], []
    for Q in strands:
        if len(Q) < 3:
            continue
        d = np.diff(Q, axis=0)
        sl = np.linalg.norm(d, axis=1)
        u = d / np.maximum(sl[:, None], 1e-12)
        mx.append(float(np.degrees(np.arccos(np.clip(np.sum(u[:-1] * u[1:], axis=1), -1, 1))).max()))
        ms.append(float(sl.max()))
    return {"kink_p95_deg": float(np.percentile(mx, 95)) if mx else 0.0,
            "maxseg_p95_cm": float(np.percentile(ms, 95)) * unit_cm if ms else 0.0}


def effect_check(key, value, src_extra=""):
    """One check row of an effect metric, as main()'s rows."""
    lim = EFFECT_LIMITS[key]
    if value is None:
        return {"check": key, "value": None, "limit": lim.get("max", lim.get("min")), "ref": None, "pass": True,
                "judged": False, "why": lim["why"] + " (not judged" + (f": {src_extra}" if src_extra else "") + ")"}
    if "min" in lim:
        ok = value >= lim["min"]
        limit = lim["min"]
    else:
        ok = value <= lim["max"]
        limit = lim["max"]
    return {"check": key, "value": round(float(value), 4), "limit": limit, "ref": None, "pass": bool(ok),
            "judged": True, "why": lim["why"] + f" [{lim['src']}]" + (f"; {src_extra}" if src_extra else "")}


def judge_curl(rows):
    """rows: curl_strand results (None dropped) -> (radius, turns) checks."""
    rows = [r for r in rows if r is not None]
    if len(rows) < EFFECT_MIN_STRANDS:
        why = f"{len(rows)} strands past the root fade"
        return [effect_check("curl_radius_relerr_p95", None, why), effect_check("curl_turns_relerr_p95", None, why)]
    a = np.abs(np.array(rows))
    return [effect_check("curl_radius_relerr_p95", np.percentile(a[:, 0], 95), f"{len(rows)} strands"),
            effect_check("curl_turns_relerr_p95", np.percentile(a[:, 1], 95), f"{len(rows)} strands")]


def judge_kink(rows, judged_freq, key_amp="kink_amp_off", gain=1.0, cross_gain=KINK_CROSS_PER_F,
               key_cross="kink_cross_off"):
    """rows: kink_strand / frizz_strand results -> (amplitude, crossings) checks. The amplitude: |median / gain - 1|.
    Crossings: |rate / cross_gain - 1| when `judged_freq` (4+ points a period), else not judged and said; the rate is
    the median of the strands' (Kink, S2's measure) or, for Frizz rows (which carry counts), all crossings over all
    cycles."""
    rows = [r for r in rows if r is not None]
    if len(rows) < EFFECT_MIN_STRANDS:
        why = f"{len(rows)} strands past the root fade"
        return [effect_check(key_amp, None, why), effect_check(key_cross, None, why)]
    amp = np.array([r[0] for r in rows])
    cr = np.array([r[1] for r in rows if r[1] is not None])
    m = float(np.median(amp))
    out = [effect_check(key_amp, abs(m / gain - 1), f"median {m:.3f}, {len(rows)} strands") if gain
           else effect_check(key_amp, None, "no calibrated gain")]
    if not judged_freq or len(cr) < EFFECT_MIN_STRANDS:
        out.append(effect_check(key_cross, None, "a noise period has under 4 points" if not judged_freq
                                else f"{len(cr)} strands span 5 cm past the fade"))
    elif cross_gain is None:
        out.append(effect_check(key_cross, None, "no calibrated crossing rate"))
    else:
        counted = [r for r in rows if len(r) > 2 and r[1] is not None]
        if counted:
            mc = sum(r[2] for r in counted) / max(sum(r[3] for r in counted), 1e-9)
            what = f"{mc:.3f} a cycle over {len(counted)} strands"
        else:
            mc = float(np.median(cr))
            what = f"median {mc:.3f} x f"
        out.append(effect_check(key_cross, abs(mc / cross_gain - 1), what))
    return out


def judge_section(stations, ring_off=None):
    """stations: section_station results (one a station and lock) -> outside / bare checks (+ the made mesh's ring)."""
    st = [s for s in stations if s and s["n"] >= 30]
    if not st:
        return [effect_check("section_outside_p95", None, "no station with 30 strands"),
                effect_check("section_bare_over_even", None, "no station with 30 strands")]
    def worst(key):
        s = max(st, key=lambda s_: s_[key])
        where = f", worst lock {s['lock']} at {s['station']}" if "lock" in s else ""
        return s[key], f"{len(st)} stations{where}"
    out = [effect_check("section_outside_p95", *worst("outside_p95")),
           effect_check("section_bare_over_even", *worst("bare_over_even"))]
    if ring_off is not None:
        out.append(effect_check("section_ring_off", ring_off))
    return out


def _with_effects_on(data, on_ids):
    """A copy of the groom data whose effects are on only where their id is in `on_ids` (and were on); Lock tilt is
    the lock's edit and always runs. An effect that replaces the one of its kind above it (schema 20) goes to opacity 0
    instead: off, it would bring the one above back on those locks."""
    from tools.fx.grooming import model
    d = model.GroomData.from_json(data.to_json())
    replacing = {by for lk in data.locks for by in data.replaced_on(lk.id).values()}
    for e in d.effects:
        if e.kind == "tilt" or e.id in on_ids:
            continue
        if e.on and e.id in replacing:
            e.opacity = 0.0
        else:
            e.on = False
    return d


def _groom_strands(hair_node, unit_cm):
    """(strand list, keys (lock_id, id), geometry) of the groom node, cooked now."""
    hair_node.cook(force=True)
    g = hair_node.geometry()
    pos, _strand, _lock, _u, starts, counts = hair_arrays(g)
    key = list(zip(g.primIntAttribValues("lock_id"),
                   g.primIntAttribValues("id") if g.findPrimAttrib("id") is not None else range(len(counts))))
    return strand_list(pos, counts), key, g


def _point_w(e, Bq, unit_cm):
    """The weight at each point of a strand from what the data says (opacity x ramp, and Curl's / Kink's own root
    fade); masks and the amount pick are the network's, so strands that did not move under them are counted apart."""
    from tools.fx.grooming import effects as fx
    s = arc(Bq) * unit_cm
    L = max(s[-1], 1e-9)
    w = (np.full(len(s), float(e.opacity)) if e.ramp is None
         else np.array([e.opacity * fx.ramp_at(e.ramp, x / L, L) for x in s]))
    return w * smooth01(s, FX_ROOT_FADE_CM) if e.kind in ("curl", "kink") else w


def _unpicked(e, B, Q, unit_cm):
    """A strand an effect with amount < 1 or a mask did not move at all: not picked (not judged, not a leak)."""
    return (e.amount < 1.0 or e.masked) and len(B) == len(Q) and float(moved_cm(B, Q, unit_cm).max()) <= MOVED_CM


def effect_report(node, ga, hair_node, made_node, spines_geo, unit_cm, ref_summary=None, data=None, only=None,
                  sample=1):
    """grooming-check's v0.3 part: per effect in the stack that runs on some lock (Lock tilt left to the v0.2b tilt
    checks), the groom cooked with the stack up to it and up to the one under it (effects above it off, so Section is
    measured with Clump off), strands paired by (lock_id, id), the effect's own metric on the strands it reaches and
    the leak on those it must not touch. Then today's segment checks on the whole stack. The scene's groom data is
    put back as it was (never saved). `data`: the groom data with its whole stack (main() may have written the base
    groom into the node already), else the node's. Returns {"effects": [...], "checks": [...]} or None for a groom
    without a stack. `only`: the effect ids to measure (every one when None). `sample`: judge every n-th paired strand
    (a whole-groom effect on Helen is 118,705 strands; the leak keeps every one)."""
    data = ga.read_data(node) if data is None else data
    if not getattr(data, "effects", None):
        return None
    locks = {lk.id: lk for lk in data.locks}
    stacks = {lid: {le.id: le for le in data.lock_stack(lid)} for lid in locks}
    order = [e for e in data.effects if e.kind != "tilt" and any(e.id in st for st in stacks.values())
             and (only is None or e.id in only)]
    out = {"effects": [], "checks": []}
    if not order:
        return out
    ids_all = [e.id for e in data.effects]
    spines = {}
    for p in spines_geo.prims():
        pts = p.points()
        P = np.array([q.position() for q in pts])
        A = np.array([q.attribValue("lock_axis") for q in pts]) if spines_geo.findPointAttrib("lock_axis") else None
        spines[int(p.attribValue("lock_id"))] = (P, A)
    try:
        for e in order:
            k = ids_all.index(e.id)
            ga.write_data(node, _with_effects_on(data, set(ids_all[:k])), "qc effect before")
            SB, KB, _g = _groom_strands(hair_node, unit_cm)
            ga.write_data(node, _with_effects_on(data, set(ids_all[:k + 1])), "qc effect after")
            SQ, KQ, gq = _groom_strands(hair_node, unit_cm)
            ib, iq = pair_strands(KB, KQ)
            row = {"id": e.id, "kind": e.kind, "name": e.name, "base": e.base,
                   "strands_before": len(SB), "strands_after": len(SQ), "paired": int(len(ib)),
                   "locks_reached": sorted(locks[l].name for l, st in stacks.items() if e.id in st)}
            leak_pairs, per_kind = [], []
            for n_pair, (i, j) in enumerate(zip(ib, iq)):
                lid = KB[i][0]
                le = stacks.get(lid, {}).get(e.id)
                B, Q = SB[i], SQ[j]
                if le is None:                  # the effect does not reach this lock: nothing may move
                    leak_pairs.append((B, Q, np.zeros(len(Q))))
                    continue
                Bq = resample_polyline(B, len(Q))
                w = _point_w(le, Bq, unit_cm)
                if (w <= 0).any():
                    leak_pairs.append((Bq if len(B) != len(Q) else B, Q, w))
                if _unpicked(le, B, Q, unit_cm) or n_pair % max(int(sample), 1):
                    continue
                per_kind.append((lid, le, B, Q, w))
            share, n0 = leak_share(leak_pairs, unit_cm)
            checks = [effect_check("effect_leak_share", share, f"{n0} points with w = 0")]
            if e.kind in PER_LOCK_KINDS:
                checks += worst_by_lock(per_kind, lambda rows: _effect_checks(e, rows, gq, KQ, made_node, spines,
                                                                              data, unit_cm),
                                        {lid: lk.name for lid, lk in locks.items()})
            else:
                checks += _effect_checks(e, per_kind, gq, KQ, made_node, spines, data, unit_cm)
            for c in checks:
                c["check"] = f"{e.kind}#{e.id} {c['check']}"
            row["checks"] = checks
            out["effects"].append(row)
            out["checks"] += checks
            log(f"effect {e.kind}#{e.id}: " + ", ".join(f"{c['check']} {c['value']}" for c in checks))
        ga.write_data(node, data, "qc effects restored")
        SQ, _KQ, _g = _groom_strands(hair_node, unit_cm)
        seg = segment_numbers(SQ, unit_cm)
        for key in ("kink_p95_deg", "maxseg_p95_cm"):
            lim = LIMITS[key]["abs"]
            if ref_summary is not None and key in ref_summary:
                lim = max(lim, ref_summary[key] * LIMITS[key]["ref_x"])
            out["checks"].append({"check": f"stack {key}", "value": round(seg[key], 4), "limit": round(lim, 4),
                                  "ref": None, "pass": bool(seg[key] <= lim), "judged": True,
                                  "why": LIMITS[key]["why"] + ", on the whole stack (a curl keeps enough points)"})
    finally:
        ga.write_data(node, data, "qc effects restored")
    return out


PER_LOCK_KINDS = ("curl", "kink", "frizz", "length", "bend")


def worst_by_lock(rows, judge, names=None):
    """An effect's checks judged lock by lock (`rows` [(lock id, ...)], `judge` rows -> checks), each check the worst
    lock's: one lock done wrong must not hide in a p95 over a groom the effect reaches everywhere (a base Length or
    Frizz reaches every lock; Length 0.88 for 0.8 on one lock read 0.0 over the groom). A lock with too few strands for
    a check is not judged there; a check no lock could judge is "not judged"."""
    by = {}
    for r in rows:
        by.setdefault(r[0], []).append(r)
    if not by:
        return judge([])
    per = {lid: judge(rs) for lid, rs in sorted(by.items())}
    out = []
    for k, first in enumerate(next(iter(per.values()))):
        cands = [(lid, cs[k]) for lid, cs in per.items() if k < len(cs) and cs[k].get("judged", True)
                 and cs[k]["value"] is not None]
        if not cands:
            out.append(dict(first, why=first["why"] + f" (no lock of {len(per)} could judge it)"))
            continue
        hi = "min" not in EFFECT_LIMITS.get(first["check"], {})
        lid, c = (max if hi else min)(cands, key=lambda x: x[1]["value"])
        name = (names or {}).get(lid, str(lid))
        out.append(dict(c, why=c["why"] + f"; worst lock {name} of {len(cands)} judged", lock=name))
    return out


def _effect_checks(e, rows, g_after, keys_after, made_node, spines, data, unit_cm):
    """The effect's own metric over its judged strands `rows` [(lock id, LockEffect, B, Q, w)]."""
    from tools.fx.grooming import effects as fx
    if e.variation > 0 and e.kind in ("curl", "kink", "frizz", "bend", "length"):
        return [{"check": e.kind, "value": None, "limit": None, "ref": None, "pass": True, "judged": False,
                 "why": f"variation {e.variation}: strengths spread per strand on purpose; not judged"}]
    if e.kind == "curl":
        if not rows:
            return judge_curl([])
        if rows[0][1].params.get("direction") == "axis":
            return [effect_check("curl_radius_relerr_p95", None, "direction axis"),
                    effect_check("curl_turns_relerr_p95", None, "direction axis")]
        res = [curl_strand(B, Q, unit_cm, le.params["radius_cm"], le.params["turns_per_cm"], w,
                           le.params.get("radius_ramp"), le.params.get("turns_ramp")) for _l, le, B, Q, w in rows]
        return judge_curl(res)
    if e.kind == "kink":
        # the network limits the frequency per strand: at most 1 / (2.7 x its segment), segment = length / (points - 1)
        res, judged = [], []
        for _l, le, B, Q, w in rows:
            seg = arc(B)[-1] * unit_cm / max(len(B) - 1, 1)
            p = le.params
            f = fx.kink_frequency(p.get("frequency_x", 0.0), seg, p.get("limit_frequency", True))
            fy = fx.kink_frequency(p.get("frequency_y", 0.0), seg, p.get("limit_frequency", True))
            r = kink_strand(B, Q, unit_cm, p["amplitude_cm"], f, w, fy)
            ok = fx.kink_frequency_judged(max(f, fy), seg)
            judged.append(ok)
            res.append(None if r is None else (r[0], r[1] if ok else None))   # crossings only where 4+ points a period
        return judge_kink(res, any(judged), cross_gain=1.0)          # kink_strand gives the ratio on both axes
    if e.kind == "frizz":
        p = rows[0][1].params if rows else e.params
        res = [frizz_strand(B, Q, le.params["amplitude"], float(le.params["value"]), le.params.get("tip_bias", 1.0),
                            le.params.get("frequency", 0.0)) for _l, le, B, Q, w in rows if float(le.params["value"]) > 0]
        n_pts = int(np.median([len(Q) for _l, _le, _B, Q, _w in rows] or [0]))
        judged = p.get("random_frequency", 0.0) == 0 and p.get("frequency", 0) > 0 and (n_pts - 1) / p["frequency"] >= 4
        return judge_kink(res, judged, key_amp="frizz_amp_off", gain=FRIZZ_GAIN, cross_gain=FRIZZ_CROSS,
                          key_cross="frizz_cross_off")
    if e.kind == "length":
        err = []
        for _l, le, B, Q, w in rows:
            p = le.params
            if p.get("random_min", 1.0) != 1.0 or p.get("random_max", 1.0) != 1.0:
                return [effect_check("length_relerr_p95", None, "a random range per strand")]
            lb, lq = arc(B)[-1] * unit_cm, arc(Q)[-1] * unit_cm
            want = length_expected(lb, p["mode"], float(p["value"]), float(le.opacity))
            if want > 0:
                err.append(abs(lq / want - 1))
        return [effect_check("length_relerr_p95", float(np.percentile(err, 95)) if len(err) >= EFFECT_MIN_STRANDS
                             else None, f"{len(err)} strands")]
    if e.kind == "bend":
        err = []
        for lid, le, B, Q, w in rows:
            p = le.params
            if le.ramp is not None or p.get("axis") == "random":
                return [effect_check("bend_err_p95_deg", None, "a ramp along the strand or a random axis")]
            axv = None
            if p["axis"] in ("lock_width", "lock_thick") and lid in spines and spines[lid][1] is not None:
                P, A = spines[lid]
                j = int(nearest(B[:1], P)[0])
                axv = _unit_rows(A[j:j + 1])[0]
                if p["axis"] == "lock_thick":
                    t = _unit_rows(P[min(j + 1, len(P) - 1)] - P[max(j - 1, 0)])
                    axv = _unit_rows(np.cross(t, axv)[None])[0]
            x = bend_strand(B, Q, p["angle_deg"], "down" if p["axis"] == "down" else "axis", p.get("start", 0.0),
                            le.opacity, axv)
            if x is not None:
                err.append(abs(x))
        return [effect_check("bend_err_p95_deg", float(np.percentile(err, 95)) if len(err) >= EFFECT_MIN_STRANDS
                             else None, f"{len(err)} strands")]
    if e.kind == "clump":
        return _clump_checks(e, g_after, unit_cm)
    if e.kind == "section":
        return _section_checks(e, rows, g_after, keys_after, made_node, spines, data, unit_cm)
    return []


CLUMP_ID_ATTRS = (("clump_id", "clumpid"), ("clumpid2",), ("clumpid3",))


def _clump_checks(e, g, unit_cm):
    levels = e.params.get("levels") or []
    ids = []
    for k, _lv in enumerate(levels):
        name = next((a for a in CLUMP_ID_ATTRS[k] if g.findPrimAttrib(a) is not None), None)
        if name is None:
            why = f"no {' / '.join(CLUMP_ID_ATTRS[k])} on the groom"
            return [effect_check("clump_radius_off", None, why), effect_check("clump_nested", None, why),
                    effect_check("clump_cross_lock", None, why)]
        ids.append(np.array(g.primIntAttribValues(name)))
    pos, _s, _l, _u, starts, _c = hair_arrays(g)
    rows = clump_levels(pos[starts] * unit_cm, np.array(g.primIntAttribValues("lock_id")), ids,
                        [lv["size"] * unit_cm for lv in levels])
    return judge_clump(rows)


def judge_clump(rows):
    """clump_levels rows -> the Clump checks. A level whose clumps give no root radius (no clump of 2+ strands: a level
    as large as its lock, or of size 0) is said, not judged, and the radius check is judged on the other levels: never a
    crash (t113 should fix 5: a 90 cm level crashed the report after the whole cook)."""
    have = [r for r in rows if r["rms_over_size_p50"] is not None]
    gone = [r for r in rows if r["rms_over_size_p50"] is None]
    said = " ".join(f"L{r['level']} {r['rms_over_size_p50']:.3f}" for r in have)
    if gone:
        said += ("; " if said else "") + ", ".join(
            f"L{r['level']} ({r['size_cm']:.3g} cm) has no clump of 2+ strands: not judged" for r in gone)
    off = max((abs(r["rms_over_size_p50"] / CLUMP_RMS_OVER_SIZE - 1) for r in have), default=None)
    return [effect_check("clump_radius_off", off, said),
            effect_check("clump_nested", min((r.get("nested", 1.0) for r in rows), default=1.0)),
            effect_check("clump_cross_lock", rows[0]["cross_lock"] if rows else None, "" if rows else "no level")]


def _spine_tangents(P):
    t = np.gradient(P, axis=0)
    return t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)


def _made_points(made_node):
    """The made mesh's points by lock, {lock id: P (n, 3) in point order}, read in one pass over its prims: one pass a
    lock took minutes on Helen's 61 locks."""
    g = made_node.geometry() if made_node is not None else None
    if g is None or g.findPrimAttrib("card_lock") is None:
        return {}
    by_lock = {}
    for pr, lid in zip(g.prims(), g.primIntAttribValues("card_lock")):
        by_lock.setdefault(lid, set()).update(v.point().number() for v in pr.vertices())
    P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(float)
    return {lid: P[sorted(pts)] for lid, pts in by_lock.items()}


def _made_rings(made, lid, n_ring):
    """A lock's points of the made mesh (`_made_points`) as rings (n_ring, K, 3), when it is made ring by ring along
    the spine; else None (the section's size and frame then cannot be read)."""
    P = made.get(lid)
    if P is None or not len(P) or len(P) % n_ring:
        return None
    return P.reshape(n_ring, len(P) // n_ring, 3)


def _section_checks(e, rows, g, keys_after, made_node, spines, data, unit_cm):
    """Section at SECTION_STATIONS on each lock it reaches with w = 1 throughout (amount 1, no mask, no ramp, opacity
    1): the made mesh's ring gives the section's frame and size (its fit to the key's shape is itself a check), the
    root fan is left out (the strand's `fit_blend`, else only strands rooted at the lock's start). Each point is judged
    at its own u along the spine: the spine's frame there (lock axis, turned by the lock's tilt, as the network turns
    the ring) and the section map fitted to the made mesh's rings either side of it (`section_map`), blended by u."""
    from tools.fx.grooming import effects as fx
    if e.amount < 1 or e.opacity < 1 or e.ramp is not None or any(le.masked for _l, le, *_r in rows):
        why = "the weight is not 1 everywhere (amount, opacity, ramp or a mask): S4 measured the spread at w = 1"
        return [effect_check("section_outside_p95", None, why), effect_check("section_bare_over_even", None, why)]
    pos, _s, _l, _u, starts, counts = hair_arrays(g)
    lock = np.array(g.primIntAttribValues("lock_id"))
    fb = np.array(g.primFloatAttribValues("fit_blend")) if g.findPrimAttrib("fit_blend") is not None else None
    u0 = np.array(g.primFloatAttribValues("fit_u0")) if g.findPrimAttrib("fit_u0") is not None else None
    stations, offs, notes = [], [], []
    made = _made_points(made_node)
    rails_left = 0
    for lid in sorted({r[0] for r in rows}):
        le = next(r[1] for r in rows if r[0] == lid)
        P, _A = spines.get(lid, (None, None))
        rings = _made_rings(made, lid, len(P)) if P is not None else None
        A = spines.get(lid, (None, None))[1]
        if A is None:
            notes.append(f"lock {lid}: no lock_axis on the spine")
            continue
        if rings is None:
            notes.append(f"lock {lid}: made mesh not in rings")
            continue
        lk_ = data.lock(lid)
        from tools.fx.grooming import config as _cfg
        if lk_ is not None and lk_.is_measured and getattr(lk_.measured, "rails", "") and not lk_.root_flip and all(
                k.get("shape") == _cfg.SECTION_MEASURED for k in le.params["value"]["keys"]):
            # t218: a lock on its card's rails while every key is the measured card is laid out by the rails and
            # Section leaves it (`fx_section`: fx_sec's 4th number, `effects_net.pack_lock`'s rule); its hair is held
            # to its card by the mesh checks (inside, fill, edge reach, outside). Judged against the key's shape at
            # the spine's u by point index it read 2.8 radii outside (hair_back_08)
            rails_left += 1
            continue
        if lk_ is not None and lk_.is_measured:     # v0.4 W1: "measured" keys are the stored card's stations
            from tools.fx.grooming import effects_net as _fxn
            tables = [(u_, np.asarray(R_), a_ if a_ >= 0 else None) for u_, R_, a_ in _fxn.section_keys(
                le.params["value"], data.section_outlines(), lk_.measured, lk_.root_flip)]
        else:
            tables = fx.section_tables(le.params["value"], data.section_outlines())
        sel = np.nonzero(lock == lid)[0]
        X = np.concatenate([pos[starts[k]:starts[k] + counts[k]] for k in sel])
        strand = np.concatenate([np.full(counts[k], k) for k in sel])
        v = np.concatenate([np.arange(counts[k]) / max(counts[k] - 1, 1) for k in sel])
        if u0 is not None:      # the network's own u along the lock: lerp(fit_u0, 1, i / (n - 1)) by point index
            u = np.concatenate([u0[k] + (1 - u0[k]) * np.arange(counts[k]) / max(counts[k] - 1, 1) for k in sel])
        else:                   # without it, the nearest place on the spine
            u = nearest_u(X, P)
            notes.append(f"lock {lid}: no fit_u0 on the groom, u read from the nearest place on the spine")
        if fb is not None:
            keep = v >= np.repeat(fb[sel], counts[sel])
        else:
            root_u = nearest_u(pos[starts[sel]], P)
            keep = np.repeat(root_u <= 0.05, counts[sel])
            notes.append(f"lock {lid}: no fit_blend, {int((root_u <= 0.05).sum())} strands rooted at its start")
        n = len(P)
        T = _spine_tangents(P)
        tilt = list(getattr(data.lock(lid), "tilt", None) or [])
        share = arc_share(P)

        def frame_at(uu):
            c, _t, a, m = spine_frames(P, T, A, np.atleast_1d(uu))
            ang = tilt_angles(tilt, np.interp(np.atleast_1d(uu) * (n - 1), np.arange(n), share))
            a, m = tilted_frame(a, m, np.atleast_1d(ang))
            return c, a, m
        fits = {}

        def ring_fit(j):
            """The section map fitted to ring j (in the frame at its u): (ox, oy, kx, ky), its misfit."""
            if j not in fits:
                c, a, m = frame_at(j / (n - 1))
                R_j, _asp = fx.table_at(tables, j / (n - 1))
                f, off = section_map(*to_section(rings[j], c[0], a[0], m[0]), R_j)
                fits[j] = (f.params, off)
            return fits[j]
        idx = np.nonzero(keep)[0]
        for s0 in SECTION_STATIONS:
            pick = idx[station_points(u[idx], strand[idx], s0)]
            if len(pick) < 30:
                stations.append(None)
                continue
            # each point judged at its OWN u: the frame there and the section map blended from the rings either side
            # (a lock tapering fast near its tip made a station slab read the points just past it small: B2's trace)
            up = u[pick]
            x = up * (n - 1)
            j0 = np.minimum(np.floor(x).astype(int), n - 2)
            f = (x - j0)[:, None]
            prm = np.array([ring_fit(j)[0] for j in j0]) * (1 - f) + np.array([ring_fit(j + 1)[0] for j in j0]) * f
            offs += [ring_fit(j)[1] for j in set(j0.tolist()) | set((j0 + 1).tolist())]
            c, a, m = frame_at(up)
            d = X[pick] - c
            xs = (np.sum(d * a, axis=1) - prm[:, 0]) * prm[:, 2]
            ys = (np.sum(d * m, axis=1) - prm[:, 1]) * prm[:, 3]
            R, _asp = fx.table_at(tables, s0)
            st = section_station(xs, ys, R)
            st.update(lock=lid, station=s0)
            stations.append(st)
    if os.environ.get("QC_SECTION_DUMP"):       # debugging: every station's numbers
        with open(os.environ["QC_SECTION_DUMP"], "w", encoding="utf-8", newline="\n") as fh:
            json.dump([{k: (float(v) if isinstance(v, (float, np.floating)) else v) for k, v in s.items()
                        if np.isscalar(v)} for s in stations if s], fh, indent=0)
    checks = judge_section(stations, max(offs) if offs else None)
    if rails_left:
        notes.append(f"{rails_left} locks on their card's rails left out (Section does not lay them out)")
    if notes:
        checks[0]["why"] += "; " + "; ".join(notes)
    return checks


def base_groom(data):
    """The groom data of v0.2b's chain: every added effect off, Section shape off and Clump at its first level (both
    v0.3), Lock tilt / Length / Frizz as they are. The v0.2b checks measure this, with their limits.
    v0.4 W1: a measured lock's card IS its measured section (plan 5.1: Section default "Measured"), as an unmeasured
    lock's card is the ellipse about its spine; with Section off a measured lock was only that ellipse, not its card.
    So when some lock is measured Section stays on with every shape the artist set taken off (defaults, groups,
    locks): a measured lock runs its record, an unmeasured one today's section (Section does not run on it)."""
    from tools.fx.grooming import model
    measured = any(getattr(lk, "is_measured", False) for lk in data.locks)
    keep = {e.id for e in data.effects if (e.base and (e.kind != "section" or measured)) or _plain(e)}
    d = _with_effects_on(data, keep)
    if measured:
        for level in [d.defaults] + [g.overrides for g in d.groups] + [lk.overrides for lk in d.locks]:
            level.pop(model.SECTION_SETTING, None)
    for e in d.effects:
        if e.kind == "clump" and _plain(e) and len(e.params.get("levels") or []) > 1:
            e.params["levels"] = e.params["levels"][:1]
    return d


def _plain(e):
    """A Clump, Length or Frizz that is the lock's one of its kind: what v0.2b's settings of those names are since schema
    20 (one `on_top` is a second one, added)."""
    return not e.base and not e.on_top and e.kind in ("clump", "length", "frizz")


def stack_reasons(data):
    """Why the groom's stack needs the effect checks (empty: it is the migrated v0.2b stack doing today's work, and
    the check stays the v0.2b one): an added effect on, a Clump with more than one level, a Length or Frizz some lock
    sets away from neutral, a Section shape some lock runs."""
    out = []
    effects = getattr(data, "effects", None) or []
    reach = set()
    for lk in data.locks:
        reach |= {le.id for le in data.lock_stack(lk.id)}
    for e in effects:
        if not e.on or e.kind == "tilt" or e.id not in reach:
            continue
        if not e.base and not _plain(e):
            out.append(f"{e.kind}#{e.id} added")
        elif e.kind == "clump" and len(e.params.get("levels") or []) > 1:
            out.append(f"clump#{e.id} {len(e.params['levels'])} levels")
        elif e.kind == "section":
            out.append(f"section#{e.id} runs")
        elif e.kind in ("length", "frizz"):
            p = e.params
            if float(p["value"]) > 0 if e.kind == "frizz" else (
                    p["mode"] != "multiply" or any(abs(float(p[k]) - 1.0) > 1e-6
                                                   for k in ("value", "random_min", "random_max"))):
                out.append(f"{e.kind}#{e.id} set on some lock")
    return out


def ref_txt(c):
    return "" if c["ref"] is None else f"{c['ref']:.3g}"


# ----------------------------------------------------------------------------------------------------------------------
# v0.4 shot metrics (docs/plans/grooming_v0_4.md section 7, items 8, 9, 10, 14): the hair rebuilt from the animated
# rig mesh. Pure numpy, every length in cm; accept_v04.py feeds them from a shot, tests/test_grooming_check_shot.py
# runs their control and fault cases. "Strands" = {strand id: points (n, 3)} of one lock. Fold, joint turn, centre
# line and frame step are s6's (tests/houdini/grooming/accept_v02b_deform.py), the stretch S-ROOT's (t135), the tube
# distance t56's (accept_v03_fx.py VEX_DIST) with numpy in place of xyzdist (a quad is fanned, not bilinear).
# Items 8 and 9 follow the lead's readings written in plan section 7 (2026-12-07): the roots' "worst" is the single
# worst root, the stretch is graded on every strand with the lock p95 beside it. The tube distance (item 10) is also
# graded on each lock's own tube, stricter than a whole-groom p95, which one wrong tube of 61 cannot move.

SHOT_LIMITS = {
    "roots_p95_cm": 0.1,      # item 8: no lock-frame whose roots' p95 is over this off the animated scalp
    "roots_worst_cm": 0.02,   # item 8: worst under this
    "stretch_first": 1.45,    # item 9: the first `stretch_share` of a strand, x rest
    "stretch_share": 0.35,
    "joint_turn_deg": 30.0,   # item 9: joint turn over rest in the root half, p95 of a lock's strands; graded on sh025
    "joint_share": 0.5,
    "frame_step": 1.4,        # item 9: a lock's largest hair move frame to frame over its tube's, every frame
    "folds": 0,               # item 9
    "fold_deg": 90.0,         # s6's fold rule
    "tube_diff_cm": 0.1,      # item 10: strand points to the tube, p95, frame against rest
    "tube_every": 20,         # item 10: every 20th point
}


def triangulate(counts, vertex_points):
    """Polygons (points a polygon, their point numbers in order) -> triangles (m, 3), each polygon fanned."""
    out, at = [], 0
    v = np.asarray(vertex_points)
    for n in np.asarray(counts):
        out += [(v[at], v[at + k], v[at + k + 1]) for k in range(1, n - 1)]
        at += n
    return np.array(out, dtype=np.int64).reshape(-1, 3)


def _segment_dist(x, a, b):
    ab = b - a
    t = np.clip(((x - a) * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-18), 0, 1)
    return np.linalg.norm(x - a - t[..., None] * ab, axis=-1)


def _triangle_dist(x, a, b, c):
    """Distance of points x (n, 1, 3) to triangles (k, 3) each: (n, k)."""
    u, v, w = b - a, c - a, x - a
    nrm = np.cross(u, v)
    nn = (nrm * nrm).sum(-1)
    flat = nn > 1e-18
    div = np.where(flat, nn, 1.0)
    gamma = (np.cross(u[None], w) * nrm).sum(-1) / div
    beta = (np.cross(w, v[None]) * nrm).sum(-1) / div
    inside = flat & (beta >= 0) & (gamma >= 0) & (beta + gamma <= 1)
    edge = np.minimum(np.minimum(_segment_dist(x, a, b), _segment_dist(x, b, c)), _segment_dist(x, c, a))
    return np.where(inside, np.abs((w * nrm).sum(-1)) / np.sqrt(div), edge)


def mesh_distance(X, mesh_P, tris, chunk=256):
    """Each point's distance to the surface of a triangle mesh (exact; the pruning only drops triangles that cannot
    be the nearest). A non-finite point reads inf, so it fails a limit."""
    X, mesh_P = np.asarray(X, float).reshape(-1, 3), np.asarray(mesh_P, float)
    tris = np.asarray(tris).reshape(-1, 3)
    out = np.full(len(X), np.inf)
    good = np.flatnonzero(np.isfinite(X).all(1))
    if not len(good) or not len(tris):
        return out
    a, b, c = (mesh_P[tris[:, k]] for k in range(3))
    mid = (a + b + c) / 3
    rad = np.sqrt(np.maximum.reduce([((p - mid) ** 2).sum(1) for p in (a, b, c)]))
    cell = max(float(np.ptp(X[good], axis=0).max()) / 16, 1e-9)
    key = np.floor((X[good] - X[good].min(0)) / cell).astype(np.int64)
    good = good[np.lexsort((key[:, 0], key[:, 1], key[:, 2]))]          # neighbours share a chunk
    for i in range(0, len(good), chunk):
        ids = good[i:i + chunk]
        x = X[ids]
        q = (x.min(0) + x.max(0)) / 2
        R = np.linalg.norm(x - q, axis=1).max()
        dq = np.linalg.norm(mid - q, axis=1)
        near = np.flatnonzero(dq - R - rad <= dq.min() + R)
        best = np.full(len(ids), np.inf)
        for j in range(0, len(near), 512):
            k = near[j:j + 512]
            best = np.minimum(best, _triangle_dist(x[:, None, :], a[k], b[k], c[k]).min(1))
        out[ids] = best
    return out


def root_gap(dist_cm, lock_of_root):
    """Item 8: {lock: p95, max and number} of its roots' distances to the animated scalp."""
    d = np.where(np.isfinite(dist_cm), dist_cm, np.inf)
    lock = np.asarray(lock_of_root)
    out = {}
    for k in np.unique(lock):
        m = d[lock == k]
        p95 = float(np.percentile(m, 95)) if np.isfinite(m).all() else float("inf")
        out[int(k)] = {"p95_cm": p95, "max_cm": float(m.max()), "roots": int(len(m))}
    return out


def stretch_first(rest, now, share=SHOT_LIMITS["stretch_share"]):
    """Item 9: the length of one strand's first `share` (the segments ending within it by rest arc, at least the
    first) at the frame over rest."""
    seg0 = np.linalg.norm(np.diff(rest, axis=0), axis=1)
    seg1 = np.linalg.norm(np.diff(now, axis=0), axis=1)
    use = np.cumsum(seg0) <= share * seg0.sum() + 1e-9
    use[0] = True
    r = float(seg1[use].sum() / max(seg0[use].sum(), 1e-12))
    return r if math.isfinite(r) else float("inf")


def joint_turn(rest, now, share=SHOT_LIMITS["joint_share"]):
    """s6: one strand's largest joint turn in the root `share` (by point count) at the frame minus rest, degrees."""
    h = max(3, int(len(rest) * share))

    def turns(P):
        t = _unit_rows(np.diff(P[:h], axis=0))
        return np.degrees(np.arccos(np.clip((t[1:] * t[:-1]).sum(1), -1, 1)))
    v = float((turns(now) - turns(rest)).max())
    return v if math.isfinite(v) else float("inf")


def centre_line(strands, n=32):
    """s6: the strands resampled by length and averaged, n points."""
    acc = np.zeros((n, 3))
    for S in strands:
        L = arc(S)
        t = np.linspace(0, L[-1], n)
        acc += np.stack([np.interp(t, L, S[:, k]) for k in range(3)], 1)
    return acc / max(len(strands), 1)


def turning(C):
    """s6: (total turning, largest turn) of a polyline, degrees."""
    t = _unit_rows(np.diff(C, axis=0))
    a = np.degrees(np.arccos(np.clip((t[1:] * t[:-1]).sum(1), -1, 1)))
    return float(a.sum()), (float(a.max()) if len(a) else 0.0)


def is_fold(hair_rest_line, hair_line, tube_rest_line, tube_line, deg=SHOT_LIMITS["fold_deg"]):
    """s6's rule: the hair turns over `deg` more than its tube does (both over rest), or has a new kink over `deg`
    that the tube does not have."""
    (t0, k0), (t1, k1) = turning(hair_rest_line), turning(hair_line)
    (p0, _), (p1, pk1) = turning(tube_rest_line), turning(tube_line)
    if not np.isfinite(hair_line).all():
        return True
    return bool((t1 - t0) - (p1 - p0) > deg or (k1 > deg and k0 <= deg and pk1 <= deg))


def ring_centres(tube_P, rings, sides):
    """A lock's tube line from its rig-mesh points in the plan's order (ring by ring, `sides` a ring; cap points
    after the rings are left out)."""
    return np.asarray(tube_P, float)[:rings * sides].reshape(rings, sides, 3).mean(1)


def _paired(a, b):
    return [s for s in a if s in b and a[s].shape == b[s].shape]


def shot_lock_frame(lock, frame, rest, now, tube_rest_line, tube_line, root_dist_cm):
    """One lock at one frame: `rest` / `now` its strands, the tube lines its ring centres, `root_dist_cm` its roots'
    distances to the animated scalp."""
    ids = _paired(rest, now)
    st = np.array([stretch_first(rest[s], now[s]) for s in ids])
    jt = np.array([joint_turn(rest[s], now[s]) for s in ids])
    d = np.asarray(root_dist_cm, float)
    gap = root_gap(d, np.zeros(len(d), int))[0] if len(d) else {"p95_cm": float("inf"), "max_cm": float("inf"),
                                                                  "roots": 0}
    p95 = (lambda v: float(np.percentile(v, 95)) if np.isfinite(v).all() else float("inf"))
    fold = bool(ids) and is_fold(centre_line([rest[s] for s in ids]), centre_line([now[s] for s in ids]),
                                 tube_rest_line, tube_line)
    return {"lock": lock, "frame": frame, "strands": len(ids),
            "unpaired": len(set(rest) | set(now)) - len(ids),
            "roots_p95_cm": gap["p95_cm"], "roots_max_cm": gap["max_cm"], "roots": gap["roots"],
            "stretch_max": float(st.max()) if len(st) else float("inf"),
            "stretch_p95": p95(st) if len(st) else float("inf"),
            "joint_p95_deg": p95(jt) if len(jt) else float("inf"), "fold": fold}


def consecutive_pairs(frames):
    """Item 9 (s6's rule, every frame, not windows): the frame pairs of a playbar; a gap is refused."""
    frames = list(frames)
    if any(b - a != 1 for a, b in zip(frames, frames[1:])):
        raise ValueError(f"the frame-to-frame line needs every frame of the playbar, got {frames}")
    return list(zip(frames, frames[1:]))


def shot_step(lock, frame, hair_prev, hair_now, tube_prev, tube_now):
    """s6: the lock's largest hair point move from the frame before over its tube's largest point move."""
    ids = _paired(hair_prev, hair_now)
    moves = [float(np.linalg.norm(hair_now[s] - hair_prev[s], axis=1).max()) for s in ids]
    hm = float(np.max(moves)) if moves else float("inf")
    tm = float(np.linalg.norm(np.asarray(tube_now) - np.asarray(tube_prev), axis=1).max())
    ratio = hm / max(tm, 1e-6)
    if not (math.isfinite(hm) and math.isfinite(tm)):
        ratio = float("inf")
    return {"lock": lock, "frame": frame, "hair_max_cm": hm, "tube_max_cm": tm, "ratio": ratio}


def judge_shot(rows, steps, grade_joint=True):
    """Items 8 and 9 over every lock-frame (`shot_lock_frame`) and every frame pair (`shot_step`). Nothing measured
    fails. `grade_joint`: the joint line is graded on sh025 only; elsewhere it is reported."""
    L = SHOT_LIMITS

    def row(check, value, limit, ok, why, where=None, **extra):
        return {"check": check, "value": value, "limit": limit, "pass": bool(ok), "judged": value is not None,
                "where": where, "why": why, **extra}

    def worst(items, key):
        if not items:
            return None, None
        r = max(items, key=lambda r: r[key])
        return float(r[key]), [r["lock"], r["frame"]]

    over = [r for r in rows if not r["roots_p95_cm"] <= L["roots_p95_cm"]]
    out = [row("shot_roots_lock_frames_over", len(over) if rows else None, 0, rows and not over,
               "lock-frames whose roots are over 0.1 cm (p95) off their bound scalp face",
               [[r["lock"], r["frame"]] for r in over[:8]], lock_frames=len(rows))]
    v, at = worst(rows, "roots_max_cm")
    out.append(row("shot_roots_worst_cm", v, L["roots_worst_cm"], v is not None and v < L["roots_worst_cm"],
                   "the root farthest off its bound scalp face", at, worst_lock_p95_cm=worst(rows, "roots_p95_cm")[0]))
    v, at = worst(rows, "stretch_max")
    out.append(row("shot_stretch_first_worst", v, L["stretch_first"], v is not None and v <= L["stretch_first"],
                   "the first 35 % of the most stretched strand, x rest", at,
                   worst_lock_p95=worst(rows, "stretch_p95")[0]))
    v, at = worst(rows, "joint_p95_deg")
    joint = row("shot_joint_turn_worst_deg", v, L["joint_turn_deg"], v is not None and v <= L["joint_turn_deg"],
                "joint turn over rest in the root half, p95 of a lock's strands", at)
    if not grade_joint and v is not None:
        joint.update({"pass": True, "judged": False, "why": joint["why"] + " (reported: graded on sh025)"})
    out.append(joint)
    v, at = worst(steps, "ratio")
    out.append(row("shot_frame_step_worst", v, L["frame_step"], v is not None and v <= L["frame_step"],
                   "a lock's largest hair move frame to frame over its tube's", at, pairs=len(steps)))
    folds = [r for r in rows if r["fold"]]
    out.append(row("shot_folds", len(folds) if rows else None, L["folds"], rows and not folds,
                   "lock-frames whose hair folds where its tube does not", [[r["lock"], r["frame"]] for r in folds[:8]]))
    lost = sum(r["unpaired"] for r in rows)
    out.append(row("shot_unpaired_strands", lost if rows else None, 0, rows and not lost,
                   "strands missing, new or with another point count than at rest"))
    return out


def judge_tube(rest_P, rest_mesh_P, frame_P, frame_mesh_P, tris, lock_of_point, lock_of_tri,
               every=SHOT_LIMITS["tube_every"]):
    """Item 10 at one frame: every 20th strand point's distance to the rig mesh, p95, at the frame against rest.
    `diff_cm` is t56's number (the whole mesh); `own_diff_cm` the same against each point's own lock's tube, whole
    groom and per lock (a wrong match or one tube off shows there, not in a p95 over 61 locks)."""
    lim = SHOT_LIMITS["tube_diff_cm"]
    rest_P, frame_P = np.asarray(rest_P, float), np.asarray(frame_P, float)
    if not len(rest_P) or rest_P.shape != frame_P.shape:
        raise ValueError("the rest and frame strand points must be the same points, and not none")
    pick = np.arange(0, len(rest_P), every)
    lock = np.asarray(lock_of_point)[pick]
    tris, lock_of_tri = np.asarray(tris), np.asarray(lock_of_tri)

    def p95(v):
        return float(np.percentile(v, 95)) if np.isfinite(v).all() else float("inf")
    all0, all1 = mesh_distance(rest_P[pick], rest_mesh_P, tris), mesh_distance(frame_P[pick], frame_mesh_P, tris)
    own0, own1 = np.full(len(pick), np.inf), np.full(len(pick), np.inf)
    for k in np.unique(lock):
        m, t = lock == k, tris[lock_of_tri == k]
        own0[m] = mesh_distance(rest_P[pick][m], rest_mesh_P, t)
        own1[m] = mesh_distance(frame_P[pick][m], frame_mesh_P, t)
    by_lock = {}
    for k in np.unique(np.asarray(lock_of_point)):
        m = lock == k
        if not m.any():
            by_lock[int(k)] = {"points": 0, "own_diff_cm": None, "pass": False}
            continue
        r, f = p95(own0[m]), p95(own1[m])
        by_lock[int(k)] = {"points": int(m.sum()), "rest_p95_cm": r, "frame_p95_cm": f, "own_diff_cm": f - r,
                           "pass": bool(abs(f - r) <= lim)}
    diff, own = p95(all1) - p95(all0), p95(own1) - p95(own0)
    return {"check": "shot_tube_follow", "points": int(len(pick)), "rest_p95_cm": p95(all0), "frame_p95_cm": p95(all1),
            "diff_cm": diff, "own_diff_cm": own, "limit": lim, "by_lock": by_lock,
            "pass": bool(abs(diff) <= lim and abs(own) <= lim and all(r["pass"] for r in by_lock.values()))}


def main():
    global SUITE, HIP, OUT, REF, FRESH
    SUITE, HIP, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
    REF = sys.argv[sys.argv.index("--ref") + 1] if "--ref" in sys.argv else None
    FRESH = "--fresh" in sys.argv
    global MESH_MODE
    MESH_MODE = sys.argv[sys.argv.index("--mesh") + 1] if "--mesh" in sys.argv else "carried"
    global EFFECTS
    EFFECTS = True if "--effects" in sys.argv else False if "--no-effects" in sys.argv else None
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
    # v0.3: the v0.2b checks measure the BASE groom (the stack's added effects off), with their limits unchanged; each
    # effect is measured on its own further down (effect_report). A stack doing only today's work changes nothing here
    data_full = ga.read_data(node)
    reasons = stack_reasons(data_full) if hasattr(data_full, "lock_stack") else []
    run_fx = bool(reasons) if EFFECTS is None else EFFECTS and hasattr(data_full, "lock_stack")
    if run_fx:
        ga.write_data(node, base_groom(data_full), "qc base groom")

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
              "mesh": "carried (MESH_CARRIED)" if carried else "modelled (pieces)",
              "stack": {"effect_checks": run_fx, "why": reasons,
                        "v02b_checks_on": "base groom (v0.2b's chain: added effects, Section off, Clump level 1)"
                        if run_fx else "the groom as it is"}}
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
    piece_of = {int(p.attribValue("lock_id")): _mesh_piece(p) for p in sg.prims()}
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
    t = time.time()
    fill = mesh_fill(pos, starts, counts, lock_of_strand, sg, face_samples(pg, per_piece=FILL_FACE_SAMPLES), unit_cm,
                     skip=drawn_ids)
    for r in locks:
        f = fill.get(r["lock_id"])
        if f:
            r.update({"inside": round(f["inside"], 4), "fill_w": round(f["fill_w"], 4),
                      "fill_d": round(f["fill_d"], 4), "reach_w": round(f["reach_w"], 4),
                      "inside_worst_ring": f["worst_inside"]})
    fl = [r for r in locks if "inside" in r]
    s["lock_inside_worst"] = min((r["inside"] for r in fl), default=1.0)
    s["lock_fill_w_low"] = min((r["fill_w"] for r in fl), default=1.0)
    s["lock_fill_w_high"] = max((r["fill_w"] for r in fl), default=1.0)
    s["lock_fill_d_low"] = min((r["fill_d"] for r in fl), default=1.0)
    s["lock_edge_reach_low"] = min((r["reach_w"] for r in fl), default=1.0)
    s["lock_fill_d_high"] = max((r["fill_d"] for r in fl), default=1.0)
    report["mesh_fill"] = {
        "locks_judged": len(fl), "locks_not_judged": sorted(r["name"] for r in locks
                                                            if "inside" not in r and not r.get("drawn")),
        "inside_p": [round(float(v), 3) for v in np.percentile([r["inside"] for r in fl], [5, 50])] if fl else [],
        "lowest_inside": [{"name": r["name"], "inside": r["inside"], "worst_ring": r["inside_worst_ring"]}
                          for r in sorted(fl, key=lambda r: r["inside"])[:8]],
        "fill_w_extremes": [{"name": r["name"], "fill_w": r["fill_w"]}
                            for r in sorted(fl, key=lambda r: abs(r["fill_w"] - 1), reverse=True)[:8]],
        "reach_w_lowest": [{"name": r["name"], "reach_w": r["reach_w"]}
                           for r in sorted(fl, key=lambda r: r["reach_w"])[:8]],
        "fill_d_extremes": [{"name": r["name"], "fill_d": r["fill_d"]}
                            for r in sorted(fl, key=lambda r: abs(r["fill_d"] - 1), reverse=True)[:8]]}
    log(f"mesh fill: {time.time() - t:.1f}s")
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
    if run_fx:
        t = time.time()
        made = node.node("MADE_MESH")
        fx_rep = effect_report(node, ga, hair, made, sg, unit_cm, report.get("ref"), data=data_full)
        if fx_rep:
            report["effects"] = fx_rep["effects"]
            report["effect_checks"] = fx_rep["checks"]
            checks += fx_rep["checks"]
        log(f"effects: {time.time() - t:.1f}s")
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
        if "judged" in c:            # v0.3 effect checks: their own table below
            continue
        lines.append(f"| {c['check']} | {c['value']:.3g} | {ref_txt(c)} "
                     f"| {c['limit']:.3g} | {'ok' if c['pass'] else '**FAIL**'} | {c['why']} |")
    if report.get("effect_checks"):
        lines += ["", "## Effects (v0.3: each effect against its own parameters; the checks above ran on the "
                  + report["stack"]["v02b_checks_on"] + ")", "",
                  "Why: " + ", ".join(report["stack"]["why"] or ["--effects"]), "",
                  "| check | value | limit | | what it measures |", "|---|---|---|---|---|"]
        for c in report["effect_checks"]:
            v = "-" if c["value"] is None else format(c["value"], ".3g")
            verdict = "not judged" if not c.get("judged", True) else "ok" if c["pass"] else "**FAIL**"
            lines.append(f"| {c['check']} | {v} | {c['limit']} | {verdict} | {c['why']} |")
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


def leave(code):
    """End the process with this exit code, at once. hython's normal exit can hang with Qt modules loaded, and
    os._exit on Windows lets Houdini import a module while it unloads, which crashes in PySide's import hook: exit code
    139 and "Segmentation fault" after a report that was complete."""
    sys.stdout.flush()
    sys.stderr.flush()
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.TerminateProcess(ctypes.c_void_p(k.GetCurrentProcess()), code)
    os._exit(code)


if __name__ == "__main__":
    leave(main())
