#!/usr/bin/env python3
"""Convert the XMA sound banks (FMOD FSB4) of your own game copy to 16 bit PCM.

The game then mixes these sounds without the XMA decoder. The banks grow by about 7.5 times.

Usage: fm4-audio-to-pcm.py MEDIA_DIR OUT_DIR [PATH ...]
  MEDIA_DIR  the game's Media folder (read only)
  OUT_DIR    a new folder. It receives the converted banks with the same relative paths.
  PATH       folders or banks below MEDIA_DIR (default: audio/cars audio/Collisions audio/tracks)

Banks that hold PCM already are skipped. Needs ffmpeg with the xma2 decoder.
Keep the original banks: copy OUT_DIR over the Media folder to use the result, copy them back to undo it.
"""
import argparse
import os
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor

XMA_MODES = 0x1000000 | 0x100000
PCM16, SIGNED, MONO, STEREO = 0x10, 0x100, 0x20, 0x40
BIG_ENDIAN, SHORT_HEADERS = 0x08, 0x02  # bank flags
SAMPLE = struct.Struct("<H30sIIIIIi")  # header size, name, samples, bytes, loop start, loop end, mode, rate
DEFAULT_PATHS = ["audio/cars", "audio/Collisions", "audio/tracks"]


def decode(data, rate, channels, samples):
    """XMA2 packets -> big endian 16 bit PCM, through a RIFF header that ffmpeg understands."""
    blocks = (len(data) + 65535) // 65536
    ext = struct.pack("<HIIIIIIIBBH", 1, 3 if channels == 2 else 4, samples, 65536, 0, samples, 0, 0, 0, 4, blocks)
    fmt = struct.pack("<HHIIHHH", 0x166, channels, rate, 0, 2048, 16, len(ext)) + ext
    riff = b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
    return subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "s16be", "pipe:1"],
                          input=b"RIFF" + struct.pack("<I", len(riff)) + riff, capture_output=True)


def convert(bank, source):
    """One FSB4 bank -> the same bank in PCM, or None if it holds no XMA."""
    if bank[:4] != b"FSB4":
        raise ValueError(f"{source}: not an FSB4 bank")
    count, headers_size, _, version, flags = struct.unpack_from("<5I", bank, 4)
    if flags & SHORT_HEADERS:
        raise ValueError(f"{source}: short sample headers are not supported")
    at, data_at, headers, data, converted = 48, 48 + headers_size, b"", b"", 0
    for _ in range(count):
        size, name, samples, length, loop_start, loop_end, mode, rate = SAMPLE.unpack_from(bank, at)
        channels, = struct.unpack_from("<H", bank, at + 62)
        if mode & XMA_MODES:
            result = decode(bank[data_at:data_at + length], rate, channels, samples)
            # ffmpeg can note a timestamp of its raw output. The sample count is the real check.
            if len(result.stdout) != samples * 2 * channels:
                raise ValueError(f"{source}: {name.rstrip(bytes(1)).decode()}: {len(result.stdout) // (2 * channels)} of "
                                 f"{samples} samples decoded. {result.stderr.decode(errors='replace').strip()[:200]}")
            pcm = result.stdout + bytes(-len(result.stdout) % 32)
            mode = mode & ~XMA_MODES | PCM16 | SIGNED | (STEREO if channels == 2 else MONO)
            # The PCM header is the first 80 bytes. An XMA header has a seek table after them.
            headers += SAMPLE.pack(80, name, samples, len(pcm), loop_start, loop_end, mode, rate) + bank[at + 56:at + 80]
            data += pcm
            converted += 1
        at += size
        data_at += length
    if not converted:
        return None
    if converted != count:
        raise ValueError(f"{source}: XMA and other formats in one bank are not supported")
    headers += bytes(-(48 + len(headers)) % 32)
    return struct.pack("<4s5I", b"FSB4", count, len(headers), len(data), version, flags | BIG_ENDIAN) \
        + bank[24:48] + headers + data


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("media")
    parser.add_argument("out")
    parser.add_argument("paths", nargs="*", default=DEFAULT_PATHS)
    args = parser.parse_args()
    media, out = os.path.realpath(args.media), os.path.realpath(args.out)
    if os.path.commonpath([media, out]) == media:
        parser.error("OUT_DIR must be outside MEDIA_DIR, so that the original banks stay")

    banks = []
    for path in args.paths:
        full = os.path.join(media, path)
        if not os.path.exists(full):
            parser.error(f"{full} does not exist")
        banks += [full] if os.path.isfile(full) else \
            [os.path.join(d, f) for d, _, files in os.walk(full) for f in files if f.lower().endswith(".fsb")]

    def job(source):
        with open(source, "rb") as f:
            bank = f.read()
        pcm = convert(bank, source)
        if pcm is None:
            return 0, 0
        target = os.path.join(out, os.path.relpath(source, media))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(pcm)
        return len(bank), len(pcm)

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        sizes = [s for s in pool.map(job, sorted(banks)) if s[1]]
    print(f"{len(sizes)} banks converted, {len(banks) - len(sizes)} skipped (PCM already), "
          f"{sum(s[0] for s in sizes) / 1e6:.1f} MB -> {sum(s[1] for s in sizes) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
