# v0.3 B3 GUI steps (t110 gui_steps.md 1-18), appended to the v0.2b framework when accept_v03_gui.py is made.
# Every action is REAL input (real_input.py); every check reads the node, the undo list or the state's STATS.

from PySide6.QtWidgets import QLabel, QToolButton, QWidget  # noqa: E402

FX = {}            # effect / mask ids made by the steps


def _reclaim_click():
    """real_input.RECLAIM's click: our window raised, a real click on the panel's tool bar (its empty stretch), then
    Houdini's events pumped until it is the foreground (a closing Fusion window left NO foreground window for a
    moment, pid 0: one click, checked at once, failed three runs); a second click once if it is not."""
    bar = S["ui"]._tool_bar if S["ui"]._tool_bar.isVisible() else S["ui"]._tool_strip
    for _attempt in range(2):
        ri.raise_top(int(hou.qt.mainWindow().winId()))
        ri.activate(*widget_global(bar, 0.9, 0.5))
        t = time.perf_counter()
        while time.perf_counter() - t < 1.5:
            app.processEvents()
            if ri.foreground_ours():
                return
            time.sleep(0.05)


ri.RECLAIM["fn"] = lambda: _reclaim_click() if "ui" in S else None
RES["reclaims"] = ri.RECLAIM["done"]
GROUP_NAME = "hair_back"


def ui():
    return S["ui"]


def data():
    return S["ga"].read_data(S["node"])


def eff(eid):
    return data().effect(eid)


def group_id():
    return next(g.id for g in data().groups if g.name == GROUP_NAME)


def config_id(kind):
    return S["config"].EFFECT_BASE_IDS[kind]


def ensure_tab(i):
    if ui()._fx_stack.currentIndex() != i:
        yield from g_click(widget_global(ui()._fx_tab_buttons[i]), settle=500)


def fx_row(kind, i):
    w = ui()._fx_rows.get((kind, i))
    if w is not None:
        ui()._fx_scroll.ensureWidgetVisible(w, 0, 10)
        pump(3)
    return ui()._fx_rows.get((kind, i))


def row_part(kind, i, what):
    w = fx_row(kind, i)
    if what == "eye":
        return next(b for b in w.findChildren(QToolButton) if b.accessibleName() == "On")
    if what == "solo":
        return w.findChild(QToolButton, "FxSolo")
    if what == "scrub":
        return w.findChild(QLabel, "FxScrub")
    if what == "grip":
        return w.grip
    if what == "name":
        return w.name_label
    return w


def props_widgets(cls_name, pred=lambda w: True):
    return [w for w in ui()._props_widget.findChildren(QWidget) if type(w).__name__ == cls_name and w.isVisible()
            and pred(w)]


def props_button(pred):
    return next(b for b in ui()._props_widget.findChildren(QToolButton) if b.isVisible() and pred(b))


def props_click(pred, settle=1600):
    """A real click on a props button, scrolled into view first: at UI 1.5 the Section cell's "+ key" sat below the
    pane's visible part and the click landed on something else (t110 GUI)."""
    b = props_button(pred)
    ui()._scroll.ensureWidgetVisible(b)
    pump(3)
    b = props_button(pred)
    yield from g_click(widget_global(b), settle=settle)


def g_menu_pick(text, settle=900):
    """A real click on the item of the open popup menu whose text starts with `text`."""
    for _ in range(10):
        m = app.activePopupWidget()
        if m is not None and hasattr(m, "actionGeometry"):
            break
        yield 100
    m = app.activePopupWidget()
    act = next(a for a in m.actions() if a.text().strip().startswith(text))
    g = m.mapToGlobal(m.actionGeometry(act).center())
    yield from g_click((float(g.x()), float(g.y())), settle=settle)


def g_combo_pick(combo, text, settle=900):
    yield from g_click(widget_global(combo), settle=500)
    view = combo.view()
    model = combo.model()
    i = next(j for j in range(model.rowCount()) if str(model.index(j, 0).data()).startswith(text))
    g = view.viewport().mapToGlobal(view.visualRect(model.index(i, 0)).center())
    yield from g_click((float(g.x()), float(g.y())), settle=settle)


def tree_row(kind, i):
    item = ui()._rows[(kind, i)]
    ui()._tree.scrollToItem(item)
    pump(2)
    r = ui()._tree.visualItemRect(item)
    g = ui()._tree.viewport().mapToGlobal(QtCore.QPoint(r.x() + int(r.width() * 0.5), r.center().y()))
    return (float(g.x()), float(g.y()))


def skin_spot(lid):
    """A screen point (global px) whose viewport ray hits the scalp, on the way from the lock's root to the scalp's
    middle on screen: a root at the hairline seen side-on lets the ray pass beside the skin (t110 trace: 0 dabs)."""
    vp = viewer().curViewport()
    scalp = S["node"].node("IN_SCALP").geometry()
    inv = S["node"].parent().worldTransform().inverted()
    root = to_global(spines()[lid]["P"][0])
    mid = to_global(np.array(tuple(scalp.boundingBox().center())))
    w = S["gl"]
    dpr = w.devicePixelRatioF()
    for f in (0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.05):
        gx, gy = root[0] + (mid[0] - root[0]) * f, root[1] + (mid[1] - root[1]) * f
        lp = w.mapFromGlobal(QtCore.QPoint(int(gx), int(gy)))
        d, o = vp.mapToWorld(float(lp.x()) * dpr, float(w.height() - lp.y()) * dpr)
        o, d = o * inv, d.multiplyAsDir(inv)
        pos, nrm, uvw = hou.Vector3(), hou.Vector3(), hou.Vector3()
        if scalp.intersect(o, d, pos, nrm, uvw) >= 0 and nrm.dot(d) < -0.3:
            return (gx, gy)
    return root


def leave_tool():
    for _ in range(3):
        if S["pk"].STATE.tool == "points":
            yield from g_move(empty_spot())
            yield from g_key("esc", settle=800)


# ------------------------------------------------------------------------------------------- 1-12 the panel
@step("full", "scale")
def p01_tabs():
    yield from leave_tool()
    before = undo_labels()
    yield from g_click(widget_global(ui()._fx_tab_buttons[1]), settle=600)
    on_fx = ui()._fx_stack.currentIndex() == 1
    panel_shot("p01_effects_tab")
    yield from g_click(widget_global(ui()._fx_tab_buttons[0]), settle=600)
    check("p01_tabs", on_fx and ui()._fx_stack.currentIndex() == 0 and new_labels(before) == [],
          texts=[b.text() for b in ui()._fx_tab_buttons], new_undo=new_labels(before))


@step("full", "scale")
def p02_add_curl():
    yield from ensure_tab(0)
    yield from g_click(tree_row("group", group_id()), settle=900)
    yield from ensure_tab(1)
    before = undo_labels()
    yield from g_click(widget_global(ui()._fx_tools["add"]), settle=500)
    t = time.perf_counter()
    yield from g_menu_pick("Curl", settle=1500)
    lab = new_labels(before)
    top = ui()._fx_order[0] if ui()._fx_order else None
    e = eff(top) if top is not None else None
    FX["curl"] = top
    check("p02_add_curl_one_step_on_top", e is not None and e.kind == "curl" and e.scope == "group" and
          e.group == group_id() and lab == ["MONO Grooming: Add effect: Curl"] and
          S["c"].selection == ("effect", (top,)), new_undo=lab, top=top, scope=(e.scope, e.group) if e else None,
          selection=S["c"].selection, s=round(time.perf_counter() - t, 2))
    panel_shot("p02_curl_added")


@step("full", "scale")
def p03_eye_solo():
    eid = FX["curl"]
    before = undo_labels()
    yield from g_click(widget_global(row_part("effect", eid, "eye")), settle=1200)
    off = eff(eid).on is False
    yield from g_click(widget_global(row_part("effect", eid, "eye")), settle=1200)
    lab = new_labels(before)
    check("p03_eye_one_step_each", off and eff(eid).on and len(lab) == 2 and all("on / off" in x for x in lab),
          new_undo=lab)
    before = undo_labels()
    yield from g_click(widget_global(row_part("effect", eid, "solo")), settle=1500)
    solo = list(S["c"].solo_ids)
    parm = S["node"].parm("fx_solo").unexpandedString() if S["node"].parm("fx_solo") else None
    bar = ui()._fx_solo_bar.isVisible()
    panel_shot("p03_solo")
    off_btn = next(b for b in ui()._fx_solo_bar.findChildren(QToolButton) if b.text() == "Solo off")
    yield from g_click(widget_global(off_btn), settle=1500)
    check("p03_solo_view_state_no_step", solo == [eid] and (parm or "").strip() == str(eid) and bar and
          S["c"].solo_ids == () and new_labels(before) == [], solo=solo, parm=parm, bar=bar,
          new_undo=new_labels(before))
    before = undo_labels()
    yield from g_click(widget_global(row_part("effect", eid, "eye")), mods=("alt",), settle=1500)
    alone = list(S["c"].solo_ids)
    yield from g_click(widget_global(row_part("effect", eid, "eye")), mods=("alt",), settle=1500)
    check("p03_alt_click_solos_alone", alone == [eid] and S["c"].solo_ids == () and new_labels(before) == [] and
          eff(eid).on, alone=alone, after=list(S["c"].solo_ids), new_undo=new_labels(before))


@step("full", "scale")
def p04_opacity_scrub():
    eid = FX["curl"]
    a = widget_global(row_part("effect", eid, "scrub"))
    before = undo_labels()
    yield from g_drag(line(a, (a[0] - 60, a[1]), 12), settle=1500)
    o1 = eff(eid).opacity
    lab1 = new_labels(before)
    before = undo_labels()
    yield from g_double(widget_global(row_part("effect", eid, "scrub")), settle=600)
    yield from g_key("a", mods=("ctrl",), settle=150)
    ri.type_text("50")
    yield from g_key("enter", settle=1500)
    o2 = eff(eid).opacity
    lab2 = new_labels(before)
    check("p04_scrub_and_type_one_step_each", abs(o1 - 0.7) < 0.03 and len(lab1) == 1 and abs(o2 - 0.5) < 1e-6
          and len(lab2) == 1, drag_opacity=o1, typed_opacity=o2, new_undo=[lab1, lab2])
    panel_shot("p04_opacity")


@step("full", "scale")
def p05_drag_reorder():
    yield from g_click(widget_global(ui()._fx_tools["add"]), settle=500)
    yield from g_menu_pick("Kink", settle=1500)
    FX["kink"] = ui()._fx_order[0]
    eid = FX["curl"]
    length = config_id("length")
    g = widget_global(row_part("effect", eid, "grip"))
    tgt = fx_row("effect", length)
    tb = tgt.mapToGlobal(QtCore.QPoint(tgt.width() // 2, tgt.height() - 3))
    before = undo_labels()
    yield from g_drag(line(g, (g[0], float(tb.y())), 20), ms=25, settle=1600)
    order = [e.id for e in data().effects]
    lab = new_labels(before)
    check("p05_drag_moves_under_length_one_step", order.index(eid) < order.index(length) and
          lab == ["MONO Grooming: Move effect: Curl"], order=order, new_undo=lab)
    panel_shot("p05_reordered")


@step("full", "scale")
def p06_masks_and_paint():
    eid = FX["curl"]
    yield from g_click(widget_global(row_part("effect", eid, "name")), settle=900)
    before = undo_labels()
    yield from g_click(widget_global(ui()._fx_tools["mask"]), settle=500)
    yield from g_menu_pick("Paint mask", settle=1500)
    lab = new_labels(before)
    mid = S["c"].selection[1][0] if S["c"].selection[0] == "effect_mask" else None
    FX["paint"] = mid
    m = data().mask(mid) if mid is not None else None
    check("p06_paint_mask_one_step", m is not None and m.kind == "effect_paint" and m.parent == eid and len(lab) == 1,
          new_undo=lab, mask=mid)
    yield from g_click(widget_global(ui()._tool_cells["paint"]), settle=1500)
    painting = S["c"].paint_layer_id == mid
    S["paint_state"] = viewer().currentState()
    root = skin_spot(S["A"])
    before = undo_labels()
    yield from g_drag(line((root[0] - 15, root[1]), (root[0] + 15, root[1]), 14), ms=30, settle=2500)
    lab = new_labels(before)
    _v, cov = S["ga"].mask_values(S["node"], mid)
    shot("p06_paint")
    yield from g_move(empty_spot())
    yield from g_key("esc", settle=1200)
    from apps.houdini import grooming_paint_state as gpaint
    pst = {k: gpaint.STATS.get(k) for k in ("events", "refused_strokes", "enters", "exits")}
    pst.update(strokes=gpaint.STATS["strokes"][-1:], errors=gpaint.STATS["errors"][-2:], state=S.get("paint_state"))
    check("p06_paint_stroke_on_effect_mask", painting and len(lab) == 1 and float(np.max(cov)) > 0 and
          S["c"].paint_layer_id is None, painting=painting, new_undo=lab, covered=int((np.asarray(cov) > 0).sum()),
          paint=pst, root_px=root, selected=[n.path() for n in hou.selectedNodes()])
    yield from g_click(widget_global(row_part("effect", eid, "name")), settle=900)
    yield from g_click(widget_global(ui()._fx_tools["mask"]), settle=500)
    yield from g_menu_pick("Fill mask", settle=1500)
    fid = S["c"].selection[1][0]
    FX["fill"] = fid
    combo = props_widgets("_Combo", lambda w: w.findData("multiply") >= 0)[0]
    before = undo_labels()
    yield from g_combo_pick(combo, "Multiply", settle=1500)
    check("p06_fill_blend_one_step", data().mask(fid).mode == "multiply" and len(new_labels(before)) == 1,
          new_undo=new_labels(before))
    panel_shot("p06_fill")


@step("full", "scale")
def p07_params():
    eid = FX["curl"]
    yield from g_click(widget_global(row_part("effect", eid, "name")), settle=900)
    sl = next(w for w in props_widgets("_ParamRow") if w.slider.accessibleName() == "Turns").slider
    r = sl.rect()
    x0 = sl.mapToGlobal(QtCore.QPoint(int(r.width() * (sl.value() / 1000.0)), r.height() // 2))
    x1 = sl.mapToGlobal(QtCore.QPoint(int(r.width() * 0.45), r.height() // 2))
    before = undo_labels()
    yield from g_drag(line((float(x0.x()), float(x0.y())), (float(x1.x()), float(x1.y())), 14), settle=1800)
    turns = eff(eid).params["turns_per_cm"]
    lab = new_labels(before)
    warn = next(r["warn"] for r in S["c"].effect_rows(data()) if r["id"] == eid)
    check("p07_turns_drag_one_step_and_warns", turns > 0.3 and len(lab) == 1 and "Dense curl" in warn, turns=turns,
          new_undo=lab)
    seed = next(w for w in props_widgets("_ParamRow") if w.slider.accessibleName() == "Seed")
    ui()._scroll.ensureWidgetVisible(seed)
    pump(3)
    before = undo_labels()
    yield from g_click(widget_global(seed.field), settle=300)
    yield from g_key("a", mods=("ctrl",), settle=150)
    ri.type_text("7")
    yield from g_key("enter", settle=1500)
    check("p07_seed_typed_one_step", eff(eid).seed == 7 and len(new_labels(before)) == 1, seed=eff(eid).seed,
          new_undo=new_labels(before))
    panel_shot("p07_params")


@step("full", "scale")
def p08_influence():
    eid = FX["curl"]
    yield from g_click(widget_global(row_part("effect", eid, "name")), settle=900)
    ramp = props_widgets("RampField")[0]
    ui()._scroll.ensureWidgetVisible(ramp)
    pump(3)
    before = undo_labels()
    yield from g_click(widget_global(ramp, 0.5, 0.6), settle=1500)
    r1 = eff(eid).ramp
    check("p08_ramp_click_adds_key_one_step", r1 is not None and len(r1["keys"]) == 3 and
          len(new_labels(before)) == 1, ramp=r1, new_undo=new_labels(before))
    scope = props_widgets("_Combo", lambda w: w.findText("All locks") >= 0)[0]
    ui()._scroll.ensureWidgetVisible(scope)
    pump(3)
    before = undo_labels()
    yield from g_combo_pick(scope, "All locks", settle=1500)
    check("p08_scope_one_step", eff(eid).scope == "all" and len(new_labels(before)) == 1,
          new_undo=new_labels(before))
    before = undo_labels()
    yield from g_combo_pick(ui()._color_combo, "Influence", settle=1500)
    shown = S["c"].influence_id
    yield from g_combo_pick(ui()._color_combo, "Color by lock", settle=1500)
    check("p08_color_by_influence_view_state", shown == eid and S["c"].influence_id is None and
          new_labels(before) == [], shown=shown, message=ui().message(), new_undo=new_labels(before))
    panel_shot("p08_influence")


@step("full", "scale")
def p09_section():
    yield from ensure_tab(0)
    yield from g_click(tree_row("group", group_id()), settle=900)
    yield from ensure_tab(1)
    yield from g_click(widget_global(row_part("effect", config_id("section"), "name")), settle=1200)
    rows = []

    def setting():
        g = data().group(group_id())
        return g.overrides.get("section") if g else None

    before = undo_labels()
    yield from props_click(lambda b: b.accessibleName() == "Star", settle=1600)
    rows.append({"what": "star", "new_undo": new_labels(before), "setting": setting()})
    before = undo_labels()
    yield from props_click(lambda b: b.toolTip().startswith("Add a key"), settle=1600)
    rows.append({"what": "plus key", "new_undo": new_labels(before), "setting": setting()})
    strip = props_widgets("_KeyStrip")[0]
    if len(strip.keys) < 2:
        check("p09_plus_key_added", False, rows=rows, keys=len(strip.keys))
        return
    a = strip.mapToGlobal(QtCore.QPoint(int(strip._x(strip.keys[1]["u"])), strip.height() // 2 - 6))
    before = undo_labels()
    yield from g_drag(line((float(a.x()), float(a.y())), (float(a.x()) - 40, float(a.y())), 10), settle=1600)
    rows.append({"what": "drag key", "new_undo": new_labels(before), "setting": setting()})
    before = undo_labels()
    yield from props_click(lambda b: b.accessibleName() == "Drawn", settle=1800)
    rows.append({"what": "drawn", "new_undo": new_labels(before), "setting": setting(),
                 "outlines": len(data().sections)})
    ed = props_widgets("_Outline")[0]
    ui()._scroll.ensureWidgetVisible(ed)
    pump(3)
    pts = [list(p) for p in ed.points]
    p0 = ed.mapToGlobal(ed._to_px(pts[0]).toPoint())
    before = undo_labels()
    yield from g_drag(line((float(p0.x()), float(p0.y())), (float(p0.x()) + 10, float(p0.y()) - 6), 8), settle=1600)
    after = data().sections[-1].points if data().sections else None
    rows.append({"what": "outline point", "new_undo": new_labels(before),
                 "moved": after is not None and after[0] != pts[0]})
    ed = props_widgets("_Outline")[0]
    c = ed.mapToGlobal(ed.rect().center())
    p2 = ed.mapToGlobal(ed._to_px(ed.points[4]).toPoint())
    beyond = (float(c.x()) + (float(c.x()) - float(p2.x())) * 0.6, float(c.y()) + (float(c.y()) - float(p2.y())) * 0.6)
    before = undo_labels()
    yield from g_drag(line((float(p2.x()), float(p2.y())), beyond, 12), settle=1600)
    rows.append({"what": "through the centre", "new_undo": new_labels(before), "message": ui().message()})
    before = undo_labels()
    yield from props_click(lambda b: b.text().strip() == "Override mesh", settle=1600)
    rows.append({"what": "override", "new_undo": new_labels(before),
                 "override": (setting() or {}).get("override_mesh")})
    panel_shot("p09_section")
    before = undo_labels()
    yield from props_click(lambda b: b.text().strip() == "Reset", settle=1600)
    rows.append({"what": "reset", "new_undo": new_labels(before), "setting": setting()})
    one = [len(r["new_undo"]) == 1 for r in rows]
    ok = (one[0] and rows[0]["setting"]["keys"][0]["shape"] == "star" and one[1] and
          len(rows[1]["setting"]["keys"]) == 2 and one[2] and one[3] and rows[3]["outlines"] >= 1 and one[4] and
          rows[4]["moved"] and rows[5]["new_undo"] == [] and one[6] and rows[6]["override"] is True and one[7] and
          rows[7]["setting"] is None)
    check("p09_section_one_step_each_and_refusal", ok, rows=rows)


@step("full", "scale")
def p10_lock_properties():
    yield from ensure_tab(0)
    lid = S["ID"]["hair_back_04"]
    yield from g_click(tree_row("locks", lid), settle=1200)
    here = (ui()._props or {}).get("effects_here") or []
    srow = (ui()._props or {}).get("section_row")
    panel_shot("p10_lock")
    name = eff(FX["kink"]).name
    target = props_button(lambda b: b.text().strip() == name)
    ui()._scroll.ensureWidgetVisible(target)
    pump(3)
    yield from g_click(widget_global(target), settle=1400)
    check("p10_effects_on_this_lock_opens_the_effect", bool(here) and srow is not None and
          ui()._fx_stack.currentIndex() == 1 and S["c"].selection == ("effect", (FX["kink"],)) and
          S["c"].reach_from == ("locks", (lid,)), here=[(r["name"], r["why"]) for r in here], section=srow,
          selection=S["c"].selection, reach=S["c"].reach_from)


@step("full", "scale")
def p11_narrow_edit_points():
    lid = S["ID"]["hair_back_04"]
    yield from ensure_tab(0)
    yield from g_click(tree_row("locks", lid), settle=1000)
    yield from g_click(widget_global(ui()._tool_cells["points"]), settle=1800)
    yield from ensure_tab(1)
    pump(4)
    view = ui()._fx_scroll.viewport()
    seen = [w for w in ui()._fx_rows.values() if w.isVisible() and w.mapTo(view, QtCore.QPoint(0, 0)).y() >= 0 and
            w.mapTo(view, QtCore.QPoint(0, w.height())).y() <= view.height()]
    folded = not ui()._tool_bar.isVisible() and ui()._tool_seg.isVisible()
    panel_shot("p11_narrow")
    check("p11_tool_bar_folds_and_the_stack_has_room", (folded or not ui()._narrow) and len(seen) >= 7,
          narrow=ui()._narrow, folded=folded, rows_seen=len(seen), panel_px=ui().width())
    yield from leave_tool()


@step("full", "scale")
def p12_keys_in_stack():
    eid = FX["kink"]
    yield from ensure_tab(1)
    yield from g_click(widget_global(row_part("effect", eid, "name")), settle=900)
    before = undo_labels()
    yield from g_key("f2", settle=500)
    ri.type_text("kinkb2")      # no w / s / f / r / x / j: this PC types through Vietnamese Telex ("wavy" became "ưavy")
    yield from g_key("enter", settle=1500)
    rename = (eff(eid).name, new_labels(before))
    yield from g_click(widget_global(row_part("effect", config_id("clump"), "name")), settle=900)
    before = undo_labels()
    yield from g_key("delete", settle=1200)
    base = (eff(config_id("clump")) is not None, new_labels(before), ui().message())
    yield from g_click(widget_global(row_part("effect", eid, "name")), settle=900)
    before = undo_labels()
    yield from g_key("delete", settle=1500)
    gone = (eff(eid) is None, new_labels(before))
    check("p12_f2_and_del", rename[0] == "kinkb2" and len(rename[1]) == 1 and base[0] and base[1] == [] and
          "base effect" in base[2] and gone[0] and len(gone[1]) == 1, rename=rename, base=base, gone=gone)


# ------------------------------------------------------------------------------------------- 14-18 Section mode
def _hud():
    return dict(S["gps"].STATS.get("hud") or {})


def _scale():
    return S["gps"]._ui_scale()


def _ring_hit(lid, k):
    M, _size = st()._matrix()
    rings = st()._ring_geometry(M)
    if (lid, k) not in rings:
        return None
    ring, _t = rings[(lid, k)]
    s, _w, _z = S["pv"].project(ring, M)
    c = S["pv"].project([handles(lid)[k]], M)[0][0]
    far = int(np.argmax(np.hypot(*(s - c).T)))       # the ring's point farthest from its disc (edge-on: the ends)
    return st()._edit_hit(M, tuple(map(float, s[far])))


def _where():
    return {"tool": S["pk"].STATE.tool, "step": S["pk"].STATE.step, "mode": S["pk"].STATE.mode,
            "state": viewer().currentState(), "running": st() is not None,
            "picks": repr(picks()), "menu": S["gps"].STATS.get("menu", [])[-3:]}


@step("full", "scale")
def s14_u_mode():
    B = S["B"]
    trail = []
    yield from _edit_one(B)
    trail.append(("edit_one", _where()))
    yield from _pick_handles(B, [2])
    yield 600
    trail.append(("picked", _where()))
    yield from g_move(empty_spot())
    yield from g_key("u", settle=1200)
    trail.append(("u", _where()))
    sec = S["pk"].STATE.mode == "section"
    hud = _hud()
    hidden = st() is not None and st().handle is not None and not st().handle.isEnabled()
    ring = _ring_hit(B, 2) if st() is not None else None
    cell = ui()._section_cell.isChecked()
    shot("s14_section")
    panel_shot("s14_section")
    for k in ("w", "w", "m"):
        yield from g_key(k, settle=600)
        trail.append((k, _where()))
    still = S["pk"].STATE.mode == "section"
    yield from g_key("t", settle=1200)
    trail.append(("t", _where()))
    back = S["pk"].STATE.mode
    shown = st() is not None and st().handle is not None and st().handle.isEnabled() and st().handle.visible()
    ring_t = _ring_hit(B, 2) if st() is not None else None
    hud_t = _hud()
    S["s14_trail"] = trail
    log("s14_trail", trail=trail)
    shot("s14_back_to_t")
    check("s14_u_section_hides_handle_t_back", sec and "falloff" in hud and hud.get("mode") == "Section" and hidden
          and ring is not None and ring[0] in ("ring", "grip") and cell and still and back == "move" and shown and
          (ring_t is None or ring_t[0] == "handle") and "falloff" not in hud_t,
          hud=hud, hidden=hidden, ring=repr(ring), cell=cell, still=still, back=back, shown=shown,
          ring_t=repr(ring_t), hud_t=hud_t, keys=S["gps"].STATS.get("keys", [])[-12:], trail=trail)
    for key, mode in (("r", "rotate"), ("e", "scale")):
        yield from g_key("u", settle=900)
        yield from g_key(key, settle=900)
        check(f"s14_{key}_leaves_section", S["pk"].STATE.mode == mode and st() is not None, mode=S["pk"].STATE.mode,
              where=_where())
    # no handle picked: U then T must stay in Edit points (a hidden handle let Houdini's T start its transform tool)
    yield from g_click(empty_spot(), settle=900)
    yield from g_key("u", settle=900)
    parked = S["gps"].STATS.get("handle_parked")
    yield from g_key("t", settle=1200)
    yield from g_key("t", settle=1200)      # T again, in Move with nothing picked (v0.2b: Houdini's transform tool)
    check("s14_t_with_no_picks_stays_in_edit_points", S["pk"].STATE.tool == "points" and st() is not None and
          S["pk"].STATE.mode == "move" and viewer().currentState() == S["gps"].STATE, where=_where(), parked=parked)


def _sdrag(dx_px, mods=(), mid_mods=(), probe=None):
    a = empty_spot()
    pts = line(a, (a[0] + dx_px, a[1]), 20)
    yield from g_move(pts[0])
    yield 120
    for m in mods:
        ri.key_down(m)
        yield 40
    ri.button(True)
    yield 80
    for i, p in enumerate(pts[1:], 1):
        if i == len(pts) // 3:
            for m in mid_mods:
                ri.key_down(m)
                yield 60
        ri.move(*p)
        yield 20
        if probe is not None and i == len(pts) - 3:
            probe["tip"] = QtWidgets.QToolTip.text() if QtWidgets.QToolTip.isVisible() else ""
            probe["hud"] = _hud()
            cur = (st().cur or {}) if st() is not None else {}
            probe["cur"] = {k: v for k, v in cur.items() if k in ("kind", "which", "value")}
    yield 100
    ri.button(False)
    yield 60
    for m in reversed(tuple(mods) + tuple(mid_mods)):
        ri.key_up(m)
        yield 25
    yield 1500


@step("full", "scale")
def s15_drag_anywhere():
    B = S["B"]
    yield from _pick_handles(B, [2])
    yield from g_move(empty_spot())
    yield from g_key("u", settle=900)
    t0 = tilts_deg(B)
    before = undo_labels()
    probe = {}
    yield from _sdrag(70 * _scale(), probe=probe)
    t1 = tilts_deg(B)
    lab = new_labels(before)
    d = t1[2] - t0[2]
    check("s15_drag_tilts_35_one_step", abs(d - 35) <= 1.0 and lab == [S["config"].UNDO_SPINE["tilt"]] and
          "Tilt" in probe.get("tip", "") and probe.get("cur", {}).get("kind") == "sdrag",
          delta_deg=d, new_undo=lab, probe=probe, others=[round(x - y, 3) for x, y in zip(t1, t0)])
    shot("s15_tilted")
    t0 = tilts_deg(B)
    before = undo_labels()
    yield from _sdrag(80 * _scale(), mid_mods=("ctrl",))
    d = tilts_deg(B)[2] - t0[2]
    check("s15_ctrl_snaps_15", abs(d) > 5 and abs(d / 15.0 - round(d / 15.0)) < 1e-3 and len(new_labels(before)) == 1,
          delta_deg=d, new_undo=new_labels(before))
    tb = tilts_deg(B)
    before = undo_labels()
    yield from g_click(empty_spot(), settle=900)
    check("s15_click_empty_no_tilt", tilts_deg(B) == tb and not picks().handles.get(B),
          new_undo=new_labels(before), picks=repr(picks()))


@step("full", "scale")
def s16_width_thickness():
    B = S["B"]
    yield from _pick_handles(B, [2])
    w0, th0 = widths(B, "width"), widths(B, "thick")
    before = undo_labels()
    yield from _sdrag(200 * _scale(), mods=("shift",))
    w1 = widths(B, "width")
    lab_w = new_labels(before)
    before = undo_labels()
    yield from _sdrag(-200 * _scale(), mods=("ctrl", "shift"))
    th1 = widths(B, "thick")
    lab_t = new_labels(before)

    def get(v, k):
        return v[k] if k < len(v) else 1.0
    check("s16_shift_width_x2_ctrl_shift_thick_half", abs(get(w1, 2) / get(w0, 2) - 2.0) < 0.06 and
          abs(get(th1, 2) / get(th0, 2) - 0.5) < 0.02 and lab_w == [S["config"].UNDO_SPINE["width"]] and
          lab_t == [S["config"].UNDO_SPINE["thick"]], width=[w0, w1], thick=[th0, th1], new_undo=[lab_w, lab_t])
    shot("s16_section")


@step("full", "scale")
def s17_falloff():
    B = S["B"]
    yield from _pick_handles(B, [2])
    yield from g_move(empty_spot())
    fo0 = S["pk"].STATE.falloff
    m0 = len(S["gps"].STATS.get("menu", []))
    yield from g_key("bracketright", settle=600)
    yield from g_key("bracketright", settle=900)
    fo = S["pk"].STATE.falloff
    hud = _hud()
    t0 = tilts_deg(B)
    before = undo_labels()
    yield from _sdrag(60 * _scale())
    t1 = tilts_deg(B)
    d = [round(x - y, 2) for x, y in zip(t1, t0)]
    lab = new_labels(before)
    yield from g_key("bracketleft", settle=600)
    yield from g_key("bracketleft", settle=900)
    want = {2: 30.0, 1: 20.0, 3: 20.0, 0: 10.0, 4: 10.0}
    ok = fo == 2 and hud.get("falloff") == "2 handles each side" and len(lab) == 1 and \
        all(abs(d[k] - v) <= 1.0 for k, v in want.items() if k < len(d)) and S["pk"].STATE.falloff == 0
    check("s17_falloff_neighbours_one_step", ok, falloff=fo, hud=hud, delta=d, new_undo=lab,
          keys=S["gps"].STATS["keys"][-12:], menu=S["gps"].STATS.get("menu", [])[-8:], fo0=fo0,
          menu_new=S["gps"].STATS.get("menu", [])[m0:],
          telex_on=any(k[1] in ("ư", "ơ") for k in S["gps"].STATS["keys"][-12:]),
          drags=S["gps"].STATS.get("drags", [])[-2:])


@step("full", "scale")
def s18_unpicked_and_esc():
    B = S["B"]
    S["pk"].update(falloff=0)       # not what s18 checks (UniKey's Telex can leave s17's [ / ] unapplied)
    yield from _pick_handles(B, [2])
    k = 4 if count(B) > 4 else 1
    t0 = tilts_deg(B)
    before = undo_labels()
    a = to_global(handles(B)[k])
    yield from g_drag(line(a, (a[0] + 60 * _scale(), a[1]), 18), ms=20, settle=1600)
    t1 = tilts_deg(B)
    lab = new_labels(before)
    check("s18_drag_from_unpicked_picks_and_tilts_one_step", sorted(picks().handles.get(B, [])) == [k] and
          abs((t1[k] - t0[k]) - 30) <= 1.0 and abs(t1[2] - t0[2]) < 1e-6 and lab == [S["config"].UNDO_SPINE["tilt"]],
          picks=repr(picks()), delta=[round(x - y, 2) for x, y in zip(t1, t0)], new_undo=lab)
    snap = _snap([B])
    e = empty_spot()
    yield from _drag_with_esc(line(e, (e[0] + 80 * _scale(), e[1]), 20), 10)
    check("s18_esc_mid_drag_writes_nothing", _snap([B])["data"] == snap["data"] and undo_labels() == snap["undo"],
          before_esc=S.get("b6_before_esc"), after_esc=S.get("b6_after_esc"), last=S["gps"].STATS["drags"][-1:])
    yield from g_key("t", settle=600)


@step("full", "scale")
def p13_save_reopen():
    yield from leave_tool()
    yield from ensure_tab(1)
    if not S["c"].solo_ids:
        yield from g_click(widget_global(row_part("effect", FX["curl"], "solo")), settle=1200)
    before = data()
    keep = (json.dumps([vars(x) for x in before.effects], default=str), len(before.sections),
            sorted((m.id, m.kind) for m in before.masks))
    path = OUT + "/t110_saved.hiplc"
    hou.hipFile.save(path)
    hou.hipFile.clear(suppress_save_prompt=True)
    pump(6)
    yield 1500
    hou.hipFile.load(path, suppress_save_prompt=True, ignore_load_warnings=True)
    pump(6)
    yield 2500
    node = S["ga"].find_nodes()[0]
    S["node"] = node
    if S["c"].node is None or S["c"].node.path() != node.path():
        S["c"].set_node(node)
    after = S["ga"].read_data(node)
    got = (json.dumps([vars(x) for x in after.effects], default=str), len(after.sections),
           sorted((m.id, m.kind) for m in after.masks))
    solo = node.parm("fx_solo").unexpandedString() if node.parm("fx_solo") else None
    check("p13_save_reopen_keeps_stack_not_solo", got == keep and not (solo or "").strip(), solo=solo,
          effects=len(after.effects), sections=got[1], masks=got[2])
    panel_shot("p13_reopened")
