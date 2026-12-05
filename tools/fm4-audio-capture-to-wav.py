#!/usr/bin/env python3
"""Convert an audio_capture_file dump to a 16-bit 48000 Hz WAV.

Capture format: frames of 6 channels x 256 samples, big-endian float32, channel after channel.
"""
import argparse
import array
import struct
import sys
import wave

RATE = 48000
CH = 6
N = 256
FRAME_BYTES = CH * N * 4
K = 0.707


def clip16(x):
    return int(max(-1.0, min(1.0, x)) * 32767.0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("capture")
    ap.add_argument("wav")
    ap.add_argument("--channels", type=int, choices=(2, 6), default=2)
    ap.add_argument("--skip-s", type=float, default=0.0)
    ap.add_argument("--length-s", type=float, default=None)
    a = ap.parse_args()

    skip = int(a.skip_s * RATE) // N  # whole frames
    count = None if a.length_s is None else int(a.length_s * RATE) // N
    out = array.array("h")
    peak = 0.0
    frames = 0
    with open(a.capture, "rb") as f:
        f.seek(skip * FRAME_BYTES)
        while count is None or frames < count:
            raw = f.read(FRAME_BYTES)
            if len(raw) < FRAME_BYTES:
                break
            frames += 1
            c = [struct.unpack(">%df" % N, raw[i * N * 4:(i + 1) * N * 4]) for i in range(CH)]
            for ch in c:
                peak = max(peak, max(map(abs, ch)))
            if a.channels == 6:
                for i in range(N):
                    out.extend(clip16(c[k][i]) for k in range(CH))
            else:
                # Channel order assumed: FL, FR, C, LFE, SL, SR (LFE dropped).
                for i in range(N):
                    out.append(clip16(c[0][i] + K * c[2][i] + K * c[4][i]))
                    out.append(clip16(c[1][i] + K * c[2][i] + K * c[5][i]))
    if sys.byteorder == "big":
        out.byteswap()
    with wave.open(a.wav, "wb") as w:
        w.setnchannels(a.channels)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(out.tobytes())
    print("frames read: %d, duration: %.3f s, peak: %.4f" % (frames, frames * N / RATE, peak))


if __name__ == "__main__":
    main()
