#!/usr/bin/env python3
"""Copy a SPIR-V module without some OpDecorate decorations (default: NoContraction = 42), to see
what NAK makes of the same shader without them. Usage: strip_nocontraction.py in.spv out.spv [id...]
(Invariant = 18)."""
import struct
import sys

data = open(sys.argv[1], "rb").read()
n = len(data) // 4
words = list(struct.unpack("<%dI" % n, data[: n * 4]))
out = words[:5]
drop = {int(a) for a in sys.argv[3:]} or {42}
i, removed = 5, 0
while i < n:
    op, count = words[i] & 0xFFFF, words[i] >> 16
    if op == 71 and count >= 3 and words[i + 2] in drop:  # OpDecorate
        removed += 1
    else:
        out.extend(words[i : i + count])
    i += count
open(sys.argv[2], "wb").write(struct.pack("<%dI" % len(out), *out))
print("removed %d decorations" % removed, file=sys.stderr)
