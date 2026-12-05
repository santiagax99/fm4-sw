#!/usr/bin/env python3
"""Analyse output of fm4-sampler.so (see fm4-sampler.c).

Example:
  fm4-sampler-report.py --samples out.txt --maps out.txt.maps --binary ./game \
      --t0 5 --t1 15 --threads 'audio|xma' --group 'xma=avcodec|xma_|Xma'
Per thread: samples, CPU ms, CPU ms per second, us per audio frame.
Then top functions by self samples (pc0) and by inclusive samples.
"""
import argparse
import bisect
import collections
import re
import subprocess
import sys


def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True).stdout
    except OSError:
        return ""


def load_nm(path):
    """Function symbols as sorted [(start, size, name)]; symtab first, dynsym if empty."""
    for extra in ([], ["-D"]):
        syms = []
        for line in run(["nm", "-S", "--defined-only", "-C"] + extra + [path]).splitlines():
            p = line.split(None, 3)
            try:
                if len(p) == 4 and len(p[2]) == 1:
                    addr, size, typ, name = int(p[0], 16), int(p[1], 16), p[2], p[3]
                elif len(p) >= 3 and len(p[1]) == 1:
                    addr, size, typ, name = int(p[0], 16), 0, p[1], line.split(None, 2)[2]
                else:
                    continue
            except ValueError:
                continue
            if typ in "tTwWi":
                syms.append((addr, size, name))
        if syms:
            syms.sort()
            return syms
    return []


def load_segments(path):
    """PT_LOAD headers as [(p_offset, p_vaddr, p_filesz)]."""
    segs = []
    for line in run(["readelf", "-lW", path]).splitlines():
        p = line.split()
        if len(p) >= 6 and p[0] == "LOAD":
            segs.append((int(p[1], 16), int(p[2], 16), int(p[4], 16)))
    return segs


class Resolver:
    def __init__(self, maps_file, binary):
        self.maps = []  # (start, end, offset, path)
        for line in open(maps_file):
            f = line.split(None, 5)
            if len(f) < 6 or "x" not in f[1]:
                continue
            a, b = (int(x, 16) for x in f[0].split("-"))
            self.maps.append((a, b, int(f[2], 16), f[5].strip()))
        self.maps.sort()
        self.starts = [m[0] for m in self.maps]
        self.binary = binary
        self.files = {}  # path -> (syms, starts, segs)
        self.cache = {}

    def _file(self, path):
        if path not in self.files:
            real = self.binary if path.split("/")[-1] == self.binary.split("/")[-1] else path
            syms = load_nm(real)
            self.files[path] = (syms, [s[0] for s in syms], load_segments(real))
        return self.files[path]

    def name(self, pc, caller=False):
        # A caller frame holds a return address: look up pc-1 so a call that ends a function stays in it.
        key = (pc, caller)
        if key not in self.cache:
            self.cache[key] = self._name(pc - 1 if caller else pc)
        return self.cache[key]

    def _name(self, pc):
        i = bisect.bisect_right(self.starts, pc) - 1
        if i < 0 or pc >= self.maps[i][1]:
            return "?"
        a, b, off, path = self.maps[i]
        if not path or path.startswith("["):
            return "?"
        syms, starts, segs = self._file(path)
        foff = pc - a + off
        short = path.split("/")[-1]
        for po, pv, fs in segs:
            if po <= foff < po + fs:
                vaddr = foff - po + pv
                j = bisect.bisect_right(starts, vaddr) - 1
                for k in range(j, max(j - 16, -1), -1):  # nested or overlapping symbols
                    s, size, name = syms[k]
                    if s <= vaddr < s + size or (size == 0 and s == vaddr):
                        return name
                return "%s+0x%x" % (short, vaddr)
        return "%s+0x%x" % (short, foff)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", required=True)
    ap.add_argument("--maps", required=True)
    ap.add_argument("--binary", required=True)
    ap.add_argument("--t0", type=float)
    ap.add_argument("--t1", type=float)
    ap.add_argument("--threads")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--interval-us", type=float, default=None,
                    help="override; default: process CPU time per sample from C lines, else 1000")
    ap.add_argument("--frames-per-s", type=float, default=187.5)
    ap.add_argument("--group", action="append", default=[], metavar="NAME=REGEX")
    a = ap.parse_args()

    groups = []
    for g in a.group:
        n, _, rx = g.partition("=")
        groups.append((n, re.compile(rx)))
    names = {}
    samples = []  # (ns, tid, [pcs])
    drops = 0
    clk = []
    for line in open(a.samples, errors="replace"):
        p = line.split()
        if not p:
            continue
        try:
            if p[0] == "S" and len(p) >= 4:
                samples.append((int(p[1]), int(p[2]), [int(x, 16) for x in p[3:]]))
            elif p[0] == "T" and len(p) >= 3:
                names[int(p[1])] = " ".join(p[2:])
            elif p[0] == "C" and len(p) >= 3:
                clk.append((int(p[1]), int(p[2])))
            elif p[0] == "D":
                drops = int(p[1])
        except ValueError:
            pass  # torn last line of a killed process
    if not samples:
        sys.exit("no samples")
    first = min(s[0] for s in samples)
    sel = [s for s in samples
           if (a.t0 is None or (s[0] - first) / 1e9 >= a.t0)
           and (a.t1 is None or (s[0] - first) / 1e9 < a.t1)]
    if not sel:
        sys.exit("no samples in window")
    lo = a.t0 if a.t0 is not None else 0.0
    hi = a.t1 if a.t1 is not None else (max(s[0] for s in samples) - first) / 1e9
    win = max(hi - lo, 1e-9)
    rx = re.compile(a.threads) if a.threads else None

    res = Resolver(a.maps, a.binary)
    by_tid = collections.defaultdict(list)
    for s in sel:
        by_tid[s[1]].append(s[2])
    us = a.interval_us
    if us is None:
        us = 1000.0
        if len(clk) >= 2:
            n_in = sum(1 for s in samples if clk[0][0] <= s[0] <= clk[-1][0])
            if n_in:
                us = (clk[-1][1] - clk[0][1]) / 1000.0 / n_in
        print("effective interval %.0f us/sample" % us)
    print("window %.2f..%.2f s (%.2f s), %d samples, drops %d" % (lo, hi, win, len(sel), drops))
    for tid, lst in sorted(by_tid.items(), key=lambda kv: -len(kv[1])):
        comm = names.get(tid, "?")
        if rx and not rx.search(comm):
            continue
        n = len(lst)
        cpu_us = n * us
        per_frame = lambda cnt: cnt * us / (win * a.frames_per_s)
        print("\n== %s tid %d: %d samples, %.0f ms CPU, %.1f ms/s, %.1f us/frame" %
              (comm, tid, n, cpu_us / 1000, cpu_us / 1000 / win, per_frame(n)))
        selfc = collections.Counter()
        incl = collections.Counter()
        grp = collections.Counter()
        for pcs in lst:
            st = [res.name(pc, k > 0) for k, pc in enumerate(pcs)]
            selfc[st[0]] += 1
            for f in set(st):
                incl[f] += 1
            for gn, grx in groups:
                if any(grx.search(f) for f in st):
                    grp[gn] += 1
        for title, c in (("self", selfc), ("inclusive", incl)):
            print("  top %s:" % title)
            for f, k in c.most_common(a.top):
                print("    %6d %5.1f%% %8.2f us/frame  %s" % (k, 100.0 * k / n, per_frame(k), f))
        for gn, _ in groups:
            k = grp[gn]
            print("  group %s: %d (%.1f%%, %.2f us/frame)" % (gn, k, 100.0 * k / n, per_frame(k)))


main()
