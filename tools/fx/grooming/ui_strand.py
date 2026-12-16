"""Properties › Settings › Thickness ramp: the row under Thickness (2026-12-16), Houdini's ramp parameter (`ui_ramp`, root
left, tip right); the groom's presets come first in the gear's menu (the user, 2026-12-16: no buttons for them):

  Thickness ramp |                              [tools]
  [ the ramp and its point's fields, the panel's whole width ]
  set here, Thick middle                         (reset)

A level without a ramp shows Hair Generate's own taper and no preset marked; its first edit starts from that shape. Every edit
writes the whole ramp once, on release (`set_strand_ramp`, one undo step)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from tools.fx.grooming import strand_width
from tools.fx.grooming.ui_ramp import RampEditor

TIP = ("Thickness along the strand, root (left) to tip (right): Thickness times this. Set nowhere: Hair Generate's own"
       " taper, thinner to a point. A lock takes the whole ramp from its group or All locks, never point by point")
RAMP_TIP = "Thickness along the strand, as Houdini's ramps: every point has its own interpolation to the next"


def _ui():
    from tools.fx.grooming import ui
    return ui


class StrandRampRow(QWidget):
    """`spec` is props["strand_ramp"] (`StrandMixin.strand_ramp_spec`)."""

    def __init__(self, ui, spec: dict, compact: bool, tight: bool) -> None:
        super().__init__()
        U = _ui()
        self.ui, self.z = ui, ui.z
        z = self.z
        self.setObjectName("StrandRampRow")
        self.setProperty("setting", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(z.px(4), z.px(4), z.px(2), z.px(6))
        outer.setSpacing(z.px(4))
        self._name = U._label(strand_width.RAMP_LABEL, "body")
        self._name.setProperty("parmlabel", True)
        self._name.setToolTip(TIP)
        self._name.setAlignment((Qt.AlignmentFlag.AlignLeft if tight else Qt.AlignmentFlag.AlignRight)
                                | Qt.AlignmentFlag.AlignVCenter)
        self._mark = QLabel()
        self._mark.setObjectName("SetMark")
        self._mark.setFixedHeight(max(16, z.px(18)))
        hold = QWidget()
        hold.setFixedWidth(U._mark_width(z, "group"))
        hl = QHBoxLayout(hold)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self._mark, 0, Qt.AlignmentFlag.AlignCenter)
        title = QWidget()
        hh = QHBoxLayout(title)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(z.px(4 if tight else 6 if compact else 10))
        column = 0 if tight else U.label_width(z, compact)
        if column:
            self._name.setFixedWidth(column)
        hh.addWidget(self._name)
        hh.addWidget(hold)
        hh.addStretch(1)
        self.curve = RampEditor(ui, spec.get("value") or strand_width.preset(strand_width.TAPER_NAME), 1.0,
                                lambda r: self.ui._fire("set_strand_ramp", r), title=title, name=strand_width.RAMP_LABEL,
                                presets={n: (strand_width.preset(n), strand_width.PRESET_TIPS[n]) for n in strand_width.PRESETS}, tip=RAMP_TIP,
                                label_px=column, gap_px=2 * hh.spacing() + hold.width() if column else 0)
        outer.addWidget(self.curve)
        foot = QWidget()
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(z.px(4))
        self.source = U._label("", "small")
        self.source.setWordWrap(True)
        self.source.setMinimumWidth(z.px(40))
        fl.addWidget(self.source, 1)
        self._reset = QToolButton()
        self._reset.setObjectName("SetReset")
        self._reset.setIcon(U._lucide_icon("rotate-ccw", z.px(14)))
        self._reset.setProperty("flat", True)
        self._reset.setAccessibleName("Reset thickness ramp")
        side = max(24, z.px(28))
        self._reset.setFixedSize(side, side)
        self._reset.clicked.connect(lambda: self.ui._fire("reset_strand_ramp"))
        foot.setMinimumHeight(side)         # the row keeps its height when Reset comes and goes
        fl.addWidget(self._reset)
        outer.addWidget(foot)
        self.update_from(spec)

    def update_from(self, spec: dict) -> None:
        """The same row with other values, no widget made again."""
        mark, own, value = spec.get("mark") or "", bool(spec.get("own")), spec.get("value")
        self._mark.setFixedWidth(_ui()._mark_width(self.z, mark))
        for w, prop, val in ((self._mark, "mark", mark), (self._name, "own", own)):
            if w.property(prop) != val:
                w.setProperty(prop, val)
                w.style().unpolish(w)
                w.style().polish(w)
        self.curve.unset = value is None or bool(spec.get("mixed"))
        self.curve.show_keys((value or strand_width.preset(strand_width.TAPER_NAME))["keys"])
        self.source.setText(self.words(spec, None if self.curve.unset else self.curve.preset_name()))
        self.source.setToolTip(TIP)
        self._reset.setVisible(own and mark != "some")
        self._reset.setToolTip("Reset: take the ramp from the levels below again")

    @staticmethod
    def words(spec: dict, preset: str | None = None) -> str:
        below = spec.get("below")
        n = len(below["groups"]) + len(below["locks"]) if below else 0
        shape = f", {preset}" if preset else ""
        tail = shape + (f"; {n} below set their own" if n else "")
        if spec.get("mark") == "some":
            k, m = spec["set_on"]
            return f"set on {k} of {m}" + (", mixed" if spec.get("mixed") else shape)
        if spec.get("mixed"):
            return "mixed"
        if spec.get("own"):
            return "set here" + tail
        name = spec.get("source_name") or "All locks"
        return (name if spec.get("source") == "builtin" else f"from {name}") + tail


__all__ = ["StrandRampRow", "TIP"]
