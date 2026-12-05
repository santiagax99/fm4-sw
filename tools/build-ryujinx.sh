#!/bin/bash
# Build Ryubing (Ryujinx) 1.4.0 from source with our fixes (patches/ryujinx-*.patch), for testing
# the NRO in an emulator. Output: emu/ryujinx-src/publish. Runs in the official .NET 10 SDK image.
# Usage: tools/build-ryujinx.sh   (no arguments; needs podman and network for the first clone)
set -euo pipefail
P=$HOME/fm4-switch
SRC=$P/emu/ryujinx-src
if [ ! -d "$SRC/.git" ]; then
  git clone -q --depth 1 --branch 1.4.0 https://git.ryujinx.app/projects/Ryubing.git "$SRC"
  for p in "$P"/patches/ryujinx-*.patch; do patch -d "$SRC" -p1 < "$p"; done
fi
podman run --rm -v "$SRC:/src:Z" -w /src mcr.microsoft.com/dotnet/sdk:10.0 \
  dotnet publish src/Ryujinx -c Release -r linux-x64 --self-contained -o /src/publish \
    -p:DebugType=embedded -p:ExtraDefineConstants=DISABLE_UPDATER
ls -la "$SRC/publish/Ryujinx"
