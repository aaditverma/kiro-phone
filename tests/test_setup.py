#!/usr/bin/env python3
"""./setup against throwaway folders: --check changes nothing; a first run writes
local.json and the login item pointing at this folder; a second run leaves both
alone; another Kiro Phone login item, or a broken local.json, is reported and left
untouched. launchctl is never run (KIRO_PHONE_NO_LAUNCHCTL=1), and the real
LaunchAgents folder and local.json are never touched."""
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:400]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-setup-"))
agents = os.path.join(tmp, "LaunchAgents")
local = os.path.join(tmp, "local.json")
work = os.path.join(tmp, "my project")
os.makedirs(work)
plist = os.path.join(agents, "com.kiro.phone.server.plist")
env = dict(os.environ, KIRO_PHONE_LAUNCHAGENTS=agents, KIRO_PHONE_LOCAL=local, KIRO_PHONE_NO_LAUNCHCTL="1")


def setup(*a):
    r = subprocess.run([sys.executable, os.path.join(APP, "setup"), *a], env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


try:
    rc, out = setup("--check")
    check("--check: exits 0 and says nothing changed", rc == 0 and "Nothing was changed." in out, out)
    check("--check: offers to install the login item", "would install" in out, out)
    check("--check: writes no login item and no local.json", not os.path.exists(agents) and not os.path.exists(local))

    rc, out = setup("--main-workspace", work, "--alerts", "default", "--port", "8899")
    check("first run: exits 0", rc == 0, out)
    d = json.load(open(local)) if os.path.exists(local) else {}
    check("first run: local.json has the three settings",
          d == {"main_workspace": work, "alerts_open_in": "default", "port": 8899}, d)
    p = plistlib.load(open(plist, "rb")) if os.path.exists(plist) else {}
    check("first run: the login item runs this folder's server.py",
          p.get("ProgramArguments", [])[-1:] == [os.path.join(APP, "server.py")] and p.get("WorkingDirectory") == APP, p)
    check("first run: no placeholder left in the login item", "__APP__" not in open(plist).read() if os.path.exists(plist) else False)
    check("first run: it would start the login item with launchctl", "would run: launchctl bootstrap" in out, out)
    check("first run: it lists the steps only you can do", "steps only you can do" in out, out)

    before = (open(local).read(), open(plist).read())
    rc, out = setup()
    check("second run: exits 0", rc == 0, out)
    check("second run: local.json and the login item unchanged", (open(local).read(), open(plist).read()) == before)

    rc, out = setup("--alerts", "chrome")
    d = json.load(open(local))
    check("a new value is saved; the other settings are kept",
          d == {"main_workspace": work, "alerts_open_in": "chrome", "port": 8899}, d)

    other = open(plist).read().replace(APP, "/somewhere/else")
    open(plist, "w").write(other)
    rc, out = setup()
    check("another Kiro Phone login item: reported, exit 1", rc == 1 and "Left alone" in out, out)
    check("...and left exactly as it was", open(plist).read() == other)

    open(local, "w").write("{ not json")
    rc, out = setup()
    check("a broken local.json: reported, exit 1, left as it was",
          rc == 1 and "can't be read" in out and open(local).read() == "{ not json", out)

    open(local, "w").write("{}\n")
    rc, out = setup("--alerts", "firefox")
    check("a bad option value is refused", rc != 0 and "chrome" in out, out)
    rc, out = setup("--main-workspace", os.path.join(tmp, "missing"))
    check("a main workspace that isn't a folder is refused", rc == 1 and "isn't a folder" in out, out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
