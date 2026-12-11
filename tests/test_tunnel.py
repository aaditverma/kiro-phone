#!/usr/bin/env python3
"""Reaching the Mac through the quick tunnel. A throwaway server, a fake ntfy
server and a fake tunnel status page, all on this Mac: nothing real is touched.
Checks: the sign-in page and its paste box; a new-address alert that opens the
tunnel in Chrome; alerts opening the tunnel while it's up and this network when it
isn't; no second alert after a server restart; a burst of requests all answered."""
import http.server
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT, NTFY_PORT, STATUS_PORT = "8804", 8805, 8806
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read
MACKEY = "testmac-" + "2" * 40
CHROME = "googlechrome://navigate?url="
fails = []
GOT = []          # alerts the fake ntfy server received: (path, parsed JSON, raw text)
HOST = [None]     # the fake tunnel's hostname; None = the tunnel isn't running


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


class Quiet(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body=b""):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FakeNtfy(Quiet):
    def do_GET(self):
        self.reply(200, b'{"healthy":true}')

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode("utf-8")
        GOT.append((self.path, json.loads(raw or "{}"), raw))
        self.reply(200, b"{}")


class FakeStatus(Quiet):
    def do_GET(self):
        if self.path != "/quicktunnel" or HOST[0] is None:
            return self.reply(404)
        self.reply(200, json.dumps({"hostname": HOST[0]}).encode())
tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-tunnel-"))
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = _tok   # the test server, the gate and the scripts use it
PROJECT = os.path.join(tmp, "main-project")
os.makedirs(PROJECT)
MAIN = os.path.realpath(PROJECT).lower()
json.dump({"main_workspace": PROJECT}, open(os.path.join(tmp, "local.json"), "w"))
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
open(os.path.join(tmp, "mac-key"), "w").write(MACKEY + "\n")
TUNNEL_FILE = os.path.join(tmp, "tunnel.json")
sessions = os.path.join(tmp, "sessions")
SID = "sess_00000003-0000-4000-8000-000000000003"
d = os.path.join(sessions, "h1", SID)
os.makedirs(d)
json.dump({"id": SID, "title": "Batch build", "workspacePaths": [PROJECT], "status": "idle"},
          open(os.path.join(d, "session.json"), "w"))
open(os.path.join(d, "messages.jsonl"), "w").write("")

servers = []
for port, handler in ((NTFY_PORT, FakeNtfy), (STATUS_PORT, FakeStatus)):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    servers.append(s)
env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"), KIRO_PHONE_PORT=PORT,
           KIRO_PHONE_NTFY_SERVER="http://127.0.0.1:%d" % NTFY_PORT, KIRO_PHONE_NOTIFY_POLL="0.3",
           KIRO_PHONE_TUNNEL_STATUS="http://127.0.0.1:%d" % STATUS_PORT, KIRO_PHONE_TUNNEL_POLL="0.3",
           KIRO_PHONE_TUNNEL_WAIT="0")


def start():
    p = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(80):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=2)
            return p
        except Exception:
            time.sleep(0.1)
    return p


def req(method, path, body=None, auth=True, key=None, headers=None):
    h = {"Content-Type": "application/json"}
    if key or auth:
        h["Authorization"] = "Bearer " + (key or TOKEN)
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def cookie(headers, name):
    for c in headers.get_all("Set-Cookie") or []:
        if c.startswith(name + "="):
            return c.split(";")[0].split("=", 1)[1]
    return None


def gate(cmd):
    e = dict(os.environ, KIRO_PHONE_PORT=PORT, KIRO_PHONE_ROOT=APP)
    p = subprocess.Popen([sys.executable, "gate.py"], cwd=APP, env=e, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    p.stdin.write(json.dumps({"tool_name": "execute_bash", "tool_input": {"command": cmd},
                              "session_id": SID, "cwd": PROJECT}))
    p.stdin.close()
    return p


def wait_for(pred, secs=6):
    end = time.time() + secs
    while time.time() < end:
        hit = [g for g in GOT if pred(g[1])]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    return None


def approval_click():
    """Send a command to the gate, catch its alert's link, then turn it down."""
    n = len(GOT)
    p = gate("echo hi")
    a = None
    for _ in range(60):
        new = [g for g in GOT[n:] if g[1].get("message") == "Needs your approval"]
        if new:
            a = new[-1]
            break
        time.sleep(0.1)
    for _ in range(50):
        pend = json.loads(req("GET", "/api/state")[2]).get("pending")
        if pend:
            req("POST", "/api/decide", {"id": pend[0]["id"], "decision": "deny"})
            break
        time.sleep(0.1)
    p.wait(timeout=10)
    return (a[1].get("click") or "") if a else ""


srv = start()
try:
    check("server up", srv.poll() is None)

    # the sign-in page, and the paste box's request
    s, h, b = req("GET", "/", auth=False)
    check("not signed in: the sign-in page", s == 401 and b"Sign in to Kiro Phone" in b, (s, b[:80]))
    check("not signed in: the app's data stays closed", req("GET", "/api/state", auth=False)[0] == 401)
    s, h, b = req("POST", "/api/signin", {"token": "nope" + "0" * 44}, auth=False)
    check("a wrong token is refused", s == 403 and b"isn't your sign-in token" in b, (s, b))
    s, h, b = req("POST", "/api/signin", {"token": TOKEN}, auth=False)
    check("the right token signs this browser in", s == 200 and cookie(h, "kp_token") == TOKEN, (s, b))
    s, h, b = req("GET", "/", auth=False, headers={"Cookie": "kp_token=" + TOKEN})
    check("signed in: the app", s == 200 and b"/app.js" in b, (s, b[:80]))
    s, h, b = req("GET", "/", auth=False, headers={"Cookie": "kp_token=" + TOKEN, "Cf-Ray": "test"})
    check("signed in through the tunnel: the key screen comes next", s == 200 and b"Enter your access key" in b)

    # alerts on; with no tunnel, taps open this network in Chrome
    req("POST", "/mac/notify", {"action": "on"}, key=MACKEY)
    check("no tunnel: the test alert opens this network in Chrome",
          GOT and GOT[-1][1].get("click", "").startswith(CHROME + "http://"), GOT[-1:])
    req("POST", "/api/approvals", {"project": MAIN, "on": True})

    # the tunnel comes up: one alert with its address
    HOST[0] = "random-words.trycloudflare.com"
    a = wait_for(lambda m: "random-words" in (m.get("click") or "") and m.get("title") == "Kiro Phone · new address")
    check("a new-address alert", a is not None, GOT[-2:])
    check("it opens the new address in Chrome",
          a is not None and a[1].get("click") == CHROME + "https://random-words.trycloudflare.com/", a and a[1])
    check("the address is kept", json.load(open(TUNNEL_FILE)).get("url") == "https://random-words.trycloudflare.com")
    st = json.loads(req("POST", "/mac/status", {}, key=MACKEY)[2])
    check("status shows the away address", st.get("tunnel") == "https://random-words.trycloudflare.com", st)
    n = len(GOT)
    time.sleep(1.0)
    check("only one alert for it", len(GOT) == n, GOT[n:])

    # while it's up, alerts open the chat at the tunnel
    click = approval_click()
    check("an approval alert opens the chat at the tunnel, in Chrome",
          click.startswith(CHROME + "https://random-words.trycloudflare.com/?open="), click)

    # a server restart with the same tunnel: no second alert
    srv.terminate()
    srv.wait(timeout=5)
    srv = start()
    n = len(GOT)
    time.sleep(1.2)
    check("after a server restart, the same address doesn't alert again", len(GOT) == n, GOT[n:])

    # the tunnel restarts: a new address, a new alert
    HOST[0] = "something.trycloudflare.com"
    a = wait_for(lambda m: "something" in (m.get("click") or "") and m.get("title") == "Kiro Phone · new address")
    check("a restarted tunnel alerts its new address", a is not None, GOT[-2:])

    # the tunnel stops: alerts open this network again
    HOST[0] = None
    time.sleep(1.0)
    req("POST", "/api/approvals", {"project": MAIN, "on": True})   # the restart switched it off
    click = approval_click()
    check("tunnel down: alerts open this network again", click.startswith(CHROME + "http://"), click)

    # 40 requests at once (the phone's burst through a tunnel): all answered
    codes = []

    def hit():
        try:
            codes.append(urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=10).status)
        except Exception as e:
            codes.append(str(e))

    ts = [threading.Thread(target=hit) for _ in range(40)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    check("a burst of 40 requests is all answered", codes.count(200) == 40, [c for c in codes if c != 200][:3])
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    for s in servers:
        s.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
