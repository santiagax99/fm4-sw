#!/bin/bash
# Run the Linux reference build (tools/fm4-linux-build.sh) headless on the build server: Xvfb and
# software Vulkan (lavapipe; the RTX's driver cannot present to Xvfb). Input comes from the script
# file out/fm4-linux-run/input.txt, which the game re-reads when it changes (see
# fm4-static-recomp/src/scripted_input.h), so steps can be appended while it runs. The screen is
# kept in out/fm4-linux-run/Xvfb_screen0; tools/fm4-linux-view.py shows it in a browser.
# Usage: fm4-linux-run.sh [seconds] [extra --option=value ...]. Log: out/fm4-linux-run/run.log;
# the game's own log: out/fm4-linux-run/logs/. FM4_RUN_DIR picks another run directory.
# NV=1 renders on the RTX 3070 instead: a rootless Xorg with the nvidia driver and a 1280x720 virtual
# screen on :7 (tools/xorg-nv.conf, started if not up), ~115 fps in a race. Screenshot it with
# DISPLAY=:7 tools/x11-shot.py shot.png. Several games at once: give each its own FM4_RUN_DIR and
# NV_DISPLAY (:7, :8, :9, ...); each display is its own rootless Xorg on the same RTX, so windows never
# overlap and screenshots stay per game.
set -u
P=$HOME/fm4-switch
RUN=${FM4_RUN_DIR:-$P/out/fm4-linux-run}
LIMIT=${1:-300}
shift || true
mkdir -p "$RUN/user"
touch "$RUN/input.txt"
cd "$RUN"
free_gb=$(( $(df -Pk "$RUN" | awk 'NR==2{print $4}') / 1048576 ))
if [ "$free_gb" -lt "${FM4_MIN_FREE_GB:-30}" ]; then
  echo "fm4-linux-run: only $free_gb GB free on the disk of $RUN, need ${FM4_MIN_FREE_GB:-30} GB; delete old run folders first" >&2
  exit 1
fi
# XVFB=0 runs on $DISPLAY (a real screen) with the system's Vulkan driver instead; LAVAPIPE=1
# forces lavapipe there too. Under xvfb-run (the default) lavapipe is the only driver that presents.
run=(timeout --signal=INT "$LIMIT")
if [ "${NV:-0}" = 1 ]; then
  D=${NV_DISPLAY:-:7}; XVFB=0; export DISPLAY=$D
  if ! xdpyinfo >/dev/null 2>&1; then
    X=$P/out/xorg-nv; mkdir -p "$X"
    # A seat other than seat0 keeps Xorg off the VTs, so it runs without root (video group for /dev/dri).
    setsid /usr/lib/xorg/Xorg "$D" -seat "seat-fm4${D#:}" -config "$P/tools/xorg-nv.conf" -logfile "$X/Xorg.${D#:}.log" \
      -noreset -nolisten tcp > "$X/xorg${D#:}.out" 2>&1 < /dev/null &
    for _ in 1 2 3 4 5 6 7 8 9 10; do sleep 1; xdpyinfo >/dev/null 2>&1 && break; done
  fi
fi
if [ "${XVFB:-1}" = 1 ]; then
  run+=(xvfb-run -a -s "-screen 0 1280x720x24 -fbdir $RUN"); LAVAPIPE=1
fi
[ "${LAVAPIPE:-0}" = 1 ] && export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json
FM4_STATIC_RECOMP_INPUT_SCRIPT=$RUN/input.txt "${run[@]}" \
  "${FM4_LINUX_BIN:-$P/out/fm4-linux/fm4_static_recomp}" --game_data_root="${FM4_GAME_ROOT:-$P/game/disc1}" \
  --user_data_root="$RUN/user" --log_file="$RUN/game.log" --fm4_skip_intro=${SKIP_INTRO:-true} --fullscreen=false \
  --log_guest_output_color_s=5 "$@" > "$RUN/run.log" 2>&1
echo "exit=$?" >> "$RUN/run.log"
# NV=1: no window manager repaints the root after the game window closes, so the last game frame
# would stay on the display (and in the web view) as if it hung; clear it.
[ "${NV:-0}" = 1 ] && xsetroot -solid '#1a1a1a' 2>/dev/null
