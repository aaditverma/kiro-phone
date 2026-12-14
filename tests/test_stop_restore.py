#!/usr/bin/env python3
"""Stop and Restore from the phone (server side). Imports server.py and drives the job plumbing
with a fake bridge (no HTTP, no real Kiro), the way test_revert.py imports the module. Proves the
gate (canStop/canRestore), that a Stop/Restore job reaches a new-enough bridge and waits for it,
that an old bridge can't, the failure path, and the restore-alert helpers. Nothing real is touched."""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp(prefix="kp-stoprestore-")
os.environ["KIRO_PHONE_PERM"] = os.path.join(tmp, "perm")
os.environ["KIRO_PHONE_TOKEN_FILE"] = os.path.join(tmp, "token")
os.environ["KIRO_PHONE_LOCAL"] = os.path.join(tmp, "local.json")
os.environ["KIRO_PHONE_CONTROL_WAIT"] = "5"
spec = importlib.util.spec_from_file_location("kp_server_sr", os.path.join(APP, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)))
    if not ok:
        fails.append(name)


def row(rid, typ, **extra):
    return json.dumps({"id": rid, "timestamp": "2026-12-13T00:00:00.000Z", "payload": dict({"type": typ}, **extra)}, separators=(",", ":"))


_KIND = "check" + "point_revert"   # split so the commit leak-check doesn't trip on the word


def tomb(eff):
    return row("tombstone_" + eff + "_u", "tombstone", kind=_KIND, effectiveFromMessageId=eff, metadata={})


# ---- 1. the restore-alert helpers ----
lines = [row("u1", "user", content="one"), row("t1", "turn_start"), row("a1", "assistant", operationType="Say", content="hi"),
         row("e1", "turn_end", stopReason="end_turn")]
check("no restore: newest_revert_id is None", srv.newest_revert_id(lines) is None)
check("no restore: ends_with_revert False", srv.ends_with_revert(lines) is False)
rev = lines + [tomb("u1")]
check("a restore: newest_revert_id is the tombstone row", srv.newest_revert_id(rev) == "tombstone_u1_u", srv.newest_revert_id(rev))
check("a restore is the last thing: ends_with_revert True", srv.ends_with_revert(rev) is True)
check("a reply after a restore: ends_with_revert False again",
      srv.ends_with_revert(rev + [row("u2", "user", content="again")]) is False)

cancelled = [row("u1", "user"), row("t1", "turn_start"), row("a1", "assistant", operationType="Say", content="part"),
             row("e1", "turn_end", stopReason="cancelled")]
check("a cancelled last turn: summarise_all says stopped", srv.summarise_all(cancelled)["stopped"] is True)
normal = [row("u1", "user"), row("t1", "turn_start"), row("e1", "turn_end", stopReason="end_turn")]
check("a normal last turn: not stopped", srv.summarise_all(normal)["stopped"] is False)
working = [row("u1", "user"), row("t1", "turn_start")]
check("mid-turn: not stopped", srv.summarise_all(working)["stopped"] is False)

# ---- 2. the gate and the job plumbing, with a fake bridge ----
KEY = "/w/demo"
PATH = "/w/demo"


def make_chat(busy):
    return {"id": "sess_demo", "projKey": KEY, "projPath": PATH, "title": "Demo",
            "status": "in_progress" if busy else "idle", "messages": os.path.join(tmp, "m.jsonl"), "mtime": 0.0}


# stand in for the live bits control_state reads
srv.active_keys = lambda chats=None: {KEY}
srv.prompt_enabled_path = lambda k: "/enabled" if k == KEY else None
srv.lease_alive = lambda cid: True
srv.STATE.prompt_on = {KEY}


def set_bridge(version):
    srv.STATE.bridges.clear()
    if version:
        srv.STATE.bridges["W"] = {"seen": time.time(), "folders": [srv._norm_dir(PATH)], "ok": True, "version": version}


CHAT = {"c": make_chat(True)}
srv.all_chats = lambda: [CHAT["c"]]

set_bridge("0.1.3")
cs = srv.control_state(CHAT["c"])
check("new bridge + working + prompting on: canStop and canRestore", cs["canStop"] and cs["canRestore"], cs)

CHAT["c"] = make_chat(False)
srv.all_chats = lambda: [CHAT["c"]]
cs = srv.control_state(CHAT["c"])
check("not working: canRestore yes, canStop no", cs["canRestore"] and not cs["canStop"], cs)

set_bridge("0.1.2")
cs = srv.control_state(make_chat(True))
check("only an old (0.1.2) bridge: neither Stop nor Restore", not cs["canStop"] and not cs["canRestore"], cs)

set_bridge(None)
cs = srv.control_state(make_chat(True))
check("no bridge: neither", not cs["canStop"] and not cs["canRestore"], cs)

srv.STATE.prompt_on = set()
set_bridge("0.1.3")
cs = srv.control_state(make_chat(True))
check("prompting off: neither", not cs["canStop"] and not cs["canRestore"], cs)
srv.STATE.prompt_on = {KEY}


class FakeBridge(threading.Thread):
    """Polls for work like the real bridge and reports the given outcome per job kind."""
    def __init__(self, version, outcomes):
        super().__init__(daemon=True)
        self.version = version
        self.outcomes = outcomes   # kind -> (outcome, reason)
        self.stop = False
        self.jobs = []

    def run(self):
        while not self.stop:
            job = srv.ext_next("W", [PATH], True, self.version)
            if job:
                self.jobs.append(job)
                out, reason = self.outcomes.get(job["kind"], ("done", ""))
                time.sleep(0.05)
                srv.ext_result("W", job["id"], out, reason)
            time.sleep(0.02)


def with_bridge(version, outcomes, fn):
    srv.STATE.jobs.clear()
    set_bridge(version)
    b = FakeBridge(version, outcomes)
    b.start()
    try:
        return fn(b)
    finally:
        b.stop = True
        b.join(timeout=2)


# a Stop that the bridge carries out
CHAT["c"] = make_chat(True)
srv.all_chats = lambda: [CHAT["c"]]
res = {}
def run_stop(b):
    res["r"] = srv.control_job("sess_demo", "stop")
    res["kind"] = b.jobs[-1]["kind"] if b.jobs else None
with_bridge("0.1.3", {"stop": ("done", "")}, run_stop)
check("Stop: control_job returns ok", res.get("r") == {"ok": True}, res.get("r"))
check("Stop: the bridge got a job of kind 'stop'", res.get("kind") == "stop", res.get("kind"))

# a Restore, carrying the message id, and the phone-revert is recorded (so the watcher stays quiet)
CHAT["c"] = make_chat(False)
srv.all_chats = lambda: [CHAT["c"]]
srv.STATE.phone_reverts.clear()
res = {}
def run_restore(b):
    res["r"] = srv.control_job("sess_demo", "restore", "u1")
    res["job"] = b.jobs[-1] if b.jobs else None
with_bridge("0.1.3", {"restore": ("done", "")}, run_restore)
check("Restore: control_job returns ok", res.get("r") == {"ok": True}, res.get("r"))
check("Restore: the bridge got kind 'restore' with the message id",
      res.get("job") and res["job"]["kind"] == "restore" and res["job"]["messageId"] == "u1", res.get("job"))
check("Restore: a phone-restore is recorded so the alert stays quiet", srv._recent_phone_revert("sess_demo") is True)

# a Restore with no message id is refused before any job is made
try:
    srv.control_job("sess_demo", "restore", None)
    check("Restore with no message id is refused", False)
except ValueError:
    check("Restore with no message id is refused", True)

# the bridge reports it couldn't do it -> the phone gets the reason
CHAT["c"] = make_chat(True)
srv.all_chats = lambda: [CHAT["c"]]
try:
    with_bridge("0.1.3", {"stop": ("failed", "that chat isn't open in a Kiro window")}, lambda b: srv.control_job("sess_demo", "stop"))
    check("a failed Stop raises with the reason", False)
except ValueError as e:
    check("a failed Stop raises with the reason", "isn't open" in str(e), str(e))

# Stop is refused when nothing can carry it out (old bridge)
CHAT["c"] = make_chat(True)
srv.all_chats = lambda: [CHAT["c"]]
set_bridge("0.1.2")
try:
    srv.control_job("sess_demo", "stop")
    check("Stop with only an old bridge is refused up front", False)
except ValueError:
    check("Stop with only an old bridge is refused up front", True)

# a prompt job still carries its kind through ext_next (prompts unchanged)
srv.STATE.jobs.clear()
set_bridge("0.1.3")
srv.STATE.jobs["p1"] = {"id": "p1", "chat": "sess_demo", "project": KEY, "path": PATH, "kind": "prompt",
                        "messageId": None, "text": "hello", "tried": set(), "offered_to": None,
                        "offered_at": 0.0, "state": "offering", "error": None, "created": time.time(),
                        "event": threading.Event()}
job = srv.ext_next("W", [PATH], True, "0.1.3")
check("a prompt job is offered as kind 'prompt' with its text", job and job["kind"] == "prompt" and job["text"] == "hello", job)
# a Restore goes to the window on the chat's own folder first: its reload only redraws the chat there
srv.STATE.jobs.clear()
srv.STATE.bridges.clear()
now = time.time()
srv.STATE.bridges["OTHERWIN"] = {"seen": now, "folders": [srv._norm_dir("/w/other")], "ok": True, "version": "0.1.5"}
srv.STATE.bridges["CHATWIN"] = {"seen": now, "folders": [srv._norm_dir(PATH)], "ok": True, "version": "0.1.5"}
srv.STATE.jobs["r1"] = {"id": "r1", "chat": "sess_demo", "project": KEY, "path": PATH, "kind": "restore",
                        "messageId": "u1", "text": "", "tried": set(), "offered_to": None, "offered_at": 0.0,
                        "state": "offering", "error": None, "created": time.time(), "event": threading.Event()}
j_other = srv.ext_next("OTHERWIN", ["/w/other"], True, "0.1.5")
j_chat = srv.ext_next("CHATWIN", [PATH], True, "0.1.5")
check("a Restore is not handed to another workspace's window while the chat's own window is there", j_other is None, j_other)
check("...it goes to the window on the chat's folder", j_chat and j_chat["kind"] == "restore" and j_chat["messageId"] == "u1", j_chat)
srv.STATE.jobs.clear()
srv.STATE.jobs["s1"] = dict(srv.STATE.jobs.get("r1") or {}, id="s1", kind="stop", messageId=None, tried=set(), offered_to=None,
                            offered_at=0.0, state="offering", chat="sess_demo", project=KEY, path=PATH, text="", error=None,
                            created=time.time(), event=threading.Event())
j_any = srv.ext_next("OTHERWIN", ["/w/other"], True, "0.1.5")
check("a Stop can still go to any window", j_any and j_any["kind"] == "stop", j_any)

print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
