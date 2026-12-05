#!/usr/bin/env python3
"""One-off edit that produced patches/ryujinx-prmt.patch: implements the PRMT shader
instructions in Ryujinx's translator. Usage: ryujinx-prmt-edit.py <ryujinx-src>/src/Ryujinx.Graphics.Shader/Instructions/InstEmit.cs"""
import sys

IMPL = """        // fm4-switch: PRMT, which NVK's NAK compiler emits (NVN shaders rarely do). Byte permute as
        // PTX prmt.b32: the 8 bytes {C:A}, selected per result byte by a nibble of B (bits 0-2 the
        // byte, bit 3 replicates its sign). Only the default (index) mode is exact.
        public static void PrmtR(EmitterContext context)
        {
            InstPrmtR op = context.GetOp<InstPrmtR>();
            EmitPrmt(context, GetSrcReg(context, op.SrcA), GetSrcReg(context, op.SrcB), GetSrcReg(context, op.SrcC), op.Dest, op.PMode);
        }

        public static void PrmtI(EmitterContext context)
        {
            InstPrmtI op = context.GetOp<InstPrmtI>();
            EmitPrmt(context, GetSrcReg(context, op.SrcA), GetSrcImm(context, Imm20ToSInt(op.Imm20)), GetSrcReg(context, op.SrcC), op.Dest, op.PMode);
        }

        public static void PrmtC(EmitterContext context)
        {
            InstPrmtC op = context.GetOp<InstPrmtC>();
            EmitPrmt(context, GetSrcReg(context, op.SrcA), GetSrcCbuf(context, op.CbufSlot, op.CbufOffset), GetSrcReg(context, op.SrcC), op.Dest, op.PMode);
        }

        public static void PrmtRc(EmitterContext context)
        {
            InstPrmtRc op = context.GetOp<InstPrmtRc>();
            EmitPrmt(context, GetSrcReg(context, op.SrcA), GetSrcReg(context, op.SrcC), GetSrcCbuf(context, op.CbufSlot, op.CbufOffset), op.Dest, op.PMode);
        }

        private static void EmitPrmt(EmitterContext context, Operand srcA, Operand selector, Operand srcC, int rd, PMode mode)
        {
            if (mode != 0)
            {
                context.TranslatorContext.GpuAccessor.Log($"Shader instruction Prmt mode {mode} is not implemented (index mode used).");
            }

            Operand result = Const(0);

            for (int i = 0; i < 4; i++)
            {
                Operand nibble = context.BitfieldExtractU32(selector, Const(i * 4), Const(4));
                Operand index = context.BitwiseAnd(nibble, Const(7));
                Operand source = context.ConditionalSelect(context.ICompareLessUnsigned(index, Const(4)), srcA, srcC);
                Operand shift = context.ShiftLeft(context.BitwiseAnd(index, Const(3)), Const(3));
                Operand value = context.BitwiseAnd(context.ShiftRightU32(source, shift), Const(0xff));
                Operand sign = context.BitwiseAnd(context.INegate(context.ShiftRightU32(value, Const(7))), Const(0xff));
                Operand replicate = context.ICompareNotEqual(context.BitwiseAnd(nibble, Const(8)), Const(0));
                Operand lane = context.ConditionalSelect(replicate, sign, value);
                result = context.BitwiseOr(result, context.ShiftLeft(lane, Const(i * 8)));
            }

            context.Copy(GetDest(rd), result);
        }
"""

path = sys.argv[1]
s = open(path).read()
start = s.index("        public static void PrmtR(EmitterContext context)")
marker = 'Log("Shader instruction PrmtRc is not implemented.");'
end = s.index("        }\n", s.index(marker)) + len("        }\n")
s = s[:start] + IMPL + s[end:]
usings = ("using Ryujinx.Graphics.Shader.IntermediateRepresentation;\n"
          "using Ryujinx.Graphics.Shader.Translation;\n"
          "using static Ryujinx.Graphics.Shader.Instructions.InstEmitHelper;\n"
          "using static Ryujinx.Graphics.Shader.IntermediateRepresentation.OperandHelper;\n")
if "using static Ryujinx.Graphics.Shader.Instructions.InstEmitHelper;" not in s:
    s = s.replace("using Ryujinx.Graphics.Shader.Translation;\n", usings, 1)
open(path, "w").write(s)
print("PRMT implemented in", path)
