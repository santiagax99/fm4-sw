#!/usr/bin/env python3
"""Build a Switch-only version of a masseffect-nx file: v0.10.0 plus only the masseffect-nx diff
hunks that mention the Switch. Dropped hunks are appended to a log for later review.

Usage:
    switch_only_theirs.py BASE THEIRS OUT DROPPED_LOG
"""
import difflib
import re
import sys

SWITCH = re.compile(r"REX_PLATFORM_SWITCH|__SWITCH__|REXGLUE_PLATFORM_SWITCH|RexSwitch|[Ss]witch_[a-z]|"
                    r"libnx|nvk_switch|Horizon|rex::ui::nx|svc[A-Z]")


DIRECTIVE = re.compile(r"\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b")


def switch_block_lines(lines):
    """Indices of lines inside a preprocessor block whose #if/#elif mentions the Switch, including
    its #else/#endif, so a hunk that only adds the closing #endif is not dropped."""
    mask, stack = set(), []  # stack of (start index, is_switch)
    for i, line in enumerate(lines):
        m = DIRECTIVE.match(line)
        if not m:
            if any(sw for _, sw in stack):
                mask.add(i)
            continue
        kind = m.group(1)
        if kind in ("if", "ifdef", "ifndef"):
            stack.append((i, bool(SWITCH.search(line))))
        elif kind == "elif" and stack:
            start, sw = stack[-1]
            stack[-1] = (start, sw or bool(SWITCH.search(line)))
        if any(sw for _, sw in stack):
            mask.add(i)
        if kind == "endif" and stack:
            stack.pop()
    return mask


def build(base, theirs):
    """Returns (switch_only_lines, kept_hunks, dropped_hunks_text)."""
    matcher = difflib.SequenceMatcher(None, base, theirs, autojunk=False)
    in_switch = switch_block_lines(theirs)
    out, kept, dropped = [], 0, []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            out.extend(base[i1:i2])
            continue
        changed = "".join(base[i1:i2]) + "".join(theirs[j1:j2])
        if SWITCH.search(changed) or any(j in in_switch for j in range(j1, j2)):
            out.extend(theirs[j1:j2])
            kept += 1
        else:
            out.extend(base[i1:i2])
            dropped.append(f"@@ base {i1 + 1}-{i2} theirs {j1 + 1}-{j2}\n"
                           + "".join("-" + l for l in base[i1:i2]) + "".join("+" + l for l in theirs[j1:j2]))
    return out, kept, dropped


def selftest():
    # Separate hunks only: adjacent changes form one opcode and are kept or dropped together.
    base = ["a\n", "b\n", "c\n", "d\n"]
    theirs = ["a\n", "B perf\n", "c\n", "#if REX_PLATFORM_SWITCH\n", "d\n"]
    out, kept, dropped = build(base, theirs)
    assert kept == 1 and len(dropped) == 1 and "#if REX_PLATFORM_SWITCH\n" in out and "b\n" in out, out
    # A lone #endif that closes a Switch block is kept.
    base = ["#if REX_PLATFORM_SWITCH\n", "x\n", "y\n", "z\n"]
    theirs = ["#if REX_PLATFORM_SWITCH\n", "x\n", "#endif\n", "y\n", "z\n"]
    out, kept, dropped = build(base, theirs)
    assert "#endif\n" in out and kept == 1, out


if __name__ == "__main__":
    selftest()
    base_path, theirs_path, out_path, log_path = sys.argv[1:5]
    with open(base_path, errors="replace") as f:
        base = f.readlines()
    with open(theirs_path, errors="replace") as f:
        theirs = f.readlines()
    out, kept, dropped = build(base, theirs)
    with open(out_path, "w") as f:
        f.writelines(out)
    with open(log_path, "a") as f:
        for hunk in dropped:
            f.write(f"### {theirs_path}\n{hunk}\n")
    print(f"{kept:3} kept {len(dropped):3} dropped  {theirs_path}")
