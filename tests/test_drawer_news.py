#!/usr/bin/env python3
"""The side menu's list (15 Dec, FEATURES #45): /api/projects carries every workspace's chats with a new
reply or interrupted, newest first; a working chat never; a new reply goes once the phone opens it, an
interrupted one only once it runs again. A throwaway server on its own port; nothing real is touched."""
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta, timezone

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT, TOKEN, fails = "8863", secrets.token_hex(24), []
tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-news-"))
WS = {n: os.path.join(tmp, n) for n in ("webshop", "shop-api")}
for p in WS.values():
    os.makedirs(p)
KEY = {n: os.path.realpath(p).lower() for n, p in WS.items()}
open(os.path.join(tmp, "token"), "w").write(TOKEN + "\n")
open(os.path.join(tmp, "permissions.yaml"), "w").write("rules: []\n")
json.dump({"main_workspace": WS["webshop"]}, open(os.path.join(tmp, "local.json"), "w"))
NOW = datetime.now(timezone.utc)
FILES = {}


def chat(name, ws, title, status="idle"):
    sid = "sess_00000046-0000-4000-8000-%012d" % (len(FILES) + 1)
    d = os.path.join(tmp, "sessions", "h0", sid)
    os.makedirs(d)
    json.dump({"id": sid, "title": title, "workspacePaths": [WS[ws]], "status": status},
              open(os.path.join(d, "session.json"), "w"))
    FILES[name] = (sid, os.path.join(d, "messages.jsonl"))
    return sid


def turn(name, n, end, mins_ago):
    ts = (NOW - timedelta(minutes=mins_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    rows = [("u", "user", {"content": "ask"}), ("t", "turn_start", {}), ("a", "assistant", {"operationType": "Say", "content": "answer"})]
    if end:
        rows.append(("e", "turn_end", {"stopReason": end}))
    with open(FILES[name][1], "a") as f:
        for p, typ, extra in rows:
            f.write(json.dumps({"id": "%s%d" % (p, n), "timestamp": ts, "payload": dict(type=typ, **extra)}) + "\n")


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:250]))
    if not ok:
        fails.append(name)


def get(path):
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), headers={"Authorization": "Bearer " + TOKEN})
    with urllib.request.urlopen(r, timeout=20) as resp:
        return json.load(resp)


def news():
    return [(n["title"], n["kind"], n["projectName"]) for n in get("/api/projects").get("news", [])]


chat("old", "shop-api", "Old answer"); turn("old", 1, "end_turn", 300)    # answered before the server first looked
chat("cut", "shop-api", "Chapter 3"); turn("cut", 1, "error", 30)         # Kiro gave up on it 30 minutes ago
chat("busy", "shop-api", "Still going", "in_progress"); turn("busy", 1, None, 2)
chat("mine", "webshop", "Here"); turn("mine", 1, "end_turn", 400)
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
    check("first look: the interrupted chat only (older answers count as seen; a working chat never)",
          news() == [("Chapter 3", "interrupted", "shop-api")], news())
    turn("old", 2, "end_turn", 1)
    turn("mine", 2, "end_turn", 0)
    n = news()
    check("new replies join it, newest first, each with its workspace",
          n == [("Here", "reply", "webshop"), ("Old answer", "reply", "shop-api"), ("Chapter 3", "interrupted", "shop-api")], n)
    get("/api/chat?id=" + FILES["old"][0])
    get("/api/chat?id=" + FILES["cut"][0])
    n = news()
    check("both opened on the phone: the new reply goes, the interrupted one stays",
          n == [("Here", "reply", "webshop"), ("Chapter 3", "interrupted", "shop-api")], n)
    turn("cut", 2, "end_turn", 0)
    n = news()
    check("the interrupted one runs again and answers: now a new reply", ("Chapter 3", "reply", "shop-api") in n
          and not any(k == "interrupted" for _, k, _ in n), n)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    shutil.rmtree(tmp, ignore_errors=True)
print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
