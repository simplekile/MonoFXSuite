"""The effects' ramps have Houdini's interpolations:

    hython accept_effect_ramps.py <suite> <groom scene> <out_dir> [<old suite>]

<old suite>: one whose effect ramps are linear only. The scene is read, never saved over. The strands of a few locks, one
effect at a time: a ramp of each basis against hou.Ramp's values given as 250 linear points; a Clump's Profile against the
ramp Hair Clump's own parm holds; stored ramps (no basis) give the strands <old suite> gives; what an edit costs. Single
threaded processes: the loop's last bits differ from run to run otherwise. No GUI, no render."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path[:0] = [SUITE, SUITE + "/tests/houdini/grooming"]
BASES = ("constant", "linear", "catmull-rom", "monotonecubic", "bezier", "bspline", "hermite")
# no place a strand point can stand on: at a jump float rounding alone would pick the side
SHAPE = ([0.0, 0.1], [0.2137, 0.9], [0.4519, 0.3], [0.6913, 1.0], [1.0, 0.2])
CLUMP = {"size": 0.01, "tightness": 0.8}


def ramp(basis: str, unit: str = "share", span: float = 1.0) -> dict:
    """SHAPE with one basis; "mixed": a basis each."""
    pick = [BASES[i] for i in (6, 5, 0, 3, 1)] if basis == "mixed" else [basis] * 5
    return {"unit": unit, "keys": [[u * span, v] if b == "linear" else [u * span, v, b] for (u, v), b in zip(SHAPE, pick)]}


def cases(stored: bool) -> dict:
    """name -> (effect kind, its values)."""
    kinds = {
        "curl along": ("curl", lambda r: {"ramp": r}),
        "kink along": ("kink", lambda r: {"ramp": r}),
        "frizz along": ("frizz", lambda r: {"ramp": r, "params": {"amplitude": 0.01}}),
        "bend along": ("bend", lambda r: {"ramp": r}),
        "clump along": ("clump", lambda r: {"ramp": r, "params": {"levels": [CLUMP], "blend": 1.0}}),
        "curl radius": ("curl", lambda r: {"params": {"radius_ramp": r}}),
        "curl turns": ("curl", lambda r: {"params": {"turns_ramp": r}}),
        "bend stiffness": ("bend", lambda r: {"params": {"stiffness": r}})}
    if stored:
        out = {k: (kind, f(ramp("linear"))) for k, (kind, f) in kinds.items()}
        del out["clump along"]      # it did nothing up to t238
        out["kink along, cm"] = ("kink", {"ramp": ramp("linear", "cm", 18.0)})
        size = {"size": 0.01, "tightness": 0.8}
        out["profile"] = ("clump", {"params": {"levels": [dict(size, profile=ramp("linear"))]}})
        out["profile, none"] = ("clump", {"params": {"levels": [dict(size, profile=None)]}})
        return out
    return kinds


def one(result: str, what: str) -> None:
    """One suite's strands and times, in this process."""
    import hou
    import numpy as np
    import accept_lib as lib
    ga, node = lib.open_scene(SUITE, SCENE)
    first = ga.read_data(node)
    grown = [lk for lk in first.locks if not lk.excluded]
    pick = [grown[0].id, grown[len(grown) // 2].id, grown[-1].id]
    arrays, notes = {}, {}

    def strands(kind, values):
        data = ga.read_data(node)
        for e in [e for e in data.effects if e.name == "accept"]:
            data.remove_effect(e.id)
        if kind:
            data.add_effect(kind, name="accept", scope="locks", locks=pick, **values)
        ga.write_data(node, data, "accept")
        try:
            g = ga._cooked(node, "GROOM_REST")
        except hou.OperationFailed as exc:
            raise RuntimeError(f"{kind} {values}: {lib.node_errors(node)[:3]}") from exc
        P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
        ids = np.repeat(np.array(g.primIntAttribValues("lock_id")), [p.numVertices() for p in g.prims()])
        return P[np.isin(ids, pick)] * float(node.evalParm("unit_cm"))

    arrays["none"] = strands(None, {})
    if what == "stored":
        for name, (kind, values) in cases(True).items():
            arrays[name] = strands(kind, values)
    elif what == "edit":
        times = []
        for k in range(25):
            r = ramp("linear")
            r["keys"][1][1] = 0.3 + 0.02 * k
            data = ga.read_data(node)
            old = next((e for e in data.effects if e.name == "accept"), None)
            if old is None:
                data.add_effect("kink", name="accept", scope="locks", locks=pick[:1], ramp=r)
            else:
                data.set_effect(old.id, ramp=r)
            t = time.perf_counter()
            ga.write_data(node, data, "edit")
            node.geometry(0)
            times.append(time.perf_counter() - t)
        notes["edit"] = sorted(times[3:])[11]
    else:
        from tools.fx.grooming import ramp_curve
        null = hou.node("/obj").createNode("null", "accept_ramp")
        null.addSpareParmTuple(hou.RampParmTemplate("rmp", "Ramp", hou.rampParmType.Float))

        def real(keys):
            null.parm("rmp").set(len(keys))
            for i, k in enumerate(keys, 1):
                for field, v in (("pos", k[0]), ("value", k[1]), ("interp", BASES_OF.index(ramp_curve.basis_of(k)))):
                    null.parm(f"rmp{i}{field}").set(v)
            return null.parm("rmp").evalAsRamp().lookup
        BASES_OF = list(ramp_curve.BASES)

        def fine(basis, unit="share", span=1.0):
            at = real(ramp(basis)["keys"])
            peak = max(ramp_curve.samples(ramp(basis)["keys"]), key=lambda k: k[1])[0]   # the densest turns set Curl's points
            us = sorted({i / 200 for i in range(201)} | {peak} | {u for u, _v in SHAPE})
            for a, b in list(zip(us, us[1:])):      # a jump: where hou.Ramp itself jumps (it holds positions as float32)
                if abs(at(b) - at(a)) > 0.02:
                    while b - a > 2e-7:
                        m = (a + b) / 2
                        a, b = (m, b) if abs(at(m) - at(a)) < abs(at(b) - at(m)) else (a, m)
                    us += [a, b] if abs(at(b) - at(a)) > 0.01 else []       # a steep piece is no jump
            us = sorted(set(us))
            assert len(us) <= ramp_curve.KEYS_MAX, len(us)      # more is no ramp at all
            return {"unit": unit, "keys": [[u * span, at(u)] for u in us]}
        kinds = cases(False)
        for name, (kind, f) in kinds.items():
            arrays[f"{name}, no ramp"] = strands(kind, f(None))
        for basis in (*BASES, "mixed"):
            for name in kinds if basis in ("bspline", "mixed") else ("kink along", "curl radius"):
                kind, f = kinds[name]
                arrays[f"{name}, {basis}"] = strands(kind, f(ramp(basis)))
                arrays[f"{name}, {basis} =hou"] = strands(kind, f(fine(basis)))
        arrays["kink along, mixed, cm"] = strands("kink", {"ramp": ramp("mixed", "cm", 18.0)})
        arrays["kink along, mixed, cm =hou"] = strands("kink", {"ramp": fine("mixed", "cm", 18.0)})
        # a Profile as the points that go to Hair Clump's ramp parm, in a ramp parm
        from tools.fx.grooming import effects_net
        size, off = CLUMP, {}
        flat = strands("clump", {"params": {"levels": [dict(size, profile=ramp("linear"))]}})
        three = [[0.0, 0.2], [0.4, 0.9], [1.0, 0.1]]
        for basis in (*BASES, "mixed"):
            for label, keys in (("3 points", [[u, v, basis if basis != "mixed" else b] for (u, v), b in
                                              zip(three, ("monotonecubic", "bspline", "linear"))]),
                                ("5 points", ramp(basis)["keys"])):
                got = strands("clump", {"params": {"levels": [dict(size, profile={"unit": "share", "keys": keys})]}})
                at, flatkeys = real(keys), []
                effects_net._profile({"keys": keys}, flatkeys)
                parm = real([[flatkeys[i], flatkeys[i + 1], BASES_OF[int(flatkeys[i + 2])]] for i in range(0, len(flatkeys), 3)])
                off[f"{basis}, {label}"] = [max(abs(parm(i / 200) - at(i / 200)) for i in range(201)),
                                            float(np.abs(got - flat).max())]
        notes["profile"] = off
        default = [[0.0, 1.0, "bspline"], [0.14254385232925415, 0.48605579137802124, "bspline"],
                   [0.5679824352264404, 0.11952191591262817, "bspline"], [1.0, 0.0, "bspline"]]
        arrays["default profile"] = strands("clump", {"params": {"levels": [dict(size, profile=None)]}})
        arrays["default profile =hou"] = strands("clump", {"params": {"levels": [dict(
            size, profile={"unit": "share", "keys": default})]}})
    np.savez(result + ".npz", **arrays)
    with open(result + ".json", "w", encoding="utf-8") as fh:
        json.dump(notes, fh)


def main() -> None:
    import numpy as np
    import accept_lib as lib
    os.makedirs(OUT, exist_ok=True)
    C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE})
    old = sys.argv[4].replace("\\", "/") if len(sys.argv) > 4 else None

    def run(suite, tag, what, threads):
        env = dict(os.environ, SUITE=suite, HOUDINI_PATH=suite + ";&", HOUDINI_MAXTHREADS=threads,
                   PYTHONPATH=f"{suite};{suite}/packages/monofx_pipeline_common/src")
        out = f"{OUT}/{tag}"
        p = subprocess.run([sys.executable if "hython" in sys.executable.lower() else os.environ["HFS"] + "/bin/hython.exe",
                            os.path.abspath(__file__), suite, SCENE, out, "--one", what], env=env, cwd=suite,
                           capture_output=True, text=True, errors="replace")
        if not os.path.isfile(out + ".json"):
            raise RuntimeError(f"{tag}: {p.stdout[-1500:]} {p.stderr[-1500:]}")
        return dict(np.load(out + ".npz")), json.load(open(out + ".json", encoding="utf-8"))

    def far(a, b) -> float:
        return float(np.abs(a - b).max()) if a.shape == b.shape else float("inf")

    new, notes = run(SUITE, "curves", "curves", "1")
    # against the same effect WITHOUT the ramp: against no effect at all a ramp nothing reads passed (Clump's, t238)
    rows = {k: [far(new[k], new[k + " =hou"]), far(new[k], new.get(k.split(", ")[0] + ", no ramp", new["none"]))]
            for k in new if k + " =hou" in new}
    C.add("the strands take hou.Ramp's curve, every effect and basis (cm: off it, what the ramp moves)",
          all(a <= 0.003 and b > 0.01 for a, b in rows.values()), rows, 0.003)
    prof = notes["profile"]
    C.add("the points a Profile gives Hair Clump's ramp parm are its curve (value off it, cm off the linear one's strands)",
          all(v[0] <= 1e-4 for v in prof.values()), prof, 1e-4)
    if old:
        a, b, a2 = (run(s, t, "stored", "1")[0] for s, t in ((old, "old"), (SUITE, "new"), (old, "old_again")))
        C.add("stored ramps, no basis: the strands of the suite before",
              all(far(a[k], b[k]) <= max(far(a[k], a2[k]), 0.0) for k in a),
              {k: [far(a[k], b[k]), far(a[k], a2[k])] for k in a}, "the old suite against itself")
        cost = {"old": [], "new": []}
        for i in range(3):
            for tag, s in (("old", old), ("new", SUITE)):
                cost[tag].append(run(s, f"edit_{tag}_{i}", "edit", "0")[1]["edit"])
        C.add("an edit of a ramp costs no more", min(cost["new"]) <= 1.1 * min(cost["old"]), cost, "1.1 x")
    C.write(done=True)
    print(json.dumps([[c["item"], c["pass"], c["value"]] for c in C.items], indent=1), flush=True)


if "--one" in sys.argv:
    one(OUT, sys.argv[sys.argv.index("--one") + 1])
else:
    main()
