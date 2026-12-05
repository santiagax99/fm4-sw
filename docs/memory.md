# Memory: heap, headroom, NVK cache, LZX, XMA

The 4 GB budget on the console: crashes, heap growth, the allocation census, the headroom cuts and projections.

This text was moved verbatim out of the former `docs/PLAN.md`. Section numbers and mentions of "section 7" or "PLAN.md" in old entries refer to that file's old layout. The map is in [README.md](README.md). Entries keep their original order.
New notes on this topic go at the end of this file.

- LZX streaming: `sub_82C922F8` is part of the XDK's LZX decoder (`XMemDecompress`, statically
  linked, no strings): `sub_82C8C9D8` = `XMemDecompress` (reads XMem frames: 0xFF + 16-bit output
  and input sizes, or a 16-bit input size for a full 32 KB frame), `sub_82C8CAD0` = the stream
  variant (buffers output between calls, fields at +12264..+12280), both call the per-frame
  decoder `sub_82C8D388` -> `sub_82C8F750` (block types 1-3, 249-symbol length tree, 8-symbol
  aligned tree read in 3 bits, 256 literals, 32 KB frames). The game's zlib (`sub_82AE96B0`,
  `sub_82AED048`, it has zlib's error strings) is a different codec and not the hot one. The SDK
  has a libmspack LZX decoder (`lzx_decompress`, one-shot, used for XEX). Check hooks
  (`src/xmem_lzx.cpp`, `fm4_xmem_lzx_check`, added to the Rev 1 analysis file only, see the file's
  shortcut note) never fired in a reference race: streaming uses the stream variant, whose LZX
  state carries over between calls, so a one-shot replacement does not fit. A native replacement
  needs a per-context libmspack `lzxd_stream` fed frame by frame, hooked at `sub_82C8D388` plus the
  stream reset (`sub_82C8C950`), and a byte-for-byte check on the reference. Expected gain: about
  a second of decoder CPU per 10 s window around a streaming freeze, 3-5x less natively.
- LZX streaming, native decoder (`src/xmem_lzx.cpp`, replaces the `XMemDecompress` check hooks.
  Hook entries in the file's header comment, Rev 1 analysis only): `Fm4LzxFrameEnter` at the entry
  of `sub_82C8D388` (`return_on_true`) and `Fm4LzxFrameLeave` after its `bl sub_82C8F750` (r3 = the
  game's byte count). Every decoder state (context + 20) gets its own libmspack `lzxd_stream`. A
  stream starts when the game's frame counter (state + 11972, zeroed by the reset `sub_82C8D340`)
  is 0, and the window size comes from the position slot count (byte at state + 11957). Per frame
  the hook restarts libmspack's bit reader at the frame's source (as `sub_82C8FA20` does), sets
  `length = offset + size` and `frame = (offset + size) / 32 KB` so `lzxd_decompress` decodes
  exactly that frame (it otherwise decodes a frame ahead), and shifts the window when a short
  frame would make the next one cross the window's end (never seen). Options:
  `fm4_xmem_lzx_check` (decode both ways, compare, log counters every 256 frames) and
  `fm4_xmem_lzx_native` (decode into the game's buffer, store the bytes written, frame counter and
  total at state + 11024, skip the game's decoder. Latched per stream at its first frame).
  Findings: all streams use a 128 KB window (34 position slots), no E8 translation, frames are
  32 KB except the last of a stream (short frames = streams), no game frame of a size other than
  asked for. XMem has no pad byte after an odd-sized uncompressed block (the game's bit reader
  restarts at the next byte, `sub_82C8F9C0`), where libmspack (LZX as in CAB) skips one: the first
  check race had 3 mismatches, all in one stream from the frame where a 0x10067-byte uncompressed
  block ended (`bad block type` after the skipped byte; replayed offline from a dump of the
  stream). `block_length` is read by libmspack only for that skip, so the hook clears its low bit
  before a frame in which an odd uncompressed block ends. A block that starts and ends inside one
  frame still gets the skip (the XDK's blocks are about 64 KB, so only a stream's last block is that
  short. Shortcut note in the file). The SDK's one-shot `lzx_decompress` for XEX images skips that
  byte too. XEX loading works, so either XEX blocks are padded or none ends odd.
  Reference races (`out/fm4-linux-lzx`, run folder `out/fm4-linux-run-lzx` with throttle held from
  100 s so the car drives and the track streams; 260 s each): check mode 19200 frames in 4332
  streams (216 contexts), all matched, 0 native errors, 2 odd uncompressed block ends handled.
  Native mode 20224 frames in 4618 streams, 0 native errors, none passed to the game, race picture
  right (car at 91-101 km/h through the track's sections in both). Most frames come while a race
  loads (about 10k in 25 s), the rest while driving. Console test: `fm4_xmem_lzx_native = true`
  (`fm4_xmem_lzx_check` is for the reference only: it decodes twice). NRO
  `out/fm4-nx-lzx/fm4_static_recomp.nro`, sha256 `6d242dab` (symbols:
  `out/fm4-nx-lzx/console-sd-6d242dab.elf`), built from the shared tree. The native decoder, carried into the console builds, ran clean on the
  console: 29184 frames, 0 errors (CPU gain not measured).
- The resolution work traced run 53's `std::bad_alloc` to `VulkanPipelineCache::SaveVkPipelineCache`:
  saving the about 100 MB driver pipeline cache takes one allocation of that size, which fails with
  about 120 MB untouched. The console config now has `vulkan_pipeline_cache_persist = false`
  (stored pipelines are precreated at load anyway; the load gets longer, about 20 ms per pipeline).
- Memory budget: FM4 uses about 2 GB VRAM at 3x on PC. At 1x on a 3.2 GB homebrew budget the
  texture cache limits need measuring.
- Memory crash at 960x540 (NRO `c14f7ec4`, `out/console-crash-c14f/`, about 5 min of play): the
  cause is the process running out of kernel memory blocks (0xCE01), not malloc. The first
  `Protect` failures are map-backs in the A0000000 view (window base mod 2 MB 0x190000). Then
  `AllocFixed` could not commit, and the game wrote to guest 0. The heap still had 256 MB never
  taken. The `bad_alloc` entries in `rex_crash.log` come from older runs (other image bases).
  Over the 10 s reports:
  - guest backing plateaus at 540 MB and 57 chunks;
  - watched pages are flat in the race at 45-51k;
  - window blocks swing 3.5-6.8k, nearly all mapped blocks under 64 KB (6569 of 6765 at the
    last report);
  - GPU device memory stays flat at 770-810 MB, textures at 64 MB, LZX contexts at about 197.
  Malloc still grows 2552 -> 2668 MB from minute 2 to the crash, source not found yet.
- Cause in `guest_memory_switch.cpp`: `RexGmProtect` mapped each 4 KB page back with its own
  `svcMapProcessMemory`. Since 13.0 the kernel does not merge the first block of a mapping with
  its left neighbour, so unwatching 256 KB left 64 blocks for good, while `xmemory.cpp` already
  sends one Protect per run. Fix: one kernel call per run of contiguous pages of one chunk. The
  protection table is updated only after the call succeeds.
- New diagnostics in the 10 s `guest pages` line:
  - window free blocks and "unmerged" blocks (a mapped block starting where an identical one ends);
  - process-wide blocks by kind (window, heap, heap with attributes such as GPU-mapped buffers,
    code aliases, free, other);
  - watched runs and no-access pages.
  `memory_switch.cpp` also logs the same census once at the first 0xCE01. If "unmerged" stays
  high, the kernel does not merge. If free blocks dominate, the holes themselves are the cost.
- Second fix, in `xmemory.cpp` (approved for this change):
  `TriggerCallbacks` now unwatches whole write-watch granules, the way `EnableAccessCallbacks`
  arms them (`switch_write_watch_granularity_kb`). Exact unwatch left mapped slivers between
  holes. Its cost is extra invalidations: compare texture reloads per frame and fps with runs
  111/113. The limit is 0.5 ms of GPU per frame or 2 % fps.
- Malloc growth (+116 MB from minute 2): a per-caller allocation census is not cheap (it needs a
  newlib malloc wrapper with stack capture), so it is left for the next NRO.
- NRO with both fixes and the census: `out/fm4-nx-audio/fm4_static_recomp-48c0ff52.nro` (sha256
  48c0ff52d6c6..., ELF `fm4_static_recomp-48c0ff52.elf`, 21:54). Needs
  `switch_write_watch_granularity_kb = 64` in the config for the second fix. Pass: a 10-minute race
  at 960x540 where window blocks and watched pages plateau, malloc grows less than 100 MB after
  minute 2, and the game does not crash.
- 464927f4 on the console: a full race with no flicker and no memory crash, so fix 2 caused the
  flicker and stays off. Lap 3 log (`out/console-lap3/fm4_static_recomp_099.log`, no rex_profile):
  no 0xCE01. The heap still leaks: the Vulkan budget, which tracks free memory, falls
  1147 -> 1088 MB in 3 race minutes while device memory (770-800 MB) and textures (64 MB) stay
  flat.
- Heap census by call site, off by default (`malloc_census_kb`, 0 = off, 64 suggested):
  - `src/ui/switch_malloc_census.cpp` wraps malloc, free, calloc, realloc, memalign,
    aligned_alloc and posix_memalign through the linker (`rexglue_switch.cmake`, startup OBJECT
    library). When off, each wrapper costs one relaxed load and a branch.
  - When on, allocations are sampled by bytes, about one per interval (tcmalloc's method). A sample
    records four return addresses from the frame records, bounded by the thread's stack.
  - Every 60 s, warning lines "Heap census ..." give the top sites by growth since the first report
    and the largest sites, as image offsets (addr2line on the ELF).
  - Host test with libnx stubbed: a 38.15 MB leak among 400k churned allocations is estimated at
    38.14 MB, and the tables return to zero after all frees. Without carrying the overshoot it read
    13 % low.
  NRO `out/fm4-nx-audio/fm4_static_recomp-27506e87.nro` (sha256 27506e87e248..., ELF
  `-27506e87.elf`). It also carries the a filesystem fix, which was in the tree.
- 27506e87 with `malloc_census_kb = 64` died at boot twice: `std::thread::detach()` throws
  `std::system_error` on Horizon (from CreateFileMappingHandle in Memory::Initialize). Fix:
  - the reporter runs on a libnx `threadCreate` thread that sleeps with `svcSleepThread`
    (`RexMallocCensusStartReporter`);
  - it starts from the first AllocFixed at least 10 s after the window is reserved, once the
    runtime is up;
  - the report body is in try/catch;
  - sampling and the wrappers contain no C++ and never throw.
  Server build: NRO `out/fm4-nx-audio-srv/fm4_static_recomp-b05e1f0c.nro` (sha256
  b05e1f0c5945..., ELF `-b05e1f0c.elf`). Never booted with the census on.
- Heap growth reproduced on the Linux reference (server, display :8, 2026-12-05):
  - Setup: run dir `out/run-heap`. Options in `opts.txt`, derived from
    `out/fm4_static_recomp-E1-960.toml` plus `--spirv_specialize_texture_signs=true`. A copy of the
    console career save. heaptrack 1.5.
  - Route: Free Play or the career Asian Tour event (the boot route branches on timing), then
    cycles of: Go Race, start, drive 100 s, Quit Race, Continue (scripts `cycle*.sh`).
  - Each run ends in the menus at a fixed time. Live heap is compared with `heaptrack_print -d`.
- Live heap retained after one race and back in the menus (run D minus run A, +83 MB). Note that
  this compares across routes: D ends in a career menu, A in Free Play. The top 7 sites cover 98 %:

  | Site | MB | Where it runs |
  |---|---|---|
  | NVIDIA driver pipelines (`VulkanPipelineCache::EnsurePipelineCreated`) | 27.9 | Linux only |
  | native LZX decoders (`lzxd_init` from `Fm4LzxFrameEnter`) | 21.7 | shared |
  | `DeferredCommandBuffer` submission tapes (13 objects) | 12.6 | shared |
  | ffmpeg XMA decoders (`XmaContext::PrepareDecoder` -> `avcodec_open2`) | 9.1 | shared |
  | draw record vectors (`CommandProcessor::RecordRegisterRun`, `ExecutePacketType3Draw`) | 7.5 | shared |
  | SPIR-V translations | 2.3 | shared |

- Per further race, same route (run H3, 3 races, minus run D, 1 race): +50.3 MB for two more
  races.
  - `lzxd_init`: +44.3 MB (88 %), about 22 MB per race entry.
  - NVIDIA driver: +8.3 MB.
  - ffmpeg: +1.5 MB.
  - The tapes shrink (-5.2 MB) and the record vectors are flat.
  - Process RSS without heaptrack (run E, 4 races on the fiber-fixed runtime) at track select:
    1836, 1931, 1962, 2001 MB.
  - So the bounded caches fill on the first race, and the native LZX decoder table grows with
    every race entry.
- LZX decoder leak (shared, but not the console's +116 MB):
  - `xmem_lzx.cpp` keeps `g_decoders`, an unordered_map keyed by the guest decoder-state address,
    and never erases an entry. Each race entry creates about 95 contexts at new guest addresses, of
    about 220 KB each. Over the H3 run "contexts" goes 183, 200, 296, 312, 391, 408.
  - On the console that step happens only at the first race load, inside the first 2 minutes:
    c14f goes 76, 93, 141, 176. After that the count creeps by about one per load event: c14f
    192 -> 197 while malloc grew 116 MB; lap3 192 -> 206. So within one race it explains about
    1-3 MB, not the 116 MB. It does cost about 22 MB at every further race entry.
  - The game initializes contexts in its own memory: `sub_82C8C878` initializes, `sub_82C8C8F0`
    returns the size, `sub_82C8C950` resets. There may be no XMem destroy call to hook.
  - Fix design for the LZX owner (`xmem_lzx.cpp` is not ours):
    - The sweep must not race the decoders in use. `Fm4LzxFrameEnter` uses `Decoder*` outside
      `g_decoders_mutex`, and it bumps `next_frame` before `DecodeFrame` and stores the guest
      counter after it. Several loader threads decode at once.
    - Add an in-use count and a last-used time to `Decoder`, both set under the mutex.
    - At each stream start, under the mutex, free only decoders that are not in use and idle for
      more than a few seconds, and whose guest state is gone: either the page is no longer
      committed (check with the heap's QueryProtect before reading), or the counter at
      state+11972 differs from `next_frame`.
- Smaller shared fix: cap `submission_free_tapes_` (command_processor.cpp) at a few tapes and
  shrink tapes whose stream capacity exceeds a few MB. Saves up to about 12 MB after a heavy load.
- The console's +116 MB after minute 2 is Switch-only. In c14f's 10 s profile blocks the malloc
  steps line up with NvMap creation bursts:

  | Block | malloc step (MB) | NvMap creations per second |
  |---|---|---|
  | 12 | +13 | 11.5 |
  | 21-22 | +17 | (none) |
  | 24 | +35 | 25.7 |
  | 26 | +37 | 37.3 |
  | 27 | +8 | 11.2 |

  - Blocks without NvMap activity stay flat, with one exception: blocks 21-22 (+17 MB, the 5 fps
    hitch) had none, and their source is not identified.
  - Pipelines created are 0, textures loaded 0, and Vulkan device usage stays at 766-787 MB.
  - So the growth is host memory behind NVK buffer objects (`nvMapCreate` on newlib heap memory)
    that NVK keeps after the device usage falls back, for example a BO cache, upload or command
    pools. The Linux reference cannot see it (NVIDIA driver).
- One console check to confirm it: an NRO with both the census and the fiber fix, with
  `malloc_census_kb = 64`, racing past minute 5.
  - b05e1f0c has the census but not the fiber fix, and it has never booted with the census on.
    Without the fiber fix, play one race only.
  - The "Heap census ... growth" lines should put the top growth in NVK BO frames (the
    `nvMapCreate` callers in Mesa), in steps at the NvMap bursts.
  - The LZX site should stay at a few MB within one race, and grow about 20 MB per further race
    entry.
- LZX decoder table fix (`xmem_lzx.cpp`; reviewed here):
  - `Decoder` gets an in-use count and a last-used time, taken and dropped under the mutex by a
    guard on every return path.
  - At a stream start, at most every 2 s, the table frees a decoder only when all hold: it is not
    the current state, not in use, idle for 10 s or more, and finished. Finished means the game
    decodes it, its guest page is no longer committed (heap QueryRegionInfo), or the guest frame
    counter at state+11972 differs from its `next_frame`.
  - The summary line gains "evicted N".
  - Linux build: `out/fm4-linux-heap`. Snapshot used for the runs: `out/run-heap/bin-lzx`.
  - Result, same route (Free Play), heaptrack: one race entry (V1) 621.5 MB live, five race entries
    (V5) 627.6 MB, so +6.1 MB. The goal was within about 10 MB. Before the fix two extra races
    added +50 MB.
  - `lzxd_init` -0.2 MB. LZX counters at the end of V5: contexts 15, evicted 756, streams 24956.
  - No decode regression: check mode (`fm4_xmem_lzx_check`, native off, 4 race entries) compared
    every frame with the game's own decoder: 84480 frames, 84480 matched, 0 mismatched, 0 native
    errors, 702 evicted, no crash.
  - NRO: `out/fm4-nx-lzxfix-srv/fm4_static_recomp-697d54ca.nro` (sha256 697d54cacf82...). It
    carries the census and the fiber fix as well. It is not uploaded: console work is
    stopped by the user.
- Console headroom drop, launch A (log 169, NRO 05004991, about 14 min, two race entries):
  - The Vulkan budget fell 1384 -> 944 MB and the headroom (budget - used) 828 -> 108 MB. The
    budget follows the newlib heap's never-taken part (1847 -> 60 MB). On the Switch device memory
    comes out of that heap.
  - Phases from rex_profile (malloc in use includes NVK device memory):

    | Phase | malloc (MB) | guest backing (MB) | new NvMap maps |
    |---|---|---|---|
    | boot to the career menu | +1202 (1281 -> 2483) | 70 -> 526 | 388 MB |
    | menu, until the race load | +18 | flat | 20 MB |
    | first race load and race | +308 | +26 | 103 MB in 602 maps |
    | quit, continue, second entry | +84 | +8 | 50 MB |
    | second race to the end | +16 | flat | 9 MB |

  - Per further race entry, about 80 MB:
    - NVK buffer objects behind NvMap: about 50 MB, while Vulkan device usage only goes
      849 -> 836-891;
    - LZX table: about 22 MB, fixed now;
    - guest backing: about 8 MB.
    So with the LZX fix about 58 MB per entry remain, mostly NVK.
  - First race, +308 MB:
    - NvMap: 103 MB (device usage +44 MB of it);
    - guest backing: 26 MB;
    - LZX: about 22 MB (c14f shows the same +100 contexts at the first load);
    - shared caches seen on Linux (tapes 12.6, XMA 9.1, record vectors 7.5, SPIR-V 2.3): about
      31 MB;
    - about 125 MB unattributed. Only the census on the console can name it.
  - Texture cache: 63-127 MB, inside its limits (soft 64, hard 128). Pipelines created during
    play: 0 (precreated at start), so texture-sign specialization adds no growth after boot. Its
    cost is in the boot phase.
  - Already in the career menu the headroom is only 395 MB (1200 - 805), so the 400 MB target
    needs cuts in the boot set as well, not only in the per-race growth.
- Cuts proposed to keep the headroom above 400 MB after 30 min of menu/race cycles:
  1. LZX fix (done): -22 MB per race entry after the first, and the first race's finished
     contexts are freed after its load.
  2. NVK BO growth, about 50 MB per entry: identify it with the console census (see
     console-check-nvmap-heap.md). Likely candidates: the NVK BO cache or upload/descriptor heaps
     that grow and never shrink, and newlib fragmentation ("free in arena" ends at 98-115 MB,
     which newlib cannot return).
     Two options:
     - cap or trim the NVK caches;
     - give NVK buffer-object backing its own allocator (virtmem plus mapping, outside the newlib
       heap). Then freed BOs return to the system instead of fragmenting the heap the guest and the
       game share.
  3. Shared bounded caches, about 30 MB:
     - cap `submission_free_tapes_` and shrink oversized tapes (up to 12 MB);
     - free the ffmpeg decoder when an XMA context is released (up to 9 MB);
     - shrink the draw record vectors after a load (up to 7 MB).
  4. Boot set (805 MB of device memory in the menu plus about 1.2 GB of host heap): lowering
     `texture_cache_memory_limit_hard` 128 -> 96 caps texture peaks (-32 MB). Precreating fewer
     stored pipelines (`vulkan_precreate_stored_pipelines_max` 800) trades boot memory for
     in-game compiles. Both are console experiments for later.
- Track-load memory (the Linux runs, `out/track-load-A-20261205/data/memory3.md`, logs only):
  - These runs already have the LZX fix: the log line has "evicted".
  - GPU memory plateaus:
    - "heap 0 device" is 504-548 MB on the Nordschleife and 508-602 MB on the other tracks, set by
      the current track's working set, not by how many tracks were loaded;
    - heap 1 stays at 104-112 MB;
    - textures move between 59 and 124 MB inside their limits (soft 64, hard 128);
    - inside the 28 s race windows none of them grows.
  - Process RSS only rises, in steps at track loads, and nothing is given back:

    | Event | RSS (MB) |
    |---|---|
    | launch 1, menus | 1213 |
    | first track load | 1588 (+375) |
    | each of four more tracks | +20-60, flattening (1748, 1822, 1883, 1940, 1987) |
    | launch 2, menus | 1387 |
    | Nordschleife load | 1711 (+324) |
    | second entry | 1897 |
    | Stage A, B, C | 1938, 1969, 2005 |

  - Linux RSS also counts first touches of guest memory, which the Switch commits up front: guest
    backing stays at 526-560 MB in launch A. The comparable Switch cost is host heap plus NVK.
- Comparison with console launch A:
  - The console's first race load cost +308 MB of newlib heap and the second entry +84 MB.
  - On Linux a first track load costs +324-375 MB RSS and later loads +20-80 MB.
  - Same shape: a big first load, then smaller steps per load. The Nordschleife load is not
    bigger than another first load (+324 against +375).
- Projected headroom for a 2-lap Nordschleife race on the console. This is an estimate: the lap
  body was never sampled, because the car stopped at a fence.
  - Career menu headroom: about 395 MB (launch A: 1200 - 805).
  - The Nordschleife load at about the console's first-load cost (-300 MB) leaves about 95 MB at
    the green light. That is already below launch A's end state of 108 MB.
  - In-race growth on the console was 7 MB/min (launch A, 2-minute races) to 15 MB/min (c14f, while
    racing), plus NvMap bursts of about 35 MB.
  - Two Nordschleife laps are about 15-18 minutes of streaming, so another 100-270 MB.
  - Projection: the headroom runs out in lap 1, roughly 6-12 minutes in, unless in-race growth
    plateaus.
- Biggest growing category: the NVK buffer-object host memory behind NvMap.
  - About 50 MB per race entry and the 35 MB in-race bursts.
  - It is the only category that grows per load and per burst on the console, while the GPU heap
    and textures plateau (Linux) and the LZX table is fixed.
  - Pipelines: 0 created in play (precreated at boot), so the pipeline cache is a boot-time cost,
    not growth.
- Cuts, in order:
  1. NVK BO backing: give it its own allocator (virtmem reservation plus svcMapMemory or a
     dedicated pool) instead of newlib memalign, and free it when NVK frees the BO. Then the
     newlib heap stops losing never-taken memory to BOs, and the free-in-arena fragmentation
     (98-115 MB at the end of launch A) disappears. If NVK keeps a BO cache, cap it. The console
     census (console-check-nvmap-heap.md) is needed to name the exact Mesa call site first.
  2. `texture_cache_memory_limit_hard` 128 -> 96: -32 MB at the texture peaks seen on the
     Nordschleife (98-120 MB).
  3. Boot set: lowering `vulkan_precreate_stored_pipelines_max` (800) buys headroom before the
     first race, at the price of some in-game compiles. Measure on the console.
  4. Shared bounded caches (tapes, XMA decoders, record vectors): about 30 MB.
  Items 1-2 are needed for a 2-lap Nordschleife. Item 1 alone has to remove about 150-250 MB of
  growth.
- NVK buffer cache, the main headroom cut (2026-12-05):
  - Finding: NVK's Horizon backend (`mesa-switch-src/src/nouveau/horizon/nouveau_horizon_memory.c`)
    keeps freed GPU buffers, newlib memalign memory plus an NvMap, in a reuse cache:
    `NOUVEAU_HORIZON_BO_CACHE_MB`, default 128 MB, at most 256 entries of up to 32 MB each.
  - Cached buffers count neither as Vulkan device usage nor as free heap. NVK's available memory on
    the Switch is the never-taken heap plus newlib's free blocks (`os_get_available_system_memory`),
    so up to 128 MB leaves the headroom unseen. That matches the console: NvMap creations grow while
    "used" stays flat.
  - A separate BO allocator is not needed: buffers freed back to newlib already count as available,
    so fragmentation does not cost budget. What costs budget is the cache holding them.
  - Change (reviewed): Switch-only init cvar `nvk_bo_cache_mb` in
    `shiftglue-sdk/src/ui/rex_app.cpp`, default 16. It is passed with setenv like `nvk_zcull_load`;
    -1 leaves NVK's 128, 0 disables the cache. No Mesa rebuild: the linked libvulkan.a reads the
    option.
  - Diagnostic: `switch_perf.cpp` wraps `nvMapClose` too (cmake wrap list), and the 10 s
    "libnx per second" line prints `NvMap live N (M MB)`. Live NvMap minus device used is about the
    cache.
  - NRO `out/fm4-nx-lzxfix-srv/fm4_static_recomp-7d8491d6.nro` (sha256 7d8491d6ed24...). It also
    has the LZX fix, the fiber fix and the census. Not uploaded: the console is closed.
- Updated headroom model for a 2-lap Nordschleife on the console with NRO 7d8491d6:
  - Career menu headroom 395 MB (launch A).
  - BO cache 128 -> 16: about +100 MB, assuming the cache is near its cap after boot, which created
    388 MB of NvMaps.
  - Nordschleife load at the console's first-load cost: about -300 MB.
  - LZX: the finished first-load contexts are freed, about +20 MB.
  - Green light: about 215 MB.
  - In the race: shared heap about +3 MB per lap (Linux), device and textures flat. The NvMap
    bursts now recycle inside a 16 MB cache. So 2 laps cost about 10-30 MB, ending near 190-205 MB.
  - Verdict: above the 108 MB launch A ended with, and about 100 MB above the projected exhaustion
    without the cut. It does not reach 300 MB on the model alone. The missing ~100 MB is the
    unattributed Switch-only part of the first race load (about 125 MB).
  - The census in the same NRO names that part on the first console run (malloc_census_kb = 64). The
    next cuts are `texture_cache_memory_limit_hard` 96 (-32 MB at peaks), the shared caches (about
    30 MB) and `nvk_bo_cache_mb` 0 (-16 MB).
  - Console check: the private console check notes. Two launches, B0 with
    nvk_bo_cache_mb = 128 and B1 with 16, Nordschleife lap plus a second entry, read Memory and
    NvMap live.
- Second headroom cut: lazy XMA decoder state and packet buffers (2026-12-05).
  - Ranking of the remaining candidates by MB freed per risk:

    | Candidate | Verdict |
    |---|---|
    | RSS steps along the lap (+17 at dist 0.70, +19 at 0.83) | not heap: the Linux heap was flat over the lap, so guest first touches and the NVIDIA driver, about 0 MB on the console heap |
    | 7 MB/min drift | not in shared code (Linux heap +3 MB per lap). On the console it is the NvMap/BO cache, already capped |
    | pipelines from texture-sign specialization | 0 pipelines created in play, a boot-time cost of unknown size, perf risk |
    | texture cache hard 128 -> 96 | about 30 MB at peaks, risk of texture reloads. Kept in reserve |
    | The +9 MB per race entry (505/525/527) | bounded: run V5 minus V1 is +6.1 MB over 4 extra entries, 5.2 MB of it the `DeferredCommandBuffer` submission tapes. A cap on that pool is the small shared-cache cut |
    | XMA buffers | the winner, details below |

  - The XMA buffers: `XmaContext::Setup` allocated an FFmpeg decoder context for all 320 contexts
    (about 380 KB each, 121 MB) and a 128 KB packet buffer each (42 MB). FM4 forced
    `xma_lazy_decoder_state` off ("held off until measured"). The SDK default is on.
  - Change (reviewed):
    - built_in_defaults sets `xma_lazy_decoder_state = true`;
    - xma_context.cpp creates the packet buffer at the first decode when lazy, and frees the
      packet in the destructor.
  - Decoded audio is identical by construction. Without lazy state, Setup's context has 0 channels
    and 0 Hz, so the first `PrepareDecoder` frees it and opens a new one anyway. Both modes decode
    with a context created there by the same calls, and the packet buffer carries no data (packet
    data points at `xma_frame_`).
  - Linux check: the same XMA message kinds as before (51 against 47 "cannot resolve logical
    packet", different route), no allocation, open or decode errors. The server has no audio
    device, so dropouts cannot be heard there.
  - Measured with heaptrack (Linux):
    - live heap in the menus: 583-588 -> 394-400 MB (about -185 MB);
    - after one race on the same route (V1, Free Play, autopilot, back at track select):
      621.5 -> 470.4 MB, so -151 MB with the used contexts' states created.
  - NRO `out/fm4-nx-lzxfix-srv/fm4_static_recomp-439a3131.nro` (sha256 439a3131d76c...). It
    carries both cuts (`nvk_bo_cache_mb` 16 and lazy XMA) plus the LZX fix, the fiber fix, the
    census and the `NvMap live` line. Not uploaded: the console is closed.
- Projected 2-lap Nordschleife headroom on the console with NRO 439a3131 (all tracks, the
  Nordschleife included, are Disc 1. Disc 2 holds only cars):
  - green light about 215 + 150 = 365 MB;
  - after two laps about 190-205 + 150 = 340-355 MB;
  - the goal of 300 MB or more is met on the model.
  - The XMA saving assumes FFmpeg's context sizes on aarch64 are about those on x86-64. It is the
    same code. The console check (console-check-nvmap-heap.md) measures it directly: the career-menu
    headroom should rise by about 150-185 MB over launch A's 395 MB.
- Cross-check with the full Nordschleife lap (out/track-map-nordschleife-20261205, Linux,
  autopilot, shared binary 02d1aa20):
  - RSS +26 MB per lap without a drop, and +130 MB for a RESTART entry. Device memory 512-550 MB,
    heap 1 100 MB, textures 63 MB with one 94 MB spike at 75-80 % (inside the 128 MB cap).
  - Both RSS rises are not heap: the heaptrack runs show +3 MB of live heap over a whole lap and
    +6.1 MB over 4 extra race entries (V5 minus V1, LZX fixed). They are guest first touches and
    the NVIDIA driver, which the console does not pay the same way: guest backing is committed up
    front, and NVK's share is the capped BO cache.
  - The console model above is unchanged. The console check's per-lap Memory lines will show
    whether NVK adds its own per-entry cost.
- Next category after 439a3131 (projection 340-355 MB, goal about 400): the GPU shared-memory
  buffer, Switch only.
  - Launch A's log: "Vulkan sparse binding is not used for shared memory emulation ... a full
    512 MB buffer". NVK on Horizon reports no sparse support (`nvk_sparse_binding_supported` returns
    false under `__SWITCH__`: "no ctx_bind implementation ... until vkQueueBindSparse can be
    supported").
  - So `VulkanSharedMemory` allocates the whole 512 MB guest-physical mirror as one BO from the
    newlib heap. Device usage is already 556 MB at the first Memory line, on top of the 526-560 MB
    guest backing that holds the same data on the CPU side.
  - Estimated reclaim with sparse residency: device usage in a race is 520 MB on Linux (sparse) and
    805 MB on the console (full). With the rest about equal, Linux keeps about 227 MB of the mirror
    resident, so sparse would return about 285 MB. The 2-lap Nordschleife projection would be about
    600 MB.
  - Way: implement sparse buffer binding in Mesa's Horizon backend:
    - VkQueueBindSparse for buffers, mapping and unmapping 64 KB pages through nvAddressSpace;
      `nouveau_horizon_vm.c` already manages the VA;
    - then return true for `sparseBinding` and `sparseResidencyBuffer` on Switch.
    This is a Mesa change (shared libvulkan.a, rebuilt with tools/mesa-incremental.sh and installed
    in the server's mesa-sdk), so it needs its own owner and a console test. Not started here.
  - A cheaper alternative with a bigger blast radius: back the guest-physical chunks with slices
    of the shared-memory BO's CPU mapping (zero copy on unified memory). That saves up to the full
    512 MB, but changes the upload and readback coherency model. Not recommended before sparse.
  - Smaller shared-code cuts (Linux heaptrack after a race with lazy XMA: 166 MB of shared host
    heap):
    - the `glslang::TPoolAllocator` pool kept after GLSL compiles: 20 MB;
    - SPIR-V translations kept for all shaders: 24 MB;
    - submission tapes: 12.6 MB;
    - two maps of 8-10 MB.
    About 30-40 MB together, each a small change.
  - The about 1150 MB of console host heap beyond guest and device in the career menu (launch A,
    before the cuts) is still not itemised. The census in 439a3131 does that on the first console
    run.

## Sparse binding for the GPU shared-memory mirror on Switch (feasibility study, 2026-12-05)

- Question: can NVK on Horizon allocate the runtime's 512 MB guest-physical GPU mirror
  (`VulkanSharedMemory`) sparsely? Without sparse it is one full 512 MB BO from the newlib heap, on top
  of the guest backing that holds the same data on the CPU side. The console log says "Vulkan sparse
  binding is not used for shared memory emulation ... a full 512 MB buffer".
- Answer: yes, and the change is small. Everything sparse buffers need already exists in Mesa's Switch
  backend (`mesa-switch-src`). Only the feature flag was off.
  - What NVK needs from nvkmd:
    - a VA allocated with `NVKMD_VA_SPARSE`;
    - `va->bind_mem` / `va->unbind`;
    - `ctx->bind` on an `NVKMD_ENGINE_BIND` context, the path of `vkQueueBindSparse`
      (`nvk_queue_submit_bind`: wait, buffer binds, signal).
  - What the Switch backend has (`nvkmd/switch/nvkmd_switch_dev.c`, `horizon/nouveau_horizon_vm.c`):
    - `nvkmd_switch_ctx_bind`, synchronous binds and unbinds;
    - a bind-only context without a channel: its wait is a blocking `vk_sync_wait_many`, its signal
      `vk_sync_signal_many`;
    - `nouveau_horizon_va_bind`: libnx `nvioctlNvhostAsGpu_MapBufferEx` with
      `NvMapBufferFlags_FixedOffset`, a buffer offset and a size, i.e. partial binds;
    - `nouveau_horizon_va_unbind` (`nvAddressSpaceUnmap`; exact bound ranges only);
    - `NOUVEAU_HORIZON_VA_SPARSE`, mapped to `nvAddressSpaceAllocFixed(..., sparse=true)`.
  - libnx exposes all of it: nvAddressSpaceAllocFixed with the sparse flag, MapBufferEx with a fixed
    offset, and Unmap.
  - Only `nvk_sparse_binding_supported()` in `nvk_physical_device.c` returned false under
    `__SWITCH__`, with a stale comment ("no ctx_bind implementation").
  - The SDK needs no change. `VulkanSharedMemory` goes sparse by itself when the device reports
    `sparseResidencyBuffer` (cvar `vulkan_sparse_shared_memory`, default true), and commits the
    mirror in 4 MB pieces (`kHostGpuMemoryOptimalSparseAllocationLog2` = 22) with
    `vkQueueBindSparse`. The binds wait on nothing and signal a semaphore the next submission waits
    on, so the blocking wait of the bind context costs nothing. Pieces are never unbound, so the
    exact-range unbind limit does not matter.
  - Sparse buffer alignment matches: NVK uses `nvkmd->bind_align_B`, the same value the Horizon bind
    checks.
- Change, in a private Mesa copy only (`<build-server>:upstream/mesa-switch-src-heap`, built into
  `upstream/mesa-sdk-heap` by `out/heap-mesa-build.sh`; NRO by `out/heap-nx-build.sh` into
  `out/fm4-nx-sparse`. Diff `out/heap-sparse-mesa.diff`, 59 lines):
  - a new `nvk_sparse_buffer_supported()`, true on Switch, and the old rule elsewhere;
  - `sparseBinding`, `sparseResidencyBuffer` and `VK_QUEUE_SPARSE_BINDING_BIT` use it;
  - all image and aliased sparse features stay off (tiling and PTE kinds unchecked there).
  Reviewed here. No other NVK code reads those features.
- NRO `out/fm4-nx-sparse-srv/fm4_static_recomp-ddc956ca.nro` (sha256 ddc956ca1271...). It is the
  tree as of 439a3131 (NVK cache cap, lazy XMA, LZX fix, fiber fix, census) plus the private
  libvulkan.a.
  - It cannot be tested on the Linux reference (NVIDIA driver), so the console is the first test.
  - Fallback without a rebuild: `vulkan_sparse_shared_memory = false` brings back the full 512 MB
    buffer.
- Expected saving: device usage in a race is 520 MB on Linux (sparse) against 805 MB on the console
  (full). With the rest about equal, the resident mirror is about 227 MB, so about 285 MB returns to
  the headroom. The 2-lap Nordschleife projection goes from 340-355 MB to about 600 MB. The real
  figure depends on how much guest-physical memory FM4 touches on the console.
- Console check for ddc956ca (two launches, same route as the 439a3131 check: career menu,
  Nordschleife lap on the autopilot, second entry):
  - S0: `vulkan_sparse_shared_memory = false` (the 439a3131 behaviour).
  - S1: the default (sparse).
  - Log lines:
    - S1 must not print "Vulkan sparse binding is not used for shared memory emulation";
    - `Memory: heap 0 device` used at the first line should fall from about 556 MB to about
      50 MB plus the bound pieces;
    - the headroom (budget - used) is S1 minus S0 at the same points.
  - Fail signs: Vulkan errors or device loss after a bind, GPU faults ("VA bind ... failed" in the
    NVK log), corrupt textures or geometry from unbound pages. Fall back with the cvar above.
- The review of ddc956ca: GO for a console trial, not yet for a default in a commit.
  - No bind/GPU races in our use:
    - the SDK flushes deferred binds in EndSubmission before the guest submit that uses them, and
      the FH1 executor goes through the same path;
    - the presenter and timeline submits do not read shared memory;
    - pieces are never unbound;
    - the bind context's signal is a CPU signal (the sync type has CPU_SIGNAL).
  - Normal flow never touches unbound pages: RequestRange makes uploads and resolve destinations
    resident first.
  - Main risk, as with the old Turnip case (shared_memory.cpp:81): a stray read of an unbound page.
    nvgpu's sparse spaces read as zeros, but Horizon's `nvAddressSpaceAllocFixed(sparse=true)` is
    unexercised. If the sparse buffer cannot be created, the SDK falls back to the dense buffer
    (shared_memory.cpp:140).
  - Acceptance for the first console run (dense against sparse on the same screens):
    1. no "Failed to allocate sparse", "not using sparse", quarantine or DEVICE_LOST lines;
    2. "Guest output ... average RGB / % above 16" and screenshots match dense in the menu, garage and
       race;
    3. heap 0 headroom gains about 512 MB minus the touched pieces;
    4. no hitches from the synchronous 4 MB binds during loads (fps and the libnx "mappings"
       counter).

## Per-race-entry RSS steps on the Linux reference: what they are (2026-12-05)

- Question: the track maps show resident memory rising at every race entry: 1866 -> 1996
  (restart, +130), +42, +72-81 for a new track, +21. Is it a leak like the LZX table, or a cache that
  plateaus?
- Run: <build-server> :8, `out/run-heap`, binary bin-xma (lazy XMA, LZX fix), heaptrack. Free Play,
  Bernese Alps, Cadillac CTS-V on the autopilot, 3 race entries through Quit / Continue / Go Race,
  ending at track select (shots-R3). RSS is split by mapping every 10 s from /proc/PID/smaps (`smaps.sh`):
  guest = the `memfd:xenia_memory` guest window, nvidia = `/dev/nvidia*`, anon, heap, files.

  | Point | guest | anon | nvidia | total RSS | live heap (heaptrack) |
  |---|---|---|---|---|---|
  | menus before the first entry | 429 | 431 | 130 | 1291 | 402-423 |
  | entry 1 and its race | 788 (+359) | 484 (+53) | 156 (+26) | 1735 (+444) | 456-459 |
  | entry 2 | +21 | +5 | +4 | +30 | 460-461 |
  | entry 3 | +14 | +3 | 0 | +17 | 464-467 |

  Units are MB. Load peaks of +17-25 MB of heap come back after each load.
- Verdict: not a leak.
  - The Linux RSS steps are almost entirely first touches of the guest window: the game uses memory
    it already allocated for each new race or track. That decays (+359, +21, +14) and is bounded by
    the guest's own allocations.
  - The rest is the NVIDIA driver's anon and device mappings, Linux only, also decaying.
  - The malloc heap grows 1-4 MB per entry after the first (bounded caches; the LZX table is
    fixed).
- On the console these steps mostly do not cost headroom. The guest backing is committed and zeroed
  up front, per 2 MB chunk, when the guest commits. Launch A's backing grew only 526 -> 560 MB over two
  entries. The console's per-entry cost is the NVK BO cache (capped at 16 MB in 439a3131) plus guest
  commits (about 8 MB per entry in launch A).
- The +72-81 MB per new track has the same nature: guest memory touched by the new track's
  content. On the console only the part the guest newly commits counts. Launch A shows about 8-26 MB
  per entry.
- Lazy XMA and the Catalunya traffic fps dip (24.5-27 fps at 25-40 % of the bumper lap,
  17:20:49-17:21:08. `out/track-map-catalunya-traffic-20261205/game.log`): lazy XMA is not the cause.
  - Two graphics pipelines were created mid-race inside the dip (17:20:47.761 VS CAAD37FF.../PS
    55783425..., 17:21:00.793 VS C5F46E3F.../PS 06C3B4E7...), new material variants from the traffic.
  - The three `XmaContext no-progress stall` warnings (17:20:59-17:21:00) report "output 0/4": the
    output ring is full and the consumer did not drain it. That is a symptom of the stalled frames, not
    a decoder stall.
  - Contexts 14, 22 and 15 first decode in that minute (traffic engine sounds). A first decode reopens
    the FFmpeg context in PrepareDecoder in both modes: non-lazy Setup only made a 0 Hz placeholder.
    Lazy mode adds just one 128 KB av_buffer_alloc (not zeroed) per context, microseconds.

## Disc 2 content: memory cost (2026-12-05)

- Question: does the installed Disc 2 content (four car packages, 2.98 GB on disk) fit the console
  headroom of about 172-189 MB?
- Setup: Linux reference with `content_install_dir` pointing at the four Disc 2 packages. A copy of a test
  save. 960x540 console-like options. RSS is split by mapping from /proc/PID/smaps every 10 s.
  The menu runs use heaptrack.
- Menus, the same screens in both runs: main menu, Abarth, Cadillac CTS-V, assists and environment
  select. Each run ends at 240-300 s.

  | | Without Disc 2 | With Disc 2 |
  |---|---|---|
  | type 00000002 items enumerated | 0 | 4 |
  | live heap at the end | 337.7 MB | 328.5 MB |
  | guest window RSS | 430 MB | 427 MB |
  | anon RSS | 352 MB | 305 MB |
  | driver mappings | 130 MB | 138 MB |
  | total RSS | 1214 MB | 1170 MB |

  The differences are inside the run-to-run noise. Installed packages cost no memory while the menus only
  list them. The install itself writes files only (each package installs in under 1 s on the first
  start).
- One race each, both with the packages installed: Bernese Alps Festival Circuit, 2 laps on the
  autopilot, 11 AI cars, no heaptrack. RSS at the end of the race:

  | | Cadillac CTS-V (Disc 1) | 1980 Abarth 131 (Disc 2) |
  |---|---|---|
  | guest window | 812 MB | 815 MB |
  | anon | 324 MB | 348 MB |
  | driver mappings | 172 MB | 140 MB |
  | total RSS | 1579 MB | 1589 MB |
  | textures (texture cache) | 107 MB | 118 MB |

  Both races mount `DLCRoot0` (package `4d53091000000003`), the CTS-V race too. The Disc 2 car costs
  about 10 MB of RSS. Its textures stay inside the texture cache caps.
- Verdict: Disc 2 fits the console headroom.
  - The 2.98 GB of packages are on the SD card, not in memory.
  - A mounted package costs under 5 MB in these runs: the menus show no growth with four packages
    enumerated.
  - A race with a Disc 2 car costs about 10 MB more than with a Disc 1 car.
  - The console's own figures (heap, NvMap) still need a console run. The texture cache and the guest
    pools are capped the same way there.

## Worst-case race grid with Disc 2 cars (2026-12-05)

- Question: with Disc 2 installed, a grid can mix Disc 2 cars. Does a race with the most distinct
  opponent models still fit the console headroom of 172-189 MB measured on the hardware?
- Setup: Linux reference with the four Disc 2 packages installed, a copy of a test save, 960x540
  console-like options. Free Play Bernese Alps Festival Circuit, 12 cars, 2 laps on the autopilot,
  `fm4_autopilot_start_delay=8`. RSS is split by mapping every 10 s. `vfs_log_paths=dlczips` logs
  the Disc 2 files the game looks up.
- The grid: Free Play fills 11 opponents from the player's class.
  - With the 1980 Fiat 131 Abarth (a Disc 2 car), the pause menu lists 12 different models. Eight of
    them come from Disc 2: Nissan Versa, Suzuki SX4, Alfa Romeo GTA, Saab 99 Turbo, Toyota Prius,
    Chevrolet Volt, Toyota 2000GT and VW Rabbit GTI.
  - With the Cadillac CTS-V (Disc 1), the game looks up 9 Disc 2 models: Subaru WRX STi, Aston Martin
    DB9, BMW M5, M6 and X6M, Ferrari 355 and California, Shelby Cobra 427, Ford Shelby GT500.
  - This grid has more distinct opponent models (11) than an 8-car career pack.
- Peak memory over the whole race, RSS by mapping:

  | Player car | Disc 2 opponents | guest window | anon | driver | total RSS | textures |
  |---|---|---|---|---|---|---|
  | Fiat 131 Abarth (Disc 2) | 8 of 11 | 819 MB | 340 MB | 150 MB | 1595 MB | up to 118 MB |
  | Cadillac CTS-V (Disc 1) | 9 of 11 | 828 MB | 328 MB | 178 MB | 1609 MB | up to 107 MB |

  The two races differ by 14 MB of RSS, in the other direction. Car models replace each other inside
  the same pools, and the grid size decides the cost, not the disc. The texture cache peak stays under
  its 128 MB hard cap.
- Projection for the console: the hardware headroom of 172-189 MB came from 12-car races. A Disc 2 grid
  changes the per-race memory by about plus or minus 15 MB.
  - A Disc 2 player car adds about 10 MB (the previous section).
  - The opponents differ by 14 MB either way in these two runs.
  - The projected headroom is about 157-189 MB.
- Verdict: the worst-case Disc 2 race fits. No cap needs to change. The texture cache cap of 128 MB
  bounds the textures, and the game fixes the size of its guest pools.
- Not measured: a lone-car race with no opponents (this route has none), and the console's own heap
  and NvMap figures for a Disc 2 grid.
