#!/usr/bin/env python3
"""Phone alerts. A throwaway server with temp files, fake chats and a fake ntfy
server on this Mac: nothing is sent anywhere and nothing real is touched.
Checks: off until set up; the test alert; an approval alert that never carries the
command; finished / asking / error / laptop-prompt / quiet alerts; silence for a
workspace whose approvals are off; `approvals notify off` and back on."""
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
from datetime import datetime, timezone

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT, NTFY_PORT = "8801", 8802
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read
MACKEY = "testmac-" + "1" * 40
fails = []
GOT = []   # what the fake ntfy server received: (path, parsed JSON, raw text)


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


class FakeNtfy(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _reply(self, body):
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._reply(b'{"healthy":true}')

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode("utf-8")
        try:
            GOT.append((self.path, json.loads(raw), raw))
        except ValueError:
            GOT.append((self.path, {}, raw))
        self._reply(b"{}")
tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-notify-"))
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = _tok   # the test server, the gate and the scripts use it
PROJECT = os.path.join(tmp, "main-project")    # the main workspace (local.json below)
OTHER = os.path.join(tmp, "side-project")      # a workspace whose approvals stay off
os.makedirs(PROJECT)
os.makedirs(OTHER)
MAIN = os.path.realpath(PROJECT).lower()
json.dump({"main_workspace": PROJECT}, open(os.path.join(tmp, "local.json"), "w"))
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
open(os.path.join(tmp, "mac-key"), "w").write(MACKEY + "\n")
NOTIFY = os.path.join(tmp, "notify.json")
sessions = os.path.join(tmp, "sessions")
SID = "sess_00000001-0000-4000-8000-000000000001"
SID2 = "sess_00000002-0000-4000-8000-000000000002"


def make_chat(sid, title, proj, h):
    d = os.path.join(sessions, h, sid)
    os.makedirs(d)
    json.dump({"id": sid, "title": title, "workspacePaths": [proj], "status": "idle"},
              open(os.path.join(d, "session.json"), "w"))
    return os.path.join(d, "messages.jsonl")


MSG = make_chat(SID, "Batch build", PROJECT, "h1")
MSG2 = make_chat(SID2, "Header fix", OTHER, "h2")
SEQ = [0]


def add(path, *payloads):
    with open(path, "a") as f:
        for p in payloads:
            SEQ[0] += 1
            ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            f.write(json.dumps({"id": "m%d" % SEQ[0], "timestamp": ts, "payload": p}) + "\n")


def turn(path, reply=None, stop="end_turn"):
    rows = [{"type": "turn_start"}]
    if reply is not None:
        rows.append({"type": "assistant", "operationType": "Say", "content": reply})
    rows.append({"type": "turn_end", "stopReason": stop})
    add(path, *rows)


turn(MSG, "Old news.")   # already on disk: switching on must not alert about it
turn(MSG2, "Old news.")

ntfy = http.server.ThreadingHTTPServer(("127.0.0.1", NTFY_PORT), FakeNtfy)
threading.Thread(target=ntfy.serve_forever, daemon=True).start()
env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"),
           KIRO_PHONE_PORT=PORT, KIRO_PHONE_NTFY_SERVER="http://127.0.0.1:%d" % NTFY_PORT,
           KIRO_PHONE_QUIET_MIN="0.04", KIRO_PHONE_NOTIFY_POLL="0.2")
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def req(method, path, body=None, key=None):
    h = {"Content-Type": "application/json", "Authorization": "Bearer " + (key or TOKEN)}
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        return e.code, {}


def gate(cmd, sid):
    e = dict(os.environ, KIRO_PHONE_PORT=PORT, KIRO_PHONE_ROOT=APP)
    p = subprocess.Popen([sys.executable, "gate.py"], cwd=APP, env=e, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    p.stdin.write(json.dumps({"tool_name": "execute_bash", "tool_input": {"command": cmd},
                              "session_id": sid, "cwd": PROJECT}))
    p.stdin.close()
    return p


def pending_id():
    for _ in range(60):
        st = req("GET", "/api/state")[1]
        if st.get("pending"):
            return st["pending"][0]["id"]
        time.sleep(0.1)
    return None


def wait_for(message, secs=6):
    end = time.time() + secs
    while time.time() < end:
        hit = [g for g in GOT if (g[1].get("message") or "").startswith(message)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    return None


def quiet_for(secs):
    n = len(GOT)
    time.sleep(secs)
    return GOT[n:]


def notify(action):
    return req("POST", "/mac/notify", {"action": action}, key=MACKEY)
try:
    up = False
    for _ in range(80):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=2)
            up = True
            break
        except Exception:
            time.sleep(0.1)
    check("server up", up)

    # off until set up: a waiting command sends nothing
    req("POST", "/api/approvals", {"project": MAIN, "on": True})
    p = gate("echo before-setup", SID)
    pid = pending_id()
    time.sleep(0.6)
    check("no alerts before `approvals notify`", not GOT, GOT)
    if pid:
        req("POST", "/api/decide", {"id": pid, "decision": "allow"})
    p.wait(timeout=10)

    # setup: the phone can't do it; the Mac makes a private channel and sends a test alert
    check("the phone can't set up alerts", req("POST", "/mac/notify", {"action": "on"})[0] == 403)
    code, r = notify("on")
    conf = json.load(open(NOTIFY))
    check("setup reports a new channel and the test alert sent", r.get("sent") is True and r.get("new") is True, r)
    check("the channel is on and hard to guess", conf.get("on") is True and len(conf.get("topic", "")) >= 20, conf)
    check("the channel file is private (0600)", os.stat(NOTIFY).st_mode & 0o777 == 0o600)
    check("the test alert went to that channel", len(GOT) == 1 and GOT[0][1].get("topic") == conf.get("topic")
          and GOT[0][1].get("title") == "Kiro Phone", GOT)
    check("old turns aren't replayed", not quiet_for(0.8))

    # an approval alert: names the chat, loudest, opens it, never carries the command or the token
    p = gate("echo TOP-SECRET-CMD", SID)
    a = wait_for("Needs your approval")
    pid = pending_id()
    check("approval alert sent", a is not None, GOT)
    if a:
        check("it names the workspace and the chat", a[1].get("title") == "main-project · Batch build", a[1])
        check("it is one step above normal (one long buzz, slides down)", a[1].get("priority") == 4, a[1])
        check("its link opens that chat", a[1].get("click", "").endswith("/?open=" + SID), a[1])
        check("its link opens Chrome, on this network (no tunnel here)",
              a[1].get("click", "").startswith("googlechrome://navigate?url=http://"), a[1])
        check("it never carries the command", "TOP-SECRET-CMD" not in a[2], a[2])
        check("it never carries the sign-in token", TOKEN not in a[2], a[2])
    if pid:
        req("POST", "/api/decide", {"id": pid, "decision": "deny"})
    p.wait(timeout=10)
    # turns ending: finished, asking, error; nothing when you stopped it yourself
    turn(MSG, "Built it.")
    a = wait_for("Finished. Its reply is waiting.")
    check("finished alert", a is not None and a[1].get("priority") == 3
          and a[1].get("title") == "main-project · Batch build", GOT[-3:])
    turn(MSG, "Shall I push it?")
    check("asking alert", wait_for("Is asking you something.") is not None, GOT[-3:])
    turn(MSG, None, "error")
    check("error alert: Interrupted", wait_for("Interrupted. Tap to open it.") is not None, GOT[-3:])
    turn(MSG, "Stopping.", "cancelled")
    check("no alert when you stopped it", not quiet_for(0.8))

    # mid-turn: a laptop prompt, then quiet; quiet alerts once per stretch
    add(MSG, {"type": "turn_start"},
        {"type": "pending_interaction", "interactionType": "tool_approval", "toolCallId": "t1", "question": "Read File"})
    check("laptop prompt alert", wait_for("Waiting for an approval on the laptop.") is not None, GOT[-3:])
    add(MSG, {"type": "interaction_resolved", "toolCallId": "t1"}, {"type": "tool_call", "toolName": "readFile", "kind": "read"})
    check("quiet alert", wait_for("Has been quiet", secs=8) is not None, GOT[-3:])
    check("quiet alerts once per stretch", not quiet_for(1.0))
    add(MSG, {"type": "turn_end", "stopReason": "end_turn"})
    check("ended-without-a-reply alert", wait_for("Ended without a reply.") is not None, GOT[-3:])

    # a workspace whose approvals are off stays silent
    turn(MSG2, "Done.")
    check("no alert from a workspace whose approvals are off", not quiet_for(0.8))

    # off keeps the channel and stops alerts; on again reuses it
    code, r = notify("off")
    conf_off = json.load(open(NOTIFY))
    check("off keeps the channel", conf_off.get("on") is False and conf_off.get("topic") == conf.get("topic"), conf_off)
    turn(MSG, "More.")
    check("no alerts while off", not quiet_for(0.8))
    code, r = notify("on")
    check("on again reuses the channel", r.get("new") is False and json.load(open(NOTIFY)).get("topic") == conf.get("topic"), r)

    # the link: the chat's details tell the phone which workspace it is in
    code, d = req("GET", "/api/chat?id=" + SID)
    check("chat details name its workspace", d.get("project") == MAIN and d.get("projectName") == "main-project", d)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    ntfy.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
