#!/usr/bin/env python3
"""The 11 Dec batch, server side: a waiting command's countdown and workspace name, New reply
(green until the chat is opened on the phone), drafts kept on the Mac, and screenshots sent
with a message. Its own port, token, sessions folder and state files; nothing real is touched."""
import json
import os
import secrets
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get("KP_BATCH_PORT", "8817")
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read
fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-batch-"))
open(os.path.join(tmp, "token"), "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = os.path.join(tmp, "token")
projA = os.path.join(tmp, "projA")
os.makedirs(projA)
keyA = os.path.realpath(projA).lower()
sessions = os.path.join(tmp, "sessions")
leases = os.path.join(tmp, "session-leases")
os.makedirs(leases)
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
json.dump({"main_workspace": projA}, open(os.path.join(tmp, "local.json"), "w"))

SID, DIRS = {}, {}
_n = [0]


def row(ptype, **kw):
    _n[0] += 1
    t = time.time() - 600 + _n[0]
    return {"id": "r%d" % _n[0], "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".000Z",
            "payload": dict(type=ptype, **kw)}


def turn(reply, stop="end_turn"):
    return [row("user", content="do it"), row("turn_start"), row("assistant", operationType="Say", content=reply),
            row("turn_end", stopReason=stop)]


def write_rows(name, rows, mode="a"):
    with open(os.path.join(DIRS[name], "messages.jsonl"), mode) as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def make_chat(name, i, rows):
    sid = "sess_%08d-0000-4000-8000-%012d" % (i, i)
    d = os.path.join(sessions, "h0", sid)
    os.makedirs(d)
    SID[name], DIRS[name] = sid, d
    json.dump({"id": sid, "title": "chat " + name, "workspacePaths": [projA], "status": "idle"},
              open(os.path.join(d, "session.json"), "w"))
    write_rows(name, rows, "w")


make_chat("a1", 1, turn("First answer."))
make_chat("a2", 2, [row("user", content="hi")])

env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_PORT=PORT, KIRO_PHONE_PROMPT_WAIT="4",
           KIRO_PHONE_PROMPT_OFFER="1.5", KIRO_PHONE_BRIDGE_FRESH="3",
           KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"))
srv = None


def start():
    global srv
    srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=1)
            return True
        except Exception:
            time.sleep(0.1)
    return False


def stop():
    if srv and srv.poll() is None:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except subprocess.TimeoutExpired:
            srv.kill()


def req(method, path, body=None, auth="token", headers=None, raw=None, timeout=20):
    h = {"Content-Type": "application/json"}
    if auth == "token":
        h["Authorization"] = "Bearer " + TOKEN
    elif auth == "mac":
        h["Authorization"] = "Bearer " + open(os.path.join(tmp, "mac-key")).read().strip()
    elif auth == "ext":
        h["Authorization"] = "Bearer " + open(os.path.join(tmp, "ext-key")).read().strip()
    h.update(headers or {})
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {}


def chat_item(name):
    for c in req("GET", "/api/chats?project=" + keyA)[1].get("chats", []):
        if c["id"] == SID[name]:
            return c
    return {}


# ---- 1. a waiting command's countdown and names ----
def part_countdown():
    s, r = req("POST", "/api/approvals", {"project": keyA, "on": True})
    check("approvals on for the main workspace", s == 200 and r.get("on") is True, r)
    cmd = "python3 tests/run_all.py 2>&1 | tail -20 && echo " + "x" * 300
    out = {}

    def hook():
        out["r"] = req("POST", "/hook", {"command": cmd, "session_id": SID["a1"], "cwd": projA}, timeout=130)
    t = threading.Thread(target=hook)
    t.start()
    p = None
    for _ in range(50):
        st = req("GET", "/api/state")[1]
        if st.get("pending"):
            p = st["pending"][0]
            break
        time.sleep(0.1)
    check("a waiting command shows", p is not None)
    if p:
        check("it has the seconds left, about 110", isinstance(p.get("left"), int) and 100 <= p["left"] <= 110, p)
        check("it names the chat and the workspace", p.get("chatTitle") == "chat a1" and p.get("projectName") == "projA", p)
        check("the whole command, not cut at 240", p.get("command") == cmd, len(p.get("command") or ""))
        req("POST", "/api/decide", {"id": p["id"], "decision": "allow"})
    t.join(10)
    check("allowing it answers the gate", (out.get("r") or (0, {}))[1].get("action") == "allow", out)
    req("POST", "/api/approvals", {"project": keyA, "on": False})


# ---- 2. New reply: green until the phone opens the chat ----
def part_new_reply():
    check("before anything: a1's old answer is not a new reply", chat_item("a1").get("newReply") is False, chat_item("a1"))
    check("seen.json written on first use", os.path.exists(os.path.join(tmp, "seen.json")))
    write_rows("a1", turn("Second answer."))
    check("a new answer turns a1 green", chat_item("a1").get("newReply") is True, chat_item("a1"))
    s, d = req("GET", "/api/chat?id=" + SID["a1"])
    check("opening a1 on the phone works", s == 200 and d.get("id") == SID["a1"], s)
    check("after opening it, a1 is no longer a new reply", chat_item("a1").get("newReply") is False, chat_item("a1"))
    write_rows("a1", turn("Stopped.", "cancelled"))
    check("a turn you stopped doesn't turn it green", chat_item("a1").get("newReply") is False, chat_item("a1"))
    write_rows("a1", turn("Broke.", "error"))
    check("a turn that hit an error doesn't either", chat_item("a1").get("newReply") is False, chat_item("a1"))
    check("a2 has never answered: not green", chat_item("a2").get("newReply") is False, chat_item("a2"))
    write_rows("a2", [row("turn_start"), row("assistant", operationType="Say", content="Working on it.")])
    check("a2 mid-turn is Working, not green", chat_item("a2").get("state") == "working" and chat_item("a2").get("newReply") is False,
          chat_item("a2"))
    write_rows("a2", [row("turn_end", stopReason="end_turn")])
    check("a2's first finish turns it green", chat_item("a2").get("newReply") is True, chat_item("a2"))
    stop()
    check("server restarts", start())
    check("a new reply stays green across a restart", chat_item("a2").get("newReply") is True, chat_item("a2"))
    check("and a seen one stays seen", chat_item("a1").get("newReply") is False, chat_item("a1"))


#@@MORE_PARTS@@

try:
    check("server starts", start())
    part_countdown()
    part_new_reply()
    #@@MORE_CALLS@@
finally:
    stop()

print("\n" + ("ALL PASSED" if not fails else "%d FAILED" % len(fails)))
sys.exit(1 if fails else 0)
