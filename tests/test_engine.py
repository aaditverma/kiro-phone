#!/usr/bin/env python3
"""Exercises the approval engine against a temp permissions file (env overrides),
with the global hook install disabled. Never touches the real permissions.yaml."""
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request

HOME = os.path.expanduser("~")
# the app folder this tests/ folder sits in (KP_APP overrides)
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = "8799"
BASE = f"http://127.0.0.1:{PORT}"
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read
ALLOW_ALL = "rules:\n  - capability: all\n    effect: allow\n"
ORIGINAL = "rules:\n  - capability: shell\n    match:\n      - \"echo *\"\n    effect: allow\n"

fails = []


def check(name, ok, detail=""):
    print(("ok  " if ok else "FAIL") + "  " + name + (("  -> " + detail) if detail and not ok else ""))
    if not ok:
        fails.append(name)


def call(method, path, body=None, port=PORT, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def gate(payload, port=PORT, proxy=False):
    e = os.environ.copy()
    e["KIRO_PHONE_PORT"] = port
    e["KIRO_PHONE_ROOT"] = APP
    if proxy:   # a web proxy that nothing listens on, set the ways a Mac gets one
        for k in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
            e[k] = "http://127.0.0.1:9"
        for k in ("no_proxy", "NO_PROXY"):
            e.pop(k, None)
    p = subprocess.Popen([sys.executable, "gate.py"], cwd=APP, env=e,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    p.stdin.write(json.dumps(payload))
    p.stdin.close()
    p.stdin = None   # already closed: Python 3.9's communicate() would try to flush it and fail
    return p


def wait_pending():
    for _ in range(50):
        st = call("GET", "/api/state")
        if st["pending"]:
            return st["pending"][0]["id"]
        time.sleep(0.1)
    return None


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-engine-"))
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = _tok   # the test server, the gate and the scripts use it
PROJECT = os.path.join(tmp, "main-project")   # the main workspace, named in local.json below
os.makedirs(PROJECT)
MAIN = os.path.realpath(PROJECT).lower()        # its workspace key
with open(os.path.join(tmp, "local.json"), "w") as f:   # the server reads it from beside KIRO_PHONE_PERM
    json.dump({"main_workspace": PROJECT}, f)
perm = os.path.join(tmp, "permissions.yaml")
flag = os.path.join(tmp, "approvals.on")
open(perm, "w").write(ORIGINAL)

env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_FLAG=flag, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="", KIRO_PHONE_PORT=PORT,
           KIRO_PHONE_RECENT_OFF_SECS="2")   # the "just switched off" window, short so this test can wait it out
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    up = False
    for _ in range(50):
        try:
            urllib.request.urlopen(f"{BASE}/healthz", timeout=2)
            up = True
            break
        except Exception:
            time.sleep(0.1)
    check("server starts", up)

    check("approvals start off", call("GET", "/api/state")["approvals"] is False)

    # turn approvals ON -> temp perm becomes allow-all, backup holds the original, flag written
    call("POST", "/api/approvals", {"project": MAIN, "on": True})
    check("approvals on reported", call("GET", "/api/state")["approvals"] is True)
    check("perm replaced with allow-all", open(perm).read() == ALLOW_ALL, repr(open(perm).read()))
    check("backup holds original rules", os.path.exists(perm + ".kpbak") and open(perm + ".kpbak").read() == ORIGINAL)
    check("flag file written", os.path.exists(flag))

    # a shell command in the main workspace -> routed to the phone; allow it
    p = gate({"tool_input": {"command": "git push origin feat/dark-mode"}, "cwd": PROJECT})
    pid = wait_pending()
    check("pending command appears", pid is not None)
    if pid:
        call("POST", "/api/decide", {"id": pid, "decision": "allow"})
    rc = p.wait(timeout=10)
    check("allow -> gate exits 0 (runs)", rc == 0, f"rc={rc}")

    # deny
    p = gate({"tool_input": {"command": "rm -rf something"}, "cwd": PROJECT})
    pid = wait_pending()
    if pid:
        call("POST", "/api/decide", {"id": pid, "decision": "deny"})
    rc = p.wait(timeout=10)
    check("deny -> gate exits 2 (blocks)", rc == 2, f"rc={rc}")

    # a web proxy that doesn't exempt 127.0.0.1 must not cut the gate off from this Mac's own server
    # (it used to: every command then fell back to a laptop prompt)
    p = gate({"tool_input": {"command": "git status"}, "cwd": PROJECT}, proxy=True)
    pid = wait_pending()
    check("with a web proxy set, the command still reaches the phone", pid is not None)
    if pid:
        call("POST", "/api/decide", {"id": pid, "decision": "allow"})
    out, _ = p.communicate(timeout=15)
    check("...and Allow still reaches the gate: exit 0, no laptop prompt", p.returncode == 0 and "permissionDecision" not in out,
          f"rc={p.returncode} out={out[:100]}")

    # non-shell tool -> passthrough, nothing queued
    p = gate({"tool_input": {"path": "/x/y.ts"}})
    rc = p.wait(timeout=10)
    check("non-shell -> gate exits 0 (passthrough)", rc == 0, f"rc={rc}")
    check("no pending from non-shell", not call("GET", "/api/state")["pending"])

    # a different project's cwd -> passthrough
    p = gate({"tool_input": {"command": "ls"}, "cwd": os.path.join(tmp, "other-project")})
    rc = p.wait(timeout=10)
    check("other project -> gate exits 0 (passthrough)", rc == 0, f"rc={rc}")

    # helper unreachable -> gate asks (laptop fallback), never silently runs
    p = gate({"tool_input": {"command": "whoami"}, "cwd": PROJECT}, port="9999")
    out, _ = p.communicate(timeout=10)
    check("unreachable -> gate exits 0", p.returncode == 0, f"rc={p.returncode}")
    check("unreachable -> emits permissionDecision ask", '"permissionDecision": "ask"' in out, out[:120])

    # The hook command exactly as the server would install it (a sh wrapper that runs the gate only
    # while the flag file exists), run the way Kiro runs it.
    code = "import os,sys; sys.path.insert(0, %r); os.chdir(%r); import server; print(server.HOOK_COMMAND)" % (APP, APP)
    hook_cmd = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout.strip()
    payload = json.dumps({"tool_name": "execute_bash", "tool_input": {"command": "echo hi"}, "cwd": PROJECT, "session_id": ""})

    def real_hook():
        r = subprocess.run(hook_cmd, shell=True, input=payload, capture_output=True, text=True, env=env, cwd=APP, timeout=30)
        return r.returncode, r.stdout

    # turn approvals OFF -> original restored, backup gone, laptop normal
    call("POST", "/api/approvals", {"project": MAIN, "on": False})
    check("approvals off reported", call("GET", "/api/state")["approvals"] is False)
    check("perm restored to original", open(perm).read() == ORIGINAL, repr(open(perm).read()))
    check("backup removed", not os.path.exists(perm + ".kpbak"))
    # Kiro reloads a rules file when its file watcher fires, so for a moment after Off it may still
    # hold allow-everything. The flag file therefore stays for the same grace window the gate's
    # "just switched off -> the laptop asks" rule uses, naming nothing; without it the hook never
    # runs the gate and a command in that window runs with no question.
    check("the flag file stays through the grace window, naming nothing",
          os.path.exists(flag) and json.load(open(flag)).get("on") == [], str(os.path.exists(flag)))
    rc, out = real_hook()
    check("the real hook command, right after Off, runs the gate and the laptop asks",
          rc == 0 and '"permissionDecision": "ask"' in out, "exit %s, output %r" % (rc, out[:120]))
    time.sleep(3)   # the grace window is 2 s here (and the flag goes half a second after it)
    check("flag removed once the grace window is over", not os.path.exists(flag))
    rc, out = real_hook()
    check("...and after it the hook does nothing at all", rc == 0 and out.strip() == "", "exit %s, output %r" % (rc, out[:120]))

    # Switching on and off: never a moment with allow-everything in the rules and no flag file, which
    # is a moment when the hook would be a no-op while the rules allow everything.
    import threading
    stop_poll, gaps = [False], []

    def poll():
        while not stop_poll[0]:
            try:
                allow = open(perm).read() == ALLOW_ALL
            except OSError:
                continue
            if allow and not os.path.exists(flag):
                gaps.append(1)
    th = threading.Thread(target=poll)
    th.start()
    for _ in range(20):
        call("POST", "/api/approvals", {"project": MAIN, "on": True})
        call("POST", "/api/approvals", {"project": MAIN, "on": False})
    stop_poll[0] = True
    th.join()
    check("never allow-everything in the rules with no flag file, over 20 switch-ons and switch-offs", not gaps,
          "%d moments" % len(gaps))
    time.sleep(3)
    check("and the flag is gone again once the last grace window has passed", not os.path.exists(flag))
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
