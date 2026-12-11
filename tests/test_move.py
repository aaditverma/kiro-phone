#!/usr/bin/env python3
"""Moving a chat between folders (item 15). Runs a throwaway server against a
temp copy of the Session Folders layout and fake chats. Never touches the real
layout.json, the real sessions, the real keys, or the server on 8787."""
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HOME = os.path.expanduser("~")
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = "8795"
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read

fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-move-"))
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = _tok   # the test server, the gate and the scripts use it
projA = os.path.join(tmp, "projA")
projB = os.path.join(tmp, "projB")
os.makedirs(projA)
os.makedirs(projB)
keyA = os.path.realpath(projA).lower()
keyB = os.path.realpath(projB).lower()
sessions = os.path.join(tmp, "sessions")
layout = os.path.join(tmp, "layout.json")
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")

SID = {}
for i, (name, proj) in enumerate([("a1", projA), ("a2", projA), ("b1", projB)]):
    sid = "sess_%08d-0000-4000-8000-%012d" % (i + 1, i + 1)
    SID[name] = sid
    d = os.path.join(sessions, "h%d" % i, sid)
    os.makedirs(d)
    json.dump({"id": sid, "title": "chat " + name, "workspacePaths": [proj], "status": "idle"},
              open(os.path.join(d, "session.json"), "w"))
    open(os.path.join(d, "messages.jsonl"), "w").write(
        json.dumps({"timestamp": "2026-12-07T10:00:00Z", "payload": {"type": "user", "content": "hi"}}) + "\n")

ORIGINAL_LAYOUT = {
    "folders": [
        {"id": "fA1", "name": "Folder A", "project": keyA},
        {"id": "fA2", "name": "Rev\u00efew \u2728", "project": keyA},   # unicode name
        {"id": "fB1", "name": "B stuff", "project": keyB},
    ],
    "assignments": {SID["a1"]: "fA1"},
    "_customField": "keep me",   # an unknown top-level key the extension might add
}


def write_layout(obj):
    with open(layout, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


write_layout(ORIGINAL_LAYOUT)

env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_LAYOUT=layout, KIRO_PHONE_PORT=PORT)
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def req(method, path, body=None, auth=True):
    h = {"Content-Type": "application/json"}
    if auth:
        h["Authorization"] = "Bearer " + TOKEN
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {}


def layout_now():
    return json.load(open(layout, encoding="utf-8"))


def move(chat, folder, auth=True):
    return req("POST", "/api/move", {"chatId": chat, "folderId": folder}, auth=auth)


def chats_folderid(key, chat_id):
    _, d = req("GET", "/api/chats?project=" + urllib.request.quote(key))
    for c in d["chats"]:
        if c["id"] == chat_id:
            return c["folderId"]
    return "NOT-LISTED"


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

    # auth required
    check("move without a token is refused", move(SID["a1"], "fA2", auth=False)[0] == 401)

    # move within the chat's own project
    code, r = move(SID["a1"], "fA2")
    check("move a1 -> fA2 (same project)", code == 200 and r.get("ok") and r.get("folderName") == "Rev\u00efew \u2728", (code, r))
    check("layout now assigns a1 -> fA2", layout_now()["assignments"].get(SID["a1"]) == "fA2")
    check("the chat list reflects the new folder", chats_folderid(keyA, SID["a1"]) == "fA2")

    # file format preserved like the extension writes it
    raw = open(layout, encoding="utf-8").read()
    check("file ends with a newline", raw.endswith("\n"))
    check("file is 2-space indented", "\n  \"folders\"" in raw or "\n  \"assignments\"" in raw, raw[:80])
    check("unknown top-level key preserved", layout_now().get("_customField") == "keep me")
    check("folders preserved", len(layout_now()["folders"]) == 3)
    check("unicode folder name intact on disk", "Rev\u00efew \u2728" in raw)

    # take it out of any folder
    code, r = move(SID["a1"], None)
    check("move a1 -> no folder", code == 200 and r.get("ok") and r.get("folderId") is None)
    check("assignment removed", SID["a1"] not in layout_now()["assignments"])
    check("chat list shows no folder", chats_folderid(keyA, SID["a1"]) in (None, "NOT-LISTED") or chats_folderid(keyA, SID["a1"]) is None)

    # a folder from another project is refused
    before = layout_now()
    code, r = move(SID["a2"], "fB1")
    check("move a2 -> fB1 (cross-project) refused", code == 400 and "different project" in r.get("error", ""), (code, r))
    check("layout unchanged after a refused move", layout_now() == before)

    # unknown folder / unknown chat
    check("unknown folder refused", move(SID["a2"], "nope")[0] == 400)
    check("unknown chat refused", move("sess_does-not-exist", "fA1")[0] == 400)

    # a broken layout file is never overwritten
    open(layout, "w").write("{ this is not json ")
    code, r = move(SID["a2"], "fA1")
    check("broken layout -> move refused", code == 400, (code, r))
    check("broken layout left as-is", open(layout).read() == "{ this is not json ")

    # no layout file yet: taking a chat out just makes an empty one; filing needs a real folder
    os.unlink(layout)
    check("no file + into a folder -> refused (no folders yet)", move(SID["a2"], "fA1")[0] == 400)
    check("still no file written on refusal", not os.path.exists(layout))
    code, r = move(SID["a2"], None)
    check("no file + remove -> ok, creates an empty layout", code == 200 and os.path.exists(layout)
          and layout_now()["folders"] == [] and layout_now()["assignments"] == {})

    # the atomic write leaves no mkstemp temp files behind (they are named "tmp...")
    leftovers = [f for f in os.listdir(tmp) if f.startswith("tmp")]
    check("no stray temp files beside the layout", leftovers == [], leftovers)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
