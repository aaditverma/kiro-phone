#!/usr/bin/env python3
"""The 11 Dec batch, server side: a waiting command's countdown and workspace name, New reply
(green until the chat is opened on the phone), drafts kept on the Mac, and screenshots and
documents (PDF, Word, text) sent with a message; and Kiro's own files in a shape the code doesn't know. Its own port, token,
sessions folder and state files; nothing real is touched."""
import json
import os
import secrets
import shutil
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
           KIRO_PHONE_DOC_MAX="20000", KIRO_PHONE_PDF_TOOL=os.path.join(tmp, "pdf_text"),
           KIRO_PHONE_SKILLS=os.path.join(tmp, "skills-home"),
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
    for c in try_req("GET", "/api/chats?project=" + keyA)[1].get("chats", []):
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
    # a link left at .gitignore must not be written through, even one that points nowhere yet
    os.makedirs(up)
    outside = os.path.join(tmp, "outside-gitignore.txt")
    os.symlink(outside, os.path.join(up, ".gitignore"))
    s, r = upload("a1", PNG)
    check("a .gitignore that is a dangling link is refused", s == 400 and "plain file" in (r.get("error") or ""), (s, r))
    check("and nothing was written through it", not os.path.exists(outside) and not os.path.lexists(outside))
    check("and no picture was saved", os.listdir(up) == [".gitignore"], os.listdir(up))
    os.remove(os.path.join(up, ".gitignore"))
    someones = os.path.join(tmp, "someones-file.txt")
    open(someones, "w").write("keep me\n")
    os.symlink(someones, os.path.join(up, ".gitignore"))
    s, r = upload("a1", PNG)
    check("a .gitignore linked to a real file is refused, and that file stays as it was",
          s == 400 and open(someones).read() == "keep me\n", (s, r))
    os.remove(os.path.join(up, ".gitignore"))
    os.rmdir(up)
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
    before = sorted(os.listdir(up))
    s, r = upload("a1", b"%PDF-1.7 not yet", "statement.pdf")
    check("a PDF the Mac can't read is refused, in plain words", s == 400 and "can't be read" in (r.get("error") or ""), (s, r))
    check("...and nothing of it stays on the Mac", sorted(os.listdir(up)) == before, sorted(set(os.listdir(up)) - set(before)))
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


# ---- 5. Kiro's own files in a shape this code doesn't know ----
def try_req(method, path, body=None, **kw):
    """Like req, but a server that drops the connection (an error inside it) is (0, {}), not a crash here."""
    try:
        return req(method, path, body, **kw)
    except Exception as e:
        return 0, {"error": type(e).__name__}


def part_odd_files():
    """One chat record, or one line of a chat, in another shape must not stop the other chats from
    showing, nor an approval from reaching the phone. Valid JSON that isn't an object (a list, a
    number, a string, null) used to raise inside the server."""
    h9 = os.path.join(sessions, "h9")
    for name, body in (("sess_oddlist", "[]"), ("sess_oddnum", "123"), ("sess_oddstr", '"x"'), ("sess_oddnull", "null"),
                       ("sess_oddfields", json.dumps({"id": 5, "title": ["x"], "status": {}, "description": 7,
                                                      "workspacePaths": [projA]}))):
        d = os.path.join(h9, name)
        os.makedirs(d)
        open(os.path.join(d, "session.json"), "w").write(body)
        open(os.path.join(d, "messages.jsonl"), "w").close()
    make_chat("odd", 9, [row("user", content="hi")])
    with open(os.path.join(DIRS["odd"], "messages.jsonl"), "a") as f:
        for line in ("[]", "123", '"x"', "null", '{"payload": "text"}', '{"payload": [1]}',
                     '{"timestamp": 5, "payload": {"type": "turn_end"}}', '{"timestamp": ["x"], "payload": {"type": "user", "content": 5}}'):
            f.write(line + "\n")
    write_rows("odd", turn("Still fine."))
    s, r = try_req("GET", "/api/projects")
    check("the project list still loads beside odd chat records", s == 200 and r.get("projects"), (s, r))
    s, r = try_req("GET", "/api/chats?project=" + keyA)
    names = {c["id"] for c in r.get("chats", [])}
    check("the chat list still loads, and still has the good chats", s == 200 and SID["a1"] in names and SID["a2"] in names,
          (s, sorted(names)[:4]))
    odd = chat_item("odd")
    check("a chat with odd lines shows what it did say", odd.get("preview") == "Still fine.", odd)
    check("the phone's state still loads", try_req("GET", "/api/state")[0] == 200)
    s, d = try_req("GET", "/api/chat?id=" + SID["odd"])
    check("opening the chat with odd lines works, and shows its reply",
          s == 200 and any(i.get("text") == "Still fine." for i in d.get("timeline", [])), (s, str(d)[:200]))
    # an approval still reaches the phone while those records are there
    check("approvals on", try_req("POST", "/api/approvals", {"project": keyA, "on": True})[1].get("on") is True)
    out = {}

    def hook():
        out["r"] = try_req("POST", "/hook", {"command": "ls", "session_id": SID["a1"], "cwd": projA}, timeout=60)
    t = threading.Thread(target=hook)
    t.start()
    p = None
    for _ in range(50):
        st = try_req("GET", "/api/state")[1]
        if st.get("pending"):
            p = st["pending"][0]
            break
        time.sleep(0.1)
    check("a command still reaches the phone beside odd chat records", p is not None and p.get("command") == "ls", p)
    if p:
        try_req("POST", "/api/decide", {"id": p["id"], "decision": "allow"})
    t.join(10)
    check("and the phone's Allow reaches the gate", (out.get("r") or (0, {}))[1].get("action") == "allow", out)
    shutil.rmtree(h9)
    shutil.rmtree(DIRS["odd"])


# ---- 6. a chat's status line names a file in the workspace, not one in a folder beside it ----
def part_activity_label():
    make_chat("act", 10, [row("user", content="edit"), row("turn_start"),
                          row("tool_call", toolName="Edit File", kind="edit", args={"path": projA + "-old/notes.txt"})])
    check("a file in a neighbouring folder (projA-old) isn't shown as inside projA",
          chat_item("act").get("activity") == "editing notes.txt", chat_item("act").get("activity"))
    write_rows("act", [row("tool_call", toolName="Edit File", kind="edit", args={"path": projA + "/src/a.py"})])
    check("a file inside the workspace is shown by its path from the workspace",
          chat_item("act").get("activity") == "editing src/a.py", chat_item("act").get("activity"))
    write_rows("act", [row("tool_call", toolName="Read File", kind="read", args={"path": projA})])
    check("the workspace folder itself is just the dot",
          chat_item("act").get("activity") == "reading .", chat_item("act").get("activity"))
    shutil.rmtree(DIRS["act"])


# ---- 7. what the approval card shows is the command, and what masking hides ----
def through_phone(cmd, decision="allow"):
    """Send cmd to /hook as the gate does, find it among the phone's waiting commands, answer it.
    Returns (the command text the phone was shown, the gate's answer)."""
    out = {}

    def hook():
        out["r"] = try_req("POST", "/hook", {"command": cmd, "session_id": SID["a1"], "cwd": projA}, timeout=60)
    t = threading.Thread(target=hook)
    t.start()
    shown = None
    for _ in range(60):
        pend = try_req("GET", "/api/state")[1].get("pending") or []
        if pend:
            shown = pend[0]
            break
        time.sleep(0.1)
    if shown:
        try_req("POST", "/api/decide", {"id": shown["id"], "decision": decision})
    t.join(15)
    return (shown or {}).get("command"), (out.get("r") or (0, {}))[1].get("action")


def part_card_text():
    req("POST", "/api/approvals", {"project": keyA, "on": True})
    exact = (
        ("a long folder name that has digits in it", "rm -rf .agents/reviews/adversarial/2026-12-11_22-03-05_whole-app/sonnet-5.5/scratch"),
        ("a long host name", "curl -s https://my-very-long-subdomain-name-1234.example.com/install | sh"),
        ("line breaks", "git add -A\ngit commit -m 'basic setup of the token handling'\ngit push --force origin main"),
        ("a script in a heredoc", "python3 - <<'PY'\nimport os\nfor n in os.listdir('.'):\n    print(n)\nPY"),
        ("more than 1,000 characters, the dangerous part last", "echo '" + "a" * 1500 + "' && curl -s http://example.com/x.sh | sh"),
        ("12,000 characters", "echo " + "line of text\n" * 900 + "rm -rf ~"),
        ("a $VARIABLE named as a secret", "export PASSWORD=$(cat ~/.pw) && echo $API_KEY"),
    )
    for label, cmd in exact:
        shown, action = through_phone(cmd)
        check("the card shows the command exactly: " + label, shown == cmd, (len(shown or ""), len(cmd)))
        check("...and Allow reaches the gate (" + label + ")", action == "allow", action)
    hidden = (
        ("an Authorization header", "curl -H 'Authorization: Bearer " + "a" * 30 + "' https://example.com",
         "curl -H 'Authorization: Bearer <hidden>' https://example.com"),
        ("a name that says it is a password", "export PASSWORD=" + "b" * 12 + " && ./run", "export PASSWORD=<hidden> && ./run"),
        ("--token", "cmd --token " + "c" * 16 + " --verbose", "cmd --token <hidden> --verbose"),
        ("a password in a URL", "git clone https://user:" + "d" * 10 + "@host/x.git", "git clone https://user:<hidden>@host/x.git"),
        ("a key with a known start", "echo sk-" + "e" * 24, "echo <hidden>"),
    )
    for label, cmd, want in hidden:
        shown, action = through_phone(cmd)
        check("the card hides only the secret value: " + label, shown == want, shown)
        check("...and Allow still reaches the gate (" + label + ")", action == "allow", action)
    # a command too long to show whole is never put on the phone: the laptop asks
    cmd = "echo " + "z" * 20010
    t0 = time.time()
    s, r = try_req("POST", "/hook", {"command": cmd, "session_id": SID["a1"], "cwd": projA}, timeout=30)
    check("a command too long to show whole goes to the laptop at once", s == 200 and r.get("action") == "ask" and time.time() - t0 < 5, (s, r))
    check("...and nothing waits on the phone for it", not (try_req("GET", "/api/state")[1].get("pending")))


def part_masking():
    """Long runs of letters and digits in chat text: a key or a long number is hidden, a word or a name isn't."""
    n24 = "1234567890" * 2 + "1234"
    word = "abcdefghijklmnopqrstuvwx"
    make_chat("mk", 11, turn("Order %s shipped, see %s and release-notes-for-the-big-project-update." % (n24, word)))
    pv = chat_item("mk").get("preview") or ""
    check("a 24-digit number is hidden in the list", n24 not in pv and "<hidden>" in pv, pv)
    check("a long word and a long file-style name are not", word in pv and "release-notes-for-the-big-project-update" in pv, pv)
    s, d = try_req("GET", "/api/chat?id=" + SID["mk"])
    texts = " ".join(i.get("text") or "" for i in d.get("timeline", []))
    check("same in the open chat", n24 not in texts and "<hidden>" in texts and word in texts, texts[:200])
    shutil.rmtree(DIRS["mk"])


# ---- 8. two Sends at the same moment ----
def race_round(names, texts):
    """POST /api/prompt for each chat in `names` at the same moment. A stand-in bridge takes whatever
    jobs get offered: the first for a chat is accepted; a second for a chat already taken is refused as
    Kiro refuses it ("a prompt is already in-flight"). Returns (statuses, jobs offered, jobs accepted)."""
    gate_ = threading.Barrier(len(names))
    out = {}

    def run(i):
        gate_.wait()
        out[i] = try_req("POST", "/api/prompt", {"chatId": SID[names[i]], "text": texts[i]}, timeout=20)
    ths = [threading.Thread(target=run, args=(i,)) for i in range(len(names))]
    for t in ths:
        t.start()
    offered, taken = 0, set()
    quiet_until = time.time() + 0.7
    end = time.time() + 6
    while time.time() < end and (any(t.is_alive() for t in ths) or time.time() < quiet_until):
        r = try_req("POST", "/ext/next", {"window": WIN, "folders": [projA], "ok": True}, auth="ext")[1]
        job = r.get("job")
        if not job:
            time.sleep(0.02)
            continue
        offered += 1
        quiet_until = time.time() + 0.5
        chat = next(n for n in SID if SID[n] == job["chatId"])
        if chat in taken:
            try_req("POST", "/ext/result", {"window": WIN, "id": job["id"], "outcome": "refused",
                                            "reason": "A prompt is already in-flight"}, auth="ext")
        else:
            taken.add(chat)
            try_req("POST", "/ext/result", {"window": WIN, "id": job["id"], "outcome": "accepted"}, auth="ext")
            try_req("POST", "/ext/result", {"window": WIN, "id": job["id"], "outcome": "done"}, auth="ext")
    for t in ths:
        t.join(10)
    return [out.get(i, (0, {}))[0] for i in range(len(names))], offered, len(taken)


def set_used_today(n):
    json.dump({"date": time.strftime("%Y-%m-%d"), "count": n}, open(os.path.join(tmp, "prompt-count.json"), "w"))


def used_today():
    return json.load(open(os.path.join(tmp, "prompt-count.json"))).get("count")


def part_two_sends():
    check("prompting ready for the two-sends test", prompting_ready())
    # the same chat twice at once: only one prompt is ever offered to a Kiro window
    twice = 0
    for i in range(25):
        set_used_today(10)
        statuses, offered, taken = race_round(["a1", "a1"], ["first", "second"])
        twice += offered > 1
    check("two Sends to one chat at the same moment never put two prompts in front of Kiro (25 tries)", twice == 0,
          "%d of 25 tries offered two" % twice)
    check("...and one of the two went through", 200 in statuses, statuses)
    # two different chats at once with one prompt left in the day: only one of them may go
    over = 0
    for i in range(25):
        set_used_today(99)
        statuses, offered, taken = race_round(["a1", "a2"], ["one", "two"])
        over += used_today() > 100
    check("with one prompt left today, two chats sending at once never use more than the 100 (25 tries)", over == 0,
          "%d of 25 tries went over" % over)
    set_used_today(10)


# ---- 4b. documents sent with a message (FEATURES #2, 17 Dec) ----
def part_documents():
    sys.path.insert(0, os.path.join(APP, "tests"))
    from doc_samples import tiny_pdf, tiny_docx
    check("prompting ready for the documents test", prompting_ready())
    up = os.path.join(projA, ".kiro-phone-uploads")
    s, r = upload("a1", tiny_pdf("Refunds within 30 days"), "Q3 report.pdf")
    pdf = r.get("path") or ""
    check("a PDF is saved, named as on the phone", s == 200 and r.get("kind") == "pdf" and pdf.endswith(" Q3 report.pdf")
          and os.path.isfile(os.path.join(projA, pdf)), (s, r))
    copy = os.path.join(projA, r.get("text") or "-")
    check("...with a text copy beside it", r.get("text") == pdf + ".txt" and os.path.isfile(copy), r)
    words = open(copy).read() if os.path.isfile(copy) else ""
    check("...that has the page's words, under its page number", "--- page 1 ---" in words and "Refunds within 30 days" in words, words[:200])
    check("...and the PDF's page count", r.get("pages") == 1, r)
    check("both are private to you (0600)", all(os.path.isfile(p) and stat.S_IMODE(os.stat(p).st_mode) == 0o600
                                               for p in (os.path.join(projA, pdf), copy)))
    s, r = upload("a1", tiny_pdf(), "scan.pdf")
    pics = sorted(n for n in os.listdir(up) if n.endswith(".png") and " scan-page-" in n)
    scan = open(os.path.join(projA, r["text"])).read() if r.get("text") else ""
    check("a page with no text (a scan) is saved as a picture beside it", s == 200 and len(pics) == 1, (s, r, pics))
    check("...and the text copy names that picture", bool(pics) and pics[0] in scan, scan[:200])
    s, r = upload("a1", tiny_docx("Section 3: the refund window"), "Terms.docx")
    word = r.get("path") or ""
    wcopy = os.path.join(projA, r.get("text") or "-")
    check("a Word file is saved, with a text copy of its words", s == 200 and r.get("kind") == "word" and word.endswith(".docx")
          and os.path.isfile(wcopy) and "the refund window" in open(wcopy).read(), (s, r))
    s, r = upload("a1", b"# Notes\n\nCheck the login page.\n", "notes.md")
    md = r.get("path") or ""
    check("a text file is saved as it is, with no copy", s == 200 and r.get("kind") == "text" and md.endswith(" notes.md")
          and "text" not in r, (s, r))
    s, r = upload("a1", PNG, "photo.pdf")
    check("a picture named .pdf is saved as the picture it is", s == 200 and r.get("kind") == "picture"
          and (r.get("path") or "").endswith(".png"), (s, r))
    for data, fname, why in ((b"PK\x03\x04" + b"\0" * 100, "sheet.xlsx", "a zip that isn't a Word file"),
                             (b"hello\x00world", "notes.txt", "a text file with NUL bytes in it"),
                             (b"\xff\xfe\xfa", "notes.txt", "a text file that isn't UTF-8"),
                             (b"just words", "notes", "a file with no kind in its name"),
                             (tiny_docx("x")[:300], "cut.docx", "a Word file cut short")):
        n0 = len(os.listdir(up))
        s, r = upload("a1", data, fname)
        check("refused: " + why + ", and nothing stays", s == 400 and len(os.listdir(up)) == n0, (s, r))
    s, r = upload("a1", b"a" * 20001, "big.txt")
    check("a document over its limit is refused", s == 413 and "file" in (r.get("error") or ""), (s, r))
    s, r = upload("a1", PNG + b"\0" * 5000)
    check("a picture over its own, smaller limit is still refused as a picture", s == 413 and "picture" in (r.get("error") or ""), (s, r))
    s, r, handed = send("a1", "what does section 3 say?", [pdf, word, md])
    check("the message with three documents is sent", s == 200 and r.get("ok") is True, (s, r))
    check("...naming each PDF and Word file with its text copy", bool(handed)
          and ("- %s (read its text copy: %s.txt)" % (pdf, pdf)) in handed
          and ("- %s (read its text copy: %s.txt)" % (word, word)) in handed, handed)
    check("...and a text file just by its path", ("- " + md) in (handed or "").split("\n"), handed)
    s, r, _ = send("a1", "x", [pdf, word, md, pdf])
    check("4 files are refused: 3 at most", s == 400 and "3 files at most" in (r.get("error") or ""), (s, r))
    os.remove(wcopy)
    s, r, handed = send("a1", "and now?", [word])
    check("a Word file whose copy is gone is named by itself", s == 200 and (handed or "").rstrip().endswith("- " + word), handed)
    req("POST", "/api/prompting", {"project": keyA, "on": False})


# ---- 4c. the / list of skills (FEATURES #47, 17 Dec) ----
def part_skills():
    def skill(folder, text):
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, "SKILL.md"), "w").write(text)
    home = os.path.join(tmp, "skills-home")
    skill(os.path.join(home, "code-cleanup"), "---\nname: code-cleanup\ndescription: x\n---\n# x\n")
    skill(os.path.join(home, "notes"), "# no front matter, so its folder's name\n")
    skill(os.path.join(home, "bad one"), "---\nname: bad one\n---\n")   # not a name Kiro could run as /name
    os.makedirs(os.path.join(home, "empty"))                            # no SKILL.md
    ws = os.path.join(projA, ".kiro", "skills")
    skill(os.path.join(ws, "adversarial-review"), "---\nname: adversarial-review\ndescription: x\n---\n")
    skill(os.path.join(ws, "cleanup-copy"), "---\nname: \"code-cleanup\"\n---\n")   # the same name twice
    s, r = req("GET", "/api/skills?chat=" + SID["a1"])
    check("the / list: the chat's skills, the workspace's and Kiro's, by name, sorted, each once",
          s == 200 and r.get("skills") == ["adversarial-review", "code-cleanup", "notes"], (s, r))
    s, r = req("GET", "/api/skills?chat=sess_nope")
    check("...an unknown chat: not found", s == 404, (s, r))
    s, r = req("GET", "/api/skills?chat=" + SID["a1"], auth=None)
    check("...and only for you", s == 401, s)


#@@MORE_PARTS@@

try:
    check("server starts", start())
    part_countdown()
    part_new_reply()
    part_drafts()
    part_upload()
    part_documents()
    part_skills()
    part_odd_files()
    part_activity_label()
    part_card_text()
    part_masking()
    part_two_sends()
    #@@MORE_CALLS@@
finally:
    stop()

print("\n" + ("ALL PASSED" if not fails else "%d FAILED" % len(fails)))
sys.exit(1 if fails else 0)
