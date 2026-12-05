# gdb script: let every SIGSEGV through (.NET and Ryujinx's memory tracking use them), remember
# the last ones with a short native backtrace, and print them when the process dies.
# Usage: gdb -q -batch -x tools/gdb-last-segv.py --args <program> <args>
import gdb

gdb.execute("set pagination off")
gdb.execute("handle SIGSEGV stop nopass noprint")
for sig in ("SIGUSR1", "SIGUSR2", "SIGPIPE", "SIG34", "SIG35", "SIG36"):
    gdb.execute(f"handle {sig} nostop noprint pass")

recent = []


def frames(limit=8):
    out, frame = [], gdb.newest_frame()
    while frame is not None and len(out) < limit:
        name = frame.name()
        if name is None:
            sym = gdb.execute(f"info symbol {frame.pc():#x}", to_string=True).strip()
            name = sym if "No symbol" not in sym else "??"
        out.append(f"{frame.pc():#x} {name}")
        try:
            frame = frame.older()
        except gdb.error:
            break
    return out


def on_stop(event):
    if isinstance(event, gdb.SignalEvent) and event.stop_signal == "SIGSEGV":
        thread = gdb.selected_thread()
        recent.append(f"thread {thread.num} '{thread.name}':\n    " + "\n    ".join(frames()))
        del recent[:-12]
        # Deliver it: the runtime's handler decides whether it was fatal.
        gdb.post_event(lambda: gdb.execute("signal SIGSEGV"))


def on_exit(event):
    print("==== last SIGSEGVs before exit ====")
    print("\n".join(recent))


gdb.events.stop.connect(on_stop)
gdb.events.exited.connect(on_exit)
gdb.execute("run")
