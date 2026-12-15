#!/usr/bin/env python3
"""Interrupted, end to end (15 Dec 2026, his "it stays till we work on it"): a chat Kiro gave up on stays
red after the phone opens it, and goes once the chat runs again. A throwaway server on its own port with
one made-up chat; nothing real is touched."""
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT, TOKEN, fails = "8859", secrets.token_hex(24), []
tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-int-open-"))
proj = os.path.join(tmp, "webshop")
os.makedirs(proj)
KEY = os.path.realpath(proj).lower()
open(os.path.join(tmp, "token"), "w").write(TOKEN + "\n")
open(os.path.join(tmp, "permissions.yaml"), "w").write("rules: []\n")
json.dump({"main_workspace": proj}, open(os.path.join(tmp, "local.json"), "w"))
SID = "sess_00000045-0000-4000-8000-000000000045"
d = os.path.join(tmp, "sessions", "h0", SID)
os.makedirs(d)
json.dump({"id": SID, "title": "Login dropdown", "workspacePaths": [proj], "status": "idle"},
          open(os.path.join(d, "session.json"), "w"))
MSG = os.path.join(d, "messages.jsonl")
NOW = datetime.now(timezone.utc)


def turn(n, end, mins_ago):
    ts = (NOW - timedelta(minutes=mins_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    rows = [("u", "user", {"content": "ask %d" % n}), ("t", "turn_start", {}),
            ("a", "assistant", {"operationType": "Say", "content": "answer %d" % n}), ("e", "turn_end", {"stopReason": end})]
    with open(MSG, "a") as f:
        for p, typ, extra in rows:
            f.write(json.dumps({"id": p + str(n), "timestamp": ts, "payload": dict(type=typ, **extra)}) + "\n")


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:200]))
    if not ok:
        fails.append(name)


def get(path):
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), headers={"Authorization": "Bearer " + TOKEN})
    with urllib.request.urlopen(r, timeout=20) as resp:
        return json.load(resp)


def row():
    return next(c for c in get("/api/chats?project=" + urllib.parse.quote(KEY))["chats"] if c["id"] == SID)


turn(1, "error", 5)
env = dict(os.environ, KIRO_PHONE_PERM=os.path.join(tmp, "permissions.yaml"), KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP,
           KIRO_PHONE_CAFFEINATE="", KIRO_PHONE_SESSIONS=os.path.join(tmp, "sessions"), KIRO_PHONE_PORT=PORT,
           KIRO_PHONE_TOKEN_FILE=os.path.join(tmp, "token"), KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"))
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=1)
            break
        except Exception:
            time.sleep(0.1)
    check("a chat Kiro gave up on: red", row()["interrupted"] is True, row())
    get("/api/chat?id=" + SID)   # the phone opens it
    check("opened on the phone: still red", row()["interrupted"] is True, row())
    get("/api/chat?id=" + SID)
    check("opened again: still red", row()["interrupted"] is True, row())
    turn(2, "end_turn", 1)   # Resume: the chat runs again and finishes
    r = row()
    check("it ran again and finished: no longer red", r["interrupted"] is False, r)
    check("...and that reply is a New reply", r["newReply"] is True, r)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    shutil.rmtree(tmp, ignore_errors=True)
print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
