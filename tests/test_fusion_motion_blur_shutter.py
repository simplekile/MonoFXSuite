"""Shutter forms of the MonoFX Motion Blur Fuse (apps/fusion/Fuses/MonoFX_MotionBlur.fuse).

The block between `-- BEGIN shutter` and `-- END shutter` is plain Lua; Fusion's own fuscript runs it
with tests/fusion/shutter_cases.lua. Skipped where Fusion is not installed.
"""
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FUSE = ROOT / "apps" / "fusion" / "Fuses" / "MonoFX_MotionBlur.fuse"
CASES = ROOT / "tests" / "fusion" / "shutter_cases.lua"
DEFAULT_FUSCRIPT = r"C:\Program Files\Blackmagic Design\Fusion 21\fuscript.exe"


def _fuscript():
    path = os.environ.get("FUSCRIPT") or DEFAULT_FUSCRIPT
    return path if Path(path).is_file() else shutil.which("fuscript")


def _shutter_block():
    m = re.search(r"-- BEGIN shutter\n(.*?)-- END shutter", FUSE.read_text(encoding="utf-8"), re.S)
    assert m, "no shutter block in " + str(FUSE)
    return m.group(1)


def test_shutter_forms():
    fuscript = _fuscript()
    if not fuscript:
        pytest.skip("fuscript (Fusion) not installed")
    assert FUSE.is_file(), FUSE
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "shutter_test.lua"
        script.write_text(_shutter_block() + "\n" + CASES.read_text(encoding="utf-8"), encoding="utf-8")
        run = subprocess.run([fuscript, "-l", "lua", str(script)], capture_output=True, text=True, timeout=60)
    out = run.stdout + run.stderr
    assert run.returncode == 0, out
    assert "\nOK" in out and "FAIL" not in out, out
