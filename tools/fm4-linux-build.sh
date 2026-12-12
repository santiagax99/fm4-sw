#!/bin/bash
# Reference build: FM4 (fm4-static-recomp, same sources as the Switch port) as a Linux x86-64
# executable on the build server, to compare its behaviour with the console's at the same step.
# Needs the host rexglue and the codegen output, as fm4-switch-build.sh. Usage: fm4-linux-build.sh
# [ninja target...]. Output: out/fm4-linux/fm4_static_recomp.
set -euo pipefail
P=$HOME/fm4-switch
FM4=$P/upstream/fm4-static-recomp
SDK=$P/upstream/shiftglue-sdk
CODEGEN=$SDK/out/linux-amd64/Release/rexglue
# FM4_LINUX_OUT and FM4_LINUX_CXXFLAGS build a variant beside the reference, for example
# FM4_LINUX_OUT=$HOME/fm4-switch/out/fm4-linux-plain FM4_LINUX_CXXFLAGS=-DREX_PLAIN_STACK.
OUT=${FM4_LINUX_OUT:-$P/out/fm4-linux}
JOBS=${JOBS:-10}  # the generated code needs about 1-2 GB per compile job

# ccache: shared across out dirs (NOHASHDIR), PCH off (per-dir .pch files never hit); FM4_NO_CCACHE=1 turns it off.
CCACHE_ARGS="-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache"
CCACHE_ENV="-e CCACHE_DIR=$P/.ccache -e CCACHE_BASEDIR=$P -e CCACHE_NOHASHDIR=1 -e CCACHE_COMPILERCHECK=content -e CCACHE_MAXSIZE=40G -e CCACHE_SLOPPINESS=time_macros,include_file_mtime,include_file_ctime,pch_defines"
[ -z "${FM4_NO_CCACHE:-}" ] || { CCACHE_ARGS="-DCMAKE_C_COMPILER_LAUNCHER= -DCMAKE_CXX_COMPILER_LAUNCHER="; CCACHE_ENV=; }

podman run --rm --network=none $CCACHE_ENV -v "$P:$P:Z" -w "$P" -e LD_LIBRARY_PATH="$SDK/out/linux-amd64/Release" \
  -e FM4="$FM4" -e SDK="$SDK" -e CODEGEN="$CODEGEN" -e OUT="$OUT" -e JOBS="$JOBS" -e CCACHE_ARGS="$CCACHE_ARGS" -e XCXX="${FM4_LINUX_CXXFLAGS:-}" \
  localhost/fm4-host-tools bash -euo pipefail -c '
    cmake -S "$FM4" -B "$OUT" -G Ninja -DCMAKE_BUILD_TYPE=Release -DREXSDK_DIR="$SDK" \
      -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ -DCMAKE_CXX_STANDARD=23 \
      -DCMAKE_C_FLAGS="-march=x86-64-v2 -msse4.1" -DCMAKE_CXX_FLAGS="-march=x86-64-v2 -msse4.1 $XCXX" \
      -DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=lld -DCMAKE_SHARED_LINKER_FLAGS=-fuse-ld=lld \
      -DFM4_STATIC_RECOMP_REXGLUE_CODEGEN="$CODEGEN" $CCACHE_ARGS
    cmake --build "$OUT" -j "$JOBS" -- -k 0 '"${*:-}"'
  '
