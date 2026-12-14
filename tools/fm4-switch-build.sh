#!/bin/bash
# M2: build FM4 (fm4-static-recomp, branch switch-port) as a Switch NRO on the build server.
# Needs: the ShiftGlue SDK with the Switch port (upstream/shiftglue-sdk), the NVK build
# (upstream/mesa-sdk), the host rexglue and codegen output (.local/generated, tools/prepare-game.sh
# then release_analysis.py + rexglue codegen). Usage: fm4-switch-build.sh [ninja target...]
# Extra CMake arguments: FM4_CMAKE_ARGS, e.g. -DREXGLUE_SWITCH_HEAP_MB=3072 for the emulator build.
set -euo pipefail
P=$HOME/fm4-switch
FM4=$P/upstream/fm4-static-recomp
SDK=$P/upstream/shiftglue-sdk
TOOLCHAIN=$P/upstream/masseffect-nx/tools/switch/cmake/switch-devkitA64.cmake
# FM4_NX_MESA: another NVK SDK folder (such as a private Mesa build), default upstream/mesa-sdk.
MESA=${FM4_NX_MESA:-$P/upstream/mesa-sdk/opt/devkitpro/portlibs/switch}
CODEGEN=$SDK/out/linux-amd64/Release/rexglue
# FM4_NX_OUT and FM4_NX_CXXFLAGS build a variant in its own folder (CMake takes CXXFLAGS only when
# it configures a new folder), e.g. FM4_NX_OUT=$HOME/fm4-switch/out/fm4-nx-plain FM4_NX_CXXFLAGS=-DREX_PLAIN_STACK.
OUT=${FM4_NX_OUT:-$P/out/fm4-nx}
JOBS=${JOBS:-8}  # the generated code needs about 1-2 GB per compile job

# ccache: shared across out dirs (NOHASHDIR), PCH off (per-dir .pch files never hit); FM4_NO_CCACHE=1 turns it off.
CCACHE_ARGS="-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache -DCMAKE_ASM_COMPILER_LAUNCHER=ccache"
CCACHE_ENV="-e CCACHE_DIR=$P/.ccache -e CCACHE_BASEDIR=$P -e CCACHE_NOHASHDIR=1 -e CCACHE_COMPILERCHECK=content -e CCACHE_MAXSIZE=40G -e CCACHE_SLOPPINESS=time_macros,include_file_mtime,include_file_ctime,pch_defines"
[ -z "${FM4_NO_CCACHE:-}" ] || { CCACHE_ARGS="-DCMAKE_C_COMPILER_LAUNCHER= -DCMAKE_CXX_COMPILER_LAUNCHER= -DCMAKE_ASM_COMPILER_LAUNCHER="; CCACHE_ENV=; }

# rexglue's RUNPATH points at the container path it was built under; give it its runtime library.
podman run --rm --network=none $CCACHE_ENV -v "$P:$P:Z" -w "$P" -e LD_LIBRARY_PATH="$SDK/out/linux-amd64/Release" \
  -e FM4="$FM4" -e SDK="$SDK" -e TOOLCHAIN="$TOOLCHAIN" -e MESA="$MESA" -e CODEGEN="$CODEGEN" \
  -e OUT="$OUT" -e JOBS="$JOBS" -e CCACHE_ARGS="$CCACHE_ARGS" -e CXXFLAGS="${FM4_NX_CXXFLAGS:-}" -e EXTRA="${FM4_CMAKE_ARGS:-}" localhost/fm4-switch-build bash -euo pipefail -c '
    cmake -S "$FM4" -B "$OUT" -G Ninja -DCMAKE_BUILD_TYPE=Release -DREXSDK_DIR="$SDK" \
      -DCMAKE_TOOLCHAIN_FILE="$TOOLCHAIN" -DDEVKITPRO=/opt/devkitpro -DREXGLUE_SWITCH_NVK_SDK="$MESA" \
      -DFM4_STATIC_RECOMP_REXGLUE_CODEGEN="$CODEGEN" $CCACHE_ARGS $EXTRA
    cmake --build "$OUT" -j "$JOBS" -- -k 0 '"${*:-}"'
  '
