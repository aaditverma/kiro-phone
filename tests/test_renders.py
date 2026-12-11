#!/usr/bin/env python3
"""A chat's renders on the phone (11 Dec), server side: a message's render links become cards
(the raw kiro-artifact line leaves the text), the chat's list for the picture button (newest
first, one per name), and each file served by its id with a sandboxing header. Refused: an id
no manifest of a visible chat lists, a file outside its chat's folder, kinds the phone can't
show, anything too big, and anyone not signed in. Its own port, token, sessions and artifacts
folders; nothing real is touched."""
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get("KP_RENDERS_PORT", "8851")
TOKEN = secrets.token_hex(24)
fails = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (("  -> " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        fails.append(name)


tmp = os.path.realpath(tempfile.mkdtemp(prefix="kp-renders-"))
open(os.path.join(tmp, "token"), "w").write(TOKEN + "\n")
proj = os.path.join(tmp, "proj")
os.makedirs(proj)
sessions = os.path.join(tmp, "sessions")
arts = os.path.join(tmp, "artifacts")
perm = os.path.join(tmp, "permissions.yaml")
open(perm, "w").write("rules: []\n")
json.dump({"main_workspace": proj}, open(os.path.join(tmp, "local.json"), "w"))


def sid(i):
    return "sess_%08d-0000-4000-8000-%012d" % (i, i)


def uid(i):
    return "%08x-1111-4222-8333-%012x" % (i, i)


NOW = int(time.time() * 1000)
_n = [0]


def row(ptype, **kw):
    _n[0] += 1
    t = time.time() - 600 + _n[0]
    return {"id": "r%d" % _n[0], "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".000Z",
            "payload": dict(type=ptype, **kw)}


def make_chat(i, title, replies):
    d = os.path.join(sessions, "h0", sid(i))
    os.makedirs(d)
    json.dump({"id": sid(i), "title": title, "workspacePaths": [proj], "status": "idle"},
              open(os.path.join(d, "session.json"), "w"))
    with open(os.path.join(d, "messages.jsonl"), "w") as f:
        for r in [row("user", content="draw it"), row("turn_start")]:
            f.write(json.dumps(r) + "\n")
        for reply in replies:
            f.write(json.dumps(row("assistant", operationType="Say", content=reply)) + "\n")
        f.write(json.dumps(row("turn_end", stopReason="end_turn")) + "\n")


def make_folder(chat, suffix, entries):
    """A chat's artifacts folder: entries are (id, title, kind, format, minutes ago, body, path or None)."""
    d = os.path.join(arts, sid(chat) + "-" + suffix)
    os.makedirs(d)
    man = []
    for aid, title, kind, fmt, mins, body, path in entries:
        p = path or os.path.join(d, aid + "." + fmt)
        if body is not None and path is None:
            open(p, "wb").write(body)
        man.append({"id": aid, "sessionId": sid(chat), "title": title, "kind": kind, "format": fmt, "path": p,
                    "sizeBytes": len(body or b""), "createdAt": NOW - mins * 60000})
    json.dump(man, open(os.path.join(d, "manifest.json"), "w"))
    return d


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"><script>alert(1)</script><rect width="40" height="20"/></svg>'
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
MD = "# Plan\n\nSome **words**.\n".encode()
BIG = b"<svg xmlns='http://www.w3.org/2000/svg'>" + b" " * 3000 + b"</svg>"
outside = os.path.join(tmp, "secret.svg")
open(outside, "wb").write(SVG)
P_OLD, P_NEW, DOC, PNG_ID, DUP_OLD, DUP_NEW, OUT, HTML, BIGID, GONE, OTHER = (uid(i) for i in range(1, 12))
make_folder(1, "aaaa1111", [
    (P_OLD, "First drawing", "svg", "svg", 50, SVG, None),
    (P_NEW, "Second drawing", "svg", "svg", 5, SVG, None),
    (DOC, "The plan", "markdown", "md", 20, MD, None),
    (PNG_ID, "A screenshot", "image", "png", 30, PNG, None),
    (DUP_OLD, "Drawn twice", "svg", "svg", 40, SVG, None),
    (DUP_NEW, "Drawn twice", "svg", "svg", 35, SVG, None),
    (OUT, "Outside its folder", "svg", "svg", 10, SVG, outside),
    (HTML, "A web page", "html", "html", 12, b"<p>hi</p>", None),
    (BIGID, "Too big", "svg", "svg", 8, BIG, None),
])
make_folder(9, "bbbb2222", [(OTHER, "Not a chat the phone has", "svg", "svg", 3, SVG, None)])   # no such chat
make_chat(1, "chat one", [
    "Here it is.\n\n![Second drawing](kiro-artifact://%s)\n\nAnd the plan: ![The plan](kiro-artifact://%s)\n\nDone." % (P_NEW, DOC),
    "Gone: ![Old name](kiro-artifact://%s) and a page ![Web](kiro-artifact://%s)" % (GONE, HTML),
    "No renders here.",
])
make_chat(2, "(Forked) chat one", ["From before the fork: ![Second drawing](kiro-artifact://%s)" % P_NEW])

env = os.environ.copy()
env.update(KIRO_PHONE_PERM=perm, KIRO_PHONE_NO_HOOK="1", KIRO_PHONE_ROOT=APP, KIRO_PHONE_CAFFEINATE="",
           KIRO_PHONE_SESSIONS=sessions, KIRO_PHONE_PORT=PORT, KIRO_PHONE_TOKEN_FILE=os.path.join(tmp, "token"),
           KIRO_PHONE_LAYOUT=os.path.join(tmp, "layout.json"), KIRO_PHONE_ARTIFACT_MAX="2000")
env.pop("KIRO_PHONE_ARTIFACTS", None)   # the default for a test server: <its temp folder>/artifacts


def get(path, auth=True):
    h = {"Authorization": "Bearer " + TOKEN} if auth else {}
    r = urllib.request.Request("http://127.0.0.1:%s%s" % (PORT, path), headers=h)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def getj(path):
    s, _h, b = get(path)
    try:
        return s, json.loads(b)
    except ValueError:
        return s, {}


srv = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    up = False
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%s/healthz" % PORT, timeout=1)
            up = True
            break
        except Exception:
            time.sleep(0.1)
    check("server up", up)

    # ---- the chat view: cards instead of the raw line ----
    s, d = getj("/api/chat?id=" + sid(1))
    check("the chat opens", s == 200, s)
    kiro = [it for it in d.get("timeline", []) if it.get("who") == "kiro"]
    check("three replies", len(kiro) == 3, len(kiro))
    if len(kiro) == 3:
        first, second, third = kiro
        check("the raw kiro-artifact lines leave the text",
              all("kiro-artifact" not in (it.get("text") or "") for it in kiro), [it.get("text") for it in kiro])
        check("the words around them stay", "Here it is." in first["text"] and "Done." in first["text"]
              and "And the plan:" in first["text"], first.get("text"))
        r = first.get("renders") or []
        check("the first reply has two cards, in the order it links them",
              [x.get("id") for x in r] == [P_NEW, DOC], r)
        check("a picture card: its name from the manifest, picture, svg",
              r[:1] == [{"id": P_NEW, "title": "Second drawing", "kind": "picture", "format": "svg"}], r[:1])
        check("a write-up card", len(r) > 1 and r[1].get("kind") == "writeup" and r[1].get("title") == "The plan", r)
        r2 = second.get("renders") or []
        check("a render that's gone, or a web page: a card the phone can't open, with the message's own name",
              [(x.get("kind"), x.get("title")) for x in r2] == [("none", "Old name"), ("none", "Web")], r2)
        check("a reply without renders has no cards", "renders" not in third, third)
    # 5 the phone can show: 2 drawings, the write-up, the PNG, and "Drawn twice" once
    check("the picture button's count: what the list shows", d.get("rendersCount") == 5, d.get("rendersCount"))

    # ---- the list for the picture button ----
    s, j = getj("/api/artifacts?chat=" + sid(1))
    items = j.get("items") or []
    ids = [x.get("id") for x in items]
    check("the list opens", s == 200, s)
    check("newest first", ids == [P_NEW, DOC, PNG_ID, DUP_NEW, P_OLD], ids)
    check("not one too big for the phone", BIGID not in ids, ids)
    check("one per name: the newer of two with the same name", DUP_NEW in ids and DUP_OLD not in ids, ids)
    check("not a file outside the chat's folder, nor a web page", OUT not in ids and HTML not in ids, ids)
    check("each says when it was made", items and all(x.get("when", "").startswith(("Today, ", "Yesterday, "))
                                                      for x in items), [x.get("when") for x in items])
    check("no path on the Mac goes to the phone", all("path" not in x for x in items) and tmp not in json.dumps(j))
    s, j2 = getj("/api/artifacts?chat=" + sid(2))
    check("a forked chat lists what its messages show from the first chat's folder",
          s == 200 and [x.get("id") for x in j2.get("items", [])] == [P_NEW], j2)
    s, _ = getj("/api/artifacts?chat=sess_nope")
    check("an unknown chat: 404", s == 404, s)

    # ---- the files ----
    s, h, b = get("/api/artifact?id=" + P_NEW)
    check("a drawing comes as an SVG", s == 200 and h.get("Content-Type") == "image/svg+xml" and b == SVG, (s, h.get("Content-Type")))
    csp = h.get("Content-Security-Policy") or ""
    check("opened by itself it can't run anything", "sandbox" in csp and "default-src 'none'" in csp, csp)
    check("and its type can't be guessed otherwise", h.get("X-Content-Type-Options") == "nosniff")
    check("kept by the phone a day (a render never changes)", "max-age=86400" in (h.get("Cache-Control") or "")
          and "no-store" not in (h.get("Cache-Control") or ""), h.get("Cache-Control"))
    check("named after its title", 'filename="Second drawing.svg"' in (h.get("Content-Disposition") or ""),
          h.get("Content-Disposition"))
    s, h, b = get("/api/artifact?id=" + PNG_ID)
    check("a PNG comes as a PNG", s == 200 and h.get("Content-Type") == "image/png" and b == PNG, s)
    s, h, b = get("/api/artifact?id=" + DOC)
    check("a write-up comes as its text", s == 200 and (h.get("Content-Type") or "").startswith("text/markdown") and b == MD, s)
    s, h, _ = get("/api/state")
    check("everything else still isn't kept", "no-store" in (h.get("Cache-Control") or ""), h.get("Cache-Control"))
    for name, aid in [("outside its chat's folder", OUT), ("a web page", HTML), ("not in any manifest", uid(99)),
                      ("from a chat the phone doesn't have", OTHER), ("not an id", "../../secret.svg"),
                      ("a session id instead", sid(1))]:
        s, _h, b = get("/api/artifact?id=" + urllib.request.quote(aid))
        check("refused: " + name, s == 404 and SVG not in b, s)
    s, _h, b = get("/api/artifact?id=" + BIGID)
    check("refused: too big for the phone", s in (404, 413) and b != BIG, s)
    s, _h, b = get("/api/artifact?id=" + P_NEW, auth=False)
    check("refused: not signed in", s == 401 and SVG not in b, s)
    s, _h, b = get("/api/artifacts?chat=" + sid(1), auth=False)
    check("the list too: not signed in", s == 401, s)

    # ---- the phone page has the parts ----
    s, _h, b = get("/")
    page = b.decode("utf-8", "replace")
    check("the page has the picture button, the list and the viewer",
          all(('id="%s"' % x) in page for x in ("rbtn", "rbtn-count", "rl-sheet", "rl-body", "viewer", "vw-img",
                                                 "vw-doc", "vw-save", "vw-close")), s)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except subprocess.TimeoutExpired:
        srv.kill()

print("PASS" if not fails else "FAILED: %d" % len(fails))
sys.exit(1 if fails else 0)
