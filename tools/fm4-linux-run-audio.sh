#!/bin/bash
# Copy for the native audio mixer work: run folder out/fm4-linux-run-audio and binary
# out/fm4-linux-audio (paths below that name out/fm4-linux-run mean that folder), so it can run
# beside the other reference runs without sharing the Xvfb screen file or game.log.
# Run the Linux reference build (tools/fm4-linux-build.sh) headless on the build server: Xvfb and
# software Vulkan (lavapipe; the RTX's driver cannot present to Xvfb). Input comes from the script
# file out/fm4-linux-run/input.txt, which the game re-reads when it changes (see
# fm4-static-recomp/src/scripted_input.h), so steps can be appended while it runs. The screen is
# kept in out/fm4-linux-run/Xvfb_screen0; tools/fm4-linux-view.py shows it in a browser.
# Usage: fm4-linux-run.sh [seconds] [extra --option=value ...]. Log: out/fm4-linux-run/run.log;
# the game's own log: out/fm4-linux-run/logs/.
set -u
P=$HOME/fm4-switch
RUN=$P/out/fm4-linux-run-audio
LIMIT=${1:-300}
shift || true
mkdir -p "$RUN/user"
touch "$RUN/input.txt"
cd "$RUN"
FM4_STATIC_RECOMP_INPUT_SCRIPT=$RUN/input.txt \
  VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json \
  timeout --signal=INT "$LIMIT" xvfb-run -a -s "-screen 0 1280x720x24 -fbdir $RUN" \
  "${FM4_LINUX_BIN:-$P/out/fm4-linux-audio/fm4_static_recomp}" --game_data_root="$P/game/disc1" \
  --user_data_root="$RUN/user" --log_file="$RUN/game.log" --fm4_skip_intro=${SKIP_INTRO:-true} \
  --log_guest_output_color_s=5 "$@" > "$RUN/run.log" 2>&1
echo "exit=$?" >> "$RUN/run.log"
