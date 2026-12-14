# Status, milestones and open items

Milestones M0-M5 as planned, and pointers to the current numbers. Machine-readable numbers: [status.json](status.json).

## Current state (2026-12-05)

Latest console results at 960x540, 2026-12-05, launch A, NRO `05004991` (config S-nofast: texture-sign specialization on,
`spirv_fast_pixel_math` off, `fh1_fold_transfer_spec = true`, shadow cuts on, mirror off). The bumper figure is from the second race
entry in one boot. See [status.json](status.json) for the machine-readable copy:

| Scene | Frame rate |
|---|---|
| Career menu | 17.8 fps (median; mean 19.6) |
| Race, cockpit camera | 26.1 fps |
| Race, bumper camera | 30.2 fps |

Open items (details in the topic files):

- Frame rate in the menus and in the cockpit view is below the native rate ([performance.md](performance.md)).
- Heap headroom on the 4 GB console: the lazy XMA state and the NVK cache cap are in. The console check of the combined
  build (projected 340-355 MB after a 2-lap Nordschleife, goal about 400 MB) is pending ([memory.md](memory.md)).
- The texture reuse is checked on the console. The shipped shader list is checked on Linux only (performance.md,
  2026-12-14). The release zip must include `config/shaders` at `/switch/fm4/config/shaders`. The NRO build does not pack it yet.
- The ZCULL work for renderings that load depth is merged as `patches/mesa-switch-zcull-load.patch`. `nvk_zcull_load` is no longer inert. Recommended value: 1. ZCULL logs no mode line, so there is no log line to check the value.
- Some audio streams (music) can still drag. Several Horizon performance features of masseffect-nx are not ported ([build.md](build.md)).
- The console showed intermittent Atmosphère panics at guest start ([stability.md](stability.md)).
- No release builds: a build contains code generated from the game and cannot be distributed.

This text was moved verbatim out of the former `docs/PLAN.md`. Section numbers and mentions of "section 7" or "PLAN.md" in old entries refer to that file's old layout. The map is in [README.md](README.md). Entries keep their original order.
New notes on this topic go at the end of this file.

## 6. Milestones

- M0. Toolchain: devkitA64 + libnx (the `devkitpro/devkita64` container image through podman,
  which is installed here. Docker is not), clang, build Mesa NVK for Horizon. Build masseffect-nx's SDK
  unchanged for Switch to prove the toolchain.
- M1. ShiftGlue + Horizon layer: merge masseffect-nx's Switch files and branches into the pinned
  ShiftGlue revision. The SDK builds for `aarch64-none-elf` with `__SWITCH__`.
- M2. FM4 codegen from the user's Disc 1 (1.0 PAL or USA) on the PC, linked into an `.nro`.
- M3. Boot to the title screen on hardware (title takeover, full memory; applet mode is too small).
- M4. A race at any frame rate. Collect a CPU/GPU profile.
- M5. Tune for 30 fps at 720p or lower.
