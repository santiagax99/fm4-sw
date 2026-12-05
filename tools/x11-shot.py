#!/usr/bin/env python3
# Save the root window of an X display as PNG, stdlib only (no xwd/PIL on the build server).
# Usage: DISPLAY=:7 x11-shot.py out.png
import ctypes, struct, sys, zlib

x = ctypes.CDLL("libX11.so.6")
x.XOpenDisplay.restype = ctypes.c_void_p
x.XOpenDisplay.argtypes = [ctypes.c_char_p]
x.XDefaultRootWindow.restype = ctypes.c_ulong
x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
x.XGetImage.restype = ctypes.c_void_p
x.XGetImage.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                        ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int]
x.XDisplayWidth.argtypes = x.XDisplayHeight.argtypes = [ctypes.c_void_p, ctypes.c_int]


class XImage(ctypes.Structure):  # leading fields of Xlib's XImage
    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("xoffset", ctypes.c_int),
                ("format", ctypes.c_int), ("data", ctypes.POINTER(ctypes.c_ubyte)),
                ("byte_order", ctypes.c_int), ("bitmap_unit", ctypes.c_int),
                ("bitmap_bit_order", ctypes.c_int), ("bitmap_pad", ctypes.c_int),
                ("depth", ctypes.c_int), ("bytes_per_line", ctypes.c_int),
                ("bits_per_pixel", ctypes.c_int)]


d = x.XOpenDisplay(None)
if not d:
    sys.exit("cannot open display")
w, h = x.XDisplayWidth(d, 0), x.XDisplayHeight(d, 0)
img = ctypes.cast(x.XGetImage(d, x.XDefaultRootWindow(d), 0, 0, w, h, 0xFFFFFFFF, 2),
                  ctypes.POINTER(XImage)).contents
assert img.bits_per_pixel == 32, img.bits_per_pixel  # shortcut: BGRX only, which both Xvfb and Xorg give at depth 24
raw = ctypes.string_at(img.data, img.bytes_per_line * h)
# BGRX -> RGB per row
out = bytearray()
for y in range(h):
    r = raw[y * img.bytes_per_line:y * img.bytes_per_line + w * 4]
    px = bytearray(w * 3)
    px[0::3], px[1::3], px[2::3] = r[2::4], r[1::4], r[0::4]
    out += b"\0" + px


def chunk(t, b):
    return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))


open(sys.argv[1], "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                              + chunk(b"IDAT", zlib.compress(bytes(out), 6)) + chunk(b"IEND", b""))
