#!/bin/bash
# Route reliability batch: N sequential runs of `fm4-run-control.py --route screens` in one private slot dir.
# Usage (on the build server): fm4-route-batch.sh SLOT_DIR DISPLAY COUNT [extra run-control args]
# SLOT_DIR must hold: bin/ (game build), opts.txt (one game option per line), refs/ (menu reference BMPs),
# user.orig/ (pristine save copy). Each run starts from a fresh copy of user.orig, ends 25 s after the race
# starts (or at the first route failure), and the game is stopped by PID. Results: SLOT_DIR/runs/N/ and
# SLOT_DIR/summary.txt (one line per run: number, controller exit code, last controller line).
set -u
SLOT=$(readlink -f "$1"); DISP=$2; COUNT=$3; shift 3
P=$HOME/fm4-switch
cd "$SLOT" || exit 2
mkdir -p runs
printf '#!/bin/bash\nulimit -c unlimited\nexec %s/bin/fm4_static_recomp "$@"\n' "$SLOT" > bin/run-core.sh
chmod +x bin/run-core.sh
mapfile -t OPTS < opts.txt
for i in $(seq 1 "$COUNT"); do
  n=$(printf '%03d' $(( $(ls runs | wc -l) + 1 )))
  rm -rf user shots game.log game.1.log ctl.log route-trace.log run.log windows.json autopilot_track.jsonl
  cp -a user.orig user; : > input.txt; date +%s > start_epoch.txt
  rm -f /tmp/cores/core.*
  FM4_LINUX_BIN=$SLOT/bin/run-core.sh NV=1 NV_DISPLAY=$DISP FM4_RUN_DIR=$SLOT \
    setsid "$P/tools/fm4-linux-run.sh" 1500 "${OPTS[@]}" > /dev/null 2>&1 < /dev/null &
  GP=$!   # setsid makes the launcher a session leader; timeout moves the game to its own group, so signal by session id
  sleep 3
  python3 "$P/tools/fm4-run-control.py" --run-dir . --ref-dir "$SLOT/refs" --route screens --stop-seconds 25 --stop-mode quit \
    --status-every 60 "$@" > ctl.log 2>&1
  rc=$?
  timeout 40 tail --pid=$GP -f /dev/null 2>/dev/null   # the quit sequence ends the game by itself
  pkill -INT -s $GP 2>/dev/null; sleep 5; pkill -KILL -s $GP 2>/dev/null
  mkdir -p runs/$n; cp -a ctl.log route-trace.log run.log game.log game.1.log windows.json shots runs/$n/ 2>/dev/null
  ls /tmp/cores > runs/$n/cores.txt 2>/dev/null
  for c in /tmp/cores/core.*; do [ -e "$c" ] && mv "$c" runs/$n/; done
  echo "$n rc=$rc $(grep -a 'ABORT\|finished' ctl.log | tail -1)" | tee -a summary.txt
done
echo BATCH_DONE
