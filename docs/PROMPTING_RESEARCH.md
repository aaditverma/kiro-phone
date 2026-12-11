# Prompting Kiro from the phone: research

Research only, 10 Dec 2026. Nothing in the app, its config, the hook or any approval rule was
changed. Checked against what is installed on this Mac:

- Kiro IDE **1.6.42** (stable, built 2026-12-03), agent extension `kiro.kiro-agent` **1.1.1344**.
- Kiro CLI (`kiro-cli`): **not installed** (latest stable is 3.10.1, a 274 MB download).
- Three Kiro windows open, each with its own agent process (extension host pids 1127, 1134, 58332).

"UNVERIFIED" marks every claim that was not proven on this Mac, with the reason. Section (f)
lists the command and output behind each claim as E1, E2, and so on.

## Decisions and status (10 Dec 2026)

| Question in (e) | Decided |
|---|---|
| 1. Phase 1 test extension | Yes, as long as it doesn't interfere with the running web app. It talks to nobody and changes no Kiro Phone file |
| 2. Prompting with approvals off | **Only where the workspace's approvals are ON** |
| 3. Existing or new chats | **Existing chats only**, for now |
| 4. Chat busy when a prompt arrives | **Hold it until the chat is free** |
| 5. New sign-in token | Yes, before prompting exists |
| 6. Limits | **10 prompts a day** at first, raised to **25** on 10 Dec once it was built, to **50** and then **100** on 11 Dec; 4,000 characters each |
| 7. kiro-cli | Only if the IDE route fails after every option for it has been tried |
| 8. Cost | The daily limit is enough |

| Phase | Status |
|---|---|
| 0. Decide and tidy | Decided. The new token is still to do |
| 1. Test extension | **Passed 10 Dec** (results below). One check is left: sending to a chat that another window holds |
| 2. Build v1 | **Built 10 Dec**, with your changes: no queue (Send greyed while the chat works), and a separate Prompting enable and switch that work like Approvals. 16 test files pass |
| 3–4 | Not started |

## Phase 1 results (10 Dec 2026)

You ran the test (`local.kiro-phone-probe@0.0.1`) from the kiro-phone window's Command Palette.
Its log is `backup/prompt-probe/report.jsonl`.

| Test | Result |
|---|---|
| 1. Kiro's commands | All 5 present in Kiro 1.6.42: `sessions.sendPrompt`, `sessions.create`, `viewSession`, `focusChatInput`, `sessions.switch` |
| 2. New chat + "reply OK" through `sendPrompt` | **Works.** `sessions.create` made `sess_c730401b…` in kiro-phone's chat folder. The prompt was accepted in 3.6 s and the chat answered "OK". `messages.jsonl` has the prompt as a normal `user` row, so the phone shows it as your message. **On the laptop there was no bubble for the prompt**, only the reply (your answer: "OK, but no bubble") |
| 3. Prompt that runs `echo` | **Works through the gate.** The command came to your phone (your answer: "On my phone"). The chat has a `ContextualHookInvoked` row before the command, and it ran after Allow (the reply was the echo output). Not tested with approvals off; v1 doesn't need it, because prompting is refused there |
| 4. Second prompt while busy | **Refused at once** (8 ms): "A prompt is already in-flight for session sess_c730401b…". The second message ("SECOND") was never added to the chat: no row in `messages.jsonl` holds it, and the chat's last reply is the first prompt's output. So `sendPrompt` never steers or queues on its own, and holding a prompt until the chat is free is up to `server.py`. The refusal comes from Kiro's agent itself: its message router rejects any new `session/prompt` for a chat that already has one running, whoever sent it (bundle: `routeInbound` → `rejectBusy(... "A prompt is already in-flight for session ...")` when `activePrompts.has(session)`). So a phone prompt can't collide with a turn you started at the laptop either. The chat box avoids it by sending mid-turn text as steering (E11) |
| 5. Through the chat box (`focusChatInput` with `submit`) | **Works**, and the laptop showed the bubble. It first switched the window to the test chat with `viewSession`, so it changes what is on your screen |

Also found:
- **`sendPrompt` returns only when the turn ends:** 3.6 s for "OK", 14.6 s for the `echo` that
  waited for your Allow, and 42.6 s for the busy test. The extension can therefore report
  "finished" without polling the chat.
- **Correction to E17:** a chat's lease names the process that runs Kiro's agent, not the process
  that runs other extensions. In the test window, the test ran in pid 45958 while both the test
  chat and this chat were leased to pid 45962. `sendPrompt` still reached the right chat. So a
  window can't learn from the lease files which chats it holds, and Phase 2 has to choose the
  window another way (see the open check below).

**Choice for Phase 2:** use `sendPrompt`. It doesn't change what is on your screen, it refuses a
busy chat cleanly, and it reports when the turn ends. Its one gap is the missing bubble on the
laptop. Use `focusChatInput` only if that gap matters to you.

**Test 6, a chat held by another window (10 Dec):** the kiro-phone window sent
"reply SIX" to a throwaway chat open in another project's window. It was **refused in
15 ms**: "This session is loaded in another program, kiro-ide (pid 45963), which owns its
execution. Close the session there to drive it from here." The holder didn't change (the same
pid and `acquiredAt` before and after), no row was added to the chat, and you saw nothing
change in the other window. So in Phase 2, `server.py` can offer a prompt to one window at a
time until one accepts. A window that doesn't hold the chat refuses cleanly and can't take it
over.

**Test 7, close the test chat and then send (10 Dec, run twice):**
`kiroAgent.sessions.close` only closed the chat's tab. The kiro-phone window kept the chat loaded
(the same lease, pid 49195), so this did **not** test a chat that no window has loaded. Both sends
were accepted (2.7 s and 2.5 s), and `messages.jsonl` gained both prompts as `user` rows, each
answered "SEVEN". **On the laptop, the replies show in the chat in the IDE window's own chat
panel, but not on the Agent Focus screen** (you answered "No SEVEN" from Agent Focus, then
found SEVEN in the IDE). So Agent Focus doesn't refresh for a turn sent this way. The phone reads
`messages.jsonl` and shows it.

What this means for Phase 2:
- v1 offers the message box only for chats that some window has loaded (a live lease). A chat no
  window has loaded would run under the sending window's folders (`sendPrompt` passes the
  sending window's `workspaceRoots`, E10), which could be the wrong workspace. Phase 3 can open
  such a chat first in a window on its own workspace (`viewSession`), then send.
- A phone-sent turn shows in the IDE window's chat panel, but Agent Focus may not show it.
  Whether reopening the chat in Agent Focus, or reloading it, brings the turn in is UNVERIFIED.

---

## (a) Verdict

Yes, it can be done on this install, but only from inside the Kiro IDE. Kiro 1.6.42 has an
internal command, `kiroAgent.sessions.sendPrompt(sessionId, text)`, that sends a prompt into an
existing local chat, and `kiroAgent.sessions.create` that makes a new one (E9, E10). Nothing
outside the IDE can start a turn: the `kiro://` link handler has no chat route, `kiro chat` opens
VS Code's built-in chat rather than Kiro's agent, and no file, spec, steering file or hook can
start a turn in an idle chat (E12, E13, E16). So the best route is a small local Kiro extension,
installed like Session Folders, that collects queued phone prompts from `server.py` and calls
that command in the window that holds the chat. The prompt then runs in the IDE's own agent,
exactly as if typed, so the existing PreToolUse gate, the per-workspace switch, the alerts and the
viewer keep working unchanged. This comes from reading the shipped code: no prompt was sent this
way, so a throwaway probe (Phase 1) must prove it before anything is built. Kiro CLI, headless or
over ACP, is the documented and steadier fallback. It isn't installed, it can't drive a chat
that is open in the IDE (each open chat is locked to its window), and it would be a new download
to clear with you first. Cloud sessions and the Kiro Mobile app already take prompts from a
phone, but they run in a cloud sandbox, not on this Mac. Two earlier findings no longer hold on
1.6.42: a hook can now grant ("allow"), and a running local chat can be given a new turn, from
inside the IDE (see "Earlier findings, re-tested").

---

## (b) Comparison of the routes

| # | Route | Works here? | Prompt lands in | Gate fires for its commands? | New install | Size of change | Breaks on Kiro update? |
|---|---|---|---|---|---|---|---|
| 3a | **IDE bridge extension** calling `kiroAgent.sessions.sendPrompt` | **Partly**: the command exists and its code was read; not run (E9) | **The existing chat** the phone shows; or a new one via `sessions.create` | **Yes**: same agent and hook path as a typed prompt (E9, E19); not live-tested | A local extension (JavaScript, no binary) + one Kiro restart | Medium | **Likely**: undocumented commands |
| 3b | IDE `kiroAgent.focusChatInput {prompt, submit}` | Partly: exists, not run (E11) | The chat on screen in that window, or a new one | Yes, same as 3a | Same extension | Small, inside 3a | Likely |
| 1 | `kiro-cli chat --v3 --no-interactive` (headless) | **Not tested**: kiro-cli not installed (E2) | A **new** session, or a resumed one no window has open | Docs say global hooks load for V3 runs in a trusted folder; UNVERIFIED | kiro-cli + `kiro-cli login` | Medium | Low: documented flags |
| 2 | `kiro-cli acp --agent-engine=v3` (ACP over stdio) | **Not tested**: as above | New session, or `session/load` of one no window holds | Docs say yes; its own permission requests could also go to the phone; UNVERIFIED | Same as 1 | Large | Low to medium |
| 4 | File, spec, steering or hook triggers | **No** for an idle chat. A Stop hook can keep a *running* turn going once (E15) | Only a chat that is already mid-turn | n/a | A hook file in `.kiro/hooks` | Small | Medium |
| 5 | Cloud sessions, Kiro Web, Kiro Mobile | Not tested: your organization's admin must turn cloud sessions on (E21) | A cloud session, not this Mac | No: runs in a cloud sandbox | Kiro Mobile app | None in Kiro Phone | n/a |
| 3c | `kiro chat "prompt"` | **No**: runs VS Code's own chat, which has no Kiro agent behind it (E12) | n/a | n/a | n/a | n/a | n/a |
| 3d | `kiro://` links | **No**: only `oauth`, `mcp`, `powers`, `repo` routes (E13) | n/a | n/a | n/a | n/a | n/a |
| 3e | Kiro's "Local Web Portal" | **No**: insider-only experiment; a stable build can't turn it on (E14) | (would be Agent Focus sessions in a paired browser) | n/a | n/a | n/a | n/a |
| 6a | Kiro Crew (Telegram, Slack and other channels) | Not tested | Crew's own sessions, run through kiro-cli | Unknown | Crew + kiro-cli | Large | Medium |

Left out on purpose: Kiro's Chromium debug port, which gives any program on the Mac control of
Kiro. You ruled it out for Session Folders.

---

## (c) Recommendation and fallback

**Recommended: 3a, the IDE bridge extension**, using 3b only where 3a falls short.

What you would see: under an open chat on the phone, a message box and Send. The message
appears in that chat on the phone within a few seconds, the chat turns "working", and from there
it behaves like any chat you started at the Mac. With the workspace's approvals ON, each shell
command waits on the usual approval sheet with the usual alert. With approvals OFF, the run
follows Kiro's normal rules, which means a command your rules don't allow waits on a laptop
prompt nobody is there to answer.

How it works: the phone posts the prompt to `server.py`, which queues it. A small extension in
every Kiro window asks the server (localhost only, with a key file like `mac-key`) every couple of
seconds for prompts meant for the chats its window holds. A chat is held by the window whose
agent process id is in `~/.kiro/session-leases/<chat id>.lease` (E17). That extension calls
`kiroAgent.sessions.sendPrompt(chatId, text)` and reports back.

Where 3a differs from your ideal, and what would close each gap:

| Differs from the ideal | Why | Closing it later |
|---|---|---|
| Needs a Kiro window open on that chat's workspace | Only the window holding a chat can drive it (E17, E18) | The extension can open a closed chat with `kiroAgent.viewSession` first, if a window for its workspace is open |
| Idle chats only | Tested 10 Dec: `sendPrompt` refuses a busy chat ("A prompt is already in-flight") | `server.py` holds the prompt and sends it once the chat is idle (your choice) |
| No Stop button on the phone | None of the 78 registered `kiroAgent.*` commands cancels a turn (E20) | Reject the next command on the sheet, or send "stop" when the chat is idle; ask Kiro for a cancel command |
| The laptop doesn't show the phone's message as a bubble (confirmed 10 Dec); the phone does | `sendPrompt` skips the step Kiro's own scripted prompts use to draw the bubble (E10) | Use 3b, which goes through the chat box (tested: it shows the bubble), at the cost of switching the window to that chat |
| Relies on commands Kiro doesn't document | They are internal and could be renamed in any update | The extension checks they exist at start and the phone shows "Prompting unavailable" instead of failing |

**Fallback: route 1, `kiro-cli` headless (V3).** It is a documented interface built for scripts,
and it suits "start a research job and read the result later". Its differences from the ideal
are larger:

- New sessions only, or resuming a chat that no Kiro window has open. A chat open in the IDE
  refuses: "This session is loaded in another program, kiro-ide (pid …)" (E18).
- With approvals OFF, a command that would need asking is refused outright, because headless has
  no one to ask, so it never reaches a laptop prompt (E5).
- `--trust-all-tools` must never be used: it also auto-approves a hook's "ask", which is the
  gate's fallback, so the phone would be skipped (E5).
- It needs a 274 MB download and a separate `kiro-cli login`, and the Mac's security software
  should be checked first (E2, E3).

Route 2 (ACP) is the same install with more work. It is the step up if approvals should one day
come from Kiro's own permission requests instead of the gate.

---

## (d) Phased plan

Each phase keeps the network model (same Wi-Fi, then hotspot, then the quick tunnel behind the
48-hour key; port 8787 never opened) and the approval model (per-workspace switch, gate
unchanged).

**Phase 0: decide and tidy (no code).**
- Answer the open questions in (e).
- Make a new sign-in token before prompting exists. Prompting turns a stolen sign-in into
  control of the Mac, and the current token has been printed into chat transcripts.

**Phase 1: throwaway probe (needs your OK and one Cmd+Q restart).** A tiny extension in a
git-ignored folder, like the probe from Phase 2 of the timeline. It talks to nobody. It adds a
single command, run from the Command Palette, that:
1. Lists whether `kiroAgent.sessions.sendPrompt`, `kiroAgent.sessions.create`,
   `kiroAgent.viewSession` and `kiroAgent.focusChatInput` exist in that window.
2. Sends "Reply with OK only" to a scratch chat in `~/kiro-phone`. Checks: the reply arrives; the
   phone viewer shows the prompt as your message; the laptop shows it as a bubble (or doesn't).
3. Sends "Run `echo kp-probe` in the terminal, then stop" with kiro-phone's approvals ON. Checks:
   the command reaches the phone sheet; after Allow it runs; the gate received this chat's
   `session_id` and `cwd`. Then the same with approvals OFF: no sheet, laptop rules apply.
4. Sends a prompt to that chat while it is mid-turn, once through `sendPrompt` and once through
   `focusChatInput {submit: true}`. Records what each does.
5. Sends a prompt to a chat held by another window. Expect it to be refused.
6. Creates a new chat with `kiroAgent.sessions.create`, then sends to it. Check that the phone
   list shows it with no server change.
Then uninstall the probe. Result goes into this file and the timeline.

**Phase 2: build v1 (after the probe passes and you say build it).**
- Mac side: `approvals prompt enable <name> [--days N]` and `approvals prompt disable`, the same
  shape as `approvals enable`. Prompting is its own per-workspace opt-in that lapses on its own,
  and the phone can't turn it on.
- `server.py`: a prompt queue saved to a file (survives restarts and tunnel address changes),
  `POST /api/prompt` from the phone, and localhost-only `/ext/next` and `/ext/done` for the
  extension, using its own 0600 key. Limits: one waiting prompt per chat, a daily cap, a length
  cap. Every phone prompt also triggers an alert ("Prompt sent to <chat>"), so a stolen sign-in
  shows up on your phone at once.
- Extension: polls `/ext/next`, answers only for chats its window holds, sends, reports
  "sent" or the error. No listening port.
- Phone: a message box under idle chats in opted-in workspaces, with a "Sent from your phone"
  marker and states queued, sent, failed. Status and the final answer come from what the viewer
  and alerts already do ("finished", "asking", "error").
- Size: roughly 200 lines in `server.py`, 150 in `web/`, 200 in the extension, 30 in
  `approvals`, plus tests.

**Phase 3: later.**
- A new chat from the phone (`sessions.create`, then send).
- Follow-ups to a busy chat, if Phase 1 shows `focusChatInput` steers safely.
- A Stop button, if Kiro adds a cancel command.

**Phase 4, optional: headless jobs.** For research that needs no IDE window, after you approve
installing kiro-cli: `server.py` starts
`kiro-cli chat --v3 --no-interactive --output-format stream-json "<prompt>"` in the workspace
folder, without `--trust-all-tools`. It saves the session id and output, and the phone reads it
like a chat.

---

## (e) Open questions for you

1. **May I install a small local Kiro extension for the Phase 1 probe?** It is like Session
   Folders, needs one Cmd+Q restart, and is uninstalled afterwards.
2. **Prompting with approvals OFF.** Your ideal says the run then follows Kiro's normal rules.
   That means file changes your rules allow run unattended, and any command that needs asking
   waits at the laptop. Allow prompting in OFF workspaces in v1, or ON only? I recommend ON only
   for v1.
3. **Existing chats only in v1, or new chats too?** I recommend existing only, then new chats in
   Phase 3.
4. **A prompt for a chat that is mid-turn:** refuse it, hold it until the turn ends, or send it as
   steering? I recommend holding it until the turn ends.
5. **New sign-in token before Phase 2?** I recommend yes.
6. **Limits:** how many phone prompts a day, and how long can one be? I suggest 20 a day and
   4,000 characters.
7. **Fallback install:** may kiro-cli be downloaded later (Phase 4)? Your sign-in is an
   organization one, so an API key needs your admin to allow user API keys (E21). Signing
   kiro-cli in the normal way (`kiro-cli login`) doesn't need that.
8. **Cost:** a phone prompt runs on that chat's model and bills your account the same as typing.
   Is a daily cap (question 6) enough, or should the phone show the chat's model before you send?

---

## Route details

### 3a. IDE bridge extension (`kiroAgent.sessions.sendPrompt`), recommended

- **Works here?** Partly. The command is registered by the agent extension on this install. It
  takes a chat id and a text and calls the same `prompt` function that Kiro's own scripted prompts
  use, for example "Generate Steering Rules" (E9, E10). Any extension may run another extension's
  registered command with `vscode.commands.executeCommand`, whether or not it is listed in
  `package.json`. Session Folders already does this with `kiroAgent.viewSession` (E19). Not run:
  that needs an extension installed, which is Phase 1.
- **Where it lands:** the existing chat, under its own id, in `~/.kiro/sessions/<hash>/sess_<id>/`,
  so the viewer, the alerts and `resolve_chat()` see it as they do now. A new chat made with
  `kiroAgent.sessions.create` is an ordinary IDE chat in the same folder.
- **Permissions:** the prompt runs in the IDE's agent, which runs hooks per tool call. This chat's
  log shows a `ContextualHookInvoked` record before each tool call, from the global gate (E19).
  The payload Kiro builds for PreToolUse is
  `{session_id, hook_event_name, cwd, tool_name, tool_input}` (E7), the same one `gate.py` reads
  today. So approvals ON sends shell commands to the phone, and OFF means "pass". A bypass would
  need a change to the gate or the rules. The extension changes neither, and it should refuse to
  run if it finds the gate hook missing. Live capture of a payload from a phone-started turn is
  UNVERIFIED (Phase 1, step 3).
- **Long jobs:** start by posting the prompt to get a prompt id. The chat id is the job id. Status
  and result come from the chat, as now: working, waiting, idle, the last Kiro reply, and the
  "finished" alert. Cancel: none (E20). Mac asleep or lid closed: nothing runs, the same as
  today. A new tunnel address doesn't matter, because the queue lives on the Mac and the
  phone signs in at the new address.
- **Auth and cost:** your signed-in Kiro IDE account (an organization sign-in, E21), and the
  chat's own model. It bills exactly as typing in that chat would.
- **Security:** see the threat model below. The extension only calls out to 127.0.0.1 with a key
  file, so it opens no new door.
- **Effort and fragility:** medium (Phase 2 sizes). It depends on four undocumented things:
  `sessions.sendPrompt`, `sessions.create`, `viewSession` and the lease file's `pid`. A Kiro
  update can rename any of them, so the extension checks for them at start.

### 3b. `kiroAgent.focusChatInput {prompt, submit}`

- **Works here?** Partly. It is registered, and the chat box handles `prompt`, `submit`,
  `newSession` and `clear` (E11). Not run.
- **Lands in:** the chat on screen in that window. With `newSession: true` it lands in a new chat.
  You pick the chat first with `kiroAgent.viewSession(id)`, so two windows or a focus change can
  race. Its advantage is that it goes through the chat box: the laptop shows your message, and a
  busy chat gets the box's own steer or send choice.
- **Permissions, jobs, cost:** same as 3a.

### 1. Kiro CLI headless (`kiro-cli chat --no-interactive`)

- **Works here?** Not tested: `kiro-cli` is not installed (E2). Not downloaded, per your rule on
  new programs on this Mac. The Mac's security software log has no `kiro-cli` entries (E3).
- **Command (docs, E4):**
  `kiro-cli chat --v3 --no-interactive --output-format stream-json "<prompt>"`, run in the
  workspace folder. Name `--v3` every time: a headless run that names no harness runs V2.
  `--agent <name>` (or `chat.defaultAgent`) picks the agent config; `--model` and `--effort` are
  optional.
- **Auth:** a stored `kiro-cli login` is used before `KIRO_API_KEY`. For an organization sign-in,
  user API keys exist only if your admin turns on "Enable users to generate API keys" (E21).
- **Resume:** `--resume-id <id>` resumes a local session. Kiro refuses to resume a session open
  elsewhere (E4, E18), and every chat loaded in an IDE window holds a lease (13 of 34 on disk
  right now, E17). So it can't add to a chat you have open in the IDE.
- **Where it lands:** a new session. A third-party project reports V3 CLI sessions stored as
  `~/.kiro/sessions/<workspace-hash>/sess_<uuid>/`, the folder the viewer reads (E22). Whether the
  viewer's fields (`workspacePaths`, `messages.jsonl` rows) match is UNVERIFIED.
- **Permissions:** the docs say V3 headless runs load hooks and PreToolUse can deny. In a trusted
  folder global hooks run too (E4, E6). With ON, the gate waits for the phone, then the
  workspace's allow-everything rules let the command run. With OFF, anything that would ask is
  refused ("tool permission approval is not supported in non-interactive mode"). The gate's
  "ask" fallback is refused too, unless `--trust-all-tools` is set, which auto-approves it.
  **Never use that flag** (E5). UNVERIFIED live.
- **Long jobs:** `server.py` would start the process detached, keep its pid and a log, and read
  the JSON lines; a failed run ends with a `runError` line (E4). Cancel by stopping the process,
  which writes a final interruption record. If `server.py` restarts, the run must be started so
  that it survives, or it is lost. Mac asleep: it stops. Tunnel change: no effect.
- **Effort and fragility:** medium. The flags are documented and dated, so updates are less
  likely to break it.

### 2. ACP (`kiro-cli acp`)

- **Works here?** Not tested: same reason as route 1.
- **What the docs say (E6):** start with `kiro-cli acp --agent-engine=v3`; the CLI default
  harness is not stated on the page read. It speaks JSON-RPC over stdio, one object per line.
  The methods are `initialize`, `session/new {cwd}`, `session/load {sessionId, cwd}`,
  `session/list`, `session/prompt` (the response ends the turn) and `session/cancel`. V3 drops
  the V2 launch flags (`--agent`, `--model`, `--trust-*`), replaces `session/set_model` with
  `session/set_config_option`, and replaces the fixed `_kiro.dev/*` methods with ones the server
  lists in `agentCapabilities._meta.kiro.extensionMethods`. Permission requests carry standard
  `options[]` plus `_meta.kiro.consent`. `--workspace-trust=untrusted` turns every hook off. It
  needs a signed-in account.
- **What the server advertises:** UNVERIFIED for kiro-cli, since no server could be run. The IDE
  runs the same unified agent inside itself, and its bundle builds this `initialize` answer:
  `loadSession`, sessions `list`, `close`, `delete` and `fork`, `strictSessionLoad`,
  `sessionSources: ["local"]` (`"remote"` only when cloud is set up), and extension methods
  including `_kiro/session/rename`, `_kiro/session/history`, `_kiro/session/export` and
  `_kiro/job/cancel` (E8). That is the code, not a captured reply.
- **Attach to an open IDE chat?** No. A chat loaded in an IDE window is leased to that window, and
  another program gets `SessionHeldElsewhereError` (E18). Only new chats, or chats no window has
  loaded.
- **Permissions:** hooks run as for route 1 (UNVERIFIED). On top of that, Kiro's own approval
  requests come to the ACP client as `session/request_permission`. `server.py`, as the client,
  could show them on the phone sheet, so approvals would flow through Kiro instead of the
  allow-everything swap.
- **Long jobs:** the open `session/prompt` call is the job. `session/cancel` stops it. After a
  dropped connection, `session/load` replays the history; the docs say never to resend the
  prompt.
- **Effort and fragility:** large (a JSON-RPC client in `server.py`). The protocol is documented,
  but the Kiro extensions to it change between V2 and V3.

### 4. File, spec, steering or hook triggers

- **Works here?** No, for starting a turn in an idle chat. File hooks (`PostFileSave`,
  `PostFileCreate`, `PostFileDelete`) run inside a session when the *agent* saves a file, and the
  call carries that session's id. A file written by `server.py` starts nothing (E15). Steering and
  spec files are read by a turn; they don't start one.
- **Partly:** a **Stop** hook runs when a turn ends and can keep the agent working once, by
  printing `{"decision":"block","reason":"..."}`, where the reason becomes the next instruction
  (E15). A queued phone prompt could be handed over that way, but only to a chat that is
  finishing a turn, only once per turn, and it would need a new file in `.kiro/hooks`. Hook
  changes were out of scope here, so it is not tested.
- **Legacy `.kiro.hook` files:** still listed, now marked "Legacy hook" and up for migration
  (E15). Whether an old "on file save, ask the agent" hook still starts a turn when another
  program writes a file is UNVERIFIED: testing it means writing a hook. It would start a new
  chat at best, never an existing one.

### 5. Cloud sessions, Kiro Web, Kiro Mobile

- **Works here?** Not tested. For an organization sign-in, an admin must enable Cloud Sessions
  first (E21).
- **Lands in:** a cloud session. It runs in Kiro's sandbox against repositories cloned from a
  connected source provider, and its files live in the sandbox, not this Mac (E21). The Kiro
  Mobile app already does phone prompting for those. The IDE can start one
  (`kiroAgent.sessions.createRemote`), and the CLI can resume one with `--cloud --resume`.
- **Permissions:** the gate never sees it (it isn't on this Mac). Cloud sessions offer Autopilot
  and Autonomous, not Supervised.
- **Phone list:** not in `~/.kiro/sessions`; cloud sessions sit in your account's cloud store.
- **Fit:** good for repo work that doesn't need this Mac. It is not "run it on my Mac", and it puts
  the code in a cloud sandbox, which is a company-policy question.

### 6. Other findings

- **Kiro Crew** is an open-source personal agent with channels such as Telegram and Slack that
  connect outbound only, using kiro-cli as its engine (E21). It would mean installing Crew and
  kiro-cli and approving in Crew's own buttons, separate from Kiro Phone. Not tested.
- **Hooks can now grant.** On 1.6.42 a PreToolUse hook may print
  `{"hookSpecificOutput":{"permissionDecision":"allow"}}`, which approves only that call's
  would-be prompts (Kiro's hard denies still win). A new **PermissionRequest** hook runs just
  before a laptop prompt would appear and can answer it with
  `{"hookSpecificOutput":{"decision":{"behavior":"allow"}}}` or `deny` (E7). It can't answer
  protected-path, organization or administration prompts. Not live-tested. This could later let
  the gate stop swapping the rules file to allow-everything, and could cover some of the
  "file tools outside the workspace" laptop prompts. That is a separate decision.
- **Local Web Portal** ("serve Agent Focus sessions to a PIN-paired browser on your local
  network") is Kiro's own version of this whole idea. It is an insider experiment: on a stable
  build insider experiments are hidden and the override files are ignored (E14). Worth watching
  the changelog for.

---

## Security: sending prompts means running code on the Mac

**Today, someone with your phone sign-in** (the 30-day token cookie, plus the 48-hour key through
the tunnel) can read the chats (masked), Allow or Reject commands the agent proposes, and move
chats. They can't make the agent do anything new.

**With prompting, the same person can make the agent do anything.** Approvals ON doesn't stop
them: they can press Allow on the sheet. While ON, file changes in the workspace and web fetches
run without asking anyway (allow-everything). So the sign-in becomes the only real wall.

| Threat | Mitigation for v1 |
|---|---|
| Stolen or leaked token or cookie | New token before v1. Prompting is a separate per-workspace opt-in from the Mac (`approvals prompt enable`) that lapses. Each phone prompt sends an alert to your phone. Disconnect clears the queue |
| Tunnel address found by someone else | Unchanged: the 48-hour key is still needed through the tunnel. Prompting refuses when the key has lapsed |
| Forged request from another web page | The cookie is `SameSite=Strict`. Accept only JSON `POST` with a same-origin check |
| Flood or runaway cost | One waiting prompt per chat, a daily cap, a length cap |
| Another local program feeding the extension | The extension only reads from `server.py` with its own 0600 key; it never listens on a port |
| Kiro renames an internal command | The extension checks at start; the phone shows "unavailable"; nothing falls back to a looser path |

Not recommended: a list of allowed prompts (free text is the point), or a confirm-on-Mac step by
default (you're away when this matters). Both can be added as options.

---

## Earlier findings, re-tested on 1.6.42

| Timeline finding | Now | Evidence |
|---|---|---|
| Hooks can ask or block but never grant (Phase 2) | **No longer true.** PreToolUse accepts `allow`; a PermissionRequest hook can allow or deny a would-be prompt | E7 (code and docs), not live |
| No command or API answers a chat's Allow prompt (Phase 2) | Still no command. A PermissionRequest hook can answer ordinary prompts, but not protected-path ones | E7 |
| No way to start a turn in a running local chat (Phases 2, 11) | **No longer true inside the IDE:** `kiroAgent.sessions.sendPrompt` and `focusChatInput {submit}`. Still true from outside the IDE | E9–E13, not live |

---

## (f) Evidence

Commands were run from `~/kiro-phone` on 10 Dec 2026, between 13:01 and 14:25 local time. Long bundle
searches ran as Python one-offs. Their full outputs are in `backup/prompting-research/step*.txt`,
which git ignores. Paths are shortened to `~`. `A` stands for
`/Applications/Kiro.app/Contents/Resources/app/extensions/kiro.kiro-agent`.

**E1. Versions.**
```
$ /usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" /Applications/Kiro.app/Contents/Info.plist
1.6.42
$ python3 -c "...product.json..."   →  version 1.6.42, date 2026-12-03T22:25:06Z, quality stable, urlProtocol kiro
$ python3 -c "...$A/package.json..."  →  kiro-agent 1.1.1344
```

**E2. kiro-cli is not installed; what it would be.**
```
$ for b in kiro-cli kiro q qchat kiro-cli-chat; do command -v $b || echo none; done
kiro-cli: none   kiro: /usr/local/bin/kiro (→ Kiro.app/Contents/Resources/app/bin/code)   q, qchat, kiro-cli-chat: none
$ kiro-cli --version
zsh: command not found: kiro-cli
```
`https://prod.download.cli.kiro.dev/stable/latest/manifest.json` (fetched 10 Dec): version
`3.10.1`, macOS package `kirocli-universal-darwin.zip`, size 274,386,897 bytes. The installer
script `https://cli.kiro.dev/install` installs `kiro-cli` into `~/.local/bin` or a
`Kiro CLI.app`.

**E3. The security software log has no kiro-cli entries.**
```
$ grep -c -i "kiro-cli" "<the security software's log folder>/"*.log
0
```

**E4. Headless docs.** `https://kiro.dev/docs/cli/headless/` (page dated 2 Dec 2026) and
`https://kiro.dev/docs/cli/chat/session-management/` (30 Nov 2026). Summary: `--no-interactive`
with the prompt as an argument or on stdin. A local headless run with no harness flag runs V2.
A stored login beats `KIRO_API_KEY`. Flags: `--agent`, `--model`, `--effort`, `--resume-id`,
`--output-format stream-json` (V3 failures end with `{"type":"runError",...}`), `--trust-tools`
and `--trust-all-tools`. V3 non-interactive runs load hooks from the agent and the workspace
(CLI 2.27.1 or later). From CLI 3.6, resuming a session open elsewhere exits with a message.
No mid-session input.

**E5. Headless and hook "ask".** Same page: `--trust-all-tools` approves hook confirmation
requests automatically; without it Kiro denies them; a blocking hook is final either way. A
sub-agent call needing approval fails with "tool permission approval is not supported in
non-interactive mode".

**E6. ACP docs.** `https://kiro.dev/docs/cli/acp/` (24 Nov 2026),
`https://kiro.dev/docs/cli/v3/acp-migration/` (24 Nov 2026), `https://kiro.dev/docs/acp/`
(page updated 8 Dec 2026). Covered: the launch flags, the method list, the V2 to V3 changes in
route 2, "the running server's capability advertisement is authoritative", and "do not write
Kiro session files directly or depend on the CLI V3 directory layout". The last one also applies
to how Kiro Phone reads chats today. In an untrusted workspace no hooks run, global ones
included.

**E7. Hooks can grant (bundle code and docs).**
```
# $A/dist/extension.js, the schema for a command hook's stdout:
permissionDecision: enum ["allow","ask","deny"], permissionDecisionReason, updatedInput
decision: {behavior: enum ["allow","deny"], message}        # PermissionRequest
# Kiro's own createHook tool text in the same file:
"allow" approves only this call's would-prompt permissions; "deny" blocks it. Hard policy denies still win.
PermissionRequest fires only immediately before a tool permission prompt (command actions only)
# hook input builder (function Dkn):
{session_id: e.sessionId, hook_event_name: e.trigger, cwd: e.cwd, ...}   PreToolUse adds tool_name, tool_input
# trigger list: PreToolUse, PermissionRequest, PostToolUse, SessionStart, Stop, SubagentStop,
#   UserPromptSubmit, PreTaskExec, PostTaskExec, PreCompact, PostCompact, PostFileCreate, PostFileSave, PostFileDelete
```
Docs: `https://kiro.dev/docs/hooks/types/` (24 Nov 2026). It describes PermissionRequest for
IDE 1.4.236 or later and CLI 3.4.0 or later, and says protected-path, organization and admin
prompts still wait for a person.

**E8. The IDE agent's ACP `initialize` answer, as built in the bundle.**
```
agentCapabilities: {loadSession: true, promptCapabilities: {image, embeddedContext},
  sessionCapabilities: {list, close, delete, fork}, _meta.kiro: {sessionList,
  policyNotifications, strictSessionLoad, autoMoveToBackground, extensionMethods: ["_kiro/knowledge",
  "_kiro/memory/*", "_kiro/codeIntelligence", "_kiro/session/context", "_kiro/session/compact",
  "_kiro/session/recap", "_kiro/session/export", "_kiro/session/history", "_kiro/session/delete",
  "_kiro/session/rename", "_kiro/job/cancel", "_kiro/job/output", "_kiro/job/moveToBackground",
  "_kiro/permissions/presets/*", "_kiro/configuration/getState", "_kiro/configuration/set", ...],
  sessionSources: remoteConfigured ? ["local","remote"] : ["local"],
  executionTargets: relayConfigured ? ["local","cloud-sandbox"] : ["local"]}},
authMethods: [aws-builder-id, aws-iam-identity-center]
```

**E9. `kiroAgent.sessions.sendPrompt` exists.**
```
$ python3 ... re.findall(r'registerCommand\("(kiroAgent\.[A-Za-z0-9_.]+)"', s)
78 commands; containing prompt|cancel|stop|steer: kiroAgent.hooks.cancel, kiroAgent.loadSessionWithPrompt, kiroAgent.sessions.sendPrompt
# the registration:
registerCommand("kiroAgent.sessions.sendPrompt", async (t, n) => { typeof t != "string" || t.length === 0 ||
  typeof n != "string" || n.length === 0 || await dj(t, [{type: "text", text: n}]) })
# also registered: kiroAgent.sessions.create → {sessionId}, kiroAgent.sessions.switch,
#   kiroAgent.sessions.reload, kiroAgent.sessions.close, kiroAgent.sessions.createRemote (cloud)
```
None of the `kiroAgent.sessions.*` commands above is in the Command Palette: `package.json` lists
only `moveToSidebar` and `moveToEditor`.

**E10. What `dj` (named "prompt" in the bundle) does.**
```
async function dj(e, t, n) { if (n4t(e)) throw new t4t;   // "Kiro cannot confirm where this session runs..."
  let r = await q0(e);          // q0 = "sessionOwnerClient": the window's client for that session
  ... return r.prompt({sessionId: e, prompt: l, _meta: {..., kiro: {workspaceRoots}}}) }
```
Kiro's own scripted prompts (`sendProgrammaticPrompt`, used for spec generation) call
`viewSession`, then `appendLocalUserMessage` to draw the bubble, then `dj`. `sendPrompt` calls
only `dj`.

**E11. `focusChatInput` and the chat box.**
```
# extension: registerCommand("kiroAgent.focusChatInput", async t => { ... t?.newSession → new session ...
#   r.triggerOnFocusChatInput(u) })     // u = {prompt, reference, newSession, submit, clear, ...}
# chat box (packages/kiro-ui-agent-chat): on "onFocusChatInput": clear → insert prompt → if submit → submit
#   the box sends by intent: "send" | "steer" | "interrupt" | "revise-plan"
# kiroAgent.loadSessionWithPrompt(t, n) only calls focusChatInput({prompt: n}) (fills the box, no submit)
```

**E12. `kiro chat` goes to VS Code's built-in chat.**
```
$ kiro chat --help
Usage: kiro chat [options] [prompt]   -m --mode <mode> ('ask', 'edit', 'agent'), -a --add-file, --maximize, -r, -n
# workbench.desktop.main.js, chatCommandLineHandler: on "vscode:handleChatRequest" →
#   executeCommand("workbench.action.chat.newChat"); executeCommand("workbench.action.chat.open", {query, mode, attachFiles})
# kiro-agent bundle: registerChatParticipant 0 hits, "workbench.action.chat.open" 0 hits
```
Not run, because it would open a panel in your open Kiro window. Whether the panel shows
anything at all is UNVERIFIED. It can't reach Kiro's agent, since the agent registers no VS Code
chat participant.

**E13. `kiro://` links.**
```
ldf = ["oauth","mcp","powers","repo"]          // parseDeepLink routes
handleLink: oauth → callback, mcp → add server, powers → /add?name=, repo → /clone?git= (asks first)
Info.plist CFBundleURLSchemes: kiro
```

**E14. The Local Web Portal is insider-only.**
```
localWebPortal: {name: "Local Web Portal", description: "Serve Agent Focus sessions to a PIN-paired browser
  on your local network...", default: false, visibility: "insider"}
isExperimentVisible: {insider: ["insider"], dev: ["insider","dev"], edge: ["insider","dev"]}[buildQuality]
readExperimentOverrides: skipped when quality is "stable" or "rc"
kiroAgent.browserPortal.connect → "the local web portal experiment is not enabled"
product.json quality: stable
```

**E15. File hooks and the Stop hook.**
```
# file hook dispatch carries the agent's session: {sessionId: n, cwd: t, filePath: s}; "save" → postFileSave
# Stop: exit 0 with {"decision":"block","reason":"..."} keeps the agent working, like exit 1; once per turn
# legacy files: HookStorage lists "*.kiro.hook" in each workspace's .kiro/hooks; tooltip "Legacy hook (.kiro.hook format)"
```
Docs: `https://kiro.dev/docs/hooks/types/` says the file triggers fire when the agent creates,
saves or deletes files.

**E16. Commands that could start a turn, by name.** E9 lists all of them. Besides
`sessions.sendPrompt` and `focusChatInput`, the only prompt-related command is
`loadSessionWithPrompt`, which fills the box without sending (E11).

**E17. Each open chat is held by one window's agent process.**
```
$ cat ~/.kiro/session-leases/sess_cf0897d4-….lease
{"v":1,"pid":58332,"parentPid":1067,"instanceId":"…","hostId":"<host>","acquiredAt":"2026-12-10T05:19:49.342Z","token":"…","clientName":"kiro-ide"}
$ python3 ... (leases vs sessions)
leases: 13, distinct pids/clients: (1127,kiro-ide) (1134,kiro-ide) (58332,kiro-ide)
sessions on disk: 34, with a lease: 13
$ lsof / ps: 1127, 1134, 58332 are "Kiro Helper (Plugin)" processes (one extension host per window); 1067 is Kiro
```
This research chat's lease names pid 1127, and its log is `~/.kiro/logs/20261207T061453377-1127/`.

**E18. Another program can't drive a held chat.**
```
SessionHeldElsewhereError: "This session is ${heldElsewherePhrase}, which owns its execution.
  Close the session there to drive it from here."
heldElsewherePhrase → "loaded in another program, <name> (pid <pid>)"
admitLocal(...): if refused → throw SessionHeldElsewhereError.open(holder)
```

**E19. The gate runs for IDE chats, and another extension can call Kiro's commands.**
```
$ cat ~/.kiro/hooks/kiro-phone-gate.json   →  trigger PreToolUse, timeout 130, sh wrapper → gate.py
$ (kiro-phone/approvals.on)  {"since": 1796883253, "on": ["~/kiro-phone"]}    # since 11:44
$ python3 … /mac/status  →  kiro-phone on, main workspace off
$ python3 … this chat's kiro.log rows since 07:00 UTC:
  ContextualHookInvoked records before tool calls; 75 × acp.policy-eval.complete;
  window log: "[hooks] Hook has no matcher and will run on every tool call {id: ~/.kiro/hooks/kiro-phone-gate.json#hook-0, trigger: PreToolUse}"
$ grep in ~/.kiro/extensions/local.kiro-session-folders-0.4.0/extension.js
  const VIEW_SESSION = 'kiroAgent.viewSession'; const SWITCH_SESSION = 'kiroAgent.se…
```
While this research ran, kiro-phone's approvals were ON, so every shell command in it went
through the gate.

**E20. No turn-cancel command.** Of the 78 registered `kiroAgent.*` commands, the only one with
cancel, stop or abort in its name is `kiroAgent.hooks.cancel`, which cancels a running hook
operation (E9). The one keybinding with "cancel" is VS Code's `workbench.action.chat.cancel`.

**E21. Account and cloud.**
```
# kiro.log (account details hidden): [ProfileSource] Resolved {"enterprise":true,"provider":"Enterprise","profileArn":"<arn>",...}
```
Docs: `https://kiro.dev/docs/cli/enterprise/governance/api-keys/` (30 Nov 2026): an admin
enables "Enable users to generate API keys". `https://kiro.dev/docs/web/identity-center/`: an
admin must enable Cloud Sessions. `https://kiro.dev/docs/cloud-sessions/` (20 Nov 2026): the
sandbox holds the files, and cloud sessions offer Autopilot and Autonomous only.
`https://kiro.dev/docs/mobile/` (24 Nov 2026): Mobile uses the same cloud sessions.
`https://kiro.dev/docs/crew/` (20 Oct 2026) describes Crew and its channels.

**E22. Where V3 CLI sessions are stored (third-party, not Kiro).**
`https://github.com/stablyai/orca/pull/24938` (Nov 2026) says V3 sessions live in
`~/.kiro/sessions/<workspace-hash>/sess_<uuid>/`. Kiro's own docs say not to rely on that layout
(E6).

**Not run, and why:**
- `kiro-cli` in any form: not installed, and downloading it needs your OK.
- Sending a prompt through the internal commands: needs an extension installed, which is a config
  change (Phase 1).
- `kiro chat "…"`: it would open a panel in your Kiro window.
- A new hook (Stop, legacy file hook) or a payload-logging change to the gate: hooks were out of
  scope.
- Cloud sessions: may be off for your organization, and they run outside this Mac.

