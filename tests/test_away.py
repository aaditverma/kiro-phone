#!/usr/bin/env python3
"""The away timer (12 Dec), server side. A command waits for the phone 3 minutes, or until the away
timer ends, whichever is later: one that arrives while it runs waits to its end, one already waiting
when it starts follows it, one near the end still gets its 3 minutes, and stopping it sends anything
that has had its 3 minutes to the laptop. Allow still works at once; a gate that goes away (Kiro
stopped the chat) stops the wait; the timer can be made longer but never past 3 hours; one command
never waits longer than that. Times are shrunk: a command's normal wait is 3 s and a timer "minute"
is 1 s. Its own port, token, sessions and state; nothing real is touched."""
import importlib.util
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
sys.dont_write_bytecode = True
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get("KP_AWAY_PORT", "8853")
TOKEN = secrets.token_hex(24)
fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-away-"))
open(os.path.join(tmp, "token"), "w").write(TOKEN + "\n")
proj = os.path.join(tmp, "projA")
os.makedirs(proj)
key = os.path.realpath(proj).lower()
sessions = os.path.join(tmp, "sessions")
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
json.dump({"main_workspace": proj}, open(os.path.join(tmp, "local.json"), "w"))
SID = "sess_00000021-0000-4000-8000-000000000021"
d = os.path.join(sessions, "h0", SID)
os.makedirs(d)
json.dump({"id": SID, "title": "metro chat", "workspacePaths": [proj], "status": "in_progress"}, open(os.path.join(d, "session.json"), "w"))
open(os.path.join(d, "messages.jsonl"), "w").write(json.dumps({"id": "r1", "timestamp": "2026-12-12T05:00:00.000Z",
                                                                "payload": {"type": "turn_start"}}) + "\n")
env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_PORT=PORT, KIRO_PHONE_TOKEN_FILE=os.path.join(tmp, "token"),
           KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"), KIRO_PHONE_HOOK_TIMEOUT="3", KIRO_PHONE_AWAY_MINUTE="1")


def req(method, path, body=None, auth=True, timeout=30):
    h = {"Content-Type": "application/json"}
    if auth:
        h["Authorization"] = "Bearer " + TOKEN
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {}


results = {}


def hook(name):
    """A command reaching the gate, in the background; its answer and how long it took land in results."""
    def run():
        t0 = time.time()
        s, j = req("POST", "/hook", {"command": "echo " + name, "session_id": SID, "cwd": proj}, timeout=120)
        results[name] = (j.get("action"), time.time() - t0)
    threading.Thread(target=run, daemon=True).start()
    for _ in range(50):
        if waiting(name):
            return
        time.sleep(0.05)


def waiting(name):
    for p in req("GET", "/api/state")[1].get("pending", []):
        if p.get("command") == "echo " + name:
            return p
    return None


def answer(name, limit=15):
    t0 = time.time()
    while name not in results and time.time() - t0 < limit:
        time.sleep(0.05)
    return results.get(name, (None, None))


def away(body):
    return req("POST", "/api/away", body)


srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    up = False
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=1)
            up = True
            break
        except Exception:
            time.sleep(0.1)
    check("server up", up)
    s, j = req("POST", "/api/approvals", {"project": key, "on": True})
    check("approvals on", s == 200 and j.get("on") is True, j)
    st = req("GET", "/api/state")[1]
    check("the timer starts off", st.get("away") == {"on": False, "left": 0, "label": ""}, st.get("away"))

    # 1. no timer: the usual wait, then the laptop
    hook("n1")
    p = waiting("n1")
    check("a command waits its usual time (3 s here)", p is not None and 1 <= p.get("left", 0) <= 3, p)
    a, took = answer("n1")
    check("...then the laptop asks", a == "ask" and 2.5 <= took <= 5, (a, took))

    # 2. it comes while the timer runs: waits to its end
    s, j = away({"minutes": 8})
    check("start: 8 here", s == 200 and j.get("on") is True and 7 <= j.get("left", 0) <= 8
          and re.fullmatch(r"\d\d:\d\d", j.get("label", "")), j)
    t0 = time.time()
    hook("b")
    time.sleep(4.5)
    p = waiting("b")
    check("it's still waiting after its usual 3 s", p is not None and 2 <= p.get("left", 0) <= 4, p)
    check("the state says the timer is on", req("GET", "/api/state")[1].get("away", {}).get("on") is True)
    a, _ = answer("b")
    check("...and the laptop asks when the timer ends", a == "ask" and 7 <= time.time() - t0 <= 10.5, (a, time.time() - t0))
    check("the timer is off once it ends", req("GET", "/api/state")[1].get("away", {}).get("on") is False)

    # 3. one already waiting when the timer starts follows it
    hook("a")
    time.sleep(1)
    t1 = time.time()
    away({"minutes": 6})
    time.sleep(0.3)
    p = waiting("a")
    check("one already waiting jumps to the timer", p is not None and 5 <= p.get("left", 0) <= 6, p)
    time.sleep(3)
    check("...and is still waiting after its own 3 s", waiting("a") is not None)
    a, _ = answer("a")
    check("...until the timer ends", a == "ask" and 5.5 <= time.time() - t1 <= 8.5, (a, time.time() - t1))

    # 4. stopping it: one that has had its 3 s goes to the laptop now
    away({"minutes": 30})
    hook("c")
    time.sleep(4)
    check("still waiting with the timer on", waiting("c") is not None)
    t2 = time.time()
    s, j = away({"stop": True})
    check("stop: the timer is off", s == 200 and j.get("on") is False, j)
    a, _ = answer("c")
    check("...and a command that had its 3 s goes to the laptop within 2 s", a == "ask" and time.time() - t2 <= 2.6, (a, time.time() - t2))

    # 5. stopping it: one that came a moment ago keeps the rest of its 3 s
    away({"minutes": 30})
    t3 = time.time()
    hook("d")
    time.sleep(1)
    away({"stop": True})
    time.sleep(0.8)
    check("one that just came keeps the rest of its 3 s", waiting("d") is not None)
    a, _ = answer("d")
    check("...then the laptop asks", a == "ask" and 2.5 <= time.time() - t3 <= 4.5, (a, time.time() - t3))

    # 6. Allow still answers at once
    away({"minutes": 30})
    hook("e")
    p = waiting("e")
    t4 = time.time()
    req("POST", "/api/decide", {"id": p["id"] if p else "", "decision": "allow"})
    a, _ = answer("e")
    check("Allow works at once while away", a == "allow" and time.time() - t4 <= 1.5, (a, time.time() - t4))

    # 7. the gate goes away (Kiro stopped the chat): the wait stops and the phone drops it
    body = json.dumps({"command": "echo f", "session_id": SID, "cwd": proj}).encode()
    sock = socket.create_connection(("127.0.0.1", int(PORT)))
    sock.sendall(("POST /hook HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer %s\r\nContent-Type: application/json\r\n"
                  "Content-Length: %d\r\n\r\n" % (TOKEN, len(body))).encode() + body)
    for _ in range(40):
        if waiting("f"):
            break
        time.sleep(0.05)
    check("a command is waiting", waiting("f") is not None)
    sock.close()
    t5 = time.time()
    while waiting("f") and time.time() - t5 < 5:
        time.sleep(0.1)
    check("...and drops off the phone within 2 s of its gate going away", waiting("f") is None and time.time() - t5 <= 2.8,
          time.time() - t5)

    # 8. longer, the cap, and what's turned away
    away({"stop": True})
    away({"minutes": 10})
    s, j = away({"add": 5})
    check("+5 makes it longer", s == 200 and 14 <= j.get("left", 0) <= 15, j)
    away({"minutes": 170})
    s, j = away({"add": 60})
    check("...but never more than 3 hours from now (180 here)", s == 200 and 178 <= j.get("left", 0) <= 180, j)
    for name, b in [("0 minutes", {"minutes": 0}), ("more than 3 hours", {"minutes": 181}), ("not a number", {"minutes": "90"}),
                    ("true", {"minutes": True}), ("adding 0", {"add": 0}), ("nothing", {})]:
        s, j = away(b)
        check("turned away: " + name, s == 400 and "Pick between" in j.get("error", ""), (s, j))
    s, _ = req("POST", "/api/away", {"minutes": 30}, auth=False)
    check("turned away: not signed in", s == 401, s)
    away({"stop": True})
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except subprocess.TimeoutExpired:
        srv.kill()

# 9. the rule itself, with the real numbers (3 minutes, 3 hours)
for k in ("KIRO_PHONE_HOOK_TIMEOUT", "KIRO_PHONE_AWAY_MINUTE"):
    os.environ.pop(k, None)
os.environ.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_TOKEN_FILE=os.path.join(tmp, "token"), KIRO_PHONE_SESSIONS=sessions,
                  KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"))
spec = importlib.util.spec_from_file_location("kp_server_away", os.path.join(APP, "server.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.STATE.away_until = 0
check("no timer: 3 minutes", mod.pending_deadline(1000) == 1180)
mod.STATE.away_until = 1000 + 5400
check("a 90-minute timer: to its end", mod.pending_deadline(1000) == 6400)
mod.STATE.away_until = 1000 + 60
check("a timer ending sooner than 3 minutes: still 3 minutes", mod.pending_deadline(1000) == 1180)
mod.STATE.away_until = 1000 + 5 * 3600
check("never more than 3 hours for one command", mod.pending_deadline(1000) == 1000 + 3 * 3600)
mod.STATE.away_until = 0

print("PASS" if not fails else "FAILED: %d" % len(fails))
sys.exit(1 if fails else 0)
