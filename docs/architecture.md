# Architecture, prior art and bases

Why the port is feasible, the pinned upstream bases and what the Horizon (Switch) layer covers.

This text was moved verbatim out of the former `docs/PLAN.md`. Section numbers and mentions of "section 7" or "PLAN.md" in old entries refer to that file's old layout. The map is in [README.md](README.md). Entries keep their original order.
New notes on this topic go at the end of this file.

## 1. Prior art (why this is feasible)

Several Xbox 360 games already run natively on Switch through ReXGlue static recompilation
(numbers are from each project's README, not measured here):

| Port | GPU path | Reported speed |
|---|---|---|
| [masseffect-nx](https://github.com/nebadasSwifty/masseffect-nx) | ReXGlue's Xenos Vulkan backend on NVK | ~25 fps at 960x544, stock clocks |
| [prototype-switch](https://github.com/fungalspores/prototype-switch) | Game-specific Vulkan renderer on NVK | 22-30 fps, overclocked |
| [gtav-nx](https://github.com/LoLrD/gtav-nx) | deko3d renderer | 28-30 fps free roam, stock clocks, reduced traffic |
| [mgr-nx-deko](https://github.com/tuancapoo/mgr-nx-deko) | reNut D3D-level renderer on deko3d | 40-52 fps, overclocked |

masseffect-nx is the closest match: it keeps ReXGlue's generic Xenos GPU emulation and draws it
with Vulkan through Mesa NVK. ShiftGlue's FM4 renderer descends from the same Vulkan backend but
has diverged heavily (see section 3).

None of these ports is FM4: FM4 is a 60 Hz title with heavy physics, so its own CPU cost on the
A57 is still unmeasured.

## 2. Bases

| Piece | Source | Pinned |
|---|---|---|
| FM4 project | `upstream/fm4-static-recomp` | `160ef51` (2026-11-15) |
| FM4 SDK (ShiftGlue, ReXGlue 0.10.0 fork) | `upstream/shiftglue-sdk`, branch `fm4-static-recomp` | `d16189ff` (pinned by `config/release-toolchain.json`) |
| Horizon layer (ReXGlue 0.10.0 fork) | `upstream/masseffect-nx/sdk` | `650e14e` |
| Vulkan driver | Mesa NVK for Horizon: [mesa-switch](https://github.com/danfromtico/mesa-switch) + `upstream/masseffect-nx/mesa/mesa-switch-masseffect.patch` | TBD |
| Toolchain | devkitPro devkitA64 + libnx | not installed yet |

Both SDKs declare `project(ReXGlue VERSION 0.10.0)`, but they have drifted apart (section 3).

Licences: fm4-static-recomp is BSD-3-Clause, ShiftGlue carries a permissive copyright notice
(Tom Clay, i2kiselev), masseffect-nx is GPL-3.0. Code taken from masseffect-nx makes the port
GPL-3.0.

## 3. What the Horizon layer covers (masseffect-nx/sdk)

About 10.8k lines of Switch-only files plus `REX_PLATFORM_SWITCH` branches in 55 files.
`REX_PLATFORM_SWITCH` also turns on `REX_PLATFORM_LINUX` to reuse the POSIX layer
(`sdk/include/rex/platform.h:35-40`), the same trick ShiftGlue already uses for Android.

Switch-only files that ShiftGlue lacks:

- Memory: `core/memory_switch.cpp`, `core/mapped_memory_switch.cpp`, `core/guest_memory_switch.cpp`
  (guest views and physical aliases via svcMapProcessCodeMemory / svcMapProcessMemory instead of
  `mmap(MAP_SHARED|MAP_FIXED)` in `shiftglue-sdk/src/system/xmemory.cpp:350-385`)
- Faults: `core/exception_handler_switch.cpp`, `core/seh_switch.cpp` (replace SIGSEGV write-watch,
  `shiftglue-sdk/src/core/exception_handler_posix.cpp:450-460`)
- Threads: `core/threading_switch.cpp`. Fibers are probably not a gap: ShiftGlue's
  `src/core/fiber_posix.cpp:92` already has an ARM64 assembly context switch next to the ucontext
  path. Check which one a Switch build selects.
- `core/dynlib_switch.cpp`, `core/switch_libc_supplement.c`
- UI/app shell: `ui/window_switch.cpp`, `ui/windowed_app_*_switch.cpp`, `ui/runtime_switch.cpp`,
  `ui/switch_apm.cpp`, `ui/switch_sysclk.cpp`, `ui/switch_saltynx.cpp`, `ui/switch_perf.cpp`
- Input: `input/switch/switch_input_driver.cpp`
- Audio: `audio/switch/switch_audio_system.cpp`
- Filesystem: `filesystem/devices/host_path_listed_switch.cpp`, `block_cache.cpp`
- Build: `cmake/rexglue_switch.cmake`, `tools/switch/cmake/switch-devkitA64.cmake`

Drift between the two forks, measured as changed lines in the shared files where masseffect-nx
adds `REX_PLATFORM_SWITCH` branches (its Switch lines excluded):

| File | Changed lines |
|---|---|
| `graphics/vulkan/command_processor.cpp` | 6215 |
| `graphics/command_processor.cpp` | 2851 |
| `ui/vulkan/vulkan_presenter.cpp` | 2781 |
| `graphics/vulkan/texture_cache.cpp` | 1804 |
| `graphics/vulkan/pipeline_cache.cpp` | 1420 |
| `system/xmemory.cpp` | 1081 |
| `ui/presenter.cpp` | 747 |

So the OS layer (memory, faults, threads, app shell, input, audio) can be copied as whole files,
but the Switch changes inside the Vulkan backend and presenter must be re-applied by hand to
ShiftGlue's rewritten versions. That is the main cost of M1.

ShiftGlue things with no Switch equivalent yet, to disable or port:

- `ui/vulkan/vulkan_ffx_upscaler.cpp` (dlopen of FSR/DLSS libraries): disable on Switch.
- `ui/vulkan/android_gpu_driver.cpp`, libadrenotools: Android only, exclude.
- SDL3 window/input path: replaced by the Switch window and input drivers.
- FM4 graphics extras (`graphics/fm4_*.cpp`: motion vectors, jitter, reactive mask) exist for
  upscalers: keep compiled, default off on Switch.
