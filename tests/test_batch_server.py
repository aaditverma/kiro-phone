#!/usr/bin/env python3
"""The 11 Dec batch, server side: a waiting command's countdown and workspace name, New reply
(green until the chat is opened on the phone), drafts kept on the Mac, and screenshots sent
with a message. Its own port, token, sessions folder and state files; nothing real is touched."""
import json
import os
import secrets
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get("KP_BATCH_PORT", "8817")
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read
fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-batch-"))
open(os.path.join(tmp, "token"), "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = os.path.join(tmp, "token")
projA = os.path.join(tmp, "projA")
os.makedirs(projA)
keyA = os.path.realpath(projA).lower()
sessions = os.path.join(tmp, "sessions")
leases = os.path.join(tmp, "session-leases")
os.makedirs(leases)
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
json.dump({"main_workspace": projA}, open(os.path.join(tmp, "local.json"), "w"))

SID, DIRS = {}, {}
_n = [0]


def row(ptype, **kw):
    _n[0] += 1
    t = time.time() - 600 + _n[0]
    return {"id": "r%d" % _n[0], "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".000Z",
            "payload": dict(type=ptype, **kw)}


def turn(reply, stop="end_turn"):
    return [row("user", content="do it"), row("turn_start"), row("assistant", operationType="Say", content=reply),
            row("turn_end", stopReason=stop)]


def write_rows(name, rows, mode="a"):
    with open(os.path.join(DIRS[name], "messages.jsonl"), mode) as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def make_chat(name, i, rows):
    sid = "sess_%08d-0000-4000-8000-%012d" % (i, i)
    d = os.path.join(sessions, "h0", sid)
    os.makedirs(d)
    SID[name], DIRS[name] = sid, d
    json.dump({"id": sid, "title": "chat " + name, "workspacePaths": [projA], "status": "idle"},
              open(os.path.join(d, "session.json"), "w"))
    write_rows(name, rows, "w")


make_chat("a1", 1, turn("First answer."))
make_chat("a2", 2, [row("user", content="hi")])

env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_PORT=PORT, KIRO_PHONE_PROMPT_WAIT="4",
           KIRO_PHONE_PROMPT_OFFER="1.5", KIRO_PHONE_BRIDGE_FRESH="3", KIRO_PHONE_UPLOAD_MAX="4000",
           KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"))
srv = None


def start():
    global srv
    srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=1)
            return True
        except Exception:
            time.sleep(0.1)
    return False


def stop():
    if srv and srv.poll() is None:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except subprocess.TimeoutExpired:
            srv.kill()


def req(method, path, body=None, auth="token", headers=None, raw=None, timeout=20):
    h = {"Content-Type": "application/json"}
    if auth == "token":
        h["Authorization"] = "Bearer " + TOKEN
    elif auth == "mac":
        h["Authorization"] = "Bearer " + open(os.path.join(tmp, "mac-key")).read().strip()
    elif auth == "ext":
        h["Authorization"] = "Bearer " + open(os.path.join(tmp, "ext-key")).read().strip()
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


def chat_item(name):
    for c in req("GET", "/api/chats?project=" + keyA)[1].get("chats", []):
        if c["id"] == SID[name]:
            return c
    return {}


# ---- 1. a waiting command's countdown and names ----
def part_countdown():
    s, r = req("POST", "/api/approvals", {"project": keyA, "on": True})
    check("approvals on for the main workspace", s == 200 and r.get("on") is True, r)
    cmd = "python3 tests/run_all.py 2>&1 | tail -20 && echo " + "x" * 300
    out = {}

    def hook():
        out["r"] = req("POST", "/hook", {"command": cmd, "session_id": SID["a1"], "cwd": projA,
                                         "description": "Run the full test suite"}, timeout=200)
    t = threading.Thread(target=hook)
    t.start()
    p = None
    for _ in range(50):
        st = req("GET", "/api/state")[1]
        if st.get("pending"):
            p = st["pending"][0]
            break
        time.sleep(0.1)
    check("a waiting command shows", p is not None)
    if p:
        check("it has the seconds left, about 180", isinstance(p.get("left"), int) and 170 <= p["left"] <= 180, p)
        check("it names the chat and the workspace", p.get("chatTitle") == "chat a1" and p.get("projectName") == "projA", p)
        check("the whole command, not cut at 240", p.get("command") == cmd, len(p.get("command") or ""))
        check("Kiro's line about the command comes too", p.get("desc") == "Run the full test suite", p.get("desc"))
        req("POST", "/api/decide", {"id": p["id"], "decision": "allow"})
    t.join(10)
    check("allowing it answers the gate", (out.get("r") or (0, {}))[1].get("action") == "allow", out)
    req("POST", "/api/approvals", {"project": keyA, "on": False})


# ---- 2. New reply: green until the phone opens the chat ----
def part_new_reply():
    check("before anything: a1's old answer is not a new reply", chat_item("a1").get("newReply") is False, chat_item("a1"))
    check("seen.json written on first use", os.path.exists(os.path.join(tmp, "seen.json")))
    write_rows("a1", turn("Second answer."))
    check("a new answer turns a1 green", chat_item("a1").get("newReply") is True, chat_item("a1"))
    s, d = req("GET", "/api/chat?id=" + SID["a1"])
    check("opening a1 on the phone works", s == 200 and d.get("id") == SID["a1"], s)
    check("after opening it, a1 is no longer a new reply", chat_item("a1").get("newReply") is False, chat_item("a1"))
    write_rows("a1", turn("Stopped.", "cancelled"))
    check("a turn you stopped doesn't turn it green", chat_item("a1").get("newReply") is False, chat_item("a1"))
    write_rows("a1", turn("Broke.", "error"))
    check("a turn that hit an error doesn't either", chat_item("a1").get("newReply") is False, chat_item("a1"))
    check("a2 has never answered: not green", chat_item("a2").get("newReply") is False, chat_item("a2"))
    write_rows("a2", [row("turn_start"), row("assistant", operationType="Say", content="Working on it.")])
    check("a2 mid-turn is Working, not green", chat_item("a2").get("state") == "working" and chat_item("a2").get("newReply") is False,
          chat_item("a2"))
    write_rows("a2", [row("turn_end", stopReason="end_turn")])
    check("a2's first finish turns it green", chat_item("a2").get("newReply") is True, chat_item("a2"))
    stop()
    check("server restarts", start())
    check("a new reply stays green across a restart", chat_item("a2").get("newReply") is True, chat_item("a2"))
    check("and a seen one stays seen", chat_item("a1").get("newReply") is False, chat_item("a1"))


# sending a message the way the phone does, with a stand-in for the Kiro Phone bridge
WIN = "winBATCH0001"


def prompting_ready():
    s, _ = req("POST", "/mac/prompt/enable", {"target": projA}, auth="mac")
    req("POST", "/api/approvals", {"project": keyA, "on": True})
    s2, r2 = req("POST", "/api/prompting", {"project": keyA, "on": True})
    for name in ("a1", "a2"):
        json.dump({"v": 1, "pid": os.getpid(), "clientName": "kiro-ide"},
                  open(os.path.join(leases, SID[name] + ".lease"), "w"))
    req("POST", "/ext/next", {"window": WIN, "folders": [projA], "ok": True}, auth="ext")
    return s == 200 and s2 == 200 and r2.get("on") is True


def send(name, text, files=None):
    """POST /api/prompt in a thread; the stand-in bridge takes the job and reports it done.
    Returns (status, reply, the text the bridge was handed)."""
    out = {}
    body = {"chatId": SID[name], "text": text}
    if files is not None:
        body["files"] = files

    def run():
        out["r"] = req("POST", "/api/prompt", body)
    t = threading.Thread(target=run)
    t.start()
    job = None
    end = time.time() + 4
    while time.time() < end and t.is_alive():
        s, r = req("POST", "/ext/next", {"window": WIN, "folders": [projA], "ok": True}, auth="ext")
        if r.get("job"):
            job = r["job"]
            break
        time.sleep(0.1)
    if job:
        req("POST", "/ext/result", {"window": WIN, "id": job["id"], "outcome": "done"}, auth="ext")
    t.join(10)
    s, r = out.get("r") or (0, {})
    return s, r, (job or {}).get("text")


# ---- 3. drafts kept on the Mac ----
def part_drafts():
    text = "also check the error when the alert can't be sent"
    s, r = req("POST", "/api/draft", {"chatId": SID["a1"], "text": text})
    check("saving a draft works", s == 200 and r.get("saved") is True, (s, r))
    check("the list shows the draft's start", chat_item("a1").get("draft") == text, chat_item("a1"))
    check("and when it was saved (newest draft first)", abs((chat_item("a1").get("draftAt") or 0) - time.time()) < 60, chat_item("a1"))
    s, d = req("GET", "/api/chat?id=" + SID["a1"])
    check("the chat has the whole draft", d.get("draft") == text, d.get("draft"))
    mode = stat.S_IMODE(os.stat(os.path.join(tmp, "drafts.json")).st_mode)
    check("drafts.json is private to you (0600)", mode == 0o600, oct(mode))
    long = "word " * 1200
    req("POST", "/api/draft", {"chatId": SID["a2"], "text": long})
    s, d2 = req("GET", "/api/chat?id=" + SID["a2"])
    check("a draft is cut at 4,000 characters", len(d2.get("draft") or "") == 4000, len(d2.get("draft") or ""))
    check("the list shows at most 80 characters of it", len(chat_item("a2").get("draft") or "") <= 80, chat_item("a2").get("draft"))
    s, r = req("POST", "/api/draft", {"chatId": SID["a2"], "text": "   "})
    check("an emptied box deletes the draft", s == 200 and chat_item("a2").get("draft") is None, chat_item("a2"))
    s, r = req("POST", "/api/draft", {"chatId": "sess_nope", "text": "x"})
    check("a draft for an unknown chat is refused", s == 400, (s, r))
    check("prompting ready for the send test", prompting_ready())
    s, r, handed = send("a1", "please look again")
    check("sending a1's message works", s == 200 and r.get("ok") is True, (s, r))
    check("the bridge got the message as typed", handed == "please look again", handed)
    check("sent: a1's draft is gone", chat_item("a1").get("draft") is None, chat_item("a1"))
    s, d = req("GET", "/api/chat?id=" + SID["a1"])
    check("and the chat no longer has it", d.get("draft") == "", d.get("draft"))


# ---- 4. screenshots sent with a message ----
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 200
JPG = b"\xff\xd8\xff\xe0" + b"\0" * 200
WEBP = b"RIFF\0\0\0\0WEBPVP8 " + b"\0" * 200


# A Samsung-style screenshot name, built in pieces (as one word it looks like a key to the leak check).
SAMSUNG_NAME = "_".join(["Screenshot", "2026" + "1211", "1542" + "30", "Chrome"]) + ".png"


def upload(name, data, filename=SAMSUNG_NAME):
    from urllib.parse import quote
    req("POST", "/ext/next", {"window": WIN, "folders": [projA], "ok": True}, auth="ext")   # the bridge checks in
    return req("POST", "/api/upload?chat=" + SID[name], raw=data,
               headers={"Content-Type": "application/octet-stream", "X-File-Name": quote(filename)})


def part_upload():
    up = os.path.join(projA, ".kiro-phone-uploads")
    elsewhere = os.path.join(tmp, "elsewhere")
    os.makedirs(elsewhere)
    os.symlink(elsewhere, up)
    s, r = upload("a1", PNG)
    check("an uploads folder that is a link is refused", s == 400 and os.listdir(elsewhere) == [], (s, r))
    os.remove(up)
    s, r = upload("a1", PNG)
    check("a PNG is saved", s == 200 and r.get("ok") is True, (s, r))
    path = r.get("path") or ""
    full = os.path.join(projA, path)
    check("it lands in the chat's workspace, .kiro-phone-uploads/", path.startswith(".kiro-phone-uploads/") and os.path.isfile(full), path)
    check("the file is the picture", os.path.isfile(full) and open(full, "rb").read() == PNG)
    check("the file is private to you (0600)", os.path.isfile(full) and stat.S_IMODE(os.stat(full).st_mode) == 0o600)
    gi = os.path.join(up, ".gitignore")
    check("the folder tells git to leave it out", os.path.isfile(gi) and "\n*\n" in open(gi).read())
    import re as _re
    check("the name is readable and has no long token-like run",
          path.endswith(".png") and "Screenshot" in path and not _re.search(r"[A-Za-z0-9_-]{24,}", path), path)
    s2, r2 = upload("a1", JPG, "IMG_1.jpeg")
    s3, r3 = upload("a1", WEBP, "x.webp")
    check("JPG and WebP are taken, named by what they are", s2 == 200 and s3 == 200 and
          r2.get("path", "").endswith(".jpg") and r3.get("path", "").endswith(".webp"), (s2, r2, s3, r3))
    s, r = upload("a1", b"%PDF-1.7 not yet", "statement.pdf")
    check("a PDF is refused for now", s == 400 and "PNG" in (r.get("error") or ""), (s, r))
    s, r = upload("a1", PNG + b"\0" * 5000)
    check("a picture over the limit is refused", s == 413, (s, r))
    s, r = req("POST", "/api/upload?chat=sess_nope", raw=PNG, headers={"Content-Type": "application/octet-stream"})
    check("an unknown chat is refused", s == 400, (s, r))
    s, r, handed = send("a1", "why does it still show the old error?", [path])
    check("the message with its picture is sent", s == 200 and r.get("ok") is True, (s, r))
    check("the chat is told where the picture is",
          bool(handed) and handed.startswith("why does it still show the old error?") and ("- " + path) in handed
          and "Attached from my phone" in handed, handed)
    s, r, handed = send("a1", "", [r2["path"]])
    check("a picture alone, with no words, can be sent", s == 200 and (handed or "").startswith("Attached from my phone"), (s, r, handed))
    for bad in (["../../etc/passwd.png"], [".kiro-phone-uploads/missing.png"], ["x.png"], [path] * 4):
        s, r, _ = send("a1", "look", bad)
        check("refused: " + str(bad)[:50], s == 400, (s, r))
    req("POST", "/api/prompting", {"project": keyA, "on": False})
    s, r = upload("a1", PNG)
    check("with Prompting off, a picture can't be sent either", s == 400, (s, r))


#@@MORE_PARTS@@

try:
    check("server starts", start())
    part_countdown()
    part_new_reply()
    part_drafts()
    part_upload()
    #@@MORE_CALLS@@
finally:
    stop()

print("\n" + ("ALL PASSED" if not fails else "%d FAILED" % len(fails)))
sys.exit(1 if fails else 0)
