# tools/

Scripts to build, run and analyze the port. They assume a Linux machine with rootless podman and a
GPU for the Linux reference build, and a Switch that runs Atmosphère. Paths and addresses are
defaults you can change (`$HOME/fm4-switch`, and `tools/local.env` for addresses, see
`tools/local.env.example`).

## Naming

- `fm4-*` is specific to this game. `fm4-linux-*` drives the Linux reference build (the same
  recompiled sources as the Switch build, run on a PC to compare behaviour and to profile).
  `fm4-*-build.sh` build the Switch NRO.
- `ryu-*` / `build-ryujinx.sh` / `ryujinx-*-edit.py`: the patched Ryujinx used as a test emulator.
  The `ryujinx-*-edit.py` scripts are one-off edits already folded into `patches/ryujinx-*.patch`.
- `gdb-*`: debugger helpers for the console (GDB stub) and the emulator.
- Names stay stable because scripts call each other.
- A file ending in `.disabled-server-freed` is a script kept for reference and switched off.

## Contents

| Group | Files |
|---|---|
| Get the game ready | `prepare-game.sh` (unpack and check Disc 1) |
| Build the NRO | `regen-build.sh`, `fm4-switch-build.sh`, `sg-switch-build.sh`, `build-emu-nro.sh`, `containers/` (build images), `bin/docker` (podman shim) |
| Remote build | `fm4-server-build.sh` (syncs the sources to a build machine named by `FM4_SERVER`, builds there and fetches the NRO) |
| Toolchain probes | `nx-sdk-probe.sh`, `nx-probe/`, `mesa-incremental.sh` |
| Linux reference | `fm4-linux-build.sh`, `fm4-linux-run*.sh`, `fm4-linux-ab.sh`, `fm4-linux-cams.sh`, `fm4-linux-shots-res.sh`, `fm4-linux-view.py` (browser viewer with several displays. `--displays auto` follows the live X sockets in `FM4_VIEW_DISPLAY_RANGE`, default 7-31), `x11-shot.py`, `xwd2png.py`, `xorg-nv.conf` |
| Console helpers | `sysbot.py` (a small client for the sys-botbase module: buttons, sticks, screenshots), `fm4-console-cycle.py` (one scripted run), `fm4-autodrive.py` (steer along the racing line), `fm4-start-loop.py` (measurement loop from the race start). They need `FM4_CONSOLE` |
| Emulators | `emu-run.sh` (Eden), `build-ryujinx.sh`, `ryu-run.sh`, `ryu-gdb.sh` |
| Run analysis | `fm4-run-control.py` (run controller for the Linux reference: menu route with `--route screens` (experimental: it worked in 2 of 3 live runs), camera plan, measurement windows, autopilot stop and abort, screen checks; has `--selftest`. The reference images hold game screens, so the repo does not ship them. You capture your own, and `--check-refs` lists which ones a route needs), `fm4-route-batch.sh` (N sequential `--route screens` runs in one slot folder, with a summary line per run), `fm4-track-map.py` (per-5%-of-lap map from the autopilot position and log stats), `fm4-memory-timeline.py` (memory and GPU-busy timeline per window), `fm4-load-windows.py` (draws and renderings per window) |
| Profiling and audio | `fm4-sampler.c` (LD_PRELOAD CPU sampler for hosts without perf), `fm4-sampler-report.py` (report for its samples), `fm4-audio-capture-to-wav.py` (converts an `audio_capture_file` capture to WAV), `fm4-audio-to-pcm.py` (converts the XMA sound banks of your own Media folder to 16 bit PCM) |
| Analysis | `resolve-dump-to-png.py`, `xpso-ms-to-gcc.cpp`, `nak-shaderdb/`, `gdb-console-*`, `gdb-last-segv.py` |
| SDK merge (one-off) | `switch_only_theirs.py`, `pick_hunk.py`, `resolve_conflicts.py` |
