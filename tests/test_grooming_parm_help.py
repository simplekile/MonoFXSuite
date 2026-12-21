"""W1 (note 59): every shown parm of MONO Grooming has help in the artist's words, every hidden one says "Internal",
and the node's Help section (F1) is made from the same words. `build_hda` needs hou: a stub that records parm
templates stands in for it, so this runs without Houdini (hython builds the real HDA from the same code)."""
from __future__ import annotations

import importlib
import sys
import types

import pytest


class _Template:
    def __init__(self, kind: str, name: str, label: str = "", *args, **kwargs) -> None:
        self.kind, self._name, self._label = kind, name, label
        self._help = kwargs.get("help", "")
        self._hidden = False
        self._children: list[_Template] = []

    # the hou.ParmTemplate calls build_hda makes
    def name(self) -> str:
        return self._name

    def label(self) -> str:
        return self._label

    def help(self) -> str:
        return self._help

    def setHelp(self, text: str) -> None:  # noqa: N802
        self._help = text

    def hide(self, on: bool) -> None:
        self._hidden = bool(on)

    def isHidden(self) -> bool:  # noqa: N802
        return self._hidden

    def setJoinWithNext(self, on: bool) -> None:  # noqa: N802
        pass

    def type(self):
        return "Folder" if self.kind == "Folder" else "Parm"

    def addParmTemplate(self, t) -> None:  # noqa: N802
        self._children.append(t)

    def parmTemplates(self):  # noqa: N802
        return tuple(self._children) if self.kind == "Folder" else None


class _Group:
    def __init__(self) -> None:
        self._entries: list[_Template] = []

    def append(self, t) -> None:
        self._entries.append(t)

    def entries(self):
        return tuple(self._entries)

    def replace(self, name, t) -> None:
        pass   # the stub's templates are the group's own objects: setHelp already changed them


class _Anything:
    def __getattr__(self, name):
        return _Anything()

    def __call__(self, *a, **k):
        return _Anything()


def _stub_hou() -> types.ModuleType:
    hou = types.ModuleType("hou")
    hou.ParmTemplateGroup = _Group
    for kind in ("Menu", "Int", "Float", "Toggle", "Button", "String", "Data", "Folder"):
        setattr(hou, f"{kind}ParmTemplate", (lambda k: lambda *a, **kw: _Template(k, *a, **kw))(kind))
    hou.parmTemplateType = types.SimpleNamespace(Folder="Folder")
    for name in ("folderType", "scriptLanguage", "dataParmType", "parmLook", "parmNamingScheme"):
        setattr(hou, name, _Anything())
    return hou


@pytest.fixture
def build_hda(monkeypatch):
    monkeypatch.setitem(sys.modules, "hou", _stub_hou())
    monkeypatch.delitem(sys.modules, "tools.fx.grooming.build_hda", raising=False)
    mod = importlib.import_module("tools.fx.grooming.build_hda")
    yield mod
    sys.modules.pop("tools.fx.grooming.build_hda", None)


def _all(build_hda):
    return list(build_hda._walk(build_hda._parm_templates().entries()))


def test_every_shown_parm_has_artist_help_and_every_hidden_one_says_internal(build_hda) -> None:
    templates = _all(build_hda)
    assert len(templates) > 50
    shown = [t for t, _f in templates if not t.isHidden()]
    assert len(shown) >= 35
    for t in shown:
        assert len(t.help()) >= 40 and not t.help().startswith(build_hda.INTERNAL), t.name()
    for t, _f in templates:
        if t.isHidden():
            assert t.help().startswith(build_hda.INTERNAL), t.name()


def test_a_shown_parm_without_help_stops_the_build(build_hda, monkeypatch) -> None:
    monkeypatch.delitem(build_hda.PARM_HELP, "cross_spread")
    with pytest.raises(KeyError, match="cross_spread"):
        build_hda._parm_templates()
    monkeypatch.setitem(build_hda.PARM_HELP, "cross_spread", build_hda.INTERNAL + "hidden words on a shown parm")
    with pytest.raises(ValueError, match="cross_spread"):
        build_hda._parm_templates()


def test_no_help_entry_names_a_parm_the_node_does_not_have(build_hda) -> None:
    names = {t.name() for t, _f in _all(build_hda)}
    assert set(build_hda.PARM_HELP) == names


def test_the_help_section_is_made_from_the_same_words(build_hda) -> None:
    text = build_hda.help_section()
    assert text.startswith("= MONO Grooming =") and "#type: node" in text and "#context: sop" in text
    assert "@inputs" in text and "@outputs" in text and "@parameters" in text and "== Advanced ==" in text
    for t, _f in _all(build_hda):
        if t.isHidden():
            assert f"#id: {t.name()}\n" not in text
        else:
            assert f"{t.label()}:\n    #id: {t.name()}\n\n    {build_hda.PARM_HELP[t.name()]}\n" in text
    for label in build_hda.INPUT_LABELS:
        assert f"{label}:\n    " in text
