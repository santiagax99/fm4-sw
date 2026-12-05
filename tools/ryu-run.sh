#!/bin/bash
# Run the emulator NRO in the patched Ryujinx (tools/build-ryujinx.sh) on the headless build server:
# Xvfb display, software Vulkan (lavapipe). Stops on a crash, when Ryujinx exits, or after the
# time limit; the last frame goes to upstream/ryu-screen.png. Usage: ryu-run.sh [seconds]. Logs: ~/.config/Ryujinx/Logs, game log
# ~/.config/Ryujinx/sdcard/logs, crash report ~/.config/Ryujinx/sdcard/switch/rex_crash.log.
set -u
P=$HOME/fm4-switch
LIMIT=${1:-600}
SD=$HOME/.config/Ryujinx/sdcard
cp "$P/out/fm4-nx/fm4_static_recomp-emu.nro" "$SD/switch/fm4/fm4_static_recomp.nro"
rm -f "$SD"/switch/rex_crash.log "$SD"/switch/rex_stderr.log "$SD"/logs/*
start=$(date +%s)
# lavapipe: the RTX's driver cannot present to Xvfb.
DOTNET_DbgEnableMiniDump=1 DOTNET_DbgMiniDumpType=1 DOTNET_DbgMiniDumpName=$P/upstream/ryu-core/core.%p \
  VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json \
  xvfb-run -a -s "-screen 0 1920x1080x24 -fbdir $P/upstream" \
  "$P/emu/ryujinx-src/publish/Ryujinx" "$SD/switch/fm4/fm4_static_recomp.nro" > "$P/upstream/ryu-run.log" 2>&1 &
RUN=$!
result=timeout
for ((t = 0; t < LIMIT; t += 3)); do
  sleep 3
  L=$(ls -t "$HOME"/.config/Ryujinx/Logs/*.log 2>/dev/null | head -1)
  if ! kill -0 "$RUN" 2>/dev/null; then result=exited; break; fi
  if [ -f "$SD/switch/rex_crash.log" ] ||
     { [ -n "$L" ] && [ "$(stat -c %Y "$L")" -ge "$start" ] && grep -qE "Unhandled exception|Fatal error" "$L"; }; then
    sleep 3; result=crashed; break
  fi
done
# Ryujinx renames its main thread (HLE.GuestThread), so match the binary path at the start of the
# command line, which also never matches this script or the ssh shell that runs it.
BIN="^$P/emu/ryujinx-src/publish/Ryujinx"
# The last frame on the virtual screen (Xvfb -fbdir keeps it as an XWD file).
python3 "$P/tools/xwd2png.py" "$P/upstream/Xvfb_screen0" "$P/upstream/ryu-screen.png" 2>/dev/null
pkill -INT -f "$BIN"; sleep 3; pkill -KILL -f "$BIN"
echo "ryu-exit=$result after ${t}s" >> "$P/upstream/ryu-run.log"
