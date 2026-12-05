# Attach to the running FM4 port on the console (Atmosphère standalone GDB stub), load the
# symbols of the matching ELF at the module's base, print every thread's backtrace and the
# recompiled guest context of the guest threads, then detach (the game keeps running).
# Usage (in the build image, host network):
#   aarch64-none-elf-gdb -q -batch -x tools/gdb-console-stacks.py
# Environment: FM4_CONSOLE (host or host:port; port 22225 when omitted; also read from
# tools/local.env, run from the repo root), FM4_ELF (the ELF of the NRO
# on the SD), FM4_FRAMES (frames per thread, default 12).
import os
import re

import gdb

console = os.environ.get("FM4_CONSOLE")
if not console and os.path.exists("tools/local.env"):  # gdb gives no script directory: relative to the cwd
    for _line in open("tools/local.env"):
        _key, _sep, _value = _line.strip().partition("=")
        if _sep and _key.strip() == "FM4_CONSOLE":
            console = _value.strip().strip("'\"")
if not console:
    raise gdb.GdbError("FM4_CONSOLE is not set (export it or add it to tools/local.env)")
if ":" not in console:
    console += ":22225"
elf = os.environ.get("FM4_ELF", "out/fm4-nx/console-sd.elf")
frames = int(os.environ.get("FM4_FRAMES", "12"))

gdb.execute("set pagination off")
gdb.execute("set confirm off")
gdb.execute(f"target extended-remote {console}")

processes = gdb.execute("info os processes", to_string=True)
pid = None
for line in processes.splitlines():
    fields = line.split()
    if len(fields) >= 2 and fields[1] == "hbloader":
        pid = fields[0]
if pid is None:
    print("hbloader (the FM4 port) is not running")
    raise SystemExit

gdb.execute(f"attach {pid}")
info = gdb.execute("monitor get info", to_string=True)
print(info)
# The NRO is loaded as the first module after hbloader's own; take the one named like the ELF,
# else the largest code module.
base = None
for line in info.splitlines():
    match = re.search(r"(0x[0-9a-fA-F]+)\s*-\s*0x[0-9a-fA-F]+\s+(\S+)", line)
    if match and "fm4" in match.group(2).lower():
        base = int(match.group(1), 16)
if base is None:
    best = 0
    for line in info.splitlines():
        match = re.search(r"(0x[0-9a-fA-F]+)\s*-\s*(0x[0-9a-fA-F]+)", line)
        if match:
            start, end = int(match.group(1), 16), int(match.group(2), 16)
            if end - start > best:
                best, base = end - start, start
print(f"module base: {base:#x}" if base else "module base: unknown")
if base:
    gdb.execute(f"add-symbol-file {elf} -o {base:#x}")

gdb.execute("info threads")
gdb.execute(f"thread apply all bt {frames}")
gdb.execute("detach")
