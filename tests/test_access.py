#!/usr/bin/env python3
"""The off-network key gate. A request that arrives through a tunnel (a
forwarding header present) must show the 48h access key before it can see
anything; a request on the home network never has to. Runs a throwaway server
with its own temp key files on its own port. Never touches the real keys, the
real rules, or the server on 8787."""
import json
import os
import secrets
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = "8800"
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read

fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-access-"))
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = _tok   # the test server, the gate and the scripts use it
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
mackey = os.path.join(tmp, "mac-key")
MACKEY = "testmac-" + "0" * 40
open(mackey, "w").write(MACKEY + "\n")
accesskey = os.path.join(tmp, "access-key")
layout = os.path.join(tmp, "layout.json")
sessions = os.path.join(tmp, "sessions")
os.makedirs(sessions)

env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_LAYOUT=layout, KIRO_PHONE_PORT=PORT,
           KIRO_PHONE_MACKEY=mackey, KIRO_PHONE_ACCESSKEY=accesskey)
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

tok = {"Authorization": "Bearer " + TOKEN}
mac = {"Authorization": "Bearer " + MACKEY}
fwd = {"X-Forwarded-For": "203.0.113.9"}   # pretend the request came through a tunnel


def req(method, path, body=None, headers=None):
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def set_cookie(headers, name):
    for c in headers.get_all("Set-Cookie") or []:
        m = re.match(r"\s*%s=([^;]*)" % re.escape(name), c)
        if m:
            return m.group(1)
    return None


def jbody(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return {}


try:
    up = False
    for _ in range(80):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=2)
            up = True
            break
        except Exception:
            time.sleep(0.1)
    check("server up", up)

    # on the home network: no forwarding headers, so the gate never fires
    s, hd, b = req("GET", "/?token=" + TOKEN)
    check("LAN root serves the app", s == 200 and b"/app.js" in b and b"Enter your access key" not in b, (s, b[:80]))
    s, hd, b = req("GET", "/api/state", headers=tok)
    check("LAN api works with no key at all", s == 200, (s, b))

    # through a tunnel, before unlocking
    s, hd, b = req("GET", "/?token=" + TOKEN, headers=fwd)
    check("remote root serves the lock screen", s == 200 and b"Enter your access key" in b, (s, b[:80]))
    check("remote root still sets the login cookie", set_cookie(hd, "kp_token") == TOKEN)
    s, hd, b = req("GET", "/api/state", headers={**tok, **fwd})
    check("remote api is 403 locked", s == 403 and jbody(b).get("error") == "locked", (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": "WRON-GKEY-WRON-GKEY"}, headers={**tok, **fwd})
    check("remote unlock with a wrong key refused", s == 403 and jbody(b).get("ok") is False, (s, b))

    # a mac endpoint must stay unreachable through the tunnel even with the mac key
    s, hd, b = req("POST", "/mac/status", {}, headers={**mac, **fwd})
    check("mac endpoint refused through a tunnel", s == 403, (s, b))

    # mint the key on the Mac (localhost, mac key, no forwarding header)
    s, hd, b = req("POST", "/mac/key", {}, headers=mac)
    j = jbody(b)
    check("mac mints an access key", s == 200 and j.get("key") and j.get("expires"), (s, b))
    KEY = j.get("key", "")
    s, hd, b = req("POST", "/mac/status", {}, headers=mac)
    check("status shows the key active", jbody(b).get("access_key", {}).get("active") is True, b)

    # the right key unlocks and hands back an unlock cookie
    s, hd, b = req("POST", "/api/unlock", {"key": KEY}, headers={**tok, **fwd})
    check("remote unlock with the right key", s == 200 and jbody(b).get("ok") is True, (s, b))
    unlock = set_cookie(hd, "kp_unlock")
    check("an unlock cookie is issued", bool(unlock), unlock)
    ck = {"Cookie": "kp_unlock=" + (unlock or "")}

    # the key is forgiving about hyphens and case
    s, hd, b = req("POST", "/api/unlock", {"key": KEY.replace("-", "").lower()}, headers={**tok, **fwd})
    check("key works without hyphens and lower-case", s == 200 and jbody(b).get("ok") is True, (s, b))

    # unlocked: both the app and the api come through over the tunnel
    s, hd, b = req("GET", "/api/state", headers={**tok, **fwd, **ck})
    check("remote api works once unlocked", s == 200, (s, b))
    s, hd, b = req("GET", "/?token=" + TOKEN, headers={**fwd, **ck})
    check("remote root serves the app once unlocked", s == 200 and b"/app.js" in b and b"Enter your access key" not in b, (s, b[:80]))

    # disconnect = logout: clears the unlock cookie, but the key itself still works
    s, hd, b = req("POST", "/api/disconnect", {}, headers={**tok, **fwd, **ck})
    check("disconnect logs out", s == 200 and jbody(b).get("loggedOut") is True, (s, b))
    cleared = next((c for c in (hd.get_all("Set-Cookie") or []) if c.startswith("kp_unlock=")), None)
    check("disconnect clears the unlock cookie", bool(cleared) and "Max-Age=0" in cleared, cleared)
    s, hd, b = req("POST", "/api/unlock", {"key": KEY}, headers={**tok, **fwd})
    check("the key is still valid after a logout", s == 200 and jbody(b).get("ok") is True, (s, b))

    # a fresh key logs out anyone still holding the old one (its cookie names an old key id)
    s, hd, b = req("POST", "/mac/key", {}, headers=mac)
    newkey = jbody(b).get("key", "")
    check("a second key differs from the first", newkey and newkey != KEY, (KEY, newkey))
    s, hd, b = req("GET", "/api/state", headers={**tok, **fwd, **ck})
    check("the old unlock cookie is voided by a new key", s == 403, (s, b))

    # an expired key no longer unlocks
    rec = json.loads(open(accesskey).read())
    rec["expires"] = int(time.time()) - 10
    open(accesskey, "w").write(json.dumps(rec))
    s, hd, b = req("POST", "/api/unlock", {"key": newkey}, headers={**tok, **fwd})
    check("an expired key no longer unlocks", s == 403, (s, b))
    s, hd, b = req("POST", "/mac/status", {}, headers=mac)
    check("status shows the key inactive once expired", jbody(b).get("access_key", {}).get("active") is False, b)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
