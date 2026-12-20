#!/usr/bin/env python3
"""The Mac's battery (18 Dec 2026): read from macOS's pmset text, sent with the side menu's data, and an alert
once at 20% and once at 10% while the Mac runs on its battery, again only after it's been plugged in, and only
while some workspace's approvals are on. Imports server.py with every file it writes in a temp folder, and
starts one throwaway server on its own port; the battery is given as pmset's text (KIRO_PHONE_BATTERY), so the
real one is never read."""
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-battery-"))
for k, v in (("PERM", "permissions.yaml"), ("TOKEN_FILE", "token"), ("LOCAL", "local.json"), ("SEEN", "seen.json"),
             ("SESSIONS", "sessions")):
    os.environ["KIRO_PHONE_" + k] = os.path.join(tmp, v)
os.environ.pop("KIRO_PHONE_BATTERY", None)
spec = importlib.util.spec_from_file_location("kp_server_battery", os.path.join(APP, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok:
        fails.append(name)
if not hasattr(srv, "parse_battery"):
    check("the server reads the Mac's battery", False, "no parse_battery")
    print("\n" + str(len(fails)) + " FAILED")
    sys.exit(1)

def batt(line, source="Battery Power"):
    return f"Now drawing from '{source}'\n -InternalBattery-0 (id=23527523)\t{line} present: true\n"
P = srv.parse_battery

# 1. reading pmset's text
b = P(batt("86%; discharging; 20:00 remaining"))
check("on battery: 86%, about 20 h left", b == {"pct": 86, "onBattery": True, "charging": False, "minutes": 1200,
      "label": "86% \u00B7 20 h left"}, b)
check("...45 minutes left", P(batt("12%; discharging; 0:45 remaining"))["label"] == "12% \u00B7 45 min left")
check("...an hour and 20 minutes", P(batt("30%; discharging; 1:20 remaining"))["label"] == "30% \u00B7 1 h 20 min left")
check("...about an hour", P(batt("25%; discharging; 1:02 remaining"))["label"] == "25% \u00B7 1 h left")
check("...while macOS is still working out the time: only the percentage", P(batt("86%; discharging; (no estimate)"))["label"] == "86%"
      and P(batt("86%; discharging; 0:00 remaining"))["label"] == "86%")
c = P(batt("95%; charging; 0:42 remaining", "AC Power"))
check("plugged in and charging", c["onBattery"] is False and c["charging"] is True and c["label"] == "95% \u00B7 charging" and c["minutes"] is None, c)
check("plugged in and full", P(batt("100%; charged; 0:00 remaining", "AC Power"))["label"] == "100% \u00B7 plugged in")
check("plugged in, not charging", P(batt("80%; AC attached; not charging", "AC Power"))["label"] == "80% \u00B7 plugged in")
check("a Mac with no battery: nothing", P("Now drawing from 'AC Power'\n") is None)
check("text of a shape it doesn't know: nothing", P("garbage") is None and P(None) is None and P("") is None)

# 2. a test server never reads the real battery
check("no battery given: none (the real one isn't read)", srv.mac_battery() is None)
os.environ["KIRO_PHONE_BATTERY"] = batt("64%; discharging; 5:00 remaining")
check("given one: that one", (srv.mac_battery() or {}).get("pct") == 64, srv.mac_battery())

# 3. the low-battery alert
srv.ntfy_topic = lambda: "test-topic"
on = {"x"}
srv.active_keys = lambda: set(on)
def drain():
    got = []
    while not srv.ALERTS.empty():
        got.append(srv.ALERTS.get_nowait())
    return got
def at(pct, source="Battery Power"):
    os.environ["KIRO_PHONE_BATTERY"] = batt(f"{pct}%; {'discharging' if source == 'Battery Power' else 'charging'}; 1:00 remaining", source)
    srv.battery_watch()
    return drain()
drain()
check("50% on battery: no alert", at(50) == [])
a = at(20)
check("20%: one alert", len(a) == 1 and a[0]["title"] == "Kiro Phone" and "battery is at 20%" in a[0]["message"]
      and "isn't plugged in" in a[0]["message"] and a[0].get("tags") == ["battery"], a)
check("...and not again at 19%", at(19) == [])
a = at(10)
check("10%: one more", len(a) == 1 and "at 10%" in a[0]["message"], a)
check("...and none at 8%", at(8) == [])
check("plugged in: none", at(8, "AC Power") == [])
check("unplugged again at 15%: the 20% alert again (once)", len(at(15)) == 1 and at(14) == [])
at(50, "AC Power")
a = at(7)
check("found already below 10%: only one alert, not two", len(a) == 1 and "at 7%" in a[0]["message"] and at(6) == [], a)
at(50, "AC Power")
on.clear()
check("no workspace's approvals on: no alert", at(18) == [])
on.add("x")
check("...and once one is on, it comes", len(at(18)) == 1)

# 4. the side menu's data carries it
PORT, TOKEN = "8865", secrets.token_hex(24)
open(os.path.join(tmp, "token"), "w").write(TOKEN + "\n")
open(os.path.join(tmp, "permissions.yaml"), "w").write("rules: []\n")
proj = os.path.join(tmp, "webshop")
os.makedirs(proj)
json.dump({"main_workspace": proj}, open(os.path.join(tmp, "local.json"), "w"))
os.makedirs(os.path.join(tmp, "sessions"), exist_ok=True)
env = dict(os.environ, KIRO_PHONE_PERM=os.path.join(tmp, "permissions.yaml"), KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP,
           KIRO_PHONE_CAFFEINATE="", KIRO_PHONE_SESSIONS=os.path.join(tmp, "sessions"), KIRO_PHONE_PORT=PORT,
           KIRO_PHONE_TOKEN_FILE=os.path.join(tmp, "token"), KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"),
           KIRO_PHONE_BATTERY=batt("86%; discharging; 20:00 remaining"))
proc = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=1)
            break
        except Exception:
            time.sleep(0.1)
    r = urllib.request.Request("http://127.0.0.1:%s/api/projects" % PORT, headers={"Authorization": "Bearer " + TOKEN})
    d = json.load(urllib.request.urlopen(r, timeout=20))
    check("the side menu's data carries the battery", (d.get("battery") or {}).get("label") == "86% \u00B7 20 h left", d.get("battery"))
finally:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()

print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
