#!/bin/bash
# Run the FM4 NRO in Eden on the headless build server (SDL offscreen, OpenGL through EGL on the
# host GPU; eden-cli's Vulkan window needs a real X11/Wayland window). Eden keeps running after the
# game crashes, so the run stops as soon as a crash shows up, or after the time limit.
# Usage: emu-run.sh [seconds] [extra game args...]
# Output: upstream/emu-run.log (Eden), the game's logs under the emulated SD
# (sdmc/switch/rex_*.log, sdmc/switch/fm4/user).
set -u
P=$HOME/fm4-switch
LIMIT=${1:-300}
shift || true
SD=$HOME/.local/share/eden/sdmc/switch
NRO=$SD/fm4/fm4_static_recomp.nro
LOG=$P/upstream/emu-run.log
cp "$P/out/fm4-nx/fm4_static_recomp.nro" "$NRO"
rm -f "$SD"/rex_crash.log "$LOG"
cd "$P/emu/eden"
# argv[0] as hbloader would pass it, so the game finds game/ and user/ beside the NRO.
SDL_VIDEODRIVER=offscreen ./bin/eden-cli -g "$NRO" -p "sdmc:/switch/fm4/fm4_static_recomp.nro $*" \
  > "$LOG" 2>&1 &
EMU=$!
result=timeout
for ((t = 0; t < LIMIT; t += 2)); do
  sleep 2
  if ! kill -0 "$EMU" 2>/dev/null; then result=exited; break; fi
  if [ -f "$SD/rex_crash.log" ] || grep -q "ExceptionRaised\|Userspace PANIC" "$LOG"; then
    sleep 3  # let the game finish writing its crash report
    result=crashed
    break
  fi
done
kill -INT "$EMU" 2>/dev/null; sleep 2; kill -KILL "$EMU" 2>/dev/null
echo "emu-exit=$result after ${t}s" >> "$LOG"
