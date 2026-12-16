"""What picking a lock costs, headless (t236 follow-up 159): the node's cook after a change of focus / strands, and
the panel's part of a pick offscreen. A measurement, not a check: nothing passes or fails.

    hython measure_pick.py <suite> <groom scene copy> <out_dir> [node|panel|profile] ...

The scene is read, never saved. Writes <out_dir>/pick_<part>.json and prints tables. Run one part a process for
clean numbers. The panel part needs QT_QPA_PLATFORM=offscreen, QT_QPA_FONTDIR and an APPDATA of its own (the panel
saves its prefs there). The viewport's upload and draw are not in any number here."""
from __future__ import annotations

import collections
import cProfile
import json
import os
import pstats
import statistics
import sys
import time

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
PARTS = sys.argv[4:] or ["node", "panel"]
sys.path[:0] = [SUITE, SUITE + "/packages/monofx_pipeline_common/src", SUITE + "/tests/houdini/grooming"]

import hou  # noqa: E402

import accept_lib as lib  # noqa: E402

ga, node = lib.open_scene(SUITE, SCENE)
os.makedirs(OUT, exist_ok=True)
clock = time.perf_counter
N = 7


def med(v):
    return round(statistics.median(v), 1) if v else None


node.parm("shot_deform").set(0)
node.parm("shade").set(0)
ga.set_display(node, "hair", "lock")
data = ga.read_data(node)
SHOWN = [lk for lk in data.locks if data.shown(lk.id) and not lk.excluded]
STEP = max(1, len(SHOWN) // (N + 1))
A = [SHOWN[i * STEP].id for i in range(N)]                  # seven locks spread over the groom
B = [SHOWN[i * STEP + 1].id for i in range(N)]              # their neighbours in the list
FIVE = [[SHOWN[(i * STEP + k) % len(SHOWN)].id for k in range(5)] for i in range(N)]
GROUPS = sorted(((g.id, [lk.id for lk in SHOWN if lk.group == g.id]) for g in data.groups),
                key=lambda x: len(x[1]))
GROUPS = [g for g in GROUPS if g[1]]
GROUP = GROUPS[len(GROUPS) // 2][1]                          # the median group by size


def view(locks, strands=None):
    """What the panel's `_sync_viewport` writes for this selection (locks None: the whole groom as it renders)."""
    ga.set_focus(node, locks)
    ga.set_strands(node, strands if strands is not None else (locks or ga.STRANDS_ALL))


def mode(name, level="Medium"):
    ga.set_others_mode(node, name)
    ga.set_xray_opacity(node, ga.config.XRAY_LEVELS[level])


# ---------------------------------------------------------------- what hair_packed does, timed apart
SPENT, CALLS = collections.defaultdict(float), collections.Counter()
EMBEDDED: dict = {}      # {lock id: (id of the geometry embedded, unpacked or not)} of the last cook
NOW: dict = {}


def wrap(owner, name, label, after=None):
    fn = getattr(owner, name)

    def run(*a, **k):
        t = clock()
        out = fn(*a, **k)
        SPENT[label] += clock() - t
        CALLS[label] += 1
        if after:
            after(out, a, k)
        return out

    setattr(owner, name, run)


def _owner(name):
    for cls in (hou.PackedGeometry, hou.PackedPrim, hou.Prim):
        if name in cls.__dict__:
            return cls
    raise AttributeError(name)


def instrument():
    lock_of = {}

    def embedded(_out, a, _k):
        NOW[len(NOW)] = (id(a[1]), a[1].intrinsicValue("pointcount"))

    def merged(_out, a, _k):
        CALLS["points merged"] += a[1].intrinsicValue("pointcount")

    def copied(out, a, _k):
        CALLS["points copied"] += a[0].intrinsicValue("pointcount")

    wrap(ga, "_display_copy", "copy a lock's strands (_display_copy)", copied)
    wrap(hou.Geometry, "merge", "merge (into a copy or into the output)", merged)
    wrap(hou.Geometry, "addAttrib", "addAttrib (Cd / Alpha default)")
    wrap(hou.Geometry, "freeze", "freeze the copy")
    wrap(hou.Geometry, "createPacked", "createPacked")
    wrap(_owner("setEmbeddedGeometry"), "setEmbeddedGeometry", "setEmbeddedGeometry", embedded)
    wrap(ga.LockCache, "get", "cache get")
    wrap(ga.LockCache, "keep_only", "cache keep_only (drops old copies)")
    wrap(ga.LockCache, "put_derived", "cache put_derived (+ trim)")
    wrap(ga, "_outline_fragments", "outline fragments")
    wrap(ga, "cook_hair_packed", "cook_hair_packed, all of it")


PERF = hou.PerfMonRecordOptions(cook_stats=True, solve_stats=False, draw_stats=False, gpu_draw_stats=False,
                                viewport_stats=False, script_stats=False, render_stats=False, thread_stats=False,
                                frame_stats=False, memory_stats=False, errors=False)
CSV = f"{OUT}/perf_tmp.csv"


def node_times(prof) -> dict:
    """{child of the HDA: ms it cooked, its own inside included, its inputs not}."""
    prof.exportAsCSV(CSV)
    top, out = node.path() + "/", {}
    with open(CSV, encoding="utf-8") as fh:
        for line in fh:
            cells = [c.strip() for c in line.split(",")]
            if cells[0].startswith(top) and "/" not in cells[0][len(top):]:
                out[cells[0][len(top):]] = float(cells[1])
    return out


def cook() -> dict:
    """One cook of the display output, as the viewport would: ms, what cooked, hair_packed's parts."""
    SPENT.clear()
    CALLS.clear()
    NOW.clear()
    prof = hou.perfMon.startProfile("pick", PERF)
    t = clock()
    node.cook()
    ms = 1000 * (clock() - t)
    prof.stop()
    ran = node_times(prof)
    out = {"ms": ms, "nodes": ran, "parts": {k: 1000 * v for k, v in SPENT.items()},
           "calls": {k: v for k, v in CALLS.items()}}
    if NOW:
        old = dict(EMBEDDED)
        EMBEDDED.clear()
        EMBEDDED.update(NOW)
        changed = [k for k, v in NOW.items() if old.get(k, (None,))[0] != v[0]]
        out.update(prims_rebuilt=len(NOW), prims_changed=len(changed),
                   points_in_changed=sum(NOW[k][1] for k in changed))
    g = node.geometry()
    out["points_unpacked"] = g.intrinsicValue("pointcount") - g.countPrimType(hou.primType.PackedGeometry)
    return out


def drop_copies():
    """Every lock's display copies out of the cache: the next pick is the session's first."""
    cache, sid = ga.hair_cache(), node.sessionId()
    for slot in [s for s in list(cache._d) if s[0] == sid and str(s[2]).endswith("#cd")]:
        cache.drop(*slot)


def case(rows, label, before, after, n=N, fresh=False):
    """`before(i)` sets the start state (cooked, not timed), `after(i)` the state that is timed."""
    got = []
    for i in [0] + list(range(n)):                      # the first is the warm-up
        before(i)
        if fresh:
            drop_copies()
        cook()
        after(i)
        got.append(cook())
    got = got[1:]
    row = {"case": label, "n": n, "ms": med([g["ms"] for g in got]),
           "min": round(min(g["ms"] for g in got), 1), "max": round(max(g["ms"] for g in got), 1)}
    for key in ("nodes", "parts", "calls"):
        names = sorted({k for g in got for k in g[key]})
        row[key] = {k: med([g[key].get(k, 0) for g in got]) for k in names}
    for key in ("prims_rebuilt", "prims_changed", "points_in_changed", "points_unpacked"):
        row[key] = med([g.get(key, 0) for g in got])
    rows.append(row)
    top = sorted(row["nodes"].items(), key=lambda x: -x[1])[:5]
    print(f"{label:52s} {row['ms']:8.1f} ms [{row['min']}-{row['max']}]  changed {row['prims_changed']}/"
          f"{row['prims_rebuilt']}  copies {row['calls'].get('copy a lock' + chr(39) + 's strands (_display_copy)', 0)}"
          f"  " + ", ".join(f"{k} {v:.0f}" for k, v in top), flush=True)
    return row


def save(name, obj):
    with open(f"{OUT}/pick_{name}.json", "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, default=str)


def run_node():
    instrument()
    mode("As displayed")
    view(None)
    cook()
    rows = []
    print(f"{len(data.locks)} locks, {len(SHOWN)} shown; A {A}; group of {len(GROUP)}", flush=True)
    case(rows, "As displayed: first pick of the session (no copies)", lambda i: view(None), lambda i: view([A[i % N]]),
         fresh=True)
    case(rows, "As displayed: none -> 1 (picked before)", lambda i: view(None), lambda i: view([A[i % N]]))
    case(rows, "As displayed: A -> B", lambda i: view([A[i % N]]), lambda i: view([B[i % N]]))
    case(rows, "As displayed: A -> B -> A (back to a lock)", lambda i: (view([A[i % N]]), cook(), view([B[i % N]])),
         lambda i: view([A[i % N]]))
    case(rows, "As displayed: 1 -> 5 locks", lambda i: view([A[i % N]]), lambda i: view(FIVE[i % N]))
    case(rows, "As displayed: 3 -> 3 other locks", lambda i: view(FIVE[i % N][:3]), lambda i: view(FIVE[(i + 1) % N][:3]))
    case(rows, f"As displayed: 1 -> group of {len(GROUP)}", lambda i: view([A[i % N]]), lambda i: view(GROUP))
    case(rows, "As displayed: 1 -> none", lambda i: view([A[i % N]]), lambda i: view(None))
    case(rows, "X-ray off (1 picked, whole groom)", lambda i: view([A[i % N]]), lambda i: view(None))
    case(rows, "X-ray on again (1 picked)", lambda i: view(None), lambda i: view([A[i % N]]))
    case(rows, "X-ray level Medium -> Strong (1 picked)", lambda i: (mode("As displayed"), view([A[i % N]])),
         lambda i: mode("As displayed", "Strong"))
    mode("As displayed")
    case(rows, "All strands on (1 in focus)", lambda i: view([A[i % N]]),
         lambda i: view([A[i % N]], ga.STRANDS_ALL))
    case(rows, "All strands off (1 in focus)", lambda i: view([A[i % N]], ga.STRANDS_ALL), lambda i: view([A[i % N]]))
    case(rows, "All strands: A -> B", lambda i: view([A[i % N]], ga.STRANDS_ALL),
         lambda i: view([B[i % N]], ga.STRANDS_ALL))
    for m in ga.config.OTHERS_MODES:
        mode(m)
        view(None)
        cook()
        case(rows, f"{m}: none -> 1", lambda i: view(None), lambda i: view([A[i % N]]))
        case(rows, f"{m}: A -> B", lambda i: view([A[i % N]]), lambda i: view([B[i % N]]))
    mode("As displayed")
    # no coloured copy either (a fresh session, a colour change): what every lock's first display costs
    case(rows, "cold: no display copies, 3 in focus", lambda i: (drop_copies(), view(None)),
         lambda i: (drop_copies(), view(FIVE[i % N][:3])), n=N)
    for r in rows:
        if r["ms"] > 15:
            print(r["case"], "| parts", {k: v for k, v in r["parts"].items() if v >= 0.5},
                  "| calls", {k: v for k, v in r["calls"].items() if k.startswith(("points", "merge", "copy"))},
                  "| unpacked points", r["points_unpacked"])
    save("node", {"rows": rows, "locks": len(data.locks), "shown": len(SHOWN), "group": len(GROUP)})


def run_profile():
    """cProfile of the two heaviest picks, the user's mode."""
    mode("As displayed")
    out = {}
    for label, start, end in (("none -> 1", lambda i: view(None), lambda i: view([A[i]])),
                              ("A -> B", lambda i: view([A[i]]), lambda i: view([B[i]]))):
        pr = cProfile.Profile()
        for i in range(N):
            start(i)
            node.cook()
            end(i)
            pr.enable()
            node.cook()
            pr.disable()
        st = pstats.Stats(pr)
        rows = [{"fn": f"{os.path.basename(f)}:{line} {name}", "calls": nc / N, "self_ms": 1000 * tt / N,
                 "cum_ms": 1000 * ct / N} for (f, line, name), (_cc, nc, tt, ct, _c) in st.stats.items()]
        rows.sort(key=lambda r: -r["self_ms"])
        out[label] = rows[:20]
        print(f"--- cProfile {label} (mean of {N} picks, self ms)")
        for r in rows[:14]:
            print(f"{r['self_ms']:8.1f} {r['cum_ms']:8.1f} {r['calls']:7.0f}  {r['fn']}")
    save("profile", out)


# ---------------------------------------------------------------- the panel
def run_panel():
    from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from tools.fx.grooming import controller as ctl
    from tools.fx.grooming import points_keys as pk

    mode("As displayed")
    view(None)
    node.cook()
    ui, c = ctl.create_panel(ga, node)
    ui._timer.stop()
    ui.resize(1100, 900)
    ui.show()

    def settle():
        for _ in range(4):
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()

    settle()
    c.set_xray(ga.config.XRAY_LEVELS["Medium"]) if hasattr(c, "set_xray") else None

    stack: list = []

    def part(owner, name, label=None):
        """Self time of a call (what its own timed children take is taken off), so the parts add up."""
        fn = getattr(owner, name, None)
        if fn is None:
            return
        label = label or name

        def run(*a, **k):
            t = clock()
            stack.append(0.0)
            try:
                return fn(*a, **k)
            finally:
                kids = stack.pop()
                all_ = clock() - t
                SPENT[label] += all_ - kids
                CALLS[label] += 1
                if stack:
                    stack[-1] += all_

        setattr(owner, name, run)

    for n in ("data", "properties", "show_effects", "_sync_viewport", "spine_follow", "show_tools", "tool_strip",
              "refresh", "tree_rows", "poll_spine", "_follow_picks", "_show_tool_change"):
        part(c, n, "controller." + n)
    for n in ("show_properties", "show_effects", "show_tools", "show_tree", "set_selection", "set_busy",
              "_settle_props", "show_guides"):
        part(c.view, n, "ui." + n)
    for n in ("lock_infos", "set_focus", "set_strands", "cook_display", "lock_handles", "picks", "set_picks"):
        part(ga, n, "adapter." + n)

    def tag():
        ws = app.allWidgets()
        for w in ws:
            w.setProperty("mx_seen", True)
        return len(ws)

    def widgets(before):
        ws = app.allWidgets()
        made = sum(1 for w in ws if not w.property("mx_seen"))
        return made, before - (len(ws) - made)

    def sample(act):
        before = tag()
        SPENT.clear()
        CALLS.clear()
        t = clock()
        act()
        ms = 1000 * (clock() - t)
        t = clock()
        app.processEvents()
        ui.grab()                                   # the layout and paint the next frame would do, whole panel
        paint = 1000 * (clock() - t)
        parts = {k: 1000 * v for k, v in SPENT.items()}
        calls = dict(CALLS)
        settle()
        made, gone = widgets(before)
        return {"ms": ms, "paint": paint, "parts": parts, "calls": calls, "made": made, "destroyed": gone}

    def summary(label, got):
        row = {"case": label, "ms": med([g["ms"] for g in got]), "min": round(min(g["ms"] for g in got), 1),
               "max": round(max(g["ms"] for g in got), 1), "paint_ms": med([g["paint"] for g in got]),
               "made": med([g["made"] for g in got]), "destroyed": med([g["destroyed"] for g in got])}
        for key in ("parts", "calls"):
            names = sorted({k for g in got for k in g[key]})
            row[key] = {k: med([g[key].get(k, 0) for g in got]) for k in names}
        top = sorted(row["parts"].items(), key=lambda x: -x[1])[:7]
        print(f"{label:44s} {row['ms']:7.1f} ms [{row['min']}-{row['max']}] paint {row['paint_ms']:.0f}  widgets +"
              f"{row['made']:.0f} -{row['destroyed']:.0f}  " + ", ".join(f"{k} {v:.0f}" for k, v in top), flush=True)
        return row

    def click(lid):
        """A click on the lock's row, the real path (selection signal -> controller.select)."""
        item = ui._rows[(ctl.SEL_LOCKS, lid)]
        tree = ui._tree
        p = item.parent()
        while p is not None:
            p.setExpanded(True)
            p = p.parent()
        tree.scrollToItem(item)
        app.processEvents()
        r = tree.visualItemRect(item)
        at = QPoint(tree.header().sectionViewportPosition(1) + 40, r.center().y())
        return lambda: QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)

    rows = []
    widget_count = len(app.allWidgets())
    print(f"panel 1100 px, {widget_count} widgets alive", flush=True)
    for tab in ("settings", "effects", "shading"):
        c.select(ctl.SEL_LOCKS, (A[0],))
        settle()
        ui.set_props_tab(tab)
        settle()
        for i in range(2):
            click(B[i])()
            settle()
        got = []
        for i in range(N):
            act = click(A[i])
            got.append(sample(act))
            if c.selection != (ctl.SEL_LOCKS, (A[i],)):
                print("  WARNING: the click did not select", A[i], c.selection)
        rows.append(summary(f"list click, {tab} tab (A -> other lock)", got))
    ui.set_props_tab("settings")
    got = []
    for i in range(N):
        click(A[i])()
        settle()
        got.append(sample(click(A[i])))
    rows.append(summary("list click on the picked lock again", got))

    # the viewport's pick in Edit points (the state writes the picks and the view; the panel follows on its poll)
    c.tool = pk.TOOL_POINTS
    viewport_cook = []

    def state_pick(lid):
        ga.set_picks(node, pk.Picks([lid]))
        view([lid])

    for i in [0] + list(range(N)):
        state_pick(B[i % N])
        c._tool_dirty = True
        c.poll_spine()
        settle()
        state_pick(A[i % N])
        t = clock()
        node.cook()
        viewport_cook.append(1000 * (clock() - t))
        c._tool_dirty = True
        got.append(sample(c.poll_spine))
    rows.append(summary("viewport pick: the panel's poll after it", got[-N:]))
    print("  the viewport's cook before that poll: median", med(viewport_cook[1:]), "ms")

    c.tool = pk.TOOL_SELECT
    c.select(ctl.SEL_LOCKS, (A[0],))
    settle()
    c.poll()
    settle()
    got = [sample(c.poll) for _ in range(N)]
    rows.append(summary("idle poll, nothing changed (every 400 ms)", got))

    # controller.properties alone, under cProfile (the list click's biggest part)
    pr = cProfile.Profile()
    took = []
    for i in range(N):
        c.selection = (ctl.SEL_LOCKS, (A[i],))
        d = c.data()
        t = clock()
        c.properties(d)
        took.append(1000 * (clock() - t))
        pr.enable()
        c.properties(d)
        pr.disable()
    st = pstats.Stats(pr)
    pp = [{"fn": f"{os.path.basename(f)}:{line} {name}", "calls": nc / N, "self_ms": 1000 * tt / N,
           "cum_ms": 1000 * ct / N} for (f, line, name), (_cc, nc, tt, ct, _c) in st.stats.items()]
    print("--- controller.properties of one lock: median", med(took), "ms; cProfile by cumulative / self ms")
    for key in ("cum_ms", "self_ms"):
        for r in sorted(pp, key=lambda r: -r[key])[:14]:
            print(f"{r['self_ms']:8.1f} {r['cum_ms']:8.1f} {r['calls']:8.0f}  {r['fn']}")
    # one list pick under cProfile
    pr = cProfile.Profile()
    for i in range(N):
        act = click(A[i])
        pr.enable()
        act()
        pr.disable()
        settle()
    st = pstats.Stats(pr)
    prof = [{"fn": f"{os.path.basename(f)}:{line} {name}", "calls": nc / N, "self_ms": 1000 * tt / N,
             "cum_ms": 1000 * ct / N} for (f, line, name), (_cc, nc, tt, ct, _c) in st.stats.items()]
    prof.sort(key=lambda r: -r["self_ms"])
    print("--- cProfile of a list click (mean, self ms)")
    for r in prof[:16]:
        print(f"{r['self_ms']:8.1f} {r['cum_ms']:8.1f} {r['calls']:7.0f}  {r['fn']}")
    save("panel", {"rows": rows, "widgets": widget_count, "profile": prof[:30],
                   "viewport_cook_ms": med(viewport_cook[1:])})


t0 = clock()
node.cook()
ga.set_display(node, "hair", "lock")
print(f"first cook {clock() - t0:.1f} s; output 0: {node.geometry().intrinsicValue('pointcount')} points unpacked",
      flush=True)
for name in PARTS:
    {"node": run_node, "panel": run_panel, "profile": run_profile}[name]()
print("done")
sys.stdout.flush()
