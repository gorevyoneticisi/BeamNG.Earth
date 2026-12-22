#!/usr/bin/env python3
"""Web UI for a BeamNG.Earth BeamMP server in a container: settings, mods, log and console.

It starts and stops the server process itself (the image's bnge-entrypoint, which runs BeamMP-Server), so it needs no
Docker socket. Standard library only: the base image is Ubuntu 22.04 (Python 3.10).

Data folder layout (DATA, the HDD folder mounted at /data):
  .bnge-data            marker made by the deploy step; without it nothing is written and the server is not started
  ServerConfig.toml     BeamMP's settings (the entrypoint links it; BeamMP writes the BEAMMP_* values into it)
  store/ bake/ spool/   the BeamNG.Earth plugin's shared road plans, baked packs, share helper inbox
  mods/                 client mods BeamMP sends to players (Resources/Client links here); "x.zip.disabled" is off
  uploads/              uploads in progress (outside mods/: BeamMP warns about anything there that is not a zip)
  webui/                settings.json, auth.json
  logs/server.log       the server's output (rotated at 5 MB)
  panel/                the web UI an update brought, when newer than the image's (boot.py picks)
  bundle/               the installed BeamNG.Earth BeamMP bundle (plugin + client mod) and installed.json

Updates: the bundle comes from the GitHub releases of UPDATE_REPO (an asset BeamNG.Earth-BeamMP-Server-<version>.zip),
checked against the SHA-256 GitHub gives for it. Installing puts the plugin into the server folder (again at every
container start, as that folder is part of the container) and the client mod into mods/, then restarts the server.
The zip also carries this web UI (Panel/): a newer one (PANEL_VERSION) goes into panel/ and boot.py starts it.
"""

import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import zipfile
from collections import deque
from urllib.parse import parse_qs, urlparse

PANEL_VERSION = 2       # raise it with every change to app.py or static/: an update installs a panel only when newer
NEEDS_IMAGE = 1         # the image kit (boot.py IMAGE_KIT) this panel needs: raise both when the image must be rebuilt
RESTART = 75            # exit code: boot.py starts the panel again

DATA = os.environ.get("BNGE_DATA", "/data")
IMAGE_KIT = int(os.environ.get("BNGE_IMAGE_KIT", "0") or 0)     # (0: started without boot.py, it cannot be replaced)
PANEL_DIR = os.path.join(DATA, "panel")
HANDOVER = os.path.join(DATA, "webui", "handover.json")
PANEL_MEMBER = re.compile(r"Panel/(app\.py|static/[a-z0-9_-]+\.(?:html|js|css|svg))")
PANEL_FILE_MAX = 4 * 1024 * 1024
ROOT = os.environ.get("BNGE_ROOT", "/beammp")
WEB_PORT = int(os.environ.get("WEBUI_PORT", "8097"))
GAME_PORT = int(os.environ.get("GAME_PORT", "30312"))
SERVER_CMD = json.loads(os.environ.get("WEBUI_SERVER_CMD", '["bnge-entrypoint"]'))
BUILTIN = os.environ.get("BNGE_BUILTIN", "/beammp/builtin/beamng_earth.zip")
USE_PTY = os.name == "posix" and os.environ.get("WEBUI_NO_PTY") != "1"
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

MARKER = os.path.join(DATA, ".bnge-data")
MODS = os.path.join(DATA, "mods")
UPLOADS = os.path.join(DATA, "uploads")
WEBUI_DIR = os.path.join(DATA, "webui")
SETTINGS_FILE = os.path.join(WEBUI_DIR, "settings.json")
AUTH_FILE = os.path.join(WEBUI_DIR, "auth.json")
LOGS = os.path.join(DATA, "logs")
LOG_FILE = os.path.join(LOGS, "server.log")
PLUGIN_MAIN = os.path.join(ROOT, "Resources", "Server", "BeamNGEarth", "main.lua")
BUILTIN_NAME = "beamng_earth.zip"
DISABLED = ".disabled"
UPDATE_REPO = os.environ.get("UPDATE_REPO", "gorevyoneticisi/BeamNG.Earth")
UPDATE_API = os.environ.get("UPDATE_API", "https://api.github.com").rstrip("/")
BUNDLE_DIR = os.path.join(DATA, "bundle")
INSTALLED_FILE = os.path.join(BUNDLE_DIR, "installed.json")
ASSET_RE = re.compile(r"BeamNG\.Earth-BeamMP-Server-([0-9A-Za-z][0-9A-Za-z.\-]*)\.zip")
CHECK_TTL_S = 600
USER_AGENT = "bnge-webui (BeamNG.Earth server kit)"
CLIENT_MEMBER = "Resources/Client/beamng_earth.zip"
PLUGIN_PREFIX = "Resources/Server/BeamNGEarth/"

CHUNK_MAX = 16 * 1024 * 1024          # one upload request at most (the page sends 8 MB pieces)
UPLOAD_MAX = 8 * 1024 * 1024 * 1024   # one mod at most
LOG_ROTATE = 5 * 1024 * 1024
SESSION_S = 7 * 24 * 3600
STOP_WAIT_S = 25

WEATHERS = ("real", "real-host", "clear", "fewclouds", "cloudy", "overcast", "drizzle", "rain", "heavyrain", "storm",
            "fog", "lightsnow", "snow", "blizzard", "sleet", "freezingrain", "hail")
DEFAULTS = {
    "name": "BeamNG.Earth",
    "description": "Private BeamNG.Earth server",
    "max_players": 8,
    "max_cars": 2,
    "auth_key": "",
    "time": "real",
    "time_speed": 0,
    "weather": "real",
    "share_store_mb": 2048,
    "share_out_kbps": 1024,
    "autostart": True,
}
MOD_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()+\-]{0,150}\.zip")
PROMPT = re.compile(r"^(?:> ?)+(?=\[)")     # BeamMP's console prompt redrawn before each line
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")


# ---------------------------------------------------------------------------------------------------------------- files

def atomic_write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def data_ok():
    return os.path.isfile(MARKER)


# ------------------------------------------------------------------------------------------------------------- settings

def validate(raw, old):
    """(settings, errors) from the form's values; the AuthKey stays as it was when the form leaves it empty."""
    s = dict(old)
    errors = {}

    def text(key, limit):
        v = str(raw.get(key, s[key])).strip()
        if not v or len(v) > limit or any(c in v for c in "\r\n\t\"\\"):
            errors[key] = f"1 to {limit} characters, no quotes, backslashes or line breaks"
        else:
            s[key] = v

    def number(key, lo, hi, kind=int):
        try:
            v = kind(raw.get(key, s[key]))
            if not lo <= v <= hi:
                raise ValueError
            s[key] = v
        except (TypeError, ValueError):
            errors[key] = f"a number from {lo} to {hi}"

    text("name", 100)
    text("description", 200)
    number("max_players", 1, 64)
    number("max_cars", 1, 20)
    number("share_store_mb", 64, 200000)
    number("share_out_kbps", 64, 1000000)
    number("time_speed", 0, 3600, float)
    if isinstance(s.get("time_speed"), float) and s["time_speed"].is_integer():
        s["time_speed"] = int(s["time_speed"])
    t = str(raw.get("time", s["time"])).strip()
    if t == "real" or re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", t):
        s["time"] = t
    else:
        errors["time"] = "real, or a time like 20:30"
    w = str(raw.get("weather", s["weather"])).strip()
    if w in WEATHERS:
        s["weather"] = w
    else:
        errors["weather"] = "one of the listed values"
    k = str(raw.get("auth_key", "") or "").strip()
    if k:
        if re.fullmatch(r"[A-Za-z0-9\-]{8,100}", k):
            s["auth_key"] = k
        else:
            errors["auth_key"] = "letters, digits and dashes only (the key from keymaster.beammp.com)"
    if raw.get("clear_auth_key"):
        s["auth_key"] = ""
    if "autostart" in raw:
        s["autostart"] = bool(raw["autostart"])
    return s, errors


def load_settings():
    s = dict(DEFAULTS)
    saved = read_json(SETTINGS_FILE, {})
    if isinstance(saved, dict):
        s.update({k: v for k, v in saved.items() if k in DEFAULTS})
    return s


def save_settings(s):
    atomic_write(SETTINGS_FILE, json.dumps(s, indent=2).encode("utf-8"))


def public_settings(s):
    out = {k: v for k, v in s.items() if k != "auth_key"}
    out["auth_key_set"] = bool(s["auth_key"])
    out["auth_key_end"] = s["auth_key"][-4:] if s["auth_key"] else ""
    return out


def server_env(s):
    env = dict(os.environ)
    env.update({
        "BEAMMP_NAME": s["name"],
        "BEAMMP_DESCRIPTION": s["description"],
        "BEAMMP_MAX_PLAYERS": str(s["max_players"]),
        "BEAMMP_MAX_CARS": str(s["max_cars"]),
        "BEAMMP_AUTH_KEY": s["auth_key"],
        "BEAMMP_PORT": str(GAME_PORT),
        "BEAMMP_PRIVATE": "true",            # on no server list: friends use Direct Connect
        "BEAMMP_MAP": "/levels/beamng_earth/info.json",
        "BNGE_TIME": s["time"],
        "BNGE_TIME_SPEED": str(s["time_speed"]),
        "BNGE_WEATHER": s["weather"],
        "BNGE_LISTED": "false",              # off the BeamNG.Earth list too
        "TERM": "dumb",
    })
    for k in ("WEBUI_SERVER_CMD", "WEBUI_PORT", "WEBUI_NO_PTY"):
        env.pop(k, None)
    return env


def apply_plugin_settings(s, path=PLUGIN_MAIN):
    """The plugin settings the entrypoint does not take from the environment, set in main.lua (each its own line)."""
    try:
        with open(path, encoding="utf-8") as f:
            lua = f.read()
    except OSError:
        return False
    for key, value in (("SHARE_STORE_MB", s["share_store_mb"]), ("SHARE_OUT_KBPS", s["share_out_kbps"])):
        lua = re.sub(rf"^(G\.{key} = )\d+", rf"\g<1>{int(value)}", lua, count=1, flags=re.M)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(lua)
    return True


# ----------------------------------------------------------------------------------------------------------------- mods

def mod_file(name, enabled):
    return os.path.join(MODS, name + ("" if enabled else DISABLED))


def list_mods():
    out = []
    try:
        names = os.listdir(MODS)
    except OSError:
        return out
    for n in sorted(names, key=str.lower):
        p = os.path.join(MODS, n)
        if not os.path.isfile(p):
            continue
        if n.lower().endswith(".zip"):
            name, enabled = n, True
        elif n.lower().endswith(".zip" + DISABLED):
            name, enabled = n[:-len(DISABLED)], False
        else:
            continue
        st = os.stat(p)
        out.append({"name": name, "enabled": enabled, "size": st.st_size, "mtime": int(st.st_mtime),
                    "builtin": name == BUILTIN_NAME})
    return out


def check_mod_name(name):
    name = str(name or "")
    if name.lower().endswith(".zip"):
        name = name[:-4] + ".zip"
    if not MOD_NAME.fullmatch(name):
        return None, "Mod names may use letters, digits, spaces and . _ ( ) + - and must end in .zip"
    if name.lower() == BUILTIN_NAME:
        return None, "beamng_earth.zip is the BeamNG.Earth mod itself; it comes with the image"
    return name, None


def sync_builtin():
    """The image's BeamNG.Earth client mod copied into mods/ when it differs (a new image)."""
    if not os.path.isfile(BUILTIN):
        return "no built-in mod in the image"
    dst = os.path.join(MODS, BUILTIN_NAME)
    off = dst + DISABLED
    if os.path.exists(off):
        os.replace(off, dst)
    src_st = os.stat(BUILTIN)
    try:
        st = os.stat(dst)
        if st.st_size == src_st.st_size and int(st.st_mtime) == int(src_st.st_mtime):
            return "up to date"
    except OSError:
        pass
    tmp = dst + ".tmp"
    shutil.copyfile(BUILTIN, tmp)
    try:
        os.utime(tmp, (src_st.st_atime, src_st.st_mtime))
    except OSError:
        pass
    os.replace(tmp, dst)
    return "copied"


def zip_release_version(path):
    """The BeamNG.Earth version a client mod zip names (its release.lua), or None."""
    try:
        with zipfile.ZipFile(path) as z:
            text = z.read("lua/ge/extensions/beamngEarth/release.lua").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return None
    m = re.search(r"""return\s+['"]([^'"]+)['"]""", text)
    return m.group(1) if m else None


_served = {}


def served_version():
    """The version of the client mod BeamMP sends (mods/beamng_earth.zip), cached by its size and time."""
    p = os.path.join(MODS, BUILTIN_NAME)
    try:
        st = os.stat(p)
    except OSError:
        return None
    key = (st.st_size, int(st.st_mtime))
    if _served.get("key") != key:
        _served.update(key=key, version=zip_release_version(p))
    return _served["version"]


# -------------------------------------------------------------------------------------------------------------- bundle

def parse_version(v):
    """(major, minor, patch, release) of "1.11.4-beta.merged.2" (semver order, as the app's updates.parse)."""
    m = re.fullmatch(r"\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?\s*", str(v or ""))
    if not m:
        return None
    nums = tuple(int(g or 0) for g in m.groups()[:3])
    if not m.group(4):
        return nums + ((1, ()),)
    return nums + ((0, tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in m.group(4).split("."))),)


def newer(a, b):
    pa, pb = parse_version(a), parse_version(b)
    return pa is not None and (pb is None or pa > pb)


BUNDLE = {"ready": False, "how": "none"}


def check_bundle(path):
    """The plugin members of a bundle zip; ValueError when it is not a BeamNG.Earth BeamMP bundle."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    if CLIENT_MEMBER not in names or PLUGIN_PREFIX + "main.lua" not in names:
        raise ValueError("not a BeamNG.Earth BeamMP bundle (no client mod or plugin inside)")
    members = [n for n in names if n.startswith(PLUGIN_PREFIX) and not n.endswith("/")]
    if any(".." in n.split("/") or "\\" in n for n in members):
        raise ValueError("bad path in the bundle")
    return members


def install_plugin(path, plugin_dir=None):
    """The bundle's plugin as the server's Resources/Server/BeamNGEarth. Extracted beside it first (a bad bundle leaves
    the plugin as it was), then the folder's contents replaced, never the folder itself: in a container a folder of the
    image's own layers cannot be renamed (overlayfs: EXDEV, "Invalid cross-device link"). The links the entrypoint
    makes in it to store/, bake/ and spool/ are removed as links (their targets on the data drive stay)."""
    plugin_dir = plugin_dir or os.path.dirname(PLUGIN_MAIN)
    members = check_bundle(path)
    new = plugin_dir + ".new"
    shutil.rmtree(new, ignore_errors=True)
    with zipfile.ZipFile(path) as z:
        for n in members:
            out = os.path.join(new, *n[len(PLUGIN_PREFIX):].split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(n) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
    os.makedirs(plugin_dir, exist_ok=True)
    for name in os.listdir(plugin_dir):
        p = os.path.join(plugin_dir, name)
        if os.path.islink(p) or not os.path.isdir(p):
            os.remove(p)
        else:
            shutil.rmtree(p)
    for name in os.listdir(new):
        shutil.move(os.path.join(new, name), os.path.join(plugin_dir, name))     # (a copy where a rename is refused)
    shutil.rmtree(new, ignore_errors=True)


def install_client(path):
    """The bundle's client mod as mods/beamng_earth.zip; returns its version."""
    os.makedirs(MODS, exist_ok=True)
    tmp = os.path.join(MODS, BUILTIN_NAME + ".tmp")
    with zipfile.ZipFile(path) as z, z.open(CLIENT_MEMBER) as src, open(tmp, "wb") as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    version = zip_release_version(tmp)
    if not version:
        os.remove(tmp)
        raise ValueError("the client mod in the bundle names no version (release.lua)")
    off = os.path.join(MODS, BUILTIN_NAME + DISABLED)
    if os.path.exists(off):
        os.remove(off)
    os.replace(tmp, os.path.join(MODS, BUILTIN_NAME))
    return version


def install_panel(path):
    """The bundle's web UI into panel/ when it is newer than this one. Returns "installed", "same" (none, or not newer)
    or "image" (it needs a newer image: nothing changed). ValueError when it is no working panel."""
    with zipfile.ZipFile(path) as z:
        members = [i for i in z.infolist() if PANEL_MEMBER.fullmatch(i.filename)]
        names = {i.filename for i in members}
        if "Panel/app.py" not in names:
            return "same"
        if any(i.file_size > PANEL_FILE_MAX for i in members):
            raise ValueError("a file of the panel in the bundle is too large")
        text = z.read("Panel/app.py").decode("utf-8")
        got = [re.search(rf"^{k} = (\d+)\b", text, re.M) for k in ("PANEL_VERSION", "NEEDS_IMAGE")]
        if not all(got) or "Panel/static/index.html" not in names:
            raise ValueError("the panel in the bundle is not complete")
        if int(got[0].group(1)) <= PANEL_VERSION:
            return "same"
        if int(got[1].group(1)) > IMAGE_KIT:
            return "image"
        compile(text, "Panel/app.py", "exec")       # (SyntaxError is a ValueError's sibling: caught by the caller)
        new, old = PANEL_DIR + ".new", PANEL_DIR + ".old"
        shutil.rmtree(new, ignore_errors=True)
        for i in members:
            out = os.path.join(new, *i.filename.split("/")[1:])
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f:
                f.write(z.read(i))
    shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(PANEL_DIR):
        os.replace(PANEL_DIR, old)
    os.replace(new, PANEL_DIR)
    shutil.rmtree(old, ignore_errors=True)
    return "installed"


def bundle_needs_image(path):
    with zipfile.ZipFile(path) as z:
        m = re.search(r"^NEEDS_IMAGE = (\d+)\b", z.read("Panel/app.py").decode("utf-8"), re.M)
    return int(m.group(1)) if m else 0


def take_handover():
    """What the panel before this one left (its logins, whether the game server is to run), read once; {} for none."""
    got = read_json(HANDOVER, None)
    try:
        os.remove(HANDOVER)
    except OSError:
        pass
    return got if isinstance(got, dict) and time.time() - got.get("at", 0) < 300 else {}


def installed_bundle():
    info = read_json(INSTALLED_FILE, None)
    if isinstance(info, dict) and info.get("file") and os.path.isfile(os.path.join(BUNDLE_DIR, info["file"])):
        return info
    return None


def ensure_bundle():
    """At start: the installed bundle's plugin put back (and its client mod when mods/ lacks that version); else the
    image's built-in client mod (an image built with one). Returns what was done, or None when there is no bundle."""
    info = installed_bundle()
    if info:
        path = os.path.join(BUNDLE_DIR, info["file"])
        install_plugin(path)
        if served_version() != info.get("version"):
            install_client(path)
        BUNDLE.update(ready=True, how="bundle")
        return f"bundle {info.get('version')} installed"
    if os.path.isfile(BUILTIN):
        r = sync_builtin()
        BUNDLE.update(ready=True, how="image")
        return f"client mod from the image: {r}"
    return None


class Updater:
    """GitHub releases of UPDATE_REPO: the newest bundle, downloaded, checked and installed in the background."""

    def __init__(self):
        self.lock = threading.Lock()
        self.latest = None
        self.checked = 0.0
        self.error = None
        self.job = None
        self.on_restart = None      # main's: ends this panel with RESTART

    def _get(self, url, accept="application/vnd.github+json"):
        import urllib.request
        req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": USER_AGENT})
        return urllib.request.urlopen(req, timeout=30)

    def check(self, force=False):
        with self.lock:
            if not force and time.time() - self.checked < CHECK_TTL_S:
                return self.latest
        latest, error = None, None
        try:
            with self._get(f"{UPDATE_API}/repos/{UPDATE_REPO}/releases?per_page=20") as r:
                releases = json.loads(r.read().decode("utf-8"))
            for rel in releases if isinstance(releases, list) else []:
                if rel.get("draft"):
                    continue
                for a in rel.get("assets") or []:
                    m = ASSET_RE.fullmatch(str(a.get("name", "")))
                    if not m:
                        continue
                    cand = {"version": m.group(1), "tag": rel.get("tag_name"), "name": rel.get("name") or "",
                            "published": rel.get("published_at"), "notes": (rel.get("body") or "")[:6000],
                            "page": rel.get("html_url"), "asset": a.get("name"), "size": a.get("size"),
                            "url": a.get("browser_download_url"), "digest": a.get("digest") or ""}
                    if latest is None or newer(cand["version"], latest["version"]):
                        latest = cand
            if latest is None:
                error = f"no release of {UPDATE_REPO} has a BeamNG.Earth-BeamMP-Server zip"
        except Exception as e:      # (network, JSON: shown on the page)
            error = f"could not check {UPDATE_REPO}: {e}"
        with self.lock:
            self.latest, self.error, self.checked = latest, error, time.time()
        return latest

    def state(self):
        info = installed_bundle()
        current = info.get("version") if info else served_version()
        latest = self.latest
        return {"repo": UPDATE_REPO, "installed": info, "current": current, "latest": latest,
                "available": bool(latest and newer(latest["version"], current)), "error": self.error,
                "checked": int(self.checked), "job": dict(self.job) if self.job else None, "ready": BUNDLE["ready"],
                "panel": PANEL_VERSION, "image_old": bool(info and info.get("image_old") and not IMAGE_KIT >=
                                                          int(info.get("needs_image") or 0))}

    def busy(self):
        return bool(self.job and self.job.get("phase") not in ("done", "failed"))

    def install(self, start_after=False):
        with self.lock:
            if self.busy():
                return False
            self.job = {"phase": "checking", "done": 0, "total": 0, "error": None, "version": None}
        threading.Thread(target=self._install, args=(start_after,), daemon=True).start()
        return True

    def _install(self, start_after):
        job = self.job
        part = None
        try:
            rel = self.check(force=True)
            if not rel:
                raise ValueError(self.error or "no release found")
            job.update(version=rel["version"], total=rel.get("size") or 0, phase="downloading")
            os.makedirs(BUNDLE_DIR, exist_ok=True)
            if not ASSET_RE.fullmatch(rel["asset"]):
                raise ValueError("unexpected asset name")
            part = os.path.join(BUNDLE_DIR, rel["asset"] + ".part")
            h = hashlib.sha256()
            with self._get(rel["url"], accept="application/octet-stream") as r, open(part, "wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    job["done"] += len(chunk)
            if rel.get("size") and job["done"] != rel["size"]:
                raise ValueError(f"downloaded {job['done']} bytes, the release says {rel['size']}")
            want = rel.get("digest", "")
            if want.startswith("sha256:") and want[7:].lower() != h.hexdigest():
                raise ValueError("the download's SHA-256 does not match the one GitHub gives")
            job["phase"] = "installing"
            check_bundle(part)
            final = os.path.join(BUNDLE_DIR, rel["asset"])
            os.replace(part, final)
            part = None
            was_running = SERVER.running()
            if was_running:
                SERVER.stop("update")
            version = install_client(final)
            install_plugin(final)
            try:
                panel = install_panel(final)
            except (OSError, ValueError, SyntaxError, zipfile.BadZipFile) as e:
                panel = "same"      # (the server's own update stands; this page stays as it is)
                SERVER.note(f"the panel was not updated: {e}")
            old = installed_bundle()
            atomic_write(INSTALLED_FILE, json.dumps({
                "version": version, "tag": rel.get("tag"), "file": rel["asset"], "sha256": h.hexdigest(),
                "installed_at": int(time.time()), "page": rel.get("page"), "image_old": panel == "image",
                "needs_image": bundle_needs_image(final) if panel == "image" else 0}, indent=2).encode("utf-8"))
            if old and old.get("file") != rel["asset"]:
                try:
                    os.remove(os.path.join(BUNDLE_DIR, old["file"]))
                except OSError:
                    pass
            BUNDLE.update(ready=True, how="bundle")
            SERVER.note(f"BeamNG.Earth {version} installed from {UPDATE_REPO} ({rel.get('tag')})")
            s = load_settings()
            start = bool(was_running or (start_after and s["autostart"] and s["auth_key"]))
            if panel == "installed" and self.on_restart:
                job["phase"] = "restarting the panel"
                SERVER.note("the panel was updated too: it starts again")
                self.on_restart(start)
                return
            job["phase"] = "done"
            if start:
                SERVER.start(s, "start after update")
        except Exception as e:      # (shown on the page; nothing installed is half changed: files are swapped last)
            job.update(phase="failed", error=str(e))
            SERVER.note(f"update failed: {e}")
            if part and os.path.exists(part):
                try:
                    os.remove(part)
                except OSError:
                    pass


UPDATER = Updater()


def clean_uploads(max_age_s=86400):
    try:
        for n in os.listdir(UPLOADS):
            p = os.path.join(UPLOADS, n)
            if os.path.isfile(p) and time.time() - os.path.getmtime(p) > max_age_s:
                os.remove(p)
    except OSError:
        pass


# --------------------------------------------------------------------------------------------------------------- server

class Server:
    """The BeamMP server process: started, stopped, restarted after a crash, its output kept for the page."""

    def __init__(self):
        self.lock = threading.RLock()
        self.cond = threading.Condition()
        self.proc = None
        self.master = None
        self.want = False
        self.started_at = None
        self.last_exit = None
        self.crashed = False
        self.crash_times = deque(maxlen=5)
        self.applied = None
        self.lines = deque(maxlen=4000)
        self.seq = 0
        self.partial = ""

    # output ------------------------------------------------------------------------------------------------------
    def note(self, text):
        self._add_line(f"[webui] {text}")

    def _add_line(self, line):
        try:
            print(line, flush=True)      # docker logs shows it too
        except (OSError, ValueError):
            pass
        with self.cond:
            self.seq += 1
            self.lines.append((self.seq, line))
            self.cond.notify_all()
        try:
            if os.path.isfile(LOG_FILE) and os.path.getsize(LOG_FILE) > LOG_ROTATE:
                os.replace(LOG_FILE, LOG_FILE + ".1")
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
        except OSError:
            pass

    def _feed(self, data):
        text = self.partial + ANSI.sub("", data.decode("utf-8", "replace"))
        parts = text.split("\n")
        self.partial = parts.pop()
        for p in parts:
            p = p.rstrip("\r")
            if "\r" in p:
                p = p.rsplit("\r", 1)[-1] or p.replace("\r", "")
            p = PROMPT.sub("", p.rstrip())
            if p and p not in (">", "> "):
                self._add_line(p)

    def _read(self, proc, fd=None, stream=None):
        while True:
            try:
                data = os.read(fd, 4096) if fd is not None else stream.read1(4096)
            except OSError:
                break
            if not data:
                break
            self._feed(data)
        if self.partial.strip():
            self._add_line(self.partial.strip())
        self.partial = ""
        code = proc.wait()
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        for f in (proc.stdin, proc.stdout):
            if f is not None:
                try:
                    f.close()
                except OSError:
                    pass
        self._exited(proc, code)

    def since(self, after, wait_s=0.0):
        end = time.time() + wait_s
        with self.cond:
            while self.seq <= after and time.time() < end:
                self.cond.wait(max(0.05, end - time.time()))
            return self.seq, [list(x) for x in self.lines if x[0] > after]

    # control -----------------------------------------------------------------------------------------------------
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def snapshot(self, settings):
        mods = tuple((m["name"], m["enabled"], m["size"], m["mtime"]) for m in list_mods())
        return json.dumps(settings, sort_keys=True), mods

    def start(self, settings, reason="start"):
        with self.lock:
            if self.running():
                return "already running"
            if not settings["auth_key"]:
                self.note("not started: set the BeamMP AuthKey in Settings first")
                return "no AuthKey"
            if not BUNDLE["ready"]:
                self.note("not started: no BeamNG.Earth bundle is installed yet (see the Updates tab)")
                return "no bundle"
            self.want = True
            self.crashed = False
            apply_plugin_settings(settings)
            env = server_env(settings)
            self.note(f"{reason}: {' '.join(SERVER_CMD)} (game port {GAME_PORT})")
            if USE_PTY:
                import fcntl
                import pty
                import struct
                import termios
                master, slave = pty.openpty()
                try:
                    attrs = termios.tcgetattr(slave)
                    attrs[3] &= ~termios.ECHO          # our commands are logged once, as "> cmd"
                    termios.tcsetattr(slave, termios.TCSANOW, attrs)
                    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 200, 0, 0))
                except (OSError, termios.error):
                    pass
                proc = subprocess.Popen(SERVER_CMD, stdin=slave, stdout=slave, stderr=slave, env=env, cwd=ROOT,
                                        start_new_session=True, close_fds=True)
                os.close(slave)
                self.master = master
                threading.Thread(target=self._read, args=(proc,), kwargs={"fd": master}, daemon=True).start()
            else:
                kw = {"start_new_session": True} if os.name == "posix" else \
                     {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
                proc = subprocess.Popen(SERVER_CMD, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, env=env, cwd=ROOT if os.path.isdir(ROOT) else None,
                                        **kw)
                self.master = None
                threading.Thread(target=self._read, args=(proc,), kwargs={"stream": proc.stdout},
                                 daemon=True).start()
            self.proc = proc
            self.started_at = time.time()
            self.applied = self.snapshot(settings)
            return "started"

    def _signal(self, proc, sig):
        try:
            if os.name == "posix":
                os.killpg(proc.pid, sig)
            elif sig == signal.SIGINT:
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                proc.kill()
        except (OSError, ValueError):
            pass

    def stop(self, reason="stop"):
        with self.lock:
            self.want = False
            proc = self.proc
            if proc is None or proc.poll() is not None:
                return "not running"
            self.note(f"{reason}: stopping the server")
            self._signal(proc, signal.SIGINT)
            try:
                proc.wait(STOP_WAIT_S)
            except subprocess.TimeoutExpired:
                self.note("the server did not stop in time; killing it")
                self._signal(proc, signal.SIGKILL if os.name == "posix" else signal.SIGTERM)
                proc.wait(10)
            return "stopped"

    def restart(self, settings):
        self.stop("restart")
        time.sleep(1)
        return self.start(settings, "restart")

    def send(self, cmd):
        with self.lock:
            if not self.running():
                return False
            self._add_line(f"> {cmd}")
            data = cmd.encode("utf-8")
            if self.master is not None:
                os.write(self.master, data + b"\r")
            else:
                self.proc.stdin.write(data + b"\n")
                self.proc.stdin.flush()
            return True

    def _exited(self, proc, code):
        with self.lock:
            if proc is not self.proc:
                return
            self.last_exit = {"code": code, "at": int(time.time())}
            self.master = None
            if not self.want:
                self.note(f"server stopped (exit code {code})")
                return
            self.crash_times.append(time.time())
            recent = [t for t in self.crash_times if time.time() - t < 300]
            if len(recent) >= 5:
                self.want = False
                self.crashed = True
                self.note(f"server exited with code {code}; 5 exits in 5 minutes, not restarting again. "
                          "Read the log above, fix the cause, then press Start.")
                return
            self.note(f"server exited unexpectedly (exit code {code}); restarting in 5 s")
        threading.Timer(5.0, self._revive).start()

    def _revive(self):
        with self.lock:
            if self.want and not self.running():
                self.start(load_settings(), "restart after exit")

    def status(self, settings):
        running = self.running()
        need = running and self.applied is not None and self.applied != self.snapshot(settings)
        return {"running": running, "pid": self.proc.pid if running else None,
                "uptime_s": int(time.time() - self.started_at) if running and self.started_at else 0,
                "want": self.want, "crashed": self.crashed, "last_exit": self.last_exit,
                "restart_needed": bool(need)}


SERVER = Server()
SETTINGS_LOCK = threading.Lock()


# ----------------------------------------------------------------------------------------------------------------- auth

class Auth:
    def __init__(self):
        self.sessions = {}
        self.fails = {}
        self.lock = threading.Lock()

    @staticmethod
    def _hash(password, salt, iterations):
        return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)

    def configured(self):
        return os.path.isfile(AUTH_FILE)

    def set_password(self, password):
        salt = secrets.token_bytes(16)
        it = 240000
        atomic_write(AUTH_FILE, json.dumps({"salt": salt.hex(), "hash": self._hash(password, salt, it).hex(),
                                            "iterations": it}).encode("utf-8"))
        with self.lock:
            self.sessions.clear()

    def check_password(self, password):
        a = read_json(AUTH_FILE, None)
        if not isinstance(a, dict):
            return False
        try:
            want = bytes.fromhex(a["hash"])
            got = self._hash(password, bytes.fromhex(a["salt"]), int(a["iterations"]))
        except (KeyError, ValueError, TypeError):
            return False
        return hmac.compare_digest(want, got)

    def blocked(self, ip):
        with self.lock:
            recent = [t for t in self.fails.get(ip, []) if time.time() - t < 600]
            self.fails[ip] = recent
            return len(recent) >= 8

    def failed(self, ip):
        with self.lock:
            self.fails.setdefault(ip, []).append(time.time())

    def new_session(self):
        sid = secrets.token_urlsafe(32)
        with self.lock:
            now = time.time()
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            self.sessions[sid] = now + SESSION_S
        return sid

    def valid(self, sid):
        with self.lock:
            return bool(sid) and self.sessions.get(sid, 0) > time.time()

    def end(self, sid):
        with self.lock:
            self.sessions.pop(sid, None)


AUTH = Auth()


# ----------------------------------------------------------------------------------------------------------------- http

NO_DATA_PAGE = (b"<!DOCTYPE html><meta charset='utf-8'><title>BeamNG.Earth server</title>"
                b"<body style='font-family:sans-serif;background:#16181d;color:#ddd;padding:2em'>"
                b"<h2>The data folder is not ready</h2><p>The marker file <code>.bnge-data</code> is missing from the "
                b"folder mounted at /data. Usually the HDD (/mnt/sdd2) was not mounted when the container started. "
                b"Mount it, check the folder, then restart the container. Nothing was written and the game server "
                b"was not started.</p></body>")

STATIC_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "bnge-webui"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # helpers -----------------------------------------------------------------------------------------------------
    def _headers(self, code, ctype, length, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()

    def json(self, obj, code=200, extra=()):
        body = json.dumps(obj).encode("utf-8")
        self._headers(code, "application/json", len(body), extra)
        self.wfile.write(body)

    def error(self, code, message):
        self.json({"error": message}, code)

    def sid(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "bnge_sid":
                return v
        return ""

    def authed(self):
        return AUTH.valid(self.sid())

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1024 * 1024:
            raise ValueError("too large")
        raw = self.rfile.read(n) if n else b"{}"
        obj = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(obj, dict):
            raise ValueError("not an object")
        return obj

    def drain(self):
        n = int(self.headers.get("Content-Length") or 0)
        while n > 0:
            got = self.rfile.read(min(n, 1 << 20))
            if not got:
                break
            n -= len(got)

    def client_ip(self):
        return self.client_address[0]

    # GET ---------------------------------------------------------------------------------------------------------
    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        if not data_ok():
            self._headers(503, "text/html; charset=utf-8", len(NO_DATA_PAGE))
            self.wfile.write(NO_DATA_PAGE)
            return
        if path in ("/", "/index.html"):
            return self.static("index.html")
        if path.startswith("/static/"):
            return self.static(path[len("/static/"):])
        if path == "/api/session":
            return self.json({"logged_in": self.authed(), "setup_needed": not AUTH.configured()})
        if not path.startswith("/api/"):
            return self.error(404, "not found")
        if not self.authed():
            return self.error(401, "log in first")
        q = parse_qs(url.query)
        if path == "/api/status":
            s = load_settings()
            st = SERVER.status(s)
            du = shutil.disk_usage(DATA)
            up = UPDATER.state()
            st.update({"version": served_version(), "game_port": GAME_PORT, "auth_key_set": bool(s["auth_key"]),
                       "disk_free": du.free, "disk_total": du.total, "bundle_ready": BUNDLE["ready"],
                       "update_available": up["available"], "latest_version": (up["latest"] or {}).get("version"),
                       "update_busy": UPDATER.busy()})
            return self.json(st)
        if path == "/api/settings":
            return self.json({"settings": public_settings(load_settings()), "weathers": WEATHERS})
        if path == "/api/mods":
            return self.json({"mods": list_mods()})
        if path == "/api/updates":
            if q.get("refresh", ["0"])[0] == "1":
                UPDATER.check(force=True)
            return self.json(UPDATER.state())
        if path == "/api/log":
            try:
                after = int(q.get("after", ["0"])[0])
                wait_s = min(20.0, float(q.get("wait", ["0"])[0]))
            except ValueError:
                return self.error(400, "bad query")
            seq, lines = SERVER.since(after, wait_s)
            return self.json({"seq": seq, "lines": lines[-1500:]})
        return self.error(404, "not found")

    def static(self, name):
        if not re.fullmatch(r"[a-z0-9_-]+\.(html|js|css|svg)", name):
            return self.error(404, "not found")
        p = os.path.join(STATIC, name)
        try:
            with open(p, "rb") as f:
                body = f.read()
        except OSError:
            return self.error(404, "not found")
        self._headers(200, STATIC_TYPES[os.path.splitext(name)[1]], len(body))
        self.wfile.write(body)

    # POST --------------------------------------------------------------------------------------------------------
    def do_POST(self):
        url = urlparse(self.path)
        path = url.path
        if not data_ok():
            self.drain()
            return self.error(503, "the data folder is not ready (marker missing)")
        if self.headers.get("X-BNGE") != "1":      # cross-site forms cannot set it: a CSRF guard
            self.drain()
            return self.error(403, "missing request header")
        if path == "/api/upload":
            if not self.authed():
                self.drain()
                return self.error(401, "log in first")
            return self.upload(parse_qs(url.query))
        try:
            body = self.body_json()
        except (ValueError, UnicodeDecodeError):
            return self.error(400, "bad request body")
        if path == "/api/setup":
            if AUTH.configured():
                return self.error(409, "a password is already set")
            pw = str(body.get("password", ""))
            if len(pw) < 8:
                return self.error(400, "use at least 8 characters")
            AUTH.set_password(pw)
            sid = AUTH.new_session()
            return self.json({"ok": True}, extra=[("Set-Cookie", self.cookie(sid))])
        if path == "/api/login":
            ip = self.client_ip()
            if AUTH.blocked(ip):
                return self.error(429, "too many wrong passwords; wait 10 minutes")
            if not AUTH.check_password(str(body.get("password", ""))):
                AUTH.failed(ip)
                time.sleep(1)
                return self.error(403, "wrong password")
            sid = AUTH.new_session()
            return self.json({"ok": True}, extra=[("Set-Cookie", self.cookie(sid))])
        if not self.authed():
            return self.error(401, "log in first")
        if path == "/api/logout":
            AUTH.end(self.sid())
            return self.json({"ok": True}, extra=[("Set-Cookie", "bnge_sid=; Path=/; Max-Age=0; HttpOnly; "
                                                                 "SameSite=Strict")])
        if path == "/api/password":
            if not AUTH.check_password(str(body.get("old", ""))):
                return self.error(403, "the current password is wrong")
            new = str(body.get("new", ""))
            if len(new) < 8:
                return self.error(400, "use at least 8 characters")
            AUTH.set_password(new)
            sid = AUTH.new_session()
            return self.json({"ok": True}, extra=[("Set-Cookie", self.cookie(sid))])
        if path == "/api/settings":
            with SETTINGS_LOCK:
                s, errors = validate(body, load_settings())
                if errors:
                    return self.json({"errors": errors}, 400)
                save_settings(s)
            return self.json({"ok": True, "settings": public_settings(s)})
        if path in ("/api/start", "/api/stop", "/api/restart"):
            s = load_settings()
            if path == "/api/start":
                result = SERVER.start(s)
            elif path == "/api/stop":
                result = SERVER.stop()
            else:
                result = SERVER.restart(s)
            return self.json({"result": result})
        if path == "/api/updates/install":
            if not UPDATER.install(start_after=True):
                return self.error(409, "an update is already running")
            return self.json({"ok": True})
        if path == "/api/console":
            cmd = str(body.get("cmd", "")).strip()
            if not cmd or len(cmd) > 500 or any(ord(c) < 32 for c in cmd):
                return self.error(400, "one line of up to 500 characters")
            if not SERVER.send(cmd):
                return self.error(409, "the server is not running")
            return self.json({"ok": True})
        if path in ("/api/mods/toggle", "/api/mods/delete"):
            name, err = check_mod_name(body.get("name"))
            if err:
                return self.error(400, err)
            on, off = mod_file(name, True), mod_file(name, False)
            if path == "/api/mods/delete":
                for p in (on, off):
                    if os.path.exists(p):
                        os.remove(p)
                        return self.json({"ok": True})
                return self.error(404, "no such mod")
            enable = bool(body.get("enabled"))
            src, dst = (off, on) if enable else (on, off)
            if not os.path.exists(src):
                return self.error(404, "no such mod, or it is already " + ("on" if enable else "off"))
            os.replace(src, dst)
            return self.json({"ok": True})
        return self.error(404, "not found")

    def cookie(self, sid):
        return f"bnge_sid={sid}; Path=/; Max-Age={SESSION_S}; HttpOnly; SameSite=Strict"

    def upload(self, q):
        """One piece of a mod: ?name=x.zip&offset=N&total=T (&replace=1), the body the bytes from N on."""
        n = int(self.headers.get("Content-Length") or 0)
        name, err = check_mod_name(q.get("name", [""])[0])
        try:
            offset = int(q.get("offset", ["-1"])[0])
            total = int(q.get("total", ["-1"])[0])
        except ValueError:
            offset = total = -1
        if err or not 0 <= offset <= total or not 0 < total <= UPLOAD_MAX or n > CHUNK_MAX or offset + n > total:
            self.drain()
            return self.error(400, err or "bad upload piece")
        if offset == 0 and q.get("replace", ["0"])[0] != "1":
            if os.path.exists(mod_file(name, True)) or os.path.exists(mod_file(name, False)):
                self.drain()
                return self.error(409, f"{name} is already there")
        os.makedirs(UPLOADS, exist_ok=True)
        part = os.path.join(UPLOADS, name + ".part")
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if offset != 0 and have != offset:
            self.drain()
            return self.json({"error": "the upload is out of step", "have": have}, 409)
        free = shutil.disk_usage(DATA).free
        if total - offset > free - 512 * 1024 * 1024:
            self.drain()
            return self.error(507, "not enough free space on the data drive")
        with open(part, "wb" if offset == 0 else "ab") as f:
            left = n
            while left > 0:
                got = self.rfile.read(min(left, 1 << 20))
                if not got:
                    break
                f.write(got)
                left -= len(got)
        have = os.path.getsize(part)
        if have < total:
            return self.json({"have": have})
        if have > total:
            os.remove(part)
            return self.error(400, "more bytes than announced; upload again")
        try:
            with zipfile.ZipFile(part) as z:
                z.namelist()
        except (zipfile.BadZipFile, OSError):
            os.remove(part)
            return self.error(400, f"{name} is not a valid zip file")
        dst = mod_file(name, True)
        os.replace(part, dst)
        off = mod_file(name, False)
        if os.path.exists(off):
            os.remove(off)
        SERVER.note(f"mod uploaded: {name} ({have / 1e6:.1f} MB); restart the server to send it to players")
        return self.json({"have": have, "done": True})


class HTTPServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


# ----------------------------------------------------------------------------------------------------------------- main

def main():
    httpd = HTTPServer(("0.0.0.0", WEB_PORT), Handler)
    code = [0]

    def restart(start):
        with AUTH.lock:
            sessions = dict(AUTH.sessions)
        os.makedirs(WEBUI_DIR, exist_ok=True)
        fd = os.open(HANDOVER, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"at": time.time(), "start": start, "sessions": sessions}, f)
        code[0] = RESTART
        httpd.shutdown()

    if IMAGE_KIT:
        UPDATER.on_restart = restart
    print(f"bnge-webui: http://0.0.0.0:{WEB_PORT}/ (game port {GAME_PORT}, data {DATA})", flush=True)
    if not data_ok():
        print(f"bnge-webui: {MARKER} is missing: the data folder is not the HDD folder (not mounted?). "
              "Nothing is written and the game server is not started.", flush=True)
    else:
        for d in (MODS, UPLOADS, WEBUI_DIR, LOGS):
            os.makedirs(d, exist_ok=True)
        clean_uploads()
        before = take_handover()
        if isinstance(before.get("sessions"), dict):
            AUTH.sessions = {str(k): float(v) for k, v in before["sessions"].items() if isinstance(v, (int, float))}
        try:
            os.rmdir(os.path.join(MODS, ".uploads"))     # (the first version kept uploads there)
        except OSError:
            pass
        try:
            done = ensure_bundle()
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            done = None
            SERVER.note(f"could not install the BeamNG.Earth bundle: {e}")
        s = load_settings()
        if done:
            SERVER.note(f"BeamNG.Earth: {done} (client mod version {served_version()})")
            UPDATER.check()
        else:
            SERVER.note(f"no BeamNG.Earth bundle yet: downloading the newest from {UPDATE_REPO}")
            UPDATER.install(start_after=True)
        if before.get("start", s["autostart"]) and done:
            if s["auth_key"]:
                SERVER.start(s, "start after update" if before else "autostart")
            else:
                SERVER.note("open this page, set a password and the BeamMP AuthKey in Settings, then press Start")

    def shutdown(signum, frame):
        def go():
            SERVER.stop("container stop")
            httpd.shutdown()
        threading.Thread(target=go, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    try:
        httpd.serve_forever(poll_interval=0.5)
    finally:
        httpd.server_close()
    return code[0]


if __name__ == "__main__":
    sys.exit(main())
