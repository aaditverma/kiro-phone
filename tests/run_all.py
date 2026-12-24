#!/usr/bin/env python3
"""Runs every Kiro Phone test and prints one line each, then a total.

  python3 tests/run_all.py

Each test starts its own throwaway server on its own port, with temp copies of
the rules files and its own sign-in token, so they also pass on a fresh copy of
the code. None of them touches the real rules files, your keys or the server on
8787. The .js tests need Node.js. Some read the real chat records: those use the main workspace
from local.json, or else the workspace with the most chats, and skip when this
Mac has no Kiro chats. The app tested is the folder this tests/ folder sits in
(set KP_APP to test another copy).
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = [
    ("test_engine.py", "switch on/off, allow/deny, laptop fallback"),
    ("verify_ui.py", "page markup; a command tied to a real chat in the main workspace"),
    ("verify_multi.py", "every project listed; only the main workspace enabled by default"),
    ("test_workspaces.py", "weekly enable, per-workspace switch, lapse, crash, keep-awake, both gate fixes"),
    ("test_second_copy.py", "a second server changes nothing; local.json port and alert browser; hook from any folder"),
    ("test_setup.py", "./setup: --check changes nothing, writes local.json and the login item, leaves others alone"),
    ("test_move.py", "move a chat between folders; cross-project refused; broken/missing layout"),
    ("test_folders.py", "make a folder from the phone: same name reuses, Undo, name rules, broken layout"),
    ("test_folders_shared.py", "the phone and the Session Folders add-on on one folders file, both ways"),
    ("test_access.py", "off-network key gate: tunnel locked until the key (a week) or an authenticator code; LAN never locked"),
    ("test_authenticator.py", "authenticator sign-in: RFC 6238 codes, setup and confirm, once each, the window, 5 wrong pause, alerts, off"),
    ("test_notify.py", "phone alerts: off until set up, approval alert without the command, turn alerts, off"),
    ("test_tunnel.py", "quick tunnel: sign-in paste box, new-address alert, taps open Chrome at the tunnel, bursts"),
    ("test_tunnel_watchdog.py", "away: the Mac kept awake with approvals off; a tunnel Cloudflare forgot restarts, a power cut or a closed lid doesn't"),
    ("test_prompting.py", "prompting: Mac enable, switch rules, send checks, window hand-off, limit, lapse, restart"),
    ("test_laptop.py", "sent to laptop: no answer in time, its own state, the command in the chat, answered, approvals off"),
    ("test_batch_server.py", "batch: waiting command's countdown, New reply, drafts, screenshots"),
    ("test_new_chat.py", "new chat from the phone: the button's state, only a window on that workspace starts it, the daily cap (10)"),
    ("test_revert.py", "a restore on the laptop: the phone hides what the laptop hides"),
    ("test_open_first.py", "prompting into a chat no window has loaded: only a new bridge on its own folder opens it"),
    ("test_stop_restore.py", "Stop and Restore: the gate, jobs to a new bridge, old bridges refused, restore alerts, restore to the chat's window"),
    ("bridge_check.js", "the bridge's Stop, Restore and new chat against a fake Kiro: cancel is a notification, restore redraws, a new chat starts then takes its words"),
    ("newchat_check.js", "phone screens: the round new-chat button, the New chat screen, Send starts it and opens it"),
    ("test_interrupted.py", "Interrupted: a failed turn is red until it runs again, never Stopped or New reply; the alert and its tag"),
    ("test_drawer_news.py", "the side menu's list: every workspace's new replies and interrupted chats, newest first"),
    ("test_interrupted_open.py", "Interrupted, end to end: still red after the phone opens it, gone once the chat runs again"),
    ("test_kiro_quit.py", "Kiro quit mid-turn: the chat shows Interrupted with Resume, not Working for ever; one alert"),
    ("test_certs.py", "alert certificates: the ones the Mac is set never to trust are left out, old file or new"),
    ("test_battery.py", "the Mac's battery: read from pmset, on the side menu's data, an alert at 20% and 10% on battery"),
    ("test_pin_archive.py", "Pin Session, Archive Session and Archive Folder: phone-only, never both, out again when it runs"),
    ("test_renders.py", "a chat's renders: cards for its links, its list, each file by id, refusals, sandbox header"),
    ("test_away.py", "away timer: commands wait to its end (3 min at least), follow it, stop, Allow, a gone gate, 3 h cap"),
    ("header_check.js", "phone screens: header button, its sheet, side-menu tags, other workspaces' news, Log out"),
    ("home_check.js", "phone screens: Needs you first, tick/cross, countdown, New reply, drafts, folded steps, screenshots"),
    ("prompt_check.js", "phone screens: Prompting switch, message box, greyed Send, notes, drafts, phone label"),
    ("laptop_check.js", "phone screens: On the laptop section, its card, counts, chat row, the note when time runs out"),
    ("md_render_check.js", "message formatting renders without errors"),
    ("move_check.js", "phone move sheet: long-press, folder list, Undo, toast, New folder form"),
    ("open_check.js", "an alert's link opens its chat in the right workspace, sheet up"),
    ("renders_check.js", "phone screens: render cards, picture button and list, viewer (swipe, zoom, Save), back gesture"),
    ("upload_check.js", "pictures: copied into the page when attached, a dropped upload tried once more, plain words"),
    ("box_check.js", "message box: the paperclip's sheet, documents, voice into words (hold, slide to cancel or lock)"),
    ("away_check.js", "phone screens: the away timer's row, the clock by the dots, Away until 12:24, long countdowns"),
    ("copy_check.js", "phone screens: a copy button on code blocks (https, http, fallback), which wrap instead of scrolling"),
    ("key_format_check.js", "key screen: a hyphen after every four characters as you type"),
    ("unlock_check.js", "key screen: Kiro's ghost checks, thumbs up, head shake, sleeps while codes pause; the new key once"),
    ("ghost_check.js", "Kiro's ghost: empty screens and Boo!, the Mac out of reach, prompts used up, Resume all, archive, send, fly-by"),
    ("settings_check.js", "Settings: the side menu row, text size, animations, the ghost and his outfits, buzz, Ask before Approve all; no light mode"),
    ("general_check.js", "phone screens: no folders without Session Folders; the Kiro version note"),
    ("../session-folders/tests/check.js", "Session Folders add-on: tab, pick list, floating window, on sample chats"),
    ("../session-folders/tests/page-check.js", "Session Folders floating window's page (skipped without jsdom)"),
]


def main():
    failed = 0
    for name, what in TESTS:
        path = os.path.join(HERE, name)
        cmd = ["node", path] if name.endswith(".js") else [sys.executable, path]
        t0 = time.time()
        try:
            r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=600)
            rc, out = r.returncode, (r.stdout + r.stderr)
        except (OSError, subprocess.TimeoutExpired) as e:
            rc, out = 1, f"could not run: {e}"
        ok = rc == 0
        failed += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  {name:<20} {time.time() - t0:5.1f}s  {what}")
        if not ok:
            lines = out.strip().splitlines()
            bad = [l for l in lines if l.startswith("FAIL")]
            for l in (bad or lines[-3:])[:25]:
                print("        " + l)
    print("\n" + ("ALL TESTS PASSED" if not failed else f"{failed} TEST FILE(S) FAILED"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
