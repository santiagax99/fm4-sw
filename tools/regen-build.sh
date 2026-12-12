#!/bin/bash
# Rebuild host rexglue, regenerate FM4 code, rebuild both NROs (emulator + console variants).
# Usage: tools/regen-build.sh   (no arguments; run on the build server)
set -uo pipefail
P=$HOME/fm4-switch
podman run --rm --network=none -v $P:/work:Z -w /work/upstream/shiftglue-sdk localhost/fm4-host-tools \
  cmake --build out/build/linux-amd64 --config Release --target rexglue -j10 | tail -1 || exit 1
podman run --rm --network=none -v $P:$P:Z -e LD_LIBRARY_PATH=$P/upstream/shiftglue-sdk/out/linux-amd64/Release \
  -w $P/upstream/fm4-static-recomp localhost/fm4-host-tools \
  ../shiftglue-sdk/out/linux-amd64/Release/rexglue codegen .local/generated/rev1/fm4_manifest.toml | tail -2 || exit 1
$P/tools/build-emu-nro.sh
