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
import zipfile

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
# A stand-in for Kiro's add-on folder and its `kiro` command: the stand-in logs its
# arguments, keeps a copy of the package it was given, and "installs" it.
ext = os.path.join(tmp, "extensions")
os.makedirs(ext)
fake_log = os.path.join(tmp, "kiro-cli.log")
got = os.path.join(tmp, "got.vsix")
fake = os.path.join(tmp, "fake-kiro")
with open(fake, "w") as f:
    f.write('#!/bin/sh\necho "$@" >> "$FAKE_LOG"\n'
            'if [ "$1" = "--install-extension" ] && [ -f "$2" ]; then cp "$2" "$FAKE_GOT"; '
            'mkdir -p "$FAKE_EXT/local.kiro-session-folders-$FAKE_VERSION"; fi\n')
os.chmod(fake, 0o755)
version = json.load(open(os.path.join(APP, "session-folders", "package.json")))["version"]
env = dict(os.environ, KIRO_PHONE_LAUNCHAGENTS=agents, KIRO_PHONE_LOCAL=local, KIRO_PHONE_NO_LAUNCHCTL="1",
           KIRO_PHONE_EXTENSIONS=ext, KIRO_PHONE_KIRO_CLI=fake, FAKE_LOG=fake_log, FAKE_GOT=got, FAKE_EXT=ext,
           FAKE_VERSION=version)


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

    # ---- Session Folders (./setup --folders) ----
    open(local, "w").write("{}\n")
    open(plist, "w").write(before[1])   # this folder's own login item again, so no other problem is reported
    rc, out = setup("--check")
    check("folders: --check says it isn't installed and how to add it", "./setup --folders adds it" in out, out)
    rc, out = setup("--check", "--folders")
    check("folders: --check --folders only says what it would do",
          rc == 0 and "would build " + version in out and not os.path.exists(fake_log), out)
    rc, out = setup("--folders")
    calls = open(fake_log).read().split() if os.path.exists(fake_log) else []
    check("folders: installs with Kiro's command and the built package",
          rc == 0 and calls[:1] == ["--install-extension"] and calls[1:2] and calls[1].endswith(f"-{version}.vsix"), (out, calls))
    try:
        z = zipfile.ZipFile(got)
        pkg = json.loads(z.read("extension/package.json"))
        names = set(z.namelist())
    except Exception as e:
        pkg, names = {}, set()
    check("folders: the package is this copy, with its name and version",
          pkg.get("publisher") == "local" and pkg.get("name") == "kiro-session-folders" and pkg.get("version") == version, pkg)
    check("folders: the package leaves out tests, build.py and the notes",
          "extension/extension.js" in names and not any(n.startswith("extension/tests/") or n.endswith("build.py")
                                                        or n.endswith("NOTES.md") for n in names), sorted(names))
    check("folders: it says so, and to reload Kiro's windows", f"{version} installed" in out and "Reload Window" in out, out)
    check("folders: the build was cleaned up", not [n for n in os.listdir(os.path.join(APP, "session-folders"))
                                                     if n.endswith(".vsix")])
    rc, out = setup("--folders")
    check("folders: run again, it's already installed and Kiro isn't asked again",
          rc == 0 and "already installed" in out and len(open(fake_log).read().split()) == 2, out)
    os.rename(os.path.join(ext, f"local.kiro-session-folders-{version}"), os.path.join(ext, "local.kiro-session-folders-0.0.1"))
    rc, out = setup("--check")
    check("folders: an older version installed: --check offers the update", "0.0.1 installed; this copy has " + version in out, out)

    # ---- a folder whose name has XML-special characters (& < >) ----
    odd = os.path.join(tmp, "Kiro & <Phone> copy")
    os.makedirs(os.path.join(odd, "remote"))
    shutil.copy(os.path.join(APP, "setup"), os.path.join(odd, "setup"))
    shutil.copy(os.path.join(APP, "server.py"), os.path.join(odd, "server.py"))   # setup reads TESTED_KIRO from it
    shutil.copy(os.path.join(APP, "remote", "com.kiro.phone.server.plist"), os.path.join(odd, "remote", "com.kiro.phone.server.plist"))
    agents2 = os.path.join(tmp, "LaunchAgents2")
    env2 = dict(env, KIRO_PHONE_LAUNCHAGENTS=agents2, KIRO_PHONE_LOCAL=os.path.join(tmp, "local2.json"))
    r = subprocess.run([sys.executable, os.path.join(odd, "setup")], env=env2, capture_output=True, text=True, timeout=60)
    odd_real = os.path.realpath(odd)
    plist2 = os.path.join(agents2, "com.kiro.phone.server.plist")
    try:
        p2 = plistlib.load(open(plist2, "rb"))
    except Exception as e:
        p2 = {"unreadable": type(e).__name__ + ": " + str(e)}
    check("a folder named with & < > gets a login item launchd can read",
          p2.get("ProgramArguments", [])[-1:] == [os.path.join(odd_real, "server.py")] and p2.get("WorkingDirectory") == odd_real
          and p2.get("StandardOutPath") == os.path.join(odd_real, "server.log"), p2)
    r2 = subprocess.run([sys.executable, os.path.join(odd, "setup")], env=env2, capture_output=True, text=True, timeout=60)
    check("...and running ./setup again there says it is already set up, not 'somewhere else'",
          r2.returncode == 0 and "already set up" in r2.stdout and "Left alone" not in r2.stdout, r2.stdout + r2.stderr)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
