# AGENTS.md

Instructions for AI agents and human contributors. Keep changes small and follow the rules below.
Details live in `docs/`. Start at [docs/README.md](docs/README.md).

## What this is

A homebrew port of Forza Motorsport 4 (Xbox 360) to the Nintendo Switch by static recompilation
(`.nro` under Atmosphère, Vulkan on Mesa NVK). This repository holds the engineering log, the
patches onto the upstream projects, and the build, run and analysis scripts. It holds no game data,
no generated game code and no binaries.

## Layout

| Path | Contents |
|---|---|
| `docs/` | Engineering log by topic, `status.json`, map in `docs/README.md` |
| `patches/` | Diffs onto pinned upstream revisions, and `fm4-rev1-main-xex.toml` (hook addresses for the Rev 1 `default.xex`) |
| `tools/` | Scripts. Index and naming in `tools/README.md` |
| `upstream/`, `out/`, `game/` | Local working trees, run data and your own disc. They are not tracked. Never commit them |
| `README.md`, `CHANGELOG.md`, `LICENSE`, `NOTICE` | Overview, history, BSD-3-Clause license, per-patch licenses |

## How the pieces fit

Clone the bases into `upstream/`, then apply the patches in this order:

| Tree | Base | Patches |
|---|---|---|
| shiftglue-sdk (branch `fm4-static-recomp`) | `d16189f` | `patches/shiftglue-switch-port.patch` |
| fm4-static-recomp | `160ef51` | `patches/fm4-static-recomp-switch.patch` |
| masseffect-nx (Horizon layer source, build scripts) | `650e14e` | `patches/masseffect-nx-ffmpeg-switch-config.patch` |
| mesa-switch (NVK for Horizon) | `d4a00ea0ab3` | masseffect-nx `mesa/mesa-switch-masseffect.patch`, then `patches/mesa-switch-rust-target.patch`, `mesa-switch-va-low.patch`, `mesa-switch-build-opt2.patch`, `mesa-switch-zcull-load.patch` |
| Ryubing/Ryujinx 1.4.0 (test emulator, optional) | 1.4.0 | `patches/ryujinx-*.patch` |

A patch is `git diff <base> HEAD` of the `switch-port` commits in that tree. Regenerate it when the
tree changes (shiftglue: `git -C upstream/shiftglue-sdk diff --ignore-submodules=all d16189f HEAD`.
fm4: `git -C upstream/fm4-static-recomp diff 160ef51 HEAD`). Check the result for Cyrillic and host
addresses before you commit it. Pipeline: disc, then `tools/prepare-game.sh`, then `rexglue codegen`
(with `patches/fm4-rev1-main-xex.toml`), then generated C++, then the NRO (devkitA64, libnx, NVK).
More: `docs/architecture.md`, `docs/build.md`.

## Build

The scripts expect the checkout at `~/fm4-switch` and use podman images from `tools/containers/`.

```bash
tools/regen-build.sh                      # host code generator, FM4 codegen, NRO build
tools/fm4-switch-build.sh [ninja target]  # the Switch NRO. FM4_NX_OUT picks the output folder, JOBS=N the parallelism
tools/fm4-linux-build.sh                  # Linux reference build from the same sources
```

The Switch build and the Linux build share a compiler cache. `FM4_NO_CCACHE=1` turns it off.
Keep the tree in a state that builds and links: no hook without its function, no probe code left behind.

## Run and test

The Linux reference build runs the same recompiled game on a PC GPU. It is the fast way to test.

```bash
tools/fm4-linux-run.sh [seconds] [--option=value ...]    # headless on Xvfb with lavapipe
NV=1 NV_DISPLAY=:8 FM4_RUN_DIR=out/my-run tools/fm4-linux-run.sh 600 --fm4_autopilot=true   # Nvidia GPU on its own X display
```

Give each concurrent game its own `FM4_RUN_DIR` and `NV_DISPLAY`. The game log is
`<run-dir>/game.log`. The game re-reads `<run-dir>/input.txt` while it runs, so you can append
scripted input.

**Autopilot** (`--fm4_autopilot=true`, off by default): after START RACE the game's own AI drives the
player's car, so a run needs no input. The log prints once a second:
`Autopilot: lap L/N, pos P/C, speed S km/h, lap time M:SS.mmm, stuck F s, dist D, gap G s`
(`dist` is the total progress in laps. There are also `Autopilot: lap K done in ...` and
`Autopilot: stopped for X s`). Mechanism and QA: `docs/autopilot.md`.

Analysis tools: `tools/fm4-run-control.py` (menu route, camera plan, measurement windows, screen
checks), `tools/fm4-track-map.py` (per-5%-of-lap map from the autopilot position and the log),
`tools/fm4-memory-timeline.py` (memory and GPU-busy per window) and `tools/fm4-load-windows.py`
(draws and renderings per window). Both run-control and track-map have `--selftest`.

## Rules for every contributor

1. **English only** in everything you write to the repository: docs, code, comments, logs, commit messages.
2. **No game data, keys or saves.** That means no disc files, no `default.xex`, no generated recompiled code,
   no `prod.keys`, no console screenshots, no logins, no save backups, no run data from `out/`.
3. **Never enable `fm4_autopilot` on a real career save.** Use a copy of a test save.
4. **No host addresses or home paths** in tracked files. Put them in `tools/local.env` (see `tools/local.env.example`),
   which is git-ignored. Use `<build-server>` and `<console>` in docs.
5. Do not commit `__pycache__` or `tools/local.env`.

## Where to look things up

| Need | File |
|---|---|
| Overview, status table, build outline, FAQ | `README.md` |
| Map of the docs | `docs/README.md` |
| Current numbers and open items | `docs/status.md`, `docs/status.json` |
| Why it works, bases, Horizon layer | `docs/architecture.md` |
| Build machine, patches, SD layout | `docs/build.md` |
| FPS, shaders, ZCULL, transfers | `docs/performance.md` |
| Heap, headroom, 4 GB budget | `docs/memory.md` |
| Crashes and fixes | `docs/stability.md` |
| Autopilot | `docs/autopilot.md` |
| Scripts | `tools/README.md` |
| Licenses | `LICENSE`, `NOTICE` |
