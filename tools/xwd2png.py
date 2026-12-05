#!/usr/bin/env python3
"""Convert the Xvfb framebuffer file (Xvfb -fbdir: XWD, ZPixmap, 24/32 bpp TrueColor) to PNG,
with the standard library only. Usage: xwd2png.py <Xvfb_screen0> <out.png>"""
import struct
import sys
import zlib


def convert(xwd: bytes) -> bytes:
    header = struct.unpack(">25I", xwd[:100])
    header_size, version, pixmap_format, depth, width, height = header[:6]
    byte_order, bits_per_pixel, bytes_per_line = header[7], header[11], header[12]
    red_mask, green_mask, blue_mask = header[14:17]
    ncolors = header[19]
    assert version == 7 and pixmap_format == 2 and bits_per_pixel == 32, header
    data = xwd[header_size + ncolors * 12:]

    def shift(mask: int) -> int:
        return (mask & -mask).bit_length() - 1

    rs, gs, bs = shift(red_mask), shift(green_mask), shift(blue_mask)
    fmt = "<" if byte_order == 0 else ">"
    rows = []
    for y in range(height):
        line = data[y * bytes_per_line:y * bytes_per_line + width * 4]
        pixels = struct.unpack(f"{fmt}{width}I", line)
        row = bytearray(b"\x00")  # PNG filter type: none
        for p in pixels:
            row += bytes(((p & red_mask) >> rs, (p & green_mask) >> gs, (p & blue_mask) >> bs))
        rows.append(bytes(row))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    with open(sys.argv[1], "rb") as f:
        png = convert(f.read())
    with open(sys.argv[2], "wb") as f:
        f.write(png)
