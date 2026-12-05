#!/bin/bash
# Build the emulator variant of the NRO (3 GB heap, for use with the sdmc:/rex_emulator marker)
# as out/fm4-nx/fm4_static_recomp-emu.nro, then put the build back to the console settings.
# Usage: tools/build-emu-nro.sh   (no arguments; run on the build server)
set -euo pipefail
P=$HOME/fm4-switch
FM4_CMAKE_ARGS=-DREXGLUE_SWITCH_HEAP_MB=3072 "$P/tools/fm4-switch-build.sh"
cp "$P/out/fm4-nx/fm4_static_recomp.nro" "$P/out/fm4-nx/fm4_static_recomp-emu.nro"
FM4_CMAKE_ARGS=-DREXGLUE_SWITCH_HEAP_MB=1024 "$P/tools/fm4-switch-build.sh"
ls -la "$P"/out/fm4-nx/*.nro
