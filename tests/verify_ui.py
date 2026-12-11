#!/usr/bin/env python3
"""Verifies the reskinned UI + per-chat approvals against a temp permissions file.
Routes a command tagged with a REAL chat id from the main workspace and checks it
ties to that chat.
Never touches the real permissions file."""
import glob, json, os, secrets, subprocess, sys, tempfile, time, urllib.request

HOME = os.path.expanduser("~")
# the app folder this tests/ folder sits in (KP_APP overrides)
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
PORT = "8799"
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read
fails = []

def check(name, ok, detail=""):
    print(("ok  " if ok else "FAIL") + "  " + name + (("  -> " + detail) if detail and not ok else ""))
    if not ok: fails.append(name)

def req(path, method="GET", body=None, timeout=15):
    h = {"Authorization": "Bearer " + TOKEN}
    data = json.dumps(body).encode() if body is not None else None
    if data is not None: h["Content-Type"] = "application/json"
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method=method, headers=h)
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", "replace")

# pick a real chat of the main workspace to tag the command with
real_id, real_title = None, None
for sj in glob.glob(os.path.join(SESSIONS, "*", "sess_*", "session.json")):
    try:
        d = json.load(open(sj, encoding="utf-8"))
    except (OSError, ValueError):
        continue
    wp = d.get("workspacePaths") or d.get("rootPaths") or []
    if wp and isinstance(wp[0], str) and os.path.realpath(wp[0]).lower() == MAIN and d.get("title"):
        real_id = d.get("id"); real_title = d.get("title"); break

tmp = tempfile.mkdtemp(prefix="kp-ui-")
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = _tok   # the test server, the gate and the scripts use it
perm = os.path.join(tmp, "permissions.yaml"); open(perm, "w").write("rules:\n  - capability: shell\n    match:\n      - \"echo *\"\n    effect: allow\n")
with open(os.path.join(tmp, "local.json"), "w") as f:   # the server reads it from beside KIRO_PHONE_PERM
    json.dump({"main_workspace": PROJECT}, f)
env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_FLAG=os.path.join(tmp, "flag"), KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="", KIRO_PHONE_PORT=PORT)
srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    up = False
    for _ in range(50):
        try: urllib.request.urlopen(f"http://127.0.0.1:{PORT}/healthz", timeout=2); up = True; break
        except Exception: time.sleep(0.1)
    check("server up", up)
    check("found a real chat in the main workspace to tag", real_id is not None, str(real_id))

    _, body = req("/?token=" + TOKEN)
    for marker in ['id="chips"', 'id="hbtn"', 'id="ctl-sheet"', 'id="hero"', 'id="sheet"', 'id="scrim"',
                   'id="appr-switch"', 'id="conn"', 'id="tucked"']:
        check("page has " + marker, marker in body)
    check("active-btn removed", 'id="active-btn"' not in body)
    check("app.js loads", req("/app.js?token=" + TOKEN)[0] == 200)
    check("app.css loads", req("/app.css?token=" + TOKEN)[0] == 200)

    stj = json.loads(req("/api/state")[1])
    check("state approvals off, no pending", stj["approvals"] is False and stj["pending"] == [])

    # approvals on, route a command tagged with the real chat id
    req("/api/approvals", "POST", {"project": MAIN, "on": True})
    e = os.environ.copy(); e["KIRO_PHONE_PORT"] = PORT; e["KIRO_PHONE_ROOT"] = APP
    g = subprocess.Popen([sys.executable, "gate.py"], cwd=APP, env=e, stdin=subprocess.PIPE, text=True)
    g.stdin.write(json.dumps({"tool_input": {"command": "git push origin feat/dark-mode"}, "cwd": PROJECT, "session_id": real_id})); g.stdin.close()
    pend = []
    for _ in range(50):
        pend = json.loads(req("/api/state")[1])["pending"]
        if pend: break
        time.sleep(0.1)
    check("command reaches /api/state", bool(pend))
    if pend:
        p = pend[0]
        check("pending has id/command/ago/chatId/chatTitle", all(k in p for k in ("id", "command", "ago", "chatId", "chatTitle")))
        check("pending ties to the real chat", p.get("chatId") == real_id, f"{p.get('chatId')} vs {real_id}")
        check("pending carries the chat title", p.get("chatTitle") == real_title, str(p.get("chatTitle")))
        # that chat should now show needs>0 / state waiting in the list
        chats = json.loads(req("/api/chats")[1])["chats"]
        mine = next((c for c in chats if c["id"] == real_id), None)
        check("chat flagged needs you in the list", mine is not None and mine.get("needs", 0) >= 1 and mine["state"] == "waiting",
              str(mine and (mine.get("needs"), mine.get("state"))))
        req("/api/decide", "POST", {"id": p["id"], "decision": "allow"})
    check("gate exits 0 after allow", g.wait(timeout=10) == 0)

    # unknown chat id -> resolves to a generic label, still works
    g2 = subprocess.Popen([sys.executable, "gate.py"], cwd=APP, env=e, stdin=subprocess.PIPE, text=True)
    g2.stdin.write(json.dumps({"tool_input": {"command": "echo x"}, "cwd": PROJECT, "session_id": "sess_does-not-exist"})); g2.stdin.close()
    pid2 = None
    for _ in range(50):
        pp = json.loads(req("/api/state")[1])["pending"]
        if pp: pid2 = pp[0]["id"]; check("unknown id -> chatTitle 'a chat'", pp[0]["chatTitle"] == "a chat"); break
        time.sleep(0.1)
    if pid2: req("/api/decide", "POST", {"id": pid2, "decision": "deny"})
    check("deny -> gate exits 2", g2.wait(timeout=10) == 2)

    req("/api/approvals", "POST", {"project": MAIN, "on": False})
    check("perm restored after off", open(perm).read().startswith("rules:\n  - capability: shell"))
finally:
    srv.terminate()
    try: srv.wait(timeout=5)
    except Exception: srv.kill()
    import shutil; shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
