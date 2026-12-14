#!/usr/bin/env python3
"""Sending to a chat no Kiro window has loaded (13 Dec 2026): a 0.1.4+ bridge in a Kiro window on that chat's
own folder opens the chat first, then sends. Older bridges and other workspaces' windows never get such a job.
A throwaway server against fake chats, leases and bridges in a temp folder; nothing real is touched."""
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
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get("KP_OPEN_PORT", "8819")
TOKEN = secrets.token_hex(24)
fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-open-"))
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = _tok
projA, projB = os.path.join(tmp, "projA"), os.path.join(tmp, "projB")
os.makedirs(projA)
os.makedirs(projB)
keyA = os.path.realpath(projA).lower()
sessions, leases = os.path.join(tmp, "sessions"), os.path.join(tmp, "session-leases")
os.makedirs(leases)
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
json.dump({"main_workspace": projA}, open(os.path.join(tmp, "local.json"), "w"))
SID = {}
for i, (name, proj) in enumerate([("a1", projA), ("a2", projA), ("b1", projB)]):
    sid = "sess_%08d-0000-4000-8000-%012d" % (i + 1, i + 1)
    SID[name] = sid
    d = os.path.join(sessions, "h%d" % i, sid)
    os.makedirs(d)
    json.dump({"id": sid, "title": "chat " + name, "workspacePaths": [proj], "status": "idle"}, open(os.path.join(d, "session.json"), "w"))
    open(os.path.join(d, "messages.jsonl"), "w").write(json.dumps({"timestamp": "2026-12-07T10:00:00Z", "payload": {"type": "user", "content": "hi"}}) + "\n")


def lease(name, pid):
    json.dump({"v": 1, "pid": pid, "clientName": "kiro-ide"}, open(os.path.join(leases, SID[name] + ".lease"), "w"))


env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_LEASES=leases, KIRO_PHONE_PORT=PORT, KIRO_PHONE_EXPIRY_CHECK="1",
           KIRO_PHONE_PROMPT_WAIT="4", KIRO_PHONE_PROMPT_OFFER="1.5", KIRO_PHONE_BRIDGE_FRESH="3",
           KIRO_PHONE_PROMPT_DAILY="10", KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"))
srv = None


def req(method, path, body=None, auth="token"):
    h = {"Content-Type": "application/json"}
    if auth == "token":
        h["Authorization"] = "Bearer " + TOKEN
    elif auth in ("mac", "ext"):
        h["Authorization"] = "Bearer " + open(os.path.join(tmp, auth + "-key")).read().strip()
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {}


def bridge(window, folders, version):
    return req("POST", "/ext/next", {"window": window, "folders": folders, "ok": True, "version": version}, auth="ext")[1].get("job")


def note(name):
    return req("GET", "/api/chat?id=" + SID[name])[1].get("send") or {}


WINS = {"oldA_window": ([projA], "0.1.3"), "newB_window": ([projB], "0.1.4"), "newA_window": ([projA], "0.1.4")}


def poll_all(active, secs, take=None):
    """Keep the given windows' bridges alive for `secs`; collect any job each is offered."""
    got = {w: [] for w in active}
    end = time.time() + secs
    while time.time() < end:
        for w in active:
            j = bridge(w, *WINS[w])
            if j:
                got[w].append(j)
                if take:
                    take(w, j)
        time.sleep(0.15)
    return got


try:
    srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    up = False
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=1)
            up = True
            break
        except Exception:
            time.sleep(0.1)
    check("server starts", up)
    req("POST", "/mac/prompt/enable", {"target": projA}, auth="mac")
    req("POST", "/api/approvals", {"project": keyA, "on": True})
    s, r = req("POST", "/api/prompting", {"project": keyA, "on": True})
    check("approvals and prompting on for projA", r.get("on") is True, r)

    ss = note("a1")
    check("no window has the chat, no bridge at all: the 'open it in a Kiro window' note", ss.get("show") == "note" and "projA in a Kiro window" in ss.get("note", ""), ss)
    poll_all(["oldA_window"], 0.4)
    ss = note("a1")
    check("an OLD bridge (0.1.3) on its folder can't open a chat: still the note", ss.get("show") == "note", ss)
    poll_all(["oldA_window", "newB_window"], 0.4)
    ss = note("a1")
    check("a new bridge on ANOTHER workspace's folder doesn't count: still the note", ss.get("show") == "note", ss)
    poll_all(["oldA_window", "newB_window", "newA_window"], 0.4)
    ss = note("a1")
    check("a new bridge (0.1.4) on its own folder: the box with Send", ss.get("show") == "box" and ss.get("can") is True, ss)

    # send to the closed chat: only new_A may get the job, and it carries open + the title
    out = {}
    t = threading.Thread(target=lambda: out.update(r=req("POST", "/api/prompt", {"chatId": SID["a1"], "text": "hello"})))
    t.start()
    def take(w, j):
        req("POST", "/ext/result", {"window": w, "id": j["id"], "outcome": "accepted"}, auth="ext")
    got = poll_all(["oldA_window", "newB_window", "newA_window"], 2.5, take)
    t.join(10)
    check("the job for a closed chat goes only to the new bridge on its folder", len(got["newA_window"]) == 1 and not got["oldA_window"] and not got["newB_window"],
          {k: len(v) for k, v in got.items()})
    j = got["newA_window"][0] if got["newA_window"] else {}
    check("...marked open, with the chat's title for Kiro to open it by", j.get("open") is True and j.get("title") == "chat a1" and j.get("chatId") == SID["a1"], j)
    check("...and the phone's Send comes back ok", out.get("r", (0, {}))[0] == 200 and out["r"][1].get("ok") is True, out.get("r"))

    # a chat a window already has loaded: an ordinary job (no open), any window on its folder first
    lease("a2", os.getpid())
    out = {}
    t = threading.Thread(target=lambda: out.update(r=req("POST", "/api/prompt", {"chatId": SID["a2"], "text": "again"})))
    t.start()
    got = poll_all(["oldA_window", "newA_window"], 2.0, take)
    t.join(10)
    jobs = got["oldA_window"] + got["newA_window"]
    check("a loaded chat's job isn't marked open", len(jobs) == 1 and jobs[0].get("open") is False, jobs)

    # the only window that could open it says no: the Send fails at once with a reason, not after the wait
    out = {}
    t0 = time.time()
    t = threading.Thread(target=lambda: out.update(r=req("POST", "/api/prompt", {"chatId": SID["a1"], "text": "third"})))
    t.start()
    def refuse(w, jj):
        req("POST", "/ext/result", {"window": w, "id": jj["id"], "outcome": "refused", "reason": "could not open the chat: test"}, auth="ext")
    poll_all(["oldA_window", "newB_window", "newA_window"], 1.5, refuse)
    t.join(10)
    r = out.get("r", (0, {}))
    check("refused by the one window on its folder: the Send fails quickly with a reason", r[0] >= 400 and "Kiro windows" in (r[1].get("error") or "") and time.time() - t0 < 4, r)

    time.sleep(3.2)   # every bridge goes stale
    ss = note("a1")
    check("all bridges gone: back to the note", ss.get("show") == "note", ss)
finally:
    if srv and srv.poll() is None:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except subprocess.TimeoutExpired:
            srv.kill()

print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
