"""End-to-end test of webui/app.py with tests/fake_server.py in place of BeamMP (runs on Windows or Linux).

  python tests/test_webui.py

Starts the web app on a free port with a temporary data folder, then does what the page does: set a password, log in,
save settings, start / console / restart / stop the server, upload a mod in pieces, turn it off and on, delete it,
and checks the guards (no session, no CSRF header, bad names, the built-in mod, the missing data marker).
"""

import http.cookiejar
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
APP = os.path.join(KIT, "webui", "app.py")
FAKE = os.path.join(HERE, "fake_server.py")
MAIN_LUA = "G.LISTED = true\nG.SHARE_STORE_MB = 2048     -- the store's size\nG.SHARE_OUT_KBPS = 1024     -- KB/s\n"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def zip_bytes(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return b.getvalue()


class Client:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, path, data=None, raw=None, header=True, ctype="application/json"):
        body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
        req = urllib.request.Request(self.base + path, data=body, method="POST" if body is not None else "GET")
        if body is not None:
            req.add_header("Content-Type", ctype)
        if header:
            req.add_header("X-BNGE", "1")
        try:
            with self.opener.open(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            text = e.read()
            try:
                return e.code, json.loads(text or b"{}")
            except ValueError:
                return e.code, {"raw": text.decode("utf-8", "replace")}


class WebUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="bnge-webui-test-")
        cls.data = os.path.join(cls.tmp, "data")
        cls.root = os.path.join(cls.tmp, "beammp")
        os.makedirs(cls.data)
        open(os.path.join(cls.data, ".bnge-data"), "w").close()
        plugin = os.path.join(cls.root, "Resources", "Server", "BeamNGEarth")
        os.makedirs(plugin)
        with open(os.path.join(plugin, "main.lua"), "w", newline="\n") as f:
            f.write(MAIN_LUA)
        cls.builtin = os.path.join(cls.tmp, "builtin.zip")
        with open(cls.builtin, "wb") as f:
            f.write(zip_bytes({"lua/ge/extensions/beamngEarth/release.lua": "return '1.11.4-beta.merged.1'\n",
                               "levels/beamng_earth/info.json": "{}"}))
        cls.port = free_port()
        env = dict(os.environ, BNGE_DATA=cls.data, BNGE_ROOT=cls.root, BNGE_BUILTIN=cls.builtin,
                   WEBUI_PORT=str(cls.port), GAME_PORT="30312", WEBUI_NO_PTY="1",
                   WEBUI_SERVER_CMD=json.dumps([sys.executable, "-u", FAKE]), PYTHONUNBUFFERED="1")
        cls.proc = subprocess.Popen([sys.executable, APP], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        cls.base = f"http://127.0.0.1:{cls.port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(cls.base + "/api/session", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("the web app did not start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls.proc.stdout.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def wait_log(self, c, text, timeout=15):
        end = time.time() + timeout
        seq = 0
        seen = []
        while time.time() < end:
            st, r = c.call(f"/api/log?after={seq}&wait=2")
            self.assertEqual(st, 200)
            seq = r["seq"]
            seen += [l[1] for l in r["lines"]]
            if any(text in l for l in seen):
                return seen
        self.fail(f"{text!r} not in the log: {seen[-20:]}")

    def wait_state(self, c, running, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            st, s = c.call("/api/status")
            if s.get("running") == running:
                return s
            time.sleep(0.2)
        self.fail(f"server running != {running}: {s}")

    def test_all(self):
        c = Client(self.base)
        # the page and the guards before a password exists
        st, r = c.call("/api/session")
        self.assertEqual((st, r["setup_needed"], r["logged_in"]), (200, True, False))
        self.assertEqual(c.call("/api/status")[0], 401)
        self.assertEqual(c.call("/api/setup", {"password": "short"})[0], 400)
        self.assertEqual(c.call("/api/setup", {"password": "correct horse"}, header=False)[0], 403)
        st, r = c.call("/api/setup", {"password": "correct horse"})
        self.assertEqual(st, 200, r)
        self.assertEqual(c.call("/api/setup", {"password": "another one"})[0], 409)
        with urllib.request.urlopen(self.base + "/") as page:
            self.assertIn(b"BeamNG.Earth server", page.read())
            self.assertIn("default-src 'self'", page.headers["Content-Security-Policy"])

        # a second client: wrong password, then right
        d = Client(self.base)
        self.assertEqual(d.call("/api/login", {"password": "wrong password"})[0], 403)
        self.assertEqual(d.call("/api/login", {"password": "correct horse"})[0], 200)
        self.assertEqual(d.call("/api/status")[0], 200)

        # built-in mod copied, version read
        st, s = c.call("/api/status")
        self.assertEqual(s["version"], "1.11.4-beta.merged.1")
        self.assertFalse(s["auth_key_set"])
        st, r = c.call("/api/mods")
        self.assertEqual([(m["name"], m["builtin"]) for m in r["mods"]], [("beamng_earth.zip", True)])

        # no AuthKey: no start
        self.assertEqual(c.call("/api/start", {})[1]["result"], "no AuthKey")

        # settings: errors, then a good save; the key is never sent back
        st, r = c.call("/api/settings", {"name": 'bad "name"', "max_players": 500, "time": "25:00",
                                         "weather": "sunny", "auth_key": "no spaces allowed"})
        self.assertEqual(st, 400)
        self.assertEqual(set(r["errors"]), {"name", "max_players", "time", "weather", "auth_key"})
        st, r = c.call("/api/settings", {"name": "Friends", "description": "Private BeamNG.Earth server",
                                         "max_players": 6, "max_cars": 3, "auth_key": "abcd-1234-efgh-5678",
                                         "time": "20:30", "time_speed": "1", "weather": "rain",
                                         "share_store_mb": 4096, "share_out_kbps": 2048, "autostart": True})
        self.assertEqual(st, 200, r)
        st, r = c.call("/api/settings")
        self.assertNotIn("auth_key", r["settings"])
        self.assertEqual((r["settings"]["auth_key_set"], r["settings"]["auth_key_end"]), (True, "5678"))
        self.assertEqual(r["settings"]["time_speed"], 1)
        # an empty key keeps the saved one
        c.call("/api/settings", {"name": "Friends", "auth_key": ""})
        self.assertTrue(c.call("/api/settings")[1]["settings"]["auth_key_set"])

        # start: the environment the server gets, main.lua's share settings
        self.assertEqual(c.call("/api/start", {})[1]["result"], "started")
        seen = self.wait_log(c, "[ENV] AUTHKEY_LEN=")
        for want in ("BEAMMP_NAME=Friends", "BEAMMP_PORT=30312", "BEAMMP_PRIVATE=true", "BEAMMP_MAX_PLAYERS=6",
                     "BEAMMP_MAX_CARS=3", "BNGE_TIME=20:30", "BNGE_WEATHER=rain", "AUTHKEY_LEN=19"):
            self.assertTrue(any(want in l for l in seen), want)
        self.assertTrue(any(l == "[INFO] fake BeamMP-Server starting" for l in seen), "colour codes not stripped")
        with open(os.path.join(self.root, "Resources", "Server", "BeamNGEarth", "main.lua")) as f:
            lua = f.read()
        self.assertIn("G.SHARE_STORE_MB = 4096     -- the store's size", lua)
        self.assertIn("G.SHARE_OUT_KBPS = 2048     -- KB/s", lua)
        self.assertFalse(self.wait_state(c, True)["restart_needed"])

        # console
        self.assertEqual(c.call("/api/console", {"cmd": "status"})[0], 200)
        self.wait_log(c, "[STATUS] players: 0")
        self.assertEqual(c.call("/api/console", {"cmd": "a\nb"})[0], 400)

        # upload a mod in three pieces
        mod = zip_bytes({"vehicles/x/a.txt": os.urandom(40000), "vehicles/x/b.txt": os.urandom(40000)})
        n = len(mod)
        cuts = [0, n // 3, 2 * n // 3, n]
        for a, b in zip(cuts, cuts[1:]):
            st, r = c.call(f"/api/upload?name=My%20Car%20(v2).zip&offset={a}&total={n}", raw=mod[a:b],
                           ctype="application/octet-stream")
            self.assertEqual(st, 200, r)
        self.assertTrue(r.get("done"))
        self.assertTrue(self.wait_state(c, True)["restart_needed"])
        with open(os.path.join(self.data, "mods", "My Car (v2).zip"), "rb") as f:
            self.assertEqual(f.read(), mod)
        # the same name again: refused unless replace=1; a piece out of step tells where the upload is
        self.assertEqual(c.call(f"/api/upload?name=My%20Car%20(v2).zip&offset=0&total={n}", raw=mod[:10],
                                ctype="application/octet-stream")[0], 409)
        st, r = c.call(f"/api/upload?name=other.zip&offset=0&total={n}", raw=mod[:100],
                       ctype="application/octet-stream")
        self.assertEqual((st, r["have"]), (200, 100))
        st, r = c.call(f"/api/upload?name=other.zip&offset=500&total={n}", raw=mod[500:600],
                       ctype="application/octet-stream")
        self.assertEqual((st, r.get("have")), (409, 100))
        # not a zip
        st, r = c.call("/api/upload?name=junk.zip&offset=0&total=5", raw=b"hello", ctype="application/octet-stream")
        self.assertEqual(st, 400)
        self.assertFalse(os.path.exists(os.path.join(self.data, "mods", "junk.zip")))
        # bad names and the built-in mod
        for bad in ("..%2Fx.zip", "a%2Fb.zip", "x.txt", "beamng_earth.zip", ".hidden.zip", "a:b.zip"):
            st, r = c.call(f"/api/upload?name={bad}&offset=0&total=5", raw=b"hello", ctype="application/octet-stream")
            self.assertEqual(st, 400, bad)
        self.assertEqual(c.call("/api/mods/delete", {"name": "beamng_earth.zip"})[0], 400)
        # no session, no header
        anon = Client(self.base)
        self.assertEqual(anon.call("/api/upload?name=a.zip&offset=0&total=5", raw=b"hello",
                                   ctype="application/octet-stream")[0], 401)
        self.assertEqual(c.call("/api/upload?name=a.zip&offset=0&total=5", raw=b"hello", header=False,
                                ctype="application/octet-stream")[0], 403)

        # turn off, on, delete
        self.assertEqual(c.call("/api/mods/toggle", {"name": "My Car (v2).zip", "enabled": False})[0], 200)
        self.assertTrue(os.path.exists(os.path.join(self.data, "mods", "My Car (v2).zip.disabled")))
        mods = {m["name"]: m["enabled"] for m in c.call("/api/mods")[1]["mods"]}
        self.assertEqual(mods["My Car (v2).zip"], False)
        self.assertEqual(c.call("/api/mods/toggle", {"name": "My Car (v2).zip", "enabled": True})[0], 200)
        self.assertEqual(c.call("/api/mods/delete", {"name": "My Car (v2).zip"})[0], 200)
        self.assertEqual(c.call("/api/mods/delete", {"name": "My Car (v2).zip"})[0], 404)

        # restart, then stop
        self.assertEqual(c.call("/api/restart", {})[1]["result"], "started")
        self.assertFalse(self.wait_state(c, True)["restart_needed"])
        self.assertEqual(c.call("/api/stop", {})[1]["result"], "stopped")
        self.wait_state(c, False)
        self.wait_log(c, "server stopped")
        self.assertEqual(c.call("/api/console", {"cmd": "status"})[0], 409)

        # password change ends other sessions
        self.assertEqual(c.call("/api/password", {"old": "wrong", "new": "a new password"})[0], 403)
        self.assertEqual(c.call("/api/password", {"old": "correct horse", "new": "a new password"})[0], 200)
        self.assertEqual(d.call("/api/status")[0], 401)
        self.assertEqual(c.call("/api/status")[0], 200)
        self.assertEqual(c.call("/api/logout", {})[0], 200)
        self.assertEqual(c.call("/api/status")[0], 401)

        # settings file on disk does not hold anything but the settings
        with open(os.path.join(self.data, "webui", "settings.json")) as f:
            self.assertEqual(json.load(f)["share_store_mb"], 4096)


class CrashTest(unittest.TestCase):
    """A server that keeps exiting is restarted, then given up after 5 exits in 5 minutes."""

    def test_crash_loop(self):
        import importlib.util
        tmp = tempfile.mkdtemp(prefix="bnge-webui-crash-")
        try:
            os.environ.update(BNGE_DATA=tmp, BNGE_ROOT=tmp, WEBUI_NO_PTY="1", FAKE_CRASH="1",
                              WEBUI_SERVER_CMD=json.dumps([sys.executable, "-u", FAKE]))
            spec = importlib.util.spec_from_file_location("bnge_app_crash", APP)
            app = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(app)
            os.makedirs(app.LOGS, exist_ok=True)
            srv = app.Server()
            app.threading.Timer = lambda delay, fn: type("T", (), {"start": lambda self: fn()})()   # no 5 s waits
            s = dict(app.DEFAULTS, auth_key="abcd-1234")
            app.load_settings = lambda: s
            app.BUNDLE["ready"] = True
            srv.start(s)
            end = time.time() + 30
            while time.time() < end and not srv.crashed:
                time.sleep(0.1)
            self.assertTrue(srv.crashed)
            self.assertFalse(srv.want)
            self.assertEqual(srv.last_exit["code"], 3)
        finally:
            for k in ("FAKE_CRASH", "WEBUI_SERVER_CMD", "BNGE_DATA", "BNGE_ROOT", "WEBUI_NO_PTY"):
                os.environ.pop(k, None)
            shutil.rmtree(tmp, ignore_errors=True)


def make_bundle(version, plugin, panel=None):
    """A BeamNG.Earth BeamMP bundle as tools/package.py --beammp makes it (the parts the web UI reads)."""
    client = zip_bytes({"lua/ge/extensions/beamngEarth/release.lua": f"return {version!r}\n",
                        "levels/beamng_earth/info.json": "{}"})
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("Resources/Client/beamng_earth.zip", client)
        z.writestr("Resources/Server/BeamNGEarth/main.lua", plugin)
        z.writestr("BeamNG.Earth-README.md", "readme")
        for name, text in (panel or {}).items():
            z.writestr(name, text)
    return b.getvalue()


def make_panel(version, needs=1, head=""):
    """This kit's web UI as a release's zip carries it, with another version (and head: code run first)."""
    import re
    out = {}
    for rel in ("app.py", "static/index.html", "static/app.js", "static/style.css"):
        with open(os.path.join(KIT, "webui", *rel.split("/")), encoding="utf-8") as f:
            out["Panel/" + rel] = f.read()
    t = re.sub(r"(?m)^PANEL_VERSION = \d+", f"PANEL_VERSION = {version}", out["Panel/app.py"])
    t = re.sub(r"(?m)^NEEDS_IMAGE = \d+", f"NEEDS_IMAGE = {needs}", t)
    out["Panel/app.py"] = t.replace("import hashlib\n", head + "import hashlib\n", 1)
    return out


class FakeGitHub:
    """api.github.com's releases list and the asset downloads, on a local port."""

    def __init__(self):
        import http.server
        import threading
        self.releases, self.files = [], {}
        gh = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path.startswith("/repos/o/r/releases"):
                    body = json.dumps(gh.releases).encode()
                elif self.path.startswith("/dl/") and self.path[4:] in gh.files:
                    body = gh.files[self.path[4:]]
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def publish(self, version, plugin, digest=None, panel=None):
        import hashlib
        data = make_bundle(version, plugin, panel)
        name = f"BeamNG.Earth-BeamMP-Server-{version}.zip"
        self.files[name] = data
        self.releases.insert(0, {"tag_name": f"v{version}", "name": version, "draft": False, "prerelease": False,
                                 "published_at": "2026-12-20T00:00:00Z", "body": f"notes {version}",
                                 "html_url": f"https://example.invalid/v{version}",
                                 "assets": [{"name": name, "size": len(data),
                                             "browser_download_url": f"http://127.0.0.1:{self.port}/dl/{name}",
                                             "digest": digest or "sha256:" + hashlib.sha256(data).hexdigest()}]})


class UpdateTest(unittest.TestCase):
    """No bundle at first start: the newest release is downloaded and installed; a newer one is installed from the
    Updates tab and restarts the running server; a download whose SHA-256 differs changes nothing."""

    def test_updates(self):
        gh = FakeGitHub()
        gh.publish("1.11.4-beta.merged.2", "-- plugin v2\n")
        tmp = tempfile.mkdtemp(prefix="bnge-webui-update-")
        data, root = os.path.join(tmp, "data"), os.path.join(tmp, "beammp")
        os.makedirs(data)
        open(os.path.join(data, ".bnge-data"), "w").close()
        plugin_dir = os.path.join(root, "Resources", "Server", "BeamNGEarth")
        os.makedirs(os.path.join(plugin_dir, "old-only"))
        with open(os.path.join(plugin_dir, "main.lua"), "w") as f:
            f.write("-- the base image's plugin\n")
        port = free_port()
        env = dict(os.environ, BNGE_DATA=data, BNGE_ROOT=root, BNGE_BUILTIN=os.path.join(tmp, "none.zip"),
                   WEBUI_PORT=str(port), WEBUI_NO_PTY="1", UPDATE_REPO="o/r",
                   UPDATE_API=f"http://127.0.0.1:{gh.port}",
                   WEBUI_SERVER_CMD=json.dumps([sys.executable, "-u", FAKE]))
        p = subprocess.Popen([sys.executable, APP], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        c = Client(f"http://127.0.0.1:{port}")

        def plugin_text():
            with open(os.path.join(plugin_dir, "main.lua")) as f:
                return f.read()

        def wait_job(phase_set=("done", "failed")):
            end = time.time() + 30
            while time.time() < end:
                st, r = c.call("/api/updates")
                if r.get("job") and r["job"]["phase"] in phase_set:
                    return r
                time.sleep(0.2)
            self.fail(f"update did not finish: {r}")

        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/api/session", timeout=1).read()
                    break
                except OSError:
                    time.sleep(0.1)
            self.assertEqual(c.call("/api/setup", {"password": "update test pw"})[0], 200)
            r = wait_job()
            self.assertEqual(r["job"]["phase"], "done", r)
            self.assertEqual((r["current"], r["available"], r["ready"]), ("1.11.4-beta.merged.2", False, True))
            self.assertEqual(plugin_text(), "-- plugin v2\n")
            self.assertFalse(os.path.exists(os.path.join(plugin_dir, "old-only")))
            mods = os.path.join(data, "mods", "beamng_earth.zip")
            with zipfile.ZipFile(mods) as z:
                self.assertIn("merged.2", z.read("lua/ge/extensions/beamngEarth/release.lua").decode())
            self.assertTrue(os.path.isfile(os.path.join(data, "bundle", "BeamNG.Earth-BeamMP-Server-1.11.4-beta.merged.2.zip")))

            # a key, start; then a newer release: shown, installed, the server restarted on it
            self.assertEqual(c.call("/api/settings", {"auth_key": "abcd-1234-efgh"})[0], 200)
            self.assertEqual(c.call("/api/start", {})[1]["result"], "started")
            gh.publish("1.11.4-beta.merged.3", "-- plugin v3\n")
            st, r = c.call("/api/updates?refresh=1")
            self.assertEqual((r["available"], r["latest"]["version"]), (True, "1.11.4-beta.merged.3"))
            self.assertTrue(c.call("/api/status")[1]["update_available"])
            self.assertEqual(c.call("/api/updates/install", {})[0], 200)
            r = wait_job()
            self.assertEqual((r["job"]["phase"], r["current"]), ("done", "1.11.4-beta.merged.3"), r)
            self.assertEqual(plugin_text(), "-- plugin v3\n")
            self.assertEqual(sorted(os.listdir(os.path.join(data, "bundle"))),
                             ["BeamNG.Earth-BeamMP-Server-1.11.4-beta.merged.3.zip", "installed.json"])
            end = time.time() + 15
            while time.time() < end and not c.call("/api/status")[1]["running"]:
                time.sleep(0.2)
            self.assertTrue(c.call("/api/status")[1]["running"], "the server was not started again")

            # a release whose download does not match its SHA-256: failed, nothing changed
            gh.publish("1.11.4-beta.merged.4", "-- plugin v4\n", digest="sha256:" + "0" * 64)
            self.assertEqual(c.call("/api/updates/install", {})[0], 200)
            r = wait_job()
            self.assertEqual(r["job"]["phase"], "failed")
            self.assertIn("SHA-256", r["job"]["error"])
            self.assertEqual((r["current"], plugin_text()), ("1.11.4-beta.merged.3", "-- plugin v3\n"))
            self.assertFalse([n for n in os.listdir(os.path.join(data, "bundle")) if n.endswith(".part")])
            c.call("/api/stop", {})
        finally:
            p.terminate()
            p.wait(15)
            gh.httpd.shutdown()
            gh.httpd.server_close()
            shutil.rmtree(tmp, ignore_errors=True)


class PanelUpdateTest(unittest.TestCase):
    """The Updates button installs the release's web UI too (boot.py): the login stays, the server runs again; a panel
    that ends at its start is given up for the image's own; one that needs a newer image is not used and says so."""

    def test_panel(self):
        gh = FakeGitHub()
        gh.publish("1.0.0-beta.merged.1", "-- v1\n")
        tmp = tempfile.mkdtemp(prefix="bnge-webui-panel-")
        data, root, image = (os.path.join(tmp, n) for n in ("data", "beammp", "image"))
        os.makedirs(data)
        open(os.path.join(data, ".bnge-data"), "w").close()
        os.makedirs(os.path.join(root, "Resources", "Server", "BeamNGEarth"))
        shutil.copytree(os.path.join(KIT, "webui"), image)
        port = free_port()
        env = dict(os.environ, BNGE_DATA=data, BNGE_ROOT=root, BNGE_BUILTIN=os.path.join(tmp, "none.zip"),
                   WEBUI_PORT=str(port), WEBUI_NO_PTY="1", UPDATE_REPO="o/r",
                   UPDATE_API=f"http://127.0.0.1:{gh.port}", WEBUI_SERVER_CMD=json.dumps([sys.executable, "-u", FAKE]))
        env.pop("BNGE_IMAGE_KIT", None)
        p = subprocess.Popen([sys.executable, os.path.join(image, "boot.py")], env=env)
        c = Client(f"http://127.0.0.1:{port}")

        def until(want, what):
            end, r = time.time() + 40, None
            while time.time() < end:
                try:
                    st, r = c.call("/api/updates")
                    if st == 200 and want(r):
                        return r
                except OSError as e:        # (the panel is restarting)
                    r = e
                time.sleep(0.2)
            self.fail(f"{what}: {r}")

        def running():
            end = time.time() + 20
            while time.time() < end:
                if c.call("/api/status")[1].get("running"):
                    return True
                time.sleep(0.2)
            return False

        try:
            end = time.time() + 20
            while time.time() < end:
                try:
                    c.call("/api/session")
                    break
                except OSError:
                    time.sleep(0.1)
            self.assertEqual(c.call("/api/setup", {"password": "panel test pw"})[0], 200)
            r = until(lambda r: r["current"] == "1.0.0-beta.merged.1" and r["job"]["phase"] == "done", "first install")
            own = r["panel"]
            c.call("/api/settings", {"auth_key": "abcd-1234-efgh"})
            self.assertEqual(c.call("/api/start", {})[1]["result"], "started")

            gh.publish("1.0.0-beta.merged.2", "-- v2\n", panel=make_panel(own + 1))
            self.assertEqual(c.call("/api/updates/install", {})[0], 200)
            r = until(lambda r: r["panel"] == own + 1, "the new panel, the login kept")
            self.assertEqual(r["current"], "1.0.0-beta.merged.2")
            self.assertTrue(running(), "the server was not started again")
            self.assertFalse(os.path.exists(os.path.join(data, "webui", "handover.json")))

            gh.publish("1.0.0-beta.merged.3", "-- v3\n", panel=make_panel(own + 2, head="raise SystemExit(3)\n"))
            self.assertEqual(c.call("/api/updates/install", {})[0], 200)
            r = until(lambda r: r["current"] == "1.0.0-beta.merged.3" and not r["job"], "back on the image's panel")
            self.assertEqual(r["panel"], own)
            self.assertTrue(running())

            gh.publish("1.0.0-beta.merged.4", "-- v4\n", panel=make_panel(own + 3, needs=99))
            self.assertEqual(c.call("/api/updates/install", {})[0], 200)
            r = until(lambda r: r["job"] and r["job"]["phase"] == "done", "an update whose panel needs a newer image")
            self.assertEqual((r["current"], r["panel"], r["image_old"]), ("1.0.0-beta.merged.4", own, True))
            self.assertTrue(running())
            c.call("/api/stop", {})
        finally:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                p.terminate()
            p.wait(20)
            gh.httpd.shutdown()
            gh.httpd.server_close()
            shutil.rmtree(tmp, ignore_errors=True)


class OverlayRenameTest(unittest.TestCase):
    """In a container the plugin folder is one of the image's own layers: renaming it fails (overlayfs, EXDEV). The
    install replaces its contents instead, and a bundle with a folder inside is moved in by copy."""

    def test_install_without_renaming_folders(self):
        import errno
        import importlib.util
        tmp = tempfile.mkdtemp(prefix="bnge-webui-overlay-")
        try:
            os.environ.update(BNGE_DATA=os.path.join(tmp, "data"), BNGE_ROOT=os.path.join(tmp, "root"))
            spec = importlib.util.spec_from_file_location("bnge_app_overlay", APP)
            app = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(app)
            plugin = os.path.join(tmp, "root", "Resources", "Server", "BeamNGEarth")
            os.makedirs(os.path.join(plugin, "old-dir"))
            with open(os.path.join(plugin, "main.lua"), "w") as f:
                f.write("-- the image's plugin\n")
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                z.writestr("Resources/Client/beamng_earth.zip", zip_bytes({"x": "y"}))
                z.writestr("Resources/Server/BeamNGEarth/main.lua", "-- new\n")
                z.writestr("Resources/Server/BeamNGEarth/lib/util.lua", "-- util\n")
            bundle = os.path.join(tmp, "bundle.zip")
            with open(bundle, "wb") as f:
                f.write(b.getvalue())
            real_rename, real_replace = os.rename, os.replace

            def refuse_dirs(fn):
                def go(src, dst, *a, **k):
                    if os.path.isdir(src):
                        raise OSError(errno.EXDEV, "Invalid cross-device link", src)
                    return fn(src, dst, *a, **k)
                return go
            with unittest.mock.patch("os.rename", refuse_dirs(real_rename)), \
                    unittest.mock.patch("os.replace", refuse_dirs(real_replace)):
                app.install_plugin(bundle, plugin)
            self.assertEqual(sorted(os.listdir(plugin)), ["lib", "main.lua"])
            with open(os.path.join(plugin, "main.lua")) as f:
                self.assertEqual(f.read(), "-- new\n")
            with open(os.path.join(plugin, "lib", "util.lua")) as f:
                self.assertEqual(f.read(), "-- util\n")
            self.assertFalse(os.path.exists(plugin + ".new"))
        finally:
            for k in ("BNGE_DATA", "BNGE_ROOT"):
                os.environ.pop(k, None)
            shutil.rmtree(tmp, ignore_errors=True)


class NoMarkerTest(unittest.TestCase):
    """Without the marker (the HDD not mounted) nothing is written and the page says why."""

    def test_no_marker(self):
        tmp = tempfile.mkdtemp(prefix="bnge-webui-nomarker-")
        port = free_port()
        env = dict(os.environ, BNGE_DATA=tmp, BNGE_ROOT=tmp, WEBUI_PORT=str(port), WEBUI_NO_PTY="1",
                   WEBUI_SERVER_CMD=json.dumps([sys.executable, FAKE]))
        p = subprocess.Popen([sys.executable, APP], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1)
                except urllib.error.HTTPError as e:
                    self.assertEqual(e.code, 503)
                    self.assertIn(b"data folder is not ready", e.read())
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                self.fail("no answer")
            self.assertEqual(os.listdir(tmp), [])
        finally:
            p.terminate()
            p.wait(10)
            shutil.rmtree(tmp, ignore_errors=True)


class EntrypointTest(unittest.TestCase):
    """entrypoint.sh is a copy of the tree's docker/entrypoint.sh (the build context is server-kit/)."""

    def test_same_as_docker_entrypoint(self):
        upstream = os.path.join(KIT, "..", "docker", "entrypoint.sh")
        if not os.path.isfile(upstream):
            self.skipTest("not inside the BeamNG.Earth tree")
        with open(upstream, "rb") as a, open(os.path.join(KIT, "entrypoint.sh"), "rb") as b:
            self.assertEqual(a.read().replace(b"\r\n", b"\n"), b.read().replace(b"\r\n", b"\n"),
                             "copy docker/entrypoint.sh to server-kit/entrypoint.sh")


if __name__ == "__main__":
    unittest.main(verbosity=2)
