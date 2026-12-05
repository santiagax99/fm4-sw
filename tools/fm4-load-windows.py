#!/usr/bin/env python3
"""Summarize FM4 (Vulkan) GPU render load over time windows of a game log.

Usage: fm4-load-windows.py <game.log> <windows.txt> [--md out.md] [--json out.json]
windows.txt: one `label|YYYY-MM-DD HH:MM:SS|YYYY-MM-DD HH:MM:SS` per line, '#' comments allowed.
"""
import argparse, json, re, sys
from datetime import datetime

TS = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)(?:\.\d+)?\]")
MARK = "FH1 native executor (Vulkan) "
K1 = re.compile(r"frame=(\d+) draws=(\d+) resolves=(\d+)")
K2 = re.compile(r"per frame over \d+ frames: renderings ([\d.]+) barrier batches ([\d.]+)")
K3 = re.compile(r"gpu ms/frame over .*?: frame ([\d.]+) transfers ([\d.]+) resolves ([\d.]+) clears ([\d.]+)")
K4 = "per frame by render target"
K5 = "gpu ms/frame by draw rendering:"
ENT4 = re.compile(r"^(\S+):([\d.]+)d,([\d.]+)v$")
ENT5 = re.compile(r"^(.*?) ([\d.]+)ms x([\d.]+)$")
SKIP5 = ("P ", "R ", "T ", "L ", "upload", "swap")


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def parse_log(path):
    """Yield (timestamp string, message after the marker) for executor lines."""
    out = []
    with open(path, errors="replace") as f:
        for ln in f:
            m = TS.match(ln)
            i = ln.find(MARK)
            if m and i >= 0:
                out.append((m.group(1), ln[i + len(MARK):].rstrip("\n")))
    return out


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


def summarize(label, a, b, lines):
    k1, k2, k3, k4, k5 = [], [], [], [], []
    for ts, msg in lines:
        if not a <= ts <= b:  # same fixed-width format, so string compare is chronological
            continue
        try:
            if m := K1.search(msg):
                k1.append(tuple(int(x) for x in m.groups()))
            elif m := K2.search(msg):
                k2.append(tuple(float(x) for x in m.groups()))
            elif m := K3.search(msg):
                k3.append(tuple(float(x) for x in m.groups()))
            elif K4 in msg:
                ents = {}
                for tok in msg.split("): ", 1)[1].split():
                    if e := ENT4.match(tok):
                        ents[e.group(1)] = (float(e.group(2)), float(e.group(3)))
                k4.append(ents)
            elif K5 in msg:
                ents = {}
                for tok in msg.split(K5, 1)[1].strip().split("; "):
                    if e := ENT5.match(tok.strip()):
                        ents[e.group(1)] = (float(e.group(2)), float(e.group(3)))
                k5.append(ents)
        except (IndexError, ValueError):
            pass  # malformed line

    w = {"label": label, "start": a, "end": b}
    # kind 1: sum of per-segment deltas, restarting at a frame-counter reset
    df = dd = dr = 0
    for p, c in zip(k1, k1[1:]):
        if c[0] >= p[0]:
            df, dd, dr = df + c[0] - p[0], dd + c[1] - p[1], dr + c[2] - p[2]
    ok = len(k1) >= 2 and df > 0
    w["counters"] = {"n": len(k1), "frames": df, "draws_pf": dd / df if ok else None,
                     "resolves_pf": dr / df if ok else None}
    w["per_frame"] = {"n": len(k2), "renderings": mean([x[0] for x in k2]),
                      "barrier_batches": mean([x[1] for x in k2])}
    w["gpu"] = {"n": len(k3), **{k: mean([x[i] for x in k3])
                                 for i, k in enumerate(("frame", "transfers", "resolves", "clears"))}}
    # kind 4: mean per line (absent entry counts 0)
    names = {n for e in k4 for n in e}
    t = sorted(({"name": n, "draws": sum(e.get(n, (0, 0))[0] for e in k4) / len(k4),
                 "verts": sum(e.get(n, (0, 0))[1] for e in k4) / len(k4)} for n in names),
               key=lambda r: -r["draws"])
    w["targets"] = {"n": len(k4), "total_draws": sum(r["draws"] for r in t) if k4 else None,
                    "total_verts": sum(r["verts"] for r in t) if k4 else None, "top": t[:5]}
    # kind 5
    names = {n for e in k5 for n in e}
    g = sorted(({"name": n, "ms": sum(e.get(n, (0, 0))[0] for e in k5) / len(k5),
                 "x": sum(e.get(n, (0, 0))[1] for e in k5) / len(k5)} for n in names),
               key=lambda r: -r["ms"])
    main = next((r for r in g if not r["name"].startswith(SKIP5)), None)
    w["draw_render"] = {"n": len(k5), "top": g[:5], "main_pass": main,
                        "top_p": [r for r in g if r["name"].startswith("P ")][:3]}
    return w


def f(v, nd=2):
    return "n/a" if v is None else ("%.*f" % (nd, v))


def rank_key(w):
    d = w["counters"]["draws_pf"]
    return d if d is not None else w["targets"]["total_draws"]


def render_md(ws):
    o = ["# FM4 GPU load by window", ""]
    for w in ws:
        c, p, g, t, d = w["counters"], w["per_frame"], w["gpu"], w["targets"], w["draw_render"]
        o += ["## %s (%s .. %s)" % (w["label"], w["start"], w["end"]), "",
              "| metric | value | lines used |", "|---|---|---|",
              "| draws/frame (counters) | %s | %d |" % (f(c["draws_pf"]), c["n"]),
              "| resolves/frame (counters) | %s | %d |" % (f(c["resolves_pf"]), c["n"]),
              "| renderings/frame | %s | %d |" % (f(p["renderings"]), p["n"]),
              "| barrier batches/frame | %s | %d |" % (f(p["barrier_batches"]), p["n"]),
              "| GPU ms: frame / transfers / resolves / clears | %s / %s / %s / %s | %d |"
              % (f(g["frame"], 3), f(g["transfers"], 3), f(g["resolves"], 3), f(g["clears"], 3), g["n"]),
              "| total draws/frame (by render target) | %s | %d |" % (f(t["total_draws"]), t["n"]),
              "| total vertices/frame (by render target) | %s | %d |" % (f(t["total_verts"], 0), t["n"])]
        m = d["main_pass"]
        o += ["| main pass draws | %s | %d |" % ("n/a" if not m else "%s (%s)" % (f(m["x"], 1), m["name"]), d["n"]), ""]
        if t["top"]:
            o += ["Top render targets by draws:", "", "| target | draws | vertices |", "|---|---|---|"]
            o += ["| %s | %s | %s |" % (r["name"], f(r["draws"], 1), f(r["verts"], 0)) for r in t["top"]] + [""]
        if d["top"]:
            o += ["Top draw renderings by GPU ms:", "", "| entry | ms | x |", "|---|---|---|"]
            o += ["| %s | %s | %s |" % (r["name"], f(r["ms"]), f(r["x"], 1)) for r in d["top"]] + [""]
        if d["top_p"]:
            o += ["Top pipelines (P entries):", "", "| entry | ms | x |", "|---|---|---|"]
            o += ["| %s | %s | %s |" % (r["name"], f(r["ms"]), f(r["x"], 1)) for r in d["top_p"]] + [""]
    o += ["## Ranking by draws/frame", "",
          "| label | draws/frame | renderings/frame | barrier batches/frame | resolves/frame | GPU ms/frame |",
          "|---|---|---|---|---|---|"]
    for w in sorted(ws, key=lambda w: (rank_key(w) is None, -(rank_key(w) or 0))):
        o.append("| %s | %s | %s | %s | %s | %s |" % (
            w["label"], f(rank_key(w)), f(w["per_frame"]["renderings"]), f(w["per_frame"]["barrier_batches"]),
            f(w["counters"]["resolves_pf"]), f(w["gpu"]["frame"], 3)))
    return "\n".join(o) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("windows")
    ap.add_argument("--md")
    ap.add_argument("--json")
    a = ap.parse_args()
    lines = parse_log(a.log)
    ws = [summarize(l, s, e, lines) for l, s, e in parse_windows(a.windows)]
    md = render_md(ws)
    print(md)
    if a.md:
        open(a.md, "w").write(md)
    if a.json:
        json.dump(ws, open(a.json, "w"), indent=2)


if __name__ == "__main__":
    main()
