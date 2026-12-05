# Plain-gdb (no Python in devkitA64's gdb) thread dump of the running FM4 port: every thread's pc,
# lr and x29 frame chain as raw addresses; symbolize offline with addr2line against the matching ELF
# using the module base from "monitor get info". Usage (build image, host network):
#   aarch64-none-elf-gdb -q -batch -ex "set \$pid=<hbloader pid>" -ex "set \$console=\"<console>:22225\"" -x tools/gdb-console-walk.gdb
# (<console> is the console IP, FM4_CONSOLE in tools/local.env; gdb cannot read env vars).
# Get the pid first: aarch64-none-elf-gdb -q -batch -ex "target extended-remote <console>:22225" -ex "info os processes"
set pagination off
set confirm off
define walk
  printf "pc %lx lr %lx sp %lx\n", $pc, $lr, $sp
  set $f = $x29
  set $i = 0
  while $f != 0 && $i < 24
    printf "  ret %lx\n", *(unsigned long *)($f + 8)
    set $f = *(unsigned long *)$f
    set $i = $i + 1
  end
end
eval "target extended-remote %s", $console
eval "attach %d", $pid
monitor get info
info threads
thread apply all -c walk
detach
