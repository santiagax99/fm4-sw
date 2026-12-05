#!/bin/bash
# Reference A/B: run the Linux build into the race once per option set, keep a screenshot every
# 10 s and the log of each run. Usage: fm4-linux-ab.sh name1 "opts1" name2 "opts2" ...
P=$HOME/fm4-switch; RUN=$P/out/fm4-linux-run; AB=$P/out/ref-ab; mkdir -p "$AB"
while [ $# -ge 2 ]; do
  name=$1; opts=$2; shift 2
  before=$(wc -l < "$RUN/game.log" 2>/dev/null || echo 0)
  "$P/tools/fm4-linux-run.sh" 135 --fh1_native_stats_frames=150 --fh1_native_gpu_profile=true $opts &
  pid=$!
  # A screenshot every 10 s ($name-010.png ...), to see where a run stops; the 115 s one stays $name.png.
  for t in $(seq 10 10 130); do
    sleep 10; kill -0 $pid 2>/dev/null || break
    python3 "$P/tools/xwd2png.py" "$RUN/Xvfb_screen0" "$AB/$name-$(printf %03d $t).png" 2>/dev/null
    [ $t = 110 ] && cp "$AB/$name-110.png" "$AB/$name.png"
  done
  wait $pid
  tail -n +$((before + 1)) "$RUN/game.log" > "$AB/$name.log"; cp "$RUN/run.log" "$AB/$name.run.log"
done
echo done > "$AB/done"
