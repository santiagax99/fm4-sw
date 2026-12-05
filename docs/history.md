# History: the dated log

Emulator bring-up, merge audit and other dated notes that belong to no single topic. The first line below is the status line of the original plan.

This text was moved verbatim out of the former `docs/PLAN.md`. Section numbers and mentions of "section 7" or "PLAN.md" in old entries refer to that file's old layout. The map is in [README.md](README.md). Entries keep their original order.
New notes on this topic go at the end of this file.

Status (2026-12-03): research done, nothing built yet.


- Answered (2026-12-03, NVK GM20B inside the Eden emulator): NVK reports Vulkan 1.4, and every
  feature ShiftGlue's device creation requires (independentBlend, vertex/fragment stores and
  atomics, geometryShader, fillModeNonSolid), plus fragmentShaderPixelInterlock (the ROV path).
- Emulator testing (Eden v0.2.1, `tools/emu-run.sh`, headless on the build server or with a
  window on the laptop): the NRO starts, `main`, cvars, paths, the `fh1` GPU plugin and NVK device
  creation work. Then Eden itself crashes (SIGSEGV in its GPU thread, a page-table bitmap lookup)
  on NVK's first GPU work, with any Eden renderer. Two real bugs found this way and fixed:
  `cvar::Init` with `argc == 0`, and the Switch GPU plugin loader expecting the name `xenos`.
- Ryujinx (Ryubing 1.4.0, laptop, built from source with
  `patches/ryujinx-allocspace-fixed-offset.patch`: its `AllocSpace` with `FixedOffset` recorded
  the reservation at the wrong address, so NVK's fixed `MapBufferEx` failed with BadValue): NVK
  creates the device and a 1920x1080 swapchain, the guest memory window is mapped, then the first
  guest memory write faults. The Switch memory layer maps committed chunks into the views on a
  fault (`RexGmFaultIn` from `__libnx_exception_handler`), and write watching for the Xenos GPU
  emulation also uses faults. Ryujinx and the yuzu forks do not deliver user exceptions
  (no `ReturnFromException`), so they cannot run this runtime without adding that to the emulator.
  `NVK_SWITCH_VA_LOW` / `--nvk_va_low` / file `sdmc:/nvk_va_low` (bottom-up GPU VA) stays as an
  emulator aid. It was not what Ryujinx needed.
- Found through Ryujinx, and it breaks the console build too: the switch-devkitA64 toolchain links
  with `--allow-multiple-definition` (NVK's Rust archives each carry the Rust std), so the three
  statically linked images (main + two facades) silently merged their same-named symbols:
  `PPCImageConfig`/`PPCFuncMappings` (the runtime registered the SpeechFacade image as the main
  one and `--gc-sections` then dropped the whole game: the NRO went from 49.7 to 109.5 MB once
  fixed), `xstart`, and each image's PPC register save/restore helpers (`__savegprlr_N`,
  `__restfpr_N`, `__savevmx_N`, ...: the game called SpeechFacade's copies). Fixed with a
  generated forced-include header per facade module (Fm4RexGlue.cmake) and a GCC
  `DEFINE_REX_FUNC` that derives the `__imp__` name from the expanded name (pch_h.inja).
- Emulator mode (file `sdmc:/rex_emulator`, NRO built with `REXGLUE_SWITCH_HEAP_MB=3072`,
  `tools/build-emu-nro.sh`, Ryujinx DRAM 8 GiB): committed guest memory is mapped into every view
  at once and page protection is not applied, so nothing depends on user exceptions. Write
  watches never fire, so the GPU can miss CPU writes. Console behaviour is unchanged.
- FM4's `FileSha256` had no implementation outside Windows/macOS (the code image check said
  "default.xex cannot be read"). It now uses the SDK's SHA-256.
- Furthest emulator run (2026-12-03, patched Ryujinx on the build server: `tools/ryu-run.sh`,
  Xvfb + lavapipe, DRAM 8 GiB): the game's main thread runs its Xbox 360 startup (kernel
  imports, threads, xam, both facade modules loaded through the static registry), reads its
  render scenarios, starts audio (audout 48 kHz) and creates its first graphics pipeline. Then
  Ryujinx itself fails: its shader translator lacks NAK instructions (`PrmtI`), it guesses
  storage buffers from NVN conventions (patched to skip unknown ranges:
  `patches/ryujinx-multirange-null.patch`), and it segfaults natively. Going further in an
  emulator means finishing Ryujinx's GPU emulation for NVK. The console is the next real test.
  Later the same day: PRMT implemented in Ryujinx's shader translator
  (`patches/ryujinx-prmt.patch`), and its invalid-access handler made non-reentrant
  (`patches/ryujinx-invalid-access-reentry.patch`: the "segfault"/stack overflow was the
  handler recursing while it printed the guest stack).
- The two faults ~21 s in, resolved (2026-12-03):
  - "Invalid access at VA 0x1" is not the game: Ryujinx's scheduler reads a thread name from
    guest TLS (`KScheduler.Schedule -> KThread.GetThreadName`), which libnx threads do not have.
    Harmless log noise.
  - The real crash was the XDK heap (RtlHeap free-list walk in `sub_82760CF0`, called from the
    heap extension `sub_82761628`) reading `0 - 8` because the last free-list node, 0x40674C28,
    had been zeroed after it was linked. A watch on the node (shadow alias and window agreed, so
    the view mapping was fine) and a trace on `NtReadFile` found the writer: FMOD reads
    `Placeholder.fev` in 128 KB chunks into a heap buffer, and the last read, at end of file,
    returned 0 bytes yet zeroed all 128 KB, a live heap block included. The 360 writes only the
    bytes it read. Fix in `HostPathFile::ReadSync`: a file opened without write access asks the
    host for no more than what is left. Not known which layer zero-fills (libnx fsdev, or
    Ryujinx's FS service via LibHac). Console may be affected too, and the fix covers both.
  - Also fixed on the way, though it did not fire here: `NtAllocateVirtualMemory` decided
    whether to zero a commit from the first page alone and then zeroed the whole range. It now
    zeroes only the parts that were not committed before.
- With those fixes the game runs in Ryujinx past 3 minutes with no crash: 600 frames
  (~96k draws, ~10k resolves, 11 render surfaces, 48 MB of textures) on lavapipe, and Ryujinx
  presents ~5 FPS. **The presented image is black** (`tools/ryu-run.sh` now saves the last frame
  to `upstream/ryu-screen.png` via Xvfb `-fbdir` and `tools/xwd2png.py`). Next wall: whether the
  game is still on a dark screen, or presentation / emulator mode (no write watches, MMIO ranges
  committed no-access) loses the image.
- **The black screen after brightness was self-inflicted (found with the Linux reference).**
  `tools/fm4-linux-build.sh` builds the same sources for Linux x86-64 on the server;
  `tools/fm4-linux-run.sh` runs it headless (Xvfb + lavapipe) and `tools/fm4-linux-view.py`
  shows the screen and gamepad buttons in a browser (`ssh -L 18770:localhost:8770`, then
  http://localhost:18770/). With the console's save copied in, the PC build went just as black
  after brightness, with the same log lines: the open filter that refused
  `ie_welcome_video.wmv` (my `fm4_skip_intro` extension) makes the game wait forever, it does
  not skip. Without the filter the video plays. With the file redirected to the short
  `Saving.wmv` (filter now rewrites the path, it cannot refuse) the clip ends and the game
  goes on to the first race ("HOW TO PLAY" loading screen, `Render scenario pushed: race`).
  Everything concluded about the "black menu" between runs 9 and 21 (GPU wait, MSAA, depth,
  empty scene pass) described this self-made state, not a port bug. Lesson: build the reference
  first. An idle title screen goes to the attract video (`forza_intro.wmv`) after ~10 s.
- Real console-only difference still open: on the title screen the car inside the "4" is
  missing on the console (probe: 5 % lit against 43 % on PC) and appears only briefly after A.
- Merge audit (`masseffect-nx` changes vs base v0.10.0 that are missing from ShiftGlue): 113
  files, 73 hunks clearly made for Switch. The merge kept only `REX_PLATFORM_SWITCH` blocks and
  Switch-only files, so unguarded or `__SWITCH__`-guarded changes were dropped. To port, in order:
  `threading_posix.cpp` (timed lock in waits, WaitAny spinning on 0 ms sleeps, APCs without
  signals, notify only with waiters). Ring buffer read pointer published while executing and the
  Switch write-pointer wait (`graphics/command_processor.cpp`). SD I/O (read-ahead window, block
  cache, failed opens answered from the in-memory tree, no stat per open). Saves
  (`NtFlushBuffersFile` honest, renames of open files). Presenter swapchain recovery. Pipeline
  creation thread priority. Critical section spin count. Audio hunks to be checked.
  Also fixed: the Vulkan pipeline cache never grew past its first save on Switch (Horizon refuses
  to rename onto an existing file), and "Too few processor cores" is logged once instead of
  120 times a second.
- Ryujinx diagnostics in `patches/ryujinx-invalid-access-reentry.patch`: on an invalid access it
  also logs the managed stack, the recompiled PPC context (`X19`) and guest memory around it
  (`X20` is the membase), including the free list at `r9`. The JIT's reported PC is stale (it
  points at the last call target). `memory_manager_mode` `SoftwarePageTable` reproduces the same
  crash more slowly. `HostMapped` is the default.
- `tools/ryu-run.sh` stops emulators by binary path: Ryujinx renames its main thread to
  `HLE.GuestThread`, so `pkill -x Ryujinx` missed them and five stale runs filled `/dev/shm`
  (the next run then died in `SetHeapSize`). A C++ throw in emulator mode is fatal: GCC 15's
  unwinder executes `mrs gcspr_el0`, which Ryujinx does not implement (console: `chkfeat` is a NOP).
  Useful scripts: `tools/ryu-run.sh` (server, headless), `tools/build-ryujinx.sh`,
  `tools/gdb-last-segv.py` (too slow for Ryujinx: .NET raises SIGSEGV constantly).
- Licence: confirm with the authors before publishing that GPL-3.0 for the combined port is fine.
