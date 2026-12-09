#!/bin/sh
# t97: accept_v02b.py on the checker's worktree. sh run_accept.sh <out> [--only ...]
H="C:/Program Files/Side Effects Software/Houdini 22.0.466/bin/hython.exe"
W="E:/01 Dev/products/monofx/MonoFXSuite/.claude/worktrees/grooming-panel-s-f69c16"
T="E:/01 Dev/sandbox/claude/grooming/tests/t97_independent_check"
B="E:/01 Dev/sandbox/claude/grooming/tests/t79_redraw_network"
T55="E:/01 Dev/sandbox/claude/grooming/tests/t55_e2e/qc/qc_report.json"
export HOUDINI_USER_PREF_DIR="$T/houdini22.0"
export PYTHONDONTWRITEBYTECODE=1
O="$1"; shift
S=$(date +%s)
"$H" "$W/tests/houdini/grooming/accept_v02b.py" "$W" "$T/work/helen_v01.hiplc" "$T/$O" --base "$B/base7_suite" --base-commit ed7d0de --t55 "$T55" --ref "E:/01 Dev/sandbox/claude/grooming/project_helen/01_assets/_characters/char_Helen/04_grooming/publish/v006/char_Helen_groom_publish.usd" --sh020 "$T/work/sh020_t79.hiplc" --sh025 "$T/work/sh025_t79.hiplc" --look "$T/look" "$@" > "$T/$O.out" 2>&1
echo "seconds $(( $(date +%s)-S ))" >> "$T/$O.out"
echo DONE >> "$T/$O.out"
