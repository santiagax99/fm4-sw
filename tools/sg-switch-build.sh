#!/bin/bash
# M1: build the ShiftGlue SDK (branch switch-port) for Switch through tools/nx-probe, against our
# NVK build. Run on the build server. Usage: sg-switch-build.sh [ninja target...]
set -euo pipefail
P=$HOME/fm4-switch
SDK=$P/upstream/shiftglue-sdk
TOOLCHAIN=$P/upstream/masseffect-nx/tools/switch/cmake/switch-devkitA64.cmake
MESA=$P/upstream/mesa-sdk/opt/devkitpro/portlibs/switch
PROBE=$P/tools/nx-probe
OUT=$P/out/sg-nx
JOBS=${JOBS:-10}
mkdir -p "$OUT"

# Rootless podman: container root is the calling user, so no --user mapping is needed.
podman run --rm --network=none -v "$P:$P:Z" -w "$P" \
  -e SDK="$SDK" -e TOOLCHAIN="$TOOLCHAIN" -e MESA="$MESA" -e PROBE="$PROBE" -e OUT="$OUT" -e JOBS="$JOBS" \
  masseffect-nx-build bash -euo pipefail -c '
    cmake -S "$PROBE" -B "$OUT" -G Ninja -DCMAKE_BUILD_TYPE=Release -DREXSDK_DIR="$SDK" \
      -DCMAKE_TOOLCHAIN_FILE="$TOOLCHAIN" -DDEVKITPRO=/opt/devkitpro -DREXGLUE_SWITCH_NVK_SDK="$MESA" -DPROBE_SDK_LINK=fh1
    cmake --build "$OUT" -j "$JOBS" -- -k 0 '"${*:-}"'
  '
