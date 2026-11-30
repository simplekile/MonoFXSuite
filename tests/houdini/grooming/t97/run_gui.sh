#!/bin/sh
# t97: GUI Houdini on the secondary monitor, shared gui.lock, own pref dir, REAL input (the user approved it by
# starting this session). Kills only the process it started.
#   sh run_gui.sh <out> <script: accept|t97> <run> <uiscale %: ""|100|125|150> [steps]
O="$1"; WHICH="$2"; RUNK="$3"; UIS="$4"; STEPS="$5"
T="E:/01 Dev/sandbox/claude/grooming/tests/t97_independent_check"
W="E:/01 Dev/products/monofx/MonoFXSuite/.claude/worktrees/grooming-panel-s-f69c16"
OUT="$T/gui/$O"
LOCK="E:/01 Dev/sandbox/claude/grooming/tests/gui.lock"
HOU='C:\Program Files\Side Effects Software\Houdini 22.0.466\bin\houdini.exe'
WHO="t97 independent check GUI (checker session)"
if [ -f "$LOCK" ]; then echo "busy: gui.lock held by $(cat "$LOCK")"; exit 1; fi
echo "$WHO pid=starting $(date +%H:%M:%S)" > "$LOCK"
PREF="$T/houdini_gui/houdini22.0"
case "$(basename "$PREF")" in houdini22.0) ;; *) echo refused; rm -f "$LOCK"; exit 2 ;; esac
mkdir -p "$OUT" "$PREF"
if [ "$WHICH" = accept ]; then SCRIPT="$W/tests/houdini/grooming/accept_v02b_gui.py"; else SCRIPT="$T/t97_gui.py"; fi
export ACCEPT_SUITE="$W" ACCEPT_SCENE="$T/work/helen_gui.hiplc" ACCEPT_OUT="$OUT" ACCEPT_RUN="$RUNK" ACCEPT_STEPS="$STEPS"
[ -n "$UIS" ] && export HOUDINI_UISCALE="$UIS"
export HOUDINI_USER_PREF_DIR="$(cygpath -w "$PREF")"
export HOUDINI_NO_START_PAGE_SPLASH=1 HOUDINI_ANONYMOUS_STATISTICS=0 PYTHONDONTWRITEBYTECODE=1
export HOUDINI_PATH="$(cygpath -w "$W");&"
export PYTHONPATH="$(cygpath -w "$W");$(cygpath -w "$W/packages/monofx_pipeline_common/src")"
LOG="$OUT/accept_gui_log.jsonl"
SCRIPTW=$(cygpath -w "$SCRIPT")
PID=$(powershell -NoProfile -Command "(Start-Process -FilePath '$HOU' -ArgumentList '-foreground','\"$SCRIPTW\"' -PassThru).Id")
echo "$WHO pid=$PID $(date +%H:%M:%S)" > "$LOCK"
echo "pid $PID" | tee "$OUT/pid.txt"
for i in $(seq 1 140); do
  grep -q '"DONE"' "$LOG" 2>/dev/null && break
  tasklist //FI "PID eq $PID" | grep -q "$PID" || { echo "houdini exited"; break; }
  sleep 4
done
sleep 2
taskkill //F //PID $PID >/dev/null 2>&1
rm -f "$LOCK"
echo "killed $PID, lock removed"
tail -c 1200 "$LOG"
