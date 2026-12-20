#!/usr/bin/env python3
"""Pin Session, Archive Session and Archive Folder (21 Dec 2026), on the phone only: kept on the Mac in a file
of the phone's own, never in Agent Focus or the Session Folders layout. A chat is pinned or archived, never both;
an archived chat that starts another turn comes out by itself; Archive Folder archives the folder's chats at
that moment and Unarchive Folder brings those back. Imports server.py with every file it reads and writes in a
temp folder, then starts one throwaway server on its own port for the two routes; nothing real is touched."""
import importlib.util
import json
import os
import secrets
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-pin-"))
WS = os.path.join(tmp, "webshop")
os.makedirs(WS)
KEY = os.path.realpath(WS).lower()
for k, v in (("PERM", "permissions.yaml"), ("TOKEN_FILE", "token"), ("LOCAL", "local.json"), ("SEEN", "seen.json"),
             ("SESSIONS", "sessions"), ("LAYOUT", "layout.json"), ("DRAFTS", "drafts.json")):
    os.environ["KIRO_PHONE_" + k] = os.path.join(tmp, v)
json.dump({"main_workspace": WS}, open(os.path.join(tmp, "local.json"), "w"))
open(os.path.join(tmp, "permissions.yaml"), "w").write("rules: []\n")
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok:
        fails.append(name)
def row(rid, typ, **extra):
    return json.dumps({"id": rid, "timestamp": "2026-12-21T10:00:00.000Z", "payload": dict({"type": typ}, **extra)})
def turn(n, end=True):
    rows = [row("u%d" % n, "user", content="ask %d" % n), row("t%d" % n, "turn_start"),
            row("a%d" % n, "assistant", operationType="Say", content="answer %d" % n)]
    return rows + ([row("e%d" % n, "turn_end", stopReason="end_turn")] if end else [])
def make(cid, title, lines, status="idle"):
    d = os.path.join(tmp, "sessions", "h0", cid)
    os.makedirs(d, exist_ok=True)
    json.dump({"id": cid, "title": title, "workspacePaths": [WS], "status": status}, open(os.path.join(d, "session.json"), "w"))
    open(os.path.join(d, "messages.jsonl"), "w").write("\n".join(lines) + "\n")
    return cid
def add(cid, lines):
    with open(os.path.join(tmp, "sessions", "h0", cid, "messages.jsonl"), "a") as f:
        f.write("\n".join(lines) + "\n")
A = make("sess_a", "Login dropdown", turn(1))
B = make("sess_b", "Picture upload", turn(1))
C = make("sess_c", "Report", turn(1))
D = make("sess_d", "Loose one", turn(1))
W = make("sess_w", "Still working", turn(1, end=False), status="in_progress")
json.dump({"folders": [{"id": "f1", "name": "Fixes", "project": KEY}], "assignments": {B: "f1", C: "f1"}},
          open(os.path.join(tmp, "layout.json"), "w"))
os.environ.pop("KIRO_PHONE_KIRO_STARTED", None)
spec = importlib.util.spec_from_file_location("kp_server_pin", os.path.join(APP, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
if not hasattr(srv, "set_pinned"):
    check("the server keeps the phone's pins and archive", False, "no set_pinned")
    print("\n" + str(len(fails)) + " FAILED")
    sys.exit(1)
def item(cid):
    return next(i for i in srv.chat_list(key=KEY) if i["id"] == cid)

# 1. pin and unpin
check("nothing pinned or archived to start with", not any(i["pinned"] or i["archived"] for i in srv.chat_list(key=KEY)))
srv.set_pinned(A, True)
check("Pin Session: the chat is pinned", item(A)["pinned"] is True and item(A)["archived"] is False, item(A))
check("...kept in the phone's own file, private", os.path.exists(srv.LISTS_FILE)
      and stat.S_IMODE(os.stat(srv.LISTS_FILE).st_mode) == 0o600, srv.LISTS_FILE)
check("...and the Session Folders layout is untouched", json.load(open(os.path.join(tmp, "layout.json")))["assignments"] == {B: "f1", C: "f1"})
srv.set_pinned(A, False)
check("Unpin Session", item(A)["pinned"] is False)

# 2. archive and unarchive; never both
srv.set_pinned(A, True)
srv.set_archived(A, True)
check("Archive Session: archived, and no longer pinned", item(A)["archived"] is True and item(A)["pinned"] is False and item(A)["archivedFolder"] is None, item(A))
srv.set_pinned(A, True)
check("pinning an archived chat brings it out of the archive", item(A)["pinned"] is True and item(A)["archived"] is False, item(A))
srv.set_pinned(A, False)
srv.set_archived(A, True)
srv.set_archived(A, False)
check("Unarchive Session", item(A)["archived"] is False)
for bad in ("", "sess_nope"):
    try:
        srv.set_pinned(bad, True)
        ok = False
    except ValueError:
        ok = True
    check("a chat that isn't on the Mac is refused: " + repr(bad), ok)

# 3. an archived chat that runs again comes out by itself; one archived mid-turn stays when that turn ends
srv.set_archived(A, True)
check("archived, and nothing new: stays archived", item(A)["archived"] is True)
add(A, turn(2))
check("it starts another turn: out of the archive by itself", item(A)["archived"] is False, item(A))
check("...and that's saved", A not in srv.get_lists()["archived"])
srv.set_archived(W, True)
add(W, [row("e1", "turn_end", stopReason="end_turn")])
check("archived while working: still archived when that turn ends", item(W)["archived"] is True, item(W))

# 4. Archive Folder and Unarchive Folder
srv.set_archived(D, True)
r = srv.set_folder_archived(KEY, "f1", True)
check("Archive Folder: its two chats go to the archive, marked with the folder", r["count"] == 2 and item(B)["archived"] and item(C)["archived"]
      and item(B)["archivedFolder"] == KEY + "|f1", (r, item(B)))
check("...the others don't", item(A)["archived"] is False and item(D)["archivedFolder"] is None)
E = make("sess_e", "Made later", turn(1))
lay = json.load(open(os.path.join(tmp, "layout.json")))
lay["assignments"][E] = "f1"
json.dump(lay, open(os.path.join(tmp, "layout.json"), "w"))
check("a chat put in the folder later still shows", item(E)["archived"] is False)
r = srv.set_folder_archived(KEY, "f1", False)
check("Unarchive Folder: both come back", r["count"] == 2 and not item(B)["archived"] and not item(C)["archived"], r)
check("...one archived on its own stays archived", item(D)["archived"] is True)
for bad in ("", "f9"):
    try:
        srv.set_folder_archived(KEY, bad, True)
        ok = False
    except ValueError:
        ok = True
    check("a folder that isn't there is refused: " + repr(bad), ok)
open(srv.LISTS_FILE, "w").write("not json")
check("a broken file counts as nothing pinned or archived", not any(i["pinned"] or i["archived"] for i in srv.chat_list(key=KEY)))

# 5. the routes
PORT, TOKEN = "8866", secrets.token_hex(24)
open(os.path.join(tmp, "token"), "w").write(TOKEN + "\n")
env = dict(os.environ, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="", KIRO_PHONE_PORT=PORT)
proc = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def post(path, body):
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=json.dumps(body).encode(), method="POST",
                               headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)
try:
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=1)
            break
        except Exception:
            time.sleep(0.1)
    st, r = post("/api/pin", {"chatId": C, "on": True})
    check("POST /api/pin pins it", st == 200 and r.get("pinned") is True and C in srv.get_lists()["pinned"], (st, r))
    st, r = post("/api/archive", {"chatId": C, "on": True})
    check("POST /api/archive archives it", st == 200 and C in srv.get_lists()["archived"] and C not in srv.get_lists()["pinned"], (st, r))
    st, r = post("/api/archive", {"project": KEY, "folderId": "f1", "on": True})
    check("POST /api/archive with a folder archives the folder", st == 200 and r.get("count") >= 1, (st, r))
    st, r = post("/api/pin", {"chatId": "sess_nope", "on": True})
    check("...a chat that isn't there: 400 with the reason", st == 400 and "isn't on this Mac" in r.get("error", ""), (st, r))
    r = urllib.request.Request("http://127.0.0.1:%s/api/pin" % PORT, data=b'{"chatId": "sess_a", "on": true}', method="POST",
                               headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(r, timeout=10)
        refused = False
    except urllib.error.HTTPError as e:
        refused = e.code in (401, 403)
    check("...and without the sign-in token: refused", refused)
finally:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()

print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
