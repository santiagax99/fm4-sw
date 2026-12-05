# Stability: crashes and fixes

Crashes, hangs, Atmosphere faults and their root causes and fixes.

This text was moved verbatim out of the former `docs/PLAN.md`. Section numbers and mentions of "section 7" or "PLAN.md" in old entries refer to that file's old layout. The map is in [README.md](README.md). Entries keep their original order.
New notes on this topic go at the end of this file.

- Crash cause (run 42, `out/console-run42/rex/rex_crash.log`): `Protect` failed with 0xCE01 (the
  process is out of kernel memory blocks) while unwatching a 256 KB range, the page stayed
  unmapped, the stale-protection recovery tried to map the single page back, failed again, and the
  write fault became fatal. Same root as run 27. Kernel blocks in the window swing between about
  6000 and 13000 in races (runs 38, 41, 42) as 41-48k watched 4 KB pages are unmapped and mapped
  back. The crash is a spike between two 10 s reports, more likely at a higher frame rate. Fix in
  NRO `ea1522ef` (`xmemory.cpp`, Switch only): when the page cannot be mapped back the fault is
  reported handled, and the exception handler performs the write through the shadow alias. The
  page heals at the next successful Protect. The block count itself is unchanged. The next step if
  stalls show is coarser write watching (fewer, larger holes).
- Atmosphere crashes (five in two days, two today in run 61 and run 65 starts): all four
  `atmosphere/fatal_errors` reports are the same abort (0xFFE) of `ams.mitm` (program
  0x010041544D530000) at one place (pc +0xA1348, lr +0x6E0B4) with x0 0xEC01 (kernel Cancelled)
  and x2 0xF601 (ConnectionClosed). Both crashed game logs end at the same line, 13.7 and
  15.9 s after start, when the streaming threads 82A7F468/82A7F510 start reading files. The
  SDK's SaltyNX client could release 'sm:' for a few milliseconds in attempts 3-14 (seconds
  3-14 after start) to make room for its session; NRO `5db271f5` never does (constant
  `kAllowDropSm`), since raising the session cap works on this console. A hypothesis until a
  series of launches stays clean.
  Refuted: the user reports Atmosphere still crashing at startup on the later NROs (from
  `5db271f5` on, which never release 'sm:'). Next suspects, when the crashes are taken up again:
  the SaltyNX client as a whole (its IPC at startup), or `ams.mitm`'s fs mitm under the game's
  startup burst of file opens. Parked for now at the user's request.
- Atmosphère "panic" at guest start (3 times, intermittent): not the kernel. All three
  `/atmosphere/fatal_errors/report_*.bin` are a std abort (desc 0xFFE, x27=8,
  x28=A55AF00DDEADCAFE) of program 010041544D530000 = `ams_mitm`, same pc (module+0xa1348).
  Not investigated further yet.
- Known exit-path crash (masseffect-nx code): the `switch_perf` profiler thread keeps probing
  SaltyNX and writes to a closed `stderr` after the process starts exiting.
- 48c0ff52 on the console: the race and Continue pass with no crash (c14f7ec4 crashed there).
  Suspected regression: flicker in the race and missing GUI on the loading screen after car select
  (`out/console-lap2/burst-8.jpg`). The suspect is fix 2: invalidating a whole 64 KB granule also
  drops neighbouring data that exists only on the GPU. Fix 2 is now opt-in
  (`switch_unwatch_whole_granule`, default false). Fix 1 stays on. NRO
  `out/fm4-nx-audio/fm4_static_recomp-464927f4.nro` (sha256 464927f44c78..., ELF `-464927f4.elf`).
  A/B on the same screen: the cvar off, then on.
- The second-race SIGSEGV found on the way has its own entry below. Root cause: ~XThread cleared
  another thread's current fiber (second-race-sigsegv.md). With his fixed runtime, 4 race entries
  ran clean (run E).
- "START RACE ignored" on the pre-race menu (console runs on bb109aac and a5f5d3c5, 3 of 4
  attempts, logs in `out/console-baseline-bb109aac/` and `out/console-a5f5d3c5/B/`): not a hang and
  not a port bug. It is the game's own menu behaviour, met with single short presses at long gaps.
  - The game's flow: PAUSE -> RESTART -> confirm goes back to the pre-race menu (START RACE,
    STARTING GRID, ...) with the cycling camera. That happens on Linux too. It is how FM4 restarts.
  - The pre-race menu's left panel hides itself a few seconds after the last input. The first
    press while it is hidden only shows the panel (and is used up), the second one selects. The
    the test pressed one button at a time with 30-90 s between presses (screenshots in
    between), so every press found the panel hidden and only brought it back: A, the D-pad and B
    all "did nothing". The one entry that worked (bb109aac launch 1, 03:18:21 -> 03:18:28) pressed
    A 7 s after the menu appeared, while the panel was still up.
  - Reproduced on the build server (NV=1, Linux reference, the console's config:
    `fm4_race_cost_cuts`, `fm4_mirror = false`, LOD low, no driver, menu reflection rate 0.25, native
    LZX / math / audio, `fm4_ai_physics = 3`, 960x540, both menu cuts. With a copy of the console
    save backup, whose `ghosts` content opens as on the console). Run folder
    `out/run-ghosts2` on the server:
    - 6 of 6 PAUSE -> RESTART -> pre-race menu -> A, A (1.5 s apart) started the race.
    - On the pre-race menu after 20 s idle, a single A (0.2 s) three times in a row: the race never
      started, each press only showed the panel. Then A, A one second apart: the race started at
      once. Shots: `out/start-race-hang-evidence/` (before and after a single A).
  - Ruled out on the way: the race-only cuts and `g_race_session` (the console config starts and
    restarts on Linux), the mirror hook, the the menu cuts of the resolution work (bb109aac has none), the ghosts
    content package.
  - Second, Switch-only factor: lost short taps.
    - A short remote tap holds a button for about 50 ms.
    - The game reads the pad once per main-loop tick (`sub_822B58E8` -> `sub_828CF468` ->
      XInputGetState `sub_82CAFBE0`). The stuck console menu ran at about 11 fps.
    - On the server at `fm4_debug_vblank_hz = 11` (11 ticks per second, measured with
      `fm4_frame_wait_log`), 11 of 20 taps of 50 ms were read.
    - The Switch driver (`SwitchInputDriver::GetDeviceState`) returns the buttons held at the read,
      but bumps the packet number for any change since the previous read. A tap released before
      the read therefore still counts as "activity" (it shows the hidden panel) but the press itself
      is lost.
  - Fix in the run script (no build): on the pre-race menu, and on any FM4 menu with a hiding panel, press
    twice about 1 s apart (the first press shows the panel). Hold each press about 150-200 ms
    (press, sleep, release) instead of a short tap, so a 9-12 fps menu cannot miss
    it.
  - Port improvement, done in the SDK: `input_tap_latch` (default true, read live).
    - `SwitchInputDriver` gets a libnx sampler thread (priority 0x2B, every 4 ms, its own `PadState`
      per pad).
    - The thread records each button's up -> down edge into the slot's `TapLatch`
      (`include/rex/input/switch/tap_latch.h`).
    - `GetDeviceState` adds the buttons pressed since the previous read and already up again to the
      returned state, once, and bumps the packet number for that read and the next.
    - Held buttons, sticks and ZL/ZR read as before. A button held at the previous read and released
      since is not reported again. Taps are not latched while inactive, while the debug overlay is
      open, or during `input_play`.
    - Unit test `tests/unit/input/tap_latch_test.cpp` (6 cases), run on the host: 20 of 20 taps of
      50 ms at 11 reads per second (fewer without the latch), and identical reads with and without
      it for 100-500 ms presses at 30 reads per second.
    - The Linux path (SDL, scripted input) does not use this driver, so the server experiment cannot
      show it. A console check with 50 ms taps on the about 10 fps career menu does.
- **SIGSEGV on the second race entry (Linux reference, 2026-12-05, crash triage).**
  - Route: Free Play, one full race, Quit, Continue, then Go Race again. It dies about 3 s later.
  - Reproduced in 4 of 4 runs without heaptrack: the run on :8, then three
    runs on :11, two of them under a gdb fiber trace.
  - Crash: `rex_fiber_switch` stores the stack pointer through `from == nullptr`, so the host
    thread has no current fiber. The call comes from the guest's SwitchToFiber in the game's
    fiber scheduler (`sub_8294B058`, lr 0x8294B168).
  - Root cause, from the trace (gdb breakpoints on `rexcrt_*Fiber*` and `Fiber::Destroy`):
    1. The scheduler thread starts the second race's scheduler: ConvertThreadToFiber at lr
       0x8294D98C, then the workers switch back and forth.
    2. On the same thread, the guest closes the handles of three threads that ended after the
       first race. The call path is `sub_82943410` -> `sub_8275EA00` -> NtClose ->
       `ObjectTable::ReleaseHandle` -> `~XThread`.
    3. `~XThread` destroys the dead thread's main fiber. `Fiber::Destroy()` sets
       `tls_current_ = nullptr` for every thread fiber, but `tls_current_` belongs to the calling
       thread, so the scheduler thread loses its own current fiber.
    4. Its next SwitchToFiber crashes.
  - Fix: `Fiber::Destroy()` clears `tls_current_` (and on Win32 converts back) only when
    `tls_current_ == this`. Files: `src/core/fiber_posix.cpp`, `fiber_switch.cpp`,
    `fiber_win32.cpp` in shiftglue-sdk.
  - Verified on :11 with the 09:22 game binary and the rebuilt `librexruntime.so`
    (`out/run-crash/bin-fix` on the server):
    - Under the gdb trace, three races ran in full. On race 2 the same three foreign
      `Destroy` calls through `~XThread` happened, then 77 more scheduler switches and race 2's
      teardown. No crash. The run ended on its timeout.
    - An independent run on :8 without heaptrack: 4 race cycles in 1200 s, no crash.
    - Console, NRO 05004991 (log 169, out/console-7b853d1d/A): two race entries in one boot, the
      second at 14:47:52 and the log runs 3 min past it. No Unhandled line, no rex_crash.log.
      Committed as shiftglue-sdk 3202943.
    - Under heaptrack (the original crash setting), race entries 1, 2 and 3 passed in one run (the
      thread Guest 8291B738 starts about 3 s after each Go Race: 3 starts, no core).
  - Console: `fiber_switch.cpp` had the same code and the guest path is identical, so the console
    can hit it at the second race entry. Signature to look for: a data abort at a tiny address in
    `rex_fiber_swap`, called from `SwitchToFiber_entry`.
  - NRO with the fix only: `out/fm4-nx-fiberfix2-srv/fm4_static_recomp-05004991.nro` (sha256
    05004991..., fm4-static-recomp e207d0d plus the 3 fiber files). Do not use dafc8073: it carries
    a temporary mirror.cpp scan.
  - Symbolization note: the dmesg `[offset,...]` value is a file offset. Add the text segment's
    vaddr minus its file offset (0x1000 here) before addr2line. `fm4_static_recomp[2ecbf62]` is
    vaddr 0x2eccf62, not 0x2ecbf62.
  - The first crash, under heaptrack, is probably the same bug seen from another thread: one
    heaptrack run crashed without the fix, and one passed with it. The mechanism below is inferred.
    - dmesg named a write to a read-only page in the D3D Clear rect writer (`sub_8236FE88`, guest
      0xB1029A4C, thread Guest 82464108) at the same moment.
    - On an unhandled fault the exception handler calls `signal(SIGSEGV, SIG_DFL)`, which is
      process-wide. Once the scheduler thread's null store had reset it, the next ordinary
      write-watch fault of any thread killed the process: here, the Clear writer on a watched
      ring-buffer page.
    - No log line was flushed and there is no core, so this is inferred, not proven. The two
      non-heaptrack crashes left no dmesg line at all.

- **QA for commit (crash triage, 2026-12-05): HUD mirror hook GO, LZX leak fix GO.**
  - Setup: Linux reference on :11, config A options. Route: career hub, then 3 Free Play race
    entries in one boot (Go Race, race, Quit, Continue), all camera views. Runs are in
    out/run-qa/run1..run5 on the server. Runs 1-5 drove with blind RT throttle. The final run
    used the autopilot on the shared binary 02d1aa20.
  - `Fm4HudMirrorOption` (src/mirror.cpp plus its TOML hook at 0x825230B4): GO.
    - Review: r3 is only used by the hooked `cmpwi`, then overwritten. With fm4_mirror on, or with
      the option already 0, nothing changes. The stored profile value is never touched.
    - The test save has Options/Mirror off, so the hook saw r3 = 0 and changed nothing there.
      A gdb run forced r3 = 1 to stand in for a profile with Mirror on:
      - with fm4_mirror true, the bumper view shows the mirror inset with a picture;
      - with fm4_mirror false there is no inset, and the hook logs "the HUD's mirror inset is
        hidden".
    - Cockpit mirrors: black with false, picture with true.
  - LZX decoder eviction (src/xmem_lzx.cpp): GO.
    - Review: a live stream is never evicted, because its guest counter equals next_frame even
      while paused. Entries in use are protected by in_use. A reused state address
      re-initialises the decoder. lzxd_free(NULL) is safe. There is no lock inversion.
    - The byte check: 84480 frames matched, 0 mismatched, 702 evictions.
    - Here, contexts stayed between 5 and 19 while evictions grew.
    - malloc in-use before race entries 1/2/3, in MB:
      | run | entry 1 | entry 2 | entry 3 |
      |---|---|---|---|
      | native LZX, RT | 505 | 529 | 545 |
      | native LZX off | 506 | 528 | 537 |
      | native LZX, autopilot | 505 | 525 | 527 |
      The LZX share is at most about 7 MB per entry, within ±10 MB. Before the fix it was about
      22 MB. There is background growth of about 9 MB per entry without LZX, a separate item for
      the memory work. One sample per entry is noisy (about ±8 MB).
  - All runs: no crash, no stuck menu, 3 of 3 race entries each.
  - Not reviewed here: autopilot.cpp and its CMakeLists line, which are the render work's
    work and are in the same tree.

- **Review: NVK sparse shared-memory buffer on the Switch (NRO ddc956ca,
  private Mesa copy), crash triage, 2026-12-05: GO for a console trial, not yet default.**
  - Binds and GPU work: the Switch bind context maps synchronously inside vkQueueBindSparse. The
    SDK flushes deferred binds in EndSubmission before the guest submit that uses them, and
    never unbinds. The bind context's CPU signal is supported by the Switch sync type. No race in
    this use.
  - Unbound pages are never touched in normal flow, because RequestRange makes uploads and
    resolve destinations resident first. A failed sparse VA allocation falls back to the dense
    buffer.
  - Open, console only: whether a stray read of an unbound sparse page reads zeros or faults, and
    the Turnip precedent of resolves reading back as zeros.
  - First console run acceptance, dense against sparse on the same screens:
    - no sparse-failure, quarantine or DEVICE_LOST lines;
    - matching "Guest output" brightness lines and screenshots;
    - heap headroom up by about 512 MB minus the touched pieces;
    - no load hitches from the synchronous 4 MB binds.
  - Fallback: `vulkan_sparse_shared_memory = false`.
