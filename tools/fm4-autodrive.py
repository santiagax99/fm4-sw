#!/usr/bin/env python3
"""Drive FM4 on the console through sys-botbase by following the game's racing line.

Each step takes a screenshot (pixelPeek), shrinks it to 160x90 with ffmpeg, finds the racing line's
arrows (green / yellow / red) on the road ahead of the hood, steers the left stick toward them and
uses the colour for throttle (ZR) or brake (ZL). Needs the hood or bumper camera and the racing line on.

Usage: fm4-autodrive.py SECONDS [SHOT_DIR]   (screenshots every 15 s go to SHOT_DIR)
"""
import socket
import subprocess
import sys
import time

import fm4_localenv

IP, PORT = fm4_localenv.require("FM4_CONSOLE"), 6000
W, H = 320, 180
ROWS = range(74, 128)  # road ahead: from the far racing line arrows down to just above the hood
GAIN = 1.6


class Bot:
    def __init__(self):
        self.s = socket.create_connection((IP, PORT), timeout=10)
        self.held = set()

    def send(self, line):
        self.s.sendall(line.encode() + b"\r\n")

    def peek(self):
        self.send("pixelPeek")
        data = b""
        while not data.endswith(b"\n"):
            chunk = self.s.recv(1 << 20)
            if not chunk:
                break
            data += chunk
        return bytes.fromhex(data.strip().decode())

    def hold(self, button, on):
        if on and button not in self.held:
            self.send(f"press {button}")
            self.held.add(button)
        elif not on and button in self.held:
            self.send(f"release {button}")
            self.held.discard(button)

    def stick(self, x):
        self.send(f"setStick LEFT {int(max(-1.0, min(1.0, x)) * 32767)} 0")


def pixels(jpeg):
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "image2pipe", "-i", "-", "-vf", f"scale={W}:{H}",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        input=jpeg, capture_output=True, check=True).stdout
    return raw


def line(raw):
    """Centre x (0..1) of the racing line in the road band, and its green/yellow/red pixel counts."""
    xs, g, y, r = [], 0, 0, 0
    for row in ROWS:
        base = row * W * 3
        for col in range(W):
            R, G, B = raw[base + col * 3:base + col * 3 + 3]
            # The arrows are dim (green about 60,113,65 on the console's screenshots).
            if G > 60 and G > R + 22 and G > B + 15:
                g += 1
            elif R > 150 and G > 120 and B < 90 and R - B > 80:
                y += 1
            elif R > 140 and G < 90 and B < 90 and R > G + 60:
                r += 1
            else:
                continue
            xs.append(col)
    return (sum(xs) / len(xs) / W if xs else None), g, y, r


def road(raw):
    """Centre x (0..1) of the light, unsaturated road surface in the band (textures at 64 px make
    the asphalt almost white), or None."""
    xs = []
    for row in ROWS:
        base = row * W * 3
        for col in range(W):
            R, G, B = raw[base + col * 3:base + col * 3 + 3]
            if min(R, G, B) > 170 and max(R, G, B) - min(R, G, B) < 25:
                xs.append(col)
    return sum(xs) / len(xs) / W if len(xs) > 40 else None


def rewind(bot):
    """Rewind (Y) a few seconds and resume from there (A: the rewind screen waits for it)."""
    bot.hold("ZR", False)
    bot.hold("ZL", False)
    bot.stick(0)
    bot.send("click Y")
    time.sleep(2.0)
    bot.send("click A")
    time.sleep(1.0)


def frame_diff(a, b):
    """Mean absolute difference of two raw frames, sampled."""
    if not a or not b or len(a) != len(b):
        return 255
    step = 97
    return sum(abs(a[i] - b[i]) for i in range(0, len(a), step)) / (len(a) // step)


def main():
    seconds = float(sys.argv[1])
    shots = sys.argv[2] if len(sys.argv) > 2 else None
    bot = Bot()
    start = last_shot = time.time()
    lost = 0
    still = 0
    prev = None
    try:
        while time.time() - start < seconds:
            jpeg = bot.peek()
            now = time.time()
            if shots and now - last_shot >= 15:
                open(f"{shots}/drive-{int(now - start):03d}.jpg", "wb").write(jpeg)
                last_shot = now
            raw = pixels(jpeg)
            # Stuck against something (or paused): the picture hardly changes while throttling.
            still = still + 1 if frame_diff(raw, prev) < 2.5 else 0
            prev = raw
            if still >= 4:
                rewind(bot)
                still = 0
                prev = None
                print(f"{now - start:6.1f}s frame still, REWIND", flush=True)
                continue
            cx, g, y, r = line(raw)
            if cx is None or g + y + r < 8:
                lost += 1
                rx = None  # the light-surface fallback steered into snow banks: go straight
                bot.stick(0)
                bot.hold("ZL", False)
                bot.hold("ZR", True)
                state = f"line lost {lost}, road {rx:.2f}" if rx is not None else f"line lost {lost}"
                if lost >= 6:
                    # Off the line for about 3 s: rewind (Y) back onto the track; the throttle resumes.
                    bot.hold("ZR", False)
                    rewind(bot)
                    lost = 0
                    state += ", REWIND"
            else:
                lost = 0
                bot.stick((cx - 0.5) * 2 * GAIN)
                brake = r > g + y
                bot.hold("ZL", brake)
                bot.hold("ZR", not brake)
                state = f"cx {cx:.2f} g{g} y{y} r{r} {'BRAKE' if brake else 'gas'}"
            print(f"{now - start:6.1f}s {state}", flush=True)
    finally:
        bot.hold("ZR", False)
        bot.hold("ZL", False)
        bot.stick(0)


if __name__ == "__main__":
    main()
