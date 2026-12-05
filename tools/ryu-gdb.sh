#!/bin/bash
# Run the emulator NRO in the patched Ryujinx under gdb (Xvfb + lavapipe) and print the native
# backtrace of the first fatal signal. .NET uses SIGSEGV internally (null checks), so gdb passes
# SIGSEGV through and the backtrace comes from the final crash. Output: upstream/ryu-gdb.log
# Usage: tools/ryu-gdb.sh   (no arguments; needs out/fm4-nx/fm4_static_recomp-emu.nro, see build-emu-nro.sh)
set -u
P=$HOME/fm4-switch
SD=$HOME/.config/Ryujinx/sdcard
cp "$P/out/fm4-nx/fm4_static_recomp-emu.nro" "$SD/switch/fm4/fm4_static_recomp.nro"
rm -f "$SD"/switch/rex_crash.log "$SD"/logs/*
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json
timeout 600 xvfb-run -a -s "-screen 0 1920x1080x24" gdb -q -batch \
  -ex "set pagination off" -ex "handle SIGSEGV nostop noprint pass" -ex "handle SIGUSR1 nostop noprint pass" \
  -ex "handle SIGUSR2 nostop noprint pass" -ex "handle SIG34 nostop noprint pass" -ex "handle SIG35 nostop noprint pass" \
  -ex run -ex "info threads" -ex "thread apply all bt 8" \
  --args "$P/emu/ryujinx-src/publish/Ryujinx" "$SD/switch/fm4/fm4_static_recomp.nro" > "$P/upstream/ryu-gdb.log" 2>&1
echo "gdb-exit=$?" >> "$P/upstream/ryu-gdb.log"
