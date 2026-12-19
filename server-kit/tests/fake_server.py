"""A stand-in for bnge-entrypoint + BeamMP-Server in the web UI's tests: prints coloured lines, the settings it got
from the environment, answers console commands, and stops on SIGINT / Ctrl+Break / "exit"."""

import os
import signal
import sys
import threading


stop = threading.Event()


def out(line):
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def on_signal(signum, frame):
    out("[INFO] shutting down (signal)")
    stop.set()


signal.signal(signal.SIGINT, on_signal)
if hasattr(signal, "SIGBREAK"):
    signal.signal(signal.SIGBREAK, on_signal)
if hasattr(signal, "SIGTERM"):
    signal.signal(signal.SIGTERM, on_signal)

out("\x1b[1;32m[INFO]\x1b[0m fake BeamMP-Server starting")
for k in ("BEAMMP_NAME", "BEAMMP_PORT", "BEAMMP_PRIVATE", "BEAMMP_MAX_PLAYERS", "BEAMMP_MAX_CARS", "BNGE_TIME",
          "BNGE_WEATHER", "BNGE_LISTED"):
    out(f"[ENV] {k}={os.environ.get(k, '')}")
out(f"[ENV] AUTHKEY_LEN={len(os.environ.get('BEAMMP_AUTH_KEY', ''))}")
if os.environ.get("FAKE_CRASH") == "1":
    out("[ERROR] crashing on purpose")
    sys.exit(3)


def console():
    for line in sys.stdin:
        cmd = line.strip()
        if cmd == "status":
            out("[STATUS] players: 0")
        elif cmd == "exit":
            out("[INFO] exit command")
            stop.set()
            return
        elif cmd:
            out(f"[CONSOLE] unknown command: {cmd}")


threading.Thread(target=console, daemon=True).start()
n = 0
while not stop.wait(0.5):
    n += 1
    if n % 4 == 0:
        out(f"[INFO] tick {n // 4}\r")
out("[INFO] stopped")
sys.exit(0)
