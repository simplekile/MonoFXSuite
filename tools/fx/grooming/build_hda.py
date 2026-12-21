"""
Build the MONO Grooming SOP HDA (`mono::grooming::0.1`) from code into `otls/mono_grooming.hdalc`.

    hython tools/fx/grooming/build_hda.py [output.hdalc]

The network follows the fixed processing order of docs/plans/grooming_v0_1.md:

  hair mesh -> pieces -> spine + measure -> lock ids from the JSON (root flip) -> settings -> frozen
  regions -> cache keys -> For-Each lock_id that grows and is not cached { region, hairgen, fit to the
  lock, clump, length, frizz, store } -> every growing lock from the cache -> display
  -> point deform by input 3 (optional) -> output

Partial cook: each lock's hair is cooked once per state of what it reads (`lock_keys`, a digest per
lock) and kept in grooming_adapter.LockCache. Hidden locks (eye off, group hidden, isolated out) do
not enter the loop. So an edit recooks the locks it changes, hiding cooks nothing and showing a lock
cooked before only merges it back.

Two outputs. 0 "Display": what the viewport draws (hidden and isolated-out locks left out, packed,
coloured, see-through out of focus, preview density). 1 "Groom": the groom itself, whatever the view:
every lock not excluded, full density, only the contract attributes, at rest or deformed while Shot
deform is on. It has its own keys and its own copy of the loop through the same cache, and cooks only
when something reads it (publish does).

Spine and measure (`spine_build`): a lock is cut into `spine_points` bands by the distance from its
root measured along the mesh surface (distancealonggeometry from the points nearest the scalp), not
by projecting onto a straight axis. Along-surface distance follows a strongly bent or folded ribbon,
so every band is one cross-section of the lock. The spine point of a band is the centroid of its
points; the cross-section is a 2D principal-axis fit of the band in the plane normal to the spine
(a parallel-transported frame, so it does not flip): width = extent along the major axis, thickness
= extent along the minor one (about 0 for a flat ribbon, which the fit handles the same way), twist =
angle of the major axis in that frame, unwrapped by pi from band to band. The spine is then resampled
to equal steps, which gives `curveu`.

Hair per lock (`fit_to_lock`): hairgen only scatters the roots on the lock's own region at the
lock's density, and the roots stay there; each strand joins the lock where its mesh is nearest the root
(`root_spread`), at the rank of the root's offset across the lock there, and leaves its root over a
length that grows with that offset (`root_converge`).

Only `hou`; no Houdini GUI needed. Indie licence -> .hdalc.
"""

from __future__ import annotations

import glob
import math
import os
import re
import sys

import hou

SUITE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if SUITE not in sys.path:
    sys.path.insert(0, SUITE)

from tools.fx.grooming import config  # noqa: E402
from tools.fx.grooming import effects_net  # noqa: E402
from tools.fx.grooming import strand_width  # noqa: E402
from tools.fx.grooming import usd_paths  # noqa: E402

DEFAULT_OUT = os.path.join(SUITE, "otls", "mono_grooming.hdalc")
ICON_SECTION = "IconImage.png"      # the embedded node icon (a PNG: the name keeps its extension)


def icon_spec(node_type, section: str = ICON_SECTION) -> str:
    """The icon of an HDA type as SideFX writes it: opdef:/<namespace>::<Category>/<name>::<version>?<section>."""
    _scope, ns, name, ver = node_type.nameComponents()
    cat = node_type.category().name()
    path = (f"{ns}::" if ns else "") + f"{cat}/{name}" + (f"::{ver}" if ver else "")
    return f"opdef:/{path}?{section}"

# ---------------------------------------------------------------------------
# VEX
# ---------------------------------------------------------------------------

VEX_SCALP_DIST = """// distance of each hair-mesh point to the scalp
f@scalpdist = nprimitives(1) > 0 ? xyzdist(1, @P) : @P.y;
"""

# The root of a lock is one END of its ribbon, found along the surface: from the point nearest the
# scalp go to the farthest point A, from A to the farthest point B; A and B are the two ends and the
# one nearer the scalp is the root. "Every point near the scalp" (the first rule) took whole ribbons
# lying on the scalp (Helen's hair_base) as root, so bands ran along the lock and a 4 cm ribbon
# measured 20 cm wide.

def _per_piece_pick(attrib: str, best: str, group: str) -> str:
    """Detail VEX: per piece, the point with the lowest/highest `attrib` goes to `group`."""
    better = "<" if best == "min" else ">"
    start = "1e30" if best == "min" else "-1e30"
    return f"""// per piece: the point with the {best} {attrib} -> group {group}
int np = npoints(0);
int npc = 0;
for (int i = 0; i < np; i++) npc = max(npc, point(0, "piece", i) + 1);
float bv[]; int bp[];
resize(bv, npc); resize(bp, npc);
for (int k = 0; k < npc; k++) {{ bv[k] = {start}; bp[k] = -1; }}
for (int i = 0; i < np; i++) {{
    int k = point(0, "piece", i);
    float v = point(0, "{attrib}", i);
    if (v < 0 && "{attrib}" != "scalpdist") continue;   // not reached by the distance pass
    if (v {better} bv[k]) {{ bv[k] = v; bp[k] = i; }}
}}
for (int k = 0; k < npc; k++) if (bp[k] >= 0) setpointgroup(0, "{group}", bp[k], 1);
"""


VEX_SEED_NEAREST = _per_piece_pick("scalpdist", "min", "s0")
VEX_END_A = _per_piece_pick("d0", "max", "end_a")

VEX_ROOT_END = """// per piece: B = farthest from A; the root end is whichever of A, B is nearer the scalp
int np = npoints(0);
int npc = 0;
for (int i = 0; i < np; i++) npc = max(npc, point(0, "piece", i) + 1);
float bd[]; int bb[], aa[];
resize(bd, npc); resize(bb, npc); resize(aa, npc);
for (int k = 0; k < npc; k++) { bd[k] = -1; bb[k] = -1; aa[k] = -1; }
for (int i = 0; i < np; i++) {
    int k = point(0, "piece", i);
    if (inpointgroup(0, "end_a", i)) aa[k] = i;
    float v = point(0, "dA", i);
    if (v > bd[k]) { bd[k] = v; bb[k] = i; }
}
for (int k = 0; k < npc; k++) {
    int a = aa[k], b = bb[k];
    if (a < 0 && b < 0) continue;
    float sa = a >= 0 ? point(0, "scalpdist", a) : 1e30;   // typed: point() is ambiguous inside '<'
    float sb = b >= 0 ? point(0, "scalpdist", b) : 1e30;
    int r = sb < sa ? b : a;
    setpointgroup(0, "root_end", r, 1);
}
"""

VEX_ROOT_SEEDS = """// root of every piece: its points within root_tolerance of the lock's length from the root end
int np = npoints(0);
int npc = 0;
for (int i = 0; i < np; i++) npc = max(npc, point(0, "piece", i) + 1);
float mx[];
resize(mx, npc);
for (int i = 0; i < np; i++) {
    int k = point(0, "piece", i);
    mx[k] = max(mx[k], point(0, "dR", i));
}
float tol = chf("../root_tolerance");
for (int i = 0; i < np; i++) {
    int k = point(0, "piece", i);
    float d = point(0, "dR", i);
    setpointgroup(0, "root", i, d >= 0 && d <= tol * mx[k] ? 1 : 0);
}
"""

VEX_MEASURE_SAMPLES = """// points spread evenly over each piece's faces, for spine_build's cross-sections: a band is fitted
// to the points inside it, and a low-res lock had ~5 (Helen hair_base_03: 254 mesh points, 48 bands),
// which measured 1.6 cm across a 4 cm cap and twisted its hair. At least measure_samples points per
// piece, by face area; dist comes from the faces. The mesh stays (spine_build reads its names).
int target = max(chi("../measure_samples"), 0);
if (target == 0) return;
int npr = nprimitives(0);
float area[]; int pcs[]; resize(area, npr); resize(pcs, npr);
float tot[];
for (int pr = 0; pr < npr; pr++) {
    area[pr] = primintrinsic(0, "measuredarea", pr);
    pcs[pr] = point(0, "piece", primpoint(0, pr, 0));
    if (pcs[pr] >= len(tot)) resize(tot, pcs[pr] + 1);
    tot[pcs[pr]] += area[pr];
}
for (int pr = 0; pr < npr; pr++) {
    if (tot[pcs[pr]] <= 0) continue;
    int k = int(ceil(target * area[pr] / tot[pcs[pr]]));
    for (int j = 0; j < k; j++) {
        vector uv = set(rand(set(pr, j, 0.17)), rand(set(pr, j, 0.71)), 0);
        vector p = primuv(0, "P", pr, uv);          // typed: untyped primuv() is ambiguous here
        float d = primuv(0, "dist", pr, uv);
        int pt = addpoint(0, p);
        setpointattrib(0, "piece", pt, pcs[pr]);
        setpointattrib(0, "dist", pt, d);
    }
}
"""

VEX_SPINE_BUILD = """// one spine per piece: band centroids by along-surface distance, cross-section fit per band
int N = max(chi("../spine_points"), 3);
int np = npoints(1);
int npc = 0;
for (int i = 0; i < np; i++) npc = max(npc, point(1, "piece", i) + 1);
float maxd[]; resize(maxd, npc);
vector rsum[]; resize(rsum, npc); int rcnt[]; resize(rcnt, npc);
vector csum[]; resize(csum, npc * N); int ccnt[]; resize(ccnt, npc * N);
int band[]; resize(band, np);
for (int i = 0; i < np; i++) {
    int k = point(1, "piece", i);
    maxd[k] = max(maxd[k], point(1, "dist", i));
}
for (int i = 0; i < np; i++) {
    int k = point(1, "piece", i);
    float d = point(1, "dist", i);
    vector p = point(1, "P", i);
    if (d <= 1e-9) { rsum[k] += p; rcnt[k] += 1; }
    int b = maxd[k] > 0 ? clamp(int(floor(d / maxd[k] * N)), 0, N - 1) : 0;
    band[i] = b;
    csum[k * N + b] += p; ccnt[k * N + b] += 1;
}
string names[]; resize(names, npc);
if (hasprimattrib(1, "name")) {
    for (int pr = 0; pr < nprimitives(1); pr++) {
        int k = point(1, "piece", primpoint(1, pr, 0));
        if (names[k] == "") names[k] = prim(1, "name", pr);
    }
}
// spine points: root centroid + N band centroids (empty bands interpolated)
int M = N + 1;
vector C[]; resize(C, npc * M);
for (int k = 0; k < npc; k++) {
    C[k * M] = rcnt[k] > 0 ? rsum[k] / rcnt[k] : csum[k * N] / max(ccnt[k * N], 1);
    for (int b = 0; b < N; b++) {
        if (ccnt[k * N + b] > 0) { C[k * M + b + 1] = csum[k * N + b] / ccnt[k * N + b]; continue; }
        int lo = b - 1, hi = b + 1;
        while (lo >= 0 && ccnt[k * N + lo] == 0) lo--;
        while (hi < N && ccnt[k * N + hi] == 0) hi++;
        vector a = lo >= 0 ? csum[k * N + lo] / ccnt[k * N + lo] : C[k * M];
        vector c = hi < N ? csum[k * N + hi] / ccnt[k * N + hi] : a;
        float t = (hi < N && hi != lo) ? float(b - lo) / float(hi - lo) : 0.0;
        C[k * M + b + 1] = lerp(a, c, t);
    }
}
// parallel-transported frame per spine point
vector T[], F1[], F2[]; resize(T, npc * M); resize(F1, npc * M); resize(F2, npc * M);
for (int k = 0; k < npc; k++) {
    for (int j = 0; j < M; j++) {
        vector t = C[k * M + min(j + 1, M - 1)] - C[k * M + max(j - 1, 0)];
        T[k * M + j] = length(t) > 1e-12 ? normalize(t) : {0, -1, 0};
    }
    vector t0 = T[k * M];
    vector n = cross(t0, abs(t0.y) < 0.9 ? {0, 1, 0} : {1, 0, 0});
    n = normalize(n);
    for (int j = 0; j < M; j++) {
        vector t = T[k * M + j];
        n = n - t * dot(n, t);
        n = length(n) > 1e-12 ? normalize(n) : normalize(cross(t, {1, 0, 0}));
        F1[k * M + j] = n;
        F2[k * M + j] = cross(t, n);
    }
}
// pass 2: 2D covariance of each band in its frame
float sxx[], syy[], sxy[]; resize(sxx, npc * M); resize(syy, npc * M); resize(sxy, npc * M);
for (int i = 0; i < np; i++) {
    int k = point(1, "piece", i);
    int j = k * M + band[i] + 1;
    vector dp = point(1, "P", i) - C[j];
    float x = dot(dp, F1[j]), y = dot(dp, F2[j]);
    sxx[j] += x * x; syy[j] += y * y; sxy[j] += x * y;
}
float TH[]; resize(TH, npc * M);
float AN[]; resize(AN, npc * M);     // each band's flatness (0 round, 1 flat): spine_smooth weights the axis by it
vector A[], B[]; resize(A, npc * M); resize(B, npc * M);
for (int k = 0; k < npc; k++) {
    for (int j = 1; j < M; j++) {
        int q = k * M + j;
        float th = 0.5 * atan2(2 * sxy[q], sxx[q] - syy[q]);
        // a round cross-section has no major axis: keep the previous band's angle there
        float aniso = sqrt(pow(sxx[q] - syy[q], 2) + 4 * sxy[q] * sxy[q]) / max(sxx[q] + syy[q], 1e-20);
        AN[q] = aniso;
        if (j > 1 && aniso < chf("../round_section")) th = TH[q - 1];
        if (j > 1) {
            float prev = TH[q - 1];
            while (th - prev > M_PI / 2) th -= M_PI;
            while (th - prev < -M_PI / 2) th += M_PI;
        }
        TH[q] = th;
    }
    TH[k * M] = TH[k * M + 1];
    AN[k * M] = AN[k * M + 1];
    for (int j = 0; j < M; j++) {
        int q = k * M + j;
        A[q] = cos(TH[q]) * F1[q] + sin(TH[q]) * F2[q];
        B[q] = cross(T[q], A[q]);
    }
}
// pass 3: extents along the major / minor axes
float amin[], amax[], bmin[], bmax[];
resize(amin, npc * M); resize(amax, npc * M); resize(bmin, npc * M); resize(bmax, npc * M);
for (int q = 0; q < npc * M; q++) { amin[q] = 1e30; amax[q] = -1e30; bmin[q] = 1e30; bmax[q] = -1e30; }
for (int i = 0; i < np; i++) {
    int k = point(1, "piece", i);
    int q = k * M + band[i] + 1;
    vector dp = point(1, "P", i) - C[q];
    float a = dot(dp, A[q]), b = dot(dp, B[q]);
    amin[q] = min(amin[q], a); amax[q] = max(amax[q], a);
    bmin[q] = min(bmin[q], b); bmax[q] = max(bmax[q], b);
}
for (int k = 0; k < npc; k++) {
    if (maxd[k] <= 0) continue;
    int pr = addprim(0, "polyline");
    float len = 0;
    for (int j = 0; j < M; j++) {
        int q = k * M + j;
        int qq = j == 0 ? q + 1 : q;   // the root takes the first band's cross-section
        int pt = addpoint(0, C[q]);
        addvertex(0, pr, pt);
        if (j > 0) len += distance(C[q], C[q - 1]);
        setpointattrib(0, "lock_width", pt, amax[qq] > amin[qq] ? amax[qq] - amin[qq] : 0.0);
        setpointattrib(0, "lock_thick", pt, bmax[qq] > bmin[qq] ? bmax[qq] - bmin[qq] : 0.0);
        setpointattrib(0, "lock_twist", pt, TH[q] - TH[k * M + 1]);
        setpointattrib(0, "lock_axis", pt, A[q]);
        setpointattrib(0, "lock_minor", pt, B[q]);
        setpointattrib(0, "lock_flat", pt, AN[qq]);
    }
    setprimattrib(0, "piece", pr, k);
    setprimattrib(0, "mesh_name", pr, names[k]);
    setprimattrib(0, "root", pr, C[k * M]);
    setprimattrib(0, "length", pr, len);
    setprimattrib(0, "direction", pr, normalize(C[k * M + M - 1] - C[k * M]));
}
"""

VEX_MESH_W = """// B7' (t100, the user: fix hair_base_03's tip): the mesh's width BY PLACE ALONG THE SPINE, mesh_w per spine point:
// the face samples (input 1, measure_samples) of the spine's piece, each at its nearest place on the spine, across
// the lock's width axis there, binned by the nearest spine point, extent per bin (empty bins take their neighbours'),
// blurred twice. lock_width is measured by bands of distance along the mesh from the root, and a cap's last bands
// take in its wide far edge: hair_base_03 read 2.82 cm at its tip where its faces span 1.4. fit_to_lock's tip ratio
// and strand_smooth read mesh_w (0: none, a drawn lock: they read lock_width).
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 2) return;
int k = i@piece;
float lo[], hi[]; resize(lo, n); resize(hi, n);
float tlo[], thi[]; resize(tlo, n); resize(thi, n);        // B7' item 14: through the thickness too
for (int i = 0; i < n; i++) { lo[i] = 1e30; hi[i] = -1e30; tlo[i] = 1e30; thi[i] = -1e30; }
int sm[] = expandpointgroup(1, "@piece=" + itoa(k));
foreach (int q; sm) {
    vector P = point(1, "P", q);
    int hp; vector huv;
    xyzdist(0, itoa(@primnum), P, hp, huv);
    if (hp < 0) continue;
    vector c = primuv(0, "P", @primnum, huv);
    vector t = normalize(primuv(0, "tangentu", @primnum, huv));
    vector a = primuv(0, "lock_axis", @primnum, huv);
    a = normalize(a - t * dot(a, t));
    vector m = cross(t, a);
    float d = dot(P - c, a), e = dot(P - c, m);
    int j = clamp(int(rint(huv.x * (n - 1))), 0, n - 1);
    lo[j] = min(lo[j], d); hi[j] = max(hi[j], d);
    tlo[j] = min(tlo[j], e); thi[j] = max(thi[j], e);
}
// the extents themselves (B7' item 14, the made mesh: the hair follows the mesh's real surface, off the smoothed spine
// on wide curved locks), filled and blurred as mesh_w: mesh_alo / _ahi across the width axis, mesh_mlo / _mhi
// through the thickness (lock_minor = tangent x axis), scene units
string ext[] = {"mesh_alo", "mesh_ahi", "mesh_mlo", "mesh_mhi"};
for (int q = 0; q < 4; q++) {
    float V[]; resize(V, n);
    int has[]; resize(has, n);
    for (int i = 0; i < n; i++) {
        has[i] = hi[i] >= lo[i];
        V[i] = q == 0 ? lo[i] : q == 1 ? hi[i] : q == 2 ? tlo[i] : thi[i];
    }
    for (int pass = 0; pass < 2; pass++)
        for (int i = 0; i < n; i++) {
            int j = pass == 0 ? i : n - 1 - i;
            int nb = pass == 0 ? j - 1 : j + 1;
            if (!has[j] && nb >= 0 && nb < n && has[nb]) { V[j] = V[nb]; has[j] = 1; }
        }
    for (int it = 0; it < 2; it++) {
        float Z[] = V;
        for (int i = 1; i < n - 1; i++) Z[i] = (V[i - 1] + 2 * V[i] + V[i + 1]) * 0.25;
        V = Z;
    }
    for (int i = 0; i < n; i++) setpointattrib(0, ext[q], pts[i], has[i] ? V[i] : 0.0);
}
float W[]; resize(W, n);
for (int i = 0; i < n; i++) W[i] = hi[i] >= lo[i] ? hi[i] - lo[i] : -1;
for (int pass = 0; pass < 2; pass++)
    for (int i = 0; i < n; i++) {
        int j = pass == 0 ? i : n - 1 - i;
        if (W[j] < 0) W[j] = pass == 0 ? (j > 0 ? W[j - 1] : -1) : (j < n - 1 ? W[j + 1] : -1);
    }
for (int it = 0; it < 2; it++) {
    float V[] = W;
    for (int i = 1; i < n - 1; i++) V[i] = (W[i - 1] + 2 * W[i] + W[i + 1]) * 0.25;
    W = V;
}
for (int i = 0; i < n; i++) setpointattrib(0, "mesh_w", pts[i], max(W[i], 0.0));
"""

VEX_SPINE_ATTRIBS = """// declare spine attributes so they exist even with no piece
addpointattrib(0, "lock_width", 0.0);
addpointattrib(0, "lock_thick", 0.0);
addpointattrib(0, "lock_twist", 0.0);
addpointattrib(0, "lock_axis", {0, 0, 0});
addpointattrib(0, "lock_minor", {0, 0, 0});
addpointattrib(0, "lock_flat", 1.0);
addprimattrib(0, "piece", 0);
addprimattrib(0, "mesh_name", "");
addprimattrib(0, "root", {0, 0, 0});
addprimattrib(0, "length", 0.0);
addprimattrib(0, "direction", {0, 0, 0});
"""

VEX_APPLY_SETTINGS = """// measured shape x settings: width_mult, thick_mult, + twist_add along the lock
int pr = pointprims(0, @ptnum)[0];
float u = f@curveu;
f@lock_width *= prim(0, "width_mult", pr);
f@lock_thick *= prim(0, "depth_mult", pr);
float add = prim(0, "twist_add", pr) * u;
f@lock_twist += add;
vector t = v@tangentu;
vector a = normalize(v@lock_axis - t * dot(v@lock_axis, t));
vector4 q = quaternion(add, t);
v@lock_axis = qrotate(q, a);
v@lock_minor = cross(t, v@lock_axis);
"""

VEX_ROOT_GAP = """// how far each lock's mesh root edge lies off the skin (root_gap0, scene units) and the move that puts
// it on the skin (root_gap_v0): its points in the first 3 % of the way from the root band (`dist`, what the
// spine's bands are measured by), the one nearest the skin; the same for the other end (root_gap1 / _v1, for root_flip). Helen's caps lying on other caps
// (hair_base_06-18) start 0.6-1.4 cm off the skin, and the strands rooted under them crossed the gap.
int pts[] = expandpointgroup(1, "@piece=" + itoa(i@piece));
float mx = 0;
foreach (int p; pts) mx = max(mx, point(1, "dist", p));
float g0 = 1e9, g1 = 1e9;
vector q0 = 0, q1 = 0;
foreach (int p; pts) {
    float r = point(1, "dist", p), d = point(1, "scalpdist", p);
    if (r <= 0.03 * mx && d < g0) { g0 = d; q0 = point(1, "P", p); }
    if (r >= 0.97 * mx && d < g1) { g1 = d; q1 = point(1, "P", p); }
}
f@root_gap0 = g0 < 1e8 ? g0 : 0; f@root_gap1 = g1 < 1e8 ? g1 : 0;
v@root_gap_v0 = 0; v@root_gap_v1 = 0;
int hp; vector uv;
if (g0 < 1e8 && nprimitives(2) > 0) { xyzdist(2, q0, hp, uv); v@root_gap_v0 = primuv(2, "P", hp, uv) - q0; }
if (g1 < 1e8 && nprimitives(2) > 0) { xyzdist(2, q1, hp, uv); v@root_gap_v1 = primuv(2, "P", hp, uv) - q1; }
"""

VEX_ROOT_SKIN = """// Root to skin (per-lock setting root_skin, cm): a lock whose root edge lies over ROOT_GAP_CM off the skin
// has the first root_skin of its spine bent down by the move that puts its root edge on the skin, fading
// along it, so its strands grow from the skin and blend into the mesh, as Hair Generate's guides do.
// A lock whose root already touches the skin is never changed (root_gap under the threshold).
f@root_bent = 0;
float uc = max(chf("../unit_cm"), 1e-6);
float L = f@root_skin / uc;
if (L <= 0 || f@root_gap * uc <= %(gap)s) return;
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 2) return;
vector P[]; foreach (int p; pts) { vector q = point(0, "P", p); append(P, q); }
vector v = v@root_gap_v;
vector B[] = P;
float s = 0;
for (int i = 0; i < n; i++) {
    if (i > 0) s += distance(P[i], P[i - 1]);
    B[i] = P[i] + v * (1 - smooth(0, L, s));
}
for (int i = 0; i < n; i++) {        // the bent start's tangent too (later nodes project on it)
    setpointattrib(0, "P", pts[i], B[i]);
    setpointattrib(0, "tangentu", pts[i], normalize(B[min(i + 1, n - 1)] - B[max(i - 1, 0)]));
}
f@root_bent = 1;
""" % {"gap": config.ROOT_GAP_CM}

VEX_SPINE_FLIP = """// root_flip (the user's per-lock "root end"): the root is the piece's other end. The spine is
// reversed in place: the bands were measured from the end Detect took, and seen from the other end they
// are the same cross-sections in reverse order. Measured from the new root: curveu, twist; the tangent
// turns round, so the minor axis (tangent x axis) does too. Detect still matches on the measured root
// (SPINES_RAW), so a flipped lock keeps its id and its flip through re-Detect.
f@root_gap = i@root_flip ? f@root_gap1 : f@root_gap0;     // the root end's gap off the skin (root_gap)
v@root_gap_v = i@root_flip ? v@root_gap_v1 : v@root_gap_v0;
if (i@root_flip == 0) return;
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 2) return;
vector P[], A[], TG[]; float W[], TK[], TW[], U[], MW[], AL[], AH[], ML[], MH[], CX[], CY[];
int has_mw = haspointattrib(0, "mesh_w");
int has_ext = haspointattrib(0, "mesh_alo");
int has_mc = haspointattrib(0, "meas_cx");      // a measured lock's section centre (v0.4 W1)
foreach (int p; pts) {
    float mw = has_mw ? point(0, "mesh_w", p) : 0.0; append(MW, mw);
    if (has_mc) { float cx = point(0, "meas_cx", p), cy = point(0, "meas_cy", p); append(CX, cx); append(CY, cy); }
    if (has_ext) {
        float v0 = point(0, "mesh_alo", p), v1 = point(0, "mesh_ahi", p), v2 = point(0, "mesh_mlo", p);
        float v3 = point(0, "mesh_mhi", p);
        append(AL, v0); append(AH, v1); append(ML, v2); append(MH, v3);
    }
    vector v = point(0, "P", p); append(P, v);
    vector a = point(0, "lock_axis", p); append(A, a);
    vector tg = point(0, "tangentu", p); append(TG, tg);
    float w = point(0, "lock_width", p); append(W, w);
    float tk = point(0, "lock_thick", p); append(TK, tk);
    float tw = point(0, "lock_twist", p); append(TW, tw);
    float u = point(0, "curveu", p); append(U, u);
}
for (int i = 0; i < n; i++) {
    int j = n - 1 - i, p = pts[i];
    setpointattrib(0, "P", p, P[j]);
    setpointattrib(0, "lock_width", p, W[j]);
    if (has_mw) setpointattrib(0, "mesh_w", p, MW[j]);
    if (has_ext) {                      // the minor axis is cross(-tangent, axis) now: through the thickness turns over
        setpointattrib(0, "mesh_alo", p, AL[j]); setpointattrib(0, "mesh_ahi", p, AH[j]);
        setpointattrib(0, "mesh_mlo", p, -MH[j]); setpointattrib(0, "mesh_mhi", p, -ML[j]);
    }
    if (has_mc) { setpointattrib(0, "meas_cx", p, CX[j]); setpointattrib(0, "meas_cy", p, -CY[j]); }
    setpointattrib(0, "lock_thick", p, TK[j]);
    setpointattrib(0, "lock_twist", p, TW[n - 1] - TW[j]);   // an angle around the reversed tangent
    setpointattrib(0, "curveu", p, 1 - U[j]);
    setpointattrib(0, "tangentu", p, -TG[j]);
    setpointattrib(0, "lock_axis", p, A[j]);
    setpointattrib(0, "lock_minor", p, normalize(cross(-TG[j], A[j])));
}
v@root = P[n - 1];
v@direction = normalize(P[0] - P[n - 1]);
"""

VEX_LOCK_SHOWN = """// what the display draws (shown) and what grows hair (grows): the lock's eye with its group's
// (visible, from groom_data), or exactly the isolated locks. Excluded locks keep their guide and mesh
// but grow no hair. Hidden locks are not cooked for display at all (the Groom output has its own keys).
int on = i@visible;
string iso = chs("../isolate_ids");
if (iso != "") on = find(split(iso), itoa(i@lock_id)) >= 0;
// the lock's display: its own (or its group's) Display, else the node's; lighter while playing with
// the shot deform like the node's (display_eff)
int m = i@row_display >= 0 ? i@row_display : chi("../display_eff");
if (chi("../playing") && chi("../deform_active") && chi("../play_display") > 0) m = min(m, chi("../play_display"));
i@disp = m;
i@shown = on;
i@grows = on && i@excluded == 0 && m >= 2;   // only preview and hair grow strands
"""

VEX_GUIDE_ROOT = """// guide root on the scalp
if (vertexprimindex(0, pointvertex(0, @ptnum)) == 0 && nprimitives(1) > 0) {
    int sp; vector suv;
    xyzdist(1, @P, sp, suv);
    @P = primuv(1, "P", sp, suv);
}
"""

VEX_SCALP_PROJECT = """// W2C note 36: a Catmull-Clark point back onto the scalp (input 1): closest point, its normal when the scalp has one
int pr; vector puv;
xyzdist(1, @P, pr, puv);
if (pr >= 0) {
    @P = primuv(1, "P", pr, puv);
    if (haspointattrib(1, "N") || hasvertexattrib(1, "N")) v@N = primuv(1, "N", pr, puv);
}
"""

VEX_SCALP_PROJECT_UV = """// W2C note 36: each vertex's uv from the scalp at its point, looked up a little inside its own polygon so a vertex on
// a uv seam takes its own side's uv (Catmull-Clark's interpolated uv kept where the scalp has none)
if (haspointattrib(1, "uv") || hasvertexattrib(1, "uv")) {
    int pr = vertexprim(0, @vtxnum);
    vector c = 0;
    int pts[] = primpoints(0, pr);
    foreach (int p; pts) c += point(0, "P", p);
    c /= max(len(pts), 1);
    vector q = lerp(point(0, "P", vertexpoint(0, @vtxnum)), c, 0.02);
    int sp; vector suv;
    xyzdist(1, q, sp, suv);
    if (sp >= 0) v@uv = primuv(1, "uv", sp, suv);
}
"""

VEX_REGION_POINTS = """// provisional point lock_owner (nearest root) for scalps not split yet; the frozen split is per prim.
// Hidden locks keep their region (hiding never changes another lock's hair); excluded ones take none.
i@lock_owner = -1;
if (npoints(1) == 0) {
    float best = 1e30;
    for (int pr = 0; pr < nprimitives(2); pr++) {
        int id = prim(2, "lock_id", pr);
        int ex = prim(2, "excluded", pr);
        if (id < 0 || ex) continue;
        float d = distance2(@P, point(2, "P", primpoint(2, pr, 0)));
        if (d < best) { best = d; i@lock_owner = id; }
    }
}
"""

VEX_REGION_PRIMS = """// prim lock_owners: the frozen split (Update regions: one frozen point per scalp prim, its centroid,
// by prim number, or the nearest centroid when the scalp changed), else the majority of the
// provisional point owners. Stacked locks share a prim: share = number of owners, density = their
// mean (each owner grows its density / share there, so the prim's strand count stays the same).
int own[];
float ow[], od[];
int nf = npoints(2);
if (nf > 0) {
    vector c = 0;
    int pp[] = primpoints(0, @primnum);
    foreach (int p; pp) c += point(0, "P", p);
    c /= max(len(pp), 1);
    int src = nearpoint(2, c);   // by position, never by prim number: a re-exported scalp may reorder
    own = point(2, "lock_owners", src);
    if (haspointattrib(2, "owner_dist")) f[]@owner_dist = point(2, "owner_dist", src);
    // note 49 Overlap: where an Overlap lock is an owner, how the prim's density is divided among its owners (by
    // effective influence); the frozen split carries owner_weight only while some lock is in Overlap, so without
    // one this prim has no owner_w and every owner takes density / share as before
    if (haspointattrib(2, "owner_weight")) {
        float none[];
        addprimattrib(0, "owner_w", none);
        ow = point(2, "owner_weight", src);
        setprimattrib(0, "owner_w", @primnum, ow);
    }
    // v0.4 Root area: what each owner's density is divided by (Share adds: 1), where the split says it; an older
    // scene's split has none and reads as before
    if (haspointattrib(2, "owner_div")) {
        float none[];
        addprimattrib(0, "owner_div", none);
        od = point(2, "owner_div", src);
        setprimattrib(0, "owner_div", @primnum, od);
    }
} else {
    int pts[] = primpoints(0, @primnum);
    int ids[], cnt[];
    foreach (int p; pts) {
        int o = point(0, "lock_owner", p);
        int at = find(ids, o);
        if (at < 0) { append(ids, o); append(cnt, 1); } else cnt[at] += 1;
    }
    int best = -1, bc = 0;
    for (int i = 0; i < len(ids); i++)
        if (cnt[i] > bc || (cnt[i] == bc && ids[i] < best)) { best = ids[i]; bc = cnt[i]; }
    if (best >= 0) append(own, best);
}
i[]@lock_owners = own;
i@lock_owner = len(own) > 0 ? own[0] : -1;
i@share = len(own);
float u = chf("../unit_cm");
f@area_cm2 = primintrinsic(0, "measuredarea", @primnum) * u * u;
float dsum = 0, wsum = 0;
int weighted = len(ow) == len(own) && len(own) > 0;
for (int k = 0; k < len(own); k++) {
    int sp = findattribval(1, "prim", "lock_id", own[k]);
    float wk = weighted ? ow[k] : 1.0;
    if (sp >= 0) dsum += wk * prim(1, "density", sp);
    wsum += wk;
}
f@density = len(own) > 0 ? dsum / max(wsum, 1e-9) : 0.0;
// v0.4 Root area: the prim grows each owner's density over its own divisor (Share adds: the owners' sum)
if (len(od) == len(own) && len(own) > 0) {
    float ds = 0;
    for (int k = 0; k < len(own); k++) {
        int sp = findattribval(1, "prim", "lock_id", own[k]);
        if (sp >= 0) ds += prim(1, "density", sp) / max(od[k], 1e-6);
    }
    f@density = ds;
}
// one number for the owner list: mask_read keeps each lock's skin points by a digest of the split
int oh = 7;
foreach (int o; own) oh = (oh * 31 + o + 1) % 16777213;
i@owners_h = oh;
"""

VEX_PREVIEW = """// expected strands at full count and the hair_preview density factor
float total = 0;
// density layers (v0.2a): a prim grows mask_dens there (strands / cm2: automatic x keep + the layers' density,
// over its owners; mask_read writes it with numpy: looked up here per owner and point it cost 45 ms an
// edit); no layer on = its density
int hasm = hasprimattrib(0, "mask_dens");
for (int pr = 0; pr < nprimitives(0); pr++) {
    float d = prim(0, "density", pr), a = prim(0, "area_cm2", pr);
    if (hasm) d = prim(0, "mask_dens", pr);
    total += d * a;
}
f@expected = total;
float f = clamp(chf("../preview_fraction"), 0.0, 1.0);
int cap = chi("../preview_max");
// capped: snapped down to a step of %(step)s^k, since the factor is in every lock's cache key and an exact
// cap / total changed with any density edit (grooming_adapter.preview_factor, the same rule)
if (total * f > cap && total > 0) {
    f = cap / total;
    if (f > 0) f = pow(%(step)s, ceil(log(f) / log(%(step)s) - 1e-6));
}
f@factor = chi("../display_eff") == 2 ? f : 1.0;   // display_eff: the display mode, lighter while playing
f@preview_factor = f;   // the locks a slider is dragging (preview_ids) grow at this, whatever the display
// (each lock's region fingerprint for the hair cache was summed here, 20 of this node's 26 ms on every stroke:
// now grooming_masks.region_keys, numpy, kept per split)
""" % {"step": config.PREVIEW_FACTOR_STEP}

VEX_SURFACE_KEYS = """// fingerprints of each piece's lookup cloud for the hair cache: per piece 9 floats (count, cloud
// position, ds, dt, position x a weight by point number)
int np = npoints(0);
int mx = -1;
for (int i = 0; i < np; i++) mx = max(mx, point(0, "piece", i));
float sk[]; resize(sk, (mx + 1) * 9);
for (int i = 0; i < np; i++) {
    int k = point(0, "piece", i) * 9;
    vector p = point(0, "P", i);
    float ds = point(0, "ds", i), dt = point(0, "dt", i);
    float wq = 1 + (i % 11) * 0.29;
    sk[k] += 1; sk[k + 1] += p.x; sk[k + 2] += p.y; sk[k + 3] += p.z; sk[k + 4] += ds; sk[k + 5] += dt;
    sk[k + 6] += p.x * wq; sk[k + 7] += p.y * wq; sk[k + 8] += p.z * wq;
}
f[]@surface_keys = sk;
"""

VEX_REGION_CUT = """// only this lock's region (the prims it owns alone or shares)
int id = prim(1, "lock_id", 0);
int k = find(i[]@lock_owners, id);
int bare = k < 0 && prim(1, "oval_only", 0) && prim(1, "oval_bare", 0);
if (bare) {
    // v0.4: a Spread 0 lock owning no prim (whorl_tag's oval_bare) keeps the prims whose centre lies within 1.5 x its
    // oval: hairgen needs skin to scatter its count on; root_pick lays the roots on region_frame's samples, which keep
    // only skin it may grow on (no Exclusive lock, its group). Without them it had no hair (Helen hair_base_07)
    vector oc = prim(1, "oval_c", 0), oa = prim(1, "oval_a", 0), ob = prim(1, "oval_b", 0);
    float osa = max(prim(1, "oval_sa", 0), 1e-9), osb = max(prim(1, "oval_sb", 0), 1e-9);
    vector d = primuv(0, "P", @primnum, {0.5, 0.5, 0}) - oc;
    float x = dot(d, oa) / osa, y = dot(d, ob) / osb, z = dot(d, normalize(cross(oa, ob))) / max(osa, osb);
    if (x * x + y * y + z * z > 2.25) removeprim(0, @primnum, 1);
}
else if (k < 0) removeprim(0, @primnum, 1);
// note 49 Overlap: share_w, what this lock's density is divided by on the prim (all weights / its own): 1 + 1 gives 2,
// 1 + 0.5 gives 1.5 to the first and 3 to the second. Only where the split carries weights (some lock in Overlap)
// or divisors (v0.4 Root area, owner_div: Share adds, 1); elsewhere the steps below divide by share, the number of
// owners
else if (hasprimattrib(0, "owner_w") || hasprimattrib(0, "owner_div")) {
    addprimattrib(0, "share_w", 0.0);
    float sw = i@share;
    float w[];
    if (hasprimattrib(0, "owner_w")) w = prim(0, "owner_w", @primnum);
    if (len(w) == len(i[]@lock_owners) && len(w) > 0) sw = sum(w) / max(w[k], 1e-6);
    float dv[];
    if (hasprimattrib(0, "owner_div")) dv = prim(0, "owner_div", @primnum);
    if (len(dv) == len(i[]@lock_owners) && len(dv) > 0) sw = dv[k];
    setprimattrib(0, "share_w", @primnum, sw);
}
"""

VEX_REGION_MESH = """// per scalp prim of SCALP_FINE: how far each lock's hair mesh (same group) lies from its centroid,
// for Update regions (owner_dist: how high each owner's mesh lies over the prim, "thin under floating mesh"); a drawn
// lock (no piece) by its spine and width. `region_mesh_ids` (hidden, set by update_regions with undo off): only these
// locks, "" every lock (a local update measures again only the locks whose mesh moved)
string only_s = chs("../region_mesh_ids");
int only[];
if (only_s != "") foreach (string t; split(only_s, " ")) append(only, atoi(t));
vector c = 0;
int pts[] = primpoints(0, @primnum);
foreach (int p; pts) c += point(0, "P", p);
c /= max(len(pts), 1);
string g = haspointattrib(0, "group") ? point(0, "group", pts[0]) : "";
int ids[]; float ds[];
for (int sp = 0; sp < nprimitives(2); sp++) {
    int lid = prim(2, "lock_id", sp);
    if (lid < 0) continue;
    if (only_s != "" && find(only, lid) < 0) continue;
    string lg = prim(2, "group", sp);
    if (g != "" && lg != g) continue;
    int hp; vector uv;
    float d;
    if (prim(2, "drawn", sp)) {
        // note 49: a drawn lock has no piece; its mesh is the card round its spine (made_mesh): the distance to the
        // spine less half the lock's width there (edit_wf: a handle's width), 0 inside
        d = xyzdist(2, itoa(sp), c, hp, uv);
        if (hp < 0) continue;
        float w = primuv(2, "lock_width", sp, uv);
        if (haspointattrib(2, "edit_wf")) w *= primuv(2, "edit_wf", sp, uv);
        d = max(d - 0.5 * w, 0.0);
    } else {
        // v0.4 W1: a measured lock's piece is `mesh_piece` (its spine has piece -1)
        int mpc = hasprimattrib(2, "mesh_piece") && prim(2, "measured", sp) ? prim(2, "mesh_piece", sp) : prim(2, "piece", sp);
        d = xyzdist(1, "@piece=" + itoa(mpc), c, hp, uv);
        if (hp < 0) continue;
    }
    append(ids, lid); append(ds, d);
}
i[]@mesh_lock = ids; f[]@mesh_dist = ds;
"""

START_SPAN = 0.3       # the lock's start whose cross-section a whorl lock's extra strands fill

JOIN_MAX_U = 0.8    # a strand joins its lock before this far along it, so it keeps some length

# v0.4: the samples region_frame lays over a Spread 0 lock's root oval (per root, bounds) and the relaxation steps
# root_pick spreads its roots over them with
OVAL_SAMPLES_PER_ROOT = 40
OVAL_SAMPLES_MIN = 400
OVAL_SAMPLES_MAX = 12000
OVAL_LLOYD_STEPS = 12

# A Spread 0 lock's root oval sampled on the skin: the samples the lock may grow at (`opts`), the skin each stands for
# (`opw`) and their area in cm2 (`acm`); opens the block `if (osa > 0 ...) {`, which the reader closes. Read by
# region_frame (the hair) and by oval_count (the count the panel and grooming-check expect), so the two cannot differ.
VEX_OVAL_SAMPLES = """    vector oc = prim(1, "oval_c", 0), oa = prim(1, "oval_a", 0), ob = prim(1, "oval_b", 0);
    float osa = prim(1, "oval_sa", 0), osb = prim(1, "oval_sb", 0);
    if (osa > 0 && osb > 0 && npoints(2) > 0) {
        vector on = normalize(cross(oa, ob));
        int me = prim(1, "lock_id", 0);
        int takes[] = detail(3, "root_area_exclusive_locks");
        string lg = prim(1, "group", 0);
        int hasg = haspointattrib(2, "group");
        int hasdiv = hasprimattrib(2, "owner_div");
        // the Exclusive locks' ovals (Spread 0, the frozen split's root_area_oval_frames): a Share lock's sample inside
        // one is not its own, even on a prim the rule gave it by its centre (cells ~0.16 cm against ovals 0.24 cm deep:
        // t154 W4, hair_bang_07 kept 9 roots in hair_bang_08's Exclusive oval, 6 once its whorl roots stayed on its oval)
        int tov[] = detail(3, "root_area_oval");
        float tfr[] = detail(3, "root_area_oval_frames");
        int tex[];
        if (find(takes, me) < 0)
            foreach (int tl; takes) { int at = find(tov, tl); if (tl != me && at >= 0 && len(tfr) >= (at + 1) * 11) append(tex, at * 11); }
        float est = max(1.0, dens * max(sf, 1e-6) * M_PI * osa * osb * u * u);
        float want = clamp(%(per)s * est, %(smin)s, %(smax)s);
        float h = sqrt(M_PI * osa * osb / want);
        int nx = int(ceil(osa / h)), ny = int(ceil(osb / h));
        vector opts[];
        float opw[];
        float acm = 0;
        for (int iy = -ny; iy <= ny; iy++) {
            for (int ix = -nx; ix <= nx; ix++) {
                float x = ix * h, y = iy * h;
                if ((x / osa) * (x / osa) + (y / osb) * (y / osb) > 1) continue;
                vector q = oc + oa * x + ob * y;
                int p; vector uv;
                xyzdist(2, q, p, uv);
                if (p < 0) continue;
                vector s = primuv(2, "P", p, uv), snn = normalize(prim_normal(2, p, uv.x, uv.y)), off = q - s;
                if (length(off - dot(off, snn) * snn) > 0.5 * h) continue;      // past the skin's edge
                vector d = s - oc;
                float ox = dot(d, oa) / osa, oy = dot(d, ob) / osb, oz = dot(d, on) / max(osa, osb);
                if (ox * ox + oy * oy + oz * oz > 1) continue;
                int own[] = prim(2, "lock_owners", p);
                int ok = find(own, me) >= 0;
                if (!ok) {
                    vector pc = primuv(2, "P", p, {0.5, 0.5, 0}) - oc;
                    float cx = dot(pc, oa) / osa, cy = dot(pc, ob) / osb, cz = dot(pc, on) / max(osa, osb);
                    ok = cx * cx + cy * cy + cz * cz > 1;           // a rim prim: the rule gave it by its centre
                    // held only by Exclusive locks with an oval: the part of the prim outside their ovals is free (the
                    // test against tex below drops what lies inside). Rejected whole, a lock under a partial cover lost
                    // the free part of its oval on their prims (t154 gui7, Helen drawn pair 0.3 cm apart: 78 roots
                    // where density x free area is 95)
                    int xo = len(own) > 0 && len(tex) > 0;
                    foreach (int o; own) if (find(takes, o) < 0 || find(tov, o) < 0) xo = 0;
                    if (xo) ok = 1;
                    else foreach (int o; own) if (find(takes, o) >= 0) ok = 0;   // an Exclusive lock holds it alone
                    if (ok && hasg && lg != "" && point(2, "group", primpoint(2, p, 0)) != lg) ok = 0;
                }
                foreach (int b; tex) {
                    vector ta = set(tfr[b + 3], tfr[b + 4], tfr[b + 5]), tb = set(tfr[b + 6], tfr[b + 7], tfr[b + 8]);
                    vector dt = s - set(tfr[b], tfr[b + 1], tfr[b + 2]);
                    float tx = dot(dt, ta) / tfr[b + 9], ty = dot(dt, tb) / tfr[b + 10];
                    float tz = dot(dt, normalize(cross(ta, tb))) / max(tfr[b + 9], tfr[b + 10]);
                    if (tx * tx + ty * ty + tz * tz <= 1) { ok = 0; break; }
                }
                if (!ok) continue;
                float wgt = 1.0 / max(abs(dot(snn, on)), 0.2);       // the skin's area under the sample
                // t168: what this lock's density is divided by on the prim (owner_div: stacked Exclusive locks divide
                // their shared oval), so a sample there stands for that share of its skin; 1 elsewhere, as before
                if (hasdiv) {
                    float dv[] = prim(2, "owner_div", p);
                    int at = find(own, me);
                    if (at >= 0 && len(dv) == len(own)) wgt /= max(dv[at], 1.0);
                }
                append(opts, s); append(opw, wgt);
                acm += wgt * h * h * u * u;
            }
        }
"""

VEX_REGION_FRAME = ("""// region frame: centroid, principal axes on the scalp, half extents
int n = npoints(0);
if (n == 0) return;
vector c = 0;
for (int i = 0; i < n; i++) c += point(0, "P", i);
c /= n;
vector nn = 0;
for (int pr = 0; pr < nprimitives(0); pr++) nn += prim_normal(0, pr, 0.5, 0.5);
nn = length(nn) > 1e-12 ? normalize(nn) : {0, 1, 0};
vector e1 = normalize(cross(nn, abs(nn.y) < 0.9 ? {0, 1, 0} : {1, 0, 0}));
vector e2 = cross(nn, e1);
float sxx = 0, syy = 0, sxy = 0;
for (int i = 0; i < n; i++) {
    vector d = point(0, "P", i) - c;
    float x = dot(d, e1), y = dot(d, e2);
    sxx += x * x; syy += y * y; sxy += x * y;
}
float th = 0.5 * atan2(2 * sxy, sxx - syy);
vector ra = cos(th) * e1 + sin(th) * e2;
vector rb = cross(nn, ra);
float ea = 0, eb = 0;
for (int i = 0; i < n; i++) {
    vector d = point(0, "P", i) - c;
    ea = max(ea, abs(dot(d, ra))); eb = max(eb, abs(dot(d, rb)));
}
v@rc = c; v@ra = ra; v@rb = rb; f@rea = ea; f@reb = eb;
// strands: density x the lock's share of the scalp. Note 49 (the user, 2026-12-04): the cross-section floor (at least
// density x the widest band, thickness >= 30 %% of the width) is gone; a lock whose skin is small for its root area
// gets a warning instead (root_cm2, logic.few_strands). section_cm2 stays as information.
float dens = prim(1, "density", 0);
float area = 0;
for (int pr = 0; pr < nprimitives(0); pr++) {
    float a = prim(0, "area_cm2", pr);   // typed: inside an int expression prim() would return int
    float sh = prim(0, "share", pr);
    if (hasprimattrib(0, "share_w")) sh = prim(0, "share_w", pr);   // note 49 Overlap: the lock's own divisor
    area += a / max(sh, 1.0);
}
int sp[] = primpoints(1, 0);
float w = 0, t = 0;
for (int i = 0; i < len(sp); i++) {
    w = max(w, point(1, "lock_width", sp[i]));
    t = max(t, point(1, "lock_thick", sp[i]));
}
float u = chf("../unit_cm");
float section = M_PI / 4 * (w * u) * (max(t, 0.3 * w) * u);
f@region_cm2 = area;
f@section_cm2 = section;
f@lock_density = area > 0 ? dens : 0.0;
f@lock_strands = dens * area;
// the lock's start: the strands that make its first stretch are only those rooted round its root (the
// footprint: note 49's root oval, Width x Depth at the root handle turned by the tilt (root_oval), laid on the
// skin round the root moved onto it; the others join it further along, where its mesh lies over them). A lock starting at a whorl
// (whorl_tag, a whorl tagged by hand: GroomData.whorls) shares that skin with every lock starting there, so it gets whorl_n extra
// strands rooted at the whorl, as many as the cross-section of its first %(span)s holds at the set
// density: Helen's ~12 crown caps share ~15 skin prims, and their first third was see-through.
int np = len(sp);
float w0 = 0, ws = 0, ts = 0;
for (int i = 0; i < np; i++) {
    float wi = point(1, "lock_width", sp[i]);
    if (i <= max(1, np / 10)) w0 = max(w0, wi);
    if (i <= max(1, int(np * %(span)s))) { ws = max(ws, wi); ts = max(ts, point(1, "lock_thick", sp[i])); }
}
vector rt = prim(1, "root", 0);
int rp; vector ruv;
xyzdist(0, rt, rp, ruv);
vector rc0 = rp >= 0 ? primuv(0, "P", rp, ruv) : rt;
// the root oval on the skin: its width axis laid in the skin's plane at the root (logic.root_oval); fp_r, its larger
// half, bounds the searches that still take a radius
vector sn = rp >= 0 ? normalize(prim_normal(0, rp, ruv.x, ruv.y)) : {0, 1, 0};
vector fa = prim(1, "fp_axis", 0);
fa = fa - sn * dot(fa, sn);
float fsa = 0.5 * max(prim(1, "fp_w", 0), 0.0), fsb = 0.5 * max(prim(1, "fp_d", 0), 0.0);
if (length(fa) < 1e-12) {
    fsa = fsb = max(fsa, fsb);
    fa = cross(sn, abs(sn.x) < 0.9 ? {1, 0, 0} : {0, 0, 1});
}
fa = normalize(fa);
float sstart = M_PI / 4 * (ws * u) * (max(ts, 0.3 * ws) * u);
v@fp_c = rc0; f@fp_r = max(fsa, fsb);
v@fp_a = fa; v@fp_b = cross(sn, fa); f@fp_sa = fsa; f@fp_sb = fsb;
f@root_cm2 = M_PI * fsa * fsb * u * u;
f@root_lift = distance(rt, rc0);           // how far the lock's root sits off the skin
int wh = prim(1, "whorl", 0);
float sf = prim(1, "strand_factor", 0);
// whorl_n extra strands at a whorl: whorl_fill x the cross-section of the first %(span)s at the density
// (Helen's crown at 0.3: densest 1 cm disc ~16 k roots, ~5,000 / cm2, as the approved v006).
f@whorl_n = wh ? rint(dens * sstart * sf * chf("../whorl_fill")) : 0;
f@own_n = max(1, rint(f@lock_strands * sf));
i@whorl = wh;
// v0.4 (the user, via lead 077, 2026-12-08): a lock whose roots stay in its root oval (oval_only, whorl_tag; Spread 0,
// not baked) has its roots laid on the oval itself, not per skin prim. Per prim, a rim prim whose centre lies outside
// the oval was not the lock's and got no root, and root_pick only pulled the roots outside inwards: holes inside the
// oval, roots piled on its rim (t154, Helen hair_base_22). Here: a grid of samples over the oval on the skin (as the
// rule reads it, logic._oval_z), each where the lock may grow: a prim it owns, or a rim prim (centre outside the oval)
// no Exclusive lock holds, in its group. Count = density x their area on the skin (oval_cm2); root_pick spreads the
// roots evenly over the samples (oval_pts, oval_pw: the skin area a sample stands for).
if (prim(1, "oval_only", 0)) {
""" + VEX_OVAL_SAMPLES + """        if (len(opts) > 0) {
            v[]@oval_pts = opts;
            f[]@oval_pw = opw;
            f@oval_cm2 = acm;
            f@lock_strands = dens * acm;
            f@own_n = max(1, rint(f@lock_strands * sf));
        }
        else {
            // no skin left on the oval (an Exclusive lock covers all of it, t154 fx2 Goat: A under B on the same
            // stroke): the lock grows nothing; root_pick removes hairgen's one strand
            i@oval_empty = 1;
            f@lock_strands = 0; f@own_n = 0; f@whorl_n = 0;
        }
    }
}
""") % {"span": START_SPAN, "umax": JOIN_MAX_U, "per": OVAL_SAMPLES_PER_ROOT, "smin": OVAL_SAMPLES_MIN,
        "smax": OVAL_SAMPLES_MAX}

# f@oval_cm2 per lock: the skin its roots may grow on inside its root oval (region_frame's samples, OVAL_COUNT_SAMPLES of
# them whatever the density, so the area stays the same under a density edit), -1 for a lock that is not held to its oval.
# Read by grooming_adapter.lock_infos only, never by the hair, and only when the split or a group changed (_oval_areas).
OVAL_COUNT_SAMPLES = 2000
VEX_OVAL_COUNT = """float u = chf("../unit_cm"), sf = 1.0, dens = prim(1, "density", @primnum);
f@oval_cm2 = -1;
if (prim(1, "oval_only", @primnum)) {
""" + re.sub(r'prim\(1, ("\w+"), 0\)', r"prim(1, \1, @primnum)", VEX_OVAL_SAMPLES % {
    "per": OVAL_SAMPLES_PER_ROOT, "smin": OVAL_COUNT_SAMPLES, "smax": OVAL_COUNT_SAMPLES}) + """        f@oval_cm2 = acm;
    }
}
"""

VEX_FP_OUT = r"""// note 49: outside a lock's root oval (region_frame's fp_*, on input g): what "distance to fp_c > fp_r" was
int fp_out(int g; vector p) {
    float sa = detail(g, "fp_sa"), sb = detail(g, "fp_sb");
    if (sa <= 0 || sb <= 0) return 1;
    vector c = detail(g, "fp_c"), fa = detail(g, "fp_a"), fb = detail(g, "fp_b");
    vector d = p - c;
    float x = dot(d, fa) / sa, y = dot(d, fb) / sb, z = dot(d, cross(fa, fb)) / max(sa, sb);   // logic._oval_z
    return x * x + y * y + z * z > 1;
}
"""

VEX_REGION_JOIN = """// per region prim, in parallel (inside region_frame's single thread these lookups cost 0.3 s on Helen):
// where along the lock the strands rooted on it join it (as root_place does: the footprint at the spine's
// nearest point, elsewhere at the pu of the lock's mesh nearest it), and `far_w`, how much of it lies under
// floating mesh. Where the lock's mesh lies over root_far_cm above the skin, its roots start the lock
// instead (root_pick), as the hand groom v006 does (8 %% of the density under Helen's floating caps, 2 %%
// under the fringe arches): a strand crossing the 1-2.5 cm gap was the spike / fuzz / standing strands
// (hair_base_08 / 11 / 17) and the fringe's fin. A soft falloff (ROOT_FAR_SOFT either side), not a hard cut,
// so a small mesh edit never flips a patch of skin at once. That skin is thin on purpose.
float u = chf("../unit_cm");
int fl = prim(1, "root_flip", 0);
float shw = i@share;
if (hasprimattrib(0, "share_w")) shw = prim(0, "share_w", @primnum);   // note 49 Overlap: the lock's own divisor
float a = f@area_cm2 / max(shw, 1.0);
vector c = primuv(0, "P", @primnum, {0.5, 0.5, 0});
float uj = 0, fw = 0;
if (!fp_out(0, c)) {
    int sq; vector suv;
    xyzdist(1, c, sq, suv);
    uj = clamp(suv.x, 0, %(umax)s);
} else {
    int hp; vector huv;
    float dm = xyzdist(2, "@piece=" + itoa(prim(1, "piece", 0)), c, hp, huv);
    if (hp >= 0) { float pu = primuv(2, "pu", hp, huv); uj = clamp(fl ? 1 - pu : pu, 0, %(umax)s); }
    else if (prim(1, "measured", 0)) {
        // v0.4 W1: a measured lock reads no mesh: its card is the spine and its width there (as region_mesh reads a
        // drawn lock), so skin far under it starts the lock as skin far under its modelled piece did
        int sq; vector suv;
        dm = max(xyzdist(1, c, sq, suv) - 0.5 * primuv(1, "lock_width", 0, suv), 0.0);
        uj = clamp(suv.x, 0, %(umax)s);
        hp = sq;
    }
    float fc = chf("../root_far_cm") / u;
    if (fc > 0 && hp >= 0) fw = smooth(fc * (1 - %(soft)s), fc * (1 + %(soft)s), dm);
}
f@join_u = uj; f@join_a = a; f@far_w = fw;
""" % {"umax": JOIN_MAX_U, "soft": config.ROOT_FAR_SOFT}

VEX_REGION_START = """// start_x extra strands (start extras), rooted round the lock's root ON TOP of its count, as many as its
// start needs. The lock's own roots stay where hairgen scattered them, at the set density over the whole
// region, and join the lock where its mesh lies over them (root_place): a lock lying along its region gets
// its hair along its length and its first stretch only from the roots round its root (Helen's caps and
// fringe: 11-20 % of their mesh's share in their first 3/10). The region's joins (region_join, stretched as
// root_spread does) are weighed against the mesh's area in the first 3/10 along the spine (mesh_su); the
// extras run the whole length. Moving a fixed share of the lock's own roots round its root instead (7e33860)
// left 60 % of Helen's roots there and the skin between thin.
int n = nprimitives(0);
float own = detail(0, "own_n"), wn = detail(0, "whorl_n");
float h3 = 0, ht = 0, tot = 0;
if (n > 0) {
    float ulo = 1, uhi = 0;
    for (int pr = 0; pr < n; pr++) { float uj = prim(0, "join_u", pr); ulo = min(ulo, uj); uhi = max(uhi, uj); }
    for (int pr = 0; pr < n; pr++) {
        float uj = prim(0, "join_u", pr), a = prim(0, "join_a", pr), fw = prim(0, "far_w", pr);
        float uu = uhi > ulo + 1e-6 ? fit(uj, ulo, uhi, 0, uhi) : 0.0;
        // the share under floating mesh starts the lock (root_pick): it runs the whole length
        h3 += a * ((1 - fw) * max(0, 0.3 - uu) + fw * 0.3); ht += a * ((1 - fw) * (1 - uu) + fw); tot += a;
    }
    h3 *= own / max(tot, 1e-9); ht *= own / max(tot, 1e-9);
}
h3 += 0.3 * wn; ht += wn;          // whorl strands run the whole length too
int fl = prim(1, "root_flip", 0);
float m3 = 0, mt = 0;
int mps[] = expandprimgroup(2, "@piece=" + itoa(prim(1, "piece", 0)));
foreach (int pr; mps) {
    float a = prim(2, "su_area", pr), su = prim(2, "su", pr);
    mt += a; if ((fl ? 1 - su : su) < 0.3) m3 += a;
}
float R = chf("../start_target") * (mt > 0 ? m3 / mt : 0.3);
float ex = R < 0.29 ? (R * ht - h3) / (0.3 - R) : own;
f@start_x = clamp(rint(ex), 0, 2 * own);
// v0.4: a lock whose roots stay in its root oval has its whole count laid over the oval (root_pick): no extras
vector ovs[] = detail(0, "oval_pts");
if (prim(1, "oval_only", 0) && len(ovs) > 0) f@start_x = 0;
"""

VEX_MESH_SU = """// each hair-mesh prim: where along its lock's spine it lies (SPINES_RAW, not flipped) and its area, for
// region_start's mesh share of the start (out of the loop: only the mesh changes it)
int sp = findattribval(1, "prim", "piece", i@piece);
f@su = 0; f@su_area = primintrinsic(0, "measuredarea", @primnum);
if (sp < 0) return;
int sq; vector suv;
xyzdist(1, itoa(sp), primuv(0, "P", @primnum, {0.5, 0.5, 0}), sq, suv);
f@su = suv.x;
"""

VEX_WHORL_TAG = """// i@whorl: the lock starts at a whorl (a whorl tagged by hand, GroomData.whorls); v@whorl_c its centre
// (the mean of its locks' roots on the skin, grooming_root_area.whorl_centres)
i@whorl = 0; v@whorl_c = 0;
int ids[] = detail(1, "whorl_locks");
float cs[] = detail(1, "whorl_centres");
int k = find(ids, i@lock_id);
if (k >= 0) { i@whorl = 1; v@whorl_c = set(cs[k * 3], cs[k * 3 + 1], cs[k * 3 + 2]); }
// v0.4 Root area: i@oval_only, the lock's root area is its root oval alone (Spread 0, grooming_root_area.ATTR_OVAL):
// root_pick keeps every root of it inside the oval. Only on a split that lists such locks (an older scene's has none,
// and its spines stay as they were)
// with the oval the rule split it by (root_area_oval_frames: root on the skin, a, b, sa, sb), not the footprint
// region_frame lays from the region (up to 3 mm and 10 degrees apart, t154 W4)
if (hasdetailattrib(1, "root_area_oval")) {
    int ov[] = detail(1, "root_area_oval");
    float fr[] = detail(1, "root_area_oval_frames");
    int at = find(ov, i@lock_id);
    setprimattrib(0, "oval_only", @primnum, at >= 0 && len(fr) >= (at + 1) * 11);
    if (at >= 0 && len(fr) >= (at + 1) * 11) {
        int b = at * 11;
        setprimattrib(0, "oval_c", @primnum, set(fr[b], fr[b + 1], fr[b + 2]));
        setprimattrib(0, "oval_a", @primnum, set(fr[b + 3], fr[b + 4], fr[b + 5]));
        setprimattrib(0, "oval_b", @primnum, set(fr[b + 6], fr[b + 7], fr[b + 8]));
        setprimattrib(0, "oval_sa", @primnum, fr[b + 9]);
        setprimattrib(0, "oval_sb", @primnum, fr[b + 10]);
        // what region_frame reads round the oval besides the lock's own skin: per prim whether this lock owns it and
        // its Exclusive owners (a rim prim is free unless an Exclusive lock holds it; Share owners never decide
        // anything here). One number, in the lock's cache key, so an Exclusive neighbour taking the rim recooks this
        // lock and a Share lock moving over it does not: Share adds, its hair is the same (t160, 077's addition: a
        // root drag of a Spread 0 Share lock recooked every lock whose oval it crossed)
        int tk[] = detail(1, "root_area_exclusive_locks");
        float rr = 1.6 * max(fr[b + 9], fr[b + 10]);
        int near[] = pcfind(1, "P", set(fr[b], fr[b + 1], fr[b + 2]), rr, 100000);
        int hsh = 17, mine = 0;
        foreach (int q; near) {
            int own[] = point(1, "lock_owners", q);
            int me = find(own, i@lock_id) >= 0;
            hsh = (hsh * 31 + q * 2 + me + 1) % 16777213;
            foreach (int o; own) if (find(tk, o) >= 0) hsh = (hsh * 31 + o + 3) % 16777213;
            if (me) mine = 1;
        }
        // t169e (the lead's review, item 2): region_frame drops the samples inside every Exclusive lock's oval by the
        // oval's frame, which owners alone do not show: a nudge of a neighbour's oval that moved no prim's owner kept
        // this lock's key and its old roots (Helen hair_base_13 Share by hair_base_12: 66 strands, regrown 99). So the
        // frames of the Exclusive ovals that can reach this one are in the number too
        foreach (int o; tk) {
            int at2 = find(ov, o);
            if (o == i@lock_id || at2 < 0 || len(fr) < (at2 + 1) * 11) continue;
            int c = at2 * 11;
            if (distance(set(fr[c], fr[c + 1], fr[c + 2]), set(fr[b], fr[b + 1], fr[b + 2]))
                > rr + 1.6 * max(fr[c + 9], fr[c + 10])) continue;
            for (int k = 0; k < 11; k++) {
                int qv = int(rint(fr[c + k] * 100000.0)) % 16777213;
                if (qv < 0) qv += 16777213;
                hsh = (hsh * 31 + qv) % 16777213;
            }
        }
        setprimattrib(0, "oval_ctx", @primnum, hsh);
        // a lock that owns no prim (an Exclusive lock took every one: their centres lie in its oval, t154 fx2, Helen
        // hair_base_07 under hair_base_10) still grows on the rest of its oval: region_cut keeps the prims round it
        setprimattrib(0, "oval_bare", @primnum, !mine);
    }
}
// t168 (the lead, for the user, 2026-12-09): f[]@take_ex, the root ovals (11 floats each) of the Exclusive locks of
// this lock's group when it is not Exclusive itself; the loop's take_keep drops every root of it inside one (scattered,
// start, far, whorl, layer roots), so an edge prim partly in the oval, or a start disc on the whole skin, lets none in.
// Only on a split that lists them; in the lock's key only when not empty (cook_lock_keys)
if (hasdetailattrib(1, "root_area_exclusive_frames")) {
    int tk[] = detail(1, "root_area_exclusive_locks");
    float tf[] = detail(1, "root_area_exclusive_frames");
    float ex[];
    if (find(tk, i@lock_id) < 0 && len(tf) >= len(tk) * 11) {
        string g = prim(0, "group", @primnum);
        for (int j = 0; j < len(tk); j++) {
            int q = findattribval(0, "prim", "lock_id", tk[j]);
            if (q < 0) continue;
            string gq = prim(0, "group", q);
            if (gq != g) continue;
            for (int c = 0; c < 11; c++) append(ex, tf[j * 11 + c]);
        }
    }
    setprimattrib(0, "take_ex", @primnum, ex);
}
"""

VEX_TAKE_KEEP = """// t168: a root of a lock that is not Exclusive inside an Exclusive lock's root oval of its group (whorl_tag's take_ex)
// goes: the lock keeps the skin outside, its count follows it. Judged where the root ends up (root_at), as the rule's
// oval reads skin (logic.oval_distance with the depth through the skin)
if (!hasprimattrib(1, "take_ex")) return;
float ex[] = prim(1, "take_ex", 0);
vector r = v@root_at;
for (int b = 0; b + 10 < len(ex); b += 11) {
    vector c = set(ex[b], ex[b + 1], ex[b + 2]), a = set(ex[b + 3], ex[b + 4], ex[b + 5]), o = set(ex[b + 6], ex[b + 7], ex[b + 8]);
    float sa = max(ex[b + 9], 1e-9), sb = max(ex[b + 10], 1e-9);
    vector d = r - c;
    float x = dot(d, a) / sa, y = dot(d, o) / sb, z = dot(d, normalize(cross(a, o))) / max(sa, sb);
    if (x * x + y * y + z * z <= 1) { removeprim(0, @primnum, 1); return; }
}
"""

VEX_REGION_DENSITY = """// the lock's density (with the cross-section floor), divided where it shares the scalp
int prs[] = pointprims(0, @ptnum);
float s = 0;
int hw = hasprimattrib(0, "share_w");   // note 49 Overlap: the lock's own divisor where weights split the prim
foreach (int pr; prs) {
    float sh = prim(0, "share", pr);
    if (hw) sh = prim(0, "share_w", pr);
    s += sh;
}
s = len(prs) > 0 ? s / len(prs) : 1.0;
f@density = detail(0, "lock_density") / max(s, 1.0);
"""

VEX_MASK_SKIN = """// density layers (v0.2a), only for a lock a layer covers (lock_keys: mask_set >= 0). The lock's region
// with what the layers say there (mask_read's mask_keep_<k> / mask_add_<k> of the lock's scope set):
//   mask_keep  how much of the automatic groom stays (the product of 1 - mask x opacity over the density
//              layers): mask_thin keeps each automatic root by that chance where the root ends up
//   density    the density the layers ask of THIS lock there, strands / cm2 (mask_add, a vertex attribute:
//              each layer's D already divided among the locks it is shared by on that prim; the points here
//              are unshared, one vertex each): what the second scatter (hairgen_layers) spreads its roots by;
//              their number is lock_keys' mask_add_n. So where a layer covers the skin in full the roots are
//              the layer's alone, at its D, also when D is over the lock's own Density; elsewhere:
//              automatic x keep + the layers' density.
// The automatic groom itself (region_frame ... root_place) never reads a layer: with none it is v0.1's.
int k = prim(1, "mask_set", 0);
float keep = 1, add = 0;
if (k >= 0) {
    keep = point(0, sprintf("mask_keep_%d", k), @ptnum);
    add = vertex(0, sprintf("mask_add_%d", k), pointvertex(0, @ptnum));
}
f@mask_keep = keep;
f@density = add;
"""

VEX_MASK_TAG = """// the layers' own roots: never thinned (mask_thin), never relocated (they come after root_pick), and
// numbered past the automatic roots
i@mask_root = 1;
i@id = i@id + %(stride)d;
""" % {"stride": 10000000}

THIN_ORDER_MAX = 60000    # roots of one kind in a lock put in an even order: past this, see below
THIN_ORDER_BITS = 10      # halvings: thin_u in steps of 1 / 1024
THIN_ORDER_WINDOW = 10    # a root's partner is looked for among the next roots along the curve ...
THIN_ORDER_EXACT = 64     # ... and among all of them once a half holds no more than this
THIN_ORDER_NEAR = 24      # ... and which of a pair goes first is judged against the last roots that went first
THIN_ORDER_SMALL = 400    # a lock's start grid of no more roots than this: a farthest-point order instead

VEX_THIN_ORDER = """// density mask: the order in which a lock's automatic roots go when a mask thins them (f@thin_u, 0..1: a root
// stays while thin_u < keep; mask_thin). Part of the automatic roots (kept with them in the cache once a layer
// first covers the lock): it does not read the mask, so only a lock's first stroke pays for it, and a small
// change of the mask moves no root.
// Start roots (a sunflower round the lock's root, the places off the region left out; by where they start) and
// scattered roots (by where hairgen put them) are each ordered by PAIRING: every root is paired with the
// nearest root not yet paired, one of the pair goes to the first half and the other to the second, and each
// half is paired again, %(bits)d times; a root's halves, first to last, are the binary digits of thin_u. The
// roots are first sorted along a Z-order curve, and a partner is looked for among the next %(window)d along it
// (the halves stay in that order), among all of them once a half holds %(exact)d or fewer: every root against
// every other cost 13 s on Helen's cold cook, and the window alone parted a lock's small start grid badly
// (27 roots on 0.6 mm, thinned to 7: clumped share +0.07). So any
// share is kept LOCALLY (of two neighbours one stays at a keep of 0.5, whatever the density there and however
// near the edge), and the nearest roots are the first to be parted. Of a pair, the root farther from the roots
// already in the first half goes there: taken in turn, a start grid of 163 roots thinned to a quarter read
// as clumped (+0.15 to +0.19).
// Whorl roots are a whole sunflower: their number with its bits reversed (0, 1/2, 1/4, 3/4, ...) does the same.
// More roots of a kind than the limit: start roots keep the bit-reversed number, scattered roots -1 (mask_thin
// dithers those by their place).
// Tried and dropped: a farthest-point order (even in SPACE, not a share: the rim of a set comes first, a
// patch inside a start grid kept 0.8 of the share, stacked skin 1.17, floating mesh 0.56; with distances in
// the roots' own spacing the rim still came first).
// A small start grid (%(small)d roots or fewer: a disc of a millimetre or two, several times denser than the
// rest of the lock, so what is left of it must stand as evenly as it can or it reads as a bunch) is put in a
// farthest-point order instead: each next root the one farthest from all before it. A grid that small is
// thinned as a whole, so the rim coming first does not matter.
void farthest(int idx[]; vector pos[]) {
    int m = len(idx);
    float d[]; resize(d, m);
    for (int i = 0; i < m; i++) d[i] = 1e30;
    int cur = 0;
    for (int r = 0; r < m; r++) {
        setprimattrib(0, "thin_u", idx[cur], (r + 0.5) / m);
        vector c = pos[cur];
        d[cur] = -1;
        int best = 0; float bd = -2;
        for (int i = 0; i < m; i++) {
            float x = min(d[i], length2(pos[i] - c));
            d[i] = x;
            if (x > bd) { bd = x; best = i; }
        }
        cur = best;
    }
}
void order(int idx[]; vector pos[]) {
    int m = len(idx);
    if (m < 2 || m > %(max)d) return;
    int ord[]; resize(ord, m);
    int code[]; resize(code, m);
    // along a Z-order curve: 10 bits an axis of the place inside the bounding box, interleaved
    vector lo = pos[0], hi = pos[0];
    for (int i = 1; i < m; i++) { lo = min(lo, pos[i]); hi = max(hi, pos[i]); }
    float size = max(max(hi.x - lo.x, hi.y - lo.y), max(hi.z - lo.z, 1e-9));
    int key[]; resize(key, m);
    for (int i = 0; i < m; i++) {
        vector q = (pos[i] - lo) / size * 1023.0;
        int qx = int(q.x), qy = int(q.y), qz = int(q.z), z = 0, w = 1;
        for (int b = 0; b < 10; b++) {
            z += w * (qx %% 2) + 2 * w * (qy %% 2) + 4 * w * (qz %% 2);
            qx /= 2; qy /= 2; qz /= 2; w *= 8;
        }
        key[i] = z;
        code[i] = 0;
    }
    ord = argsort(key);
    int rs[] = array(0);
    int re[] = array(m);
    int flip = 0;
    for (int level = 0; level < %(bits)d; level++) {
        int nrs[]; int nre[];
        int nord[] = ord;
        int nr = len(rs);
        for (int r = 0; r < nr; r++) {
            int a = rs[r], n = re[r] - rs[r];
            int used[]; resize(used, n);
            float px[]; resize(px, n); float py[]; resize(py, n); float pz[]; resize(pz, n);
            for (int x = 0; x < n; x++) {
                used[x] = 0;
                vector q = pos[ord[a + x]];
                px[x] = q.x; py[x] = q.y; pz[x] = q.z;
            }
            int reach = n <= %(exact)d ? n : %(window)d;
            int early[]; int late[];
            float ex[]; float ey[]; float ez[];
            for (int x = 0; x < n; x++) {
                if (used[x]) continue;
                used[x] = 1;
                int i = ord[a + x];
                float cx = px[x], cy = py[x], cz = pz[x];
                int by = -1; float bd = 1e30;
                int last = min(n, x + 1 + reach);
                for (int y = x + 1; y < last; y++) {
                    if (used[y]) continue;
                    float dx = px[y] - cx, dy = py[y] - cy, dz = pz[y] - cz;
                    float d = dx * dx + dy * dy + dz * dz;
                    if (d < bd) { bd = d; by = y; }
                }
                if (by < 0) {
                    if (flip %% 2) append(late, i);
                    else { append(early, i); append(ex, cx); append(ey, cy); append(ez, cz); }
                } else {
                    // of the pair, the one farther from the roots already in the first half goes there
                    used[by] = 1;
                    int j = ord[a + by];
                    float jx = px[by], jy = py[by], jz = pz[by];
                    float di = 1e30, dj = 1e30;
                    int ne0 = len(early);
                    for (int e = max(0, ne0 - min(reach, %(near)d)); e < ne0; e++) {
                        float ax = ex[e] - cx, ay = ey[e] - cy, az = ez[e] - cz;
                        di = min(di, ax * ax + ay * ay + az * az);
                        ax = ex[e] - jx; ay = ey[e] - jy; az = ez[e] - jz;
                        dj = min(dj, ax * ax + ay * ay + az * az);
                    }
                    int first = ne0 == 0 ? flip %% 2 : (dj > di);
                    if (first) { append(early, j); append(late, i); append(ex, jx); append(ey, jy); append(ez, jz); }
                    else { append(early, i); append(late, j); append(ex, cx); append(ey, cy); append(ez, cz); }
                }
                flip++;
            }
            int ne = len(early), nl = len(late);
            for (int x = 0; x < ne; x++) { nord[a + x] = early[x]; code[early[x]] = code[early[x]] * 2; }
            for (int x = 0; x < nl; x++) { nord[a + ne + x] = late[x]; code[late[x]] = code[late[x]] * 2 + 1; }
            if (ne > 0) { append(nrs, a); append(nre, a + ne); }
            if (nl > 0) { append(nrs, a + ne); append(nre, a + ne + nl); }
        }
        ord = nord; rs = nrs; re = nre;
    }
    float top = pow(2.0, %(bits)d);
    for (int i = 0; i < m; i++) setprimattrib(0, "thin_u", idx[i], (code[i] + 0.5) / top);
}
int n = nprimitives(0);
int idx[]; vector pos[]; int sidx[]; vector spos[];
for (int pr = 0; pr < n; pr++) {
    int st = prim(0, "start_root", pr), wh = prim(0, "whorl_root", pr);
    if (!st) {
        setprimattrib(0, "thin_u", pr, -1.0);
        vector q = point(0, "P", primpoint(0, pr, 0));
        append(sidx, pr); append(spos, q);
        continue;
    }
    float fk = prim(0, "start_k", pr);
    int k = int(fk), r = 0;
    for (int b = 0; b < 20; b++) { r = r * 2 + (k %% 2); k /= 2; }      // (VEX has no shift operators)
    setprimattrib(0, "thin_u", pr, (r + 0.5) / 1048576.0);
    if (!wh) { append(idx, pr); vector q = prim(0, "start_pos", pr); append(pos, q); }
}
if (len(idx) >= 3 && len(idx) <= %(small)d) farthest(idx, pos); else order(idx, pos);
order(sidx, spos);
""" % {"max": THIN_ORDER_MAX, "bits": THIN_ORDER_BITS, "window": THIN_ORDER_WINDOW,
       "exact": THIN_ORDER_EXACT, "near": THIN_ORDER_NEAR, "small": THIN_ORDER_SMALL}

MASK_APART = 0.45         # a layer's root stands at least this share of the root spacing asked there from a kept automatic root

VEX_APART_CLOUD = """// density mask: the automatic roots that stayed, as points where they landed (group auto_at), for mask_apart's
// lookup; and the lock's roots / cm2 (apart_ld).
int n = nprimitives(0);
for (int pr = 0; pr < n; pr++) {
    int mr = prim(0, "mask_root", pr);
    if (mr) continue;
    vector q = prim(0, "root_at", pr);
    int pt = addpoint(0, q);
    setpointgroup(0, "auto_at", pt, 1);
}
setdetailattrib(0, "apart_ld", max(detail(1, "lock_density") * prim(2, "strand_factor", 0), 1e-6));
float sf = prim(2, "strand_factor", 0);
setdetailattrib(0, "apart_sf", sf);
"""

VEX_MASK_APART = """// density mask, partial coverage (a soft brush edge, an opacity under 1): the lock holds automatic roots that
// stayed AND the layers' own roots, two scatters that know nothing of each other, so a layer root could lie
// right beside an automatic one (clumped share +0.06 to +0.16 on ordinary skin at opacity 0.25-0.75). Each
// layer root nearer than %(apart)s of the root spacing there (the kept automatic roots round it, counted, and
// the layers' own density) to a kept automatic root is moved straight
// away from it to that distance, on the skin (up to six times: the move may bring it near another). Automatic
// roots never move, the count does not change, and skin a layer covers in full has no automatic root to move
// from. The nearest automatic root comes from a point lookup (apart_cloud): every layer root against every
// automatic one in a loop cost a stroke 0.1 s a lock.
if (!i@mask_root) return;
if (npointsgroup(2, "auto_at") == 0) return;
vector p = v@root_at;
int rp; vector ruv;
xyzdist(1, p, rp, ruv);
if (rp < 0) return;
float keep = primuv(1, "mask_keep", rp, ruv), add = primuv(1, "density", rp, ruv);
if (keep <= 0) return;
float uc = max(chf("../unit_cm"), 1e-6);
float ld = detail(2, "apart_ld");                       // the lock's roots / cm2 (x the strand factor)
float sf = detail(2, "apart_sf");
float share = prim(1, "share", rp);                     // the lock's part of that skin (add is already divided)
if (hasprimattrib(1, "share_w")) share = prim(1, "share_w", rp);   // note 49 Overlap: its own divisor
// The automatic roots really kept round this place, roots / cm2: the 8 nearest over the disc they span. The
// lock's set density x keep says too much where the tool left the skin thin (under floating mesh the automatic
// roots start the lock: Helen's hair_base_21 holds 26 / cm2 where 150 are set), and the distance came out under
// what reads as bunched (0.037 cm where the roots asked there stand 0.14 cm apart: clumped share +0.14).
float set_dens = max(ld * keep / max(share, 1.0), 1e-6);
float rmax = 3.0 / sqrt(set_dens) / uc;
int near[] = nearpoints(2, "auto_at", p, rmax, 8);
if (len(near) == 0) return;                             // no automatic root within three spacings: nothing to move from
vector far = point(2, "P", near[-1]);
float rr = len(near) == 8 ? max(distance(p, far), 1e-9) : rmax;
float kept = len(near) / (3.14159265 * rr * rr * uc * uc);
float rmin = %(apart)s / sqrt(max(kept + add * sf, ld * 0.05)) / uc;
int moved = 0;
for (int pass = 0; pass < 6; pass++) {
    int b = nearpoint(2, "auto_at", p, rmin);
    if (b < 0) break;
    vector a = point(2, "P", b);
    vector dir = p - a;
    if (length2(dir) < 1e-16) dir = cross(primuv(1, "N", rp, ruv), set(0.3, 1, 0.7));
    p = a + normalize(dir) * rmin;
    xyzdist(1, p, rp, ruv);
    p = primuv(1, "P", rp, ruv);
    moved = 1;
}
if (moved) v@root_at = p;
""" % {"apart": MASK_APART}

VEX_MASK_THIN = """// density mask: an automatic root stays where keep (mask_skin) says so at the place it ends up
// (root_place's root_at: a root the tool moved to the lock's start or to a whorl is judged where it landed),
// so skin whose mask is painted in full holds none of them, wherever they were scattered.
// Each root has a threshold of its own, kept when threshold < keep: thin_u, its place in an even order of the
// lock's roots of its kind (thin_order), not a random number, so that a keep of 0.5 leaves an even half
// (Multiply 0.5 thinned at random left the start grids in bunches: clumped share 0.014 -> 0.616 on the top of
// the head). (A root's number in hairgen's scatter does not do: the scatter numbers its points patch by
// patch, and a keep of 0.5 left 0.35 of the roots on one skin and 1.85 on another.) Only a scattered root of
// a lock with more of them than thin_order sorts (thin_u -1) takes an ordered dither of its place instead:
// its two coordinates in the region's frame, in units of the lock's root spacing, through the R2 sequence
// (whole cells of that grid were tried: clumped +0.06 to +0.10 at a keep of 0.25).
// The threshold never changes with the mask: a small change of the mask removes or returns a few roots and
// moves no other.
if (i@mask_root) return;
int rp; vector ruv;
xyzdist(1, v@root_at, rp, ruv);
float keep = rp >= 0 ? primuv(1, "mask_keep", rp, ruv) : 1.0;
if (keep >= 1) return;
float u = f@thin_u;
if (u < 0) {
    float uc = max(chf("../unit_cm"), 1e-6);
    float ld = max(detail(3, "lock_density") * prim(2, "strand_factor", 0), 1e-6);     // roots / cm2 of the lock
    vector d = (v@root_at - detail(3, "rc")) * uc * sqrt(ld);      // in root spacings
    vector ra = detail(3, "ra"), rb = detail(3, "rb");
    u = frac(dot(d, ra) * 0.7548776662 + dot(d, rb) * 0.5698402910 + rand(prim(2, "lock_id", 0) + 0.31));
}
if (keep <= 0 || u >= keep) removeprim(0, @primnum, 1);
"""

VEX_SURFACE_PARAMS = """// every hair-mesh point: where it sits along its lock (pu, the spine's parameter) and its offset
// across the lock in the spine's measured frame (ds along the width axis, dt along the thickness axis)
f@pu = -1; f@ds = 0; f@dt = 0; f@ps = 0;
int sp = findattribval(1, "prim", "piece", i@piece);
if (sp < 0) return;
int hp; vector huv;
xyzdist(1, itoa(sp), v@P, hp, huv);
vector c = primuv(1, "P", sp, huv);
vector a = normalize(primuv(1, "lock_axis", sp, huv));
vector m = normalize(primuv(1, "lock_minor", sp, huv));
float w = max(primuv(1, "lock_width", sp, huv), 1e-6);
f@pu = huv.x;
f@ds = dot(v@P - c, a);
f@dt = dot(v@P - c, m);
f@ps = clamp(f@ds / (0.5 * w), -1.5, 1.5);
"""

VEX_DETAIL_BARE = """// every detail attribute of the input goes; none is no warning
string names[] = detailintrinsic(0, "detailattributes");
foreach (string a; names) removedetailattrib(0, a);
"""

VEX_DET_COSSIN = r"""function vector2 det_cossin(float a) {
    float k = rint(a / (M_PI * 0.5));
    float r = a - k * (M_PI * 0.5);
    float r2 = r * r;
    float sn = r * (1.0 + r2 * (-1.0 / 6.0 + r2 * (1.0 / 120.0 + r2 * (-1.0 / 5040.0 + r2 * (1.0 / 362880.0
             + r2 * (-1.0 / 39916800.0))))));
    float cs = 1.0 + r2 * (-0.5 + r2 * (1.0 / 24.0 + r2 * (-1.0 / 720.0 + r2 * (1.0 / 40320.0
             + r2 * (-1.0 / 3628800.0 + r2 * (1.0 / 479001600.0))))));
    int q = int(k) % 4;
    if (q < 0) q += 4;
    if (q == 0) return set(cs, sn);
    if (q == 1) return set(-sn, cs);
    if (q == 2) return set(-cs, -sn);
    return set(sn, -cs);
}
"""

VEX_SPINE_SMOOTH = r"""// blur along the spine: each inner point moves halfway to its neighbours' average, the ends stay
// (Attribute Blur pins every point of an open curve: all of them are on its border)
// cos / sin of an angle by + and * only. VEX's sin() gave a value 1 ulp off for the very same argument in some runs (6
// of 40 single-threaded cooks of sh020, two spine points; every value before it the same), and one ulp in lock_axis
// moved locks 1 / 59's hair and the publish's bytes. Arithmetic was the same in every run. Quadrant by rint, then
// Taylor to r^12 on |r| <= pi/4 (error under float's).
""" + VEX_DET_COSSIN + r"""int pts[] = primpoints(0, @primnum);
int n = len(pts), it = chi("../spine_smooth");
if (n < 3 || it <= 0) return;
vector P[]; foreach (int p; pts) { vector v = point(0, "P", p); append(P, v); }
for (int k = 0; k < it; k++) {             // in place, the left neighbour carried (no array copy a pass)
    vector pv = P[0];
    for (int i = 1; i < n - 1; i++) { vector cur = P[i]; P[i] = lerp(cur, (pv + P[i + 1]) * 0.5, 0.5); pv = cur; }
}
for (int i = 1; i < n - 1; i++) setpointattrib(0, "P", pts[i], P[i]);
for (int i = 0; i < n; i++)        // Resample's tangentu is from before the blur; later nodes project on it
    setpointattrib(0, "tangentu", pts[i], normalize(P[min(i + 1, n - 1)] - P[max(i - 1, 0)]));
string fl[] = {"lock_width", "lock_thick"};
foreach (string a; fl) {
    if (!haspointattrib(0, a)) continue;
    float V[]; foreach (int p; pts) { float v = point(0, a, p); append(V, v); }
    for (int k = 0; k < it; k++) {
        float pv = V[0];
        for (int i = 1; i < n - 1; i++) { float cur = V[i]; V[i] = lerp(cur, (pv + V[i + 1]) * 0.5, 0.5); pv = cur; }
    }
    for (int i = 1; i < n - 1; i++) setpointattrib(0, a, pts[i], V[i]);
}
// The frame (lock_axis across, lock_minor through the thickness). A band's principal axis has no sign
// and is near random where the band is round: Helen's crown caps turned 40-145 deg between
// neighbours, and every mesh offset measured in that frame put a corner in the strands. The axis
// becomes an angle around the spine from a frame carried along it (parallel transport), doubled so
// a sign flip is no turn, unwrapped, smoothed, and the frame is rebuilt. Smoothed by how flat each band is
// (lock_flat, spine_build's anisotropy; v0.3, the user 2026-12-06): a round band takes its flat neighbours'
// angle (a blur weighted by flatness, the long one as before), a flat band keeps its own, blurred lightly (a
// quarter of the passes) against band noise. One even long blur spread a real 110 deg twist of hair_back_04's
// mesh over ~20 spine points and turned its hair up to 50 deg off the mesh (lock_outside 0.405).
if (!haspointattrib(0, "lock_axis")) return;
vector T[]; resize(T, n);
for (int i = 0; i < n; i++) T[i] = normalize(P[min(i + 1, n - 1)] - P[max(i - 1, 0)]);
vector R[]; resize(R, n);
vector a0 = point(0, "lock_axis", pts[0]);
R[0] = normalize(a0 - T[0] * dot(a0, T[0]));
for (int i = 1; i < n; i++) {
    vector r = R[i - 1] - T[i] * dot(R[i - 1], T[i]);      // carried: no twist added
    R[i] = normalize(r);
}
float th[]; resize(th, n);
float fw[]; resize(fw, n);
int hasflat = haspointattrib(0, "lock_flat");
for (int i = 0; i < n; i++) {
    vector ax = point(0, "lock_axis", pts[i]);
    vector side = cross(T[i], R[i]);
    th[i] = 2 * atan2(dot(ax, side), dot(ax, R[i]));       // doubled: axis and -axis are one line
    float f = hasflat ? point(0, "lock_flat", pts[i]) : 1.0;
    fw[i] = f;
}
for (int i = 1; i < n; i++) {
    while (th[i] - th[i - 1] > M_PI) th[i] -= 2 * M_PI;
    while (th[i] - th[i - 1] < -M_PI) th[i] += 2 * M_PI;
}
// long blur, weighted by flatness (a round band counts little), and a light plain one
// (angle x weight, weight) as one vector2, blurred in place (no array copy a pass: spine_smooth costs what it did)
// A blur whose result no band uses is skipped: most locks are flat all along (only the light one), a lock
// without lock_flat or with no flat band takes only the long one.
// a band keeps its own angle from anisotropy 0.6 (back_04's turn: 0.47 / 0.71 round, 0.89-0.99 flat around it)
float keep[]; resize(keep, n);
int anyround = 0, anyflat = 0;
for (int i = 0; i < n; i++) {
    keep[i] = hasflat ? smooth(0.6, 0.85, fw[i]) : 0.0;     // 1: a flat band keeps its own
    if (keep[i] < 1) anyround = 1;
    if (keep[i] > 0) anyflat = 1;
}
vector2 nd[]; resize(nd, n);
for (int i = 0; i < n; i++) { float w = max(fw[i] * fw[i], 1e-4); nd[i] = set(th[i] * w, w); }
float lt[] = th;
for (int k = 0; k < it * 4; k++) {
    if (anyround) {
        vector2 prev = nd[0];
        nd[0] = (2 * nd[0] + nd[1]) / 3.0;
        for (int i = 1; i < n - 1; i++) { vector2 cur = nd[i]; nd[i] = (prev + 2 * cur + nd[i + 1]) * 0.25; prev = cur; }
        nd[n - 1] = (2 * nd[n - 1] + prev) / 3.0;
    }
    if (anyflat && k < it) {
        float pl = lt[0];
        lt[0] = (2 * lt[0] + lt[1]) / 3.0;
        for (int i = 1; i < n - 1; i++) { float cur = lt[i]; lt[i] = (pl + 2 * cur + lt[i + 1]) * 0.25; pl = cur; }
        lt[n - 1] = (2 * lt[n - 1] + pl) / 3.0;
    }
}
for (int i = 0; i < n; i++)
    th[i] = keep[i] >= 1 ? lt[i] : lerp(nd[i].x / max(nd[i].y, 1e-12), lt[i], keep[i]);
for (int i = 0; i < n; i++) {
    vector2 h = det_cossin(th[i] * 0.5);                    // not cos() / sin(): see the top
    vector ax = normalize(R[i] * h.x + cross(T[i], R[i]) * h.y);
    setpointattrib(0, "lock_axis", pts[i], ax);
    setpointattrib(0, "lock_minor", pts[i], normalize(cross(T[i], ax)));
}
"""

VEX_SURFACE_EXTENT = """// ps (across) comes from the measured width, narrower than the mesh where a lock widens: Helen's
// mesh points reached ps 1.5 and strands (s in -1..1) left both edges bare. Per piece and per tenth of
// its length, ps is stretched so the mesh's own edges are -1 and 1.
int NB = 10;
int np = npoints(0);
int pcs[]; float pus[], pss[];
resize(pcs, np); resize(pus, np); resize(pss, np);
int maxp = 0;
for (int i = 0; i < np; i++) {
    pcs[i] = point(0, "piece", i); pus[i] = point(0, "pu", i); pss[i] = point(0, "ps", i);
    maxp = max(maxp, pcs[i]);
}
float lo[], hi[];
resize(lo, (maxp + 1) * NB); resize(hi, (maxp + 1) * NB);
for (int k = 0; k < len(lo); k++) { lo[k] = 1e9; hi[k] = -1e9; }
for (int i = 0; i < np; i++) {
    int k = pcs[i] * NB + clamp(int(pus[i] * NB), 0, NB - 1);
    lo[k] = min(lo[k], pss[i]); hi[k] = max(hi[k], pss[i]);
}
// empty bands take their neighbour's extent, then a [1 2 1] blur along the lock, and every point reads
// the extent interpolated between band centres: steps from band to band shifted the lookup sideways
// and put a corner in every strand at a band edge (Helen hair_base_01: 82 deg at u 0.55)
for (int pc = 0; pc <= maxp; pc++) {
    for (int pass = 0; pass < 2; pass++)
        for (int j = 0; j < NB; j++) {
            int k = pc * NB + j;
            if (lo[k] > 1e8) {
                int kk = pc * NB + (pass == 0 ? max(j - 1, 0) : min(j + 1, NB - 1));
                lo[k] = lo[kk]; hi[k] = hi[kk];
            }
        }
    for (int it = 0; it < 2; it++) {
        float L[], H[]; resize(L, NB); resize(H, NB);
        for (int j = 0; j < NB; j++) {
            int a = pc * NB + max(j - 1, 0), b = pc * NB + j, c = pc * NB + min(j + 1, NB - 1);
            L[j] = (lo[a] + 2 * lo[b] + lo[c]) * 0.25; H[j] = (hi[a] + 2 * hi[b] + hi[c]) * 0.25;
        }
        for (int j = 0; j < NB; j++) { lo[pc * NB + j] = L[j]; hi[pc * NB + j] = H[j]; }
    }
}
for (int i = 0; i < np; i++) {
    float x = clamp(pus[i] * NB - 0.5, 0, NB - 1);
    int j0 = int(floor(x)), j1 = min(j0 + 1, NB - 1);
    float f = x - j0;
    int k0 = pcs[i] * NB + j0, k1 = pcs[i] * NB + j1;
    float a = min(lerp(lo[k0], lo[k1], f), -0.2), b = max(lerp(hi[k0], hi[k1], f), 0.2);  // one-sided keeps scale
    float v = pss[i] < 0 ? -pss[i] / a : pss[i] / b;
    setpointattrib(0, "ps", i, v);
}
"""

PIECE_GAP = 100.0   # far beyond (along x weight, across) = (3, 1): lookups never reach another piece
SHEET_GAP = 10.0    # a lock's underside (dt < 0) sits this far from its top side in the cloud

VEX_SURFACE_CLOUD = """// the mesh points as a cloud in (along, across) space, for fit_to_lock's lookup; z = the piece x
// PIECE_GAP keeps each lock's points apart, so a lookup needs no per-lock blast (73 ms a lock)
// and its underside (dt < 0) at + SHEET_GAP: top and underside share (along, across), and one lookup
// for both made strands jump between them every segment (zigzags of the lock's thickness)
@P = set(f@pu * chf("../surface_along_weight"), f@ps, i@piece * %(gap)s + (f@dt < 0 ? %(sheet)s : 0));
""" % {"gap": PIECE_GAP, "sheet": SHEET_GAP}

_FIT_PARAMS = """float wm = prim(1, "width_mult", 0), tm = prim(1, "depth_mult", 0);
if (wm <= 0) wm = 1;
if (tm <= 0) tm = 1;
float aw = chf("../surface_along_weight");
float pz = prim(1, "piece", 0) * %(gap)s;
float cm = 1.0 / max(chf("../unit_cm"), 1e-6);
int fl = prim(1, "root_flip", 0);
float tmin = prim(1, "depth_min", 0);        // B7' minimum thickness, a share of the width (0: off)
"""

_FIT_PLACE = """// B7' (t100, item 9): where the mesh narrows to its tip the nearest face in the flattened (along x weight, across)
// space lies BEFORE the place asked for: a strand at the edge (s near +-1) at the tip found the face at 0.97 of
// hair_bang_09 (0.12 cm off the spine, the mesh 0.07 there) and at 0.93 of hair_back_05 (2.9 cm, the mesh 0.6-1.0),
// so tips stayed 2-3.7x the mesh's width. A face found at another place along the lock gives its offset scaled by
// the lock's measured width (thickness) here over there, never wider: the strand keeps its place across the lock
// and follows the mesh's taper. Where the face lies at the place asked the ratio is 1.
float found_ratio(float pf; float ul; int fl; float here; string at) {
    // only a face found BEHIND the place asked (towards the lock's root; a flipped lock's root is the mesh's pu 1): a
    // face ahead lies on a widening cap near its root, and shrinking there turned hair_base_03's strands across its
    // third tenth (t100)
    if (fl ? pf <= ul : pf >= ul) return 1.0;
    float x = fl ? 1 - pf : pf;
    float there = primuv(1, at, 0, set(x, 0, 0));
    return clamp(here / max(there, 1e-9), 0, 1);
}
vector place(float uu; float ss; float tt; float aw; float pz; float wm; float tm; float cm; int fl; float tmin) {
    // a flipped lock (root_flip) runs its spine the other way; the cloud keeps the mesh's own along
    // parameter and thickness side (from SPINES_RAW), so it is read at 1 - u, the other side, and the
    // thickness offset turns with the reversed minor axis
    float ul = fl ? 1 - uu : uu;
    float tl = fl ? -tt : tt;
    float sg = fl ? -1.0 : 1.0;
    vector uv = set(uu, 0, 0);
    vector c = primuv(1, "P", 0, uv);
    vector a = normalize(primuv(1, "lock_axis", 0, uv));
    vector m = normalize(primuv(1, "lock_minor", 0, uv));
    float w = primuv(1, "lock_width", 0, uv), th = primuv(1, "lock_thick", 0, uv);
    float vol = min(min(th, 0.15 * w), cm);           // volume around the surface, at most 1 cm
    // B7' width / thickness per handle (edit_section: 1 where a lock has none; the attributes exist only once some
    // lock has one) and the minimum thickness, an oval across: tmin x the width, full in the middle, 0 at the edges
    float fw = 1, ft = 1;
    if (haspointattrib(1, "edit_wf")) { fw = primuv(1, "edit_wf", 0, uv); ft = primuv(1, "edit_tf", 0, uv); }
    float floor_t = tmin * w * fw * sqrt(max(1 - ss * ss, 0));
    // the cloud keeps the mesh's faces: the nearest spot on them, interpolated, is continuous along
    // the strand (the nearest POINT jumped from one mesh point to the next). Top side and underside
    // are looked up apart and blended by t, so a strand stays at one depth inside the lock.
    int ht, hb; vector uvt, uvb;
    xyzdist(3, set(ul * aw, ss, pz), ht, uvt, %(gap)s * 0.5);
    xyzdist(3, set(ul * aw, ss, pz + %(sheet)s), hb, uvb, %(gap)s * 0.5);
    if (ht < 0)                                         // no mesh for this piece: the ellipse
        return c + a * (ss * 0.5 * w * fw) + m * (tt * 0.5 * max(th * ft, floor_t));
    float dst = primuv(3, "ds", ht, uvt), dtt = primuv(3, "dt", ht, uvt);
    float dsb = primuv(3, "ds", hb, uvb), dtb = primuv(3, "dt", hb, uvb);
    // the width ratio by the mesh's own width by place (mesh_w, B7'), else the measured lock_width
    float mw = haspointattrib(1, "mesh_w") ? primuv(1, "mesh_w", 0, uv) : 0.0;
    string wat = mw > 0 ? "mesh_w" : "lock_width";
    float wh = mw > 0 ? mw : w;
    float pft = primuv(3, "pu", ht, uvt);
    dst *= found_ratio(pft, ul, fl, wh, wat); dtt *= found_ratio(pft, ul, fl, th, "lock_thick");
    if (hb >= 0) {
        float pfb = primuv(3, "pu", hb, uvb);
        dsb *= found_ratio(pfb, ul, fl, wh, wat); dtb *= found_ratio(pfb, ul, fl, th, "lock_thick");
    }
    float k = clamp((tl + 1) * 0.5, 0, 1);
    float ds = lerp(dsb, dst, k), dt = lerp(dtb, dtt, k);
    float extra = max(vol - abs(dtt - dtb), 0);         // a one-sided ribbon still gets some volume
    float more = max(floor_t - (abs(dtt - dtb) * tm + extra) * ft, 0);   // up to the minimum thickness
    return c + a * (ds * wm * fw) + m * ((sg * dt * tm + tt * 0.5 * extra) * ft + tt * 0.5 * more);
}
"""

OVAL_FILL_TRIES = 12      # v0.4 Root area: random places tried for each root a Spread 0 lock moves into its root oval

VEX_ROOT_PICK = """// v0.4 Root area: outside the oval the rule split a lock by (whorl_tag's oval_*: logic.oval_distance > 1)
int oval_out(vector p, c, a, b; float sa, sb) {
    vector d = p - c;
    float x = dot(d, a) / sa, y = dot(d, b) / sb, z = dot(d, cross(a, b)) / max(sa, sb);   // logic._oval_z
    return x * x + y * y + z * z > 1;
}
// whorl_n + start_x of hairgen's strands (region_frame: on top of the lock's count) are picked at random, so
// the lock's own roots stay even at the set density over its region. The whorl ones are rooted at its whorl
// (i@whorl_root, root_place), the start extras (i@start_extra) on a sunflower round the lock's root on the
// skin (v@start_pos: the k-th of m at radius sqrt((k + 0.5) / m), turned by the golden angle), wide enough
// to stay under START_DENSITY_MAX x the lock's density; points that land off the skin are dropped (they
// would pile up on its edge: Helen's fringe bunched 0.6 of its roots) and the disc grows. Both run the
// lock's whole length (i@start_root). Input 1 is the lock's region followed by the whole skin (pick_skin): note 49
// (2026-12-06) made the region round the root the root oval (Helen's caps: 0.84 x 0.27 cm), which held a third of
// the starts the old footprint disc did, and hair_base_16 / 17 started with 280 / 301 of ~2,400 far roots.
if (prim(2, "oval_only", 0) && detail(1, "oval_empty", 0)) {     // region_frame: no skin left on the oval
    for (int pr = nprimitives(0) - 1; pr >= 0; pr--) removeprim(0, pr, 1);
    return;
}
int n = nprimitives(0), wn = int(detail(1, "whorl_n")), sn = int(detail(1, "start_x"));
int lid = prim(2, "lock_id", 0);
// v0.4: a lock laid over its root oval (region_frame's oval_pts) gets no start disc: its roots go over the oval below
vector ovs[] = detail(1, "oval_pts");
int ovl = prim(2, "oval_only", 0) && len(ovs) > 0;
vector fc = detail(1, "fp_c");
float uc = max(chf("../unit_cm"), 1e-6);
if (wn >= n) { wn = 0; sn = 0; }
if (wn + sn >= n) sn = max(0, n - 1 - wn);
float rk[]; resize(rk, n);
for (int pr = 0; pr < n; pr++) rk[pr] = rand(set(pr, 7.31, lid));
int o[] = argsort(rk);
// the lock's own roots under floating mesh (region_join far_w, a share of them where it fades) start it too,
// laid out with the extras
// Latest join (setting join_limit, the user's decision 2026-11-23): an own root whose join would fall past this share
// of the lock starts the lock too. Its join as root_place sets it: its own piece's nearest point's pu (input 3, the
// mesh as modelled), inside the footprint the spine's nearest place. root_spread's stretch leaves it as it is once
// the lock has a start root, which every root this moves becomes. 1 (the default): off. A lock hanging free past the
// skin it lies on (Helen's fringe) had 36 %% of its strands joining 0.4-0.9 along it, a short dark tuft; the caps
// lying along the scalp join late too but run 0.75-0.86 of the lock, so no one cut tells them apart: per group
float jl = hasprimattrib(2, "join_limit") ? prim(2, "join_limit", 0) : 1.0;
float ujs[]; resize(ujs, n);
if (jl < 1) {
    int jfl = prim(2, "root_flip", 0);
    string jown = "@piece=" + itoa(prim(2, "piece", 0));
    for (int k = wn + sn; k < n; k++) {
        vector r = point(0, "P", primpoint(0, o[k], 0));
        float u0 = 0;
        if (fp_out(1, r)) {
            int hp; vector huv;
            xyzdist(3, jown, r, hp, huv);
            if (hp >= 0) { float pu = primuv(3, "pu", hp, huv); u0 = clamp(jfl ? 1 - pu : pu, 0, %(umax)s); }
            else if (prim(2, "measured", 0)) {      // v0.4 W1: a measured lock's join on its spine (no mesh read)
                int sq; vector suv;
                xyzdist(2, r, sq, suv);
                u0 = clamp(suv.x, 0, %(umax)s);
            }
        } else {
            int sq; vector suv;
            xyzdist(2, r, sq, suv);
            u0 = clamp(suv.x, 0, %(umax)s);
        }
        ujs[k] = u0;
    }
}
int isf[]; resize(isf, n);
int nf = 0;
for (int k = wn + sn; k < n; k++) {
    int pt = primpoint(0, o[k], 0);
    int spr = haspointattrib(0, "skinprim") ? point(0, "skinprim", pt) : prim(0, "skinprim", o[k]);
    float fw = spr >= 0 ? prim(1, "far_w", spr) : 0.0;
    int fr = !ovl && (rand(set(o[k], 3.7, lid)) < fw || ujs[k] > jl);
    if (fr) { isf[k] = 1; nf++; }
}
int m = sn + nf;
vector sp[];
if (m > 0) {
    float rho = max(detail(1, "lock_density"), 1e-6) * uc * uc;   // strands per scene unit^2
    float rad = sqrt(m / (M_PI * %(dmax)s * rho));
    vector nrm = {0, 1, 0};
    int fp; vector fuv;
    xyzdist(1, fc, fp, fuv);
    if (fp >= 0) nrm = prim_normal(1, fp, fuv);
    vector e1 = normalize(cross(nrm, abs(nrm.y) < 0.9 ? {0, 1, 0} : {1, 0, 0})), e2 = cross(nrm, e1);
    float a0 = rand(float(lid) + 0.77) * 2 * M_PI, spc = 1 / sqrt(%(dmax)s * rho), R = rad;
    // the disc grows at most to 3x its radius: grown without bound it reached skin 4 cm from the root
    // (Helen hair_bang_03), whose strands ran back to the root in a hairpin
    float rmax = 3 * max(rad, detail(1, "fp_r"));
    for (int it = 0; it < 8; it++) {
        resize(sp, 0);
        int cand = int(ceil(m * R * R / (rad * rad)));
        for (int k = 0; k < cand; k++) {
            float a = k * 2.39996323 + a0, d = sqrt((k + 0.5) / cand) * R;
            int rp; vector ruv;
            vector c = fc + (e1 * cos(a) + e2 * sin(a)) * d;
            xyzdist(1, c, rp, ruv);
            if (rp < 0) continue;
            // on the region a point moves onto it along the skin's normal; off it, sideways to its edge
            vector q = primuv(1, "P", rp, ruv), qn = prim_normal(1, rp, ruv), off = c - q;
            if (length(off - dot(off, qn) * qn) < 0.5 * spc) append(sp, q);
        }
        if (len(sp) >= m || R >= rmax) break;
        R = min(rmax, R * sqrt(float(m) / max(len(sp), 1)) * 1.1);
    }
}
// places: the lock's own far roots first, then the extras; extras left without a place are dropped (the
// start fill is short there), own roots left without one stay where hairgen put them and join as usual
int np = len(sp), kst = 0;
int slot[]; resize(slot, n);
for (int k = 0; k < n; k++) slot[k] = -1;
for (int k = wn + sn; k < n; k++) if (isf[k] && kst < np) slot[k] = kst++;
for (int k = wn; k < wn + sn; k++) if (kst < np) slot[k] = kst++;
// v0.4 (the user, via lead 077, 2026-12-08): a lock of Spread 0 (oval_only, whorl_tag) has its roots spread evenly
// over its root oval: region_frame's samples (oval_pts: the oval on the skin where the lock may grow, oval_pw the skin
// area each stands for) and its count (density x that area). Every own root takes a place: Mitchell's best-candidate
// start over the samples (%(tries)d tries a root), then %(lloyd)d Lloyd steps (each place moves to the weighted centre
// of the samples nearest it), so the roots stand at an even spacing to the rim and none piles on it. Seeds by the lock
// id: the same every cook. An own root moves its whole straight strand and takes the region prim nearest its place
// (skinprim).
// A whorl lock's extra roots (whorl_n, root_place's disc of %(wdisk)s cm round the whorl's centre) are kept only for
// the share of that disc on the oval (the disc's density x the oval's skin within it) and laid out with the own roots;
// the rest are dropped. Their disc pushed onto the lock's region piled them on its edge, outside the oval (t154 fx1,
// Helen hair_bang_08 un-baked: 57 whorl roots, 27 outside the oval, 15 pairs at one place; its 85 own roots: none).
int wk = wn;
if (ovl) {
    float opw[] = detail(1, "oval_pw");
    int ns = len(ovs);
    vector oc = prim(2, "oval_c", 0), oa = prim(2, "oval_a", 0), ob = prim(2, "oval_b", 0);
    float osa = prim(2, "oval_sa", 0), osb = prim(2, "oval_sb", 0);
    if (wn > 0) {
        vector wcen = prim(2, "whorl_c", 0);
        float wr = %(wdisk)s / uc, inw = 0, wall = 0;
        for (int i = 0; i < ns; i++) { wall += opw[i]; if (distance(ovs[i], wcen) <= wr) inw += opw[i]; }
        float din = detail(1, "oval_cm2") * inw / max(wall, 1e-12);          // the disc's skin on the oval, cm2
        wk = min(wn, int(rint(wn * din / (M_PI * %(wdisk)s * %(wdisk)s))));
    }
    int ks[];
    for (int k = 0; k < wk; k++) append(ks, k);
    for (int k = wn; k < n; k++) append(ks, k);
    int nr = len(ks);
    if (nr > 0) {
        vector2 sx[]; resize(sx, ns);
        float x0 = 1e30, y0 = 1e30, x1 = -1e30, y1 = -1e30;
        for (int i = 0; i < ns; i++) {
            vector d = ovs[i] - oc;
            sx[i] = set(dot(d, oa), dot(d, ob));
            x0 = min(x0, sx[i].x); y0 = min(y0, sx[i].y); x1 = max(x1, sx[i].x); y1 = max(y1, sx[i].y);
        }
        // Root pull on a Spread 0 lock (t154 fx2, the user via lead 077): the roots go denser toward the lock's root
        // (the oval's centre, where its mesh starts), at most 1 + 6 x pull times the weight at the rim, so they stay
        // on the oval and apart (Lloyd: the spacing goes as 1 / sqrt(weight)). Pulled after the layout (fit_root)
        // they left the oval and bunched: helen_v01 (pull 0.85) 1,008 roots outside, 11,205 pairs < 0.02 cm.
        float pul = clamp(chf("../root_pull"), 0, 1);
        float lw[]; resize(lw, ns);
        for (int i = 0; i < ns; i++) {
            float dn = sqrt(pow(sx[i].x / osa, 2) + pow(sx[i].y / osb, 2));
            lw[i] = opw[i] * (1 + 6 * pul * max(0, 1 - dn));
        }
        float cs = max(sqrt((x1 - x0 + 1e-9) * (y1 - y0 + 1e-9) / nr), 1e-9);
        int GX = clamp(int((x1 - x0) / cs) + 1, 1, 512), GY = clamp(int((y1 - y0) / cs) + 1, 1, 512);
        cs = max((x1 - x0) / GX, (y1 - y0) / GY) + 1e-9;
        vector2 g[]; resize(g, 0);
        int head[]; resize(head, GX * GY);
        int nxt[];
        for (int c = 0; c < GX * GY; c++) head[c] = -1;
        // best-candidate start
        for (int j = 0; j < nr; j++) {
            int bi = -1; float bd = -1;
            for (int t = 0; t < %(tries)d; t++) {
                int i = min(ns - 1, int(rand(set(float(lid), float(j), t + 0.5)) * ns));
                float dm = 1e30;
                if (len(g) > 0) {
                    int cx = clamp(int((sx[i].x - x0) / cs), 0, GX - 1), cy = clamp(int((sx[i].y - y0) / cs), 0, GY - 1);
                    for (int r = 0; r < max(GX, GY); r++) {
                        for (int yy = max(cy - r, 0); yy <= min(cy + r, GY - 1); yy++)
                            for (int xx = max(cx - r, 0); xx <= min(cx + r, GX - 1); xx++) {
                                if (max(abs(xx - cx), abs(yy - cy)) != r) continue;
                                for (int e = head[yy * GX + xx]; e >= 0; e = nxt[e]) dm = min(dm, length2(sx[i] - g[e]));
                            }
                        if (dm <= (r * cs) * (r * cs)) break;
                    }
                }
                if (dm > bd) { bd = dm; bi = i; }
            }
            append(g, sx[bi]);
            int c = clamp(int((sx[bi].y - y0) / cs), 0, GY - 1) * GX + clamp(int((sx[bi].x - x0) / cs), 0, GX - 1);
            append(nxt, head[c]); head[c] = len(g) - 1;
        }
        // Lloyd steps over the samples; the last one keeps each place's samples' centre on the skin (3D)
        vector cen[]; resize(cen, nr);
        float cw[]; resize(cw, nr);
        for (int it = 0; it < %(lloyd)d; it++) {
            vector2 acc[]; resize(acc, nr);
            float wsum[]; resize(wsum, nr);
            resize(cen, 0); resize(cen, nr);
            for (int i = 0; i < ns; i++) {
                int cx = clamp(int((sx[i].x - x0) / cs), 0, GX - 1), cy = clamp(int((sx[i].y - y0) / cs), 0, GY - 1);
                int best = -1; float bd = 1e30;
                for (int r = 0; r < max(GX, GY); r++) {
                    for (int yy = max(cy - r, 0); yy <= min(cy + r, GY - 1); yy++)
                        for (int xx = max(cx - r, 0); xx <= min(cx + r, GX - 1); xx++) {
                            if (max(abs(xx - cx), abs(yy - cy)) != r) continue;
                            for (int e = head[yy * GX + xx]; e >= 0; e = nxt[e]) {
                                float dd = length2(sx[i] - g[e]);
                                if (dd < bd) { bd = dd; best = e; }
                            }
                        }
                    if (best >= 0 && bd <= (r * cs) * (r * cs)) break;
                }
                if (best < 0) continue;
                acc[best] += lw[i] * sx[i]; wsum[best] += lw[i]; cen[best] += lw[i] * ovs[i];
            }
            for (int c = 0; c < GX * GY; c++) head[c] = -1;
            resize(nxt, nr);
            for (int j = 0; j < nr; j++) {
                if (wsum[j] > 0) { g[j] = acc[j] / wsum[j]; cen[j] /= wsum[j]; }
                else cen[j] = oc + oa * g[j].x + ob * g[j].y;
                cw[j] = wsum[j];
                int c = clamp(int((g[j].y - y0) / cs), 0, GY - 1) * GX + clamp(int((g[j].x - x0) / cs), 0, GX - 1);
                nxt[j] = head[c]; head[c] = j;
            }
        }
        int hasp = haspointattrib(0, "skinprim"), hasr = hasprimattrib(0, "skinprim");
        int uvp = hasp ? attribsize(0, "point", "skinprimuv") : 0, uvr = hasr ? attribsize(0, "primitive", "skinprimuv") : 0;
        for (int j = 0; j < nr; j++) {
            // the centre of its samples, put back on the skin (the whole skin: a rim prim is not in the region)
            int sp2; vector suv2;
            xyzdist(1, cen[j], sp2, suv2);
            vector best = sp2 >= 0 ? primuv(1, "P", sp2, suv2) : cen[j];
            int brp; vector buv;
            xyzdist(1, "@share>0", best, brp, buv);
            int pr = o[ks[j]];
            int pts[] = primpoints(0, pr);
            vector dl = best - point(0, "P", pts[0]);
            foreach (int p; pts) setpointattrib(0, "P", p, point(0, "P", p) + dl);
            if (brp < 0) continue;
            if (hasp) {
                setpointattrib(0, "skinprim", pts[0], brp);
                if (uvp == 2) setpointattrib(0, "skinprimuv", pts[0], set(buv.x, buv.y));
                else if (uvp == 3) setpointattrib(0, "skinprimuv", pts[0], buv);
            }
            if (hasr) {
                setprimattrib(0, "skinprim", pr, brp);
                if (uvr == 2) setprimattrib(0, "skinprimuv", pr, set(buv.x, buv.y));
                else if (uvr == 3) setprimattrib(0, "skinprimuv", pr, buv);
            }
        }
    }
}
int drop[];
for (int k = 0; k < n; k++) {
    int pr = o[k];
    int isw = k < wn, isx = k >= wn && k < wn + sn;
    if ((isx && slot[k] < 0) || (isw && k >= wk)) { append(drop, pr); continue; }
    int ist = slot[k] >= 0;
    setprimattrib(0, "whorl_root", pr, isw);
    setprimattrib(0, "start_extra", pr, isx);
    setprimattrib(0, "start_root", pr, isw || ist);
    setprimattrib(0, "start_k", pr, isw ? k : ist ? slot[k] : -1);
    setprimattrib(0, "start_cnt", pr, isw ? wn : np);
    if (ist) setprimattrib(0, "start_pos", pr, sp[slot[k]]);
}
foreach (int pr; drop) removeprim(0, pr, 1);
""" % {"dmax": config.START_DENSITY_MAX, "umax": JOIN_MAX_U, "tries": OVAL_FILL_TRIES,
       "lloyd": OVAL_LLOYD_STEPS, "wdisk": config.WHORL_DISK_CM}

VEX_ROOT_PLACE = """// per strand (a prim wrangle: the lookups run in parallel; one detail wrangle cost 1.1 s on Helen):
// where its root ends up (v@root_at), where along its lock it joins it (fit_u0, before root_spread
// stretches the joins) and its offset across the lock there (rx, ry, ranked by root_spread).
// fit_u0 = at the mesh's nearest point to the root (input 3, the mesh with `pu`): a lock lying over its
// own region takes the strands rooted under it there, as hair under a lock does (sent to the mesh's root
// end, Helen's fringe strands ran back and 11 %% of their points turned over).
int pr = @primnum;
int fl = prim(2, "root_flip", 0);
string own = "@piece=" + itoa(prim(2, "piece", 0));
float uc = max(chf("../unit_cm"), 1e-6);
vector r = point(0, "P", primpoint(0, pr, 0));
// a whorl root: over the skin within %(wdisk)s cm of the whorl's centre, joining at u 0
int extra = i@start_root;
// a lock laid over its root oval (region_frame's oval_pw): root_pick laid its whorl roots out with its own on the
// oval; they stay there (the disc below pushed them onto the region's edge, t154 fx1) and still start the lock
float ovpw[] = detail(1, "oval_pw");
int ovl = prim(2, "oval_only", 0) && len(ovpw) > 0;
if (extra && !ovl) {
    // a start root of a lock not at a whorl: within the footprint round the lock's root
    int atw = i@whorl_root;
    vector wc = atw ? prim(2, "whorl_c", 0) : detail(1, "fp_c"), wnrm = {0, 1, 0};
    float rad = %(wdisk)s / uc;
    float cnt = max(1, i@start_cnt);
    int wp; vector wuv;
    xyzdist(1, wc, wp, wuv);
    if (wp >= 0) { wc = primuv(1, "P", wp, wuv); wnrm = prim_normal(1, wp, wuv); }
    vector e1 = normalize(cross(wnrm, abs(wnrm.y) < 0.9 ? {0, 1, 0} : {1, 0, 0})), e2 = cross(wnrm, e1);
    // sunflower: the k-th of cnt at radius sqrt((k + 0.5) / cnt), turned by the golden angle (2.39996)
    float k = i@start_k;
    float a = k * 2.39996323 + rand(float(prim(2, "lock_id", 0)) + 0.77) * 2 * M_PI, d = sqrt((k + 0.5) / cnt) * rad;
    int rp; vector ruv;
    xyzdist(1, wc + (e1 * cos(a) + e2 * sin(a)) * d, rp, ruv);
    if (rp >= 0) r = primuv(1, "P", rp, ruv);
    if (!atw) r = v@start_pos;               // root_pick laid the lock's start roots out on its region
}
int hp; vector huv;
xyzdist(3, own, r, hp, huv);
// roots round the lock's root (region_frame's footprint) start it: a cap whose start lifts off the skin
// onto another cap had its own mid lying nearer those roots, and its first three tenths held no hair
// (at the spine's point nearest them, never behind: the footprint is a disc round the root, and its half
// ahead of the root, sent back to u 0, made each strand a small hairpin, the crown caps' fuzz at the start)
float u0 = 0;
if (hp >= 0 && !extra && fp_out(1, r)) {
    float pu = primuv(3, "pu", hp, huv);
    u0 = clamp(fl ? 1 - pu : pu, 0, %(umax)s);
} else if (!extra) {
    int sq; vector suv;
    xyzdist(2, r, sq, suv);
    u0 = clamp(suv.x, 0, %(umax)s);
}
vector uv = set(u0, 0, 0);
vector d = r - primuv(2, "P", 0, uv);
float w = max(primuv(2, "lock_width", 0, uv), 1e-6), th = max(primuv(2, "lock_thick", 0, uv), 0.3 * w);
vector la = primuv(2, "lock_axis", 0, uv), lm = primuv(2, "lock_minor", 0, uv);   // typed: dot() overloads
v@root_at = r;
f@fit_u0 = u0;
f@rx = dot(d, normalize(la)) / (0.5 * w);
f@ry = dot(d, normalize(lm)) / (0.5 * th);
""" % {"umax": JOIN_MAX_U, "wdisk": config.WHORL_DISK_CM}

VEX_ROOT_SPREAD = """// where every strand joins its lock and where across it (from root_place's fit_u0, rx, ry).
// The first stretch of a cap often lifts off the scalp (Helen hair_base_17: no root nearer than u 0.26),
// which left it with no hair: the joins are stretched so the earliest starts at the lock's root.
// (s, t) = across the lock, ranked: the strands are sorted by u0 into strips of sqrt(n); inside a strip
// s = rank across the width, t = rank across the thickness, so at every stretch of the lock its strands
// spread evenly over the whole cross-section and neighbouring roots stay neighbours (a random (s, t)
// crossed them; ranking along the region's axes mixed up along and across on caps lying on the scalp:
// 0.4 of their width). cross_spread blends the raw offset over the half width (0) and the rank (1).
int n = nprimitives(0);
if (n == 0) return;
float u0s[], x[], y[]; resize(u0s, n); resize(x, n); resize(y, n);
for (int pr = 0; pr < n; pr++) {
    u0s[pr] = prim(0, "fit_u0", pr); x[pr] = prim(0, "rx", pr); y[pr] = prim(0, "ry", pr);
}
float ulo = min(u0s), uhi = max(u0s);
for (int pr = 0; pr < n; pr++) {
    u0s[pr] = uhi > ulo + 1e-6 ? fit(u0s[pr], ulo, uhi, 0, uhi) : 0.0;
    setprimattrib(0, "fit_u0", pr, u0s[pr]);
}
float spread = clamp(chf("../cross_spread"), 0, 1);
int ou[] = argsort(u0s);
int ns = max(1, int(rint(sqrt(float(n)))));
float ps[], pt[]; int keep[]; resize(ps, n); resize(pt, n); resize(keep, n);
for (int j = 0; j < ns; j++) {
    int k0 = j * n / ns, k1 = (j + 1) * n / ns;
    int ids[]; float xs[], ys[];
    for (int k = k0; k < k1; k++) { append(ids, ou[k]); append(xs, x[ou[k]]); append(ys, y[ou[k]]); }
    int m = len(ids);
    int ox[] = argsort(xs), oy[] = argsort(ys);
    // Each strip's m ranks at (r + 0.5) / m (t202: the outer two on the edge): every strip the same m places, so along the lock the strands sit on m
    // shared lines (note 60: lengthwise slices, 0.22-0.91 of the strands on a shared line on Helen's bangs, an even
    // scatter ~0.11). W2B tried ranks at a random place inside each cell (0.12-0.14) and half of it (0.15-0.30): both
    // move the back locks' tips past the 0.30 lock_outside limit for some seeds (0.299-0.323 against 0.294 here) and
    // section_bare_over_even on drawn_01's diamond (to 0.052): not used (plan "W2 phase B part 1", item 2).
    // t202 (edge fill): the strip's two outer ranks move ON the edge, the others keep (r + 0.5) / m: with m ~ sqrt(n) a
    // strip, (r + 0.5) / m left the outer strands 1 / m of the half width inside (Helen hair_base_17, 137 strands, m 12:
    // 0.917), the lock's hair 0.92 of its mesh before any effect. Eased in by m (EDGE_RANK_M): on a strip of 3 the
    // outer two are two thirds of it, and a fringe lock read 1.45 x its mesh width by mass. Still m shared places a strip.
    float edge = smooth(@EM0@, @EM1@, float(m));
    for (int r = 0; r < m; r++) {
        int px = ids[ox[r]], py = ids[oy[r]];
        float q = (float(r) + 0.5) / m;
        if (m > 1 && r == 0) q = lerp(q, 0.0, edge);
        if (m > 1 && r == m - 1) q = lerp(q, 1.0, edge);
        float rk = q * 2 - 1;
        ps[px] = rk; pt[py] = rk;
        if (m > 1 && (r == 0 || r == m - 1)) keep[px] = 1;
    }
}
// t202 root order (the user's ask 2026-12-13: strands cross on their way from the root): the strips' (s, t) places are
// handed out again over the whole lock, in the order of the roots' offset across it: the place with the n-th lowest s,
// its t with it, goes to the root with the n-th lowest offset; each strip's two edge strands keep theirs. Per strip
// each strip spread over the whole width, so a strip whose roots lie on one side crossed the others (close pairs that
// swap sides from the root to 0.3 of the lock: Helen hair_base_03 45 % -> 20 %, hair_back_17 fresh 43 % -> 26 %).
// The places are the strips' own (each s with its own t): a plain rank over the lock put 2 strands on the edge instead
// of 2 a strip and paired s and t anew (Goat hair_tail_06 0.709 of its mesh's width, Helen hair_back_17 1.64 its
// depth), and handing out the edge places too left a stretch's edge to late joiners (hair_tail_06 0.771)
if (@ORDER@) {
    int ids[]; float vs[], xs2[];
    for (int pr = 0; pr < n; pr++) if (!keep[pr]) { append(ids, pr); append(vs, ps[pr]); append(xs2, x[pr]); }
    int op[] = argsort(vs), ox[] = argsort(xs2);
    float qs[] = ps, qt[] = pt;
    for (int r = 0; r < len(ids); r++) { ps[ids[ox[r]]] = qs[ids[op[r]]]; pt[ids[ox[r]]] = qt[ids[op[r]]]; }
}
for (int pr = 0; pr < n; pr++) {
    setprimattrib(0, "fit_s", pr, lerp(clamp(x[pr], -1, 1), ps[pr], spread));
    setprimattrib(0, "fit_t", pr, lerp(clamp(y[pr], -1, 1), pt[pr], spread));
}
// t248: a lock on the rails of a card cut on a slant (its cap share is 1) fills its card from edge to edge whatever
// cross_spread says, as a lock laid out by sections does (fx_section ranks its strands again): at 0.63 the strands of
// Helen's hair_back_03 reached 0.78 of the half width on one side, and that corner of the card's end stayed bare
if (prim(1, "rail_n", 0) > 0 && !prim(1, "root_flip", 0)) {
    float rd[] = prim(1, "rail_d", 0);
    if (rd[3] >= 1)
        for (int pr = 0; pr < n; pr++) { setprimattrib(0, "fit_s", pr, ps[pr]); setprimattrib(0, "fit_t", pr, pt[pr]); }
}
""".replace("@EM0@", repr(float(config.EDGE_RANK_M[0]))).replace("@EM1@", repr(float(config.EDGE_RANK_M[1]))) \
    .replace("@ORDER@", "1" if config.ROOT_ORDER else "0")

# t165 round 3 (the user, 2026-12-09: "Làm vào HDA"): a Loop-measured lock with rails (prim array `rail_d` on its spine,
# `model.Measured.rails`, and its count `rail_n`; none on any other spine) grows its strands on the card's rails, not
# on the spine + sections: a strand at (s, t) runs between its two neighbouring rails of the top chain and of the
# bottom chain (s: across the rails' width offsets, t: between the chains), along them to where they end on the card's end edge, so a
# slanted or pointed end comes out as the mesh is. Each rail place is an offset in the spine's frame at its own u,
# so Edit points, tilt and the width / depth settings carry the strands as they carry any lock's.
# fit_root places the strand's join (c0) on the rails; fit_to_lock leaves such a strand alone and strand_smooth lays
# out all its points (it reads the array once a strand: a point wrangle would copy it once a point)
VEX_RAIL_FN = """
// rail_ready: the record's rails as read from the spine, with one number added at the end: the u past which the spine's
// frame is its own. Root to skin bends the first root_skin of a lock whose root floats (a move fading along it) and
// turns the tangent there, and the minor axis with it (the Goat's tubes: 9.6 cm, the minor reversed over the first
// 6 stations): the rails read their frame no nearer the root than that, their place on the bent spine as it is
float rail_ready(float rd[]) {
    float uf = 0;
    if (prim(1, "root_bent", 0) > 0) {
        float L = prim(1, "root_skin", 0) / max(chf("../unit_cm"), 1e-6);
        int sp[] = primpoints(1, 0);
        int k = len(sp);
        float acc = 0;
        for (int i = 1; i < k; i++) {
            vector pa = point(1, "P", sp[i]), pb = point(1, "P", sp[i - 1]);
            acc += distance(pa, pb);
            if (acc >= L) { uf = float(i) / max(k - 1, 1); break; }
        }
    }
    append(rd, uf);
    return uf;
}
// t169: the spine's point values a rail strand reads, taken once a strand (rail_spine) and looked up by hand (spine_v /
// spine_f): ~2,500 primuv a strand were most of a rail lock's regrow. On an open polyline primuv is a * (1 - f) + b * f at
// x = u (n - 1), bit for bit (checked on 200,000 places, vectors and floats); any other spine keeps primuv (ok 0)
int rail_spine(vector SP[]; vector SA[]; vector SM[]; float SW[]; float ST[]) {
    if (primintrinsic(1, "typename", 0) != "Poly" || primintrinsic(1, "closed", 0)) return 0;
    int pts[] = primpoints(1, 0);
    int n = len(pts);
    if (n < 2) return 0;
    resize(SP, n); resize(SA, n); resize(SM, n);
    int hw = haspointattrib(1, "edit_wf");
    resize(SW, hw ? n : 0); resize(ST, hw ? n : 0);
    for (int i = 0; i < n; i++) {
        SP[i] = point(1, "P", pts[i]);
        SA[i] = point(1, "lock_axis", pts[i]);
        SM[i] = point(1, "lock_minor", pts[i]);
        if (hw) { SW[i] = point(1, "edit_wf", pts[i]); ST[i] = point(1, "edit_tf", pts[i]); }
    }
    return 1;
}
vector spine_v(vector A[]; float u) {
    int n = len(A);
    float x = u * (n - 1);
    int i = clamp(int(floor(x)), 0, n - 2);
    float f = x - i;
    return A[i] * (1 - f) + A[i + 1] * f;
}
float spine_f(float A[]; float u) {
    int n = len(A);
    float x = u * (n - 1);
    int i = clamp(int(floor(x)), 0, n - 2);
    float f = x - i;
    return A[i] * (1 - f) + A[i + 1] * f;
}
vector rail_at(float rd[]; int j; float x; int ns; float wm; float tm; int ok; vector SP[]; vector SA[]; vector SM[];
               float SW[]; float ST[]) {
    int i = clamp(int(floor(x)), 0, ns - 2);
    float f = clamp(x - i, 0, 1);
    int b = 4 + int(rd[0] + rd[1]) + (j * ns + i) * 3;
    float u = lerp(rd[b], rd[b + 3], f), da = lerp(rd[b + 1], rd[b + 4], f), db = lerp(rd[b + 2], rd[b + 5], f);
    float fw = 1, ft = 1;
    vector c, a, m;
    // t248: u over 1: past the spine's end, on its last segment run on straight, the frame and the scale the end's (a lock
    // cut on a slant: its guide ends in the middle of the end edge, its long side reaches farther)
    float ue = min(u, 1), w = min(max(u, rd[len(rd) - 1]), 1);
    if (ok) {
        c = spine_v(SP, u);
        a = normalize(spine_v(SA, w));
        m = normalize(spine_v(SM, w));
        if (len(SW)) { fw = spine_f(SW, ue); ft = spine_f(ST, ue); }
    } else {
        vector uv = set(ue, 0, 0), uw = set(w, 0, 0);
        c = primuv(1, "P", 0, uv);
        if (u > 1) {
            float k = max(primvertexcount(1, 0) - 1, 1);
            vector q = primuv(1, "P", 0, set(1 - 1 / k, 0, 0));
            c += (c - q) * ((u - 1) * k);
        }
        a = normalize(primuv(1, "lock_axis", 0, uw));
        m = normalize(primuv(1, "lock_minor", 0, uw));
        if (haspointattrib(1, "edit_wf")) { fw = primuv(1, "edit_wf", 0, uv); ft = primuv(1, "edit_tf", 0, uv); }
    }
    return c + a * (da * wm * fw) + m * (db * tm * ft);
}
// the fractional rail of a chain (first rail j0, n rails) at a share xs across the width (the rails' own shares)
float rail_pick(float rd[]; int j0; int n; float xs) {
    int i = 0;
    while (i < n - 2 && rd[4 + j0 + i + 1] < xs) i++;
    float a = rd[4 + j0 + i], b = rd[4 + j0 + i + 1];
    return i + clamp((xs - a) / max(b - a, 1e-9), 0, 1);
}
// a rail's offset along the width axis at place x (straight from the record: the width setting scales every rail alike)
float rail_a(float rd[]; int j; float x; int ns) {
    int i = clamp(int(floor(x)), 0, ns - 2);
    float f = clamp(x - i, 0, 1);
    int b = 4 + int(rd[0] + rd[1]) + (j * ns + i) * 3;
    return lerp(rd[b + 1], rd[b + 4], f);
}
// the fractional rail of a chain (first rail j0, n rails) at width offset `want`, place x: between the two neighbouring
// rails whose offsets hold it (the chain's order), else its rail nearest in offset
float rail_frac(float rd[]; int j0; int n; float x; int ns; float want) {
    float ap = rail_a(rd, j0, x, ns);
    int best = 0;
    float bd = abs(ap - want);
    for (int i = 0; i < n - 1; i++) {
        float an = rail_a(rd, j0 + i + 1, x, ns);
        if ((want - ap) * (want - an) <= 0 && abs(an - ap) > 1e-12)
            return i + clamp((want - ap) / (an - ap), 0, 1);
        if (abs(an - want) < bd) { bd = abs(an - want); best = i + 1; }
        ap = an;
    }
    return best;
}
// a strand on the rails: across the width by s, spread evenly between the narrowest and widest rail offset (by rail
// index the strands bunched where the card's rim rounds, rails dense, and left its flat faces bare), then t between
// the bottom and the top chain there: the card's volume filled as a section fills it. The rails it lies between are
// picked ONCE, at the middle of the loops, and kept along the whole strand: rails' offsets cross where the rim rounds
// and on the slanted end, and a pick made again at each place jumped between them (strands hooked, t165 round 3)
// t169: the pick depends on the strand alone (s), so a strand makes it once (rail_choose) and places each point with it
// (rail_put); picked again at each of a strand's ~125 path points it was most of a rail lock's regrow
void rail_choose(float rd[]; float ss; int it; float ft; int ib; float fb) {
    int nt = int(rd[0]), nb = int(rd[1]), ns = int(rd[2]);
    float xr = 0.5 * rd[3] * (ns - 1);
    float lo = 1e30, hi = -1e30;
    for (int j = 0; j < nt + nb; j++) {
        float a = rail_a(rd, j, xr, ns);
        lo = min(lo, a);
        hi = max(hi, a);
    }
    float want = lerp(lo, hi, clamp((ss + 1) * 0.5, 0, 1));
    ft = rail_frac(rd, 0, nt, xr, ns, want);
    fb = rail_frac(rd, nt, nb, xr, ns, want);
    it = min(int(floor(ft)), nt - 2);
    ib = min(int(floor(fb)), nb - 2);
}
vector rail_put(float rd[]; float x; int it; float ft; int ib; float fb; float tt; float wm; float tm; int ok;
                vector SP[]; vector SA[]; vector SM[]; float SW[]; float ST[]) {
    int nt = int(rd[0]), ns = int(rd[2]);
    vector top = lerp(rail_at(rd, it, x, ns, wm, tm, ok, SP, SA, SM, SW, ST),
                      rail_at(rd, it + 1, x, ns, wm, tm, ok, SP, SA, SM, SW, ST), ft - it);
    vector bot = lerp(rail_at(rd, nt + ib, x, ns, wm, tm, ok, SP, SA, SM, SW, ST),
                      rail_at(rd, nt + ib + 1, x, ns, wm, tm, ok, SP, SA, SM, SW, ST), fb - ib);
    return lerp(bot, top, clamp((tt + 1) * 0.5, 0, 1));
}
vector rail_place(float rd[]; float x; float ss; float tt; float wm; float tm) {
    int it, ib;
    float ft, fb;
    rail_choose(rd, ss, it, ft, ib, fb);
    vector SP[], SA[], SM[];
    float SW[], ST[];
    int ok = rail_spine(SP, SA, SM, SW, ST);
    return rail_put(rd, x, it, ft, ib, fb, tt, wm, tm, ok, SP, SA, SM, SW, ST);
}
// the place along the rails where the strand joins the lock (u0): where its top rail's u reaches it
float rail_x0(float rd[]; float ss; float u0) {
    int nt = int(rd[0]), ns = int(rd[2]);
    int h = 4 + nt + int(rd[1]);
    int j = int(rint(rail_pick(rd, 0, nt, clamp((ss + 1) * 0.5, 0, 1))));
    float pu = rd[h + j * ns * 3];
    if (u0 <= pu) return 0;
    for (int i = 1; i < ns; i++) {
        float uu = rd[h + (j * ns + i) * 3];
        if (uu >= u0) return i - 1 + (u0 - pu) / max(uu - pu, 1e-9);
        pu = uu;
    }
    return ns - 1;
}
"""

VEX_FIT_ROOT = ("""// place the strand on the lock's own mesh surface (not on a flat ellipse: wide caps like Helen's
// hair_base are curved), from its root on the scalp. (s, t) = where its root sits across the lock
// (root_spread); the mesh offset at (u, s) comes from the surface cloud (input 3), then the lock's
// settings (width_mult, thick_mult, twist_add through the spine's axes) apply; t adds a little volume.
// fit_root runs once per strand (prim wrangle): the root, its placement and how long it takes to reach
// it, the same for all its points; fit_to_lock then places each point (a point wrangle: writing points
// from a prim wrangle was 2.5x slower).
int pr = @primnum;
vector root = v@root_at;                     // where root_place put it
float s = f@fit_s, t = f@fit_t, u0 = f@fit_u0;
""" + _FIT_PARAMS + _FIT_PLACE + VEX_RAIL_FN + """

vector c0 = place(u0, s, t, aw, pz, wm, tm, cm, fl, tmin);
if (prim(1, "rail_n", 0) > 0 && !fl) {       // t165 round 3: a lock with rails joins them there
    float rd[] = prim(1, "rail_d", 0);
    rail_ready(rd);
    c0 = rail_place(rd, rail_x0(rd, s, u0), s, t, wm, tm);
}
// the root stays where hairgen scattered it over the lock's region, at the density set (pulling it under
// the mesh root gathered a 7 x 8 cm region into 1 x 2 cm: Helen's bases 20-30x denser than set, the scalp
// between them bare). The strand converges from it into the lock's shape over a length that grows with
// how far it has to go (root_converge x the offset, at least root_blend of the lock, at most half), so a wide region
// leaves the scalp in a gentle fan, the way hair gathers into a clump, not in a corner.
float pull = clamp(chf("../root_pull"), 0, 1);
float ovw[] = detail(2, "oval_pw");
if (prim(1, "oval_only", 0) && len(ovw) > 0) pull = 0;   // root_pick laid its pull out on the oval (t154 fx2)
if (pull > 0 && nprimitives(2) > 0) {
    int rp; vector ruv;
    xyzdist(2, lerp(root, c0, pull), rp, ruv);
    root = primuv(2, "P", rp, ruv);
}
// a region far wider than its lock (Helen's fringe: 0.8 cm locks on 8 x 8 cm of scalp) leaves roots
// several cm from the mesh: root_reach (cm, 0 = no limit) brings those within reach of their lock
float reach = chf("../root_reach_cm") / max(chf("../unit_cm"), 1e-6);
if (reach > 0 && distance(root, c0) > reach && nprimitives(2) > 0) {
    int rp; vector ruv;
    xyzdist(2, c0 + normalize(root - c0) * reach, rp, ruv);
    root = primuv(2, "P", rp, ruv);
}
float len = max(prim(1, "lock_len", 0) * (1 - u0), 1e-6);    // the strand runs from u0 to the tip
// strands that join along the lock rise to it gently (root_converge 3: at 1, rising straight up 1-2 cm to the
// floating meshes, they crossed the lock in a spike or fuzz, Helen hair_base_08 / 11 / 17); strands that start
// it gather quickly (root_converge_start), so the crown's starts are not fuzzy over their first 3/10
float cv = u0 > 0 ? chf("../root_converge") : chf("../root_converge_start");
float ub = max(chf("../root_blend"), cv * distance(root, c0) / len);
f@fit_blend = clamp(ub, 1e-4, 0.5);                  // never over half the strand
v@fit_c0 = c0; v@fit_root = root;
""") % {"gap": PIECE_GAP, "sheet": SHEET_GAP}

VEX_FIT = ("""// each strand point: the lock's mesh offset at (u, s, t), u running from where the strand joins the lock
// (fit_u0) to its tip, eased from the root over fit_blend of the strand
// Only every other point is looked up on the mesh (two surface lookups a point were 3 s of Helen's cook);
// strand_smooth puts the ones between halfway and blurs along the strand after that
int pr = pointprims(0, @ptnum)[0];
int nv = primvertexcount(0, pr);
int iv = vertexprimindex(0, pointvertex(0, @ptnum));
if (iv %% 2 == 1 && iv < nv - 1) return;
if (prim(1, "rail_n", 0) > 0 && !prim(1, "root_flip", 0)) {     // t165 round 3: strand_smooth lays it out
    // but its root goes where fit_root put it here (strand_smooth_apply leaves point 0 alone): left at hairgen's
    // scatter, a start or far root moved to the lock's start fanned in from there (t168, Helen's hair_bang_07)
    if (iv == 0) @P = prim(0, "fit_root", pr);
    return;
}
float u = nv > 1 ? float(iv) / (nv - 1) : 0.0;
float s = prim(0, "fit_s", pr), t = prim(0, "fit_t", pr), ub = prim(0, "fit_blend", pr);
float u0 = prim(0, "fit_u0", pr);
vector c0 = prim(0, "fit_c0", pr), root = prim(0, "fit_root", pr);
""" + _FIT_PARAMS + _FIT_PLACE + """
@P = (u <= 0 ? c0 : place(lerp(u0, 1, u), s, t, aw, pz, wm, tm, cm, fl, tmin)) + (root - c0) * (1 - smooth(0, ub, u));
""") % {"gap": PIECE_GAP, "sheet": SHEET_GAP}

# note 49: the readers of the footprint test the root oval
VEX_REGION_JOIN = VEX_FP_OUT + VEX_REGION_JOIN
VEX_ROOT_PICK = VEX_FP_OUT + VEX_ROOT_PICK
VEX_ROOT_PLACE = VEX_FP_OUT + VEX_ROOT_PLACE

VEX_TILT_FN = r"""// tilt (v0.2b Edit points redesign, the user 2026-11-30): f[]@edit_tilt on a spine prim, K angles (radians), handle
// k at share k / (K - 1) of the spine's length; between handles the MONOTONE cubic Hermite of logic.tilt_at
// (Fritsch-Carlson slopes: interior 0 where the neighbouring deltas differ in sign or one is 0, else 2ab / (a + b);
// ends delta / 2), so every value between two handles lies between theirs. accept_v02b.py t2 compares it with
// logic.tilt_at. A turn by a tilt is right-handed about the spine's tangentu (root -> tip): lock_axis -> lock_minor.
float tilt_slope(float tl[]; int k) {
    int K = len(tl);
    if (K < 2) return 0;
    if (k <= 0) return (tl[1] - tl[0]) * 0.5;
    if (k >= K - 1) return (tl[K - 1] - tl[K - 2]) * 0.5;
    float a = tl[k] - tl[k - 1], b = tl[k + 1] - tl[k];
    return a * b > 0 ? 2 * a * b / (a + b) : 0;
}
float tilt_at(float tl[]; float u) {
    int K = len(tl);
    if (K == 0) return 0;
    if (K == 1) return tl[0];
    float x = clamp(u, 0, 1) * (K - 1);
    int k = min(int(floor(x)), K - 2);
    float f = x - k, f2 = f * f, f3 = f2 * f;
    return (2 * f3 - 3 * f2 + 1) * tl[k] + (f3 - 2 * f2 + f) * tilt_slope(tl, k)
         + (-2 * f3 + 3 * f2) * tl[k + 1] + (f3 - f2) * tilt_slope(tl, k + 1);
}
// note 28: handles at their own shares sh (prim array edit_share, one a handle); none (or another count) = even, tilt_at
// above unchanged. The same monotone rule on the deltas per share, the Hermite on each segment's own length
// (logic.tilt_at with knots)
float tilt_slope_s(float tl[]; float sh[]; int k) {
    int K = len(tl);
    if (K < 2) return 0;
    if (k <= 0) return (tl[1] - tl[0]) / (sh[1] - sh[0]) * 0.5;
    if (k >= K - 1) return (tl[K - 1] - tl[K - 2]) / (sh[K - 1] - sh[K - 2]) * 0.5;
    float a = (tl[k] - tl[k - 1]) / (sh[k] - sh[k - 1]), b = (tl[k + 1] - tl[k]) / (sh[k + 1] - sh[k]);
    return a * b > 0 ? 2 * a * b / (a + b) : 0;
}
float tilt_at_s(float tl[]; float sh[]; float u) {
    int K = len(tl);
    if (K < 2 || len(sh) != K) return tilt_at(tl, u);
    float x = clamp(u, 0, 1);
    int k = 0;
    while (k < K - 2 && sh[k + 1] <= x) k++;
    float h = sh[k + 1] - sh[k];
    float f = (x - sh[k]) / h, f2 = f * f, f3 = f2 * f;
    return (2 * f3 - 3 * f2 + 1) * tl[k] + (f3 - 2 * f2 + f) * h * tilt_slope_s(tl, sh, k)
         + (-2 * f3 + 3 * f2) * tl[k + 1] + (f3 - f2) * h * tilt_slope_s(tl, sh, k + 1);
}
// arc length share along a spine polyline of each of its points (primuv's u is uniform by vertex: the point at
// parameter u lies on segment floor(u (n - 1)), so its share is the linear mix of its segment ends' shares)
function float[] tilt_shares(int geo; int pr) {
    int pts[] = primpoints(geo, pr);
    int n = len(pts);
    float S[]; resize(S, n);
    if (n == 0) return S;
    S[0] = 0;
    vector pp = point(geo, "P", pts[0]);
    for (int i = 1; i < n; i++) {
        vector q = point(geo, "P", pts[i]);
        S[i] = S[i - 1] + distance(q, pp);
        pp = q;
    }
    float L = max(S[n - 1], 1e-12);
    for (int i = 0; i < n; i++) S[i] /= L;
    return S;
}
float tilt_share(float S[]; float u) {
    int n = len(S);
    if (n < 2) return 0;
    float x = clamp(u, 0, 1) * (n - 1);
    int j = min(int(floor(x)), n - 2);
    return lerp(S[j], S[j + 1], x - j);
}
"""

# the tilt's turn of a strand, AFTER strand_smooth (the user, 2026-11-30: before it the smoothing blurred the back
# lock's 50.6 deg peak to 40.9, t91 S4) and AFTER hairclump (B6', t97 should-fix 9: hairclump builds each clump's
# curve from its strands point by point, so a turn made before it leaked along the lock: a flipped hair_bang_11
# tilted 45 deg at 1/3 turned 8-11 deg at 2/3 and 4/5, where the rule says 0; with clump 0 it read 0.02 / 0.0):
# each point's offset from the spine (spine input 1, u = lerp(u0, 1, i / (n - 1))) turns about the spine's tangent
# by tilt(its share of the spine), faded in from the root as fit_to_lock blends the root (smooth(0, fit_blend,
# i / (n - 1))): the root stays where it was put, the root zone does not swing round the spine. Before Length
# (a length cut moves the points along the strand). No tilt (an empty edit_tilt): the strand exactly as before
VEX_STRAND_TILT = r"""
function vector[] tilt_strand(vector P[]; float u0; float ub) {
    float tl[] = prim(1, "edit_tilt", 0);
    if (len(tl) == 0) return P;
    float sh[] = prim(1, "edit_share", 0);
    int n = len(P);
    if (n < 2) return P;
    float S[] = tilt_shares(1, 0);
    vector Q[] = P;
    for (int i = 1; i < n; i++) {
        float v = float(i) / (n - 1);
        float pu = lerp(u0, 1, v);
        float ang = tilt_at_s(tl, sh, tilt_share(S, pu)) * smooth(0, ub, v);
        if (ang == 0) continue;
        vector c = primuv(1, "P", 0, set(pu, 0, 0));
        vector t = normalize(primuv(1, "tangentu", 0, set(pu, 0, 0)));
        Q[i] = c + qrotate(quaternion(ang, t), P[i] - c);
    }
    return Q;
}
"""

# v0.4 W1, pointed tips (the user, 2026-12-08: "the mesh's tip gathers into a single point"): Hair Clump pulls each
# strand towards its clump's curve all the way to the end, which spread a measured lock's ends 0.2-1.9 cm round the
# card's point (with Clump 0 they met it within 0.04 cm, t156). Over the lock's last MEASURED_TIP_UNCLUMP (by the
# point's place along the lock, u = lerp(u0, 1, i / (n - 1)), as strand_tilt reads it) each point of a measured lock
# goes back to where it was before the clump levels (input 1), smoothly; any other lock: nothing is written
VEX_CLUMP_TIP = """
if (!prim(2, "measured", 0)) return;
float hold = prim(2, "tip_hold", 0);        // t225: an open tip's clumps hold to the strands' ends (tip_profile)
int pts[] = primpoints(0, @primnum);
int pre[] = primpoints(1, @primnum);
int n = len(pts);
if (n < 2 || len(pre) != n) return;
float a = 1.0 - @SHARE@;
float u0 = f@fit_u0;
for (int i = 1; i < n; i++) {
    float w = smooth(a, 1.0, lerp(u0, 1.0, float(i) / (n - 1)));
    if (hold > 0) w *= 1 - hold;
    if (w <= 0) continue;
    vector p0 = point(0, "P", pts[i]), p1 = point(1, "P", pre[i]);
    setpointattrib(0, "P", pts[i], lerp(p0, p1, w));
}
""".replace("@SHARE@", repr(float(config.MEASURED_TIP_UNCLUMP)))

VEX_STRAND_TILT_APPLY = VEX_TILT_FN + VEX_STRAND_TILT + """// strand_tilt (a prim wrangle after hairclump, input 1 the
// lock's spine): no tilt on the lock, nothing is written (the groom as before, byte for byte)
float tl0[] = prim(1, "edit_tilt", 0);
if (len(tl0) == 0) return;
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 2) return;
vector P[]; resize(P, n);
for (int i = 0; i < n; i++) P[i] = point(0, "P", pts[i]);
vector Q[] = tilt_strand(P, f@fit_u0, f@fit_blend);
for (int i = 1; i < n; i++) setpointattrib(0, "P", pts[i], Q[i]);
"""

# t225: a measured lock's open tip (the user, 2026-12-15: the last handle's width and depth open the tip). tip_profile (after
# edit_section, `logic.tip_gain`'s rule) writes on a spine whose last handle has a tip (prim edit_tip: width, depth, -1 not
# set) how much of the section before the tip each station gets back: tip_qw / tip_qd a station, tip_ref the two stations
# they are shares of. Every reader adds (offset there) x q to the offset here, per axis: the strands (strand_tip, and
# Section's own target), the made mesh and the rig mesh, so hair and meshes open alike. The arrays are empty on any other
# lock and every reader then does what it did
VEX_TIP_LIB = r"""
// a station array read at u (uniform by station, as primuv reads the spine)
function float tip_q(float q[]; float u) {
    int n = len(q);
    if (n < 2) return 0;
    float x = clamp(u, 0, 1) * (n - 1);
    int i = min(int(floor(x)), n - 2);
    return lerp(q[i], q[i + 1], x - i);
}
// what the tip adds at u: x and y the offsets where the section is read (width, depth), A and B tip_profile's axes
function vector tip_add(float qw[]; float qd[]; vector A[]; vector B[]; float u; float x; float y) {
    int n = len(qw);
    float g = clamp(u, 0, 1) * (n - 1);
    int i = min(int(floor(g)), n - 2);
    float f = g - i;
    return normalize(lerp(A[i], A[i + 1], f)) * (x * tip_q(qw, u)) + normalize(lerp(B[i], B[i + 1], f)) * (y * tip_q(qd, u));
}
"""

VEX_TIP_PROFILE = r"""// t225 tip_profile: see VEX_TIP_LIB; `logic.tip_gain` is this rule in Python
function float[] tip_gain(float W[]; float v; export int ip) {
    int n = len(W);
    float q[]; resize(q, n);
    int i0 = int(floor(@FROM@ * (n - 1) + 0.5));
    ip = i0;
    for (int i = i0 + 1; i < n; i++) if (W[i] > W[ip]) ip = i;
    if (v < 0 || n < 3 || W[ip] <= 1e-9) return q;
    float own = W[n - 1] / W[ip];
    if (own <= @POINT@ && v <= own) return q;
    int flat = own > @FLAT@;
    if (flat) { ip = i0; own = W[ip] > 1e-9 ? W[n - 1] / W[ip] : 1.0; }
    for (int i = ip + 1; i < n; i++) {
        float ease = flat ? smooth(0, 1, float(i - ip) / (n - 1 - ip))
                          : 1 - clamp((W[i] - W[n - 1]) / (W[ip] - W[n - 1]), 0, 1);
        q[i] = (v - own) * ease;
    }
    return q;
}
f[]@tip_qw = {};
f[]@tip_qd = {};
i[]@tip_ref = {};
f@tip_hold = 0;
v[]@tip_a = {};
v[]@tip_b = {};
float v[] = prim(0, "edit_tip", @primnum);
if (len(v) < 2 || !prim(0, "measured", @primnum)) return;
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 3) return;
int hw = haspointattrib(0, "edit_wf");
float tmin = prim(0, "depth_min", @primnum);
float W[], D[]; resize(W, n); resize(D, n);
for (int i = 0; i < n; i++) {
    float fw = hw ? point(0, "edit_wf", pts[i]) : 1.0, ft = hw ? point(0, "edit_tf", pts[i]) : 1.0;
    float w_ = point(0, "lock_width", pts[i]), d_ = point(0, "lock_thick", pts[i]);
    W[i] = w_ * fw;
    D[i] = max(d_ * ft, tmin * W[i]);
}
int iw, id;
float qw[] = tip_gain(W, v[0], iw), qd[] = tip_gain(D, v[1], id);
float hold = 0;
int any = 0;
foreach (float q; qw) if (q != 0) { any = 1; hold = max(hold, v[0]); break; }
foreach (float q; qd) if (q != 0) { any = 1; hold = max(hold, v[1]); break; }
if (!any) return;                       // a point asked of a pointed card: the lock as it was
// Minimum depth holds on the open tip too: never thinner than that share of its width there
if (D[id] > 1e-9)
    for (int i = 0; i < n; i++)
        if (qw[i] > 0) qd[i] = max(qd[i], (tmin * (W[i] + W[iw] * qw[i]) - D[i]) / D[id]);
f[]@tip_qw = qw;
f[]@tip_qd = qd;
i[]@tip_ref = array(iw, id);
f@tip_hold = smooth(0, @HOLD@, hold);
// the axes the added part lies on, blurred along the lock ([1 2 1], ends kept): a spine that turns sharply before its tip
// folded the open side over
vector A[], B[]; resize(A, n); resize(B, n);
for (int i = 0; i < n; i++) {
    vector t = normalize(vector(point(0, "tangentu", pts[i]))), a = point(0, "lock_axis", pts[i]);
    A[i] = normalize(a - t * dot(a, t));
    B[i] = cross(t, A[i]);
}
for (int it = 0; it < @PASSES@; it++) {
    vector A0[] = A, B0[] = B;
    for (int i = 0; i < n; i++) {
        int p = max(i - 1, 0), q = min(i + 1, n - 1);
        A[i] = normalize(A0[p] + 2 * A0[i] + A0[q]);
        B[i] = normalize(B0[p] + 2 * B0[i] + B0[q]);
    }
}
v[]@tip_a = A;
v[]@tip_b = B;
""".replace("@FROM@", repr(float(config.TIP_BODY_FROM))).replace("@POINT@", repr(float(config.TIP_POINT))) \
    .replace("@FLAT@", repr(float(config.TIP_FLAT))).replace("@HOLD@", repr(float(config.TIP_HOLD))) \
    .replace("@PASSES@", str(int(round(2 * config.TIP_FRAME_SMOOTH ** 2))))

# the strands: each one's own offset from the spine where its section is read (tip_ref), added back by q towards its end.
# A strand that joins the lock past that place (or whose root fan reaches over it) is read where its fan ends, scaled to
# the section there. The root does not move
VEX_STRAND_TIP = VEX_TIP_LIB + r"""// t225 strand_tip (a prim wrangle, input 1 the lock's spine)
float qw[] = prim(1, "tip_qw", 0);
if (len(qw) == 0) return;
float qd[] = prim(1, "tip_qd", 0);
vector A[] = prim(1, "tip_a", 0), B[] = prim(1, "tip_b", 0);
int ref[] = prim(1, "tip_ref", 0);
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 3 || len(ref) < 2) return;
float u0 = f@fit_u0, ub = f@fit_blend;
vector P[]; resize(P, n);
for (int i = 0; i < n; i++) P[i] = point(0, "P", pts[i]);
int hw = haspointattrib(1, "edit_wf");
float tmin = prim(1, "depth_min", 0);
float off[] = array(0.0, 0.0);
for (int ax = 0; ax < 2; ax++) {
    float ur = float(ref[ax]) / (len(qw) - 1);
    float us = clamp(max((ur - u0) / max(1 - u0, 1e-6), ub), 0, 1);
    float x = us * (n - 1);
    int k = min(int(floor(x)), n - 2);
    vector p = lerp(P[k], P[k + 1], x - k);
    float at = lerp(u0, 1, us);
    float size[], at2[] = array(ur, at);
    foreach (float uu; at2) {
        vector uv = set(uu, 0, 0);
        float w = primuv(1, "lock_width", 0, uv), th = primuv(1, "lock_thick", 0, uv);
        if (hw) { w *= primuv(1, "edit_wf", 0, uv); th *= primuv(1, "edit_tf", 0, uv); }
        append(size, ax ? max(th, tmin * w) : w);
    }
    vector uv = set(at, 0, 0);
    vector c = primuv(1, "P", 0, uv), t = normalize(primuv(1, "tangentu", 0, uv)), a = primuv(1, "lock_axis", 0, uv);
    a = normalize(a - t * dot(a, t));
    float o = dot(p - c, ax ? cross(t, a) : a);
    if (at > ur + 1e-5) o = clamp(o * size[0] / max(size[1], 0.05 * size[0]), -size[0], size[0]);
    off[ax] = o;
}
for (int i = 1; i < n; i++) {
    float us = float(i) / (n - 1), u = lerp(u0, 1, us);
    if (tip_q(qw, u) == 0 && tip_q(qd, u) == 0) continue;
    setpointattrib(0, "P", pts[i], P[i] + tip_add(qw, qd, A, B, u, off[0], off[1]) * smooth(0, ub, us));
}
"""

VEX_STRAND_SMOOTH = VEX_RAIL_FN + """// a surface lookup can land on a fold of the flattened mesh and throw one point off (Helen: 2-11 %
// of points bent back over 90 deg). The strand's offset from its lock's spine (smooth already) gets a
// median of 3, which removes single spikes, then a light blur; the root stays.
int pts[] = primpoints(0, @primnum);
int n = len(pts), it = chi("../strand_smooth");
if (prim(1, "rail_n", 0) > 0 && !prim(1, "root_flip", 0) && n > 1) {
    // t165 round 3: a lock with rails, the strand on its rails from its join (no surface lookup: nothing to smooth)
    float rd[] = prim(1, "rail_d", 0);
    rail_ready(rd);
    float wm = prim(1, "width_mult", 0), tm = prim(1, "depth_mult", 0);
    if (wm <= 0) wm = 1;
    if (tm <= 0) tm = 1;
    float s = f@fit_s, t = f@fit_t, ub = f@fit_blend;
    vector c0 = v@fit_c0, root = v@fit_root;
    float x0 = rail_x0(rd, s, f@fit_u0), x1 = rd[2] - 1;
    // the path on the rails at 4 places a rail step, then its points spread evenly along it: a rail that ends on the
    // last loop stands still while its neighbours run on through the tip, and points by rail place bunched there
    int nf = max(2, int(ceil((x1 - x0) * 4)) + 1);
    vector F[]; resize(F, nf);
    float A[]; resize(A, nf);
    int rit, rib;           // not `it`: that is strand_smooth's count above
    float rft, rfb;
    rail_choose(rd, s, rit, rft, rib, rfb);
    vector SP[], SA[], SM[];
    float SW[], ST[];
    int sok = rail_spine(SP, SA, SM, SW, ST);
    for (int i = 0; i < nf; i++)
        F[i] = rail_put(rd, lerp(x0, x1, float(i) / (nf - 1)), rit, rft, rib, rfb, t, wm, tm, sok, SP, SA, SM, SW, ST);
    // past the last loop rails that ended on the slanted end stand while their neighbours run on to the vertex, and a
    // strand between them hooks: its path there is relaxed, its end kept on the end edge
    float xc = rd[3] * (rd[2] - 1);
    for (int pass = 0; pass < 12; pass++) {
        vector G[] = F;
        for (int i = 1; i < nf - 1; i++) {
            float w = smooth(xc - 2, xc, lerp(x0, x1, float(i) / (nf - 1)));
            G[i] = lerp(F[i], (F[i - 1] + F[i + 1]) * 0.5, 0.5 * w);
        }
        F = G;
    }
    for (int i = 0; i < nf; i++)
        A[i] = i ? A[i - 1] + distance(F[i], F[i - 1]) : 0.0;
    float tot = max(A[nf - 1], 1e-12);
    vector R[]; resize(R, n);
    // the root where fit_root put it (root_place's root_at, Root pull / reach), never hairgen's scatter: a start or
    // far root moved to the lock's start kept its scattered place as point 0 and fanned in from it (t168, Helen's
    // hair_bang_07 with Root spread no limit: roots p95 7.6 cm from the lock's root)
    R[0] = root;
    int j = 0;
    for (int i = 1; i < n; i++) {
        float v = float(i) / (n - 1), want = v * tot;
        while (j < nf - 2 && A[j + 1] < want) j++;
        float f = clamp((want - A[j]) / max(A[j + 1] - A[j], 1e-12), 0, 1);
        R[i] = lerp(F[j], F[j + 1], f) + (root - c0) * (1 - smooth(0, ub, v));
    }
    // the root zone relaxed in place as any strand's (below): the root on the skin, the rails already on the card
    int nr0 = max(4, int(ceil(n * 0.2)));
    for (int k = 0; k < it * 2; k++) {
        vector Q[] = R;
        for (int i = 1; i < min(nr0, n - 1); i++) {
            float wgt = 0.5 * (1 - smooth(0, 1, float(i) / nr0));
            Q[i] = lerp(R[i], (R[i - 1] + R[i + 1]) * 0.5, wgt);
        }
        R = Q;
    }
    v[]@smooth_p = R;
    return;
}
// the points fit_to_lock skipped (every other one) go halfway between their neighbours first: this was a
// point wrangle of its own (fit_mid), 5 % of a lock's cook for one line
vector P0[]; resize(P0, n);
for (int i = 0; i < n; i++) P0[i] = point(0, "P", pts[i]);
for (int i = 1; i < n - 1; i += 2) P0[i] = 0.5 * (P0[i - 1] + P0[i + 1]);
if (n < 4 || it <= 0) { v[]@smooth_p = P0; return; }
float u0 = f@fit_u0;                                // the strand runs along the spine from u0
// B7' (t100, item 9): the offset is smoothed as a share of the lock's width there (and back): smoothed in cm, the
// tip's offset was pulled towards the wider one before it (the last point's lerp below, the blur), and a tapering
// lock's strands ended wider than its mesh (hair_bang_11 0.64 against 0.45 cm with strand_smooth 0)
int hw = haspointattrib(1, "edit_wf");
vector O[], S[];
float WN[];
for (int i = 0; i < n; i++) {
    vector uvi = set(lerp(u0, 1, float(i) / (n - 1)), 0, 0);
    vector sp = primuv(1, "P", 0, uvi);
    float wi = primuv(1, "lock_width", 0, uvi) * (hw ? primuv(1, "edit_wf", 0, uvi) : 1.0);
    wi = max(wi, 1e-6);
    vector p = P0[i];
    append(S, sp); append(O, (p - sp) / wi); append(WN, wi);
}
vector M[] = O;
for (int i = 1; i < n - 1; i++) {                  // median of 3, per component
    vector a = O[i - 1], b = O[i], c = O[i + 1], r;
    for (int k = 0; k < 3; k++) {
        float x = a[k], y = b[k], z = c[k];
        r[k] = max(min(x, y), min(max(x, y), z));
    }
    M[i] = r;
}
for (int k = 0; k < it; k++) {
    vector W[] = M;
    for (int i = 1; i < n - 1; i++) W[i] = lerp(M[i], (M[i - 1] + M[i + 1]) * 0.5, 0.5);
    W[n - 1] = lerp(M[n - 1], M[n - 2], 0.25);
    M = W;
}
vector P[]; resize(P, n);
// t202 tip gather: over the last stretch of the lock the strand's offset from the spine eases to TIP_GATHER of
// itself, so the lock's end comes to a point like its mesh (with the roots in order across the whole lock the
// last 4 % of Helen hair_base_03 read 1.50 its mesh's width, Goat hair_neck_11 1.53; limit 1.5)
float tg0 = @TG0@, tgk = @TGK@;
for (int i = 0; i < n; i++) {
    float ui = lerp(u0, 1, float(i) / (n - 1));
    P[i] = i == 0 ? P0[0] : S[i] + M[i] * WN[i] * lerp(1.0, tgk, smooth(tg0, 1.0, ui));
}
// the root sits on the scalp while the next points already follow the mesh: the first joint was the
// sharpest corner of most strands (Helen: 5 % of points in the first 5 % bent over 60 deg). The first
// fifth of the strand is relaxed in place, root held, fading out along it (a hard stop made its own
// corner where the relaxed part met the rest), so the strand leaves the scalp on a curve.
// The blur shrinks: it pulls the first fifth towards the inside of a bend (hair_bang_02 / _12 / back_08 0.67-0.71
// cm off the section's centre at the root, W2 phase A). Taubin's two steps (lambda 0.5 / mu -0.53) halve that but
// keep a corner where the relax fades on the floating base caps (hair_base_01 kink p95 33 -> 72 deg at 4x the
// passes, 70-106 at 1x-16x, at 0.06-0.19 of the strand): not used (W2B, plan "W2 phase B part 1").
int nr = max(4, int(ceil(n * 0.2)));
for (int k = 0; k < it * 2; k++) {
    vector Q[] = P;
    for (int i = 1; i < min(nr, n - 1); i++) {
        float wgt = 0.5 * (1 - smooth(0, 1, float(i) / nr));
        Q[i] = lerp(P[i], (P[i - 1] + P[i + 1]) * 0.5, wgt);
    }
    P = Q;
}
// the new positions as one array on the strand; strand_smooth_apply (a point wrangle) writes them: a
// setpointattrib per point from this prim wrangle is applied one by one after the threads are done, and
// was most of this node's time
v[]@smooth_p = P;
""".replace("@TG0@", repr(float(config.TIP_GATHER_FROM))).replace("@TGK@", repr(float(config.TIP_GATHER)))

VEX_STRAND_SMOOTH_APPLY = """// each point takes its place from its strand's smooth_p (strand_smooth); the root stays
int pr = pointprims(0, @ptnum)[0];
int iv = vertexprimindex(0, pointvertex(0, @ptnum));
if (iv < 1) return;
vector q[] = prim(0, "smooth_p", pr);
if (iv < len(q)) @P = q[iv];
"""

VEX_STRAND_TAGS = """// lock attributes on every strand (no display colour or visibility: those change without a recook,
// so they are not in the lock's cache key; hair_color looks the colour up after the cache)
i@lock_id = prim(1, "lock_id", 0);
s@name = prim(1, "name", 0);
s@group = prim(1, "group", 0);
i@clumpid = i@lock_id;
f@clumpblend = 0;   // each Clump effect of the stack writes its own (hairclump's blend)
"""


# ---------------------------------------------------------------------------------------------------------------------
# v0.3 effects stack (docs/plans/grooming_v0_3.md; S1's feedback loop, S2's effects, S3's influence, S4's section).
# The lock's resolved stack reaches the loop as prim arrays on its keyed spine (apps/houdini/grooming_fx.cook_fx_stack,
# tools/fx/grooming/effects_net.py: fx_n, fx_kind, fx_p (FX_STRIDE floats an effect), fx_s, fx_r, fx_sec_*). A
# For-Each in feedback mode runs fx_n passes over the strands; `fx_cur` puts the pass's record on a detail (fx_k, fx_p,
# fx_s0.., fx_r) and a Switch by kind cooks only that effect's nodes. Every effect node reads its record from input 1
# (fx_cur) and an effect's painted layer at the strand's root from input 2 (the lock's region cut, `fx_w_<id>`).
# ---------------------------------------------------------------------------------------------------------------------
# kept on the cached strands for grooming-check (the lead's call for B4): never on output 1 (groom_attribs, the
# capture loads keep the contract only)
# fit_u0 (the lead, 2026-12-04): a point's u along the lock is lerp(fit_u0, 1, i / (n - 1)) as Section placed it (by
# point index: exact while no later effect resamples or cuts the strand)
CACHE_KEEP_ATTRIBS = ("fit_blend", "fit_u0")   # clumpid2 / clumpid3 are not in LOOP_ONLY_ATTRIBS: nothing deletes them
FX_STRIDE = effects_net.STRIDE
FX_P0 = effects_net.P0
FX_STR = effects_net.STR_STRIDE

VEX_FX_LIB = r"""
#define FX_P0 %(p0)d
// a ramp of the lock's stack (fx_r: u, v pairs from `off`, `nk` keys; unit 1 = u in scene units from the root, else
// the arc share), linear between pairs, held past the ends (effects.ramp_at). No ramp (off < 0): 1
float fx_ramp(float R[]; float off; float nk; float unit; float s; float L) {
    if (off < 0 || nk < 1) return 1.0;
    float x = unit > 0.5 ? s : (L > 0 ? s / L : 0.0);
    int o = int(off), n = int(nk);
    if (x <= R[o]) return R[o + 1];
    if (!(x <= R[o + 2 * n - 2])) return R[o + 2 * n - 1];
    int a = 0, b = n - 1;       // the first pair at or past x: a curve has hundreds
    while (b - a > 1) {
        int m = (a + b) / 2;
        if (x <= R[o + 2 * m]) b = m; else a = m;
    }
    float u0 = R[o + 2 * b - 2], u1 = R[o + 2 * b];
    float t = u1 > u0 ? (x - u0) / (u1 - u0) : 1.0;
    return lerp(R[o + 2 * b - 1], R[o + 2 * b + 1], t);
}
float fx_rand(float key; float seed; float salt) {
    float r = rand(set(key, seed, salt));
    return r;
}
// the strand's finest clump (clumpid3 > clumpid2 > clumpid; before any Clump, clumpid is the lock's id)
int fx_clump_of(int pr) {
    if (hasprimattrib(0, "clumpid3")) return prim(0, "clumpid3", pr);
    if (hasprimattrib(0, "clumpid2")) return prim(0, "clumpid2", pr);
    if (hasprimattrib(0, "clumpid")) return prim(0, "clumpid", pr);
    return 0;
}
// the key of a strand's random draw (t251): its own, or with `per` 1 its clump's, so a clump's strands draw alike
// (Length / Frizz "per clump"; 1 only where a Clump ran before, effects_net.pack_lock). Curl's clump key, the same
float fx_rkey(int lid; int pr; float per) {
    if (per > 0.5) return lid * 7919.0 + fx_clump_of(pr) * 3.17 + 0.5;
    return lid * 7919.0 + pr;
}
// the strand's weight before its ramp (plan section 3): opacity x the painted layer at its root x pick(amount, a
// random draw per strand and seed); `var`, its strength factor from variation. Exactly 1 / 1 for a base effect with
// no influence, so the v0.2b numbers pass through unchanged (byte-equal)
float fx_strand_w(float p[]; int lid; int pr; vector root; int cut; export float var) {
    var = 1.0;
    float key = lid * 7919.0 + pr;
    if (p[1] < 1.0 && fx_rand(key, p[3], 1.0) >= p[1]) return 0.0;
    if (p[2] > 0.0) var = 1.0 + p[2] * (2.0 * fx_rand(key, p[3], 2.0) - 1.0);
    float w = p[0];
    if (p[4] >= 0.0) {
        string a = "fx_w_" + itoa(int(p[4]));
        int sp; vector suv;
        xyzdist(cut, root, sp, suv);
        float lw = sp >= 0 ? primuv(cut, a, sp, suv) : 0.0;
        w *= lw;
    }
    return w;
}
function float[] fx_arclen(vector P[]) {
    float s[]; resize(s, len(P));
    for (int i = 1; i < len(P); i++) s[i] = s[i - 1] + distance(P[i], P[i - 1]);
    return s;
}
function vector[] fx_tangents(vector P[]) {
    int n = len(P);
    vector T[]; resize(T, n);
    for (int i = 0; i < n; i++) T[i] = normalize(P[min(i + 1, n - 1)] - P[max(i - 1, 0)]);
    return T;
}
// a rotation-minimising frame along the strand from a first axis `a0` (projection transport)
function vector[] fx_frame(vector T[]; vector a0) {
    int n = len(T);
    vector N[]; resize(N, n);
    vector a = a0 - T[0] * dot(a0, T[0]);
    if (length(a) < 1e-6) { a = abs(T[0].y) < 0.9 ? set(0, 1, 0) : set(1, 0, 0); a -= T[0] * dot(a, T[0]); }
    N[0] = normalize(a);
    for (int i = 1; i < n; i++) {
        vector m = N[i - 1] - T[i] * dot(N[i - 1], T[i]);
        N[i] = length(m) > 1e-9 ? normalize(m) : N[i - 1];
    }
    return N;
}
""" % {"p0": FX_P0}

VEX_FX_CUR = r"""// this pass of the stack (feedback For-Each, input 0 its metadata, input 1 the lock's spine): the effect's record on
// the detail, read by the effect's nodes (VEX: fx_p / fx_r; hscript: fx_s<k>, fx_levels, fx_stray_*)
// a lock whose strands under its top effect were loaded (fx_start = fx_n - 1) runs only that effect
int start = prim(1, "fx_start", 0);
int it = detail(0, "iteration", 0) + start;
int K[] = prim(1, "fx_kind", 0);
// fx_prefix_tap keeps the strands (a lock with 2 effects or more): 1 after the pass under the top effect (a lock grown
// in full), the next edit of the top effect starts there; 2 after the top effect, under the lock's full key, so an
// effect ADDED on top finds the strands under it
string pk = prim(1, "fx_prefix_key", 0);
i@fx_tap = pk == "" ? 0 : it == len(K) - 1 ? 2 : (start == 0 && it == len(K) - 2) ? 1 : 0;
float A[] = prim(1, "fx_p", 0);
string S[] = prim(1, "fx_s", 0);
i@fx_k = it < len(K) ? K[it] : 0;
i@fx_drag = prim(1, "drag_seg", 0);      // a slider drag's preview (DRAG_SEGMENTS points): Curl resamples lighter
float p[]; resize(p, %(stride)d);
for (int j = 0; j < %(stride)d; j++) { int k = it * %(stride)d + j; p[j] = k < len(A) ? A[k] : 0.0; }
f[]@fx_p = p;
for (int j = 0; j < %(nstr)d; j++) { int k = it * %(nstr)d + j; setdetailattrib(0, "fx_s" + itoa(j), k < len(S) ? S[k] : "0"); }
float R[] = prim(1, "fx_r", 0);
f[]@fx_r = R;
f@fx_levels = p[%(p0)d];
f@fx_stray_amount = p[%(p0)d + 2];
f@fx_stray_rate = p[%(p0)d + 3];
f@fx_preserve = p[%(p0)d + 4];
// t225: a measured lock's open tip: Preserve length took the sideways pull off the strands' ends, up to 3.4 cm on Helen
// hair_base_08 opened to 1 (a shorter lock, each clump's ends ragged). At a point the ends meet whatever it does
float hold = prim(1, "tip_hold", 0);
if (hold > 0) f@fx_preserve = 0;
f@fx_crossover = p[%(p0)d + 5];
// each clump level's Profile (effects_net._profile: the offset in fx_r of its %(pk)d points, (u, v, basis) each) for
// Hair Clump's Clump Profile ramp. Read by hscript in each level's hairclump (`fx_pf<level>`)
for (int L = 0; L < 3; L++) {
    int off = int(p[%(p0)d + 9 + L]);
    int nk = int(p[%(p0)d + 12 + L]);
    float pf[]; resize(pf, 3 * %(pk)d);
    for (int i = 0; i < %(pk)d; i++) {
        int j = off + 3 * i;
        int ok = nk > i && j + 2 < len(R);
        pf[3 * i] = ok ? R[j] : float(i) / (%(pk)d - 1);
        pf[3 * i + 1] = ok ? R[j + 1] : 1.0;
        pf[3 * i + 2] = ok ? R[j + 2] : 1.0;
    }
    setdetailattrib(0, "fx_pf" + itoa(L), pf);
}
""" % {"stride": FX_STRIDE, "nstr": FX_STR, "p0": FX_P0, "pk": config.CLUMP_PROFILE_SLOTS}

# W3: the top effect's pass, run apart from the loop over the passes under it (`_effects_stack`): the pass is the last
# of the stack, whatever was loaded (fx_start)
VEX_FX_CUR_TOP = VEX_FX_CUR.replace('int it = detail(0, "iteration", 0) + start;',
                                    'int KN[] = prim(1, "fx_kind", 0); int it = len(KN) - 1;')
assert VEX_FX_CUR_TOP != VEX_FX_CUR

VEX_FX_CLUMP = VEX_FX_LIB + r"""// Clump (hairclump::2.0 per level after this): each strand's blend = the effect's blend (the base: the lock's clump
// setting, as strand_tags wrote it) x its weight x variation
float p[] = detail(1, "fx_p");
float var;
vector root = point(0, "P", primpoint(0, @primnum, 0));
float w = fx_strand_w(p, i@lock_id, @primnum, root, 2, var);
f@clumpblend = clamp(p[FX_P0 + 1] * var * w, 0.0, 1.0);
"""

VEX_FX_CLUMP_RAMP = VEX_FX_LIB + r"""// Clump's ramp along the strand: Hair Clump has one blend a strand and no curve for it, so each point goes back
// towards its place before Clump (input 1) by 1 - the ramp. After the last level, as a level works on the one before it
int pts[] = primpoints(0, @primnum), pre[] = primpoints(1, @primnum);
int n = len(pts);
if (n < 2 || len(pre) != n) return;
float p[] = detail(2, "fx_p"), R[] = detail(2, "fx_r");
vector P[];
foreach (int q; pre) { vector pp = point(1, "P", q); append(P, pp); }
float s[] = fx_arclen(P);
for (int i = 0; i < n; i++) {
    vector c = point(0, "P", pts[i]);
    setpointattrib(0, "P", pts[i], lerp(P[i], c, fx_ramp(R, p[5], p[6], p[7], s[i], s[n - 1])));
}
"""

VEX_FX_LENGTH = VEX_FX_LIB + r"""// Length (v0.2b's length_mult cut, then Set Length's modes): multiply by `value`, or set / add / subtract a length;
// cut or extend along the strand (v0.2b's code, unchanged), or scale about the root; a factor per strand between
// random_min and random_max (one a clump with per clump, t251); strands shorter than cull_below go
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 2) return;
float p[] = detail(1, "fx_p");
float var;
float w = fx_strand_w(p, i@lock_id, @primnum, point(0, "P", pts[0]), 2, var);
if (w <= 0) return;
// a Length (not a classic one, converted from an older groom): only this strand's factor here; fx_length_points places every point by
// arc length on its own (primuvconvert), in parallel. The cut-or-extend loop below cost ~330 ns a point on a curled
// lock's 200-point strands, 0.3 s of a 0.42 s edit (t113 should fix 3). A classic Length keeps v0.2b's code (byte-equal)
if (p[9] < 0.5) {
    int mode = int(p[FX_P0]);
    float lm = p[FX_P0 + 2];
    float total = primintrinsic(0, "measuredperimeter", @primnum);
    if (mode != 0) {
        float tg = mode == 1 ? lm : mode == 2 ? total + lm : total - lm;
        lm = total > 0 ? max(tg, 0.0) / total : 1.0;
    }
    if (p[FX_P0 + 3] != 1 || p[FX_P0 + 4] != 1)
        lm *= lerp(p[FX_P0 + 3], p[FX_P0 + 4], fx_rand(fx_rkey(i@lock_id, @primnum, p[FX_P0 + 6]), p[3], 5.0));
    if (var != 1) lm = 1 + (lm - 1) * var;
    if (w != 1) lm = 1 + (lm - 1) * w;
    if (p[FX_P0 + 5] > 0 && total * lm < p[FX_P0 + 5]) { removeprim(0, @primnum, 1); return; }
    if (!(abs(lm - 1) > 1e-4 && lm > 0)) return;
    f@fx_lm = lm;
    i@fx_lscale = p[FX_P0 + 1] > 0.5;
    return;
}
vector P[];
foreach (int q; pts) { vector pp = point(0, "P", q); append(P, pp); }
int mode = int(p[FX_P0]);
float lm = p[FX_P0 + 2];
float total = -1;
if (mode != 0 || p[FX_P0 + 5] > 0) {
    total = 0;
    for (int i = 1; i < n; i++) total += distance(P[i], P[i - 1]);
}
if (mode != 0) {
    float tg = mode == 1 ? lm : mode == 2 ? total + lm : total - lm;
    lm = total > 0 ? max(tg, 0.0) / total : 1.0;
}
if (p[FX_P0 + 3] != 1 || p[FX_P0 + 4] != 1)
    lm *= lerp(p[FX_P0 + 3], p[FX_P0 + 4], fx_rand(fx_rkey(i@lock_id, @primnum, p[FX_P0 + 6]), p[3], 5.0));
if (var != 1) lm = 1 + (lm - 1) * var;
if (w != 1) lm = 1 + (lm - 1) * w;
if (p[FX_P0 + 5] > 0 && total * lm < p[FX_P0 + 5]) { removeprim(0, @primnum, 1); return; }
// nothing to cut or extend (the default): the strand stays as it is
if (!(abs(lm - 1) > 1e-4 && lm > 0)) return;
vector Q[]; resize(Q, n);
if (p[FX_P0 + 1] > 0.5) {
    for (int i = 0; i < n; i++) Q[i] = P[0] + (P[i] - P[0]) * lm;
} else {
    float cl[]; resize(cl, n);
    for (int i = 1; i < n; i++) cl[i] = cl[i - 1] + distance(P[i], P[i - 1]);
    float tot = cl[n - 1];
    vector tipdir = normalize(P[n - 1] - P[n - 2]);
    int j = 0;
    for (int i = 0; i < n; i++) {
        float s = tot * lm * i / (n - 1);
        if (s >= tot) { Q[i] = P[n - 1] + tipdir * (s - tot); continue; }
        while (j < n - 2 && cl[j + 1] < s) j++;
        float seg = cl[j + 1] - cl[j];
        Q[i] = lerp(P[j], P[j + 1], seg > 0 ? (s - cl[j]) / seg : 0.0);
    }
}
for (int i = 0; i < n; i++) setpointattrib(0, "P", pts[i], Q[i]);
"""

VEX_FX_LENGTH_POINTS = r"""#include <math.h>
// an added Length's cut-or-extend, point by point (fx_length left the strand's factor fx_lm): the point at share
// i / (n - 1) goes to arc length lm x that share of the strand, past the tip straight on along the last segment; or
// scaled about the root. A strand without fx_lm (the base Length, or nothing to do) is left as it is
int pr = pointprims(0, @ptnum)[0];
float lm = prim(0, "fx_lm", pr);
if (lm == 0) return;
int n = primvertexcount(0, pr);
int iv = vertexprimindex(0, pointvertex(0, @ptnum));
if (iv == 0 || n < 2) return;
if (prim(0, "fx_lscale", pr)) {
    vector r0 = point(0, "P", primpoint(0, pr, 0));
    @P = r0 + (@P - r0) * lm;
    return;
}
float tot = primintrinsic(0, "measuredperimeter", pr);
float s = tot * lm * iv / (n - 1);
if (s >= tot) {
    vector a = point(0, "P", primpoint(0, pr, n - 1)), b = point(0, "P", primpoint(0, pr, n - 2));
    @P = a + normalize(a - b) * (s - tot);
    return;
}
vector uv = primuvconvert(0, set(tot > 0 ? s / tot : 0.0, 0, 0), pr, PRIMUV_UNITLEN_TO_UNIT);
@P = primuv(0, "P", pr, uv);
"""

VEX_FX_FRIZZ = VEX_FX_LIB + r"""// Frizz (v0.2b's frizz noise, unchanged): across the strand, growing to the tip (tip_bias 1 = linear), amplitude
// x the lock's frizz (the base) or `value`, frequency in cycles over the strand; per clump (t251) the same wave on a
// clump's strands at the same u, across each strand's own tangent
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 2) return;
float p[] = detail(1, "fx_p");
float fr = p[FX_P0 + 4];
if (!(fr > 0)) return;
float var;
vector P[];
foreach (int q; pts) { vector pp = point(0, "P", q); append(P, pp); }
float w = fx_strand_w(p, i@lock_id, @primnum, P[0], 2, var);
if (w <= 0) return;
float amp = p[FX_P0] * fr, fq = p[FX_P0 + 1];
if (var != 1) amp *= var;
if (w != 1) amp *= w;
if (p[FX_P0 + 2] > 0) fq *= 1 + p[FX_P0 + 2] * (2 * fx_rand(fx_rkey(i@lock_id, @primnum, p[FX_P0 + 5]), p[3], 6.0) - 1);
// per clump (t251): the noise's frequency, phase and direction from the clump, so its strands wave as one body
float nk = @primnum * 1.37;
if (p[FX_P0 + 5] > 0.5) nk = fx_clump_of(@primnum) * 1.37 + 0.5;
float R[] = detail(1, "fx_r");
int hr = p[5] >= 0;
float s[];
float L = 0;
if (hr) { s = fx_arclen(P); L = s[n - 1]; }
float tb = p[FX_P0 + 3];
vector Q[] = P;
for (int i = 1; i < n; i++) {
    float u = float(i) / (n - 1);
    vector tg = normalize(P[min(i + 1, n - 1)] - P[i - 1]);
    vector nz = noise(set(u * fq, nk, i@lock_id * 0.71));
    nz -= {0.5, 0.5, 0.5};
    nz -= tg * dot(nz, tg);
    float g = tb == 1 ? u : pow(u, tb);
    float a = amp;
    if (hr) a *= fx_ramp(R, p[5], p[6], p[7], s[i], L);
    Q[i] = P[i] + nz * (2 * a * g);
}
for (int i = 0; i < n; i++) setpointattrib(0, "P", pts[i], Q[i]);
"""

VEX_FX_CURL_RULE = VEX_FX_LIB + r"""// Curl's points (S2, Q16 B): a strand the curl reaches gets ceil(length x turns x 16) segments when it has fewer (at
// most 400 points); the others keep their points
i@num_segments = 0;
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 2) return;
float p[] = detail(1, "fx_p");
float var;
vector P[];
foreach (int q; pts) { vector pp = point(0, "P", q); append(P, pp); }
if (fx_strand_w(p, i@lock_id, @primnum, P[0], 2, var) <= 0) return;
float L = 0;
for (int i = 1; i < n; i++) L += distance(P[i], P[i - 1]);
// while a slider drags the lock (drag_seg: DRAG_SEGMENTS points a strand) the preview takes fewer points a turn; the
// release grows it at the full rule (t109 round 2: a tick on a curled hair_back_05 took 0.35-0.49 s, limit 0.3)
float ppt = detail(1, "fx_drag", 0) > 0 ? p[FX_P0 + 17] : p[FX_P0 + 13];
int need = int(ceil(L * p[FX_P0 + 16] * ppt - 1e-6));
int cap = int(p[FX_P0 + 14]) - 1;
need = min(need, cap);
if (need > n - 1) { i@num_segments = need; setprimgroup(0, "fx_res", @primnum, 1); }
"""

VEX_FX_CURL = VEX_FX_LIB + VEX_DET_COSSIN + r"""// Curl (S2): a helix around the strand in a rotation-minimising frame, root faded in. Per clump (S2: a phase per
// strand reads as fuzz): the frame's first axis and the phase come from the strand's clump (its finest level), so a
// clump's strands curl together into a ringlet; phase_random scatters each strand's phase. direction "axis": the
// frame's first axis is the fixed axis across the strand. Radius and turns ramps along the strand.
// cos / sin by det_cossin (+ and * only) and the random axis by its own uniform-sphere mapping on it, not VEX's cos() /
// sin() / sample_direction_uniform(): they gave a value 1 ulp off in some processes, so curl_axis / curl_phase_random
// took one of two or three byte states run to run (072's trace, 2026-12-07; spine_smooth's same cause, d6a4948)
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 3) return;
float p[] = detail(1, "fx_p");
float R[] = detail(1, "fx_r");
float var;
vector P[];
foreach (int q; pts) { vector pp = point(0, "P", q); append(P, pp); }
float w = fx_strand_w(p, i@lock_id, @primnum, P[0], 2, var);
if (w <= 0) return;
float s[] = fx_arclen(P);
float L = s[n - 1];
vector T[] = fx_tangents(P);
int cid = 0;
if (hasprimattrib(0, "clumpid3")) cid = prim(0, "clumpid3", @primnum);
else if (hasprimattrib(0, "clumpid2")) cid = prim(0, "clumpid2", @primnum);
else if (hasprimattrib(0, "clumpid")) cid = prim(0, "clumpid", @primnum);
float ckey = i@lock_id * 7919.0 + cid * 3.17 + 0.5;
vector a0;
if (p[FX_P0 + 2] > 0.5) a0 = set(p[FX_P0 + 3], p[FX_P0 + 4], p[FX_P0 + 5]);
else {
    float uz = 1.0 - 2.0 * fx_rand(ckey, p[3], 8.0);           // sample_direction_uniform(u): z = 1 - 2 u.y,
    vector2 cs0 = det_cossin(2 * M_PI * fx_rand(ckey, p[3], 7.0));  // phase 2 pi u.x (checked in hython)
    float rxy = sqrt(max(0.0, 1.0 - uz * uz));
    a0 = set(rxy * cs0.x, rxy * cs0.y, uz);
}
vector N[] = fx_frame(T, a0);
float ph = 2 * M_PI * fx_rand(ckey, p[3], 3.0);
if (p[FX_P0 + 6] > 0) ph += p[FX_P0 + 6] * 2 * M_PI * fx_rand(i@lock_id * 7919.0 + @primnum, p[3], 4.0);
float rad = p[FX_P0] * var, F = p[FX_P0 + 1];
float th = ph;
for (int i = 1; i < n; i++) {
    float ds = s[i] - s[i - 1];
    th += 2 * M_PI * F * fx_ramp(R, p[FX_P0 + 10], p[FX_P0 + 11], p[FX_P0 + 12], 0.5 * (s[i] + s[i - 1]), L) * ds;
    float rr = fx_ramp(R, p[FX_P0 + 7], p[FX_P0 + 8], p[FX_P0 + 9], s[i], L);
    float wi = w * fx_ramp(R, p[5], p[6], p[7], s[i], L) * smooth(0.0, p[FX_P0 + 15], s[i]);
    vector B = cross(T[i], N[i]);
    vector2 cs = det_cossin(th);
    setpointattrib(0, "P", pts[i], P[i] + rad * rr * wi * (cs.x * N[i] + cs.y * B));
}
"""

VEX_FX_KINK = VEX_FX_LIB + r"""// Kink (C4D's, S2): noise across the strand on its frame's two axes, each with its own frequency per length; the
// amplitude is the per-strand p95 offset (noise x 2.18), the same all along after the root fade, so the shape stays.
// Limit frequency (on by default): at most 1 / (2.7 x the strand's segment), what its points carry
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 3) return;
float p[] = detail(1, "fx_p");
float R[] = detail(1, "fx_r");
float var;
vector P[];
foreach (int q; pts) { vector pp = point(0, "P", q); append(P, pp); }
float w = fx_strand_w(p, i@lock_id, @primnum, P[0], 2, var);
if (w <= 0) return;
float s[] = fx_arclen(P);
float L = s[n - 1];
vector T[] = fx_tangents(P);
vector N[] = fx_frame(T, {0, 1, 0});
float A = p[FX_P0] * var;
float fx = p[FX_P0 + 1], fy = p[FX_P0 + 2];
float seg = L / (n - 1);
if (p[FX_P0 + 3] > 0.5 && seg > 0) { float fm = 1.0 / (p[FX_P0 + 4] * seg); fx = min(fx, fm); fy = min(fy, fm); }
// the gain follows the noise cycles the strand spans (effects_net.kink_gain: fewer cycles reach less of the amplitude)
float cyc = max(0.5 * (fx + fy) * L, p[FX_P0 + 8]);
A /= 1.0 - p[FX_P0 + 6] * exp(-sqrt(cyc / p[FX_P0 + 7]));
float o = fx_rand(i@lock_id * 7919.0 + @primnum, p[3], 4.0) * 97.0;
for (int i = 1; i < n; i++) {
    vector B = cross(T[i], N[i]);
    float nx = noise(set(s[i] * fx, o, 0.37));
    float ny = noise(set(s[i] * fy, o + 31.7, 5.11));
    float wi = w * fx_ramp(R, p[5], p[6], p[7], s[i], L) * smooth(0.0, p[FX_P0 + 5], s[i]);
    setpointattrib(0, "P", pts[i], P[i] + A * wi * (2.0 * (nx - 0.5) * N[i] + 2.0 * (ny - 0.5) * B));
}
"""

VEX_FX_BEND = VEX_FX_LIB + VEX_DET_COSSIN + r"""// Bend (S2), segment lengths kept: past `start`, each segment turns by angle x its place (or the stiffness ramp).
// down: about its own axis toward world down, softly (it nears down, never passes it: a hard stop hung the lock flat);
// lock_width / lock_thick: about the lock's width / thickness axis at the strand's join (input 3, the spine);
// random: about one random axis across the strand
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 3) return;
float p[] = detail(1, "fx_p");
float R[] = detail(1, "fx_r");
float var;
vector P[];
foreach (int q; pts) { vector pp = point(0, "P", q); append(P, pp); }
float w = fx_strand_w(p, i@lock_id, @primnum, P[0], 2, var);
if (w <= 0) return;
float s[] = fx_arclen(P);
float L = s[n - 1];
float ANG = p[FX_P0] * var;
int mode = int(p[FX_P0 + 1]);
float s0 = p[FX_P0 + 2] * L;
int k = 0;
while (k < n - 2 && s[k + 1] <= s0) k++;
vector t0 = normalize(P[k + 1] - P[k]);
vector down = {0, -1, 0};
vector ax = {0, 0, 0};
if (mode == 1 || mode == 2) {
    vector uv = set(prim(0, "fit_u0", @primnum), 0, 0);
    vector a = primuv(3, "lock_axis", 0, uv), t = normalize(primuv(3, "tangentu", 0, uv));
    a = normalize(a - t * dot(a, t));
    ax = mode == 1 ? a : cross(t, a);
} else if (mode == 3) {
    float key = i@lock_id * 7919.0 + @primnum;
    // sample_direction_uniform(u) (z = 1 - 2 u.y, phase 2 pi u.x) by det_cossin: as Curl, VEX's sin / cos took 1 ulp
    // off in some processes (bend_random: two byte states run to run, 072's trace 2026-12-07)
    float uz = 1.0 - 2.0 * fx_rand(key, p[3], 10.0);
    vector2 cs0 = det_cossin(2 * M_PI * fx_rand(key, p[3], 9.0));
    float rxy = sqrt(max(0.0, 1.0 - uz * uz));
    vector d = set(rxy * cs0.x, rxy * cs0.y, uz);
    ax = d - t0 * dot(d, t0);
}
if (mode != 0) {
    if (length(ax) < 1e-6) return;
    ax = normalize(ax);
}
vector Q[] = P;
for (int i = k; i < n - 1; i++) {
    vector d = P[i + 1] - P[i];
    float f = clamp((s[i + 1] - s0) / max(L - s0, 1e-9), 0.0, 1.0);
    float prof = p[FX_P0 + 3] >= 0 ? fx_ramp(R, p[FX_P0 + 3], p[FX_P0 + 4], p[FX_P0 + 5], s[i + 1], L) * f : f;
    float th = ANG * prof * w * fx_ramp(R, p[5], p[6], p[7], s[i + 1], L);
    vector a = ax;
    if (mode == 0) {
        a = cross(d, down);
        float al = length(a);
        if (al < 1e-9) { Q[i + 1] = Q[i] + d; continue; }
        a /= al;
        float to = acos(clamp(dot(normalize(d), down), -1.0, 1.0));
        if (th > 0) th = to * (1 - exp(-th / max(to, 1e-6)));
    }
    vector2 cs = det_cossin(th);                 // rotate(m, th, a) as Rodrigues on det_cossin (+ and * only)
    Q[i + 1] = Q[i] + d * cs.x + cross(a, d) * cs.y + a * dot(a, d) * (1.0 - cs.x);
}
for (int i = k + 1; i < n; i++) setpointattrib(0, "P", pts[i], Q[i]);
"""

# Section shape (S4, Q10-Q15): the keys' polar tables on the spine (fx_sec_u, fx_sec_a, fx_sec_R at SECTION_RAYS)
VEX_FX_SECTION_LIB = VEX_TIP_LIB + r"""
#define KR @RAYS@
// the lock's section box about the spine at uu (as made_mesh builds it): x0..x1 across the width, y0..y1 through
function float[] sec_box(int sp; float uu; int drawn_lk) {
    vector uv = set(uu, 0, 0);
    float fw = 1, ft = 1;
    if (haspointattrib(sp, "edit_wf")) { fw = primuv(sp, "edit_wf", 0, uv); ft = primuv(sp, "edit_tf", 0, uv); }
    float tmin = prim(sp, "depth_min", 0);
    float w = primuv(sp, "lock_width", 0, uv) * fw, th = max(primuv(sp, "lock_thick", 0, uv) * ft, tmin * w);
    float x0 = -0.5 * w, x1 = 0.5 * w, y0 = -0.5 * th, y1 = 0.5 * th;
    if (haspointattrib(sp, "mesh_alo") && !drawn_lk) {
        float elo = primuv(sp, "mesh_alo", 0, uv), ehi = primuv(sp, "mesh_ahi", 0, uv);
        if (ehi > elo) {
            float wm_ = prim(sp, "width_mult", 0), tm_ = prim(sp, "depth_mult", 0);
            if (wm_ <= 0) wm_ = 1;
            if (tm_ <= 0) tm_ = 1;
            x0 = min(x0, elo * wm_ * fw); x1 = max(x1, ehi * wm_ * fw);
            y0 = min(y0, primuv(sp, "mesh_mlo", 0, uv) * tm_ * ft); y1 = max(y1, primuv(sp, "mesh_mhi", 0, uv) * tm_ * ft);
            float want = tmin * (x1 - x0);
            if (y1 - y0 < want) { float mid = 0.5 * (y0 + y1); y0 = mid - 0.5 * want; y1 = mid + 0.5 * want; }
        }
    }
    if (haspointattrib(sp, "meas_cx")) {        // v0.4 W1: a measured lock's section about its card's centre
        float mx = primuv(sp, "meas_cx", 0, uv) * 0.5 * (x1 - x0), my = primuv(sp, "meas_cy", 0, uv) * 0.5 * (y1 - y0);
        x0 += mx; x1 += mx; y0 += my; y1 += my;
    }
    return array(x0, x1, y0, y1);
}
// the keys blended at uu (keys of prim `tp` of input `tb`, names `pre`fx_sec_*): R table and the aspect (-1: the
// lock's own thickness)
function float[] keys_at(int tb; int tp; string pre; float uu; export float asp) {
    float ku[] = prim(tb, pre + "fx_sec_u", tp), ka[] = prim(tb, pre + "fx_sec_a", tp), RR[] = prim(tb, pre + "fx_sec_R", tp);
    int nk = len(ku);
    int i0 = 0, i1 = 0; float f = 0;
    if (uu <= ku[0]) { i0 = i1 = 0; }
    else if (uu >= ku[nk - 1]) { i0 = i1 = nk - 1; }
    else {
        for (int i = 0; i < nk - 1; i++) if (uu >= ku[i] && uu <= ku[i + 1]) { i0 = i; i1 = i + 1; f = (uu - ku[i]) / max(ku[i + 1] - ku[i], 1e-9); break; }
    }
    float a0 = ka[i0], a1 = ka[i1];
    asp = (a0 < 0 && a1 < 0) ? -1.0 : (a0 < 0 ? a1 : (a1 < 0 ? a0 : lerp(a0, a1, f)));
    float R[]; resize(R, KR);
    for (int j = 0; j < KR; j++) R[j] = lerp(RR[i0 * KR + j], RR[i1 * KR + j], f);
    return R;
}
// the radius at any angle: R^2 linear between rays (effects.r_at)
float r_at(float R[]; float th) {
    float x = (th - 2 * M_PI * floor(th / (2 * M_PI))) / (2 * M_PI) * KR;
    int j = int(floor(x)) % KR; float f = x - floor(x);
    return sqrt(lerp(R[j] * R[j], R[(j + 1) % KR] * R[(j + 1) % KR], f));
}
// the area-keeping map (effects.area_map): a disc point (rho, th) to the shape (unit box coordinates)
vector2 area_map(float R[]; float rho; float th) {
    float F[]; resize(F, KR + 1); F[0] = 0;
    for (int j = 0; j < KR; j++) F[j + 1] = F[j] + 0.5 * (R[j] * R[j] + R[(j + 1) % KR] * R[(j + 1) % KR]);
    float total = F[KR];
    float q = (th - 2 * M_PI * floor(th / (2 * M_PI))) / (2 * M_PI) * total;
    int j = 0;
    while (j < KR - 1 && F[j + 1] < q) j++;
    float r0 = R[j] * R[j], r1 = R[(j + 1) % KR] * R[(j + 1) % KR];
    float need = q - F[j], a = 0.5 * (r1 - r0), b = r0, f;
    if (abs(a) > 1e-12) f = (-b + sqrt(max(b * b + 4 * a * need, 0))) / (2 * a); else f = need / max(b, 1e-12);
    f = clamp(f, 0, 1);
    float th2 = (j + f) * 2 * M_PI / KR, rr = rho * sqrt(r0 + (r1 - r0) * f);
    return set(rr * cos(th2), rr * sin(th2));
}
""".replace("@RAYS@", str(config.SECTION_RAYS))

# t245: a measured lock whose card ends on a slant (prim array `tipr_d` on its spine, `model.Measured.tip_rings`, and its
# places a ring `tipr_n`): past station i0 its rings are the card's own, each place an offset in the spine's frame at its
# own u, so the edits that move the spine or scale the section carry them as they carry the rails. The made mesh lays its
# rings there and Section fills them with the strands of a lock not on rails (one on rails follows the same edges)
VEX_TIP_RING_LIB = r"""
// place x (fractional) round a ring of m places: the two places beside it and how far between
void tipr_pick(float x; int m; export int a; export int b; export float f) {
    float y = x - m * floor(x / m);
    a = int(floor(y)) % m;
    b = (a + 1) % m;
    f = y - floor(y);
}
"""

VEX_CLUMP_EDGE = VEX_FX_SECTION_LIB + """// t202 (edge fill): hairclump pulls each strand towards its clump's centre, and a clump at the lock's edge has its
// centre inside the lock: Helen hair_base_17's hair spanned 0.91 of its mesh before Clump, 0.81 after, inside the made
// mesh's outline on both sides (the user's report). Per stretch of the lock (@NB@ bands of u) and per direction about
// the section box's centre (@NS@ sectors, in box units, so a flat lock's sectors are even) the hair's farthest reach
// before Clump (input 1) over after it (input 0) scales the clumped offsets there along their own direction: never in
// (at least 1, at most @RMAX@), never past the section box, so the lock gets back the outline it had before Clump and
// its clumps keep their look. Scaled per axis (width and depth apart) the corners of a lens filled out to the box's:
// Helen measured hair_back_04 read 0.305 outside its mesh (limit 0.30). Nothing moves along the spine; the root fan
// (fit_blend) is left as Clump made it and the scaling eases in over the next @RF@ of the strand (by the root the
// hair spans its fan, wider than the mesh: Goat measured hair_top_26 read 1.43 its mesh's width there). Towards the
// tip (u @TF0@ to @TF1@) it eases out again: the lock narrows there and the restored reach put Helen measured hair_back_04
// outside its mesh at 0.8-0.9. Input 2 the lock's spine.
int n = nprimitives(0);
if (n == 0 || nprimitives(1) != n) return;
int NB = @NB@, NS = @NS@;
float tqw[] = prim(2, "tip_qw", 0), tqd[] = prim(2, "tip_qd", 0);
int tref[] = prim(2, "tip_ref", 0);
float bx[]; resize(bx, NB * 4);            // band * 4: centre x, half width, centre y, half depth (the box, union)
for (int j = 0; j < NB; j++) {
    float uu = (j + 0.5) / NB;
    float b0[] = sec_box(2, uu, 1), b1[] = sec_box(2, uu, 0);
    if (len(tqw) > 0) {                     // t225: the open tip's box
        float kw = tip_q(tqw, uu), kd = tip_q(tqd, uu);
        for (int s = 0; s < 2; s++) {
            float rw[] = sec_box(2, float(tref[0]) / (len(tqw) - 1), 1 - s);
            float rd[] = sec_box(2, float(tref[1]) / (len(tqw) - 1), 1 - s);
            if (s == 0) { b0[0] += rw[0] * kw; b0[1] += rw[1] * kw; b0[2] += rd[2] * kd; b0[3] += rd[3] * kd; }
            else { b1[0] += rw[0] * kw; b1[1] += rw[1] * kw; b1[2] += rd[2] * kd; b1[3] += rd[3] * kd; }
        }
    }
    float x0 = min(b0[0], b1[0]), x1 = max(b0[1], b1[1]), y0 = min(b0[2], b1[2]), y1 = max(b0[3], b1[3]);
    bx[j * 4] = 0.5 * (x0 + x1); bx[j * 4 + 1] = max(0.5 * (x1 - x0), 1e-6);
    bx[j * 4 + 2] = 0.5 * (y0 + y1); bx[j * 4 + 3] = max(0.5 * (y1 - y0), 1e-6);
}
float ext[]; resize(ext, NB * NS * 2);     // (band * NS + sector) * 2: farthest reach before, after (box units)
for (int pr = 0; pr < n; pr++) {
    int pts[] = primpoints(0, pr), pre[] = primpoints(1, pr);
    int np = len(pts);
    if (np < 2 || len(pre) != np) continue;
    float u0 = prim(0, "fit_u0", pr), ub = prim(0, "fit_blend", pr);
    for (int i = 1; i < np; i++) {
        float us = float(i) / (np - 1);
        if (us < ub) continue;              // the root fan is not the lock's outline
        float u = lerp(u0, 1.0, us);
        vector uv = set(u, 0, 0);
        vector c = primuv(2, "P", 0, uv), t = normalize(primuv(2, "tangentu", 0, uv));
        vector a = primuv(2, "lock_axis", 0, uv);
        a = normalize(a - t * dot(a, t));
        vector b = cross(t, a);
        int j = clamp(int(u * NB), 0, NB - 1);
        vector d0 = point(1, "P", pre[i]) - c, d1 = point(0, "P", pts[i]) - c;
        float p0x = (dot(d0, a) - bx[j * 4]) / bx[j * 4 + 1], p0y = (dot(d0, b) - bx[j * 4 + 2]) / bx[j * 4 + 3];
        float p1x = (dot(d1, a) - bx[j * 4]) / bx[j * 4 + 1], p1y = (dot(d1, b) - bx[j * 4 + 2]) / bx[j * 4 + 3];
        int s0 = int(floor((atan2(p0y, p0x) + M_PI) / (2 * M_PI) * NS)) % NS;
        int s1 = int(floor((atan2(p1y, p1x) + M_PI) / (2 * M_PI) * NS)) % NS;
        int k0 = (j * NS + s0) * 2, k1 = (j * NS + s1) * 2 + 1;
        ext[k0] = max(ext[k0], sqrt(p0x * p0x + p0y * p0y));
        ext[k1] = max(ext[k1], sqrt(p1x * p1x + p1y * p1y));
    }
}
float r[]; resize(r, NB * NS);
int any = 0;
for (int j = 0; j < NB; j++)
    for (int s = 0; s < NS; s++) {
        // never past the box (the made mesh's: lock_width or the mesh's own extents, whichever is wider, either way a
        // measured lock's card centre takes it) at the sector's middle direction: a tip wider than its mesh before
        // Clump stays as Clump left it
        float th = -M_PI + (s + 0.5) / NS * 2 * M_PI;
        float lim = 1.0 / max(abs(cos(th)), abs(sin(th)));
        float e0 = min(ext[(j * NS + s) * 2], lim), e1 = ext[(j * NS + s) * 2 + 1];
        r[j * NS + s] = e1 > 1e-9 ? clamp(e0 / e1, 1.0, @RMAX@) : 1.0;
        if (r[j * NS + s] > 1.0) any = 1;
    }
if (!any) return;                           // Clump moved no edge in (blend 0): the strands as hairclump left them
for (int it = 0; it < 2; it++) {            // [1 2 1] along the lock and round it: no step at a band's or sector's edge
    float q[] = r;
    for (int j = 0; j < NB; j++)
        for (int s = 0; s < NS; s++)
            q[j * NS + s] = (r[max(j - 1, 0) * NS + s] + 2 * r[j * NS + s] + r[min(j + 1, NB - 1) * NS + s]) * 0.25;
    r = q;
    for (int j = 0; j < NB; j++)
        for (int s = 0; s < NS; s++)
            q[j * NS + s] = (r[j * NS + (s + NS - 1) % NS] + 2 * r[j * NS + s] + r[j * NS + (s + 1) % NS]) * 0.25;
    r = q;
}
for (int pr = 0; pr < n; pr++) {
    int pts[] = primpoints(0, pr);
    int np = len(pts);
    if (np < 2) continue;
    float u0 = prim(0, "fit_u0", pr), ub = prim(0, "fit_blend", pr);
    for (int i = 1; i < np; i++) {
        float us = float(i) / (np - 1);
        float u = lerp(u0, 1.0, us);
        float wf = smooth(ub, min(ub + @RF@, 1.0), us) * (1 - smooth(@TF0@, @TF1@, u));
        if (wf <= 0) continue;
        vector uv = set(u, 0, 0);
        vector c = primuv(2, "P", 0, uv), t = normalize(primuv(2, "tangentu", 0, uv));
        vector a = primuv(2, "lock_axis", 0, uv);
        a = normalize(a - t * dot(a, t));
        vector b = cross(t, a);
        int jb = clamp(int(u * NB), 0, NB - 1);
        vector d = point(0, "P", pts[i]) - c;
        float px = (dot(d, a) - bx[jb * 4]) / bx[jb * 4 + 1], py = (dot(d, b) - bx[jb * 4 + 2]) / bx[jb * 4 + 3];
        float g = clamp(u * NB - 0.5, 0, NB - 1);
        int j0 = int(floor(g)), j1 = min(j0 + 1, NB - 1);
        float f = g - j0;
        float h = (atan2(py, px) + M_PI) / (2 * M_PI) * NS - 0.5;
        int s0 = int(floor(h)), s1 = s0 + 1;
        float fs = h - s0;
        s0 = (s0 + NS) % NS; s1 = (s1 + NS) % NS;
        float rr = lerp(lerp(r[j0 * NS + s0], r[j0 * NS + s1], fs), lerp(r[j1 * NS + s0], r[j1 * NS + s1], fs), f);
        float k = lerp(1.0, rr, wf);
        if (k == 1.0) continue;
        float x = bx[jb * 4] + px * k * bx[jb * 4 + 1], y = bx[jb * 4 + 2] + py * k * bx[jb * 4 + 3];
        setpointattrib(0, "P", pts[i], c + t * dot(d, t) + a * x + b * y);
    }
}
""".replace("@NB@", str(config.CLUMP_EDGE_BANDS)).replace("@NS@", str(config.CLUMP_EDGE_SECTORS)) \
    .replace("@RMAX@", repr(float(config.CLUMP_EDGE_MAX))).replace("@RF@", repr(float(config.CLUMP_EDGE_ROOT_FADE))) \
    .replace("@TF0@", repr(float(config.EDGE_TIP_FADE[0]))).replace("@TF1@", repr(float(config.EDGE_TIP_FADE[1])))

VEX_FX_SECTION_RANK = VEX_FX_LIB + r"""// Section shape, 1 (S4): each strand's place in the unit disc (sec_rho, sec_th) from its (fit_s, fit_t) by polar
// ranks inside root_spread's u0 strips (a golden offset per strip): ranked one axis at a time, a footprint's corners
// stayed bare. Also the strand's weight (fx_sw) and length (fx_len) for the point wrangle after it
int n = nprimitives(0);
if (n == 0) return;
addprimattrib(0, "sec_rho", 0.0); addprimattrib(0, "sec_th", 0.0); addprimattrib(0, "sec_rho0", 0.0);
addprimattrib(0, "fx_sw", 0.0); addprimattrib(0, "fx_len", 0.0);
float p[] = detail(1, "fx_p");
// t169: none of this is read where fx_section moves no point of the lock (input 3 its spine, the same tests): a mesh lock
// that follows its card (no Override mesh), a lock on its card's rails. Ranked anyway it was 0.2 s of a rail lock's
// regrow; fx_section_clean deletes the four attributes either way
float fsr0[] = prim(3, "fx_sec", 0);
if ((!(prim(3, "drawn", 0) || prim(3, "measured", 0)) && p[FX_P0] < 0.5) || (len(fsr0) > 3 && fsr0[3] > 0)) return;
float u0s[], ss[], tt[]; resize(u0s, n); resize(ss, n); resize(tt, n);
for (int pr = 0; pr < n; pr++) {
    u0s[pr] = prim(0, "fit_u0", pr); ss[pr] = prim(0, "fit_s", pr); tt[pr] = prim(0, "fit_t", pr);
    float var;
    int lid = prim(0, "lock_id", pr);
    setprimattrib(0, "fx_sw", pr, fx_strand_w(p, lid, pr, point(0, "P", primpoint(0, pr, 0)), 2, var));
    setprimattrib(0, "fx_len", pr, primarclen(0, pr, 0, 1));
}
if (@BLUE@) {
// t202 (blue noise, the user's ask 2026-12-13): the lock's strands take the places of a sunflower (Vogel) spiral in the
// unit disc, slot k at rho sqrt((k + 0.5) / n), th k x the golden angle: as even as a blue noise fill (nearest-gap CV
// 0.07 against 0.6 for the strip ranks below, hair_base_17), its outer slots on the shape's edge. Strands keep their
// order: by their own radius (fit_s, fit_t) into rings of consecutive slots, round each ring by angle, turned to the
// slots' angles where they differ least. The rings are scaled so the outermost sits at BLUE_EDGE_RHO all along the lock
// (sec_rho0 = sec_rho: fx_section's tip fade changes nothing here)
float rad_all[]; resize(rad_all, n);
for (int q = 0; q < n; q++) rad_all[q] = sqrt(ss[q] * ss[q] + tt[q] * tt[q]);
int ordr[] = argsort(rad_all);
float GA = M_PI * (3.0 - sqrt(5.0));
float rmax = n > 1 ? sqrt((n - 0.5) / n) : 1.0;
int NR = max(1, int(rint(sqrt(float(n)) * 0.5)));
for (int g = 0; g < NR; g++) {
    int k0 = g * n / NR, k1 = (g + 1) * n / NR, c = k1 - k0;
    if (c <= 0) continue;
    int sid[], tk[]; float sa[], ta[];
    for (int k = k0; k < k1; k++) {
        int q = ordr[k];
        append(sid, q); append(sa, atan2(tt[q], ss[q]));
        float th = k * GA;
        append(ta, th - 2 * M_PI * floor((th + M_PI) / (2 * M_PI))); append(tk, k);
    }
    int os[] = argsort(sa), ot[] = argsort(ta);
    int best = 0; float bc = 1e30;
    for (int o = 0; o < c; o++) {
        float cost = 0;
        for (int i = 0; i < c; i++) {
            float d = sa[os[i]] - ta[ot[(i + o) % c]];
            cost += abs(d - 2 * M_PI * floor((d + M_PI) / (2 * M_PI)));
        }
        if (cost < bc) { bc = cost; best = o; }
    }
    for (int i = 0; i < c; i++) {
        int q = sid[os[i]], t = ot[(i + best) % c];
        float rho = n > 1 ? sqrt((tk[t] + 0.5) / n) / rmax * @BR@ : 0.0;
        setprimattrib(0, "sec_th", q, ta[t]);
        setprimattrib(0, "sec_rho", q, min(1.0, rho));
        setprimattrib(0, "sec_rho0", q, rho);
    }
}
} else {
int ou[] = argsort(u0s);
int ns = max(1, int(rint(sqrt(float(n)))));
for (int j = 0; j < ns; j++) {
    int k0 = j * n / ns, k1 = (j + 1) * n / ns;
    int ids[]; float ang[], rad[];
    for (int k = k0; k < k1; k++) { int q = ou[k]; append(ids, q); append(ang, atan2(tt[q], ss[q])); append(rad, sqrt(ss[q] * ss[q] + tt[q] * tt[q])); }
    int m = len(ids);
    if (m == 0) continue;
    float g1 = frac(j * 0.6180339887), g2 = frac(j * 0.7548776662);
    int oa[] = argsort(ang);
    for (int r = 0; r < m; r++) setprimattrib(0, "sec_th", ids[oa[r]], -M_PI + (r + g1) / m * 2 * M_PI);
    int nsec = max(1, int(rint(sqrt(float(m)))));
    for (int a = 0; a < nsec; a++) {
        int a0 = a * m / nsec, a1 = (a + 1) * m / nsec;
        int sub[]; float sr[];
        for (int r = a0; r < a1; r++) { append(sub, ids[oa[r]]); append(sr, rad[oa[r]]); }
        int msub = len(sub);
        int orr[] = argsort(sr);
        // t202 (edge fill): sqrt((r + g) / msub) left the outer ring at sqrt((msub - 1 + g) / msub), 3-4 strands a
        // sector (Helen hair_base_17, measured: hair 0.87 of its mesh after Section). Every ring of the sector is scaled
        // so the outer one sits at EDGE_RHO (eased in by the strip's size, EDGE_RANK_M): moving the outer ring alone left
        // a bare band inside it (hair_bang_11 star, bare cells 0.022 -> 0.065) and ON the edge put a star's hair outside
        // its made mesh. A sector of one stays at sqrt(0.5)
        float edge = smooth(@EM0@, @EM1@, float(m));
        float sc = 1.0;
        if (msub > 1) sc = max(1.0, lerp(1.0, @ER@ / sqrt((msub - 1 + g2) / msub), edge));
        for (int r = 0; r < msub; r++) {
            float rho0 = sqrt((r + (msub > 1 ? g2 : 0.5)) / msub);
            setprimattrib(0, "sec_rho", sub[orr[r]], min(1.0, rho0 * sc));
            setprimattrib(0, "sec_rho0", sub[orr[r]], rho0);
        }
    }
}
}
""".replace("@EM0@", repr(float(config.EDGE_RANK_M[0]))).replace("@EM1@", repr(float(config.EDGE_RANK_M[1]))) \
    .replace("@ER@", repr(float(config.EDGE_RHO))).replace("@BR@", repr(float(config.BLUE_EDGE_RHO))) \
    .replace("@BLUE@", "1" if config.SECTION_BLUE_NOISE else "0")

VEX_FX_SECTION = VEX_FX_LIB + VEX_FX_SECTION_LIB + VEX_TIP_RING_LIB + r"""// Section shape, 2 (S4): each strand point to the same place in the
// section key's shape at its u along the lock (the area-keeping map, the lock's section box: Q14), blended by its
// weight; the root fan re-aimed at the new join point. Input 1 the lock's spine (keys on fx_sec_*), 2 fx_cur
int pr = pointprims(0, @ptnum)[0];
float w0 = prim(0, "fx_sw", pr);
if (w0 <= 0) return;
float p[] = detail(2, "fx_p");
float RF[] = detail(2, "fx_r");
int drawn_lk = prim(1, "drawn", 0) || prim(1, "measured", 0);   // v0.4 W1: a measured lock as a drawn one
if (!drawn_lk && p[FX_P0] < 0.5) return;           // a mesh lock follows its card unless Override mesh
float fsr[] = prim(1, "fx_sec", 0);
if (len(fsr) > 3 && fsr[3] > 0) return;            // t165 round 3: its strands are on the card's rails already
int nv = primvertexcount(0, pr), iv = vertexprimindex(0, pointvertex(0, @ptnum));
float us = nv > 1 ? float(iv) / (nv - 1) : 0.0;
float L = prim(0, "fx_len", pr);
float w = w0 * fx_ramp(RF, p[5], p[6], p[7], us * L, L);
if (w <= 0) return;
float u0 = prim(0, "fit_u0", pr), ub = prim(0, "fit_blend", pr);
vector root = prim(0, "fit_root", pr);
float rho1 = prim(0, "sec_rho", pr), rho0 = prim(0, "sec_rho0", pr), th = prim(0, "sec_th", pr);
float ul = lerp(u0, 1, us);
vector targ[];
float uus[] = array(u0, ul);
float qw[] = prim(1, "tip_qw", 0), qd[] = prim(1, "tip_qd", 0);    // t225: an open tip: the shape's own place before it
float tqw = tip_q(qw, ul), tqd = tip_q(qd, ul), ox[], oy[];
int opened = tqw != 0 || tqd != 0;
if (opened) {
    int ref[] = prim(1, "tip_ref", 0);
    append(uus, float(ref[0]) / (len(qw) - 1));
    append(uus, float(ref[1]) / (len(qw) - 1));
}
foreach (float uu; uus) {
    float bx[] = sec_box(1, uu, drawn_lk);
    float asp;
    float R[] = keys_at(1, 0, "", uu, asp);
    // t202: the edge push (sec_rho over sec_rho0) eases out towards the tip, as fx_clump_edge's
    float rho = lerp(rho0, rho1, 1 - smooth(@TF0@, @TF1@, uu));
    // t202 blue noise: the spiral starts at BLUE_ROOT_RHO of its size and grows to it over BLUE_ROOT_FADE of u (on the
    // edge from the root, Goat measured hair_top_27 read 1.41 its mesh's width at tenth 1, width_bulge limit 1.4)
    if (@BLUE@) rho *= lerp(@BRR@, 1.0, smooth(@RF0@, @RF1@, uu));
    vector2 q = area_map(R, rho, th);
    float hx = 0.5 * (bx[1] - bx[0]), hy = 0.5 * (bx[3] - bx[2]);
    if (asp > 0) hy = asp * hx;
    vector uv = set(uu, 0, 0);
    vector c = primuv(1, "P", 0, uv), t = normalize(primuv(1, "tangentu", 0, uv)), a = primuv(1, "lock_axis", 0, uv);
    a = normalize(a - t * dot(a, t));
    vector b = cross(t, a);
    append(targ, c + a * (0.5 * (bx[0] + bx[1]) + q.x * hx) + b * (0.5 * (bx[2] + bx[3]) + q.y * hy));
    if (opened) { append(ox, 0.5 * (bx[0] + bx[1]) + q.x * hx); append(oy, 0.5 * (bx[2] + bx[3]) + q.y * hy); }
}
vector at = targ[1];
// t245: past station i0 of a lock whose card ends on a slant the strand keeps the place it has in the section there: its
// share of the way through the lock between the two places of the ring above and below it, on the card's own rings
// (a share of the way out from a ring's middle left the cupped end, whose middle lies off the card)
int tn = len(fsr) > 4 && fsr[4] > 0 ? prim(1, "tipr_n", 0) : 0;
if (tn > 0) {
    float td[] = prim(1, "tipr_d", 0);
    int K = int(td[0]), i0 = int(td[1]);
    float g = ul * (K - 1) - i0;
    if (g > 0) {
        float u_ = float(i0) / (K - 1), asp;
        float R[] = keys_at(1, 0, "", u_, asp), bx[] = sec_box(1, u_, drawn_lk);
        float rho = lerp(rho0, rho1, 1 - smooth(@TF0@, @TF1@, ul));
        vector2 q = area_map(R, rho, th);
        float xt = atan2(q.y, q.x) / (2 * M_PI) * tn, xb = xt, yt = 1e30, yb = -1e30;
        for (int j = 0; j < KR; j++) {
            float h0 = 2 * M_PI * j / KR, h1 = 2 * M_PI * (j + 1) / KR, r0 = R[j], r1 = R[(j + 1) % KR];
            float ax = r0 * cos(h0) - q.x, bx_ = r1 * cos(h1) - q.x;
            if (ax * bx_ > 0 || ax == bx_) continue;
            float f = ax / (ax - bx_), y = lerp(r0 * sin(h0), r1 * sin(h1), f);
            if (y >= q.y && y < yt) { yt = y; xt = (j + f) / KR * tn; }
            if (y < q.y && y > yb) { yb = y; xb = (j + f) / KR * tn; }
        }
        // over the outline's chord (its rim is round between two rays): the place it has on it
        if (yt > 1e29 && yb > -1e29) { yt = q.y; xt = atan2(q.y, q.x) / (2 * M_PI) * tn; }
        if (yb < -1e29 && yt < 1e29) { yb = q.y; xb = atan2(q.y, q.x) / (2 * M_PI) * tn; }
        float through = yt < 1e29 && yt - yb > 1e-6 ? clamp((q.y - yb) / (yt - yb), 0, 1) : 0.5;
        float wm = prim(1, "width_mult", 0), tm = prim(1, "depth_mult", 0), tmin = prim(1, "depth_min", 0);
        if (wm <= 0) wm = 1;
        if (tm <= 0) tm = 1;
        int hw = haspointattrib(1, "edit_wf");
        vector uv0 = set(u_, 0, 0);
        float w_ = primuv(1, "lock_width", 0, uv0), d_ = primuv(1, "lock_thick", 0, uv0);
        if (hw) { w_ *= primuv(1, "edit_wf", 0, uv0); d_ *= primuv(1, "edit_tf", 0, uv0); }
        d_ = max(d_, 1e-9);
        tm *= max(d_, tmin * w_) / d_;
        int k0 = min(int(floor(g)), K - 2 - i0);
        vector ends[];
        for (int k = k0; k <= k0 + 1; k++) {
            if (k == 0) {
                vector c = primuv(1, "P", 0, uv0), t = normalize(primuv(1, "tangentu", 0, uv0)), a = primuv(1, "lock_axis", 0, uv0);
                a = normalize(a - t * dot(a, t));
                append(ends, c + a * (0.5 * (bx[0] + bx[1]) + q.x * 0.5 * (bx[1] - bx[0]))
                               + cross(t, a) * (0.5 * (bx[2] + bx[3]) + q.y * 0.5 * (bx[3] - bx[2])));
                continue;
            }
            vector two[];
            float xs[] = array(xb, xt);
            foreach (float x; xs) {
                int ma, mb; float f;
                tipr_pick(x, tn, ma, mb, f);
                vector Y[];
                int ms[] = array(ma, mb);
                foreach (int m; ms) {
                    int b0 = 4 + ((k - 1) * tn + m) * 4;
                    vector uv = set(td[b0], 0, 0);
                    vector c = primuv(1, "P", 0, uv), t = normalize(primuv(1, "tangentu", 0, uv)), a = primuv(1, "lock_axis", 0, uv);
                    a = normalize(a - t * dot(a, t));
                    float fw = hw ? primuv(1, "edit_wf", 0, uv) : 1.0, ft = hw ? primuv(1, "edit_tf", 0, uv) : 1.0;
                    append(Y, c + a * (td[b0 + 1] * wm * fw) + cross(t, a) * (td[b0 + 2] * tm * ft) + t * td[b0 + 3]);
                }
                append(two, lerp(Y[0], Y[1], f));
            }
            append(ends, lerp(two[0], two[1], through));
        }
        at = lerp(ends[0], ends[1], g - k0);
    }
}
vector Pt = at + (root - targ[0]) * (1 - smooth(0, ub, us));
if (opened) {
    vector A[] = prim(1, "tip_a", 0), B[] = prim(1, "tip_b", 0);
    Pt += tip_add(qw, qd, A, B, ul, ox[2], oy[3]) * smooth(0, ub, us);
}
@P = lerp(@P, Pt, w);
""".replace("@TF0@", repr(float(config.EDGE_TIP_FADE[0]))).replace("@TF1@", repr(float(config.EDGE_TIP_FADE[1]))) \
    .replace("@BLUE@", "1" if config.SECTION_BLUE_NOISE else "0").replace("@BRR@", repr(float(config.BLUE_ROOT_RHO))) \
    .replace("@RF0@", repr(float(config.BLUE_ROOT_FADE[0]))).replace("@RF1@", repr(float(config.BLUE_ROOT_FADE[1])))


VEX_FX_SECTION_RELAX = r"""// t218: the root zone of a measured lock's strand relaxed again after Section, as strand_smooth relaxes every
// other mesh lock's (the first fifth, root held, fading weight, the same passes). Section lays each point again from
// its key, and where the card's root end lies behind the roots on the skin (Helen hair_back_03 / back_11: the spine
// starts 1.7 cm up the card) the strand went back to it and turned: corners of 100-140 deg at u 0.025 on 90 % of
// their strands. A rail lock (Section leaves it) and any other lock are not touched.
int pr = @primnum;
if (prim(0, "fx_sw", pr) <= 0) return;
if (!prim(1, "measured", 0) || prim(1, "drawn", 0)) return;
float fsr[] = prim(1, "fx_sec", 0);
if (len(fsr) > 3 && fsr[3] > 0) return;
int pts[] = primpoints(0, pr);
int n = len(pts), it = chi("../strand_smooth");
if (n < 4 || it <= 0) return;
vector P[]; resize(P, n);
for (int i = 0; i < n; i++) P[i] = point(0, "P", pts[i]);
int nr = max(4, int(ceil(n * 0.2)));
for (int k = 0; k < it * 2; k++) {
    vector Q[] = P;
    for (int i = 1; i < min(nr, n - 1); i++) {
        // only at a corner: a strand already along its card stays on it (the Goat's hair_top_10 / 11: relaxed
        // everywhere, their first tenth left the card, outside 0.08 -> 0.35)
        vector d0 = P[i] - P[i - 1], d1 = P[i + 1] - P[i];
        if (dot(normalize(d0), normalize(d1)) > @CORNER_COS@) continue;
        float wgt = 0.5 * (1 - smooth(0, 1, float(i) / nr));
        Q[i] = lerp(P[i], (P[i - 1] + P[i + 1]) * 0.5, wgt);
    }
    P = Q;
}
for (int i = 1; i < min(nr, n - 1); i++) setpointattrib(0, "P", pts[i], P[i]);
""".replace("@CORNER_COS@", repr(math.cos(math.radians(40.0))))


VEX_HAIR_OUT = """// contract attributes on the strands. Clumped per lock, so hairclump's clump numbers restart in
// every lock: clump_id = lock_id x CLUMP_ID_STRIDE + its clump, unique in the groom
i@clump_id = i@lock_id * %d + i@clumpid;
""" % config.CLUMP_ID_STRIDE

VEX_STRAND_WIDTH = """// a lock's own Thickness (mm, under 0: the node's Strand width) and its ramp along the strand, root 0
// to tip 1 (input 1 the lock's spine). hairgen wrote the node's width thinned to 0 at the tip; without a ramp that taper
// stays, read back as the width over the node's
float w = chf("../strand_width"), mm = 0.1 / max(chf("../unit_cm"), 1e-9);
float t = prim(1, "strand_thickness", 0);
float full = t < 0 ? w : t * mm;
float R[] = prim(1, "strand_ramp", 0);
if (len(R) < 4 && w > 0) {
    if (t >= 0) f@width = full * clamp(f@width / w, 0, 1);
} else {
    if (len(R) < 4) R = {@TAPER@};    // the node's width is 0: no taper to read back, so its keys
    int vt = pointvertex(0, @ptnum), n = len(R) / 2;
    float u = float(vertexprimindex(0, vt)) / max(primvertexcount(0, vertexprim(0, vt)) - 1, 1);
    float v = u <= R[0] ? R[1] : R[2 * n - 1];
    if (u > R[0] && u <= R[2 * n - 2]) {
        int lo = 0, hi = n - 1;    // the first pair at or past u (a curve is some hundred pairs)
        while (hi - lo > 1) { int m = (lo + hi) / 2; if (u <= R[2 * m]) hi = m; else lo = m; }
        float u0 = R[2 * lo], v0 = R[2 * lo + 1], du = R[2 * hi] - u0;
        v = du > 0 ? lerp(v0, R[2 * hi + 1], (u - u0) / du) : R[2 * hi + 1];
    }
    f@width = full * v;
}
""".replace("@TAPER@", strand_width.flat_taper())

VEX_COLOR_POINTS = """// display colour by lock, group or whorl
int pr = pointprims(0, @ptnum)[0];
int cb = chi("../color_by");
vector c = prim(0, cb == 1 ? "group_cd" : cb == 3 ? "whorl_cd" : "lock_cd", pr);
v@Cd = c;
"""

VEX_HAIR_COLOR = """// strand display colour by lock or group, looked up on the spines: the cached strands carry no colour
// (a colour change recooks no lock). Per strand (prim Cd): 116 k prims, not 4 M points.
int sp = findattribval(1, "prim", "lock_id", i@lock_id);
vector c = {0.25, 0.25, 0.25};
if (sp >= 0) {
    int cb = chi("../color_by");
    c = prim(1, cb == 1 ? "group_cd" : cb == 3 ? "whorl_cd" : "lock_cd", sp);
}
v@Cd = c;
"""

VEX_OUTLINE_COLOR = """// P7 D: a made mesh face's outline as the display draws a lock out of focus: the lock's colour towards the
// ghost grey, the X-ray strength as Alpha (drawn inside a packed prim only, so cook_hair_packed embeds it); no uv
int sp = findattribval(1, "prim", "lock_id", i@card_lock);
vector c = {0.25, 0.25, 0.25};
if (sp >= 0) {
    int cb = chi("../color_by");
    c = prim(1, cb == 1 ? "group_cd" : cb == 3 ? "whorl_cd" : "lock_cd", sp);
}
v@Cd = lerp(c, %(tint)s, %(mix)s);
f@Alpha = chf("../xray_opacity");
""" % {"tint": "{%s, %s, %s}" % config.GHOST_TINT, "mix": config.GHOST_MIX}

VEX_GHOST_SURFACE = """// Ghost (the user's pick, t164 sheet tile 12): a made mesh face as the display draws a lock out of focus, smooth
// shaded (the point normals made before), no wire, in the lock's own colour, see-through (Alpha, drawn inside a
// packed prim only: cook_hair_packed embeds it); no uv
int sp = findattribval(1, "prim", "lock_id", i@card_lock);
vector c = {0.5, 0.5, 0.5};
if (sp >= 0) {
    int cb = chi("../color_by");
    c = prim(1, cb == 1 ? "group_cd" : cb == 3 ? "whorl_cd" : "lock_cd", sp);
}
v@Cd = c;
f@Alpha = %(alpha)s;
""" % {"alpha": config.GHOST_SURFACE_ALPHA}

VEX_NEAR_FOCUS = """// Nearby: only the points of the locks in focus (focus_ids), for made_near's lookup
string toks[] = split(chs("../focus_ids"));
int pr[] = pointprims(0, @ptnum);
int lk = prim(0, "card_lock", pr[0]);
int keep = 0;
foreach (string t; toks) if (atoi(t) == lk) keep = 1;
if (!keep) removepoint(0, @ptnum);
"""

VEX_NEAR = """// Nearby: the lock of each outline point within NEARBY_CM of a lock in focus (-1 elsewhere); cook_hair_packed reads
// the set
float r = %(cm)s / max(chf("../unit_cm"), 1e-9);
int pr[] = pointprims(0, @ptnum);
int lk = prim(0, "card_lock", pr[0]);
int got[] = pcfind(1, "P", @P, r, 1);
i@near_lock = len(got) > 0 ? lk : -1;
""" % {"cm": config.NEARBY_CM}

VEX_FOCUS = """// the panel's selection (focus_ids): the other locks are drawn see-through (ghost_* wrangles)
string toks[] = split(chs("../focus_ids"));
int ids[];
foreach (string t; toks) append(ids, atoi(t));
i[]@focus = ids;
"""


def _vex_ghost(focus_input: int, lock_id: str, cls: str) -> str:
    """Out of focus: the colour towards a grey and see-through. Alpha is added only then, so with nothing
    in focus the geometry carries no Alpha (the viewport draws no transparency pass)."""
    tint = "{%s, %s, %s}" % config.GHOST_TINT
    return """
// focus: the panel's selection keeps its colour, the other locks are see-through grey (As displayed: towards the
// grey by 1 - the X-ray level, config.as_displayed_mix)
int fo[] = detail(%(i)d, "focus");
if (len(fo) > 0 && find(fo, %(lid)s) < 0) {
    float gmix = chi("../others_mode") == %(asis)d ? clamp(1.0 - chf("../xray_opacity"), 0.0, 1.0) : %(mix)s;
    v@Cd = lerp(v@Cd, %(tint)s, gmix);
    add%(cls)sattrib(0, "Alpha", 1.0);
    set%(cls)sattrib(0, "Alpha", @%(num)s, chf("../xray_opacity"));
}
""" % {"i": focus_input, "lid": lock_id, "tint": tint, "mix": config.GHOST_MIX, "cls": cls,
       "num": "primnum" if cls == "prim" else "ptnum",
       "asis": config.OTHERS_MODES.index(config.OTHERS_AS_DISPLAYED)}


VEX_SHADE_COLOR = """// Quick shade (t166): one hair colour, darker roots, lighter tips, a random per strand, the lock's (or group's)
// colour mixed over it by the overlay. A point of a strand (packed prims and see-through ghosts keep their colour).
// t191: a strand with a colour ramp (prim shade_ramp, shade_ramp.to_flat) takes the ramp in place of the darker roots
// and lighter tips; without one the lines are t166's, so an untouched groom keeps its colours to the bit
vector _ramp_key(float ra[]; int i; vector hair) {
    int o = 2 + i * 5;
    return ra[o + 1] >= 0.5 ? set(ra[o + 2], ra[o + 3], ra[o + 4]) : hair * ra[o + 2];
}
int vtx = pointvertex(0, @ptnum);
int pr = vertexprim(0, vtx);
int nv = primvertexcount(0, pr);
if (nv < 2) return;
vector lockc = prim(0, "Cd", pr);
if (hasprimattrib(0, "Alpha")) {
    float al = prim(0, "Alpha", pr);
    if (al < 0.999) { v@Cd = lockc; return; }
}
float u = float(vertexprimindex(0, vtx)) / float(nv - 1);
int sid = prim(0, "id", pr);
vector c = chv("../shade_color");
vector own = prim(0, "shade_cd", pr);       // the lock's Viewport color (schema 13), -1 = none
if (own.x >= 0) c = own;
// t177: the lock's own look (lock > group), -1 = the node's
float rd = prim(0, "shade_root_dark", pr);   if (rd < 0) rd = chf("../shade_root_dark");
float rl = prim(0, "shade_root_len", pr);    if (rl < 0) rl = chf("../shade_root_len");
float tl = prim(0, "shade_tip_light", pr);   if (tl < 0) tl = chf("../shade_tip_light");
float rn = prim(0, "shade_random", pr);      if (rn < 0) rn = chf("../shade_random");
float ra[] = prim(0, "shade_ramp", pr);
if (len(ra) >= 12) {
    int bl = int(ra[0]), n = int(ra[1]);
    vector hair = c;
    if (u <= ra[2]) c = _ramp_key(ra, 0, hair);
    else if (u >= ra[2 + (n - 1) * 5]) c = _ramp_key(ra, n - 1, hair);
    else {
        int i = 0;
        while (i < n - 2 && u >= ra[2 + (i + 1) * 5]) i++;
        float pa = ra[2 + i * 5], pb = ra[2 + (i + 1) * 5];
        float t = (u - pa) / max(pb - pa, 1e-6);
        if (bl == 0) t = smooth(0.0, 1.0, t);
        else if (bl == 2) t = 0.0;
        c = lerp(_ramp_key(ra, i, hair), _ramp_key(ra, i + 1, hair), t);
    }
} else {
    c *= lerp(rd, 1.0, smooth(0.0, max(rl, 1e-3), u));
    c *= lerp(1.0, tl, u);
}
c *= 1.0 + (rand(sid * 13.37 + 0.5) - 0.5) * 2.0 * rn;
v@Cd = lerp(c, lockc, chf("../shade_overlay"));
"""

VEX_SHADE_MATERIAL = """// Quick shade: one of SHADE_MATERIALS Principled hair materials a strand, at random (the viewport reads no
// per-strand roughness, so the roughness steps are materials); the viewport draws curves as ribbons of their width
if (@primnum == 0) setdetailattrib(0, "gl_shadeopencurves", 1);
v@shade_cd = {-1, -1, -1};
f@shade_root_dark = -1; f@shade_root_len = -1; f@shade_tip_light = -1; f@shade_random = -1;
float none[];
f[]@shade_ramp = none;   // t191: the strand's colour ramp, [] = none (t166's profile)
int mset = 0;
if (primvertexcount(0, @primnum) < 2) return;
if (hasprimattrib(0, "Alpha")) {
    float al = prim(0, "Alpha", @primnum);
    if (al < 0.999) return;
}
// the lock's Viewport color (schema 13: lock > group), looked up once a strand on the spines; -1 = none
int sp = findattribval(1, "prim", "lock_id", i@lock_id);
if (sp >= 0) {
    vector vc = prim(1, "shade_cd", sp);
    v@shade_cd = vc;
    // t177: the lock's own look (lock > group) and its material set, -1 / 0 = the node's
    if (hasprimattrib(1, "shade_set")) {
        f@shade_root_dark = prim(1, "shade_root_dark", sp);
        f@shade_root_len = prim(1, "shade_root_len", sp);
        f@shade_tip_light = prim(1, "shade_tip_light", sp);
        f@shade_random = prim(1, "shade_random", sp);
        mset = prim(1, "shade_set", sp);
    }
}
// t191: the lock's own ramp (lock > group), else the node's (shade_ramp_node, parsed once by the detail wrangle)
float ramp[];
if (sp >= 0 && hasprimattrib(1, "shade_ramp")) ramp = prim(1, "shade_ramp", sp);
if (len(ramp) == 0) ramp = detail(0, "shade_ramp_node");
f[]@shade_ramp = ramp;
int sid = prim(0, "id", @primnum);
int b = min(int(floor(rand(sid * 7.31 + 0.17) * %(n)d)), %(n)d - 1);
s@shop_materialpath = chs("mat_root") + (mset > 0 ? "s" + itoa(mset) + "_r" : "r") + itoa(b);
""" % {"n": config.SHADE_MATERIALS}


VEX_SHADE_RAMP_NODE = """// t191: the node's colour ramp (parm shade_ramp: the ramp's floats by spaces, shade_ramp.to_text), parsed once
string t = chs("../%(parm)s");
float r[];
if (t != "") foreach (string w; split(t)) append(r, atof(w));
if (len(r) < 12 || len(r) != 2 + int(r[1]) * 5) resize(r, 0);
f[]@shade_ramp_node = r;
""" % {"parm": config.SHADE_RAMP_PARM}


def shade_value_expr(key: str, set_n: int = 0) -> str:
    """A material's value of `key`: the node's look for set 0, else the set's parm unless it is -1 (t177)."""
    groom = 'ch("../../%s")' % key
    if not set_n:
        return groom
    own = 'ch("../../%s")' % config.shade_set_parm(key, set_n)
    return "if(%s < 0, %s, %s)" % (own, groom, own)


def shade_rough_expr(i: int, set_n: int = 0) -> str:
    """Material i's roughness: the look's roughness stepped across +- its random, floored at its min."""
    n = config.SHADE_MATERIALS
    return ('clamp(%s + (%d / %s - 0.5) * 2 * %s, %s, 1)'
            % (shade_value_expr("shade_rough", set_n), i, float(n - 1), shade_value_expr("shade_rough_rand", set_n),
               shade_value_expr("shade_rough_min", set_n)))


def _shade_branch(sub, name, src, mats, spines):
    """Quick shade after a hair colouring wrangle: a material and the lock's Viewport color per strand, the colour
    per point, prim Cd off (the point colour is what the viewport draws), on a switch read only while `shade` is on."""
    node_ramp = _wrangle(sub, name + "_ramp_node", VEX_SHADE_RAMP_NODE, DETAIL, [src])   # t191
    mat = _wrangle(sub, name + "_material", VEX_SHADE_MATERIAL, PRIM, [node_ramp, spines])
    root = hou.StringParmTemplate("mat_root", "Material path root", 1)
    mat.addSpareParmTuple(root)
    mat.parm("mat_root").setExpression('opfullpath("../%s") + "/hair_"' % mats.name(), hou.exprLanguage.Hscript)
    col = _wrangle(sub, name + "_color", VEX_SHADE_COLOR, POINT, [mat])
    clean = _node(sub, "attribdelete", name + "_no_prim_cd", [col], dtldel="shade_ramp_node",
                  primdel="Cd shade_cd " + " ".join(config.SHADE_COLOR_KEYS + (config.SHADE_RAMP_KEY,)))
    sw = _node(sub, "switch", name + "_on", [src, clean])
    sw.parm("input").setExpression('ch("../%s")' % config.SHADE_PARM)
    return sw


def _shade_materials(sub):
    """The Quick shade materials: classic Principled shaders (the Vulkan viewport applies them to curves, a
    MaterialX surface it does not), white base colour times the point colour, their look from the node's parms."""
    mats = _node(sub, "matnet", "hair_mats")
    for set_n in range(config.SHADE_SETS):   # t177: set 0 the groom's, then the sets groups / locks take
        for i in range(config.SHADE_MATERIALS):
            m = mats.createNode("principledshader::2.0", ("hair_s%d_r%d" % (set_n, i)) if set_n else "hair_r%d" % i)
            for c in "rgb":
                m.parm("basecolor" + c).set(1.0)
            m.parm("basecolor_usePointColor").set(1)
            m.parm("rough").setExpression(shade_rough_expr(i, set_n))
            m.parm("metallic").setExpression(shade_value_expr("shade_metallic", set_n))
            m.parm("reflect").setExpression(shade_value_expr("shade_reflect", set_n))
    mats.layoutChildren()
    return mats


VEX_DISPLAY_MODES = """// which displays the shown locks use (disp: 0 mesh, 1 guide, 2 preview, 3 hair)
int m[] = {0, 0, 0, 0};
for (int i = 0; i < nprimitives(0); i++) {
    int d = prim(0, "disp", i), on = prim(0, "shown", i);
    if (on && d >= 0 && d < 4) m[d] = 1;
}
i@any_mesh = m[0];
i@any_guide = m[1];
i@any_hair = m[2] || m[3];
"""

VEX_MESH_COLOR = """// mesh display: lock of the piece from the spines, hidden (and isolated-out) locks removed; a drawn lock's proxy
// card (B7', prim card_lock) by its lock id
int k = point(0, "piece", primpoint(0, @primnum, 0));
int cl = hasprimattrib(0, "card_lock") ? prim(0, "card_lock", @primnum) : -1;
string pa = hasprimattrib(1, "mesh_piece") ? "mesh_piece" : "piece";   // v0.4 W1: a measured lock's piece
int sp = cl >= 0 ? findattribval(1, "prim", "lock_id", cl) : findattribval(1, "prim", pa, k);
int on = sp >= 0 ? prim(1, "shown", sp) : 1;
int m = sp >= 0 ? prim(1, "disp", sp) : chi("../display_eff");
if (on == 0 || m != 0) { removeprim(0, @primnum, 1); return; }   // only the locks shown as mesh
i@lock_id = sp >= 0 ? prim(1, "lock_id", sp) : -1;
vector c = {0.25, 0.25, 0.25};
int cb = chi("../color_by");
if (sp >= 0) c = prim(1, cb == 1 ? "group_cd" : cb == 3 ? "whorl_cd" : "lock_cd", sp);
v@Cd = c;
"""

VEX_REST_NAMES = """// prim names of the rest hair mesh (Geo_HairBang ...): which prims of a packed anim input are hair
string names[];
if (hasprimattrib(0, "name")) names = uniquevals(0, "prim", "name");
s[]@rest_names = names;
"""

VEX_ANIM_KIND = """// a packed USD anim input (USD Import left packed) is unpacked here, hair prims only
string t = nprimitives(0) > 0 ? primintrinsic(0, "typename", 0) : "";
i@packed = t == "PackedUSD";
"""

VEX_ANIM_KEEP = """// keep the gprims named like a rest hair mesh prim (by name, path, or the path's last part): matching
// "Hair" would also take Helen's HairProxy_grp/Geo_Eyebrows
string nm[] = detail(1, "rest_names");
string path = s@path, name = s@name;
string parts[] = split(path, "/");
string leaf = len(parts) > 0 ? parts[-1] : "";
if (find(nm, name) < 0 && find(nm, path) < 0 && find(nm, leaf) < 0) removeprim(0, @primnum, 1);
"""

VEX_ANIM_CHECK = """// deform only with the rest mesh's points: another count would move the wrong points
// a point that is not finite (inf / NaN, a broken cache frame) is refused the same way: carried, it made NaN strands
// in every lock near it (t84: one inf point of hair_bang_11's piece, 5,302 NaN strands across 20 locks)
int bad = 0;
if (npoints(0) == npoints(1))
    for (int p = 0; p < npoints(0); p++) {
        vector x = point(0, "P", p);
        if (!isfinite(x.x) || !isfinite(x.y) || !isfinite(x.z)) bad++;
    }
i@bad_points = bad;
i@deform_ok = npoints(0) == npoints(1) && npoints(0) > 0 && bad == 0;
if (npoints(0) != npoints(1) && npoints(0) > 0)
    warning("Anim hair mesh: %d points, rest hair mesh %d: no deform", npoints(0), npoints(1));
if (bad > 0)
    warning("Anim hair mesh: %d points not finite at this frame: no deform", bad);
"""

# ---------------------------------------------------------------------------
# v0.2b lock redraw and control points (docs/plans/grooming_v0_2.md "v0.2b"; the spike t76's network)
# ---------------------------------------------------------------------------

VEX_SPINE_EDIT = r"""// spine edit (v0.2b): the K control points (handles) cook_assign stored on the spine as f[]@edit_cp, in the
// lock's ROOT FRAME (origin the measured spine's first point after Root to skin; axes its tangent, width axis,
// thickness axis there; scene units), move the measured spine. The measured spine keeps its own detail: each
// handle's MOVE (stored place - where the measured spine is at k / (K - 1) of its length) is interpolated along
// the spine (Catmull-Rom, ends clamped) and added, so handles equal to the measured ones change nothing. A moved
// root goes onto the skin (input 1); a root stored at the origin stays the measured root. The frame (lock_axis,
// lock_minor) turns with the tangent, so the offsets fit_to_lock reads carry the lock's mesh surface along the
// same bend. The same rule as logic.edited_spine (checked by accept_v02b.py within 0.001 cm).
// A tilted lock (f[]@edit_tilt not empty, the redesign) is edited whatever its handles: its mesh is carried
// (mesh_carry turns it) and its strands turn after strand_smooth; the spine itself is not changed by a tilt
float ew_[] = prim(0, "edit_width", @primnum), et_[] = prim(0, "edit_thick", @primnum);
i@edited = len(f[]@edit_tilt) > 0 || len(ew_) > 0 || len(et_) > 0;
float cp[] = f[]@edit_cp;
int K = len(cp) / 3;
if (K < 2) return;
// note 28: handles at their own shares (prim(), not f[]@: binding would make the attribute on every spine)
float sh[] = prim(0, "edit_share", @primnum);
int uneven = len(sh) == K;
int pts[] = primpoints(0, @primnum);
int n = len(pts);
if (n < 2) return;
vector P[], T[], A[];
foreach (int p; pts) {
    vector q = point(0, "P", p); append(P, q);
    vector t = point(0, "tangentu", p); append(T, t);
    vector a = point(0, "lock_axis", p); append(A, a);
}
float S[]; resize(S, n); S[0] = 0;
for (int i = 1; i < n; i++) S[i] = S[i - 1] + distance(P[i], P[i - 1]);
float L = max(S[n - 1], 1e-9);
vector t0 = normalize(T[0]);
vector a0 = normalize(A[0] - t0 * dot(A[0], t0));
vector m0 = cross(t0, a0);
vector D[]; resize(D, K);
int j = 0;
for (int k = 0; k < K; k++) {
    float sk = uneven ? L * sh[k] : L * k / (K - 1);
    while (j < n - 2 && S[j + 1] < sk) j++;
    float f = clamp((sk - S[j]) / max(S[j + 1] - S[j], 1e-12), 0, 1);
    vector mk = lerp(P[j], P[j + 1], f);
    vector ck = P[0] + t0 * cp[3 * k] + a0 * cp[3 * k + 1] + m0 * cp[3 * k + 2];
    if (k == 0 && nprimitives(1) > 0 && length(set(cp[0], cp[1], cp[2])) > %(eps)s) {
        int hp; vector huv;
        xyzdist(1, ck, hp, huv);
        ck = primuv(1, "P", hp, huv);
    }
    D[k] = ck - mk;
}
// handles where the measured spine is (moves within float noise) change nothing, exactly: the hair loop is
// sensitive to the last bit (a frame turned by 1e-6 moved the 89.6 cm lock's strands 0.04 cm)
float dmax = 0;
foreach (vector dk; D) dmax = max(dmax, length(dk));
if (dmax <= %(still)s) return;
vector N[]; resize(N, n);
// note 28, uneven shares: the cubic Hermite on each segment's own length, slopes (D[k+1] - D[k-1]) / (s[k+1] - s[k-1]),
// ends clamped (logic.catmull_rom_at with knots; even shares give today's uniform Catmull-Rom below, bit for bit)
vector M[]; resize(M, K);
if (uneven) {
    M[0] = (D[1] - D[0]) / (2 * (sh[1] - sh[0]));
    M[K - 1] = (D[K - 1] - D[K - 2]) / (2 * (sh[K - 1] - sh[K - 2]));
    for (int k = 1; k < K - 1; k++) M[k] = (D[k + 1] - D[k - 1]) / (sh[k + 1] - sh[k - 1]);
}
// the root frame (root_oval, the Root area's oval) reads the root segment's handles only (t160). root_oval took the
// edited spine's first step and its axis made square to it: a lock turned "edited" by a mid or tip handle got a root
// oval ~0.07 deg off the unedited one (Goat hair_top_35), and the first step also reads handle 2 through the cubic's
// f^2 / f^3 terms, so the lock was split again. Now: root and next handle where they were -> the measured spine's
// own root frame, as root_oval reads an unedited spine (bit for bit); else that frame turned by the derivative of the
// move at the root (uniform: 0.5 (D1 - D0) a segment; uneven: M[0]), which reads D0 and D1 alone
vector tm = normalize(P[1] - P[0]);
vector am = A[0];
if (length(D[0]) <= %(still)s && length(D[1]) <= %(still)s) {
    v@root_tan = tm;
    v@root_axis = am;
} else {
    vector dm = uneven ? M[0] : 0.5 * (D[1] - D[0]) * (K - 1);
    vector rt = normalize(tm + dm / L);
    v@root_tan = rt;
    v@root_axis = qrotate(dihedral(tm, rt), am);
}
int kk = 0;
for (int i = 0; i < n; i++) {
    if (uneven) {
        float u = clamp(S[i] / L, 0, 1);
        while (kk < K - 2 && sh[kk + 1] <= u) kk++;
        float h = sh[kk + 1] - sh[kk];
        float f = (u - sh[kk]) / h, f2 = f * f, f3 = f2 * f;
        N[i] = P[i] + (2 * f3 - 3 * f2 + 1) * D[kk] + (f3 - 2 * f2 + f) * h * M[kk] + (-2 * f3 + 3 * f2) * D[kk + 1]
             + (f3 - f2) * h * M[kk + 1];
        continue;
    }
    float x = S[i] / L * (K - 1);
    int k = min(int(floor(x)), K - 2);
    float f = x - k;
    vector p0 = D[max(k - 1, 0)], p1 = D[k], p2 = D[k + 1], p3 = D[min(k + 2, K - 1)];
    vector d = 0.5 * ((2 * p1) + (-p0 + p2) * f + (2 * p0 - 5 * p1 + 4 * p2 - p3) * f * f
                      + (-p0 + 3 * p1 - 3 * p2 + p3) * f * f * f);
    N[i] = P[i] + d;
}
float len = 0;
for (int i = 0; i < n; i++) {
    vector tn = normalize(N[min(i + 1, n - 1)] - N[max(i - 1, 0)]);
    vector told = normalize(T[i]);
    vector4 q = dihedral(told, tn);
    vector a = qrotate(q, normalize(A[i] - told * dot(A[i], told)));
    a = normalize(a - tn * dot(a, tn));
    setpointattrib(0, "P", pts[i], N[i]);
    setpointattrib(0, "tangentu", pts[i], tn);
    setpointattrib(0, "lock_axis", pts[i], a);
    setpointattrib(0, "lock_minor", pts[i], cross(tn, a));
    if (i > 0) len += distance(N[i], N[i - 1]);
}
// curveu stays the measured spine's (its share along the lock as Resample gave it, before the smoothing): the
// hair loop reads it, and rewritten by the edited spine's arc length an edit of handles equal to the measured ones
// moved the 89.6 cm lock's hair 0.04 cm
// the prim's root (the footprint's centre, Update regions' root) moves only with a moved root: a lock whose root
// stays keeps its measured `root` (spine_build's, not the spine's first point after Root to skin) and its region
if (length(set(cp[0], cp[1], cp[2])) > %(eps)s) v@root = N[0];
v@direction = normalize(N[n - 1] - N[0]);
f@length *= len / L;                    // the measured length, scaled as the spine's own length changed
i@edited = 1;
""" % {"eps": config.ROOT_MOVED_EPS, "still": config.SPINE_STILL}

VEX_MESH_CARRY = """// the carried mesh (v0.2b): each point of an EDITED lock's mesh piece put on the edited spine by the bend that
// moved the spine there, the rule fit_to_lock places a strand by (its place along the lock and its offset in the
// lock's frame, carried): u = the point's pu (on the spine as Root to skin left it, input 1; flipped locks read
// it at 1 - u), its offset from the spine there in that spine's frame (tangent, width axis, thickness axis made
// square), the same offset in the edited spine's frame at the same u (input 2). Points of a lock not edited keep
// their place exactly. Read by the mesh display and region_mesh (Update regions). NOT by the root steps
// (region_join, root_place read the mesh as modelled, mesh_pu): an edit that leaves the root handle in place moves
// no strand root (t84 recheck: reading the carried mesh, hair_base_07 turned 25 deg moved 78 % of its roots by id
// and 16 % off its own root set; where roots sit is the regions' call, and a moved root handle marks them out of
// date).
i@carried = 0;
if (f@pu < 0) return;
string pa = hasprimattrib(2, "mesh_piece") ? "mesh_piece" : "piece";   // v0.4 W1: a measured lock's piece
int s0 = findattribval(1, "prim", pa, i@piece);
int s1 = findattribval(2, "prim", pa, i@piece);
if (s0 < 0 || s1 < 0) return;
if (prim(2, "edited", s1) == 0) return;
int fl = prim(1, "root_flip", s0);
vector uv = set(fl ? 1 - f@pu : f@pu, 0, 0);
vector c0 = primuv(1, "P", s0, uv), c1 = primuv(2, "P", s1, uv);
vector t0 = normalize(primuv(1, "tangentu", s0, uv)), t1 = normalize(primuv(2, "tangentu", s1, uv));
vector a0 = primuv(1, "lock_axis", s0, uv), a1 = primuv(2, "lock_axis", s1, uv);
a0 = normalize(a0 - t0 * dot(a0, t0));
a1 = normalize(a1 - t1 * dot(a1, t1));
vector m0 = cross(t0, a0), m1 = cross(t1, a1);
vector d = v@P - c0;
// B7' width / thickness per handle (edit_section's factors on the edited spine; 1 without)
float fw = 1, ft = 1;
if (haspointattrib(2, "edit_wf")) { fw = primuv(2, "edit_wf", s1, uv); ft = primuv(2, "edit_tf", s1, uv); }
v@P = c1 + t1 * dot(d, t0) + a1 * (dot(d, a0) * fw) + m1 * (dot(d, m0) * ft);
// a tilted lock (edit_tilt): the offset turns about the edited spine's tangent by tilt(the place's share of it), the
// turn the strands get after strand_smooth, so the mesh display, grooming-check and the shot deform's place along
// the piece (VEX_PIECE_U reads MESH_CARRIED) see the turned cross-section
float tl[] = prim(2, "edit_tilt", s1);
if (len(tl) > 0) {
    float sh[] = prim(2, "edit_share", s1);
    float ang = tilt_at_s(tl, sh, tilt_share(tilt_shares(2, s1), uv.x));
    if (ang != 0) v@P = c1 + qrotate(quaternion(ang, t1), v@P - c1);
}
i@carried = 1;
"""
VEX_MESH_CARRY = VEX_TILT_FN + VEX_MESH_CARRY

VEX_EDIT_SECTION = VEX_TILT_FN + r"""// B7' width and thickness per handle (the user, 2026-12-03, "like tilt"): a spine whose prim arrays edit_width /
// edit_thick hold one multiplier a handle (cook_assign, cook_drawn_locks) gets the point factors edit_wf / edit_tf,
// the monotone interpolation of logic.section_at (tilt_at on the multipliers) at each point's arc length share, as
// the tilt is read. fit_to_lock multiplies the strands' offsets across the width / thickness by them, mesh_carry the
// carried mesh's. Nothing is written while no lock has one: the attributes do not exist and the groom is the same
float ew[] = prim(0, "edit_width", @primnum), et[] = prim(0, "edit_thick", @primnum);
if (len(ew) == 0 && len(et) == 0) return;
addpointattrib(0, "edit_wf", 1.0);
addpointattrib(0, "edit_tf", 1.0);
int pts[] = primpoints(0, @primnum);
float S[] = tilt_shares(0, @primnum);
float sh[] = prim(0, "edit_share", @primnum);
for (int i = 0; i < len(pts); i++) {
    if (len(ew) > 0) setpointattrib(0, "edit_wf", pts[i], tilt_at_s(ew, sh, S[i]));
    if (len(et) > 0) setpointattrib(0, "edit_tf", pts[i], tilt_at_s(et, sh, S[i]));
}
"""

CARD_SIDES = 8      # B7' item 11: the drawn lock's proxy card is a closed tube of this many sides (its oval section)
# t227: the section a lock has at its root, one rule for the root oval (where its roots grow) and the made mesh
VEX_ROOT_WIDE_FN = r"""// the stations a lock's root section is read over: 0 .. the first tenth of the spine
int root_reach(int n) { return min(max(1, n / 10), n - 1); }
// point attribute `at` along the spine, each station of the root stretch raised to the widest from it to the stretch's
// end: a card tapers to almost nothing at its root, its hair does not. [0] is the root oval's size before the root
// handle's factor; from the stretch's end on the values are the spine's own, so there is no step, and no pinch in it
function float[] root_wide(int g; int pts[]; string at) {
    float v[];
    foreach (int p; pts) { float x = point(g, at, p); append(v, x); }
    for (int i = root_reach(len(pts)) - 1; i >= 0; i--) v[i] = max(v[i], v[i + 1]);
    return v;
}
"""

# t227: the made mesh only: no waist between the wider root and the lock's own sections
VEX_ROOT_FILL_FN = r"""// what `v` would be with no valley in it: at each station the lower of the highest before it and after it, to J
function float[] no_valley(float v[]; int J) {
    float hi[], o[];
    resize(hi, J + 1); resize(o, J + 1);
    for (int i = J; i >= 0; i--) hi[i] = i == J ? v[i] : max(v[i], hi[i + 1]);
    float lo = v[0];
    for (int i = 0; i <= J; i++) { lo = max(lo, v[i]); o[i] = min(lo, hi[i]); }
    return o;
}
// a size along the lock, raised at its root (v) over its own stations (own): a root handle wider than the rest falls off
// down the lock while the card widens, so the raised root left a waist past the root stretch (5-12 % at x 1.3-2, the
// hair has none). Filled over three root stretches; a valley the lock has of its own (a handle pinched) keeps its depth
void root_fill(float v[]; float own[]; int reach) {
    int J = min(3 * reach, len(v) - 1);
    float a[] = no_valley(v, J), b[] = no_valley(own, J);
    for (int i = 0; i < J; i++)
        if (a[i] > b[i] && b[i] > 0) v[i] = max(v[i], a[i] * own[i] / b[i]);
}
"""

VEX_ROOT_OVAL = VEX_ROOT_WIDE_FN + r"""// note 49 (the user, 2026-12-04): the root area IS the lock's section at its root handle: Width x Depth there (the
// spine's lock_width / lock_thick near its root, times the root handle's factors edit_wf / edit_tf), its width axis
// turned by the tilt at the root (right-handed about the tangent: lock_axis -> lock_minor). region_frame lays it on
// the skin, grooming_adapter._split reads the same values (logic.root_oval)
int pts[] = primpoints(0, @primnum);
if (len(pts) < 2) return;
int p0 = pts[0];
float wf = haspointattrib(0, "edit_wf") ? point(0, "edit_wf", p0) : 1.0;
float tf = haspointattrib(0, "edit_tf") ? point(0, "edit_tf", p0) : 1.0;
vector t = normalize(point(0, "P", pts[1]) - point(0, "P", p0));
vector a = point(0, "lock_axis", p0);
// an edited spine's frame at the root from the root segment's handles only (spine_edit's root_tan / root_axis): a
// handle further along changes no root oval, so no split. Unedited spines keep the measured spine's first step
if (hasprimattrib(0, "root_tan")) {
    vector rt = prim(0, "root_tan", @primnum);
    if (length(rt) > 0.5) {
        t = rt;
        a = prim(0, "root_axis", @primnum);
    }
}
float tl[] = f[]@edit_tilt;
float tilt = len(tl) > 0 ? tl[0] : 0.0;
vector m = cross(t, a);
// the root band of a measured lock is often tapered to almost nothing, so its section at the root is read as the
// widest band of its first tenth (the footprint's rule before note 49; root_wide, the made mesh's too), times the
// root handle's factors
float w0[] = root_wide(0, pts, "lock_width"), d0[] = root_wide(0, pts, "lock_thick");
f@fp_w = w0[0] * wf;
f@fp_d = d0[0] * tf;
v@fp_axis = cos(tilt) * a + sin(tilt) * m;
v@fp_tan = t;
"""

VEX_DRAWN_CARDS = VEX_TILT_FN + VEX_FX_SECTION_LIB + VEX_TIP_RING_LIB + VEX_ROOT_WIDE_FN + VEX_ROOT_FILL_FN + r"""// B7' items 11 / 14 (the user, 2026-12-03): the MADE MESH: every lock (a drawn one's proxy card, a mesh lock's
// mesh as its hair is grown) built from its spine and section, for the mesh display and output 2 "Mesh" (so it can go
// back to modelling). Input 1 SPINES (the edited spine): a tube round each spine, its section the oval the strands
// fill (lock_width x edit_wf across, with Lock width x; lock_thick x edit_tf through, with Lock thickness x, raised to
// the lock's minimum thickness), the frame with its twist (lock_axis) and turned by its tilt (tilt_at at each point's
// share), closed at both ends: mesh_sides 8 an oval, 4 a box (the section's full width x thickness), 2 a flat ribbon
// (one sheet across the width). Prim
// `card_lock` = the lock's id, `card_drawn` 1 on a drawn lock's, `name` its name, point `piece` the lock's piece (-1
// drawn), vertex `uv` (B8', t106 nit 6: u round the section / across the ribbon, v along the lock from the root; a
// cap on a disc of the square). It never feeds the fit, the regions or the capture: nothing of the hair reads it.
// v0.3 (S4, Q13 D): a lock the Section shape effect reshapes (input 2, fx_stack: fx_sec on its spine) gets a ring
// of KR rays instead: the shape itself where every strand takes it whole, else per ray the larger of today's box and
// the shape (the OUTER ENVELOPE, so the mesh always holds the hair)
// t227: at its root the section is the ROOT OVAL (root_oval's fp_w x fp_d, centred on the spine: where the hair's
// roots are) and what the rest of the lock adds (Minimum depth, the mesh's own extents, the card's centre, a shape's own
// depth) comes in over the root stretch (rk). The rig mesh (rig_mesh) keeps the spine's own stations at the root
// the keys' factors a ray of the ring (effects_net._ring_lean), blended at uu as keys_at blends the tables; [] = none
function float[] lean_at(int tb; int tp; string pre; float uu; int nl) {
    float LL[] = prim(tb, pre + "fx_sec_lean", tp), ku[] = prim(tb, pre + "fx_sec_u", tp);
    int nk = len(ku), i0 = 0, i1 = 0; float f = 0, out[];
    if (nl < 1 || len(LL) != nk * nl) return out;
    if (uu >= ku[nk - 1]) i0 = i1 = nk - 1;
    else if (uu > ku[0])
        for (int i = 0; i < nk - 1; i++) if (uu >= ku[i] && uu <= ku[i + 1]) { i0 = i; i1 = i + 1; f = (uu - ku[i]) / max(ku[i + 1] - ku[i], 1e-9); break; }
    resize(out, nl);
    for (int j = 0; j < nl; j++) out[j] = lerp(LL[i0 * nl + j], LL[i1 * nl + j], f);
    return out;
}
addprimattrib(0, "card_lock", -1);
addvertexattrib(0, "uv", {0, 0, 0});
addprimattrib(0, "card_drawn", 0);
addprimattrib(0, "name", "");
addpointattrib(0, "piece", -1);
int N = max(2, atoi(chs("../mesh_sides")));     // the menu's token (2 / 4 / 8), not its index
for (int pr = 0; pr < nprimitives(1); pr++) {
    if (prim(1, "lock_id", pr) < 0) continue;
    int drawn_lk = prim(1, "drawn", pr);
    int pc = drawn_lk ? -1 : prim(1, "piece", pr);
    // v0.4 W1: a measured lock (piece -1, its card's section stored) is built as a drawn lock is: centred, its ring
    int sec_lk = drawn_lk || prim(1, "measured", pr);
    int pts[] = primpoints(1, pr);
    int n = len(pts);
    if (n < 2) continue;
    float tl[] = prim(1, "edit_tilt", pr);
    float sh_[] = prim(1, "edit_share", pr);
    float S[] = tilt_shares(1, pr);
    float tmin = prim(1, "depth_min", pr);
    int hw = haspointattrib(1, "edit_wf");
    int has_ext = haspointattrib(1, "mesh_alo");
    int has_mc = haspointattrib(1, "meas_cx");
    float wm_ = prim(1, "width_mult", pr), tm_ = prim(1, "depth_mult", pr);
    if (wm_ <= 0) wm_ = 1;
    if (tm_ <= 0) tm_ = 1;
    int lid = prim(1, "lock_id", pr);
    string nm = prim(1, "name", pr);
    int fp = findattribval(2, "prim", "lock_id", lid);
    string pre = hasprimattrib(2, "gfx_n") ? "g" : "";      // the whole stack, never the soloed view
    float fsec[];
    if (fp >= 0) fsec = prim(2, pre + "fx_sec", fp);
    int sec = len(fsec) >= 3 && fsec[0] > 0 && (sec_lk || fsec[1] > 0);
    int full = sec && fsec[2] > 0;
    // a reshaped lock's ring: only the rays its shape needs (effects_net.section_ring: the outline simplified within
    // SECTION_RING_TOL of the unit box, at most SECTION_RING_MAX), the same rays on every ring of the lock
    int rays[];
    if (sec) rays = prim(2, pre + "fx_sec_rays", fp);
    if (sec && len(rays) < 3) { resize(rays, KR); for (int j = 0; j < KR; j++) rays[j] = j; }
    int NL = sec ? len(rays) : N;
    int ring[]; resize(ring, n * NL);
    float tqw[] = prim(1, "tip_qw", pr), tqd[] = prim(1, "tip_qd", pr);     // t225: an open tip
    int tref[] = prim(1, "tip_ref", pr);
    int tip = len(tqw) == n && len(tref) == 2;
    vector TA[] = prim(1, "tip_a", pr), TB[] = prim(1, "tip_b", pr);
    float SX[], SY[]; vector SP[];
    if (tip) { resize(SX, n * NL); resize(SY, n * NL); resize(SP, n * NL); }
    // t245: the rings of a card that ends on a slant, while every Section key is the measured card
    int tn = full && len(fsec) > 4 && fsec[4] > 0 ? prim(1, "tipr_n", pr) : 0;
    float td[];
    if (tn > 0) { td = prim(1, "tipr_d", pr); if (int(td[0]) != n) tn = 0; }
    vector CC[], TN[], AX[]; float AG[];
    if (tn > 0) { resize(CC, n); resize(TN, n); resize(AX, n); resize(AG, n); }
    float WW[] = root_wide(1, pts, "lock_width"), DD[] = root_wide(1, pts, "lock_thick");
    int reach = root_reach(n);
    float FW[], FT[], W0[], D0[];                               // the handles' factors, the spine's own sizes x them
    resize(FW, n); resize(FT, n); resize(W0, n); resize(D0, n);
    for (int i = 0; i < n; i++) {
        int p = pts[i];
        float fw = hw ? point(1, "edit_wf", p) : 1.0, ft = hw ? point(1, "edit_tf", p) : 1.0;
        FW[i] = fw; FT[i] = ft;
        W0[i] = point(1, "lock_width", p) * fw; D0[i] = point(1, "lock_thick", p) * ft;
        WW[i] *= fw; DD[i] *= ft;
    }
    root_fill(WW, W0, reach); root_fill(DD, D0, reach);
    for (int i = 0; i < n; i++) {
        int p = pts[i];
        vector c = point(1, "P", p), t = normalize(point(1, "tangentu", p)), a = point(1, "lock_axis", p);
        a = normalize(a - t * dot(a, t));
        vector b = cross(t, a);
        float ang = len(tl) > 0 ? tilt_at_s(tl, sh_, S[i]) : 0.0;
        vector a2 = cos(ang) * a + sin(ang) * b, b2 = cross(t, a2);
        if (tn > 0) { CC[i] = c; TN[i] = t; AX[i] = a; AG[i] = ang; }
        float fw = FW[i], ft = FT[i];
        float rk = i < reach ? smooth(0, reach, i) : 1.0;       // 0 at the root, 1 from the root stretch's end on
        float tm_at = tmin * rk;
        float w = WW[i], th = max(DD[i], tm_at * w);
        // the section's extents about the spine: a mesh lock's own mesh by place (mesh_alo ... x Lock width x /
        // thickness x and the handle's factors), as the hair is placed on it; a drawn lock's oval, centred
        float x0 = -0.5 * w, x1 = 0.5 * w, y0 = -0.5 * th, y1 = 0.5 * th;
        float elo = has_ext ? point(1, "mesh_alo", p) : 0.0, ehi = has_ext ? point(1, "mesh_ahi", p) : 0.0;
        if (has_ext && !drawn_lk && ehi > elo) {
            float wmul = wm_ * fw, tmul = tm_ * ft;
            // the wider of the two on each side: the mesh's own extents (wide curved locks lie off the smoothed spine)
            // and the measured section about the spine (caps, whose samples by place miss part of their edge)
            float ex0 = min(x0, point(1, "mesh_alo", p) * wmul), ex1 = max(x1, point(1, "mesh_ahi", p) * wmul);
            float ey0 = min(y0, point(1, "mesh_mlo", p) * tmul), ey1 = max(y1, point(1, "mesh_mhi", p) * tmul);
            if (rk < 1) { ex0 = lerp(x0, ex0, rk); ex1 = lerp(x1, ex1, rk); ey0 = lerp(y0, ey0, rk); ey1 = lerp(y1, ey1, rk); }
            x0 = ex0; x1 = ex1; y0 = ey0; y1 = ey1;
            float want = tm_at * (x1 - x0);
            if (y1 - y0 < want) { float mid = 0.5 * (y0 + y1); y0 = mid - 0.5 * want; y1 = mid + 0.5 * want; }
        }
        if (has_mc) {                           // v0.4 W1: a measured lock's section about its card's centre
            float mx = point(1, "meas_cx", p) * 0.5 * (x1 - x0) * rk, my = point(1, "meas_cy", p) * 0.5 * (y1 - y0) * rk;
            x0 += mx; x1 += mx; y0 += my; y1 += my;
        }
        if (sec) {
            float asp;
            float R[] = keys_at(2, fp, pre, float(i) / (n - 1), asp);
            float hx = 0.5 * (x1 - x0), hy0 = 0.5 * (y1 - y0), hy = asp > 0 ? asp * hx : hy0;
            if (rk < 1) hy = lerp(hy0, hy, rk);
            float cx = 0.5 * (x0 + x1), cy = 0.5 * (y0 + y1);
            float LN[] = lean_at(2, fp, pre, float(i) / (n - 1), NL);     // capped rays: the corners lean out
            for (int j = 0; j < NL; j++) {
                // the ray is the SHAPE's (the table's angle, where its outline points are; rays were picked there):
                // the ring point is the outline's point on it, stretched to the section box (hx, hy). A ray taken as a
                // physical angle missed the shape's corners on a lock wider than thick (box: 29 % of hair outside)
                float qs = 2 * M_PI * rays[j] / KR;
                vector2 dir = set(cos(qs) * hx, sin(qs) * hy);
                float rr = R[rays[j]] * length(dir);
                dir /= length(dir);
                // partly applied: the larger of that and today's box (hx, hy0) along the same direction (Q13 D)
                if (!full) rr = max(rr, 1.0 / max(abs(dir.x) / hx, abs(dir.y) / hy0));
                if (len(LN) > 0) rr *= LN[j];
                int np = addpoint(0, c + a2 * (cx + rr * dir.x) + b2 * (cy + rr * dir.y));
                setpointattrib(0, "piece", np, pc);
                ring[i * NL + j] = np;
                if (tip) {
                    SX[i * NL + j] = cx + rr * dir.x; SY[i * NL + j] = cy + rr * dir.y;
                    SP[i * NL + j] = c + a2 * (cx + rr * dir.x) + b2 * (cy + rr * dir.y);
                }
            }
            continue;
        }
        for (int j = 0; j < N; j++) {
            float q = 2 * M_PI * j / N;
            float cx = cos(q), cy = sin(q);
            if (N == 4) { q += M_PI / 4; cx = cos(q) >= 0 ? 1 : -1; cy = sin(q) >= 0 ? 1 : -1; }   // the box's corners
            float sx = 0.5 * (x0 + x1) + 0.5 * (x1 - x0) * cx, sy = 0.5 * (y0 + y1) + 0.5 * (y1 - y0) * cy;
            int np = addpoint(0, c + a2 * sx + b2 * sy);
            setpointattrib(0, "piece", np, pc);
            ring[i * N + j] = np;
            if (tip) { SX[i * N + j] = sx; SY[i * N + j] = sy; SP[i * N + j] = c + a2 * sx + b2 * sy; }
        }
    }
    // t245: past i0 the card's own rings (`logic.tip_rings`), the last one its slanted end edge
    if (tn > 0) {
        int i0 = int(td[1]);
        float th0 = max(DD[i0], 1e-9), sc = max(th0, tmin * WW[i0]) / th0;      // Minimum depth, as at station i0
        for (int i = i0 + 1; i < n; i++) {
            vector Y[]; resize(Y, tn);
            vector mid = 0;
            for (int m = 0; m < tn; m++) {
                int at = 4 + ((i - i0 - 1) * tn + m) * 4;
                float x = clamp(td[at], 0, 1) * (n - 1);
                int s = min(int(floor(x)), n - 2);
                float f = x - s;
                vector t = normalize(lerp(TN[s], TN[s + 1], f)), a = lerp(AX[s], AX[s + 1], f);
                a = normalize(a - t * dot(a, t));
                vector b = cross(t, a);
                float ang = lerp(AG[s], AG[s + 1], f);
                vector a2 = cos(ang) * a + sin(ang) * b, b2 = cross(t, a2);
                Y[m] = lerp(CC[s], CC[s + 1], f) + a2 * (td[at + 1] * wm_ * lerp(FW[s], FW[s + 1], f))
                     + b2 * (td[at + 2] * tm_ * sc * lerp(FT[s], FT[s + 1], f)) + t * td[at + 3];
                mid += Y[m] / tn;
            }
            for (int j = 0; j < NL; j++) {
                float x = float(rays[j]) / KR * tn;
                int at = 5 + (i - i0 - 1) * NL + j;
                float ln = at < len(fsec) ? fsec[at] : 1.0;     // capped rays: the corners lean out (effects_net.tip_ring)
                int ma, mb; float f;
                tipr_pick(x, tn, ma, mb, f);
                vector q = mid + (lerp(Y[ma], Y[mb], f) - mid) * ln;
                setpointattrib(0, "P", ring[i * NL + j], q);
                if (tip) SP[i * NL + j] = q;
            }
        }
    }
    // the open tip: each ring point's own offset before the tip added back, as the strands' (strand_tip)
    if (tip)
        for (int i = 0; i < n; i++) {
            if (tqw[i] == 0 && tqd[i] == 0) continue;
            for (int j = 0; j < NL; j++) {
                int k = i * NL + j;
                setpointattrib(0, "P", ring[k], SP[k] + TA[i] * (SX[tref[0] * NL + j] * tqw[i])
                                                      + TB[i] * (SY[tref[1] * NL + j] * tqd[i]));
            }
        }
    for (int i = 0; i < n - 1; i++)
        for (int j = 0; j < (NL == 2 ? 1 : NL); j++) {          // a ribbon (2) is one sheet, not two faces back to back
            int j1 = (j + 1) % NL;
            int f = addprim(0, "poly", ring[i * NL + j], ring[i * NL + j1], ring[(i + 1) * NL + j1], ring[(i + 1) * NL + j]);
            float u0 = NL == 2 ? 0.0 : float(j) / NL, u1 = NL == 2 ? 1.0 : float(j + 1) / NL;
            float v0 = float(i) / (n - 1), v1 = float(i + 1) / (n - 1);
            setvertexattrib(0, "uv", f, 0, set(u0, v0, 0));
            setvertexattrib(0, "uv", f, 1, set(u1, v0, 0));
            setvertexattrib(0, "uv", f, 2, set(u1, v1, 0));
            setvertexattrib(0, "uv", f, 3, set(u0, v1, 0));
            setprimattrib(0, "card_lock", f, lid);
            setprimattrib(0, "card_drawn", f, drawn_lk);
            setprimattrib(0, "name", f, nm);
        }
    if (NL < 3) continue;
    int cap0[], cap1[];
    for (int j = 0; j < NL; j++) { append(cap0, ring[NL - 1 - j]); append(cap1, ring[(n - 1) * NL + j]); }
    int f0 = addprim(0, "poly", cap0);
    int f1 = addprim(0, "poly", cap1);
    for (int j = 0; j < NL; j++) {
        float q0 = 2 * M_PI * (NL - 1 - j) / NL, q1 = 2 * M_PI * j / NL;
        setvertexattrib(0, "uv", f0, j, set(0.5 + 0.5 * cos(q0), 0.5 + 0.5 * sin(q0), 0));
        setvertexattrib(0, "uv", f1, j, set(0.5 + 0.5 * cos(q1), 0.5 + 0.5 * sin(q1), 0));
    }
    setprimattrib(0, "card_lock", f0, lid); setprimattrib(0, "name", f0, nm);
    setprimattrib(0, "card_lock", f1, lid); setprimattrib(0, "name", f1, nm);
    setprimattrib(0, "card_drawn", f0, drawn_lk); setprimattrib(0, "card_drawn", f1, drawn_lk);
}
"""

VEX_RIG_MESH = VEX_TILT_FN + VEX_FX_SECTION_LIB + VEX_DET_COSSIN + r"""// v0.4 W2 (docs/plans/grooming_v0_4.md 5.2): the RIG
// MESH, output 3: the made mesh for rig / anim, its topology frozen per lock. Input 1 the edited spines with each lock's
// frozen place (rig_slots: prim rig_slot, rig_rings R, rig_sides S; slot -1 = not in the rig), input 2 fx_stack (the
// Section shape, as made_mesh reads it). Per lock the same section about the same spine as made_mesh, but on S rays
// whatever the shape or mesh_sides (an unshaped lock: the oval through its section box; a reshaped one: the shape's
// outline at the S ray angles, r_at, the outer envelope while it is partly applied), rings at every spine point, then
// R rings at equal arc length along the spine (each ring point the linear mix of the two spine rings around it).
// Point order: locks by lock_id; per lock ring 0 (root) .. R-1, each ring side 0 .. S-1 from the +width axis
// (lock_axis turned by the tilt) towards the depth axis tangentu x width axis (side S/4 on it), the turn of W1a's
// measured outline, the section tables and made_mesh (counter-clockwise seen from the tip); then the root cap's
// centre and the tip cap's (fixed fans, S triangles each). Vertex `uv` (texturing: u round, the seam
// duplicated, v root to tip; caps a disc), vertex `groom_id` (logic.groom_id_uv: the slot's cell, u = side / S, v =
// rig ring v, caps' centres at v 0 / 1), point int `lock_id`, prim `name`. cos / sin only through det_cossin (v0.3:
// VEX's sin() was 1 ulp off in some runs), every sum in a fixed order: the same bytes in every process.
#define COLS @COLS@
#define GUT @GUT@
#define RV0 @RV0@
vector gid(int slot; float u; float v) {
    float cell = 1.0 / COLS;
    return set(cell * ((slot % COLS) + GUT + (1.0 - 2.0 * GUT) * u), cell * ((slot / COLS) + GUT + (1.0 - 2.0 * GUT) * v), 0);
}
float ring_v(int r; int R) { return RV0 + (1.0 - 2.0 * RV0) * r / max(R - 1, 1); }
addpointattrib(0, "lock_id", -1);
addprimattrib(0, "name", "");
addvertexattrib(0, "uv", {0, 0, 0});
addvertexattrib(0, "groom_id", {0, 0, 0});
setattribtypeinfo(0, "vertex", "uv", "texturecoord");
setattribtypeinfo(0, "vertex", "groom_id", "texturecoord");
int ids[], prs[];
for (int pr = 0; pr < nprimitives(1); pr++) {
    int lid = prim(1, "lock_id", pr);
    if (lid < 0 || prim(1, "rig_slot", pr) < 0) continue;
    append(ids, lid); append(prs, pr);
}
int order[] = argsort(ids);
foreach (int oi; order) {
    int pr = prs[oi], lid = ids[oi];
    int slot = prim(1, "rig_slot", pr), RR = prim(1, "rig_rings", pr), SS = prim(1, "rig_sides", pr);
    int pts[] = primpoints(1, pr);
    int n = len(pts);
    if (n < 2 || RR < 2 || SS < 3) continue;
    int drawn_lk = prim(1, "drawn", pr);
    float tl[] = prim(1, "edit_tilt", pr);
    float sh_[] = prim(1, "edit_share", pr);
    float S[] = tilt_shares(1, pr);
    float tmin = prim(1, "depth_min", pr);
    int hw = haspointattrib(1, "edit_wf");
    int has_ext = haspointattrib(1, "mesh_alo");
    float wm_ = prim(1, "width_mult", pr), tm_ = prim(1, "depth_mult", pr);
    if (wm_ <= 0) wm_ = 1;
    if (tm_ <= 0) tm_ = 1;
    string nm = prim(1, "name", pr);
    int fp = findattribval(2, "prim", "lock_id", lid);
    string pre = hasprimattrib(2, "gfx_n") ? "g" : "";      // the whole stack, never the soloed view
    float fsec[];
    if (fp >= 0) fsec = prim(2, pre + "fx_sec", fp);
    int sec = len(fsec) >= 3 && fsec[0] > 0 && (drawn_lk || fsec[1] > 0);
    int full = sec && fsec[2] > 0;
    vector2 ray[]; resize(ray, SS);
    float tha[]; resize(tha, SS);
    for (int s = 0; s < SS; s++) {
        tha[s] = 2 * M_PI * s / SS;                          // side s's angle from the width axis towards the depth axis
        ray[s] = det_cossin(tha[s]);
    }
    vector rp[]; resize(rp, n * SS);
    float tqw[] = prim(1, "tip_qw", pr), tqd[] = prim(1, "tip_qd", pr);     // t225: an open tip, as made_mesh's
    int tref[] = prim(1, "tip_ref", pr);
    int tip = len(tqw) == n && len(tref) == 2;
    vector TA[] = prim(1, "tip_a", pr), TB[] = prim(1, "tip_b", pr);
    float SX[], SY[];
    if (tip) { resize(SX, n * SS); resize(SY, n * SS); }
    vector cen[]; resize(cen, n);
    for (int i = 0; i < n; i++) {
        int p = pts[i];
        vector c = point(1, "P", p), t = normalize(point(1, "tangentu", p)), a = point(1, "lock_axis", p);
        a = normalize(a - t * dot(a, t));
        vector b = cross(t, a);
        float ang = len(tl) > 0 ? tilt_at_s(tl, sh_, S[i]) : 0.0;
        vector2 ct = det_cossin(ang);
        vector a2 = ct.x * a + ct.y * b, b2 = cross(t, a2);
        float fw = hw ? point(1, "edit_wf", p) : 1.0, ft = hw ? point(1, "edit_tf", p) : 1.0;
        float w = point(1, "lock_width", p) * fw, th = max(point(1, "lock_thick", p) * ft, tmin * w);
        float x0 = -0.5 * w, x1 = 0.5 * w, y0 = -0.5 * th, y1 = 0.5 * th;     // made_mesh's section box, as it is
        float elo = has_ext ? point(1, "mesh_alo", p) : 0.0, ehi = has_ext ? point(1, "mesh_ahi", p) : 0.0;
        if (has_ext && !drawn_lk && ehi > elo) {
            float wmul = wm_ * fw, tmul = tm_ * ft;
            x0 = min(x0, point(1, "mesh_alo", p) * wmul); x1 = max(x1, point(1, "mesh_ahi", p) * wmul);
            y0 = min(y0, point(1, "mesh_mlo", p) * tmul); y1 = max(y1, point(1, "mesh_mhi", p) * tmul);
            float want = tmin * (x1 - x0);
            if (y1 - y0 < want) { float mid = 0.5 * (y0 + y1); y0 = mid - 0.5 * want; y1 = mid + 0.5 * want; }
        }
        float hx = 0.5 * (x1 - x0), hy0 = 0.5 * (y1 - y0), hy = hy0;
        float cx = 0.5 * (x0 + x1), cy = 0.5 * (y0 + y1);
        float R[];
        if (sec) {
            float asp;
            R = keys_at(2, fp, pre, float(i) / (n - 1), asp);
            if (asp > 0) hy = asp * hx;
        }
        cen[i] = c;
        for (int s = 0; s < SS; s++) {
            float sx = cx + hx * ray[s].x, sy = cy + hy0 * ray[s].y;
            if (sec) {
                vector2 dir = set(ray[s].x * hx, ray[s].y * hy);
                float dl = length(dir);
                float rr = r_at(R, tha[s]) * dl;
                dir /= max(dl, 1e-12);
                if (!full) rr = max(rr, 1.0 / max(abs(dir.x) / hx, abs(dir.y) / hy0));
                sx = cx + rr * dir.x; sy = cy + rr * dir.y;
            }
            rp[i * SS + s] = c + a2 * sx + b2 * sy;
            if (tip) { SX[i * SS + s] = sx; SY[i * SS + s] = sy; }
        }
    }
    if (tip)
        for (int i = 0; i < n; i++) {
            if (tqw[i] == 0 && tqd[i] == 0) continue;
            for (int s = 0; s < SS; s++) {
                int k = i * SS + s;
                rp[k] += TA[i] * (SX[tref[0] * SS + s] * tqw[i]) + TB[i] * (SY[tref[1] * SS + s] * tqd[i]);
            }
        }
    // R rings at equal arc length along the spine
    float acc[]; resize(acc, n);
    for (int i = 1; i < n; i++) acc[i] = acc[i - 1] + distance(cen[i], cen[i - 1]);
    float total = acc[n - 1];
    int grid[]; resize(grid, RR * SS);
    vector c0 = 0, c1 = 0;
    int k = 0;
    for (int r = 0; r < RR; r++) {
        float tt = total * r / (RR - 1);
        while (k < n - 2 && acc[k + 1] < tt) k++;
        float dk = acc[k + 1] - acc[k];
        float f = dk > 0 ? clamp((tt - acc[k]) / dk, 0.0, 1.0) : 0.0;
        if (r == RR - 1) { k = n - 2; f = 1.0; }
        for (int s = 0; s < SS; s++) {
            vector q = lerp(rp[k * SS + s], rp[(k + 1) * SS + s], f);
            if (r == 0) c0 += q;
            if (r == RR - 1) c1 += q;
            int np = addpoint(0, q);
            setpointattrib(0, "lock_id", np, lid);
            grid[r * SS + s] = np;
        }
    }
    int cp0 = addpoint(0, c0 / SS), cp1 = addpoint(0, c1 / SS);
    setpointattrib(0, "lock_id", cp0, lid);
    setpointattrib(0, "lock_id", cp1, lid);
    // sides: (r, s) (r+1, s) (r+1, s+1) (r, s+1), Houdini's winding facing out
    for (int r = 0; r < RR - 1; r++)
        for (int s = 0; s < SS; s++) {
            int s1 = (s + 1) % SS;
            int fq = addprim(0, "poly", grid[r * SS + s], grid[(r + 1) * SS + s], grid[(r + 1) * SS + s1], grid[r * SS + s1]);
            float u0 = float(s) / SS, u1 = float(s + 1) / SS;
            float v0 = float(r) / (RR - 1), v1 = float(r + 1) / (RR - 1);
            float g0 = ring_v(r, RR), g1 = ring_v(r + 1, RR);
            setvertexattrib(0, "uv", fq, 0, set(u0, v0, 0));
            setvertexattrib(0, "uv", fq, 1, set(u0, v1, 0));
            setvertexattrib(0, "uv", fq, 2, set(u1, v1, 0));
            setvertexattrib(0, "uv", fq, 3, set(u1, v0, 0));
            setvertexattrib(0, "groom_id", fq, 0, gid(slot, u0, g0));
            setvertexattrib(0, "groom_id", fq, 1, gid(slot, u0, g1));
            setvertexattrib(0, "groom_id", fq, 2, gid(slot, u1, g1));
            setvertexattrib(0, "groom_id", fq, 3, gid(slot, u1, g0));
            setprimattrib(0, "name", fq, nm);
        }
    // caps: a fan round each centre, the root's facing away from the tip
    float gr = ring_v(0, RR), gt = ring_v(RR - 1, RR);
    for (int s = 0; s < SS; s++) {
        int s1 = (s + 1) % SS;
        float u0 = float(s) / SS, u1 = float(s + 1) / SS;
        vector d0 = set(0.5 + 0.5 * ray[s].x, 0.5 + 0.5 * ray[s].y, 0), d1 = set(0.5 + 0.5 * ray[s1].x, 0.5 + 0.5 * ray[s1].y, 0);
        int f0 = addprim(0, "poly", cp0, grid[s], grid[s1]);
        setvertexattrib(0, "uv", f0, 0, {0.5, 0.5, 0});
        setvertexattrib(0, "uv", f0, 1, d0);
        setvertexattrib(0, "uv", f0, 2, d1);
        setvertexattrib(0, "groom_id", f0, 0, gid(slot, 0.5, 0.0));
        setvertexattrib(0, "groom_id", f0, 1, gid(slot, u0, gr));
        setvertexattrib(0, "groom_id", f0, 2, gid(slot, u1, gr));
        setprimattrib(0, "name", f0, nm);
    }
    for (int s = 0; s < SS; s++) {
        int s1 = (s + 1) % SS;
        float u0 = float(s) / SS, u1 = float(s + 1) / SS;
        vector d0 = set(0.5 + 0.5 * ray[s].x, 0.5 + 0.5 * ray[s].y, 0), d1 = set(0.5 + 0.5 * ray[s1].x, 0.5 + 0.5 * ray[s1].y, 0);
        int f1 = addprim(0, "poly", cp1, grid[(RR - 1) * SS + s1], grid[(RR - 1) * SS + s]);
        setvertexattrib(0, "uv", f1, 0, {0.5, 0.5, 0});
        setvertexattrib(0, "uv", f1, 1, d1);
        setvertexattrib(0, "uv", f1, 2, d0);
        setvertexattrib(0, "groom_id", f1, 0, gid(slot, 0.5, 1.0));
        setvertexattrib(0, "groom_id", f1, 1, gid(slot, u1, gt));
        setvertexattrib(0, "groom_id", f1, 2, gid(slot, u0, gt));
        setprimattrib(0, "name", f1, nm);
    }
}
""".replace("@COLS@", str(config.RIG_GRID_COLUMNS)).replace("@GUT@", repr(float(config.RIG_GUTTER))).replace(
    "@RV0@", repr(float(config.RIG_RING_V0)))

# v0.4 W2: each lock's place in the rig mesh (logic.rig_layout over W1a's RigRecord) as prim attributes on the spines
PY_RIG_SLOTS = '''from apps.houdini import grooming_adapter
from tools.fx.grooming import logic
geo = hou.pwd().geometry()
for _n, _d in (("rig_slot", -1), ("rig_rings", 0), ("rig_sides", 0)):
    geo.addAttrib(hou.attribType.Prim, _n, _d)
ids = geo.primIntAttribValues("lock_id")
ex = geo.primIntAttribValues("excluded") if geo.findPrimAttrib("excluded") else (0,) * len(ids)
record = grooming_adapter.read_data(hou.pwd().parent()).rig       # W1a: the frozen record, None before a rig publish
lay = logic.rig_layout([i for i, e in zip(ids, ex) if i >= 0 and not e], record)
none = logic.RigSlot(-1, -1, 0, 0)
got = [lay.get(i, none) if not e else none for i, e in zip(ids, ex)]
geo.setPrimIntAttribValues("rig_slot", [g.slot for g in got])
geo.setPrimIntAttribValues("rig_rings", [g.rings for g in got])
geo.setPrimIntAttribValues("rig_sides", [g.sides for g in got])
'''

VEX_MESH_SHOW = """// the mesh display of an edited lock: its mesh on the edited spine (MESH_CARRIED, the same points)
if (point(1, "carried", @ptnum)) @P = point(1, "P", @ptnum);
"""

VEX_FOLLICLE = """// a drawn lock in a shot (U2): each strand follows the skin at its root rigidly, as a hair follows its follicle:
// the frame at the root on the rest scalp (input 1: the polygon's normal and its first edge made square) to the
// same polygon of the animated scalp (input 2). Point Deform captured on the scalp (t79 s3) stretched a fringe
// lock 2-3.5 % on sh025 where mesh-lock hair captured the same way stretched up to 46 %: the scalp's own local
// stretch, read far from the skin; this keeps strand length (1.0000) and roots on the animated skin (0.003 cm)
int pr = pointprims(0, @ptnum)[0];
vector r = point(0, "P", primpoint(0, pr, 0));
int hp; vector huv;
xyzdist(1, r, hp, huv);
if (hp < 0) return;
int pts[] = primpoints(1, hp);
vector p0 = primuv(1, "P", hp, huv), n0 = normalize(prim_normal(1, hp, huv));
vector e0 = point(1, "P", pts[1]) - point(1, "P", pts[0]); e0 = normalize(e0 - n0 * dot(e0, n0));
vector p1 = primuv(2, "P", hp, huv), n1 = normalize(prim_normal(2, hp, huv));
vector e1 = point(2, "P", pts[1]) - point(2, "P", pts[0]); e1 = normalize(e1 - n1 * dot(e1, n1));
matrix3 m0 = set(e0, cross(n0, e0), n0), m1 = set(e1, cross(n1, e1), n1);
@P = p1 + (@P - p0) * transpose(m0) * m1;
"""

VEX_PIECE_U = """// the shot deform's capture of a lock's strands at rest (v0.2b B-3, the user's decision 2026-11-22), per strand:
// each point's place along its lock's OWN piece, `dfu` = the `pu` of the nearest point of that piece's faces (input 1
// MESH_CARRIED: an edited lock's strands lie on its carried piece; input 2 SPINES), never another lock's piece. And its
// root's neighbours on the rest hair mesh (input 3, any piece: the skin's), `rnb` / `rnw`, which hold the root zone on
// the skin (VEX_PIECE_ROOT). v0.1's Point Deform captured each point on every mesh point within 2 cm, whatever lock it
// belonged to (47 %% of the weight on average from other locks), and folded fringe locks whose piece does not fold
int lid = i@lock_id;
int sp = findattribval(2, "prim", "lock_id", lid);
if (sp < 0) return;
int pc = hasprimattrib(2, "mesh_piece") ? prim(2, "mesh_piece", sp) : prim(2, "piece", sp);   // v0.4 W1
if (pc < 0) return;
string grp = "@piece=" + itoa(pc);
int pts[] = primpoints(0, @primnum);
int np = len(pts);
float us[]; resize(us, np);
for (int i = 0; i < np; i++) {
    int hp; vector uv;
    xyzdist(1, grp, point(0, "P", pts[i]), hp, uv);
    us[i] = hp >= 0 ? primuv(1, "pu", hp, uv) : 0.0;
}
// the place never goes back along the strand, in the way the strand runs (a flipped lock's runs down): a point past
// its piece's end, or over a hook, can find its nearest face on another part of the piece
if (np > 3) {
    float run = us[int(np * 0.75)] - us[int(np * 0.25)];
    for (int i = 1; i < np; i++) us[i] = run >= 0 ? max(us[i], us[i - 1]) : min(us[i], us[i - 1]);
}
for (int i = 0; i < np; i++) setpointattrib(0, "dfu", pts[i], us[i]);
// the root's place on the piece as modelled (input 3) minus its place on the carried one: 0 for a lock not edited (the
// same mesh); for an edited lock the root anchor turns by the rotation at the modelled place, so its roots stay the
// unedited lock's (t84 round 3: hair_bang_19 turned 25 deg moved its roots 0.126 cm in sh020 frame 10, its root
// places having slid up to 0.11 along a piece whose rotation changes fast there)
{
    int rhp; vector ruv;
    xyzdist(3, grp, point(0, "P", pts[0]), rhp, ruv);
    f@rdfu_shift = rhp >= 0 ? primuv(3, "pu", rhp, ruv) - us[0] : 0.0;
}
float rad = %(rr)s / max(chf("../unit_cm"), 1e-6);
vector r = point(0, "P", pts[0]);
int nb[] = nearpoints(3, "", r, rad, %(rn)d);
if (len(nb) < 4) { nb = nearpoints(3, "", r, 1e9, %(rn)d); rad = max(rad, distance(r, point(3, "P", nb[-1]))); }
float wt[]; resize(wt, len(nb));
for (int i = 0; i < len(nb); i++) { float z = distance(r, point(3, "P", nb[i])) / rad; wt[i] = exp(-2.0 * z * z); }
i[]@rnb = nb; f[]@rnw = wt;
""" % {"rr": config.ROOT_ANCHOR_CM, "rn": config.ROOT_ANCHOR_POINTS}

VEX_PIECE_SAMPLES = """// rest only (recooks when the rest mesh or an edit changes, never per frame): one polyline per lock id (prim number =
// lock id; a lock without a piece gets an empty one), config.PIECE_SAMPLES points along its piece's `pu`; each lists
// the piece's points in its Gaussian window (`idx`, `w` summing to 1), their rest centre `c0` and carried centre `e0`.
// Input 1 the rest hair mesh with `Pc` (its point on MESH_CARRIED), input 2 SPINES
int K = %(k)d;
float sig = %(sb)s / (K - 1);
int nl = nprimitives(2);
int maxlid = -1;
for (int sp = 0; sp < nl; sp++) maxlid = max(maxlid, prim(2, "lock_id", sp));
for (int l = 0; l <= maxlid; l++) addprim(0, "polyline");
for (int sp = 0; sp < nl; sp++) {
    int lid = prim(2, "lock_id", sp), pc = hasprimattrib(2, "mesh_piece") ? prim(2, "mesh_piece", sp) : prim(2, "piece", sp);
    if (pc < 0) continue;
    int mp[] = expandpointgroup(1, "@piece=" + itoa(pc));
    int n = len(mp);
    if (n < 3) continue;
    float pus[]; resize(pus, n);
    for (int i = 0; i < n; i++) pus[i] = point(1, "pu", mp[i]);
    int ord[] = argsort(pus);
    int lo = 0;
    int made[]; resize(made, K);
    for (int k = 0; k < K; k++) {
        // whole windows only: the samples run from 2 sigma to 1 - 2 sigma (a one-sided window at a piece's end
        // sat inward by an amount that follows the points' spacing and kinked strands there, hair_back_14 on
        // sh025); a strand point past the first / last sample is carried rigidly by it
        float uk = 2 * sig + (1 - 4 * sig) * float(k) / (K - 1);
        while (lo < n && pus[ord[lo]] < uk - 3 * sig) lo++;
        int idx[]; float w[];
        // sums of offsets from the window's first point: positions far from the origin lose their last digits in a
        // 32-bit sum (a shot ~330 m out: 0.34 cm on a window of 2,600 points, a centre that jittered frame to frame)
        vector ref0 = 0, refe = 0, c0 = 0, e0 = 0; float ws = 0;
        for (int j = lo; j < n && pus[ord[j]] <= uk + 3 * sig; j++) {
            int pt = mp[ord[j]];
            float z = (pus[ord[j]] - uk) / sig;
            float wt = exp(-0.5 * z * z);
            vector x0 = point(1, "P", pt), xe = point(1, "Pc", pt);
            if (len(idx) == 0) { ref0 = x0; refe = xe; }
            append(idx, pt); append(w, wt); c0 += wt * (x0 - ref0); e0 += wt * (xe - refe); ws += wt;
        }
        int p = addpoint(0, {0, 0, 0});
        if (ws > 1e-9) {
            for (int j = 0; j < len(w); j++) w[j] /= ws;
            setpointattrib(0, "P", p, ref0 + c0 / ws);
            setpointattrib(0, "c0", p, ref0 + c0 / ws); setpointattrib(0, "e0", p, refe + e0 / ws);
            setpointattrib(0, "idx", p, idx); setpointattrib(0, "w", p, w);
            made[k] = 1;
        }
        addvertex(0, lid, p);
    }
    // a place along the piece with none of its points near (a gap in pu): the nearest place that has some
    int pp[] = primpoints(0, lid);
    for (int pass = 0; pass < 2; pass++) {
        for (int kk = 1; kk < K; kk++) {
            int k = pass == 0 ? kk : K - 1 - kk, f = pass == 0 ? k - 1 : k + 1;
            if (made[k] || !made[f]) continue;
            int sidx[] = point(0, "idx", pp[f]); float sw[] = point(0, "w", pp[f]);
            vector sc0 = point(0, "c0", pp[f]), se0 = point(0, "e0", pp[f]);
            setpointattrib(0, "P", pp[k], sc0); setpointattrib(0, "c0", pp[k], sc0); setpointattrib(0, "e0", pp[k], se0);
            setpointattrib(0, "idx", pp[k], sidx); setpointattrib(0, "w", pp[k], sw);
            made[k] = 1;
        }
    }
    setprimattrib(0, "piece", lid, pc);
    int ed = prim(2, "edited", sp);
    setprimattrib(0, "edited", lid, ed);
}
""" % {"k": config.PIECE_SAMPLES, "sb": config.PIECE_SIGMA_BINS}

VEX_PIECE_FIT = """// per frame, per place along each piece (in parallel): its window's centre in the animated hair mesh (input 1) and the
// best rotation rest (input 2) -> frame (Kabsch: SVD of the weighted covariance; row vectors, (x0 - c0) * rot ~
// x1 - c1). `e1` = c1 (a lock not edited follows its piece); VEX_PIECE_FK rebuilds it for an edited lock
int idx[] = i[]@idx;
float w[] = f[]@w;
3@rot = ident();
v@c1 = v@c0; v@e1 = v@e0;
if (len(idx) < 3) return;
// a sum of offsets from the window's first point (32-bit floats lose the last digits of positions far from the
// origin: summed as they are, a centre ~330 m out was 0.34 cm off and jittered from frame to frame)
vector ref1 = point(1, "P", idx[0]), m1 = 0;
for (int j = 0; j < len(idx); j++) { vector x1 = point(1, "P", idx[j]); m1 += w[j] * (x1 - ref1); }
m1 += ref1;
matrix3 H = 0;
for (int j = 0; j < len(idx); j++) {
    vector x0 = point(2, "P", idx[j]), x1 = point(1, "P", idx[j]);
    H += w[j] * outerproduct(x0 - v@c0, x1 - m1);
}
matrix3 Uu, V; vector S;
svddecomp(H, Uu, S, V);
matrix3 r = Uu * transpose(V);
if (determinant(r) < 0) { matrix3 F = ident(); setcomp(F, -1, 2, 2); r = Uu * F * transpose(V); }
vector c1 = m1;
3@rot = r; v@c1 = c1; v@e1 = c1;
"""

VEX_PIECE_FK = """// an EDITED lock's centreline in the frame (U4 as changed by the user, 2026-11-22): rebuilt from its root, each rest
// segment of its carried centre (e0) turned by its piece's rotation there: no stretch, its bends against the piece
// kept. Before this the rotations came from v0.1's Point Deform of the unedited spine, which folded where v0.1 folded
int pp[] = primpoints(0, @primnum);
int n = len(pp);
if (n < 2) return;
if (!i@edited) return;
vector4 Qn[]; resize(Qn, n);
for (int k = 0; k < n; k++) { matrix3 Rk = point(0, "rot", pp[k]); Qn[k] = quaternion(Rk); }
matrix3 R0 = qconvert(Qn[0]);
vector c0 = point(0, "c0", pp[0]), c1 = point(0, "c1", pp[0]), e0p = point(0, "e0", pp[0]);
vector e1 = c1 + (e0p - c0) * R0;
setpointattrib(0, "e1", pp[0], e1);
for (int k = 1; k < n; k++) {
    vector4 qa = Qn[k - 1], qb = Qn[k];
    if (dot(qa, qb) < 0) qb = -qb;
    matrix3 Rm = qconvert(normalize(qa + qb));
    vector ea = point(0, "e0", pp[k - 1]), eb = point(0, "e0", pp[k]);
    // the piece's own length change over this segment (the plan, 2026-11-23: the edit adds no stretch of its own, the
    // animation's it takes like the unedited lock; kept at rest length, an edited lock was 3-4 % shorter than the
    // unedited one where sh025's pieces stretch)
    vector ca0 = point(0, "c0", pp[k - 1]), cb0 = point(0, "c0", pp[k]), ca1 = point(0, "c1", pp[k - 1]), cb1 = point(0, "c1", pp[k]);
    float l0 = distance(ca0, cb0);
    float st = l0 > 1e-9 ? distance(ca1, cb1) / l0 : 1.0;
    e1 += (eb - ea) * Rm * st;
    setpointattrib(0, "e1", pp[k], e1);
}
"""

VEX_PIECE_ROOT = """// per strand: where its root's neighbours on the hair mesh move (their weighted centre, rest input 1 -> frame input 2).
// The root zone takes this translation with the rotation of the frame along the piece there (VEX_PIECE_DEFORM): a
// rotation fitted to the neighbours alone is ill-posed where they lie near one line (a ribbon's edge: roots 0.9 cm off)
int nb[] = i[]@rnb;
float wt[] = f[]@rnw;
if (len(nb) < 1) return;
vector r0 = point(1, "P", nb[0]), r1 = point(2, "P", nb[0]);       // offsets from the first: 32-bit sums
vector c0 = 0, c1 = 0; float ws = 0;
for (int i = 0; i < len(nb); i++) { vector a = point(1, "P", nb[i]), b = point(2, "P", nb[i]); c0 += wt[i] * (a - r0); c1 += wt[i] * (b - r1); ws += wt[i]; }
if (ws <= 0) return;
v@rc0 = r0 + c0 / ws; v@rc1 = r1 + c1 / ws; i@rok = 1;
"""

VEX_PIECE_DEFORM = """// the shot deform of a lock of the mesh (v0.2b B-3): each strand point carried by its piece at its place along it, P =
// e1(u) + (P - e0(u)) * rot(u) (input 1 VEX_PIECE_FIT / _FK, one polyline per lock id), the rotation slerped between
// samples; near the root it blends from the root anchor (VEX_PIECE_ROOT) over config.ROOT_BLEND of the strand. A lock
// without a piece (a drawn one) is left as it is
int pr = pointprims(0, @ptnum)[0];
int lid = prim(0, "lock_id", pr);
if (lid < 0 || lid >= nprimitives(1)) return;
int n = primvertexcount(1, lid);
if (n < 2) return;
float sg = %(sb)s / (n - 1);
float u = clamp((f@dfu - 2 * sg) / max(1 - 4 * sg, 1e-6), 0.0, 1.0) * (n - 1);
int i0 = min(int(floor(u)), n - 2);
float t = u - i0;
int a = primpoint(1, lid, i0), b = primpoint(1, lid, i0 + 1);
vector e0a = point(1, "e0", a), e0b = point(1, "e0", b), e1a = point(1, "e1", a), e1b = point(1, "e1", b);
vector e0 = lerp(e0a, e0b, t), e1 = lerp(e1a, e1b, t);
matrix3 Ra = point(1, "rot", a), Rb = point(1, "rot", b);
vector4 qa = quaternion(Ra), qb = quaternion(Rb);
if (dot(qa, qb) < 0) qb = -qb;
matrix3 R = qconvert(slerp(qa, qb, t));
vector along = e1 + (@P - e0) * R;
if (prim(0, "rok", pr)) {
    vector rc0 = prim(0, "rc0", pr), rc1 = prim(0, "rc1", pr);
    // ONE rotation for the whole zone, the piece's at the strand's root (the root-zone rule, 2026-11-23): an offset
    // of up to 13 cm from the root turned by each point's own rotation along the piece bent the root half by up to 58
    // deg (sh025, 13 back locks; v0.1 the same). An edited lock's root's place is the one on the piece as modelled
    // (VEX_PIECE_U rdfu_shift, 0 for a lock not edited): its roots stay the unedited lock's
    float dr = point(0, "dfu", primpoint(0, pr, 0)), sh = prim(0, "rdfu_shift", pr);
    float u2 = clamp((dr + sh - 2 * sg) / max(1 - 4 * sg, 1e-6), 0.0, 1.0) * (n - 1);
    int j0 = min(int(floor(u2)), n - 2);
    float t2 = u2 - j0;
    matrix3 Rc = point(1, "rot", primpoint(1, lid, j0)), Rd = point(1, "rot", primpoint(1, lid, j0 + 1));
    vector4 qc = quaternion(Rc), qd = quaternion(Rd);
    if (dot(qc, qd) < 0) qd = -qd;
    matrix3 Rr = qconvert(slerp(qc, qd, t2));
    vector at_root = rc1 + (@P - rc0) * Rr;
    int nv = primvertexcount(0, pr);
    float s = nv > 1 ? float(vertexprimindex(0, pointvertex(0, @ptnum))) / (nv - 1) : 0.0;
    along = lerp(at_root, along, smooth(0, %(rb)s, s));
}
@P = along;
""" % {"rb": config.ROOT_BLEND, "sb": config.PIECE_SIGMA_BINS}

VEX_SCALP_CHECK = """// a drawn lock follows the animated scalp (input 4, U2) only with the rest scalp's points; otherwise it stays at
// rest, the adapter says why on the panel's line (`animated_scalp`), and nothing warns here: a warning inside the
// locked HDA reaches no artist (t56), and a scene without the input is not wrong
// a point that is not finite (inf / NaN, a broken cache frame) is refused the same way: carried, it made NaN strands
// in every lock near it (t84: one inf point of hair_bang_11's piece, 5,302 NaN strands across 20 locks)
int bad = 0;
if (npoints(0) == npoints(1))
    for (int p = 0; p < npoints(0); p++) {
        vector x = point(0, "P", p);
        if (!isfinite(x.x) || !isfinite(x.y) || !isfinite(x.z)) bad++;
    }
i@bad_points = bad;
i@deform_ok = npoints(0) == npoints(1) && npoints(0) > 0 && bad == 0;
i@anim_points = npoints(0);
i@rest_points = npoints(1);
"""

# ---------------------------------------------------------------------------
# network
# ---------------------------------------------------------------------------


def outline_reads() -> tuple:
    """(attribute names, node parm names) the made mesh (VEX_DRAWN_CARDS) and its outline's colour
    (VEX_OUTLINE_COLOR) read: every quoted name in their code, each also with the "g" prefix the group section
    keys take (`pre + "fx_sec_u"`), and every `ch*("../parm")`. Read from the code itself, so a new attribute the
    made mesh reads is in made_outline_keep's key without a second list to keep in step."""
    import re
    code = VEX_DRAWN_CARDS + VEX_OUTLINE_COLOR
    names = set(re.findall(r'"([A-Za-z_]\w*)"', code))
    names |= {"g" + n for n in names}
    parms = set(re.findall(r'ch\w*\("\.\./(\w+)"\)', code))
    return tuple(sorted(names)), tuple(sorted(parms))


def outline_vex_tag() -> str:
    """A short hash of the made mesh's and the outline's code: a rebuilt HDA never takes an outline kept before."""
    import hashlib
    return hashlib.sha1((VEX_DRAWN_CARDS + VEX_OUTLINE_COLOR).encode()).hexdigest()[:12]


def ghost_vex_tag() -> str:
    """The same for the Ghost drawing (its own code, and a tag that never equals the outline's: one store a node)."""
    import hashlib
    return "ghost-" + hashlib.sha1((VEX_DRAWN_CARDS + VEX_GHOST_SURFACE).encode()).hexdigest()[:12]


def _wrangle(parent, name, code, cls, inputs=()):
    n = parent.createNode("attribwrangle", name)
    n.parm("class").set(cls)  # 0 detail, 1 primitive, 2 point
    n.parm("snippet").set(code)
    for i, src in enumerate(inputs):
        if src is not None:
            n.setInput(i, src)
    return n


DEFORM_PIECE_ATTRIB = "mx_deform_piece"     # deform_capture's one piece (no warning from Point Deform's attribpromote1)


def _node(parent, kind, name, inputs=(), **parms):
    n = parent.createNode(kind, name)
    for i, src in enumerate(inputs):
        if src is not None:
            n.setInput(i, src)
    for k, v in parms.items():
        n.parm(k).set(v)
    return n


def _hairclump(sub, name, inputs, level: int, cur_name: str = "fx_cur"):
    """One clump level (S2: hairclump::2.0 per level, Clump Within Clumps on the level above's id). Size and
    tightness come from fx_cur as text (the doubles the v0.2b parm gave hairclump: a float32 attribute is not the
    same number); stray, crossover and preserve length from its floats. Level 0 is v0.2b's clump."""
    c = _node(sub, "hairclump::2.0", name, inputs)
    _bake_hairclump(c)
    cur = "../" + cur_name
    c.parm("clumpsize").setExpression('atof(details("%s", "fx_s%d"))' % (cur, level))
    c.parm("tightness").setExpression('atof(details("%s", "fx_s%d"))' % (cur, 3 + level))
    # the strand's blend (fx_clump_blend: the lock's clump x its weight) is hairclump's blend: its tightness alone
    # does not switch clumping off (tightness 0 still left 27 % of Helen's mesh bare, blend 0 left 10 %)
    c.parm("blend").set(1.0)
    c.parm("blendoverride").set("curveattrib")
    c.parm("blendcurveattrib").set("clumpblend")
    # Stray share is Hair Clump's Stray Rate (the share of strands allowed to stray), Stray amount its Stray Amount
    # (how far they leave the clump); with a rate of 0 no strand strays, whatever the amount
    c.parm("strayrate").setExpression('detail("%s", "fx_stray_rate", 0)' % cur)
    c.parm("strayamount").setExpression('detail("%s", "fx_stray_amount", 0)' % cur)
    c.parm("crossoverrate").setExpression('detail("%s", "fx_crossover", 0)' % cur)
    c.parm("preservelength").setExpression('detail("%s", "fx_preserve", 0)' % cur)
    # the level's Profile: Hair Clump's Clump Profile ramp, its keys read from fx_pf<level> (VEX_FX_CUR)
    c.parm("clumpprofile").set(config.CLUMP_PROFILE_SLOTS)
    for i in range(config.CLUMP_PROFILE_SLOTS):
        for k, part in enumerate(("pos", "value", "interp")):
            c.parm("clumpprofile%d%s" % (i + 1, part)).setExpression(
                'detail("%s", "fx_pf%d", %d)' % (cur, level, 3 * i + k))
    if level:
        c.parm("clumpidinputattrib").set("clumpid" if level == 1 else "clumpid2")
        c.parm("clumpidoutputattrib").set("clumpid%d" % (level + 1))
    return c


def _fx_pass(sub, prefix: str, fb, cur, cut, skin, begin):
    """One pass of the effects stack (S1): every effect's nodes on the strands `fb`, a Switch by the pass's kind
    (`cur`'s fx_k) that cooks only that effect's nodes. Nodes are named as v0.3 named them with `prefix` "" (the
    loop over the passes under the top effect), else `prefix` + the name without "fx_" (the top pass, W3).
    Returns (the Switch, every node made)."""
    made = []

    def nm(name):
        if not prefix:
            return name
        return prefix + (name[3:] if name.startswith("fx_") else name)

    def w(name, code, cls, inputs):
        n = _wrangle(sub, nm(name), code, cls, inputs)
        made.append(n)
        return n

    def nd(kind, name, inputs, **parms):
        n = _node(sub, kind, nm(name), inputs, **parms)
        made.append(n)
        return n

    # 1 Section shape (S4): polar ranks and weight per strand, then each point to its place in the shape
    rank = w("fx_section_rank", VEX_FX_SECTION_RANK, DETAIL, [fb, cur, cut, begin])
    sec = w("fx_section", VEX_FX_SECTION, POINT, [rank, begin, cur])
    sec = w("fx_section_relax", VEX_FX_SECTION_RELAX, PRIM, [sec, begin, cur])   # t218: the root zone again
    sec_out = nd("attribdelete", "fx_section_clean", [sec], primdel="sec_rho sec_rho0 sec_th fx_sw fx_len")
    # 2 Clump: per strand blend, then hairclump per level (2 and 3 only when the effect has them)
    blend = w("fx_clump_blend", VEX_FX_CLUMP, PRIM, [fb, cur, cut])
    c1 = _hairclump(sub, nm("clump"), [blend, skin], 0, cur.name())
    c2 = _hairclump(sub, nm("fx_clump2"), [c1, skin], 1, cur.name())
    made += [c1, c2]
    l2 = nd("switch", "fx_clump_l2", [c1, c2])
    l2.parm("input").setExpression('if(detail("../%s", "fx_levels", 0) >= 2, 1, 0)' % cur.name())
    c3 = _hairclump(sub, nm("fx_clump3"), [l2, skin], 2, cur.name())
    made.append(c3)
    l3 = nd("switch", "fx_clump_l3", [l2, c3])
    l3.parm("input").setExpression('if(detail("../%s", "fx_levels", 0) >= 3, 1, 0)' % cur.name())
    ramped = w("fx_clump_ramp", VEX_FX_CLUMP_RAMP, PRIM, [l3, blend, cur])
    l3 = nd("switch", "fx_clump_ramped", [l3, ramped])      # no ramp: the levels' strands as they are
    l3.parm("input").setExpression('if(detail("../%s", "fx_p", 5) >= 0, 1, 0)' % cur.name())
    l3 = w("fx_clump_edge", VEX_CLUMP_EDGE, DETAIL, [l3, blend, begin])   # t202: the lock keeps its outline
    l3 = w("fx_clump_tip", VEX_CLUMP_TIP, PRIM, [l3, blend, begin])      # v0.4 W1: a measured lock's ends meet
    # 3 Lock tilt (B6': after hairclump, so the clump curves do not carry the turn): v0.2b's node
    tilt = w("strand_tilt", VEX_STRAND_TILT_APPLY, PRIM, [fb, begin])
    # 4 Length, 5 Frizz: v0.2b's length_frizz in two (P is float32 between them: the same bytes)
    length_f = w("fx_length", VEX_FX_LENGTH, PRIM, [fb, cur, cut])
    length_p = w("fx_length_points", VEX_FX_LENGTH_POINTS, POINT, [length_f])
    length = nd("attribdelete", "fx_length_done", [length_p], primdel="fx_lm fx_lscale")
    frizz = w("fx_frizz", VEX_FX_FRIZZ, PRIM, [fb, cur, cut])
    # 6 Curl: points (16 a turn) on the strands it reaches, then the helix
    rule = w("fx_curl_rule", VEX_FX_CURL_RULE, PRIM, [fb, cur, cut])
    res = nd("resample", "fx_curl_resample", [rule], group="fx_res", maintainprimorder=1, dolength=0,
             dosegs=1, segs=10, useattribs=1)
    # Resample puts the points of the strands it rebuilds after all the others: with only some strands of a lock
    # resampled, a strand's points were no longer one run in prim order, which every reader of the cached strands
    # assumes (grooming-check's hair_arrays, the acceptance): t113 read 16 of 61 Helen locks as flung 20 cm, roots
    # included, while every strand was right by its own vertices. Points back in vertex order, strand by strand
    res_sorted = nd("sort", "fx_curl_res_order", [res], ptsort="vtxord")
    res_any = nd("switch", "fx_curl_res_any", [rule, res_sorted])
    res_any.parm("input").setExpression('if(nprimsgroup("../%s", "fx_res") > 0, 1, 0)' % rule.name())
    res_clean = nd("attribdelete", "fx_curl_res_clean", [res_any], primdel="num_segments")
    res_groups = nd("groupdelete", "fx_curl_groups", [res_clean])
    res_groups.parm("group1").set("fx_res")
    curl = w("fx_curl", VEX_FX_CURL, PRIM, [res_groups, cur, cut])
    # 7 Kink, 8 Bend
    kink = w("fx_kink", VEX_FX_KINK, PRIM, [fb, cur, cut])
    bend = w("fx_bend", VEX_FX_BEND, PRIM, [fb, cur, cut, begin])
    sw = nd("switch", "fx_switch", [fb, sec_out, l3, tilt, length, frizz, curl, kink, bend])
    sw.parm("input").setExpression('detail("../%s", "fx_k", 0)' % cur.name())
    return sw, made


def _effects_stack(sub, tags, skin, begin, cut, feed_in):
    """The lock's effects stack (v0.3, S1's mechanism; W3 split it in two): a For-Each in feedback mode over the
    passes UNDER the top effect (fx_n - 1 of them, grooming_fx.cook_fx_stack), then the top effect's pass on its own
    (fx_top_*). Each pass runs only its effect's nodes (`_fx_pass`). A lock with no effect skips both (fx_any).
    Python cannot run inside the compiled per-lock loop, so the strands under the top effect (round 8's
    fx_prefix_tap) are the loop's output and the strands after the top effect are the top pass's: both leave the
    lock's loop packed (`_lock_loop`'s emissions) and `loop_store` keeps them.
    Returns (the stack's output, the strands under the top effect, after it, [(the loop's end, its nodes)])."""
    # round 8: the lock's strands under its top effect from the cache when only that effect changed (lock_keys'
    # fx_load; W3: also a lock of one effect, its strands before any effect): nothing upstream of the stack cooks
    load = _feed_take(sub, "fx_prefix_load", feed_in, begin, config.LOOP_FEED["under"])
    src = _node(sub, "switch", "fx_src", [tags, load])
    src.parm("input").setExpression('prim("../foreach_begin", 0, "fx_load", 0)')
    fb = _node(sub, "block_begin", "fx_begin", [src])
    fb.parm("method").set("feedback")
    fb.parm("blockpath").set("../fx_end")
    meta = _node(sub, "block_begin", "fx_meta", [src])
    meta.parm("method").set("metadata")
    meta.parm("blockpath").set("../fx_end")
    cur = _wrangle(sub, "fx_cur", VEX_FX_CUR, DETAIL, [meta, begin])
    sw, made = _fx_pass(sub, "", fb, cur, cut, skin, begin)
    end = _node(sub, "block_end", "fx_end", [sw])
    end.parm("blockpath").set("../fx_begin")
    end.parm("templatepath").set("../fx_begin")
    end.parm("method").set("feedback")
    end.parm("itermethod").set("count")
    # every pass under the top one; none when its strands came from the cache (fx_start = fx_n - 1)
    end.parm("iterations").setExpression('max(prim("../foreach_begin", 0, "fx_n", 0) - 1 - '
                                         'prim("../foreach_begin", 0, "fx_start", 0), 0)')
    # the top effect: one pass, no loop (fx_top_cur reads the pass from the stack's length, not an iteration)
    top_meta = _node(sub, "add", "fx_top_meta")
    top_cur = _wrangle(sub, "fx_top_cur", VEX_FX_CUR_TOP, DETAIL, [top_meta, begin])
    top_sw, _top_made = _fx_pass(sub, "fx_top_", end, top_cur, cut, skin, begin)
    out = _node(sub, "switch", "fx_any", [tags, top_sw])
    out.parm("input").setExpression('if(prim("../foreach_begin", 0, "fx_n", 0) > 0, 1, 0)')
    return out, end, top_sw, [(end, [cur] + made)]


# ---- W3: the per-lock loop compiled ("Multithread when compiled": 4 of 32 cores before) ----
# What a compiled block takes (SideFX's rules, met on Helen in t118): no Python SOP inside (the cache's loads and
# stores happen before the loop, `loop_feed`, and after it, `loop_store`); every input from outside through a
# Compile Begin and a Fetch Input block begin; geometry read by an expression only through a spare input
# (`prim(-1, ...)`, `_spare_refs`); no node that is not compilable on a path the compile pass walks (it walks every
# input of a Switch, so hairgen's and hairclump's unused branches are cut: `_bake_hairgen`). A compiled Switch
# cooks the input it takes only, as an uncompiled one does.

# hairgen::2.0's switches as they always evaluate in the loop (t118 `helen_expr.out`: its parms are the loop's,
# its input the lock's region cut without N, restN, rnml, a third input or textures); the branches not taken hold
# Python SOPs (check_source_points, create_attrib_lists) and read nodes by path, which a compiled block refuses
HAIRGEN_SWITCHES = {"switch2": 1, "use_furdirection_attrib_else_use_N": 0, "SWITCH_PER_POINT9": 0,
                    "SWITCH_USE_ANIM_SKIN_OR_ANIM_POINTS": 0, "create_rest": 1, "copy_rnml_to_N": 0,
                    "copy_restN_to_N": 0, "switch3": 1, "switch7": 0, "SWITCH_PER_POINT1": 0,
                    "switch_texture_sampling": 0, "extrude_and_blend": 0}
HAIRCLUMP_SWITCHES = {"switch5": 0}     # the uv check: clump_skin carries uv, so the skin goes straight in


def _bake_switches(node, switches: dict) -> None:
    """Unlock an HDA instance and fix the named inner switches to the input they always take, the others
    disconnected (the compile pass walks every input of a Switch)."""
    node.allowEditingOfContents()
    for name, idx in switches.items():
        s = node.node(name)
        p = s.parm("input")
        p.deleteAllKeyframes()
        # by connection, not inputs(): an input from the HDA's own input is an indirect input, not a node
        conns = {c.inputIndex(): (c.inputItem(), c.outputIndex()) for c in s.inputConnections()}
        src = conns.get(idx)
        for i in sorted(conns, reverse=True):
            s.setInput(i, None)
        if src is not None:
            s.setInput(0, src[0], src[1])
        p.set(0)


def _bake_hairgen(hg) -> None:
    _bake_switches(hg, HAIRGEN_SWITCHES)
    core = hg.node("hairgencore")
    core.parm("createrestrootattrib").deleteAllKeyframes()
    core.parm("createrestrootattrib").set(0)
    scatter = hg.node("scatter2")
    scatter.parm("usedensityattrib").deleteAllKeyframes()
    scatter.parm("usedensityattrib").set(1)        # the region carries `density` (region_density, mask_skin)


def _bake_hairclump(c) -> None:
    _bake_switches(c, HAIRCLUMP_SWITCHES)


def _spare_input(n, k: int, path: str) -> None:
    name = "spare_input%d" % k
    if n.parm(name) is None:
        n.addSpareParmTuple(hou.StringParmTemplate(name, "Spare Input %d" % k, 1,
                                                   string_type=hou.stringParmType.NodeReference,
                                                   tags={"opfilter": "!!SOP!!", "oprelative": "."}))
    n.parm(name).set(path)


_GEO_REF = None


def _spare_refs(n, resolve) -> None:
    """Every geometry read by path in `n`'s expressions and backtick strings (`prim("../foreach_begin", ...)`) made a
    read of a spare input (`prim(-1, ...)`): a compiled block takes no path. `resolve(name)` gives the node the
    read goes to (the same node, or the Fetch Input that brings it into the block)."""
    import re
    global _GEO_REF
    if _GEO_REF is None:
        _GEO_REF = re.compile(r'\b(prim|prims|point|points|vertex|detail|details|nprims|npoints|nprimsgroup'
                              r'|npointsgroup|haspointattrib|hasprimattrib|hasdetailattrib|hasvertexattrib)'
                              r'(\s*\(\s*)"\.\./([A-Za-z0-9_]+)"')
    targets = []

    def to_input(m):
        t = resolve(m.group(3))
        if t not in targets:
            targets.append(t)
        return "%s%s-%d" % (m.group(1), m.group(2), targets.index(t) + 1)

    for p in n.parms():
        if p.name().startswith("spare_input") or p.name() == "snippet":
            continue
        try:
            expr = p.expression()
        except hou.OperationFailed:
            expr = None
        if expr is not None:
            new = _GEO_REF.sub(to_input, expr)
            if new != expr:
                p.setExpression(new, p.expressionLanguage())
        elif p.parmTemplate().type() == hou.parmTemplateType.String:
            raw = p.unexpandedString()
            if "`" in raw:
                new = _GEO_REF.sub(to_input, raw)
                if new != raw:
                    p.set(new)
    for k, t in enumerate(targets):
        _spare_input(n, k, n.relativePathTo(t))


def _feed_take(sub, name, feed_in, begin, kind: int):
    """What `loop_feed` packed for this lock of this kind (its automatic roots, its strands under the top effect),
    unpacked as the cache held it."""
    take = _wrangle(sub, name + "_pick", 'int lid = prim(1, "lock_id", 0);\n'
                                         'if (i@lock_id != lid || i@feed != %d) removeprim(0, @primnum, 1);\n' % kind,
                    PRIM, [feed_in, begin])
    out = _node(sub, "unpack", name, [take])
    out.parm("transfer_attributes").set("")
    return out


def _emit(sub, name, src, kind: int, begin):
    """`src` packed, tagged with the lock and what it is (config.LOOP_EMIT), for `loop_store`."""
    pack = _node(sub, "pack", name + "_pack", [src])
    return _wrangle(sub, name, 'int lid = prim(1, "lock_id", 0);\ni@lock_id = lid;\ni@emit = %d;\n' % kind, PRIM,
                    [pack, begin])


def _gate(sub, name, none, src, cond: str):
    """`src` where `cond` (hscript) holds, else nothing; `src` cooks only then."""
    sw = _node(sub, "switch", name, [none, src])
    sw.parm("input").setExpression("if(%s, 1, 0)" % cond)
    return sw


def _compile_loop(sub, body, begin, end, inner, cb_name="loop_compile"):
    """The per-lock loop made a compiled block: `body` the nodes inside the For-Each (`begin` .. `end`), `inner`
    [(an inner loop's end, its nodes)]. Inputs from outside a block come in through a Fetch Input (block begin,
    method input), from outside the compiled block also through a Compile Begin; geometry read by path in an
    expression becomes a spare input. Returns the Compile End."""
    ce = _node(sub, "compile_end", cb_name + "_end", [end])
    path_ce = "../" + ce.name()
    begins = {}

    def compile_begin(src):
        if src not in begins:
            cb = _node(sub, "compile_begin", "%s_in_%s" % (cb_name, src.name()), [src])
            cb.parm("blockpath").set(path_ce)
            begins[src] = cb
        return begins[src]

    def fetcher(prefix, block_end, members, entry):
        made = {}

        def fetch(src):
            if src in members or src in entry:
                return src
            if src not in made:
                f = _node(sub, "block_begin", "%s_in_%s" % (prefix, src.name()), [src])
                f.parm("method").set("input")
                f.parm("blockpath").set("../" + block_end.name())
                made[src] = f
            return made[src]
        return fetch, made

    # the inner loops first: their fetches are nodes of the per-lock block
    outer = set(body)
    for iend, nodes in inner:
        members = set(nodes)
        ibegins = {n for n in sub.children() if n.type().name() == "block_begin"
                   and n.parm("blockpath").eval() == "../" + iend.name()}
        fetch, made = fetcher(iend.name().replace("_end", ""), iend, members, ibegins)
        for n in nodes:
            for i, src in enumerate(n.inputs()):
                if src is not None:
                    n.setInput(i, fetch(src))
        for n in nodes:
            _spare_refs(n, lambda nm, fetch=fetch: fetch(sub.node(nm)))
        outer |= set(made.values())
    entry = {n for n in sub.children() if n.type().name() == "block_begin"
             and n.parm("blockpath").eval() == "../" + end.name()}
    fetch, made = fetcher("loop", end, outer, entry)
    for n in list(outer):
        if n.type().name() == "block_begin" and n.parm("method").evalAsString() == "input":
            continue
        for i, src in enumerate(n.inputs()):
            if src is not None and src not in outer and src not in entry:
                n.setInput(i, fetch(src))
    for n in outer | {end}:
        _spare_refs(n, lambda nm: fetch(sub.node(nm)))
    for f in list(made.values()) + sorted(entry, key=lambda x: x.name()):
        src = f.inputs()[0] if f.inputs() else None
        if src is not None and src not in outer:
            f.setInput(0, compile_begin(src))
    end.parm("multithread").set(1)
    return ce


DETAIL, PRIM, POINT, VERTEX = 0, 1, 2, 3
# the node's inputs (v0.2b added the fourth, U2: a contract change decided by the user 2026-11-20)
INPUT_LABELS = ("Scalp (UV)", "Hair mesh (rest)", "Animated hair mesh", "Animated scalp", "Sim guides")
# input 1 is optional (t151): 0 = the rest hair mesh as wired, 1 = nothing wired, an empty geometry
HAIR_PICK_EXPR = 'if(strcmp(opinputpath("..", 1), ""), 0, 1)'


def build_network(sub) -> None:
    """Create every node of the HDA inside `sub` (a SOP subnet with 3 indirect inputs)."""
    ins = sub.indirectInputs()
    # The scalp and the rest hair mesh are read at one fixed frame: a USD Import upstream is time
    # dependent even for a static file, which made the whole groom recook on every frame (2 s/frame on
    # Helen) when only the deform by input 2 should.
    rest_scalp = _node(sub, "timeshift", "rest_frame_scalp", [ins[0]])
    rest_hair = _node(sub, "timeshift", "rest_frame_hair", [ins[1]])
    for ts in (rest_scalp, rest_hair):
        ts.parm("frame").setExpression('ch("../rest_frame")')
    in_scalp = _node(sub, "null", "IN_SCALP", [rest_scalp])
    # the hair mesh is optional (v0.3.x, t151): with input 1 empty the Time Shift is never cooked (it errors with
    # no source) and an empty geometry goes on, so a groom of drawn locks needs only the scalp
    no_hair = _node(sub, "add", "no_hair_mesh")
    hair_pick = _node(sub, "switch", "hair_mesh_wired", [rest_hair, no_hair])
    hair_pick.parm("input").setExpression(HAIR_PICK_EXPR)
    in_hair = _node(sub, "null", "IN_HAIR", [hair_pick])
    in_anim = _node(sub, "null", "IN_ANIM", [ins[2]])
    # v0.2b (U2): the animated scalp, which drawn locks follow in a shot (they have no mesh to follow)
    in_anim_scalp = _node(sub, "null", "IN_ANIM_SCALP", [ins[3]])
    # v0.4 W6: the FX artist's simmed guides of the locks marked Houdini sim (read by RIG_SIM only while wired)
    _node(sub, "null", "IN_SIM", [ins[4] if len(ins) > 4 else None])   # a subnet has 4: build() wires it
    sections = []

    def section(title):
        seen = {n for _, ns in sections for n in ns}
        sections.append((title, [n for n in sub.children() if n not in seen]))

    section("Inputs (rest frame)")

    # ---- pieces, spine and measure ----
    pieces = _node(sub, "connectivity", "pieces", [in_hair], connecttype=0, attribname="piece")
    sdist = _wrangle(sub, "scalp_dist", VEX_SCALP_DIST, POINT, [pieces, in_scalp])
    # the two ends of each ribbon along its surface; the one nearer the scalp is the root
    s0 = _wrangle(sub, "root_seed0", VEX_SEED_NEAREST, DETAIL, [sdist])
    d0 = _node(sub, "distancealonggeometry", "dist_from_seed0", [s0], startpts="s0", outattrib="d0")
    end_a = _wrangle(sub, "end_a", VEX_END_A, DETAIL, [d0])
    da = _node(sub, "distancealonggeometry", "dist_from_end_a", [end_a], startpts="end_a", outattrib="dA")
    root_end = _wrangle(sub, "root_end", VEX_ROOT_END, DETAIL, [da])
    dr = _node(sub, "distancealonggeometry", "dist_from_root_end", [root_end], startpts="root_end",
               outattrib="dR")
    for n in (d0, da, dr):
        n.parm("distmetric").set(0)  # along edges: fast, close to the surface distance on a quad mesh
    seeds = _wrangle(sub, "root_seeds", VEX_ROOT_SEEDS, DETAIL, [dr])
    dist = _node(sub, "distancealonggeometry", "dist_from_root", [seeds],
                 startpts="root", outattrib="dist")
    dist.parm("distmetric").set(0)  # along edges: fast, and on a quad mesh close to the surface distance
    empty = _node(sub, "add", "empty")
    attrs = _wrangle(sub, "spine_attribs", VEX_SPINE_ATTRIBS, DETAIL, [empty])
    samples = _wrangle(sub, "measure_samples", VEX_MEASURE_SAMPLES, DETAIL, [dist])
    build = _wrangle(sub, "spine_build", VEX_SPINE_BUILD, DETAIL, [attrs, samples])
    resample = _node(sub, "resample", "spine_resample", [build], dolength=0, dosegs=1,
                     docurveuattr=1, dotangentattr=1)
    resample.parm("segs").setExpression('ch("../spine_points")')
    # band centroids and frames jump from band to band (Helen: median corner 34 deg every 2.8 cm), and
    # every strand inherits them as zigzags: blurred along the spine, root and tip held
    smooth = _wrangle(sub, "spine_smooth", VEX_SPINE_SMOOTH, PRIM, [resample])
    gap = _wrangle(sub, "root_gap", VEX_ROOT_GAP, PRIM, [smooth, dist, in_scalp])
    mesh_w = _wrangle(sub, "mesh_width", VEX_MESH_W, PRIM, [gap, samples])
    raw = _node(sub, "null", "SPINES_RAW", [mesh_w])
    # the hair mesh as a lookup cloud: strands follow its real surface, curved caps included
    sparams = _wrangle(sub, "surface_params", VEX_SURFACE_PARAMS, POINT, [pieces, raw])
    sextent = _wrangle(sub, "surface_extent", VEX_SURFACE_EXTENT, DETAIL, [sparams])
    scloud = _wrangle(sub, "surface_cloud", VEX_SURFACE_CLOUD, POINT, [sextent])
    surface = _node(sub, "null", "SURFACE_CLOUD", [scloud])
    # ... and the same cloud as one packed fragment a piece, for the per-lock loop (piece_pick, piece_cloud)
    sname = _wrangle(sub, "surface_piece_name", 's@piece_name = itoa(point(0, "piece", primpoint(0, @primnum, 0)));',
                     PRIM, [scloud])
    spack = _node(sub, "pack", "surface_pack", [sname], packbyname=1, nameattribute="piece_name",
                  transfer_attributes="piece_name")
    surface_pieces = _node(sub, "null", "SURFACE_PIECES", [spack])
    # the mesh itself with `pu`, `piece` on its prims: where a strand rooted under its lock joins it
    mesh_pu = _node(sub, "attribpromote", "mesh_pu", [sextent], inname="piece", inclass=2, outclass=1,
                    method=1, deletein=0)
    mesh_su = _wrangle(sub, "mesh_su", VEX_MESH_SU, PRIM, [mesh_pu, raw])
    section("Pieces, root ends, spines")

    # ---- lock ids, names, groups and resolved settings from the JSON ----
    assign = _node(sub, "python", "assign_locks", [raw])
    assign.parm("python").set("from apps.houdini import grooming_adapter\n"
                              "grooming_adapter.cook_assign(hou.pwd())\n")
    flip = _wrangle(sub, "spine_flip", VEX_SPINE_FLIP, PRIM, [assign])
    spines_locks = _node(sub, "null", "SPINES_LOCKS", [flip])
    settings = _wrangle(sub, "apply_settings", VEX_APPLY_SETTINGS, POINT, [spines_locks])
    to_skin = _wrangle(sub, "root_skin", VEX_ROOT_SKIN, PRIM, [settings])
    # v0.2b: the measured spine (what a lock's handles are relative to), the artist's edit of it (the handles
    # cook_assign wrote as edit_cp), then the locks drawn on the skin, each with its own resolved settings
    measured = _node(sub, "null", "SPINES_MEASURED", [to_skin])
    edit = _wrangle(sub, "spine_edit", VEX_SPINE_EDIT, PRIM, [measured, in_scalp])
    drawn = _node(sub, "python", "drawn_locks", [edit, in_scalp])
    drawn.parm("python").set("from apps.houdini import grooming_adapter\n"
                             "grooming_adapter.cook_drawn_locks(hou.pwd())\n")
    # B7': width / thickness per handle as point factors (only on the spines of the locks that have one)
    edit_sections = _wrangle(sub, "edit_section", VEX_EDIT_SECTION, PRIM, [drawn])
    tip_prof = _wrangle(sub, "tip_profile", VEX_TIP_PROFILE, PRIM, [edit_sections])   # t225: a measured lock's open tip
    root_oval = _wrangle(sub, "root_oval", VEX_ROOT_OVAL, PRIM, [tip_prof])   # note 49: the root area
    spines = _node(sub, "null", "SPINES", [root_oval])
    # the lock's mesh on its edited spine (VEX_MESH_CARRY): one geometry every reader of a lock's mesh reads. With
    # no lock edited it is the mesh itself (the switch), so a groom without edits cooks as before v0.2b
    carry = _wrangle(sub, "mesh_carry", VEX_MESH_CARRY, POINT, [mesh_pu, measured, spines])
    any_edit = 'if(detail("../SPINES", "edited_count", 0) > 0, 1, 0)'
    carry_pick = _node(sub, "switch", "mesh_carry_any", [mesh_pu, carry])
    carry_pick.parm("input").setExpression(any_edit)
    mesh_carried = _node(sub, "null", "MESH_CARRIED", [carry_pick])
    # B7' items 11 / 14: the MADE MESH, every lock built from its spine and section as its hair is grown (a drawn
    # lock's proxy card among them; nothing of the hair reads it), and output 2 "Mesh" = it, for modelling. The
    # modelled mesh (MESH_CARRIED) stays the input of the fit, the regions and the capture
    no_cards = _node(sub, "add", "no_cards")
    # t169 round 4: built a lock at a time and each lock's kept by what it reads (cook_made_mesh), so an edit builds
    # the locks it changed; the VEX stays on a wrangle that nothing cooks (made_mesh_vex), run as a verb from there
    _wrangle(sub, "made_mesh_vex", VEX_DRAWN_CARDS, DETAIL, [no_cards, spines])
    cards = _node(sub, "python", "made_mesh", [no_cards, spines])
    cards.parm("python").set("from apps.houdini import grooming_adapter\n"
                             "grooming_adapter.cook_made_mesh(hou.pwd(), %r)\n" % (outline_reads()[0],))
    made = _node(sub, "null", "MADE_MESH", [cards])
    # the display draws it without uv (the modelled pieces lose theirs too: mesh_no_uv), so its merges match
    made_view = _node(sub, "attribdelete", "made_mesh_view", [made], vtxdel="uv")
    drawn_cards = _node(sub, "blast", "drawn_cards", [made_view], group="@card_drawn==0", grouptype=4)
    mesh_out = _node(sub, "null", "mesh_out_merge", [made])
    mesh_clean = _node(sub, "attribdelete", "mesh_out_clean", [mesh_out], primdel="card_lock card_drawn")
    # normals for modelling and the publish (t106 nit 6): vertex N, Houdini's cusp angle (the tube smooth, caps and
    # the box's corners sharp)
    mesh_normals = _node(sub, "normal", "mesh_out_normals", [mesh_clean])
    mesh_null = _node(sub, "null", "MESH_OUT", [mesh_normals])
    # Publish writes it beside the groom (the user, 2026-12-03): one Mesh prim per piece / card, /groom_mesh/<name>
    mesh_pub = _node(sub, "usdexport", "PUBLISH_MESH_USD", [mesh_null])
    mesh_pub.parm("lopoutput").setExpression('chs("../publish_mesh_path")', language=hou.exprLanguage.Hscript)
    mesh_pub.parm("pathprefix").set("/groom_mesh")
    mesh_pub.parm("enable_pathattr").set(1)
    mesh_pub.parm("pathattr").set("name")
    mesh_pub.parm("authortimesamples").set("never")
    mesh_pub.parm("trange").set(0)
    _usdexport_save_path(mesh_pub)
    out2 = _node(sub, "output", "output2", [mesh_null])
    out2.parm("outputidx").set(2)
    # hidden locks (the panel's eye) are not cooked for display; the Groom output (and publish) cooks every lock
    guides_cut = _node(sub, "blast", "guides_keep", [spines], group="@lock_id<0", grouptype=4)
    shown = _wrangle(sub, "lock_shown", VEX_LOCK_SHOWN, PRIM, [guides_cut])
    roots = _wrangle(sub, "guide_roots", VEX_GUIDE_ROOT, POINT, [shown, in_scalp])
    guides = _wrangle(sub, "guide_length", 'f@lock_len = primintrinsic(0, "measuredperimeter", @primnum);\n',
                      PRIM, [roots])
    section("Locks and settings (groom_data)")

    # ---- frozen regions, on a finer scalp (bilinear: same shape and UVs) so footprints are not one prim ----
    fine = _node(sub, "subdivide", "scalp_subdivide", [in_scalp])
    fine.parm("algorithm").set("osdbilinear")
    fine.parm("iterations").setExpression('ch("../region_subdiv")')
    # W2C note 36: Catmull-Clark, its points put back on the scalp (closest point; N and uv from there), so roots
    # grown on it stay on the skin; Bilinear stays the switch's first input (scenes saved before: byte for byte)
    fine_cc = _node(sub, "subdivide", "scalp_subdivide_cc", [in_scalp])
    fine_cc.parm("algorithm").set("osdcc")
    fine_cc.parm("iterations").setExpression('ch("../region_subdiv")')
    fine_proj = _wrangle(sub, "scalp_cc_project", VEX_SCALP_PROJECT, POINT, [fine_cc, in_scalp])
    fine_uv = _wrangle(sub, "scalp_cc_uv", VEX_SCALP_PROJECT_UV, VERTEX, [fine_proj, in_scalp])
    fine_pick = _node(sub, "switch", "scalp_smoothing", [fine, fine_uv])
    fine_pick.parm("input").setExpression('ch("../region_subdiv_method")')
    scalp_fine = _node(sub, "null", "SCALP_FINE", [fine_pick])
    frozen = _node(sub, "python", "frozen_regions", [scalp_fine])
    frozen.parm("python").set("from apps.houdini import grooming_adapter\n"
                              "grooming_adapter.cook_frozen_regions(hou.pwd())\n")
    # read only by Update regions (grooming_adapter.split_regions), never by the display
    _wrangle(sub, "region_mesh", VEX_REGION_MESH, PRIM, [scalp_fine, mesh_carried, spines])
    rpts = _wrangle(sub, "region_points", VEX_REGION_POINTS, POINT, [scalp_fine, frozen, spines])
    rprims = _wrangle(sub, "region_prims", VEX_REGION_PRIMS, PRIM, [rpts, spines, frozen])
    # density layers (v0.2a): the layers of the hidden `mask_layers` parm composed per scope set into point
    # attributes mask_keep_<k> / mask_add_<k>, and per lock its set, a digest of both on its own skin (the
    # lock's cache key takes it) and the strands the layers add. No layer on: nothing is added, the groom is v0.1's
    mask_read = _node(sub, "python", "mask_read", [rprims])
    mask_read.parm("python").set("from apps.houdini import grooming_adapter\n"
                                 "grooming_adapter.cook_mask_read(hou.pwd())\n")
    # v0.3: each effect's painted layer per point (fx_w_<id>) and its digest per lock (grooming_fx.cook_fx_read);
    # nothing is written while no effect has a mask
    fx_read = _node(sub, "python", "fx_read", [mask_read])
    fx_read.parm("python").set("from apps.houdini import grooming_fx\n"
                               "grooming_fx.cook_fx_read(hou.pwd())\n")
    regions = _node(sub, "null", "SCALP_REGIONS", [fx_read])
    preview = _wrangle(sub, "PREVIEW", VEX_PREVIEW, DETAIL, [regions])
    section("Frozen regions")

    # ---- hair cache: only locks that grow and are not cached go through the loop ----
    # Every lock's hair is cooked once per state of its inputs and kept (grooming_adapter.LockCache):
    # an edit of one lock recooks that lock, hiding cooks nothing, showing a cached lock merges it back.
    # Clump, length and frizz run per lock inside the loop, so no whole-groom node is left to recook.
    skeys = _wrangle(sub, "surface_keys", VEX_SURFACE_KEYS, DETAIL, [surface])
    # whorl membership from the frozen split (a prim attribute, so it is in each lock's cache key)
    wtag = _wrangle(sub, "whorl_tag", VEX_WHORL_TAG, PRIM, [guides, frozen])
    _wrangle(sub, "oval_count", VEX_OVAL_COUNT, PRIM, [wtag, wtag, regions, frozen])   # read by lock_infos only
    # v0.3: each lock's resolved effects stack on its spine (arrays the loop reads) and its key part (fx_key)
    fx_stack = _node(sub, "python", "fx_stack", [wtag, regions])
    fx_stack.parm("python").set("from apps.houdini import grooming_fx\n"
                                "grooming_fx.cook_fx_stack(hou.pwd())\n")
    sub.node("made_mesh").setInput(2, fx_stack)
    keys = _node(sub, "python", "lock_keys", [fx_stack, preview, skeys, regions])
    keys.parm("python").set("from apps.houdini import grooming_adapter\n"
                            "grooming_adapter.cook_lock_keys(hou.pwd())\n")
    to_cook = _node(sub, "blast", "to_cook", [keys], group="@grows==0 @cached==1", grouptype=4)
    section("Hair cache keys")

    # ---- hairgen per lock ----
    # W3: the loop is a compiled block (`_compile_loop`), its locks cooked side by side. What it loads from the cache
    # comes in packed (loop_feed); what it keeps leaves it packed (the emissions below) and loop_store keeps it
    feed = _node(sub, "python", "loop_feed", [to_cook])
    feed.parm("python").set("from apps.houdini import grooming_adapter\n"
                            "grooming_adapter.cook_loop_feed(hou.pwd())\n")
    body_from = set(sub.children())
    begin = _node(sub, "block_begin", "foreach_begin", [to_cook], method=1, blockpath="../foreach_end")
    cut = _wrangle(sub, "region_cut", VEX_REGION_CUT, PRIM, [regions, begin])
    # v0.4: the whole skin with its owners (2) and the frozen split's Exclusive locks (3) for a Spread 0 lock's oval
    frame0 = _wrangle(sub, "region_frame", VEX_REGION_FRAME, DETAIL, [cut, begin, regions, frozen])
    # the root steps read the mesh as modelled (mesh_pu), not MESH_CARRIED: an edit with the root handle in place
    # moves no root (the plan, After 037b's recheck)
    join = _wrangle(sub, "region_join", VEX_REGION_JOIN, PRIM, [frame0, begin, mesh_pu])
    frame = _wrangle(sub, "region_start", VEX_REGION_START, DETAIL, [join, begin, mesh_su])
    rdens = _wrangle(sub, "region_density", VEX_REGION_DENSITY, POINT, [frame])
    # hairgen scatters the roots and grows straight unguided strands; fit_to_lock gives them the
    # lock's shape (the spine as a hairgen guide would need skinprim/skinuv on the region).
    hairgen = _node(sub, "hairgen::2.0", "hairgen", [rdens], useguides=0, growunguided=1,
                    useinitdirattrib=0, unguidedlength=0.01)
    # segments by the lock's length (24 on a 90 cm lock made 4 cm straight runs across its curves)
    # a lock a slider is dragging: DRAG_SEGMENTS (its real strand count, coarser, while the drag lasts)
    hairgen.parm("unguidedsegments").setExpression(
        'if(prim("../foreach_begin", 0, "drag_seg", 0), %d, '
        'max(32, ceil(prim("../foreach_begin", 0, "lock_len", 0) * ch("../unit_cm") '
        '/ max(ch("../strand_segment_cm"), 0.1))))' % config.DRAG_SEGMENTS)
    hairgen.parm("densityoverride").set(1)  # skin attribute "density" (strands/cm2) x the parm
    hairgen.parm("density").setExpression(
        'pow(ch("../unit_cm"), 2) * prim("../foreach_begin", 0, "strand_factor", 0)')
    hairgen.parm("scatterseed").setExpression('prim("../foreach_begin", 0, "lock_id", 0)')
    # the strand count itself (density still spreads them): from density alone hairgen gave locks of a few
    # scalp prims ~15 % fewer strands than density x area (Helen hair_bang_18: 40 of 47)
    hairgen.parm("forcecount").set(1)
    hairgen.parm("count").setExpression(
        'max(1, rint(detail("../region_frame", "lock_strands", 0) * prim("../foreach_begin", 0, "strand_factor", 0)) '
        '+ detail("../region_frame", "whorl_n", 0) + detail("../region_start", "start_x", 0))')
    hairgen.parm("thickness").setExpression('ch("../strand_width")')
    _bake_hairgen(hairgen)
    # note 49: root_pick lays the start roots on the whole skin round the lock's root (SCALP_FINE: its shape only, so the
    # lock's cache key needs nothing more), the lock's region first so its prim numbers (far_w by skinprim) stay; the
    # skin's detail attributes go (a merge would put them over region_frame's fp_* and start_x). By VEX, not Attribute
    # Delete "*": inside the compiled loop that warned "no match for *" on every cook when the skin had none (the user's
    # second look, 2026-12-06)
    pick_bare = _wrangle(sub, "pick_skin_bare", VEX_DETAIL_BARE, DETAIL, [scalp_fine])
    pick_skin = _node(sub, "merge", "pick_skin", [frame, pick_bare])
    pick = _wrangle(sub, "root_pick", VEX_ROOT_PICK, DETAIL, [hairgen, pick_skin, begin, mesh_pu])
    # density layers (v0.2a), only for a lock a layer covers (the switches read its mask_set; the others go
    # through the v0.1 nodes alone). The automatic roots are grown as without layers and each is kept by
    # the chance mask_keep where it ends up (mask_thin); a second scatter lays the layers' own roots on the
    # region at their density (mask_skin's `density`), as many as mask_read counted (mask_add_n)
    # points not shared between prims: a prim's corners then carry its own density (mask_add is a vertex
    # attribute: a layer's D is divided per prim among the locks it is shared by), so the layers' density is
    # exact per prim where stacked locks share the skin (averaged at shared points it ran 5-10 % off)
    mask_split = _node(sub, "facet", "mask_split", [rdens], unique=1)
    mask_skin = _wrangle(sub, "mask_skin", VEX_MASK_SKIN, POINT, [mask_split, begin])
    # the automatic roots (hairgen's scatter and root_pick: 8-16 % of a lock's cook) do not read the layers:
    # kept in the cache by the lock's key without its layers (lock_keys: auto_key), so a stroke lays out no
    # root again that it did not paint. Stored on every cook of a lock, so the first stroke finds them too
    # The thinning order is lazy with "Fit lookup per lock" off too (the user, 2026-11-15): made eagerly it
    # cost 2.48 s of the cold cook (display 1.16 x v0.1's, t67); lazily, with the toggle off, a lock's first
    # stroke may go over the stroke limit by 0.05-0.09 s, once per lock (a known, stated cost)
    # (W3: kept by loop_store from the loop's emission "auto", loaded from loop_feed)
    auto_load = _feed_take(sub, "auto_load", feed, begin, config.LOOP_FEED["auto"])
    auto = _node(sub, "switch", "auto_roots", [pick, auto_load])
    auto.parm("input").setExpression('if(prim("../foreach_begin", 0, "auto_cached", 0) >= 1, 1, 0)')
    # the order the automatic roots go in when a layer thins them (thin_u) is made only for a lock a layer
    # covers, the first time, and kept with its automatic roots (the same cache entry, now with thin_u:
    # auto_cached 2). Made for every lock on every cook it was 4.5 s of Helen's cold cook (a single-threaded
    # detail wrangle, 38 us a root), with or without layers: the display's cold cook was 1.13 x v0.1's
    thin_order = _wrangle(sub, "thin_order", VEX_THIN_ORDER, DETAIL, [auto])
    auto_thin = _node(sub, "switch", "auto_thin", [thin_order, auto])
    auto_thin.parm("input").setExpression('if(prim("../foreach_begin", 0, "auto_cached", 0) >= 2, 1, 0)')
    hairgen_b = _node(sub, "hairgen::2.0", "hairgen_layers", [mask_skin], useguides=0, growunguided=1,
                      useinitdirattrib=0, unguidedlength=0.01)
    hairgen_b.parm("unguidedsegments").setExpression(hairgen.parm("unguidedsegments").expression())
    hairgen_b.parm("densityoverride").set(1)
    hairgen_b.parm("density").setExpression(hairgen.parm("density").expression())
    hairgen_b.parm("scatterseed").setExpression('prim("../foreach_begin", 0, "lock_id", 0) + 7919')
    hairgen_b.parm("forcecount").set(1)
    layer_count = ('rint(prim("../foreach_begin", 0, "mask_add_n", 0) '
                   '* prim("../foreach_begin", 0, "strand_factor", 0))')
    hairgen_b.parm("count").setExpression('max(1, %s)' % layer_count)
    hairgen_b.parm("thickness").setExpression('ch("../strand_width")')
    _bake_hairgen(hairgen_b)
    mask_tag = _wrangle(sub, "mask_tag", VEX_MASK_TAG, PRIM, [hairgen_b])
    no_layer_roots = _node(sub, "add", "no_layer_roots")
    layer_roots = _node(sub, "switch", "layer_roots", [no_layer_roots, mask_tag])
    layer_roots.parm("input").setExpression('if(%s >= 1, 1, 0)' % layer_count)
    roots_ab = _node(sub, "merge", "roots_with_layers", [auto_thin, layer_roots])     # the automatic roots first
    roots_in = _node(sub, "switch", "roots_in", [auto, roots_ab])
    roots_in.parm("input").setExpression('if(prim("../foreach_begin", 0, "mask_set", 0) >= 0, 1, 0)')
    place = _wrangle(sub, "root_place", VEX_ROOT_PLACE, PRIM, [roots_in, frame, begin, mesh_pu])
    mask_thin = _wrangle(sub, "mask_thin", VEX_MASK_THIN, PRIM, [place, mask_skin, begin, frame])
    apart_cloud = _wrangle(sub, "apart_cloud", VEX_APART_CLOUD, DETAIL, [mask_thin, frame, begin])
    mask_apart = _wrangle(sub, "mask_apart", VEX_MASK_APART, PRIM, [mask_thin, mask_skin, apart_cloud])
    roots_out = _node(sub, "switch", "roots_out", [place, mask_apart])
    roots_out.parm("input").setExpression('if(prim("../foreach_begin", 0, "mask_set", 0) >= 0, 1, 0)')
    take_keep = _wrangle(sub, "take_keep", VEX_TAKE_KEEP, PRIM, [roots_out, begin])
    spread = _wrangle(sub, "root_spread", VEX_ROOT_SPREAD, DETAIL, [take_keep, begin])
    # the lock's own piece of the lookup cloud (SURFACE_PIECES: one packed fragment a piece; taking one out
    # costs its own faces): looked up in the whole cloud, fit_to_lock paid ~75 ms a lock whatever its size
    # (the lookup structure over every lock's mesh, built again in each pass of the loop), a third of a
    # small lock's cook. The same faces at the same places, and the other pieces lie a PIECE_GAP away, past
    # the lookup's reach
    piece_pick = _node(sub, "blast", "piece_pick", [surface_pieces], grouptype=4, negate=1)
    piece_pick.parm("group").set('@piece_name=`prim("../foreach_begin", 0, "piece", 0)`')
    piece_cloud = _node(sub, "unpack", "piece_cloud", [piece_pick])
    piece_cloud.parm("transfer_attributes").set("*")
    # a lock drawn on the skin has no mesh piece (piece -1): no lookup cloud, fit_to_lock's ellipse (an Unpack of
    # nothing warned "Input has no packed primitives")
    no_piece = _node(sub, "add", "no_piece")
    piece_or_none = _node(sub, "switch", "piece_or_none", [no_piece, piece_cloud])
    piece_or_none.parm("input").setExpression('if(prim("../foreach_begin", 0, "piece", 0) >= 0, 1, 0)')
    # the node's "Fit lookup per lock" (lookup_per_piece, on): off, the whole cloud as v0.1 looked it up.
    # The two find the same spot on the mesh within the lookup's own noise (a nearest-face search in a
    # flattened space with folds): Helen, no layer, 45-57 % of the strand points move, half of them under
    # 0.01 mm, at most 4.7 mm on a fresh groom and 9.6 mm on Helen as v0.1 saved it (t66); every root and
    # strand count is the same
    fit_cloud = _node(sub, "switch", "fit_cloud", [surface, piece_or_none])
    fit_cloud.parm("input").setExpression('ch("../lookup_per_piece")')
    fit_root = _wrangle(sub, "fit_root", VEX_FIT_ROOT, PRIM, [spread, begin, frame, fit_cloud])
    fit = _wrangle(sub, "fit_to_lock", VEX_FIT, POINT, [fit_root, begin, frame, fit_cloud])
    sm_strand = _wrangle(sub, "strand_smooth", VEX_STRAND_SMOOTH, PRIM, [fit, begin])
    sm_apply = _wrangle(sub, "strand_smooth_apply", VEX_STRAND_SMOOTH_APPLY, POINT, [sm_strand])
    sm_tip = _wrangle(sub, "strand_tip", VEX_STRAND_TIP, PRIM, [sm_apply, begin])   # t225
    sm_clean = _node(sub, "attribdelete", "strand_smooth_clean", [sm_tip], primdel="smooth_p")
    tags = _wrangle(sub, "strand_tags", VEX_STRAND_TAGS, PRIM, [sm_clean, begin])
    # clump on the lock's own region: hairgen's skinprim / skinprimuv index this region cut, so they
    # are valid on it as they are (one hairclump over the whole scalp needed them looked up again)
    clump_skin = _wrangle(sub, "clump_skin", "v@rest = @P;  // hairclump wants a rest skin\n", POINT,
                          [rdens])
    # v0.3: the effects stack (S1's feedback loop over the lock's resolved stack; _effects_stack) in place of v0.2b's
    # clump -> strand_tilt -> length_frizz, which a migrated scene's effects run with the same numbers
    stack_out, tap_under, tap_top, inner = _effects_stack(sub, tags, clump_skin, begin, cut, feed)
    # Thickness and its ramp: last in the loop, so no effect reads or changes them; a lock without its own cooks nothing
    strand_w = _wrangle(sub, "strand_width", VEX_STRAND_WIDTH, POINT, [stack_out, begin])
    strand_on = _node(sub, "switch", "strand_width_on", [stack_out, strand_w])
    strand_on.parm("input").setExpression('if(prim("../foreach_begin", 0, "strand_thickness", 0) >= 0 || '
                                          'prim("../foreach_begin", 0, "strand_ramp_n", 0) > 0, 1, 0)')
    hair_out = _wrangle(sub, "hair_attribs", VEX_HAIR_OUT, PRIM, [strand_on])
    # what hairgen, fit_to_lock and hairclump needed only inside the loop: dropped before the cache, so the
    # cache (and the display, deform, publish after it) keep P, width, lock_id, name, group, clump_id, id.
    # tightness alone was 4 M floats on Helen; skinprim / skinprimuv index the per-lock region cut here, not
    # the scalp, so they would mislead anyone reading them later. v0.3 (the lead, for grooming-check B4): the cache
    # keeps prim fit_blend (the root fan's share: the Section check skips it) and the clump levels' ids clumpid2 /
    # clumpid3; GROOM_REST (groom_attribs) and the capture loads strip them, so output 1 is the contract only
    lock_clean = _node(sub, "attribdelete", "lock_clean", [hair_out],
                       primdel=" ".join(a for a in config.LOOP_ONLY_ATTRIBS if a not in CACHE_KEEP_ATTRIBS),
                       ptdel="tightness skinprim skinprimuv")
    nothing = _node(sub, "add", "no_strands")
    # a lock under layers that left it no root at all (its skin painted "= 0"): no strands. Asked only for
    # a lock a layer covers, and only when it has a region (a switch cooks the input it takes alone)
    has_hair = _node(sub, "switch", "has_hair", [nothing, lock_clean])
    has_hair.parm("input").setExpression('if(nprims("../roots_out") > 0, 1, 0)')
    masked = _node(sub, "switch", "masked", [lock_clean, has_hair])
    masked.parm("input").setExpression('if(prim("../foreach_begin", 0, "mask_set", 0) >= 0, 1, 0)')
    has_region = _node(sub, "switch", "has_region", [nothing, masked])
    has_region.parm("input").setExpression('if(nprims("../region_cut") > 0, 1, 0)')
    # what the loop keeps, packed for loop_store (W3; the cache's stores were Python SOPs inside the loop, which a
    # compiled block refuses), each only where the store it replaces cooked: the automatic roots where they were
    # grown, their thinning order where it was made (auto_cached), the strands under and after the top effect for
    # a lock of 2 effects or more (round 8's fx_prefix_tap), and the lock's strands always (cache_store). No output
    # captures in the loop any more (B6, t65): lock_capture / captured are gone
    B = '"../foreach_begin", 0, '
    cut_any = 'nprims("../region_cut") > 0'
    e_auto = _gate(sub, "emit_auto_on", nothing, _emit(sub, "emit_auto", pick, config.LOOP_EMIT["auto"], begin),
                   '%s && prim(%s"auto_cached", 0) == 0 && (prim(%s"mask_set", 0) >= 0 || prim(%s"fx_n", 0) == 0 '
                   '|| prim(%s"fx_load", 0) == 0)' % (cut_any, B, B, B, B))
    e_thin = _gate(sub, "emit_thin_on", nothing, _emit(sub, "emit_thin", thin_order, config.LOOP_EMIT["thin"], begin),
                   '%s && prim(%s"mask_set", 0) >= 0 && prim(%s"auto_cached", 0) < 2' % (cut_any, B, B))

    def tap(name, src, kind, cond):
        packed = _emit(sub, name, src, kind, begin)
        roots = _gate(sub, name + "_roots", nothing, packed, 'nprims("../roots_out") > 0')
        layered = _node(sub, "switch", name + "_masked", [packed, roots])
        layered.parm("input").setExpression('if(prim(%s"mask_set", 0) >= 0, 1, 0)' % B)
        return _gate(sub, name + "_on", nothing, layered, cond)

    has_stack = '%s && prim(%s"fx_n", 0) > 0 && strlen(prims("../foreach_begin", 0, "fx_prefix_key")) > 0' % (cut_any, B)
    e_under = tap("emit_under", tap_under, config.LOOP_EMIT["under"],
                  '%s && prim(%s"fx_load", 0) == 0' % (has_stack, B))
    e_top = tap("emit_top", tap_top, config.LOOP_EMIT["top"], has_stack)
    e_hair = _emit(sub, "emit_strands", has_region, config.LOOP_EMIT["strands"], begin)
    lock_out = _node(sub, "merge", "lock_out", [e_auto, e_thin, e_under, e_top, e_hair])
    end = _node(sub, "block_end", "foreach_end", [lock_out], itermethod=1, method=1, useattrib=1,
                attrib="lock_id", blockpath="../foreach_begin", templatepath="../foreach_begin")
    end.parm("class").set(0)
    body = set(sub.children()) - body_from - {begin, end}
    loop_end = _compile_loop(sub, body, begin, end, inner)
    store = _node(sub, "python", "loop_store", [loop_end, to_cook])
    store.parm("python").set("from apps.houdini import grooming_adapter\n"
                             "grooming_adapter.cook_loop_store(hou.pwd())\n")
    section("Hair per lock (for each lock_id): hairgen, fit, clump, length, frizz")
    loop = sections[-1][1]   # copied for the Groom output (_build_groom)

    # ---- every lock that grows, from the cache ----
    merged = _node(sub, "python", "hair_cache", [store, keys])
    merged.parm("python").set("from apps.houdini import grooming_adapter\n"
                              "grooming_adapter.cook_hair_cache(hou.pwd())\n")
    hair = _node(sub, "null", "HAIR", [merged])
    section("Hair from the cache")

    # ---- publish: the full hair, without display-only attributes ----
    # skinprim / skinprimuv refer to the per-lock region inside the loop, not the scalp: dropped
    pub_clean = _node(sub, "attribdelete", "publish_clean", [hair], primdel="lock_cd group_cd whorl_cd tightness clumpblend fit_s fit_t fit_u0 fit_c0 fit_root fit_blend root_at rx ry whorl_root start_root start_extra start_k start_cnt start_pos "
                      "clumpid skinprim skinprimuv path visible Cd",
                      ptdel="Cd tightness skinprim skinprimuv pCaptPts pCaptWeights", dtldel="gl_shadeopencurves")
    # one BasisCurves prim a lock at /groom/<group>/<lock> (usd_paths.py: the same rule for a shot's cache)
    pub_paths = _node(sub, "python", "publish_paths", [pub_clean])
    pub_paths.parm("python").set("from apps.houdini import grooming_adapter\n"
                                 "grooming_adapter.cook_usd_paths(hou.pwd())\n")
    pub = _node(sub, "usdexport", "PUBLISH_USD", [pub_paths])
    pub.parm("lopoutput").setExpression('chs("../publish_path")', language=hou.exprLanguage.Hscript)
    pub.parm("pathprefix").set(usd_paths.ROOT)     # the default prim too
    pub.parm("enable_pathattr").set(1)
    pub.parm("pathattr").set(usd_paths.ATTR)
    pub.parm("authortimesamples").set("never")  # the asset groom is static
    pub.parm("enable_topologyhandling").set(1)
    pub.parm("topologyhandling").set("static")
    pub.parm("trange").set(0)
    _usdexport_save_path(pub)
    section("Publish")

    # ---- display ----
    # which displays are in use at all: the mesh branch colours every mesh polygon (196 k on Helen) and
    # cooked on each edit once the parts were merged, though no lock was shown as mesh
    modes = _wrangle(sub, "display_modes", VEX_DISPLAY_MODES, DETAIL, [shown])
    nothing_shown = _node(sub, "add", "nothing_shown")
    focus = _wrangle(sub, "focus", VEX_FOCUS, DETAIL, [nothing_shown])
    # an edited lock's mesh is shown on its edited spine (MESH_CARRIED); with no edit the mesh as it is
    mesh_show0 = _wrangle(sub, "mesh_show", VEX_MESH_SHOW, POINT, [pieces, mesh_carried])
    mesh_show1 = _node(sub, "switch", "mesh_show_any", [pieces, mesh_show0])
    mesh_show1.parm("input").setExpression(any_edit)
    # B7' item 14: the mesh display shows the made mesh; "Show modelled mesh" (mesh_modelled) the modelled one (each
    # edited lock carried) with the drawn locks' cards, for comparison
    # the modelled pieces get the cards' prim attributes and lose the uv the cards lack, so the merge sees one
    # set of attributes (B8': a drawn lock warned "mis-match of attributes ... card_drawn, card_lock, uv")
    pieces_cards = _wrangle(sub, "mesh_card_attrs", "i@card_lock = -1; i@card_drawn = 0;", PRIM, [mesh_show1])
    pieces_nouv = _node(sub, "attribdelete", "mesh_no_uv", [pieces_cards], vtxdel="uv")
    modelled = _node(sub, "merge", "mesh_with_cards", [pieces_nouv, drawn_cards])
    mesh_show = _node(sub, "switch", "mesh_view", [made_view, modelled])
    mesh_show.parm("input").setExpression('ch("../mesh_modelled")')
    mesh_col0 = _wrangle(sub, "mesh_color", VEX_MESH_COLOR + _vex_ghost(2, "i@lock_id", "prim"), PRIM,
                         [mesh_show, shown, focus])
    # the display drops piece and the card attributes: on the mesh alone they (and uv, name) made
    # display / display_fast warn of a mis-match with the guides and the hair (B8')
    # t169f: the same VEX a lock at a time on the made mesh's parts, each kept (grooming_adapter.cook_mesh_color);
    # the wrangle above runs only for "Show modelled mesh"
    col_parts = _node(sub, "python", "mesh_color_parts", [made, shown, focus])
    col_parts.parm("python").set("from apps.houdini import grooming_adapter\n"
                                 "grooming_adapter.cook_mesh_color(hou.pwd())\n")
    col_pick = _node(sub, "switch", "mesh_color_pick", [col_parts, mesh_col0])
    col_pick.parm("input").setExpression('ch("../mesh_modelled")')
    mesh_col1 = _node(sub, "attribdelete", "mesh_display_attribs", [col_pick], ptdel="piece",
                      primdel="card_drawn card_lock")
    mesh_col = _node(sub, "switch", "mesh_in_use", [nothing_shown, mesh_col1])
    mesh_col.parm("input").setExpression('detail("../display_modes", "any_mesh", 0)')
    guides_vis = _node(sub, "blast", "guides_visible", [shown], group="@shown==0 @disp!=1", grouptype=4)
    guide_col0 = _wrangle(sub, "guide_color", VEX_COLOR_POINTS +
                          _vex_ghost(1, 'prim(0, "lock_id", pointprims(0, @ptnum)[0])', "point"), POINT,
                          [guides_vis, focus])
    guide_col = _node(sub, "switch", "guide_in_use", [nothing_shown, guide_col0])
    guide_col.parm("input").setExpression('detail("../display_modes", "any_guide", 0)')
    hair_col = _wrangle(sub, "hair_color", VEX_HAIR_COLOR + _vex_ghost(2, "i@lock_id", "prim"), PRIM,
                        [hair, spines, focus])
    # each lock in its own display (its row's Display, else the node's): mesh, guide and hair side by
    # side in one output, so the parts are merged, not switched on the node's mode
    # the merged strands carry no name; the packed hair (display_fast) does, so only this merge drops it
    mesh_noname = _node(sub, "attribdelete", "mesh_display_noname", [mesh_col], primdel="name*")
    disp = _node(sub, "merge", "display", [mesh_noname, guide_col, hair_col])
    # What the viewport shows when there is no shot deform: the hair as one packed prim per lock
    # (cook_hair_packed), coloured per packed prim. An edit or a hide then changes one or no packed prim
    # and the viewport keeps the others; the merged strands above are for publish and the deform only.
    # The locks in `strand_ids` are drawn as strands after the packed prims (their width ramp shows).
    # P7 D (the user's pick, 2026-12-05): a lock out of focus is drawn as its made mesh's outline (each face's edges,
    # the ghost colour and X-ray alpha), one packed fragment a lock by name; cook_hair_packed embeds it as it is.
    # Only while something is in focus (the switch): with no focus nothing reads MADE_MESH here
    outline_lines = _node(sub, "ends", "made_outline_lines", [made_view], closeu=5)  # unroll, shared points
    outline_col = _wrangle(sub, "made_outline_color", VEX_OUTLINE_COLOR, PRIM, [outline_lines, spines])
    _node(sub, "pack", "made_outline_pack", [outline_col], packbyname=1, nameattribute="name",
         packedfragments=0, transfer_attributes="name")
    # W4 (t122 item 1): the outline is kept by what the made mesh and its colour read (outline_reads), so an edit
    # that changes none of it (frizz, clump, an effect without a section) does not recook MADE_MESH: it cost every
    # lock's mesh (~38 ms on Helen) and the outline (~16 ms) at each release while a lock was in focus. The pack is
    # read only when that key changes (not an input: a Python SOP cooks every input it has first)
    names, parms = outline_reads()
    keep = _node(sub, "python", "made_outline_keep", [spines, fx_stack])
    keep.parm("python").set("from apps.houdini import grooming_adapter\n"
                            "grooming_adapter.cook_outline_keep(hou.pwd(), %r, %r, %r)\n"
                            % (names, parms, outline_vex_tag()))
    no_outline = _node(sub, "add", "no_outline")
    # Ghost (the user's pick of the t164 sheet, 2026-12-09; config.OTHERS_MODES): the made mesh smooth shaded in each
    # lock's colour, see-through, one packed fragment a lock as the outline; kept by the same rule (made_ghost_keep)
    g_norm = _node(sub, "normal", "made_ghost_normals", [made_view], type=0)
    g_col = _wrangle(sub, "made_ghost_color", VEX_GHOST_SURFACE, PRIM, [g_norm, spines])
    _node(sub, "pack", "made_ghost_pack", [g_col], packbyname=1, nameattribute="name", packedfragments=0,
          transfer_attributes="name")
    g_keep = _node(sub, "python", "made_ghost_keep", [spines, fx_stack])
    g_keep.parm("python").set("from apps.houdini import grooming_adapter\n"
                              "grooming_adapter.cook_outline_keep(hou.pwd(), %r, %r, %r, %r)\n"
                              % (names, parms, ghost_vex_tag(), "made_ghost_pack"))
    # which drawing of the others hair_packed embeds: none with nothing in focus, Hidden or As displayed; the ghost;
    # the outline (Outline, Nearby)
    outline_in = _node(sub, "switch", "outline_in_use", [no_outline, keep, g_keep])
    outline_in.parm("input").setExpression(
        'if(strlen(chs("../focus_ids")) == 0, 0, if(ch("../%s") == 0, 2, if(ch("../%s") >= 3, 0, 1)))'
        % (config.OTHERS_PARM, config.OTHERS_PARM))
    # Nearby: the locks with an outline point within NEARBY_CM of a lock in focus (read only in that mode)
    near_focus = _wrangle(sub, "made_near_focus", VEX_NEAR_FOCUS, POINT, [outline_lines])
    near = _wrangle(sub, "made_near", VEX_NEAR, POINT, [outline_lines, near_focus])
    near_in = _node(sub, "switch", "near_in_use", [no_outline, near])
    near_in.parm("input").setExpression('if(strlen(chs("../focus_ids")) > 0 && ch("../%s") == 2, 1, 0)'
                                        % config.OTHERS_PARM)
    packed = _node(sub, "python", "hair_packed", [store, keys, outline_in, near_in])
    packed.parm("python").set("from apps.houdini import grooming_adapter\n"
                              "grooming_adapter.cook_hair_packed(hou.pwd())\n")
    # packed prims carry their colour inside (cook_hair_packed, see-through ones too); this colours the
    # locks drawn as strands
    packed_col = _wrangle(sub, "hair_packed_color", VEX_HAIR_COLOR + _vex_ghost(2, "i@lock_id", "prim"),
                          PRIM, [packed, spines, focus])
    # t163 (the user: "Mesh display still cooks something"): with no lock shown as hair or preview the viewport reads
    # nothing of the hair branch. The merge cooked hair_packed, so lock_keys, PREVIEW, SCALP_REGIONS and the hair
    # loop on every edit in Mesh display (Helen: 20-60 ms an edit, most of a drag tick's cook besides the made mesh)
    # Quick shade (t166, view state `shade`): the strands in one hair colour under a Principled hair material
    shade_mats = _shade_materials(sub)
    packed_shade = _shade_branch(sub, "hair_shade", packed_col, shade_mats, spines)
    packed_in = _node(sub, "switch", "hair_in_use", [nothing_shown, packed_shade])
    packed_in.parm("input").setExpression('detail("../display_modes", "any_hair", 0)')
    disp_fast = _node(sub, "merge", "display_fast", [mesh_col, guide_col, packed_in])
    section("Display")

    # ---- shot deform: the animated hair mesh, from a packed USD import too ----
    # A USD Import unpacked to polygons costs 0.1-0.3 s a frame for the whole character (627 k points on
    # Helen, the hair is 196 k); packed it is 0.001 s. A packed USD input is unpacked here to its gprims
    # as packed prims, only those named like the rest hair mesh's prims are kept, and only they become
    # polygons, points only (no primvars). An unpacked input goes through as it is.
    rest_names = _wrangle(sub, "rest_names", VEX_REST_NAMES, DETAIL, [in_hair])
    anim_kind = _wrangle(sub, "anim_kind", VEX_ANIM_KIND, DETAIL, [in_anim])
    gprims = _node(sub, "unpackusd", "anim_gprims", [anim_kind], output="packedprims",
                   unpacktraversal="std:boundables")
    keep = _wrangle(sub, "anim_keep_hair", VEX_ANIM_KEEP, PRIM, [gprims, rest_names])
    polys = _node(sub, "unpackusd", "anim_unpack", [keep], output="polygons", unpacktraversal="std:boundables",
                  importprimvars="", addpathattrib=0, addfilepathattrib=0, addnameattrib=0, detailattributes=0)
    pick = _node(sub, "switch", "anim_packed", [in_anim, polys])
    pick.parm("input").setExpression('detail("../anim_kind", "packed", 0)')
    anim_hair = _wrangle(sub, "ANIM_HAIR", VEX_ANIM_CHECK, DETAIL, [pick, in_hair])
    # the animated scalp (input 4, v0.2b U2): unpacked the same way, by the rest scalp's prim names
    s_names = _wrangle(sub, "rest_scalp_names", VEX_REST_NAMES, DETAIL, [in_scalp])
    s_kind = _wrangle(sub, "anim_scalp_kind", VEX_ANIM_KIND, DETAIL, [in_anim_scalp])
    s_gprims = _node(sub, "unpackusd", "anim_scalp_gprims", [s_kind], output="packedprims",
                     unpacktraversal="std:boundables")
    s_keep = _wrangle(sub, "anim_scalp_keep", VEX_ANIM_KEEP, PRIM, [s_gprims, s_names])
    s_polys = _node(sub, "unpackusd", "anim_scalp_unpack", [s_keep], output="polygons",
                    unpacktraversal="std:boundables", importprimvars="", addpathattrib=0, addfilepathattrib=0,
                    addnameattrib=0, detailattributes=0)
    s_pick = _node(sub, "switch", "anim_scalp_packed", [in_anim_scalp, s_polys])
    s_pick.parm("input").setExpression('detail("../anim_scalp_kind", "packed", 0)')
    anim_scalp = _wrangle(sub, "ANIM_SCALP", VEX_SCALP_CHECK, DETAIL, [s_pick, in_scalp])
    # the shot deform (v0.2b B-3, the user's decision 2026-11-22): each lock follows its own piece by place along it.
    # piece_samples is rest only; piece_fit / piece_fk cook per frame (~0.1 s on Helen), shared by both outputs
    piece_rest = _wrangle(sub, "piece_rest", 'v@Pc = point(1, "P", @ptnum);', POINT, [mesh_pu, mesh_carried])
    piece_empty = _node(sub, "add", "piece_samples_empty")
    piece_samples = _wrangle(sub, "piece_samples", VEX_PIECE_SAMPLES, DETAIL, [piece_empty, piece_rest, spines])
    piece_fit = _wrangle(sub, "piece_fit", VEX_PIECE_FIT, POINT, [piece_samples, anim_hair, piece_rest])
    piece_fk = _wrangle(sub, "piece_fk", VEX_PIECE_FK, PRIM, [piece_fit])
    pieces = (piece_fk, mesh_pu, mesh_carried, spines)
    # The mesh and guide parts are captured here (small, and only when some lock shows them) and deformed on
    # their own.
    mesh_guide = _node(sub, "merge", "mesh_guide", [mesh_col, guide_col])
    # SideFX's Point Deform cooks its inner attribpromote1 (In Name = Piece Attribute) even with no Piece Attribute,
    # which warns "Output attribute name not legal." on every cook. A constant prim attribute on the rest hair named
    # as its Piece Attribute (one piece: the same points and weights, measured; Pre-Separate off) keeps that name legal
    cap_rest = _node(sub, "attribcreate", "deform_capture_piece", [in_hair], name1=DEFORM_PIECE_ATTRIB, class1=1)
    capture = _node(sub, "pointdeform", "deform_capture", [mesh_guide, cap_rest], mode="capture",
                    pieceattrib=DEFORM_PIECE_ATTRIB, preseparatepieces=0)
    capture.parm("radius").setExpression('ch("../deform_radius")')
    mg_deform = _node(sub, "pointdeform", "deform_mesh_guide", [capture, in_hair, anim_hair], mode="deform")
    mg_deform.parm("radius").setExpression('ch("../deform_radius")')
    # The hair: the locks' rest strands (the same cache entries as the display at rest), captured per lock
    # outside the hair cache as output 1's are (_capture_loop), deformed, and the result kept by its state
    # (deform_keys: the locks' keys and the animated mesh at this frame). A state seen before (an undo, a
    # redo, the same frame again) is read back: no capture, no Point Deform. Captured inside the per-lock
    # loop (v0.1) every state of a lock held 800 B a point: with Shot deform on every undo regrew its locks
    # and the cache stayed at 7.5 GB (t64 B6).
    _d_ckeys, d_captured = _capture_loop(sub, "disp_capture", keys, merged, pieces)
    hair_deform = _piece_deform(sub, "deform", d_captured, pieces, anim_hair)
    hair_split = _deform_drawn(sub, "deform_drawn", d_captured, hair_deform, in_scalp, anim_scalp)
    no_capture = _node(sub, "attribdelete", "deform_no_capture", [hair_split], ptdel=CAPTURE_POINT_ATTRIBS,
                       primdel=CAPTURE_PRIM_ATTRIBS)
    d_keys = _node(sub, "python", "deform_keys", [keys, anim_hair, anim_scalp])
    d_keys.parm("python").set("from apps.houdini import grooming_adapter\n"
                              "grooming_adapter.cook_deform_keys(hou.pwd())\n")
    d_store = _node(sub, "python", "deform_store", [no_capture, d_keys])
    d_store.parm("python").set("from apps.houdini import grooming_adapter\n"
                               "grooming_adapter.cook_deform_store(hou.pwd())\n")
    d_load = _node(sub, "python", "deform_load", [d_keys])
    d_load.parm("python").set("from apps.houdini import grooming_adapter\n"
                              "grooming_adapter.cook_deform_load(hou.pwd())\n")
    deformed = _node(sub, "switch", "deformed", [d_store, d_load])
    deformed.parm("input").setExpression('detail("../deform_keys", "deform_cached", 0)')
    hair_col_d = _wrangle(sub, "hair_color_deformed", VEX_HAIR_COLOR + _vex_ghost(2, "i@lock_id", "prim"), PRIM,
                          [deformed, spines, focus])
    hair_shade_d = _shade_branch(sub, "hair_shade_deformed", hair_col_d, shade_mats, spines)
    deform = _node(sub, "merge", "deformed_display", [mg_deform, hair_shade_d])
    # two switches: an hscript if() evaluates both sides, so one expression read ANIM_HAIR (unpacking the
    # anim USD) on every frame even with Shot deform off
    deform_ok = _node(sub, "switch", "deform_ok", [disp_fast, deform])
    deform_ok.parm("input").setExpression('detail("../ANIM_HAIR", "deform_ok", 0)')
    use_deform = _node(sub, "switch", "use_deform", [disp_fast, deform_ok])
    use_deform.parm("input").setExpression('ch("../deform_active")')
    out = _node(sub, "null", "OUT", [use_deform])
    output = _node(sub, "output", "output0", [out])
    output.setDisplayFlag(True)
    output.setRenderFlag(True)
    section("Shot deform")
    _build_groom(sub, keys, loop, to_cook, store, anim_hair, pub_clean, in_scalp, anim_scalp, pieces)
    section("Groom (output 1): every lock, full hair, whatever the view")
    _cache_net(sub)
    section("Cache shot (output 1 a frame, written by the panel)")
    _rig_mesh_net(sub)
    section("Rig mesh (output 3): frozen topology per lock, for rig / anim")
    _rig_bones_net(sub)
    section("Hair rig (v0.4 W3): bones and skin for the export, chains for the Bones toggle")
    _shot_net(sub)
    section("Shot from the rig mesh (v0.4 W5): match, ring frames, roots on the scalp")
    _layout_sections(sub, sections)


def _rig_mesh_net(sub) -> None:
    """v0.4 W2 (plan 5.2): output 3 "Rig mesh". Reads the edited spines (SPINES) and the Section shapes (fx_stack) as
    made_mesh does; nothing reads it back, so outputs 0-2 cook as before and it cooks only when read."""
    slots = _node(sub, "python", "rig_slots", [sub.node("SPINES")])
    slots.parm("python").set(PY_RIG_SLOTS)
    rig = _wrangle(sub, "rig_mesh", VEX_RIG_MESH, DETAIL, [sub.node("no_cards"), slots, sub.node("fx_stack")])
    rig_null = _node(sub, "null", "RIG_MESH", [rig])
    out3 = _node(sub, "output", "output3", [rig_null])
    out3.parm("outputidx").set(3)


# v0.4 W3: the hair rig (apps/houdini/grooming_rig.py; rules in tools/fx/grooming/rig.py)
PY_RIG_SKEL = '''from apps.houdini import grooming_rig
grooming_rig.cook_skeleton(hou.pwd())
'''
PY_RIG_WEIGHTS = '''from apps.houdini import grooming_rig
grooming_rig.cook_weights(hou.pwd())
'''
VEX_RIG_JOINT_SIZE = """// the Bones toggle's joint spheres: 0.15 cm (root and group bones 0.3 cm), whatever the scene unit
string k = s@kind;
f@pscale = (k == "root" || k == "group" ? 0.3 : 0.15) / max(ch("../unit_cm"), 1e-6);
"""


def _rig_bones_net(sub) -> None:
    """v0.4 W3 (plan 5.3): the hair rig the next publish would export, read by nothing of outputs 0-3 (it cooks only
    when read: W4's export, the Bones toggle, the panel's review). RIG_SKEL: KineFX skeleton (rig_skel, the dry run
    of rig.next_record over the scene's frozen record). RIG_SKIN: the rig mesh with boneCapture, each ring's weights
    (Joint Capture Proximity only for valid capture paths; rig_weights rewrites every weight). RIG_BONES_SHOW: the
    chains drawn (lines and joint spheres in the lock's colour), for the view-only Bones toggle."""
    slots, mesh = sub.node("rig_slots"), sub.node("RIG_MESH")
    skel = _node(sub, "python", "rig_skel", [slots, mesh, sub.node("IN_SCALP")])
    skel.parm("python").set(PY_RIG_SKEL)
    skel_null = _node(sub, "null", "RIG_SKEL", [skel])
    cap = _node(sub, "kinefx::jointcaptureproximity", "rig_capture", [mesh, skel_null])
    unpack = _node(sub, "captureattribunpack", "rig_unpack", [cap])
    weights = _node(sub, "python", "rig_weights", [unpack, skel_null, slots])
    weights.parm("python").set(PY_RIG_WEIGHTS)
    pack = _node(sub, "captureattribpack", "rig_pack", [weights])
    skin = _node(sub, "null", "RIG_SKIN", [pack])
    # W4 (plan 5.4): Publish writes the FBX from here (S-SKEL: joint scaling removed, units converted to cm; a rest
    # pose, no clip). The rig USD is written by tools/fx/grooming/rig_usd.py from the same nodes
    fbx = _node(sub, "kinefx::rop_fbxcharacteroutput", "PUBLISH_RIG_FBX", [skin, skel_null, skel_null])
    fbx.parm("outputfilepath").setExpression('chs("../publish_rig_fbx_path")', language=hou.exprLanguage.Hscript)
    fbx.parm("removejointscaling").set(1)
    fbx.parm("convertunits").set(1)
    fbx.parm("cliprangemode").set("off")
    ball = _node(sub, "sphere", "rig_joint_ball", type=1, freq=1)
    sized = _wrangle(sub, "rig_joint_size", VEX_RIG_JOINT_SIZE, POINT, [skel_null])
    balls = _node(sub, "copytopoints::2.0", "rig_joints", [ball, sized])
    shown = _node(sub, "merge", "rig_bones_merge", [skel_null, balls])
    _node(sub, "null", "RIG_BONES_SHOW", [shown])


# ---------------------------------------------------------------------------
# v0.4 W5: the shot reads the animated rig mesh (docs/plans/grooming_v0_4.md 5.5, block "W5 network";
# apps/houdini/grooming_shot.py, rules in tools/fx/grooming/shot.py)
# ---------------------------------------------------------------------------
PY_REST_FRAMES = '''from apps.houdini import grooming_shot
grooming_shot.cook_rest_frames(hou.pwd())
'''
PY_RIG_SHOT = '''from apps.houdini import grooming_shot
grooming_shot.cook_shot(hou.pwd())
'''
VEX_RIG_TOPO = """// v0.4 W5: is input 2 a rig mesh (it carries groom_id: W2's output 3, W4b's anim cache)? Only then its faces and
// vertex groom_id as flat arrays for the match (RIG_SHOT, once per input change); an animated modelled mesh (v0.2b's
// piece deform) costs this check only
int hasv = hasvertexattrib(0, "groom_id"), hasp = haspointattrib(0, "groom_id");
i@rig_input = hasv || hasp;
if (!i@rig_input) return;
int counts[], faces[]; float vuv[];
for (int pr = 0; pr < nprimitives(0); pr++) {
    int vs[] = primvertices(0, pr);
    append(counts, len(vs));
    foreach (int v; vs) {
        append(faces, vertexpoint(0, v));
        if (!hasp) { vector g = vertex(0, "groom_id", v); append(vuv, g.x); append(vuv, g.y); }
    }
}
i[]@rig_counts = counts; i[]@rig_faces = faces; f[]@rig_vuv = vuv;
"""
VEX_RIG_TUBES = """// W8 F3 (t220): input 2 without the faces RIG_SHOT leaves out anyway (`_build_mesh`): a face whose every corner reads
// groom_id (0, 0) exactly, the point attribute when there is one, else the vertex one (a modelled card beside the rig
// mesh, the body of a USD input). Helen's cards are 780,000 of the 832,000 corners RIG_TOPO listed every frame. It marks them (`rig_card`) and a
// Blast removes them with the points only they use (t224: removeprim here cost 68 ms a frame on sh025, ~9 now)
int hp = haspointattrib(0, "groom_id");
if (!hp && !hasvertexattrib(0, "groom_id")) return;
foreach (int v; primvertices(0, @primnum)) {
    vector g = hp ? vector(point(0, "groom_id", vertexpoint(0, v))) : vector(vertex(0, "groom_id", v));
    if (g.x != 0 || g.y != 0) return;
}
i@rig_card = 1;
setdetailattrib(0, "rig_cut", 1, "max");
"""
VEX_RIG_TUBES_POINTS = """// and, once a face went, every point no face uses, as `_build_mesh` keeps only the points of the faces it keeps
if (detail(0, "rig_cut", 0) && len(pointprims(0, @ptnum)) == 0) removepoint(0, @ptnum);
"""
_VEX_RIG_FRAME = """// the frame at station r (0 .. R-1) along a lock's ring frames (input g, its polyline's points rp): centre, width
// axis a, depth axis b, normal n (a x b), width, depth; lerped, the normal first, a made square to it, b = n x a
function void rig_frame(int g; int rp[]; float r; vector c; vector a; vector b; vector n; float w; float d) {
    int R = len(rp);
    int i0 = clamp(int(floor(r)), 0, R - 2);
    float t = clamp(r - i0, 0.0, 1.0);
    int p0 = rp[i0], p1 = rp[i0 + 1];
    c = lerp(vector(point(g, "P", p0)), vector(point(g, "P", p1)), t);
    n = normalize(lerp(vector(point(g, "an", p0)), vector(point(g, "an", p1)), t));
    a = lerp(vector(point(g, "ax", p0)), vector(point(g, "ax", p1)), t);
    a = normalize(a - n * dot(a, n));
    b = cross(n, a);
    w = max(lerp(float(point(g, "aw", p0)), float(point(g, "aw", p1)), t), 1e-9);
    d = max(lerp(float(point(g, "ad", p0)), float(point(g, "ad", p1)), t), 1e-9);
}
"""
VEX_SHOT_BIND = _VEX_RIG_FRAME + """// v0.4 W5, rest only (plan 5.5): each strand bound to its lock's rig-mesh tube at rest (input 1, rig_rest_frames
// from output 3) and its root to the rest scalp (input 2). Per point: its station along the tube (projection on the
// ring centres, never going back along the strand), its offset in that ring's frame (rs_a, rs_b over the ring's
// width / depth, rs_z along the normal) and its root-zone weight rs_w = smoothstep(z0, z0 + zb, s), s its rest arc
// from the root in cm, the zone its lock kind's (P7: back and base 10 % / 10 % of the strand, bangs 3 / 9 cm). Per
// strand: the root's scalp prim and place (rs_sprim, rs_suv, rs_root0) and the tube's frame at the root's station
// (rs_rr, rs_m0 rows a, b, n). A lock the frozen record does not hold (rs_ok 0) follows the skin at its root only
float U = max(chf("../unit_cm"), 1e-6);
int pts[] = primpoints(0, @primnum);
int np = len(pts);
i@rs_ok = 0; i@rs_sprim = -1;
if (np < 1) return;
vector r0 = point(0, "P", pts[0]);
int sp; vector suv;
xyzdist(2, r0, sp, suv);
i@rs_sprim = sp; v@rs_suv = suv;
v@rs_root0 = sp >= 0 ? primuv(2, "P", sp, suv) : r0;
int fp = findattribval(1, "prim", "lock_id", i@lock_id);
if (fp < 0) return;
int rp[] = primpoints(1, fp);
int R = len(rp);
if (R < 2) return;
float s[]; resize(s, np);
s[0] = 0;
for (int i = 1; i < np; i++) s[i] = s[i - 1] + distance(vector(point(0, "P", pts[i])), vector(point(0, "P", pts[i - 1]))) * U;
float z0 = prim(1, "z0", fp), zb = prim(1, "zb", fp);
if (prim(1, "zshare", fp)) { z0 *= s[np - 1]; zb *= s[np - 1]; }
vector C[]; resize(C, R);
for (int k = 0; k < R; k++) C[k] = point(1, "P", rp[k]);
float last = 0;
for (int i = 0; i < np; i++) {
    vector x = point(0, "P", pts[i]);
    float best = 1e30, st = 0;
    for (int k = 0; k < R - 1; k++) {
        vector ab = C[k + 1] - C[k];
        float t = clamp(dot(x - C[k], ab) / max(dot(ab, ab), 1e-30), 0.0, 1.0);
        float dd = length2(x - C[k] - t * ab);
        if (dd < best) { best = dd; st = k + t; }
    }
    st = max(st, last);
    last = st;
    vector c, a, b, n; float w, d;
    rig_frame(1, rp, st, c, a, b, n, w, d);
    vector dv = x - c;
    setpointattrib(0, "rs_r", pts[i], st);
    setpointattrib(0, "rs_a", pts[i], dot(dv, a) / w);
    setpointattrib(0, "rs_b", pts[i], dot(dv, b) / d);
    setpointattrib(0, "rs_z", pts[i], dot(dv, n));
    setpointattrib(0, "rs_w", pts[i], smooth(z0, z0 + max(zb, 1e-9), s[i]));
    if (i == 0) {
        f@rs_rr = st;
        3@rs_m0 = set(a, b, n);
    }
}
i@rs_ok = 1;
"""
VEX_SHOT_DEFORM_PREP = _VEX_RIG_FRAME + """// v0.4 W5, per frame (plan 5.5), the strand's part of the deform (VEX_SHOT_DEFORM does the points): a strand of a
// lock that follows its tube (input 1, RIG_SHOT: this frame's ring frames) is rebuilt from the frame at each point's
// station, P = c + rs_a w a + rs_b d b + rs_z n, and its root zone blended in from the animated scalp (input 3):
// scalp-carried = the root's place there + (rest P - rest root) turned by the tube's frame at the root's station since
// rest (S-ROOT's "tube" rotation), P = mix(scalp-carried, tube, rs_w). The roots are the scalp's, never the rig mesh's
// (its root ring sits up to 2.55 cm off the skin). A frame whose scalp cannot carry the roots (RIG_SHOT's rig_scalp_ok
// 0: not wired, another point count, a point not a number) takes the tube-carried root. A lock that does not follow a
// tube this frame (not matched, not in the record, its tube not a number) is carried rigidly by the skin at its root
// (the follicle frame, input 2 rest -> input 3), or stays at rest without a good scalp.
// Per strand: rs_mode 0 left as it is, 1 its tube (rs_fp the tube's prim on input 1, rs_scalp, rs_Rt, rs_now), 2 the
// skin (rs_p0, rs_p1, rs_Rf). A Modelled-mesh lock whose card is there this frame (spare input -1, ANIM_CARDS' mm_ok)
// is left as it is: the mm branch's put (VEX_MM_PUT) replaces each of its points after (t224: 0.12 s a frame on sh025)
i@rs_mode = 0;
if (primvertexcount(0, @primnum) < 1) return;
int mok[] = detail(-1, "mm_ok");
if (i@lock_id >= 0 && i@lock_id < len(mok) && mok[i@lock_id]) return;
int scalp = detail(1, "rig_scalp_ok", 0) && i@rs_sprim >= 0;
int fp = i@rs_ok ? findattribval(1, "prim", "lock_id", i@lock_id) : -1;
vector c, a, b, n; float w, d;
if (fp >= 0) {
    int rp[] = primpoints(1, fp);
    matrix3 Rt = ident();
    vector now = 0;
    if (scalp) {
        rig_frame(1, rp, f@rs_rr, c, a, b, n, w, d);
        Rt = transpose(3@rs_m0) * set(a, b, n);
        now = primuv(3, "P", i@rs_sprim, v@rs_suv);
    }
    i@rs_mode = 1; i@rs_fp = fp; i@rs_scalp = scalp; 3@rs_Rt = Rt; v@rs_now = now;
} else if (scalp) {
    int hp = i@rs_sprim; vector huv = v@rs_suv;
    int sp[] = primpoints(2, hp);
    vector p0 = primuv(2, "P", hp, huv), n0 = normalize(prim_normal(2, hp, huv));
    vector e0 = point(2, "P", sp[1]) - point(2, "P", sp[0]); e0 = normalize(e0 - n0 * dot(e0, n0));
    vector p1 = primuv(3, "P", hp, huv), n1 = normalize(prim_normal(3, hp, huv));
    vector e1 = point(3, "P", sp[1]) - point(3, "P", sp[0]); e1 = normalize(e1 - n1 * dot(e1, n1));
    matrix3 m0 = set(e0, cross(n0, e0), n0), m1 = set(e1, cross(n1, e1), n1);
    matrix3 Rf = transpose(m0) * m1;
    i@rs_mode = 2; v@rs_p0 = p0; v@rs_p1 = p1; 3@rs_Rf = Rf;
}
"""
VEX_SHOT_DEFORM = _VEX_RIG_FRAME + """// v0.4 W5, per frame, the points (a point wrangle: P written from a prim wrangle with setpointattrib was applied
// point by point, 0.40 s a frame on sh025's 3.4 M points, now ~0.03 s; t224): what VEX_SHOT_DEFORM_PREP gave the
// strand. The same operations in the same order as the prim wrangle before, so the same bits
int pr = vertexprim(0, pointvertex(0, @ptnum));
int mode = prim(0, "rs_mode", pr);
if (mode == 1) {
    int rp[] = primpoints(1, prim(0, "rs_fp", pr));
    vector c, a, b, n; float w, d;
    rig_frame(1, rp, f@rs_r, c, a, b, n, w, d);
    vector tube = c + f@rs_a * w * a + f@rs_b * d * b + f@rs_z * n;
    if (prim(0, "rs_scalp", pr)) {
        matrix3 Rt = prim(0, "rs_Rt", pr);
        vector now = prim(0, "rs_now", pr), root0 = prim(0, "rs_root0", pr);
        tube = lerp(now + (v@P - root0) * Rt, tube, f@rs_w);
    }
    v@P = tube;
} else if (mode == 2) {
    matrix3 Rf = prim(0, "rs_Rf", pr);
    vector p0 = prim(0, "rs_p0", pr), p1 = prim(0, "rs_p1", pr);
    v@P = p1 + (v@P - p0) * Rf;
}
"""
# v0.4 W6 (plan 5.6, P11 (a)): the sim fallback's two hooks (apps/houdini/grooming_shot.py, rules in shot.py)
PY_SIM_REST = '''from apps.houdini import grooming_shot
grooming_shot.cook_sim_rest(hou.pwd())
'''
PY_RIG_SIM = '''from apps.houdini import grooming_shot
grooming_shot.cook_sim(hou.pwd())
'''
VEX_SIM_GUIDES = """// v0.4 W6, per frame: output 4 "Sim guides", the guide of each lock marked Houdini sim for the FX artist's Vellum
// hair sim. Point 0 is the root on the scalp: the rest guide's first point bound to the rest scalp (input 2), carried
// by the animated scalp (input 3) while it is good (ANIM_SCALP's deform_ok), else moved with ring 0. Points 1.. are the
// tube's ring centres this frame (input 1, RIG_SHOT) when the shot holds the lock, else the rest centres carried
// rigidly by the skin at the root (the follicle frame, as VEX_SHOT_DEFORM carries a lock at rest), else at rest.
// `rest` stays the rest place; i@pin 1 on the root (the point to pin to the animation)
int pts[] = primpoints(0, @primnum);
int np = len(pts);
if (np < 2) return;
int scalp = detail(3, "deform_ok", 0);
vector r0 = point(0, "rest", pts[0]);
int sp; vector suv;
xyzdist(2, r0, sp, suv);
vector root0 = sp >= 0 ? primuv(2, "P", sp, suv) : r0;
setpointattrib(0, "rest", pts[0], root0);
int fp = findattribval(1, "prim", "lock_id", i@lock_id);
int rp[];
if (fp >= 0) rp = primpoints(1, fp);
int follow = len(rp) == np - 1;
vector root = root0;
if (follow) {
    for (int i = 1; i < np; i++) setpointattrib(0, "P", pts[i], vector(point(1, "P", rp[i - 1])));
    if (scalp && sp >= 0) root = primuv(3, "P", sp, suv);
    else root = root0 + vector(point(1, "P", rp[0])) - vector(point(0, "rest", pts[1]));
} else if (scalp && sp >= 0) {
    int hp[] = primpoints(2, sp);
    vector p0 = root0, n0 = normalize(prim_normal(2, sp, suv));
    vector e0 = point(2, "P", hp[1]) - point(2, "P", hp[0]); e0 = normalize(e0 - n0 * dot(e0, n0));
    vector p1 = primuv(3, "P", sp, suv), n1 = normalize(prim_normal(3, sp, suv));
    vector e1 = point(3, "P", hp[1]) - point(3, "P", hp[0]); e1 = normalize(e1 - n1 * dot(e1, n1));
    matrix3 Rf = transpose(set(e0, cross(n0, e0), n0)) * set(e1, cross(n1, e1), n1);
    for (int i = 1; i < np; i++) {
        vector x = point(0, "rest", pts[i]);
        setpointattrib(0, "P", pts[i], p1 + (x - p0) * Rf);
    }
    root = p1;
}
setpointattrib(0, "P", pts[0], root);
for (int i = 0; i < np; i++) setpointattrib(0, "pin", pts[i], int(i == 0));
"""
SIM_WIRED_EXPR = 'if(strcmp(opinputpath("..", 4), ""), 1, 0)'
SHOT_POINT_ATTRIBS = "rs_r rs_a rs_b rs_z rs_w"
SHOT_PRIM_ATTRIBS = "rs_ok rs_sprim rs_suv rs_root0 rs_rr rs_m0"
SHOT_FRAME_PRIM_ATTRIBS = "rs_mode rs_fp rs_scalp rs_Rt rs_now rs_p0 rs_p1 rs_Rf"   # VEX_SHOT_DEFORM_PREP's, per frame


def _shot_rig_deform(sub, prefix: str, strands, rest_frames, rig_shot, anim_cards):
    """`strands` bound once at rest (VEX_SHOT_BIND) and rebuilt per frame: each strand's part (VEX_SHOT_DEFORM_PREP,
    which leaves out the Modelled-mesh locks `anim_cards` says the mm branch puts back), then its points
    (VEX_SHOT_DEFORM); the binding and per-frame attributes are taken off after."""
    scalp = sub.node("IN_SCALP")
    bind = _wrangle(sub, prefix + "_bind", VEX_SHOT_BIND, PRIM, [strands, rest_frames, scalp])
    prep = _wrangle(sub, prefix + "_prep", VEX_SHOT_DEFORM_PREP, PRIM, [bind, rig_shot, scalp, sub.node("ANIM_SCALP")])
    _spare_input(prep, 0, prep.relativePathTo(anim_cards))
    deform = _wrangle(sub, prefix, VEX_SHOT_DEFORM, POINT, [prep, rig_shot])
    return _node(sub, "attribdelete", prefix + "_clean", [deform], ptdel=SHOT_POINT_ATTRIBS,
                 primdel=SHOT_PRIM_ATTRIBS + " " + SHOT_FRAME_PRIM_ATTRIBS)


# Motion "Modelled mesh" per lock (the user's ask, 2026-12-14; rules in tools/fx/grooming/modelled.py): a lock set so
# follows its own animated card piece (v0.2b's piece deform, on ANIM_CARDS) with W5's root zone on the animated scalp,
# while the other locks ride their rig-mesh tube. Every node here sits behind a switch on MM_LOCKS' mm_count: a scene
# with no lock on Modelled mesh cooks main's network
PY_MM_LOCKS = """from apps.houdini import grooming_shot
grooming_shot.cook_mm_locks(hou.pwd())
"""
PY_ANIM_CARDS = """from apps.houdini import grooming_shot
grooming_shot.cook_cards(hou.pwd())
"""
MM_ON_EXPR = 'if(detail("../MM_LOCKS", "mm_count", 0) > 0, 1, 0)'
MM_GROUP = '`details("../MM_LOCKS", "mm_group")`'
MM_DEFORM_OK_EXPR = 'detail("../ANIM_HAIR", "deform_ok", 0) * (1 - detail("../mm_topo", "rig_input", 0))'
VEX_MM_CARDS_ONLY = """// the cards of input 2: a face with groom_id off (0, 0) at any corner is a rig-mesh tube, not a card (a face without
// the attribute reads 0: the cards, the body)
int hp = haspointattrib(0, "groom_id"), hv = hasvertexattrib(0, "groom_id");
if (!hp && !hv) return;
foreach (int v; primvertices(0, @primnum)) {
    vector g = hv ? vector(vertex(0, "groom_id", v)) : vector(point(0, "groom_id", vertexpoint(0, v)));
    if (g.x != 0 || g.y != 0) { removeprim(0, @primnum, 1); return; }
}
"""
VEX_MM_NAME = """// the name of the mesh a point belongs to: its prim's `name`, else the last part of its `path` (input 1: the geometry
// holding the prims, the point numbers the same)
int prs[] = pointprims(1, @ptnum);
string nm = "";
if (len(prs) > 0) {
    if (hasprimattrib(1, "name")) nm = prim(1, "name", prs[0]);
    if (nm == "" && hasprimattrib(1, "path")) {
        string parts[] = split(prim(1, "path", prs[0]), "/");
        if (len(parts) > 0) nm = parts[-1];
    }
}
s@mm_name = nm;
"""
VEX_MM_BIND = """// rest only: a Modelled-mesh lock's strand bound to the rest scalp at its root (input 1), as VEX_SHOT_BIND binds a tube
// lock's (rs_sprim, rs_suv, rs_root0), and per point W5's root-zone weight rs_w = smoothstep(z0, z0 + zb, s) by its
// lock kind (input 2 MM_LOCKS' arrays per lock id; zshare: z0 / zb are shares of the strand's length)
float U = max(chf("../unit_cm"), 1e-6);
int pts[] = primpoints(0, @primnum);
int np = len(pts);
i@rs_sprim = -1;
if (np < 1) return;
vector r0 = point(0, "P", pts[0]);
int sp; vector suv;
xyzdist(1, r0, sp, suv);
i@rs_sprim = sp; v@rs_suv = suv;
v@rs_root0 = sp >= 0 ? primuv(1, "P", sp, suv) : r0;
float Z0[] = detail(2, "mm_z0"), ZB[] = detail(2, "mm_zb");
int SH[] = detail(2, "mm_share");
int lid = i@lock_id;
float z0 = lid >= 0 && lid < len(Z0) ? Z0[lid] : 0.0;
float zb = lid >= 0 && lid < len(ZB) ? ZB[lid] : 0.0;
float s[]; resize(s, np);
s[0] = 0;
for (int i = 1; i < np; i++) s[i] = s[i - 1] + distance(vector(point(0, "P", pts[i])), vector(point(0, "P", pts[i - 1]))) * U;
if (lid >= 0 && lid < len(SH) && SH[lid]) { z0 *= s[np - 1]; zb *= s[np - 1]; }
for (int i = 0; i < np; i++) setpointattrib(0, "rs_w", pts[i], smooth(z0, z0 + max(zb, 1e-9), s[i]));
"""
VEX_MM_ZONE = """// per frame: the root zone of a Modelled-mesh lock (W5's rule, P7) over v0.2b's piece deform (input 0): scalp-carried =
// the root's place on the animated scalp (input 2) + (rest P - rest root) turned by the piece's rotation at the root's
// place (as VEX_PIECE_DEFORM's root anchor), P = mix(scalp-carried, piece, rs_w). Input 1 the bound strands at rest,
// input 3 mm_piece_fk. Without a good animated scalp the piece deform stays as it is
if (!detail(2, "deform_ok", 0) || i@rs_sprim < 0) return;
int lid = i@lock_id;
if (lid < 0 || lid >= nprimitives(3)) return;
int n = primvertexcount(3, lid);
if (n < 2) return;
int pts[] = primpoints(0, @primnum);
int np = len(pts);
if (np < 1) return;
float sg = %(sb)s / (n - 1);
float dr = point(0, "dfu", pts[0]), sh = f@rdfu_shift;
float u2 = clamp((dr + sh - 2 * sg) / max(1 - 4 * sg, 1e-6), 0.0, 1.0) * (n - 1);
int j0 = min(int(floor(u2)), n - 2);
float t2 = u2 - j0;
matrix3 Rc = point(3, "rot", primpoint(3, lid, j0)), Rd = point(3, "rot", primpoint(3, lid, j0 + 1));
vector4 qc = quaternion(Rc), qd = quaternion(Rd);
if (dot(qc, qd) < 0) qd = -qd;
matrix3 Rr = qconvert(slerp(qc, qd, t2));
vector now = primuv(2, "P", i@rs_sprim, v@rs_suv), root0 = v@rs_root0;
for (int i = 0; i < np; i++) {
    int p = pts[i];
    float w = point(0, "rs_w", p);
    if (w >= 1.0) continue;
    vector x = point(1, "P", p), y = point(0, "P", p);
    setpointattrib(0, "P", p, lerp(now + (x - root0) * Rr, y, w));
}
""" % {"sb": config.PIECE_SIGMA_BINS}
VEX_MM_PUT_PREP = """// the Modelled-mesh locks back into the rig path's strands (input 0), point for point by the strand they came from
// (input 1, prim mm_src), only for a lock whose card is there this frame (input 2 ANIM_CARDS' mm_ok per lock id); any
// other strand is left as the rig path made it. Per strand the prim it takes its points from (mm_put_mp, -1 none);
// VEX_MM_PUT copies them (t224: setpointattrib from a prim wrangle was applied point by point)
i@mm_put_mp = -1;
int mp = findattribval(1, "prim", "mm_src", @primnum);
if (mp < 0) return;
int ok[] = detail(2, "mm_ok");
int lid = i@lock_id;
if (lid < 0 || lid >= len(ok) || !ok[lid]) return;
if (primvertexcount(0, @primnum) != primvertexcount(1, mp)) return;
i@mm_put_mp = mp;
"""
VEX_MM_PUT = """// each point of a strand VEX_MM_PUT_PREP named takes the point at the same place on that strand of input 1
int vt = pointvertex(0, @ptnum);
int mp = prim(0, "mm_put_mp", vertexprim(0, vt));
if (mp < 0) return;
vector x = point(1, "P", primpoint(1, mp, vertexprimindex(0, vt)));
v@P = x;
"""
# W8 F3 (t220): mm_piece_fit fits only the pieces of the Modelled-mesh locks. `mm_piece_samples` (rest only: its inputs
# do not change per frame) empties the windows (idx, w) of every other lock's places, so VEX_PIECE_FIT keeps its
# defaults there (rot ident, c1 = c0, e1 = e0) and the per-frame copy carries no window it does not use: on Helen the
# fit cost ~0.14 s a frame for 61 pieces. A piece_samples prim is its lock id, and mm_piece_deform / mm_zone read only
# a Modelled-mesh lock's prim
VEX_MM_PIECE_SAMPLES = """int ids[] = detail(1, "mm_ids");
int prs[] = pointprims(0, @ptnum);
if (len(prs) == 0 || find(ids, prs[0]) < 0) { i[]@idx = {}; f[]@w = {}; }
"""
MM_POINT_ATTRIBS = "rs_w"
MM_PRIM_ATTRIBS = "mm_src rs_sprim rs_suv rs_root0"


def _mm_cards(sub):
    """(MM_LOCKS, ANIM_CARDS, mm_piece_fk): which locks are on Modelled mesh, the animated cards of input 2 in the
    rest hair mesh's point order (grooming_shot.cook_cards) and their pieces' frames this frame (piece_fit / piece_fk
    on ANIM_CARDS instead of ANIM_HAIR). Nothing past MM_LOCKS cooks while no lock is on Modelled mesh."""
    spines = sub.node("SPINES")
    mm_locks = _node(sub, "python", "MM_LOCKS", [spines])
    mm_locks.parm("python").set(PY_MM_LOCKS)
    empty = _node(sub, "add", "mm_empty")
    # the cards: a packed USD input's hair gprims (anim_keep_hair) as polygons with their name, else input 2 itself
    unpack = _node(sub, "unpackusd", "mm_anim_unpack", [sub.node("anim_keep_hair")], output="polygons",
                   unpacktraversal="std:boundables", importprimvars="", addpathattrib=0, addfilepathattrib=0,
                   addnameattrib=1, detailattributes=0)
    pick = _node(sub, "switch", "mm_anim_packed", [sub.node("IN_ANIM"), unpack])
    pick.parm("input").setExpression('detail("../anim_kind", "packed", 0)')
    src = _node(sub, "switch", "mm_src", [empty, pick])
    src.parm("input").setExpression(MM_ON_EXPR)
    cards = _wrangle(sub, "mm_cards_only", VEX_MM_CARDS_ONLY, PRIM, [src])
    cards_named = _wrangle(sub, "mm_cards_named", VEX_MM_NAME, POINT, [cards, cards])
    rest_named = _wrangle(sub, "mm_rest_named", VEX_MM_NAME, POINT, [sub.node("mesh_pu"), sub.node("IN_HAIR")])
    rest_src = _node(sub, "switch", "mm_rest_src", [empty, rest_named])
    rest_src.parm("input").setExpression(MM_ON_EXPR)
    anim_cards = _node(sub, "python", "ANIM_CARDS", [cards_named, rest_src, spines, mm_locks])
    anim_cards.parm("python").set(PY_ANIM_CARDS)
    samples = _wrangle(sub, "mm_piece_samples", VEX_MM_PIECE_SAMPLES, POINT, [sub.node("piece_samples"), mm_locks])
    fit = _wrangle(sub, "mm_piece_fit", VEX_PIECE_FIT, POINT, [samples, anim_cards, sub.node("piece_rest")])
    fk = _wrangle(sub, "mm_piece_fk", VEX_PIECE_FK, PRIM, [fit])
    return mm_locks, anim_cards, fk


def _mm_branch(sub, prefix: str, strands, rig_out, anim_cards, mm_fk):
    """`rig_out` (the rig path's strands, made from `strands` point for point) with every Modelled-mesh lock whose card
    is there this frame replaced by its piece deform plus its root zone on the animated scalp. The capture
    (VEX_PIECE_U), the scalp binding and the zone weights are rest only (cooked once per state of `strands`)."""
    src = _wrangle(sub, prefix + "_src", "i@mm_src = @primnum;", PRIM, [strands])
    keep = _node(sub, "blast", prefix + "_locks", [src], grouptype=4, negate=1)
    keep.parm("group").set(MM_GROUP)
    capt = _wrangle(sub, prefix + "_capture", VEX_PIECE_U, PRIM,
                    [keep, sub.node("MESH_CARRIED"), sub.node("SPINES"), sub.node("mesh_pu")])
    bind = _wrangle(sub, prefix + "_bind", VEX_MM_BIND, PRIM, [capt, sub.node("IN_SCALP"), sub.node("MM_LOCKS")])
    root = _wrangle(sub, prefix + "_root", VEX_PIECE_ROOT, PRIM, [bind, sub.node("mesh_pu"), anim_cards])
    deform = _wrangle(sub, prefix + "_deform", VEX_PIECE_DEFORM, POINT, [root, mm_fk])
    zone = _wrangle(sub, prefix + "_zone", VEX_MM_ZONE, PRIM, [deform, bind, sub.node("ANIM_SCALP"), mm_fk])
    put = _wrangle(sub, prefix + "_put_prep", VEX_MM_PUT_PREP, PRIM, [rig_out, zone, anim_cards])
    put = _wrangle(sub, prefix + "_put", VEX_MM_PUT, POINT, [put, zone])
    put = _node(sub, "attribdelete", prefix + "_put_clean", [put], primdel="mm_put_mp")
    on = _node(sub, "switch", prefix + "_on", [rig_out, put])
    on.parm("input").setExpression(MM_ON_EXPR)
    return on


def _shot_net(sub) -> None:
    """v0.4 W5 (plan 5.5): input 2 holding a rig mesh (RIG_TOPO's `rig_input`: it carries groom_id) drives the hair by
    its tubes, matched once per input change and solved per frame in RIG_SHOT. An animated modelled mesh keeps v0.2b's
    piece deform: the rig branch sits behind the switches that took the rest groom where the piece deform refuses the
    input (another point count than the rest hair mesh), so a v0.3 shot cooks what it cooked. Output 1 (GROOM) and
    the display's Shot deform both; the display's mesh and guide parts stay at rest on this path."""
    # a packed USD input: every gprim as polygons with its groom_id primvar (the body reads (0, 0) and is left out)
    r_polys = _node(sub, "unpackusd", "rig_anim_unpack", [sub.node("anim_gprims")], output="polygons",
                    unpacktraversal="std:boundables", importprimvars="groom_id", addpathattrib=0,
                    addfilepathattrib=0, addnameattrib=0, detailattributes=0)
    r_pick = _node(sub, "switch", "rig_anim_packed", [sub.node("IN_ANIM"), r_polys])
    r_pick.parm("input").setExpression('detail("../anim_kind", "packed", 0)')
    tubes = _wrangle(sub, "rig_tubes_only", VEX_RIG_TUBES, PRIM, [r_pick])
    tubes = _node(sub, "blast", "rig_tubes_cut", [tubes], group="@rig_card==1", grouptype=4)
    tubes = _node(sub, "attribdelete", "rig_tubes_clean", [tubes], primdel="rig_card")
    tubes = _wrangle(sub, "rig_tubes_points", VEX_RIG_TUBES_POINTS, POINT, [tubes])
    topo = _wrangle(sub, "RIG_TOPO", VEX_RIG_TOPO, DETAIL, [tubes])
    rest = _node(sub, "python", "rig_rest_frames", [sub.node("RIG_MESH")])
    rest.parm("python").set(PY_REST_FRAMES)
    rig_shot = _node(sub, "python", "RIG_SHOT", [topo, rest, sub.node("ANIM_SCALP")])
    rig_shot.parm("python").set(PY_RIG_SHOT)
    # W6 (plan 5.6): output 4 the sim locks' guides; input 4 their simmed guides, read only while wired, so a scene
    # without a sim cooks what W5 cooked (the switch passes RIG_SHOT itself)
    sim_rest = _node(sub, "python", "sim_guides_rest", [rest])
    sim_rest.parm("python").set(PY_SIM_REST)
    guides = _wrangle(sub, "sim_guides", VEX_SIM_GUIDES, PRIM,
                      [sim_rest, rig_shot, sub.node("IN_SCALP"), sub.node("ANIM_SCALP")])
    g_null = _node(sub, "null", "SIM_GUIDES", [guides])
    out4 = _node(sub, "output", "output4", [g_null])
    out4.parm("outputidx").set(4)
    rig_sim = _node(sub, "python", "RIG_SIM", [rig_shot, rest, sub.node("IN_SIM"), g_null])
    rig_sim.parm("python").set(PY_RIG_SIM)
    rig_shot = _node(sub, "switch", "rig_sim_wired", [rig_shot, rig_sim])
    rig_shot.parm("input").setExpression(SIM_WIRED_EXPR)
    is_rig = 'detail("../RIG_TOPO", "rig_input", 0)'
    # Motion "Modelled mesh" (2026-12-14): RIG_SHOT leaves those locks out of its tubes; the mm branches put back the
    # ones whose card is in input 2 this frame
    _mm_locks, anim_cards, mm_fk = _mm_cards(sub)
    rig_shot_in = sub.node("RIG_SHOT")
    rig_shot_in.setInput(3, anim_cards)
    # output 1: where the piece deform refuses the input, the rig path when it is a rig mesh, else the rest groom
    groom = _shot_rig_deform(sub, "groom_rig", sub.node("GROOM_REST"), rest, rig_shot, anim_cards)
    groom = _mm_branch(sub, "groom_mm", sub.node("GROOM_REST"), groom, anim_cards, mm_fk)
    g_ok = _node(sub, "switch", "groom_rig_ok", [sub.node("GROOM_REST"), groom])
    g_ok.parm("input").setExpression(is_rig)
    sub.node("groom_deform_ok").setInput(0, g_ok)
    # the display (Shot deform on): every growing lock's strands from the hair cache, coloured as the piece deform's
    disp = _shot_rig_deform(sub, "disp_rig", sub.node("hair_cache"), rest, rig_shot, anim_cards)
    disp = _mm_branch(sub, "disp_mm", sub.node("hair_cache"), disp, anim_cards, mm_fk)
    col = _wrangle(sub, "disp_rig_color", VEX_HAIR_COLOR + _vex_ghost(2, "i@lock_id", "prim"), PRIM,
                   [disp, sub.node("SPINES"), sub.node("focus")])
    both = _node(sub, "merge", "disp_rig_merge", [sub.node("mesh_guide"), col])
    d_ok = _node(sub, "switch", "disp_rig_ok", [sub.node("display_fast"), both])
    d_ok.parm("input").setExpression(is_rig)
    sub.node("deform_ok").setInput(0, d_ok)
    # A packed USD input holding the tubes AND the cards passes ANIM_HAIR's check (its hair gprims are the cards): with
    # a lock on Modelled mesh such an input takes the rig path, so the tubes drive the other locks. mm_topo reads
    # RIG_TOPO only while a lock is on Modelled mesh, so a scene without one cooks main's choice (v0.2b for that input)
    mm_topo = _node(sub, "switch", "mm_topo", [sub.node("mm_empty"), topo])
    mm_topo.parm("input").setExpression(MM_ON_EXPR)
    for name in ("groom_deform_ok", "deform_ok"):
        sub.node(name).parm("input").setExpression(MM_DEFORM_OK_EXPR)


def _copy_loop(sub, nodes, prefix: str, first_input) -> dict:
    """A second copy of the per-lock loop: same nodes, `prefix` + name, the first block begin fed by
    `first_input`. Inputs from outside the loop stay; paths to loop nodes in parms ("../foreach_begin",
    a block path, VEX) are renamed to the copies, so whatever the loop holds is copied the same way.
    A channel reference (`ch("../strand_smooth")`, `chi(...)`) names a parm of the HDA, never a node,
    even when a loop node has the same name: left as it is (renamed, strand_smooth read 0 and the
    copy's strands were not smoothed: kink p95 26 -> 82 deg)."""
    import re
    names = {n.name() for n in nodes}
    alt = "|".join(sorted(map(re.escape, names), key=len, reverse=True))
    pat = re.compile(r"(\bch[a-z0-9]*\(\s*[\"'])?\.\./(%s)(?![A-Za-z0-9_])" % alt)

    def rename(text: str) -> str:
        return pat.sub(lambda m: m.group(0) if m.group(1) else "../" + prefix + m.group(2), text)

    copies = {}
    for n in nodes:
        c = hou.copyNodesTo([n], sub)[0]
        c.setName(prefix + n.name())
        copies[n] = c
    for n, c in copies.items():
        for i, src in enumerate(n.inputs()):
            if src is not None:
                c.setInput(i, copies.get(src, src))
        for p in c.parms():
            try:
                expr = p.expression()
            except hou.OperationFailed:
                expr = None
            if expr is not None:
                new = rename(expr)
                if new != expr:
                    p.setExpression(new, p.expressionLanguage())
            elif p.parmTemplate().type() == hou.parmTemplateType.String:
                raw = p.unexpandedString()
                new = rename(raw)
                if new != raw:
                    p.set(new)
    return copies


def _capture_loop(sub, prefix: str, keys, merged, pieces):
    """The shot deform's capture of every growing lock of `keys` (keyed spines), made per lock from its cached
    strands and kept apart from the hair (grooming_adapter.cook_capture_*): a lock's capture (VEX_PIECE_U: a float a
    point and its root's neighbours; v0.1's Point Deform capture was 800 B a point) exists only once a deformed output
    is read, one a lock. A loop over the locks whose capture for this
    state of their hair is not in the cache: its strands from the cache -> Point Deform capture -> the cache.
    `merged`: the node that makes sure every lock's hair is in the cache (hair_cache / groom_cache). Returns
    (the keys node, the node with every lock's captured strands merged). Nodes are named `prefix`_..."""
    ckeys = _node(sub, "python", prefix + "_keys", [keys, merged])
    ckeys.parm("python").set("from apps.houdini import grooming_adapter\n"
                             "grooming_adapter.cook_capture_keys(hou.pwd())\n")
    c_cook = _node(sub, "blast", prefix + "_to_cook", [ckeys], group="@grows==0 @capt_cached==1", grouptype=4)
    c_begin = _node(sub, "block_begin", prefix + "_begin", [c_cook], method=1, blockpath="../%s_end" % prefix)
    c_load = _node(sub, "python", prefix + "_load", [c_begin])
    c_load.parm("python").set("from apps.houdini import grooming_adapter\n"
                              "grooming_adapter.cook_capture_load(hou.pwd())\n")
    _frames, mesh_pu, mesh_carried, spines = pieces
    c_capt = _wrangle(sub, prefix + "_lock", VEX_PIECE_U, PRIM, [c_load, mesh_carried, spines, mesh_pu])
    # a lock drawn on the skin (v0.2b U2) needs no capture: in a shot it follows the animated scalp at its roots
    # (`_deform_drawn`, VEX_FOLLICLE), so its strands pass as they are
    c_pick = _node(sub, "switch", prefix + "_on_scalp", [c_capt, c_load])
    c_pick.parm("input").setExpression('prim("../%s_begin", 0, "drawn", 0)' % prefix)
    c_store = _node(sub, "python", prefix + "_store", [c_pick, c_begin])
    c_store.parm("python").set("from apps.houdini import grooming_adapter\n"
                               "grooming_adapter.cook_capture_store(hou.pwd())\n")
    c_end = _node(sub, "block_end", prefix + "_end", [c_store], itermethod=1, method=1, useattrib=1,
                  attrib="lock_id", blockpath="../%s_begin" % prefix, templatepath="../%s_begin" % prefix)
    c_end.parm("class").set(0)
    captured = _node(sub, "python", prefix + "_all", [c_end, ckeys])
    captured.parm("python").set("from apps.houdini import grooming_adapter\n"
                                "grooming_adapter.cook_groom_captured(hou.pwd())\n")
    return ckeys, captured


def _piece_deform(sub, prefix: str, captured, pieces, anim_hair):
    """Every lock of the mesh in `captured` carried by its own piece (VEX_PIECE_ROOT, VEX_PIECE_DEFORM; edited and
    unedited alike: an edited lock's centreline is rebuilt in piece_fk). Drawn locks pass unchanged."""
    frames, mesh_pu, _mesh_carried, _spines = pieces
    root = _wrangle(sub, prefix + "_root", VEX_PIECE_ROOT, PRIM, [captured, mesh_pu, anim_hair])
    return _wrangle(sub, prefix, VEX_PIECE_DEFORM, POINT, [root, frames])


def _deform_drawn(sub, prefix: str, captured, mesh_def, in_scalp, anim_scalp):
    """The shot deform with locks drawn on the skin (v0.2b U2): the mesh locks by their pieces (`mesh_def`, the piece
    deform of all of `captured`, which leaves a drawn lock as it is), the drawn locks by the animated scalp (each
    strand rigidly with the skin at its root, VEX_FOLLICLE), or left at rest when it is not wired or has another point
    count than the rest scalp (the adapter's `animated_scalp` says why). While no lock is drawn: `mesh_def` as it is."""
    group = '`details("../SPINES", "drawn_group")`'
    mesh_pick = _node(sub, "blast", prefix + "_mesh_locks", [mesh_def], grouptype=4)
    mesh_pick.parm("group").set(group)
    drawn_in = _node(sub, "blast", prefix + "_in", [captured], grouptype=4, negate=1)
    drawn_in.parm("group").set(group)
    drawn_def = _wrangle(sub, prefix + "_scalp", VEX_FOLLICLE, POINT, [drawn_in, in_scalp, anim_scalp])
    drawn_ok = _node(sub, "switch", prefix + "_scalp_ok", [drawn_in, drawn_def])
    drawn_ok.parm("input").setExpression('if(ch("../scalp_wired"), detail("../ANIM_SCALP", "deform_ok", 0), 0)')
    both = _node(sub, "merge", prefix + "_merge", [mesh_pick, drawn_ok])
    pick = _node(sub, "switch", prefix + "_any", [mesh_def, both])
    pick.parm("input").setExpression('if(detail("../SPINES", "drawn_count", 0) > 0, 1, 0)')
    return pick


def _build_groom(sub, keys, loop, disp_to_cook, store, anim_hair, pub_clean, in_scalp, anim_scalp, pieces) -> None:
    """Output 1 "Groom": the groom itself, never what the view shows. Every lock that is not excluded
    (hidden, isolated out, out of focus too), full density, only the contract attributes, at rest or
    deformed by the animated hair mesh while Shot deform is on.

    Its own keys (`groom_keys`: factor 1, no drag, every lock not excluded) and its own copy of the
    per-lock loop, through the same LockCache: a lock the display shows as full hair has the same key,
    so reading the groom after an edit cooks only the locks the display did not (hidden ones, preview
    ones at full density). Nothing here cooks unless output 1 (or publish) is read: display edits,
    hides and focus never pay for it, and no parm is set during a cook."""
    gkeys = _node(sub, "python", "groom_keys", list(keys.inputs()))
    gkeys.parm("python").set("from apps.houdini import grooming_adapter\n"
                             "grooming_adapter.cook_lock_keys(hou.pwd(), groom=True)\n")
    to_cook = _node(sub, "blast", "groom_to_cook", [gkeys], group="@grows==0 @cached==1", grouptype=4)
    copies = _copy_loop(sub, loop, "groom_", to_cook)
    for c in copies.values():                   # the loop's own copy reads the groom's locks (W3: several nodes)
        for i, src in enumerate(c.inputs()):
            if src == disp_to_cook:
                c.setInput(i, to_cook)
    merged = _node(sub, "python", "groom_cache", [copies[store], gkeys])
    merged.parm("python").set("from apps.houdini import grooming_adapter\n"
                              "grooming_adapter.cook_hair_cache(hou.pwd())\n")
    # the contract only
    keep = " ".join("^" + a for a in config.GROOM_ATTRIBS + ("pCaptPts", "pCaptWeights"))
    strip = _node(sub, "attribdelete", "groom_attribs", [merged])
    # each class's pattern only while the strands carry an attribute it deletes: where none (the cache has no vertex
    # attribute, and its points only P, which "*" never takes, and width) the pattern matched nothing and the node
    # warned "Invalid attribute specification: no match for * ^width ..." on every cook; deleting nothing is the
    # same geometry
    kept = tuple(config.GROOM_ATTRIBS) + ("pCaptPts", "pCaptWeights", "P")
    for parm, attribs in (("ptdel", "pointAttribs"), ("primdel", "primAttribs"), ("vtxdel", "vertexAttribs"),
                          ("dtldel", "globalAttribs")):
        strip.parm(parm).setExpression(
            f'"* {keep}" if any(a.name() not in {kept!r} for a in hou.pwd().inputs()[0].geometry().{attribs}()) '
            f'else ""', hou.exprLanguage.Python)
    rest = _node(sub, "null", "GROOM_REST", [strip])
    # publish writes the rest groom
    pub_clean.setInput(0, rest)
    # the deform's capture, per lock, apart from the hair: the loop above never captures, so the rest groom
    # and the display share each lock's strands
    _ckeys, captured = _capture_loop(sub, "groom_capture", gkeys, merged, pieces)
    deform = _piece_deform(sub, "groom_deform", captured, pieces, anim_hair)
    deformed = _deform_drawn(sub, "groom_drawn", captured, deform, in_scalp, anim_scalp)
    ok = _node(sub, "switch", "groom_deform_ok", [rest, deformed])
    ok.parm("input").setExpression('detail("../ANIM_HAIR", "deform_ok", 0)')
    # output 1 deforms whenever an anim is wired (the Shot deform toggle drives only the display), so a
    # File Cache on it caches the shot as the scene opens; it cooks only when something reads output 1
    use = _node(sub, "switch", "groom_use_deform", [rest, ok])
    use.parm("input").setExpression('ch("../anim_wired")')
    capt = _node(sub, "attribdelete", "groom_no_capture", [use], ptdel=CAPTURE_POINT_ATTRIBS,
                 primdel=CAPTURE_PRIM_ATTRIBS)
    groom = _node(sub, "null", "GROOM", [capt])
    out = _node(sub, "output", "output1", [groom])
    out.parm("outputidx").set(1)


# what the shot deform's capture puts on strands (VEX_PIECE_U, VEX_PIECE_ROOT), taken off before an output (and v0.1's
# Point Deform capture, in case a lock's capture was cached by a build before this one)
CAPTURE_POINT_ATTRIBS = "dfu pCaptPts pCaptWeights"
CAPTURE_PRIM_ATTRIBS = "rnb rnw rc0 rc1 rok rdfu_shift"


def _cache_net(sub) -> None:
    """Output 1 as one frame's USD, its values a time sample at that frame: the files the MonoFX Loader reads as value
    clips (grooming_shot_work.cache_shot). The same attributes and prims as the publish, so lookdev's bindings hold."""
    pub, clean0, paths0 = (sub.node(n) for n in ("PUBLISH_USD", "publish_clean", "publish_paths"))
    clean = _node(sub, "attribdelete", "cache_clean", [sub.node("GROOM")],
                  **{p: clean0.evalParm(p) for p in ("ptdel", "vtxdel", "primdel", "dtldel")})
    paths = _node(sub, "python", "cache_paths", [clean])
    paths.parm("python").set(paths0.evalParm("python"))
    out = _node(sub, "usdexport", "CACHE_USD", [paths])
    for name in ("pathprefix", "enable_pathattr", "pathattr", "enable_topologyhandling", "topologyhandling", "trange"):
        out.parm(name).set(pub.parm(name).eval())
    out.parm("authortimesamples").set("always")
    out.parm("lopoutput").setExpression('chs("../cache_path")', language=hou.exprLanguage.Hscript)
    _usdexport_save_path(out)


def _layout_sections(sub, sections) -> None:
    """One column per section, left to right in build order, each in a titled network box: one
    layoutChildren over everything put the loop and the regions in a knot of crossing wires."""
    x = 0.0
    for title, nodes in sections:
        if not nodes:
            continue
        sub.layoutChildren(items=nodes)
        xs = [n.position()[0] for n in nodes]
        ys = [n.position()[1] for n in nodes]
        shift = hou.Vector2(x - min(xs), -max(ys))
        for n in nodes:
            n.move(shift)
        box = sub.createNetworkBox()
        box.setComment(title)
        for n in nodes:
            box.addItem(n)
        box.fitAroundContents()
        x += max(xs) - min(xs) + 5.0


# ---------------------------------------------------------------------------
# Parameter help (W1, note 59): one table, the source of every parm's help (the tooltip and the parm pane's "?")
# and of the node's Help section (F1, Help > MONO Grooming). Shown parms say what they do, in what unit, what
# raising / lowering does and what it costs; hidden parms say "Internal" (the panel or the viewer state sets them).
# `tests/test_grooming_parm_help.py` fails when a shown parm has none.
# ---------------------------------------------------------------------------
INTERNAL = "Internal: "
PARM_HELP: dict[str, str] = {
    # -- the node's top
    "display_mode": "What the viewport draws. Mesh: each lock's made mesh (fast, no hair grown). Guides: one curve "
                    "a lock. Hair preview: a share of the strands (Advanced > Preview fraction), for working. Hair: "
                    "every strand, as published (the slowest: millions of points on a full head). A new "
                    "node starts at Hair.",
    "play_display": "A lighter display while the timeline plays with Shot deform on, back to Display when it stops. "
                    "Never heavier than Display. Hair deforms about 4 M points a frame (~1 s a frame on Helen); "
                    "Guides or Hair preview keep playback near real time. With Shot deform off nothing cooks while "
                    "playing.",
    "color_by": "The viewport's colour for each lock: its own colour (Lock), its group's (Group) or its whorl's "
                "(Whorl: locks tagged as a whorl in their whorl's colour, the others grey). Root area: the "
                "skin coloured by who grows there (grey none, the lock's colour, white shared) and each lock's root "
                "area outlined, the hair in its lock colours. View only: it changes nothing in the groom or what is "
                "published.",
    "detect": "Finds the locks in the hair mesh (input 2): every connected piece becomes a lock with its root, spine "
              "and cross-sections. Locks already there keep their settings; a lock that moved or changed is matched "
              "by its root and shape. Takes a few seconds on a full head. One undo step.",
    "split_regions": "Shares the scalp out between the locks: each lock grows its strands from its own region, the "
                     "skin under it. Run it after Detect, after moving locks or roots, or when the viewport says the "
                     "regions are out of date. A few seconds; one undo step.",
    "publish_version": "The version the next Publish writes, as vNNN. Empty: the scene file's _vNNN, else the next "
                       "free version in the publish folder.",
    "publish": "Writes the groom (output 1) and the hair mesh as groomed (output 2) as USD into the asset's grooming "
               "publish folder, at Publish version, at full density whatever the viewport shows. Takes as long as a "
               "full Hair cook.",
    # -- Advanced
    "preview_fraction": "Share of each lock's strands Hair preview draws (0 to 1). Higher: closer to the final look, "
                        "slower to cook and draw; lower: faster. Hair and Publish always use every strand.",
    "preview_max": "Most strands Hair preview draws in all, whatever Preview fraction asks (0: no limit). Raise it on "
                   "a fast machine; lower it when the viewport stalls.",
    "surface_along_weight": "When a strand looks up the hair mesh's surface, how much a mesh point's place along the "
                            "lock counts against its place across. Higher: strands keep to their own length band "
                            "(fewer jumps between folds); lower: they snap to the nearest surface. No cost.",
    "cross_spread": "Where a strand sits across its lock (0 to 1). 0: where its root fell in the region, so strands "
                    "bunch in the middle; 1: its rank there, an even spread that keeps neighbouring roots together. "
                    "No cost.",
    "root_pull": "Pulls roots toward the mesh's own root (0 to 1). 0: roots stay where they were scattered over the "
                 "lock's region, at the density set; 1: all gathered under the mesh root, denser than set, with bare "
                 "scalp between locks. No cost.",
    "root_reach_cm": "In cm. A root farther than this from where it joins its lock is brought this close. 0: no "
                     "limit, roots stay where scattered. Lower it to stop long strands crossing bare skin.",
    "root_far_cm": "In cm. Skin whose lock's mesh floats more than this above it roots its strands round the lock's "
                   "root instead, as a hand groom does: no hair crossing the gap, that skin left thin. 0: never. "
                   "Lower: more locks gather at their roots.",
    "start_target": "Extra strands rooted round each lock's root, on top of its count, until the first 3/10 of the "
                    "lock holds this times the mesh's share there. 0: none. Higher: fuller roots, more strands to "
                    "cook.",
    "whorl_fill": "Extra strands of a lock that starts at a whorl, rooted at the whorl, in times what its first 3/10 "
                  "holds at its density: how tightly the whorl is packed. Higher: a denser whorl, more strands.",
    "root_converge": "How long a strand takes to gather from its root into the lock's shape, in times its root's "
                     "distance from the mesh root (at least Root blend of the lock, at most half of it). Higher: a "
                     "softer, longer gather; lower: strands snap into the lock right at the root. No cost.",
    "root_converge_start": "Root convergence of the strands that start the lock (rooted round its root); the others, "
                           "joining along it, take Root convergence. Lower: a tighter root.",
    "strand_segment_cm": "In cm. The longest segment a strand may have: long locks get more points, never fewer "
                         "than 32. Lower: smoother curls and bends, more points to cook and publish; higher: lighter.",
    "mesh_sides": "The section of each lock's made mesh (the Mesh display and output 2): a flat ribbon, a box or an "
                  "oval tube. More sides: rounder, more polygons. A measured lock, or one a Section shape "
                  "changes, follows its own outline instead: at most %d sides." % config.SECTION_RING_MAX,
    "mesh_modelled": "The Mesh display shows the hair mesh as modelled (each edited lock carried) instead of the "
                     "made mesh, to compare them (the panel's Display > Source mesh). View only.",
    "strand_smooth": "Blur passes on each strand's offset from its lock's spine, after a spike filter. 0 keeps the "
                     "raw surface lookup (jagged on low-res meshes); higher: smoother strands, slightly slower.",
    "measure_samples": "Points spread over each lock's mesh to measure its cross-sections. Low-res meshes otherwise "
                       "give a few points a band and a wrong width. Higher: steadier widths, a slower Detect.",
    "spine_smooth": "Blur passes along each lock's spine and its width, depth and axes. 0 keeps the raw band "
                    "measure, which zigzags; higher: smoother, but a sharp bend rounds off.",
    "rest_frame": "The frame at which the scalp and the rest hair mesh (inputs 1 and 2) are read; only the animated "
                  "inputs follow time. Set it to the frame the groom was modelled on.",
    "region_subdiv": "Subdivisions of the scalp before Update regions (each x4 polygons), so even a thin lock gets a "
                     "region of several polygons. Higher: finer regions, a slower Update regions.",
    "region_subdiv_method": "How the scalp is subdivided for regions and painting. Smooth (Catmull-Clark): a rounder "
                            "grid, its points put back on the scalp so roots stay on the skin; Flat (Bilinear): the "
                            "scalp's own polygons cut up (scenes made before keep it).",
    "spine_points": "Bands each lock's spine is measured in. Higher: follows tight bends, slower Detect and cook; "
                    "lower: lighter, smoother spines.",
    "root_tolerance": "Share of a mesh piece's distance-to-scalp range taken as its root (0 to 0.3). Raise it when "
                      "Detect puts a root too far from the skin.",
    "round_section": "Below this flatness a cross-section's own width axis is not used, so a round lock does not show "
                     "false twist: it keeps the previous band's, and a lock measured by its edge loops turns evenly "
                     "between the flat sections either side. Higher: fewer twists on near-round locks.",
    "root_blend": "Share of each strand's length over which it leaves its root and joins the lock's shape (the "
                  "least Root convergence gives). Higher: a softer root.",
    "unit_cm": "Centimetres in one scene unit (100: metres). Every cm value of the tool goes through it; set it to "
               "the scene's scale.",
    "strand_width": "Width of each strand at its root in scene units (0.0001 m = 0.1 mm), written to the groom and the "
                    "publish; it thins to a point at the tip. Strand root and Strand tip in the panel replace it on a "
                    "lock, a group or All locks.",
    "shot_deform": "Off (the default, and how a scene opens): the hair stays at rest even with an animated hair mesh "
                   "wired in, so an edit does not deform the whole groom. On: the hair follows the animation (inputs "
                   "3 and 4), which costs a deform of every strand each frame.",
    "deform_radius": "In scene units. How far the Mesh and Guides displays look for the animated mesh's points "
                     "when they follow the animation. Hair uses its own lock. Higher: smoother, slower.",
    "lookup_per_piece": "Each lock looks its strands up on its own mesh piece: a third less to cook per lock. Off: "
                        "the whole hair mesh at once, as v0.1 did. Roots and strand counts are the same; strand "
                        "points move a little (Helen: half of them, most under 0.01 mm). A scene saved before this "
                        "parm opens with it off.",
    config.UNDO_CACHE_PARM: "In GB. Memory the node may use to keep the hair of earlier states (strokes, edits), "
                            "so undo and redo show them at once. When full the oldest are dropped: an undo past them "
                            "still gives the right hair, grown again. Higher: more instant undos, more RAM.",
    config.UNDO_DEFORM_PARM: "In GB. With Shot deform on, memory on top of the undo cache for the deformed hair of "
                             "earlier strokes. Each is the whole deformed groom. When full an undo past them deforms "
                             "the groom again. Nothing is held with Shot deform off.",
    # -- hidden: set by the panel, the viewer state or an expression
    "display_eff": INTERNAL + "the display the network draws: Display, or While playing during playback.",
    "playing": INTERNAL + "on while the timeline plays (set by the adapter, undo off).",
    "surface_neighbours": INTERNAL + "unused; kept so older scenes load without a warning.",
    "clump_size": INTERNAL + "v0.2's Clump size; the base Clump effect holds it now (migrated).",
    "frizz_amp": INTERNAL + "v0.2's Frizz amplitude; the base Frizz effect holds it now (migrated).",
    "frizz_freq": INTERNAL + "v0.2's Frizz frequency; the base Frizz effect holds it now (migrated).",
    "anim_wired": INTERNAL + "1 while an animated hair mesh is wired into input 3.",
    "scalp_wired": INTERNAL + "1 while an animated scalp is wired into input 4.",
    "deform_active": INTERNAL + "Shot deform on and an animated hair mesh wired in.",
    config.DATA_PARM: INTERNAL + "the groom (locks, groups, settings, layers, effects) as JSON; the panel writes it.",
    config.MEASURED_PARM: INTERNAL + "the measured locks' records (Measure locks) as JSON, apart from Groom data.",
    "regions": INTERNAL + "the scalp shared out between the locks (Update regions).",
    "region_mesh_ids": INTERNAL + "the locks region_mesh measures, empty for every lock (set by the regions' local "
                       "update, undo off).",
    config.MASK_PARM: INTERNAL + "what is painted on the mask layers, per scalp point.",
    "publish_path": INTERNAL + "the groom's last publish file.",
    "cache_path": INTERNAL + "the frame file Cache shot is writing.",
    "publish_mesh_path": INTERNAL + "the hair mesh's last publish file (output 2).",
    "publish_rig_fbx_path": INTERNAL + "the hair rig FBX's file while Publish writes it (v0.4).",
    "isolate_ids": INTERNAL + "the isolated locks (view state, undo off).",
    "split_pending": INTERNAL + "the Root area split a Mesh display edit left to catch up (locks, and the split it applies to).",
    "preview_ids": INTERNAL + "locks drawn light while a slider drags (view state).",
    "carry_ids": INTERNAL + "locks whose hair a drag draws itself (view state).",
    "strand_ids": INTERNAL + "locks drawn as strands (view state).",
    "focus_ids": INTERNAL + "locks in focus, the others see-through (view state).",
    "fx_solo": INTERNAL + "the soloed effects (view state, never published).",
    config.PICKS_PARM: INTERNAL + "Edit points' picks (each pick is an undo step; cooks nothing).",
    "xray_opacity": INTERNAL + "X-ray opacity per strand of locks out of focus.",
    "others_mode": INTERNAL + "How the locks out of focus are drawn: Ghost, Outline, Nearby, Hidden, As displayed "
                   "(the panel's view setting).",
    "edit_xray": INTERNAL + "The locks in focus drawn as a wire over everything while Edit points runs (the panel's "
                 "view setting).",
    config.SHADE_PARM: INTERNAL + "Quick shade on: every lock drawn as strands in the hair look (view state).",
    config.SHADE_OVERLAY_PARM: INTERNAL + "Quick shade: how much of the lock colour shows over the hair colour "
                               "(view state).",
    **{k: INTERNAL + "Quick shade look: " + v[0].lower() + " (the panel's Shading tab, All locks)."
       for k, v in config.SHADE_LOOK.items()},
    config.SHADE_RAMP_PARM: INTERNAL + "Quick shade look: the hair colour ramp from root to tip, as numbers (the "
                            "panel's Shading tab, All locks; empty: darker roots and lighter tips).",
    **{config.shade_set_parm(k, n): INTERNAL + "Quick shade material set %d: %s of the groups / locks with this "
       "material (-1: the groom's; written with groom_data)." % (n, config.SHADE_LOOK[k][0].lower())
       for n in range(1, config.SHADE_SETS) for k in config.SHADE_MATERIAL_KEYS},
    "drag_factor": INTERNAL + "share of strands drawn on locks being dragged.",
    "cook_all": INTERNAL + "unused; kept so older scenes load without a warning.",
}

HELP_INTRO = '''= MONO Grooming =

#type: node
#context: sop
#internal: {type}
#icon: SOP/hairgen
#tags: hair, groom, monofx

"""Grows hair from a modelled hair mesh: each lock of the mesh becomes strands rooted on the scalp."""

== Overview ==

The node reads a scalp with UVs and a hair mesh modelled as locks (cards or tubes). Detect locks finds each lock,
Update regions shares the scalp out between them, and every lock grows its strands from its own region, shaped
like its mesh. The MONO Grooming panel edits the groom: lock settings, groups, density layers, the effects stack,
Edit points, Draw lock and Paint. Everything the panel sets is stored on this node and undoes with Ctrl+Z.

@inputs

{inputs}

@outputs

{outputs}

@parameters

'''

INPUT_HELP = (
    "The scalp the hair grows from, with UVs. Read at Rest frame.",
    "The hair mesh as modelled, one connected piece a lock. Read at Rest frame.",
    "Optional: the same hair mesh animated (same point count), for Shot deform; or the rig mesh animated (output 3 "
    "of the publish, with groom_id), whose tubes then carry the hair.",
    "Optional: the scalp animated, so drawn locks follow it in a shot.",
    "Optional: the simmed guides of the locks whose Motion is Houdini sim (output 4 after the FX artist's Vellum hair "
    "sim, prim lock_id kept). Those locks then follow them instead of the rig mesh, roots on the scalp.",
)
OUTPUT_HELP = (
    "What the viewport shows (Display): mesh, guides, hair preview or hair.",
    "The groom at full density: every strand, as Publish writes it.",
    "Each lock's made mesh and the drawn locks' cards (the hair mesh as groomed).",
    "The rig mesh for rig and anim: each lock a tube of frozen rings x sides, UV maps uv and groom_id, point lock_id.",
    "Sim guides: each lock whose Motion is Houdini sim as a curve, a root point on the scalp (point group by i@pin) "
    "then its tube's ring centres, following the shot; point rest, prim lock_id and name. For a Vellum hair sim: "
    "read it with an Object Merge of <this node>/SIM_GUIDES and wire the result into input 4.",
)


def _walk(templates, folder: str = ""):
    """(template, folder label) of every parm template, folders' children in order; folders themselves skipped."""
    for t in templates:
        kids = getattr(t, "parmTemplates", None)
        if t.type() == hou.parmTemplateType.Folder and kids is not None:
            yield from _walk(kids(), t.label())
        else:
            yield t, folder


def _apply_help(ptg) -> None:
    """Every template's help from PARM_HELP (a KeyError names a parm without help: the build stops)."""
    for t, _folder in list(_walk(ptg.entries())):
        text = PARM_HELP[t.name()]
        if t.isHidden() != text.startswith(INTERNAL):
            raise ValueError(f"{t.name()}: a shown parm needs artist help, a hidden one 'Internal: ...'")
        t.setHelp(text)
        ptg.replace(t.name(), t)


def help_section(ptg=None) -> str:
    """The node's Help section (Houdini wiki markup) from the same words as the parms' help: the overview, inputs,
    outputs, and every shown parm in the pane's order under its label (folders as subheadings)."""
    ptg = ptg if ptg is not None else _parm_templates()
    out = [HELP_INTRO.format(
        type=config.HDA_TYPE,
        inputs="\n\n".join(f"{label}:\n    {text}" for label, text in zip(INPUT_LABELS, INPUT_HELP)),
        outputs="\n\n".join(f"{label}:\n    {text}" for label, text in zip(config.OUTPUT_LABELS, OUTPUT_HELP)))]
    folder_now = ""
    for t, folder in _walk(ptg.entries()):
        if t.isHidden():
            continue
        if folder != folder_now:
            out.append(f"== {folder} ==\n\n")
            folder_now = folder
        out.append(f"{t.label()}:\n    #id: {t.name()}\n\n    {PARM_HELP[t.name()]}\n\n")
    return "".join(out)


def _parm_templates() -> hou.ParmTemplateGroup:
    ptg = hou.ParmTemplateGroup()
    cb = 'from apps.houdini import grooming_adapter; grooming_adapter.on_button(kwargs["node"], "{}")'
    # the default stays Hair preview (a scene saved at it holds no value of the parm); a node made now gets Hair
    # (grooming_adapter.on_created)
    ptg.append(hou.MenuParmTemplate(
        "display_mode", "Display", menu_items=config.DISPLAY_MODES,
        menu_labels=("Mesh", "Guides", "Hair preview", "Hair"), default_value=2))
    ptg.append(hou.MenuParmTemplate(
        "play_display", "While playing", menu_items=config.PLAY_DISPLAY,
        menu_labels=("Same as Display", "Guides", "Hair preview"), default_value=2))
    # what the network draws: Display, or While playing during playback with the deform (`playing`, set
    # by the adapter's playbar callback with undo off, only while the deform is on)
    eff = hou.IntParmTemplate("display_eff", "Display in use", 1, default_expression=(
        'if(ch("playing") && ch("deform_active") && ch("play_display") > 0, '
        'min(ch("display_mode"), ch("play_display")), '
        'ch("display_mode"))',), default_expression_language=(hou.scriptLanguage.Hscript,))
    eff.hide(True)
    ptg.append(eff)
    playing = hou.ToggleParmTemplate("playing", "Playing", default_value=False)
    playing.hide(True)
    ptg.append(playing)
    ptg.append(hou.MenuParmTemplate("color_by", "Color by", menu_items=config.COLOR_BY,
                                    menu_labels=("Lock", "Group", "Root area", "Whorl"), default_value=0))
    detect = hou.ButtonParmTemplate("detect", "Detect locks", script_callback=cb.format("detect"),
                                    script_callback_language=hou.scriptLanguage.Python)
    detect.setJoinWithNext(True)
    ptg.append(detect)
    ptg.append(hou.ButtonParmTemplate("split_regions", "Update regions", script_callback=cb.format("split_regions"),
                                      script_callback_language=hou.scriptLanguage.Python))
    pub_v = hou.StringParmTemplate("publish_version", "Publish version", 1)
    pub_v.setJoinWithNext(True)
    ptg.append(pub_v)
    ptg.append(hou.ButtonParmTemplate("publish", "Publish", script_callback=cb.format("publish"),
                                      script_callback_language=hou.scriptLanguage.Python))

    adv = hou.FolderParmTemplate("advanced", "Advanced", folder_type=hou.folderType.Collapsible)
    adv.addParmTemplate(hou.FloatParmTemplate("preview_fraction", "Preview fraction", 1,
                                              default_value=(config.PREVIEW_FRACTION,), min=0.0, max=1.0))
    adv.addParmTemplate(hou.IntParmTemplate("preview_max", "Preview max strands", 1,
                                            default_value=(config.PREVIEW_MAX_STRANDS,), min=0, max=100000))
    adv.addParmTemplate(hou.FloatParmTemplate("surface_along_weight", "Surface along weight", 1,
                                              default_value=(3.0,), min=0.1, max=20.0))
    gone = hou.IntParmTemplate("surface_neighbours", "Surface neighbours (unused)", 1, default_value=(1,))
    gone.hide(True)   # kept so scenes saved before the face lookup load without a warning
    adv.addParmTemplate(gone)
    adv.addParmTemplate(hou.FloatParmTemplate("cross_spread", "Cross-section spread", 1, default_value=(1.0,),
                                              min=0.0, max=1.0))
    adv.addParmTemplate(hou.FloatParmTemplate("root_pull", "Root pull to mesh", 1, default_value=(0.0,),
                                              min=0.0, max=1.0))
    adv.addParmTemplate(hou.FloatParmTemplate("root_reach_cm", "Root reach (cm)", 1, default_value=(0.0,),
                                              min=0.0, max=20.0))
    adv.addParmTemplate(hou.FloatParmTemplate("root_far_cm", "Floating mesh (cm)", 1,
                                              default_value=(config.ROOT_FAR_CM,), min=0.0, max=10.0))
    adv.addParmTemplate(hou.FloatParmTemplate("start_target", "Start fill", 1,
                                              default_value=(config.START_TARGET,), min=0.0, max=1.5))
    adv.addParmTemplate(hou.FloatParmTemplate("whorl_fill", "Whorl fill", 1,
                                              default_value=(config.WHORL_FILL,), min=0.0, max=10.0))
    adv.addParmTemplate(hou.FloatParmTemplate("root_converge", "Root convergence", 1,
                                              default_value=(config.ROOT_CONVERGE,), min=0.0, max=10.0))
    adv.addParmTemplate(hou.FloatParmTemplate("root_converge_start", "Root convergence at start", 1,
                                              default_value=(config.ROOT_CONVERGE_START,), min=0.0, max=10.0))
    adv.addParmTemplate(hou.FloatParmTemplate("strand_segment_cm", "Strand segment (cm)", 1, default_value=(2.0,),
                                              min=0.5, max=10.0))
    # B7' item 14: the made mesh's section (2 a flat ribbon, 8 an oval tube) and the modelled mesh for comparison
    adv.addParmTemplate(hou.MenuParmTemplate("mesh_sides", "Made mesh section", ("2", "4", "8"),
                                             ("Flat ribbon", "Box", "Oval tube"), default_value=2))
    adv.addParmTemplate(hou.ToggleParmTemplate("mesh_modelled", "Show modelled mesh", default_value=False))
    adv.addParmTemplate(hou.IntParmTemplate("strand_smooth", "Strand smoothing", 1, default_value=(8,),
                                            min=0, max=30))
    adv.addParmTemplate(hou.IntParmTemplate("measure_samples", "Measure samples", 1, default_value=(4000,),
                                            min=0, max=20000))
    adv.addParmTemplate(hou.IntParmTemplate("spine_smooth", "Spine smoothing", 1, default_value=(18,),
                                            min=0, max=50))
    adv.addParmTemplate(hou.FloatParmTemplate("rest_frame", "Rest frame", 1, default_value=(1.0,),
                                              min=-100.0, max=1000.0))
    adv.addParmTemplate(hou.IntParmTemplate("region_subdiv", "Region subdivisions", 1,
                                            default_value=(config.REGION_SUBDIV,), min=0, max=4))
    # W2C note 36: the fine scalp's subdivision. The default is Bilinear so a scene saved before opens unchanged (it
    # holds no value of the parm); a node made now gets Catmull-Clark (grooming_adapter.on_created)
    adv.addParmTemplate(hou.MenuParmTemplate("region_subdiv_method", "Region smoothing", ("bilinear", "catmullclark"),
                                             menu_labels=("Flat (Bilinear)", "Smooth (Catmull-Clark)"),
                                             default_value=0))
    adv.addParmTemplate(hou.IntParmTemplate("spine_points", "Spine segments", 1, default_value=(48,),
                                            min=3, max=100, min_is_strict=True))
    adv.addParmTemplate(hou.FloatParmTemplate("root_tolerance", "Root tolerance", 1, default_value=(0.03,),
                                              min=0.0, max=0.3))
    adv.addParmTemplate(hou.FloatParmTemplate("round_section", "Round section", 1, default_value=(0.15,),
                                              min=0.0, max=1.0))
    adv.addParmTemplate(hou.FloatParmTemplate("root_blend", "Root blend", 1, default_value=(0.05,),
                                              min=0.0, max=1.0))
    adv.addParmTemplate(hou.FloatParmTemplate("unit_cm", "Centimetres per unit", 1, default_value=(100.0,),
                                              min=0.001, max=1000.0))
    adv.addParmTemplate(hou.FloatParmTemplate("strand_width", "Strand width", 1, default_value=(0.0001,),
                                              min=0.0, max=0.01))
    _legacy = hou.FloatParmTemplate("clump_size", "Clump size", 1, default_value=(0.006,),
                                              min=0.0, max=0.1)
    _legacy.hide(True)   # v0.3: the base effects hold it; an older scene's value migrates (B1)
    adv.addParmTemplate(_legacy)
    _legacy = hou.FloatParmTemplate("frizz_amp", "Frizz amplitude", 1, default_value=(0.004,),
                                              min=0.0, max=0.05)
    _legacy.hide(True)   # v0.3: the base effects hold it; an older scene's value migrates (B1)
    adv.addParmTemplate(_legacy)
    _legacy = hou.FloatParmTemplate("frizz_freq", "Frizz frequency", 1, default_value=(8.0,),
                                              min=0.0, max=50.0)
    _legacy.hide(True)   # v0.3: the base effects hold it; an older scene's value migrates (B1)
    adv.addParmTemplate(_legacy)
    adv.addParmTemplate(hou.ToggleParmTemplate(
        "shot_deform", "Shot deform", default_value=False))
    wired = hou.IntParmTemplate("anim_wired", "Animated hair mesh wired in", 1, default_expression=(
        'strcmp(opinputpath(".", 2), "") != 0',), default_expression_language=(hou.scriptLanguage.Hscript,))
    wired.hide(True)
    adv.addParmTemplate(wired)
    # v0.2b: an animated scalp is wired into input 4 (drawn locks follow it in a shot)
    s_wired = hou.IntParmTemplate("scalp_wired", "Animated scalp wired in", 1, default_expression=(
        'strcmp(opinputpath(".", 3), "") != 0',), default_expression_language=(hou.scriptLanguage.Hscript,))
    s_wired.hide(True)
    adv.addParmTemplate(s_wired)
    active = hou.IntParmTemplate("deform_active", "Deform in use", 1, default_expression=(
        'ch("shot_deform") && ch("anim_wired")',), default_expression_language=(hou.scriptLanguage.Hscript,))
    active.hide(True)
    adv.addParmTemplate(active)
    adv.addParmTemplate(hou.FloatParmTemplate("deform_radius", "Deform radius", 1, default_value=(0.02,),
                                              min=0.0, max=1.0))
    adv.addParmTemplate(hou.ToggleParmTemplate(
        "lookup_per_piece", "Fit lookup per lock", default_value=True,
        script_callback='from apps.houdini import grooming_adapter; grooming_adapter.on_lookup_changed(kwargs["node"])',
        script_callback_language=hou.scriptLanguage.Python))
    # how much hair the per-lock cache may hold: the states an undo or redo returns to without a recook.
    # Saved with the hip; not in any lock's cache key (changing it regrows nothing)
    adv.addParmTemplate(hou.FloatParmTemplate(
        config.UNDO_CACHE_PARM, "Undo cache, GB", 1, default_value=(config.UNDO_CACHE_GB,), min=0.0, max=64.0,
        min_is_strict=True))
    adv.addParmTemplate(hou.FloatParmTemplate(
        config.UNDO_DEFORM_PARM, "Deformed undo, GB", 1, default_value=(config.UNDO_DEFORM_GB,), min=0.0, max=64.0,
        min_is_strict=True))
    ptg.append(adv)

    data = hou.StringParmTemplate(config.DATA_PARM, "Groom data", 1, tags={"editor": "1"})
    data.hide(True)
    ptg.append(data)
    # t169: the measured locks' records apart (grooming_store): an edit's undo step copies only the groom_data text
    measured = hou.StringParmTemplate(config.MEASURED_PARM, "Measured locks", 1, tags={"editor": "1"})
    measured.hide(True)
    ptg.append(measured)
    regions = hou.DataParmTemplate("regions", "Regions", 1, data_parm_type=hou.dataParmType.Geometry)
    regions.hide(True)
    ptg.append(regions)
    # the regions' local update (update_regions): region_mesh measures only these locks ("" every lock), undo off
    rm_ids = hou.StringParmTemplate("region_mesh_ids", "Locks region_mesh measures", 1)
    rm_ids.hide(True)
    ptg.append(rm_ids)
    # t169f: the split a Mesh display edit left to catch up (grooming_adapter.split_pending): {"base": the region
    # token of the split it applies to, "locks": [...]}, set in the edit's undo step, saved with the hip
    pend = hou.StringParmTemplate(config.SPLIT_PENDING_PARM, "Split to catch up", 1)
    pend.hide(True)
    ptg.append(pend)
    # v0.2a: what is painted on the density mask layers (per fine-scalp point; the layer list is in groom_data)
    masks = hou.DataParmTemplate(config.MASK_PARM, "Mask layers", 1, data_parm_type=hou.dataParmType.Geometry)
    masks.hide(True)
    ptg.append(masks)
    path = hou.StringParmTemplate("publish_path", "Publish path", 1)
    path.hide(True)
    ptg.append(path)
    mpath = hou.StringParmTemplate("publish_mesh_path", "Publish mesh path", 1)   # B7': output 2 "Mesh"
    mpath.hide(True)
    ptg.append(mpath)
    fpath = hou.StringParmTemplate("publish_rig_fbx_path", "Publish rig FBX path", 1)   # v0.4 W4: PUBLISH_RIG_FBX
    fpath.hide(True)
    ptg.append(fpath)
    cpath = hou.StringParmTemplate("cache_path", "Cache path", 1)   # v0.4 F5: CACHE_USD, one frame's file
    cpath.hide(True)
    ptg.append(cpath)
    # display state the adapter sets with undo off (set_isolate) or while publishing: never a groom edit
    iso = hou.StringParmTemplate("isolate_ids", "Isolated locks", 1)
    iso.hide(True)
    ptg.append(iso)
    drag = hou.StringParmTemplate("preview_ids", "Locks shown light while a slider drags", 1)
    drag.hide(True)
    ptg.append(drag)
    strands = hou.StringParmTemplate("strand_ids", "Locks drawn as strands", 1)
    strands.hide(True)
    ptg.append(strands)
    carried = hou.StringParmTemplate("carry_ids", "Locks a drag draws itself", 1)
    carried.hide(True)
    ptg.append(carried)
    focus = hou.StringParmTemplate("focus_ids", "Locks in focus (the others see-through)", 1)
    focus.hide(True)
    ptg.append(focus)
    # the Edit points tool's picks (points_keys.Picks JSON): set WITH undo (a pick is a step of Ctrl+Z), in no lock's
    # key and read by no inner node (a pick cooks nothing), cleared by OnLoaded
    # v0.3: the soloed effects (grooming_fx.set_solo): a view state, undo off, cleared by OnLoaded, never published
    solo = hou.StringParmTemplate("fx_solo", "Soloed effects", 1)
    solo.hide(True)
    ptg.append(solo)
    picks = hou.StringParmTemplate(config.PICKS_PARM, "Edit points picks", 1)
    picks.hide(True)
    ptg.append(picks)
    xray = hou.FloatParmTemplate("xray_opacity", "X-ray opacity per strand of locks out of focus", 1,
                                 default_value=(config.GHOST_ALPHA,), min=0.0, max=1.0)
    xray.hide(True)
    ptg.append(xray)
    others = hou.IntParmTemplate(config.OTHERS_PARM, "Locks out of focus drawn as", 1,
                                 default_value=(config.OTHERS_MODES.index(config.OTHERS_DEFAULT),), min=0,
                                 max=len(config.OTHERS_MODES) - 1)
    others.hide(True)
    ptg.append(others)
    exr = hou.ToggleParmTemplate(config.EDIT_XRAY_PARM, "Edited locks in X-ray", default_value=False)
    exr.hide(True)
    ptg.append(exr)
    # Quick shade (t166): on / off and the overlay are view state (undo off, shade cleared by OnLoaded), the look is
    # the groom's (one undo step an edit)
    shade = hou.ToggleParmTemplate(config.SHADE_PARM, "Quick shade", default_value=False)
    shade.hide(True)
    ptg.append(shade)
    overlay = hou.FloatParmTemplate(config.SHADE_OVERLAY_PARM, "Lock colour overlay", 1,
                                    default_value=(config.SHADE_OVERLAY_DEFAULT,), min=0.0, max=1.0)
    overlay.hide(True)
    ptg.append(overlay)
    for pname, (label, default, lo, hi) in config.SHADE_LOOK.items():
        if isinstance(default, tuple):
            t = hou.FloatParmTemplate(pname, label, 3, default_value=default, min=lo, max=hi,
                                      look=hou.parmLook.ColorSquare, naming_scheme=hou.parmNamingScheme.RGBA)
        else:
            t = hou.FloatParmTemplate(pname, label, 1, default_value=(default,), min=lo, max=hi)
        t.hide(True)
        ptg.append(t)
    ramp = hou.StringParmTemplate(config.SHADE_RAMP_PARM, "Hair color ramp", 1, default_value=("",))   # t191
    ramp.hide(True)
    ptg.append(ramp)
    for n in range(1, config.SHADE_SETS):   # t177: the material sets groups / locks take, -1 = the groom's value
        for key in config.SHADE_MATERIAL_KEYS:
            t = hou.FloatParmTemplate(config.shade_set_parm(key, n), "%s (set %d)" % (config.SHADE_LOOK[key][0], n), 1,
                                      default_value=(-1.0,), min=-1.0, max=1.0)
            t.hide(True)
            ptg.append(t)
    drag_f = hou.FloatParmTemplate("drag_factor", "Strand fraction of dragged locks", 1, default_value=(1.0,))
    drag_f.hide(True)
    ptg.append(drag_f)
    # unused since the Groom output; kept so scenes saved with it load without a warning
    cook_all = hou.ToggleParmTemplate("cook_all", "Cook every lock (unused)", default_value=False)
    cook_all.hide(True)
    ptg.append(cook_all)
    _apply_help(ptg)   # W1 (note 59): every parm's help from PARM_HELP
    return ptg


ON_LOADED = """from apps.houdini import grooming_adapter
grooming_adapter.on_loaded(kwargs["node"])
"""
# the node's definition changed under it (a scene that named another library, then this one took over): what
# OnLoaded does for a scene from before "Fit lookup per lock" is done here too, OnLoaded having run for the other
ON_UPDATED = """from apps.houdini import grooming_adapter
grooming_adapter.on_updated(kwargs["node"])
"""
ON_CREATED = """from apps.houdini import grooming_adapter
grooming_adapter.on_created(kwargs["node"])
"""


def _usdexport_save_path(rop) -> None:
    """Give a USD Export SOP's inner SOP Import the ROP's own file as its layer save path. Without one it warns "The
    layer imported from SOPs has no save path set" at every Publish (since the first HDA). The inner USD ROP flattens
    every layer into its file (`savestyle` flattenalllayers), so the file is byte-equal either way (t143: a box, SHA-1
    the same). The USD Export's contents are unlocked for it: they are kept in this HDA as Houdini 22 builds them.
    Ported to v0.3.x from 091's f9596e4 (t147, the user's ok through lead 077)."""
    rop.allowEditingOfContents()
    imp = rop.node("lopnet_EXPORT/sopimport1")
    imp.parm("enable_savepath").set(1)
    imp.parm("savepath").setExpression('chs("../../lopoutput")', language=hou.exprLanguage.Hscript)


def build(out_path: str = DEFAULT_OUT) -> str:
    out_path = os.path.abspath(out_path).replace("\\", "/")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    backup_dir = os.path.join(os.path.dirname(out_path), "backup")
    had_backups = set(glob.glob(os.path.join(backup_dir, "*")))
    if os.path.exists(out_path):
        hou.hda.uninstallFile(out_path)
        os.remove(out_path)

    geo = hou.node("/obj").createNode("geo", "mono_grooming_build")
    sub = geo.createNode("subnet", "mono_grooming")
    for i, label in enumerate(INPUT_LABELS):
        if sub.parm(f"label{i + 1}") is not None:     # a SOP subnet has 4; the 5th (W6) is labelled below
            sub.parm(f"label{i + 1}").set(label)
    build_network(sub)
    hda = sub.createDigitalAsset(
        name=config.HDA_TYPE, hda_file_name=out_path, description=config.HDA_LABEL,
        min_num_inputs=1, max_num_inputs=len(INPUT_LABELS), version="0.1", ignore_external_references=True,
        change_node_type=True, create_backup=False)
    # v0.4 W6: a subnet has 4 indirect inputs; the asset has len(INPUT_LABELS), so the 5th is wired here
    ins = hda.indirectInputs()
    for name, k in (("IN_SIM", 4),):
        if len(ins) > k:
            hda.node(name).setInput(0, ins[k])
    definition = hda.type().definition()
    definition.setParmTemplateGroup(_parm_templates())
    # the outputs, labelled in the DialogScript (hou has no setter for output labels)
    definition.setMaxNumOutputs(len(config.OUTPUT_LABELS))
    ds = definition.sections()["DialogScript"]
    labels = "".join(f'    outputlabel\t{i + 1}\t"{t}"\n' for i, t in enumerate(config.OUTPUT_LABELS))
    text = ds.contents()
    # inputs past the subnet's 4 (W6's "Sim guides") get their label line here too
    labels = "".join(f'    inputlabel\t{i + 1}\t"{t}"\n' for i, t in enumerate(INPUT_LABELS)
                     if f"inputlabel\t{i + 1}\t" not in text) + labels
    at = text.index("    parm {")
    ds.setContents(text[:at] + labels + "\n" + text[at:])
    # the node's own icon, embedded so it needs no icon folder (tools/fx/grooming/icons)
    # the section's name ends in .png: Houdini reads an icon section by its extension, and one without (IconImage)
    # is read as a .pic, so a PNG there drew no icon (hou.qt.Icon: 'does not exist'; SideFX's IconImage are PIC)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "mono_grooming.png"), "rb") as f:
        definition.addSection(ICON_SECTION, f.read())
    # spelled out (opdef:/<namespace>::Sop/<name>::<version>?...): hou.qt.Icon and the shelf cannot resolve 'opdef:.'
    definition.setIcon(icon_spec(definition.nodeType()))
    definition.setComment("MONO Grooming v0.1, built by tools/fx/grooming/build_hda.py")
    definition.addSection("Help", help_section())   # before the On* sections; W1 (note 59): F1 opens it; the parms' help words
    definition.addSection("OnLoaded", ON_LOADED)
    definition.setExtraFileOption("OnLoaded/IsPython", True)
    definition.addSection("OnUpdated", ON_UPDATED)
    definition.setExtraFileOption("OnUpdated/IsPython", True)
    definition.addSection("OnCreated", ON_CREATED)
    definition.setExtraFileOption("OnCreated/IsPython", True)
    definition.save(out_path, hda, create_backup=False)
    geo.destroy()

    for f in set(glob.glob(os.path.join(backup_dir, "*"))) - had_backups:
        os.remove(f)
    if os.path.isdir(backup_dir) and not os.listdir(backup_dir):
        os.rmdir(backup_dir)
    return out_path


if __name__ == "__main__":
    path = build(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT)
    print("built", path)
