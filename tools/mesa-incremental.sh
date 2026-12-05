#!/bin/bash
# Incremental NVK rebuild after editing upstream/mesa-switch-src (needs one full
# build_mesa_docker.sh first). masseffect-nx's --incremental fails here: build.ninja depends on
# the /usr/local/libexec wrappers that only its long-lived full-build container has.
# Usage: tools/mesa-incremental.sh   (no arguments; run on the build server after editing mesa-switch-src)
set -euo pipefail
SRC=$HOME/fm4-switch/upstream/mesa-switch-src
LIB=$HOME/fm4-switch/upstream/mesa-sdk/opt/devkitpro/portlibs/switch/lib
podman run --rm -v "$SRC:/project:Z" -w /project devkitpro-mesa-rust bash -euo pipefail -c '
  mkdir -p /usr/local/libexec
  cp bindgen-switch-wrapper.sh /usr/local/libexec/bindgen
  cp rustc-switch-wrapper.sh /usr/local/libexec/rustc
  cp bindgen-atomic-shim.h /usr/local/libexec/bindgen-atomic-shim.h
  chmod +x /usr/local/libexec/bindgen /usr/local/libexec/rustc
  # As build-switch.sh: mesa_clc looks for the Clang headers under the major-version path.
  [ -d /usr/lib/llvm-15/lib/clang/15/include ] ||
    ln -sf /usr/lib/llvm-15/lib/clang/15.0.6/include /usr/lib/llvm-15/lib/clang/15/include
  export PATH="/usr/local/libexec:/project/builddir-native/src/compiler/clc:/project/builddir-native/src/compiler/spirv:$PATH"
  ninja -C builddir-switch src/nouveau/vulkan/libnvk.a src/nouveau/vulkan/libvulkan.a \
    src/nouveau/compiler/libnak_rs.a src/nouveau/compiler/libnak.a
  AR=/opt/devkitpro/devkitA64/bin/aarch64-none-elf-ar
  printf "CREATE builddir-switch/libvulkan_merged.a\nADDLIB builddir-switch/src/nouveau/vulkan/libvulkan.a\nADDLIB builddir-switch/src/nouveau/compiler/libnak_rs.a\nSAVE\nEND\n" | $AR -M
'
mv "$SRC/builddir-switch/libvulkan_merged.a" "$LIB/libvulkan.a"
ls -la "$LIB/libvulkan.a"
