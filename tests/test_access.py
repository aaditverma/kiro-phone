#!/usr/bin/env python3
"""The off-network key gate. A request that arrives through a tunnel (a
forwarding header present) must show the access key (a week) before it can see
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
           KIRO_PHONE_MACKEY=mackey, KIRO_PHONE_ACCESSKEY=accesskey, KIRO_PHONE_REQUEST_TIMEOUT="2",
           KIRO_PHONE_TOTP=os.path.join(tmp, "authenticator"), KIRO_PHONE_TOTP_PAUSE="3")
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

    # A request body is read into memory before anything checks who sent it, and the sign-in box
    # answers before any token is checked. A huge body is turned away unread; a client that stops
    # half way is let go (the test server's request timeout is 2 s).
    import socket

    def raw(request, wait=8):
        """Send raw bytes. Returns (the answer's first line, seconds until it came)."""
        t0 = time.time()
        c = socket.create_connection(("127.0.0.1", int(PORT)), timeout=wait)
        try:
            c.sendall(request)
            data = b""
            while b"\r\n" not in data:
                chunk = c.recv(4096)
                if not chunk:
                    break
                data += chunk
            return data.split(b"\r\n")[0].decode("latin-1"), time.time() - t0
        except socket.timeout:
            return "(no answer)", time.time() - t0
        finally:
            c.close()

    st, took = raw(b"POST /api/signin HTTP/1.0\r\nContent-Length: 50000000\r\n\r\n")
    check("a 50 MB sign-in body is refused at once, unread", st.startswith("HTTP/1.0 413") and took < 3, (st, took))
    st, took = raw(b"POST /api/signin HTTP/1.0\r\nContent-Length: 5000\r\n\r\n")
    check("even 5 KB is too much for the sign-in box (a token is about 50 characters)", st.startswith("HTTP/1.0 413"), st)
    st, took = raw(("POST /api/draft HTTP/1.0\r\nAuthorization: Bearer %s\r\nContent-Length: 2000000\r\n\r\n" % TOKEN).encode())
    check("a signed-in request over 1 MB is refused at once as well", st.startswith("HTTP/1.0 413") and took < 3, (st, took))
    st, took = raw(("POST /hook HTTP/1.0\r\nAuthorization: Bearer %s\r\nContent-Length: 2000000\r\n\r\n" % TOKEN).encode())
    check("so is a gate request that large (the gate then asks on the laptop)", st.startswith("HTTP/1.0 413") and took < 3, (st, took))
    s, hd, b = req("POST", "/api/signin", {"token": TOKEN})
    check("sign-in with the right token still works", s == 200 and jbody(b).get("ok") is True
          and set_cookie(hd, "kp_token") == TOKEN, (s, b))
    s, hd, b = req("POST", "/api/signin", {"token": "x" * 3000})
    check("a 3 KB sign-in body is still read, and the wrong token turned down", s == 403 and jbody(b).get("ok") is False, (s, b))
    st, took = raw(b"POST /api/signin HTTP/1.0\r\nContent-Length: 100\r\n\r\n")
    check("a client that promises a body and sends none gets its answer after the timeout, not a thread held for ever",
          st.startswith("HTTP/1.0 403") and took < 6, (st, took))

    # A page on another port of this host is the same site, so the SameSite=Strict cookie goes with its POST,
    # and a text/plain or form POST needs no preflight. The cookie alone must not vouch for one.
    def post_as(path, data, ctype, headers):
        h = dict(headers)
        if ctype is not None:
            h["Content-Type"] = ctype
        r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method="POST", headers=h)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status
        except urllib.error.HTTPError as e:
            return e.code
    cookie_only = {"Cookie": "kp_token=" + TOKEN, "Origin": "http://127.0.0.1:9999"}
    body = json.dumps({"project": "x", "on": False}).encode()
    for ctype in ("text/plain", "text/plain; charset=UTF-8", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", None):
        check("a cookie-only POST of type %r from another origin is turned away" % ctype, post_as("/api/approvals", body, ctype, cookie_only) == 415)
    check("...the picture route too", post_as("/api/upload?chat=x", b"\x89PNG\r\n\x1a\n", "text/plain", cookie_only) == 415)
    check("...and the gate's route", post_as("/hook", body, "text/plain", cookie_only) == 415)
    check("the app's own page (JSON, the cookie) still works", post_as("/api/approvals", body, "application/json", cookie_only) == 200)
    check("a picture from the app's own page (an image type, the cookie) still gets as far as the upload",
          post_as("/api/upload?chat=x", b"\x89PNG\r\n\x1a\n", "image/png", cookie_only) == 400)   # 400: no such chat; not 415
    check("a Bearer-token client with no type at all still works (the gate, the Mac scripts)",
          post_as("/api/approvals", body, None, {"Authorization": "Bearer " + TOKEN}) == 200)
    check("a ?token= link client still works", post_as("/api/approvals?token=" + TOKEN, body, "text/plain", {}) == 200)
    check("the sign-in box is not affected (it answers before any token is checked)",
          post_as("/api/signin", json.dumps({"token": "wrong"}).encode(), "text/plain", {}) == 403)

    # Cookies set through the tunnel (https) are marked Secure, so a browser never sends them over a
    # plain http:// address; at home (plain http) they are not, because a Secure cookie wouldn't stick.
    def cookie_line(hd, name):
        return next((c for c in (hd.get_all("Set-Cookie") or []) if c.startswith(name + "=")), "")

    def secure(line):
        return "Secure" in [p.strip() for p in line.split(";")]

    s, hd, b = req("GET", "/?token=" + TOKEN, headers=fwd)
    check("the sign-in cookie from a link opened through the tunnel is Secure", secure(cookie_line(hd, "kp_token")), cookie_line(hd, "kp_token"))
    s, hd, b = req("GET", "/?token=" + TOKEN)
    check("...and at home it is not, and is otherwise the same",
          cookie_line(hd, "kp_token") == "kp_token=%s; Path=/; Max-Age=2592000; SameSite=Strict; HttpOnly" % TOKEN, cookie_line(hd, "kp_token"))
    s, hd, b = req("POST", "/api/signin", {"token": TOKEN}, headers=fwd)
    check("the sign-in box's cookie through the tunnel is Secure", s == 200 and secure(cookie_line(hd, "kp_token")), cookie_line(hd, "kp_token"))
    s, hd, b = req("POST", "/api/signin", {"token": TOKEN})
    check("...and not at home", s == 200 and not secure(cookie_line(hd, "kp_token")) and "HttpOnly" in cookie_line(hd, "kp_token"))
    s, hd, b = req("POST", "/mac/key", {}, headers=mac)
    KEY2 = jbody(b).get("key", "")
    s, hd, b = req("POST", "/api/unlock", {"key": KEY2}, headers={**tok, **fwd})
    check("the key's unlock cookie through the tunnel is Secure", s == 200 and secure(cookie_line(hd, "kp_unlock")), cookie_line(hd, "kp_unlock"))
    s, hd, b = req("POST", "/api/unlock", {"key": KEY2}, headers=tok)
    check("...and at home it is not", s == 200 and not secure(cookie_line(hd, "kp_unlock")) and "HttpOnly" in cookie_line(hd, "kp_unlock"),
          cookie_line(hd, "kp_unlock"))
    s, hd, b = req("POST", "/api/disconnect", {}, headers={**tok, **fwd})
    check("logging out through the tunnel clears a Secure cookie with a Secure one",
          "Max-Age=0" in cookie_line(hd, "kp_unlock") and secure(cookie_line(hd, "kp_unlock")), cookie_line(hd, "kp_unlock"))
    # The authenticator (22 Dec): 6 digits typed in the key box, through the tunnel, once it's set up at
    # the Mac. This test's own TOTP, so the server's is checked against something independent.
    import base64, hashlib, hmac, struct
    def code_at(secret, t):
        h = hmac.new(secret, struct.pack(">Q", int(t // 30)), hashlib.sha1).digest()
        o = h[-1] & 15
        return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)
    WRONG_KEY = "That key is wrong or has expired."
    s, hd, b = req("POST", "/api/unlock", {"key": "123456"}, headers={**tok, **fwd})
    check("not set up: 6 digits are just a wrong key", s == 403 and jbody(b).get("error") == WRONG_KEY and "triesLeft" not in jbody(b), (s, b))
    s, hd, b = req("POST", "/mac/totp/begin", {}, headers={**mac, **fwd})
    check("setting it up can't be done through the tunnel", s == 403, (s, b))
    s, hd, b = req("POST", "/mac/totp/begin", {}, headers=mac)
    sk = jbody(b).get("secret", "").replace(" ", "")
    SEC = base64.b32decode(sk + "=" * (-len(sk) % 8)) if sk else b""
    check("the Mac gets a setup key", s == 200 and len(SEC) == 20, (s, b))
    t0 = time.time()
    s, hd, b = req("POST", "/mac/totp/confirm", {"code": code_at(SEC, t0)}, headers=mac)
    check("...and confirms it with a code", s == 200 and jbody(b).get("ok") is True, (s, b))
    s, hd, b = req("POST", "/mac/status", {}, headers=mac)
    check("status: set up", jbody(b).get("authenticator") is True, b)
    good = code_at(SEC, t0 + 30)   # the confirming code is used up; the next one is in the window
    s, hd, b = req("POST", "/api/unlock", {"key": good}, headers=fwd)
    check("a code still needs the sign-in token", s == 401, (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": good}, headers={**tok, **fwd})
    j = jbody(b)
    NEW = j.get("newKey", "")
    check("a code through the tunnel signs in, with a new key", s == 200 and j.get("ok") is True
          and re.fullmatch(r"[A-Z2-9]{4}(-[A-Z2-9]{4}){3}", NEW or "") and abs(j.get("expires", 0) - time.time() - 7 * 86400) < 30, (s, b))
    ck2 = {"Cookie": "kp_unlock=" + (set_cookie(hd, "kp_unlock") or "")}
    check("...its unlock cookie is Secure", secure(cookie_line(hd, "kp_unlock")), cookie_line(hd, "kp_unlock"))
    s, hd, b = req("GET", "/api/state", headers={**tok, **fwd, **ck2})
    check("...and opens the app", s == 200, (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": KEY2}, headers={**tok, **fwd})
    check("the key from before no longer works (the new one replaced it)", s == 403, (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": NEW}, headers={**tok, **fwd})
    check("the new key works", s == 200 and jbody(b).get("ok") is True, (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": good}, headers={**tok, **fwd})
    check("the same code a second time doesn't", s == 403 and jbody(b) == {"ok": False, "triesLeft": 4,
          "error": "That didn't work. 4 tries left."}, (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": "000000"}, headers=tok)
    check("at home 6 digits are just a wrong key, and don't count", s == 403 and jbody(b).get("error") == WRONG_KEY, (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": "000000"}, headers={**tok, **fwd})
    check("...through the tunnel the count goes on from 4", jbody(b).get("triesLeft") == 3, b)
    req("POST", "/api/unlock", {"key": "000000"}, headers={**tok, **fwd})
    s, hd, b = req("POST", "/api/unlock", {"key": "000000"}, headers={**tok, **fwd})
    check("...1 try left: 'try', not 'tries'", jbody(b).get("error") == "That didn't work. 1 try left.", b)
    s, hd, b = req("POST", "/api/unlock", {"key": "000000"}, headers={**tok, **fwd})
    j = jbody(b)
    check("the fifth wrong code pauses codes, saying until when", s == 403 and j.get("pausedUntil", 0) > time.time()
          and j.get("error", "").startswith("Too many tries. Codes work again at ") and j["error"].endswith(". Your access key still works."), (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": code_at(SEC, time.time() + 30)}, headers={**tok, **fwd})
    check("while paused, a code doesn't sign in", s == 403 and "pausedUntil" in jbody(b), (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": NEW}, headers={**tok, **fwd})
    check("...but the access key does", s == 200 and jbody(b).get("ok") is True, (s, b))
    time.sleep(3.2)
    s, hd, b = req("POST", "/api/unlock", {"key": "000000"}, headers={**tok, **fwd})
    check("after the pause, codes are tried again", jbody(b).get("triesLeft") == 4, b)
    s, hd, b = req("POST", "/mac/totp/off", {}, headers=mac)
    check("off at the Mac", s == 200 and "removed" in jbody(b).get("message", ""), (s, b))
    s, hd, b = req("POST", "/api/unlock", {"key": code_at(SEC, time.time())}, headers={**tok, **fwd})
    check("...and codes are just wrong keys again", s == 403 and jbody(b).get("error") == WRONG_KEY, (s, b))
    s, hd, b = req("POST", "/mac/status", {}, headers=mac)
    check("status: not set up", jbody(b).get("authenticator") is False, b)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
