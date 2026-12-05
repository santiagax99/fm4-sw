#!/usr/bin/env python3
"""One FM4 console run through sys-botbase: wake, launch from hbmenu (FM4 starred first), pass the
title (and the attract video) and the brightness screen, wait for the race, pick the camera, then
either stand still or run the throttle/rewind loop, close the game and fetch the logs.

Usage: fm4-console-cycle.py RUN_NUMBER SECONDS [--loop] [--camera N]
  --camera N: MINUS presses from the start view (cockpit): 1 hood, 2 bumper (default), 3 chase near.
Logs go to out/console-runNN/ (the newest game log and rex/rex_profile.log). Needs out/ftpsrv-login.txt.
"""
import argparse
import os
import socket
import subprocess
import sys
import time

import fm4_localenv

IP, PORT = fm4_localenv.require("FM4_CONSOLE"), 6000
ROOT = os.path.expanduser("~/Projects/fm4-switch")


class Bot:
    def __init__(self):
        self.s = socket.create_connection((IP, PORT), timeout=10)

    def send(self, line):
        self.s.sendall(line.encode() + b"\r\n")

    def click(self, button, after=0.3):
        self.send(f"click {button}")
        time.sleep(after)

    def peek(self):
        """Screenshot size in bytes (and the bytes): screens are told apart by their JPEG size."""
        self.send("pixelPeek")
        data = b""
        while not data.endswith(b"\n"):
            chunk = self.s.recv(1 << 20)
            if not chunk:
                break
            data += chunk
        jpeg = bytes.fromhex(data.strip().decode() or "")
        return len(jpeg), jpeg


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def wait_for(bot, test, timeout, what, step=3.0):
    end = time.time() + timeout
    while time.time() < end:
        size, _ = bot.peek()
        if test(size):
            return size
        time.sleep(step)
    raise SystemExit(f"timed out waiting for {what}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=int)
    ap.add_argument("seconds", type=float)
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--camera", type=int, default=2)
    a = ap.parse_args()
    bot = Bot()

    size, _ = bot.peek()
    if size < 30000:  # black: asleep
        log("waking the console")
        bot.click("HOME", 2.5)
        bot.click("A", 1.5)
        for _ in range(3):
            bot.click("A", 0.3)
        time.sleep(2.0)
    size, _ = bot.peek()
    if not 160000 < size < 200000:
        raise SystemExit(f"not on the HOME menu (screenshot {size} bytes)")

    log("launching hbmenu and FM4")
    bot.send("press R")
    time.sleep(0.3)
    bot.click("A", 4.0)
    bot.send("release R")
    time.sleep(3.0)
    bot.click("A", 20.0)  # FM4 is the first, starred entry

    # Title, then A until the brightness screen (40-60 KB) shows; an A that lands on the
    # attract video only skips it.
    wait_for(bot, lambda s: s > 90000, 60, "the title screen")
    for attempt in range(6):
        bot.click("A", 6.0)
        size, _ = bot.peek()
        if 40000 < size < 60000:
            break
    else:
        raise SystemExit("brightness screen not reached")
    log("brightness screen, loading the race")
    bot.click("A", 45.0)
    wait_for(bot, lambda s: s > 120000, 60, "the race")
    for _ in range(a.camera):
        bot.click("MINUS", 1.0)

    log(f"run {a.run}: {'loop' if a.loop else 'standing'} for {a.seconds:.0f} s")
    end = time.time() + a.seconds
    while time.time() < end:
        if a.loop:
            bot.send("press ZR")
            time.sleep(5.0)
            bot.send("release ZR")
            bot.click("Y", 7.0)
            bot.click("A", 1.0)
        else:
            time.sleep(min(10.0, end - time.time()))

    log("closing the game")
    bot.click("HOME", 2.0)
    bot.click("X", 1.5)
    bot.click("A", 3.0)

    out = os.path.join(ROOT, "out", f"console-run{a.run}")
    os.makedirs(os.path.join(out, "rex"), exist_ok=True)
    fetch = f"""
cd {ROOT}; . <(sed -E 's/^(user|pass)=/FTP_\\U\\1=/' out/ftpsrv-login.txt)
B=ftp://{IP}:5000/switch/fm4/logs
L=$(timeout 30 curl -s -u "$FTP_USER:$FTP_PASS" --list-only $B/ | grep '^fm4_static_recomp_.*\\.log' | sort | tail -1)
timeout 120 curl -s -u "$FTP_USER:$FTP_PASS" $B/$L -o {out}/$L
timeout 120 curl -s -u "$FTP_USER:$FTP_PASS" $B/rex/rex_profile.log -o {out}/rex/rex_profile.log
echo $L
"""
    name = subprocess.run(["bash", "-c", fetch], capture_output=True, text=True).stdout.strip()
    log(f"logs in {out} ({name})")


if __name__ == "__main__":
    main()
