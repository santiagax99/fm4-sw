#!/bin/bash
# Run the fm4_render_size reference copy (fm4-linux-run-res.sh) and keep a screenshot every 5 s
# and the process RSS in MB at each screenshot (rss.txt).
# Usage: [TIMES="s1 s2 ..."] [LIMIT=seconds] fm4-linux-shots-res.sh name [--option=value ...]. Output: out/ref-res/<name>/NNN.png, log.
P=$HOME/fm4-switch; RUN=$P/out/fm4-linux-run-res; OUT=$P/out/ref-res/$1; shift
mkdir -p "$OUT"; rm -f "$OUT"/*.png "$OUT/rss.txt" "$RUN/game.log"
"$P/tools/fm4-linux-run-res.sh" ${LIMIT:-130} "$@" &
prev=0
for t in ${TIMES:-1 2 3 4 $(seq 5 5 125)}; do
  sleep $((t - prev)); prev=$t; python3 "$P/tools/xwd2png.py" "$RUN/Xvfb_screen0" "$OUT/$(printf %03d $t).png" 2>/dev/null
  pid=$(pgrep -f "^$P/out/fm4-linux-res/fm4_static_recomp" | head -1)
  [ -n "$pid" ] && echo "$t $(awk '/VmRSS/ {print int($2/1024)}' /proc/$pid/status)" >> "$OUT/rss.txt"
done
wait
cp "$RUN/game.log" "$OUT/game.log"; cp "$RUN/run.log" "$OUT/run.log"
