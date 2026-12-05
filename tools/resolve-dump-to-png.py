#!/usr/bin/env python3
"""Turn FH1/FM4 resolve dumps (fh1_resolve_dump_dir: raw guest texture bytes, 32 bpp, 32x32
tiled, big-endian words) into PNGs and print per-file statistics.
Usage: resolve-dump-to-png.py <dump.bin> <pitch> <out.png> [depth]
2_10_10_10 colour by default; "depth" shows the top 24 bits as grey."""
import struct
import sys
import zlib


def tiled_offset(x, y, pitch, bpp_log2=2):
    pitch = (pitch + 31) & ~31
    macro = ((x >> 5) + (y >> 5) * (pitch >> 5)) << (bpp_log2 + 7)
    micro = ((x & 7) + ((y & 0xE) << 2)) << bpp_log2
    offset = macro + ((micro & ~0xF) << 1) + (micro & 0xF) + ((y & 1) << 4)
    return (((offset & ~0x1FF) << 3) + ((y & 16) << 7) + ((offset & 0x1C0) << 2) +
            (((((y & 8) >> 2) + (x >> 3)) & 3) << 6) + (offset & 0x3F))


def main():
    path, pitch, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    depth = len(sys.argv) > 4 and sys.argv[4] == "depth"
    data = open(path, "rb").read()
    height = len(data) // (pitch * 4)
    words = struct.unpack(f">{len(data) // 4}I", data)
    nonzero = sum(1 for w in words if w)
    print(f"{path}: {pitch}x{height}, non-zero words {100.0 * nonzero / len(words):.1f} %, "
          f"min {min(words):08X} max {max(words):08X}")
    rows = []
    for y in range(height):
        row = bytearray(b"\x00")
        for x in range(pitch):
            i = tiled_offset(x, y, pitch) >> 2
            w = words[i] if i < len(words) else 0  # a dump may end inside its last tile row
            if depth:
                g = (w >> 24) & 0xFF
                row += bytes((g, g, g))
            else:
                row += bytes(((w & 0x3FF) >> 2, ((w >> 10) & 0x3FF) >> 2, ((w >> 20) & 0x3FF) >> 2))
        rows.append(bytes(row))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", pitch, height, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b""))
    open(out, "wb").write(png)


if __name__ == "__main__":
    main()
