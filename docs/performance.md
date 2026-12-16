# Performance: GPU, CPU, audio, shaders, ZCULL, transfers, calibration

Performance levers as planned, then the measured work on GPU, CPU, native audio and math, shader specialization on NAK, EDRAM transfers and frame pacing.

This text was moved verbatim out of the former `docs/PLAN.md`. Section numbers and mentions of "section 7" or "PLAN.md" in old entries refer to that file's old layout. The map is in [README.md](README.md). Entries keep their original order.
New notes on this topic go at the end of this file.

## 4. Performance levers (in order of expected payoff)

1. Internal resolution: 960x544 or 720p native, upscaler off (masseffect-nx runs 960x544).
2. 30 fps cap: `--fm4_frame_rate=30` already exists (`guide/high-frame-rate.md`). It saves much
   less than half the CPU: the game steps each car twice per tick to keep real speed, so only the
   render-side work halves.
3. Resolve readback: ShiftGlue's `readback_resolve` cvar defaults to `"none"`
   (`src/graphics/command_processor.cpp:288`). Check which FM4 effects need readback and keep it
   minimal.
4. Vulkan pipeline cache on SD (as masseffect-nx does) to avoid first-visit stutter.
5. PGO build (prototype-switch reports gains with `-DPROTO_PGO`).
6. Textures: the guest keeps its own 512 MB; host-side texture cache size and eviction matter
   more than recompressing assets. Downscaling textures (mip bias / skipping the top mip in the
   texture cache) is an option if GPU bandwidth turns out to be the limit.
7. Audio: the mixer is guest code with many FMAs; A57 has hardware FMA, so the "older CPU"
   problem from the PC guide does not apply. Audio bitrate does not change mixer cost.
8. Optional sys-clk overclock, user's choice.

- Shader cache: the shipped pipeline list (`config/shaders/`) had never been turned into the
  shareable cache on Switch, so every pipeline compiled during play. Built in tool mode under
  Ryujinx (`fm4_build_shader_cache`, `fm4_shader_list_dir`): 976 of 979 shaders, 6067 pipelines.
  Copied to `/switch/fm4/user/cache/shaders/shareable/` (also kept in `out/shader-cache/`).
  Under Ryujinx the config file must sit at the SD root: it passes no argv[0], so the NRO folder
  is unknown.
  The console then rejected every record ("6250 corrupted"): the shipped list comes from an MSVC
  build, and `PipelineDescription` is a packed struct of bit-fields that MSVC lays out in 32-bit
  units (60 bytes) and GCC across them (58 bytes). `tools/xpso-ms-to-gcc.cpp` converts the list
  (all 6067 MSVC hashes verified; the 26 records the console had written itself came out with
  identical hashes). Result in `out/shader-cache/4D530910.fbo.vk.switch.xpso`, uploaded.
- Black 3D menu (runs 10-14, GDB + logs): the GPU waits in `WAIT_REG_MEM` (inside the game's
  indirect buffer) for physical words 0x1FCA4004 / 0x1FCA4008 (values 4/0 and 1/0). The game's
  graphics interrupt callback (`826EA1C8`, write right after `KfAcquireSpinLock`, lr
  `826EADCC`) writes them, but each wait lasts 100-125 ms (median 120), hence ~8 fps. The game's
  D3D GPU watchdog (`sub_826EDE50`) spins meanwhile. Publishing the ring read pointer during
  execution (ported from masseffect) did not change it. CP interrupts are dispatched from the GPU
  recorder thread (`RecordCall` in `ExecutePacketType3_INTERRUPT`). A timing log of queue delay
  and callback run time is in place (`GPU interrupt (cpu mask ..): queued .. ms, callback .. ms`).
- FM4's `src/built_in_defaults.cpp` holds the SDK's newer FH1 optimisations off ("until each is
  measured here"): `fh1_resolve_to_textures`, `fh1_direct_resolve_outdated`, `fh1_fold_clears`,
  `fh1_skip_draws_without_effect`, `fh1_specialize_edram_passes` (on only for Intel),
  `texture_band_reloads`, `texture_layer_reloads` and others. That is why the scene texture
  reloads every frame and why `fh1_trace_direct_resolves` printed nothing (the lookup never
  ran), and without specialisation every resolve and transfer runs the code of all kinds per
  pixel. Reference runs into a race (`out/ref-ab` on the server: base, direct, all, spec, full)
  show a correct image with them on. The census with direct resolves: 3702 of 5000 resolves
  write a texture, the misses are outdated 1280x720 textures under partial (tiled) resolves.
  Next console run: all five on (`out/fm4_static_recomp.toml`), compare with run 26.
- User report (runs 32-33): the music on the race loading screen crackles now and then, probably
  under heavy loading (the audio thread decodes XMA inline, `xma_decode_kicks_inline`, and the
  process is at its three cores then). Not investigated.
- User observations to act on: (1) in the race the sound drags "like a held record" when the frame
  rate is low, so the game itself runs in slow motion there (its simulation does not keep real
  time at 9 fps). Look for the game's step cap before any frame skipping. (2) With
  `fm4_race_cost_cuts` the player's car still shows reflections updating: `EnvMapFrequencyScale`
  0.0 is not "no updates" (the cube still gets 3-5 faces a frame, against 9.4 without the cuts
  on the reference). The value of the game's 16-car scenario has to be read from its
  `RenderScenarios\*.xml`, not guessed.
- Regenerated code with the register options (NRO `5b9109c1`, ELF `console-sd-5b9109c1.elf`):
  reference reaches the race with the same image statistics and no errors (`out/ref-ab/regs.png`);
  its frame count is not comparable (the Switch build ran at the same time). Goes to run 42.
- GPU Recorder (run 44 samples, 41 % of a core): about 30 % draw preparation (UpdateBindings,
  IssueDrawImpl, UpdateSystemConstantValues, texture requests), about 10 % write-watch arming
  (`RexGmProtect`, `EnableAccessCallbacks`), about 10 % malloc/free/locks on the draw path (newlib's
  static allocator helpers symbolise as `__malloc_update_mallinfo`. The only real `mallinfo` caller
  is the 10 s profiler report). Per-draw allocations are a code lever still to find.
- The stack sampler flag is now `logs/rex/stacks_profile.flag.off` on the console (it paused the
  game's threads 1000 times a second since run 30). Rename it back to sample stacks again.
- Game audio thread (entry `82398F08`, about 66 % of a core at 20 fps; run 44 samples): XMA
  decoding inline (`ff_wma_run_level_decode`, `decode_frame`, `XmaContext::Decode`) plus a large
  share in `XThread::CheckTitleTermination`, `__aarch64_read_tp` and `GetCurrentThread`: the cheap
  check every guest wait and delay runs, so the thread polls with zero timeouts in a tight loop.
  A zero-timeout wait or delay that finds nothing only does `MaybeYield` (`sched_yield`, which hands
  the core only to a same-priority thread on the same core), so a polling thread burns its core.
  Every `WaitMultiple` also allocates a `std::vector`. This is the masseffect-nx "WaitAny spinning
  on 0 ms sleeps" change the merge dropped. New option `guest_poll_sleep_us` (`xthread.cpp`,
  default 0 = unchanged): after 4 idle zero-timeout polls in a row the thread sleeps that long. A
  successful wait resets the count. To test at 50 us (run 46).
- The "slowdown" the user feels is real. Run 37's physics log, one-second windows: the game loses
  time once (36.9 s: a 1.74 s stall the game's clock counted as 0.145 s) and otherwise freezes for
  0.3-0.8 s and then jumps (one long tick). Cause of the freezes: runtime pipeline creation. Every
  race creates 366-404 graphics pipelines (runs 42-46), each about 20 ms (12-35, a tenth over
  69 ms), in bursts: 223 in 5.5 s about 26 s into the race, then 19 in 0.4 s, 10 in 0.7 s and
  smaller ones. The 96 MB `vkpipelinecache` on the SD does not prevent it. With `store_shaders =
  false` the translated shaders are not kept either. New option `vulkan_precreate_stored_pipelines`
  (`pipeline_cache.cpp`, default true): false keeps loading and translating stored shaders but
  creates no stored pipeline ahead (that cost about 400 MB and broke the 3D scene in run 24-25).
  Test: run 47 with `store_shaders = true` + the option false fills the storage, run 48 on the same
  track measures the bursts.
- New option `fm4_audio_off` (`built_in_defaults.cpp`, `fm4_app.h`): the title's `OnPreSetup`
  swaps the Switch audio system for the SDK's `NopAudioSystem` (its driver registration fails),
  to measure what the game's own mixing thread (65-75 % of a core) costs. Run 55 tests it.
- New SDK option `audio_guest_callback_interval` (`audio_system.cpp`, default 1): the audio worker
  runs the title's audio callback (its mixer) only on every Nth block the driver asks for and sends
  the driver silence for the others through `SubmitHostFrame`; 0 never runs it (no sound). Unlike
  `fm4_audio_off` the driver registers normally, so the game does not wait for it at the logo.
  Run 57 tests 0 (NRO built after this change).
- Cuts for run 61: `fm4_level_of_detail = "low"` (other cars: LOD thresholds 1,2,4 against the
  console's 2,4,6, distances 10/18/35 m against 15/25/50, never LOD0), `fm4_draw_driver = false`
  (render control 5 CarDrawDriver 0), and `fm4_race_cost_cuts` now also sets control 16
  CarDigitalGaugeFrequency 6 (the game's splitscreen value; the scenario files give no value
  elsewhere). Control types follow the known ones: booleans as a byte, integers as a word.
- `RexSwitchPerfHitch` had no caller since the native executor: the profile's "during the
  hitches" section was never written. `Fh1NativeExecutor::OnSwap` now calls
  `RexSwitchPerfFrameEnd` (switch_perf.cpp), which records every presented frame over 45 ms, for
  the freeze analysis (NRO `29e39cf7`).
- New SDK option `vfs_hide_paths` (comma-separated parts of guest paths, case-insensitive, `/` or
  `\`): `VirtualFileSystem::ResolvePath` answers not found for them and logs each once. With
  `vfs_hide_paths = "audio/Music/"` FM4 finds none of its music playlists
  (`Media\Audio\Music\InRaceLayer1Playlist.xml`, `InDefaultUIPlaylist.xml`,
  `EnvironmentLayerMapping.xml` and 4 more on the reference), so it streams and decodes no
  music. The reference race loads and drives. The menu's FMOD bank (`audio/disc2music`) is not
  touched. NRO `5d30e320` with it is on the console for run 69.
- Correction: that hiding leaked. `VirtualFileSystem::OpenFile` finds the parent folder and
  takes the file with `GetChild`. The later whole-path `ResolvePath` was refused (logged
  "hidden") but did not replace the entry, so the music still played (runs 69-70). With the
  check first in `OpenFile` (NRO `4fba9673`, reference) FM4 segfaults at once on a missing
  `EnvironmentLayerMapping.xml`, and also when only `UI_EV.xma` is missing
  (`vfs_hide_paths = "audio/Music/*.xma"`, `*` joins ordered pieces): the game does not survive
  any missing music file. `vfs_hide_paths` is off on the console. `vfs_log_paths` (log lookups)
  stays as a diagnostic.
- Music removed with empty playlists instead: `Media/audio/Music/InRaceLayer1Playlist.xml`,
  `InRaceLayer2Playlist.xml`, `InDefaultUIPlaylist.xml` and `InUIPlaylist2.xml` replaced by
  `<Playlist></Playlist>`. The reference (a symlinked copy of the game data in
  `out/game-nomusic`, `FM4_GAME_ROOT` in `tools/fm4-linux-run.sh`) loads and drives the race.
  The same four files are now empty on the console SD. Originals in
  `out/sd-backup-music-playlists/`. `tools/fm4-linux-ab.sh` now keeps a screenshot every 10 s.
- The user's goal now: frame rate at the stock handheld GPU clock, 460.8 MHz (battery).
  sys-clk `handheld_gpu=460` (copy `out/sys-clk-config.ini.before-460`). Same loop, bumper view:
  run 76 960x540: 21.0-21.4 fps, GPU frame 29-31 ms (resolves 9.3, transfers 3.4). Run 75
  640x360: 31-35 fps, GPU 19-21 ms (scene 5.9, the two frame resolves 1.6 + 1.5, transfers 3.3).
  At 640x360 about 7 ms are fixed-size passes: a 1280-wide c3 surface (`0/16/1x/c3`, 8 renderings
  0.7 ms plus its transfer 0.8 ms; post-processing still sized for 1280x720), the 320->560
  transfer 1.1 ms, the mirror 1.06 ms, resolves of 320x192, 512x256, 256x256. Screenshots of the
  five camera views at 640x360: `out/cams-640x360/`.
- GPU recorder thread (run 77, 3076 samples): flat over the per-draw path: `IssueDrawImpl` 12 %,
  `UpdateBindings` 6.9 %, memcpy 5.6 %, `RexGmProtect` 4.7 %, `WriteRegistersHost` 2.8 %, system
  constants 2.7 %, texture lookups 5 %, malloc/free 4.5 %. The commonest malloc is
  `RexGmProtect`'s own: guest_memory_switch.cpp keeps protection in a `std::map` with one node per
  page, so every watch set or removed allocates and frees per page (flat array would fix it; core
  memory code, about 1-2 % of the thread: left for later).
- New `ppc_db16cyc_sleep_us` (hint mode 3's sleep, default 20). Run 78 at 100 us (NRO
  `844327df`): no change, the D3D wait thread 82464108 stays at 30-34 % and the race at 31-32 fps,
  so its time is not the db16cyc sleeps. Back to 20.
- Frame pacing at 640x360 / 460.8 (hitch report: frames over 45 ms per 10 s, race loop):
  run 78 (default) 98 at 31.9 fps, so about a third of the frames run 50 ms while the mean is
  31 ms: with the guest vblank at 40 Hz (`fm4_frame_rate`) a frame takes one tick (25 ms) or two
  (50 ms). Run 79 `host_present_fps_limit = 30`: presents capped at 29.7 fps but the guest frames
  as uneven (121), since it paces only the host presents. Run 80 `fm4_frame_rate = 30`: 58 long
  frames but 25.4 fps (a frame that misses the 33 ms tick waits for the next: 66 ms). Both
  reverted. Even 30 fps needs the frame's CPU work under 33 ms first.
- Correction (D3D-native analysis): 82300000-8231FFFF is not the D3D layer but car physics
  (per-wheel structures of 1056 bytes, virtual calls) plus CRT math. Run 78: 35 % of 82464108's busy
  time (`sub_8230F7A0` is the CRT's double pow, 13.3 %, with frexp/is-integer helpers about 14.6 %)
  and 48 % of the render thread's (flat: sincosf `sub_8230A1F0` 2.8 %, wheel physics 2-4 % each).
  Native pow/sincosf are worth about 3-4 % of a core. The bigger lever is the physics amount
  (substeps, low-detail cars), being looked at.
- Next CPU levers (older wording, read "car physics" for "D3D layer"): the game's D3D layer (82300000-8230FFFF) on the render thread and on 82464108
  (`sub_8230F7A0` 18 % of the latter's busy time, then `sub_82311888`, `sub_823147E8`), native
  replacements as done for the audio mixer. The audio thread (audio work). The GPU recorder's
  per-draw path.
- Native CRT math (`src/math_native.cpp`, option `fm4_native_math`: 0 off, 1 check,
  2 native. `fm4_native_math_functions` a sum of 1 pow, 2 sincosf, default 3. Hooks `Fm4MathPow`
  at 0x8230F7A0 and `Fm4MathSinCos` at 0x8230A1F0 in the Rev 1 analysis file, block
  `# math_native hooks`). Profile of run 78 (race blocks from 110 s, pc samples symbolised against
  `console-sd-844327df.elf`): 82300000-8231FFFF is car physics (per-wheel records of 1056 bytes,
  virtual calls) plus CRT math, not the D3D layer. Thread 82464108: the range is 35 % of its busy
  samples. `sub_8230F7A0` is the CRT's double `pow` (13.3 %; with its frexp `82300758` and
  is-integer `8230F480` about 14.6 %, so about 4.5 % of one core). `sub_82311888` (4.5 %) and
  `sub_823147E8` (2.1 %) are control flow with 10-40 calls each, left as they are. Thread
  823F6D60: the range is 48 % but flat. `sub_8230A1F0` is `sincosf` (2.8 %), the wheel physics
  functions (8230B330 3.7 %, 82308CC0, 8230A408, 8230D360, 8230A9F0, 8230BE18 about 2-3 % each)
  use VMX and virtual calls, left as they are. Inside `pow` the samples sit on the four
  fctid/fcfid round trips of the y * log2(x) split (aarch64 `fcvtas` + `scvtf` chains).
  - The native versions follow the recompiled code step for step (same double ops, the generated
    `std::fma` forms, the same simde conversions for fctid/fctidz/fctiwz, which round differently
    per host, and the exponent-field bit work of frexp/ldexp), with locals instead of guest
    registers and stack. `pow` covers the integer-power path (positive integer y up to 128 with an
    integer base), the table path with its log fallback near 1 (`sub_822F82A0`), negative bases
    with integer y, |y| > 1e20, overflow and underflow. Zero, denormal, infinite and NaN arguments
    run the recompiled code (counted as fallbacks). `sincosf` covers every input. Outputs at or
    above 0xE0000000 or overlapping each other run the recompiled code.
  - Laptop self-test (`out/math-native-test`, x86-64-v2, no game run: the generated bodies of the
    two functions and their helpers built into a test with the Rev 1 constant pages read from
    `game/disc1/default.xex`): 2 million random inputs each, 0 mismatches (pow 1621 inputs outside
    the port). Mutations of the shared tail, the log path, the integer path and the sincos range
    reduction each give hundreds to tens of thousands of mismatches, so the test sees them. It
    proves the transcription on x86 only. The aarch64 conversions are proven by a mode 1 console
    race (pass = 0 mismatches in both summary lines `Native math check ...`).
  - NRO `a4e7de45` (`out/fm4-nx-math`, 18:14). Run 86 (console, `fm4_native_math = 1`, mask 3,
    90 s race): pow 9437184 calls, 0 mismatches, 43669 fallbacks (zero/denormal/inf/NaN
    arguments, run by the recompiled code). Sincosf 7340032 calls, 0 mismatches, 0 fallbacks. No
    warnings (`out/console-run86/fm4_static_recomp_067.log`). The console now runs mode 2. The
    speed-up is to be read from a mode 0 against mode 2 profile.
  - Native ratio on the laptop (x86-64-v2, 200000 covered inputs, same binary): pow 86-98 ns
    native against 148-159 ns recompiled (about 1.6x), sincosf 58-60 against 69-71 ns (about
    1.15x). Straight-line float code is already close to native when recompiled. The gain comes
    from the helper calls and guest-stack traffic around it. The aarch64 build had a thread-local
    read (`__aarch64_read_tp`, `-mtp=soft`) and a 0x270-byte frame on every mode 2 call. The
    in-original flag is now tested only in mode 1 and the check code sits out of line.
  - Next native candidates, sized as share x (1 - 1/ratio) with ratio 1.15-1.6: the substep body
    is flat (render thread: 8230B330 3.7 %, 8230A408 2.3 %, 8230D360 2.3 %, 8230A9F0 2.2 %,
    8230BE18 2.1 %, 823099C8 1.3 %, 82309648 1.2 %, the rest 1 % or less. Most with VMX and
    virtual calls), so each port is worth 0.3-1.4 % of that thread, under 0.6 % of a core, for
    100-500 instructions each. The tiny leaves (823099C8 3x3 matrix times vector, 8230B2C8 vector
    minus its projection, 82309328 11:11:10 normal unpack, 8230A9E0 wheel record address) cost
    about as much in hook glue as in body. 82311888 and 823147E8 on 82464108 are control flow
    (4.5 % and 2.1 % self). Not ported.
  - Where pow comes from: about 105k calls a second. Statically, the only pow callers under
    823147E8/82311888 are the sRGB/BT.709/power gamma conversions 826F12B0 and 826F1360, inside
    826F1410, which fills a 1024-entry gamma table from VdGetCurrentDisplayGamma and skips the
    fill when type and power match the last ones (constants in the SDK, so the cache should hit).
    The rest arrives through virtual calls. Check mode now also logs the top call sites (guest
    return address, calls, and the exponent when a site always passes the same one) with each
    summary, to find the caller worth changing.
- Car physics amount (source and log reading only, nothing changed). Structure: the world step
  `828306E8` runs ceil(|dt| x rate2 / C) world substeps (rate2: int at 82DFD440+356, or a constant
  when its flag r5 is set), each calling `82830320`, which walks the car list (+64). A car with
  +2388 == 0 gets the full update `82829198`. Otherwise, with byte +16868 set, it gets
  `82828930`, which runs only `82306C70` per substep (a frozen/kinematic path, not usable for AI
  driving). `82829198` runs ceil(|step| x Hz / C3892) car substeps, Hz = CarPhysicsUpdateHz
  (int at 82DFD440+352, 359 from PhysicsSettings.ini) or the constant 239 when its r5 is set,
  each calling `82304940`, `82306F08`, `82306C70`, `82304998`. r5 is the world step's flag, the
  same for all cars (0 when world byte +216 is set and there is more than one car): in run 37 all
  8 cars switch to 239 Hz on the same ticks (1486 of 4430 calls, median tick 24 ms against 15),
  a whole-field degrade mode. No per-car distance or LOD choice exists in this path. The existing
  hook `Fm4PhysicsLogCar` (828292F0) sits after the count and before the step is divided, so it
  can change one car's count consistently.
  - Share in run 78 (static call graph of the generated code, direct calls only, so lower
    bounds): the world step subtree is 42 % of the render thread's busy samples (substep body
    36 %), about 19 % of a core. On 82464108 only 17.9 % is under it. That thread's big subtrees
    `823147E8` (called virtually) and `82311888` (43.7 % / 33.8 %, they hold `pow`) are not car
    substeps.
  - Knobs, proportional estimates (8 cars, player 1/8): AI cars at the game's own 239 Hz (r5 = 1
    at `82829198` entry for non-player cars) about 5-6 % of a core (2 ms of render thread per 31 ms
    frame). A further cap on AI substeps in the 828292F0 hook (e.g. half) about 8 %, stability
    below 239 Hz untested. A distance-based rate needs a position field and the player's car.
    Open: which car is the player (one physics-log run with the camera/input car would tell),
    and how much of the render thread lies on the frame's critical path.
  - `fm4_ai_physics` (user's decision, `src/ai_physics.cpp`, hooks `Fm4AiRacer` at 0x82A9E110 and
    `Fm4AiCarUpdate` at 0x82829198 in the Rev 1 analysis file, block `# ai_physics hooks`, plus a
    one-line call in `Fm4PhysicsLogCar` in `game_hooks.cpp`): 0 off; 1 AI cars at the game's own
    239 Hz (r5 = 1 at the car update; the constant at 0x820D1154 is 239.0); 2 as 1 plus the AI
    substeps per world step halved (rounded up, at least 1). Who drives: the RTTI has
    `RacingAI::CHumanDriver` (vtable 82002360) besides `CAIDriver`, `CAIDrivatar`,
    `CMetaAIDriver`, `CPassingDriver`, `CCrashRecoveryDriver`. The driver factory `82A9E110`, called
    once per racer from its init `82A9E618`, builds the human driver when the racer's word +104 is
    0. That init also clears the racer's +2388, the word the world loop tests on each car, so the
    racer is probably the car itself. Not assumed: the hook records every racer, scans each new car
    for its links to the racers (the car is the racer, holds it, or is held by it), and takes one
    rule only when it links every racer to a different car. Until then, and for cars it does not
    link (showroom, menus), nothing changes. The log names the racers (human/AI), the rule, racer
    -> car pairs and the first 4 substep counts per car. Untested: replays and rewind
    (`82829378` and `82829458` also call the car update, so the hook applies there too).
  - Runs 90-92 (NRO `77612823`, 640x360, 460.8, standing on the grid 120 s; `fm4_ai_physics` 0 /
    1 / 2): 26.1 / 18.1 / 18.2 fps. Not caused by the option: in 91 and 92 no rule linked the 8
    racers (1 human) to the cars ("0 candidate rules"), so no car was changed. The hooks cost about
    0.4 % of the render thread's samples, whose profile and CPU (51-52 %) are the same in all three.
    The GPU side differs: fence waits 470-600 ms/s against 260-420, EDRAM transfers about 50 a
    frame against 12, 16-18 surfaces (54 MB) against 14 (36 MB), and 91/92 draw the car shadow
    map pass (target 520/4x/b832 with 59 draws, plus a 560 depth-only target with 76) that run 90
    does not. That pass is what `SkipShadowMapUnlessCockpit` (from `fm4_race_cost_cuts`) skips
    outside the cockpit view, so the runs differed in camera or setting, not in physics. An A/B
    needs the same camera (check that the 520/4x target is absent or present in all runs).
  - The racers are `RacingAI::CAICar` objects (first word 82003010, also for the human), not the
    cars and not pointing at a car's start. NRO after it: links may point into either object
    (rule: word +X of one points to the other + D), the warning names the best partial rule, and
    mode 3 halves the AI substeps without touching the rate flag. NRO `1746e300` (19:00) also caps
    the car table at 64 pointers, each scanned once.
- Render thread during hitch frames, run 93 (symbols `console-sd-7412b37b.elf`, race blocks only:
  11 blocks at 31-34 fps, 864 samples of 823F6D60 in frames over 45 ms, 44 % on CPU). The stack
  tree at image+0x1308e78 named before belongs to thread "Guest 88069290", XMediaFacade code
  (sub_88155FB8 <- sub_88156440 <- sub_88140540 <- sub_880CC8A8 <- sub_880CAFE8 <- sub_88062928 <-
  sub_88064FC0), which runs 70-83 % of a core only in the 18 fps media phase before the race. In
  the race, as % of the render thread's hitch samples (stack lists cover 64 %, so lower bounds):
  48.4 % waiting in NtWaitForSingleObject from `sub_8238C180` (the guest's GPU sync wait, called
  from the main loop `822F74A0`). Car physics at least 10.4 % (world step 828306E8 -> 82830320 ->
  car update 82829198 8.8 %. By self samples the 8230xxxx-8231xxxx range is 31 % of on-CPU time);
  per-wheel substep 82306F08 7.3 % (82306E20 4.4 % -> 8230BA80 3.6 %, 8230A980 1.8 %); 82301990
  1.4 %. Rumble (XamInputSetState -> SetDeviceVibration, sent whenever the value changes) 1.2 %.
  Correction after reading the code: the wait is not a GPU fence. `8238C180` is the CRT
  WaitForSingleObjectEx wrapper (`8238C178` = WaitForSingleObject, r5 = 0). The main loop calls
  it at 822F7680 on the handle at 0x82DE1AA0 with an INFINITE timeout (when its byte +2808 is 0
  and word +1364 is 1) and times it with 822D5478/822D8DF8. That handle is set only by the vblank
  callback `826D1938` (SetEvent wrapper 8275EB10 at 826D19C0) when its vblank counter at
  0x82DE1AAC meets the tick condition (every vblank, or every second one by the flags +1352/+1353
  and 0x82DE1AA9). So the loop finishes a tick's work and waits for the next `fm4_frame_rate`
  vblank: a hitch frame is work that ran past one tick and then waited for the next one, the
  quantization of the run 78 note. The lever is the work per tick.
  - `fm4_frame_wait_log` (`src/frame_wait.cpp`, off by default; hooks Fm4FrameWaitEnter 0x822F7680,
    Fm4FrameWaitExit 0x822F7684, Fm4FrameWaitVblank 0x826D195C, Fm4FrameWaitSignal 0x826D19C4 in
    the block `# frame_wait hooks`): every 10 s the ticks per second, the work and wait per tick
    (mean and max), how many waits found the event already set (the work overran a tick), the
    vblanks and signals per second, and the delay from the signal to the loop waking. NRO
    `408cf035` (`out/fm4-nx-math`, 19:27).
  - Per-tick breakdown (same option, NRO `a4053362`, frozen as
    `out/fm4-nx-math/fm4_static_recomp-a4053362.nro` and `.elf`, 19:33): points wake 822F7684,
    game update call 822F7A54 (sub_824107E8) and its return 822F7A58, 822F7C40, 822F7F2C and wait
    822F7680 (hooks Fm4FrameWaitUpdateStart/UpdateEnd/PointC40/PointF2C in the same block). Every
    10 s, per pair of consecutive reached points: count, wall mean and max, the render thread's
    own CPU time (svcGetInfo ThreadTickCount on the current thread; CLOCK_THREAD_CPUTIME_ID
    elsewhere) and wall per tick. From run 93's stacks (race blocks, render thread, split by the
    main loop's direct child): the vblank wait 50.9 %, the game update 824107E8 15.1 % (physics
    via 826E2B20 -> 828306E8), 822B58E8, 82368390, 822D24C0 and 826D4380 under 2 % each. About
    30 % of samples have the loop beyond the 10-frame stack depth (mostly deep physics stacks), so
    these are lower bounds.
  - Inside the update (run 93 stacks): 824107E8 is 15.6 % of the render thread's visible race
    samples, 15.4 % of it in 826E2B20 (called at 82410A00), and of that 12.8 % is the physics
    world step 828306E8 (reached by a virtual call), the rest 82344178 1.1 %, 822CA430 0.7 % and
    its own code 0.7 %. So the update is about 80 % physics. Prepared, not built: points at the
    world step entry 828306E8 and its single exit 82830848 (the early return lands there too),
    counted only on the main loop's thread. The TOML lines wait in the private notes as
    `frame-wait-physics-hooks.toml` until the per-pair table shows the update dominates the
    overrunning ticks.
  - Where physics runs (run 93, all 31 threads, race blocks, symbols 7412b37b): the world step
    828306E8, 82830320, the car update 82829198, its other callers 82829378 / 82829458 and the
    frozen-car path 82828930 appear only in the render thread's stacks (828306E8 12.8 %, 82830320
    12.7 %, 82829198 10.4 % of its samples). Replays not checked. Correction to the earlier label
    of thread 82464108: its 17.4 % of self samples in 8230-8231 are not physics. They are 82311888
    4.7 %, 823147E8 1.9 %, 82310928 1.4 %, 823102C8 1.1 % and others, reached from the job
    dispatch 822DADD8 <- 822A91E8. By RTTI, 823147E8 is virtual slot 41 of
    `Presentation_Unified::CTrackPresentation`, and the thread's other big root 822F8C70 is slot
    11 of `CPresentationView`: track and scene presentation work, pow included. The 8231xxxx
    range is presentation code next to the physics. `fm4_ai_physics` does not touch it.
- `fm4_ai_physics = 3` A/B (runs 95-98, NRO `e9b3802d`, bumper camera, `fm4_frame_rate = 30`,
  `out/console-runs-94-98.md`): mode 0 29.2 / 29.5 fps, 40.1 / 37.9 hitch frames per 10 s,
  render thread 31.8 / 31.7 %. Mode 3 30.3 / 30.0 fps, 30.5 / 32.6, 28.6 / 28.2 %. Hitches -18 %,
  render-thread CPU -11 % on both pairs. Mode 3 is the console default now. Expected about -14 %
  (7 of 8 cars at half substeps, physics about 31 % of the thread's CPU). The log line "8 racers
  (1 human) linked to 8 of 12 cars: the racer's word +818 points to car + 960" means the race has
  8 racers, not 12: all 7 AI cars are linked and halved (6 -> 3 substeps per world step, 8 -> 4 at
  239 Hz). The 4 other car objects have no racer. Only 2 of them showed substep calls among the
  first logged ones. In run 37's physics log such extra car objects ran only before the race
  proper (ticks 1708-3083 of 6744). The next NRO logs, every 10 s, the updates and substeps per
  kind (human, AI, no racer) and which racer-less cars were updated, plus each racer-less car's
  first four words, to show whether they cost anything during the race.
- Late presents. Run 99 (`a4053362`, ai 0, `fm4_frame_rate = 30`): the main loop's tick work is
  13.1 ms (max 94.9), its vblank wait 20.2 ms, 22 overruns in about 90 s, wake delay 0.07 ms.
  Parts: wake -> update 1.09 ms, update 9.84 ms (CPU 8.23), update return -> wait 2.20 ms. The
  loop meets its 33 ms tick about 99 % of the time, yet about 37 presents per 10 s are over 45 ms,
  and the GPU waits about once a frame on 1FCA4006 (median 16.1 ms). From the code:
  - WAIT_REG_MEM's low two address bits are the byte swap: 1FCA4006 is the dword 1FCA4004 (sync
    block + 4) with swap 2, 1FCA4002 the dword 1FCA4000. The run 99 lines read "function 3, ref
    0, mask FFFFFFFF: 1 -> 0": the GPU waits until block + 4 is 0. The D3D writes that wait into
    the ring itself (822B2E70; 826EA920 for block + 0) after a CP INTERRUPT.
  - The interrupt reaches the graphics interrupt callback 826EA1C8 (source 1), which calls the
    handler stored in the sync block (+16, parameter +20): the swap handler `sub_826EAEE0` (its
    only reference is the table entry at 82270190). Its request packs the front buffer address
    (bits 12 and up), a present interval (bits 8-11) and a threshold in percent (low byte). It
    computes the percent into the current vblank period (timebase since the last vblank, rate at
    device +21948 or 60) and presents at once when the target vblank (last present at +16944 plus
    the interval, against the vblank count at +16936) has come and the percent is within the
    threshold: it writes the display address register 7FC86110 or clears block + 4. Otherwise it
    queues the present (+16964, tail +17096) and the vblank interrupt (source 0, `826EADB0`) runs
    it at the target vblank. A request arriving just past the threshold waits a whole vblank.
  - In the SDK (`command_processor.cpp`, not changed): the INTERRUPT packet is put in the
    recorder queue (RecordCall; with `record_split_` after FlushCpuVisibleResults), so the swap
    handler runs only after the GPU recorder has worked through the frame, and the CP thread
    sits in the WAIT_REG_MEM meanwhile.
  - `src/present_wait.cpp` (same switch `fm4_frame_wait_log`; hooks Fm4PresentDecide 0x826EAF8C,
    Fm4PresentNow 0x826EB070, Fm4PresentAtVblank 0x826EAE54 in the block `# present_wait hooks`):
    every 10 s the requests (with interval, threshold and rate), how many presented at once, how
    many were queued (past the threshold, or for a later target), the percent into the vblank at
    request, the queued request-to-present delay, the time from the main loop's tick wake to the
    request (and how many over 33 ms) and the present intervals (how many over 45 ms).
  - Lever (approved): `fm4_present_threshold` (present_wait.cpp, -1 =
    the game's byte, the default; 0-100 replaces the low byte of the request at 826EAEE0's entry,
    hook Fm4PresentRequest. Read on every request, so it can change live). The game's own
    request (interval, threshold) is logged once and whenever it changes, and the Present queue
    line shows the threshold used and the game's. Pass: "past the threshold" near 0, hitch
    frames per 10 s down 30 % or more against runs 100/102 (ai 3), fps 29.5 or more, and no torn,
    duplicated or stale frames on screenshots. Otherwise it stays at -1. NRO `c14f7ec4`
    (`out/fm4-nx-math/fm4_static_recomp-c14f7ec4.nro` and `.elf`, 20:40) carries it with the
    present-queue diagnostic. Queued as runs 110-113 (-1/100/-1/100) at 960x540.
  - Where the request's interval and threshold come from: the per-present emitter `822B2E70`
    (which also writes the WAIT_REG_MEM on block + 4) packs the front buffer address, the
    interval from device word +13984 (mapped 0/1 -> 1, 2 -> 2, 4 -> 3, other values, i.e.
    immediate, -> 0) in bits 8-11, and the threshold, 7 bits of device word +12260
    ((v >> 23) & 0x7F), in the low byte, then hands it to `822C1DD8` with the interrupt. The
    values are set by device methods behind a dispatch table: `826E5F88` (stw r4,13984(r3); table
    entry 82D74DD4) and `826E5F98` (the 7 bits into +12260. Entry 82D74DE0), most likely the
    presentation interval and present-immediate threshold render states. "For a later target"
    counts requests whose target (last present + interval) has not come. With interval 1 that
    needs two presents within one vblank, with 2 or 3 the game presents every second or third
    guest vblank. Prepared: `fm4_present_interval` (-1 default, 0-3, replaces bits 8-11 in the
    same Fm4PresentRequest hook, so it rides along in the next build, inert at -1) and logging of
    the two setters with value and caller (TOML lines in the private notes as
    `present-setter-hooks.toml`, not in main-xex.toml).
  - Runs 110-113 passed the lever (hitch frames 34.2 -> 13.3 per 10 s, fps equal), so
    `fm4_present_threshold = 100` is now an FM4 built-in default (`built_in_defaults.cpp`; the
    cvar's own default stays -1).
  - What is left after the lever (logs of runs 110-113 and of the lap `out/console-lap1`, no new
    build):
    - "Tick wake to request over 33 ms" is not a per-frame latency: Fm4PresentDecide subtracts
      the latest tick wake, not the wake of the tick that emitted the frame, so W wraps at the
      33.3 ms tick. Its maximum in race windows is 33.4-43 ms. The hitch unit is the present
      interval over 45 ms.
    - Profile samples taken during the hitch frames, against all samples (race blocks):
      - The main loop thread 823F6D60 spends about half of them in its vblank wait (8238C180).
      - The GPU recorder waits on the in-flight limit (BeginSubmission ->
        CheckSubmissionFenceAndDeviceLoss -> vkWaitForFences). That is 32-39 % of all its
        samples with threshold 100 (5-7 % with -1) and 22 % during hitches: the GPU is the
        steady limit.
      - The full GPU drain for resolve readbacks (FlushCpuVisibleResults ->
        FlushResolveReadbacks -> Fh1AwaitAllQueueOperations) runs in the INTERRUPT record just
        before the swap handler. In race blocks, where the sampled stack reaches the caller, it
        is INTERRUPT in 38-54 samples per run and a fence write (EVENT_WRITE_SHD) in 0-2. It is
        2 % of all recorder samples but 7-10 % of hitch samples, in all four runs: the one
        hitch-specific cause visible in the loop (but see the readback drain bullet below: in
        the loop the drains follow the rewinds).
      - The CP thread's WAIT_REG_MEM share rises in hitches (50-56 % against 31-39 %). 11-13 %
        of its hitch samples are spdlog flushes to the SD card from
        `gpu_log_long_wait_reg_mem_ms = 5`, written after the wait and before the CP goes on:
        an observer effect, so timing runs should set it to 0.
      - "GPU interrupt" lines (recorder queue or flush plus callback of 20 ms or more): none in
        almost every race window.
    - The lap differs from the A/B loop:
      - GPU frame 24-35 ms (loop 20-22), 17-25 fps, 39-174 presents over 45 ms per 10 s.
      - Main loop work 15-18 ms per tick (loop 10), 5-26 overruns per 10 s.
      - The recorder is in in-flight fence waits 34-38 % of the time, hitches or not.
        Readback drains are not over-represented there.
      - There the GPU frame cost itself is over the 33 ms budget, worst in the first minute
        after the start (12-21 fps, GPU 31-35 ms).
      - The lap ended in a memory access fault (`rex/rex_crash.log`), not analysed here.
    - A per-frame split by cause needs no new build. The SDK's `fh1_slow_frame_log` (restart
      to apply) logs each slow frame: recorder swap-to-swap time over 1.5 times the median and
      over the median plus 4 ms. Each line has the frame's fence wait, its full queue drains
      (count and ms), memexport readbacks and executor counters (`resolve_readback_flush`). With
      `fh1_native_gpu_profile` it also logs the slow GPU frames by phase.
  - The readback drain in a race (SDK code and executor counters, no new run):
    - Rule (`fm4_resolve_readbacks.cpp`): a resolve range is read back in the first 2 frames of a
      run while it is new. A range idle for over 300 frames (10 s at 30 fps) is new again. With
      `fh1_async_readbacks` only those first-run readbacks are waited for, by a full queue drain at
      the next CPU-visible sync point. The async hold (menus) was off the whole race in runs
      112/113 and the lap ("Async readbacks released (race)" only).
    - Hypothesis, not checked: the bursts are captures that come back after more than 300 idle
      frames, which never count as recurring (that needs 8 runs since the range was new).
    - Counters are cumulative `resolve_readback_flush` and `resolve_readback_one_off`:
      | run | frames | drains | readbacks |
      |---|---|---|---|
      | 113 | 3000-4650 | 16 | 48 |
      | 112 | 2550-4200 | 10 | 33 |
      | lap | 1950-3600 | 7 | 39 |
      - By log time that is 2.8 drains per 10 s in run 113, 1.7 in run 112 and 0.9 on the lap,
        in bursts of about 3 readbacks per drain.
      - The loop's bursts come every 10-16 s, in run 113 +4 drains and +12 readbacks each.
        The loop (`fm4-console-cycle.py --loop`) repeats ZR 5 s, Y (rewind) 7 s, A: a 13 s cycle.
        So in the loop the drains most likely follow each rewind, a test artifact.
      - The lap's drains (7 in 75 s) come in one stretch, 22:54:03-22:54:17.
      - The drain is in about 1 % of frames. So it can explain at most about 3 of the roughly 11
        hitches per 10 s in run 113, and almost none of the lap's 39-174.
    - Ranges, sizes and readers are not in any log yet. Config for one identification run:
      - `fh1_log_resolve_readbacks = true`: ranges, run starts and whether each is read back.
      - `fh1_trace_resolve_cpu_accesses = true`: the first guest CPU reads and writes of each
        resolved page, with lr. It arms a watch on every resolve, so that run's timing is not
        clean. It logs 8 lines per page and direction and 4000 in all.
    - Diff prepared (`fh1_readback_split_wait.diff`), option
      `fh1_readback_split_wait`, off by default, read live:
      - A resolve that queues a readback copy while a waited readback is pending ends its
        submission.
      - At the sync point the recorder submits the work recorded since, waits only for the newest
        submission holding a pending copy, and lands every pending copy there.
      - The same bytes reach guest memory at the same sync point as with the full drain.
      - It narrows the wait, it does not remove it. It saves the GPU time of the work recorded
        between the capture and the sync point (the INTERRUPT in the race samples), and the
        pipeline bubble. It still waits for earlier frames in flight.
      - The splits do not touch the frame in-flight limit. BeginSubmission waits only when it
        opens a frame, and a non-swap EndSubmission does not close one.
      - Pass check: with the option on, `resolve_readback_flush` stops growing in the race and
        `resolve_readback_split_wait` grows instead.
      - Counters: `resolve_readback_split`, `resolve_readback_split_wait`.
      - The three changed files pass `-fsyntax-only` with the Switch build flags. The diff
        applies cleanly with `git apply --check`.
- Native audio mixer (`src/audio_native.cpp`, option `fm4_native_audio`: 0 off,
  1 check, 2 native. Hooks `Fm4AudioFilterBlock`, `Fm4AudioReverbBlock` in the Rev 1 analysis
  file only, block `# audio_native hooks`). Check mode runs the native version, keeps its bytes,
  restores every region the call may write, runs the recompiled original (whose result the game
  keeps) and compares byte for byte, plus the FPSCR flush state. Float steps follow the generated
  code exactly (`fmadds` = double `std::fma` rounded to float; products formed in double and
  rounded before any add, the generated code's own shape. `vmaddfp` through the same
  `simde_mm_fmadd_ps`). Checked in the Switch objects: neither `audio_native.cpp` nor the
  generated `82B48C08`/`82B9F560` has a fused single-precision scalar op (`fmadd s..`). Both have
  the six fused `fmla .4s` of the butterfly (x86-64-v2 has no FMA, so there it is mul + add on
  both sides). So the reference check covers the arithmetic, but the aarch64 build itself is only
  proven by a mode 1 run on the console.
  - `82B48C08` (8 % of the audio thread in run 58): a 6-channel FIR block whose history A and
    step B are kept as Xenos halves (`vupkd3d128`/`vpkd3d128` FLOAT16_4: no denormals on unpack,
    truncating pack saturating at 0x7FFF). Per sample out += odd-tap fma chain + even-tap chain +
    last odd tap, then A += B. A countdown at +144 resets A from +40 times the gain at +148.
    Called only from `82B4A208`. Reference race: 1 and 2 taps almost always (6 taps rarely), reset
    on almost every call. First check: 27 differences in 24576 calls (about 0.1 %), all in the
    countdown or in halves of B, with values the call cannot produce (denormal halves, a countdown
    that does not follow from its input): another game thread writing new filter targets while the
    call runs. With those told apart (inputs changed, or countdown/B not what the call makes from
    the inputs it saw. This classifier uses the native pack/unpack helpers, so it cannot itself
    catch an error in those two outputs): 16384 calls, 0 mismatches, 19 excluded as races; 1.9-2.2
    us native against 5.8-7.6 us recompiled per call (x86). Native mode reaches the race with only
    the baseline errors. Check mode restores the regions before the original runs, so it can undo
    a game-thread write made meanwhile: sound in mode 1 may differ slightly.
  - `82B9F560` (12 %): the reverb. Per block it compares parameter targets with current values
    and ramps the changed ones linearly over the block. Per sample: mono input (from the downmix
    `82B9E0E0`, kept as guest code) through two one-pole lowpasses and an optional biquad into the
    main delay line, a gained tap through two allpasses into a multitap line (one write, seven
    taps), eight more main-line taps into eight delay lines through gain and lowpass, an 8x8
    butterfly (VMX) feeding the lines back, and per reverb channel a sum of its share of taps and
    line outputs plus dry. The native version keeps the object's fields, the eight states (inside
    the object at +408) and the butterfly output (+248) in host variables over the block, after
    checking that no buffer it writes overlaps them. Two reference races: 38912 checked calls
    each, 0 mismatches, 0 fallbacks, 36-46 us native against 102-144 us recompiled. Coverage: all
    calls were 6 channels, mask FFFF, dry gain on, 256 samples, and only 2 blocks changed delays.
    So the paired-line sum (fewer than 4 channels), the non-6/8 bias path, copied (masked-out)
    channels and the no-dry output never ran on the reference, and float-parameter ramps were not
    counted. With `fm4_audio_compatibility` (exact single fma) the function has a second variant
    the native version does not follow, so the hook then runs the recompiled code.
  - Run 66 (NRO `5db271f5`, `fm4_native_audio = 1`): reverb 2048 calls 0
    mismatches (158.6 us native against 535.0 us recompiled on the console). Filter 106496 calls,
    2 mismatches, 244 races (6.6 us against 23.2 us). Both mismatches were steps B of a 2-tap
    filter holding a value the call cannot produce on one side (a denormal half 0x0007 written as
    the native result; 0x84CB where the original read another input): the game thread wrote B in
    the window between the race test (then done on live memory) and the snapshot. Since then every
    verdict is taken on three snapshots (before, native, original): a countdown or B in either
    result that does not follow from the before snapshot is a race, the comparison uses the
    original's snapshot, and a mismatch warning names the place (countdown, out sample/channel,
    history A or step B channel/tap) with the before, native and original values. Reference with
    it: filter 24576 calls 0 mismatches 37 races, reverb 38912 calls 0 mismatches.
  - NRO `e854380f` (`out/fm4-nx-audio`, ELF `out/fm4-nx-audio/fm4_static_recomp`, 12:03): the
    snapshot verdicts. Console plan: mode 1 for a race (pass = 0 mismatches and 0 fallbacks in
    both summaries), then 0 against 2 with the same `audio_guest_callback_interval`.
  - `82B4A208` (6 %): a voice-to-bus matrix mix, now native for the shapes the game uses (bus 6
    channels, voice 1, 2 or 6. Anything else and `fm4_audio_compatibility` run the recompiled
    code). Header on every call: a 508-byte gain matrix on the stack, the filter block while its
    countdown runs (called as guest code, so its own hook decides), then the current gains
    (history A halves) unpacked into m[16 k + i] unless |gain +148| is below the constant at
    0x82000D0C. 6 x 1 and the general 6 x 2 align the destination and pass the rest to helpers
    0x82B96150 / 0x82B96310; 6 x 2 with only front L/R gains above the threshold is a native loop;
    6 x 6 asks guest tests 0x82B49290 / 0x82B49350 and then scales per channel (diagonal or first
    column, helper 0x82B96518) or runs the full 6 x 6 matrix (36 fmadds per sample) natively. The
    helpers get their gain vectors on a guest stack frame laid out as the original's. Every exit
    of the original restores FPRs with lfd, which clears the flush mode. The native exits do the
    same (the first check showed only that csr difference). Reference race: about 3 million calls
    (mono 33 %, stereo 17 %, 6 channels 50 %), 0 mismatches, 0 fallbacks, 87 races (filter
    countdown and steps, inputs, and history A as gains when no ramp runs: another thread writes
    them); 1.8 us native against 2.4 us recompiled per call in check mode (both inflated by the
    nested filter check. The helpers stay guest code).
  - NRO `51aab5ba` (`out/fm4-nx-audio`, ELF `out/fm4-nx-audio/fm4_static_recomp`, 12:44): all
    three functions. Same reference race: filter 32768 calls 0 mismatches, reverb 38912 calls 0
    mismatches, voice mix as above. Mode 2 reaches the race with the baseline errors (checked on
    the build before the last check-only change). Console: mode 1 for a race (pass = 0 mismatches
    and 0 fallbacks in the three summaries), then 0 against 2.
  - Run 72 report (NRO `51aab5ba`, mode 2, all three native): other cars sound "as if the reverb
    is overdone". Source review (no build, no run):
    - Per call, mode 2 writes what check mode compared: every guest byte the original writes in
      these functions is in the compared regions (reverb: the object's state fields, the eight
      states and the butterfly output, all delay lines, input and output. Voice mix: the bus and
      the filter state), and both were bit-identical on the reference (voice mix about 3 million
      calls, reverb 38912) and the reverb also on the console (run 66, 2048 calls). Equal per call
      and equal state after each call means equal output over a race. Nothing in either native
      version runs only in mode 2 (mode 2 calls the same native function and the same guest
      helpers. The voice mix calls the filter block as guest code, whose own hook then runs).
    - Gains and flags: the reverb never writes the targets the game sets (+1128, +788, +852, +508,
      +76, +16/+636/+656/+660/+696, the biquad +44..+64, the allpass +716). The dry flag is the
      same compare of f2 with the constant at 0x82000F48. The channel mask is the low 16 bits of
      r10 as in the original. The voice mix takes its gains from history A as the original does,
      skips the voice below the +148 threshold the same way, and calls the same two guest tests to
      pick 6 x 6 diagonal / first column / full matrix. There is no path that adds a voice twice
      or uses a send gain of 1.
    - Not covered by any check: the voice mix was never checked on the console (its mode 1 run of
      `51aab5ba` has not happened yet), and the reverb's paths for fewer than 6 channels, masked
      channels and no dry gain never ran anywhere. Native-only difference: at the end of a block
      the reverb writes back the old-delay read positions (+1260 + 4 j, +1020 + 4 k) also when no
      delay changed (same value; it would only matter if another thread wrote them meanwhile).
    - So the likelier cause is outside these functions: since run 68 the guest mixer runs on every
      block (`audio_guest_callback_interval = 1`; with 2 every other block was silence, which also
      cut the reverb tails), and the race music is gone, so reverb is easier to hear. A/B on the
      same NRO and config: `fm4_native_audio_functions` (new, a sum of 1 filter, 2 reverb, 4 voice
      mix, 8 resampler. Default 7) set to 0, 2, 4 and 7, or `fm4_native_audio = 0`. And the mode
      1 run for the voice mix on the console.
  - Not replaced: `82B52310` is control flow (voice graph walk, virtual calls), not DSP;
    `82BAE560` has about 15 specialised loops by format and channels, of which only format 2 mono
    and stereo run in the race (native, see below). `82B4A208` see above (in the exact-single-fma list as well: a native
    version must follow both variants or fall back like the reverb).
  - `82B672E0` (biquad filter bank, hook `Fm4AudioBiquad`, `fm4_native_audio_functions` bit 16,
    not in the default 7). Next hottest DSP function after the resampler: run 72, race intervals,
    mixer thread 1061 (53 % busy): resampler 5.2 % of its time, reverb native 2.9 %, voice mix
    native 2.7 %, `82AFE140` 2.4 %, `82B672E0` 2.4 %, `82B52310` 2.3 %, `82B60A20` (also a biquad
    bank, without the divide) 1.9 %. Earlier per-thread figures here merged the idle second thread
    named `Guest 82398F08` (1062) and weighted pc shares by all samples instead of running ones.
    - What it is: one direct form I biquad per channel with shared coefficients (object +588 a0, a1,
      a2, b0, b1, b2. States x1/x2/y1/y2 at +332/+396/+460/+524, 16 slots each; +36 mask of the
      channels to filter, the others copied), and an anti-denormal bias at 0x82DA5690 added to the
      input, sign flipped per sample (1 channel, generic loop) or per frame (2, 6, 8 channels).
    - The original has loops for 1, 2, 6, 8 channels (all filtered) and a generic one, and they add
      b0 x, b1 x1, b2 x2 in six different orders (per path, per channel, and between the 4-frame
      unrolled stereo loop and its tail); 2/6/8 channels multiply by 1/a0, the others divide. The
      orders were read off by symbolic execution of each generated loop body (a script over the
      generated C++), not by hand. The native version is one kernel with an order table.
    - Differential test on the laptop (scratch, not in the repo): the generated `sub_82B672E0`
      linked against the native code sliced from `src/audio_native.cpp`, random states,
      coefficients (a0 = 1 in a third), masks, 1-16 channels, 0-70 samples, in place or not:
      100000 cases on the final code (20000 with `ppc_fixed_fp_mode` on), all five paths, 0
      differences in object, buffers and bias. A wrong order in
      the 8-channel channel 6 or the stereo tail fails 5 % and 2 % of cases, so the test sees it.
      x86 speed for 256 samples, original against native: 1 channel 6.2 / 3.8 us, 2 channels
      12.4 / 6.3, 6 channels 30.8 / 18.8, 8 channels 48.0 / 24.5, 4 channels (generic) 27.7 /
      15.3. devkitA64 GCC builds it without fused single-precision ops (products round to float
      before the double fma, as in the generated code).
    - Not checked in the game yet: which paths the game uses, and the console check
      (`fm4_native_audio = 1`, `fm4_native_audio_functions = 16`). The check summary lists calls
      per path, stereo calls with a tail, and calls with a0 = 1 (a divide by 1 could be skipped).
  - `82BAE560` stereo (format 2 x 2 channels, a third of the resampler calls in run 84) is native
    too now, same option bit 8. The stereo path aligns the output to 32 bytes with scalar frames
    (it counts whole 8-byte frames, so an output not 8-byte aligned would make the original's
    vector stores land on rounded-down addresses: such calls fall back), then does vectors of two
    interleaved frames (lanes La0 Ra0 La1 Ra1, the frame's fraction in both of its lanes; same
    vmaddfp formula and constants as mono) and the rest of count & 3 scalar. The scalar code fuses
    per channel differently: left = fma(b', t, round(a' (1 - t))), right = fma(a', 1 - t,
    round(b' t)). Laptop differential test against the generated function (mono and stereo,
    output offsets, 0-200 frames, random positions and steps up to 3 samples): 90000 cases, 0
    differences, also with `ppc_fixed_fp_mode` on (the Switch default) and off. Swapping the left
    form for the right fails 29 % of the cases.
  - NRO with both (and the four earlier ones): `out/fm4-nx-audio/fm4_static_recomp.nro` sha256
    12b462d1 (ELF beside it). Console check: `fm4_native_audio = 1`,
    `fm4_native_audio_functions = 24` (resampler mono + stereo, biquad bank). Pass = both summaries
    ("82BAE560 (resampler)", "82B672E0 (biquad bank)") at 0 mismatches. Then mode 2 with 31.
  - Run 85 (that NRO, mode 1, mask 24, 90 s race): resampler 458752 calls (mono
    316876, stereo 141876), 0 mismatches, 4.10 / 8.08 us. Biquad bank 65536 calls, 0
    mismatches, all on the 6 channel path, 48.1 / 55.0 us: only 14 % faster on the console.
  - Biquad, 2/6/8 channel paths on NEON: two channels per float64x2 (`vfmaq_f64` is the same
    fused double fma, `fcvtn`/`fcvtl` the rounding to float and back), pairs with different
    orders (6 channels: channels 2 and 3) pick each step's coefficient and signal per lane. The two
    fnmsubs are carried as the negated sum (n' = round(a y + n) is exactly -round(-(a y - sum)),
    rounding being symmetric) and the result multiplied by -1/a0: one negation per pair instead
    of four. The 6 channel frame is 108 instructions on devkitA64 with no stack traffic (the
    scalar version was about 190 with spills). Elsewhere the same kernel runs lane by lane with
    `std::fma` (simde's NEON emulation is not fused on x86-64-v2, so it is not used). The laptop
    test checks that version (80000 cases, 0 differences), the NEON wrappers are one intrinsic
    each and get checked by the console run. Not equal for NaN inputs (NaN sign and payload follow
    other operand orders), which audio never has.
  - `82B60A20` (second biquad bank, hook `Fm4AudioBiquadB`, option bit 32, range now 0-63): same
    family with its own layout (+336 + 8 ch x1/x2, +464 + 8 ch y1/y2, +592 a0..b2, bias at
    0x82DA4AE0) and one order everywhere (b2 x2, then b0 x, then b1 x1. Times 1/a0). Before
    filtering it copies in to out with guest memcpy (8233D1E0) when no channel is filtered, and
    when the wanted parameters (+324..+332) differ from the current ones (+312..+320) it copies
    them and calls guest 82B60930 for new coefficients. The native version makes the same guest
    calls on the original's stack frame. Laptop test with the generated function and its guest
    callees (82B60930 replaced by a stand-in with finite coefficients, as its CRT tables are not
    in test memory): 40000 cases, 0 differences, including new coefficients, copy only and a null
    input. A wrong order in one stereo lane fails 8 % of the cases. Run 72 share: 1.9 % of the
    mixer thread.
  - NRO with the NEON biquad and `82B60A20`: `out/fm4-nx-audio/fm4_static_recomp.nro` sha256
    7412b37b (18:18; it also carries the shared tree's `debug_overlay`, `rex_app` changes).
    Console check: `fm4_native_audio = 1`, `fm4_native_audio_functions = 48`. Pass = "82B672E0
    (biquad bank)" and "82B60A20 (biquad bank B)" at 0 mismatches. Then mode 2 with 63.
  - Run 93 (that NRO, mode 1, mask 48): both biquads correct (114688 and 229376 calls, 0
    mismatches. All 6 channel. Bank B makes new coefficients in 7 % of its calls) but slower:
    82B672E0 native 74.1 / original 51.9 us, 82B60A20 67.0 / 36.3 us. On the Cortex-A57 a
    float64x2 op issues as two halves and fcvtn/fcvtl are slower than the scalar fcvt, so the
    lane version only lengthened the per-sample chain. The console runs mask 15 (biquads off).
  - Goal: one scalar attempt for the 6 channel paths, success = at
    most 0.8 x the original in the console check with 0 mismatches, else the biquads stay off.
    The attempt: NEON removed. The 2/6/8 channel kernel keeps the state in doubles (exact copies
    of the floats), goes step by step over the channels, carries the fnmsubs as the negated sum,
    and runs at most 3 channels per pass (6 channels in one pass spilled 24 state doubles to the
    stack every frame. A 3 channel pass is 92 instructions per frame on devkitA64 with no stack
    traffic). Channels are independent and the bias depends on the frame only, so passes are
    exact. Laptop tests 0 differences. NRO `out/fm4-nx-audio/fm4_static_recomp.nro` sha256
    e9b3802d (19:16), check with mask 48.
  - Run 94 (e9b3802d, mode 1, mask 48): 82B672E0 0 mismatches, 31.35 / 53.94 us (0.58 x): passes,
    stays on; 82B60A20 0 mismatches, 31.19 / 36.41 us (0.86 x): misses the 0.8 bar, stays off
    (its original already keeps the state in registers). Console config after the physics A/B:
    `fm4_native_audio = 2`, `fm4_native_audio_functions = 31`. Mixer work stopped (the mixer
    thread is not on the frame's critical path).
  - `82AFE140` (block filter pair, hook `Fm4AudioBlockFilter`, option bit 64, range now 0-127.
    Run 72: 2.4 % of the mixer thread): two first-order filters (r4 -> r6 with the filter at r8,
    r5 -> r7 with r9) computed 4 samples at a time with VMX as a matrix: per lane out = x3 c64 +
    x2 c80 + x1 c96 + x0 c112 + (last input & mask) c128 + (last output & mask) c144 (vmulfp,
    then vmaddfp in that order), c the filter's vectors at +64..+144, mask at +48, last input
    and output blocks kept at +32 and +16. Ceil(samples / 4) blocks. The original makes each of
    the 8 input splats with 4 stfs and an lvx. The native version does the same simde vector
    ops in the same order with the same rounded-down vector loads and stores, and reloads the
    state from memory after the stores as the original does (so in-place buffers behave the
    same). Laptop test against the generated function: 40000 cases (unaligned buffers, in place,
    0-40 samples, denormals, both FP modes), 0 differences. Swapping two steps or keeping the
    state in registers fails two thirds of the cases.
  - Left after that in the run 72 mixer-thread profile: `82B96518` (1.6 %, out += src * gain over
    6 channels) is already VMX in the generated code (load, byte shuffle, vmaddfp, store per
    vector), so a native copy would save almost nothing. `82B62E80` (1.6 %), `82B993B0` (1.2 %)
    and `82B52310` (2.3 %) are control flow (calls, loads and stores of fields), not DSP. A new
    profile with all native functions on is the next input before porting anything else.
- Not worth it now: finding the per-draw allocations of the GPU Recorder (about 4 % of one core
  at most. The server has only gdb, no perf/heaptrack/valgrind).
- The engine already skips frames by itself: the main loop ticks 45-52 times a second in real
  time while 9-14 frames are drawn, so 3-5 simulation ticks pass per drawn frame (more where the
  view is heavy). A frame skip of our own would add nothing. Smoothness depends only on the time
  to draw one frame.
- Codegen register options (the safe subset of masseffect-nx `app/perf_overrides.toml`:
  `cr_as_local`, `non_volatile_as_local`, `xer_as_local`, `ctr_as_local`) are in
  `.local/generated/rev1/analysis/perf-overrides.toml` on the server, included from the rev1
  manifest (`fm4_manifest.toml.before-regs` and `default.before-regs` are the previous state).
  masseffect-nx measured -13 % instructions but only -3 % main thread time with them, so expect
  little. `REX_PLAIN_STACK` (non-volatile guest stack) broke the game on the reference (race
  reached, black output, a quarter of the draws): not usable as is.
  - Replaced on 2026-12-16 by a shorter set (`patches/fm4-codegen-perf-overrides.toml`). `non_volatile_as_local` is out.
    New are `interior_resume = false`, `direct_calls_bypass_thunk`, `fold_rodata_loads`, `host_local_register_saves` and
    `host_local_lr`. The Linux executable shrank from 181 to 103 MB, and the NRO from 115.8 to 96.5 MB.
  - Three races each on the Linux reference build: the render thread 823F6D60 fell from 19.9 to 17.1 % of a core. Total CPU fell from
    178.3 to 174.7 %, which is close to the spread between races. The gain on the console is not measured separately.
- Not done, needs the user's explicit yes (system configuration): the fourth CPU core (custom
  homebrew loader NPDM; masseffect-nx estimate 0 to +3 fps, stability risk).
- The game has exactly 36 dynamic render controls (ids from the RTTI of the control classes.
  The 17 the port knew match): 0 FrameRate, 1 TilingScenario, 2 UITilingScenario, 3 DepthOfField,
  4 MotionBlur, 5 CarDrawDriver, 6 CarShader, 7-13 the car LOD ones, 14 CarDamage,
  15 CarDamageTextures, 16 CarDigitalGaugeFrequency, 17 CollidablesRender, 18 CollidablesInMirror,
  19 CollidableShadows, 20 CrowdLoad, 21 CrowdLoadModels, 22-25 CrowdDraw/Models/Sprites/Shadows,
  26 CrowdSpriteDistScale, 27 CrowdLODCountScales, 28 ParticleRateScale, 29 EnvMapFrequencyScale,
  30 MaxCarsInMirror, 31 HalfRateMirror, 32 HalfRateBloom, 33 SoftParticles,
  34 SkipShadowMapUnlessCockpit, 35 ExposureShiftScale. None is a draw distance or a scenery LOD.
  The game's files are plain XML in `Media/RenderScenarios/`. `EnvMapFrequencyScale` 0 is its own
  16-car value. `fm4_race_cost_cuts` now also sets the splitscreen race's
  `SkipShadowMapUnlessCockpit` 1 and `ParticleRateScale` 0.25 (reference: 4 % fewer draws in the
  cockpit view, image fine).
- Render thread profile (run 30 samples, `823F6D60`): game work spread over about 100 functions
  (scene tree walk `8233C790`, node transform update `8233D098`, 4x4 multiplies `8233D4D8` and
  `822C4288`, a scalar float cluster `8230A408..8230D360`, per-draw submission `8233E140`), host
  code about 1.5 % of the listed samples. Half of the samples are an unlisted tail. Layer
  overhead that a build could remove: `REX_PLAIN_STACK` (guest stack accesses are `volatile`
  now. Estimate 3-8 %) and the codegen options that keep PPC registers in locals (estimate
  10-25 %, needs regeneration, may conflict with interior resume). Estimates, not measurements.
- Internal resolution (`fm4_render_size`, picture right on the Linux reference since the
  resolve-destination fix below. Not yet seen on the console). What is established, all on the
  Linux reference (Rev 1 addresses):
  - The earlier "960x540 works" note was wrong: `video_mode_width/height` alone only makes the
    presenter shrink the finished 1280x720 frame. The game ignores the video mode for its sizes.
  - The game's tiling table is at `82D88518`, rows of 0x4D0 bytes: +4 frame width, +8 height,
    +12 MSAA (0/1/2), +16 tile count, tiles from +32 as left, top, right, bottom. Row 0: 4x in 3
    tiles, row 1: 2x in 2, row 2: no MSAA in 1 (what `fm4_*_msaa = "off"` selects), row 3:
    1280x720 with one 1120x584 2x tile, row 4: splitscreen (1280x368). `sub_8288AC98` (renderer
    device setup) copies the row's width/height/MSAA into the D3D present parameters;
    `sub_8288AAF0` creates three frame-size and three tile-size target sets per row;
    `sub_82889728`/`82889758` return a tile's width/height.
  - Shrinking row 2's tile (right, bottom at +40, +44; frame left at 1280x720 or changed too, same
    result) before the game starts makes the game draw its WHOLE frame into the top left
    WIDTHxHEIGHT of the front buffer: EDRAM pitch 960, title screen, menus and HUD correctly
    scaled (the 360's video scaler would stretch that part). `ApplyRenderSize` does this.
  - The former defect: the 3D scene is drawn right and complete at 960x540 (resolve dump
    `out/ref-ab/dump-scene.png`), but EVERY resolve still asks for a 1280x720 rectangle
    (`Resolve region 0 <= x < 1280 is outside the surface pitch 960`, once per resolve) into
    1280x720 textures (scene copy `1B811000`, front buffers), and the post-process draws all of
    the scene texture over the frame, so the scene lands at 3/4 size in the bottom right corner
    with garbage left and above. (The scene copy is stored rotated by 180 degrees and the
    post-process maps all of it, 0..1 in both axes, over the 960x540 frame.) Searched for: the source of that 1280x720 (texture sizes and resolve
    rectangles). Ruled out by test: the video mode. The frame size of every table row. The code
    immediates in `sub_828DAE60`, `sub_826D6F58`, `sub_828738E8`, `sub_82873A00/A88` (photo-mode
    tiling), `sub_82879AD0`, `sub_82885A90`, `sub_82958490` (with the table patched they change
    nothing. Alone they move the scene to a 960x540 view at the bottom right of a full frame).
    Three float pairs and the reciprocal pair in `.rdata`. Live rewrites of the run-time tables
    `82DDA738..82DDAB38` and `82DFE010/18`. Using a second row for the scene or for the UI tiling
    only places the view in a corner (the splitscreen mechanism) or does nothing.
  - Fix (GPU layer, no stretch, no game patch): `ApplyRenderSize` sets the SDK cvars
    `resolve_frame_width/height` (they replace `swap_crop_width/height`, removed).
    `draw_util::GetResolveInfo` (`graphics/util/draw.cpp`, shared by the render target cache and
    the FH1 executor, which is the live path for FM4) notes every resolve at the origin that the
    surface pitch clamps (asked 1280x720, wrote 960 wide): its destination is then "fetched as
    960x540". `TextureCache::BindingInfoFromFetchConstant` (`pipeline/texture/cache.cpp`) keys a
    single-level texture at that base whose fetch size is the asked frame size as 960x540 with the
    fetch's own pitch, so every pass sampling it with normalized coordinates sees exactly the
    written picture, and `RequestSwapTexture` (same function) shows the front buffer as 960x540,
    which the presenter stretches. The game's three such destinations are `1B811000` (scene copy)
    and the front buffers `1B0E1000`, `1B479000`. In menus the game resolves a full 1280x720
    picture (surface pitch 1280) into the front buffer first and the 960x540 frame after it, every
    frame: an unclamped resolve wider than 960 drops the entry, the next clamped one sets it again,
    so each fetch sees what was written last. In the race the scene copy `1B811000` also gets a
    full 1280x720 resolve from a 1280-pitch surface 1-2 times a second (and once 1280x512), which
    drops its entry until the next clamped one. A 1 s screenshot burst over 50-109 s
    (`out/ref-res/raceT/`) shows no wrong frame. Resolve planning (`Fh1PlanResolve`) and texture
    binding (`RequestTextures`) both read the register file on the command processor thread, so
    the entries follow the guest's command order with `gpu_record_thread` on (the built-in default
    on every platform, so the reference ran the console's split). Screens drawn before the renderer (startup logo,
    loading text) never make an entry, so they stay full size: the logo crop of run 34 is gone
    with `swap_crop`. A fetch checks an atomic width threshold first and takes the lock only for
    textures at least the frame's width. With `resolve_frame_width` set the "outside the surface
    pitch" error is no longer logged per resolve (it was 1900 lines a run).
  - Verified on the reference (`--fm4_render_size=960x540 --fm4_race_msaa=off
    --fm4_showroom_msaa=off` against the same run without the size, screenshots every 5 s and
    every 1 s from 12 to 32 s, `out/ref-res/{base,baseT,rs960,rsT,final}/`): startup logo, title
    screen, brightness, the intro menus and the race (cockpit, mirror, HUD hints) full screen and
    matching the 1280x720 run in every sampled screenshot. The white zoomed spinner frame after the brightness
    screen is the game's own transition (also in the 1280x720 run). Still open: resolves keep
    copying 960x720 (rows 540..719 are unused, about 25 % of the two frame resolves' copy time).
    Not checked: whether shader texel offsets taken from the fetch constant stay in 1280-wide units
    (blur kernels slightly wider) and render sizes whose width is not a multiple of 8 (the resolve
    rectangle is aligned to 8, so the last columns may be missing). Only 960x540 was run. The
    console and the frame-time gain are unmeasured.
    Scripts: `tools/fm4-linux-run-res.sh` (own run folder `out/fm4-linux-run-res`, binary
    `out/fm4-linux-res`) and `tools/fm4-linux-shots-res.sh` (screenshots, `TIMES` list, `LIMIT`,
    process RSS in `rss.txt`).
  - Memory (console run 53, NRO `ff1f7752`, 960x540): `std::bad_alloc` in a race crash. The
    throwing thread is `VulkanPipelineCache::SaveVkPipelineCache` (background save after a new
    pipeline at the crash's impact effects): the save takes the whole cache, about 100 MB, in one
    allocation, with 118 MB never taken and 189 MB free but fragmented in the arena (run 52 had
    about 214 MB never taken). Nothing in the resolution change grows: its registry holds at most
    three entries (no allocation after the first), and on the console its cost in the race is
    constant, EDRAM surfaces 53 MB against 45 and textures 68 MB against 64. Reference A/B over
    300 s on one binary (`out/ref-res/mem1280`, `mem960`): RSS flat at 3869-3889 MB at 1280x720
    and at 3917-3922 MB at 960x540 from 110 to 290 s, a constant offset of about 35 MB. The heap
    climb of +20 MB a minute in run 53's race is the same early-race rise runs 50 and 52 show
    before their plateau. The real fragility is the single 100 MB allocation of the pipeline
    cache save (`pipeline_cache.cpp`), which any 60-100 MB of other use can make fail.
  - GPU cost at 960x540 (run 76 race window to 17:17:29, GPU 460.8 MHz, frame 29.1 ms): main
    scene 8.4, the two frame resolves 6.9 (`R 0/12/1x/c3 960x544` 3.52, `R 0/12/1x/c2 960x544`
    3.36: already at render size, the row clamp in `Fh1ResolveRectangle` works), final post pass
    `0/12/1x/c2` 1.8, other resolves about 2.4, transfers 3.35. The 1280-pitch `0/16/1x/c3` only
    holds the small bloom chain (resolves of 320x192 and less, 8 renderings 0.71 ms), so scaling
    it is worth well under 1 ms. Every resolve costs 6.5-7 ns a pixel at any size and format. On
    lavapipe a 1280x720 resolve is 5.3 ms beside a 287 ms scene, on the console 5.95 beside 24.
    Cause found in the shaders, not the dispatch: specialized resolve and transfer pipelines
    merged the push and specialization constants as `(push & 0x7FF) | spec` and then extracted
    every field (format, MSAA, same-place flag, scale, pack, sample count) from that OR. NIR/NAK
    has no known-bits folding for it (nir_opt_algebraic and NAK's pass list in
    `upstream/mesa-switch-src` checked), so nothing folded and every pixel ran the generic
    shader: the format tests, the divisions by the scale in `SetScaledPixel`, the sample loop
    (run 28's "specialised = generic"). Fix (exact, shader only), each behind its own option, off
    by default: `fh1_fold_resolve_spec` (resolve destination info bit 28) and
    `fh1_fold_transfer_spec` (transfer flags bit 14, `TransferFlags()`): the fields come from the
    specialization constants alone, the base tiles, exponent bias and source row offset from
    the push constants (`LoadSourceWordAt` takes the bases separately), and the folded resolve
    multiplies the `TiledOffset2D` pitch in floats (no microcoded IMUL on SM50). Headers
    regenerated with glslang 11 built from `thirdparty/glslang` (the unchanged sources reproduce
    every checked-in header byte for byte). The DXBC headers are not rebuilt (no fxc here; D3D12
    has no specialization). Diagnostics option `fh1_debug_skip_resolve_memory_store` (bit 27,
    off): resolves that write their texture directly skip the guest memory store (wrong image
    where that memory is read). NRO `f590fcc7` (`out/fm4-nx-gpu`).
  - Console runs 105/106 (NRO `f590fcc7`, 960x540, 460.8 MHz, race): with `fh1_fold_resolve_spec`
    the GPU frame is 21.0 ms against 27.5 (resolves 2.1 against 9.25: `R 0/12/1x/c3 960x544`
    0.98 against 3.51, `R 0/12/1x/c2 960x544` 0.65 against 3.37), 30.1 fps against 23.1, long
    frames 26.9 against 84.4 per 10 s. The five camera views are the same
    (`out/console-run106/compare-vs-105.jpg`), no skipped resolves. Transfer fold (run 107),
    both (108) and the store diagnostic follow.
  - Laptop reference on its own GPU (Intel UHD 620, ANV, windowed on the laptop screen,
    `tools/fm4-linux-cams.sh`, race from about 90 s): both folds on against off, five camera
    views (`out/ref-gpu/off960`, `both960`, `compare-off-both.jpg`): mean difference 0.5-3.8 of
    255, 0.2-1.4 % of pixels over 10 %, all in moving cable cars, a flag and the asphalt grain.
    No skipped resolves or pipeline errors. Resolves 5.3-5.5 -> 2.8-3.5 ms there too.
    `tools/fm4-linux-run.sh` keeps xvfb + lavapipe by default (XVFB=0: the screen and the
    system's driver, LAVAPIPE=1: lavapipe) and starts windowed (`--fullscreen=false`).
  - What is left of the 21 ms (run 106, mean of the last 8 race windows): the profile's "frame"
    spans the frame's first to last timestamp, the passes sum to 16.8 ms, so 4.2 ms of it is the
    GPU idle inside the frame waiting for the next commands (3.1-3.5 ms in runs 103-107, more
    now the GPU is faster: CPU paced). Passes: scene `408/12/1x/d1+0/12/1x/c3` 7.4 (9.0 in run
    108's window: position dependent), final post `0/12/1x/c2` 1.78, mirror `80/5/2x/d1+0/5/2x/c0`
    1.07 (1.75), frame resolves 0.97 + 0.65, bloom chain `0/16/1x/c3` 0.70 + its resolve 0.16 + `T
    0/16/1x/c3=0/12/1x/c2` 0.83 (0.34 with the transfer fold; at 960 the console's skip list
    still names it `=0/8/1x/c2`, the 640 name, so it runs), `T 0/12/1x/c2=64/4/1x/d1` 0.55, `T
    64/4/1x/d1=0/7/1x/c0` 0.56 (0.34), `0/7/1x/c0` 0.44, `T 0/12/1x/c2=0/12/1x/c3` 0.26. Config-only
    cuts toward 18 ms: the transfer fold (-0.9, run 108), skipping `T 0/16/1x/c3=0/12/1x/c2`
    (-0.34), `fh1_msaa_single_sample = true` for the 2x mirror (about -0.5 to -0.9, harder mirror
    edges), skip tests of `T 0/12/1x/c2=64/4/1x/d1` and `T 64/4/1x/d1=0/7/1x/c0` (up to -0.9):
    about -2.1 to -2.9 ms of GPU work, so 18-19 ms with the idle unchanged. The idle itself is
    the CPU/GPU overlap work. Picture-changing: 896x504 (-1.4), the bloom chain at render size
    (-0.4, game hook).
  - The final post pass `0/12/1x/c2` (1.78 ms on the console, 1.7 on the laptop's ANV): one draw,
    VS `50FDB5D3AB1CC2D8`, PS `E97AA211B556A9B3`, a rect list of 8 vertical strips covering the
    screen once (vertex buffer dumped: no overdraw). It is the tone map, bloom add and colour
    grade: `tfetch2D` of the scene (`1B811000`, 2_10_10_10_AS_16_16_16_16, exp_adjust 1) and
    the 320x192 bloom (exp_adjust 2), a filmic curve (about 17 ALU ops, 3 rcp), `tfetch3D` of
    an 8_8_8_8 grading LUT (tf7), a colour matrix (c2-c4) and sqrt as gamma. The VS reads the
    32x32 auto exposure. The guest shader is that small, the translation is 1084 SPIR-V
    instructions (10 image samples behind runtime branches: signed/unsigned views, 3D or
    stacked for the LUT. Swizzled signs, exp_adjust and the 0 * x = 0 rule around every
    product), so about 300-400 instructions run per pixel. Cuts: a hand-written override of
    this one shader (`vulkan_shader_override_dir`, exact translation identity; about 40
    instructions, estimated -1 to -1.4 ms on the console) or, config only and for every pixel
    shader, `spirv_fast_pixel_math = true` (the 0 * x = 0 rule only where a product is NaN,
    fused multiply-adds. On by default only on Android and macOS). Laptop ANV, both folds on,
    `out/ref-gpu/fpm960` against `both960`: scene 16.97 -> 13.80 ms (-19 %), post 1.67 -> 1.51,
    the five camera views the same (differences only in moving cable cars, a flag and scattered
    edge pixels, as between two identical runs: `compare-both-fpm.jpg`). Not run on the console.
  - The mirror `80/5/2x/d1+0/5/2x/c0` (`400/2x/b0/f0` in the per-target draw counts): its cost
    follows its draw count, about 0.35 ms + 5.5 us a draw on the console (runs 105-108, per
    10 s window: 30 draws 0.56 ms, 90 draws 1.1, 330 draws 2.15, 467 draws 3.0; 29-140k
    vertices, a 384x128 picture, so neither pixels nor MSAA matter much). The count depends on
    the spot (107/108 sat where 300-470 mirror draws a frame came, 105/106 at 30-140), which is
    why 107/108's mirror was 0.7-0.9 ms dearer. `fm4_race_cost_cuts`' half rate works: laptop
    ANV, same spot, 58 mirror draws a frame against 136 with
    `fm4_render_scenario_omit=mirror_half_rate`, mirror 1.0-1.2 ms against 2.6-3.4. In the
    dumped bumper frame the mirror's 182 draws were mostly the track (the rivals ahead), so fewer
    mirror cars only helps with cars behind. `fh1_msaa_single_sample = true` is not a cut on the
    reference: twice the load to the race took about 270 s against 90 (0.4 frames a second in
    the loading screens). No config-only mirror cut found. With a game hook (NRO) the mirror at
    a quarter rate in the bumper, hood and chase views would save about half its cost (0.3-1.5
    ms by spot).
  - Per-draw GPU cost: over 60 race windows (runs 103-108) the mirror fits 0.35 ms + 4.6 us a
    draw + 3.9 us per 1000 vertices (rms 0.05 ms), about 2100 GPU cycles a draw at 460 MHz. A
    rendering never spans submissions, so it is GPU time. NVK (Switch Mesa) has no per-draw WFI
    or cache invalidation. Dynamic UBOs become bound cbufs (`NVK_CBUF_TYPE_DYNAMIC_UBO`).
    `vulkan_command_census` (new, `deferred_command_buffer.cpp`, off) counts the replayed
    commands per draw. Laptop ANV race, 4 x 20000 draws: BindDescriptorSets 0.77-0.83 (the
    constants set, its dynamic offsets changed on 0.72-0.77 of all draws, the set handle on
    0.37-0.39), BindIndexBuffer 0.71-0.79, PushTextureDescriptorSet 0.47-0.51, BindPipeline
    0.47-0.51, SetViewport/SetScissor 0.20-0.28, ClearAttachments 0.17-0.24, WriteTimestamp
    0.28-0.36 (the GPU profile's own bottom-of-pipe timestamps), push constants 2-3 bytes.
    `gpu_constant_census`: per draw the system constants are uploaded 0.95-0.99 times (520
    bytes), fetch 0.87-0.90 (768), float vertex 0.56-0.73, float pixel 0.67-0.69, with 0-0.5 %
    identical to the previous upload (float vertex 3.5-8 %): about 2 KB of new constants a draw,
    so skipping repeated uploads would save nothing. Splitting the 4.6 us needs the console:
    `fh1_debug_tiny_draws` (state and launch only), `fh1_debug_skip_draw_calls` (no per-draw GPU
    work), `fh1_debug_keep_constant_binds` (offsets not rebound: the cost of the constant churn).
  - Hood view (parked 2026-12-04, stability first): laptop ANV, same spot, the hood view costs
    5.5 ms more than the bumper view (passes 20.5-21.0 against 15.2-15.4 ms), almost all in the
    scene pass (13.5-13.9 against 8.5-8.7). There is no separate reflection target: the hood
    shows a sharp mirrored copy of the roadside (`out/ref-gpu/hood/150.png`), i.e. a planar
    reflection drawn into the scene target itself (+108 depth-tested and +51 untested draws a
    frame on `960/1x/b0/f12`), plus the player's car body only drawn in that view (VS
    `42CB1356564CF9FA`, PS `5FE934B3878F2660` 5624 indices, `C6A382D1784CEFCA`,
    `71C34CF563C167CA`: 4 shadow taps, 2 reflection cubes). Untested lead: the race scenario's
    `CarShader` (Media/RenderScenarios; the game's 16-car races use `shaders_16car`, whose file
    names reflections about 40 % less often than `shaders_v16`). A reference run with a game root
    whose `1-Car_Race.xml` sets it was started and stopped before a result. Where it stopped:
    `tools/fm4-linux-cams.sh` (now `GAME_ROOT=`), frame dumps in `out/ref-gpu/hood/`.
  - Also parked: the constant churn (console runs A `fh1_debug_tiny_draws`, B
    `fh1_debug_skip_draw_calls`, C `fh1_debug_keep_constant_binds` still to run) and the
    hand-written override of the final post shader `E97AA211B556A9B3`.
  - `vulkan_texture_max_size` (64 on the console) makes textures vanish: `GetTextureLevelsToSkip`
    drops top levels by the longer side, and the load refuses when that passes the first packed
    mip level, counted by the shorter side (`skipped_levels > packed_level`, texture_cache.cpp),
    then retries forever without writing the image. Every mipmapped texture with packed mips,
    aspect over 4:1 and a long side over 64 stays unloaded (black on the laptop's ANV, old memory
    possible on NVK). Race frames (Bernese Alps): 13 of 740 capped textures (2048x256 DXT1,
    1024x128 and 2048x128 and 256x32 DXT5, 512x64 DXT1). Reference with the console's cap and
    limits: black road surface and missing pit-board digits in every view
    (`out/ref-gpu/compare-both-cap64.jpg`). A cap of 256 avoids all 13 seen, 128 not. The texture
    cache writes no guest memory, so it has no guest-visible data effect. The cache limits only
    add watch/unwatch churn. Fits the white grass sprites of `out/console-lap1`.
    Fix in `GetTextureLevelsToSkip`: never skip into the packed tail (skip <= packed level - 1.
    Starting the host image at the tail's first level still left the road black). Server
    lavapipe reference (`out/ref-gpu/srv-*`, `srv-texture-compare.jpg`, `srv-capfix2-compare.jpg`):
    the cache limits 64/128 alone keep the road (textures 96 MB against 139). Cap 64 with either
    clamp brings back the pit-board digits but the road surface stays black (textures 60-67 MB).
    That second cap failure is not found yet: keep `vulkan_texture_max_size = 0` on the console.
  - Mirror (`fm4_mirror`, new, default true; `src/mirror.cpp`): Rev 1 only, a midasm hook in
    `.local/generated/rev1/analysis/main-xex.toml` ("mirror hooks") like the frame_wait and
    present_wait hooks, not in the 1.0 canonical tables: it needs a 1.0 mapping before any
    upstreaming. The scene renderer sub_822ED820 keeps the
    view camera's "wants a mirror" answer (camera vtable +24 and +44) in r20. It gates the mirror
    setup (822EDD2C), the per-view mirror render (822EDFA8: renderer vtable +236 and the view's
    mirror byte at (renderer+4)+8168+view, likely what the HUD inset tests) and the step after the
    views (sub_82387728). The hook at 822ED9CC clears the answer before `clrlwi. r11,r11,24`, so
    with `fm4_mirror = false` the frame takes the game's branches for a camera without a mirror.
    The game's HalfRateMirror (control 31) accessor is sub_826D4118, MaxCarsInMirror (30)
    sub_8291BD60, CollidablesInMirror (18) sub_822EE280.
  - Ghost race HUD at 960x540 (copies of place, laps and lap times, large and cut): the race
    HUD (138 draws, format c10) is drawn at surface pitch 1280 at EDRAM base 0 over the frame
    drawn at pitch 960, and the frame resolve reads it at pitch 960 (server reference frame dump,
    `out/ref-gpu/hud/cad960-dump`). `ApplyRenderSize` shrank only the one-tile row's tile. The
    row's frame size stayed 1280x720, and the frame-size target sets the HUD draws into kept
    pitch 1280. Fix: store the size into the row's frame width and height too (the matched row
    starts at the width word: `row + 0`, `row + 4`). Server reference with it (Cadillac quick race,
    `out/ref-gpu/hud/fix-race`, `hud-fix-race-full.jpg`): the HUD is clean in every view and the
    rev counter shows; mixed-pitch (1280/960) transfers fell from five pairs in every race window
    (HUD pairs `0/12/1x/c2 <-> 0/16/1x/c2`, `408/12/1x/d1 -> 0/16/1x/c2`; 64k tile passes a window,
    all transfers 102k -> 51k) to only the bloom chain's `0/16/1x/c3 -> 0/12/1x/c2` in 2 of 53
    windows (the post chain's own 1280-based targets; the console skip list drops it). Car select
    and the menus look right. The thumbnail and save were not exercised.
  - Career menu at 960x540, 460.8 MHz (console logs `out/console-menu-prof*/`, NRO b5b40d3d/a4e7fb9f):
    7.0 fps, CPU fence waits 941 ms/s, so about 143 ms of GPU per presented frame, of which the
    executor's frame span (first timed work to the frame end) holds 75-84 ms: about 60 ms run
    before a frame's first timed work (between frames) and are not measured yet. Inside the span
    (132, window 01:40:35, 83.7 ms): scene `408/12/1x/d1+0/12/1x/c3` 39.0 (5.6 renderings), post
    `0/12/1x/c2` 15.0 (depth of field on the close-ups), the car shadow map chain about 14 (the
    "second car render" `520/4x/b832/f4` is the 512x512 16_16 variance map at 4x: pass 1.7,
    blur `0/7/1x/c4` 4.9, transfers `T 0/13/4x/d0=0/7/1x/c4`, `T 0/7/1x/c4=0/7/1x/c0`,
    `T 0/4/1x/d0=0/13/4x/d0` 1.9 + 1.9 + 1.7, reloads `L ... f25 512x512` 1.9), the reflection cube
    about 5.5 (six `0/7/1x/c0` 512x512 faces 2.7, their reloads `L ... f6 512x512` x6 2.2, resolves
    0.6), other transfers and resolves. The cube faces and the f25 map are resolved to memory and
    reloaded every frame: direct resolves skip cube faces and 16_16. The lavapipe reference shows
    neither the depth of field nor console timing (its 4x pass is 23 % of the frame), so menu
    timing has to come from the console.
    Correction (server trace, 2026-12-05): the `L ... f6 512x512` x6 is not the cube but a 2D
    8_8_8_8 512x512 texture with 4 mips. The game resolves level 0 and each mip (256..32) into
    it, and each mip resolve made it reload. The real cube (512x512, 9 mips) is resolved rarely.
    `fh1_resolve_to_mips_cubes_16_16` (off by default, restart) writes resolves directly into
    mip levels before the packed tail, cube faces (a layer each) and 16_16 textures (pack 6):
    on the lavapipe menu reference `texture_reloads` 5.1 -> 0.0 ms, no `L ... f6/f25 512x512`
    left, the picture the same (out/ref-gpu/menu-ab/). A mip resolve needs current mips and
    completes only them. A level 0 one only the base.
    `fh1_profile_between_frames` (off by default, restart): query 0 of the next frame is written
    at GpuEndFrame, so `frame` spans the whole frame and `between` is the GPU time from the
    previous frame's end to the first timed work, including present and any GPU idle.
  - Cause found (RTX reference, 2026-12-05): any render height under 512 breaks it (960x450,
    880x496 broken; 960x512, 960x520, 800x540 right). Width does not matter. The patched
    tiling row's tile rectangle (`row + 36/+40` in ApplyRenderSize) clips the showroom's 512x512
    reflection cube faces to the frame height, so their lower rows are never drawn and the car
    reflects undefined memory (black/pink on NVIDIA, white on the console). The row frame size
    (`row`/`row + 4`) is not involved. Fix: tile height `max(height, 512)`. At 800x450 the car,
    the main menu and the pre-race screens are right, the scene's EDRAM depth base moves from
    290 to 320 (a 512-row tile).
  - Open bug: at `fm4_render_size = 800x450` the career-menu car is a glowing white blob with pink
    highlights while the background is right (console, NRO a4e7fb9f with the HUD row-size fix,
    `out/console-newsave/shot800.jpg`). Suspects: something sized for 960x544 in the resolve
    registry or clamp (450 aligns to 456), or the car lighting/exposure inputs (32x32 luminance,
    reflection or lighting capture read in a 1280 layout). 960x540 stays the console size.
  - Menu cuts (src/menu_cuts.cpp, its own TOML block; both off by default, applied at the next
    scene change, races keep the game's). A resolve dump of a career-menu frame (reference,
    `out/ref-gpu/menu-dump/`) shows that the per-frame "0/7/1x/c0 512x512" renderings are not
    reflection cube faces but the car's silhouette from several directions (the grey/ground
    shadow map, 512 with mips 256..32 in the showroom-type scenes, 256 in races). The showroom's
    512 cube is resolved only at a scene change, so there is no per-frame cube cost to cut.
    `fm4_menu_shadow_1x` creates the shadow pass's surfaces at 1x outside races (hook 82961038),
    which drops the 4x variance pass and its 4x transfers. `fm4_menu_ground_shadow_256` sets
    the grey map to 256 outside races (hook 828DF74C). Reference: both apply in menus ("race
    false") and not in the race ("race true", MSAA mode 2). Matched before/after frames show
    the same car, shadow and reflections (`out/ref-gpu/menu-cuts/cuts-matched.jpg`).
  - GPU clock on the console (a5f5d3c5, `out/console-a5f5d3c5/`): NVK reports timestampPeriod 1
    ns, but the Switch GPU's timestamps tick at 625/384 ns (the system's own conversion), so every
    GPU time logged on the console so far reads 1.63x too short: the submit timeline covers
    6.1-6.2 s of timestamps per 10 s window at busy 998 ms/s (0.61 = 384/625). Fixed in
    vulkan_device.cpp for REX_PLATFORM_SWITCH (NRO 5dbaf6af). Nothing is untimed: the menu GPU
    is 100 % busy. Career menu with the cuts (B), real ms per frame: frame 95 (10.3 fps), main
    scene `408/12/1x/d1+0/12/1x/c3` 57.6, variance blur `0/7/1x/c4` 8.2, transfers 10.2,
    resolves 4.9, post `0/12/1x/c2` 3.5. Race bumper: 21.6 logged = 35 ms real (28 fps).
  - `fm4_menu_shadow_256` (menu_cuts.cpp, hooks 828DF740 and 82950C48): the car's variance map
    and the shadow pass at 256 outside races (the game's small-shadow-map size). Both setups must
    change together, the map alone draws a dark block on the ground. RTX reference: same picture
    (RMSE 0.002-0.006 against the uncut run at the same camera), the whole shadow chain at 256.
  - Menu-only render size (`fm4_menu_render_size`, game_hooks.cpp patch in the private
    notes `menu-render-size-game_hooks.diff`; SDK `resolve_frame_width2/height2`): row 3 of the
    tiling table (1280x720 with one 1120x584 2x tile, named by no scenario file) becomes a copy of
    the one-tile row at the menu size (tile height at least 512, the cube faces), and the
    showroom group's files select it. Races keep row 2 (`fm4_render_size`), thumbnails the game's
    own rows. The frame registry tells the two sizes apart by surface pitch (their widths must
    differ by a tile, 80 pixels). RTX reference, menu 800x450 + race 960x540: menus, car select,
    pre-race, the career-menu car and the race (HUD, chase, cockpit) right.
  - `fm4_menu_car_lod` 1-4 all remove the showroom car (only LOD0 is loaded there), so that
    option measures the car's whole cost, not a lower LOD.
  - Career menu on the console, real ms (5dbaf6af, `out/console-5dbaf6af/RESULT.md`): B2 (all
    menu cuts) 84 ms, 12.0 fps. Without the car (C) 38 ms, 25.7 fps. At 800x450 (D) 71 ms, 13.7
    fps. The main pass is 57 ms, of which the car is about 42 ms and only about 8 % of it scales
    with pixels. RTX counters: the car is 192 draws / 256k indices a frame in the main pass (own
    target f12), the same car in the shadow pass (139 draws, 226k, trivial shader) costs 1.7 ms,
    so the car's main-pass shaders are the cost (17 pixel shaders of its own, the largest
    134B2725B75271DC: 265 ucode lines, 17 fetches). Next: per-shader console timing
    (`fh1_native_gpu_profile_draws`, label with the VS hash). The fm4_menu_render_size route
    and race -> menu return checked on the RTX reference.
  - Pre-race at the menu size: the scenario push applies the file's UI tiling to the device after
    `Fm4ScenarioPush`, and the pre-race and replay files set none, so they took the races' row.
    `SetMenuUiTiling` (game_hooks.cpp) sets the override layer's UI tiling to the menu row while a
    showroom-group file is pushed (not for a thumbnail) and clears it for any other push. RTX:
    the pre-race renders at 800x450 (surfaces `320/10`, car and menu right), the race at 960x540,
    the menus after it at 800x450 (NRO f7d6150e).
  - Per-shader menu probe (f7d6150e, `out/console-f7d6150e/RESULT.md`): the rendering spans contain
    the labeled draws (labels sum to ~94 % of them). Top pair `P 134B2725B75271DC V
    5C8D739C61E85EC7` (the car body paint), 12.4-15.4 ms over 8 draws, varying with the view: the
    pixel shader (265 ucode lines, 17 fetches, ~7200 SPIR-V instructions, ~300 blocks) is the cost.
    The VS is ~60 ALU with one cube fetch per vertex. Another car shader set for the menus
    (CarShader shaders_16car or shaders in the UI files, RTX test): the car never loads, not viable.
  - Cockpit (458c5a25, 54.5 ms, 18.2 fps against 33 ms bumper): main pass 28.1 against 14.0 (the
    interior close-up with the same car shaders. Few extra draws or vertices), the 4x car shadow
    chain about 9.5 ms (drawn only in the cockpit under the 16-car cuts). `paint` 11 -> 250 ms/s
    inside the window is not a cost: fps (18.2) and the executor frame (54.6) stay the same.
    `fm4_race_shadow_1x` / `fm4_race_shadow_256` (menu_cuts.cpp, NRO 2a3b69d0): the race's car
    shadow chain at 1x and 256 (RTX cockpit: same interior shading, chain at `0/4/1x`).
  - 800x450 races paid a depth copy `T 320/10/1x/d1=290/10/1x/d1` (4-9 ms each, 1-2 a frame on
    the console, 2a3b69d0 E2): the 512-row tile floor (white-car fix) made the game's tile-size
    target sets (depth at 320 tiles) and frame-size sets (290) disagree. The floor now applies only
    to the menus' own row 3, which they use whenever a size is set and showroom MSAA is off (the
    menu size, or the race size when fm4_menu_render_size is empty). The race row's tile is its
    frame height. RTX at 800x450: no 320<->290 transfer in 122 race windows, race on `290/10`,
    menus on `320/10` (their small 0.4 ms copy stays), car right (NRO 43eba58f).
  - 800x450 bumper at 29.1 fps (43eba58f, E3) against 30.0 at 960x540 (E1): the bumper main pass
    is draw-bound (13.7 against 13.9 ms), and E3 has a new color/depth copy pair
    `T 0/10/1x/c2=290/10/1x/d1` and back (~1 ms a frame), which E1 and E2 lack. Cause (RTX claim
    trace): a race pass draws into the post target c2 with its scissor and viewport at row 498
    (placed for the full frame), so the executor claimed c2's EDRAM down to row 498, over the
    depth at 290 tiles (row 464). At 960x540 the depth starts at row 544, in E2 at 512.
    `fh1_clamp_frame_claims` (default on, executor) limits claims of 1x surfaces of the frame's
    pitch to the frame's height (aligned to 16): no c2<->290 copy left in 122 race windows,
    pictures the same (NRO 1c8c0e47). Race files' UI tiling is pinned to the menus' former value
    (game_hooks.cpp), which keeps the races' frame-size targets on the race row.
  - Menu aspect (user report, Ferrari in the garage): the 512-row tile floor made the game draw
    the menus' 3D scene into an 800x512 viewport shown as 800x450 (car larger, lower, the UI bar
    cut off. RMSE 0.22-0.25 against native in the garage). The tile now equals the frame on every
    row, and Fm4ReflectionCubeSetup gives the showroom cube 256 faces when its 512 ones would be
    taller than the showroom scenes' frame (the white-car cause). RTX, same garage camera scaled
    to 1280x720: menu 800x450 best fit against native at scale 1.000/1.000, +-0.5 % already worse
    (RMSE 0.028 against 0.024 for 960x540 against native). The 512 shadow maps are not clipped;
    pre-race at 800x450 also fits 1.000. Race HUD at 960x540 matches native. NRO 7b853d1d.
  - RTX 3070 locked at 210/405 MHz (P8) as a console predictor (calibration, 2026-12-05; RTX runs
    alone on the GPU: career menu 08:31-08:35, race 08:36-08:43; console-equivalent options of
    `out/fm4_static_recomp-E1-960.toml`, 960x540, per-draw profile on. Console: 5dbaf6af B2 menu
    960, f7d6150e menu pairs at 800x450, 2a3b69d0 E1 bumper/cockpit 960). The RTX still holds 30
    fps everywhere (GPU busy 11-18 %), so its "frame" is the vblank period: its frame column is
    GPU busy per frame. console/RTX ratios:

    | entry | menu | bumper | cockpit |
    |---|---|---|---|
    | frame (console) / GPU busy (RTX) | 22.3 | 5.5 | 11.6 |
    | transfers (sum) | 10.4 | 14.1 | 13.0 |
    | resolves (sum) | 2.3 | 2.4 | 2.7 |
    | main pass 408/12 c3 | 12.2 | 2.6 | 4.8 |
    | post 0/12 c2 | 7.8 | 5.6 | 5.5 |
    | 0/12 c3 (full-screen) | 2.0 | 2.0 | 2.0 |
    | R 0/12 c3 960x544 | 2.7 | 3.0 | 3.1 |
    | single transfers | 7-24 | 25-30 | 11-86 |
    | P 134B2725 V 5C8D739C (console at 800x450) | 7.7 | - | - |
    | other menu pairs (console at 800x450) | 4.6-65 | - | - |

    Verdict: resolves and simple full-screen passes keep a stable factor (about 2-3, a
    bandwidth-like ratio), so the locked RTX predicts them. The main pass and the shader pairs do
    not (2.6-12x for the main pass across scenes, 4.6-65x across pairs): the console's cost is in
    how NAK compiles each shader for Maxwell, which the RTX's driver does not share, so the RTX
    cannot rank shader costs. Single transfers are too short on the RTX (0.02-0.1 ms) to time.
    210/405 is the lowest lock; 810 MHz memory would only widen the gap. Use the locked RTX for
    behaviour, pictures and bandwidth-type passes, the console for shader cost.
  - Mirror inset with `fm4_mirror = false` (open): the HUD still draws the rear-view inset from a
    texture the skipped mirror pass never writes (black at full clocks, white/black blocks when
    throttled: undefined memory, a real render artifact). Ruled out as its gate (RTX probes,
    since removed): the renderer's per-view mirror byte (getter sub_828E5630, only caller
    822EE02C in the renderer), the mirror setup's no-mirror branch (forcing sub_822B8658 to 0 at
    822EDD3C kept both the mirror render and the inset), the camera's "wants a mirror" answer at
    the other call sites 8237DA30, 822C1750, 822F914C (forced false: inset still drawn), and
    sub_82387728 (skipped with fm4_mirror = false, inset still drawn). Likely gate: the profile's
    HUD property `Mirror` (ProfileSchema/ForzaProfile.sch, Int32, default 1; the HUD screen's
    MIRROR option). Scripted toggling of that option on the reference was unreliable (UP does not
    move in the HUD options list. RIGHT presses were not reliably applied), so not verified yet.
  - Backlog: the cockpit view stays very slow in races with `fm4_mirror = false` (bb109aac, user).
    Run 64's notes: the cockpit shadow map (512x512 16_16 at 4x, its depth and transfers, about
    5 ms) and the scene split into 36 renderings instead of 12 (11.9 against 5.5 ms). Next:
    a cockpit race on the console with the profile. Levers: the cockpit shadow at 1x (reusing
    `fm4_menu_shadow_1x`'s hook, race-only in the cockpit view), and why the scene splits
    (barriers, or surfaces sharing EDRAM).
  - Tools on the server (`upstream/`): `scan.py`, `pairs.py` (find size fields in the running
    game), `poke.py`, `poke0.py`, `pokew.py`, `pokef.py` (rewrite them at run time or at start),
    `flip.py`, `watch.gdb`, `sizeexp.py` (points code immediates at globals in the generated
    code. `restore` puts it back, then `touch` the files). Screenshots: `out/ref-ab/poke*.png`,
    `rs*.png`. A code hook needs a `[[midasm_hook]]` in `config/rexglue/analysis/main-xex.toml`,
    whose addresses are for the 1.0 image and go through `releases/rev1.toml`.
- `fm4_race_cost_cuts` (new, off by default): the game's own 16-car-race cuts in every race
  (mirror at half rate with 6 cars, bloom on alternate frames, no reflection cube updates, no
  crowds), through the existing scenario override layer.
- `vulkan_pipeline_prewarm_background = true` (pipelines built behind the running game) ended
  in an Atmosphère panic 26 s after start on the console, with no report: off again.
- Car shaders on NAK (Tegra X1): what our SPIR-V costs after NVK and NAK, measured on the host.
  - Tool, `tools/nak-shaderdb/`:
    - `reflect.py` writes a SPIR-V module's descriptor layout.
    - `nak_compile.c` loads `libvulkan_nouveau.so` directly (no loader) and compiles one shader as a
      `VK_EXT_shader_object` shader (no linking), with optional specialization constants.
    - It runs under the nouveau drm-shim with `NOUVEAU_CHIPSET=12b` (GM20B) and `NAK_DEBUG=print`.
      The end of the output has NAK's stats: instruction count, static cycles, GPRs, max warps per
      SM, spills.
  - The host Mesa is built from a copy of the Switch tree, `out/mesa-host-src` on the server
    (hard links; the shared `upstream/mesa-switch-src` is untouched). Script
    `out/mesa-host-nak2.sh`, run in `localhost/devkitpro-mesa-rust`. It installs libelf-dev in the
    throwaway container and fetches libdrm as a meson subproject.
  - The copy has three changes:
    - `vk_instance.c` includes `dlfcn.h` again;
    - `nouveau_context.c` gets `NOUVEAU_WS_CONTEXT_MAX_CLASSES`;
    - most important, `build_cbuf_map` uses the Switch build's rule (fragment UBOs in cbufs on SM53).
      Without it every constant becomes a bounds-checked global load, which the console does not do.
  - Run (server, `out/nak`):
    `podman run --rm -v $PWD/mesa-host-src:/m -v $PWD/nak:/n -v ~/fm4-switch/tools/nak-shaderdb:/t
    localhost/devkitpro-mesa-rust bash -c "apt-get install -y -qq libelf1; /n/run.sh shader.spv
    layout.txt [64=0 65=0 66=0 67=0]"`.
  - SPIR-V comes from the Linux reference with `--dump_shaders` (`out/dumprun.sh <name> <cvars>`,
    which takes a test save to the career menu).
  - Body paint PS `134B2725B75271DC` (instructions / static cycles / GPRs / warps per SM / spills to
    registers):

    | variant | instructions | static cycles | GPRs | warps/SM | spills to reg |
    |---|---|---|---|---|---|
    | defaults | 4299 | 130627 | 64 | 32 | 32 |
    | `spirv_fast_pixel_math` (the console config until now) | 4648 | 155619 | 64 | 32 | 32 |
    | + `spirv_specialize_texture_signs`, signs 0 | 2148 | 84512 | 56 | 36 | 3 |
    | `spirv_specialize_texture_signs` alone, signs 0 | **1785** | **58858** | 56 | 36 | 3 |

  - Waste found:
    - The sign switch per texture fetch. Without specialization each of the 17 fetches reads its
      signedness from a constant at run time: 47 OpSwitch and about 300 blocks.
    - Two samples per fetch: both the unsigned and the signed view are sampled, 34 `tex` against
      17.
    - With the signs as specialization constants NVK folds both: 69 blocks instead of 291, 17 `tex`.
  - `spirv_fast_pixel_math` hurts on NAK. The full Direct3D 9 rule (0 * x = 0) becomes NIR `fmulz`,
    which NAK emits as the Maxwell's own `FMUL.FMZ` (165 `fmul.dnz` in the best variant). The "fast"
    variant's NaN check adds a compare and a select per product.
  - What is left in the best variant: 425 moves, 103 selects, only 7 FFMA.
  - The other top car pixel shaders show the same pattern (`out/nakbatch.sh HASH...` on the server;
    `fast` = the old console setting, `spec` = the new default):

    | shader | fast: instr / cycles / GPRs / spills | spec: instr / cycles / GPRs / spills |
    |---|---|---|
    | `1F8A0299BFFB5109` | 2652 / 39365 / 56 / 10 | 1129 / 15146 / 40 / 0 |
    | `686D7EAF9644CA9D` | 3600 / 22798 / 80 / 42 | 1164 / 6884 / 64 / 2 |
    | `9C8D86C330784DD7` | 563 / 3496 / 32 / 0 | 313 / 2197 / 24 / 0 |
    | `E97AA211B556A9B3` | 1212 / 7850 / 24 / 2 | 471 / 3299 / 24 / 0 |

  - Why multiply-adds do not fuse (the FFMA.FMZ idea), and why it is not worth changing:
    - The translator decorates the fragment output `Invariant` (and, without fast math, every
      product NoContraction). Mesa's `nir_propagate_invariant` (in `vk_nir.c`) then marks every ALU
      op feeding the output `exact`, so `nir_opt_algebraic` fuses nothing. Mesa is right. There is
      no NIR/NAK fix to make.
    - So `spirv_fast_pixel_math` never gets its contraction on Vulkan: the output stays `Invariant`,
      and only the NaN check's cost remains.
    - Measured by stripping the decorations from the dumped SPIR-V
      (`tools/nak-shaderdb/strip_nocontraction.py in out 18 42`, server `out/naknoinv.sh`):
      default math without both decorations gives -1 to -7 % static cycles on the five shaders, but
      the paint and `686D7EAF9644CA9D` gain 8 GPRs (36 -> 32 and 32 -> 28 warps per SM).
      Fast math without `Invariant` stays worse than default math on all five (paint 1920 / 79815
      against 1785 / 58858). Not taken.
  - No spills to memory in any variant.
  - Change: FM4 built-in default `spirv_specialize_texture_signs = true` on Switch
    (`built_in_defaults.cpp`, `#if defined(__SWITCH__)`). The console config must drop its
    `spirv_fast_pixel_math = true` line, which overrides the default (false). The Linux reference
    with both settings shows the same paint in the career menu (`out/nak-check/A-vs-C.png`).
  - Cost: one pipeline per texture-sign combination. These are stored in the specialized pipeline
    storage beside the normal one, and a new combination compiles on first use.
    - Measured on the Linux reference with an empty pipeline storage (server `out/pipecount.sh`:
      Free Play, Cadillac, Festival Circuit, then 40 s of race): before the race load 236 pipelines
      without, 243 with. After 40 s of race 539 without, 592 with (+10 %).
- Cockpit view on NAK (GM20B): the top shader pairs and what specialization does to them.
  - Runs: Linux reference on :9 (server `out/cockpitrun.sh`, `out/cockpitall.sh`).
    - Config: console-like race config (960x540, race shadow cuts, mirror off,
      `fh1_native_gpu_profile_draws`), Free Play, Cadillac CTS-V, Festival.
    - Camera: three BACKs after the start (bumper -> cockpit), then 60 s.
    - Four runs, so every variant's SPIR-V is dumped: S (specialized signs), SF (S + fast pixel
      math), N (neither), F (fast only). SL = S + `spirv_implicit_lod_2d`.
  - NAK stats: server `out/ckbatch.sh`, results in `out/nak/ck`. Signs 0.
  - Tool fix: `reflect.py` now declares UBOs as `UNIFORM_BUFFER_DYNAMIC`, as the SDK's guest
    constants set is.
    - With plain UBOs, NVK on GM20B turned vertex shader constants into bounds-checked global
      loads: 8D05 counted 2917 instructions instead of 1072.
    - Pixel shaders were not affected, because of the Switch `fragment_cbufs` rule. The car
      shader numbers above stand.
  - NAK's "static cycles" weight each block by 10^log2(loop depth + 1) (`estimate_block_weight`).
    - Shaders that the translator wraps in a loop (its label dispatcher for programs with jumps,
      and others) show cycles about 10 times too high.
    - Compare cycles only between variants of one shader. Across shaders use instructions.
  - Interior or scene: per pair, the bumper window (race start to the camera switch) against the
    cockpit window of the same run (S). The RTX is clock-locked, so its ms are only a hint.
    - Scene pairs, also drawn in the bumper view: B85E (41 draws a frame in the bumper view, 20 in
      the cockpit. Car paint, like `134B`), 35C7/98BC, E97A, 6E34, 5E33.
    - Pairs that grow in the cockpit are the interior: 57B9 (29 -> 73 draws), 7BB5 (18 -> 57),
      A4A9 (4.9 -> 6.0, 0.034 -> 0.074 ms), D394 (13 -> 25), 21CE (4.7 -> 13.7), D5D4 (2.3 ->
      7.6), 35C7/CFC6 (0.8 -> 4.4), 89F0 (0.4 -> 1.0).

    | pair (P / V) | cockpit draws/frame | PS N | PS F | PS S | PS SF | VS |
    |---|---|---|---|---|---|---|
    | interior | | | | | | |
    | 57B9400F / ED90DA6E | 73 | 252 / 1773 | 274 / 1957 | 252 / 1773 | 274 / 1957 | 191 |
    | 7BB501A9 / 4BB74E41 | 57 | 141 / 1104 | 144 / 1123 | 141 / 1104 | 144 / 1123 | 179 |
    | D394AFDF / A6C9A194 | 25 | 406 / 2347 | 425 / 2510 | **183 / 1277** | 197 / 1548 | 274 |
    | 21CE6E59 / FD07D58A | 13.7 | 1338 / 7699 | 1451 / 8665 | **546 / 2492** (48 -> 56 GPRs) | 659 / 3569 | 477 |
    | D5D4B516 / 918AF017 | 7.6 | 1330 / 8279, 10 spills | 1446 / 9348 | **587 / 3795**, 0 spills | 703 / 4825 | 411-524 |
    | A4A965C1 / 1E6883FC | 6.0 | 212 / 1568 (early hint: 100) | same | same | same | 130-231 |
    | 35C7F835 / CFC6B72E | 4.4 | 801 / 4450 | 892 / 5114 | **410 / 2443** | 501 / 3114 | 412 |
    | 89F06E34 / 7EA2153B | 1.0 | 1125 / 50139 (loop) | 1265 | **589 / 26029** | 739 | 677 |
    | scene | | | | | | |
    | B85EF047 / 8D05A46C | 20 | 4080, 72 GPRs, 31 spills | 4421 | **1699**, 64 GPRs, 0 spills | 2040 | 1072 |
    | 35C7F835 / 98BCD906 | 86 | 801 | 892 | **410** (40 -> 32 GPRs) | 501 | 412 |
    | 6E34 / E97A / 5E33 | 66 / 1 / 13 | 554 / 1138 / 1256 | 634 / 1212 / 1373 | **334 / 471 / 573** | 414 / 545 / 690 | 377 / 381 / 404 |

    (pixel shader instructions / static cycles; first dumped modification; 64 GPRs = 32 warps
    per SM, 56 = 36, 40-48 = 48-40, 24-32 = 64)
  - Every textured pixel shader halves with S, interior or not. Fast math is worse than default
    math on every one. Vertex shaders do not change (no texture fetches), except E97A's 50FD.
  - The interior's biggest pairs by draw count, 57B9, 7BB5 and A4A9, have no texture fetch, so
    specialization leaves them unchanged.
    - 57B9 has about 20 Xenos ALU instructions, yet compiles to 252 NAK instructions.
    - The rest is the translator's run-time render-state code, read from system constants:
      - the alpha test function (`ubitfield_extract` bits 16-18, compare chain, `demote_if`);
      - an alpha-to-coverage branch;
      - the piecewise-linear gamma output conversion (flag 0x80000, 16 `fge` + 26 `bcsel`).
    - The translator already drops part of this when the pixel modification has
      `depth_stencil_mode = kEarlyHint` (bit 46 of the modification, set when alpha test and
      alpha to coverage are off): A4A9 212 -> 100, 35C7 410 -> 341, 6E34 334 -> 271 instructions.
    - 57B9 and 7BB5 were only dumped without that hint, so their draws run the dynamic paths.
  - B85E (scene; 17 fetches, 4 jumps on bool constants b128-b134 and 6 `cexec`) runs inside the
    translator's label dispatcher, a `loop { switch (pc) }` that NIR may not unroll.
    - 15 of its 17 fetches are `txd`: explicit gradients, plus 40 `shfl.bfly` and 40 `fswzadd`
      for the derivatives.
    - `spirv_implicit_lod_2d` (SL, measured on the first eight pairs) gives -16 % instructions on
      B85E, -19 % on 5E33, -10 % on 35C7 and -5 to -6 % on 6E34 and E97A. Cycles rise on 5E33,
      6E34 and one 35C7 modification.
  - Next levers, in order of reach:
    1. Extend the pixel modification, or specialization constants, with the output render state:
       the alpha test function, alpha to coverage, and gamma conversion per render target.
       - Then draws without the early hint also lose the dynamic paths. This is what is left in
         the interior's untextured shaders.
       - Size it first: count the cockpit draws per modification, and see whether 57B9 and 7BB5
         really run alpha test.
    2. Specialize bool constants for programs whose jumps depend only on them, and structure the
       forward jumps, so the dispatcher loop goes away. Few interior shaders have jumps (89F0:
       1); B85E's jump ranges overlap ([3, 9) and [8, 22)).
    3. `spirv_implicit_lod_2d` (existing cvar): a small gain. It risks wrong mips at level
       transitions, as on Turnip for fetches not all quad pixels run.
  - Console outliers (7b853d1d S-nofast, per-draw ms against the clock-locked RTX, from
    the resolution work):
    - Menu: 9C8D/7B8B 3.56 ms, 56x. 46EE/918A 1.27 ms, 187x. 1F8A/C897 1.77 ms, 10.7x.
    - Cockpit: D5D4/918A 8x. 35C7/98BC 11x. 3279/4EE5 1.56 ms, 7.9x.
    - Note: `out/shader-dump` has no specialization constants (Linux default off), so it is not
      S-nofast. The S numbers below come from `run-ck-S` and `run-dumpC`.

    | pixel shader | S: instr / GPRs / warps / spills | fetches (all `txd`) | vertex shader |
    |---|---|---|---|
    | 9C8D | 313 / 24 / 64 / 0 | 1 | 7B8B 757 / 32 GPRs |
    | 46EE (= D5D4's program) | 587 / 40 / 48 / 0 | 6 (4 from fetch constant 13, offsets +-0.5) | 918A 411-524 / 24 GPRs |
    | 1F8A | 1129 / 40 / 48 / 0 | 9 | C897 596 / 24 GPRs |
    | 3279 | 700 / 56 / 36 / 0 | 7 | 4EE5 590 / 24-32 GPRs |
    | 35C7 | 410 / 32 / 64 / 0 | 2 | 98BC 412 / 24 GPRs |

    - None is large, spills, or has low occupancy, so the code alone cannot explain 56-187x.
      Look at what the code cannot show: draw area and sample count, the fetched texture's
      format and layout, and the render target format and blending.
    - 9C8D is 9 Xenos ALU instructions and one fetch. In its 321 NIR lines, about 170 are the
      run-time render state (alpha test about 45, alpha to coverage about 70, gamma about 57),
      and about 70 decode the fetch constant and build the gradients. Lever 1 above would about
      halve it.
  - **The outliers shade hidden pixels: late depth, and no ZCULL in renderings that load depth**
    (2026-12-05).
    - Method: a private diagnostic on the Linux reference, display :7, with the S-nofast options
      at 960x540. It ran a census of samples by shader pair (occlusion query per draw) and logged
      each draw state once.
      - It ran with the depth test (visible samples) and without (`fh1_visibility_census_no_depth`:
        rasterized samples).
      - Scenes:
        - the garage menu: Career home with the rotating car, user dir from `run-cal-menu`;
        - a race window with the interior visible: a fresh profile's first race, with the car and
          camera not confirmed against the console's Free Play cockpit route.
      - Logs: `out/run-pairs-{menu,menu-nd,race,race-nd}/game.log` on the server. The patch is
        `pair-census.patch` in the private notes. It is not in the shared tree.
    - Five of the six pairs are `z-write-late`. They write depth while the pixel shader can kill
      (alpha test, or alpha to coverage for 9C8D), so NVK runs the depth test after the shader and
      shades every rasterized pixel, hidden or not. 35C7/98BC tests depth early.

      | pair | scene | draws | rasterized / visible samples a frame | state | console ms (S-nofast) | hidden share | ceiling of the cut |
      |---|---|---|---|---|---|---|---|
      | 9C8D/7B8B | garage | 19 | 195k / 11k (up to 600k rasterized) | alpha to coverage at 1x, no blend | 1.2-8.0 | 94 % | 1.1-7.5 ms |
      | 46EE/918A | garage | 7 | 97k / 0 | alpha test GEQUAL, blend, BC3 + 16_16 | 1.0-1.8 | 100 % | 1.0-1.8 ms |
      | 1F8A/C897 | garage | 7 | 87k / 10k | alpha test, blend, 9 fetches | 0.6-3.2 | 89 % | 0.5-2.8 ms |
      | D5D4/918A | interior | 5-7 | 112k / 37k | as 46EE | 1.30 | 68 % | 0.9 ms |
      | 3279/4EE5 | interior | 5 | 161k / 112k | alpha test, blend, 8 fetches | 1.56 | 30 % | 0.5 ms |
      | 35C7/98BC | interior | 106 | 178k / 39k | early depth, no kill | 1.22 | - | none |

      - The ceiling is console ms × hidden share.
      - The census does not count pixels that the shader kills, although they are shaded, so the
        shares are approximate.
    - Per pair:
      - 46EE: shaded but never visible in the garage. It is the most extreme case.
      - 9C8D and 1F8A: mostly hidden in the garage.
      - D5D4: two thirds hidden in the interior.
      - 3279: only 30 % hidden. It is mostly an ordinary costly shader.
      - 35C7: 106 small draws at about 11 us each. The cost is the draw count, and maybe part of
        it is the per-draw profiling.
    - Console ns per rasterized sample: 46EE 13.9 (1.35 ms / 97k), D5D4 11.6, 3279 9.7. With 587-700
      NAK instructions that is about 2x the ALU bound at 256 lanes, if the console ran at 460.8 MHz
      (assumed). So the shaders run as compiled, and the area they shade decides their cost.
    - The RTX ratios (8-187x) fit this explanation, but the RTX was never measured for it. Its
      driver presumably rejects hidden tiles before shading (ZCULL). That is inferred.
    - Fully hidden pairs in the garage (0 visible samples): 46EE/918A, BA3F/918A, 48AB/4EE5,
      08E3/C897 and E42B/C897. 918A, 4EE5 and C897 are the interior and body vertex shaders: these
      are the car's interior and inner body, drawn behind the closed body.
    - Hidden late-depth samples a frame over all pairs (rasterized minus visible):
      - garage: about 705k, 1.35 screens at 960x540;
      - interior window: about 599k.
    - ZCULL on the Switch:
      - The NVK port enables it when the GPU reports Z-cull info: `nouveau_horizon_device.c` sets
        `has_zcull_info` from `nvGpuGetZcullInfo`, and `nvkmd_switch_dev.c` sets up the context.
      - It uses it in a rendering only with a saved plane or, on Switch, a transient plane when the
        rendering clears depth at its start (`nvk_cmd_draw.c`).
      - The executor's depth surfaces carry `TRANSFER_DST`, so they never get a saved plane. This
        is for the untile copy within the surface and the copy into a grown surface;
        `fh1_native_executor.cpp`, surface creation.
      - So a rendering that loads depth runs without ZCULL. The executor uses a clear load op only
        when a pending clear covers the whole surface.
      - Checked: every main-scene draw in the garage runs in a rendering that loads depth
        (`run-pairs-menu-dl`, the draw-state log with the rendering's depth load op: 278 states
        `dl=L` at 960, none `dl=C`). This includes 9C8D, 46EE, 1F8A, BA3F, 48AB, 08E3, E42B and
        134B, so none of them has ZCULL. The race (`run-pairs-race-dl`) is the same: 2889
        states `dl=L` at 960 and none `dl=C`, including D5D4, 3279, BA3F, B1C2, C7B4 and 37AF.
      - The console logs do show NVK's stderr: "[nvk] ZCULL: NO plane for depth 1280x768:
        incompatible usages (TRANSFER_DST?)" and the same for other sizes. No console log has a
        "plane of" line.
    - Cut 1 (the lever, driver + SDK): ZCULL for renderings that load depth.
      - Either a transient plane that starts as "cull nothing" for the rendering's depth function,
        so draws are culled against depth written earlier in the same rendering;
      - or a saved plane kept across renderings. That needs NVK to invalidate it on the two copy
        writes above, or the executor to drop `TRANSFER_DST` from depth surfaces.
      - Ceiling: garage heavy windows -11 to -12 ms from 9C8D, 46EE and 1F8A alone. Interior -1.4 ms
        from D5D4 and 3279, more from the other hidden interior pairs (BA3F, 7BB5, B1C2, C7B4:
        about 300k samples).
      - Tile granularity keeps part of the hidden work; 60-80 % of the ceiling is the realistic
        range.
      - Not verifiable now: the console is closed to uploads, and the RTX already culls.
    - Goal verdict: not reached by these pairs alone.
      - Garage heavy windows (57-59 ms) would come to about 49-52 ms at 60-80 % of the ceiling, at
        the edge of 20 fps.
      - The cockpit (about 40 ms) would come to about 38.5-39 ms from these pairs, plus whatever the
        rest of its 599k hidden samples give.
    - Cut 2 (config only, a separate effect, not the outlier cause): `anisotropic_override`.
      - The Switch default 3 forces 4x anisotropic filtering plus trilinear on every mipmapped
        linear texture.
      - The logged fetch constants show that the game sets no anisotropy on scene textures (`an0`);
        it sets `an3`/`an5` only on the car paint and reflection textures.
      - `anisotropic_override = -1` gives the game's own filtering.
      - Effect on console ms is not measured: the RTX was not clock-locked and was shared.
    - Console tests to queue when uploads reopen (config only, no new NRO):
      - `anisotropic_override = -1`: menu and cockpit fps.
      - A ceiling measurement for the fully hidden draws: `fh1_visibility_census = 1` with
        `fh1_visibility_oracle_skip = true`. It renders wrong (one frame late), so it is for
        measuring only.
    - Cut 3 (showroom only, tried and not taken): skip the interior and inner-body draws that
      are hidden behind the closed body. Patches `cut3-hidden-draws-sdk.patch` and
      `cut3-hidden-draws-game.patch` in the private notes. Nothing in the shared tree.
      - The pairs are not 100 % hidden. "0 visible" above was rounded to thousands of samples.
        An occlusion probe found every one visible in some frames: 46EE 18-924 samples, BA3F
        187-413, 48AB 210-255, 08E3 2066-4072 (garage and pre-race fly-around).
      - Built: SDK cvars `gpu_hidden_draw_pairs`, `gpu_hidden_draw_pairs_active` and
        `gpu_hidden_draw_check_frames`. Game cvar `fm4_showroom_skip_hidden_interior`.
        - Decisions are per draw (pair, vertex count, index base). A draw is probed with an
          occlusion query every 8 frames and skipped only while its last probe passed no samples.
        - A draw seen visible once is drawn until the scene changes. The list is active only in
          showroom scenarios and off in races (log "Hidden draw pairs: off" at the race push.
          Checked with the autopilot).
      - Result on :7, census plus the backend's counters:
        - Garage, rotating Ford Ka: every one of its 15 draws became visible within about
          90 s, after which nothing is skipped.
        - Pre-race fly-around, CTS-V Coupe: 13 of 17 draws stayed hidden, about 11 draws a frame
          skipped.
        - Screenshots before and after match, including the interior through the windshield
          (`out/ref-gpu/cut3/cut3-gar.jpg` and `cut3-sr.jpg`; top row before, bottom row
          after).
      - Not taken:
        - The garage, where the menu time is spent, gains nothing once the car has turned.
        - The fly-around gains a few draws.
        - A hidden draw that turns visible between probes shows up to 7 frames late.
        - Each check frame splits the rendering once for the query reset, which on the console
          also restarts ZCULL.
  - **Cut 1 built: ZCULL for renderings that load depth** (NRO 04c86f25).
    - Where: NVK only, plus one SDK cvar. The executor is unchanged and its depth surfaces keep
      `TRANSFER_DST`, so the Linux reference renders exactly as before. The RTX cannot show the
      effect: its proprietary driver has its own ZCULL and never runs NVK.
      - NVK patch: `nvk-zcull-load.patch` in the private notes. It is built from a private copy
        of the Mesa source tree into a private copy of the Mesa SDK folder. The shared
        `mesa-switch-src` and `mesa-sdk` are untouched. The NRO script is `fm4-switch-build.sh`
        with `MESA` pointing at the private SDK folder.
      - SDK: cvar `nvk_zcull_load` (`src/ui/rex_app.cpp`, Switch only). After the config file
        loads, it sets `NVK_SWITCH_ZCULL_LOAD`, which NVK reads once.
    - Modes (`nvk_zcull_load` in the config; -1 or absent = NVK default 0):
      - 0: as before. ZCULL only in renderings that clear depth.
      - 1: a rendering that loads depth also uses ZCULL, starting from a conservative clear
        (`CLEAR_ZCULL_REGION` with `make_conservative`, the path NVK already took for resumed
        renderings). It culls against depth written earlier in the same rendering, not against
        loaded depth.
      - 2: also a saved plane for the executor's depth surfaces. The plane is kept between
        renderings by `STORE_ZCULL` at the end and `LOAD_ZCULL` at the next load, and is valid
        only while nothing else wrote the depth.
        - It goes stale on: any copy, blit, resolve or image clear into the image. A rendering
          that did not end with `STORE_ZCULL`. A transition from UNDEFINED. A memory bind.
        - A stale plane starts conservatively, as in mode 1.
        - This is the path with the full ceiling. `LOAD_ZCULL` / `STORE_ZCULL` have never run on
          the console before (no console log has a "ZCULL: plane of" line).
      - Depth clears inside a rendering: the executor clears depth with `vkCmdClearAttachments`
        inside renderings that load depth, about 2.8 times a frame in the garage (`clear_depth`
        11825 over 4200 frames, no `clear_load_op`). With ZCULL on, NVK now follows such a clear
        with the same conservative `CLEAR_ZCULL_REGION`, so stale bounds cannot cull this frame's
        geometry.
        - Copies that make the saved plane stale are rare: no untile copy and 5 grown surfaces
          over the garage run.
      - Default 0: the hardware path is untested, so the NRO changes nothing until the config
        opts in. Mode 1 is untested too: no 960 rendering ever cleared depth at its start
        (`dl=C` 0), so no ZCULL path has verifiably run at 960 on the console. The baseline's
        "clear N" count shows what ran at other sizes.
    - Console checks (when uploads reopen; config only on top of the current console config,
      with `fh1_native_gpu_profile_draws = true` for the per-pair ms):
      1. `nvk_zcull_load = 0`: the baseline.
         - Log: "[nvk] ZCULL for renderings that load depth: mode 0".
         - "[nvk] ZCULL renderings: ... load conservative 0, load saved 0".
         - The garage per-draw ms of 9C8D, 46EE and 1F8A as in S-nofast.
      2. `nvk_zcull_load = 1`.
         - Log: mode 1, and "load conservative" counting most depth renderings, with "off" near
           0 for the 960 scene.
         - Expected: some garage gain, from occluders drawn earlier in the same rendering. The
           size is unknown, because the census cannot tell which rendering an occluder is in.
         - Watch for missing geometry or flicker.
      3. `nvk_zcull_load = 2`.
         - Log: mode 2, "[nvk] ZCULL: plane of N bytes for depth 1280x768" (and other sizes)
           instead of "NO plane ... TRANSFER_DST", and "load saved" counting most depth
           renderings.
         - Expected, garage heavy windows (57-59 ms): 0 to -11 ms from 9C8D, 46EE and 1F8A.
           - The upper end needs ZCULL to learn from late-depth draws (shader can kill, depth
             written after the shader). The car body is such a draw: 134B is `z-write-late`, and
             about half of the visible depth-writing samples in the garage are late (349k of
             722k).
           - If GM20B updates ZCULL only from early-depth draws, the interior behind the body is
             not culled in any mode.
           - If it does learn from them, a realistic 60-80 % gives -7 to -9 ms, about 49-51 ms
             (20 fps).
           - Reading that separates the two: mode 2 with a high "load saved" count but unchanged
             46EE ms means it does not learn from late draws.
         - Expected, cockpit: -1.4 ms from D5D4 and 3279 at most, plus the other hidden interior
           pairs.
         - Watch for:
           - a GPU hang or channel error (NVK's comment says LOAD_ZCULL on garbage kills the
             context. The valid tracking is meant to prevent it);
           - missing or popping geometry.
         - Any of these: back to 1 or 0 by config.
    - Not verified: the NVK code was only compiled (devkitA64), never run. There is no NVK on the
      server's RTX. Risks:
      - whether GM20B's ZCULL culls with the game's depth function (the zcull direction is fixed
        at `ZDIR_LESS`, as the NVIDIA blob does);
      - whether ZCULL stays off by itself for draws whose depth fail updates stencil;
      - transfers into depth: the executor's passes that write depth from the shader with the
        depth function ALWAYS;
      - validity is tracked at record time, which assumes command buffers run in recording order
        (true for the executor's single stream).

- **EDRAM transfers in the garage and cockpit are dead: skip list** (2026-12-05).
  - What a transfer is: when a rendering binds a surface whose EDRAM tiles another surface key
    owned (other base, pitch, format or MSAA), the executor copies the old contents over
    (`TransferRects`). Depth destinations take 9 passes when stencil may be non-zero: depth and 8
    stencil bits.
  - Per frame at 960x540 on :7, with the console-like options. Bytes = passes x 5120 x 2. A tile
    is 80x16 samples at 32 bpp, read and written.

    | scene | transfer | passes | MB | console ms (S-nofast `T` label) | why |
    |---|---|---|---|---|---|
    | garage | 64/4/c4 -> 64/4/d1 | 144 (16 tiles x 9) | 1.47 | 0.92 | 256 shadow pass: the 16_16 target's EDRAM reused as its depth. The edge tile column |
    | garage | 0/12/c2 -> 0/4/d0 | 144 (16 x 9) | 1.47 | 0.90 | the scene's color EDRAM reused as the shadow depth (pitch 12 -> 4) |
    | garage | 0/12/c3 -> 0/12/c2 | 84 | 0.86 | 1.20 | HDR (2_10_10_10_FLOAT) to LDR target at the same EDRAM (format) |
    | garage | 0/4/d0 -> 0/4/c4 | 64 | 0.66 | 0.91 | shadow depth EDRAM reused as a 16_16 color target (format) |
    | garage | 0/4/c4 -> 0/4/c0 | 64 | 0.66 | 0.93 | 16_16 to 8888 at the same EDRAM (format) |
    | garage | 0/12/c2 -> 64/4/c4 | 16 | 0.16 | 0.24 | pitch 12 -> 4 |
    | garage | 0/12/c2 -> 0/12/c3 | 12 | 0.12 | 0.18 | LDR to HDR, the bottom tile row (540 of 544 rows) |
    | garage | 0/12/c3 -> 0/1/c14 | 1 | 0.01 | - | a 1-tile 32_FLOAT target (luminance) |
    | garage | total | 529 | 5.42 | 5.3 | |
    | cockpit | 0/12/c2 -> 0/7/d0 | 247 | 2.53 | 1.22-1.50 | scene color to a pitch-7 depth |
    | cockpit | 0/7/d0 -> 0/4/d0 | 144 (16 x 9) | 1.47 | 0.89 | pitch 7 -> 4 depth |
    | cockpit | 0/12/c3 -> 0/12/c2 | 89 | 0.91 | 1.20 | as in the garage |
    | cockpit | 0/4/d0 -> 0/7/c0 | 62 | 0.63 | 1.77 | depth to 8888 color, pitch 4 -> 7 |
    | cockpit | 64/4/c4 -> 0/7/c0, 0/12/c0 -> 0/7/d0, 0/7/d0 -> 0/7/c0, 0/7/d0 -> 64/4/c4 | 118 | 1.21 | 0.5 | pitch and format changes |
    | cockpit | total | 661 | 6.76 | about 5.8 | |

  - Every one of them is dead: the destination is fully overwritten before anything reads it.
    - The debug frame shows each transfer followed by fast clear rectangles (`psA4A9`, rect
      list, depth ALWAYS, all color channels) or by full-screen passes without blending. The
      12- and 16-tile ones are edge rows and columns partly outside the 540-row or 256-column
      area.
    - Test: a private diagnostic `fh1_debug_poison_transfers=all` fills every transfer's
      destination with a poison word instead of copying. All 41 shots of a route through title,
      brightness, how to play, a 2-lap race in the cockpit, results, car select, loading, career
      home and the garage show no poison and no broken shadows or exposure
      (`out/ref-gpu/transfers/tr-race-poison-all.jpg`). In the garage, poisoned and normal
      frames differ only on the moving car's edges (`tr-gar-100-diff.jpg`).
  - Change (config only; the cvar exists and the console config already uses it): extend
    `fh1_debug_skip_transfers` with the steady-state pairs at 960x540
    (`out/ref-gpu/transfers/skip-list.txt`, which keeps the two existing pairs).
    - Result on :7:
      - garage: 529 -> 0 transfer passes a frame (5.4 -> 0 MB);
      - cockpit with the autopilot: about 660 -> 3.4 (6.8 -> 0.03 MB), -99.5 %.
    - Pictures match: `tr-gar-skip-cmp.jpg` and `tr-race-skip-cmp.jpg`, top row before, bottom
      row after. The cockpit race differs only because the race itself differs.
    - Expected console ms, from the console's own per-transfer `T` labels (S-nofast): garage
      about -5.3 ms, cockpit about -5.8 ms. This is most of the measured 5.1-5.7 and 6.4-6.9 ms.
      The calibration's 10-14x factor needs the clock-locked RTX. It was not locked.
  - Limits:
    - The keys contain the pitch: at an 800x450 menu size the garage pairs are `0/10/...` and
      are not in the list.
    - One-off transfers at scene changes (4x MSAA surfaces, the 408 depth) stay. They are not
      per frame.
    - Untested scenes: replays, photo mode, the pause menu, other tracks and weather, the
      paint shop. A pair live there would show as stale or garbage tiles. A poison run over
      those scenes would settle it.

- **Track maps by autopilot lap: Nordschleife and Catalunya GP** (2026-12-05, `<build-server>`).
  - Method: one full lap per run, driven by the game's AI (`--fm4_autopilot=true`, shared Linux build), no blind
    throttle. `tools/fm4-run-control.py` does the menu route, the camera switch (bumper from the race start, or
    cockpit), one screenshot per 5 % of the lap and the stop after lap 1. `tools/fm4-track-map.py` joins the
    1 Hz position (`dist`, total laps completed, track position = `dist mod 1`) with the executor stats and
    prints a table per 5 % of the lap. Run data and screenshots: `out/track-map-nordschleife-20261205/`,
    `out/track-map-catalunya-20261205/` (not tracked; each has a `RESULT.md`/`data/trackmap.md`).
  - Limits: on the server fps is pinned at the 30 fps cap and the executor frame time at 33.3 ms in every bin, so
    the maps are ranked by draws per frame (`Ranked by draws (fps flat, frame flat)`). Draws are a scene
    complexity proxy, not the Switch GPU load. Use `--profile rex_profile.log` for fps on the console. Stat
    blocks last 5 to 10 s, so each 5 % bin of a 137 s lap (Catalunya, 5 to 10 s per bin) has only 1 to 2 blocks.
    The Nordschleife (576 s, 16 to 36 s per bin) has 3 to 5. The method noise between repeated windows was
    about +-15 to 25 % earlier the same day.
  - Draws per frame over the 20 bins (CTS-V, 960x540, config A):

    | lap | length / time | mean | median | peak bins (draws) | main-pass draws mean / max |
    |---|---|---|---|---|---|
    | Nordschleife, bumper | 20.76 km, 9:35.6 | 749 | 682 | 0-5 % 1235, 95-100 % 1183, 75-80 % 962 | 15.6 / 27.4 |
    | Nordschleife, cockpit | 9:35.1 | 923 | 842 | 0-5 % 1455, 95-100 % 1293, 75-80 % 1162 | 15.2 / 24.7 |
    | Catalunya GP, bumper | 4.66 km, 2:17.4 | 880 | 868 | 75-80 % 1195, 5-10 % 1033, 0-5 % 1028 | 17.7 / 23.6 |
    | Catalunya GP, cockpit | 2:17.4 | 1063 | 1068 | 5-10 % 1276, 75-80 % 1274, 0-5 % 1234 | 20.6 / 28.6 |

  - Comparison: the Nordschleife has the higher peaks (grid with 11 AI cars at 0-5 %, the last kilometre at
    236 to 258 km/h with the deepest view, and Eschbach/Brunnchen at 75-80 % with trees and kerbs) but a low
    typical bin (580 to 760 draws bumper). Catalunya is flatter and denser: a higher mean (+17 % bumper, +15 %
    cockpit) and a higher main-pass count (17.7 against 15.6 bumper), with no bin below 558. A console check of
    "where it gets heavy" should therefore cover the Nordschleife start, last km and 75-80 %, and the whole of
    Catalunya (its worst bins are 75-80 % and the first 10 %).
  - View cost: cockpit against bumper is +9 to +30 % draws per bin on the Nordschleife (mean +24 %) and +7 to
    +39 % on Catalunya (mean +22 %). The worst bins are the same in both views.
  - Correction to the track-load ranking made earlier the same day from start windows with blind driving
    (Catalunya 2377 to 2701, Nordschleife start 2032 to 2271 draws/frame): those windows sat on the grid with
    the AI cars close by and overstated the start. With the autopilot lap the grid bin is 1028 to 1455.
  - Memory along the lap (Memory lines every 30 s, `heap 0 device`, `textures`, `resident`):
    - Nordschleife: resident 1996 to 2022 MB in the bumper lap (+26 MB, half of it in the first 8 %) and 2038 to
      2047 MB in the cockpit lap (+9 MB). Heap 0 device 512 to 550 MB. Heap 1 100 MB constant. Textures 63 MB with
      one spike to 94 MB at 75-80 %. Nothing returns during the lap.
    - Catalunya: resident 2119 to 2131 MB (bumper, +12 MB) and 2140 to 2141 MB (cockpit, +1 MB). Heap 0 device
      544 to 550 MB with one 582 MB point at 80-85 % in the cockpit lap.
    - Race entries in one process (resident at the race start): 1866 (1st) -> 1996 (RESTART, +130) -> 2038
      (RESTART, +42) -> 2119 (a new environment loaded after the Nordschleife, +72 to +81) -> 2140 (RESTART, +21).
      Earlier in the day, six track loads in one process took it from 767 to 2007 MB with no drop. The entry
      and the track load cost more than the lap itself, and the first re-entry is the big step.
  - Camera lesson: the camera choice is stored in the profile, but a new process did not always start in the last
    view, so the first Nordschleife lap ran in the chase view by mistake (kept for comparison: same worst bins,
    draws 13 to 20 % higher). Always confirm the view on a screenshot before measuring.

- **Catalunya GP full laps with traffic** (2026-12-05, `<build-server>`).
  - Setup: shared Linux build md5 963c87d1, `--fm4_autopilot=true --fm4_autopilot_start_delay=8` (the AI takes
    the car 8 s after green, so it starts behind the pack), a test save as the user dir (OPPONENT
    DIFFICULTY raised to PROFESSIONAL. Never the console save). One lap each, bumper then cockpit, 5 % bins by
    `tools/fm4-track-map.py`; 11 AI cars around the player (P3 at the first screenshot, cars ahead in view). Data:
    `out/track-map-catalunya-traffic-20261205/{bumper,cockpit}/` (not tracked).
  - Lap times 2:24.4 (bumper) and 2:19.4 (cockpit), against 2:17.4 alone.
  - Draws per frame over the 20 bins: bumper mean 1363 (median 1413, main pass 23.1), cockpit mean 1372 (median
    1355, main pass 20.8), against 880 and 1063 for the same lap alone (+55 % and +29 %). The pack, not the
    camera, is now the main cost: the bumper lap with cars (1363) is about as heavy as the cockpit lap with cars
    (1372). Worst bins, bumper: 90-95 % 1749, 60-65 % 1745, 45-50 % 1692 (main pass up to 35 at the finish
    straight). Cockpit: 40-45 % 1639, 5-10 % 1626, 95-100 % 1523. They differ from the alone-lap worst bins (75-80 %,
    first 10 %), so the heaviest places depend on where the pack is.
  - Server fps was not flat once: bumper bins 25-40 % show 24.5 to 27.2 fps (fps min 24.5) at 17:20:49-17:21:08
    UTC, with draws of only 1150-1200 and `XmaContext no-progress stall` warnings at 17:20:59-17:21:00 in the same
    seconds. The cockpit lap had no such dip. Not explained (a one-off hitch, not scene weight). The auto rank
    therefore ranked that table by fps. Check it on the console log before treating those bins as heavy.
  - Memory: resident 1776 -> 1832 MB over the bumper lap (first entry of a fresh process, +56 MB) and 1906 -> 1924
    MB over the cockpit lap (a new track load of the same track, +18 MB over the lap, +74 MB at the entry). Heap 0
    device 540 MB (bumper) and 554 MB (cockpit), constant.
  - Route note: the guarded freeplay route stopped itself with `env check failed` when the Assists press had been
    dropped (the screen was still Assists & Difficulty). No wrong environment was entered. The reference image
    comes from `--capture-ref env-catalunya`. A real match gives a diff of 0.0 against the 6.0 limit.

- **Console wheel-shadow report (NRO 439a3131, config A): not the race shadow cuts** (2026-12-05).
  - Report: on the Top Gear track in the chase view, dark parallelograms lie on the tarmac
    detached from the car, there is no contact shadow under the wheels, and the right half of the
    track is washed out (`out/console-439a3131/wheel-shadow-topgear.jpg`).
  - Method: on the Linux reference (:7, RTX), config A's options. A career race with the Ford Ka
    on the first World Tour track (Top Gear is not reachable from that save's career). Chase
    view, then a restart, so that every variant shows the same start-grid frame (the "1" of the
    countdown).
  - Results (`out/ref-gpu/wheelshadow/`):
    - Config A against V1 (A with `fm4_race_shadow_1x` and `fm4_race_shadow_256` off): the
      chase-view frames match, 3294 of 518400 pixels differing (dither noise). With
      `shadow_cockpit_only` (`fm4_race_cost_cuts`) the variance map those cuts change is not
      drawn outside the cockpit. The chase-view car shadow comes from the grey map, already 256
      in races and untouched by any cut.
    - Config A plus `spirv_specialize_texture_signs=true` (the Switch built-in default that the
      Linux reference lacks): the same frame, 2829 pixels of noise.
    - V0 (A with the race cuts, `fh1_fold_transfer_spec` and `fh1_debug_skip_transfers` all off)
      shows the same washed-out areas and the same weak contact shadow as A. The washout follows
      the sun direction (glare when driving into the sun).
    - No variant shows detached dark patches on the RTX.
  - Verdict: the race cuts stay. The detached patches are Switch-side: NAK/NVK shading of the
    contact shadow, or something specific to the Top Gear track. ZCULL is not involved: 439a3131
    does not carry it, and its default mode is 0.
  - Console A/B proposed (same restart-and-countdown spot):
    - config A with both race shadow cuts off;
    - then, if there is room, `fm4_native_math=0`.

## Pipeline compiles after the race start (2026-12-05)

- Linux reference, <build-server> :8, `out/run-heap` (bin-xma), Free Play Bernese Alps, Cadillac CTS-V,
  11 AI cars, autopilot, a full 2-lap race. `store_shaders = true`, spirv_specialize_texture_signs on.
  Counting "Creating graphics pipeline state" lines after the green light (first autopilot line), the
  log cleared before each launch (`pc.sh`, game-PC1.log / game-PC2.log):

  | Launch | shader storage | creates in all | after GO |
  |---|---|---|---|
  | 1 | emptied before the launch | 316 | 38 |
  | 2 | the one launch 1 wrote | 315 (precreated while loading) | 0 |

  The stored pipelines are reloaded and created during loading, so the same race on a second launch
  compiles nothing after GO. All of them go to `4D530910.fbo.vk.signs.xpso`. The plain `.xpso` stays
  empty with sign specialization on.
- Console, launch A (log 169, NRO 05004991):
  - 1165 pipelines were created from storage while loading (14:36). The storage persists and grows on
    the SD: 798, 1158 and 1165 at the start of launches 166, 167 and 169.
  - `vulkan_precreate_stored_pipelines_max = 800` cuts only the plain `.xpso`
    (pipeline_cache.cpp:625), not the specialized `signs.xpso`, so no stored pipeline is lost to the
    cap.
  - After GO: 3 compiles in the first race (14:44:29, 14:45:05 x2) and 7 in the second entry with the
    bumper camera (14:49:19-14:49:57). About 34 more between the races (post-race, menus, loading),
    outside racing.
  - Some VS/PS pairs are created twice (e.g. 34BA51B2.../7D5784B8... at 14:46:45 and 14:49:57): the
    same shaders with another pipeline state.
- Cause: the compiles after GO are content seen for the first time, not a cache gap: new opponent cars
  (Free Play picks them at random), another camera view, another track. the Catalunya traffic
  dip has the same cause: 10 compiles after GO, and 5 more when the second lap switched to the cockpit.
  Each is stored and precreated on the next launch.
- Options to remove them on the very first encounter too (not done; they trade memory and boot time):
  1. Ship a storage collected on the server: the Linux reference writes the same `signs.xpso` / `.xsh`
     format with the same EDRAM mode ("fbo"). Run the autopilot over all tracks, cameras and many
     opponent sets, then copy the files to the console's shader storage. Cost: every stored pipeline
     is created while loading (the console needed 4-5 min for 1158 at the first start after an NRO
     change) and holds memory, which the heap headroom has to absorb.
  2. Async pipeline creation (`async_shader_compilation`, an FM4 built-in default of false): a new
     pipeline no longer stalls the frame. Its draws are skipped for a few frames. Risk: brief missing
     geometry.

- **GPU cost of the opponent cars** (2026-12-05, Linux reference on :7).
  - Setup:
    - A test save with the opponent difficulty raised, with
      config A's options.
    - `--fm4_autopilot=true --fm4_autopilot_start_delay=8 --fm4_race_camera=bumper`, plus
      the per-draw GPU profile.
    - Career event Class F Asian Tour (Tsukuba, 8 cars, Ford Ka), one lap.
    - The same recorded input for every variant (`out/art-ix/route-cat.txt` on `<build-server>`).
    - The autopilot passes the pack within about 20 s. So "pack" is race start to +15 s, with all
      7 opponents in view, and "alone" is the second half of the lap.
  - Where the pack's draws go: the main scene's color target is `0/12/1x/c3`, and the draws split
    by the format of the bound target.
    - Format 3 (2_10_10_10_FLOAT): the track and the player's car.
    - Format 12 (2_10_10_10_FLOAT_AS_16_16_16_16) at the same EDRAM: the other cars' bodies.

    | window | draws a frame (all targets) | to format 12 (other cars) | its vertices | main pass, RTX ms (full clocks) |
    |---|---|---|---|---|
    | pack (start to +5 s) | 1366 | 669 | 182k | 1.79 |
    | pack spreading (+10 to +15 s) | 805-1180 | 342-574 | 85-107k | - |
    | alone (second half of the lap) | 400-700 | 15-100 | under 25k | 0.67 |

    - The format-12 draws are car materials, about 40-60 draws per visible car. The largest are:
      - car paint `B85E/8D05`;
      - `248C/CC29` (blended, no depth write);
      - `46CB`, `D449`, `E5B1`, `C58B`, `C6A3` with vertex shader `42CB`;
      - `AF6A`/`74FE` with `A42B`;
      - `E62C`/`E6A8`/`1970` with `F936`;
      - `348B`/`6D5B`/`00AF` with `EFE6`;
      - glows `5937` (additive);
      - the blended `7D57/34BA` (387 states, depth test only).
    - The RTX is not the bottleneck (frame 33.3 ms at the vsync either way). With the
      calibration's main-pass factor of 2.6-12x, the pack's +1.1 ms main pass is about +3 to
      +13 ms on the console. a render-thread measurement covers the CPU side of the same draws.
  - Cut tried: new cvar `fm4_other_car_min_lod` (shared tree, `src/game_hooks.cpp`, default -1
    = off). It raises `CarNonFocusLODMinMax`'s minimum for the other cars in races (config A's
    `low` preset has 1).
    - With 3, the format-12 vertices drop 13-17 % (182k -> 158k, 107k -> 93k, 85k -> 71k) and the
      draws stay the same (669 -> 640, 574 -> 613, within noise).
    - The start shots show no visible change.
    - The car LOD lowers vertices, not draws: each material is one draw at every LOD.
  - Candidate for config A: `fm4_other_car_min_lod = 3`. It is a vertex-shader saving (the car
    vertex shaders are 400-700 NAK instructions) of unknown size on the console. It needs a
    console A/B of the pack-start frame time. No draw-count cut with no visible loss was found
    among the LOD controls.
  - Next levers for draws: the render controls `CarShader` (6) and `CarDamage` /
    `CarDamageTextures` (14, 15) for the other cars, and the blended `7D57/34BA` pass. Their
    effect is not measured yet.

## Transfer skip list: poison coverage of the replay, post-race and 800x450 menus (2026-12-05)

- Method: A private diagnostic `fh1_debug_poison_transfers` (a read-only copy of
  a private build). It fills the destination of each listed
  transfer with `fh1_debug_poison_value` (default 3FF003FF) instead of copying.
  - Poison was set to exactly the listed pairs, with `fh1_debug_skip_transfers` empty.
  - A pair is live if poison shows on screen: magenta in 8888 and 10-bit targets, broken tiles,
    shadows or exposure in the others.
  - Every 5 s screenshot was scanned for magenta pixels (R and B at least 200, G at most 60, at
    320x180) and looked at by eye.
  - <build-server> :8, Free Play Bernese Alps, Cadillac CTS-V, 11 AI cars, autopilot.
- Results:

  | Screen | Resolution | Pairs poisoned | Poisoned transfers | Shots (magenta) | Verdict |
  |---|---|---|---|---|---|
  | race, 2 laps (autopilot) | 960x540 | the 18 pairs of skip-list.txt | about 100 per second | 213 shots over the whole run (0) | dead |
  | post-race menu and fly-by | 960x540 | same | 450-560 per 5 s | in the run above (0) | dead |
  | replay, 2 passes, several cameras, the replay bar | 960x540 | same | 450-560 per 5 s | in the run above (0) | dead |
  | loading and pre-race after Continue | 960x540 | same | 525 per 5 s | in the run above (0) | dead |
  | title, main menu, maker, car showroom, assists, environment select | 800x450 menus | the 18 pairs plus the 6 pairs below | 35101 in the run | 51 (0) | dead |

  - Race results were already covered in the first run. The career garage at 800x450 was not
    visited. The car showroom is the menu 3D scene that was.
- 800x450 menu pairs. They were collected without poison (game-M1.log, "transfer tile-passes"), and
  each repeats in every stats block:
  - `0/10/1x/c3=0/10/1x/c2`
  - `0/10/1x/c2=0/10/1x/c3`
  - `0/10/1x/c3=0/1/1x/c14`
  - `0/1/1x/c14=0/10/1x/c3`
  - `0/10/1x/c2=64/4/1x/c4`
  - `0/10/1x/c2=0/4/1x/d0`

  They are the pitch-10 counterparts of pairs already in the 960 list. Three more pairs do not depend
  on the pitch and are already in the list. One-off transfers at scene changes (4x MSAA surfaces,
  `290/10/1x/d1`) stay out, as in the first list.
- Final list: 24 pairs, `out/ref-gpu/transfers/skip-list-final.txt`. It is the 18 pairs at 960x540
  plus the 6 pairs at 800x450.
  - Following pair is live and stays out of the list: `0/12/1x/c2=0/7/1x/c0` (the bumper camera,
    found in the crash analysis). It is the only transfer left unpoisoned in the race and replay
    (18816 passes per stats block).
- Not covered: photo mode, the pause menu, the paint shop, other weather. A pair live there would
  show as stale or garbage tiles.
- Second poison run (same method; all 24 pairs poisoned, skip list empty; game-P4.log, shots-P4):

  | Screen | Resolution | Poisoned transfers | Shots (magenta) | Verdict |
  |---|---|---|---|---|
  | pause menu in a race | 960x540 | about 525 per stats block | 207 shots over the whole run (0) | dead |
  | photo mode: camera moved, effects mode, a photo taken (not saved) | 960x540 | same | in the run above (0) | dead |
  | quit dialog, track select back to the title, main menu | 800x450 menus | same | in the run above (0) | dead |
  | career hub with the car (7 minutes, several camera shots) | 800x450 | 1275 per stats block | in the run above (0) | dead |

  - Not reached: the career Cars garage and the paint shop. In the hub, scripted A and D-pad presses
    only toggled the panel or were lost. Both screens stay untested.
  - An explicit empty `fh1_debug_skip_transfers` turns the skip list off. The poison runs set it
    empty, and every listed pair ran and was poisoned. The Switch built-in default (commit c24fed2,
    `built_in_defaults.cpp`) is applied only when the cvar still has its default source, so any
    config or command-line value overrides it.

- **Opponent cars: the draw levers give nothing usable** (2026-12-05).
  - Setup: as in the section above. A private diagnostic build adds two options:
    - `gpu_debug_skip_draw_pairs` skips draws by shader pair;
    - `fm4_debug_render_controls` forces render controls.
  - Results, measured as format-12 draws a frame in the pack window (start, +5 s, +10 s):

    | variant | draws | vertices | picture |
    |---|---|---|---|
    | baseline | 710, 624, 430 | 293k, 114k, 91k | - |
    | blended `7D5784B8/34BA51B2` and glows `59371DD8` skipped | not in the profile | - | no visible change at the start |
    | `CarDamage` and `CarDamageTextures` (14, 15) = 0 | 711, 637, 549 | 318k, 116k, 104k | same |
    | `CarShader` (6) = 0 or 2 | - | - | the game crashes at the car load |

  - What the pairs are:
    - `7D5784B8/34BA51B2` draws the tire skid marks: ribbons of 64 to 4576 vertices with a
      512x128 BC3 texture, alpha blended, depth test only.
    - `59371DD8` draws the light glows: 4-vertex quads with a 64x64 texture, additive.
    - Both are too cheap to show in the per-draw profile, so a cut gains nothing.
  - `CarDamage` off changes neither the draws nor the vertices.
  - Non-default `CarShader` values crash the game: a guest read of address 0x8C at lr
    `829106BC`, while the car loads.
  - Verdict:
    - The other cars cost one draw per material, and no render control lowers that count.
    - The only working lever is `fm4_other_car_min_lod = 3` (vertices -13 to -17 %).
    - A lower draw count needs a game-side change, for example drawing fewer cars or merging
      materials. Nothing like that exists in the render controls.

- **Opponent cars: LOD 4 and 5 merge materials** (2026-12-05).
  - Setup: the same race and recorded input as above. A diagnostic option forced
    `CarNonFocusLODMinMax` to one level for all other cars. The table gives format-12 draws and
    vertices a frame at the start, +5 s and +10 s.

    | other cars at | draws | vertices | picture at 960x540 |
    |---|---|---|---|
    | config A (`low` preset) | 710, 624, 430 | 293k, 114k, 91k | - |
    | LOD 1 | 723, 686, 638 | 309k, 295k, 274k | - |
    | LOD 2 | 720, 690, 570 | 250k, 203k, 169k | - |
    | LOD 3 | 640, 612, 534 | 158k, 93k, 81k | same as config A |
    | LOD 4 | 526, 452, 432 | 48k, 40k, 38k | close to LOD 3, also at 5 m |
    | LOD 5 | 380, 331, 286 | 98k, 12k, 10k | flat and light windows up close |
    | `fm4_other_car_min_lod = 4` (LOD 4 and 5 by distance) | 559, 524, 478 | 107k, 48k, 43k | no visible loss |

  - LOD 1 to 3 keep one draw per material. LOD 4 and 5 merge materials, so they cut draws too.
  - The pack spreads differently in each run, so the draw counts carry about 10 % noise.
  - With `fm4_other_car_min_lod = 4` the other cars use 12 to 21 % fewer draws and 60 % fewer
    vertices in the pack window.
  - Shots: `out/ref-gpu/opponent-lod/` (not tracked).
  - Candidate for config A: `fm4_other_car_min_lod = 4`. A console A/B of the pack-start frame
    time decides it.

- **Race frame costs on the CPU side, Catalunya GP in traffic (2026-12-05).**
  - Sources:
    - Console: the per-thread profile of NRO 439a3131, the 28 race blocks at 20 to 28.5 fps (mean
      25.2 fps). The track mix of that run is not known. Values are CPU percent of one core and
      host fence waits, converted to ms per frame.
    - Linux reference: two 2-lap runs on Catalunya GP with the autopilot in traffic
      (`--fm4_autopilot_start_delay=8`, a test save with PROFESSIONAL difficulty), console config A options,
      bumper and cockpit. Per-thread CPU once a second and 30 gdb stack samples per run. The fast
      x86 cores make the Linux ms too small, so the Linux runs give the roles and the shares only.
  - Ranked costs per frame on the console (25.2 fps, 39.7 ms frame):

    | rank | cost | ms per frame | what it is |
    |---|---|---|---|
    | 1 | waits for the GPU | 14.3 (mean), up to 26 in the slowest blocks | host fence waits, 360 ms/s on average and 600 to 650 ms/s in the 24 to 26 fps blocks |
    | 2 | guest D3D thread `82464108` | 15.3 | it writes the GPU command ring; on Linux about 40 % of its samples spin in `sub_826EDE50` (32 `db16cyc` per loop), called from `sub_822B06B8`, until the ring has room; the rest is car physics and engine sound math (`sub_8287AE48`, with `pow`) |
    | 3 | host GPU command emulation | 26.7 (Recorder 13.9, Commands 8.6, Submission 4.2) | the per-draw recording and the packet decoder; the Commands thread waits in `WAIT_REG_MEM` most of the time |

  - Other threads: the main loop `823F6D60` takes 12.3 ms per frame and the game audio thread
    `82398F08` takes 15.3 ms per frame. Neither one is at a full core.
  - The D3D thread is the guest's view of rank 1. It waits for ring space, and the ring drains
    only as fast as the host decoder and the GPU progress. On the console `ppc_db16cyc_hint = 3`
    turns each spin into a 20 us sleep, so the spin shows as 30 to 40 % of a core and not 100 %.
  - The lap position does not change the CPU picture on Linux. Per 5 % bin the thread shares
    stay within a few percent (D3D thread 94 to 99 %, main loop 17 to 22 %). The pack does
    change it: in a Linux run on Catalunya the main loop's work per tick fell from 7.6-8.1 ms
    (lap 1, in the pack) to 5.6-5.8 ms (lap 2, pack spread out).
  - Conclusion: the race is GPU-bound in the heavy blocks. CPU cuts alone do not reach 30 fps
    there. The pack adds 29 to 55 % draws on Catalunya, and both rank 1 and rank 3 scale with
    the draws.
  - First change to try: `fm4_other_car_min_lod = 4` on Catalunya GP in traffic. It cuts the
    other cars' draws by 12 to 21 % and their vertices by 60 %. Measure the GPU ms per frame and
    the fence waits in the pack windows against the same run without it.

- **Race GPU passes ranked, Catalunya pack with `fm4_other_car_min_lod = 4`** (2026-12-05).
  - Setup: the Linux reference, config A's options and `fm4_other_car_min_lod = 4`, a test
    save with raised opponent difficulty. The screens route ran to the Circuit de Catalunya GP. The autopilot started 8 s
    late and stayed P4 with the pack within 1 s: lap 1 in the bumper view, lap 2 in the cockpit.
  - Draws a frame: bumper 1159, cockpit 1362. The same laps without the LOD floor had 1363 and
    1372.
  - RTX ms are at full clocks and the frame sits at the 30 fps vsync. The main pass dominates:
    2.67 ms in the bumper view and 3.06 ms in the cockpit. Everything else is under 0.3 ms.
    The calibration factor for the main pass (2.6 to 12x) is too wide to rank passes on the
    console. The ranking below uses the console's own per-draw profile instead (NRO 7b853d1d,
    S-nofast, cockpit).

    | rank | entry | console ms a frame | draws | note |
    |---|---|---|---|---|
    | 1 | main pass `408/12/1x/d1+0/12/1x/c3` | 21.2 | 697 | holds all the scene draws below |
    | 2 | transfers (sum) | 6.3 | - | removed by the built-in skip list |
    | 3 | resolves (sum) | 3.4 | - | |
    | 4 | post pass `0/12/1x/c2` | 2.0 | 3 | |
    | 5 | car paint `B85E/8D05` | 1.87 | 16 | 116 us a draw |
    | 6 | `E97A/50FD` | 1.84 | 1 | one large draw |
    | 7 | `3279/4EE5` (interior) | 1.57 | 5 | late depth |
    | 8 | resolve `0/12/1x/c3` 960x544 | 1.42 | 1 | |
    | 9 | `D5D4/918A` (interior) | 1.31 | 7 | late depth |
    | 10 | `35C7/98BC` | 1.24 | 101 | 12 us a draw |
    | 11 | texture load `L f10 512x512` | 1.09 | 2.8 | the same texture, again each frame |
    | 12 | `F717/BA39` | 1.07 | 3 | |
    | 13 | `6E34/1F07` | 0.89 | 70 | 13 us a draw |
    | 14 | `7BB5/4BB7` | 0.75 | 67 | 11 us a draw |

  - The texture load at rank 11 is one k_8_8 512x512 texture at the same address. It loads about
    2.8 times every frame, both on the console (0x0BF60000) and on the RTX (0x0C4FE000), in the
    bumper view and in the cockpit. The game's CPU writes it between the frame's uses, so the
    texture cache reloads it at each use.
  - Next cut: load that texture once a frame. It costs 1.09 ms on the console now, so one load a
    frame saves about 0.7 ms, and no load (if the content does not change) saves 1.1 ms. The
    first step is to find which game code writes it and how often its content changes.


- **Main pass pixel shaders ranked, and the implicit LOD test** (2026-12-05).
  - Source: the console's per-draw profile of the cockpit lap (NRO 7b853d1d, S-nofast). The
    NAK columns come from the same shaders compiled for GM20B (SM50).

    | pixel/vertex shader | console ms a frame | draws | us a draw | NAK instructions | GPRs | `txd` |
    |---|---|---|---|---|---|---|
    | `B85E/8D05` car paint | 1.87 | 16 | 116 | 1764 | 64 | 17 |
    | `E97A/50FD` | 1.84 | 1 | 1840 | 471 | 24 | 5 |
    | `3279/4EE5` interior | 1.57 | 5 | 314 | 700 | n/a | n/a |
    | `D5D4/918A` interior | 1.31 | 7 | 187 | 585 | 40 | 6 |
    | `35C7/98BC` | 1.24 | 101 | 12 | 410 | 32 | n/a |
    | `F717/BA39` | 1.07 | 3 | 355 | 474 | 32 | 5 |
    | `6E34/1F07` | 0.89 | 70 | 13 | 335 | 32 | 1 |
    | `7BB5/4BB7` | 0.75 | 67 | 11 | 141 | 24 | 0 |
    | `49E6/A779` | 0.75 | 27 | 28 | 757 | 64 | 7 |

  - A precision change is not a lever on this GPU. NAK has no FP16 (`HFMA2`) encoder for SM50,
    so half precision gives the same code.
  - The car paint shader uses `txd` (sampling with explicit gradients) 17 times. `txd` is slow
    on Maxwell. The existing cvar `spirv_implicit_lod_2d` turns these 2D samples into
    implicit LOD samples.
  - Test on the Linux reference, Catalunya GP pack, the same route and save with and without
    `spirv_implicit_lod_2d`:

    | view | main pass RTX ms, off | on | change |
    |---|---|---|---|
    | bumper | 2.67 | 1.93 | -28 % |
    | cockpit | 3.06 | 1.96 | -36 % |

  - The cockpit shots at 10, 30, 50 and 70 % of lap 2 show no visible mip errors.
  - Next step: a console A/B of `spirv_implicit_lod_2d` (a config change only). RTX ms do not
    predict the console's shader cost, so only the console number decides.
  - Other candidates for later:
    - Specialize `B85E` on its bool constants. This removes the label dispatch loop.
    - Specialize the untextured interior shaders on render state (alpha test, alpha to
      coverage, gamma).

- **The k_8_8 512x512 texture: resolves now write it directly** (2026-12-05).
  - The texture is the cars' ground shadow map. It is not written by the CPU. The game
    resolves the color target `0/7/1x/c0` into it, one part a frame over 4 frames: the top half
    of the base, the bottom half, then the mip levels 256x256 down to 8x8.
  - Each resolve made the texture outdated, and each use reloaded it. The texture cache had
    no direct write view for 2-byte texels.
  - Change: the resolve shader writes pack 7 (k_8_8) texels through an `R16_UINT` storage view
    of the texture, base and mips. It is active with `fh1_resolve_to_textures`, and for the mips
    also `fh1_resolve_to_mips_cubes_16_16`.
  - Result on the Linux reference, Tsukuba traffic route: all pack 7 resolves write the texture
    directly. The `L f10 512x512` loads went from 2.7 a frame to 0. A validation lap with the Khronos layer loaded gave 0 errors after the format fix (the first version declared the image as R32ui). NRO 985e1aa0 and the Linux reference build confirm the result on the shared tree (source state: fm4-static-recomp d67770e, shiftglue-sdk 39b04ee).
    The car ground shadows look the same as before.
  - Expected console gain: up to 1.09 ms a frame (the cost of those loads). Not measured on the
    console yet.

- **Texture reloads: skip the ones whose bytes did not change** (2026-12-14).
  - Most reloads in a race load the same texture from the same address. The bytes do not
    change. A guest write elsewhere on the same 4 KB pages fires the watch, so the cache
    reloads the texture anyway.
  - SDK change: `SharedMemory::HashCpuRange` hashes the guest bytes. A reload whose hash
    matches the cached entry is skipped. With `texture_cache_content_reuse` on, the GPU copies
    the texture from the donor image. It does not untile it again.
  - New cvars: `texture_cache_content_reuse`, `texture_cache_content_stats` and
    `texture_cache_free_dead`. The SDK defaults all three to false. The app turns
    `texture_cache_content_reuse` on.
  - The command processor logs a line next to "Memory:". It counts the skipped reloads and the
    GPU untile loads.
  - Linux, FM4 Alps race (2 min 15 s, cache 256/384 MB): GPU untile loads went from 4972
    (859 MB) to 2475 (319 MB). Hashing took 155 ms over the race.
  - Console 2, 8-car race (about 4.4 min), NRO `dd3e4955`:
    - About 18 200 texture loads. About 14 230 (78 %) were skipped.
    - About 3 940 loads (281 MB) reached the GPU.
    - Hashing cost 1.9 s over the race, about 0.2 ms a frame.
    - fps mostly 27 to 30.
    - Hitches are clearly fewer. The post-race cinematic camera no longer freezes on cuts.

- **First-race pipeline list at the first start** (2026-12-14).
  - `config/shaders/4D530910.fbo.vk.signs.xpso` holds 282 specialized pipeline descriptions
    captured on the Switch. It holds descriptions only. It has no game ucode.
  - At the first start, `PrecreateShippedPipelines` writes the list into the shader storage
    before the SDK reads it. The setup takes 283 ms. Later starts find the list applied and
    skip the setup.
  - Linux, Switch-style texture-sign specialization, empty cache: the pipelines compiled
    during the first race went from 56 to 1.
  - Packaging: the Switch build does not pack `config/shaders` yet. Place it at
    `/switch/fm4/config/shaders`, beside the NRO. The release zip must include it.

- **Slow-frame log, and a non-blocking log sink on Switch** (2026-12-14).
  - On Switch, each log line ran `fwrite` and `fflush` on the game thread. The file sink now
    puts the lines in a lock-free ring. A writer thread drains the ring every 250 ms. The
    shutdown and flush calls drain the ring first.
  - The slow-frame log reports three more things for each slow frame:
    - the pipelines created on the draw path, with their count and time,
    - the texture loads, with their count, MB and GPU load time,
    - the skipped texture reloads, with their count and MB.
  - Console 2, 12-car race: the median GPU frame went from 38.0 ms to 33.7 ms. The change came
    from the console config. The config had overridden the built-in Switch transfer skip list.
    The config no longer does. No code changed.

- **Idle command pools, and the longest-hitch stacks** (2026-12-14).
  - Cause: with 4 idle pools and 16 live pools, NVK destroyed and recreated command pools all
    the time. During hitches, GPU Submission spent about 30 % of its samples in
    `nvk_cmd_pool_alloc_mem` (GPU address space allocation and mapping). GPU Recorder spent
    its time in `vkDestroyCommandPool`.
  - Change: `vulkan_command_pools_idle_max` defaults to 16.
  - Console 2, Bernese Alps Festival Circuit Quick Race, autopilot, sampler on:

    | run | slow frames in the race | time lost | mapping time, ms a second | median GPU frame |
    |---|---|---|---|---|
    | 4 idle pools (log 022) | 326 | 17.3 s | 138 | n/a |
    | 16 idle pools (log 023) | 138 | 8.9 s | 26 | 33.1 ms |
    | 16 idle pools (log 024) | 166 | 9.9 s | 26 | 34.1 ms |

  - Memory: malloc peak +38 MB, NvMap +29 MB.
  - Prefetch (logs 021 and 020): the learned vertex and index prefetch
    (`vulkan_upload_prefetch`) gave a median GPU frame of 33.4 ms (log 021) against 33.7 ms
    (log 020). The main scene took 12.1 ms against 13.5 ms. Upload splits are no longer a main
    cost, so the prefetch stays off by default.
  - The Switch sampler prints a "longest hitch" section. It shows the per-thread stacks of the
    single longest frame of the interval, when that frame is 500 ms or more.

- **VMA memory budget off on Switch** (2026-12-14).
  - Cause: VMA re-reads the memory budget every 30 allocations when
    `VMA_ALLOCATOR_CREATE_EXT_MEMORY_BUDGET_BIT` is set. On Switch, NVK computes the budget
    with newlib `mallinfo()`, which walks the whole heap under the malloc lock.
  - Change: the Switch build no longer sets that flag. `LogMemoryBudget` still reads
    `VK_EXT_memory_budget` once a second, so the texture cache budget is unchanged.
  - Console 2, Bernese Alps Quick Race, autopilot, sampler on, NRO `612856ea`. One run each:

    | run | race slow frames | lost time | slow frames, race start excluded | lost time, race start excluded |
    |---|---|---|---|---|
    | with the budget query (log 024) | 166 | 9.9 s | 164 | 6.6 s |
    | without it (log 025) | 119 | 7.7 s | 117 | 4.4 s |

  - The race-start frames are the game's one-off car setup. They take about 2.1 s and 1.4 s in
    both runs.
  - `mallinfo` is gone from the GPU Recorder stacks. The heap minimum stayed near 770 MB
    (763 MB before, 773 MB after).
  - Two runs of the same code (logs 023 and 024) differed by 138 against 166 slow frames. The
    gain above is one measurement per side, so treat it as a single result.

- **ZCULL for renderings that load depth** (runs 048 and 049).
  - Mode 1 (conservative load) gives every rendering that loads its depth buffer a ZCULL plane.
  - Showroom: the 3D windows took 50-60 ms before, 46-48 ms with mode 1, and 43-52 ms with mode 2.
    Mode 1 saves about 8-10 ms.
  - Race: no change. The guest took about 26 ms per frame in all three runs.
  - Mode 2 (saved plane) gave nothing over mode 1. Use mode 1 (`nvk_zcull_load = 1`).
  - No rendering artifacts in the showroom or the race.

- **Fourth CPU core, test only** (run 050, reverted).
  - The homebrew loader limits the process to cores 0-2 through the NPDM. With cores 0-3 in the
    kernel capabilities, the process gets mask 0xF, and the game threads run on core 3.
  - Race: CPU use rose to 302-322 %, fps 29.4-31.2, and slow frames fell from 188 to 88 (-53 %).
  - No problems seen. The change was reverted. It is not part of the port.

- **Per-draw cost against pixel work** (runs 052 and 053).
  - `fh1_debug_tiny_draws` keeps only the first triangle of each draw.
  - At the same spot on the grid, the normal picture took about 27 ms of GPU time per frame (22-34 ms).
  - With tiny draws it took 17-18 ms while the car pack was near, and 11.5 ms after the pack drove away.
  - So about 10-16 ms is triangle and pixel work. The other 11-17 ms is per-draw cost plus the
    full-screen passes, because tiny draws keep half of each full-screen pass.
  - Both costs matter. Per-draw cost and the full-screen passes are both worth work.

- **Audio mixer voices** (Linux, Catalunya, 12 cars, native audio 2 / 31).
  - Per second in the race: 18-19k voice mixes (82B4A208), 7.4-8.1k resamples (82BAE560),
    1.7k BiquadB, 0.8k Biquad, and 2.25k block filter calls.
  - Silent input made up 1.5-2.7 % of the mixes and resamples. Skipping silent voices saves almost nothing.
  - A zero gain does not stop the resampler. The graph walk at 82B52310 runs the voice before the gain test.
  - The game caps voices in `Media/audio/AudioEngineConfig.xml` with `maxEngineIntake`, `maxExhaustL`,
    `maxTire`, and others. All are set to 4.
    - Caps from 4 to 2 cut voices by 16-19 %. Caps at 1 cut them by 25-29 %.
      `numSoftwareChannels` from 75 to 40 had no effect.
    - Console 2: the mixer thread used 56-59 % of a core with the original file, 40-42 % with cap 1,
      and 42-49 % with cap 2.
    - Rejected. The cap counts the player car, and the game does not give the free slots to the
      nearest opponents. With cap 1 only the player engine plays. With cap 2 the opponents next to
      the player stay silent.
  - Races are GPU bound now. In run 055, 336 of 418 slow frames waited for the GPU, so the mixer is
    not the limit.
  - The diagnostic counter is not in the repository.

- **XMA sound banks converted to PCM** (`tools/fm4-audio-to-pcm.py`).
  - 399 banks in `audio/cars`, `audio/Collisions` and `audio/tracks`: 90.6 MB became 679.8 MB.
  - Sample counts, names, loop points and rates are kept. Banks that are PCM already are skipped.
    The output of the final script is byte-identical to the banks that were raced.
  - Linux reference build, one race each on one track (Catalunya, 12 cars, 90 s window): the XMA
    Decoder thread fell from 3.7 % of a core to 0.03 %. The recorded race sound is the same within
    1 dB in every frequency band. Process memory at the end was 43-61 MB higher.
  - `heapSize` in `AudioEngineConfig.xml` needs no change. 30, 45, 60, 80 and 120 MB showed no difference.
  - Total CPU is too noisy to claim a gain on Linux.
  - Console, first PCM set (GPU 614.4 MHz, reduced voice limits): two races ran without sound problems or crashes.
    Compared with two earlier races on the XMA banks (same NRO, 960x540), CPU-bound slow frames fell from 26-27 to
    14.5-15.8 per minute. The later races had 11 AI cars instead of 7. At least 740 MB of GPU heap budget was left.
  - XMA Decoder thread, console race medians of the first set: 0.0 % of a core with the PCM banks. 18.5-21.4 % with the
    original audio config. 11-12 % with the reduced voice limits (AudioEngineConfig cap 1). The PCM races used the
    reduced limits, so the like-for-like saving is 11-12 % of a core.
  - Console, second PCM set (GPU 460.8 MHz, 960x540): two career races (180 s and 160 s in the log, 7 AI cars) ran
    without a reported problem. Average 29.0 fps (cap 30). CPU-bound slow frames 4.5-5.0 per minute, GPU-bound 14-18 per
    minute. XMA Decoder thread at 0.1 % of a core. CPU total 197 % of the 3 cores (300 %).
  - Older races at the same clock (460.8 MHz) with the XMA banks and 11 AI cars: 27.3-28.3 fps, CPU-bound slow frames
    11-28 per minute, GPU-bound 38-64 per minute, CPU total 263-296 % of 300 %.
  - The GPU clock differed between the first set and the older profiled races, so fps numbers are not compared across
    the two sets.
  - The races differ in AI count, track and NRO. Treat the numbers as an indication, not an exact gain. Only the XMA
    Decoder thread drop is a direct result of the PCM banks.
  - Engine banks of the DLC packs are separate files and are not in the default paths.
  - FSB4 values used by the script: bank flag 0x08 (big endian), sample mode 0x10 | 0x100 | 0x20 for
    mono or 0x40 for stereo, 80 byte sample headers, 32 byte alignment.

- **FMOD stereo mix** (`fm4_audio_stereo`, on by default on the Switch, off elsewhere).
  - The game mixes 5.1. The option sets the FMOD speaker mode to stereo before `System::init`, so FMOD mixes two channels.
  - Linux reference build, three races each on Catalunya with 12 cars: the mixer thread 82398F08 fell from 21.1 to 10.8 % of a core.
    Total CPU fell from 192.3 to 178.3 %.
  - The native voice mixer handles the two channel bus. A bit check over 2.5 million calls in a race found no difference
    from the original code.
  - No voice is lost. In 5.1, 19-45 % of the voice mixes go only to the centre or rear speakers. In stereo, FMOD folds
    them into left and right. The share of voices with all gains at zero stays below 4 % in both modes.
  - Console (GPU 460.8 MHz, 960x540, free play, 11 AI cars, PCM banks, original `AudioEngineConfig.xml`): one race of 116 s
    averaged 28.3 fps (cap 30, windows 25.9-30.0). The mixer thread used 31.2 % of a core. Earlier runs in 5.1 used
    56-59 % with the same voice limits. The NRO and the sound banks differ too, so this is not an exact gain.
- **Launch from the home screen tile.** The same NRO ran at 20.8 fps when a homebrew menu started it (one race of 36 s), and
  at 28.3 fps from the tile. CPU-bound slow frames were 98 against 6 per minute. The cause is not confirmed. A lower CPU
  clock would fit, but the clocks of the slow run were not recorded.
