#!/usr/bin/env python3
"""Measurement loop for FM4 on the console through sys-botbase: from the race start, throttle for a
few seconds, rewind (Y) and resume (A), over and over, so every run measures the same stretch of track.

Usage: fm4-start-loop.py SECONDS [GAS_SECONDS]
Restarting the race by hand: PLUS, DOWN, A, A.
"""
import socket
import sys
import time

import fm4_localenv

IP, PORT = fm4_localenv.require("FM4_CONSOLE"), 6000


def main():
    seconds = float(sys.argv[1])
    gas = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0
    s = socket.create_connection((IP, PORT), timeout=10)

    def send(line):
        s.sendall(line.encode() + b"\r\n")

    start = time.time()
    laps = 0
    try:
        while time.time() - start < seconds:
            send("press ZR")
            time.sleep(gas)
            send("release ZR")
            send("click Y")
            time.sleep(7.0)  # the rewind takes a varying time before A resumes
            send("click A")
            time.sleep(1.0)
            laps += 1
    finally:
        send("release ZR")
    print(f"{laps} loops in {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
