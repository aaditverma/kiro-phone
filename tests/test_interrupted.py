#!/usr/bin/env python3
"""Interrupted (14 Dec 2026): a chat whose last turn Kiro gave up on (stopReason "error", its red dot on the
laptop). It must never read as Stopped (a Stop is "cancelled") or as a New reply, it stays red until the chat runs
again, even once the phone has opened it (15 Dec), nothing old turns red the first time, and the alert says so
with a warning tag.
Imports server.py with every file it writes in a temp folder; nothing real is touched."""
import importlib.util
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp(prefix="kp-interrupted-")
os.environ["KIRO_PHONE_PERM"] = os.path.join(tmp, "perm")
os.environ["KIRO_PHONE_TOKEN_FILE"] = os.path.join(tmp, "token")
os.environ["KIRO_PHONE_LOCAL"] = os.path.join(tmp, "local.json")
os.environ["KIRO_PHONE_SEEN"] = os.path.join(tmp, "seen.json")
spec = importlib.util.spec_from_file_location("kp_server_int", os.path.join(APP, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok:
        fails.append(name)


def row(rid, typ, ts="2026-12-14T10:00:00.000Z", **extra):
    return json.dumps({"id": rid, "timestamp": ts, "payload": dict({"type": typ}, **extra)}, separators=(",", ":"))


def turn(n, end, ts="2026-12-14T10:00:00.000Z"):
    status = {"end_turn": "success", "cancelled": "aborted", "error": "failed"}[end]
    return [row("u%d" % n, "user", ts, content="ask %d" % n), row("t%d" % n, "turn_start", ts),
            row("a%d" % n, "assistant", ts, operationType="Say", content="answer %d" % n),
            row("p%d" % n, "session_event", ts, category="session_pause", context={"status": status}),
            row("e%d" % n, "turn_end", ts, stopReason=end)]


s = srv.summarise_all(turn(1, "error"))
check("a failed turn: Interrupted", s["interrupted"] is True and s["failedEnd"] == "e1", s)
check("...not Stopped, and not a New reply's finish", s["stopped"] is False and s["finish"] is None, s)
s = srv.summarise_all(turn(1, "cancelled"))
check("a Stop is Stopped, never Interrupted", s["stopped"] is True and s["interrupted"] is False and s["failedEnd"] is None, s)
s = srv.summarise_all(turn(1, "error") + turn(2, "end_turn"))
check("a failed turn, then one that finishes: no longer Interrupted", s["interrupted"] is False and s["finish"] == "e2", s)
s = srv.summarise_all(turn(1, "error") + [row("u2", "user", content="continue"), row("t2", "turn_start")])
check("running again after a failed turn: working, not Interrupted", s["state"] == "working" and s["interrupted"] is False, s)
s = srv.summarise_all(turn(1, "end_turn"))
check("a normal finish: not Interrupted", s["interrupted"] is False and s["finish"] == "e1", s)

# red until the chat runs again: opening it on the phone doesn't clear it (15 Dec)
srv._SEEN = {srv.INT_INIT: 1}
check("not yet opened: red", srv.is_interrupted("c1", "e1") is True)
opened = getattr(srv, "opened_on_phone", None)
check("opening a chat on the phone is its own step", opened is not None)
if opened:
    opened({"id": "c1", "finish": "f0", "failedEnd": "e1"})
check("...opened on the phone: still red", srv.is_interrupted("c1", "e1") is True)
check("...but its last reply is no longer a New reply", opened is not None and srv.is_new_reply("c1", "f0") is False)
srv.mark_seen("c1" + srv.INT_KEY, "e1")   # what the first run does for an old interruption
check("an interruption the first run counted as seen: not red", srv.is_interrupted("c1", "e1") is False)
check("interrupted again later: red again", srv.is_interrupted("c1", "e9") is True)
check("no failed turn: never red", srv.is_interrupted("c1", None) is False)
check("seen for Interrupted doesn't touch New reply", srv.is_new_reply("c1", "f1") is True)

# the first time: an interruption more than a day old counts as seen, a recent one stays red
old = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
new = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
chats = []
for cid, ts in (("old", old), ("new", new)):
    p = os.path.join(tmp, cid + ".jsonl")
    open(p, "w").write("\n".join(turn(1, "error", ts)) + "\n")
    chats.append({"id": cid, "messages": p})
seen = {}
check("first run: it initialises once", srv._interrupted_init(seen, chats) is True and srv._interrupted_init(seen, chats) is False)
check("...an old interruption counts as seen", seen.get("old" + srv.INT_KEY) == "e1", seen)
check("...a recent one stays red", ("new" + srv.INT_KEY) not in seen, seen)

# the alert
check("the alert's words", srv.finish_message({"stop": "error", "reply": ""}, "idle") == "Interrupted. Tap to open it.")
check("a Stop still sends no alert", srv.finish_message({"stop": "cancelled", "reply": ""}, "idle") is None)
srv.ntfy_topic = lambda: "test-topic"
srv.alert("ws · chat", "Interrupted. Tap to open it.", srv.ALERT_PRIORITY, "c1", tags=["warning"])
a = srv.ALERTS.get(timeout=2)
check("the alert carries a warning tag", a.get("tags") == ["warning"], a)
sent = {}


class _Resp:
    def __enter__(self): return self
    def __exit__(self, *x): return False
    def read(self): return b"{}"


srv._ntfy_open = lambda req, *k, **kw: (sent.update(body=json.loads(req.data.decode())), _Resp())[1]
srv._post_alert("test-topic", a)
check("...and ntfy is sent the tag", sent.get("body", {}).get("tags") == ["warning"], sent)
srv._post_alert("test-topic", {"title": "t", "message": "m", "priority": 3, "click": None, "tags": None})
check("an alert without tags sends none", "tags" not in sent.get("body", {}), sent)

print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
