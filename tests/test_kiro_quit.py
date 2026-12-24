#!/usr/bin/env python3
"""Kiro quitting mid-turn (17 Dec 2026): a chat Kiro was working on when the app quit keeps "in_progress" in its
session.json, so the phone showed it as Working for ever, with Send greyed and no Resume, while the reopened
Kiro showed it idle. A chat whose files haven't changed since Kiro last started (or with Kiro not running) now
shows as Interrupted, with Resume, and alerts once; one that runs again is Working again. When Kiro's start
can't be told, nothing changes. Imports server.py with every file it writes, and the chats it reads, in a temp
folder; Kiro's start time is given by KIRO_PHONE_KIRO_STARTED, so the real Kiro is never looked at."""
import importlib.util
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp(prefix="kp-kiro-quit-")
SESS = os.path.join(tmp, "sessions")
WS = os.path.join(tmp, "ws")
os.makedirs(WS)
for k, v in (("PERM", "perm"), ("TOKEN_FILE", "token"), ("LOCAL", "local.json"), ("SEEN", "seen.json"),
             ("DRAFTS", "drafts.json"), ("SESSIONS", "sessions")):
    os.environ["KIRO_PHONE_" + k] = os.path.join(tmp, v)
os.environ.pop("KIRO_PHONE_KIRO_STARTED", None)
spec = importlib.util.spec_from_file_location("kp_server_quit", os.path.join(APP, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok:
        fails.append(name)
def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
def row(rid, typ, t, **extra):
    return json.dumps({"id": rid, "timestamp": iso(t), "payload": dict({"type": typ}, **extra)})
def mid_turn(t, n=1):
    return [row("u%d" % n, "user", t, content="fix it"), row("t%d" % n, "turn_start", t),
            row("a%d" % n, "assistant", t, operationType="Say", content="Checking the page."),
            row("c%d" % n, "tool_call", t, toolCallId="x%d" % n, toolName="execute_bash", args={"command": "grep -n x"}),
            row("r%d" % n, "tool_result", t, toolCallId="x%d" % n, content="Output: ok")]
def ended(t, n=1):
    return mid_turn(t, n) + [row("e%d" % n, "turn_end", t, stopReason="end_turn")]
def make(cid, title, lines, mtime, status="in_progress"):
    d = os.path.join(SESS, "h1", "sess_" + cid)
    os.makedirs(d, exist_ok=True)
    sj, mj = os.path.join(d, "session.json"), os.path.join(d, "messages.jsonl")
    json.dump({"id": "sess_" + cid, "title": title, "status": status, "workspacePaths": [WS]}, open(sj, "w"))
    open(mj, "w").write("\n".join(lines) + "\n")
    for p in (sj, mj):
        os.utime(p, (mtime, mtime))
    return "sess_" + cid
def kiro(started):   # when Kiro last started: a time, "0" not running, "" can't tell
    os.environ["KIRO_PHONE_KIRO_STARTED"] = started if isinstance(started, str) else "%.3f" % started
def chat(cid):
    return next(c for c in srv.all_chats() if c["id"] == cid)
def item(cid):
    key = chat(cid)["projKey"]
    return next(i for i in srv.chat_list(key=key) if i["id"] == cid)
srv._SEEN = {srv.INT_INIT: 1, getattr(srv, "STRAND_INIT", "#stranded-init"): 1,
             getattr(srv, "RECOVER_INIT", "#recovered-init"): 1}   # past the one-time steps (tested at the end)

now = time.time()
T = now - 300   # the chat's last write, 5 minutes ago
A = make("a", "UI Fixes", mid_turn(T), T)
B = make("b", "Finished but stale", ended(T), T)

# 1. Kiro started before the chat's last write: it may well be working
kiro(T - 3600)
c = chat(A)
check("Kiro running since before the last write: still in progress", c["status"] == "in_progress" and not c.get("stranded"), c)
check("...Working on the phone", item(A)["state"] == "working", item(A))
check("...and the server keeps Send greyed", srv._chat_busy(c) is True)

# 2. Kiro started after it (it quit and was opened again): the turn can't be running
kiro(T + 60)
c = chat(A)
check("Kiro started after the last write: not in progress", c["status"] == "idle" and bool(c.get("stranded")), c)
i = item(A)
check("...the list shows it Interrupted, not Working", i["state"] == "idle" and i["interrupted"] is True, i)
check("...with no Stop button", i["canStop"] is False, i)
d = srv.chat_detail(A)
check("...the chat itself: idle and Interrupted (the red note with Resume)", d["state"] == "idle" and d["interrupted"] is True, d and {k: d[k] for k in ("state", "interrupted")})
check("...and Send isn't greyed for it", srv._chat_busy(c) is False)
check("...the side menu lists it as interrupted", any(n["id"] == A and n["kind"] == "interrupted" for n in srv.news_list()), srv.news_list())
check("...its workspace doesn't count it as working", all(p["working"] == 0 for p in srv.projects_list()), srv.projects_list())
check("a stale status on a turn that did end: idle, not Interrupted", item(B)["state"] == "idle" and item(B)["interrupted"] is False, item(B))

# 3. Kiro not running at all: nothing is working
kiro("0")
check("Kiro not running: Interrupted too", item(A)["interrupted"] is True and chat(A)["status"] == "idle", item(A))

# 4. Kiro's start can't be told: trust session.json, as before
kiro("")
check("can't tell when Kiro started: Working, as before", item(A)["state"] == "working" and chat(A)["status"] == "in_progress", item(A))

# 5. the chat runs again after the restart (resumed on the laptop): Working, then no longer red
kiro(T + 60)
T2 = T + 120
make("a", "UI Fixes", mid_turn(T) + mid_turn(T2, 2), T2)
check("resumed after the restart: Working again", item(A)["state"] == "working" and chat(A)["status"] == "in_progress", item(A))
make("a", "UI Fixes", mid_turn(T) + ended(T2, 2), T2, status="idle")
check("...and once it finishes, not Interrupted", item(A)["interrupted"] is False and item(A)["state"] == "idle", item(A))

# 6. the alert: once, when Kiro is found to have quit mid-turn; not on the server's first look
C = make("c", "Sand Boxing", mid_turn(now - 120), now - 120)
kiro(now - 3600)
srv.active_keys = lambda: {chat(C)["projKey"]}
srv.ntfy_topic = lambda: "test-topic"
while not srv.ALERTS.empty():
    srv.ALERTS.get_nowait()
srv.WATCH.clear()
srv.watch_once()   # first look: only recorded
kiro(now - 60)     # Kiro quit and was opened again
srv.watch_once()
got = []
while not srv.ALERTS.empty():
    got.append(srv.ALERTS.get_nowait())
mine = [a for a in got if "Sand Boxing" in a.get("title", "")]
check("Kiro quit mid-turn: one alert, \"Interrupted\", with a warning tag", len(mine) == 1 and mine[0]["message"] == "Interrupted. Tap to open it."
      and mine[0].get("tags") == ["warning"], got)
srv.watch_once()
check("...and not again on the next look", srv.ALERTS.empty())

# 7. the first time: a chat left mid-turn more than a day ago counts as seen, a recent one stays red
OLD = make("old", "Long gone", mid_turn(now - 3 * 86400), now - 3 * 86400)
kiro(now - 60)
seen = {}
if not hasattr(srv, "_stranded_init"):
    check("the first run's step exists", False, "no _stranded_init")
    print("\n" + str(len(fails)) + " FAILED")
    sys.exit(1)
check("first run: it initialises once", srv._stranded_init(seen) is True and srv._stranded_init(seen) is False)
check("...an old one counts as seen", seen.get(OLD + srv.INT_KEY) == chat(OLD).get("stranded"), seen)
check("...a recent one stays red", (C + srv.INT_KEY) not in seen, seen)
kiro("")
check("can't tell when Kiro started: it waits to initialise", srv._stranded_init({}) is False)

# 8. Kiro reopens a chat it quit in (22 Dec): it closes the turn itself with stopReason "cancelled" and
# boundarySource "recovered". Nobody pressed Stop: the chat stays Interrupted until it runs again.
def recovered_end(t, n=1):
    return row("e%d" % n, "turn_end", t, stopReason="cancelled", boundarySource="recovered")
def user_stop(t, n=1):
    return row("e%d" % n, "turn_end", t, stopReason="cancelled", boundarySource="observed")
kiro(now - 60)
R = make("r", "Translation research", mid_turn(now - 200) + [recovered_end(now - 50)], now - 50, status="idle")
i = item(R)
check("Kiro closed the turn it quit in (\"recovered\"): Interrupted, not Stopped", i["state"] == "idle" and i["interrupted"] is True
      and i["stopped"] is False, i)
d = srv.chat_detail(R)
check("...the chat itself: Interrupted, with the red note and Resume", d["interrupted"] is True and d["stopped"] is False,
      {k: d[k] for k in ("state", "interrupted", "stopped")})
check("...the side menu lists it as interrupted", any(n["id"] == R and n["kind"] == "interrupted" for n in srv.news_list()))
srv.opened_on_phone(d)
check("...and opening it on the phone keeps it Interrupted", item(R)["interrupted"] is True, item(R))
S = make("s", "Stopped on purpose", mid_turn(now - 200) + [user_stop(now - 50)], now - 50, status="idle")
check("a Stop (\"cancelled\", \"observed\") is still a Stop, not Interrupted", item(S)["interrupted"] is False and item(S)["stopped"] is True, item(S))
make("r", "Translation research", mid_turn(now - 200) + [recovered_end(now - 50)] + mid_turn(now - 20, 2), now - 20)
check("resumed: Working, no longer Interrupted", item(R)["state"] == "working" and item(R)["interrupted"] is False, item(R))
make("r", "Translation research", mid_turn(now - 200) + [recovered_end(now - 50)] + ended(now - 20, 2), now - 20, status="idle")
check("...and once it finishes, not Interrupted", item(R)["interrupted"] is False and item(R)["state"] == "idle", item(R))

# 9. its alert: the one when Kiro quit is enough; a recovered ending the watcher never saw stranded gets one
def drain():
    out = []
    while not srv.ALERTS.empty():
        out.append(srv.ALERTS.get_nowait())
    return out
drain()
srv.WATCH.clear()
Q = make("q", "Figures review", mid_turn(now - 200), now - 200)
kiro(now - 3600)
srv.watch_once()                                  # first look: working
kiro(now - 60)
srv.watch_once()                                  # Kiro quit and came back: the Interrupted alert
first = [a for a in drain() if "Figures review" in a.get("title", "")]
make("q", "Figures review", mid_turn(now - 200) + [recovered_end(now - 40)], now - 40, status="idle")
srv.watch_once()                                  # Kiro reopened it and closed the turn
again = [a for a in drain() if "Figures review" in a.get("title", "")]
check("Kiro quit: one Interrupted alert; reopening it sends no second one", len(first) == 1 and first[0]["message"] == "Interrupted. Tap to open it."
      and again == [], (first, again))
srv.WATCH.clear()
V = make("v", "Invoice page", mid_turn(now - 200), now - 30)
kiro(now - 3600)
srv.watch_once()                                  # first look: working (Kiro running)
make("v", "Invoice page", mid_turn(now - 200) + [recovered_end(now - 10)], now - 10, status="idle")
srv.watch_once()                                  # Kiro quit and reopened it between two looks
got = [a for a in drain() if "Invoice page" in a.get("title", "")]
check("a recovered ending never seen stranded: one Interrupted alert, with a warning tag", len(got) == 1
      and got[0]["message"] == "Interrupted. Tap to open it." and got[0].get("tags") == ["warning"], got)

# 10. a turn longer than the tail the list reads (its start more than TAIL_BYTES back): Kiro quitting in it
# makes it Interrupted on the list too, not only inside the chat
T3 = now - 400
big = [row("big%d" % k, "tool_result", T3, toolCallId="y%d" % k, content="x" * 12000) for k in range(srv.TAIL_BYTES // 12000 + 5)]
L = make("long", "Reduce LLM Dependency", mid_turn(T3) + big, T3)
kiro(T3 - 3600)
check("(the turn's start is outside the tail)", not any('"turn_start"' in ln for ln in srv.tail_raw(chat(L)["messages"])))
check("long turn, Kiro running since before: Working", item(L)["state"] == "working", item(L))
srv.WATCH.clear()
srv.watch_once()
drain()
kiro(T3 + 60)
i = item(L)
check("long turn, Kiro quit in it: Interrupted on the list", i["state"] == "idle" and i["interrupted"] is True, i)
check("...and in the side menu", any(n["id"] == L and n["kind"] == "interrupted" for n in srv.news_list()))
check("...and in the chat", srv.chat_detail(L)["interrupted"] is True)
srv.watch_once()
got = [a for a in drain() if "Reduce LLM Dependency" in a.get("title", "")]
check("...with its one Interrupted alert", len(got) == 1 and got[0]["message"] == "Interrupted. Tap to open it.", got)

# 11. the first time recovered endings read as Interrupted: one more than a day old counts as seen
OLDR = make("oldr", "Old recovered", mid_turn(now - 3 * 86400) + [recovered_end(now - 3 * 86400 + 30)], now - 3 * 86400, status="idle")
seen = {}
check("first run: it initialises once", srv._recovered_init(seen) is True and srv._recovered_init(seen) is False)
check("...an old recovered ending counts as seen", seen.get(OLDR + srv.INT_KEY) == "e1", seen)
check("...a recent one stays red", (R + srv.INT_KEY) not in seen and (Q + srv.INT_KEY) not in seen, seen)

print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
