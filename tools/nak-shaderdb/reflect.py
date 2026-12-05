#!/usr/bin/env python3
"""Descriptor layout of a SPIR-V module for nak_compile.c: one line per binding,
"set binding type count" (type: Vulkan VkDescriptorType number), and "push SIZE".
Usage: reflect.py shader.spv > layout.txt"""
import struct
import sys

words = open(sys.argv[1], "rb").read()
n = len(words) // 4
w = struct.unpack("<%dI" % n, words[: n * 4])
assert w[0] == 0x07230203, "not SPIR-V"
types, ptrs, variables, consts = {}, {}, [], {}
dset, dbind, block, bufferblock = {}, {}, set(), set()
i = 5
while i < n:
    op, cnt = w[i] & 0xFFFF, w[i] >> 16
    a = w[i + 1 : i + cnt]
    if op == 71:  # OpDecorate
        if a[1] == 34: dset[a[0]] = a[2]
        elif a[1] == 33: dbind[a[0]] = a[2]
        elif a[1] == 2: block.add(a[0])
        elif a[1] == 3: bufferblock.add(a[0])
    elif op == 25: types[a[0]] = ("image", a[2], a[6])  # dim, sampled
    elif op == 26: types[a[0]] = ("sampler",)
    elif op == 27: types[a[0]] = ("sampledimage",)
    elif op == 28: types[a[0]] = ("array", a[1], a[2])
    elif op == 29: types[a[0]] = ("rtarray", a[1])
    elif op == 30: types[a[0]] = ("struct",)
    elif op == 32: ptrs[a[0]] = (a[1], a[2])  # storage class, pointee
    elif op == 43: consts[a[1]] = a[2]  # OpConstant
    elif op == 59: variables.append((a[0], a[1], a[2]))  # type, id, storage class
    i += cnt

out = []
for ptype, vid, sc in variables:
    if sc == 9:  # PushConstant
        out.append("push 256")
        continue
    if vid not in dset:
        continue
    t, count = ptrs[ptype][1], 1
    while types.get(t, ("",))[0] in ("array", "rtarray"):
        if types[t][0] == "array":
            count *= consts.get(types[t][2], 1)
        t = types[t][1]
    kind = types.get(t, ("struct",))
    if kind[0] == "sampler": d = 0
    elif kind[0] == "sampledimage": d = 1
    elif kind[0] == "image":
        dim, sampled = kind[1], kind[2]
        d = (4 if sampled == 1 else 5) if dim == 5 else (2 if sampled == 1 else 3)
    elif sc == 12 or t in bufferblock: d = 7  # storage buffer
    else: d = 8  # uniform buffer: dynamic, as the SDK's guest constants set (command_processor.cpp)
    out.append("%d %d %d %d" % (dset[vid], dbind.get(vid, 0), d, count))
print("\n".join(sorted(set(out))))
