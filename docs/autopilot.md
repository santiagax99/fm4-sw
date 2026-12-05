# Autopilot

The game's own AI driving the player's car for repeatable runs, and its QA notes.

This text was moved verbatim out of the former `docs/PLAN.md`. Section numbers and mentions of "section 7" or "PLAN.md" in old entries refer to that file's old layout. The map is in [README.md](README.md). Entries keep their original order.
New notes on this topic go at the end of this file.

- Nordschleife lap on the Linux reference (autopilot, one 20.76 km lap in 9 min, heaptrack, build
  `out/fm4-linux-heap` = bin-ap):
  - Menu -> race -> menu works: track select after Continue, normal picture.
  - Live heap:

    | Point | heap (MB) |
    |---|---|
    | menus | 583-588 |
    | Nordschleife load | 600-611 |
    | green light | 624 |
    | finish | 627 |
    | menus after the race | 632 |

    So the shared code does not grow along the lap (+3 MB in 9 min).
  - Device memory stays at 520 MB and textures at 63 MB for the whole lap.
  - RSS +60 MB over the lap, in two steps (+17 at dist 0.70, +19 at 0.83). That is guest-memory
    first touches and the driver, not heap.
- **Autopilot: the game's own AI drives the player's car (`fm4_autopilot`, src/autopilot.cpp,
  2026-12-05).** `--fm4_autopilot=true` (off by default). After START RACE no input is needed in
  any view. It replaces the screenshot-based `tools/fm4-autodrive.py`.
  - Mechanism, found by RE and probes:
    - Every human racer (RacingAI::CAICar) also gets an AI driver in racer +2300 (driver factory
      `sub_82A9E110`). Each frame that driver runs a state machine. Its transition function
      `sub_822C8FF0` reads the racer's byte +2208 (set once the racer has finished) and then
      enters the post-finish driving state 0x82A98F58, the cool-down lap driver.
    - The hook at 0x822C915C (the `cmplwi` after `lbz r11,2208(r11)`) shows that byte as set to
      the player's AI driver only. Nothing else in the game sees it, so laps, lap times,
      positions and the race end work normally.
    - Hook 0x82A9E12C (the factory's `cmpwi r10,0`) records the player racer.
    - Dead ends tried first: the control switch (CAICar vtable +16, `sub_82A924F0`, racer +2304)
      sets flags but nothing drives. Building the player as an AI racer did not drive either.
      Writing +2208 directly is cleared by the game every frame.
  - State line, once per second from the hook at 0x8247F7B8 (CNumLapsEndCondition's update):
    `Autopilot: lap L/N, pos P/C, speed S km/h, lap time M:SS.mmm, stuck F s, dist D, gap G s`,
    plus `Autopilot: lap K done in M:SS.mmm` and `Autopilot: stopped for X s` (10 s or more).
    - Sources: participants from `word[[[0x82DC3830]+4]+4]` +104/+108. Per participant: timing
      object +11680 (double at +72 = laps completed = D), racer +14800, CCarDynamics +11600
      (velocity floats at +3088, race clock at +3076). N is the condition's word +4.
    - P = rank by D. Lap time = clock minus the clock at the last line crossing. G = the nearest
      other car's D difference over the player's pace.
    - "stuck" counts the seconds below 10 km/h after the car first moved: no per-car off-track
      counter was found ("DistanceOffTrack" and the OffTrack* names are only stat and tunable
      names).
  - Verified on the Linux reference (:9), 2 laps each, no input after START RACE, never stopped:
    - Bernese Alps Festival, bumper and cockpit, several runs: laps 2:08 and 2:04, P1/12. The race
      ends normally ("YOU PLACED 1st", LAST lap on the HUD).
    - Camino Viejo Full Circuit (2.90 km), cockpit and bumper: laps 1:18-1:21.
    - Catalunya Grand Prix (4.66 km), cockpit and bumper: laps 2:16 and 2:11.
  - Traffic: with OPPONENT DIFFICULTY at EASY (the test save) the player leads alone from the second
    corner. Raise the opponent difficulty in the pre-race Assists & Difficulty menu of a test save for
    runs that need the player in traffic. Never change the console save.
    - With it (PROFESSIONAL, EASY + 3 steps) a car is within 2 s of the player in 100% of the race
      samples on all three tracks. Finishing places: Camino Viejo P3. Festival and Catalunya P1 with
      P2 0.2-0.9 s behind, because in Quick Race the player starts from grid P1-P2, not from the
      back. Festival at HARD: P3.
- **QA, autopilot (fm4-static-recomp 29b8295, crash triage, 2026-12-05): GO for the
  default (off).**
  - Hooks with fm4_autopilot = false:
    - `Fm4AutopilotFactoryHuman` (0x82A9E12C) always records the player racer: one register
      compare and an atomic store, once per racer at race load. No memory read, no log.
    - `Fm4AutopilotDriverFinished` (0x822C915C) and `Fm4AutopilotLapCondition` (0x8247F7B8)
      return right after the cvar check. `REXCVAR_GET` is a static-storage accessor.
    - Regression run with it off (shared binary 02d1aa20, Bernese Alps, Disc 1): 2 race
      entries, no crash, no `Unhandled`, zero "Autopilot" log lines. The car stays on the grid
      under player control, and the HUD is unchanged.
  - With it on (HEAD build c92d2d71, xma_lazy_decoder_state=false, test save):
    - it finished 2 laps (2:07.535 and 2:04.094, 1st of 12, stuck 0 s);
    - POST-RACE showed "YOU PLACED 1st", and RACE RESULTS listed User 1st, best 2:04.468, total
      4:14.684;
    - Continue returned to track select.
    - The save changed like a normal finished race: ForzaProfile and PlayerDatabase. It also
      gained ghosts/ghost_240_5 (time and drift ghosts of the clean lap). So with it on, the AI's
      laps become the profile's records and ghosts: keep it off on the user's real save.
  - Notes, not blockers:
    - `InGuest` checks the address range only, not that the page is mapped. With it on, a stale
      participant pointer (race teardown) could fault in the lap-condition hook. A
      committed-page check like `GuestPageCommitted` in xmem_lzx.cpp would close that.
    - The lap-condition state is unsynchronised, but it is only logging state and runs on one
      thread.
    - The per-frame cost with it on is one steady_clock read per lap-condition update, plus the
      once-per-second read of at most 32 participants.
- **Autopilot in traffic: `fm4_autopilot_start_delay` (2026-12-05).** Shared Linux binary md5
  963c87d1.
  - `--fm4_autopilot_start_delay=N` (seconds, default 0). The player's AI driver gets the car only
    N s after the race start. "Green" is the first state-line tick in which another car's laps double
    grows by more than 0.001. Until then the car waits on the grid, so the pack passes it.
  - The state line gains `gap G s` (the nearest car either side) and `ahead A s` (the nearest car
    ahead), both in seconds at the player's pace from the laps doubles. -1.0 means none or unknown.
    There are new event lines `race start seen` and `the AI takes the car after N s`.
  - Recommended for runs that need cars in view (with the mirror off, cars behind are not drawn):
    `--fm4_autopilot=true --fm4_autopilot_start_delay=8`, with a test save
    (opponent difficulty PROFESSIONAL).
  - Results, 2 laps, stuck 0 s:

    | track, view | place at finish | a car within 2 s | a car ahead within 2 s | laps |
    |---|---|---|---|---|
    | Bernese Alps Festival, bumper | P3 | 100% | 99% | 2:07.3, 2:06.1 |
    | Catalunya GP, cockpit | P3 | 100% | 97% | 2:17.6, 2:11.2 |

- **Committed-page check for the autopilot's lap hook (crash triage, 2026-12-05):
  commit-ready.**
  - `Fm4AutopilotLapCondition` follows guest pointers through the participant manager, holder,
    vector, participant array, timing and dynamics objects. Every such read now passes
    `Readable()`: the range check plus committed first and last pages (`GuestPageCommitted`, as in
    xmem_lzx.cpp). A stale pointer at race teardown therefore returns early instead of faulting.
    The fixed-address global and the live condition object stay on the range check.
    `DriverFinished` and `FactoryHuman` are unchanged: the game itself just read those objects,
    and DriverFinished runs every frame.
  - The fm4_autopilot description now warns: "Do not enable on a real career save: AI laps are
    recorded as the profile's records and ghosts."
  - Verified on the Linux reference, build 62a6c94b (HEAD 29b8295 plus this diff):
    - autopilot on: 2 race entries, each quit mid-race (the teardown path), 248 state lines, no
      `Unhandled`, no core;
    - autopilot off: 2 race entries, 0 autopilot lines, no `Unhandled`, no core.
  - Diff (applies cleanly to 29b8295): `autopilot-committed-page-check.diff`.
    The working tree's autopilot.cpp also carries uncommitted
    `fm4_autopilot_start_delay` work. That work's own off path still starts with the cvar check.
- **Race camera from game memory: `cam` field and `fm4_race_camera` (src/race_camera.cpp,
  2026-12-05).** Shared Linux binary md5 34d19421.
  - The race camera manager (272 bytes, built by `sub_82691EF8`) holds 20 camera objects at
    +16 + 4*i. Word +8 is the active slot and word +12 the active camera. `sub_82687860(manager,
    slot, ...)` switches cameras.
  - Slots: 0 chase_near (CCamFollowLow), 1 chase_far (CCamFollowHigh), 2 cockpit (CCamDriver),
    3 hood, 4 bumper (CCamBumperHigh), 15 countdown (C321Camera), 12-14 tsc (replay track-side
    cameras), 19 rear_view (the mirror). BACK cycles bumper, chase_near, chase_far, cockpit, hood.
  - The autopilot state line ends with `, cam V`. Verified once against screenshots: six BACK
    presses gave bumper, chase_near, chase_far, cockpit, hood, bumper in both the log and the
    picture.
  - `--fm4_race_camera=bumper|hood|cockpit|chase_near|chase_far` (default empty = the profile's
    choice) replaces the view chosen when the countdown camera (slot 15) hands over, so runs do not
    depend on the profile. BACK still works afterwards. Verified: "race start view bumper forced to
    cockpit", then 130 of 130 race samples cockpit.
  - Hooks: 0x82691EF8 (constructor entry, records the manager) and 0x82687860 (set-camera entry,
    r4 = the slot).
  - Off check (fm4_autopilot off, fm4_race_camera empty): a race with six BACK presses gave 0
    autopilot lines, no `Unhandled`, and a normal exit.
