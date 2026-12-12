#!/usr/bin/env python3
"""Run controller for a Linux reference run of the FM4 static recompilation.

The game is started separately (tools/fm4-linux-run.sh) in <run-dir>; this tool never starts or
kills it.  It tails <run-dir>/game.log, parses the `Autopilot:` lines and drives the game by
APPENDING scripted-input lines to <run-dir>/input.txt (format: `<start s> <duration s> <control>...`,
times from game process start; "now" = time.time() - the number in <run-dir>/start_epoch.txt).
It does menus (route), camera switches (BACK), measurement windows, stop and abort.

Outputs: <run-dir>/windows.json and <run-dir>/windows.txt (`label|start|end`, whole UTC seconds,
the format fm4-load-windows.py reads), <run-dir>/autopilot_track.jsonl (one object per Autopilot state
sample, input of fm4-track-map.py) and, with --shot-every-pct P, screenshot requests by lap position
(<run-dir>/input.txt.shot -> <run-dir>/shots/L<lap>_d<pct>.bmp, listed under `shots` in windows.json).
The optional `, dist D` tail of the state line is TOTAL progress in laps (1.473 = 47 % into lap 2);
D < 0 is the starting grid, D >= laps is the cool-down lap (neither is used for shots).
Exit codes: 0 finished, 2 usage/config, 3 stuck/stopped/silence, 4 menu route failed (also a failed
screen check), 5 timeout.
The freeplay route is CHECKPOINTED: it is split into phases at screen checks.  A check takes screenshots
(see above) until the screen is right, then the next phase is scheduled relative to that moment.
  car check (before the car-pick A; on unless --allow-disc2-car and no --expect-car): the red "DISC 2" ribbon
    must be absent and, with --expect-car NAME, the picture box (--pic-box, tolerance --pic-tol) must match <ref-dir>/car-NAME.bmp
  env check (before the environment-pick A; only with --expect-env NAME): picture box matches <ref-dir>/env-NAME.bmp
Store a reference while the game sits on that screen:  --run-dir D --capture-ref env-NAME  (or car-NAME).
A failed check saves <run-dir>/shots/verify-<env|car>-actual.bmp, aborts the run and exits 4.
A window for the starting view exists only with an empty --camera-plan; otherwise start the plan
with `t0:<view>` (or `lap1:<view>`), which opens a window without any press when the view matches.
Camera, closed loop: newer builds end the state line with `, gap G s, ahead A s, cam V` (all optional).  When V is
present the camera switch is driven by it instead of by an assumed view.  Plan names map to the log's V:
bumper=bumper, chase=chase_near, chase2=chase_far, cockpit=cockpit, hood=hood; one BACK press steps through
that list in this order (bumper, chase_near, chase_far, cockpit, hood) and wraps.  A switch computes the presses from
the CURRENT V, and 4 s of log time after the last press (if V still differs: a press was lost, the game lagged) it
recomputes and presses again, at most 3 retries, then aborts with exit 3 `camera did not reach <view>`.  While V is
countdown / tsc / none / unknown nothing is pressed (the switch waits).  A window opens at the first state line whose
V equals the target, --settle s after V first matched (samples of other views never belong to a window: it is closed
at the first sample whose V differs); windows.json gets `cam_seen`, `mean_ahead_s` (ahead >= 0 only),
`traffic_ahead_share` (share of samples with a known ahead that have 0 <= ahead <= 2 s) and `mean_gap_s`.
Without V in the log everything works as before (assumed view, --camera-now).

Route `screens` (CLOSED LOOP, replaces the timetable of `freeplay`): a button is pressed only after the current screen was
recognised by comparing a screenshot box with a reference BMP (<ref-dir>/NAME.bmp, saved with --capture-ref NAME while the
game shows that screen), and selections are steered ("press RIGHT until the screen shows maker-cadillac"), never counted.
The game's menus run at 7-10 fps and drop presses: after each press the route waits --settle-menu s, takes a screenshot,
and presses again only when the screen proves the press was lost.  Steering (press_until): nothing is pressed while the target is shown or was shown once and is not yet confirmed
(--confirm-tries screenshots); a start screen that already is the target needs no press; when the target was seen and the
screen then rests on something else (a late queued press) the opposite key is pressed once per overshot step, at most 3
corrections; `expected` bounds the presses (expected + 2).  Every screenshot is logged with its diff to the target and to the
start reference in <run-dir>/route-trace.log.  UI hook: once game.log holds a `UI screen:` line, the route uses --verify-every 0.5 (default 3.5), --settle-menu 0.8 (3),
--confirm-tries 1 (4), --title-gap 4 (15) and --title-delay 0 (60).  An option given on the command line and a step value
from --route-file win.  A press step repeats a press that logged no new scene at all (dropped) after a short gap: 2 s with
`scene`, else 3 s (title: --title-gap 4); once any new scene line appeared the full `gap` applies.  A steering press does not
count as lost before 3 s.
The main-menu tiles play a video: their steps compare the static top edge
band of the tiles (0.06,0.405,0.94,0.43).
A step succeeds ONLY when the screen that should follow shows in two consecutive screenshots; "the old screen is gone" never
counts (a blink or fade would pass for it).  Built-in steps (refs: --maker M --car C --env E --track T; --expect-env/
--expect-car are aliases of --env/--car):
  title (A every --title-gap s, max --title-tries, until main-playcareer shows; the title box uses --title-tol 14 because
  it animates), main-steer (RIGHT until main-freeplay), main-enter (A -> quickrace), quickrace-enter (A -> maker-first),
  maker-steer (RIGHT until maker-M, max 30), maker-pick (A -> car-first-M, the first car of that maker), car-steer (RIGHT
  until car-C, max 8), car-pick (Disc 2 ribbon guard on the first press, then A every --car-gap s until env-first shows,
  max 6: the first A only shows the car's beauty view, the next opens Assists & Difficulty, whose blurred changing
  background has no stable reference; an extra A there is harmless), env-steer (RIGHT until env-E, max 40), env-pick (A -> track-T; without that ref: press and wait 6 s),
  go-race (A -> prerace, up to --load-timeout; without track-T or prerace: one blind press), load (wait for `prerace`,
  without that ref a fixed 70 s), final (A A 1.5 s apart, then the usual wait for the race).
Every wait has a timeout (--step-timeout); on timeout or when the press limit is hit the run aborts with exit 4 and a
reason naming the step and the best diff seen, e.g. `step maker-steer: maker-cadillac not reached after 30 presses (best
diff 31.2)`; the last frame is kept as <run-dir>/shots/verify-<step>-actual.bmp.  Missing references (all listed) are a
usage error, exit 2, reported before any press; --check-refs only lists them (exit 0 / 2).  Every <ref-dir>/deadend-*.bmp
is compared with the frame region (0.2,0.2,0.8,0.8) at every screenshot (--deadend-tol): a match aborts at once (exit 4)
with the file name in the reason (the 'INSERT DISC 2' screen is the known one).  --gap-scale scales every wait and
timeout of this route.  --dry-run prints the step table.
--route-file PATH replaces the built-in table by a JSON list of steps (string values may contain {maker} {car} {env}
{track}).  Keys of a step:
  name          unique id, used in messages and in shots/verify-<name>-actual.bmp (required)
  action        press | press_until | wait (required)
  ref           reference name (without .bmp) of the screen the step starts on; compared inside `box`
  box           [x0,y0,x1,y1] fractions of the frame for ref (default: --pic-box, the big picture area of the select screens)
  tol           largest mean abs diff (0-255) that still matches `ref` (default --pic-tol 3.0); target_tol: the same for
                target_ref (default: tol)
  key           button for press/press_until (default A); count (default 1) presses of it count_gap (1.5) s apart
  target_ref    screen the step must reach, matched in two consecutive screenshots: press_until presses `key` until it
                matches (needs max_presses); press presses `key` and repeats it (when still on `ref`, after `gap` s, at most
                max_presses) until it matches.  A press step has ref AND target_ref, or neither (blind press)
  expected      press_until only: RIGHT presses expected from the start screen to the target; the step never presses more than
                expected + 2 times (presses that did not move the screen are not counted); built-in for cadillac 11, cts 1,
                catalunya 2 and main-freeplay 3
  repress_any   true: a press step repeats after `gap` s at ANY screen that is not the target (up to max_presses; the last press
                waits `timeout`).  Decision: safe ONLY where an extra key on an intermediate screen is harmless (built-in:
                title, car-pick = beauty view, assists, go-race = loading); never on steering steps or on a screen where
                the key would pick something.  Without it a press step repeats only while the ref screen is still shown
  target_box    box for target_ref (default: box)
  max_presses   press limit (press: default 3; press_until: required)
  timeout       seconds for any single wait (default --step-timeout); gap: seconds before a lost press is repeated (8);
                settle: seconds between a press and the next screenshot (--settle-menu)
  optional      list of "ref" / "target_ref": that reference may be missing; the step then presses once without checking
                and sleeps fallback_wait s (for a wait step: only sleeps)
  guard         "disc2": abort when the DISC 2 ribbon is on the frame before a press (unless --allow-disc2-car)
  min_game_s    do not press before this game second (title: --title-delay)
A press step without ref and target_ref is a blind press (the final A A); press_until without ref first waits for a
stable screen.
"""
import argparse, calendar, glob, json, operator, os, random, re, shutil, struct, sys, tempfile, threading, time

VIEWS = ["bumper", "chase", "chase2", "cockpit", "hood"]  # also the BACK cycle order
VIEW_CAM = {"bumper": "bumper", "chase": "chase_near", "chase2": "chase_far", "cockpit": "cockpit", "hood": "hood"}
CAMS = [VIEW_CAM[v] for v in VIEWS]  # the log's `cam V` of each plan view, same order
NON_RACE_CAMS = {"countdown", "tsc", "none", "unknown"}  # shared with fm4-track-map.py
RETRY_WAIT, MAX_RETRIES = 4.0, 3  # closed-loop camera: log seconds after the last press, retries
TS = re.compile(r"^\[(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\.(\d{3})\]")
AP = re.compile(r"Autopilot: lap (\d+)/(\d+), pos (\d+)/(\d+), speed (-?[\d.]+) km/h, "
                r"lap time (\d+):(\d\d(?:\.\d+)?), stuck ([\d.]+) s(?:, dist (-?[\d.]+))?"
                r"(?:, gap (-?[\d.]+) s)?(?:, ahead (-?[\d.]+) s)?(?:, cam (\w+))?")
DONE = re.compile(r"Autopilot: lap (\d+) done in (\d+):(\d\d(?:\.\d+)?)")
STOPPED = re.compile(r"Autopilot: stopped for ([\d.]+) s")
LOST = re.compile(r"Autopilot: the player.s car is not among the race participants")
UI = re.compile(r"UI screen: (\w+) \(scene \d+\)")  # the game logs each UI scene it creates
MARK = re.compile(r"Render scenario \S+ pushed: race MSAA, tiling 2")
PRESS = 0.2  # duration of every scripted press
PRESS_LEAD = 0.5  # screens route: a press is scheduled this far (at most --lead) ahead of "now"
# option: (default, value once the game logs `UI screen:` lines); an option given on the command line is used as it is
TIMING = {"verify_every": (3.5, 0.5), "settle_menu": (3.0, 0.8), "confirm_tries": (4, 1), "title_gap": (15.0, 4.0),
          "title_delay": (60.0, 0.0)}
BURST_GAP = 0.5  # hook mode steering: spacing of the presses sent at once (menus render at 7-10 fps)
CAPTURE_POLL = 0.2  # seconds between looks for the screenshot file (the selftest makes it shorter)
DEAD_BOX = (0.2, 0.2, 0.8, 0.8)  # region compared with the deadend-*.bmp references


def parse_line(line):
    """Return a dict (kind ap|done|stopped|mark|other, ts string, t epoch, fields) or None without timestamp."""
    m = TS.match(line)
    if not m:
        return None
    y, mo, d, h, mi, s, ms = map(int, m.groups())
    ev = {"kind": "other", "t": calendar.timegm((y, mo, d, h, mi, s)) + ms / 1000.0,
          "ts": "%04d-%02d-%02d %02d:%02d:%02d.%03d" % (y, mo, d, h, mi, s, ms)}
    if (a := AP.search(line)):
        ev.update(kind="ap", lap=int(a[1]), laps=int(a[2]), pos=int(a[3]), cars=int(a[4]),
                  speed=float(a[5]), laptime=int(a[6]) * 60 + float(a[7]), stuck=float(a[8]),
                  dist=float(a[9]) if a[9] is not None else None,
                  gap=float(a[10]) if a[10] is not None else None, ahead=float(a[11]) if a[11] is not None else None,
                  cam=a[12])
    elif (a := DONE.search(line)):
        ev.update(kind="done", lap=int(a[1]), laptime=int(a[2]) * 60 + float(a[3]))
    elif (a := STOPPED.search(line)):
        ev.update(kind="stopped", secs=float(a[1]))
    elif LOST.search(line):
        ev["kind"] = "lost"
    elif MARK.search(line):
        ev["kind"] = "mark"
    return ev


def lap_pos(ev, cumulative, ref=None):
    """Lap position of an `ap` event as (kind, lap_idx, frac); shared with fm4-track-map.py.
    kind: ok | grid (dist < 0, no position) | cooldown (cumulative dist >= laps; lap_idx/frac still filled) |
    none (no dist and no ref).  Cumulative dist: lap_idx = floor(D)+1, frac = D mod 1; within-lap dist: lap from
    the L field, frac = D; without dist and with ref (lap seconds): frac = lap time / ref (shortcut: clamped below 1)."""
    d = ev.get("dist")
    if d is None:
        return ("ok", ev["lap"], min(ev["laptime"] / ref, 0.9999)) if ref else ("none", None, None)
    if d < 0:
        return "grid", None, None
    if not cumulative:
        return "ok", ev["lap"], min(d, 1.0)
    return ("cooldown" if d >= ev["laps"] else "ok"), int(d) + 1, d % 1.0


class Tail:
    """Poll-based tail of a rotating log: drains the old file to EOF, then follows the new one."""

    def __init__(self, path, from_start):
        self.path, self.f, self.buf = path, None, b""
        self._open(seek_end=not from_start)

    def _open(self, seek_end):
        try:
            self.f = open(self.path, "rb")
        except FileNotFoundError:
            return
        self.ino = os.fstat(self.f.fileno()).st_ino
        if seek_end:
            self.f.seek(0, 2)

    def poll(self):
        if self.f is None:
            self._open(False)  # the file appeared after we started: read it all
            if self.f is None:
                return []
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            st = None
        if st and st.st_ino == self.ino and st.st_size < self.f.tell():  # truncated in place
            self.f.seek(0)
            self.buf = b""
        data = self.f.read()
        rotated = st is not None and st.st_ino != self.ino
        if rotated:  # shortcut: only one rotation per poll is followed, a second one loses a file
            data += self.f.read()  # the game may have written between our read and the rename
        self.buf += data
        parts = self.buf.split(b"\n")
        self.buf = parts.pop()
        if rotated:
            if self.buf:
                parts.append(self.buf)
            self.buf = b""
            self.f.close()
            self.f = None
            self._open(False)
        out = [p.decode("utf-8", "replace").rstrip("\r") for p in parts]
        return out + (self.poll() if rotated and self.f else [])


def freeplay_phases(o):
    """Freeplay route as phases [(steps, check)]; steps = [(offset, controls, label)] relative to the phase start
    (unscaled; multiplied by --gap-scale when placed), check = (kind, offset) or None for the last phase.  A phase
    ends with a screen check when the car check (ribbon guard / --expect-car) or the env check (--expect-env) is on;
    the presses after a check start at offset 0 (= when the check passed + --lead)."""
    car_chk = bool(o.expect_car) or not o.allow_disc2_car
    env_chk = bool(o.expect_env)
    phases, cur, base = [], [], 0.0

    def P(off, c, label):
        cur.append((off - base, c, label))

    def rights(t, n, step, gap, label):  # n RIGHT presses, returns offset of the A that follows
        for i in range(n):
            P(t + step * i, "RIGHT", label)
        return (t + step * (n - 1) if n else t - step) + gap

    def A(t, label):
        P(t, "A", label)
        return t

    def cut(kind, a_off):  # close the phase; the check runs when the A at a_off would have been pressed, minus --lead
        nonlocal base
        last = max(t for t, *_ in cur)
        phases.append((sorted(cur), (kind, max(a_off - base - o.lead / o.gap_scale, last + 1))))
        cur.clear()
        base = a_off
        return a_off

    for i in range(o.title_presses):  # the game loses the first title press; all later steps follow the last one
        A(o.title_gap * i, "title %d/%d" % (i + 1, o.title_presses))
    L = o.title_gap * (o.title_presses - 1)
    rights(L + 14, 3, 2, 0, "main menu to FREE PLAY")
    A(L + 22, "enter FREE PLAY")
    A(L + 36, "Quick Race")
    t = A(rights(L + 52, o.maker_rights, 2, 8, "manufacturer"), "manufacturer pick")
    a = rights(t + 12, o.car_rights, 2, 8, "car")
    if car_chk:
        a = cut("car", a)
    t = A(a, "car pick")
    t = A(t + 14, "assists")
    a = rights(t + 20, o.env_rights, 2, 6, "environment")
    if env_chk:
        a = cut("env", a)
    t = A(a, "environment pick")
    # shortcut: the 12 s gap before the track RIGHTs is not part of the proven list, copied from fm4-soak-append.py
    t = A(rights(t + 12, o.track_rights, 2.5, 6, "track"), "GO RACE")
    P(t + 60, "A", "pre-race A (1/2)")
    P(t + 61.5, "A", "pre-race A (2/2)")
    phases.append((sorted(cur), None))
    return phases


def route_steps(o, now):
    """Menu route as ([(steps, check)] phases, T0 game s of the first press); see freeplay_phases."""
    T0 = now + o.lead
    if o.route == "freeplay":
        return freeplay_phases(o), max(T0, o.title_delay)
    if o.route == "trackselect":
        steps = [(0, "A", "GO RACE"), (60, "A", "pre-race A (1/2)"), (61.5, "A", "pre-race A (2/2)")]
    elif o.route == "prerace":
        steps = [(0, "A", "pre-race A (1/2)"), (1.5, "A", "pre-race A (2/2)")]
    else:
        steps = []
    return [(steps, None)], T0


def place(rel, start, g):
    """Phase steps -> [(game s, duration, controls, label)] with the phase starting at game second `start`."""
    return [(start + g * off, PRESS, c, label) for off, c, label in rel]


def fmt_input(steps):
    return "".join("%.2f %.1f %s\n" % (t, d, c) for t, d, c, *_ in steps)


def append_input(path, text):
    """Append text in ONE write call; make sure the file ends with a newline first."""
    pre = ""
    if os.path.exists(path) and os.path.getsize(path):
        with open(path, "rb") as f:
            f.seek(-1, 2)
            pre = "" if f.read(1) == b"\n" else "\n"
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, (pre + text).encode())
    finally:
        os.close(fd)


def write_atomic(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def say(msg):
    print(msg, flush=True)


# ---- screen checks: BMP helpers.  An image is (width, height, RGB bytes, rows top-down). ----
def read_bmp(path):
    """24-bit uncompressed BMP (bottom-up or top-down) -> (w, h, RGB bytes)."""
    with open(path, "rb") as f:
        b = f.read()
    if len(b) < 54 or b[:2] != b"BM":
        raise ValueError("%s: not a BMP" % path)
    off, _, w, h, _, bpp, comp = struct.unpack_from("<IIiiHHI", b, 10)
    top_down, h = h < 0, abs(h)
    stride = (w * 3 + 3) & ~3
    if bpp != 24 or comp != 0 or w <= 0 or h == 0 or len(b) < off + stride * h:
        raise ValueError("%s: not a complete 24-bit BMP (bpp %d, compression %d, %dx%d)" % (path, bpp, comp, w, h))
    rows = [b[off + i * stride:off + i * stride + w * 3] for i in range(h)]
    if not top_down:
        rows.reverse()
    bgr = b"".join(rows)
    rgb = bytearray(len(bgr))
    rgb[0::3], rgb[1::3], rgb[2::3] = bgr[2::3], bgr[1::3], bgr[0::3]
    return w, h, bytes(rgb)


def crop(img, box):
    """Fractional box (x0, y0, x1, y1) of an image -> a smaller image (at least 1x1)."""
    w, h, d = img
    x0, y0 = min(int(box[0] * w), w - 1), min(int(box[1] * h), h - 1)
    x1, y1 = min(max(int(round(box[2] * w)), x0 + 1), w), min(max(int(round(box[3] * h)), y0 + 1), h)
    return x1 - x0, y1 - y0, b"".join(d[(y * w + x0) * 3:(y * w + x1) * 3] for y in range(y0, y1))


def region_diff(a, b):
    """Mean absolute difference per channel (0-255) of two crops; b is resampled to a's size (nearest) if needed."""
    (aw, ah, ad), (bw, bh, bd) = a, b
    if (aw, ah) != (bw, bh):
        cols = [x * bw // aw * 3 for x in range(aw)]
        src = bd
        bd = b"".join(src[r + c:r + c + 3] for r in [y * bh // ah * bw * 3 for y in range(ah)] for c in cols)
    return sum(map(abs, map(operator.sub, ad, bd))) / len(ad)


def ribbon_fraction(img, box):
    """Fraction of pixels with R > 150, G < 70, B < 70 (the red DISC 2 ribbon) inside the box."""
    w, h, d = crop(img, box)
    return sum(1 for r, g, b in zip(d[0::3], d[1::3], d[2::3]) if r > 150 and g < 70 and b < 70) / (w * h)


def capture(run_dir, path, timeout=10.0):
    """Ask the game for one screenshot at `path` (see maybe_shot) and return its image, or None after `timeout` s."""
    path, req, end = os.path.abspath(path), os.path.join(run_dir, "input.txt.shot"), time.time() + timeout
    os.makedirs(os.path.dirname(path), exist_ok=True)  # the game does not create directories
    while os.path.exists(req):  # a request is still pending: never overwrite it
        if time.time() > end:
            return None
        time.sleep(0.05)
    if os.path.exists(path):
        os.remove(path)  # a stale file would pass for the new shot
    write_atomic(req, path + "\n")
    while time.time() < end:
        time.sleep(CAPTURE_POLL)
        if os.path.exists(path):  # the game renames <path>.tmp into place, so the file is complete
            try:
                return read_bmp(path)
            except (OSError, ValueError, struct.error):
                pass
    return None


# ---- screens route: step table, validation, reference files ----
TITLE_BOX, ROW_BOX = (0.08, 0.80, 0.45, 0.87), (0.05, 0.38, 0.95, 0.84)
# The selected main-menu tile plays a video, so the tile row is useless; the red selection frame sits on the static top edge of
# the tiles (pc vs fp: 22.0 there, 5.2 in the label band).  ROW_BOX is only used by the selftest to animate the tile area.
EDGE_BOX = (0.06, 0.405, 0.94, 0.43)
OPPOSITE = {"RIGHT": "LEFT", "LEFT": "RIGHT", "UP": "DOWN", "DOWN": "UP"}
# RIGHT presses from the first entry to the target (a steering step never presses more than this + 2); unknown targets: none
EXPECTED = {"maker": {"cadillac": 11}, "car": {"cts": 1}, "env": {"catalunya": 2}}
STEP_KEYS = ("name", "action", "ref", "box", "tol", "key", "target_ref", "target_box", "max_presses", "timeout", "gap",
             "settle", "optional", "fallback_wait", "guard", "min_game_s", "count", "count_gap", "target_tol", "repress_any", "expected",
             "scene", "after")
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class RouteFail(Exception):
    """A closed-loop route step failed; the text is the abort reason (exit 4)."""


def screen_route(o):
    """The built-in `screens` table (a list of raw step dicts, see the module doc for the keys)."""
    mk, car, env, trk = o.maker, o.car_name, o.env_name, o.track
    # The name strip holds little text on a dark band (maker-first vs maker-cadillac differ by 6.7 there), the big picture area
    # (logo / car / environment) differs by 18-44: every select screen is compared there with the tight --pic-tol.
    nb, row, pt = list(o.pic_box), list(EDGE_BOX), o.pic_tol  # shortcut: the track and pre-race boxes are the same
    # picture box, not measured on the real screens (pre-race may animate): tune them with --route-file
    ex = lambda kind, name: {"expected": EXPECTED[kind][name]} if name in EXPECTED[kind] else {}
    return [
        # the title animates and blinks, and the game loses the first A: success only when the main menu shows (twice)
        dict(name="title", action="press", ref="title", box=list(TITLE_BOX), tol=o.title_tol, key="A", max_presses=o.title_tries,
             target_ref="main-playcareer", target_box=row, target_tol=pt, repress_any=True,
             gap=o.title_gap, settle=6, timeout=o.start_timeout, min_game_s=o.title_delay),
        dict(name="main-steer", action="press_until", ref="main-playcareer", target_ref="main-freeplay", box=row,
             key="RIGHT", max_presses=6, expected=3),
        dict(name="main-enter", action="press", ref="main-freeplay", target_ref="quickrace", box=row),
        dict(name="quickrace-enter", action="press", ref="quickrace", box=row, target_ref="maker-first", target_box=nb,
             scene="115_C_BUY_MFRSELECT"),
        dict(name="maker-steer", action="press_until", ref="maker-first", target_ref="maker-" + mk, box=nb, key="RIGHT",
             max_presses=30, **ex("maker", mk)),
        dict(name="maker-pick", action="press", ref="maker-" + mk, box=nb, target_ref="car-first-" + mk, scene="108_C_BUY_CARSELECT"),
        dict(name="car-steer", action="press_until", ref="car-first-" + mk, target_ref="car-" + car, box=nb, key="RIGHT",
             max_presses=8, **ex("car", car)),
        # A shows the car's beauty view (panel hidden), the next A opens Assists & Difficulty (blurred, changing background: no
        # reference), the next one the environment select: A every --car-gap s until env-first shows (an extra A is harmless)
        dict(name="car-pick", action="press", ref="car-" + car, target_ref="env-first", box=nb, key="A", max_presses=6,
             guard="disc2", gap=o.car_gap, repress_any=True, scene="122_F_TRK_LOCSELECT"),
        dict(name="env-steer", action="press_until", ref="env-first", target_ref="env-" + env, box=nb, key="RIGHT",
             max_presses=40, **ex("env", env)),
        dict(name="env-pick", action="press", ref="env-" + env, box=nb, target_ref="track-" + trk,
             optional=["target_ref"], fallback_wait=6, scene="123_F_TRK_TRACKSELECT"),
        dict(name="go-race", action="press", ref="track-" + trk, box=nb, target_ref="prerace", optional=["ref", "target_ref"],
             timeout=o.load_timeout, repress_any=True, scene="17_DYNAMIC_LOADING_FREEPLAY"),
        dict(name="load", action="wait", ref="prerace", box=nb, optional=["ref"], fallback_wait=70, timeout=o.load_timeout,
             scene="4_C_INI_PRERACE", after=3),
        dict(name="final", action="press", key="A", count=2, count_gap=1.5),
    ]


def norm_steps(raw, o):
    """Validate a raw step list (built-in or from --route-file) and fill the defaults; ValueError on a bad table."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("a route is a non-empty JSON list of steps")
    subs = {"{maker}": o.maker, "{car}": o.car_name, "{env}": o.env_name, "{track}": o.track}
    out, names = [], set()
    for i, r in enumerate(raw, 1):
        if not isinstance(r, dict):
            raise ValueError("step %d: not an object" % i)
        if set(r) - set(STEP_KEYS):
            raise ValueError("step %d: unknown keys %s (known: %s)" % (i, sorted(set(r) - set(STEP_KEYS)), ", ".join(STEP_KEYS)))
        for k, v in r.items():
            for a, b in subs.items():
                v = v.replace(a, b) if isinstance(v, str) else v
            r[k] = v
        name, act = r.get("name"), r.get("action")
        if not isinstance(name, str) or not NAME_RE.fullmatch(name) or ".." in name or name in names:
            raise ValueError("step %d: name must be unique and match [A-Za-z0-9._-]+ (got %r)" % (i, name))
        names.add(name)
        if act not in ("press", "press_until", "wait"):
            raise ValueError("step %s: action must be press, press_until or wait" % name)
        try:
            box = _box(",".join(str(v) for v in r["box"])) if "box" in r else tuple(o.pic_box)
            tbox = _box(",".join(str(v) for v in r["target_box"])) if "target_box" in r else box
            st = dict(name=name, action=act, ref=r.get("ref"), target_ref=r.get("target_ref"), box=box, target_box=tbox,
                      tol=float(r.get("tol", o.pic_tol)), target_tol=float(r.get("target_tol", r.get("tol", o.pic_tol))),
                      repress_any=bool(r.get("repress_any", False)), expected=r.get("expected"), key=r.get("key", "A"), timeout=float(r.get("timeout", o.step_timeout)),
                      gap=float(r.get("gap", 8)), settle=float(r.get("settle", o.settle_menu)),
                      fallback_wait=float(r.get("fallback_wait", 0)), min_game_s=float(r.get("min_game_s", 0)),
                      count=int(r.get("count", 1)), count_gap=float(r.get("count_gap", 1.5)),
                      max_presses=int(r.get("max_presses", 3)), optional=list(r.get("optional", [])), guard=r.get("guard"),
                      scene=r.get("scene"), after=float(r.get("after", 0)),
                      given=frozenset(r) if o.route_file else frozenset())  # built-in values are only defaults
        except (argparse.ArgumentTypeError, ValueError, TypeError, KeyError) as e:
            raise ValueError("step %s: bad value (%s)" % (name, e))
        for k in ("ref", "target_ref"):
            if st[k] is not None and (not isinstance(st[k], str) or not NAME_RE.fullmatch(st[k]) or ".." in st[k]):
                raise ValueError("step %s: bad %s %r" % (name, k, st[k]))
        if not isinstance(st["key"], str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", st["key"]):
            raise ValueError("step %s: bad key %r" % (name, st["key"]))
        if not set(st["optional"]) <= {"ref", "target_ref"} or st["guard"] not in (None, "disc2"):
            raise ValueError("step %s: optional is a list of ref/target_ref, guard is disc2" % name)
        if st["expected"] is not None and (type(st["expected"]) is not int or st["expected"] < 1 or act != "press_until"):
            raise ValueError("step %s: expected is a positive integer, for press_until steps only" % name)
        if st["max_presses"] < 1 or st["count"] < 1 or st["tol"] < 0:
            raise ValueError("step %s: max_presses and count must be >= 1" % name)
        if act == "press_until" and (not st["target_ref"] or "max_presses" not in r):
            raise ValueError("step %s: press_until needs target_ref and max_presses" % name)
        if act == "press" and bool(st["ref"]) != bool(st["target_ref"]):
            raise ValueError("step %s: a press step needs ref AND target_ref (success = the next screen shows), or neither "
                             "(blind press)" % name)
        if st["scene"] is not None and (not isinstance(st["scene"], str) or not re.fullmatch(r"\w+", st["scene"]) or act == "press_until"):
            raise ValueError("step %s: scene is a UI scene name, for press and wait steps only" % name)
        if st["repress_any"] and act != "press":
            raise ValueError("step %s: repress_any is for press steps only" % name)
        if act == "wait" and not st["ref"]:
            raise ValueError("step %s: wait needs ref" % name)
        out.append(st)
    return out


def ref_path(o, name):
    return os.path.join(o.ref_dir, name + ".bmp")


def load_refs(o):
    """Read every reference of the step table and the deadend-*.bmp files into o.refs / o.deadends;
    returns [(file, why)] of the REQUIRED ones that are missing or unreadable."""
    need, o.refs, o.deadends, miss = {}, {}, [], []
    for st in o.steps:
        for k in ("ref", "target_ref"):
            if st[k]:
                need[st[k]] = need.get(st[k], False) or k not in st["optional"]
    for name, req in need.items():
        try:
            o.refs[name] = read_bmp(ref_path(o, name))
        except (OSError, ValueError, struct.error) as e:
            o.refs[name] = None
            if req:
                miss.append((name + ".bmp", str(e)))
    for p in sorted(glob.glob(os.path.join(o.ref_dir, "deadend-*.bmp"))):
        try:
            o.deadends.append((os.path.basename(p), read_bmp(p)))
        except (OSError, ValueError, struct.error) as e:
            miss.append((os.path.basename(p), str(e)))
    return miss


def dry_screens(o):
    load_refs(o)
    print("# route screens: %d steps, ref dir %s (times scale with --gap-scale %g)" % (len(o.steps), o.ref_dir, o.gap_scale))
    for i, st in enumerate(o.steps, 1):
        def r(k):
            n = st[k]
            return "-" if not n else "%s[%s]" % (n, "ok" if o.refs.get(n) else "optional, missing" if k in st["optional"] else "MISSING")
        print("%2d %-16s %-11s key=%s%s ref=%s target=%s box=%s tol=%g max=%d settle=%g gap=%g timeout=%g%s" % (
            i, st["name"], st["action"], st["key"], "x%d" % st["count"] if st["count"] > 1 else "", r("ref"), r("target_ref"),
            ",".join("%g" % v for v in st["box"]) + (" tbox=" + ",".join("%g" % v for v in st["target_box"]) if st["target_box"] != st["box"] else ""), st["tol"], st["max_presses"], st["settle"], st["gap"], st["timeout"],
            " guard=disc2" if st["guard"] else ""))
    print("# dead ends: %s" % (", ".join(n for n, _ in o.deadends) or "none (deadend-*.bmp in the ref dir would abort at once)"))
    return 0


def check_refs(o):
    miss = load_refs(o)
    for name, ok in sorted(o.refs.items()):
        print("%-8s %s.bmp" % ("ok" if ok else "optional missing" if not any(m[0] == name + ".bmp" for m in miss) else "MISSING", name))
    for n, _ in o.deadends:
        print("%-8s %s (dead end)" % ("ok", n))
    for n, why in miss:
        print("MISSING  %s: %s" % (n, why), file=sys.stderr)
    return 2 if miss else 0


class Ctl:
    def __init__(s, o, epoch):
        s.o, s.epoch, s.wall0 = o, epoch, time.time()
        s.inp = os.path.join(o.run_dir, "input.txt")
        s.tail = Tail(os.path.join(o.run_dir, "game.log"),
                      o.from_start or (o.route in ("freeplay", "screens") and not o.no_from_start))
        s.uitail, s.ui = Tail(os.path.join(o.run_dir, "game.log"), True), []  # scene names in log order (own tail: the main one is read after the route)
        s.race_start = s.race_start_ts = None
        s.marks = 0
        s.lap = s.laps = s.pos = s.cars = None
        s.speed = s.stuck = 0.0
        s.view = VIEWS.index("bumper" if o.camera_now == "auto" else o.camera_now)  # assumed view, used without `cam`
        s.sw, s.cam = None, None  # closed-loop switch in progress (see new_sw), last `cam` seen
        s.windows, s.cur, s.pending, s.plan = [], None, None, o.plan[:]
        s.busy = 0.0  # game s until which our own presses occupy the input
        s.last_ts = s.last_t = None
        s.last_ap_wall, s.last_grow = None, s.wall0
        s.status, s.reason, s.done = "running", "", None
        s.cum = o.dist_mode == "cumulative"  # auto: switches on at the first dist > 1.0
        s.shots, s.shot_last, s.shot_noted = [], {}, set()
        s.deadline, s.retried = None, o.route == "none"

    def now(s):
        return time.time() - s.epoch

    # ---- input ----
    def append(s, steps, note):
        append_input(s.inp, "# fm4-run-control: %s\n%s" % (note, fmt_input(steps)))
        s.busy = max(s.busy, max(t for t, *_ in steps))

    def quit_sequence(s):
        b = s.now() + 2
        steps = [(b, PRESS, "START", "")] + [(b + 3 + 1.5 * i, PRESS, "DOWN", "") for i in range(6)]
        steps += [(b + 14, PRESS, "A", ""), (b + 17, PRESS, "A", "")]
        s.append(steps, "quit race")
        say("[ctl] quit sequence appended (START at game %.1f s)" % b)

    def start_route(s):
        o = s.o
        if o.route == "none":
            s.deadline = s.now() + o.start_timeout
            return
        if o.route == "screens":
            if not s.run_screens():
                return
            s.deadline = s.route_end + o.start_timeout
            s.last_grow = time.time()  # the log was not read while the route ran
            return say("[ctl] route screens done: last press at game %.1f s" % s.route_end)
        phases, start = route_steps(o, s.now())
        n, first = len(phases), None
        for i, (rel, chk) in enumerate(phases):
            steps = place(rel, start, o.gap_scale)
            s.append(steps, "route %s phase %d/%d start=%.1f" % (o.route, i + 1, n, start))
            first = first if first is not None else steps[0][0]
            say("[ctl] route %s phase %d/%d appended: %d presses, game %.1f..%.1f s"
                % (o.route, i + 1, n, len(steps), steps[0][0], steps[-1][0]))
            if chk is None:
                break
            kind, off = chk
            due = start + o.gap_scale * off
            say("[ctl] waiting for the %s check at game %.1f s" % (kind, due))
            while s.now() < due:
                time.sleep(0.2)
            if not s.verify(kind):
                return
            start = s.now() + o.lead
        s.route_end = steps[-1][0]
        s.deadline = s.route_end + o.start_timeout
        s.last_grow = time.time()  # the log was not read while the checks ran
        say("[ctl] route %s appended: game %.1f..%.1f s" % (o.route, first, s.route_end))

    def check_ok(s, kind, img):
        """'' when the screen passes the check, else the reason."""
        o, info = s.o, []
        if kind == "car" and not o.allow_disc2_car:
            f = ribbon_fraction(img, o.ribbon_box)
            info.append("ribbon %.1f%%" % (100 * f))
            if f >= o.ribbon_min:
                return "Disc 2 ribbon present (%.1f%% red in the ribbon box, limit %.1f%%)" % (100 * f, 100 * o.ribbon_min)
        ref = o.env_ref if kind == "env" else o.car_ref
        if ref:
            d = region_diff(crop(img, o.check_box), crop(ref, o.check_box))
            info.append("name diff %.1f" % d)
            if d > o.check_tol:
                return "picture box differs (diff %.1f > %.1f)" % (d, o.check_tol)
        say("[ctl] %s check passed (%s)" % (kind, ", ".join(info) or "no criteria"))
        return ""

    def verify(s, kind):
        """Screenshot every --verify-every s until the check passes; on --verify-timeout abort with exit 4."""
        o = s.o
        dst = os.path.join(os.path.abspath(o.run_dir), "shots", "verify-%s-actual.bmp" % kind)
        end, why = time.time() + o.verify_timeout, "no screenshot"
        while True:
            img = capture(o.run_dir, dst)
            why = s.check_ok(kind, img) if img else "no screenshot written by the game"
            if img and not why:
                return True
            say("[ctl] %s check: %s" % (kind, why))
            if time.time() + o.verify_every > end:
                s.abort(4, "%s check failed: %s" % (kind, why))
                return False
            time.sleep(o.verify_every)

    # ---- screens route: closed loop, see the module doc ----
    def scenes(s):
        """All UI scene names logged so far, in order (empty if the build has no UI screen hook)."""
        s.ui += [m.group(1) for m in map(UI.search, s.uitail.poll()) if m]
        return s.ui

    def scene_after(s, mark, name):
        """The scene `name` was logged after the first `mark` scenes."""
        return name in s.scenes()[mark:]

    def sc(s, x):
        return x * s.o.gap_scale

    def nap(s, x):
        time.sleep(s.sc(x))

    def run_screens(s):
        s.route_end = s.now()
        try:
            for i, st in enumerate(s.o.steps, 1):
                s.best, s.np, s.tseen = {}, 0, False
                say("[ctl] screens step %d/%d: %s (%s)" % (i, len(s.o.steps), st["name"], st["action"]))
                getattr(s, "st_" + st["action"])(s.hooked(st))
        except RouteFail as e:
            s.abort(4, str(e))
            return False
        return True

    def hooked(s, st):
        """The step with the timing of a game that logs UI screens (unchanged without such lines); see TIMING."""
        o = s.o
        if not s.scenes():
            return st
        vars(o).update(o.hook)
        new = {"settle": o.settle_menu, "lost_after": 3.0}  # lost_after: steering, see st_press_until
        if st["action"] == "press" and "gap" not in st["given"]:  # quick_gap: the press logged no new scene, see st_press
            new["quick_gap"] = 2.0 if st["scene"] else o.title_gap if st["name"] == "title" else 3.0
        if st["min_game_s"]:
            new["min_game_s"] = o.title_delay
        return dict(st, **{k: v for k, v in new.items() if k not in st["given"]})

    def hit(s, st, note=""):
        """Press st[key] (count times) PRESS_LEAD s from now, after our own earlier presses."""
        start = max(s.now(), s.busy) + min(s.o.lead, PRESS_LEAD)
        s.append([(start + st["count_gap"] * i, PRESS, st["key"], "") for i in range(st["count"])],
                 "screens %s %s" % (st["name"], note))
        s.route_end = s.busy
        s.np += st["count"]
        s.tr(st, "press %s x%d %s" % (st["key"], st["count"], note))
        say("[ctl] step %s: press %s%s %s" % (st["name"], st["key"], " x%d" % st["count"] if st["count"] > 1 else "", note))

    def tr(s, st, msg):
        """One line of <run-dir>/route-trace.log (never fatal)."""
        try:
            with open(os.path.join(s.o.run_dir, "route-trace.log"), "a") as f:
                f.write("%9.1f %-16s press#%-3d %s\n" % (s.now(), st["name"], s.np, msg))
        except OSError:
            pass

    def look(s, st):
        """One screenshot (None if the game did not write it); aborts the step on a known dead-end screen."""
        o = s.o
        img = capture(o.run_dir, os.path.join(os.path.abspath(o.run_dir), "shots", "verify-%s-actual.bmp" % st["name"]))
        for name, ref in o.deadends if img else ():
            d = region_diff(crop(img, DEAD_BOX), crop(ref, DEAD_BOX))
            if d <= o.deadend_tol:
                raise RouteFail("step %s: dead end screen shown (matches %s, diff %.1f)" % (st["name"], name, d))
        dd = lambda k, b: "%.1f" % region_diff(crop(img, st[b]), crop(o.refs[st[k]], st[b])) if img and o.refs.get(st[k]) else "-"
        s.tr(st, "capture target=%s diff %s  start-ref=%s diff %s" % (st["target_ref"], dd("target_ref", "target_box"), st["ref"], dd("ref", "box"))
             if img else "capture: no screenshot")
        return img

    def near(s, st, img, ref, box, tol=None):
        d = region_diff(crop(img, box), crop(s.o.refs[ref], box))
        s.best[ref] = min(s.best.get(ref, 255.0), d)
        return d <= (st["tol"] if tol is None else tol)

    def fail(s, st, msg, ref=None):
        raise RouteFail("step %s: %s%s" % (st["name"], msg, " (best diff %.1f)" % s.best[ref] if ref in s.best else ""))

    def absent(s, st):
        return [k for k in st["optional"] if st[k] and s.o.refs.get(st[k]) is None]

    def wait_for(s, st, ref, box, timeout):
        end = time.time() + s.sc(timeout)
        while True:
            img = s.look(st)
            if img is not None and s.near(st, img, ref, box):
                return img
            if time.time() > end:
                s.fail(st, "%s not seen within %g s%s" % (ref, timeout, "" if img is not None else " (no screenshot)"), ref)
            s.nap(s.o.verify_every)

    def stable(s, st, box):
        """Wait for two consecutive screenshots that agree inside box (no fade or transition running)."""
        end, prev = time.time() + s.sc(st["timeout"]), None
        while True:
            img = s.look(st)
            if img is not None:
                cur = crop(img, box)
                if prev is not None and region_diff(cur, prev) <= st["tol"]:
                    return img
                prev = cur
            if time.time() > end:
                s.fail(st, "the screen never settled within %g s" % st["timeout"])
            s.nap(s.o.verify_every)

    def guard(s, st, img):
        if st["guard"] == "disc2" and not s.o.allow_disc2_car and img is not None:
            f = ribbon_fraction(img, s.o.ribbon_box)
            if f >= s.o.ribbon_min:
                raise RouteFail("step %s: Disc 2 ribbon present (%.1f%% red in the ribbon box, limit %.1f%%)"
                                % (st["name"], 100 * f, 100 * s.o.ribbon_min))

    def near_t(s, st, img):
        """img matches target_ref (target_box, target_tol)."""
        return s.near(st, img, st["target_ref"], st["target_box"], st["target_tol"])

    def settle_target(s, st, img):
        """'no': img does not show the target.  Otherwise the target was seen (s.tseen): 'yes' once two consecutive screenshots
        show it, 'unconf' when --confirm-tries screenshots (--verify-every apart) did not give two in a row.  The caller
        presses nothing on 'unconf'."""
        if not s.near_t(st, img):
            return "no"
        s.tseen, streak = True, 1
        for _ in range(s.o.confirm_tries):
            s.nap(s.o.verify_every)
            img = s.look(st)
            streak = streak + 1 if img is not None and s.near_t(st, img) else 0
            if streak >= 2:
                return "yes"
        return "unconf"

    def st_wait(s, st):
        if st["scene"] and s.scenes():  # hook present: wait for the scene instead of a blind sleep
            end = time.time() + s.sc(st["timeout"])
            while not s.scene_after(0, st["scene"]):
                if time.time() > end:
                    s.fail(st, "scene %s not logged within %g s" % (st["scene"], st["timeout"]))
                s.look(st)  # keeps the dead-end check running
                s.nap(s.o.verify_every)
            s.tr(st, "scene %s logged" % st["scene"])
            return s.nap(st["after"])
        if s.absent(st):
            s.nap(st["fallback_wait"])
            return s.look(st)  # blind wait: at least never leave a dead-end screen unseen
        s.wait_for(st, st["ref"], st["box"], st["timeout"])

    def st_press(s, st):
        """Press once ref is shown, repeat (after gap s; only while ref is still shown, or at any screen with repress_any)
        until target_ref is shown in two consecutive screenshots.  A missing optional ref, or no ref at all: one blind press,
        then sleep fallback_wait."""
        ref, tgt, miss = st["ref"], st["target_ref"], s.absent(st)
        while s.now() < st["min_game_s"]:
            time.sleep(0.2)
            st = s.hooked(st)  # the first UI screen line may arrive during this wait
        img = s.wait_for(st, ref, st["box"], st["timeout"]) if ref and "ref" not in miss else None
        if not ref or "ref" in miss or "target_ref" in miss:  # nothing to check against: press, wait, trust
            img = img if img is not None else s.look(st)  # a blind press still checks for a dead end first
            s.guard(st, img)
            s.hit(st)
            return s.nap(st["fallback_wait"])
        before = len(s.scenes())
        arrived = lambda: st["scene"] and s.scene_after(before, st["scene"])  # logged since the first press of this step
        for n in range(1, st["max_presses"] + 1):
            if img is not None and (n == 1 or s.near(st, img, ref, st["box"])):
                s.guard(st, img)  # only on the screen the step started from, not on the screens that follow
            if arrived():  # never press once the target scene was logged
                return s.tr(st, "scene %s logged" % st["scene"])
            t0, mark = time.time(), len(s.scenes())
            s.hit(st, "(%d/%d)" % (n, st["max_presses"]))
            s.nap(st["settle"])
            end = t0 + s.sc(st["timeout"])
            while True:
                img = s.look(st)
                if arrived():
                    return s.tr(st, "scene %s logged" % st["scene"])
                if img is not None:
                    hit = {"yes": True, "unconf": None}.get(s.settle_target(st, img), False)
                    if hit:
                        return
                    # UI hook and no new scene at all since the press: it was dropped, do not wait out the whole gap
                    quiet = mark and len(s.scenes()) == mark
                    gap = st.get("quick_gap", st["gap"]) if quiet else st["gap"]
                    if (hit is False and n < st["max_presses"] and time.time() >= t0 + s.sc(gap)
                            and (st["repress_any"] or s.near(st, img, ref, st["box"]))):
                        break  # the target is not shown a gap after the press: it was lost (the last press waits out `timeout`)
                if time.time() > end:
                    s.fail(st, "%s not reached within %g s of the last press (%d presses)%s" % (
                        tgt, st["timeout"], n, "" if img is not None else ", no screenshot"), tgt)
                s.nap(s.o.verify_every)

    def wait_any(s, st, ref_ok):
        """Wait until the start screen (ref) OR the target is shown: a game that remembers the last selection may start on the target."""
        end = time.time() + s.sc(st["timeout"])
        while True:
            img = s.look(st)
            if img is not None and ((ref_ok and s.near(st, img, st["ref"], st["box"])) or s.near_t(st, img)):
                return img
            if time.time() > end:
                s.fail(st, "%s not seen within %g s%s" % (st["ref"], st["timeout"], "" if img is not None else " (no screenshot)"), st["ref"])
            s.nap(s.o.verify_every)

    def st_press_until(s, st):
        """Steer: press key until target_ref is shown in two consecutive screenshots.
        - nothing is pressed while the target is shown (also at the start) or was shown once and is not yet confirmed
          (--confirm-tries screenshots);
        - after a press the screen must change AND agree with the next screenshot (a blink is not a new screen); if it did
          not change (lag or a lost press) wait one more --verify-every, then press again (that press is assumed lost and
          not counted against `expected`);
        - the target was seen and the screen now rests on something else: overshoot (a late queued press), the opposite key
          is pressed once per overshot step (at most 3 corrections in all), then the loop looks again;
        - at most max_presses presses, and at most expected + 2 effective ones."""
        o, tgt, box, tbox = s.o, st["target_ref"], st["box"], st["target_box"]
        mx, ex, opp = st["max_presses"], st["expected"], OPPOSITE.get(st["key"])
        ref_ok = bool(st["ref"]) and "ref" not in s.absent(st)
        start = s.wait_any(st, ref_ok) if ref_ok else s.stable(st, tbox)
        if ref_ok and s.near(st, start, st["ref"], box):
            s.guard(st, start)
        n = eff = corr = 0  # presses issued, presses assumed effective, corrections issued
        pend = prev = seen_n = None
        lagged, sent = False, 0.0
        if "lost_after" in st and ex and ex > 1 and ref_ok and s.near(st, start, st["ref"], box):
            # hook mode with the cursor on the first entry: send the expected presses at once, wait for a steady screen,
            # then the loop below verifies and adds single presses for any that were dropped (eff stays 0 for those)
            s.hit(dict(st, count=ex, count_gap=BURST_GAP), "(burst)")
            s.nap(BURST_GAP * (ex - 1) + st["settle"])
            s.stable(st, tbox)
            n = ex
        end = time.time() + s.sc(st["timeout"] + (mx + 3) * (2 * st["settle"] + (2 + o.confirm_tries) * o.verify_every))
        while True:
            if time.time() > end:
                s.fail(st, "%s not reached within the time limit (%d presses)" % (tgt, n), tgt)
            img = s.look(st)
            if img is None:
                s.nap(o.verify_every)
                continue
            cur = (crop(img, box), crop(img, tbox))
            same = lambda p: p is not None and all(region_diff(a, b) <= st["tol"] for a, b in zip(cur, p))
            steady, prev = same(prev), cur
            c = s.settle_target(st, img)
            if c == "yes":
                return
            if s.tseen and seen_n is None:
                seen_n = n
            if c == "unconf":
                continue  # shown but not (yet) confirmed: look again, press nothing
            if s.tseen:  # the target was on screen and the screen now shows something else
                if not steady:
                    s.nap(o.verify_every)
                    continue
                if opp is None or corr >= 3:
                    s.fail(st, "overshot %s (%d corrections used)" % (tgt, corr), tgt)
                k = min(max(1, n - seen_n), 3 - corr)
                s.hit(dict(st, key=opp, count=k), "(correction %d/3: overshoot of %d)" % (corr + k, k))
                corr, seen_n, s.tseen, pend, lagged, sent = corr + k, None, False, cur, False, time.time()
                s.nap(st["settle"])
                continue
            if n >= mx or (ex is not None and eff >= ex + 2):
                s.fail(st, "%s not reached after %d presses%s" % (tgt, n, " (expected %d)" % ex if ex is not None else ""), tgt)
            same_pend = same(pend)
            if pend is not None and not same_pend and not steady:
                s.nap(o.verify_every)  # the screen moved but is not at rest yet (or this frame is a blink): look again
                continue
            if pend is not None and same_pend and (not lagged or time.time() < sent + s.sc(st.get("lost_after", 0))):
                lagged = True  # nothing moved yet: the game may only be slow
                s.nap(o.verify_every)
                continue
            if pend is not None and same_pend:
                eff -= 1  # still unchanged after the extra wait: the last press is assumed lost
            if ref_ok and s.near(st, img, st["ref"], box):
                s.guard(st, img)
            n, eff, pend, lagged = n + 1, eff + 1, cur, False
            s.hit(st, "(%d/%d)" % (n, mx))
            sent = time.time()
            s.nap(st["settle"])

    # ---- windows ----
    def start_race(s, ev, why):
        s.race_start, s.race_start_ts = ev["t"], ev["ts"]
        say("[ctl] race start (%s) at %s" % (why, ev["ts"]))
        if not s.plan:  # shortcut: the implicit first window exists only for an empty plan
            s.pending = (ev["t"] + s.o.settle, VIEWS[s.view])
        s.flush()

    def close_window(s, ts, t):
        if s.cur:
            s.cur.update(end_utc=ts, end_game_s=round(t - s.epoch, 3))
            say("[ctl] window closed: %s (%d samples)" % (s.cur["label"], s.cur["samples"]))
            s.cur = None
            s.flush()

    def open_window(s, ev, view):
        base = "%s-lap%d" % (view, ev["lap"])
        n = sum(1 for w in s.windows if w["label"] == base or w["label"].startswith(base + "-"))
        s.cur = {"label": base if not n else "%s-%d" % (base, n + 1), "view": view, "start_utc": ev["ts"],
                 "end_utc": None, "start_game_s": round(ev["t"] - s.epoch, 3), "end_game_s": None,
                 "lap_start": ev["lap"], "lap_end": ev["lap"], "samples": 0,
                 "mean_speed_kmh": None, "min_speed_kmh": None, "cam_seen": ev["cam"], "mean_ahead_s": None,
                 "traffic_ahead_share": None, "mean_gap_s": None, "_sum": 0.0, "_ahead": [], "_gap": []}
        s.windows.append(s.cur)
        s.pending = s.sw = None
        say("[ctl] window opened: %s at %s" % (s.cur["label"], ev["ts"]))
        s.flush()

    def sample(s, ev):
        cam = ev["cam"]
        if cam is not None:
            if s.pending and not s.sw:  # the implicit first window of a log with `cam`: any race view will do
                s.sw, s.pending = s.new_sw(None), None
            if s.sw:
                s.cam_step(ev)
                if s.done is not None:
                    return
        elif s.pending and ev["t"] >= s.pending[0]:
            s.open_window(ev, s.pending[1])
        w = s.cur
        if w and cam is not None and w["cam_seen"] is not None and cam != w["cam_seen"]:
            return s.close_window(ev["ts"], ev["t"])  # the view changed: this sample is not part of the window
        if w:
            for key, v in (("_ahead", ev["ahead"]), ("_gap", ev["gap"])):
                if v is not None:
                    w[key].append(v)
            a = w["_ahead"]  # -1.0 = none / unknown: counts as no traffic, not in the means
            ap_, g = [x for x in a if x >= 0], [x for x in w["_gap"] if x >= 0]
            w["mean_ahead_s"] = round(sum(ap_) / len(ap_), 3) if ap_ else None
            w["traffic_ahead_share"] = round(sum(1 for x in ap_ if x <= 2.0) / len(a), 3) if a else None
            w["mean_gap_s"] = round(sum(g) / len(g), 3) if g else None
            w["samples"] += 1
            w["_sum"] += ev["speed"]
            w["lap_end"] = ev["lap"]
            w["min_speed_kmh"] = ev["speed"] if w["min_speed_kmh"] is None else min(w["min_speed_kmh"], ev["speed"])
            w["mean_speed_kmh"] = round(w["_sum"] / w["samples"], 2)

    def flush(s):
        o = s.o
        pub = [{k: v for k, v in w.items() if k[0] != "_"} for w in s.windows]
        write_atomic(os.path.join(o.run_dir, "windows.json"), json.dumps(
            {"run_dir": o.run_dir, "log": "game.log", "race_start_utc": s.race_start_ts,
             "status": s.status, "reason": s.reason, "windows": pub, "shots": s.shots}, indent=1) + "\n")
        write_atomic(os.path.join(o.run_dir, "windows.txt"), "".join(
            "%s|%s|%s\n" % (w["label"], w["start_utc"][:19], w["end_utc"][:19]) for w in pub if w["end_utc"]))

    # ---- track and screenshots ----
    def track(s, ev, lap_idx, frac):
        rec = {"utc": ev["ts"], "game_s": round(ev["t"] - s.epoch, 3), "lap": ev["lap"], "laps": ev["laps"],
               "pos": ev["pos"], "count": ev["cars"], "speed": ev["speed"], "lap_time_s": ev["laptime"],
               "stuck": ev["stuck"], "dist": ev["dist"], "lap_idx": lap_idx, "frac": frac,
               "gap": ev["gap"], "ahead": ev["ahead"], "cam": ev["cam"]}
        with open(os.path.join(s.o.run_dir, "autopilot_track.jsonl"), "a") as f:
            f.write(json.dumps(rec) + "\n")

    def maybe_shot(s, ev, lap, frac):
        """One screenshot request when the lap fraction passes a multiple of --shot-every-pct (see scripted_input.cpp:
        the game polls <script>.shot every 100 ms, reads its first line, deletes it, writes the BMP)."""
        P = s.o.shot_every_pct
        k = int(frac * 100 / P + 1e-6)
        if k <= s.shot_last.get(lap, -1):
            return
        req = s.inp + ".shot"
        if os.path.exists(req):  # previous request not taken yet: never overwrite it, retry on the next sample
            if (lap, k) not in s.shot_noted:
                s.shot_noted.add((lap, k))
                say("[ctl] shot lap %d %d%% delayed: previous request still pending" % (lap, k * P))
            return
        rel = "shots/L%d_d%03d.bmp" % (lap, k * P)
        dst = os.path.join(os.path.abspath(s.o.run_dir), rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)  # the game does not create directories
        write_atomic(req, dst + "\n")
        s.shot_last[lap] = k
        s.shots.append({"utc": ev["ts"], "lap": lap, "pct": k * P, "file": rel, "dist": ev["dist"]})
        say("[ctl] shot requested: %s" % rel)
        s.flush()

    # ---- camera ----
    def new_sw(s, view):
        """Closed-loop switch to plan view `view` (None: no press, wait for any race view); see cam_step."""
        return {"view": view, "retries": 0, "next": None, "reached": None}

    def cam_step(s, ev):
        """One state line of a closed-loop switch: open the window, press BACK, retry or abort."""
        sw, cam = s.sw, ev["cam"]
        view = sw["view"]
        if (cam == VIEW_CAM[view]) if view else cam in CAMS:
            sw["reached"] = sw["reached"] if sw["reached"] is not None else ev["t"]
            if ev["t"] - sw["reached"] >= s.o.settle:
                s.open_window(ev, view or VIEWS[CAMS.index(cam)])
            return
        sw["reached"] = None
        if cam not in CAMS or (sw["next"] is not None and ev["t"] < sw["next"]):
            return  # countdown / replay camera: nothing to press yet; or the last presses are still on their way
        if sw["next"] is not None:  # the camera is still wrong a full wait after the last press
            if sw["retries"] >= MAX_RETRIES:
                return s.abort(3, "camera did not reach %s" % view)
            sw["retries"] += 1
        n, now = (VIEWS.index(view) - CAMS.index(cam)) % 5, s.now()
        start = max(now, s.busy) + 1.5
        s.append([(start + 1.5 * i, PRESS, "BACK", "") for i in range(n)], "camera %s -> %s" % (cam, VIEW_CAM[view]))
        sw["next"] = ev["t"] + start - now + 1.5 * (n - 1) + RETRY_WAIT
        say("[ctl] camera %s -> %s (%d BACK presses%s)" % (cam, VIEW_CAM[view], n, ", retry %d" % sw["retries"] if sw["retries"] else ""))

    def fire_camera(s, view, ev):
        now, tgt = s.now(), VIEWS.index(view)
        n = (tgt - s.view) % 5
        s.close_window(ev["ts"], ev["t"])
        if ev["cam"] is not None:  # closed loop: presses come from the current V, see cam_step
            s.sw, s.pending = s.new_sw(view), None
            return say("[ctl] camera -> %s (closed loop, cam now %s)" % (view, ev["cam"]))
        delay = 0.0
        if n:
            start = max(now, s.busy) + 1.5
            s.append([(start + 1.5 * i, PRESS, "BACK", "") for i in range(n)], "camera %s -> %s" % (VIEWS[s.view], view))
            delay = start - now + 1.5 * (n - 1)
        say("[ctl] camera %s -> %s (%d BACK presses)" % (VIEWS[s.view], view, n))
        s.view = tgt
        s.pending = (ev["t"] + delay + s.o.settle, view)

    # ---- events ----
    def on_line(s, ev):
        o, k = s.o, ev["kind"]
        s.last_ts, s.last_t = ev["ts"], ev["t"]
        if k == "mark":
            s.marks += 1
            if s.marks == 2 and not s.race_start:
                s.start_race(ev, "second race MSAA marker")
        elif k == "ap":
            if not s.race_start:
                s.start_race(ev, "first Autopilot line")
            s.last_ap_wall = time.time()
            s.cam = ev["cam"]
            s.lap, s.laps, s.pos, s.cars, s.speed, s.stuck = ev["lap"], ev["laps"], ev["pos"], ev["cars"], ev["speed"], ev["stuck"]
            if o.dist_mode == "auto" and ev["dist"] is not None and ev["dist"] > 1.0:
                s.cum = True
            kind, lap_idx, frac = lap_pos(ev, s.cum, o.ref_lap_seconds)
            s.track(ev, lap_idx, frac)
            if ev["stuck"] > o.stuck_limit:
                return s.abort(3, "stuck %.1f s at lap %d/%d pos %d/%d speed %.1f km/h"
                               % (ev["stuck"], ev["lap"], ev["laps"], ev["pos"], ev["cars"], ev["speed"]))
            for pl in s.plan[:]:  # shortcut: camera triggers are evaluated on Autopilot lines only (1 s resolution)
                kind, val, view = pl
                if (kind == "lap" and ev["lap"] >= val) or (kind == "t" and ev["t"] - s.race_start >= val):
                    s.plan.remove(pl)
                    s.fire_camera(view, ev)
            s.sample(ev)
            if o.shot_every_pct and kind == "ok":
                s.maybe_shot(ev, lap_idx, frac)
        elif k == "lost":
            return s.abort(3, "autopilot lost the player car")
        elif k == "stopped":  # printed when a stop of >= 10 s ENDS, so the car may already be moving again
            return s.abort(3, "autopilot stopped for %g s" % ev["secs"])
        elif k == "done" and o.stop_laps and ev["lap"] >= o.stop_laps:
            return s.finish("lap %d done" % ev["lap"], ev)
        if o.stop_seconds is not None and s.race_start and ev["t"] - s.race_start >= o.stop_seconds:
            s.finish("%g s after race start" % o.stop_seconds, ev)

    def finish(s, why, ev):
        s.close_window(ev["ts"], ev["t"])
        s.status, s.reason, s.done = "finished", why, 0
        say("[ctl] stop: %s (mode %s)" % (why, s.o.stop_mode))
        if s.o.stop_mode == "quit":
            s.quit_sequence()

    def abort(s, code, why):
        if s.last_ts:
            s.close_window(s.last_ts, s.last_t)
        s.status, s.reason, s.done = "aborted", why, code
        print("ABORT (exit %d): %s" % (code, why), file=sys.stderr, flush=True)
        if s.o.abort_mode == "quit":
            s.quit_sequence()

    def checks(s, wall):
        o = s.o
        if wall - s.wall0 > o.max_seconds:
            return s.abort(5, "timeout: --max-seconds %g exceeded" % o.max_seconds)
        if not s.race_start and s.now() > s.deadline:
            if not s.retried:
                s.retried = True
                b = s.now() + 2
                s.append([(b, PRESS, "A", ""), (b + 1.5, PRESS, "A", "")], "retry final A A")
                s.deadline = b + 1.5 + o.retry_wait
                return say("[ctl] race did not start in time: final A A repeated, waiting %g s more" % o.retry_wait)
            return s.abort(4, "menu route did not reach the race (no Autopilot line / race marker)")
        if wall - s.last_grow > o.log_silence_limit:
            return s.abort(3 if s.race_start else 4, "game.log not growing for %.0f s" % (wall - s.last_grow))
        if s.last_ap_wall and wall - s.last_ap_wall > o.silence_limit:
            return s.abort(3, "no Autopilot line for %.0f s" % (wall - s.last_ap_wall))

    def status_line(s):
        if s.race_start is None:
            return "t=wait game %.0f s, waiting for the race, windows 0" % s.now()
        return "t=+%.0fs lap %s/%s pos %s/%s speed %.0f km/h stuck %.1f s view %s windows %d" % (
            (s.last_t or s.race_start) - s.race_start, s.lap, s.laps, s.pos, s.cars, s.speed, s.stuck,
            s.cam or VIEWS[s.view], len(s.windows))

    def run(s):
        nxt = 0.0
        try:
            s.start_route()
            s.flush()
            while s.done is None:
                wall = time.time()
                lines = s.tail.poll()
                if lines:
                    s.last_grow = wall
                for ln in lines:
                    ev = parse_line(ln)
                    if ev:
                        s.on_line(ev)
                    if s.done is not None:
                        break
                if s.done is None:
                    s.checks(wall)
                if wall >= nxt and s.done is None:
                    say(s.status_line())
                    s.flush()
                    nxt = wall + s.o.status_every
                if s.done is None:
                    time.sleep(s.o.poll)
        except KeyboardInterrupt:
            s.abort(130, "interrupted")
        s.flush()
        say("[ctl] %s: %s" % (s.status, s.reason))
        return s.done


def _box(text):
    try:
        x0, y0, x1, y1 = (float(v) for v in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("want x0,y0,x1,y1 as four numbers")
    if not 0 <= x0 < x1 <= 1 or not 0 <= y0 < y1 <= 1:
        raise argparse.ArgumentTypeError("want 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1")
    return x0, y0, x1, y1


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a = ap.add_argument
    a("--run-dir")
    a("--start-epoch", type=float, help="unix seconds of game process start (default: <run-dir>/start_epoch.txt)")
    a("--route", choices=["none", "prerace", "trackselect", "freeplay", "screens"], default="none",
      help="screens = closed-loop menu route driven by reference screenshots (see the top of --help)")
    a("--maker-rights", type=int, default=11, help="RIGHT presses on manufacturer select (11 = Cadillac)")
    a("--car-rights", type=int, default=1)
    a("--env-rights", type=int, default=0, help="0 = Bernese Alps")
    a("--track-rights", type=int, default=0)
    a("--title-delay", type=float, help="the title ignores A before this game second")
    a("--title-presses", type=int, default=2, help="freeplay: A presses on the title screen, --title-gap apart. The game "
      "loses the FIRST press (observed 4 of 4 times), the second one opens the main menu; with 1 press the route "
      "is shifted by one screen. RISK: if the first press is NOT lost, a second press on the main menu enters Play Career")
    a("--title-gap", type=float, help="seconds between title presses (scaled by --gap-scale)")
    a("--title-retry", type=int, help=argparse.SUPPRESS)  # removed, accepted and ignored
    a("--title-retry-gap", type=float, help=argparse.SUPPRESS)
    a("--gap-scale", type=float, default=1.0)
    a("--lead", type=float, default=3.0, help="seconds between now and the first route press")
    a("--start-timeout", type=float, default=240)
    a("--retry-wait", type=float, default=60, help="extra wait after the repeated final A A")
    a("--camera-now", choices=VIEWS + ["auto"], default="bumper",
      help="assumed starting view for logs WITHOUT `cam` (auto = bumper); ignored when the log has `cam`")
    a("--camera-plan", default="", help="comma list of lapK:<view> or tS:<view>; views: " + ",".join(VIEWS) +
      ". Compared with the log's `cam`: chase = chase_near, chase2 = chase_far. BACK cycle: bumper, chase_near, "
      "chase_far, cockpit, hood. With `cam` in the log switches are closed-loop (retry after 4 s, exit 3 after 3 retries)")
    a("--settle", type=float, default=3)
    a("--stop-laps", type=int)
    a("--stop-seconds", type=float)
    a("--stop-mode", choices=["quit", "none", "exit-code"], default="quit")
    a("--abort-mode", choices=["quit", "none"], default="none")
    a("--stuck-limit", type=float, default=10)
    a("--silence-limit", type=float, default=30)
    a("--log-silence-limit", type=float, default=60)
    a("--max-seconds", type=float, default=3600)
    a("--status-every", type=float, default=10)
    a("--poll", type=float, default=0.5)
    a("--from-start", action="store_true", help="read the log from the beginning")
    a("--no-from-start", action="store_true", help=argparse.SUPPRESS)
    a("--dry-run", action="store_true", help="print the route input lines and exit")
    a("--shot-every-pct", type=int, default=0, help="request one screenshot each time the lap fraction passes a "
      "multiple of P percent (0 = off)")
    a("--dist-mode", choices=["cumulative", "auto", "lap"], default="cumulative",
      help="meaning of the state line `dist`: total laps (default), within-lap fraction, or auto-detect (> 1.0 seen)")
    a("--ref-lap-seconds", type=float, help="reference lap time: lets shots work from the lap time when dist is absent")
    a("--expect-env", metavar="NAME", help="freeplay: check the environment select screen against <ref-dir>/env-NAME.bmp "
      "before the environment-pick A")
    a("--expect-car", metavar="NAME", help="freeplay: check the car select screen against <ref-dir>/car-NAME.bmp "
      "before the car-pick A")
    a("--allow-disc2-car", action="store_true", help="freeplay: do not abort when the DISC 2 ribbon is on the car screen")
    a("--ref-dir", help="reference screenshots (default <run-dir>/refs)")
    a("--capture-ref", metavar="NAME", help="save one screenshot as <ref-dir>/NAME.bmp and exit (title, main-playcareer, "
      "maker-cadillac, car-cts, env-catalunya, track-gp, prerace, deadend-disc2 ...)")
    a("--pic-box", type=_box, default=(0.10, 0.08, 0.78, 0.80), help="screens route and freeplay checks: compared region "
      "x0,y0,x1,y1 as fractions, the big picture area of the maker/car/environment/track screens (default %(default)s)")
    a("--pic-tol", type=float, default=3.0, help="largest mean abs difference (0-255) that still matches inside --pic-box "
      "(also used for the main-menu tile-row steps and the main-playcareer target of the title)")
    a("--name-box", type=_box, help="freeplay checks only: override --pic-box")
    a("--ribbon-box", type=_box, default=(0.09, 0.24, 0.20, 0.42), help="DISC 2 ribbon region, fractions")
    a("--ribbon-min", type=float, default=0.05, help="red fraction of the ribbon box that counts as a ribbon")
    a("--verify-tol", type=float, help="freeplay checks only: override --pic-tol")
    a("--verify-timeout", type=float, default=90)
    a("--verify-every", type=float, help="seconds between screenshots while waiting for a screen")
    a("--route-file", metavar="PATH", help="JSON step table for the screens route (keys: see above); implies --route screens")
    a("--check-refs", action="store_true", help="screens route: list which reference files exist/are missing, exit 0/2")
    a("--maker", default="cadillac", help="screens: manufacturer, reference maker-NAME")
    a("--car", help="screens: car, reference car-NAME (default cts; --expect-car is the same)")
    a("--env", help="screens: environment, reference env-NAME (default catalunya; --expect-env is the same)")
    a("--track", default="gp", help="screens: track, reference track-NAME (if the file is missing the step just waits)")
    a("--title-tries", type=int, default=6, help="screens: A presses on the title screen, --title-gap s apart")
    a("--confirm-tries", type=int, help="screens: screenshots (--verify-every apart) spent confirming a first match "
      "of the target before it counts as unconfirmed; nothing is pressed meanwhile")
    a("--car-gap", type=float, default=8.0, help="screens: seconds between the A presses of the car pick (beauty view, assists, environment select)")
    a("--settle-menu", type=float, help="screens: seconds from a press to the next screenshot (menus lag)")
    a("--step-timeout", type=float, default=60, help="screens: seconds for any single wait for a screen")
    a("--load-timeout", type=float, default=150, help="screens: seconds to wait for the pre-race screen")
    a("--title-tol", type=float, default=14.0, help="screens: tolerance of the (animated) title box")
    a("--deadend-tol", type=float, default=4.0, help="screens: largest diff that counts as a deadend-*.bmp match")
    a("--selftest", action="store_true")
    return ap


def parse_args(argv):
    ap = build_parser()
    o = ap.parse_args(argv)
    o.hook = {}  # the TIMING options not given on the command line, with their UI-hook values
    for name, (default, hooked) in TIMING.items():
        if getattr(o, name) is None:
            setattr(o, name, default)
            o.hook[name] = hooked
    if o.selftest:
        return o
    if not o.run_dir and not (o.check_refs and o.ref_dir):
        ap.error("--run-dir is required")
    o.ref_dir = o.ref_dir or os.path.join(o.run_dir, "refs")
    o.check_box = o.name_box or o.pic_box  # freeplay env/car check
    o.check_tol = o.verify_tol if o.verify_tol is not None else o.pic_tol
    if o.capture_ref:
        if not NAME_RE.fullmatch(o.capture_ref) or ".." in o.capture_ref:
            ap.error("--capture-ref wants a plain name such as env-NAME, car-NAME, title, prerace")
        if not os.path.isdir(o.run_dir):
            ap.error("run dir %s does not exist" % o.run_dir)
        return o
    if (o.route_file or o.check_refs) and o.route == "none":
        o.route = "screens"
    if o.route_file and o.route != "screens":
        ap.error("--route-file needs --route screens")
    if o.route == "screens":
        o.car_name, o.env_name = o.car or o.expect_car or "cts", o.env or o.expect_env or "catalunya"
        for what, a1, a2 in (("car", o.car, o.expect_car), ("env", o.env, o.expect_env)):
            if a1 and a2 and a1 != a2:
                ap.error("--%s and --expect-%s differ" % (what, what))
        for what, v in (("maker", o.maker), ("car", o.car_name), ("env", o.env_name), ("track", o.track)):
            if not NAME_RE.fullmatch(v) or ".." in v:
                ap.error("bad --%s name %r" % (what, v))
        if o.title_tries < 1 or min(o.settle_menu, o.step_timeout, o.verify_every, o.load_timeout) <= 0:
            ap.error("--title-tries must be >= 1 and the screens times > 0")
        try:
            if o.route_file:
                with open(o.route_file) as f:
                    raw = json.load(f)
            else:
                raw = screen_route(o)
            o.steps = norm_steps(raw, o)
        except (OSError, ValueError) as e:  # json.JSONDecodeError is a ValueError
            ap.error("route table: %s" % e)
    o.plan = []
    for item in filter(None, o.camera_plan.split(",")):
        m = re.fullmatch(r"(lap|t)(\d+(?:\.\d+)?):(\w+)", item.strip())
        if not m or m[3] not in VIEWS:
            ap.error("bad --camera-plan entry %r (want lapK:<view> or tS:<view>)" % item)
        o.plan.append((m[1], int(m[2]) if m[1] == "lap" else float(m[2]), m[3]))
    if o.check_refs:
        return o
    if o.start_epoch is None:
        try:
            o.start_epoch = float(open(os.path.join(o.run_dir, "start_epoch.txt")).read().split()[0])
        except (OSError, ValueError, IndexError):
            if not o.dry_run:
                ap.error("no --start-epoch and no readable %s/start_epoch.txt" % o.run_dir)
    if not os.path.isdir(o.run_dir) and not o.dry_run:
        ap.error("run dir %s does not exist" % o.run_dir)
    if o.title_retry is not None or o.title_retry_gap is not None:
        print("warning: --title-retry/--title-retry-gap are ignored (use --title-presses)", file=sys.stderr)
    if o.title_presses < 1:
        ap.error("--title-presses must be >= 1")
    if o.shot_every_pct < 0:
        ap.error("--shot-every-pct must be >= 0")
    if o.gap_scale <= 0:
        ap.error("--gap-scale must be > 0")
    o.env_ref = o.car_ref = None
    for kind in ("env", "car"):
        name = getattr(o, "expect_" + kind)
        if not name:
            continue
        if o.route not in ("freeplay", "screens"):
            ap.error("--expect-%s needs --route freeplay or screens" % kind)
        if o.route == "screens":
            continue  # same as --env / --car, its reference is loaded with the step table
        if "/" in name or "\\" in name or ".." in name:
            ap.error("bad --expect-%s name %r" % (kind, name))
        if not o.dry_run:  # fail early, not in the middle of the menus
            ref = os.path.join(o.ref_dir, "%s-%s.bmp" % (kind, name))
            try:
                setattr(o, kind + "_ref", read_bmp(ref))
            except (OSError, ValueError, struct.error) as e:
                ap.error("cannot read the reference image: %s (make it with --capture-ref %s-%s)" % (e, kind, name))
    if o.stop_laps is None and o.stop_seconds is None:
        print("warning: no --stop-laps/--stop-seconds: runs until abort or --max-seconds", file=sys.stderr)
    return o


def main(argv=None):
    o = parse_args(argv)
    if o.selftest:
        return selftest()
    if o.capture_ref:
        dst = os.path.join(o.ref_dir, o.capture_ref + ".bmp")
        img = capture(o.run_dir, dst)
        if img is None:
            print("capture-ref failed: no screenshot at %s within 10 s (game not running or not at the screen?)" % dst,
                  file=sys.stderr)
            return 4
        say("[ctl] reference saved: %s (%dx%d)" % (dst, img[0], img[1]))
        return 0
    if o.check_refs:
        return check_refs(o)
    if o.dry_run and o.route == "screens":
        return dry_screens(o)
    if o.route == "screens":
        miss = load_refs(o)
        if miss:  # usage error before any press
            print("usage error: %d reference image(s) missing or unreadable in %s:" % (len(miss), o.ref_dir), file=sys.stderr)
            for n, why in miss:
                print("  %s (%s)" % (n, why), file=sys.stderr)
            print("  make them with --run-dir D --capture-ref NAME while the game shows that screen", file=sys.stderr)
            return 2
    if o.dry_run:  # without a start epoch "now" is taken as game second 0
        now = time.time() - o.start_epoch if o.start_epoch else 0.0
        phases, start = route_steps(o, now)
        print("# route %s, now=%.1f, T0=%.1f game s" % (o.route, now, start))
        for rel, chk in phases:
            for t, d, c, label in place(rel, start, o.gap_scale):
                print("%.2f %.1f %s   # %s" % (t, d, c, label))
            if chk:  # nominal: the check passes at once, the next phase starts --lead later
                kind, off = chk
                exp = o.expect_car if kind == "car" else o.expect_env
                crit = (["Disc 2 ribbon absent"] if kind == "car" and not o.allow_disc2_car else []) + (
                    ["name box matches %s-%s.bmp" % (kind, exp)] if exp else [])
                print("# CHECK %s (not run in dry-run): at game %.1f s, %s; later presses are relative to the pass"
                      % (kind, start + o.gap_scale * off, " and ".join(crit)))
                start += o.gap_scale * off + o.lead
        return 0
    return Ctl(o, o.start_epoch).run()


# ------------------------------------------------------------------ selftest
def _lines(path):
    if not os.path.exists(path):
        return []
    return [(float(p[0]), float(p[1]), " ".join(p[2:])) for p in
            (ln.split() for ln in open(path).read().splitlines() if ln.strip() and not ln.startswith("#"))]


def _test_parser():
    pre = "[2026-12-05 10:11:12.345] [info] [core] [t123] "
    e = parse_line(pre + "Autopilot: lap 1/2, pos 5/12, speed 142.7 km/h, lap time 1:23.456, stuck 0.4 s")
    assert (e["kind"], e["lap"], e["laps"], e["pos"], e["cars"], e["speed"], e["stuck"]) == ("ap", 1, 2, 5, 12, 142.7, 0.4, ), e
    assert abs(e["laptime"] - 83.456) < 1e-9 and e["ts"] == "2026-12-05 10:11:12.345"
    assert abs(e["t"] - (calendar.timegm((2026, 12, 5, 10, 11, 12)) + 0.345)) < 1e-6
    e = parse_line(pre + "Autopilot: lap 3/10, pos 12/12, speed 0 km/h, lap time 0:05.000, stuck 12 s")
    assert (e["lap"], e["laps"], e["pos"], e["cars"], e["speed"], e["stuck"], e["laptime"]) == (3, 10, 12, 12, 0.0, 12.0, 5.0)
    e = parse_line(pre + "Autopilot: lap 2 done in 1:02.250")
    assert (e["kind"], e["lap"], e["laptime"]) == ("done", 2, 62.25)
    e = parse_line(pre + "Autopilot: stopped for 10.5 s")
    assert (e["kind"], e["secs"]) == ("stopped", 10.5)
    assert parse_line(pre + "Autopilot: stopped for 12 s")["secs"] == 12.0
    assert parse_line(pre + "Render scenario 0x1f2e3d pushed: race MSAA, tiling 2")["kind"] == "mark"
    assert parse_line(pre + "Autopilot: the player's car is not among the race participants")["kind"] == "lost"
    assert parse_line(pre + "Autopilot: lap 1/2, pos 1/1, speed 85 km/h, lap time 0:01.000, stuck 0 s")["speed"] == 85.0
    assert parse_line(pre + "Autopilot: lap 1/2, pos 5/12, speed 1 km/h, lap time 0:01.000, stuck 0 s")["dist"] is None
    for tail, want in ((", dist 0.473", 0.473), (", dist 1.473", 1.473), (", dist -0.012", -0.012), (", dist 2", 2.0)):
        e = parse_line(pre + "Autopilot: lap 2/2, pos 1/1, speed 85 km/h, lap time 0:01.000, stuck 0.5 s" + tail)
        assert (e["kind"], e["dist"], e["stuck"], e["speed"]) == ("ap", want, 0.5, 85.0), e
    ev = lambda d, lap=1, laps=2, lt=30.0: {"dist": d, "lap": lap, "laps": laps, "laptime": lt}
    assert lap_pos(ev(None), True) == ("none", None, None)
    assert lap_pos(ev(None, lt=30.0), True, ref=120.0) == ("ok", 1, 0.25)
    assert lap_pos(ev(-0.012), True) == ("grid", None, None)
    k, li, fr = lap_pos(ev(1.473, lap=2), True)
    assert (k, li) == ("ok", 2) and abs(fr - 0.473) < 1e-9
    assert lap_pos(ev(0.473), False)[1:] == (1, 0.473) and lap_pos(ev(0.4, lap=2), False)[1:] == (2, 0.4)
    k, li, fr = lap_pos(ev(2.1, lap=2), True)  # cool-down lap: L stays at N, D keeps growing
    assert (k, li) == ("cooldown", 3) and abs(fr - 0.1) < 1e-9
    # every combination of the optional tail fields (dist, gap, ahead, cam), in log order
    base = "Autopilot: lap 2/3, pos 4/9, speed 99.5 km/h, lap time 1:02.500, stuck 0.3 s"
    parts = [(", dist 1.250", "dist", 1.25), (", gap 1.5 s", "gap", 1.5), (", ahead -1.0 s", "ahead", -1.0), (", cam chase_near", "cam", "chase_near")]
    for mask in range(16):
        use = [p for i, p in enumerate(parts) if mask >> i & 1]
        e = parse_line(pre + base + "".join(p[0] for p in use))
        assert (e["kind"], e["lap"], e["laps"], e["pos"], e["cars"], e["speed"], e["stuck"]) == ("ap", 2, 3, 4, 9, 99.5, 0.3), (mask, e)
        assert abs(e["laptime"] - 62.5) < 1e-9
        for _, key, want in parts:
            assert e[key] == (want if any(p[1] == key for p in use) else None), (mask, key, e)
    e = parse_line(pre + base + ", dist 0.5, gap 12.345 s, ahead 0.0 s, cam tsc")
    assert (e["gap"], e["ahead"], e["cam"]) == (12.345, 0.0, "tsc"), e
    for cam in ("bumper", "hood", "cockpit", "chase_near", "chase_far", "countdown", "tsc", "none", "unknown"):
        assert parse_line(pre + base + ", cam " + cam)["cam"] == cam
    for msg in ("Autopilot: race start seen", "Autopilot: the AI takes the car after 12 s",
                "Race camera: race start view chase_near forced to bumper"):
        assert parse_line(pre + msg)["kind"] == "other", msg
    assert parse_line(pre + "something else")["kind"] == "other"
    assert parse_line("no timestamp Autopilot: stopped for 10 s") is None
    print("parser ok")


def _test_tail():
    d = tempfile.mkdtemp(prefix="fm4rc-tail-")
    p = os.path.join(d, "game.log")
    open(p, "w").write("old0\nold1\n")
    t = Tail(p, from_start=False)
    assert t.poll() == []  # starts at the end
    got = []
    with open(p, "a") as f:
        f.write("a1\na2\npart")
    got += t.poll()
    with open(p, "a") as f:
        f.write("ial\na3\n")
    got += t.poll()
    with open(p, "a") as f:
        f.write("a4\na5")  # unfinished line at rotation time
    os.rename(p, os.path.join(d, "game.1.log"))
    open(p, "w").write("b1\nb2\n")
    got += t.poll()
    with open(p, "a") as f:
        f.write("b3\n")
    got += t.poll() + t.poll()
    open(p, "w").write("c1\n")  # truncation in place
    got += t.poll()
    assert got == ["a1", "a2", "partial", "a3", "a4", "a5", "b1", "b2", "b3", "c1"], got
    t2 = Tail(os.path.join(d, "later.log"), from_start=False)  # file appears after start: read all
    assert t2.poll() == []
    open(os.path.join(d, "later.log"), "w").write("x\n")
    assert t2.poll() == ["x"]
    shutil.rmtree(d)
    print("tail rotation ok")


def _fake_game(d, kind, base, dt=0.05):
    """Write a fake game.log progressively; log timestamps are base+offset UTC."""
    def ts(off):
        g = base + off
        return time.strftime("[%Y-%m-%d %H:%M:%S", time.gmtime(g)) + ".%03d]" % round((g % 1) * 1000)

    f = open(os.path.join(d, "game.log"), "a")

    def w(off, msg):
        f.write("%s [info] [core] [t123] %s\n" % (ts(off), msg))
        f.flush()
        time.sleep(dt)

    time.sleep(0.5)
    w(0.0, "Render scenario 0xabc pushed: race MSAA, tiling 2")
    w(0.0, "Render scenario 0xabc pushed: race MSAA, tiling 2")
    if kind == "marks":
        return
    cam, seen = CAMS.index("cockpit"), 0  # the fake camera starts on cockpit; every BACK press steps it on
    for i in range(150 if kind == "camnever" else 50):
        lap, st, sp = 1 + i // 25, "0.0", _speed(i)
        dist = ", dist %.3f" % ((i - 1) / 25.0) if kind == "dist" else ""
        if kind.startswith("cam"):
            n = sum(1 for _, _, c in _lines(os.path.join(d, "input.txt")) if c == "BACK")
            for k in range(seen, n):  # camlost: the second press ever sent is lost; camnever: all of them
                cam = (cam + 1) % 5 if kind in ("camok", "camdrift") or (kind == "camlost" and k != 1) else cam
            seen = n
            dist = ", gap 1.5 s, ahead %.1f s, cam %s" % (1.0 if i % 2 else -1.0, "countdown" if i < 2 else "tsc" if kind == "camdrift" and i >= 20 else CAMS[cam])
        if kind == "stuck" and i == 5:
            st, sp = "12.0", 0.0
        if kind == "stopped" and i == 4:
            w(1.0 + i, "Autopilot: stopped for 10.5 s")
        if kind == "lost" and i == 3:
            w(1.0 + i, "Autopilot: the player's car is not among the race participants")
        if kind == "silence" and i == 5:
            return
        w(1.0 + i, "Autopilot: lap %d/2, pos 5/12, speed %.1f km/h, lap time 0:%02d.000, stuck %s s"
          % (lap, sp, i % 25 + 1, st) + dist)
        if i == 30:  # rotate mid-lap: nothing may be lost
            f.close()
            os.rename(os.path.join(d, "game.log"), os.path.join(d, "game.1.log"))
            f = open(os.path.join(d, "game.log"), "a")
        if i % 25 == 24:
            w(1.5 + i, "Autopilot: lap %d done in 0:25.000" % lap)


def _speed(i):
    return 100.0 + (i * 7) % 61


def _run(kind, args, tag, setup=None):
    d = tempfile.mkdtemp(prefix="fm4rc-%s-" % tag)
    open(os.path.join(d, "game.log"), "w").close()
    cleanup = setup(d) if setup else None
    base = int(time.time()) + 1
    epoch = time.time()
    th = threading.Thread(target=_fake_game, args=(d, kind, base), daemon=True)
    th.start()
    t0 = time.time()
    rc = main(["--run-dir", d, "--start-epoch", repr(epoch), "--poll", "0.05", "--status-every", "100"] + args)
    th.join(5)
    if cleanup:
        cleanup()
    w = json.load(open(os.path.join(d, "windows.json")))
    print("  [%s] exit %s in %.1f s, status %s (%s)" % (tag, rc, time.time() - t0, w["status"], w["reason"]))
    return d, rc, w, base


def _utc(base, off):
    g = base + off
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(g)) + ".%03d" % round((g % 1) * 1000)


def _test_runs():
    # 1. full run: prerace route, two camera windows, stop after lap 2 with the quit sequence, with a log rotation
    d, rc, w, base = _run("normal", ["--route", "prerace", "--lead", "0.5", "--camera-plan", "lap1:bumper,lap2:cockpit",
                                    "--stop-laps", "2", "--silence-limit", "5", "--log-silence-limit", "5"], "normal")
    assert rc == 0 and w["status"] == "finished", (rc, w)
    assert w["race_start_utc"] == _utc(base, 0.0), w["race_start_utc"]
    w1, w2 = w["windows"]
    assert (w1["label"], w1["view"], w1["lap_start"], w1["lap_end"]) == ("bumper-lap1", "bumper", 1, 1), w1
    assert (w2["label"], w2["view"], w2["lap_start"], w2["lap_end"]) == ("cockpit-lap2", "cockpit", 2, 2), w2
    assert (w1["start_utc"], w1["end_utc"]) == (_utc(base, 4.0), _utc(base, 26.0)), w1  # i=3 .. first lap-2 line
    assert (w2["start_utc"], w2["end_utc"]) == (_utc(base, 34.0), _utc(base, 50.5)), w2  # 26+4.5+3 -> i=33, lap 2 done
    for win, rng in ((w1, range(3, 25)), (w2, range(33, 50))):
        sp = [_speed(i) for i in rng]
        assert win["samples"] == len(sp) and abs(win["min_speed_kmh"] - min(sp)) < 1e-6, win
        assert abs(win["mean_speed_kmh"] - sum(sp) / len(sp)) < 0.01, win
    assert abs(w1["start_game_s"] - (base + 4.0 - w["start_epoch"] if "start_epoch" in w else w1["start_game_s"])) < 1
    assert open(os.path.join(d, "windows.txt")).read() == "bumper-lap1|%s|%s\ncockpit-lap2|%s|%s\n" % (
        _utc(base, 4.0)[:19], _utc(base, 26.0)[:19], _utc(base, 34.0)[:19], _utc(base, 50.5)[:19])
    ls = _lines(os.path.join(d, "input.txt"))
    aa = [t for t, _, c in ls if c == "A"]
    back = [t for t, _, c in ls if c == "BACK"]
    assert len(aa) == 4 and len(back) == 3, ls  # prerace A A + quit A A, camera 3 BACK (bumper -> cockpit)
    assert 0.5 <= aa[0] < 2.5 and abs(aa[1] - aa[0] - 1.5) < 1e-6, aa
    assert all(abs(back[i + 1] - back[i] - 1.5) < 1e-6 for i in range(2)), back
    (st,) = [t for t, _, c in ls if c == "START"]
    dn = [t for t, _, c in ls if c == "DOWN"]
    assert len(dn) == 6 and [round(x - st, 2) for x in dn] == [3, 4.5, 6, 7.5, 9, 10.5], (st, dn)
    assert [round(x - st, 2) for x in aa[2:]] == [14, 17], (st, aa, back)  # log runs ~10x faster than wall time here, so no ordering vs BACK
    shutil.rmtree(d)
    # 2. abort cases
    d, rc, w, base = _run("stuck", ["--camera-plan", "t0:bumper", "--stuck-limit", "10"], "stuck")
    assert rc == 3 and w["status"] == "aborted" and w["reason"] == "stuck 12.0 s at lap 1/2 pos 5/12 speed 0.0 km/h", w
    assert w["windows"][0]["end_utc"] == _utc(base, 6.0) and w["windows"][0]["samples"] == 2, w["windows"]
    assert not [1 for _, _, c in _lines(os.path.join(d, "input.txt")) if c == "START"]  # abort-mode none
    shutil.rmtree(d)
    d, rc, w, base = _run("stopped", ["--stop-laps", "2"], "stopped")
    assert rc == 3 and w["status"] == "aborted" and "stopped for 10.5 s" in w["reason"], w
    # the stop line arrives after the car moved again (previous lines had speed > 0): still an abort, window closed there
    assert w["windows"][0]["end_utc"] == _utc(base, 5.0) and w["windows"][0]["samples"] == 2, w
    shutil.rmtree(d)
    d, rc, w, base = _run("lost", ["--camera-plan", "t0:bumper"], "lost")
    assert rc == 3 and w["status"] == "aborted" and w["reason"] == "autopilot lost the player car", w
    assert w["windows"] == [] or w["windows"][0]["end_utc"] == _utc(base, 4.0), w
    shutil.rmtree(d)
    d, rc, w, base = _run("silence", ["--silence-limit", "1.5", "--log-silence-limit", "30", "--abort-mode", "quit"], "silence")
    assert rc == 3 and w["reason"].startswith("no Autopilot line for"), w
    assert [1 for _, _, c in _lines(os.path.join(d, "input.txt")) if c == "START"]  # abort-mode quit
    shutil.rmtree(d)
    d, rc, w, base = _run("marks", ["--silence-limit", "30", "--log-silence-limit", "1.5"], "logsilence")
    assert rc == 3 and w["reason"].startswith("game.log not growing"), w
    shutil.rmtree(d)
    # 3. menu route that never reaches the race: one retry of A A, then exit 4
    d = tempfile.mkdtemp(prefix="fm4rc-route-")
    open(os.path.join(d, "game.log"), "w").close()
    rc = main(["--run-dir", d, "--start-epoch", repr(time.time()), "--route", "prerace", "--lead", "0.5", "--start-timeout", "1",
               "--retry-wait", "1", "--poll", "0.05", "--log-silence-limit", "100", "--stop-laps", "1"])
    w = json.load(open(os.path.join(d, "windows.json")))
    assert rc == 4 and w["status"] == "aborted" and [c for _, _, c in _lines(os.path.join(d, "input.txt"))] == ["A"] * 4, (rc, w)
    shutil.rmtree(d)
    print("synthetic runs ok")


def _test_camera():
    """Closed loop: the fake camera starts on cockpit (countdown for the first 2 lines), the plan wants bumper."""
    args = ["--camera-plan", "t0:bumper", "--stop-laps", "2", "--stop-mode", "none", "--silence-limit", "5",
            "--log-silence-limit", "5"]
    for kind, backs in (("camok", 2), ("camlost", 3)):  # cockpit -> hood -> bumper = 2 presses; a lost one is retried once
        d, rc, w, base = _run(kind, args, kind)
        assert rc == 0 and w["status"] == "finished", (rc, w)
        ls = _lines(os.path.join(d, "input.txt"))
        assert [c for _, _, c in ls] == ["BACK"] * backs, ls  # nothing was pressed during the countdown
        rows = [json.loads(ln) for ln in open(os.path.join(d, "autopilot_track.jsonl"))]
        assert rows[0]["cam"] == "countdown" and rows[0]["gap"] == 1.5 and rows[0]["ahead"] == -1.0 and rows[1]["ahead"] == 1.0, rows[:2]
        (win,) = w["windows"]
        assert (win["label"], win["view"], win["cam_seen"]) == ("bumper-lap1", "bumper", "bumper"), win
        inside = [r for r in rows if win["start_utc"] <= r["utc"] < win["end_utc"]]
        assert inside and win["samples"] == len(inside) and {r["cam"] for r in inside} == {"bumper"}, (win, inside[:3])
        first = next(r for r in rows if r["cam"] == "bumper")
        assert win["start_utc"] >= first["utc"], (win, first)
        # ahead alternates -1.0 / 1.0: the mean ignores -1.0, the share counts them as no traffic
        assert win["mean_ahead_s"] == 1.0 and win["mean_gap_s"] == 1.5, win
        assert abs(win["traffic_ahead_share"] - sum(1 for r in inside if r["ahead"] == 1.0) / len(inside)) < 1e-3, win
        shutil.rmtree(d)
    # the camera never changes: 1 press + 3 retries, then exit 3
    d, rc, w, base = _run("camnever", args, "camnever")
    assert rc == 3 and w["status"] == "aborted" and w["reason"] == "camera did not reach bumper", (rc, w)
    assert [c for _, _, c in _lines(os.path.join(d, "input.txt"))] == ["BACK"] * 8 and w["windows"] == [], w  # 4 x 2 presses
    shutil.rmtree(d)
    # the view leaves the target mid-run (replay camera at line 20): the window ends at the first foreign sample
    d, rc, w, base = _run("camdrift", args, "camdrift")
    (win,) = w["windows"]
    assert rc == 0 and win["cam_seen"] == "bumper" and win["end_utc"] == _utc(base, 1.0 + 20) and win["samples"] > 5, (rc, w)
    shutil.rmtree(d)
    # a log without `cam` keeps the assumed-view behaviour (--camera-now auto = bumper)
    d, rc, w, base = _run("normal", ["--camera-plan", "lap1:bumper,lap2:cockpit", "--camera-now", "auto", "--stop-laps", "2",
                                    "--silence-limit", "5", "--log-silence-limit", "5"], "nocam")
    assert rc == 0 and [x["cam_seen"] for x in w["windows"]] == [None, None] and w["windows"][0]["traffic_ahead_share"] is None, w
    assert [c for _, _, c in _lines(os.path.join(d, "input.txt")) if c == "BACK"] == ["BACK"] * 3, w
    shutil.rmtree(d)
    print("closed-loop camera ok")


def _test_track_shots():
    d, rc, w, base = _run("dist", ["--shot-every-pct", "25", "--stop-laps", "2", "--stop-mode", "none",
                                  "--silence-limit", "5", "--log-silence-limit", "5"], "shots-pending")  # no capture watcher
    assert rc == 0, rc
    rows = [json.loads(ln) for ln in open(os.path.join(d, "autopilot_track.jsonl"))]
    keys = {"utc", "game_s", "lap", "laps", "pos", "count", "speed", "lap_time_s", "stuck", "dist", "lap_idx", "frac",
            "gap", "ahead", "cam"}
    assert len(rows) == 50 and all(set(r) == keys for r in rows), rows[0]
    assert all(r["gap"] is None and r["ahead"] is None and r["cam"] is None for r in rows)
    assert (rows[0]["dist"], rows[0]["lap_idx"], rows[0]["frac"]) == (-0.04, None, None)  # grid sample
    assert (rows[1]["utc"], rows[1]["dist"], rows[1]["lap_idx"], rows[1]["frac"]) == (_utc(base, 2.0), 0.0, 1, 0.0), rows[1]
    assert (rows[25]["lap"], rows[25]["lap_idx"]) == (2, 1) and (rows[26]["lap"], rows[26]["lap_idx"]) == (2, 2)  # lap from dist, not L
    # the first request is never overwritten and the later ones are skipped (retried) while it is pending
    dst = os.path.join(os.path.abspath(d), "shots", "L1_d000.bmp")
    assert open(os.path.join(d, "input.txt.shot")).read() == dst + "\n" and os.path.isdir(os.path.join(d, "shots"))
    assert w["shots"] == [{"utc": _utc(base, 2.0), "lap": 1, "pct": 0, "file": "shots/L1_d000.bmp", "dist": 0.0}], w["shots"]
    shutil.rmtree(d)
    # with a watcher that takes requests like the game does (read first line, delete)
    got, stop = [], threading.Event()
    d = tempfile.mkdtemp(prefix="fm4rc-shots-")

    def watcher():
        req = os.path.join(d, "input.txt.shot")
        while not stop.is_set():
            if os.path.exists(req):
                got.append(open(req).readline().strip())
                os.remove(req)
            time.sleep(0.01)

    th = threading.Thread(target=watcher, daemon=True)
    th.start()
    open(os.path.join(d, "game.log"), "w").close()
    base = int(time.time()) + 1
    g = threading.Thread(target=_fake_game, args=(d, "dist", base), daemon=True)
    g.start()
    rc = main(["--run-dir", d, "--start-epoch", repr(time.time()), "--poll", "0.05", "--status-every", "100", "--shot-every-pct", "25",
               "--stop-laps", "2", "--stop-mode", "none", "--silence-limit", "5", "--log-silence-limit", "5"])
    g.join(5)
    time.sleep(0.1)
    stop.set()
    th.join(2)
    w = json.load(open(os.path.join(d, "windows.json")))
    want = ["L%d_d%03d.bmp" % (lap, pct) for lap in (1, 2) for pct in (0, 25, 50, 75)]
    assert rc == 0 and [x["file"] for x in w["shots"]] == ["shots/" + n for n in want], w["shots"]
    assert [os.path.basename(x) for x in got] == want and all(os.path.isabs(x) for x in got), got
    assert [(x["lap"], x["pct"]) for x in w["shots"]] == [(l, p) for l in (1, 2) for p in (0, 25, 50, 75)]
    assert not os.path.exists(os.path.join(d, "input.txt.shot"))
    shutil.rmtree(d)
    print("track jsonl and shot requests ok")


def _test_dry_run():
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        main(["--run-dir", "/nonexistent", "--route", "freeplay", "--dry-run", "--env-rights", "12", "--track-rights", "1"])
    print(buf.getvalue(), end="")
    ts = [float(ln.split()[0]) for ln in buf.getvalue().splitlines() if not ln.startswith("#")]
    assert len(ts) > 30 and all(b - a >= 1.4 for a, b in zip(ts, ts[1:])), "route times not increasing / too close"
    rows = [ln.split("#")[0].split() + [ln.split("#")[1].strip()] for ln in buf.getvalue().splitlines() if not ln.startswith("#")]
    tp = [float(r[0]) for r in rows if r[3].startswith("title")]
    first_right = min(float(r[0]) for r in rows if r[2] == "RIGHT")
    assert len(tp) == 2 and abs(tp[1] - tp[0] - 15) < 1e-6 and abs(first_right - tp[1] - 14) < 1e-6, (tp, first_right)
    print("dry-run freeplay ok: %d presses, min gap %.2f s" % (len(ts), min(b - a for a, b in zip(ts, ts[1:]))))


def _bmp(w, h, rgb, top_down=False):
    """Encode top-down RGB bytes as a 24-bit BMP (bottom-up unless top_down)."""
    pad = b"\0" * (-w * 3 % 4)
    rows = [bytes(v for i in range(w) for v in rgb[(y * w + i) * 3:(y * w + i) * 3 + 3][::-1]) + pad for y in range(h)]
    if not top_down:
        rows.reverse()
    body = b"".join(rows)
    return (b"BM" + struct.pack("<IHHI", 54 + len(body), 0, 0, 54) + struct.pack(
        "<IiiHHIIiiII", 40, w, -h if top_down else h, 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)


def _synth(seed, ribbon=False, noise=0, w=160, h=90):
    """Test screen: gradient, 8-stripe name box (seed picks the stripe phase), optional red ribbon box."""
    px = bytearray()
    for y in range(h):
        for x in range(w):
            fx, fy = x / w, y / h
            c = (40 + int(60 * fx) + noise, 40 + int(60 * fy) + noise, 90 + noise)
            if 0.22 <= fx < 0.56 and 0.14 <= fy < 0.24:
                c = (255,) * 3 if int((fx - 0.22) / 0.34 * 8) % 2 == seed else (0,) * 3
            if ribbon and 0.09 <= fx < 0.20 and 0.24 <= fy < 0.42:
                c = (200, 20, 20)
            px += bytes(c)
    return w, h, bytes(px)


def _test_images():
    d = tempfile.mkdtemp(prefix="fm4rc-bmp-")
    a, b, c = _synth(0), _synth(1), _synth(0, noise=3)
    ra, rr = _synth(0), _synth(0, ribbon=True)
    for top_down in (False, True):  # bottom-up and top-down, width 33 needs row padding
        px = bytes(i % 251 for i in range(33 * 5 * 3))
        open(os.path.join(d, "t.bmp"), "wb").write(_bmp(33, 5, px, top_down))
        assert read_bmp(os.path.join(d, "t.bmp")) == (33, 5, px), top_down
    for img in (a, ra):
        open(os.path.join(d, "t.bmp"), "wb").write(_bmp(*img))
        assert read_bmp(os.path.join(d, "t.bmp")) == img
    box = (0.20, 0.12, 0.60, 0.26)
    assert region_diff(crop(a, box), crop(a, box)) == 0
    assert 0 < region_diff(crop(a, box), crop(c, box)) <= 3  # +3 noise on the background part of the box
    assert region_diff(crop(a, box), crop(b, box)) > 50  # stripes inverted
    small = (2, 2, bytes([10, 20, 30, 40, 50, 60, 70, 80, 90, 1, 2, 3]))  # 2x2 against its 4x4 upscale
    big = (4, 4, b"".join(small[2][(y // 2 * 2 + x // 2) * 3:][:3] for y in range(4) for x in range(4)))
    assert region_diff(small, big) == 0 and region_diff(big, small) == 0
    assert ribbon_fraction(rr, (0.09, 0.24, 0.20, 0.42)) > 0.7 and ribbon_fraction(ra, (0.09, 0.24, 0.20, 0.42)) == 0
    assert ribbon_fraction(rr, (0.6, 0.6, 0.9, 0.9)) == 0
    shutil.rmtree(d)
    print("bmp helpers ok")


def _shot_server(d, images, switch_after=None):
    """Fake game side of input.txt.shot: take the request like the game (read the line, delete it) and write
    images[0] there as <dest>.tmp + rename; images[1] once switch_after s have passed.  Returns (stop, times)."""
    stop, t0, times = threading.Event(), time.time(), []

    def run():
        req = os.path.join(d, "input.txt.shot")
        while not stop.is_set():
            if os.path.exists(req):
                dst = open(req).readline().strip()
                os.remove(req)
                i = 1 if switch_after is not None and time.time() - t0 >= switch_after else 0
                open(dst + ".tmp", "wb").write(images[i])
                os.replace(dst + ".tmp", dst)
                times.append(time.time() - t0)
            time.sleep(0.01)

    threading.Thread(target=run, daemon=True).start()
    return stop, times


def _test_verify():
    import contextlib, io
    wrong, right, ribbon = (_bmp(*_synth(1)), _bmp(*_synth(0)), _bmp(*_synth(0, ribbon=True)))
    fast = ["--route", "freeplay", "--title-delay", "0", "--gap-scale", "0.02", "--lead", "0.2", "--poll", "0.05",
            "--status-every", "100", "--verify-every", "0.3"]
    holder = {}

    def setup(images, switch=None, ref=True):
        def f(d):
            os.makedirs(os.path.join(d, "refs"))
            if ref:
                open(os.path.join(d, "refs", "env-Nord.bmp"), "wb").write(right)
            holder["stop"], holder["times"] = _shot_server(d, images, switch)
            return holder["stop"].set
        return f

    # 1. the lagging menu: the environment screen is wrong until 5.5 s, then right; the route goes on after that
    d, rc, w, base = _run("normal", fast + ["--expect-env", "Nord", "--verify-timeout", "20", "--stop-laps", "2",
                                           "--stop-mode", "none", "--silence-limit", "5", "--log-silence-limit", "5"],
                          "verify-late", setup((wrong, right), 5.5))
    assert rc == 0 and w["status"] == "finished", (rc, w)
    ts = holder["times"]
    assert len(ts) >= 4 and ts[-1] >= 5.5 and ts[-2] < 5.5, ts  # 1 car check + several env checks, the last one passes
    ls = _lines(os.path.join(d, "input.txt"))
    assert [c for _, _, c in ls[-4:]] == ["A"] * 4 and ls[-4][0] >= 5.5, ls[-5:]  # env A, GO RACE, pre-race A A after the pass
    assert os.path.exists(os.path.join(d, "shots", "verify-env-actual.bmp"))
    shutil.rmtree(d)
    # 2. never matches: exit 4, the last shot is kept
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        d, rc, w, base = _run("normal", fast + ["--expect-env", "Nord", "--verify-timeout", "1.5", "--log-silence-limit", "100"],
                              "verify-never", setup((wrong, wrong)))
    holder["stop"].set()
    assert rc == 4 and w["status"] == "aborted" and re.fullmatch(
        r"env check failed: picture box differs \(diff [\d.]+ > 3\.0\)", w["reason"]), (rc, w)
    assert "ABORT (exit 4): env check failed" in err.getvalue(), err.getvalue()
    assert open(os.path.join(d, "shots", "verify-env-actual.bmp"), "rb").read() == wrong
    assert len(_lines(os.path.join(d, "input.txt"))) < 30  # nothing after the env check was scheduled
    shutil.rmtree(d)
    # 3. the ribbon guard aborts on a Disc 2 car; --allow-disc2-car has no car check at all
    with contextlib.redirect_stderr(io.StringIO()):
        d, rc, w, base = _run("normal", fast + ["--verify-timeout", "1", "--log-silence-limit", "100"], "verify-ribbon",
                              setup((ribbon, ribbon), ref=False))
    assert rc == 4 and w["reason"].startswith("car check failed: Disc 2 ribbon present"), (rc, w)
    assert open(os.path.join(d, "shots", "verify-car-actual.bmp"), "rb").read() == ribbon
    shutil.rmtree(d)
    # 4. a game that never writes the screenshot: exit 4 as well (the capture waits 10 s once)
    # (not run: would cost 10 s) -> capture() timeout is covered directly with a short timeout
    d = tempfile.mkdtemp(prefix="fm4rc-cap-")
    assert capture(d, os.path.join(d, "x", "y.bmp"), timeout=0.5) is None
    assert open(os.path.join(d, "input.txt.shot")).read() == os.path.join(d, "x", "y.bmp") + "\n"
    shutil.rmtree(d)
    # 5. phases: check count follows the options
    n = lambda *a: len(route_steps(parse_args(["--run-dir", "/x", "--route", "freeplay", "--dry-run"] + list(a)), 0)[0])
    assert (n(), n("--expect-env", "Nord"), n("--allow-disc2-car"), n("--allow-disc2-car", "--expect-car", "A"),
            n("--expect-env", "N", "--expect-car", "A")) == (2, 3, 1, 2, 3)
    # 6. --capture-ref stores a reference; a missing reference is a usage error
    d = tempfile.mkdtemp(prefix="fm4rc-ref-")
    stop, _ = _shot_server(d, (right,))
    assert main(["--run-dir", d, "--capture-ref", "env-Nord"]) == 0
    stop.set()
    assert open(os.path.join(d, "refs", "env-Nord.bmp"), "rb").read() == right
    open(os.path.join(d, "start_epoch.txt"), "w").write("1\n")
    with contextlib.redirect_stderr(io.StringIO()), contextlib.suppress(SystemExit):
        assert main(["--run-dir", d, "--route", "freeplay", "--expect-car", "Nope"]) is None  # ap.error exits 2
    shutil.rmtree(d)
    print("screen checks ok")


# ---- screens route: simulated game with a lagging, press-dropping menu ----
SIM_MAKERS = ["first"] + ["m%d" % i for i in range(1, 11)] + ["cadillac", "m12"]
SIM_CARS = ["cfirst", "cts", "c2", "c3", "c4", "c5", "c6", "c7"]
SIM_ENVS = ["first", "e1", "catalunya", "e3", "e4", "e5", "e6", "e7"]
SIM_MAIN = ["playcareer", "career2", "store", "freeplay", "multi", "exit"]
SIM_SCALE = 0.02  # --gap-scale of the simulated runs; the game lags 1-2 s * SIM_SCALE
SIM_SCENES = {"carc": "114_BEAUTY", "assists": "838_ASSISTS", "env": "122_F_TRK_LOCSELECT"}  # for _Sim(ui=True)


_SIM_COLS = {}


def _sim_col(name):
    """A colour per screen name, handed out in order: two names differ by >= 40 in some channel (mean diff >= 13)."""
    i = _SIM_COLS.setdefault(name, len(_SIM_COLS))
    return 20 + 40 * (i % 6), 20 + 40 * (i // 6 % 6), 20 + 40 * (i // 36)


SIM_PIC = (0.15, 0.30, 0.75, 0.75)  # the "picture" of a select screen, inside --pic-box and clear of the name strip
SIM_NAME = (0.2, 0.12, 0.6, 0.26)  # the name strip


def _sim_img(state, noise=0, ribbon=False, name_only=False, w=96, h=54):
    """Synthetic screen: grey frame.  Title / main menu / quick race fill the compare box of their reference.  Select screens
    (maker, car, env, ...) differ in the PICTURE area, like the real ones; their name strip only varies by 0-4 units (name_only:
    the picture is absent and the name strip alone differs, by multiples of 8)."""
    px = bytearray(bytes((90, 90, 90)) * (w * h))
    kind = state[0]
    key = {"title": "title", "quickrace": "quickrace", "assists": "assists", "track": "track-gp", "prerace": "prerace",
           "deadend": "deadend", "main": lambda: "main-" + SIM_MAIN[state[1]], "maker": lambda: "maker-" + SIM_MAKERS[state[1]],
           "car": lambda: "car-" + SIM_CARS[state[2]], "carc": lambda: "carc%d" % state[1],
           "env": lambda: "env-" + SIM_ENVS[state[1]]}.get(kind)
    key = key() if callable(key) else key

    def fill(box, c):
        x0, y0, x1, y1 = int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)
        for y in range(y0, y1):
            px[(y * w + x0) * 3:(y * w + x1) * 3] = bytes(c) * (x1 - x0)

    if kind == "assists":  # blurred, changing car photo: no stable picture
        fill(SIM_PIC, (random.randint(20, 220), random.randint(20, 220), random.randint(20, 220)))
        key = None
    if key:
        col = _sim_col(key)
        i = _SIM_COLS[key]
        if kind in ("title", "main", "quickrace"):
            if kind != "title":  # the selected tile plays a video: the tile row is noise, only its top edge is static
                fill(ROW_BOX, (random.randint(20, 220), random.randint(20, 220), random.randint(20, 220)))
            fill(TITLE_BOX if kind == "title" else EDGE_BOX, col)
        elif kind == "deadend":
            fill(DEAD_BOX, col)
        elif name_only:
            fill(SIM_NAME, (30 + 8 * (i % 28),) * 3)
        else:
            fill(SIM_PIC, col)
            fill(SIM_NAME, (90 + 2 * (i % 3),) * 3)
    if ribbon and kind == "car":
        fill((0.09, 0.24, 0.20, 0.42), (200, 20, 20))
    return w, h, bytes(min(255, v + noise) for v in px)


class _Sim:
    """Fake game: executes input.txt presses at their game second, drops some, shows each result 1-2 s * scale late,
    answers input.txt.shot with the DISPLAYED screen, writes race log lines after the second pre-race A."""

    def __init__(s, d, scale=SIM_SCALE, drop_every=0, start=("title",), maker_cap=11, deadend_at_maker=False,
                 ribbon=False, load_s=30, lose_first_title=True, animate_title=False, blink_every=0, flash_at=0, title_frozen=False,
                 name_only=False, lose_first_car_a=False, ui=False):
        s.d, s.scale, s.drop_every, s.maker_cap, s.deadend_at_maker, s.ribbon = d, scale, drop_every, maker_cap, deadend_at_maker, ribbon
        s.state, s.disp, s.queue, s.seen = start, [(0.0, start)], [], 0
        s.cnt = s.dropped = s.prerace_a = s.dead_presses = 0
        s.picks, s.bad, s.race_t, s.load_end = [], [], None, None
        s.title_lost = lose_first_title
        s.animate_title, s.blink_every, s.flash_at, s.shots, s.title_wrong = animate_title, blink_every, flash_at, 0, 0
        s.title_frozen, s.name_only, s.car_a_lost = title_frozen, name_only, lose_first_car_a
        s.load_s = load_s * scale
        s.ui = ui
        if ui:
            s.log(time.time(), "UI screen: SPLASH (scene 1)")
        s.epoch, s.stop = time.time(), threading.Event()
        s.th = threading.Thread(target=s.run, daemon=True)
        s.th.start()

    def shown(s, now):
        return [st for t, st in s.disp if t <= now][-1]

    def show(s, now, st, lag):
        s.disp.append((max(now + lag, s.disp[-1][0] + 0.001), st))
        s.state = st

    def log(s, t, msg):
        with open(os.path.join(s.d, "game.log"), "a") as f:
            f.write("%s.%03d] [info] [core] [t1] %s\n" % (time.strftime("[%Y-%m-%d %H:%M:%S", time.gmtime(t)), int(t % 1 * 1000), msg))

    def trans(s, st, c, now):
        k = st[0]
        if k == "title" and c == "A":
            return st if s.title_frozen else ("main", 0)
        if k == "main":
            if c == "RIGHT":
                return ("main", (st[1] + 1) % 6)
            if c == "A":
                if st[1] != 3:
                    s.bad.append(("A on main", SIM_MAIN[st[1]]))
                return ("quickrace",) if st[1] == 3 else ("career",)
        if k == "quickrace" and c == "A":
            return ("maker", 0)
        if k == "maker":
            if c == "RIGHT":
                return ("maker", min(st[1] + 1, s.maker_cap))
            if c == "A":
                s.picks.append(("maker", SIM_MAKERS[st[1]]))
                return ("deadend",) if s.deadend_at_maker else ("car", st[1], 0)
        if k == "car":
            if c == "RIGHT":
                return ("car", st[1], min(st[2] + 1, 7))
            if c == "A":
                s.picks.append(("car", SIM_CARS[st[2]]))
                return ("carc", 1)
        if k == "carc" and c == "A":
            return ("assists",)  # the beauty view (panel hidden); the next A opens the assists screen
        if k == "assists" and c == "A":
            return ("env", 0)
        if k == "env":
            if c == "RIGHT":
                return ("env", min(st[1] + 1, 7))
            if c == "A":
                s.picks.append(("env", SIM_ENVS[st[1]]))
                return ("track",)
        if k == "track" and c == "A":
            s.load_end = now + s.load_s
            return ("loading",)
        if k == "prerace" and c == "A":
            s.prerace_a += 1
            if s.prerace_a == 2:
                s.race(now)
        return st

    def race(s, now):
        s.race_t = now - s.epoch
        for i, msg in enumerate(("Autopilot: lap 1/1, pos 1/1, speed 100.0 km/h, lap time 0:01.000, stuck 0.0 s",
                                 "Autopilot: lap 1 done in 0:25.000")):
            s.log(now + i, msg)

    def press(s, c, now):
        s.cnt += 1
        st = s.state
        if st[0] == "deadend":
            s.dead_presses += 1
        if st[0] == "title" and c != "A":
            s.title_wrong += 1  # the route moved on while the game still shows the title
        lost = (s.title_lost and st[0] == "title") or (s.drop_every and s.cnt % s.drop_every == 0 and st[0] != "prerace")
        s.title_lost = s.title_lost and st[0] != "title"
        if s.car_a_lost and st[0] == "car" and c == "A":
            s.car_a_lost, lost = False, True  # the first A on the car screen is lost
        if lost:
            s.dropped += 1
            return
        new = s.trans(st, c, now)
        if new != st:
            if s.ui and new[0] != st[0] and new[0] in SIM_SCENES:
                s.log(now, "UI screen: %s (scene 2)" % SIM_SCENES[new[0]])
            s.show(now, new, random.uniform(1, 2) * s.scale)

    def run(s):
        inp, req = os.path.join(s.d, "input.txt"), os.path.join(s.d, "input.txt.shot")
        while not s.stop.is_set():
            now = time.time()
            if os.path.exists(inp):
                rows = [ln.split() for ln in open(inp).read().splitlines() if ln.strip() and not ln.startswith("#")]
                s.queue += [(float(r[0]), r[2]) for r in rows[s.seen:]]
                s.seen = len(rows)
            s.queue.sort()
            while s.queue and s.queue[0][0] <= now - s.epoch:
                s.press(s.queue.pop(0)[1], now)
            if s.state == ("loading",) and now >= s.load_end:
                s.show(s.load_end, ("prerace",), 0)
            if os.path.exists(req):
                dst = open(req).readline().strip()
                os.remove(req)
                st, s.shots = s.shown(now), s.shots + 1
                noise = random.randint(0, 9 if s.animate_title and st[0] == "title" else 2)  # the title strip animates
                if s.blink_every and s.shots % s.blink_every == 0:
                    st = ("blank",)  # a blink: nothing recognisable
                if s.flash_at and s.shots == s.flash_at:
                    st = ("main", 0)  # one stray frame of the NEXT screen
                open(dst + ".tmp", "wb").write(_bmp(*_sim_img(st, noise, s.ribbon, s.name_only)))
                os.replace(dst + ".tmp", dst)
            time.sleep(0.003)


SIM_REFS = {"title": ("title",), "car-first-cadillac": ("car", 11, 0), "main-playcareer": ("main", 0), "main-freeplay": ("main", 3), "quickrace": ("quickrace",),
            "maker-first": ("maker", 0), "maker-cadillac": ("maker", 11), "car-cts": ("car", 11, 1),
            "env-first": ("env", 0), "env-catalunya": ("env", 2), "track-gp": ("track",), "prerace": ("prerace",),
            "deadend-disc2": ("deadend",)}


def _sim_run(tag, args, skip=(), route=None, **kw):
    """One run of main() against a _Sim; returns (rc, windows.json, sim, run dir)."""
    d = tempfile.mkdtemp(prefix="fm4rc-%s-" % tag)
    open(os.path.join(d, "game.log"), "w").close()
    os.makedirs(os.path.join(d, "refs"))
    for name, st in SIM_REFS.items():
        if name not in skip and not (name.startswith("deadend") and not kw.get("deadend_at_maker")):
            open(os.path.join(d, "refs", name + ".bmp"), "wb").write(_bmp(*_sim_img(st, 0, kw.get("ribbon", False), kw.get("name_only", False))))
    if route is not None:
        json.dump(route, open(os.path.join(d, "route.json"), "w"))
        args = ["--route-file", os.path.join(d, "route.json")] + args
    sim = _Sim(d, **kw)
    t0 = time.time()
    rc = main(["--run-dir", d, "--start-epoch", repr(sim.epoch), "--route", "screens", "--gap-scale", str(SIM_SCALE), "--lead", "0.01",
               "--title-delay", "0", "--poll", "0.02", "--status-every", "1000", "--stop-laps", "1", "--stop-mode", "none",
               "--silence-limit", "1000", "--log-silence-limit", "1000"] + args)
    sim.stop.set()
    w = json.load(open(os.path.join(d, "windows.json")))
    print("  [%s] exit %s in %.1f s, %d presses (%d dropped), status %s (%s)" % (tag, rc, time.time() - t0, sim.cnt, sim.dropped,
                                                                               w["status"], w["reason"]))
    return rc, w, sim, d


def _test_screens():
    import contextlib, io
    global CAPTURE_POLL
    CAPTURE_POLL = 0.005
    # 0. table validation and placeholders
    o = parse_args(["--run-dir", "/x", "--route", "screens", "--dry-run", "--env", "foo", "--car", "bar"])
    names = [(st["name"], st["ref"], st["target_ref"]) for st in o.steps]
    assert ("env-steer", "env-first", "env-foo") in names and ("car-steer", "car-first-cadillac", "car-bar") in names, names
    assert {st["name"] for st in o.steps if st["repress_any"]} == {"title", "car-pick", "go-race"}  # never on steering steps
    assert [(st["gap"], st["max_presses"]) for st in o.steps if st["name"] == "car-pick"] == [(8.0, 6)]
    assert norm_steps([{"name": "a", "action": "press", "ref": "x", "target_ref": "y", "repress_any": True}], o)[0]["repress_any"]
    assert o.steps[0]["max_presses"] == 6 and o.steps[0]["gap"] == 15 and o.steps[-1]["count"] == 2
    assert (o.steps[0]["tol"], o.steps[0]["target_ref"], o.steps[0]["target_tol"]) == (14.0, "main-playcareer", 3.0)
    assert all(st["tol"] == 3.0 and st["target_tol"] == 3.0 for st in o.steps[1:])  # only the title strip got the wider tolerance
    assert all(st["box"] == (0.10, 0.08, 0.78, 0.80) for st in o.steps if st["name"] in ("maker-steer", "car-steer", "env-steer", "go-race"))
    assert [st["box"] for st in o.steps[1:3]] == [EDGE_BOX] * 2 and o.steps[4]["target_box"] == (0.10, 0.08, 0.78, 0.80)
    assert all(st["ref"] and st["target_ref"] or st["action"] != "press" or not st["ref"] for st in o.steps)
    (st,) = norm_steps([{"name": "t", "action": "press", "ref": "a", "target_ref": "b", "tol": 20}], o)
    assert (st["tol"], st["target_tol"]) == (20.0, 20.0)  # a route file overrides tol per step
    bad = ([{"name": "a", "action": "press", "bogus": 1}], [{"name": "a", "action": "jump"}], [{"name": "a", "action": "press_until"}],
           [{"name": "a", "action": "wait", "ref": "x/y"}], [{"name": "a", "action": "wait", "ref": "x", "box": [0.5, 0, 0.4, 1]}],
           [{"name": "a", "action": "wait", "ref": "x"}, {"name": "a", "action": "wait", "ref": "y"}], [], {}, [{"name": "a", "action": "press", "key": "a"}],
           [{"name": "a", "action": "press", "ref": "x"}], [{"name": "a", "action": "press", "target_ref": "x"}],
           [{"name": "a", "action": "press_until", "target_ref": "x", "max_presses": 2, "repress_any": True}])
    for raw in bad:
        try:
            norm_steps(raw, o)
        except ValueError:
            continue
        raise AssertionError("accepted %r" % (raw,))
    (st,) = norm_steps([{"name": "t", "action": "wait", "ref": "x-{track}"}], parse_args(["--run-dir", "/x", "--track", "oval", "--dry-run", "--route", "screens"]))
    assert st["ref"] == "x-oval", st
    # 0b. the synthetic select screens differ in the picture only: the name strip differs by < 6 (the real 6.71 problem), the
    # --pic-box sees the difference; a name-only difference of 8 is invisible in the big box (diluted) but not in the name strip
    pb, nb = (0.10, 0.08, 0.78, 0.80), SIM_NAME
    a, b = _sim_img(SIM_REFS["maker-first"]), _sim_img(SIM_REFS["maker-cadillac"])
    assert 0 < region_diff(crop(a, nb), crop(b, nb)) < 6 and region_diff(crop(a, pb), crop(b, pb)) > 3 * 2, (
        region_diff(crop(a, nb), crop(b, nb)), region_diff(crop(a, pb), crop(b, pb)))
    assert region_diff(crop(a, pb), crop(a, pb)) == 0
    c, d8 = _sim_img(SIM_REFS["maker-first"], name_only=True), _sim_img(SIM_REFS["maker-cadillac"], name_only=True)
    assert region_diff(crop(c, nb), crop(d8, nb)) > 7 > 3  # 8 minus the unpainted rim of the crop
    # 0c. closed loop on such screens: the name strip alone, adjacent screens 8 units apart, tolerance 3: no false match, no overshoot
    _SIM_COLS.clear()
    rc, w, sim, d = _sim_run("nameonly", ["--max-seconds", "1"], name_only=True, start=("maker", 0), lose_first_title=False,
                             route=[{"name": "maker-steer", "action": "press_until", "ref": "maker-first", "target_ref": "maker-cadillac",
                                     "key": "RIGHT", "max_presses": 14, "box": list(SIM_NAME), "tol": 3}])
    assert rc == 5 and sim.state == ("maker", 11) and sim.cnt == 11, (rc, sim.state, sim.cnt)  # 5 = route done, no race in this table
    shutil.rmtree(d)
    # the same screens against the default big box: the route cannot tell them apart and stops at once (documented limit)
    rc, w, sim, d = _sim_run("nameonly-big", ["--max-seconds", "1"], name_only=True, start=("maker", 0), lose_first_title=False,
                             route=[{"name": "maker-steer", "action": "press_until", "ref": "maker-first", "target_ref": "maker-cadillac",
                                     "key": "RIGHT", "max_presses": 14}])
    assert sim.cnt == 0, sim.cnt  # maker-first already "matches" maker-cadillac: diluted below the tolerance
    shutil.rmtree(d)
    # 1. the whole built-in route; every 5th press is lost (plus the first title press); the pre-race A A is never dropped
    rc, w, sim, d = _sim_run("full", [], drop_every=5, lose_first_car_a=True)
    assert rc == 0 and w["status"] == "finished", (rc, w)
    assert sim.picks == [("maker", "cadillac"), ("car", "cts"), ("env", "catalunya")] and sim.bad == [] and sim.prerace_a == 2, (sim.picks, sim.bad)
    assert sim.dropped >= 5 and sim.race_t is not None, sim.dropped
    tr = open(os.path.join(d, "route-trace.log")).read()  # every capture with its diffs, every press
    assert re.search(r"maker-steer +press#\d+ +capture target=maker-cadillac diff [\d.]+  start-ref=maker-first diff [\d.]+", tr), tr[:600]
    assert re.search(r"maker-steer +press#\d+ +press RIGHT x1 ", tr) and tr.count("press RIGHT") >= 11
    aa = [t for t, _, c in _lines(os.path.join(d, "input.txt")) if c == "A"]
    assert abs(aa[-1] - aa[-2] - 1.5) < 1e-6, aa[-3:]
    shutil.rmtree(d)
    # 1b. the title animates (diff up to 9, over the default tol 6 but under the title tol 14), blinks every 3rd frame and shows
    # the main menu in ONE stray frame: the route must not leave the title before the main menu really shows
    first = [st for st in screen_route(parse_args(["--run-dir", "/x", "--route", "screens", "--dry-run", "--title-delay", "0"]))
             if st["name"] in ("title", "main-steer")]
    for flash in (0, 4):
        with contextlib.redirect_stderr(io.StringIO()):
            rc, w, sim, d = _sim_run("title", ["--max-seconds", "1"], route=first, animate_title=True, blink_every=3, flash_at=flash)
        assert rc == 5 and sim.title_wrong == 0 and sim.state == ("main", 3), (rc, sim.title_wrong, sim.state)
        assert os.path.exists(os.path.join(d, "shots", "verify-title-actual.bmp"))
        shutil.rmtree(d)
    # the title that never leaves: A every gap, --title-tries presses, then exit 4 naming main-playcareer
    with contextlib.redirect_stderr(io.StringIO()):
        rc, w, sim, d = _sim_run("title-stuck", [], route=[dict(first[0], max_presses=3, timeout=60)], animate_title=True, blink_every=3,
                                 title_frozen=True)
    assert rc == 4 and re.fullmatch(r"step title: main-playcareer not reached within 60 s of the last press \(3 presses\) \(best diff [\d.]+\)", w["reason"]), w["reason"]
    assert sim.cnt == 3 and sim.title_wrong == 0, sim.cnt
    shutil.rmtree(d)
    # 1c. car-pick: the first A is lost, the second only shows the beauty view, the third opens assists (random background),
    # the fourth shows the environment select; the route must stop there (one more A would pick the environment)
    cp = [st for st in screen_route(parse_args(["--run-dir", "/x", "--route", "screens", "--dry-run"])) if st["name"] == "car-pick"]
    rc, w, sim, d = _sim_run("carpick", ["--max-seconds", "1"], route=cp, start=("car", 11, 1), lose_first_car_a=True, lose_first_title=False)
    assert rc == 5 and sim.state == ("env", 0) and sim.picks == [("car", "cts")] and sim.cnt == 4, (rc, sim.state, sim.cnt)
    shutil.rmtree(d)
    # 1d. a game that logs UI screens, car-pick again, with and without `scene`: the dropped first A is repeated early (2 s / 3 s);
    # the presses that only reach the beauty view and the assists screen (a scene line appeared) wait the full gap (8 s)
    for scene in ({"scene": "122_F_TRK_LOCSELECT"}, {}):
        route = [dict({"name": "car-pick", "action": "press", "ref": "car-cts", "target_ref": "env-first", "max_presses": 6,
                       "repress_any": True}, **scene)]
        rc, w, sim, d = _sim_run("uihook", ["--max-seconds", "1", "--gap-scale", "0.1"], route=route, start=("car", 11, 1), ui=True,
                                 lose_first_car_a=True, lose_first_title=False)
        t = [a for a, _, c in _lines(os.path.join(d, "input.txt")) if c == "A"]
        assert rc == 5 and sim.state == ("env", 0) and sim.dropped == 1 and len(t) == 4, (rc, sim.state, sim.dropped, t)
        assert t[1] - t[0] < 0.5 < min(t[2] - t[1], t[3] - t[2]), t  # seconds at gap scale 0.1
        shutil.rmtree(d)
    # 1e. the same game, steering on a slow menu (1-2 s): a late press is not taken for a lost one, no extra RIGHT
    route = [{"name": "main-steer", "action": "press_until", "ref": "main-playcareer", "target_ref": "main-freeplay",
              "box": list(EDGE_BOX), "key": "RIGHT", "max_presses": 6}]
    rc, w, sim, d = _sim_run("uisteer", ["--max-seconds", "1", "--gap-scale", "0.1", "--lead", "0.05"], route=route, scale=0.1,
                             start=("main", 0), ui=True, lose_first_title=False)
    assert rc == 5 and sim.state == ("main", 3) and sim.cnt == 3, (rc, sim.state, sim.cnt)
    shutil.rmtree(d)
    # 2. the last steps without the track-gp and prerace references: press and wait instead; no drops
    tail = [st for st in screen_route(parse_args(["--run-dir", "/x", "--route", "screens", "--dry-run"])) if st["name"] in ("env-pick", "go-race", "load", "final")]
    rc, w, sim, d = _sim_run("blind", [], skip=("track-gp", "prerace"), route=tail, start=("env", 2), lose_first_title=False)
    assert rc == 0 and sim.picks == [("env", "catalunya")] and sim.prerace_a == 2 and sim.dropped == 0, (rc, sim.picks, sim.dropped)
    shutil.rmtree(d)
    # 3. the selected maker never reaches the target: exit 4, the reason names the step, the last frame is kept
    err = io.StringIO()
    route = [{"name": "maker-steer", "action": "press_until", "ref": "maker-first", "target_ref": "maker-{maker}", "key": "RIGHT",
              "max_presses": 12}]
    with contextlib.redirect_stderr(err):
        rc, w, sim, d = _sim_run("stuck", [], route=route, start=("maker", 0), maker_cap=5, lose_first_title=False)
    assert rc == 4 and w["status"] == "aborted" and re.fullmatch(
        r"step maker-steer: maker-cadillac not reached after 12 presses \(best diff [\d.]+\)", w["reason"]), (rc, w["reason"])
    assert "ABORT (exit 4): step maker-steer" in err.getvalue() and sim.picks == []
    assert os.path.exists(os.path.join(d, "shots", "verify-maker-steer-actual.bmp"))
    assert sorted(c for _, _, c in _lines(os.path.join(d, "input.txt"))) == ["RIGHT"] * 12  # the cap stops the cursor, the route does not
    shutil.rmtree(d)
    # 4. a dead-end screen: abort at once, nothing is pressed on it
    with contextlib.redirect_stderr(io.StringIO()):
        rc, w, sim, d = _sim_run("dead", [], deadend_at_maker=True, start=("maker", 11), lose_first_title=False,
                                 route=[{"name": "maker-pick", "action": "press", "ref": "maker-cadillac", "target_ref": "car-first-cadillac"},
                                        {"name": "later", "action": "press", "key": "A"}])
    assert rc == 4 and "deadend-disc2.bmp" in w["reason"] and w["reason"].startswith("step maker-pick: dead end"), w["reason"]
    assert sim.dead_presses == 0 and sim.cnt == 1 and sim.picks == [("maker", "cadillac")], (sim.dead_presses, sim.cnt)
    shutil.rmtree(d)
    # 5. the Disc 2 ribbon guard stops the car pick; --allow-disc2-car lets it through
    route = [{"name": "car-pick", "action": "press", "ref": "car-cts", "target_ref": "env-first", "key": "A", "max_presses": 6,
              "repress_any": True,
              "guard": "disc2"}]
    for allow in (False, True):
        with contextlib.redirect_stderr(io.StringIO()):
            rc, w, sim, d = _sim_run("ribbon", ["--allow-disc2-car", "--max-seconds", "1.5"][:3 if allow else 0],
                                     route=route, start=("car", 11, 1), ribbon=True, lose_first_title=False)
        assert rc == (5 if allow else 4), rc  # allowed: the route ends, but this table never starts the race (--max-seconds)
        assert ("Disc 2 ribbon present" in w["reason"] and sim.picks == []) if not allow else sim.picks == [("car", "cts")], (rc, w["reason"])
        shutil.rmtree(d)
    # 5b. blind steps (no prerace ref, final A A) never press on a dead-end screen either
    for route in ([{"name": "load", "action": "wait", "ref": "prerace", "optional": ["ref"], "fallback_wait": 0.5},
                   {"name": "fin", "action": "press", "key": "A", "count": 2}], [{"name": "fin", "action": "press", "key": "A", "count": 2}]):
        with contextlib.redirect_stderr(io.StringIO()):
            rc, w, sim, d = _sim_run("blinddead", [], route=route, skip=("prerace",), start=("deadend",), deadend_at_maker=True,
                                     lose_first_title=False)
        assert rc == 4 and "deadend-disc2.bmp" in w["reason"] and sim.cnt == 0, (rc, w["reason"], sim.cnt)
        shutil.rmtree(d)
    # 6. missing references: exit 2 before any press, all of them listed; optional ones are not
    d = tempfile.mkdtemp(prefix="fm4rc-miss-")
    open(os.path.join(d, "game.log"), "w").close()
    os.makedirs(os.path.join(d, "refs"))
    for name in ("title", "main-playcareer", "quickrace"):
        open(os.path.join(d, "refs", name + ".bmp"), "wb").write(_bmp(*_sim_img(SIM_REFS[name])))
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        rc = main(["--run-dir", d, "--start-epoch", repr(time.time()), "--route", "screens", "--stop-laps", "1"])
        rc2 = main(["--run-dir", d, "--check-refs"])
    for n in ("main-freeplay", "maker-first", "maker-cadillac", "car-first-cadillac", "car-cts", "env-first", "env-catalunya"):
        assert n + ".bmp" in err.getvalue(), (n, err.getvalue())
    assert "assists" not in err.getvalue() and not any("assists" in (st["ref"], st["target_ref"]) for st in o.steps)
    assert rc == 2 and rc2 == 2 and "prerace" not in err.getvalue() and "track-gp" not in err.getvalue(), err.getvalue()
    assert not os.path.exists(os.path.join(d, "input.txt")) and not os.path.exists(os.path.join(d, "windows.json"))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert main(["--run-dir", d, "--route", "screens", "--dry-run"]) == 0
    assert "maker-cadillac[MISSING]" in out.getvalue() and "title[ok]" in out.getvalue() and "prerace[optional, missing]" in out.getvalue()
    shutil.rmtree(d)
    # 7. --check-refs with everything present exits 0; a route file with a blind final press works
    rc, w, sim, d = _sim_run("file", [], route=[{"name": "seen", "action": "wait", "ref": "prerace"},
                                                {"name": "fin", "action": "press", "key": "A", "count": 2, "count_gap": 0.05}],
                             start=("prerace",), lose_first_title=False)
    assert rc == 0 and sim.prerace_a == 2, (rc, sim.prerace_a)
    with contextlib.redirect_stdout(io.StringIO()):
        assert main(["--run-dir", d, "--check-refs"]) == 0  # the built-in table, every reference present
    shutil.rmtree(d)
    CAPTURE_POLL = 0.2
    print("screens route ok")


class _FakeCtl(Ctl):
    """Deterministic steering rig: no clock, no files.  A press takes effect `delay` looks after it was sent (late > 1 looks:
    a queued press); look() shows the screen of the game as it is NOW (blink: every Nth look is a blank frame)."""

    def __init__(s, o, state, delays=(), blink=0, cap=99):
        s.o, s.state, s.delays, s.blink, s.cap = o, state, list(delays), blink, cap
        s.queue, s.sent, s.looks, s.best, s.np, s.tseen, s.busy = [], [], 0, {}, 0, False, 0.0

    def nap(s, x):
        pass

    def now(s):
        return 0.0

    def tr(s, st, msg):
        pass

    def hit(s, st, note=""):
        for _ in range(st["count"]):
            s.sent.append(st["key"])
            s.queue.append([s.delays.pop(0) if s.delays else 1, st["key"]])

    def look(s, st):
        s.looks += 1
        assert s.looks < 400, "steering loop does not end (sent %s)" % s.sent
        for q in s.queue:
            q[0] -= 1
        for q in [q for q in s.queue if q[0] <= 0]:
            s.queue.remove(q)
            k, i = s.state[0], s.state[1]
            if q[1] == "RIGHT":
                s.state = (k, min(i + 1, s.cap)) + s.state[2:]
            elif q[1] == "LEFT":
                s.state = (k, max(i - 1, 0)) + s.state[2:]
        shown = ("blank",) if s.blink and s.looks % s.blink == 0 else s.state
        return _sim_img(shown)


def _test_steering():
    """press_until against scripted games: animated target tile, a late queued press, a start screen equal to the target."""
    o = parse_args(["--run-dir", "/x", "--route", "screens", "--dry-run"])
    steps = {st["name"]: st for st in norm_steps(screen_route(o), o)}
    o.refs = {n: _sim_img(st) for n, st in SIM_REFS.items()}

    def go(name, state, **kw):
        c, st = _FakeCtl(o, state, **kw), steps[name]
        try:
            c.st_press_until(st)
            return c, ""
        except RouteFail as e:
            return c, str(e)

    # animated target tile (video area random every frame) + a blink every 3rd look: three RIGHT presses, no more
    c, err = go("main-steer", ("main", 0), blink=3)
    assert err == "" and c.sent == ["RIGHT"] * 3 and c.state == ("main", 3), (err, c.sent, c.state)
    # a start screen that already is the target (the game remembers the car): nothing is pressed
    c, err = go("car-steer", ("car", 11, 1))
    assert err == "" and c.sent == [], (err, c.sent)
    # the 11th press is queued late (lands 4 looks later): the route repeats it (assumed lost), the repeat lands first and shows
    # the target, the late one lands while the target is being confirmed -> overshoot by one; nothing is pressed until the screen
    # rests, then exactly one LEFT puts the cursor back on the target
    c, err = go("maker-steer", ("maker", 0), delays=[1] * 10 + [4], cap=12)
    assert err == "" and c.sent == ["RIGHT"] * 12 + ["LEFT"] and c.state == ("maker", 11), (err, c.sent, c.state)
    # never more than expected + 2 effective presses: this step expects 2, the cursor moves on every press and is still short
    (st,) = norm_steps([{"name": "x", "action": "press_until", "ref": "maker-first", "target_ref": "maker-cadillac", "key": "RIGHT",
                         "max_presses": 30, "expected": 2}], o)
    c = _FakeCtl(o, ("maker", 0))
    try:
        c.st_press_until(st)
    except RouteFail as e:
        err = str(e)
    assert err.startswith("step x: maker-cadillac not reached after 4 presses (expected 2)") and len(c.sent) == 4, (err, c.sent)
    # presses that never move the cursor (lost) are not counted against expected: only max_presses stops them
    c, err = go("maker-steer", ("maker", 0), cap=0)
    assert err.startswith("step maker-steer: maker-cadillac not reached after 30 presses") and len(c.sent) == 30, (err, len(c.sent))
    # route-file steps without `expected` are only bounded by max_presses
    (st,) = norm_steps([{"name": "x", "action": "press_until", "ref": "maker-first", "target_ref": "maker-cadillac", "key": "RIGHT",
                         "max_presses": 4}], o)
    c = _FakeCtl(o, ("maker", 0))
    try:
        c.st_press_until(st)
    except RouteFail as e:
        err = str(e)
    assert err.startswith("step x: maker-cadillac not reached after 4 presses") and "expected" not in err and len(c.sent) == 4, (err, c.sent)
    print("steering ok")


def selftest():
    _test_parser()
    _test_tail()
    _test_images()
    _test_runs()
    _test_camera()
    _test_track_shots()
    _test_verify()
    _test_dry_run()
    _test_screens()
    _test_steering()
    print("SELFTEST OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
