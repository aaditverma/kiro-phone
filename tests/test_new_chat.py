#!/usr/bin/env python3
"""A new chat from the phone (FEATURES #6, 23 Dec): the home list's new-chat state, POST /api/newchat handed only to
a new-enough bridge in a Kiro window opened on that very workspace, the chat it reports, the daily cap (10; 3 here, to keep it quick), the first
message counted and labelled as from the phone, uploads and the / list by workspace. Its own port, token, sessions
folder and state files; fake bridges; nothing real is touched."""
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
PORT = os.environ.get("KP_NEWCHAT_PORT", "8873")
TOKEN = secrets.token_hex(24)
fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-newchat-"))
open(os.path.join(tmp, "token"), "w").write(TOKEN + "\n")
projA = os.path.join(tmp, "projA")
os.makedirs(projA)
keyA = os.path.realpath(projA).lower()
sessions = os.path.join(tmp, "sessions")
os.makedirs(os.path.join(sessions, "h0"))
os.makedirs(os.path.join(tmp, "session-leases"))
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
json.dump({"main_workspace": projA}, open(os.path.join(tmp, "local.json"), "w"))
skill = os.path.join(tmp, "skills-home", "brainstorming")
os.makedirs(skill)
open(os.path.join(skill, "SKILL.md"), "w").write("---\nname: brainstorming\ndescription: x\n---\n")
_n = [0]


def row(ptype, **kw):
    _n[0] += 1
    return {"id": "r%d" % _n[0], "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".000Z",
            "payload": dict(type=ptype, **kw)}


def write_chat(sid, text, status="idle"):
    """What Kiro writes for a chat: its folder, session.json and messages.jsonl."""
    d = os.path.join(sessions, "h0", sid)
    os.makedirs(d, exist_ok=True)
    json.dump({"id": sid, "title": "chat " + sid[-4:], "workspacePaths": [projA], "status": status},
              open(os.path.join(d, "session.json"), "w"))
    with open(os.path.join(d, "messages.jsonl"), "w") as f:
        f.write(json.dumps(row("user", content=text)) + "\n")


write_chat("sess_00000001-0000-4000-8000-000000000001", "an older chat")
env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_PORT=PORT, KIRO_PHONE_TOKEN_FILE=os.path.join(tmp, "token"),
           KIRO_PHONE_BRIDGE_FRESH="3", KIRO_PHONE_NEWCHAT_DAILY="3", KIRO_PHONE_PROMPT_OFFER="1.5", KIRO_PHONE_NEWCHAT_WAIT="6",
           KIRO_PHONE_SKILLS=os.path.join(tmp, "skills-home"), KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"))
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def req(method, path, body=None, auth="token", raw=None, headers=None, timeout=20):
    h = {"Content-Type": "application/json"}
    if auth == "token":
        h["Authorization"] = "Bearer " + TOKEN
    elif auth in ("mac", "ext"):
        h["Authorization"] = "Bearer " + open(os.path.join(tmp, auth + "-key")).read().strip()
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


def bridge(win, folders, version):
    """One ask from a fake bridge; returns the job it was handed, or None."""
    s, r = req("POST", "/ext/next", {"window": win, "folders": folders, "ok": True, "version": version}, auth="ext")
    return r.get("job") if s == 200 else None


def report(win, job, outcome, chat_id="", reason=""):
    return req("POST", "/ext/result", {"window": win, "id": job["id"], "outcome": outcome, "chatId": chat_id,
                                       "reason": reason}, auth="ext")


def state():
    return req("GET", "/api/chats?project=" + keyA)[1].get("newChat") or {}


def start_new(text, files=None):
    """POST /api/newchat in a thread (it waits for a window); returns (thread, holder of the reply)."""
    out = {}
    body = {"project": keyA, "text": text}
    if files is not None:
        body["files"] = files

    def run():
        out["r"] = req("POST", "/api/newchat", body)
    t = threading.Thread(target=run)
    t.start()
    return t, out


def take(win, folders, version, others=(), secs=4):
    """Ask as `win` until it's handed a job; every window in `others` asks too and must get nothing."""
    end, stray = time.time() + secs, []
    while time.time() < end:
        for o in others:
            j = bridge(*o)
            if j:
                stray.append(o[0])
        j = bridge(win, folders, version)
        if j:
            return j, stray
        time.sleep(0.1)
    return None, stray


def make(win, sid, text, others=()):
    """The happy path: a new chat asked for, started by `win` (Kiro writes its folder), its words taken."""
    t, out = start_new(text)
    job, stray = take(win, [projA], "0.1.7", others)
    if job:
        report(win, job, "created", sid)
        write_chat(sid, job["text"], "in_progress")
        report(win, job, "accepted")
        report(win, job, "done")
    t.join(15)
    return job, stray, out.get("r") or (0, {})
def used_today():
    try:
        return json.load(open(os.path.join(tmp, "prompt-count.json"))).get("count", 0)
    except (OSError, ValueError):
        return 0


SID1, SID2, SID3 = ("sess_%08d-0000-4000-8000-%012d" % (i, i) for i in (91, 92, 93))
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
    for _ in range(50):   # the server writes its Mac and bridge keys as it starts
        if os.path.exists(os.path.join(tmp, "mac-key")) and os.path.exists(os.path.join(tmp, "ext-key")):
            break
        time.sleep(0.1)
    check("with Prompting off here, no new-chat button", state() == {"show": False}, state())
    req("POST", "/mac/prompt/enable", {"target": projA}, auth="mac")
    req("POST", "/api/approvals", {"project": keyA, "on": True})
    s, r = req("POST", "/api/prompting", {"project": keyA, "on": True})
    check("prompting on for the workspace", s == 200 and r.get("on") is True, (s, r))
    st = state()
    check("no Kiro window on it: the button shows greyed, saying to open it", st.get("show") is True and st.get("can") is False
          and st.get("note") == "Open projA in a Kiro window on your Mac.", st)
    bridge("wparent01", [tmp], "0.1.7")
    st = state()
    check("a window on a folder above it isn't enough (the chat would land in that workspace)", st.get("can") is False
          and st.get("note") == "Open projA in a Kiro window on your Mac.", st)
    bridge("wold00001", [projA], "0.1.6")
    st = state()
    check("an older bridge on it: greyed, saying to reload that window", st.get("can") is False
          and st.get("note") == "Reload the projA window on the Mac first.", st)
    bridge("wnew00001", [projA], "0.1.7")
    st = state()
    import re as _re
    _src = open(os.path.join(APP, "server.py")).read()
    check("the cap is 10 a day unless set otherwise", '"KIRO_PHONE_NEWCHAT_DAILY", "10"' in _src)
    check("a new-enough bridge on it: the button works, 3 of 3 left", st.get("can") is True and st.get("left") == 3
          and st.get("daily") == 3, st)
    s, r = req("POST", "/api/newchat", {"project": keyA, "text": "  "})
    check("nothing typed: refused", s == 400 and r.get("error") == "Type a message first.", (s, r))
    before = used_today()
    others = [("wparent01", [tmp], "0.1.7"), ("wold00001", [projA], "0.1.6")]
    job, stray, (s, r) = make("wnew00001", SID1, "plan a dark mode for the home screen", others)
    check("the window on that workspace with the new bridge is asked to start it", bool(job) and job.get("kind") == "create"
          and job.get("text") == "plan a dark mode for the home screen", job)
    check("...and no other window is", stray == [], stray)
    check("the phone gets the new chat's id", s == 200 and r.get("ok") is True and r.get("chatId") == SID1, (s, r))
    listed = [c["id"] for c in req("GET", "/api/chats?project=" + keyA)[1].get("chats", [])]
    check("...and it's in the workspace's list", SID1 in listed, listed)
    check("its first message counts as one of the day's messages", used_today() == before + 1, (before, used_today()))
    sent = json.load(open(os.path.join(tmp, "prompts-sent.json"))).get("sent", [])
    check("...and shows as from your phone", any(x.get("chat") == SID1 for x in sent), sent)
    check("2 of 3 new chats left today", state().get("left") == 2, state())
    # a window that can't start one hands it on to the next window on that workspace
    bridge("wbad00001", [projA], "0.1.7")
    bridge("wnew00001", [projA], "0.1.7")
    t, out = start_new("second one")
    job, _ = take("wbad00001", [projA], "0.1.7")
    bridge("wnew00001", [projA], "0.1.7")
    if job:
        report("wbad00001", job, "refused", reason="could not start a chat: test")
    job2, _ = take("wnew00001", [projA], "0.1.7")
    if job2:
        report("wnew00001", job2, "created", SID2)
        write_chat(SID2, job2["text"], "in_progress")
        report("wnew00001", job2, "accepted")
        report("wnew00001", job2, "done")
    t.join(15)
    s, r = out.get("r") or (0, {})
    check("a window that couldn't start it hands it to the next one on that workspace", bool(job) and bool(job2)
          and job2.get("id") == job.get("id") and s == 200 and r.get("chatId") == SID2, (job, job2, s, r))
    # no window takes it in time: refused, and nothing used up
    used, left = used_today(), state().get("left")
    bridge("wnew00001", [projA], "0.1.7")
    t, out = start_new("nobody answers")
    t.join(20)
    s, r = out.get("r") or (0, {})
    check("no window takes it in time: refused in plain words", s == 400 and r.get("error") == "Couldn't start a chat on the Mac. Try again.", (s, r))
    check("...and nothing is used up", used_today() == used and state().get("left") == left == 1, (used_today(), state()))
    # a picture with a new chat's first message goes to its workspace, and the message names it
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 200
    bridge("wnew00001", [projA], "0.1.7")   # its window checks in again after that wait
    s, r = req("POST", "/api/upload?project=" + keyA, raw=png,
               headers={"Content-Type": "application/octet-stream", "X-File-Name": "shot.png"})
    pic = r.get("path") or ""
    check("a picture for a new chat is saved in its workspace", s == 200 and os.path.isfile(os.path.join(projA, pic)), (s, r))
    bridge("wnew00001", [projA], "0.1.7")
    t, out = start_new("what's wrong here?", [pic])
    job3, _ = take("wnew00001", [projA], "0.1.7")
    if job3:
        report("wnew00001", job3, "created", SID3)
        write_chat(SID3, job3["text"], "in_progress")
        report("wnew00001", job3, "accepted")
        report("wnew00001", job3, "done")
    t.join(15)
    s, r = out.get("r") or (0, {})
    check("...and the first message names it", s == 200 and bool(job3) and "Attached from my phone" in job3.get("text", "")
          and ("- " + pic) in job3.get("text", ""), (s, r, job3))
    # the third was the last today
    bridge("wnew00001", [projA], "0.1.7")
    st = state()
    check("3 new chats today: the button greys, saying so", st.get("can") is False and st.get("left") == 0
          and st.get("note") == "3 new chats today. More tomorrow.", st)
    s, r = req("POST", "/api/newchat", {"project": keyA, "text": "a fourth"})
    check("...and a fourth is refused", s == 400 and r.get("error") == "3 new chats today. More tomorrow.", (s, r))
    s, r = req("POST", "/api/upload?project=" + keyA, raw=png, headers={"Content-Type": "application/octet-stream"})
    check("...so are its pictures", s == 400, (s, r))
    s, r = req("GET", "/api/skills?project=" + keyA)
    check("the / list for a new chat: the workspace's skills", s == 200 and r.get("skills") == ["brainstorming"], (s, r))
    s, r = req("GET", "/api/skills?project=nope")
    check("...not for a workspace that isn't enabled", s == 404, (s, r))
    req("POST", "/api/prompting", {"project": keyA, "on": False})
    check("Prompting switched off: no button", state() == {"show": False}, state())
    s, r = req("POST", "/api/newchat", {"project": keyA, "text": "x"})
    check("...and no new chat", s == 400 and r.get("error") == "Prompting is off here.", (s, r))
    s, r = req("POST", "/api/newchat", {"project": keyA, "text": "x"}, auth=None)
    check("only for you (no sign-in, no new chat)", s == 401, s)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except subprocess.TimeoutExpired:
        srv.kill()

print("\n" + ("ALL PASSED" if not fails else "%d FAILED" % len(fails)))
sys.exit(1 if fails else 0)
