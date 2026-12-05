#!/usr/bin/env python3
"""One-off edit that produced patches/ryujinx-invalid-access-reentry.patch: an invalid guest
access while printing the guest stack (the thread name read from guest memory) recursed into the
handler until the stack overflowed, hiding the original fault. Usage: <ryujinx-src>/.../KProcess.cs"""
import sys

path = sys.argv[1]
s = open(path).read()
old = """        private static bool InvalidAccessHandler(ulong va)
        {
            KernelStatic.GetCurrentThread()?.PrintGuestStackTrace();
            KernelStatic.GetCurrentThread()?.PrintGuestRegisterPrintout();

            Logger.Error?.Print(LogClass.Cpu, $"Invalid memory access at virtual address 0x{va:X16}.");

            Logger.Flush();

            return false;
        }"""
new = """        // fm4-switch: printing the stack trace reads guest memory (the thread name), which may
        // itself be invalid; without this guard the handler recursed until the stack overflowed.
        [ThreadStatic]
        private static bool _inInvalidAccessHandler;

        private static bool InvalidAccessHandler(ulong va)
        {
            if (_inInvalidAccessHandler)
            {
                return false;
            }

            _inInvalidAccessHandler = true;
            try
            {
                Logger.Error?.Print(LogClass.Cpu, $"Invalid memory access at virtual address 0x{va:X16}.");
                KernelStatic.GetCurrentThread()?.PrintGuestStackTrace();
                KernelStatic.GetCurrentThread()?.PrintGuestRegisterPrintout();
                Logger.Flush();
            }
            finally
            {
                _inInvalidAccessHandler = false;
            }

            return false;
        }"""
assert s.count(old) == 1
open(path, "w").write(s.replace(old, new))
print("patched", path)
