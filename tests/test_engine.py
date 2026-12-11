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


def gate(payload, port=PORT):
    e = os.environ.copy()
    e["KIRO_PHONE_PORT"] = port
    e["KIRO_PHONE_ROOT"] = APP
    p = subprocess.Popen([sys.executable, "gate.py"], cwd=APP, env=e,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    p.stdin.write(json.dumps(payload))
    p.stdin.close()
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
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_FLAG=flag, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="", KIRO_PHONE_PORT=PORT)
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

    # turn approvals OFF -> original restored, backup + flag gone, laptop normal
    call("POST", "/api/approvals", {"project": MAIN, "on": False})
    check("approvals off reported", call("GET", "/api/state")["approvals"] is False)
    check("perm restored to original", open(perm).read() == ORIGINAL, repr(open(perm).read()))
    check("backup removed", not os.path.exists(perm + ".kpbak"))
    check("flag removed", not os.path.exists(flag))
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
