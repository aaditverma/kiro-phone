#!/usr/bin/env python3
"""Verifies multi-project viewing against a temp permissions file.
Confirms /api/projects groups every project, the main workspace is the ONLY approvable one,
scoped /api/chats works per project, and the drawer markup is served.
Never touches the real permissions file."""
import glob
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

HOME = os.path.expanduser("~")
# the app folder this tests/ folder sits in (KP_APP overrides)
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = "8798"
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read
fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + detail) if detail and not ok else ""))
    if not ok:
        fails.append(name)


def req(path, timeout=15):
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path),
                               headers={"Authorization": "Bearer " + TOKEN})
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", "replace")


def scoped(key):
    return json.loads(req("/api/chats?project=" + urllib.parse.quote(key))[1])


SESSIONS = os.path.join(HOME, ".kiro", "sessions")


def main_workspace():
    """The workspace these checks use: the one local.json names, else the one with
    the most Kiro chats on this Mac. "" when the Mac has no chats."""
    try:
        with open(os.path.join(APP, "local.json"), encoding="utf-8") as f:
            p = json.load(f).get("main_workspace")
        if isinstance(p, str) and p.strip():
            return os.path.expanduser(p).rstrip("/")
    except (OSError, ValueError, AttributeError):
        pass
    counts = {}
    for sj in glob.glob(os.path.join(SESSIONS, "*", "sess_*", "session.json")):
        try:
            d = json.load(open(sj, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        wp = d.get("workspacePaths") or d.get("rootPaths") or []
        if wp and isinstance(wp[0], str):
            counts[wp[0]] = counts.get(wp[0], 0) + 1
    return max(counts, key=counts.get) if counts else ""


PROJECT = main_workspace()
if not PROJECT:
    print("skip: no Kiro chats on this Mac to test against")
    sys.exit(0)
MAIN = os.path.realpath(PROJECT).lower()   # the main workspace's key


tmp = tempfile.mkdtemp(prefix="kp-mp-")
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = _tok   # the test server, the gate and the scripts use it
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
with open(os.path.join(tmp, "local.json"), "w") as f:   # the server reads it from beside KIRO_PHONE_PERM
    json.dump({"main_workspace": PROJECT}, f)
env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_FLAG=os.path.join(tmp, "flag"),
           KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="", KIRO_PHONE_PORT=PORT)
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    up = False
    for _ in range(50):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=2)
            up = True
            break
        except Exception:
            time.sleep(0.1)
    check("server up", up)

    projs = json.loads(req("/api/projects")[1])["projects"]
    check("projects returned", len(projs) >= 1, str(len(projs)))
    check("rows carry key/name/chats/working/needs/approvable",
          all(all(k in p for k in ("key", "name", "chats", "working", "needs", "approvable")) for p in projs))
    approvable = [p for p in projs if p["approvable"]]
    check("exactly one approvable project", len(approvable) == 1, str([p["name"] for p in approvable]))
    check("the approvable one is the main workspace", bool(approvable) and approvable[0]["key"] == MAIN,
          approvable[0]["name"] if approvable else "none")
    check("the main workspace sorts first", bool(projs) and projs[0]["approvable"])
    others = [p for p in projs if not p["approvable"]]
    check("other projects discovered", len(others) >= 1, str([p["name"] for p in others]))
    check("every other project has needs=0", all(p["needs"] == 0 for p in others))

    mp = approvable[0]
    dmp = scoped(mp["key"])
    check("main scoped: approvable true + chats list", dmp["project"]["approvable"] is True and isinstance(dmp["chats"], list))
    check("main scoped chat count matches drawer", len(dmp["chats"]) == mp["chats"],
          "%s vs %s" % (len(dmp["chats"]), mp["chats"]))
    d0 = json.loads(req("/api/chats")[1])
    check("no project param defaults to the main workspace", d0["project"]["approvable"] is True and len(d0["chats"]) == len(dmp["chats"]))

    for p in others:
        dp = scoped(p["key"])
        check("scoped '%s' is view-only" % p["name"], dp["project"]["approvable"] is False)
        check("scoped '%s' chat count matches drawer" % p["name"], len(dp["chats"]) == p["chats"],
              "%s vs %s" % (len(dp["chats"]), p["chats"]))

    total_scoped = sum(len(scoped(p["key"])["chats"]) for p in projs)
    check("every chat lands in exactly one project", total_scoped == sum(p["chats"] for p in projs),
          "%s vs %s" % (total_scoped, sum(p["chats"] for p in projs)))

    _, page = req("/?token=" + TOKEN)
    for marker in ['id="drawer"', 'id="menu"', 'id="projects"', 'id="drawer-scrim"']:
        check("page has " + marker, marker in page)
    check("redundant sheet 'this phone' line removed", "this phone" not in page)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
