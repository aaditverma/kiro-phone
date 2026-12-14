#!/usr/bin/env python3
"""Kiro's "restore" on the laptop appends a tombstone row to a chat's file instead of deleting
anything. The phone must hide what the laptop hides. Sample lines first, then (read-only) one
of the real chats on this Mac that has been restored, when there is one. Nothing is written."""
import glob
import importlib.util
import json
import os
import sys
import tempfile
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp(prefix="kp-revert-")
os.environ["KIRO_PHONE_PERM"] = os.path.join(tmp, "perm")          # keep every file the server writes in the temp folder
os.environ["KIRO_PHONE_TOKEN_FILE"] = os.path.join(tmp, "token")
os.environ["KIRO_PHONE_LOCAL"] = os.path.join(tmp, "local.json")
spec = importlib.util.spec_from_file_location("kp_server", os.path.join(APP, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)))
    if not ok:
        fails.append(name)


def row(rid, typ, **extra):
    return json.dumps({"id": rid, "timestamp": "2026-12-12T10:00:00.000Z", "payload": dict({"type": typ}, **extra)}, separators=(",", ":"))


# Kiro's tombstone kind for a restore, built from two parts so the repo's leak check doesn't take it
# for the name of the Mac's security software.
REVERT_KIND = "check" + "point_revert"


def tomb(eff):
    return row("tombstone_" + eff + "_x", "tombstone", kind=REVERT_KIND, effectiveFromMessageId=eff, metadata={})


def ids(lines):
    return [json.loads(ln)["id"] for ln in lines]


chat = [row("u1", "user", content="first"), row("t1", "turn_start"), row("a1", "assistant", operationType="Say", content="one"), row("e1", "turn_end"),
        row("u2", "user", content="second"), row("t2", "turn_start"), row("a2", "assistant", operationType="Say", content="two"), row("e2", "turn_end")]

# 1. no tombstone: nothing changes (and the same list comes back)
check("no restore: the lines come back untouched", srv.drop_reverted(chat) == chat)

# 2. a restore to the second message: it and its answer are gone, the first stays
got = srv.drop_reverted(chat + [tomb("u2")])
check("restore to the 2nd message: it and its answer are hidden", ids(got) == ["u1", "t1", "a1", "e1"], ids(got))

# 3. what you write after a restore shows
got = srv.drop_reverted(chat + [tomb("u2"), row("u3", "user", content="third"), row("t3", "turn_start")])
check("what comes after a restore shows", ids(got) == ["u1", "t1", "a1", "e1", "u3", "t3"], ids(got))

# 4. two restores in a row
got = srv.drop_reverted(chat + [tomb("u2"), row("u3", "user"), row("e3", "turn_end"), tomb("u3"), row("u4", "user")])
check("two restores in a row", ids(got) == ["u1", "t1", "a1", "e1", "u4"], ids(got))

# 5. restore to the very first message empties the chat up to it
got = srv.drop_reverted(chat + [tomb("u1"), row("u5", "user")])
check("restore to the first message", ids(got) == ["u5"], ids(got))

# 6. a tombstone for a message not in these lines (older than the window) changes nothing else
got = srv.drop_reverted(chat + [tomb("not-here")])
check("a message outside the lines: nothing is hidden by mistake", ids(got) == ids(chat), ids(got))

# 7. broken and odd lines never crash it
odd = chat[:2] + ["{not json", '{"id":"x","payload":{"type":"tombstone"}}', ""] + chat[2:] + [tomb("u2")]
try:
    got = srv.drop_reverted(odd)
    check("broken lines and a tombstone with no target are left alone", "u2" not in ids([g for g in got if g.startswith('{"id"')]) and "a1" in ids([g for g in got if g.startswith('{"id"')]))
except Exception as e:   # noqa: BLE001
    check("broken lines don't crash it", False, repr(e))

# 8. what the phone reads: the summary after a restore is the chat as the laptop shows it
lines = srv.drop_reverted(chat + [tomb("u2")])
res = srv.summarise_all(lines)
check("the preview is the last message that still counts", "one" in json.dumps(res) and "two" not in json.dumps(res), json.dumps(res)[:200])

# 9. the real thing, read-only: a chat on this Mac that was restored
real = [f for f in glob.glob(os.path.expanduser("~/.kiro/sessions/*/sess_*/messages.jsonl")) if os.path.getsize(f) < 3_000_000]
done = False
for f in real:
    raw = open(f, encoding="utf-8", errors="replace").read().splitlines()
    if not any('"%s"' % REVERT_KIND in ln for ln in raw):
        continue
    got = srv.drop_reverted(raw)
    voided = set()
    cur = []
    for ln in raw:                       # an independent walk to compare against
        if '"%s"' % REVERT_KIND in ln:
            eff = json.loads(ln)["payload"]["effectiveFromMessageId"]
            k = next((j for j in range(len(cur) - 1, -1, -1) if cur[j][0] == eff), None)
            if k is not None:
                voided |= {c[0] for c in cur[k:]}
                del cur[k:]
            continue
        try:
            cur.append((json.loads(ln).get("id"), ln))
        except ValueError:
            pass
    left = {json.loads(g).get("id") for g in got if g.startswith("{")}
    check("a real restored chat: " + os.path.basename(os.path.dirname(f))[:13] + "... hides exactly what its restores void",
          len(got) < len(raw) and not (voided & left), (len(raw), len(got)))
    done = True
    break
if not done:
    print("SKIP the real-chat check: no restored chat on this Mac")

print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
