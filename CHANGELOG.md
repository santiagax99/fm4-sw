# Changelog

Releases come first. The daily log follows. Details and per-run numbers are in
[docs/README.md](docs/README.md).

## Unreleased

- Audio: FMOD mixes in stereo on the Switch (`fm4_audio_stereo`). On the Linux reference build this halves the mixer
  thread, from 21.1 to 10.8 % of a core.
- Codegen: a shorter set of options. The NRO shrinks from 115.8 to 96.5 MB.
- One console race with both changes averaged 28.3 fps with 11 AI cars. Details are in
  [docs/performance.md](docs/performance.md).
- Patches regenerated: fm4-static-recomp `94d744e` (base `160ef51`). New hook entry `Fm4AudioSystemInit` in
  `patches/fm4-rev1-main-xex.toml`, and the new option set `patches/fm4-codegen-perf-overrides.toml`.

## 0.1.6 - 2026-12-16

Seventh source-only release. It ships no binaries, no game data and no generated game code. The shader list holds
pipeline descriptions only, no shader code.

- Audio: `tools/fm4-audio-to-pcm.py` converts the XMA sound banks (FMOD FSB4) of your own game copy to 16 bit big endian
  PCM, so the game does not need the XMA decoder for them. The 399 banks in `audio/cars`, `audio/Collisions` and
  `audio/tracks` grow from 90.6 MB to 679.8 MB. On Linux, one race on Catalunya, the XMA Decoder thread fell from 3.7 %
  to 0.03 % of a core. On the console, two career races with the PCM banks at GPU 460.8 MHz ran without sound problems
  or crashes. They averaged 29.0 fps (cap 30) with 7 AI cars, and the XMA Decoder thread was at 0.1 % of a core. Three
  older races with the XMA banks at the same clock, with 11 AI cars, averaged 27.3-28.3 fps. The races differ in AI
  count, track and NRO, so this is not an exact gain. Only the XMA thread drop is a direct result of the PCM banks. The
  console race medians are in [docs/performance.md](docs/performance.md).
- The NRO version string is 0.1.6. It said 0.1.0, so hbmenu and the home screen showed 0.1.0. Two career races on the
  console ran without a reported problem.
- Patches regenerated: fm4-static-recomp `55378c4` (base `160ef51`).

## 0.1.5 - 2026-12-15

Sixth source-only release. It ships no binaries, no game data and no generated game code. The shader list holds
pipeline descriptions only, no shader code.

- Vulkan: no VMA memory budget queries on Switch. NVK computes the budget with `mallinfo()`, which walks the whole heap,
  and VMA asked for it every 30 allocations. On console 2 (Quick Race, one run each), race slow frames went from 166
  to 119, and lost time from 9.9 s to 7.7 s. The texture cache budget is unchanged.
- Frame resolves: a resolve that fills its surface pitch now clears the shrunk-frame entry. The race ran at 960x540
  and the menus at 1280x720. The fetch used 960x540 for the menus, so they appeared zoomed by 1.333. Checked on the Linux
  reference build: the old build shows the zoom, the fixed build does not. Not yet checked on the console.
- Mesa: ZCULL for renderings that load depth. NVK reads `NVK_SWITCH_ZCULL_LOAD`, and the SDK cvar `nvk_zcull_load`
  sets it. The recommended value is 1. In the showroom, 3D windows took about 8-10 ms less. The race did not change.
  Not yet checked on the console. The patch is `patches/mesa-switch-zcull-load.patch`.
- Build: `FM4_NX_MESA` picks another NVK SDK folder for the NRO build. The default is `upstream/mesa-sdk`.
- Performance notes for ZCULL, a fourth CPU core in a test run (reverted), per-draw cost, and audio mixer voices are
  in [docs/performance.md](docs/performance.md).
- Patches regenerated: shiftglue-sdk `8dca2be` (base `d16189f`). Mesa patch added: `mesa-switch-zcull-load.patch`.

## 0.1.4 - 2026-12-14

Fifth source-only release. It ships no binaries, no game data and no generated game code. The shader list holds
pipeline descriptions only, no shader code.

- VFS: a host file's size grows with each write. On Switch, `stat()` gives no fresh size for a file open for
  writing, so the car thumbnail stayed empty after a repaint. The new `HostPathEntry::ExtendSize` fixes it. On the
  console, the MY CARS tile shows after a repaint.
- Correction to 0.1.3: the car thumbnail fix worked on Linux only. On the console it needs this change.
- Texture cache: a reload is skipped when the guest bytes did not change. Most race reloads load the same
  texture with the same bytes. On the console, 78 % of the texture loads in an 8-car race were skipped, and
  fewer hitches show. The app turns the reuse on by default (`texture_cache_content_reuse`). The SDK default is off.
- Shader cache: the first start writes the shipped first-race pipeline list
  (`config/shaders/4D530910.fbo.vk.signs.xpso`, 282 pipelines). On Linux, the first race compiles 1 pipeline
  instead of 56. The setup takes 283 ms at the first start.
- Packaging: the release zip must include `config/shaders`. Put it at `/switch/fm4/config/shaders`, beside the NRO.
  The NRO build does not pack it yet.
- Log sink on Switch: file log lines go through a lock-free ring and a writer thread. A log line no longer
  writes to the SD card on the game thread.
- Slow-frame log: a slow frame reports the pipelines created on the draw path, the texture loads with their MB
  and GPU time, and the skipped texture reloads.
- Console 2, 12-car race: the median GPU frame went from 38.0 ms to 33.7 ms. The console config had overridden the
  built-in Switch transfer skip list. The config no longer does. This was a config change only.
- Vulkan: 16 idle command pools instead of 4. Pool destruction and creation stopped during hitches. On console 2
  (Bernese Alps quick race), the time lost to slow frames went from 17.3 s to 8.9 to 9.9 s. Memory went up by
  about 38 MB (malloc peak) and 29 MB (NvMap).
- Vertex and index upload prefetch (`vulkan_upload_prefetch`), off by default. It did not gain on console 2: the
  median GPU frame was 33.4 ms with it and 33.7 ms without it.
- Switch sampler: a "longest hitch" section with the per-thread stacks of the longest hitch, when it is 500 ms or more.
- Patches regenerated: shiftglue-sdk `c564d69` (base `d16189f`), fm4-static-recomp `eafeaaf` (base `160ef51`).

## 0.1.3 - 2026-12-13

Fourth source-only release. It ships no binaries, no game data and no generated game code.

- Videos: the intro and welcome videos decode their WMV3 frames with the SDK's FFmpeg (new `src/wmv_native.cpp`,
  cvar `fm4_native_wmv`, on by default). On the console, the welcome video plays in sync with the sound. Before,
  it ran 10 to 25 seconds behind. The SDK builds the WMV3 decoder. Its FFmpeg config edits are in
  `patches/shiftglue-sdk-ffmpeg-wmv3-config.patch`.
- Car thumbnails: the VFS refreshes a host file's size after each write. A thumbnail that came back empty after
  a repaint stays visible until the next restart.
- Race HUD track map: `Fm4MenuViewportScale` also runs in races. Below 1280x720 the map scales to the frame, so it
  matches the 1280x720 picture at 960x540. Checked on Linux. Not checked on the console yet.
- Generated guest code compiles with `-fno-strict-aliasing` and, under GCC, `-ffp-contract=off`. GCC no longer
  fuses a guest multiply and add into one FMA. The Switch ELF has 13502 fused multiply-add instructions, down from
  13642. Not run on the console yet.
- Resolve dumps have a cap. `fh1_resolve_dump_max_mb` (default 2048) stops them. They also stop when the dump
  directory has less than 20 GB free.
- `tools/fm4-linux-run.sh` refuses to start below `FM4_MIN_FREE_GB` (default 30) GB of free disk.
- The server sync no longer copies `.local/generated/`. The grid viewer in `tools/fm4-linux-view.py` shows gamepad
  buttons under each display.
- Patches regenerated: shiftglue-sdk `d538103` (base `d16189f`), fm4-static-recomp `26d33c3` (base `160ef51`).

Known gaps: a hang in the replay, overlapping cars in the carousel, and digital throttle and brake input.

## 0.1.2 - 2026-12-13

Third source-only release. It ships no binaries, no game data and no generated game code.

- Switch memory. Guest threads get a 2 MiB host stack on the Switch. Other platforms keep 16 MiB. The new
  cvar `guest_thread_host_stack_kb` sets the size. On the console, the thread stack heap fell from 525 MB to
  167 MB.
- The port bounds the Vulkan command pools. NVK keeps every command chunk of a pool across resets. The new cvars
  `vulkan_command_pools_idle_max` (default 4) and `vulkan_command_pool_recycle_interval` (default 256) destroy
  surplus and old pools.
- At most 16 submissions wait on the GPU at once (new cvar `vulkan_submissions_in_flight_max`). The port keeps at
  most 4 free command tapes, each at most 8 MiB.
- On the console, the race heap settles near 1950 MB, down from about 2450 MB. It stays flat for 17 minutes.
- The Switch profiler counts queue submissions again (counter 7).
- Run control: when the game log has "UI screen:" lines, the controller uses shorter menu timings. It presses A
  again early if the game drops it. Two runs reached the race in 130 s and 141 s, against 223 s before.
- The build scripts run their containers with `--network=none`. The builds need no network. The default podman
  network failed with `pasta failed`.
- Patches regenerated: shiftglue-sdk `43bbfaa` (base `d16189f`). fm4-static-recomp stays at `4581390`.

Known gaps: a hang in the replay, overlapping cars in the carousel, and digital throttle and brake input.

## 0.1.1 - 2026-12-11

Second source-only release. It ships no binaries, no game data and no generated game code.

- The Switch build skips 24 EDRAM transfer pairs by default (`fh1_debug_skip_transfers`). The game overwrites
  each destination before it reads it. Transfer passes drop from 529 to 0 a frame in the garage and from 660 to 3
  in the cockpit.
- New cvar `content_install_dir` installs Xbox 360 content packages at startup. FM4 uses it for the Disc 2 car
  packs.
- New option `fm4_other_car_min_lod`: a coarser LOD floor for the other cars in races.
- The runtime exits with code 2 on a command-line parse error. Before, one repeated option made it drop every
  option and run with the defaults.
- Resolves in the k_8_8 format now write straight into the texture through an R16_UINT view. The shadow map of the
  cars no longer reloads every frame (Linux reference).
- New cvar `audio_capture_file` writes every mixer frame to a file. It is off by default. A converter to WAV and an
  LD_PRELOAD CPU sampler with a report are in `tools/`.
- The game logs "UI screen: <name> (scene N)" for each UI scene it creates (new hook `Fm4UiSceneCreate`, Rev 1).
- A reaper thread joins every exited host thread. Before, unjoined threads kept their stacks. On the Switch they
  also kept their kernel threads, and the console could fail with CreateThread C0000017 after a few races. Checked on
  the Linux reference only.
- 3D previews inside the UI (for example the shop) now follow the menu render size (new hook `Fm4MenuViewportScale`, Rev 1). Checked on the console in the Upgrade Shop (NRO `76f9d921`).
- Patches regenerated: shiftglue-sdk `9b3ee9e`, fm4-static-recomp `4581390`.

Known gaps: a hang in the replay, overlapping cars in the carousel, and digital throttle and brake input.

## 0.1.0 - 2026-12-05

First release. It is source only: patches, scripts and the engineering log. It ships no binaries,
no game data and no generated game code. You need your own copy of Forza Motorsport 4 Disc 1 and a
Switch that runs Atmosphère. See the [README](README.md).

- The port boots on a real console. Menus, car selection and races work.
- Console results at 960x540 (NRO `05004991`): career menu 17.8 fps (median), cockpit camera 26.1 fps,
  bumper camera 30.2 fps.
- Patches for shiftglue-sdk (base `d16189f`) and fm4-static-recomp (base `160ef51`), the Mesa NVK patch
  chain, test-emulator patches and the Rev 1 hook file.
- Autopilot: the game's own AI drives the player's car, so test runs need no input.
- Fixes: second-race crash (fiber teardown), LZX heap leak, memory-budget crashes. Lazy XMA state and an
  NVK cache cap add heap headroom.
- Tooling: build, Linux reference runs, console driving, run analysis. Settings come from `tools/local.env`.
- Docs split by topic, with `AGENTS.md`, `llms.txt` and machine-readable `docs/status.json`.
- License: BSD-3-Clause for the original files, with per-patch upstream licenses in `NOTICE`.

Known gaps: the menu and cockpit frame rate is below the native rate. Music can drag. The ZCULL work is
not merged. Disc 2 car support is in progress.

## Daily log

## 2026-12-05

- **Patch refresh** (fm4-static-recomp `8660c74`): autopilot start delay and extra state-line fields, race camera field
  and `fm4_race_camera`. The Rev 1 hook file gained the two race-camera hooks (`Fm4RaceCameraManager`, `Fm4RaceCameraSet`).
- **Docs for agents.** `AGENTS.md`, `CLAUDE.md`, `llms.txt`. The 3000-line plan split by topic into
  `docs/status.md`, `architecture.md`, `build.md`, `performance.md`, `memory.md`, `stability.md`,
  `autopilot.md` and `history.md` (text moved verbatim, `PLAN.md` is now an index);
  machine-readable `docs/status.json`; BSD-3-Clause `LICENSE` and per-patch `NOTICE`.
- **Patches regenerated** (shiftglue-sdk `a3d7cc8`, fm4-static-recomp `04a1e33`): lazy XMA decoder
  state (default on, heap headroom on the Switch), NVK buffer cache cap, NvMap live accounting and
  the inert `nvk_zcull_load` cvar.
- **Run tooling.** `fm4-run-control.py`, `fm4-track-map.py`, `fm4-memory-timeline.py` and
  `fm4-load-windows.py`: controller, per-lap load map and per-window memory/GPU summaries for
  console and Linux runs.
- **Repository polish.** README restructured (status tables, architecture diagram, build from
  scratch with exact upstream revisions, FAQ), `docs/README.md` index into PLAN.md,
  `tools/README.md`, `.gitattributes` for the generated patches. Stale duplicate patches removed
  from `tools/`.
- **Mesa reproducibility.** The server's Mesa tree is exactly mesa-switch `d4a00ea0ab3` plus
  masseffect-nx's Mesa patch plus the three small patches in `patches/` (new:
  `mesa-switch-build-opt2.patch`). Verified by applying them to a clean checkout.
- **Autopilot, LZX fix, live viewer, server tooling.** Patches regenerated: autopilot for
  repeatable race test runs, LZX heap-leak fix, a hook for the HUD mirror option. The analysis
  TOML copy carries the new hooks. `fm4-linux-view.py` streams live video per display (with a
  fallback and a watchdog).
- **Patch fix.** shiftglue-sdk: `platform.h` is included before the `REX_PLATFORM_*` checks, so
  builds without a precompiled header work.
- **Build.** Shared ccache for the Linux and Switch builds (a second Linux build into a fresh
  output directory hit 99.8 % and ran 7.2x faster: 133 s against 958 s).
- **Fiber teardown fix and parallel emulators.** Fixes the crash on the second race entry.
  Several Linux reference emulators can run side by side on one GPU, each on its own X display.
- **Menu size, shader specialization.** Patches regenerated (shiftglue-sdk b0e9150,
  fm4-static-recomp e207d0d). RTX reference runs on the build server; NAK shader statistics
  tool. A thread-dump GDB script for the console. PLAN.md: GPU clock fix, menu and race render
  cuts, START RACE finding, tap latch, NAK texture-sign specialization.
- **Stability checkpoint.** Patches regenerated (shiftglue-sdk cb74eb0, fm4-static-recomp
  24be338). The Rev 1 analysis TOML with the port's hooks (thumbnail, frame and present wait,
  mirror, diagnostics). `fm4-server-build.sh` builds the NRO on the LAN build server.

## 2026-12-04

- **Plan, tools and patches checkpoint.** `docs/PLAN.md` with the console runs up to 93, the
  console and build tools (run loop, cycle script, Linux reference scripts) and
  the patches for the upstream trees (shiftglue-sdk a79b87a, fm4-static-recomp c0392f7). First
  races on the console, with menus at 11-12 fps and the race at 3-5 fps at the start of the
  day, about 18 fps by its end.

## 2026-12-03 (before the repository existed; from PLAN.md)

- Research and bases pinned (shiftglue-sdk `d16189f`, fm4-static-recomp `160ef51`).
- M0: the toolchain (devkitA64, libnx) and Mesa NVK for Horizon build on the LAN server.
- M1: the ShiftGlue SDK merged with masseffect-nx's Horizon layer builds and links for Switch.
- M2: the first FM4 NRO builds from the user's own disc. First console runs: image, sound, input
  and intro video work.
