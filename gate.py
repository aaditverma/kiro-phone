#!/usr/bin/env python3
"""Kiro Phone gate. The global PreToolUse hook runs this ONLY while some
workspace's approvals are on (its sh wrapper checks the flag file first, so this
never runs otherwise). For a shell command it asks the server, which knows which
workspace the command's chat belongs to: if that workspace's approvals are on,
the phone allows or rejects it; if they're off ("pass"), Kiro's normal rules
apply. Other tools pass straight through, and so does Kiro's memory tool, whose
input has a "command" (list, get, add, ...) that isn't a shell command.

Exit 0 = let Kiro proceed (under allow-everything the command then runs).
Exit 2 = block the command.
Printing a permissionDecision:ask JSON on stdout = fall back to a laptop prompt
(used when the phone is unreachable), so nothing ever runs unapproved.
"""
import json
import os
import sys
import urllib.request

HOME = os.path.expanduser("~")
PORT = os.environ.get("KIRO_PHONE_PORT", "8787")
# Tools whose input has a "command" field that is not a shell command. Matched by
# Kiro's exact tool name, so any other tool with a command still reaches the phone.
NOT_SHELL = {"memory"}


def passthrough():
    sys.exit(0)


def ask(reason):
    print(json.dumps({"hookSpecificOutput": {
        "permissionDecision": "ask", "permissionDecisionReason": reason}}))
    sys.exit(0)


def deny(reason):
    sys.stderr.write(reason + "\n")
    sys.exit(2)


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        passthrough()

    if (payload.get("tool_name") or payload.get("toolName")) in NOT_SHELL:
        passthrough()

    tool_input = payload.get("tool_input") or payload.get("toolInput") or {}
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str) or not command.strip():
        passthrough()  # not a shell command; let allow-everything handle it

    # The server works out the workspace: by the command's chat, then by folder.
    cwd = payload.get("cwd") or (tool_input.get("cwd") if isinstance(tool_input, dict) else "") or ""
    session_id = payload.get("session_id") or payload.get("sessionId") or ""

    root = os.environ.get("KIRO_PHONE_ROOT") or os.path.join(HOME, "kiro-phone")
    try:
        token = open(os.path.join(root, "token")).read().strip()
    except OSError:
        token = ""
    if not token:
        ask("Kiro Phone: token missing")

    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/hook",
        data=json.dumps({"command": command, "session_id": session_id, "cwd": cwd}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            action = (json.load(resp) or {}).get("action", "ask")
    except Exception:
        ask("Kiro Phone: couldn't reach the helper")

    if action == "allow":
        sys.exit(0)
    if action == "pass":
        passthrough()   # its workspace's approvals are off: Kiro's own rules decide
    if action == "deny":
        deny("Rejected from your phone")
    ask("Kiro Phone: no decision from the phone")


if __name__ == "__main__":
    main()
