#!/usr/bin/env python3
"""Where on the track the FM4 run gets heavy: autopilot position joined to the performance log lines.

Usage: fm4-track-map.py LOG [LOG...] [--profile rex_profile.log --profile-offset-s S] [--process-start-utc 'Y-M-D H:M:S']
       [--dist-mode cumulative|auto|lap] [--dist-fallback none|laptime] [--ref-lap-seconds S] [--bin-pct 5]
       [--lap K|all] [--shots windows.json] [--rank-by auto|fps|frame|draws] [--md out.md] [--json out.json]
       [--skip-stuck] [--include-cooldown] [--max-gap S] [--min-overlap-s S] [--cam VIEW] [--any-cam] [--cam-check] [--selftest]

Input: game.log files (several allowed, e.g. game.1.log game.log; lines are sorted by timestamp, UTC).
Position: `Autopilot: ... , dist D` with D = TOTAL progress in laps (cumulative default: lap index floor(D)+1,
fraction D mod 1; `lap`: D is the fraction within lap L; `auto`: cumulative when any D > 1.0).  D < 0 (grid) and,
unless --include-cooldown, D >= laps (cool-down lap) are excluded.  Without dist, --dist-fallback laptime uses
lap time / reference lap (first `lap K done in` line, or --ref-lap-seconds).  Position is interpolated linearly
between 1 Hz samples; a gap > --max-gap s breaks the timeline.
Newer state lines end with `, gap G s, ahead A s, cam V` (all optional; -1.0 = none / unknown).  Columns per bin: `ahead s`
(mean of ahead over samples with ahead >= 0), `traffic %` (share of the samples with a known ahead that have
0 <= ahead <= 2.0 s), `cam` (cams seen in the bin, most samples first, e.g. `cockpit+hood`; n/a without the field).
Samples with cam countdown, tsc, none or unknown are excluded like the grid / cool-down ones (--any-cam keeps them;
--cam VIEW keeps ONLY samples with that view, plan names chase / chase2 are accepted); --cam-check prints a warning under
each table whose lap mixes views.
Statistics lines are timestamped at their END and cover the previous line of the same kind up to it (5 s executor
lines; `Vulkan submit timeline over 10.0 s`; rex_profile blocks are 10 s ending at the header time; Memory lines
are point samples).  A block spanning several bins is split by overlap seconds.  Per bin: means are overlap
weighted, fps/frame medians and the fps minimum are over the blocks touching the bin (>= --min-overlap-s overlap).
fps = `paint xN/s` of the submit timeline, or `game X fps` of --profile (profile time + S = process seconds,
process start = --process-start-utc, default: the first log line).  vblank lines are not used (per-frame warnings
that only appear around startup).
Exit codes: 0 ok, 2 usage / no position information.
"""
import argparse, bisect, calendar, importlib.util, json, math, os, re, shutil, statistics, sys, tempfile, time
from datetime import datetime, timezone

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(HERE, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


rc, lw, mt = _load("fm4-run-control"), _load("fm4-load-windows"), _load("fm4-memory-timeline")
MAIN = "408/12/1x/d1+0/12/1x/c3"  # the main render pass entry of `gpu ms/frame by draw rendering`
SUBMIT = re.compile(r"Vulkan submit timeline over ([\d.]+) s .*?paint x([\d.]+)/s")
PROF = re.compile(r"^==== ([\d.]+) s \| mode: (\S+) \| game ([\d.]+) fps")
DEFAULT_SPAN = 5.0  # seconds covered by the first line of a kind, and after a gap > 12 s


def utc_str(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def parse_utc(s):
    return calendar.timegm(time.strptime(s.strip()[:19], "%Y-%m-%d %H:%M:%S"))


# ------------------------------------------------------------------ log reading
def read_logs(paths, fallback_ref=None):
    """-> (ap events, stat records, reference lap seconds, first timestamp).  Record: {id, t0, t1, vals}."""
    lines = []
    for p in paths:
        with open(p, errors="replace") as f:
            for ln in f:
                ev = rc.parse_line(ln)
                if ev:
                    lines.append((ev["t"], ev, ln))
    lines.sort(key=lambda x: x[0])  # stable: equal timestamps keep file order
    aps, recs, ref, last, prev_k1 = [], [], None, {}, None

    def span(kind, t):
        p, last[kind] = last.get(kind), t
        return (p, t) if p is not None and 0 < t - p <= 12 else (t - DEFAULT_SPAN, t)

    def add(t0, t1, **vals):
        recs.append({"id": len(recs), "t0": t0, "t1": t1, "vals": vals})

    for t, ev, ln in lines:
        k = ev["kind"]
        if k == "ap":
            aps.append(ev)
        elif k == "done":
            ref = ref or ev["laptime"]
        elif "native executor (Vulkan)" in ln:
            if (m := lw.K3.search(ln)):
                add(*span("k3", t), frame=float(m[1]))
            elif (m := lw.K1.search(ln)):
                cur, a = (int(m[1]), int(m[2])), span("k1", t)
                if prev_k1 and cur[0] > prev_k1[0]:
                    add(*a, draws=(cur[1] - prev_k1[1]) / (cur[0] - prev_k1[0]))
                prev_k1 = cur
            elif lw.K5 in ln:
                a = span("k5", t)
                for tok in ln.split(lw.K5, 1)[1].strip().split("; "):
                    if (m := lw.ENT5.match(tok.strip())) and m[1] == MAIN:
                        add(*a, main=float(m[3]))
        elif "Vulkan submit timeline over" in ln and (m := SUBMIT.search(ln)):
            add(t - float(m[1]), t, fps=float(m[2]))
        elif "] Memory: heap" in ln and (m := mt.MEM.search(ln)):
            d = dict(zip(mt.MEM_KEYS, map(int, m.groups())))
            add(t, t, res=d["res"], h0=d["h0"])
    return aps, recs, ref or fallback_ref, (lines[0][0] if lines else None)


def read_profile(path, start, offset):
    out = []
    for ln in open(path, errors="replace"):
        if (m := PROF.match(ln)) and float(m[1]) > 0:
            t1 = start + float(m[1]) + offset
            out.append({"t0": t1 - 10.0, "t1": t1, "vals": {"fps": float(m[3])}})
    return out


# ------------------------------------------------------------------ position timeline
def cam_ok(ev, o):
    """Is this sample's camera acceptable?  Logs without `cam` always are (unless --cam)."""
    c = ev["cam"]
    if o.cam:
        return c == o.cam
    return o.any_cam or c is None or c not in rc.NON_RACE_CAMS


class Timeline:
    def __init__(s, aps, cumulative, ref, o):
        s.nb = round(100 / o.bin_pct)
        s.binw = o.bin_pct / 100.0
        pts = []
        for ev in aps:
            kind, li, fr = rc.lap_pos(ev, cumulative, ref)
            ok = kind == "ok" or (kind == "cooldown" and o.include_cooldown)
            ok = ok and not (o.skip_stuck and ev["stuck"] > 0) and cam_ok(ev, o)
            pts.append((ev["t"], li - 1 + fr, ev["speed"]) if ok else None)
        s.segs, used = [], set()
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            if a and b and 0 < b[0] - a[0] <= o.max_gap and -0.02 <= b[1] - a[1] <= 0.2:
                s.segs.append((a[0], a[1], a[2], b[0], b[1], b[2]))
                used.update((i, i + 1))
        s.samples = [(pts[i][1], aps[i]) for i in sorted(used)]  # (position in laps, event) of the samples that carry data
        s.starts = [x[0] for x in s.segs]

    def pieces(s, t0, t1):
        """Yield (global bin, from, to, speed) pieces of the timeline inside [t0, t1], split at bin edges."""
        i = max(bisect.bisect_right(s.starts, t0) - 1, 0)
        while i < len(s.segs) and s.segs[i][0] < t1:
            ta, ua, sa, tb, ub, sb = s.segs[i]
            i += 1
            lo, hi = max(ta, t0), min(tb, t1)
            if hi <= lo:
                continue
            k = (ub - ua) / (tb - ta)
            u = lambda t: ua + (t - ta) * k
            cuts = [lo, hi]
            if k:
                b0, b1 = sorted((int(u(lo) // s.binw), int(u(hi) // s.binw)))
                cuts += [t for t in (ta + (j * s.binw - ua) / k for j in range(b0 + 1, b1 + 1)) if lo < t < hi]
                cuts.sort()
            for p, q in zip(cuts, cuts[1:]):
                m = (p + q) / 2
                if u(m) >= 0:
                    yield int(u(m) // s.binw), p, q, sa + (sb - sa) * (m - ta) / (tb - ta)

    def point(s, t):
        i = bisect.bisect_right(s.starts, t) - 1
        if i >= 0 and t <= s.segs[i][3]:
            ta, ua, _, tb, ub, _ = s.segs[i]
            u = ua + (ub - ua) * (t - ta) / (tb - ta)
            return int(u // s.binw) if u >= 0 else None


class Cell:
    def __init__(s):
        s.sec, s.spd, s.rng, s.blk = 0.0, 0.0, [], {}  # blk: record key -> [overlap s, vals]
        s.ahead, s.na, s.traf, s.cams = [], 0, 0, {}  # ahead >= 0 values, samples with a known ahead, of those 0..2 s, cam counts


def accumulate(tl, recs):
    cells = {}
    cell = lambda b: cells.setdefault((b // tl.nb + 1, b % tl.nb), Cell())
    for b, p, q, sp in tl.pieces(-math.inf, math.inf):
        c = cell(b)
        c.sec, c.spd = c.sec + q - p, c.spd + sp * (q - p)
        c.rng.append((p, q))
    for u, ev in tl.samples:
        c, a = cell(int(u / tl.binw + 1e-9)), ev["ahead"]  # epsilon: a sample exactly on a bin edge starts that bin
        if a is not None:
            c.na += 1
            c.ahead += [a] if a >= 0 else []
            c.traf += 0 <= a <= 2.0
        if ev["cam"] is not None:
            c.cams[ev["cam"]] = c.cams.get(ev["cam"], 0) + 1
    for n, r in enumerate(recs):
        if r["t0"] == r["t1"]:
            if (b := tl.point(r["t0"])) is not None:
                cell(b).blk.setdefault(n, [0.0, r["vals"]])[0] += 1.0
        else:
            for b, p, q, _ in tl.pieces(r["t0"], r["t1"]):
                cell(b).blk.setdefault(n, [0.0, r["vals"]])[0] += q - p
    return cells


# ------------------------------------------------------------------ tables
def merged(ranges, gap=1.5):
    out = []
    for p, q in sorted(ranges):
        if out and p <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], q)
        else:
            out.append([p, q])
    return out


def row_of(cells, lo, hi, thr, shots):
    """cells: [(lap, Cell)] of one bin -> table row dict."""
    sec = sum(c.sec for _, c in cells)
    ents = {}
    for _, c in cells:
        for w, vals in c.blk.values():
            if w >= thr:
                for m, v in vals.items():
                    ents.setdefault(m, []).append((v, w))
    med = lambda m: statistics.median(v for v, _ in ents[m]) if m in ents else None
    wm = lambda m: sum(v * w for v, w in ents[m]) / sum(w for _, w in ents[m]) if m in ents else None
    laps = sorted({lap for lap, _ in cells})
    ah, na, cams = [x for _, c in cells for x in c.ahead], sum(c.na for _, c in cells), {}
    for _, c in cells:
        for k, n in c.cams.items():
            cams[k] = cams.get(k, 0) + n
    return {"lo": lo, "hi": hi, "seconds": sec, "speed_kmh": sum(c.spd for _, c in cells) / sec if sec else None,
            "ahead_s": sum(ah) / len(ah) if ah else None, "traffic_pct": 100.0 * sum(c.traf for _, c in cells) / na if na else None,
            "cam": "+".join(sorted(cams, key=lambda k: (-cams[k], k))) or None, "cams": cams,
            "fps_median": med("fps"), "fps_min": min((v for v, _ in ents.get("fps", [])), default=None),
            "frame_ms": med("frame"), "main_draws": wm("main"), "total_draws": wm("draws"),
            "resident_mb": wm("res"), "heap0_mb": wm("h0"), "blocks": len(ents.get("fps", [])),
            "worst": None, "times": [{"lap": lap, "from": utc_str(p), "to": utc_str(q)}
                                     for lap, c in sorted(cells, key=lambda x: x[0]) for p, q in merged(c.rng)],
            "shots": [s["file"] for s in shots if lo <= s["pct"] < hi or (hi == 100 and s["pct"] == 100)], "laps": laps,
            "shot": nearest_shot(shots, lo, hi)}


def nearest_shot(shots, lo, hi, reach=5.0):
    """The shot nearest to the bin centre: inside the bin, else the nearest within `reach` % of the bin edges (nearest=True)."""
    mid = (lo + hi) / 2
    inside = [s for s in shots if lo <= s["pct"] < hi or (hi == 100 and s["pct"] == 100)]
    near = [] if inside else [s for s in shots if lo - reach <= s["pct"] <= hi + reach]
    best = min(inside or near, key=lambda s: abs(s["pct"] - mid), default=None)
    return {"file": best["file"], "pct": best["pct"], "nearest": not inside} if best else None


def pick_rank(rows, rank_by):
    """-> (metric, label).  auto: fps if its bin medians differ by >= 1.0, else frame ms if >= 0.5, else draws."""
    if rank_by != "auto":
        return rank_by, rank_by
    def spread(k):
        v = [r[k] for r in rows if r["seconds"] > 0 and r[k] is not None]
        return max(v) - min(v) if v else None
    sf, sm = spread("fps_median"), spread("frame_ms")
    why = ["fps flat" if sf is not None else "no fps data"]
    if sf is not None and sf >= 1.0:
        return "fps", "fps"
    if sm is not None and sm >= 0.5:
        return "frame", "frame (%s)" % why[0]
    why.append("frame flat" if sm is not None else "no frame data")
    return "draws", "draws (%s)" % ", ".join(why)


def rank_key(rank_by, r):
    n = lambda v: -v if v is not None else 0.0
    if rank_by == "fps":
        return (r["fps_median"], n(r["frame_ms"]), n(r["total_draws"])) if r["fps_median"] is not None else None
    if rank_by == "frame":
        return (n(r["frame_ms"]), r["fps_median"] or 0.0, n(r["total_draws"])) if r["frame_ms"] is not None else None
    return (n(r["total_draws"]), n(r["frame_ms"]), r["fps_median"] or 0.0) if r["total_draws"] is not None else None


def make_table(lap, per_lap, o, shots):
    """per_lap: {lap: {bin: Cell}}; lap = K or 'all'."""
    nb, rows = round(100 / o.bin_pct), []
    laps = [lap] if lap != "all" else sorted(per_lap)
    for b in range(nb):
        cl = [(k, per_lap[k][b]) for k in laps if k in per_lap and b in per_lap[k]]
        sel = [s for s in (shots or []) if lap == "all" or s["lap"] == lap]
        rows.append(row_of(cl, b * o.bin_pct, (b + 1) * o.bin_pct, o.min_overlap_s, sel))
    used, label = pick_rank(rows, o.rank_by)
    keyed = [(rank_key(used, r), i) for i, r in enumerate(rows) if r["seconds"] > 0 and rank_key(used, r)]
    keyed.sort()
    for n, (_, i) in enumerate(keyed[:3]):
        rows[i]["worst"] = n + 1
    heat = "".join("." for _ in rows)
    if keyed:  # intensity 0..9 (9 = worst): position in the sorted key order by the ranking value
        val = {i: -k[0] for k, i in keyed}  # higher = worse for all three rankings
        lo_v, hi_v = min(val.values()), max(val.values())
        heat = "".join(str(round(9 * (val[i] - lo_v) / (hi_v - lo_v))) if i in val and hi_v > lo_v else ("0" if i in val else ".")
                       for i in range(nb))
    cams = {}
    for r in rows:
        for k, n in r["cams"].items():
            cams[k] = cams.get(k, 0) + n
    return {"lap": lap, "ranked_by": label, "metric": used, "heat": heat, "bins": rows, "cams": cams}


def f(v, nd=1):
    return "n/a" if v is None else "%.*f" % (nd, v)


def render_md(tables, o):
    out = ["# FM4 track load map (bin %g %%, --rank-by %s)" % (o.bin_pct, o.rank_by), ""]
    for t in tables:
        out += ["## %s" % ("All laps" if t["lap"] == "all" else "Lap %s" % t["lap"]), "",
                "Ranked by %s. Heat (one char per bin, 9 = worst, . = no data): `%s`" % (t["ranked_by"], t["heat"]), "",
                "| bin % | sec | speed km/h | ahead s | traffic % | cam | fps med | fps min | frame ms | main draws | draws | resident MB | heap0 MB | blocks | flag |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in t["bins"]:
            out.append("| %g-%g | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %d | %s |" % (
                r["lo"], r["hi"], f(r["seconds"]), f(r["speed_kmh"], 0), f(r["ahead_s"]), f(r["traffic_pct"], 0),
                r["cam"] or "n/a", f(r["fps_median"]), f(r["fps_min"]),
                f(r["frame_ms"], 2), f(r["main_draws"]), f(r["total_draws"]), f(r["resident_mb"], 0),
                f(r["heap0_mb"], 0), r["blocks"], "WORST #%d" % r["worst"] if r["worst"] else ""))
        if o.cam_check and len(t["cams"]) > 1:
            out += ["", "WARNING: %s mixes views: %s" % ("all laps" if t["lap"] == "all" else "lap %s" % t["lap"], ", ".join(
                "%s %d samples" % kv for kv in sorted(t["cams"].items(), key=lambda kv: (-kv[1], kv[0]))))]
        out += ["", "### Worst bins", ""]
        for r in sorted((r for r in t["bins"] if r["worst"]), key=lambda r: r["worst"]):
            out.append("- WORST #%d: %g-%g %% (fps median %s, frame ms %s, draws %s)" % (
                r["worst"], r["lo"], r["hi"], f(r["fps_median"]), f(r["frame_ms"], 2), f(r["total_draws"])))
            out.append("  - driven (UTC): " + ("; ".join("lap %s %s .. %s" % (x["lap"], x["from"], x["to"]) for x in r["times"]) or "n/a"))
            sh = r["shot"]
            out.append("  - screenshots: " + ("none" if not sh else sh["file"] + (" (nearest, d%03d)" % sh["pct"] if sh["nearest"] else "")))
        if not any(r["worst"] for r in t["bins"]):
            out.append("- no bin has the ranking metric (%s)" % t["ranked_by"])
        out.append("")
    return "\n".join(out)


# ------------------------------------------------------------------ main
class Fail(Exception):
    pass


def analyze(o):
    """-> list of tables (dicts)."""
    if not o.logs:
        raise Fail("no log files given")
    if o.bin_pct <= 0 or abs(round(100 / o.bin_pct) * o.bin_pct - 100) > 1e-9:
        raise Fail("--bin-pct must divide 100")
    aps, recs, ref, first = read_logs(o.logs, o.ref_lap_seconds)
    if not aps:
        raise Fail("no `Autopilot:` state lines in the log files")
    cumulative = o.dist_mode == "cumulative" or (o.dist_mode == "auto" and any((a["dist"] or 0) > 1.0 for a in aps))
    use_ref = None
    if o.dist_fallback == "laptime":
        use_ref = o.ref_lap_seconds or ref
    elif not any(a["dist"] is not None for a in aps):
        raise Fail("the Autopilot lines carry no `dist` field: no position information. Use --dist-fallback laptime "
                   "(reference lap: first `lap K done in` line or --ref-lap-seconds)")
    if o.dist_fallback == "laptime" and not use_ref and not any(a["dist"] is not None for a in aps):
        raise Fail("--dist-fallback laptime needs a reference lap: no `Autopilot: lap K done in` line and no --ref-lap-seconds")
    print("dist mode: %s%s" % ("cumulative" if cumulative else "within-lap",
                               ", lap-time fallback with %.3f s reference lap" % use_ref if use_ref else ""), file=sys.stderr)
    tl = Timeline(aps, cumulative, use_ref, o)
    if not tl.segs:
        raise Fail("no usable position segments (every sample excluded as grid / cool-down / stuck / camera, or gaps > --max-gap)")
    if o.profile:
        start = parse_utc(o.process_start_utc) if o.process_start_utc else first
        if not o.process_start_utc:
            print("warning: no --process-start-utc: the first log line (%s) is taken as process start" % utc_str(first), file=sys.stderr)
        recs = [r for r in recs if "fps" not in r["vals"]] + read_profile(o.profile, start, o.profile_offset_s)
    cells = accumulate(tl, recs)
    per_lap = {}
    for (lap, b), c in cells.items():
        per_lap.setdefault(lap, {})[b] = c
    shots = None
    if o.shots:
        shots = json.load(open(o.shots)).get("shots", [])
    laps = [o.lap] if o.lap != "all" else sorted(per_lap) + ["all"]
    return [make_table(l, per_lap, o, shots) for l in laps]


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a = ap.add_argument
    a("logs", nargs="*", metavar="LOG")
    a("--profile")
    a("--profile-offset-s", type=float, default=0.0, help="profile time + S = game process seconds")
    a("--process-start-utc", help="UTC of process start 'YYYY-MM-DD HH:MM:SS' (default: first log line)")
    a("--dist-mode", choices=["cumulative", "auto", "lap"], default="cumulative")
    a("--dist-fallback", choices=["none", "laptime"], default="none")
    a("--ref-lap-seconds", type=float)
    a("--bin-pct", type=float, default=5)
    a("--lap", default="all", help="lap number or all")
    a("--shots", help="windows.json written by fm4-run-control.py (its `shots` list)")
    a("--rank-by", choices=["auto", "fps", "frame", "draws"], default="auto",
      help="auto: fps if the bin medians differ by >= 1.0, else frame ms if >= 0.5, else draws")
    a("--md")
    a("--json")
    a("--skip-stuck", action="store_true", help="ignore samples with stuck > 0")
    a("--include-cooldown", action="store_true", help="keep samples with D >= laps")
    a("--max-gap", type=float, default=3.0, help="seconds between state lines that still interpolate")
    a("--min-overlap-s", type=float, default=0.5, help="a block counts for a bin only with this much overlap")
    a("--cam", metavar="VIEW", help="keep only samples with this cam (bumper, hood, cockpit, chase_near, chase_far; "
      "chase / chase2 accepted)")
    a("--any-cam", action="store_true", help="keep samples with cam countdown / tsc / none / unknown too")
    a("--cam-check", action="store_true", help="warn under each table whose lap mixes views")
    a("--selftest", action="store_true")
    return ap


def main(argv=None):
    ap = build_parser()
    o = ap.parse_args(argv)
    if o.selftest:
        return selftest()
    if o.cam:
        o.cam = rc.VIEW_CAM.get(o.cam, o.cam)
        if o.cam not in rc.CAMS and o.cam not in rc.NON_RACE_CAMS:
            ap.error("--cam wants one of %s" % ", ".join(rc.CAMS + sorted(rc.NON_RACE_CAMS)))
    if o.lap != "all":
        try:
            o.lap = int(o.lap)
        except ValueError:
            ap.error("--lap wants a number or all")
    try:
        tables = analyze(o)
    except (Fail, OSError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    md = render_md(tables, o)
    print(md)
    if o.md:
        open(o.md, "w").write(md + "\n")
    if o.json:
        json.dump({"bin_pct": o.bin_pct, "rank_by": o.rank_by, "tables": tables}, open(o.json, "w"), indent=1)
    return 0


# ------------------------------------------------------------------ selftest
BASE = calendar.timegm((2026, 12, 5, 12, 0, 0))
RACE = BASE + 10  # race second 0
MEM_FMT = ("Memory: heap 0 device: %d of 6700 MB (peak 514); heap 1: 96 of 24034 MB (peak 96); heap 2 device: 11 of 234 MB "
           "(peak 11); native surfaces 6 (22 MB); textures 66 MB; resident %d MB (peak 1711)")


def _fmt(t, msg, lvl="info", comp="core"):
    return "[%s] [%s] [%s] [t1] %s\n" % (utc_str(t), lvl, comp, msg)


def _zone(a, b):
    """Seconds of race interval (a, b] inside the heavy zone: lap seconds 48..54 of each 120 s lap."""
    return sum(max(0.0, min(b, 120 * k + 54) - max(a, 120 * k + 48)) for k in range(3))


def _blend(a, b, normal, heavy):
    z = _zone(a, b)
    return (normal * (b - a - z) + heavy * z) / (b - a)


def synth_log(with_dist=True, laps=2, cooldown=10, flat=(), extra=None):
    """Lines of a synthetic run: 120 s laps, heavy zone at lap seconds 48..54 (the 40-45 % bin); extra(j) = more state-line tail."""
    L, total = [], 120 * laps
    L.append(_fmt(RACE - 1, "Autopilot: lap 1/%d, pos 8/8, speed 0 km/h, lap time 0:00.000, stuck 0 s%s"
                  % (laps, ", dist -0.012" if with_dist else "")))
    for j in range(total + cooldown + 1):
        lap = min(1 + j // 120, laps)
        lt = j % 120 if j <= total else j - 120 * (laps - 1)
        d = ", dist %.3f" % (j / 120.0) if with_dist else ""
        L.append(_fmt(RACE + j, "Autopilot: lap %d/%d, pos 3/8, speed %.1f km/h, lap time %d:%06.3f, stuck 0 s%s"
                      % (lap, laps, 100 + (j % 120) * 0.5, lt // 60, lt % 60, d + (extra(j) if extra else ""))))
        if j % 120 == 0 and 0 < j <= total:
            L.append(_fmt(RACE + j, "Autopilot: lap %d done in 2:00.000" % (j // 120)))
    nf = draws = 0
    for k in range(0, total + cooldown):  # executor blocks (a, a+5] with a = 4 + 5k - 5 -> ends at race second 4 + 5k
        b, a = 4 + 5 * k, 4 + 5 * k - 5
        t = RACE + b
        L.append(_fmt(t, "FH1 native executor (Vulkan) gpu ms/frame over 150 frames (0 dropped): frame %.3f transfers 0.031 "
                      "resolves 0.151 clears 0.008 texture_reloads 0.000 texture_loads 0.014 between 0.001"
                      % _blend(a, b, 100 / 3.0, 100 / 3.0 if "frame" in flat else 80.0), "info", "gpu"))
        nf, draws = nf + 150, draws + round(_blend(a, b, 100, 300) * 150)
        L.append(_fmt(t, "FH1 native executor (Vulkan) frame=%d draws=%d resolves=632 surfaces=9 surface_mb=45 skips={}" % (nf, draws),
                      "info", "gpu"))
        L.append(_fmt(t, "FH1 native executor (Vulkan) gpu ms/frame by draw rendering: %s 1.810ms x%.1f; 0/12/1x/c3 0.200ms x11.0; "
                      "R 0/12/1x/c3 960x544 0.11ms x1.0" % (MAIN, _blend(a, b, 10, 20)), "info", "gpu"))
    for k in range((total + cooldown) // 10):  # submit timeline blocks ending at race second 4 + 10k
        b = 4 + 10 * k
        L.append(_fmt(RACE + b, "Vulkan submit timeline over 10.0 s (GPU span 10.0 s, 0 untimed): ms per second busy 21.5 idle 978.5; "
                      "guest x52.5/s busy 18.4 (own 22.1) idle-before 271.8; paint x%.1f/s busy 3.0 (own 7.8) idle-before 700.1"
                      % _blend(b - 10, b, 30, 30 if "fps" in flat else 12)))
    for abs_s in range(50, total + cooldown, 60):
        L.append(_fmt(RACE + abs_s, MEM_FMT % (500 + abs_s // 10, 1700 + abs_s), "info", "gpu"))
    L.sort(key=lambda s: s[1:24])  # the lines carry their own timestamps; the reader sorts again
    return L


def _run_json(logs, extra=()):
    d = tempfile.mkdtemp(prefix="fm4tm-")
    out = os.path.join(d, "o.json")
    import contextlib, io
    buf, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        rc_ = main(list(logs) + ["--json", out] + list(extra))
    res = json.load(open(out)) if rc_ == 0 and os.path.exists(out) else None
    shutil.rmtree(d)
    return rc_, res, buf.getvalue(), err.getvalue()


def _bin(res, lap, lo):
    t = next(t for t in res["tables"] if t["lap"] == lap)
    return next(r for r in t["bins"] if r["lo"] == lo)


def _near(a, b, tol=1e-3):
    return a is not None and abs(a - b) < tol


def selftest():
    d = tempfile.mkdtemp(prefix="fm4tm-")
    log = os.path.join(d, "game.log")
    open(log, "w").write("".join(synth_log()))
    rc_, res, md, _ = _run_json([log])
    assert rc_ == 0 and [t["lap"] for t in res["tables"]] == [1, 2, "all"], rc_  # cool-down lap 3 excluded
    for lap in (1, 2, "all"):
        t = next(t for t in res["tables"] if t["lap"] == lap)
        assert [r["lo"] for r in t["bins"] if r["worst"] == 1] == [40], (lap, [(r["lo"], r["worst"]) for r in t["bins"]])
        assert [r["lo"] for r in t["bins"] if r["worst"] == 2] == [35]
    # hand-computed bin 40-45 % of lap 1 = lap seconds 48..54:
    #  fps: submit block (44,54] = (6*12 + 4*30)/10 = 19.2, the only block overlapping it
    #  frame ms: blocks (44,49] = (4*100/3+80)/5 = 42.667 (1 s overlap) and (49,54] = 80 -> median 61.333
    #  main draws: (4*10+20)/5 = 12 (1 s) and 20 (5 s) -> 18.667; draws/frame: 140 (1 s) and 300 (5 s) -> 273.333
    #  speed: 100 + s/2 at s = 48..54 -> linear, mean 125.5; memory at race second 50: resident 1750, heap0 505
    b = _bin(res, 1, 40)
    assert _near(b["seconds"], 6.0) and _near(b["speed_kmh"], 125.5), b
    assert _near(b["fps_median"], 19.2) and _near(b["fps_min"], 19.2) and b["blocks"] == 1, b
    assert _near(b["frame_ms"], 61.333) and _near(b["main_draws"], 18.667) and _near(b["total_draws"], 273.333), b
    assert _near(b["resident_mb"], 1750) and _near(b["heap0_mb"], 505), b
    assert b["times"] == [{"lap": 1, "from": utc_str(RACE + 48), "to": utc_str(RACE + 54)}], b["times"]
    b2 = _bin(res, 2, 40)
    assert _near(b2["resident_mb"], 1870) and b2["times"][0]["from"] == utc_str(RACE + 168), b2
    ba = _bin(res, "all", 40)
    assert _near(ba["seconds"], 12.0) and _near(ba["resident_mb"], 1810) and len(ba["times"]) == 2 and ba["blocks"] == 2, ba
    assert _near(_bin(res, 1, 35)["fps_median"], 24.6) and _bin(res, 1, 0)["fps_median"] == 30.0
    assert "| 40-45 |" in md and md.count("WORST #1") >= 3 and "screenshots: none" in md
    allt = next(t for t in res["tables"] if t["lap"] == "all")
    assert allt["heat"][8] == "9" and len(allt["heat"]) == 20, allt["heat"]
    assert all(t["ranked_by"] == "fps" and t["metric"] == "fps" for t in res["tables"])
    # flat fps (the Linux server pins 30): auto falls back to frame ms, then to draws/frame
    for flat, label in ((("fps",), "frame (fps flat)"), (("fps", "frame"), "draws (fps flat, frame flat)")):
        fl = os.path.join(d, "flat.log")
        open(fl, "w").write("".join(synth_log(flat=flat)))
        _, rfl, mdf, _ = _run_json([fl])
        for t in rfl["tables"]:
            assert t["ranked_by"] == label and [r["lo"] for r in t["bins"] if r["worst"] == 1] == [40], (label, t["ranked_by"])
        assert "Ranked by " + label in mdf
    _, rfx, _, _ = _run_json([fl], ["--rank-by", "fps"])  # explicit fps on flat data still works, ties by bin order
    assert rfx["tables"][0]["ranked_by"] == "fps"
    # rank-by frame / draws agree on the heavy bin; --lap K gives one table; cool-down kept on request
    for rb in ("frame", "draws"):
        _, r2, _, _ = _run_json([log], ["--rank-by", rb, "--lap", "2"])
        assert [t["lap"] for t in r2["tables"]] == [2] and [r["lo"] for r in r2["tables"][0]["bins"] if r["worst"] == 1] == [40], rb
    _, r3, _, _ = _run_json([log], ["--include-cooldown"])
    assert [t["lap"] for t in r3["tables"]] == [1, 2, 3, "all"]
    _, r4, _, _ = _run_json([log], ["--dist-mode", "auto", "--bin-pct", "10"])  # D > 1 -> cumulative; 10 % bins
    assert [r["lo"] for r in r4["tables"][-1]["bins"] if r["worst"] == 1] == [40]
    # shots from windows.json
    w = os.path.join(d, "windows.json")
    json.dump({"shots": [{"utc": "x", "lap": 1, "pct": 40, "file": "shots/L1_d040.bmp", "dist": 0.4},
                         {"utc": "x", "lap": 2, "pct": 44, "file": "shots/L2_d044.bmp", "dist": 1.44}]}, open(w, "w"))
    _, r5, md5, _ = _run_json([log], ["--shots", w])
    assert _bin(r5, 1, 40)["shots"] == ["shots/L1_d040.bmp"] and _bin(r5, 2, 40)["shots"] == ["shots/L2_d044.bmp"]
    assert len(_bin(r5, "all", 40)["shots"]) == 2 and "shots/L1_d040.bmp" in md5
    json.dump({"shots": [{"utc": "x", "lap": 1, "pct": 37, "file": "shots/L1_d037.bmp", "dist": 0.37},
                         {"utc": "x", "lap": 1, "pct": 5, "file": "shots/L1_d005.bmp", "dist": 0.05}]}, open(w, "w"))
    _, r6, md6, _ = _run_json([log], ["--shots", w, "--lap", "1"])
    assert _bin(r6, 1, 40)["shot"] == {"file": "shots/L1_d037.bmp", "pct": 37, "nearest": True} and _bin(r6, 1, 40)["shots"] == []
    assert _bin(r6, 1, 35)["shot"]["nearest"] is False and "shots/L1_d037.bmp (nearest, d037)" in md6
    # no dist: clear message and exit 2, then the lap-time fallback finds the same bin
    nod = os.path.join(d, "nodist.log")
    open(nod, "w").write("".join(synth_log(with_dist=False)))
    rc_, _, _, err = _run_json([nod])
    assert rc_ == 2 and "no `dist` field" in err, (rc_, err)
    rc_, rf, _, _ = _run_json([nod], ["--dist-fallback", "laptime"])
    assert rc_ == 0 and [r["lo"] for r in next(t for t in rf["tables"] if t["lap"] == "all")["bins"] if r["worst"] == 1] == [40]
    assert _near(_bin(rf, 1, 40)["fps_median"], 19.2) and _near(_bin(rf, 1, 40)["seconds"], 6.0)
    rc_, _, _, err = _run_json([nod], ["--dist-fallback", "laptime", "--ref-lap-seconds", "120"])
    assert rc_ == 0
    # rotation: the log split into game.1.log (older) + game.log; order on the command line does not matter
    lines = synth_log()
    cut = len(lines) * 6 // 10
    g1, g0 = os.path.join(d, "game.1.log"), os.path.join(d, "game.0.log")
    open(g1, "w").write("".join(lines[:cut]))
    open(g0, "w").write("".join(lines[cut:]))
    for order in ([g0, g1], [g1, g0]):
        _, rr, _, _ = _run_json(order)
        assert rr["tables"] == res["tables"], "rotation changed the result"
    # rex_profile: process seconds -> UTC with an offset; its fps replaces the submit-timeline fps
    prof = os.path.join(d, "rex_profile.log")
    with open(prof, "w") as pf:
        pf.write("==== 0.0 s | mode: startup | game 0.0 fps | CPU total 0% | x\n")
        for k in range(0, 24):
            ab = 4 + 10 * k
            pf.write("==== %.1f s | mode: normal | game %.1f fps | CPU total 72%% (400%% = 4 cores) | process 3185/3189 MB\n"
                     % (100 + ab - 3, _blend(ab - 10, ab, 30, 12) - 1))
    _, rp, _, _ = _run_json([log], ["--profile", prof, "--profile-offset-s", "3", "--process-start-utc", utc_str(RACE - 100)[:19]])
    assert _near(_bin(rp, 1, 40)["fps_median"], 18.2) and _bin(rp, 1, 40)["worst"] == 1, _bin(rp, 1, 40)
    # --skip-stuck drops stuck samples (one stuck second breaks two segments)
    st = synth_log()
    st = [ln.replace("speed 125.0 km/h, lap time 0:50.000, stuck 0 s", "speed 125.0 km/h, lap time 0:50.000, stuck 2 s") for ln in st]
    open(os.path.join(d, "stuck.log"), "w").write("".join(st))
    _, rs, _, _ = _run_json([os.path.join(d, "stuck.log")], ["--skip-stuck"])
    assert _near(_bin(rs, 1, 40)["seconds"], 4.0), _bin(rs, 1, 40)["seconds"]
    _selftest_cam(d, log, res)
    print("synthetic track map ok")
    _selftest_real(d)
    shutil.rmtree(d)
    print("SELFTEST OK")
    return 0


def _selftest_cam(d, log, res):
    """ahead / traffic / cam columns: cam is countdown for j < 3, cockpit until j = 51 of lap 1, hood afterwards;
    ahead is 1.0 s (traffic) at j = 48..51, 6.0 s at 52..53, -1.0 elsewhere in lap 1 and 6.0 s in lap 2."""
    ex = lambda j: ", gap 2.5 s, ahead %.1f s, cam %s" % (
        (1.0 if 48 <= j <= 51 else 6.0 if j in (52, 53) else -1.0) if j < 120 else 6.0,
        "countdown" if j < 3 else "cockpit" if j < 52 else "hood")
    cl = os.path.join(d, "cam.log")
    open(cl, "w").write("".join(synth_log(extra=ex)))
    _, rr, md, _ = _run_json([cl])
    b = _bin(rr, 1, 40)  # samples j = 48..53
    assert _near(b["ahead_s"], 16 / 6.0) and _near(b["traffic_pct"], 100 * 4 / 6.0) and b["cam"] == "cockpit+hood", b
    assert b["cams"] == {"cockpit": 4, "hood": 2}, b
    b0 = _bin(rr, 1, 0)  # countdown samples 0..2 break the segments before j = 3: 3..6 = 3 s, one cam, no ahead >= 0
    assert _near(b0["seconds"], 3.0) and b0["cam"] == "cockpit" and b0["ahead_s"] is None and _near(b0["traffic_pct"], 0.0), b0
    assert _near(_bin(rr, 2, 40)["ahead_s"], 6.0) and _near(_bin(rr, 2, 40)["traffic_pct"], 0.0) and _bin(rr, 2, 40)["cam"] == "hood"
    assert "| ahead s | traffic % | cam |" in md and "cockpit+hood" in md and "WARNING" not in md
    _, ra, _, _ = _run_json([cl], ["--any-cam"])
    b0 = _bin(ra, 1, 0)
    assert _near(b0["seconds"], 6.0) and b0["cam"] == "cockpit+countdown", b0
    _, rh, _, _ = _run_json([cl], ["--cam", "hood", "--lap", "1"])  # only j >= 52: the 40-45 % bin keeps 52..54 = 2 s
    assert [t["lap"] for t in rh["tables"]] == [1] and _near(_bin(rh, 1, 40)["seconds"], 2.0), _bin(rh, 1, 40)
    assert _bin(rh, 1, 40)["cam"] == "hood" and _near(_bin(rh, 1, 40)["ahead_s"], 6.0) and _bin(rh, 1, 0)["seconds"] == 0
    assert _run_json([cl], ["--cam", "cockpit", "--lap", "1"])[1]["tables"][0]["cams"] == {"cockpit": 49}
    rc_, _, _, err = _run_json([cl], ["--cam", "chase2"])  # chase_far never occurs: nothing left to analyse
    assert rc_ == 2 and "no usable position segments" in err, (rc_, err)
    _, rk, mdk, _ = _run_json([cl], ["--cam-check", "--lap", "1"])
    assert "WARNING: lap 1 mixes views: hood 68 samples, cockpit 49 samples" in mdk, mdk
    _, rk2, mdk2, _ = _run_json([cl], ["--cam-check", "--cam", "hood", "--lap", "1"])
    assert "WARNING" not in mdk2
    # logs without the fields: columns are n/a, --cam-check stays silent
    b = _bin(res, 1, 40)
    assert b["ahead_s"] is None and b["traffic_pct"] is None and b["cam"] is None and b["cams"] == {}, b
    _, _, mdn, _ = _run_json([log], ["--cam-check"])
    assert "| n/a | n/a | n/a |" in mdn and "WARNING" not in mdn
    with __import__("contextlib").redirect_stderr(__import__("io").StringIO()), __import__("contextlib").suppress(SystemExit):
        assert main([log, "--cam", "sideways"]) is None  # ap.error exits 2


REAL = os.path.join(os.path.dirname(HERE), "out/track-load-A-20261205/data/game3full.log")


def _selftest_real(d):
    """Real executor / submit / memory line formats under a synthetic state timeline."""
    if not os.path.exists(REAL):
        print("real sample not found, skipped")
        return
    rc_, _, _, err = _run_json([REAL], ["--dist-fallback", "laptime"])  # the sample has no Autopilot lines
    assert rc_ == 2 and "Autopilot" in err, (rc_, err)
    rc_, _, _, err = _run_json([REAL])
    assert rc_ == 2, rc_
    marks = ("native executor (Vulkan)", "Vulkan submit timeline", "] Memory: heap")
    keep, t_first = [], None
    for ln in open(REAL, errors="replace"):
        ev = rc.parse_line(ln)
        if ev and any(m in ln for m in marks):
            t_first = t_first or ev["t"]
            if ev["t"] - t_first > 400:
                break
            keep.append(_fmt(BASE + ev["t"] - t_first + 4, ln.split("] ", 4)[4]))
    # 70 s laps (D = j / 70), 5 laps, from before the first stat line to the end
    n = int(400 / 70) + 1
    ap = [_fmt(BASE + j, "Autopilot: lap %d/%d, pos 3/8, speed 150.0 km/h, lap time 0:%02d.000, stuck 0 s, dist %.3f"
               % (min(1 + j // 70, n), n, j % 70, j / 70.0)) for j in range(0, 405)]
    p = os.path.join(d, "real.log")
    open(p, "w").write("".join(ap + keep))
    rc_, rr, md, _ = _run_json([p], ["--bin-pct", "10"])
    assert rc_ == 0, rc_
    agg = next(t for t in rr["tables"] if t["lap"] == "all")
    for key in ("fps_median", "fps_min", "frame_ms", "main_draws", "total_draws", "resident_mb", "heap0_mb"):
        assert any(r[key] is not None for r in agg["bins"]), "real lines: no %s parsed" % key
    assert all(r["fps_median"] is None or 5 < r["fps_median"] < 1000 for r in agg["bins"])
    print("real line formats ok: bins with fps %d/10, main draws e.g. %s"
          % (sum(r["fps_median"] is not None for r in agg["bins"]), f(next(r["main_draws"] for r in agg["bins"] if r["main_draws"] is not None))))


if __name__ == "__main__":
    sys.exit(main())
