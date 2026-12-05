#!/usr/bin/env python3
"""Drive the console through sys-botbase (TCP 6000): buttons, sticks, screenshots.

Usage: sysbot.py [--ip IP] CMD [ARGS] [; CMD ...]
  click A | press R | release R | hold R 2.5 | wait 1.5 | peek out.jpg | title | raw "<sys-botbase command>"
Several commands can be chained with ';' as one argument, e.g. "press R; click A; wait 1; release R".
"""
import socket
import sys
import time

import fm4_localenv

IP = fm4_localenv.get("FM4_CONSOLE")  # --ip overrides it
PORT = 6000


class Bot:
    def __init__(self, ip):
        self.s = socket.create_connection((ip, PORT), timeout=10)

    def send(self, line):
        self.s.sendall(line.encode() + b"\r\n")

    def recv_line(self, timeout=10):
        self.s.settimeout(timeout)
        data = b""
        while not data.endswith(b"\n"):
            chunk = self.s.recv(1 << 20)
            if not chunk:
                break
            data += chunk
        return data.strip()

    def run(self, cmd):
        parts = cmd.split()
        if not parts:
            return
        op, args = parts[0], parts[1:]
        if op in ("click", "press", "release"):
            self.send(f"{op} {args[0]}")
        elif op == "hold":
            self.send(f"press {args[0]}")
            time.sleep(float(args[1]))
            self.send(f"release {args[0]}")
        elif op == "wait":
            time.sleep(float(args[0]))
        elif op == "peek":
            self.send("pixelPeek")
            data = self.recv_line(20)
            open(args[0], "wb").write(bytes.fromhex(data.decode()))
            print(f"screenshot {args[0]} ({len(data) // 2} bytes)")
        elif op == "title":
            self.send("getTitleID")
            print("title", self.recv_line().decode())
        elif op == "raw":
            self.send(" ".join(args))
            if args and args[0].startswith("get"):
                print(self.recv_line().decode())
        else:
            raise SystemExit(f"unknown command {op}")


def main():
    argv = sys.argv[1:]
    ip = IP
    if argv[:1] == ["--ip"]:
        ip, argv = argv[1], argv[2:]
    if not ip:
        sys.exit("no console address: pass --ip, set FM4_CONSOLE or add it to tools/local.env")
    bot = Bot(ip)
    for cmd in " ".join(argv).split(";"):
        bot.run(cmd.strip())
        time.sleep(0.15)


if __name__ == "__main__":
    main()
