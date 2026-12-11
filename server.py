#!/usr/bin/env python3
"""Kiro Phone - view this Mac's Kiro chats from a phone, and approve or reject
the shell commands they want to run.

Run:  python3 -u ~/kiro-phone/server.py   (README.md has the detached start)
Open on a phone (same network):  http://<mac-ip>:<port>/?token=<token>  (printed on start)

Viewing is read-only. Approvals are per workspace and start OFF. The main
workspace, if local.json names one, can be switched on from the phone at any
time; any other workspace only while it is enabled from the Mac
(`~/kiro-phone/approvals enable <name>`, 7 days by default).
Switching a workspace off, Disconnect, stopping this server or a crash restores
its real rules. While a workspace is off, Kiro behaves exactly as usual there.

Privacy follows the other-chats rules: your messages, the assistant's replies
(shortened), and activity as plain labels; never raw command output; long
token-like strings masked.
"""
import atexit
import errno
import hashlib
import html
import hmac
import http.server
import json
import math
import os
import queue
import re
import secrets
import shutil
import signal
import socket
import ssl
import string
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs, quote, unquote

HOME = os.path.expanduser("~")
# The app runs from the folder this file is in: ~/kiro-phone in the README, or
# wherever it was cloned. KIRO_PHONE_ROOT points it at another folder (tests do).
APP_DIR = os.path.dirname(os.path.abspath(__file__))
STD_DIR = os.path.join(HOME, "kiro-phone")   # the README's folder
ROOT = os.environ.get("KIRO_PHONE_ROOT") or APP_DIR
WEB = os.path.join(ROOT, "web")
SESSIONS = os.environ.get("KIRO_PHONE_SESSIONS") or os.path.join(HOME, ".kiro", "sessions")
TOKEN_FILE = os.environ.get("KIRO_PHONE_TOKEN_FILE") or os.path.join(ROOT, "token")
LAYOUT = os.environ.get("KIRO_PHONE_LAYOUT") or os.path.join(
    HOME, "Library", "Application Support", "Kiro", "User",
    "globalStorage", "local.kiro-session-folders", "layout.json")
# Where Kiro keeps extensions: the Session Folders extension is looked for here.
EXTENSIONS_DIR = os.environ.get("KIRO_PHONE_EXTENSIONS") or os.path.join(HOME, ".kiro", "extensions")
# Kiro itself, for its version number (Kiro Phone reads Kiro's own files, so a Kiro
# update can change what it relies on). The phone notes a version other than TESTED_KIRO.
KIRO_APPS = [p for p in [os.environ.get("KIRO_PHONE_KIRO_APP")] if p] or [
    "/Applications/Kiro.app", os.path.join(HOME, "Applications", "Kiro.app")]
TESTED_KIRO = "1.6.42"

# --- remote-approval engine config (paths overridable for testing) ---
# A test that points KIRO_PHONE_PERM at a temp file gets every other writable path
# (and local.json) next to it by default, so a test server can never touch the real files.
_PERM_ENV = os.environ.get("KIRO_PHONE_PERM") or ""
_TEST_DIR = os.path.dirname(_PERM_ENV) if _PERM_ENV else ""
FLAG_FILE = os.environ.get("KIRO_PHONE_FLAG") or os.path.join(_TEST_DIR or ROOT, "approvals.on")
WSROOTS = os.environ.get("KIRO_PHONE_WSROOTS") or (
    os.path.join(_TEST_DIR, "workspace-roots") if _TEST_DIR else os.path.join(HOME, ".kiro", "workspace-roots"))
ENABLED_FILE = os.environ.get("KIRO_PHONE_ENABLED") or os.path.join(_TEST_DIR or ROOT, "enabled.json")
MACKEY_FILE = os.environ.get("KIRO_PHONE_MACKEY") or os.path.join(_TEST_DIR or ROOT, "mac-key")
# Settings kept on this Mac only (git ignores the file): {"main_workspace": "~/path"}
# names one workspace that is always enabled. It never lapses, gets allow-everything
# as soon as it is switched on, comes first in the side menu, and is the screen the
# phone opens on. No file, or one that can't be read, means no main workspace.
LOCAL_FILE = os.environ.get("KIRO_PHONE_LOCAL") or os.path.join(_TEST_DIR or ROOT, "local.json")


def _local():
    """local.json as a dict: {} when there's none or it can't be read. Besides
    "main_workspace" it can hold "port" (a number) and "alerts_open_in"
    ("chrome", the default, or "default" for the phone's default browser)."""
    try:
        with open(LOCAL_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


LOCAL = _local()


def _local_port():
    p = LOCAL.get("port")
    if isinstance(p, int) and not isinstance(p, bool) and 1024 <= p <= 65535:
        return p
    return 8787


PORT = int(os.environ.get("KIRO_PHONE_PORT") or _local_port())


def _main_workspace():
    p = LOCAL.get("main_workspace")
    if not isinstance(p, str) or not p.strip():
        return ""
    return os.path.expanduser(p).rstrip("/") or "/"


MAIN_PATH = _main_workspace()   # the main workspace's exact path, or ""
MAIN_KEY = os.path.realpath(MAIN_PATH).lower() if MAIN_PATH else ""
# The main workspace's Kiro rules file (a test points KIRO_PHONE_PERM at a temp file).
PERMISSIONS_FILE = _PERM_ENV or (os.path.join(
    WSROOTS, hashlib.sha256(MAIN_PATH.encode("utf-8")).hexdigest()[:16], "permissions.yaml") if MAIN_PATH else "")
CAFFEINATE = os.environ.get("KIRO_PHONE_CAFFEINATE", "/usr/bin/caffeinate")   # "" turns keep-awake off
EXPIRY_CHECK = float(os.environ.get("KIRO_PHONE_EXPIRY_CHECK", "30"))   # seconds between lapse checks
DEFAULT_DAYS = 7     # how long "approvals enable" lasts unless --days says otherwise
MAX_DAYS = 30
# Off-network key: a second wall that only guards requests arriving through a
# tunnel (ngrok/Cloudflare). On the home network it never triggers. The Mac
# mints it; the phone types it in; it lapses on its own after a couple of days.
ACCESS_KEY_FILE = os.environ.get("KIRO_PHONE_ACCESSKEY") or os.path.join(_TEST_DIR or ROOT, "access-key")
ACCESS_KEY_TTL = float(os.environ.get("KIRO_PHONE_KEY_TTL", str(48 * 3600)))   # 48 hours
ACCESS_KEY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O/1/I/L: easy to read off the Mac and type
# Phone alerts through ntfy (ntfy.sh: a free push service with an Android app).
# Off until `approvals notify` writes NOTIFY_FILE ({"topic", "on"}); the topic is a
# private, random channel name. An alert names the workspace, the chat and what
# happened, with a link that opens that chat: never a command, a reply, the token
# or the access key.
NOTIFY_FILE = os.environ.get("KIRO_PHONE_NOTIFY_FILE") or os.path.join(_TEST_DIR or ROOT, "notify.json")
NTFY_SERVER = (os.environ.get("KIRO_PHONE_NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
# Certificates trusted for alert requests only: a network that inspects web traffic
# re-signs it with the company's own certificate, which macOS trusts but this Python
# doesn't. `approvals notify` copies the Mac's certificates here when that happens.
NTFY_CAFILE = os.environ.get("KIRO_PHONE_NTFY_CAFILE") or os.path.join(_TEST_DIR or ROOT, "company-ca.pem")
QUIET_MIN = float(os.environ.get("KIRO_PHONE_QUIET_MIN", "20"))      # mid-turn and quiet this long: alert
NOTIFY_POLL = float(os.environ.get("KIRO_PHONE_NOTIFY_POLL", "5"))   # seconds between checks of the chats
# Tapping an alert opens Chrome by name (not the phone's default browser).
# "" opens the default browser instead.
_OPEN_IN_LOCAL = {"chrome": "googlechrome://navigate?url=", "default": ""}
OPEN_IN = os.environ.get("KIRO_PHONE_OPEN_IN",
                         _OPEN_IN_LOCAL.get(str(LOCAL.get("alerts_open_in") or "chrome").lower(),
                                            "googlechrome://navigate?url="))
# The Cloudflare quick tunnel (remote/tunnel.sh) reports its address on its local
# status page. The server checks it, keeps the last one in TUNNEL_FILE, and alerts
# the phone when it changes. While the tunnel is up, alert taps open the tunnel
# address, which works from anywhere.
# A test server (KIRO_PHONE_PERM set) ignores the real tunnel unless it's given one.
TUNNEL_STATUS = (os.environ.get("KIRO_PHONE_TUNNEL_STATUS")
                 or ("" if _TEST_DIR else "http://127.0.0.1:20241")).rstrip("/")
TUNNEL_FILE = os.environ.get("KIRO_PHONE_TUNNEL_FILE") or os.path.join(_TEST_DIR or ROOT, "tunnel.json")
TUNNEL_POLL = float(os.environ.get("KIRO_PHONE_TUNNEL_POLL", "15"))    # seconds between checks
TUNNEL_WAIT = float(os.environ.get("KIRO_PHONE_TUNNEL_WAIT", "180"))   # wait this long for a new address to answer
# Sending a prompt from the phone. A workspace can send only while it is enabled for
# prompting from the Mac (`prompting enable <name>`, 7 days by default, lapses like
# `approvals enable`) AND its Prompting switch is on (the phone's second footer switch)
# AND its approvals are on, so the commands a phone prompt runs still come to the phone.
# The prompt goes into an existing chat that a Kiro window has open: the "Kiro Phone
# bridge" extension in each window asks this server for work (/ext/*, this Mac only, with
# its own key) and hands the prompt to Kiro's sessions.sendPrompt. Nothing is queued:
# while the chat is working, the phone's Send is greyed out.
PROMPT_ENABLED_FILE = os.environ.get("KIRO_PHONE_PROMPT_ENABLED") or os.path.join(_TEST_DIR or ROOT, "prompting.json")
PROMPT_COUNT_FILE = os.environ.get("KIRO_PHONE_PROMPT_COUNT") or os.path.join(_TEST_DIR or ROOT, "prompt-count.json")
PROMPT_SENT_FILE = os.environ.get("KIRO_PHONE_PROMPT_SENT") or os.path.join(_TEST_DIR or ROOT, "prompts-sent.json")
EXTKEY_FILE = os.environ.get("KIRO_PHONE_EXTKEY") or os.path.join(_TEST_DIR or ROOT, "ext-key")
LEASES = os.environ.get("KIRO_PHONE_LEASES") or (
    os.path.join(_TEST_DIR, "session-leases") if _TEST_DIR else os.path.join(HOME, ".kiro", "session-leases"))
PROMPT_DAILY = int(os.environ.get("KIRO_PHONE_PROMPT_DAILY", "100"))       # prompts a day, all workspaces together
PROMPT_MAX_CHARS = 4000
PROMPT_WAIT = float(os.environ.get("KIRO_PHONE_PROMPT_WAIT", "15"))       # seconds for a window to take a prompt
PROMPT_OFFER = float(os.environ.get("KIRO_PHONE_PROMPT_OFFER", "5"))      # one window's turn before the next
BRIDGE_FRESH = float(os.environ.get("KIRO_PHONE_BRIDGE_FRESH", "8"))      # a bridge seen this recently is running
HOOK_DIR = os.path.join(HOME, ".kiro", "hooks")
HOOK_FILE = os.path.join(HOOK_DIR, "kiro-phone-gate.json")
NO_HOOK = os.environ.get("KIRO_PHONE_NO_HOOK") == "1"
ALLOW_ALL_YAML = "rules:\n  - capability: all\n    effect: allow\n"
HOOK_TIMEOUT = 180   # seconds the gate waits for a phone decision before falling back to a laptop prompt
# The hook runs this on every tool call. The sh wrapper is a near-instant no-op
# while Approvals is off (just a file-exists test), and only then execs the gate.
# It names this app's own flag file and gate, so it works from any folder.


def _sh_word(s):
    """s as a double-quoted sh word."""
    return '"' + re.sub(r'([\\"$`])', r"\\\1", s) + '"'


def _hook_command(flag, gate):
    if (flag == os.path.join(ROOT, "approvals.on") and gate == os.path.join(ROOT, "gate.py")
            and os.path.realpath(ROOT) == os.path.realpath(STD_DIR)):
        # The README's folder: the same command as always, so the hook file stays as it was.
        return ('sh -c \'f="$HOME/kiro-phone/approvals.on"; '
                '[ -f "$f" ] && exec python3 "$HOME/kiro-phone/gate.py" || exit 0\'')
    script = f'f={_sh_word(flag)}; [ -f "$f" ] && exec python3 {_sh_word(gate)} || exit 0'
    return "sh -c '" + script.replace("'", "'\\''") + "'"


HOOK_COMMAND = _hook_command(FLAG_FILE, os.path.join(ROOT, "gate.py"))
HOOK_JSON = {
    "version": "v1",
    "hooks": [{
        "name": "Kiro Phone gate",
        "trigger": "PreToolUse",
        # Kiro gives a hook 60 s by default, then kills it and lets the tool call go
        # ahead. A command waits for the phone up to HOOK_TIMEOUT (180 s) and the
        # gate's own request up to 190 s, so Kiro has to wait longer than both.
        "timeout": 200,
        "action": {"type": "command", "command": HOOK_COMMAND},
    }],
}

TOKENISH = re.compile(r"[A-Za-z0-9_\-]{24,}")
UUIDISH = re.compile(r"^(sess_)?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
TAIL_BYTES = 256 * 1024
DETAIL_ITEMS = 250
DETAIL_TEXT = 20000

# ---------------------------------------------------------------------------
# masking + time
# ---------------------------------------------------------------------------

def mask(text, limit=240):
    """Hide long token-like strings; keep session ids/UUIDs; collapse whitespace."""
    if not text:
        return ""

    def sub(m):
        s = m.group(0)
        if UUIDISH.match(s):
            return s
        if re.search(r"[0-9]", s) and re.search(r"[A-Za-z]", s):
            return "<hidden>"
        return s

    text = " ".join(TOKENISH.sub(sub, str(text)).split())
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


def mask_ml(text, limit=DETAIL_TEXT):
    """Like mask, but keep newlines so message structure (lists, code, paragraphs)
    survives for the phone to render as Markdown."""
    if not text:
        return ""

    def sub(m):
        s = m.group(0)
        if UUIDISH.match(s):
            return s
        if re.search(r"[0-9]", s) and re.search(r"[A-Za-z]", s):
            return "<hidden>"
        return s

    text = TOKENISH.sub(sub, str(text))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


def parse_ts(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def ago(when):
    if isinstance(when, (int, float)):
        when = datetime.fromtimestamp(when, timezone.utc)
    if not isinstance(when, datetime):
        return ""
    secs = int((datetime.now(timezone.utc) - when).total_seconds())
    if secs < 5:
        return "just now"
    if secs < 60:
        return f"{secs}s ago"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    return f"{secs // 86400}d ago"


# ---------------------------------------------------------------------------
# reading Kiro's session files (read only)
# ---------------------------------------------------------------------------

def tail_lines(path, max_bytes=TAIL_BYTES):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
                fh.readline()
            data = fh.read()
    except OSError:
        return []
    return data.decode("utf-8", "replace").splitlines()


def all_lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


def is_main(key):
    """Whether key is the main workspace (the one local.json names)."""
    return bool(MAIN_KEY) and key == MAIN_KEY


def _read_session(folder):
    sj = os.path.join(folder, "session.json")
    try:
        data = json.loads(open(sj, encoding="utf-8").read())
    except (OSError, ValueError):
        return None
    wp = data.get("workspacePaths") or data.get("rootPaths") or []
    path = wp[0] if isinstance(wp, list) and wp and isinstance(wp[0], str) else ""
    mj = os.path.join(folder, "messages.jsonl")
    mtime = 0.0
    for f in (sj, mj):
        try:
            mtime = max(mtime, os.path.getmtime(f))
        except OSError:
            pass
    return {
        "id": data.get("id") or os.path.basename(folder),
        "title": data.get("title") or "Untitled chat",
        "description": data.get("description") or "",
        "status": data.get("status") or "idle",
        "dir": folder,
        "messages": mj,
        "mtime": mtime,
        "projPath": path,
        "projKey": os.path.realpath(path).lower() if path else "(none)",
    }


def all_chats():
    out = []
    try:
        hashes = os.listdir(SESSIONS)
    except OSError:
        return out
    for h in hashes:
        base = os.path.join(SESSIONS, h)
        if not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            if not name.startswith("sess_"):
                continue
            c = _read_session(os.path.join(base, name))
            if c:
                out.append(c)
    out.sort(key=lambda c: c["mtime"], reverse=True)
    return out


def project_chats(key=None):
    key = key or MAIN_KEY
    return [c for c in all_chats() if c["projKey"] == key]


def project_name(path):
    return os.path.basename((path or "").rstrip("/ ")) or path or "Project"


def projects_list():
    chats = all_chats()
    _, snap = pending_snapshot()
    needs = {}
    for _k, v in snap:
        c = find_chat(v["session_id"], chats)
        if c:
            needs[c["projKey"]] = needs.get(c["projKey"], 0) + 1
    on = active_keys()
    with STATE.lock:
        arming = set(STATE.arming)
    groups = {}
    for c in chats:
        k = c["projKey"] or "(none)"
        g = groups.get(k)
        if not g:
            g = groups[k] = {"path": c["projPath"], "chats": 0, "working": 0, "sort": 0.0}
        g["chats"] += 1
        if c.get("status") == "in_progress":
            g["working"] += 1
        g["sort"] = max(g["sort"], c["mtime"])
    out = []
    for k, g in groups.items():
        enabled = enabled_path(k) is not None
        with STATE.lock:
            e = STATE.enabled.get(k)
        out.append({
            "key": k,
            "name": project_name(g["path"]) if g["path"] else "No workspace",
            "chats": g["chats"],
            "working": g["working"],
            "needs": needs.get(k, 0),
            "approvable": enabled,            # the main workspace, or enabled from the Mac and not lapsed
            "on": k in on,
            "arming": k in arming,
            "left": left_label(k) if enabled else None,
            "until": (e["until"] if (e and enabled and not is_main(k)) else None),
            "promptable": prompt_enabled_path(k) is not None,
            "promptOn": k in STATE.prompt_on,
            "promptLeftDays": prompt_left_label(k),
            "sort": g["sort"],
        })
    out.sort(key=lambda p: (0 if is_main(p["key"]) else (1 if p["approvable"] else 2), -p["sort"]))
    return out


def summarise(lines):
    s = summarise_all(lines)
    return s["label"], s["state"], s["preview"], s["activity"], s["last_ts"]


def summarise_all(lines):
    pending = {}
    last_say = None
    last_user = None
    current_activity = None
    last_ts = None
    in_turn = False
    finish = None   # the last turn that ended normally (New reply, until the phone opens the chat)
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        p = row.get("payload") or {}
        t = p.get("type")
        ts = row.get("timestamp")
        if ts:
            last_ts = ts
        if t == "turn_start":
            in_turn = True
        elif t == "turn_end":
            in_turn = False
            pending.clear()
            current_activity = None
            if (p.get("stopReason") or "end_turn") == "end_turn":
                finish = row.get("id") or ((ts or "") + "|end")
        elif t == "user":
            last_user = mask(p.get("content"), 160)
        elif t == "assistant" and p.get("operationType") == "Say":
            last_say = mask(p.get("content"), 160)
        elif t == "pending_interaction" and p.get("interactionType") in ("tool_approval", "user_input"):
            pending[p.get("toolCallId")] = approval_label(p)
        elif t == "interaction_resolved":
            pending.pop(p.get("toolCallId"), None)
        elif t == "tool_call":
            current_activity = activity_label(p)
    label = next(iter(pending.values()), None) if pending else None
    if label:
        state = "waiting"
    elif in_turn:
        state = "working"
    else:
        state = "idle"
    preview = last_say or last_user or ""
    return {"label": label, "state": state, "preview": preview, "activity": current_activity,
            "last_ts": last_ts, "finish": finish}


# New reply: a chat whose last normal finish the phone hasn't opened yet shows green in the
# list. seen.json keeps, per chat, the finished turn the phone last showed. The first time
# (no file yet) every chat's latest finish counts as seen, so nothing old turns green.
SEEN_FILE = os.environ.get("KIRO_PHONE_SEEN") or os.path.join(_TEST_DIR or ROOT, "seen.json")
_SEEN_LOCK = threading.Lock()
_SEEN = None


def _seen_save():
    try:
        _atomic_write(SEEN_FILE, json.dumps({"seen": _SEEN}) + "\n")
    except OSError:
        pass


def _seen_load():
    global _SEEN
    if _SEEN is None:
        try:
            d = json.load(open(SEEN_FILE, encoding="utf-8"))
            _SEEN = dict(d.get("seen") or {}) if isinstance(d, dict) else {}
        except (OSError, ValueError):
            _SEEN = {}
            for c in all_chats():
                f = summarise_all(tail_lines(c["messages"]))["finish"]
                if f:
                    _SEEN[c["id"]] = f
            _seen_save()
    return _SEEN


def mark_seen(chat_id, finish):
    if not finish:
        return
    with _SEEN_LOCK:
        seen = _seen_load()
        if seen.get(chat_id) != finish:
            seen[chat_id] = finish
            _seen_save()


def is_new_reply(chat_id, finish):
    if not finish:
        return False
    with _SEEN_LOCK:
        return _seen_load().get(chat_id) != finish


# Drafts typed on the phone, kept on the Mac (drafts.json: private, git leaves it out), so a draft
# follows the phone between home and the tunnel and between its apps. Never put in an alert, and
# deleted once that chat's message is sent.
DRAFTS_FILE = os.environ.get("KIRO_PHONE_DRAFTS") or os.path.join(_TEST_DIR or ROOT, "drafts.json")
_DRAFTS_LOCK = threading.Lock()


def _drafts_read():
    try:
        d = json.load(open(DRAFTS_FILE, encoding="utf-8"))
        return dict(d.get("drafts") or {}) if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _drafts_write(drafts):
    _atomic_write(DRAFTS_FILE, json.dumps({"drafts": drafts}) + "\n")
    try:
        os.chmod(DRAFTS_FILE, 0o600)
    except OSError:
        pass


def get_drafts():
    with _DRAFTS_LOCK:
        return _drafts_read()


def save_draft(chat_id, text):
    """The phone's draft for a chat. Empty text deletes it."""
    if not chat_id or not any(c["id"] == chat_id for c in all_chats()):
        raise ValueError("That chat isn't on this Mac.")
    text = (text if isinstance(text, str) else "")[:PROMPT_MAX_CHARS]
    with _DRAFTS_LOCK:
        d = _drafts_read()
        if text.strip():
            d[chat_id] = {"text": text, "at": time.time()}
        elif d.pop(chat_id, None) is None:
            return {"ok": True, "saved": False}
        _drafts_write(d)
    return {"ok": True, "saved": bool(text.strip())}


def drop_draft(chat_id):
    with _DRAFTS_LOCK:
        d = _drafts_read()
        if d.pop(chat_id, None) is not None:
            _drafts_write(d)


def draft_preview(d):
    return " ".join(str(d.get("text") or "").split())[:80] if isinstance(d, dict) else None


# Screenshots sent with a message from the phone. Kiro's prompt command takes text only, but its
# chats open pictures with their file reader, so a picture is saved inside the chat's own
# workspace (reading outside it would ask on the laptop), in a folder git leaves out, and the
# message names it. PNG, JPEG or WebP only, told by their first bytes; 10 MB at most.
UPLOAD_DIR = ".kiro-phone-uploads"
UPLOAD_MAX = int(os.environ.get("KIRO_PHONE_UPLOAD_MAX", str(10 * 1024 * 1024)))
UPLOAD_FILES_MAX = 3
_UPLOAD_PATH = re.compile(r"\.kiro-phone-uploads/[^/\\]+\.(png|jpg|webp)")


def sniff_image(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def upload_name(raw):
    """A safe, readable name from the phone's file name: no folders, at most 50 characters, and no
    unbroken run of 20+ letters and digits (the chat view hides those as token-like)."""
    base = os.path.splitext(os.path.basename(str(raw or "").replace("\\", "/")))[0]
    base = re.sub(r"[^A-Za-z0-9 .-]+", " ", base)
    base = re.sub(r"([A-Za-z0-9.-]{20})(?=[A-Za-z0-9.-])", r"\1 ", base)
    base = " ".join(base.split()).strip(" .-")[:50].strip(" .-")
    return base or "screenshot"


def upload_folder(c):
    """The chat's workspace upload folder, made if needed with its own .gitignore."""
    root = c.get("projPath") or ""
    if not root or not os.path.isdir(root):
        raise ValueError("This chat has no workspace folder on the Mac.")
    d = os.path.join(root, UPLOAD_DIR)
    if os.path.islink(d) or (os.path.exists(d) and not os.path.isdir(d)):
        raise ValueError("The uploads folder in this workspace isn't a plain folder; nothing was saved.")
    os.makedirs(d, mode=0o700, exist_ok=True)
    gi = os.path.join(d, ".gitignore")
    if not os.path.exists(gi):
        with open(gi, "w") as f:
            f.write("# Screenshots sent from Kiro Phone. Kept on this Mac, never committed.\n*\n")
    return d


def save_upload(chat_id, filename, data):
    c = next((x for x in all_chats() if x["id"] == chat_id), None)
    if c is None:
        raise ValueError("That chat isn't on this Mac.")
    st = send_state(c)
    if st["show"] != "box":
        raise ValueError(st.get("note") or "This chat can't take a message from the phone.")
    ext = sniff_image(data)
    if not ext:
        raise ValueError("Only screenshots and photos (PNG, JPG or WebP) can be sent for now.")
    d = upload_folder(c)
    stamp, base = time.strftime("%Y-%m-%d %H%M%S"), upload_name(filename)
    name = f"{stamp} {base}.{ext}"
    for n in range(2, 60):
        try:   # O_EXCL: never overwrite, and never follow a link someone left at this name
            fd = os.open(os.path.join(d, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            break
        except FileExistsError:
            name = f"{stamp} {base} {n}.{ext}"
    else:
        raise ValueError("Couldn't name the picture on the Mac.")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return {"ok": True, "path": UPLOAD_DIR + "/" + name, "name": name, "size": len(data)}


def attached_text(c, files):
    """The lines that tell the chat which pictures came with the message."""
    files = files if isinstance(files, list) else []
    if len(files) > UPLOAD_FILES_MAX:
        raise ValueError(f"{UPLOAD_FILES_MAX} pictures at most in one message.")
    if files and not c.get("projPath"):
        raise ValueError("This chat has no workspace folder on the Mac.")
    paths = []
    for f in files:
        f = str(f or "")
        if not _UPLOAD_PATH.fullmatch(f) or ".." in f:
            raise ValueError("Attach the pictures again.")
        if not os.path.isfile(os.path.join(c["projPath"] or "", f)):
            raise ValueError("A picture went missing on the Mac. Attach it again.")
        paths.append(f)
    if not paths:
        return ""
    return ("Attached from my phone (in this workspace; open them with your file reader):\n"
            + "\n".join("- " + p for p in paths))


SAFE_TOOL_LABELS = {
    "Write File", "Create File", "Edit File", "Read File", "Delete File",
    "List Directory", "Fetch URL", "Replace in File", "Append to File",
}


def approval_label(payload):
    q = payload.get("question") or ""
    if payload.get("interactionType") == "user_input":
        return "a question for you"
    if q in SAFE_TOOL_LABELS:
        return q
    return mask(q, 120) if q else "a command"


def activity_label(payload):
    kind = payload.get("kind")
    args = payload.get("args") or {}
    name = payload.get("toolName") or ""
    if kind == "edit" and args.get("path"):
        return "editing " + rel(args["path"])
    if kind == "delete" and args.get("targetFile"):
        return "deleting " + rel(args["targetFile"])
    if kind == "read":
        return "reading " + rel(args.get("path", "")) if args.get("path") else "reading a file"
    if kind == "search":
        return "searching the code"
    if kind == "fetch":
        return "fetching a web page"
    if kind == "execute":
        desc = args.get("description")
        return mask(desc, 80) if desc else "running a command"
    return mask(name, 40) or "working"


def rel(path):
    if not path:
        return ""
    if MAIN_PATH and path.startswith(MAIN_PATH):
        return path[len(MAIN_PATH):].lstrip("/") or "."
    return os.path.basename(path)


def project_key():
    return MAIN_KEY


def folders_available():
    """Session Folders (the Kiro extension that keeps chats in folders) is installed,
    or its layout file exists. Without it a folder made on the phone would show only
    on the phone, so the phone leaves its folder features out."""
    if os.path.exists(LAYOUT):
        return True
    try:
        return any(n.startswith("local.kiro-session-folders") for n in os.listdir(EXTENSIONS_DIR))
    except OSError:
        return False


_KIRO_VERSION = {"at": 0.0, "value": None}


def kiro_version():
    """Kiro's version from its app bundle, or None when Kiro isn't found. Read again
    every 10 minutes, since Kiro can update while this server keeps running."""
    now = time.time()
    if now - _KIRO_VERSION["at"] < 600:
        return _KIRO_VERSION["value"]
    value = None
    for app in KIRO_APPS:
        try:
            with open(os.path.join(app, "Contents", "Resources", "app", "product.json"), encoding="utf-8") as f:
                v = json.load(f).get("version")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(v, str) and v:
            value = v
            break
    _KIRO_VERSION.update(at=now, value=value)
    return value


def kiro_info():
    v = kiro_version()
    return {"version": v, "tested": TESTED_KIRO, "differs": bool(v) and v != TESTED_KIRO}


def load_folders(key=None):
    key = key or MAIN_KEY
    try:
        d = json.load(open(LAYOUT, encoding="utf-8"))
    except (OSError, ValueError):
        return [], {}
    folders = [{"id": f.get("id"), "name": f.get("name") or "Folder"}
               for f in d.get("folders", []) if f.get("id") and f.get("project") == key]
    ids = {f["id"] for f in folders}
    assigns = {k: v for k, v in (d.get("assignments") or {}).items() if v in ids}
    return folders, assigns


LAYOUT_LOCK = threading.Lock()


def _read_layout_strict():
    """The Session Folders layout, or an empty one when the file is absent.
    Raises ValueError if the file exists but can't be parsed, so a broken file is
    never overwritten - the same rule the extension uses."""
    try:
        with open(LAYOUT, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {"folders": [], "assignments": {}}
    except (OSError, ValueError):
        raise ValueError("the folder layout file couldn't be read")
    if not isinstance(data, dict):
        raise ValueError("the folder layout file couldn't be read")
    if not isinstance(data.get("folders"), list):
        data["folders"] = []
    if not isinstance(data.get("assignments"), dict):
        data["assignments"] = {}
    return data


def _write_layout(data):
    """Swap the whole layout file in at once (indent 2 + trailing newline, the
    shape the extension writes), keeping its permission bits."""
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    mode = None
    try:
        mode = os.stat(LAYOUT).st_mode & 0o777
    except OSError:
        pass
    d = os.path.dirname(LAYOUT) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, LAYOUT)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def move_chat(chat_id, folder_id):
    """Put one chat into a folder, or take it out when folder_id is falsy, by
    changing only its entry in the Session Folders layout. A folder only accepts
    chats of its own project - the rule the extension enforces. Returns
    {ok, chatId, folderId, folderName}, or raises ValueError with a message.
    Writing to the layout is the only thing the phone does that isn't read-only;
    it never touches the chat itself or Kiro's own files."""
    chat = next((c for c in all_chats() if c["id"] == chat_id), None)
    if chat is None:
        raise ValueError("That chat isn't on this Mac.")
    with LAYOUT_LOCK:
        state = _read_layout_strict()
        assignments = state["assignments"]
        if folder_id:
            folder = next((f for f in state["folders"]
                           if isinstance(f, dict) and f.get("id") == folder_id), None)
            if folder is None:
                raise ValueError("That folder no longer exists. Refresh and try again.")
            if folder.get("project") != chat["projKey"]:
                raise ValueError("That folder belongs to a different project.")
            assignments[chat_id] = folder_id
            name = folder.get("name") or "Folder"
        else:
            assignments.pop(chat_id, None)
            name = None
        _write_layout(state)
    return {"ok": True, "chatId": chat_id, "folderId": folder_id or None, "folderName": name}


FOLDER_NAME_MAX = 40
# Folders this server made from the phone, so Undo may take one away again while
# it's still empty. In memory only: after a restart, Undo just moves the chat back.
MADE_FOLDERS = set()
_ID_CHARS = "0123456789abcdefghijklmnopqrstuvwxyz"
SAVE_FAILED = ("Couldn't make it. Kiro's folders file couldn't be read, so nothing changed. "
               "Try again, or make the folder in Kiro.")


def _new_folder_id():
    """An id in the Session Folders extension's own format (layout.js newId):
    the time in ms in base 36, then six random base-36 characters."""
    n, s = int(time.time() * 1000), ""
    while n:
        n, r = divmod(n, 36)
        s = _ID_CHARS[r] + s
    return (s or "0") + "".join(secrets.choice(_ID_CHARS) for _ in range(6))


def clean_folder_name(name):
    """Trimmed, inner runs of spaces folded to one, nothing unprintable, 1-40 characters."""
    name = " ".join(str(name or "").split())
    name = "".join(ch for ch in name if ch.isprintable())
    if not name:
        raise ValueError("Type a name for the folder.")
    if len(name) > FOLDER_NAME_MAX:
        raise ValueError(f"Use {FOLDER_NAME_MAX} characters or fewer.")
    return name


def _project_folder(folders, folder_id, project):
    return next((f for f in folders if isinstance(f, dict) and f.get("id") == folder_id
                 and f.get("project") == project), None)


def make_folder(chat_id, name):
    """The phone's "New folder": make a folder in the chat's own project and move
    the chat into it. A name that project already has (any capitals - the
    extension's rule) reuses that folder, so no second one is made. Folders are
    only ever added; renaming and deleting stay in Kiro.
    Returns {ok, chatId, folderId, folderName, created, prevFolderId}."""
    name = clean_folder_name(name)
    chat = next((c for c in all_chats() if c["id"] == chat_id), None)
    if chat is None:
        raise ValueError("That chat isn't on this Mac.")
    project = chat["projKey"]
    if not project:
        raise ValueError("This chat has no project, so it can't go in a folder.")
    with LAYOUT_LOCK:
        try:
            state = _read_layout_strict()
        except ValueError:
            raise ValueError(SAVE_FAILED)
        folders, assignments = state["folders"], state["assignments"]
        prev = assignments.get(chat_id)
        prev = prev if isinstance(prev, str) and _project_folder(folders, prev, project) else None
        key = name.casefold()
        folder = next((f for f in folders if isinstance(f, dict) and f.get("project") == project
                       and isinstance(f.get("name"), str) and f["name"].casefold() == key), None)
        created = folder is None
        if created:
            folder = {"id": _new_folder_id(), "name": name, "project": project}
            folders.append(folder)
        assignments[chat_id] = folder["id"]
        _write_layout(state)
        if created:
            MADE_FOLDERS.add(folder["id"])
    return {"ok": True, "chatId": chat_id, "folderId": folder["id"], "folderName": folder["name"],
            "created": created, "prevFolderId": prev}


def undo_make_folder(chat_id, folder_id, prev_folder_id=None):
    """Undo "New folder": put the chat back where it was and, if this server made
    the folder and nothing else is in it now, take the folder away again. A folder
    made in Kiro, or one another chat has gone into since, is left alone.
    Returns {ok, chatId, folderId, folderName, removedFolder}."""
    chat = next((c for c in all_chats() if c["id"] == chat_id), None)
    if chat is None:
        raise ValueError("That chat isn't on this Mac.")
    project = chat["projKey"]
    with LAYOUT_LOCK:
        state = _read_layout_strict()
        folders, assignments = state["folders"], state["assignments"]
        back = _project_folder(folders, prev_folder_id, project) if prev_folder_id else None
        if assignments.get(chat_id) == folder_id:
            if back:
                assignments[chat_id] = back["id"]
            else:
                assignments.pop(chat_id, None)
        removed = False
        if folder_id in MADE_FOLDERS and folder_id not in assignments.values():
            state["folders"] = [f for f in folders if not (isinstance(f, dict) and f.get("id") == folder_id)]
            MADE_FOLDERS.discard(folder_id)
            removed = True
        _write_layout(state)
    return {"ok": True, "chatId": chat_id, "folderId": back["id"] if back else None,
            "folderName": (back.get("name") or "Folder") if back else None, "removedFolder": removed}


def chat_list(assigns=None, key=None):
    key = key or MAIN_KEY
    assigns = assigns or {}
    chats = project_chats(key)
    need = {}
    _, snap = pending_snapshot()
    for _k, v in snap:
        c = find_chat(v["session_id"], chats)
        if c:
            need[c["id"]] = need.get(c["id"], 0) + 1
    items = []
    drafts = get_drafts()
    for c in chats:
        s = summarise_all(tail_lines(c["messages"]))
        label, state, preview, activity, last_ts = s["label"], s["state"], s["preview"], s["activity"], s["last_ts"]
        n = need.get(c["id"], 0)
        if n:  # a command from this chat is waiting on the phone -> needs you
            state = "waiting"
            label = (str(n) + " commands to approve") if n > 1 else "approve a command"
        elif c.get("status") == "in_progress":
            # Kiro's own mid-turn flag is the reliable "active" signal; the log tail
            # can miss the turn's start in a very large messages.jsonl.
            state = "working"
        when = parse_ts(last_ts) or c["mtime"]
        items.append({
            "id": c["id"],
            "title": c["title"],
            "state": state,
            "waiting": label,
            "activity": activity,
            "preview": preview,
            "ago": ago(when),
            "folderId": assigns.get(c["id"]),
            "needs": n,
            # green "New reply" until the phone opens the chat (a normal finish only)
            "newReply": state == "idle" and is_new_reply(c["id"], s["finish"]),
            "draft": draft_preview(drafts.get(c["id"])),   # the start of the phone's draft, or None
            "draftAt": (drafts[c["id"]].get("at") if isinstance(drafts.get(c["id"]), dict) else None),
            "sort": (parse_ts(last_ts).timestamp() if parse_ts(last_ts) else c["mtime"]),
        })
    items.sort(key=lambda i: i["sort"], reverse=True)
    return items


# ---------------------------------------------------------------------------
# a chat's renders: the pictures and write-ups it made (Kiro's "artifacts").
# Kiro keeps them per chat in ARTIFACTS/<chat id>-<8 hex>/, each listed in that folder's
# manifest.json, and a chat's text links one as ![title](kiro-artifact://<id>). The phone
# gets a render only by its id (a UUID), only if a manifest of a chat it can see lists it,
# and only from that chat's own folder. On the phone a render opens on its own, never
# inside the message (his rule, 11 Dec).
# ---------------------------------------------------------------------------

ARTIFACTS = os.environ.get("KIRO_PHONE_ARTIFACTS") or (
    os.path.join(_TEST_DIR, "artifacts") if _TEST_DIR else os.path.join(
        HOME, "Library", "Application Support", "Kiro", "User", "globalStorage", "kiro.kiroagent", "artifacts"))
ARTIFACT_MAX = int(os.environ.get("KIRO_PHONE_ARTIFACT_MAX", str(25 * 1024 * 1024)))
PICTURE_TYPES = {"svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                 "gif": "image/gif", "webp": "image/webp"}
ART_LINK = re.compile(r"!?\[([^\]\n]{0,300})\]\(kiro-artifact://([0-9A-Fa-f-]{36})\)")
ART_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
ART_DIR = re.compile(r"^(sess_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})-[0-9a-f]{8}$", re.I)
# A render opened by itself (not through an <img>) can't run scripts or load anything from outside.
ART_CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; sandbox"
_art_cache = {}


def _art_kind(kind, fmt):
    """picture (shown full screen), writeup (shown as a page), or None (the phone can't show it)."""
    if fmt in PICTURE_TYPES and kind in ("svg", "image"):
        return "picture"
    if kind in ("markdown", "code", "mermaid") or fmt in ("md", "markdown", "txt"):
        return "writeup"
    return None


def _art_folders(chat_ids=None):
    """(folder, chat id) for every chat folder Kiro has, or only for the chats in chat_ids."""
    try:
        names = sorted(os.listdir(ARTIFACTS))
    except OSError:
        return []
    out = []
    for n in names:
        m = ART_DIR.match(n)
        if m and (chat_ids is None or m.group(1) in chat_ids):
            out.append((n, m.group(1)))
    return out


def _art_items(folder):
    """One chat folder's renders, as its manifest lists them: id -> entry. A file has to sit
    directly in that folder (a path or link out of it is left out) and be a kind the phone shows."""
    root = os.path.join(ARTIFACTS, folder)
    man = os.path.join(root, "manifest.json")
    try:
        mt = os.path.getmtime(man)
    except OSError:
        return {}
    hit = _art_cache.get(folder)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with open(man, encoding="utf-8") as fh:
            items = json.load(fh)
    except (OSError, ValueError):
        items = []
    if isinstance(items, dict):
        items = items.get("artifacts") or []
    real_root = os.path.realpath(root)
    out = {}
    for a in items if isinstance(items, list) else []:
        if not isinstance(a, dict):
            continue
        aid = str(a.get("id") or "").lower()
        fmt = str(a.get("format") or "").lower()
        kind = _art_kind(str(a.get("kind") or "").lower(), fmt)
        path = os.path.realpath(str(a.get("path") or "")) if a.get("path") else ""
        if not ART_ID.match(aid) or not kind or not path or os.path.dirname(path) != real_root:
            continue
        try:   # a file that's gone, or too big for a phone, isn't offered at all
            if not os.path.isfile(path) or os.path.getsize(path) > ARTIFACT_MAX:
                continue
        except OSError:
            continue
        try:
            made = int(a.get("createdAt") or 0)
        except (TypeError, ValueError):
            made = 0
        out[aid] = {"id": aid, "title": mask(a.get("title"), 200) or "Untitled", "kind": kind,
                    "format": fmt, "at": made, "path": path}
    _art_cache[folder] = (mt, out)
    return out


def find_artifact(aid, chat_ids=None):
    """A render by its id, from the folder of any chat the phone can see."""
    aid = str(aid or "").lower()
    if not ART_ID.match(aid):
        return None
    if chat_ids is None:
        chat_ids = {c["id"] for c in all_chats()}
    for folder, _cid in _art_folders(chat_ids):
        a = _art_items(folder).get(aid)
        if a:
            return a
    return None


def chat_renders(chat_id, linked=()):
    """What a chat made that the phone can show, newest first: its own folder's, plus any its
    messages link from another chat's folder (a forked chat's messages point at the first chat's
    renders). One per title: a render made again under the same name replaces the older one."""
    found = {}
    for folder, _cid in _art_folders({chat_id}):
        found.update(_art_items(folder))
    known = None
    for aid in linked:
        if aid not in found:
            if known is None:
                known = {c["id"] for c in all_chats()}
            a = find_artifact(aid, known)
            if a:
                found[aid] = a
    out, seen = [], set()
    for a in sorted(found.values(), key=lambda a: -a["at"]):
        if (a["kind"], a["title"]) not in seen:
            seen.add((a["kind"], a["title"]))
            out.append(a)
    return out


def split_renders(content):
    """A message's text without its render links, and the renders it links (id, its own name for
    it), in order. The phone shows each as a card under the message instead of the raw link."""
    if not isinstance(content, str) or "kiro-artifact://" not in content:
        return content, []
    refs = []

    def cut(m):
        aid = m.group(2).lower()
        if aid not in [r[0] for r in refs]:
            refs.append((aid, m.group(1)))
        return ""

    return ART_LINK.sub(cut, content), refs


def render_cards(refs, chat_ids):
    out = []
    for aid, name in refs:
        a = find_artifact(aid, chat_ids)
        if a:
            out.append({"id": a["id"], "title": a["title"], "kind": a["kind"], "format": a["format"]})
        else:   # gone from the Mac, or a kind the phone can't show (a web page, a PDF)
            out.append({"id": aid, "title": mask(name, 200) or "A render", "kind": "none"})
    return out


def art_when(ms):
    """When a render was made, as the list shows it: "Today, 19:00", "Yesterday, 09:12", "10 Dec"."""
    if not ms:
        return ""
    try:
        t = datetime.fromtimestamp(ms / 1000)
    except (OverflowError, OSError, ValueError):
        return ""
    days = (datetime.now().date() - t.date()).days
    if days == 0:
        return "Today, " + t.strftime("%H:%M")
    if days == 1:
        return "Yesterday, " + t.strftime("%H:%M")
    return f"{t.day} {t.strftime('%b')}"


_detail_cache = {}


def chat_detail(chat_id):
    target = next((c for c in all_chats() if c["id"] == chat_id), None)
    if target is None:
        return None
    try:
        mtime = os.path.getmtime(target["messages"])
    except OSError:
        mtime = 0.0
    sent = sent_times(target["id"])   # when prompts from the phone went into this chat
    cached = _detail_cache.get(chat_id)
    if cached and cached[0] == (mtime, len(sent)):
        return cached[1]
    lines = all_lines(target["messages"])
    summ = summarise_all(lines)
    label, state, activity, last_ts = summ["label"], summ["state"], summ["activity"], summ["last_ts"]
    timeline = []
    si = 0
    linked = []         # every render this chat's messages link, for the count on the phone's button
    chat_ids = None     # the chats the phone can see, looked up once, only if a message links a render
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        p = row.get("payload") or {}
        t = p.get("type")
        ts = row.get("timestamp")
        item = None
        if t == "user":
            item = {"who": "you", "text": mask_ml(p.get("content"))}
            # The first message within a minute after a phone prompt went in is that prompt.
            when = parse_ts(ts)
            if when is not None and si < len(sent):
                w = when.timestamp()
                while si < len(sent) and w - sent[si] > 60:
                    si += 1
                if si < len(sent) and w >= sent[si] - 3:
                    item["phone"] = True
                    si += 1
        elif t == "assistant" and p.get("operationType") == "Say":
            body, refs = split_renders(p.get("content"))
            item = {"who": "kiro", "text": mask_ml(body)}
            if refs:
                if chat_ids is None:
                    chat_ids = {c["id"] for c in all_chats()}
                item["renders"] = render_cards(refs, chat_ids)
                linked.extend(r[0] for r in refs if r[0] not in linked)
        elif t == "tool_call":
            item = {"who": "act", "text": activity_label(p)}
        elif t == "pending_interaction" and p.get("interactionType") in ("tool_approval", "user_input"):
            item = {"who": "act", "text": "asked to approve " + approval_label(p)}
        if item:
            item["id"] = row.get("id") or (str(len(timeline)) + t)
            item["ago"] = ago(parse_ts(ts)) if ts else ""
            timeline.append(item)
    timeline = timeline[-DETAIL_ITEMS:]
    detail = {
        "id": target["id"],
        "title": target["title"],
        "description": mask(target["description"], 200),
        "state": state,
        "waiting": label,
        "activity": activity,
        "ago": ago(parse_ts(last_ts) or target["mtime"]),
        "timeline": timeline,
        # so a link from an alert can switch the phone to this chat's workspace
        "project": target["projKey"],
        "projectName": project_name(target["projPath"]) if target["projPath"] else "No workspace",
        "finish": summ["finish"],   # the phone has this chat open: its last finish is seen
        "rendersCount": len(chat_renders(target["id"], linked)),   # the picture button in its top bar
    }
    _detail_cache[chat_id] = ((mtime, len(sent)), detail)
    return detail


# ---------------------------------------------------------------------------
# remote approval engine
#
# Per workspace, three states: viewing only (approvals off, laptop normal),
# approvals on (that workspace's rules set to allow-everything + each of its
# shell commands routed to the phone), and disconnected (everything off).
# The main workspace (named in local.json) can always be switched on; any other
# workspace only while it's enabled from the Mac (the `approvals` script), 7 days
# by default. The rules files are flipped here, in the helper the user runs -
# never by the Kiro agent, which is blocked from those files.
# ---------------------------------------------------------------------------

class _State:
    def __init__(self):
        self.lock = threading.RLock()
        self.on = {}            # workspace key -> its rules file, switched to allow-everything
        # Switched on from the phone but not yet allow-everything ("arming"): a
        # workspace other than the main one gets allow-everything only once the gate has
        # seen a command from one of its chats, because Kiro runs no hooks in an
        # untrusted window and nothing would then stop its commands. key -> exact path.
        self.arming = {}
        self.enabled = {}       # key -> {"path", "name", "until"}: enabled from the Mac
        self.pending = {}       # id -> {command, session_id, project, created, event, decision}
        self.created_dirs = set()   # rules folders this server had to create (removed when off)
        self.recent_off = {}    # key -> when its approvals were last switched off
        self.caffeinate = None  # the keep-awake process while any approvals are on
        # prompting from the phone
        self.prompt_enabled = {}   # key -> {"path", "name", "until"}: enabled from the Mac
        self.prompt_on = set()     # keys whose Prompting switch is on (always empty at start)
        self.jobs = {}             # id -> one prompt being handed to a Kiro window
        self.bridges = {}          # window id -> {"seen", "folders", "ok"}: the bridge in each Kiro window

STATE = _State()
# A command reaching the gate just after its workspace was switched off goes to a
# laptop prompt, in case Kiro hasn't re-read the restored rules yet.
RECENT_OFF_SECS = 15


def _atomic_write(path, text):
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=d)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def allow_all_on(perm=None):
    """Back up the real permissions file and replace it with pure allow-all
    (a superset of the user's rules, so nothing is lost while on)."""
    perm = perm or PERMISSIONS_FILE
    if not perm:
        return
    bak = perm + ".kpbak"
    if not os.path.exists(bak):
        if os.path.exists(perm):
            shutil.copy2(perm, bak)
        else:
            open(bak, "w").close()  # empty marker: no file existed before
    _atomic_write(perm, ALLOW_ALL_YAML)


def allow_all_off(perm=None):
    """Restore the backed-up permissions file, reverting the laptop to normal."""
    perm = perm or PERMISSIONS_FILE
    if not perm:
        return
    bak = perm + ".kpbak"
    if not os.path.exists(bak):
        return
    if os.path.getsize(bak) == 0:
        for p in (perm, bak):
            try:
                os.unlink(p)
            except OSError:
                pass
    else:
        os.replace(bak, perm)


# --- which workspaces may ask: the main one always; others while enabled from the Mac ---

def rules_file(key, path):
    """One workspace's Kiro permissions file. It sits in a folder named after the
    first 16 hex characters of sha256(its exact path), which is how Kiro names
    them. The main workspace's is PERMISSIONS_FILE: the same file, unless a test
    points KIRO_PHONE_PERM at another."""
    if is_main(key) and PERMISSIONS_FILE:
        return PERMISSIONS_FILE
    return os.path.join(WSROOTS, hashlib.sha256(path.encode("utf-8")).hexdigest()[:16], "permissions.yaml")


def load_enabled():
    try:
        d = json.load(open(ENABLED_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for k, v in ((d or {}).get("workspaces") or {}).items():
        if (isinstance(k, str) and not is_main(k) and isinstance(v, dict) and isinstance(v.get("path"), str)
                and isinstance(v.get("until"), (int, float))):
            out[k] = {"path": v["path"], "name": v.get("name") or project_name(v["path"]),
                      "until": float(v["until"])}
    return out


def save_enabled():
    with STATE.lock:
        _atomic_write(ENABLED_FILE, json.dumps({"workspaces": STATE.enabled}, indent=2) + "\n")


def enabled_path(key):
    """The exact path of a workspace that may ask for approvals now, or None."""
    if is_main(key):
        return MAIN_PATH
    with STATE.lock:
        e = STATE.enabled.get(key)
        return e["path"] if (e and e["until"] > time.time()) else None


def left_label(key):
    if is_main(key):
        return "no expiry"
    with STATE.lock:
        e = STATE.enabled.get(key)
    secs = (e["until"] - time.time()) if e else 0
    if secs <= 0:
        return None
    if secs > 86400:
        n = int(math.ceil(secs / 86400))
        return f"{n} days left" if n != 1 else "1 day left"
    if secs > 3600:
        return f"{int(math.ceil(secs / 3600))} hours left"
    return "under an hour left"


def known_workspaces(chats=None):
    """key -> exact path, for every workspace with Kiro chats, plus the main
    workspace and anything enabled from the Mac."""
    ws = {MAIN_KEY: MAIN_PATH} if MAIN_KEY else {}
    for c in (chats if chats is not None else all_chats()):
        if c["projPath"]:
            ws.setdefault(c["projKey"], c["projPath"])
    with STATE.lock:
        for k, e in STATE.enabled.items():
            ws.setdefault(k, e["path"])
    return ws


def active_keys():
    """Workspaces whose approvals are on (allow-everything applied, or arming)."""
    with STATE.lock:
        return set(STATE.on) | set(STATE.arming)


def workspace_for_dir(d, ws):
    """The most specific known workspace holding folder d. A workspace can sit
    inside another one (~/Desktop and ~/Desktop/site, say), so the longest match wins."""
    if not d:
        return None
    k = os.path.realpath(d).lower()
    best = None
    for key in ws:
        if key == "(none)":
            continue
        if (k == key or k.startswith(key.rstrip("/") + "/")) and (best is None or len(key) > len(best)):
            best = key
    return best


def resolve_workspace(target, cwd):
    """A name (as the drawer shows it), an absolute path, or nothing (= the
    workspace holding cwd) -> (key, exact path). Raises ValueError with a message."""
    ws = known_workspaces()
    t = (target or "").strip()
    if not t:
        key = workspace_for_dir(cwd, ws)
        if not key:
            raise ValueError("This folder isn't inside a workspace with Kiro chats. "
                             "Give the workspace's name or path.")
        return key, ws[key]
    if t.startswith("/") or t.startswith("~"):
        t = os.path.expanduser(t)
        key = os.path.realpath(t).lower()
        if key in ws:
            return key, ws[key]
        if os.path.isdir(t):
            return key, t.rstrip("/") or "/"
        raise ValueError(f"No such folder: {t}")
    matches = [k for k, p in ws.items() if project_name(p).lower() == t.lower()]
    if len(matches) == 1:
        return matches[0], ws[matches[0]]
    if not matches:
        names = sorted({project_name(p) for p in ws.values()}, key=str.lower)
        raise ValueError(f'No workspace called "{t}". Workspaces with chats: ' + ", ".join(names))
    raise ValueError(f'More than one workspace is called "{t}": ' + "; ".join(ws[k] for k in matches)
                     + ". Give its path instead.")


# --- switching approvals on and off, per workspace ---

def _write_flag():
    """approvals.on exists while any workspace's approvals are on; the hook's sh
    wrapper only runs the gate while it does."""
    act = active_keys()
    if act:
        try:
            _atomic_write(FLAG_FILE, json.dumps({"since": int(time.time()), "on": sorted(act)}) + "\n")
        except OSError:
            pass
    else:
        try:
            os.unlink(FLAG_FILE)
        except OSError:
            pass


def _keep_awake():
    """While any approvals are on, run macOS's caffeinate so the Mac doesn't fall
    asleep on its own (closing the lid still sleeps it). -w ends it with this server."""
    want = bool(active_keys()) and bool(CAFFEINATE)
    proc = STATE.caffeinate
    running = proc is not None and proc.poll() is None
    if want and not running:
        try:
            STATE.caffeinate = subprocess.Popen([CAFFEINATE, "-i", "-w", str(os.getpid())],
                                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                stderr=subprocess.DEVNULL)
        except OSError:
            STATE.caffeinate = None
    elif not want and running:
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            pass
        STATE.caffeinate = None


def _apply_allow_all_locked(key, path):
    perm = rules_file(key, path)
    d = os.path.dirname(perm)
    if not os.path.isdir(d):
        os.makedirs(d, mode=0o700, exist_ok=True)
        STATE.created_dirs.add(d)
    allow_all_on(perm)
    STATE.on[key] = perm
    STATE.arming.pop(key, None)


def _turn_off_locked(key):
    perm = STATE.on.pop(key, None)
    STATE.arming.pop(key, None)
    STATE.recent_off[key] = time.time()
    _write_flag()
    if perm:
        allow_all_off(perm)
        d = os.path.dirname(perm)
        if d in STATE.created_dirs:
            try:
                os.rmdir(d)          # only succeeds if empty: never removes anything Kiro put there
            except OSError:
                pass
            STATE.created_dirs.discard(d)
    for pid, p in list(STATE.pending.items()):   # hand its waiting commands back to the laptop
        if p.get("project") == key:
            p["decision"] = "ask"
            p["event"].set()
            STATE.pending.pop(pid, None)
    _prompting_off_locked(key, "Approvals were switched off, so Prompting is off too.")


def set_project_approvals(key, on):
    """Switch one workspace's approvals on or off; returns whether they're on after.
    Only the main workspace or a workspace enabled from the Mac (and not lapsed)
    can go on. The main workspace gets allow-everything at once; any other workspace
    waits ("arming") until the gate sees the first command from one of its chats."""
    with STATE.lock:
        active = key in STATE.on or key in STATE.arming
        if on and not active:
            path = enabled_path(key)
            if path is None:
                return False
            if is_main(key):
                _apply_allow_all_locked(key, path)
            else:
                STATE.arming[key] = path
            _write_flag()
        elif not on and active:
            _turn_off_locked(key)
        _keep_awake()
        return key in STATE.on or key in STATE.arming


def all_off():
    """Disconnect: every workspace's approvals off, every rules file restored."""
    with STATE.lock:
        for key in list(active_keys()):
            _turn_off_locked(key)
        _keep_awake()


def enable_workspace(target, cwd, days=None):
    """Mac only. Let a workspace ask for approvals for `days` days (default 7).
    It switches nothing on: the phone does that, on the workspace's screen."""
    key, path = resolve_workspace(target, cwd)
    name = project_name(path)
    if is_main(key):
        return {"key": key, "name": name, "until": None,
                "message": f"{name} is always enabled. Nothing to change."}
    if key == "(none)":
        raise ValueError("Chats with no workspace have no rules to switch.")
    try:
        days = DEFAULT_DAYS if days in (None, "") else float(days)
    except (TypeError, ValueError):
        raise ValueError("--days must be a number.")
    if not (0 < days <= MAX_DAYS):
        raise ValueError(f"--days must be more than 0 and at most {MAX_DAYS}.")
    until = time.time() + days * 86400
    with STATE.lock:
        STATE.enabled[key] = {"path": path, "name": name, "until": until}
        save_enabled()
        now_on = key in STATE.on or key in STATE.arming
    when = datetime.fromtimestamp(until).strftime("%a %d %b, %H:%M")
    state = ("Its approvals are on." if now_on else
             f"Its approvals are still off: switch them on from the phone, on {name}'s screen.")
    return {"key": key, "name": name, "until": until, "message": f"{name} is enabled until {when}. {state}"}


def disable_workspace(target, cwd):
    """Mac only. End a workspace's enable early (switches its approvals off first)."""
    key, path = resolve_workspace(target, cwd)
    name = project_name(path)
    if is_main(key):
        raise ValueError(f"{name} is always enabled. Switch its approvals off from the phone instead.")
    with STATE.lock:
        was = STATE.enabled.pop(key, None)
        if was:
            save_enabled()
        was_on = key in STATE.on or key in STATE.arming
        if was_on:
            _turn_off_locked(key)
            _keep_awake()
    if not was:
        return {"key": key, "name": name, "message": f"{name} wasn't enabled. Nothing to change."}
    return {"key": key, "name": name, "message": f"{name} can no longer ask for approvals"
            + (". Its approvals were on; they're off now and its own rules are back." if was_on else ".")}


def expire_check():
    """Lapse every enable whose week (or --days) is up: approvals off, rules back.
    Prompting enables lapse the same way: Prompting off."""
    now = time.time()
    with STATE.lock:
        gone = [k for k, e in STATE.enabled.items() if e["until"] <= now]
        for k in gone:
            STATE.enabled.pop(k, None)
            if k in STATE.on or k in STATE.arming:
                _turn_off_locked(k)
        if gone:
            save_enabled()
            _keep_awake()
        pgone = [k for k, e in STATE.prompt_enabled.items() if e["until"] <= now]
        for k in pgone:
            STATE.prompt_enabled.pop(k, None)
            _prompting_off_locked(k, "Prompting lapsed for this workspace.")
        if pgone:
            save_prompt_enabled()
    return gone


def _expiry_loop():
    while True:
        time.sleep(EXPIRY_CHECK)
        try:
            expire_check()
        except Exception:
            pass


def mac_status():
    with STATE.lock:
        rows = ([{"name": project_name(MAIN_PATH), "path": MAIN_PATH, "left": "no expiry", "until": None,
                  "on": MAIN_KEY in STATE.on, "arming": False}] if MAIN_KEY else [])
        for k, e in sorted(STATE.enabled.items(), key=lambda kv: kv[1]["until"]):
            rows.append({"name": e["name"], "path": e["path"], "left": left_label(k) or "lapsed",
                         "until": e["until"], "on": k in STATE.on or k in STATE.arming,
                         "arming": k in STATE.arming})
    return {"workspaces": rows, "access_key": access_key_status(), "alerts": bool(ntfy_topic()),
            "tunnel": TUNNEL["url"] or None}


# ---------------------------------------------------------------------------
# prompting from the phone
#
# The same shape as approvals: `prompting enable <name>` on the Mac lets a workspace
# send prompts for 7 days (at most 30), then it lapses; the phone's Prompting switch
# turns it on and off but can never enable or extend it. Prompting also needs the
# workspace's approvals on, and goes off with them. A server restart starts it off.
# The main workspace gets no exception: it needs `prompting enable` like any other.
# ---------------------------------------------------------------------------

def load_prompt_enabled():
    try:
        d = json.load(open(PROMPT_ENABLED_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for k, v in ((d or {}).get("workspaces") or {}).items():
        if (isinstance(k, str) and isinstance(v, dict) and isinstance(v.get("path"), str)
                and isinstance(v.get("until"), (int, float))):
            out[k] = {"path": v["path"], "name": v.get("name") or project_name(v["path"]), "until": float(v["until"])}
    return out


def save_prompt_enabled():
    with STATE.lock:
        _atomic_write(PROMPT_ENABLED_FILE, json.dumps({"workspaces": STATE.prompt_enabled}, indent=2) + "\n")


def prompt_enabled_path(key):
    """The exact path of a workspace enabled for prompting right now, or None."""
    with STATE.lock:
        e = STATE.prompt_enabled.get(key)
        return e["path"] if (e and e["until"] > time.time()) else None


def prompt_left_label(key):
    with STATE.lock:
        e = STATE.prompt_enabled.get(key)
    secs = (e["until"] - time.time()) if e else 0
    if secs <= 0:
        return None
    if secs > 86400:
        n = int(math.ceil(secs / 86400))
        return f"{n} days left" if n != 1 else "1 day left"
    if secs > 3600:
        return f"{int(math.ceil(secs / 3600))} hours left"
    return "under an hour left"


def _prompting_off_locked(key, why):
    """Prompting off for one workspace (caller holds STATE.lock), and any prompt still
    being handed to a window for it is called off."""
    STATE.prompt_on.discard(key)
    for j in STATE.jobs.values():
        if j["project"] == key and j["state"] == "offering":
            j["state"], j["error"] = "failed", why
            j["event"].set()


def enable_prompting(target, cwd, days=None):
    """Mac only. Let a workspace send prompts from the phone for `days` days (default 7).
    It switches nothing on: the phone does that, on the workspace's screen."""
    key, path = resolve_workspace(target, cwd)
    name = project_name(path)
    if key == "(none)":
        raise ValueError("Chats with no workspace can't send prompts.")
    try:
        days = DEFAULT_DAYS if days in (None, "") else float(days)
    except (TypeError, ValueError):
        raise ValueError("--days must be a number.")
    if not (0 < days <= MAX_DAYS):
        raise ValueError(f"--days must be more than 0 and at most {MAX_DAYS}.")
    until = time.time() + days * 86400
    with STATE.lock:
        STATE.prompt_enabled[key] = {"path": path, "name": name, "until": until}
        save_prompt_enabled()
        now_on = key in STATE.prompt_on
    when = datetime.fromtimestamp(until).strftime("%a %d %b, %H:%M")
    msg = f"{name} can send prompts from the phone until {when}."
    if now_on:
        msg += " Its Prompting switch is on."
    else:
        msg += f" Switch Prompting on from the phone, on {name}'s screen (its approvals must be on too)."
    if enabled_path(key) is None:
        msg += f"\nIts approvals aren't enabled, and Prompting needs them: run  approvals enable {name}"
    return {"key": key, "name": name, "until": until, "message": msg}


def disable_prompting(target, cwd):
    """Mac only. End a workspace's prompting enable early (switches Prompting off)."""
    key, path = resolve_workspace(target, cwd)
    name = project_name(path)
    with STATE.lock:
        was = STATE.prompt_enabled.pop(key, None)
        if was:
            save_prompt_enabled()
        was_on = key in STATE.prompt_on
        _prompting_off_locked(key, "Prompting was turned off on the Mac.")
    if not was:
        return {"key": key, "name": name, "message": f"{name} wasn't enabled for prompting. Nothing to change."}
    return {"key": key, "name": name, "message": f"{name} can no longer send prompts from the phone"
            + (". Its Prompting switch was on; it's off now." if was_on else ".")}


def set_prompting(key, on):
    """The phone's Prompting switch. On only while the workspace is enabled for prompting
    and its approvals are on. Returns whether it's on after."""
    with STATE.lock:
        if on:
            if prompt_enabled_path(key) is not None and key in active_keys():
                STATE.prompt_on.add(key)
        else:
            _prompting_off_locked(key, "Prompting was switched off.")
        return key in STATE.prompt_on


def _today():
    return datetime.now().strftime("%Y-%m-%d")


def prompts_used_today():
    try:
        d = json.load(open(PROMPT_COUNT_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(d, dict) or d.get("date") != _today():
        return 0
    try:
        return max(0, int(d.get("count") or 0))
    except (TypeError, ValueError):
        return 0


def _count_prompt():
    _atomic_write(PROMPT_COUNT_FILE, json.dumps({"date": _today(), "count": prompts_used_today() + 1}) + "\n")


def prompting_status():
    used = prompts_used_today()
    with STATE.lock:
        rows = [{"name": e["name"], "path": e["path"], "left": prompt_left_label(k) or "lapsed",
                 "until": e["until"], "on": k in STATE.prompt_on,
                 "approvals": enabled_path(k) is not None, "approvalsOn": k in active_keys()}
                for k, e in sorted(STATE.prompt_enabled.items(), key=lambda kv: kv[1]["until"])]
    return {"workspaces": rows, "used": used, "daily": PROMPT_DAILY, "bridges": len(live_bridges())}


def lease_alive(chat_id):
    """Whether a Kiro window has this chat open right now: Kiro keeps a lease file per
    open chat, naming the process that runs it."""
    b = _norm_sid(chat_id)
    for name in ("sess_" + b, b):
        try:
            d = json.load(open(os.path.join(LEASES, name + ".lease"), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pid = d.get("pid") if isinstance(d, dict) else None
        if not isinstance(pid, int) or pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except OSError:
            return False
    return False


def live_bridges():
    now = time.time()
    with STATE.lock:
        return {w: b for w, b in STATE.bridges.items() if now - b["seen"] <= BRIDGE_FRESH and b.get("ok")}


def _chat_busy(c):
    if c.get("status") == "in_progress":
        return True
    with STATE.lock:
        for p in STATE.pending.values():
            if find_chat(p.get("session_id", ""), [c]):
                return True
        return any(j["chat"] == c["id"] and j["state"] == "offering" for j in STATE.jobs.values())


def send_state(c):
    """What the phone shows under an open chat: a note in the box's place
    ({"show": "note", "note"}), the box ({"show": "box", "can", "hint"}), and the
    prompts left today."""
    left = max(0, PROMPT_DAILY - prompts_used_today())
    key = c["projKey"]
    name = project_name(c["projPath"]) if c["projPath"] else "this chat"
    base = {"left": left, "daily": PROMPT_DAILY}
    with STATE.lock:
        appr_on = key in active_keys()
        prompt_on = key in STATE.prompt_on
    if not c["projPath"]:
        return dict(base, show="none")
    if prompt_enabled_path(key) is None:
        return dict(base, show="note", note=f"Prompting isn't enabled for {name}.",
                    sub="Enable it on the Mac:", cmd=f"prompting enable {name}")
    if not appr_on:
        return dict(base, show="note", note="Approvals and prompting are off here.",
                    sub="Tap Off at the top to switch them on.")
    if not prompt_on:
        return dict(base, show="note", note="Prompting is off here.", sub="Tap On at the top to switch it on.")
    if left <= 0:
        return dict(base, show="note", note=f"{PROMPT_DAILY} of {PROMPT_DAILY} used today.",
                    sub="Sending opens again tomorrow.")
    if not lease_alive(c["id"]):
        return dict(base, show="note", note="Open this chat on your Mac to send to it.",
                    sub="Only chats open in a Kiro window can take a message.")
    if not live_bridges():
        return dict(base, show="note", note="Kiro Phone bridge isn't running in Kiro.",
                    sub="Reload a Kiro window on the Mac (Developer: Reload Window).")
    if _chat_busy(c):
        return dict(base, show="box", can=False, hint="Kiro is working. Send unlocks when it's done.")
    return dict(base, show="box", can=True, hint=f"Goes into this chat on your Mac · {left} of {PROMPT_DAILY} left today")


def _record_sent(chat_id):
    try:
        d = json.load(open(PROMPT_SENT_FILE, encoding="utf-8"))
        items = d.get("sent") if isinstance(d, dict) else None
        items = items if isinstance(items, list) else []
    except (OSError, ValueError):
        items = []
    items.append({"chat": chat_id, "t": time.time()})
    _atomic_write(PROMPT_SENT_FILE, json.dumps({"sent": items[-300:]}) + "\n")


def sent_times(chat_id):
    """When prompts from the phone went into this chat (so its view can label them)."""
    try:
        d = json.load(open(PROMPT_SENT_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = d.get("sent") if isinstance(d, dict) else None
    return sorted(float(i["t"]) for i in (items or [])
                  if isinstance(i, dict) and i.get("chat") == chat_id and isinstance(i.get("t"), (int, float)))


def send_prompt(chat_id, text, files=None):
    """The phone's Send: check everything, then wait (at most PROMPT_WAIT) for the Kiro
    window that has the chat open to take it. Returns {"ok": True, "left"} or raises
    ValueError with what to show on the phone. `files`: pictures already uploaded for it."""
    text = (text if isinstance(text, str) else "").strip()
    if not text and not files:
        raise ValueError("Type a message first.")
    if len(text) > PROMPT_MAX_CHARS:
        raise ValueError(f"That's {len(text):,} characters; {PROMPT_MAX_CHARS:,} at most.")
    c = next((x for x in all_chats() if x["id"] == chat_id), None)
    if c is None:
        raise ValueError("That chat isn't on this Mac.")
    st = send_state(c)
    if st["show"] != "box":
        raise ValueError(st.get("note") or "This chat can't take a message from the phone.")
    if not st["can"]:
        raise ValueError(st["hint"])
    extra = attached_text(c, files)
    if not text and not extra:
        raise ValueError("Type a message first.")
    if extra:
        text = (text + "\n\n" + extra) if text else extra
    jid = secrets.token_hex(6)
    job = {"id": jid, "chat": c["id"], "project": c["projKey"], "path": c["projPath"], "text": text,
           "tried": set(), "offered_to": None, "offered_at": 0.0, "state": "offering", "error": None,
           "created": time.time(), "event": threading.Event()}
    with STATE.lock:
        STATE.jobs[jid] = job
    job["event"].wait(PROMPT_WAIT)
    with STATE.lock:
        if job["state"] == "offering":
            job["state"] = "failed"
            job["error"] = "Couldn't reach Kiro on the Mac. Is this chat open in a Kiro window?"
        state, error = job["state"], job["error"]
        if state == "failed":
            STATE.jobs.pop(jid, None)
    if state == "failed":
        raise ValueError(error)
    drop_draft(c["id"])   # sent: the draft has done its job
    return {"ok": True, "left": max(0, PROMPT_DAILY - prompts_used_today())}


def _norm_dir(p):
    return os.path.realpath(p).lower().rstrip("/") if p else ""


def ext_next(window, folders, ok):
    """A bridge asking for work. It gets at most one prompt, and only if no other window
    is trying it right now. Windows whose folder holds the chat's workspace go first."""
    now = time.time()
    folders = [f for f in (folders or []) if isinstance(f, str)][:20]
    with STATE.lock:
        STATE.bridges[window] = {"seen": now, "folders": [_norm_dir(f) for f in folders], "ok": bool(ok)}
        if not ok:
            return None
        live = {w: b for w, b in STATE.bridges.items() if now - b["seen"] <= BRIDGE_FRESH and b.get("ok")}
        for j in sorted(STATE.jobs.values(), key=lambda x: x["created"]):
            if j["state"] != "offering":
                continue
            if j["offered_to"] and now - j["offered_at"] > PROMPT_OFFER:
                j["tried"].add(j["offered_to"])       # that window never answered: next one
                j["offered_to"] = None
            if j["offered_to"] or window in j["tried"]:
                continue
            ws = _norm_dir(j["path"])
            def holds(b):
                return any(ws == f or ws.startswith(f + "/") for f in b["folders"] if f)
            first = [w for w, b in live.items() if w not in j["tried"] and holds(b)]
            if first and window not in first:
                continue
            j["offered_to"], j["offered_at"] = window, now
            return {"id": j["id"], "chatId": j["chat"], "text": j["text"]}
    return None


def ext_result(window, jid, outcome, reason=""):
    """A bridge reporting what Kiro did with a prompt it was given."""
    reason = mask(reason or "", 300)
    with STATE.lock:
        j = STATE.jobs.get(jid)
        if not j:
            return False
        if outcome == "accepted" and j["state"] == "offering":
            j["state"] = "accepted"
            _count_prompt()
            _record_sent(j["chat"])
            j["event"].set()
        elif outcome == "refused" and j["state"] == "offering":
            if "in-flight" in reason or "in flight" in reason:
                j["state"], j["error"] = "failed", "Kiro started working. Try again when it's done."
                j["event"].set()
            else:
                j["tried"].add(window)
                j["offered_to"] = None
                now = time.time()
                live = [w for w, b in STATE.bridges.items() if now - b["seen"] <= BRIDGE_FRESH and b.get("ok")]
                if all(w in j["tried"] for w in live):
                    j["state"] = "failed"
                    j["error"] = "None of the Kiro windows on the Mac has this chat open. Open it there."
                    j["event"].set()
        elif outcome in ("done", "failed"):
            j["state"] = "done" if outcome == "done" else "error"
            STATE.jobs.pop(jid, None)
        # tidy: finished prompts older than an hour
        for k, x in list(STATE.jobs.items()):
            if x["state"] != "offering" and time.time() - x["created"] > 3600:
                STATE.jobs.pop(k, None)
        return True


def ensure_ext_key():
    """The bridge's key (0600): a third secret, read only by the Kiro extension on this Mac."""
    try:
        k = open(EXTKEY_FILE).read().strip()
        if k:
            return k
    except OSError:
        pass
    k = secrets.token_hex(24)
    old = os.umask(0o077)
    try:
        with open(EXTKEY_FILE, "w") as fh:
            fh.write(k + "\n")
    finally:
        os.umask(old)
    return k


def decide(pid, decision):
    with STATE.lock:
        p = STATE.pending.get(pid)
        if not p:
            return False
        p["decision"] = "allow" if decision == "allow" else "deny"
        p["event"].set()
        return True


def hook_wait(command, session_id, cwd="", desc=""):
    """Called by the gate for one shell command. The command belongs to its chat's
    workspace; failing that, to the most specific workspace holding its folder.
    'pass' = that workspace's approvals are off, so Kiro's normal rules apply.
    Otherwise it waits for the phone: 'allow' | 'deny' | 'ask' (laptop prompt)."""
    chats = all_chats()
    c = find_chat(session_id, chats)
    keys = []
    if c:
        keys.append(c["projKey"])
    w = workspace_for_dir(cwd, known_workspaces(chats))
    if w and w not in keys:
        keys.append(w)
    ev = threading.Event()
    pid = secrets.token_hex(6)
    with STATE.lock:
        hit = [k for k in keys if k in STATE.on or k in STATE.arming]   # its chat's workspace first
        if not hit:
            if c is None and not (cwd or "").strip():
                return "ask"       # no chat and no folder: can't tell, so the laptop asks
            if any(time.time() - STATE.recent_off.get(k, 0) < RECENT_OFF_SECS for k in keys):
                return "ask"       # just switched off: the laptop asks
            return "pass"          # its workspace's approvals are off: Kiro's normal rules
        key = hit[0]
        if key in STATE.arming:
            # The gate ran for this command, so hooks run where it came from. Only
            # a chat of the workspace itself (or one we can't place, working in its
            # folder) arms it; its rules then become allow-everything.
            own = (c["projKey"] == key) if c else (w == key)
            if own:
                if enabled_path(key) is None:   # lapsed a moment ago
                    _turn_off_locked(key)
                    _keep_awake()
                    return "ask"
                _apply_allow_all_locked(key, STATE.arming[key])
        STATE.pending[pid] = {"command": command, "session_id": session_id, "project": key,
                              "created": time.time(), "event": ev, "decision": None,
                              "desc": desc if isinstance(desc, str) else ""}
    alert_approval(c, key)   # queued: never delays the wait below
    ev.wait(HOOK_TIMEOUT)
    with STATE.lock:
        p = STATE.pending.pop(pid, None)
    return (p and p.get("decision")) or "ask"


def _norm_sid(s):
    return (s or "").lower().replace("sess_", "")


def find_chat(session_id, chats):
    """The chat a hook session_id belongs to, or None."""
    n = _norm_sid(session_id)
    if not n:
        return None
    for c in chats:
        cn = _norm_sid(c["id"])
        if cn and (cn == n or cn.endswith(n) or n.endswith(cn)):
            return c
    return None


def resolve_chat(session_id, chats):
    """Map a hook session_id to a chat (id, title)."""
    c = find_chat(session_id, chats)
    return (c["id"], c["title"]) if c else (None, "a chat")


def pending_snapshot():
    with STATE.lock:
        return bool(active_keys()), [(k, dict(command=v["command"], session_id=v.get("session_id", ""),
                                              project=v.get("project"), created=v["created"], desc=v.get("desc", "")))
                                     for k, v in sorted(STATE.pending.items(), key=lambda kv: kv[1]["created"])]


def state_json(chats=None):
    if chats is None:
        chats = all_chats()
    with STATE.lock:
        on = sorted(active_keys())
        arming = sorted(STATE.arming)
    approvals, snap = pending_snapshot()
    pend = []
    now = time.time()
    for k, v in snap:
        c = find_chat(v["session_id"], chats)
        cid, title = (c["id"], c["title"]) if c else (None, "a chat")
        ppath = (c["projPath"] if c else "") or enabled_path(v.get("project")) or ""
        pend.append({"id": k, "command": mask(v["command"], 1000), "ago": ago(v["created"]),
                     "chatId": cid, "chatTitle": title, "project": v.get("project"),
                     "projectName": project_name(ppath) if ppath else "",
                     "desc": mask(v.get("desc") or "", 200),   # Kiro's own line about the command
                     # seconds before the gate gives up on the phone and the laptop asks
                     "left": max(0, int(round(HOOK_TIMEOUT - (now - v["created"]))))})
    with STATE.lock:
        prompt_on = sorted(STATE.prompt_on)
        promptable = sorted(k for k in STATE.prompt_enabled if prompt_enabled_path(k) is not None)
    return {"approvals": approvals, "on": on, "arming": arming, "pending": pend,
            "promptOn": prompt_on, "promptable": promptable,
            "promptLeft": max(0, PROMPT_DAILY - prompts_used_today())}


def install_hook():
    if NO_HOOK:
        return "skipped"
    try:
        os.makedirs(HOOK_DIR, exist_ok=True)
        want = json.dumps(HOOK_JSON, indent=2)
        cur = open(HOOK_FILE).read() if os.path.exists(HOOK_FILE) else None
        if cur != want:
            with open(HOOK_FILE, "w") as f:
                f.write(want)
            return "installed"
        return "present"
    except OSError as e:
        return f"failed ({e})"


def restore_on_exit():
    try:
        all_off()
    except Exception:
        pass


def recover_after_crash():
    """Restore every rules file a previous run left on allow-everything."""
    files = set()
    if PERMISSIONS_FILE and os.path.exists(PERMISSIONS_FILE + ".kpbak"):
        files.add(PERMISSIONS_FILE)
    try:
        for h in os.listdir(WSROOTS):
            p = os.path.join(WSROOTS, h, "permissions.yaml")
            if os.path.exists(p + ".kpbak"):
                files.add(p)
    except OSError:
        pass
    for p in sorted(files):
        made_file = os.path.getsize(p + ".kpbak") == 0
        allow_all_off(p)
        if made_file and p != PERMISSIONS_FILE:
            try:
                os.rmdir(os.path.dirname(p))   # a folder we had to create, if nothing else is in it
            except OSError:
                pass
    return sorted(files)


# ---------------------------------------------------------------------------
# phone alerts (ntfy)
#
# The moment a command starts waiting for the phone, and whenever a chat in a
# workspace whose approvals are on finishes, asks you something, stops on an
# error, waits on a laptop prompt or goes quiet mid-turn, one alert goes to the
# private ntfy channel. Sending runs on its own thread, so a slow or failed alert
# never holds up an approval.
# ---------------------------------------------------------------------------

ALERTS = queue.Queue()
WATCH = {}          # chat id -> what the watcher last saw (only its own thread touches it)
TUNNEL = {"url": "", "pending": "", "since": 0.0}   # the quick tunnel's address while it's up
TOPIC_RE = re.compile(r"[A-Za-z0-9_-]{16,64}")


def _notify_conf():
    try:
        d = json.loads(open(NOTIFY_FILE, encoding="utf-8").read())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def ntfy_topic():
    """The private channel name while alerts are on, else ""."""
    d = _notify_conf()
    t = d.get("topic")
    return t if (d.get("on") and isinstance(t, str) and TOPIC_RE.fullmatch(t)) else ""


def _ntfy_context():
    ctx = ssl.create_default_context()
    if os.path.exists(NTFY_CAFILE):
        try:
            ctx.load_verify_locations(NTFY_CAFILE)
            # A company's inspection certificate can fail Python's extra-strict
            # format checks (on by default since 3.13) even though macOS accepts
            # it. The signature chain and the host name are still checked.
            ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
        except (OSError, ssl.SSLError):
            pass
    return ctx


def _ntfy_open(req):
    ctx = _ntfy_context() if NTFY_SERVER.startswith("https://") else None
    return urllib.request.urlopen(req, timeout=10, context=ctx)


def _why(e):
    r = getattr(e, "reason", None)
    return str(r if r is not None else e)[:200]


def _post_alert(topic, a):
    msg = {"topic": topic, "title": a["title"], "message": a["message"], "priority": a["priority"]}
    if a.get("click"):
        msg["click"] = a["click"]
    req = urllib.request.Request(NTFY_SERVER + "/", data=json.dumps(msg).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    with _ntfy_open(req) as r:
        r.read()


def _outside_open(req, timeout=10):
    """An https request using the certificates this Mac trusts (see NTFY_CAFILE)."""
    return urllib.request.urlopen(req, timeout=timeout, context=_ntfy_context())


def app_link(chat_id=None):
    """Where an alert's tap goes: the tunnel address while it's up (works from
    anywhere), else this network's address, opened in Chrome (OPEN_IN)."""
    base = TUNNEL["url"] or f"http://{lan_ip()}:{PORT}"
    return OPEN_IN + base + "/" + (f"?open={quote(chat_id, safe='')}" if chat_id else "")


def alert(title, message, priority=4, chat_id=None):
    """Queue one alert; its link opens that chat. Does nothing while alerts are off."""
    if not ntfy_topic():
        return False
    ALERTS.put({"title": title, "message": message, "priority": priority, "click": app_link(chat_id)})
    return True


def _alert_loop():
    while True:
        a = ALERTS.get()
        topic = ntfy_topic()
        if not topic:
            continue
        for attempt in (1, 2):
            try:
                _post_alert(topic, a)
                break
            except Exception as e:
                if attempt == 2:
                    print(f"  alert not sent: {_why(e)}", flush=True)
                else:
                    time.sleep(3)


def alert_name(c):
    """How an alert names a chat: its workspace, then its title."""
    t = mask(c["title"], 80)
    return f'{project_name(c["projPath"])} · {t}' if c["projPath"] else t


def alert_approval(c, key):
    if c:
        alert(alert_name(c), "Needs your approval", 5, c["id"])
    else:
        alert(project_name(enabled_path(key) or ""), "Needs your approval", 5)


def chat_moment(lines):
    """What the watcher needs from a chat's recent lines: its last finished turn
    (id, why it ended, the last reply), whether a turn is running, when it last
    wrote anything, and its unanswered laptop prompts."""
    end_id = stop = None
    say = reply = ""
    in_turn = False
    last_ts = None
    prompts = set()
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        p = row.get("payload") or {}
        t = p.get("type")
        ts = parse_ts(row.get("timestamp"))
        if ts:
            last_ts = ts
        if t == "turn_start":
            in_turn, say = True, ""
        elif t == "assistant" and p.get("operationType") == "Say":
            say = str(p.get("content") or "")
        elif t == "turn_end":
            in_turn = False
            stop = p.get("stopReason") or "end_turn"
            end_id = row.get("id") or f'{row.get("timestamp")}|{stop}'
            reply = say
            prompts.clear()
        elif t == "pending_interaction" and p.get("interactionType") in ("tool_approval", "user_input"):
            if p.get("toolCallId"):
                prompts.add(p.get("toolCallId"))
        elif t == "interaction_resolved":
            prompts.discard(p.get("toolCallId"))
    return {"end": end_id, "stop": stop, "reply": reply, "in_turn": in_turn,
            "last_ts": last_ts, "prompts": prompts}


def finish_message(m, status):
    """An alert's text for a turn that just ended, or None when you stopped it."""
    stop = m["stop"]
    if stop == "cancelled":
        return None
    if stop == "error":
        return "Stopped on an error."
    if stop != "end_turn":
        return f"Stopped ({mask(stop, 40)})."
    reply = (m["reply"] or "").strip()
    if status == "waiting_on_user" or reply.endswith("?"):
        return "Is asking you something."
    if len(reply) < 2:
        return "Ended without a reply."
    return "Finished. Its reply is waiting."


def watch_once():
    """One pass over the chats of workspaces whose approvals are on. A chat seen
    for the first time is only recorded, so switching a workspace on, or
    restarting the server, never replays old news."""
    on = active_keys()
    if not on or not ntfy_topic():
        WATCH.clear()
        return
    now = datetime.now(timezone.utc)
    live = set()
    for c in all_chats():
        if c["projKey"] not in on:
            continue
        live.add(c["id"])
        m = chat_moment(tail_lines(c["messages"]))
        w = WATCH.get(c["id"])
        if w is None:
            WATCH[c["id"]] = {"end": m["end"], "prompts": set(m["prompts"]), "quiet": False}
            continue
        if m["end"] and m["end"] != w["end"]:
            w["end"] = m["end"]
            msg = finish_message(m, c.get("status"))
            if msg:
                alert(alert_name(c), msg, 4, c["id"])
        if m["prompts"] - w["prompts"]:
            alert(alert_name(c), "Waiting for an approval on the laptop.", 4, c["id"])
        w["prompts"] = set(m["prompts"])
        quiet = bool(m["in_turn"] and m["last_ts"]
                     and (now - m["last_ts"]).total_seconds() >= QUIET_MIN * 60)
        if quiet and not w["quiet"]:
            mins = max(1, int(round(QUIET_MIN)))
            alert(alert_name(c), f"Has been quiet for {mins} minute{'s' if mins != 1 else ''}.", 4, c["id"])
        w["quiet"] = quiet
    for k in list(WATCH):
        if k not in live:
            WATCH.pop(k, None)


def _watch_loop():
    while True:
        try:
            watch_once()
        except Exception:
            pass
        time.sleep(NOTIFY_POLL)


def _tunnel_hostname():
    """The quick tunnel's hostname from its local status page, or "" when it isn't running."""
    if not TUNNEL_STATUS:
        return ""
    try:
        with urllib.request.urlopen(TUNNEL_STATUS + "/quicktunnel", timeout=3) as r:
            h = str(json.loads(r.read().decode("utf-8") or "{}").get("hostname") or "").strip().lower()
    except Exception:
        return ""
    return h if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", h) else ""


def _answers(url):
    """Whether the app answers at a tunnel address yet (a new name takes a minute or so)."""
    try:
        with _outside_open(urllib.request.Request(url + "/healthz")) as r:
            return r.status == 200
    except Exception:
        return False


def tunnel_check():
    """Follow the quick tunnel's address, and alert the phone once when it's new:
    after it answers, or after TUNNEL_WAIT seconds at the latest."""
    h = _tunnel_hostname()
    url = ("https://" + h) if h else ""
    TUNNEL["url"] = url
    if not url:
        return
    try:
        last = json.loads(open(TUNNEL_FILE, encoding="utf-8").read()).get("url")
    except (OSError, ValueError, AttributeError):
        last = None
    if url == last:
        TUNNEL["pending"] = ""
        return
    if TUNNEL["pending"] != url:
        TUNNEL["pending"], TUNNEL["since"] = url, time.time()
    if TUNNEL_WAIT > 0 and time.time() - TUNNEL["since"] < TUNNEL_WAIT and not _answers(url):
        return     # not answering yet: try again next time
    _atomic_write(TUNNEL_FILE, json.dumps({"url": url, "since": int(time.time())}) + "\n")
    TUNNEL["pending"] = ""
    alert("Kiro Phone · new address", "The tunnel restarted. Tap to sign in at its new address.", 4)


def _tunnel_loop():
    while True:
        try:
            tunnel_check()
        except Exception:
            pass
        time.sleep(TUNNEL_POLL)


def _mac_certs():
    """This Mac's certificates as PEM text: Apple's roots, the System keychain and
    the keychains in the user's search list."""
    found = []
    for args in (["/usr/bin/security", "find-certificate", "-a", "-p",
                  "/System/Library/Keychains/SystemRootCertificates.keychain"],
                 ["/usr/bin/security", "find-certificate", "-a", "-p", "/Library/Keychains/System.keychain"],
                 ["/usr/bin/security", "find-certificate", "-a", "-p"]):
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            continue
        found.extend(re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", r.stdout, re.S))
    return list(dict.fromkeys(found))


def _ntfy_check():
    """None if the alert service answers over a verified connection, else why not."""
    try:
        with _ntfy_open(urllib.request.Request(NTFY_SERVER + "/v1/health")) as r:
            r.read()
        return None
    except Exception as e:
        return _why(e)


def notify_setup(action):
    """Mac only. `approvals notify`: alerts on (a new private channel the first
    time), and a test alert. `approvals notify off`: alerts off, channel kept."""
    d = _notify_conf()
    topic = d.get("topic") if isinstance(d.get("topic"), str) and TOPIC_RE.fullmatch(d.get("topic")) else ""
    if action == "off":
        if topic:
            _atomic_write(NOTIFY_FILE, json.dumps({"topic": topic, "on": False}) + "\n")
        return {"on": False, "message": "Phone alerts are off. `approvals notify` turns them back on, "
                                        "on the same channel."}
    new = not topic
    if new:
        topic = "kp-" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(20))
    _atomic_write(NOTIFY_FILE, json.dumps({"topic": topic, "on": True}) + "\n")   # 0600, like the keys
    why = _ntfy_check()
    if why and "CERTIFICATE_VERIFY_FAILED" in why and NTFY_SERVER.startswith("https://"):
        pems = _mac_certs()
        if pems:
            _atomic_write(NTFY_CAFILE, "\n".join(pems) + "\n")
            why = _ntfy_check()
    sent = False
    if not why:
        try:
            _post_alert(topic, {"title": "Kiro Phone", "priority": 4, "click": app_link(),
                                "message": "Alerts are working. You'll get one whenever a chat needs you."})
            sent = True
        except Exception as e:
            why = _why(e)
    head = ("Phone alerts are on. A test alert was just sent to your phone." if sent else
            "Phone alerts are on, but the test alert couldn't be sent: " + (why or "unknown error"))
    lines = [head, "", "Your private alert channel" + (" (new):" if new else ":"), "", "    " + topic, "",
             "On your phone, once: install ntfy from the Play Store, tap +, type the name",
             "above, turn on Instant delivery, then tap Subscribe.",
             "Alerts come only from workspaces whose approvals are on.",
             "Keep the name private: anyone who has it can read your alerts.",
             "Turn alerts off with: approvals notify off"]
    return {"on": True, "new": new, "sent": sent, "error": why, "message": "\n".join(lines)}


# ---------------------------------------------------------------------------
# token + icons
# ---------------------------------------------------------------------------

def ensure_token():
    try:
        tok = open(TOKEN_FILE).read().strip()
        if tok:
            return tok
    except OSError:
        pass
    tok = secrets.token_hex(24)
    old = os.umask(0o077)
    try:
        with open(TOKEN_FILE, "w") as fh:
            fh.write(tok + "\n")
    finally:
        os.umask(old)
    return tok


def _png(size, rgba):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    r, g, b, a = rgba
    row = bytes((r, g, b, a)) * size
    raw = b"".join(b"\x00" + row for _ in range(size))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def ensure_icons():
    os.makedirs(WEB, exist_ok=True)
    for size in (192, 512):
        path = os.path.join(WEB, f"icon-{size}.png")
        if not os.path.exists(path):
            with open(path, "wb") as fh:
                fh.write(_png(size, (11, 14, 19, 255)))


# ---------------------------------------------------------------------------
# http
# ---------------------------------------------------------------------------

TOKEN = ""
MACKEY = ""
EXTKEY = ""


def ensure_mac_key():
    """A second secret, kept on the Mac (0600) for the approvals script. The
    phone never gets it, so the phone can't enable a workspace or extend a week."""
    try:
        k = open(MACKEY_FILE).read().strip()
        if k:
            return k
    except OSError:
        pass
    k = secrets.token_hex(24)
    old = os.umask(0o077)
    try:
        with open(MACKEY_FILE, "w") as fh:
            fh.write(k + "\n")
    finally:
        os.umask(old)
    return k


# ---------------------------------------------------------------------------
# off-network access key (guards tunnel requests only)
# ---------------------------------------------------------------------------

def _key_hash(key):
    # Normalise away spaces, hyphens and case so the phone matches however it's
    # typed (the key is shown grouped as XXXX-XXXX-..., but plain works too).
    cleaned = re.sub(r"[^A-Za-z0-9]", "", key or "").upper()
    return hashlib.sha256(("kp-access:" + cleaned).encode("utf-8")).hexdigest()


def _read_access_key():
    """The current key record, or None. Shape: {kid, hash, created, expires}."""
    try:
        rec = json.loads(open(ACCESS_KEY_FILE).read())
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict) or not rec.get("hash") or not rec.get("kid"):
        return None
    return rec


def generate_access_key():
    """Mac only. Mint a fresh off-network key, store just its hash, and return
    the plaintext this once. It replaces any earlier key, so a phone still
    logged in under the old one is logged out (its unlock cookie names an old
    key id that no longer matches)."""
    key = "-".join("".join(secrets.choice(ACCESS_KEY_ALPHABET) for _ in range(4)) for _ in range(4))
    now = int(time.time())
    rec = {"kid": secrets.token_hex(4), "hash": _key_hash(key),
           "created": now, "expires": now + int(ACCESS_KEY_TTL)}
    old = os.umask(0o077)
    try:
        _atomic_write(ACCESS_KEY_FILE, json.dumps(rec))
    finally:
        os.umask(old)
    return {"key": key, "kid": rec["kid"], "expires": rec["expires"]}


def check_access_key(supplied):
    """The current key record if `supplied` matches it and it hasn't lapsed, else None."""
    supplied = (supplied or "").strip()
    if not supplied:
        return None
    rec = _read_access_key()
    if not rec or int(rec.get("expires", 0)) <= int(time.time()):
        return None
    return rec if hmac.compare_digest(_key_hash(supplied), str(rec["hash"])) else None


def _unlock_sig(kid, expires):
    """A signature only this server can make: tied to the login token (so the
    unlock cookie can't be forged) and to the key id (so a new key voids it)."""
    return hmac.new(TOKEN.encode("utf-8"), f"{kid}.{expires}".encode("utf-8"),
                    hashlib.sha256).hexdigest()[:32]


def mint_unlock_cookie(rec):
    max_age = max(1, int(rec["expires"]) - int(time.time()))
    val = f'{rec["kid"]}.{rec["expires"]}.{_unlock_sig(rec["kid"], rec["expires"])}'
    return f"kp_unlock={val}; Path=/; Max-Age={max_age}; SameSite=Strict; HttpOnly"


def _hours_label(secs):
    if secs >= 3600:
        return f"{int(round(secs / 3600.0))}h left"
    return f"{max(1, int(round(secs / 60.0)))}m left"


def access_key_status():
    rec = _read_access_key()
    if not rec:
        return {"active": False, "left": None, "expires": None}
    left = int(rec["expires"]) - int(time.time())
    if left <= 0:
        return {"active": False, "left": "expired", "expires": rec["expires"]}
    return {"active": True, "left": _hours_label(left), "expires": rec["expires"]}


CTYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
}

# A request carrying any of these came in through a tunnel/proxy (ngrok,
# Cloudflare), i.e. from off this network. A direct LAN or localhost request
# sets none of them, so the key gate below never fires at home.
FORWARD_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto",
                   "Forwarded", "Cf-Connecting-Ip", "Cf-Ray", "Ngrok-Trace-Id")


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "KiroPhone/0.2"

    def log_message(self, *a):
        pass

    def _token_ok(self):
        q = parse_qs(urlparse(self.path).query)
        supplied = q.get("token", [None])[0]
        if supplied is None:
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                supplied = auth[7:].strip()
        if supplied is None:
            cookie = self.headers.get("Cookie", "")
            m = re.search(r"kp_token=([A-Za-z0-9_\-]+)", cookie)
            supplied = m.group(1) if m else ""
        return bool(supplied) and hmac.compare_digest(supplied, TOKEN)

    def _remote(self):
        """True when the request reached us through a tunnel (off this network)."""
        return any(self.headers.get(h) for h in FORWARD_HEADERS)

    def _unlocked(self):
        """True when this phone holds a valid, unexpired unlock cookie for the
        current key. A newly minted key (different kid) makes old cookies fail."""
        cookie = self.headers.get("Cookie", "")
        m = re.search(r"kp_unlock=([A-Za-z0-9._\-]+)", cookie)
        if not m:
            return False
        parts = m.group(1).split(".")
        if len(parts) != 3:
            return False
        kid, expires, sig = parts
        rec = _read_access_key()
        if not rec or str(rec["kid"]) != kid or str(rec["expires"]) != expires:
            return False
        if int(rec["expires"]) <= int(time.time()):
            return False
        return hmac.compare_digest(sig, _unlock_sig(kid, expires))

    def _locked_out(self):
        """Off-network and not yet unlocked with the key. Never true on the LAN."""
        return self._remote() and not self._unlocked()

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n) if n > 0 else b""
            return json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, OSError):
            return {}

    def _upload(self):
        """POST /api/upload?chat=<id>: one picture as the body, its name in X-File-Name."""
        chat_id = parse_qs(urlparse(self.path).query).get("chat", [""])[0]
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = 0
        if n <= 0:
            return self._send(400, json.dumps({"error": "No picture came through."}))
        if n > UPLOAD_MAX:
            if n <= 4 * UPLOAD_MAX:   # read it off the line so the phone gets the answer
                left = n
                while left > 0:
                    got = self.rfile.read(min(65536, left))
                    if not got:
                        break
                    left -= len(got)
            self.close_connection = True
            return self._send(413, json.dumps({"error": f"That picture is over {UPLOAD_MAX // (1024 * 1024)} MB."}))
        data = self.rfile.read(n)
        try:
            r = save_upload(chat_id, unquote(self.headers.get("X-File-Name", "") or ""), data)
        except ValueError as e:
            return self._send(400, json.dumps({"error": str(e)}))
        except OSError:
            return self._send(500, json.dumps({"error": "Couldn't save the picture on the Mac."}))
        return self._send(200, json.dumps(r))

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if "Cache-Control" not in (extra or {}):
            self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/healthz":
            return self._send(200, "ok", "text/plain")
        if not self._token_ok():
            if path in ("/", "/index.html"):
                # Not signed in at this address (or in this browser) yet: the page
                # with a box to paste the sign-in token, or an old sign-in link.
                try:
                    return self._send(401, open(os.path.join(WEB, "signin.html"), "rb").read(), CTYPES[".html"])
                except OSError:
                    pass
            return self._send(401, "<h1>Kiro Phone</h1><p>Add ?token=... to the URL.</p>", "text/html; charset=utf-8")

        locked = self._locked_out()

        if path in ("/", "/index.html"):
            q = parse_qs(urlparse(self.path).query)
            extra = {}
            if q.get("token"):
                extra["Set-Cookie"] = f"kp_token={TOKEN}; Path=/; Max-Age=2592000; SameSite=Strict; HttpOnly"
            page = "locked.html" if locked else "index.html"
            try:
                body = open(os.path.join(WEB, page), "rb").read()
            except OSError:
                return self._send(500, f"missing {page}", "text/plain")
            return self._send(200, body, CTYPES[".html"], extra)

        # Off-network and still locked: the key screen is all that is served.
        if locked:
            return self._send(403, json.dumps({"error": "locked"}))

        if path == "/api/projects":
            return self._send(200, json.dumps({"projects": projects_list(), "kiro": kiro_info()}))
        if path == "/api/chats":
            q = parse_qs(urlparse(self.path).query)
            key = q.get("project", [None])[0] or MAIN_KEY
            folders, assigns = load_folders(key)
            enabled = enabled_path(key) is not None
            return self._send(200, json.dumps({
                "chats": chat_list(assigns, key), "folders": folders,
                "foldersAvailable": folders_available(),
                "project": {"key": key, "approvable": enabled, "left": left_label(key) if enabled else None},
                "state": state_json()}))
        if path == "/api/chat":
            q = parse_qs(urlparse(self.path).query)
            cid = q.get("id", [""])[0]
            detail = chat_detail(cid)
            if detail is None:
                return self._send(404, json.dumps({"error": "not found"}))
            c = next((x for x in all_chats() if x["id"] == detail["id"]), None)
            mark_seen(detail["id"], detail.get("finish"))   # opened on the phone: no longer a New reply
            dr = get_drafts().get(detail["id"])
            detail = dict(detail, send=send_state(c) if c else {"show": "none"},
                          draft=(dr.get("text") if isinstance(dr, dict) else "") or "")
            return self._send(200, json.dumps(detail))
        if path == "/api/artifacts":
            # the picture button's list: everything the chat made that the phone can show
            q = parse_qs(urlparse(self.path).query)
            detail = chat_detail(q.get("chat", [""])[0])
            if detail is None:
                return self._send(404, json.dumps({"error": "not found"}))
            linked = [r["id"] for it in detail["timeline"] for r in it.get("renders", ())]
            items = [{"id": a["id"], "title": a["title"], "kind": a["kind"], "format": a["format"],
                      "when": art_when(a["at"])} for a in chat_renders(detail["id"], linked)]
            return self._send(200, json.dumps({"chat": detail["id"], "items": items}))
        if path == "/api/artifact":
            # one render's file, by its id: a picture or a write-up's text
            q = parse_qs(urlparse(self.path).query)
            a = find_artifact(q.get("id", [""])[0])
            if a is None:
                return self._send(404, json.dumps({"error": "not found"}))
            try:
                if not os.path.isfile(a["path"]):
                    return self._send(404, json.dumps({"error": "not found"}))
                if os.path.getsize(a["path"]) > ARTIFACT_MAX:
                    return self._send(413, json.dumps({"error": "too big for the phone"}))
                with open(a["path"], "rb") as fh:
                    data = fh.read()
            except OSError:
                return self._send(404, json.dumps({"error": "not found"}))
            if a["kind"] == "picture":
                ctype, ext = PICTURE_TYPES[a["format"]], a["format"]
            elif a["format"] in ("md", "markdown"):
                ctype, ext = "text/markdown; charset=utf-8", "md"
            else:
                ctype, ext = "text/plain; charset=utf-8", "txt"
            name = re.sub(r"[^A-Za-z0-9 ._()-]+", "", a["title"]).strip()[:80] or "render"
            return self._send(200, data, ctype, {
                "Content-Security-Policy": ART_CSP,
                "Cache-Control": "private, max-age=86400",   # a render never changes under its id
                "Content-Disposition": 'inline; filename="%s.%s"' % (name, ext)})
        if path == "/api/state":
            return self._send(200, json.dumps(state_json()))

        safe = os.path.normpath(path).lstrip("/")
        full = os.path.join(WEB, safe)
        if os.path.commonpath([WEB, os.path.abspath(full)]) == WEB and os.path.isfile(full):
            ext = os.path.splitext(full)[1]
            return self._send(200, open(full, "rb").read(), CTYPES.get(ext, "application/octet-stream"))
        return self._send(404, "not found", "text/plain")

    def _mac_ok(self):
        """The Mac-only key, and only from this Mac directly: never through a
        tunnel (a tunnelled request also looks like localhost, so block it by
        the forwarding headers too)."""
        if self._remote() or self.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        auth = self.headers.get("Authorization", "")
        supplied = auth[7:].strip() if auth.startswith("Bearer ") else ""
        return bool(supplied) and bool(MACKEY) and hmac.compare_digest(supplied, MACKEY)

    def _mac(self, path, body):
        try:
            if path == "/mac/enable":
                r = enable_workspace(body.get("target"), str(body.get("cwd") or ""), body.get("days"))
            elif path == "/mac/disable":
                r = disable_workspace(body.get("target"), str(body.get("cwd") or ""))
            elif path == "/mac/status":
                r = mac_status()
            elif path == "/mac/key":
                r = generate_access_key()
            elif path == "/mac/notify":
                r = notify_setup(str(body.get("action") or "on"))
            elif path == "/mac/prompt/enable":
                r = enable_prompting(body.get("target"), str(body.get("cwd") or ""), body.get("days"))
            elif path == "/mac/prompt/disable":
                r = disable_prompting(body.get("target"), str(body.get("cwd") or ""))
            elif path == "/mac/prompt/status":
                r = prompting_status()
            else:
                return self._send(404, json.dumps({"error": "not found"}))
        except ValueError as e:
            return self._send(400, json.dumps({"error": str(e)}))
        return self._send(200, json.dumps(r))

    def _ext_ok(self):
        """The Kiro Phone bridge (a Kiro extension on this Mac): its own key, and only
        from this Mac directly, never through a tunnel."""
        if self._remote() or self.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        auth = self.headers.get("Authorization", "")
        supplied = auth[7:].strip() if auth.startswith("Bearer ") else ""
        return bool(supplied) and bool(EXTKEY) and hmac.compare_digest(supplied, EXTKEY)

    def _ext(self, path, body):
        window = str(body.get("window") or "")[:64]
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", window):
            return self._send(400, json.dumps({"error": "bad window id"}))
        if path == "/ext/next":
            folders = body.get("folders") if isinstance(body.get("folders"), list) else []
            job = ext_next(window, folders, bool(body.get("ok")))
            return self._send(200, json.dumps({"job": job}))
        if path == "/ext/result":
            ok = ext_result(window, str(body.get("id") or ""), str(body.get("outcome") or ""),
                            str(body.get("reason") or ""))
            return self._send(200, json.dumps({"ok": ok}))
        return self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        path = urlparse(self.path).path
        if path.startswith("/mac/"):
            if not self._mac_ok():
                return self._send(403, json.dumps({"error": "Mac only"}))
            return self._mac(path, self._read_body())
        if path.startswith("/ext/"):
            if not self._ext_ok():
                return self._send(403, json.dumps({"error": "Mac only"}))
            return self._ext(path, self._read_body())
        if path == "/api/signin":
            # The sign-in page posts the pasted token here: the one phone request
            # that doesn't need it already. The right token gets the usual 30-day
            # cookie; off this network the key screen still comes next.
            supplied = str(self._read_body().get("token") or "").strip()
            if supplied and TOKEN and hmac.compare_digest(supplied.encode("utf-8"), TOKEN.encode("utf-8")):
                cookie = f"kp_token={TOKEN}; Path=/; Max-Age=2592000; SameSite=Strict; HttpOnly"
                return self._send(200, json.dumps({"ok": True}), extra={"Set-Cookie": cookie})
            return self._send(403, json.dumps({"ok": False, "error": "That isn't your sign-in token."}))
        if not self._token_ok():
            return self._send(401, json.dumps({"error": "unauthorized"}))
        if path == "/api/upload":   # a picture's raw bytes, not JSON
            if self._locked_out():
                return self._send(403, json.dumps({"error": "locked"}))
            return self._upload()
        body = self._read_body()
        # The off-network key screen posts here; allowed even while locked.
        if path == "/api/unlock":
            rec = check_access_key(str(body.get("key", "")))
            if not rec:
                return self._send(403, json.dumps({"ok": False, "error": "That key is wrong or has expired."}))
            return self._send(200, json.dumps({"ok": True}), extra={"Set-Cookie": mint_unlock_cookie(rec)})
        if path == "/api/disconnect":
            # Log out: drop the unlock cookie so this phone is back at the key
            # screen. The tunnel stays up and approvals are left exactly as they
            # are, so logging back in with the key resumes approving.
            clear = "kp_unlock=; Path=/; Max-Age=0; SameSite=Strict; HttpOnly"
            return self._send(200, json.dumps({"loggedOut": True}), extra={"Set-Cookie": clear})
        if self._locked_out():
            return self._send(403, json.dumps({"error": "locked"}))
        if path == "/api/approvals":
            key = str(body.get("project") or "")
            if not key:   # a page from before per-workspace approvals: make it reload
                return self._send(400, json.dumps({"error": "Reload the app."}))
            on = set_project_approvals(key, bool(body.get("on")))
            return self._send(200, json.dumps({"project": key, "on": on, "approvals": on}))
        if path == "/api/prompting":
            key = str(body.get("project") or "")
            if not key:
                return self._send(400, json.dumps({"error": "Reload the app."}))
            on = set_prompting(key, bool(body.get("on")))
            return self._send(200, json.dumps({"project": key, "on": on}))
        if path == "/api/prompt":
            # Sent only from the app's own page (same-origin JSON); the sign-in cookie
            # is SameSite=Strict, so another site can't post here as the phone.
            try:
                r = send_prompt(str(body.get("chatId") or ""), body.get("text"), body.get("files"))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/api/draft":
            try:
                r = save_draft(str(body.get("chatId") or ""), body.get("text"))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/api/decide":
            ok = decide(str(body.get("id", "")), body.get("decision"))
            return self._send(200, json.dumps({"ok": ok}))
        if path == "/api/move":
            try:
                r = move_chat(str(body.get("chatId", "")), body.get("folderId") or None)
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/api/folder":
            try:
                r = make_folder(str(body.get("chatId", "")), body.get("name"))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/api/folder/undo":
            try:
                r = undo_make_folder(str(body.get("chatId", "")), str(body.get("folderId", "")),
                                     body.get("prevFolderId") or None)
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/hook":
            action = hook_wait(str(body.get("command", "")), str(body.get("session_id", "")),
                               str(body.get("cwd", "")), str(body.get("description") or "")[:200])
            return self._send(200, json.dumps({"action": action}))
        return self._send(404, json.dumps({"error": "not found"}))

    do_HEAD = do_GET


class ThreadingServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    # The phone's polls arrive in bursts, and through a tunnel each is a new
    # connection. The default queue of 5 overflowed on 7 Dec ("connection reset").
    request_queue_size = 128


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.168.1.1", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main():
    global TOKEN, MACKEY, EXTKEY
    # Take the port before touching anything. If a Kiro Phone server already runs,
    # stop here: putting rules back and deleting the flag file below would undo its
    # approvals while its phone still showed them on.
    try:
        httpd = ThreadingServer(("0.0.0.0", PORT), Handler)
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            sys.stderr.write(f"Kiro Phone is already running on port {PORT}, or another program uses it. "
                             "Nothing was changed.\n")
        else:
            sys.stderr.write(f"Kiro Phone couldn't use port {PORT} ({e}). Nothing was changed.\n")
        sys.exit(1)
    os.makedirs(WEB, exist_ok=True)
    TOKEN = ensure_token()
    MACKEY = ensure_mac_key()
    EXTKEY = ensure_ext_key()
    ensure_icons()

    # Recover from a crash that left any workspace on allow-everything.
    recovered = recover_after_crash()
    try:
        os.unlink(FLAG_FILE)
    except OSError:
        pass
    with STATE.lock:
        STATE.enabled = load_enabled()
        STATE.prompt_enabled = load_prompt_enabled()   # enables survive a restart; every switch starts off
    expire_check()
    threading.Thread(target=_expiry_loop, name="expiry", daemon=True).start()
    threading.Thread(target=_alert_loop, name="alerts", daemon=True).start()
    threading.Thread(target=_watch_loop, name="watch", daemon=True).start()
    threading.Thread(target=_tunnel_loop, name="tunnel", daemon=True).start()

    hook_state = install_hook()
    atexit.register(restore_on_exit)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: (restore_on_exit(), os._exit(0)))

    ip = lan_ip()
    print("Kiro Phone")
    print(f"  on this Mac:   http://127.0.0.1:{PORT}/?token={TOKEN}")
    print(f"  on your phone: http://{ip}:{PORT}/?token={TOKEN}   (same wifi)")
    print(f"  gate hook: {hook_state}  (approvals start OFF; your laptop is normal)")
    if recovered:
        print(f"  restored {len(recovered)} rules file(s) a previous run left on allow-everything")
    with STATE.lock:
        en = ", ".join(f'{e["name"]} ({left_label(k)})' for k, e in STATE.enabled.items()) or "none"
    mw = (project_name(MAIN_PATH) + " (always enabled)") if MAIN_PATH else "none (see local.json in the README)"
    print(f"  main workspace: {mw}")
    kv = kiro_version()
    print(f"  Kiro: {kv or 'not found in Applications'}"
          + ("" if not kv or kv == TESTED_KIRO else f"  (Kiro Phone was tested with {TESTED_KIRO})"))
    if not folders_available():
        print("  Session Folders: not installed (the phone leaves out folders)")
    print(f"  enabled from the Mac: {en}")
    print(f"  phone alerts: {'on' if ntfy_topic() else 'off (set up with: approvals notify)'}")
    with STATE.lock:
        pe = ", ".join(f'{e["name"]} ({prompt_left_label(k)})' for k, e in STATE.prompt_enabled.items()) or "none"
    print(f"  enabled for prompting: {pe}  (Prompting starts OFF)")
    print("  Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        restore_on_exit()
        print("\nstopped.")


if __name__ == "__main__":
    main()
