#!/usr/bin/env python3
"""Making a folder from the phone ("New folder" in the Move to folder list).
Runs a throwaway server against a temp copy of the Session Folders layout and
fake chats. Never touches the real layout.json, the real sessions, the real
keys, or the server on 8787."""
import json
import os
import secrets
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get("KP_FOLDERS_PORT", "8793")
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read

fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-folders-"))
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
        {"id": "fB1", "name": "B stuff", "project": keyB},
    ],
    "assignments": {SID["a1"]: "fA1"},
    "_customField": "keep me",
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


def make(chat, name, auth=True):
    return req("POST", "/api/folder", {"chatId": chat, "name": name}, auth=auth)


def undo(chat, folder, prev):
    return req("POST", "/api/folder/undo", {"chatId": chat, "folderId": folder, "prevFolderId": prev})


def listed(key):
    _, d = req("GET", "/api/chats?project=" + urllib.request.quote(key))
    return d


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

    check("making a folder without a token is refused", make(SID["a2"], "Research", auth=False)[0] == 401)

    # a new folder in the chat's own project, and the chat moves into it
    code, r = make(SID["a2"], "  Research  ")
    check("New folder 'Research' for a2", code == 200 and r.get("created") is True
          and r.get("folderName") == "Research" and r.get("prevFolderId") is None, (code, r))
    rid = r.get("folderId") or ""
    check("id in the extension's format (base 36)", re.fullmatch(r"[0-9a-z]{12,}", rid) is not None, rid)
    lay = layout_now()
    made = [f for f in lay["folders"] if f.get("id") == rid]
    check("folder written with id, name and project only",
          made == [{"id": rid, "name": "Research", "project": keyA}], made)
    check("a2 assigned to it", lay["assignments"].get(SID["a2"]) == rid)
    check("other folders and keys kept", len(lay["folders"]) == 3 and lay.get("_customField") == "keep me"
          and lay["assignments"].get(SID["a1"]) == "fA1")
    d = listed(keyA)
    check("the phone's list shows the folder", any(f["id"] == rid for f in d.get("folders", [])), d.get("folders"))
    check("the phone's list shows a2 in it", any(c["id"] == SID["a2"] and c.get("folderId") == rid
                                                 for c in d.get("chats", [])))
    check("project B doesn't see it", not any(f["id"] == rid for f in listed(keyB).get("folders", [])))

    # the same name, any capitals, reuses the folder
    code, r2 = make(SID["a1"], "research")
    check("'research' for a1 reuses Research", code == 200 and r2.get("created") is False
          and r2.get("folderId") == rid and r2.get("folderName") == "Research"
          and r2.get("prevFolderId") == "fA1", (code, r2))
    check("no second folder made", len(layout_now()["folders"]) == 3)

    # Undo of a reuse: a1 goes back to Folder A, Research stays (a2 is still in it)
    code, u = undo(SID["a1"], rid, "fA1")
    check("Undo puts a1 back in Folder A", code == 200 and u.get("folderId") == "fA1"
          and u.get("folderName") == "Folder A" and u.get("removedFolder") is False, (code, u))
    check("Research kept while a2 is in it", any(f["id"] == rid for f in layout_now()["folders"]))

    # Undo of the first one: a2 back to no folder, Research removed (empty, made by the phone)
    code, u = undo(SID["a2"], rid, None)
    check("Undo puts a2 back in no folder", code == 200 and u.get("folderId") is None, (code, u))
    check("Undo removes the empty folder it made", u.get("removedFolder") is True
          and not any(f["id"] == rid for f in layout_now()["folders"]))
    check("a2 has no assignment", SID["a2"] not in layout_now()["assignments"])

    # Undo never removes a folder made in Kiro
    code, u = undo(SID["a1"], "fA1", None)
    check("Undo never removes a folder made in Kiro", code == 200 and u.get("removedFolder") is False
          and any(f["id"] == "fA1" for f in layout_now()["folders"]), (code, u))
    move_back = req("POST", "/api/move", {"chatId": SID["a1"], "folderId": "fA1"})
    check("(a1 moved back into Folder A for the next checks)", move_back[0] == 200)

    # names: tidied, limited, unicode fine
    code, r = make(SID["a2"], "  Big \n\t  plan ")
    check("spaces, tabs and line breaks fold to one space", code == 200 and r.get("folderName") == "Big plan", (code, r))
    code, r = make(SID["a2"], "R\u00e9vision \u2728")
    check("unicode name kept", code == 200 and r.get("folderName") == "R\u00e9vision \u2728", (code, r))
    check("unicode name intact on disk", "R\u00e9vision \u2728" in open(layout, encoding="utf-8").read())
    count = len(layout_now()["folders"])
    code, r = make(SID["a2"], "   ")
    check("empty name refused", code == 400 and "name" in r.get("error", ""), (code, r))
    code, r = make(SID["a2"], "x" * 41)
    check("41 characters refused", code == 400 and "40" in r.get("error", ""), (code, r))
    code, r = make(SID["a2"], "y" * 40)
    check("40 characters allowed", code == 200 and r.get("created") is True, (code, r))
    check("refused names wrote nothing", len(layout_now()["folders"]) == count + 1)

    # a name used in another project makes a new folder in this one
    code, r = make(SID["b1"], "Folder A")
    check("'Folder A' for a project-B chat makes B's own", code == 200 and r.get("created") is True
          and r.get("folderId") != "fA1", (code, r))
    fb = [f for f in layout_now()["folders"] if f.get("id") == r.get("folderId")]
    check("it belongs to project B", fb and fb[0].get("project") == keyB, fb)

    check("unknown chat refused", make("sess_does-not-exist", "X")[0] == 400)

    # a broken layout file is never overwritten
    open(layout, "w").write("{ this is not json ")
    code, r = make(SID["a2"], "Anything")
    check("broken layout -> refused with the plain message", code == 400
          and r.get("error", "").startswith("Couldn't make it."), (code, r))
    check("broken layout left as-is", open(layout).read() == "{ this is not json ")

    # valid JSON in the wrong shape lists as no folders, and the file is left exactly as it was
    for label, shape, want_folders, want_a2 in (
            ("folders is an object", {"folders": {"not": "a list"}, "assignments": {}}, [], None),
            ("the whole file is a list", ["x"], [], None),
            ("assignments is a list", {"folders": [{"id": "fA1", "name": "Folder A", "project": keyA}], "assignments": ["x"]},
             [{"id": "fA1", "name": "Folder A"}], None),
            ("odd entries inside folders and assignments",
             {"folders": [1, "x", {"id": ["u"], "project": keyA}, {"id": "ok", "name": 5, "project": keyA}],
              "assignments": {SID["a1"]: ["l"], SID["a2"]: "ok", "c": 5}},
             [{"id": "ok", "name": "Folder"}], "ok")):
        json.dump(shape, open(layout, "w"))
        before = open(layout).read()
        try:
            code, d = req("GET", "/api/chats?project=" + urllib.request.quote(keyA))
        except Exception as e:   # the server dropped the request: it failed inside
            code, d = 0, {"error": type(e).__name__}
        check("the chat list still loads when the layout has " + label, code == 200 and d.get("folders") == want_folders,
              (code, d.get("folders"), d.get("error")))
        a2 = next((c for c in d.get("chats", []) if c["id"] == SID["a2"]), {})
        check("and a2's folder is as that file allows (" + label + ")", code == 200 and a2.get("folderId") == want_a2, a2)
        check("and the layout file is left as it was (" + label + ")", open(layout).read() == before)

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
