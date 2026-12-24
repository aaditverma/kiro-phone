#!/usr/bin/env python3
"""Per-workspace approvals: enable from the Mac for a time, phone switch per
workspace, gate decisions per workspace, arming, lapse, Disconnect, crash
recovery, keep-awake, the hook timeout and the memory-tool fix. Runs entirely
in a temp folder (fake chats, fake rules folders, fake caffeinate). Never
touches the real permissions files, sessions, keys or the server on 8787."""
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.dont_write_bytecode = True   # importing server.py below mustn't leave __pycache__ behind
HOME = os.path.expanduser("~")
# the app folder this tests/ folder sits in (KP_APP overrides)
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = "8797"
ALLOW_ALL = "rules:\n  - capability: all\n    effect: allow\n"
ORIGINAL = "rules:\n  - capability: shell\n    effect: ask\n"
MAIN_ORIGINAL = "rules:\n  - capability: shell\n    match:\n      - \"echo *\"\n    effect: allow\n"
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read

fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-ws-"))
_tok = os.path.join(tmp, "token")
open(_tok, "w").write(TOKEN + "\n")
os.environ["KIRO_PHONE_TOKEN_FILE"] = _tok   # the test server, the gate and the scripts use it
ws_root = os.path.join(tmp, "workspaces")
ALPHA = os.path.join(ws_root, "alpha")
BETA = os.path.join(ALPHA, "beta")          # nested inside alpha, a workspace of its own
DELTA = os.path.join(ws_root, "delta")      # has no rules folder yet
MAIN = os.path.join(ws_root, "main")        # the main workspace, named in local.json
for d in (ALPHA, BETA, DELTA, MAIN):
    os.makedirs(d)
perm = os.path.join(tmp, "permissions.yaml")       # stands in for the main workspace's rules
open(perm, "w").write(MAIN_ORIGINAL)
local = os.path.join(tmp, "local.json")           # the server reads it from beside KIRO_PHONE_PERM
with open(local, "w") as f:
    json.dump({"main_workspace": MAIN}, f)
wsroots = os.path.join(tmp, "workspace-roots")
sessions = os.path.join(tmp, "sessions")
flag = os.path.join(tmp, "approvals.on")
mackey = os.path.join(tmp, "mac-key")
enabled_file = os.path.join(tmp, "enabled.json")
caf_log = os.path.join(tmp, "caffeinate.log")
fake_caf = os.path.join(tmp, "fake-caffeinate")
open(fake_caf, "w").write("#!/usr/bin/env python3\nimport sys, time\n"
                          "open(%r, 'a').write(' '.join(sys.argv[1:]) + '\\n')\ntime.sleep(600)\n" % caf_log)
os.chmod(fake_caf, 0o755)


def rules_path(path):
    return os.path.join(wsroots, hashlib.sha256(path.encode()).hexdigest()[:16], "permissions.yaml")


for p in (ALPHA, BETA):
    os.makedirs(os.path.dirname(rules_path(p)))
    open(rules_path(p), "w").write(ORIGINAL)

SID = {}
for i, (name, path) in enumerate([("alpha", ALPHA), ("beta", BETA), ("delta", DELTA), ("main", MAIN)]):
    sid = "sess_%08d-0000-4000-8000-%012d" % (i + 1, i + 1)
    SID[name] = sid
    d = os.path.join(sessions, "h%d" % i, sid)
    os.makedirs(d)
    json.dump({"id": sid, "title": "chat in " + name, "workspacePaths": [path], "status": "idle"},
              open(os.path.join(d, "session.json"), "w"))
    open(os.path.join(d, "messages.jsonl"), "w").write(
        json.dumps({"timestamp": "2026-12-05T10:00:00Z", "payload": {"type": "user", "content": "hi"}}) + "\n")

env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_FLAG=flag, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP,
           KIRO_PHONE_WSROOTS=wsroots, KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_MACKEY=mackey,
           KIRO_PHONE_ENABLED=enabled_file, KIRO_PHONE_CAFFEINATE=fake_caf,
           KIRO_PHONE_EXPIRY_CHECK="1", KIRO_PHONE_PORT=PORT)


def start_server():
    srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(80):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=2)
            return srv
        except Exception:
            time.sleep(0.1)
    return srv


def req(method, path, body=None, auth="token"):
    h = {"Content-Type": "application/json"}
    if auth == "token":
        h["Authorization"] = "Bearer " + TOKEN
    elif auth == "mac":
        h["Authorization"] = "Bearer " + open(mackey).read().strip()
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {}


def projects():
    return {p["name"]: p for p in req("GET", "/api/projects")[1]["projects"]}


def state():
    return req("GET", "/api/state")[1]


def cli(*args, cwd=None):
    r = subprocess.run([sys.executable, os.path.join(APP, "approvals")] + list(args), cwd=cwd or tmp,
                       env=env, capture_output=True, text=True, timeout=30)
    return r.returncode, (r.stdout + r.stderr).strip()


def gate(payload):
    e = os.environ.copy()
    e["KIRO_PHONE_PORT"] = PORT
    e["KIRO_PHONE_ROOT"] = APP
    p = subprocess.Popen([sys.executable, "gate.py"], cwd=APP, env=e, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    p.stdin.write(json.dumps(payload))
    p.stdin.close()
    return p


def shell(sid=None, cwd=None, cmd="echo hi", tool="execute_bash"):
    pl = {"tool_name": tool, "tool_input": {"command": cmd}}
    if sid:
        pl["session_id"] = sid
    if cwd is not None:
        pl["cwd"] = cwd
    return gate(pl)


def wait_pending(n=1):
    for _ in range(60):
        pend = state()["pending"]
        if len(pend) >= n:
            return pend
        time.sleep(0.1)
    return state()["pending"]


def finish(p):
    out = p.stdout.read()
    rc = p.wait(timeout=20)
    return rc, out


def caf_running():
    out = subprocess.run(["pgrep", "-f", fake_caf], capture_output=True, text=True).stdout.split()
    return len(out) > 0


def phone(project_key, on):
    return req("POST", "/api/approvals", {"project": project_key, "on": on})[1]


ASK = '"permissionDecision": "ask"'
srv = start_server()
try:
    # --- the hook settings Kiro reads ---
    spec = importlib.util.spec_from_file_location("kp_server_under_test", os.path.join(APP, "server.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    hook = mod.HOOK_JSON["hooks"][0]
    gate_src = open(os.path.join(APP, "gate.py")).read()
    check("hook timeout is on the hook entry (Kiro ignores it inside action)",
          hook.get("timeout") == 11400 and "timeout" not in hook["action"], hook)
    m = re.search(r"^WAIT_LIMIT = (.+?)\s*(#|$)", gate_src, re.M)
    gate_limit = eval(m.group(1), {}) if m else 0   # e.g. 3 * 3600 + 120
    check("in order: the phone's 3 minutes < the longest away wait (3 h) < the gate's request < Kiro's hook limit",
          mod.HOOK_TIMEOUT == 180 and mod.AWAY_MAX == 10800 and mod.HOOK_TIMEOUT < mod.AWAY_MAX < gate_limit < hook["timeout"]
          and "timeout=WAIT_LIMIT" in gate_src, (mod.HOOK_TIMEOUT, mod.AWAY_MAX, gate_limit, hook["timeout"]))

    P = projects()
    check("server up, workspaces discovered", {"alpha", "beta", "delta", "main"} <= set(P), sorted(P))
    KA, KB, KD, KM = P["alpha"]["key"], P["beta"]["key"], P["delta"]["key"], P["main"]["key"]
    check("main enabled with no expiry", P["main"]["approvable"] and P["main"]["left"] == "no expiry"
          and P["main"]["until"] is None, P["main"])
    check("others start view only", not any(P[n]["approvable"] for n in ("alpha", "beta", "delta")))
    check("mac key file is owner-only", oct(os.stat(mackey).st_mode & 0o777) == "0o600", oct(os.stat(mackey).st_mode))
    check("a page from before this version can't switch anything (asks to reload)",
          req("POST", "/api/approvals", {"on": True})[0] == 400 and not state()["on"])

    # --- only the Mac key can enable; the phone's token can't ---
    check("phone token can't read /mac/status", req("POST", "/mac/status", {}, auth="token")[0] == 403)
    check("no key can't enable", req("POST", "/mac/enable", {"target": "alpha"}, auth=None)[0] == 403)
    check("phone token can't enable", req("POST", "/mac/enable", {"target": "alpha"}, auth="token")[0] == 403)
    r = phone(KA, True)
    check("phone can't switch on a workspace that isn't enabled", r["on"] is False, r)
    check("...its rules untouched, no flag file", open(rules_path(ALPHA)).read() == ORIGINAL and not os.path.exists(flag))

    # --- the approvals script ---
    rc, out = cli()
    check("approvals with no arguments prints help", rc == 0 and "approvals enable" in out, out)
    rc, out = cli("enable", "alpha")
    check("approvals enable alpha", rc == 0 and out.startswith("alpha is enabled until")
          and "still off" in out, out)
    P = projects()
    check("alpha now enabled, 7 days left", P["alpha"]["approvable"] and P["alpha"]["left"] == "7 days left"
          and P["alpha"]["until"], P["alpha"])
    pc = req("GET", "/api/chats?project=" + urllib.request.quote(KA))[1]["project"]
    check("alpha's chat list says enabled, 7 days left", pc["approvable"] is True and pc["left"] == "7 days left", pc)
    check("enabled.json written", KA in json.load(open(enabled_file))["workspaces"])
    rc, out = cli("enable", cwd=BETA)
    check("enable with no name uses the folder's own (nested) workspace", rc == 0 and out.startswith("beta is enabled"), out)
    rc, out = cli("disable", BETA)
    check("disable by path", rc == 0 and "beta can no longer ask" in out, out)
    rc, out = cli("enable", "nosuch")
    check("unknown name explains", rc != 0 and 'No workspace called "nosuch"' in out and "alpha" in out, out)
    rc, out = cli("enable", "main")
    check("main is always enabled", rc == 0 and "always enabled" in out, out)
    rc, out = cli("disable", "main")
    check("main can't be disabled", rc != 0 and "always enabled" in out, out)
    rc, out = cli("enable", "alpha", "--days", "45")
    check("--days above the limit refused", rc != 0 and "at most 30" in out, out)
    rc, out = cli("status")
    check("status lists main and alpha", rc == 0 and "main" in out and "enabled, no expiry" in out
          and "alpha" in out and "7 days left" in out and "approvals off" in out, out)
    rc, out = cli("link")
    check("link prints this network's phone address with the token",
          rc == 0 and ("?token=" + TOKEN) in out and (":" + PORT + "/") in out)   # never printed

    # --- alpha on from the phone: arms first, allow-everything once its own chat's command arrives ---
    r = phone(KA, True)
    st = state()
    check("phone switches alpha on", r["on"] is True and KA in st["on"] and KA in st["arming"], (r, st))
    check("...arming: rules not yet allow-everything", open(rules_path(ALPHA)).read() == ORIGINAL)
    check("...flag file written", os.path.exists(flag) and KA in json.load(open(flag))["on"])
    check("drawer shows alpha arming", projects()["alpha"]["arming"] is True)
    def caf_log_text():   # the fake caffeinate writes its args then sleeps; give it a moment under load
        for _ in range(40):
            try:
                t = open(caf_log).read()
                if t.strip():
                    return t
            except OSError:
                pass
            time.sleep(0.1)
        return ""
    for _ in range(40):
        if caf_running():
            break
        time.sleep(0.1)
    check("keep-awake started while approvals are on", caf_running())
    check("...as caffeinate -i -w <server pid>", ("-i -w %d" % srv.pid) in caf_log_text(), caf_log_text())

    p = shell(SID["beta"], ALPHA)
    pend = wait_pending()
    check("another workspace's chat working in alpha's folder: goes to the phone",
          len(pend) == 1 and pend[0]["project"] == KA and pend[0]["chatTitle"] == "chat in beta", pend)
    check("...but doesn't arm alpha", open(rules_path(ALPHA)).read() == ORIGINAL and KA in state()["arming"])
    if pend:
        req("POST", "/api/decide", {"id": pend[0]["id"], "decision": "allow"})
    rc, _ = finish(p)
    check("...allow -> exits 0", rc == 0, rc)

    p = shell(SID["alpha"], ALPHA, "git push")
    pend = wait_pending()
    check("alpha's own command waits for the phone", len(pend) == 1 and pend[0]["project"] == KA
          and pend[0]["chatTitle"] == "chat in alpha", pend)
    check("...and now alpha's rules are allow-everything", open(rules_path(ALPHA)).read() == ALLOW_ALL)
    check("...backup holds its real rules", open(rules_path(ALPHA) + ".kpbak").read() == ORIGINAL)
    check("...arming over", KA not in state()["arming"] and KA in state()["on"])
    check("...beta's and main's rules untouched", open(rules_path(BETA)).read() == ORIGINAL
          and open(perm).read() == MAIN_ORIGINAL)
    check("drawer shows alpha needs you", projects()["alpha"]["needs"] == 1)
    if pend:
        req("POST", "/api/decide", {"id": pend[0]["id"], "decision": "allow"})
    rc, _ = finish(p)
    check("allow -> gate exits 0", rc == 0, rc)

    # fix 2: the memory tool passes straight through, even in a workspace that's on
    p = gate({"tool_name": "memory", "tool_input": {"command": "add", "title": "x"},
              "session_id": SID["alpha"], "cwd": ALPHA})
    rc, out = finish(p)
    check("memory tool in a workspace that's on: passes, nothing queued",
          rc == 0 and out.strip() == "" and not state()["pending"], (rc, out))
    p = shell(SID["alpha"], ALPHA, "npm run dev", tool="control_bash_process")
    pend = wait_pending()
    check("any other tool with a command still goes to the phone", len(pend) == 1, pend)
    if pend:
        req("POST", "/api/decide", {"id": pend[0]["id"], "decision": "deny"})
    rc, _ = finish(p)
    check("...deny -> exits 2", rc == 2, rc)

    # nested workspace that's off: its commands pass straight through
    p = shell(SID["beta"], BETA)
    rc, out = finish(p)
    check("beta chat (off) -> pass, nothing queued", rc == 0 and not state()["pending"] and ASK not in out, (rc, out))
    p = shell(None, os.path.join(BETA, "src"))
    rc, out = finish(p)
    check("unknown chat in a folder of beta (off) -> pass", rc == 0 and ASK not in out, (rc, out))
    p = shell(None, os.path.join(ALPHA, "docs"))
    pend = wait_pending()
    check("unknown chat in a folder of alpha (on) -> phone", len(pend) == 1 and pend[0]["project"] == KA, pend)
    if pend:
        req("POST", "/api/decide", {"id": pend[0]["id"], "decision": "deny"})
    rc, _ = finish(p)
    check("deny -> gate exits 2", rc == 2, rc)
    p = shell(None, None)
    rc, out = finish(p)
    check("no chat and no folder -> laptop asks", rc == 0 and ASK in out, (rc, out))
    p = shell(SID["delta"], DELTA)
    rc, out = finish(p)
    check("delta chat (not enabled) -> pass", rc == 0 and ASK not in out, (rc, out))

    # switching alpha off with a command waiting hands it to the laptop
    p = shell(SID["alpha"], ALPHA)
    pend = wait_pending()
    phone(KA, False)
    rc, out = finish(p)
    check("off while waiting -> laptop asks", rc == 0 and ASK in out, (rc, out))
    check("alpha's real rules restored", open(rules_path(ALPHA)).read() == ORIGINAL
          and not os.path.exists(rules_path(ALPHA) + ".kpbak"))
    check("flag stays through the grace window once nothing is on, naming nothing (engine test: it goes after)",
          os.path.exists(flag) and json.load(open(flag)).get("on") == [], os.path.exists(flag) and open(flag).read())
    time.sleep(0.4)
    check("keep-awake still running once nothing is on (it runs as long as the server)", caf_running())
    p = shell(SID["alpha"], ALPHA)
    rc, out = finish(p)
    check("a command just after switching off -> laptop asks", rc == 0 and ASK in out, (rc, out))

    # the main workspace: allow-everything straight away
    phone(KM, True)
    check("main on -> allow-everything at once", open(perm).read() == ALLOW_ALL and KM not in state()["arming"])
    p = shell(SID["main"], MAIN)
    pend = wait_pending()
    check("main command waits for the phone", len(pend) == 1 and pend[0]["project"] == KM, pend)
    if pend:
        req("POST", "/api/decide", {"id": pend[0]["id"], "decision": "allow"})
    rc, _ = finish(p)
    check("main allow -> exits 0", rc == 0, rc)
    p = shell(SID["alpha"], ALPHA)
    rc, out = finish(p)
    check("alpha (off) while main on -> laptop asks during the 15 s grace", ASK in out, out)
    phone(KM, False)
    check("main off -> its rules restored", open(perm).read() == MAIN_ORIGINAL)

    # a workspace with no rules folder yet
    cli("enable", "delta")
    phone(KD, True)
    check("delta arming, no folder made yet", not os.path.exists(os.path.dirname(rules_path(DELTA))))
    p = shell(SID["delta"], DELTA)
    pend = wait_pending()
    check("delta's command arms it: folder + allow-everything created",
          os.path.exists(rules_path(DELTA)) and open(rules_path(DELTA)).read() == ALLOW_ALL)
    if pend:
        req("POST", "/api/decide", {"id": pend[0]["id"], "decision": "allow"})
    finish(p)
    phone(KD, False)
    check("delta off -> the file and folder it made are removed", not os.path.exists(os.path.dirname(rules_path(DELTA))))

    # disable from the Mac while on
    phone(KA, True)
    p = shell(SID["alpha"], ALPHA)
    pend = wait_pending()
    rc, out = cli("disable", "alpha")
    rc2, out2 = finish(p)
    check("disable while on -> off, rules back, waiting command to the laptop",
          rc == 0 and "they're off now" in out and open(rules_path(ALPHA)).read() == ORIGINAL
          and ASK in out2, (out, out2))
    r = phone(KA, True)
    check("after disable the phone can't switch it on", r["on"] is False)

    # the week lapses (here: about 9 seconds)
    cli("enable", "alpha", "--days", "0.0001")
    phone(KA, True)
    p = shell(SID["alpha"], ALPHA)
    pend = wait_pending()
    check("short enable: armed and allow-everything", open(rules_path(ALPHA)).read() == ALLOW_ALL)
    lapsed = False
    for _ in range(200):
        if not projects()["alpha"]["approvable"]:
            lapsed = True
            break
        time.sleep(0.1)
    check("the enable lapses on its own", lapsed)
    rc2, out2 = finish(p)
    check("...approvals off, real rules back, waiting command to the laptop",
          KA not in state()["on"] and open(rules_path(ALPHA)).read() == ORIGINAL and ASK in out2, (state(), out2))
    check("...and gone from enabled.json", KA not in json.load(open(enabled_file))["workspaces"])

    # Disconnect logs out (off-network the phone drops back to the key screen).
    # It leaves approvals exactly as they are, so logging back in resumes them.
    cli("enable", "alpha")
    phone(KM, True)
    phone(KA, True)
    p = shell(SID["alpha"], ALPHA)
    pend = wait_pending()
    if pend:
        req("POST", "/api/decide", {"id": pend[0]["id"], "decision": "allow"})
    finish(p)
    _, dc = req("POST", "/api/disconnect", {})
    st = state()
    check("Disconnect: logs out, approvals left untouched",
          dc.get("loggedOut") is True and KM in st["on"] and KA in st["on"], (dc, st))
    check("Disconnect: a logout does not restore rules files",
          open(perm).read() == ALLOW_ALL and open(rules_path(ALPHA)).read() == ALLOW_ALL
          and os.path.exists(flag), None)

    # crash with two workspaces on: the next start restores both and keeps the enable
    phone(KM, True)
    phone(KA, True)
    p = shell(SID["alpha"], ALPHA)
    pend = wait_pending()
    if pend:
        req("POST", "/api/decide", {"id": pend[0]["id"], "decision": "allow"})
    finish(p)
    srv.send_signal(signal.SIGKILL)
    srv.wait(timeout=5)
    check("after a hard crash both are still allow-everything",
          open(perm).read() == ALLOW_ALL and open(rules_path(ALPHA)).read() == ALLOW_ALL)
    srv = start_server()
    P = projects()
    check("restart restores every rules file", open(perm).read() == MAIN_ORIGINAL
          and open(rules_path(ALPHA)).read() == ORIGINAL
          and not os.path.exists(perm + ".kpbak") and not os.path.exists(rules_path(ALPHA) + ".kpbak"))
    check("restart clears the flag and starts with everything off", not os.path.exists(flag) and not state()["on"])
    check("the enable survives the restart", P["alpha"]["approvable"] and P["alpha"]["left"] == "7 days left", P["alpha"])

    # a broken local.json: no main workspace, so the old main is view only (never more access)
    srv.terminate()
    srv.wait(timeout=5)
    with open(local, "w") as f:
        f.write("{ not json")
    srv = start_server()
    P = projects()
    check("broken local.json: the main workspace is view only", not P["main"]["approvable"], P["main"])
    r = phone(KM, True)
    check("...and the phone can't switch it on", r["on"] is False and open(perm).read() == MAIN_ORIGINAL, r)
    rc, out = cli("status")
    check("...status no longer lists anything with no expiry", rc == 0 and "no expiry" not in out, out)
    rc, out = cli("enable", "main")
    check("...it can be enabled like any other workspace", rc == 0 and out.startswith("main is enabled until"), out)
    # a web proxy that doesn't exempt 127.0.0.1 must not make the script say the server isn't running
    penv = dict(env, http_proxy="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9", all_proxy="http://127.0.0.1:9")
    for k in ("no_proxy", "NO_PROXY"):
        penv.pop(k, None)
    r = subprocess.run([sys.executable, os.path.join(APP, "approvals"), "status"], cwd=tmp, env=penv,
                       capture_output=True, text=True, timeout=30)
    check("`approvals status` still reaches the server with a web proxy set", r.returncode == 0 and "main" in r.stdout, r.stdout + r.stderr)

    # the page
    with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%s/" % PORT,
                                headers={"Authorization": "Bearer " + TOKEN}), timeout=5) as r:
        page = r.read().decode()
    # how to enable a workspace: in the side menu until 24 Dec, on the Settings screen since
    with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%s/app.js" % PORT,
                                headers={"Authorization": "Bearer " + TOKEN}), timeout=5) as r:
        js = r.read().decode()
    check("Settings explains how to enable (moved from the side menu)", "approvals enable <name>" in js and "Enable a workspace" not in page)

    # enabled.json or prompting.json holding valid JSON in another shape: the server still starts,
    # with nothing enabled (it used to stop at start-up, leaving the phone with no server at all)
    prompt_file = os.path.join(tmp, "prompting.json")   # a test server keeps it beside the rules file
    for label, body in (("a list", "[1]"), ("a string", '"x"'), ("workspaces as a list", '{"workspaces": [1]}'),
                        ("a workspace that is a number", '{"workspaces": {"k": 5}}')):
        srv.terminate()
        srv.wait(timeout=5)
        for fname in (enabled_file, prompt_file):
            with open(fname, "w") as f:
                f.write(body)
        srv = start_server()
        try:
            up = urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=2).status == 200
        except Exception:
            up = False
        check("the server starts with enabled.json and prompting.json holding " + label, up and srv.poll() is None)
        if up:
            P = projects()
            check("...and nothing is enabled", not any(p["approvable"] or p["promptable"] for p in P.values()), P)
finally:
    try:
        srv.terminate()
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    subprocess.run(["pkill", "-f", fake_caf], capture_output=True)
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
