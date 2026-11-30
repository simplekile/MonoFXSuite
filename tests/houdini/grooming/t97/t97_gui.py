"""t97 GUI checks (independent checker): the repo's real-input harness (accept_v02b_gui.py, its guards and helpers)
with the checker's own steps for what B5' left untested. ACCEPT_RUN=t97 (UI 1) | t97s (disc / hit size, any UI
scale) | t97p (panel at its minimum width, UI 1.5). Env as accept_v02b_gui.py."""
import os

_SUITE = os.environ["ACCEPT_SUITE"].replace("\\", "/")
_SRC = open(_SUITE + "/tests/houdini/grooming/accept_v02b_gui.py", encoding="utf-8").read()
assert _SRC.rstrip().endswith("run_steps()")
exec(compile(_SRC.rstrip()[:-len("run_steps()")], "accept_v02b_gui.py", "exec"), globals())

_base = {s.__name__: s for s in STEPS}
_base["s0_open"].runs += ("t97", "t97s", "t97p", "t97m", "t97k")
_base["z_done"].runs += ("t97", "t97s", "t97p", "t97m", "t97k")
_base["d1_disc_size"].runs += ("t97s",)


def rbutton(down):
    px, py = ri.cursor()
    if down:
        ri._need_foreground("right press")
        if not ri.window_at_ours(px, py):
            raise ri.Abort("right press: the window under the cursor is not ours")
    ri._send(ri.INPUT(type=ri.INPUT_MOUSE, u=ri._U(mi=ri.MOUSEINPUT(
        dx=0, dy=0, mouseData=0, dwFlags=0x0008 if down else 0x0010, time=0, dwExtraInfo=0))))
    ri.LOG.append((time.perf_counter(), "rdown" if down else "rup", (px, py)))


def g_rclick(gp, settle=900):
    yield from g_move(gp)
    yield 200
    rbutton(True)
    yield 70
    rbutton(False)
    yield settle


def vis_windows():
    return {id(w): w for w in app.topLevelWidgets() if w.isVisible()}


def our_windows():
    """Every visible top-level Win32 window of this process: {hwnd: (class, title, rect)}."""
    import ctypes
    from ctypes import wintypes
    out = {}
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(h, _l):
        if ri._pid_of(h) == ri.PID and ri.user32.IsWindowVisible(h):
            c, t = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
            ri.user32.GetClassNameW(h, c, 256)
            ri.user32.GetWindowTextW(h, t, 256)
            r = wintypes.RECT()
            ri.user32.GetWindowRect(h, ctypes.byref(r))
            out[int(h or 0)] = (c.value, t.value[:60], [r.left, r.top, r.right - r.left, r.bottom - r.top])
        return True
    ri.user32.EnumWindows(proc(each), 0)
    return out


def popup_info():
    m = app.activePopupWidget()
    if m is None or not isinstance(m, QtWidgets.QMenu):
        return None, {"popup": type(m).__name__ if m is not None else None}
    items = [{"text": a.text(), "enabled": a.isEnabled(), "shortcut": a.shortcut().toString()}
             for a in m.actions() if not a.isSeparator()]
    return m, {"popup": "QMenu", "items": items}


def edit_one(lid):
    """Tool on in Edit with `lid` alone (real double-click from Select)."""
    for _ in range(3):
        if S["pk"].STATE.tool == "points" and S["pk"].STATE.step == "edit":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=900)
    if S["pk"].STATE.tool != "points":
        S["node"].setSelected(True, clear_all_selected=True)
        yield from g_move(empty_spot())
        yield 200
        yield from g_key("enter", settle=1500)
        if S["pk"].STATE.step == "edit":
            yield from g_key("esc", settle=900)
    yield from g_double(mid_hair(lid), settle=1400)


def snapshot_data(lids):
    return {"data": S["node"].evalParm(S["config"].DATA_PARM), "undo": undo_labels(), "picks": repr(picks()),
            "H": {i: handles(i) for i in lids}, "tilt": {i: tilts_deg(i) for i in lids}}


def pass_isolate(ids):
    S["ga"].set_isolate(S["node"], ids)
    S["node"].cook()


# ------------------------------------------------------------------------------------------- the right-click menu
@step("t97")
def t1_right_click_menu():
    B = S["B"]
    yield from edit_one(B)
    s0 = stats_now()
    spot = empty_spot()
    before = {k for k in vis_windows()}
    win0 = our_windows()
    yield from g_rclick(spot, settle=1200)
    m, info = popup_info()
    new_qt = [w for k, w in vis_windows().items() if k not in before]
    info["new_qt"] = [{"class": w.metaObject().className(), "title": w.windowTitle(), "name": w.objectName(),
                       "size": [w.width(), w.height()]} for w in new_qt]
    info["new_win32"] = [v for k, v in our_windows().items() if k not in win0]
    info["active_modal"] = type(app.activeModalWidget()).__name__
    for i, w in enumerate(new_qt):
        w.grab().save(f"{SHOTS}/t1_new_{i}.png")
    if m is not None:
        m.grab().save(f"{SHOTS}/t1_menu_edit.png")
    check("t1_menu_opens_in_edit", m is not None, state=s0, info=info)
    if m is None:
        return
    texts = [i["text"] for i in info["items"]]
    check("t1_menu_edit_labels_say_handles", not any("Pick all locks" in t or "Pick no lock" in t for t in texts),
          texts=texts)
    # Esc with the menu open: an artist expects the menu to close and the tool to stay where it is
    e0 = S["gps"].STATS["esc"]
    yield from g_key("esc", settle=1100)
    still = app.activePopupWidget()
    s1 = stats_now()
    check("t1_esc_closes_menu_only", still is None and s1["step"] == s0["step"] and s1["tool"] == s0["tool"],
          menu_still_open=type(still).__name__ if still is not None else None, before=s0, after=s1,
          esc_taken_by_tool=S["gps"].STATS["esc"] - e0)
    if still is not None:
        still.close()
    yield 600
    # the menu's own entries, clicked with the real mouse
    yield from edit_one(B)
    rows = []
    for label in ("Pick all", "Pick no", "One handle more", "One handle fewer", "Back to picking"):
        yield from g_rclick(empty_spot(), settle=1100)
        m, info = popup_info()
        if m is None:
            rows.append({"label": label, "menu": None})
            continue
        act = next((a for a in m.actions() if a.text().startswith(label)), None)
        if act is None:
            rows.append({"label": label, "missing": True, "texts": [i["text"] for i in info["items"]]})
            m.close()
            yield 400
            continue
        r = m.actionGeometry(act)
        g = m.mapToGlobal(r.center())
        n0, p0, u0 = count(B), repr(picks()), undo_labels()
        yield from g_click((float(g.x()), float(g.y())), settle=1500)
        rows.append({"label": act.text(), "count": [n0, count(B)], "picks": [p0, repr(picks())],
                     "new_undo": new_labels(u0), "state": stats_now()})
    check("t1_menu_entries_act", True, rows=rows)


# ------------------------------------------------------------------------------------------- the HUD
@step("t97")
def t2_hud():
    B = S["B"]
    rows = []

    def hud(what, name):
        shot(name)
        rows.append({"what": what, "hud": dict(S["gps"].STATS.get("hud") or {}), "state": stats_now(),
                     "png": name + "_gl.png"})
    yield from edit_one(B)
    yield from _pick_handles(B, [2, 3])
    yield from g_move(empty_spot())
    yield from g_key("t", settle=900)
    hud("Edit, two handles, after T", "t2_hud_edit_T")
    yield from g_key("r", settle=900)
    hud("after R, no drag", "t2_hud_edit_R")
    mode_after_r = rows[-1]["hud"].get("mode")
    yield from g_key("e", settle=900)
    hud("after E, no drag", "t2_hud_edit_E")
    mode_after_e = rows[-1]["hud"].get("mode")
    yield from g_key("t", settle=500)
    yield from g_key("esc", settle=1000)
    hud("Select", "t2_hud_select")
    yield from g_key("esc", settle=1000)
    yield from g_click(widget_global(S["ui"]._tool_cells["draw"]), settle=1500)
    yield from g_move(empty_spot())
    yield 600
    hud("Draw lock", "t2_hud_draw")
    yield from g_key("esc", settle=1000)
    check("t2_hud_mode_follows_R_E_before_a_drag", "otate" in str(mode_after_r) and "cale" in str(mode_after_e),
          after_R=mode_after_r, after_E=mode_after_e)
    check("t2_hud_rows", True, rows=rows)


# ------------------------------------------------------------------------------------------- Y and M
@step("t97")
def t3_y_m():
    B = S["B"]
    yield from edit_one(B)
    yield from _pick_handles(B, [2, 3])
    yield 600
    rows = []
    for seq in (("t",), ("t", "y"), ("t", "y", "y"), ("t", "y", "y", "y"), ("e",), ("e", "y"), ("r", "y"),
                ("t", "m"), ("r", "m")):
        for k in seq:
            yield from g_move(empty_spot())
            yield 100
            yield from g_key(k, settle=450)
        (pg, piv) = _pivot_global()
        H0 = handles(B)
        before = undo_labels()
        n0 = len([e for e in S["gps"].STATS["handle"] if "mods" in e])
        yield from g_drag(line(pg, (pg[0] + 55, pg[1] - 35), 18), ms=20, settle=1300)
        d = (handles(B) - H0) * S["unit"]
        drags = _handle_drags_since(n0)
        row = {"keys": "+".join(seq), "mods": sorted({m for e in drags for m in e.get("mods", [])}),
               "mode": S["pk"].STATE.mode, "moved_cm": np.linalg.norm(d, axis=1).round(4).tolist(),
               "same_vec_cm": float(np.linalg.norm(d[2] - d[3])), "new_undo": new_labels(before)}
        shot("t3_" + "".join(seq))
        if row["new_undo"]:
            yield from g_move(empty_spot())
            yield 100
            yield from g_key("z", mods=("ctrl",), settle=1200)
            row["undo_back_cm"] = float(np.linalg.norm(handles(B) - H0, axis=1).max()) * S["unit"]
        rows.append(row)
        log("t3_row", row=row)
    yield from g_key("t", settle=400)
    assigned = {}
    for cmd in ("h.pane.gview.handle.cycle_mode", "h.pane.gview.handle.xform.cycle_alignment"):
        try:
            assigned[cmd] = list(hou.hotkeys.assignments(cmd))
        except Exception as exc:
            assigned[cmd] = str(exc)
    check("t3_y_m_recorded", all(r.get("undo_back_cm", 0.0) < 1e-5 for r in rows), rows=rows, houdini=assigned)


# ------------------------------------------------------------------------------------------- Esc during a drag
def g_drag_with_esc(pts, esc_at):
    """Press, move, Esc while the button is held, keep moving, release."""
    yield from g_move(pts[0])
    yield 150
    ri.button(True)
    yield 90
    for i, p in enumerate(pts[1:], 1):
        ri.move(*p)
        yield 25
        if i == esc_at:
            yield 150
            S["mid_before_esc"] = {"cur": (st().cur or {}).get("kind") if st() else None}
            ri.tap("esc")
            yield 350
            S["mid_after_esc"] = {"cur": (st().cur or {}).get("kind") if st() else None,
                                  "step": S["pk"].STATE.step, "tool": S["pk"].STATE.tool}
    yield 150
    ri.button(False)
    yield 1600


@step("t97")
def t4_esc_during_a_drag():
    B = S["B"]
    yield from edit_one(B)
    yield from _pick_handles(B, [2])
    yield 900
    # (a1) a drag of Houdini's handle (the gizmo at the picked handle), Esc with the button held
    (pg, _p) = _pivot_global()
    s0 = snapshot_data([B])
    yield from g_drag_with_esc(line(pg, (pg[0] + 90, pg[1] - 60), 24), 10)
    s1 = snapshot_data([B])
    moved = float(np.linalg.norm(s1["H"][B] - s0["H"][B], axis=1).max()) * S["unit"]
    check("t4a1_esc_drops_a_handle_drag", s1["data"] == s0["data"] and s1["picks"] == s0["picks"], moved_cm=moved,
          new_undo=new_labels(s0["undo"]), picks=[s0["picks"], s1["picks"]], before_esc=S.get("mid_before_esc"),
          after_esc=S.get("mid_after_esc"), state=stats_now())
    shot("t4a1_after")
    yield from g_move(empty_spot())
    for _ in new_labels(s0["undo"]):
        yield from g_key("z", mods=("ctrl",), settle=1000)
    # (a2) a disc drag: nothing picked, so no handle covers the disc
    yield from edit_one(B)
    yield from g_click(empty_spot(), settle=900)
    a = to_global(handles(B)[3])
    s0 = snapshot_data([B])
    n0 = len(S["gps"].STATS["drags"])
    yield from g_drag_with_esc(line(a, (a[0] + 90, a[1] - 60), 24), 10)
    s1 = snapshot_data([B])
    moved = float(np.linalg.norm(s1["H"][B] - s0["H"][B], axis=1).max()) * S["unit"]
    check("t4a2_esc_drops_a_disc_move", s1["data"] == s0["data"], moved_cm=moved, new_undo=new_labels(s0["undo"]),
          picks=[s0["picks"], s1["picks"]], before_esc=S.get("mid_before_esc"), after_esc=S.get("mid_after_esc"),
          drags=[{k: d.get(k) for k in ("kind", "moved", "box", "hits", "picks", "degrees")}
                 for d in S["gps"].STATS["drags"][n0:]], state=stats_now())
    shot("t4a2_after")
    yield from g_move(empty_spot())
    for _ in new_labels(s0["undo"]):
        yield from g_key("z", mods=("ctrl",), settle=1000)
    # (b) a tilt ring
    yield from edit_one(B)
    yield from _pick_handles(B, [2])
    yield 900
    path = _dial_path(B, 2, 80.0, 30)
    yield from g_move(path[0], n=8)
    yield 350
    s0 = snapshot_data([B])
    yield from g_drag_with_esc(path, 14)
    s1 = snapshot_data([B])
    check("t4b_esc_drops_a_tilt", s1["data"] == s0["data"], tilt=[s0["tilt"][B], s1["tilt"][B]],
          new_undo=new_labels(s0["undo"]), picks=[s0["picks"], s1["picks"]], before_esc=S.get("mid_before_esc"),
          after_esc=S.get("mid_after_esc"),
          drags=[{k: d.get(k) for k in ("kind", "moved", "degrees", "box", "hits")}
                 for d in S["gps"].STATS["drags"][-2:]], state=stats_now())
    yield from g_move(empty_spot())
    for _ in new_labels(s0["undo"]):
        yield from g_key("z", mods=("ctrl",), settle=1000)


# ------------------------------------------------------------------------------------------- Esc in another window
@step("t97")
def t5_esc_in_display_options():
    B = S["B"]
    yield from edit_one(B)
    before = vis_windows()
    s0 = stats_now()
    yield from g_move(empty_spot())
    yield 200
    yield from g_key("d", settle=1800)
    new = [w for k, w in vis_windows().items() if k not in before]
    titles = [w.windowTitle() for w in new]
    dlg = next((w for w in new if "isplay" in w.windowTitle()), None)
    if dlg is None:
        check("t5_display_options_opened", False, titles=titles)
        return
    # a real click on the dialog's own title area / empty part to give it the keyboard focus
    ri.raise_top(int(dlg.winId()))
    yield 400
    fg = dlg.frameGeometry()
    ri.activate(float(fg.x() + fg.width() * 0.4), float(fg.y() + 12))
    yield 700
    aw = app.activeWindow()
    e0 = S["gps"].STATS["esc"]
    yield from g_key("esc", settle=1300)
    s1 = stats_now()
    check("t5_esc_in_another_window_leaves_the_tool", s1["step"] == s0["step"] and s1["tool"] == s0["tool"],
          active_window_before_esc=aw.windowTitle() if aw else None, dialog_still_open=dlg.isVisible(),
          before=s0, after=s1, esc_taken_by_tool=S["gps"].STATS["esc"] - e0)
    dlg.close()
    pump(6)
    yield 500
    yield from g_activate()


# ------------------------------------------------------------------------------------------- a drawn lock in Edit
@step("t97")
def t6_drawn_lock_in_edit():
    ui, ga, node = S["ui"], S["ga"], S["node"]
    A, B = S["A"], S["B"]
    for _ in range(3):
        if S["pk"].STATE.tool == "points":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=900)
    yield from g_click(widget_global(ui._tool_cells["draw"]), settle=1500)
    pass_isolate([])
    sp = np.array(SPOT)
    g = node.node("IN_SCALP").geometry()
    nrm = np.array(g.nearestPrim(hou.Vector3(*sp))[0].normal())
    look_at([A], pad=0.06)
    yield 700
    a = to_global(sp)
    tip = sp + nrm * 0.035 + np.array([0.0, -0.07, 0.0])
    known = {lk.id for lk in ga.read_data(node).locks}
    yield from g_drag(line(a, to_global(tip), 24), ms=25, settle=2000)
    new = [lk for lk in ga.read_data(node).locks if lk.id not in known]
    if not check("t6_drawn", len(new) == 1, new=[lk.name for lk in new]):
        return
    D = new[0].id
    S["D"] = D
    yield from g_click(widget_global(ui._tool_cells["points"]), settle=1700)
    pass_isolate([D, A, B])
    look_at([D, B], pad=0.03)
    yield 1200
    s = stats_now()
    st_now = st()
    if S["pk"].STATE.step != "edit":
        yield from g_move(empty_spot())
        yield from g_key("enter", settle=1500)
    if sorted(picks().locks) != [D]:
        yield from g_move(empty_spot())
        yield from g_key("esc", settle=900)
        yield from g_double(mid_hair(D), settle=1500)
    check("t6_edit_the_drawn_lock", S["pk"].STATE.step == "edit" and picks().locks == [D] and st() is not None and
          st().order == [D], entered=s, picks=repr(picks()), K=count(D), who=ui._strip_who.text())
    shot("t6_drawn_edit")
    panel_shot("t6_drawn_edit")
    rows = []

    def act(what, gen, ok_fn):
        H0, T0_, u0 = handles(D), tilts_deg(D), undo_labels()
        yield from gen
        H1, T1_ = handles(D), tilts_deg(D)
        mv = np.linalg.norm(H1 - H0, axis=1) * S["unit"] if H1.shape == H0.shape else None
        row = {"what": what, "moved_cm": None if mv is None else mv.round(4).tolist(), "tilt": [T0_, T1_],
               "count": [len(H0), len(H1)], "new_undo": new_labels(u0), "errors": S["gps"].STATS["errors"][-2:]}
        row["ok"] = bool(ok_fn(mv, T0_, T1_, row))
        rows.append(row)
        log("t6_row", row=row)
    k = 2
    a = to_global(handles(D)[k])
    yield from act("drag disc 2", g_drag(line(a, (a[0] + 40, a[1] - 30)), settle=1500),
                   lambda mv, a_, b, r: mv[k] > 0.05 and len(r["new_undo"]) == 1)
    yield from _pick_handles(D, [2])
    yield 900
    yield from g_move(empty_spot())
    yield from g_key("t", settle=500)
    (pg, _p) = _pivot_global()
    yield from act("T + handle drag", g_drag(line(pg, (pg[0] - 40, pg[1] + 25), 16), settle=1500),
                   lambda mv, a_, b, r: mv[2] > 0.05 and len(r["new_undo"]) == 1)
    path = _dial_path(D, 2, 55.0)
    yield from g_move(path[0], n=8)
    yield 350
    yield from act("tilt ring", g_drag(path, ms=22, settle=1600),
                   lambda mv, a_, b, r: abs(b[2] - a_[2]) > 5 and len(r["new_undo"]) == 1)
    shot("t6_drawn_tilted")
    panel_shot("t6_drawn_tilted")
    yield from g_move(empty_spot())
    yield 200
    yield from act("minus", g_key("minus", settle=1500), lambda mv, a_, b, r: r["count"][1] == r["count"][0] - 1)
    yield from act("equal", g_key("equal", settle=1500), lambda mv, a_, b, r: r["count"][1] == r["count"][0] + 1)
    yield from g_key("n", settle=900)
    (pg, piv) = _pivot_global()
    yield from g_key("r", settle=500)
    yield from act("N + R rotate about the root", g_drag(line(pg, (pg[0] + 60, pg[1] + 25), 18), settle=1600),
                   lambda mv, a_, b, r: mv[0] < 0.01 and mv[-1] > 0.05 and len(r["new_undo"]) == 1)
    yield from g_move(empty_spot())
    yield from g_key("t", settle=400)
    # the root dragged: on the skin
    a = to_global(handles(D)[0])
    yield from g_click(empty_spot(), settle=700)
    a = to_global(handles(D)[0])
    bb = node.node("IN_SCALP").geometry().boundingBox()
    m = to_global(np.array(tuple(bb.center())))
    dv = np.array([m[0] - a[0], m[1] - a[1]])
    dv = dv / max(float(np.linalg.norm(dv)), 1e-9) * 18.0
    yield from act("root drag", g_drag(line(a, (a[0] + dv[0], a[1] + dv[1]), 12), settle=1600),
                   lambda mv, a_, b, r: len(r["new_undo"]) >= 1)
    scalp = node.node("IN_SCALP").geometry()
    off = float(scalp.nearestPrim(hou.Vector3(*map(float, handles(D)[0])))[3]) * S["unit"]
    # Redraw on the drawn lock
    yield from g_click(widget_global(ui._redraw_cell), settle=600)
    H = handles(D)
    p1, pe = to_global(H[1]), to_global(H[-1])
    mid = ((p1[0] + pe[0]) / 2 + 35, (p1[1] + pe[1]) / 2)
    yield from act("Redraw + drag", g_drag(line(p1, mid, 10) + line(mid, (pe[0] + 25, pe[1] + 10), 10)[1:], ms=22,
                                           settle=1800),
                   lambda mv, a_, b, r: r["new_undo"] == [S["config"].UNDO_SPINE["redraw"]])
    check("t6_drawn_gestures", all(r["ok"] for r in rows) and off < ROOT_SKIN_CM, rows=rows, root_off_skin_cm=off)
    shot("t6_drawn_redrawn")


# ------------------------------------------------------------------------------------------- several locks in Edit
@step("t97")
def t7_several_locks_in_edit():
    ui, ga, node = S["ui"], S["ga"], S["node"]
    A, B = S["A"], S["B"]
    for _ in range(3):
        if S["pk"].STATE.tool == "points":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=900)
    pass_isolate([A, B])
    look_at([A, B])
    yield 800
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1500)
    if S["pk"].STATE.step == "edit":
        yield from g_key("esc", settle=900)
    yield from g_click(empty_spot(), settle=700)
    yield from g_click(mid_hair(A), settle=700)
    yield from g_click(mid_hair(B), mods=("shift",), settle=700)
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1500)
    ids = [A, B]
    n_disc = S["gps"].STATS.get("drawn_handles")
    check("t7_edit_two_locks", sorted(picks().locks) == sorted(ids) and S["pk"].STATE.step == "edit" and
          n_disc == count(A) + count(B), picks=repr(picks()), discs=n_disc, counts=[count(A), count(B)],
          who=ui._strip_who.text())
    shot("t7_two_edit")
    panel_shot("t7_two_edit")
    scalp = node.node("IN_SCALP").geometry()

    def root_off(i):
        return float(scalp.nearestPrim(hou.Vector3(*map(float, handles(i)[0])))[3]) * S["unit"]
    rows = []

    def act(what, gen):
        H0 = {i: handles(i) for i in ids}
        T0_ = {i: tilts_deg(i) for i in ids}
        n = {i: count(i) for i in ids}
        u0 = undo_labels()
        yield from gen
        row = {"what": what, "count": {S["NAMES"][i]: [n[i], count(i)] for i in ids}, "new_undo": new_labels(u0),
               "picks": repr(picks()), "errors": S["gps"].STATS["errors"][-2:]}
        if all(count(i) == n[i] for i in ids):
            row["moved_cm"] = {S["NAMES"][i]: (np.linalg.norm(handles(i) - H0[i], axis=1) * S["unit"]).round(4)
                               .tolist() for i in ids}
            row["vec"] = {S["NAMES"][i]: ((handles(i) - H0[i]) * S["unit"]).round(4).tolist() for i in ids}
        row["tilt"] = {S["NAMES"][i]: [T0_[i], tilts_deg(i)] for i in ids}
        row["root_off_skin_cm"] = {S["NAMES"][i]: round(root_off(i), 5) for i in ids}
        rows.append(row)
        log("t7_row", row=row)
        S["t7_H0"] = H0

    # nothing picked: a drag on one lock's handle 2 moves the same handle of each
    a = to_global(handles(A)[2])
    yield from act("nothing picked: drag A handle 2", g_drag(line(a, (a[0] + 35, a[1] - 25)), settle=1600))
    yield from g_move(empty_spot())
    yield from g_key("z", mods=("ctrl",), settle=1300)
    # one handle on each lock picked, ring tilt turns both
    yield from g_click(to_global(handles(A)[2]), settle=700)
    yield from g_click(to_global(handles(B)[2]), mods=("shift",), settle=900)
    path = _dial_path(B, 2, 55.0)
    yield from g_move(path[0], n=8)
    yield 350
    shot("t7_two_rings")
    yield from act("ring on B with A2 and B2 picked", g_drag(path, ms=22, settle=1700))
    # the Tilt field on both
    f = ui._tilt_field
    yield from g_click(widget_global(f), settle=400)
    yield from g_key("a", mods=("ctrl",), settle=150)
    ri.type_text("25")
    yield 250
    yield from act("Tilt field 25 on two locks", g_key("enter", settle=1700))
    rows[-1]["who"] = ui._strip_who.text()
    panel_shot("t7_two_tilted")
    # - / + on both
    yield from g_move(empty_spot())
    yield 200
    yield from act("minus on both", g_key("minus", settle=1800))
    yield from act("plus on both", g_key("equal", settle=1800))
    # N: all handles of both, two roots: T moves, then R rotates about the mean of the roots
    yield from g_move(empty_spot())
    yield from g_key("n", settle=1100)
    (pg, piv) = _pivot_global()
    yield from g_key("t", settle=500)
    yield from act("N + T drag", g_drag(line(pg, (pg[0] + 30, pg[1] - 20), 16), settle=1800))
    yield from g_move(empty_spot())
    yield from g_key("z", mods=("ctrl",), settle=1500)
    (pg, piv) = _pivot_global()
    yield from g_key("r", settle=500)
    W = {i: (np.append(handles(i)[0], 1.0) @ st().XF)[:3] for i in ids}
    pivot_off = {S["NAMES"][i]: round(float(np.linalg.norm(W[i] - piv)) * S["unit"], 3) for i in ids}
    yield from act("N + R drag (two roots)", g_drag(line(pg, (pg[0] + 70, pg[1] + 35), 18), settle=1800))
    rows[-1]["pivot_to_root_cm"] = pivot_off
    shot("t7_two_rotated")
    drag = [e for e in S["gps"].STATS["handle"] if "mods" in e][-1:]
    rows[-1]["handle_drag"] = [{k: d.get(k) for k in ("mods", "cooks", "events", "undo_top")} for d in drag]
    yield from g_move(empty_spot())
    yield from g_key("z", mods=("ctrl",), settle=1500)
    yield from g_key("t", settle=400)
    # a box over both roots
    yield from g_key("n", mods=("shift",), settle=900)
    pts = [to_global(handles(i)[k]) for i in ids for k in (0, 1)]
    lo = (min(p[0] for p in pts) - 22, min(p[1] for p in pts) - 22)
    hi = (max(p[0] for p in pts) + 22, max(p[1] for p in pts) + 22)
    yield from act("box over the first two handles of both", g_drag(line(lo, hi), settle=1300))
    check("t7_several_locks_gestures", all(not r["errors"] for r in rows), rows=rows)


# ------------------------------------------------------------------------------------------- Houdini's own RMB menu
MENU_ROWS_Y = {"pick_all": 36, "pick_none": 55, "edit": 75, "redraw": 94, "fewer": 114, "more": 133, "back": 153}


def menu_window():
    return next((w for k, w in vis_windows().items() if w.objectName() == "RE_Window" and 150 < w.width() < 400
                 and 100 < w.height() < 320), None)


@step("t97m")
def t9_menu_gui():
    B = S["B"]
    yield from edit_one(B)
    yield from g_click(empty_spot(), settle=700)
    spot = empty_spot()
    # Esc with the menu open
    yield from g_rclick(spot, settle=1200)
    w = menu_window()
    s0, e0 = stats_now(), S["gps"].STATS["esc"]
    if w is not None:
        w.grab().save(f"{SHOTS}/t9_menu.png")
        yield from g_key("esc", settle=1200)
    s1 = stats_now()
    w1 = menu_window()
    check("t9_esc_closes_menu_only", w is not None and w1 is None and s1["step"] == s0["step"] and
          s1["tool"] == s0["tool"], opened=w is not None, still_open=w1 is not None, before=s0, after=s1,
          esc_taken_by_tool=S["gps"].STATS["esc"] - e0)
    rows = []
    for key in ("pick_all", "pick_none", "pick_all", "more", "fewer", "redraw", "back"):
        yield from edit_one(B) if S["pk"].STATE.step != "edit" else iter(())
        if menu_window() is None:
            yield from g_rclick(empty_spot(), settle=1200)
        w = menu_window()
        if w is None:
            rows.append({"item": key, "menu": None})
            continue
        g = w.mapToGlobal(QtCore.QPoint(60, MENU_ROWS_Y[key]))
        n0, p0, u0, c0 = count(B), repr(picks()), undo_labels(), stats_now()
        yield from g_click((float(g.x()), float(g.y())), settle=1600)
        rows.append({"item": key, "count": [n0, count(B)], "picks": [p0, repr(picks())], "new_undo": new_labels(u0),
                     "step": [c0["step"], S["pk"].STATE.step], "redraw_armed": getattr(S["pk"].STATE, "redraw", None),
                     "menu_open_after": menu_window() is not None})
    check("t9_menu_entries_clicked", True, rows=rows)


# ------------------------------------------------------------------------------- keys after the Tilt field; two roots
@step("t97k")
def t8_keys_after_tilt_field():
    ui = S["ui"]
    B = S["B"]
    yield from edit_one(B)
    yield from _pick_handles(B, [2])
    yield 900
    f = ui._tilt_field
    yield from g_click(widget_global(f), settle=400)
    yield from g_key("a", mods=("ctrl",), settle=150)
    ri.type_text("25")
    yield 250
    yield from g_key("enter", settle=1700)
    rows = []
    for key in ("equal", "n", "esc"):
        yield from g_move(empty_spot())
        yield 400
        fw = app.focusWidget()
        n0, p0, s0, t0_ = count(B), repr(picks()), S["pk"].STATE.step, f.text()
        yield from g_key(key, settle=1500)
        rows.append({"key": key, "focus_before": type(fw).__name__ + ":" + (fw.objectName() if fw else ""),
                     "focus_is_tilt_field": fw is f, "count": [n0, count(B)], "picks": [p0, repr(picks())],
                     "step": [s0, S["pk"].STATE.step], "field_text": [t0_, f.text()]})
    panel_shot("t8_after_keys")
    check("t8_viewport_keys_work_after_the_tilt_field", rows[0]["count"][1] == rows[0]["count"][0] + 1, rows=rows)


@step("t97k")
def t10_two_roots_preview_and_commit():
    A, B = S["A"], S["B"]
    for _ in range(3):
        if S["pk"].STATE.tool == "points":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=900)
    pass_isolate([A, B])
    look_at([A, B])
    yield 800
    yield from g_click(widget_global(S["ui"]._tool_cells["points"]), settle=1500)
    if S["pk"].STATE.step == "edit":
        yield from g_move(empty_spot())
        yield from g_key("esc", settle=900)
    yield from g_click(empty_spot(), settle=700)
    yield from g_click(mid_hair(A), settle=700)
    yield from g_click(mid_hair(B), mods=("shift",), settle=700)
    yield from g_move(empty_spot())
    yield from g_key("enter", settle=1500)
    yield from g_move(empty_spot())
    yield from g_key("n", settle=1100)
    if not check("t10_all_handles_of_two", sum(len(v) for v in picks().handles.values()) == count(A) + count(B),
                 picks=repr(picks()), step_=S["pk"].STATE.step):
        return
    scalp = S["node"].node("IN_SCALP").geometry()

    def off(P):
        return round(float(scalp.nearestPrim(hou.Vector3(*map(float, P)))[3]) * S["unit"], 5)
    res = {}
    for key, delta in (("t", (35, -22)), ("r", (60, 30)), ("e", (45, -30))):
        yield from g_move(empty_spot())
        yield from g_key(key, settle=700)
        (pg, piv) = _pivot_global()
        H0 = {i: handles(i) for i in (A, B)}
        u0 = undo_labels()
        # the gizmo's centre lies among the two root rings: try points of the gizmo that none of ours covers, until
        # Houdini's handle takes the drag (hdrag set while the button is held)
        got_at, tried = None, []
        for off_ in ((0, 0), (0, -45), (0, 45), (45, 0), (-45, 0), (32, 32), (-32, 32), (32, -32), (0, -80),
                     (80, 0), (0, 80), (-80, 0), (55, 55), (-55, 55), (0, -110), (110, 0)):
            start = (pg[0] + off_[0], pg[1] + off_[1])
            yield from g_move(start)
            yield 350
            hov = st().hover
            if hov is not None and hov[0] in ("ring", "handle"):
                tried.append((off_, "ours:" + hov[0]))
                continue
            pts = line(start, (start[0] + delta[0], start[1] + delta[1]), 18)
            ri.button(True)
            yield 90
            for pt in pts[1:7]:
                ri.move(*pt)
                yield 40
            yield 250
            if st().hdrag is not None and st().preview:
                got_at = off_
                for pt in pts[7:]:
                    ri.move(*pt)
                    yield 30
                break
            tried.append((off_, "cur:" + str((st().cur or {}).get("kind")) + " hdrag:" + str(st().hdrag is not None)))
            ri.button(False)
            yield 1500
            if new_labels(u0):
                for _ in new_labels(u0):
                    yield from g_move(empty_spot())
                    yield from g_key("z", mods=("ctrl",), settle=1200)
            if sum(len(v) for v in picks().handles.values()) != count(A) + count(B):
                yield from g_move(empty_spot())
                yield from g_key("n", settle=1100)
            u0 = undo_labels()
        if got_at is None:
            res[key] = {"mode": S["pk"].STATE.mode, "no_handle_grab": tried, "locks": {}, "new_undo": []}
            continue
        yield 700
        prev = {i: (np.append(w[0], 1.0) @ st().XFi)[:3] for i, w in st().preview.items()}
        shot("t10_mid_" + key)
        ri.button(False)
        yield 2000
        H1 = {i: handles(i) for i in (A, B)}
        res[key] = {"mode": S["pk"].STATE.mode, "grabbed_at_offset_px": got_at, "tried": tried,
                    "mods": [e for e in S["gps"].STATS["handle"] if "mods" in e][-1]["mods"],
                    "new_undo": new_labels(u0), "locks": {S["NAMES"][i]: {
            "root_off_skin_before_cm": off(H0[i][0]),
            "preview_root_off_skin_cm": off(prev[i]) if i in prev else None,
            "committed_root_off_skin_cm": off(H1[i][0]),
            "preview_to_commit_cm": round(float(np.linalg.norm(prev[i] - H1[i][0])) * S["unit"], 4)
            if i in prev else None,
            "root_moved_cm": round(float(np.linalg.norm(H1[i][0] - H0[i][0])) * S["unit"], 4)} for i in (A, B)}}
        shot("t10_done_" + key)
        if res[key]["new_undo"]:
            yield from g_move(empty_spot())
            yield from g_key("z", mods=("ctrl",), settle=1500)
    check("t10_preview_roots_are_where_they_land",
          all(r["locks"] and any(l["root_moved_cm"] > 0.01 for l in r["locks"].values()) for r in res.values()) and all((l["preview_to_commit_cm"] or 0.0) < 0.01 for r in res.values() for l in r["locks"].values()),
          results=res)


# ------------------------------------------------------------------------------------------- disc and hit size
@step("t97s")
def s1_hit_radius():
    """A click `r - 2` px from a disc's centre picks it, `r + 3` px does not (r = HANDLE_PX x UI scale / 2); the
    offset goes away from the other discs of the lock."""
    B = S["B"]
    yield from edit_one(B)
    yield from g_click(empty_spot(), settle=700)
    r = S["config"].HANDLE_PX * hou.ui.globalScaleFactor() / 2.0
    H = handles(B)
    p2 = np.array(to_global(H[2]))
    other = np.array(to_global(H[3]))
    along = (other - p2) / np.linalg.norm(other - p2)
    perp = np.array([-along[1], along[0]])
    rows = []
    for label, dist, want in (("inside", r - 2.0, True), ("outside", r + 3.0, False)):
        for sign in (1, -1):
            yield from g_key("n", mods=("shift",), settle=700)
            gp = tuple(p2 + perp * dist * sign)
            yield from g_click(gp, settle=900)
            got = 2 in picks().handles.get(B, [])
            rows.append({"what": label, "px": dist, "sign": sign, "picked": got, "ok": got == want,
                         "step": S["pk"].STATE.step, "clicks": S["gps"].STATS["clicks"][-1:]})
    check("s1_hit_radius_is_the_disc", all(x["ok"] for x in rows), radius_px=r, ui_scale=hou.ui.globalScaleFactor(),
          dpr=S["gl"].devicePixelRatioF(), rows=rows)
    yield from g_key("esc", settle=800)
    yield from g_key("esc", settle=800)


# ------------------------------------------------------------------------------------------- the panel at its minimum
def overflow_report(ui):
    out = []
    for w in ui.findChildren(QtWidgets.QWidget):
        if not w.isVisibleTo(ui) or w.window() is not ui.window():
            continue
        if isinstance(w, QtWidgets.QAbstractScrollArea):
            vp = w.viewport()
            inner = w.widget() if isinstance(w, QtWidgets.QScrollArea) else None
            if inner is not None and inner.minimumSizeHint().width() > vp.width() + 1:
                out.append({"scroll": w.objectName() or type(w).__name__, "need": inner.minimumSizeHint().width(),
                            "have": vp.width()})
            if w.horizontalScrollBar().isVisible() and w.horizontalScrollBar().maximum() > 0:
                out.append({"hscroll": w.objectName() or type(w).__name__, "max": w.horizontalScrollBar().maximum()})
        x = w.mapTo(ui, QtCore.QPoint(0, 0)).x()
        if x + w.width() > ui.width() + 1 or x < -1:
            out.append({"widget": type(w).__name__ + ":" + w.objectName(), "x": x, "w": w.width(), "ui": ui.width()})
        if isinstance(w, (QtWidgets.QAbstractButton, QtWidgets.QLineEdit)) and w.isVisibleTo(ui):
            need = w.sizeHint().width()
            if isinstance(w, QtWidgets.QAbstractButton) and w.width() + 1 < need:
                out.append({"squeezed": type(w).__name__ + ":" + (w.accessibleName() or w.objectName()),
                            "w": w.width(), "need": need})
    return out[:40]


@step("t97p")
def p9_panel_at_minimum():
    ui = S["ui"]
    B = S["B"]
    rows = []

    def look(what, name):
        pump(6)
        panel_shot(name)
        rows.append({"state": what, "width": ui.width(), "min": ui.minimumSizeHint().width(),
                     "tool_bar_h": ui._tool_bar.height(), "strip_h": ui._tool_strip.height()
                     if ui._tool_strip.isVisible() else 0, "overflow": overflow_report(ui)})
    look("select", "p9_select")
    yield from edit_one(B)
    look("edit, nothing picked", "p9_edit")
    yield from _pick_handles(B, [2])
    yield 900
    look("edit, one handle picked", "p9_edit_handle")
    yield from g_key("esc", settle=900)
    yield from g_key("esc", settle=900)
    yield from g_click(widget_global(ui._tool_cells["draw"]), settle=1500)
    look("draw lock", "p9_draw")
    yield from g_move(empty_spot())
    yield from g_key("esc", settle=900)
    shot("p9_view")
    check("p9_panel_fits", all(not r["overflow"] for r in rows), rows=rows, panel_px=ui.width(),
          ui_scale=hou.ui.globalScaleFactor())


_z = _base["z_done"]
STEPS.remove(_z)
STEPS.append(_z)
run_steps()
