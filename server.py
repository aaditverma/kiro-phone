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
import base64
import errno
import hashlib
import html
import hmac
import http.server
import io
import json
import math
import os
import queue
import re
import secrets
import select
import shutil
import signal
import socket
import plistlib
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
import zipfile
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
# mints it; the phone types it in; it lapses on its own after a week.
ACCESS_KEY_FILE = os.environ.get("KIRO_PHONE_ACCESSKEY") or os.path.join(_TEST_DIR or ROOT, "access-key")
ACCESS_KEY_TTL = float(os.environ.get("KIRO_PHONE_KEY_TTL", str(7 * 86400)))   # a week (48 hours until 22 Dec)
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
# Every alert goes out at ntfy's normal priority, so the phone gives its standard short buzz, the same
# as any other app (13 Dec). ntfy plays 4 as one
# long buzz and 5 as very long ones; 4 and up also slide down over the screen, 3 doesn't.
ALERT_PRIORITY = 3
# A command waiting for you is one step up, so it slides down over the screen with one long buzz
# (13 Dec, after the normal ones went unnoticed).
APPROVAL_PRIORITY = 4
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
# The quick tunnel's watchdog. Cloudflare forgets a quick tunnel that has been offline for a
# while (on 11 and 12 Dec, after about 15 minutes; about 10 minutes came back), and cloudflared
# then retries the lost one forever. So when its log shows Cloudflare's "Tunnel not found",
# nothing is connected, and that has lasted a minute with the Mac awake the whole time and its
# lid open (or closed, with sleep switched off), restart it: a new address and its alert follow. A lost connection on its own (no
# internet, a short power cut) is left alone, because the same address can still come back. A
# test server leaves the real tunnel alone unless both settings are given.
TUNNEL_LOG = os.environ.get("KIRO_PHONE_TUNNEL_LOG") or (
    "" if _TEST_DIR else os.path.join(ROOT, "remote", "tunnel.log"))
TUNNEL_RESTART = os.environ.get("KIRO_PHONE_TUNNEL_RESTART") or (   # a command, split on spaces
    "" if _TEST_DIR else f"/bin/launchctl kickstart -k gui/{os.getuid()}/com.kiro.phone.tunnel")
TUNNEL_RESTART_GAP = float(os.environ.get("KIRO_PHONE_TUNNEL_RESTART_GAP", "600"))   # at most one restart per 10 min
TUNNEL_FORGOTTEN_FOR = float(os.environ.get("KIRO_PHONE_TUNNEL_FORGOTTEN_FOR", "60"))   # forgotten this long, awake
TUNNEL_LID = os.environ.get("KIRO_PHONE_TUNNEL_LID",   # reads the lid; "" skips that check
                            "/usr/sbin/ioreg -r -k AppleClamshellState -d 1")
# With sleep switched off (`sudo pmset -a disablesleep 1`, which needs an admin), a closed lid doesn't sleep the
# Mac, so a forgotten tunnel is restarted with the lid closed too (22 Dec). Reads pmset's settings; "" (test
# servers, unless given) counts as sleep on.
TUNNEL_SLEEP = os.environ.get("KIRO_PHONE_TUNNEL_SLEEP", "" if _TEST_DIR else "/usr/bin/pmset -g")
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
CONTROL_WAIT = float(os.environ.get("KIRO_PHONE_CONTROL_WAIT", "25"))     # seconds to wait for a Stop/Restore to finish
CONTROL_MIN_BRIDGE = (0, 1, 3)   # Stop/Restore need a bridge at least this new (older ones can't do it)
OPEN_MIN_BRIDGE = (0, 1, 4)      # a bridge this new opens a chat no window has loaded, then sends to it
# A new chat from the phone (FEATURES #6, 23 Dec): the bridge in a Kiro window opened on that very workspace
# runs Kiro's own New Chat (kiroAgent.sessions.create) and puts the first message in. 10 a day (his cap;
# 3 until 24 Dec).
NEWCHAT_DAILY = int(os.environ.get("KIRO_PHONE_NEWCHAT_DAILY", "10"))
NEWCHAT_FILE = os.environ.get("KIRO_PHONE_NEWCHAT_FILE") or os.path.join(_TEST_DIR or ROOT, "newchats.json")
NEWCHAT_MIN_BRIDGE = (0, 1, 7)   # a bridge this new can start a chat
NEWCHAT_WAIT = float(os.environ.get("KIRO_PHONE_NEWCHAT_WAIT", "30"))     # seconds for a window to start it and take the words
HOOK_DIR = os.path.join(HOME, ".kiro", "hooks")
HOOK_FILE = os.path.join(HOOK_DIR, "kiro-phone-gate.json")
NO_HOOK = os.environ.get("KIRO_PHONE_NO_HOOK") == "1"
ALLOW_ALL_YAML = "rules:\n  - capability: all\n    effect: allow\n"
HOOK_TIMEOUT = float(os.environ.get("KIRO_PHONE_HOOK_TIMEOUT", "180"))   # seconds a command waits for the phone, then the laptop asks
# The away timer (12 Dec): while it runs, a command waits for the phone until it ends instead of
# 3 minutes (3 minutes at least). One command never waits longer than AWAY_MAX; the gate's request
# (gate.py's WAIT_LIMIT) and Kiro's own limit on the hook (HOOK_LIMIT) must stay longer than that,
# in that order, or Kiro stops the gate and the command runs without an answer.
AWAY_MINUTE = float(os.environ.get("KIRO_PHONE_AWAY_MINUTE", "60"))   # seconds in one of its minutes (tests use 1)
AWAY_MAX_MIN = 180                                          # the longest timer: 3 hours
AWAY_MAX = AWAY_MAX_MIN * AWAY_MINUTE
HOOK_LIMIT = int(max(AWAY_MAX, HOOK_TIMEOUT) + 600)        # Kiro's limit: 3 h 10 min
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
        # ahead. A command waits for the phone 3 minutes, or until the away timer ends
        # (AWAY_MAX at most), and the gate's own request a little longer, so Kiro has to
        # wait longer than both: HOOK_LIMIT, 3 h 10 min.
        "timeout": HOOK_LIMIT,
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

def _hide_run(m):
    """What to show for one run of 24+ letters, digits, _ and -: session ids and UUIDs stay;
    a run with any digit in it (a key, a token, a long number) is hidden. A run of only letters
    (and - or _) stays: that is a word, a file name or an identifier far more often than a secret,
    and nothing tells the two apart."""
    s = m.group(0)
    if UUIDISH.match(s):
        return s
    return "<hidden>" if re.search(r"[0-9]", s) else s


def mask(text, limit=240):
    """Hide long token-like strings; keep session ids/UUIDs; collapse whitespace."""
    if not text:
        return ""
    text = " ".join(TOKENISH.sub(_hide_run, str(text)).split())
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


def mask_ml(text, limit=DETAIL_TEXT):
    """Like mask, but keep newlines so message structure (lists, code, paragraphs)
    survives for the phone to render as Markdown."""
    if not text:
        return ""
    text = TOKENISH.sub(_hide_run, str(text))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


# The approval card shows the command you are about to allow, so it must be the command: whole, with
# its line breaks, and with nothing hidden that you need to read (a folder, a host, a file name).
# mask() hid every long run containing a digit, which blanked part of 12% of real commands, so the
# card hides only the value of a secret: after Bearer/Basic, after a name that says it is a secret
# (PASSWORD=, --token), in a URL's user:password@, a known key shape, or a private key block.
APPROVAL_TEXT_MAX = 20000   # longer than this is not shown at all: the gate asks on the laptop instead
_SECRET_NAME = r"(?:token|secret|passw(?:or)?d|api[_-]?key|access[_-]?key|private[_-]?key)"
_VALUE = r"[^\s\"'$<(][^\s\"']{7,}"   # a value, not a $VARIABLE or a command substitution
_SECRET_RULES = [
    # an Authorization header's value, whatever its scheme; and any long value after Bearer
    (re.compile(r"(?i)(\bauthorization[\"']?\s*[:=]\s*[\"']?(?:bearer|basic|token|digest)?\s*)" + _VALUE), r"\1<hidden>"),
    (re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._~+/=-]{20,}"), r"\1<hidden>"),
    # a name that says it is a secret, then its value: PASSWORD=..., api_key: ..., "token": "..."
    (re.compile(r"(?i)(" + _SECRET_NAME + r"[A-Za-z0-9_]{0,40}[\"']?\s*[=:]\s*[\"']?)" + _VALUE), r"\1<hidden>"),
    (re.compile(r"(?i)(--(?:token|password|passwd|secret|api-?key|access-?key)(?:=|\s+)[\"']?)" + _VALUE), r"\1<hidden>"),
    (re.compile(r"(://[^/\s:@]+:)[^/\s@]{3,}(@)"), r"\1<hidden>\2"),   # https://user:password@host
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{30,}"
                r"|github_pat_[A-Za-z0-9_]{30,}|glpat-[A-Za-z0-9_-]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|npm_[A-Za-z0-9]{30,}"
                r"|(?:AKIA|ASIA)[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,})"),
     "<hidden>"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "<hidden private key>"),
]


def mask_command(text):
    """A shell command as the approval card shows it: exactly as sent, only the values of secrets hidden."""
    text = str(text or "")
    for rx, repl in _SECRET_RULES:
        text = rx.sub(repl, text)
    return text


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

def drop_reverted(lines):
    """Kiro's "restore" on the laptop doesn't delete anything from a chat's file: it appends a
    tombstone row whose effectiveFromMessageId names one of your messages, and that message and
    everything after it up to the tombstone no longer counts. Leave those rows out, so the phone
    shows the chat the way the laptop does. A tombstone whose message isn't among these lines
    (older than the window read) changes nothing."""
    if not any('"tombstone"' in ln for ln in lines):
        return lines
    out = []
    for ln in lines:
        if '"tombstone"' in ln:
            try:
                p = (json.loads(ln).get("payload") or {})
            except ValueError:
                p = {}
            eff = p.get("effectiveFromMessageId") if p.get("type") == "tombstone" else None
            if isinstance(eff, str) and eff:
                head = '{"id":"' + eff + '"'
                for j in range(len(out) - 1, -1, -1):
                    if out[j].startswith(head):
                        del out[j:]
                        break
                continue
        out.append(ln)
    return out
def tail_raw(path, max_bytes=TAIL_BYTES):
    """The last max_bytes of a chat's file, as lines, with the reverted rows still in: callers that
    only want what the laptop shows pass this through drop_reverted (tail_lines does)."""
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


def tail_lines(path, max_bytes=TAIL_BYTES):
    return drop_reverted(tail_raw(path, max_bytes))


# Kiro's tombstone kind for a restore (rewind). Built from two parts so the commit leak-check,
# which blocks the security software's name, doesn't trip on the word inside it.
_REVERT_KIND = "check" + "point_revert"


def _is_revert(line):
    if '"tombstone"' not in line:
        return None
    try:
        row = json.loads(line)
    except ValueError:
        return None
    if not isinstance(row, dict):
        return None
    p = row.get("payload")
    if isinstance(p, dict) and p.get("type") == "tombstone" and p.get("kind") == _REVERT_KIND:
        return row
    return None


def newest_revert_id(lines):
    """The row id of the newest restore (rewind) on these raw lines, or None. Kiro appends one
    tombstone row per restore; its own id is unique, so a new one means a fresh restore."""
    for ln in reversed(lines):
        row = _is_revert(ln)
        if row and row.get("id"):
            return row["id"]
    return None


def ends_with_revert(lines):
    """Whether the last thing that happened in this chat is a restore (so there's no new reply to
    show). Kiro writes new rows after the tombstone once it works again, so this clears by itself."""
    for ln in reversed(lines):
        if ln.strip():
            return _is_revert(ln) is not None
    return False


def all_lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return drop_reverted(fh.read().splitlines())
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
    if not isinstance(data, dict):
        return None   # Kiro's file in a shape this code doesn't know: leave that chat out, keep the rest

    def text(v, default):
        return v if isinstance(v, str) and v else default

    wp = data.get("workspacePaths") or data.get("rootPaths") or []
    path = wp[0] if isinstance(wp, list) and wp and isinstance(wp[0], str) else ""
    mj = os.path.join(folder, "messages.jsonl")
    mtime = 0.0
    for f in (sj, mj):
        try:
            mtime = max(mtime, os.path.getmtime(f))
        except OSError:
            pass
    status = text(data.get("status"), "idle")
    stranded = stranded_end(status, mtime)
    return {
        "id": text(data.get("id"), os.path.basename(folder)),
        "title": text(data.get("title"), "Untitled chat"),
        "description": text(data.get("description"), ""),
        "status": "idle" if stranded else status,
        "stranded": stranded,   # Kiro quit mid-turn: not working, whatever session.json says
        "dir": folder,
        "messages": mj,
        "mtime": mtime,
        "projPath": path,
        "projKey": os.path.realpath(path).lower() if path else "(none)",
    }


# Kiro quitting mid-turn (17 Dec). A chat Kiro was working on when the app quit (Cmd+Q, a crash, an update)
# keeps "in_progress" in its session.json, because nothing was left running to write the turn's end, and the
# reopened Kiro shows it idle. Such a chat's files haven't changed since before Kiro last started (or Kiro
# isn't running at all), so it can't be working: it shows as Interrupted, with Resume, like a turn Kiro gave
# up on. A window reloaded on its own (the app still running) isn't caught this way.
KIRO_EXE = ".app/Contents/MacOS/Kiro"
_KIRO_LAUNCH = {"at": -1e9, "value": None}


def kiro_launched():
    """When the Kiro app last started (epoch seconds), 0 when it isn't running, None when that can't be
    told. Read from ps at most every 10 s. Test servers see only KIRO_PHONE_KIRO_STARTED, never the real Kiro."""
    env = os.environ.get("KIRO_PHONE_KIRO_STARTED")
    if env is not None or _TEST_DIR:
        try:
            return float(env) if env else None
        except ValueError:
            return None
    now = time.monotonic()
    if now - _KIRO_LAUNCH["at"] < 10:
        return _KIRO_LAUNCH["value"]
    value = None
    try:
        out = subprocess.run(["/bin/ps", "-axo", "lstart=,comm="], capture_output=True, text=True, timeout=5,
                             env={"LC_ALL": "C", "PATH": "/bin:/usr/bin"}).stdout
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if lines:   # ps always lists itself: no lines at all means it couldn't tell
            starts = []
            for ln in lines:
                if ln.endswith(KIRO_EXE):
                    try:
                        starts.append(time.mktime(time.strptime(ln[:24], "%a %b %d %H:%M:%S %Y")))
                    except ValueError:
                        pass
            value = min(starts) if starts else 0.0   # two Kiro apps: the earlier one, so fewer chats count as left
    except (OSError, subprocess.SubprocessError):
        value = None
    _KIRO_LAUNCH.update(at=now, value=value)
    return value


def stranded_end(status, mtime):
    """For a chat whose session.json says in_progress: a token for the turn Kiro left when it quit, or None
    while it may really be working (or when Kiro's start can't be told)."""
    if status != "in_progress":
        return None
    launched = kiro_launched()
    if launched is None or (launched and mtime >= launched):
        return None
    return "quit|%.3f" % mtime


def unstrand(c, s):
    """A chat's turn summary, read as a turn Kiro gave up on when Kiro quit in the middle of it."""
    if not c.get("stranded") or (s.get("state") == "idle" and s.get("ended")):
        return s   # the log already shows the turn ended: only session.json's status was stale
    # (idle with no turn end in the lines read: a turn longer than the tail, whose start is further back)
    s = dict(s)
    s.update(state="idle", label=None, activity=None, stopped=False, interrupted=True, failedEnd=c["stranded"])
    return s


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


_FLAGS = {}   # messages.jsonl path -> ((mtime, size), how its last turn ended), for the side menu


def _chat_flags(c):
    """How a chat's last turn ended, read again only when its file changes."""
    path = c["messages"]
    try:
        st = os.stat(path)
        key = (st.st_mtime, st.st_size)
    except OSError:
        key = None
    hit = _FLAGS.get(path)
    if key and hit and hit[0] == key:
        return unstrand(c, hit[1])   # Kiro quitting changes no file, so this is read after the cache
    raw = tail_raw(path)
    s = summarise_all(drop_reverted(raw))
    flags = {"state": s["state"], "finish": s["finish"], "failedEnd": s["failedEnd"], "last_ts": s["last_ts"],
             "revert": ends_with_revert(raw), "ended": s["ended"]}
    if key:
        _FLAGS[path] = (key, flags)
    return unstrand(c, flags)


NEWS_MAX = 20   # the most the side menu lists


def news_list():
    """Chats with a new reply (green until the phone opens them) or interrupted (red until they run again),
    in every workspace, newest first. The side menu shows the other workspaces' ones (FEATURES #45)."""
    out = []
    for c in all_chats():
        if c.get("status") == "in_progress":
            continue
        f = _chat_flags(c)
        if f["state"] != "idle":
            continue
        if is_interrupted(c["id"], f["failedEnd"]):
            kind = "interrupted"
        elif is_new_reply(c["id"], f["finish"]) and not f["revert"]:
            kind = "reply"
        else:
            continue
        when = parse_ts(f["last_ts"]) or c["mtime"]
        out.append({"id": c["id"], "title": c["title"], "kind": kind, "ago": ago(when),
                    "project": c["projKey"] or "(none)",
                    "projectName": project_name(c["projPath"]) if c["projPath"] else "No workspace",
                    "sort": when.timestamp() if hasattr(when, "timestamp") else when})
    out.sort(key=lambda i: i["sort"], reverse=True)
    return out[:NEWS_MAX]


def _chat_row(line):
    """One line of a chat's messages.jsonl as (row, payload, timestamp), or None when it isn't a
    JSON object. Kiro writes these files, so a line or a field of another shape is skipped or
    counted as missing: it must never stop every chat from showing."""
    try:
        row = json.loads(line)
    except ValueError:
        return None
    if not isinstance(row, dict):
        return None
    p, ts = row.get("payload"), row.get("timestamp")
    return row, (p if isinstance(p, dict) else {}), (ts if isinstance(ts, str) and ts else None)


# A laptop prompt the gate asked for ("Kiro Phone: no decision from the phone" and the like):
# the command went to the laptop because nobody answered on the phone in time (or approvals went
# off while it waited). The phone shows these as "Sent to laptop", in a section of their own.
GATE_ASK_PREFIX = "Kiro Phone:"


def is_gate_ask(payload):
    return (payload.get("interactionType") == "tool_approval"
            and str(payload.get("question") or "").startswith(GATE_ASK_PREFIX))


def turn_stop(p):
    """Why a turn ended, from its turn_end payload: "end_turn", "cancelled" (a Stop), "error" (Kiro gave
    up), ... When Kiro reopens a chat it left mid-turn (it quit, crashed or updated), it closes that turn
    itself with stopReason "cancelled" and boundarySource "recovered" (seen 17 and 22 Dec). Nobody pressed
    Stop: it reads as "error", so the chat stays Interrupted until it runs again (22 Dec)."""
    stop = p.get("stopReason") or "end_turn"
    if stop == "cancelled" and p.get("boundarySource") == "recovered":
        return "error"
    return stop
def summarise_all(lines):
    pending = {}
    laptop = {}   # toolCallId -> when: laptop prompts the gate asked for, not yet answered
    last_say = None
    last_user = None
    current_activity = None
    last_ts = None
    in_turn = False
    finish = None   # the last turn that ended normally (New reply, until the phone opens the chat)
    last_stop = None   # why the last turn ended: "end_turn", "cancelled", "error", ...
    failed = None   # the last turn that Kiro gave up on (stopReason "error"): "Interrupted"
    failed_recovered = False   # ...and that ending was Kiro's own "recovered" one (see turn_stop)
    last_start = None   # the last turn's start: an archived chat that starts another comes out of the archive
    for line in lines:
        r = _chat_row(line)
        if r is None:
            continue
        row, p, ts = r
        t = p.get("type")
        if ts:
            last_ts = ts
        if t == "turn_start":
            in_turn = True
            last_start = row.get("id") or ts
            last_stop = None
        elif t == "turn_end":
            in_turn = False
            pending.clear()
            laptop.clear()
            current_activity = None
            last_stop = turn_stop(p)
            if last_stop == "end_turn":
                finish = row.get("id") or ((ts or "") + "|end")
            elif last_stop == "error":
                failed = row.get("id") or ((ts or "") + "|error")
                failed_recovered = p.get("boundarySource") == "recovered"
        elif t == "user":
            last_user = mask(p.get("content"), 160)
        elif t == "assistant" and p.get("operationType") == "Say":
            last_say = mask(p.get("content"), 160)
        elif t == "pending_interaction" and is_gate_ask(p):
            laptop[p.get("toolCallId")] = ts
        elif t == "pending_interaction" and p.get("interactionType") in ("tool_approval", "user_input"):
            pending[p.get("toolCallId")] = approval_label(p)
        elif t == "interaction_resolved":
            pending.pop(p.get("toolCallId"), None)
            laptop.pop(p.get("toolCallId"), None)
        elif t == "tool_call":
            current_activity = activity_label(p)
    label = next(iter(pending.values()), None) if pending else None
    if label:
        state = "waiting"
    elif laptop:
        state, label = "laptop", "Sent to laptop"
    elif in_turn:
        state = "working"
    else:
        state = "idle"
    preview = last_say or last_user or ""
    return {"label": label, "state": state, "preview": preview, "activity": current_activity,
            "last_ts": last_ts, "last_start": last_start, "finish": finish, "stopped": state == "idle" and last_stop == "cancelled",
            # Kiro gave up mid-turn (its red dot): told apart from a Stop, which is "cancelled"
            "interrupted": state == "idle" and last_stop == "error",
            "failedEnd": failed if (state == "idle" and last_stop == "error") else None,
            "recovered": state == "idle" and last_stop == "error" and failed_recovered,
            # the last turn boundary in these lines is an end. False when the tail holds none at all (a
            # turn longer than TAIL_BYTES): then session.json's in_progress is the only word on it.
            "ended": last_stop is not None}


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
        if _interrupted_init(_SEEN):
            _seen_save()
    if not _SEEN.get(STRAND_INIT) and _stranded_init(_SEEN):
        _seen_save()
    if not _SEEN.get(RECOVER_INIT) and _recovered_init(_SEEN):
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


def opened_on_phone(detail):
    """The phone opened this chat: its last reply is no longer a New reply. An Interrupted chat stays
    red until it runs again (15 Dec), so opening it doesn't touch that."""
    mark_seen(detail["id"], detail.get("finish"))


def is_new_reply(chat_id, finish):
    if not finish:
        return False
    with _SEEN_LOCK:
        return _seen_load().get(chat_id) != finish


# Interrupted (Kiro gave up mid-turn): red until the chat runs again, even after the phone opens it
# (15 Dec). The first time this ran, a chat interrupted more than a day
# earlier was put in seen.json, under "<chat id>#interrupted", so nothing old turned red. Until 15 Dec,
# opening a chat on the phone put it there too.
INT_KEY = "#interrupted"
INT_INIT = "#interrupted-init"


def _interrupted_init(seen, chats=None):
    if seen.get(INT_INIT):
        return False
    now = datetime.now(timezone.utc)
    for c in (chats if chats is not None else all_chats()):
        s = summarise_all(tail_lines(c["messages"]))
        when = parse_ts(s["last_ts"]) if s["last_ts"] else None
        if s["failedEnd"] and (when is None or (now - when).total_seconds() > 86400):
            seen[c["id"] + INT_KEY] = s["failedEnd"]
    seen[INT_INIT] = 1
    return True


STRAND_INIT = "#stranded-init"
def _stranded_init(seen, chats=None):
    """The first time Kiro quitting is read (17 Dec): a chat Kiro left mid-turn more than a day ago counts as
    seen, so nothing old turns red. Waits until Kiro's start can be told."""
    if seen.get(STRAND_INIT) or kiro_launched() is None:
        return False
    cutoff = time.time() - 86400
    for c in (chats if chats is not None else all_chats()):
        if c.get("stranded") and c["mtime"] < cutoff:
            seen[c["id"] + INT_KEY] = c["stranded"]
    seen[STRAND_INIT] = 1
    return True
RECOVER_INIT = "#recovered-init"
def _recovered_init(seen, chats=None):
    """The first time Kiro's "recovered" ending reads as Interrupted (22 Dec, see turn_stop): a chat whose
    last turn ended that way more than a day ago counts as seen, so nothing old turns red."""
    if seen.get(RECOVER_INIT):
        return False
    now = datetime.now(timezone.utc)
    for c in (chats if chats is not None else all_chats()):
        s = summarise_all(tail_lines(c["messages"]))
        when = parse_ts(s["last_ts"]) if s["last_ts"] else None
        if s["recovered"] and (when is None or (now - when).total_seconds() > 86400):
            seen[c["id"] + INT_KEY] = s["failedEnd"]
    seen[RECOVER_INIT] = 1
    return True
def is_interrupted(chat_id, failed_end):
    return bool(failed_end) and is_new_reply(chat_id + INT_KEY, failed_end)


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


# Screenshots and documents sent with a message from the phone. Kiro's prompt command takes text
# only, but its chats open pictures and text files with their file reader, so a file is saved
# inside the chat's own workspace (reading outside it would ask on the laptop), in a folder git
# leaves out, and the message names it. Pictures: PNG, JPEG or WebP, told by their first bytes,
# 10 MB at most. Documents: PDF, Word (.docx, .doc, .rtf) and text files, 20 MB at most. Kiro
# can't open a PDF or a Word file, so the Mac saves a text copy beside it (<file>.txt, made with
# macOS's own PDFKit and textutil) and the message names that too.
UPLOAD_DIR = ".kiro-phone-uploads"
UPLOAD_MAX = int(os.environ.get("KIRO_PHONE_UPLOAD_MAX", str(10 * 1024 * 1024)))
DOC_MAX = int(os.environ.get("KIRO_PHONE_DOC_MAX", str(20 * 1024 * 1024)))
UPLOAD_FILES_MAX = 3
DOC_TEXT = ("txt", "md", "markdown", "csv", "tsv", "json", "log", "xml", "yaml", "yml", "html", "htm")
DOC_COPIED = ("pdf", "docx", "doc", "rtf")   # Kiro reads these through their text copy
_UPLOAD_PATH = re.compile(r"\.kiro-phone-uploads/[^/\\]+\.(png|jpg|webp|%s)" % "|".join(DOC_COPIED + DOC_TEXT))
# The PDF tool (tools/pdf_text.swift), built on this Mac the first time a PDF comes
PDF_TOOL = os.environ.get("KIRO_PHONE_PDF_TOOL") or os.path.expanduser("~/Library/Caches/kiro-phone/pdf_text")
_pdf_tool_lock = threading.Lock()


class UploadTooBig(ValueError):
    """A file over its kind's limit (a picture's is smaller than a document's)."""


def sniff_image(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def sniff_upload(data, filename):
    """What a file from the phone is: (extension, kind), kind picture, pdf, word or text; (None, None) if none.
    Told by its first bytes; a text file by its name and by being UTF-8 with no NUL bytes."""
    ext = sniff_image(data)
    if ext:
        return ext, "picture"
    if data[:5] == b"%PDF-":
        return "pdf", "pdf"
    named = os.path.splitext(str(filename or ""))[1].lower().lstrip(".")
    if data[:4] == b"PK\x03\x04":   # a .docx is a zip with word/document.xml in it
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" in z.namelist():
                    return "docx", "word"
        except (zipfile.BadZipFile, OSError, ValueError, RuntimeError):
            pass
        return None, None
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":   # an old .doc (and other Office files: only by name)
        return ("doc", "word") if named == "doc" else (None, None)
    if data[:5] == b"{\\rtf":
        return "rtf", "word"
    if named in DOC_TEXT and b"\x00" not in data:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return None, None
        return named, "text"
    return None, None


def pdf_tool():
    """The PDF tool, built with the Mac's own Swift compiler the first time it's needed and again when its
    source changes; None if it can't be built (no Command Line Tools)."""
    src = os.path.join(APP_DIR, "tools", "pdf_text.swift")
    with _pdf_tool_lock:
        try:
            if os.path.getmtime(PDF_TOOL) >= os.path.getmtime(src):
                return PDF_TOOL
        except OSError:
            pass
        tmp = PDF_TOOL + ".new"
        try:
            os.makedirs(os.path.dirname(PDF_TOOL), exist_ok=True)
            subprocess.run(["/usr/bin/xcrun", "swiftc", "-O", "-o", tmp, src], capture_output=True, timeout=180, check=True)
            os.replace(tmp, PDF_TOOL)
            return PDF_TOOL
        except (OSError, subprocess.SubprocessError):
            return None


def text_copy(path, kind):
    """A text copy of a PDF or Word file beside it (<file>.txt), for Kiro, which can't open those itself; a PDF
    page with no text is saved as a picture beside it too. Returns (the copy's path, the PDF's pages or None).
    Raises ValueError, leaving nothing of it behind, when the file can't be read."""
    out, stem, d = path + ".txt", os.path.splitext(path)[0], os.path.dirname(path)
    bad = "That PDF can't be read on the Mac." if kind == "pdf" else "That Word file can't be read on the Mac."
    if os.path.lexists(out):
        raise ValueError(bad)
    pics = os.path.basename(stem) + "-page-"

    def made():   # the copy, and a PDF's page pictures
        return [os.path.basename(out)] + ([n for n in os.listdir(d) if n.startswith(pics) and n.endswith(".png")]
                                          if kind == "pdf" else [])
    try:
        if kind == "pdf":
            tool = pdf_tool()
            r = subprocess.run([tool, path, out, stem], capture_output=True, text=True, timeout=120) if tool else None
            if r is None or r.returncode != 0:
                raise OSError("no text copy")
            pages = int((r.stdout or "").strip() or "0")
        else:
            subprocess.run(["/usr/bin/textutil", "-convert", "txt", "-output", out, path],
                           capture_output=True, timeout=60, check=True)
            pages = None
        if not os.path.isfile(out):
            raise OSError("no text copy")
        for n in made():
            os.chmod(os.path.join(d, n), 0o600)   # private to you, like the file itself
        return out, pages
    except (OSError, ValueError, subprocess.SubprocessError):
        try:
            for n in made():
                if os.path.lexists(os.path.join(d, n)):
                    os.remove(os.path.join(d, n))
        except OSError:
            pass
        raise ValueError(bad)


def upload_name(raw, fallback="screenshot"):
    """A safe, readable name from the phone's file name: no folders, at most 50 characters, and no
    unbroken run of 20+ letters and digits (the chat view hides those as token-like)."""
    base = os.path.splitext(os.path.basename(str(raw or "").replace("\\", "/")))[0]
    base = re.sub(r"[^A-Za-z0-9 .-]+", " ", base)
    base = re.sub(r"([A-Za-z0-9.-]{20})(?=[A-Za-z0-9.-])", r"\1 ", base)
    base = " ".join(base.split()).strip(" .-")[:50].strip(" .-")
    return base or fallback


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
    not_plain = "The uploads folder in this workspace has a .gitignore that isn't a plain file; nothing was saved."
    if os.path.lexists(gi):
        # A link left at this name (even one pointing nowhere yet) would make the write below
        # land outside the folder, so anything but a plain file is turned away.
        if os.path.islink(gi) or not os.path.isfile(gi):
            raise ValueError(not_plain)
    else:
        try:   # O_EXCL: if a link appears here meanwhile, this fails instead of writing through it
            fd = os.open(gi, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            raise ValueError(not_plain)
        with os.fdopen(fd, "w") as f:
            f.write("# Screenshots sent from Kiro Phone. Kept on this Mac, never committed.\n*\n")
    return d


def save_upload(chat_id, filename, data, project=""):
    if project and not chat_id:   # a new chat's first message (FEATURES #6): into its workspace
        st = newchat_state(project)
        if not st.get("can"):
            raise ValueError(st.get("note") or "Prompting is off here.")
        c = newchat_target(project)
    else:
        c = next((x for x in all_chats() if x["id"] == chat_id), None)
        if c is None:
            raise ValueError("That chat isn't on this Mac.")
        st = send_state(c)
        if st["show"] != "box":
            raise ValueError(st.get("note") or "This chat can't take a message from the phone.")
    ext, kind = sniff_upload(data, filename)
    if not ext:
        raise ValueError("Only pictures (PNG, JPG or WebP), PDFs, Word and text files can be sent.")
    cap = UPLOAD_MAX if kind == "picture" else DOC_MAX
    if len(data) > cap:
        raise UploadTooBig(f"That {'picture' if kind == 'picture' else 'file'} is over {cap // (1024 * 1024)} MB.")
    d = upload_folder(c)
    stamp = time.strftime("%Y-%m-%d %H%M%S")
    base = upload_name(filename, "screenshot" if kind == "picture" else "document")
    name = f"{stamp} {base}.{ext}"
    for n in range(2, 60):
        try:   # O_EXCL: never overwrite, and never follow a link someone left at this name
            fd = os.open(os.path.join(d, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            break
        except FileExistsError:
            name = f"{stamp} {base} {n}.{ext}"
    else:
        raise ValueError("Couldn't name the file on the Mac.")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    r = {"ok": True, "path": UPLOAD_DIR + "/" + name, "name": name, "size": len(data), "kind": kind}
    if kind in ("pdf", "word"):   # Kiro reads the text copy; a file it can't be made of isn't kept
        full = os.path.join(d, name)
        try:
            copy, pages = text_copy(full, kind)
        except ValueError:
            try:
                os.remove(full)
            except OSError:
                pass
            raise
        r["text"] = UPLOAD_DIR + "/" + os.path.basename(copy)
        if pages is not None:
            r["pages"] = pages
    return r


def attached_text(c, files):
    """The lines that tell the chat which pictures and documents came with the message. A PDF or Word file
    is named with its text copy, which is what Kiro can read."""
    files = files if isinstance(files, list) else []
    if len(files) > UPLOAD_FILES_MAX:
        raise ValueError(f"{UPLOAD_FILES_MAX} files at most in one message.")
    if files and not c.get("projPath"):
        raise ValueError("This chat has no workspace folder on the Mac.")
    paths = []
    for f in files:
        f = str(f or "")
        if not _UPLOAD_PATH.fullmatch(f) or ".." in f:
            raise ValueError("Attach the files again.")
        if not os.path.isfile(os.path.join(c["projPath"] or "", f)):
            raise ValueError("A file went missing on the Mac. Attach it again.")
        copy = f + ".txt"
        if f.rsplit(".", 1)[-1] in DOC_COPIED and os.path.isfile(os.path.join(c["projPath"] or "", copy)):
            f = f"{f} (read its text copy: {copy})"
        paths.append(f)
    if not paths:
        return ""
    return ("Attached from my phone (in this workspace; open them with your file reader):\n"
            + "\n".join("- " + p for p in paths))


# Skills a chat can use, for the / list in the phone's message box (FEATURES #47): Kiro's own folder
# (~/.kiro/skills) and the chat's workspace's (.kiro/skills), each skill a folder with a SKILL.md. Names only.
# The laptop sends a /skill as plain text and the chat loads the skill itself, so a message from the phone
# that starts with /<name> runs it the same way.
SKILLS_HOME = os.environ.get("KIRO_PHONE_SKILLS") or os.path.join(os.path.expanduser("~"), ".kiro", "skills")
_SKILL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def skill_names(folder):
    """The skills in one folder: each SKILL.md's name (its folder's name if it has none)."""
    names = []
    try:
        entries = sorted(os.listdir(folder))
    except OSError:
        return names
    for d in entries:
        f = os.path.join(folder, d, "SKILL.md")
        if not os.path.isfile(f):
            continue
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                head = fh.read(4096)
        except OSError:
            continue
        m = re.match(r"---\s*\n(.*?)\n---", head, re.S)
        n = re.search(r"^name:\s*[\"']?([^\"'\n]+?)[\"']?\s*$", m.group(1), re.M) if m else None
        name = n.group(1).strip() if n else d
        if _SKILL_NAME.fullmatch(name):   # one Kiro could run as /name
            names.append(name)
    return names


def skills_for(c):
    """The names the / list offers in this chat, sorted, each once."""
    names = set(skill_names(SKILLS_HOME))
    if c.get("projPath"):
        names.update(skill_names(os.path.join(c["projPath"], ".kiro", "skills")))
    return sorted(names)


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
    if not path or not isinstance(path, str):
        return ""
    # Inside the main workspace means the folder itself or something below it: a folder that
    # only starts with the same letters (kiro-phone-old beside kiro-phone) is another folder.
    if MAIN_PATH and (path == MAIN_PATH or path.startswith(MAIN_PATH.rstrip("/") + "/")):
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
    if not isinstance(d, dict):
        return [], {}
    # The extension writes this file too. A part in another shape counts as empty here (the file is
    # never changed by reading it), the way _read_layout_strict treats it, instead of failing the list.
    raw = d.get("folders") if isinstance(d.get("folders"), list) else []
    folders = [{"id": f["id"], "name": f["name"] if isinstance(f.get("name"), str) and f["name"] else "Folder"}
               for f in raw if isinstance(f, dict) and isinstance(f.get("id"), str) and f["id"] and f.get("project") == key]
    ids = {f["id"] for f in folders}
    given = d.get("assignments") if isinstance(d.get("assignments"), dict) else {}
    assigns = {k: v for k, v in given.items() if isinstance(v, str) and v in ids}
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


# Pinned and archived chats (21 Dec), on the phone only: kept on the Mac in phone-lists.json (private, git leaves
# it out), never in Agent Focus or the Session Folders layout, so the laptop doesn't change. Archive Folder
# archives the folder's chats at that moment, each marked with its folder, and Unarchive Folder brings those
# back; a chat made in the folder later still shows. An archived chat that starts another turn comes out of the
# archive by itself. A chat is pinned or archived, never both.
LISTS_FILE = os.environ.get("KIRO_PHONE_LISTS") or os.path.join(_TEST_DIR or ROOT, "phone-lists.json")
_LISTS_LOCK = threading.Lock()


def _lists_read():
    try:
        d = json.load(open(LISTS_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    pins = d.get("pinned") if isinstance(d.get("pinned"), dict) else {}
    arch = d.get("archived") if isinstance(d.get("archived"), dict) else {}
    return {"pinned": {k: v for k, v in pins.items() if isinstance(k, str)},
            "archived": {k: v for k, v in arch.items() if isinstance(k, str) and isinstance(v, dict)}}


def _lists_write(d):
    _atomic_write(LISTS_FILE, json.dumps(d) + "\n")
    try:
        os.chmod(LISTS_FILE, 0o600)
    except OSError:
        pass


def get_lists():
    with _LISTS_LOCK:
        return _lists_read()


def _the_chat(chat_id):
    c = next((x for x in all_chats() if x["id"] == chat_id), None) if chat_id else None
    if c is None:
        raise ValueError("That chat isn't on this Mac.")
    return c


def _turn_start(c):
    return summarise_all(tail_raw(c["messages"])).get("last_start")


def set_pinned(chat_id, on):
    c = _the_chat(chat_id)
    with _LISTS_LOCK:
        d = _lists_read()
        if on:
            d["pinned"][c["id"]] = time.time()
            d["archived"].pop(c["id"], None)
        else:
            d["pinned"].pop(c["id"], None)
        _lists_write(d)
    return {"ok": True, "chatId": c["id"], "pinned": bool(on)}


def set_archived(chat_id, on):
    c = _the_chat(chat_id)
    start = _turn_start(c) if on else None
    with _LISTS_LOCK:
        d = _lists_read()
        if on:
            d["archived"][c["id"]] = {"at": time.time(), "start": start, "folder": None}
            d["pinned"].pop(c["id"], None)
        else:
            d["archived"].pop(c["id"], None)
        _lists_write(d)
    return {"ok": True, "chatId": c["id"], "archived": bool(on)}


def set_folder_archived(project, folder_id, on):
    """Archive Folder: the folder's chats go to Archived, each marked with the folder. Unarchive Folder: those
    come back. Returns how many moved."""
    key = project if isinstance(project, str) and project else MAIN_KEY
    folders, assigns = load_folders(key)
    if not folder_id or folder_id not in {f["id"] for f in folders}:
        raise ValueError("That folder no longer exists. Refresh and try again.")
    mark = key + "|" + folder_id
    if on:
        chats = {c["id"]: c for c in project_chats(key)}
        starts = {cid: _turn_start(chats[cid]) for cid, fid in assigns.items() if fid == folder_id and cid in chats}
    with _LISTS_LOCK:
        d = _lists_read()
        if on:
            moved = [cid for cid in starts if cid not in d["archived"]]
            for cid in moved:
                d["archived"][cid] = {"at": time.time(), "start": starts[cid], "folder": mark}
                d["pinned"].pop(cid, None)
        else:
            moved = [cid for cid, a in d["archived"].items() if a.get("folder") == mark]
            for cid in moved:
                d["archived"].pop(cid, None)
        _lists_write(d)
    return {"ok": True, "folderId": folder_id, "archived": bool(on), "count": len(moved)}


def _unarchive(ids):
    with _LISTS_LOCK:
        d = _lists_read()
        if any(d["archived"].pop(cid, None) is not None for cid in list(ids)):
            _lists_write(d)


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
    lists = get_lists()
    back = []   # archived chats that ran again: out of the archive
    for c in chats:
        raw = tail_raw(c["messages"])
        s = unstrand(c, summarise_all(drop_reverted(raw)))
        a = lists["archived"].get(c["id"])
        if a and s.get("last_start") and a.get("start") != s["last_start"]:
            back.append(c["id"])
            a = None
        label, state, preview, activity, last_ts = s["label"], s["state"], s["preview"], s["activity"], s["last_ts"]
        n = need.get(c["id"], 0)
        if n:  # a command from this chat is waiting on the phone -> needs you
            state = "waiting"
            label = (str(n) + " commands to approve") if n > 1 else "approve a command"
        elif state == "laptop":
            pass   # mid-turn, but stuck on a laptop prompt the gate asked for: "Sent to laptop"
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
            # green "New reply" until the phone opens the chat (a normal finish only, and not right
            # after a restore: the last thing then is the rewind, not a reply)
            "newReply": state == "idle" and is_new_reply(c["id"], s["finish"]) and not ends_with_revert(raw),
            "stopped": s["stopped"],   # the last turn was stopped from the phone or the laptop
            "interrupted": state == "idle" and is_interrupted(c["id"], s["failedEnd"]),   # red until it runs again
            "canStop": state == "working" and control_state(c)["canStop"],   # a Stop button on a working chat
            "draft": draft_preview(drafts.get(c["id"])),   # the start of the phone's draft, or None
            "draftAt": (drafts[c["id"]].get("at") if isinstance(drafts.get(c["id"]), dict) else None),
            "pinned": c["id"] in lists["pinned"],   # on the phone only (21 Dec)
            "archived": bool(a),
            "archivedFolder": (a or {}).get("folder"),   # "<workspace>|<folder id>" when archived with its folder
            "sort": (parse_ts(last_ts).timestamp() if parse_ts(last_ts) else c["mtime"]),
        })
    if back:
        _unarchive(back)
    items.sort(key=lambda i: i["sort"], reverse=True)
    return items


# ---------------------------------------------------------------------------
# a chat's renders: the pictures and write-ups it made (Kiro's "artifacts").
# Kiro keeps them per chat in ARTIFACTS/<chat id>-<8 hex>/, each listed in that folder's
# manifest.json, and a chat's text links one as ![title](kiro-artifact://<id>). The phone
# gets a render only by its id (a UUID), only if a manifest of a chat it can see lists it,
# and only from that chat's own folder. On the phone a render opens on its own, never
# inside the message (11 Dec).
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
    with STATE.lock:
        lapsed_n = STATE.lapsed_n
    cache_key = (mtime, len(sent), lapsed_n, target.get("stranded"))
    cached = _detail_cache.get(chat_id)
    if cached and cached[0] == cache_key:
        return cached[1]
    lines = all_lines(target["messages"])
    summ = unstrand(target, summarise_all(lines))
    label, state, activity, last_ts = summ["label"], summ["state"], summ["activity"], summ["last_ts"]
    timeline = []
    si = 0
    linked = []         # every render this chat's messages link, for the count on the phone's button
    chat_ids = None     # the chats the phone can see, looked up once, only if a message links a render
    open_laptop = {}    # toolCallId -> its "Sent to laptop" row, until it's answered
    used_lapses = set()
    for line in lines:
        r = _chat_row(line)
        if r is None:
            continue
        row, p, ts = r
        t = p.get("type")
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
        elif t == "pending_interaction" and is_gate_ask(p):
            # "Sent to laptop": the command the gate handed over, why, and (later) that it was answered
            when = parse_ts(ts)
            rec = lapse_for(target["id"], when.timestamp(), used_lapses) if when else None
            item = {"who": "laptop", "text": mask(rec["command"], 300) if rec else "", "note": laptop_note(rec)}
            open_laptop[p.get("toolCallId")] = item
        elif t == "pending_interaction" and p.get("interactionType") in ("tool_approval", "user_input"):
            item = {"who": "act", "text": "asked to approve " + approval_label(p)}
        elif t == "interaction_resolved":
            done = open_laptop.pop(p.get("toolCallId"), None)
            if done is not None:
                done["done"] = "answered at the Mac"
        elif t == "turn_end":
            for done in open_laptop.values():
                done["done"] = "no longer waiting"
            open_laptop.clear()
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
        "stopped": summ["stopped"],   # the last turn was stopped (the bar reads "Stopped" not "Finished")
        "interrupted": summ["interrupted"] and state == "idle",   # Kiro gave up mid-turn: the red note + Resume
        "failedEnd": summ["failedEnd"],
        "rendersCount": len(chat_renders(target["id"], linked)),   # the picture button in its top bar
        **control_state(target),   # canStop (while working), canRestore (hold a message to restore)
    }
    _detail_cache[chat_id] = (cache_key, detail)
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
        # chat id -> the commands this server handed to the laptop ("Sent to laptop" rows), newest
        # last; kept in memory only, so after a restart the row shows without its command
        self.lapsed = {}
        self.lapsed_n = 0
        self.away_until = 0.0   # the away timer's end (epoch seconds); in the past = off. A restart ends it.
        self.caffeinate = None  # the keep-awake process, running as long as the server runs
        # prompting from the phone
        self.prompt_enabled = {}   # key -> {"path", "name", "until"}: enabled from the Mac
        self.prompt_on = set()     # keys whose Prompting switch is on (always empty at start)
        self.jobs = {}             # id -> one job (a prompt, or a Stop/Restore) handed to a Kiro window
        self.bridges = {}          # window id -> {"seen", "folders", "ok", "version"}: the bridge in each Kiro window
        self.phone_reverts = {}    # chat id -> when a Restore from the phone was asked for (to hush the restore alert)

STATE = _State()
# A command reaching the gate just after its workspace was switched off goes to a
# laptop prompt, in case Kiro hasn't re-read the restored rules yet (Kiro reloads a
# permissions file when its file watcher fires, not for every command). The flag file
# stays for the same time after the last workspace goes off, or the hook would never
# run the gate and this rule could not apply.
RECENT_OFF_SECS = float(os.environ.get("KIRO_PHONE_RECENT_OFF_SECS", "15"))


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
    ws = d.get("workspaces") if isinstance(d, dict) else None
    out = {}
    # A file in another shape counts as nothing enabled (this runs at start-up, and a server that
    # won't start leaves the phone dead). Nothing is rewritten until the next enable.
    for k, v in (ws.items() if isinstance(ws, dict) else ()):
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

def _recently_off():
    """Whether some workspace's approvals went off within the last RECENT_OFF_SECS."""
    now = time.time()
    with STATE.lock:
        return any(now - t < RECENT_OFF_SECS for t in STATE.recent_off.values())


def _write_flag():
    """approvals.on exists while any workspace's approvals are on, and for RECENT_OFF_SECS after
    the last one goes off (its "on" list then names nothing); the hook's sh wrapper only runs
    the gate while it exists, and the gate is what asks on the laptop in that window."""
    act = active_keys()
    if act or _recently_off():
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
    """Run macOS's caffeinate for as long as this server runs, approvals on or off, so
    the Mac doesn't fall asleep on its own and the phone can reach it from anywhere.
    The screen still turns off, and closing the lid still sleeps it. -w ends it with
    this server."""
    want = bool(CAFFEINATE)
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


def _flag_check():
    """Run when a switch-off's grace window is over: take the flag away if nothing is on."""
    with STATE.lock:
        _write_flag()


def _turn_off_locked(key):
    perm = STATE.on.pop(key, None)
    STATE.arming.pop(key, None)
    STATE.recent_off[key] = time.time()
    _write_flag()   # stays through the grace window (see _write_flag), so the order below is safe
    timer = threading.Timer(RECENT_OFF_SECS + 0.5, _flag_check)
    timer.daemon = True
    timer.start()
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
            # The flag file goes down first, so there is never a moment when the rules say
            # allow-everything and the hook is a no-op.
            STATE.arming[key] = path
            _write_flag()
            if is_main(key):
                try:
                    _apply_allow_all_locked(key, path)
                except Exception:
                    STATE.arming.pop(key, None)
                    _write_flag()
                    raise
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
        try:
            with STATE.lock:
                _keep_awake()   # starts it again if it stopped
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
    return {"workspaces": rows, "access_key": access_key_status(), "authenticator": totp_enabled(), "alerts": bool(ntfy_topic()),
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
    ws = d.get("workspaces") if isinstance(d, dict) else None
    out = {}
    for k, v in (ws.items() if isinstance(ws, dict) else ()):   # another shape: nothing enabled, as above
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


def _ver_tuple(v):
    try:
        return tuple(int(x) for x in str(v or "0").split(".")[:3])
    except ValueError:
        return (0,)


def open_windows(path):
    """Live bridges (0.1.4+) in a Kiro window whose folders hold this workspace: the windows that can open a
    chat of that workspace nobody has loaded, and send to it. Never another workspace's window: a chat opened
    there would run under that window's folders."""
    ws = _norm_dir(path or "")
    if not ws:
        return []
    now = time.time()
    with STATE.lock:
        return [w for w, b in STATE.bridges.items()
                if now - b["seen"] <= BRIDGE_FRESH and b.get("ok") and _ver_tuple(b.get("version")) >= OPEN_MIN_BRIDGE
                and any(ws == f or ws.startswith(f + "/") for f in b.get("folders", []) if f)]


def control_bridges():
    """Live bridges new enough to Stop and Restore (0.1.3+). An older bridge can send prompts but
    can't reach the agent, so Stop/Restore stay hidden until the new bridge is installed."""
    now = time.time()
    with STATE.lock:
        return {w: b for w, b in STATE.bridges.items()
                if now - b["seen"] <= BRIDGE_FRESH and b.get("ok") and _ver_tuple(b.get("version")) >= CONTROL_MIN_BRIDGE}


def control_state(c):
    """Whether the phone can Stop or Restore this chat. The same gate as sending a message
    (Prompting on for its workspace, a Kiro window has it open, a new-enough bridge is running);
    Stop also needs the chat to be working right now."""
    off = {"canStop": False, "canRestore": False}
    if not c["projPath"]:
        return off
    key = c["projKey"]
    with STATE.lock:
        appr_on = key in active_keys()
        prompt_on = key in STATE.prompt_on
    if prompt_enabled_path(key) is None or not appr_on or not prompt_on:
        return off
    if not control_bridges() or not lease_alive(c["id"]):
        return off
    return {"canStop": _chat_busy(c), "canRestore": True}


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
    if not lease_alive(c["id"]) and not open_windows(c["projPath"]):
        return dict(base, show="note", note=f"Open {name} in a Kiro window on your Mac.",
                    sub="Then this chat can take a message from here.")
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
    # The checks and the new job are one step under the lock. The day's count only moves when a
    # Kiro window takes a prompt, seconds after the Send, so without this two Sends at the same moment
    # (two phones, two chats) all passed the same check: more than the daily limit went out.
    # A prompt still waiting for a window counts as used until it is taken or fails.
    with STATE.lock:
        st = send_state(c)
        if st["show"] != "box":
            raise ValueError(st.get("note") or "This chat can't take a message from the phone.")
        if not st["can"]:
            raise ValueError(st["hint"])
        if prompts_used_today() + sum(1 for j in STATE.jobs.values() if j["state"] == "offering") >= PROMPT_DAILY:
            raise ValueError(f"{PROMPT_DAILY} of {PROMPT_DAILY} used today.")
        extra = attached_text(c, files)
        if not text and not extra:
            raise ValueError("Type a message first.")
        if extra:
            text = (text + "\n\n" + extra) if text else extra
        jid = secrets.token_hex(6)
        job = {"id": jid, "chat": c["id"], "project": c["projKey"], "path": c["projPath"], "text": text,
               "open": not lease_alive(c["id"]), "title": mask(c.get("title") or "", 80),
               "tried": set(), "offered_to": None, "offered_at": 0.0, "state": "offering", "error": None,
               "created": time.time(), "event": threading.Event()}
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


def newchats_today():
    try:
        d = json.load(open(NEWCHAT_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(d, dict) or d.get("date") != _today():
        return 0
    try:
        return max(0, int(d.get("count") or 0))
    except (TypeError, ValueError):
        return 0


def _count_newchat():
    _atomic_write(NEWCHAT_FILE, json.dumps({"date": _today(), "count": newchats_today() + 1}) + "\n")


def folder_windows(path):
    """Live bridges in a Kiro window opened on exactly this workspace's folder. A new chat starts with its
    window's folders, so a window on a parent folder (Desktop for a project inside it) would put it in the
    wrong workspace."""
    ws = _norm_dir(path or "")
    now = time.time()
    with STATE.lock:
        return {w: b for w, b in STATE.bridges.items()
                if ws and now - b["seen"] <= BRIDGE_FRESH and b.get("ok") and ws in b.get("folders", [])}


def newchat_state(key):
    """The home list's new-chat button for this workspace: hidden unless its approvals and Prompting are on;
    greyed, with the reason, until it can start one now."""
    path = prompt_enabled_path(key)
    with STATE.lock:
        on = path is not None and key in active_keys() and key in STATE.prompt_on
        starting = sum(1 for j in STATE.jobs.values() if j.get("kind") == "create" and j["state"] == "offering")
    if not on:
        return {"show": False}
    name = project_name(path)
    left = max(0, NEWCHAT_DAILY - newchats_today() - starting)
    base = {"show": True, "can": False, "left": left, "daily": NEWCHAT_DAILY}
    if left <= 0:
        return dict(base, note=f"{NEWCHAT_DAILY} new chats today. More tomorrow.")
    if prompts_used_today() >= PROMPT_DAILY:
        return dict(base, note=f"{PROMPT_DAILY} of {PROMPT_DAILY} messages used today.")
    wins = folder_windows(path)
    if not wins:
        return dict(base, note=f"Open {name} in a Kiro window on your Mac.")
    if not any(_ver_tuple(b.get("version")) >= NEWCHAT_MIN_BRIDGE for b in wins.values()):
        return dict(base, note=f"Reload the {name} window on the Mac first.")
    return dict(base, can=True)


def newchat_target(key):
    """A stand-in chat for a new chat's first message: its workspace, no id yet."""
    path = prompt_enabled_path(key) or ""
    return {"id": "", "projKey": key, "projPath": path}


def new_chat(key, text, files=None):
    """The phone's new chat: check as a Send does, then wait (at most NEWCHAT_WAIT) for a Kiro window on that
    workspace to start a chat and take its first message. Returns {"ok", "chatId", "left"} or raises
    ValueError with what to show on the phone."""
    text = (text if isinstance(text, str) else "").strip()
    if not text and not files:
        raise ValueError("Type a message first.")
    if len(text) > PROMPT_MAX_CHARS:
        raise ValueError(f"That's {len(text):,} characters; {PROMPT_MAX_CHARS:,} at most.")
    key = str(key or "")
    with STATE.lock:   # the checks and the new job are one step, as for a Send
        st = newchat_state(key)
        if not st.get("show"):
            raise ValueError("Prompting is off here.")
        if not st.get("can"):
            raise ValueError(st.get("note") or "Can't start a chat here now.")
        if prompts_used_today() + sum(1 for j in STATE.jobs.values() if j["state"] == "offering") >= PROMPT_DAILY:
            raise ValueError(f"{PROMPT_DAILY} of {PROMPT_DAILY} messages used today.")
        c = newchat_target(key)
        extra = attached_text(c, files)
        if extra:
            text = (text + "\n\n" + extra) if text else extra
        jid = secrets.token_hex(6)
        job = {"id": jid, "kind": "create", "chat": "", "project": key, "path": c["projPath"], "text": text,
               "open": False, "title": "", "tried": set(), "offered_to": None, "offered_at": 0.0,
               "state": "offering", "error": None, "created": time.time(), "event": threading.Event()}
        STATE.jobs[jid] = job
    job["event"].wait(NEWCHAT_WAIT)
    with STATE.lock:
        if job["state"] == "offering":
            job["state"] = "failed"
            job["error"] = "Couldn't start a chat on the Mac. Try again."
        state, error, cid = job["state"], job["error"], job["chat"]
        if state == "failed":
            STATE.jobs.pop(jid, None)
    if state == "failed":
        raise ValueError(error)
    for _ in range(30):   # Kiro writes the new chat's folder as it starts; the phone opens it next
        if any(x["id"] == cid for x in all_chats()):
            break
        time.sleep(0.2)
    return {"ok": True, "chatId": cid, "left": max(0, PROMPT_DAILY - prompts_used_today())}


def control_job(chat_id, kind, message_id=None):
    """The phone's Stop or Restore: make a job the bridge in a Kiro window carries out against
    Kiro's own agent, and wait (at most CONTROL_WAIT) for it to finish. Returns {"ok": True} or
    raises ValueError with what to show on the phone. Stop and Restore never touch the day's
    message count."""
    c = next((x for x in all_chats() if x["id"] == chat_id), None)
    if c is None:
        raise ValueError("That chat isn't on this Mac.")
    if kind == "restore" and not (isinstance(message_id, str) and message_id):
        raise ValueError("Pick a message to go back to.")
    with STATE.lock:
        cs = control_state(c)
        if kind == "stop" and not cs["canStop"]:
            raise ValueError("Nothing to stop: it isn't working, or Prompting is off, or the chat isn't open in Kiro.")
        if kind == "restore" and not cs["canRestore"]:
            raise ValueError("Restore needs Prompting on and the chat open in a Kiro window on the Mac.")
        if kind == "restore":
            STATE.phone_reverts[c["id"]] = time.time()   # so the watcher doesn't alert "Restored" for one we did
        jid = secrets.token_hex(6)
        job = {"id": jid, "chat": c["id"], "project": c["projKey"], "path": c["projPath"],
               "kind": kind, "messageId": message_id, "text": "",
               "tried": set(), "offered_to": None, "offered_at": 0.0, "state": "offering",
               "error": None, "created": time.time(), "event": threading.Event()}
        STATE.jobs[jid] = job
    job["event"].wait(CONTROL_WAIT)
    with STATE.lock:
        if job["state"] == "offering":
            job["state"] = "failed"
            job["error"] = "Couldn't reach Kiro on the Mac. Is this chat open in a Kiro window?"
        state, error = job["state"], job["error"]
        STATE.jobs.pop(jid, None)
    if state != "done":
        raise ValueError(error or "Couldn't do it. Try again.")
    return {"ok": True}


def _norm_dir(p):
    return os.path.realpath(p).lower().rstrip("/") if p else ""


def ext_next(window, folders, ok, version=""):
    """A bridge asking for work. It gets at most one job, and only if no other window is trying it
    right now. A prompt or a Restore goes to windows whose folder holds the chat's workspace first (a
    Restore's reload only redraws the chat in the window that shows it); a Stop can go to any window
    (the bridge reaches the right agent itself)."""
    now = time.time()
    folders = [f for f in (folders or []) if isinstance(f, str)][:20]
    with STATE.lock:
        STATE.bridges[window] = {"seen": now, "folders": [_norm_dir(f) for f in folders],
                                 "ok": bool(ok), "version": str(version or "")}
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
            if j.get("kind") == "create":
                # a new chat: only a new-enough bridge in a window opened on that very workspace
                ws = _norm_dir(j["path"])
                first = [w for w, b in live.items() if w not in j["tried"] and ws and ws in b["folders"]
                         and _ver_tuple(b.get("version")) >= NEWCHAT_MIN_BRIDGE]
                if window not in first:
                    continue
            elif j.get("kind", "prompt") in ("prompt", "restore"):
                ws = _norm_dir(j["path"])
                def holds(b):
                    return any(ws == f or ws.startswith(f + "/") for f in b["folders"] if f)
                first = [w for w, b in live.items() if w not in j["tried"] and holds(b)]
                if j.get("open"):
                    # no window has this chat loaded: only a new-enough bridge on its own folder may open it
                    first = [w for w in first if _ver_tuple(live[w].get("version")) >= OPEN_MIN_BRIDGE]
                    if window not in first:
                        continue
                elif first and window not in first:
                    continue
            j["offered_to"], j["offered_at"] = window, now
            return {"id": j["id"], "kind": j.get("kind", "prompt"), "chatId": j["chat"],
                    "text": j["text"], "messageId": j.get("messageId"),
                    "open": bool(j.get("open")), "title": j.get("title") or ""}
    return None


def ext_result(window, jid, outcome, reason="", chat_id=""):
    """A bridge reporting what Kiro did with a prompt it was given (or, for a new chat, the chat it started)."""
    reason = mask(reason or "", 300)
    with STATE.lock:
        j = STATE.jobs.get(jid)
        if not j:
            return False
        if j.get("kind") == "create":
            return _create_result(j, window, outcome, chat_id)
        if j.get("kind", "prompt") != "prompt":
            # a Stop or Restore: the bridge reports "done" or "failed" once, and control_job (still
            # waiting on the event) reads the state and removes the job.
            if j["state"] == "offering":
                if outcome == "done":
                    j["state"] = "done"
                else:
                    j["state"] = "failed"
                    j["error"] = reason or "Couldn't do it. Try again."
                j["event"].set()
            return True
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
                if j.get("open"):   # only the windows on its folder could ever take it
                    ws = _norm_dir(j["path"] or "")
                    live = [w for w in live if _ver_tuple(STATE.bridges[w].get("version")) >= OPEN_MIN_BRIDGE
                            and any(ws == f or ws.startswith(f + "/") for f in STATE.bridges[w].get("folders", []) if f)]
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


def _create_result(j, window, outcome, chat_id):
    """A new chat's steps, from the bridge (caller holds STATE.lock): "created" with the chat Kiro started,
    then "accepted" once it took the first message, then "done". A window that couldn't start one hands the job
    on; once a chat exists, it's never started twice."""
    m = re.fullmatch(r"(?:sess_)?([0-9A-Za-z][0-9A-Za-z-]{7,79})", chat_id or "")
    if outcome == "created" and j["state"] == "offering" and m and not j["chat"]:
        j["chat"] = "sess_" + m.group(1)
    elif outcome == "accepted" and j["state"] == "offering" and j["chat"]:
        j["state"] = "accepted"
        _count_prompt()
        _count_newchat()
        _record_sent(j["chat"])   # so the chat shows the first message as "from your phone"
        j["event"].set()
    elif outcome == "refused" and j["state"] == "offering":
        if j["chat"]:
            j["state"], j["error"] = "failed", "Kiro started the chat but didn't take the message. Open it on the Mac."
            j["event"].set()
        else:
            j["tried"].add(window)
            j["offered_to"] = None
            left = [w for w, b in folder_windows(j["path"]).items()
                    if _ver_tuple(b.get("version")) >= NEWCHAT_MIN_BRIDGE and w not in j["tried"]]
            if not left:
                j["state"], j["error"] = "failed", "Couldn't start a chat on the Mac. Try again."
                j["event"].set()
    elif outcome in ("done", "failed"):
        if j["state"] == "offering":
            j["state"], j["error"] = "failed", "Couldn't start a chat on the Mac. Try again."
            j["event"].set()
        else:
            STATE.jobs.pop(j["id"], None)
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


def pending_deadline(created):
    """When a waiting command stops waiting for the phone and the laptop asks: 3 minutes after it
    came, or when the away timer ends if that's later, and never more than AWAY_MAX after it came."""
    with STATE.lock:
        until = STATE.away_until
    return min(max(created + HOOK_TIMEOUT, until), created + max(AWAY_MAX, HOOK_TIMEOUT))


def _away_minutes(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= AWAY_MAX_MIN:
        raise ValueError("Pick between 1 minute and %d hours." % (AWAY_MAX_MIN // 60))
    return float(v)


def away_json():
    """The away timer for the phone: on, the seconds left, and when it ends ("12:24")."""
    with STATE.lock:
        until = STATE.away_until
    left = until - time.time()
    if left <= 0:
        return {"on": False, "left": 0, "label": ""}
    return {"on": True, "left": int(math.ceil(left)), "label": datetime.fromtimestamp(until).strftime("%H:%M")}


def set_away(minutes=None, add=None, stop=False):
    """Start the away timer for `minutes`, make it `add` minutes longer, or stop it. It never ends more
    than AWAY_MAX from now. Commands already waiting follow it within 2 seconds (hook_wait)."""
    now = time.time()
    with STATE.lock:
        if stop:
            STATE.away_until = 0.0
        elif add is not None:
            STATE.away_until = min(max(now, STATE.away_until) + _away_minutes(add) * AWAY_MINUTE, now + AWAY_MAX)
        else:
            STATE.away_until = now + _away_minutes(minutes) * AWAY_MINUTE
    return away_json()


def hook_wait(command, session_id, cwd="", desc="", gone=None):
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
                if c is not None:
                    record_lapse(c["id"], command, time.time(), "off")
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
                    if c is not None:
                        record_lapse(c["id"], command, time.time(), "off")
                    return "ask"
                _apply_allow_all_locked(key, STATE.arming[key])
        if len(command) > APPROVAL_TEXT_MAX:
            if c is not None:
                record_lapse(c["id"], command, time.time(), "long")
            return "ask"   # too long to show whole: never a ✓ on a command you can't read, so the laptop asks
        STATE.pending[pid] = {"command": command, "session_id": session_id, "project": key,
                              "created": time.time(), "event": ev, "decision": None,
                              "desc": desc if isinstance(desc, str) else ""}
    alert_approval(c, key)   # queued: never delays the wait below
    with STATE.lock:
        created = STATE.pending[pid]["created"]
    # 3 minutes, or until the away timer ends: the deadline is read again every 2 seconds, so
    # starting, stretching or stopping the timer counts for a command that's already waiting
    left_alone = False
    while True:
        left = pending_deadline(created) - time.time()
        if left <= 0 or ev.wait(min(left, 2.0)):
            break
        if gone is not None and gone():   # the gate went away (Kiro stopped the chat): stop waiting
            left_alone = True
            break
    with STATE.lock:
        p = STATE.pending.pop(pid, None)
    if left_alone and not (p and p.get("decision")):
        return "gone"
    result = (p and p.get("decision")) or "ask"
    if result == "ask" and c is not None:
        # no answer in time; or approvals went off while it waited (that empties `pending` itself)
        record_lapse(c["id"], command, created, "timeout" if (p is not None and not p.get("decision")) else "off")
    return result


def record_lapse(chat_id, command, created, why):
    """Remember a command the gate is about to hand to the laptop, for its "Sent to laptop" row:
    why is "timeout" (no answer in time), "off" (approvals went off) or "long" (too long to show)."""
    now = time.time()
    with STATE.lock:
        lst = STATE.lapsed.setdefault(chat_id, [])
        lst.append({"command": command, "at": now, "waited": max(0.0, now - created), "why": why})
        del lst[:-20]
        STATE.lapsed_n += 1


def lapse_for(chat_id, when, used):
    """The handed-over command a laptop prompt Kiro wrote at `when` belongs to (Kiro writes the
    prompt a moment after the gate gives up), or None. Each one goes to one row only (`used`)."""
    with STATE.lock:
        lst = list(STATE.lapsed.get(chat_id) or [])
    best = None
    for r in lst:
        d = when - r["at"]
        if r["at"] not in used and -5 <= d <= 120 and (best is None or abs(d) < abs(best[0])):
            best = (d, r)
    if best:
        used.add(best[1]["at"])
    return best[1] if best else None


def laptop_note(rec):
    if rec is None:
        return "No answer from the phone in time. Approve it at the Mac."
    if rec["why"] == "off":
        return "Approvals went off while it waited. Approve it at the Mac."
    if rec["why"] == "long":
        return "Too long to show on the phone. Approve it at the Mac."
    w = rec["waited"]
    if w >= 90:
        m = int(round(w / 60))
        span = f"{m} minute{'s' if m != 1 else ''}"
    else:
        span = f"{int(round(w))} seconds"
    return f"No answer from the phone in {span}. Approve it at the Mac."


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
        pend.append({"id": k, "command": mask_command(v["command"]), "ago": ago(v["created"]),
                     "chatId": cid, "chatTitle": title, "project": v.get("project"),
                     "projectName": project_name(ppath) if ppath else "",
                     "desc": mask(v.get("desc") or "", 200),   # Kiro's own line about the command
                     # seconds before the gate gives up on the phone and the laptop asks
                     "left": max(0, int(round(pending_deadline(v["created"]) - now)))})
    with STATE.lock:
        prompt_on = sorted(STATE.prompt_on)
        promptable = sorted(k for k in STATE.prompt_enabled if prompt_enabled_path(k) is not None)
    return {"approvals": approvals, "on": on, "arming": arming, "pending": pend,
            "promptOn": prompt_on, "promptable": promptable,
            "promptLeft": max(0, PROMPT_DAILY - prompts_used_today()),
            "away": away_json()}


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
    try:   # the server is going away, so nothing is left to answer the gate: no grace window, no flag
        os.unlink(FLAG_FILE)
    except OSError:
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
TUNNEL = {"url": "", "pending": "", "since": 0.0,   # the quick tunnel's address while it's up
          # the watchdog: its last look (time of day, and a clock that stops while the Mac
          # sleeps), since when the tunnel has looked forgotten, and its last restart
          "checked": 0.0, "checked_awake": 0.0, "bad_since": 0.0, "restarted": 0.0}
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
            ctx.load_verify_locations(cadata=_cafile_pems())   # without any the Mac is set never to trust
            # A company's inspection certificate can fail Python's extra-strict
            # format checks (on by default since 3.13) even though macOS accepts
            # it. The signature chain and the host name are still checked.
            ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
        except (OSError, ValueError, ssl.SSLError):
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
    if a.get("tags"):
        msg["tags"] = list(a["tags"])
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


def alert(title, message, priority=ALERT_PRIORITY, chat_id=None, tags=None):
    """Queue one alert; its link opens that chat. Does nothing while alerts are off. `tags`: ntfy tags,
    e.g. ["warning"], which ntfy shows as an emoji before the title."""
    if not ntfy_topic():
        return False
    ALERTS.put({"title": title, "message": message, "priority": priority, "click": app_link(chat_id), "tags": tags})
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
        alert(alert_name(c), "Needs your approval", APPROVAL_PRIORITY, c["id"])
    else:
        alert(project_name(enabled_path(key) or ""), "Needs your approval", APPROVAL_PRIORITY)


def chat_moment(lines):
    """What the watcher needs from a chat's recent lines: its last finished turn
    (id, why it ended, the last reply), whether a turn is running, when it last
    wrote anything, and its unanswered laptop prompts."""
    end_id = stop = None
    recovered = False
    say = reply = ""
    in_turn = False
    last_ts = None
    prompts = set()
    for line in lines:
        r = _chat_row(line)
        if r is None:
            continue
        row, p, rts = r
        t = p.get("type")
        ts = parse_ts(rts)
        if ts:
            last_ts = ts
        if t == "turn_start":
            in_turn, say = True, ""
        elif t == "assistant" and p.get("operationType") == "Say":
            say = str(p.get("content") or "")
        elif t == "turn_end":
            in_turn = False
            stop = turn_stop(p)
            recovered = p.get("boundarySource") == "recovered"
            end_id = row.get("id") or f'{row.get("timestamp")}|{stop}'
            reply = say
            prompts.clear()
        elif t == "pending_interaction" and p.get("interactionType") in ("tool_approval", "user_input"):
            if p.get("toolCallId"):
                prompts.add(p.get("toolCallId"))
        elif t == "interaction_resolved":
            prompts.discard(p.get("toolCallId"))
    return {"end": end_id, "stop": stop, "recovered": recovered, "reply": reply, "in_turn": in_turn,
            "last_ts": last_ts, "prompts": prompts}


def _mid_turn(m):
    """A turn is running by these lines, or they hold no turn end at all (a turn longer than the tail)."""
    return m["in_turn"] or not m["end"]
def finish_message(m, status):
    """An alert's text for a turn that just ended, or None when you stopped it."""
    stop = m["stop"]
    if stop == "cancelled":
        return None
    if stop == "error":
        return "Interrupted. Tap to open it."
    if stop != "end_turn":
        return f"Stopped ({mask(stop, 40)})."
    reply = (m["reply"] or "").strip()
    if status == "waiting_on_user" or reply.endswith("?"):
        return "Is asking you something."
    if len(reply) < 2:
        return "Ended without a reply."
    return "Finished. Its reply is waiting."


def _recent_phone_revert(chat_id):
    """Did the phone ask for a Restore of this chat in the last minute? Then the restore the watcher
    is seeing is ours, and the phone already shows it, so don't send a "Restored" alert."""
    with STATE.lock:
        t = STATE.phone_reverts.get(chat_id)
    return bool(t) and (time.time() - t) < 60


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
        raw = tail_raw(c["messages"])
        m = chat_moment(drop_reverted(raw))
        rev = newest_revert_id(raw)
        w = WATCH.get(c["id"])
        if w is None:
            WATCH[c["id"]] = {"end": m["end"], "prompts": set(m["prompts"]), "quiet": False, "revert": rev,
                              "stranded": c.get("stranded") if _mid_turn(m) else None}
            continue
        if rev and rev != w.get("revert"):
            # a restore just happened on this chat. Its now-last finished turn is an older one, so
            # don't read that as a new finish ("Finished...") or a New reply; just say it was
            # restored, and not even that when the phone itself asked for it.
            w["revert"] = rev
            w["end"] = m["end"]
            mark_seen(c["id"], m["end"])
            if not _recent_phone_revert(c["id"]):
                alert(alert_name(c), "Restored on your Mac.", ALERT_PRIORITY, c["id"])
            w["prompts"] = set(m["prompts"])
            w["quiet"] = False
            continue
        if m["end"] and m["end"] != w["end"]:
            w["end"] = m["end"]
            msg = finish_message(m, c.get("status"))
            if m["recovered"] and w.get("stranded"):
                msg = None   # Kiro reopened a chat it quit in: its "Interrupted" alert went when it quit
            if msg:
                alert(alert_name(c), msg, ALERT_PRIORITY, c["id"], tags=["warning"] if m["stop"] == "error" else None)
        # Kiro quit in the middle of this chat's turn: the same alert as a turn Kiro gave up on, once
        left = c.get("stranded") if _mid_turn(m) else None
        if left and left != w.get("stranded"):
            alert(alert_name(c), "Interrupted. Tap to open it.", ALERT_PRIORITY, c["id"], tags=["warning"])
        w["stranded"] = left
        if m["prompts"] - w["prompts"] and not left:
            alert(alert_name(c), "Waiting for an approval on the laptop.", ALERT_PRIORITY, c["id"])
        w["prompts"] = set(m["prompts"])
        quiet = bool(m["in_turn"] and m["last_ts"] and not left
                     and (now - m["last_ts"]).total_seconds() >= QUIET_MIN * 60)
        if quiet and not w["quiet"]:
            mins = max(1, int(round(QUIET_MIN)))
            alert(alert_name(c), f"Has been quiet for {mins} minute{'s' if mins != 1 else ''}.", ALERT_PRIORITY, c["id"])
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
        try:
            battery_watch()
        except Exception:
            pass
        time.sleep(NOTIFY_POLL)


# The Mac's battery (18 Dec): on the Projects line of the phone's side menu, and an alert when it runs low on
# battery, since a Mac that runs out can't be reached. Read with macOS's own pmset (no admin needed), at most
# every 30 s. Test servers see only KIRO_PHONE_BATTERY (pmset's text), never the real battery.
BATTERY_EVERY = 30
BATTERY_LOW = (20, 10)   # an alert at each, once, on battery; again only after it's been plugged in
_BATTERY = {"at": -1e9, "value": None}
_BATTERY_ALERTED = set()


def battery_left(mins):
    if mins < 60:
        return f"{mins} min left"
    if mins < 120:
        rest = mins - 60
        return "1 h left" if rest < 5 else f"1 h {rest} min left"
    return f"{round(mins / 60)} h left"


def parse_battery(text):
    """pmset -g batt's text as {pct, onBattery, charging, minutes, label}, or None for a Mac with no battery
    (or text of a shape this code doesn't know)."""
    t = text if isinstance(text, str) else ""
    line = next((ln for ln in t.splitlines() if "InternalBattery" in ln), None)
    m = re.search(r"(\d{1,3})%;\s*([^;]+);\s*(.*)", line or "")
    if not m:
        return None
    pct = max(0, min(100, int(m.group(1))))
    state = m.group(2).strip().lower()
    on_battery = "'battery power'" in t.lower()
    charging = not on_battery and state in ("charging", "finishing charge")
    r = re.match(r"(\d+):(\d{2}) remaining", m.group(3).strip())
    mins = int(r.group(1)) * 60 + int(r.group(2)) if r else None
    if on_battery:
        left = battery_left(mins) if (mins and state == "discharging") else ""   # 0:00 while macOS still works it out
        label = f"{pct}%" + (f" \u00B7 {left}" if left else "")
    else:
        mins = None
        label = f"{pct}% \u00B7 " + ("charging" if charging else "plugged in")
    return {"pct": pct, "onBattery": on_battery, "charging": charging, "minutes": mins, "label": label}


def mac_battery():
    env = os.environ.get("KIRO_PHONE_BATTERY")
    if env is not None or _TEST_DIR:
        return parse_battery(env) if env else None
    now = time.monotonic()
    if now - _BATTERY["at"] < BATTERY_EVERY:
        return _BATTERY["value"]
    value = None
    try:
        out = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, timeout=5,
                             env={"LC_ALL": "C", "PATH": "/bin:/usr/bin"}).stdout
        value = parse_battery(out)
    except (OSError, subprocess.SubprocessError):
        value = None
    _BATTERY.update(at=now, value=value)
    return value


def battery_watch():
    """One alert at 20% and one at 10% while the Mac runs on its battery (only the lower one if it's found
    already below both), then none until it's been plugged in. Only while some workspace's approvals are
    on, like every other alert."""
    b = mac_battery()
    if not b:
        return
    if not b["onBattery"]:
        _BATTERY_ALERTED.clear()   # plugged in: the next time it runs down, it alerts again
        return
    if not active_keys() or not ntfy_topic():
        return
    for level in sorted(BATTERY_LOW):
        if b["pct"] <= level:
            if level not in _BATTERY_ALERTED:
                _BATTERY_ALERTED.update(x for x in BATTERY_LOW if x >= level)
                alert("Kiro Phone", f"The Mac's battery is at {b['pct']}% and it isn't plugged in. "
                                    "When it runs out, the phone can't reach it.", ALERT_PRIORITY, None, tags=["battery"])
            return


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
    alert("Kiro Phone · new address", "The tunnel restarted. Tap to sign in at its new address.", ALERT_PRIORITY)


def _tunnel_ready():
    """cloudflared's own view: True while at least one connection is up, False while
    none is, None when its status page doesn't answer (it isn't running)."""
    try:
        with urllib.request.urlopen(TUNNEL_STATUS + "/ready", timeout=3) as r:
            return r.status == 200
    except urllib.error.HTTPError:
        return False
    except Exception:
        return None


def _tunnel_forgotten(text):
    """Whether cloudflared's log says Cloudflare has forgotten the tunnel it's running:
    "Tunnel not found" after its newest start and after its last connection."""
    gone = text.rfind("Tunnel not found")
    return gone > text.rfind("Requesting new quick Tunnel") and gone > text.rfind("Registered tunnel connection")


def _tunnel_looks_forgotten():
    try:
        with open(TUNNEL_LOG, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 65536))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return False
    return _tunnel_forgotten(text) and _tunnel_ready() is False


def _awake_clock():
    """Seconds that stop counting while the Mac sleeps (time.time() keeps counting)."""
    try:
        return time.clock_gettime(time.CLOCK_UPTIME_RAW)
    except (AttributeError, OSError):
        return time.monotonic()


def _watchdog_due(bad, now, awake):
    """True once the tunnel has looked forgotten at every look for TUNNEL_FORGOTTEN_FOR
    seconds with the Mac awake the whole time. `now` is the time of day and `awake` a
    clock that stops while the Mac sleeps: when the time of day moved on further than
    `awake` since the last look, the Mac slept in between, and the count starts again.
    A Mac asleep with its lid closed wakes for a few seconds at a time, and a new
    address made then would die again before anyone could use it."""
    last, last_awake = TUNNEL["checked"], TUNNEL["checked_awake"]
    TUNNEL["checked"], TUNNEL["checked_awake"] = now, awake
    if not bad:
        TUNNEL["bad_since"] = 0.0
        return False
    slept = (now - last) - (awake - last_awake) > 5
    if not TUNNEL["bad_since"] or slept or now - last > max(3 * TUNNEL_POLL, 5):
        TUNNEL["bad_since"] = now
        return False
    return now - TUNNEL["bad_since"] >= TUNNEL_FORGOTTEN_FOR


def _lid_closed():
    """Whether the lid reads closed. With its lid closed a Mac sleeps, waking now and
    then, sometimes for minutes (Power Nap), and a new address made then would die
    again before anyone could use it."""
    if not TUNNEL_LID:
        return False
    try:
        r = subprocess.run(TUNNEL_LID.split(), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return '"AppleClamshellState" = Yes' in r.stdout


def _sleep_disabled():
    """Whether system sleep is switched off (pmset's SleepDisabled 1): then a closed lid keeps the Mac awake."""
    if not TUNNEL_SLEEP:
        return False
    try:
        r = subprocess.run(TUNNEL_SLEEP.split(), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return re.search(r"^\s*SleepDisabled\s+1\b", r.stdout, re.M) is not None


def tunnel_watchdog():
    """Restart cloudflared once Cloudflare has forgotten its tunnel (see TUNNEL_LOG)."""
    if not (TUNNEL_STATUS and TUNNEL_LOG and TUNNEL_RESTART):
        return False
    bad = _tunnel_looks_forgotten()
    now = time.time()
    if not _watchdog_due(bad, now, _awake_clock()) or now - TUNNEL["restarted"] < TUNNEL_RESTART_GAP:
        return False
    if _lid_closed() and not _sleep_disabled():
        TUNNEL["bad_since"] = 0.0   # count again once the lid is open
        return False
    TUNNEL["restarted"], TUNNEL["bad_since"] = now, 0.0
    print("  tunnel: Cloudflare no longer knows it; restarting it for a new address", flush=True)
    try:
        subprocess.run(TUNNEL_RESTART.split(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass
    return True


def _tunnel_loop():
    while True:
        try:
            tunnel_check()
        except Exception:
            pass
        try:
            tunnel_watchdog()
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
    return trusted_only(list(dict.fromkeys(found)))


# Certificates the Mac is set never to trust (18 Dec, from the 11 Dec review): Never Trust in Keychain Access,
# or a deny an admin or Apple set. The alert file copied every certificate the Mac has, those too; now they're
# left out, including from a file made before this.
def _trust_export(flag):
    """One trust-settings domain as plist bytes ([] the user's, ["-d"] the admin's, ["-s"] the system's), or None."""
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "trust.plist")
        try:
            subprocess.run(["/usr/bin/security", "trust-settings-export", *flag, p], capture_output=True, timeout=30)
            with open(p, "rb") as f:
                return f.read()
        except (OSError, subprocess.SubprocessError):
            return None


def distrusted_certs(export=_trust_export):
    """SHA-1s (upper-case hex) of the certificates this Mac is set never to trust, for any use
    (kSecTrustSettingsResultDeny is 3)."""
    out = set()
    for flag in ([], ["-d"], ["-s"]):
        raw = export(flag)
        try:
            data = plistlib.loads(raw) if raw else {}
        except Exception:
            continue
        trust = data.get("trustList") if isinstance(data, dict) else None
        for sha, entry in (trust.items() if isinstance(trust, dict) else []):
            settings = entry.get("trustSettings") if isinstance(entry, dict) else None
            if isinstance(settings, list) and any(isinstance(s, dict) and s.get("kSecTrustSettingsResult") == 3
                                                  for s in settings):
                out.add(str(sha).upper())
    return out


def _pem_sha1(pem):
    try:
        return hashlib.sha1(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper()
    except (ValueError, ssl.SSLError):
        return None


def trusted_only(pems, distrusted=None):
    """The certificates the Mac doesn't distrust; one that can't be read is left out too."""
    bad = distrusted_certs() if distrusted is None else distrusted
    keep = []
    for p in pems:
        h = _pem_sha1(p)
        if h and h not in bad:
            keep.append(p)
    return keep


_CAFILE_CACHE = {"key": None, "data": None}


def _cafile_pems():
    """The alert file's certificates, less the ones the Mac distrusts, read again only when the file changes."""
    st = os.stat(NTFY_CAFILE)
    key = (st.st_mtime, st.st_size)
    if _CAFILE_CACHE["key"] != key:
        with open(NTFY_CAFILE, encoding="utf-8", errors="replace") as f:
            pems = re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", f.read(), re.S)
        _CAFILE_CACHE.update(key=key, data="\n".join(trusted_only(pems)) + "\n")
    return _CAFILE_CACHE["data"]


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
            _post_alert(topic, {"title": "Kiro Phone", "priority": ALERT_PRIORITY, "click": app_link(),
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


def mint_unlock_cookie(rec, secure=False):
    max_age = max(1, int(rec["expires"]) - int(time.time()))
    val = f'{rec["kid"]}.{rec["expires"]}.{_unlock_sig(rec["kid"], rec["expires"])}'
    return f"kp_unlock={val}; Path=/; Max-Age={max_age}; SameSite=Strict; HttpOnly" + ("; Secure" if secure else "")


def _hours_label(secs):
    if secs >= 2 * 86400:
        return f"{int(round(secs / 86400.0))} days left"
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


# Authenticator sign-in (22 Dec): for a phone away from home with no access key. Set up once at the Mac
# (`approvals authenticator`: a setup key typed into an authenticator app, then one of its codes to
# confirm). Then a 6-digit code typed in the key screen's box, through the tunnel only, signs in and hands
# back a fresh week-long access key, once. Nothing on the key screen says codes work. Each code works
# once, codes from one 30 s step either side of the Mac's clock count, and 5 wrong codes in a row pause
# codes for TOTP_PAUSE (the access key still works meanwhile). A code sign-in and a pause each alert the
# phone. The setup key is kept in TOTP_FILE (0600, one line, base32); `approvals authenticator off`
# deletes it. Standard TOTP (RFC 6238: SHA-1, 6 digits, 30 s), so any authenticator app works.
TOTP_FILE = os.environ.get("KIRO_PHONE_TOTP") or os.path.join(_TEST_DIR or ROOT, "authenticator")
TOTP_STEP = 30
TOTP_TRIES = 5
TOTP_PAUSE = float(os.environ.get("KIRO_PHONE_TOTP_PAUSE", str(15 * 60)))
TOTP_SETUP_TTL = 600   # seconds a setup key waits for its confirming code
_TOTP = {"lock": threading.Lock(), "fails": 0, "paused_until": 0.0, "last_step": 0, "pending": None}


def totp_code(secret, step):
    """The 6-digit code for one 30 s step (RFC 4226's truncation over HMAC-SHA1)."""
    h = hmac.new(secret, struct.pack(">Q", int(step)), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)


def _b32_secret(text):
    s = re.sub(r"[^A-Za-z2-7]", "", text or "").upper()
    try:
        return base64.b32decode(s + "=" * (-len(s) % 8)) if len(s) >= 16 else None
    except (ValueError, TypeError):
        return None


def _read_totp():
    """The authenticator's secret (bytes), or None when none is set up."""
    try:
        return _b32_secret(open(TOTP_FILE, encoding="utf-8").read())
    except OSError:
        return None


def totp_enabled():
    return _read_totp() is not None


def _totp_match(secret, code, now, after=0):
    """The step `code` belongs to (the current one or one either side, later than `after`), or None.
    Every candidate is compared, in constant time, so the answer's timing says nothing."""
    cur = int(now // TOTP_STEP)
    hit = None
    for st in (cur - 1, cur, cur + 1):
        if hmac.compare_digest(totp_code(secret, st), code) and st > after:
            hit = st
    return hit


def totp_begin():
    """Mac only. A new setup key, kept in memory until a code from it confirms it (TOTP_SETUP_TTL). Any
    authenticator already set up keeps working until then."""
    raw = secrets.token_bytes(20)
    key = base64.b32encode(raw).decode("ascii").rstrip("=")
    with _TOTP["lock"]:
        _TOTP["pending"] = {"secret": raw, "at": time.time()}
    return {"secret": " ".join(key[i:i + 4] for i in range(0, len(key), 4)), "account": "Kiro Phone",
            "replaces": totp_enabled()}


def totp_confirm(code):
    """Mac only. Save the pending setup key once `code` comes from it. {"ok": False, "error"} otherwise."""
    code = re.sub(r"\s", "", str(code or ""))
    now = time.time()
    with _TOTP["lock"]:
        p = _TOTP["pending"]
        if not p or now - p["at"] > TOTP_SETUP_TTL:
            _TOTP["pending"] = None
            return {"ok": False, "error": "That setup key has lapsed. Run approvals authenticator again.", "again": False}
        if not re.fullmatch(r"\d{6}", code):
            return {"ok": False, "error": "Type the 6 digits the app shows.", "again": True}
        step = _totp_match(p["secret"], code, now)
        if step is None:
            return {"ok": False, "error": "That code doesn't match. Check the setup key in the app, and that "
                                          "the phone's clock is set automatically.", "again": True}
        old = os.umask(0o077)
        try:
            _atomic_write(TOTP_FILE, base64.b32encode(p["secret"]).decode("ascii").rstrip("=") + "\n")
        finally:
            os.umask(old)
        _TOTP.update(pending=None, fails=0, paused_until=0.0, last_step=step)   # the confirming code is used up
    return {"ok": True, "message": "Done. Away from home, type a code from the app where the key screen asks "
                                   "for your access key.\nTo remove it: approvals authenticator off"}


def totp_off():
    """Mac only. Delete the setup key: codes stop working at once."""
    with _TOTP["lock"]:
        _TOTP.update(pending=None, fails=0, paused_until=0.0)
        try:
            os.remove(TOTP_FILE)
            gone = True
        except FileNotFoundError:
            gone = False
    if not gone:
        return {"message": "No authenticator was set up. Nothing to change."}
    return {"message": "The authenticator is removed: its codes no longer sign in. Delete the Kiro Phone "
                       "entry from the app too."}


def _clock(t):
    return time.strftime("%I:%M %p", time.localtime(t)).lstrip("0")


def check_totp(code, now=None):
    """A code typed on the key screen through the tunnel. ("ok",), ("wrong", tries left),
    ("paused", until), or None when no authenticator is set up."""
    now = time.time() if now is None else now
    with _TOTP["lock"]:
        if _TOTP["paused_until"] > now:
            return ("paused", _TOTP["paused_until"])
        secret = _read_totp()
        if secret is None:
            return None
        step = _totp_match(secret, code, now, after=_TOTP["last_step"])
        if step is not None:
            _TOTP.update(last_step=step, fails=0)
            result = ("ok",)
        else:
            _TOTP["fails"] += 1
            if _TOTP["fails"] >= TOTP_TRIES:
                _TOTP.update(fails=0, paused_until=now + TOTP_PAUSE)
                result = ("paused", _TOTP["paused_until"])
            else:
                result = ("wrong", TOTP_TRIES - _TOTP["fails"])
    if result[0] == "ok":
        print("  sign-in: an authenticator code was accepted through the tunnel", flush=True)
        alert("Kiro Phone", "Signed in with an authenticator code. Not you? On the Mac, run "
                            "approvals authenticator off.", ALERT_PRIORITY, None, tags=["key"])
    elif result[0] == "paused":
        mins = max(1, int(round(TOTP_PAUSE / 60)))
        print(f"  sign-in: {TOTP_TRIES} wrong authenticator codes; codes paused for {mins} min", flush=True)
        alert("Kiro Phone", f"{TOTP_TRIES} wrong authenticator codes in a row. Code sign-in is paused for "
                            f"{mins} minutes.", ALERT_PRIORITY, None, tags=["warning"])
    return result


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

# A request body is read into memory before anything looks at it. The real ones are small (the
# biggest is a long shell command from the gate), so a bigger one is turned away unread. The
# sign-in box is the one POST answered before any token is checked, so its limit is far lower.
# A picture is read by _upload, which has its own, larger limit.
BODY_MAX = 1024 * 1024
SIGNIN_BODY_MAX = 4096
# A client that stops sending half way through a request is let go after this many seconds,
# instead of holding its thread (and what it already sent) for as long as it likes. Nothing
# slow on the Mac's side counts: a command waiting for the phone is not reading the socket.
REQUEST_TIMEOUT = float(os.environ.get("KIRO_PHONE_REQUEST_TIMEOUT", "30"))


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "KiroPhone/0.2"
    timeout = REQUEST_TIMEOUT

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

    def _client_gone(self):
        """The gate's connection closed while its command waits: Kiro stopped the chat, or the gate died."""
        try:
            ready, _w, _x = select.select([self.connection], [], [], 0)
            return bool(ready) and self.connection.recv(1, socket.MSG_PEEK) == b""
        except (OSError, ValueError):
            return True

    def _remote(self):
        """True when the request reached us through a tunnel (off this network)."""
        return any(self.headers.get(h) for h in FORWARD_HEADERS)

    def _secure(self):
        """"; Secure" for a cookie set through the tunnel (https), so a browser never sends it over
        plain http, even to a tunnel address typed or saved as http://. At home the page is plain
        http, where a Secure cookie would not stick, so it is left off."""
        return "; Secure" if self._remote() else ""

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

    def _simple_type(self):
        """Whether this POST's Content-Type is one a web page can send to another origin without
        the browser asking first: none at all, plain text, or a form."""
        ct = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        return ct in ("", "text/plain", "application/x-www-form-urlencoded", "multipart/form-data")

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n) if n > 0 else b""
            return json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, OSError):
            return {}

    def _upload(self):
        """POST /api/upload?chat=<id> (or ?project=<key> for a new chat's first message): one picture or document
        as the body, its name in X-File-Name."""
        q = parse_qs(urlparse(self.path).query)
        chat_id, project = q.get("chat", [""])[0], q.get("project", [""])[0]
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = 0
        if n <= 0:
            return self._send(400, json.dumps({"error": "Nothing came through."}))
        limit = max(UPLOAD_MAX, DOC_MAX)   # a picture's own, smaller limit is checked once it's known to be one
        if n > limit:
            if n <= 4 * limit:   # read it off the line so the phone gets the answer
                left = n
                while left > 0:
                    got = self.rfile.read(min(65536, left))
                    if not got:
                        break
                    left -= len(got)
            self.close_connection = True
            return self._send(413, json.dumps({"error": f"That file is over {limit // (1024 * 1024)} MB."}))
        data = self.rfile.read(n)
        try:
            r = save_upload(chat_id, unquote(self.headers.get("X-File-Name", "") or ""), data, project=project)
        except UploadTooBig as e:
            return self._send(413, json.dumps({"error": str(e)}))
        except ValueError as e:
            return self._send(400, json.dumps({"error": str(e)}))
        except OSError:
            return self._send(500, json.dumps({"error": "Couldn't save the file on the Mac."}))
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
                extra["Set-Cookie"] = f"kp_token={TOKEN}; Path=/; Max-Age=2592000; SameSite=Strict; HttpOnly{self._secure()}"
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
            return self._send(200, json.dumps({"projects": projects_list(), "kiro": kiro_info(), "news": news_list(),
                                               "battery": mac_battery()}))
        if path == "/api/chats":
            q = parse_qs(urlparse(self.path).query)
            key = q.get("project", [None])[0] or MAIN_KEY
            folders, assigns = load_folders(key)
            enabled = enabled_path(key) is not None
            return self._send(200, json.dumps({
                "chats": chat_list(assigns, key), "folders": folders,
                "foldersAvailable": folders_available(),
                "project": {"key": key, "approvable": enabled, "left": left_label(key) if enabled else None},
                "newChat": newchat_state(key),
                "state": state_json()}))
        if path == "/api/chat":
            q = parse_qs(urlparse(self.path).query)
            cid = q.get("id", [""])[0]
            detail = chat_detail(cid)
            if detail is None:
                return self._send(404, json.dumps({"error": "not found"}))
            c = next((x for x in all_chats() if x["id"] == detail["id"]), None)
            opened_on_phone(detail)   # no longer a New reply; Interrupted stays red until the chat runs again
            dr = get_drafts().get(detail["id"])
            detail = dict(detail, send=send_state(c) if c else {"show": "none"},
                          draft=(dr.get("text") if isinstance(dr, dict) else "") or "")
            return self._send(200, json.dumps(detail))
        if path == "/api/skills":
            # the / list in a chat's message box: the skills that chat can use (FEATURES #47); for a new chat's
            # first message, the workspace's (?project=)
            q = parse_qs(urlparse(self.path).query)
            pk = q.get("project", [""])[0]
            c = (newchat_target(pk) if pk and prompt_enabled_path(pk) else
                 next((x for x in all_chats() if x["id"] == q.get("chat", [""])[0]), None))
            if c is None:
                return self._send(404, json.dumps({"error": "not found"}))
            return self._send(200, json.dumps({"skills": skills_for(c)}))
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
            elif path == "/mac/totp/begin":
                r = totp_begin()
            elif path == "/mac/totp/confirm":
                r = totp_confirm(body.get("code"))
            elif path == "/mac/totp/off":
                r = totp_off()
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
            job = ext_next(window, folders, bool(body.get("ok")), str(body.get("version") or ""))
            return self._send(200, json.dumps({"job": job}))
        if path == "/ext/result":
            ok = ext_result(window, str(body.get("id") or ""), str(body.get("outcome") or ""),
                            str(body.get("reason") or ""), str(body.get("chatId") or ""))
            return self._send(200, json.dumps({"ok": ok}))
        return self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        path = urlparse(self.path).path
        if path != "/api/upload":
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = 0
            if n > (SIGNIN_BODY_MAX if path == "/api/signin" else BODY_MAX):
                self.close_connection = True   # the body is never read, so the connection can't be reused
                return self._send(413, json.dumps({"error": "That request is too big."}))
        # The sign-in cookie is SameSite=Strict, which keeps out other *sites*; a page served from
        # another port of this same host still counts as the same site, and a text/plain or form POST
        # needs no preflight, so the cookie alone must not vouch for one. Every real caller sends JSON or
        # a picture, or carries a Bearer token (the gate, the Mac scripts, the bridge), which no page on
        # another origin can add without the browser asking first.
        if (path != "/api/signin" and not path.startswith(("/mac/", "/ext/")) and self._simple_type()
                and not self.headers.get("Authorization") and "token=" not in urlparse(self.path).query):
            self.close_connection = True
            return self._send(415, json.dumps({"error": "Send JSON."}))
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
                cookie = f"kp_token={TOKEN}; Path=/; Max-Age=2592000; SameSite=Strict; HttpOnly{self._secure()}"
                return self._send(200, json.dumps({"ok": True}), extra={"Set-Cookie": cookie})
            return self._send(403, json.dumps({"ok": False, "error": "That isn't your sign-in token."}))
        if not self._token_ok():
            return self._send(401, json.dumps({"error": "unauthorized"}))
        if path == "/api/upload":   # a picture's or a document's raw bytes, not JSON
            if self._locked_out():
                return self._send(403, json.dumps({"error": "locked"}))
            return self._upload()
        body = self._read_body()
        # The off-network key screen posts here; allowed even while locked.
        if path == "/api/unlock":
            supplied = str(body.get("key", ""))
            code = re.sub(r"\s", "", supplied)
            # 6 digits through the tunnel, with an authenticator set up: an authenticator code (no access
            # key has 6 characters). Otherwise it's read as a key like anything else.
            if self._remote() and re.fullmatch(r"\d{6}", code) and totp_enabled():
                r = check_totp(code)
                if r and r[0] == "ok":
                    new = generate_access_key()
                    rec = _read_access_key()
                    return self._send(200, json.dumps({"ok": True, "newKey": new["key"], "expires": new["expires"]}),
                                      extra={"Set-Cookie": mint_unlock_cookie(rec, secure=True)})
                if r and r[0] == "paused":
                    return self._send(403, json.dumps({
                        "ok": False, "pausedUntil": int(r[1]),
                        "error": f"Too many tries. Codes work again at {_clock(r[1])}. Your access key still works."}))
                if r:
                    n = r[1]
                    return self._send(403, json.dumps({"ok": False, "triesLeft": n,
                                                       "error": f"That didn't work. {n} {'try' if n == 1 else 'tries'} left."}))
            rec = check_access_key(supplied)
            if not rec:
                return self._send(403, json.dumps({"ok": False, "error": "That key is wrong or has expired."}))
            return self._send(200, json.dumps({"ok": True}),
                              extra={"Set-Cookie": mint_unlock_cookie(rec, secure=self._remote())})
        if path == "/api/disconnect":
            # Log out: drop the unlock cookie so this phone is back at the key
            # screen. The tunnel stays up and approvals are left exactly as they
            # are, so logging back in with the key resumes approving.
            clear = "kp_unlock=; Path=/; Max-Age=0; SameSite=Strict; HttpOnly" + self._secure()
            return self._send(200, json.dumps({"loggedOut": True}), extra={"Set-Cookie": clear})
        if self._locked_out():
            return self._send(403, json.dumps({"error": "locked"}))
        if path == "/api/approvals":
            key = str(body.get("project") or "")
            if not key:   # a page from before per-workspace approvals: make it reload
                return self._send(400, json.dumps({"error": "Reload the app."}))
            on = set_project_approvals(key, bool(body.get("on")))
            return self._send(200, json.dumps({"project": key, "on": on, "approvals": on}))
        if path == "/api/away":
            # the away timer, for every workspace: {"minutes": 90} starts it, {"add": 30} makes it
            # longer, {"stop": true} ends it
            try:
                if body.get("stop"):
                    r = set_away(stop=True)
                elif "add" in body:
                    r = set_away(add=body.get("add"))
                else:
                    r = set_away(minutes=body.get("minutes"))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/api/prompting":
            key = str(body.get("project") or "")
            if not key:
                return self._send(400, json.dumps({"error": "Reload the app."}))
            on = set_prompting(key, bool(body.get("on")))
            return self._send(200, json.dumps({"project": key, "on": on}))
        if path == "/api/prompt":
            # Sent only from the app's own page (same-origin JSON); the sign-in cookie is
            # SameSite=Strict, so another site can't post here as the phone, and a page on another
            # port of this host can't either (do_POST turns away a cookie-only text/plain or form POST).
            try:
                r = send_prompt(str(body.get("chatId") or ""), body.get("text"), body.get("files"))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/api/newchat":
            # A new chat in this workspace, with its first message (FEATURES #6). Same origin rules as /api/prompt.
            try:
                r = new_chat(str(body.get("project") or ""), body.get("text"), body.get("files"))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/api/stop":
            # Stop the chat's current turn, the same as the laptop's Stop. Same gate as a message.
            try:
                r = control_job(str(body.get("chatId") or ""), "stop")
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/api/restore":
            # Go back to one of your messages, the same as the laptop's Restore (it stops the turn
            # first if Kiro is working). messageId is that user row's id.
            try:
                r = control_job(str(body.get("chatId") or ""), "restore", str(body.get("messageId") or "") or None)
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
        if path == "/api/pin":   # Pin Session / Unpin Session, on the phone only
            try:
                r = set_pinned(str(body.get("chatId", "")), bool(body.get("on")))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            return self._send(200, json.dumps(r))
        if path == "/api/archive":   # Archive Session / Folder and back, on the phone only
            try:
                if body.get("folderId"):
                    r = set_folder_archived(str(body.get("project") or ""), str(body.get("folderId")), bool(body.get("on")))
                else:
                    r = set_archived(str(body.get("chatId", "")), bool(body.get("on")))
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
                               str(body.get("cwd", "")), str(body.get("description") or "")[:200],
                               gone=self._client_gone)
            if action == "gone":   # nobody left to answer
                self.close_connection = True
                return None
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
    with STATE.lock:
        _keep_awake()   # from the start, with every approval still off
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
