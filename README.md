# fm4-switch

A homebrew port of **Forza Motorsport 4** (Xbox 360) to the **Nintendo Switch**, done by static
recompilation. A tool translates the game's PowerPC code to C++ ahead of time. The result links into a
native Switch `.nro` that runs under Atmosphère. The port builds on
[fm4-static-recomp](https://github.com/i2kiselev/fm4-static-recomp) and the ShiftGlue / ReXGlue SDK
([shiftglue-sdk](https://github.com/i2kiselev/shiftglue-sdk)), takes its Horizon (Switch) platform
layer from [masseffect-nx](https://github.com/nebadasSwifty/masseffect-nx), and draws through
Vulkan on Mesa NVK.

This repository is the project's engineering log, patches and tooling. It does **not** contain a
playable build, game data or generated game code.

> **Work in progress (version 0.1.6, source only).** The game boots on a real console and races
> are playable. Performance is below the game's native frame rate in several scenes, and some parts
> are still stubs.

**What you need.** You need your own copy of Forza Motorsport 4 Disc 1. Disc 2 holds more cars, and
support for them is in progress. You also need a Switch that runs Atmosphère custom firmware, and a Linux
build machine. This project ships no binaries: you build the NRO yourself.

**Contents:** [Disclaimer](#disclaimer) · [Status](#status) · [Architecture](#architecture) ·
[Repository layout](#repository-layout) · [Building from scratch](#building-from-scratch) ·
[FAQ](#faq) · [Licensing](#licensing) · [Credits](#credits)

## Disclaimer

- This project is **not affiliated with, endorsed by or connected to Microsoft, Turn 10 Studios,
  Playground Games or Nintendo.** Forza Motorsport and Xbox 360 are trademarks of Microsoft.
  Nintendo Switch is a trademark of Nintendo.
- **This repository holds no game data**: no game files, disc images, executables, generated recompiled
  code, keys or save files. You produce everything that comes from the game on your own machine, from your own
  disc.
- You need your **own legally obtained copy** of Forza Motorsport 4 (Disc 1; development uses the
  Rev 1 Europe disc) and a Switch that runs custom firmware you may legally use. Please do not
  ask for or share game data, keys or dumps in this repository's issues.
- The software comes as is, without warranty. Running homebrew on a console is at your own
  risk.

## Status

Latest console measurements at 960x540 (2026-12-05, NRO `05004991`), from [docs/status.md](docs/status.md):

| Scene | Frame rate |
|---|---|
| Career menu | 17.8 fps (median) |
| Race, cockpit camera | 26.1 fps |
| Race, bumper camera | 30.2 fps |

| Area | State |
|---|---|
| Boot, menus, car select, races | Works on hardware (title takeover, full memory) |
| Graphics | Vulkan on NVK, FM4-specific shader specialization, render sizes 800x450 (menus) and 960x540 (race) |
| Audio | Works. A native mixer replaces part of the recompiled audio code. Music can still drag |
| Input | Controller works |
| Autopilot | Built-in racing-line driver for repeatable test runs, no hand-made input |
| Stability | Fixed: second-race-entry crash (fiber teardown), LZX heap leak, memory-budget crashes |
| Linux reference build | Same recompiled sources run on a PC to compare output and profile |
| Not done | Several Horizon performance features of masseffect-nx are not ported, no release builds |

Day-by-day progress: [CHANGELOG.md](CHANGELOG.md). The full log with per-run numbers:
[docs/README.md](docs/README.md) (map of the topic files). Machine-readable status: [docs/status.json](docs/status.json).

## Architecture

```mermaid
flowchart LR
  disc["Your FM4 Disc 1<br/>(not in this repo)"] --> prep["tools/prepare-game.sh<br/>unpack, check default.xex"]
  prep --> gen["rexglue codegen<br/>+ patches/fm4-rev1-main-xex.toml"]
  gen --> cpp["Generated C++<br/>(stays on your machine)"]
  sdk["shiftglue-sdk<br/>+ shiftglue-switch-port.patch<br/>(Xbox 360 kernel, GPU, audio,<br/>Horizon layer)"] --> nro
  app["fm4-static-recomp<br/>+ fm4-static-recomp-switch.patch<br/>(hooks, autopilot, native math/audio)"] --> nro
  cpp --> nro["fm4_static_recomp.nro<br/>(devkitA64 + libnx)"]
  mesa["Mesa NVK / NAK<br/>Vulkan driver for Horizon"] --> nro
  nro --> sw["Switch, Atmosphère<br/>title takeover"]
```

- **Recompiler:** `rexglue codegen` turns the game's PowerPC code into C++. Hooks in
  `patches/fm4-rev1-main-xex.toml` replace selected game functions with native code.
- **Runtime (ShiftGlue SDK):** emulates the Xbox 360 kernel, GPU command stream (Xenos to Vulkan),
  audio (XMA) and filesystem. The Switch patch adds the Horizon layer: guest memory mapping,
  fault handling, threads and fibers, input, audio, presentation and clocks.
- **Game layer (fm4-static-recomp):** the FM4 application: configuration, hooks and, from this
  port, the autopilot, frame and present wait handling, and native math and audio replacements.
- **GPU:** Vulkan through Mesa NVK for the Switch's Maxwell GPU. FM4-specific shader and
  render-target handling is where most of the performance work sits.
- **Test setup:** a Linux reference build of the same sources runs on a PC GPU. You can compare it with the console build.

## Repository layout

| Path | Contents |
|---|---|
| `docs/` | Engineering log by topic, map in [docs/README.md](docs/README.md), `status.json` |
| `AGENTS.md`, `llms.txt` | Instructions and an index for AI agents |
| `patches/` | Diffs onto the pinned upstream revisions, plus `fm4-rev1-main-xex.toml` (analysis file with hook addresses for the Rev 1 `default.xex`) |
| `tools/` | Build, run, analysis and console-driving scripts ([tools/README.md](tools/README.md)) |
| `upstream/`, `game/`, `out/` | Local working directories. Deliberately **not** published |

## Building from scratch

This is an outline of what the author does, not a one-command build. The scripts target a Linux
build machine with rootless podman (images in `tools/containers/`) and expect the checkout at
`~/fm4-switch`.

**Exact bases**

| Piece | Source | Revision |
|---|---|---|
| ShiftGlue SDK | [i2kiselev/shiftglue-sdk](https://github.com/i2kiselev/shiftglue-sdk), branch `fm4-static-recomp` | `d16189f` |
| FM4 project | [i2kiselev/fm4-static-recomp](https://github.com/i2kiselev/fm4-static-recomp) | `160ef51` |
| Horizon layer, Mesa build scripts, toolchain file, ISO extractor | [nebadasSwifty/masseffect-nx](https://github.com/nebadasSwifty/masseffect-nx) | `650e14e` |
| Vulkan driver | [danfromtico/mesa-switch](https://github.com/danfromtico/mesa-switch) (Mesa NVK for Horizon) | `d4a00ea0ab3` (Mesa 26.2.3 merge), plus masseffect-nx's `mesa/mesa-switch-masseffect.patch` |
| Toolchain | devkitPro devkitA64 + libnx, via `tools/containers/` | container image |
| Test emulator (optional) | Ryubing/Ryujinx 1.4.0 | with `patches/ryujinx-*.patch` |

Both main patches apply with `git apply` on exactly those SDK and FM4 revisions. I checked this.

**Steps**

1. Clone the bases above into `upstream/` and apply the patches from `patches/`:
   `git apply patches/shiftglue-switch-port.patch` in the SDK,
   `git apply patches/fm4-static-recomp-switch.patch` in fm4-static-recomp, the Mesa patches in the Mesa tree
   (masseffect-nx's `mesa/mesa-switch-masseffect.patch` first, which `APPLY_ONLY=1
   build_mesa_docker.sh` does, then `patches/mesa-switch-rust-target.patch`,
   `mesa-switch-va-low.patch` and `mesa-switch-build-opt2.patch`), and `masseffect-nx-ffmpeg-switch-config.patch` in masseffect-nx
   (after its `tools/fetch_thirdparty.py`). The build scripts still use a few files straight from
   the masseffect-nx checkout (`tools/switch/cmake/switch-devkitA64.cmake`, `tools/extract_iso.py`,
   `mesa/build_mesa_docker.sh`). They are not copied into this repository.
2. Build the build images (`tools/containers/*.Containerfile`) and the Mesa NVK driver
   (`build_mesa_docker.sh` from masseffect-nx; `patches/mesa-switch-rust-target.patch` is needed
   on an x86-64 host). `mesa-switch-build-opt2.patch` raises the optimization level to 2.
3. Build the host code generator (`rexglue`) from the patched SDK.
4. Extract your own Disc 1: `tools/prepare-game.sh <disc1.7z>`.
   Optional: convert the XMA sound banks to PCM with
   `tools/fm4-audio-to-pcm.py <Media dir> <new output dir>`. Copy the output over the Media folder on the SD card,
   and keep the original banks in a separate copy.
5. Generate code: run `rexglue codegen` on the FM4 project with
   `patches/fm4-rev1-main-xex.toml` as the analysis file (`tools/regen-build.sh` does codegen and
   the NRO builds in one go).
6. Build the NRO: `tools/fm4-switch-build.sh`.
7. On the SD card: `sdmc:/switch/fm4/fm4_static_recomp.nro` and the extracted disc in
   `sdmc:/switch/fm4/game/`, and the shader list in `sdmc:/switch/fm4/config/shaders/`. Launch hbmenu by holding
   **R** over a game (title takeover).
   Applet mode from the album has too little memory.

Details, pitfalls and the reasons behind each choice are in [docs/build.md](docs/build.md) and
[docs/architecture.md](docs/architecture.md).

## FAQ

**Can I download a ready-made build?** No. A build contains code generated from the game, which
nobody may redistribute. You build it yourself from your own disc.

**Which game version works?** Development uses the Rev 1 Europe disc. `tools/prepare-game.sh`
checks `default.xex` against the releases fm4-static-recomp supports. The hook file in `patches/`
is for the Rev 1 `default.xex`.

**Which Switch do I need?** One that runs Atmosphère custom firmware with title takeover. GPU and
memory clocks matter a lot for the frame rate; [docs/performance.md](docs/performance.md) states the clocks of the measurements.

**How fast is it?** About 18 fps in the career menu and 26-30 fps in races (see Status). It is
not yet at the game's native rate.

**Does it run in an emulator?** The NRO ran in Eden and a patched Ryujinx for
bring-up (see `patches/ryujinx-*.patch` and [docs/history.md](docs/history.md)), but they are test tools, not a supported
way to play.

**Why do the patches mention Mass Effect?** The Horizon layer comes from masseffect-nx, a port of
another Xbox 360 game that uses the same recompilation SDK. Some of its option names and comments
came along with the shared platform code.

**Can I contribute?** Reading the log and trying the builds helps. Issues with logs and exact
revisions are welcome. Do not attach game files or keys.

## Licensing

The patches here modify upstream code and carry the licenses of that code:

- **shiftglue-sdk** (the SDK the main patch applies to): BSD 3-Clause, copyright 2026 Tom Clay and
  i2kiselev, with portions derived from the Xenia project (copyright 2022 Ben Vanik and Xenia
  project contributors), under the same terms.
- **fm4-static-recomp**: BSD 3-Clause, copyright 2026 i2kiselev. Some files are adapted from
  Pinyon Shift (BSD 3-Clause), see its `THIRD_PARTY_NOTICES.md`.
- **masseffect-nx**: the Horizon layer of its `sdk/` (whose Switch files the SDK patch merges and
  adapts) is declared BSD 3-Clause in its notices. The rest of that repository (`app/`, `tools/`,
  ...) is GPL-3.0. A comparison of the patches against those GPL parts, by path and by content,
  found no code taken from them. The build scripts call a few GPL-licensed scripts from a
  masseffect-nx checkout at build time. They are not part of this repository.
- **Mesa** (NVK): MIT per file. **Ryujinx**: MIT. The corresponding patches follow those licenses.
- `masseffect-nx-ffmpeg-switch-config.patch` is a three-line change to a config header of the
  bundled FFmpeg (LGPL-2.1-or-later) and falls under that license.

The original files of this repository (docs, scripts, notes) are under the BSD 3-Clause license
([LICENSE](LICENSE), copyright 2026 santiaga). The patches stay under the licenses of the projects
they modify. [NOTICE](NOTICE) lists them per patch and keeps the upstream copyright notices.

## Credits

Built on the work of Tom Clay and the ReXGlue SDK, i2kiselev (ShiftGlue, fm4-static-recomp),
the Xenia project, StevensND and NebadasSwifty (the Horizon layer and masseffect-nx), the Mesa
and NVK developers, danfromtico and NaGaa95 (mesa-switch), and the Atmosphère, devkitPro and
libnx communities.
