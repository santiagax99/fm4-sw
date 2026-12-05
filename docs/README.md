# Documentation map

Read order for a new reader or agent: this file, then [status.md](status.md), then the topic you need.
Each file is plain Markdown. Search it by keyword instead of loading it whole (performance.md is the largest).

| File | Use it for |
|---|---|
| [status.md](status.md) / [status.json](status.json) | Current console numbers, open items, milestones. `status.json` is the machine-readable copy. Keep both updated together at milestones |
| [architecture.md](architecture.md) | Why this works: prior art, pinned upstream bases, what the Horizon (Switch) layer covers |
| [build.md](build.md) | Build machine, local patches, how the SDK (M1) and the NRO (M2) are built, SD card layout, what you must supply |
| [performance.md](performance.md) | GPU, CPU, native audio and math, NAK shader specialization, ZCULL, EDRAM transfers, frame pacing, calibration against the Linux reference |
| [memory.md](memory.md) | The 4 GB budget: heap growth, allocation census, NVK buffer cache, lazy XMA, LZX, headroom projections |
| [stability.md](stability.md) | Crashes and hangs with root causes and fixes |
| [autopilot.md](autopilot.md) | `fm4_autopilot`: the mechanism, the state line, QA notes |
| [history.md](history.md) | Emulator bring-up (Eden, Ryujinx), merge audit and other dated notes |
| [PLAN.md](PLAN.md) | Short index of the above (the former single log) |
| [dropped-masseffect-hunks.log](dropped-masseffect-hunks.log) | masseffect-nx hunks left out of the SDK merge as game-specific tuning |

## Conventions

- The topic files were split out of the former `PLAN.md` verbatim. References such as "section 7" or
  "PLAN.md" inside old entries point to that file's old layout. Use the table above to find the topic.
- New notes: append to the topic file they belong to (newest last). Write English only. Do not put game
  data, keys, saves or host addresses into the docs. Use `<build-server>` and `<console>`.
- Run data (logs, screenshots, result folders under `out/`) is not published. Quote the numbers in the docs instead.

## Where things are

| Question | File |
|---|---|
| Which upstream revisions, in what order are patches applied? | [build.md](build.md), [../README.md](../README.md#building-from-scratch) |
| Which config produced the best console frame rate? | [performance.md](performance.md), [status.md](status.md) |
| Why did the race crash after N minutes? | [memory.md](memory.md), [stability.md](stability.md) |
| How do I drive a whole lap without input? | [autopilot.md](autopilot.md), [../tools/README.md](../tools/README.md) |
| What do the scripts in tools/ do? | [../tools/README.md](../tools/README.md) |
