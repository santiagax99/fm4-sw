#!/usr/bin/env python3
"""Resolve one merge-file conflict hunk (shiftglue / v0.10.0 / masseffect-nx markers).

Usage:
    pick_hunk.py FILE N MODE      N = 1-based index of the hunk still in FILE
    MODE: ours | theirs | both (ours then theirs) | theirs-first (theirs then ours)
"""
import sys

START, BASE, MID, END = "<<<<<<< shiftglue", "||||||| v0.10.0", "=======", ">>>>>>> masseffect-nx"


def pick(text, index, mode):
    lines = text.split("\n")
    seen = 0
    for i, line in enumerate(lines):
        if not line.startswith(START):
            continue
        seen += 1
        if seen != index:
            continue
        j = i + 1
        ours, theirs, part = [], [], "ours"
        while not lines[j].startswith(END):
            if lines[j].startswith(BASE):
                part = "base"
            elif lines[j] == MID:
                part = "theirs"
            elif part == "ours":
                ours.append(lines[j])
            elif part == "theirs":
                theirs.append(lines[j])
            j += 1
        chosen = {"ours": ours, "theirs": theirs, "both": ours + theirs, "theirs-first": theirs + ours}[mode]
        return "\n".join(lines[:i] + chosen + lines[j + 1:])
    raise SystemExit(f"hunk {index} not found")


def selftest():
    t = "\n".join(["a", START, "o", BASE, "b", MID, "t", END, "z"])
    assert pick(t, 1, "both") == "a\no\nt\nz"
    assert pick(t, 1, "theirs") == "a\nt\nz"


if __name__ == "__main__":
    selftest()
    path, index, mode = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    with open(path) as f:
        text = pick(f.read(), index, mode)
    with open(path, "w") as f:
        f.write(text)
