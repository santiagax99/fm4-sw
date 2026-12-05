#!/usr/bin/env python3
"""Resolve merge-file conflict hunks whose masseffect-nx side carries nothing Switch-specific.

Such hunks are masseffect-nx's own game/perf changes, so ShiftGlue's side is kept. Hunks whose
masseffect-nx side mentions the Switch are left for manual resolution. Usage:
    resolve_conflicts.py FILE...      (rewrites files in place, prints hunks left per file)
"""
import re
import sys

SWITCH = re.compile(r"REX_PLATFORM_SWITCH|__SWITCH__|REXGLUE_PLATFORM_SWITCH|[Ss]witch_|libnx|nvk_switch|horizon",
                    re.IGNORECASE)
START, BASE, MID, END = "<<<<<<< shiftglue", "||||||| v0.10.0", "=======", ">>>>>>> masseffect-nx"


def resolve(text):
    out, left, i = [], 0, 0
    lines = text.split("\n")
    while i < len(lines):
        if not lines[i].startswith(START):
            out.append(lines[i])
            i += 1
            continue
        ours, theirs, part, hunk = [], [], "ours", [lines[i]]
        i += 1
        while not lines[i].startswith(END):
            hunk.append(lines[i])
            if lines[i].startswith(BASE):
                part = "base"
            elif lines[i] == MID:
                part = "theirs"
            elif part == "ours":
                ours.append(lines[i])
            elif part == "theirs":
                theirs.append(lines[i])
            i += 1
        hunk.append(lines[i])
        i += 1
        if SWITCH.search("\n".join(theirs)):
            out.extend(hunk)
            left += 1
        else:
            out.extend(ours)
    return "\n".join(out), left


def selftest():
    sample = "\n".join(["a", START, "x", BASE, "b", MID, "y", END,
                        START, "p", BASE, "q", MID, "#if REX_PLATFORM_SWITCH", END, "z"])
    text, left = resolve(sample)
    assert left == 1 and text.startswith("a\nx\n" + START), text


if __name__ == "__main__":
    selftest()
    for path in sys.argv[1:]:
        with open(path) as f:
            text, left = resolve(f.read())
        with open(path, "w") as f:
            f.write(text)
        print(f"{left:3} {path}")
