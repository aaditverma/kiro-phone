#!/usr/bin/env python3
"""Sending a prompt from the phone. Runs a throwaway server against fake chats, fake
Kiro lease files and a fake bridge (the Kiro extension), all in a temp folder. Never
touches the real chats, rules files, keys, counts or the server on 8787, and sends
nothing to Kiro."""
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
from datetime import datetime, timezone

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get("KP_PROMPT_PORT", "8811")
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read
REAL = [os.path.join(APP, n) for n in ("prompting.json", "prompt-count.json", "prompts-sent.json")]
REAL_BEFORE = {p: (os.path.getmtime(p) if os.path.exists(p) else None) for p in REAL}

fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-prompt-"))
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
leases = os.path.join(tmp, "session-leases")
os.makedirs(leases)
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
json.dump({"main_workspace": projA}, open(os.path.join(tmp, "local.json"), "w"))

SID, DIRS = {}, {}
for i, (name, proj) in enumerate([("a1", projA), ("a2", projA), ("b1", projB)]):
    sid = "sess_%08d-0000-4000-8000-%012d" % (i + 1, i + 1)
    SID[name] = sid
    d = os.path.join(sessions, "h%d" % i, sid)
    os.makedirs(d)
    DIRS[name] = d
    json.dump({"id": sid, "title": "chat " + name, "workspacePaths": [proj], "status": "idle"},
              open(os.path.join(d, "session.json"), "w"))
    open(os.path.join(d, "messages.jsonl"), "w").write(
        json.dumps({"timestamp": "2026-12-07T10:00:00Z", "payload": {"type": "user", "content": "hi"}}) + "\n")


def set_status(name, status):
    p = os.path.join(DIRS[name], "session.json")
    d = json.load(open(p))
    d["status"] = status
    json.dump(d, open(p, "w"))


def lease(name, pid):
    json.dump({"v": 1, "pid": pid, "clientName": "kiro-ide"}, open(os.path.join(leases, SID[name] + ".lease"), "w"))


env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_PORT=PORT, KIRO_PHONE_EXPIRY_CHECK="1",
           KIRO_PHONE_PROMPT_WAIT="4", KIRO_PHONE_PROMPT_OFFER="1.5", KIRO_PHONE_BRIDGE_FRESH="3",
           KIRO_PHONE_PROMPT_DAILY="10",   # the checks below count to 10; the real limit is 100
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


def req(method, path, body=None, auth="token", headers=None):
    h = {"Content-Type": "application/json"}
    if auth == "token":
        h["Authorization"] = "Bearer " + TOKEN
    elif auth == "mac":
        h["Authorization"] = "Bearer " + open(os.path.join(tmp, "mac-key")).read().strip()
    elif auth == "ext":
        h["Authorization"] = "Bearer " + open(os.path.join(tmp, "ext-key")).read().strip()
    h.update(headers or {})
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


def state():
    return req("GET", "/api/state")[1]


def send_state(name):
    return req("GET", "/api/chat?id=" + SID[name])[1].get("send") or {}


def bridge(window, folders, ok=True):
    return req("POST", "/ext/next", {"window": window, "folders": folders, "ok": ok}, auth="ext")


def result(window, jid, outcome, reason=""):
    return req("POST", "/ext/result", {"window": window, "id": jid, "outcome": outcome, "reason": reason}, auth="ext")


def send_async(name, text):
    out = {}

    def run():
        out["r"] = req("POST", "/api/prompt", {"chatId": SID[name], "text": text})
    t = threading.Thread(target=run)
    t.start()
    return t, out


def wait_job(window, folders, secs=3.0):
    end = time.time() + secs
    while time.time() < end:
        s, r = bridge(window, folders)
        if r.get("job"):
            return r["job"]
        time.sleep(0.1)
    return None


def count_file():
    try:
        return json.load(open(os.path.join(tmp, "prompt-count.json"))).get("count")
    except (OSError, ValueError):
        return 0


src = open(os.path.join(APP, "server.py"), encoding="utf-8").read()
check("the real daily limit is 100", 'KIRO_PHONE_PROMPT_DAILY", "100"' in src)

try:
    check("server starts", start())

    st = state()
    check("prompting starts off everywhere", st.get("promptOn") == [] and st.get("promptable") == [], st)
    s, r = req("POST", "/api/prompting", {"project": keyA, "on": True})
    check("the phone can't switch Prompting on before the Mac enables it", s == 200 and r.get("on") is False, r)

    # enabling is Mac only
    s, _ = req("POST", "/mac/prompt/enable", {"target": projA}, auth=None)
    check("enable without the Mac key is refused", s == 403)
    s, _ = req("POST", "/mac/prompt/enable", {"target": projA}, auth="mac", headers={"Cf-Ray": "x"})
    check("enable through a tunnel is refused", s == 403)
    s, r = req("POST", "/mac/prompt/enable", {"target": projA}, auth="mac")
    check("the Mac enables prompting for 7 days", s == 200 and "can send prompts" in r.get("message", ""), r)
    check("the main workspace needs enabling too (it's promptable now, not before)", keyA in state().get("promptable", []))

    s, r = req("POST", "/api/prompting", {"project": keyA, "on": True})
    check("Prompting stays off while approvals are off", r.get("on") is False, r)
    check("the box says approvals are off", "Approvals and prompting are off" in (send_state("a1").get("note") or ""), send_state("a1"))
    s, r = req("POST", "/api/approvals", {"project": keyA, "on": True})
    check("approvals on (main workspace)", r.get("on") is True, r)
    check("enabled but switched off: a note to switch it on",
          "Prompting is off" in (send_state("a1").get("note") or ""), send_state("a1"))
    s, r = req("POST", "/api/prompting", {"project": keyA, "on": True})
    check("Prompting switches on", r.get("on") is True and keyA in state().get("promptOn", []), r)

    ss = send_state("a1")
    check("a chat no Kiro window has open (and no new bridge on its folder) gets the 'open it on your Mac' note",
          ss.get("show") == "note" and "in a Kiro window" in ss.get("note", ""), ss)
    lease("a1", os.getpid())
    ss = send_state("a1")
    check("no bridge running: says so", ss.get("show") == "note" and "bridge" in ss.get("note", ""), ss)
    bridge("winAAAAAAAA", [projA])
    ss = send_state("a1")
    check("open chat, bridge running, idle: the box with Send", ss.get("show") == "box" and ss.get("can") is True
          and "10 of 10 left" in ss.get("hint", ""), ss)
    lease("a2", 999999)
    check("a lease whose process is gone doesn't count", "in a Kiro window" in (send_state("a2").get("note") or ""))

    # send: the window that holds the chat takes it
    t, out = send_async("a1", "hello from the phone")
    job = wait_job("winAAAAAAAA", [projA])
    check("the bridge gets the prompt", bool(job) and job.get("chatId") == SID["a1"] and job.get("text") == "hello from the phone", job)
    if job:
        result("winAAAAAAAA", job["id"], "accepted")
    t.join(10)
    s, r = out.get("r", (0, {}))
    check("the phone hears it went in", s == 200 and r.get("ok") is True and r.get("left") == 9, (s, r))
    check("it counts once, when it went in", count_file() == 1, count_file())
    if job:
        result("winAAAAAAAA", job["id"], "done")

    # the phone labels that message
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    with open(os.path.join(DIRS["a1"], "messages.jsonl"), "a") as f:
        f.write(json.dumps({"timestamp": now, "payload": {"type": "user", "content": "hello from the phone"}}) + "\n")
    tl = req("GET", "/api/chat?id=" + SID["a1"])[1].get("timeline", [])
    yous = [i for i in tl if i["who"] == "you"]
    check("the phone's message is labelled 'from your phone', the old one isn't",
          len(yous) == 2 and yous[-1].get("phone") is True and not yous[0].get("phone"), yous)

    # busy chat: Send greyed, and the server refuses too
    set_status("a1", "in_progress")
    ss = send_state("a1")
    check("chat working: box shown, Send off", ss.get("show") == "box" and ss.get("can") is False
          and "working" in ss.get("hint", ""), ss)
    s, r = req("POST", "/api/prompt", {"chatId": SID["a1"], "text": "again"})
    check("sending to a working chat is refused, nothing queued", s == 400 and "working" in r.get("error", ""), r)
    set_status("a1", "idle")

    # another window refuses (it doesn't hold the chat), the next one takes it
    bridge("winBBBBBBBB", [projB])
    t, out = send_async("a1", "second")
    job = wait_job("winAAAAAAAA", [projA])
    check("the window on the chat's own folder is asked first", bool(job), job)
    if job:
        result("winAAAAAAAA", job["id"], "refused", "This session is loaded in another program, kiro-ide (pid 1), which owns its execution.")
    job2 = wait_job("winBBBBBBBB", [projB])
    check("after a refusal the next window is asked", bool(job2) and job2.get("id") == (job or {}).get("id"), job2)
    if job2:
        result("winBBBBBBBB", job2["id"], "accepted")
    t.join(10)
    s, r = out.get("r", (0, {}))
    check("the second window took it", s == 200 and r.get("ok") is True, (s, r))
    check("count 2", count_file() == 2, count_file())

    # Kiro started a turn in between: refused with a clear reason, not counted
    t, out = send_async("a1", "third")
    job = wait_job("winAAAAAAAA", [projA])
    if job:
        result("winAAAAAAAA", job["id"], "refused", "A prompt is already in-flight for session " + SID["a1"])
    t.join(10)
    s, r = out.get("r", (0, {}))
    check("chat turned busy in between: 'Kiro started working'", s == 400 and "started working" in r.get("error", ""), (s, r))
    check("a refused prompt doesn't count", count_file() == 2, count_file())

    # every window refuses
    t, out = send_async("a1", "fourth")
    for w, f in (("winAAAAAAAA", [projA]), ("winBBBBBBBB", [projB])):
        j = wait_job(w, f)
        if j:
            result(w, j["id"], "refused", "This session is loaded in another program")
    t.join(10)
    s, r = out.get("r", (0, {}))
    check("no window has the chat: says to open it", s == 400 and "Open it there" in r.get("error", ""), (s, r))

    # nobody answers: gives up after PROMPT_WAIT
    bridge("winBBBBBBBB", [projB])
    t, out = send_async("a1", "fifth")
    j = wait_job("winAAAAAAAA", [projA])
    t0 = time.time()
    t.join(10)
    s, r = out.get("r", (0, {}))
    check("no answer from Kiro: 'Couldn't reach Kiro', not counted",
          s == 400 and "Couldn't reach Kiro" in r.get("error", "") and count_file() == 2, (s, r, count_file()))

    # length and empty
    bridge("winAAAAAAAA", [projA])
    s, r = req("POST", "/api/prompt", {"chatId": SID["a1"], "text": "x" * 4001})
    check("over 4,000 characters is refused", s == 400 and "4,000" in r.get("error", ""), r)
    s, r = req("POST", "/api/prompt", {"chatId": SID["a1"], "text": "   "})
    check("an empty message is refused", s == 400 and "Type a message" in r.get("error", ""), r)

    # daily limit
    json.dump({"date": datetime.now().strftime("%Y-%m-%d"), "count": 10}, open(os.path.join(tmp, "prompt-count.json"), "w"))
    ss = send_state("a1")
    check("10 used today: the box becomes a note", ss.get("show") == "note" and "10 of 10 used today" in ss.get("note", ""), ss)
    s, r = req("POST", "/api/prompt", {"chatId": SID["a1"], "text": "over the limit"})
    check("over the limit is refused", s == 400, r)
    json.dump({"date": "2000-01-01", "count": 10}, open(os.path.join(tmp, "prompt-count.json"), "w"))
    bridge("winAAAAAAAA", [projA])
    check("a new day resets the count", send_state("a1").get("show") == "box", send_state("a1"))

    # a bridge that can't find Kiro's command never gets work
    time.sleep(3.3)   # the earlier fake bridges go stale
    bridge("winCCCCCCCC", [projA], ok=False)
    check("a bridge without Kiro's send command doesn't count as running",
          "bridge" in (send_state("a1").get("note") or ""), send_state("a1"))

    # the bridge's door
    s, _ = req("POST", "/ext/next", {"window": "winAAAAAAAA", "folders": [], "ok": True}, auth="token")
    check("the phone's token can't use the bridge's door", s == 403)
    s, _ = req("POST", "/ext/next", {"window": "winAAAAAAAA", "folders": [], "ok": True}, auth="ext", headers={"X-Forwarded-For": "1.2.3.4"})
    check("the bridge's door is refused through a tunnel", s == 403)
    s, _ = req("POST", "/ext/next", {"window": "x", "folders": [], "ok": True}, auth="ext")
    check("a bad window id is refused", s == 400)

    # approvals off -> prompting off; back on -> still off until switched
    req("POST", "/api/approvals", {"project": keyA, "on": False})
    check("approvals off switches Prompting off", keyA not in state().get("promptOn", []))
    req("POST", "/api/approvals", {"project": keyA, "on": True})
    check("approvals back on: Prompting stays off until switched", keyA not in state().get("promptOn", []))

    # disable, lapse
    req("POST", "/api/prompting", {"project": keyA, "on": True})
    s, r = req("POST", "/mac/prompt/disable", {"target": projA}, auth="mac")
    check("disable from the Mac switches it off", s == 200 and keyA not in state().get("promptOn", [])
          and keyA not in state().get("promptable", []), r)
    s, r = req("POST", "/api/prompting", {"project": keyA, "on": True})
    check("after disable the phone can't switch it on", r.get("on") is False, r)
    req("POST", "/mac/prompt/enable", {"target": projA, "days": 0.00004}, auth="mac")   # about 3.5 s
    req("POST", "/api/prompting", {"project": keyA, "on": True})
    check("short enable: on", keyA in state().get("promptOn", []))
    time.sleep(6)
    st = state()
    check("it lapses by itself: off and not promptable", keyA not in st.get("promptOn", []) and keyA not in st.get("promptable", []), st)

    # the Mac command
    r = subprocess.run([sys.executable, os.path.join(APP, "prompting"), "enable", projA], capture_output=True, text=True,
                       env=dict(os.environ, KIRO_PHONE_PORT=PORT, KIRO_PHONE_MACKEY=os.path.join(tmp, "mac-key")))
    check("`prompting enable` works", r.returncode == 0 and "can send prompts" in r.stdout, r.stdout + r.stderr)
    r = subprocess.run([sys.executable, os.path.join(APP, "prompting"), "status"], capture_output=True, text=True,
                       env=dict(os.environ, KIRO_PHONE_PORT=PORT, KIRO_PHONE_MACKEY=os.path.join(tmp, "mac-key")))
    check("`prompting status` lists it and today's count", r.returncode == 0 and "projA" in r.stdout and "used today" in r.stdout,
          r.stdout + r.stderr)
    # a web proxy that doesn't exempt 127.0.0.1 (set in the environment, as a Mac gets one) must not make
    # the script say the server isn't running
    proxied = dict(os.environ, KIRO_PHONE_PORT=PORT, KIRO_PHONE_MACKEY=os.path.join(tmp, "mac-key"),
                   http_proxy="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9", all_proxy="http://127.0.0.1:9")
    for k in ("no_proxy", "NO_PROXY"):
        proxied.pop(k, None)
    r = subprocess.run([sys.executable, os.path.join(APP, "prompting"), "status"], capture_output=True, text=True, env=proxied)
    check("`prompting status` still reaches the server with a web proxy set", r.returncode == 0 and "projA" in r.stdout,
          r.stdout + r.stderr)

    # restart: the enable survives, the switch starts off
    req("POST", "/api/prompting", {"project": keyA, "on": True})
    stop()
    check("server restarts", start())
    st = state()
    check("after a restart Prompting is off but still enabled", st.get("promptOn") == [] and keyA in st.get("promptable", []), st)
finally:
    stop()

after = {p: (os.path.getmtime(p) if os.path.exists(p) else None) for p in REAL}
check("the real prompting files were not touched", after == REAL_BEFORE, (REAL_BEFORE, after))
print("\n" + ("ALL PASSED" if not fails else "%d FAILED" % len(fails)))
sys.exit(1 if fails else 0)
