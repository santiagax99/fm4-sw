#!/usr/bin/env python3
"""Print an FM4 memory timeline, per-window memory growth and GPU busy means as Markdown.

Usage: fm4-memory-timeline.py <game.log> [<windows.txt>] [--step N] [--md out.md] [--selftest]
windows.txt: one `label|YYYY-MM-DD HH:MM:SS|YYYY-MM-DD HH:MM:SS` per line, '#' comments allowed.
"""
import argparse, re, sys
from datetime import datetime

TS = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)(?:\.\d+)?\]")
MEM = re.compile(
    r"\] Memory: heap 0 device: (\d+) of (\d+) MB \(peak (\d+)\); "
    r"heap 1: (\d+) of (\d+) MB \(peak (\d+)\); "
    r"heap 2 device: (\d+) of (\d+) MB \(peak (\d+)\); "
    r"native surfaces (\d+) \((\d+) MB\); textures (\d+) MB; resident (\d+) MB \(peak (\d+)\)")
MEM_KEYS = ("h0", "h0_total", "h0_peak", "h1", "h1_total", "h1_peak", "h2", "h2_total", "h2_peak",
            "surf_n", "surf_mb", "tex", "res", "res_peak")
VK = re.compile(r"Vulkan submit timeline over .*?ms per second busy ([\d.]+) idle ([\d.]+);"
                r".*?guest x[\d.]+/s busy ([\d.]+).*?paint x[\d.]+/s busy ([\d.]+)")
# (key, column title) of the fields summarized per window and for the whole run
FIELDS = (("h0", "heap0 dev"), ("h1", "heap1"), ("tex", "textures"), ("res", "resident"))


def parse_log(path):
    mem, vk = [], []  # (ts, dict) / (ts, (busy, idle, guest, paint))
    with open(path, errors="replace") as f:
        for ln in f:
            m = TS.match(ln)
            if not m:
                continue
            if "] Memory: heap" in ln and (g := MEM.search(ln)):
                mem.append((m.group(1), dict(zip(MEM_KEYS, map(int, g.groups())))))
            elif "Vulkan submit timeline" in ln and (g := VK.search(ln)):
                vk.append((m.group(1), tuple(float(x) for x in g.groups())))
    return mem, vk


def parse_windows(path):
    wins = []
    for ln in open(path):
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        try:
            label, a, b = [p.strip() for p in ln.split("|", 2)]
            datetime.strptime(a, "%Y-%m-%d %H:%M:%S"), datetime.strptime(b, "%Y-%m-%d %H:%M:%S")
            wins.append((label, a, b))
        except ValueError:
            print("skipping malformed window line: %r" % ln, file=sys.stderr)
    return wins


def f(v, nd=0):
    return "n/a" if v is None else "%.*f" % (nd, v)


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def thin(mem, step):
    out, last = [], None
    for ts, d in mem:
        t = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").timestamp()
        if last is None or t - last >= step:
            out.append((ts, d))
            last = t
    return out


def timeline_md(mem, step):
    o = ["## Timeline (one row per >= %d s, %d Memory lines total)" % (step, len(mem)), "",
         "| time | heap0 dev used/total MB (peak) | heap1 used MB (peak) | textures MB | resident MB (peak) |",
         "|---|---|---|---|---|"]
    for ts, d in thin(mem, step):
        o.append("| %s | %d/%d (%d) | %d (%d) | %d | %d (%d) |" % (
            ts, d["h0"], d["h0_total"], d["h0_peak"], d["h1"], d["h1_peak"], d["tex"], d["res"], d["res_peak"]))
    return o + [""]


def windows_md(mem, vk, wins):
    o = ["## Windows", "",
         "| window | field | first | last | max | growth (last-first) |", "|---|---|---|---|---|---|"]
    gpu = ["", "| window | GPU busy ms/s | guest busy | paint busy | timeline lines |", "|---|---|---|---|---|"]
    for label, a, b in wins:
        m = [d for ts, d in mem if a <= ts <= b]  # fixed-width timestamps compare chronologically
        for k, title in FIELDS:
            if m:
                v = [d[k] for d in m]
                o.append("| %s | %s | %d | %d | %d | %+d |" % (label, title, v[0], v[-1], max(v), v[-1] - v[0]))
            else:
                o.append("| %s | %s | n/a | n/a | n/a | n/a |" % (label, title))
        t = [x for ts, x in vk if a <= ts <= b]
        gpu.append("| %s | %s | %s | %s | %d |" % (label, f(mean([x[0] for x in t]), 1), f(mean([x[2] for x in t]), 1),
                                                  f(mean([x[3] for x in t]), 1), len(t)))
    return o + gpu + [""]


def summary_md(mem):
    o = ["## Whole run", "", "| field | min | max | time of max | last |", "|---|---|---|---|---|"]
    for k, title in FIELDS:
        if not mem:
            o.append("| %s | n/a | n/a | n/a | n/a |" % title)
            continue
        mx = max(mem, key=lambda r: r[1][k])  # first occurrence of the maximum
        o.append("| %s | %d | %d | %s | %d |" % (title, min(d[k] for _, d in mem), mx[1][k], mx[0], mem[-1][1][k]))
    return o + [""]


EX_MEM = ("[2026-12-05 13:05:08.329] [info] [gpu] [t3719554] Memory: heap 0 device: 504 of 6700 MB (peak 514); "
          "heap 1: 96 of 24034 MB (peak 96); heap 2 device: 11 of 234 MB (peak 11); native surfaces 6 (22 MB); "
          "textures 66 MB; resident 1711 MB (peak 1711)")
EX_VK = ("[2026-12-05 12:27:25.615] [info] [core] [t3603002] Vulkan submit timeline over 10.0 s (GPU span 10.0 s, "
         "0 untimed): ms per second busy 52.5 idle 947.5; capture x0.2/s busy 0.1 (own 0.1) idle-before 3.8; "
         "guest x110.4/s busy 49.3 (own 158.2) idle-before 784.6; paint x30.0/s busy 3.1 (own 39.5) idle-before 159.1")


def selftest():
    assert TS.match(EX_MEM).group(1) == "2026-12-05 13:05:08"
    d = dict(zip(MEM_KEYS, map(int, MEM.search(EX_MEM).groups())))
    assert d == dict(h0=504, h0_total=6700, h0_peak=514, h1=96, h1_total=24034, h1_peak=96, h2=11, h2_total=234,
                     h2_peak=11, surf_n=6, surf_mb=22, tex=66, res=1711, res_peak=1711), d
    assert tuple(float(x) for x in VK.search(EX_VK).groups()) == (52.5, 947.5, 49.3, 3.1)
    assert MEM.search("[x] Memory: heap budget low") is None
    print("selftest ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log", nargs="?")
    ap.add_argument("windows", nargs="?")
    ap.add_argument("--step", type=int, default=30)
    ap.add_argument("--md")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.log:
        ap.error("game.log required")
    mem, vk = parse_log(a.log)
    o = ["# FM4 memory timeline: %s" % a.log, ""] + timeline_md(mem, a.step)
    if a.windows:
        o += windows_md(mem, vk, parse_windows(a.windows))
    o += summary_md(mem)
    md = "\n".join(o)
    print(md)
    if a.md:
        open(a.md, "w").write(md + "\n")


if __name__ == "__main__":
    main()
