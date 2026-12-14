# Build machine, patches, milestones M1/M2, requirements

The LAN build server, the local patches to upstream, how the SDK and the NRO were built, and what the user must supply (section 8).

This text was moved verbatim out of the former `docs/PLAN.md`. Section numbers and mentions of "section 7" or "PLAN.md" in old entries refer to that file's old layout. The map is in [README.md](README.md). Entries keep their original order.
New notes on this topic go at the end of this file.

## 5. Build machine

Heavy builds run on the LAN build server (`<build-server>`, 12 threads, 32 GB, rootless podman)
in tmux session `fm4`, project copy at `~/fm4-switch` (synced from the laptop with rsync):

| tmux window | Job | Log |
|---|---|---|
| `fm4:mesa` | `upstream/masseffect-nx/mesa/build_mesa_docker.sh` (NVK driver) | `upstream/mesa-build.log` |
| `fm4:host` | host-tools image (clang 20), ShiftGlue submodules, then `rexglue` (Release) | `upstream/host-tools.log`, `upstream/rexglue-host.log` |
| `fm4:nx` | `tools/nx-sdk-probe.sh`: masseffect-nx SDK for Switch + NVK link probe | `upstream/nx-sdk-probe.log` |

`tools/bin/docker` forwards the upstream scripts' `docker` calls to podman. Put it first in PATH.
Attach with `ssh -t <build-server> tmux attach -t fm4`.

### Local patches to upstream (in `patches/`)

- `masseffect-nx-ffmpeg-switch-config.patch`: masseffect-nx ships `config_switch_aarch64.h` but not
  the `config.h` that selects it (its `.gitignore` allows the file, the commit lacks it). Apply in
  `upstream/masseffect-nx` after `tools/fetch_thirdparty.py`.
- `mesa-switch-rust-target.patch`: `rustc-switch-wrapper.sh` sets no Rust target on Linux, so on an
  x86-64 host the NAK compiler (`libnak_rs.a`) came out as x86-64 objects and devkitA64's `ld`
  skipped the whole `libvulkan.a` as incompatible. The upstream reference build ran on Apple
  silicon, where host and target are both AArch64, which hid it. The patch gives the devkitA64-linked
  (Switch) rustc calls `--target=aarch64-unknown-linux-gnu`. The build image also needs
  `rustup target add aarch64-unknown-linux-gnu`. Apply in `upstream/mesa-switch-src` after the
  first `APPLY_ONLY=1 mesa/build_mesa_docker.sh`.

### Build outputs

- Host code generator: `upstream/shiftglue-sdk/out/linux-amd64/Release/rexglue`.
- NVK driver: `upstream/mesa-sdk/opt/devkitpro/portlibs/switch/lib/libvulkan.a`. Set `FM4_NX_MESA` to another `portlibs/switch` folder to build the NRO against a different NVK SDK.
- masseffect-nx SDK for Switch: all 531 targets build (`upstream/masseffect-nx/out/sdk-nx`).
- `vk_link_probe` (`tools/nx-probe`): a libnx executable calling `vkCreateInstance` links against
  the fixed NVK archive (931 AArch64 objects, none x86-64); 29 MB ELF with NVK and NAK inside.
  Link-only: it has not run on a console.

M0 status (2026-12-03): done on the build side. Not yet run on hardware.

### M1: ShiftGlue Switch port (`patches/shiftglue-switch-port.patch`, branch `switch-port`)

Done on the build side (2026-12-03): the ShiftGlue SDK with the Horizon layer builds for Switch
and links into an executable with no undefined symbols (`tools/nx-probe` target
`sdk_link_probe`, whole runtime + `fh1` GPU plugin + NVK, `tools/sg-switch-build.sh`). Nothing
has run on a console.

How it was merged (all three forks share ReXGlue v0.10.0, `c94f5eb`, as their base):

1. `tools/switch_only_theirs.py` builds a Switch-only masseffect-nx version of each shared file:
   v0.10.0 plus only the masseffect-nx hunks that touch the Switch (lines inside `#if ...SWITCH`
   blocks count). Everything else masseffect-nx changed is game-specific tuning. The dropped
   hunks are listed in `docs/dropped-masseffect-hunks.log`.
2. `git merge-file` of ShiftGlue / v0.10.0 / that version. Conflicts resolved by hand
   (`tools/pick_hunk.py`, `tools/resolve_conflicts.py`).
3. The 46 Switch-only files of masseffect-nx copied in (memory, faults, threads, fibers, window,
   input, audio, `switch_compat` headers, `cmake/rexglue_switch.cmake`).
4. Fixed until it built and linked.

Decisions worth knowing:

- `platform.h` turns on `REX_PLATFORM_LINUX` for Switch, so every Linux block ShiftGlue added
  after v0.10.0 is live on Horizon unless excluded. Excluded: the `mmap` view reservation in
  `xmemory.cpp` (the Switch branch now comes first), image-page retiring, thread-core pinning,
  `setpriority` priorities, `gettid`, `dladdr` in the MMIO fault log.
- Guest physical view `0xE0000000`: Horizon pages are 4 KB and the Switch `MapFileView` takes
  exact 4 KB offsets, so the offset is 0 in the runtime (`MapFileViewOffsetsAreExact` is true,
  `PhysicalHostOffset`) and in generated code (`pch_h.inja`). They must agree, or every access
  at `0xE0000000` and above lands 4 KB off.
- Fibers: masseffect-nx's `fiber_switch.cpp`. ShiftGlue's own assembly switch is Linux-only.
- GCC: `-ffp-model=strict` (clang) becomes `-ffp-contract=off` for GCC.
- Recompiled guest modules (FM4's two facades) cannot be `dlopen`ed: `dynlib_switch.cpp` has a
  static registry (`RegisterStaticLibrary`) and FM4 links the modules in with renamed exports.
- Not ported yet (performance or diagnostics only): masseffect-nx's SD block cache in
  `host_path_file`, event-driven GPU worker wait, presentation trace and own presenter thread,
  timed lock in `PosixCondition::Wait`, network log, `RexSwitchPerf*` counters in the hot paths
  (the counters exist; only the calls were dropped), native video. Host custom music
  (`host_music_switch.cpp`) is an inert stub.

### M2: FM4 NRO (`patches/fm4-static-recomp-switch.patch`)

Done on the build side (2026-12-03): `out/fm4-nx/fm4_static_recomp.nro` on the server (49.7 MB.
Copy in `out/` on the laptop, not committed). `_start` is first in `.text`, 9362 guest-function
aliases, both facade modules registered, NVK linked in. Built from the user's Rev 1 Europe disc.

Steps: `tools/prepare-game.sh <disc1.7z>` (unpack, extract, check `default.xex`), then
`release_analysis.py` + `rexglue codegen` and `tools/fm4-switch-build.sh` (or
`tools/regen-build.sh` for all three). Images: `tools/containers/host-tools.Containerfile`
(clang 20, 7zip) and `switch-build.Containerfile` (that + devkitA64, so CMake can run rexglue).

Fixes the GCC build needed in the code generator templates (`shiftglue-switch-port.patch`):
- `init_cpp.inja`: `PPCImageInfo` designators in declaration order (GCC rejects others).
- `pch_h.inja`: GCC drops `alias`/`weak` attributes written before `extern "C"`, so no
  `sub_XXXXXXXX` symbol existed. For GCC they now follow it.

SD card layout (title takeover, i.e. launch hbmenu by holding R over a game, for full memory and
a 39-bit address space. Applet mode from the album is too small):

```
sdmc:/switch/fm4/fm4_static_recomp.nro
sdmc:/switch/fm4/game/        the extracted Disc 1 (default.xex, Media/, ...: 4065 files, 7.6 GB)
sdmc:/switch/fm4/config/shaders/  the shipped first-race pipeline list (4D530910.fbo.vk.signs.xpso)
sdmc:/switch/fm4/user/        created by the game: saves, settings, shader cache
```

Override with `--game_data_root` / `--user_data_root` if needed. Largest disc file is 0.44 GB,
so FAT32 is fine.

## 8. What the user must supply

- A Switch that runs Atmosphère homebrew with title takeover.
- Their own FM4 Disc 1 (1.0 PAL/USA or Rev 1 Europe/USA; checked by `tools/prepare-game.sh`), as
  ISO or GOD. No game data goes into this repository. The user's disc is Rev 1 Europe.

### 8.1 Disc 1 vs Disc 2 content (checked 2026-12-05)

- **All tracks are on Disc 1.** `Media/tracks` on Disc 1 holds the 24 track folders (Alps, AmalfiGP,
  Autopark, Catalunya, CrownJewel, FujimiKaido, Hockenheim, Indi, Infin, LagunaSeca, LeMans,
  MapleValley, Motegi, Mugello, Nurburgring, NurburgringF1, RoadAmerica, RoadAtlanta, Sebring,
  Silverstone, SunsetInfield, Suzuka, TopGear, Tsukuba). Raced on the Linux reference without any
  Disc 2 content: Bernese Alps, Camino Viejo, Circuit de Catalunya GP, Fujimi Kaido, Hockenheimring,
  and the Nuerburgring Nordschleife full circuit (20.76 km).
- **Disc 2 is cars and strings.** The Disc 2 image holds car content packages
  (`content/.../00000002/`, about 3 GB) and `disc2strings.str` string tables. Car select shows a
  `DISC 2` ribbon on those cars (for example the 1980 Abarth 131, the first car under Abarth).
- **The "INSERT DISC 2" prompt comes from picking such a car** (or from a timed button run that
  overshoots the maker/car list), not from a track. Neither the console nor the Linux reference has
  Disc 2 installed on purpose, so use a Disc 1 car: Cadillac CTS-V (maker list: RIGHT x11 from
  Abarth, then RIGHT x1), and check the screen before pressing A on a car.
- Menu navigation on the server is timing-sensitive (menus run at 7-10 fps and drop presses):
  verify the environment/car name on screen before A. The title screen ignores the first A press.

### 8.2 Disc 2 cars: installed content (2026-12-05)

The Disc 2 cars now load. The game reads them as installed marketplace content, as on a real
Xbox 360 after the disc's install step. No DISC 2 ribbon shows, and no "INSERT DISC 2" prompt
appears.

- **What Disc 2 holds.** `content/0000000000000000/4d530910/00000002/` has four STFS packages
  (`PIRS`): `4d53091000000001` to `4d53091000000004`, 552 to 814 MB each, 2.9 GB in total. The
  first one is "1950-2000 Model Year Car Pack". Disc 2's `media/stringtables/*/disc2strings.str`
  is not needed. The car names come from `StringTables_pri_15N.zip` inside each package.
- **How the game finds them.** The game enumerates content type `00000002` for user 0. The SDK
  lists one folder per package under
  `<user_data_root>/0000000000000000/4D530910/00000002/<package>/`. A header file sits in
  `<user_data_root>/0000000000000000/4D530910/Headers/00000002/<package>.header`. The game
  mounts each package as `DLCRoot0:` to `DLCRoot3:`.
- **The cvar `content_install_dir`** (shiftglue-sdk, `src/system/runtime.cpp`). Set it to a
  folder of package files. At title start, before the game code runs, the runtime extracts
  each package that is not installed yet (`ContentManager::InstallPackagesFromDirectory`). It
  skips a package when both its folder and its `.header` exist. A failed install removes its
  own folder and header.
- **Linux reference.** Pass
  `--content_install_dir=$HOME/fm4-switch/game/disc2/content/0000000000000000/4d530910/00000002`.
  The first run extracts the four packages in about 4 s. Proof run on the Linux reference:
  - The main menu lost its INSTALL DISC 2 tile.
  - The enumeration returned 4 items.
  - The 1980 Abarth 131 raced on Bernese Alps on the autopilot (`out/disc2-abarth131-race.png`).
- **Write scope, checked on the Linux reference.** The install creates files only in
  `user/0000000000000000/4D530910/00000002/` (508 files) and
  `user/0000000000000000/4D530910/Headers/00000002/` (4 headers). It deletes nothing. The save
  folder stayed byte-identical (SHA-256 of all its files before and after the install run).
- **Console.** Not tested on the console: memory with the extra car packages, and the load time from SD.
