#!/usr/bin/env python3
"""The phone and the Session Folders add-on share one folders file. This makes and
moves folders from the phone (a throwaway Kiro Phone server), then reads the same
file with the add-on's own code (session-folders/layout.js and sessions.js, run in
Node), and the other way round. A change to the file's format on either side fails
here. Sample chats and a temp folders file only; the real ones are never touched.
Needs Node.js (skipped without it)."""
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

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(APP, "session-folders")
PORT = os.environ.get("KP_SHARED_PORT", "8791")
TOKEN = secrets.token_hex(24)
fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


if not shutil.which("node"):
    print("skipped: Node.js is not installed")
    sys.exit(0)

tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-shared-"))   # no symlinks: both sides use the same paths
kiro_home = os.path.join(tmp, "kiro")
sessions = os.path.join(kiro_home, "sessions")
storage = os.path.join(tmp, "storage")
layout = os.path.join(storage, "layout.json")
alpha = os.path.join(tmp, "projects", "alpha")
beta = os.path.join(tmp, "projects", "beta")
os.makedirs(alpha)
os.makedirs(beta)
os.makedirs(storage)
SID = {}
for i, (name, proj) in enumerate([("a1", alpha), ("a2", alpha), ("b1", beta)]):
    sid = "sess_%08d-0000-4000-8000-%012d" % (i + 1, i + 1)
    SID[name] = sid
    d = os.path.join(sessions, "h%d" % i, sid)
    os.makedirs(d)
    when = "2026-12-11T0%d:00:00Z" % (i + 1)
    json.dump({"id": sid, "title": "chat " + name, "rootPaths": [proj], "workspacePaths": [proj], "status": "idle",
               "createdAt": when, "lastModifiedAt": when}, open(os.path.join(d, "session.json"), "w"))
    open(os.path.join(d, "messages.jsonl"), "w").write(
        json.dumps({"timestamp": when, "payload": {"type": "user", "content": "hi"}}) + "\n")
with open(layout, "w") as f:
    f.write('{\n  "folders": [],\n  "assignments": {}\n}\n')
tok = os.path.join(tmp, "token")
open(tok, "w").write(TOKEN + "\n")
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
key_alpha = alpha.lower()   # the phone's key for alpha's chats (realpath, lower case)

env = dict(os.environ, KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_LAYOUT=layout, KIRO_PHONE_PORT=PORT, KIRO_PHONE_TOKEN_FILE=tok)
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# The add-on's side: its own modules, pointed at the same chats and folders file.
NODE = r"""
const path = require('path');
const ext = process.argv[1], storage = process.argv[2], op = JSON.parse(process.argv[3]);
const { listAllSessions } = require(path.join(ext, 'sessions.js'));
const { Layout } = require(path.join(ext, 'layout.js'));
(async () => {
  const sessions = await listAllSessions();
  const layout = new Layout(storage);
  layout.useSessions(sessions, undefined);
  const byTitle = (t) => sessions.find((s) => s.title === t);
  if (op.add) {
    const s = byTitle(op.add.chat);
    const folder = await layout.addFolder(op.add.name, s.projectKey);
    await layout.assign([s], folder.id);
  }
  const state = layout.readStrict();
  console.log(JSON.stringify({
    chats: sessions.map((s) => ({ title: s.title, project: s.projectKey, folder: layout.folderOf(state, s) || null })),
    folders: state.folders,
  }));
})().catch((e) => { console.error(String(e)); process.exit(1); });
"""


def addon(op=None):
    r = subprocess.run(["node", "-e", NODE, EXT, storage, json.dumps(op or {})], capture_output=True, text=True,
                       timeout=60, env=dict(os.environ, KIRO_HOME=kiro_home))
    if r.returncode != 0:
        return {"error": r.stderr[-300:]}
    return json.loads(r.stdout.strip().splitlines()[-1])


def folder_of(view, title):
    return next((c["folder"] for c in view.get("chats", []) if c["title"] == title), "NOT-LISTED")


def req(method, path, body=None):
    h = {"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN}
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


def phone_folder(chat_id):
    _, d = req("GET", "/api/chats?project=" + urllib.request.quote(key_alpha))
    names = {f["id"]: f["name"] for f in d.get("folders", [])}
    for c in d.get("chats", []):
        if c["id"] == chat_id:
            return names.get(c.get("folderId"))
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

    view = addon()
    check("the add-on reads the sample chats", "error" not in view and len(view.get("chats", [])) == 3, view)
    check("both sides give alpha's chats the same project",
          {c["project"] for c in view.get("chats", []) if c["title"].startswith("chat a")} == {key_alpha}, view)

    # the phone makes a folder; the add-on sees the chat in it
    code, r = req("POST", "/api/folder", {"chatId": SID["a1"], "name": "Plans"})
    check("phone: New folder 'Plans' for a1", code == 200 and r.get("created") is True, (code, r))
    view = addon()
    made = [f for f in view.get("folders", []) if f.get("name") == "Plans"]
    check("add-on: sees the phone's folder in alpha's project", len(made) == 1 and made[0].get("project") == key_alpha, view)
    check("add-on: a1 is in it", made and folder_of(view, "chat a1") == made[0]["id"], view)
    check("add-on: the others are in no folder", folder_of(view, "chat a2") is None and folder_of(view, "chat b1") is None, view)

    # the add-on makes a folder and files a2; the phone sees it
    view = addon({"add": {"chat": "chat a2", "name": "From Kiro"}})
    check("add-on: made 'From Kiro' and filed a2", "error" not in view and folder_of(view, "chat a2") not in (None, "NOT-LISTED"), view)
    check("phone: sees a2 in 'From Kiro'", phone_folder(SID["a2"]) == "From Kiro", phone_folder(SID["a2"]))
    check("phone: a1 still in 'Plans'", phone_folder(SID["a1"]) == "Plans", phone_folder(SID["a1"]))

    # the same name from the phone, other capitals: reused, not doubled
    code, r = req("POST", "/api/folder", {"chatId": SID["a1"], "name": "from kiro"})
    check("phone: 'from kiro' reuses the add-on's folder", code == 200 and r.get("created") is False
          and r.get("folderName") == "From Kiro", (code, r))
    view = addon()
    check("add-on: a1 moved into 'From Kiro', still two folders",
          len(view.get("folders", [])) == 2 and folder_of(view, "chat a1") == folder_of(view, "chat a2"), view)

    # the phone takes a2 out; the add-on agrees
    code, r = req("POST", "/api/move", {"chatId": SID["a2"], "folderId": None})
    check("phone: a2 out of its folder", code == 200, (code, r))
    check("add-on: a2 is in no folder", folder_of(addon(), "chat a2") is None)

    # the phone's Undo removes only its own empty folder; the add-on sees that too
    code, r = req("POST", "/api/folder", {"chatId": SID["a2"], "name": "Scratch"})
    code, u = req("POST", "/api/folder/undo", {"chatId": SID["a2"], "folderId": r.get("folderId"), "prevFolderId": None})
    view = addon()
    check("phone Undo: 'Scratch' gone for the add-on too, the others kept",
          sorted(f["name"] for f in view.get("folders", [])) == ["From Kiro", "Plans"], view)

    raw = open(layout, encoding="utf-8").read()
    check("the file is still in the add-on's shape (2-space indent, newline at the end)",
          raw.endswith("\n") and '\n  "folders"' in raw)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
