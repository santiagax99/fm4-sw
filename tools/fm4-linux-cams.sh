#!/bin/bash
# Race camera views on the laptop reference, in its own run folder out/fm4-linux-run-gpu
# (the save is copied from out/fm4-linux-run/user once), so it does not share game.log with
# tools/fm4-linux-run.sh. The window opens on $DISPLAY (default :0, the laptop's screen, so it can
# be watched) with the system's Vulkan driver (the laptop's Intel GPU; LAVAPIPE=1: lavapipe);
# XVFB=1 runs it under xvfb-run with lavapipe instead. Screenshots are the guest output, taken by
# the game itself (scripted input's "<script>.shot" request), whatever the window shows.
# Presses A every $STEP s from 15 s until $RACE s (title, brightness, menus), then BACK (camera:
# cockpit, hood, bumper, chase near, chase far) every $CAM s from $RACE; a screenshot $SHOT s
# after each BACK and one at $RACE. With RACE unset (exploring) it only presses A and takes a
# screenshot every 10 s. On the laptop the race starts at about 240 s.
# SAVE_SRC=dir: a fresh user folder whose profile (user/B13EBABEBABEBABE) is that dir's contents.
# INPUT=file: that scripted input instead (screenshots every 10 s).
# Usage: [RACE=s] [LIMIT=s] [STEP=s] [CAM=s] [SHOT=s] [GAME_ROOT=dir] [RUN_DIR=dir] [SAVE_SRC=dir]
#        [INPUT=file] fm4-linux-cams.sh name [--option=value ...]
# Output: out/ref-gpu/<name>/: NNN.png (seconds), game.log (with the GPU profile), run.log.
set -u
P=$HOME/fm4-switch; RUN=${RUN_DIR:-$P/out/fm4-linux-run-gpu}; OUT=$P/out/ref-gpu/$1; shift
STEP=${STEP:-10}; CAM=${CAM:-25}; SHOT=${SHOT:-15}; LIMIT=${LIMIT:-300}
mkdir -p "$RUN" "$OUT"; rm -f "$OUT"/*.png "$OUT"/*.bmp "$RUN"/game*.log "$RUN/input.txt.shot"
if [ -n "${SAVE_SRC:-}" ]; then
  rm -rf "$RUN/user"; cp -a "$P/out/fm4-linux-run/user" "$RUN/user"
  rm -rf "$RUN/user/B13EBABEBABEBABE"; mkdir -p "$RUN/user/B13EBABEBABEBABE"
  cp -a "$SAVE_SRC"/. "$RUN/user/B13EBABEBABEBABE/"
fi
[ -d "$RUN/user" ] || cp -a "$P/out/fm4-linux-run/user" "$RUN/user"
times=()
if [ -n "${INPUT:-}" ]; then
  cp "$INPUT" "$RUN/input.txt"; times=($(seq 10 10 $((LIMIT - 5))))
else
{
  last=${RACE:-$((LIMIT - 20))}
  for t in $(seq 15 "$STEP" "$last"); do echo "$t 0.2 A"; done
  if [ -n "${RACE:-}" ]; then
    times+=("$RACE")
    for i in 1 2 3 4 5; do
      t=$((RACE + i * CAM)); echo "$t 0.2 BACK"; times+=("$((t + SHOT))")
    done
  else
    times=($(seq 10 10 $((LIMIT - 5))))
  fi
} > "$RUN/input.txt"
fi
cd "$RUN"
run=(timeout --signal=INT "$LIMIT")
if [ "${XVFB:-0}" = 1 ]; then run+=(xvfb-run -a -s "-screen 0 1280x720x24"); LAVAPIPE=1; fi
[ "${LAVAPIPE:-0}" = 1 ] && export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json
FM4_STATIC_RECOMP_INPUT_SCRIPT=$RUN/input.txt DISPLAY=${DISPLAY:-:0} "${run[@]}" \
  "${FM4_LINUX_BIN:-$P/out/fm4-linux/fm4_static_recomp}" --game_data_root="${GAME_ROOT:-$P/game/disc1}" \
  --user_data_root="$RUN/user" --log_file="$RUN/game.log" --fm4_skip_intro=true --fullscreen=false \
  --fh1_native_gpu_profile=true --fh1_native_stats_frames=50 "$@" > "$RUN/run.log" 2>&1 &
prev=0
for t in "${times[@]}"; do
  sleep $((t - prev)); prev=$t
  name=$(printf %03d "$t")
  echo "$OUT/$name.bmp" > "$RUN/input.txt.shot"
  (sleep 5; [ -f "$OUT/$name.bmp" ] && convert "$OUT/$name.bmp" "$OUT/$name.png" && rm "$OUT/$name.bmp") &
done
wait
cp "$RUN"/game*.log "$RUN/run.log" "$RUN/input.txt" "$OUT/"
