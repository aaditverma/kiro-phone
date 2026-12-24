#!/usr/bin/env python3
"""Authenticator sign-in (22 Dec 2026): standard TOTP codes (RFC 6238's own test values), set up at the Mac
with a confirming code, each code good once, one 30 s step either side, 5 wrong codes pause codes (the
right one too) and alert, a code sign-in alerts, a success clears the count, setting up again replaces the
old one only once confirmed, and off removes it. Also the week-long access key. Imports server.py with
every file it writes in a temp folder; the real files are never touched."""
import base64
import hashlib
import hmac
import importlib.util
import os
import stat
import struct
import sys
import tempfile
import time
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp(prefix="kp-totp-")
for k, v in (("PERM", "perm"), ("TOKEN_FILE", "token"), ("LOCAL", "local.json"), ("SEEN", "seen.json"),
             ("SESSIONS", "sessions"), ("ACCESSKEY", "access-key"), ("TOTP", "authenticator")):
    os.environ["KIRO_PHONE_" + k] = os.path.join(tmp, v)
os.makedirs(os.path.join(tmp, "sessions"))
for k in ("KIRO_PHONE_TOTP_PAUSE", "KIRO_PHONE_KEY_TTL"):
    os.environ.pop(k, None)
spec = importlib.util.spec_from_file_location("kp_server_totp", os.path.join(APP, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok:
        fails.append(name)
alerts = []
srv.alert = lambda title, message, priority=None, chat_id=None, tags=None: alerts.append((title, message, tags)) or True
def code_at(secret, t):   # this test's own TOTP, so the server's is checked against something independent
    h = hmac.new(secret, struct.pack(">Q", int(t // 30)), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)
def secret_of(grouped):
    s = grouped.replace(" ", "")
    return base64.b32decode(s + "=" * (-len(s) % 8))

# 1. RFC 6238's test values (SHA-1, its 20-byte key), cut to 6 digits
rfc = b"12345678901234567890"
want = {59: "287082", 1111111109: "081804", 1111111111: "050471", 1234567890: "005924", 2000000000: "279037", 20000000000: "353130"}
got = {t: srv.totp_code(rfc, t // 30) for t in want}
check("RFC 6238's test codes", got == want, got)
check("a setup key reads the same with spaces and small letters", srv._b32_secret("gezd gnbv gy3t qojq gezd gnbv gy3t qojq") == rfc)

# 2. nothing set up: codes mean nothing
check("not set up: no authenticator", srv.totp_enabled() is False and srv.check_totp("123456") is None)
check("...and the Mac's status says so", srv.mac_status()["authenticator"] is False)

# 3. setting up: a setup key, then a code from the app to confirm it
b = srv.totp_begin()
check("setup gives a 32-letter key in groups of 4, for Kiro Phone", len(b["secret"].split()) == 8 and all(len(g) == 4 for g in b["secret"].split())
      and b["account"] == "Kiro Phone" and b["replaces"] is False, b)
check("...and saves nothing until it's confirmed", not os.path.exists(os.environ["KIRO_PHONE_TOTP"]) and srv.totp_enabled() is False)
S = secret_of(b["secret"])
r = srv.totp_confirm("abc")
check("a confirming code that isn't 6 digits", r["ok"] is False and r["again"] is True and "6 digits" in r["error"], r)
wrong = "%06d" % ((int(code_at(S, time.time())) + 1) % 1000000)
r = srv.totp_confirm(wrong)
check("a confirming code that doesn't match: try again", r["ok"] is False and r["again"] is True and "doesn't match" in r["error"], r)
now = time.time()
first = code_at(S, now)
r = srv.totp_confirm(first)
check("the app's code confirms it", r["ok"] is True and srv.totp_enabled() is True, r)
mode = stat.S_IMODE(os.stat(os.environ["KIRO_PHONE_TOTP"]).st_mode)
text = open(os.environ["KIRO_PHONE_TOTP"]).read()
check("...saved for this user only, as one line", mode == 0o600 and text.count("\n") == 1 and srv._b32_secret(text) == S, (oct(mode), text.count("\n")))
check("...and the Mac's status says it's set up", srv.mac_status()["authenticator"] is True)

# 4. signing in with codes
check("the code that confirmed it can't sign in", srv.check_totp(first, now)[0] == "wrong")
nxt = now + 30
check("the next code signs in", srv.check_totp(code_at(S, nxt), nxt) == ("ok",))
check("...once", srv.check_totp(code_at(S, nxt), nxt)[0] == "wrong")
check("...and an earlier one no longer does", srv.check_totp(code_at(S, now), nxt)[0] == "wrong")
check("a code sign-in alerts the phone, naming the way to stop it", any(m.startswith("Signed in with an authenticator code.")
      and "approvals authenticator off" in m and tags == ["key"] for _, m, tags in alerts), alerts)
t2 = nxt + 300
check("the phone's clock 30 s ahead: still fine", srv.check_totp(code_at(S, t2 + 30), t2) == ("ok",))
t3 = t2 + 300
check("...30 s behind: still fine", srv.check_totp(code_at(S, t3 - 30), t3) == ("ok",))
t4 = t3 + 300
check("...60 s out: not", srv.check_totp(code_at(S, t4 + 60), t4)[0] == "wrong" and srv.check_totp(code_at(S, t4 - 60), t4)[0] == "wrong")
srv._TOTP["fails"] = 0

# 5. wrong codes: 5 in a row pause codes, the right one included; the access key isn't touched
t5 = t4 + 300
del alerts[:]
bad = "%06d" % ((int(code_at(S, t5)) + 7) % 1000000)
res = [srv.check_totp(bad, t5) for _ in range(5)]
check("wrong codes count down, then codes pause", res[:4] == [("wrong", 4), ("wrong", 3), ("wrong", 2), ("wrong", 1)]
      and res[4][0] == "paused" and abs(res[4][1] - (t5 + 900)) < 1, res)
check("...with one alert", [m for _, m, _ in alerts] == ["5 wrong authenticator codes in a row. Code sign-in is paused for 15 minutes."]
      and alerts[0][2] == ["warning"], alerts)
check("while paused, even the right code doesn't sign in", srv.check_totp(code_at(S, t5 + 60), t5 + 60)[0] == "paused")
check("...and it doesn't count as a try", srv._TOTP["fails"] == 0)
t6 = t5 + 901
check("after the pause the right code signs in", srv.check_totp(code_at(S, t6), t6) == ("ok",))
t7 = t6 + 300
[srv.check_totp(bad, t7) for _ in range(2)]
srv.check_totp(code_at(S, t7), t7)
check("a sign-in clears the count", srv.check_totp(bad, t7 + 1) == ("wrong", 4))
srv._TOTP["fails"] = 0

# 6. setting up again replaces the old one, only once the new one is confirmed
b2 = srv.totp_begin()
S2 = secret_of(b2["secret"])
t8 = t7 + 300
check("setting up again says it replaces the one there", b2["replaces"] is True and S2 != S)
check("...and the old one keeps working until it's confirmed", srv.check_totp(code_at(S, t8), t8) == ("ok",))
check("...confirmed", srv.totp_confirm(code_at(S2, time.time()))["ok"] is True)
t9 = time.time() + 31
check("...now only the new one signs in", srv.check_totp(code_at(S, t9), t9)[0] == "wrong" and srv.check_totp(code_at(S2, t9), t9) == ("ok",))
srv._TOTP["fails"] = 0
srv.totp_begin()
srv._TOTP["pending"]["at"] -= srv.TOTP_SETUP_TTL + 1
r = srv.totp_confirm("123456")
check("a setup key not confirmed within 10 minutes lapses", r["ok"] is False and r["again"] is False and "lapsed" in r["error"], r)

# 7. off
r = srv.totp_off()
check("off removes it: codes mean nothing again", srv.totp_enabled() is False and srv.check_totp(code_at(S2, time.time())) is None
      and "removed" in r["message"], r)
check("...and off again changes nothing", "Nothing to change" in srv.totp_off()["message"])

# 8. the access key now lasts a week
check("an access key lasts a week", srv.ACCESS_KEY_TTL == 7 * 86400, srv.ACCESS_KEY_TTL)
k = srv.generate_access_key()
check("...from when it's made", abs(k["expires"] - time.time() - 7 * 86400) < 5, k["expires"] - time.time())
check("the status counts days, then hours", srv._hours_label(7 * 86400) == "7 days left" and srv._hours_label(47 * 3600) == "47h left"
      and srv._hours_label(2 * 86400) == "2 days left", (srv._hours_label(7 * 86400), srv._hours_label(47 * 3600)))

print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
