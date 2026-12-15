"""v0.3 acceptance (accept_v03.py), done-when items 3, 5 and 9 through grooming-check (qc_metrics.py, B4).

usage: hython accept_v03_check.py <suite> <scene.hiplc> <out.json> stack <work dir> <ref.usd>
       hython accept_v03_check.py <suite> <scene.hiplc> <out.json> section
       hython accept_v03_check.py <suite> <scene.hiplc> <out.json> curl_all

stack    the Helen check scene the skill's way (t17_make: <scene> is t13's sh020 scene, every parm reverted, fresh Detect
         and Split), one of each effect on its own lock (a star Section with Override mesh, Clump 2 levels, Length 0.8,
         Frizz 0.5, Curl, Kink, Bend, and a Curl with a cm ramp), saved as <work dir>/helen_b5_stack.hiplc. Then
         qc_metrics.py in full on it (a process of its own, against <ref.usd>): the v0.2b checks on the base groom and
         every effect's own; then each planted fault (the data changed on its way into the node, so the network does
         other than the data the check reads) through qc_metrics.effect_report: each must fail.
curl_all Helen fresh (<scene> is helen_v01, made fresh here), Curl r 0.5 cm on EVERY lock at 0.05 / 0.08 / 0.12 / 0.16 /
         0.25 / 0.4 turns/cm (t113 blocker 1: the default Curl flung strands ~19 cm on 16 locks, unseen while Curl was
         only tried on a few locks): the Curl's own metrics (qc_metrics, every 8th strand, worst lock), the leak (every
         strand), roots unmoved (within 0.01 cm), and per lock the p95 of a strand's largest move against 4x the radius.
section  Helen edited (a drawn lock, drawn_01; hair_back_05 and hair_bang_11 with Override mesh): each preset, a drawn
         outline (S4's) and keys ellipse -> flat box, Section measured by qc_metrics (stack up to Section, each point
         at its own u against the made mesh's rings): outside, bare cells, ring, per lock.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import sys
import time
import traceback

SUITE, SCENE, OUT, MODE = (a.replace("\\", "/") for a in sys.argv[1:5])
ARGS = [a.replace("\\", "/") for a in sys.argv[5:]]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402

import accept_lib as alib  # noqa: E402

# B5_QC: another qc_metrics.py (checking a build of the network with this checkout's grooming-check)
QC = os.environ.get("B5_QC") or SUITE + "/.claude/skills/grooming-check/scripts/qc_metrics.py"
spec = importlib.util.spec_from_file_location("qc_metrics_b5", QC)
Q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(Q)
R: dict = {"suite": SUITE, "scene": SCENE, "mode": MODE}
STAR = {"shape": "star", "points": 5, "inner": 0.45}
# S4's hand-drawn outline (t105 s4lib.DRAWN): flat on one side, a bulge with a dent, star-shaped from the centre
DRAWN = [[1.00, -0.10], [0.92, 0.22], [0.70, 0.48], [0.38, 0.62], [0.12, 0.42], [-0.10, 0.66], [-0.45, 0.74],
         [-0.78, 0.52], [-0.98, 0.12], [-0.96, -0.22], [-0.70, -0.38], [-0.30, -0.44], [0.10, -0.46],
         [0.50, -0.46], [0.82, -0.36]]
# length: 85 strands (hair_bang_10 has 9, under EFFECT_MIN_STRANDS: never judged)
LOCKS = {"section": "hair_back_05", "length": "hair_bang_07", "frizz": "hair_bang_11", "curl": "hair_back_03",
         "kink": "hair_base_03", "bend": "hair_back_07", "curl_ramp": "hair_back_09"}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


def log(*a):
    print(*a, flush=True)


def lock_id(d, name):
    return next(lk.id for lk in d.locks if lk.name == name)


def build(d) -> dict:
    """The acceptance stack on groom data `d` (in place); {kind: effect id}."""
    ids = {e.kind: e.id for e in d.effects if e.base}
    # schema 20: a new groom has no effects. Blend 0.2: the Clump every groom had, which the v0.2b limits are for
    # (a Clump the artist adds starts at 1)
    ids["clump"] = d.put_effect("clump", ("all",), params={"blend": 0.2})[0].id
    d.lock(lock_id(d, LOCKS["section"])).overrides["section"] = {"keys": [dict(STAR, u=0.0)], "override_mesh": True}
    lv = d.effect(ids["clump"]).params["levels"]
    d.set_effect(ids["clump"], params={"levels": [dict(lv[0]), {"size": lv[0]["size"] / 2, "tightness": 0.5,
                                                                "profile": None}]})
    ids["length"] = d.put_effect("length", ("locks", (lock_id(d, LOCKS["length"]),)), params={"value": 0.8})[0].id
    ids["frizz"] = d.put_effect("frizz", ("locks", (lock_id(d, LOCKS["frizz"]),)), params={"value": 0.5})[0].id
    ids["curl"] = d.add_effect("curl", scope="locks", locks=[lock_id(d, LOCKS["curl"])],
                               params={"radius_cm": 0.5, "turns_per_cm": 0.16}).id
    # Kink at a frequency its crossings can be judged at on Helen's 0.74 cm segments (4+ points a period)
    ids["kink"] = d.add_effect("kink", scope="locks", locks=[lock_id(d, LOCKS["kink"])],
                               params={"amplitude_cm": 0.25, "frequency_x": 0.25, "frequency_y": 0.3}).id
    ids["bend"] = d.add_effect("bend", scope="locks", locks=[lock_id(d, LOCKS["bend"])],
                               params={"angle_deg": 30.0, "axis": "down", "start": 0.3}).id
    # a ramp along the strand (cm: none over the first 5 cm, full from 8 cm): judged with the ramp, leak where it is 0
    ids["curl_ramp"] = d.add_effect("curl", scope="locks", locks=[lock_id(d, LOCKS["curl_ramp"])],
                                    params={"radius_cm": 0.4, "turns_per_cm": 0.16},
                                    ramp={"unit": "cm", "keys": [[0.0, 0.0], [5.0, 0.0], [8.0, 1.0]]}).id
    return ids


def make_check_scene(work: str) -> str:
    """t17_make.py's check scene (sh020's t13 scene, every parm reverted, fresh Detect and Split), with the stack."""
    ga, node = alib.open_scene(SUITE, SCENE)
    for p in node.parms():
        if p.name() not in ("groom_data", "regions") and not p.isLocked():
            try:
                p.revertToDefaults()
            except hou.Error:
                pass
    node.parm("groom_data").set("")
    node.parm("regions").set(None)
    ga.write_data(node, ga.model.GroomData(asset="char_Helen"), "fresh")
    ga.detect(node)
    ga.split_regions(node)
    ga.set_display(node, "hair", "lock")
    hou.setFrame(0)
    node.cook(force=True)
    d = ga.read_data(node)
    R["ids"] = build(d)
    ga.write_data(node, d, "b5 stack")
    node.cook(force=True)
    R["build_errors"] = alib.node_errors(node)[:6]
    os.makedirs(work, exist_ok=True)
    path = f"{work}/helen_b5_stack.hiplc"
    hou.hipFile.save(path)
    return path


def run_stack():
    work, ref = ARGS[0], ARGS[1]
    hip = make_check_scene(work)
    R["stack_hip"] = hip
    save()
    # the full check in its own process, as an artist runs it
    hython = os.path.join(hou.expandString("$HFS"), "bin", "hython.exe" if os.name == "nt" else "hython")
    qc_out = f"{work}/qc_clean"
    t = time.perf_counter()
    p = subprocess.run([hython, QC, SUITE, hip, qc_out, "--ref", ref], capture_output=True, text=True, timeout=3600,
                       env=dict(os.environ))
    R["qc_clean_s"] = round(time.perf_counter() - t, 1)
    rep = json.load(open(f"{qc_out}/qc_report.json", encoding="utf-8"))
    R["qc_clean"] = {"passed": rep["passed"], "stack": rep.get("stack"),
                     "v02b_failed": [c["check"] for c in rep["checks"] if not c["pass"] and "judged" not in c],
                     "v02b_failed_values": {c["check"]: c.get("value") for c in rep["checks"]
                                            if not c["pass"] and "judged" not in c},
                     "v02b_count": sum(1 for c in rep["checks"] if "judged" not in c),
                     "effect_checks": [{k: c.get(k) for k in ("check", "value", "limit", "pass", "judged")}
                                       for c in rep.get("effect_checks", [])],
                     "returncode": p.returncode}
    ref_summary = rep.get("ref")
    save()
    log("qc_clean", R["qc_clean"]["passed"], R["qc_clean"]["v02b_failed"])
    # the planted faults, in this process, on the saved stack scene
    ga, node = alib.open_scene(SUITE, hip)
    hou.setFrame(0)
    unit = float(node.evalParm("unit_cm"))
    net = node.parent()
    hair = net.createNode("object_merge", "b5_hair")
    hair.parm("objpath1").set(node.path() + ("/groom_cache" if node.node("groom_cache") is not None else "/GROOM_REST"))
    sm = net.createNode("object_merge", "b5_spines")
    sm.parm("objpath1").set(node.path() + "/SPINES")
    sg = sm.geometry()
    made = node.node("MADE_MESH")
    data0 = ga.read_data(node)
    ids = R["ids"]

    def lid(name):
        return lock_id(data0, name)

    def p_scale(kind, key, f):
        def fault(d):
            e = d.effect(ids[kind])
            d.set_effect(e.id, params={key: e.params[key] * f})
        return fault

    def clump_l2_half(d):
        e = d.effect(ids["clump"])
        lv = copy.deepcopy(e.params["levels"])
        lv[1]["size"] *= 0.5
        d.set_effect(e.id, params={"levels": lv})

    def length_088(d):
        d.set_effect(ids["length"], params={"value": 0.88})

    def section_ellipse(d):
        d.lock(lid(LOCKS["section"])).overrides["section"] = {"keys": [{"u": 0.0, "shape": "ellipse"}],
                                                               "override_mesh": True}

    def curl_leak(d):
        e = d.effect(ids["curl"])
        d.set_effect(e.id, locks=list(e.locks) + [lid(LOCKS["bend"])])

    def bend_40(d):
        d.set_effect(ids["bend"], params={"angle_deg": 40.0})

    def ramp_leak(d):          # the ramp's zero part moved: the network running the curl from the root
        d.set_effect(ids["curl_ramp"], ramp=None)

    def kink_2x(d):
        p_scale("kink", "frequency_x", 2.0)(d)
        p_scale("kink", "frequency_y", 2.0)(d)

    cases = [("control_all", None, None, "pass"),
             ("curl_2x_radius", "curl", p_scale("curl", "radius_cm", 2.0), "fail"),
             ("curl_1.25x_turns", "curl", p_scale("curl", "turns_per_cm", 1.25), "fail"),
             ("curl_leak_to_another_lock", "curl", curl_leak, "fail"),
             ("curl_ramp_ignored", "curl_ramp", ramp_leak, "fail"),
             ("kink_1.25x_amp", "kink", p_scale("kink", "amplitude_cm", 1.25), "fail"),
             ("kink_2x_freq", "kink", kink_2x, "fail"),
             ("bend_40_for_30", "bend", bend_40, "fail"),
             ("length_0.88_for_0.8", "length", length_088, "fail"),
             ("frizz_1.25x_amp", "frizz", p_scale("frizz", "amplitude", 1.25), "fail"),
             ("clump_level2_half_size", "clump", clump_l2_half, "fail"),
             ("section_ellipse_for_star", "section", section_ellipse, "fail")]

    class Faulty:
        """The adapter, write_data changing the data on its way into the node (what a faulty network would do)."""

        def __init__(self, fault):
            self.fault = fault

        def __getattr__(self, k):
            return getattr(ga, k)

        def write_data(self, nd, data, label):
            d = ga.model.GroomData.from_json(data.to_json())
            if self.fault:
                self.fault(d)
            ga.write_data(nd, d, label)

    rows = []
    for name, kind, fault, expect in cases:
        t = time.perf_counter()
        rep = Q.effect_report(node, Faulty(fault), hair, made, sg, unit, ref_summary, data=data0,
                              only=None if kind is None else {ids[kind]})
        checks = [c for c in rep["checks"] if not c["check"].startswith("stack ")] if kind else rep["checks"]
        judged = [c for c in checks if c.get("judged", True)]
        ok = all(c["pass"] for c in judged)
        rows.append({"case": name, "expect": expect, "result": "pass" if ok else "fail",
                     "as_expected": ok == (expect == "pass"), "s": round(time.perf_counter() - t, 1),
                     "checks": [{k: c.get(k) for k in ("check", "value", "limit", "pass", "judged")} for c in checks]})
        R["faults"] = rows
        save()
        log(name, rows[-1]["result"], rows[-1]["as_expected"])
    ga.write_data(node, data0, "b5 restore")


def run_section():
    ga, node = alib.open_scene(SUITE, SCENE)
    hou.setFrame(0)
    unit = float(node.evalParm("unit_cm"))
    net = node.parent()
    hair = net.createNode("object_merge", "b5_hair")
    hair.parm("objpath1").set(node.path() + "/groom_cache")
    sm = net.createNode("object_merge", "b5_spines")
    sm.parm("objpath1").set(node.path() + "/SPINES")
    d0 = ga.read_data(node)
    drawn = [lk.id for lk in d0.locks if lk.drawn]
    mesh = [lk.id for lk in d0.locks if lk.name in ("hair_back_05", "hair_bang_11")]
    names = {lk.id: lk.name for lk in d0.locks}
    R["locks"] = {"drawn": [names[i] for i in drawn], "mesh": [names[i] for i in mesh]}
    d = ga.read_data(node)
    outline = d.add_section(DRAWN, name="S4 drawn")
    ga.write_data(node, d, "b5 outline")
    d0 = ga.read_data(node)
    cases = {"ellipse": [{"u": 0.0, "shape": "ellipse"}], "box": [{"u": 0.0, "shape": "box", "roundness": 0.2}],
             "diamond": [{"u": 0.0, "shape": "diamond"}], "star": [dict(STAR, u=0.0)],
             "drawn": [{"u": 0.0, "shape": f"section:{outline.id}"}],
             "keys_ellipse_to_flat_box": [{"u": 0.0, "shape": "ellipse"},
                                          {"u": 1.0, "shape": "box", "roundness": 0.2, "aspect": 0.3}]}
    out = {}
    sec_id = d0.base_effect("section").id
    for label, keys in cases.items():
        d = ga.model.GroomData.from_json(d0.to_json())
        for k in drawn + mesh:
            d.lock(k).overrides["section"] = {"keys": copy.deepcopy(keys), "override_mesh": True}
        ga.write_data(node, d, "b5 " + label)
        node.cook(force=True)
        per = {}
        for k in drawn + mesh:
            dl = ga.model.GroomData.from_json(d.to_json())
            for kk in drawn + mesh:                 # one lock at a time, so each check names its lock
                if kk != k:
                    dl.lock(kk).overrides.pop("section", None)
            ga.write_data(node, dl, "b5 one")
            rep = Q.effect_report(node, ga, hair, node.node("MADE_MESH"), sm.geometry(), unit, None, data=dl,
                                  only={sec_id})
            per[names[k]] = [{kk: c.get(kk) for kk in ("check", "value", "limit", "pass", "judged")}
                             for c in rep["checks"] if not c["check"].startswith("stack ")]
        out[label] = per
        R["section"] = out
        save()
        log(label, {n: [(c["check"].split()[-1], c["value"]) for c in v] for n, v in per.items()})
    ga.write_data(node, d0, "b5 restore")


def run_curl_all():
    import numpy as np
    ga, node = alib.open_scene(SUITE, SCENE)
    alib.fresh(ga, node)
    hou.setFrame(0)
    unit = float(node.evalParm("unit_cm"))
    net = node.parent()
    hair = net.createNode("object_merge", "b5_hair")
    hair.parm("objpath1").set(node.path() + "/groom_cache")
    sm = net.createNode("object_merge", "b5_spines")
    sm.parm("objpath1").set(node.path() + "/SPINES")
    d0 = ga.read_data(node)
    names = {lk.id: lk.name for lk in d0.locks}
    radius = 0.5
    base_S, base_K, _g = Q._groom_strands(hair, unit)
    base_by = {k: s_ for k, s_ in zip(base_K, base_S)}
    rows = {}
    for turns in (0.05, 0.08, 0.12, 0.16, 0.25, 0.4):
        t = time.perf_counter()
        d = ga.model.GroomData.from_json(d0.to_json())
        e = d.add_effect("curl", params={"radius_cm": radius, "turns_per_cm": turns})
        ga.write_data(node, d, f"b5 curl all {turns}")
        S, K, _g = Q._groom_strands(hair, unit)
        root_move, per_lock = 0.0, {}
        for k, Qs in zip(K, S):
            B = base_by.get(k)
            if B is None:
                continue
            root_move = max(root_move, float(np.linalg.norm(Qs[0] - B[0])) * unit)
            Bq = Q.resample_polyline(B, len(Qs))
            per_lock.setdefault(k[0], []).append(float(np.linalg.norm(Qs - Bq, axis=1).max()) * unit)
        p95 = {lid: float(np.percentile(v, 95)) for lid, v in per_lock.items()}
        flung = sorted(((round(v, 2), names.get(lid, str(lid))) for lid, v in p95.items() if v > 4 * radius), reverse=True)
        rep_ = Q.effect_report(node, ga, hair, node.node("MADE_MESH"), sm.geometry(), unit, None, data=d, only={e.id},
                               sample=8)
        checks = [{kk: c.get(kk) for kk in ("check", "value", "limit", "pass", "judged", "why")}
                  for c in rep_["checks"] if not c["check"].startswith("stack ")]
        rows[str(turns)] = {"root_move_max_cm": round(root_move, 5), "locks_over_4x_radius": len(flung),
                            "worst_locks": flung[:8], "checks": checks, "s": round(time.perf_counter() - t, 1)}
        R["curl_all"] = rows
        save()
        log(turns, rows[str(turns)]["locks_over_4x_radius"], [(c["check"], c["value"]) for c in checks])
        ga.write_data(node, d0, "b5 back")


try:
    {"stack": run_stack, "section": run_section, "curl_all": run_curl_all}[MODE]()
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
    log(R["error"])
save()
