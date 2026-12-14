#!/usr/bin/env python3
""""Sent to laptop": a command nobody answered on the phone in time goes to a laptop prompt, and
the phone shows the chat in its own "On the laptop" state, with the command in the chat view.
Runs a throwaway server against fake chats in a temp folder (its own token, its own rules file).
Never touches the real chats, rules files, keys or the server on 8787."""
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get("KP_LAPTOP_PORT", "8834")
TOKEN = secrets.token_hex(24)

fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-laptop-"))
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
projA = os.path.join(tmp, "projA")
os.makedirs(projA)
keyA = os.path.realpath(projA).lower()
sessions = os.path.join(tmp, "sessions")
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
json.dump({"main_workspace": projA}, open(os.path.join(tmp, "local.json"), "w"))

SID, DIRS = {}, {}
for i, name in enumerate(["a1", "a2"]):
    sid = "sess_%08d-0000-4000-8000-%012d" % (i + 1, i + 1)
    SID[name] = sid
    d = os.path.join(sessions, "h%d" % i, sid)
    os.makedirs(d)
    DIRS[name] = d
    json.dump({"id": sid, "title": "chat " + name, "workspacePaths": [projA], "status": "in_progress"},
              open(os.path.join(d, "session.json"), "w"))
    with open(os.path.join(d, "messages.jsonl"), "w") as f:
        f.write(json.dumps({"timestamp": "2026-12-14T10:00:00Z", "payload": {"type": "user", "content": "run the tests"}}) + "\n")
        f.write(json.dumps({"timestamp": "2026-12-14T10:00:01Z", "payload": {"type": "turn_start"}}) + "\n")


def now_ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def add(name, payload):
    with open(os.path.join(DIRS[name], "messages.jsonl"), "a") as f:
        f.write(json.dumps({"id": secrets.token_hex(4), "timestamp": now_ts(), "payload": payload}) + "\n")
    time.sleep(0.05)


def ask_row(call, question="Kiro Phone: no decision from the phone"):
    return {"type": "pending_interaction", "interactionType": "tool_approval", "toolCallId": call,
            "question": question, "options": [{"optionId": "a", "name": "Allow"}, {"optionId": "d", "name": "Deny"}]}


def set_status(name, status):
    p = os.path.join(DIRS[name], "session.json")
    d = json.load(open(p))
    d["status"] = status
    json.dump(d, open(p, "w"))


env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_PORT=PORT, KIRO_PHONE_TOKEN_FILE=_tok,
           KIRO_PHONE_HOOK_TIMEOUT="2", KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"))
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def req(method, path, body=None):
    h = {"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN}
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {}


def card(name):
    s, d = req("GET", "/api/chats?project=" + urllib.request.quote(keyA))
    return next((c for c in d.get("chats", []) if c["id"] == SID[name]), {})


def detail(name):
    return req("GET", "/api/chat?id=" + SID[name])[1]


def last_laptop(name):
    rows = [i for i in detail(name).get("timeline", []) if i.get("who") == "laptop"]
    return rows[-1] if rows else {}


def hook(name, command, out):
    out["r"] = req("POST", "/hook", {"command": command, "session_id": SID[name], "cwd": projA})


try:
    up = False
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=1)
            up = True
            break
        except Exception:
            time.sleep(0.1)
    check("server starts", up)
    s, r = req("POST", "/api/approvals", {"project": keyA, "on": True})
    check("approvals on", r.get("on") is True, r)
    check("a chat mid-turn shows as working", card("a1").get("state") == "working", card("a1"))

    # 1. nobody answers on the phone: the gate hands it to the laptop, Kiro writes its prompt
    out = {}
    t0 = time.time()
    hook("a1", "npm test -- borrower", out)
    check("no answer in time: the gate is told to ask on the laptop", out["r"][1].get("action") == "ask", out)
    check("it waited for the phone first", time.time() - t0 >= 1.5, time.time() - t0)
    add("a1", ask_row("t1"))
    c = card("a1")
    check("the card says Sent to laptop, though the chat is mid-turn",
          c.get("state") == "laptop" and c.get("waiting") == "Sent to laptop", c)
    check("it isn't counted as waiting on the phone", c.get("needs") == 0, c)
    d = detail("a1")
    check("the chat view's state is laptop", d.get("state") == "laptop", d.get("state"))
    row = last_laptop("a1")
    check("its row names the command that went to the laptop", row.get("text") == "npm test -- borrower", row)
    check("and why", "No answer from the phone in 2 seconds" in (row.get("note") or ""), row)
    check("not answered yet", "done" not in row, row)

    # 2. Kiro's own laptop prompts are not "Sent to laptop"
    add("a2", ask_row("k1", "Read File"))
    check("Kiro's own laptop prompt keeps its usual look", card("a2").get("state") != "laptop", card("a2"))
    check("and stays an ordinary step in the chat",
          not last_laptop("a2") and any(i.get("text") == "asked to approve Read File" for i in detail("a2").get("timeline", [])))
    add("a2", {"type": "interaction_resolved", "toolCallId": "k1"})

    # 3. answered at the Mac
    add("a1", {"type": "interaction_resolved", "toolCallId": "t1", "outcome": "selected"})
    c = card("a1")
    check("answered at the Mac: back to working", c.get("state") == "working", c)
    row = last_laptop("a1")
    check("its row stays, marked answered", row.get("done") == "answered at the Mac" and row.get("text") == "npm test -- borrower", row)

    # 4. a laptop prompt this server didn't hand over (e.g. from before a restart): no command, a plain note
    add("a1", ask_row("t2"))
    row = last_laptop("a1")
    check("a command already used isn't shown twice", row.get("text") == "", row)
    check("the note still says what to do", "Approve it at the Mac" in (row.get("note") or ""), row)
    add("a1", {"type": "turn_end", "stopReason": "cancelled"})
    set_status("a1", "idle")
    check("the turn ended: no longer on the laptop", card("a1").get("state") == "idle", card("a1"))
    check("its row says it's no longer waiting", last_laptop("a1").get("done") == "no longer waiting", last_laptop("a1"))

    # 5. approvals go off while a command waits: it goes to the laptop at once
    out = {}
    th = threading.Thread(target=hook, args=("a2", "rm -rf build", out))
    th.start()
    time.sleep(0.6)
    req("POST", "/api/approvals", {"project": keyA, "on": False})
    th.join(10)
    check("approvals off while it waited: asked on the laptop", out.get("r", (0, {}))[1].get("action") == "ask", out)
    add("a2", ask_row("t3"))
    row = last_laptop("a2")
    check("its row names the command", row.get("text") == "rm -rf build", row)
    check("and says approvals went off", "Approvals went off" in (row.get("note") or ""), row)
finally:
    if srv.poll() is None:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except subprocess.TimeoutExpired:
            srv.kill()

print("\n" + ("ALL PASSED" if not fails else "%d FAILED" % len(fails)))
sys.exit(1 if fails else 0)
