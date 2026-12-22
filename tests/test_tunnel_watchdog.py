#!/usr/bin/env python3
"""Staying reachable while you're away. A throwaway server with a fake caffeinate, a
fake tunnel status page, a made-up cloudflared log and a fake restart command: nothing
real is touched. Checks: the Mac is kept awake from the start with every approval off,
and again if the keep-awake stops; a tunnel that only lost its connection (a power cut)
is left alone; one Cloudflare has forgotten ("Tunnel not found") is restarted once that
has lasted a minute with the Mac awake the whole time, once, not again within the gap; a
refusal from before the restart doesn't count; and a Mac asleep with its lid closed,
which wakes for a few seconds at a time, never has its tunnel restarted."""
import http.server
import importlib.util
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = "8814"
TOKEN = secrets.token_hex(24)   # this test's own sign-in token; the real one is never read
GAP = 3.0                       # seconds between restarts here (10 minutes for real)
EDGE = "203.0.113.7"            # a documentation address standing in for Cloudflare's
fails = []
READY = [200]                   # what the fake status page's /ready answers


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


class FakeStatus(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        code = READY[0] if self.path == "/ready" else 404
        body = json.dumps({"status": code, "readyConnections": 4 if code == 200 else 0}).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-watchdog-"))
tok = os.path.join(tmp, "token")
open(tok, "w").write(TOKEN + "\n")
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
PROJECT = os.path.join(tmp, "main-project")
os.makedirs(PROJECT)
json.dump({"main_workspace": PROJECT}, open(os.path.join(tmp, "local.json"), "w"))
sessions = os.path.join(tmp, "sessions")
os.makedirs(sessions)
LOG = os.path.join(tmp, "tunnel.log")
MARK = os.path.join(tmp, "restarts")
fake_restart = os.path.join(tmp, "fake-restart")
open(fake_restart, "w").write("#!/usr/bin/env python3\nopen(%r, 'a').write('restart\\n')\n" % MARK)
os.chmod(fake_restart, 0o755)
caf_log = os.path.join(tmp, "caffeinate.log")
fake_caf = os.path.join(tmp, "fake-caffeinate")
open(fake_caf, "w").write("#!/usr/bin/env python3\nimport sys, time\n"
                          "open(%r, 'a').write(' '.join(sys.argv[1:]) + '\\n')\ntime.sleep(600)\n" % caf_log)
os.chmod(fake_caf, 0o755)
NOSLEEP = os.path.join(tmp, "sleep-off")   # while this file exists, the fake pmset says sleep is switched off
fake_pmset = os.path.join(tmp, "fake-pmset")
open(fake_pmset, "w").write("#!/usr/bin/env python3\nimport os\nprint('System-wide power settings:')\n"
                            "print(' SleepDisabled\\t\\t' + ('1' if os.path.exists(%r) else '0'))\n" % NOSLEEP)
os.chmod(fake_pmset, 0o755)
LID = os.path.join(tmp, "lid-closed")   # while this file exists, the fake lid reads closed
fake_lid = os.path.join(tmp, "fake-ioreg")
open(fake_lid, "w").write("#!/usr/bin/env python3\nimport os\n"
                          "print('\"AppleClamshellState\" = ' + ('Yes' if os.path.exists(%r) else 'No'))\n" % LID)
os.chmod(fake_lid, 0o755)
CLOCK = [time.time()]


def log(*lines):
    """Lines in cloudflared's own format, a second apart, after the ones already there."""
    with open(LOG, "a") as f:
        for ln in lines:
            CLOCK[0] += 1
            f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(CLOCK[0])) + " " + ln + "\n")


def restarts():
    try:
        return open(MARK).read().count("restart")
    except OSError:
        return 0


def caf_pids():
    out = subprocess.run(["pgrep", "-f", fake_caf], capture_output=True, text=True).stdout.split()
    return [int(p) for p in out]


def healthy():
    try:
        urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=2)
        return True
    except Exception:
        return False


def wait_for(pred, secs):
    end = time.time() + secs
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.1)
    return pred()


def stays(pred, secs):
    """pred holds the whole time."""
    end = time.time() + secs
    while time.time() < end:
        if not pred():
            return False
        time.sleep(0.1)
    return True


NEW_RUN = "INF Requesting new quick Tunnel on trycloudflare.com..."
REG = "INF Registered tunnel connection connIndex=%d connection=x event=0 ip=" + EDGE + " location=bom10 protocol=quic"
GONE = 'ERR Register tunnel error from server side error="Unauthorized: Tunnel not found" connIndex=0 event=0 ip=' + EDGE
log(NEW_RUN, *[REG % i for i in range(4)])

status = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeStatus)
threading.Thread(target=status.serve_forever, daemon=True).start()
env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_TOKEN_FILE=tok,
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"), KIRO_PHONE_PORT=PORT,
           KIRO_PHONE_CAFFEINATE=fake_caf, KIRO_PHONE_EXPIRY_CHECK="0.5",
           KIRO_PHONE_TUNNEL_STATUS="http://127.0.0.1:%d" % status.server_address[1],
           KIRO_PHONE_TUNNEL_POLL="0.2", KIRO_PHONE_TUNNEL_WAIT="0",
           KIRO_PHONE_TUNNEL_LOG=LOG, KIRO_PHONE_TUNNEL_RESTART=fake_restart,
           KIRO_PHONE_TUNNEL_RESTART_GAP=str(GAP), KIRO_PHONE_TUNNEL_FORGOTTEN_FOR="0.6",
           KIRO_PHONE_TUNNEL_LID=fake_lid, KIRO_PHONE_TUNNEL_SLEEP=fake_pmset)
srv = None
try:
    # --- the watchdog's timing rule on its own: made-up times, its real settings (a look every
    # 15 s, a minute forgotten), and a copy of the server code that touches nothing real ---
    os.environ.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_TOKEN_FILE=tok)
    spec = importlib.util.spec_from_file_location("kp_server_watchdog", os.path.join(APP, "server.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    due = getattr(mod, "_watchdog_due", None)
    check("the watchdog's timing rule is there", due is not None)
    if due:
        def run(steps):
            mod.TUNNEL.update(checked=0.0, checked_awake=0.0, bad_since=0.0)
            return [due(bad, t, a) for t, a, bad in steps]
        T0, U0 = 1800000000.0, 5000.0   # the time of day, and a clock that stops while the Mac sleeps
        r = run([(T0 + 15 * i, U0 + 15 * i, True) for i in range(5)])
        check("forgotten for a minute with the Mac awake (a look every 15 s): restart", r == [False] * 4 + [True], r)
        # lid closed: the Mac wakes for about 12 s and sleeps for 27 s, again and again, so with a
        # look every 15 s of awake time, a sleep falls between every two looks
        r = run([(T0 + 42 * i, U0 + 15 * i, True) for i in range(40)])
        check("lid closed, short wakes between short sleeps: never", not any(r), r)
        r = run([(T0 + 900 * k + 15 * i, U0 + 30 * k + 15 * i, True) for k in range(8) for i in range(2)])
        check("lid closed, a half-minute wake every 15 min for 2 hours: never", not any(r), r)
        r = run([(T0, U0, True), (T0 + 15, U0 + 15, False)] + [(T0 + 15 * i, U0 + 15 * i, True) for i in range(2, 6)])
        check("connected again in between: the minute starts again", not any(r), r)
        r = run([(T0, U0, True), (T0 + 900, U0 + 15, True)]
                + [(T0 + 900 + 15 * i, U0 + 15 + 15 * i, True) for i in range(1, 5)])
        check("awake for good after a long sleep (the lid opened): restart a minute later",
              r == [False] * 5 + [True], r)

    srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    check("server started", wait_for(healthy, 8))

    # --- the Mac stays awake while the server runs, approvals on or off ---
    check("keep-awake runs from the start, with every approval off", wait_for(lambda: len(caf_pids()) == 1, 5),
          caf_pids())
    def caf_args():   # the fake writes its arguments a moment after it starts
        try:
            return open(caf_log).read()
        except OSError:
            return ""
    check("...as caffeinate -i -w <server pid>", wait_for(lambda: ("-i -w %d" % srv.pid) in caf_args(), 5),
          caf_args())
    old = caf_pids()
    for p in old:
        os.kill(p, 9)
    check("...and starts again if it stops", wait_for(lambda: any(p not in old for p in caf_pids()), 5), caf_pids())

    # --- the tunnel watchdog, in the running server ---
    check("tunnel connected: no restart", stays(lambda: restarts() == 0, 1.5), restarts())
    READY[0] = 503
    log('ERR Failed to dial a quic connection error="failed to dial to edge with quic: timeout: no recent network'
        ' activity" connIndex=0 event=0 addr=' + EDGE + ':7844',
        "INF Retrying connection in up to 2s connIndex=0 event=0 ip=" + EDGE,
        'ERR Serve tunnel error error="write udp4 [::]:53222->' + EDGE + ':7844: sendmsg: network is unreachable"'
        ' connIndex=1 event=0 ip=' + EDGE)
    check("no internet (a power cut): left alone, so it can come back with the same address",
          stays(lambda: restarts() == 0, 1.5), restarts())
    READY[0] = 200
    log(REG % 0)
    check("connection back: no restart", stays(lambda: restarts() == 0, 1.0), restarts())
    log(GONE)
    check("'Tunnel not found' while the status page still has a connection: no restart",
          stays(lambda: restarts() == 0, 1.0), restarts())
    open(LID, "w").close()
    READY[0] = 503
    check("Cloudflare forgot it, but the lid is closed (the Mac sleeps, waking now and then): no restart",
          stays(lambda: restarts() == 0, 2.0), restarts())
    os.remove(LID)
    check("...the lid open again, nothing connected: cloudflared restarted",
          wait_for(lambda: restarts() == 1, 4), restarts())
    check("...once, not again within the gap", stays(lambda: restarts() == 1, GAP - 1.5), restarts())
    log(NEW_RUN)
    time.sleep(GAP)
    check("a refusal from before the restart doesn't count", stays(lambda: restarts() == 1, 1.0), restarts())
    log(GONE)
    check("...a new one after the gap restarts it again", wait_for(lambda: restarts() == 2, 4), restarts())
    # the lid ignore (22 Dec): with sleep switched off, a closed lid doesn't sleep the Mac, so it restarts then too
    log(NEW_RUN)
    time.sleep(GAP)
    open(LID, "w").close()
    open(NOSLEEP, "w").close()
    log(GONE)
    check("lid closed but sleep switched off (pmset disablesleep 1): cloudflared restarted",
          wait_for(lambda: restarts() == 3, 4), restarts())
finally:
    if srv is not None:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
    status.shutdown()
    subprocess.run(["pkill", "-f", fake_caf], capture_output=True)
    shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
