#!/usr/bin/env python3
"""Watch and drive the headless Linux reference run (tools/fm4-linux-run.sh) from a browser.

Serves the Xvfb framebuffer (Xvfb -fbdir: an XWD file) as PNG frames on an auto-refreshing page,
with gamepad buttons that append steps to the game's input script (scripted_input.h: "<start
seconds> <duration> <control>", times from process start). Listens on 127.0.0.1 by default; reach it
with `ssh -L 8765:localhost:8765 <server>` and open http://localhost:8765/. FM4_VIEW_BIND=0.0.0.0
opens it to the LAN (no password: trusted home network only).
Usage: fm4-linux-view.py [run-dir] [port]
       fm4-linux-view.py --displays :7,:8,:9,:10 [port]   (2x2 grid of X displays, no gamepad buttons)
       fm4-linux-view.py --displays auto [port]   (grid follows the live X sockets in FM4_VIEW_DISPLAY_RANGE, default 7-31)"""
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np

import fm4_localenv


def parse_displays(args):
    """Split a leading `--displays :7,:8` option off args; returns (displays, remaining args).
    `--displays auto` yields the string "auto" (truthy, so grid mode; see live_displays)."""
    if args[:1] != ["--displays"]:
        return [], args
    if args[1:2] == ["auto"]:
        return "auto", args[2:]
    names = args[1].split(",") if len(args) > 1 else []
    if not names or not all(re.fullmatch(r":\d+", n) for n in names):
        sys.exit("--displays needs a comma-separated list like :7,:8, or auto")
    return names, args[2:]


DISPLAYS, ARGS = parse_displays(sys.argv[1:])
RUN = ARGS[0] if ARGS and not DISPLAYS else os.path.expanduser("~/fm4-switch/out/fm4-linux-run")
PORT = int(ARGS[1 if not DISPLAYS else 0]) if len(ARGS) > (0 if DISPLAYS else 1) else 8765


def live_displays():
    """Explicit list, or in auto mode the X sockets within the range (keeps the server's own desktop out)."""
    if DISPLAYS != "auto":
        return DISPLAYS
    lo, hi = map(int, (fm4_localenv.get("FM4_VIEW_DISPLAY_RANGE") or "7-31").split("-"))
    try:
        names = os.listdir("/tmp/.X11-unix")
    except OSError:
        return []
    return [f":{n}" for n in sorted(int(m[1]) for m in map(re.compile(r"X(\d+)").fullmatch, names) if m) if lo <= n <= hi]


CONTROLS = ["A", "B", "X", "Y", "START", "BACK", "UP", "DOWN", "LEFT", "RIGHT", "LB", "RB"]

PAGE = """<!doctype html><meta charset="utf-8"><title>FM4 reference run</title>
<style>body{background:#111;color:#ddd;font:14px sans-serif;margin:12px}
img{max-width:100%;border:1px solid #444;display:block}
button{font-size:16px;margin:4px 2px;padding:8px 14px}</style>
<img id="f" src="/frame.png"><div id="b"></div><div id="s"></div>
<script>
const controls = CONTROLS;
for (const c of controls) {
  const b = document.createElement("button"); b.textContent = c;
  b.onclick = () => fetch("/press?c=" + c).then(r => r.text()).then(t => s.textContent = t);
  document.getElementById("b").appendChild(b);
}
const s = document.getElementById("s"), img = document.getElementById("f");
function next() { const n = new Image(); n.onload = () => { img.src = n.src; setTimeout(next, 400); };
  n.onerror = () => setTimeout(next, 1500); n.src = "/frame.png?t=" + Date.now(); }
next();
</script>"""

GRID = """<!doctype html><meta charset="utf-8"><title>FM4 displays</title>
<style>body{background:#111;color:#ddd;font:14px sans-serif;margin:12px}
#sv{font-size:12px;color:#999;margin-bottom:6px}
.c{font-size:12px;color:#aaa}.c b{font-size:16px;color:#fff}
#g{display:grid;grid-template-columns:1fr 1fr;gap:10px}
@media (max-width:900px){#g{grid-template-columns:1fr}}
.c{margin:2px 0}
img{width:100%;aspect-ratio:16/9;object-fit:contain;background:#222;border:1px solid #444;display:block}
img.down{visibility:hidden}
button{font-size:13px;margin:3px 1px;padding:5px 9px}</style>
<div id="sv"></div><div id="g"></div>
<script>
const sig = {}, still = {}, sv = document.getElementById("sv"), D = DISPLAYS, drop = {}, caps = {}, down = {}, info = {}, imgs = {}, restart = {};
function show(d) { if (imgs[d]) imgs[d].style.opacity = /: idle$/.test(info[d] || "") ? 0.25 : 1; const t = d + " - " + (down[d] ? "display down" : info[d] || "..."), m = t.match(/^(.*?)([0-9.]+ fps|fps [?][^|]*)(.*)$/);
  if (!m || down[d]) { caps[d].textContent = t; return; }
  const b = document.createElement("b"); b.textContent = m[2]; caps[d].replaceChildren(m[1], b, m[3]); }
function add(d) {
  const t = document.createElement("div"), c = document.createElement("div"), i = document.createElement("img");
  const bs = document.createElement("div"), st = document.createElement("span"); st.className = "c";
  for (const k of CONTROLS) { const b = document.createElement("button"); b.textContent = k;
    b.onclick = () => fetch("/press?d=" + encodeURIComponent(d) + "&c=" + k).then(r => r.text()).then(x => st.textContent = x);
    bs.append(b); }
  bs.append(st);
  c.className = "c"; t.append(c, i, bs); document.getElementById("g").append(t);
  caps[d] = c; imgs[d] = i; show(d);
  let live = true, polling = false, dead = false;  // live: <img> shows /stream; otherwise PNG polling until the 10 s retry
  const q = () => encodeURIComponent(d), stream = () => { if (dead) return; live = true; i.src = "/stream?d=" + q() + "&t=" + Date.now(); };
  restart[d] = () => { if (live) stream(); };
  const next = () => { if (dead) return; if (live) { polling = false; return; } const n = new Image();
    n.onload = () => { if (!live) { down[d] = false; i.className = ""; i.src = n.src; show(d); } setTimeout(next, 1000); };
    n.onerror = () => { if (!live) { down[d] = true; i.className = "down"; show(d); } setTimeout(next, 1000); };
    n.src = "/frame.png?d=" + q() + "&t=" + Date.now(); };
  i.onload = () => { if (live) { down[d] = false; i.className = ""; show(d); } };
  i.onerror = () => { if (dead || !live) return; live = false; if (!polling) { polling = true; next(); } setTimeout(stream, 10000); };
  drop[d] = () => { dead = true; i.src = ""; t.remove(); for (const m of [caps, down, info, imgs, restart, drop, sig, still]) delete m[d]; D.splice(D.indexOf(d), 1); };
  stream();
}
for (const d of [...D]) add(d);
// The server rescans live displays (auto mode), so tiles come and go without a page reload.
function poll() { fetch("/status").then(r => r.json()).then(j => { const now = Object.keys(j.displays); Object.assign(info, j.displays); sv.textContent = j.server;
    for (const d of [...D]) if (!now.includes(d)) drop[d](); for (const d of now) if (!caps[d]) { D.push(d); add(d); } for (const d of D) show(d); })
  .catch(() => {}).finally(() => setTimeout(poll, 3000)); }
poll();
// Watchdog: a multipart stream whose connection silently died (e.g. the ssh tunnel restarted) fires
// no error and keeps showing its last frame. If a tile with a running game has not changed for 20 s,
// reconnect its stream.
const cv = document.createElement("canvas"); cv.width = 32; cv.height = 18;
const cx = cv.getContext("2d", {willReadFrequently: true});
setInterval(() => { for (const d of D) { const i = imgs[d]; if (!i || down[d] || !i.naturalWidth) continue;
  try { cx.drawImage(i, 0, 0, 32, 18); const p = cx.getImageData(0, 0, 32, 18).data; let h = 0;
    for (let k = 0; k < p.length; k += 4) h = (h * 31 + p[k] + p[k + 1] * 3 + p[k + 2] * 7) | 0;
    still[d] = h === sig[d] ? (still[d] || 0) + 5 : 0; sig[d] = h;
    if (still[d] >= 20 && /[0-9.]+ fps/.test(info[d] || "")) { still[d] = 0; restart[d](); }
  } catch (e) {} } }, 5000);
</script>"""


def display_frame(display):
    shot = os.path.join(tempfile.gettempdir(), f"fm4-view-{display.lstrip(':')}.png")
    subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "x11-shot.py"), shot],
                   check=True, timeout=10, env={**os.environ, "DISPLAY": display})
    with open(shot, "rb") as f:
        return f.read()


PREV_CPU = {}  # pid -> (monotonic time, utime+stime ticks)


def parse_fps(text, now):
    """fps caption from the last two 'FH1 native executor (Vulkan) frame=' log lines."""
    rows = re.findall(r"^\[([\d-]+ [\d:.]+)\].*FH1 native executor \(Vulkan\) frame=(\d+)", text, re.M)[-2:]
    if len(rows) < 2:
        return "fps ?"
    (t0, f0), (t1, f1) = [(datetime.strptime(t, "%Y-%m-%d %H:%M:%S.%f").timestamp(), int(f)) for t, f in rows]
    if now - t1 > 30:
        return f"fps ? (stale {now - t1:.0f} s)"
    return f"{(f1 - f0) / (t1 - t0):.1f} fps" if t1 > t0 else "fps ?"


def parse_pmon(text):
    """pid -> framebuffer MB from `nvidia-smi pmon -s um` output."""
    fb = {}
    for line in text.splitlines():
        cols = line.split()
        if not line.startswith("#") and len(cols) > 9 and cols[1].isdigit() and cols[9].isdigit():
            fb[cols[1]] = int(cols[9])
    return fb


def smi(*args):
    try:
        return subprocess.run(["nvidia-smi", *args], capture_output=True, text=True, timeout=5, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def process_stats(pid, vram):
    """Caption suffix ' | fps | cpu | rss | vram' for one game process; each part may drop out."""
    out = []
    try:
        with open(f"/proc/{pid}/cwd/game.log", "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 256 * 1024))
            out.append(parse_fps(f.read().decode("utf-8", "replace"), time.time()))
    except (OSError, ValueError):
        out.append("fps ?")
    try:
        with open(f"/proc/{pid}/stat") as f:
            fields = f.read().rsplit(")", 1)[1].split()
        ticks, now = int(fields[11]) + int(fields[12]), time.monotonic()
        before = PREV_CPU.get(pid)
        PREV_CPU[pid] = (now, ticks)
        if before and now > before[0]:
            out.append(f"cpu {(ticks - before[1]) / os.sysconf('SC_CLK_TCK') / (now - before[0]) * 100:.0f} %")
    except (OSError, ValueError, IndexError):
        pass
    try:
        with open(f"/proc/{pid}/status") as f:
            kb = next(int(l.split()[1]) for l in f if l.startswith("VmRSS:"))
        out.append(f"rss {kb / 1048576:.1f} GB")
    except (OSError, ValueError, StopIteration):
        pass
    if pid in vram:
        out.append(f"vram {vram[pid]} MB")
    return "".join(" | " + x for x in out)


def server_line():
    parts = []
    gpu = smi("--query-gpu=utilization.gpu,clocks.gr,clocks.mem,power.draw,memory.used,memory.total",
              "--format=csv,noheader,nounits").split("\n")[0].split(",")
    if len(gpu) == 6:
        u, g, m, w, used, tot = [x.strip() for x in gpu]
        parts.append(f"GPU {u} % @ {g}/{m} MHz, {float(w):.0f} W, {used}/{tot} MB" if w.replace(".", "").isdigit()
                     else f"GPU {u} % @ {g}/{m} MHz, {used}/{tot} MB")
    try:
        with open("/proc/loadavg") as f:
            parts.append(f"load {float(f.read().split()[0]):.1f} / {os.cpu_count()} cpu")
        with open("/proc/meminfo") as f:
            mem = {l.split(":")[0]: int(l.split()[1]) for l in f}
        parts.append(f"RAM {(mem['MemTotal'] - mem['MemAvailable']) / 1048576:.1f}/{mem['MemTotal'] / 1048576:.0f} GB")
    except (OSError, ValueError, KeyError, IndexError):
        pass
    return " | ".join(parts)


def display_status():
    """Map each display to what runs there, from /proc (comm is exact, never a command-line match)."""
    status = {d: "idle" for d in live_displays()}
    # FM4_DISPLAY_OWNERS="7=name,8=name" labels the displays (environment or tools/local.env).
    owners = {":" + k.strip(): v.strip() for k, _, v in (item.partition("=") for item in (fm4_localenv.get("FM4_DISPLAY_OWNERS") or "").split(",")) if v}
    vram = parse_pmon(smi("pmon", "-c", "1", "-s", "um"))
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() != "fm4_static_reco":
                    continue
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = f.read().split(b"\0")
            display = next((e[8:].decode() for e in env if e.startswith(b"DISPLAY=")), None)
            if display in status:
                cwd = os.path.basename(os.readlink(f"/proc/{pid}/cwd")) or "/"
                status[display] = f"{cwd}, {proc_seconds(pid) / 60:.0f} min" + process_stats(pid, vram)
        except (PermissionError, FileNotFoundError):
            pass
    return {"displays": {d: f"{owners[d]}: {v}" if d in owners else v for d, v in status.items()},
            "server": server_line()}


def press_on_display(display, control):
    """Appends a press to the input script of the game drawing on `display` (its own run dir)."""
    if control not in CONTROLS:
        return "unknown control"
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() != "fm4_static_reco":
                    continue
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = dict(e.decode(errors="replace").split("=", 1) for e in f.read().split(b"\0") if b"=" in e)
            if env.get("DISPLAY") != display or not env.get("FM4_STATIC_RECOMP_INPUT_SCRIPT"):
                continue
            line = f"{proc_seconds(pid) + 0.5:.2f} 0.20 {control}\n"
            with open(env["FM4_STATIC_RECOMP_INPUT_SCRIPT"], "a") as f:
                f.write(line)
            return f"sent: {line}"
        except (PermissionError, FileNotFoundError):
            pass
    return "no game on " + display


def frame_png():
    xvfb = os.path.join(RUN, "Xvfb_screen0")
    if not os.path.exists(xvfb) and os.environ.get("DISPLAY"):
        # NV=1 runs draw on a real Xorg (:7) with no framebuffer file: grab the root window.
        shot = os.path.join(RUN, "view-frame.png")
        subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "x11-shot.py"), shot],
                       check=True, timeout=10)
        with open(shot, "rb") as f:
            return f.read()
    with open(xvfb, "rb") as f:
        xwd = f.read()
    header = struct.unpack(">25I", xwd[:100])
    header_size, width, height, bytes_per_line, ncolors = (header[0], header[4], header[5],
                                                           header[12], header[19])
    order = "<" if header[7] == 0 else ">"
    pixels = np.frombuffer(xwd, dtype=order + "u4", count=bytes_per_line // 4 * height,
                           offset=header_size + ncolors * 12).reshape(height, bytes_per_line // 4)
    pixels = pixels[:, :width]
    rgb = np.empty((height, 1 + width * 3), dtype=np.uint8)
    rgb[:, 0] = 0  # PNG filter type: none
    for i, mask in enumerate(header[14:17]):
        shift = (mask & -mask).bit_length() - 1
        rgb[:, 1 + i::3] = (pixels & mask) >> shift

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(rgb.tobytes(), 1)) + chunk(b"IEND", b""))


def game_seconds():
    """Seconds since the game process started, from /proc (what the input script counts from)."""
    pid = subprocess.run(["pgrep", "-n", "-x", "fm4_static_reco"], capture_output=True,
                         text=True).stdout.strip()
    return proc_seconds(pid) if pid else None


def proc_seconds(pid):
    with open(f"/proc/{pid}/stat") as f:
        start_ticks = int(f.read().rsplit(")", 1)[1].split()[19])
    with open("/proc/uptime") as f:
        uptime = float(f.read().split()[0])
    return uptime - start_ticks / os.sysconf("SC_CLK_TCK")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def stream(self, display, query):
        """MJPEG from one ffmpeg per request; ffmpeg is killed as soon as the client goes away."""
        try:
            fps = min(30, max(1, int(query.get("fps", ["15"])[0])))
            width = min(1280, max(320, int(query.get("w", ["960"])[0])))
        except ValueError:
            return self.send_error(400)
        cmd = ["ffmpeg", "-loglevel", "error", "-f", "x11grab", "-draw_mouse", "0", "-framerate", str(fps),
               "-video_size", "1280x720", "-i", display, "-vf", f"scale={width}:{width * 9 // 16 // 2 * 2}",
               "-q:v", "6", "-f", "mpjpeg", "-boundary_tag", "frame", "pipe:1"]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            return self.send_error(503, str(error))
        try:
            data = proc.stdout.read1(65536)
            if not data:  # display down: fail before the 200 so the <img> fires onerror
                return self.send_error(503, "ffmpeg produced no frames")
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            while data:
                self.wfile.write(data)
                data = proc.stdout.read1(65536)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.kill()
            proc.wait()

    def do_GET(self):
        url = urlparse(self.path)
        try:
            if DISPLAYS:
                display = parse_qs(url.query).get("d", [""])[0]
                shown = live_displays()
                if url.path == "/frame.png" and display in shown:
                    self.reply(display_frame(display), "image/png")
                elif url.path == "/stream" and display in shown:
                    self.stream(display, parse_qs(url.query))
                elif url.path == "/press" and display in shown:
                    self.reply(press_on_display(display, parse_qs(url.query).get("c", [""])[0]).encode(),
                               "text/plain")
                elif url.path == "/status":
                    self.reply(json.dumps(display_status()).encode(), "application/json")
                elif url.path == "/":
                    self.reply(GRID.replace("DISPLAYS", json.dumps(shown)).replace("CONTROLS", json.dumps(CONTROLS)).encode(),
                               "text/html; charset=utf-8")
                else:
                    self.send_error(404)
            elif url.path == "/frame.png":
                self.reply(frame_png(), "image/png")
            elif url.path == "/press":
                control = parse_qs(url.query).get("c", [""])[0]
                seconds = game_seconds()
                if control not in CONTROLS or seconds is None:
                    self.reply(b"game not running or unknown control", "text/plain")
                    return
                line = f"{seconds + 0.5:.2f} 0.20 {control}\n"
                with open(os.path.join(RUN, "input.txt"), "a") as f:
                    f.write(line)
                self.reply(f"sent: {line}".encode(), "text/plain")
            else:
                self.reply(PAGE.replace("CONTROLS", json.dumps(CONTROLS)).encode(),
                           "text/html; charset=utf-8")
        except (OSError, ValueError, struct.error, subprocess.SubprocessError) as error:
            self.send_error(503, str(error))


if __name__ == "__main__":
    ThreadingHTTPServer((os.environ.get("FM4_VIEW_BIND", "127.0.0.1"), PORT), Handler).serve_forever()
