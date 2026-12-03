#!/bin/sh
# t98 (B6'): accept_v02b.py in full, then grooming-check on a tilted groom (new / old check), the control, two faults.
# sh run_hython.sh   (run on a quiet machine: t3 is a timing check)
H="C:/Program Files/Side Effects Software/Houdini 22.0.466/bin/hython.exe"
W="E:/01 Dev/products/monofx/MonoFXSuite/.claude/worktrees/grooming-v02b-b1-model-tilt-a468d9"
T="E:/01 Dev/sandbox/claude/grooming/tests/t98_b6_fixes"
B="E:/01 Dev/sandbox/claude/grooming/tests/t79_redraw_network"
T55="E:/01 Dev/sandbox/claude/grooming/tests/t55_e2e/qc/qc_report.json"
REF="E:/01 Dev/sandbox/claude/grooming/project_helen/01_assets/_characters/char_Helen/04_grooming/publish/v006/char_Helen_groom_publish.usd"
export HOUDINI_USER_PREF_DIR="$T/houdini22.0"
export PYTHONDONTWRITEBYTECODE=1
QC="$W/.claude/skills/grooming-check/scripts/qc_metrics.py"
stamp() { echo "$1 $(date +%s)" >> "$T/run_hython.log"; }
stamp start
if [ "$1" != "--qc-only" ]; then
"$H" "$W/tests/houdini/grooming/accept_v02b.py" "$W" "$T/work/helen_v01.hiplc" "$T/accept_all" --base "$B/base7_suite" --base-commit ed7d0de --t55 "$T55" --ref "$REF" --sh020 "$T/work/sh020_t79.hiplc" --sh025 "$T/work/sh025_t79.hiplc" --look "$T/look" > "$T/accept_all.out" 2>&1
stamp accept_done
fi
"$H" "$W/tests/houdini/grooming/t98/make_qc_hips.py" "$W" "$T/work/helen_v01.hiplc" "$T/qc" > "$T/qc/make.out" 2>&1
stamp hips_done
"$H" "$QC" "$W" "$T/qc/qc_tilted.hiplc" "$T/qc/tilted_new" --ref "$REF" > "$T/qc/tilted_new.out" 2>&1
stamp tilted_new
"$H" "$QC" "$W" "$T/qc/qc_control.hiplc" "$T/qc/control_new" --ref "$REF" > "$T/qc/control_new.out" 2>&1
stamp control_new
"$H" "$T/qc_metrics_79b29b3.py" "$W" "$T/qc/qc_tilted.hiplc" "$T/qc/tilted_oldcheck" --ref "$REF" > "$T/qc/tilted_oldcheck.out" 2>&1
stamp tilted_oldcheck
"$H" "$W/tests/houdini/grooming/t98/qc_fault.py" "$W" "$T/qc/qc_tilted.hiplc" "$T/qc/fault_cross" --fault cross --lock hair_back_05 --ref "$REF" > "$T/qc/fault_cross.out" 2>&1
stamp fault_cross
DRAWN=$(python -c "import json;print(json.load(open(r'$T/qc/hips.json'))['drawn'])")
"$H" "$W/tests/houdini/grooming/t98/qc_fault.py" "$W" "$T/qc/qc_tilted.hiplc" "$T/qc/fault_narrow" --fault narrow --lock "$DRAWN" --ref "$REF" > "$T/qc/fault_narrow.out" 2>&1
stamp fault_narrow
echo DONE >> "$T/run_hython.log"
