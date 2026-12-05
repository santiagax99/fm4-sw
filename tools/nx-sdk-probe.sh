#!/bin/bash
# M0 probe: build masseffect-nx's Switch SDK on its own (no game code), against our NVK build,
# to prove that devkitA64, libnx and the Mesa driver fit together. Run on the build server.
# Usage: tools/nx-sdk-probe.sh   (no arguments; JOBS=N sets the parallelism)
set -euo pipefail
ROOT=$HOME/fm4-switch/upstream/masseffect-nx
MESA=$HOME/fm4-switch/upstream/mesa-sdk/opt/devkitpro/portlibs/switch
JOBS=${JOBS:-10}

if ! podman image exists masseffect-nx-build; then
  podman build -t masseffect-nx-build - <<'CONTAINERFILE'
FROM docker.io/devkitpro/devkita64:latest
RUN apt-get update && apt-get install -y --no-install-recommends glslang-tools && rm -rf /var/lib/apt/lists/*
CONTAINERFILE
fi

# Rootless podman: container root is the calling user, so no --user mapping is needed.
PROBE=$HOME/fm4-switch/tools/nx-probe
podman run --rm -v "$ROOT:$ROOT:Z" -v "$MESA:$MESA:ro,Z" -v "$PROBE:$PROBE:ro,Z" -w "$ROOT" \
  -e ROOT="$ROOT" -e MESA="$MESA" -e PROBE="$PROBE" -e JOBS="$JOBS" masseffect-nx-build bash -euo pipefail -c '
    # Via a file: with pipefail, `nm | grep -q` fails when grep exits early and nm gets SIGPIPE.
    /opt/devkitpro/devkitA64/bin/aarch64-none-elf-nm --defined-only "$MESA/lib/libvulkan.a" > /tmp/nvk-syms.txt 2>/dev/null
    if grep -Eq " [BD] nvk_switch_draw$" /tmp/nvk-syms.txt; then
      echo "NVK patches: present"
    else
      echo "NVK patches: MISSING" >&2; exit 1
    fi
    cmake -S "$PROBE" -B out/sdk-nx -G Ninja -DCMAKE_BUILD_TYPE=Release -DREXSDK_DIR="$ROOT/sdk" \
      -DCMAKE_TOOLCHAIN_FILE="$ROOT/tools/switch/cmake/switch-devkitA64.cmake" -DDEVKITPRO=/opt/devkitpro \
      -DREXGLUE_SWITCH_NVK_SDK="$MESA"
    cmake --build out/sdk-nx -j "$JOBS"
  '
