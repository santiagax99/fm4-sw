# Host build environment for the ShiftGlue code generator (rexglue), matching the upstream
# linux CI: clang 20 + the SDK's Linux build dependencies.
FROM docker.io/library/debian:trixie

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates wget gnupg lsb-release \
        cmake ninja-build build-essential git curl unzip zip autoconf python3 python3-venv \
        libgtk-3-dev libx11-xcb-dev libxss-dev libvulkan-dev \
        libwayland-dev libwayland-bin wayland-protocols libxkbcommon-dev libdecor-0-dev \
        libasound2-dev libpulse-dev libpipewire-0.3-dev \
    && wget -qO /tmp/llvm.sh https://apt.llvm.org/llvm.sh && chmod +x /tmp/llvm.sh && /tmp/llvm.sh 20 \
    && apt-get install -y --no-install-recommends clang-20 lld-20 \
    && update-alternatives --install /usr/bin/clang clang /usr/bin/clang-20 200 \
    && update-alternatives --install /usr/bin/clang++ clang++ /usr/bin/clang++-20 200 \
    && rm -rf /var/lib/apt/lists/* /tmp/llvm.sh

# Unpacks the game archives (7z) before ISO extraction.
RUN apt-get update && apt-get install -y --no-install-recommends 7zip && rm -rf /var/lib/apt/lists/*

# Debugging the emulator and the game build.
RUN apt-get update && apt-get install -y --no-install-recommends gdb && rm -rf /var/lib/apt/lists/*

# Compiler cache shared by the build scripts (builds in different out dirs hit the same entries).
RUN apt-get update && apt-get install -y --no-install-recommends ccache && rm -rf /var/lib/apt/lists/*
