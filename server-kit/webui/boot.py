#!/usr/bin/env python3
"""The container's first program: runs the web UI (app.py), the image's or the newer one an update brought.

A BeamNG.Earth release's server zip carries the web UI (Panel/). app.py's updater puts it in <data>/panel and exits with
RESTART; this program then starts the newer of the two (app.py's PANEL_VERSION; the image's when equal). A panel from
the data folder that ends with an error in its first EARLY_S seconds is named in <data>/panel-failed.json, not started
again, and the image's own runs instead: a bad update never leaves the server without its page. This file and
IMAGE_KIT change only with the image (docker compose up -d --build); a panel that needs a newer image says so
(NEEDS_IMAGE) and is not used. Standard library only.
"""
import json
import os
import re
import signal
import subprocess
import sys
import time

IMAGE_KIT = 1           # this image's kit: raise it (and app.py's NEEDS_IMAGE) when a panel needs the image rebuilt
RESTART = 75            # app.py's exit code: start the panel again (an update replaced it)
EARLY_S = 20.0
DATA = os.environ.get("BNGE_DATA", "/data")
IMAGE_APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
DATA_APP = os.path.join(DATA, "panel", "app.py")
FAILED = os.path.join(DATA, "panel-failed.json")


def numbers(path):
    """(PANEL_VERSION, NEEDS_IMAGE) a panel's source names, or None."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return None
    got = [re.search(rf"^{k} = (\d+)\b", text, re.M) for k in ("PANEL_VERSION", "NEEDS_IMAGE")]
    return tuple(int(m.group(1)) for m in got) if all(got) else None


def failed_version():
    try:
        with open(FAILED, encoding="utf-8") as f:
            return int(json.load(f)["panel"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def choose():
    """(app.py to run, its panel version)."""
    image, data = numbers(IMAGE_APP) or (0, 0), numbers(DATA_APP)
    if data and data[0] > image[0] and data[1] <= IMAGE_KIT and data[0] != failed_version():
        return DATA_APP, data[0]
    return IMAGE_APP, image[0]


def main():
    child, stopping = None, False

    def stop(signum, _frame):
        nonlocal stopping
        stopping = True
        if child is not None and child.poll() is None:
            child.send_signal(signum)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    env = dict(os.environ, BNGE_IMAGE_KIT=str(IMAGE_KIT))
    while True:
        app, version = choose()
        t0 = time.monotonic()
        child = subprocess.Popen([sys.executable, app], env=env)
        if stopping:            # (a stop that came while it was being started)
            child.terminate()
        code = child.wait()
        if stopping:
            return max(code, 0)
        if code == RESTART:
            continue
        if app == DATA_APP and code != 0 and time.monotonic() - t0 < EARLY_S:
            print(f"bnge-boot: panel {version} from the update ended with {code}: the image's own is used", flush=True)
            try:
                with open(FAILED, "w", encoding="utf-8") as f:
                    json.dump({"panel": version, "code": code, "at": int(time.time())}, f)
            except OSError as e:
                print(f"bnge-boot: {FAILED}: {e}", flush=True)
                return 1
            continue
        return code if code >= 0 else 1


if __name__ == "__main__":
    sys.exit(main())
