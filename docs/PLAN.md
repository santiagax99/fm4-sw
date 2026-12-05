# FM4 on Nintendo Switch: porting plan (index)

Goal: run Forza Motorsport 4 (Xbox 360) as native Switch homebrew (`.nro` under Atmosphère),
built from the player's own disc, based on
[i2kiselev/fm4-static-recomp](https://github.com/i2kiselev/fm4-static-recomp).

This file used to hold the whole engineering log (about 3000 lines). We split it by topic and moved the text verbatim. Start at [README.md](README.md) (the map). New notes go into the topic files below.

| Topic file | Contents |
|---|---|
| [status.md](status.md), [status.json](status.json) | Current numbers, open items, milestones |
| [architecture.md](architecture.md) | Prior art, pinned bases, what the Horizon layer covers |
| [build.md](build.md) | Build machine, local patches, M1 (SDK) and M2 (NRO), what the user must supply |
| [performance.md](performance.md) | GPU, CPU, native audio and math, shaders, ZCULL, transfers, calibration |
| [memory.md](memory.md) | Heap, headroom, NVK cache, LZX, XMA |
| [stability.md](stability.md) | Crashes, hangs and their fixes |
| [autopilot.md](autopilot.md) | The game's AI driving the player's car for repeatable runs |
| [history.md](history.md) | Emulator bring-up, merge audit and other dated notes |
