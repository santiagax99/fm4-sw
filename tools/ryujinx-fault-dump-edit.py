#!/usr/bin/env python3
"""One-off edit (on top of ryujinx-reentry-edit.py) folded into
patches/ryujinx-invalid-access-reentry.patch: on an invalid guest access, also log the managed
stack (which HLE path made the access) and the recompiled PPC context, whose pointer the
generated code keeps in X19 (r3, r0, r1, r2, r4..r31 as 8-byte slots, then lr).
Usage: ryujinx-fault-dump-edit.py <ryujinx-src>/src/Ryujinx.HLE/HOS/Kernel/Process/KProcess.cs"""
import sys

path = sys.argv[1]
s = open(path).read()
old = """                KernelStatic.GetCurrentThread()?.PrintGuestRegisterPrintout();
                Logger.Flush();"""
new = """                KernelStatic.GetCurrentThread()?.PrintGuestRegisterPrintout();
                Logger.Error?.Print(LogClass.Cpu, $"Managed stack:\\n{System.Environment.StackTrace}");
                DumpRecompContext(KernelStatic.GetCurrentThread());
                Logger.Flush();"""
helper = """
        // fm4-switch: the recompiled PPC context (PPCContext) of the faulting thread.
        private static void DumpRecompContext(KThread thread)
        {
            if (thread == null)
            {
                return;
            }

            ulong ctx = thread.Context.GetX(19);
            byte[] raw = new byte[0x108];

            try
            {
                thread.Owner.CpuMemory.Read(ctx, raw);
            }
            catch (Exception)
            {
                Logger.Error?.Print(LogClass.Cpu, $"PPC context at 0x{ctx:X} is not readable.");
                return;
            }

            string[] names = { "r3", "r0", "r1", "r2" };
            var text = new System.Text.StringBuilder($"PPC context at 0x{ctx:X}:\\n");

            for (int i = 0; i < 32; i++)
            {
                string name = i < 4 ? names[i] : $"r{i}";
                ulong value = System.Buffers.Binary.BinaryPrimitives.ReadUInt64LittleEndian(raw.AsSpan(i * 8));
                text.Append($"\\t{name}=0x{value:X8}");

                if (i % 4 == 3)
                {
                    text.Append('\\n');
                }
            }

            ulong lr = System.Buffers.Binary.BinaryPrimitives.ReadUInt64LittleEndian(raw.AsSpan(0x100));
            text.Append($"\\tlr=0x{lr:X8}");
            Logger.Error?.Print(LogClass.Cpu, text.ToString());

            // Guest (big-endian) memory: X20 holds the guest membase in the generated code.
            // Dumps 32 bytes at r3, r4, r9 and r30, then follows the word at r9 as a list.
            ulong membase = thread.Context.GetX(20);
            uint Guest32(uint address)
            {
                Span<byte> w = stackalloc byte[4];
                thread.Owner.CpuMemory.Read(membase + address, w);
                return System.Buffers.Binary.BinaryPrimitives.ReadUInt32BigEndian(w);
            }

            uint Reg(int slot) => (uint)System.Buffers.Binary.BinaryPrimitives.ReadUInt64LittleEndian(raw.AsSpan(slot * 8));
            var mem = new System.Text.StringBuilder("Guest memory:\\n");
            foreach ((string name, int slot) in new[] { ("r3", 0), ("r4", 4), ("r9", 9), ("r30", 30) })
            {
                uint at = Reg(slot);
                mem.Append($"\\t{name} {at:X8}:");
                try
                {
                    for (uint i = 0; i < 32; i += 4)
                    {
                        mem.Append($" {Guest32(at + i):X8}");
                    }
                }
                catch (Exception)
                {
                    mem.Append(" <unreadable>");
                }
                mem.Append('\\n');
            }

            uint head = Reg(9);
            uint node = head;
            mem.Append($"\\tlist from {head:X8}:");
            try
            {
                for (int i = 0; i < 24; i++)
                {
                    uint next = Guest32(node);
                    mem.Append($" [{node:X8} f={next:X8} b={Guest32(node + 4):X8} h={Guest32(node - 8):X8}]");
                    if (next == head || next == 0)
                    {
                        break;
                    }
                    node = next;
                }
            }
            catch (Exception)
            {
                mem.Append(" <unreadable>");
            }

            // Extent of the all-zero run around the last node (whose alignment tells who wrote it),
            // and the 64 bytes before it.
            try
            {
                uint lo = node & ~3u, hi = node & ~3u;
                while (lo > (node & ~3u) - 0x40000 && Guest32(lo - 4) == 0)
                {
                    lo -= 4;
                }
                while (hi < (node & ~3u) + 0x40000 && Guest32(hi) == 0)
                {
                    hi += 4;
                }
                mem.Append($"\\n\\tzero run around {node:X8}: {lo:X8}..{hi:X8}\\n\\tbefore:");
                for (uint a = lo - 64; a < lo; a += 4)
                {
                    mem.Append($" {Guest32(a):X8}");
                }
                mem.Append("\\n\\tafter:");
                for (uint a = hi; a < hi + 32; a += 4)
                {
                    mem.Append($" {Guest32(a):X8}");
                }
            }
            catch (Exception)
            {
                mem.Append(" <unreadable>");
            }
            Logger.Error?.Print(LogClass.Cpu, mem.ToString());
        }

        private static bool InvalidAccessHandler(ulong va)"""
assert s.count(old) == 1, "apply ryujinx-reentry-edit.py first"
s = s.replace(old, new)
anchor = "\n        private static bool InvalidAccessHandler(ulong va)"
assert s.count(anchor) == 1
s = s.replace(anchor, helper, 1)
open(path, "w").write(s)
print("patched", path)
