#!/usr/bin/env python3
"""A second Kiro Phone server started while one is running must stop at once and
change nothing: before 10 Dec it put the running server's rules back and deleted
its flag file first, which undid its approvals. Also checks that local.json's
settings (port, where alert taps open) are read, and that settings it doesn't
have keep their old values. Throwaway servers and temp files only."""
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get("KP_SECOND_PORT", "8792")
TOKEN = secrets.token_hex(24)
ALLOW_ALL = "rules:\n  - capability: all\n    effect: allow\n"
ORIGINAL = "rules:\n  - capability: shell\n    match:\n      - \"echo *\"\n    effect: allow\n"

fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method=method,
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def settings(env_extra):
    """The server's settings for a given environment, without starting it."""
    code = ("import importlib.util, json; s = importlib.util.spec_from_file_location('kp', 'server.py'); "
            "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); "
            "print(json.dumps({'PORT': m.PORT, 'OPEN_IN': m.OPEN_IN, 'ROOT': m.ROOT, 'HOOK': m.HOOK_COMMAND}))")
    r = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True,
                       env=dict(os.environ, **env_extra))
    return json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else {"error": r.stderr[-300:]}


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-second-"))
tok = os.path.join(tmp, "token")
open(tok, "w").write(TOKEN + "\n")
project = os.path.join(tmp, "main-project")
os.makedirs(project)
main_key = os.path.realpath(project).lower()
local = os.path.join(tmp, "local.json")
json.dump({"main_workspace": project}, open(local, "w"))
perm = os.path.join(tmp, "permissions.yaml")
flag = os.path.join(tmp, "approvals.on")
open(perm, "w").write(ORIGINAL)
env = dict(os.environ, KIRO_PHONE_PERM=perm, KIRO_PHONE_FLAG=flag, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP,
           KIRO_PHONE_CAFFEINATE="", KIRO_PHONE_PORT=PORT, KIRO_PHONE_TOKEN_FILE=tok,
           KIRO_PHONE_SESSIONS=os.path.join(tmp, "sessions"), KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"))
first = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    up = False
    for _ in range(80):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/healthz", timeout=2)
            up = True
            break
        except Exception:
            time.sleep(0.1)
    check("first server up", up)
    call("POST", "/api/approvals", {"project": main_key, "on": True})
    check("approvals on: rules allow everything, flag written",
          open(perm).read() == ALLOW_ALL and os.path.exists(flag) and os.path.exists(perm + ".kpbak"))

    second = subprocess.run([sys.executable, "server.py"], cwd=APP, env=env, capture_output=True, text=True, timeout=30)
    check("a second server stops with an error", second.returncode == 1, second.returncode)
    check("...and says one is already running", "already running" in second.stderr, second.stderr[-200:])
    check("...and left the rules as they were", open(perm).read() == ALLOW_ALL)
    check("...and left the flag file", os.path.exists(flag))
    check("...and left the rules backup", os.path.exists(perm + ".kpbak"))
    check("the first server still has approvals on", call("GET", "/api/state")["approvals"] is True)
    call("POST", "/api/approvals", {"project": main_key, "on": False})
    check("switching off still puts the rules back, and the flag names nothing any more",
          open(perm).read() == ORIGINAL and (not os.path.exists(flag) or json.load(open(flag)).get("on") == []))
finally:
    first.terminate()
    try:
        first.wait(timeout=5)
    except Exception:
        first.kill()

# local.json settings, read without starting a server
base = {"KIRO_PHONE_PERM": perm, "KIRO_PHONE_PORT": ""}
json.dump({"main_workspace": project}, open(local, "w"))
s = settings(base)
check("no port or alert setting: port 8787, taps open Chrome",
      s.get("PORT") == 8787 and s.get("OPEN_IN") == "googlechrome://navigate?url=", s)
json.dump({"main_workspace": project, "port": 8899, "alerts_open_in": "default"}, open(local, "w"))
s = settings(base)
check("local.json port and 'default' browser are used", s.get("PORT") == 8899 and s.get("OPEN_IN") == "", s)
json.dump({"port": "8899", "alerts_open_in": "firefox"}, open(local, "w"))
s = settings(base)
check("a bad port or browser name falls back to 8787 and Chrome",
      s.get("PORT") == 8787 and s.get("OPEN_IN") == "googlechrome://navigate?url=", s)
s = settings(dict(base, KIRO_PHONE_PORT="9001"))
check("KIRO_PHONE_PORT still wins", s.get("PORT") == 9001, s)
other = os.path.join(tmp, "elsewhere", "kiro phone's")
s = settings(dict(base, KIRO_PHONE_ROOT=other, KIRO_PHONE_PERM="", KIRO_PHONE_FLAG=""))
hook = s.get("HOOK", "")
check("installed elsewhere: the hook names that folder's flag and gate",
      "kiro-phone/approvals.on" not in hook and "elsewhere" in hook and "gate.py" in hook, hook)
try:
    r = subprocess.run(["sh", "-c", 'f() { printf "%s|" "$@"; }; eval "set -- $1"; f "$@"', "x", hook],
                       capture_output=True, text=True, timeout=10)
    parts = r.stdout.split("|")
    check("...and that command is valid sh, quotes and spaces included",
          parts[:2] == ["sh", "-c"] and other + "/approvals.on" in parts[2] and other + "/gate.py" in parts[2], r.stdout[:300])
except Exception as e:
    check("...and that command is valid sh, quotes and spaces included", False, e)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
